# WBS 3.3 — Read-Only Technical Analysis: Intent Detection & Entity Extraction

**Task:** WBS 3.3 — Implement routing logic: Intent detection and entity extraction  
**Status:** Read-Only Analysis Complete  
**Last Updated:** December 2026  

---

## A. Current Implementation Summary

1. **Intent Classification:**
   - **LLM-based classifier exists** in `LLMClient.classify_intent()` (`app/llms/llm_client.py`), backed by `INTENT_CLASSIFICATION_SYSTEM_PROMPT` (`app/llms/prompts.py`) and `qwen3:4b-instruct-2507-q4_K_M` (`configs/models.yaml`). It returns an unstructured `LLMResult` whose `response_text` is expected to be one of four labels: `REPORT`, `SQL`, `KNOWLEDGE`, or `COMPARISON`.
   - **However, `ChatService.process_chat()` (`app/orchestrator/chat_service.py`) does NOT call `LLMClient.classify_intent()`**. Instead, `ChatService` uses deterministic keyword/regex heuristics (`_handle_guardrails`, `"export"`, `"compare"`, `"show only "`, `_KNOWLEDGE_QUESTION`, `_UI_NAVIGATION`, `_RULE_QUESTION`, and `default_report_selector.select_report()`).
   - `app/agents/intent_classifier.py`, `app/orchestrator/routing.py`, `app/orchestrator/graph.py`, `app/orchestrator/state.py`, and `configs/routing.yaml` (`routes: []`) are **placeholders**.

2. **Entity Extraction & Normalization:**
   - **Dedicated entity extraction (`app/orchestrator/entities.py`) is a 1-line docstring placeholder.** No unified `ExtractedEntities` Pydantic schema exists.
   - **Circle extraction is duplicated across three places** with inconsistent alias coverage:
     1. `src/session/identity.py` (`_ALIASES`, `normalize_circle`, `circles_in_text`) — full NETIQ `SecurityUtils.CIRCLE_ALIASES` mapping (all 22+ circles, e.g., `KARNATAKA -> KK`, `MUMBAI -> MU`, `UPE -> UE`, plus a comment noting it is temporary until Task 3.3).
     2. `app/orchestrator/chat_service.py` (`_CIRCLE_ALIASES`, `_extract_circles_from_text`) — partial/inconsistent subset (maps `mumbai -> MH` instead of `MU`, `karnataka -> KA` instead of `KK`, `punjab -> PB`).
     3. `app/orchestrator/planner.py` (`create_plan`) — hardcoded 7-item list `["DL", "MH", "BR", "PUNJAB", "BIHAR", "MUMBAI", "DELHI"]`.
   - **Vendors, technologies (2G/4G/5G/MW/FTTH/Wireline), and report codes** have **no dedicated entity extractor**:
     - Follow-up vendor filtering in `ChatService._handle_followup_filter()` only strips `"show only "` / `"filter "` prefixes via regex and performs substring matching across all row values.
     - Technologies and report keywords are scored ad-hoc inside `ReportSelector.select_report()` (`app/llms/report_selector.py`).

3. **Execution Planner (`OrchestrationPlanner`):**
   - `OrchestrationPlanner` (`app/orchestrator/planner.py`) produces and validates `ExecutionPlan` (`src/schemas/execution_plan.py`), but **is not invoked by `ChatService`**—it is only used by `POST /v1/agents/test` (`src/api/routes/agents.py`) and unit/benchmark tests.

4. **LLM Structured Output:**
   - `OllamaProvider.generate()` (`src/adapters/llm/provider.py`) already supports Ollama's `format` parameter (e.g., `format="json"`) and `think` parameter, **but `LLMClient.generate_completion()` and `LLMClient.classify_intent()` do not expose `format`**, and no JSON-schema-enforced extraction method exists yet.

---

## B. Exact Relevant File Paths, Class Names, Function Names & Line Numbers

