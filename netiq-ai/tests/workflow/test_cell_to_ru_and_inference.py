"""NETIQ has two reports called "Cell-to-RU Link Audit": the Network Health Scorecard's, and the AI Insights Engine's with its
suggested radio units. And the AI's own cases (AI inferred sites, nodes, cells) are figures of the dashboard's AI Inference box,
while every site, node or cell is the engine's Site, Node or Cell Inference list. "AI" in the question decides (24 Dec)."""
import functools
import uuid

import pytest

from app.llms.report_selector import default_report_selector
from app.orchestrator.dashboard import inference_list
from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.client import report_request
from src.schemas.chat import ChatRequest
from src.schemas.reports import ReportQuery
from src.schemas.user import UserContext
from src.settings.loader import load_report_definition
from tests.workflow.test_dashboard_kpis import Netiq as Dashboards

AUDIT, AI = "AUDIT_CELL_RU_MAPPING", "AI_CELL_TO_RU_LINK_AUDIT"
SITES = [{"circle": c, "siteIdPred": f"S{i}", "vendor": "Nokia" if i % 2 else "ZTE",
          "remark": "Predicted Site ID and Cell nomenclature variations observed." if i % 10 == 0 else "Site ID correct - no issue."}
         for i, c in enumerate(["KL"] * 30 + ["PB"] * 50)]
NAMES = [{"circle": "KL", "vendor": "Nokia", "currentName": f"N{i}", "namingStatus": "NON_UNIFORM" if i % 4 == 0 else "CORRECT"} for i in range(40)]
ROWS = {AUDIT: [{"circle": "KL", "nodeId": f"N{i}", "mappingStatus": "RRU Mapping Failed"} for i in range(12)],
        AI: [{"circle": "KL", "nodeId": f"N{i}", "suggestedRuProductName": "X"} for i in range(21)],
        "STITCHING_END_TO_END_SERVICE_REPORT": [{"circle": "KL", "ranSiteId": "S1", "confidenceScore": 50}],
        "AI_SITE_INFERENCE": SITES, "AI_NODE_INFERENCE": NAMES, "AI_CELL_INFERENCE": NAMES * 2}


class Netiq(Dashboards):
    async def execute_report_query(self, query, user_permitted_circles=None, correlation_id=None):
        if query.report_id not in ROWS:
            return await super().execute_report_query(query)
        self.rows = ROWS[query.report_id]
        return await super(Dashboards, self).execute_report_query(query)


@functools.cache
def _service():
    return chat_service_without_model()


async def _chat(*questions):
    netiq, service, sid = Netiq([]), _service(), uuid.uuid4().hex
    service.retrieval.http_client = netiq
    user = UserContext(username="ru", permitted_circles=["*"])
    return [await service.process_chat(ChatRequest(query=q, session_id=sid), user) for q in questions], netiq


@pytest.mark.parametrize("question, report", [
    ("Total count of Cell-to-RU link audit", AUDIT), ("total count of RAN cell_to_RU mapping", AUDIT),
    ("In the RAN reports total count of cell_to_RU link Audit mapping", AUDIT), ("cell to RU mapping report of Punjab", AUDIT),
    ("cells to RRU link audit", AUDIT), ("Cell RU mapping audit", AUDIT), ("network health scorecard cell to RU link audit", AUDIT),
    ("cells with missing RU mapping in Gujarat", AUDIT), ("AI RU mapping for cells", AI),
    ("circle wise cell to radio unit mapping count", AUDIT), ("RU to cell mapping count", AUDIT),
    ("total count of AI cell to RU link audit", AI), ("AI cell to RU audit count", AI), ("cell to RU auto suggest report", AI),
    ("suggested RU for cells in cell to RU audit", AI), ("cell to RU link audit in AI insights engine", AI),
    ("AI cell to RU summary", "AI_CELL_TO_RU_SUMMARY"),
])
def test_ai_in_the_question_picks_the_cell_to_ru_report(question, report):
    assert default_report_selector.select_report(question).report_id == report


@pytest.mark.anyio
async def test_cell_to_ru_in_a_chat():
    (ai, audit, again, circle), _ = await _chat("total count of AI cell to RU link audit", "total count of cell to RU link audit",
                                                "and the AI one?", "without AI")
    assert (ai.report_id, audit.report_id, again.report_id, circle.report_id) == (AI, AUDIT, AI, AUDIT)
    assert "21 records" in ai.answer and "12 records" in audit.answer and "RAN - Cell-to-RU Link Audit" in audit.answer
    (_, other), netiq = await _chat("cell to RU link audit of Kerala", "what about AI")
    assert other.report_id == AI and netiq.sent[-1].circle == "KL"
    (_, other), netiq = await _chat("cell to RU link audit of Kerala", "and the AI one for North East")  # "NE" is in "one"
    assert other.report_id == AI and netiq.sent[-1].circle == "NE"


@pytest.mark.parametrize("question, report", [
    ("total count of site inference reports", "AI_SITE_INFERENCE"), ("total count of node inference", "AI_NODE_INFERENCE"),
    ("how many records in cell inference", "AI_CELL_INFERENCE"), ("total sites in AI inference", "AI_SITE_INFERENCE"),
    ("AI inference total nodes", "AI_NODE_INFERENCE"), ("total number of cells in AI insights engine", "AI_CELL_INFERENCE"),
    ("Show the AI site inference report for Delhi", "AI_SITE_INFERENCE"), ("site inference of Kerala", "AI_SITE_INFERENCE"),
    ("total count of AI inferred sites", None), ("AI predicted cells count", None), ("total count of AI inference sites", None),
    ("correct sites in AI inference", None), ("node inference prediction accuracy", None), ("AI inference count", None),
    ("total sites on the AI inference card of the RAN dashboard", None), ("what is site inference?", None), ("total sites in Kerala", None),
])
def test_every_site_is_the_list_and_the_ai_ones_are_the_box(question, report):
    assert inference_list(question) == report


