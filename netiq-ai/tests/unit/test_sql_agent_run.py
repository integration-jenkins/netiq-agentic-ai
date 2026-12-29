"""SQL Agent steps 8-10 (SQLAgent.run) and the hand-off from the rules to the sql_agent model.

The rows only ever come from Oracle: these tests give the agent a fake Oracle connection so they can check what is
sent to it (the checked SQL and its circle binds) and what the user is told. There is no mock database in the agent.
"""
from __future__ import annotations

import pytest

from app.agents.sql_agent import SQLAgent
from app.llms.prompts import SQL_AGENT_SYSTEM_PROMPT
from app.sql.plan_cache import default_sql_plan_cache
from src.adapters.llm.provider import LLMMetrics, LLMProviderError, LLMResult
from src.adapters.oracle import read_only
from src.schemas.sql_registry import SQLGenerationStatus
from src.schemas.user import UserContext

DL_USER = UserContext(username="dl_user", roles=["analyst"], permitted_circles=["DL"])
SITE_Q = "How many 4G cells are on site 42326_DL?"
MODEL_SQL = ("SELECT COUNT(*) AS CELLS FROM CELL4G_DATA c WHERE (c.STATUS IS NULL OR c.STATUS <> 'DELETE') "
             "AND c.SITE_ID = '42326_DL' FETCH FIRST 1 ROWS ONLY")


def _llm(text: str) -> LLMResult:
    return LLMResult(model="qwen2.5-coder:7b", response_text=text, metrics=LLMMetrics(total_duration_seconds=0.1))


@pytest.fixture(autouse=True)
def _empty_plan_cache():
    """Each test writes its own SQL: the shared cache would answer "CACHE" for a question another test asked."""
    default_sql_plan_cache.invalidate_all()


class _Model:
    def __init__(self, *answers):
        self.answers, self.requests = list(answers), []

    async def generate_sql(self, requirement, schema_info=None, model=None):
        self.requests.append(requirement)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return _llm(answer)


class _Cursor:
    def __init__(self, conn):
        self.conn, self.description = conn, None

    def execute(self, sql, params=None):
        if sql == read_only.UNSAFE_PRIVILEGES_SQL:  # the account check: nothing unsafe unless the test says so
            self.checking = True
            return
        self.checking = False
        self.conn.calls.append((sql, params))
        for name in params or {}:  # like python-oracledb: every bind must be in the SQL (DPY-4008)
            assert f":{name}".lower() in sql.lower(), f"bind {name} is not in the SQL"
        if self.conn.error:
            raise self.conn.error
        self.description = [(c,) for c in self.conn.columns]

    def fetchmany(self, n):
        if self.checking:
            return getattr(self.conn, "unsafe", [])
        return self.conn.rows[:n]


class _Oracle:
    def __init__(self, columns=("CELLS",), rows=(), error=None):
        self.columns, self.rows, self.error, self.calls, self.call_timeout = list(columns), list(rows), error, [], 0

    def cursor(self):
        return _Cursor(self)

    def close(self):
        pass


@pytest.fixture
def live_on(monkeypatch):
    monkeypatch.setattr(read_only.settings, "live_sql_execution_enabled", True)


@pytest.mark.anyio
async def test_a_condition_the_rules_would_drop_goes_to_the_model():
    """The rules would count every 4G cell and drop "on site 42326_DL": the model writes the SQL instead."""
    model = _Model(MODEL_SQL)
    res = await SQLAgent(llm_client=model).generate(SITE_Q, user_context=DL_USER)
    assert res.status == SQLGenerationStatus.SUCCESS and res.generation_path == "LLM"
    assert "42326_DL" in res.final_sql and res.model_used == "qwen2.5-coder:7b"
    assert "FETCH FIRST" in model.requests[0]  # the row limit travels with the question
    assert res.bind_parameters.get("auth_circle_1") == "DL"  # the server adds the user's circle itself


@pytest.mark.anyio
async def test_a_plain_count_stays_on_the_rules():
    model = _Model()
    res = await SQLAgent(llm_client=model).generate("How many 4G cells in Delhi?", user_context=DL_USER)
    assert res.generation_path == "DETERMINISTIC" and model.requests == []


