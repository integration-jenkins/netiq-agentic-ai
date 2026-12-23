"""Report retrieval in the chat (22 Dec server testing): the user's circles joined, only the asked columns, and a new
question that starts with "show only" is not a filter on the last table."""
import itertools
from unittest import mock

import pytest

from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext

PAN = UserContext(username="tester", permitted_circles=["*"])
TWO = UserContext(username="zonal", permitted_circles=["BR", "GJ"])
_ids = itertools.count()


async def _chat(*questions, user=PAN):
    service, sid = chat_service_without_model(), f"s-rr-{next(_ids)}"
    http = service.retrieval.http_client
    with mock.patch.object(http, "execute_report_query", wraps=http.execute_report_query) as call:
        replies = [await service.process_chat(ChatRequest(query=q, session_id=sid), user) for q in questions]
    return replies, [c.kwargs.get("query") or c.args[0] for c in call.call_args_list]


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["show ghost nodes", "how many ghost nodes are there"])
async def test_a_user_with_two_circles_gets_both_without_being_asked_which(question):
    (reply,), sent = await _chat(question, user=TWO)
    assert reply.status == "SUCCESS" and reply.report_id == "RAN_GHOST_NODE"
    assert "your circles (Bihar, Gujarat)" in reply.answer and "Which circle" not in reply.answer
    assert sorted(q.circle for q in sent) == ["BR", "GJ"]


@pytest.mark.anyio
@pytest.mark.parametrize("question", [
    "show only node id and node name of ghost nodes in Assam",
    "give me just the Node ID and Node Name for ghost nodes in Assam",
    "show only node id, node name from ghost nodes in Assam",
])
async def test_only_the_asked_columns_are_shown(question):
    (reply,), _ = await _chat(question)
    assert reply.status == "SUCCESS" and reply.report_id == "RAN_GHOST_NODE"
    assert [c.field for c in reply.table.columns] == ["nodeId", "nodeName"]
    assert "Node ID, Node Name" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["give me just the Nokia ghost nodes for Assam", "show only the count of ghost nodes"])
async def test_words_that_are_not_columns_pick_no_columns(question):
    (reply,), _ = await _chat(question)
    assert reply.report_id == "RAN_GHOST_NODE"
    assert reply.table is None or len(reply.table.columns) > 2


@pytest.mark.anyio
async def test_a_new_report_after_show_only_is_a_new_question_not_a_filter_on_the_last_table():
    (first, second), sent = await _chat("MW nodes in Maharashtra",
                                        "show only node id and node name of ghost nodes in Assam")
    assert first.report_id == "MW_UBR_NODE_INVENTORY"
    assert second.report_id == "RAN_GHOST_NODE" and "Filtered" not in second.answer
    assert sent[-1].report_id == "RAN_GHOST_NODE" and sent[-1].circle == "AS"


@pytest.mark.anyio
async def test_the_next_page_keeps_the_asked_columns():
    (first, second), sent = await _chat("show only cell name and cell id of 4G cells in Bihar", "next page")
    assert [c.field for c in first.table.columns] == ["cellName", "cellId"]
    assert sent[1].page == 1 and sent[1].columns == sent[0].columns
    assert second.table is None or [c.field for c in second.table.columns] in ([], ["cellName", "cellId"])


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["ghost nodes in PB and HR", "show ghost nodes in Punjab and Haryana circles"])
async def test_the_circles_a_question_names_are_joined(question):
    (reply,), sent = await _chat(question)
    assert reply.status == "SUCCESS" and reply.report_id == "RAN_GHOST_NODE"
    assert "in Haryana and Punjab" in reply.answer
    assert sorted(q.circle for q in sent) == ["HR", "PB"]


@pytest.mark.anyio
async def test_a_count_for_two_named_circles_adds_their_totals():
    (reply,), _ = await _chat("how many 4G cells are there in Bihar and Gujarat")
    assert reply.status == "SUCCESS" and reply.table.pagination.totalRecords == 3000
    assert "3,000 records" in reply.answer and "Bihar and Gujarat" in reply.answer


@pytest.mark.anyio
async def test_the_next_page_keeps_both_named_circles():
    (first, second), sent = await _chat("4G cells in Bihar and Gujarat", "next page")
    assert first.status == second.status == "SUCCESS" and "Bihar and Gujarat" in second.answer
    assert {q.circle for q in sent} == {"BR", "GJ"}


@pytest.mark.anyio
async def test_a_named_circle_outside_the_users_circles_is_refused_without_calling_netiq():
    service = chat_service_without_model()
    http = service.retrieval.http_client
    with mock.patch.object(http, "execute_report_query", wraps=http.execute_report_query) as call, \
            pytest.raises(PermissionError, match="'DL'.*Bihar \\(BR\\), Gujarat \\(GJ\\)"):  # the chat's 403
        await service.process_chat(ChatRequest(query="ghost nodes in Bihar and Delhi", session_id="s-rr-dl"), TWO)
    assert not call.called
