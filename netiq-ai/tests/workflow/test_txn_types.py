"""Txn has two types, MW and UBR, like NETIQ's Type switch (ALL / MW / UBR) (22 Dec server: "MW" gave MW and UBR
together). A question naming one type asks NETIQ for that type only (filters.subCategory, as NETIQ's own screen sends
it), "Txn" or both types means ALL, and the answer names the type: "Txn → UBR - Port Inventory"."""
import itertools
from unittest import mock

import pytest

from app.llms.report_selector import default_report_selector
from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.client import report_request
from src.schemas.chat import ChatRequest
from src.schemas.reports import ReportQuery
from src.schemas.user import UserContext
from src.settings.loader import load_report_definition

PAN = UserContext(username="txn", permitted_circles=["*"])
_ids = itertools.count()


def _sent(query: ReportQuery) -> dict:
    """What NETIQ gets for this query: the POST body's filters, or the GET query parameters."""
    params, body = report_request(query, load_report_definition(query.report_id)["api"], query.circle)
    return params if params is not None else body["filters"]


async def _chat(*questions, user=PAN):
    service, sid = chat_service_without_model(), f"s-txn-{next(_ids)}"
    http = service.retrieval.http_client
    with mock.patch.object(http, "execute_report_query", wraps=http.execute_report_query) as call:
        replies = [await service.process_chat(ChatRequest(query=q, session_id=sid), user) for q in questions]
    return replies, [c.kwargs.get("query") or c.args[0] for c in call.call_args_list]


@pytest.mark.parametrize("technology, kind", [("MW", "MW"), ("UBR", "UBR"), ("ubr", "UBR")])
def test_one_txn_type_sends_netiqs_type_choice(technology, kind):
    sent = _sent(ReportQuery(report_id="MW_UBR_PORT_INVENTORY", circle="DL", filters={"technology": technology}))
    assert sent["subCategory"] == kind


@pytest.mark.parametrize("technology", [["MW", "UBR"], "MW / UBR"])
def test_both_txn_types_ask_netiq_for_all(technology):
    sent = _sent(ReportQuery(report_id="MW_UBR_NODE_INVENTORY", circle="PB", filters={"technology": technology}))
    # NETIQ would read the list as the one text "[MW, UBR]" and find no node
    assert "subCategory" not in sent and "technology" not in sent


def test_a_ran_technology_sends_no_txn_type():
    sent = _sent(ReportQuery(report_id="RAN_NODE_INVENTORY", circle="PB", filters={"technology": "4G"}))
    assert sent["technology"] == "4G" and "subCategory" not in sent


@pytest.mark.parametrize("report", ["MW_TXN_DASHBOARD", "MW_AUDIT_INSIGHTS"])
def test_the_txn_dashboard_gets_the_type_as_its_subcategory_parameter(report):
    assert _sent(ReportQuery(report_id=report, circle="KL", filters={"technology": "UBR"}))["subcategory"] == "UBR"


@pytest.mark.anyio
@pytest.mark.parametrize("question, report, shown", [
    ("UBR ports in Delhi", "MW_UBR_PORT_INVENTORY", "Txn → UBR - Port Inventory in Delhi"),
    ("MW sites in Assam", "MW_UBR_SITE_INVENTORY", "Txn → MW - Site Inventory in Assam"),
    ("MW duplicate nodes in Kerala", "MW_DUPLICATE_NODE_AUDIT", "Txn → MW - Duplicate Node Audit in Kerala"),
    ("show Txn dashboard for UBR in Kerala", "MW_TXN_DASHBOARD", "Txn → UBR - Dashboard in Kerala"),
])
async def test_a_question_naming_mw_or_ubr_gets_only_that_type(question, report, shown):
    (reply,), sent = await _chat(question)
    assert (reply.status, reply.report_id) == ("SUCCESS", report)
    netiq = _sent(sent[0])
    assert shown.split(" ")[2] in (netiq.get("subCategory"), netiq.get("subcategory"))
    assert shown in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["show Txn nodes in Gujarat", "Txn node inventory in Gujarat",
                                      "MW and UBR nodes in Gujarat"])
async def test_txn_or_both_types_means_all_mw_and_ubr_nodes(question):
    (reply,), sent = await _chat(question)
    assert (reply.status, reply.report_id) == ("SUCCESS", "MW_UBR_NODE_INVENTORY")
    netiq = _sent(sent[0])
    assert netiq["circle"] == "GJ" and "subCategory" not in netiq and "technology" not in netiq
    assert "MW / UBR - Node Inventory in Gujarat" in reply.answer


@pytest.mark.parametrize("question, report", [
    ("show Txn dashboard in Kerala", "MW_TXN_DASHBOARD"),
    ("how many txn links in Punjab", "MW_TRANSMISSION_LINK_TXN_VARIANT"),
    ("txn orphan nodes in Bihar", "MW_TXN_ORPHAN_NODES"),
])
def test_txn_report_names_still_pick_their_report(question, report):
    assert default_report_selector.select_report(question).report_id == report


@pytest.mark.anyio
async def test_the_ran_or_txn_question_can_be_answered_with_txn():
    (asked, reply), sent = await _chat("show nodes in Rajasthan", "Txn")
    assert asked.status == "AMBIGUOUS" and "MW or UBR" in asked.answer and asked.answer.count("?") == 1
    assert (reply.status, reply.report_id) == ("SUCCESS", "MW_UBR_NODE_INVENTORY")
    assert _sent(sent[0])["circle"] == "RJ" and "subCategory" not in _sent(sent[0])


@pytest.mark.anyio
async def test_ubr_as_the_answer_gets_ubr_nodes_only():
    (_, reply), sent = await _chat("show nodes in Rajasthan", "UBR")
    assert _sent(sent[0])["subCategory"] == "UBR"
    assert "Txn → UBR - Node Inventory in Rajasthan" in reply.answer