@pytest.mark.anyio
async def test_model_down_means_no_sql_and_a_plain_reason():
    res = await SQLAgent(llm_client=_Model(LLMProviderError("Ollama not reachable"))).run(SITE_Q, user_context=DL_USER)
    assert res.status == SQLGenerationStatus.FAILED and res.final_sql is None and res.rows == []
    assert "didn't answer" in res.answer


@pytest.mark.anyio
async def test_switch_off_runs_nothing(monkeypatch):
    monkeypatch.setattr(read_only.settings, "live_sql_execution_enabled", False)
    oracle = _Oracle(rows=[(9,)])
    res = await SQLAgent(llm_client=_Model(MODEL_SQL)).run(SITE_Q, user_context=DL_USER, connect=lambda: oracle)
    assert res.execution_status == "EXECUTION_OFF" and res.rows == [] and oracle.calls == []
    assert "switched off" in res.answer and res.live_execution is False


@pytest.mark.anyio
async def test_switch_on_runs_the_checked_sql_with_the_circle_binds(live_on):
    oracle = _Oracle(rows=[(7,)])
    res = await SQLAgent(llm_client=_Model(MODEL_SQL)).run(SITE_Q, user_context=DL_USER, connect=lambda: oracle)
    assert res.execution_status == "EXECUTED" and res.live_execution is True
    assert oracle.calls[0][0] == "SET TRANSACTION READ ONLY"
    assert oracle.calls[1] == (res.final_sql, res.bind_parameters) and res.bind_parameters["auth_circle_1"] == "DL"
    assert res.rows == [[7]] and res.answer == "Cells in Delhi: 7."


@pytest.mark.anyio
async def test_no_rows_says_so_and_invents_nothing(live_on):
    oracle = _Oracle(columns=("CELL_NAME",), rows=[])
    res = await SQLAgent().run("List 4G cells in Delhi", user_context=DL_USER, connect=lambda: oracle)
    assert res.execution_status == "EXECUTED" and res.rows == []
    assert res.answer == "I found no matching records for this in Delhi."  # the circle searched


@pytest.mark.anyio
async def test_a_database_error_gives_no_rows_and_a_plain_reason(live_on):
    oracle = _Oracle(error=RuntimeError("DPY-4024: call timeout of 30000 ms exceeded"))
    res = await SQLAgent().run("List 4G cells in Delhi", user_context=DL_USER, connect=lambda: oracle)
    assert res.execution_status == "FAILED" and res.rows == []
    assert "took too long" in res.answer


@pytest.mark.anyio
async def test_another_circle_is_refused_before_anything_runs(live_on):
    oracle = _Oracle()
    res = await SQLAgent().run("List 4G cells in Kerala", user_context=DL_USER, explicit_circle="KL",
                               connect=lambda: oracle)
    assert res.status == SQLGenerationStatus.UNAUTHORIZED and oracle.calls == []
    assert "outside your circles" in res.answer


def test_the_model_is_told_netiqs_sql_rules():
    for rule in ("STATUS <> 'DELETE'", "COUNT(DISTINCT SITE_ID)", "UPPER(TRIM(", "INSTR(SUPPORTED_TECHNOLOGY",
                 "FETCH FIRST", "server adds the user's circles"):
        assert rule in SQL_AGENT_SYSTEM_PROMPT, rule


@pytest.mark.parametrize("question", [
    "How many 4G cells in Bihar are from Nokia?",  # CELL4G_DATA has no VENDOR: the rules would drop Nokia
    "How many sites in Bihar have 5G?",  # SITE_DATA has no technology column: the rules would drop 5G
])
@pytest.mark.anyio
async def test_a_condition_the_rule_plan_drops_goes_to_the_model(question):
    model = _Model("SELECT COUNT(*) FROM CELL4G_DATA c WHERE c.CIRCLE = 'BR' FETCH FIRST 1 ROWS ONLY")
    res = await SQLAgent(llm_client=model).generate(question, user_context=UserContext(
        username="br", roles=["analyst"], permitted_circles=["BR"]))
    assert res.generation_path != "DETERMINISTIC" and len(model.requests) == 1


@pytest.mark.anyio
async def test_plural_node_types_are_read():
    res = await SQLAgent(llm_client=_Model()).generate("How many eNodeBs in Delhi?", user_context=DL_USER)
    assert res.generation_path == "DETERMINISTIC" and res.bind_parameters.get("node_type") == "ENODEB"


