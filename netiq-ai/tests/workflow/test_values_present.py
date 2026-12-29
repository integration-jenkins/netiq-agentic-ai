"""29 Dec: "How many circle data present in netiq" got an error, and "how many vendors" would have counted the nodes.
NETIQ's node tables answer both: one row per circle or vendor, with its nodes."""
import re
import uuid
from types import SimpleNamespace

import pytest

import app.orchestrator.chat_service as chat
from app.agents.sql_agent import SQLAgent
from app.sql.plan_cache import SQLPlanTemplateCache
from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.oracle import read_only
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext

PAN = UserContext(username="pan", permitted_circles=["*"])
BIHAR = UserContext(username="br", permitted_circles=["BR"])
# The server's 19 circles (29 Dec); Andhra Pradesh, Karnataka, Kerala and Tamil Nadu have none
CIRCLES = "UW AS JK UE KO MU RJ MH WB MP NE HR DL CN PB GJ BR OR HP".split()


class _NoModel:
    async def generate_sql(self, *_, **__):
        raise AssertionError("the model was asked")


class _Oracle:
    """A pretend Oracle connection and cursor in one."""
    call_timeout, description = 0, None

    def __init__(self, columns, rows, error=None):
        self.columns, self.rows, self.error, self.sql = columns, rows, error, None

    def cursor(self):
        return self

    def execute(self, sql, params=None):
        self.checking = sql == read_only.UNSAFE_PRIVILEGES_SQL
        if not self.checking:
            if self.error:
                raise self.error
            self.sql, self.description = sql, [(c,) for c in self.columns]

    def fetchmany(self, n):
        return [] if self.checking else self.rows[:n]

    def close(self):
        pass


def _agent():
    return SQLAgent(llm_client=_NoModel(), plan_cache=SQLPlanTemplateCache())


async def _sql(question, user=PAN):
    res = await _agent().generate(question, user_context=user)
    assert res.final_sql, res.validation_error
    return re.sub(r":(\w+)", lambda m: repr(res.bind_parameters[m[1]]), res.final_sql)


@pytest.mark.parametrize("question, column, table, also", [
    ("How many circle data present in netiq", "CIRCLE", "NODE_DATA", ""),
    ("How many circle data are present", "CIRCLE", "NODE_DATA", ""),
    ("which circles have data", "CIRCLE", "NODE_DATA", ""),
    ("kitne circle ka data hai", "CIRCLE", "NODE_DATA", ""),
    ("how many circles in MW data", "CIRCLE", "NODE_MW_DATA", "t1.NODE_CATEGORY = 'MW'"),  # the table has UBR nodes too
    ("which circles have samsung nodes", "CIRCLE", "NODE_DATA", "= 'SAMSUNG'"),
    ("how many vendors data present in netiq", "VENDOR", "NODE_DATA", ""),
    ("which vendors are present in netiq", "VENDOR", "NODE_DATA", ""),
    ("list all vendors", "VENDOR", "NODE_DATA", ""), ("list of vendors in RAN", "VENDOR", "NODE_DATA", ""),
    ("distinct vendors", "VENDOR", "NODE_DATA", ""), ("total vendors", "VENDOR", "NODE_DATA", ""),
    ("which vendors are in MW", "VENDOR", "NODE_MW_DATA", "t1.NODE_CATEGORY = 'MW'"),
    ("how many vendors in Bihar", "VENDOR", "NODE_DATA", "t1.CIRCLE = 'BR'"),
    ("which vendors are present in Bihar and Punjab", "VENDOR", "NODE_DATA", "t1.CIRCLE IN ('BR', 'PB')"),
    ("how many node types are present", "NODE_TYPE", "NODE_DATA", ""),
])
@pytest.mark.anyio
async def test_one_row_for_each_value(question, column, table, also):
    sql = await _sql(question)
    assert sql.startswith(f"SELECT t1.{column}, COUNT(*) AS RECORD_COUNT FROM {table} t1 ") and also in sql, sql
    assert f"t1.{column} IS NOT NULL" in sql and f"GROUP BY t1.{column}" in sql and "<> 'DELETE'" in sql


