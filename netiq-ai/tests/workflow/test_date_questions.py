"""Dates in a question without a column name (23 Dec server: "How many records are available in the Cabinet Report for
20 October 2026?" counted every record; "Give me all records for 20 Oct 2026" found no report). The chat picks the
date column (Created Date, or Last Updated for "updated"/"changed"), sends it to NETIQ and says which one it used."""
import re
import uuid
from datetime import date
from types import SimpleNamespace
from unittest import mock

import pytest

from app.llms.column_conditions import all_column_names, all_date_names, find_conditions, without
from app.orchestrator.query_normalizer import normalize_query
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.reports import ReportMode, ReportPage, ReportPagination, ReportSource
from src.schemas.user import UserContext

PAN = UserContext(username="dates", permitted_circles=["*"])
TODAY = date(2026, 12, 23)


def _find(question, today=TODAY):
    return find_conditions(question, all_column_names(), all_date_names(), today=today)


@pytest.mark.parametrize("question, said, operator, value, to", [
    # one day, however it is written
    ("How many records are available in the Cabinet Report for 20 October 2026?", "date", "EQUALS", "2026-10-20", None),
    ("cabinet report for 20/10/2026", "date", "EQUALS", "2026-10-20", None),
    ("cabinet report for 10/20/2026", "date", "EQUALS", "2026-10-20", None),  # no month 20: only 20 Oct fits
    ("ghost nodes in Punjab on 2026-10-20", "date", "EQUALS", "2026-10-20", None),
    ("20-Oct-2026 cabinets in Assam", "date", "EQUALS", "2026-10-20", None),
    ("cabinets of 20th of October", "date", "EQUALS", "2026-10-20", None),
    ("yesterday's cabinet records", "date", "EQUALS", "2026-12-22", None),
    ("20 october ka cabinet data dikhao", "date", "EQUALS", "2026-10-20", None),
    ("kal ka cabinet data", "date", "EQUALS", "2026-12-22", None),
    ("aaj ke cabinet records", "date", "EQUALS", "2026-12-23", None),
    ("cabinets where date is 20 Oct 2026", "date", "EQUALS", "2026-10-20", None),
    # a named column, or words that mean one
    ("In cabinet report under created date column total count of 20 Oct 2026", "created date", "EQUALS", "2026-10-20", None),
    ("cabinets where created date column is 20 Oct 2026", "created date", "EQUALS", "2026-10-20", None),
    ("cabinets updated on 20 Oct 2026", "last updated date", "EQUALS", "2026-10-20", None),
    ("20 Oct 2026 ko update hue cabinets", "last updated date", "EQUALS", "2026-10-20", None),
    # ranges and periods
    ("5G cells in Kerala from 1 Oct 2026 to 20 Oct 2026", "date", "BETWEEN", "2026-10-01", "2026-10-20"),
    ("5G cells from 1 to 20 Oct 2026", "date", "BETWEEN", "2026-10-01", "2026-10-20"),
    ("5G cells 1-20 Oct 2026", "date", "BETWEEN", "2026-10-01", "2026-10-20"),
    ("5G cells from 1 Oct to 20 Oct 2025", "date", "BETWEEN", "2025-10-01", "2025-10-20"),  # one year for both
    ("5G cells from 25 Dec to 5 Jan 2026", "date", "BETWEEN", "2025-12-25", "2026-01-05"),
    ("20 oct se 25 oct tak ghost nodes", "date", "BETWEEN", "2026-10-20", "2026-10-25"),
    ("cabinets for 20 and 21 Oct 2026", "date", "BETWEEN", "2026-10-20", "2026-10-21"),  # two days in a row
    ("cabinet report in Assam for October 2026", "date", "BETWEEN", "2026-10-01", "2026-10-31"),
    ("cabinet report in Assam for October", "date", "BETWEEN", "2026-10-01", "2026-10-31"),
    ("cabinets from Oct to Nov 2026", "date", "BETWEEN", "2026-10-01", "2026-11-30"),
    ("cabinets in 2025", "date", "BETWEEN", "2025-01-01", "2025-12-31"),
    ("cabinets of the last 7 days", "date", "AFTER", "2026-12-17", None),
    ("cabinets from last fifteen days", "date", "AFTER", "2026-12-09", None),
    ("cabinets of last week", "date", "AFTER", "2026-12-17", None),  # counted back from today (business rules)
    ("pichle 2 hafte ke cabinets", "date", "AFTER", "2026-12-10", None),
    ("cabinets of this month", "date", "AFTER", "2026-12-01", None),
    ("cabinets in the past 24 hours", "date", "AFTER", "2026-12-22", None),
    ("cabinets since 20 Oct 2026", "date", "AFTER", "2026-10-20", None),
    ("cabinets after October 2026", "date", "AFTER", "2026-11-01", None),
    ("cabinets before 20 Oct 2026", "date", "BEFORE", "2026-10-20", None),
    ("cabinets till 20 Oct 2026", "date", "BEFORE", "2026-10-21", None),
    ("cabinets as of 20 Oct 2026", "date", "BEFORE", "2026-10-21", None),
    # never dropped without a word: the chat says it couldn't read it
    ("cabinets for 31 Feb 2026", "date", "BAD_DATE", "31 Feb 2026", None),
    ("cabinets for 20 and 25 Oct 2026", "date", "MANY_DATES", None, None),
])
def test_reads_a_date_without_a_column_name(question, said, operator, value, to):
    conds = _find(question)
    assert [(c.said, c.operator, c.value if operator != "MANY_DATES" else None, c.to_value) for c in conds] \
        == [(said, operator, value, to)]


