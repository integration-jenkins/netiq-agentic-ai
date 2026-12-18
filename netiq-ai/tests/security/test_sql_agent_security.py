"""Security tests for real NETIQ schema, alias-aware SQLGuard, circle isolation, and /v1/agents/test."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.agents.sql_agent import SQLAgent
from src.adapters.oracle.read_only import LiveSQLDisabledError, run_read_only
from src.api.app import create_app
from src.schemas.intent import ExtractionStatus, IntentCategory, IntentResult, UnresolvedEntity
from src.schemas.sql_registry import SQLGenerationStatus
from src.schemas.user import UserContext
from src.security.circle_access import UnauthorizedCircleError
from src.security.sql_guard import OracleSQLGuard, SQLSecurityError

DL_USER = UserContext(username="dl_user", roles=["analyst"], permitted_circles=["DL"], is_admin=False)
ADMIN_USER = UserContext(username="admin", roles=["admin", "developer"], permitted_circles=["*"], is_admin=True)


def test_real_schema_blocks_select_star_union_and_wrong_alias():
    with pytest.raises(SQLSecurityError, match="SELECT \\*"):
        OracleSQLGuard.validate_query(
            "SELECT * FROM NODE_DATA WHERE CIRCLE = 'DL' FETCH FIRST 10 ROWS ONLY",
            user=DL_USER,
        )

    with pytest.raises(SQLSecurityError, match="Unauthorized SQL operation 'Union'"):
        OracleSQLGuard.validate_query(
            "SELECT NODE_ID FROM NODE_DATA WHERE CIRCLE = 'DL' UNION SELECT NODE_ID FROM NODE_DATA WHERE CIRCLE = 'DL' FETCH FIRST 10 ROWS ONLY",
            user=DL_USER,
        )

    # Wrong table alias: CELL_ID belongs to CELL4G_DATA, not NODE_DATA (alias n)
    with pytest.raises(SQLSecurityError, match="does not exist in approved schema for table 'NODE_DATA'"):
        OracleSQLGuard.validate_query(
            "SELECT n.CELL_ID FROM NODE_DATA n JOIN CELL4G_DATA c ON c.ENODEB_CELL = n.ID WHERE n.CIRCLE = 'DL' AND c.CIRCLE = 'DL' FETCH FIRST 10 ROWS ONLY",
            user=DL_USER,
        )


def test_real_schema_blocks_review_and_undeployed_objects():
    for blocked in ("NODE_DUPLICATE_SUMMARY", "AI_MW_DEGRADATION_SCORE", "ETHERNET_PORT", "ALL_USERS"):
        with pytest.raises(SQLSecurityError, match="not in the approved NETIQ schema"):
            OracleSQLGuard.validate_query(
                f"SELECT ID FROM {blocked} WHERE CIRCLE = 'DL' FETCH FIRST 10 ROWS ONLY",
                user=DL_USER,
            )


def test_or_bypass_blocked_and_circle_enforcer_wraps_where():
    raw_sql = "SELECT NODE_ID FROM NODE_DATA WHERE NODE_TYPE = 'GHOST' OR 2=2 FETCH FIRST 10 ROWS ONLY"
    rewritten, binds = OracleSQLGuard.enforce_circle_scope(raw_sql, user=DL_USER)
    assert binds["auth_circle_1"] == "DL"
    validated = OracleSQLGuard.validate_query(rewritten, user=DL_USER, bind_params=binds)
    assert "(NODE_TYPE = 'GHOST' OR 2 = 2) AND NODE_DATA.CIRCLE = :auth_circle_1" in validated


@pytest.mark.anyio
async def test_restricted_user_cannot_escalate_to_other_circle_or_pan_india():
    agent = SQLAgent()
    res = await agent.generate("Show ghost nodes in Mumbai", user_context=DL_USER, explicit_circle="MU")
    assert res.status == SQLGenerationStatus.UNAUTHORIZED
    assert res.final_sql is None

    # PAN India requested by restricted DL user must stay restricted to DL, never expand
    res_pan = await agent.generate("Show ghost nodes in PAN India", user_context=DL_USER)
    assert res_pan.status == SQLGenerationStatus.SUCCESS
    assert res_pan.bind_parameters["circle_1"] == "DL"


@pytest.mark.anyio
async def test_ambiguous_up_and_unverified_jh_fail_closed():
    agent = SQLAgent()
    up_intent = IntentResult(
        original_question="Show nodes in UP",
        intent=IntentCategory.REPORT,
        extraction_status=ExtractionStatus.NEEDS_CLARIFICATION,
        needs_clarification=True,
        clarification_question="Please specify Uttar Pradesh East (UE) or Uttar Pradesh West (UW).",
        unresolved_entities=[
            UnresolvedEntity(entity_type="circle", raw_value="UP", reason="Ambiguous UP", candidate_values=["UE", "UW"])
        ],
    )
    res_up = await agent.generate("Show nodes in UP", intent_result=up_intent, user_context=ADMIN_USER)
    assert res_up.status == SQLGenerationStatus.NEEDS_CLARIFICATION

    jh_intent = IntentResult(
        original_question="Show nodes in JH",
        intent=IntentCategory.REPORT,
        extraction_status=ExtractionStatus.NEEDS_CLARIFICATION,
        needs_clarification=True,
        clarification_question="Circle JH is not verified.",
        unresolved_entities=[
            UnresolvedEntity(entity_type="circle", raw_value="JH", reason="Unverified circle JH")
        ],
    )
    res_jh = await agent.generate("Show nodes in JH", intent_result=jh_intent, user_context=ADMIN_USER)
    assert res_jh.status == SQLGenerationStatus.INSUFFICIENT_SCHEMA


def test_live_oracle_execution_disabled_and_never_connects():
    called = False

    def _fake_connect():
        nonlocal called
        called = True
        raise AssertionError("Oracle connect() must never be called while LIVE_SQL_EXECUTION_ENABLED is false")

    with pytest.raises(LiveSQLDisabledError):
        run_read_only(
            "SELECT NODE_ID FROM NODE_DATA WHERE CIRCLE = 'DL' FETCH FIRST 10 ROWS ONLY",
            user=DL_USER,
            connect=_fake_connect,
        )
    assert called is False


def test_agents_test_endpoint_sql_agent_diagnostic(monkeypatch):
    from src.security import authentication
    monkeypatch.setattr(authentication.AuthManager, "authenticate_incoming_request", lambda **kw: ADMIN_USER)

    client = TestClient(create_app())
    resp = client.post(
        "/v1/agents/test",
        json={"agent": "sql_agent", "question": "How many ghost nodes are in Delhi?", "circle": "DL"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "SUCCESS"
    assert body["validation_status"] == "VALIDATED_READ_ONLY"
    assert body["structured_json"]["live_execution"] is False
    assert "NODE_DATA" in body["structured_json"]["selected_database_objects"]
    assert "COUNT(*)" in body["structured_json"]["final_sql"]
