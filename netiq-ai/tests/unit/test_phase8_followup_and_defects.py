"""Unit tests for Phase 7 defect fixes, Phase 8 follow-ups/clarifications, and Phase 9 hardening."""

from __future__ import annotations

from datetime import date
import pytest

from app.agents.intent_classifier import ConversationContextHint
from app.orchestrator.entities import extract_entities_deterministic
from app.orchestrator.intent_understanding import IntentUnderstandingService
from src.schemas.intent import (
    DraftExtractedEntities,
    ExtractedEntities,
    ExtractionSource,
    ExtractionStatus,
    IntentCategory,
    IntentExtractionDraft,
    RequestedCircleScope,
    RequestedOperation,
    TechnologyConjunction,
)


class _NoCallSemantic:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def classify_semantic(self, question: str, *, stage_result, context_hint=None) -> IntentExtractionDraft:
        self.calls.append(question)
        raise AssertionError(f"Unexpected semantic call for: {question}")


class _FixedSemantic:
    def __init__(self, draft: IntentExtractionDraft) -> None:
        self.draft = draft
        self.calls: list[str] = []

    async def classify_semantic(self, question: str, *, stage_result, context_hint=None) -> IntentExtractionDraft:
        self.calls.append(question)
        return self.draft


# ---------------------------------------------------------------------------
# Phase 7 Defect Fixes
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_ranking_superlative_largest_and_vendor_grouping() -> None:
    svc = IntentUnderstandingService(semantic_classifier=_NoCallSemantic())
    res = await svc.understand("Can you tell me which vendor has the largest MW inventory in Gujarat?")
    assert res.intent == IntentCategory.REPORT
    assert RequestedOperation.TOP_N in res.operations
    assert RequestedOperation.GROUP_BY in res.operations
    assert res.entities.circles == ["GJ"]
    assert res.entities.limit == 1
    assert "vendor" in res.entities.group_by
    assert res.extraction_status == ExtractionStatus.SUCCESS


@pytest.mark.anyio
async def test_quantitative_comparison_preserves_count_and_compare_and_both_operands() -> None:
    draft = IntentExtractionDraft(
        intent=IntentCategory.REPORT,
        operations=[RequestedOperation.COMPARE],
        entities=DraftExtractedEntities(circles=["Punjab"]),
    )
    svc = IntentUnderstandingService(semantic_classifier=_FixedSemantic(draft))
    res = await svc.understand("I want to know whether Punjab has more 5G cells than Haryana.")
    assert res.intent == IntentCategory.REPORT
    assert RequestedOperation.COMPARE in res.operations
    assert RequestedOperation.COUNT in res.operations
    assert res.entities.circles == ["PB", "HR"]
    assert res.entities.technologies == ["5G"]
    assert "cell" in res.entities.network_elements
    assert len(res.sub_requests) == 2


@pytest.mark.anyio
async def test_overview_ambiguity_and_ftth_and_historical_trend_require_clarification() -> None:
    svc = IntentUnderstandingService(semantic_classifier=_NoCallSemantic())

    # 3.8 General FTTH inventory
    # Several FTTH reports fit: the report picker asks which one (test_report_selector_catalog), not this step
    ftth_res = await svc.understand("Show FTTH inventory.")
    assert len(ftth_res.entities.report_candidates) > 1
    assert all(r.startswith("FTTH_") for r in ftth_res.entities.report_candidates)

    # 3.4 Overview ambiguity (with fixed semantic draft)
    ov_svc = IntentUnderstandingService(
        semantic_classifier=_FixedSemantic(
            IntentExtractionDraft(intent=IntentCategory.REPORT, operations=[RequestedOperation.LIST])
        )
    )
    ov_res = await ov_svc.understand("Give me an overview of the duplicate node report.")
    assert ov_res.extraction_status == ExtractionStatus.NEEDS_CLARIFICATION
    assert "explanation" in (ov_res.clarification_question or "").lower()

    # 3.5 Historical trend without domain/element
    tr_res = await ov_svc.understand(
        "Show network changes over the last seven days.",
        reference_date=date(2026, 12, 8),
    )
    # "network changes" now names a report (Network - Change Details); the date is kept for the date check
    assert tr_res.entities.report_candidates == ["NETWORK_CHANGE_DETAILS"]
    assert tr_res.entities.time_range is not None
    assert tr_res.entities.time_range.start_date == date(2026, 12, 2)
    assert tr_res.entities.time_range.end_date == date(2026, 12, 8)


