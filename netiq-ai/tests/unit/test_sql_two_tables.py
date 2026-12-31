"""Two questions the SQL Agent couldn't write (31 Dec, server): it gave the model one table where the answer needs two.

"Which sites in Bihar have both MW and UBR links" and "vendor wise count of sites stitched till L2 in Bihar" are now written by
the rules. The SQL runs here on a small SQLite database with the same tables, so the numbers are checked, not only the words.
"""
import sqlite3

import pytest
import sqlglot

from app.agents.sql_agent import SQLAgent
from app.sql import both_types
from app.sql.plan_cache import SQLPlanTemplateCache
from src.adapters.oracle.read_only import UNSAFE_PRIVILEGES_SQL
from src.schemas.sql_registry import SQLGenerationStatus
from src.schemas.user import UserContext
from src.settings.env import settings

PAN = UserContext(username="pan", permitted_circles=["*"])
BIHAR = UserContext(username="br", permitted_circles=["BR"])
LINKS = [  # id, circle, link, category, node 1, node 2, status
    (1, "BR", "L1", "MW", 11, 12, None), (2, "BR", "L2", "UBR", 13, 14, None),  # S1 has L1 as node 1 and L2 as node 2
    (3, "BR", "L3", "MW", 15, 16, None), (4, "BR", "L4", "UBR", 17, 18, "DELETE"),  # S3's UBR link was deleted
    (5, "BR", "L1", "MW", 11, 12, None),  # the same link stored twice
    (6, "PB", "L6", "MW", 21, 22, None), (7, "PB", "L7", "UBR", 23, 24, None)]
MW_NODES = [  # id, circle, node, site, category, status
    (11, "BR", "A", "S1", "MW", None), (12, "BR", "B", "S2", "MW", None), (13, "BR", "C", "S4", "UBR", None), (14, "BR", "D", "S1", "UBR", None),
    (15, "BR", "E", "S3", "MW", None), (16, "BR", "F", "S5", "MW", None), (17, "BR", "G", "S3", "UBR", None), (18, "BR", "H", "S6", "UBR", None),
    (21, "PB", "I", "P1", "MW", None), (22, "PB", "J", "P2", "MW", None), (23, "PB", "K", "P1", "UBR", None), (24, "PB", "L", "P2", "UBR", None)]
STITCHED = [  # id, circle, site, node, tech, status, error
    (1, "BR", "S1", "N1", "4G", "Stitched till L2", "MISSING_AGW"), (2, "BR", "S1", "N1", "5G", "Stitched till L2", "MISSING_AGW"),
    (3, "BR", "S2", "N2", "4G", "Stitched till L2", "MISSING_CORE"), (4, "BR", "S3", "N3", "4G", "Unstitched", "NO_TX_NODE"),
    (5, "BR", "S4", "N9", "4G", "Stitched till L2", "MISSING_AGW"),  # its node is in no node list
    (6, "PB", "P1", "N1", "4G", "Stitched till L2", "MISSING_AGW")]
RAN_NODES = [  # circle, node, vendor, status
    ("BR", "N1", "Nokia", None), ("BR", "N1", "Nokia", None),  # NETIQ holds some nodes twice
    ("BR", "N2", "Samsung", None), ("BR", "N3", "Nokia", None), ("PB", "N1", "ZTE", None)]


class _NoModel:
    async def generate_sql(self, *_, **__):
        raise AssertionError("the model was asked")


class _Oracle:
    """The tables in SQLite, behind the few calls the agent makes of an Oracle connection."""

    def __init__(self):
        self.db, self.description, self.sql, self.rows = sqlite3.connect(":memory:", check_same_thread=False), None, None, []
        for table, columns, rows in (
                ("TR_LINK_MW_DATA", "ID, CIRCLE, LINK_ID, NODE_CATEGORY, NODE1_DATA, NODE2_DATA, STATUS", LINKS),
                ("NODE_MW_DATA", "ID, CIRCLE, NODE_ID, SITE_ID, NODE_CATEGORY, STATUS", MW_NODES),
                ("STITCHING_LINEAR_DATA", "ID, CIRCLE, SITE_ID, RAN_NODE_ID, TECHNOLOGY, STITCHING_STATUS, ERROR_CATEGORY, ERROR_REMARK, "
                                          "LAST_VERIFIED_SITE, AVAILABLE_PATH", [(*r, None, None, None) for r in STITCHED]),
                ("NODE_DATA", "CIRCLE, NODE_ID, VENDOR, STATUS", RAN_NODES)):
            self.db.execute(f"CREATE TABLE {table} ({columns})")
            self.db.executemany(f"INSERT INTO {table} VALUES ({', '.join('?' * len(rows[0]))})", rows)

    def cursor(self):
        return self

    def execute(self, sql, binds=None):
        if sql in (UNSAFE_PRIVILEGES_SQL, "SET TRANSACTION READ ONLY"):
            self.rows = []
            return
        self.sql = sql
        found = self.db.execute(sqlglot.transpile(sql, read="oracle", write="sqlite")[0], binds or {})
        self.description, self.rows = found.description, found.fetchall()

    def fetchmany(self, n):
        return self.rows[:n]

    def rollback(self): ...

    def close(self): ...


