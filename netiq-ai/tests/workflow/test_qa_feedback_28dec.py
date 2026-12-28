"""The QA team's list of 28 Dec: the points still open, each question as it was typed."""
import uuid

import pytest

from app.llms.report_selector import default_report_selector
from app.orchestrator import dashboard
from app.orchestrator.aggregation import find_aggregation
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext
from src.settings.loader import load_report_definition
from tests.fake_netiq import FakeNetiq

# 5 MW, 3 UBR and 2 nodes that are both
TXN = [{"nodeId": f"T{i}", "siteId": f"S{i}", "circle": "BR" if i % 2 else "GJ", "domain": "MW" if i < 5 else "UBR"} for i in range(8)]
NMS = [{"circle": "PB", "vendor": v, "nmsIp": f"10.0.0.{i}", "nmsName": f"{v}-{i}"} for i, v in enumerate(
    ["Nokia"] * 7 + ["Samsung"] * 3 + ["ZTE"] * 2)]
AUDIT = [{"nodeId": n, "siteId": s, "circle": "BR", "status": "FAILED"} for n, s in (("MRBTS-938394", "BR1234"), ("MRBTS-111111", "BR9999"))]


async def _chat(*questions, netiq):
    service, sid = chat_service_without_model(), uuid.uuid4().hex
    service.retrieval.http_client = netiq
    user = UserContext(username="qa-28dec", permitted_circles=["*"])
    return [await service.process_chat(ChatRequest(query=q, session_id=sid), user) for q in questions]


# 6: a field that is empty in NETIQ's first record was left out of the column names
@pytest.mark.anyio
async def test_column_names_come_from_more_than_one_record():
    rows = [{"circle": "BR", "nodeId": "N1"}, {"circle": "BR", "nodeId": "N2", "servingPlane": "OAM"}]
    (reply,) = await _chat("Give me column names of RAN IP report", netiq=FakeNetiq(rows))
    assert "Serving Plane" in [r["columnName"] for r in reply.table.rows]


# 16: "vendors on the RAN dashboard" counted the nodes' vendors, so ZTE (only in Total NMS) was missing
@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [
    ("How many vendors is present at Ran Dashbaord?", "DASH_TOTAL_NMS"), ("vendor names on RAN dashboard", "DASH_TOTAL_NMS"),
    ("how many vendors on Txn dashboard", "DASH_TOTAL_TXN_NMS")])
async def test_the_vendors_of_a_dashboard_are_those_of_its_total_nms(question, report):
    netiq = FakeNetiq(NMS)
    (reply,) = await _chat(question, netiq=netiq)
    assert {q.report_id for q in netiq.sent} == {report}
    assert "3 vendors" in reply.answer and "ZTE 2" in reply.answer


def test_the_vendors_of_the_nodes_stay_with_the_nodes():
    assert dashboard.vendors_of("how many vendors in Total Nodes on the RAN dashboard") == "RAN_NODE_INVENTORY"


# 21: MW, UBR and ALL asked together
@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [
    ("MW node report mw, all and urb counts", "MW_UBR_NODE_INVENTORY"),
    ("TXN Node report report count of MW, UBR and ALL.", "MW_UBR_NODE_INVENTORY"),
    ("Txn node count for MW, UBR and ALL", "MW_UBR_NODE_INVENTORY"),
    ("count of TXN site report for MW, UBR and ALL", "MW_UBR_SITE_INVENTORY"),
    ("MW site report MW, UBR and all counts", "MW_UBR_SITE_INVENTORY"),
    ("give me MW and UBR counts separately for Txn node report", "MW_UBR_NODE_INVENTORY"),
])
async def test_mw_ubr_and_all_in_one_question(question, report):
    netiq = FakeNetiq(TXN)
    (reply,) = await _chat(question, netiq=netiq)
    assert (reply.status, reply.report_id) == ("SUCCESS", report), reply.answer
    assert {r["type"]: r["recordCount"] for r in reply.table.rows} == {"MW": 5, "UBR": 3, "ALL": 8}
    assert "MW 5" in reply.answer and "UBR 3" in reply.answer and "ALL 8" in reply.answer


