""""How many circles do I have access to?" is answered from the user's own login (22 Dec server: the documents had
nothing, so the chat said it couldn't find an answer). "Why can't I see all circles?" still asks the documents how
circle access works, and then names the user's circles."""
from unittest import mock

import pytest

from app.orchestrator.chat_service import _asks_my_circles
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest, ChatResponse
from src.schemas.user import UserContext
from src.schemas.intent import CANONICAL_GEOGRAPHIC_CIRCLES

THREE = UserContext(username="three", permitted_circles=["PB", "HR", "KL"])


async def _ask(question, user=THREE, knowledge=None):
    service = chat_service_without_model()
    kb = knowledge or mock.AsyncMock(side_effect=AssertionError("no document search expected"))
    with mock.patch.object(service.retrieval.http_client, "execute_report_query",
                           side_effect=AssertionError("no NETIQ call expected")), \
            mock.patch.object(service, "_handle_knowledge", kb):
        return await service.process_chat(ChatRequest(query=question, session_id=f"s-mine-{user.username}"), user)


@pytest.mark.anyio
@pytest.mark.parametrize("question", [
    "How many circles access do i have?", "how many circles do I have access to?", "mujhe kitne circles ka access hai",
    "what are my circles", "which circles can I see?", "my circles", "list my circles",
    "how many circles am I allowed to see", "mere paas kitne circles hai", "how many circles are available to me",
])
async def test_my_circles_are_answered_from_the_login(question):
    reply = await _ask(question)
    assert reply.status == "SUCCESS"
    assert reply.answer.startswith("You have access to 3 circles: Haryana, Kerala and Punjab.")
    assert [(m.label, m.value) for m in reply.metrics] == [("Your Circles", 3)]


@pytest.mark.anyio
async def test_one_circle():
    reply = await _ask("which circle do I have access to", UserContext(username="one", permitted_circles=["PB"]))
    assert reply.answer.startswith("You have access to 1 circle: Punjab.")


@pytest.mark.anyio
async def test_a_pan_india_login_has_every_circle():
    reply = await _ask("How many circles access do i have?", UserContext(username="pan", permitted_circles=["*"]))
    assert reply.answer == f"You have access to all {len(CANONICAL_GEOGRAPHIC_CIRCLES)} NETIQ circles (PAN India)."


@pytest.mark.anyio
async def test_why_cant_i_see_all_circles_gets_the_documents_and_then_my_circles():
    docs = ChatResponse(request_id="r", answer="Circle access depends on your role.", intent="KNOWLEDGE")
    reply = await _ask("Why can't I see all circles?", knowledge=mock.AsyncMock(return_value=docs))
    assert reply.answer == ("Circle access depends on your role. "
                            "You have access to 3 circles: Haryana, Kerala and Punjab.")


@pytest.mark.parametrize("question", [
    "show ghost nodes in my circles", "how many nodes are in my circles", "do I have access to Bihar circle?",
    "how many circles are there in netiq", "total circles?", "how many circles have ghost nodes present",
    "MW links in my circles",
])
def test_not_a_question_about_my_circles(question):
    assert not _asks_my_circles(question)
