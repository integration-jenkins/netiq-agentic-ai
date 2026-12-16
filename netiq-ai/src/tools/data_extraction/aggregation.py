"""Deterministic aggregation helpers for NETIQ report rows.

These helpers never infer totals beyond the rows supplied to them. Callers must
label results as partial whenever the source page/dataset is incomplete.
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Iterable


def count_by_field(rows: Iterable[dict[str, Any]], field: str, *, include_null: bool = False) -> list[dict[str, Any]]:
    """Return value-frequency rows for one field, sorted by descending count then value."""
    counts: Counter[str] = Counter()
    for row in rows:
        value = row.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            if include_null:
                counts["(blank)"] += 1
            continue
        counts[str(value)] += 1
    return [{"value": value, "recordCount": count} for value, count in
            sorted(counts.items(), key=lambda item: (-item[1], item[0].casefold()))]


def count_non_null_by_column(rows: Iterable[dict[str, Any]], columns: Iterable[str] | None = None) -> list[dict[str, Any]]:
    """Count non-empty values per column for the supplied rows only."""
    materialized = list(rows)
    names = list(columns) if columns is not None else list(dict.fromkeys(k for row in materialized for k in row))
    return [{"column": name, "nonEmptyCount": sum(
        1 for row in materialized
        if row.get(name) is not None and not (isinstance(row.get(name), str) and not row[name].strip())
    )} for name in names]


def sum_circle_counts(counts: Iterable[tuple[str, int]]) -> tuple[list[dict[str, Any]], int]:
    """Build circle/count rows and their overall sum; reject unknown/negative counts."""
    rows = []
    total = 0
    for circle, count in counts:
        if not isinstance(count, int) or count < 0:
            raise ValueError(f"Invalid total for circle {circle!r}: {count!r}")
        rows.append({"circle": circle, "recordCount": count})
        total += count
    return rows, total
