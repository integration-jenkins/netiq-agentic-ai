"""Everything on NETIQ's Stitching page is answered in the chat (24 Dec): the top cards, the map's panel, the technology
chart with its NOC insight, the AI inferred status, the circles, and the report behind them with its own filters."""
import contextlib
import itertools

import pytest

from app.orchestrator import stitching_page
from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.client import report_request
from src.schemas.chat import ChatRequest
from src.schemas.reports import ReportMode, ReportPage, ReportPagination, ReportQuery, ReportSource
from src.schemas.user import UserContext
from src.settings.loader import load_report_definition

REPORT, SUMMARY, BOQ = "STITCHING_END_TO_END_SERVICE_REPORT", "STITCHING_SUMMARY", "STITCHING_BOQ"
CIRCLES, TECH = "STITCHING_CIRCLE_STATS", "STITCHING_TECH_PLANE"
LINKS, CONFIDENCE = "STITCHING_LINK_TYPES", "STITCHING_CONFIDENCE"
ROWS = {
    SUMMARY: [{"totalSites": 200, "stitched": 120, "partial": 50, "unresolved": 24, "aiSuggested": 6, "errorCount": 3,
               "stitchedPct": 60.0, "partialPct": 25.0, "unresolvedPct": 13.5, "aiSuggestedPct": 3.0, "avgConfidence": 82.5,
               "sites4g": 190, "sites5g": 100, "sites2g": 70, "cplaneServices": 1000, "uplaneServices": 1100, "abisServices": 70,
               "cplaneConfidence": 80.0, "uplaneConfidence": 85.0, "abisConfidence": 79.5, "mwLinks": 300, "ubrLinks": 20,
               "ftthLinks": 5, "wirelineLinks": 0, "totalRecords": 9000}],
    BOQ: [{"enodebSites": 190, "gnodebSites": 100, "btsSites": 70, "sranSites": 10, "ranNodes": 370, "cells2g": 210,
           "cells4g": 1500, "cells5g": 300, "mwNodes": 400, "ubrNodes": 30, "ftthNodes": 7, "wirelineNodes": 3, "l2Nodes": 90,
           "l3Nodes": 40, "coreNodes": 26, "mwLinks": 300, "ubrLinks": 20, "ftthLinks": 5, "wirelineLinks": 1, "l2Circuits": 80,
           "l3Circuits": 60, "cplaneCore": 11, "uplaneCore": 13, "abisCore": 2, "scopeLabel": "Circle"}],
    TECH: [{"technology": t, "planeType": p, "totalSites": n, "stitched": s, "partial": q, "unresolved": u} for t, p, n, s, q, u in (
        ("2G", "ABIS", 70, 60, 6, 2), ("4G", "CPLANE", 188, 115, 50, 17), ("4G", "UPLANE", 190, 116, 48, 20),
        ("5G", "CPLANE", 99, 80, 15, 4), ("5G", "UPLANE", 100, 80, 15, 5))],
    CIRCLES: [{"circle": c, "totalSites": t, "stitched": s, "partial": p, "unresolved": u, "stitchedPct": round(100 * s / t, 2)}
              for c, t, s, p, u in (("GJ", 200, 120, 50, 24), ("BR", 100, 90, 5, 4), ("DL", 50, 40, 6, 3))],
    LINKS: [{"linkType": t, "count": n, "percentage": n / 10} for t, n in (
        ("MW Radio Link", 500), ("Internal (RAN→MW)", 300), ("L2 Circuit", 120), ("UBR Radio Link", 60), ("Unresolved", 20))],
    CONFIDENCE: [{"range": r, "count": n, "percentage": n / 2} for r, n in (("0-20", 10), ("61-80", 40), ("81-100", 150))],
    REPORT: [{"serviceId": s, "ranSiteId": "BR0456", "technology": t, "planeType": p, "stitchingStatus": st, "confidenceScore": c,
              "seqNo": n, "remarks": r} for s, t, p, st, c, n, r in (
        ("S1", "4G", "CPLANE", "Stitched", 95, 1, None), ("S1", "4G", "CPLANE", "Stitched", 95, 2, None),
        ("S2", "4G", "UPLANE", "Partial", 72, 1, "VLAN not found on the next hop"))],
}
_ids = itertools.count()


