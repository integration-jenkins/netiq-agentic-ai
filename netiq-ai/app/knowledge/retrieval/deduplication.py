"""Exact deduplication: RRF already merges equal chunk IDs; this drops repeated text."""
from __future__ import annotations

from .schemas import Passage


def dedupe(passages: list[Passage]) -> list[Passage]:
    """Keep the first (best-ranked) passage of each normalized text.

    ponytail: exact text only; add near-duplicate detection if the evaluation shows repeats hurting answers.
    """
    seen: set[str] = set()
    kept: list[Passage] = []
    for p in passages:
        key = " ".join(p.text.lower().split())
        if key not in seen:
            seen.add(key)
            kept.append(p)
    return kept
