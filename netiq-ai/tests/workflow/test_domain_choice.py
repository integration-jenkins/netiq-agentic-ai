"""Nodes, boards, IPs and sites exist in both RAN and MW/UBR: a question that names neither domain asks
"RAN, MW/UBR, or both?" instead of quietly answering with RAN (15 Dec server testing: "what is the count of total
nodes" and "how many types of boards" both answered with RAN only).
"""
import re
from unittest import mock

import pytest

from app.llms.report_selector import default_report_selector
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext

USER = UserContext(username="domains", permitted_circles=["*"])
PAIRS = {
    "what is the count of total nodes": ("RAN_NODE_INVENTORY", "MW_UBR_NODE_INVENTORY"),
    "how many types of boards are there in netiq": ("RAN_BOARD_HARDWARE", "MW_UBR_BOARD_HARDWARE"),
    "ip inventory bihar": ("RAN_IP_INVENTORY", "MW_UBR_IP_INVENTORY"),
    "total sites in bihar": ("RAN_SITE_INVENTORY", "MW_UBR_SITE_INVENTORY"),
    "how many nodes are there in bihar": ("RAN_NODE_INVENTORY", "MW_UBR_NODE_INVENTORY"),
    "site inventory bihar": ("RAN_SITE_INVENTORY", "MW_UBR_SITE_INVENTORY"),
    "site DL1234 detail give": ("RAN_SITE_INVENTORY", "MW_UBR_SITE_INVENTORY"),
    "Are there any sites mapped to multiple nodes?": ("RAN_NODE_INVENTORY", "MW_UBR_NODE_INVENTORY"),
}


@pytest.mark.parametrize("question", PAIRS)
def test_no_domain_named_offers_ran_and_mw(question):
    sel = default_report_selector.select_report(question)
    assert (sel.status, sel.domain_choice, tuple(sel.candidate_ids)) == ("AMBIGUOUS", True, PAIRS[question])


@pytest.mark.parametrize("question, report", [
    ("show ran nodes", "RAN_NODE_INVENTORY"),
    ("mw nodes in bihar", "MW_UBR_NODE_INVENTORY"),
    ("ubr board hardware", "MW_UBR_BOARD_HARDWARE"),
    ("How many RAN sites in Delhi?", "RAN_SITE_INVENTORY"),
    ("ran ip inventory", "RAN_IP_INVENTORY"),
])
def test_a_named_domain_is_not_asked_again(question, report):
    sel = default_report_selector.select_report(question)
    assert (sel.status, sel.report_id, sel.domain_choice) == ("MATCH", report, False)


async def _chat(service, question, session="s-dom", user=USER):
    return await service.process_chat(ChatRequest(query=question, session_id=session), user)


@pytest.mark.anyio
async def test_total_nodes_asks_ran_mw_or_both_before_calling_netiq():
    service = chat_service_without_model()
    with mock.patch.object(service.retrieval.http_client, "execute_report_query",
                           side_effect=AssertionError("no NETIQ call expected")):
        reply = await _chat(service, "what is the count of total nodes")
    assert reply.status == "AMBIGUOUS" and reply.answer.count("?") == 1
    assert "'RAN - Node Inventory'" in reply.answer and "'MW / UBR - Node Inventory'" in reply.answer
    assert "both" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("answer, report", [("ran", "RAN_NODE_INVENTORY"), ("MW", "MW_UBR_NODE_INVENTORY")])
async def test_answer_ran_or_mw_opens_that_report(answer, report):
    service = chat_service_without_model()
    await _chat(service, "what is the count of total nodes")
    reply = await _chat(service, answer)
    assert (reply.status, reply.report_id) == ("SUCCESS", report)
    assert reply.answer.startswith(("There are ", "There is 1 record"))  # a count question leads with the total


@pytest.mark.anyio
async def test_answer_both_gives_each_count_and_the_total():
    service = chat_service_without_model()
    await _chat(service, "what is the count of total nodes")
    reply = await _chat(service, "both")
    assert reply.status == "SUCCESS"
    ran = re.search(r"'RAN - Node Inventory': ([\d,]+) records?", reply.answer)
    mw = re.search(r"'MW / UBR - Node Inventory': ([\d,]+) records?", reply.answer)
    total = re.search(r"Total: ([\d,]+) records?", reply.answer)
    assert ran and mw and total
    assert int(total[1].replace(",", "")) == int(ran[1].replace(",", "")) + int(mw[1].replace(",", ""))
    assert [m.label for m in reply.metrics] == ["RAN - Node Inventory", "MW / UBR - Node Inventory", "Total"]
    # then one of them can still be opened by name
    opened = await _chat(service, "mw")
    assert (opened.status, opened.report_id) == ("SUCCESS", "MW_UBR_NODE_INVENTORY")


@pytest.mark.anyio
async def test_both_for_a_login_with_several_circles_asks_the_circle_then_counts_there():
    user = UserContext(username="domains2", permitted_circles=["BR", "DL"])
    service = chat_service_without_model()
    await _chat(service, "show me the nodes", "s-dom2", user)
    asked = await _chat(service, "both", "s-dom2", user)
    assert asked.status == "ERROR" and "Which circle" in asked.answer
    reply = await _chat(service, "bihar", "s-dom2", user)
    assert reply.status == "SUCCESS" and "in Bihar" in reply.answer and "Total:" in reply.answer


@pytest.mark.anyio
async def test_how_many_types_says_it_cannot_count_types_yet():
    service = chat_service_without_model()
    await _chat(service, "how many types of boards are there in netiq")
    reply = await _chat(service, "ran")
    assert reply.report_id == "RAN_BOARD_HARDWARE"
    assert reply.answer.startswith("I can't count the different types yet.")


@pytest.mark.anyio
async def test_only_one_of_the_pair_can_be_fetched_then_no_question():
    service = chat_service_without_model()
    with mock.patch("app.orchestrator.chat_service._can_fetch", side_effect=lambda r, all_circles=False: r != "MW_UBR_IP_INVENTORY"):
        reply = await _chat(service, "ip inventory bihar")
    assert (reply.status, reply.report_id) == ("SUCCESS", "RAN_IP_INVENTORY")


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["site inventory", "boards", "show me the nodes"])
async def test_report_words_alone_get_the_question_not_the_documents(question):
    service = chat_service_without_model()
    with mock.patch.object(service, "_handle_knowledge", mock.AsyncMock(return_value="documents")) as docs:
        reply = await _chat(service, question, "s-dom3", UserContext(username="domains3", permitted_circles=["BR"]))
    assert docs.await_count == 0
    assert reply.status == "AMBIGUOUS" and "or both?" in reply.answer


@pytest.mark.anyio
async def test_neither_of_the_pair_can_be_fetched_then_say_so_without_asking():
    service = chat_service_without_model()
    with mock.patch("app.orchestrator.chat_service._can_fetch", return_value=False), \
            mock.patch.object(service.retrieval.http_client, "execute_report_query",
                              side_effect=AssertionError("no NETIQ call expected")):
        reply = await _chat(service, "how many types of boards are there")
    assert reply.status == "NO_MATCH" and "or both" not in reply.answer
    assert "'RAN - Board Hardware'" in reply.answer and "'MW / UBR - Board Hardware'" in reply.answer
    assert "yet" in reply.answer