class Netiq:
    def __init__(self):
        self.sent = []

    async def execute_report_query(self, query, user_permitted_circles=None, correlation_id=None):
        self.sent.append(query)
        rows = [dict(r) for r in ROWS[query.report_id]]
        return ReportPage(
            reportId=query.report_id, domain="Stitching", circle=query.circle, data=rows, pagination=ReportPagination(
                page=0, size=50, returnedRecords=len(rows), totalRecords=len(rows), hasNext=False),
            source=ReportSource(apiId="netiq", reportCode="x", endpoint="/x", mode=ReportMode.LIVE, contractStatus="VERIFIED"))


async def _ask(*questions):
    service, session = chat_service_without_model(), f"page-{next(_ids)}"
    service.retrieval.http_client = netiq = Netiq()
    for question in questions:
        reply = await service.process_chat(ChatRequest(query=question, session_id=session),
                                           UserContext(username="tester", permitted_circles=["*"]))
    return reply, netiq.sent


@pytest.mark.anyio
@pytest.mark.parametrize("question, report, says", [
    # the top cards
    ("stitching summary of Gujarat", SUMMARY, "200 sites: 120 Stitched (60%), 50 Partial (25%), 6 Suggested (3%), 24 Unresolved (13.5%)"),
    ("what is the stitching status in Gujarat", SUMMARY, "120 Stitched (60%)"),
    ("total sites in stitching in Gujarat", SUMMARY, "200 sites"),
    ("how many 5G sites are there in stitching in Gujarat", SUMMARY, "100 sites have 5G"),
    ("stitch % of Gujarat", SUMMARY, "120 of 200 sites are Stitched (60%)"),
    ("how many suggested sites in Gujarat", SUMMARY, "6 of 200 sites are Suggested (3%)"),
    ("Gujarat me kitni unresolved sites hai", SUMMARY, "24 of 200 sites are Unresolved"),
    ("Gujarat me kitne sites unresolved hai", SUMMARY, "24 of 200 sites are Unresolved"),
    ("how is stitching in Gujarat", SUMMARY, "120 Stitched (60%)"),
    ("stitch rate of Gujarat", SUMMARY, "120 of 200 sites are Stitched (60%)"),
    ("stitching health in Gujarat", SUMMARY, "The average confidence is 82.5"),
    # AI inferred status
    ("AI inferred status for Gujarat", SUMMARY, "6 sites are Suggested (3%)"),
    ("AI stitched percentage in Gujarat", SUMMARY, "6 sites are Suggested (3%)"),
    ("path status in stitching for Gujarat", SUMMARY, "Unresolved 13.5%"),
    # confidence
    ("average confidence score of stitching in Gujarat", SUMMARY, "82.5"),
    ("average stitching confidence of user plane in Gujarat", SUMMARY, "user plane is 85"),
    ("confidence range wise stitching in Gujarat", CONFIDENCE, "81-100: 150 sites (75%)"),
    # services
    ("total services in stitching in Gujarat", SUMMARY, "2,170 services: 1,000 control plane, 1,100 user plane and 70 Abis"),
    ("how many control plane services in stitching in Gujarat", SUMMARY, "1,000 control plane services"),
    # the map's panel
    ("map view details of stitching in Gujarat", BOQ, "RAN 300 (eNodeB 190, gNodeB 100, SRAN 10); Transport 437 (Microwave 400, UBR 30, Fiber 7); "
                                                      "Core 26 (Control Plane 11, User Plane 13, Abis 2)"),
    ("how many eNodeB in stitching in Gujarat", BOQ, "190 eNodeB"),
    ("how many microwave nodes in the stitching map of Gujarat", BOQ, "400 Microwave nodes"),
    ("total transport nodes in stitching in Gujarat", BOQ, "437 Transport nodes (Microwave 400, UBR 30, Fiber 7)"),
    ("total microwave links in the stitched network of Gujarat", BOQ, "300 Microwave links"),
    ("number of UBR links in stitching in Gujarat", BOQ, "20 UBR links"),
    ("how many 4G cells in stitching in Gujarat", BOQ, "1,500 4G cells"),
    # the technology chart
    ("technology wise stitching in Gujarat", TECH, "4G user plane: 190 sites, 116 Stitched, 6 Suggested, 48 Partial, 20 Unresolved"),
    ("stitching site statistics for Gujarat", TECH, "2G (Abis): 70 sites, 60 Stitched, 2 Suggested, 6 Partial, 2 Unresolved"),
    ("4GU stitching in Gujarat", TECH, "4G user plane: 190 sites"),
    ("how many 5G control plane sites are stitched in Gujarat", TECH, "80 of 99 5G control plane sites are Stitched"),
    ("4G vs 5G stitching in Gujarat", TECH, "in Gujarat. 4G control plane: 188 sites"),
    ("NOC insight for stitching in Gujarat", TECH, "4G user plane has the most Unresolved sites: 20 of 190"),
    ("which technology has the most partial stitching in Gujarat", TECH, "4G control plane has the most Partial sites: 50 of 188"),
    # link types
    ("link type wise stitching in Gujarat", LINKS, "MW Radio Link 500 (50%)"),
    ("how many stitching hops go over microwave in Gujarat", LINKS, "500 of 1,000 hops"),
])
async def test_each_number_on_the_page_is_answered_in_words(question, report, says):
    reply, sent = await _ask(question)
    assert reply.report_id == report, reply.answer
    assert says in reply.answer and "Gujarat" in reply.answer
    assert [(q.report_id, q.circle) for q in sent] == [(report, "GJ")]


