"""The Excel button gives every record of the answer, not the 50 on the screen (user, 29 Dec). NETIQ's own file is used when
it has one for the question; otherwise the chat reads every page from NETIQ and makes the file itself."""
import asyncio
import io
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

import src.api.routes.export as export_mod
from src.adapters.netiq_http.allowed_api import AllowlistPolicy
from src.adapters.netiq_http.client import NetIQHttpClient
from src.api.app import create_app
from src.schemas.chat import ColumnMeta
from src.security import netiq_login
from src.session.result_store import default_result_store
from src.settings.env import ApiMode
from src.tools.export.excel import default_excel_export_service

client = TestClient(create_app())
COLUMNS = [ColumnMeta(field="nodeId", label="Node ID"), ColumnMeta(field="Circle", label="Circle")]  # as this report's file renames it


@pytest.fixture
def session(monkeypatch, tmp_path):
    monkeypatch.setattr(default_excel_export_service, "export_dir", tmp_path)
    sid = netiq_login._create_session({"username": "all_rows", "id": "all_rows", "role": None, "permissions": [],
                                       "circleList": ["ALL"]})
    yield {"X-Session-ID": sid}
    netiq_login.logout(sid)


@pytest.fixture
def netiq(monkeypatch):
    """A NETIQ that pages its records as the real one does; its own Excel export is broken. `fail(circle, page)`: no answer."""
    state = {"rows": {None: 1234}, "sent": [], "running": 0, "most": 0, "fail": lambda circle, page: False, "wait": lambda page: 0.001,
             "says_total": True}

    async def handler(request):
        body = json.loads(request.content)
        if request.url.path.endswith("/export"):
            return httpx.Response(500, text="boom")
        circle, page, size = body["filters"].get("circle"), body["page"], body["size"]
        state["sent"].append((circle, page, size, body))
        state["running"] += 1
        state["most"] = max(state["most"], state["running"])
        await asyncio.sleep(state["wait"](page))
        state["running"] -= 1
        if state["fail"](circle, page):
            return httpx.Response(500, text="no answer")
        total = state["rows"][circle]
        rows = [{"nodeId": f"{circle}-{i}", "circle": circle or "BR", "vendor": "Nokia"} for i in range(page * size, min(total, (page + 1) * size))]
        known = {"total": total, "pagination": {"page": page, "size": size, "totalRecords": total}} if state["says_total"] else {}
        return httpx.Response(200, json={"success": True, "data": rows, "hasNext": (page + 1) * size < total, **known})

    monkeypatch.setattr(export_mod, "_netiq", NetIQHttpClient(mode=ApiMode.LIVE, allowlist_policy=AllowlistPolicy(),
                                                              transport=httpx.MockTransport(handler)))
    return state


def _answer(total=1234, **fields):
    return default_result_store.save_result(**{**dict(
        owner_username="all_rows", report_id="MW_UBR_NODE_VALIDATION", report_name="x", circle=None, domain="MW", columns=COLUMNS,
        rows=[{"nodeId": f"None-{i}", "Circle": "BR"} for i in range(50)], sources=[], applied_filters={}, data_version=None,
        data_as_of=None, mode="LIVE", total_records=total), **fields}).result_id


def _export(session, rid):
    meta = client.post("/v1/export", headers=session, json={"resultId": rid, "format": "XLSX"})
    assert meta.status_code == 200, meta.text
    book = load_workbook(io.BytesIO(client.get(meta.json()["downloadUrl"], headers=session).content))
    data = [r for ws in book.worksheets if ws.title != "Metadata" for r in ws.iter_rows(values_only=True)]
    return meta.json(), data, dict(r[:2] for r in book["Metadata"].iter_rows(values_only=True))


def test_an_audit_answer_gets_every_record_in_order(session, netiq):
    meta, data, info = _export(session, _answer())
    assert data == [("Node ID", "Circle"), *((f"None-{i}", "BR") for i in range(1234))]
    assert meta["rowCount"] == 1234 and info["Total Exported Records"] == 1234 and "Note" not in info
    assert meta["fileName"] == "MW_UBR_NODE_VALIDATION.xlsx"


def test_netiqs_failed_own_file_is_made_from_its_pages(session, netiq):
    meta, data, _ = _export(session, _answer(report_id="RAN_ENODEB"))
    assert meta["rowCount"] == 1234 and len(data) == 1235


