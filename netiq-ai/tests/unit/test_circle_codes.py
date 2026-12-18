"""Circle names in a question get NETIQ's own codes (src/session/identity.py, copied from NETIQ's Java).

Mumbai is its own NETIQ circle (MU), not Maharashtra (MH), and Karnataka is KK. A wrong code shows real data
for the wrong circle, so every place that reads a circle name uses NETIQ's list.
"""
from types import SimpleNamespace

import pytest

from app.orchestrator.chat_service import _extract_circles_from_text
from app.orchestrator.intent_understanding import _build_clarification_question
from app.orchestrator.planner import default_orchestration_planner
from scripts.eval_orchestrator import chat_service_without_model
from src.schemas.chat import ChatRequest
from src.schemas.intent import UnresolvedEntity
from src.schemas.user import UserContext
from src.security import sql_guard
from src.security.circle_access import CircleAccessPolicy, UnauthorizedCircleError
from src.security.sql_guard import OracleSQLGuard


@pytest.fixture(autouse=True)
def _synthetic_sql_guard_fixture(monkeypatch):
    monkeypatch.setitem(
        sql_guard.APPROVED_SCHEMA,
        "RAN_CELLS",
        {"CELL_ID", "CELL_NAME", "CIRCLE", "OPERATIONAL_STATUS", "SITE_ID", "TECH_TYPE", "LAST_DOWN_TIMESTAMP"},
    )


@pytest.mark.parametrize("question, codes", [
    ("Get microwave transmission link inventory for Mumbai", ["MU"]),
    ("Show MW nodes in MU", ["MU"]),
    ("Show MW nodes in Maharashtra", ["MH"]),
    ("Show 5G cells in Karnataka", ["KK"]),
    ("Show 4G cells in Punjab", ["PB"]),
    ("Show 4G cells in DL", ["DL"]),
    ("Retrieve MW capacity hop report for Pune", ["MH"]),  # a city: the circle it is in (NETIQ team benchmark)
    ("DL1234_L1800_1 ka PCI aur TAC kya hai", ["DL"]),  # Hinglish "ka" means "of", not Karnataka
])
def test_circle_names_in_a_question_get_netiq_codes(question, codes):
    assert _extract_circles_from_text(question) == codes


@pytest.mark.anyio
async def test_a_mumbai_question_asks_netiq_for_mumbai_not_maharashtra():
    service = chat_service_without_model()
    user = UserContext(username="pan_india", permitted_circles=["*"])
    reply = await service.process_chat(
        ChatRequest(query="Get microwave transmission link inventory for Mumbai", session_id="s-mu"), user)
    assert reply.status == "SUCCESS" and reply.applied_filters.get("circle") == "MU"


@pytest.mark.anyio
async def test_the_planner_reads_mumbai_as_mu():
    plan = await default_orchestration_planner.create_plan("Show MW node inventory for Mumbai")
    assert plan.circle == "MU"


@pytest.mark.parametrize("user_circles, literal, allowed", [
    (["MH"], "MUMBAI", False),  # Maharashtra access does not open Mumbai
    (["MU"], "MUMBAI", True),
    (["PB"], "PUNJAB", True),   # names and codes mean the same circle
])
def test_the_sql_guard_reads_circle_names_the_netiq_way(user_circles, literal, allowed):
    user = UserContext(username="analyst", roles=["analyst"], permitted_circles=user_circles, is_admin=False)
    sql = f"SELECT cell_id FROM ran_cells WHERE circle = '{literal}' FETCH FIRST 10 ROWS ONLY"
    if allowed:
        assert OracleSQLGuard.validate_query(sql, user=user)
    else:
        with pytest.raises(UnauthorizedCircleError):
            OracleSQLGuard.validate_query(sql, user=user)


@pytest.mark.parametrize("permitted, requested, allowed", [
    (["PUNJAB"], "PB", True),   # the local default user lists names, questions give NETIQ codes
    (["BIHAR", "DL"], "BR", True),
    (["MH", "DL"], "MU", False),  # Maharashtra access does not open Mumbai
    (["MH", "DL"], "MUMBAI", False),
    (["MU", "DL"], "MUMBAI", True),
])
def test_circle_access_reads_names_the_netiq_way(permitted, requested, allowed):
    if allowed:
        assert CircleAccessPolicy.validate_circle_access(permitted, requested) == requested
    else:
        with pytest.raises(UnauthorizedCircleError):
            CircleAccessPolicy.validate_circle_access(permitted, requested)


@pytest.mark.anyio
async def test_pan_india_and_a_circle_gets_a_reply_that_says_what_to_ask():
    """NETIQ team question Q19: both scopes in one answer are not built yet, so say what can be asked instead."""
    service = chat_service_without_model()
    user = UserContext(username="pan_india", permitted_circles=["*"])
    reply = await service.process_chat(ChatRequest(
        query="Give me the capacity-wise hop category for PAN India and AP circle", session_id="s-q19"), user)
    assert reply.status == "AMBIGUOUS"
    assert reply.answer == ("I can show PAN India (all circles) or AP, but not both in one answer yet. "
                            "Please ask for one of them, for example 'for AP circle' or 'for PAN India'.")


@pytest.mark.parametrize("entity, expected", [
    (UnresolvedEntity(entity_type="circle_scope", raw_value="ALL + specific/excluded circles",
                      reason="conflicting_geographic_scope", candidate_values=[]),
     "I can show PAN India (all circles) or named circles, but not both in one answer yet. Please ask for one of them."),
    (UnresolvedEntity(entity_type="circle_exclusion", raw_value="Delhi",
                      reason="geographic_exclusion_not_supported", candidate_values=["DL"]),
     "I can't leave a circle out yet ('Delhi'). Please name the circles you want, or ask for PAN India."),
])
def test_scope_and_exclusion_replies(entity, expected):
    stage = SimpleNamespace(clarification_reason=None)
    assert _build_clarification_question(stage, [entity], requires_prev_ctx=False) == expected
