# NETIQ SQL Agent — Implementation Report

## 1. Files Added
- `src/schemas/sql_registry.py`: Typed Pydantic v2 contracts (`UnifiedSchemaRegistry` models, `SchemaReadinessResult`, `SQLQueryPlan`, `SQLAgentResult`).
- `app/sql/__init__.py` & `app/sql/registry.py`: Metadata reconciliation, cached registry loader, and `write_sql_allowlist_yaml()`.
- `app/sql/readiness_and_selector.py`: Circle scope resolver, domain readiness checker, and focused RAN schema selector.
- `app/sql/planner.py`: `build_sql_query_plan()` and `compile_deterministic_oracle_sql()`.
- `configs/sql_domains/ran.yaml` & `configs/sql_domains/pending_domains.yaml`: Configuration-driven RAN mappings/relationships/rules and pending domain gates.
- `tests/unit/test_sql_agent_schema_mapping.py` & `tests/security/test_sql_agent_security.py`: Automated mapping, 15-question evaluation, and security test suites.

## 2. Files Modified
- `configs/sql_allowlist.yaml`: Replaced 5 synthetic placeholder tables with 63 verified NETIQ Oracle objects and physical columns.
- `app/agents/sql_agent.py`: Implemented `SQLAgent.generate()` hybrid deterministic + LLM pipeline (`live_execution=False`).
- `src/security/sql_guard.py`: Added alias-aware column resolution, `SELECT *` rejection, `UNION`/set-op rejection, `CIRCLE_ID` / `REFERENCE_PUBLIC` support, bind-placeholder circle validation, and `OracleSQLGuard.enforce_circle_scope()`.
- `src/api/routes/agents.py`: Updated `sql_agent` branch in `POST /v1/agents/test` to run `IntentUnderstandingService` + `SQLAgent.generate()`.
- `tests/security/test_sql_guard_rules.py`, `tests/security/test_sql_guard_security.py`, `tests/benchmark/test_netiq_benchmark_dataset.py`, `tests/unit/test_circle_codes.py`: Added isolated synthetic-table test fixtures so legacy tests pass without keeping synthetic tables in `configs/sql_allowlist.yaml`.

## 3. Security & Execution Guarantees
- `LIVE_SQL_EXECUTION_ENABLED` remains `false`; no Oracle connection is ever opened.
- Circle authorization is derived solely from trusted `UserContext` (`src/security/authentication.py`), never from LLM output.
- All SQL values use named Oracle bind parameters (`:circle_1`, `:vendor`, `:node_type`, `:tech_4g`).
