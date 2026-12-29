"""Hybrid retrieval pipeline:
filters -> BM25 + vector -> RRF -> dedup -> optional reranker -> relevance gate -> top-k + sources."""
from __future__ import annotations

import logging
import re
import time
from pathlib import Path
from typing import Any

from app.knowledge.vector_store import get_knowledge_store
from src.settings.env import PROJECT_ROOT
from src.settings.loader import load_knowledge_config

from . import hybrid_search, reranker
from .bm25_search import index_for
from .deduplication import dedupe
from .metadata_filter import detect, matches
from .retrieval_validation import validate
from .rrf import fuse
from .schemas import FOUND, NOT_FOUND, RETRIEVAL_ERROR, Passage, RetrievalResult
from .source_references import attach_sources
from .vector_search import distances_for

log = logging.getLogger(__name__)

_RERANKER_RETRY_SECONDS = 300.0
_reranker_down_until = 0.0  # monotonic time before which a failed reranker is not tried again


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
    max_distance = max([gate["max_distance"], *(r["max_distance"] for r in gate.get("max_distance_for") or []
                                                if re.search("|".join(r["when_question_matches"]), query, re.IGNORECASE))])
    result.status, passages = validate(passages, bm25_ok=bm25_ok, vector_ok=vector_ok,
                                       max_distance=max_distance, bm25_min_score=gate["bm25_min_score"],
                                       max_passage_distance=gate.get("max_passage_distance"))
    if result.status == RETRIEVAL_ERROR:
        return _finish(_error(result, "both_searches_failed"), t0)
    result.passages = attach_sources(passages)[: top_k or cfg["final_top_k"]]
    if result.status == FOUND and not result.passages:
        result.status = NOT_FOUND  # every accepted passage lacked a traceable source
    result.passages = attach_sources(_add_next_chunks(store, result.passages, cfg))
    pinned = attach_sources(_pinned_sections(store, query, filters, cfg, {p.chunk_id for p in result.passages}))
    if pinned:
        result.passages += pinned
        result.status = FOUND
    return _finish(result, t0)


def _pinned_sections(store: Any, query: str, filters: dict[str, Any] | None, cfg: dict[str, Any],
                     have: set[str]) -> list:
    """Sections always sent for one kind of question, even when no passage is close enough.

    "Why does NETIQ push corrected PCI values to the network?" assumes something NETIQ never does, so no
    passage is close to it and the answer was "no documents matched". The Out of Scope section says NETIQ
    is read-and-reconcile only, which lets the answer correct the question.
    """
    rules = [r for r in cfg.get("pinned_sections") or []
             if re.search("|".join(r["when_question_matches"]), query, re.IGNORECASE)]
    if not rules:
        return []
    try:
        chunks = index_for(store, cfg["bm25"]["k1"], cfg["bm25"]["b"]).chunks
    except Exception as exc:
        log.warning("pinned_sections_unavailable", extra={"error_type": type(exc).__name__})
        return []
    return [Passage(chunk_id=cid, text=text, metadata=m, rrf_score=0.0)
            for r in rules for cid, text, m in chunks
            if cid not in have and m.get("source_file") == r["source_file"]
            and str(m.get("section") or "") == str(r["section"]) and matches(m, filters)]


def _add_next_chunks(store: Any, passages: list, cfg: dict[str, Any]) -> list:
    """Each of the top passages also brings the next chunks of its own section, right after it.

    A long section is cut into several chunks. The first one names the topic, so it is the one found,
    while the table or the later steps that answer the question sit in the chunks after it.
    """
    n, top = int(cfg.get("next_chunks", 0)), int(cfg.get("next_chunks_for_top", 0))
    if n <= 0 or top <= 0 or not passages:
        return passages
    try:  # the keyword index already holds every chunk in memory
        chunks = index_for(store, cfg["bm25"]["k1"], cfg["bm25"]["b"]).chunks
    except Exception as exc:  # no neighbours is better than no answer
        log.warning("next_chunks_unavailable", extra={"error_type": type(exc).__name__})
        return passages
    by_position = {_position(m): (cid, text, m) for cid, text, m in chunks}
    have = {p.chunk_id for p in passages}
    out = []
    for i, p in enumerate(passages):
        out.append(p)
        if i >= top or not isinstance(p.metadata.get("chunk"), int):
            continue
        file, section, chunk_no = _position(p.metadata)
        for step in range(1, n + 1):
            nxt = by_position.get((file, section, chunk_no + step))
            if nxt is None:
                break
            if nxt[0] not in have:
                have.add(nxt[0])
                out.append(Passage(chunk_id=nxt[0], text=nxt[1], metadata=nxt[2], rrf_score=0.0))
    return out


def _position(m: dict[str, Any]) -> tuple:
    """Where ingestion put a chunk: file, section (path, or title when there is no path), chunk number."""
    return m.get("source_file"), m.get("section_path") or m.get("section_title"), m.get("chunk")


def _rerank(query: str, passages: list, rcfg: dict[str, Any], scorer: reranker.Scorer | None,
            result: RetrievalResult) -> list:
    """Re-score with the cross-encoder when it is switched on; any failure keeps the RRF order."""
    global _reranker_down_until
    if not rcfg.get("enabled") or not passages:
        return passages
    if scorer is None and time.monotonic() < _reranker_down_until:
        return passages  # it failed a moment ago (e.g. model files missing): do not retry and log on every question
    t = time.perf_counter()
    try:
        if scorer is None:
            scorer = reranker.load(str(_project_path(rcfg["model_file"])),
                                   str(_project_path(rcfg["tokenizer_file"])), int(rcfg.get("max_length", 512)))
        return reranker.rerank(query, passages, scorer, int(rcfg.get("top_n", 20)))
    except Exception as exc:
        if scorer is None:
            _reranker_down_until = time.monotonic() + _RERANKER_RETRY_SECONDS
        # The reason says which file is missing on a machine without the reranker model folder.
        log.warning("reranker_failed", extra={"error_type": type(exc).__name__, "reason": str(exc)[:300]})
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
