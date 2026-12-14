"""Six questions from the 14 Dec regression list that never reached their answer.

Five are questions about NETIQ itself (login trouble, why some circles are hidden, scheduling, a Hinglish meaning
question, a short "What is BCCH?"). They now go to the document search, with the AI model on or off. The sixth,
"which nodes have no name in bihar", is the "Nodes Missing Name" report; a clarifying question from the AI model no
longer blocks it when the rules find exactly that one report.
"""
from unittest import mock

import pytest

from app.orchestrator import chat_service
from scripts.eval_orchestrator import STAND_IN_DOC, _stand_in_answer, chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.intent import ExtractionSource, ExtractionStatus
from src.schemas.user import UserContext

USER = UserContext(username="reg_docs", permitted_circles=["*"])
DOC_QUESTIONS = [
    "I am unable to log in to NETIQ. Could you please help?",
    "Why can I only see some circles?",
    "Can I schedule the weekly audit report to be emailed to my team every Monday?",
    "Service stitching ka matlab kya hai",
    "What is BCCH?",
]


async def _ask(svc, q):
    with mock.patch.object(chat_service.default_knowledge_agent, "answer_question", _stand_in_answer), \
         mock.patch.object(chat_service, "_load_knowledge_docs", lambda query=None, top_k=5: [STAND_IN_DOC]):
        return await svc.process_chat(ChatRequest(query=q), USER)


@pytest.mark.anyio
@pytest.mark.parametrize("q", DOC_QUESTIONS)
async def test_questions_about_netiq_go_to_the_documents(q):
    reply = await _ask(chat_service_without_model(), q)
    assert reply.agent == "KNOWLEDGE_AGENT", (reply.agent, reply.answer)


@pytest.mark.anyio
@pytest.mark.parametrize("q", ["show me ghost nodes in bihar", "how many ghost nodes are there in bihar",
                               "what is the ghost node count in bihar"])
async def test_data_questions_still_go_to_netiq(q):
    reply = await _ask(chat_service_without_model(), q)
    assert reply.report_id == "RAN_GHOST_NODE", (q, reply.agent, reply.answer)


@pytest.mark.anyio
async def test_nodes_with_no_name_is_the_missing_name_report():
    reply = await _ask(chat_service_without_model(), "which nodes have no name in bihar")
    assert reply.report_id == "NH_NODES_MISSING_NAME" and reply.applied_filters.get("circle") == "BR"


@pytest.mark.anyio
async def test_a_model_clarifying_question_does_not_block_a_clear_report():
    svc = chat_service_without_model()
    real = svc.intent_service.understand

    async def model_asks_which_domain(*a, **kw):  # what the AI model did in the live check
        res = await real(*a, **kw)
        return res.model_copy(update={"extraction_status": ExtractionStatus.NEEDS_CLARIFICATION, "needs_clarification": True,
                                      "clarification_question": "Please specify the domain.",
                                      "extraction_source": ExtractionSource.LLM})
    svc.intent_service.understand = model_asks_which_domain
    reply = await _ask(svc, "which nodes have no name in bihar")
    assert reply.report_id == "NH_NODES_MISSING_NAME" and reply.status == "SUCCESS"
