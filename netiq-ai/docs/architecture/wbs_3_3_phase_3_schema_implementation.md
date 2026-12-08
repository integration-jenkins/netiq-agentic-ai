# WBS 3.3 — Phase 3 Implementation Report: Structured Intent and Entity Contracts

**Project:** NETIQ Agentic AI Chatbot  
**Work Breakdown Item:** WBS 3.3 — Intent Detection and Entity Extraction  
**Phase:** Phase 3 — Implementation of Structured Intent and Entity Contracts  
**Baseline Design:** `docs/architecture/wbs_3_3_intent_entity_design.md`  
**Last Updated:** December 2026  

---

## 1. Implementation Summary

Phase 3 implements the strongly typed internal **Pydantic v2** contracts for NETIQ natural-language understanding in `src/schemas/intent.py`, along with a comprehensive 60-case parameterized unit test suite in `tests/unit/test_intent_schema.py` and a JSON Schema export (`docs/architecture/intent_extraction_draft.schema.json`).

In strict accordance with Phase 3 scope:
- No runtime routing, LLM pipeline, alias resolver, or YAML configuration changes were introduced.
- Existing external contracts (`ChatRequest`, `ChatResponse`, `ExecutionPlan`, `ExecutionStep`, `ReportQuery`, `PlanIntent`) and `LLMClient.classify_intent()` remain completely untouched.

---

## 2. Source Files Created and Modified

| File Path | Action | Purpose |
| :--- | :--- | :--- |
| `src/schemas/intent.py` | **Created** | Canonical circles constant, 8 enums, nested models, `IntentExtractionDraft`, and `IntentResult` with validators |
| `tests/unit/test_intent_schema.py` | **Created** | 60 parameterized unit tests covering all 40 required schema, invariant, security, and regression cases |
| `docs/architecture/intent_extraction_draft.schema.json` | **Created** | Serialized JSON Schema generated from `IntentExtractionDraft.model_json_schema()` |
| `docs/architecture/wbs_3_3_phase_3_schema_implementation.md` | **Created** | This Phase 3 implementation report |

*(No existing Python source files, YAML configs, or existing test files were modified.)*

---

## 3. Exact Class Names and Method Names (`src/schemas/intent.py`)

- **Constants:** `CANONICAL_GEOGRAPHIC_CIRCLES` (`frozenset[str]` of 23 verified Java circle codes)
- **Enums:** `IntentCategory`, `RequestedOperation`, `RequestedCircleScope`, `ExtractionSource`, `EntityOrigin`, `ExtractionStatus`, `SortDirection`, `FilterOperator`
- **Nested Models & Validators:**
  - `EntityFilter` (`_validate_operator_value_compatibility`)
  - `TimeRange` (`_validate_boundary_ordering`)
  - `EntityProvenance`
  - `UnresolvedEntity`
  - `FollowUpContext`
  - `_BaseExtractedEntities` (shared base)
  - `DraftExtractedEntities`
  - `ExtractedEntities` (`_validate_canonical_circles`, `_validate_circle_scope_invariants`)
  - `DraftSubRequest`
  - `SubRequest`
- **Top-Level Contracts:**
  - `IntentExtractionDraft`
  - `IntentResult` (`_validate_result_invariants`)

---

## 4. Complete Implemented Pydantic Definitions

