"""Report retrieval tool (no AI model): every page, only the asked columns, the user's own circles, no data = empty."""
import pytest

from src.adapters.netiq_http.client import BackendTimeoutError, NetIQHttpClient
from src.schemas.reports import ReportPage, ReportPagination, ReportQuery, ReportSource, ReportStatus
from src.security.circle_access import UnauthorizedCircleError
from src.settings.env import ApiMode
from src.tools.data_extraction.retrieval import ReportRetrievalService, UnknownColumnError


class _NetIQ:
    """NETIQ with `counts[circle]` ghost nodes per circle, paged like the real API."""

    def __init__(self, **counts: int) -> None:
        self.counts, self.asked = counts, []

    async def execute_report_query(self, query, user_permitted_circles=None, correlation_id=None):
        self.asked.append(query)
        n, start = self.counts.get(query.circle or "ALL", 0), query.page * query.size
        data = [{"nodeId": f"{query.circle}{i}", "nodeName": f"node {i}", "Circle": query.circle, "vendor": "Nokia"}
                for i in range(start, min(n, start + query.size))]
        return ReportPage(
            reportId=query.report_id, domain="RAN", circle=query.circle, data=data,
            pagination=ReportPagination(page=query.page, size=query.size, returnedRecords=len(data), totalRecords=n,
                                        hasNext=start + query.size < n),
            source=ReportSource(apiId="netiq", reportCode="node-report", endpoint="/api/nodes/reports/node-report"))


def _ghost(**kw) -> ReportQuery:
    return ReportQuery(report_id="RAN_GHOST_NODE", **kw)


@pytest.mark.anyio
async def test_a_user_with_two_circles_gets_both_in_one_answer():
    netiq = _NetIQ(BR=3, GJ=2)
    page = await ReportRetrievalService(netiq).get_single_page(_ghost(size=50), user_permitted_circles=["BR", "GJ"])
    assert [r["nodeId"] for r in page.data] == ["BR0", "BR1", "BR2", "GJ0", "GJ1"]
    assert page.pagination.totalRecords == 5 and page.pagination.hasNext is False and page.circle is None
    assert {q.circle for q in netiq.asked} == {"BR", "GJ"}  # NETIQ is never asked for every circle


@pytest.mark.anyio
async def test_pages_run_on_from_one_circle_into_the_next():
    service = ReportRetrievalService(_NetIQ(BR=3, GJ=4))
    pages = [await service.get_single_page(_ghost(page=p, size=2), user_permitted_circles=["BR", "GJ"])
             for p in range(4)]
    assert [[r["nodeId"] for r in p.data] for p in pages] == [["BR0", "BR1"], ["BR2", "GJ0"], ["GJ1", "GJ2"], ["GJ3"]]
    assert [p.pagination.hasNext for p in pages] == [True, True, True, False]
    assert {p.pagination.totalRecords for p in pages} == {7}


@pytest.mark.anyio
async def test_reading_every_page_shares_the_row_limit_across_circles():
    page = await ReportRetrievalService(_NetIQ(BR=30, GJ=30)).retrieve_bounded_dataset(
        _ghost(size=10), max_records=40, user_permitted_circles=["BR", "GJ"])
    assert len(page.data) == 40 and page.status == ReportStatus.PARTIAL
    assert page.pagination.totalRecords == 60 and page.pagination.hasNext is True
    assert [r["Circle"] for r in page.data].count("GJ") == 10


@pytest.mark.anyio
async def test_reading_every_page_of_every_circle_is_complete_when_it_fits():
    page = await ReportRetrievalService(_NetIQ(BR=25, GJ=7)).retrieve_bounded_dataset(
        _ghost(size=10), user_permitted_circles=["BR", "GJ"])
    assert len(page.data) == 32 and page.status == ReportStatus.SUCCESS and page.pagination.hasNext is False


@pytest.mark.anyio
@pytest.mark.parametrize("read", ["one page", "every page"])
async def test_no_data_in_any_circle_is_an_empty_result_not_an_error(read):
    service = ReportRetrievalService(_NetIQ(BR=0, GJ=0))
    get = service.get_single_page if read == "one page" else service.retrieve_bounded_dataset
    page = await get(_ghost(), user_permitted_circles=["BR", "GJ"])
    assert page.status == ReportStatus.EMPTY and page.data == [] and page.pagination.totalRecords == 0


@pytest.mark.anyio
@pytest.mark.parametrize("circles, query, sent", [
    (["BR"], _ghost(), [None]),  # one circle: NETIQ's client fills it in
    (["*"], _ghost(), [None]),  # every circle: one call, PAN India
    (["BR", "GJ"], _ghost(circle="GJ"), ["GJ"]),  # a named circle: only that one
])
async def test_one_circle_all_circles_or_a_named_circle_is_one_call(circles, query, sent):
    netiq = _NetIQ(ALL=2, BR=2, GJ=2)
    await ReportRetrievalService(netiq).get_single_page(query, user_permitted_circles=circles)
    assert [q.circle for q in netiq.asked] == sent


