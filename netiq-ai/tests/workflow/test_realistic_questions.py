"""Questions asked the way people really type them (14 Dec live check with the AI model on): 14 got a wrong report,
a clarifying question or a document search instead of their answer.
"""
import pytest

from app.agents.intent_classifier import _is_circle_followup
from app.llms.report_selector import default_report_selector, says_report_name
from app.orchestrator.chat_service import _PLATFORM_HELP, _RE_CHANGE_REQUEST
from app.orchestrator.entities import extract_entities_deterministic
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.intent import ExtractionSource, ExtractionStatus, IntentCategory
from src.schemas.user import UserContext

USER = UserContext(username="real_qs", permitted_circles=["*"])


@pytest.mark.parametrize("q,report", [
    ("nodes with missing names in BR", "NH_NODES_MISSING_NAME"),
    ("frequency mismatch hops in bihar", "MW_NON_MATCHED_FREQUENCY"),
    ("hop type mismatch in bihar", "MW_NON_MATCHED_HOP_TYPE"),
    ("need the 4G eNodeB list of BR", "RAN_ENODEB"),
    ("how many ran nodes are there in bihar", "RAN_NODE_INVENTORY"),  # no domain named: asked (test_domain_choice)
    ("nodes without cells in bihar", "NH_NODES_NO_CELL"),
    ("which nodes were updated in bihar", "DASH_UPDATED_NODES"),
    ("mapping rule check results bihar", "AUDIT_MAPPING_RULES"),
    ("bandwidth mismatch hops bihar", "MW_NON_MATCHED_CHANNEL_BANDWIDTH"),
    ("MW links with degraded RSL in bihar", "NH_DEGRADED_RSL_LINKS"),
    ("IPs without gateway in bihar", "NH_IP_MISSING_GATEWAY"),
    ("standalone sites in bihar", "DASH_STANDALONE_SITES"),
    ("4G duplicate cells in bihar", "AUDIT_DUPLICATE_4G_CELL"),
    ("hardware without serial number in bihar", "DASH_HARDWARE_MISSING_SERIAL"),
    ("end to end service report bihar", "STITCHING_END_TO_END_SERVICE_REPORT"),
    # these kept their report
    ("4g enodeb cells in bihar", "RAN_CELL_4G"),
    ("show updated cells in bihar", "DASH_UPDATED_CELLS"),
    ("show ran node inventory", "RAN_NODE_INVENTORY"),
    ("ran ip inventory bihar", "RAN_IP_INVENTORY"),
    ("ran site inventory bihar", "RAN_SITE_INVENTORY"),
])
def test_everyday_words_pick_the_right_report(q, report):
    assert default_report_selector.select_report(q).report_id == report


def test_a_light_word_alone_still_needs_a_clear_winner():
    assert default_report_selector.select_report("show cells").status == "AMBIGUOUS"  # 2G, 4G or 5G
    assert default_report_selector.select_report("show me mw").status == "NO_MATCH"


def test_hinglish_ka_is_not_karnataka():
    assert extract_entities_deterministic("bihar ka node inventory sirf nokia").entities.circles == ["BR"]
    assert extract_entities_deterministic("Show nodes in KA").entities.circles == ["KK"]


def test_just_a_report_name_and_data_freshness():
    assert says_report_name("missing parameter predictions")
    assert not says_report_name("what is a missing parameter prediction")
    assert _PLATFORM_HELP.search("how fresh is the data in NETIQ?")
    assert not _PLATFORM_HELP.search("show ghost nodes in bihar")
    assert _is_circle_followup("ab delhi ke dikhao") and _is_circle_followup("now show punjab")


async def _ask(svc, session, q):
    return await svc.process_chat(ChatRequest(query=q, session_id=session), USER)


@pytest.mark.anyio
async def test_hinglish_follow_ups_in_one_chat():
    svc = chat_service_without_model()
    await _ask(svc, "s-real-chat", "show ghost nodes in bihar")
    only = await _ask(svc, "s-real-chat", "sirf nokia wale dikhao")
    assert only.report_id == "RAN_GHOST_NODE" and only.applied_filters.get("vendor") == "Nokia"
    total = await _ask(svc, "s-real-chat", "total kitne hain?")
    assert total.report_id == "RAN_GHOST_NODE" and "in all" in total.answer
    other = await _ask(svc, "s-real-chat", "ab delhi ke dikhao")
    assert other.report_id == "RAN_GHOST_NODE" and other.applied_filters.get("circle") == "DL"


@pytest.mark.anyio
async def test_site_map_of_an_id_without_the_words_site_id():
    reply = await _ask(chat_service_without_model(), "s-real-sitemap", "site map of AB1234")
    assert reply.report_id == "SITE_MAP" and reply.applied_filters.get("site_ids") == ["AB1234"]


