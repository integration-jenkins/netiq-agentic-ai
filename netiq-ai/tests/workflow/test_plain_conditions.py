"""A condition asked in plain words opens NETIQ's own list for it (31 Dec, server).

"How many MW nodes in Bihar doesn't have mw links" gave every MW link: only "MW node with no links", the report's own name,
was understood. The chat now reads what is missing, repeated or different, and asks for the list in NETIQ's words. When NETIQ
has no such list it says so: never every record instead.
"""
import functools
import uuid

import pytest

from app.orchestrator.plain_conditions import in_report_words, ready_lists
from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.client import report_request
from src.schemas.chat import ChatRequest
from src.schemas.reports import ReportQuery
from src.schemas.user import UserContext
from src.settings.loader import load_report_definition
from tests.fake_netiq import FakeNetiq


@functools.cache
def _service():
    return chat_service_without_model()


async def _chat(question):
    netiq, service = FakeNetiq([{"circle": "BR", "nodeId": f"N{i}", "domain": "MW"} for i in range(3)], no_circles=True), _service()
    service.retrieval.http_client = netiq
    user = UserContext(username="plain", permitted_circles=["*"])
    return await service.process_chat(ChatRequest(query=question, session_id=uuid.uuid4().hex), user), netiq


@pytest.mark.anyio
@pytest.mark.parametrize("question, circle", [
    ("how many MW nodes in Bihar doesn't have mw links", "BR"),
    ("i am asking MW nodes which are not present in MW Link report", None),
    ("MW Node with No Links in Bihar", "BR"),
])
async def test_the_questions_from_the_server(question, circle):
    reply, netiq = await _chat(question)
    assert reply.report_id == "NH_NODES_NO_LINK", reply.answer
    assert [(q.report_id, q.circle, q.filters.get("technology")) for q in netiq.sent] == [("NH_NODES_NO_LINK", circle, "MW")]
    assert "Txn → MW - Nodes With No Link" in reply.answer  # not "RAN": NETIQ keeps this list for MW and UBR only


@pytest.mark.parametrize("filters, kind", [({}, "ALL"), ({"technology": "MW"}, "MW"), ({"technology": ["MW", "UBR"]}, "ALL")])
def test_nodes_with_no_link_are_asked_of_the_txn_side(filters, kind):
    """Without a type NETIQ looks among the RAN nodes and sends 0 records."""
    api = load_report_definition("NH_NODES_NO_LINK")["api"]
    _, body = report_request(ReportQuery(report_id="NH_NODES_NO_LINK", filters=filters), api, "BR")
    assert body["filters"]["subCategory"] == kind and body["auditSubCategory"] == "NODE WITH NO LINK"


WAYS = ["{what} that don't have {thing}", "{what} in Bihar without any {thing}", "{what} whose {thing} is missing",
        "{what} jinka {thing} nahi hai", "{what} with zero {thing}", "how many {what} do not have a {thing} in Punjab",
        "{what} where {thing} is not available", "{what} not having {thing}"]


@pytest.mark.parametrize("way", WAYS)
def test_every_list_of_something_missing_is_known_from_its_name(way):
    """The lists come from the report names in the catalog, so a new "X Missing Y" report needs no new rule."""
    from app.llms.report_selector import default_report_selector
    lists = ready_lists()
    assert len(lists) >= 14
    wrong = {}
    for report, (what, thing) in lists.items():
        question = way.format(what=what, thing=thing)
        got = default_report_selector.select_report(in_report_words(question)).report_id
        if got != report:
            wrong[question] = got
    assert not wrong


@pytest.mark.anyio
@pytest.mark.parametrize("question, report", [
    ("MW nodes in Bihar that do not have any link", "NH_NODES_NO_LINK"),
    ("list the MW nodes missing from the link report", "NH_NODES_NO_LINK"),
    ("nodes jinka koi link nahi hai Bihar", "NH_NODES_NO_LINK"),
    ("nodes that are not connected to any link", "NH_NODES_NO_LINK"),
    ("nodes not mapped to any cell in Bihar", "NH_NODES_NO_CELL"),
    ("nodes jinka naam nahi hai", "NH_NODES_MISSING_NAME"),
    ("cells where tac is not present in Delhi", "NH_CELLS_MISSING_TAC"),
    ("2g cells that don't have lac", "DASH_CELLS_MISSING_LAC"),
    ("which mw links are not carrying traffic", "NH_LINKS_NO_TRAFFIC"),
    ("links with zero traffic", "NH_LINKS_NO_TRAFFIC"),
    ("ip addresses that do not have a vlan", "NH_IP_MISSING_VLAN"),
    ("nodes without user plane ip", "NH_NODES_MISSING_UPLANE"),
    ("boards that don't have a serial number in Bihar", "DASH_HARDWARE_MISSING_SERIAL"),
    ("which sites do not have lat long", "DASH_SITES_NO_GPS"),
    ("sites without coordinates", "DASH_SITES_NO_GPS"),
    ("RAN sites which do not have any MW or UBR", "DASH_STANDALONE_RAN_SITES"),
    ("mw sites which are not in RAN", "DASH_STANDALONE_SITES"),
    # the same thing more than once
    ("RAN nodes that have the same node id twice in Bihar", "AUDIT_DUPLICATE_NODE"),
    ("ran nodes appearing more than once", "AUDIT_DUPLICATE_NODE"),
    ("same ip used on more than one node", "AUDIT_DUPLICATE_IP"),
    ("4g cells which are repeated in Bihar", "AUDIT_DUPLICATE_4G_CELL"),
    ("equipment that is repeated in Bihar", "AUDIT_DUPLICATE_EQUIPMENT"),
    # what the records are, said after them
    ("mw nodes that are orphan in Bihar", "MW_TXN_ORPHAN_NODES"),
    ("links which are orphan in Bihar", "NH_ORPHAN_LINKS"),
    # two sides that differ
    ("hops where frequency is different at both ends", "MW_NON_MATCHED_FREQUENCY"),
    ("hops where hop type is not the same on both sides", "MW_NON_MATCHED_HOP_TYPE"),
    ("hops whose bandwidth does not match at two ends", "MW_NON_MATCHED_CHANNEL_BANDWIDTH"),
    ("hops whose configuration is different from the plan", "MW_PLANNED_VS_CONFIGURED"),
    ("links having weak signal in Bihar", "NH_DEGRADED_RSL_LINKS"),
    # and the plain lists stay what they were
    ("frequency mismatch hops in bihar", "MW_NON_MATCHED_FREQUENCY"),
    ("orphan txn links", "MW_ORPHAN_TXN_LINKS"),
    ("Txn sites that don't have lat long", "DASH_STANDALONE_SITES_NO_GPS"),  # the Txn side has a list of its own
    ("mw sites without coordinates", "DASH_STANDALONE_SITES_NO_GPS"),
    ("duplicate RAN nodes in Bihar", "AUDIT_DUPLICATE_NODE"),  # gave the MW list: the words stood in another order
    ("orphan MW nodes in Bihar", "MW_TXN_ORPHAN_NODES"),
    ("list of weak MW links in Bihar", "NH_DEGRADED_RSL_LINKS"),
    ("list of unresolved 4G sites in Gujarat", "STITCHING_END_TO_END_SERVICE_REPORT"),
    ("how many mw links are in Bihar", "MW_TRANSMISSION_LINK_INVENTORY"),
    ("how many mw nodes are in Bihar", "MW_UBR_NODE_INVENTORY"),
    ("4g cells in Bihar", "RAN_CELL_4G"),
])
async def test_the_list_a_plain_question_opens(question, report):
    reply, netiq = await _chat(question)
    assert reply.report_id == report, reply.answer
    assert {q.report_id for q in netiq.sent} == {report}