@pytest.mark.anyio
@pytest.mark.parametrize("asked, keys", [
    (["Node ID", "node name"], ["nodeId", "nodeName"]),  # the header NETIQ shows
    (["nodeName", "circle"], ["nodeName", "Circle"]),  # NETIQ's field name; the circle under its shown name
    (["node names"], ["nodeName"]),  # said in the plural
    (["Node ID", "node id"], ["nodeId"]),  # asked twice: once
])
async def test_only_the_asked_columns_come_back_in_the_asked_order(asked, keys):
    page = await ReportRetrievalService(_NetIQ(BR=3)).get_single_page(_ghost(circle="BR", columns=asked),
                                                                      user_permitted_circles=["*"])
    assert [list(r) for r in page.data] == [keys] * 3


@pytest.mark.anyio
async def test_a_column_the_report_does_not_have_is_a_clear_error():
    with pytest.raises(UnknownColumnError, match="banana.*RAN - Ghost Node"):
        await ReportRetrievalService(_NetIQ(BR=3)).get_single_page(_ghost(circle="BR", columns=["banana"]),
                                                                   user_permitted_circles=["*"])


@pytest.mark.anyio
async def test_columns_are_picked_on_the_mock_report_too():
    client = NetIQHttpClient(mode=ApiMode.MOCK)
    page = await ReportRetrievalService(client).get_single_page(
        ReportQuery(report_id="RAN_CELL_4G", circle="BR", columns=["Cell Name", "Circle"]), user_permitted_circles=["BR"])
    await client.close()
    assert page.data and all(list(r) == ["cellName", "Circle"] for r in page.data)


@pytest.mark.anyio
async def test_the_circles_a_question_names_are_asked_one_by_one_and_joined():
    netiq = _NetIQ(PB=3, HR=2, ALL=99)
    page = await ReportRetrievalService(netiq).get_single_page(_ghost(circles=["PB", "HR"]), user_permitted_circles=["*"])
    assert [q.circle for q in netiq.asked] == ["PB", "HR"] and page.pagination.totalRecords == 5 and len(page.data) == 5
    every = await ReportRetrievalService(_NetIQ(PB=3, HR=2)).retrieve_bounded_dataset(
        _ghost(circles=["PB", "HR"]), user_permitted_circles=["*"])
    assert len(every.data) == 5 and every.status == ReportStatus.SUCCESS


@pytest.mark.anyio
async def test_a_named_circle_the_user_may_not_see_is_refused():
    client = NetIQHttpClient(mode=ApiMode.MOCK)
    with pytest.raises(UnauthorizedCircleError):
        await ReportRetrievalService(client).get_single_page(ReportQuery(report_id="RAN_CELL_4G", circles=["BR", "DL"]),
                                                             user_permitted_circles=["BR"])
    await client.close()


class _Failing(_NetIQ):
    def __init__(self, failing, error=BackendTimeoutError, **counts):
        super().__init__(**counts)
        self.failing, self.error = failing, error

    async def execute_report_query(self, query, user_permitted_circles=None, correlation_id=None):
        if query.circle in self.failing:
            self.asked.append(query)
            raise self.error("no answer")
        return await super().execute_report_query(query)


@pytest.mark.anyio
async def test_a_circle_that_does_not_answer_is_named_and_the_others_are_shown():
    service = ReportRetrievalService(_Failing(["GJ"], BR=3, GJ=2, PB=1))
    page = await service.get_single_page(_ghost(size=50, skip_failed_circles=True), user_permitted_circles=["BR", "GJ", "PB"])
    assert page.failed_circles == ["GJ"] and page.status == ReportStatus.PARTIAL
    assert [r["Circle"] for r in page.data] == ["BR"] * 3 + ["PB"] and page.pagination.totalRecords == 4


@pytest.mark.anyio
@pytest.mark.parametrize("failing", [["BR", "GJ"], ["BR", "GJ", "PB", "AS"]])
async def test_no_circle_answers_or_too_many_fail_is_an_error(failing):
    netiq = _Failing(failing, BR=1, GJ=1, PB=1, AS=1, KL=1)
    circles = ["BR", "GJ"] if len(failing) == 2 else ["BR", "GJ", "PB", "AS", "KL"]
    with pytest.raises(BackendTimeoutError):
        await ReportRetrievalService(netiq).get_single_page(_ghost(size=5, skip_failed_circles=True), user_permitted_circles=circles)
    assert len(netiq.asked) <= 3  # NETIQ is down: stop, don't wait for every circle


@pytest.mark.anyio
async def test_a_file_never_leaves_a_circle_out():
    service = ReportRetrievalService(_Failing(["GJ"], BR=3, GJ=2))
    with pytest.raises(BackendTimeoutError):
        await service.retrieve_bounded_dataset(_ghost(size=50, skip_failed_circles=True), user_permitted_circles=["BR", "GJ"])


@pytest.mark.anyio
async def test_a_refused_circle_is_never_skipped():
    service = ReportRetrievalService(_Failing(["GJ"], error=UnauthorizedCircleError, BR=3))
    with pytest.raises(UnauthorizedCircleError):
        await service.get_single_page(_ghost(size=50, skip_failed_circles=True), user_permitted_circles=["BR", "GJ"])