@pytest.mark.anyio
async def test_inference_in_a_chat():
    (every, ai, total), netiq = await _chat("total count of site inference reports", "and AI inferred ones?", "and total sites?")
    assert "There are 80 records in AI - Site Inference" in every.answer
    assert ai.answer.startswith("On NETIQ's RAN dashboard, AI Inferred Sites is 30") and total.report_id == "AI_SITE_INFERENCE"
    (here, vendor, wise), _ = await _chat("total nodes in AI inference in Kerala", "only Nokia", "circle wise site inference count")
    assert "40 records" in here.answer and vendor.status == "SUCCESS" and len(wise.table.rows) >= 2


@pytest.mark.anyio
async def test_a_list_of_the_ai_inferred_ones_holds_only_those():
    """NETIQ opens the same list with only those cases when the box is clicked."""
    (sites,), netiq = await _chat("show me the AI inferred sites of Punjab")
    assert sites.report_id == "AI_SITE_INFERENCE" and "5 records" in sites.answer, sites.answer
    (nodes,), _ = await _chat("list of AI predicted nodes")
    assert nodes.report_id == "AI_NODE_INFERENCE" and "10 records" in nodes.answer, nodes.answer


def test_the_inference_lists_are_asked_as_netiqs_screen_asks():
    for report, path in (("AI_SITE_INFERENCE", "/api/ai/TOTAL_SITES"), ("AI_NODE_INFERENCE", "/api/ai/NODE_INFERENCE"),
                         ("AI_CELL_INFERENCE", "/api/ai/CELL_INFERENCE")):
        api = load_report_definition(report)["api"]
        _, body = report_request(ReportQuery(report_id=report, filters={"vendor": "Nokia"}), api, "KL")
        assert api["path"] == path and body["circle"] == body["filters"]["circle"] == "KL"
        by_column = [{"key": "vendor", "operator": "EQUALS", "value": "Nokia"}]  # NETIQ ignores filters.vendor on two of them
        assert (body["filters"].get("vendor"), body["columns"]) == (("Nokia", []) if report == "AI_SITE_INFERENCE" else (None, by_column))


@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [
    ("total count of duplicate nodes in AI inference", "AI_DUPLICATE_NODE_IDS"), ("AI duplicate 4G cells count", "AI_DUPLICATE_CELL_NAMES"),
    ("total count of technology upgrade in AI inference", "UPGRADE"),
    ("GPS imputation count in AI inference", "GPS_IMPUTATION"), ("missing prediction count in AI inference", "MISSING"),
    ("baseline audit count in AI inference", "BASELINE")])
async def test_the_other_tabs_of_the_ai_insights_engine(question, report):
    assert report in str((await _chat(question))[0][0].report_id)


@pytest.mark.anyio
async def test_a_condition_on_an_inference_list_is_asked_of_netiq():
    """"where remark is empty" was dropped: "inference" was read as the dashboard's card."""
    (empty, missing), netiq = await _chat("site inference where remark is empty", "missing cell to RU count")
    condition = next(s for s in netiq.sent if s.report_id == "AI_SITE_INFERENCE").column_filters[0]
    assert (condition["key"], condition["operator"]) == ("remark", "IS_EMPTY") and "Remark is empty" in empty.answer
    assert missing.report_id == AUDIT and "12 records" in missing.answer


@pytest.mark.anyio
async def test_confidence_stays_the_stitching_score():
    """The AI's duplicates have a Confidence column too: a stitching question still means NETIQ's own score filter."""
    (first, again), netiq = await _chat("stitching paths with confidence < 80%", "what about confidence below 60")
    assert (first.status, again.status) == ("SUCCESS", "SUCCESS")
    assert [q.filters.get("maxConfidenceScore") for q in netiq.sent] == [79, 59]


@pytest.mark.anyio
async def test_two_circles_of_an_inference_list_are_compared():
    (reply,), _ = await _chat("compare site inference of Punjab and Haryana")
    assert reply.report_id == "AI_SITE_INFERENCE" and "Haryana" in reply.answer and "Punjab" in reply.answer and reply.status == "SUCCESS"


@pytest.mark.anyio
async def test_the_ais_duplicates_and_the_audits():
    (asked, picked, audit), netiq = await _chat("total count of duplicates in AI inference", "duplicate cell names", "duplicate 4G cells count")
    assert asked.status == "AMBIGUOUS" and "'AI - Duplicate Node IDs'" in asked.answer and "'AI - Duplicate Cell Names'" in asked.answer
    assert (picked.report_id, audit.report_id) == ("AI_DUPLICATE_CELL_NAMES", "AUDIT_DUPLICATE_4G_CELL")
    _, body = report_request(ReportQuery(report_id="AI_DUPLICATE_CELL_NAMES", filters={"technology": "4G"}),
                             load_report_definition("AI_DUPLICATE_CELL_NAMES")["api"], "KL")
    assert body["filters"] == {"tech": "4G", "circle": "KL", "reportType": "DUPLICATE_CELL"}
