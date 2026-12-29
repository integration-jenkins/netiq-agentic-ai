# NETIQ SQL Agent — Optimization Report

## 1. Files Added & Modified
- **Added:** `app/sql/plan_cache.py`, `data/benchmarks/sql_optimization_dataset.json`, `tests/unit/test_sql_agent_optimization.py`, and Step 12 deliverables in `docs/architecture/`.
- **Modified:** `src/schemas/sql_registry.py`, `src/observability/metrics.py`, `app/orchestrator/chat_service.py`, `app/sql/readiness_and_selector.py`, `app/sql/planner.py`, `src/adapters/oracle/connection.py`, `src/adapters/oracle/read_only.py`, `src/security/sql_guard.py`, `app/agents/sql_agent.py`, `src/api/routes/agents.py`.

## 2. Measured Before vs After (20-Question Dataset)
| Metric | Baseline | Optimized | Change |
|---|---:|---:|---|
| Success Count (of 20) | 17 | 18 (100% of 18 answerable) | +1 (0 LLM timeouts) |
| Deterministic / Cache | 17 | 18 (16 DET + 2 CACHE) | 0 LLM calls needed |
| LLM Calls | 1 | 0 | -100% |
| Average Latency | 396.987 ms | 235.706 ms | -40.6% |
| P95 / P99 Latency | 2,197.276 ms | 434.296 ms | **5.06x faster** |
| Cache Hits (on 2 repeats) | 0 | 2 | 100% repeat hit rate |

## 3. Security & Regression Verification
- **Offline Test Suite (`pytest_sql_optimization_output.txt`):** `190 passed in 25.65s` (0 failures), covering cache isolation (no auth leakage), `allowed_tables` context enforcement, `OracleConnectionPool` lifecycle, mocked `run()` profiling, zero duplicate NLU in `ChatService._sql_fallback()`, Oracle `TRIM IS NULL` semantics, all 15 RAN evaluation questions, all SQL security guard tests, benchmark dataset, circle-code tests, and API smoke tests.
- **Live DB Status:** `LIVE_SQL_EXECUTION_ENABLED` remains `false`; no live Oracle database was connected.

