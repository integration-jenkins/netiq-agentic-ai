"""Row 5.5 safety check: every SQL the SQL Agent writes is checked before it can run.

The tables are the made-up placeholder list in configs/sql_allowlist.yaml until the approved
table list (row 5.3) arrives.
"""
import pytest

from src.schemas.user import UserContext
from src.security import sql_guard
from src.security.circle_access import UnauthorizedCircleError
from src.security.sql_guard import OracleSQLGuard, SQLSecurityError, load_approved_schema
from src.settings.loader import load_limits_config


@pytest.fixture(autouse=True)
def _synthetic_sql_guard_fixture(monkeypatch):
    synthetic = {
        "RAN_CELLS": {"CELL_ID", "CELL_NAME", "CIRCLE", "OPERATIONAL_STATUS", "SITE_ID", "TECH_TYPE", "LAST_DOWN_TIMESTAMP"},
        "MW_NODES": {"NODE_ID", "NODE_NAME", "CIRCLE", "IP_ADDRESS", "VENDOR", "OPERATIONAL_STATUS"},
    }
    for k, v in synthetic.items():
        monkeypatch.setitem(sql_guard.APPROVED_SCHEMA, k, v)

BIHAR = UserContext(username="bihar_analyst", roles=["analyst"], permitted_circles=["BR"])
ADMIN = UserContext(username="netiq_admin", roles=["admin"], permitted_circles=["BR"], is_admin=True)
ALL_CIRCLES = UserContext(username="pan_india", roles=["analyst"], permitted_circles=["*"])
CAP = load_limits_config()["sql"]["max_rows"]


def check(sql, user=BIHAR, **kw):
    return OracleSQLGuard.validate_query(sql, user=user, **kw)


# Circle filter: a circle login only ever sees its own circles.

def test_a_circle_user_must_filter_on_their_circle():
    with pytest.raises(SQLSecurityError, match="circle filter"):
        check("SELECT cell_id FROM ran_cells FETCH FIRST 10 ROWS ONLY")


def test_a_circle_filter_inside_an_or_does_not_count():
    with pytest.raises(SQLSecurityError, match="circle filter"):
        check("SELECT cell_id FROM ran_cells WHERE circle = 'BR' OR cell_id = 'C1' FETCH FIRST 10 ROWS ONLY")


@pytest.mark.parametrize("where", ["circle = 'KK'", "circle IN ('BR', 'KK')", "circle = 'karnataka'"])
def test_any_circle_outside_the_login_is_refused(where):
    with pytest.raises(UnauthorizedCircleError):
        check(f"SELECT cell_id FROM ran_cells WHERE {where} FETCH FIRST 10 ROWS ONLY")


def test_a_circle_in_a_subquery_is_checked_too():
    with pytest.raises(UnauthorizedCircleError):
        check("SELECT cell_id FROM ran_cells WHERE circle = 'BR' AND site_id IN "
              "(SELECT site_id FROM ran_cells WHERE circle = 'KK') FETCH FIRST 10 ROWS ONLY")


@pytest.mark.parametrize("where", ["circle = 'BR'", "circle IN ('BR')", "r.circle = 'BIHAR'", "(r.circle = 'BR')"])
def test_a_filter_on_the_users_own_circle_passes(where):
    assert check(f"SELECT r.cell_id FROM ran_cells r WHERE {where} AND r.operational_status = 'DOWN' "
                 "FETCH FIRST 10 ROWS ONLY")


@pytest.mark.parametrize("user", [ADMIN, ALL_CIRCLES])
def test_admins_and_all_circle_logins_need_no_circle_filter(user):
    assert check("SELECT cell_id FROM ran_cells FETCH FIRST 10 ROWS ONLY", user=user)


def test_a_query_with_no_user_is_refused():
    with pytest.raises(SQLSecurityError, match="no user"):
        OracleSQLGuard.validate_query("SELECT cell_id FROM ran_cells WHERE circle = 'BR' FETCH FIRST 10 ROWS ONLY")


# Nothing that locks rows, calls packages or reaches another database.

def test_for_update_is_refused():
    with pytest.raises(SQLSecurityError, match="FOR UPDATE"):
        check("SELECT cell_id FROM ran_cells WHERE circle = 'BR' FETCH FIRST 10 ROWS ONLY FOR UPDATE")


@pytest.mark.parametrize("call", [
    "DBMS_LOCK.SLEEP(10)", "UTL_HTTP.REQUEST('http://example.com')", "my_func(cell_id)", "SYS.DBMS_X.TRUNC(cell_id)",
])
def test_package_and_unknown_function_calls_are_refused(call):
    with pytest.raises(SQLSecurityError, match="function"):
        check(f"SELECT {call} FROM ran_cells WHERE circle = 'BR' FETCH FIRST 10 ROWS ONLY")


