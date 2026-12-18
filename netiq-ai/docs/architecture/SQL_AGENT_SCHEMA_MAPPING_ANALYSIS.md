# NETIQ SQL Agent — Schema Mapping Analysis

## 1. Existing Implementation Findings (Phase 1)
- `app/agents/sql_agent.py` and `src/adapters/oracle/read_only.py` (`connect` / `run_read_only`) were inspected: `sql_agent.py` was a 1-line placeholder, while `OracleSQLGuard` (`src/security/sql_guard.py`) and `run_read_only` (`src/adapters/oracle/read_only.py`) already existed.
- `configs/sql_allowlist.yaml` contained 5 synthetic placeholder tables (`RAN_CELLS`, `MW_NODES`, `MW_HOPS`, `FTTH_OLT_PORTS`, `AUDIT_DISCREPANCIES`).
- `src/api/routes/agents.py` (`POST /v1/agents/test` `sql_agent` branch) passed a hardcoded `ran_cells` schema hint to `LLMClient.generate_sql()`.
- `OracleSQLGuard` lacked alias-aware column validation, `SELECT *` rejection, `CIRCLE_ID` / `REFERENCE_PUBLIC` awareness, bind-placeholder circle resolution, and server-side AST `WHERE` wrapping/injection.

## 2. Metadata Reconciliation Findings (Phase 2)
- `data_model.json` & `schema_map.json`: **139 database objects** (62 Tables, 41 Views, 36 Materialized Views) and **3,467 columns**, with **0** missing objects between them.
- Access classifications in `data_model.json`:
  - `Allow`: 43 (42 deployed, 1 undeployed: `AI_MW_DEGRADATION_SCORE`)
  - `Allow (report view)`: 20 (19 deployed, 1 undeployed: `STABLE_DETAIL_VIEW`)
  - `Allow (reference)`: 4 (all deployed)
  - `Review`: 55 (includes `NODE_DUPLICATE_SUMMARY`, `CELL2G_DUPLICATE_SUMMARY`, `CELL4G_DUPLICATE_SUMMARY`, `CELL5G_DUPLICATE_SUMMARY`, `IP_AUDIT_REPORT_MV`, `SITE_ID_VALIDATION_VIEW`, `NODE_VIEW`)
  - `Deny`: 7
  - `Not needed`: 10
- Of the 65 deployed Allow-category objects, **2** (`ETHERNET_PORT`, `SITE_PREDICTION_VIEW`) have no `CIRCLE` or `CIRCLE_ID` column and remain blocked, leaving **63 SQL-eligible objects**.
- `reports_mapping.json`: **60 reports** across 9 domain labels (`RAN`: 14, `AI`: 11, `MW`: 10, `MW / UBR`: 9, `Wireline`: 6, `FTTH`: 4, `Stitching`: 3, `UBR`: 2, `Network`: 1).
- `NETIQ_RAN_Reports_Data_Description_v1.0.docx`: **25 documented RAN reports** across 8 subcategories.
- `NetIQ_Report_Column_Mapping (1).docx`: **57 column-definition groups / 1,233 UI-to-DTO mappings**; its `"DB Column (id)"` is a TypeScript ID, not a physical Oracle column (e.g., `CELL4G_DATA` uses `TAC_ID`, not `TAC`).

## 3. Contradictions & Unresolved Gaps
- **Circle count contradiction:** Canonical geographic policy (`src/schemas/intent.py`) defines **23 circles** (Mumbai=`MU`, Maharashtra=`MH`, Karnataka=`KK`), whereas `data_model.json` mentions 24 including `JH`. `JH` remains unverified and blocked.
- **Unresolved RAN fields:** `serving plane`, `connected board`, `frequency band`, and `Review`-marked duplicate summary views remain blocked with `INSUFFICIENT_SCHEMA`.
- **Pending domains:** `FTTH`, `Wireline`, `MW`, and `UBR` lack detailed business metadata and return `DOMAIN_METADATA_PENDING`.
- **155-question register (`I037`, `L021`, `L030`, `L042`, `L080`):** The external 155-question register is not present in the repository; benchmark evaluation for those 5 IDs is marked pending until supplied.
