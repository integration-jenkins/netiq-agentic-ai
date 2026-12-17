"""Each report calls the NETIQ address that really serves it (checked in the NETIQ Java source, 16 Dec)."""
import pytest

from app.orchestrator.planner import unavailable_reason
from src.settings.loader import load_catalog_config, load_report_definition

TXN = "/api/v1/audit/reports/TXN/"
# NETIQ's TXN audit address serves only these codes; any other code fails there with HTTP 500
TXN_CODES = {"txn-duplicate-node", "txn-orphan-ran-sites", "txn-orphan-nodes", "txn-orphan-tnx-links",
             "txn-missing-txn-links", "txn-non-matched-channel-spacing", "txn-non-matched-freq",
             "txn-non-matched-hop-type"}

MOVED = {
    "UBR_TRANSMISSION_LINK_AUDIT": "/api/v1/audit/reports/ubr-tr-audit",
    "MW_PLANNED_VS_CONFIGURED": "/api/v1/audit/reports/planned-vs-configured-audit",
    "MW_LINK_AUDIT": "/api/v1/audit/reports/mw-tr-link-audit",
    "AI_CELL_TO_RU_LINK_AUDIT": "/api/v1/ai/cell-to-ru/report",
    "AI_RAN_UPGRADE_AND_LOCATION_INTELLIGENCE": "/api/v1/ai/ran-upgrade/report",
}


def test_only_txn_codes_go_to_the_txn_audit_address():
    callable_ids = [r["id"] for r in load_catalog_config()["reports"] if not unavailable_reason(r["id"])]
    paths = {r: load_report_definition(r)["api"]["path"] for r in callable_ids}
    assert {r: p for r, p in paths.items() if p.startswith(TXN) and p[len(TXN):] not in TXN_CODES} == {}


@pytest.mark.parametrize("report_id, path", MOVED.items())
def test_report_calls_the_address_netiq_serves_it_on(report_id, path):
    report = load_report_definition(report_id)
    assert report["api"]["path"] == path
    assert report["api"]["request_dto"] == "AuditReportRequest"
    mapping = report["response_mapping"]  # both addresses send total, page and pageSize at the top of the reply
    assert (mapping["total_path"], mapping["page_path"], mapping["size_path"]) == ("total", "page", "pageSize")
