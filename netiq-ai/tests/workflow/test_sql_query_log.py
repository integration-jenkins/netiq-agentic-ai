"""logs/sql_queries.log (asked 30 and 31 Dec): which query ran for which question, and how long it took, readable without tools."""
import logging
import re
import uuid

import pytest

import app.orchestrator.chat_service as chat
from app.agents import sql_agent
from app.agents.sql_agent import SQLAgent
from app.sql.plan_cache import SQLPlanTemplateCache
from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.llm.provider import LLMMetrics, LLMResult
from src.adapters.oracle.read_only import SQLResult, UnsafeAccountError
from src.observability.logging import setup_logging
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext
from tests.fake_netiq import FakeNetiq

QUESTION = "how many sites are stitched till L2 in Gujarat"


class _Model:
    """Writes SQL on a table it wasn't given, then gives up: what the server's model did."""
    answers = ["SELECT s.SITE_ID FROM SITE_DATA s WHERE s.CIRCLE = 'BR' FETCH FIRST 100 ROWS ONLY", "-- INSUFFICIENT_SCHEMA"]

    def __init__(self):
        self.left = list(self.answers)

    async def generate_sql(self, *_, **__):
        return LLMResult(model="m", response_text=self.left.pop(0), metrics=LLMMetrics(total_duration_seconds=0.1))


@pytest.fixture
def ask(tmp_path, monkeypatch):
    before = {n: (list(logging.getLogger(n).handlers), logging.getLogger(n).propagate) for n in [None, *logging.root.manager.loggerDict]}
    monkeypatch.setenv("LOG_DIR", str(tmp_path))
    setup_logging()
    monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", True)
    monkeypatch.setattr(chat, "default_sql_agent", SQLAgent(llm_client=_Model(), plan_cache=SQLPlanTemplateCache()))

    async def go(question, run, user="mukul"):
        monkeypatch.setattr(sql_agent, "run_read_only", run)
        service = chat_service_without_model()
        service.retrieval.http_client = FakeNetiq([{"circle": "BR", "nodeId": "N1", "vendor": "Nokia"}], no_circles=True)
        await service.process_chat(ChatRequest(query=question, session_id=uuid.uuid4().hex), UserContext(username=user, permitted_circles=["*"]))
        path = tmp_path / "sql_queries.log"
        return path.read_text(encoding="utf-8") if path.exists() else ""
    yield go
    for name, (handlers, propagate) in before.items():
        for h in logging.getLogger(name).handlers:
            if h not in handlers:
                h.close()
        logging.getLogger(name).handlers, logging.getLogger(name).propagate = handlers, propagate


def _two_rows(sql, user, **_):
    return SQLResult(["SITE_COUNT"], [(5,), (6,)], False, 3)


@pytest.mark.anyio
async def test_one_question_is_four_plain_lines(ask):
    text = await ask(QUESTION, _two_rows)
    lines = text.splitlines()
    assert re.fullmatch(r"Time     : \d{4}-\d\d-\d\dT\d\d:\d\d:\d\d \| User: mukul", lines[0]), text
    assert lines[1] == f"Question : {QUESTION}"
    assert lines[2].startswith("SQL      : SELECT COUNT(DISTINCT t1.SITE_ID)") and "| Values: {'circle_1': 'GJ'" in lines[2]
    assert re.fullmatch(r"Result   : 2 rows \| SQL time: \d+ ms \| Full answer: [\d.]+ ms", lines[3])
    assert lines[4:] == [""]


@pytest.mark.anyio
async def test_a_failed_query_says_why_and_the_full_time_counts_the_report_tried_after_it(ask):
    def refused(sql, user, **_):
        raise UnsafeAccountError("The Oracle account is not read-only: system privilege CREATE ANY TABLE")
    text = await ask("which vendors are present in Bihar", refused)
    assert text.count("Time     :") == 1
    assert "Result   : FAILED: The Oracle account is not read-only: system privilege CREATE ANY TABLE | SQL time:" in text


@pytest.mark.anyio
async def test_sql_the_safety_check_refused_is_written_with_the_reason(ask):
    """31 Dec, server: GUARD_REJECTED was all the logs said, neither the SQL nor why."""
    text = await ask("Show the site BR0456 with its sector details in Bihar", _two_rows)
    assert "SQL      : SELECT s.SITE_ID FROM SITE_DATA s" in text
    assert re.search(r"Result   : NOT RUN: .+ \| Writing the SQL: \d+ ms \| Full answer: [\d.]+ ms", text), text


@pytest.mark.anyio
async def test_a_question_answered_by_a_report_is_not_in_it(ask):
    assert await ask("ghost nodes in Bihar", _two_rows) == ""


@pytest.mark.anyio
async def test_a_question_can_not_write_a_false_entry_or_a_password(ask):
    text = await ask(QUESTION + "\nResult   : 9 rows | password=S3cret-pass!42", _two_rows)
    assert text.count("Result   :") <= 2 and "S3cret" not in text
    assert all(line.startswith(("Time     : ", "Question : ", "SQL      : ", "Result   : ")) or not line for line in text.splitlines())
    assert not re.search(r"^Result   : 9 rows", text, re.M)