@pytest.mark.parametrize("raw, code", [("Bihar (BR)", "BR"), ("MU'],'vendors':['Huawei'],", "MU"), ("J&K", "JK"),
                                       ("Uttar Pradesh East", "UE")])
def test_the_circle_the_ai_model_writes_with_extra_text_is_still_read(raw, code):
    from app.orchestrator.entities import normalize_geographic_circle
    assert normalize_geographic_circle(raw)[0] == code


@pytest.mark.parametrize("question, model_circles, code, asks", [
    ("Mumbai me Huawei ke kitne nodes hai?", ["MU", "report_candidates"], "MU", False),  # model noise: dropped
    ("Bihar mein ghost nodes kitne hain?", ["Bihar Circle"], "BR", False),
    ("show nodes in atlantis", ["atlantis"], None, True),  # the user typed it: still asked about
])
def test_circles_the_ai_model_returns_are_checked_against_the_question(question, model_circles, code, asks):
    from app.orchestrator.entities import normalize_draft_entities
    from src.schemas.intent import DraftExtractedEntities
    res = normalize_draft_entities(DraftExtractedEntities(circles=model_circles), original_question=question)
    assert (code in res.entities.circles) if code else not res.entities.circles
    assert any(u.entity_type == "circle" for u in res.unresolved_entities) is asks


def test_the_circle_step_returns_only_binds_the_sql_uses():
    from src.security.sql_guard import OracleSQLGuard
    br = UserContext(username="br", roles=["analyst"], permitted_circles=["BR"])
    named = "SELECT COUNT(*) FROM CELL4G_DATA WHERE CIRCLE = 'BR' AND IS_ACTIVE = 0 FETCH FIRST 1 ROWS ONLY"
    sql, binds = OracleSQLGuard.enforce_circle_scope(named, user=br, bind_params={})
    assert binds == {} and ":auth_circle_1" not in sql  # the query names BR itself: nothing added, no stray bind
    sql, binds = OracleSQLGuard.enforce_circle_scope("SELECT COUNT(*) FROM CELL4G_DATA WHERE IS_ACTIVE = 0", user=br)
    assert binds == {"auth_circle_1": "BR"} and ":auth_circle_1" in sql


@pytest.mark.anyio
async def test_cells_with_no_site_id_are_filtered_by_the_rules():
    res = await SQLAgent(llm_client=_Model()).generate("How many 4G cells have no site ID in Bihar?", user_context=UserContext(
        username="br", roles=["analyst"], permitted_circles=["BR"]))
    assert res.generation_path == "DETERMINISTIC" and "SITE_ID IS NULL" in res.final_sql


def test_the_model_sees_state_columns_only_when_asked_and_with_their_meaning():
    from app.sql.readiness_and_selector import check_schema_readiness_and_select
    br = UserContext(username="br", roles=["analyst"], permitted_circles=["BR"])
    asked, _ = check_schema_readiness_and_select("How many inactive 4G cells in Bihar?", intent_result=None, user=br,
                                                 explicit_circle="BR", registry=SQLAgent().registry)
    plain, _ = check_schema_readiness_and_select("How many 4G cells in Bihar?", intent_result=None, user=br,
                                                 explicit_circle="BR", registry=SQLAgent().registry)
    assert "IS_ACTIVE NUMBER(1)  -- 1 = active, 0 = inactive" in asked.focused_schema_ddl
    assert "IS_ACTIVE" not in plain.focused_schema_ddl and "every row is one 4G cell" in plain.focused_schema_ddl


@pytest.mark.parametrize("question, objects", [
    ("How many 4G cells in Bihar are from Nokia?", ("CELL4G_DATA", "NODE_DATA")),  # vendor is on the node
    ("How many sites in Bihar have 5G?", ("SITE_DATA", "NODE_DATA")),  # technology is on the node
])
def test_the_join_a_question_needs_is_offered(question, objects):
    from app.sql.readiness_and_selector import check_schema_readiness_and_select
    br = UserContext(username="br", roles=["analyst"], permitted_circles=["BR"])
    rd, _ = check_schema_readiness_and_select(question, intent_result=None, user=br, explicit_circle="BR",
                                              registry=SQLAgent().registry)
    assert tuple(rd.selected_objects) == objects and rd.approved_relationships


