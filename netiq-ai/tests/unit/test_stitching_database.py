"""Stitching questions only NETIQ's table STITCHING_LINEAR_DATA can answer: error category, paths, last mile, "stitched till L2".

The rules write this SQL without the model (the server's model needs minutes). The model gets only what they can't read."""
import re

import pytest

from app.agents.sql_agent import SQLAgent
from app.orchestrator import stitching_page
from app.orchestrator.chat_service import _extract_circles_from_text
from app.sql import stitching
from app.sql.plan_cache import SQLPlanTemplateCache
from src.schemas.sql_registry import SQLGenerationStatus
from src.schemas.user import UserContext
from src.security.sql_guard import APPROVED_SCHEMA

PAN = UserContext(username="pan", permitted_circles=["*"])
BIHAR = UserContext(username="br", permitted_circles=["BR"])


class _NoModel:
    async def generate_sql(self, *_, **__):
        raise AssertionError("the model was asked")


async def _sql(question, user=PAN, **kw):
    return await SQLAgent(llm_client=_NoModel(), plan_cache=SQLPlanTemplateCache()).generate(question, user_context=user, **kw)


def _where(res) -> str:
    """The SQL with its values written in, for reading."""
    return re.sub(r":(\w+)", lambda m: repr(res.bind_parameters[m[1]]), res.final_sql)


def test_the_approved_columns_are_the_servers_own():
    """29 Dec: the server has L2CIRCUIT, not L2_CIRCUIT, and V_STITCHING_REPORT has no ID."""
    assert {"L2CIRCUIT", "L3CIRCUIT", "L2SITE_ID", "L3SITE_ID", "REMARK", "REMARKS"} <= APPROVED_SCHEMA["STITCHING_DATA"]
    assert not {"L2_CIRCUIT", "L2_SITE_ID"} & APPROVED_SCHEMA["STITCHING_DATA"] and "ID" not in APPROVED_SCHEMA["V_STITCHING_REPORT"]
    assert "HOPS_JSON" not in APPROVED_SCHEMA["STITCHING_LINEAR_DATA"] and "STITCHING_REPORT_REGISTRY" not in APPROVED_SCHEMA


