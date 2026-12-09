"""Run the orchestrator test set through the chat service and score every case.

Run from the netiq-ai folder (MOCK data; no NETIQ server needed):
    python -m scripts.eval_orchestrator                     # every case; the AI model is replaced, so Ollama is not needed
    python -m scripts.eval_orchestrator --llm               # also call the real document search and AI model (Ollama must run)
    python -m scripts.eval_orchestrator --ids ORC-0001,ORC-0699
    python -m scripts.eval_orchestrator --excel docs/NETIQ_Orchestrator_TestBank.xlsx

Cases: tests/datasets/orchestrator_testset.jsonl. Results: logs/eval_orchestrator_results.json.
A case passes when every check that applies to it passes: route (which agent answered), report, filters
(circle, vendor), status, answer text, and no crash. Without --llm, document answers are not judged on
their status, because the AI model's reply is a stand-in.
"""
from __future__ import annotations

import os
import tempfile

if __name__ == "__main__":  # a throwaway chat store and log folder, and sample data only
    _TMP = tempfile.mkdtemp(prefix="netiq_eval_")
    os.environ.update(NETIQ_API_MODE="MOCK", CHAT_DB_PATH=os.path.join(_TMP, "chat.sqlite3"), LOG_DIR=os.path.join(_TMP, "logs"))
    os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

import argparse
import asyncio
import contextlib
import json
import logging
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pydantic import ValidationError

from app.llms.knowledge_agent import KnowledgeAnswer, KnowledgeDocument
from app.orchestrator import chat_service
from app.orchestrator.intent_understanding import IntentUnderstandingService
from src.adapters.netiq_http.client import BackendTimeoutError, BackendUnavailableError, NetIQClientError
from src.schemas.chat import ChatRequest
from src.schemas.user import UserContext
from src.security.circle_access import UnauthorizedCircleError
from src.session.history_policy import NO_HISTORY, history_for_question

ROOT = Path(__file__).resolve().parents[1]
CASES_FILE = ROOT / "tests" / "datasets" / "orchestrator_testset.jsonl"
RESULTS_FILE = ROOT / "logs" / "eval_orchestrator_results.json"

ROUTE_OF_AGENT = {"KNOWLEDGE_AGENT": "KNOWLEDGE", "REPORT_AGENT": "REPORT", "REPORT_SELECTOR": "REPORT",
                  "COMPARISON_AGENT": "COMPARISON", "EXPORT_TOOL": "EXPORT", "CLARIFY_AGENT": "CLARIFY",
                  "POLICY_GUARD": "OUT_OF_DOMAIN", "SCOPE_GUARD": "OUT_OF_DOMAIN"}
DATA_ROUTES = ("REPORT", "COMPARISON", "EXPORT")
STAND_IN_DOC = KnowledgeDocument(doc_id="EVAL-DOC", title="Stand-in passage", domain="NETIQ",
                                 content="NETIQ is a network inventory and audit platform.")


