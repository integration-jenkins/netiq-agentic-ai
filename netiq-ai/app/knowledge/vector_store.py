"""Knowledge file -> chunk -> local Ollama embeddings -> persistent ChromaDB pipeline.

Only the explicitly configured files under data/knowledge are indexed: the two approved markdown
knowledge files (solution document and user manual). A configured .pdf is still read the old way
(with its Word copy for tables), but the default configuration uses markdown only.
"""
from __future__ import annotations

import hashlib
import logging
import os
import threading
from collections import Counter
from pathlib import Path
from typing import Any

import httpx

from app.knowledge.docx_tables import table_records
from app.knowledge.markdown_sections import chunk_section, iter_sections as iter_markdown_sections
from app.knowledge.pdf_sections import DEFAULT_SKIP_SECTIONS, iter_sections, parse_heading
from src.settings.env import PROJECT_ROOT
from src.settings.loader import load_models_config

log = logging.getLogger(__name__)


def _config() -> dict[str, Any]:
    models = load_models_config()
    cfg = models.get("knowledge_index", {})
    if not isinstance(cfg, dict):
        raise ValueError("models.knowledge_index must be a mapping")
    return cfg


_SUPPORTED_SUFFIXES = (".md", ".pdf")


def _paths() -> tuple[Path, list[Path]]:
    cfg = _config()
    source_dir = (PROJECT_ROOT / cfg.get("source_dir", "data/knowledge")).resolve()
    db_dir = (PROJECT_ROOT / cfg.get("persist_directory", "data/chromadb")).resolve()
    allowed = cfg.get("documents", [])
    if not allowed:
        raise ValueError("No documents configured in models.knowledge_index.documents")
    paths = []
    for name in allowed:
        path = (source_dir / str(name)).resolve()
        if source_dir not in path.parents or path.suffix.lower() not in _SUPPORTED_SUFFIXES:
            raise ValueError(f"Knowledge source must be a .md (or .pdf) file inside data/knowledge: {name}")
        if not path.is_file():
            raise FileNotFoundError(f"Configured knowledge file not found: {path}")
        paths.append(path)
    return db_dir, paths


def _chunks(text: str, size: int, overlap: int) -> list[str]:
    text = " ".join(text.split())
    if not text:
        return []
    result, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = text.rfind(" ", start + int(size * 0.65), end)
            if boundary > start:
                end = boundary
        chunk = text[start:end].strip()
        if chunk:
            result.append(chunk)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return result


def _markdown_records(path: Path, chunk_size: int, overlap: int) -> list[tuple[str, str, dict[str, Any]]]:
    """One markdown knowledge file as (id, text, metadata) records.

    There are no pages in markdown, so a chunk is traced to its heading: `section` and `section_title`
    (the nearest numbered heading), `section_path` (all headings above it) and its chunk number inside
    that section. Chunk IDs are content-addressed, so re-ingesting an unchanged file changes nothing.
    """
    text = path.read_text(encoding="utf-8")
    title = path.stem.replace("_", " ")
    records: list[tuple[str, str, dict[str, Any]]] = []
    seen: Counter[str] = Counter()
    for section in iter_markdown_sections(text):
        key = section.path or section.title or "front"
        for chunk in chunk_section(section, chunk_size, overlap):
            seen[key] += 1
            chunk_no = seen[key]
            digest = hashlib.sha256(f"{path.name}|{key}|{chunk_no}|{chunk}".encode("utf-8")).hexdigest()
            metadata: dict[str, Any] = {
                "source_file": path.name,
                "document_title": title,
                "chunk": chunk_no,
                "doc_type": "NETIQ_OFFICIAL_DOCUMENTATION",
                "source_path": f"data/knowledge/{path.name}",
            }
            if section.number:
                metadata["section"] = section.number
            if section.title:
                metadata["section_title"] = section.title
            if section.path:
                metadata["section_path"] = section.path
            if "\n|" in chunk and "|---" in chunk:
                metadata["content_type"] = "table"
            records.append((digest, chunk, metadata))
    return records


os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")  # before chromadb is imported anywhere





