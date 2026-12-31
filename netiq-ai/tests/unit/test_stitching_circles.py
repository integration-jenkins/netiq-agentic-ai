"""STITCHING_LINEAR_DATA holds only some circles (31 Dec, server: Bihar and Rajasthan).

"How many sites are stitched till L2 in Gujarat" said 0, which is wrong: nothing is known about Gujarat. The answers now say which
circles have the data, and read that from the table, so a circle loaded later needs no change here.

The table of these tests (test_sql_two_tables) has Bihar and Punjab.
"""
import pytest

from app.agents.sql_agent import SQLAgent
from app.sql.plan_cache import SQLPlanTemplateCache
from src.schemas.user import UserContext
from src.settings.env import settings
from tests.unit.test_sql_two_tables import BIHAR, PAN, _NoModel, _Oracle

NOT_ALL = "This data isn't available for the other circles yet."


@pytest.fixture(autouse=True)
def _live(monkeypatch):
    monkeypatch.setattr(settings, "live_sql_execution_enabled", True)


class _Counting(_Oracle):
    """Remembers every query, and can fail one of them."""

    def __init__(self, fail_on=None):
        super().__init__()
        self.asked, self.fail_on = [], fail_on

    def execute(self, sql, binds=None):
        if "STITCHING_LINEAR_DATA" in sql and "session_privs" not in sql.lower():
            self.asked.append(sql)
            if self.fail_on == len(self.asked):
                raise RuntimeError("DPY-4024: call timeout")
        super().execute(sql, binds)


async def _run(question, user=PAN, oracle=None):
    oracle = oracle or _Counting()
    return await SQLAgent(llm_client=_NoModel(), plan_cache=SQLPlanTemplateCache()).run(question, user_context=user, connect=lambda: oracle)


@pytest.mark.anyio
@pytest.mark.parametrize("question", [
    "how many sites are stitched till L2 in Gujarat", "error category wise count of unstitched sites in Gujarat",
    "vendor wise count of sites stitched till L2 in Gujarat", "stitching error report of Gujarat", "sites with no error category in Gujarat"])
async def test_a_circle_without_data_is_not_zero(question):
    res = await _run(question)
    assert res.execution_status == "EXECUTED" and res.rows == []  # no table with a 0 in it either
    assert res.answer == ("This stitching data isn't available for Gujarat yet, so I can't give a number or a list. "
                          "It's available for Bihar and Punjab.")


@pytest.mark.anyio
async def test_zero_stays_zero_where_there_is_data():
    res = await _run("how many sites have MISSING_CORE in Punjab")
    assert res.rows == [[0]] and res.answer == "Sites in Punjab: 0."


@pytest.mark.anyio
@pytest.mark.parametrize("question, answer", [
    ("how many sites are stitched till L2", f"Sites in Bihar and Punjab: 4. {NOT_ALL}"),
    ("error category of 0789_GJ", f"I found no matching records for this in Bihar and Punjab. {NOT_ALL}"),
    ("how many sites are stitched till L2 in Bihar and Gujarat", "Sites in Bihar: 3. This data isn't available for Gujarat yet."),
    ("compare sites stitched till L2 in Bihar, Gujarat and Kerala",
     "Sites by circle in Bihar: BR 3. This data isn't available for Gujarat and Kerala yet."),
])
async def test_the_answer_names_the_circles_it_counted(question, answer):
    assert (await _run(question)).answer == answer


@pytest.mark.anyio
async def test_only_the_users_own_circles_are_named():
    two = UserContext(username="two", permitted_circles=["BR", "GJ"])
    assert (await _run("how many sites are stitched till L2", two)).answer == "Sites in Bihar: 3. This data isn't available for Gujarat yet."
    gujarat = UserContext(username="gj", permitted_circles=["GJ"])
    assert (await _run("how many sites are stitched till L2", gujarat)).answer == \
        "This stitching data isn't available for Gujarat yet, so I can't give a number or a list."


@pytest.mark.anyio
async def test_an_empty_table_is_said():
    oracle = _Counting()
    oracle.db.execute("DELETE FROM STITCHING_LINEAR_DATA")
    assert (await _run("how many sites are stitched till L2", oracle=oracle)).answer == \
        "This stitching data isn't available for any circle yet, so I can't give a number or a list."


@pytest.mark.anyio
@pytest.mark.parametrize("user", [PAN, BIHAR])
async def test_an_answer_for_one_circle_needs_no_second_query(user):
    oracle = _Counting()
    res = await _run("how many sites are stitched till L2 in Bihar", user, oracle)
    assert res.answer == "Sites in Bihar: 3." and len(oracle.asked) == 1


@pytest.mark.anyio
async def test_when_the_circles_cant_be_read_no_number_is_given():
    res = await _run("how many sites are stitched till L2 in Gujarat", oracle=_Counting(fail_on=2))
    assert res.execution_status == "FAILED" and res.rows == [] and "too long" in res.answer
