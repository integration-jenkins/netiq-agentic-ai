"""The lists behind the NETIQ dashboard tiles are chatbot reports, batch 4 (11 Dec).

NETIQ serves every tile list from POST /api/kpis/{kpi} and reads the tile only from `filters` (dashboard, kpi, and the
domain as subCategory), so each report adds its tile to the filters (`api.body_extra.filters`). A tile is picked only
when the question names it; a 2G/4G/5G word goes to NETIQ as the technology filter.
"""
import pytest

from app.llms.report_selector import default_report_selector
from app.orchestrator import chat_service
from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.client import report_request
from src.schemas.chat import ChatRequest
from src.schemas.reports import ReportQuery
from src.schemas.user import UserContext
from src.settings.loader import load_report_definition
from tests.fake_netiq import FakeNetiq


def test_the_tile_goes_inside_the_filters_with_the_users_own_filters():
    api = load_report_definition("DASH_NEW_CELLS")["api"]
    _, body = report_request(ReportQuery(report_id="DASH_NEW_CELLS", circle="BR", filters={"technology": "5G"}), api, "BR")
    assert body["filters"] == {"circle": "BR", "technology": "5G", "dashboard": "CELL_INVENTORY", "kpi": "NEW CELLS",
                               "subCategory": "RAN"}


@pytest.mark.parametrize("question, report", [
    ("new nodes in bihar", "DASH_NEW_NODES"),
    ("how many new sites in bihar", "DASH_NEW_SITES"),
    ("removed sites bihar", "DASH_REMOVED_SITES"),
    ("new 5g cells bihar", "DASH_NEW_CELLS"),
    ("sites with no gps", "DASH_SITES_NO_GPS"),
    ("removed nms", "DASH_DELETED_NMS"),  # "deleted nms" alone opens the Decommission Ledger (29 Dec)
    ("modified links punjab", "DASH_MODIFIED_LINKS"),
    ("show 5g cells in bihar", "RAN_CELL_5G"),  # no tile word: the cell list, as before
])
def test_questions_pick_the_tile_lists(question, report):
    assert default_report_selector.select_report(question).report_id == report


# Tiles of NETIQ's Txn dashboard: with the type RAN it sent every site (146,265) for all four of them (server, 28 Dec)
TXN_SITE_TILES = {"DASH_STANDALONE_SITES": "STANDALONE MW/UBR", "DASH_STANDALONE_RAN_SITES": "STAND ALONE RAN",
                  "DASH_STANDALONE_SITES_NO_GPS": "STAND ALONE NO GPS", "DASH_RAN_MATCHED_SITES": "RAN MATCHED"}


@pytest.mark.parametrize("report, kpi", TXN_SITE_TILES.items())
def test_the_txn_site_tiles_are_asked_of_the_txn_dashboard(report, kpi):
    api = load_report_definition(report)["api"]
    for asked, sent in (({}, "ALL"), ({"technology": "MW"}, "MW"), ({"technology": "UBR"}, "UBR")):
        _, body = report_request(ReportQuery(report_id=report, circle="BR", filters=asked), api, "BR")
        assert (body["filters"]["kpi"], body["filters"]["subCategory"], body["filters"]["circle"]) == (kpi, sent, "BR")


@pytest.mark.parametrize("question, report", [
    ("standalone sites in bihar", "DASH_STANDALONE_SITES"),
    ("standalone MW sites in Bihar", "DASH_STANDALONE_SITES"),  # NETIQ's screen: "Standalone MW", "Standalone UBR"
    ("how many standalone UBR sites", "DASH_STANDALONE_SITES"),
    ("standalone MW/UBR sites", "DASH_STANDALONE_SITES"),
    ("standalone RAN sites in Bihar", "DASH_STANDALONE_RAN_SITES"),
    ("standalone sites without GPS in Bihar", "DASH_STANDALONE_SITES_NO_GPS"),
    ("Txn sites without lat long", "DASH_STANDALONE_SITES_NO_GPS"),
    ("RAN matched sites in Bihar", "DASH_RAN_MATCHED_SITES"),
    ("RAN sites with Txn in Bihar", "DASH_RAN_MATCHED_SITES"),
    ("sites without gps in RAN", "DASH_SITES_NO_GPS"),
    ("MW sites in Bihar", "MW_UBR_SITE_INVENTORY"),
])
def test_the_txn_site_tiles_by_the_names_on_netiqs_screen(question, report):
    assert default_report_selector.select_report(question).report_id == report


