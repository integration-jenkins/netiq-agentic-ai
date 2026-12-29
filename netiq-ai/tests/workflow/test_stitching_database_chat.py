"""Error category, paths, last mile, "stitched till L2": no NETIQ report has them, so the chat reads the table at once.
When it can't be read, the chat says so: NETIQ's reports would drop the condition ("no records where Status is Error")."""
from types import SimpleNamespace

import pytest

import app.orchestrator.chat_service as chat
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.sql_registry import SQLGenerationStatus
from src.schemas.user import UserContext

PAN = UserContext(username="pan", permitted_circles=["*"])
BIHAR = UserContext(username="br", permitted_circles=["BR"])
WISE = "error category wise count of unstitched sites in Bihar"


class _FakeSQLAgent:
    def __init__(self, executed=True):
        self.calls, self.executed = [], executed

    async def run(self, question, *, user_context, intent_result=None, explicit_circle=None, **_):
        self.calls.append((question, intent_result, explicit_circle))
        return SimpleNamespace(status=SQLGenerationStatus.SUCCESS, execution_status="EXECUTED" if self.executed else "FAILED",
                               columns=["ERROR_CATEGORY", "SITE_COUNT"], rows=[["NO_TX_NODE", 7]], truncated=False,
                               answer="Sites by error category in Bihar: NO_TX_NODE 7.")


async def _ask(monkeypatch, question, user=PAN, switch_on=True, executed=True, **request):
    agent = _FakeSQLAgent(executed)
    monkeypatch.setattr(chat, "default_sql_agent", agent)
    monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", switch_on)
    reply = await chat_service_without_model().process_chat(
        ChatRequest(query=question, session_id=f"s-{user.username}", **request), user)
    return reply, agent


@pytest.mark.anyio
async def test_the_table_answers_at_once(monkeypatch):
    reply, agent = await _ask(monkeypatch, WISE)
    assert agent.calls == [(WISE, None, None)]  # once, and without waiting for the reading model
    assert (reply.status, reply.agent) == ("SUCCESS", "SQL_AGENT") and "NO_TX_NODE 7" in reply.answer


@pytest.mark.parametrize("switch_on, executed, tries", [(False, True, 0), (True, False, 1)])
@pytest.mark.parametrize("question", [WISE, "stitching error report of Bihar", "how many sites are stitched till L2 in Bihar"])
@pytest.mark.anyio
async def test_when_it_cant_be_read_the_chat_says_so(monkeypatch, question, switch_on, executed, tries):
    reply, agent = await _ask(monkeypatch, question, switch_on=switch_on, executed=executed)
    assert len(agent.calls) == tries  # never a second time: the model would need minutes again
    assert reply.status == "NO_MATCH" and "right now" in reply.answer and reply.table is None


@pytest.mark.parametrize("chosen", [{"circle": "BR"}, {"filters": {"circle": "BR"}}])
@pytest.mark.anyio
async def test_the_circle_chosen_on_the_screen_counts(monkeypatch, chosen):
    _, agent = await _ask(monkeypatch, "error category wise count of unstitched sites", **chosen)
    assert agent.calls[0][2] == "BR"


@pytest.mark.parametrize("question, circle", [(WISE.replace("Bihar", "Punjab"), None), ("suggested path for site 0456_PB", None),
                                              ("error category wise count of unstitched sites", "PB")])
@pytest.mark.anyio
async def test_another_circle_is_refused(monkeypatch, question, circle):
    with pytest.raises(PermissionError, match="not authorized"):
        await _ask(monkeypatch, question, user=BIHAR, circle=circle)


@pytest.mark.parametrize("question", ["what is PCM path", "match basis kya hai", "what is suggested l2 pop"])
@pytest.mark.anyio
async def test_the_meaning_of_a_word_comes_from_the_documents(monkeypatch, question):
    service, asked = chat_service_without_model(), []

    async def documents(request, *_, **__):
        asked.append(request.query)
        return SimpleNamespace(status="SUCCESS", intent="KNOWLEDGE")

    monkeypatch.setattr(service, "_handle_knowledge", documents)
    await service.process_chat(ChatRequest(query=question, session_id="s-doc"), PAN)
    assert len(asked) == 1


@pytest.mark.anyio
async def test_a_follow_up_is_not_read_alone(monkeypatch):
    """"and the error category?" after a question on one site is not every site's error category."""
    _, agent = await _ask(monkeypatch, "and the error category?", history="User: why is 0456_BR not stitched")
    assert agent.calls == []
