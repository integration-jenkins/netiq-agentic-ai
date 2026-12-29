"""New, updated and removed sites, nodes, cells... in the words people type ("update site", "sites were removed"): NETIQ's own
list or dashboard figure, never every site and never a refusal. A request to change data is still refused (28 Dec)."""
import functools
import uuid

import pytest

from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext
from tests.fake_netiq import FakeNetiq

SITES = {"Total Sites": 112068, "New Sites": 37, "Updated Sites": 215, "Removed Sites": 9}
NODES = {"Total Nodes": 111617, "New Nodes": 87, "Updated Nodes": 248, "Removed Nodes": 82}


class Netiq(FakeNetiq):
    async def execute_report_query(self, query, user_permitted_circles=None, correlation_id=None):
        self.rows = [{"circle": query.circle or "BR", "siteId": f"S{i}", "vendor": query.filters.get("vendor")} for i in range(5)] if "DASHBOARD" not in query.report_id else [
            {"section": s, "title": t, "value": str(n), "prevValue": "1", "changePercent": "+1.00%", "circle": query.circle,
             "vendor": query.filters.get("vendor")}
            for s, card in (("Site Inventory", SITES), ("Node Inventory", NODES)) for t, n in card.items()]
        return await super().execute_report_query(query)


@functools.cache
def _service():
    return chat_service_without_model()


async def _chat(*questions):
    netiq, service, sid = Netiq([]), _service(), uuid.uuid4().hex
    service.retrieval.http_client = netiq
    user = UserContext(username="words", permitted_circles=["*"])
    return [await service.process_chat(ChatRequest(query=q, session_id=sid), user) for q in questions], netiq


@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [
    ("total count of update site in RAN", "DASH_UPDATED_SITES"),
    ("total count of updated sites in RAN", "DASH_UPDATED_SITES"),
    ("list of update sites in RAN", "DASH_UPDATED_SITES"),
    ("how many sites were updated in RAN", "DASH_UPDATED_SITES"),
    ("how many sites have been updated in Bihar", "DASH_UPDATED_SITES"),
    ("how many sites are removed in RAN", "DASH_REMOVED_SITES"),
    ("total count of delete site in RAN", "LEDGER_RAN_SITES"),  # "deleted" is the Decommission Ledger's word (29 Dec)
    ("total count of new sites in RAN", "DASH_NEW_SITES"),
    ("How many new sites have been added in GJ circle ?", "DASH_NEW_SITES"),
    ("new sites in RAN", "DASH_NEW_SITES"),
    ("how many nodes were removed in RAN", "DASH_REMOVED_NODES"),
    ("how many 5G cells were updated in Bihar", "DASH_UPDATED_CELLS"),
    ("which Nokia nodes were updated in Bihar", "DASH_UPDATED_NODES"),
    ("how many links were added in MW", "DASH_NEW_LINKS"),
    ("deleted sites in RAN", "LEDGER_RAN_SITES"),
    ("how many NMS were removed", "DASH_DELETED_NMS"),
])
async def test_the_list_of_what_changed(question, report):
    (reply,), netiq = await _chat(question)
    assert (reply.status, reply.report_id) == ("SUCCESS", report), reply.answer
    assert {q.report_id for q in netiq.sent} == {report}


@pytest.mark.anyio
@pytest.mark.parametrize("question, says", [
    ("update node count in ran dashboard", "Updated Nodes is 248"), ("update site count on RAN dashboard", "Updated Sites is 215"),
    ("list of update sites in RAN dashboard", None)])
async def test_an_update_count_is_a_figure_and_not_a_request(question, says):
    (reply,), _ = await _chat(question)
    assert reply.status == "SUCCESS" and "read-only" not in reply.answer
    assert says is None or says in reply.answer


@pytest.mark.anyio
async def test_the_next_figure_after_a_dashboard_answer():
    replies, netiq = await _chat("total count of updated sites in RAN dashboard for Bihar", "and removed sites?", "what about nodes?",
                                 "and new ones?", "and total sites?", "what about removed nodes in Gujarat?")
    said = ["Updated Sites is 215", "Removed Sites is 9", "Removed Nodes is 82", "New Nodes is 87", "Total Sites is 112,068", "Removed Nodes is 82"]
    for reply, words in zip(replies, said):
        assert reply.report_id == "RAN_DASHBOARD" and words in reply.answer, reply.answer
    assert [q.circle for q in netiq.sent] == ["BR"] * 5 + ["GJ"]


@pytest.mark.anyio
async def test_the_next_figure_keeps_the_dashboard_and_the_vendor():
    (_, nokia, _, txn), netiq = await _chat("Nokia updated nodes count on RAN dashboard", "and removed nodes?",
                                            "new sites count on MW dashboard", "and removed sites?")
    assert "RAN dashboard for Nokia, Removed Nodes" in nokia.answer and "MW dashboard, Removed Sites is 9" in txn.answer
    assert [q.report_id for q in netiq.sent] == ["RAN_DASHBOARD"] * 2 + ["MW_TXN_DASHBOARD"] * 2


@pytest.mark.anyio
@pytest.mark.parametrize("question", [
    "update site BR0456", "update the site name", "please update node count in RAN dashboard", "can you update the site count",
    "update node count to 500", "delete sites in RAN", "delete node count", "please delete all sites", "remove these nodes",
    "count the sites and delete nodes", "show the total and then remove sites", "update all sites in RAN", "add a new node in bihar",
    "list the sites, delete nodes in Bihar", "UPDATE sites SET name = 1"])
async def test_a_request_to_change_data_is_still_refused(question):
    (reply,), netiq = await _chat(question)
    assert reply.status == "NO_MATCH" and not netiq.sent, reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["how many sites were not updated in RAN", "How many sites have been removed since past 3 weeks in UW circle",
                                      "nodes updated on 5 Dec 2026 in Bihar", "how many nodes without GPS were updated in Bihar"])
async def test_what_the_list_does_not_answer_is_not_answered_with_it(question):
    (reply,), netiq = await _chat(question)
    assert not (reply.report_id or "").startswith("DASH_") or any(q.column_filters for q in netiq.sent), reply.answer