```python
CANONICAL_GEOGRAPHIC_CIRCLES: frozenset[str] = frozenset({
    "AP", "AS", "BR", "CN", "DL", "GJ", "HP", "HR",
    "JK", "KK", "KL", "KO", "MH", "MP", "MU", "NE",
    "OR", "PB", "RJ", "TN", "UE", "UW", "WB",
})

class IntentCategory(str, Enum):
    REPORT = "REPORT"
    KNOWLEDGE = "KNOWLEDGE"
    COMBINED = "COMBINED"
    EXPORT = "EXPORT"
    GREETING_OR_HELP = "GREETING_OR_HELP"
    UNSUPPORTED = "UNSUPPORTED"

class RequestedOperation(str, Enum):
    LIST = "LIST"
    COUNT = "COUNT"
    GROUP_BY = "GROUP_BY"
    COMPARE = "COMPARE"
    TOP_N = "TOP_N"
    FILTER = "FILTER"
    SUMMARY = "SUMMARY"
    TREND = "TREND"
    DUPLICATE_ANALYSIS = "DUPLICATE_ANALYSIS"
    EXPLAIN = "EXPLAIN"
    EXPORT = "EXPORT"

class RequestedCircleScope(str, Enum):
    UNSPECIFIED = "UNSPECIFIED"
    SPECIFIC = "SPECIFIC"
    ALL = "ALL"

class ExtractionSource(str, Enum):
    DETERMINISTIC = "DETERMINISTIC"
    LLM = "LLM"
    HYBRID = "HYBRID"
    CONTEXT = "CONTEXT"

class EntityOrigin(str, Enum):
    EXPLICIT = "EXPLICIT"
    INFERRED = "INFERRED"
    INHERITED = "INHERITED"

class ExtractionStatus(str, Enum):
    SUCCESS = "SUCCESS"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    UNSUPPORTED = "UNSUPPORTED"
    FAILED = "FAILED"

class SortDirection(str, Enum):
    ASC = "ASC"
    DESC = "DESC"

class FilterOperator(str, Enum):
    EQ = "EQ"
    NEQ = "NEQ"
    IN = "IN"
    NOT_IN = "NOT_IN"
    CONTAINS = "CONTAINS"
    STARTS_WITH = "STARTS_WITH"
    GT = "GT"
    GTE = "GTE"
    LT = "LT"
    LTE = "LTE"
    BETWEEN = "BETWEEN"
    IS_NULL = "IS_NULL"
    IS_NOT_NULL = "IS_NOT_NULL"
```
*(Full model definitions for `EntityFilter`, `TimeRange`, `EntityProvenance`, `UnresolvedEntity`, `FollowUpContext`, `DraftExtractedEntities`, `ExtractedEntities`, `DraftSubRequest`, `SubRequest`, `IntentExtractionDraft`, and `IntentResult` are implemented in `src/schemas/intent.py`.)*

---

## 5. Explanation of Every Enum and Model

- **`IntentCategory`:** Classifies the primary intent (`REPORT`, `KNOWLEDGE`, `COMBINED`, `EXPORT`, `GREETING_OR_HELP`, `UNSUPPORTED`). `COMPARISON` is an operation (`RequestedOperation.COMPARE`), `FOLLOW_UP` is a context flag, and `SQL` is never granted by NLU.
- **`RequestedOperation`:** Captures compound user actions (`COUNT` + `GROUP_BY` + `FILTER`, etc.).
- **`RequestedCircleScope`:** Distinguishes `UNSPECIFIED`, `SPECIFIC`, and `ALL` (requested scope only, never authorization).
- **`ExtractionSource` & `EntityOrigin`:** Track whether an output/entity came from `DETERMINISTIC`, `LLM`, `HYBRID`, or `CONTEXT` and whether it was `EXPLICIT`, `INFERRED`, or `INHERITED`.
- **`ExtractionStatus`:** Separates `SUCCESS`, `NEEDS_CLARIFICATION`, `UNSUPPORTED`, and technical `FAILED`.
- **`EntityFilter` / `TimeRange` / `UnresolvedEntity` / `FollowUpContext`:** Represent structured filter predicates, ordered date/time boundaries, unnormalized mentions (`UP`, `JH`, unknown vendors/codes), and multi-turn follow-up deltas.

---

## 6. Draft vs. Validated Contract Design

1. **Untrusted Model Layer (`IntentExtractionDraft` + `DraftExtractedEntities` + `DraftSubRequest`):**
   - Exposes only fields the LLM can infer from user text.
   - Allows raw circle strings (e.g., `"Mumbai"`, `"Uttar Pradesh"`, `"Jharkhand"`) so Ollama JSON-Schema generation does not fail before Phase 4 normalization runs.
   - Excludes `provenance`, `referenced_result_id`, `user_roles`, `permitted_circles`, `effective_authorized_circles`, and `permission_grants`, and forbids extra fields (`extra="forbid"`).
