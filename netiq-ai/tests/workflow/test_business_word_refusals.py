"""Report questions about business words NETIQ can't give us get the business rule's plain answer, not a random report."""
from unittest import mock

import pytest

from app.orchestrator.chat_service import _refuses, _rule_refusal
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext
from src.settings.loader import load_business_rules

USER = UserContext(username="tester", permitted_circles=["*"])


async def _ask(question):
    service = chat_service_without_model()
    with mock.patch.object(service.retrieval.http_client, "execute_report_query") as call:
        reply = await service.process_chat(ChatRequest(query=question, session_id="s-rules"), USER)
    return reply, call


def test_the_rules_that_answer_without_a_report():
    assert {r.id for r in load_business_rules().business_rules if _refuses(r)} == {
        "duplicate_site", "ai_inferred_site", "new_site", "removed_site", "capacity_matched_link", "confidence_score",
        "availability_threshold", "scft_handover", "trai_emf", "import_failure",
    }


@pytest.mark.parametrize("question", [
    "What is the number of traffic carrying RAN sites in MP ?",  # the NETIQ team wants the RAN site count plus a note
    "Is Nokia microwave integrated for all circles in NETIQ?",  # vendors are read from report rows
    "Show 4G cells in Delhi",
])
def test_words_answered_from_report_rows_do_not_refuse(question):
    assert _rule_refusal(question) is None


@pytest.mark.anyio
async def test_no_data_in_netiq_gets_a_plain_answer_and_no_call():
    reply, call = await _ask("Show sites in Delhi that are non-compliant with EMF norms")
    assert not call.called
    assert (reply.status, reply.agent, reply.report_id) == ("NO_MATCH", "REPORT_SELECTOR", None)
    assert "NETIQ holds no data for 'TRAI / EMF compliance'" in reply.answer
    assert reply.applied_filters == {"circle": "DL"}


@pytest.mark.anyio
async def test_api_not_on_the_allowed_list_points_to_the_netiq_screen():
    reply, call = await _ask("How many sites were added in the latest data import?")
    assert not call.called
    assert reply.status == "NO_MATCH"
    assert "I can't get 'New site' yet" in reply.answer and "NETIQ screen" in reply.answer


@pytest.mark.anyio
async def test_count_of_a_word_netiq_cannot_give_gets_the_plain_answer_not_the_documents():
    reply, call = await _ask("What is the total number of duplicate sites in Gujarat?")
    assert not call.called
    assert reply.status == "NO_MATCH" and "I can't get 'Duplicate site' yet" in reply.answer


@pytest.mark.anyio
async def test_word_netiq_has_no_data_for_is_named_with_the_report_answer():
    service = chat_service_without_model()
    reply = await service.process_chat(
        ChatRequest(query="What is the number of traffic carrying RAN sites in MP ?", session_id="s-traffic"), USER)
    assert (reply.status, reply.report_id, reply.applied_filters.get("circle")) == ("SUCCESS", "RAN_SITE_INVENTORY", "MP")
    assert any("no data for 'Traffic carrying RAN site'" in note for note in reply.limitations)


@pytest.mark.anyio
async def test_comparison_of_a_word_netiq_cannot_give_is_not_fetched():
    reply, call = await _ask("Compare EMF compliance of sites between Delhi and Haryana")
    assert not call.called
    assert reply.status == "NO_MATCH" and "TRAI / EMF" in reply.answer
