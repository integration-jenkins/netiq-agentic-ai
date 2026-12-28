"""The QA team's points 17, 18 and 19 of 24 Dec: the column names of the dashboards' cards, a value counted under a named
column, and tables with the headers and the order of NETIQ's screen. Made-up records, on a stand-in NETIQ that filters them."""
import uuid

import pytest

from app.orchestrator.dashboard import columns_asked
from app.orchestrator.screen_columns import card_columns, screen_columns, table_headers
from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.client import BackendTimeoutError
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext
from src.settings.loader import load_catalog_config, load_report_definition
from tests.fake_netiq import FakeNetiq

QA_17 = "Provide the column names available under the Total Cell Name tab in RAN Cell Discovery."
QA_18 = "RAN site report under the node type column total count of enodeb"

# 60 eNodeB sites (20 of them in Kerala), 25 gNodeB, 10 SRAN and 5 without a node type
SITES = [{"circle": "KL" if i < 20 else "PB", "siteId": f"S{i}", "nmsName": "EMS-1", "vendor": "Nokia" if i % 4 else "NOKIA",
          "nodeType": "ENODEB" if i < 60 else "GNODEB" if i < 85 else "SRANBS" if i < 95 else None} for i in range(100)]
# One record of the IP report as NETIQ sends it: raw field names, its own order, and a field no screen shows
IP_ROW = {"status": "FAILED", "nmsIp": "10.0.0.1", "nmsName": "EMS-1", "ipType": "IPV4", "frequency": 2, "planeType": "OAM",
          "insertDate": "2026-11-20T10:00:00+00:00", "vendor": "Nokia", "ipDescription": "OAM", "circle": "KL", "siteId": "S1",
          "nodeId": "N1", "nodeName": "Node 1", "nodeIp": "10.0.0.2", "subnetMask": "255.255.255.0", "gatewayIp": "10.0.0.3",
          "vlanId": "12", "remoteCoreIp": "10.0.0.4", "destinetionIp": "10.0.0.5", "issueExpected": "Missing GW"}


async def _chat(*questions, rows=SITES, netiq=None):
    service, sid = chat_service_without_model(), uuid.uuid4().hex
    service.retrieval.http_client = netiq or FakeNetiq(rows)
    user = UserContext(username="qa-24dec", permitted_circles=["*"])
    return [await service.process_chat(ChatRequest(query=q, session_id=sid), user) for q in questions]


# --- 17: the columns behind a dashboard's cards -------------------------------------------------------------------

@pytest.mark.anyio
async def test_the_columns_of_a_card_in_qas_words_and_the_next_question_in_the_same_chat():
    columns, sites = await _chat(QA_17, QA_18)
    names = [r["columnName"] for r in columns.table.rows]
    assert columns.status == "SUCCESS" and names == [h for _, h in card_columns("RAN", "CELL_INVENTORY")]
    assert "RAN Cell Discovery has 18 columns: Circle, Cell Id, Cell Name" in columns.answer
    assert sites.report_id == "RAN_SITE_INVENTORY" and "60 records" in sites.answer


CARDS = [
    ("column names of Total NMS in RAN NMS Discovery", [("RAN NMS Discovery", "RAN", "NMS_INVENTORY")]),
    ("Provide the column names under Total Sites in RAN Site Discovery", [("RAN Site Discovery", "RAN", "SITE_INVENTORY")]),
    ("columns in New Nodes report under RAN node discovery", [("RAN Node Discovery", "RAN", "NODE_INVENTORY")]),
    ("what columns are in Total Hops on MW dashboard", [("MW Transmission Discovery", "Txn", "TRANSMISSION_INVENTORY")]),
    ("column names of UBR node discovery", [("UBR Node Discovery", "Txn", "NODE_INVENTORY")]),
    ("column names of the hardware card on the RAN dashboard", [("RAN Hardware Discovery", "RAN", "HARDWARE_INVENTORY")]),
    ("column names of standalone RAN in site discovery", [("Txn Site Discovery", "Txn", "SITE_INVENTORY")]),
    ("column names of total cells", [("RAN Cell Discovery", "RAN", "CELL_INVENTORY")]),
    ("column names of network IP audit missing core", [("Network IP Audit, Missing Core", "RAN", "IP_AUDIT_MISSING_CORE")]),
    ("column names of AI site inference on RAN dashboard", [("AI Inference (sites)", "RAN", "AI_INFERENCE_SITE")]),
    ("column names of duplicate nodes on MW dashboard", [("MW Duplicate Nodes", "Txn", "DUPLICATE_NODES")]),
    ("column names available in Missing Hardware KPI report on RAN dashboard", "AUDIT_HARDWARE_HEALTH"),
    ("column names of duplicate cell 4G in audit insights", "AUDIT_DUPLICATE_4G_CELL"),
    ("column names of non matched frequency on MW dashboard", "MW_NON_MATCHED_FREQUENCY"),
    ("column names of capacity wise hops on Txn dashboard", "MW_CAPACITY_HOP"),
    ("column names of audit insights", []),
    ("column names of new cells report", None), ("column names of RAN site report", None), ("column names of AI RAN duplicate dashboard", None),
]


