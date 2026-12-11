"""A report whose own name has "vs" in it (MW - Planned vs Configured Summary) is a report, not a comparison.

The live end-to-end check (11 Dec) found that "planned vs configured summary" was refused as a comparison of two
things, because of the word "vs".
"""
import pytest

from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext


@pytest.mark.anyio
async def test_vs_in_a_report_name_runs_the_report():
    user = UserContext(username="vs_name", permitted_circles=["*"])
    reply = await chat_service_without_model().process_chat(
        ChatRequest(query="show planned vs configured summary in bihar", session_id="s-vs"), user)
    assert reply.status == "SUCCESS" and reply.report_id == "MW_PLANNED_VS_CONFIGURED_SUMMARY"
    assert reply.applied_filters.get("circle") == "BR"
