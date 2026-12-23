"""The table's Next Page button (GET /v1/results/{id}?page=N) shows NETIQ's next page (14 Dec).

The chat saves only the page NETIQ sent (50 rows), so page 2 used to come back empty with the total cut to 50.
Now a page NETIQ has but the saved result doesn't is fetched from NETIQ: same report, circle and filters.
"""
from fastapi.testclient import TestClient

import src.api.routes.reports as reports_route
from src.api.app import create_app
from src.schemas.reports import ReportPagination
from src.session.result_store import default_result_store

client = TestClient(create_app())  # the default test caller is analyst_user, who may see BR


def _saved(total, rows=2):
    return default_result_store.save_result(
        owner_username="analyst_user", report_id="RAN_GHOST_NODE", report_name="RAN - Ghost Node", circle="BR",
        domain="RAN", columns=[], rows=[{"nodeName": f"N{i}"} for i in range(rows)], sources=[],
        applied_filters={"circle": "BR", "vendor": "Nokia"}, data_version=None, data_as_of=None, mode="MOCK",
        total_records=total)


def test_next_page_comes_from_netiq_with_the_same_filters(monkeypatch):
    asked = []

    class _Page:
        data = [{"nodeName": "P2-A"}, {"nodeName": "P2-B"}]
        pagination = ReportPagination(page=1, size=2, returnedRecords=2, totalRecords=5, hasNext=True)

    async def fake_page(query, user_permitted_circles=None, correlation_id=None):
        asked.append((query.report_id, query.circle, query.filters, query.page, query.size, user_permitted_circles))
        return _Page()
    monkeypatch.setattr(reports_route._retrieval_service, "get_single_page", fake_page)

    r = client.get(f"/v1/results/{_saved(total=5).result_id}", params={"page": 1, "size": 2})
    assert r.status_code == 200
    body = r.json()
    assert [x["nodeName"] for x in body["rows"]] == ["P2-A", "P2-B"]
    assert body["pagination"]["page"] == 1 and body["pagination"]["totalRecords"] == 5 and body["pagination"]["hasNext"]
    (report_id, circle, filters, page, size, circles), = asked
    assert (report_id, circle, page, size) == ("RAN_GHOST_NODE", "BR", 1, 2)
    assert filters["vendor"] == "Nokia" and "BR" in circles


def test_a_result_netiq_sent_whole_is_still_sliced_without_calling_netiq(monkeypatch):
    async def no_call(*a, **k):
        raise AssertionError("NETIQ must not be called for a result it sent whole")
    monkeypatch.setattr(reports_route._retrieval_service, "get_single_page", no_call)
    r = client.get(f"/v1/results/{_saved(total=2).result_id}", params={"page": 1, "size": 1})
    assert r.status_code == 200 and [x["nodeName"] for x in r.json()["rows"]] == ["N1"]
    # searching filters only the rows on screen, as before
    r = client.get(f"/v1/results/{_saved(total=99).result_id}", params={"page": 0, "size": 5, "search": "n1"})
    assert [x["nodeName"] for x in r.json()["rows"]] == ["N1"]


def test_the_next_page_keeps_the_column_condition_and_the_picked_columns(monkeypatch):
    asked = []

    class _Page:
        data = [{"nodeName": "PATNA_2"}]
        pagination = ReportPagination(page=1, size=2, returnedRecords=1, totalRecords=3, hasNext=False)

    async def fake_page(query, user_permitted_circles=None, correlation_id=None):
        asked.append(query)
        return _Page()
    monkeypatch.setattr(reports_route._retrieval_service, "get_single_page", fake_page)
    cond = {"key": "nodeName", "operator": "CONTAINS", "value": "PATNA", "field": "nodeName", "header": "Node Name"}
    saved = default_result_store.save_result(
        owner_username="analyst_user", report_id="RAN_GHOST_NODE", report_name="RAN - Ghost Node", circle="BR",
        domain="RAN", columns=[], rows=[{"nodeName": "PATNA_0"}, {"nodeName": "PATNA_1"}], sources=[],
        applied_filters={"circle": "BR", "columns": [cond], "show_columns": ["nodeName"],
                         "circles": ["BR", "GJ"]}, data_version=None,
        data_as_of=None, mode="MOCK", total_records=3)
    r = client.get(f"/v1/results/{saved.result_id}", params={"page": 1, "size": 2})
    assert r.status_code == 200
    (query,) = asked
    assert query.column_filters == [cond] and query.columns == ["nodeName"] and set(query.filters) == {"circle"}
    assert query.circles == ["BR", "GJ"]
