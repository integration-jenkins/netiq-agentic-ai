# WBS 3.3 — NLU Developer Integration Guide

## 1. Public Imports & Initialization

```python
from datetime import date
from app.orchestrator.intent_understanding import (
    IntentUnderstandingService,
    HybridUnderstandingDiagnostics,
)
from app.agents.intent_classifier import ConversationContextHint
from src.schemas.intent import (
    ExtractionStatus,
    IntentCategory,
    IntentResult,
    RequestedOperation,
)

# Reuse singleton dependencies (never instantiate per request)
service = IntentUnderstandingService()
```

## 2. Calling the Pipeline

```python
result, diag = await service.understand_with_diagnostics(
    question=user_query,
    context_hint=validated_context_hint,  # optional ConversationContextHint
    reference_date=date.today(),          # optional injectable date
    correlation_id=request.request_id,
)
```

- **Avoid duplicate calls:** Call `understand()` / `understand_with_diagnostics()` **once** per user turn in `ChatService.process_chat()`. Do not re-run `extract_entities_deterministic()` or `IntentClassifier.classify()` in downstream handlers.
- **Rollout flag:** Controlled via `settings.enable_hybrid_nlu` (`ENABLE_HYBRID_NLU=true` in `src/settings/env.py`).

## 3. Handling `ExtractionStatus`

| `ExtractionStatus` | Required Downstream Behavior |
| :--- | :--- |
| `SUCCESS` | Request is semantically understood (`result.intent` is non-null). Enforce `AuthorizationService` on `result.entities.circles` before executing tools. |
| `NEEDS_CLARIFICATION` | Return `result.clarification_question` to user (`status="AMBIGUOUS"`). Save pending state in trusted session; do **not** execute APIs, SQL, or RAG. |
| `UNSUPPORTED` | Return `result.unsupported_reason` (`status="NO_MATCH"`). Do **not** execute data tools. |
| `FAILED` | Return safe technical error (`status="ERROR"`). `result.intent` is `None`; do **not** fall back to legacy keyword routing or partial execution. |

## 4. Downstream Contracts (WBS 3.4, 3.5, 3.8–3.10, Task 4)

- **WBS 3.4 (API-First Router):** Consume `result.intent`, `result.operations`, `result.entities.report_candidates`, `result.entities.circles`, `result.entities.requested_circle_scope`, `result.sub_requests`, and `result.unresolved_entities`. Never treat `report_candidates` as pre-approved or `requested_circle_scope == ALL` as user authorization.
- **WBS 3.5 (Session State):** Populate `ConversationContextHint` only from trusted `(username, session_id)` storage. Set `context_fresh=False` on expired sessions. Never trust model-supplied `referenced_result_id`.
- **WBS 3.8–3.10 (Retrieval, Filtering, Aggregation):** Honor `result.entities.filters` (including `missing_concept`), `group_by`, `sort_direction`, `limit`, `technology_conjunction` (`AND` vs `OR`), and `sub_requests` operands. Never compute global `COUNT` or `TOP_N` from a single API page.
- **Task 4 (SQL Agent):** Legitimate analytical `REPORT` requests with `report_candidates == []` remain `IntentCategory.REPORT` (not `UNSUPPORTED`) so Task 4 can plan read-only SQL when approved.

## 5. Representative `IntentResult` JSON Examples

### Knowledge (`What is a ghost node?`)
```json
{"original_question":"What is a ghost node?","intent":"KNOWLEDGE","operations":["EXPLAIN"],"entities":{"node_types":["GHOST"],"network_elements":["node"]},"extraction_status":"SUCCESS","extraction_source":"DETERMINISTIC"}
```

### Simple Report (`Show MW nodes in Mumbai.`)
```json
{"original_question":"Show MW nodes in Mumbai.","intent":"REPORT","operations":["LIST"],"entities":{"circles":["MU"],"requested_circle_scope":"SPECIFIC","domains":["MW"],"technologies":["MW"],"network_elements":["node"],"report_candidates":["MW_UBR_NODE_INVENTORY"]},"extraction_status":"SUCCESS","extraction_source":"DETERMINISTIC"}
```