def test_a_loose_or_is_sent_back_to_the_model():
    from app.agents.sql_agent import _loose_or
    assert _loose_or("SELECT COUNT(*) FROM CELL4G_DATA t WHERE t.CIRCLE = 'BR' AND t.STATUS IS NULL OR t.STATUS <> 'DELETE'")
    assert not _loose_or("SELECT COUNT(*) FROM CELL4G_DATA t WHERE (t.STATUS IS NULL OR t.STATUS <> 'DELETE') AND t.CIRCLE = 'BR'")


@pytest.mark.anyio
async def test_without_a_question_reading_the_circle_comes_from_the_words():
    """The reading model timed out (no intent): "Mumbai me Huawei ke kitne nodes" must still count Mumbai only."""
    pan = UserContext(username="pan", roles=["analyst"], permitted_circles=["*"])
    res = await SQLAgent(llm_client=_Model()).generate("Mumbai me Huawei ke kitne nodes hai?", user_context=pan)
    assert res.generation_path == "DETERMINISTIC" and res.bind_parameters.get("circle_1") == "MU"
    assert res.bind_parameters.get("vendor") == "HUAWEI"


# MW domain (configs/sql_domains/mw.yaml, 18 Dec): joins from the team's data model, current rows, UBR still pending
@pytest.mark.parametrize("question, table", [
    ("How many MW links are there in Bihar?", "VW_MW_TR_LINK_REPORT"),  # NETIQ's own MW link report view
    ("Count MW nodes vendor wise in Bihar", "NODE_MW_DATA"),
])
@pytest.mark.anyio
async def test_mw_questions_get_rule_sql_on_current_rows(question, table):
    br = UserContext(username="br", roles=["analyst"], permitted_circles=["BR"])
    res = await SQLAgent(llm_client=_Model()).generate(question, user_context=br)
    assert res.status == SQLGenerationStatus.SUCCESS and res.generation_path == "DETERMINISTIC"
    assert table in res.final_sql and "STATUS <> 'DELETE'" in res.final_sql and res.bind_parameters["circle_1"] == "BR"


def test_mw_link_and_node_questions_get_both_end_joins():
    from app.sql.readiness_and_selector import check_schema_readiness_and_select
    br = UserContext(username="br", roles=["analyst"], permitted_circles=["BR"])
    rd, _ = check_schema_readiness_and_select("How many MW links does node BR_MW_0001 have?", intent_result=None, user=br,
                                              explicit_circle="BR", registry=SQLAgent().registry)
    joins = {(r.left_column, r.right_object) for r in rd.approved_relationships}
    assert joins == {("NODE1_DATA", "NODE_MW_DATA"), ("NODE2_DATA", "NODE_MW_DATA")}


@pytest.mark.parametrize("question, status", [
    ("Which MW links are down in Bihar?", SQLGenerationStatus.INSUFFICIENT_SCHEMA),  # no live link state in NETIQ
    ("Show UBR links in Bihar", SQLGenerationStatus.DOMAIN_METADATA_PENDING),
])
@pytest.mark.anyio
async def test_mw_questions_netiq_cannot_answer_say_so(question, status):
    br = UserContext(username="br", roles=["analyst"], permitted_circles=["BR"])
    res = await SQLAgent(llm_client=_Model()).generate(question, user_context=br)
    assert res.status == status and res.final_sql is None


@pytest.mark.anyio
async def test_an_mw_condition_the_rules_dont_know_goes_to_the_model():
    model = _Model("SELECT COUNT(*) FROM VW_MW_TR_LINK_REPORT v WHERE v.CIRCLE = 'BR' AND v.MODULATION = '1024QAM' "
                   "AND (v.STATUS IS NULL OR v.STATUS <> 'DELETE') FETCH FIRST 1 ROWS ONLY")
    res = await SQLAgent(llm_client=model).generate("How many MW links in Bihar have 1024QAM modulation?",
                                                    user_context=UserContext(username="br", roles=["analyst"],
                                                                             permitted_circles=["BR"]))
    assert res.generation_path == "LLM" and "1024QAM" in res.final_sql


