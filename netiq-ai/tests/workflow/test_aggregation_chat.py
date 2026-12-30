"""Counting questions end to end, with a stand-in NETIQ that really filters its records: every number in the answer is
checked against those records. The AI model is off: it never does the maths."""
import re
import uuid
from collections import Counter
from unittest import mock

import pytest

from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext
from tests.fake_netiq import FakeNetiq, nodes

ROWS = nodes(Ceragon=900, Huawei=300, Aviat=60)
ALL = UserContext(username="counts", permitted_circles=["*"])


async def _chat(*questions, user=ALL, netiq=None):
    netiq, service, sid = netiq or FakeNetiq(ROWS), chat_service_without_model(), uuid.uuid4().hex
    with mock.patch.object(service.retrieval.http_client, "execute_report_query", netiq.execute_report_query):
        replies = [await service.process_chat(ChatRequest(query=q, session_id=sid), user) for q in questions]
    return replies[-1] if len(questions) == 1 else replies, netiq


def _table(reply, column="recordCount"):
    first = reply.table.columns[0].field
    return {r[first]: r[column] for r in reply.table.rows}


def _truth(field, **only):
    return dict(Counter(r[field] if r[field] is not None else "(blank)" for r in ROWS if all(r[k] == v for k, v in only.items())))


@pytest.mark.anyio
@pytest.mark.parametrize("question,field,only", [
    ("vendor wise count of MW nodes in Gujarat", "vendor", {"circle": "GJ"}),
    ("MW nodes by vendor", "vendor", {}),
    ("MW nodes in Kerala grouped by node type", "nodeType", {"circle": "KL"}),
    ("percentage of MW nodes by vendor in Punjab", "vendor", {"circle": "PB"}),
    ("har vendor ke kitne MW nodes hai", "vendor", {}),
    ("circle wise MW nodes in Gujarat and Kerala", "circle", None),
])
async def test_the_table_has_netiq_s_own_numbers(question, field, only):
    reply, _ = await _chat(question)
    truth = _truth(field, **only) if only is not None else {"GJ": 420, "KL": 420}
    assert reply.status == "SUCCESS" and _table(reply) == truth and reply.report_id == "MW_UBR_NODE_INVENTORY"
    total = sum(truth.values())
    assert f"{total:,}" in reply.answer and sum(r["sharePercent"] for r in reply.table.rows) == pytest.approx(100, abs=0.3)
    assert reply.table.pagination.totalRecords == len(reply.table.rows)  # the table is complete


@pytest.mark.anyio
async def test_a_vendor_in_the_question_limits_the_count():
    reply, _ = await _chat("node type wise Huawei RAN nodes in Gujarat")
    assert _table(reply) == _truth("nodeType", circle="GJ", vendor="Huawei") and "(only Huawei)" in reply.answer


@pytest.mark.anyio
async def test_the_answer_says_the_counts_the_shares_and_the_total():
    reply, _ = await _chat("vendor wise MW nodes in Gujarat")
    assert "Ceragon 300 (71.4%), Huawei 100 (23.8%), Aviat 20 (4.8%)" in reply.answer
    assert "420 records" in reply.answer and "in Gujarat" in reply.answer and "add up to NETIQ's own total" in reply.answer


@pytest.mark.anyio
async def test_records_without_a_value_are_said():
    reply, _ = await _chat("MW nodes by node type")
    assert f"{_truth('nodeType')['(blank)']} records have no Node Type" in reply.answer


@pytest.mark.anyio
async def test_the_most_and_the_top_n():
    reply, _ = await _chat("which vendor has the most MW nodes in Kerala")
    assert reply.answer.startswith("Ceragon has the most records in") and "300 of 420" in reply.answer
    reply, _ = await _chat("top 2 vendors by MW nodes")
    assert list(_table(reply)) == ["Ceragon", "Huawei"] and "1,260" in reply.answer
    reply, _ = await _chat("which vendor has the fewest MW nodes")
    assert reply.answer.startswith("Aviat has the fewest records in")