### Count / Grouping / Top-N (`Show the top five vendors by MW node count.`)
```json
{"original_question":"Show the top five vendors by MW node count.","intent":"REPORT","operations":["COUNT","GROUP_BY","TOP_N"],"entities":{"domains":["MW"],"technologies":["MW"],"network_elements":["node"],"group_by":["vendor"],"sort_direction":"DESC","limit":5},"extraction_status":"SUCCESS","extraction_source":"DETERMINISTIC"}
```

### Comparison (`Compare Nokia 4G cells in Maharashtra with Ericsson 5G cells in Gujarat.`)
```json
{"original_question":"Compare Nokia 4G cells in Maharashtra with Ericsson 5G cells in Gujarat.","intent":"REPORT","operations":["COMPARE"],"entities":{"circles":["MH","GJ"],"requested_circle_scope":"SPECIFIC","vendors":["Nokia","Ericsson"],"technologies":["4G","5G"]},"sub_requests":[{"sub_request_id":"op_1","intent":"REPORT","operations":["LIST"],"entities":{"circles":["MH"],"vendors":["Nokia"],"technologies":["4G"]}},{"sub_request_id":"op_2","intent":"REPORT","operations":["LIST"],"entities":{"circles":["GJ"],"vendors":["Ericsson"],"technologies":["5G"]}}],"extraction_status":"SUCCESS","extraction_source":"HYBRID"}
```

### Combined (`What is a ghost node and how many are in Delhi?`)
```json
{"original_question":"What is a ghost node and how many are in Delhi?","intent":"COMBINED","operations":["EXPLAIN","COUNT"],"sub_requests":[{"sub_request_id":"sub_1","intent":"KNOWLEDGE","operations":["EXPLAIN"],"entities":{"node_types":["GHOST"]}},{"sub_request_id":"sub_2","intent":"REPORT","operations":["COUNT"],"entities":{"circles":["DL"],"domains":["RAN"],"node_types":["GHOST"]}}],"extraction_status":"SUCCESS","extraction_source":"DETERMINISTIC"}
```

### Geographic Ambiguity (`Show nodes in Uttar Pradesh.`) & Pending Clarification
```json
{"original_question":"Show nodes in Uttar Pradesh.","intent":"REPORT","operations":["LIST"],"entities":{"circles":[],"requested_circle_scope":"UNSPECIFIED","network_elements":["node"]},"extraction_status":"NEEDS_CLARIFICATION","needs_clarification":true,"clarification_question":"'Uttar Pradesh' is ambiguous. Did you mean UE or UW?","unresolved_entities":[{"entity_type":"circle","raw_value":"Uttar Pradesh","reason":"ambiguous_circle","candidate_values":["UE","UW"]}]}
```

### Follow-Up (`Now the same for Punjab.`), Export, Unsupported & Technical Failure
```json
{"followup":{"intent":"REPORT","operations":["COUNT"],"entities":{"circles":["PB"],"vendors":["Nokia"],"technologies":["4G"]},"extraction_status":"SUCCESS","extraction_source":"CONTEXT"},"export":{"intent":"EXPORT","operations":["EXPORT"],"entities":{"export_format":"XLSX"},"followup_context":{"is_followup":true,"requires_previous_context":true,"referenced_result_id":"res-123"},"extraction_status":"SUCCESS"},"unsupported":{"intent":"UNSUPPORTED","extraction_status":"UNSUPPORTED","unsupported_reason":"Live network alarms and real-time KPI metrics are not supported in NETIQ AI."},"failed":{"intent":null,"extraction_status":"FAILED","extraction_source":"DETERMINISTIC","warnings":["Semantic extraction failed (TIMEOUT)."]}}
```
