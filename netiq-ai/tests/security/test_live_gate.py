"""LIVE: every NETIQ read report is open to a user who may see every circle. A report the live check hasn't passed
may not apply the circle, so a user limited to some circles gets checked reports only. Write APIs stay blocked."""

import httpx
import pytest

import src.adapters.netiq_http.client as client_mod
from src.adapters.netiq_http.allowed_api import AllowlistPolicy, SecurityViolationError, UnverifiedContractError
from src.adapters.netiq_http.client import NetIQHttpClient
from src.schemas.reports import ReportQuery
from src.settings.env import ApiMode


def _report(verified: bool) -> dict:
    api = {"method": "POST", "path": "/api/nodes/reports/node-report",
           "verification_status": "VERIFIED" if verified else "UNVERIFIED", "production_eligible": verified}
    return {"id": "RAN_ENODEB", "domain": "RAN", "report_code": "node-report", "api": api}


async def _live_call(monkeypatch, verified: bool, circles, export: bool = False) -> list:
    monkeypatch.setattr(client_mod, "load_report_definition", lambda report_id: _report(verified))
    calls = []

    def netiq(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if export:
            return httpx.Response(200, content=b"PK-xlsx", headers={
                "content-type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"})
        return httpx.Response(200, json={"success": True, "data": [], "content": [], "totalElements": 0})

    client = NetIQHttpClient(mode=ApiMode.LIVE, transport=httpx.MockTransport(netiq))
    query = ReportQuery(report_id="RAN_ENODEB", circle="BR")
    try:
        if export:
            await client.export_report_file(query, user_permitted_circles=circles)
        else:
            await client.execute_report_query(query, user_permitted_circles=circles)
    finally:
        await client.close()
    return calls


def test_allowlist_lets_live_read_apis_through_checked_or_not():
    assert AllowlistPolicy().evaluate(method="GET", path="/api/cells/4g", mode="LIVE")  # a path still UNVERIFIED


@pytest.mark.parametrize("method, path", [("DELETE", "/api/cells/4g"), ("POST", "/api/not/on/the/list")])
def test_live_still_refuses_writes_and_apis_off_the_list(method, path):
    with pytest.raises(SecurityViolationError):
        AllowlistPolicy().evaluate(method=method, path=path, mode="LIVE")


@pytest.mark.anyio
@pytest.mark.parametrize("export", [False, True])
async def test_a_user_who_sees_every_circle_gets_an_unchecked_report(monkeypatch, export):
    assert await _live_call(monkeypatch, verified=False, circles=["*"], export=export)


@pytest.mark.anyio
@pytest.mark.parametrize("circles", [["BR"], ["BR", "AS"], None])
@pytest.mark.parametrize("export", [False, True])
async def test_a_circle_user_gets_no_unchecked_report(monkeypatch, circles, export):
    calls = []
    with pytest.raises(UnverifiedContractError):
        calls = await _live_call(monkeypatch, verified=False, circles=circles, export=export)
    assert calls == []  # NETIQ was never called


@pytest.mark.anyio
async def test_a_circle_user_gets_a_checked_report(monkeypatch):
    assert await _live_call(monkeypatch, verified=True, circles=["BR"])
