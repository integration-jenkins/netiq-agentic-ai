"""One circle's call fails (a NETIQ timeout): the chat shows the other circles and names the one that is missing, instead
of failing the whole answer. A total never looks complete when a circle is missing."""
import uuid
from unittest import mock

import pytest

from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.client import BackendTimeoutError
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext
from tests.workflow.test_date_questions import _page

MULTI = UserContext(username="multi", permitted_circles=["BR", "GJ", "PB"])


async def _ask(question, failing, user=MULTI, then=None):
    service, sid = chat_service_without_model(), uuid.uuid4().hex

    async def netiq(query, user_permitted_circles=None, correlation_id=None):
        if query.circle in failing:
            raise BackendTimeoutError("no answer")
        return _page(query)
    with mock.patch.object(service.retrieval.http_client, "execute_report_query", side_effect=netiq):
        reply = await service.process_chat(ChatRequest(query=question, session_id=sid), user)
        return await service.process_chat(ChatRequest(query=then, session_id=sid), user) if then else reply


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["ghost nodes", "ghost nodes in Bihar, Gujarat and Punjab", "how many ghost nodes are there"])
async def test_the_other_circles_are_shown_and_the_missing_one_is_named(question):
    reply = await _ask(question, ["GJ"])
    assert reply.status == "PARTIAL" and len(reply.table.rows) == 2
    assert "Bihar and Punjab" in reply.answer and "NETIQ didn't answer for Gujarat" in reply.answer
    assert not [w for w in reply.warnings if "safety limit" in w]


@pytest.mark.anyio
async def test_circle_wise_totals_name_the_missing_circle():
    reply = await _ask("circle wise count of ghost nodes", ["GJ"])
    assert reply.status == "PARTIAL" and "Bihar 1" in reply.answer and "Punjab 1" in reply.answer and "Gujarat 0" not in reply.answer
    assert "NETIQ didn't answer for Gujarat" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["ghost nodes", "circle wise count of ghost nodes", "compare 4G cells in Bihar and Gujarat"])
async def test_no_answer_from_any_circle_is_still_an_error(question):
    reply = await _ask(question, ["BR", "GJ", "PB"])
    assert reply.status == "ERROR" and "did not answer in time" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("then", ["how many are there?", "show only Ericsson"])
async def test_the_next_answer_about_it_names_the_missing_circle_too(then):
    reply = await _ask("ghost nodes in Bihar, Gujarat and Punjab", ["GJ"], then=then)
    assert "NETIQ didn't answer for Gujarat" in reply.answer
