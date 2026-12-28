"""scripts/verify_live_apis.py: the verdict per report, and marking only the right lines of the YAML files."""
import json

import httpx
import pytest

from scripts.verify_live_apis import (NO_ROWS, NO_SUCH_CIRCLE, ZEROS, check_report, empty_everywhere, report_flags,
                                     reports_to_check, set_flags)
from src.adapters.netiq_http.response_adapters import ResponseAdapterRegistry
from src.settings.loader import load_report_definition

REPORT = load_report_definition("RAN_ENODEB")
FULL_ROW = {c["dto_accessor"]: "x" for c in REPORT["columns"] if c.get("dto_accessor") and not c.get("optional")}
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
    assert sent[0]["size"] == 20 and sent[0]["filters"]["circle"] == "BR"  # the chatbot's own request, 20 rows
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


def test_a_column_left_out_of_one_row_but_sent_in_another_is_found():
    # NETIQ leaves empty fields out of a row (MW board and transceiver replies, 16 Dec server): one row isn't enough
    gone = next(iter(FULL_ROW))
    first = {k: v for k, v in FULL_ROW.items() if k != gone}
    assert _check(200, {"success": True, "data": [first, FULL_ROW], "total": 2})["verdict"] == "PASS"


def test_mw_ip_inventory_reads_the_subnet_field_netiq_sends():
    fields = [c["dto_accessor"] for c in load_report_definition("MW_UBR_IP_INVENTORY")["columns"]]
    assert "subnetMask" in fields and "subnet" not in fields


def test_the_stitching_report_reads_the_circle_as_netiq_sends_it():
    """24 Dec server: NETIQ sends `circleCode`, our list said `circle`, so the report failed its check."""
    report = load_report_definition("STITCHING_END_TO_END_SERVICE_REPORT")
    row = {c["dto_accessor"]: "x" for c in report["columns"] if c["ui_header"] != "Circle"} | {"circleCode": "GJ"}

    def netiq(request: httpx.Request) -> httpx.Response:
        known = json.loads(request.content)["circles"] != [NO_SUCH_CIRCLE]
        return httpx.Response(200, json={"success": True, "data": [row], "total": 9} if known else NO_DATA)

    with httpx.Client(base_url="http://netiq", transport=httpx.MockTransport(netiq)) as http:
        assert check_report(http, report, circle="GJ")["verdict"] == "PASS"
    assert ResponseAdapterRegistry.get_adapter(report).normalize_row_aliases(row)["circle"] == "GJ"  # shown under "Circle"


def test_pass_records_the_total():
    assert _check(200, {"success": True, "data": [FULL_ROW], "total": 3842})["total"] == 3842


ROWS = {"success": True, "data": [FULL_ROW], "total": 3842}


