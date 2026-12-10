"""Vector search through the existing knowledge store: same Ollama embedding, same ChromaDB collection."""
from __future__ import annotations

import math
import threading
from collections import OrderedDict
from typing import Any, Sequence

from .metadata_filter import to_chroma_where
from .schemas import Candidate


def query_text(query: str, instruction: str = "") -> str:
    """The text that gets embedded for a question: Qwen3's task prefix only when one is configured."""
    return f"Instruct: {instruction}\nQuery: {query}" if instruction else query


_EMBED_CACHE_SIZE = 256
_embed_lock = threading.Lock()


def embed_query(store: Any, query: str, instruction: str = "") -> list[float]:
    """Embed the question with the store's own embedding call.

    The same question (a retry, a repeated dashboard question) is embedded once: the vector depends only on
    the text and the embedding model, so re-ingesting documents does not make it stale. The cache lives on
    the store object, so two stores never share vectors.
    """
    text = query_text(query, instruction)
    cache = getattr(store, "_query_vectors", None)
    if cache is None:
        cache = OrderedDict()
        try:
            store._query_vectors = cache
        except AttributeError:  # a store that cannot take attributes: just no cache
            return list(store._embed([text])[0])
    with _embed_lock:
        hit = cache.get(text)
        if hit is not None:
            cache.move_to_end(text)
            return list(hit)
    vector = list(store._embed([text])[0])  # outside the lock: the call takes tens of ms
    with _embed_lock:
        cache[text] = vector
        while len(cache) > _EMBED_CACHE_SIZE:
            cache.popitem(last=False)
    return list(vector)


def query_by_vector(collection: Any, vector: Sequence[float], top_n: int,
                    filters: dict[str, Any] | None = None) -> list[Candidate]:
    res = collection.query(query_embeddings=[list(vector)], n_results=top_n, where=to_chroma_where(filters),
                           include=["documents", "metadatas", "distances"])
    rows = zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0])
    return [Candidate(chunk_id=i, text=doc or "", metadata=dict(m or {}), rank=rank, score=float(dist))
            for rank, (i, doc, m, dist) in enumerate(rows, start=1)]


def search(store: Any, query: str, top_n: int, filters: dict[str, Any] | None = None,
           instruction: str = "") -> tuple[list[Candidate], list[float]]:
    vector = embed_query(store, query, instruction)
    return query_by_vector(store.collection, vector, top_n, filters), vector


def distances_for(collection: Any, ids: list[str], vector: Sequence[float]) -> dict[str, float]:
    """Cosine distance (as ChromaDB reports it) for chunks the vector search did not return."""
    if not ids:
        return {}
    got = collection.get(ids=ids, include=["embeddings"])
    return {i: cosine_distance(e, vector) for i, e in zip(got["ids"], got["embeddings"])}


def cosine_distance(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(float(x) * float(y) for x, y in zip(a, b))
    norm = math.sqrt(sum(float(x) ** 2 for x in a)) * math.sqrt(sum(float(y) ** 2 for y in b))
    return 1.0 - dot / norm if norm else 1.0
