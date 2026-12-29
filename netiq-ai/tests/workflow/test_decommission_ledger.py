"""NETIQ's Decommission Ledger in the chat: "decommissioned" and "deleted" open the 9 ledger lists (RAN: NMS, sites, nodes,
cells, hardware; MW/UBR: NMS, sites, nodes, hardware), never the live inventory; "removed" stays the dashboard's list of what
is gone since the last import. Before (server, 29 Dec): "decommissioned RAN site inventory" showed all 112,075 RAN sites."""
import functools
import io
import json
import uuid
import zipfile

import httpx
import pytest
from openpyxl import load_workbook

import src.api.routes.export as export_mod
from app.llms.report_selector import default_report_selector
from app.orchestrator.screen_columns import screen_columns
from scripts.eval_orchestrator import chat_service_without_model
from scripts.verify_live_apis import check_report
from src.adapters.netiq_http.allowed_api import AllowlistPolicy
from src.adapters.netiq_http.client import NetIQHttpClient, report_request
from src.schemas.chat import ChatRequest
from src.schemas.reports import ReportQuery
from src.schemas.user import UserContext
from src.session.result_store import VerifiedResult
from src.settings.env import ApiMode
from src.settings.loader import load_catalog_config, load_report_definition
from tests.fake_netiq import FakeNetiq

RAN = ["LEDGER_RAN_NMS", "LEDGER_RAN_SITES", "LEDGER_RAN_NODES", "LEDGER_RAN_CELLS", "LEDGER_RAN_HARDWARE"]
TXN = ["LEDGER_TXN_NMS", "LEDGER_TXN_SITES", "LEDGER_TXN_NODES", "LEDGER_TXN_HARDWARE"]
LISTS = {"NMS": "NMS_INVENTORY", "SITES": "SITE_INVENTORY", "NODES": "NODE_INVENTORY", "CELLS": "CELL_INVENTORY",
         "HARDWARE": "HW_INVENTORY"}
ALL_CIRCLES = UserContext(username="ledger", permitted_circles=["*"])


@functools.cache
def _service():
    return chat_service_without_model()


async def _chat(*questions):
    netiq, service, sid = FakeNetiq([{"circle": "BR", "siteId": f"S{i}", "nodeId": f"N{i}"} for i in range(5)]), _service(), uuid.uuid4().hex
    service.retrieval.http_client = netiq
    return [await service.process_chat(ChatRequest(query=q, session_id=sid), ALL_CIRCLES) for q in questions], netiq


def _body(report, circle=None, **query):
    return report_request(ReportQuery(report_id=report, circle=circle, **query), load_report_definition(report)["api"], circle)[1]


# ---- the 9 lists

@pytest.mark.parametrize("report", RAN + TXN)
def test_each_list_asks_netiqs_ledger_for_its_own_records(report):
    _, side, what = report.split("_")
    api = load_report_definition(report)["api"]
    assert (api["method"], api["path"]) == ("POST", "/api/deleted-reports")
    assert _body(report, "BR", filters={"vendor": "Nokia"})["filters"] == {
        "circle": "BR", "vendor": "Nokia", "dashboard": LISTS[what], "subCategory": "RAN" if side == "RAN" else "MW"}
    entry = next(r for r in load_catalog_config()["reports"] if r["id"] == report)
    assert entry["production_eligible"] is False and api["production_eligible"] is False  # until the live check on the server
    headers = [h for _, h in screen_columns(report)]
    assert headers[0] == "Circle" and "Processed At" not in headers  # the ledger's records have no such field
    vendor = [c.get("on_screen") for c in load_report_definition(report)["columns"] if c["dto_accessor"] == "vendor"]
    assert vendor == ([] if report == "LEDGER_TXN_SITES" else [None] if what == "NMS" else [False])  # "vendor wise" counts by it


# ---- which question opens which list