@pytest.mark.parametrize("question, left", [
    ("How many records are available in the Cabinet Report for 20 October 2026?",
     "How many records are available in the Cabinet Report ?"),
    ("In cabinet report under created date column total count of 20 Oct 2026", "In cabinet report total count"),
    ("20 october ka cabinet data dikhao", "cabinet data dikhao"),
    ("Give me all records for 20 Oct 2026", "Give me all records"),
])
def test_the_date_words_do_not_choose_the_report(question, left):
    assert without(question, _find(question)) == left


@pytest.mark.parametrize("question", [
    "ping 10.12.2025.1 node", "show node 10.17.75.144", "board in slot 1/2/10", "port 0/1/12 details",
    "software version 1.2.10", "cells may be locked in Bihar", "4G cells with 1800 band", "site BR-20-10-2026",
    "nodes in Bihar", "marked cells to audit", "where TAC ID is 2026", "circle and week wise count",
])
def test_numbers_and_words_that_are_not_dates(question):
    assert not [c for c in _find(question) if c.dated]


def test_as_of_today_means_every_record_so_far():
    for question in ("cabinets in Assam as of today", "total cabinets till date", "cabinets till now in Assam"):
        assert [c.operator for c in _find(question)] == ["SO_FAR"]


def _page(query, total=1, rows=None):
    rows = [{"nodeId": "N1", "createdDate": "2026-10-20 09:00:00"}] if rows is None else rows
    return ReportPage(reportId=query.report_id, domain="RAN", circle=query.circle, data=rows,
                      pagination=ReportPagination(page=0, size=50, returnedRecords=len(rows), totalRecords=total, hasNext=False),
                      source=ReportSource(apiId="x", reportCode="x", endpoint="/x", mode=ReportMode.MOCK, contractStatus="X"))


async def _chat(*questions, user=PAN, rows=None, total=1):
    """The replies, and every query sent to NETIQ (a stand-in that answers one record)."""
    service, sid, sent = chat_service_without_model(), f"s-dates-{uuid.uuid4().hex}", []

    async def netiq(query, user_permitted_circles=None, correlation_id=None):
        sent.append(query)
        return _page(query, total if rows is None or rows else 0, rows)

    with mock.patch.object(service.retrieval.http_client, "execute_report_query", side_effect=netiq), \
            mock.patch("app.llms.column_conditions.india_today", return_value=TODAY):
        replies = [await service.process_chat(ChatRequest(query=q, session_id=sid), user) for q in questions]
    return replies, sent


