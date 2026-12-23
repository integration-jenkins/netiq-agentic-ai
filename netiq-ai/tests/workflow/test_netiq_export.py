"""Excel export of a LIVE answer: the whole file comes from NETIQ's own export (POST /api/nodes/{reportType}/export).

The chat table holds only the first page, so an Excel file built from it would hold only those rows. When NETIQ has
more, it builds the full file itself, for the same report, circle and filters as the answer. Only that one export
call is allowed: never the export job (it writes a job and a file on NETIQ) or the scheduler. Anything that doesn't
qualify, or a NETIQ export that fails, gets our own file, which then states the real total.
"""
import io
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

import src.api.routes.export as export_mod
from src.adapters.netiq_http.allowed_api import AllowlistPolicy
from src.adapters.netiq_http.client import CircleRequiredError, NetIQClientError, NetIQHttpClient
from src.api.app import create_app
from src.schemas.reports import ReportQuery
from src.security import netiq_login
from src.session.result_store import default_result_store
from src.settings.env import ApiMode
from src.tools.export.excel import default_excel_export_service

client = TestClient(create_app())
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _netiq_file() -> bytes:
    wb = Workbook()
    wb.active.append(["NE Name", "Vendor"])
    wb.active.append(["BR_ENB_1", "Nokia"])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


NETIQ_FILE = _netiq_file()


@pytest.fixture
def session(monkeypatch, tmp_path):
    monkeypatch.setattr(default_excel_export_service, "export_dir", tmp_path)  # keep test files out of data/exports
    sid = netiq_login._create_session({"username": "exp_user", "id": "exp_user", "role": None,
                                        "permissions": [], "circleList": ["BR"]})
    yield {"X-Session-ID": sid}
    netiq_login.logout(sid)


@pytest.fixture
def netiq(monkeypatch):
    """NETIQ in LIVE mode; `calls` keeps every request it got. Set `reply` to change its answer."""
    state = {"calls": [], "reply": lambda: httpx.Response(200, content=NETIQ_FILE, headers={"Content-Type": XLSX})}

    def handler(request: httpx.Request) -> httpx.Response:
        state["calls"].append((request.method, request.url.path, json.loads(request.content or b"{}")))
        return state["reply"]()

    # A fresh allowlist from configs/allowed_apis.yaml: some older tests replace the shared one's check for good
    monkeypatch.setattr(export_mod, "_netiq", NetIQHttpClient(mode=ApiMode.LIVE, allowlist_policy=AllowlistPolicy(),
                                                              transport=httpx.MockTransport(handler)))
    return state


def _answer(**overrides) -> str:
    fields = dict(owner_username="exp_user", report_id="RAN_ENODEB", report_name="RAN eNodeB Inventory", circle="BR",
                  domain="RAN", columns=[], rows=[{"neName": "BR_ENB_1"}, {"neName": "BR_ENB_2"}], sources=[],
                  applied_filters={"circle": "BR", "vendor": "Nokia"}, data_version=None, data_as_of=None,
                  mode="LIVE", total_records=3842)
    return default_result_store.save_result(**{**fields, **overrides}).result_id


def _export(session, rid: str) -> tuple[dict, bytes]:
    meta = client.post("/v1/export", headers=session, json={"resultId": rid, "format": "XLSX"})
    assert meta.status_code == 200, meta.text
    file = client.get(f"/v1/export/{meta.json()['fileId']}", headers=session)
    assert file.status_code == 200
    return meta.json(), file.content


def _metadata(content: bytes) -> dict:
    return {row[0]: row[1] for row in load_workbook(io.BytesIO(content))["Metadata"].iter_rows(values_only=True)}


def test_a_live_answer_with_more_records_gets_netiqs_whole_file(session, netiq):
    meta, content = _export(session, _answer())
    assert content == NETIQ_FILE and meta["rowCount"] == 3842
    [(method, path, body)] = netiq["calls"]
    assert (method, path) == ("POST", "/api/nodes/node-report/export")
    assert body["exportFormat"] == "XLSX" and body["nodeType"] == "ENODEB"
    assert body["filters"] == {"circle": "BR", "vendor": "Nokia"} and body["circle"] == "BR"