@pytest.mark.parametrize("question, parts", [
    ("error category wise count of unstitched sites in Bihar",
     ["COUNT(DISTINCT t1.SITE_ID) AS SITE_COUNT", "GROUP BY t1.ERROR_CATEGORY", "t1.CIRCLE = 'BR'", "= 'UNSTITCHED'",
      "t1.ERROR_CATEGORY IS NOT NULL", "ORDER BY SITE_COUNT DESC"]),
    ("how many sites are stitched till L2 in Gujarat", ["COUNT(DISTINCT t1.SITE_ID)", "= 'STITCHED TILL L2'", "t1.CIRCLE = 'GJ'"]),
    ("Bihar me kitne sites stitched till L2 hai", ["COUNT(DISTINCT t1.SITE_ID)", "= 'STITCHED TILL L2'", "t1.CIRCLE = 'BR'"]),
    ("services with NO_TX_NODE in Bihar", ["INSTR(t1.ERROR_CATEGORY, 'NO_TX_NODE') > 0", "t1.CIRCLE = 'BR'", "t1.ERROR_REMARK"]),
    ("how many 4G sites have MISSING_AGW in Punjab", ["INSTR(t1.ERROR_CATEGORY, 'MISSING_AGW') > 0", "t1.TECHNOLOGY = '4G'"]),
    ("suggested path for site BHAOU-02_BR", ["= 'BHAOU-02_BR'", "t1.SUGGESTED_PATH", "t1.SUGGESTED_L2_POP", "t1.MATCH_BASIS"]),
    ("what is the error category of 0456_BR", ["UPPER(TRIM(t1.SITE_ID)) = '0456_BR'", "t1.ERROR_CATEGORY"]),
    ("last verified node of node MRBTS-938394", ["UPPER(TRIM(t1.RAN_NODE_ID)) = 'MRBTS-938394'", "t1.LAST_VERIFIED_NODE_NAME"]),
    ("sites whose last mile is UBR in Bihar", ["INSTR(t1.LAST_MILE, 'UBR') > 0", "t1.LAST_MILE"]),
    ("last mile wise count of fully stitched sites in Kerala", ["GROUP BY t1.LAST_MILE", "= 'FULLY STITCHED'"]),
    ("top 5 error categories in Bihar", ["GROUP BY t1.ERROR_CATEGORY", "FETCH FIRST 5 ROWS ONLY", "DESC"]),
    ("which error category is most common in Bihar", ["GROUP BY t1.ERROR_CATEGORY", "FETCH FIRST 1 ROWS ONLY"]),
    ("stitching error report of Bihar", ["IN ('STITCHED TILL L2', 'UNSTITCHED')", "t1.ERROR_REMARK", "t1.LAST_VERIFIED_SITE"]),
    ("stitching error report with AI suggestions for Punjab", ["IN ('STITCHED TILL L2', 'UNSTITCHED')", "t1.SUGGESTED_PATH"]),
    ("AGW site of 0456_BR", ["t1.AGW_SITE", "t1.AGW_NODE", "= '0456_BR'"]),
    ("circle wise count of sites stitched till L2", ["GROUP BY t1.CIRCLE", "= 'STITCHED TILL L2'"]),
    ("how many sites have a suggested path in Bihar", ["COUNT(DISTINCT t1.SITE_ID)", "t1.SUGGESTED_PATH IS NOT NULL"]),
    ("5G user plane error category in Bihar", ["INSTR(t1.SERVICE_PLANE, 'UPLANE') > 0", "t1.TECHNOLOGY = '5G'"]),
    ("how many nodes are stitched till L2 in Bihar", ["COUNT(DISTINCT t1.RAN_NODE_ID) AS NODE_COUNT"]),
    ("sites with no error category in Bihar", ["t1.ERROR_CATEGORY IS NULL"]),
    ("how many sites without a suggested path in Bihar", ["t1.SUGGESTED_PATH IS NULL", "COUNT(DISTINCT t1.SITE_ID)"]),
    ("PCM path of MRBTS-938394", ["UPPER(TRIM(t1.RAN_NODE_ID)) = 'MRBTS-938394'"]),
    ("PCM path of BR0456", ["UPPER(TRIM(t1.SITE_ID)) = 'BR0456'"]),
    ("unstitched sites with L2 pop 1234_BR", ["UPPER(TRIM(t1.L2_POP)) = '1234_BR'"]),
    ("sites stitched till L2 on AGW site 1234_BR", ["UPPER(TRIM(t1.AGW_SITE)) = '1234_BR'"]),
    ("how many sites are stitched till L2 in Bihar and Punjab", ["t1.CIRCLE IN ('BR', 'PB')"]),
    ("compare sites stitched till L2 in Bihar and Punjab", ["t1.CIRCLE IN ('BR', 'PB')", "GROUP BY t1.CIRCLE", "COUNT(DISTINCT t1.SITE_ID)"]),
    ("Bihar ke unstitched sites error category ke saath", ["= 'UNSTITCHED'", "t1.ERROR_CATEGORY"]),
    ("download stitching error report of Bihar", ["t1.ERROR_REMARK"]),
    ("first 20 sites stitched till L2 in Bihar", ["FETCH FIRST 20 ROWS ONLY"]),
    ("unstitched sites ka error remark dikhao Bihar me", ["t1.ERROR_REMARK", "= 'UNSTITCHED'"]),
    ("vendor wise count of sites stitched till L2 in Bihar",  # 31 Dec: the vendor is on the site's RAN node
     ["JOIN NODE_DATA t2 ON t1.RAN_NODE_ID = t2.NODE_ID AND t1.CIRCLE = t2.CIRCLE", "GROUP BY t2.VENDOR", "t2.CIRCLE = 'BR'"]),
    ("error category wise count of Nokia sites in Bihar", ["UPPER(TRIM(t2.VENDOR)) = 'NOKIA'", "GROUP BY t1.ERROR_CATEGORY"]),
])
@pytest.mark.anyio
async def test_the_rules_write_the_whole_question(question, parts):
    assert stitching.asks(question)
    res = await _sql(question)
    assert res.status == SQLGenerationStatus.SUCCESS and not res.llm_invoked, res.validation_error
    assert "FROM STITCHING_LINEAR_DATA t1" in res.final_sql
    for part in parts:
        assert part in _where(res), _where(res)


