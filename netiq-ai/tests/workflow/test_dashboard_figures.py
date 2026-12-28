"""NETIQ's RAN and Txn dashboards hold ready-made figures on cards (NMS Discovery, Node Discovery...). The chat answers with the
figure asked for, for a circle or circle by circle, never with how many figures there are (QA's points 11 and 12, 23 Dec)."""
import functools
import uuid

import pytest

from app.orchestrator.dashboard import pick, read_dashboard
from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.client import BackendTimeoutError
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext
from tests.fake_netiq import FakeNetiq

NMS = {"BR": 12, "GJ": 9, "MH": 40}  # RAN; the Txn dashboard has one more in each circle
CARDS = {"Node Inventory": ("Total Nodes", "New Nodes", "Removed Nodes", "No Cell Mapped Nodes", "Orphan Nodes"),
         "Site Inventory": ("Total Sites", "New Sites", "Stand Alone", "Stand Alone Ran"),
         "Cell Inventory": ("Total Cells2g", "Total Cells", "Total Cells5g", "New Cells", "New Cells5g"),
         "Hardware Inventory": ("Total Inventory", "New Inventory"),
         "Nms Inventory": ("Total Nms", "New Discovered Nms", "Updated Nms", "Deleted Nms")}


class Dashboards(FakeNetiq):
    """NETIQ's dashboards: figure number i of a card is i + 1 times a base; every circle together when none is asked."""
    more = 0  # added to NETIQ's own figures for all circles

    async def execute_report_query(self, query, user_permitted_circles=None, correlation_id=None):
        assert query.report_id in ("RAN_DASHBOARD", "MW_TXN_DASHBOARD")
        self.sent.append(query)
        if query.circle in self.down:
            raise BackendTimeoutError("no answer")
        txn, codes = query.report_id == "MW_TXN_DASHBOARD", [query.circle] if query.circle else list(NMS)
        nms = sum(NMS.get(c, 0) + (txn and c in NMS) for c in codes) + (0 if query.circle else self.more)
        self.rows = [{"section": card, "title": t, "prevValue": "10", "changePercent": "+1.00%", "circle": query.circle,
                      "vendor": query.filters.get("vendor"), "value": str(
            nms * (100 if card == "Node Inventory" else 1) * (i + 1))} for card, titles in CARDS.items() for i, t in enumerate(titles)]
        page = await super().execute_report_query(query)
        self.sent.pop()
        for row in page.data:
            row.pop("circle"), row.pop("vendor")
        return page


@functools.cache
def _service():  # one for the whole file: each test has its own session and its own NETIQ
    return chat_service_without_model()


async def _chat(*questions, netiq=None, circles=("*",)):
    netiq, service, sid = netiq or Dashboards([]), _service(), uuid.uuid4().hex
    service.retrieval.http_client = netiq
    user = UserContext(username="dash", permitted_circles=list(circles))
    return [await service.process_chat(ChatRequest(query=q, session_id=sid), user) for q in questions], netiq


@pytest.mark.anyio
@pytest.mark.parametrize("question, says", [
    ("Total NMS count of RAN Dashboard", "On NETIQ's RAN dashboard, Total NMS is 61 (previous 10, change +1.00%)."),
    ("total NMS count in RAN", "Total NMS is 61"),
    ("NMS count of the RAN dashboard for Bihar", "On NETIQ's RAN dashboard in Bihar, Total NMS is 12"),
    ("how many new nodes on the RAN dashboard in Gujarat", "RAN dashboard in Gujarat, New Nodes is 1,800"),
    ("total count of new nodes on RAN dashboard", "New Nodes is 12,200"),
    ("deleted NMS count on the RAN dashboard", "Deleted NMS is 244"),
    ("ghost nodes count on RAN dashboard", "Ghost Node is"),
    ("total 5G cells on the RAN dashboard in Bihar", "Total Cells (5G) is 36"),
    ("total NMS on TXN dashboard in Bihar", "On NETIQ's Txn dashboard in Bihar, Total NMS is 13"),
    ("MW dashboard NMS count in Bihar", "Txn → MW dashboard in Bihar, Total NMS is 13"),
    ("What is the total number of RAN sites displayed on the dashboard?", "Total Sites is 61"),
])
async def test_the_figure_asked_for_is_the_answer(question, says):
    (reply,), _ = await _chat(question)
    assert reply.status == "SUCCESS" and says in reply.answer and "record" not in reply.answer
    assert len(reply.table.rows) == 1