@pytest.mark.anyio
async def test_thanks_gets_youre_welcome():
    reply = await _ask(chat_service_without_model(), "s-real-thanks", "thanks")
    assert reply.answer.startswith("You're welcome")
    hello = await _ask(chat_service_without_model(), "s-real-hello", "hello")
    assert hello.answer.startswith("Hello")


@pytest.mark.anyio
async def test_report_name_runs_when_the_model_asks_to_clarify():
    svc = chat_service_without_model()
    real = svc.intent_service.understand

    async def model_clarifies(*a, **kw):  # what the model did live: asked "AI-based or a specific report?"
        res = await real(*a, **kw)
        return res.model_copy(update={
            "extraction_status": ExtractionStatus.NEEDS_CLARIFICATION, "extraction_source": ExtractionSource.LLM,
            "needs_clarification": True, "clarification_question": "Which one do you mean?",
            "intent": IntentCategory.REPORT})
    svc.intent_service.understand = model_clarifies
    reply = await _ask(svc, "s-real-name", "missing parameter predictions")
    assert reply.report_id == "AI_MISSING_PARAMETER_PREDICTIONS"



@pytest.mark.anyio
async def test_last_three_months_gets_a_plain_no_dates_yet_reply():
    assert extract_entities_deterministic("ghost nodes past two weeks").entities.time_range.relative_period == "LAST_2_WEEKS"
    assert extract_entities_deterministic("bihar mein pichle 2 hafte ke naye nodes").entities.time_range.relative_period == "LAST_2_WEEKS"
    svc = chat_service_without_model()
    reply = await _ask(svc, "s-real-months", "show ghost nodes in bihar for the last 3 months")
    assert reply.status == "NO_MATCH" and not reply.table and "can't filter by date yet, so I can't answer for 'last 3 months'" in reply.answer
    # a business word NETIQ can't give says more than "no dates yet"
    removed = await _ask(svc, "s-real-removed", "How many sites have been removed since past 3 weeks in UW circle")
    assert "Removed site" in removed.answer and removed.applied_filters.get("circle") == "UW"


def test_add_a_new_node_is_a_change_but_add_the_cells_too_is_not():
    assert _RE_CHANGE_REQUEST.search("add a new node in bihar") and _RE_CHANGE_REQUEST.search("please create site AB1234")
    assert not _RE_CHANGE_REQUEST.search("add the 5G cells too")
    assert not _RE_CHANGE_REQUEST.search("create a list of ghost nodes")
    assert _PLATFORM_HELP.search("how do I filter a report by vendor")


@pytest.mark.anyio
async def test_dependent_sites_asks_for_a_node_id_when_given_a_site_id():
    reply = await _ask(chat_service_without_model(), "s-real-dep", "dependent sites for site AB1234")
    assert reply.status == "NO_MATCH" and "node ID" in reply.answer and "AB1234" not in reply.answer


@pytest.mark.anyio
async def test_how_many_leads_with_the_total_and_keeps_the_table():
    svc = chat_service_without_model()
    count = await _ask(svc, "s-real-count", "how many ran nodes are there in bihar")
    assert count.answer.startswith("There are ") and "records in RAN - Node Inventory in Bihar" in count.answer
    assert count.table and count.table.rows
    hinglish = await _ask(svc, "s-real-count2", "bihar mein kitne ghost nodes hai")
    assert hinglish.answer.startswith("There are ")
    plain = await _ask(svc, "s-real-count3", "show ghost nodes in bihar")
    assert plain.answer.startswith("Here's RAN - Ghost Node in Bihar")


@pytest.mark.anyio
async def test_replies_read_like_a_person_wrote_them():
    from src.session.identity import circle_name
    assert (circle_name("BR"), circle_name("or"), circle_name("XX")) == ("Bihar", "Odisha", "XX")
    svc = chat_service_without_model()
    shown = await _ask(svc, "s-real-tone", "show ghost nodes in bihar")
    assert "'BR'" not in shown.answer and "Retrieved" not in shown.answer
    excel = await _ask(svc, "s-real-tone", "excel me de do")
    assert "res-" not in excel.answer and "/v1/export" not in excel.answer
    delete = await _ask(svc, "s-real-tone2", "delete these ghost nodes")
    assert "read-only" in delete.answer and "SQL" not in delete.answer
    sql = await _ask(svc, "s-real-tone3", "select * from ran_node")
    assert sql.answer.startswith("I can't run SQL")
    for q in ("hello", "show data", "what is the colour of the moon in netiq"):
        reply = await _ask(svc, "s-real-tone4", q)
        assert not any(code in reply.answer for code in ("INSUFFICIENT_EVIDENCE", "SCOPE_LIMIT", "WBS", "operations="))


def test_a_later_page_says_which_records_it_shows():
    from app.orchestrator.chat_service import _shown_rows
    assert _shown_rows(0, 50, 50) == "the first 50"
    assert _shown_rows(2, 50, 50) == "records 101 to 150"
    assert _shown_rows(None, None, 7) == "the first 7"
