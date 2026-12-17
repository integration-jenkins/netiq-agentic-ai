"""Date conditions ("created after 1 Dec 2025") and empty values ("where site id is empty") as NETIQ column filters."""
import itertools
import json
from datetime import date
from unittest import mock

import httpx
import pytest

import app.orchestrator.chat_service as chat_service
from app.llms.column_conditions import all_column_names, all_date_names, find_condition
from scripts.eval_orchestrator import chat_service_without_model
from scripts.verify_live_apis import check_report
from src.adapters.netiq_http.client import report_request_body
from src.schemas.chat import ChatRequest
from src.schemas.reports import ReportQuery
from src.schemas.user import UserContext
from src.settings.loader import load_report_definition

PAN = UserContext(username="tester", permitted_circles=["*"])
TODAY = date(2026, 12, 17)
_ids = itertools.count()


def _find(question):
    return find_condition(question, all_column_names(), all_date_names(), today=TODAY)


@pytest.mark.parametrize("question, said, operator, value, to", [
    # NETIQ's AFTER is "after the start of that day": "after 1 Dec" is sent as 2 Dec, "since 1 Dec" as 1 Dec
    ("nodes created after 1 Dec 2025", "created date", "AFTER", "2025-12-02", None),
    ("nodes created since 2025-12-01", "created date", "AFTER", "2025-12-01", None),
    ("nodes created before 01/12/2025", "created date", "BEFORE", "2025-12-01", None),  # day first, as in India
    ("nodes created till 1 Dec 2025", "created date", "BEFORE", "2025-12-02", None),
    ("cells last updated on 5 Dec 2025", "last updated date", "EQUALS", "2025-12-05", None),
    ("nodes created between 1 Nov 2025 and 30 Nov 2025", "created date", "BETWEEN", "2025-11-01", "2025-11-30"),
    ("nodes created from 30 Nov 2025 to 1 Nov 2025", "created date", "BETWEEN", "2025-11-01", "2025-11-30"),
    ("nodes created in the last 7 days", "created date", "AFTER", "2026-12-11", None),  # today and the 6 days before
    ("nodes created in November", "created date", "BETWEEN", "2026-11-01", "2026-11-30"),
    ("nodes created in December 2025", "created date", "BETWEEN", "2025-12-01", "2025-12-31"),
    ("nodes added today", "created date", "EQUALS", "2026-12-17", None),
    ("cells modified yesterday", "last updated date", "EQUALS", "2026-12-16", None),
    ("nodes created on 1 Dec", "created date", "EQUALS", "2026-12-01", None),
    ("nodes created on 20 Dec", "created date", "EQUALS", "2025-12-20", None),  # no year: the last 20 Dec, not a future one
    ("4G cells where created date is after Dec 1, 2025", "created date", "AFTER", "2025-12-02", None),
    ("4G cells where last updated date is 2025-12-05", "last updated date", "EQUALS", "2025-12-05", None),
    ("nodes created on 31 Feb 2025", "created date", "BAD_DATE", "31 Feb 2025", None),
])
def test_reads_a_date_condition(question, said, operator, value, to):
    cond = _find(question)
    assert (cond.said, cond.operator, cond.value, cond.to_value) == (said, operator, value, to)


@pytest.mark.parametrize("question, said, operator", [
    ("4G cells in Bihar where RU serial number is empty", "ru serial number", "IS_EMPTY"),
    ("eNodeBs in Bihar without site id", "site id", "IS_EMPTY"),
    ("eNodeBs in Bihar with no site id", "site id", "IS_EMPTY"),
    ("how many eNodeBs have missing site id", "site id", "IS_EMPTY"),
    ("nodes where site id is blank", "site id", "IS_EMPTY"),
    ("nodes with node name blank", "node name", "IS_EMPTY"),
    ("nodes where site id is not filled", "site id", "IS_EMPTY"),
    ("nodes where site id is not empty", "site id", "IS_NOT_EMPTY"),
    ("nodes with site id filled", "site id", "IS_NOT_EMPTY"),
    ("give me count of site id column in Bihar", "site id", "IS_NOT_EMPTY"),
])
def test_reads_an_empty_value_condition(question, said, operator):
    cond = _find(question)
    assert (cond.said, cond.operator, cond.value) == (said, operator, None)


@pytest.mark.parametrize("question", [
    "show the updated site list for Bihar", "nodes created in Bihar", "where site id is after 1 Dec 2025",
])
def test_no_date_condition(question):
    cond = _find(question)
    assert cond is None or cond.operator not in {"AFTER", "BEFORE", "BETWEEN"}


def test_a_date_range_goes_to_netiq_as_its_from_and_to_dates():
    query = ReportQuery(report_id="RAN_ENODEB", column_filters=[
        {"key": "createdDate", "operator": "BETWEEN", "fromDate": "2025-11-01", "toDate": "2025-11-30"}])
    body = report_request_body(query, load_report_definition("RAN_ENODEB")["api"], None)
    assert body["columns"] == [{"key": "createdDate", "operator": "BETWEEN", "fromDate": "2025-11-01",
                                "toDate": "2025-11-30"}]


