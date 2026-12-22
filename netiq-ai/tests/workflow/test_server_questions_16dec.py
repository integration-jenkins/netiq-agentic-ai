"""16 Dec server testing: "are there any sites without GPS?" got the model's either/or question, and "yes" to it got
the greeting; a summary of zeros was shown with no word that NETIQ had nothing.
"""
import pytest

from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.intent import CANONICAL_GEOGRAPHIC_CIRCLES, ExtractionSource, ExtractionStatus, IntentCategory
from src.schemas.user import UserContext

USER = UserContext(username="srv16", permitted_circles=["BR"])
EITHER_OR = "Do you mean sites without GPS coordinates or sites with GPS accuracy below a specific threshold?"


def _model_asks(service, question, asked=EITHER_OR):
    """The model on the server asked its own question instead of picking the report."""
    real = service.intent_service.understand

    async def model_clarifies(q, **kw):
        res = await real(q, **kw)
        if q != question:
            return res
        return res.model_copy(update={
            "extraction_status": ExtractionStatus.NEEDS_CLARIFICATION, "extraction_source": ExtractionSource.LLM,
            "needs_clarification": True, "clarification_question": asked, "intent": IntentCategory.REPORT})
    service.intent_service.understand = model_clarifies


async def _chat(service, question, session):
    return await service.process_chat(ChatRequest(query=question, session_id=session), USER)


@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [
    ("are there any sites without GPS?", "DASH_SITES_NO_GPS"),
    ("are there any ghost nodes?", "RAN_GHOST_NODE"),
    ("is there any duplicate ip?", "AUDIT_DUPLICATE_IP"),
    ("do we have any sites without gps", "DASH_SITES_NO_GPS"),
])
async def test_are_there_any_goes_to_the_report_even_when_the_model_asks(question, report):
    service = chat_service_without_model()
    _model_asks(service, question)
    reply = await _chat(service, question, f"s16-{report}")
    assert (reply.status, reply.report_id) == ("SUCCESS", report)


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["is there any way to export a report?", "are there any limits on exports?"])
async def test_are_there_any_about_netiq_itself_is_not_a_report(question):
    reply = await _chat(chat_service_without_model(), question, "s16-about")
    assert reply.report_id is None


@pytest.mark.anyio
@pytest.mark.parametrize("answer", ["yes", "Yes.", "haan"])
async def test_yes_to_an_either_or_question_asks_which_one(answer):
    question = "coordinates trouble"  # no report fits and it is not about NETIQ: the model's question stands
    service = chat_service_without_model()
    _model_asks(service, question)
    asked = await _chat(service, question, "s16-yes")
    assert asked.answer == EITHER_OR or EITHER_OR in asked.answer
    reply = await _chat(service, answer, "s16-yes")
    assert "Hello" not in reply.answer and reply.agent != "HELP_AGENT"
    assert "which one" in reply.answer.lower() and EITHER_OR in reply.answer


@pytest.mark.anyio
async def test_yes_when_nothing_was_asked_is_not_answered_from_the_documents():
    reply = await _chat(chat_service_without_model(), "yes", "s16-yes-alone")
    assert "login screen" not in reply.answer and reply.agent != "KNOWLEDGE_AGENT"
    assert "What would you like" in reply.answer


@pytest.mark.anyio
async def test_only_a_vendor_on_records_with_no_vendor_says_so_not_zero_matches():
    service = chat_service_without_model()
    real = service.retrieval.get_single_page

    async def no_vendor(query, **kw):  # the server's 4G cells: NETIQ holds no vendor for them
        res = await real(query=query, **kw)
        return res.model_copy(update={"data": [{**r, "vendor": None} for r in res.data]})
    service.retrieval.get_single_page = no_vendor
    first = await _chat(service, "Show 4G cells", "s16-nokia")
    reply = await _chat(service, "only Nokia", "s16-nokia")
    assert "0 matching" not in reply.answer
    assert "vendor" in reply.answer and "Nokia" in reply.answer and "can't" in reply.answer
    again = await _chat(service, "export to excel", "s16-nokia")  # the 4G cells shown before are kept
    assert again.result_id == first.result_id


