"""Unit tests for deterministic NETIQ entity extraction (WBS 3.3 Phase 4)."""

from __future__ import annotations

from datetime import date
import pytest

from app.orchestrator.entities import (
    DeterministicExtractionResult,
    extract_entities_deterministic,
)
from src.schemas.intent import (
    FilterOperator,
    RequestedCircleScope,
    RequestedOperation,
    SortDirection,
)


@pytest.mark.parametrize(
    ("raw_text", "expected_code"),
    [
        ("Show nodes in Mumbai", "MU"),
        ("Show nodes in MUM", "MU"),
        ("Show nodes in Karnataka", "KK"),
        ("Show nodes in KA", "KK"),
        ("Show nodes in KAR", "KK"),
        ("Show nodes in Uttar Pradesh East", "UE"),
        ("Show nodes in Uttar Pradesh (East)", "UE"),
        ("Show nodes in UP East", "UE"),
        ("Show nodes in UP-E", "UE"),
        ("Show nodes in UPE", "UE"),
        ("Show nodes in Uttar Pradesh West", "UW"),
        ("Show nodes in Uttar Pradesh (West)", "UW"),
        ("Show nodes in UP West", "UW"),
        ("Show nodes in UP-W", "UW"),
        ("Show nodes in UPW", "UW"),
        ("Show nodes in Tamil Nadu", "TN"),
        ("Show nodes in Chennai", "CN"),
        ("Show nodes in CHN", "CN"),
        ("Show nodes in Odisha", "OR"),
        ("Show nodes in Orissa", "OR"),
        ("Show nodes in OD", "OR"),
        ("Show nodes in Delhi", "DL"),
        ("Show nodes in Punjab", "PB"),
        ("Show nodes in Assam", "AS"),
        ("Show nodes in Kolkata", "KO"),
        ("Show nodes in ROM", "MH"),
        ("Show nodes in MPCG", "MP"),
        ("Show nodes in NESA", "NE"),
        ("Show nodes in J&K", "JK"),
    ],
)
def test_circle_alias_extraction(raw_text: str, expected_code: str) -> None:
    res = extract_entities_deterministic(raw_text)
    assert isinstance(res, DeterministicExtractionResult)
    assert res.entities.circles == [expected_code]
    assert res.entities.requested_circle_scope == RequestedCircleScope.SPECIFIC


@pytest.mark.parametrize(
    ("text", "expected_raw", "expected_candidates"),
    [
        ("Show 4G cells in Uttar Pradesh", "Uttar Pradesh", ["UE", "UW"]),
        ("Show 4G cells in UP", "UP", ["UE", "UW"]),
        ("Show 4G cells in Jharkhand", "Jharkhand", []),
        ("Show 4G cells in JH", "JH", []),
        ("Show 4G cells in ROTN", "ROTN", []),
        ("Show 4G cells in ROB", "ROB", []),
    ],
)
def test_ambiguous_and_unresolved_circles_not_resolved(
    text: str,
    expected_raw: str,
    expected_candidates: list[str],
) -> None:
    res = extract_entities_deterministic(text)
    assert res.entities.circles == []
    assert res.entities.requested_circle_scope == RequestedCircleScope.UNSPECIFIED
    assert any(
        u.entity_type == "circle"
        and u.raw_value.lower() == expected_raw.lower()
        and u.candidate_values == expected_candidates
        for u in res.unresolved_entities
    )


def test_false_positive_english_and_identifier_protection() -> None:
    # "or", "as", "up and running", and embedded BR / MU in explicit IDs must not produce circles
    res = extract_entities_deterministic(
        "Check whether RAN or MW is up and running as expected for cell id CELL_4G_BR_001 and site id SITE_MU_09"
    )
    assert res.entities.circles == []
    assert res.entities.requested_circle_scope == RequestedCircleScope.UNSPECIFIED
    assert res.entities.cell_ids == ["CELL_4G_BR_001"]
    assert res.entities.site_ids == ["SITE_MU_09"]


