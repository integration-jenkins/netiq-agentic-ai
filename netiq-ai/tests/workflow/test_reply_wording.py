"""The chat introduces itself, and no reply says where the chat looked: documents, database, API or AI model (QA's point 13,
23 Dec: "What is you name" got "I couldn't find an answer to that in the NETIQ documents I have" and a sources box)."""
import re
import uuid

import pytest

from app.agents import sql_agent
from app.llms.knowledge_agent import default_knowledge_agent
from app.orchestrator import chat_service as chat
from app.orchestrator.planner import _NO_API, _NOT_SET_UP, _SETUP_NOT_FINISHED
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext

SOURCE_WORDS = re.compile(r"\b(?:documents?|docs?|database|sql|apis?|ai model|knowledge base|index)\b", re.IGNORECASE)
USER = UserContext(username="wording", permitted_circles=["*"])


async def _ask(question):
    return await chat_service_without_model().process_chat(ChatRequest(query=question, session_id=uuid.uuid4().hex), USER)


@pytest.mark.anyio
@pytest.mark.parametrize("question", [
    "What is your name?", "What is you name", "what's your name", "hi, what is your name?", "may I know your name please", "Who are you?",
    "tell me about yourself", "introduce yourself", "are you a bot?", "who made you?", "which AI model are you?", "aapka naam kya hai",
    "tum kaun ho",
])
async def test_the_chat_introduces_itself(question):
    reply = await _ask(question)
    assert reply.status == "SUCCESS" and reply.answer.startswith("I'm the NETIQ Assistant")
    assert not reply.sources and not SOURCE_WORDS.search(reply.answer)


@pytest.mark.parametrize("question", [
    "what is the name of node BR0456", "who are the NETIQ admins", "what are you showing in this report", "name of the RAN NMS",
    "what is node name", "which model is the RRU in Gujarat"])
def test_other_questions_are_not_taken_for_an_introduction(question):
    assert (chat._guard_reply(question) or ("", ""))[1] != chat._MSG_ABOUT_ME


@pytest.mark.anyio
async def test_no_answer_found_shows_no_source(monkeypatch):
    async def refuses(question, documents=None, history=None):
        return type("K", (), {"status": "INSUFFICIENT_EVIDENCE", "answer": "", "cited_sources": [d.doc_id for d in documents]})()

    monkeypatch.setattr(default_knowledge_agent, "answer_question", refuses)
    monkeypatch.setattr(chat, "_load_knowledge_docs", lambda *_: [
        type("D", (), {"doc_id": "Guide §1", "title": "Guide", "domain": "RAN", "content": "Something else."})()])
    reply = await _ask("What is the warranty period of a tower?")
    assert reply.status == "NO_MATCH" and reply.answer.startswith("I couldn't find an answer to that.")
    assert not reply.sources and not SOURCE_WORDS.search(reply.answer)


@pytest.mark.parametrize("text", [
    chat._NOT_IN_DOCS, chat._MSG_VENDOR_EQUIV, chat._MSG_NO_REPORT, chat._AI_DOWN, chat._NO_SEARCH, *chat._RULE_REFUSALS.values(),
    _SETUP_NOT_FINISHED, *_NOT_SET_UP.values(), _NO_API,
    sql_agent._describe_rows([], [], False, USER)])
def test_fixed_replies_name_no_source(text):
    assert not SOURCE_WORDS.search(text)
