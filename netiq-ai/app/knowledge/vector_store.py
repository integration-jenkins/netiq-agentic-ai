"""PDF -> chunk -> local Ollama embeddings -> persistent ChromaDB pipeline.

Only the two explicitly configured PDFs under data/knowledge are indexed.
"""
from __future__ import annotations

import hashlib
import logging
import threading
from collections import Counter
from pathlib import Path
from typing import Any

import httpx

from app.knowledge.docx_tables import table_records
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


def _paths() -> tuple[Path, Path]:
    cfg = _config()
    source_dir = (PROJECT_ROOT / cfg.get("source_dir", "data/knowledge")).resolve()
    db_dir = (PROJECT_ROOT / cfg.get("persist_directory", "data/chromadb")).resolve()
    allowed = cfg.get("documents", [])
    if not allowed:
        raise ValueError("No PDF documents configured in models.knowledge_index.documents")
    paths = []
    for name in allowed:
        path = (source_dir / str(name)).resolve()
        if source_dir not in path.parents or path.suffix.lower() != ".pdf":
            raise ValueError(f"Knowledge source must be a PDF inside data/knowledge: {name}")
        if not path.is_file():
            raise FileNotFoundError(f"Configured knowledge PDF not found: {path}")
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


class OfflineKnowledgeStore:
    """Persistent local vector store backed by the configured Ollama embedding model."""

    def __init__(self) -> None:
        self.cfg = _config()
        self.db_dir, self.pdf_paths = _paths()
        self.base_url = str(load_models_config().get("ollama_base_url", "http://127.0.0.1:11434")).rstrip("/")
        self.model = str(load_models_config().get("registry", {}).get("embedding", {}).get("tag", ""))
        if not self.model:
            raise ValueError("Embedding model tag missing from models.registry.embedding.tag")
        self.timeout = float(load_models_config().get("timeout_seconds", 60))
        try:
            import chromadb
            from chromadb.config import Settings
        except ImportError as exc:
            raise RuntimeError("chromadb is not installed; run `pip install -r requirements.txt`") from exc
        # Offline rule: ChromaDB must never try to send its anonymous usage statistics anywhere.
        self.client = chromadb.PersistentClient(path=str(self.db_dir), settings=Settings(anonymized_telemetry=False))
        self.collection = self.client.get_or_create_collection(
            name=str(self.cfg.get("collection", "netiq_manuals")),
            metadata={"hnsw:space": "cosine", "embedding_model": self.model},
        )

    def _embed(self, texts: list[str]) -> list[list[float]]:
        """Call Ollama's local embedding API; never downloads or calls a cloud service."""
        vectors: list[list[float]] = []
        with httpx.Client(timeout=self.timeout) as client:
            # /api/embed supports batching in current Ollama versions.
            for offset in range(0, len(texts), int(self.cfg.get("embedding_batch_size", 32))):
                batch = texts[offset: offset + int(self.cfg.get("embedding_batch_size", 32))]
                response = client.post(f"{self.base_url}/api/embed", json={"model": self.model, "input": batch})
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

    def ingest(self, *, force: bool = False) -> dict[str, Any]:
        chunk_size = int(self.cfg.get("chunk_size", 1100))
        overlap = int(self.cfg.get("chunk_overlap", 180))
        if chunk_size < 200 or overlap < 0 or overlap >= chunk_size:
            raise ValueError("Invalid chunk_size/chunk_overlap configuration")

        try:
            import fitz
        except ImportError as exc:
            raise RuntimeError("PyMuPDF is not installed; run `pip install -r requirements.txt`") from exc
        records: list[tuple[str, str, dict[str, Any]]] = []
        total_pages = table_chunks = 0
        skip_sections = self.cfg.get("skip_sections") or DEFAULT_SKIP_SECTIONS
        for pdf_path in self.pdf_paths:
            with fitz.open(pdf_path) as pdf:
                total_pages += len(pdf)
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

        if not records:
            raise RuntimeError("No extractable text found in the configured PDF documents")

        if force:
            self.client.delete_collection(str(self.cfg.get("collection", "netiq_manuals")))
            self.collection = self.client.get_or_create_collection(
                name=str(self.cfg.get("collection", "netiq_manuals")),
                metadata={"hnsw:space": "cosine", "embedding_model": self.model},
            )
        # Upsert makes re-runs idempotent; IDs are content-addressed.
        batch_size = int(self.cfg.get("upsert_batch_size", 64))
        for offset in range(0, len(records), batch_size):
            batch = records[offset:offset + batch_size]
            vectors = self._embed([r[1] for r in batch])
            self.collection.upsert(
                ids=[r[0] for r in batch],
                documents=[r[1] for r in batch],
                metadatas=[r[2] for r in batch],
                embeddings=vectors,
            )
        return {
            "status": "SUCCESS", "collection": self.collection.name,
            "embedding_model": self.model, "documents": len(self.pdf_paths),
            "pages": total_pages,
            "chunks_processed": len(records), "table_chunks": table_chunks, "vectors_stored": self.collection.count(),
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
