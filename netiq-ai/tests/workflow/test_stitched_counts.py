""""Stitched" in a question is NETIQ's status Stitched (24 Dec). "How many" is answered from NETIQ's stitching summary, which
counts sites; the stitching report lists hops, so its total is not a number of services."""
import itertools

import pytest

from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.client import CANONICAL_GEOGRAPHIC_CIRCLES
from src.schemas.chat import ChatRequest
from src.schemas.reports import ReportMode, ReportPage, ReportPagination, ReportSource
from src.schemas.user import UserContext

REPORT, SUMMARY, CIRCLES = "STITCHING_END_TO_END_SERVICE_REPORT", "STITCHING_SUMMARY", "STITCHING_CIRCLE_STATS"
ROW = {"totalSites": 200, "stitched": 120, "partial": 50, "unresolved": 24, "aiSuggested": 6, "errorCount": 3,
       "stitchedPct": 60.0, "partialPct": 25.0, "unresolvedPct": 13.5, "aiSuggestedPct": 3.0}
_ids = itertools.count()


def _page(query, rows, total):
    return ReportPage(
        reportId=query.report_id, domain="Stitching", circle=query.circle, data=rows, pagination=ReportPagination(
            page=0, size=50, returnedRecords=len(rows), totalRecords=total, hasNext=total > len(rows)),
        source=ReportSource(apiId="netiq", reportCode="x", endpoint="/x", mode=ReportMode.LIVE, contractStatus="VERIFIED"))


class Netiq:
    """The same summary for every circle but Kerala and Assam; the report says how many hops it has."""
    empty = ()  # the circles NETIQ has no stitching for

    def __init__(self):
        self.sent = []

    async def execute_report_query(self, query, user_permitted_circles=None, correlation_id=None):
        self.sent.append(query)
        row = {**ROW, "stitched": {"KL": 150, "AS": 2}.get(query.circle, 120)}
        if query.circle in self.empty:
            row = dict.fromkeys(ROW, 0)
        if query.report_id == CIRCLES:  # one call for every circle
            every = [{"circle": c, "totalSites": 200, "stitched": {"KL": 150, "AS": 2}.get(c, 120), "partial": 50, "unresolved": 24}
                     for c in sorted(CANONICAL_GEOGRAPHIC_CIRCLES) if c not in self.empty]
            return _page(query, every, len(every))
        rows, total = ([row], 1) if query.report_id == SUMMARY else ([{"serviceId": "S1", "seqNo": i} for i in range(2)], 900)
        return _page(query, rows, total)


async def _ask(*questions):
    """The reply to the last question of one chat, and what NETIQ was asked."""
    service, session = chat_service_without_model(), f"stitched-{next(_ids)}"
    service.retrieval.http_client = netiq = Netiq()
    for question in questions:
        reply = await service.process_chat(ChatRequest(query=question, session_id=session),
                                           UserContext(username="tester", permitted_circles=["*"]))
    return reply, netiq


@pytest.mark.anyio
@pytest.mark.parametrize("question, says", [
    ("how many stitched services in Gujarat", "120 of 200 sites are Stitched (60%)"),
    ("how many sites are stitched in Gujarat", "120 of 200 sites are Stitched (60%)"),
    ("Gujarat me kitni sites stitched hai", "120 of 200 sites are Stitched (60%)"),
    ("total count of fully stitched sites in Gujarat", "120 of 200 sites are Stitched (60%)"),
    ("how many partially stitched sites in Gujarat", "50 of 200 sites are Partial (25%)"),
    ("how many unstitched sites in Gujarat", "24 of 200 sites are Unresolved"),
    ("how many sites are not stitched in Gujarat", "24 of 200 sites are Unresolved"),
    ("how many services are stitched or partial in Gujarat", "120 of 200 sites are Stitched (60%), 50 are Partial (25%)"),
    ("stitched percentage in Gujarat", "120 of 200 sites are Stitched (60%)"),
    ("what percentage of sites are stitched in Gujarat", "120 of 200 sites are Stitched (60%)"),
    ("stitched vs unstitched in Gujarat", "120 of 200 sites are Stitched (60%), 24 are Unresolved."),
])
async def test_how_many_are_stitched_is_netiqs_own_count_of_sites(question, says):
    reply, netiq = await _ask(question)
    assert reply.report_id == SUMMARY and says in reply.answer and "in Gujarat" in reply.answer
    assert [q.circle for q in netiq.sent] == ["GJ"]
    assert ("not services" in reply.answer) is ("services" in question)  # said when services were asked


