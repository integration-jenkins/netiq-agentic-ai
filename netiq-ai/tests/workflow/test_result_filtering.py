"""Filtering the answer shown: by circle, vendor, any column value, columns, sort and first N."""
import itertools

import pytest

from app.orchestrator import result_filter
from scripts.eval_orchestrator import chat_service_without_model
from src.adapters.netiq_http.client import NetIQHttpClient  # noqa: F401
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext
from tests.fake_netiq import FakeNetiq

COLUMNS = [("nodeId", "Node ID"), ("nodeName", "Node Name"), ("vendor", "Vendor"), ("circle", "Circle"),
           ("capacity", "Capacity")]
ROWS = [
    {"nodeId": "N1", "nodeName": "PAT-01", "vendor": "Nokia", "circle": "BR", "capacity": 100},
    {"nodeId": "N2", "nodeName": "PAT-02", "vendor": "Ericsson", "circle": "BR", "capacity": 300},
    {"nodeId": "N3", "nodeName": "DEL-01", "vendor": "Huawei", "circle": "DL", "capacity": 200},
    {"nodeId": "N4", "nodeName": "DEL-02", "vendor": None, "circle": "DL", "capacity": None},
]
CIRCLES = {"BR": "Bihar", "DL": "Delhi"}
VENDORS = {"nokia": "Nokia", "ericsson": "Ericsson", "huawei": "Huawei", "zte": "ZTE"}


def cut(question):
    spec = result_filter.parse(question, COLUMNS, ROWS, circle_names=CIRCLES, vendors=VENDORS)
    assert spec is not None, question
    return result_filter.apply(spec, ROWS, [f for f, _ in COLUMNS], CIRCLES)


@pytest.mark.parametrize("question, ids", [
    ("only Nokia", "N1"),
    ("show only Nokia vendor", "N1"),
    ("only vendor Nokia", "N1"),
    ("Nokia or Ericsson only", "N1 N2"),
    ("except Huawei", "N1 N2 N4"),
    ("exclude ZTE", "N1 N2 N3 N4"),
    ("only ZTE", ""),
    ("only Delhi", "N3 N4"),
    ("show only Bihar and Nokia", "N1"),
    ("where vendor is not Nokia", "N2 N3 N4"),
    ("where vendor is empty", "N4"),
    ("with empty capacity", "N4"),
    ("node name contains PAT", "N1 N2"),
    ("only node name starting with DEL", "N3 N4"),
    ("where capacity is more than 100", "N2 N3"),
    ("capacity <= 200", "N1 N3"),
    ("sort by capacity descending", "N2 N3 N1 N4"),
    ("sorted by node name", "N3 N4 N1 N2"),
    ("top 2 by capacity", "N2 N3"),
    ("first 2", "N1 N2"),
    ("last 1", "N4"),
    ("only Nokia sorted by capacity", "N1"),
])
def test_rows(question, ids):
    rows, _, _ = cut(question)
    assert [r["nodeId"] for r in rows] == ids.split()


@pytest.mark.parametrize("question, fields", [
    ("show only node id and vendor", "nodeId vendor"),
    ("just the vendor column", "vendor"),
    ("give me node name, circle and capacity columns", "nodeName circle capacity"),
    ("hide circle and capacity columns", "nodeId nodeName vendor"),
    ("remove the capacity column", "nodeId nodeName vendor circle"),
    ("only node id of Nokia", "nodeId"),
])
def test_columns(question, fields):
    _, shown, _ = cut(question)
    assert shown == fields.split()


@pytest.mark.parametrize("question", [
    "what is a ghost node", "show ghost nodes in Bihar", "only 5G cells", "how many are there?", "next page",
    "show only the count", "vendor wise", "export to excel", "thanks", "top 3", "explain that",
])
def test_other_questions_are_left_alone(question):
    assert result_filter.parse(question, COLUMNS, ROWS, circle_names=CIRCLES, vendors=VENDORS) is None


_ids = itertools.count()


async def _chat(*questions):
    """A stand-in NETIQ with 120 MW nodes: more than one page."""
    service = chat_service_without_model()
    rows = [{"nodeId": f"N{i:03}", "nodeName": f"NAME-{i:03}", "vendor": "Huawei" if i >= 100 else "Nokia",
             "circle": "BR"} for i in range(120)]
    fake = FakeNetiq(rows)
    service.retrieval.http_client.execute_report_query = fake.execute_report_query
    session = f"s-filter-{next(_ids)}"
    user = UserContext(username="tester", permitted_circles=["*"])
    return [await service.process_chat(ChatRequest(query=q, session_id=session), user) for q in questions]


@pytest.mark.anyio
async def test_follow_ups_search_every_page_add_up_and_clear():
    first, huawei, columns, cleared = await _chat(
        "show MW node inventory in Bihar", "where vendor is Huawei", "show only node id", "clear filters")
    assert len(first.table.rows) == 50
    assert len(huawei.table.rows) == 20  # all of them are after the first page
    assert len(columns.table.rows) == 20 and [c.field for c in columns.table.columns] == ["nodeId"]
    assert len(cleared.table.rows) == 120 and len(cleared.table.columns) > 1


@pytest.mark.anyio
async def test_a_new_question_can_say_the_columns_it_wants():
    (reply,) = await _chat("node id and vendor columns of MW node inventory in Bihar")
    assert [c.field for c in reply.table.columns] == ["nodeId", "vendor"]
