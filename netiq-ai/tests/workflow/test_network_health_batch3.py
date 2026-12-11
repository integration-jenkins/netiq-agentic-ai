"""NETIQ Network Health tiles are chatbot reports, batch 3 (11 Dec).

One NETIQ endpoint serves every tile; the tile is named in the body (`auditSubCategory`), so each report sends its own
fixed value (`api.body_extra`). Like the audits, a tile is picked only when the question names it.
"""
import pytest

from app.llms.report_selector import default_report_selector
from src.adapters.netiq_http.client import report_request
from src.schemas.reports import ReportQuery
from src.settings.loader import load_report_definition


def test_each_tile_sends_its_own_subcategory():
    api = load_report_definition("NH_DEGRADED_RSL_LINKS")["api"]
    params, body = report_request(ReportQuery(report_id="NH_DEGRADED_RSL_LINKS", circle="BR"), api, "BR")
    assert params is None and body["auditSubCategory"] == "DEGRADED RSL LINK" and body["filters"] == {"circle": "BR"}
    _, plain = report_request(ReportQuery(report_id="RAN_ENODEB"), load_report_definition("RAN_ENODEB")["api"], None)
    assert "auditSubCategory" not in plain  # other reports send the usual body


@pytest.mark.parametrize("question, report", [
    ("nodes missing name bihar", "NH_NODES_MISSING_NAME"),
    ("nodes with no cell in bihar", "NH_NODES_NO_CELL"),
    ("cells missing tac delhi", "NH_CELLS_MISSING_TAC"),
    ("degraded rsl links punjab", "NH_DEGRADED_RSL_LINKS"),
    ("orphan links bihar", "NH_ORPHAN_LINKS"),
    ("ips missing vlan bihar", "NH_IP_MISSING_VLAN"),
])
def test_questions_pick_the_tiles(question, report):
    assert default_report_selector.select_report(question).report_id == report