ABOUT_NETIQ = ["does netiq replaces nms , ems or oss?", "is netiq an oss?", "can netiq push changes to the network?"]


@pytest.mark.anyio
@pytest.mark.parametrize("question", ABOUT_NETIQ)
async def test_a_question_about_netiq_is_answered_even_when_the_model_asks(question):
    service = chat_service_without_model()
    _model_asks(service, question, "Are you asking whether NETIQ replaces NMS in terms of functionality? Please clarify.")
    reply = await _chat(service, question, "s16-about-model")
    assert reply.agent == "KNOWLEDGE_AGENT" and "clarify" not in reply.answer.lower()


@pytest.mark.anyio
@pytest.mark.parametrize("question", ABOUT_NETIQ)
async def test_a_long_question_about_netiq_is_answered_with_the_model_off(question):
    reply = await _chat(chat_service_without_model(), question, "s16-about-off")
    assert reply.agent == "KNOWLEDGE_AGENT" and "could not reliably understand" not in reply.answer


# NETIQ's own "Smart shortcuts" (frontend GeminiSearch.tsx) and the NETIQ screen each one opens there
SMART_SHORTCUTS = [  # NETIQ holds these for RAN only
    ("Show sites missing GPS coordinates", "AUDIT_GPS_ACCURACY"),  # GPS validation audit
    ("List cells missing EARFCN", "NH_CELLS_MISSING_EARFCN"),
    ("Show ghost or legacy nodes", "RAN_GHOST_NODE"),
]
RAN_OR_MW_SHORTCUTS = [  # NETIQ holds these for MW too, so the chat asks which one
    ("Critical anomalies impacting 10+ sites", "RAN_AUDIT_INSIGHTS", "MW_AUDIT_INSIGHTS"),  # top 5 audit issues
    ("Find duplicate Node IDs in network", "AUDIT_DUPLICATE_NODE", "MW_DUPLICATE_NODE_AUDIT"),
    ("show duplicate nodes", "AUDIT_DUPLICATE_NODE", "MW_DUPLICATE_NODE_AUDIT"),
]


@pytest.mark.anyio
@pytest.mark.parametrize("shortcut, report", SMART_SHORTCUTS)
async def test_netiqs_smart_shortcuts_open_the_same_report(shortcut, report):
    reply = await _chat(chat_service_without_model(), shortcut, f"s16-sc-{report}")
    assert (reply.status, reply.report_id) == ("SUCCESS", report)


@pytest.mark.anyio
@pytest.mark.parametrize("question, ran, mw", RAN_OR_MW_SHORTCUTS)
async def test_shortcuts_netiq_also_holds_for_mw_ask_ran_mw_or_both(question, ran, mw):
    service = chat_service_without_model()
    asked = await _chat(service, question, f"s16-rm-{ran}")
    assert asked.status == "AMBIGUOUS" and "or both" in asked.answer
    assert all(service._get_report_meta(r)["name"] in asked.answer for r in (ran, mw))
    for answer, report in (("RAN", ran), ("mw", mw)):
        await _chat(service, question, f"s16-rm-{report}-{answer}")
        reply = await _chat(service, answer, f"s16-rm-{report}-{answer}")
        assert (reply.status, reply.report_id) == ("SUCCESS", report)


@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [
    ("ran duplicate nodes", "AUDIT_DUPLICATE_NODE"), ("mw duplicate nodes", "MW_DUPLICATE_NODE_AUDIT"),
    ("RAN critical anomalies", "RAN_AUDIT_INSIGHTS"), ("mw critical anomalies", "MW_AUDIT_INSIGHTS"),
])
async def test_naming_ran_or_mw_opens_that_report(question, report):
    reply = await _chat(chat_service_without_model(), question, f"s16-named-{report}")
    assert (reply.status, reply.report_id) == ("SUCCESS", report)


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["RAN critical anomalies", "mw critical anomalies"])
async def test_critical_anomalies_lists_netiqs_audit_issues_with_their_counts(question):
    reply = await _chat(chat_service_without_model(), question, "s16-sc-rows")
    rows = reply.structured_data or []
    assert rows and all(set(r) == {"issue", "count"} for r in rows)
    assert all(isinstance(r["count"], int) for r in rows)


