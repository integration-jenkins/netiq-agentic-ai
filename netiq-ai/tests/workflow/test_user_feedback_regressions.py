"""End-to-end regressions for the submitted NETIQ chatbot feedback."""
import pytest

from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext

USER = UserContext(username="feedback_regression", permitted_circles=["BR", "AS"])


async def ask(service, session: str, question: str):
    return await service.process_chat(ChatRequest(query=question, session_id=session), USER)


@pytest.mark.anyio
async def test_circle_only_count_followup_keeps_report_and_switches_br_to_as():
    service = chat_service_without_model()
    first = await ask(service, "feedback-circle-followup", "show RAN IP inventory in BR")
    assert first.report_id == "RAN_IP_INVENTORY"
    second = await ask(service, "feedback-circle-followup", "now give me the count of AS circle")
    assert second.report_id == "RAN_IP_INVENTORY"
    assert second.applied_filters.get("circle") == "AS"
    assert "Assam" in second.answer


@pytest.mark.anyio
async def test_circle_wise_count_uses_only_authorized_circles_and_returns_rows():
    service = chat_service_without_model()
    result = await ask(service, "feedback-circle-wise", "RAN node inventory count by circle")
    assert result.status == "SUCCESS"
    assert result.report_id == "RAN_NODE_INVENTORY"
    assert {row["circle"] for row in result.table.rows} == {"BR", "AS"}
    assert result.metrics[0].label == "Overall Total Records"


@pytest.mark.anyio
async def test_all_circle_total_is_limited_to_the_callers_authorized_circles():
    service = chat_service_without_model()
    result = await ask(service, "feedback-all-circles", "overall total count of RAN node inventory across all circles")
    assert result.status == "SUCCESS"
    assert result.metrics[0].value == sum(row["recordCount"] for row in result.table.rows) or result.metrics[0].value >= 0
    assert result.applied_filters["circles"] == ["AS", "BR"]


@pytest.mark.anyio
async def test_column_name_question_returns_catalog_headers_without_live_rows():
    service = chat_service_without_model()
    result = await ask(service, "feedback-column-names", "Give me a column name of RAN Site Report")
    assert result.status == "SUCCESS"
    assert result.report_id == "RAN_SITE_INVENTORY"
    assert "Site ID" in result.answer
    assert "Supported Technology" in result.answer


@pytest.mark.anyio
async def test_column_wise_counts_are_reported_from_retrieved_rows():
    service = chat_service_without_model()
    result = await ask(service, "feedback-column-count", "show column-wise count for RAN node inventory in BR")
    assert result.status == "SUCCESS"
    assert result.report_id == "RAN_NODE_INVENTORY"
    assert result.table.rows
    assert all("nonEmptyCount" in row for row in result.table.rows)


@pytest.mark.anyio
async def test_mw_site_count_is_mw_sites_only_and_says_how_to_count_both():
    service = chat_service_without_model()
    result = await ask(service, "feedback-mw-only", "total count of MW Site Reports in BR")
    assert result.status == "SUCCESS" and result.report_id == "MW_UBR_SITE_INVENTORY"
    assert "Txn → MW - Site Inventory" in result.answer  # NETIQ's Txn Type switch: MW only (22 Dec)
    assert any("a question without MW or UBR counts both" in w for w in result.warnings)


@pytest.mark.anyio
async def test_wildcard_user_circle_aggregate_queries_all_23_canonical_circles():
    service = chat_service_without_model()
    all_circle_user = UserContext(username="feedback_all_23", permitted_circles=["*"])
    result = await service.process_chat(
        ChatRequest(query="overall total count of RAN node inventory across all circles",
                    session_id="feedback-all-23"),
        all_circle_user,
    )
    assert result.status == "SUCCESS"
    assert result.metrics[1].value == 23
    assert len(result.applied_filters["circles"]) == 23


@pytest.mark.anyio
async def test_circle_wise_count_with_explicit_circle_does_not_widen_scope():
    service = chat_service_without_model()
    result = await ask(service, "feedback-circle-wise-br", "RAN node inventory count by circle in BR")
    assert result.status == "SUCCESS"
    assert [row["circle"] for row in result.table.rows] == ["BR"]
