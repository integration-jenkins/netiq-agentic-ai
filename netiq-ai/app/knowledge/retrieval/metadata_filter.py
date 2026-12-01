"""Optional metadata filters, applied the same way to both searches before fusion."""
from __future__ import annotations

from typing import Any


def detect(query: str, aliases: dict[str, str]) -> dict[str, Any]:
    """A filter only when the question names exactly one document; never guessed otherwise.

    ponytail: document names only; add section filters once ingestion stores section metadata.
    """
    text = query.lower()
    files = {source_file for phrase, source_file in aliases.items() if phrase in text}
    return {"source_file": files.pop()} if len(files) == 1 else {}


def matches(metadata: dict[str, Any], filters: dict[str, Any] | None) -> bool:
    """True when every filter key has exactly that value in the chunk's metadata."""
    return not filters or all(metadata.get(key) == value for key, value in filters.items())


def to_chroma_where(filters: dict[str, Any] | None) -> dict[str, Any] | None:
    """The same filters as a ChromaDB `where` clause (None means no filter)."""
    if not filters:
        return None
    clauses = [{key: value} for key, value in filters.items()]
    return clauses[0] if len(clauses) == 1 else {"$and": clauses}