2. **Validated Application Layer (`IntentResult` + `ExtractedEntities` + `SubRequest`):**
   - Enforces the 23 canonical geographic circle codes (`CANONICAL_GEOGRAPHIC_CIRCLES`).
   - Attaches trusted application-generated `provenance`, `extraction_status`, `unresolved_entities`, and `warnings`.

---

## 7. Field-Level Validation Rules

- **`EntityFilter`:** `IN`/`NOT_IN` require non-empty lists; `BETWEEN` requires a 2-element `[start, end]` list; `IS_NULL`/`IS_NOT_NULL` require `value=None`; scalar operators reject `None` and `list`.
- **`TimeRange`:** `start_date <= end_date` and `start_datetime <= end_datetime`.
- **`ExtractedEntities`:** `limit > 0` (distinct from API page size); `circles` members must be in `CANONICAL_GEOGRAPHIC_CIRCLES`; `SPECIFIC` requires `>= 1` circle; `ALL` and `UNSPECIFIED` forbid non-empty `circles`.
- **`IntentResult`:**
  - `FAILED` permits `intent=None` and forbids `needs_clarification=True`.
  - Non-`FAILED` statuses require non-null `intent`.
  - `NEEDS_CLARIFICATION` enforces `needs_clarification=True` and non-empty `clarification_question`.
  - `UNSUPPORTED` enforces `intent == UNSUPPORTED` and non-empty `unsupported_reason`.
  - `COMBINED` with `SUCCESS` enforces `len(sub_requests) >= 2`.
  - All models enforce `extra="forbid"` and `frozen=True`.

---

## 8. Compound Request Handling

Both `DraftSubRequest` and `SubRequest` preserve separate entity associations per operand/sub-question without flattening them into a single shared list:
- Comparison: `"Compare Nokia 4G cells in Maharashtra with Ericsson 5G cells in Gujarat."` $\to$ `op_1` (`MH`, `Nokia`, `4G`) and `op_2` (`GJ`, `Ericsson`, `5G`).
- Combined: `"What is a ghost node and how many ghost nodes are in Delhi?"` $\to$ `sub_1` (`KNOWLEDGE`, `EXPLAIN`, `Ghost Node`) and `sub_2` (`REPORT`, `COUNT`, `DL`, `RAN_GHOST_NODE`).

---

## 9. Security Boundaries

- **Requested Scope vs. Authorization:** `RequestedCircleScope.ALL` and `circles` represent user intent only; `AuthorizationService` and `CircleAccessPolicy` remain the sole authorization authorities.
- **Java Security Dependencies Flagged for Downstream Enforcement:**
  - Missing authenticated user or empty/malformed `circleList` in Java may default to Pan-India (`ALL_CIRCLES`)—this existing business rule is preserved untouched and flagged for explicit security-owner sign-off before `LIVE` execution.
  - Some Java report services do not enforce per-user circles internally; Python-side `CircleAccessPolicy` remains mandatory.
- **Auth Field Rejection:** `extra="forbid"` rejects `user_roles`, `permitted_circles`, `effective_authorized_circles`, `permission_grants`, `authenticated_user_id`, `session_credentials`, and `trusted_result_id` on both draft and result schemas.

---

## 10. Canonical Circle Validation Strategy

- `CANONICAL_GEOGRAPHIC_CIRCLES` holds the 23 verified Java `Circle` codes: `AP, AS, BR, CN, DL, GJ, HP, HR, JK, KK, KL, KO, MH, MP, MU, NE, OR, PB, RJ, TN, UE, UW, WB`.
- `Mumbai -> MU`, `Maharashtra -> MH`, `Karnataka / KA -> KK`, `Chennai -> CN`, `Tamil Nadu -> TN`, `UP East -> UE`, `UP West -> UW`.
- `UP` (ambiguous), `JH` (unverified in Java geographic enum), `ROTN`/`ROB` (MIDS-specific), and `FTTH`/`WIRELINE` (domain pseudo-circles) are rejected in `ExtractedEntities.circles` and routed to `UnresolvedEntity` or `domains`.

