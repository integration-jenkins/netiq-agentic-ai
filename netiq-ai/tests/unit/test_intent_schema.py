"""Unit tests for WBS 3.3 Intent Detection and Entity Extraction Pydantic v2 schemas."""

from datetime import date, datetime, timezone
import json
import pytest
from pydantic import ValidationError

from src.schemas.chat import ChatRequest, ChatResponse
from src.schemas.execution_plan import ExecutionPlan, ExecutionStep, PlanIntent
from src.schemas.intent import (
    CANONICAL_GEOGRAPHIC_CIRCLES,
    DraftExtractedEntities,
    EntityFilter,
    EntityOrigin,
    EntityProvenance,
    ExtractedEntities,
    ExtractionSource,
    ExtractionStatus,
    FilterOperator,
    FollowUpContext,
    IntentCategory,
    IntentExtractionDraft,
    IntentResult,
    RequestedCircleScope,
    RequestedOperation,
    SortDirection,
    SubRequest,
    TimeRange,
    UnresolvedEntity,
)
from src.schemas.reports import ReportQuery


def test_1_valid_report_intent():
    res = IntentResult(
        original_question="Show 4G cells in Bihar",
        intent=IntentCategory.REPORT,
        operations=[RequestedOperation.LIST],
        entities=ExtractedEntities(
            domains=["RAN"],
            circles=["BR"],
            requested_circle_scope=RequestedCircleScope.SPECIFIC,
            technologies=["4G"],
            report_candidates=["RAN_CELL_4G"],
            report_codes=["4g"],
        ),
    )
    assert res.intent == IntentCategory.REPORT
    assert res.extraction_status == ExtractionStatus.SUCCESS


def test_2_valid_knowledge_intent():
    res = IntentResult(
        original_question="What is a ghost node?",
        intent=IntentCategory.KNOWLEDGE,
        operations=[RequestedOperation.EXPLAIN],
    )
    assert res.intent == IntentCategory.KNOWLEDGE
    assert res.operations == [RequestedOperation.EXPLAIN]


def test_3_valid_combined_knowledge_and_report_request():
    res = IntentResult(
        original_question="Explain ghost nodes and count duplicate MW nodes in Punjab.",
        intent=IntentCategory.COMBINED,
        operations=[RequestedOperation.EXPLAIN, RequestedOperation.COUNT, RequestedOperation.DUPLICATE_ANALYSIS],
        sub_requests=[
            SubRequest(
                sub_request_id="sub_1",
                intent=IntentCategory.KNOWLEDGE,
                operations=[RequestedOperation.EXPLAIN],
                entities=ExtractedEntities(node_types=["Ghost Node"]),
                question_segment="Explain ghost nodes",
            ),
            SubRequest(
                sub_request_id="sub_2",
                intent=IntentCategory.REPORT,
                operations=[RequestedOperation.COUNT, RequestedOperation.DUPLICATE_ANALYSIS],
                entities=ExtractedEntities(
                    domains=["MW"],
                    circles=["PB"],
                    requested_circle_scope=RequestedCircleScope.SPECIFIC,
                    report_candidates=["MW_DUPLICATE_NODE_AUDIT"],
                ),
                question_segment="count duplicate MW nodes in Punjab",
            ),
        ],
    )
    assert res.intent == IntentCategory.COMBINED
    assert len(res.sub_requests) == 2

    # Combined without >= 2 sub_requests must fail
    with pytest.raises(ValidationError, match="at least 2 sub_requests"):
        IntentResult(
            original_question="Explain ghost nodes and count duplicate MW nodes in Punjab.",
            intent=IntentCategory.COMBINED,
            operations=[RequestedOperation.EXPLAIN, RequestedOperation.COUNT],
        )


def test_4_count_plus_group_by_operations():
    res = IntentResult(
        original_question="Give me vendor-wise MW node counts in Mumbai.",
        intent=IntentCategory.REPORT,
        operations=[RequestedOperation.COUNT, RequestedOperation.GROUP_BY],
        entities=ExtractedEntities(
            domains=["MW"],
            circles=["MU"],
            requested_circle_scope=RequestedCircleScope.SPECIFIC,
            group_by=["vendor"],
            metrics=["count"],
        ),
    )
    assert RequestedOperation.COUNT in res.operations
    assert RequestedOperation.GROUP_BY in res.operations


def test_5_6_7_multiple_circles_vendors_technologies():
    ent = ExtractedEntities(
        circles=["MH", "GJ", "DL"],
        requested_circle_scope=RequestedCircleScope.SPECIFIC,
        vendors=["Nokia", "Ericsson", "Huawei"],
        technologies=["2G", "4G", "5G"],
    )
    assert len(ent.circles) == 3
    assert len(ent.vendors) == 3
    assert len(ent.technologies) == 3