def _date(query):
    """(NETIQ's key, operator, the date or dates) of the one date sent."""
    (f,) = [c for c in query.column_filters if c.get("date")]
    return f["key"], f["operator"], f.get("value") or (f["fromDate"], f["toDate"])


@pytest.mark.anyio
@pytest.mark.parametrize("question, report, sent_date, says", [
    ("How many records are available in the Cabinet Report for 20 October 2026?", "RAN_CABINET_HARDWARE",
     ("createdDate", "EQUALS", "2026-10-20"), "There is 1 record in RAN - Cabinet Hardware where Created Date is on 20 Oct 2026"),
    ("In cabinet report under created date column total count of 20 Oct 2026", "RAN_CABINET_HARDWARE",
     ("createdDate", "EQUALS", "2026-10-20"), "There is 1 record in RAN - Cabinet Hardware where Created Date is on 20 Oct 2026"),
    ("cabinet report in Assam updated on 20 Oct 2026", "RAN_CABINET_HARDWARE",
     ("lastUpdatedDate", "EQUALS", "2026-10-20"), "in Assam where Last Updated is on 20 Oct 2026"),
    ("ghost nodes in Punjab from 1 to 20 Oct 2026", "RAN_GHOST_NODE",
     ("createdDate", "BETWEEN", ("2026-10-01", "2026-10-20")), "Created Date is between 1 Oct 2026 and 20 Oct 2026"),
    ("cabinet records of yesterday in Odisha", "RAN_CABINET_HARDWARE",
     ("createdDate", "EQUALS", "2026-12-22"), "in Odisha where Created Date is on 22 Dec 2026"),
    # this report calls its columns Insert Date and Update Date, and NETIQ's own name for one differs from the reply's
    ("MW IP inventory in Gujarat updated on 20 Oct 2026", "MW_UBR_IP_INVENTORY",
     ("lastUpdateDate", "EQUALS", "2026-10-20"), "LAST UPDATED is on 20 Oct 2026"),
    # only an update date: used, and named
    ("AI baseline audit in Kerala for 20 Oct 2026", "AI_BASELINE_AUDIT",
     ("lastUpdatedDate", "EQUALS", "2026-10-20"), "Last Updated is on 20 Oct 2026"),
])
async def test_the_date_goes_to_the_right_column(question, report, sent_date, says):
    (reply,), sent = await _chat(question)
    assert (reply.status, reply.report_id) == ("SUCCESS", report)
    assert _date(sent[0]) == sent_date and says in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("follow_up, circle, sent_date", [
    ("Give me all records for 20 October 2026", "AS", ("createdDate", "EQUALS", "2026-10-20")),
    ("how many for yesterday?", "AS", ("createdDate", "EQUALS", "2026-12-22")),
    ("all records for 20 Oct 2026 in Kerala", "KL", ("createdDate", "EQUALS", "2026-10-20")),
    ("20 october ka data dikhao", "AS", ("createdDate", "EQUALS", "2026-10-20")),
    ("show only records updated on 20 Oct 2026", "AS", ("lastUpdatedDate", "EQUALS", "2026-10-20")),
])
async def test_a_date_alone_asks_the_last_report_again(follow_up, circle, sent_date):
    replies, sent = await _chat("cabinet report in Assam", follow_up)
    assert replies[1].report_id == "RAN_CABINET_HARDWARE" and sent[1].circle == circle and _date(sent[1]) == sent_date


@pytest.mark.anyio
async def test_a_date_alone_with_no_report_yet_asks_which_one_and_keeps_the_date():
    (asked, answered), sent = await _chat("Give me all records for 20 Oct 2026", "cabinet report")
    assert asked.status == "AMBIGUOUS" and "Which report" in asked.answer and "20 Oct 2026" in asked.answer
    assert answered.report_id == "RAN_CABINET_HARDWARE" and _date(sent[0])[2] == "2026-10-20"


@pytest.mark.anyio
async def test_the_date_is_kept_when_the_chat_asks_ran_or_mw():
    (asked, answered), sent = await _chat("how many nodes in Punjab for 20 Oct 2026", "RAN")
    assert asked.status == "AMBIGUOUS" and answered.report_id == "RAN_NODE_INVENTORY"
    assert _date(sent[-1]) == ("createdDate", "EQUALS", "2026-10-20")