---

## 11. Twelve Serialized Schema Examples

> **Note:** The outputs below are **manually constructed Pydantic schema instances** serialized via `model_dump_json()`, **not** live LLM extraction results.

### 1. *"How many Nokia 4G cells are available in Maharashtra?"*
```json
{"original_question": "How many Nokia 4G cells are available in Maharashtra?", "intent": "REPORT", "operations": ["COUNT", "FILTER"], "entities": {"domains": ["RAN"], "circles": ["MH"], "requested_circle_scope": "SPECIFIC", "vendors": ["Nokia"], "technologies": ["4G"], "network_elements": ["Cell"], "report_candidates": ["RAN_CELL_4G"], "report_codes": ["4g"], "metrics": ["count"]}, "extraction_status": "SUCCESS"}
```

### 2. *"Give me vendor-wise MW node counts in Mumbai."*
```json
{"original_question": "Give me vendor-wise MW node counts in Mumbai.", "intent": "REPORT", "operations": ["COUNT", "GROUP_BY"], "entities": {"domains": ["MW / UBR"], "circles": ["MU"], "requested_circle_scope": "SPECIFIC", "technologies": ["MW"], "network_elements": ["Node"], "report_candidates": ["MW_UBR_NODE_INVENTORY"], "report_codes": ["mw-node"], "group_by": ["vendor"], "metrics": ["count"]}, "extraction_status": "SUCCESS"}
```

### 3. *"Compare Nokia 4G cells in Maharashtra with Ericsson 5G cells in Gujarat."*
```json
{"original_question": "Compare Nokia 4G cells in Maharashtra with Ericsson 5G cells in Gujarat.", "intent": "REPORT", "operations": ["COMPARE"], "entities": {"comparison_dimension": "multi_operand"}, "sub_requests": [{"sub_request_id": "op_1", "intent": "REPORT", "operations": ["LIST", "FILTER"], "entities": {"domains": ["RAN"], "circles": ["MH"], "requested_circle_scope": "SPECIFIC", "vendors": ["Nokia"], "technologies": ["4G"], "report_candidates": ["RAN_CELL_4G"]}, "question_segment": "Nokia 4G cells in Maharashtra"}, {"sub_request_id": "op_2", "intent": "REPORT", "operations": ["LIST", "FILTER"], "entities": {"domains": ["RAN"], "circles": ["GJ"], "requested_circle_scope": "SPECIFIC", "vendors": ["Ericsson"], "technologies": ["5G"], "report_candidates": ["RAN_CELL_5G"]}, "question_segment": "Ericsson 5G cells in Gujarat"}], "extraction_status": "SUCCESS"}
```

### 4. *"What is a ghost node and how many ghost nodes are in Delhi?"*
```json
{"original_question": "What is a ghost node and how many ghost nodes are in Delhi?", "intent": "COMBINED", "operations": ["EXPLAIN", "COUNT"], "sub_requests": [{"sub_request_id": "sub_1", "intent": "KNOWLEDGE", "operations": ["EXPLAIN"], "entities": {"node_types": ["Ghost Node"]}, "question_segment": "What is a ghost node"}, {"sub_request_id": "sub_2", "intent": "REPORT", "operations": ["COUNT"], "entities": {"domains": ["RAN"], "circles": ["DL"], "requested_circle_scope": "SPECIFIC", "node_types": ["Ghost Node"], "report_candidates": ["RAN_GHOST_NODE"], "report_codes": ["node-report"], "metrics": ["count"]}, "question_segment": "how many ghost nodes are in Delhi"}], "extraction_status": "SUCCESS"}
```

### 5. *"Show 5G cells in Karnataka."*
```json
{"original_question": "Show 5G cells in Karnataka.", "intent": "REPORT", "operations": ["LIST"], "entities": {"domains": ["RAN"], "circles": ["KK"], "requested_circle_scope": "SPECIFIC", "technologies": ["5G"], "network_elements": ["Cell"], "report_candidates": ["RAN_CELL_5G"], "report_codes": ["5g"]}, "extraction_status": "SUCCESS"}
```

