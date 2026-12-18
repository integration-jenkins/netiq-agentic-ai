"""Automated tests for NETIQ SQL schema registry, mapping, readiness, and generation (Phases 13A-C)."""

from __future__ import annotations

from types import SimpleNamespace
import pytest

from app.agents.sql_agent import SQLAgent
from app.sql.registry import get_schema_registry
from src.schemas.sql_registry import AccessClassification, SQLGenerationStatus
from src.schemas.user import UserContext

ADMIN_USER = UserContext(username="netiq_admin", roles=["admin"], permitted_circles=["*"], is_admin=True)
DL_USER = UserContext(username="dl_user", roles=["analyst"], permitted_circles=["DL"], is_admin=False)
MULTI_USER = UserContext(username="dl_mu_user", roles=["analyst"], permitted_circles=["DL", "MU"], is_admin=False)


def test_metadata_reconciliation_counts_and_exclusions():
    reg = get_schema_registry()
    rec = reg.reconciliation

    assert rec.total_objects == 139
    assert rec.object_type_counts == {"Table": 62, "View": 41, "Materialized view": 36}
    assert rec.total_columns == 3467
    assert rec.reports_count == 60
    assert rec.objects_in_data_model_missing_in_schema_map == ()
    assert rec.objects_in_schema_map_missing_in_data_model == ()
    assert rec.deployed_allow_objects == 65
    assert rec.sql_eligible_objects == 63
    assert set(rec.undeployed_allow_objects) == {"AI_MW_DEGRADATION_SCORE", "STABLE_DETAIL_VIEW"}
    assert set(rec.blocked_no_circle_strategy) == {"ETHERNET_PORT", "SITE_PREDICTION_VIEW"}

    # Review, Deny, Not needed, and undeployed objects must NEVER be sql_eligible
    for review_name in (
        "NODE_DUPLICATE_SUMMARY",
        "CELL2G_DUPLICATE_SUMMARY",
        "CELL4G_DUPLICATE_SUMMARY",
        "CELL5G_DUPLICATE_SUMMARY",
        "IP_AUDIT_REPORT_MV",
        "SITE_ID_VALIDATION_VIEW",
        "NODE_VIEW",
    ):
        obj = reg.get_object(review_name)
        assert obj is not None
        assert obj.access_classification == AccessClassification.REVIEW
        assert obj.sql_eligible is False

    assert reg.get_object("AI_MW_DEGRADATION_SCORE").sql_eligible is False
    assert reg.get_object("ETHERNET_PORT").sql_eligible is False


def test_report_scoped_semantic_mappings():
    reg = get_schema_registry()
    by_scope = {(m.term, m.report_scope): (m.object_name, m.column_name) for m in reg.semantic_mappings}

    assert by_scope[("manufacturer", "node-report")] == ("NODE_DATA", "VENDOR")
    assert by_scope[("manufacturer", "boards")] == ("BOARD_DATA", "VENDOR_NAME")
    assert by_scope[("ems ip", "*")] == ("NODE_DATA", "NMS_IP")
    assert by_scope[("board serial number", "boards")] == ("BOARD_DATA", "SR_NUMBER")
    assert by_scope[("4g earfcn dl", "4g")] == ("CELL4G_DATA", "DOWNLINK_EARFCN")
    assert by_scope[("5g narfcn dl", "5g")] == ("CELL5G_DATA", "DOWNLINK_EARFCN")
    assert by_scope[("node type", "*")] == ("NODE_DATA", "NODE_TYPE")


@pytest.mark.anyio
async def test_pending_domains_fail_closed():
    agent = SQLAgent()
    for q in (
        "Show FTTH OLT ports in Delhi",
        "Show Wireline logical interfaces in Mumbai",
        "Show UBR links in Maharashtra",  # MW is ready since 18 Dec (mw.yaml); UBR is still pending
    ):
        res = await agent.generate(q, user_context=ADMIN_USER)
        assert res.status == SQLGenerationStatus.DOMAIN_METADATA_PENDING
        assert res.final_sql is None
        assert res.live_execution is False


@pytest.mark.anyio
async def test_unresolved_ran_fields_return_insufficient_schema():
    agent = SQLAgent()
    for q in (
        "Show RAN IP interfaces with serving plane in Delhi",
        "Show connected board and port for RAN nodes in Delhi",
        "Show 4G cells by frequency band in Delhi",
    ):
        res = await agent.generate(q, user_context=ADMIN_USER)
        assert res.status == SQLGenerationStatus.INSUFFICIENT_SCHEMA
        assert res.readiness.missing_fields
        assert res.llm_invoked is False