@pytest.mark.anyio
@pytest.mark.parametrize("question, filters, says", [
    ("how many stitched 5G sites in Gujarat", {"technology": "5G"}, "120 of 200 5G sites are Stitched (60%)"),
    ("how many partial user plane sites in stitching in Gujarat", {"planeType": "UPLANE"}, "50 of 200 user plane sites are Partial"),
    ("how many stitched services in Gujarat", {"stitchingStatus": "STITCHED"}, "2,170 services are Stitched: 1,000 control plane"),
    ("how many unresolved 4G services in stitching in Gujarat", {"stitchingStatus": "UNRESOLVED", "technology": "4G"}, "2,170 4G services are Unresolved: 1,000 control plane, 1,100 user plane and 70 Abis. NETIQ counts them only at sites that have no Stitched, Partial or Suggested service"),
    ("how many stitching sites with confidence below 80 in Gujarat", {"maxConfidenceScore": 79}, "200 sites have a service with Confidence 79 or less"),
    ("how many low confidence sites in stitching in Gujarat", {"maxConfidenceScore": 79}, "Confidence 79 or less"),
])
async def test_a_count_is_asked_with_netiqs_own_filters(question, filters, says):
    reply, sent = await _ask(question)
    assert reply.report_id == SUMMARY and says in reply.answer
    assert {k: v for k, v in sent[0].filters.items() if k != "circle"} == filters


@pytest.mark.anyio
@pytest.mark.parametrize("question, says", [
    ("how many unresolved 4G services in stitching in Gujarat", "56 4G services are Unresolved: 28 control plane and 28 user plane. NETIQ counts"),
    ("how many stitched 5G services in stitching in Gujarat", "56 5G services are Stitched: 28 control plane and 28 user plane"),
    ("total services in stitching in Gujarat", "56 services: 28 control plane, 28 user plane and 0 Abis"),  # no technology asked: Abis stays
    ("how many 4G abis services in stitching in Gujarat", "0 4G Abis services"),
])
async def test_4g_and_5g_answers_leave_out_zero_abis(monkeypatch, question, says):  # Abis is a 2G link (server, 30 Dec)
    monkeypatch.setitem(ROWS, SUMMARY, [{**ROWS[SUMMARY][0], "cplaneServices": 28, "uplaneServices": 28, "abisServices": 0}])
    reply, _ = await _ask(question)
    assert says in reply.answer, reply.answer


@pytest.mark.anyio
async def test_the_circles_come_in_one_call():
    reply, sent = await _ask("circle wise stitched sites")
    assert [(q.report_id, q.circle) for q in sent] == [(CIRCLES, None)]
    assert "In 3 circles together: 250 of 350 sites are Stitched (71.43%)." in reply.answer
    assert "Most Stitched: Gujarat (120). Fewest: Delhi (40)." in reply.answer
    assert [r["circle"] for r in reply.table.rows] == ["Gujarat", "Bihar", "Delhi"]
    assert [r["suggested"] for r in reply.table.rows] == [6, 1, 1] and "Suggested" in [c.label for c in reply.table.columns]
    for question, says in (
            ("top 2 circles by stitch percentage", "Bihar 90%, Delhi 80%"),
            ("which circle has the lowest stitching percentage", "Gujarat 60%"),
            ("which circle has the most unresolved sites", "Gujarat 24"),
            ("which circle has highest stitching", "Highest Stitched sites: Gujarat 120"),
            ("circle wise suggested sites in stitching", "Most Suggested: Gujarat (6)"),
            ("which circles have stitching data", "NETIQ has stitching data for 3 circles: Bihar, Delhi and Gujarat."),
            ("which circles do not have stitching data", "Kerala")):
        reply, sent = await _ask(question)
        assert [q.report_id for q in sent] == [CIRCLES] and says in reply.answer, reply.answer
    _, sent = await _ask("circle wise stitched 5G sites")
    assert sent[0].filters == {"technology": "5G"}


