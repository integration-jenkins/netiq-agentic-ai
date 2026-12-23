"""NETIQ skips a column it doesn't filter by and sends every record, without saying so. A date is checked when it is
asked: the rows must be of that date, and a date no record has must give no rows. Dates are shown in India time."""
import json

import httpx
import pytest

import src.adapters.netiq_http.client as client_mod
from src.adapters.netiq_http.client import ColumnNotAppliedError, DateNotAppliedError, NetIQHttpClient
from src.adapters.netiq_http.response_adapters import ResponseAdapterRegistry, india_time
from src.schemas.reports import ReportQuery
from src.settings.env import ApiMode
from src.settings.loader import load_report_definition

DAY = {"key": "createdDate", "field": "createdDate", "header": "Created Date", "date": True, "operator": "EQUALS",
       "value": "2026-10-20"}
ON_DAY = {"nodeId": "N1", "createdDate": "2026-10-19T22:13:18.278+00:00"}  # 20 Oct, 03:43 in India
OTHER = {"nodeId": "N2", "createdDate": "2026-11-20T19:45:00.000+00:00"}


def _netiq(monkeypatch, on_day, total, ignores=False, **api):
    """A LIVE client on a NETIQ with these rows for 20 Oct; `ignores`: it sends the same rows for any date."""
    real = load_report_definition("RAN_CABINET_HARDWARE")
    report = {**real, "api": {**real["api"], "verification_status": "VERIFIED", "production_eligible": True, **api}}
    monkeypatch.setattr(client_mod, "load_report_definition", lambda report_id: report)
    asked = []

    def reply(request):
        col = json.loads(request.content)["columns"][0]
        asked.append(col)
        rows = on_day if ignores or "2026-10-20" in col.values() or col["operator"] == "IS_NOT_EMPTY" else []
        return httpx.Response(200, json={"success": True, "data": rows, "total": total if rows else 0,
                                         "message": "" if rows else "No Data Found!!"})
    client = NetIQHttpClient(mode=ApiMode.LIVE, transport=httpx.MockTransport(reply))
    monkeypatch.setattr(client.allowlist_policy, "evaluate", lambda method, path, mode: {})
    return client, asked


async def _ask(client, **update):
    return await client.execute_report_query(ReportQuery(report_id="RAN_CABINET_HARDWARE", circle="AS", size=2,
                                                         column_filters=[{**DAY, **update}]), user_permitted_circles=["*"])


@pytest.mark.anyio
async def test_a_date_netiq_applies_is_checked_once(monkeypatch):
    client, asked = _netiq(monkeypatch, [ON_DAY, ON_DAY], total=500)
    assert (await _ask(client)).pagination.totalRecords == 500
    assert len(asked) == 2 and asked[1]["value"] == "1900-01-01"  # the date no record has
    await _ask(client)
    assert len(asked) == 3  # already proved: not asked again


NODE = {"key": "nodeName", "field": "node_name", "header": "Node Name", "date": False, "operator": "IS_NOT_EMPTY", "prove": True}


@pytest.mark.anyio
@pytest.mark.parametrize("ignores", [False, True])
async def test_another_column_is_checked_once_with_a_value_no_record_has(monkeypatch, ignores):
    client, asked = _netiq(monkeypatch, [ON_DAY, ON_DAY], total=500, ignores=ignores)
    query = ReportQuery(report_id="RAN_CABINET_HARDWARE", circle="AS", size=2, column_filters=[NODE])
    if ignores:
        with pytest.raises(ColumnNotAppliedError):
            await client.execute_report_query(query, user_permitted_circles=["*"])
        return
    for _ in range(2):
        assert (await client.execute_report_query(query, user_permitted_circles=["*"])).pagination.totalRecords == 500
    assert [c["operator"] for c in asked] == ["IS_NOT_EMPTY", "EQUALS", "IS_NOT_EMPTY"] and "prove" not in asked[0]


@pytest.mark.anyio
@pytest.mark.parametrize("rows", [[OTHER, OTHER], [ON_DAY, ON_DAY]])
async def test_a_date_netiq_ignores_gives_no_count(monkeypatch, rows):
    client, _ = _netiq(monkeypatch, rows, total=500, ignores=True)
    with pytest.raises(DateNotAppliedError):
        await _ask(client)


@pytest.mark.anyio
@pytest.mark.parametrize("rows, total", [([], 0), ([ON_DAY], 1)])
async def test_rows_that_show_it_themselves_need_no_second_call(monkeypatch, rows, total):
    client, asked = _netiq(monkeypatch, rows, total)
    await _ask(client)
    assert len(asked) == 1


@pytest.mark.anyio
async def test_the_live_check_s_proof_is_enough(monkeypatch):
    client, asked = _netiq(monkeypatch, [ON_DAY, ON_DAY], total=500, column_filter=True)
    await _ask(client)
    assert len(asked) == 1


@pytest.mark.anyio
async def test_a_report_that_also_counts_the_nodes_date_may_show_other_dates(monkeypatch):
    client, asked = _netiq(monkeypatch, [ON_DAY, OTHER], total=500, date_filter_note="NETIQ also counts ...")
    assert (await _ask(client)).pagination.totalRecords == 500 and len(asked) == 2


@pytest.mark.parametrize("sent, shown", [
    ("2026-11-20T19:45:00.000+00:00", "2026-11-21 01:15:00"),  # NETIQ sends UTC; its screen shows India time
    ("2026-11-20T19:45:00Z", "2026-11-21 01:15:00"),
    ("2026-11-20T19:45:00.873", "2026-11-20 19:45:00"),  # no zone: already local
    ("2026-11-20", "2026-11-20"), ("AS1234", "AS1234"), (None, None), (5, 5),
])
def test_india_time(sent, shown):
    assert india_time(sent) == shown


def test_a_report_row_shows_dates_in_india_time():
    report = load_report_definition("RAN_CABINET_HARDWARE")
    page = ResponseAdapterRegistry.get_adapter(report).adapt(
        raw_json={"success": True, "data": [OTHER], "total": 1}, report_id="RAN_CABINET_HARDWARE", domain="RAN",
        endpoint="/x", report_code="cabinet")
    assert page.data[0]["createdDate"] == "2026-11-21 01:15:00" and page.data[0]["nodeId"] == "N2"