@pytest.mark.anyio
@pytest.mark.parametrize(
    "question, expected_status, must_contain",
    [
        ("Show all ghost nodes in Delhi.", SQLGenerationStatus.SUCCESS, ("NODE_DATA", "NODE_TYPE = :node_type", "STATUS <> 'DELETE'", "FETCH FIRST")),
        ("How many ghost nodes are in Delhi?", SQLGenerationStatus.SUCCESS, ("COUNT(*)", "NODE_DATA", "NODE_TYPE = :node_type")),
        ("Show Nokia 4G nodes in Bihar.", SQLGenerationStatus.SUCCESS, ("NODE_DATA", "UPPER(TRIM(t1.VENDOR)) = :vendor", "INSTR(t1.SUPPORTED_TECHNOLOGY, :tech_4g) > 0")),
        ("Show all 5G cells in Mumbai.", SQLGenerationStatus.SUCCESS, ("CELL5G_DATA", "t1.CIRCLE = :circle_1")),
        ("Give vendor-wise RAN node counts in Kerala.", SQLGenerationStatus.SUCCESS, ("COUNT(*)", "GROUP BY t1.VENDOR", "NODE_DATA")),
        ("Which vendor has the maximum number of RAN nodes?", SQLGenerationStatus.SUCCESS, ("GROUP BY t1.VENDOR", "ORDER BY RECORD_COUNT DESC", "FETCH FIRST 1 ROWS ONLY")),
        ("Count unique RAN sites in Delhi.", SQLGenerationStatus.SUCCESS, ("COUNT(DISTINCT t1.SITE_ID)", "SITE_DATA")),
        ("Compare RAN node counts in Delhi and Mumbai.", SQLGenerationStatus.SUCCESS, ("GROUP BY t1.CIRCLE", "t1.CIRCLE IN (:circle_1, :circle_2)")),
        ("Show boards associated with a RAN node.", SQLGenerationStatus.SUCCESS, ("BOARD_DATA", "JOIN NODE_DATA", "t1.NODE_DATA = t2.ID")),
        ("Show 4G cells and their corresponding parent node.", SQLGenerationStatus.SUCCESS, ("CELL4G_DATA", "JOIN NODE_DATA", "t1.ENODEB_CELL = t2.ID")),
        ("Find 4G cells with missing TAC.", SQLGenerationStatus.SUCCESS, ("CELL4G_DATA", "t1.TAC_ID IS NULL")),
        ("Show nodes with missing site IDs.", SQLGenerationStatus.SUCCESS, ("NODE_DATA", "t1.SITE_FOR_NODE IS NULL")),
        ("Show RAN cabinet inventory for Karnataka.", SQLGenerationStatus.SUCCESS, ("CABINET_DATA", "t1.CIRCLE = :circle_1")),
        ("How many nodes support both 4G and 5G?", SQLGenerationStatus.SUCCESS, ("COUNT(*)", "INSTR(t1.SUPPORTED_TECHNOLOGY, :tech_4g) > 0", "INSTR(t1.SUPPORTED_TECHNOLOGY, :tech_5g) > 0")),
        ("Show RAN records removed last week.", SQLGenerationStatus.INSUFFICIENT_SCHEMA, ()),
    ],
)
async def test_fifteen_ran_evaluation_questions(question, expected_status, must_contain):
    agent = SQLAgent()
    circle_hint = "DL" if "Delhi" in question else ("BR" if "Bihar" in question else ("MU" if "Mumbai" in question else ("KL" if "Kerala" in question else ("KK" if "Karnataka" in question else None))))
    # For Delhi+Mumbai comparison, pass both circles via intent_result or explicit test
    if "Delhi and Mumbai" in question:
        from app.orchestrator.intent_understanding import IntentUnderstandingService
        intent_res = await IntentUnderstandingService().understand(question)
        res = await agent.generate(question, intent_result=intent_res, user_context=ADMIN_USER)
    else:
        res = await agent.generate(question, user_context=ADMIN_USER, explicit_circle=circle_hint)

    assert res.status == expected_status
    assert res.live_execution is False
    if expected_status == SQLGenerationStatus.SUCCESS:
        assert res.final_sql is not None
        assert res.validation_status == "VALIDATED_READ_ONLY"
        for fragment in must_contain:
            assert fragment in res.final_sql, f"Expected '{fragment}' in {res.final_sql}"
        if "Mumbai" in question:
            assert "MU" in res.bind_parameters.values()
        if "Karnataka" in question:
            assert "KK" in res.bind_parameters.values()


@pytest.mark.anyio
async def test_llm_path_repair_and_circle_injection():
    calls: list[str] = []

    class _FakeLLMClient:
        async def generate_sql(self, requirement: str, schema_info: str | None = None, model: str | None = None):
            calls.append(requirement)
            if len(calls) == 1:
                # Missing row limit triggers 1 bounded repair
                return SimpleNamespace(
                    response_text="SELECT NODE_ID, NODE_NAME FROM NODE_DATA WHERE NODE_TYPE = 'GHOST'",
                    model="qwen2.5-coder:7b",
                )
            return SimpleNamespace(
                response_text="SELECT NODE_ID, NODE_NAME FROM NODE_DATA WHERE NODE_TYPE = 'GHOST' FETCH FIRST 25 ROWS ONLY",
                model="qwen2.5-coder:7b",
            )

    agent = SQLAgent(llm_client=_FakeLLMClient())
    res = await agent.generate(
        "Show ghost nodes in Delhi",
        user_context=DL_USER,
        explicit_circle="DL",
        force_llm=True,
    )
    assert len(calls) == 2
    assert res.repair_attempts == 1
    assert res.status == SQLGenerationStatus.SUCCESS
    assert res.llm_invoked is True
    assert "CIRCLE" in res.final_sql
    assert res.bind_parameters.get("auth_circle_1") == "DL"
    assert res.live_execution is False
