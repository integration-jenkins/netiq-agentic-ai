"""Hybrid retrieval pipeline:
filters -> BM25 + vector -> RRF -> dedup -> optional reranker -> relevance gate -> top-k + sources."""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

from app.knowledge.vector_store import get_knowledge_store
from src.settings.env import PROJECT_ROOT
from src.settings.loader import load_knowledge_config

from . import hybrid_search, reranker
from .deduplication import dedupe
from .metadata_filter import detect
from .retrieval_validation import validate
from .rrf import fuse
from .schemas import FOUND, NOT_FOUND, RETRIEVAL_ERROR, RetrievalResult
from .source_references import attach_sources
from .vector_search import distances_for

log = logging.getLogger(__name__)


def retrieve(query: str, *, filters: dict[str, Any] | None = None, top_k: int | None = None,
             store: Any = None, config: dict[str, Any] | None = None,
             reranker_scorer: reranker.Scorer | None = None) -> RetrievalResult:
    """Find the passages that answer `query`, each with its source, or say why there are none.

    `filters` from the caller win; otherwise a document named in the question becomes the filter.
    """
    t0 = time.perf_counter()
    cfg = config or load_knowledge_config()["retrieval"]
    query = (query or "").strip()
    if not query:
        return _finish(RetrievalResult(NOT_FOUND, query, error="empty_query"), t0)
    try:
        store = store or get_knowledge_store()
    except Exception as exc:
        log.error("knowledge_index_unavailable", extra={"error_type": type(exc).__name__})
        return _finish(RetrievalResult(RETRIEVAL_ERROR, query, error="index_unavailable"), t0)

    filters = filters if filters is not None else detect(query, cfg.get("document_aliases") or {})
    hits = hybrid_search.run(store, query, filters, cfg)
    result = RetrievalResult(NOT_FOUND, query, filters=filters, timings_ms=dict(hits.timings_ms))
    bm25_ok, vector_ok = hits.bm25_error is None, hits.vector_error is None
    modes = cfg["degraded_modes"]
    if bm25_ok and not vector_ok:
        if not modes["allow_bm25_only"]:
            return _finish(_error(result, "vector_search_failed"), t0)
        result.degraded = "bm25_only"
    if vector_ok and not bm25_ok:
        if not modes["allow_vector_only"]:
            return _finish(_error(result, "bm25_search_failed"), t0)
        result.degraded = "vector_only"

    passages = dedupe(fuse(hits.bm25, hits.vector, cfg["fusion"]["rrf_k"], cfg["fusion"]["candidates"]))
    if vector_ok:  # keyword-only hits get their own distance, so the gate judges every passage the same way
        missing = [p for p in passages if p.vector_distance is None]
        try:
            found = distances_for(store.collection, [p.chunk_id for p in missing], hits.query_vector)
            for p in missing:
                p.vector_distance = found.get(p.chunk_id)
        except Exception as exc:  # those hits then stay without a distance and the gate drops them
            log.warning("vector_distance_lookup_failed", extra={"error_type": type(exc).__name__})
    passages = _rerank(query, passages, cfg.get("reranker") or {}, reranker_scorer, result)

    gate = cfg["validation"]
    result.status, passages = validate(passages, bm25_ok=bm25_ok, vector_ok=vector_ok,
                                       max_distance=gate["max_distance"], bm25_min_score=gate["bm25_min_score"])
    if result.status == RETRIEVAL_ERROR:
        return _finish(_error(result, "both_searches_failed"), t0)
    result.passages = attach_sources(passages)[: top_k or cfg["final_top_k"]]
    if result.status == FOUND and not result.passages:
        result.status = NOT_FOUND  # every accepted passage lacked a traceable source
    return _finish(result, t0)


def _rerank(query: str, passages: list, rcfg: dict[str, Any], scorer: reranker.Scorer | None,
            result: RetrievalResult) -> list:
    """Re-score with the cross-encoder when it is switched on; any failure keeps the RRF order."""
    if not rcfg.get("enabled") or not passages:
        return passages
    t = time.perf_counter()
    try:
        if scorer is None:
            scorer = reranker.load(str(_project_path(rcfg["model_file"])),
                                   str(_project_path(rcfg["tokenizer_file"])), int(rcfg.get("max_length", 512)))
        return reranker.rerank(query, passages, scorer, int(rcfg.get("top_n", 20)))
    except Exception as exc:
        log.warning("reranker_failed", extra={"error_type": type(exc).__name__})
        return passages
    finally:
        result.timings_ms["rerank_ms"] = round((time.perf_counter() - t) * 1000, 1)


def _project_path(path: str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else PROJECT_ROOT / p


def _error(result: RetrievalResult, code: str) -> RetrievalResult:
    result.status, result.error, result.passages = RETRIEVAL_ERROR, code, []
    return result


def _finish(result: RetrievalResult, t0: float) -> RetrievalResult:
    result.timings_ms["total_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    log.info("knowledge_search", extra={
        "question_chars": len(result.query),   # never the question text itself
        "status": result.status,
        "degraded": result.degraded,
        "filters": result.filters or None,
        "passages": len(result.passages),
        "error_code": result.error,
        **result.timings_ms,
    })
    return result
