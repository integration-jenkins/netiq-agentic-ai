"""scripts/verify_live_apis.py: the verdict per report, and marking only the right lines of the YAML files."""
import json

import httpx
import pytest

from scripts.verify_live_apis import NO_SUCH_CIRCLE, check_report, reports_to_check, set_flags
from src.settings.loader import load_report_definition

REPORT = load_report_definition("RAN_ENODEB")
FULL_ROW = {c["dto_accessor"]: "x" for c in REPORT["columns"] if c.get("dto_accessor")}
NO_DATA = {"success": False, "message": "No Data Found!!", "data": [], "total": 0}


def _check(status: int, reply: dict | None = None) -> dict:
    sent = []

    def netiq(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        if sent[-1]["filters"].get("circle") == NO_SUCH_CIRCLE:  # this NETIQ applies the circle
            return httpx.Response(200, json=NO_DATA)
        return httpx.Response(status, json=reply or {})

    with httpx.Client(base_url="http://netiq", transport=httpx.MockTransport(netiq)) as http:
        result = check_report(http, REPORT, circle="BR")
    assert sent[0]["size"] == 1 and sent[0]["filters"]["circle"] == "BR"  # the chatbot's own request, 1 row
    assert sent[0]["nodeType"] == "ENODEB"
    return result


@pytest.mark.parametrize("status, reply, verdict", [
    (200, {"success": True, "data": [FULL_ROW], "total": 3842}, "PASS"),
    (200, {"success": False, "message": "No Data Found!!", "data": [], "total": 0}, "NO_DATA"),
    (200, {"success": True, "data": [{"nodeId": "N1"}], "total": 1}, "FAIL"),  # YAML columns missing in the reply
    (200, {"success": False, "message": "Error fetching data for entity: X", "data": None}, "FAIL"),
    (500, None, "FAIL"),
])
def test_verdict(status, reply, verdict):
    assert _check(status, reply)["verdict"] == verdict


def test_pass_records_the_total():
    assert _check(200, {"success": True, "data": [FULL_ROW], "total": 3842})["total"] == 3842


@pytest.mark.parametrize("vendor_reply, applied", [
    ({"success": False, "message": "No Data Found!!", "data": [], "total": 0}, True),  # unknown vendor: no rows
    ({"success": True, "data": [FULL_ROW], "total": 3842}, False),  # rows anyway: NETIQ ignores the vendor
])
def test_a_pass_also_checks_whether_netiq_applies_the_vendor(vendor_reply, applied):
    replies, sent = iter([{"success": True, "data": [FULL_ROW], "total": 3842}, vendor_reply, NO_DATA]), []

    def netiq(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=next(replies))

    with httpx.Client(base_url="http://netiq", transport=httpx.MockTransport(netiq)) as http:
        result = check_report(http, REPORT, circle="BR")
    assert result["verdict"] == "PASS" and result["vendor_filter"] is applied
    assert sent[1]["filters"] == {"vendor": "NO_SUCH_VENDOR_CHECK", "circle": "BR"}
    assert sent[2]["filters"] == {"circle": NO_SUCH_CIRCLE}  # then a circle no network has


def test_a_report_that_ignores_the_circle_fails():
    def netiq(request: httpx.Request) -> httpx.Response:  # every call gets the same rows, whatever the circle
        return httpx.Response(200, json={"success": True, "data": [FULL_ROW], "total": 3842})

    with httpx.Client(base_url="http://netiq", transport=httpx.MockTransport(netiq)) as http:
        result = check_report(http, REPORT, circle="BR")
    assert result["verdict"] == "FAIL" and "ignores the circle" in result["note"]


def test_marking_adds_a_flag_the_block_does_not_have_yet():
    out = set_flags(REPORT_YAML, "api:", {"vendor_filter": "true"})
    assert "  verification_status: UNVERIFIED\r\n  vendor_filter: true\r\ncolumns:" in out


def test_only_allowed_reports_that_the_chatbot_may_call_are_checked():
    ids = {report["id"] for report, _, _ in reports_to_check()}
    assert "RAN_ENODEB" in ids and "MW_UBR_NODE_INVENTORY" in ids
    assert "STITCHING_END_TO_END_SERVICE_REPORT" not in ids  # setup not finished (planner)
    assert "AI_SITE_INFERENCE" not in ids  # no API


REPORT_YAML = (
    "id: RAN_ENODEB\r\n"
    "api:\r\n"
    "  method: POST\r\n"
    "  production_eligible: false\r\n"
    "  verification_status: UNVERIFIED\r\n"
    "columns:\r\n"
    "- ui_column_id: Circle\r\n"
    "  verification_status: SOURCE_DERIVED\r\n"
)


def test_marking_changes_only_the_api_block_and_keeps_line_endings():
    out = set_flags(REPORT_YAML, "api:", {"verification_status": "VERIFIED", "production_eligible": "true"})
    assert "  production_eligible: true\r\n  verification_status: VERIFIED\r\n" in out
    assert "  verification_status: SOURCE_DERIVED\r\n" in out  # a column's own status is not touched
    assert out.count("\r\n") == REPORT_YAML.count("\r\n")


ALLOWED = (
    "- id: netiq_audit_reports\n"
    "  contract_status: UNVERIFIED\n"
    "  production_eligible: false\n"
    "- id: netiq_audit_reports_txn\n"
    "  contract_status: UNVERIFIED\n"
    "  production_eligible: false\n"
)


def test_marking_an_allowed_api_changes_only_that_entry():
    out = set_flags(ALLOWED, "- id: netiq_audit_reports_txn", {"contract_status": "VERIFIED", "production_eligible": "true"})
    assert out == ALLOWED.replace(
        "_txn\n  contract_status: UNVERIFIED\n  production_eligible: false",
        "_txn\n  contract_status: VERIFIED\n  production_eligible: true")
    out = set_flags(ALLOWED, "- id: netiq_audit_reports", {"contract_status": "VERIFIED"})  # not the _txn entry
    assert out == ALLOWED.replace("netiq_audit_reports\n  contract_status: UNVERIFIED",
                                  "netiq_audit_reports\n  contract_status: VERIFIED")
