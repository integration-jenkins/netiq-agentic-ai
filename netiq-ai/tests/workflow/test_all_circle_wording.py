"""'Total count of Cabinet report for All circle' after a question about Assam answered for Assam (23 Dec server): only
"all circles" (plural) was read as every circle, so the last circle was kept. A login with some circles gets all of its
own circles together, as when it names none."""
import itertools
from unittest import mock

import pytest

from app.orchestrator.entities import extract_entities_deterministic
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.intent import RequestedCircleScope
from src.schemas.user import UserContext

PAN = UserContext(username="all-circle", permitted_circles=["*"])
TWO = UserContext(username="all-circle-two", permitted_circles=["BR", "GJ"])
_ids = itertools.count()


async def _chat(*questions, user=PAN):
    service, sid = chat_service_without_model(), f"s-allc-{next(_ids)}"
    http = service.retrieval.http_client
    with mock.patch.object(http, "execute_report_query", wraps=http.execute_report_query) as call:
        replies = [await service.process_chat(ChatRequest(query=q, session_id=sid), user) for q in questions]
    return replies, [c.kwargs.get("query") or c.args[0] for c in call.call_args_list]


@pytest.mark.parametrize("question", [
    "Total count of Cabinet report for All circle", "show ghost nodes for all circle", "cabinet report for all circles",
    "cabinet report for all the circles", "ghost nodes in every circle", "sabhi circles ka cabinet count",
    "saare circle ke ghost nodes",
])
def test_every_wording_of_all_circles_is_read_as_all(question):
    assert extract_entities_deterministic(question).entities.requested_circle_scope == RequestedCircleScope.ALL


@pytest.mark.anyio
@pytest.mark.parametrize("second", ["Total count of Cabinet report for All circle", "cabinet count for all the circles"])
async def test_all_circle_after_assam_is_not_assam(second):
    (first, reply), sent = await _chat("5G Cell report total count of AS circle", second)
    assert "in Assam" in first.answer
    assert (reply.status, reply.report_id) == ("SUCCESS", "RAN_CABINET_HARDWARE")
    assert sent[-1].circle is None and "Assam" not in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("second", ["show ghost nodes for all circle", "show ghost nodes for all circles"])
async def test_a_login_with_some_circles_gets_all_of_its_circles(second):
    (_, reply), sent = await _chat("show ghost nodes in Bihar", second, user=TWO)
    assert (reply.status, reply.report_id) == ("SUCCESS", "RAN_GHOST_NODE")
    assert "your circles (Bihar, Gujarat)" in reply.answer
    assert sorted(q.circle for q in sent[1:]) == ["BR", "GJ"]
