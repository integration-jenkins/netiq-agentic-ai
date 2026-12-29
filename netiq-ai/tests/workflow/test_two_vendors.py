"""Two vendors in one question (QA, 29 Dec: "show Nokia and Ericsson 4G nodes in Delhi" asked for one of them). NETIQ's filter
takes one vendor, so each vendor is asked on its own and the answers are joined, as with circles."""
import json
from unittest import mock

import httpx
import pytest

import src.api.routes.export as export_mod
from app.orchestrator.result_filter import split_question
from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.allowed_api import AllowlistPolicy
from src.adapters.netiq_http.client import NetIQHttpClient
from src.schemas.chat import ChatRequest
from src.schemas.reports import ReportQuery
from src.schemas.user import UserContext
from src.settings.env import ApiMode
from src.tools.data_extraction.retrieval import ReportRetrievalService

NODES = {("DL", "Nokia"): 70, ("DL", "Ericsson"): 3, ("BR", "Nokia"): 2, ("BR", "Samsung"): 5}


def _netiq(sent: list, fails: str | None = None, vendor_in_rows: bool = False) -> NetIQHttpClient:
    """A NETIQ whose node report filters by one circle and one vendor, and doesn't send the vendor back."""
    def handler(request):
        body = json.loads(request.content)
        f, page, size = body["filters"], body["page"], body["size"]
        sent.append((f.get("circle"), f.get("vendor"), page))
        if f.get("vendor") == fails:
            return httpx.Response(500, text="boom")
        total = sum(n for (c, v), n in NODES.items() if f.get("circle") in (None, c) and f.get("vendor") in (None, v))
        rows = [{"nodeId": f"{f.get('vendor')}-{i}", "circle": f.get("circle"), **({"vendor": "as NETIQ says"} if vendor_in_rows else {})}
                for i in range(page * size, min(total, (page + 1) * size))]
        return httpx.Response(200, json={"success": True, "data": rows, "total": total, "pagination": {"page": page, "size": size, "totalRecords": total}, "hasNext": (page + 1) * size < total})
    return NetIQHttpClient(mode=ApiMode.LIVE, allowlist_policy=AllowlistPolicy(), transport=httpx.MockTransport(handler))


async def _chat(*questions, circles=("*",), fails=None):
    service, sent = chat_service_without_model(), []
    user = UserContext(username="two_vendors", permitted_circles=list(circles))
    replies = []
    with mock.patch.object(service.retrieval, "http_client", _netiq(sent, fails)):
        for q in questions:
            replies.append(await service.process_chat(ChatRequest(query=q, session_id=f"s-2v-{id(service)}"), user))
    return replies, sent


@pytest.mark.anyio
async def test_both_vendors_come_in_one_answer():
    (reply,), sent = await _chat("show Nokia and Ericsson 4G nodes in Delhi")
    assert reply.status == "SUCCESS" and reply.report_id == "RAN_ENODEB", reply.answer
    assert "(only Nokia and Ericsson): 73 records in total" in reply.answer and "Nokia 70, Ericsson 3." in reply.answer
    assert {(c, v) for c, v, _ in sent} == {("DL", "Nokia"), ("DL", "Ericsson")}
    assert reply.applied_filters["vendor"] == ["Nokia", "Ericsson"]
    assert {r["vendor"] for r in reply.table.rows} == {"Nokia"} and "Vendor" in [c.label for c in reply.table.columns]


@pytest.mark.anyio
async def test_the_next_page_runs_on_into_the_next_vendor():
    (_, second), _ = await _chat("show Nokia and Ericsson 4G nodes in Delhi", "next page")
    vendors = [r["vendor"] for r in second.table.rows]
    assert vendors == ["Nokia"] * 20 + ["Ericsson"] * 3


@pytest.mark.anyio
async def test_a_vendor_without_records_is_said():
    (reply,), _ = await _chat("show Nokia and ZTE 4G nodes in Delhi")
    assert "Nokia 70, ZTE 0." in reply.answer


@pytest.mark.anyio
async def test_only_one_of_them_afterwards():
    (_, one), _ = await _chat("show Nokia and Ericsson 4G nodes in Delhi", "only Ericsson")
    assert "(only Ericsson)" in one.answer and one.applied_filters["vendor"] == "Ericsson", one.answer


@pytest.mark.anyio
async def test_two_circles_and_two_vendors():
    (reply,), sent = await _chat("show Nokia and Samsung 4G nodes in Delhi and Bihar")
    assert "Nokia 72, Samsung 5." in reply.answer and len({(c, v) for c, v, _ in sent}) == 4


