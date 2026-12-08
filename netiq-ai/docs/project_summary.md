# NETIQ Agentic AI — Complete Project Summary, Architecture & Workflow

**Document Status:** Up to Date  
**System:** NETIQ Agentic AI (Offline Telecom Inventory & Network Intelligence Platform)  
**Backend:** Python, FastAPI, Pydantic v2, Ollama, SQLGlot, OpenPyXL  
**Frontend:** API-Driven Streamlit UI (reusable by React frontend)  

---

## 1. Project Overview

**NETIQ Agentic AI** is a fully offline, metadata-driven agentic AI assistant built to query, analyze, compare, and export telecom inventory and audit data from the **NETIQ** Java/Tomcat system across **RAN** (2G/4G/5G), **MW/UBR**, **FTTH**, **Wireline**, **AI**, and **Audit** domains.

It is engineered around four strict principles:
1. **Zero Hallucination & Grounded Answers:** Counts, tables, and KPIs come deterministically from backend data (`ReportPage` / `VerifiedResult`), while telecom SOP answers are grounded in verified local documents.
2. **Strict Security & Multi-Tenant Isolation:** Circle-level authorization, API allowlisting, Oracle 19c AST SQL validation, and NETIQ session-cookie login integration.
3. **100% Offline Operation:** Runs local LLMs and embeddings via **Ollama** (`127.0.0.1:11434`) with no external internet egress.
4. **API-Driven UI:** Streamlit communicates exclusively with FastAPI REST endpoints, enabling seamless reuse by the NETIQ React frontend.

---

## 2. Implemented Layers & Modules

### A. Configuration & Metadata Layer (`configs/`, `scripts/`, `src/settings/`)
- **Environment & Settings (`src/settings/env.py`, `.env`):** Pydantic v2 `Settings` managing `NETIQ_API_MODE` (`MOCK` vs `LIVE`), `NETIQ_API_BASE_URL` (`http://localhost:6062`), `OLLAMA_BASE_URL`, `DEFAULT_LLM_MODEL`, prompt/token limits, concurrency bounds, and `LIVE_SQL_EXECUTION_ENABLED=False`.
- **Fail-Closed Config Loader (`src/settings/loader.py`):** Cached YAML loaders for `limits.yaml`, `allowed_apis.yaml`, `models.yaml`, `api_routes.yaml`, and `reports/catalog.yaml`.
- **Report Metadata Catalog (`configs/reports/`, `scripts/generate_report_metadata.py`):** 57 report definitions extracted from the NETIQ workbook and cross-checked against the Java API inventory CSV, tracking independent verification statuses (`SOURCE_DERIVED`, `VERIFIED`, etc.).
- **API Allowlist (`configs/allowed_apis.yaml`, `src/adapters/netiq_http/allowed_api.py`):** Exact method + path-template allowlist blocking state-changing or arbitrary SQL endpoints.

### B. Security, Authentication & Session Layer (`src/security/`, `src/session/`)
- **NETIQ Login Integration (`src/security/netiq_login.py`):** Shares the browser's hostname session cookie (`JSESSIONID`) with the NETIQ backend (`6062`) to resolve the logged-in user and permitted circles, with configurable idle timeout (`SESSION_IDLE_TIMEOUT`).
- **API Auth & RBAC (`src/security/authentication.py`, `src/security/authorization.py`, `src/schemas/user.py`):** Validates bearer tokens / API keys when `ENFORCE_API_AUTH` is enabled and restricts developer/admin routes (`POST /v1/agents/test`, `GET /v1/metadata/models`).
- **Circle Isolation (`src/security/circle_access.py`):** Enforces server-side circle boundaries (`BR`, `DL`, `HR`, `MH`, etc.) so users cannot query unauthorized circles.
- **Oracle 19c SQL Guard (`src/security/sql_guard.py`):** Uses `sqlglot` (Oracle dialect) to enforce read-only `SELECT` statements, `APPROVED_SCHEMA` table/column allowlists, circle predicates, mandatory `FETCH FIRST n ROWS ONLY` / `ROWNUM` limits, and injection/comment blocking. Live SQL execution remains disabled by default.
- **Session & Result Stores (`src/session/chat_store.py`, `src/session/result_store.py`):** Tracks per-user chat history, follow-up state, and verified query snapshots (`VerifiedResult`) for server-side pagination and Excel export.