def test_8_comparison_operands_preserve_separate_entity_associations():
    res = IntentResult(
        original_question="Compare Nokia 4G cells in Maharashtra with Ericsson 5G cells in Gujarat.",
        intent=IntentCategory.REPORT,
        operations=[RequestedOperation.COMPARE],
        entities=ExtractedEntities(comparison_dimension="multi_operand"),
        sub_requests=[
            SubRequest(
                sub_request_id="op_1",
                intent=IntentCategory.REPORT,
                operations=[RequestedOperation.LIST],
                entities=ExtractedEntities(
                    domains=["RAN"],
                    circles=["MH"],
                    requested_circle_scope=RequestedCircleScope.SPECIFIC,
                    vendors=["Nokia"],
                    technologies=["4G"],
                    report_candidates=["RAN_CELL_4G"],
                ),
                question_segment="Nokia 4G cells in Maharashtra",
            ),
            SubRequest(
                sub_request_id="op_2",
                intent=IntentCategory.REPORT,
                operations=[RequestedOperation.LIST],
                entities=ExtractedEntities(
                    domains=["RAN"],
                    circles=["GJ"],
                    requested_circle_scope=RequestedCircleScope.SPECIFIC,
                    vendors=["Ericsson"],
                    technologies=["5G"],
                    report_candidates=["RAN_CELL_5G"],
                ),
                question_segment="Ericsson 5G cells in Gujarat",
            ),
        ],
    )
    assert res.sub_requests[0].entities.vendors == ["Nokia"]
    assert res.sub_requests[0].entities.circles == ["MH"]
    assert res.sub_requests[1].entities.vendors == ["Ericsson"]
    assert res.sub_requests[1].entities.circles == ["GJ"]


def test_9_missing_optional_fields():
    res = IntentResult(
        original_question="Hello",
        intent=IntentCategory.GREETING_OR_HELP,
    )
    assert res.entities.circles == []
    assert res.entities.limit is None
    assert res.entities.time_range is None
    assert res.warnings == []


def test_10_explicit_versus_inferred_provenance():
    p_exp = EntityProvenance(
        entity_path="entities.circles[0]",
        normalized_value="MU",
        original_text="Mumbai",
        origin=EntityOrigin.EXPLICIT,
        extraction_source=ExtractionSource.DETERMINISTIC,
    )
    p_inf = EntityProvenance(
        entity_path="entities.domains[0]",
        normalized_value="RAN",
        original_text="4G cells",
        origin=EntityOrigin.INFERRED,
        extraction_source=ExtractionSource.LLM,
    )
    assert p_exp.origin == EntityOrigin.EXPLICIT
    assert p_inf.origin == EntityOrigin.INFERRED


def test_11_followup_context():
    ctx = FollowUpContext(
        is_followup=True,
        requires_previous_context=True,
        inherited_fields=["report_candidates", "technologies"],
        overridden_fields=["circles"],
        removed_fields=["vendors"],
        referenced_result_id="res-12345",
    )
    assert ctx.is_followup is True
    assert ctx.referenced_result_id == "res-12345"


def test_12_clarification_outcome():
    res = IntentResult(
        original_question="Show nodes in Uttar Pradesh.",
        intent=IntentCategory.REPORT,
        extraction_status=ExtractionStatus.NEEDS_CLARIFICATION,
        needs_clarification=True,
        clarification_question="Did you mean Uttar Pradesh East (UE) or Uttar Pradesh West (UW)?",
        unresolved_entities=[
            UnresolvedEntity(
                entity_type="circle",
                raw_value="Uttar Pradesh",
                reason="Ambiguous without East or West",
                candidate_values=["UE", "UW"],
            )
        ],
    )
    assert res.extraction_status == ExtractionStatus.NEEDS_CLARIFICATION
    assert res.needs_clarification is True

    # Missing clarification_question must raise
    with pytest.raises(ValidationError, match="clarification_question"):
        IntentResult(
            original_question="Show nodes in Uttar Pradesh.",
            intent=IntentCategory.REPORT,
            extraction_status=ExtractionStatus.NEEDS_CLARIFICATION,
            needs_clarification=True,
        )


def test_13_unsupported_outcome():
    res = IntentResult(
        original_question="Show today's live network alarms.",
        intent=IntentCategory.UNSUPPORTED,
        extraction_status=ExtractionStatus.UNSUPPORTED,
        unsupported_reason="Real-time network alarms are outside NETIQ inventory report scope.",
    )
    assert res.extraction_status == ExtractionStatus.UNSUPPORTED
    assert res.intent == IntentCategory.UNSUPPORTED