@pytest.mark.anyio
async def test_both_critical_anomalies_shows_the_two_issue_lists_together():
    service = chat_service_without_model()
    await _chat(service, "Critical anomalies impacting 10+ sites", "s16-both-ai")
    reply = await _chat(service, "both", "s16-both-ai")
    rows = reply.structured_data or []
    assert reply.status == "SUCCESS" and {r["domain"] for r in rows} == {"RAN", "MW"}
    assert all(set(r) == {"domain", "issue", "count"} for r in rows)
    assert "Total" not in reply.answer  # a sum of issue rows means nothing


@pytest.mark.anyio
async def test_both_duplicate_nodes_counts_each_and_the_total():
    service = chat_service_without_model()
    await _chat(service, "Find duplicate Node IDs in network", "s16-both-dup")
    reply = await _chat(service, "both", "s16-both-dup")
    assert reply.status == "SUCCESS" and "Total:" in reply.answer


def _model_says_knowledge(service, question):
    """The model on the server sent the report words "ghost nodes" to the documents, which had nothing."""
    real = service.intent_service.understand

    async def knowledge(q, **kw):
        res = await real(q, **kw)
        if q != question:
            return res
        return res.model_copy(update={"intent": IntentCategory.KNOWLEDGE, "extraction_source": ExtractionSource.LLM,
                                      "extraction_status": ExtractionStatus.SUCCESS})
    service.intent_service.understand = knowledge


@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [("ghost nodes", "RAN_GHOST_NODE"), ("duplicate ip", "AUDIT_DUPLICATE_IP")])
async def test_report_words_go_to_the_report_even_when_the_model_says_documents(question, report):
    service = chat_service_without_model()
    _model_says_knowledge(service, question)
    reply = await _chat(service, question, f"s16-kn-{question}")
    assert (reply.status, reply.report_id) == ("SUCCESS", report)


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["ghost node detection logic", "what is a ghost node", "Ghost nodes kya hote hai"])
async def test_a_meaning_question_the_model_sends_to_the_documents_stays_there(question):
    service = chat_service_without_model()
    _model_says_knowledge(service, question)
    reply = await _chat(service, question, "s16-kn-meaning")
    assert reply.agent == "KNOWLEDGE_AGENT" and reply.report_id is None


@pytest.mark.anyio
async def test_a_summary_of_only_zeros_says_netiq_has_nothing():
    service = chat_service_without_model()
    real = service.retrieval.get_single_page

    async def zeros(query, **kw):  # what the server's NETIQ sent: one row, every count 0
        res = await real(query=query, **kw)
        return res.model_copy(update={"data": [{k: 0 for k in res.data[0]}]}) if res.data else res
    service.retrieval.get_single_page = zeros
    reply = await _chat(service, "give me Daily network change summary report", "s16-zero")
    assert reply.report_id == "AI_DAILY_NETWORK_CHANGE_SUMMARY"
    assert "0" in reply.answer and "no data" in reply.answer.lower()


@pytest.mark.anyio
async def test_cells_missing_lac_says_lac_is_a_2g_value():
    reply = await _chat(chat_service_without_model(), "Which cells are missing LAC?", "s16-lac")
    assert (reply.status, reply.report_id) == ("SUCCESS", "DASH_CELLS_MISSING_LAC")
    assert reply.answer.startswith("Here's RAN - Cells Missing LAC") and "LAC is a 2G value" in reply.answer  # said, not hidden