async def _ask(question, user=PAN):
    oracle = _Oracle()
    res = await SQLAgent(llm_client=_NoModel(), plan_cache=SQLPlanTemplateCache()).run(question, user_context=user, connect=lambda: oracle)
    assert res.execution_status == "EXECUTED", res.validation_error or res.answer
    return res


@pytest.fixture(autouse=True)
def _live(monkeypatch):
    monkeypatch.setattr(settings, "live_sql_execution_enabled", True)


@pytest.mark.anyio
@pytest.mark.parametrize("question, rows", [
    ("which sites in Bihar have both MW and UBR links", [["BR", "S1", 1, 1]]),
    ("show sites with both microwave and UBR links in Bihar", [["BR", "S1", 1, 1]]),
    ("list the sites having both UBR and MW hops in Bihar", [["BR", "S1", 1, 1]]),
    ("Bihar me MW aur UBR dono links wale sites", [["BR", "S1", 1, 1]]),
    ("sites with both MW and UBR links", [["BR", "S1", 1, 1], ["PB", "P1", 1, 1], ["PB", "P2", 1, 1]]),
    ("how many sites in Bihar have both MW and UBR links", [[1]]),
    ("how many sites have both MW and UBR links", [[3]]),
    ("which sites in Bihar have both MW and UBR nodes", [["BR", "S1", 1, 1], ["BR", "S3", 1, 1]]),  # S3's UBR node has no link left
])
async def test_sites_with_both_mw_and_ubr(question, rows):
    assert (await _ask(question)).rows == rows


@pytest.mark.anyio
async def test_both_keeps_to_the_users_own_circles():
    assert (await _ask("which sites have both MW and UBR links", BIHAR)).rows == [["BR", "S1", 1, 1]]
    assert (await _ask("how many sites have both MW and UBR links", BIHAR)).rows == [[1]]


@pytest.mark.anyio
@pytest.mark.parametrize("question, rows", [
    ("vendor wise count of sites stitched till L2 in Bihar", [["Nokia", 1], ["Samsung", 1]]),
    ("how many Nokia sites are stitched till L2 in Bihar", [[1]]),  # one site in two technologies, its node stored twice
    ("error category wise count of Nokia sites in Bihar", [["MISSING_AGW", 1], ["NO_TX_NODE", 1]]),
    ("error category wise count of Nokia in Bihar", [["MISSING_AGW", 2], ["NO_TX_NODE", 1]]),  # rows of the result, not twice
    ("vendor wise count of sites stitched till L2", [["Nokia", 1], ["Samsung", 1], ["ZTE", 1]]),  # N1 of Punjab is another node
    ("how many Nokia and Samsung sites are stitched till L2 in Bihar", [["Nokia", 1], ["Samsung", 1]]),
])
async def test_the_vendor_of_a_stitched_site_comes_from_its_node(question, rows):
    res = await _ask(question)
    assert sorted(res.rows) == rows, res.final_sql
    assert "vendor isn't known are left out" in res.answer  # S4: its node is in no node list


@pytest.mark.anyio
async def test_a_list_shows_each_stitched_node_once_with_its_vendor():
    res = await _ask("Nokia sites stitched till L2 in Bihar")
    assert [(r[1], r[3]) for r in res.rows] == [("S1", "4G"), ("S1", "5G")]
    res = await _ask("unstitched sites with error category and vendor in Bihar")
    assert res.columns[-2:] == ["ERROR_CATEGORY", "VENDOR"] and [r[-2:] for r in res.rows] == [["NO_TX_NODE", "Nokia"]]


@pytest.mark.anyio
async def test_a_question_without_a_vendor_reads_one_table_as_before():
    res = await _ask("how many sites are stitched till L2 in Bihar")
    assert res.rows == [[3]] and "JOIN" not in res.final_sql and "vendor" not in res.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", [
    "which outdoor sites in Bihar have both MW and UBR links", "Ceragon sites with both MW and UBR links in Bihar",
    "circle wise count of sites with both MW and UBR links", "vendor wise count of sites with both MW and UBR links in Bihar",
    "compare sites with both MW and UBR links in Bihar and Punjab", "top 5 sites with both MW and UBR links in Bihar", "sites with both MW and UBR links to 0456_BR in Bihar",
])
async def test_a_condition_the_rules_cant_read_is_never_dropped(question):
    with pytest.raises(AssertionError, match="the model was asked"):
        await _ask(question)


@pytest.mark.parametrize("question, asked", [
    ("sites that have MW and UBR links both", True), ("jin sites pe MW aur UBR dono hai", True), ("sites with both UBR and MW", True),
    ("show both MW and UBR sites in Bihar", False), ("MW aur UBR dono sites dikhao", False),  # the two lists, not what they share
    ("sites present in both RAN and MW/UBR", False), ("RAN sites with both MW and UBR", False), ("MW and UBR sites", False),
    ("show both MW and UBR sites with their coordinates", False), ("nodes with both MW and UBR links", False),
])
def test_both_is_a_condition_only_when_each_site_has_both(question, asked):
    assert both_types.asks(question) is asked


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["which sites have both MW and UBR links in Punjab", "vendor wise count of sites stitched till L2 in Punjab"])
async def test_another_circle_is_refused(question):
    res = await SQLAgent(llm_client=_NoModel(), plan_cache=SQLPlanTemplateCache()).run(question, user_context=BIHAR, connect=_Oracle)
    assert res.status == SQLGenerationStatus.UNAUTHORIZED and res.final_sql is None
