"""An ID in a question ("MP7788 what change last 30 days", "cabinets of PB1234") was dropped: the chat showed every
record, or the whole circle. It is now asked in NETIQ's own search box (filters.search) on the reports whose search
finds that kind of ID (`api.search_finds`, from NETIQ's code); on the others the chat says it can't."""
import json

import httpx
import pytest

import src.adapters.netiq_http.client as client_mod
from app.llms.column_conditions import find_conditions, find_ids, all_column_names, all_date_names, report_column
from app.llms.report_selector import default_report_selector
from src.adapters.netiq_http.client import NetIQHttpClient, SearchNotAppliedError, report_request
from src.schemas.reports import ReportQuery
from src.settings.env import ApiMode
from src.settings.loader import load_report_definition
from tests.workflow.test_date_questions import TODAY, _chat, _date

SEARCH = {"key": "search", "field": "search", "header": "ID or name", "operator": "CONTAINS", "value": "MP7788", "date": False,
          "id": True}


def _search(query):
    return [c["value"] for c in query.column_filters if c["key"] == "search"]


@pytest.mark.parametrize("question, kind, value", [
    ("MP7788 what change last 30 days", "site", "MP7788"), ("cabinets for site PB1234", "site", "PB1234"),
    ("dl1234 cabinets", "site", "dl1234"), ("changes on site ABC123", "site", "ABC123"),
    ("How many 5G cells are present at site 42326_DL ?", "site", "42326_DL"),  # the NETIQ team's own question
    ("cabinets of BSPAT-12_BR", "site", "BSPAT-12_BR"),  # as on NETIQ
    ("cabinets of BH-BHI04", "site", "BH-BHI04"),
    ("cabinets of MRBTS-123456", "node", "MRBTS-123456"), ("ports of 10.119.22.41_BR", "node", "10.119.22.41_BR"),
    ("IPs of node LNBTS-4567", "node", "LNBTS-4567"), ("details of DL1234_L1800_1 in 4G cells", "cell", "DL1234_L1800_1"),
])
def test_reads_an_id(question, kind, value):
    assert [(c.said, c.value) for c in find_ids(question)] == [(kind, value)]


@pytest.mark.parametrize("question", [
    "5G cells in DL", "4G cells with 1800 band", "MW 1+0 hops in Bihar", "top 10 vendors", "cells with EARFCN 1300",
    "SOP-RAN-402", "ghost nodes in Oct 2026", "ghost nodes in OCT2026", "sites in last 30 days", "ISO27001 checklist",
    "ping 10.12.2025.1 node", "node report for 2025", "site 12", "e2e path in Bihar", "L1800 cells in Kerala",
])
def test_not_an_id(question):
    assert find_ids(question) == []


@pytest.mark.anyio
@pytest.mark.parametrize("question, report, value, says", [
    ("MP7788 what change", "NETWORK_CHANGE_DETAILS", "MP7788", "Network - Change Details where ID or name contains MP7788"),
    ("What configuration changes were made on site MP7788?", "NETWORK_CHANGE_DETAILS", "MP7788", "contains MP7788"),
    ("cabinets of PB1234", "RAN_CABINET_HARDWARE", "PB1234", "contains PB1234"),
    ("cabinets for site PB1234", "RAN_CABINET_HARDWARE", "PB1234", "contains PB1234"),
    ("How many 5G cells are present at site 42326_DL ?", "RAN_CELL_5G", "42326_DL", "contains 42326_DL"),
])
async def test_the_id_is_asked_in_netiq_s_search(question, report, value, says):
    (reply,), sent = await _chat(question)
    assert (reply.status, reply.report_id) == ("SUCCESS", report)
    assert _search(sent[0]) == [value] and says in reply.answer
    assert not [w for w in reply.warnings if "was not used" in w]


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["MP7788 what change last 30 days", "MP7788 pe last 30 din me kya change hua",
                                      "changes MP7788 30d", "What configuration changes were made on site MP7788 in the last 30 days?"])
async def test_an_id_and_a_date_together(question):
    (reply,), sent = await _chat(question)
    assert reply.report_id == "NETWORK_CHANGE_DETAILS" and _search(sent[0]) == ["MP7788"]
    assert _date(sent[0]) == ("detectedAt", "AFTER", "2026-11-24")
    assert "contains MP7788 and Detected is on or after 24 Nov 2026" in reply.answer


@pytest.mark.anyio
async def test_changed_this_month_on_the_change_report_means_the_day_it_was_detected():
    (reply,), sent = await _chat("anything changed on MP7788 this month?")
    assert _date(sent[0]) == ("detectedAt", "AFTER", "2026-12-01") and _search(sent[0]) == ["MP7788"]