@pytest.mark.anyio
async def test_this_date_is_the_last_date_asked():
    replies, sent = await _chat("cabinet report in Assam for 20 Oct 2026", "ghost nodes in Punjab for this date",
                                "Give me all records for this date")
    assert [r.report_id for r in replies] == ["RAN_CABINET_HARDWARE", "RAN_GHOST_NODE", "RAN_GHOST_NODE"]
    assert {_date(q)[2] for q in sent} == {"2026-10-20"}


@pytest.mark.anyio
async def test_this_date_with_no_date_before_asks_for_it():
    (reply,), sent = await _chat("cabinet report for this date")
    assert reply.status == "AMBIGUOUS" and "Which date" in reply.answer and not sent


@pytest.mark.anyio
@pytest.mark.parametrize("follow_up", ["now for Kerala", "next page"])
async def test_a_follow_up_keeps_the_date(follow_up):
    replies, sent = await _chat("cabinet report in Assam for 20 Oct 2026", follow_up)
    assert _date(sent[1]) == ("createdDate", "EQUALS", "2026-10-20") and "20 Oct 2026" in replies[1].answer


@pytest.mark.anyio
async def test_a_new_date_replaces_the_old_one_and_keeps_the_circle():
    replies, sent = await _chat("cabinet report in Assam for 20 Oct 2026", "now for 21 Oct 2026")
    assert sent[1].circle == "AS" and _date(sent[1])[2] == "2026-10-21"


@pytest.mark.anyio
@pytest.mark.parametrize("questions, says", [
    # a date is never dropped without saying so
    (["site map of site AS1234 for 20 Oct 2026"], "date"),
    (["cabinet report for 20 and 25 Oct 2026"], "one date"),
    (["cabinet report for 31 Feb 2026"], "couldn't read the date '31 Feb 2026'"),
    (["cabinet report where cabinet name is after 1 Dec 2025"], "is not a date"),
    (["AI baseline audit in Kerala created on 20 Oct 2026"], "Last Updated"),
])
async def test_a_date_the_report_cannot_take_is_refused(questions, says):
    replies, sent = await _chat(*questions)
    assert replies[-1].status == "NO_MATCH" and says in replies[-1].answer and not sent


@pytest.mark.anyio
async def test_both_ran_and_mw_with_a_date_counts_only_that_date():
    replies, sent = await _chat("how many nodes in Punjab for 20 Oct 2026", "both")
    assert len(sent) == 2 and all(_date(q)[2] == "2026-10-20" for q in sent) and "20 Oct 2026" in replies[1].answer


@pytest.mark.anyio
async def test_how_many_are_there_for_a_date_is_not_the_last_total():
    replies, sent = await _chat("cabinet report in Assam", "how many are there for 20 Oct 2026")
    assert len(sent) == 2 and _date(sent[1])[2] == "2026-10-20"


@pytest.mark.anyio
async def test_a_summary_without_dates_shows_the_latest_one_for_today_and_says_so():
    (reply,), sent = await _chat("Show daily network change summary for today", rows=[{"added": 5, "removed": 2}])
    assert reply.report_id == "AI_DAILY_NETWORK_CHANGE_SUMMARY" and sent and "latest" in reply.answer


@pytest.mark.anyio
async def test_todays_network_changes_are_the_ones_detected_today():
    (reply,), sent = await _chat("Show today's network change summary")
    assert reply.report_id == "NETWORK_CHANGE_DETAILS"
    assert [(f["key"], f["value"]) for f in sent[0].column_filters] == [("detectedAt", "2026-12-23")]


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["Show MW links with worsening RSL in the last 7 days.", "MW links with worsening RSL",
                                      "Which are HOP's where RSL degrade more than +-5dbm in last 3 days?"])
async def test_a_change_in_signal_is_not_answered_with_the_links_created_then(question):
    (reply,), sent = await _chat(question)
    assert reply.status == "NO_MATCH" and not sent and "I understood the question, but I can't" in reply.answer


