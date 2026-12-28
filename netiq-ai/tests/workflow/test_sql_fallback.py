"""API first; when no NETIQ report can answer a data question (or the report call fails), the SQL Agent tries
NETIQ's database, read-only, only while LIVE_SQL_EXECUTION_ENABLED is on. Deliberate answers are never replaced."""
from types import SimpleNamespace

import pytest

import app.orchestrator.chat_service as chat
from app.orchestrator.chat_service import _wants_sql_fallback
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest, ChatResponse
from src.schemas.errors import ErrorCode, StandardError
from src.schemas.sql_registry import SQLGenerationStatus
from src.schemas.user import UserContext

USER = UserContext(username="fallback", permitted_circles=["BR"])
NO_REPORT = "Show the site BR0456 with its sector details in Bihar"  # one site by Site ID: no NETIQ report can


class _FakeSQLAgent:
    def __init__(self, executed=True):
        self.questions, self.executed = [], executed

    async def run(self, question, *, user_context, intent_result=None, **_):
        self.questions.append((question, user_context.username))
        return SimpleNamespace(status=SQLGenerationStatus.SUCCESS,
                               execution_status="EXECUTED" if self.executed else "FAILED",
                               columns=["SITE_ID", "SECTORS"], rows=[["BR0456", 3]], truncated=False,
                               answer="Sectors by site ID in Bihar: BR0456 3.")


async def _ask(monkeypatch, question, switch_on=True, executed=True):
    agent = _FakeSQLAgent(executed)
    monkeypatch.setattr(chat, "default_sql_agent", agent)
    monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", switch_on)
    reply = await chat_service_without_model().process_chat(ChatRequest(query=question, session_id="s-sql"), USER)
    return reply, agent


@pytest.mark.anyio
async def test_no_report_answers_so_the_sql_agent_does(monkeypatch):
    reply, agent = await _ask(monkeypatch, NO_REPORT)
    assert agent.questions == [(NO_REPORT, "fallback")]
    assert (reply.status, reply.intent, reply.agent) == ("SUCCESS", "SQL", "SQL_AGENT")
    assert reply.table.rows == [{"SITE_ID": "BR0456", "SECTORS": 3}]
    assert reply.answer == "Sectors by site ID in Bihar: BR0456 3."


@pytest.mark.anyio
async def test_switch_off_keeps_the_api_first_reply(monkeypatch):
    reply, agent = await _ask(monkeypatch, NO_REPORT, switch_on=False)
    assert agent.questions == [] and reply.status == "NO_MATCH" and reply.agent != "SQL_AGENT"


@pytest.mark.anyio
async def test_sql_agent_without_rows_keeps_the_api_first_reply(monkeypatch):
    reply, agent = await _ask(monkeypatch, NO_REPORT, executed=False)
    assert agent.questions and reply.status == "NO_MATCH" and reply.agent != "SQL_AGENT"


@pytest.mark.anyio
async def test_a_business_rule_refusal_is_never_replaced(monkeypatch):
    reply, agent = await _ask(monkeypatch, "Show sites in Bihar that are non-compliant with EMF norms")
    assert agent.questions == [] and "NETIQ holds no data" in reply.answer


@pytest.mark.anyio
async def test_the_answer_to_our_question_is_not_a_question_for_the_sql_agent(monkeypatch):
    """"MW" answers "RAN or MW?". On its own it is "all MW nodes": the SQL Agent listed them and dropped "degraded"."""
    agent = _FakeSQLAgent()
    monkeypatch.setattr(chat, "default_sql_agent", agent)
    monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", True)
    service = chat_service_without_model()
    first = await service.process_chat(ChatRequest(
        query="Show me all sites in Bihar where the microwave link is degraded.", session_id="s-back"), USER)
    assert first.status == "AMBIGUOUS"
    reply = await service.process_chat(ChatRequest(query="MW", session_id="s-back"), USER)
    assert agent.questions == [] and reply.agent != "SQL_AGENT"


@pytest.mark.anyio
async def test_a_follow_up_is_not_sent_without_the_question_it_continues(monkeypatch):
    agent = _FakeSQLAgent()
    monkeypatch.setattr(chat, "default_sql_agent", agent)
    monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", True)
    reply = await chat_service_without_model().process_chat(ChatRequest(
        query=NO_REPORT, session_id="s-cont", history="User: Nokia sites in Bihar"), USER)
    assert agent.questions == [] and reply.status == "NO_MATCH"


def _reply(status, intent="REPORT", code=None):
    errors = [StandardError(code=code, message="x")] if code else []
    return ChatResponse(request_id="r", status=status, intent=intent, answer="x", errors=errors)


@pytest.mark.parametrize("reply, wanted", [
    (_reply("ERROR", code=ErrorCode.BACKEND_TIMEOUT), True),  # NETIQ didn't answer in time
    (_reply("ERROR", code=ErrorCode.BACKEND_UNAVAILABLE), True),
    (_reply("ERROR", code=ErrorCode.SECURITY_VIOLATION), False),  # a blocked call stays blocked
    (_reply("ERROR", code=ErrorCode.INVALID_QUERY), False),  # "which circle?" is a question we asked
    (_reply("AMBIGUOUS"), False), (_reply("SUCCESS"), False),
    (_reply("NO_MATCH", intent="KNOWLEDGE"), False),  # guard and knowledge answers
])
def test_which_replies_the_sql_agent_may_replace(monkeypatch, reply, wanted):
    monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", True)
    assert _wants_sql_fallback(reply, "show cells in bihar") is wanted
