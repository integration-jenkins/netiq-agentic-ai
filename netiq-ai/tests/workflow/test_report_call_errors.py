"""Report call failures become plain answers, not crashes (design doc: Routing, API Tools and Sync, section 5.4)."""
import logging
from unittest import mock

import pytest

from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.allowed_api import SecurityViolationError, UnverifiedContractError
from src.adapters.netiq_http.client import (
    BackendTimeoutError, BackendUnavailableError, CircleRequiredError, NetIQClientError,
)
from src.adapters.netiq_http.response_adapters import MalformedResponseError, NetiqReportError
from src.schemas.chat import ChatRequest
from src.schemas.reports import ReportStatus
from src.schemas.user import UserContext
from src.security.circle_access import UnauthorizedCircleError
from src.tools.data_extraction.retrieval import ContradictoryPaginationError

QUESTION = "Show 4G cells in DL circle"
SECRET = "NETIQ reply body with internal details"  # raw error text must never reach the user
USER = UserContext(username="tester", permitted_circles=["*"])


async def _ask(service, question=QUESTION):
    return await service.process_chat(ChatRequest(query=question, session_id="s-err"), USER)


def _client_raises(service, err):
    async def fail(*a, **k):
        raise err
    return mock.patch.object(service.retrieval.http_client, "execute_report_query", fail)


@pytest.mark.anyio
@pytest.mark.parametrize("err, code, words", [
    (BackendUnavailableError(f"HTTP 503: {SECRET}"), "BACKEND_UNAVAILABLE", "not responding"),
    (BackendTimeoutError(f"timeout: {SECRET}"), "BACKEND_TIMEOUT", "did not answer in time"),
    (UnverifiedContractError(SECRET), "UNVERIFIED_CONTRACT", "for your circles yet"),
    (SecurityViolationError(SECRET), "SECURITY_VIOLATION", "security rule blocked"),
    (MalformedResponseError(SECRET), "MALFORMED_RESPONSE", "could not read"),
    (NetiqReportError(f"ORA-01013: {SECRET}"), "BACKEND_UNAVAILABLE", "NETIQ could not produce"),
    (ContradictoryPaginationError(SECRET), "CONTRADICTORY_PAGINATION", "could not read"),
    (CircleRequiredError(SECRET), "INVALID_QUERY", "Which circle do you want"),
    (NetIQClientError(f"HTTP 400: {SECRET}"), "UNSUPPORTED_OPERATION", "report call failed"),
])
async def test_report_call_error_becomes_a_plain_error_answer(err, code, words):
    service = chat_service_without_model()
    with _client_raises(service, err):
        reply = await _ask(service)
    assert reply.status == "ERROR"
    assert reply.intent == "REPORT"  # no quiet switch to SQL or documents
    assert reply.errors[0].code.value == code
    assert words in reply.answer and "RAN - Cell 4G" in reply.answer
    assert reply.request_id in reply.answer  # the reference to find it in the logs
    assert SECRET not in reply.answer and SECRET not in reply.errors[0].message


@pytest.mark.anyio
async def test_security_block_is_audit_logged(caplog):
    service = chat_service_without_model()
    with _client_raises(service, SecurityViolationError(SECRET)), caplog.at_level(logging.WARNING, "netiq.audit"):
        await _ask(service)
    assert any(r.name == "netiq.audit" and r.getMessage() == "report_call_blocked" for r in caplog.records)


@pytest.mark.anyio
async def test_circle_not_allowed_is_still_access_denied():
    service = chat_service_without_model()
    with _client_raises(service, UnauthorizedCircleError("no access")), pytest.raises(UnauthorizedCircleError):
        await _ask(service)


@pytest.mark.anyio
async def test_comparison_error_becomes_a_plain_error_answer():
    service = chat_service_without_model()
    with _client_raises(service, BackendUnavailableError(SECRET)):
        reply = await _ask(service, "Compare 4G cells between DL and MH")
    assert reply.status == "ERROR" and reply.intent == "COMPARISON"
    assert "not responding" in reply.answer and SECRET not in reply.answer


def _client_changes_page(service, **changes):
    client = service.retrieval.http_client
    real = client.execute_report_query

    async def changed(*a, **k):
        page = await real(*a, **k)
        return page.model_copy(update=changes)
    return mock.patch.object(client, "execute_report_query", changed)


@pytest.mark.anyio
async def test_no_data_found_is_an_empty_answer_not_an_error():
    service = chat_service_without_model()
    real = await _ask(service)
    empty = real.pagination.model_copy(update={"returnedRecords": 0, "totalRecords": 0, "hasNext": False})
    with _client_changes_page(service, data=[], pagination=empty, status=ReportStatus.EMPTY):
        reply = await _ask(service)
    assert reply.status == "EMPTY" and not reply.errors and "no records" in reply.answer.lower()


@pytest.mark.anyio
async def test_capped_result_is_partial_with_an_export_tip():
    service = chat_service_without_model()
    with _client_changes_page(service, status=ReportStatus.PARTIAL):
        reply = await _ask(service)
    assert reply.status == "PARTIAL"
    assert any("Export" in w for w in reply.warnings)


@pytest.mark.anyio
async def test_user_with_several_circles_gets_their_own_circles_never_every_circle():
    """Real path, no stand-in client: with no circle NETIQ would send all circles (its APIs need no login), so each of
    the user's circles is asked on its own and the answers are joined (22 Dec: no more "Which circle?")."""
    service = chat_service_without_model()
    user = UserContext(username="analyst", permitted_circles=["DL", "MH"])
    http = service.retrieval.http_client
    with mock.patch.object(http, "execute_report_query", wraps=http.execute_report_query) as call:
        reply = await service.process_chat(ChatRequest(query="Show 4G cells", session_id="s-circle"), user)
    assert reply.status == "SUCCESS" and "in your circles (Delhi, Maharashtra)" in reply.answer
    assert [(c.kwargs.get("query") or c.args[0]).circle for c in call.call_args_list] == ["DL", "MH"]
    named = await service.process_chat(ChatRequest(query="Show 4G cells in DL circle", session_id="s-circle2"), user)
    assert named.status == "SUCCESS" and named.applied_filters.get("circle") == "DL"


@pytest.mark.anyio
@pytest.mark.parametrize("answer", ["DL", "Delhi", "in DL"])
async def test_a_short_circle_answer_after_the_joined_answer_narrows_to_that_circle(answer):
    service = chat_service_without_model()
    user = UserContext(username="analyst", permitted_circles=["DL", "MH"])
    asked = await service.process_chat(ChatRequest(query="Show 4G cells", session_id=f"s-reply-{answer}"), user)
    assert "in your circles (Delhi, Maharashtra)" in asked.answer
    reply = await service.process_chat(ChatRequest(query=answer, session_id=f"s-reply-{answer}"), user)
    assert reply.status == "SUCCESS" and reply.applied_filters.get("circle") == "DL"
    assert reply.report_id == asked.report_id