@pytest.mark.anyio
@pytest.mark.parametrize("question, says", [
    ("RAN dashboard for MP7788", "MP7788"), ("wireline logical interfaces of PB1234", "PB1234"),
    ("cabinets of PB1234 and PB5678", "one ID"),
])
async def test_an_id_netiq_can_t_search_is_refused_not_dropped(question, says):
    (reply,), sent = await _chat(question)
    assert reply.status == "NO_MATCH" and says in reply.answer and not sent


@pytest.mark.anyio
async def test_an_id_is_looked_up_in_every_circle_after_a_question_about_one():
    """29 Dec: the circle of the question before was kept, so an ID of another circle was "not found"."""
    (_, reply), sent = await _chat("show 4G nodes in Bihar", '"MRBTS-938394" Node ID is present in IP Validation report?')
    assert reply.report_id == "AUDIT_IP_VALIDATION" and _search(sent[-1]) == ["MRBTS-938394"]
    assert sent[-1].circle is None and "in Bihar" not in reply.answer
    (_, named), sent = await _chat("show 4G nodes in Bihar", "is MRBTS-938394 in the IP validation report of Punjab")
    assert sent[-1].circle == "PB"


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["is node MRBTS-938394 in duplicate node audit report", "show node MRBTS-938394"])
async def test_a_node_id_the_report_choice_is_asked_for(question):
    """It said "I can't do that kind of filtering"; without the word "node" it asked RAN or MW."""
    replies, sent = await _chat(question, "RAN")
    assert replies[0].status == "AMBIGUOUS" and _search(sent[-1]) == ["MRBTS-938394"]


@pytest.mark.anyio
async def test_the_id_is_kept_when_the_chat_asks_ran_or_mw():
    replies, sent = await _chat("show nodes for PB1234", "RAN")
    assert replies[0].status == "AMBIGUOUS" and _search(sent[-1]) == ["PB1234"]
    replies, sent = await _chat("show nodes for MRBTS-123456", "both")
    assert len(sent) == 2 and all(_search(q) == ["MRBTS-123456"] for q in sent) and "MRBTS-123456" in replies[1].answer


@pytest.mark.anyio
async def test_next_page_keeps_the_id_and_a_new_question_drops_it():
    _, sent = await _chat("cabinets of PB1234", "next page", "ghost nodes in Assam")
    assert [_search(q) for q in sent] == [["PB1234"], ["PB1234"], []]


@pytest.mark.anyio
async def test_a_new_id_or_date_replaces_the_old_one_and_the_other_stays():
    replies, sent = await _chat("cabinets of PB1234 for 20 Oct 2026", "now for PB5678", "for 21 Oct 2026")
    assert [(_search(q), _date(q)[2]) for q in sent] == [
        (["PB1234"], "2026-10-20"), (["PB5678"], "2026-10-20"), (["PB5678"], "2026-10-21")]
    assert replies[1].report_id == "RAN_CABINET_HARDWARE"


@pytest.mark.anyio
async def test_where_site_id_is_asks_the_same_search():
    (reply,), sent = await _chat("cabinets where site id is PB1234")
    assert reply.status == "SUCCESS" and _search(sent[0]) == ["PB1234"]


@pytest.mark.parametrize("question, report", [
    ("MW nodes at site BHDPA-12_BR", "MW_UBR_NODE_INVENTORY"), ("MW nodes in Bihar", "MW_UBR_NODE_INVENTORY"),
    ("4G cells of site DL1234", "RAN_CELL_4G"), ("site map of site AS1234", "SITE_MAP"),
    ("What configuration changes were made on site MP7788", "NETWORK_CHANGE_DETAILS"),
])
def test_at_site_x_does_not_choose_the_report(question, report):
    assert default_report_selector.select_report(question).report_id == report


@pytest.mark.anyio
async def test_nothing_found_says_where_netiq_looked():
    (reply,), _ = await _chat("MP7788 what change", rows=[], total=0)
    assert "no records" in reply.answer and "MP7788" in reply.answer and "not the site ID" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [("site map of AS1234", "SITE_MAP"),
                                              ("E2E path BR0456", "STITCHING_END_TO_END_SERVICE_REPORT")])
async def test_reports_that_look_one_site_up_work_as_before(question, report):
    (reply,), sent = await _chat(question)
    assert reply.report_id == report and sent and not sent[0].column_filters


def test_netiq_gets_the_id_as_its_search_not_as_a_column():
    api = load_report_definition("NETWORK_CHANGE_DETAILS")["api"]
    _, body = report_request(ReportQuery(report_id="NETWORK_CHANGE_DETAILS", column_filters=[SEARCH]), api, "MP")
    assert body["filters"]["search"] == "MP7788" and body["columns"] == []