| Area | File Path | Symbol / Function | Lines | Role / Status |
| :--- | :--- | :--- | :--- | :--- |
| **API Entry** | `src/api/routes/chat.py` | `chat()` | `L11-L34` | Authenticates caller, merges `user_permitted_circles`, delegates to `default_chat_service.process_chat()` |
| **Chat Orchestrator** | `app/orchestrator/chat_service.py` | `_CIRCLE_ALIASES` | `L52-L67` | Partial circle alias map (differs from `identity.py`) |
| | `app/orchestrator/chat_service.py` | `_extract_circles_from_text()` | `L111-L120` | Token-based circle extraction |
| | `app/orchestrator/chat_service.py` | `ChatService.process_chat()` | `L466-L610+` | Main heuristic routing (guardrails $\to$ export $\to$ compare $\to$ follow-up $\to$ knowledge $\to$ circle auth $\to$ report selector) |
| | `app/orchestrator/chat_service.py` | `ChatService._handle_followup_filter()` | `L867-L952` | Regex prefix-stripping for follow-up filter term |
| **Circle Identity** | `src/session/identity.py` | `_ALIASES`, `normalize_circle()`, `circles_in_text()` | `L29-L70` | Canonical `SecurityUtils.CIRCLE_ALIASES` mapping & regex extractor (marked temporary until Task 3.3) |
| **Report Selector** | `app/llms/report_selector.py` | `ReportSelector.select_report()`, `ReportSelectionResult` | `L20-L150+` | Deterministic keyword/domain scorer against `configs/reports/catalog.yaml` (`MATCH` / `AMBIGUOUS` / `NO_MATCH`) |
| **Execution Planner** | `app/orchestrator/planner.py` | `OrchestrationPlanner.validate_plan()`, `create_plan()` | `L27-L180` | Produces & validates `ExecutionPlan` (unused by `ChatService`) |
| **LLM Client & Prompts** | `app/llms/llm_client.py` | `LLMClient.generate_completion()`, `classify_intent()`, `select_report()`, `generate_sql()` | `L14-L81` | High-level role-based Ollama calls (`format` param not exposed) |
| | `app/llms/prompts.py` | `INTENT_CLASSIFICATION_SYSTEM_PROMPT`, `REPORT_SELECTION_SYSTEM_PROMPT`, `SQL_AGENT_SYSTEM_PROMPT` | `L3-L20` | Compact system prompts |
| **Ollama Adapter** | `src/adapters/llm/provider.py` | `OllamaProvider.generate()`, `LLMMetrics`, `LLMResult` | `L27-L46`, `L158-L230+` | Supports `format`, `think`, `keep_alive`, `temperature`, `num_predict`, `asyncio.Semaphore` |
| **Schemas** | `src/schemas/chat.py` | `ChatRequest`, `ChatResponse` | `L80-L152` | External chat contract |
| | `src/schemas/execution_plan.py` | `PlanIntent`, `ExecutionStep`, `ExecutionPlan` | `L8-L35` | Structured plan contract |
| | `src/schemas/reports.py` | `ReportQuery`, `ReportPagination`, `ReportPage` | — | Report query & response contract |
| **Security & Auth** | `src/security/authentication.py` | `AuthManager.authenticate_incoming_request()` | — | Bearer/API-key auth returning `UserContext` |
| | `src/security/authorization.py` | `AuthorizationService.authorize_report_query()` | `L27-L63` | Read-only + circle boundary check |
| | `src/security/circle_access.py` | `CircleAccessPolicy.validate_circle_access()` | `L23-L74` | Case-insensitive circle enforcement + single-circle auto-default |
| **Config** | `configs/models.yaml` | `models.roles.intent_classifier`, `report_selector`, `orchestrator_planner` | `L46-L70` | Model tags, `temperature`, `max_tokens`, `think`, `keep_alive` |
| | `configs/routing.yaml` | `routes: []` | `L1-L2` | Empty placeholder |
| **Placeholders** | `app/orchestrator/entities.py` | *(docstring only)* | `L1` | Placeholder for Task 3.3 |
| | `app/orchestrator/routing.py` | *(docstring only)* | `L1` | Placeholder |
| | `app/orchestrator/graph.py` | *(docstring only)* | `L1` | Placeholder |
| | `app/orchestrator/state.py` | *(docstring only)* | `L1` | Placeholder |
| | `app/agents/intent_classifier.py` | *(docstring only)* | `L1` | Placeholder |

---

## C. Current End-to-End Execution Flow (`POST /v1/chat`)

