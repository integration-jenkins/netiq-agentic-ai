"""NETIQ's RAN and Txn dashboards as chatbot reports (GET /api/dashboard/RAN and /api/dashboard/Txn), 11 Dec.

The dashboard reply is one nested object. Its tiles (summary -> each section -> kpis) become the table rows:
Section, Title, Value, Prev Value, Change Percent. NETIQ serves the figures from its own Redis copy, rebuilt after each
data load and kept up to 36 hours, so the chatbot needs no Redis of its own.
"""
import json

import pytest

from app.llms.report_selector import default_report_selector
from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.response_adapters import ResponseAdapterRegistry
from src.schemas.chat import ChatRequest
from src.schemas.reports import ReportStatus
from src.schemas.user import UserContext
from src.settings.env import settings
from src.settings.loader import load_report_definition

USER = UserContext(username="dashboard", permitted_circles=["*"])


def _adapt(report_id: str, raw: dict):
    rep = load_report_definition(report_id)
    return ResponseAdapterRegistry.get_adapter(rep).adapt(
        raw_json=raw, report_id=report_id, domain=rep["domain"], endpoint=rep["api"]["path"],
        report_code=rep["report_code"])


def _fixture(name: str) -> dict:
    return json.loads((settings.fixtures_dir / name).read_text(encoding="utf-8"))


def test_dashboard_tiles_become_table_rows():
    page = _adapt("RAN_DASHBOARD", _fixture("ran_dashboard.json"))
    tiles = [r for r in page.data if r["section"].endswith("Inventory")]  # the other cards: test_dashboard_cards.py
    assert page.status == ReportStatus.SUCCESS and len(tiles) == 11 and page.data[:10] == tiles[:10]
    assert {r["section"] for r in page.data if r not in tiles} == {"Discovery Health", "Audit Insights", "Network Audit", "AI Inference",
                                                     "Network IP Audit", "Node Distribution", "Cell Distribution", "Technology Changes"}
    assert page.data[0] == {"section": "Node Inventory", "title": "Total Nodes", "value": "1200",
                            "prevValue": "1180", "changePercent": "+1.69%"}  # no icon, no health
    assert [(r["title"], r["value"]) for r in page.data if r["section"] == "Site Inventory"] == [
        ("Total Sites", "400"), ("New Sites", "6"), ("Removed Sites", "2")]
    txn = _adapt("MW_TXN_DASHBOARD", _fixture("mw_txn_dashboard.json"))
    assert [r["title"] for r in txn.data if r["section"] == "Transmission Inventory"] == ["Total Trans Link", "New Trans Link", "Orphan Link"]
    assert {"Audit Insights", "Vendor Wise Nodes", "Capacity Wise Hops", "Node IP Version", "Link Configuration"} <= {r["section"] for r in txn.data}


def test_a_dashboard_without_tiles_is_empty_not_an_error():
    assert _adapt("RAN_DASHBOARD", {"summary": {}}).status == ReportStatus.EMPTY


@pytest.mark.parametrize("question, report", [
    ("show the RAN dashboard for Bihar", "RAN_DASHBOARD"),
    ("dashboard BR", "RAN_DASHBOARD"),                       # no domain named = RAN
    ("total sites on the dashboard in bihar", "RAN_DASHBOARD"),
    ("txn dashboard punjab", "MW_TXN_DASHBOARD"),
    ("microwave dashboard for delhi", "MW_TXN_DASHBOARD"),
    ("transmission dashboard UP East", "MW_TXN_DASHBOARD"),
    ("total ran sites in bihar", "RAN_SITE_INVENTORY"),      # no "dashboard": the site report, as before
])
def test_dashboard_questions_pick_the_dashboard_report(question, report):
    assert default_report_selector.select_report(question).report_id == report


@pytest.mark.anyio
@pytest.mark.parametrize("question, report, circle", [
    ("show the RAN dashboard for Bihar", "RAN_DASHBOARD", "BR"),
    ("txn dashboard punjab", "MW_TXN_DASHBOARD", "PB"),
])
async def test_a_dashboard_question_shows_the_tiles_in_chat(question, report, circle):
    reply = await chat_service_without_model().process_chat(ChatRequest(query=question, session_id="s-dash"), USER)
    assert reply.report_id == report and reply.applied_filters.get("circle") == circle
    assert reply.status == "SUCCESS" and reply.table and reply.table.rows[0]["title"] == "Total Nodes"
    assert [c.label for c in reply.table.columns] == [
        "Section", "Title", "Value", "Prev Value", "Change Percent"]  # chat headers come from field names