@pytest.mark.anyio
@pytest.mark.parametrize("question, status", [
    ("stitched services in Punjab", "STITCHED"), ("which sites are stitched in Kerala", "STITCHED"),
    ("stitched 4G services in Bihar", "STITCHED"), ("where status is stitched in stitching report", "STITCHED"),
    ("partially stitched services in Punjab", "PARTIAL"), ("not stitched services in Punjab", "UNRESOLVED"),
    ("stitching report for Punjab", None), ("stitched report for Punjab", None),
    ("is site XYZ123 stitched", None), ("E2E stitched path of BR0456", None),  # one site: every row, with its status
])
async def test_a_list_of_stitched_services_has_only_that_status(question, status):
    reply, _ = await _ask(question)
    assert reply.report_id == REPORT and reply.applied_filters.get("stitchingStatus") == status


@pytest.mark.anyio
async def test_a_count_of_the_report_says_that_its_records_are_hops():
    for question, says in (("how many records of stitched 5G services in Gujarat", "(only 5G) where Status is Stitched"),
                           ("how many records are in the stitching report", "Service Report. ")):
        reply, _ = await _ask(question)
        assert says in reply.answer and reply.report_id == REPORT and "900 records" in reply.answer and "Each record is one hop" in reply.answer


@pytest.mark.anyio
async def test_a_list_of_two_statuses_is_refused_in_words():
    reply, netiq = await _ask("show stitched and unresolved services in Gujarat")
    assert reply.status == "NO_MATCH" and "one status at a time" in reply.answer and not netiq.sent


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["how many stitched sites in Kerala and Gujarat", "compare stitched sites in Gujarat and Kerala"])
async def test_two_circles_each_get_their_own_number(question):
    reply, netiq = await _ask(question)
    assert "Kerala: 150 of 200 sites are Stitched (75%). Gujarat: 120 of 200 sites are Stitched (60%)." in reply.answer
    assert sorted(q.circle for q in netiq.sent) == ["GJ", "KL"]
    assert [r["circle"] for r in reply.table.rows] == ["Kerala", "Gujarat"] and reply.table.columns[0].label == "Circle"


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["circle wise stitched sites", "how many stitched sites circle wise", "top 5 circles by stitched sites",
                                      "which circle has the most stitched sites"])
async def test_circle_wise_is_one_call_for_every_circle(question):
    reply, netiq = await _ask(question)
    circles = len(CANONICAL_GEOGRAPHIC_CIRCLES)
    assert [(q.report_id, q.circle) for q in netiq.sent] == [(CIRCLES, None)] and reply.table.rows[0]["circle"] == "Kerala"
    if "wise" in question:
        assert f"In {circles} circles together: {120 * (circles - 2) + 152:,} of {200 * circles:,} sites are Stitched" in reply.answer
        assert "Most Stitched: Kerala (150). Fewest: Assam (2)." in reply.answer and len(reply.table.rows) == circles
    else:
        assert "Highest Stitched sites: Kerala 150" in reply.answer and "Assam" not in reply.answer


@pytest.mark.anyio
async def test_another_circle_keeps_the_status():
    reply, _ = await _ask("how many sites are stitched in Gujarat", "what about Kerala")
    assert reply.report_id == SUMMARY and "in Kerala: 150 of 200 sites are Stitched (75%)" in reply.answer
    for first, status in (("stitched sites in Punjab", "STITCHED"), ("unstitched sites in Punjab", "UNRESOLVED")):
        reply, netiq = await _ask(first, "what about Kerala")
        assert reply.report_id == REPORT and (netiq.sent[-1].circle, netiq.sent[-1].filters["stitchingStatus"]) == ("KL", status)
    reply, _ = await _ask("stitched sites in Punjab", "how many")
    assert "where Status is Stitched has 900 records in all. Each record is one hop" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["how many stitched Nokia sites in Gujarat", "how many stitched sites in Gujarat where vendor is Nokia"])
async def test_a_vendor_is_never_dropped_from_the_count(question):
    reply, _ = await _ask(question)
    assert "120 of 200" not in reply.answer


@pytest.mark.anyio
async def test_a_circle_without_stitching_is_said_plainly(monkeypatch):
    """24 Dec server: Gujarat has stitching records, Kerala's summary is all zeros."""
    monkeypatch.setattr(Netiq, "empty", ("KL", "PB"))
    reply, _ = await _ask("how many sites are stitched in Kerala")
    assert reply.answer == "Stitching - Summary in Kerala: NETIQ has no stitching data yet."
    reply, _ = await _ask("how many stitched sites in Kerala and Gujarat")
    assert "Gujarat: 120 of 200 sites are Stitched (60%). Kerala: NETIQ has no stitching data yet." in reply.answer
    reply, netiq = await _ask("circle wise stitched sites")
    circles = len(CANONICAL_GEOGRAPHIC_CIRCLES) - 2  # NETIQ leaves out the circles it has nothing for
    assert f"of {200 * circles:,} sites are Stitched" in reply.answer and reply.status == "SUCCESS"
