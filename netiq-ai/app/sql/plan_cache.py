"""Thread-safe, bounded SQL query template cache (Step 6).

Caches ONLY parameterized Oracle SQL templates and metadata provenance—NEVER user-specific
bind values, authenticated circle permissions, or live result rows.
Every cache hit recalculates effective circle scope and re-runs OracleSQLGuard validation.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CachedSQLTemplate:
    sql_template: str
    generation_path: str
    report_id: str | None
    selected_objects: tuple[str, ...]
    model_used: str | None
    metadata_version: str
    created_at: float


class SQLPlanTemplateCache:
    """Bounded LRU + TTL cache for parameterized SQL templates."""

    def __init__(self, *, max_size: int = 256, ttl_seconds: float = 1800.0) -> None:
        self._max_size = max(1, max_size)
        self._ttl_seconds = max(1.0, ttl_seconds)
        self._lock = threading.RLock()
        self._entries: OrderedDict[tuple[Any, ...], CachedSQLTemplate] = OrderedDict()
        self._hits = 0
        self._misses = 0

    @staticmethod
    def build_key(
        *,
        normalized_question: str,
        operations: tuple[str, ...],
        report_id: str | None,
        selected_objects: tuple[str, ...],
        join_ids: tuple[str, ...],
        filters: tuple[Any, ...],
        circle_arity: int,
        row_limit: int,
        metadata_version: str,
        policy_version: str = "v1",
    ) -> tuple[Any, ...]:
        return (
            " ".join(normalized_question.lower().split()),
            operations,
            report_id or "",
            selected_objects,
            join_ids,
            filters,
            circle_arity,
            row_limit,
            metadata_version,
            policy_version,
        )

    def get(self, key: tuple[Any, ...], *, metadata_version: str) -> CachedSQLTemplate | None:
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                self._misses += 1
                return None
            if entry.metadata_version != metadata_version or (now - entry.created_at) > self._ttl_seconds:
                self._entries.pop(key, None)
                self._misses += 1
                return None
            self._entries.move_to_end(key)
            self._hits += 1
            return entry

    def put(self, key: tuple[Any, ...], entry: CachedSQLTemplate) -> None:
        with self._lock:
            self._entries[key] = entry
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_size:
                self._entries.popitem(last=False)

    def invalidate_all(self) -> None:
        with self._lock:
            self._entries.clear()

    def stats(self) -> dict[str, Any]:
        with self._lock:
            total = self._hits + self._misses
            return {
                "size": len(self._entries),
                "max_size": self._max_size,
                "ttl_seconds": self._ttl_seconds,
                "hits": self._hits,
                "misses": self._misses,
                "hit_rate": round(self._hits / total, 4) if total else 0.0,
            }


default_sql_plan_cache = SQLPlanTemplateCache()