@pytest.mark.parametrize("question, sql", [
    ("how many nodes in Bihar", "SELECT COUNT(*) AS RECORD_COUNT FROM NODE_DATA"),
    ("which vendor has the most nodes", "SELECT t1.VENDOR, COUNT(*) AS RECORD_COUNT FROM NODE_DATA"),
    ("how many MW nodes", "SELECT COUNT(*) AS RECORD_COUNT FROM NODE_MW_DATA t1 WHERE (t1.STATUS IS NULL OR t1.STATUS <> 'DELETE') "
                          "AND t1.NODE_CATEGORY = 'MW'"),
    ("how many nokia nodes", "SELECT COUNT(*) AS RECORD_COUNT FROM NODE_DATA"),
    ("list all nodes", "SELECT t1.ID, t1.CIRCLE, t1.NODE_ID")])
@pytest.mark.anyio
async def test_other_questions_keep_their_sql(question, sql):
    assert (await _sql(question)).startswith(sql)


@pytest.mark.anyio
async def test_a_user_sees_only_their_own_circles():
    assert "t1.CIRCLE = 'BR'" in await _sql("how many vendors are present", BIHAR)


async def _answer(monkeypatch, question, columns, rows, user=PAN):
    monkeypatch.setattr(read_only.settings, "live_sql_execution_enabled", True)
    return (await _agent().run(question, user_context=user, connect=lambda: _Oracle(columns, rows))).answer


@pytest.mark.anyio
async def test_the_answer_names_the_circles_and_those_without_data(monkeypatch):
    answer = await _answer(monkeypatch, "How many circle data present in netiq", ["CIRCLE", "RECORD_COUNT"],
                           [(c, 1000 + i) for i, c in enumerate(CIRCLES)])
    assert answer.startswith("19 circles have RAN nodes: Himachal Pradesh (HP) 1,018, Odisha (OR) 1,017, Bihar (BR) 1,016,")
    assert "No RAN nodes for 4 circles: Andhra Pradesh (AP), Karnataka (KK), Kerala (KL) and Tamil Nadu (TN)." in answer
    assert "For microwave" in answer  # the question didn't name the data


@pytest.mark.anyio
async def test_the_answer_names_the_vendors(monkeypatch):
    rows = [("Samsung", 900), ("Nokia", 80), ("ZTE", 5), ("NOKIA ", 20)]  # one vendor, typed two ways
    answer = await _answer(monkeypatch, "how many vendors in Bihar RAN nodes", ["VENDOR", "RECORD_COUNT"], rows)
    assert answer == "3 vendors have RAN nodes in Bihar: Samsung 900, Nokia 100 and ZTE 5."
    one = await _answer(monkeypatch, "which vendors are in MW", ["VENDOR", "RECORD_COUNT"], [("Ceragon", 1)])
    assert one == "1 vendor has MW nodes in all circles: Ceragon 1."
    assert "no matching records" in await _answer(monkeypatch, "which vendors are in MW", ["VENDOR", "RECORD_COUNT"], [])


@pytest.mark.anyio
async def test_a_condition_is_said(monkeypatch):
    answer = await _answer(monkeypatch, "which circles have samsung nodes", ["CIRCLE", "RECORD_COUNT"], [("BR", 7), ("PB", 3)])
    assert answer.startswith("2 circles have matching RAN nodes: Bihar (BR) 7 and Punjab (PB) 3.") and "No RAN nodes" not in answer


class _FakeSQLAgent:
    def __init__(self, executed):
        self.calls, self.executed = [], executed

    async def run(self, question, *, user_context, intent_result=None, explicit_circle=None, **_):
        self.calls.append((question, explicit_circle))
        return SimpleNamespace(status=SimpleNamespace(value="SUCCESS"), execution_status="EXECUTED" if self.executed else "FAILED",
                               columns=["VENDOR", "RECORD_COUNT"], rows=[["Nokia", 7]], truncated=False, answer="1 vendor has RAN nodes")


