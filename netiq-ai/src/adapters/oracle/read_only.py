"""Read-only Oracle query execution adapter.

Every query is checked by the SQL guard first (with its bind values: the SQL Agent puts the user's circles in binds
such as :circle_1), then runs only when LIVE_SQL_EXECUTION_ENABLED is on, with those same binds:
in a read-only transaction, with a time limit and a row limit (configs/limits.yaml, sql:).
Every query, run or refused, is written to the audit log (logs/audit.log) with who asked, the SQL and how
long it took. blocked_reply() turns an error into the plain reply the user sees; the details stay in the log.
"""

import time
from dataclasses import dataclass
from typing import Any, Callable

from src.adapters.oracle.connection import connect as oracle_connect
from src.observability.audit import audit_log
from src.schemas.user import UserContext
from src.security.circle_access import UnauthorizedCircleError
from src.security.sql_guard import OracleSQLGuard, SQLSecurityError
from src.settings.env import settings
from src.settings.loader import load_limits_config


class LiveSQLDisabledError(Exception):
    """Raised when a query would run on Oracle while LIVE_SQL_EXECUTION_ENABLED is off."""


class UnsafeAccountError(Exception):
    """Raised when the Oracle account could delete or change data, so no query is run with it."""


# Anything this returns lets the account write. SET TRANSACTION READ ONLY does not stop DROP or TRUNCATE (DDL commits
# first), and a table's owner can always drop it, so the account itself has to be unable to.
# Accepted for the server's login DEV_READ (31 Dec): the 6 privileges from ANALYZE ANY DICTIONARY on, which PUBLIC gives every login
# there, and its own 2 tables. For these only the SQL guard stands in the way: it lets nothing but a SELECT on approved tables pass.
UNSAFE_PRIVILEGES_SQL = """
SELECT 'system privilege ' || privilege FROM session_privs WHERE privilege NOT IN
  ('CREATE SESSION', 'ALTER SESSION', 'SET CONTAINER', 'SELECT ANY TABLE', 'READ ANY TABLE', 'SELECT ANY DICTIONARY',
   'ANALYZE ANY DICTIONARY', 'CREATE ANY JOB', 'CREATE ANY PROCEDURE', 'CREATE ANY TABLE', 'EXECUTE ANY CLASS',
   'EXECUTE ANY PROGRAM')
UNION ALL SELECT 'owns table ' || table_name FROM user_tables
  WHERE table_name NOT IN ('API_DETAIL_DATA', 'TEMP_ROUTEINFO_DATA')
UNION ALL SELECT privilege || ' on ' || table_name FROM user_tab_privs_recd
  WHERE privilege IN ('INSERT', 'UPDATE', 'DELETE', 'ALTER', 'INDEX', 'REFERENCES')
UNION ALL SELECT privilege || ' on ' || table_name FROM role_tab_privs
  WHERE privilege IN ('INSERT', 'UPDATE', 'DELETE', 'ALTER', 'INDEX', 'REFERENCES')
  AND role IN (SELECT role FROM session_roles)
"""


@dataclass(frozen=True)
class SQLResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool  # Oracle had more rows than the row limit
    elapsed_ms: int


def _ms(t0: float) -> int:
    return int((time.perf_counter() - t0) * 1000)


