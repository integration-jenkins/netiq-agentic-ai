"""Column conditions in a question ("where TAC ID is 41201"): NETIQ filters by the column and sends the exact total."""
import itertools
import json
from unittest import mock

import httpx
import pytest

import app.orchestrator.chat_service as chat_service
from app.llms.column_conditions import all_column_names, column_names, find_condition
from scripts.eval_orchestrator import chat_service_without_model
from scripts.verify_live_apis import check_report, report_flags
from src.adapters.netiq_http.client import ColumnNotAppliedError, report_request_body
from src.schemas.chat import ChatRequest
from src.schemas.reports import ReportQuery
from src.schemas.user import UserContext
from src.settings.loader import load_report_definition

PAN = UserContext(username="tester", permitted_circles=["*"])
CELL_4G = load_report_definition("RAN_CELL_4G")
NAMES_4G = column_names(CELL_4G["columns"])
_ids = itertools.count()


@pytest.mark.parametrize("question, said, operator, value", [
    ("count of 4G cells in Bihar where TAC ID is 41201", "tac id", "EQUALS", "41201"),
    ("4G cells in Bihar with a TAC ID of 41201", "tac id", "EQUALS", "41201"),
    ("4G cells in Bihar with EARFCN DL above 1000", "earfcn dl", "GREATER_THAN", "1000"),
    ("4G cells where EARFCN DL is less than 2000", "earfcn dl", "LESS_THAN", "2000"),
    ("4G cells whose cell name contains patna", "cell name", "CONTAINS", "patna"),
    ("4G cells where admin status is not LOCKED", "admin status", "NOT_EQUALS", "LOCKED"),
    ('4G cells where cell name is "LTE BR PATNA 01"', "cell name", "EQUALS", "LTE BR PATNA 01"),
    ("give me count of site id column in Bihar", "site id", "IS_NOT_EMPTY", None),
    ("4G cells in Bihar where PCI is 100", "pci", "EQUALS", "100"),  # a column the report doesn't have
])
def test_finds_the_column_the_condition_and_the_value(question, said, operator, value):
    cond = find_condition(question, NAMES_4G)
    assert (cond.said, cond.operator, cond.value) == (said, operator, value)


@pytest.mark.parametrize("question", [
    "show 4G cells in Bihar", "how many 4G cells are there in Bihar", "list cells with ghost nodes",
    "4G cells where circle is Bihar", "show nodes where vendor is Nokia",
    "what happens if the cell admin status is locked",
    # test questions ORC-0518 and ORC-0533: a plain word after a column name is not its value
    "mw site list with lat long", "Show the duplicate MW node audit with duplicate reasons for Karnataka",
    "Has site AP2233 completed SCFT and operation handover?",  # ORC-0237: a yes/no question, not a condition
    "Show the RAN node IP inventory with VLAN and gateway for Delhi", "which sites have no gps",
    "where is site S_BR_5001 located",
])
def test_no_condition_in_a_plain_question(question):
    assert find_condition(question, all_column_names()) is None  # every report's column names, as the chat reads


def test_the_condition_goes_to_netiq_as_its_column_filter():
    query = ReportQuery(report_id="RAN_CELL_4G", circle="BR", column_filters=[
        {"key": "tacId", "operator": "EQUALS", "value": "41201", "field": "tacId"}])
    body = report_request_body(query, CELL_4G["api"], "BR")
    assert body["columns"] == [{"key": "tacId", "operator": "EQUALS", "value": "41201"}]


def _proved(report_id):
    """The report as the live check leaves it once NETIQ is proved to apply its column filters."""
    real = chat_service.load_report_definition

    def load(rid):
        d = real(rid)
        if rid == report_id:
            d = {**d, "api": {**d["api"], "column_filter": True}}
        return d
    return mock.patch.object(chat_service, "load_report_definition", load)


async def _ask(question, service=None):
    service = service or chat_service_without_model()
    return await service.process_chat(ChatRequest(query=question, session_id=f"s-cond-{next(_ids)}"), PAN)


@pytest.mark.anyio
@pytest.mark.parametrize("question, total", [
    ("how many 4G cells in Bihar where TAC ID is 41201", 1),
    ("how many 4G cells in Bihar with EARFCN DL above 2000", 1),
    ("how many 4G cells in Bihar where cell name contains patna", 2),
    ("count of 4G cells in Bihar where admin status is not LOCKED", 1),
])
async def test_a_column_condition_gives_netiqs_total_of_the_matching_records(question, total):
    with _proved("RAN_CELL_4G"):
        reply = await _ask(question)
    assert reply.status == "SUCCESS" and reply.report_id == "RAN_CELL_4G"
    assert reply.table.pagination.totalRecords == total and len(reply.table.rows) == total
    assert "1,500" not in reply.answer and "in Bihar where " in reply.answer


@pytest.mark.anyio
async def test_dl_in_a_column_name_is_not_the_delhi_circle():
    with _proved("RAN_CELL_4G"):
        reply = await _ask("how many 4G cells in Bihar where EARFCN DL is 3600")
    assert reply.status == "SUCCESS" and reply.applied_filters["circle"] == "BR"
    assert reply.table.pagination.totalRecords == 1


@pytest.mark.anyio
async def test_count_of_a_column_counts_the_records_that_have_a_value_in_it():
    with _proved("RAN_CELL_4G"):
        reply = await _ask("give me count of cell name column of 4G cells in Bihar")
    assert reply.status == "SUCCESS" and reply.report_id == "RAN_CELL_4G"
    assert reply.table.pagination.totalRecords == 2 and "Cell Name has a value" in reply.answer