@pytest.mark.anyio
async def test_no_cells_missing_lac_says_none_and_why(monkeypatch, tmp_path):
    """16 Dec server: NETIQ had no 2G cells missing LAC."""
    import src.adapters.netiq_http.client as client_mod
    empty = tmp_path / "empty.json"
    empty.write_text('{"success": false, "message": "No Data Found!!", "data": [], "total": 0}', encoding="utf-8")
    monkeypatch.setattr(client_mod.NetIQHttpClient, "_resolve_fixture_path", lambda self, code, rid: empty)
    reply = await _chat(chat_service_without_model(), "Which cells are missing LAC?", "s16-lac-none")
    assert reply.report_id == "DASH_CELLS_MISSING_LAC" and reply.answer.startswith("I found no records")
    assert "LAC is a 2G value" in reply.answer and "cells missing TAC" in reply.answer


# Review of the feedback-document fixes (16 Dec): four cases the first version of those fixes got wrong
@pytest.mark.anyio
@pytest.mark.parametrize("question", ["column wise count of RAN site report", "column-wise count of RAN node inventory"])
async def test_a_column_wise_count_counts_instead_of_listing_the_columns(question):
    reply = await _chat(chat_service_without_model(), question, "s16-colcount")
    assert reply.answer.startswith("Non-empty value counts by column")
    assert "nonEmptyCount" in [c.field for c in reply.table.columns]


def _names_every_circle(answer):
    return (answer.startswith("NETIQ defines 23 geographic circles: ")
            and all(f"({code})" in answer for code in CANONICAL_GEOGRAPHIC_CIRCLES)
            and "Bihar (BR)" in answer and "Uttar Pradesh (East) (UE)" in answer)


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["How many circle present in NETIQ", "how many circles are there in NETIQ?",
                                      "number of circles in NETIQ", "how many circles does NETIQ have"])
async def test_how_many_circles_netiq_has_is_answered_from_its_circle_list(question):
    reply = await _chat(chat_service_without_model(), question, "s16-circles")
    assert _names_every_circle(reply.answer)


@pytest.mark.anyio
@pytest.mark.parametrize("follow_up", ["name them", "list them", "which are they?", "what are they", "Name them please"])
async def test_name_them_after_the_circle_count_names_the_circles(follow_up):
    """16 Dec server: "name them" after the circle count went to the documents, which do not list the circles."""
    service = chat_service_without_model()
    session = f"s16-name-them-{follow_up}"
    await _chat(service, "how many circles are present in netiq", session)
    reply = await _chat(service, follow_up, session)
    assert _names_every_circle(reply.answer)


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["list the circles in netiq", "what are the circles in NETIQ?",
                                      "name all circles in netiq", "which circles are there in netiq"])
async def test_asking_which_circles_netiq_has_names_them(question):
    reply = await _chat(chat_service_without_model(), question, "s16-circle-names")
    assert _names_every_circle(reply.answer)


@pytest.mark.anyio
async def test_list_them_after_a_report_is_not_the_circle_list():
    service = chat_service_without_model()
    await _chat(service, "show ghost nodes in Bihar", "s16-list-them")
    reply = await _chat(service, "list them", "s16-list-them")
    assert "geographic circles" not in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["how many circles have ghost nodes present", "how many circles are available to me",
                                      "list circles with ghost nodes"])
async def test_a_data_question_about_circles_is_not_answered_with_the_circle_list(question):
    reply = await _chat(chat_service_without_model(), question, "s16-circles-data")
    assert "23 geographic circles" not in reply.answer


# 18 Dec (Khushi 62e8b76): "how many circles" in any wording gets NETIQ's circle list, but not a question about the
# user's own circles ("available to me") or one that names a circle by its code ("count of AS circle", a follow-up)
@pytest.mark.parametrize("question, overview", [
    ("how many circles are there", True), ("tell me the number of circles", True),
    ("give me the list of circles", True), ("which circles do you cover", True), ("kitne circles hai netiq me", True),
    ("total circles?", True), ("list all circles", True), ("circle list", True), ("what are the circles in netiq", True),
    ("how many circles are available to me", False), ("which circles can I see", False),
    ("now give me the count of AS circle", False), ("how many circles have ghost nodes present", False),
    # 22 Dec (server): "why can't I see all circles" asks about the user's own access, not for NETIQ's circle list
    ("Why can't I see all circles?", False), ("why can’t i see all circles", False), ("I can't see all circles", False),
    ("why don't I see all circles", False), ("why cannot I see all the circles", False),
    ("why are some circles missing", False),
])
def test_circle_overview_questions(question, overview):
    from app.orchestrator.chat_service import _asks_circle_overview
    assert _asks_circle_overview(question) is overview


