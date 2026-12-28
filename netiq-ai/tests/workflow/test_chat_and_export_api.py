"""Integration tests for /v1/chat, /v1/results, /v1/export, /v1/metadata, and /v1/agents/test."""

import io
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

import src.api.routes.chat as chat_route
from scripts.eval_orchestrator import chat_service_without_model
from src.api.app import create_app
from src.session.result_store import default_result_store
from src.tools.export.excel import sanitize_excel_cell

client = TestClient(create_app())


@pytest.fixture(autouse=True)
def _chat_without_ai_model(monkeypatch):
    """/v1/chat never calls Ollama here: the intent step's AI model is a stand-in, so results don't change run to run."""
    monkeypatch.setattr(chat_route, "default_chat_service", chat_service_without_model())


def test_metadata_endpoints_return_catalog_data():
    r_circles = client.get("/v1/metadata/circles")
    assert r_circles.status_code == 200
    assert len(r_circles.json()["circles"]) > 0

    r_domains = client.get("/v1/metadata/domains")
    assert r_domains.status_code == 200
    assert "RAN" in r_domains.json()["domains"]

    r_reports = client.get("/v1/metadata/reports", params={"domain": "RAN"})
    assert r_reports.status_code == 200
    assert r_reports.json()["total_reports"] > 0

    r_agents = client.get("/v1/metadata/agents")
    assert r_agents.status_code == 200
    assert len(r_agents.json()["agents"]) == 6


