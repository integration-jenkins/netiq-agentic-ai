"""Relevance gate: decide FOUND / NOT_FOUND / RETRIEVAL_ERROR before anything reaches the LLM.

The RRF score only says where a chunk ranked, not whether it answers the question, so the gate
checks each passage's own signal: cosine distance when vector search worked, else the BM25 score.

ponytail: PARTIAL is not decided here (it needs answer-level judgement); the Knowledge Agent
already says when the passages cover only part of the question.
"""
from __future__ import annotations

from .schemas import FOUND, NOT_FOUND, RETRIEVAL_ERROR, Passage


def validate(passages: list[Passage], *, bm25_ok: bool, vector_ok: bool,
             max_distance: float, bm25_min_score: float) -> tuple[str, list[Passage]]:
    if not bm25_ok and not vector_ok:
        return RETRIEVAL_ERROR, []
    if vector_ok:
        kept = [p for p in passages if p.vector_distance is not None and p.vector_distance <= max_distance]
    else:
        kept = [p for p in passages if p.bm25_score is not None and p.bm25_score > bm25_min_score]
    return (FOUND, kept) if kept else (NOT_FOUND, [])
