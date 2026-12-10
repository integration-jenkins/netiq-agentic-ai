"""The chat checks a plan before calling NETIQ, and calls exactly what was checked."""
from unittest import mock

import pytest

from scripts.eval_orchestrator import chat_service_without_model
from app.orchestrator.planner import PlanValidationError, default_orchestration_planner
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext

USER = UserContext(username="tester", permitted_circles=["*"])


def _record_calls(service):
    """Let NETIQ (MOCK) answer, and keep every ReportQuery sent."""
    client = service.retrieval.http_client
    real, sent = client.execute_report_query, []

    async def record(query, *a, **k):
        sent.append(query)
        return await real(query, *a, **k)
    return mock.patch.object(client, "execute_report_query", record), sent


async def _ask(service, question, **request):
    return await service.process_chat(ChatRequest(query=question, session_id="s-plan", **request), USER)


@pytest.mark.anyio
async def test_only_supported_filters_are_sent_and_the_rest_are_named():
    service = chat_service_without_model()
    patch, sent = _record_calls(service)
    with patch:
        reply = await _ask(service, "Show 4G cells in DL circle", filters={"vendor": "Nokia", "status": "DOWN"})
    # technology 4G comes from the question (intent step); vendor from the request; 'status' is not supported
    assert sent[0].filters == {"technology": "4G", "vendor": "Nokia", "circle": "DL"}
    assert reply.applied_filters == {"technology": "4G", "vendor": "Nokia", "circle": "DL"}
    assert any("'status'" in w for w in reply.warnings)


@pytest.mark.anyio
async def test_page_and_size_are_clamped():
    service = chat_service_without_model()
    patch, sent = _record_calls(service)
    with patch:
        reply = await _ask(service, "Show 4G cells in DL circle", pagination={"page": -1, "size": 5000})
    assert (sent[0].page, sent[0].size) == (0, 500)
    assert (reply.table.pagination.page, reply.table.pagination.size) == (0, 500)


@pytest.mark.anyio
async def test_rejected_plan_is_a_plain_error_and_nothing_is_called():
    service = chat_service_without_model()
    patch, sent = _record_calls(service)
    with patch, mock.patch.object(default_orchestration_planner, "validate_plan",
                                  side_effect=PlanValidationError("internal detail")):
        reply = await _ask(service, "Show 4G cells in DL circle")
    assert not sent
    assert reply.status == "ERROR" and reply.errors[0].code.value == "INVALID_QUERY"
    assert "internal detail" not in reply.answer and reply.request_id in reply.answer


@pytest.mark.anyio
async def test_comparison_is_one_checked_step_per_circle():
    service = chat_service_without_model()
    patch, sent = _record_calls(service)
    real_validate = default_orchestration_planner.validate_plan
    with patch, mock.patch.object(default_orchestration_planner, "validate_plan", side_effect=real_validate) as validate:
        reply = await _ask(service, "Compare 4G cells between DL and MH")
    plan = validate.call_args.args[0]
    assert [(s.tool, s.report_id, s.parameters["circle"]) for s in plan.steps] == [
        ("report_retrieval", "RAN_CELL_4G", "DL"), ("report_retrieval", "RAN_CELL_4G", "MH")]
    assert [q.circle for q in sent] == ["DL", "MH"]
    assert reply.intent == "COMPARISON" and reply.status == "SUCCESS"