class OfflineKnowledgeStore:
    """Persistent local vector store backed by the configured Ollama embedding model."""

    def __init__(self) -> None:
        self.cfg = _config()
        self.db_dir, self.source_paths = _paths()
        self.base_url = str(load_models_config().get("ollama_base_url", "http://127.0.0.1:11434")).rstrip("/")
        self.model = str(load_models_config().get("registry", {}).get("embedding", {}).get("tag", ""))
        if not self.model:
            raise ValueError("Embedding model tag missing from models.registry.embedding.tag")
        self.timeout = float(load_models_config().get("timeout_seconds", 60))
        self.keep_alive = load_models_config().get("keep_alive")  # keeps the embedding model loaded
        # One client for the life of the process: every question used to open a new TCP connection to Ollama.
        # httpx.Client is thread-safe, and the search runs in worker threads.
        self._http = httpx.Client(timeout=self.timeout, limits=httpx.Limits(max_keepalive_connections=4))
        try:
            import chromadb
            from chromadb.config import Settings
        except ModuleNotFoundError as exc:
            if exc.name != "chromadb":
                raise RuntimeError(
                    f"ChromaDB is installed, but a required module could not be imported "
                    f"({exc.name or type(exc).__name__}). Check the active Python environment."
                ) from exc
            raise RuntimeError("chromadb is not installed; run `pip install -r requirements.txt`") from exc
        except ImportError as exc:
            log.error(
                "chromadb_dependency_load_failed",
                extra={"error_type": type(exc).__name__, "dependency": getattr(exc, "name", None)},
            )
            dependency_error = str(exc).rstrip(".")
            raise RuntimeError(
                f"ChromaDB is installed, but one of its dependencies failed to load: {dependency_error}. "
                "Check the active Python environment and OS application-control logs."
            ) from exc
        # Offline rule: ChromaDB must never try to send its anonymous usage statistics anywhere.
        self.client = chromadb.PersistentClient(path=str(self.db_dir), settings=Settings(anonymized_telemetry=False))
        self.collection = self.client.get_or_create_collection(
            name=str(self.cfg.get("collection", "netiq_manuals")),
            metadata={"hnsw:space": "cosine", "embedding_model": self.model},
        )

    def _embed(self, texts: list[str]) -> list[list[float]]:
        """Call Ollama's local embedding API; never downloads or calls a cloud service."""
        vectors: list[list[float]] = []
        client = self._http
        # /api/embed supports batching in current Ollama versions.
        for offset in range(0, len(texts), int(self.cfg.get("embedding_batch_size", 32))):
            batch = texts[offset: offset + int(self.cfg.get("embedding_batch_size", 32))]
            body = {"model": self.model, "input": batch}
            if self.keep_alive:
                body["keep_alive"] = self.keep_alive
            response = client.post(f"{self.base_url}/api/embed", json=body)
            if response.status_code == 404:
                # Compatibility with older Ollama releases.
                for item in batch:
                    old = client.post(f"{self.base_url}/api/embeddings", json={"model": self.model, "prompt": item})
                    old.raise_for_status()
                    vectors.append(old.json()["embedding"])
                continue
            response.raise_for_status()
            payload = response.json()
            batch_vectors = payload.get("embeddings")
            if not batch_vectors or len(batch_vectors) != len(batch):
                raise RuntimeError("Ollama returned missing or mismatched embedding vectors")
            vectors.extend(batch_vectors)
        dimensions = {len(v) for v in vectors}
        if len(dimensions) != 1 or not vectors or not next(iter(dimensions)):
            raise RuntimeError("Embedding vectors have inconsistent or empty dimensions")
        return vectors

    def _pdf_records(self, pdf_path: Path, chunk_size: int, overlap: int,
                     skip_sections: Any) -> tuple[list[tuple[str, str, dict[str, Any]]], int, int]:
        """Legacy path: one PDF (plus the tables of its Word copy) as (id, text, metadata) records."""
        try:
            import fitz
        except ImportError as exc:
            raise RuntimeError("PyMuPDF is not installed; run `pip install -r requirements.txt`") from exc
        records: list[tuple[str, str, dict[str, Any]]] = []
        table_chunks = 0
        with fitz.open(pdf_path) as pdf:
            total_pages = len(pdf)
            chunks_on_page: Counter[int] = Counter()
            # Page headers/footers and contents pages are dropped; a chunk never spans two sections.
            for page_no, heading, text in iter_sections(pdf, skip_sections):
                section, section_title = parse_heading(heading)
                for chunk in _chunks(text, chunk_size, overlap):
                    chunks_on_page[page_no] += 1
                    chunk_no = chunks_on_page[page_no]
                    digest = hashlib.sha256(
                        f"{pdf_path.name}|{page_no}|{chunk_no}|{chunk}".encode("utf-8")
                    ).hexdigest()
                    metadata: dict[str, Any] = {
                        "source_file": pdf_path.name,
                        "document_title": pdf_path.stem.replace("_", " "),
                        "page": page_no,
                        "chunk": chunk_no,
                        "doc_type": "NETIQ_OFFICIAL_DOCUMENTATION",
                        "source_path": f"data/knowledge/{pdf_path.name}",
                    }
                    if section:
                        metadata["section"] = section
                    if section_title:
                        metadata["section_title"] = section_title
                    records.append((digest, chunk, metadata))

            # Tables as clean "cell | cell" rows from the Word copy with the same name, when it is present.
            docx_path = pdf_path.with_suffix(".docx")
            if docx_path.is_file():
                base = {"source_file": pdf_path.name, "document_title": pdf_path.stem.replace("_", " "),
                        "doc_type": "NETIQ_OFFICIAL_DOCUMENTATION", "source_path": f"data/knowledge/{docx_path.name}"}
                tables = table_records(pdf, docx_path, base, chunk_size, skip_sections)
                table_chunks += len(tables)
                records.extend(tables)
            else:
                log.warning("Word copy %s not found; tables are indexed only as PDF text", docx_path.name)
        return records, total_pages, table_chunks

    def ingest(self, *, force: bool = False) -> dict[str, Any]:
        chunk_size = int(self.cfg.get("chunk_size", 1100))
        overlap = int(self.cfg.get("chunk_overlap", 180))
        if chunk_size < 200 or overlap < 0 or overlap >= chunk_size:
            raise ValueError("Invalid chunk_size/chunk_overlap configuration")

        records: list[tuple[str, str, dict[str, Any]]] = []
        total_pages = total_sections = table_chunks = 0
        skip_sections = self.cfg.get("skip_sections") or DEFAULT_SKIP_SECTIONS
        for path in self.source_paths:
            if path.suffix.lower() == ".md":
                found = _markdown_records(path, chunk_size, overlap)
                total_sections += len({r[2].get("section_path") for r in found})
                table_chunks += sum(1 for r in found if r[2].get("content_type") == "table")
                records.extend(found)
            else:
                pdf_records, pages, tables = self._pdf_records(path, chunk_size, overlap, skip_sections)
                total_pages += pages
                table_chunks += tables
                records.extend(pdf_records)

        if not records:
            raise RuntimeError("No extractable text found in the configured knowledge documents")

        if force:
            self.client.delete_collection(str(self.cfg.get("collection", "netiq_manuals")))
            self.collection = self.client.get_or_create_collection(
                name=str(self.cfg.get("collection", "netiq_manuals")),
                metadata={"hnsw:space": "cosine", "embedding_model": self.model},
            )
        # IDs are content-addressed: a stored ID is the same passage, so only new ones are embedded. Passages that are no
        # longer in the documents go last (a removed rule must not be quoted; a run that fails half-way loses nothing).
        # A new embedding model needs --force.
        stored = set(self.collection.get(include=[])["ids"])
        new = [r for r in records if r[0] not in stored]
        batch_size = int(self.cfg.get("upsert_batch_size", 64))
        for offset in range(0, len(new), batch_size):
            batch = new[offset:offset + batch_size]
            vectors = self._embed([r[1] for r in batch])
            self.collection.upsert(
                ids=[r[0] for r in batch],
                documents=[r[1] for r in batch],
                metadatas=[r[2] for r in batch],
                embeddings=vectors,
            )
        if gone := list(stored - {r[0] for r in records}):
            self.collection.delete(ids=gone)
        return {
            "status": "SUCCESS", "collection": self.collection.name,
            "embedding_model": self.model, "documents": len(self.source_paths),
            "pages": total_pages, "sections": total_sections,
            "chunks_processed": len(records), "chunks_embedded": len(new), "chunks_removed": len(gone), "table_chunks": table_chunks, "vectors_stored": self.collection.count(),
            "persist_directory": str(self.db_dir),
        }

    def search(self, query: str, top_k: int | None = None) -> list[dict[str, Any]]:
        if not query.strip() or self.collection.count() == 0:
            return []
        vector = self._embed([query])[0]
        result = self.collection.query(
            query_embeddings=[vector],
            n_results=min(int(top_k or self.cfg.get("top_k", 5)), self.collection.count()),
            include=["documents", "metadatas", "distances"],
        )
        hits = []
        for doc, meta, distance in zip(
            result.get("documents", [[]])[0],
            result.get("metadatas", [[]])[0],
            result.get("distances", [[]])[0],
        ):
            distance = float(distance)
            if distance <= float(self.cfg.get("max_cosine_distance", 0.8)):
                hits.append({"content": doc, "metadata": meta, "distance": distance})
        return hits


_default_store: OfflineKnowledgeStore | None = None
_store_lock = threading.Lock()


def get_knowledge_store() -> OfflineKnowledgeStore:
    """One store per process. The lock matters: the start-up warm-up and the first chat question can ask
    at the same time, and two ChromaDB clients opened together fail ("Could not connect to tenant")."""
    global _default_store
    if _default_store is None:
        with _store_lock:
            if _default_store is None:
                _default_store = OfflineKnowledgeStore()
    return _default_store