### C. Local LLM Infrastructure & Specialized Agents (`app/llms/`, `src/adapters/llm/`)
- **Ollama Adapter (`src/adapters/llm/provider.py`):** Async HTTPX client with connection pooling, `asyncio.Semaphore` concurrency limiting, token/latency metrics (`eval_tokens_per_second`, `total_duration_seconds`), and `/api/tags`, `/api/show`, `/api/ps` inspection.
- **Strict Model Identity Verification (`app/llms/model_registry.py`, `app/llms/model_manager.py`):** Inspects physical model architecture, parameter count, quantization, capabilities, and digests on startup, assigning `VERIFIED`, `IDENTITY_MISMATCH`, `MODEL_NOT_FOUND`, `CAPABILITY_MISMATCH`, `UNAPPROVED_MODEL`, or `VERIFICATION_UNAVAILABLE`.
  - **Primary Model (`intent_classifier`, `report_selector`, `orchestrator_planner`, `knowledge_agent`):** `qwen3:4b-instruct-2507-q4_K_M` (`qwen3`, `4.0B`, `Q4_K_M`).
  - **Embedding Model (`knowledge_retriever`):** `qwen3-embedding:0.6b` (`qwen3`, `595.78M`, `Q8_0`, `1024` dimensions).
  - **SQL Specialist (`sql_agent`, optional):** `qwen2.5-coder:7b` (`qwen2`, `7.6B`, `Q4_K_M`).
- **Knowledge Agent (`app/llms/knowledge_agent.py`):** Retrieval-grounded SOP answering with deterministic numerical threshold evaluation (e.g., `SOP-RAN-402`: availability `< 98.5%` $\to$ `Severity-2`) and anti-hallucination verification.
- **Report Selector (`app/llms/report_selector.py`):** Matches user queries against `configs/reports/catalog.yaml`, returning `MATCH`, `AMBIGUOUS`, or `NO_MATCH`.
- **Embedding Validator (`app/llms/embedding_validator.py`):** Detects vector dimensions dynamically (`1024`), validates finite floats, prevents mixing embeddings from different models/digests, and rebuilds local index metadata (`data/indexes/knowledge_index_meta.json`).

### D. Orchestration, Data Retrieval & Response Standardization (`app/orchestrator/`, `src/tools/`, `src/adapters/netiq_http/`)
- **Chat Orchestrator (`app/orchestrator/chat_service.py`):** Routes incoming questions across Export intents, Multi-Circle Comparisons, Follow-Up Filters, Knowledge Lookup, and Report Retrieval, returning a unified `ChatResponse` with `MetricCard`, `TablePayload`, `SourceReference`, `ExportInfo`, and `execution_time_ms`.
- **Structured Planner (`app/orchestrator/planner.py`, `src/schemas/execution_plan.py`):** Validates multi-step `ExecutionPlan` objects (tool allowlists, catalog report IDs, acyclic dependencies, circle permissions, max 5 steps).
- **NETIQ HTTP Client & Response Adapters (`src/adapters/netiq_http/client.py`, `response_adapters.py`):** Supports `MOCK` (local JSON fixtures in `data/fixtures/`) and `LIVE` (gated by `allowed_apis.yaml`), normalizing raw payloads into `ReportPage`.
- **Deterministic Retrieval & Verification (`src/tools/data_extraction/retrieval.py`, `app/orchestrator/verify.py`, `compose.py`):** Enforces bounded pagination, rejects contradictory counts, and enforces `MOCK` provenance honesty.
- **Streaming Excel Export (`src/tools/export/excel.py`):** Uses OpenPyXL `write_only=True` to export full verified results with a `Metadata` provenance sheet, automatic sheet splitting, formula-injection sanitization, path-traversal guards, and TTL cleanup.

