"""Regression coverage for the NETIQ chatbot feedback defects."""
import pytest

from app.llms.report_selector import default_report_selector
from app.orchestrator.chat_service import _ASKS_COLUMN_NAMES, _CIRCLE_WISE_COUNT, _MW_ONLY_SITE_REQUEST
from src.schemas.intent import CANONICAL_GEOGRAPHIC_CIRCLES
from src.tools.data_extraction.aggregation import count_by_field, count_non_null_by_column, sum_circle_counts
from src.tools.data_extraction.duplicate_analysis import find_duplicate_values


def test_netiqu_circle_enum_contains_23_geographic_circles():
    assert len(CANONICAL_GEOGRAPHIC_CIRCLES) == 23


def test_column_name_question_is_recognized_without_running_a_report():
    assert _ASKS_COLUMN_NAMES.search("Give me a column name of RAN Site Report")


def test_circle_wise_count_question_is_recognized():
    assert _CIRCLE_WISE_COUNT.search("RAN node inventory count by circle")
    assert _CIRCLE_WISE_COUNT.search("overall total count across all circles")


def test_mw_only_site_request_is_distinguished_from_combined_mw_ubr_report():
    assert _MW_ONLY_SITE_REQUEST.search("total count of MW Site Reports")


def test_duplicate_ip_question_selects_duplicate_audit_not_ip_inventory():
    result = default_report_selector.select_report("Find Duplicate IP in RAN Report")
    assert result.report_id == "AUDIT_DUPLICATE_IP"


def test_frequency_counts_are_deterministic_and_ignore_blanks_by_default():
    rows = [{"vendor": "Nokia"}, {"vendor": "Ericsson"}, {"vendor": "Nokia"}, {"vendor": ""}]
    assert count_by_field(rows, "vendor") == [
        {"value": "Nokia", "recordCount": 2},
        {"value": "Ericsson", "recordCount": 1},
    ]
    assert count_non_null_by_column(rows, ["vendor"]) == [{"column": "vendor", "nonEmptyCount": 3}]


def test_duplicate_analysis_returns_actual_duplicate_values_and_occurrences():
    rows = [{"ip": "10.0.0.1"}, {"ip": "10.0.0.1"}, {"ip": "10.0.0.2"}, {"ip": "10.0.0.1"}]
    groups = find_duplicate_values(rows, fields=["ip"])
    assert len(groups) == 1
    assert groups[0]["value"] == "10.0.0.1"
    assert groups[0]["occurrences"] == 3
    assert len(groups[0]["duplicateRows"]) == 3


def test_circle_totals_sum_only_valid_authoritative_counts():
    rows, total = sum_circle_counts([("BR", 12), ("AS", 8)])
    assert rows == [{"circle": "BR", "recordCount": 12}, {"circle": "AS", "recordCount": 8}]
    assert total == 20
    with pytest.raises(ValueError):
        sum_circle_counts([("BR", -1)])


def test_disadvantages_wording_is_indexed_in_the_approved_solution_knowledge_file():
    from pathlib import Path
    source = Path(__file__).resolve().parents[2] / "data" / "knowledge" / "NETIQ_Solution_Document_Knowledge_Base.md"
    content = source.read_text(encoding="utf-8").lower()
    section = content.split("## 3.2 out of scope", 1)[1].split("# 4 assumptions", 1)[0]
    assert "disadvantages of netiq" in section
    assert "drawbacks of netiq" in section
