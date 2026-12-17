"""The NETIQ team's stitching questionnaire (17 Dec): no unrelated list for a question no report answers, NETIQ's own
report where one fits, and plain words instead of internal jargon."""
import itertools
from unittest import mock

import pytest

from app.llms.report_selector import default_report_selector
from app.orchestrator.entities import _LINK_ID_RE
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext

PAN = UserContext(username="tester", permitted_circles=["*"])
_ids = itertools.count()


async def _ask(question, expect_call=None):
    service = chat_service_without_model()
    http = service.retrieval.http_client
    side = None if expect_call else AssertionError("no NETIQ call expected")
    with mock.patch.object(http, "execute_report_query", wraps=http.execute_report_query if expect_call else None,
                           side_effect=side):
        return await service.process_chat(ChatRequest(query=question, session_id=f"s-stitch-{next(_ids)}"), PAN)


@pytest.mark.anyio
@pytest.mark.parametrize("question, says", [
    ("Which sites, hops or nodes match band 1800 and vendor Nokia in Bihar?", "filtering by band"),
    ("What frequencies, band, channel width and polarization are configured at both ends of hop BR-HOP-1001?", "can't"),
    ("How many RAN sites depend on hop BR-HOP-1001, and which are they?", "can't"),
    ("Which hops in Bihar can be upgraded to wider channel without a hardware change?", "upgrade checks"),
    ("Which sites have free slots or ports on the indoor or outdoor units to add a new hop?", "free slot and port checks"),
    ("Which hops in Bihar circle share the same or an adjacent channel , Frequency and polarization within 1 km radius ?",
     "nearby channel checks"),
    ("How many HOP's are identified as High- Low Violated Hop's in Bihar? Share list of HOP's with Correct Action.",
     "high-low frequency checks"),
    ("How many Hop's new addded in Bihar in last 15days? What is current NMS availbility status of them.", "last 15days"),
    ("Which New live HOPs RSL degrade >+-5dbm under 3 month ?", "RSL change checks"),
    ("Which sites in Bihar have 4G configured, and which do not?", "'with and without' lists"),
    ("Which sites, RAN nodes and cells depend on hop BR-HOP-1001, and is an alternate path mapped for them?", "can't"),
    ("Which hops or nodes in Bihar can be worked on without leaving any site without a mapped path?", "path checks"),
    ("Which hops or sites deployed since 1 Dec 2025 have incomplete inventory records?", "incomplete record checks"),
    ("Which services or circuits ride on hop BR-HOP-1001?", "can't"),
])
async def test_a_question_no_report_answers_gets_no_records(question, says):
    reply = await _ask(question)
    assert reply.status != "SUCCESS" and reply.table is None
    assert says in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", [
    "Which hops are unprotected (1+0) and carry more than 4 dependent sites?",
    "Which are HOP's where RSL degrade more than +-5dbm in last 3 days?",
    "Which are RAN Sites having cell count greater than 4 of single technology?",
])
async def test_a_comparison_we_cant_do_is_said_in_plain_words(question):
    reply = await _ask(question)
    assert reply.status == "NO_MATCH" and reply.table is None
    assert "WBS" not in reply.answer and "NLU" not in reply.answer and "operand" not in reply.answer
    assert "I understood the question, but I can't" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [
    ("How many Hop's are runing on low capacity w.r.t planned? What other deviation it have?", "MW_PLANNED_VS_CONFIGURED"),
    ("Showcase number of technology cells where no Erfcn is define.", "NH_CELLS_MISSING_EARFCN"),
])
async def test_netiq_s_own_report_answers(question, report):
    reply = await _ask(question, expect_call=True)
    assert reply.status == "SUCCESS" and reply.report_id == report


@pytest.mark.anyio
async def test_settings_mismatched_between_the_ends_asks_which_netiq_check():
    reply = await _ask("Which hops have mismatched settings between the A and Z ends (frequency pair, channel width, "
                       "polarization, ACM, ATPC or protection mode)?")
    assert reply.status == "AMBIGUOUS"
    for name in ("Non-Matched Frequency Hop", "Non-Matched Hop Type", "Non-Matched Channel Bandwidth Hop"):
        assert name in reply.answer


def test_one_mismatch_kind_between_the_ends_is_that_report():
    sel = default_report_selector.select_report("frequency mismatch between the A and Z ends in Bihar")
    assert (sel.status, sel.report_id) == ("MATCH", "MW_NON_MATCHED_FREQUENCY")


@pytest.mark.parametrize("text, found", [
    ("depend on hop BR-HOP-1001", ["BR-HOP-1001"]),
    ("link id L-2201 in Bihar", ["L-2201"]),
    ("unprotected hop 1+0 links", []),  # a hop type, not an ID
    ("hop type 1+0", []),
])
def test_a_hop_id_is_read_as_a_link_id(text, found):
    assert [m.group(1) for m in _LINK_ID_RE.finditer(text)] == found


@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [
    ("show MW capacity hops in Bihar", "MW_CAPACITY_HOP"),
    ("cells missing earfcn in Bihar", "NH_CELLS_MISSING_EARFCN"),
])
async def test_plain_report_questions_still_get_their_report(question, report):
    reply = await _ask(question, expect_call=True)
    assert reply.status == "SUCCESS" and reply.report_id == report