def run_read_only(
    sql: str,
    user: UserContext,
    *,
    max_rows: int | None = None,
    binds: dict[str, Any] | None = None,
    connect: Callable[[], Any] = oracle_connect,
    timing_out: dict[str, float] | None = None,
) -> SQLResult:
    """Check `sql`, then run it on Oracle read-only. Raises SQLSecurityError or
    UnauthorizedCircleError for an unsafe query, LiveSQLDisabledError while live SQL is off."""
    t0 = time.perf_counter()
    who = {"user": user.username, "circles": list(user.permitted_circles), "sql": sql, "binds": dict(binds or {})}
    try:
        safe_sql = OracleSQLGuard.validate_query(sql, user=user, max_rows=max_rows, bind_params=binds)
    except (SQLSecurityError, UnauthorizedCircleError) as err:
        audit_log.warning("sql_blocked", extra={**who, "reason": str(err), "elapsed_ms": _ms(t0)})
        raise
    if not settings.live_sql_execution_enabled:
        audit_log.info("sql_not_run", extra={**who, "sql": safe_sql, "reason": "LIVE_SQL_EXECUTION_ENABLED is off"})
        raise LiveSQLDisabledError("Live SQL is switched off (LIVE_SQL_EXECUTION_ENABLED=false).")

    limits = load_limits_config()["sql"]
    cap = min(max_rows or limits["max_rows"], limits["max_rows"])
    t_conn = time.perf_counter()
    conn = connect()
    conn_ms = (time.perf_counter() - t_conn) * 1000
    try:
        conn.call_timeout = int(limits["timeout_seconds"] * 1000)  # milliseconds, per call to the database
        cursor = conn.cursor()
        t_priv = time.perf_counter()
        cursor.execute("SET TRANSACTION READ ONLY")  # refuses INSERT / UPDATE / DELETE, not DDL
        cursor.execute(UNSAFE_PRIVILEGES_SQL)
        unsafe = [r[0] for r in cursor.fetchmany(5)]
        priv_ms = (time.perf_counter() - t_priv) * 1000
        if unsafe:
            raise UnsafeAccountError(f"The Oracle account is not read-only: {'; '.join(unsafe)}")
        t_exec = time.perf_counter()
        cursor.execute(safe_sql, binds or {})  # values only as binds: never pasted into the SQL text
        exec_ms = (time.perf_counter() - t_exec) * 1000
        t_fetch = time.perf_counter()
        columns = [d[0] for d in cursor.description]
        rows = cursor.fetchmany(cap + 1)
        fetch_ms = (time.perf_counter() - t_fetch) * 1000
        if timing_out is not None:
            timing_out.update({
                "oracle_connect_ms": round(conn_ms, 3),
                "privilege_check_ms": round(priv_ms, 3),
                "sql_execution_ms": round(exec_ms, 3),
                "result_fetch_ms": round(fetch_ms, 3),
            })
    except Exception as err:
        audit_log.warning("sql_failed", extra={**who, "error_type": type(err).__name__, "error": str(err),
                                               "elapsed_ms": _ms(t0)})
        raise
    finally:
        try:
            if hasattr(conn, "rollback"):
                conn.rollback()
        finally:
            conn.close()  # closing ends the transaction; nothing is ever committed

    elapsed_ms = _ms(t0)
    result = SQLResult(columns, [tuple(r) for r in rows[:cap]], len(rows) > cap, elapsed_ms)
    audit_log.info("sql_run", extra={**who, "sql": safe_sql, "rows": len(result.rows),
                                     "truncated": result.truncated, "elapsed_ms": elapsed_ms})
    return result


def blocked_reply(err: Exception, user: UserContext) -> str:
    """The plain reply the user sees when their question's SQL didn't run. No SQL or database codes in it."""
    if isinstance(err, UnauthorizedCircleError):
        return f"I can't show that: it asks for data outside your circles ({', '.join(user.permitted_circles)})."
    if isinstance(err, SQLSecurityError):
        return "I couldn't answer that safely from the database, so I didn't run it. Please ask it another way."
    if isinstance(err, LiveSQLDisabledError):
        return "Answers straight from the database are switched off for now. Please ask the NETIQ team if you need them."
    if isinstance(err, UnsafeAccountError):
        return "The database login isn't read-only, so I didn't run anything. Please ask the NETIQ team to fix it."
    if any(code in str(err) for code in ("DPY-4024", "DPI-1067")):  # oracledb's call timeout
        return "The database took too long to answer. Please narrow the question, for example to one circle."
    return "I couldn't get the data from the database right now. Please try again in a few minutes."
