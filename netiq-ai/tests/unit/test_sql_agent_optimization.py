"""Automated tests for SQL Agent optimization (Steps 2-11)."""

from __future__ import annotations

import re

import pytest

from app.agents.sql_agent import SQLAgent
from app.orchestrator.chat_service import ChatService
from app.sql.plan_cache import SQLPlanTemplateCache
from src.adapters.oracle.connection import OracleConnectionPool
from src.schemas.chat import ChatRequest, ChatResponse
from src.schemas.intent import ExtractionStatus, IntentCategory, IntentResult
from src.schemas.sql_registry import SQLGenerationStatus
from src.schemas.user import UserContext
from src.security.sql_guard import OracleSQLGuard, SQLSecurityError
from src.settings.env import settings

ADMIN_USER = UserContext(username="opt_admin", roles=["admin"], permitted_circles=["*"], is_admin=True)
DL_USER = UserContext(username="dl_user", roles=["analyst"], permitted_circles=["DL"], is_admin=False)
BR_USER = UserContext(username="br_user", roles=["analyst"], permitted_circles=["BR"], is_admin=False)


@pytest.mark.anyio
async def test_cache_hit_and_zero_auth_leakage():
    cache = SQLPlanTemplateCache(max_size=16, ttl_seconds=60.0)
    agent = SQLAgent(plan_cache=cache)

    r1 = await agent.generate("How many ghost nodes are in Delhi?", user_context=ADMIN_USER, explicit_circle="DL")
    assert r1.status == SQLGenerationStatus.SUCCESS
    assert r1.generation_path == "DETERMINISTIC"
    assert r1.cache_hit is False
    assert r1.performance is not None
    assert r1.performance.end_to_end_ms >= 0.0

    r2 = await agent.generate("How many ghost nodes are in Bihar?", user_context=BR_USER, explicit_circle="BR")
    assert r2.status == SQLGenerationStatus.SUCCESS
    assert r2.generation_path == "CACHE"
    assert r2.cache_hit is True
    assert r2.bind_parameters["circle_1"] == "BR"

    r3 = await agent.generate("How many ghost nodes are in Delhi?", user_context=BR_USER, explicit_circle="DL")
    assert r3.status == SQLGenerationStatus.UNAUTHORIZED
    assert r3.final_sql is None

    assert cache.get(("stale",), metadata_version="old-version") is None


@pytest.mark.parametrize("first, second", [
    ("show 4G nodes in Bihar", "show 5G nodes in Bihar"),
    ("how many 4G nodes in Bihar", "how many 2G nodes in Bihar"),
])
@pytest.mark.anyio
async def test_another_technology_never_gets_the_cached_sql_of_the_first(first, second):
    """29 Dec: "5G nodes" after "4G nodes" got the SQL with :tech_4g and the value tech_5g, which Oracle refuses."""
    agent = SQLAgent(plan_cache=SQLPlanTemplateCache())
    await agent.generate(first, user_context=ADMIN_USER)
    res = await agent.generate(second, user_context=ADMIN_USER)
    assert res.status == SQLGenerationStatus.SUCCESS
    assert set(re.findall(r":(\w+)", res.final_sql)) == set(res.bind_parameters)


@pytest.mark.anyio
async def test_is_not_null_and_oracle_empty_string_semantics():
    agent = SQLAgent(plan_cache=SQLPlanTemplateCache())
    res_null = await agent.generate("Find 4G cells with missing TAC.", user_context=ADMIN_USER)
    assert res_null.status == SQLGenerationStatus.SUCCESS
    assert "TRIM(t1.TAC_ID) IS NULL" in res_null.final_sql
    assert "= ''" not in res_null.final_sql

    res_not_null = await agent.generate("Show 4G cells where TAC is not null in Delhi", user_context=DL_USER, explicit_circle="DL")
    assert res_not_null.status == SQLGenerationStatus.SUCCESS
    assert res_not_null.generation_path == "DETERMINISTIC"
    assert res_not_null.llm_invoked is False
    assert "t1.TAC_ID IS NOT NULL" in res_not_null.final_sql


def test_sql_guard_enforces_selected_schema_context():
    with pytest.raises(SQLSecurityError, match="outside the selected schema context"):
        OracleSQLGuard.validate_query(
            "SELECT SITE_ID FROM SITE_DATA WHERE CIRCLE = 'DL' FETCH FIRST 10 ROWS ONLY",
            user=DL_USER,
            allowed_tables={"NODE_DATA"},
        )


def test_oracle_connection_pool_and_mocked_execution_timings():
    events: list[str] = []

    class _FakeConn:
        call_timeout = 0
        current_schema = None

        def ping(self):
            events.append("ping")

        def rollback(self):
            events.append("rollback")

        def close(self):
            events.append("close")

    class _FakePool:
        def acquire(self):
            events.append("acquire")
            return _FakeConn()

        def release(self, c):
            events.append("release")

        def close(self):
            events.append("pool_close")

    pool = OracleConnectionPool(min_size=1, max_size=2, pool_factory=lambda **kw: _FakePool())
    with pool.acquire() as c:
        assert c is not None
    pool.close()
    assert events == ["acquire", "ping", "rollback", "release", "pool_close"]


@pytest.mark.anyio
async def test_sql_agent_run_profiles_mocked_oracle_execution(monkeypatch):
    monkeypatch.setattr(settings, "live_sql_execution_enabled", True)

    class _FakeCursor:
        description = [("RECORD_COUNT",)]

        def execute(self, sql, binds=None):
            return None

        def fetchmany(self, n):
            return [] if n == 5 else [(7,)]

    class _FakeConn:
        call_timeout = 0

        def cursor(self):
            return _FakeCursor()

        def rollback(self):
            pass

        def close(self):
            pass

    agent = SQLAgent(plan_cache=SQLPlanTemplateCache())
    res = await agent.run(
        "How many ghost nodes are in Delhi?",
        user_context=DL_USER,
        explicit_circle="DL",
        connect=lambda: _FakeConn(),
    )
    assert res.execution_status == "EXECUTED"
    assert res.live_execution is True
    assert res.rows == [[7]]
    assert res.performance is not None
    assert res.performance.execution_total_ms >= 0.0
    assert res.performance.end_to_end_ms >= res.performance.generation_total_ms


@pytest.mark.anyio
async def test_chat_service_sql_fallback_reuses_cached_intent_without_duplicate_nlu():
    calls: list[str] = []
    svc = ChatService.__new__(ChatService)
    svc._nlu_contexts = {}
    svc._last_request_intents = {}

    sample_intent = IntentResult(
        original_question="How many ghost nodes are in Delhi?",
        intent=IntentCategory.REPORT,
        extraction_status=ExtractionStatus.SUCCESS,
    )

    class _FakeIntentSvc:
        async def understand(self, q, **kw):
            calls.append(q)
            return sample_intent

    svc.intent_service = _FakeIntentSvc()
    req = ChatRequest(request_id="req-opt-1", query="How many ghost nodes are in Delhi?", session_id="s1")
    svc._last_request_intents[req.request_id] = (req.query, sample_intent)

    api_reply = ChatResponse(
        request_id=req.request_id,
        session_id="s1",
        status="NO_MATCH",
        intent="REPORT",
        agent="REPORT_SELECTOR",
        answer="No matching report.",
    )
    out = await svc._sql_fallback(req, DL_USER, api_reply)
    assert out is None
    assert calls == []