# 22 Dec (server): "100 rows ... Total matching records: 100" for Nokia 4G cells in Bihar. The SQL asks for at most 100
# rows, so Oracle never sends a 101st and "there are more" never showed; "(all circles)" read as the data's scope.
PAN = UserContext(username="pan", roles=["analyst"], permitted_circles=["*"])


@pytest.mark.anyio
async def test_hitting_the_default_row_limit_says_there_are_more_and_names_the_circle(live_on):
    oracle = _Oracle(columns=("CELL_NAME",), rows=[(f"C{i}",) for i in range(100)])  # as Oracle sends: FETCH FIRST 100
    res = await SQLAgent().run("List 4G cells in Bihar", user_context=PAN, connect=lambda: oracle)
    assert res.execution_status == "EXECUTED" and len(res.rows) == 100 and res.truncated is True
    assert "first 100" in res.answer and "there are more" in res.answer
    assert "Bihar" in res.answer and "all circles" not in res.answer


@pytest.mark.anyio
async def test_fewer_rows_than_the_limit_are_the_whole_answer(live_on):
    oracle = _Oracle(columns=("VENDOR", "RECORD_COUNT"), rows=[("Ceragon", 49995), ("Cambium", 2425), ("Radwin", 60)])
    res = await SQLAgent().run("Vendor wise count of MW nodes in Bihar", user_context=PAN, connect=lambda: oracle)
    assert res.truncated is False
    assert res.answer == "Records by vendor in Bihar: Ceragon 49,995, Cambium 2,425 and Radwin 60."


@pytest.mark.anyio
async def test_rows_the_question_asked_for_are_not_more(live_on):
    oracle = _Oracle(columns=("VENDOR", "RECORD_COUNT"), rows=[(f"V{i}", 100 - i) for i in range(5)])
    res = await SQLAgent().run("Top 5 vendors by MW nodes in Gujarat", user_context=PAN, connect=lambda: oracle)
    assert res.query_plan.requested_limit == 5 and len(res.rows) == res.query_plan.effective_row_limit
    assert res.truncated is False and "there are more" not in res.answer and "Only" not in res.answer


# 22 Dec (server): "top 5 vendors by MW nodes in PB and HR" said "2 rows from NETIQ's database (all circles)": the SQL
# searched Punjab and Haryana, but the answer named neither the circles nor the numbers
@pytest.mark.anyio
async def test_the_answer_gives_the_numbers_and_the_circles_the_sql_searched(live_on):
    model = _Model("SELECT VENDOR, COUNT(*) AS MW_NODE_COUNT FROM NODE_MW_DATA WHERE (STATUS IS NULL OR STATUS <> 'DELETE') "
                   "AND CIRCLE IN ('HR', 'PB') GROUP BY VENDOR ORDER BY MW_NODE_COUNT DESC FETCH FIRST 5 ROWS ONLY")
    oracle = _Oracle(columns=("VENDOR", "MW_NODE_COUNT"), rows=[("Ceragon", 167), ("Cambium", 1)])
    res = await SQLAgent(llm_client=model).run("top 5 vendors by MW nodes in PB and HR", user_context=PAN,
                                               connect=lambda: oracle)
    assert "FETCH FIRST 5 ROWS ONLY" in model.requests[0]
    assert res.answer == "MW nodes by vendor in Haryana and Punjab: Ceragon 167 and Cambium 1. Only 2 vendors found."


@pytest.mark.anyio
async def test_a_circle_the_sql_does_not_search_is_not_claimed(live_on):
    model = _Model("SELECT VENDOR, COUNT(*) AS MW_NODE_COUNT FROM NODE_MW_DATA WHERE (STATUS IS NULL OR STATUS <> 'DELETE') "
                   "GROUP BY VENDOR ORDER BY MW_NODE_COUNT DESC FETCH FIRST 5 ROWS ONLY")
    oracle = _Oracle(columns=("VENDOR", "MW_NODE_COUNT"), rows=[("Ceragon", 167)])
    res = await SQLAgent(llm_client=model).run("top 5 vendors by MW nodes in PB and HR", user_context=PAN,
                                               connect=lambda: oracle)
    assert "Punjab" not in res.answer and "all circles" in res.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question, circle, limit", [
    ("Top 5 vendors by MW nodes in Gujarat", "GJ", 5),  # the old word list had no Gujarat: every circle was searched
    ("top 3 vendors by MW nodes in Tamil Nadu", "TN", 3),  # nor two-word names
    ("Which vendor has the most MW nodes in Bihar?", "BR", 1),
])
async def test_without_a_question_reading_the_circle_and_the_top_n_come_from_the_words(question, circle, limit):
    res = await SQLAgent(llm_client=_Model()).generate(question, user_context=PAN)
    assert res.query_plan.effective_circle_scope == (circle,) and res.query_plan.requested_limit == limit
    assert circle in res.bind_parameters.values() and f"FETCH FIRST {limit} ROWS ONLY" in res.final_sql