def _vendor_check(made_up_vendor_rows: bool, real_vendor_rows: bool) -> tuple[dict, list[dict]]:
    sent = []

    def netiq(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        vendor, circle = sent[-1]["filters"].get("vendor"), sent[-1]["filters"].get("circle")
        if circle == NO_SUCH_CIRCLE:
            return httpx.Response(200, json=NO_DATA)
        if vendor == "NO_SUCH_VENDOR_CHECK":
            return httpx.Response(200, json=ROWS if made_up_vendor_rows else NO_DATA)
        if vendor:
            return httpx.Response(200, json=ROWS if real_vendor_rows and vendor == "Ericsson" else NO_DATA)
        return httpx.Response(200, json=ROWS)

    with httpx.Client(base_url="http://netiq", transport=httpx.MockTransport(netiq)) as http:
        return check_report(http, REPORT, circle="BR"), sent


@pytest.mark.parametrize("made_up_vendor_rows, real_vendor_rows, applied", [
    (False, True, True),  # no rows for a made-up vendor, rows for a real one: NETIQ applies the vendor
    (True, True, False),  # rows anyway: NETIQ ignores the vendor
    # 16 Dec server: NETIQ's 4G cell report sent no rows for a made-up vendor, and none for Nokia either
    (False, False, False),
])
def test_a_pass_also_checks_whether_netiq_applies_the_vendor(made_up_vendor_rows, real_vendor_rows, applied):
    result, sent = _vendor_check(made_up_vendor_rows, real_vendor_rows)
    assert result["verdict"] == "PASS" and result["vendor_filter"] is applied
    assert sent[1]["filters"] == {"vendor": "NO_SUCH_VENDOR_CHECK", "circle": "BR"}
    assert sent[-1]["filters"] == {"circle": NO_SUCH_CIRCLE}  # last, a circle no network has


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
    assert "MW_CONFIGURATION_VALIDATION" not in ids  # setup not finished (planner)
    assert {"AI_SITE_INFERENCE", "AI_DUPLICATE_NODE_IDS"} <= ids  # connected on 24 Dec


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


# 16 Dec server: NETIQ said 0 cells are missing LAC, so the report stayed off and the chat said "not checked".
# Checked for every circle, NETIQ's "none" is true for every user, whatever NETIQ does with the circle.
LAC = load_report_definition("DASH_CELLS_MISSING_LAC")
LOOKUP = load_report_definition("SITE_TOPOLOGY")  # finds one record by its ID


def _empty(report_id="DASH_CELLS_MISSING_LAC", **changes):
    return {"report_id": report_id, "verdict": "NO_DATA", "note": NO_ROWS, "total": 0, "api_id": "netiq_post_api_kpis_type",
            **changes}


@pytest.mark.parametrize("result", [_empty(), _empty("AI_BASELINE_AUDIT_SUMMARY", note=ZEROS, total=None)])
def test_a_report_with_nothing_in_any_circle_goes_on(result):
    assert empty_everywhere(result, LAC, circle=None)


@pytest.mark.parametrize("result, report, circle", [
    (_empty(), LAC, "BR"),  # checked for one circle only: other circles may have records
    (_empty(total=None), LAC, None),  # NETIQ didn't say 0 itself
    (_empty(), LOOKUP, None),  # a look-up by ID: empty only for the sample ID
    (_empty(verdict="FAIL", note="HTTP 500"), LAC, None),
])
def test_other_reports_without_records_stay_off(result, report, circle):
    assert not empty_everywhere(result, report, circle)


def test_a_report_switched_on_while_empty_is_marked_so():
    assert report_flags(_empty(verdict="PASS", checked_empty=True), "api:\n  verification_status: UNVERIFIED\n") \
        == {"checked_empty": "true"}


@pytest.mark.parametrize("yaml_text, flags", [
    ("api:\n  checked_empty: true\n", {"checked_empty": "false"}),  # it had rows this time: a full pass
    ("api:\n  verification_status: UNVERIFIED\n", {}),  # no new line in files that never had it
])
def test_a_full_pass_clears_the_empty_mark(yaml_text, flags):
    assert report_flags({"verdict": "PASS", "note": "all 3 columns found"}, yaml_text) == flags


# NETIQ's MW board and transceiver replies leave out every empty field (Java @JsonInclude NON_NULL): on the 18 Dec
# server some columns were blank in all 20 sample rows, so they looked missing and the circle was never checked.
SKIPS_EMPTY = {**REPORT, "response_mapping": {**REPORT.get("response_mapping", {}), "skips_empty_fields": True}}
SOME_BLANK = {k: v for k, v in list(FULL_ROW.items())[:-2]}  # the last two columns blank in every row


def _check_skips_empty(row: dict, applies_circle: bool = True) -> dict:
    def netiq(request: httpx.Request) -> httpx.Response:
        if applies_circle and json.loads(request.content)["filters"].get("circle") == NO_SUCH_CIRCLE:
            return httpx.Response(200, json=NO_DATA)
        return httpx.Response(200, json={"success": True, "data": [row, row], "total": 2})

    with httpx.Client(base_url="http://netiq", transport=httpx.MockTransport(netiq)) as http:
        return check_report(http, SKIPS_EMPTY, circle="BR")


def test_a_reply_that_skips_empty_fields_passes_with_blank_columns_named():
    result = _check_skips_empty(SOME_BLANK)
    blank = list(FULL_ROW)[-2:]
    assert result["verdict"] == "PASS" and "vendor_filter" in result
    assert all(c in result["note"] for c in blank) and "blank" in result["note"]


def test_a_reply_that_skips_empty_fields_still_gets_the_circle_check():
    result = _check_skips_empty(SOME_BLANK, applies_circle=False)
    assert result["verdict"] == "FAIL" and "ignores the circle" in result["note"]


def test_a_reply_that_skips_empty_fields_but_has_none_of_the_columns_fails():
    assert _check_skips_empty({"somethingElse": "x"})["verdict"] == "FAIL"


def test_a_column_an_older_netiq_does_not_send_yet_does_not_fail_the_report():  # "Freq Band 4G", "Processed At"
    assert any(c.get("optional") for c in REPORT["columns"]) and _check(200, {"success": True, "data": [FULL_ROW], "total": 1})[
        "verdict"] != "FAIL"


def test_the_mw_port_report_passes_without_its_manufacturer():
    """18 and 28 Dec server: NETIQ sends 25 of its 26 columns, all but Manufacturer, so the report stayed off."""
    report = load_report_definition("MW_UBR_PORT_INVENTORY")
    row = {c["dto_accessor"]: "x" for c in report["columns"] if c.get("dto_accessor") and c["dto_accessor"] != "manufacturer"}

    def netiq(request: httpx.Request) -> httpx.Response:
        right = json.loads(request.content)["filters"].get("circle") != NO_SUCH_CIRCLE
        return httpx.Response(200, json={"success": True, "data": [row], "total": 1} if right else NO_DATA)
    with httpx.Client(base_url="http://netiq", transport=httpx.MockTransport(netiq)) as http:
        result = check_report(http, report, circle="BR")
    assert result["verdict"] == "PASS", result["note"]


def test_a_missing_column_still_fails_a_report_without_the_mark():
    assert _check(200, {"success": True, "data": [SOME_BLANK], "total": 1})["verdict"] == "FAIL"


@pytest.mark.parametrize("report_id", ["MW_UBR_BOARD_HARDWARE", "MW_UBR_TRANSCEIVER"])
def test_mw_board_and_transceiver_are_marked_as_skipping_empty_fields(report_id):
    assert load_report_definition(report_id)["response_mapping"]["skips_empty_fields"] is True
