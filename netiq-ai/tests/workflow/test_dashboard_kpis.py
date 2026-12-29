"""NETIQ's dashboards also hold Audit Insights, AI Inference, Network IP Audit and charts, and the screen has its own names
for some tiles ("Standalone MW"). The chat answers with those figures, and with the vendors behind "Total NMS" (QA's points
14 to 16, 23 Dec). The replies here are the sample replies in data/fixtures."""
import functools
import json
import uuid
from pathlib import Path

import pytest

from app.orchestrator.dashboard import read_dashboard
from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.dashboard_cards import dashboard_cards
from src.adapters.netiq_http.response_adapters import _group_rows
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext
from tests.fake_netiq import FakeNetiq

FIXTURES = Path(__file__).parents[2] / "data" / "fixtures"
REPLIES = {"RAN_DASHBOARD": "ran_dashboard", "MW_TXN_DASHBOARD": "mw_txn_dashboard"}
NMS = [{"circle": c, "vendor": v, "nmsName": f"NMS {i}"} for i, (c, v) in enumerate(
    [("BR", "Nokia")] * 5 + [("GJ", "Nokia")] * 2 + [("GJ", "Ericsson")] * 3 + [("MH", "Samsung")])]


GAPS = {"Cabinet Info": 40, "HW Version": 9, "Serial Number": 3}  # Board Name, Product Code and No Boards: none


class Netiq(FakeNetiq):
    """The two dashboards from the sample replies (Gujarat has other Txn audit issues), and the Total NMS list."""

    async def execute_report_query(self, query, user_permitted_circles=None, correlation_id=None):
        if query.report_id == "AUDIT_MISSING_HARDWARE_INFO":  # the nodes without that kind of information
            self.rows = [{"nodeId": str(i), "circle": query.circle} for i in range(GAPS.get(query.filters["keyword"], 0))]
            return await super().execute_report_query(query)
        if query.report_id not in REPLIES:
            self.rows = NMS
            return await super().execute_report_query(query)
        reply = json.loads((FIXTURES / f"{REPLIES[query.report_id]}.json").read_text(encoding="utf-8"))
        if query.circle == "GJ" and query.report_id == "MW_TXN_DASHBOARD":
            reply["auditInsight"] = {"Duplicate Node": 9}
        self.rows = [{**r, "circle": query.circle} for r in _group_rows(reply, "summary.*.kpis", "section") + dashboard_cards(reply)]
        page = await super().execute_report_query(query)
        for row in page.data:
            row.pop("circle")
        return page


@functools.cache
def _service():  # one for the whole file: each test has its own session and its own NETIQ
    return chat_service_without_model()


async def _chat(*questions, circles=("*",)):
    netiq, service, sid = Netiq([]), _service(), uuid.uuid4().hex
    service.retrieval.http_client = netiq
    user = UserContext(username="kpi", permitted_circles=list(circles))
    return [await service.process_chat(ChatRequest(query=q, session_id=sid), user) for q in questions], netiq


