# WBS 3.3 — Phase 6: Structured LLM-based Intent and Entity Extraction

## 1. Implementation Summary

Phase 6 implements single-call structured semantic intent and entity extraction in [`semantic_classifier.py`](file:///d:/PROJECTS/NETQ%20GIT/netiq-agentic-ai/netiq-ai/app/agents/semantic_classifier.py) implementing `SemanticClassifierProtocol` using the existing `LLMClient`, `OllamaProvider`, `ModelManager`, and `IntentExtractionDraft` contracts.

## 2–3. Phase 5 Source Review Findings & Corrections Made

- **`src/schemas/intent.py`:** Made `IntentExtractionDraft.confidence` optional (`float | None = Field(default=None, ge=0.0, le=1.0)`) and explicitly non-authoritative; strengthened `IntentResult._validate_result_invariants` to reject `IntentCategory.UNSUPPORTED` with `ExtractionStatus.SUCCESS` and unresolved geographic requirements with `ExtractionStatus.SUCCESS`.
- **`app/orchestrator/entities.py`:** Updated `_extract_operations_and_limits()` to recognize `"vendor-wise MW node counts"`, `"compare MW and UBR node counts"`, `"cell count by vendor"`, `"number of nodes per circle"`, and `"count duplicate nodes"` without triggering `COUNT` on conceptual `"How does NETIQ count..."` questions. Hardened `normalize_draft_entities()` to validate domains, technologies, node types, and catalog report IDs/codes against `ReportSelector()._get_catalog()`, preserve unsupported/hallucinated values as `UnresolvedEntity`, assign `EntityOrigin.EXPLICIT` only when verified in `original_question` (otherwise `EntityOrigin.INFERRED`), and prevent `RequestedCircleScope.ALL` from overriding unresolved geographic entities.
- **`app/agents/intent_classifier.py`:** Refined `_is_entities_complete()` conservatively and flagged complex multi-operand comparisons (`"Compare Nokia 4G cells in Maharashtra with Ericsson 5G cells in Gujarat."`) with `requires_semantic_understanding=True` and `entities_complete=False`.

## 4–5. New Semantic Classifier Interface & Structured Inference Flow

```python
class SemanticClassifier:
    async def classify_semantic(
        self,
        question: str,
        *,
        stage_result: IntentClassificationStageResult,
        context_hint: ConversationContextHint | None = None,
    ) -> IntentExtractionDraft: ...

    def validate_semantic_draft(
        self,
        draft: IntentExtractionDraft,
        *,
        original_question: str,
        stage_result: IntentClassificationStageResult,
    ) -> DraftNormalizationResult: ...
```

## 6–9. Model Role, OllamaProvider, LLMClient & Model Identity Verification

- **`configs/models.yaml`:** Added `structured_understanding` under `models.roles` (`model: "qwen3:4b-instruct-2507-q4_K_M"`, `registry_key: "primary"`, `temperature: 0.0`, `max_tokens: 1024`, `think: false`). Preserved `intent_classifier` (`max_tokens: 8`, `think: false`) and `knowledge_agent` (`think: True`).
- **`src/adapters/llm/provider.py`:** Extended `OllamaProvider.generate(format: str | dict[str, Any] | None = None)` and added optional `done_reason: str | None = None` to `LLMResult`.
- **`app/llms/llm_client.py`:** Extended `LLMClient.generate_completion(..., format: str | dict[str, Any] | None = None)` forwarding `format` only when supplied, preserving `manager.is_role_available(role)` fail-closed `ModelVerificationError`.
- **`ModelManager`:** `validate_startup_models()` dynamically iterates `models.roles`, so `structured_understanding` is verified against the `primary` registry identity automatically.

## 10–14. System Prompt, Context Construction, JSON Schema & Validation

- **`app/llms/prompts.py`:** Added `SEMANTIC_UNDERSTANDING_SYSTEM_PROMPT` with 9 strict extraction/safety rules and 10 compact few-shot examples grounded in actual catalog IDs (`RAN_CELL_4G`, `MW_UBR_NODE_INVENTORY`).
- **Context Builder (`build_prompt_context`):** Sends only the user question, deterministic hint/operations, verified extracted entities, unresolved mentions, top catalog candidates, non-privileged `ConversationContextHint`, and canonical circle/intent/operation lists. Never sends cookies, JWTs, passwords, roles, raw report rows, or Oracle schema.
- **Validation:** Uses `IntentExtractionDraft.model_validate_json()`, rejects `done=false`, empty responses, top-level arrays, unknown enums, extra/auth fields, and invalid limits/filters, followed by `validate_semantic_draft()` (`normalize_intent_draft()`).

## 15–17. Error Handling, Bounded Retries & Security Boundaries

- **`SemanticErrorCategory`:** `MODEL_UNAVAILABLE`, `MODEL_IDENTITY_FAILURE`, `TIMEOUT`, `CONNECTION_ERROR`, `STRUCTURED_OUTPUT_UNSUPPORTED`, `INVALID_JSON`, `INVALID_SCHEMA`, `INCOMPLETE_GENERATION`, `INVALID_SEMANTIC_REQUEST`, `PROVIDER_ERROR`.
- **Retry Policy:** Normal path = 1 LLM call; bounded max 1 repair retry for `INVALID_JSON` / `INVALID_SCHEMA` / `INCOMPLETE_GENERATION`; 0 retries for `ModelVerificationError`, `OllamaModelNotFoundError`, `OllamaTimeoutError`, and `OllamaConnectionError`.
- **Observability:** Logs only `role`, `model`, `prompt_chars`, `latency_ms`, `tokens_in`, `tokens_out`, `validation_ok`, `error_category`, `retry_count`, and `model_calls`.

## 18–22. Evaluations, Ollama Compatibility & Test Results

- **Live Local Ollama Compatibility & 20-Question Live Model Evaluation:** **NOT EXECUTED** — local Ollama daemon at `http://localhost:11434` is not running in this environment (`ConnectTimeout`).
- **20-Question Deterministic-Stage Evaluation:** Captured in [`wbs_3_3_phase_6_sample_evaluation.json`](file:///d:/PROJECTS/NETQ%20GIT/netiq-agentic-ai/netiq-ai/docs/architecture/wbs_3_3_phase_6_sample_evaluation.json).
- **Mocked Unit Tests (`test_semantic_classifier.py`):** `32 passed` (verified after final edit).
- **Targeted Regression Suite (11 modules):** Captured in [`pytest_phase_6_regression_output.txt`](file:///d:/PROJECTS/NETQ%20GIT/netiq-agentic-ai/netiq-ai/docs/architecture/pytest_phase_6_regression_output.txt).

## 23–28. Git Diff, Limitations, Phase 7 Dependencies & Flowchart

- **Modified/Added Files:** `src/schemas/intent.py`, `src/adapters/llm/provider.py`, `app/llms/llm_client.py`, `app/llms/prompts.py`, `configs/models.yaml`, `app/orchestrator/entities.py`, `app/agents/intent_classifier.py`, `app/agents/semantic_classifier.py`, `tests/unit/test_semantic_classifier.py`.
- **Phase 7 Dependency:** Hybrid merge of `IntentClassificationStageResult` + validated `DraftNormalizationResult` into final `IntentResult` and `QueryRouter`.

```mermaid
flowchart TD
    Q["User Question + StageResult"] --> CTX["build_prompt_context()\n(Non-privileged, compact catalog & entities)"]
    CTX --> CALL["LLMClient.generate_completion()\nrole='structured_understanding'\nformat=IntentExtractionDraft JSON Schema"]
    CALL --> VAL{"done=True & Valid\nIntentExtractionDraft JSON?"}
    VAL -- No & retry=0 --> RETRY["1 Bounded Repair Retry"]
    RETRY --> VAL
    VAL -- No & retry=1 --> ERR["SemanticExtractionError\n(Typed technical failure)"]
    VAL -- Yes --> BOUND["validate_semantic_draft()\n(Catalog, vocab, provenance, geo safety)"]
    BOUND --> OUT["DraftNormalizationResult -> Phase 7 Hybrid Merge"]
```