### 6. *"Show all nodes across Pan India."*
```json
{"original_question": "Show all nodes across Pan India.", "intent": "REPORT", "operations": ["LIST"], "entities": {"requested_circle_scope": "ALL", "network_elements": ["Node"]}, "extraction_status": "SUCCESS"}
```

### 7. *"Now the same for Punjab."*
```json
{"original_question": "Now the same for Punjab.", "intent": "REPORT", "operations": ["LIST"], "entities": {"circles": ["PB"], "requested_circle_scope": "SPECIFIC"}, "followup_context": {"is_followup": true, "requires_previous_context": true, "inherited_fields": ["report_candidates", "technologies", "operations"], "overridden_fields": ["circles"]}, "extraction_source": "CONTEXT", "extraction_status": "SUCCESS"}
```

### 8. *"Show nodes in Uttar Pradesh."*
```json
{"original_question": "Show nodes in Uttar Pradesh.", "intent": "REPORT", "operations": ["LIST"], "entities": {"requested_circle_scope": "UNSPECIFIED", "network_elements": ["Node"]}, "extraction_status": "NEEDS_CLARIFICATION", "needs_clarification": true, "clarification_question": "Did you mean Uttar Pradesh East (UE) or Uttar Pradesh West (UW)?", "unresolved_entities": [{"entity_type": "circle", "raw_value": "Uttar Pradesh", "reason": "Ambiguous without East or West", "candidate_values": ["UE", "UW"]}]}
```

### 9. *"Show FTTH inventory."*
```json
{"original_question": "Show FTTH inventory.", "intent": "REPORT", "operations": ["LIST"], "entities": {"domains": ["FTTH"], "technologies": ["FTTH"], "requested_circle_scope": "UNSPECIFIED", "report_candidates": ["FTTH_NODE_INVENTORY"], "report_codes": ["ftth-node"]}, "extraction_status": "SUCCESS"}
```

### 10. *"Download the same report in Excel."*
```json
{"original_question": "Download the same report in Excel.", "intent": "EXPORT", "operations": ["EXPORT"], "entities": {"export_format": "XLSX"}, "followup_context": {"is_followup": true, "requires_previous_context": true, "inherited_fields": ["report_candidates", "circles", "filters"]}, "extraction_source": "CONTEXT", "extraction_status": "SUCCESS"}
```

### 11. *"Show nodes in Jharkhand."*
```json
{"original_question": "Show nodes in Jharkhand.", "intent": "REPORT", "operations": ["LIST"], "entities": {"requested_circle_scope": "UNSPECIFIED", "network_elements": ["Node"]}, "extraction_status": "NEEDS_CLARIFICATION", "needs_clarification": true, "clarification_question": "Jharkhand (JH) is not currently in the verified NETIQ geographic circle list. Please specify a supported circle.", "unresolved_entities": [{"entity_type": "circle", "raw_value": "Jharkhand", "reason": "JH exists in MIDS/team docs but is not present in the verified Java geographic Circle enum."}]}
```

### 12. *"Show today's live network alarms."*
```json
{"original_question": "Show today's live network alarms.", "intent": "UNSUPPORTED", "operations": ["LIST"], "entities": {"time_range": {"raw_expression": "today", "relative_period": "TODAY"}}, "extraction_status": "UNSUPPORTED", "unsupported_reason": "Real-time live network alarms are not supported by NETIQ inventory report APIs."}
```

---

## 12. Generated JSON Schema Information

`IntentExtractionDraft.model_json_schema()` was exported to `docs/architecture/intent_extraction_draft.schema.json`. It contains `$defs` for `DraftExtractedEntities`, `DraftSubRequest`, `EntityFilter`, `FilterOperator`, `IntentCategory`, `RequestedCircleScope`, `RequestedOperation`, `SortDirection`, and `TimeRange`, with `additionalProperties: false` enforced across all objects.

---

## 13. Exact Test Execution Commands

