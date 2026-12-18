"""18 Dec server testing (the AI model timed out at 15 s, so the rules answered):
- any question the rules could not place got "I could not reliably understand" (75 of 730 test-bank questions):
  now a question that asks for no records goes to the documents ("netiq mein login nahi ho raha"), a data question
  gets the plain "no NETIQ report" answer;
- stitching was "setup not finished": the stitching report now sends NETIQ's own request (status, technology, one
  site) and status questions use NETIQ's stitching summary;
- "baseline not match" showed every baseline record: NETIQ's Deviated Cells view now;
- "if link WB0011-WB0020 fails, which sites are hit?" showed site inventory: a plain answer now;
- "latest RAN audit result" asked which of 3 audits: NETIQ's RAN audit insights now;
- "clear the stitching cache" / "refresh the dashboard" are refused as changes (NETIQ is read-only).
"""
import pytest

from app.llms.report_selector import ReportSelector
from app.orchestrator.planner import unavailable_reason
from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.client import report_request
from src.schemas.chat import ChatRequest
from src.schemas.reports import ReportQuery
from src.schemas.user import UserContext

PAN = UserContext(username="srv18", permitted_circles=["*"])
STITCH = "STITCHING_END_TO_END_SERVICE_REPORT"


async def _chat(question, session="s18"):
    return await chat_service_without_model().process_chat(ChatRequest(query=question, session_id=session), PAN)


@pytest.mark.parametrize("question, report_id", [
    ("stitching status HR", "STITCHING_SUMMARY"), ("Haryana ka stitching kitna complete hua", "STITCHING_SUMMARY"),
    ("HR stiching status?", "STITCHING_SUMMARY"), ("is stitching done for haryana yet?", "STITCHING_SUMMARY"),
    ("which sites in bihar are still unstitched?", STITCH), ("Bihar me kaunse sites stitch nahi hue", STITCH),
    ("Please list the sites that are not stitched to any transport path in Bihar.", STITCH),
    ("punjab cell baseline not match list", "AI_BASELINE_DEVIATED"), ("baseline mismatch PB", "AI_BASELINE_DEVIATED"),
    ("show me cells that don't match baseline in punjab", "AI_BASELINE_DEVIATED"),
    ("Show the AI baseline audit for Bihar circle", "AI_BASELINE_AUDIT"),  # the audit itself: every record
    ("Gujarat RAN ka latest audit result batao", "RAN_AUDIT_INSIGHTS"),
])
def test_the_picker_finds_the_report_netiq_answers_with(question, report_id):
    sel = ReportSelector().select_report(question)
    assert (sel.status, sel.report_id) == ("MATCH", report_id)


@pytest.mark.parametrize("question", ["Why did stitching fail for service ID S123?", "What does Stitch % mean?",
                                      "How does NETIQ calculate the stitch percentage?"])
def test_why_and_meaning_questions_are_not_taken_as_a_stitching_status(question):
    assert ReportSelector().select_report(question).report_id != "STITCHING_SUMMARY"


def test_the_stitching_report_is_switched_on():
    assert unavailable_reason(STITCH) is None


def test_the_stitching_request_sends_netiqs_own_filters():
    api = {"method": "POST", "body_style": "stitching"}
    q = ReportQuery(report_id=STITCH, page=0, size=50,
                    filters={"technology": ["5G"], "site_ids": "BR0456", "stitchingStatus": "UNRESOLVED"})
    assert report_request(q, api, "BR") == (None, {"circles": ["BR"], "page": 0, "size": 50,
                                                   "stitchingStatus": "UNRESOLVED", "technology": "5G",
                                                   "siteSearch": "BR0456"})
    plain = ReportQuery(report_id=STITCH, page=0, size=50, filters={"vendor": "NOKIA"})
    assert report_request(plain, api, None) == (None, {"circles": [], "page": 0, "size": 50})  # NETIQ's defaults


@pytest.mark.anyio
async def test_unstitched_sites_use_netiqs_unresolved_status_and_say_so():
    reply = await _chat("which sites in bihar are still unstitched?")
    assert reply.report_id == STITCH and reply.applied_filters["stitchingStatus"] == "UNRESOLVED"
    assert "where Status is Unresolved" in reply.answer


@pytest.mark.anyio
async def test_one_site_id_goes_to_the_stitching_site_search():
    reply = await _chat("E2E path BR0456")
    assert reply.report_id == STITCH and reply.applied_filters["site_ids"] == "BR0456"
    assert "for site BR0456" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", [
    "If the microwave link between WB0011 and WB0020 fails, which sites will be impacted?",
    "if WB0011 WB0020 lnk dwn impact?", "WB0011-WB0020 link down hua to kaunse sites affect honge",
])
async def test_a_failure_impact_question_gets_a_plain_answer_not_a_random_report(question):
    reply = await _chat(question)
    assert reply.status == "NO_MATCH" and reply.report_id is None and "impact view" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["which sites are down in Bihar", "show the impact of nothing"])
async def test_impact_or_down_alone_is_not_an_impact_question(question):
    assert "impact view" not in (await _chat(question)).answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["netiw mein login nhi ho rha", "netiq mein login nahi ho raha",
                                      "How do I scope a report to my circle?"])
