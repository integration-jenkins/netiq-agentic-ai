"""Counts by day and by month (28 Dec), on a stand-in NETIQ that really filters its records by date: every number in the
answer is checked against those records. NETIQ is asked for one total per day or month, and they must add up."""
import uuid
from collections import Counter
from datetime import date, timedelta

import pytest

from app.orchestrator.aggregation import find_aggregation
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext
from tests.fake_netiq import FakeNetiq

TODAY = date(2026, 12, 28)
# One RAN node a day for 500 days, in Bihar and Gujarat by turns; two on every 5th day; updated 3 days after
ROWS = [{"nodeId": f"N{i}-{n}", "circle": ("BR", "GJ")[i % 2], "vendor": "Nokia" if i % 3 else "Samsung",
         "createdDate": f"{TODAY - timedelta(days=i)}T10:00:00+05:30", "lastUpdatedDate": f"{TODAY - timedelta(days=max(i - 3, 0))}T10:00:00+05:30"}
        for i in range(500) for n in range(2 if i % 5 == 0 else 1)]


def _truth(length, field="createdDate", since="2026-01-01", until="2026-12-28", **only):
    return Counter(r[field][:length] for r in ROWS if since <= r[field][:10] <= until and all(r[k] == v for k, v in only.items()))


async def _chat(monkeypatch, *questions, netiq=None, circles=("*",)):
    monkeypatch.setattr("app.llms.column_conditions.india_today", lambda: TODAY)
    monkeypatch.setattr("app.orchestrator.chat_service.india_today", lambda: TODAY)
    netiq, service, sid = netiq or FakeNetiq(ROWS), chat_service_without_model(), uuid.uuid4().hex
    service.retrieval.http_client = netiq
    user = UserContext(username="days", permitted_circles=list(circles))
    return [await service.process_chat(ChatRequest(query=q, session_id=sid), user) for q in questions], netiq


def _table(reply):
    return {r["period"]: r["recordCount"] for r in reply.table.rows}


@pytest.mark.parametrize("question, by", [
    ("month wise RAN nodes created in Bihar", "month"), ("day wise count of RAN nodes", "day"), ("datewise RAN nodes", "day"),
    ("date wise count of RAN nodes", "day"), ("RAN nodes per month", "month"), ("RAN nodes by day", "day"),
    ("monthly count of RAN nodes", "month"), ("daily count of RAN nodes", "day"), ("monthly trend of RAN nodes", "month"),
    ("month wise trend of RAN nodes", "month"), ("trend of RAN nodes by month", "month"),
    ("which month has the most RAN nodes", "month"), ("month ke hisaab se RAN nodes", "month"),
    ("count of RAN nodes by date", "day"), ("group RAN nodes by updated date", "day"), ("RAN nodes grouped by created date", "day"),
])
def test_day_and_month_are_read(question, by):
    agg, rest = find_aggregation(question)
    assert agg and agg.by == (by,) and by not in rest.lower()


@pytest.mark.parametrize("question", ["daily change trend", "daily network change summary", "RAN nodes created last month",
                                      "MW link degradation trend", "nodes updated today", "sort by created date",
                                      "RAN nodes sorted by created date"])
def test_these_are_no_counts_by_day_or_month(question):
    agg, _ = find_aggregation(question)
    assert not agg or not {"day", "month"} & set(agg.by)


@pytest.mark.anyio
async def test_month_wise_is_the_last_12_months_when_no_period_is_said(monkeypatch):
    (reply,), netiq = await _chat(monkeypatch, "month wise RAN nodes created in Bihar")
    truth = _truth(7, circle="BR")
    assert reply.status == "SUCCESS" and list(_table(reply).values()) == [truth[f"2026-{m:02}"] for m in range(1, 13)]
    assert list(_table(reply))[0] == "Jan 2026" and list(_table(reply))[-1] == "Dec 2026"  # in the order of time
    assert f"{sum(truth.values())} records" in reply.answer and "1 Jan 2026 and 28 Dec 2026" in reply.answer
    assert "last 12 months" in reply.answer and "in Bihar" in reply.answer
    assert {q.circle for q in netiq.sent} == {"BR"} and {q.report_id for q in netiq.sent} == {"RAN_NODE_INVENTORY"}


@pytest.mark.anyio
@pytest.mark.parametrize("question, field, since, until, days", [
    ("day wise count of RAN nodes", "createdDate", "2026-11-29", "2026-12-28", 30),
    ("day wise count of RAN nodes in October 2026", "createdDate", "2026-10-01", "2026-10-31", 31),
    ("day wise RAN nodes updated in last 7 days", "lastUpdatedDate", "2026-12-22", "2026-12-28", 7),
    ("day wise RAN nodes from 1 Oct 2026 to 5 Oct 2026", "createdDate", "2026-10-01", "2026-10-05", 5),
])
async def test_day_wise(monkeypatch, question, field, since, until, days):
    (reply,), _ = await _chat(monkeypatch, question)
    truth = _truth(10, field, since, until)
    assert reply.status == "SUCCESS" and len(reply.table.rows) == days, reply.answer
    assert sum(_table(reply).values()) == sum(truth.values()) and sorted(_table(reply).values()) == sorted(
        truth.get(str(date.fromisoformat(since) + timedelta(days=i)), 0) for i in range(days))


