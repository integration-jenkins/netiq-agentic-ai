"""NETIQ's own report names reach the report, and report files list the columns NETIQ's sources give (17 Dec mapping)."""
import pytest

from app.llms.report_selector import ReportSelector
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext
from src.settings.loader import load_report_definition
from tests.fake_netiq import FakeNetiq

PAN = UserContext(username="tester", permitted_circles=["*"])


# Names from NETIQ's screens (its code) and its RAN data description, each used by one report only
@pytest.mark.parametrize("name, report", [
    ("Transmission Node Report", "MW_UBR_NODE_INVENTORY"),
    ("TXN Node Validator", "MW_UBR_NODE_VALIDATION"),
    ("TXN Hardware Validator", "MW_HARDWARE_VALIDATION"),
    ("Missing Remarks Report", "AUDIT_MISSING_REMARKS"),
    ("Missing Field Detector", "AUDIT_MISSING_FIELDS"),
    ("IP Address Validator", "AUDIT_IP_VALIDATION"),
    ("Non-Matched Freq. HOP", "MW_NON_MATCHED_FREQUENCY"),
    ("MW - TXN Orphan Nodes", "MW_TXN_ORPHAN_NODES"),
    ("TXN Orphan Nodes", "MW_TXN_ORPHAN_NODES"),
    ("Orphan Tnx Links", "MW_ORPHAN_TXN_LINKS"),
    ("TXN Non Matched Hop", "MW_NON_MATCHED_HOP_TYPE"),
    ("Non-Matched Channel BW. HOP", "MW_NON_MATCHED_CHANNEL_BANDWIDTH"),
])
def test_netiqs_own_report_name_reaches_the_report(name, report):
    pick = ReportSelector().select_report(name)
    assert (pick.status, pick.report_id) == ("MATCH", report)


def test_missing_fields_in_another_question_keep_that_report():
    pick = ReportSelector().select_report("Show wireline nodes using this VLAN and identify missing fields.")
    assert pick.report_id == "WIRELINE_VLAN_IP"


def test_orphan_nodes_alone_are_still_the_ran_ghost_nodes():
    assert ReportSelector().select_report("Orphan Nodes").report_id == "RAN_GHOST_NODE"


@pytest.mark.parametrize("report, fields", [
    ("RAN_CELL_5G", ["freqBand"]),
    ("RAN_IP_INVENTORY", ["macAddress", "connectedPort", "ranPortSpeed", "connectedBoard"]),
])
def test_report_reads_the_fields_netiq_sends(report, fields):
    read = [c["dto_accessor"] for c in load_report_definition(report)["columns"]]
    assert all(f in read for f in fields)


@pytest.mark.parametrize("report", ["RAN_NODE_INVENTORY", "RAN_ENODEB", "RAN_GNODEB", "RAN_BTS", "RAN_SRAN"])
def test_the_band_columns_of_node_reports_are_optional(report):
    # They are on NETIQ's screen, but the local NETIQ sent none of them (17 Dec): without the mark the live check fails,
    # and --write would switch the node report off
    band = [c for c in load_report_definition(report)["columns"] if c["dto_accessor"].startswith(("freq_band_", "ul_", "dl_"))]
    assert band and all(c.get("optional") is True for c in band)


@pytest.mark.parametrize("report, header, field", [
    ("AUDIT_DUPLICATE_2G_CELL", "Attribute", "duplicateReason"),
    ("AUDIT_DUPLICATE_4G_CELL", "Duplicate Value", "duplicateValue"),
    ("AUDIT_DUPLICATE_5G_CELL", "Count", "duplicateCount"),
    ("AUDIT_DUPLICATE_NODE", "Attribute", "duplicateReason"),
    ("AUDIT_DUPLICATE_IP", "Count", "frequency"),
    ("AUDIT_DUPLICATE_EQUIPMENT", "Board Serial Number", "srNumber"),
    ("AUDIT_SITE_ID_INTEGRITY", "Node Site ID", "expectedSiteId"),
    ("AUDIT_CELL_RU_MAPPING", "RU Name", "rruName"),
    ("AUDIT_IP_VALIDATION", "IP Address", "nodeIp"),
    ("AUDIT_HARDWARE_CONSISTENCY", "Node ID", "nodeId"),
    ("AUDIT_MISSING_FIELDS", "Missing Attribute", "missingAttribute"),
    ("AUDIT_MISSING_REMARKS", "Missing Value", "missingRemark"),
    ("AUDIT_NOMENCLATURE", "Node ID", "entityId"),
])
def test_audit_lists_netiqs_columns(report, header, field):
    columns = {c["dto_accessor"]: c["ui_header"] for c in load_report_definition(report)["columns"]}
    assert columns.get(field) == header


@pytest.mark.anyio
@pytest.mark.parametrize("sent", [True, False])
async def test_column_names_of_enodeb_are_the_fields_netiq_sends(sent):
    service = chat_service_without_model()
    service.retrieval.http_client = FakeNetiq([{"circle": "BR", "enodebId": "1", **({"freq_band_4g": None} if sent else {})}])
    reply = await service.process_chat(
        ChatRequest(query="Give me the column names of RAN eNodeB", session_id=f"s-enodeb-columns-{sent}"), PAN)
    assert reply.report_id == "RAN_ENODEB" and "eNodeB ID" in reply.answer and ("Freq Band 4G" in reply.answer) is sent
