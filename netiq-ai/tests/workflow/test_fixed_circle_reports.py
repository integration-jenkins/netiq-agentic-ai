"""18 Dec server: "br link report" offered only FTTH / Wireline Link Inventory. NETIQ files FTTH and Wireline data
under fixed circles (FTTH, WIRELINE), not per state, and ignores a circle filter on those reports (live check), so:
- a generic word ("link", "port", "hardware") picks them only when the question names FTTH / Wireline or nothing else fits;
- the live check records `circle_filter: false`, and a question naming a circle on such a report gets a plain answer
  instead of every circle's records shown as one circle's.
"""
import pytest

from app.llms.report_selector import ReportSelector
from app.orchestrator.chat_service import _filter_refusal
from scripts.verify_live_apis import report_flags
from src.schemas.intent import ExtractedEntities, RequestedCircleScope
from src.settings.loader import load_report_definition

NO_CIRCLE = ["WIRELINE_NODE_INVENTORY", "WIRELINE_HARDWARE", "WIRELINE_LOGICAL_INTERFACE", "WIRELINE_VLAN_IP",
             "WIRELINE_PORT_INVENTORY", "WIRELINE_LINK_INVENTORY", "FTTH_NODE_INVENTORY", "FTTH_PORT_INVENTORY",
             "FTTH_HARDWARE", "FTTH_LINK_INVENTORY", "AI_DAILY_CHANGE_TREND"]
FIXED = ("FTTH_", "WIRELINE_")


@pytest.mark.parametrize("question", ["link report", "hi can you share br link report", "show links in BR",
                                      "port report", "share br port report", "hardware report", "show hardware in BR"])
def test_a_generic_word_does_not_pick_ftth_or_wireline(question):
    sel = ReportSelector().select_report(question)
    picked = [sel.report_id] if sel.status == "MATCH" else list(sel.candidate_ids)
    assert picked and not [p for p in picked if p.startswith(FIXED)], picked


@pytest.mark.parametrize("question, report_id", [
    ("ftth link report", "FTTH_LINK_INVENTORY"), ("wireline port report", "WIRELINE_PORT_INVENTORY"),
    ("logical interface report", "WIRELINE_LOGICAL_INTERFACE"),  # the only report that fits
])
def test_ftth_and_wireline_reports_are_still_found_by_name(question, report_id):
    sel = ReportSelector().select_report(question)
    assert sel.status == "MATCH" and sel.report_id == report_id


def test_link_report_asks_mw_or_ubr_transmission_links():
    sel = ReportSelector().select_report("share br link report")
    assert sel.status == "AMBIGUOUS"
    assert {"MW_TRANSMISSION_LINK_INVENTORY", "UBR_TRANSMISSION_LINK_INVENTORY"} <= set(sel.candidate_ids)


def test_the_live_check_records_whether_netiq_applies_the_circle():
    assert report_flags({"verdict": "FAIL", "circle_filter": False}, "api:\n")["circle_filter"] == "false"
    assert report_flags({"verdict": "PASS", "circle_filter": True}, "api:\n")["circle_filter"] == "true"


@pytest.mark.parametrize("report_id", NO_CIRCLE)
def test_reports_where_netiq_ignored_the_circle_on_the_server_are_marked(report_id):
    assert load_report_definition(report_id)["api"]["circle_filter"] is False


def _bihar() -> ExtractedEntities:
    return ExtractedEntities(circles=["BR"], requested_circle_scope=RequestedCircleScope.SPECIFIC)


def test_a_circle_on_a_report_netiq_does_not_split_by_circle_gets_a_plain_answer():
    reply = _filter_refusal("FTTH_LINK_INVENTORY", "FTTH - Link Inventory", _bihar())
    assert reply and "by circle" in reply and "Bihar" in reply


@pytest.mark.parametrize("report_id", ["RAN_NODE_INVENTORY", "MW_TRANSMISSION_LINK_INVENTORY"])
def test_a_circle_on_a_report_netiq_splits_by_circle_is_fine(report_id):
    assert _filter_refusal(report_id, "x", _bihar()) is None


def test_no_circle_named_on_ftth_is_fine():
    assert _filter_refusal("FTTH_LINK_INVENTORY", "FTTH - Link Inventory", ExtractedEntities()) is None