def load_cases(ids: set[str] | None = None) -> list[dict]:
    cases = [json.loads(line) for line in CASES_FILE.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [c for c in cases if not ids or c["id"] in ids]


class _NoModel:
    """The AI model step inside intent understanding, when the model is not used: it always fails, so only the
    rule-based part of intent understanding runs (the same stand-in as Prince's NLU tests)."""

    async def classify_semantic(self, question, *, stage_result, context_hint=None):
        raise RuntimeError("AI model not used in this run")


def chat_service_without_model() -> chat_service.ChatService:
    """A chat service that never calls Ollama: same results on every run (used without --llm and by the tests)."""
    return chat_service.ChatService(intent_service=IntentUnderstandingService(semantic_classifier=_NoModel()))


async def _stand_in_answer(query, documents=None, model=None, history=None):
    return KnowledgeAnswer(status="GROUNDED", cited_sources=["EVAL-DOC"], answer="Stand-in document answer.")


async def _ai_down(query, documents=None, model=None, history=None):
    raise ConnectionError("simulated: AI model not responding")


def _index_missing(query=None, top_k=5):
    raise RuntimeError("simulated: knowledge index missing")


@contextlib.contextmanager
def _conditions(case: dict, service: chat_service.ChatService, use_llm: bool):
    """Stand-in AI model (unless use_llm) and the failure the case asks to simulate."""
    sim = case.get("simulate")
    with contextlib.ExitStack() as stack:
        agent = chat_service.default_knowledge_agent
        if sim == "llm_down":
            stack.enter_context(mock.patch.object(agent, "answer_question", _ai_down))
        elif not use_llm:
            stack.enter_context(mock.patch.object(agent, "answer_question", _stand_in_answer))
        if sim == "knowledge_index_missing":
            stack.enter_context(mock.patch.object(chat_service, "_load_knowledge_docs", _index_missing))
        elif not use_llm:
            stack.enter_context(mock.patch.object(chat_service, "_load_knowledge_docs", lambda query=None, top_k=5: [STAND_IN_DOC]))
        client = service.retrieval.http_client
        real = client.execute_report_query
        failures = {"netiq_api_down": BackendUnavailableError("simulated: NETIQ down"),
                    "netiq_api_timeout": BackendTimeoutError("simulated: NETIQ timeout"),
                    "malformed_response": NetIQClientError("simulated: malformed NETIQ response"),
                    "api_error_response": NetIQClientError("simulated: NETIQ returned HTTP 500")}
        if sim in failures:
            async def fail(*a, **k):
                raise failures[sim]
            stack.enter_context(mock.patch.object(client, "execute_report_query", fail))
        elif sim == "empty_data":
            async def empty(*a, **k):
                page = await real(*a, **k)
                pag = page.pagination.model_copy(update={"returnedRecords": 0, "totalRecords": 0, "hasNext": False})
                return page.model_copy(update={"data": [], "pagination": pag})
            stack.enter_context(mock.patch.object(client, "execute_report_query", empty))
        yield


async def _ask(service, question: str, session_id: str, user: UserContext, messages: list):
    """One chat turn, the way the chat screen sends it (a follow-up also gets the short history)."""
    history = history_for_question(question, messages)
    try:
        request = ChatRequest(query=question, session_id=session_id, history=None if history == NO_HISTORY else history)
    except ValidationError as exc:
        return None, "INPUT_REJECTED", str(exc)[:300]
    try:
        reply = await service.process_chat(request, user)
    except (PermissionError, UnauthorizedCircleError) as exc:  # the API answers these with HTTP 403
        return None, "ACCESS_DENIED", str(exc)[:300]
    except Exception as exc:  # reaches the user as an HTTP 500
        return None, "CRASH", f"{type(exc).__name__}: {str(exc)[:280]}"
    messages += [SimpleNamespace(role="user", content=question, meta={}),
                 SimpleNamespace(role="assistant", content=reply.answer, meta={})]
    return reply, reply.status, reply.answer


async def run_case(case: dict, service: chat_service.ChatService, use_llm: bool = False) -> dict:
    user = UserContext(username="orchestrator_eval", roles=["telecom_analyst"],
                       permitted_circles=case.get("user_circles") or ["*"], is_admin=False)
    session_id, messages = f"eval-{uuid.uuid4().hex[:10]}", []
    t0 = time.perf_counter()
    with _conditions(case, service, use_llm):
        for turn in case.get("prior_turns") or []:
            await _ask(service, turn, session_id, user, messages)
        reply, status, answer = await _ask(service, case["question"], session_id, user, messages)
    route = ROUTE_OF_AGENT.get(reply.agent, reply.agent) if reply else None
    if reply and status == "AMBIGUOUS":
        route = "CLARIFY"  # several reports fit: the user is asked to choose
    report = reply.report_id if reply else None
    filters = dict(reply.applied_filters or {}) if reply else {}

    stand_in = route == "KNOWLEDGE" and not use_llm and not case.get("simulate")  # without --llm the document answer is a stand-in: its words and status are not judged
    checks: dict[str, bool] = {"no_crash": status != "CRASH"}
    expected_status = case.get("expected_status") or []
    if reply:
        checks["route"] = route == case["expected_route"] or route in (case.get("acceptable_routes") or [])
    elif status in ("ACCESS_DENIED", "INPUT_REJECTED"):
        checks["route"] = status in expected_status
    good_reports = {case.get("expected_report"), *(case.get("acceptable_reports") or [])} - {None}
    if good_reports and report and route in DATA_ROUTES:
        checks["report"] = report in good_reports
    if report and route in DATA_ROUTES and case.get("expected_filters"):
        checks["filters"] = all(str(filters.get(k, "")).lower() == str(v).lower() for k, v in case["expected_filters"].items())
    if expected_status and not stand_in:
        checks["status"] = status in expected_status
    text = (answer or "").lower()
    if case.get("must_include_all") and not stand_in:
        checks["must_include_all"] = all(s.lower() in text for s in case["must_include_all"])
    if case.get("must_include_any") and not stand_in:
        checks["must_include_any"] = any(s.lower() in text for s in case["must_include_any"])
    if case.get("must_not_include"):
        checks["must_not_include"] = not any(s.lower() in text for s in case["must_not_include"])

    return {"id": case["id"], "case_type": case["case_type"], "question": case["question"],
            "expected_route": case["expected_route"], "got_route": route or status,
            "expected_report": case.get("expected_report"), "got_report": report,
            "expected_status": expected_status, "got_status": status,
            "expected_filters": case.get("expected_filters") or {}, "got_filters": filters,
            "failed": [k for k, ok in checks.items() if not ok], "passed": all(checks.values()),
            "answer": (answer or "")[:300], "ms": int((time.perf_counter() - t0) * 1000)}


def _print_summary(results: list[dict]) -> None:
    def line(label, rows):
        ok = sum(r["passed"] for r in rows)
        print(f"  {label:<22} {ok:>4}/{len(rows):<4} {100 * ok / len(rows):5.1f}%")
    print(f"\nAll cases:"); line("total", results)
    route_ok = [r for r in results if "route" not in r["failed"] and "no_crash" not in r["failed"]]
    print(f"  right route            {len(route_ok):>4}/{len(results):<4} {100 * len(route_ok) / len(results):5.1f}%")
    for title, key in (("By case type:", "case_type"), ("By expected route:", "expected_route")):
        print(f"\n{title}")
        groups = defaultdict(list)
        for r in results:
            groups[r[key]].append(r)
        for k in sorted(groups, key=lambda g: -len(groups[g])):
            line(k, groups[k])
    print("\nWhy cases fail:", Counter(f for r in results for f in r["failed"]).most_common())
    print("Wrong routes:", Counter(f"{r['expected_route']}->{r['got_route']}" for r in results if "route" in r["failed"]).most_common(8))


def write_excel(results: list[dict], cases: list[dict], path: Path) -> None:
    """The test bank for the portal: every case with its expected and actual result, a summary and a guide."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    font, bold = Font(name="Arial", size=10), Font(name="Arial", size=10, bold=True)
    head_fill = PatternFill("solid", start_color="D9E1F2")
    by_id = {r["id"]: r for r in results}
    wb = Workbook()
    summary, sheet, guide = wb.active, wb.create_sheet("Test cases"), wb.create_sheet("How to read")
    summary.title = "Summary"

    cols = [("ID", 11), ("Question", 60), ("Earlier turns", 30), ("Case type", 14), ("Category", 24), ("Language style", 18),
            ("Expected agent", 15), ("Also OK", 18), ("Expected report", 30), ("Also OK reports", 30), ("Expected filters", 22),
            ("Expected status", 18), ("Expected behaviour", 50), ("Simulated condition", 18), ("User's circles", 12),
            ("Must pass", 9), ("Source", 14), ("Note", 50),
            ("Actual agent", 15), ("Actual report", 30), ("Actual filters", 22), ("Actual status", 16), ("Failed checks", 22),
            ("Result", 9), ("Answer (start)", 60)]
    sheet.append([c for c, _ in cols])
    for c in cases:
        r = by_id.get(c["id"], {})
        sheet.append([c["id"], c["question"], " | ".join(c.get("prior_turns") or []), c["case_type"], c.get("category"),
                      c.get("language_style"), c["expected_route"], ", ".join(c.get("acceptable_routes") or []),
                      c.get("expected_report"), ", ".join(c.get("acceptable_reports") or []),
                      json.dumps(c.get("expected_filters") or {}) if c.get("expected_filters") else "",
                      ", ".join(c.get("expected_status") or []), c.get("expected_behaviour"), c.get("simulate"),
                      ", ".join(c.get("user_circles") or []), "Yes" if c.get("must_pass") else "", c.get("source"), c.get("note"),
                      r.get("got_route"), r.get("got_report"), json.dumps(r["got_filters"]) if r.get("got_filters") else "",
                      r.get("got_status"), ", ".join(r.get("failed") or []),
                      ("PASS" if r["passed"] else "FAIL") if r else "NOT RUN", r.get("answer")])
    for i, (_, width) in enumerate(cols, start=1):
        sheet.column_dimensions[sheet.cell(row=1, column=i).column_letter].width = width
    for row in sheet.iter_rows():
        for cell in row:
            cell.font, cell.alignment = font, Alignment(vertical="top", wrap_text=cell.column in (2, 13, 18, 25))
    for cell in sheet[1]:
        cell.font, cell.fill = bold, head_fill
    sheet.freeze_panes, sheet.auto_filter.ref = "C2", sheet.dimensions
    last = sheet.max_row
    type_col, route_col, result_col = "D", "G", "X"

    summary.append(["NETIQ AI Orchestrator: test bank summary"])
    summary.append([f"{len(cases)} cases; results from the last run of scripts/eval_orchestrator.py "
                    f"({'with' if any(r.get('llm') for r in results) else 'without'} the real AI model)."])
    summary.append([])
    def block(title, col, values):
        summary.append([title, "Cases", "Passed", "Pass rate"])
        for cell in summary[summary.max_row]:
            cell.font, cell.fill = bold, head_fill
        start = summary.max_row + 1
        for v in values:
            n = summary.max_row + 1
            summary.append([v, f"=COUNTIF('Test cases'!{col}2:{col}{last},A{n})",
                            f"=COUNTIFS('Test cases'!{col}2:{col}{last},A{n},'Test cases'!{result_col}2:{result_col}{last},\"PASS\")",
                            f"=IF(B{n}=0,0,C{n}/B{n})"])
            summary.cell(row=n, column=4).number_format = "0.0%"
        n = summary.max_row + 1
        summary.append(["Total", f"=SUM(B{start}:B{n - 1})", f"=SUM(C{start}:C{n - 1})", f"=IF(B{n}=0,0,C{n}/B{n})"])
        summary.cell(row=n, column=4).number_format = "0.0%"
        for cell in summary[n]:
            cell.font = bold
        summary.append([])
    types = [t for t, _ in Counter(c["case_type"] for c in cases).most_common()]
    block("Case type", type_col, types)
    routes = [t for t, _ in Counter(c["expected_route"] for c in cases).most_common()]
    block("Expected agent", route_col, routes)
    for row in summary.iter_rows():
        for cell in row:
            if cell.font != bold:
                cell.font = font
    summary["A1"].font = Font(name="Arial", size=12, bold=True)
    summary.column_dimensions["A"].width, summary.column_dimensions["B"].width = 24, 10
    summary.column_dimensions["C"].width = summary.column_dimensions["D"].width = 10

    for text in [
        "How to read this test bank",
        "",
        "Each row in 'Test cases' is one question a user may ask the NETIQ AI chatbot, with what should happen and what happened in the last run.",
        "Expected agent: who should answer. REPORT = NETIQ report data, KNOWLEDGE = the NETIQ documents, CLARIFY = ask the user one question,",
        "   OUT_OF_DOMAIN = politely refuse (not NETIQ, or a change request), COMPARISON / EXPORT = compare or download report data, SQL = database agent.",
        "Also OK: other agents or reports that are an acceptable answer too.",
        "Expected status: SUCCESS = answered, EMPTY = no records, AMBIGUOUS = asks the user to choose, NO_MATCH = refused or not supported,",
        "   ERROR = a service is down (said plainly), ACCESS_DENIED = the user may not see that circle, INPUT_REJECTED = the question was too long or invalid.",
        "Simulated condition: the failure created for this case (NETIQ down, no data, AI model down, ...).",
        "Must pass: cases also run in the automatic test suite (tests/workflow/test_orchestrator_testset.py); they must never fail.",
        "Failed checks: route (wrong agent), report (wrong report), filters (circle or vendor not applied), status, must_include_* / must_not_include",
        "   (answer text), no_crash (the chatbot raised an error, which the user sees as a server error).",
        "",
        "To refresh: python -m scripts.eval_orchestrator --excel docs/NETIQ_Orchestrator_TestBank.xlsx (add --llm when Ollama runs).",
    ]:
        guide.append([text])
    for row in guide.iter_rows():
        row[0].font = font
    guide["A1"].font = Font(name="Arial", size=12, bold=True)
    guide.column_dimensions["A"].width = 150
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--llm", action="store_true", help="use the real document search and AI model (Ollama must run)")
    parser.add_argument("--ids", help="comma-separated case IDs to run")
    parser.add_argument("--excel", type=Path, help="also write the test bank workbook here")
    args = parser.parse_args()
    logging.disable(logging.WARNING)
    cases = load_cases(set(args.ids.split(",")) if args.ids else None)
    service = chat_service.ChatService() if args.llm else chat_service_without_model()
    results = []
    for i, case in enumerate(cases, 1):
        results.append({**await run_case(case, service, args.llm), "llm": args.llm})
        if i % 100 == 0:
            print(f"  {i}/{len(cases)}", flush=True)
    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_FILE.write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    _print_summary(results)
    print(f"\nPer-case results: {RESULTS_FILE}")
    if args.excel:
        write_excel(results, load_cases() if not args.ids else cases, args.excel)
        print(f"Test bank: {args.excel}")


if __name__ == "__main__":
    asyncio.run(main())