@pytest.mark.anyio
async def test_nms_discovery_of_a_circle_is_netiqs_whole_card():
    (reply,), netiq = await _chat("RAN NMS discovery count of BR circle")
    assert reply.answer == ("On NETIQ's RAN dashboard in Bihar: Total NMS 12, New Discovered NMS 24, Updated NMS 36, Deleted NMS 48.")
    assert [r["title"] for r in reply.table.rows] == ["Total NMS", "New Discovered NMS", "Updated NMS", "Deleted NMS"]
    assert [q.circle for q in netiq.sent] == ["BR"]


@pytest.mark.anyio
async def test_the_cells_are_added_up_as_on_netiqs_card():
    (reply,), _ = await _chat("total cells on RAN dashboard in Bihar")
    assert "Total Cells 72, Total Cells (2G) 12, Total Cells (4G) 24, Total Cells (5G) 36" in reply.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["circle wise NMS discovery count of RAN dashboard", "RAN dashboard circle wise NMS count",
                                      "NMS discovery count of every circle on the RAN dashboard circle-wise"])
async def test_circle_wise_figures_ask_the_dashboard_once_per_circle(question):
    (reply,), netiq = await _chat(question)
    rows = {r["circle"]: r["Total NMS"] for r in reply.table.rows}
    assert len(rows) == 23 and {c: n for c, n in rows.items() if n} == NMS and list(rows)[:3] == ["MH", "BR", "GJ"]
    assert "Maharashtra 40, Bihar 12, Gujarat 9." in reply.answer and "All circles: Total NMS 61" in reply.answer
    assert "differs" not in reply.answer and len(netiq.sent) == 24  # and once for NETIQ's own figure for all circles


@pytest.mark.anyio
async def test_circle_wise_discovery_on_both_dashboards():
    (reply,), netiq = await _chat("circle-wise Discovery counts on both RAN and TXN Dashboards")
    bihar = next(r for r in reply.table.rows if r["circle"] == "BR")
    assert (bihar["RAN dashboard: Total NMS"], bihar["Txn dashboard: Total NMS"]) == (12, 13)
    assert bihar["RAN dashboard: Total Nodes"] == 1200 and "RAN dashboard: Total Hardware" in bihar
    assert "NETIQ's RAN dashboard" in reply.answer and "NETIQ's Txn dashboard" in reply.answer
    assert {q.report_id for q in netiq.sent} == {"RAN_DASHBOARD", "MW_TXN_DASHBOARD"}


@pytest.mark.anyio
async def test_named_circles_side_by_side_and_the_top_one():
    (two, compare, top), _ = await _chat("NMS discovery count of RAN dashboard for BR, GJ and MH", "compare RAN NMS discovery in Bihar and Gujarat",
                                         "which circle has the most NMS on the RAN dashboard")
    assert [r["circle"] for r in two.table.rows] == ["MH", "BR", "GJ"] and "Together: Total NMS 61" in two.answer
    assert "Bihar 12, Gujarat 9" in compare.answer and len(compare.table.rows) == 2
    assert "Maharashtra 40" in top.answer and "1 of the 23 circles" in top.answer and len(top.table.rows) == 1


@pytest.mark.anyio
async def test_follow_ups_keep_the_figure():
    replies, _ = await _chat("Total NMS count of RAN Dashboard", "now for Gujarat", "how many are there?", "circle wise", "for all circles",
                             "same for the Txn dashboard", "next page")
    total, gujarat, again, by_circle, everywhere, txn, page = replies
    assert "Total NMS is 61" in total.answer and "in Gujarat, Total NMS is 9" in gujarat.answer and "in Gujarat, Total NMS is 9" in again.answer
    assert "Maharashtra 40" in by_circle.answer and "Total NMS is 61" in everywhere.answer
    assert "Txn dashboard" in txn.answer and "Total NMS is 64" in txn.answer and "no next page" in page.answer


