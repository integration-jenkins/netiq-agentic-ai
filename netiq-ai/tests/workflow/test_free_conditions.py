"""30 Dec: "RAN cell 2g report for BTS ID - BSC-414836/BCF-664" gave all 258,312 cells: a condition was read only after "where" or
"with" and before "is" or "=". Now a column's name next to a value is a condition, whatever words and signs are around them."""
import itertools
from unittest import mock

import pytest

from app.llms.column_conditions import all_column_names, all_date_names, find_conditions, unplaced_value, without
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext

PAN = UserContext(username="tester", permitted_circles=["*"])
BTS = "BSC-414836/BCF-664"
_ids = itertools.count()


def _found(question):
    return [(c.said, c.operator, c.value) for c in find_conditions(question, all_column_names(), all_date_names())]


@pytest.mark.parametrize("question", [
    f"give me RAN cell 2g report where BTS ID - {BTS}", f"give me RAN cell 2g report for BTS ID - {BTS}",
    f"give me RAN cell 2g report of BTS ID {BTS}", f"2g cells BTS ID {BTS}", f"2g cells, BTS ID: {BTS}", f"2g cells BTS ID={BTS}",
    f"2g cells having bts id as {BTS}", f"{BTS} BTS ID ke 2g cells dikhao", f"BTS ID {BTS} ka 2g cell report do",
    f"2g cells whose bts id → {BTS}", f"2g cells whose bts id is - {BTS}", f"show 2g cells filtered by BTS ID {BTS}",
    f'show 2g cells by BTS ID "{BTS}"', f"which 2g cells belong to BTS ID {BTS}", f"2g cells under BTS ID {BTS}?",
    f"2g cell report jiska BTS ID {BTS} hai", f"2g cells with {BTS} as BTS ID", f"how many 2g cells are there for BTS ID {BTS}.",
    f"2g cells for the BTS ID column {BTS}", f"BTS ID = {BTS} in 2g cells",
])
def test_a_column_and_its_value_are_a_condition_in_any_wording(question):
    assert _found(question) == [("bts id", "EQUALS", BTS)]
    left = without(question, find_conditions(question, all_column_names(), all_date_names()))
    assert "2g cell" in left.lower() or "cell 2g" in left.lower()  # the report is still named


@pytest.mark.parametrize("question, found", [
    ("2g cells for LAC 1837", [("lac", "EQUALS", "1837")]),
    ("2g cells LAC 1837 and RAC 204", [("lac", "EQUALS", "1837"), ("rac", "EQUALS", "204")]),
    ("2g cells for LAC - 1837, RAC - 204", [("lac", "EQUALS", "1837"), ("rac", "EQUALS", "204")]),
    ("2g cells LAC=1837 RAC=204 in Bihar", [("lac", "EQUALS", "1837"), ("rac", "EQUALS", "204")]),
    ("2g cells of BTS name EPILAKHWARB1F1_MR10_ATC", [("bts name", "EQUALS", "EPILAKHWARB1F1_MR10_ATC")]),
    ("2g cells for cell name EBHQWR01A in Bihar", [("cell name", "EQUALS", "EBHQWR01A")]),
    ("2g cells for 2G FREQ GSM_900", [("2g freq", "EQUALS", "GSM_900")]),
    ("2g cells in Bihar for BCCH TRX-1", [("bcch", "EQUALS", "TRX-1")]),
    ("4g cells for EARFCN DL above 1300", [("earfcn dl", "GREATER_THAN", "1300")]),
    ("5g cells PCI > 100", []),  # no NETIQ report has a PCI column; see test_a_value_nobody_read_is_said
    ("4g cells with TAC ID != 41201", [("tac id", "NOT_EQUALS", "41201")]),
    ("4g cells TAC ID<41201", [("tac id", "LESS_THAN", "41201")]),
    ("4g cells for admin status LOCKED", [("admin status", "EQUALS", "LOCKED")]),
    ("4g cells admin status - LOCKED", [("admin status", "EQUALS", "LOCKED")]),
    ("4g cells admin status locked in Bihar", [("admin status", "EQUALS", "locked")]),
    ("4g cells cell name: patna", [("cell name", "EQUALS", "patna")]),
    ("4g cells cell name like patna01", [("cell name", "CONTAINS", "patna01")]),
    ("MW links with downlink rss less than -45", [("downlink rss", "LESS_THAN", "-45")]),
    ("4g cells TAC ID >= 41201", [("tac id", "AT_LEAST", "41201")]),
    ("4g cells with TAC ID at most 41201", [("tac id", "AT_MOST", "41201")]),
])
def test_any_column_any_sign(question, found):
    assert _found(question) == found


