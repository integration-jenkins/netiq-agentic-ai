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
    api = load_report_definition(report_id)["api"]
    return api["method"], api["path"], api.get("node_type"), json.dumps(api.get("body_extra") or {}, sort_keys=True)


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
    assert "not on the assistant's allowed list" in unavailable_reason(report_id)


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
