"""Run BM25 and vector search side by side; a failure in one search never stops the other."""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from . import vector_search
from .bm25_search import index_for
from .schemas import Candidate

log = logging.getLogger(__name__)


@dataclass
class HybridHits:
    bm25: list[Candidate] = field(default_factory=list)
    vector: list[Candidate] = field(default_factory=list)
    query_vector: list[float] | None = None
    bm25_error: str | None = None     # exception type name, never its message
    vector_error: str | None = None
    timings_ms: dict[str, float] = field(default_factory=dict)


def run(store: Any, query: str, filters: dict[str, Any] | None, cfg: dict[str, Any]) -> HybridHits:
    hits = HybridHits()
    bm25_cfg, vec_cfg = cfg["bm25"], cfg["vector"]

    # The index reads ChromaDB, so build it before the vector query starts in the other thread.
    t = time.perf_counter()
    try:
        index = index_for(store, bm25_cfg["k1"], bm25_cfg["b"])
    except Exception as exc:
        index, hits.bm25_error = None, type(exc).__name__
        log.warning("bm25_index_unavailable", extra={"error_type": hits.bm25_error})

    with ThreadPoolExecutor(max_workers=1) as pool:
        t_vec = time.perf_counter()
        future = pool.submit(vector_search.search, store, query, vec_cfg["top_n"], filters,
                             vec_cfg.get("query_instruction") or "")
        if index is not None:
            hits.bm25 = index.search(query, bm25_cfg["top_n"], filters)
        hits.timings_ms["bm25_ms"] = round((time.perf_counter() - t) * 1000, 1)
        try:
            hits.vector, hits.query_vector = future.result()
        except Exception as exc:
            hits.vector_error = type(exc).__name__
            log.warning("vector_search_failed", extra={"error_type": hits.vector_error})
        hits.timings_ms["vector_ms"] = round((time.perf_counter() - t_vec) * 1000, 1)
    return hits
