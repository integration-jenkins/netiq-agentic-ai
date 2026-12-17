"""Typos in network words (15 Dec server testing: "what is the count of enoeb report" got "I can't do counts across
several reports"). A typo one letter off a report word is fixed; a less certain one gets "Did you mean ...?".
"""
import pytest

from app.agents.intent_classifier import offered_report_named
from app.orchestrator.query_normalizer import normalize_query
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext

USER = UserContext(username="typos", permitted_circles=["BR"])


@pytest.mark.parametrize("typed, word", [
    ("what is the count of enoeb report", "enodeb"),  # report-name words were not in the spelling list
    ("show gnodb in bihar", "gnodeb"),
    ("nomenclatre audit bihar", "nomenclature"),
    ("dismantld hardware in bihar", "dismantled"),
    ("mw transciever list", "transceiver"),
])
def test_one_letter_off_a_report_word_is_fixed(typed, word):
    assert word in normalize_query(typed).split()


@pytest.mark.parametrize("typed", ["show ghost nodes in bihar", "sites in patna", "show cells in BR"])
def test_correct_words_are_left_alone(typed):
    assert normalize_query(typed) == typed


async def _chat(service, question, session="s-typo"):
    return await service.process_chat(ChatRequest(query=question, session_id=session), USER)


@pytest.mark.anyio
async def test_the_screenshot_question_gets_the_enodeb_count():
    reply = await _chat(chat_service_without_model(), "what is the count of enoeb report")
    assert (reply.status, reply.report_id) == ("SUCCESS", "RAN_ENODEB")
    assert reply.answer.startswith("There are ")


@pytest.mark.anyio
@pytest.mark.parametrize("answer", ["yes", "haan", "RAN - eNodeB", "enodeb"])
async def test_a_far_typo_asks_did_you_mean_and_the_answer_opens_it(answer):
    service = chat_service_without_model()
    asked = await _chat(service, "what is the count of enob report")
    assert asked.status == "AMBIGUOUS" and '"enob"' in asked.answer and "Did you mean 'RAN - eNodeB'" in asked.answer
    assert asked.answer.count("?") == 1
    reply = await _chat(service, answer)
    assert (reply.status, reply.report_id) == ("SUCCESS", "RAN_ENODEB")
    assert reply.answer.startswith("There are ")  # still the count that was asked for


@pytest.mark.anyio
async def test_no_report_at_all_says_so_not_counts_across_several_reports():
    reply = await _chat(chat_service_without_model(), "what is the count of qwzx report")
    assert reply.status == "NO_MATCH" and "several reports" not in reply.answer
    assert "couldn't find a NETIQ report" in reply.answer


def test_yes_picks_the_only_offered_report_and_an_ordinal_picks_one_of_several():
    one = 'The word "enob" is new to me. Did you mean \'RAN - eNodeB\'?'
    assert offered_report_named("yes", one) == offered_report_named("haan", one) == "RAN - eNodeB"
    two = "Did you mean 'RAN - eNodeB' or 'RAN - gNodeB'?"
    assert offered_report_named("yes", two) is None  # which one?
    assert offered_report_named("second", two) == "RAN - gNodeB"


@pytest.mark.anyio
async def test_did_you_mean_wins_over_the_models_vague_question():
    from src.schemas.intent import ExtractionSource, ExtractionStatus, IntentCategory
    service = chat_service_without_model()
    real = service.intent_service.understand

    async def model_clarifies(question, **kw):  # what the model did: "Which data would you like? ..."
        res = await real(question, **kw)
        if question != "what is the count of enob report":
            return res
        return res.model_copy(update={
            "extraction_status": ExtractionStatus.NEEDS_CLARIFICATION, "extraction_source": ExtractionSource.LLM,
            "needs_clarification": True, "clarification_question": "Which data would you like?",
            "intent": IntentCategory.REPORT})
    service.intent_service.understand = model_clarifies
    asked = await _chat(service, "what is the count of enob report", "s-typo-model")
    assert asked.status == "AMBIGUOUS" and "Did you mean 'RAN - eNodeB'" in asked.answer
    reply = await _chat(service, "yes", "s-typo-model")
    assert (reply.status, reply.report_id) == ("SUCCESS", "RAN_ENODEB")