@pytest.mark.parametrize("question, report", [
    ("give me decommissioned ran site inventory report", "LEDGER_RAN_SITES"),
    ("RAN decommission log site inventory", "LEDGER_RAN_SITES"),
    ("deleted sites in RAN", "LEDGER_RAN_SITES"),
    ("how many RAN sites were deleted", "LEDGER_RAN_SITES"),
    ("decomissioned 4G sites in Mumbai", "LEDGER_RAN_SITES"),
    ("decommissioned RAN nodes in Bihar", "LEDGER_RAN_NODES"),
    ("deleted RAN nodes at site AB1234", "LEDGER_RAN_NODES"),
    ("decommissioned cells in Bihar", "LEDGER_RAN_CELLS"),
    ("decommissioned 5G cells", "LEDGER_RAN_CELLS"),
    ("decommissioned RAN hardware", "LEDGER_RAN_HARDWARE"),
    ("deleted RAN boards in Punjab", "LEDGER_RAN_HARDWARE"),
    ("retired RAN sites", "LEDGER_RAN_SITES"),
    ("RAN sites jo delete ho gayi", "LEDGER_RAN_SITES"),
    ("decommissioned RAN NMS", "LEDGER_RAN_NMS"),
    ("deleted RAN EMS list", "LEDGER_RAN_NMS"),
    ("decommissioned MW nodes in Delhi", "LEDGER_TXN_NODES"),
    ("deleted UBR sites", "LEDGER_TXN_SITES"),
    ("transport decommission log hardware", "LEDGER_TXN_HARDWARE"),
    ("decommissioned transport NMS", "LEDGER_TXN_NMS"),
    ("show only Site ID and Node Name of decommissioned RAN nodes", "LEDGER_RAN_NODES"),
])
def test_the_list_a_question_opens(question, report):
    assert default_report_selector.select_report(question).report_id == report


@pytest.mark.parametrize("question, lists", [
    ("decommissioned sites in Mumbai", ["LEDGER_RAN_SITES", "LEDGER_TXN_SITES"]),
    ("deleted nodes in Punjab", ["LEDGER_RAN_NODES", "LEDGER_TXN_NODES"]),
    ("decommissioned hardware across RAN and MW", ["LEDGER_RAN_HARDWARE", "LEDGER_TXN_HARDWARE"]),
])
def test_ran_or_mw_is_asked_when_the_question_names_neither(question, lists):
    found = default_report_selector.select_report(question)
    assert (found.status, found.candidate_ids, found.domain_choice) == ("AMBIGUOUS", lists, True)


@pytest.mark.parametrize("question, lists", [
    ("show the RAN decommission log", RAN), ("transport decommission log report", TXN), ("show me the decommission ledger", RAN + TXN),
    ("decommissioned RAN sites and nodes", ["LEDGER_RAN_SITES", "LEDGER_RAN_NODES"])])
def test_the_list_is_asked_when_the_question_names_none_or_several(question, lists):
    found = default_report_selector.select_report(question)
    assert (found.status, found.candidate_ids, found.domain_choice) == ("AMBIGUOUS", lists, False)


@pytest.mark.parametrize("question, report", [
    ("removed sites in RAN", "DASH_REMOVED_SITES"), ("how many sites are removed in RAN", "DASH_REMOVED_SITES"),
    ("how many NMS were removed", "DASH_DELETED_NMS"), ("list of deleted sites on the RAN dashboard", "DASH_REMOVED_SITES"),
    ("deleted MW links", "DASH_REMOVED_LINKS"),
    ("RAN sites that are not decommissioned", "RAN_SITE_INVENTORY"), ("RAN site inventory", "RAN_SITE_INVENTORY")])
@pytest.mark.anyio
async def test_what_does_not_open_the_ledger(question, report):
    (reply,), netiq = await _chat(question)
    assert (reply.status, {q.report_id for q in netiq.sent}) == ("SUCCESS", {report}), reply.answer


@pytest.mark.anyio
async def test_links_are_not_in_these_lists_and_the_reply_says_so():
    (reply,), netiq = await _chat("decommissioned MW links")
    assert netiq.sent == [] and "removed MW links" in reply.answer and reply.status != "SUCCESS"