def test_relative_date_conventions_and_leap_year() -> None:
    # Inclusive last 7 days on Dec 8 -> Dec 2..Dec 8 (7 calendar days)
    d1 = extract_entities_deterministic("Show cells from last 7 days", reference_date=date(2026, 12, 8))
    assert d1.entities.time_range is not None
    assert d1.entities.time_range.start_date == date(2026, 12, 2)
    assert d1.entities.time_range.end_date == date(2026, 12, 8)

    # Previous 7 completed days on Dec 8 -> Dec 1..Dec 7
    d2 = extract_entities_deterministic("Show cells from previous 7 days", reference_date=date(2026, 12, 8))
    assert d2.entities.time_range is not None
    assert d2.entities.time_range.start_date == date(2026, 12, 1)
    assert d2.entities.time_range.end_date == date(2026, 12, 7)

    # Leap year boundary: 2024-03-02 minus 2 days -> 2024-02-29
    d3 = extract_entities_deterministic("Show cells from last 3 days", reference_date=date(2024, 3, 2))
    assert d3.entities.time_range is not None
    assert d3.entities.time_range.start_date == date(2024, 2, 29)


@pytest.mark.anyio
async def test_node_grain_missing_site_info_suppresses_site_inventory_report() -> None:
    draft = IntentExtractionDraft(
        intent=IntentCategory.REPORT,
        operations=[RequestedOperation.LIST],
        entities=DraftExtractedEntities(
            domains=["MW"],
            network_elements=["node"],
            report_candidates=["MW_UBR_SITE_INVENTORY"],
        ),
    )
    svc = IntentUnderstandingService(semantic_classifier=_FixedSemantic(draft))
    res = await svc.understand("Show nodes where site-related information is incomplete.")
    assert "MW_UBR_SITE_INVENTORY" not in res.entities.report_candidates
    assert any(f.field == "missing_concept" for f in res.entities.filters)