@pytest.mark.parametrize("question, cards", CARDS)
def test_which_card_or_report_the_columns_are_asked_of(question, cards):
    assert columns_asked(question) == cards


def test_every_card_and_every_report_a_figure_opens_has_its_columns():
    from app.orchestrator import dashboard
    for board, keys in {"RAN": 5, "Txn": 5}.items():
        assert sum(bool(card_columns(board, key)) for key, _ in dashboard._LISTS.values()) == keys
    reports = {r for _, r in (*dashboard._OPENS_ON_RAN, *dashboard._OPENS_ON_TXN)} | set(dashboard._CHART_OPENS.values())
    assert all(screen_columns(r) for r in reports)


@pytest.mark.anyio
async def test_the_whole_dashboard_lists_each_card():
    both, one = await _chat("give me the column names available in all KPI reports of RAN and MW dashboards", "column names of audit insights")
    assert len({r["card"] for r in both.table.rows}) == 10 and [c.field for c in both.table.columns] == ["card", "columnName", "field"]
    assert one.status == "AMBIGUOUS" and "Duplicate IP" in one.answer


@pytest.mark.anyio
@pytest.mark.parametrize("before, question, report_id", [
    ("RAN site report", "what are its column names", "RAN_SITE_INVENTORY"),
    ("RAN site report", "column names of cabinet report", "RAN_CABINET_HARDWARE"),
    ("column names of cells", "4G", "RAN_CELL_4G"),
])
async def test_the_columns_of_the_report_shown_before_or_named_now(before, question, report_id):
    reply = (await _chat(before, question))[1]
    assert reply.report_id == report_id and " columns: Circle, " in reply.answer


@pytest.mark.anyio
async def test_column_names_of_nothing_asks_which_report_and_how_many_columns_says_how_many():
    nothing, many = await _chat("column names", "how many columns are in RAN site report")
    assert nothing.status == "AMBIGUOUS" and "Which report" in nothing.answer
    assert f"has {len(screen_columns('RAN_SITE_INVENTORY'))} columns" in many.answer


# --- 18: a value counted under a named column ---------------------------------------------------------------------

@pytest.mark.anyio
@pytest.mark.parametrize("question, count", [
    ("What is the total count of eNodeB under the Node Type column in the RAN Site Report?", 60), (QA_18, 60),
    ("total number of eNodeB in RAN site report", 60), ("RAN site report where node type is gNodeB", 25),
    ("RAN site report me node type column me kitne SRAN hai", 10), ("how many eNodeB under node type column in RAN site report for Kerala", 20),
    ("count of node type column in RAN site report", 95),
    # 24 Dec, local: "of" opened the eNodeB report instead
    ("give me enodeb count of ran site report of kl circle", 20), ("eNodeB count for the RAN site report", 60),
    ("enodeb count in RAN site inventory", 60), ("give me the count of enodeb RAN site report", 60), ("RAN site report gnodeb count", 25),
    ("RAN site report where node type is empty", 5), ("count of empty node type in RAN site report", 5),
])
async def test_a_value_counted_under_a_column(question, count):
    (reply,) = await _chat(question)
    assert reply.report_id == "RAN_SITE_INVENTORY" and f"{count} records" in reply.answer


@pytest.mark.anyio
async def test_a_node_type_of_the_node_report_is_its_own_report_and_the_filter_stays_for_the_next_circle():
    nodes, own_report, no_site_report = await _chat(
        "count of BTS under node type column in RAN node report", "enodeb count of RAN node report", "give me the enodeb count")
    assert [r.report_id for r in (nodes, own_report, no_site_report)] == ["RAN_BTS", "RAN_ENODEB", "RAN_ENODEB"]
    _, kerala = await _chat(QA_18, "now for Kerala")
    assert "20 records" in kerala.answer and "ENODEB" in kerala.answer


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["count of empty records in the RAN site report", "how many blank rows in RAN site report",
                                      "RAN site report me kitne empty records hai"])
async def test_empty_records_without_a_column_asks_which_one(question):
    """24 Dec, local: "empty" was left out and every record was counted."""
    netiq = FakeNetiq(SITES)
    asked, answer = await _chat(question, "count of empty node type in RAN site report", netiq=netiq)
    assert asked.status == "AMBIGUOUS" and "Which column" in asked.answer and "Node Type" in asked.answer
    assert "records" not in asked.answer.split("?")[0] and answer.answer.startswith("There are 5 records")


