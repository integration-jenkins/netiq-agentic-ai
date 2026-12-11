"""API first, also when the AI model gives no route (Khushi's routing doc, row 3.5).

The intent step leaves some plain report questions to the AI model ("4g cells bihar", "mw nodes punjab"). When the
model is off, busy or times out, as on the server without a graphics card, these used to get "I could not reliably
understand your request". Now the rules decide: if exactly one report fits and the question asks for records, it takes
the API route, with every usual check (circle, vendor, business words, filters not built yet). Meaning questions and
questions no single report fits keep their old answers. "Download X" for new data now runs that report, and the answer
has the Excel button, instead of "pending".
"""
import pytest

from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext

USER = UserContext(username="api_first", permitted_circles=["*"])


async def _ask(question: str, session: str = "s-api-first", service=None):
    service = service or chat_service_without_model()  # no AI model: the intent step can't label these
    return await service.process_chat(ChatRequest(query=question, session_id=session), USER)


@pytest.mark.anyio
@pytest.mark.parametrize("question, report, circle", [
    ("4g cells bihar", "RAN_CELL_4G", "BR"),
    ("mw nodes punjab", "MW_UBR_NODE_INVENTORY", "PB"),
    ("ghost nodes delhi", "RAN_GHOST_NODE", "DL"),
])
async def test_a_report_question_gets_its_report_without_the_ai_model(question, report, circle):
    reply = await _ask(question)
    assert reply.agent != "NLU_PIPELINE" and reply.status in ("SUCCESS", "EMPTY")
    assert reply.report_id == report and reply.applied_filters.get("circle") == circle


@pytest.mark.anyio
async def test_what_the_rules_found_is_kept_so_a_vendor_is_not_dropped():
    reply = await _ask("nokia enodeb bihar")  # NETIQ filters eNodeBs by vendor
    assert reply.report_id == "RAN_ENODEB" and reply.applied_filters == {"circle": "BR", "vendor": "Nokia"}
    reply = await _ask("Bihar mein Nokia ke 4G cells dikhao")  # it can't for 4G cells: say so, never show all vendors
    assert reply.status == "NO_MATCH" and reply.table is None and "Nokia" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", [
    "Why do ghost nodes appear in Delhi?",
    "Describe gNodeB inventory",
    "how are ghost nodes found in delhi",
    "Tell me about MW capacity hops",       # no circle, no "show", no record ID: not asking for records
    "ghost node detection logic",
    "Ghost nodes kya hote hai",
    "Show ARPU churn risk across circles.",  # no single report fits
])
async def test_meaning_questions_and_no_single_report_are_not_sent_to_a_report(question):
    reply = await _ask(question)
    assert reply.report_id is None and reply.table is None


@pytest.mark.anyio
async def test_download_for_new_data_runs_that_report_and_offers_excel_not_the_old_result():
    service = chat_service_without_model()
    earlier = await _ask("Show 4G cell inventory for Delhi", "s-export-new", service)
    reply = await _ask("Download Nokia eNodeB in Punjab", "s-export-new", service)
    assert reply.report_id == "RAN_ENODEB" and reply.applied_filters == {"circle": "PB", "vendor": "Nokia"}
    assert reply.result_id and reply.result_id != earlier.result_id and reply.export.available


@pytest.mark.anyio
async def test_an_excel_request_no_single_report_fits_says_so_and_is_not_sent_to_the_documents():
    reply = await _ask("can I get the UP East inventory report in excel?")
    assert reply.agent != "KNOWLEDGE_AGENT" and reply.status == "NO_MATCH" and reply.table is None
    assert "couldn't find a NETIQ report" in reply.answer
