# WBS 3.3 — Final Implementation Report: Intent Detection and Entity Extraction

## 1. Executive Summary

WBS 3.3 delivers the complete, end-to-end NETIQ Agentic AI natural-language understanding (NLU) pipeline across Phases 1–12:
- **Typed Internal Contracts (`src/schemas/intent.py`):** Pydantic v2 `IntentResult`, `IntentExtractionDraft`, `ExtractedEntities`, `SubRequest`, `FollowUpContext`, `UnresolvedEntity`, `EntityProvenance`, `TimeRange`, `EntityFilter`, `TechnologyConjunction`, and `CANONICAL_GEOGRAPHIC_CIRCLES` (23 canonical codes).
- **Deterministic Extraction & Canonical Normalization (`app/orchestrator/entities.py`):** Offline boundary-safe extraction of circles, domains, vendors, technologies, conjunctions (`AND`/`OR`), node types, network elements, case-preserved identifiers, operations, limits, missing-field business concepts, and inclusive/exclusive relative dates.
- **Deterministic Intent Classifier (`app/agents/intent_classifier.py`):** Rule-based classification (`REPORT`, `KNOWLEDGE`, `COMBINED`, `EXPORT`, `GREETING_OR_HELP`, `UNSUPPORTED`), security/guardrail checks, follow-up & pending clarification detection, and `SemanticClassifierProtocol`.
- **Single-Call Structured LLM Extractor (`app/agents/semantic_classifier.py`):** Uses `qwen3:4b-instruct-2507-q4_K_M` via `LLMClient` + `OllamaProvider` with dictionary JSON Schema `format`, `contextvars`-isolated diagnostics, overall async timeout, `done_reason == "length"` truncation rejection, and bounded max-1 repair retry.
- **Unified Hybrid Pipeline (`app/orchestrator/intent_understanding.py`):** `IntentUnderstandingService` combines deterministic fast-path, pre/post-merge completeness validation, evidence-aware field merging (`explicit > clarification > removal > inherited > semantic`), conservative geographic safety, independent compound operands, and Phase 8 multi-turn follow-up/clarification resolution.
- **ChatService Integration (`app/orchestrator/chat_service.py`):** Integrated into `ChatService.process_chat()` (serving both `POST /v1/chat` and `/v1/conversations/{id}/messages`) behind `settings.enable_hybrid_nlu` (`ENABLE_HYBRID_NLU=true`), preserving existing `ChatResponse`, `KnowledgeAgent`, `ReportSelector`, `AuthorizationService`, and `EXPORT_TOOL` contracts.

## 2–3. WBS 3.3 Scope & Boundaries

- **Included in WBS 3.3:** NL intent classification, entity extraction, canonical circle normalization, hybrid merge, follow-up & pending clarification resolution, security/prompt-injection guardrails, and `ChatService` integration.
- **Explicitly Outside WBS 3.3 (Downstream Dependencies):** Full API-first routing (`WBS 3.4`), persistent conversation-state synchronization (`WBS 3.5`), server-side report retrieval/filtering/aggregation (`WBS 3.8–3.10`), SQL Agent / text-to-SQL (`Task 4`), LIVE Java report execution, and authentication redesign (`request.user_permitted_circles` override in `src/api/routes/chat.py#L26` remains an auth-owner decision).

## 4–6. Baseline & Phase 7 Defect Corrections Implemented

All Phase 7 evaluation defects were resolved:
1. **Post-merge semantic completeness (`_validate_post_merge_completeness`):** Runs identically on deterministic and hybrid outputs before `SUCCESS`.
2. **Ranking & grouping completeness:** Recognizes `"largest"`, `"most"`, `"highest"` (`limit=1`, `DESC`), `"smallest"`, `"fewest"`, `"lowest"`, `"least"` (`limit=1`, `ASC`), `"top five"` (`limit=5`), `"which vendor"` (`GROUP_BY vendor`), `"which circle"` (`GROUP_BY circle`).
3. **Quantitative comparison:** `"more 5G cells than"` extracts both `COUNT` and `COMPARE` with 2 independent `SubRequest` operands (`PB`, `HR`).
4. **Overview ambiguity:** `"Give me an overview of the duplicate node report."` returns `NEEDS_CLARIFICATION` when no prior context resolves explanation vs data summary.
5. **Historical trend & relative date boundary:** Documented inclusive `[ref - (N - 1), ref]` for `last N days` (Dec 2–8, 2026 = 7 calendar days) and `[ref - N, ref - 1]` for `previous N days` (Dec 1–7, 2026 = 7 completed days), plus leap-year arithmetic; `"Show network changes over the last seven days."` returns `NEEDS_CLARIFICATION` when domain/element is absent.
6. **Node grain vs missing site info:** Suppresses `MW_UBR_SITE_INVENTORY` when primary grain is `node` and `site` appears only inside a missing-info filter.
7. **General FTTH inventory:** Returns `NEEDS_CLARIFICATION` when only `FTTH` domain is present without element/node/report.
8. **Code hygiene:** Added public `ReportSelector.get_catalog()`, synced `report_codes` when `report_candidates` are filtered, and eliminated unvalidated `model_copy` updates on final `IntentResult`.

