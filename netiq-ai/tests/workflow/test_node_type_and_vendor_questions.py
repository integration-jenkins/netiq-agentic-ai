"""Node-type and vendor questions. The intent step used to stop all of them as "filtering not built yet".

A node type has its own report (eNodeB, gNodeB, BTS, SRAN, ghost) that already tells NETIQ the type. A vendor is sent
only to reports where NETIQ applies it (`api.vendor_filter`, written by scripts.verify_live_apis). Elsewhere NETIQ would
send every vendor, so the user is told instead of getting all vendors as if they were the one asked for.
"""
import pytest

from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext

USER = UserContext(username="pan_india", permitted_circles=["*"])


async def _ask(question):
    return await chat_service_without_model().process_chat(ChatRequest(query=question, session_id="s-nv"), USER)


@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [
    ("Show eNodeB in BR circle", "RAN_ENODEB"),
    ("Show gNodeB list for Bihar", "RAN_GNODEB"),
    ("Show ghost nodes in BR", "RAN_GHOST_NODE"),
    ("Show BTS nodes in BR", "RAN_BTS"),
    ("Show SRAN nodes in BR", "RAN_SRAN"),
])
async def test_a_node_type_question_gets_its_own_report(question, report):
    reply = await _ask(question)
    assert reply.status == "SUCCESS" and reply.report_id == report
    assert "node_type" not in reply.applied_filters  # NETIQ gets the type from the report setup


@pytest.mark.anyio
async def test_a_vendor_goes_to_netiq_when_the_report_applies_it():
    reply = await _ask("Show Ericsson eNodeB in BR")
    assert reply.status == "SUCCESS" and reply.report_id == "RAN_ENODEB"
    assert reply.applied_filters.get("vendor") == "Ericsson"


@pytest.mark.anyio
@pytest.mark.parametrize("question, words", [
    ("Show MW nodes of Nokia in BR", "by vendor"),  # NETIQ ignores the vendor on this report
    ("Show Nokia and Ericsson eNodeB in BR", "one vendor at a time"),
])
async def test_a_vendor_netiq_cannot_apply_is_said_not_ignored(question, words):
    reply = await _ask(question)
    assert reply.status == "NO_MATCH" and words in reply.answer and reply.table is None