```mermaid
flowchart TD
    A["POST /v1/chat (ChatRequest)"] --> B["AuthManager.authenticate_incoming_request()"]
    B --> C["ChatService.process_chat()"]
    C --> D["default_result_store.get_or_create_session()"]
    D --> E["_extract_circles_from_text(query)"]
    E --> F{"0. _handle_guardrails()?"}
    F -- "Blocked / out-of-scope" --> Z1["Return Guardrail ChatResponse"]
    F -- "Pass" --> G{"1. Export keyword + last_result_id?"}
    G -- "Yes" --> Z2["Return EXPORT ChatResponse"]
    G -- "No" --> H{"2. 'compare' + >=2 circles (or 1 + last_circle)?"}
    H -- "Yes" --> Z3["_handle_comparison() -> COMPARISON ChatResponse"]
    H -- "No" --> I{"3. 'show only'/'filter'/'only' + last_result_id?"}
    I -- "Yes" --> Z4["_handle_followup_filter() -> Filtered REPORT"]
    I -- "No" --> J{"4. Knowledge / UI-Nav / Rule regex match?"}
    J -- "Yes" --> Z5["_handle_knowledge() -> Vector Search + KnowledgeAgent"]
    J -- "No" --> K["5. AuthorizationService.authorize_report_query()"]
    K -- "UnauthorizedCircleError" --> Z6["HTTP 403"]
    K -- "Authorized" --> L{"6. explicit report_id in filters?"}
    L -- "No" --> M["default_report_selector.select_report(query)"]
    M -- "NO_MATCH & not data request" --> Z5
    M -- "AMBIGUOUS / NO_MATCH" --> Z7["Return AMBIGUOUS / NO_MATCH"]
    M -- "MATCH" --> N["7. ReportRetrievalService.get_single_page()"]
    L -- "Valid" --> N
    N --> O["ResultStore.save_result() + update_session()"]
    O --> Z8["Return Standardized ChatResponse (SUCCESS / EMPTY / PARTIAL)"]
```

---

## D. Existing Intent Classification Input & Output Examples

1. **LLM Role Classifier (`LLMClient.classify_intent`, `app/llms/llm_client.py#L49-L56`):**
   - **Input:**
     - System Prompt: `INTENT_CLASSIFICATION_SYSTEM_PROMPT` (`REPORT`, `SQL`, `KNOWLEDGE`, `COMPARISON`)
     - User Prompt: `"Query: Can you give me the 4G cell availability and down cells for Delhi circle?\nLabel:"`
   - **Output (`LLMResult`):**
     - `model`: `"qwen3:4b-instruct-2507-q4_K_M"`
     - `response_text`: `"REPORT"` (plain string, no structured JSON or confidence score)
     - `metrics`: `LLMMetrics(total_duration_seconds=..., eval_count_tokens=..., eval_tokens_per_second=...)`

2. **Planner Intents (`PlanIntent`, `src/schemas/execution_plan.py#L8-L14`):**
   - Values: `REPORT_QUERY`, `NETWORK_IMPACT_ANALYSIS`, `CORRELATION_ANALYSIS`, `KNOWLEDGE_LOOKUP`, `SQL_ANALYTICS`.

3. **ChatService Runtime Intents (`app/orchestrator/chat_service.py`):**
   - Emits string `intent` values in `ChatResponse`: `"REPORT"`, `"KNOWLEDGE"`, `"COMPARISON"`, `"EXPORT"` (and `"SQL"` is documented in `ChatResponse` docstring, though not routed in `process_chat`).

---

## E. Existing Entity Extraction Input & Output Examples

1. **Circle Extraction in `src/session/identity.py#L63-L70`:**
   - `circles_in_text("Compare Uttar Pradesh East and Karnataka")` $\to$ `["UE", "KK"]`
   - `circles_in_text("Show 4G cells in GJ circle")` $\to$ `["GJ"]`
   - `normalize_circle("MH - Maharashtra")` $\to$ `"MH"`
2. **Circle Extraction in `app/orchestrator/chat_service.py#L111-L120`:**
   - `_extract_circles_from_text("Show 4G cells in Bihar")` $\to$ `["BR"]`
   - *Note divergence:* `_extract_circles_from_text("Mumbai")` returns `["MH"]` in `chat_service.py`, whereas `normalize_circle("Mumbai")` returns `["MU"]` in `identity.py`.
