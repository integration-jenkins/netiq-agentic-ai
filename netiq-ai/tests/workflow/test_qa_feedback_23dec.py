"""The QA team's list of 22 Dec: each question as it was typed, on a stand-in NETIQ that really filters its records."""
import uuid

import pytest

from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext
from tests.fake_netiq import FakeNetiq
from tests.workflow.test_server_questions_16dec import _capture_knowledge_history, _model_says_greeting

# 80 cabinets in Assam, 300 in Gujarat; 30 of them were created on 20 Oct 2026
ROWS = [{"circle": "AS" if i < 80 else "GJ", "nodeId": f"N{i}", "nodeName": None if i % 10 == 0 else f"name {i}", "vendor": "Nokia",
         "createdDate": "2026-10-20T10:00:00+00:00" if i < 30 else "2026-11-20T10:00:00+00:00"} for i in range(380)]


async def _chat(*questions, netiq=None):
    netiq, service, sid = netiq or FakeNetiq(ROWS), chat_service_without_model(), uuid.uuid4().hex
    service.retrieval.http_client = netiq
    user = UserContext(username="qa-23dec", permitted_circles=["*"])
    replies = [await service.process_chat(ChatRequest(query=q, session_id=sid), user) for q in questions]
    return replies, netiq


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["Total count of Cabinet report", "how many records are in the cabinet report",
                                      "Total count of Cabinet report for All circle"])
@pytest.mark.parametrize("before", ["Cabinet report total count of AS circle", "RAN site report total count of AS circle"])
async def test_a_total_that_names_its_report_counts_every_circle(before, question):
    (_, reply), _ = await _chat(before, question)
    assert "380 records" in reply.answer and reply.report_id == "RAN_CABINET_HARDWARE"
    if "All" not in question:  # the circle asked before is not forgotten silently
        assert "in Assam" in reply.answer.split("380 records")[1]


@pytest.mark.anyio
async def test_the_total_after_a_circle_wise_count():
    (_, by_circle, total), _ = await _chat("Cabinet report total count of AS circle", "circle wise count of cabinet report",
                                           "Total count of Cabinet report")
    assert "Assam 80" in by_circle.answer and "380 records" in total.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["now show cabinet report", "and how many cabinets?", "how many cabinets are there in this circle?",
                                      "how many are there?"])
async def test_a_follow_up_still_keeps_the_circle(question):
    (_, reply), _ = await _chat("Cabinet report total count of AS circle", question)
    assert "80 records" in reply.answer and "Assam" in reply.answer


MANY = [{**ROWS[0], "nodeId": f"M{i}", "nodeName": None if i % 10 == 0 else f"name {i}", "circle": "GJ" if i % 2 else "PB",
         "cabinetName": f"C{i % 7}", "servingPlane": "OAM", "processed_at": None, "id": i} for i in range(1500)]


@pytest.mark.anyio
async def test_column_wise_counts_cover_every_record():
    (reply, gujarat), netiq = await _chat("column wise total count of cabinet report", "column wise count of cabinet report in Gujarat",
                                          netiq=FakeNetiq(MANY, ignores=["cabinetName"]))
    counts = {r["columnName"]: (r["nonEmptyCount"], r["emptyCount"]) for r in reply.table.rows}
    assert reply.status == "SUCCESS" and "has 1,500 records" in reply.answer
    assert counts["Node ID"] == (1500, 0) and counts["Node Name"] == (1350, 150)
    # NETIQ takes no notice of this one: said, never counted as "every record"
    assert "Cabinet Name" not in counts and "NETIQ can't count Cabinet Name" in reply.answer
    assert max(q.size for q in netiq.sent if not q.circle) <= 20  # NETIQ counts them: nothing is downloaded
    assert "in Gujarat has 750 records" in gujarat.answer


@pytest.mark.anyio
async def test_column_wise_counts_of_a_small_report_are_read_from_its_rows():
    (reply,), _ = await _chat("column wise count of cabinet report")
    counts = {r["columnName"]: (r["nonEmptyCount"], r["emptyCount"]) for r in reply.table.rows}
    assert counts["Node Name"] == (342, 38) and "has 380 records" in reply.answer