def test_14_technical_extraction_failure():
    res = IntentResult(
        original_question="Show 4G cells",
        intent=None,
        extraction_status=ExtractionStatus.FAILED,
        warnings=["Ollama connection timed out during structured extraction."],
    )
    assert res.extraction_status == ExtractionStatus.FAILED
    assert res.intent is None

    # Failed cannot have needs_clarification=True
    with pytest.raises(ValidationError, match="FAILED extraction"):
        IntentResult(
            original_question="Show 4G cells",
            intent=None,
            extraction_status=ExtractionStatus.FAILED,
            needs_clarification=True,
        )


def test_15_16_unknown_intent_and_operation_enum_rejected():
    with pytest.raises(ValidationError):
        IntentResult(original_question="Test", intent="INVALID_INTENT")  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        IntentResult(
            original_question="Test",
            intent=IntentCategory.REPORT,
            operations=["INVALID_OP"],  # type: ignore[list-item]
        )


def test_17_18_filter_operator_and_value_compatibility():
    # Invalid operator
    with pytest.raises(ValidationError):
        EntityFilter(field="vendor", operator="REGEX_MAGIC", value="Nokia")  # type: ignore[arg-type]

    # IN requires a non-empty list
    with pytest.raises(ValidationError, match="non-empty list"):
        EntityFilter(field="vendor", operator=FilterOperator.IN, value="Nokia")

    # BETWEEN requires 2 elements
    with pytest.raises(ValidationError, match="2-element"):
        EntityFilter(field="count", operator=FilterOperator.BETWEEN, value=[10])

    # IS_NULL requires None
    with pytest.raises(ValidationError, match="must not carry a literal"):
        EntityFilter(field="remarks", operator=FilterOperator.IS_NULL, value="x")

    # EQ requires scalar
    with pytest.raises(ValidationError, match="single non-null scalar"):
        EntityFilter(field="vendor", operator=FilterOperator.EQ, value=["Nokia", "Ericsson"])

    # Valid filters
    assert EntityFilter(field="vendor", operator=FilterOperator.IN, value=["Nokia", "Ericsson"]).operator == FilterOperator.IN
    assert EntityFilter(field="remarks", operator=FilterOperator.IS_NULL, value=None).value is None


def test_19_20_21_requested_limit_validation():
    with pytest.raises(ValidationError):
        ExtractedEntities(limit=-5)
    with pytest.raises(ValidationError):
        ExtractedEntities(limit=0)

    ent = ExtractedEntities(limit=1000)
    assert ent.limit == 1000  # Distinct from API page size ceiling (500)


def test_22_invalid_date_ordering_rejected():
    with pytest.raises(ValidationError, match="cannot be after end_date"):
        TimeRange(raw_expression="bad range", start_date=date(2026, 12, 10), end_date=date(2026, 12, 1))

    with pytest.raises(ValidationError, match="cannot be after end_datetime"):
        TimeRange(
            raw_expression="bad ts",
            start_datetime=datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc),
            end_datetime=datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc),
        )


def test_23_24_25_circle_scope_invariants():
    with pytest.raises(ValidationError, match="SPECIFIC requires at least one"):
        ExtractedEntities(requested_circle_scope=RequestedCircleScope.SPECIFIC, circles=[])

    with pytest.raises(ValidationError, match="ALL cannot simultaneously specify"):
        ExtractedEntities(requested_circle_scope=RequestedCircleScope.ALL, circles=["DL"])

    with pytest.raises(ValidationError, match="UNSPECIFIED cannot contain"):
        ExtractedEntities(requested_circle_scope=RequestedCircleScope.UNSPECIFIED, circles=["DL"])

    ent_all = ExtractedEntities(requested_circle_scope=RequestedCircleScope.ALL)
    ent_unspec = ExtractedEntities(requested_circle_scope=RequestedCircleScope.UNSPECIFIED)
    assert ent_all.requested_circle_scope != ent_unspec.requested_circle_scope


@pytest.mark.parametrize("code", sorted(CANONICAL_GEOGRAPHIC_CIRCLES))
def test_26_27_all_23_canonical_circles_accepted(code: str):
    ent = ExtractedEntities(circles=[code], requested_circle_scope=RequestedCircleScope.SPECIFIC)
    assert ent.circles == [code]
    assert "MU" in CANONICAL_GEOGRAPHIC_CIRCLES
    assert "KK" in CANONICAL_GEOGRAPHIC_CIRCLES


@pytest.mark.parametrize("invalid_code", ["UP", "JH", "FTTH", "WIRELINE", "ROTN", "ROB", "KA", "DELHI"])
def test_28_29_30_31_non_canonical_circles_rejected_in_validated_entities(invalid_code: str):
    with pytest.raises(ValidationError, match="Invalid canonical geographic circle code"):
        ExtractedEntities(circles=[invalid_code], requested_circle_scope=RequestedCircleScope.SPECIFIC)