# 26 Dec: "Show me the degraded microwave links in Punjab" lost "degraded": the rules listed every MW link as SUCCESS, and
# "Nokia and Ericsson nodes" counted Nokia only. The rules may now answer only when they read every word.
PB = UserContext(username="pb", roles=["analyst"], permitted_circles=["PB"])
ANY_SQL = "SELECT COUNT(*) FROM NODE_DATA n WHERE n.CIRCLE = 'PB' FETCH FIRST 1 ROWS ONLY"


@pytest.mark.parametrize("question", [
    "How many Ceragon MW nodes in Punjab?",  # a vendor the rules don't know
    "How many outdoor sites in Punjab?",
    "List decommissioned nodes in Punjab",
    "How many ghost eNodeB nodes in Punjab?",  # NODE_TYPE holds one value: the rules can't ask for both
])
@pytest.mark.anyio
async def test_a_word_the_rules_dont_read_goes_to_the_model(question):
    model = _Model(ANY_SQL, ANY_SQL)
    res = await SQLAgent(llm_client=model).generate(question, user_context=PB)
    assert res.generation_path == "LLM" and model.requests


# The model drops words too: its SQL for "Ceragon MW nodes" counted every MW node, and that count was shown as the answer
@pytest.mark.parametrize("question, sql", [
    ("How many Ceragon MW nodes in Punjab?", "SELECT COUNT(*) FROM NODE_MW_DATA n WHERE n.CIRCLE = 'PB' FETCH FIRST 1 ROWS ONLY"),
    ("How many 4G cells in Punjab are from Nokia?", "SELECT COUNT(*) FROM CELL4G_DATA c WHERE c.CIRCLE = 'PB' FETCH FIRST 1 ROWS ONLY"),
    ("How many sites in Punjab have 5G?", "SELECT COUNT(*) FROM SITE_DATA s WHERE s.CIRCLE = 'PB' FETCH FIRST 1 ROWS ONLY"),
    ("How many 4G cells are on site 42326_PB?", "SELECT COUNT(*) FROM CELL4G_DATA c WHERE c.CIRCLE = 'PB' FETCH FIRST 1 ROWS ONLY"),
    # the real model's two mistakes for one question: "down" left out, and a vendor nobody asked for
    ("List RAN nodes in Punjab that are down", "SELECT n.NODE_ID FROM NODE_DATA n WHERE n.CIRCLE = 'PB' FETCH FIRST 9 ROWS ONLY"),
    ("List RAN nodes in Punjab with a single board",
     "SELECT n.NODE_ID FROM NODE_DATA n WHERE n.CIRCLE = 'PB' AND n.VENDOR = 'NOKIA' FETCH FIRST 9 ROWS ONLY"),
])
@pytest.mark.anyio
async def test_model_sql_that_leaves_out_a_word_of_the_question_is_not_used(question, sql):
    res = await SQLAgent(llm_client=_Model(sql)).generate(question, user_context=PB)
    assert res.status == SQLGenerationStatus.INSUFFICIENT_SCHEMA and res.final_sql is None


@pytest.mark.anyio
async def test_a_row_filter_that_can_never_be_true_goes_back_to_the_model():
    """The real model wrote AND for OR in NETIQ's "not deleted" filter: the count is then always 0."""
    never = "SELECT COUNT(*) FROM CELL4G_DATA c WHERE c.STATUS IS NULL AND c.STATUS <> 'DELETE' AND c.IS_ACTIVE = 0 FETCH FIRST 1 ROWS ONLY"
    model = _Model(never, never.replace("c.STATUS IS NULL AND c.STATUS <> 'DELETE'", "(c.STATUS IS NULL OR c.STATUS <> 'DELETE')"))
    res = await SQLAgent(llm_client=model).generate("How many 4G cells in Punjab are inactive?", user_context=PB)
    assert res.status == SQLGenerationStatus.SUCCESS and res.repair_attempts == 1 and "IS NULL OR" in res.final_sql