@pytest.mark.anyio
async def test_circle_wise_and_side_by_side_counts():
    (by_circle, versus), sent = await _chat("circle wise Nokia and Ericsson 4G nodes in Delhi and Bihar", "how many Nokia and Ericsson 4G nodes in Delhi")
    assert by_circle.status == versus.status == "SUCCESS", (by_circle.answer, versus.answer)
    assert "73" in by_circle.answer and "70" in versus.answer and "3" in versus.answer
    assert all(isinstance(v, str) for _, v, _ in sent)  # NETIQ reads a list as one name and finds nothing


@pytest.mark.anyio
async def test_a_vendor_that_does_not_answer_is_no_half_answer():
    (reply,), _ = await _chat("show Nokia and Ericsson 4G nodes in Delhi", fails="Ericsson")
    assert reply.status != "SUCCESS" and "Nokia 70" not in reply.answer


@pytest.mark.anyio
async def test_a_user_with_two_circles_stays_in_them():
    (reply,), sent = await _chat("show Nokia and Samsung 4G nodes", circles=("BR", "GJ"))
    assert {c for c, *_ in sent} == {"BR", "GJ"} and "Nokia 2, Samsung 5." in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question, words", [
    ("Nokia and Ericsson node count on RAN dashboard", "one vendor at a time"),  # its tiles can't be added up
    ("Show MW nodes of Nokia and ZTE in BR", "only Nokia and ZTE"),  # NETIQ doesn't filter this report by vendor
])
async def test_where_two_vendors_do_not_work_it_is_said(question, words):
    (reply,), sent = await _chat(question)
    assert reply.status == "NO_MATCH" and words in reply.answer and not sent, reply.answer


@pytest.mark.anyio
async def test_the_excel_file_has_every_record_of_both(monkeypatch):
    sent = []
    service = ReportRetrievalService(http_client=_netiq(sent))
    query = ReportQuery(report_id="RAN_ENODEB", circle="DL", filters={"vendor": ["Nokia", "Ericsson"]})
    rows = [r async for page in service.every_page(query, ["*"]) for r in page]
    assert [r["vendor"] for r in rows] == ["Nokia"] * 70 + ["Ericsson"] * 3
    result = mock.Mock(mode="LIVE", report_id="RAN_ENODEB", total_records=73, rows=rows[:50], has_next=True, circle="DL",
                       applied_filters={"vendor": ["Nokia", "Ericsson"]}, result_id="r")
    own_file = mock.AsyncMock(side_effect=AssertionError("NETIQ's own file takes one vendor"))
    monkeypatch.setattr(export_mod._netiq, "export_report_file", own_file)
    assert await export_mod._netiq_file(result, ["*"]) is None and not own_file.called


@pytest.mark.anyio
async def test_the_vendor_netiq_sends_is_kept():
    page = await ReportRetrievalService(http_client=_netiq([], vendor_in_rows=True)).get_single_page(
        ReportQuery(report_id="RAN_ENODEB", circle="DL", filters={"vendor": ["Nokia", "Ericsson"]}, size=100), ["*"])
    assert {r["vendor"] for r in page.data} == {"as NETIQ says"} and page.vendor_totals == {"Nokia": 70, "Ericsson": 3}


@pytest.mark.anyio
@pytest.mark.parametrize("question", [
    "4G nodes in Delhi without Nokia", "4G nodes not of Nokia and Ericsson in Delhi", "4G nodes in Delhi other than Nokia and Ericsson",
    "show 4G nodes except Nokia in Delhi", "Nokia ko chhod kar Delhi ke 4G nodes", "Nokia ke alawa Delhi ke 4G nodes"])
async def test_a_vendor_to_leave_out_is_never_shown_alone(question):
    """It showed only Nokia: the opposite."""
    (reply,), sent = await _chat(question)
    assert reply.status == "NO_MATCH" and "leave" in reply.answer, reply.answer
    assert not sent or question.startswith("show 4G nodes except")  # read first, to see whether the rows name the vendor


@pytest.mark.parametrize("question, parts", [
    ("show MW nodes except Nokia in Bihar", ("show MW nodes in Bihar", "except Nokia")),  # it left Bihar out as well
    ("MW nodes excluding Nokia and ZTE of Punjab", ("MW nodes of Punjab", "excluding Nokia and ZTE")),
    ("MW nodes in Bihar except Nokia", ("MW nodes in Bihar", "except Nokia"))])
def test_the_circle_after_the_vendor_is_kept(question, parts):
    assert split_question(question) == parts


@pytest.mark.anyio
async def test_leaving_a_vendor_out_of_the_rows_shown_still_works():
    (_, reply), _ = await _chat("show Nokia and Ericsson 4G nodes in Delhi", "except Nokia")
    assert "Vendor is not Nokia" in reply.answer, reply.answer