def _capture_knowledge_history(monkeypatch):
    from app.llms.knowledge_agent import KnowledgeAnswer, KnowledgeDocument
    from app.orchestrator import chat_service
    seen = []
    doc = KnowledgeDocument(doc_id="kb-1", title="NETIQ Solution Document", content="NETIQ audits inventory.")
    monkeypatch.setattr(chat_service, "_load_knowledge_docs", lambda query=None, top_k=5: [doc])

    async def answer(query, documents=None, model=None, history=None):
        seen.append(history)
        return KnowledgeAnswer(status="GROUNDED", cited_sources=["kb-1"], answer="NETIQ audits inventory. [kb-1]")
    monkeypatch.setattr(chat_service.default_knowledge_agent, "answer_question", answer)
    return seen


@pytest.mark.anyio
async def test_a_new_document_question_gets_no_chat_history(monkeypatch):
    seen = _capture_knowledge_history(monkeypatch)
    service = chat_service_without_model()
    await _chat(service, "show ghost nodes in Bihar", "s16-kb-new")
    await _chat(service, "What does NETIQ do with the inventory it collects from the network?", "s16-kb-new")
    assert seen and not seen[-1]


@pytest.mark.anyio
async def test_a_short_document_follow_up_gets_the_chat_history_line_by_line(monkeypatch):
    seen = _capture_knowledge_history(monkeypatch)
    service = chat_service_without_model()
    await _chat(service, "What are the disadvantages of NETIQ?", "s16-kb-follow")
    await _chat(service, "about tool", "s16-kb-follow")
    assert seen[-1] and "disadvantages of NETIQ" in seen[-1] and "\\n" not in seen[-1]


def _model_says_greeting(service, question):
    """The model on the server took a short follow-up for small talk."""
    real = service.intent_service.understand

    async def model_greets(q, **kw):
        res = await real(q, **kw)
        if q != question:
            return res
        return res.model_copy(update={
            "extraction_status": ExtractionStatus.SUCCESS, "extraction_source": ExtractionSource.LLM,
            "needs_clarification": False, "clarification_question": None, "intent": IntentCategory.GREETING_OR_HELP})
    service.intent_service.understand = model_greets


@pytest.mark.anyio
async def test_a_short_follow_up_the_model_calls_small_talk_is_answered_from_the_documents(monkeypatch):
    _capture_knowledge_history(monkeypatch)
    service = chat_service_without_model()
    _model_says_greeting(service, "about tool")
    await _chat(service, "What are the disadvantages of NETIQ?", "s16-kb-greet")
    history = "User: What are the disadvantages of NETIQ?\nAssistant: NETIQ audits inventory."
    reply = await service.process_chat(ChatRequest(query="about tool", session_id="s16-kb-greet", history=history), USER)
    assert reply.agent == "KNOWLEDGE_AGENT"


@pytest.mark.anyio
async def test_a_real_greeting_still_gets_the_welcome_with_the_model_on():
    service = chat_service_without_model()
    _model_says_greeting(service, "hello")
    reply = await service.process_chat(ChatRequest(query="hello", session_id="s16-hello", history="User: hi"), USER)
    assert reply.agent == "HELP_AGENT"


# 22 Dec (server): the documents answer it ("your role scopes you to specific circles"); it got the 23-circle list
@pytest.mark.anyio
async def test_why_cant_i_see_all_circles_is_answered_from_the_documents(monkeypatch):
    seen = _capture_knowledge_history(monkeypatch)
    reply = await _chat(chat_service_without_model(), "Why can't I see all circles?", "s22-why-circles")
    assert "geographic circles" not in reply.answer
    assert reply.intent == "KNOWLEDGE" and seen  # the knowledge agent was asked