@pytest.mark.anyio
async def test_a_text_value_that_matches_nothing_says_netiq_matches_it_letter_for_letter():
    with _proved("RAN_CELL_4G"):
        reply = await _ask("how many 4G cells in Bihar where admin status is halflocked")
    assert reply.table is None or reply.table.pagination.totalRecords == 0
    assert "letter for letter" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("then, circle", [("next page", "BR"), ("now for Delhi", "DL")])
async def test_the_next_page_and_a_follow_up_keep_the_condition(then, circle):
    service = chat_service_without_model()
    http = service.retrieval.http_client
    with _proved("RAN_CELL_4G"), mock.patch.object(http, "execute_report_query", wraps=http.execute_report_query) as call:
        first = await service.process_chat(ChatRequest(query="4G cells in Bihar where cell name contains patna",
                                                       session_id="s-cond-keep-" + then), PAN)
        second = await service.process_chat(ChatRequest(query=then, session_id="s-cond-keep-" + then), PAN)
    sent = [c.kwargs.get("query") or c.args[0] for c in call.call_args_list]
    assert first.status == "SUCCESS" and len(sent) == 2
    assert sent[1].column_filters and sent[1].column_filters[0]["value"] == "patna" and sent[1].circle == circle
    assert "where Cell Name contains patna" in second.answer


def _no_netiq_call(service):
    return mock.patch.object(service.retrieval.http_client, "execute_report_query",
                             side_effect=AssertionError("no NETIQ call expected"))


@pytest.mark.anyio
async def test_a_column_netiq_does_not_filter_by_is_refused_without_a_total():
    service = chat_service_without_model()  # not proved by the live check: the client asks NETIQ itself
    with mock.patch.object(service.retrieval.http_client, "execute_report_query",
                           side_effect=ColumnNotAppliedError("NETIQ ignores tacId")) as netiq:
        reply = await _ask("how many 4G cells in Bihar where TAC ID is 41201", service)
    assert (netiq.call_args.kwargs.get("query") or netiq.call_args.args[0]).column_filters[0]["prove"] is True
    assert reply.status != "SUCCESS" and "can't filter" in reply.answer and "TAC ID" in reply.answer
    assert "1,500" not in reply.answer


@pytest.mark.anyio
async def test_a_column_the_report_does_not_have_is_refused_without_a_total():
    # Before 17 Dec this gave the unfiltered total: "There are 1,500 records in RAN - Cell 4G in Bihar"
    service = chat_service_without_model()
    with _proved("RAN_CELL_4G"), _no_netiq_call(service):
        reply = await _ask("count of 4G cells in Bihar where PCI is 100", service)
    assert reply.status == "NO_MATCH" and "no column called 'pci'" in reply.answer and "1,500" not in reply.answer


@pytest.mark.anyio
async def test_the_condition_words_do_not_pick_the_report():
    # "freq band" used to send this to AI - MW Frequency Deviation. NETIQ's eNodeB reply has no band field (local
    # NETIQ, 17 Dec), so the chat says so for the eNodeB report instead of giving every eNodeB.
    service = chat_service_without_model()
    with _no_netiq_call(service):
        reply = await _ask("how many eNodeBs in Bihar have freq band 1800", service)
    assert reply.report_id == "RAN_ENODEB" and "no column called 'freq band'" in reply.answer


@pytest.mark.anyio
async def test_count_of_a_column_is_not_answered_with_the_column_names():
    reply = await _ask("give me count of site id column of RAN site report in Bihar")
    assert reply.report_id == "RAN_SITE_INVENTORY" and not reply.answer.startswith("Columns in")


@pytest.mark.parametrize("report_id", ["RAN_CELL_4G", "RAN_CELL_5G", "RAN_CELL_2G", "RAN_NODE_INVENTORY", "RAN_ENODEB",
                                       "RAN_GNODEB", "RAN_BTS", "RAN_SRAN"])
def test_each_filterable_column_is_a_column_of_the_report(report_id):
    d = load_report_definition(report_id)
    keys = d["api"]["column_filters"]
    assert keys and set(keys) <= {c["dto_accessor"] for c in d["columns"]}
    assert not {"circle", "vendor", "technology", "nodeType"} & set(keys)  # NETIQ's own filters already


NODE = load_report_definition("RAN_ENODEB")
ROW = {c["dto_accessor"]: "x" for c in NODE["columns"]}
ROWS = {"success": True, "data": [ROW], "total": 3842}
NONE = {"success": False, "message": "No Data Found!!", "data": [], "total": 0}


def _live_check(applies: set[str]):
    """The live check against a NETIQ that applies the column filter keys in `applies` and skips the others."""
    def netiq(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if body["filters"].get("circle") == "ZZ":
            return httpx.Response(200, json=NONE)
        if body["columns"]:
            c = body["columns"][0]
            if c["key"] not in applies:
                return httpx.Response(200, json=ROWS)
            return httpx.Response(200, json=ROWS if c["operator"] == "IS_NOT_EMPTY" else NONE)
        return httpx.Response(200, json=ROWS)

    with httpx.Client(base_url="http://netiq", transport=httpx.MockTransport(netiq)) as http:
        return check_report(http, NODE, circle="BR")


def test_the_live_check_proves_netiq_applies_every_column_filter():
    result = _live_check(set(NODE["api"]["column_filters"]))
    assert result["verdict"] == "PASS" and result["column_filter"] is True
    assert report_flags(result, "")["column_filter"] == "true"


def test_one_skipped_key_leaves_column_filters_off_and_names_it():
    keys = NODE["api"]["column_filters"]
    result = _live_check(set(keys) - {"siteId"})
    assert result["column_filter"] is False and result["column_filters_ignored"] == ["siteId"]
    assert report_flags(result, "")["column_filter"] == "false"
