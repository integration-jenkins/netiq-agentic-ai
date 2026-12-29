"""How many reports, and which, are in a part of NETIQ's menu (QA, 29 Dec: "How many report is present in Validation ran at
Network health scorecard" asked back about three MW reports)."""
import pytest

from app.orchestrator.report_menu import asked


@pytest.mark.parametrize("question, says", [
    ("How many report is present in Validation ran at Network health scorecard",
     "The Network Health Scorecard has 4 reports under RAN → Configuration Validator: GPS Accuracy Audit, Hardware Health Check, "
     "Site ID Integrity Check and IP Address Validator."),
    ("how many reports are in duplicate detector of network health scorecard", "has 6 reports under RAN → Duplicate Detector: Duplicate Node Audit,"),
    ("how many reports are in mapping of RAN in scorecard", "has 2 reports under RAN → Mapping Compliance Audit: Cell-to-RU Link Audit and Mapping"),
    ("how many audits are there in transport audit suite", "The Network Health Scorecard has 5 reports under Transport Audit Suite: TXN Duplicate"),
    ("scorecard me MW ki kitni reports hai", "has 5 reports under Transport Audit Suite"),
    ("how many reports are in network health scorecard", "The Network Health Scorecard has 17 reports: "),
    ("which reports are in network health scorecard", "RAN → Duplicate Detector 6 (Duplicate Node Audit, 4G Duplicate Cell Audit,"),
    ("list all reports of AI insights engine", "The AI Insights Engine has 13 reports: RAN Inference Intelligence 9 (Site Inference,"),
    ("how many reports are there in decommission ledger", "The Decommission Ledger has 10 reports: RAN Decommission Log 5 (NMS Inventory,"),
    ("which reports are in FTTH of network truth repository", "has 4 reports under FTTH Repository: Node, Hardware, Link and Port."),
    ("how many reports are available in netiq", "Network Health Scorecard 17, Network Truth Repository"),
    ("which reports come under RAN repository", "The Network Truth Repository has 15 reports under RAN Repository: Site, All Nodes,"),
    ("validation reports of transport in scorecard: how many", "has 5 reports under Transport Audit Suite"),  # it has no families
])
def test_reports_of_a_part_of_the_menu(question, says):
    assert says in (asked(question) or ""), asked(question)


@pytest.mark.parametrize("question", [
    "what is network health scorecard", "how many nodes have issues in network health scorecard", "show duplicate node audit report",
    "how many records are in GPS accuracy audit of network health scorecard", "list duplicate nodes in Bihar", "how many sites in decommission ledger",
    "which reports are in network health scorecard in Bihar", "how many duplicate reports are there", "RAN validation report",
    "how many reports were deleted from the decommission ledger yesterday", "how many MW links are in NETIQ", "show IP validation report", ""])
def test_other_questions_keep_their_way(question):
    assert asked(question) is None