@pytest.mark.anyio
async def test_circles_are_ranked_over_all_the_user_may_see():
    reply, netiq = await _chat("which circle has the most ghost nodes", user=UserContext(username="two", permitted_circles=["GJ", "HR"]))
    assert reply.answer.startswith("Gujarat has the most records in") and "Next" not in reply.answer and {q.circle for q in netiq.sent} == {"GJ", "HR"}
    reply, netiq = await _chat("ghost nodes in Punjab", "which circle has the most ghost nodes")
    assert len({q.circle for q in netiq.sent if q.circle}) == 23  # not only the last answer's circle


@pytest.mark.anyio
async def test_records_without_a_circle_are_counted_too():
    rows = ROWS + [{"nodeId": "x", "vendor": "Aviat", "nodeType": None, "circle": None, "domain": "MW"}] * 7
    reply, _ = await _chat("circle wise MW nodes", netiq=FakeNetiq(rows))
    assert _table(reply)["(blank)"] == 7 and "1,267" in reply.answer


@pytest.mark.anyio
async def test_circles_add_up_to_netiq_s_own_total():
    reply, _ = await _chat("circle wise MW nodes")
    assert "add up to NETIQ's own total" in reply.answer and "and 15 more have none" in reply.answer
    reply, _ = await _chat("circle wise MW nodes", netiq=FakeNetiq([{**r, "circle": None} for r in ROWS], no_circles=True))
    assert reply.status == "NO_MATCH" and "don't add up" in reply.answer and not reply.table  # it sent all records each time


@pytest.mark.anyio
async def test_different_values_are_counted():
    reply, _ = await _chat("how many different vendors are in MW nodes")
    assert reply.answer == "MW data is present for 3 vendors: Aviat, Ceragon and Huawei."  # only the names (29 Dec)
    reply, _ = await _chat("which vendors are deployed in MW nodes in Gujarat, and what is the share of each?")
    assert "3 vendors: " in reply.answer and "71.4%" in reply.answer
    reply, _ = await _chat("how many circles have ghost nodes")
    assert "3 different" in reply.answer


@pytest.mark.anyio
async def test_side_by_side_circles_vendors_and_kinds():
    reply, _ = await _chat("compare ghost nodes in Gujarat, Kerala and Punjab", netiq=FakeNetiq(ROWS + ROWS[:1]))
    assert reply.intent == "COMPARISON" and _table(reply) == {"Gujarat": 421, "Kerala": 420, "Punjab": 420}
    assert "Gujarat has the most" in reply.answer
    reply, netiq = await _chat("compare Ceragon and Huawei MW nodes in Punjab")
    assert _table(reply) == {"Ceragon": 300, "Huawei": 100} and "200 more" in reply.answer
    assert {q.circle for q in netiq.sent} == {"PB"}
    cells = FakeNetiq([], by_report={"RAN_CELL_4G": ROWS, "RAN_CELL_5G": ROWS[:600]})
    reply, _ = await _chat("compare 4G and 5G cells in Punjab", netiq=cells)
    assert _table(reply) == {"4G": 420, "5G": 200} and reply.report_id == "RAN_CELL_4G"
    mixed = FakeNetiq(ROWS + [{**r, "domain": "UBR"} for r in ROWS[:90]])
    reply, _ = await _chat("compare MW and UBR nodes in Kerala", netiq=mixed)
    assert _table(reply) == {"MW": 420, "UBR": 30}


@pytest.mark.anyio
async def test_a_column_side_by_side():
    reply, _ = await _chat("compare MW nodes vendor wise in Gujarat and Kerala")
    assert _table(reply, "Gujarat") == _truth("vendor", circle="GJ") and _table(reply, "Kerala") == _truth("vendor", circle="KL")
    cells = FakeNetiq([], by_report={"RAN_CELL_4G": ROWS, "RAN_CELL_5G": ROWS[:600]})
    reply, _ = await _chat("How many 4G and 5G cells are present in each circle", netiq=cells)
    assert _table(reply, "4G")["GJ"] == 420 and _table(reply, "5G")["GJ"] == 200 and "4G 1,260" in reply.answer


@pytest.mark.anyio
async def test_both_ran_and_mw_side_by_side():
    netiq = FakeNetiq([], by_report={"RAN_NODE_INVENTORY": ROWS, "MW_UBR_NODE_INVENTORY": ROWS[:600]})
    (asked, reply), _ = await _chat("vendor wise nodes in Gujarat", "both", netiq=netiq)
    assert asked.status == "AMBIGUOUS" and "or both?" in asked.answer
    assert _table(reply, "RAN") == _truth("vendor", circle="GJ") and _table(reply, "MW / UBR")["Ceragon"] == 200


