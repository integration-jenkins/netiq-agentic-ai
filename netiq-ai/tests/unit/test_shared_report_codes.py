"""Reports that share a NETIQ report code must still send different requests (design doc: Routing, section 5.5)."""
import json

import httpx
import pytest

import src.adapters.netiq_http.client as client_mod
from app.orchestrator.planner import unavailable_reason
from src.adapters.netiq_http.client import NetIQHttpClient
from src.schemas.reports import ReportQuery
from src.settings.env import ApiMode
from src.settings.loader import load_catalog_config, load_report_definition


def _request_key(report_id):
    report = load_report_definition(report_id)
    api = report["api"]
    # The same call may serve two reports that read different parts of NETIQ's reply (dashboard tiles, audit insights)
    rows_path = (report.get("response_mapping") or {}).get("rows_path")
    return api["method"], api["path"], api.get("node_type"), json.dumps(api.get("body_extra") or {}, sort_keys=True), rows_path


def test_no_two_callable_reports_send_the_same_request():
    callable_ids = [r["id"] for r in load_catalog_config()["reports"] if not unavailable_reason(r["id"])]
    keys = {}
    for report_id in callable_ids:
        keys.setdefault(_request_key(report_id), []).append(report_id)
    assert {k: v for k, v in keys.items() if len(v) > 1} == {}


@pytest.mark.parametrize("report_id", [
    "MW_CONFIGURATION_VALIDATION", "MW_PLANNED_VS_CONFIGURED_ALL_VALIDATION", "MW_MIDS_VALIDATION",
])
def test_mw_views_served_by_another_netiq_api_are_not_available_yet(report_id):
    # Their NETIQ API is on the allowed list (read-only); what's missing is the request values for each view
    reason = unavailable_reason(report_id)
    assert "setup for it is not finished" in reason and "allowed list" not in reason


def test_the_real_planned_vs_configured_report_stays_available():
    assert unavailable_reason("MW_PLANNED_VS_CONFIGURED") is None


@pytest.mark.anyio
@pytest.mark.parametrize("report_id, node_type", [
    ("RAN_ENODEB", "ENODEB"), ("RAN_GNODEB", "GNODEB"), ("RAN_BTS", "BTS"), ("RAN_SRAN", "SRANBS"),
    ("RAN_GHOST_NODE", "GHOST"), ("RAN_NODE_INVENTORY", None),  # no nodeType = every node type
])
async def test_node_report_sends_the_node_type_at_the_top_of_the_body(monkeypatch, report_id, node_type):
    def verified(rid):
        report = load_report_definition(rid)
        return {**report, "api": {**report["api"], "verification_status": "VERIFIED", "production_eligible": True}}
    monkeypatch.setattr(client_mod, "load_report_definition", verified)

    sent = []

    def netiq(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"success": True, "data": [{"nodeId": "N1"}],
                                         "pagination": {"page": 0, "size": 50, "totalRecords": 1, "hasNext": False}})

    client = NetIQHttpClient(mode=ApiMode.LIVE, transport=httpx.MockTransport(netiq))
    client.allowlist_policy.evaluate = lambda method, path, mode: {"read_only": True}
    await client.execute_report_query(ReportQuery(report_id=report_id, circle="DL"))
    await client.close()
    assert sent[0].get("nodeType") == node_type
    assert "nodeType" not in sent[0]["filters"]


# A report switched on while NETIQ had nothing in any circle (verify_live_apis `checked_empty`) may say "none";
# records NETIQ sends later were never checked (circle, columns), so they are not shown.
@pytest.mark.anyio
@pytest.mark.parametrize("rows, shown", [
    ([], True),
    ([{"total": 0, "missing": 0}], True),  # a summary of zeros
    ([{"nodeId": "N1", "circle": "DL"}], False),
])
async def test_a_report_switched_on_while_empty_never_shows_unchecked_records(monkeypatch, rows, shown):
    from src.adapters.netiq_http.client import NeedsRecheckError

    def switched_on_while_empty(rid):
        report = load_report_definition(rid)
        return {**report, "api": {**report["api"], "verification_status": "VERIFIED", "production_eligible": True,
                                  "checked_empty": True}}
    monkeypatch.setattr(client_mod, "load_report_definition", switched_on_while_empty)

    def netiq(request):
        return httpx.Response(200, json={"success": True, "data": rows, "total": len(rows)})

    client = NetIQHttpClient(mode=ApiMode.LIVE, transport=httpx.MockTransport(netiq))
    client.allowlist_policy.evaluate = lambda method, path, mode: {"read_only": True}
    try:
        if shown:
            page = await client.execute_report_query(ReportQuery(report_id="DASH_CELLS_MISSING_LAC", circle="DL"))
            assert page.data == rows
        else:
            with pytest.raises(NeedsRecheckError):
                await client.execute_report_query(ReportQuery(report_id="DASH_CELLS_MISSING_LAC", circle="DL"))
    finally:
        await client.close()


def test_unchecked_records_get_a_plain_reply_asking_for_a_fresh_check():
    from app.orchestrator.chat_service import _REPORT_ERRORS
    from src.adapters.netiq_http.client import NeedsRecheckError
    text = next(t for cls, _, t in _REPORT_ERRORS if isinstance(NeedsRecheckError("x"), cls))
    assert "live check" in text and "{name}" in text