@pytest.mark.parametrize("question", [
    "show 4G cells in Bihar", "BTS ID wise 2g cells", "2g cells with bts id and cell name", "show only bts id and cell name of 2g cells",
    "what is BTS ID", "2g cells report columns", "top 10 LAC by number of 2g cells", "4g cells for site BR0456", "how many 4g cells per site id",
    "show site id, cell id and lac of 2g cells in Bihar", "sort 2g cells by lac", "first 10 2g cells", "RAN node type report for 4G",
    "show cell name 4g", "show cell name - Bihar", "SHOW 4G CELLS ADMIN STATUS IN BIHAR", "show site id CELL ID LAC of 2g cells",
    "what happens if the cell admin status is locked", "what does admin status LOCKED mean", "admin status report of 4g cells",
    "2g cells LAC 10 records", "from 1 to 20", "MW links total links 5", "show 2g cells 1800"])
def test_a_column_name_alone_is_no_condition(question):
    assert _found(question) == []


async def _ask(question):
    service = chat_service_without_model()
    http = service.retrieval.http_client
    with mock.patch.object(http, "execute_report_query", wraps=http.execute_report_query) as call:
        reply = await service.process_chat(ChatRequest(query=question, session_id=f"s-free-{next(_ids)}"), PAN)
    return reply, [c.kwargs.get("query") or c.args[0] for c in call.call_args_list]


@pytest.mark.parametrize("question", [f"give me RAN cell 2g report where BTS ID - {BTS}", f"give me RAN cell 2g report for BTS ID - {BTS}",
                                      f"{BTS} BTS ID ke 2g cells dikhao"])
@pytest.mark.anyio
async def test_netiq_gets_the_condition(question):
    reply, sent = await _ask(question)
    assert reply.report_id == "RAN_CELL_2G" and sent
    assert [(f["key"], f["operator"], f["value"]) for f in sent[0].column_filters] == [("btsId", "EQUALS", BTS)]
    assert f"BTS ID is {BTS}" in reply.answer


@pytest.mark.parametrize("question, said", [
    (f"2g cells for {BTS}", BTS), (f"show me the 2g cells of {BTS} in Bihar", BTS), ("2g cells LAC 1837 or 1838", "1838"),
    ("2g cells of TRX-13A99", "TRX-13A99"), ("5g cells PCI > 100", "no column called 'PCI'"), ("5g cells for PCI 100", "no column called 'PCI'")])
@pytest.mark.anyio
async def test_a_value_nobody_read_is_said(question, said):
    """Never the whole report with a value of the question left out."""
    reply, sent = await _ask(question)
    assert reply.status == "NO_MATCH" and reply.table is None and said in reply.answer and not sent


@pytest.mark.anyio
async def test_at_least_is_refused_not_dropped():
    reply, sent = await _ask("4g cells TAC ID >= 41201")
    assert reply.status == "NO_MATCH" and "TAC ID more than 41200" in reply.answer and not sent


@pytest.mark.parametrize("text", ["show 2G/4G/5G cells in Bihar", "4G cells for site BR0456", "cells created on 20-Oct-2026", "cabinets of MRBTS-123456",
                                  "MW links with 1024QAM", "2g cells for last 30days", "top 1000 cells", "4G cells of 2026"])
def test_ordinary_words_are_no_left_over_value(text):
    assert unplaced_value(text) is None


def test_a_plus_belongs_to_the_value():
    assert [(c.said, c.value) for c in find_conditions("links where HOP type is 1+0", all_column_names(), all_date_names())] == [("hop type", "1+0")]


@pytest.mark.parametrize("question", ["Is it Severity-1 if cell availability falls to 90%?", "What causes a Severity-2 incident?"])
def test_a_word_with_a_hyphen_is_not_a_filter(question):
    assert find_conditions(question, all_column_names(), all_date_names()) == []