@pytest.mark.anyio
async def test_a_new_question_does_not_keep_the_old_date():
    _, sent = await _chat("cabinet report in Assam for 20 Oct 2026", "ghost nodes in Punjab", "cabinet report in Assam")
    assert [bool(q.column_filters) for q in sent] == [True, False, False]


@pytest.mark.anyio
async def test_as_of_today_shows_every_record():
    (reply,), sent = await _chat("how many cabinets in Assam as of today")
    assert reply.report_id == "RAN_CABINET_HARDWARE" and sent[0].column_filters == []


@pytest.mark.anyio
async def test_no_records_on_a_date_says_which_column_was_used():
    (reply,), _ = await _chat("cabinet report in Assam for 20 Oct 2026", rows=[], total=0)
    assert "no records" in reply.answer and "Created Date is on 20 Oct 2026" in reply.answer
    assert "updated on 20 Oct 2026" in reply.answer  # the other date to try


@pytest.mark.anyio
async def test_cells_say_netiq_also_counts_the_nodes_and_sites_date():
    # NETIQ's own filter for cells also matches the cell's node and site (its code, ReportSpecification)
    (reply,), _ = await _chat("how many 5G cells in Kerala for 20 Oct 2026")
    assert "node or site" in reply.answer


@pytest.mark.parametrize("question, goes_to_sql", [
    ("cabinet report for 31 Feb 2026", False), ("cabinets for 20 Oct 2026 and 25 Oct 2026", False),
    ("give me all records for 20 Oct 2026", False), ("site map for 20 Oct 2026", True), ("site map of Assam", True),
])
def test_a_date_we_asked_about_is_not_guessed_by_the_sql_agent(monkeypatch, question, goes_to_sql):
    from app.orchestrator import chat_service as cs

    monkeypatch.setattr(cs.settings, "live_sql_execution_enabled", True)
    reply = SimpleNamespace(intent="REPORT", status="NO_MATCH", errors=[])
    assert cs._wants_sql_fallback(reply, question) is goes_to_sql


@pytest.mark.parametrize("question", ["cabinet report for 20 octber 2026", "cabinet report for 20 Ocotber 2026",
                                      "cabinet report for 5 septmber 2026", "cabinet report for 5 Novembr 2026"])
def test_a_misspelt_month_is_fixed(question):
    assert re.search(r"\b(?:october|september|november)\b", normalize_query(question), re.IGNORECASE)


@pytest.mark.anyio
async def test_a_circle_wise_count_for_a_date_asks_every_circle_for_that_date():
    (reply,), sent = await _chat("circle wise count of ghost nodes in Punjab and Haryana for 20 Oct 2026")
    assert {q.circle for q in sent} == {"PB", "HR"} and all(_date(q)[2] == "2026-10-20" for q in sent)
    assert "Created Date is on 20 Oct 2026" in reply.answer and "All together: 2 records" in reply.answer


@pytest.mark.anyio
async def test_a_column_wise_count_for_a_date_reads_only_that_date():
    (reply,), sent = await _chat("column wise count of ghost nodes in Punjab for 20 Oct 2026")
    assert all(_date(q)[2] == "2026-10-20" for q in sent) and "20 Oct 2026" in reply.answer


@pytest.mark.anyio
async def test_two_circles_are_compared_for_a_date():
    (reply,), sent = await _chat("compare 4G cells in Delhi and Haryana for 20 Oct 2026")
    assert reply.intent == "COMPARISON" and [(q.circle, _date(q)[2]) for q in sent] == [("DL", "2026-10-20"), ("HR", "2026-10-20")]
    assert "Created Date is on 20 Oct 2026" in reply.answer and "Delhi 1, Haryana 1" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["compare 4G cells in Delhi and Haryana for 31 Feb 2026",
                                      "circle wise count of 4G cells for 20 and 25 Oct 2026",
                                      "compare RAN dashboard in Delhi and Haryana for 20 Oct 2026"])
async def test_a_date_that_cannot_be_used_is_refused_there_too(question):
    (reply,), sent = await _chat(question)
    assert reply.status == "NO_MATCH" and "date" in reply.answer and not sent
