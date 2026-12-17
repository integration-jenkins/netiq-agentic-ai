"""Every NETIQ audit type is a chatbot report, batch 2 (11 Dec): 14 RAN audits and 7 MW (TXN) audits.

They share common words ("duplicate", "cell", "audit"), so each is picked only by its name as a phrase or a word of its
name no other report uses (`phrase_only` in the catalog); other questions still get the reports they got before.
Audit types with no local data have no fixed column list: the chat shows the fields NETIQ sends.
"""
import pytest

from app.llms.report_selector import default_report_selector
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext


@pytest.mark.parametrize("question, report", [
    ("duplicate ip audit bihar", "AUDIT_DUPLICATE_IP"),
    ("nomenclature audit bihar", "AUDIT_NOMENCLATURE"),
    ("4g duplicate cell audit delhi", "AUDIT_DUPLICATE_4G_CELL"),
    ("mapping rule checker bihar", "AUDIT_MAPPING_RULES"),
    ("non matched frequency hop punjab", "MW_NON_MATCHED_FREQUENCY"),
    ("mw orphan nodes bihar", "MW_TXN_ORPHAN_NODES"),
    ("missing txn links", "MW_MISSING_TXN_LINKS"),
    ("site id integrity check", "AUDIT_SITE_ID_INTEGRITY"),
    ("show mw duplicate nodes", "MW_DUPLICATE_NODE_AUDIT"),  # without "mw" it asks RAN, MW or both (16 Dec)
    ("show 4g cells in bihar", "RAN_CELL_4G"),
    ("orphan nodes in bihar", "RAN_GHOST_NODE"),
])
def test_questions_pick_the_audit_reports(question, report):
    assert default_report_selector.select_report(question).report_id == report


@pytest.mark.anyio
async def test_an_audit_with_no_column_list_shows_the_fields_netiq_sends():
    user = UserContext(username="batch2", permitted_circles=["*"])
    reply = await chat_service_without_model().process_chat(
        ChatRequest(query="duplicate ip audit for bihar", session_id="s-b2"), user)
    assert reply.report_id == "AUDIT_DUPLICATE_IP" and reply.status == "SUCCESS"
    assert len(reply.table.rows) == 2 and reply.table.rows[0]["remarks"] == "Sample Remarks"
