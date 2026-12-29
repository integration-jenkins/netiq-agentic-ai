# NETIQ SQL Agent — Optimization Analysis

## 1. Existing Bottlenecks & Findings (Step 1)
1. **Redundant NLU Execution:** `ChatService._process_chat_api_first()` executed `self.intent_service.understand(...)`, and `ChatService._sql_fallback()` executed `self.intent_service.understand(...)` a second time for the exact same request.
2. **Incomplete Deterministic Coverage:** Verified `IS NOT NULL` predicates (e.g. `"Show 4G cells where TAC is not null in Delhi"`) were rejected by `_rules_leave_out_a_condition()` because `"where"` and `"not"` triggered regex exclusions, forcing an unnecessary `qwen2.5-coder:7b` LLM call.
3. **Oracle Empty-String Bug:** `planner.py` emitted `TRIM(col) = ''`, which always evaluates to `UNKNOWN` in Oracle 19c (where `''` is `NULL`) instead of `TRIM(col) IS NULL`.
4. **No SQL Plan Template Caching:** Repeated equivalent queries re-ran deterministic compilation and/or LLM generation every time.
5. **Unbounded Schema DDL Serialization:** `_build_focused_ddl()` rebuilt the DDL prompt string on every call instead of caching by `(objects, columns, relationships, rules, metadata_version)`.
6. **Missing Granular Profiling & Diagnostic Bug:** `SQLAgentResult.total_latency_ms` only measured `generate()`, not `run()` (Oracle connect, privilege checks, execution, fetch, response composition). `POST /v1/agents/test` hardcoded `"live_execution": False` even when `SQLAgent.run()` was invoked.
7. **Unpooled Oracle Connections:** `src/adapters/oracle/connection.py` opened a new Oracle connection per query without a bounded session pool.

## 2. Architectural Conflict Flagged
- `ChatService._wants_sql_fallback()` allows an API-first `REPORT` miss (when `live_sql_execution_enabled=True`) to fall back to `SQLAgent.run()`. Per approved architecture boundaries, failed Report API calls should not silently fall back to SQL in production without explicit routing approval. Existing behavior was preserved without expanding fallback scope, and authorization/business-rule refusals remain strictly enforced.

