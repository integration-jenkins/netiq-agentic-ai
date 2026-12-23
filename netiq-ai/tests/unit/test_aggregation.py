"""Counts, group-by, top-N and comparisons in Pandas (src/tools/data_extraction/aggregation.py). NETIQ sends a few rows at
a time, so a big report is split by asking NETIQ for its own total of each value; the numbers must add up or none is given."""
from collections import Counter

import pandas as pd
import pytest

from src.adapters.netiq_http.client import BackendTimeoutError
from src.schemas.reports import ReportQuery
from src.tools.data_extraction.aggregation import (
    BLANK, OTHER, CannotCountError, ReportAggregator, count_by_field, number_summary, rank, side_by_side, value_counts, with_share)
from src.tools.data_extraction.retrieval import ReportRetrievalService
from tests.fake_netiq import FakeNetiq, nodes


def _counts(split):
    return {r["value"]: r["recordCount"] for r in split.counts.to_dict("records")}


def _aggregator(netiq):
    return ReportAggregator(ReportRetrievalService(netiq))


def _query(**kw):
    return ReportQuery(report_id="MW_UBR_NODE_INVENTORY", **kw)


# ---- Pandas only
def test_value_counts_biggest_first_with_blanks_together():
    rows = [{"v": "B"}, {"v": "A"}, {"v": "A"}, {"v": None}, {"v": " "}, {"v": "NA"}, {}]
    assert value_counts(rows, "v").to_dict("records") == [
        {"value": BLANK, "recordCount": 4}, {"value": "A", "recordCount": 2}, {"value": "B", "recordCount": 1}]
    assert count_by_field(rows, "v") == [{"value": "A", "recordCount": 2}, {"value": "B", "recordCount": 1}, {"value": "NA", "recordCount": 1}]
    assert value_counts([], "v").empty


def test_rank_leaves_blanks_out_and_keeps_ties():
    counts = pd.DataFrame({"value": ["A", BLANK, "B", "C", "D"], "recordCount": [9, 8, 5, 5, 1]})
    assert list(rank(counts, 2)["value"]) == ["A", "B", "C"]  # B and C are level: neither is dropped
    assert list(rank(counts, 1, ascending=True)["value"]) == ["D"]


def test_share_is_of_every_record():
    counts = pd.DataFrame({"value": ["A", "B"], "recordCount": [2, 1]})
    assert list(with_share(counts, 3)["sharePercent"]) == [66.7, 33.3]
    assert list(with_share(counts.assign(recordCount=0), 0)["sharePercent"]) == [0.0, 0.0]


def test_number_summary_weighs_each_value_by_its_records():
    counts = pd.DataFrame({"value": ["100", "400", BLANK], "recordCount": [3, 1, 6]})
    assert number_summary(counts) == {"records": 4, "blank": 6, "sum": 700, "average": 175, "maximum": 400, "minimum": 100,
                                      "approximate": False}
    assert number_summary(pd.DataFrame({"value": ["501 - 1000", "5"], "recordCount": [1, 1]})) is None
    about = number_summary(pd.DataFrame({"value": ["~700", "~100 Mbps"], "recordCount": [1, 1]}))  # NETIQ's own "about"
    assert about["average"] == 400 and about["approximate"]


def test_side_by_side_fills_a_missing_value_with_0():
    a, b = pd.DataFrame({"value": ["A", "B"], "recordCount": [3, 1]}), pd.DataFrame({"value": ["A"], "recordCount": [5]})
    assert side_by_side({"GJ": a, "KL": b}).to_dict("records") == [
        {"value": "A", "GJ": 3, "KL": 5, "difference": -2}, {"value": "B", "GJ": 1, "KL": 0, "difference": 1}]


# ---- split a NETIQ report by a column
@pytest.mark.anyio
@pytest.mark.parametrize("field", ["vendor", "nodeType", "hopCapacity"])
@pytest.mark.parametrize("circle", [None, "GJ"])
async def test_a_big_report_is_counted_by_netiq_and_adds_up(field, circle):
    netiq = FakeNetiq(nodes(Nokia=900, Ericsson=400, Ceragon=50, ZTE=1, none=30))
    split = await _aggregator(netiq).split(_query(circle=circle), field, user_permitted_circles=["*"])
    truth = Counter(str(r[field]) if r[field] is not None else BLANK for r in netiq.matching(_query(circle=circle)))
    assert _counts(split) == dict(truth) and split.total == sum(truth.values())
    assert len(netiq.sent) <= 14  # a few calls, never the whole report
    assert all(q.circle == circle for q in netiq.sent)


@pytest.mark.anyio
async def test_the_question_s_own_conditions_stay_on_every_call():
    netiq = FakeNetiq(nodes(Nokia=300, Ericsson=300))
    odu = {"key": "nodeType", "field": "nodeType", "header": "Node Type", "operator": "EQUALS", "value": "ODU"}
    split = await _aggregator(netiq).split(_query(column_filters=[odu]), "vendor", user_permitted_circles=["*"])
    assert _counts(split) == dict(Counter(r["vendor"] for r in netiq.rows if r["nodeType"] == "ODU"))
    assert all(odu in q.column_filters for q in netiq.sent)


@pytest.mark.anyio
async def test_a_report_that_fits_one_page_needs_one_call():
    netiq = FakeNetiq(nodes(Nokia=4, Ericsson=2))
    assert _counts(await _aggregator(netiq).split(_query(), "vendor", user_permitted_circles=["*"])) == {"Nokia": 4, "Ericsson": 2}
    assert len(netiq.sent) == 1