# ---- in the chat

@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [
    ("give me decommissioned ran site inventory report", "LEDGER_RAN_SITES"), ("deleted sites in RAN", "LEDGER_RAN_SITES"),
    ("total count of delete site in RAN", "LEDGER_RAN_SITES"),
    ("how many RAN sites were deleted in Bihar", "LEDGER_RAN_SITES"), ("decommissioned MW nodes in Bihar", "LEDGER_TXN_NODES")])
async def test_the_chat_shows_the_ledger(question, report):
    (reply,), netiq = await _chat(question)
    assert (reply.status, reply.report_id, {q.report_id for q in netiq.sent}) == ("SUCCESS", report, {report}), reply.answer


@pytest.mark.anyio
async def test_the_answer_to_ran_or_mw_opens_that_list():
    (asked, reply), netiq = await _chat("decommissioned sites in Bihar", "RAN")
    assert "RAN - Decommissioned Sites" in asked.answer and "both" in asked.answer
    assert reply.report_id == "LEDGER_RAN_SITES" and netiq.sent[-1].circle == "BR", reply.answer


@pytest.mark.anyio
async def test_the_date_stays_when_ran_or_mw_was_asked_first():
    (_, reply), netiq = await _chat("which nodes were deleted in the last 7 days", "RAN")
    assert [(q.report_id, q.column_filters[0]["key"]) for q in netiq.sent] == [("LEDGER_RAN_NODES", "lastUpdatedDate")], reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question, key", [
    ("decommissioned RAN sites in the last 7 days", "lastUpdatedDate"),
    ("decommissioned MW hardware in the last 7 days", "lastUpdated"),
    ("decommissioned RAN NMS in the last 7 days", "lastUpdateDate"),
    ("decommissioned RAN sites created in the last 7 days", "createdDate")])
async def test_a_date_is_the_date_the_ledger_goes_by(question, key):
    (reply,), netiq = await _chat(question)
    assert netiq.sent and [(c["key"], c["operator"]) for c in netiq.sent[0].column_filters] == [(key, "AFTER")], reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [
    ("is RAN site BR0456 decommissioned", "LEDGER_RAN_SITES"), ("decommissioned RAN nodes at site BR0456", "LEDGER_RAN_NODES")])
async def test_an_id_goes_to_netiqs_search(question, report):
    (reply,), netiq = await _chat(question)
    assert netiq.sent and netiq.sent[0].report_id == report, reply.answer
    assert _body(report, column_filters=netiq.sent[0].column_filters)["filters"]["search"] == "BR0456"


@pytest.mark.anyio
async def test_a_node_type_is_a_condition_on_the_node_list():
    (reply,), netiq = await _chat("decommissioned eNodeB report in Bihar")
    assert netiq.sent and netiq.sent[0].report_id == "LEDGER_RAN_NODES", reply.answer
    [cond] = netiq.sent[0].column_filters
    assert (cond["key"], cond["operator"], cond["value"]) == ("nodeType", "EQUALS", "ENODEB")


@pytest.mark.anyio
async def test_nms_has_no_technology_so_4g_is_refused():
    (reply,), netiq = await _chat("decommissioned 4G NMS")
    assert netiq.sent == [] and "technology" in reply.answer.lower()


# ---- what NETIQ's ledger ignores without saying so (DeletedReportService): `technology`, and a condition without a value

@pytest.mark.parametrize("report, asked, key", [
    ("LEDGER_RAN_SITES", "4G", "supportedTechnology"), ("LEDGER_RAN_CELLS", "5G", "technology"),
    ("LEDGER_RAN_NODES", "2G", "technology"), ("LEDGER_TXN_NODES", "UBR", "nodeCategory"),
    ("LEDGER_TXN_SITES", "MW", "siteCategory"), ("LEDGER_TXN_NMS", "UBR", "domain")])
