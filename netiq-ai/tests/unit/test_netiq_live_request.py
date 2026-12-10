"""The request sent to NETIQ in LIVE mode has the shape the Java report APIs read (checked on the local NETIQ).

The running NETIQ applies the circle only from `filters.circle` (a top-level circle alone is ignored); the NETIQ
screen sends it in both places, and so do we. Vendor / technology / subCategory are read from `filters`. A null
`columns` or `filters` makes NETIQ fail with a bare HTTP 500, so both are always sent, empty when unused.
"""
import json

import httpx
import pytest

import src.adapters.netiq_http.client as client_mod
from src.adapters.netiq_http.client import CircleRequiredError, NetIQHttpClient
from src.schemas.reports import ReportQuery
from src.settings.env import ApiMode


def _report(**api_extra):
    api = {"method": "POST", "path": "/api/nodes/reports/node-report",
           "verification_status": "VERIFIED", "production_eligible": True, **api_extra}
    return {"id": "RAN_ENODEB", "domain": "RAN", "report_code": "node-report", "api": api}


async def _sent_body(monkeypatch, query: ReportQuery, report: dict | None = None,
                     circles: list[str] | None = None, sent: dict | None = None) -> dict:
    monkeypatch.setattr(client_mod, "load_report_definition", lambda report_id: report or _report())
    sent = {} if sent is None else sent

    def netiq(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return httpx.Response(200, json={"success": True, "data": [], "content": [], "totalElements": 0})

    client = NetIQHttpClient(mode=ApiMode.LIVE, transport=httpx.MockTransport(netiq))
    monkeypatch.setattr(client.allowlist_policy, "evaluate", lambda method, path, mode: {})
    try:
        await client.execute_report_query(query, user_permitted_circles=circles)
    finally:
        await client.close()
    return sent


@pytest.mark.anyio
@pytest.mark.parametrize("circles", [["DL", "MH"], []])
async def test_no_netiq_call_without_a_circle_for_a_user_with_several_circles(monkeypatch, circles):
    """Without a circle NETIQ sends every circle (its report APIs need no login), so the user must name one."""
    sent: dict = {}
    with pytest.raises(CircleRequiredError):
        await _sent_body(monkeypatch, ReportQuery(report_id="RAN_ENODEB"), circles=circles, sent=sent)
    assert sent == {}  # NETIQ was never called


@pytest.mark.anyio
@pytest.mark.parametrize("circles, sent_circle", [(["DL"], "DL"), (["*"], None), (["DL", "MH"], "MH")])
async def test_a_circle_is_sent_unless_the_user_may_see_all(monkeypatch, circles, sent_circle):
    """One circle: used without asking. All circles ("*"): no circle means PAN India. Several: the named one."""
    query = ReportQuery(report_id="RAN_ENODEB", circle="MH" if sent_circle == "MH" else None)
    body = await _sent_body(monkeypatch, query, circles=circles)
    assert body["filters"].get("circle") == sent_circle and body.get("circle") == sent_circle


@pytest.mark.anyio
async def test_columns_and_filters_are_never_null(monkeypatch):
    body = await _sent_body(monkeypatch, ReportQuery(report_id="RAN_ENODEB"))
    assert body["columns"] == [] and body["filters"] == {}
    assert body["page"] == 0 and body["size"] == 50


@pytest.mark.anyio
async def test_unset_values_are_left_out(monkeypatch):
    """Java fills its own defaults (sort direction "asc", no circle = all the user may see); a null overrides them."""
    body = await _sent_body(monkeypatch, ReportQuery(report_id="RAN_ENODEB"))
    assert not [k for k, v in body.items() if v is None]
    assert "circle" not in body and "sortBy" not in body and "sortDirection" not in body


@pytest.mark.anyio
async def test_circle_goes_in_filters_and_top_level_and_vendor_technology_in_filters(monkeypatch):
    query = ReportQuery(report_id="RAN_ENODEB", circle="DL", filters={"vendor": ["Nokia"], "technology": "4G"})
    body = await _sent_body(monkeypatch, query)
    assert body["circle"] == "DL"
    assert body["filters"] == {"circle": "DL", "vendor": "Nokia", "technology": "4G"}  # one-item list -> its value


@pytest.mark.anyio
async def test_only_the_checked_circle_reaches_netiq(monkeypatch):
    """NETIQ filters by `filters.circle`, so a circle left in the filters must never get past the circle check."""
    query = ReportQuery(report_id="RAN_ENODEB", circle="DL", filters={"circle": "MH"})
    assert (await _sent_body(monkeypatch, query))["filters"] == {"circle": "DL"}
    no_circle = await _sent_body(monkeypatch, ReportQuery(report_id="RAN_ENODEB", filters={"circle": "MH"}))
    assert "circle" not in no_circle["filters"] and "circle" not in no_circle


@pytest.mark.anyio
async def test_our_column_names_are_not_sent_as_java_column_filters(monkeypatch):
    """Java `columns` are column filters ({key, operator, value}); plain names would be refused, so none are sent."""
    body = await _sent_body(monkeypatch, ReportQuery(report_id="RAN_ENODEB", columns=["Node Name", "Circle"]))
    assert body["columns"] == []


@pytest.mark.anyio
@pytest.mark.parametrize("token, expected", [(None, None), ("abc123", "Bearer abc123")])
async def test_live_mode_works_without_a_token_and_sends_one_when_set(monkeypatch, token, expected):
    """NETIQ's report APIs need no login today, so LIVE mode must not stop when NETIQ_API_AUTH_TOKEN is empty."""
    from src.settings.env import settings
    monkeypatch.setattr(settings, "netiq_api_mode", ApiMode.LIVE)
    monkeypatch.setattr(settings, "netiq_api_auth_token", token)
    monkeypatch.setattr(client_mod, "load_report_definition", lambda report_id: _report())
    seen: list[httpx.Request] = []

    def netiq(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"success": True, "data": [], "total": 0})

    client = NetIQHttpClient(transport=httpx.MockTransport(netiq))
    monkeypatch.setattr(client.allowlist_policy, "evaluate", lambda method, path, mode: {})
    try:
        await client.execute_report_query(ReportQuery(report_id="RAN_ENODEB"))
    finally:
        await client.close()
    assert seen[0].headers.get("Authorization") == expected


