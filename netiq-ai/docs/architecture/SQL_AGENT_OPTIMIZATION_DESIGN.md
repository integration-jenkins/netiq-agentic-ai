# NETIQ SQL Agent — Optimization Design

## 1. Granular Lifecycle Profiling
- `SQLPerformanceProfile` (`src/schemas/sql_registry.py`) captures per-stage timings (`readiness_validation_ms`, `sql_planning_ms`, `cache_lookup_ms`, `deterministic_compile_ms`, `sql_validation_ms`, `circle_enforcement_ms`, `oracle_connect_ms`, `privilege_check_ms`, `sql_execution_ms`, `result_fetch_ms`, `response_composition_ms`, `generation_total_ms`, `execution_total_ms`, `end_to_end_ms`), `cache_hit`, `correlation_id`, and token counts.
- `SQLAgent.run()` emits `sql_agent_lifecycle` to `audit_log`; `src/observability/metrics.py` aggregates `sql_p50_ms`, `sql_p95_ms`, `sql_p99_ms`, `sql_avg_ms`, `sql_cache_hit_rate`, `sql_validation_rate`, `sql_repair_rate`, and `sql_db_avg_ms`.

## 2. Redundancy Elimination & Safe Template Cache
- `ChatService._process_chat_api_first()` caches the validated `IntentResult` by `request_id` for the lifetime of `process_chat()`, and `_sql_fallback()` pops and reuses it when normalized query text matches.
- `SQLPlanTemplateCache` (`app/sql/plan_cache.py`) caches only parameterized SQL templates keyed by normalized semantics, operations, `report_id`, selected objects, joins, circle arity, row limit, and `metadata_version` (`max_size=256`, `ttl=1800s`, `threading.RLock()`).
- User bind parameters and circle authorization are **never** cached; every cache hit recalculates `UserContext` circle binds and re-runs `OracleSQLGuard.validate_query(..., allowed_tables=selected_objects)`.

## 3. Focused Schema Cache, Oracle Semantics & Connection Pooling
- `_cached_focused_ddl()` (`app/sql/readiness_and_selector.py`) caches focused schema fragments via `@lru_cache(maxsize=128)`.
- `app/sql/planner.py` uses structured `IntentResult` entities first, supports `IS NOT NULL`, and uses `TRIM(col) IS NULL` for Oracle empty-string semantics.
- `OracleConnectionPool` (`src/adapters/oracle/connection.py`) provides bounded pooling (`min=1`, `max=4`, `POOL_GETMODE_TIMEDWAIT`, `ping()` health check, `rollback()` on release) while `run_read_only()` preserves `SET TRANSACTION READ ONLY` and `UNSAFE_PRIVILEGES_SQL` checks.

