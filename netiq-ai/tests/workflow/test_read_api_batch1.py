"""Every NETIQ read API gives results, batch 1 (11 Dec): 4 record lists and 12 summaries, set up from a live probe.

Each API names its filters its own way (circle / circles, technology / tech) and some take a different body (a list of
circles, the stitching filter), so a report setup can say so (`api.param_names`, `api.body_style`). Summary reports
are picked only when the question asks for a summary or an overview. The live check now compares each reply with the
reply for a circle and a vendor that don't exist: the same reply means NETIQ ignores that filter.
"""
import json

import httpx
import pytest

from app.llms.report_selector import default_report_selector
from scripts.eval_orchestrator import chat_service_without_model
from scripts.verify_live_apis import check_report
from src.adapters.netiq_http.client import report_request
from src.adapters.netiq_http.response_adapters import ResponseAdapterRegistry
from src.schemas.chat import ChatRequest
from src.schemas.intent import CANONICAL_GEOGRAPHIC_CIRCLES
from src.schemas.reports import ReportQuery
from src.schemas.user import UserContext
from src.settings.loader import load_report_definition


def _req(report_id: str, circle: str | None = "BR", **filters):
    rep = load_report_definition(report_id)
    return report_request(ReportQuery(report_id=report_id, circle=circle, filters=filters), rep["api"], circle)


def test_each_api_gets_its_own_parameter_names_and_body():
    assert _req("STITCHING_SUMMARY") == ({"circles": "BR", "page": 0, "size": 50}, None)
    assert _req("AI_RAN_UPGRADE_SUMMARY", technology="5G") == ({"circle": "BR", "tech": "5G", "page": 0, "size": 50}, None)
    assert _req("NMS_SERVER_LIST") == (None, ["BR"])
    assert _req("NMS_SERVER_LIST", circle=None) == (None, sorted(CANONICAL_GEOGRAPHIC_CIRCLES))  # [] gives nothing
    assert _req("STITCHING_BOQ") == (None, {"circles": ["BR"], "page": 0, "size": 50})
    params, body = _req("RAN_ENODEB")  # the usual report body, unchanged
    assert params is None and body["filters"] == {"circle": "BR"} and body["nodeType"] == "ENODEB"


def _adapt(report_id: str, raw):
    rep = load_report_definition(report_id)
    return ResponseAdapterRegistry.get_adapter(rep).adapt(
        raw_json=raw, report_id=report_id, domain=rep["domain"], endpoint=rep["api"]["path"],
        report_code=rep["report_code"])


def test_list_replies_object_replies_and_summary_totals_are_read():
    trend = _adapt("AI_DAILY_CHANGE_TREND", [{"date": "2026-06-30", "added": 5}, {"date": "2026-07-01", "added": 2}])
    assert [r["date"] for r in trend.data] == ["2026-06-30", "2026-07-01"]  # the reply itself is the list
    pred = _adapt("AI_MISSING_PARAMETER_PREDICTIONS_SUMMARY", {"counts": {"2G": 1, "4G": 2, "5G": 3, "HW": 4}, "total": 10})
    assert pred.data == [{"2G": 1, "4G": 2, "5G": 3, "HW": 4}]  # rows_path pointing at one object = one row
    stitch = _adapt("STITCHING_SUMMARY", {"totalSites": 9, "stitched": 4, "totalRecords": 0})
    assert len(stitch.data) == 1 and stitch.pagination.totalRecords is None  # a count field, not the page total


@pytest.mark.parametrize("question, report", [
    ("mw degradation summary for bihar", "AI_MW_DEGRADATION_SUMMARY"),
    ("ran upgrade summary bihar", "AI_RAN_UPGRADE_SUMMARY"),
    ("show ran upgrade sites in bihar", "AI_RAN_UPGRADE_AND_LOCATION_INTELLIGENCE"),  # no summary word: the list
    ("stitching summary", "STITCHING_SUMMARY"),
    ("stitching overview for delhi", "STITCHING_SUMMARY"),
    ("boq for bihar", "STITCHING_BOQ"),
    ("gps accuracy audit bihar", "AUDIT_GPS_ACCURACY"),
    ("hardware health check bihar", "AUDIT_HARDWARE_HEALTH"),
    ("nms servers in bihar", "NMS_SERVER_LIST"),
    ("daily change trend", "AI_DAILY_CHANGE_TREND"),
    ("planned vs configured summary punjab", "MW_PLANNED_VS_CONFIGURED_SUMMARY"),
    ("baseline audit summary", "AI_BASELINE_AUDIT_SUMMARY"),
    ("missing parameter predictions summary", "AI_MISSING_PARAMETER_PREDICTIONS_SUMMARY"),
])
def test_questions_pick_the_new_reports(question, report):
    assert default_report_selector.select_report(question).report_id == report


def _verify(report_id: str, reply_for):
    def netiq(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=reply_for(dict(request.url.params)))
    with httpx.Client(base_url="http://netiq", transport=httpx.MockTransport(netiq)) as http:
        return check_report(http, load_report_definition(report_id))


def test_the_live_check_fails_an_api_that_ignores_the_circle():
    full = {"totalLinks": 70, "rapidlyDegrading": 3}
    row = {c["dto_accessor"]: 1 for c in load_report_definition("AI_MW_DEGRADATION_SUMMARY")["columns"]}
    ignores = _verify("AI_MW_DEGRADATION_SUMMARY", lambda p: {**row, **full})
    assert ignores["verdict"] == "FAIL" and "circle" in ignores["note"]
    zero = {k: 0 for k in row}
    honours = _verify("AI_MW_DEGRADATION_SUMMARY", lambda p: zero if p.get("circle") else {**row, **full})
    assert honours["verdict"] == "PASS" and honours["vendor_filter"] is False  # the vendor gave the same reply
    assert _verify("AI_MW_DEGRADATION_SUMMARY", lambda p: zero)["verdict"] == "NO_DATA"  # all zeros: can't tell


@pytest.mark.anyio
async def test_a_summary_question_shows_the_summary_in_chat():
    user = UserContext(username="batch1", permitted_circles=["*"])
    reply = await chat_service_without_model().process_chat(
        ChatRequest(query="mw degradation summary for bihar", session_id="s-b1"), user)
    assert reply.report_id == "AI_MW_DEGRADATION_SUMMARY" and reply.applied_filters.get("circle") == "BR"
    assert reply.status == "SUCCESS" and len(reply.table.rows) == 1 and reply.table.rows[0]["totalLinks"] == 12