@pytest.mark.anyio
async def test_node_reports_still_send_the_node_type(monkeypatch):
    body = await _sent_body(monkeypatch, ReportQuery(report_id="RAN_ENODEB"), _report(node_type="ENODEB"))
    assert body["nodeType"] == "ENODEB"


@pytest.mark.anyio
async def test_a_get_report_sends_its_filters_as_query_parameters(monkeypatch):
    """GET reports (the daily change summary) read each filter as a query parameter; only the checked circle goes."""
    monkeypatch.setattr(client_mod, "load_report_definition",
                        lambda report_id: _report(method="GET", path="/api/v1/ai/daily-change/summary"))
    sent: dict = {}

    def netiq(request: httpx.Request) -> httpx.Response:
        sent.update(request.url.params)
        return httpx.Response(200, json={"success": True, "data": []})

    client = NetIQHttpClient(mode=ApiMode.LIVE, transport=httpx.MockTransport(netiq))
    monkeypatch.setattr(client.allowlist_policy, "evaluate", lambda method, path, mode: {})
    query = ReportQuery(report_id="AI_DAILY_NETWORK_CHANGE_SUMMARY", circle="DL",
                        filters={"vendor": ["NOKIA"], "technology": "4G", "circle": "MH"})
    try:
        await client.execute_report_query(query, user_permitted_circles=["DL", "MH"])
    finally:
        await client.close()
    assert (sent["vendor"], sent["technology"], sent["circle"]) == ("NOKIA", "4G", "DL")
