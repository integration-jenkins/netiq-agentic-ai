"""Two or more column conditions in one question: NETIQ applies them all together (AND, checked on the local NETIQ)."""
import itertools
from datetime import date
from unittest import mock

import pytest

import app.orchestrator.chat_service as chat_service
from app.llms.column_conditions import all_column_names, all_date_names, find_conditions, without
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext

PAN = UserContext(username="tester", permitted_circles=["*"])
TODAY = date(2026, 12, 17)
_ids = itertools.count()


def _find(question):
    return find_conditions(question, all_column_names(), all_date_names(), today=TODAY)


@pytest.mark.parametrize("question, found, rest", [
    ("4G cells in Bihar where TAC ID is 41201 and admin status is LOCKED",
     [("tac id", "EQUALS", "41201"), ("admin status", "EQUALS", "LOCKED")], "4G cells in Bihar"),
    ("4G cells in Bihar where cell name contains patna, admin status is not LOCKED",
     [("cell name", "CONTAINS", "patna"), ("admin status", "NOT_EQUALS", "LOCKED")], "4G cells in Bihar"),
    ("4G cells where TAC ID is 41201 and the cell name contains patna in Bihar",
     [("tac id", "EQUALS", "41201"), ("cell name", "CONTAINS", "patna")], "4G cells in Bihar"),
    ("eNodeBs in Bihar created after 1 Dec 2025 and without site id",
     [("created date", "AFTER", "2025-12-02"), ("site id", "IS_EMPTY", None)], "eNodeBs in Bihar"),
    ("nodes created after 1 Dec 2025 and updated before 5 Dec 2025",
     [("created date", "AFTER", "2025-12-02"), ("last updated date", "BEFORE", "2025-12-05")], "nodes"),
    # in different places of the question: each one is found
    ("how many 4G cells where TAC ID is 41201 in Bihar created after 1 Dec 2025",
     [("created date", "AFTER", "2025-12-02"), ("tac id", "EQUALS", "41201")], "how many 4G cells in Bihar"),
    ("4G cells where TAC ID is 41201 and PCI is 100",  # the second is a column no report has: still a condition
     [("tac id", "EQUALS", "41201"), ("pci", "EQUALS", "100")], "4G cells"),
    # "and" that doesn't start another condition stays in the question
    ("4G cells where TAC ID is 41201 and show them for Bihar", [("tac id", "EQUALS", "41201")],
     "4G cells and show them for Bihar"),
    ("nodes created between 1 Nov 2025 and 30 Nov 2025", [("created date", "BETWEEN", "2025-11-01")], "nodes"),
])
def test_finds_every_condition_and_leaves_the_rest_of_the_question(question, found, rest):
    conds = _find(question)
    assert [(c.said, c.operator, c.value) for c in conds] == found
    assert without(question, conds) == rest


def _proved(report_id):
    real = chat_service.load_report_definition

    def load(rid):
        d = real(rid)
        return {**d, "api": {**d["api"], "column_filter": True}} if rid == report_id else d
    return mock.patch.object(chat_service, "load_report_definition", load)


@pytest.mark.anyio
@pytest.mark.parametrize("question, total, says", [
    # the sample rows: PATNA_01 (UNLOCKED, created 20 Nov 2025, RU "RU-0001"), PATNA_02 (LOCKED, 5 Dec 2025, RU "NA")
    ("how many 4G cells in Bihar where cell name contains patna and admin status is not LOCKED", 1,
     "where Cell Name contains patna and Admin Status is not LOCKED"),
    ("how many 4G cells in Bihar created after 1 Dec 2025 and where RU serial number is empty", 1,
     "where Created Date is on or after 2 Dec 2025 and RU Serial Number is empty"),
    ("how many 4G cells in Bihar created after 1 Dec 2025 and where RU serial number is not empty", 0,
     "where Created Date is on or after 2 Dec 2025 and RU Serial Number has a value"),
])
async def test_netiq_gets_every_condition_and_its_total_is_given(question, total, says):
    service = chat_service_without_model()
    http = service.retrieval.http_client
    with _proved("RAN_CELL_4G"), mock.patch.object(http, "execute_report_query", wraps=http.execute_report_query) as call:
        reply = await service.process_chat(ChatRequest(query=question, session_id=f"s-two-{next(_ids)}"), PAN)
    sent = call.call_args_list[0].kwargs.get("query") or call.call_args_list[0].args[0]
    assert len(sent.column_filters) == 2 and reply.report_id == "RAN_CELL_4G" and says in reply.answer
    assert (reply.table.pagination.totalRecords if reply.table else 0) == total


@pytest.mark.anyio
async def test_one_condition_the_report_cant_apply_refuses_the_question():
    service = chat_service_without_model()
    with _proved("RAN_CELL_4G"), mock.patch.object(service.retrieval.http_client, "execute_report_query",
                                                   side_effect=AssertionError("no NETIQ call expected")):
        reply = await service.process_chat(ChatRequest(query="how many 4G cells in Bihar where TAC ID is 41201 and "
                                                             "PCI is 100", session_id="s-two-refuse"), PAN)
    assert reply.status == "NO_MATCH" and "no column called 'pci'" in reply.answer