### E. FastAPI Backend (`src/api/`)
All routes are declared in `configs/api_routes.yaml` and wired in `src/api/app.py`:
- `GET /health` & `GET /health?details=true` — Liveness and subsystem diagnostics.
- `POST /v1/chat` — Main conversational orchestration endpoint.
- `GET /v1/metadata/{circles,domains,reports,reports/{id},agents,models}` — Dynamic metadata and developer-gated verified model inventory.
- `POST /v1/reports/query` & `GET /v1/results/{result_id}` — Direct report query and paginated verified-result slicing.
- `POST /v1/export` & `GET /v1/export/{file_id}` — Excel generation and secure download.
- `POST /v1/inference` & `POST /v1/agents/test` — Secured LLM inference and developer/admin agent testing.
- `GET/POST /v1/conversations*` — Logged-in user conversation persistence and history.

### F. Streamlit UI (`ui/streamlit/`)
- **Entrypoint (`app.py`, `config.py`, `api_client.py`, `session_manager.py`):** Login gate (`components/login_panel.py` checking `6062` session cookie), header with backend/environment/`MOCK` vs `LIVE` status, and HTTPX API client.
- **Modular Components (`components/`):** Dynamic `sidebar.py` (circles, domains, reports), `chat_panel.py` (chat history, follow-ups, example prompts), `metric_cards.py`, `data_table.py` (`st.dataframe` + server-side pagination/search), `charts.py`, `source_panel.py`, `export_panel.py` (`st.download_button`), and `error_panel.py`.
- **Pages (`pages/`):** `1_Agent_Testing.py` (individual agent & `/v1/inference` testing) and `2_System_Health.py` (subsystem health dashboard).

---

## 3. End-to-End Request Flow

```text
1. User logs into NETIQ (http://127.0.0.1:6062) -> browser receives session cookie.
2. User opens Streamlit UI (http://127.0.0.1:8501) on the same hostname.
   └─ login_panel.py forwards browser cookies -> FastAPI verifies user via 6062.
3. Sidebar loads authorized Circles, Domains, and Reports via GET /v1/metadata/*.
4. User submits a question in Chat Panel -> POST /v1/chat.
   ├─ ChatService checks circle authorization & session follow-up context.
   ├─ Routes to KnowledgeAgent (SOPs/glossary), Comparison, Follow-Up Filter,
   │  Export, or ReportSelector -> ReportRetrievalService.
   ├─ ReportRetrievalService fetches data:
   │  ├─ MOCK mode: loads approved synthetic fixture from data/fixtures/.
   │  └─ LIVE mode: calls allowlisted NETIQ 6062 API (only if VERIFIED).
   ├─ Full verified rows + metadata saved in ResultStore -> returns resultId.
   └─ ChatResponse returned with answer, metrics, table (page 0), sources, export.
5. Streamlit renders KPI cards, dynamic table, charts, and source provenance.
   ├─ Paging / searching table calls GET /v1/results/{resultId}?page=N&size=S.
   └─ Clicking Export calls POST /v1/export -> GET /v1/export/{fileId}.
```

---

## 4. Verification & Startup

### Automated Tests
All 139 tests across `tests/unit/`, `tests/security/`, `tests/workflow/`, `tests/failure/`, and `tests/benchmark/` were executed:
- **138 passed, 1 skipped** (`tests/e2e/test_sample_e2e.py::test_health_endpoint`, requires live standalone server), **0 failed**.

### Local Startup Commands (from repository root `D:\PROJECTS\NETQ GIT\netiq-agentic-ai`)
1. **Start NETIQ Java/Tomcat Backend:** running on port `6062` (`http://127.0.0.1:6062`).
2. **Start Ollama Daemon:** running on port `11434` (`http://127.0.0.1:11434`).
3. **Start FastAPI Backend:**
   ```powershell
   python -m uvicorn src.api.app:app --app-dir netiq-ai --host 127.0.0.1 --port 8000
   ```
4. **Start Streamlit UI:**
   ```powershell
   streamlit run netiq-ai/ui/streamlit/app.py --server.address 127.0.0.1 --server.port 8501
   ```
