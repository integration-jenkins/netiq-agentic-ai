"""Chats over several turns: answering the bot's question, follow-ups in other words, counts and filters on the last answer."""
import itertools
from unittest import mock

import pytest

from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext

PAN = UserContext(username="tester", permitted_circles=["*"])
MULTI = UserContext(username="analyst", permitted_circles=["BR", "DL", "UP"])
_ids = itertools.count()


async def _chat(*questions, user=PAN):
    """Ask the questions in one new chat; return the service and every reply."""
    service = chat_service_without_model()
    session = f"s-turns-{next(_ids)}"
    replies = [await service.process_chat(ChatRequest(query=q, session_id=session), user) for q in questions]
    return service, session, replies


@pytest.mark.anyio
@pytest.mark.parametrize("answer, report", [
    ("the first one", "MW_CAPACITY_HOP"),
    ("1", "MW_CAPACITY_HOP"),
    ("second", "MW_TRANSMISSION_LINK_INVENTORY"),
    ("option 2", "MW_TRANSMISSION_LINK_INVENTORY"),
])
async def test_answering_which_one_by_its_place_in_the_list(answer, report):
    _, _, (asked, reply) = await _chat("List microwave hop link degradations and capacity for Mumbai", answer)
    assert asked.status == "AMBIGUOUS"
    assert reply.status == "SUCCESS" and reply.report_id == report and reply.applied_filters.get("circle") == "MU"


@pytest.mark.anyio
@pytest.mark.parametrize("question, answer, report, circle", [
    ("Show cells in Bihar", "the 4G one", "RAN_CELL_4G", "BR"),
    ("Show 4G or 5G cells in Delhi", "5G", "RAN_CELL_5G", "DL"),
])
async def test_answering_which_one_with_a_short_word(question, answer, report, circle):
    _, _, (asked, reply) = await _chat(question, answer)
    assert asked.status == "AMBIGUOUS"
    assert reply.status == "SUCCESS" and reply.report_id == report and reply.applied_filters.get("circle") == circle


@pytest.mark.anyio
@pytest.mark.parametrize("follow_up, circle", [
    ("and for MH", "MH"), ("now UP East", "UE"), ("DL too", "DL"), ("MH", "MH"),
])
async def test_a_new_circle_for_the_same_report_in_other_words(follow_up, circle):
    _, _, (first, reply) = await _chat("Show eNodeB in BR circle", follow_up)
    assert first.status == "SUCCESS"
    assert reply.status == "SUCCESS" and reply.report_id == "RAN_ENODEB" and reply.applied_filters.get("circle") == circle


# Server, 17 Dec: "now give for only bihar circle" after the eNodeB count went to the help documents
@pytest.mark.anyio
@pytest.mark.parametrize("follow_up", [
    "now give for only bihar circle", "now give for bihar", "only bihar", "now only bihar circle", "just bihar",
    "give me only bihar", "bihar only", "sirf bihar", "now give me for bihar circle data", "show only bihar circle",
])
async def test_a_circle_with_everyday_words_asks_netiq_again_for_the_last_report(follow_up):
    _, _, (first, reply) = await _chat("give me the count of enodeb RAN site report", follow_up)
    assert first.status == "SUCCESS" and first.report_id == "RAN_ENODEB"
    assert reply.status == "SUCCESS" and reply.report_id == "RAN_ENODEB"
    assert reply.applied_filters.get("circle") == "BR" and "followup_filter" not in reply.applied_filters


@pytest.mark.anyio
async def test_only_a_circle_outside_the_users_login_is_refused():
    service, session, (first,) = await _chat("Show eNodeB in BR circle", user=MULTI)
    assert first.status == "SUCCESS"
    with pytest.raises(PermissionError, match="circle 'MH'"):
        await service.process_chat(ChatRequest(query="only MH", session_id=session), MULTI)


@pytest.mark.anyio
async def test_a_new_report_with_a_circle_after_an_answer_is_a_new_question():
    _, _, (_, reply) = await _chat("give me the count of enodeb RAN site report", "give me ghost nodes in bihar")
    assert reply.report_id == "RAN_GHOST_NODE" and reply.applied_filters.get("circle") == "BR"


@pytest.mark.anyio
@pytest.mark.parametrize("count_question", ["how many are there", "how many records?", "show total count", "what is the total?"])
async def test_how_many_after_an_answer_gives_its_total_without_a_new_call(count_question):
    service, session, (_, first) = await _chat("Show cells in Bihar", "4G")
    assert first.report_id == "RAN_CELL_4G" and first.table.pagination.totalRecords == 1500
    with mock.patch.object(service.retrieval.http_client, "execute_report_query",
                           side_effect=AssertionError("no NETIQ call expected")):
        reply = await service.process_chat(ChatRequest(query=count_question, session_id=session), PAN)
    assert reply.status == "SUCCESS" and "1,500" in reply.answer and "RAN - Cell 4G" in reply.answer


