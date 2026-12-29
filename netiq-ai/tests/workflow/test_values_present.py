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
    columns, rows = ["VENDOR", "RECORD_COUNT"], [["Nokia", 7]]

    def __init__(self, executed):
        self.calls, self.executed = [], executed

    async def run(self, question, *, user_context, intent_result=None, explicit_circle=None, **_):
        self.calls.append((question, explicit_circle))
        return SimpleNamespace(status=SimpleNamespace(value="SUCCESS"), execution_status="EXECUTED" if self.executed else "FAILED",
                               columns=self.columns, rows=self.rows, truncated=False, answer="1 vendor has RAN nodes: Nokia 7.")


COUNTED = []  # the replies of NETIQ's node report, before only the names are kept


async def _chat(monkeypatch, *questions, user=PAN, switch_on=True, executed=True, columns=None, rows=None, **request):
    agent, service = _FakeSQLAgent(executed), chat_service_without_model()
    if columns:
        agent.columns, agent.rows = columns, rows
    fetch = service._process_chat_api_first
    COUNTED.clear()

    async def spy(*args, **kwargs):
        reply = await fetch(*args, **kwargs)
        COUNTED.extend([reply] if kwargs else [])
        return reply
    monkeypatch.setattr(service, "_process_chat_api_first", spy)
    monkeypatch.setattr(chat, "default_sql_agent", agent)
    monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", switch_on)
    session = request.pop("session_id", None) or f"s-{uuid.uuid4()}"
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
    blank = "node types" in question  # the sample nodes have no node type
    assert len(calls) == int(switch_on) and reply.status == ("EMPTY" if blank else "SUCCESS"), reply.answer
    assert COUNTED[0].report_id == ("MW_UBR_NODE_INVENTORY" if "MW" in question else "RAN_NODE_INVENTORY")
    if not blank:
        _only_names(reply)


def _only_names(reply):
    """The user (29 Dec): no numbers of records, and nothing that says where the data was read."""
    assert not (reply.table or reply.metrics or reply.report_id or reply.sources or reply.structured_data or reply.applied_filters
                or reply.export or reply.limitations)
    assert not re.search(r"inventory|nodes?\b(?! types?)|records?|report|%|total|add up|\d{3}", reply.answer, re.I), reply.answer
    assert len(re.findall(r"\d+", reply.answer)) == 1, reply.answer  # how many there are


@pytest.mark.parametrize("question, columns, rows, answer", [
    ("How many circle data present in netiq", ["CIRCLE", "RECORD_COUNT"], [["MH", 32279], ["BR", 31178], ["KO", 89]],
     "Data is present for 3 circles: Bihar, Kolkata and Maharashtra."),
    ("how many circles in MW data", ["CIRCLE", "RECORD_COUNT"], [["BR", 7]], "MW data is present for 1 circle: Bihar."),
    ("how many vendors in Bihar", ["VENDOR", "RECORD_COUNT"], [["Samsung", 900], ["Nokia", 80], ["NOKIA ", 20], ["ZTE", 5]],
     "Data is present for 3 vendors in Bihar: Nokia, Samsung and ZTE."),
    ("which vendors are in MW", ["VENDOR", "RECORD_COUNT"], [["Ceragon", 1]], "MW data is present for 1 vendor: Ceragon."),
    ("how many node types are present", ["NODE_TYPE", "RECORD_COUNT"], [["SRAN", 9], ["LTE", 2]], "Data is present for 2 node types: LTE and SRAN."),
    ("which vendors are in MW", ["VENDOR", "RECORD_COUNT"], [], "I found no vendor in the MW data.")])
@pytest.mark.anyio
async def test_the_answer_is_only_the_names(monkeypatch, question, columns, rows, answer):
    reply, _ = await _chat(monkeypatch, question, columns=columns, rows=rows)
    assert (reply.answer, reply.status) == (answer, "SUCCESS" if rows else "EMPTY")
    if rows:
        _only_names(reply)


@pytest.mark.anyio
async def test_every_circle_is_named(monkeypatch):
    """The names were cut after eight ("and 3 more in the table"), and there is no table now."""
    reply, _ = await _chat(monkeypatch, "which circles have data", columns=["CIRCLE", "RECORD_COUNT"], rows=[[c, 5] for c in CIRCLES])
    assert reply.answer.startswith("Data is present for 19 circles: Assam, Bihar, ") and "more" not in reply.answer
    reply, _ = await _chat(monkeypatch, "which circles have data", user=BIHAR, columns=["CIRCLE", "RECORD_COUNT"], rows=[["BR", 5]])
    assert reply.answer == "Data is present for 1 circle you may see: Bihar."


@pytest.mark.parametrize("switch_on", [True, False])
@pytest.mark.anyio
async def test_the_question_does_not_change_the_report_before_it(monkeypatch, switch_on):
    """Else "only Bihar" or "next page" would show the counts that were left out."""
    state = []
    for questions in (["ghost nodes in Bihar"], ["ghost nodes in Bihar", "how many vendors are present in netiq"]):
        session = f"s-{uuid.uuid4()}"
        await _chat(monkeypatch, *questions, switch_on=switch_on, session_id=session)
        s = chat.default_result_store.get_or_create_session(session, PAN.username)
        state.append((s.last_report_id, s.last_circle, s.last_filters, s.last_aggregation, s.last_page))
    assert state[0] == state[1] and s.last_answer_result_id is None and "RAN" not in s.messages[-1]["content"]


@pytest.mark.parametrize("switch_on", [True, False])
@pytest.mark.anyio
async def test_a_short_next_question_does_not_open_the_report_behind_it(monkeypatch, switch_on):
    """"next page" listed the node report the circles were counted in (29 Dec)."""
    first, _ = await _chat(monkeypatch, "next page", switch_on=switch_on)
    after, _ = await _chat(monkeypatch, "How many circle data present in netiq", "next page", switch_on=switch_on)
    assert (after.answer, after.report_id) == (first.answer, first.report_id) and not after.report_id


@pytest.mark.parametrize("question, technology", [("which vendors are in UBR", "UBR"), ("how many circles in UBR data", "UBR"),
                                                  ("which vendors are in MW", "MW")])
@pytest.mark.anyio
async def test_mw_and_ubr_are_not_mixed(monkeypatch, question, technology):
    """The database part has no verified UBR rules yet, so NETIQ's node report counts those."""
    monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", True)
    if technology == "UBR":
        assert (await _agent().run(question, user_context=PAN)).execution_status != "EXECUTED"
    reply, _ = await _chat(monkeypatch, question, executed=False)
    assert (COUNTED[0].report_id, COUNTED[0].applied_filters.get("technology")) == ("MW_UBR_NODE_INVENTORY", technology), reply.answer
    assert reply.answer.startswith(f"{technology} data is present for ")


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
    assert COUNTED[0].report_id == "RAN_NODE_INVENTORY"


@pytest.mark.anyio
async def test_another_circle_is_refused(monkeypatch):
    with pytest.raises(PermissionError, match="not authorized"):
        await _chat(monkeypatch, "how many vendors in Punjab", user=BIHAR)
    _, calls = await _chat(monkeypatch, "how many vendors are present", circle="BR")
    assert calls[0][1] == "BR"  # the circle chosen on the screen counts
