"""Reciprocal Rank Fusion: merge the two ranked lists by chunk ID using rank positions only."""
from __future__ import annotations

from .schemas import Candidate, Passage


def fuse(bm25: list[Candidate], vector: list[Candidate], k: int = 60, limit: int = 20) -> list[Passage]:
    """RRF(d) = sum of 1 / (k + rank) over the lists that contain d; raw scores are never compared."""
    passages: dict[str, Passage] = {}
    for c in bm25:
        p = passages.setdefault(c.chunk_id, Passage(c.chunk_id, c.text, c.metadata, 0.0))
        p.rrf_score += 1 / (k + c.rank)
        p.bm25_rank, p.bm25_score = c.rank, c.score
    for c in vector:
        p = passages.setdefault(c.chunk_id, Passage(c.chunk_id, c.text, c.metadata, 0.0))
        p.rrf_score += 1 / (k + c.rank)
        p.vector_rank, p.vector_distance = c.rank, c.score
    return sorted(passages.values(), key=lambda p: -p.rrf_score)[:limit]
