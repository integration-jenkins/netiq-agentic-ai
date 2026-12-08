"""Unit tests for Draft -> Validated entity normalization (WBS 3.3 Phase 4)."""

from __future__ import annotations

import pytest

from app.orchestrator.entities import (
    normalize_draft_entities,
    normalize_geographic_circle,
    normalize_intent_draft,
)
from src.schemas.intent import (
    DraftExtractedEntities,
    DraftSubRequest,
    IntentCategory,
    IntentExtractionDraft,
    RequestedCircleScope,
    RequestedOperation,
)


@pytest.mark.parametrize(
    ("raw_circle", "expected_code", "expected_domain"),
    [
        ("Mumbai", "MU", None),
        ("MUM", "MU", None),
        ("Karnataka", "KK", None),
        ("KA", "KK", None),
        ("KAR", "KK", None),
        ("UP East", "UE", None),
        ("UP-E", "UE", None),
        ("UPE", "UE", None),
        ("UP West", "UW", None),
        ("UP-W", "UW", None),
        ("UPW", "UW", None),
        ("Delhi", "DL", None),
        ("Chennai", "CN", None),
        ("Tamil Nadu", "TN", None),
        ("Odisha", "OR", None),
        ("FTTH", None, "FTTH"),
        ("WIRELINE", None, "Wireline"),
    ],
)
def test_normalize_geographic_circle_variants(
    raw_circle: str,
    expected_code: str | None,
    expected_domain: str | None,
) -> None:
    code, unresolved, domain_redirect = normalize_geographic_circle(raw_circle)
    assert code == expected_code
    assert domain_redirect == expected_domain
    assert unresolved is None


@pytest.mark.parametrize(
    ("raw_circle", "expected_candidates"),
    [
        ("UP", ["UE", "UW"]),
        ("Uttar Pradesh", ["UE", "UW"]),
        ("JH", []),
        ("Jharkhand", []),
        ("ROTN", []),
        ("ROB", []),
        ("UnknownRegionXYZ", []),
    ],
)
def test_normalize_geographic_circle_unresolved_and_ambiguous(
    raw_circle: str,
    expected_candidates: list[str],
) -> None:
    code, unresolved, domain_redirect = normalize_geographic_circle(raw_circle)
    assert code is None
    assert domain_redirect is None
    assert unresolved is not None
    assert unresolved.candidate_values == expected_candidates


def test_normalize_draft_entities_preserves_unknown_vendor_and_redirects_ftth() -> None:
    draft = DraftExtractedEntities(
        circles=["Karnataka", "FTTH", "UP"],
        vendors=["nokia", "AcmeTel"],
        limit=25,
    )
    norm = normalize_draft_entities(draft)
    assert norm.entities.circles == ["KK"]
    assert norm.entities.requested_circle_scope == RequestedCircleScope.SPECIFIC
    assert "FTTH" in norm.entities.domains
    assert norm.entities.vendors == ["Nokia", "AcmeTel"]
    assert norm.entities.limit == 25
    assert norm.needs_clarification is True
    assert any(u.raw_value == "UP" and u.candidate_values == ["UE", "UW"] for u in norm.unresolved_entities)


def test_normalize_draft_entities_handles_all_conflict_and_ambiguous_circle() -> None:
    draft = DraftExtractedEntities(
        circles=["Punjab", "UP"],
        requested_circle_scope=RequestedCircleScope.ALL,
        limit=100,
    )
    norm = normalize_draft_entities(draft)
    assert norm.entities.circles == []
    assert norm.entities.requested_circle_scope == RequestedCircleScope.UNSPECIFIED
    assert norm.entities.limit == 100
    assert norm.needs_clarification is True
    assert len(norm.unresolved_entities) == 2


def test_normalize_intent_draft_preserves_compound_sub_request_isolation() -> None:
    draft = IntentExtractionDraft(
        intent=IntentCategory.REPORT,
        operations=[RequestedOperation.COMPARE],
        entities=DraftExtractedEntities(
            circles=["Karnataka", "Mumbai"],
            vendors=["Nokia", "Ericsson"],
            comparison_dimension="circle",
        ),
        sub_requests=[
            DraftSubRequest(
                sub_request_id="op_1",
                intent=IntentCategory.REPORT,
                operations=[RequestedOperation.COUNT],
                entities=DraftExtractedEntities(circles=["Karnataka"], vendors=["Nokia"]),
                question_segment="Nokia in Karnataka",
            ),
            DraftSubRequest(
                sub_request_id="op_2",
                intent=IntentCategory.REPORT,
                operations=[RequestedOperation.COUNT],
                entities=DraftExtractedEntities(circles=["Mumbai"], vendors=["Ericsson"]),
                question_segment="Ericsson in Mumbai",
            ),
        ],
    )
    norm = normalize_intent_draft(draft, original_question="Compare Nokia in Karnataka vs Ericsson in Mumbai")
    assert norm.entities.circles == ["KK", "MU"]
    assert len(norm.sub_requests) == 2
    assert norm.sub_requests[0].entities.circles == ["KK"]
    assert norm.sub_requests[0].entities.vendors == ["Nokia"]
    assert norm.sub_requests[1].entities.circles == ["MU"]
    assert norm.sub_requests[1].entities.vendors == ["Ericsson"]
