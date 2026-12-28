"""NETIQ's dashboard reply holds more than the discovery tiles; every card on its screen is read, with the screen's own sums."""
from src.adapters.netiq_http.client import report_request
from src.adapters.netiq_http.dashboard_cards import dashboard_cards
from src.schemas.reports import ReportQuery
from src.settings.loader import load_report_definition

RAN = {
    "auditInsight": {"GPS issue": 40, "Missing Hardware": 900},
    "auditSummary": [{"name": "GPS issue", "total": 40, "consistent": 7}, {"name": "Duplicate IP", "total": 3, "consistent": 0}],
    "aiInference": {"PREDICTED_SITE": 120, "AI_INFERRED": 120, "CORRECT_SITE": 700, "SITE_BY_NODE": 50, "SITE_BY_CELL": 20,
                    "CELL_ONLY": 10, "TOTAL_SITES": 0, "TOTAL_NODES": 2000, "CORRECT_NODES": 1900, "NON_UNIFORM_NODES": 90,
                    "AI_PREDICTED_NODES": 90, "PREDICTION_ACCURACY_NODE": 95, "TOTAL_CELLS": 8000, "AI_PREDICTED_CELLS": 300},
    "ipsummary": {"4G": {"issueSummary": {"Missing VLAN": 5, "Duplicate IPs": 2}, "planeSummary": [
        {"planeTypeMapped": "User Plane", "totalCount": 100, "percentage": 40.0, "circle": "BR"},
        {"planeTypeMapped": "User Plane", "totalCount": 50, "percentage": 40.0, "circle": "GJ"}]},
        "2G": {"issueSummary": {"Missing VLAN": 1}, "planeSummary": [{"planeTypeMapped": "ABIS IPs", "totalCount": 9}]}},
    "nodeDistribution": {"ENODEB": 1200, "SRANBS": 30}, "cellDistribution": {"4G": {"FDD": 600, "TDD": 200}},
}
TXN = {"vendorWiseNodeDistribution": {"BR": {"Nokia": 5, "Huawei": 2}, "GJ": {"Nokia": 4}}, "capacityHopcategories": {"0 – 250": 8},
       "nodeIpVersionDistribution": [{"ipVersion": "IPv4", "count": 6}],
       "hopTypeGraph": [{"linkConfiguration": "1+0", "linkCount": 3}, {"linkConfiguration": "1+0", "linkCount": 4}]}


def _read(reply):
    return {(r["section"], r["title"]): int(r["value"]) for r in dashboard_cards(reply)}


def test_every_ran_card_is_read_with_the_screens_own_sums():
    got = _read(RAN)
    assert [t for s, t in got if s == "Audit Insights"] == ["Missing Hardware", "GPS issue"]  # the biggest first
    assert got["Network Audit", "GPS issue Consistent Cases"] == 7
    ai = {t: n for (s, t), n in got.items() if s == "AI Inference"}
    assert (ai["AI Inferred Sites"], ai["Cell Only Sites"], ai["Total Sites"]) == (120, 30, 900)  # 700 + 50 + 30 + 120
    assert (ai["AI Predicted Nodes"], ai["Node Prediction Accuracy (%)"], ai["Total Cells"]) == (90, 95, 8000)
    assert got["Network IP Audit", "User Plane IPs (4G)"] == 150 and got["Network IP Audit", "ABIS IPs (2G)"] == 9
    assert got["Node Distribution", "eNodeB"] == 1200 and got["Cell Distribution", "TDD Cells (4G)"] == 200


def test_the_txn_cards_are_added_up_and_missing_cards_have_no_rows():
    assert _read(TXN) == {("Vendor Wise Nodes", "Nokia"): 9, ("Vendor Wise Nodes", "Huawei"): 2, ("Capacity Wise Hops", "0 – 250"): 8,
                          ("Node IP Version", "IPv4"): 6, ("Link Configuration", "1+0"): 7}
    assert dashboard_cards({"summary": {}, "aiInference": None, "auditSummary": None, "ipsummary": {"4G": None}}) == []


def test_the_txn_type_asked_reaches_netiqs_total_nms_list():
    api = load_report_definition("DASH_TOTAL_TXN_NMS")["api"]
    for asked, sent in (({}, "ALL"), ({"technology": "MW"}, "MW"), ({"technology": "UBR"}, "UBR")):
        _, body = report_request(ReportQuery(report_id="DASH_TOTAL_TXN_NMS", page=0, size=50, filters=asked), api, "GJ")
        assert (body["filters"]["subCategory"], body["filters"]["kpi"]) == (sent, "TOTAL NMS")


def test_the_missing_hardware_split_asks_netiq_for_one_kind_at_a_time():
    api = load_report_definition("AUDIT_MISSING_HARDWARE_INFO")["api"]
    params, body = report_request(ReportQuery(report_id="AUDIT_MISSING_HARDWARE_INFO", page=0, size=1, circle="GJ",
                                              filters={"keyword": "Cabinet Info", "circle": "GJ"}), api, "GJ")
    assert params == {"keyword": "Cabinet Info", "circle": "GJ", "page": 0, "size": 1} and body is None
    params, _ = report_request(ReportQuery(report_id="AUDIT_MISSING_HARDWARE_INFO", page=0, size=50), api, None)
    assert params["keyword"] == ""  # NETIQ refuses the call without it