3. **Follow-up Filter Term (`chat_service.py#L887`):**
   - `"Show only Ericsson"` $\to$ `filter_term = "ericsson"` (raw substring, not normalized to a typed `vendor` entity).
4. **Vendors, Technologies, Report Codes, Time Ranges, Node/Cell IDs:**
   - **No structured entity extractor exists** in `app/orchestrator/entities.py` (1-line docstring placeholder).

---

## F. Existing Pydantic Schemas & Relevant Fields

1. **`ChatRequest` (`src/schemas/chat.py#L80-L115`):**
   - `request_id: str`, `session_id: str | None` (`alias="sessionId"`), `query: str` (accepts `question` alias), `circle: str | None`, `filters: dict[str, Any]`, `pagination: dict[str, int]`, `user_id: str`, `user_roles: list[str]`, `user_permitted_circles: list[str]`.
2. **`ChatResponse` (`src/schemas/chat.py#L118-L152`):**
   - `request_id`, `session_id`, `result_id`, `status`, `intent`, `agent`, `answer`, `metrics: list[MetricCard]`, `table: TablePayload | None`, `sources: list[SourceReference]`, `export: ExportInfo | None`, `execution_time_ms`, `warnings`, `structured_data`, `report_id`, `applied_filters`, `source_api`, `evidence`, `data_version`, `data_freshness`, `mode`, `pagination`, `limitations`, `errors`.
3. **`ExecutionPlan` / `ExecutionStep` (`src/schemas/execution_plan.py#L17-L35`):**
   - `ExecutionStep`: `step_id: str`, `tool: str`, `report_id: str | None`, `parameters: dict[str, Any]`, `depends_on: list[str]`.
   - `ExecutionPlan`: `plan_id: str`, `intent: str`, `circle: str | None`, `steps: list[ExecutionStep]`, `validated: bool`, `explanation: str`.
4. **`ReportQuery` (`src/schemas/reports.py`):**
   - `report_id: str`, `circle: str | None`, `filters: dict[str, Any]`, `page: int`, `size: int`.
5. **Entity Extraction Schemas:**
   - **None exist yet** in `src/schemas/` or `app/orchestrator/entities.py`.

---

## G. Existing Prompts & Model Configuration

- **Prompts (`app/llms/prompts.py#L3-L20`):**
  - `INTENT_CLASSIFICATION_SYSTEM_PROMPT`: 4 labels (`REPORT`, `SQL`, `KNOWLEDGE`, `COMPARISON`); instructs single-label output without punctuation. Does **not** include `EXPORT`, `FOLLOW_UP`, or `OUT_OF_DOMAIN`, and does **not** extract entities.
  - `REPORT_SELECTION_SYSTEM_PROMPT`: Picks exact ID from supplied candidates or `NO_MATCH`.
  - `SQL_AGENT_SYSTEM_PROMPT`: Read-only Oracle `SELECT` or `-- INSUFFICIENT_SCHEMA`.
- **Model Configuration (`configs/models.yaml#L4-L89`):**
  - `default_model`: `"qwen3:4b-instruct-2507-q4_K_M"`, `ollama_base_url`: `"http://127.0.0.1:11434"`, `timeout_seconds`: `60.0`, `keep_alive`: `"30m"`.
  - `intent_classifier`: `temperature: 0.0`, `max_tokens: 8`, `think: false`.
  - `report_selector`: `temperature: 0.0`, `max_tokens: 24`, `think: false`.
  - `orchestrator_planner`: `temperature: 0.1`, `max_tokens: 1024`.
  - `knowledge_agent`: `temperature: 0.0`, `max_tokens: 80`, `think: true`.
  - `sql_agent`: `temperature: 0.0`, `max_tokens: 512`.

---

## H. Gap Analysis Table