def test_uppercase_or_and_as_in_circle_list_context() -> None:
    res = extract_entities_deterministic("Show nodes in OR and AS circles")
    assert res.entities.circles == ["OR", "AS"]
    assert res.entities.requested_circle_scope == RequestedCircleScope.SPECIFIC


def test_ran_or_mw_uppercase_conjunction_not_odisha() -> None:
    res = extract_entities_deterministic("Show RAN OR MW nodes in Punjab")
    assert res.entities.circles == ["PB"]
    assert "OR" not in res.entities.circles


def test_all_scope_versus_all_noun_modifier() -> None:
    pan_res = extract_entities_deterministic("Show node count across Pan India")
    assert pan_res.entities.requested_circle_scope == RequestedCircleScope.ALL
    assert pan_res.entities.circles == []

    all_circles_res = extract_entities_deterministic("List all circles 4G cells")
    assert all_circles_res.entities.requested_circle_scope == RequestedCircleScope.ALL
    assert all_circles_res.entities.circles == []

    all_nokia_pb = extract_entities_deterministic("Show all Nokia nodes in Punjab")
    assert all_nokia_pb.entities.requested_circle_scope == RequestedCircleScope.SPECIFIC
    assert all_nokia_pb.entities.circles == ["PB"]
    assert all_nokia_pb.entities.vendors == ["Nokia"]

    all_nokia = extract_entities_deterministic("Show all Nokia nodes")
    assert all_nokia.entities.requested_circle_scope == RequestedCircleScope.UNSPECIFIED
    assert all_nokia.entities.circles == []
    assert all_nokia.entities.vendors == ["Nokia"]


def test_geographic_conflicts_and_exclusions_flagged() -> None:
    conflict = extract_entities_deterministic("Show nodes across Pan India and Punjab")
    assert conflict.has_geographic_conflict is True
    assert conflict.needs_clarification is True
    assert conflict.entities.circles == []

    excl = extract_entities_deterministic("Show all circles except Punjab")
    assert excl.has_geographic_conflict is True
    assert excl.needs_clarification is True
    assert excl.entities.requested_circle_scope == RequestedCircleScope.UNSPECIFIED
    assert any(u.entity_type == "circle_exclusion" for u in excl.unresolved_entities)


def test_domains_technologies_and_node_types_remain_independent() -> None:
    res = extract_entities_deterministic("Show FTTH and Wireline nodes alongside 4G eNodeB and 5G gNodeB in MW")
    assert "FTTH" in res.entities.domains
    assert "Wireline" in res.entities.domains
    assert "MW" in res.entities.domains
    assert "4G" in res.entities.technologies
    assert "5G" in res.entities.technologies
    assert "ENODEB" in res.entities.node_types
    assert "GNODEB" in res.entities.node_types

    # 4G alone does NOT invent ENODEB
    tech_only = extract_entities_deterministic("Show 4G cells in Delhi")
    assert tech_only.entities.technologies == ["4G"]
    assert tech_only.entities.node_types == []


@pytest.mark.parametrize(
    ("text", "expected_node_type"),
    [
        ("List eNodeB in Punjab", "ENODEB"),
        ("List eNB in Punjab", "ENODEB"),
        ("List gNodeB in Delhi", "GNODEB"),
        ("List gNB in Delhi", "GNODEB"),
        ("List SRAN nodes in Mumbai", "SRANBS"),
        ("List Ghost nodes in Bihar", "GHOST"),
        ("List BTS in Assam", "BTS"),
    ],
)
def test_node_type_normalization(text: str, expected_node_type: str) -> None:
    res = extract_entities_deterministic(text)
    assert expected_node_type in res.entities.node_types


def test_vendors_and_network_elements_extraction() -> None:
    res = extract_entities_deterministic("Count NOKIA and ericsson Ethernet ports and cells in Punjab")
    assert res.entities.vendors == ["Nokia", "Ericsson"]
    assert "Ethernet port" in res.entities.network_elements
    assert "port" not in res.entities.network_elements  # specific suppresses generic 'port'
    assert "cell" in res.entities.network_elements


