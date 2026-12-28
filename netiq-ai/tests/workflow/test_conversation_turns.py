"""Chats over several turns: answering the bot's question, follow-ups in other words, counts and filters on the last answer."""
import itertools
from unittest import mock

import pytest

from tests.workflow.test_date_questions import _chat as _dated_chat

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
    # since 24 Dec the count is of the report the question names; the sample data has no eNodeB in it, so it can be EMPTY
    for answer in (first, reply):
        assert answer.status in ("SUCCESS", "EMPTY") and answer.report_id == "RAN_SITE_INVENTORY"
        assert [(c["field"], c["value"]) for c in answer.applied_filters["columns"]] == [("nodeType", "ENODEB")]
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
async def test_two_circles_in_one_question_are_each_asked_never_all_circles(user):
    service = chat_service_without_model()
    http = service.retrieval.http_client
    with mock.patch.object(http, "execute_report_query", wraps=http.execute_report_query) as call:
        reply = await service.process_chat(ChatRequest(query="Show eNodeB in BR and DL", session_id=f"s-two-{user.username}"), user)
    assert reply.status == "SUCCESS" and "in Bihar and Delhi" in reply.answer
    assert [(c.kwargs.get("query") or c.args[0]).circle for c in call.call_args_list] == ["BR", "DL"]


@pytest.mark.anyio
async def test_two_circles_after_the_joined_answer_show_that_report_for_both():
    _, _, (asked, reply) = await _chat("Show MW node inventory", "BR and DL", user=MULTI)
    assert "in your circles (Bihar, Delhi, Uttar Pradesh)" in asked.answer
    assert reply.status == "SUCCESS" and reply.report_id == asked.report_id and "in Bihar and Delhi" in reply.answer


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


@pytest.mark.anyio
@pytest.mark.parametrize("question, report, circle, vendor", [
    ("show only Nokia ghost nodes in Assam", "RAN_GHOST_NODE", "AS", "Nokia"), ("only 4G cells in Kerala", "RAN_CELL_4G", "KL", None),
    ("sirf MW nodes in Odisha", "MW_UBR_NODE_INVENTORY", "OR", None),
])
@pytest.mark.parametrize("before", [[], ["cabinet report in Bihar"]])
async def test_show_only_with_its_own_report_is_a_new_question(question, report, circle, vendor, before):
    replies, sent = await _dated_chat(*before, question)
    assert (replies[-1].status, replies[-1].report_id, sent[-1].circle) == ("SUCCESS", report, circle)
    assert vendor is None or sent[-1].filters.get("vendor", "").lower() == vendor.lower()


@pytest.mark.anyio
async def test_show_only_with_no_report_still_needs_an_earlier_answer():
    (first,), sent = await _dated_chat("show only Nokia")
    assert first.status == "AMBIGUOUS" and not sent
    replies, sent = await _dated_chat("4G cells in Assam", "show only 5G cells")
    assert replies[1].report_id == "RAN_CELL_5G" and sent[1].circle == "AS"


@pytest.mark.anyio
@pytest.mark.parametrize("question, circles", [
    ("only 4G cells in Kerala and Assam", {"KL", "AS"}), ("4G cells in Kerala and Assam", {"KL", "AS"}),  # was Bihar
    ("only 4G cells in all circles", {None}), ("only 4G cells", {"BR"}),
])
async def test_a_new_report_after_one_circle_uses_the_circles_the_question_names(question, circles):
    replies, sent = await _dated_chat("cabinet report in Bihar", question)
    assert replies[1].report_id == "RAN_CELL_4G" and {q.circle for q in sent[1:]} == circles


@pytest.mark.anyio
async def test_show_only_with_another_report_leaves_the_last_one():
    replies, sent = await _dated_chat("cabinet report in Bihar", "show only Nokia ghost nodes")
    assert replies[1].report_id == "RAN_GHOST_NODE" and sent[1].circle == "BR" and sent[1].filters["vendor"] == "Nokia"