@pytest.mark.anyio
async def test_a_condition_on_a_column_is_never_dropped_silently():
    (unknown, filled), _ = await _chat("cabinet report where flavour is not empty", "cabinet report where node name is not empty")
    assert "no column called 'flavour'" in unknown.answer and "380" not in unknown.answer
    assert "342 records" in filled.answer


@pytest.mark.anyio
async def test_records_without_a_vendor():
    rows = [{**r, "vendorName": None if i < 7 else "Nokia"} for i, r in enumerate(ROWS)]
    (reply,), _ = await _chat("cabinet report where vendor is empty", netiq=FakeNetiq(rows))
    assert "7 records" in reply.answer and "380" not in reply.answer


def test_software_version_is_the_sw_version_column():
    from app.llms.column_conditions import column_names, find_condition
    names = column_names([{"dto_accessor": "swVersion", "ui_header": "SW Version"}])
    assert names["software version"] == names["sw version"] == "swVersion"
    cond = find_condition("MW nodes in Bihar where software version is not empty", names)
    assert (cond.said, cond.operator) == ("software version", "IS_NOT_EMPTY")
    assert find_condition("nodes where flavour is not filled", names).operator == "IS_EMPTY"


@pytest.mark.anyio
async def test_the_count_of_one_column():
    (filled, empty), _ = await _chat("What is the total count of node name column in cabinet report",
                                     "how many cabinets without node name")
    assert "342 records" in filled.answer and "Node Name has a value" in filled.answer
    assert "38 records" in empty.answer


@pytest.mark.anyio
async def test_column_names_include_what_a_newer_netiq_sends():
    (reply,), _ = await _chat("Give me a column name of cabinet report", netiq=FakeNetiq(MANY))
    names = [r["columnName"] for r in reply.table.rows]
    assert "Processed At" in names and "Serving Plane" in names and "Id" not in names and len(names) == len(set(names))
    assert "NETIQ also sends Serving Plane." in reply.answer


@pytest.mark.anyio
async def test_column_names_without_an_answer_from_netiq_are_still_listed():
    class Down(FakeNetiq):
        async def execute_report_query(self, *args, **kwargs):
            from src.adapters.netiq_http.client import BackendTimeoutError
            raise BackendTimeoutError("no answer")
    (reply,), _ = await _chat("column names of RAN site report", netiq=Down([]))
    assert reply.status == "SUCCESS" and "Site ID" in reply.answer and "also sends" not in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", [
    "What is the total record count in the Cabinet Report after applying Created Date = 20 October 2026",
    "What is the total record count in the Cabinet Report after applying the Created Date = 20 Oct 2026 filter?",
    "total record count in Cabinet Report with Created Date = 20 Oct 2026 filter",
    "Cabinet report count after filtering created date 20 Oct 2026",
    "In cabinet report under created date column total count of 20 Oct 2026",
    "How many records are available in the Cabinet Report for 20 October 2026",
    "cabinet report total count created date: 20-10-2026"])
async def test_the_count_of_one_created_date(question):
    (reply,), _ = await _chat(question)
    assert reply.report_id == "RAN_CABINET_HARDWARE" and "30 records" in reply.answer and "20 Oct 2026" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["what are the disadvantage of NETIQ?", "drawbacks of netiq", "cons of this tool"])
async def test_the_disadvantages_of_netiq_come_from_the_documents(question, monkeypatch):
    seen = _capture_knowledge_history(monkeypatch)
    (_, reply, about), _ = await _chat("Hello", question, "about tool")
    assert reply.agent == about.agent == "KNOWLEDGE_AGENT" and len(seen) == 2


@pytest.mark.anyio
async def test_the_model_calling_a_follow_up_small_talk_does_not_repeat_the_greeting(monkeypatch):
    _capture_knowledge_history(monkeypatch)
    service, user, sid = chat_service_without_model(), UserContext(username="qa-23dec", permitted_circles=["*"]), uuid.uuid4().hex
    _model_says_greeting(service, "about tool")
    first, reply = [await service.process_chat(ChatRequest(query=q, session_id=sid), user)
                    for q in ("what are the disadvantage of NETIQ?", "about tool")]
    assert first.agent == reply.agent == "KNOWLEDGE_AGENT"
