"""Data shapes shared by the retrieval stages."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

FOUND = "FOUND"
NOT_FOUND = "NOT_FOUND"
RETRIEVAL_ERROR = "RETRIEVAL_ERROR"


@dataclass(frozen=True)
class Candidate:
    """One chunk returned by a single search (BM25 or vector)."""

    chunk_id: str
    text: str
    metadata: dict[str, Any]
    rank: int      # 1 = best, within its own search
    score: float   # BM25 score (higher is better) or cosine distance (lower is better)


@dataclass(frozen=True)
class SourceReference:
    """Where a passage came from, copied from ingestion metadata (never guessed)."""

    chunk_id: str
    document_name: str
    source_file: str
    page: int | None = None            # PDF sources only; markdown sources have no pages
    section: str | None = None         # heading number, e.g. "4.1.2.2"
    section_title: str | None = None   # heading text, e.g. "How to use it"


@dataclass
class Passage:
    """One chunk after fusion, with what each search said about it."""

    chunk_id: str
    text: str
    metadata: dict[str, Any]
    rrf_score: float
    bm25_rank: int | None = None
    bm25_score: float | None = None
    vector_rank: int | None = None
    vector_distance: float | None = None
    rerank_score: float | None = None
    source: SourceReference | None = None


@dataclass
class RetrievalResult:
    status: str                       # FOUND | NOT_FOUND | RETRIEVAL_ERROR
    query: str
    passages: list[Passage] = field(default_factory=list)
    degraded: str | None = None       # "bm25_only" | "vector_only" when one search failed
    error: str | None = None          # safe error code for logs, never a stack trace
    filters: dict[str, Any] = field(default_factory=dict)
    timings_ms: dict[str, float] = field(default_factory=dict)

    @property
    def sources(self) -> list[SourceReference]:
        return [p.source for p in self.passages if p.source is not None]