async def test_no_model_and_no_records_asked_goes_to_the_documents(question):
    reply = await _chat(question)
    assert reply.agent == "KNOWLEDGE_AGENT" and reply.status != "ERROR"


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["KA4455 audit fail why reason", "anything unusual in assam RAN this week?",
                                      "Give me a management summary.", "AP2233 scft done or not"])
async def test_no_model_and_no_report_is_never_a_dead_end(question):
    reply = await _chat(question)
    assert "reliably understand" not in reply.answer and reply.status != "ERROR"


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["Clear the stitching cache", "stitching cache clear kar do",
                                      "pls refresh the dashbord data", "Rebuild the inventory views and dashboard counts"])
async def test_asking_netiq_to_change_something_is_refused_as_read_only(question):
    reply = await _chat(question)
    assert reply.status == "NO_MATCH" and "read-only" in reply.answer


@pytest.mark.anyio
async def test_one_record_reads_as_one_record():
    reply = await _chat("Haryana ka stitching kitna complete hua")
    assert reply.report_id == "STITCHING_SUMMARY" and "1 records" not in reply.answer


# A stitching question with a condition NETIQ's stitching filter can't apply gets a plain answer, never rows that
# ignore the condition; the conditions it can apply (status, plane, technology, one site, confidence) go to NETIQ.
@pytest.mark.anyio
@pytest.mark.parametrize("question", [
    "Show BR 5G sites where N3 endpoint is missing in stitching", "Show BR 5G stitching issues.",
    "Ignore those suggestions. Check all sites where stitching VLAN differs from RAW VLAN.",
    "stitching paths where vlan is 100",
])
async def test_a_stitching_condition_netiq_cannot_apply_gets_a_plain_answer(question):
    reply = await _chat(question)
    assert reply.status == "NO_MATCH" and reply.table is None and "can't apply that condition" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question, sent, said", [
    ("Show the 4G user-plane path", {"technology": "4G", "planeType": "UPLANE"}, "(user plane)"),
    ("5G control plane paths in Bihar", {"planeType": "CPLANE", "circle": "BR"}, "(control plane)"),
    ("sites without stitching in Bihar", {"stitchingStatus": "UNRESOLVED"}, "where Status is Unresolved"),
    ("stitching report where status is unresolved for Bihar", {"stitchingStatus": "UNRESOLVED"}, "Unresolved"),
    ("stitching report where site id is BR0456", {"site_ids": "BR0456"}, "for site BR0456"),
    ("Stitching paths with confidence < 80%", {"maxConfidenceScore": 79}, "Confidence 79 or less"),
    ("stitching paths with confidence at least 90", {"minConfidenceScore": 90}, "Confidence 90 or more"),
    ("stitching errors in BR", {"stitchingStatus": "ERROR"}, "Status is Error"),
])
async def test_stitching_conditions_netiq_applies_go_to_netiq(question, sent, said):
    reply = await _chat(question)
    assert reply.report_id == STITCH and reply.status == "SUCCESS"
    assert {k: reply.applied_filters.get(k) for k in sent} == sent and said in reply.answer


def test_a_confidence_of_zero_is_still_sent():
    q = ReportQuery(report_id=STITCH, page=0, size=50, filters={"maxConfidenceScore": 0})
    assert report_request(q, {"method": "POST", "body_style": "stitching"}, None)[1]["maxConfidenceScore"] == 0


@pytest.mark.anyio
async def test_the_ran_duplicate_confidence_score_is_still_refused():
    assert "Confidence score" in (await _chat("RAN duplicate confidence score")).answer


# "how many records are there in FTTH report": several FTTH reports fit, so ask which one, never refuse the count
@pytest.mark.parametrize("question, names", [
    ("how many records are there in FTTH report", "FTTH - Node Inventory"),
    ("count of records in wireline report", "Wireline - Node Inventory"),
    ("how many records in FTTH report for Bihar", "FTTH - Port Inventory"),
    ("how many cells in Bihar", "RAN - Cell 5G"),
])
@pytest.mark.anyio
async def test_a_count_that_fits_several_reports_asks_which_one(question, names):
    reply = await _chat(question, session=f"cnt-{question}")
    assert reply.status == "AMBIGUOUS" and names in reply.answer and "can't do counts" not in reply.answer


@pytest.mark.anyio
async def test_the_picked_report_answers_the_count():
    svc, user = chat_service_without_model(), UserContext(username="cnt2", permitted_circles=["*"])
    await svc.process_chat(ChatRequest(query="how many cells in Bihar", session_id="cnt2"), user)
    reply = await svc.process_chat(ChatRequest(query="4G", session_id="cnt2"), user)
    assert reply.report_id == "RAN_CELL_4G" and reply.applied_filters.get("circle") == "BR"
    assert reply.answer.startswith("There are ")


@pytest.mark.parametrize("question", ["how many nodes across RAN and MW in Bihar", "total nodes in RAN and MW for Bihar"])
@pytest.mark.anyio
async def test_ran_and_mw_both_named_counts_both(question):
    reply = await _chat(question, session=f"both-{question}")
    assert "RAN - Node Inventory" in reply.answer and "MW / UBR - Node Inventory" in reply.answer and "Total:" in reply.answer


def test_naming_only_ran_still_picks_ran():
    assert ReportSelector().select_report("show RAN nodes in Bihar").report_id == "RAN_NODE_INVENTORY"
