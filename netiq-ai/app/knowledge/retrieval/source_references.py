"""Source references copied from ingestion metadata; a passage without a traceable source is dropped.

A source is traceable when it names its file and either a page (PDF) or a section (markdown)."""
from __future__ import annotations

import logging
from pathlib import Path

from .schemas import Passage, SourceReference

log = logging.getLogger(__name__)


def attach_sources(passages: list[Passage]) -> list[Passage]:
    kept: list[Passage] = []
    for p in passages:
        m = p.metadata
        if not m.get("source_file") or (m.get("page") is None and not m.get("section") and not m.get("section_title")):
            log.warning("source_metadata_missing", extra={"chunk_id": p.chunk_id})
            continue
        p.source = SourceReference(
            chunk_id=p.chunk_id,
            document_name=str(m.get("document_title") or Path(str(m["source_file"])).stem),
            source_file=str(m["source_file"]),
            page=int(m["page"]) if m.get("page") is not None else None,
            section=m.get("section"),
            section_title=m.get("section_title"),
        )
        kept.append(p)
    return kept