| Requirement | Existing Implementation | Status | Missing Functionality | Recommended Action |
| :--- | :--- | :--- | :--- | :--- |
| **Unified Intent Classification** | `LLMClient.classify_intent()` (unused by `ChatService`) + ad-hoc regexes in `ChatService.process_chat()` | **Partial / Disconnected** | Single typed intent result (`IntentResult`) combining deterministic fast-path rules + LLM fallback (`REPORT`, `KNOWLEDGE`, `COMPARISON`, `EXPORT`, `FOLLOW_UP`, `SQL`, `OUT_OF_DOMAIN`) | Implement `app/agents/intent_classifier.py` & `app/orchestrator/routing.py`; wire into `ChatService` |
| **Structured Entity Extraction** | `app/orchestrator/entities.py` is empty; only `circles_in_text()` / `_extract_circles_from_text()` exist | **Missing** | Extraction & normalization for `circles`, `vendors`, `technologies` (`2G`/`4G`/`5G`/`MW`/`FTTH`/`WIRELINE`), `domains`, `report_codes`, `status`/`severity`, and `entity_ids` | Implement `ExtractedEntities` Pydantic schema + deterministic regex/alias extractor (with optional LLM JSON fallback) in `app/orchestrator/entities.py` |
| **Canonical Circle Normalization** | Duplicated in `identity.py`, `chat_service.py`, and `planner.py` with conflicting mappings (`MU` vs `MH`, `KK` vs `KA`) | **Duplicated / Conflicting** | Single source of truth for circle alias normalization | Consolidate on `src/session/identity.py` (`normalize_circle`, `circles_in_text`) and remove duplicates in `chat_service.py` and `planner.py` |
| **Vendor & Technology Normalization** | Hardcoded substring check in `_handle_followup_filter()`; keyword weights in `ReportSelector` | **Missing** | Canonical vendor alias table (Ericsson, Nokia, Huawei, ZTE, Samsung, Ceragon, Cambium, etc.) & tech/domain normalizer | Add data-driven alias tables in `app/orchestrator/entities.py` (or `configs/routing.yaml`) |
| **LLM Structured JSON Support** | `OllamaProvider.generate(format=...)` exists, but `LLMClient` does not expose `format` | **Partial** | `format="json"` (or JSON schema) parameter + Pydantic validation in `LLMClient` | Expose `format` in `LLMClient.generate_completion()` and validate parsed JSON with Pydantic v2 |
| **Orchestration Planner Integration** | `OrchestrationPlanner` exists in `app/orchestrator/planner.py` | **Disconnected** | `ChatService` executes directly without `OrchestrationPlanner` | Optionally consume normalized `RoutingDecision` / `ExtractedEntities` inside both `ChatService` and `OrchestrationPlanner` |
| **Unit Tests for Intent & Entities** | `test_llm_prompt_contracts.py`, `test_session_memory.py` (circle rules), `test_report_selector_catalog.py` | **Partial** | Dedicated unit tests for multi-entity extraction, vendor/tech normalization, hybrid routing, and malformed LLM JSON fallback | Add `tests/unit/test_intent_and_entities.py` |

---

## I. Proposed Minimal-Impact Implementation Strategy

1. **Reuse Canonical Circle Mapping:** Import `normalize_circle` and `circles_in_text` from `src/session/identity.py` as the single source of truth for circle normalization (eliminating the `MU`/`MH` and `KK`/`KA` discrepancy in `chat_service.py` and `planner.py`).
2. **Implement Typed Entity Extraction (`app/orchestrator/entities.py`):**
   - Define `ExtractedEntities` (Pydantic v2): `circles`, `vendors`, `technologies`, `domains`, `report_codes`, `statuses`, `node_or_cell_ids`, `followup_action`, `limit`.
   - Implement fast, deterministic, offline regex + alias-map extraction first (0 ms LLM overhead, deterministic, works when Ollama is offline).
3. **Implement Hybrid Intent Classifier (`app/agents/intent_classifier.py` + `app/orchestrator/routing.py`):**
   - Define `IntentCategory` (`REPORT`, `KNOWLEDGE`, `COMPARISON`, `EXPORT`, `FOLLOW_UP`, `SQL`, `OUT_OF_DOMAIN`) and `RoutingDecision` (`intent`, `confidence`, `entities`, `source`: `"DETERMINISTIC"` vs `"LLM"`, `needs_clarification`).
   - **Stage 1 (Deterministic):** Preserve existing `ChatService` guardrails, export/follow-up/comparison/knowledge/report-selector fast paths so all existing tests stay 100% deterministic and sub-millisecond.
   - **Stage 2 (LLM Fallback via `LLMClient`):** Only when deterministic rules are ambiguous/inconclusive, invoke `qwen3:4b-instruct-2507-q4_K_M` with `format="json"` (after exposing `format` on `LLMClient.generate_completion()`), validate output with Pydantic, and safely fall back if Ollama is unavailable or returns malformed JSON.