def test_a_technology_is_sent_as_a_column_condition(report, asked, key):
    body = _body(report, filters={"technology": asked})
    assert body["columns"] == [{"key": key, "operator": "CONTAINS", "value": asked}]
    assert "technology" not in body["filters"] and body["filters"]["subCategory"] == ("RAN" if "RAN" in report else "MW")


def test_mw_and_ubr_together_are_the_whole_transport_list():
    body = _body("LEDGER_TXN_NODES", filters={"technology": ["MW", "UBR"]})
    assert body["columns"] == [] and "technology" not in body["filters"]


@pytest.mark.parametrize("cond", [
    {"key": "vendor", "operator": "IS_EMPTY", "value": None},
    {"key": "lastUpdatedDate", "operator": "BETWEEN", "fromDate": "2026-12-01", "toDate": "2026-12-10"}])
def test_every_condition_has_a_value(cond):
    [sent] = _body("LEDGER_RAN_SITES", column_filters=[cond])["columns"]
    assert sent["value"] and sent["operator"] == cond["operator"]
    assert "value" not in report_request(ReportQuery(report_id="RAN_SITE_INVENTORY", column_filters=[cond]),
                                         load_report_definition("RAN_SITE_INVENTORY")["api"], None)[1]["columns"][0]


# ---- the Excel file: NETIQ sends a CSV in a ZIP

def _zip(rows, header="Circle,Site ID,Node Type"):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("SiteView_part_1_of_1.csv", "\n".join([header, *rows]))
    return out.getvalue()


ROWS = ['BR,S1,ENODEB', 'BR,S2,"ENODEB, GNODEB"', 'BR,=1+1,BTS']


@pytest.fixture
def netiq(monkeypatch):
    state = {"calls": [], "content": _zip(ROWS)}

    def handler(request):
        state["calls"].append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, content=state["content"], headers={"Content-Type": "application/zip"})

    client = NetIQHttpClient(mode=ApiMode.LIVE, allowlist_policy=AllowlistPolicy(), transport=httpx.MockTransport(handler))
    monkeypatch.setattr(export_mod, "_netiq", client)
    return state


def _result(total=3, rows=1, report="LEDGER_RAN_SITES", **filters):
    return VerifiedResult(result_id="r1", owner_username="ledger", report_id=report, report_name="x", circle=filters.get("circle"),
                          domain="RAN", columns=[], rows=[{"siteId": "S1"}] * rows, sources=[], applied_filters=filters,
                          data_version=None, data_as_of=None, mode="LIVE", total_records=total)


@pytest.mark.anyio
async def test_the_excel_file_has_every_record(netiq):
    content = await export_mod._netiq_file(_result(circle="BR", vendor="Nokia"), ["*"])
    rows = [list(r) for r in load_workbook(io.BytesIO(content)).active.iter_rows(values_only=True)]
    assert rows == [["Circle", "Site ID", "Node Type"], ["BR", "S1", "ENODEB"], ["BR", "S2", "ENODEB, GNODEB"], ["BR", "'=1+1", "BTS"]]
    [(path, body)] = netiq["calls"]
    assert path == "/api/deleted-reports/export" and (body["format"], body["exportAll"]) == ("csv", True)
    assert body["filters"] == {"circle": "BR", "vendor": "Nokia", "dashboard": "SITE_INVENTORY", "subCategory": "RAN"}
    assert body["columns"][:2] == [{"key": "circle", "label": "Circle"}, {"key": "siteId", "label": "Site ID"}]
    assert "vendor" not in {c["key"] for c in body["columns"]}  # the screen doesn't show it


@pytest.mark.anyio
@pytest.mark.parametrize("cond, sent", [
    ({"key": "lastUpdatedDate", "operator": "AFTER", "value": "2026-12-23"}, {"fromDate": "2026-12-23"}),
    ({"key": "lastUpdatedDate", "operator": "BEFORE", "value": "2026-12-23"}, {"toDate": "2026-12-22"}),
    ({"key": "lastUpdatedDate", "operator": "EQUALS", "value": "2026-12-23"}, {"fromDate": "2026-12-23", "toDate": "2026-12-23"}),
    ({"key": "lastUpdatedDate", "operator": "BETWEEN", "fromDate": "2026-12-01", "toDate": "2026-12-10"},
     {"fromDate": "2026-12-01", "toDate": "2026-12-10"}),
    ({"key": "nmsName", "operator": "CONTAINS", "value": "PAT"}, {"nmsName": "PAT"}),
    ({"key": "search", "operator": "SEARCH", "value": "S1"}, {"search": "S1"})])