@pytest.mark.anyio
async def test_the_grouping_waits_for_the_answer_to_ran_or_mw():
    (_, reply), _ = await _chat("vendor wise nodes in Gujarat", "mw")
    assert reply.report_id == "MW_UBR_NODE_INVENTORY" and _table(reply) == _truth("vendor", circle="GJ")


@pytest.mark.anyio
async def test_follow_ups_keep_the_report_the_circle_and_the_grouping():
    (_, by_vendor, kerala, top, plain), _ = await _chat(
        "MW nodes in Gujarat", "vendor wise", "now for Kerala", "top 1", "show me the records")
    assert _table(by_vendor) == _truth("vendor", circle="GJ")
    assert _table(kerala) == _truth("vendor", circle="KL") and "in Kerala" in kerala.answer
    assert top.answer.startswith("Ceragon has the most records in") and "in Kerala" in top.answer
    assert "nodeId" in plain.table.rows[0]


@pytest.mark.anyio
async def test_a_follow_up_comparison():
    (_, reply), _ = await _chat("MW nodes in Gujarat", "compare with Punjab")
    assert _table(reply) == {"Gujarat": 420, "Punjab": 420} and "same number" in reply.answer


@pytest.mark.anyio
async def test_a_comparison_after_a_grouping_keeps_the_grouping():
    (_, reply), _ = await _chat("vendor wise MW nodes in Gujarat", "compare with Punjab")
    assert {r["vendor"]: (r["Gujarat"], r["Punjab"]) for r in reply.table.rows} == {
        "Ceragon": (300, 300), "Huawei": (100, 100), "Aviat": (20, 20)}


@pytest.mark.anyio
@pytest.mark.parametrize("compare", ["compare MW nodes in Gujarat and Punjab", "compare with Punjab"])
async def test_after_a_comparison_both_circles_stay(compare):
    (_, _, plain, by_vendor), _ = await _chat("MW nodes in Gujarat", compare, "show me the records", "vendor wise")
    assert "840 records" in plain.answer and "Gujarat" in plain.answer and "Punjab" in plain.answer
    assert sum(r["recordCount"] for r in by_vendor.table.rows) == 840 and "Punjab" in by_vendor.answer
    (_, _, three, kerala), _ = await _chat("MW nodes in Gujarat", compare, "compare with Kerala", "MW nodes in Kerala")
    assert _table(three) == {"Gujarat": 420, "Punjab": 420, "Kerala": 420}
    assert "in Kerala: 420 records" in kerala.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question,total", [
    ("MW nodes in Punjab and Kerala", "840 records"), ("MW nodes for all circles", "1,260 records"),
    ("circle wise MW nodes", "1,260 records")])
async def test_an_older_circle_does_not_come_back(question, total):
    then = "show me the records" if "wise" in question else "next page"
    (_, first, more, count), _ = await _chat("RAN nodes in Gujarat", question, then, "how many are there?")
    for reply in (first, more, count):
        assert total in reply.answer and "in Gujarat" not in reply.answer


@pytest.mark.anyio
async def test_no_data_named_means_ran_nodes_and_says_so():
    reply, _ = await _chat("GJ vendor wise")
    assert reply.report_id == "RAN_NODE_INVENTORY" and _table(reply) == _truth("vendor", circle="GJ")
    assert "RAN nodes" in reply.answer and "MW nodes" in reply.answer


@pytest.mark.anyio
async def test_a_date_stays_on_every_call():
    reply, netiq = await _chat("vendor wise RAN nodes in Gujarat for 20 Oct 2026")
    assert "20 Oct 2026" in reply.answer
    assert all(any(c["key"] == "createdDate" and c["value"] == "2026-10-20" for c in q.column_filters) for q in netiq.sent)


@pytest.mark.anyio
async def test_how_many_after_a_grouping_is_every_record():
    (_, reply), _ = await _chat("vendor wise MW nodes in Gujarat", "how many are there?")
    assert "420" in reply.answer
    (_, reply), _ = await _chat("vendor wise MW nodes in Gujarat", "next page")
    assert "whole" in reply.answer and not reply.table


