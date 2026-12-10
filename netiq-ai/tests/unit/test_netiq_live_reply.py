"""NETIQ's real report replies (shapes taken from the local NETIQ) are read right through the real report configs."""
import pytest

from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.response_adapters import NetiqReportError, ResponseAdapterRegistry
from src.schemas.chat import ChatRequest
from src.schemas.reports import ReportMode, ReportStatus
from src.schemas.user import UserContext
from src.settings.loader import load_report_definition

ROWS = [{"nodeId": "N1", "nodeName": "BR_NODE_1", "circle": "BR"}, {"nodeId": "N2", "nodeName": "BR_NODE_2", "circle": "BR"}]
DATA = {"success": True, "message": "Data fetched successfully", "data": ROWS, "page": 0, "pageSize": 2, "total": 3842,
        "hasNext": True, "content": ROWS, "totalElements": 3842, "totalPages": 1921}
NO_DATA = {"success": False, "message": "No Data Found!!", "data": [], "page": 0, "pageSize": 0, "total": 0,
           "hasNext": False, "content": [], "totalElements": 0, "totalPages": 0}
# The audit and data services catch their own failures and answer HTTP 200 with this.
NETIQ_ERROR = {"success": False, "message": "Error fetching data for entity: MISSING_REMARKS", "data": None}


def _read(raw: dict, report_id: str = "RAN_ENODEB"):
    report = load_report_definition(report_id)
    return ResponseAdapterRegistry.get_adapter(report).adapt(
        raw_json=raw, report_id=report_id, domain=report["domain"], endpoint=report["api"]["path"],
        report_code=report["report_code"], mode=ReportMode.LIVE, circle="BR", query_page=0, query_size=2)


def test_rows_and_the_total_are_read():
    page = _read(DATA)
    assert page.status == ReportStatus.SUCCESS
    assert [r["nodeId"] for r in page.data] == ["N1", "N2"]
    assert page.pagination.totalRecords == 3842 and page.pagination.hasNext is True


def test_no_data_found_is_an_empty_result_not_an_error():
    page = _read(NO_DATA)
    assert page.status == ReportStatus.EMPTY
    assert page.data == [] and page.pagination.totalRecords == 0


@pytest.mark.parametrize("report_id", ["RAN_ENODEB", "MW_DUPLICATE_NODE_AUDIT"])
def test_a_netiq_error_sent_as_http_200_is_an_error_not_no_data(report_id):
    with pytest.raises(NetiqReportError):
        _read(NETIQ_ERROR, report_id)


# GET /api/v1/ai/daily-change/summary answers one object, not rows (Java SummaryResponseDto).
DAILY_SUMMARY = {"executionDate": "D2", "comparisonDate": "D1", "totalChanges": 120, "totalChangesDelta": 4.5,
                 "addedCount": 50, "addedDelta": 1.0, "removedCount": 30, "removedDelta": -2.0, "modifiedCount": 40,
                 "modifiedDelta": 0.0, "auditRaisedCount": 7, "auditRaisedDelta": 0.0, "auditClearedCount": 3,
                 "auditClearedDelta": 0.0, "executiveSummary": "120 changes.", "operationsSummary": "Mostly RAN.",
                 "lastUpdated": "D2"}


def test_the_daily_change_summary_shows_only_netiq_counts():
    """NETIQ's dates, day-on-day changes and summary texts in this reply are fixed in its code: not shown."""
    page = _read(DAILY_SUMMARY, "AI_DAILY_NETWORK_CHANGE_SUMMARY")
    assert page.status == ReportStatus.SUCCESS and len(page.data) == 1
    columns = [c["dto_accessor"] for c in load_report_definition("AI_DAILY_NETWORK_CHANGE_SUMMARY")["columns"]]
    assert list(page.data[0]) == columns == ["totalChanges", "addedCount", "removedCount", "modifiedCount",
                                               "auditRaisedCount", "auditClearedCount"]
    assert page.data[0]["totalChanges"] == 120


@pytest.mark.anyio
async def test_the_daily_change_summary_answer_says_what_the_counts_cover():
    reply = await chat_service_without_model().process_chat(
        ChatRequest(query="Show the daily network change summary", session_id="s-daily"),
        UserContext(username="pan_india", permitted_circles=["*"]))
    assert reply.status == "SUCCESS" and reply.report_id == "AI_DAILY_NETWORK_CHANGE_SUMMARY"
    assert "executionDate" not in reply.table.rows[0]
    assert any("every change record" in note for note in reply.limitations)
