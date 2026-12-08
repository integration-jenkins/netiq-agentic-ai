# WBS 3.3 — Phase 7: Unified Hybrid Intent Understanding Pipeline

## 1. Implementation Summary

Phase 7 implements the unified, stateless hybrid NLU pipeline in [`intent_understanding.py`](file:///d:/PROJECTS/NETQ%20GIT/netiq-agentic-ai/netiq-ai/app/orchestrator/intent_understanding.py) (`IntentUnderstandingService`), combining Phase 4 deterministic extraction, Phase 5 deterministic classification, semantic completeness assessment, Phase 6 single-call structured LLM inference, evidence-aware field-level merging, temporal validation, and strict `IntentResult` invariant enforcement.

## 2–3. Phase 6 Verification & Live Defect Corrections

All 8 live-evaluation defects identified in Phase 6 (`wbs_3_3_phase_6_live_evaluation.json`) were fixed and regression-tested:
- **Relative Date Hallucination (Q8):** Added number-word parsing (`last seven days` -> `LAST_7_DAYS`) and `_validate_temporal_merge()` so deterministic relative periods (`[reference_date - N, reference_date]` inclusive) override LLM-invented `7000-01-01`/`7000-01-07` dates.
- **Dropped Explicit Entities in Indirect Comparisons (Q3):** Preserved `PB`, `HR`, `5G`, `cell`, and constructed independent `SubRequest` operands even when the LLM omitted `HR`/`5G`/`cell`.
- **Dropped Requested Limit & Grain Mismatch (Q16):** Preserved `limit=1000` and `node` element while filtering out grain-mismatched `MW_CAPACITY_HOP`.
- **Incorrect Fast Path / Missing Operations (Q6):** Added number-word ranking (`top five` -> `limit=5`) and `top <N> vendors` -> `GROUP_BY` (`vendor`), preserving `TOP_N`, `COUNT`, and `GROUP_BY`.
- **Incomplete Combined Request (Q5):** Propagated `GHOST` node type and `RAN` domain into `sub_2` (`how many are in Delhi`) and suppressed mismatched `MW_UBR_NODE_INVENTORY`.
- **Lost Business Filter (Q9):** Preserved `incomplete site-related information` as `EntityFilter(field="missing_concept", operator=EQ, value="incomplete site-related information")` without assuming SQL `IS NULL`.
- **AND vs OR Technology Conjunction (Q12):** Added `TechnologyConjunction` (`AND`, `OR`, `UNSPECIFIED`) in `src/schemas/intent.py` and `entities.py` (`both 4G and 5G` -> `AND`, `4G or 5G` -> `OR`), without inferring `ENODEB`/`GNODEB`.
- **Unresolved Geographic Safety (Q13–Q14):** Unresolved `Jharkhand` and ambiguous `Uttar Pradesh` force `NEEDS_CLARIFICATION` and prevent `SUCCESS`, rejecting LLM-suggested `ALL` or contradictory circles.

## 4–7. Unified Service Interface, Flow, Fast Path & Completeness

```python
class IntentUnderstandingService:
    async def understand(
        self,
        question: str,
        *,
        context_hint: ConversationContextHint | None = None,
        reference_date: date | None = None,
        correlation_id: str | None = None,
    ) -> IntentResult: ...

    async def understand_with_diagnostics(
        self,
        question: str,
        *,
        context_hint: ConversationContextHint | None = None,
        reference_date: date | None = None,
        correlation_id: str | None = None,
    ) -> tuple[IntentResult, HybridUnderstandingDiagnostics]: ...
```

`assess_semantic_completeness()` checks for unresolved intent, missing ranking limit, missing grouping field, incomplete comparison operands, indirect comparisons (`more ... than ...`), vague `overview of` phrasing, missing previous context, missing domain/report target, and grain mismatches before allowing the zero-LLM deterministic fast path.

## 8–12. Merge Policies, Temporal Validation & IntentResult Invariants

- **Explicit > Inferred:** Verified explicit circles, vendors, technologies, conjunctions, IDs, limits, filters, and time expressions override contradictory LLM values.
- **Geographic Merge Policy:** `SPECIFIC` cannot become `ALL`; unresolved `JH`/`UP`/exclusions block `SUCCESS`; unrequested LLM circles are rejected.
- **Compound Operands:** `SubRequest` operands remain isolated and never flatten parent entities into each operand.
- **IntentResult Invariants (`src/schemas/intent.py`):** `NEEDS_CLARIFICATION` allows `intent=None` when clarification is needed before intent resolution (e.g. whitespace-only input); `FAILED` enforces `intent is None`; `UNSUPPORTED` cannot have `SUCCESS`; unresolved geographic entities cannot have `SUCCESS`.

## 13–16. Context Boundary, Error Fallback, Security & Concurrency

- **Context:** Uses `ConversationContextHint` without fabricating inherited entities or trusting model-supplied `referenced_result_id`.
- **Semantic Failure:** `SemanticExtractionError` returns `NEEDS_CLARIFICATION` if clear clarification is possible, otherwise non-routable `ExtractionStatus.FAILED` (`intent=None`)—never `UNSUPPORTED`.
- **Concurrency & Hardening (`semantic_classifier.py`):** Replaced mutable instance `last_call_stats` with `contextvars.ContextVar` + `classify_semantic_with_diagnostics()`, added `overall_timeout_seconds` (`asyncio.wait_for`), rejected `done_reason == "length"` even on syntactically valid JSON, and redacted sensitive patterns in `_sanitize_error_text()`.
- **Security:** Prompt injection, raw SQL, mutations, and live alarms exit deterministically with zero LLM calls.

## 17–21. Replay & Live Hybrid Evaluation Results

- **Phase 6 Recorded-Response Replay (Zero Ollama Calls, [`wbs_3_3_phase_7_replay_evaluation.json`](file:///d:/PROJECTS/NETQ%20GIT/netiq-agentic-ai/netiq-ai/docs/architecture/wbs_3_3_phase_7_replay_evaluation.json)):** `20` cases (`12` deterministic fast-path, `8` semantic replay); `SUCCESS=14, NEEDS_CLARIFICATION=4, UNSUPPORTED=2`.
- **Live Hybrid Evaluation (Deterministic-First + 5 Unseen Holdouts, [`wbs_3_3_phase_7_live_evaluation.json`](file:///d:/PROJECTS/NETQ%20GIT/netiq-agentic-ai/netiq-ai/docs/architecture/wbs_3_3_phase_7_live_evaluation.json)):**
  - Ollama `0.40.2`, `qwen3:4b-instruct-2507-q4_K_M`
  - `25` questions (`20` main + `5` unseen holdout)
  - Deterministic-only: `15 / 25` (`60.0%` fast-path coverage, mean `1.12 ms`)
  - Semantic invoked: `10 / 25` (mean `4786.23 ms`, `11` model calls, `1` repair retry)
  - Overall `p50`: `1.46 ms` | `p95`: `6881.2 ms` | Total wall time: `47.88s`
  - Status counts: `SUCCESS=18, NEEDS_CLARIFICATION=4, UNSUPPORTED=2, FAILED=1`

## 22–26. Regression Tests, Git Diff, Dependencies & Architecture Diagram

- **New Phase 7 Tests (`test_intent_understanding.py`):** `27 passed in 1.25s`
- **Targeted Regression Suite (12 modules):** Captured in [`pytest_phase_7_final_output.txt`](file:///d:/PROJECTS/NETQ%20GIT/netiq-agentic-ai/netiq-ai/docs/architecture/pytest_phase_7_final_output.txt)
- **Modified/Added Files:** `src/schemas/intent.py`, `app/orchestrator/entities.py`, `app/agents/intent_classifier.py`, `app/agents/semantic_classifier.py`, `app/orchestrator/intent_understanding.py`, `tests/unit/test_intent_understanding.py`, `docs/architecture/intent_extraction_draft.schema.json`.
- **Dependencies on Phases 8–10:** Phase 8 (full follow-up inheritance & ambiguity resolution), Phase 9 (security/boundary hardening), Phase 10 (`ChatService` integration).

```mermaid
flowchart TD
    Q["User Question"] --> DET["extract_entities_deterministic()\n(Once)"]
    DET --> CLS["IntentClassifier.classify(extraction=det)"]
    CLS --> SEC{"Empty or Security /\nUnsupported?"}
    SEC -- Empty --> CLAR["NEEDS_CLARIFICATION (intent=None)"]
    SEC -- Security/Unsupported --> UNS["UNSUPPORTED (0 LLM calls)"]
    SEC -- No --> COMP["assess_semantic_completeness()"]
    COMP -- "Complete & No Geo/Ctx Ambiguity" --> FAST["Deterministic Fast Path\nSUCCESS (0 LLM calls)"]
    COMP -- "Known Geo/Ctx Clarification" --> CLAR2["NEEDS_CLARIFICATION (0 LLM calls)"]
    COMP -- "Semantic Required" --> SEM["SemanticClassifier\n(1 call, max 1 retry, deadline)"]
    SEM -- Error --> FAIL["FAILED (intent=None) or Clarification"]
    SEM -- Draft --> MERGE["Evidence-Aware Merge\nExplicit > LLM, Geo Safety, Temporal, SubRequests"]
    MERGE --> OUT["Validated IntentResult"]
```