@pytest.mark.anyio
@pytest.mark.parametrize("question, report, kind", [
    ("standalone MW sites in Bihar", "DASH_STANDALONE_SITES", "MW"), ("how many standalone UBR sites in Bihar", "DASH_STANDALONE_SITES", "UBR"),
    ("standalone sites in Bihar", "DASH_STANDALONE_SITES", None), ("standalone RAN sites in Bihar", "DASH_STANDALONE_RAN_SITES", None),
    ("RAN sites with Txn in Bihar", "DASH_RAN_MATCHED_SITES", None)])
async def test_the_chat_asks_for_the_type_and_never_calls_the_answer_ran(question, report, kind):
    netiq, service = FakeNetiq([{"siteId": "S1", "circle": "BR"}]), chat_service_without_model()
    service.retrieval.http_client = netiq
    reply = await service.process_chat(ChatRequest(query=question, session_id="tiles"), UserContext(username="t", permitted_circles=["*"]))
    assert (reply.status, reply.report_id, "RAN - " in reply.answer) == ("SUCCESS", report, False), reply.answer
    assert [(q.report_id, q.circle, q.filters.get("technology")) for q in netiq.sent] == [(report, "BR", kind)]


# A vendor or circle between the words of a report's name: "standalone Nokia sites" asked "RAN or MW/UBR?" (28 Dec)
@pytest.mark.parametrize("question, report", [
    ("standalone Nokia sites in Bihar", "DASH_STANDALONE_SITES"),
    ("how many standalone Nokia's sites", "DASH_STANDALONE_SITES"),
    ("standalone Bihar Nokia sites", "DASH_STANDALONE_SITES"),
    ("standalone Uttar Pradesh East sites", "DASH_STANDALONE_SITES"),
    ("standalone Radwin UBR sites", "DASH_STANDALONE_SITES"),
    ("standalone Nokia RAN sites in Bihar", "DASH_STANDALONE_RAN_SITES"),
    ("standalone Ericsson sites without GPS", "DASH_STANDALONE_SITES_NO_GPS"),
    ("Txn Nokia sites without lat long", "DASH_STANDALONE_SITES_NO_GPS"),
    ("RAN matched Nokia sites in Bihar", "DASH_RAN_MATCHED_SITES"),
    ("RAN Nokia sites with Txn in Bihar", "DASH_RAN_MATCHED_SITES"),
    ("new Nokia sites in Bihar", "DASH_NEW_SITES"),
    ("removed Nokia nodes in Bihar", "DASH_REMOVED_NODES"),
    ("compare Mumbai and New Delhi 4G cells", "RAN_CELL_4G"),  # the city, not NETIQ's "New Cells"
    ("Nokia sites in Bihar", None),  # no tile word: still "RAN, MW/UBR or both?"
])
def test_a_vendor_or_circle_inside_a_reports_name_does_not_hide_it(question, report):
    assert default_report_selector.select_report(question).report_id == report


@pytest.mark.anyio
@pytest.mark.parametrize("question, report, kind", [
    ("standalone Nokia sites in Bihar", "DASH_STANDALONE_SITES", None),
    ("how many standalone Nokia MW sites in Bihar", "DASH_STANDALONE_SITES", "MW"),
    ("RAN sites with Txn of Nokia in Bihar", "DASH_RAN_MATCHED_SITES", None)])
async def test_the_vendor_is_sent_once_the_server_check_has_proved_it(monkeypatch, question, report, kind):
    netiq, service = FakeNetiq([{"siteId": "S1", "circle": "BR", "vendor": "Nokia"}]), chat_service_without_model()
    service.retrieval.http_client = netiq
    ask = lambda: service.process_chat(ChatRequest(query=question, session_id="v"), UserContext(username="t", permitted_circles=["*"]))
    refused = await ask()
    assert (refused.status, netiq.sent) == ("NO_MATCH", []) and "by vendor yet" in refused.answer  # never every vendor's sites
    checked = load_report_definition(report)
    checked["api"]["vendor_filter"] = True  # what the server check writes into the report's file
    monkeypatch.setattr(chat_service, "load_report_definition", lambda r: checked if r == report else load_report_definition(r))
    reply = await ask()
    assert (reply.status, reply.report_id) == ("SUCCESS", report), reply.answer
    assert [(q.circle, q.filters.get("vendor"), q.filters.get("technology")) for q in netiq.sent] == [("BR", "Nokia", kind)]