@pytest.mark.anyio
@pytest.mark.parametrize("question, says", [
    # 14: the names NETIQ's Txn screen gives its tiles
    ("In the Txn site Discovery total count of standalone MW", "On NETIQ's Txn → MW dashboard, Standalone MW is 33 (previous 30"),
    ("MW and Txn site discovery total count of standalone MW", "Standalone MW is 33"),
    ("standalone RAN count on Txn dashboard", "Standalone RAN is 21"),
    ("RAN with TXN count on Txn dashboard", "RAN with Txn is 57"),
    ("MW Site Discovery total count", "Total Sites is 90"),
    ("RAN dashboard KPI counts in Bihar", "On NETIQ's RAN dashboard in Bihar: Total NMS 4, Total Sites 400, Total Nodes 1,200."),
    # 15: the other cards
    ("Audit Insights count on RAN dashboard", "Audit Insights: Missing Hardware 900, Nomenclature Issue 310, GPS issue 41"),
    ("show audit insights of RAN for Bihar", "RAN dashboard in Bihar, Audit Insights: Missing Hardware 900"),
    ("GPS issue count in RAN audit insights", "GPS issue is 41"),
    ("Txn audit insights count", "Missing Txn Links 80, Orphan RAN Sites 25, Duplicate Node 4"),
    ("total count of AI inference sites", "AI Inferred Sites is 30"),
    ("What is the total number of AI-inferred sites?", "AI Inferred Sites is 30"),
    ("AI inference count", "AI Inferred Sites 30 (7.5%), Total Sites 400, AI Predicted Nodes 60 (5%)"),
    ("correct sites in AI inference", "Correct Sites is 300"),
    ("Network IP Audit count", "Missing VLAN: 2G 2, 4G 6, 5G 4"),
    ("missing VLAN count in 4G network IP audit", "Missing VLAN (4G) is 6"),
    ("eNodeB count on RAN dashboard", "eNodeB is 500"),
    # every card of the screen, by its own name and in Hinglish
    ("how many NMS are not updated on RAN dashboard", "Not Updated NMS is 1."),
    ("not updated NMS count", "Not Updated NMS is 1."),  # it gave the updated ones
    ("kitne NMS update nahi hue", "Not Updated NMS is 1."),
    ("updated NMS count on RAN dashboard", "Updated NMS is 2"),
    ("NMS discovery health", "NMS Discovery Health is 75% (Good)"),
    ("RAN NMS discovery ka health kitna hai", "NMS Discovery Health is 75% (Good)"),
    ("what is the health of NMS discovery on Txn dashboard", "NMS Discovery Health is 45% (Fair)"),  # NETIQ's screen says Fair
    ("audit insights mein missing hardware kitna hai", "Missing Hardware is 900"),
    ("which is the top audit issue on RAN dashboard", "Missing Hardware is 900"),
    ("top 3 audit issues on RAN dashboard", "Missing Hardware 900, Nomenclature Issue 310, GPS issue 41."),
    ("top 5 data validation anomalies", "Missing Hardware 900"),
    ("nomenclature issue count", "Nomenclature Issue is 310"),  # the documents gave a sample number
    ("missing hardware count", "Missing Hardware is 900"),
    ("missing hardware breakdown", "Cabinet Info Missing 40, HW Version Missing 9, Serial Number Missing 3, Board Name Missing 0"),
    ("how many nodes have cabinet info missing", "Cabinet Info Missing is 40"),
    ("AI inference correct sites percentage", "Correct Sites is 300 (75%)"),
    ("total sites on the AI inference card", "Total Sites is 400"),  # without "card": the Site Inference list (24 Dec)
    ("cell only sites", "Cell Only Sites is 30"),
    ("Total cell only of Ai Inference of RAN Dashboard", "Cell Only Sites 30 (7.5%), Total Cells 5,000"),  # both meanings (QA, 29 Dec)
    ("user plan count of network IP audit on RAN dashboard", "Network IP Audit: User Plane IPs: "),
    ("AI inference sites summary", "Total Sites 400, Correct Sites 300 (75%)"),
    ("network audit overview", "Network Audit Overview: Total Issues 1,268, Total Consistent Cases"),
    ("consistency rate of network audit", "Consistency Rate"),
    ("network audit overview mein GPS issue kitne hai", "GPS issue is 41"),
    ("node distribution", "Node Distribution: BTS 300 (33%), eNodeB 500 (56%), gNodeB 100 (11%)"),
    ("BTS count in node distribution", "BTS is 300 (33%)"),
    ("node distribution on MW dashboard", "Txn → MW dashboard, Vendor wise Node Distribution: "),  # the Txn dashboard's own chart
    ("cell distribution 4G FDD count", "FDD Cells (4G) is 2,500"),
    ("how many eNodeB changed vs previous on RAN dashboard", "eNodeB Changed vs Previous is 12"),
    ("4G cell name changes on RAN dashboard", "Cell Name Changes (4G) is 20"),
    ("Radio Intelligence total NMS", "Total NMS is 4"),
    ("microwave intelligence standalone MW count", "Txn → MW dashboard, Standalone MW is 33"),
    ("RAN dashboard summary", "Total NMS 4, Total Sites 400, Total Nodes 1,200"),
    ("capacity wise hop count on Txn dashboard", "Capacity-wise Hop category: 0 – 250: 60, 251 – 500: 25"),
])
async def test_every_card_of_netiqs_dashboard_answers_with_its_figures(question, says):
    (reply,), _ = await _chat(question)
    assert reply.status == "SUCCESS" and says in reply.answer, reply.answer
    assert "record" not in reply.answer and reply.table.rows


