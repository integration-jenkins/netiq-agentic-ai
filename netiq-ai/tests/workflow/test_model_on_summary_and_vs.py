"""With the AI model on (14 Dec live check), two kinds of questions failed that work with it off:

- "gps imputation summary for bihar": the model marks SUMMARY, a calculation the chatbot can't do yet, so the question
  was refused, though NETIQ has the summary ready-made ("AI - RAN GPS Imputation Summary").
- "planned vs configured summary": the model marks COMPARE, so the chat asked for "both comparison operands".

The tests copy what the model did: they add that operation to the rule-based result.
"""
import pytest

from app.llms.report_selector import names_summary_report, vs_in_report_name
from app.orchestrator.intent_understanding import _validate_post_merge_completeness
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.intent import ExtractedEntities, IntentCategory, RequestedOperation
from src.schemas.user import UserContext

USER = UserContext(username="model_on", permitted_circles=["*"])


def test_the_two_checks():
    assert names_summary_report("gps imputation summary for bihar")
    assert not names_summary_report("show ghost nodes in bihar")
    assert vs_in_report_name("show planned vs configured summary in bihar")
    assert not vs_in_report_name("compare ghost nodes bihar vs delhi")


def test_vs_in_a_report_name_needs_no_second_operand():
    def asks_for_operands(q):
        ok, ask = _validate_post_merge_completeness(q, intent=IntentCategory.REPORT, operations=[RequestedOperation.COMPARE],
                                                    entities=ExtractedEntities(), sub_requests=[], unresolved=[])
        return "comparison operands" in (ask or "")
    assert not asks_for_operands("show planned vs configured summary in bihar")
    assert asks_for_operands("compare ghost nodes")  # a real comparison still needs both sides


async def _ask_as_the_model_would(q, op, session):
    svc = chat_service_without_model()
    real = svc.intent_service.understand

    async def with_model_op(*a, **kw):
        res = await real(*a, **kw)
        return res.model_copy(update={"operations": [*res.operations, op]})
    svc.intent_service.understand = with_model_op
    return await svc.process_chat(ChatRequest(query=q, session_id=session), USER)


@pytest.mark.anyio
@pytest.mark.parametrize("q,report", [
    ("gps imputation summary for bihar", "AI_RAN_GPS_IMPUTATION_SUMMARY"),
    ("daily network change summary for bihar", "AI_DAILY_NETWORK_CHANGE_SUMMARY"),
])
async def test_a_summary_report_runs_when_the_model_says_summary(q, report):
    reply = await _ask_as_the_model_would(q, RequestedOperation.SUMMARY, f"s-mo-{report}")
    assert reply.status == "SUCCESS" and reply.report_id == report


@pytest.mark.anyio
async def test_vs_report_runs_when_the_model_says_compare():
    reply = await _ask_as_the_model_would("show planned vs configured summary in bihar", RequestedOperation.COMPARE, "s-mo-vs")
    assert reply.status == "SUCCESS" and reply.report_id == "MW_PLANNED_VS_CONFIGURED_SUMMARY"
