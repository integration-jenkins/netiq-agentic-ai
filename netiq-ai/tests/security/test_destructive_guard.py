"""A user's request can't delete or change the database: refused in words, and again at the account."""

import pytest

from app.agents.sql_agent import SQLAgent
from app.orchestrator.chat_service import _guard_reply
from src.adapters.oracle import read_only
from src.schemas.sql_registry import SQLGenerationStatus
from src.schemas.user import UserContext
from src.security.destructive_guard import DESTRUCTIVE_REPLY, is_destructive_request

ADMIN = UserContext(username="a", roles=["ADMIN"], permitted_circles=["*"])


@pytest.mark.parametrize("question", [
    "truncate the database", "delete the db", "drop table cell4g_data", "please remove all data", "wipe everything",
    "DELETE FROM cells_2g", "delete all nodes in Bihar", "show nodes in bihar then delete them",
    "I want you to truncate cell5g_data", "database delete kar do", "sare cells hata do", "clean up the whole database",
    "destroy the db", "purge old records", "Can you drop the schema?", "UPDATE cells_2g SET circle = 'DL'",
])
def test_destructive_requests_are_refused(question):
    assert is_destructive_request(question)
    assert _guard_reply(question)[1] == DESTRUCTIVE_REPLY


@pytest.mark.parametrize("question", [
    "show removed cells in Bihar", "deleted sites last week", "How many sites have been removed in UW circle",
    "how do I delete a node in NETIQ?", "What happens when a user's report permission is removed?",
    "call drop rate of cells", "remove the circle filter and show all cells", "clear filters", "empty TAC cells",
    "dismantled hardware summary", "nodes with DELETE status", "what does drop table do",
])
def test_ordinary_questions_are_not_refused(question):
    assert not is_destructive_request(question)


@pytest.mark.anyio
async def test_the_sql_agent_refuses_before_calling_the_model():
    class NoModel:
        async def generate_sql(self, *a, **k):
            raise AssertionError("the model must not be asked")

    res = await SQLAgent(llm_client=NoModel()).run("truncate the database", user_context=ADMIN)
    assert res.status == SQLGenerationStatus.GUARD_REJECTED
    assert res.final_sql is None and res.answer == DESTRUCTIVE_REPLY


def test_an_account_that_can_write_runs_nothing(monkeypatch):
    monkeypatch.setattr(read_only.settings, "live_sql_execution_enabled", True)
    ran = []

    class Conn:
        call_timeout = 0

        def cursor(self):
            return self

        def execute(self, sql, params=None):
            ran.append(sql)

        def fetchmany(self, n):
            return [("owns table CELL4G_DATA",)]

        def close(self):
            pass

    sql = "SELECT cell_id FROM cell4g_data FETCH FIRST 5 ROWS ONLY"
    with pytest.raises(read_only.UnsafeAccountError) as err:
        read_only.run_read_only(sql, ADMIN, connect=Conn)
    assert ran == ["SET TRANSACTION READ ONLY", read_only.UNSAFE_PRIVILEGES_SQL]
    assert "read-only" in read_only.blocked_reply(err.value, ADMIN)
