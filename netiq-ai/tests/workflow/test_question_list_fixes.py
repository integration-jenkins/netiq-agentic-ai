"""Three gaps found while writing the test-question list (14 Dec).

1. "non-matched channel bandwidth" without the word "hop" picked no report.
2. Typing "next page" was not understood; now it shows the next page of the last report, same filters.
3. A new report asked for later in the chat ("now show hardware audit") dropped the circle and showed every circle.
"""
import pytest

from app.llms.report_selector import default_report_selector
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext

USER = UserContext(username="qlist_fix", permitted_circles=["*"])


def test_channel_bandwidth_without_hop_picks_the_report():
    for q in ("show non-matched channel bandwidth in bihar", "non matched channel bandwidth for bihar"):
        assert default_report_selector.select_report(q).report_id == "MW_NON_MATCHED_CHANNEL_BANDWIDTH", q


async def _ask(svc, session, q):
    return await svc.process_chat(ChatRequest(query=q, session_id=session), USER)


@pytest.mark.anyio
async def test_typed_next_page_shows_the_next_page_of_the_last_report():
    svc = chat_service_without_model()
    asked, real = [], svc.retrieval.get_single_page

    async def spy(query, **kw):  # the sample replies always say page 0, so check the page asked of NETIQ
        asked.append(query.page)
        return await real(query=query, **kw)
    svc.retrieval.get_single_page = spy
    first = await _ask(svc, "s-qfix-page", "show ghost nodes in bihar for nokia")
    nxt = await _ask(svc, "s-qfix-page", "show next page")
    assert nxt.status == "SUCCESS" and nxt.report_id == first.report_id == "RAN_GHOST_NODE"
    assert nxt.applied_filters.get("circle") == "BR" and nxt.applied_filters.get("vendor") == "Nokia"
    back = await _ask(svc, "s-qfix-page", "previous page")
    assert back.report_id == "RAN_GHOST_NODE"
    await _ask(svc, "s-qfix-page", "go to page 3")  # people count pages from 1
    assert asked == [0, 1, 0, 2]


@pytest.mark.anyio
async def test_next_page_with_nothing_shown_yet_asks_for_a_report():
    reply = await _ask(chat_service_without_model(), "s-qfix-empty", "next page")
    assert reply.status != "SUCCESS" and not reply.report_id


@pytest.mark.anyio
async def test_a_new_report_later_in_the_chat_keeps_the_circle():
    svc = chat_service_without_model()
    await _ask(svc, "s-qfix-circle", "show gps audit for bihar")
    reply = await _ask(svc, "s-qfix-circle", "now show hardware audit")
    assert reply.report_id == "AUDIT_HARDWARE_HEALTH" and reply.applied_filters.get("circle") == "BR"
    everywhere = await _ask(svc, "s-qfix-circle", "show hardware audit for all circles")
    assert everywhere.report_id == "AUDIT_HARDWARE_HEALTH" and not everywhere.applied_filters.get("circle")