@pytest.mark.anyio
async def test_average_and_top_records():
    hops = [{**r, "maxCapacity": r["hopCapacity"]} for r in ROWS]
    reply, _ = await _chat("average max capacity of MW capacity hops in Gujarat", netiq=FakeNetiq(hops))
    assert "average" in reply.answer.lower() and "100" in reply.answer and reply.report_id == "MW_CAPACITY_HOP"
    reply, _ = await _chat("top 3 MW capacity hops by max capacity", netiq=FakeNetiq(hops))
    assert [r["maxCapacity"] for r in reply.table.rows] == [400] * 3 and "Top 3" in reply.answer
    # the circle before "by"
    reply, _ = await _chat("top 3 MW capacity hops in Gujarat circle by max capacity", netiq=FakeNetiq(hops))
    assert "Top 3" in reply.answer and "in Gujarat" in reply.answer
    ranges = [{**r, "hopCapacity": ("0 - 250", "501 - 1000")[i % 2]} for i, r in enumerate(ROWS)]
    reply, _ = await _chat("average hop capacity of MW capacity hops", netiq=FakeNetiq(ranges))
    assert "no average" in reply.answer and _table(reply) == {"0 - 250": 630, "501 - 1000": 630}
    both = [{**r, "maxCapacity": "~100"} for r in ranges]  # the hop's calculated capacity has numbers: use that one
    reply, _ = await _chat("average hop capacity in Punjab", netiq=FakeNetiq(both))
    assert "Calculative Max Capacity" in reply.answer and "about 100" in reply.answer and "in Punjab" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question,says", [
    ("foo wise MW nodes", "no column called 'foo'"),
    ("node id wise MW nodes", "too many different Node ID values"),
    ("top 5 vendors by hop capacity of MW capacity hops", "number of records"),
    ("top 10", "Top 10 of what"),
    ("band wise RAN dashboard", "ready-made"),
])
async def test_what_cannot_be_counted_is_said_without_a_number(question, says):
    reply, _ = await _chat(question)
    assert reply.status in ("NO_MATCH", "AMBIGUOUS") and says in reply.answer and not reply.table


@pytest.mark.anyio
async def test_numbers_that_do_not_add_up_are_not_given():
    reply, _ = await _chat("vendor wise MW nodes", netiq=FakeNetiq(ROWS, ignores={"vendor"}))
    assert reply.status == "NO_MATCH" and not reply.table and "Ceragon" not in reply.answer and "circle" in reply.answer


@pytest.mark.anyio
async def test_only_the_user_s_circles():
    one = UserContext(username="one", permitted_circles=["GJ"])
    with pytest.raises(PermissionError):
        await _chat("vendor wise MW nodes in Kerala", user=one)
    with pytest.raises(PermissionError):
        await _chat("compare MW nodes in Gujarat and Kerala", user=one)
    reply, netiq = await _chat("vendor wise MW nodes", user=UserContext(username="two", permitted_circles=["GJ", "KL"]))
    assert {q.circle for q in netiq.sent} == {"GJ", "KL"} and "840" in reply.answer
    (_, reply), netiq = await _chat("MW nodes in Gujarat", "circle wise", user=one)
    assert {q.circle for q in netiq.sent} == {"GJ"}
    service = chat_service_without_model()
    with mock.patch.object(service.retrieval.http_client, "execute_report_query", FakeNetiq(ROWS).execute_report_query):
        await service.process_chat(ChatRequest(query="MW nodes in Gujarat", session_id="cmp-one"), one)
        with pytest.raises(PermissionError):
            await service.process_chat(ChatRequest(query="compare with Kerala", session_id="cmp-one"), one)


@pytest.mark.anyio
async def test_a_circle_that_does_not_answer_is_named():
    reply, _ = await _chat("which circle has the most MW nodes in Gujarat, Kerala and Punjab", netiq=FakeNetiq(ROWS, down={"KL"}))
    assert reply.status == "PARTIAL" and "NETIQ didn't answer for Kerala" in reply.answer and "KL" not in _table(reply)
    reply, _ = await _chat("vendor wise MW nodes in Kerala", netiq=FakeNetiq(ROWS, down={"KL"}))
    assert reply.status == "ERROR" and not re.search(r"\d,?\d+ records", reply.answer)