@pytest.mark.anyio
async def test_a_short_next_question_stays_on_the_page():
    first = "how many sites are stitched in Gujarat"
    for then, report, circle, says in (
            ("and partial?", SUMMARY, "GJ", "50 of 200 sites are Partial"),
            ("what about Kerala", SUMMARY, "KL", "120 of 200 sites are Stitched"),
            ("only 5G", SUMMARY, "GJ", "120 of 200 5G sites are Stitched"),
            ("technology wise", TECH, "GJ", "4G user plane: 190 sites"),
            ("average confidence?", SUMMARY, "GJ", "82.5")):
        reply, sent = await _ask(first, then)
        assert reply.report_id == report and sent[-1].circle == circle and says in reply.answer, (then, reply.answer)
    reply, sent = await _ask(first, "only 5G", "what about Kerala")
    assert sent[-1].circle == "KL" and "120 of 200 5G sites are Stitched" in reply.answer
    reply, _ = await _ask("map view details of stitching in Gujarat", "how many eNodeB")
    assert reply.report_id == BOQ and "190 eNodeB" in reply.answer
    reply, sent = await _ask("map view details of stitching in Gujarat", "what about Kerala", "and Punjab")
    assert reply.report_id == BOQ and sent[-1].circle == "PB" and "Transport 437" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("first, then, report, circle, says", [
    ("stitching summary of Gujarat", "and errors for Odisha", SUMMARY, "OR", "3 services have a stitching error"),
    ("stitching summary of Gujarat", "and errors?", SUMMARY, "GJ", "3 services have a stitching error"),
    ("stitching summary of Gujarat", "and partial and errors?", SUMMARY, "GJ", "50 of 200 sites are Partial (25%). 3 services have a stitching error"),
    ("stitching summary of Gujarat", "how many partial and errors in Bihar", SUMMARY, "BR", "Partial (25%). 3 services have a stitching error"),
    ("map view details of stitching in Gujarat", "and map view for Andhra Pradesh", BOQ, "AP", "Transport 437"),
    ("how many sites are stitched in Gujarat", "and user plane in North East", SUMMARY, "NE", "120 of 200 user plane sites are Stitched"),
])
async def test_a_short_next_question_loses_no_word(first, then, report, circle, says):
    """"OR" (Odisha) was cut out of "errors", "AP" out of "map", "NE" out of "plane": the follow-up left the page. And "errors" was not answered at all (28 Dec)."""
    reply, sent = await _ask(first, then)
    assert reply.report_id == report and sent[-1].circle == circle and says in reply.answer, (reply.agent, reply.answer)


@pytest.mark.anyio
@pytest.mark.parametrize("question, says", [
    ("average hops per path in stitching", "average number of hops"),
    ("stitching trend of last 3 months in Gujarat", "only its latest stitching"),
    ("how many sites were stitched yesterday in Gujarat", "only its latest stitching"),
    ("how many stitched microwave nodes in Gujarat", "by technology"),
])
async def test_what_netiq_does_not_have_is_said_plainly(question, says):
    reply, sent = await _ask(question)
    assert reply.status == "NO_MATCH" and says in reply.answer and not sent