@pytest.mark.anyio
async def test_one_vendors_figures_say_which_vendor():
    (one, moved), netiq = await _chat("Nokia NMS count on RAN dashboard in Bihar", "now for Gujarat")
    assert "RAN dashboard for Nokia in Bihar, Total NMS is 12" in one.answer
    assert "RAN dashboard for Nokia in Gujarat, Total NMS is 9" in moved.answer
    assert [(q.circle, q.filters.get("vendor", "").upper()) for q in netiq.sent] == [("BR", "NOKIA"), ("GJ", "NOKIA")]


@pytest.mark.anyio
async def test_follow_ups_after_the_whole_dashboard():
    (_, by_circle), _ = await _chat("show the RAN dashboard for Bihar", "circle wise")
    assert "All circles: Total NMS 61, Total Sites 61, Total Nodes 6,100" in by_circle.answer
    (_, nms), _ = await _chat("show Txn dashboard in Bihar", "NMS discovery count in Gujarat")
    assert "Txn dashboard in Gujarat: Total NMS 10" in nms.answer


@pytest.mark.anyio
async def test_for_all_circles_after_one_circle_is_the_same_report_again():
    rows = [{"circle": "AS" if i < 80 else "GJ", "nodeId": f"N{i}"} for i in range(380)]
    (one, every, listed), _ = await _chat("cabinet report in Assam", "for all circles", "how many circles are there in NETIQ", netiq=FakeNetiq(rows))
    assert "80 records" in one.answer and every.report_id == "RAN_CABINET_HARDWARE" and "380 records" in every.answer
    assert "23 geographic circles" in listed.answer


@pytest.mark.anyio
async def test_a_circle_asked_before_is_not_dropped_silently():
    (_, reply), _ = await _chat("RAN NMS discovery count of BR circle", "Total NMS count of RAN Dashboard")
    assert "Total NMS is 61" in reply.answer and "For only Bihar, add 'in Bihar'" in reply.answer


@pytest.mark.anyio
async def test_a_user_with_some_circles_gets_those_only():
    (reply,), netiq = await _chat("Total NMS count of RAN Dashboard", circles=["BR", "GJ"])
    assert "Bihar 12, Gujarat 9" in reply.answer and "Together: Total NMS 21" in reply.answer
    assert {q.circle for q in netiq.sent} == {"BR", "GJ"}
    with pytest.raises(PermissionError):
        await _chat("NMS discovery count of RAN dashboard in Kerala", circles=["BR", "GJ"])


@pytest.mark.anyio
async def test_a_circle_without_an_answer_is_named_and_an_empty_dashboard_is_said():
    (reply,), _ = await _chat("circle wise NMS count of RAN dashboard", netiq=Dashboards([], down=["GJ"]))
    assert reply.status == "PARTIAL" and "didn't answer for Gujarat" in reply.answer and "GJ" not in [r["circle"] for r in reply.table.rows]
    (empty,), _ = await _chat("NMS count of RAN dashboard in Kerala")
    assert empty.status == "EMPTY" and "no figures" in empty.answer and "in Kerala" in empty.answer


@pytest.mark.anyio
async def test_netiqs_own_figure_for_all_circles_is_said_when_the_circles_do_not_add_up_to_it():
    netiq = Dashboards([])
    netiq.more = 5
    (reply,), _ = await _chat("circle wise total NMS on RAN dashboard", netiq=netiq)
    assert "All circles: Total NMS 61." in reply.answer and "differs: Total NMS 66" in reply.answer


@pytest.mark.anyio
async def test_the_whole_dashboard_is_still_shown_but_not_called_records():
    (reply, many), _ = await _chat("show the RAN dashboard for Bihar", "RAN dashboard")
    assert "20 figures" in reply.answer and "20 figures" in many.answer and len(reply.table.rows) == 20


@pytest.mark.anyio
@pytest.mark.parametrize("question, says", [("band wise cell count on RAN dashboard", "ready-made"),
                                            ("NMS count on RAN dashboard for 20 Oct 2026", "date")])
