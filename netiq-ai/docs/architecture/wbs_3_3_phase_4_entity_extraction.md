# WBS 3.3 — Phase 4: Deterministic Entity Extraction and Canonical Normalization

## 1. Overview

Phase 4 implements offline, deterministic NETIQ entity extraction and canonical entity normalization in [`entities.py`](file:///d:/PROJECTS/NETQ%20GIT/netiq-agentic-ai/netiq-ai/app/orchestrator/entities.py), operating without Ollama, Java backend APIs, or Oracle access.

## 2. Implemented Architecture

```mermaid
flowchart TD
    Q["User Question (str)"] --> ID["_extract_identifiers()\nsite_ids, node_ids, cell_ids, link_ids, ip_addresses\n(masked spans)"]
    ID --> CIR["_extract_circles_and_scope()\nLongest-match-first, boundary & stopword safe,\nexclusion & ALL+specific conflict detection"]
    CIR --> VOC["Independent Vocabulary Extractors\ndomains, technologies, node_types, vendors,\nnetwork_elements, statuses, missing concepts"]
    VOC --> TIME["_extract_time_range()\nTODAY, YESTERDAY, LAST_N_DAYS, YYYY-MM-DD"]
    TIME --> OPS["_extract_operations_and_limits()\nCOUNT, GROUP_BY, COMPARE, TOP_N, EXPORT, limit"]
    OPS --> REP["ReportSelector.select_report()\nMATCH / AMBIGUOUS / NO_MATCH"]
    REP --> RES["DeterministicExtractionResult"]

    DRAFT["IntentExtractionDraft / DraftExtractedEntities"] --> NORM["normalize_intent_draft() / normalize_draft_entities()\nPer-operand SubRequest normalization"]
    NORM --> NRES["DraftNormalizationResult\n(ExtractedEntities + UnresolvedEntity + EntityProvenance)"]
```

## 3. Key Capabilities & Normalization Rules

| Component | Behavior Implemented |
| :--- | :--- |
| **Canonical Circles** | Reuses `CANONICAL_GEOGRAPHIC_CIRCLES` (23 codes) and `src.session.identity._ALIASES`. Maps `Mumbai`/`MUM -> MU`, `Karnataka`/`KA`/`KAR -> KK`, `UP East`/`UP-E`/`UPE -> UE`, `UP West`/`UP-W`/`UPW -> UW`, `Chennai`/`CHN -> CN`, `Tamil Nadu -> TN`, `Odisha`/`Orissa`/`OD -> OR`, etc. |
| **Ambiguous & Unresolved Circles** | Bare `UP` / `Uttar Pradesh` -> `UnresolvedEntity(reason="ambiguous_circle", candidate_values=["UE", "UW"])`. `JH`/`Jharkhand` and sub-circles `ROTN`/`ROB` remain unresolved. |
| **Domain Pseudo-Circles** | `FTTH` and `WIRELINE` are routed to `domains` (`FTTH`, `Wireline`), never `circles`. |
| **Safe Boundary & Idiom Matching** | Identifier spans (`CELL_4G_BR_001`, `SITE_MU_09`, IPs) and phrasal idioms (`up and running`) are masked before circle matching; lowercase `or`/`as` and uppercase conjunctions (`RAN OR MW`) do not trigger `OR`/`AS`. |
| **Scope & Conflicts** | Distinguishes `Pan India`/`all circles` (`ALL`) from noun-modifying `all` (`"Show all Nokia nodes in Punjab"` -> `SPECIFIC` `PB`; `"Show all Nokia nodes"` -> `UNSPECIFIED`). Flags `ALL + specific` and geographic exclusions (`except Punjab`) with `has_geographic_conflict=True` and `needs_clarification=True`. |
| **Independent Dimensions** | `domains`, `technologies`, and `node_types` (`eNodeB/eNB -> ENODEB`, `gNodeB/gNB -> GNODEB`, `SRAN -> SRANBS`, `Ghost node -> GHOST`, `BTS -> BTS`) are extracted independently without cross-inference. |
| **Vendors & Network Elements** | Case-insensitive canonical vendor normalization (`Nokia`, `Ericsson`, `Huawei`, `ZTE`, etc.) while preserving unknown vendor names in draft normalization. Specific elements (`Ethernet port`) suppress generic `port`. |
| **Identifiers & Time** | Explicit-context `site_ids`, `node_ids`, `cell_ids`, `link_ids`, IPv4, and IPv6 extraction preserving case and leading zeros; relative and explicit `TimeRange` extraction with optional `reference_date`. |
| **Draft & Compound Normalization** | `normalize_intent_draft()` normalizes top-level entities and each `DraftSubRequest` independently without flattening operands. |

## 4. Verification Artifacts

- **Implementation:** [`entities.py`](file:///d:/PROJECTS/NETQ%20GIT/netiq-agentic-ai/netiq-ai/app/orchestrator/entities.py)
- **Extraction Unit Tests:** [`test_entity_extraction.py`](file:///d:/PROJECTS/NETQ%20GIT/netiq-agentic-ai/netiq-ai/tests/unit/test_entity_extraction.py)
- **Normalization Unit Tests:** [`test_entity_normalization.py`](file:///d:/PROJECTS/NETQ%20GIT/netiq-agentic-ai/netiq-ai/tests/unit/test_entity_normalization.py)
- **22 Sample Extractions (JSON):** [`wbs_3_3_phase_4_sample_extractions.json`](file:///d:/PROJECTS/NETQ%20GIT/netiq-agentic-ai/netiq-ai/docs/architecture/wbs_3_3_phase_4_sample_extractions.json)

## 5. Test Results Summary

- **Phase 4 Unit Suite (`test_entity_extraction.py` + `test_entity_normalization.py`):** `80 passed in 0.73s`
- **Phase 4 Baseline Regression (`test_intent_schema.py`, `test_session_memory.py`, `test_structured_planner.py`, `test_report_selector_catalog.py`, `test_llm_prompt_contracts.py`):** `84 passed in 3.78s`
- **Pre-existing Baseline Note:** `tests/unit/test_knowledge_grounding.py::test_knowledge_agent_uses_concise_bounded_generation[asyncio]` fails on the unmodified repository baseline because `configs/models.yaml#L76` sets `think: True` (outside Phase 4 scope).