def test_netiqs_file_keeps_the_column_condition_of_the_answer(session, netiq):
    cond = {"key": "nodeName", "operator": "CONTAINS", "value": "PATNA", "field": "nodeName", "header": "Node Name"}
    _export(session, _answer(applied_filters={"circle": "BR", "columns": [cond], "show_columns": ["neName"]}))
    [(_, _, body)] = netiq["calls"]
    assert body["columns"] == [{"key": "nodeName", "operator": "CONTAINS", "value": "PATNA"}]
    assert body["filters"] == {"circle": "BR"}


@pytest.mark.anyio
async def test_an_answer_joined_from_several_circles_never_gets_netiqs_every_circle_file(netiq):
    rid = _answer(circle=None, applied_filters={"circles": ["BR", "DL"]})
    result = default_result_store.get_result(result_id=rid, username="exp_user", is_admin=False, permitted_circles=["*"])
    assert await export_mod._netiq_file(result, ["*"]) is None and netiq["calls"] == []


@pytest.mark.parametrize("answer", [
    {"mode": "MOCK"},                                                        # sample data: nothing to fetch
    {"total_records": 2},                                                    # the table already has every record
    {"total_records": None},                                                 # comparison tables: no NETIQ total
    {"applied_filters": {"circle": "BR", "followup_filter": "BR_ENB_1"}},    # filtered in Python, not by NETIQ
    {"total_records": 10_000_000},                                           # bigger than the export limit
    {"report_id": "MW_UBR_NODE_VALIDATION"},                                 # an audit report, not a node report
])
def test_other_answers_get_our_own_file_and_netiq_is_not_called(session, netiq, answer):
    meta, content = _export(session, _answer(**answer))
    assert netiq["calls"] == [] and content != NETIQ_FILE
    assert meta["rowCount"] == 2 and _metadata(content)["Total Exported Records"] == 2


@pytest.mark.parametrize("reply", [
    lambda: httpx.Response(500, text="Export failed: boom"),
    lambda: httpx.Response(200, json={"success": False, "message": "no access"}),  # not a file
])
def test_a_failed_netiq_export_gives_our_file_and_says_it_is_not_everything(session, netiq, reply):
    netiq["reply"] = reply
    meta, content = _export(session, _answer())
    assert len(netiq["calls"]) == 1 and content != NETIQ_FILE and meta["rowCount"] == 2
    assert "first 2 of 3,842" in _metadata(content)["Note"]


def test_only_the_direct_export_is_allowed_never_the_job_or_scheduler():
    allowed = AllowlistPolicy().is_allowed
    assert allowed("POST", "/api/nodes/node-report/export", "LIVE")
    assert not allowed("GET", "/api/nodes/node-report/export", "LIVE")
    assert not allowed("POST", "/api/nodes/node-report/async-job", "LIVE")       # writes a job + file on NETIQ
    assert not allowed("GET", "/api/nodes/job-1/download", "LIVE")
    assert not allowed("POST", "/api/nodes/mw-tr-link/trigger-scheduler", "LIVE")


@pytest.mark.anyio
async def test_the_export_checks_the_circle_like_the_report_call(netiq):
    """Without a circle NETIQ exports every circle, so a user with several circles must have named one."""
    with pytest.raises(CircleRequiredError):
        await export_mod._netiq.export_report_file(ReportQuery(report_id="RAN_ENODEB"), user_permitted_circles=["DL", "MH"])
    assert netiq["calls"] == []


@pytest.mark.anyio
async def test_no_export_in_mock_mode(netiq):
    export_mod._netiq.mode = ApiMode.MOCK
    with pytest.raises(NetIQClientError):
        await export_mod._netiq.export_report_file(ReportQuery(report_id="RAN_ENODEB", circle="BR"), ["BR"])
    assert netiq["calls"] == []