@pytest.mark.anyio
async def test_a_new_how_many_question_is_not_read_as_a_count_of_the_last_answer():
    _, _, (_, _, reply) = await _chat("Show cells in Bihar", "4G", "How many 5G cells are present at site 42326_DL ?")
    assert "1,500" not in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("user", [PAN, MULTI])
async def test_two_circles_in_one_question_ask_for_one_circle(user):
    service = chat_service_without_model()
    with mock.patch.object(service.retrieval.http_client, "execute_report_query",
                           side_effect=AssertionError("never all circles for two named circles")):
        reply = await service.process_chat(ChatRequest(query="Show eNodeB in BR and DL", session_id=f"s-two-{user.username}"), user)
    assert reply.status == "AMBIGUOUS" and "one circle at a time" in reply.answer
    assert "BR" in reply.answer and "DL" in reply.answer


@pytest.mark.anyio
async def test_two_circles_as_the_answer_to_which_circle_ask_for_one_circle():
    _, _, (asked, reply) = await _chat("Show MW node inventory", "BR and DL", user=MULTI)
    assert "Which circle do you want" in asked.answer
    assert reply.status == "AMBIGUOUS" and "one circle at a time" in reply.answer


@pytest.mark.anyio
async def test_just_a_word_filters_the_last_answer_like_only():
    _, _, (_, _, reply) = await _chat("Show cells in Bihar", "4G", "just Nokia")
    assert reply.agent == "REPORT_AGENT" and reply.applied_filters.get("followup_filter") == "nokia"


@pytest.mark.anyio
async def test_a_filter_on_the_last_answer_says_it_covers_only_the_records_shown():
    _, _, (_, first, reply) = await _chat("Show cells in Bihar", "4G", "show only Nokia")
    assert len(first.table.rows) < 1500
    assert f"{len(first.table.rows)} records shown" in reply.answer and "1,500" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("ask", ["explain that", "what does this mean?", "Explain the result"])
async def test_explain_that_explains_the_last_answer_without_a_new_call(ask):
    service, session, (_, first) = await _chat("Show cells in Bihar", "4G")
    with mock.patch.object(service.retrieval.http_client, "execute_report_query",
                           side_effect=AssertionError("no NETIQ call expected")):
        reply = await service.process_chat(ChatRequest(query=ask, session_id=session), PAN)
    assert reply.status == "SUCCESS" and reply.report_id == "RAN_CELL_4G"
    for part in ("RAN - Cell 4G", "BR", "1,500", "4G cell inventory", f"first {len(first.table.rows)}"):
        assert part in reply.answer


@pytest.mark.anyio
async def test_only_a_vendor_asks_netiq_again_when_netiq_applies_the_vendor_filter():
    service, session, (first,) = await _chat("Show eNodeB in BR circle")  # NETIQ applies vendor on eNodeB
    real = service.retrieval.http_client.execute_report_query
    with mock.patch.object(service.retrieval.http_client, "execute_report_query", side_effect=real) as call:
        reply = await service.process_chat(ChatRequest(query="show only Nokia", session_id=session), PAN)
    assert call.called  # every record, not just the rows on screen
    assert reply.report_id == "RAN_ENODEB" and "followup_filter" not in reply.applied_filters
    assert reply.applied_filters.get("vendor") == "Nokia" and reply.applied_filters.get("circle") == "BR"


@pytest.mark.anyio
@pytest.mark.parametrize("questions, report", [
    (("Show cells in Bihar", "4G", "just 5G"), "RAN_CELL_5G"),
    (("Show eNodeB in BR circle", "only 5G"), "RAN_GNODEB"),
    (("Show eNodeB in BR circle", "just 2G"), "RAN_BTS"),
])
async def test_a_technology_follow_up_switches_to_that_technologys_report(questions, report):
    _, _, replies = await _chat(*questions)
    reply = replies[-1]
    assert reply.status == "SUCCESS" and reply.report_id == report and reply.applied_filters.get("circle") == "BR"


@pytest.mark.anyio
@pytest.mark.parametrize("question, report, circle", [
    ("List down cells for Delhi eNodeB nodes", "RAN_CELL_4G", "DL"),     # cells of eNodeBs are 4G cells
    # FTTH ports are OLT ports. No circle: NETIQ files FTTH under one fixed circle (18 Dec server live check)
    ("Fetch FTTH OLT port inventory", "FTTH_PORT_INVENTORY", None),
])
async def test_a_node_word_that_fits_the_report_is_not_refused(question, report, circle):
    _, _, (reply,) = await _chat(question)
    assert reply.status in ("SUCCESS", "EMPTY") and reply.report_id == report
    assert reply.applied_filters.get("circle") == circle


@pytest.mark.anyio
async def test_explain_that_after_a_documents_answer_does_not_explain_an_older_report():
    _, _, (*_, knowledge, reply) = await _chat("Show cells in Bihar", "4G", "What does EARFCN mean?", "explain that")
    assert knowledge.agent == "KNOWLEDGE_AGENT"
    assert "This answer comes from" not in reply.answer