@pytest.mark.anyio
@pytest.mark.parametrize("ignores", [False, True])
async def test_a_search_netiq_ignores_gives_no_count(monkeypatch, ignores):
    real = load_report_definition("RAN_CABINET_HARDWARE")
    report = {**real, "api": {**real["api"], "verification_status": "VERIFIED", "production_eligible": True}}
    monkeypatch.setattr(client_mod, "load_report_definition", lambda report_id: report)
    asked = []

    def netiq(request):
        asked.append(json.loads(request.content)["filters"]["search"])
        rows = [{"nodeId": "N1"}] if ignores or asked[-1] == "MP7788" else []
        return httpx.Response(200, json={"success": True, "data": rows, "total": len(rows), "message": "" if rows else "No Data Found!!"})
    client = NetIQHttpClient(mode=ApiMode.LIVE, transport=httpx.MockTransport(netiq))
    monkeypatch.setattr(client.allowlist_policy, "evaluate", lambda method, path, mode: {})
    query = ReportQuery(report_id="RAN_CABINET_HARDWARE", circle="MP", column_filters=[SEARCH])
    if ignores:
        with pytest.raises(SearchNotAppliedError):
            await client.execute_report_query(query, user_permitted_circles=["*"])
        return
    for _ in range(2):
        assert (await client.execute_report_query(query, user_permitted_circles=["*"])).pagination.totalRecords == 1
    assert len(asked) == 3 and asked[1] != "MP7788"  # an ID no record has, asked once per report


def test_30d_is_a_period_and_3d_is_not():
    def dates(q):
        return [(c.operator, c.value) for c in find_conditions(q, all_column_names(), all_date_names(), today=TODAY) if c.dated]
    assert dates("changes 30d") == dates("changes last 30d") == [("AFTER", "2026-11-24")] and dates("3d map of Bihar") == []
    assert report_column(load_report_definition("AI_BASELINE_AUDIT"), find_conditions(
        "baseline created on 20 Oct 2026", all_column_names(), all_date_names(), today=TODAY)[0]) is None


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["Give me the configuration of 452047_Gj site", "details of 42326_DL"])
async def test_an_id_with_no_report_for_it_says_what_to_ask(question):
    (reply,), sent = await _chat(question)
    assert reply.status == "NO_MATCH" and not sent and "'RAN nodes at 4" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question, report, column", [
    ("MW nodes at site BHDPA-12_BR", "MW_UBR_NODE_INVENTORY", ("siteId", "BHDPA-12_BR", "Site ID contains BHDPA-12_BR")),
    ("RAN boards of PB1234", "RAN_BOARD_HARDWARE", ("siteId", "PB1234", "Site ID contains PB1234")),
    ("RAN boards of MRBTS-123456", "RAN_BOARD_HARDWARE", ("nodeId", "MRBTS-123456", "Node ID contains MRBTS-123456")),
    ("MW boards at site BHDPA-12_BR", "MW_UBR_BOARD_HARDWARE", ("siteId", "BHDPA-12_BR", "Site ID contains BHDPA-12_BR")),
    ("2G cells at site 42326_DL", "RAN_CELL_2G", ("siteId", "42326_DL", "Site ID contains 42326_DL")),
])
async def test_where_the_search_does_not_look_the_id_column_is_used(question, report, column):
    (reply,), sent = await _chat(question)
    assert (reply.status, reply.report_id) == ("SUCCESS", report)
    (f,) = sent[0].column_filters
    assert (f["key"], f["value"]) == column[:2] and f["operator"] == "CONTAINS" and column[2] in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["which MW link is on UP5678 and what's its capacity", "MW capacity hops of BHDPA-12_BR"])
async def test_a_hop_by_its_site_is_found_in_the_link_report(question):
    """A hop has two sites and NETIQ's hop report can't look at both; its link report holds the same hops and can."""
    (reply,), sent = await _chat(question)
    assert reply.report_id == "MW_TRANSMISSION_LINK_INVENTORY" and _search(sent[0])
    assert "Transmission Link Inventory" in reply.answer


@pytest.mark.anyio
async def test_an_id_column_netiq_ignores_gives_no_count(monkeypatch):
    real = load_report_definition("MW_UBR_NODE_INVENTORY")
    report = {**real, "api": {**real["api"], "verification_status": "VERIFIED", "production_eligible": True}}
    monkeypatch.setattr(client_mod, "load_report_definition", lambda report_id: report)
    client = NetIQHttpClient(mode=ApiMode.LIVE, transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"success": True, "data": [{"nodeId": "N1"}], "total": 1, "message": ""})))
    monkeypatch.setattr(client.allowlist_policy, "evaluate", lambda method, path, mode: {})
    site = {"key": "siteId", "field": "siteId", "header": "Site ID", "operator": "CONTAINS", "value": "X1", "id": True}
    with pytest.raises(SearchNotAppliedError):
        await client.execute_report_query(ReportQuery(report_id="MW_UBR_NODE_INVENTORY", circle="BR", column_filters=[site]),
                                          user_permitted_circles=["*"])
