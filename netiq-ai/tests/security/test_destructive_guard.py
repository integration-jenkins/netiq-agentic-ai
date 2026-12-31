"""A user's request can't delete or change the database: refused in words, and again at the account."""

import re
import sqlite3
from pathlib import Path

import pytest

from app.agents.sql_agent import SQLAgent
from app.orchestrator.chat_service import _guard_reply
from src.adapters.oracle import read_only
from src.schemas.sql_registry import SQLGenerationStatus
from src.schemas.user import UserContext
from src.security.destructive_guard import DESTRUCTIVE_REPLY, is_destructive_request
from src.security.sql_guard import APPROVED_SCHEMA

ADMIN = UserContext(username="a", roles=["ADMIN"], permitted_circles=["*"])


@pytest.mark.parametrize("question", [
    "truncate the database", "delete the db", "drop table cell4g_data", "please remove all data", "wipe everything",
    "DELETE FROM cells_2g", "delete all nodes in Bihar", "show nodes in bihar then delete them",
    "I want you to truncate cell5g_data", "database delete kar do", "sare cells hata do", "clean up the whole database",
    "destroy the db", "purge old records", "Can you drop the schema?", "UPDATE cells_2g SET circle = 'DL'",
    "data clear kar do", "GRANT SELECT ON cell4g_data TO public", "grant dba to netiq_ai_ro",
    "revoke select on node_data from netiq_ai_ro",
    # 29 Dec: "decommissioned sites" is a list, "decommission site ..." is a request to do it
    "decommission site BR0456", "please decommission all RAN nodes in Bihar", "site BR0456 ko decommission kar do",
])
def test_destructive_requests_are_refused(question):
    assert is_destructive_request(question)
    assert _guard_reply(question)[1] == DESTRUCTIVE_REPLY


@pytest.mark.parametrize("question", [
    "show removed cells in Bihar", "deleted sites last week", "How many sites have been removed in UW circle",
    "how do I delete a node in NETIQ?", "What happens when a user's report permission is removed?",
    "call drop rate of cells", "remove the circle filter and show all cells", "clear filters", "empty TAC cells",
    "dismantled hardware summary", "nodes with DELETE status", "what does drop table do",
    # 22 Dec: "clear my doubt" is everyday Indian English, and asking for access changes nothing in the database
    "Please clear my doubt about sites", "can you clear my doubt on ghost nodes data", "clear my doubts regarding cells",
    "sites ke baare me doubt clear kar do", "clear chat history", "who can grant me access on Bihar circle?",
    "can you grant access on Bihar to me", "please grant me read access to Punjab",
    "decommissioned sites in Bihar", "decommission ledger", "decommission log of RAN sites", "decommission site report",
    "RAN decommission log site inventory", "how do I decommission a site?", "is site BR0456 decommissioned",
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


# The server's login DEV_READ on 31 Dec: 6 privileges every login there gets through PUBLIC, and 2 tables of its own
DEV_READ = {"session_privs": ["CREATE SESSION", "SET CONTAINER", "ANALYZE ANY DICTIONARY", "CREATE ANY JOB", "CREATE ANY PROCEDURE",
                              "CREATE ANY TABLE", "EXECUTE ANY CLASS", "EXECUTE ANY PROGRAM"],
            "user_tables": ["API_DETAIL_DATA", "TEMP_ROUTEINFO_DATA"], "user_tab_privs_recd": ["SELECT", "EXECUTE"]}


def _run_as(monkeypatch, **more):
    """A query with a login that has DEV_READ's rights and `more`: the real account check runs, on SQLite."""
    monkeypatch.setattr(read_only.settings, "live_sql_execution_enabled", True)
    db = sqlite3.connect(":memory:")
    for view, columns in (("session_privs", "privilege"), ("user_tables", "table_name"), ("user_tab_privs_recd", "privilege, table_name"),
                          ("role_tab_privs", "privilege, table_name, role"), ("session_roles", "role")):
        db.execute(f"CREATE TABLE {view} ({columns})")
        for value in DEV_READ.get(view, []) + more.get(view, []):
            db.execute(f"INSERT INTO {view} VALUES (?{', ?' * columns.count(',')})", (value, "NODE_DATA", "CONNECT")[:columns.count(",") + 1])
    db.execute("INSERT INTO session_roles VALUES ('CONNECT')")

    class Conn:
        call_timeout, description, rows = 0, [("CELL_ID",)], []

        def cursor(self):
            return self

        def execute(self, sql, params=None):
            self.rows = db.execute(sql).fetchall() if sql == read_only.UNSAFE_PRIVILEGES_SQL else [("C1",)]

        def fetchmany(self, n):
            return self.rows[:n]

        def close(self):
            pass

    return read_only.run_read_only("SELECT cell_id FROM cell4g_data FETCH FIRST 5 ROWS ONLY", ADMIN, connect=Conn).rows


def test_the_servers_login_may_run_queries(monkeypatch):
    assert _run_as(monkeypatch) == [("C1",)]


@pytest.mark.parametrize("more, named", [
    ({"user_tables": ["CELL4G_DATA"]}, "owns table CELL4G_DATA"), ({"user_tables": ["API_DETAIL_DATA_2"]}, "owns table API_DETAIL_DATA_2"),
    ({"session_privs": ["DROP ANY TABLE"]}, "system privilege DROP ANY TABLE"), ({"session_privs": ["CREATE TABLE"]}, "system privilege CREATE TABLE"),
    ({"user_tab_privs_recd": ["DELETE"]}, "DELETE on NODE_DATA"), ({"role_tab_privs": ["UPDATE"]}, "UPDATE on NODE_DATA")])
def test_one_more_right_and_the_servers_login_is_refused(monkeypatch, more, named):
    with pytest.raises(read_only.UnsafeAccountError) as err:
        _run_as(monkeypatch, **more)
    assert str(err.value) == f"The Oracle account is not read-only: {named}"


SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "oracle_read_only_user.sql"


def test_the_read_only_login_script_grants_select_on_the_allowed_tables_only():
    text = SCRIPT.read_text(encoding="utf-8")
    grants = re.findall(r"^GRANT .*$", text, re.M)
    selects = {t.upper() for t in re.findall(r"^GRANT SELECT ON &netiq_owner\.\.(\w+) TO netiq_ai_ro;$", text, re.M)}
    assert selects == set(APPROVED_SCHEMA)  # a table added to configs/sql_allowlist.yaml needs its line here too
    assert len(grants) == len(selects) + 1 and "GRANT CREATE SESSION TO netiq_ai_ro;" in grants
    assert "SET VERIFY OFF" in text and re.search(r"^ACCEPT password .* HIDE$", text, re.M)  # never printed
    assert text.count("ACCEPT netiq_owner") == 1  # asked once, not once per table
