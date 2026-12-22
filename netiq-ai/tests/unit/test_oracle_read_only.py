"""Row 5.5 read-only run: a checked query runs on Oracle read-only, with a time limit and a row limit,
and every run is written to the audit log.

A small fake connection stands in for Oracle: no database is needed to run these tests.
"""
import logging

import pytest

from src.adapters.oracle import read_only
from src.adapters.oracle.read_only import LiveSQLDisabledError, blocked_reply, run_read_only
from src.schemas.user import UserContext
from src.security.circle_access import UnauthorizedCircleError
from src.security.sql_guard import SQLSecurityError
from src.settings.loader import load_limits_config

BIHAR = UserContext(username="bihar_analyst", roles=["analyst"], permitted_circles=["BR"])
SAFE = "SELECT cell_id, cell_name FROM cell4g_data WHERE circle = 'BR' FETCH FIRST 10 ROWS ONLY"


class FakeCursor:
    def __init__(self, conn):
        self.conn, self.description = conn, None

    def execute(self, sql, params=None):
        if sql == read_only.UNSAFE_PRIVILEGES_SQL:  # the account check: nothing unsafe unless the test says so
            self.checking = True
            return
        self.checking = False
        self.conn.executed.append(sql)
        self.conn.params.append(params)
        if self.conn.fail:
            raise RuntimeError("ORA-00942: table or view does not exist")
        self.description = [("CELL_ID",), ("CELL_NAME",)]

    def fetchmany(self, n):
        if self.checking:
            return getattr(self.conn, "unsafe", [])
        return self.conn.rows[:n]


class FakeConnection:
    def __init__(self, rows=(), fail=False):
        self.rows, self.fail, self.executed, self.call_timeout, self.closed = list(rows), fail, [], 0, False
        self.params = []

    def cursor(self):
        return FakeCursor(self)

    def close(self):
        self.closed = True


def no_connection():
    raise AssertionError("Oracle must not be reached")


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(read_only.settings, "live_sql_execution_enabled", True)


@pytest.fixture
def audit():
    records = []

    class Keep(logging.Handler):
        def emit(self, record):
            records.append(record)

    log, handler = logging.getLogger("netiq.audit"), Keep(logging.INFO)
    old_level = log.level
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    yield records
    log.removeHandler(handler)
    log.setLevel(old_level)


def test_a_safe_query_runs_read_only_with_a_time_limit(live):
    conn = FakeConnection(rows=[("C1", "Cell one")])
    result = run_read_only(SAFE, BIHAR, connect=lambda: conn)
    assert conn.executed[0] == "SET TRANSACTION READ ONLY"
    assert conn.executed[1].upper().startswith("SELECT CELL_ID")
    assert conn.call_timeout == load_limits_config()["sql"]["timeout_seconds"] * 1000
    assert result.columns == ["CELL_ID", "CELL_NAME"] and result.rows == [("C1", "Cell one")]
    assert not result.truncated and conn.closed


def test_never_more_rows_than_asked_for(live):
    conn = FakeConnection(rows=[(f"C{i}", "x") for i in range(30)])
    result = run_read_only(SAFE, BIHAR, max_rows=10, connect=lambda: conn)
    assert len(result.rows) == 10 and result.truncated


def test_an_unsafe_query_never_reaches_oracle(live, audit):
    with pytest.raises(SQLSecurityError):
        run_read_only("DELETE FROM cell4g_data WHERE circle = 'BR'", BIHAR, connect=no_connection)
    assert audit[-1].msg == "sql_blocked" and audit[-1].user == "bihar_analyst"


def test_nothing_runs_while_live_sql_is_switched_off(monkeypatch):
    monkeypatch.setattr(read_only.settings, "live_sql_execution_enabled", False)
    with pytest.raises(LiveSQLDisabledError):
        run_read_only(SAFE, BIHAR, connect=no_connection)


def test_every_run_is_written_to_the_audit_log(live, audit):
    run_read_only(SAFE, BIHAR, connect=lambda: FakeConnection(rows=[("C1", "x")]))
    rec = audit[-1]
    assert rec.msg == "sql_run" and rec.user == "bihar_analyst" and rec.rows == 1
    assert "CELL4G_DATA" in rec.sql.upper() and rec.elapsed_ms >= 0


def test_the_connection_is_closed_and_logged_when_oracle_fails(live, audit):
    conn = FakeConnection(fail=True)
    with pytest.raises(RuntimeError):
        run_read_only(SAFE, BIHAR, connect=lambda: conn)
    assert conn.closed and audit[-1].msg == "sql_failed"