@pytest.mark.anyio
async def test_a_column_netiq_ignores_is_counted_from_the_rows_or_not_at_all():
    small = FakeNetiq(nodes(Nokia=150, Ericsson=60), ignores={"vendor"})
    assert _counts(await _aggregator(small).split(_query(), "vendor", user_permitted_circles=["*"])) == {"Nokia": 150, "Ericsson": 60}
    big = FakeNetiq(nodes(Nokia=1500, Ericsson=60), ignores={"vendor"})
    with pytest.raises(CannotCountError) as err:
        await _aggregator(big).split(_query(), "vendor", user_permitted_circles=["*"])
    assert err.value.reason == "not_applied" and err.value.total == 1560


@pytest.mark.anyio
async def test_a_column_with_too_many_values_is_not_split():
    netiq = FakeNetiq(nodes(Nokia=2000))
    with pytest.raises(CannotCountError) as err:
        await _aggregator(netiq).split(_query(), "nodeId", user_permitted_circles=["*"])
    assert err.value.reason == "too_many" and len(netiq.sent) <= 3
    few = FakeNetiq(nodes(Nokia=120))
    assert len((await _aggregator(few).split(_query(), "nodeId", user_permitted_circles=["*"])).counts) == 120


@pytest.mark.anyio
async def test_a_column_netiq_filters_but_does_not_send_uses_the_known_values():
    netiq = FakeNetiq(nodes(Nokia=500, Ericsson=300, Acme=7), hides={"vendor"})  # the RAN node report never sends its vendor
    split = await _aggregator(netiq).split(_query(), "vendor", known=("Nokia", "Ericsson", "ZTE"), user_permitted_circles=["*"])
    assert _counts(split) == {"Nokia": 500, "Ericsson": 300, OTHER: 7}


@pytest.mark.anyio
async def test_numbers_that_do_not_add_up_are_never_given():
    class Moving(FakeNetiq):  # the report is being refreshed while it is counted
        async def execute_report_query(self, query, *a, **k):
            if any(c["operator"] == "EQUALS" for c in query.column_filters):
                self.rows = self.rows[:-5]
            return await super().execute_report_query(query, *a, **k)
    with pytest.raises(CannotCountError):
        await _aggregator(Moving(nodes(Nokia=2000, Ericsson=900))).split(_query(), "vendor", user_permitted_circles=["*"])


@pytest.mark.anyio
async def test_a_user_with_two_circles_is_counted_over_those_two_only():
    netiq = FakeNetiq(nodes(Nokia=300, Ericsson=90))
    split = await _aggregator(netiq).split(_query(), "vendor", user_permitted_circles=["GJ", "KL"])
    assert _counts(split) == dict(Counter(r["vendor"] for r in netiq.rows if r["circle"] != "PB"))
    assert {q.circle for q in netiq.sent} == {"GJ", "KL"}


@pytest.mark.anyio
async def test_values_seen_once_are_asked_directly_the_next_time():
    netiq = FakeNetiq(nodes(**{f"V{i}": 200 - i for i in range(8)}))
    agg = _aggregator(netiq)
    first = _counts(await agg.split(_query(), "vendor", user_permitted_circles=["*"])); calls = len(netiq.sent)
    netiq.rows = netiq.rows + nodes(New=40)
    assert _counts(await agg.split(_query(), "vendor", user_permitted_circles=["*"])) == {**first, "New": 40}  # a new one is still found
    assert len(netiq.sent) - calls <= calls + 2


# ---- the records with the highest value
@pytest.mark.anyio
@pytest.mark.parametrize("n,calls", [(60, 4), (2000, 12)])  # read whole, or asked by the highest values
async def test_top_records_by_a_column_netiq_cannot_sort_by(n, calls):
    netiq = FakeNetiq(nodes(Nokia=n))
    rows, total = await _aggregator(netiq).top_rows(_query(), "hopCapacity", 5, user_permitted_circles=["*"])
    assert total == n and [r["hopCapacity"] for r in rows] == [400] * 5 and len(netiq.sent) <= calls
    low, _ = await _aggregator(netiq).top_rows(_query(), "hopCapacity", 5, ascending=True, user_permitted_circles=["*"])
    assert [r["hopCapacity"] for r in low] == [100] * 5


@pytest.mark.anyio
async def test_a_column_of_words_cannot_rank_records():
    with pytest.raises(CannotCountError) as err:
        await _aggregator(FakeNetiq(nodes(Nokia=20))).top_rows(_query(), "vendor", 5, user_permitted_circles=["*"])
    assert err.value.reason == "no_numbers"


# ---- one total per query
@pytest.mark.anyio
async def test_totals_keep_the_order_and_name_what_failed():
    netiq = FakeNetiq(nodes(Nokia=30), down={"KL"})
    got = await _aggregator(netiq).totals([_query(circle=c) for c in ("GJ", "KL", "PB")], user_permitted_circles=["*"])
    assert got[0].pagination.totalRecords == 10 and isinstance(got[1], BackendTimeoutError) and got[2].pagination.totalRecords == 10


@pytest.mark.anyio
async def test_totals_stop_asking_when_netiq_is_down():
    circles = ["AP", "AS", "BR", "DL", "GJ", "HR", "KL", "PB", "RJ", "TN"]
    netiq = FakeNetiq([], down=set(circles))
    got = await _aggregator(netiq).totals([_query(circle=c) for c in circles], user_permitted_circles=["*"])
    assert all(isinstance(g, BackendTimeoutError) for g in got) and len(netiq.sent) <= 5
