"""Unit tests for Report Selector against canonical metadata catalog."""

import pytest
from app.llms.report_selector import ReportSelector, default_report_selector


def test_mandatory_microwave_hop_degradation_does_not_select_node_inventory():
    """Mandatory Test:
    Question: 'List microwave hop link degradations and capacity for Mumbai.'
    Expected:
    - Identify verified MW transmission-link or hop-level reports (MW_CAPACITY_HOP, MW_TRANSMISSION_LINK_INVENTORY)
      or return AMBIGUOUS.
    - NEVER select MW_UBR_NODE_INVENTORY or MW_NODE_INVENTORY.
    """
    selector = ReportSelector()
    res = selector.select_report("List microwave hop link degradations and capacity for Mumbai.")

    # Must be AMBIGUOUS between hop/link reports or MATCH one of them, but NEVER node inventory
    assert res.report_id != "MW_UBR_NODE_INVENTORY"
    assert res.report_id != "MW_NODE_INVENTORY"
    if res.status == "AMBIGUOUS":
        assert any("HOP" in c or "LINK" in c or "CAPACITY" in c for c in res.candidate_ids)
    elif res.status == "MATCH":
        assert res.report_id in ("MW_CAPACITY_HOP", "MW_TRANSMISSION_LINK_INVENTORY")


def test_deterministic_exact_match_ran_cell():
    """Query explicitly for 4G cells matches RAN_CELL_4G."""
    selector = ReportSelector()
    res = selector.select_report("Show me 4G cell inventory and status for Delhi.")
    assert res.status == "MATCH"
    assert res.report_id == "RAN_CELL_4G"
    assert res.domain == "RAN"


def test_out_of_domain_query_returns_no_match():
    """Queries for non-telecom topics must return NO_MATCH."""
    selector = ReportSelector()
    queries = [
        "What is the salary of software engineers in Google?",
        "Show current weather forecast for Bangalore.",
        "Employee health insurance policy document.",
    ]
    for q in queries:
        res = selector.select_report(q)
        assert res.status == "NO_MATCH"
        assert res.report_id is None


def test_selected_report_id_exists_in_catalog():
    """Every selected report ID must strictly exist in the catalog."""
    selector = ReportSelector()
    catalog = selector._get_catalog()

    test_queries = [
        "Show 4G cells for Bihar",
        "Microwave site inventory report",
        "Wireline node inventory",
        "AI baseline audit",
    ]
    for q in test_queries:
        res = selector.select_report(q)
        if res.status == "MATCH":
            assert res.report_id in catalog


@pytest.mark.parametrize("question, report", [
    ("site inference report", "AI_SITE_INFERENCE"),  # "port" inside "report" no longer counts
    ("Show FTTH ports for Delhi", "FTTH_PORT_INVENTORY"),
    ("ftth links", "FTTH_LINK_INVENTORY"),
    ("enodeb list", "RAN_ENODEB"),
    ("Show the gNodeB list for Mumbai", "RAN_GNODEB"),
    ("Show 5G sites in BR with missing gateway IP", "NH_IP_MISSING_GATEWAY"),  # the IPs Missing Gateway report
    ("Show BR 5G stitching issues", "STITCHING_END_TO_END_SERVICE_REPORT"),
    ("ran site DL1234 detail give", "RAN_SITE_INVENTORY"),  # no domain named: RAN or MW/UBR? (test_domain_choice)
    ("Are there any sites mapped to multiple RAN nodes?", "RAN_NODE_INVENTORY"),  # nodes at a site: the node list
    ("Show orphan RAN sites in Delhi", "MW_ORPHAN_RAN_SITE_AUDIT"),
    ("Show microwave links in Delhi", "MW_TRANSMISSION_LINK_INVENTORY"),  # on a tie the plain inventory beats the audit
    ("Show MW link audit for MH", "MW_LINK_AUDIT"),
    ("List UBR transmission links for Delhi", "UBR_TRANSMISSION_LINK_INVENTORY"),
])
def test_question_picks_the_right_report(question, report):
    res = ReportSelector().select_report(question)
    assert (res.status, res.report_id) == ("MATCH", report)


def test_two_reports_fitting_equally_is_ambiguous():
    res = ReportSelector().select_report("List all 4G and 5G cells in Delhi")
    assert res.status == "AMBIGUOUS" and res.report_id is None
    assert set(res.candidate_ids) == {"RAN_CELL_4G", "RAN_CELL_5G"}


def test_one_common_word_is_not_enough():
    res = ReportSelector().select_report("mw")
    assert res.status == "NO_MATCH" and res.report_id is None
