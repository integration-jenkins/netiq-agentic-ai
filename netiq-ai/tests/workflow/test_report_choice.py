"""Honest report choice: no default report, ask when several fit, say plainly when a report can't be fetched yet."""
from unittest import mock

import pytest

from scripts.eval_orchestrator import chat_service_without_model
from app.orchestrator.planner import PlanValidationError, default_orchestration_planner
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext

USER = UserContext(username="tester", permitted_circles=["*"])


async def _ask(question):
    """Ask once; NETIQ must not be called."""
    service = chat_service_without_model()
    with mock.patch.object(service.retrieval.http_client, "execute_report_query",
                           side_effect=AssertionError("no NETIQ call expected")) as call:
        reply = await service.process_chat(ChatRequest(query=question, session_id="s-choice"), USER)
    call.assert_not_called()
    return reply


@pytest.mark.anyio
@pytest.mark.parametrize("question, report, reason, circle", [
    ("Show the AI site inference report for Delhi", "AI_SITE_INFERENCE", "NETIQ has no API for this report", "DL"),
    ("Show MW configuration validation in BR", "MW_CONFIGURATION_VALIDATION", "setup for it is not finished", "BR"),
])
async def test_report_that_cannot_be_fetched_gets_a_not_available_answer(question, report, reason, circle):
    reply = await _ask(question)
    assert reply.status == "NO_MATCH" and reply.report_id == report
    assert "yet" in reply.answer and reason in reply.answer
    assert reply.applied_filters == {"circle": circle}  # what was understood is kept


@pytest.mark.anyio
async def test_several_reports_fit_asks_one_question():
    reply = await _ask("Show 4G or 5G cells in Delhi")
    assert reply.status == "AMBIGUOUS"
    assert "'RAN - Cell 4G'" in reply.answer and "'RAN - Cell 5G'" in reply.answer
    assert reply.answer.count("?") == 1


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["Which records are pending in Delhi?", "Compare DL and MH"])
async def test_no_default_report_when_none_fits(question):
    reply = await _ask(question)  # NETIQ is never called
    # Who answers depends on the intent step (it may ask, refuse, or need the AI model); no report data is ever shown
    assert reply.report_id is None and reply.table is None and reply.status != "SUCCESS"


@pytest.mark.anyio
async def test_meaning_question_about_a_report_not_fetchable_goes_to_the_documents():
    service = chat_service_without_model()
    with mock.patch.object(service, "_handle_knowledge", mock.AsyncMock(return_value="documents")) as docs:
        reply = await service.process_chat(ChatRequest(query="what's service stitching exactly?", session_id="s-m"), USER)
    assert reply == "documents" and docs.await_count == 1


@pytest.mark.anyio
@pytest.mark.parametrize("first, follow_up, report, circle", [
    ("Show 4G cells in Delhi", "Now the same for Punjab", "RAN_CELL_4G", "PB"),
    ("Show MW links in Delhi", "same for Gujarat", "MW_TRANSMISSION_LINK_INVENTORY", "GJ"),
])
async def test_follow_up_keeps_the_report_of_the_earlier_question(first, follow_up, report, circle):
    service = chat_service_without_model()
    await service.process_chat(ChatRequest(query=first, session_id="s-same"), USER)
    reply = await service.process_chat(ChatRequest(query=follow_up, session_id="s-same"), USER)
    assert (reply.status, reply.report_id, reply.applied_filters.get("circle")) == ("SUCCESS", report, circle)


@pytest.mark.anyio
@pytest.mark.parametrize("question, answer, report, circle", [
    ("Show cells in Delhi", "4G", "RAN_CELL_4G", "DL"),  # we asked which report
    ("Show 4G cells in Uttar Pradesh", "UE", "RAN_CELL_4G", "UE"),  # the intent step asked which circle
])
async def test_short_answer_keeps_the_rest_of_the_question(question, answer, report, circle):
    service = chat_service_without_model()
    asked = await service.process_chat(ChatRequest(query=question, session_id="s-ask"), USER)
    reply = await service.process_chat(ChatRequest(query=answer, session_id="s-ask"), USER)
    assert asked.status == "AMBIGUOUS"
    assert (reply.status, reply.report_id, reply.applied_filters.get("circle")) == ("SUCCESS", report, circle)


@pytest.mark.anyio
async def test_answer_to_the_circle_question_is_handled_like_the_full_question():
    service = chat_service_without_model()
    await service.process_chat(ChatRequest(query="Show RAN nodes in Uttar Pradesh", session_id="s-up"), USER)
    with mock.patch.object(service, "_handle_knowledge", mock.AsyncMock(return_value="documents")) as docs:
        reply = await service.process_chat(ChatRequest(query="UE", session_id="s-up"), USER)
    assert docs.await_count == 0
    # as for "Show RAN nodes in UE": the RAN Node Inventory for that circle
    assert (reply.report_id, reply.applied_filters.get("circle")) == ("RAN_NODE_INVENTORY", "UE")


@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [
    ("What is the total number of RAN sites displayed on the dashboard?", "RAN_DASHBOARD"),  # dashboard tiles (11 Dec)
    ("How many RAN sites in Delhi?", "RAN_SITE_INVENTORY"),
    ("Show orphan RAN sites in Delhi", "MW_ORPHAN_RAN_SITE_AUDIT"),
])
async def test_site_questions_get_a_site_report_not_the_node_list(question, report):
    service = chat_service_without_model()
    reply = await service.process_chat(ChatRequest(query=question, session_id="s-site"), USER)
    assert (reply.status, reply.report_id) == ("SUCCESS", report)


@pytest.mark.anyio
async def test_one_site_asked_by_its_id_is_not_answered_with_another_list():
    reply = await _ask("Give me the configuration of 452047_Gj site")  # NETIQ is never called
    assert reply.status == "NO_MATCH" and "452047_Gj" in reply.answer and reply.table is None


@pytest.mark.anyio
async def test_planner_makes_no_plan_when_no_single_report_fits():
    with pytest.raises(PlanValidationError):
        await default_orchestration_planner.create_plan("Which records are pending in Delhi?", user=USER)


@pytest.mark.anyio
@pytest.mark.parametrize("answer, report", [
    ("Capacity hop", "MW_CAPACITY_HOP"),
    ("MW - Capacity Hop", "MW_CAPACITY_HOP"),
    ("transmission link inventory", "MW_TRANSMISSION_LINK_INVENTORY"),
])
@pytest.mark.parametrize("earlier_answer", [False, True])
async def test_naming_one_of_the_offered_reports_gets_that_report(answer, report, earlier_answer):
    service = chat_service_without_model()
    session = f"s-pick-{answer}-{earlier_answer}"
    if earlier_answer:  # a reply naming a report must not be read as a filter on this earlier result
        first = await service.process_chat(ChatRequest(query="Show MW site inventory for BR", session_id=session), USER)
        assert first.status == "SUCCESS"
    asked = await service.process_chat(ChatRequest(
        query="List microwave hop link degradations and capacity for Mumbai", session_id=session), USER)
    assert asked.status == "AMBIGUOUS" and "Which one do you mean?" in asked.answer
    reply = await service.process_chat(ChatRequest(query=answer, session_id=session), USER)
    assert reply.status == "SUCCESS" and reply.report_id == report
    assert reply.applied_filters.get("circle") == "MU"  # the circle from the first question is kept