@pytest.mark.anyio
@pytest.mark.parametrize("question", [
    "How many vendors are available in Total NMS on the RAN Dashboard, and provide their vendor names?",
    "How many vendors are available in Total NMS on the RAN Dashboard", "vendor names in Total NMS on RAN dashboard",
    "vendor wise NMS count on RAN dashboard"])
async def test_the_vendors_behind_total_nms(question):
    (reply,), netiq = await _chat(question)
    assert reply.status == "SUCCESS" and "Nokia 7 (63.6%), Ericsson 3 (27.3%), Samsung 1 (9.1%)" in reply.answer
    assert ("wise" in question) or "RAN - Total NMS has 3 vendors" in reply.answer
    assert {q.report_id for q in netiq.sent} == {"DASH_TOTAL_NMS"}


@pytest.mark.anyio
async def test_vendor_questions_follow_the_circle_and_the_txn_dashboard():
    (gujarat,), _ = await _chat("how many vendors are in Total NMS on the RAN dashboard in Gujarat")
    assert "RAN - Total NMS in Gujarat has 2 vendors: Ericsson 3 (60%), Nokia 2 (40%)" in gujarat.answer
    (txn,), netiq = await _chat("how many vendors are in Total NMS on the Txn dashboard")
    assert netiq.sent[-1].report_id == "DASH_TOTAL_TXN_NMS" and "3 vendors" in txn.answer
    (ubr,), netiq = await _chat("vendor names in Total NMS of the UBR dashboard")
    assert netiq.sent[-1].filters["technology"] == "UBR" and "UBR - Total NMS has" in ubr.answer and "MW" not in ubr.answer
    (limited,), netiq = await _chat("how many vendors are in Total NMS on the RAN dashboard", circles=("MH",))
    assert "1 vendor: Samsung 1" in limited.answer and {q.circle for q in netiq.sent} == {"MH"}


@pytest.mark.anyio
async def test_vendors_of_both_dashboards_says_which_one_it_gives():
    (reply,), _ = await _chat("how many vendors are in Total NMS on the RAN and Txn dashboard")
    assert "3 vendors" in reply.answer and "These are the RAN vendors: for microwave, ask for the Txn dashboard." in reply.answer


@pytest.mark.anyio
async def test_circle_by_circle():
    (ran, txn), _ = await _chat("circle wise audit insights of RAN dashboard for Bihar and Gujarat",
                                "Txn audit insights for Bihar and Gujarat")
    assert "Missing Hardware by circle" in ran.answer and "2G Compliance 4" in ran.answer  # all types, not only the top five
    row = {r["circle"]: r for r in txn.table.rows}
    assert row["GJ"]["Duplicate Node"] == 9 and row["GJ"]["Missing Txn Links"] is None  # not in its top five: unknown, not 0
    assert "top five" in txn.answer and "None in" not in txn.answer