def test_chat_report_pagination_and_excel_export_flow():
    # 1. Submit chat query
    resp = client.post(
        "/v1/chat",
        json={
            "sessionId": "test-sess-flow-1",
            "question": "Show 4G cell inventory for Bihar",
            "filters": {"circle": "BR"},
            "pagination": {"page": 0, "size": 50},
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "SUCCESS"
    assert data["intent"] == "REPORT"
    assert data["report_id"] == "RAN_CELL_4G"
    assert data["result_id"] is not None
    assert len(data["metrics"]) >= 2
    assert data["table"] is not None
    assert len(data["table"]["columns"]) > 0
    assert len(data["sources"]) == 1
    assert data["sources"][0]["mode"] == "MOCK"
    assert data["export"]["available"] is True

    result_id = data["result_id"]

    # 2. Fetch paginated result via /v1/results/{result_id}
    r_page = client.get(f"/v1/results/{result_id}", params={"page": 0, "size": 1})
    assert r_page.status_code == 200
    page_data = r_page.json()
    assert page_data["pagination"]["returnedRecords"] <= 1

    # 3. Generate Excel via POST /v1/export
    r_exp = client.post("/v1/export", json={"resultId": result_id, "format": "XLSX"})
    assert r_exp.status_code == 200
    exp_meta = r_exp.json()
    assert exp_meta["status"] == "COMPLETED"
    file_id = exp_meta["fileId"]

    # 4. Download Excel via GET /v1/export/{file_id}
    r_dl = client.get(f"/v1/export/{file_id}")
    assert r_dl.status_code == 200
    assert "spreadsheetml.sheet" in r_dl.headers["content-type"]

    # Verify workbook contains Data and Metadata sheets
    wb = load_workbook(io.BytesIO(r_dl.content))
    assert "Data" in wb.sheetnames
    assert "Metadata" in wb.sheetnames


def test_chat_knowledge_question_the_documents_do_not_cover_is_not_invented(monkeypatch):
    # The approved documents have no CPLANE/UPLANE text (the old built-in glossary note was removed),
    # so the knowledge search finds nothing and the bot must say so instead of inventing an answer.
    from app.orchestrator import chat_service
    monkeypatch.setattr(chat_service, "_load_knowledge_docs", lambda query=None, top_k=5: [])
    resp = client.post(
        "/v1/chat",
        json={
            "sessionId": "test-sess-know-1",
            "question": "Explain the difference between CPLANE and UPLANE",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert (data["status"], data["intent"]) == ("NO_MATCH", "KNOWLEDGE")
    assert data["answer"].startswith("I couldn't find an answer")
    assert "GTP-U" not in data["answer"] and data["table"] is None


def test_chat_says_the_index_is_unavailable_without_technical_details(monkeypatch):
    import app.knowledge.retrieval as retrieval_package
    from app.knowledge.retrieval.schemas import RetrievalResult

    monkeypatch.setattr(retrieval_package, "retrieve", lambda query, top_k=None: RetrievalResult(
        "RETRIEVAL_ERROR", query, error="index_unavailable"))
    resp = client.post("/v1/chat", json={"sessionId": "test-sess-know-2",
                                         "question": "Explain the difference between CPLANE and UPLANE"})
    data = resp.json()
    assert (resp.status_code, data["status"]) == (200, "KNOWLEDGE_INDEX_UNAVAILABLE")
    assert "Technical detail" not in data["answer"] and "index_unavailable" not in data["answer"]


FIGURE_DOC_ID = "NETIQ User Manual Avendum v3.5 04-10-2026 §12.1 p.113"


def _figure_docs():
    from app.llms.knowledge_agent import KnowledgeDocument

    return [KnowledgeDocument(doc_id=FIGURE_DOC_ID, title="NETIQ User Manual, §12.1 Figure Index (page 113)",
                              domain="NETIQ", content="Every numbered figure is listed with its click-path.")]


def test_knowledge_answer_text_never_names_documents_but_the_sources_panel_keeps_them(monkeypatch):
    # Users cannot open the documents, so the answer must not mention document names, sections or pages.
    from app.llms.knowledge_agent import KnowledgeAnswer
    from app.orchestrator import chat_service

    monkeypatch.setattr(chat_service, "_load_knowledge_docs", lambda query=None, top_k=5: _figure_docs())

    async def llm_that_cites(query, documents=None, model=None, history=None):
        return KnowledgeAnswer(status="GROUNDED", cited_sources=[FIGURE_DOC_ID],
                               answer=f"Answer: The figure index lists every figure with its click-path. [{FIGURE_DOC_ID}]")

    monkeypatch.setattr(chat_service.default_knowledge_agent, "answer_question", llm_that_cites)
    data = client.post("/v1/chat", json={"sessionId": "test-sess-know-3",
                                         "question": "Where can I find every figure with its click path?"}).json()
    assert data["answer"] == "The figure index lists every figure with its click-path."
    assert [s["docId"] for s in data["sources"]] == [FIGURE_DOC_ID]


def test_cross_references_to_document_sections_are_removed_from_the_answer(monkeypatch):
    from app.llms.knowledge_agent import KnowledgeAnswer
    from app.orchestrator import chat_service

    monkeypatch.setattr(chat_service, "_load_knowledge_docs", lambda query=None, top_k=5: _figure_docs())

    async def llm_with_cross_refs(query, documents=None, model=None, history=None):
        return KnowledgeAnswer(status="GROUNDED", cited_sources=[FIGURE_DOC_ID],
                               answer="Audit rules run every cycle (see Section 16.11) and record findings (§9.10).")

    monkeypatch.setattr(chat_service.default_knowledge_agent, "answer_question", llm_with_cross_refs)
    data = client.post("/v1/chat", json={"sessionId": "test-sess-know-5",
                                         "question": "Where can I find every figure with its click path?"}).json()
    assert data["answer"] == "Audit rules run every cycle and record findings."


def _ask_with_llm_answer(monkeypatch, llm_text, session):
    from app.llms.knowledge_agent import KnowledgeAnswer
    from app.orchestrator import chat_service

    monkeypatch.setattr(chat_service, "_load_knowledge_docs", lambda query=None, top_k=5: _figure_docs())

    async def llm(query, documents=None, model=None, history=None):
        return KnowledgeAnswer(status="GROUNDED", cited_sources=[FIGURE_DOC_ID], answer=llm_text)

    monkeypatch.setattr(chat_service.default_knowledge_agent, "answer_question", llm)
    return client.post("/v1/chat", json={"sessionId": session,
                                         "question": "Where can I find every figure with its click path?"}).json()


def test_pointers_like_defined_in_section_19_are_cut_and_the_facts_stay(monkeypatch):
    data = _ask_with_llm_answer(monkeypatch, (
        "Acceptance is measured against the KPIs defined in Section 19 and validated through the test cases in "
        "Section 20. In summary, it is accepted when it ingests every domain."), "test-sess-know-6")
    assert data["answer"] == ("Acceptance is measured against the KPIs and validated through the test cases. "
                              "In summary, it is accepted when it ingests every domain.")


def test_an_answer_that_only_points_into_the_documents_becomes_insufficient_evidence(monkeypatch):
    data = _ask_with_llm_answer(monkeypatch, (
        "Section 22 (Appendix) carries a Navigation Quick Reference that indexes every figure by its click-path."),
        "test-sess-know-7")
    assert data["status"] == "NO_MATCH" and data["answer"].startswith("I couldn't find an answer")
    assert "Section" not in data["answer"] and "Appendix" not in data["answer"]


def test_fallback_answer_when_the_llm_fails_does_not_name_documents(monkeypatch):
    from app.orchestrator import chat_service

    monkeypatch.setattr(chat_service, "_load_knowledge_docs", lambda query=None, top_k=5: _figure_docs())

    async def llm_down(query, documents=None, model=None, history=None):
        raise RuntimeError("Ollama is not running")

    monkeypatch.setattr(chat_service.default_knowledge_agent, "answer_question", llm_down)
    data = client.post("/v1/chat", json={"sessionId": "test-sess-know-4",
                                         "question": "Where can I find every figure with its click path?"}).json()
    # Not a success: the user is told there is no full answer now and sees the best passage instead.
    assert data["status"] == "ERROR" and data["answer"].startswith("I can't write a full answer right now")
    assert data["answer"].endswith("Every numbered figure is listed with its click-path.")
    assert FIGURE_DOC_ID not in data["answer"] and [s["docId"] for s in data["sources"]] == [FIGURE_DOC_ID]


def test_a_refusal_from_the_knowledge_agent_is_not_reported_as_success(monkeypatch):
    from app.llms.knowledge_agent import KnowledgeAnswer
    from app.orchestrator import chat_service

    monkeypatch.setattr(chat_service, "_load_knowledge_docs", lambda query=None, top_k=5: _figure_docs())

    async def llm(query, documents=None, model=None, history=None):
        return KnowledgeAnswer(status="INSUFFICIENT_EVIDENCE", cited_sources=[FIGURE_DOC_ID],
                               answer="INSUFFICIENT_EVIDENCE: The provided documents do not contain sufficient evidence.")

    monkeypatch.setattr(chat_service.default_knowledge_agent, "answer_question", llm)
    data = client.post("/v1/chat", json={"sessionId": "test-sess-know-8",
                                         "question": "Where can I find every figure with its click path?"}).json()
    assert data["status"] == "NO_MATCH"


def _route(monkeypatch, question, session):
    """Which path a question takes; the knowledge search itself is replaced so only routing is tested."""
    from app.llms.knowledge_agent import KnowledgeAnswer
    from app.orchestrator import chat_service

    monkeypatch.setattr(chat_service, "_load_knowledge_docs", lambda query=None, top_k=5: _figure_docs())

    async def llm(query, documents=None, model=None, history=None):
        return KnowledgeAnswer(status="GROUNDED", cited_sources=[FIGURE_DOC_ID], answer="Grounded answer.")

    monkeypatch.setattr(chat_service.default_knowledge_agent, "answer_question", llm)
    data = client.post("/v1/chat", json={"sessionId": session, "question": question}).json()
    return data["intent"], data.get("agent")


def test_a_ui_navigation_question_goes_to_the_knowledge_search_even_if_it_says_report(monkeypatch):
    assert _route(monkeypatch, "how to find RAN report in UI", "route-1") == ("KNOWLEDGE", "KNOWLEDGE_AGENT")


def test_a_short_topic_with_no_matching_report_goes_to_the_knowledge_search(monkeypatch):
    assert _route(monkeypatch, "System overview", "route-2") == ("KNOWLEDGE", "KNOWLEDGE_AGENT")


def test_definition_question_skips_report_matching_and_uses_knowledge_search(monkeypatch):
    from app.llms.knowledge_agent import KnowledgeAnswer
    from app.orchestrator import chat_service

    monkeypatch.setattr(chat_service, "_load_knowledge_docs", lambda query=None, top_k=5: _figure_docs())

    async def llm(query, documents=None, model=None, history=None):
        return KnowledgeAnswer(status="GROUNDED", cited_sources=[FIGURE_DOC_ID], answer="Grounded answer.")

    def report_selector_must_not_run(query):
        raise AssertionError("Definition questions should route directly to document retrieval")

    monkeypatch.setattr(chat_service.default_knowledge_agent, "answer_question", llm)
    monkeypatch.setattr(chat_service.default_report_selector, "select_report", report_selector_must_not_run)
    data = client.post("/v1/chat", json={"sessionId": "route-definition", "question": "Define RAN"}).json()
    assert data["intent"] == "KNOWLEDGE" and data["agent"] == "KNOWLEDGE_AGENT"


def test_a_question_about_how_netiq_works_goes_to_the_documents_despite_report_words(monkeypatch):
    for i, q in enumerate(("Which audit flag is raised when an MW port has an IF frequency but no MW Link Report entry?",
                           "How many points does a direct Wireline connection get in TX discovery scoring?",
                           "For 5G, which core node type is assigned to the control plane?")):
        assert _route(monkeypatch, q, f"route-rule-{i}") == ("KNOWLEDGE", "KNOWLEDGE_AGENT"), q


def test_a_data_question_with_a_circle_still_goes_to_the_reports(monkeypatch):
    intent, _ = _route(monkeypatch, "how many 4G cells in Delhi?", "route-3")
    assert intent == "REPORT"


def test_chat_comparison_two_circles():
    resp = client.post(
        "/v1/chat",
        json={
            "sessionId": "test-sess-cmp-1",
            "question": "Compare 4G cells between Delhi and Haryana",  # names a report: there is no default report
            "user_permitted_circles": ["DL", "HR"],
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["intent"] == "COMPARISON"
    assert len(data["sources"]) == 2
    circles = {s["circle"] for s in data["sources"]}
    assert circles == {"DL", "HR"}


def test_chat_followup_and_export_intent():
    sess = "test-sess-followup-1"
    r1 = client.post(
        "/v1/chat",
        json={
            "sessionId": sess,
            "question": "Show 4G cell inventory for Bihar",
            "filters": {"circle": "BR"},
        },
    )
    assert r1.status_code == 200
    res_id_1 = r1.json()["result_id"]

    # Follow-up export
    r2 = client.post(
        "/v1/chat",
        json={"sessionId": sess, "question": "Export the result"},
    )
    assert r2.status_code == 200
    assert r2.json()["intent"] == "EXPORT"
    assert r2.json()["export"]["resultId"] == res_id_1


def test_unauthorized_circle_and_cross_user_result_rejected():
    # Unauthorized circle
    r_unauth = client.post(
        "/v1/chat",
        json={
            "question": "Show 4G cell inventory for Mumbai",
            "circle": "MH",
            "user_permitted_circles": ["DL"],
        },
    )
    assert r_unauth.status_code == 403

    # Cross-user result ownership check
    saved = default_result_store.save_result(
        owner_username="alice",
        report_id="RAN_CELL_4G",
        report_name="RAN 4G",
        circle="DL",
        domain="RAN",
        columns=[],
        rows=[],
        sources=[],
        applied_filters={},
        data_version="v1",
        data_as_of=None,
        mode="MOCK",
    )
    # Default non-admin caller is 'analyst_user'
    r_res = client.get(f"/v1/results/{saved.result_id}")
    assert r_res.status_code == 403


def test_excel_formula_injection_sanitized():
    assert sanitize_excel_cell("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
    assert sanitize_excel_cell("+SUM(A1:A2)") == "'+SUM(A1:A2)"
    assert sanitize_excel_cell("-1+1") == "'-1+1"
    assert sanitize_excel_cell("@SUM(1,2)") == "'@SUM(1,2)"
    assert sanitize_excel_cell("NormalText") == "NormalText"


def test_agent_testing_requires_developer_or_admin():
    # Non-admin rejected
    r_denied = client.post(
        "/v1/agents/test",
        json={"agent": "report_selector", "question": "Show 4G cells for Delhi"},
    )
    assert r_denied.status_code == 403

    # Admin token allowed (dev/test token containing 'admin')
    r_ok = client.post(
        "/v1/agents/test",
        json={"agent": "report_selector", "question": "Show 4G cells for Delhi"},
        headers={"Authorization": "Bearer netiq-admin-dev-token"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["status"] == "SUCCESS"
    assert r_ok.json()["structured_json"]["report_id"] == "RAN_CELL_4G"