def test_the_pages_are_asked_with_the_answers_conditions(session, netiq):
    cond = {"key": "nodeName", "operator": "CONTAINS", "value": "PATNA", "field": "nodeName", "header": "Node Name"}
    netiq["rows"] = {"BR": 700}
    _export(session, _answer(total=700, circle="BR", applied_filters={"circle": "BR", "vendor": "Nokia", "columns": [cond]}))
    assert {(c, s, b["filters"]["vendor"], b["columns"][0]["value"]) for c, _, s, b in netiq["sent"]} == {("BR", 200, "Nokia", "PATNA")}


def test_several_circles_are_read_one_after_another(session, netiq):
    netiq["rows"] = {"BR": 450, "DL": 1, "PB": 230}
    _, data, _ = _export(session, _answer(total=681, applied_filters={"circles": ["BR", "DL", "PB"]}))
    assert [r[0] for r in data[1:]] == [f"{c}-{i}" for c, n in netiq["rows"].items() for i in range(n)]


def test_a_report_without_a_total_is_read_to_its_end(session, netiq):
    netiq["says_total"] = False  # the chat knows only that there is a next page
    meta, data, _ = _export(session, _answer(total=50, has_next=True))
    assert meta["rowCount"] == 1234 and len({r[0] for r in data[1:]}) == 1234


def test_netiq_never_gets_more_than_three_calls_at_once(session, netiq):
    _export(session, _answer())
    assert netiq["most"] <= 3


def test_what_came_before_a_failure_is_kept_and_the_files_name_says_so(session, netiq):
    netiq["fail"] = lambda circle, page: page == 5
    meta, data, info = _export(session, _answer())
    assert meta["rowCount"] == len(data) - 1 == 800  # pages 0, 1-3; the next three went together
    assert "800" in info["Note"] and "1,234" in info["Note"] and meta["fileName"] == "MW_UBR_NODE_VALIDATION_800_of_1234.xlsx"


def test_no_time_left_keeps_what_came(session, netiq, monkeypatch):
    monkeypatch.setitem(export_mod._netiq.export_limits, "pages_seconds", 1.5)
    netiq["wait"] = lambda page: 0.001 if page < 4 else 30
    meta, data, info = _export(session, _answer())
    assert meta["rowCount"] == len(data) - 1 == 800 and "Note" in info


def test_a_circle_that_fails_does_not_lose_the_others(session, netiq):
    netiq["rows"], netiq["fail"] = {"BR": 300, "DL": 10}, lambda circle, page: circle == "BR"
    meta, data, info = _export(session, _answer(total=310, applied_filters={"circles": ["BR", "DL"]}))
    assert [r[1] for r in data[1:]] == ["DL"] * 10 and "Note" in info


def test_nothing_from_netiq_gives_the_rows_on_the_screen(session, netiq):
    netiq["fail"] = lambda circle, page: True
    meta, data, info = _export(session, _answer())
    assert meta["rowCount"] == 50 and "1,234" in info["Note"] and meta["fileName"].endswith("_50_of_1234.xlsx")


def test_too_many_records_for_one_file_is_said_at_once(session, netiq):
    reply = client.post("/v1/export", headers=session, json={"resultId": _answer(total=900_000), "format": "XLSX"})
    assert reply.status_code == 413 and "900,000" in reply.text and "circle" in reply.text and netiq["sent"] == []


def test_a_control_character_or_a_list_in_a_cell_does_not_stop_the_file(session, netiq):
    rows = [{"nodeId": "A\x0b1", "Circle": ["BR", "DL"]}]
    _, data, _ = _export(session, _answer(rows=rows, total=1))
    assert data[1] == ("A1", "['BR', 'DL']")


@pytest.mark.parametrize("answer", [{"mode": "MOCK"}, {"total": None}, {"total": 50}, {"applied_filters": {"followup_filter": "x"}}])
def test_an_answer_that_is_all_on_the_screen_asks_nothing(session, netiq, answer):
    meta, _, _ = _export(session, _answer(**answer))
    assert meta["rowCount"] == 50 and netiq["sent"] == []


def test_the_chat_window_waits_as_long_as_a_big_file_takes():
    from src.settings.loader import load_limits_config
    from ui.streamlit.config import UIConfig
    export = load_limits_config()["export"]
    assert UIConfig().export_timeout > export["read_timeout_seconds"] + export["pages_seconds"]