# ---------------------------------------------------------------------------
# Phase 8: Follow-Up & Pending Clarification Conversations (A-J)
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_phase8_followup_conversations_a_through_j() -> None:
    svc = IntentUnderstandingService(semantic_classifier=_NoCallSemantic())

    # Conv A: "How many Nokia 4G cells are in Maharashtra?" -> "Now the same for Punjab."
    ctx_a = ConversationContextHint(
        has_previous_result=True,
        previous_intent=IntentCategory.REPORT,
        previous_operations=[RequestedOperation.COUNT],
        previous_entities=ExtractedEntities(
            circles=["MH"],
            requested_circle_scope=RequestedCircleScope.SPECIFIC,
            domains=["RAN"],
            vendors=["Nokia"],
            technologies=["4G"],
            network_elements=["cell"],
        ),
    )
    res_a = await svc.understand("Now the same for Punjab.", context_hint=ctx_a)
    assert res_a.intent == IntentCategory.REPORT
    assert RequestedOperation.COUNT in res_a.operations
    assert res_a.entities.circles == ["PB"]
    assert res_a.entities.vendors == ["Nokia"]
    assert res_a.entities.technologies == ["4G"]
    assert res_a.extraction_source == ExtractionSource.CONTEXT

    # Conv B: "Show Nokia MW nodes in Mumbai." -> "What about Ericsson?"
    ctx_b = ConversationContextHint(
        has_previous_result=True,
        previous_intent=IntentCategory.REPORT,
        previous_operations=[RequestedOperation.LIST],
        previous_entities=ExtractedEntities(
            circles=["MU"],
            requested_circle_scope=RequestedCircleScope.SPECIFIC,
            domains=["MW"],
            vendors=["Nokia"],
            network_elements=["node"],
        ),
    )
    res_b = await svc.understand("What about Ericsson?", context_hint=ctx_b)
    assert res_b.entities.circles == ["MU"]
    assert res_b.entities.domains == ["MW"]
    assert res_b.entities.vendors == ["Ericsson"]

    # Conv C: "Remove the vendor filter."
    res_c = await svc.understand("Remove the vendor filter.", context_hint=ctx_a)
    assert res_c.entities.vendors == []
    assert res_c.entities.circles == ["MH"]
    assert "vendors" in res_c.followup_context.removed_fields

    # Conv D: "Only Nokia."
    ctx_d = ConversationContextHint(
        has_previous_result=True,
        previous_intent=IntentCategory.REPORT,
        previous_operations=[RequestedOperation.LIST],
        previous_entities=ExtractedEntities(circles=["PB"], requested_circle_scope=RequestedCircleScope.SPECIFIC, domains=["RAN"]),
    )
    res_d = await svc.understand("Only Nokia.", context_hint=ctx_d)
    assert res_d.entities.vendors == ["Nokia"]
    assert res_d.entities.circles == ["PB"]

    # Conv E: "Compare with Maharashtra."
    ctx_e = ConversationContextHint(
        has_previous_result=True,
        previous_intent=IntentCategory.REPORT,
        previous_operations=[RequestedOperation.LIST],
        previous_entities=ExtractedEntities(
            circles=["KK"],
            requested_circle_scope=RequestedCircleScope.SPECIFIC,
            technologies=["5G"],
            network_elements=["cell"],
        ),
    )
    res_e = await svc.understand("Compare with Maharashtra.", context_hint=ctx_e)
    assert RequestedOperation.COMPARE in res_e.operations
    assert res_e.entities.circles == ["KK", "MH"]
    assert len(res_e.sub_requests) == 2

    # Conv F: "Give me the top five."
    res_f = await svc.understand("Give me the top five.", context_hint=ctx_b)
    assert RequestedOperation.TOP_N in res_f.operations
    assert res_f.entities.limit == 5
    assert res_f.entities.circles == ["MU"]

    # Conv G: Pending clarification "East"
    ctx_g = ConversationContextHint(
        previous_intent=IntentCategory.REPORT,
        previous_operations=[RequestedOperation.LIST],
        previous_entities=ExtractedEntities(technologies=["4G"], network_elements=["cell"], domains=["RAN"]),
        pending_clarification_question="Did you mean UE or UW?",
        pending_original_question="Show 4G cells in Uttar Pradesh.",
    )
    res_g = await svc.understand("East.", context_hint=ctx_g)
    assert res_g.extraction_status == ExtractionStatus.SUCCESS
    assert res_g.entities.circles == ["UE"]
    assert res_g.entities.technologies == ["4G"]

    # Conv I: Unrelated new question must NOT inherit stale Mumbai/MW filters
    res_i = await svc.understand("What is a ghost node?", context_hint=ctx_b)
    assert res_i.intent == IntentCategory.KNOWLEDGE
    assert res_i.entities.circles == []
    assert res_i.entities.vendors == []

    # Conv J: Export with previous result
    ctx_j = ConversationContextHint(
        has_previous_result=True,
        previous_intent=IntentCategory.REPORT,
        previous_report_id="res-123",
        previous_entities=ExtractedEntities(circles=["MH"], requested_circle_scope=RequestedCircleScope.SPECIFIC),
    )
    res_j = await svc.understand("Download this report in Excel.", context_hint=ctx_j)
    assert res_j.intent == IntentCategory.EXPORT
    assert res_j.followup_context.referenced_result_id == "res-123"


@pytest.mark.anyio
async def test_expired_or_missing_context_returns_clarification_zero_llm_calls() -> None:
    svc = IntentUnderstandingService(semantic_classifier=_NoCallSemantic())
    expired = ConversationContextHint(has_previous_result=True, previous_intent=IntentCategory.REPORT, context_fresh=False)
    res = await svc.understand("Remove the vendor filter.", context_hint=expired)
    assert res.extraction_status == ExtractionStatus.NEEDS_CLARIFICATION