def test_conservative_identifier_and_ip_extraction() -> None:
    res = extract_entities_deterministic(
        "Check site id S_BR_5001, node id MW_PUN_01, cell id CELL_0042, link id LNK-009, IP 192.168.10.4 and 2001:db8::1"
    )
    assert res.entities.site_ids == ["S_BR_5001"]
    assert res.entities.node_ids == ["MW_PUN_01"]
    assert res.entities.cell_ids == ["CELL_0042"]
    assert res.entities.link_ids == ["LNK-009"]
    assert res.entities.ip_addresses == ["192.168.10.4", "2001:db8::1"]


def test_operations_limits_sort_and_export() -> None:
    top_res = extract_entities_deterministic("Show top 1000 Nokia sites by count in Punjab")
    assert top_res.entities.limit == 1000
    assert top_res.entities.sort_direction == SortDirection.DESC
    assert RequestedOperation.TOP_N in top_res.operation_hints

    invalid_limit = extract_entities_deterministic("Show top 0 Nokia sites in Punjab")
    assert invalid_limit.entities.limit is None
    assert any(u.entity_type == "limit" for u in invalid_limit.unresolved_entities)

    group_res = extract_entities_deterministic("How many nodes vendor-wise in Delhi?")
    assert RequestedOperation.COUNT in group_res.operation_hints
    assert RequestedOperation.GROUP_BY in group_res.operation_hints
    assert "vendor" in group_res.entities.group_by

    export_res = extract_entities_deterministic("Export MW duplicate nodes in Maharashtra to Excel")
    assert RequestedOperation.EXPORT in export_res.operation_hints
    assert export_res.entities.export_format == "XLSX"


@pytest.mark.parametrize("question, period", [
    ("Assam RAN me is week koi anomaly aayi kya", "THIS_WEEK"),  # 22 Dec: "is week" was missed, the answer dropped it
    ("is hafte Bihar me kitne naye sites aaye", "THIS_WEEK"),
    ("Delhi me is mahine kitne ghost nodes aaye", "THIS_MONTH"),
    ("pichle hafte Gujarat me kitne links down hue", "LAST_WEEK"),
    ("Odisha me pichle mahine kitne naye sites aaye", "LAST_MONTH"),
    ("aaj Bihar me kitne alarms aaye", "TODAY"),
])
def test_hinglish_time_words_are_read_like_the_english_ones(question, period) -> None:
    tr = extract_entities_deterministic(question, reference_date=date(2026, 12, 22)).entities.time_range
    assert tr is not None and tr.relative_period == period


@pytest.mark.parametrize("question", ["What is week wise trend of ghost nodes", "Show ghost nodes kal tak ka data"])
def test_words_that_only_look_like_time_words_are_not_dates(question) -> None:
    assert extract_entities_deterministic(question, reference_date=date(2026, 12, 22)).entities.time_range is None


def test_missing_concept_and_time_range_extraction() -> None:
    ref = date(2026, 12, 8)
    res = extract_entities_deterministic(
        "Show sites with missing site IDs in UP West from last 7 days",
        reference_date=ref,
    )
    assert res.entities.circles == ["UW"]
    assert len(res.entities.filters) == 1
    assert res.entities.filters[0].field == "missing_concept"
    assert res.entities.filters[0].operator == FilterOperator.EQ
    assert res.entities.filters[0].value == "missing site IDs"
    assert res.entities.time_range is not None
    assert res.entities.time_range.relative_period == "LAST_7_DAYS"
    assert res.entities.time_range.start_date == date(2026, 12, 2)
    assert res.entities.time_range.end_date == ref


def test_report_candidate_selection_and_provenance() -> None:
    res = extract_entities_deterministic("Show RAN 4G cells in Bihar")
    assert len(res.entities.report_candidates) == 1
    assert len(res.provenance) >= 2
    assert any(p.entity_path == "entities.circles[0]" and p.normalized_value == "BR" for p in res.provenance)
