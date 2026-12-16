# NETIQ Chatbot Feedback Fixes

This patch is based on the nine items in `NETIQ AI Chat boat Issue and Feedback.docx`.

## Implemented

1. **Circle counts:** the chatbot now calculates circle-wise and all-authorized-circle totals by requesting one authoritative `pagination.totalRecords` value per circle from NETIQ. It only includes circles granted to the logged-in user; a wildcard/admin may query the 23 canonical NETIQ circles. It does not substitute the one-row probe or first-page row count for the total.
2. **Column-wise counts:** a deterministic non-empty-value count is calculated per returned column. The answer is marked `PARTIAL` and explicitly states the row coverage if the retrieval safety limit prevents a full scan.
3. **Circle follow-ups:** a count request for a new circle (for example, BR followed by “now give me the count of AS circle”) retains the previous report and applies the newly named circle.
4. **Duplicate analysis primitives:** `find_duplicate_values` returns duplicate values, occurrence counts and matching rows for the supplied data. It is intentionally not enabled against an unverified live API contract (see blockers below).
5. **MW vs UBR:** an MW-only Site Report request is no longer answered with the combined MW/UBR Site Inventory endpoint.
6. **Duplicate report routing:** explicit duplicate-IP requests now select the dedicated `AUDIT_DUPLICATE_IP` definition rather than the ordinary RAN IP Inventory.
7. **Circle catalogue question:** “How many circles are present in NETIQ?” now returns the 23 geographic circle codes defined by the NETIQ Java Circle enum.
8. **Column names:** report column names are answered from the report metadata catalog, without depending on the first page containing records.
9. **Knowledge follow-ups:** the knowledge handler now supplies recent turns from the current session when the UI does not supply history. The indexed `NETIQ_Solution_Document_Knowledge_Base.md` now explicitly maps “disadvantages”, “drawbacks”, “weaknesses” and “cons” to the documented current-scope limitations.

## Important live-data limitations

- The uploaded catalog marks `AUDIT_DUPLICATE_IP` as `production_eligible: false`, with its response schema and field mapping `UNVERIFIED`. The code therefore does not silently enable this endpoint or claim an exact live duplicate count. NETIQ's API owner must verify the request/response contract before this report can be enabled for live use.
- `RAN_IP_INVENTORY` is also not production-eligible in the uploaded catalog. The duplicate-analysis utility is tested independently but cannot manufacture missing live report access.
- The uploaded catalog contains `MW_UBR_SITE_INVENTORY` (combined MW/UBR) but no verified MW-only Site Inventory definition/filter. The assistant now refuses to present the combined total as MW-only.
- Column-wise non-empty counts are exact only when the bounded retrieval is complete. If the result is truncated, the answer is explicitly marked partial. The backend must provide a verified aggregate endpoint for exact full-report column counts on datasets larger than the configured retrieval cap.

## Validation

The targeted regression set passed: **135 tests passed**.

The broader run excluding the two tests that require unavailable `chromadb` and `streamlit` collected 946 tests: **907 passed, 35 failed, 1 skipped, 2 xfailed and 1 xpassed**. The remaining failures include the unavailable Ollama daemon/model identity checks, missing `pyspellchecker`, and an existing audit-log assertion. Run the full suite in the project's configured environment with ChromaDB, Streamlit, Ollama models and optional spell-check dependency available.

## Deployment

1. Back up the current project and database.
2. Replace the project files with this patched folder; retain your local `.env` separately.
3. Rebuild the knowledge index after the knowledge-base wording update (the old ChromaDB index is not included in this patch):
   `python -m scripts.ingest_knowledge --force`
4. Run the test suite:
   `python -m pytest -q`
5. Start the backend and Streamlit UI using the commands in the project's README.

Do not copy `.env` from the patch archive; create/update it locally from `.env.example` and keep your real credentials.