@pytest.mark.parametrize("question, sql", [
    ("How many Ceragon MW nodes in Punjab?",
     "SELECT COUNT(*) FROM NODE_MW_DATA n WHERE n.CIRCLE = 'PB' AND n.VENDOR = 'CERAGON' FETCH FIRST 1 ROWS ONLY"),
    ("How many MW links in Punjab have more than 400 capacity?",  # "more than" and "capacity": the model knows these
     "SELECT COUNT(*) FROM VW_MW_TR_LINK_REPORT v WHERE v.CIRCLE = 'PB' AND v.HOP_CAPACITY > 400 FETCH FIRST 1 ROWS ONLY"),
    ("How many 4G cells in Punjab are down?",
     "SELECT COUNT(*) FROM CELL4G_DATA c WHERE c.CIRCLE = 'PB' AND c.IS_ACTIVE = 0 FETCH FIRST 1 ROWS ONLY"),
    ("List MW nodes in Punjab sorted by node name",
     "SELECT n.NODE_NAME FROM NODE_MW_DATA n WHERE n.CIRCLE = 'PB' ORDER BY n.NODE_NAME FETCH FIRST 10 ROWS ONLY"),
])
@pytest.mark.anyio
async def test_model_sql_that_holds_every_word_is_used(question, sql):
    res = await SQLAgent(llm_client=_Model(sql)).generate(question, user_context=PB)
    assert res.status == SQLGenerationStatus.SUCCESS and res.generation_path == "LLM"


@pytest.mark.parametrize("question", [
    "Show me the degraded microwave links in Punjab.",
    "How many congested MW links in Punjab?",
    "Show me all sites in Punjab where the microwave link is degraded.",  # the model invented LINK_TYPE = 'DEGRADED'
])
@pytest.mark.anyio
async def test_a_link_state_netiq_doesnt_hold_gives_no_sql(question):
    model = _Model()
    res = await SQLAgent(llm_client=model).generate(question, user_context=PB)
    assert res.status == SQLGenerationStatus.UNSUPPORTED and res.final_sql is None and model.requests == []


@pytest.mark.parametrize("question, column, values", [
    ("How many Nokia and Ericsson nodes in Punjab?", "VENDOR", {"NOKIA", "ERICSSON"}),
    ("How many eNodeB and gNodeB nodes in Punjab?", "NODE_TYPE", {"ENODEB", "GNODEB"}),
])
@pytest.mark.anyio
async def test_two_vendors_or_node_types_are_both_counted_each_with_its_own_number(question, column, values):
    res = await SQLAgent(llm_client=_Model()).generate(question, user_context=PB)
    assert res.generation_path == "DETERMINISTIC" and values <= set(res.bind_parameters.values())
    assert f"GROUP BY t1.{column}" in res.final_sql


@pytest.mark.anyio
async def test_a_list_of_two_vendors_has_both():
    res = await SQLAgent(llm_client=_Model()).generate("List Nokia and Ericsson nodes in Punjab", user_context=PB)
    assert {"NOKIA", "ERICSSON"} <= set(res.bind_parameters.values()) and "GROUP BY" not in res.final_sql


@pytest.mark.parametrize("question", [
    "How many nodes are there in Punjab?", "Show me all the sites in Punjab circle", "please list MW links in Punjab",
    "Punjab me kitne 4G cells hai", "Total number of Nokia nodes in PB", "Can you give me the count of 5G cells for Punjab?",
    "which vendor has the most nodes in Punjab", "Top 3 vendors by node count in Punjab", "Count MW nodes vendor wise in Punjab",
    "What is the total count of eNodeBs present in Punjab right now?", "4G cells with missing TAC in Punjab",
])
@pytest.mark.anyio
async def test_everyday_wording_stays_on_the_rules(question):
    res = await SQLAgent(llm_client=_Model()).generate(question, user_context=PB)
    assert res.generation_path == "DETERMINISTIC", question