def test_29_30_31_32_raw_and_unresolved_entities_preserved_correctly():
    # Draft layer allows raw unnormalized values
    draft = IntentExtractionDraft(
        intent=IntentCategory.REPORT,
        operations=[RequestedOperation.LIST],
        entities=DraftExtractedEntities(
            circles=["Jharkhand", "Uttar Pradesh"],
            vendors=["CustomVendorX"],
        ),
        unresolved_terms=["Jharkhand"],
    )
    assert draft.entities.circles == ["Jharkhand", "Uttar Pradesh"]

    # Validated layer captures JH as unresolved, FTTH/WIRELINE as domains
    res = IntentResult(
        original_question="Show FTTH inventory in Jharkhand",
        intent=IntentCategory.REPORT,
        extraction_status=ExtractionStatus.NEEDS_CLARIFICATION,
        needs_clarification=True,
        clarification_question="Jharkhand (JH) is not currently in the verified NETIQ geographic circle list.",
        entities=ExtractedEntities(domains=["FTTH"], requested_circle_scope=RequestedCircleScope.UNSPECIFIED),
        unresolved_entities=[
            UnresolvedEntity(
                entity_type="circle",
                raw_value="Jharkhand",
                reason="JH is not present in the verified Java geographic Circle enum.",
            )
        ],
    )
    assert res.entities.domains == ["FTTH"]
    assert res.unresolved_entities[0].raw_value == "Jharkhand"


@pytest.mark.parametrize(
    "forbidden_field",
    [
        {"user_roles": ["admin"]},
        {"permitted_circles": ["*"]},
        {"effective_authorized_circles": ["DL", "MH"]},
        {"permission_grants": ["ALL"]},
        {"authenticated_user_id": "root"},
        {"session_credentials": "secret"},
        {"trusted_result_id": "res-999"},
    ],
)
def test_33_34_35_rejects_unauthorized_extra_and_auth_fields(forbidden_field: dict):
    with pytest.raises(ValidationError):
        IntentExtractionDraft(
            intent=IntentCategory.REPORT,
            **forbidden_field,
        )
    with pytest.raises(ValidationError):
        IntentResult(
            original_question="Show cells",
            intent=IntentCategory.REPORT,
            **forbidden_field,
        )


def test_36_37_json_serialization_deserialization_and_schema_generation():
    res = IntentResult(
        original_question="Show 5G cells in Karnataka",
        intent=IntentCategory.REPORT,
        operations=[RequestedOperation.LIST],
        entities=ExtractedEntities(
            domains=["RAN"],
            circles=["KK"],
            requested_circle_scope=RequestedCircleScope.SPECIFIC,
            technologies=["5G"],
            report_candidates=["RAN_CELL_5G"],
            report_codes=["5g"],
            sort_direction=SortDirection.ASC,
        ),
    )
    raw_json = res.model_dump_json()
    restored = IntentResult.model_validate_json(raw_json)
    assert restored == res

    schema = IntentExtractionDraft.model_json_schema()
    assert isinstance(schema, dict)
    assert "properties" in schema
    assert "intent" in schema["properties"]
    assert json.dumps(schema)


def test_38_mutable_list_defaults_are_independent():
    e1 = ExtractedEntities()
    e2 = ExtractedEntities()
    assert e1.vendors is not e2.vendors
    assert e1.circles is not e2.circles


def test_39_preservation_of_case_sensitive_network_identifiers():
    ent = ExtractedEntities(
        site_ids=["Site_Dl_001a"],
        node_ids=["eNB-BR-09X"],
        cell_ids=["Cell_4G_AbC"],
        link_ids=["MW_Link_99z"],
        ip_addresses=["10.20.30.40"],
    )
    assert ent.site_ids == ["Site_Dl_001a"]
    assert ent.node_ids == ["eNB-BR-09X"]
    assert ent.cell_ids == ["Cell_4G_AbC"]
    assert ent.link_ids == ["MW_Link_99z"]


def test_40_existing_schema_regression_compatibility():
    req = ChatRequest(query="Show 4G cells in Delhi")
    resp = ChatResponse(request_id=req.request_id, status="SUCCESS", answer="OK")
    plan = ExecutionPlan(
        plan_id="p-1",
        intent=PlanIntent.REPORT_QUERY.value,
        steps=[ExecutionStep(step_id="step_1", tool="report_retrieval", report_id="RAN_CELL_4G")],
    )
    rq = ReportQuery(report_id="RAN_CELL_4G", circle="DL")
    assert resp.status == "SUCCESS"
    assert plan.steps[0].report_id == "RAN_CELL_4G"
    assert rq.circle == "DL"