@pytest.mark.parametrize("question", [
    "error category wise count of Nokia outdoor sites in Bihar", "outdoor sites stitched till L2 in Bihar",
    "error category of sites with more than 4 hops in Bihar", "sites stitched till L2 without NO_TX_NODE in Bihar",
    "error category of 0456_BR and 0789_BR", "region wise count of sites stitched till L2 in Bihar",
    "sites with the largest PCM path in Bihar", "error categories except MISSING_AGW in Bihar",
])
@pytest.mark.anyio
async def test_a_condition_the_rules_cant_read_goes_to_the_model(question):
    """Dropping "Nokia" or "outdoor" would count too many and say it as a fact."""
    with pytest.raises(AssertionError, match="the model was asked"):
        await _sql(question)


@pytest.mark.anyio
async def test_a_circle_user_sees_only_the_own_circle():
    res = await _sql("error category wise count of unstitched sites", user=BIHAR)
    assert "t1.CIRCLE = 'BR'" in _where(res)
    refused = await _sql("error category wise count of unstitched sites in Punjab", user=BIHAR, explicit_circle="PB")
    assert refused.status == SQLGenerationStatus.UNAUTHORIZED and refused.final_sql is None


@pytest.mark.parametrize("question", [
    "what is PCM path", "what does stitched till L2 mean", "what are the error categories in stitching", "match basis kya hai",
    "how many sites are stitched in Gujarat", "unstitched sites in Punjab", "stitching summary", "show nodes in Bihar",
    "how many MW links in Bihar", "stitching report of Bihar", "average stitching confidence", "error report", "IP records with blank VLAN",
    "what is the last mile", "NO_TX_NODE ka matlab kya hai", "why is MISSING_AGW raised",
])
def test_other_questions_keep_their_way(question):
    assert not stitching.asks(question)


@pytest.mark.parametrize("question", ["what is the count of sites stitched till L2", "what are the top 5 error categories", "what is the last mile wise count"])
def test_a_number_is_no_meaning(question):
    assert stitching.asks(question)


@pytest.mark.parametrize("question", [
    "what score does stitched till L2 have", "stitched till L2 ka score kitna hota hai", "confidence score of stitched till L2",
    "how much score is needed for stitched till L2", "which score means stitched till L2", "partial ka score kitna hota hai",
    "what score does fully stitched have", "kitne score par service fully stitched hoti hai", "what is the score of unresolved"])
def test_the_score_of_a_status_is_logic(question):
    """29 Dec: these went to the table, which has no score."""
    assert stitching_page.asks_logic(question, _extract_circles_from_text)


@pytest.mark.parametrize("question", [
    "average confidence score of stitched services", "sites stitched till L2 with score above 75", "confidence score of stitched till L2 in Bihar",
    "how many sites are partial with a score below 80", "score of 0456_BR stitched till L2", "average score of partial in Gujarat"])
def test_the_score_of_records_is_no_logic(question):
    assert not stitching_page.asks_logic(question, _extract_circles_from_text)


@pytest.mark.parametrize("question", ["services with NO_TX_NODE in Bihar", "suggested path for site BHAOU-02_BR", "top 5 error categories in Bihar"])
def test_a_database_question_is_no_logic_question(question):
    assert not stitching_page.asks_logic(question, _extract_circles_from_text)