@pytest.mark.anyio
async def test_health_is_never_added_up_and_the_breakdown_follows_the_circle():
    (health,), _ = await _chat("circle wise NMS discovery health for Bihar and Gujarat")
    assert "Bihar 75%, Gujarat 75%." in health.answer and "150" not in health.answer and "Together" not in health.answer
    (count, split), netiq = await _chat("missing hardware count in Tamil Nadu", "give me its breakdown")
    assert "in Tamil Nadu, Missing Hardware is 900" in count.answer and "in Tamil Nadu: Cabinet Info Missing 40" in split.answer
    assert {q.circle for q in netiq.sent} == {"TN"} and len(netiq.sent) == 7
    (several,), _ = await _chat("missing hardware breakdown in Bihar and Gujarat")
    assert "Bihar 40, Gujarat 40. Together: Cabinet Info Missing 80" in several.answer
    (every,), netiq = await _chat("circle wise missing hardware breakdown")  # 138 calls: too many for NETIQ
    assert "up to 6 circles" in every.answer and not netiq.sent


@pytest.mark.anyio
async def test_what_the_dashboard_does_not_hold_is_said():
    (day,), netiq = await _chat("audit insights for 20 Oct 2026")
    assert day.status == "NO_MATCH" and "only its latest figures" in day.answer and not netiq.sent
    (sites,), _ = await _chat("how many sites are not updated on RAN dashboard")
    assert sites.status == "EMPTY" and "no such figures" in sites.answer  # never the Updated Sites figure


@pytest.mark.parametrize("question", [
    "what is audit insights?", "what is NMS discovery?", "cell discovery kya hota hai", "what is network audit overview?",
    "network health scorecard", "hardware health report", "missing hardware report", "which nodes have missing hardware",
    "node distribution by vendor", "band wise cell distribution", "boards without product code", "NMS status", "GPS audit report in Kerala",
    "AI predictions for missing parameters", "2G compliance report", "node changes in Bihar", "boards with missing serial number"])
def test_reports_and_meanings_are_not_taken_for_a_card(question):
    assert read_dashboard(question) is None


def test_a_total_over_2g_4g_and_5g_is_the_dashboards():
    assert read_dashboard("total cells in Bihar").reports == ("RAN_DASHBOARD",)  # it asked "4G, 5G or 2G?"
    assert read_dashboard("total 4G cells in Bihar") is None and read_dashboard("total cells in MW") is None  # NETIQ's cell report


@pytest.mark.anyio
async def test_a_card_the_asked_dashboard_does_not_have():
    """QA, 29 Dec: it said where to ask instead of giving the number."""
    (reply, plane), netiq = await _chat("network IP audit count for MW", "Give me total count of user plan of Network Ip Audit of MW Dashboard")
    assert reply.status == plane.status == "SUCCESS", (reply.answer, plane.answer)
    assert reply.answer.startswith("NETIQ shows Network IP Audit on its RAN dashboard only, so these are the RAN figures. On NETIQ's RAN dashboard")
    assert "User Plane IPs: 4G " in plane.answer and "Missing VLAN" not in plane.answer
    assert netiq.sent


@pytest.mark.anyio
async def test_a_txn_card_with_4g_is_still_refused():
    (reply,), netiq = await _chat("capacity wise 4G hop count on RAN dashboard")
    assert reply.status == "NO_MATCH" and "on its Txn dashboard only" in reply.answer and not netiq.sent


@pytest.mark.anyio
async def test_follow_ups_and_other_questions():
    (_, moved, tech), _ = await _chat("AI inference count for Bihar", "now for Gujarat", "network IP audit count in 5G for Gujarat")
    assert "RAN dashboard in Gujarat, AI Inference: AI Inferred Sites 30" in moved.answer
    assert "2G" not in tech.answer and "Missing VLAN: 5G 4" in tech.answer
    (asked, listed), netiq = await _chat("show RAN Total NMS list", "RAN - Total NMS")  # our own report name, picked
    assert asked.status == "AMBIGUOUS" and listed.report_id == "DASH_TOTAL_NMS" and len(listed.table.rows) == 11
    (listed,), netiq = await _chat("Show the AI site inference report for Delhi")
    assert listed.report_id == "AI_SITE_INFERENCE" and netiq.sent[-1].report_id == "AI_SITE_INFERENCE"  # the list itself