@pytest.mark.anyio
async def test_another_spelling_is_looked_up_and_never_counts_a_longer_value():
    cells = [{"circle": "KL", "cellId": f"C{i}", "vendorName": "NOKIA" if i % 2 else "Nokia", "cellAdminStatus": "LOCKED" if i < 7 else "UNLOCKED"} for i in range(50)]
    locked, nothing, flavour, vendor = await _chat("how many locked under admin status column in 4G cell report",
                                           "how many lock under admin status column in 4G cell report",
                                           "how many ABC under the flavour column in 4G cell report",
                                           "How many Nokia under vendor column in cabinet report", rows=cells)
    assert "7 records" in locked.answer and "Admin Status is LOCKED" in locked.answer
    assert "no records" in nothing.answer and "check the spelling" in nothing.answer
    assert "no column called 'flavour'" in flavour.answer and vendor.answer.startswith("There are 50 records")


@pytest.mark.anyio
async def test_nothing_found_stays_the_answer_when_the_spelling_cannot_be_looked_up():
    class NoLookUp(FakeNetiq):
        async def execute_report_query(self, query, **kwargs):
            if any(c["operator"] == "CONTAINS" for c in query.column_filters):
                raise BackendTimeoutError("no answer")
            return await super().execute_report_query(query, **kwargs)

    (reply,) = await _chat("how many locked under admin status column in 4G cell report", netiq=NoLookUp([]))
    assert reply.status == "EMPTY" and "no records" in reply.answer


# --- 19: tables with the headers and the order of NETIQ's screen --------------------------------------------------

@pytest.mark.anyio
async def test_the_table_reads_as_on_netiqs_screen():
    (reply,) = await _chat("What is the total count of the IP Address Validation Report?", rows=[{**IP_ROW, "newField": 1}] * 3)
    headers = [c.label for c in reply.table.columns]
    on_screen = [h for _, h in screen_columns("AUDIT_IP_VALIDATION")]
    assert "3 records" in reply.answer and headers == [h for h in on_screen if h in headers] and len(headers) >= 15
    assert headers[:6] == ["CIRCLE", "SITE ID", "Node ID", "NODE NAME", "IP ADDRESS", "IP DESCRIPTION"]  # as NETIQ writes them
    assert headers.index("Destination IP") < headers.index("ISSUES") < headers.index("Status")
    assert "newField" not in [c.field for c in reply.table.columns] and reply.table.rows[0]["newField"] == 1  # still in the record


def test_table_headers_keep_picked_columns_asked_fields_and_records_we_do_not_know():
    keys = list(IP_ROW)
    assert list(table_headers("AUDIT_IP_VALIDATION", ["status", "nodeId"], picked=True).items()) == [("status", "Status"), ("nodeId", "Node ID")]
    assert "planeType" not in table_headers("AUDIT_IP_VALIDATION", keys)
    assert "planeType" in table_headers("AUDIT_IP_VALIDATION", keys, also=["planeType"])
    assert list(table_headers("AUDIT_IP_VALIDATION", ["kpi_name", "nodeId", "kpi_value"])) == ["nodeId", "kpi_name", "kpi_value"]


def test_every_report_with_columns_has_headers_for_its_own_fields():
    for rep in load_catalog_config()["reports"]:
        if (load_report_definition(rep["id"]) or {}).get("columns"):
            listed = screen_columns(rep["id"])
            assert listed and all(field and header for field, header in listed), rep["id"]


@pytest.mark.parametrize("report_id, first, last, hidden", [
    ("STITCHING_END_TO_END_SERVICE_REPORT", ["Circle", "Service ID", "RAN Site ID", "Technology", "Status", "Plane", "IP Address", "GW IP", "VLAN"], "Processed At", "aendPortType"),
    ("NH_NODES_MISSING_NAME", ["Circle", "Node ID", "Node Name", "Site ID", "Technology", "Node Type"], "Processed At", "duplicateValue"),
    ("NH_ORPHAN_LINKS", ["CIRCLE", "LINK ID", "LINK NAME", "EQUIPMENT 1 MODEL"], "Processed At", "rowNo")])
def test_the_stitching_and_health_tables_read_as_on_netiqs_screen(report_id, first, last, hidden):
    """24 Dec, server: the stitching table had NETIQ's field names ("Gateway Ip", "Aend Port Type") in the order of its reply."""
    aliases = load_report_definition(report_id)["response_mapping"].get("field_aliases") or {}
    sent = [aliases.get(f, f) for f, _ in screen_columns(report_id)][::-1] + ["confidenceScore", hidden]
    headers = list(table_headers(report_id, sent).values())
    assert headers[:len(first)] == first and headers[-1] == last and None not in headers


def test_only_reports_never_seen_with_records_have_no_columns():
    assert [r["id"] for r in load_catalog_config()["reports"] if not screen_columns(r["id"])] == ["NODE_DEPENDENT_SITES", "MW_LINK_DEGRADATION_TREND"]