@pytest.mark.anyio
@pytest.mark.parametrize("question, filters, columns", [
    ("VLAN mismatch in stitching in Gujarat", {"drillType": "VLAN Mismatch", "stitchingStatus": "PARTIAL"}, []),
    ("edge routing discrepancy in stitching in Gujarat", {"drillType": "Edge Routing Discrepancy"}, []),
    ("unassigned identifiers in stitching in Gujarat", {"drillType": "Unassigned Identifiers", "stitchingStatus": "UNRESOLVED"}, []),
    ("show low confidence stitching services in Gujarat", {"maxConfidenceScore": 79}, []),
    ("stitching report with confidence between 60 and 80 in Gujarat", {"minConfidenceScore": 60, "maxConfidenceScore": 80}, []),
    ("unresolved stitching where gateway IP is 10.1.1.1 in Gujarat", {"stitchingStatus": "UNRESOLVED"}, [("gatewayIp", "EQUALS", "10.1.1.1")]),
    ("stitching report where remarks contains VLAN in Gujarat", {}, [("remarks", "CONTAINS", "VLAN")]),
    ("stitching report where Z Node Name is empty in Gujarat", {}, [("zEndNodeName", "IS_EMPTY", None)]),
    ("stitching paths where vlan is 100 in Gujarat", {}, [("sourceVlan", "EQUALS", "100")]),
    ("stitched paths over UBR in Gujarat", {"stitchingStatus": "STITCHED"}, [("linkType", "CONTAINS", "UBR")]),
])
async def test_the_report_takes_every_filter_of_the_page(question, filters, columns):
    reply, sent = await _ask(question)
    assert reply.report_id == REPORT and sent, reply.answer
    assert {k: v for k, v in sent[0].filters.items() if k not in ("circle", "technology")} == filters
    assert [(c["key"], c["operator"], c.get("value")) for c in sent[0].column_filters] == columns
    _, body = report_request(sent[0], load_report_definition(REPORT)["api"], "GJ")
    assert body.get("drillType") == filters.get("drillType") and len(body.get("columns", [])) == len(columns)


@pytest.mark.anyio
async def test_two_circles_are_compared_and_a_status_needs_no_word_stitching():
    reply, sent = await _ask("stitching comparison of Gujarat and Rajasthan")
    assert sorted(q.circle for q in sent) == ["GJ", "RJ"] and "Rajasthan: 200 sites: 120 Stitched (60%)" in reply.answer
    for question, status in (("partial sites in Mumbai", "PARTIAL"), ("list of unresolved sites in Mumbai", "UNRESOLVED"),
                             ("unresolved services in Mumbai", "UNRESOLVED")):
        reply, sent = await _ask(question)
        assert reply.report_id == REPORT and (sent[-1].circle, sent[-1].filters["stitchingStatus"]) == ("MU", status)
    _, sent = await _ask("technology wise stitching in Gujarat and Rajasthan")  # one table: the circles add up
    reply, _ = await _ask("technology wise stitching in Gujarat and Rajasthan")
    assert len(sent) == 2 and "4G user plane: 380 sites, 232 Stitched, 12 Suggested" in reply.answer and len(reply.table.rows) == 5


@pytest.mark.anyio
@pytest.mark.parametrize("question, status, circle", [
    ("In the Stitching reports Total count of unresolved", "UNRESOLVED", None), ("In the Stitching reports Total count of Suggested", "SUGGESTED", None),
    ("total count of fully stitched in the stitching report of Gujarat", "STITCHED", "GJ"), ("stitching report count of partial", "PARTIAL", None)])
async def test_a_status_counted_in_the_report_is_the_reports_own_total(question, status, circle):
    reply, sent = await _ask(question)
    assert reply.report_id == REPORT and (sent[-1].filters["stitchingStatus"], sent[-1].circle) == (status, circle)
    assert "one hop of a path" in reply.answer and f"Status is {status.title()}" in reply.answer


@pytest.mark.anyio
async def test_a_status_after_the_report_or_the_summary_is_asked_of_netiq():
    """The filter on the answer shown (result_filter) reads "Partial" and "5G Sites" as columns, or counts the rows on the screen."""
    for status in ("unresolved", "partial"):
        reply, sent = await _ask("stitching report of Gujarat", f"only {status}")
        assert reply.report_id == REPORT and (sent[-1].circle, sent[-1].filters["stitchingStatus"]) == ("GJ", status.upper())
    reply, sent = await _ask("stitching report of Gujarat", "only partial", "what about Kerala")
    assert (sent[-1].circle, sent[-1].filters["stitchingStatus"]) == ("KL", "PARTIAL")
    for question, says in (("only partial", "50 of 200 sites are Partial"), ("show only stitched and partial", "120 of 200 sites are Stitched"),
                           ("only 5G", "200 5G sites")):
        reply, _ = await _ask("stitching summary of Gujarat", question)
        assert says in reply.answer, reply.answer
    reply, sent = await _ask("stitching report of Gujarat", "only 5G", "only partial", "next page")
    assert (sent[-1].page, sent[-1].filters["technology"], sent[-1].filters["stitchingStatus"]) == (1, "5G", "PARTIAL")
    reply, _ = await _ask("stitching report of Gujarat", "how many are partial")
    assert "50 of 200 sites are Partial" in reply.answer, reply.answer
    reply, _ = await _ask("stitching report of Gujarat", "show only service id and status")
    assert [c.label for c in reply.table.columns] == ["Service ID", "Status"]


