"""Deterministic duplicate-value analysis for NETIQ report rows.

The function operates only on the rows it receives. The caller must not claim
that results cover the complete report unless every page was retrieved.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable


def find_duplicate_values(
    rows: Iterable[dict[str, Any]],
    *,
    fields: Iterable[str] | None = None,
    case_insensitive: bool = True,
) -> list[dict[str, Any]]:
    """Return duplicate value groups per field, including exact row occurrence counts."""
    materialized = list(rows)
    names = list(fields) if fields is not None else list(dict.fromkeys(k for row in materialized for k in row))
    results: list[dict[str, Any]] = []
    for field in names:
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        display: dict[str, Any] = {}
        for row in materialized:
            value = row.get(field)
            if value is None or (isinstance(value, str) and not value.strip()):
                continue
            key = str(value).strip().casefold() if case_insensitive else str(value).strip()
            groups[key].append(row)
            display.setdefault(key, value)
        for key, occurrences in groups.items():
            if len(occurrences) > 1:
                results.append({
                    "column": field,
                    "value": display[key],
                    "occurrences": len(occurrences),
                    "duplicateRows": occurrences,
                })
    return sorted(results, key=lambda item: (-item["occurrences"], item["column"], str(item["value"]).casefold()))
