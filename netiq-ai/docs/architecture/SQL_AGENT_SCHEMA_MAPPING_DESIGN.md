# NETIQ SQL Agent — Schema Mapping & Generation Design

## 1. Architecture Overview
1. **Unified Schema Registry (`src/schemas/sql_registry.py`, `app/sql/registry.py`)**: Reconciles `data_model.json`, `schema_map.json`, `table_mapping.json`, `source_manifest.json`, `reports_mapping.json`, and `configs/sql_domains/*.yaml` once into a cached, immutable `UnifiedSchemaRegistry`.
2. **Real SQL Allowlist (`configs/sql_allowlist.yaml`)**: Generated deterministically from the 63 verified SQL-eligible objects (`Allow` / `Allow (report view)` / `Allow (reference)`, `in_deployed_schema=True`, and verified `CircleScopeStrategy`).
3. **Readiness & Focused Selector (`app/sql/readiness_and_selector.py`)**: Checks mutation/unsupported rules, unresolved RAN fields, circle authorization (`UserContext`), domain readiness (`READY` vs `DOMAIN_METADATA_PENDING`), and emits a minimal focused schema DDL fragment + approved joins + business rules.
4. **Structured SQL Query Planner (`app/sql/planner.py`)**: Produces a typed `SQLQueryPlan` and compiles deterministic parameterized Oracle 19c SQL for supported operations (`LIST`, `COUNT`, `COUNT(DISTINCT SITE_ID)`, `GROUP_BY`, `TOP_N`, `COMPARE`, `FILTER`, approved `JOIN`s).
5. **Hybrid SQLAgent (`app/agents/sql_agent.py`)**: Uses Path A (deterministic) or Path B (`LLMClient.generate_sql()` with `qwen2.5-coder:7b`, `temperature=0.0`, 1 bounded repair), followed by `OracleSQLGuard.enforce_circle_scope()` and final `OracleSQLGuard.validate_query(..., bind_params=...)`.
6. **Domain Extensibility (`configs/sql_domains/`)**: New domains (FTTH, Wireline, MW/UBR) are onboarded by adding YAML domain configs and removing their `pending_domains.yaml` entry after metadata verification—no SQLAgent code rewrite required.
