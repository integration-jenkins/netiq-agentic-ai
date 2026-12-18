# NETIQ SQL Agent — Integration & Extension Guide

## 1. Loading the Registry & Regenerating `configs/sql_allowlist.yaml`
```python
from app.sql.registry import get_schema_registry, write_sql_allowlist_yaml

registry = get_schema_registry()
write_sql_allowlist_yaml()
```

## 2. Onboarding Pending Domains (FTTH, Wireline, MW/UBR)
1. Create `configs/sql_domains/<domain>.yaml` with `semantic_mappings`, `approved_relationships`, `business_rules`, and `unresolved_fields`.
2. Verify every referenced table and column against `schema_map.json` and `data_model.json`.
3. Remove the domain from `configs/sql_domains/pending_domains.yaml`.
4. Add unit and security tests in `tests/unit/` and `tests/security/`.

## 3. Testing the SQL Agent
- **API Endpoint:** `POST /v1/agents/test` with `{"agent": "sql_agent", "question": "...", "circle": "DL"}` (requires `developer` or `admin` role).
- **Offline Pytest Suite:**
  ```powershell
  $env:PYTHONPATH="netiq-ai;netiq-ai\src"
  pytest netiq-ai/tests/unit/test_sql_agent_schema_mapping.py netiq-ai/tests/security/ -v
  ```

## 4. Production Verification Required Before Enabling Live SQL
1. Obtain and evaluate the 155-question register (including `I037`, `L021`, `L030`, `L042`, `L080`).
2. Compare offline SQL counts against live NETIQ Java report counts on a read-only Oracle replica.
3. Explicitly review and approve any `Review` objects in `data_model.json` if needed for duplicate summaries.