def test_a_query_is_logged_even_while_live_sql_is_switched_off(monkeypatch, audit):
    monkeypatch.setattr(read_only.settings, "live_sql_execution_enabled", False)
    with pytest.raises(LiveSQLDisabledError):
        run_read_only(SAFE, BIHAR, connect=no_connection)
    assert audit[-1].msg == "sql_not_run" and audit[-1].user == "bihar_analyst"


def test_blocked_and_failed_queries_log_how_long_they_took(live, audit):
    with pytest.raises(SQLSecurityError):
        run_read_only("DROP TABLE cell4g_data", BIHAR, connect=no_connection)
    with pytest.raises(RuntimeError):
        run_read_only(SAFE, BIHAR, connect=lambda: FakeConnection(fail=True))
    assert [r.msg for r in audit[-2:]] == ["sql_blocked", "sql_failed"]
    assert all(r.elapsed_ms >= 0 for r in audit[-2:])


@pytest.mark.parametrize("err, words", [
    (UnauthorizedCircleError("Access denied: Query targets unauthorized circle 'KK'."), "outside your circles (BR)"),
    (SQLSecurityError("Access denied: Column 'X' does not exist in approved schema."), "didn't run it"),
    (LiveSQLDisabledError("Live SQL is switched off."), "switched off"),
    (RuntimeError("DPY-4024: call timeout of 30000 ms exceeded"), "took too long"),
    (RuntimeError("ORA-00942: table or view does not exist"), "couldn't get"),
])
def test_the_user_gets_a_plain_reply_saying_why(err, words):
    reply = blocked_reply(err, BIHAR)
    assert words in reply
    assert "SELECT" not in reply and "ORA-" not in reply and "DPY-" not in reply and "Column" not in reply


def test_the_sql_agents_bind_values_are_checked_and_sent_to_oracle(monkeypatch):
    """The SQL Agent writes the user's circle as a bind (:circle_1): the guard checks it and Oracle gets it."""
    monkeypatch.setattr(read_only.settings, "live_sql_execution_enabled", True)
    conn = FakeConnection(rows=[("C1", "x")])
    sql = "SELECT cell_id, cell_name FROM cell4g_data WHERE circle = :circle_1 FETCH FIRST 10 ROWS ONLY"
    result = run_read_only(sql, BIHAR, binds={"circle_1": "BR"}, connect=lambda: conn)
    assert result.rows == [("C1", "x")] and conn.params[1] == {"circle_1": "BR"}


def test_a_bind_for_another_circle_is_refused_before_connecting(monkeypatch):
    monkeypatch.setattr(read_only.settings, "live_sql_execution_enabled", True)
    sql = "SELECT cell_id FROM cell4g_data WHERE circle = :circle_1 FETCH FIRST 10 ROWS ONLY"
    with pytest.raises(UnauthorizedCircleError):
        run_read_only(sql, BIHAR, binds={"circle_1": "DL"}, connect=no_connection)


def _fake_oracle(monkeypatch, schema):
    import sys
    from types import SimpleNamespace

    from pydantic import SecretStr

    from src.adapters.oracle import connection
    conn = SimpleNamespace(current_schema=None)
    monkeypatch.setitem(sys.modules, "oracledb", SimpleNamespace(defaults=SimpleNamespace(), connect=lambda **_: conn))
    for name, value in (("oracle_user", "ro"), ("oracle_password", SecretStr("x")), ("oracle_dsn", "h:1521/p"),
                        ("oracle_schema", schema)):
        monkeypatch.setattr(connection.settings, name, value)
    return connection.connect()


def test_oracle_schema_is_where_table_names_are_read_from(monkeypatch):
    assert _fake_oracle(monkeypatch, "NETIQ_DEV_1").current_schema == "NETIQ_DEV_1"


def test_no_oracle_schema_keeps_the_users_own(monkeypatch):
    assert _fake_oracle(monkeypatch, None).current_schema is None


@pytest.mark.parametrize("bad", ["NETIQ; DROP TABLE X", "1NETIQ", "NETIQ DEV", "'NETIQ'"])
def test_oracle_schema_takes_a_plain_name_only(bad):
    from pydantic import ValidationError

    from src.settings.env import Settings
    with pytest.raises(ValidationError):
        Settings(ORACLE_SCHEMA=bad)