@pytest.mark.anyio
async def test_mw_ubr_and_all_in_one_circle_and_the_next_one():
    first, then = await _chat("MW node report MW, UBR and ALL counts in Bihar", "now for Gujarat", netiq=FakeNetiq(TXN))
    assert "in Bihar" in first.answer and "ALL 4" in first.answer and "in Gujarat" in then.answer and "ALL 4" in then.answer


@pytest.mark.parametrize("question, report", [
    ("how many Txn sites in Bihar", "MW_UBR_SITE_INVENTORY"), ("TXN site report", "MW_UBR_SITE_INVENTORY"),
    ("Txn orphan RAN sites", "MW_ORPHAN_RAN_SITE_AUDIT"), ("standalone Txn sites", "DASH_STANDALONE_SITES"),
    ("Txn sites without gps", "DASH_STANDALONE_SITES_NO_GPS")])
def test_txn_sites_are_the_site_report(question, report):
    assert default_report_selector.select_report(question).report_id == report


@pytest.mark.parametrize("question", ["total MW and UBR nodes in Bihar", "how many MW/UBR nodes", "MW and UBR nodes in all circles",
                                      "count of MW and UBR and all circles"])
def test_these_ask_for_one_count_of_both_types(question):
    agg, _ = find_aggregation(question)
    assert not agg or not agg.versus


@pytest.mark.anyio
async def test_mw_and_ubr_nodes_without_all_stay_one_count():
    (reply,) = await _chat("how many MW and UBR nodes in Bihar", netiq=FakeNetiq(TXN))
    assert "4 records" in reply.answer


# 22: NETIQ's search finds a node in the audits too; our setup didn't say so
@pytest.mark.anyio
async def test_a_node_is_looked_up_in_the_ip_validation_report():
    netiq = FakeNetiq(AUDIT)
    found, missing = await _chat('"MRBTS-938394" Node ID is present in IP Validation report?',
                                 '"MRBTS-777777" Node ID is present in IP Validation report?', netiq=netiq)
    assert (found.status, found.report_id, len(found.table.rows)) == ("SUCCESS", "AUDIT_IP_VALIDATION", 1)
    assert missing.status == "EMPTY" and "MRBTS-777777" in missing.answer
    assert all([c["key"] for c in q.column_filters] == ["search"] for q in netiq.sent)


@pytest.mark.parametrize("report, finds", [
    ("AUDIT_IP_VALIDATION", ["site", "node"]), ("AUDIT_DUPLICATE_IP", ["site", "node"]), ("AUDIT_SITE_ID_INTEGRITY", ["site", "node"]),
    ("AUDIT_GPS_ACCURACY", ["site", "node"]), ("AUDIT_MAPPING_RULES", ["site", "node"]), ("AUDIT_CELL_RU_MAPPING", ["site", "node", "cell"]),
    ("AUDIT_HARDWARE_CONSISTENCY", ["node"]), ("AUDIT_HARDWARE_HEALTH", ["node"]), ("AUDIT_MISSING_HARDWARE_INFO", ["node"]),
    ("AUDIT_DUPLICATE_NODE", ["node"]), ("AUDIT_DUPLICATE_EQUIPMENT", ["site"]), ("AUDIT_DUPLICATE_2G_CELL", ["cell"]),
    ("AUDIT_DUPLICATE_4G_CELL", ["cell"]), ("AUDIT_DUPLICATE_5G_CELL", ["cell"]), ("MW_UBR_NODE_VALIDATION", ["site", "node"]),
    ("AUDIT_NOMENCLATURE", None),  # NETIQ takes a search on this one and ignores it
])
def test_what_netiqs_search_finds_on_each_audit(report, finds):
    assert (load_report_definition(report)["api"].get("search_finds") or None) == finds
