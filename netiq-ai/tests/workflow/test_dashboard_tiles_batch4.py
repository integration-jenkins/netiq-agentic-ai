"""The lists behind the NETIQ dashboard tiles are chatbot reports, batch 4 (11 Dec).

NETIQ serves every tile list from POST /api/kpis/{kpi} and reads the tile only from `filters` (dashboard, kpi, and the
domain as subCategory), so each report adds its tile to the filters (`api.body_extra.filters`). A tile is picked only
when the question names it; a 2G/4G/5G word goes to NETIQ as the technology filter.
"""
import pytest

from app.llms.report_selector import default_report_selector
from src.adapters.netiq_http.client import report_request
from src.schemas.reports import ReportQuery
from src.settings.loader import load_report_definition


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
    ("deleted nms", "DASH_DELETED_NMS"),
    ("modified links punjab", "DASH_MODIFIED_LINKS"),
    ("show 5g cells in bihar", "RAN_CELL_5G"),  # no tile word: the cell list, as before
])
def test_questions_pick_the_tile_lists(question, report):
    assert default_report_selector.select_report(question).report_id == report