def _proved(report_id):
    real = chat_service.load_report_definition

    def load(rid):
        d = real(rid)
        return {**d, "api": {**d["api"], "column_filter": True}} if rid == report_id else d
    return mock.patch.object(chat_service, "load_report_definition", load)


async def _ask(question, service=None):
    service = service or chat_service_without_model()
    return await service.process_chat(ChatRequest(query=question, session_id=f"s-date-{next(_ids)}"), PAN)


def _no_netiq_call(service):
    return mock.patch.object(service.retrieval.http_client, "execute_report_query",
                             side_effect=AssertionError("no NETIQ call expected"))


@pytest.mark.anyio
@pytest.mark.parametrize("question, total, says", [
    # the sample rows: created 20 Nov 2025 and 5 Dec 2025; RU serial numbers "RU-0001" and "NA"
    ("how many 4G cells in Bihar created after 1 Dec 2025", 1, "Created Date is on or after 2 Dec 2025"),
    ("how many 4G cells in Bihar created before 1 Dec 2025", 1, "Created Date is before 1 Dec 2025"),
    ("how many 4G cells in Bihar created between 1 Nov 2025 and 30 Nov 2025", 1,
     "Created Date is between 1 Nov 2025 and 30 Nov 2025"),
    ("how many 4G cells in Bihar created on 5 Dec 2025", 1, "Created Date is on 5 Dec 2025"),
    ("how many 4G cells in Bihar where RU serial number is empty", 1, "RU Serial Number is empty"),  # "NA" is empty
    ("how many 4G cells in Bihar where RU serial number is not empty", 1, "RU Serial Number has a value"),
])
async def test_dates_and_empty_values_give_netiqs_total(question, total, says):
    with _proved("RAN_CELL_4G"):
        reply = await _ask(question)
    assert reply.status == "SUCCESS" and reply.report_id == "RAN_CELL_4G"
    assert reply.table.pagination.totalRecords == total and f"in Bihar where {says}" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question, says", [
    # NETIQ fails (HTTP 500) when a date column gets a word as its value: never sent
    ("how many 4G cells in Bihar where created date is abc", "Created Date is a date"),
    ("how many 4G cells in Bihar created on 31 Feb 2025", "couldn't read the date '31 Feb 2025'"),
])
async def test_a_date_netiq_cant_read_is_refused_before_asking_netiq(question, says):
    service = chat_service_without_model()
    with _proved("RAN_CELL_4G"), _no_netiq_call(service):
        reply = await _ask(question, service)
    assert reply.status == "NO_MATCH" and says in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question, report_id", [
    ("show hardware with no serial number in Bihar", "DASH_HARDWARE_MISSING_SERIAL"),
    ("nodes without name in Bihar", "NH_NODES_MISSING_NAME"),
])
async def test_netiqs_own_missing_value_reports_still_answer_their_questions(question, report_id):
    reply = await _ask(question)
    assert reply.report_id == report_id


@pytest.mark.parametrize("report_id", ["RAN_CELL_4G", "RAN_CELL_5G", "RAN_CELL_2G", "RAN_NODE_INVENTORY", "RAN_ENODEB",
                                       "RAN_GNODEB", "RAN_BTS", "RAN_SRAN"])
def test_the_date_columns_are_filterable_and_marked_as_dates(report_id):
    d = load_report_definition(report_id)
    types = {c["dto_accessor"]: c.get("data_type") for c in d["columns"]}
    assert {"createdDate", "lastUpdatedDate"} <= set(d["api"]["column_filters"])
    assert types["createdDate"] == types["lastUpdatedDate"] == "TIMESTAMP"  # NETIQ's own type (Java Timestamp)


NODE = load_report_definition("RAN_ENODEB")
ROW = {c["dto_accessor"]: "x" for c in NODE["columns"]}
ROWS = {"success": True, "data": [ROW], "total": 3842}
NONE = {"success": False, "message": "No Data Found!!", "data": [], "total": 0}


def _live_check(unknown_operator: str | None = None):
    """The live check against a NETIQ that applies every column filter, except that it fails on one operator."""
    def netiq(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if body["filters"].get("circle") == "ZZ":
            return httpx.Response(200, json=NONE)
        if not body["columns"]:
            return httpx.Response(200, json=ROWS)
        op = body["columns"][0]["operator"]
        if op == unknown_operator:
            return httpx.Response(500)
        return httpx.Response(200, json=ROWS if op == "IS_NOT_EMPTY" else NONE)

    with httpx.Client(base_url="http://netiq", transport=httpx.MockTransport(netiq)) as http:
        return check_report(http, NODE, circle="BR")


def test_the_live_check_proves_empty_values_and_dates():
    result = _live_check()
    assert result["column_filter"] is True and result["column_filters_ignored"] == []


@pytest.mark.parametrize("operator, named", [("IS_EMPTY", "nodeId IS_EMPTY/IS_NOT_EMPTY"),
                                             ("BETWEEN", "createdDate BETWEEN")])
def test_an_operator_netiq_does_not_know_leaves_column_filters_off(operator, named):
    result = _live_check(unknown_operator=operator)
    assert result["column_filter"] is False and named in result["column_filters_ignored"]