## 7–8. Final Architecture & Execution Flow

```mermaid
flowchart TD
    REQ["POST /v1/chat or /v1/conversations/{id}/messages"] --> AUTH["Auth / SessionUser"]
    AUTH --> GUARD["ChatService._handle_guardrails()"]
    GUARD --> UIRULE{"UI Navigation / Rule Query\n(No data anchors)?"}
    UIRULE -- Yes --> KNOW["KnowledgeAgent"]
    UIRULE -- No --> NLU["IntentUnderstandingService.understand()"]
    NLU --> DET["extract_entities_deterministic() (Once)"]
    DET --> CLS["IntentClassifier.classify(extraction=det)"]
    CLS --> CTX{"Follow-up / Clarification\nwith fresh context?"}
    CTX -- Yes --> CTXM["_resolve_context_turn()"]
    CTX -- No --> COMP{"assess_semantic_completeness()\nComplete & no ambiguity?"}
    COMP -- Yes --> FAST["Deterministic Fast Path (0 LLM calls)"]
    COMP -- No --> SEM["SemanticClassifier (Qwen3 4B, max 1 retry)"]
    SEM --> MERGE["Evidence-Aware Merge + _validate_post_merge_completeness()"]
    FAST --> STATUS{"ExtractionStatus"}
    CTXM --> STATUS
    MERGE --> STATUS
    STATUS -- NEEDS_CLARIFICATION --> AMBIG["ChatResponse(status='AMBIGUOUS')"]
    STATUS -- UNSUPPORTED --> UNSUP["ChatResponse(status='NO_MATCH')"]
    STATUS -- FAILED --> ERR["ChatResponse(status='ERROR')"]
    STATUS -- SUCCESS --> ROUTE["Auth Check -> Knowledge / Report / Compare / Followup / Export"]
```

## 9–24. Follow-Up, Clarification, Security, Integration & Error Contracts

