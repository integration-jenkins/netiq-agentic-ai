"""Look-up reports (11 Dec): one record found by the site, node or link ID in the question.

The report says which ID it needs and where it goes (`api.id_param`: in the path or as a query parameter). The ID is
URL-encoded, so it can't change the path. A look-up sends no circle and NETIQ answers for any circle, so only a user
who may see every circle gets it. Without an ID the chatbot asks for one instead of calling NETIQ.
"""
import pytest

from app.llms.report_selector import default_report_selector
from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.allowed_api import AllowlistPolicy, SecurityViolationError
from src.adapters.netiq_http.client import report_path, report_request
from src.schemas.chat import ChatRequest
from src.schemas.reports import ReportQuery
from src.schemas.user import UserContext
from src.settings.loader import load_report_definition


def _q(report_id, **filters):
    return ReportQuery(report_id=report_id, filters=filters), load_report_definition(report_id)["api"]


def test_the_id_goes_in_the_path_or_as_the_apis_own_parameter():
    q, api = _q("SITE_TOPOLOGY", site_ids=["XYZ123"])
    assert report_path(q, api) == "/api/v1/stitching/site/XYZ123/topology"
    q, api = _q("NODE_DEPENDENT_SITES", node_ids=["NODE42"])
    params, body = report_request(q, api, None)
    assert params["nodeIdentifier"] == "NODE42" and "node_ids" not in params and body is None


def test_an_id_with_a_slash_cannot_change_the_path():
    q, api = _q("SITE_TOPOLOGY", site_ids=["../../api/refresh"])
    path = report_path(q, api)
    assert "/" not in path.split("/site/")[1].split("/topology")[0]  # encoded as %2F
    with pytest.raises(SecurityViolationError):
        AllowlistPolicy().evaluate("GET", path, mode="MOCK")


@pytest.mark.parametrize("question, report", [
    ("show topology of site XYZ123", "SITE_TOPOLOGY"),
    ("site map for site XYZ123", "SITE_MAP"),
    ("which sites depend on node NODE42", "NODE_DEPENDENT_SITES"),
    ("degradation trend for link LNK7", "MW_LINK_DEGRADATION_TREND"),
])
def test_questions_pick_the_lookups(question, report):
    assert default_report_selector.select_report(question).report_id == report


async def _ask(question, circles):
    return await chat_service_without_model().process_chat(
        ChatRequest(query=question, session_id=f"lk-{len(circles)}-{len(question)}"),
        UserContext(username="lookup", permitted_circles=circles))


@pytest.mark.anyio
async def test_a_user_with_every_circle_gets_the_lookup():
    reply = await _ask("show topology of site XYZ123", ["*"])
    assert (reply.status, reply.report_id, len(reply.table.rows)) == ("SUCCESS", "SITE_TOPOLOGY", 2)


@pytest.mark.anyio
async def test_a_user_with_some_circles_is_told_why_not():
    reply = await _ask("show topology of site XYZ123", ["BR"])
    assert reply.status != "SUCCESS" and "every circle" in reply.answer


@pytest.mark.anyio
async def test_no_id_asks_for_one():
    reply = await _ask("show site topology", ["*"])
    assert reply.status != "SUCCESS" and "site id" in reply.answer
