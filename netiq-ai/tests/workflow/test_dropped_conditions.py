"""22 Dec (server): a condition the NETIQ report can't apply was dropped, so the answer was the whole report.

"Show MW links with 1024QAM in Bihar" showed all 24,414 Bihar links. A status or a modulation the report can't filter
by now gets the same plain reply as a vendor it can't filter by, and the SQL Agent may answer it instead.
"""
import pytest

import app.orchestrator.chat_service as chat
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext
from tests.workflow.test_sql_fallback import _FakeSQLAgent

USER = UserContext(username="dropped", permitted_circles=["BR"])


async def _chat(question, session="s-dropped"):
    return await chat_service_without_model().process_chat(ChatRequest(query=question, session_id=session), USER)


@pytest.mark.anyio
@pytest.mark.parametrize("question, word", [
    ("Show MW links with 1024QAM in Bihar", "1024QAM"),
    ("MW links with 256 QAM in Bihar", "256 QAM"),
    ("How many inactive 4G cells are there in Bihar?", "inactive"),
    ("Show locked 5G cells in Bihar", "locked"),
    ("show unlocked 4G cells in Bihar", "unlocked"),
    ("active 4G cells in Bihar", "active"),
    ("How many congested MW links in Bihar?", "congested"),  # 26 Dec: gave the count of every link
])
async def test_a_condition_the_report_cant_apply_is_said_not_dropped(monkeypatch, question, word):
    monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", False)
    reply = await _chat(question)
    assert reply.status == "NO_MATCH" and reply.table is None  # never the whole report
    assert word.lower() in reply.answer.lower()


@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [
    ("Show MW links in Bihar", "MW_TRANSMISSION_LINK_INVENTORY"),
    ("show degraded rsl links in Bihar", "NH_DEGRADED_RSL_LINKS"),  # the report is about the word itself
    ("Show me the degraded microwave links in Bihar.", "NH_DEGRADED_RSL_LINKS"),  # NETIQ's only list of degraded links
    ("Which MW links are degraded in Bihar?", "NH_DEGRADED_RSL_LINKS"),
    ("Show 4G cells in Bihar", "RAN_CELL_4G"),
    ("List down cells for Bihar eNodeB nodes", "RAN_CELL_4G"),  # Indian English "list down" = list
    ("Fully stitched active paths in Bihar", "STITCHING_END_TO_END_SERVICE_REPORT"),  # its own status filter
])
async def test_reports_without_such_a_condition_still_answer(monkeypatch, question, report):
    monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", False)
    reply = await _chat(question)
    assert reply.report_id == report and reply.status != "NO_MATCH"


@pytest.mark.anyio
async def test_the_sql_agent_answers_the_condition_when_switched_on(monkeypatch):
    agent = _FakeSQLAgent()
    monkeypatch.setattr(chat, "default_sql_agent", agent)
    monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", True)
    reply = await _chat("Show MW links with 1024QAM in Bihar")
    assert agent.questions and (reply.intent, reply.agent) == ("SQL", "SQL_AGENT")


@pytest.mark.anyio
async def test_the_real_sql_agent_never_replaces_the_refusal_with_every_link(monkeypatch):
    """26 Dec: with live SQL on, the refusal above became "Found 100 records": every link in the circle."""
    import app.agents.sql_agent as agent
    ran = []
    monkeypatch.setattr(agent, "run_read_only", lambda sql, *a, **k: ran.append(sql))
    monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", True)
    reply = await _chat("How many congested MW links in Bihar?")
    assert ran == [] and reply.status == "NO_MATCH" and "congested" in reply.answer