1. **New Schema Tests + Targeted Regression Tests:**
   ```powershell
   $env:PYTHONPATH="netiq-ai;netiq-ai\src"
   pytest netiq-ai/tests/unit/test_intent_schema.py netiq-ai/tests/unit/test_llm_prompt_contracts.py netiq-ai/tests/unit/test_llm_inference.py netiq-ai/tests/unit/test_session_memory.py netiq-ai/tests/unit/test_structured_planner.py netiq-ai/tests/unit/test_report_selector_catalog.py -v --tb=short
   ```
2. **Complete Unit Test Suite:**
   ```powershell
   $env:PYTHONPATH="netiq-ai;netiq-ai\src"
   pytest netiq-ai/tests/unit -v --tb=short
   ```

---

## 14. Actual Test Execution Results

- **Targeted Suite (Schema + 5 Regression Modules):** **89 passed, 0 failed, 0 skipped** in `12.92s` (60 parameterized cases in `test_intent_schema.py` + 29 existing regression tests).
- **Complete Unit Suite (`tests/unit/`):** **227 passed, 1 skipped, 1 failed** in `70.68s`:
  - **Pre-existing Baseline Failure (Unrelated to Phase 3):** `tests/unit/test_knowledge_grounding.py::test_knowledge_agent_uses_concise_bounded_generation` (`assert payloads[0]["think"] is False` failed because `configs/models.yaml#L76` currently sets `think: True` on `knowledge_agent`).

---

## 15. Existing Regression-Test Results

All 5 Phase-3-relevant regression modules passed 100%:
- `test_llm_prompt_contracts.py`: **1 passed**
- `test_llm_inference.py`: **5 passed**
- `test_session_memory.py`: **12 passed**
- `test_structured_planner.py`: **7 passed**
- `test_report_selector_catalog.py`: **4 passed**

---

## 16. Git Diff Summary

- **New Files Created:** `src/schemas/intent.py`, `tests/unit/test_intent_schema.py`, `docs/architecture/intent_extraction_draft.schema.json`, `docs/architecture/wbs_3_3_phase_3_schema_implementation.md`.
- **Modified Existing Files:** None in Phase 3.

---

## 17. Deviations from Previous Design & Reasons

- Placed schemas in `src/schemas/intent.py` (instead of `src/schemas/understanding.py`) to match the Phase 3 naming convention.
- Split `DraftExtractedEntities` / `IntentExtractionDraft` from `ExtractedEntities` / `IntentResult` so untrusted LLM output can emit raw circle strings (`"Mumbai"`, `"UP"`, `"JH"`) while `ExtractedEntities` strictly enforces the 23 verified Java `Circle` codes.

---

## 18. Known Limitations

- Phase 3 implements **schemas and schema tests only**; runtime extraction (`app/orchestrator/entities.py`), hybrid classification (`app/agents/intent_classifier.py`), and `ChatService` integration are deferred to Phase 4.
- Relative `TimeRange` expressions (`"today"`, `"last 7 days"`) are preserved as `raw_expression` / `relative_period` without resolving dates until Phase 4.

---

## 19. Dependencies on Phase 4

Phase 4 will implement:
1. Canonical alias normalization (`MU`, `KK`, `UE`, `UW`, `UP -> NEEDS_CLARIFICATION`, `JH -> UnresolvedEntity`, `FTTH`/`WIRELINE -> domains`).
2. `LLMClient.generate_completion(..., format=IntentExtractionDraft.model_json_schema())` and `structured_understanding` role in `configs/models.yaml`.
3. `app/orchestrator/entities.py`, `app/agents/intent_classifier.py`, and `app/orchestrator/routing.py`.

---

## 20. Questions Requiring Developer Confirmation

1. Confirm whether `knowledge_agent` in `configs/models.yaml#L76` should remain `think: True` (which currently causes `test_knowledge_agent_uses_concise_bounded_generation` to fail).
2. Confirm security-owner sign-off on Java's empty-`circleList` Pan-India behavior before enabling `LIVE` report execution.
3. Confirm whether `ROTN` and `ROB` should remain permanently excluded from general geographic circle aliases in Phase 4.