async def _chat(monkeypatch, *questions, user=PAN, switch_on=True, executed=True, **request):
    agent, service = _FakeSQLAgent(executed), chat_service_without_model()
    monkeypatch.setattr(chat, "default_sql_agent", agent)
    monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", switch_on)
    session = f"s-{uuid.uuid4()}"
    for question in questions:
        reply = await service.process_chat(ChatRequest(query=question, session_id=session, **request), user)
    return reply, agent.calls


ASKED = ["How many circle data present in netiq", "How many circle data are present", "How many circles data are present in netiq",
         "which circles have data", "kitne circle ka data hai", "how many circles in MW data", "which circles are present in the database",
         "how many vendors are present", "how many vendors data present in netiq", "which vendors are present in netiq", "list all vendors",
         "list of vendors in RAN", "distinct vendors", "kitne vendor hai", "how many vendors in Bihar", "which vendors are in MW",
         "which vendors are present in Bihar and Punjab", "name the vendors", "total vendors", "how many vendors do we have in Mumbai", "how many node types are present"]


@pytest.mark.parametrize("question", ASKED)
@pytest.mark.anyio
async def test_the_database_answers_first(monkeypatch, question):
    reply, calls = await _chat(monkeypatch, question)
    assert len(calls) == 1 and (reply.status, reply.agent) == ("SUCCESS", "SQL_AGENT")


@pytest.mark.parametrize("switch_on, executed", [(False, True), (True, False)])
@pytest.mark.parametrize("question", ASKED)
@pytest.mark.anyio
async def test_without_the_database_netiqs_report_counts_them(monkeypatch, question, switch_on, executed):
    reply, calls = await _chat(monkeypatch, question, switch_on=switch_on, executed=executed)
    assert len(calls) == int(switch_on) and reply.status == "SUCCESS", reply.answer
    assert reply.report_id == ("MW_UBR_NODE_INVENTORY" if "MW" in question else "RAN_NODE_INVENTORY")


@pytest.mark.parametrize("question, technology", [("which vendors are in UBR", "UBR"), ("how many circles in UBR data", "UBR"),
                                                  ("which vendors are in MW", "MW")])
@pytest.mark.anyio
async def test_mw_and_ubr_are_not_mixed(monkeypatch, question, technology):
    """The database part has no verified UBR rules yet, so NETIQ's node report counts those."""
    monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", True)
    if technology == "UBR":
        assert (await _agent().run(question, user_context=PAN)).execution_status != "EXECUTED"
    reply, _ = await _chat(monkeypatch, question, executed=False)
    assert (reply.report_id, reply.applied_filters.get("technology")) == ("MW_UBR_NODE_INVENTORY", technology), reply.answer


@pytest.mark.parametrize("question", [
    "which vendors are in RAN and MW nodes", "how many circles are there in netiq", "list all circles in netiq", "how many circles do I have access to", "which circles have stitching data",
    "how many circles have ghost nodes", "how many vendors are in Total NMS on the RAN dashboard", "vendor wise MW nodes",
    "which vendor has the most ghost nodes", "what is a vendor", "how many nokia nodes in Bihar"])
@pytest.mark.anyio
async def test_questions_with_their_own_answer_keep_it(monkeypatch, question):
    reply, calls = await _chat(monkeypatch, question)
    assert calls == [] and reply.agent != "SQL_AGENT"


@pytest.mark.anyio
async def test_after_a_report_the_vendors_are_that_reports(monkeypatch):
    _, calls = await _chat(monkeypatch, "ghost nodes in Bihar", "how many vendors are present")
    assert calls == []
    _, calls = await _chat(monkeypatch, "ghost nodes in Bihar", "how many vendors are present in netiq")
    assert len(calls) == 1
    reply, _ = await _chat(monkeypatch, "MW nodes in Bihar", "how many vendors are present in netiq", switch_on=False)
    assert reply.report_id == "RAN_NODE_INVENTORY"


@pytest.mark.anyio
async def test_another_circle_is_refused(monkeypatch):
    with pytest.raises(PermissionError, match="not authorized"):
        await _chat(monkeypatch, "how many vendors in Punjab", user=BIHAR)
    _, calls = await _chat(monkeypatch, "how many vendors are present", circle="BR")
    assert calls[0][1] == "BR"  # the circle chosen on the screen counts