- **Follow-up & Pending Clarification (Phase 8):** `ConversationContextHint` carries non-privileged previous intent, operations, entities, report ID, pending clarification question, and `context_fresh`. Precedence: `explicit current > clarification answer > explicit removal > inherited context > semantic`. Cross-user context is isolated by `(user.username, session_id)` and `ResultAccessDeniedError`.
- **Security (Phase 9):** Prompt injections, raw SQL, inventory mutations, and live alarms are blocked deterministically (`UNSUPPORTED`) with zero LLM calls; `UserContext` authorization is enforced per requested circle before report retrieval; unimplemented `TOP_N`/`TREND`/`TechnologyConjunction.AND`/`missing_concept` operations are never silently executed as 1-page lists.
- **Integration (Phase 10):** `ChatService(retrieval_service, intent_service, enable_hybrid_nlu)` invokes `IntentUnderstandingService.understand()` once per request. Detailed downstream contracts for WBS 3.4, 3.5, 3.8–3.10, and Task 4 are documented in [`WBS_3_3_NLU_INTEGRATION_GUIDE.md`](file:///d:/PROJECTS/NETQ%20GIT/netiq-agentic-ai/netiq-ai/docs/architecture/WBS_3_3_NLU_INTEGRATION_GUIDE.md).

## 25–33. Final Evaluation Metrics & Performance Comparison

### Live 50-Question Hybrid Evaluation (`qwen3:4b-instruct-2507-q4_K_M`, Ollama `0.40.2`)
Full results: [`wbs_3_3_final_live_evaluation.json`](file:///d:/PROJECTS/NETQ%20GIT/netiq-agentic-ai/netiq-ai/docs/architecture/wbs_3_3_final_live_evaluation.json)

| Metric | Phase 6 (Forced Semantic, 19 Qs) | Phase 7 (Hybrid, 25 Qs) | Final WBS 3.3 (Hybrid, 50 Qs) |
| :--- | :--- | :--- | :--- |
| **Deterministic Fast-Path Coverage** | `0%` (forced LLM) | `60.0%` (`15/25`) | **`86.0%` (`43/50`)** |
| **Semantic Inference Rate** | `100%` (`19/19`) | `40.0%` (`10/25`) | **`14.0%` (`7/50`)** |
| **Intent Classification Accuracy** | `94.74%` (`18/19`) | — | **`100.0%` (`50/50`)** |
| **Status / Clarification Accuracy** | — | — | **`98.0%` (`49/50`)** |
| **Circle Normalization Accuracy** | `100.0%` (`19/19`) | — | **`98.0%` (`49/50`)** |
| **Repair Retries** | `0` | `1` | **`0`** |
| **Deterministic Mean Latency** | — | `1.12 ms` | **`2.86 ms`** |
| **Semantic Mean Latency** | `3300.6 ms` (warm) | `4786.23 ms` | **`3695.09 ms`** |
| **Overall p50 / p95 Latency** | `2977.2 / 5407.2 ms` | `1.46 / 6881.2 ms` | **`0.92 / 2852.66 ms`** |

## 34–43. Regression Results, Dependencies & Readiness Assessment

- **Final 17-Module Regression Suite:** Captured in [`pytest_wbs_3_3_final_output.txt`](file:///d:/PROJECTS/NETQ%20GIT/netiq-agentic-ai/netiq-ai/docs/architecture/pytest_wbs_3_3_final_output.txt).
- **Pre-existing Unrelated Baseline Failure:** `test_knowledge_grounding.py::test_knowledge_agent_uses_concise_bounded_generation[asyncio]` (`think: True` in `configs/models.yaml#L76`, preserved untouched per scope).
- **Readiness Distinction:**
  1. **WBS 3.3 Implementation Complete:** Yes (Phases 1–12 implemented and verified).
  2. **Acceptance Targets:** Met for intent accuracy (`100% >= 95%`), structured output validity (`100%`), zero unauthorized escalation (`0`), zero hallucinated canonical entities (`0`), bounded 1-call/1-retry inference, and zero-LLM deterministic fast path (`86%`).
  3. **Downstream Dependencies:** WBS 3.4 (API-first router), WBS 3.5 (persistent session sync), WBS 3.8–3.10 (report filtering/aggregation), Task 4 (SQL Agent), and auth-owner remediation of `request.user_permitted_circles` in `src/api/routes/chat.py#L26`.
  4. **Production Readiness:** NLU pipeline is ready for WBS 3.4 integration; full chatbot production readiness depends on completing downstream WBS tasks and LIVE-mode auth sign-off.


---

## Addendum — Targeted Acceptance Corrections & Verified Final Results

All final acceptance review defects were verified and resolved:
1. **Authoritative Hybrid NLU Routing:** Wrapped legacy export/comparison/follow-up/knowledge keyword branches inside `if not self.enable_hybrid_nlu:` in `ChatService.process_chat()` so legacy `"what is"` rules never override `IntentResult` when `ENABLE_HYBRID_NLU=true`.
2. **Downstream Entity & Operation Preservation:** Forwarded `vendors`, `technologies`, `node_types`, `site_ids`, `node_ids`, `cell_ids`, `link_ids`, `ip_addresses`, `time_range`, `limit`, `sort_direction`, and `group_by` into `ReportQuery.filters`, and blocked unimplemented downstream filters/aggregations (`TOP_N`, `TREND`, `GROUP_BY`, `SUMMARY`, `COUNT` without single matched report, `vendors`, `node_types`, identifiers, `time_range`, `missing_concept`, `TechnologyConjunction.AND`, multi-circle `ALL`) with a truthful `NO_MATCH` limitation rather than executing an unfiltered report.
3. **Comparison & Export Safety:** Restricted `_handle_comparison` to simple homogeneous 2-circle comparisons with verified `domains` or `MATCH`/`AMBIGUOUS` report selection (blocking heterogeneous comparisons without defaulting to `RAN_CELL_4G`); separated follow-up `EXPORT` of `last_result_id` from newly requested dataset exports.
4. **Explicit `report_id` & Auth Hardening:** Removed the `explicit_report_id` bypass so NLU always runs; removed `request.user_permitted_circles`/`["*"]`/`request.user_roles` fallbacks in `ChatService.process_chat()` (fail-closed `PermissionError` if empty); restricted `src/api/routes/chat.py` `request.user_permitted_circles` override strictly to non-enforced `MOCK` mode.
5. **Context Freshness & Quantitative Comparison:** Added bounded FIFO/TTL eviction (`SESSION_IDLE_TIMEOUT`, max 200 entries) on `_nlu_contexts`; fixed Q22 (`"I want to know whether Punjab has more 5G cells than Haryana."`) to resolve deterministically (`COUNT`+`COMPARE`, `PB`, `HR`, `5G`, `cell`, 2 `SubRequest`s, `SUCCESS`, `0` LLM calls).

### Corrected 50-Question Live Hybrid Evaluation ([`wbs_3_3_final_verified_live_evaluation.json`](file:///d:/PROJECTS/NETQ%20GIT/netiq-agentic-ai/netiq-ai/docs/architecture/wbs_3_3_final_verified_live_evaluation.json))
- **Fast-Path Coverage:** `44/50` (`88.0%`, deterministic mean `6.18 ms`)
- **Semantic Inference:** `6/50` (`12.0%`, semantic mean `4098.45 ms`, `6` calls, `0` retries)
- **Strict Intent Accuracy:** `49/50` (`98.0%`)
- **Extraction Status Accuracy:** `50/50` (`100.0%`)
- **Clarification Accuracy:** `100.0%`
- **Supported Circle Normalization Accuracy:** `45/45` (`100.0%`) *(45 supported queries; 5 `UNSUPPORTED` security/mutation queries excluded from entity scoring)*
- **Unsafe or Incomplete `SUCCESS` Count:** `0`
- **Overall Latency:** `p50 = 4.01 ms`, `p95 = 3059.93 ms`