@pytest.mark.parametrize("question", [
    "how many mw links are in Bihar", "missing parameter predictions in Bihar", "cells where EARFCN DL is not 1300",
    "4G cells that are not missing TAC", "which sites are not stitched in Bihar", "ghost nodes in Bihar", "same for Punjab",
    "Show all 5G sites in BR with missing gateway IP.", "why is stitching missing for site AB1234", "mw nodes with links in Bihar",
    "stitching report where Z Node Name is empty in Gujarat", "missing VLAN count in 4G network IP audit",
    "Show me all sites in Bihar where the microwave link is degraded.", "Show sites missing GPS coordinates",
    "Which sites lack coordinates, and where can they be imputed from?", "When is a microwave link marked as degraded?",
    "What is a orphan txn link and what is its count for PAN India ?", "why do nodes not have links", "unprotected hop 1+0 links",
    "Which hops in Bihar can be upgraded to wider channel without a hardware change?",
    "delete the nodes in Bihar", "no", "what is the link report", "vendor wise count of nodes",
])
def test_other_questions_stay_as_typed(question):
    assert in_report_words(question) == question


@pytest.mark.anyio
@pytest.mark.parametrize("question, said", [
    ("how many sites in Bihar don't have boards", "boards"),
    ("nodes without any board in Bihar", "board"),
    ("cells that do not have a vlan", "vlan"),
    ("mw nodes that are not present in the vlan report", "vlan"),
    ("4G cells that don't have PCI in Bihar", "pci"),  # no such column: gave the count of all 4G cells
    ("which mw nodes have links in Bihar", "opposite list"),
    ("MW aur UBR dono links wale sites Bihar me", "both mw and ubr"),  # opened every site; the SQL Agent can answer it
])
async def test_a_list_netiq_does_not_have_is_said_and_never_replaced_by_every_record(question, said, monkeypatch):
    import app.orchestrator.chat_service as chat
    monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", False)
    reply, netiq = await _chat(question)
    assert reply.status == "NO_MATCH" and reply.table is None and netiq.sent == []
    assert said in reply.answer.lower()


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["4G cells that don't have a latitude in Bihar", "4G cells not having any latitude in Bihar",
                                      "4G cells lacking latitude in Bihar"])
async def test_a_column_without_a_value_in_any_wording_is_a_condition(question):
    """The report has the column, so NETIQ filters by it: never the count of all cells."""
    reply, netiq = await _chat(question)
    assert reply.report_id == "RAN_CELL_4G", reply.answer
    assert {(c["header"], c["operator"]) for q in netiq.sent for c in q.column_filters} == {("Latitude", "IS_EMPTY")}


@pytest.mark.anyio
async def test_a_ran_question_is_not_answered_with_the_txn_list():
    reply, netiq = await _chat("how many RAN nodes don't have links in Bihar")
    assert reply.status == "NO_MATCH" and netiq.sent == [] and "MW and UBR" in reply.answer


@pytest.mark.anyio
async def test_the_condition_stays_in_the_next_question():
    netiq, service, sid = FakeNetiq([], no_circles=True), _service(), uuid.uuid4().hex
    service.retrieval.http_client = netiq
    user = UserContext(username="plain", permitted_circles=["*"])
    for question in ("how many MW nodes in Bihar don't have mw links", "now for Gujarat"):
        await service.process_chat(ChatRequest(query=question, session_id=sid), user)
    assert [(q.report_id, q.circle, q.filters.get("technology")) for q in netiq.sent] == [
        ("NH_NODES_NO_LINK", "BR", "MW"), ("NH_NODES_NO_LINK", "GJ", "MW")]
