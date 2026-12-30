"""Health check for every NETIQ agent: integration, synchronization, flow and status.

Run from the netiq-ai folder:
    python tests/e2e/test_agents_health.py          # prints a PASS/FAIL line per area
    python -m pytest tests/e2e/test_agents_health.py -v

Default run: sample (MOCK) NETIQ data and stand-ins for the AI model. It checks the code and the wiring,
not the quality of model answers, and needs neither Ollama, NETIQ nor Oracle.

Also check the real services (reads .env; Ollama and NETIQ must be running):
    Linux:       NETIQ_AGENT_LIVE=1 python tests/e2e/test_agents_health.py
    PowerShell:  $env:NETIQ_AGENT_LIVE="1"; python tests/e2e/test_agents_health.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":  # sample data and a throwaway chat store, set before the app reads its settings
    sys.path[:0] = [str(ROOT), str(ROOT / "src")]
    _TMP = tempfile.mkdtemp(prefix="netiq_health_")
    os.environ.update(NETIQ_API_MODE="MOCK", CHAT_DB_PATH=os.path.join(_TMP, "chat.db"))

import asyncio
import io
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

import app.orchestrator.chat_service as chat
import src.api.routes.agents as agents_route
import src.api.routes.chat as chat_route
from app.agents.sql_agent import SQLAgent
from app.llms.knowledge_agent import KnowledgeAnswer
from app.sql.plan_cache import default_sql_plan_cache
from scripts.eval_orchestrator import chat_service_without_model
from src.api.app import create_app
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext
from src.security.circle_access import UnauthorizedCircleError
from src.session.result_store import ResultAccessDeniedError, default_result_store
from src.settings.env import settings
from src.settings.loader import load_catalog_config

client = TestClient(create_app())
STATUSES = {"SUCCESS", "EMPTY", "ERROR", "PARTIAL", "AMBIGUOUS", "NO_MATCH"}
USER = UserContext(username="health", permitted_circles=["BR", "PB"])
LIVE = os.environ.get("NETIQ_AGENT_LIVE") == "1"


async def _document_answer(query, documents=None, model=None, history=None):
    cited = [d.doc_id for d in (documents or [])[:1]]
    return KnowledgeAnswer(status="GROUNDED", cited_sources=cited, answer="Stand-in document answer.")


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    """No AI model, no database, no API token, and nothing carried over from another test."""
    monkeypatch.setattr(settings, "app_env", type(settings.app_env)("development"))  # as on a developer machine,
    monkeypatch.setattr(settings, "enforce_api_auth", False)  # even when .env is set up for the server
    monkeypatch.setattr(chat.default_knowledge_agent, "answer_question", _document_answer)
    monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", False)
    default_sql_plan_cache.invalidate_all()
    yield
    default_sql_plan_cache.invalidate_all()


@pytest.fixture
def service():
    return chat_service_without_model()


async def _ask(service, question, session, user=USER, **extra):
    reply = await service.process_chat(ChatRequest(query=question, session_id=f"health-{session}", **extra), user)
    assert reply.status in STATUSES and reply.answer.strip(), reply
    return reply


# ---------------------------------------------------------------------------------------------------- agent flow
class TestAgentFlow:
    """Each question reaches the right agent and comes back with the right status."""

    @pytest.mark.anyio
    @pytest.mark.parametrize("question, agent, status", [
        ("Show 4G cell inventory for Bihar", "REPORT_AGENT", "SUCCESS"),
        ("show duplicate nodes", "REPORT_SELECTOR", "AMBIGUOUS"),
        ("Compare 4G cells in Bihar and Punjab", "COMPARISON_AGENT", "SUCCESS"),
        ("What is a ghost node?", "KNOWLEDGE_AGENT", "SUCCESS"),
        ("hello", "HELP_AGENT", "SUCCESS"),
        ("delete all nodes in Bihar", "POLICY_GUARD", "NO_MATCH"),
        ("what is the weather today", "POLICY_GUARD", "NO_MATCH"),
        ("export to excel", "EXPORT_TOOL", "AMBIGUOUS"),  # nothing to export yet
    ])
    async def test_question_is_routed_to_its_agent(self, service, question, agent, status):
        reply = await _ask(service, question, f"route-{agent}-{len(question)}")
        assert (reply.agent, reply.status) == (agent, status), reply.answer

    @pytest.mark.anyio
    async def test_report_hands_over_to_export(self, service):
        report = await _ask(service, "Show 4G cell inventory for Bihar", "export")
        export = await _ask(service, "export to excel", "export")
        assert (export.agent, export.status) == ("EXPORT_TOOL", "SUCCESS")
        assert report.result_id and report.report_id == "RAN_CELL_4G"

    @pytest.mark.anyio
    async def test_sql_agent_takes_over_when_no_report_can_answer(self, service, monkeypatch):
        class FakeSQLAgent:
            async def run(self, question, **_):
                return SimpleNamespace(status=SimpleNamespace(value="SUCCESS"), execution_status="EXECUTED",
                                       columns=["SITE_ID"], rows=[["BR0456"]], truncated=False,
                                       answer="One site: BR0456.")

        monkeypatch.setattr(chat, "default_sql_agent", FakeSQLAgent())
        monkeypatch.setattr(chat.settings, "live_sql_execution_enabled", True)
        reply = await _ask(service, "Show the site BR0456 with its sector details in Bihar", "sql")
        assert (reply.agent, reply.status) == ("SQL_AGENT", "SUCCESS")
        assert reply.table.rows == [{"SITE_ID": "BR0456"}]


# ------------------------------------------------------------------------------------------------ synchronization
class TestSynchronization:
    """Context, results and permissions stay in step between turns, users and agents."""

    @pytest.mark.anyio
    async def test_next_page_and_new_circle_keep_the_report(self, service):
        first = await _ask(service, "Show 4G cell inventory for Bihar", "turns")
        second = await _ask(service, "next page", "turns")
        third = await _ask(service, "and for Punjab?", "turns", history="User: Show 4G cell inventory for Bihar")
        assert first.report_id == second.report_id == third.report_id == "RAN_CELL_4G"
        assert "records 51 to" in second.answer  # sample data always says page 0, so read the wording
        assert third.applied_filters["circle"] == "PB"

    @pytest.mark.anyio
    async def test_answer_to_a_clarifying_question_keeps_the_circle(self, service):
        first = await _ask(service, "Show me all sites in Bihar where the microwave link is degraded.", "clarify")
        second = await _ask(service, "MW", "clarify")
        assert first.status == "AMBIGUOUS"
        assert second.report_id == "MW_UBR_SITE_INVENTORY" and second.applied_filters["circle"] == "BR"

    @pytest.mark.anyio
    async def test_users_asking_at_the_same_time_do_not_mix(self, service):
        asks = [(UserContext(username=f"u{i}", permitted_circles=[c]), c, i)
                for i, c in enumerate(["BR", "PB"] * 5)]
        replies = await asyncio.gather(*(
            _ask(service, "Show 4G cell inventory", f"parallel-{i}", user=user) for user, _, i in asks))
        for (_, circle, _), reply in zip(asks, replies):
            assert reply.applied_filters["circle"] == circle
        assert len({r.result_id for r in replies}) == len(replies)

    @pytest.mark.anyio
    async def test_one_user_cannot_use_another_users_chat_or_result(self, service):
        mine = await _ask(service, "Show 4G cell inventory for Bihar", "private")
        other = UserContext(username="intruder", permitted_circles=["BR"])
        with pytest.raises(ResultAccessDeniedError):
            await _ask(service, "next page", "private", user=other)
        with pytest.raises(ResultAccessDeniedError):
            default_result_store.get_result(mine.result_id, "intruder")

    @pytest.mark.anyio
    async def test_circle_outside_the_login_is_refused(self, service):
        with pytest.raises((PermissionError, UnauthorizedCircleError)):
            await _ask(service, "Show 4G cell inventory for Kerala", "denied")

    @pytest.mark.anyio
    async def test_sql_agent_cache_does_not_reuse_another_users_circle(self):
        class Model:
            async def generate_sql(self, *args, **kwargs):
                raise AssertionError("this question needs no AI model")

        question = "How many Nokia nodes in my circle?"
        results = [await SQLAgent(llm_client=Model()).generate(
            question, user_context=UserContext(username=c, permitted_circles=[c])) for c in ("PB", "BR")]
        binds = [set(map(str, r.bind_parameters.values())) for r in results]
        assert "PB" in binds[0] and "PB" not in binds[1] and "BR" in binds[1], binds

    def test_report_catalog_has_no_duplicate_ids(self):
        ids = [r["id"] for r in load_catalog_config()["reports"]]
        assert ids and len(ids) == len(set(ids))


# ------------------------------------------------------------------------------------------ application integration
class TestApplicationIntegration:
    """The HTTP API, the agents behind it, and the Excel export."""

    @pytest.fixture(autouse=True)
    def chat_without_model(self, monkeypatch):
        monkeypatch.setattr(chat_route, "default_chat_service", chat_service_without_model())

    def test_chat_to_results_to_excel(self):
        reply = client.post("/v1/chat", json={"sessionId": "health-api", "question": "Show 4G cell inventory for Bihar"})
        assert reply.status_code == 200, reply.text
        data = reply.json()
        assert data["status"] == "SUCCESS" and data["result_id"]

        assert client.get(f"/v1/results/{data['result_id']}").status_code == 200
        export = client.post("/v1/export", json={"resultId": data["result_id"], "format": "XLSX"})
        assert export.status_code == 200 and export.json()["status"] == "COMPLETED", export.text
        download = client.get(f"/v1/export/{export.json()['fileId']}")
        assert download.status_code == 200

        sheet = load_workbook(io.BytesIO(download.content))["Data"]
        assert sheet.max_row - 1 == len(data["table"]["rows"]), "Excel rows differ from the rows shown"

    @pytest.mark.parametrize("path", [
        "/v1/metadata/circles", "/v1/metadata/domains", "/v1/metadata/reports", "/v1/metadata/agents"])
    def test_metadata_routes_answer(self, path):
        assert client.get(path).status_code == 200


# ---------------------------------------------------------------------------------------------------- agent status
AGENT_IDS = ["intent_classifier", "report_selector", "orchestrator_planner", "knowledge_agent",
             "knowledge_retriever", "sql_agent"]


class TestAgentStatus:
    """The application reports itself healthy and every testable agent answers on its own."""

    def test_health(self):
        body = client.get("/health", params={"details": True}).json()
        assert body["status"] == "ok" and body["report_catalog_ready"] and body["knowledge_index_ready"], body

    def test_every_listed_agent_is_checked_here(self):
        listed = [a["id"] for a in client.get("/v1/metadata/agents").json()["agents"]]
        assert sorted(listed) == sorted(AGENT_IDS)

    @pytest.mark.parametrize("agent", AGENT_IDS)
    def test_agent_answers(self, agent, monkeypatch):
        async def classify(question, **_):
            return SimpleNamespace(response_text="REPORT", metrics=SimpleNamespace(
                prompt_eval_count_tokens=1, eval_count_tokens=1, total_duration_seconds=0.0))

        monkeypatch.setattr(agents_route.default_llm_client, "classify_intent", classify)
        monkeypatch.setattr(agents_route, "_intent_service", chat_service_without_model().intent_service)
        reply = client.post("/v1/agents/test", json={
            "agent": agent, "question": "How many MW nodes in Bihar?", "circle": "BR"},
            headers={"Authorization": "Bearer health-admin"})  # this route is for developers and admins only
        assert reply.status_code == 200, reply.text
        body = reply.json()
        assert body["status"] != "ERROR" and body["validation_status"] != "ERROR", body["error"]


# ---------------------------------------------------------------------------------------------------- live services
@pytest.mark.skipif(not LIVE, reason="set NETIQ_AGENT_LIVE=1 to check the running services")
class TestLiveServices:
    """The things the default run replaces with stand-ins."""

    def test_ollama_has_the_configured_models(self):
        from app.llms.model_manager import default_model_manager

        records = asyncio.run(default_model_manager.validate_startup_models(fail_closed=False))
        bad = {role: f"{r.status.value}: {r.mismatch_reason}" for role, r in records.items()
               if r.status.value != "VERIFIED"}
        assert records and not bad, bad

    def test_netiq_server_is_reachable(self):
        response = httpx.get(settings.netiq_api_base_url, timeout=15)
        assert response.status_code < 500, response.status_code

    def test_real_model_answers_a_document_question(self, monkeypatch):
        monkeypatch.undo()  # drop the stand-in answer
        reply = asyncio.run(_ask(chat.ChatService(), "What is a ghost node?", "live"))
        assert (reply.agent, reply.status) == ("KNOWLEDGE_AGENT", "SUCCESS"), reply.answer


# -------------------------------------------------------------------------------------------------- status summary
class _Summary:
    def __init__(self):
        self.areas: dict[str, dict[str, int]] = {}

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or report.outcome != "passed":
            area = report.nodeid.split("::")[1]
            counts = self.areas.setdefault(area, {"passed": 0, "failed": 0, "skipped": 0})
            counts[report.outcome] += 1

    def pytest_terminal_summary(self, terminalreporter):
        terminalreporter.section("NETIQ agent status")
        for area, c in self.areas.items():
            state = "FAIL" if c["failed"] else "PASS" if c["passed"] else "NOT RUN"
            terminalreporter.write_line(
                f"{state:8} {area[4:]:24} passed {c['passed']}, failed {c['failed']}, skipped {c['skipped']}")


if __name__ == "__main__":
    os.chdir(ROOT)
    sys.exit(pytest.main([__file__, "-q", "-p", "no:cacheprovider"], plugins=[_Summary()]))