@pytest.mark.anyio
async def test_the_highest_month_a_vendor_and_the_next_circle(monkeypatch):
    (most, gujarat, nokia), netiq = await _chat(monkeypatch, "which month has the most RAN nodes in Bihar", "now for Gujarat",
                                                "month wise Nokia RAN nodes in Gujarat")
    truth = _truth(7, circle="BR")
    top = max(truth.values())
    assert f"{top}" in most.answer and "most records" in most.answer
    assert sum(_table(gujarat).values()) and "in Gujarat" in gujarat.answer
    assert sum(_table(nokia).values()) == sum(_truth(7, circle="GJ", vendor="Nokia").values()) and "only Nokia" in nokia.answer


@pytest.mark.anyio
async def test_two_circles_side_by_side(monkeypatch):
    (reply,), _ = await _chat(monkeypatch, "compare month wise RAN nodes in Bihar and Gujarat")
    rows = reply.table.rows
    assert [r["period"] for r in rows][:2] == ["Jan 2026", "Feb 2026"]
    assert [r["Bihar"] for r in rows] == [_truth(7, circle="BR")[f"2026-{m:02}"] for m in range(1, 13)]


@pytest.mark.anyio
@pytest.mark.parametrize("question, says", [
    ("day wise RAN nodes from 1 Jan 2026 to 20 Dec 2026", "month wise"),  # 354 days: too many calls
    ("month wise RAN and MW nodes", "one of them at a time"),  # their dates are two different columns in NETIQ
    ("month wise node count on RAN dashboard", "ready-made"),
])
async def test_what_cannot_be_counted_gets_no_number(monkeypatch, question, says):
    (reply,), netiq = await _chat(monkeypatch, question)
    assert reply.status == "NO_MATCH" and says in reply.answer and not reply.table and not netiq.sent


@pytest.mark.anyio
async def test_a_report_without_a_date_says_so(monkeypatch):
    (reply,), netiq = await _chat(monkeypatch, "month wise MW capacity hops")
    assert reply.status == "NO_MATCH" and "by month" in reply.answer and not reply.table and not netiq.sent


@pytest.mark.anyio
async def test_months_that_do_not_add_up_are_not_given(monkeypatch):
    class Odd(FakeNetiq):
        async def execute_report_query(self, query, *args, **kwargs):  # NETIQ counts one month wrongly
            page = await super().execute_report_query(query)
            if any(c.get("value") == "2026-03-01" for c in query.column_filters):
                page = page.model_copy(update={"pagination": page.pagination.model_copy(update={"totalRecords": 999})})
            return page
    (reply,), _ = await _chat(monkeypatch, "month wise RAN nodes", netiq=Odd(ROWS))
    assert reply.status == "NO_MATCH" and "add up" in reply.answer and "999" not in reply.answer and not reply.table


@pytest.mark.anyio
async def test_a_record_of_midnight_counts_once(monkeypatch):
    """NETIQ's "on this day" and "between" run to 00:00:00 of the next day, that second included (DataHandlingUtility.java)."""
    class Midnight(FakeNetiq):
        def matching(self, query):
            ranged = [c for c in query.column_filters if c["operator"] in ("EQUALS", "BETWEEN")]
            assert not ranged, "a record of 00:00:00 would count on two days"
            return super().matching(query)
    rows = [{**r, "createdDate": f"{r['createdDate'][:10]}T00:00:00+05:30"} for r in ROWS]
    (reply,), _ = await _chat(monkeypatch, "day wise count of RAN nodes", netiq=Midnight(rows))
    assert sum(_table(reply).values()) == sum(_truth(10, since="2026-11-29").values())


@pytest.mark.anyio
async def test_month_wise_then_day_wise(monkeypatch):
    (_, days, plain), _ = await _chat(monkeypatch, "month wise RAN nodes in Bihar", "day wise", "vendor wise")
    assert len(days.table.rows) == 30 and "in Bihar" in days.answer and "last 30 days" in days.answer
    assert "between 29 Nov 2026 and 28 Dec 2026" in plain.answer  # the same records, said


@pytest.mark.anyio
async def test_updated_month_by_month_stays_updated_for_the_next_circle(monkeypatch):
    (bihar, gujarat), netiq = await _chat(monkeypatch, "month wise RAN nodes updated in Bihar", "now for Gujarat")
    assert {q.report_id for q in netiq.sent} == {"RAN_NODE_INVENTORY"}  # not the dashboard's list of the latest updates
    for reply, circle in ((bihar, "BR"), (gujarat, "GJ")):
        assert "where Last Updated is" in reply.answer and list(_table(reply).values()) == [
            _truth(7, "lastUpdatedDate", circle=circle)[f"2026-{m:02}"] for m in range(1, 13)]


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["day wise vendor wise RAN nodes", "month wise and vendor wise RAN nodes"])
async def test_a_second_column_is_not_dropped_silently(monkeypatch, question):
    (reply,), netiq = await _chat(monkeypatch, question)
    assert reply.status == "NO_MATCH" and "one column at a time" in reply.answer and not netiq.sent


@pytest.mark.anyio
async def test_nothing_in_the_period(monkeypatch):
    (reply,), _ = await _chat(monkeypatch, "month wise RAN nodes in 2019")
    assert reply.status == "EMPTY" and "no records" in reply.answer and not reply.table.rows


@pytest.mark.anyio
async def test_only_the_users_circles(monkeypatch):
    (own,), netiq = await _chat(monkeypatch, "month wise RAN nodes", circles=("GJ",))
    assert {q.circle for q in netiq.sent} == {"GJ"} and sum(_table(own).values()) == sum(_truth(7, circle="GJ").values())
    with pytest.raises(PermissionError):
        await _chat(monkeypatch, "month wise RAN nodes in Bihar", circles=("GJ",))