async def test_the_file_keeps_the_answers_conditions(netiq, cond, sent):
    assert await export_mod._netiq_file(_result(columns=[cond]), ["*"])
    [(_, body)] = netiq["calls"]
    assert body["filters"] == {"dashboard": "SITE_INVENTORY", "subCategory": "RAN", **sent}


@pytest.mark.anyio
async def test_a_technology_stays_in_the_file(netiq):
    assert await export_mod._netiq_file(_result(technology="4G"), ["*"])
    assert netiq["calls"][0][1]["filters"] == {"dashboard": "SITE_INVENTORY", "subCategory": "RAN", "supportedTechnology": "4G"}


@pytest.mark.anyio
@pytest.mark.parametrize("cond", [
    {"key": "nodeType", "operator": "EQUALS", "value": "ENODEB"}, {"key": "vendor", "operator": "IS_EMPTY", "value": None},
    {"key": "createdDate", "operator": "AFTER", "value": "2026-12-23"}])
async def test_a_condition_netiqs_file_would_drop_gives_our_own_file(netiq, cond):
    assert await export_mod._netiq_file(_result(columns=[cond]), ["*"]) is None and netiq["calls"] == []


@pytest.mark.anyio
async def test_a_file_with_other_records_than_the_answer_is_not_given(netiq):
    assert await export_mod._netiq_file(_result(total=2), ["*"]) is None  # 3 rows came for an answer of 2


@pytest.mark.anyio
@pytest.mark.parametrize("content", [b"PK\x03\x04 broken", b"<html>login</html>", b""])
async def test_a_broken_file_is_not_given(netiq, content):
    netiq["content"] = content
    assert await export_mod._netiq_file(_result(), ["*"]) is None


@pytest.mark.anyio
async def test_the_screens_34208_sites_fit_in_one_file(netiq):
    netiq["content"] = _zip([f"BR,S{i},BTS" for i in range(34_208)])
    assert await export_mod._netiq_file(_result(total=34_208), ["*"])


@pytest.mark.anyio
async def test_a_user_of_some_circles_gets_no_file_before_the_live_check(netiq):
    assert await export_mod._netiq_file(_result(circle="BR"), ["BR"]) is None and netiq["calls"] == []


@pytest.mark.parametrize("applies, verdict", [(True, "PASS"), (False, "FAIL")])
def test_the_live_check_proves_the_technology_condition(applies, verdict):
    fields = [c["dto_accessor"] for c in load_report_definition("LEDGER_RAN_SITES")["columns"]]

    def netiq(request):
        body = json.loads(request.content)
        nothing = body["filters"].get("circle") == "ZZ" or body["columns"] and applies
        rows = [] if nothing else [{f: "x" for f in fields}]
        return httpx.Response(200, json={"success": bool(rows), "message": "ok" if rows else "No Data Found!!", "data": rows, "total": len(rows)})

    with httpx.Client(transport=httpx.MockTransport(netiq), base_url="http://netiq") as http:
        assert check_report(http, load_report_definition("LEDGER_RAN_SITES"))["verdict"] == verdict


def test_only_the_two_read_calls_are_open():
    allowed = AllowlistPolicy().is_allowed
    assert allowed("POST", "/api/deleted-reports", "MOCK") and allowed("POST", "/api/deleted-reports/export", "MOCK")
    for path in ("/api/frequency/sync", "/api/db-console/verify", "/api/db-console/execute"):
        assert not allowed("POST", path, "MOCK") and not allowed("POST", path, "LIVE")