@pytest.mark.anyio
@pytest.mark.parametrize("question, filters", [
    ("Edge routing discrepancy on L2/L3 hops in Punjab", {"drillType": "Edge Routing Discrepancy"}),  # NETIQ's list is about these hops
    ("where is the edge VLAN mismatch in Punjab", {"drillType": "VLAN Mismatch", "stitchingStatus": "PARTIAL"}),
    ("unassigned service node identifiers in Punjab", {"drillType": "Unassigned Identifiers", "stitchingStatus": "UNRESOLVED"}),
    ("low confidence services in Punjab", {"maxConfidenceScore": 79}),
    ("sites where stitching is pending in Punjab", {"stitchingStatus": "UNRESOLVED"}),
    ("why are sites unresolved in Punjab", {"stitchingStatus": "UNRESOLVED"}),
])
async def test_the_pages_own_lists_need_no_word_stitching(question, filters):
    reply, sent = await _ask(question)
    assert reply.report_id == REPORT and sent[-1].circle == "PB"
    assert {k: v for k, v in sent[-1].filters.items() if k != "circle"} == filters
    assert ("The Remarks column says why" in reply.answer) == question.startswith("why")
    assert not reply.applied_filters.get("columns")


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["Where is the edge VLAN mismatch?", "Why did stitching fail for service ID S123?",
                                      "stitched paths over UBR and microwave in Punjab"])
async def test_a_circle_is_not_needed_and_two_link_types_are_refused(question):
    reply, sent = await _ask(question)
    assert reply.report_id == REPORT
    if "UBR" in question:
        assert not sent and "one link type at a time" in reply.answer
    else:
        assert sent[-1].filters.get("drillType") == "VLAN Mismatch" or sent[-1].filters["site_ids"] == "S123"


def test_the_pages_numbers_answer_no_question_without_the_word_stitching():
    """"Stitching - Circle Wise" took "overall total count of RAN node inventory across all circles"."""
    from app.llms.report_selector import default_report_selector as selector
    for question in ("overall total count of RAN node inventory across all circles", "summary of all circles", "technology wise summary"):
        assert not str(selector.select_report(question).report_id).startswith("STITCHING"), question
    assert stitching_page.asked("What is the total number of AI-inferred sites?") is None  # a card of the RAN dashboard


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["is site BR0456 stitched", "why is site BR0456 not stitched", "stitching status of BR0456",
                                      "why is BR0456 partially stitched"])
async def test_one_site_gets_its_status_and_the_reason(question):
    reply, sent = await _ask(question)
    assert sent[-1].report_id == REPORT and sent[-1].filters["site_ids"] == "BR0456" and "stitchingStatus" not in sent[-1].filters
    assert "1 of its 2 services is Stitched, 1 is Partial" in reply.answer
    assert "4G user plane is Partial (confidence 72): VLAN not found on the next hop" in reply.answer


@pytest.mark.anyio
async def test_the_reports_own_records_and_other_reports_are_no_figure_of_the_page():
    reply, sent = await _ask("what is the total count of All circle stitching reports?")  # server, 24 Dec
    assert reply.report_id == REPORT and "records" in reply.answer
    for question in ("how many 4G cells in Bihar", "how many eNodeB in Bihar"):
        with contextlib.suppress(KeyError):  # the stand-in has only the stitching reports
            reply, sent = await _ask("how many sites are stitched in Gujarat", question)
            assert reply.report_id not in (BOQ, SUMMARY, TECH), question


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["What does Stitch % mean?", "What is service stitching?", "what is the meaning of suggested in stitching",
                                      "How does NETIQ calculate the stitch percentage?", "what is NOC insight?",
                                      "what logic is implemented for stitching", "explain the steps of 5G stitching"])
async def test_a_question_about_the_words_is_no_figure(question):
    _, sent = await _ask(question)
    assert not sent
