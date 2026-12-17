"""Everyday questions for the tester mail (15 Dec): each of these got a wrong report, a document answer or
"I could not understand" on the latest code.
"""
from unittest import mock

import pytest

from app.llms.report_selector import default_report_selector
from app.orchestrator.query_normalizer import normalize_query
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext

ONE_CIRCLE = UserContext(username="bihar_user", permitted_circles=["BR"])


@pytest.mark.parametrize("question, report", [
    ("duplicate ip in bihar", "AUDIT_DUPLICATE_IP"),              # was MW - Duplicate Node Audit
    ("mw links with bad rsl", "NH_DEGRADED_RSL_LINKS"),           # was MW - Transmission Link Inventory
    ("poor rsl links in delhi", "NH_DEGRADED_RSL_LINKS"),
    ("which cells are missing lac", "DASH_CELLS_MISSING_LAC"),    # a word between "cells" and "missing"
    ("which cells are missing tac", "NH_CELLS_MISSING_TAC"),
    ("cells without earfcn in bihar", "NH_CELLS_MISSING_EARFCN"),
    ("nodes missing mplane ip", "NH_NODES_MISSING_MPLANE"),       # "mplane" without the hyphen
    ("nodes missing cplane ip", "NH_NODES_MISSING_CPLANE"),
    ("which nodes are missing uplane ip", "NH_NODES_MISSING_UPLANE"),
])
def test_everyday_wording_picks_the_right_report(question, report):
    assert default_report_selector.select_report(normalize_query(question)).report_id == report


async def _chat(service, question, session="s-15dec"):
    return await service.process_chat(ChatRequest(query=question, session_id=session), ONE_CIRCLE)


@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [
    ("links with no traffic", "NH_LINKS_NO_TRAFFIC"),
    ("nms servers", "NMS_SERVER_LIST"),
    ("orphan txn links", "MW_ORPHAN_TXN_LINKS"),
    ("any sites without gps?", "DASH_SITES_NO_GPS"),
    ("hardware without serial number", "DASH_HARDWARE_MISSING_SERIAL"),
    ("missing parameter predictions", "AI_MISSING_PARAMETER_PREDICTIONS"),
    ("ftth port inventory", "FTTH_PORT_INVENTORY"),
    ("planned vs configured summary", "MW_PLANNED_VS_CONFIGURED_SUMMARY"),
])
async def test_report_words_without_a_circle_get_the_report_not_the_documents(question, report):
    service = chat_service_without_model()
    with mock.patch.object(service, "_handle_knowledge", mock.AsyncMock(return_value="documents")) as docs:
        reply = await _chat(service, question)
    assert docs.await_count == 0
    assert (reply.status, reply.report_id) == ("SUCCESS", report)


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["what is a ghost node", "what is stitching", "how do i export a report",
                                      "explain orphan txn links"])
async def test_meaning_questions_still_go_to_the_documents(question):
    service = chat_service_without_model()
    with mock.patch.object(service, "_handle_knowledge", mock.AsyncMock(return_value="documents")) as docs:
        reply = await _chat(service, question)
    assert reply == "documents" and docs.await_count == 1


@pytest.mark.anyio
@pytest.mark.parametrize("ask", ["count only", "give me count only", "just the count", "only the count"])
async def test_count_only_after_a_filter_gives_the_count(ask):
    service = chat_service_without_model()
    await _chat(service, "show 4g cells in bihar", "s-count")
    filtered = await _chat(service, "only nokia", "s-count")
    reply = await _chat(service, ask, "s-count")
    assert reply.status == "SUCCESS" and reply.result_id == filtered.result_id
    assert "records" in reply.answer and "nokia" in reply.answer.lower()