async def test_what_the_dashboard_cannot_give_is_said(question, says):
    (reply,), netiq = await _chat(question)
    assert reply.status == "NO_MATCH" and says in reply.answer and not netiq.sent


@pytest.mark.parametrize("question", [
    "NMS servers in Bihar", "how many NMS servers in RAN", "RAN nodes by NMS", "how many nodes in RAN", "show the RAN dashboard", "dashboard BR",
    "what is NMS discovery?", "MW utilisation dashboard kahan milega", "latest audit result on the RAN dashboard", "list the new nodes of the RAN dashboard",
    "How many points does a direct Wireline connection get in TX discovery scoring?",
    "duplicate ip audit for bihar", "Duplicate IP Audit count", "Show AI predictions for missing parameters in Delhi", "RAN - Audit Insights"])
def test_other_questions_are_left_alone(question):
    from app.orchestrator.dashboard import read_dashboard
    assert read_dashboard(question, names_circle="BR" in question) is None


# The tiles of each discovery card, with the titles NETIQ sends (KpiBuilder.java)
KINDS = ("Total", "New", "Updated", "Removed")
TILES = [{"section": f"{card} Inventory", "title": title, "value": str(i)} for i, (card, title) in enumerate(
    [("Nms", t) for t in ("Total Nms", "New Discovered Nms", "Updated Nms", "Deleted Nms", "Not Updated NMS")]
    + [("Site", f"{k} Sites") for k in KINDS] + [("Node", f"{k} Nodes") for k in KINDS] + [("Hardware", f"{k} Inventory") for k in KINDS]
    + [("Cell", f"{k} Cells{t}") for k in KINDS for t in ("", "5g", "2g")]
    + [("Transmission", t) for t in ("Total Trans Link", "New Trans Link", "Updated Link", "Removed Link", "Modified Link")])]


def _titles(question, tiles=TILES):
    asked = read_dashboard(question)
    return [t["title"] for t in pick(tiles, asked.question, "ALL" if asked.reports == ("MW_TXN_DASHBOARD",) else None)]


@pytest.mark.parametrize("said, kind", [("update", "Updated"), ("updates of", "Updated"), ("updation of", "Updated"), ("modified", "Updated"),
                                        ("add", "New"), ("newly added", "New"), ("remove", "Removed"), ("delete", "Removed"), ("removal of", "Removed")])
def test_a_change_in_any_wording_is_its_own_figure_and_never_the_total(said, kind):
    """The server said "Total Sites is 112,068" for "Give me total count of update site in Ran Dashboard" (28 Dec)."""
    assert _titles(f"Give me total count of {said} site in Ran Dashboard") == [f"{kind} Sites"]
    assert _titles(f"total count of {said} node on RAN dashboard") == [f"{kind} Nodes"]
    assert _titles(f"total count of {said} hardware on RAN dashboard") == [f"{kind} Hardware"]
    assert _titles(f"how many {said} cells on RAN dashboard") == [f"{kind} Cells ({t})" for t in ("4G", "5G", "2G")]
    assert _titles(f"total count of {said} NMS on RAN dashboard") == [{"New": "New Discovered NMS", "Removed": "Deleted NMS"}.get(kind, "Updated NMS")]


def test_modified_links_are_a_figure_of_their_own():
    assert _titles("total count of modified links on Txn dashboard") == ["Modified Link"]
    assert _titles("total count of update links on Txn dashboard") == ["Updated Link"]


@pytest.mark.parametrize("said", ["not update", "not updated", "never updated", "with no update", "that haven't been updated", "without any update"])
def test_not_updated_is_never_the_updated_figure(said):
    assert _titles(f"how many NMS {said} on RAN dashboard") == ["Not Updated NMS"]
    assert _titles(f"how many sites {said} on RAN dashboard") == []


def test_a_change_the_dashboard_did_not_send_is_not_answered_with_the_total():
    assert _titles("total count of updated sites on RAN dashboard", [t for t in TILES if t["title"] != "Updated Sites"]) == []
    assert _titles("give me an update on total sites on RAN dashboard") == ["Total Sites"]  # "an update" is news, not a figure