4. **Minimal Integration in `ChatService` & `OrchestrationPlanner`:**
   - Replace inline `_extract_circles_from_text` and ad-hoc intent branching in `ChatService.process_chat()` with `RoutingDecision` + `ExtractedEntities` while preserving every existing response contract (`ChatResponse`) and guardrail.

---

## J. Exact Files That May Require Modification or Creation

- **Modify:**
  - `app/orchestrator/entities.py` — Implement `ExtractedEntities` and deterministic entity extractor/normalizer.
  - `app/agents/intent_classifier.py` — Implement `IntentClassifier` (`IntentCategory`, `IntentResult`) with deterministic + LLM JSON fallback.
  - `app/orchestrator/routing.py` — Implement `QueryRouter` / `RoutingDecision` combining intent + entities.
  - `app/llms/llm_client.py` — Expose `format: str | dict[str, Any] | None = None` on `generate_completion()`.
  - `app/llms/prompts.py` — Add compact structured JSON intent/entity prompt if LLM fallback is used (keep `INTENT_CLASSIFICATION_SYSTEM_PROMPT` backward-compatible for `test_llm_prompt_contracts.py`).
  - `app/orchestrator/chat_service.py` — Delegate circle/entity extraction and intent routing to the new router/extractor; replace duplicate `_CIRCLE_ALIASES`.
  - `app/orchestrator/planner.py` — Reuse `extract_entities()` instead of hardcoded 7-circle list.
- **Create (Tests):**
  - `tests/unit/test_intent_and_entities.py` — Unit tests for intent classification, circle/vendor/tech/report-code extraction, LLM JSON fallback, and malformed JSON handling.

---

## K. Existing Tests That Can Be Reused

- `tests/unit/test_llm_prompt_contracts.py` — Verifies prompt & token-budget contracts (`max_tokens=8`, `think=False`).
- `tests/unit/test_llm_inference.py` — Mocked Ollama transport & role config resolution.
- `tests/unit/test_session_memory.py` — Verifies `circles_in_text()` and `normalize_circle()` rules.
- `tests/unit/test_report_selector_catalog.py` — Verifies catalog matching & out-of-domain `NO_MATCH`.
- `tests/unit/test_structured_planner.py` — Verifies `ExecutionPlan` validation.
- `tests/workflow/test_chat_and_export_api.py` — Verifies end-to-end `/v1/chat` routing for `REPORT`, `KNOWLEDGE`, `COMPARISON`, `EXPORT`, and follow-ups.
- `tests/benchmark/test_netiq_benchmark_dataset.py` — Evaluates accuracy & latency on the 40-question dataset.

---

## L. Questions / Decisions Requiring Developer Confirmation

1. **Circle Code Conflict (`MU` vs `MH` for Mumbai, `KK` vs `KA` for Karnataka):**
   - `src/session/identity.py` maps `"MUMBAI": "MU"` and `"KARNATAKA": "KK"` (from NETIQ `SecurityUtils.CIRCLE_ALIASES`), whereas `app/orchestrator/chat_service.py` maps `"mumbai": "MH"` and `"karnataka": "KA"`. Which canonical code does the live NETIQ Java report API expect (`MU`/`KK` vs `MH`/`KA`)?
2. **LLM Fallback Policy When Ollama Is Offline:**
   - Should `IntentClassifier` silently fall back to deterministic routing if Ollama is unreachable, or return an explicit error when called via `/v1/agents/test`?
3. **JSON-Schema vs `format="json"`:**
   - Ollama supports both `format="json"` and full JSON Schema objects in `format`. Confirm whether to use full JSON Schema enforcement for `qwen3:4b-instruct-2507-q4_K_M` (`max_tokens` will need to be increased from `8` to `~96–128` for structured JSON intent+entity output).
4. **`SQL` Intent Routing:**
   - `ChatService` currently never routes to SQL (`LIVE_SQL_EXECUTION_ENABLED=False`). Should `SQL` intent be classified and returned as a validated SQL proposal (with `live_execution=False`), or kept disabled in `/v1/chat`?