def test_common_oracle_functions_pass():
    assert check("SELECT COUNT(*), NVL(cell_name, '-'), TO_CHAR(last_down_timestamp, 'YYYY-MM-DD'), "
                 "TRUNC(last_down_timestamp), UPPER(tech_type) FROM ran_cells WHERE circle = 'BR' "
                 "FETCH FIRST 10 ROWS ONLY")


def test_a_database_link_is_refused():
    with pytest.raises(SQLSecurityError, match="not in the approved"):
        check("SELECT cell_id FROM ran_cells@other_db WHERE circle = 'BR' FETCH FIRST 10 ROWS ONLY")


# Row limit: read from the query itself, never from a word in the text.

def test_the_word_fetch_inside_a_value_is_not_a_row_limit():
    with pytest.raises(SQLSecurityError, match="row limit"):
        check("SELECT cell_id FROM ran_cells WHERE circle = 'BR' AND cell_name = 'FETCH'")


def test_a_percent_limit_is_not_a_row_limit():
    with pytest.raises(SQLSecurityError, match="row limit"):
        check("SELECT cell_id FROM ran_cells WHERE circle = 'BR' FETCH FIRST 10 PERCENT ROWS ONLY")


def test_rownum_inside_an_or_is_not_a_row_limit():
    with pytest.raises(SQLSecurityError, match="row limit"):
        check("SELECT cell_id FROM ran_cells WHERE circle = 'BR' AND (ROWNUM <= 10 OR cell_id = 'C1')")


@pytest.mark.parametrize("limit", [
    "AND ROWNUM <= 20", "AND ROWNUM < 21", "FETCH FIRST 20 ROWS ONLY", "FETCH NEXT 20 ROWS ONLY",
    "OFFSET 40 ROWS FETCH NEXT 20 ROWS ONLY",
])
def test_rownum_and_fetch_limits_pass(limit):
    assert check(f"SELECT cell_id FROM ran_cells WHERE circle = 'BR' {limit}")


@pytest.mark.parametrize("limit", [f"FETCH FIRST {CAP + 1} ROWS ONLY", f"AND ROWNUM <= {CAP + 1}"])
def test_a_limit_over_the_cap_is_refused(limit):
    with pytest.raises(SQLSecurityError, match=f"exceeds permitted limit of {CAP}"):
        check(f"SELECT cell_id FROM ran_cells WHERE circle = 'BR' {limit}")


def test_the_approved_list_comes_from_the_config_file(tmp_path):
    f = tmp_path / "sql_allowlist.yaml"
    f.write_text("tables:\n  site_master: [site_id, circle]\n", encoding="utf-8")
    assert load_approved_schema(f) == {"SITE_MASTER": {"SITE_ID", "CIRCLE"}}


@pytest.mark.parametrize("sql", [
    "SELECT (SELECT MAX(cell_name) FROM ran_cells) AS top_name FROM ran_cells WHERE circle = 'BR' "
    "FETCH FIRST 10 ROWS ONLY",
    "SELECT cell_id FROM ran_cells WHERE circle = 'BR' AND site_id IN (SELECT node_id FROM mw_nodes) "
    "FETCH FIRST 10 ROWS ONLY",
    # the inner filter is on the outer table, so mw_nodes is still read for every circle
    "SELECT r.cell_id FROM ran_cells r WHERE r.circle = 'BR' AND EXISTS "
    "(SELECT 1 FROM mw_nodes m WHERE r.circle = 'BR') FETCH FIRST 10 ROWS ONLY",
])
def test_a_subquery_must_filter_on_the_users_circle_too(sql):
    with pytest.raises(SQLSecurityError, match="circle filter"):
        check(sql)


def test_a_subquery_with_its_own_circle_filter_passes():
    assert check("SELECT cell_id FROM ran_cells WHERE circle = 'BR' AND site_id IN "
                 "(SELECT node_id FROM mw_nodes WHERE circle = 'BR') FETCH FIRST 10 ROWS ONLY")


def test_a_table_in_another_schema_is_refused():
    with pytest.raises(SQLSecurityError, match="not in the approved"):
        check("SELECT cell_id FROM sys.ran_cells WHERE circle = 'BR' FETCH FIRST 10 ROWS ONLY")


def test_a_table_listed_with_its_schema_passes(monkeypatch):
    monkeypatch.setitem(sql_guard.APPROVED_SCHEMA, "NETIQ.SITE_MASTER", {"SITE_ID", "CIRCLE"})
    assert check("SELECT site_id FROM netiq.site_master WHERE circle = 'BR' FETCH FIRST 10 ROWS ONLY")


def test_every_joined_table_needs_its_own_circle_filter():
    join = "SELECT r.cell_id, m.node_name FROM ran_cells r JOIN mw_nodes m ON r.site_id = m.node_id WHERE r.circle = 'BR'"
    with pytest.raises(SQLSecurityError, match="circle filter"):
        check(f"{join} FETCH FIRST 10 ROWS ONLY")
    assert check(f"{join} AND m.circle = 'BR' FETCH FIRST 10 ROWS ONLY")
