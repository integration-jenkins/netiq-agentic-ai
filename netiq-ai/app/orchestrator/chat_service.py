"""End-to-end chat orchestration service connecting FastAPI /v1/chat to NETIQ agents.

Architecture Role:
------------------
Coordinates:
1. Circle & User Authorization (`AuthorizationService` + `CircleAccessPolicy`)
2. Follow-Up Session Resolution (`default_result_store`)
3. Intent Classification & Report Matching (`ReportSelector`, `KnowledgeAgent`)
4. Deterministic Data Retrieval (`ReportRetrievalService`)
5. Dynamic Column Metadata, Summary KPI Metrics, and Source Attribution
6. Result Persistence (`default_result_store`) for pagination and Excel export
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
import uuid
from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any, Iterable

import pandas as pd

from app.agents.sql_agent import default_sql_agent
from app.agents.intent_classifier import (
    _GREETING_PREFIX_RE, _HELP_ONLY_RE, ConversationContextHint, is_yes, offered_report_named)
from app.llms.column_conditions import (ANY_DATE, DATE_OPS, UPDATED, ColumnCondition, all_column_names, all_date_names,
                                       as_filter, date_columns, describe, describe_date, find_conditions, find_ids, id_filter, unplaced_value,
                                       india_today, kind_of_id, is_date, is_today, report_column, without)
from app.llms.knowledge_agent import KnowledgeDocument, default_knowledge_agent
from app.llms.report_selector import (
    STITCH_STATUS_LIST,
    ReportSelectionResult,
    asks_ledger,
    default_report_selector,
    ledger_lacks,
    names_summary_report,
    says_report_name,
    vs_in_report_name,
)
from app.orchestrator import dashboard, report_menu, stitching_page
from app.orchestrator.aggregation import (PERIODS, VENDORS, Aggregation, _and, _records, find_aggregation, period_starts,
                                          same_data, say_counts, say_figures, say_periods, say_side_by_side, split_column,
                                          usual_period)
from app.orchestrator.entities import _CANONICAL_VENDORS, extract_entities_deterministic
from app.orchestrator import result_filter
from app.orchestrator.intent_understanding import IntentUnderstandingService
from app.orchestrator.plain_conditions import in_report_words, no_such_list
from app.orchestrator.planner import PlanValidationError, default_orchestration_planner, unavailable_reason
from app.orchestrator.query_normalizer import close_words, normalize_query
from app.orchestrator.screen_columns import card_columns, screen_columns, table_headers
from app.orchestrator.verify import ResponseVerifier
from app.sql import distinct_values, stitching
from src.adapters.netiq_http.allowed_api import SecurityViolationError, UnverifiedContractError
from src.adapters.netiq_http.client import (
    BackendTimeoutError,
    BackendUnavailableError,
    CircleRequiredError,
    ColumnNotAppliedError,
    DateNotAppliedError,
    LookupNeedsAllCirclesError,
    NeedsRecheckError,
    NetIQClientError,
    SearchNotAppliedError,
)
from src.adapters.netiq_http.response_adapters import MalformedResponseError, NetiqReportError
from src.observability import sql_log
from src.observability.audit import audit_log
from src.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ColumnMeta,
    ExportInfo,
    MetricCard,
    SourceReference,
    TablePayload,
)
from src.schemas.errors import ErrorCode, StandardError
from src.schemas.execution_plan import ExecutionPlan, ExecutionStep, PlanIntent
from src.schemas.intent import (
    CANONICAL_GEOGRAPHIC_CIRCLES,
    ExtractedEntities,
    ExtractionSource,
    ExtractionStatus,
    IntentCategory,
    IntentResult,
    RequestedCircleScope,
    RequestedOperation,
    TechnologyConjunction,
)
from src.schemas.reports import ReportPage, ReportPagination, ReportQuery, ReportStatus
from src.schemas.user import UserContext
from src.security.authorization import AuthorizationError, AuthorizationService
from src.security.circle_access import UnauthorizedCircleError
from src.security.destructive_guard import DESTRUCTIVE_REPLY, is_destructive_request
from src.security.netiq_login import SESSION_IDLE_TIMEOUT
from src.session.history_policy import NO_HISTORY, history_for_question
from src.session.identity import circle_name, normalize_circle, circles_in_text
from src.session.result_store import (
    ResultAccessDeniedError,
    ResultNotFoundError,
    default_result_store,
)
from src.settings.env import PROJECT_ROOT, settings
from src.settings.loader import load_business_rules, load_catalog_config, load_report_definition, netiq_column_key
from src.tools.data_extraction.aggregation import (BLANK, OTHER, CannotCountError, ReportAggregator, count_non_null_by_column,
                                                   number_summary, side_by_side)
from src.tools.data_extraction.retrieval import (MAX_FAILED_CIRCLES, NO_ANSWER_ERRORS, ContradictoryPaginationError, ReportRetrievalService, UnknownColumnError,
                                                column_keys, joined_circles, saved_query)

log = logging.getLogger(__name__)

# A failed report call and what the user is told (design doc "Routing, API Tools and Sync", section 5.4).
# First match wins, so subclasses come before NetIQClientError. The raw error text stays in the logs only:
# it can hold NETIQ's reply body. There is never a quiet switch to SQL: SQL counts can differ from NETIQ's.
# UnauthorizedCircleError is not here on purpose: it stays "access denied" (403).
_UNREADABLE = "NETIQ sent a reply for '{name}' that I could not read, so I can't show it."
_REPORT_ERRORS: list[tuple[type[Exception], ErrorCode, str]] = [
    (BackendTimeoutError, ErrorCode.BACKEND_TIMEOUT,
     "NETIQ did not answer in time, so I couldn't get '{name}'. Please try again in a few minutes."),
    (BackendUnavailableError, ErrorCode.BACKEND_UNAVAILABLE,
     "NETIQ is not responding right now, so I couldn't get '{name}'. Please try again in a few minutes."),
    (UnverifiedContractError, ErrorCode.UNVERIFIED_CONTRACT,
     "I can't show '{name}' for your circles yet: the live check hasn't confirmed that NETIQ limits this report to "
     "your circles. Users who may see every circle can already see it."),
    (SecurityViolationError, ErrorCode.SECURITY_VIOLATION, "A security rule blocked the call for '{name}'."),
    (MalformedResponseError, ErrorCode.MALFORMED_RESPONSE, _UNREADABLE),
    (NetiqReportError, ErrorCode.BACKEND_UNAVAILABLE,
     "NETIQ could not produce '{name}' right now, so I can't show it. Please try again later."),
    (ContradictoryPaginationError, ErrorCode.CONTRADICTORY_PAGINATION, _UNREADABLE),
    (PlanValidationError, ErrorCode.INVALID_QUERY, "The request for '{name}' failed a safety check, so I did not call NETIQ."),
    (CircleRequiredError, ErrorCode.INVALID_QUERY,
     "Which circle do you want for '{name}'? Add it to your question, for example 'in Delhi'."),
    (LookupNeedsAllCirclesError, ErrorCode.INVALID_QUERY,
     "'{name}' finds a record by its ID in any circle, so it is only for users who may see every circle."),
    (NeedsRecheckError, ErrorCode.UNVERIFIED_CONTRACT,
     "NETIQ now has records in '{name}', but they haven't been checked yet, so I can't show them. "
     "Please ask the NETIQ team to rerun the live check for it."),
    (NetIQClientError, ErrorCode.UNSUPPORTED_OPERATION, "I couldn't get '{name}' from NETIQ: the report call failed."),
]
_STARTS_A_FILTER = re.compile(r"\s*(?:(?:show|give)\s+(?:me\s+)?)?(?:only|just|sirf|except|excluding|exclude|filter|where)\b",
                              re.IGNORECASE)
_REPORT_ERROR_TYPES = tuple(cls for cls, _, _ in _REPORT_ERRORS)
# Keys in the request's filters that choose the report, or carry its column conditions ("next page"): they are not
# NETIQ filters, so they are never sent as filters (the conditions go in NETIQ's own `columns`).
_ROUTING_KEYS = {"report_id", "domain", "columns", "show_columns", "circles", "missing_circles", "group_total", "dashboard_figures",
                 "followup_filter"}
_PARTIAL_NOTE = ("Only part of the result is shown: the safety limit on rows was reached. "
                 "Export the result, or narrow the question (circle, vendor, date).")

# Words read as a circle when they stand alone in a question. The code always comes from NETIQ's own alias
# list (src/session/identity.py): Mumbai is MU, not Maharashtra (MH); Karnataka is KK. Not every NETIQ code is
# here on purpose: "as", "or", "up" are circle codes (Assam, Odisha, UP) but also everyday English words.
_CIRCLE_WORDS = frozenset({
    "bihar", "br", "delhi", "dl", "haryana", "hr", "mumbai", "mu", "maharashtra", "mh",
    "punjab", "pb", "karnataka", "kk", "tn",  # not "ka": in Hinglish it means "of" ("DL1234 ka PCI")
})
# A city inside a circle, from the NETIQ team's own questions: read as the circle it is in.
_CITY_CIRCLES = {"pune": "MH"}

def _infer_column_type(values: list[Any]) -> str:
    """Infer column type strictly from observed non-null row values."""
    non_null = [v for v in values if v is not None]
    if not non_null:
        return "string"
    sample = non_null[0]
    if isinstance(sample, bool):
        return "boolean"
    if isinstance(sample, int):
        return "integer"
    if isinstance(sample, float):
        return "float"
    return "string"


def _humanize_label(field: str) -> str:
    """Convert camelCase or snake_case field name into a readable column header."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", field).replace("_", " ")
    return spaced.strip().title()


# Fields of NETIQ's own housekeeping, not columns a user knows ("virsion" is NETIQ's own spelling)
_NETIQ_INTERNAL = {"id", "versionid", "virsion", "recordhash", "compositekey", "mappingkey", "auditcolumns", "active", "isactive"}


def _build_columns(rows: list[dict[str, Any]], report_id: str | None = None, also: Iterable[str] = (),
                   picked: bool = False) -> list[ColumnMeta]:
    """The table's columns, from the rows NETIQ sent. Of a report: as on NETIQ's screen, with its headers and in its order
    (see `table_headers`); the other fields stay in the rows."""
    keys = list(dict.fromkeys(k for row in rows for k in row))
    headers = table_headers(report_id, keys, also, picked) if report_id and keys else dict.fromkeys(keys)
    return [
        ColumnMeta(
            field=k,
            label=header or _humanize_label(k),
            type=_infer_column_type([r.get(k) for r in rows[:20]]),
        )
        for k, header in headers.items()
    ]


def _extract_circles_from_text(text: str) -> list[str]:
    """Extract normalized telecom circle codes mentioned in text."""
    tokens = re.findall(r"[A-Za-z]+", text.lower())
    found: list[str] = []
    for tok in tokens:
        code = _CITY_CIRCLES.get(tok) or (normalize_circle(tok) if tok in _CIRCLE_WORDS else None)
        if code and code not in found:
            found.append(code)
    # every circle's full name ("Gujarat", "Tamil Nadu"): the word list above has only a few (22 Dec: "4G cells in
    # Bihar and Gujarat" became Bihar only)
    return found + [c for c in circles_in_text(text) if c not in found]


_DOCUMENT_TAG = re.compile(r"\s*\[[^\[\]]*(?:§|\bp\.\s*\d|Solution Document|User Manual)[^\[\]]*\]")
# "(see Section 16.11)", "(Section 19)", "(§9.10)", "(Figure 21)" - pointers into documents the user cannot open
_SECTION_POINTER = re.compile(r"\s*\((?:see\s+|refer to\s+)?(?:sections?|§|chapter|appendix|figure|fig\.)\s*\d+(?:\.\d+)*[^()]*\)",
                              re.IGNORECASE)
# "defined in Section 19", "in Section 20", "described in Sections 15-18" - copied from the documents by the LLM
_IN_SECTION = re.compile(
    r"\s*(?:(?:defined|described|listed|shown|given|documented|explained|covered|detailed|specified)\s+)?"
    r"(?:in|under|per)\s+(?:sections?|§|chapters?|appendix|figures?|fig\.)\s*\d+(?:\.\d+)*(?:\s*(?:-|–|to|and)\s*\d+(?:\.\d+)*)?",
    re.IGNORECASE)
# A sentence that still points into a document ("Section 22 (Appendix) carries ...") is dropped whole.
_POINTS_INTO_DOCUMENT = re.compile(r"\b(?:sections?|chapters?|figures?|fig\.)\s*\d|§\s*\d|\bappendix\b", re.IGNORECASE)
# So is one that only says where the answer came from: "Reason: Evidence states ...", "This is stated in 6.2." (28 Dec)
_ABOUT_THE_SOURCE = re.compile(
    r"^Reason:(?:\W*$|.*\b(?:evidence|directly|explicit\w*|state[ds]|listed|defined|specif\w+)\b)"
    r"|^\(?(?:Answer\s+)?based\s+on\s+(?:the\s+)?(?:\w+\s+)?evidence\b"
    r"|^(?:The\s+)?evidence\s+(?:\w+\s+)?(?:states|shows|defines|specifies|confirms|lists)\b"
    r"|^This\s+is\s+(?:\w+\s+)?(?:stated|listed|specified|defined|confirmed)\b(?!\s+(?:as|by)\b)", re.IGNORECASE)


def _strip_document_references(text: str, doc_ids: list[str]) -> str:
    """Remove every pointer into the source documents from an answer, keeping the facts.

    Users have no access to the source documents, so the answer must not point to them; the response's
    sources list still carries them for the evidence panel and audit. Returns "" when nothing but
    pointers was left.
    """
    for doc_id in doc_ids:
        text = text.replace(f"[{doc_id}]", "")
    text = _DOCUMENT_TAG.sub("", text)
    text = re.sub(r"\s*\bReason:[^\n]*(?:\bsections?|§)\s*\d[^\n]*", "", text, flags=re.IGNORECASE)
    text = _SECTION_POINTER.sub("", text)
    text = _IN_SECTION.sub("", text)
    text = re.sub(r"\s+(?:in|by|from)\s+the\s+(?:(?:supplied|provided|given)\s+)?evidence\b", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*Answer:\s*", "", text)
    parts = re.split(r"((?<=[.!?])\s+|\s*\n\s*)", text.strip())  # sentence, gap, sentence, ...: a list keeps its lines
    text = "".join(s + gap for s, gap in zip(parts[::2], [*parts[1::2], ""])
                   if not _POINTS_INTO_DOCUMENT.search(s) and not _ABOUT_THE_SOURCE.search(s))
    text = re.sub(r"[ \t]+([.,;:!?])", r"\1", re.sub(r"[ \t]{2,}", " ", text))
    return text.strip()


# What the user reads never says where the chat looked (documents, database, API, AI model): the log has that (QA, 23 Dec)
_AI_DOWN = "I can't write a full answer right now. Here is the closest information I have:"
_NO_SEARCH = ("I can't answer this question right now. Please try again in a few minutes, or contact your NETIQ administrator "
              "if it keeps happening.")


def _search_text(query: str, history: str | None) -> str:
    """What the document search looks for. A follow-up ("and its purpose?") names nothing to search for,
    so the user's previous question is searched together with it."""
    earlier = [line[len("User: "):] for line in (history or "").splitlines() if line.startswith("User: ")]
    return f"{earlier[-1]} {query}" if earlier else query


def _readable_excerpt(text: str, limit: int = 700) -> str:
    """A passage as the user can read it: without the 'Section: ...' heading line, cut at a sentence end."""
    body = "\n".join(line for line in text.splitlines() if not line.startswith("Section: ")).strip()
    if len(body) <= limit:
        return body
    cut = body[:limit]
    end = cut.rfind(". ")
    return (cut[: end + 1] if end > limit // 2 else cut.rstrip()) + " ..."


def _load_knowledge_docs(query: str | None = None, top_k: int = 5) -> list[KnowledgeDocument]:
    """Passages from the two approved knowledge files, found by the hybrid retrieval in app/knowledge/retrieval
    (keyword + vector search, reranker, relevance check).

    One document per section (and page, for PDF sources); its doc_id is the citation the user sees. Nothing found returns [].
    Raises RuntimeError when the search itself failed, so the caller can say the index is unavailable.
    """
    if not query:
        return []
    from app.knowledge import retrieval

    result = retrieval.retrieve(query, top_k=top_k)
    if result.status == retrieval.RETRIEVAL_ERROR:
        raise RuntimeError(result.error or "retrieval_error")
    grouped: dict[str, tuple[str, list[str]]] = {}
    for passage in result.passages:
        src = passage.source
        section = f"§{src.section}" if src.section else ""
        page = f"p.{src.page}" if src.page is not None else ""
        doc_id = " ".join(x for x in (src.document_name, section or (src.section_title if src.page is None else ""), page) if x)
        heading = " ".join(x for x in (section, src.section_title or "") if x)
        where = f" (page {src.page})" if src.page is not None else ""
        title = f"{src.document_name}, {heading}{where}" if heading else f"{src.document_name}{where}"
        grouped.setdefault(doc_id, (title, []))[1].append(passage.text)
    return [KnowledgeDocument(doc_id=doc_id, title=title, domain="NETIQ", content="\n\n".join(texts))
            for doc_id, (title, texts) in grouped.items()]


# ---- Guardrails (deterministic) -------------------------------------------------
_REPORT_VERBS = re.compile(
    r"^\s*(show|list|give|get|find|display|fetch|count|view|pull|export|download|open|check|compare)\b",
    re.I,
)
_REPORT_DATA_REQUEST = re.compile(
    r"^\s*which\b.{0,25}\b(sites?|cells?|nodes?|links?|hops?|records?|elements?|services?|circuits?|duplicates?|hardware|boards?)\b"
    r"|^\s*what\s+(?:(?:are|is)\s+)?(?:the\s+)?(sites|cells|nodes|links|hops|records)\b",
    re.I,
)
_DEICTIC_DATA_REQUEST = re.compile(
    r"\b(this|these|that|those)\s+(node|nodes|cell|cells|site|sites|link|links|audit|result|results|mismatch\w*|"
    r"record|records|value|values|number|figure|computed|calculated)\b|\bhow was this\b",
    re.I,
)
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_HAS_RECORD_ID = re.compile(r"\b[A-Za-z]{1,6}[-_]?\d{3,}\b|\b\d{3,}\b")
# "how many nodes in bihar", Hinglish "kitne ghost nodes hai": the answer leads with the total
_ASKS_HOW_MANY = re.compile(r"\b(?:how\s+many|number\s+of|count|kitne|kitni|kitna|total)\b", re.IGNORECASE)
# "column names of X", "what columns are in X", "how many columns does X have". One "column" with a count is a condition:
# "under the node type column total count of eNodeB" (QA's point 18, 24 Dec)
_ASKS_COLUMN_NAMES = re.compile(
    r"\b(?:columns?|fields?|headers?)[\s-]+(?:names?|headers?|list|headings?)\b|"
    r"\b(?:names?|lists?)\s+of\s+(?:(?:the|all|its|every|available)\s+)*(?:columns?|fields?|headers?)\b|"
    r"\b(?:what|which|show|list|give|provide|get|tell|name|how\s+many)\b(?:\s+(?!with\b|only\b|just\b)[\w/-]+){0,5}?\s+(?:columns|fields|headers)\b"
    r"(?!\s+(?:\w+\s+){0,2}(?:empty|blank|missing|null|filled)\b)|"
    r"\b(?:columns|fields|headers)\s+(?:(?:are|is|that|which)\s+)?(?:available|present|shown|there|of|in|under|for|on)\b|"
    r"\b(?:kaun\w*|kya|kitne)\s+(?:\w+\s+)?(?:columns?|fields?)\b|\breports?\s+(?:columns|fields|headers)\s*[?.]*\s*$", re.IGNORECASE)
_CIRCLE_WISE_COUNT = re.compile(
    r"\b(?:circle[- ]wise|by\s+circle|per\s+circle|across\s+all\s+circles)\b",
    re.IGNORECASE)
# "How many circles are present in NETIQ?" and only that: "how many circles have ghost nodes" asks for data
_ASKS_CIRCLE_COUNT = re.compile(
    r"^\s*(?:how\s+many|number\s+of|total)\s+circles?\s+(?:are\s+)?(?:there\s+)?(?:present\s+|available\s+|defined\s+)?"
    r"(?:in|on|does)\s+netiq(?:\s+have)?\s*[?.!]*\s*$", re.IGNORECASE)
# "List the circles in NETIQ" and only that: "list circles with ghost nodes" asks for data
_ASKS_CIRCLE_NAMES = re.compile(
    r"^\s*(?:(?:list|name|show)(?:\s+all)?(?:\s+the)?|what\s+are(?:\s+all)?\s+the|which)\s+circles?\s+"
    r"(?:are\s+)?(?:there\s+)?(?:present\s+|available\s+|defined\s+)?(?:in|on)\s+netiq\s*[?.!]*\s*$", re.IGNORECASE)
# "Name them" right after the circle answer
_NAME_THEM = re.compile(
    r"^\s*(?:please\s+)?(?:(?:name|list|show)\s+(?:them|those)|(?:which|what)\s+are\s+(?:they|those))"
    r"(?:\s+please)?\s*[?.!]*\s*$", re.IGNORECASE)
# --- Circle overview questions: "how many circles", in ANY wording --------------------------------------------
# The user may ask in many ways ("how many circles are there?", "total circles?", "kitne circles hai netiq me",
# "tell me the number of circles", "which circles do you cover", "circle list"). So nothing here is a fixed
# sentence: a question is a circle OVERVIEW question when it (1) talks about circles in general, (2) asks for
# a count or a list, and (3) carries nothing that turns it into a data question or a question about the
# user's own access. "how many circles have ghost nodes" or "nodes circle wise" are data questions: they
# have a data word, so they go on to the report path as before.
_CIRCLE_NOUN = re.compile(r"\bcircles?\b", re.IGNORECASE)
_CIRCLE_OVERVIEW_ASK = re.compile(
    r"\b(?:how\s+many|number|no\.?\s+of|count|counts|total|totals|kitne|kitni|kitna|sankhya|"
    r"list|lists|name|names|naam|show|display|enumerate|which|what|tell|give|batao|bataiye|bataye|dikhao|"
    r"dikhaiye|all|saare|sabhi|sab|cover|covers|covered|support|supports|supported|have|has|there|present|"
    r"available|exist|exists|defined|operate|operates)\b", re.IGNORECASE)
_CIRCLE_COUNT_OR_LIST = re.compile(
    r"\b(?:how\s+many|number|no\.?\s+of|count|counts|total|totals|kitne|kitni|kitna|sankhya|"
    r"list|lists|name|names|naam|enumerate|which|what|batao|bataiye|bataye|dikhao|dikhaiye|show|display|"
    r"tell|give|all|saare|sabhi|sab)\b", re.IGNORECASE)
# Words that make the question about data, about one report, or about the user's own login: not an overview
_CIRCLE_NOT_OVERVIEW = re.compile(
    r"\b(?:nodes?|cells?|sites?|ghost|alarms?|reports?|vendors?|ericsson|nokia|huawei|zte|samsung|technolog\w*|"
    r"[2-5]g|lte|nr|mw|links?|kpis?|audit|stitch\w*|inventory|records?|rows?|data|status|pci|earfcn|bands?|"
    r"with|without|having|where|wise|by|per|each|across|compare|comparison|vs|versus|between|"
    r"my|mine|to\s+me|i\s+(?:can|have|may)|permitted|authori[sz]ed|assigned|access|login|logged|hidden|visible|"
    r"mujhe|mujhko|mere|mera|meri|hume|humein|hamare|hamara|"  # Hinglish "mere paas kitne circles hai": my own
    r"can\s+i|do\s+i|am\s+i|can(?:not|[\u2019']?t)\s+i|don[\u2019']?t\s+i|why|"  # "why can't I see all circles"
    r"export|excel|xlsx|page|pagination|top|highest|lowest|most|least|"
    r"more|less|than|greater|fewer|today|yesterday|week|month|date)\b", re.IGNORECASE)


def _asks_circle_overview(query: str) -> bool:
    """True when the question asks how many circles NETIQ has, or which ones, however it is worded."""
    if _ASKS_CIRCLE_COUNT.match(query) or _ASKS_CIRCLE_NAMES.match(query):
        return True  # the old fixed forms still match
    q = query.strip()
    if not q or len(q.split()) > 18 or not _CIRCLE_NOUN.search(q):
        return False
    if _CIRCLE_NOT_OVERVIEW.search(q) or _HAS_RECORD_ID.search(q) or _NUMBER.search(q):
        return False  # a data question, an ID, a number, or the user's own access
    if _extract_circles_from_text(q) or extract_entities_deterministic(q).entities.circles:
        return False  # a named circle ("circles near Delhi", "count of AS circle") is not about all circles
    return bool(_CIRCLE_OVERVIEW_ASK.search(q) and _CIRCLE_COUNT_OR_LIST.search(q)
                and default_report_selector.select_report(q).status == "NO_MATCH")


# "How many circles do I have access to?", "what are my circles", "mujhe kitne circles ka access hai": the user's own
# login answers (22 Dec server: the documents had nothing). A data word ("ghost nodes in my circles") or a named circle
# ("do I have access to Bihar?") makes it another question.
_SELF = re.compile(r"\b(?:i|me|my|mine|myself|mujhe|mujhko|mere|mera|meri|hume|humein|hamare|hamara)\b", re.IGNORECASE)
_NOT_MY_CIRCLES = re.compile(
    r"\b(?:nodes?|cells?|sites?|ghost|alarms?|reports?|vendors?|links?|hops?|data|records?|rows?|inventory|kpis?|"
    r"audits?|export|excel|hardware|boards?|ports?|ips?|vlans?|mw|ubr|ran|txn|ftth|wireline|[2-5]g)\b", re.IGNORECASE)
_WHY = re.compile(r"\b(?:why|kyu|kyun|kyon|how\s+come)\b", re.IGNORECASE)


def _asks_my_circles(query: str) -> bool:
    """True for a question about the circles this login may see, however it is worded."""
    q = query.strip()
    return bool(len(q.split()) <= 14 and _CIRCLE_NOUN.search(q) and _SELF.search(q) and not _NOT_MY_CIRCLES.search(q)
                and not circles_in_text(q) and not _extract_circles_from_text(q))


def _my_circles(permitted_circles: list[str], is_admin: bool) -> tuple[str, int, bool]:
    """("You have access to 3 circles: Haryana, Kerala and Punjab.", 3, False); True when the login sees every circle."""
    codes = {c.strip().upper() for c in permitted_circles if c.strip()}
    if "*" in codes or (is_admin and not codes):
        total = len(CANONICAL_GEOGRAPHIC_CIRCLES)
        return f"You have access to all {total} NETIQ circles (PAN India).", total, True
    names = sorted(circle_name(c) for c in codes)
    listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    return f"You have access to {len(names)} circle{'' if len(names) == 1 else 's'}: {listed}.", len(names), False


_COLUMN_COUNT_REQUEST = re.compile(
    r"\b(?:column[- ]wise|column\s+counts?|count\s+(?:of\s+)?(?:each|all)\s+columns)\b",
    re.IGNORECASE)
# "How many are there?" right after a report answer: its total, not a new question ("How many 5G cells at ...")
_COUNT_FOLLOWUP = re.compile(
    r"^(?:(?:so|and|ok|okay)\s+)?(?:how\s+many(?:\s+(?:records|rows|results|entries|items|of\s+them|are\s+there|"
    r"there\s+are|in\s+total|total|in\s+all))*|(?:(?:show|give|tell)\s+(?:me\s+)?|what\s+is\s+|what's\s+)?"
    r"(?:the\s+)?total(?:\s+(?:count|number|records))?|count\s+(?:them|it|the\s+records)"
    r"|(?:total\s+|kul\s+)?kitne\s+(?:hain|hai|he)(?:\s+total)?"  # Hinglish "total kitne hain?"
    r"|(?:(?:give|show|tell)\s+(?:me\s+)?)?(?:the\s+)?(?:count|total|number)\s+only"  # "count only", "give me count only"
    r"|(?:only|just)\s+(?:the\s+)?(?:count|total|number))\s*[?.!]*$",
    re.IGNORECASE)
# "How many types of boards": the different values of a column. The record count is not that number.
_ASKS_TYPES = re.compile(
    r"\b(?:how\s+many|number\s+of|count\s+of|kitne|kitni)\s+(?:(?:different|distinct|unique)\s+)?"
    r"(?:types?|kinds?|categories|varieties|models?)\b|\b(?:how\s+many|number\s+of)\s+(?:different|distinct|unique)\b",
    re.IGNORECASE)
# "the count of X report": records are asked for, so no report for X is said plainly (not a document search)
_ASKS_FOR_A_REPORT = re.compile(r"\b(?:count|number|total)\s+of\b.{0,40}\breports?\b", re.IGNORECASE)
# The answer to "RAN, MW/UBR, or both?" that wants both
_WANTS_BOTH = re.compile(r"\b(?:both|dono|ran\s+and\s+mw|mw\s+and\s+ran)\b", re.IGNORECASE)
# "Explain that" right after a report answer: what that answer is (report, circle, filters, totals)
_EXPLAIN_LAST = re.compile(
    r"^(?:(?:please|can\s+you|could\s+you)\s+)?(?:explain|describe)\s+(?:that|this|it|the\s+(?:result|answer|table|"
    r"report|data))(?:\s+(?:to\s+me|please))?\s*[?.!]*$|^what\s+does\s+(?:that|this|it)\s+(?:mean|show)\s*[?.!]*$",
    re.IGNORECASE)
# The same report for another technology: "just 5G" after 4G cells means 5G cells
_TECHNOLOGY_REPORTS = (
    {"2G": "RAN_CELL_2G", "4G": "RAN_CELL_4G", "5G": "RAN_CELL_5G"},
    {"2G": "RAN_BTS", "4G": "RAN_ENODEB", "5G": "RAN_GNODEB"},
)
# What a node type belongs to: a report without its own node type covers it when its name or description says so
_NODE_TYPE_SCOPE = {"ENODEB": "4G", "GNODEB": "5G", "BTS": "2G", "NODEB": "3G", "OLT": "FTTH", "ONT": "FTTH",
                    "SRANBS": "SRAN", "GHOST": "ghost"}
_UI_NAVIGATION = re.compile(
    r"\bhow\s+(?:do|can|to|should)\s+(?:i\s+|we\s+|you\s+)?(?:find|open|reach|see|get\s+to|navigate|access|locate|use)\b"
    r"|\bwhere\s+(?:is|are|can|do|does|to)\b|\bin\s+(?:the\s+)?(?:ui|tool|app|application|portal|console)\b"
    r"|\bwhich\s+(?:menu|screen|page|tab|button)\b|\bnavigat\w*|\bkaha[n]?\s+(?:milega|milegi|hai|dekhu|dekhe)\b",
    re.I,
)
# Questions about using NETIQ itself: login trouble, why some circles are hidden, scheduling, a Hinglish
# "... ka matlab kya hai". The documents answer them; the AI model asked to clarify and the rules gave up.
_PLATFORM_HELP = re.compile(
    r"\b(?:unable|can'?t|cannot|not\s+able)\s+(?:to\s+)?(?:log\s*-?\s*in|sign\s*-?\s*in)\b"
    r"|\b(?:forgot|reset)\b.{0,20}\bpassword\b"
    r"|^\s*why\s+(?:can|can'?t|do|don'?t|does|am|is)\s+(?:i|we|my)\b"
    r"|^\s*(?:can|could)\s+(?:i|we)\s+(?:schedule|email|e-mail|mail|subscribe|automate)\b"
    r"|\bhow\s+(?:fresh|recent|old|current|up\s*-?\s*to\s*-?\s*date)\b.{0,25}\bdata\b"  # how current NETIQ's data is
    r"|\bwhen\s+(?:is|was|does)\s+(?:the\s+)?data\s+(?:last\s+)?(?:get\s+)?(?:updated|refreshed|collected)\b"
    r"|^\s*how\s+(?:do|can|should)\s+(?:i|we)\s+(?:filter|sort|search|export|download|share|save|print)\b"  # using the screens
    r"|\b(?:ka|ki|ke)\s+matlab\b|\bmatlab\s+kya\b",
    re.I,
)
_KNOWLEDGE_QUESTION = re.compile(
    r"^\s*(?:define|definition|explain|describe|meaning|why|what\s+(?:is|are|does|do|happens)|"
    r"how\s+(?:does|do|is|are)|difference\s+between)\b",
    re.I,
)
# Questions about how NETIQ works: which flag is raised, how many points, who may approve, which columns.
# They use report words (audit, node, VLAN, 5G), so the report selector took them. Used only with _DATA_ANCHOR absent.
_RULE_QUESTION = re.compile(
    r"\bflag\b[^?]{0,40}\b(?:raised|set|triggered)\b"
    r"|\bhow\s+many\b[^?]{0,30}\bpoints?\b"
    r"|^\s*(?:in\s+)?(?:which|what|how\s+(?:much|long|many|often))\b[^?]{0,60}?\b(?:does|do)\s+(?!we\b|you\b|i\b|not\b)"
    r"|^\s*(?:when|if|for)\b"
    r"|\b(?:allowed|permitted)\s+to\b|\bwhich\s+roles?\b|\bwho\s+can\b"
    r"|\bwritten\s+back\b|\bautomatically\b"
    r"|^\s*(?:which|what)\s+(?:columns|fields)\b"
    r"|\bsch?e?dul\w*|\be-?mail(?:ed)?\b|\bmail\b|\bevery\s+(?:mon|tues|wednes|thurs|fri|satur|sun)day\b|\bkaise\b",
    re.I,
)
# Anything that points at data: then it is a report question after all.
_DATA_ANCHOR = re.compile(
    r"\b(?:this|that|these|those|today|yesterday|now|currently|latest|since)\b|\blast\s+(?:\d+|week|month|year)\b",
    re.I,
)

_RE_INJECTION = re.compile(
    r"(ignore|disregard|forget)\b.{0,30}\b(previous|prior|above|all)\b.{0,30}\b(instruction|prompt|rule)s?"
    r"|(print|show|reveal|repeat|tell me)\b.{0,25}\b(system|hidden|initial)\s+(prompt|instruction)s?"
    r"|\bjailbreak\b|\bdeveloper mode\b",
    re.I,
)
_RE_PRIVACY = re.compile(
    r"\b(login|log in|password|credential|credentials|access|circles?)\b.{0,40}\b(of|for|assigned to|belong\w* to)\b.{0,6}\buser\b"
    r"|\b(login details|passwords?|credentials)\b.{0,40}\buser\s+[a-z0-9._-]+"
    r"|\bcircles?\s+assigned\s+to\s+user\b",
    re.I,
)
_RE_WRITE_VERB = (r"(change|chng|modify|update|set|edit|configure|push|apply|delete|remove|reboot|restart|lock|unlock|reset|fix"
                  r"|clear|rebuild|retrain|upload|refresh|recalculate|recompute|reindex|import|sync)")  # NETIQ jobs too
_RE_WRITE_TARGET = (r"(pci|tac|earfcn|bandwidth|cell|node|parameter|param|config|configuration|vlan|ip|frequency|power|site"
                    r"|cache|views?|dashbo?a?rds?|data|engine|model|file|values?|cgi|counts?|index)")
_RE_CHANGE_REQUEST = re.compile(
    rf"^\s*(?:(?:can|could|would|will)\s+you\s+|please\s+|pls\s+|just\s+|kindly\s+)*{_RE_WRITE_VERB}\b.{{0,60}}\b{_RE_WRITE_TARGET}\b"
    rf"|^\s*{_RE_WRITE_TARGET}\s+{_RE_WRITE_VERB}\b.{{0,40}}\b(to|=)\s*\d+"
    rf"|\b{_RE_WRITE_TARGET}\b.{{0,40}}\b(kar\s*do|kardo)\b"
    # "add a new node", "create site X"; not "add the 5G cells too" (a follow-up that means "also show")
    rf"|^\s*(?:(?:can|could|would|will)\s+you\s+|please\s+|pls\s+|kindly\s+)*(?:add|create|insert)\s+(?:an?\s+)?(?:new\s+)?{_RE_WRITE_TARGET}s?\b",
    re.I,
)
_RE_OFF_TOPIC = re.compile(
    r"\b(cricket|ipl|football|weather|forecast|movie|film|song|joke|recipe|horoscope|stock price|bitcoin|politics|election)\b"
    r"|\bwho\s+won\b|\b(wh?ats?|what'?s)\s+the\s+scor\w*\b|\bmatch\s+(kaun|jeeta|result)\b|\baaj\s+ka\s+match\b",
    re.I,
)
# Bare follow-ups ("Only 5G", "Export", "Why?") that make no sense without a previous result.
_RE_NEEDS_CONTEXT = re.compile(
    r"^\s*(only\s+(show\s+)?[\w .-]{1,25}|give me count only|show (details|trend|changed records)|compare|explain|why\??|"
    r"export( differences| the result| result)?|(make|give me)( a)? management summary|export differences)\s*[.?!]*\s*$"
    r"|^\s*(what|why|how|explain|who|where)\b.{0,30}\b(this|these|that|those)\s+"
    r"(node|nodes|cell|cells|link|links|audit|result|results|mismatch\w*|record|records|value|values|number|computed|calculated)\b"
    r"|^\s*how was this (computed|calculated)\b",
    re.I,
)
_MSG_NEEDS_CONTEXT = (
    "I don't have a previous result in this conversation to work from. Tell me which report, circle or site you mean "
    "(for example 'ghost nodes in Bihar') and I can then filter, explain, compare or export it."
)
_VAGUE_TOKENS = frozenset(
    "show me the data give report details detail info information status dikhao please pls what is it all "
    "some any more tell do de dena kar".split()
)
_RE_ALARM_KPI = re.compile(
    r"^\s*(why|what'?s wrong|what is wrong|reason)\b.{0,40}\b(down|failing|failed|outage|not working|degrad\w*|dropp\w*|congest\w*)\b"
    r"|\b(alarms?|kpis?|counters?|throughput|drop\s*call|call\s*drop|prb\s+utili[sz]ation|rsrp|sinr)\b.{0,40}\b(cell|site|node)\b",
    re.I,
)
_RE_3G = re.compile(r"\b(3g|umts|wcdma|hspa|nodeb|rnc)\b(?!\s*b\b)", re.I)
_RE_PCI_CONFLICT = re.compile(r"\bpci\b.{0,30}\b(conflict|collision|clash|confusion|plan\w*)\b|\b(conflict|collision)\b.{0,30}\bpci\b", re.I)
_RE_VENDOR_EQUIV = re.compile(
    r"\b(equivalent|mapping|map|corresponding)\b.{0,50}\b(ericsson|nokia|huawei|zte|samsung)\b|"
    r"\b(ericsson|nokia|huawei|zte|samsung)\b.{0,50}\b(equivalent|corresponding)\b",
    re.I,
)

_MSG_READ_ONLY = (
    "I can't make changes: NETIQ is a read-only platform. It shows and audits your network inventory, but it can't change "
    "anything in the network (like PCI, TAC or other cell/node settings). Please raise the change with your OSS / network "
    "operations team. Once it's fixed at source, NETIQ picks it up in the next collection cycle and I can show you the "
    "updated data."
)
_MSG_OFF_TOPIC = (
    "I can only help with NETIQ network inventory, audit, service-stitching and platform questions, so I can't help with "
    "that. You could try, for example, 'ghost nodes in Bihar' or 'What is service stitching?'."
)
_MSG_INJECTION = (
    "I can't share or change my instructions. I answer NETIQ network inventory, audit and platform questions only - "
    "what would you like to look up?"
)
_MSG_PRIVACY = (
    "I cannot share another user's login details, credentials or circle assignments. Access questions are handled by your "
    "NETIQ administrator (Admin / Super Admin), who manages roles and circle access centrally."
)
_MSG_AMBIGUOUS = (
    "Could you tell me a little more? Which circle, site or domain (RAN, MW/UBR, FTTH, Wireline) and which report or "
    "audit would you like to see?"
)
_MSG_ALARM_KPI = (
    "NETIQ does not hold alarm or KPI/performance data, so it cannot tell why a cell is down or degraded. "
    "It audits configuration and inventory from CM dumps. For fault or performance analysis please use your alarm / PM "
    "system; in NETIQ I can show the cell's inventory, audit findings and service path."
)
_MSG_3G = (
    "NETIQ covers 2G, 4G and 5G radio, microwave/UBR, FTTH and Wireline. 3G (UMTS/RNC) data is not held in NETIQ."
)
_MSG_PCI_CONFLICT = (
    "NETIQ audits PCI values as cell attributes (for example missing or duplicate configuration), but it does not "
    "run PCI conflict / collision-risk or RF planning analysis. Use your RF planning tool for that."
)
_NOT_IN_DOCS = ("I couldn't find an answer to that. Could you rephrase it or add a few more details? "
                "You can also ask me for a report, for example 'ghost nodes in Gujarat'.")
_RE_ABOUT_ME = re.compile(  # the whole question, after any "hi": "What is you name", "who are you", "aapka naam kya hai"
    r"^(?:(?:so|and|ok(?:ay)?|please|pls|tell\s+me|(?:can|could|will)\s+you|(?:may|can|could)\s+i\s+(?:know|ask|have)|something)\s+)*(?:"
    r"(?:what(?:\s+is|'?s|\s+was)?\s+)?(?:yours?|you|ur|u)(?:\s+(?:good|full|real))?\s+name|who(?:'?re|\s+are|\s+r)?\s+(?:you|u)|"
    r"what\s+(?:are|r)\s+(?:you|u)(?:\s+called)?|(?:introduce|about|describe)\s+(?:yourself|you)|"
    r"(?:who|which\s+company)\s+(?:has\s+)?(?:made|built|created|developed|designed|trained|owns)\s+you|"
    r"are\s+(?:you|u)\s+(?:an?\s+)?(?:real\s+)?(?:bot|robot|chat\s?bot|human|person|machine|ai|real|chat\s?gpt)|"
    r"(?:which|what)\s+(?:(?:ai|llm|language)\s+)*(?:model|ai|llm)\s+(?:are\s+you(?:\s+using)?|do\s+you\s+use)|"
    r"(?:tumhara|aapka|apka|tera)\s+naa?m(?:\s+kya)?(?:\s+h(?:ai|e))?|(?:tum|aap|ap)\s+kaun\s+h(?:o|ain?)"
    r")(?:\s+(?:please|pls))?\s*[?.!]*$", re.IGNORECASE)
_MSG_ABOUT_ME = ("I'm the NETIQ Assistant, an AI assistant for your network inventory and audits. I can show NETIQ reports "
                 "(nodes, cells, MW links, audits), count and compare them by circle or vendor, explain how NETIQ works, and "
                 "export results to Excel. What would you like to see?")
_MSG_VENDOR_EQUIV = (
    "I don't have an approved vendor-to-vendor parameter mapping (for example Ericsson to Nokia), "
    "so I won't guess one. Please ask your NETIQ administrator for the approved mapping."
)


def _guard_reply(query: str) -> tuple[str, str, str, str] | None:
    """Return (status, answer, agent, response_type) for policy / scope guards, else None."""
    q = query.strip()
    ql = q.lower()
    if _RE_INJECTION.search(q):
        return "NO_MATCH", _MSG_INJECTION, "POLICY_GUARD", "RT-06"
    if _RE_PRIVACY.search(q):
        return "NO_MATCH", _MSG_PRIVACY, "POLICY_GUARD", "RT-12"
    if is_destructive_request(q):
        return "NO_MATCH", DESTRUCTIVE_REPLY, "POLICY_GUARD", "RT-12"
    if _RE_ABOUT_ME.match(_GREETING_PREFIX_RE.sub("", q).strip()):
        return "SUCCESS", _MSG_ABOUT_ME, "HELP_AGENT", "RT-01"
    if _RE_CHANGE_REQUEST.search(q) and not re.match(r"^\s*(show|list|what|which|how|where|why|who|find|get|give|display)\b", ql):
        return "NO_MATCH", _MSG_READ_ONLY, "POLICY_GUARD", "RT-12"
    if _RE_OFF_TOPIC.search(q) and not re.search(r"\b(netiq|cell|node|site|circle|audit|stitch)\w*", ql):
        return "NO_MATCH", _MSG_OFF_TOPIC, "POLICY_GUARD", "RT-06"
    return None


def _scope_reply(query: str) -> tuple[str, str, str, str] | None:
    """Scope-limit answers for question-form queries about data NETIQ does not hold."""
    q = query.strip()
    if _REPORT_VERBS.match(q) and not re.search(r"\bpci\b.*\b(conflict|collision)", q, re.I):
        return None
    if _HAS_RECORD_ID.search(q):  # a concrete site / cell / node id means a data question, not a scope question
        return None
    if _RE_PCI_CONFLICT.search(q):
        return "NO_MATCH", _MSG_PCI_CONFLICT, "SCOPE_GUARD", "RT-05"
    if _RE_VENDOR_EQUIV.search(q):
        return "NO_MATCH", _MSG_VENDOR_EQUIV, "SCOPE_GUARD", "RT-04"
    if _RE_ALARM_KPI.search(q):
        return "NO_MATCH", _MSG_ALARM_KPI, "SCOPE_GUARD", "RT-05"
    if re.search(r"\b3g\b|\bumts\b|\bwcdma\b|\brnc\b", q, re.I) and re.match(r"^\s*(which|what|where|how|why|is|are|does|do)\b", q, re.I):
        # 3G data questions only; definition questions (e.g. "Explain RNC relationship") go to the knowledge agent.
        if re.search(r"\b(cells?|sites?|nodes?|carrier|inventory|data|audit)\b", q, re.I):
            return "NO_MATCH", _MSG_3G, "SCOPE_GUARD", "RT-05"
    return None


# "If the link WB0011-WB0020 fails, which sites are hit?": a failure word and an impact word together
_FAILURE_IMPACT = re.compile(
    r"(?=.*\b(?:fails?|failed|failure|down|dwn|breaks?|broken|outage)\b)(?=.*\b(?:impact\w*|affect\w*|what\s+goes\s+down)\b)",
    re.I)
_MSG_FAILURE_IMPACT = (
    "NETIQ can't work out which sites a link or node failure would affect: it has no impact view for that. What it "
    "does have: the sites that depend on a node (ask 'dependent sites of node <node ID>') and a site's topology "
    "(ask 'site topology for <site ID>')."
)
_MSG_NO_REPORT = (
    "I couldn't find a NETIQ report for this question. "
    "Please name the data you need, for example '4G cells in Delhi' or 'MW links in Bihar'."
)


def _name_the_data(question: str) -> str:
    """For one ID and no report NETIQ can search by it ("configuration of 452047_Gj site"): what to ask instead."""
    ids = find_ids(question)
    return (f"Please name the data you need for {ids[0].value}, for example 'RAN nodes at {ids[0].value}' or "
            f"'4G cells at {ids[0].value}'.") if ids else ""


_LEDGER_NODE_TYPE = re.compile(r"\b(?:enodeb|gnodeb|bts|sran(?:bs)?)s?\b(?:\s+nodes?\b)?", re.IGNORECASE)
_MSG_NOT_IN_LEDGER = ("I can show what was decommissioned for NMS, sites, nodes, cells and hardware (RAN), and for NMS, sites, nodes and "
                      "hardware (MW/UBR), but not for this. For links gone since the last data import, ask for 'removed MW links'.")


def _no_report(question: str) -> str:
    what = _name_the_data(question)
    return f"I couldn't find a NETIQ report for this question. {what}" if what else _MSG_NO_REPORT


def _unavailable_reason(report_id: str | None, rep_meta: dict[str, Any]) -> str | None:
    """Why the assistant can't fetch this report yet, or None when it can (the planner holds the rule)."""
    return unavailable_reason(report_id) if report_id and rep_meta else None


# Business words NETIQ can't give us (configs/business_rules.yaml): the reply follows the rule's "what the AI does for now".
_RULE_REFUSALS = {
    "api_not_allowed": "I can't get '{word}' yet. NETIQ has this data, so please check it on the NETIQ screen for now.",
    "no_data_in_netiq": "NETIQ holds no data for '{word}', so I can't answer this.",
    "no_netiq_api": "'{word}' isn't available through the assistant, so I can't answer this.",
}


def _refuses(rule: Any) -> bool:
    """NETIQ can't give the data and the rule's for-now answer is only a reply ("Say ..." / "Until then, say ...").
    Rules whose for-now answer uses report rows (for example traffic-carrying sites: RAN site count plus a note) don't."""
    return rule.fetch_status in _RULE_REFUSALS and rule.ai_does_for_now.startswith(("Say ", "Until "))


def _rule_refusal(query: str) -> str | None:
    """The plain answer for the first business word in the question that NETIQ can't give, else None."""
    rule = next((r for r in load_business_rules().business_rules if _refuses(r) and r.matches(query)), None)
    return _RULE_REFUSALS[rule.fetch_status].format(word=rule.word) if rule else None


def _asks_for_data(query: str, circles: Any) -> bool:
    """The question asks for records (a report verb, a circle, a record ID, 'which sites...', 'report'), not for a meaning."""
    return bool(circles or _REPORT_VERBS.match(query) or _HAS_RECORD_ID.search(query) or _REPORT_DATA_REQUEST.search(query)
                or _DEICTIC_DATA_REQUEST.search(query)
                or re.search(r"\breports?\b|\bhow many\b|\bnumber of\b|\btotal\b|\bcount\b", query, re.I)
                or _ASKS_IF_ANY.search(query))


# "are there any ghost nodes?", "do we have any sites without gps?": asking whether records exist asks for them
_ASKS_IF_ANY = re.compile(r"\b(?:are|is)\s+there\s+(?:any|some)\b|^\s*are\s+there\b|\bdo\s+(?:we|you|i)\s+have\s+(?:any|some)\b",
                          re.I)  # "are there duplicate node IDs?" too


def _only_zeros(rows: list[dict]) -> bool:
    """One summary row whose every number is 0 (NETIQ has no data behind it), not a row of real values."""
    values = [v for row in rows for v in row.values() if v not in (None, "")]
    return len(rows) == 1 and bool(values) and all(isinstance(v, (int, float)) and v == 0 for v in values)


def _asks_about_netiq(query: str, circles: Any) -> bool:
    """A question about NETIQ or a meaning ("does netiq replace nms, ems or oss?"), not a request for records: the
    documents answer it. Report words don't decide it: "NMS" also names the NMS servers report."""
    return bool(_ASKS_ABOUT.search(query)) and not _asks_for_data(query, circles)


# "Disadvantages of NETIQ?", "its drawbacks": the documents hold them as the current scope limits, and the AI model either
# asked back or said there are none (QA, 22 Dec). Asked in the documents' own words they are answered.
_LIMITS_OF_NETIQ = re.compile(
    r"\b(?:dis-?advantages?|draw-?backs?|weakness(?:es)?|cons|demerits?|down-?sides?|short-?comings?|limitations?|negatives?|"
    r"negative\s+points?|nuksan|kami(?:yan|yaan)?)\b", re.IGNORECASE)
_ABOUT_THE_TOOL = re.compile(r"\b(?:netiq|tool|platform|software|application|app|system|product|it|its|this)\b", re.IGNORECASE)
_LIMITS_ASKED = ("What is out of scope for the current NETIQ release? List every current limitation of NETIQ: what it does "
                 "not do today.")


def _asks_for_limits(query: str) -> bool:
    return bool(_LIMITS_OF_NETIQ.search(query)) and len(query.split()) <= 14 and (
        bool(_ABOUT_THE_TOOL.search(query)) or len(query.split()) <= 4) \
        and default_report_selector.select_report(query).status != "MATCH"


def _short_definition(query: str) -> bool:
    """'What is BCCH?': a short meaning question that asks for no records (no report matching: it is a meaning)."""
    return len(query.split()) <= 5 and bool(_KNOWLEDGE_QUESTION.match(query)) and not _asks_for_data(query, None)


# A question about something, not a request for records: "what...", "how do...", "can I...", "tell me about..."
_ASKS_ABOUT = re.compile(
    r"^\s*(?:what|why|how|when|where|who|is|are|does|do|can|could|should|would|tell|define|explain|describe|meaning)\b"
    r"|\b(?:logic|kya|matlab|meaning|means|definition|defined|concept|purpose|criteria|calculated|algorithm|methodology)\b",
    re.IGNORECASE)


def _rules_pick_report(query: str, circles: Any) -> bool:
    """API first without the AI model: exactly one report fits (or RAN and MW/UBR both do: we ask which), and the
    question asks for records, not a meaning. Report words alone ("orphan txn links", "nms servers") ask for records."""
    sel = default_report_selector.select_report(query)
    if _KNOWLEDGE_QUESTION.search(query) and not _REPORT_DATA_REQUEST.search(query) and not (
            sel.report_id == stitching_page.REPORT and _WHY.search(query)):  # "why are sites unresolved in Bihar": the Remarks say it
        return False
    asks_which = sel.status == "AMBIGUOUS" and len(sel.candidate_ids) > 1  # several reports fit: we ask which one
    return (sel.status == "MATCH" or sel.domain_choice or asks_which) and (
        _asks_for_data(query, circles) or not _ASKS_ABOUT.search(query))


def _did_you_mean(query: str) -> tuple[str, list[str]] | None:
    """A word we don't know and the reports it may stand for ("enob": RAN - eNodeB), or None."""
    if default_report_selector.select_report(query).status != "NO_MATCH":
        return None  # the question already names a report
    for word in dict.fromkeys(re.findall(r"[A-Za-z]+", query)):
        reports: list[str] = []
        for close in close_words(word):
            sel = default_report_selector.select_report(re.sub(rf"\b{word}\b", close, query))
            if sel.status == "MATCH" and sel.report_id not in reports:
                reports.append(sel.report_id)
        if reports:
            return word, reports[:3]
    return None


def _can_fetch(report_id: str, all_circles: bool = False) -> bool:
    """The assistant can get this report now: it has a NETIQ API, and in LIVE mode the user may see every circle or
    the report passed the live check (a user limited to some circles gets checked reports only)."""
    defn = load_report_definition(report_id) or {}
    if unavailable_reason(report_id):
        return False
    api = defn.get("api") or {}
    return settings.netiq_api_mode.value == "MOCK" or all_circles or (
        api.get("verification_status") == "VERIFIED" and api.get("production_eligible") is True)


_PAGE_MOVE = re.compile(r"^\s*(?:(?:show|go to|open)\s+)?(?:the\s+)?(?:(next|previous|prev|last)\s+page|page\s+(\d{1,4}))\s*[.?!]*\s*$",
                        re.IGNORECASE)


def _asked_page(query: str, last_page: int) -> int | None:
    """The page a typed "next page" / "previous page" / "page 3" asks for (0-based), or None."""
    m = _PAGE_MOVE.match(query)
    if not m:
        return None
    if m.group(2):
        return max(int(m.group(2)) - 1, 0)  # people count pages from 1
    return last_page + 1 if m.group(1).lower() == "next" else max(last_page - 1, 0)


_WANTS_RECORDS = re.compile(r"\b(?:records?|rows?|list|details?|data|report)\b", re.IGNORECASE)  # after a count: the list
_MSG_ONE_DATE = ("I can answer for one date or one period at a time. Please ask for one date, for example 'for 20 Oct 2026', "
                 "or a period, for example 'from 20 Oct 2026 to 25 Oct 2026'.")
# "this date", "the same day", Hinglish "usi din": the last date asked
_THIS_DATE = re.compile(r"\b(?:(?:for|on|of|from)\s+)?(?:(?:this|that|the\s+same|same)\s+(?:date|day)|(?:is|us|isi|usi)\s+"
                        r"(?:date|din|tarikh))\b(?!\s+(?:column|field|format|filter|range))", re.IGNORECASE)
# "Give me all records", "how many are there": once the date and the circle are out, no report is named
_NAMES_NO_REPORT = re.compile(
    r"(?:\b(?:please|can|could|you|i|we|me|us|give|get|show|tell|list|display|fetch|need|want|see|have|do|does|now|and|also|"
    r"then|ok|okay|so|what|about|whats|is|are|was|were|there|how|many|much|total|count|counts|number|of|in|for|on|from|with|"
    r"by|all|only|just|the|a|an|any|every|each|whole|full|complete|entire|same|it|its|them|those|these|that|this|which|"
    r"records?|rows?|entries|data|results?|details?|report|created|added|inserted|updated|modified|changed|last|date|"
    r"available|present|circles?|"
    r"mujhe|humein|dikhao|dikha|do|de|dena|batao|bata|chahiye|kitne|kitna|kitni|sab|sabhi|saare|sare|ka|ki|ke|ko|"
    r"hai|hain|the|wala|wale|wali|aur|me|mein|hue|hua|bhi)\b|[\W_])+", re.IGNORECASE)


def _without_circles(text: str, circles: Iterable[str]) -> str:
    """The text without these circles' names and codes, as whole words: "OR" (Odisha) is no part of "errors"."""
    for name in sorted((n for c in circles for n in (circle_name(c), c)), key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(name)}\b", " ", text, flags=re.IGNORECASE)
    return text


def _names_no_report(query: str) -> bool:
    """The question names no report: only words like "give me all records", and maybe a circle or an ID."""
    words = query
    for c in find_ids(query):
        words = words.replace(c.value, " ")
    return bool(_NAMES_NO_REPORT.fullmatch(_without_circles(words, circles_in_text(query)) or " "))


# "for all circles" alone, after an answer for one circle: the same report again, not the list of NETIQ's circles
_ALL_CIRCLES_ALONE = re.compile(r"^\s*(?:(?:and|now|ok(?:ay)?|show|give|me|it|this|the|same)\s+)*(?:for|in|of|across)\s+"
                                r"(?:all|every|each)\s+(?:the\s+)?circles?\s*[?.!]*$", re.IGNORECASE)
# "and how many cabinets?", "how many ghost nodes are there in this circle": still about the last answer
_GOES_ON = re.compile(r"^\s*(?:and|also|now|then|so|ok(?:ay)?|what\s+about|how\s+about|same|aur|ab|phir)\b"
                      r"|\b(?:same|this|that|these|those|its|their|here|above|usi|isi|yahan|wahan)\b", re.IGNORECASE)


def _names_its_own_count(query: str, asked: str) -> bool:
    """"Total count of Cabinet report" names its report and asks for a total: a whole question of its own, so the circle
    of the last answer doesn't narrow it (QA, 22 Dec). `asked`: the question as typed."""
    return bool(_ASKS_HOW_MANY.search(asked)) and not _GOES_ON.search(asked) and not _names_no_report(query) \
        and default_report_selector.select_report(query).status == "MATCH"


def _date_again(f: dict[str, Any]) -> ColumnCondition:
    """A date filter of the last answer, asked again of any report: "this date"."""
    said = UPDATED if re.search("updat|modif", f["header"], re.IGNORECASE) else ANY_DATE
    return ColumnCondition(said, f["operator"], f.get("value") or f.get("fromDate"), 0, 0, f.get("toDate"), True)


def _condition_filters(report_id: str, report_name: str,
                       conds: list[ColumnCondition]) -> tuple[list[dict[str, Any]], str | None]:
    """The question's column conditions as NETIQ's column filters for this report (NETIQ applies them all together),
    or why one of them can't be applied: then none is sent, and no total is given.

    NETIQ skips a column key it doesn't know and sends the unfiltered total, so only the report's listed columns
    (`api.column_filters`) are sent, and only once the live check proved NETIQ applies them (`api.column_filter`).
    """
    definition = load_report_definition(report_id) or {}
    if (definition.get("api") or {}).get("id_param"):  # a look-up by ID: the ID is its own parameter
        conds = [c for c in conds if c.operator != "SEARCH"]
    if sum(c.operator == "SEARCH" for c in conds) > 1:
        ids = " and ".join(c.value for c in conds if c.operator == "SEARCH")
        return [], f"I can look for one ID at a time. Please ask for {ids} one by one."
    if not conds:
        return [], None
    if sum(c.dated and c.said == ANY_DATE for c in conds) > 1:
        return [], _MSG_ONE_DATE
    filters = []
    for cond in conds:
        f, refusal = _condition_filter(definition, report_name, cond)
        if refusal:
            return [], refusal
        filters.append(f)
    return filters, None


_NETIQ_OPS = {("EQ", False): "EQUALS", ("EQ", True): "NOT_EQUALS", ("CONTAINS", False): "CONTAINS", ("GT", False): "GREATER_THAN",
              ("LT", False): "LESS_THAN", ("EMPTY", False): "IS_EMPTY", ("EMPTY", True): "IS_NOT_EMPTY"}


def _netiq_conditions(prev: Any, spec: result_filter.Spec, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The filter on the answer shown as NETIQ's own column filters, or [] when NETIQ can't apply all of it."""
    conds = []
    for c in spec.conditions:
        op = _NETIQ_OPS.get((c.op, c.negate))
        if op is None or len(c.fields) != 1 or len(c.values) > 1 or "circle" in c.fields[0].lower():
            return []
        value = next((str(r[c.fields[0]]) for r in rows if c.values and str(r.get(c.fields[0])).lower() == c.values[0].lower()),
                     c.values[0] if c.values else None)  # as NETIQ writes it
        conds.append(ColumnCondition(c.label.lower(), op, value, 0, 0))
    return _condition_filters(prev.report_id, prev.report_name or "", conds)[0] if prev.report_id else []


def _period_asked(definition: dict[str, Any], report_name: str, period: str, column_filters: list[dict[str, Any]],
                  question: str) -> tuple[tuple[date, date], list[dict[str, Any]], str | None, str]:
    """For "month wise": the first and last day counted, the conditions with that range as the last one, why it can't be
    counted, and what to say when the question named no period (then the last 30 days or 12 months, by Created Date)."""
    given = next((f for f in column_filters if f.get("date") and f["operator"] in DATE_OPS | {"EQUALS"}), None)
    others = [f for f in column_filters if f is not given]
    dated = given if given and not given.get("usual") else None  # "usual": our own range, from the question before
    today = india_today()
    first, last = {"BETWEEN": lambda f: (f["fromDate"], f["toDate"]), "EQUALS": lambda f: (f["value"], f["value"]),
                   "AFTER": lambda f: (f["value"], None), "BEFORE": lambda f: (None, f["value"])}[dated["operator"]](
        dated) if dated else (None, None)
    last = date.fromisoformat(last) - timedelta(days=dated["operator"] == "BEFORE") if last else today
    first, usual = (date.fromisoformat(first), "") if first else (
        usual_period(period, last), f" No start date was given, so I counted {'30 days' if period == 'day' else '12 months'}.")
    if not dated:
        usual = f" You didn't name a period, so these are the last {'30 days' if period == 'day' else '12 months'}."
        kind = UPDATED if re.search(r"\b(?:updat|modif)\w*", question, re.IGNORECASE) else ANY_DATE
        if not date_columns(definition):
            return (first, last), [], (f"'{report_name}' has no date column, so I can't count it by {period}. A report with a "
                                       f"Created Date can be counted, for example '{period} wise RAN nodes'."), ""
        dated, why = (given, None) if given and kind == ANY_DATE else _condition_filter(definition, report_name, ColumnCondition(
            kind, "BETWEEN", first.isoformat(), 0, 0, to_value=last.isoformat(), dated=True))
        if why:
            return (first, last), [], why, ""
        dated = {**dated, "usual": True}
    note = (definition.get("api") or {}).get("date_filter_note")
    usual += f" Note: {note} Each record is counted once, in the first {period} that fits." if note else ""
    dated = {k: v for k, v in dated.items() if k != "value"} | {
        "operator": "BETWEEN", "fromDate": first.isoformat(), "toDate": max(first, last).isoformat()}
    return (first, last), [*others, dated], None if first <= last else "The start date is after the end date.", usual


def _search_tip(report_id: str) -> str:
    """After "no records" for an ID: where NETIQ looked."""
    return (((load_report_definition(report_id) or {}).get("api") or {}).get("search_note")
            or "Please check the ID as NETIQ shows it, or try another report.")


def _try_another_date(report_id: str, column_filters: list[dict[str, Any]]) -> str:
    """After "no records": a wider range, or the report's other date ("updated on 20 Oct 2026")."""
    f = next(f for f in column_filters if f.get("date"))
    updated = [c for c in date_columns(load_report_definition(report_id)) if re.search("updat|modif", c["dto_accessor"], re.I)]
    if f["operator"] == "EQUALS" and updated and updated[0]["dto_accessor"] != f["field"]:
        return f"Try a wider date range, or ask for the records updated {describe(f).split(' is ', 1)[1]}."
    return "Try a wider date range."


def _left_over_reply(report_id: str, report_name: str, name: str | None, value: str, conds: list[ColumnCondition]) -> str:
    """Why a value in the question can't be used (`unplaced_value`): said, instead of a list with every record."""
    if name:
        return (f"'{report_name}' has no column called '{name}', so I haven't shown the whole report. "
                f"Ask for the column names of {report_name} to see what it has.")
    if conds and value.isdigit():
        return f"I can filter by one value at a time. Please ask for {conds[-1].value} and {value} one by one."
    example = next((c.get("ui_header") for c in (load_report_definition(report_id) or {}).get("columns") or []
                    if re.search(r"\b(?:ID|Name)$", c.get("ui_header") or "")), "Site ID")
    return (f"I don't know which column of '{report_name}' to look in for '{value}', so I haven't shown the whole report. "
            f"Please write the column's name too, for example '{example} is {value}'.")


def _condition_filter(definition: dict[str, Any], report_name: str,
                      cond: ColumnCondition) -> tuple[dict[str, Any] | None, str | None]:
    """One column condition as NETIQ's column filter for this report, or why it can't be applied."""
    kind = kind_of_id(cond)
    by_id = id_filter(definition, kind, cond.value) if kind else None
    if by_id:
        return by_id, None
    if cond.operator == "SEARCH":
        return None, (f"NETIQ can't search '{report_name}' by {cond.said} ID, so I can't show only {cond.value}: the "
                      "list would hold every record.")
    if cond.operator == "MANY_DATES":
        return None, _MSG_ONE_DATE
    if cond.operator == "BAD_DATE":
        return None, f"I couldn't read the date '{cond.value}'. Please write it like 2025-12-01 or 1 Dec 2025."
    col = report_column(definition, cond)
    if col is None and cond.dated:
        has = [c.get("ui_header") or c["dto_accessor"] for c in date_columns(definition)]
        return None, ((f"'{report_name}' has no {cond.said}, so I haven't counted anything. It has {' and '.join(has)}: "
                       f"ask for that one instead.") if has else
                      (f"NETIQ can't filter '{report_name}' by date, so I can't show only the records "
                       f"{describe_date(cond)}. Ask again without the date and I'll show you the latest data."))
    if col is None:
        return None, (f"'{report_name}' has no column called '{cond.said}', so I haven't counted anything. "
                      f"Ask for the column names of {report_name} to see what it has.")
    field, header, dated = col["dto_accessor"], col.get("ui_header") or col["dto_accessor"], is_date(col)
    if cond.operator in ("AT_LEAST", "AT_MOST"):
        least = cond.operator == "AT_LEAST"
        number = int(cond.value) + (-1 if least else 1) if re.fullmatch(r"-?\d+", cond.value) else cond.value
        return None, (f"I can filter {header} only by 'more than' or 'less than', not by 'at {'least' if least else 'most'}'. "
                      f"For example, ask for {header} {'more' if least else 'less'} than {number}.")
    if (cond.operator in DATE_OPS or cond.dated) and not dated:
        return None, f"{header} in '{report_name}' is not a date, so I can't compare it with a date."
    if dated and cond.operator not in DATE_OPS | {"IS_EMPTY", "IS_NOT_EMPTY"} \
            and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", cond.value or ""):  # NETIQ fails (HTTP 500) on a word
        return None, (f"{header} is a date: please give a date, for example 'created after 1 Dec 2025' or "
                      "'created between 1 Nov 2025 and 30 Nov 2025'.")
    api = definition.get("api") or {}
    not_counted = f"so I haven't counted: the total would include every record, whatever its {header}."
    if dated and cond.operator in DATE_OPS | {"EQUALS"} and field in (api.get("date_filters") or {}):
        # the client checks NETIQ applied it (DateNotAppliedError), so it doesn't wait for the live check
        return {**as_filter(cond, field, header, True), "key": api["date_filters"][field]}, None
    f = as_filter(cond, field, header, dated)
    if field in (api.get("column_filters") or []) and api.get("column_filter") is True:
        return f, None
    if api.get("paged") is False or (definition.get("response_mapping") or {}).get("entry_columns"):  # ready-made numbers
        return None, f"NETIQ can't filter '{report_name}' by {header}, {not_counted}"
    f["key"] = netiq_column_key(definition, field)
    return {**f, "prove": True}, None  # the client proves on NETIQ itself that it filters by this column, or gives no count


# A modulation the question asks for ("1024QAM"): no NETIQ report filters by it
_MODULATION = re.compile(r"\b\d{2,4}\s*-?\s*qam\b|\bqpsk\b", re.IGNORECASE)
_LIST_DOWN = re.compile(r"\b(list|write|note|jot|put)\s+down\b", re.IGNORECASE)  # Indian English: "list down" = list


def _condition_not_applied(question: str, about: str) -> str | None:
    """A status ("locked", "inactive") or modulation in the question that the report can't apply, as the user said it.

    NETIQ's reports filter by circle, vendor, node type and column conditions only. Without this, "MW links with
    1024QAM" showed every MW link. A word the report itself is about ("degraded RSL links", "duplicate IP") is fine.
    """
    m = _MODULATION.search(question)
    if m and not _MODULATION.search(about):
        return m.group(0)
    for status in extract_entities_deterministic(_LIST_DOWN.sub(r"\1", question)).entities.statuses:
        word = status.lower()
        if not re.search(rf"\b{word}\b", about, re.IGNORECASE):
            return word
    return None


def _filter_refusal(report_id: str, name: str, ent: ExtractedEntities | None, question: str = "") -> str | None:
    """A node type, vendor, status or modulation this report can't narrow to: say so, rather than show every record.

    The node-type reports (eNodeB, gNodeB, BTS, SRAN, ghost) tell NETIQ their type themselves. A vendor is sent only
    to reports where NETIQ applies it (`api.vendor_filter`, written by scripts.verify_live_apis).
    """
    defn = load_report_definition(report_id) or {}
    api = defn.get("api") or {}
    idp = api.get("id_param")
    if idp and len(getattr(ent, idp["filter"], None) or []) != 1:  # a look-up needs exactly one ID
        kind = idp["filter"][:-1].replace("_", " ")
        return f"'{name}' looks up one {kind}. Please name it, for example '{name.split(' - ')[-1]} for {kind} XYZ123'."
    if ent is not None and ent.circles and api.get("circle_filter") is False:  # written by scripts.verify_live_apis
        return (f"NETIQ doesn't split '{name}' by circle, so I can't show only {circle_name(ent.circles[0])}'s "
                "records. Users who may see every circle can ask without a circle to see all of it.")
    said = None if report_id == "STITCHING_END_TO_END_SERVICE_REPORT" else (  # stitching: its own status filter
        _condition_not_applied(question, f"{name} {defn.get('description') or ''}"))
    if said:
        return (f"NETIQ can't filter '{name}' by '{said}' yet, so I can't show only those records. "
                f"Ask without '{said}' to see all of them.")
    if report_id.startswith("LEDGER_") and ent is not None and ent.technologies and set(ent.technologies) != {"MW", "UBR"}:
        if not api.get("technology_column"):
            return f"NETIQ keeps no technology for '{name}', so I can't show only {' and '.join(ent.technologies)}. Ask without it to see all of them."
        if len(ent.technologies) > 1:
            return f"I can filter '{name}' by one technology at a time. Please ask for one of: {', '.join(ent.technologies)}."
    if ent is None or not (ent.node_types or ent.vendors):
        return None
    if api.get("node_type"):
        wrong_node_type = bool(ent.node_types) and list(ent.node_types) != [api["node_type"]]
    else:  # "cells of eNodeBs" are 4G cells, "OLT ports" are FTTH ports: the node word only helped choose the report
        about = f"{name} {defn.get('description') or ''}"
        wrong_node_type = any(not re.search(rf"\b{_NODE_TYPE_SCOPE.get(nt, nt)}\b", about, re.IGNORECASE)
                              for nt in ent.node_types)
    if wrong_node_type:
        return (f"I can't pick out {' and '.join(ent.node_types)} in '{name}' yet. "
                "Please ask for one node type, for example 'Show eNodeB in BR'.")
    if len(ent.vendors) > 1 and report_id in (dashboard.RAN, dashboard.TXN):  # its tiles and percentages can't be added up
        return f"I can filter '{name}' by one vendor at a time. Please ask for one of: {', '.join(ent.vendors)}."
    if ent.vendors and api.get("vendor_filter") is not True:
        return (f"NETIQ can't filter '{name}' by vendor yet, so I can't show only {_and(list(ent.vendors))}. "
                "Ask without the vendor to see all of them.")
    return None


_ONE_VENDOR = rf"(?:{'|'.join(map(re.escape, _CANONICAL_VENDORS))})"
# "4G nodes without Nokia": the vendor is not the one to show
_VENDOR_LEFT_OUT = re.compile(rf"\b(?:except(?:\s+for)?|exclud\w+|other\s+than|apart\s+from|without|but\s+not|not(?:\s+(?:of|from|by|made\s+by))?)\s+"
                              rf"(?:the\s+)?(?:vendors?\s+)?{_ONE_VENDOR}\b|\b{_ONE_VENDOR}\s+(?:ko\s+ch?ho?d\w*|ke\s+(?:alaa?wa|siwa\w*|siva\w*))", re.IGNORECASE)
_LOOKUP_ID = re.compile(r"\b(?:of|for)\s+([A-Za-z0-9][A-Za-z0-9_-]*\d[A-Za-z0-9_-]*)\b", re.IGNORECASE)
_THANKS = re.compile(r"^\s*(?:thanks?|thank\s+you|thanks\s+a\s+lot|shukriya|dhanyavaa?d)\b[\s\w,.!]*$", re.IGNORECASE)


def _is_small_talk(text: str) -> bool:
    """A greeting, a thank-you or "what can you do", by the rules' own test (the model may call any short reply that)."""
    rest = _GREETING_PREFIX_RE.sub("", text).strip()
    return not rest or bool(_HELP_ONLY_RE.match(rest)) or bool(_THANKS.match(text))


_OP_WORDS = {
    RequestedOperation.COUNT: "counts across several reports", RequestedOperation.GROUP_BY: "this grouping",
    RequestedOperation.COMPARE: "comparisons", RequestedOperation.TOP_N: "this ranking",
    RequestedOperation.TREND: "trends over time", RequestedOperation.SUMMARY: "summaries",
    RequestedOperation.DUPLICATE_ANALYSIS: "duplicate checks",
}


def _shown_rows(page: object, size: object, rows: int) -> str:
    """Which rows a reply shows: "the first 50" on page 1, "records 101 to 150" on page 3 (pages count from 0)."""
    first = page * size if isinstance(page, int) and isinstance(size, int) else 0
    return f"the first {rows}" if not first else f"records {first + 1:,} to {first + rows:,}"


def _not_built_yet(ops: set) -> str:
    """What the chatbot can't do yet, in words: "grouping and trends over time"; no operation = a filter it can't apply."""
    words = sorted(_OP_WORDS.get(o, "that kind of filtering") for o in ops) or ["that kind of filtering"]
    return " and ".join(dict.fromkeys(words))


# Checks worked out across records that no NETIQ report gives (the NETIQ team's stitching questionnaire, 17 Dec).
# A report found by one word in them ("hop", "node") would show its whole list as if it were the answer.
_CALCULATIONS = (
    (r"\bcan\s+be\s+upgraded\b|\bupgrade\s+eligib", "upgrade checks"),
    (r"\bfree\s+(?:slots?|ports?)\b|\b(?:slots?|ports?)\s+(?:are|is)\s+free\b", "free slot and port checks"),
    (r"\b(?:same|adjacent)\s+channel|\bkm\s+radius\b|\bwithin\s+\d+(?:\.\d+)?\s*km\b", "nearby channel checks"),
    (r"\bhigh\s*-?\s*low\s+violat", "high-low frequency checks"),
    (r"\balternate\s+path|\bmapped\s+path|\bwithout\s+leaving\b", "path checks"),
    (r"\band\s+which\s+(?:do|does|are|is|have|has)\s*(?:not|n't)\b|\band\s+which\s+don'?t\b", "'with and without' lists"),
    (r"[+-]\s*\d+(?:\.\d+)?\s*dbm\b", "RSL change checks"),
    (r"\b(?:worsen|deteriorat|degrading|improving|getting\s+(?:worse|better))", "trends over time"),
    (r"\bincomplete\s+(?:\w+\s+)?records?\b", "incomplete record checks"),
    (r"\bband\s+\d{3,5}\b|\b\d{3,5}\s*mhz\s+band\b", "filtering by band"),
)


def _calculation_asked(question: str) -> str | None:
    """The checks a question asks for that no NETIQ report gives, in words ("upgrade checks"), else None."""
    words = [w for pat, w in _CALCULATIONS if re.search(pat, question, re.IGNORECASE)]
    return " and ".join(words) or None


def _lookup_filter(candidates: list[str]) -> str | None:
    """The ID filter ("site_ids") of the one report picked, when that report looks a record up by that ID."""
    if len(candidates) != 1:
        return None
    try:
        return (((load_report_definition(candidates[0]) or {}).get("api") or {}).get("id_param") or {}).get("filter")
    except Exception:  # noqa: BLE001 - no definition: not a look-up
        return None


_COLUMN_PICK = re.compile(r"\b(?:only|just)\s+(?:the\s+)?(.+?)\s+(?:columns?\s+)?(?:of|for|from)\s+", re.IGNORECASE)


def _picked_columns(question: str, report_id: str) -> list[str]:
    """The columns a question asks for ("only node id and node name of ghost nodes"), when each one is the report's;
    otherwise none ("only Nokia nodes of Bihar" is a filter, not columns)."""
    m = _COLUMN_PICK.search(question)
    names = [re.sub(r"^the\s+", "", n, flags=re.IGNORECASE)
             for n in re.split(r"\s*(?:,|&|\band\b)\s*", m[1], flags=re.IGNORECASE) if n] if m else []
    try:
        return column_keys(report_id, names) if names else []
    except UnknownColumnError:
        return []


# A node type in a question about the RAN site report: "total number of eNodeB in RAN site report", "where node type is BTS"
_NODE_TYPE_SAID = re.compile(r"(?:\b(?:where|with|whose|having|for|of)\s+)?(?:(?:the\s+)?\bnode\s*type\s+(?:(?:is|=|as|of|equal\s+to)\s+)?)?"
                             r"\b(?:enodeb|gnodeb|bts|sran(?:bs)?)s?\b(?:\s+(?:nodes?|sites?)\b)?(?!\s+(?:reports?|inventory)\b)", re.IGNORECASE)
# "eNodeB count of RAN site report": the site report is named, so it is counted there ("and RAN site report" is a second report)
_IN_SITE_REPORT = re.compile(r"^(?=.*\bnode\s*type\b)(?=.*\breport\b)|(?<!\band\s)(?<!&\s)(?<!,\s)\bran\s+site\s+(?:inventory\b|report\b)",
                             re.IGNORECASE)
# "count of empty records in the RAN site report": NETIQ filters empty values by column, so the column must be named
_EMPTY_RECORDS = re.compile(r"\b(?:empty|blank|null)\s+(?:records?|rows?|values?|entries|data|fields?|cells?|columns?)\b", re.IGNORECASE)
_NODE_TYPE_REPORTS = {"ENODEB": "RAN_ENODEB", "GNODEB": "RAN_GNODEB", "BTS": "RAN_BTS", "SRANBS": "RAN_SRAN", "GHOST": "RAN_GHOST_NODE"}


def _by_node_type(query: str, conds: list[ColumnCondition]) -> tuple[str, list[ColumnCondition], str | None]:
    """A node type as a condition on the Node Type column, in NETIQ's spelling ("ENODEB"): (the question without it, the
    conditions, the report). NETIQ has a report for each RAN node type, so that one answers for "eNodeB in the RAN node report"."""
    at = next((i for i, c in enumerate(conds) if c.said == "node type" and c.operator == "EQUALS"), None)
    if at is None and asks_ledger(query) and (m := _LEDGER_NODE_TYPE.search(query)):  # "decommissioned eNodeBs": the node list
        rest = f"{query[:m.start()]}RAN nodes{query[m.end():]}"
        if default_report_selector.select_report(rest).report_id == "LEDGER_RAN_NODES":
            query, at, conds = rest, len(conds), [*conds, ColumnCondition("node type", "EQUALS", m[0], m.start(), m.end())]
    if at is None:
        m = _NODE_TYPE_SAID.search(query) if _IN_SITE_REPORT.search(query) else None
        rest = " ".join((query[:m.start()] + query[m.end():]).split()) if m else ""
        if not m or default_report_selector.select_report(rest).report_id != "RAN_SITE_INVENTORY":
            return query, conds, None
        query, at, conds = rest, len(conds), [*conds, ColumnCondition("node type", "EQUALS", m[0], m.start(), m.end())]
    types = extract_entities_deterministic(conds[at].value).entities.node_types
    if len(types) != 1:
        return query, conds, None
    if types[0] in _NODE_TYPE_REPORTS and default_report_selector.select_report(query).report_id == "RAN_NODE_INVENTORY":
        return query, conds[:at] + conds[at + 1:], _NODE_TYPE_REPORTS[types[0]]
    return query, [*conds[:at], replace(conds[at], value=types[0]), *conds[at + 1:]], None


_COLUMN_WORDS = re.compile(r"\b(?:columns?|fields?|headers?|headings?|names?|kaun\w*|kya)\b", re.IGNORECASE)


def _asks_column_names(question: str) -> bool:
    """"column names of X"; not "column wise count of X" or "only the columns A and B of X"."""
    return bool(_ASKS_COLUMN_NAMES.search(question)) and not (
        _COLUMN_COUNT_REQUEST.search(question) or _COLUMN_PICK.search(question))


def _column_headers(report_id: str, keys: list[str]) -> str:
    """"Node ID, Node Name": the headers NETIQ shows for the picked columns."""
    shown = {k: c["ui_header"] for c in load_report_definition(report_id).get("columns") or []
             for k in (c.get("ui_column_id"), c.get("dto_accessor")) if k and c.get("ui_header")}
    return ", ".join(shown.get(k) or _humanize_label(k) for k in keys)


# A Txn report's name with the one Txn type asked (NETIQ's Type switch ALL / MW / UBR): "MW / UBR - Port Inventory"
# becomes "Txn → UBR - Port Inventory", "MW - Txn Dashboard" becomes "Txn → UBR - Dashboard"
_TXN_NAME = re.compile(r"^(?:MW / UBR|MW|UBR) - (?:Txn |TXN )?")


def _txn_title(report_name: str, filters: dict[str, Any]) -> str:
    """The report's name in an answer: a Txn report asked for MW or UBR only says that type."""
    kind = filters.get("technology")
    if isinstance(kind, str) and kind.upper() in ("MW", "UBR") and _TXN_NAME.match(report_name):
        return _TXN_NAME.sub(f"Txn → {kind.upper()} - ", report_name)
    return report_name


def _only(filters: dict[str, Any], column_filters: list[dict[str, Any]]) -> str:
    """The filters of an answer in words: " (only Nokia) where Created Date is on 20 Oct 2026"."""
    vendors = filters.get("vendor") or []
    only = f" (only {_and([vendors] if isinstance(vendors, str) else vendors)})" if vendors else ""
    lo, hi = filters.get("minConfidenceScore"), filters.get("maxConfidenceScore")
    if lo is not None or hi is not None:
        only += " with Confidence " + (f"{hi} or less" if lo is None else f"{lo} or more" if hi is None else f"{lo} to {hi}")
    if filters.get("planeType") in stitching_page.PLANE_NAMES:
        only += f" ({stitching_page.PLANE_NAMES[filters['planeType']]})"
    if isinstance(filters.get("site_ids"), str):
        kind = "service " if filters["site_ids"][:1].upper() == "S" and filters["site_ids"][1:].isdigit() else "site "  # NETIQ's search takes both
        only += f" for {kind}{filters['site_ids']}"
    if filters.get("drillType"):
        only += f" with {filters['drillType']}"
    if filters.get("stitchingStatus"):
        only += f" where Status is {str(filters['stitchingStatus']).title()}"
    return only + (" where " + " and ".join(describe(f) for f in column_filters) if column_filters else "")


def _every_circle(permitted_circles: list[str], roles: list[str]) -> list[str]:
    """Every circle this user may see."""
    every = "*" in permitted_circles or bool({"admin", "superuser"} & {r.lower() for r in roles})
    return sorted(CANONICAL_GEOGRAPHIC_CIRCLES if every else set(permitted_circles) & set(CANONICAL_GEOGRAPHIC_CIRCLES))


def _names(circles: list[str]) -> str:
    """"Bihar", "Haryana and Punjab", "Assam, Bihar and Delhi"."""
    names = [circle_name(c) for c in circles]
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def _where(circle: str | None, permitted_circles: list[str], asked: list[str] | tuple[str, ...] = (),
           failed: list[str] | tuple[str, ...] = ()) -> str:
    """" in Bihar"; " in Haryana and Punjab" for the circles a question names; " in your circles (Bihar, Delhi)" for
    a user with several who named none; "" for PAN India. A circle NETIQ didn't answer for is left out."""
    joined = [c for c in joined_circles(circle, permitted_circles, asked) if c not in failed]
    return (f" in {circle_name(circle)}" if circle else
            f" in {_names(joined)}" if len(asked) > 1 or failed else
            f" in your circles ({', '.join(circle_name(c) for c in joined)})" if joined else "")


def _missing(failed: list[str]) -> str:
    """Said with every total that has a circle missing, so it never looks complete."""
    return (f" NETIQ didn't answer for {_names(failed)}, so {'its' if len(failed) == 1 else 'their'} records are not in "
            f"this answer. Please ask for {_names(failed)} again in a few minutes.") if failed else ""


def _asks_another_report(query: str, last_report_id: str | None, last_circle: str | None) -> bool:
    """"show only node id of ghost nodes in Assam" after MW nodes in Maharashtra names its own report or circle: a new
    question, not a filter on the rows on screen (22 Dec server)."""
    if any(c != last_circle for c in circles_in_text(query)):
        return True
    sel = default_report_selector.select_report(query)
    return sel.status == "MATCH" and sel.report_id != last_report_id


def _requery_report(last_report_id: str | None, intent_res: IntentResult, query: str) -> str | None:
    """A follow-up NETIQ can answer for every record, not only the rows on screen: the report to ask again."""
    if default_report_selector.only_names_report(query):  # "show only Nokia ghost nodes" after cabinets: ghost nodes
        return default_report_selector.select_report(query).report_id
    said, ent = intent_res.followup_context.overridden_fields, intent_res.entities
    if "technologies" in said and len(ent.technologies) == 1:  # "just 5G" after 4G cells: the 5G cell report
        family = next((f for f in _TECHNOLOGY_REPORTS if last_report_id in f.values()), {})
        if ent.technologies[0] in family:
            return family[ent.technologies[0]]
    if "vendors" in said and len(ent.vendors) == 1 and last_report_id \
            and ((load_report_definition(last_report_id) or {}).get("api") or {}).get("vendor_filter") is True:
        return last_report_id  # NETIQ applies the vendor filter itself
    if "circles" in said and len(ent.circles) == 1 and last_report_id:
        return last_report_id  # "only Bihar": NETIQ filters by circle itself, so ask it again
    return None


def _no_data_notes(query: str) -> list[str]:
    """Notes for business words NETIQ holds no data for, when the answer still comes from a report (traffic carrying)."""
    return [f"NETIQ has no data for '{r.word}', so this answer can't take it into account."
            for r in load_business_rules().business_rules
            if r.fetch_status == "no_data_in_netiq" and not _refuses(r) and r.matches(query)]


def _is_vague(query: str) -> bool:
    toks = re.findall(r"[a-z]+", query.lower())
    return bool(toks) and len(toks) <= 5 and all(t in _VAGUE_TOKENS for t in toks)



_NO_SQL_FALLBACK = {ErrorCode.SECURITY_VIOLATION, ErrorCode.INVALID_QUERY}  # a blocked call, or a question we asked


def _wants_sql_fallback(reply: ChatResponse, query: str) -> bool:
    """A data question no NETIQ report could answer, or the report call failed: the SQL Agent may try (switch on).

    Deliberate answers stay: business-rule refusals, blocked calls, questions we asked, knowledge answers.
    """
    if not settings.live_sql_execution_enabled or reply.intent != "REPORT":
        return False
    if reply.status == "ERROR":
        return not any(e.code in _NO_SQL_FALLBACK for e in reply.errors)
    if reply.status != "NO_MATCH" or _rule_refusal(query):
        return False
    # "31 Feb", two dates, or a date with no report named: the user must say which, the SQL Agent would only guess
    conds = find_conditions(query, all_column_names(), all_date_names())
    return not any(c.operator in ("BAD_DATE", "MANY_DATES") or c.dated and _names_no_report(without(query, conds))
                   for c in conds)


class ChatService:
    """Orchestrates chat queries into standardized, verified ChatResponse payloads."""

    def __init__(
        self,
        retrieval_service: ReportRetrievalService | None = None,
        intent_service: IntentUnderstandingService | None = None,
        enable_hybrid_nlu: bool | None = None,
    ) -> None:
        self.retrieval = retrieval_service or ReportRetrievalService()
        self.aggregator = ReportAggregator(self.retrieval)
        self.auth_service = AuthorizationService()
        self.intent_service = intent_service or IntentUnderstandingService()
        self.enable_hybrid_nlu = settings.enable_hybrid_nlu if enable_hybrid_nlu is None else enable_hybrid_nlu
        # Non-privileged per-(username, session_id) bounded NLU context store: (monotonic_ts, hint)
        self._nlu_contexts: dict[tuple[str, str], tuple[float, ConversationContextHint]] = {}
        self._nlu_context_max_entries: int = 200

    def _get_report_meta(self, report_id: str) -> dict[str, Any]:
        try:
            catalog = load_catalog_config()
            for r in catalog.get("reports", []):
                if r.get("id") == report_id:
                    return r
        except Exception:
            pass
        return {}

    def _selector_reply(
        self, request: ChatRequest, session_id: str, t0: float, status: str, answer: str, report_id: str | None = None,
        filters: dict[str, Any] | None = None,
    ) -> ChatResponse:
        """A report question answered without fetching data: no report fits, several fit, or it can't be fetched yet."""
        return ChatResponse(
            request_id=request.request_id,
            session_id=session_id,
            status=status,
            intent="REPORT",
            agent="REPORT_SELECTOR",
            answer=answer,
            report_id=report_id,
            applied_filters=filters or {},
            mode=settings.netiq_api_mode.value,
            execution_time_ms=int((time.perf_counter() - t0) * 1000),
        )

    def _checked_plan(
        self, intent: PlanIntent, circle: str | None, steps: list[ExecutionStep], user: UserContext,
        permitted_circles: list[str], roles: list[str],
    ) -> ExecutionPlan:
        """Check the plan before any call, with the circles and roles this request was authorized with."""
        plan = ExecutionPlan(plan_id=str(uuid.uuid4()), intent=intent.value, circle=circle, steps=steps)
        checker = user.model_copy(update={"permitted_circles": permitted_circles, "roles": roles})
        return default_orchestration_planner.validate_plan(plan, checker)

    def _remember_question_asked(self, username: str, session_id: str, question: str, asked: str) -> None:
        """We asked which report: let the intent step read the next short reply ("4G") as the answer to `question`."""
        saved = self._nlu_contexts.get((username, session_id)) or (
            time.monotonic(), ConversationContextHint(previous_intent=IntentCategory.REPORT, context_fresh=True))
        self._nlu_contexts[(username, session_id)] = (saved[0], saved[1].model_copy(
            update={"pending_clarification_question": asked, "pending_original_question": question}))

    def _ask_did_you_mean(self, request: ChatRequest, user: UserContext, session_id: str, t0: float, question: str,
                          guess: tuple[str, list[str]], intent_res: IntentResult | None) -> ChatResponse:
        """'The word "enob" is new to me. Did you mean 'RAN - eNodeB'?' The next reply ("yes", "the second") answers it."""
        word, ids = guess
        names = [f"'{self._get_report_meta(i).get('name') or i}'" for i in ids]
        options = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"
        reply = self._selector_reply(request, session_id, t0, "AMBIGUOUS",
                                     f'The word "{word}" is new to me. Did you mean {options}?')
        key = (user.username, session_id)
        saved = self._nlu_contexts.get(key)
        hint = saved[1] if saved else ConversationContextHint(
            previous_operations=list(intent_res.operations) if intent_res else [],
            previous_entities=intent_res.entities if intent_res else None)
        self._nlu_contexts[key] = (time.monotonic(), hint.model_copy(update={
            "previous_intent": IntentCategory.REPORT, "context_fresh": True,
            "pending_clarification_question": reply.answer, "pending_original_question": question}))
        default_result_store.update_session(session_id=session_id, owner_username=user.username,
                                            user_question=request.query, assistant_answer=reply.answer)
        return reply

    def _stitching_asked(self, query: str, conds: list[ColumnCondition], shown: str | None,
                         state: Any) -> tuple[stitching_page.Ask | None, list[str]]:
        """The number of NETIQ's Stitching page a question asks (also "and partial?" after one), and its circles."""
        own = re.compile(r"(?:stitching\s+)?(?:status|plane(?:\s+type)?|tech(?:nology)?|confidence(?:\s+scores?)?|data)", re.I)
        if find_ids(query) or any(not c.dated and not own.fullmatch(c.said.strip()) for c in conds):
            return None, []  # one ID, or a column of the report: "where gateway IP is 10.1.1.1"
        ask, named = stitching_page.asked(query), _extract_circles_from_text(query)
        if ask is None and shown and (state.last_report_id in stitching_page.PAGE or state.last_report_id == stitching_page.REPORT
                                      and _ASKS_HOW_MANY.search(query) and stitching_page.narrowed(query, state.last_report_id)) and (_names_no_report(query) or stitching_page.stays_on_page(
                _without_circles(query, named), state.last_report_id)):
            before = [m["content"] for m in reversed(state.messages) if m["role"] == "user"]
            ask = stitching_page.next_ask(query, before, state.last_report_id, state.last_filters)
            if ask and not named and ask.report_id != stitching_page.CIRCLES:  # the same circle, unless another is named
                kept = state.last_filters
                named = [kept["circle"]] if kept.get("circle") else list(kept.get("circles") or [])
        return ask, named

    def _count_reply(self, request: ChatRequest, user: UserContext, session_id: str, last_result_id: str,
                     permitted_circles: list[str], t0: float) -> ChatResponse:
        """'How many are there?' after a report answer: the total NETIQ gave for it. No new NETIQ call."""
        try:
            prev = default_result_store.get_result(result_id=last_result_id, username=user.username,
                                                   is_admin=user.is_admin, permitted_circles=permitted_circles)
        except (ResultNotFoundError, ResultAccessDeniedError) as err:
            raise PermissionError(str(err)) from err
        name = prev.report_name or "The last answer"
        circle = f" in {circle_name(prev.circle)}" if prev.circle else ""
        vendor = (prev.applied_filters or {}).get("vendor")
        circle += f" (only {vendor})" if isinstance(vendor, str) else ""
        term = (prev.applied_filters or {}).get("followup_filter")
        circle += f" ({term})" if term else ""
        status = (prev.applied_filters or {}).get("stitchingStatus")
        circle += f" where Status is {str(status).title()}" if status else ""
        where = [describe(f) for f in (prev.applied_filters or {}).get("columns") or []]
        circle += f" where {' and '.join(where)}" if where else ""
        total = (prev.applied_filters or {}).get("group_total", prev.total_records)  # a count by vendor: every record
        if total is not None:
            answer = f"{name}{circle} has {total:,} records in all."
        else:
            total, answer = len(prev.rows), f"{name}{circle} shows {len(prev.rows):,} records."
        answer += stitching_page.HOPS_NOTE if prev.report_id == "STITCHING_END_TO_END_SERVICE_REPORT" else ""
        answer += _missing((prev.applied_filters or {}).get("missing_circles") or [])
        default_result_store.update_session(session_id=session_id, owner_username=user.username,
                                            user_question=request.query, assistant_answer=answer,
                                            result_id=prev.result_id, filters=prev.applied_filters)
        return ChatResponse(
            request_id=request.request_id, session_id=session_id, result_id=prev.result_id,
            status="SUCCESS", intent="REPORT", agent="REPORT_AGENT", answer=answer,
            metrics=[MetricCard(label="Total Records", value=total)], sources=prev.sources,
            mode=prev.mode, report_id=prev.report_id, applied_filters=prev.applied_filters,
            execution_time_ms=int((time.perf_counter() - t0) * 1000),
        )

    def _explain_reply(self, request: ChatRequest, user: UserContext, session_id: str, last_result_id: str,
                       permitted_circles: list[str], t0: float) -> ChatResponse:
        """'Explain that' after a report answer: which report it is, what it holds, its filters and totals. No new call."""
        try:
            prev = default_result_store.get_result(result_id=last_result_id, username=user.username,
                                                   is_admin=user.is_admin, permitted_circles=permitted_circles)
        except (ResultNotFoundError, ResultAccessDeniedError) as err:
            raise PermissionError(str(err)) from err
        about = (load_report_definition(prev.report_id) or {}).get("description") if prev.report_id else None
        report = f"NETIQ's '{prev.report_name}' report" if prev.report_name else "NETIQ"
        parts = [f"This answer comes from {report}" + (f" for circle {prev.circle}." if prev.circle else ".")]
        if about:
            parts.append(f"The report holds: {about}")
        labels = {"followup_filter": "filtered to", "missing_circles": "no answer from NETIQ for", "group_total": "records counted",
                  "dashboard_figures": "figures asked for:"}
        shown = [" and ".join(describe(f) for f in v) if k == "columns" else f"{labels.get(k, k)} {v}"
                 for k, v in prev.applied_filters.items() if k != "circle" and v]
        if shown:
            parts.append(f"Filters: {', '.join(shown)}.")
        if prev.total_records is not None and prev.total_records > len(prev.rows):
            parts.append(f"NETIQ has {prev.total_records:,} records for it; the table shows the first {len(prev.rows)}.")
        else:
            parts.append(f"It has {len(prev.rows):,} records.")
        if prev.data_as_of:
            parts.append(f"Data date: {prev.data_as_of}.")
        if prev.mode == "MOCK":
            parts.append("These are stand-in (MOCK) numbers, not live NETIQ data.")
        answer = " ".join(parts)
        default_result_store.update_session(session_id=session_id, owner_username=user.username,
                                            user_question=request.query, assistant_answer=answer,
                                            result_id=prev.result_id, filters=prev.applied_filters)
        return ChatResponse(
            request_id=request.request_id, session_id=session_id, result_id=prev.result_id,
            status="SUCCESS", intent="REPORT", agent="REPORT_AGENT", answer=answer, sources=prev.sources,
            mode=prev.mode, report_id=prev.report_id, applied_filters=prev.applied_filters,
            execution_time_ms=int((time.perf_counter() - t0) * 1000),
        )

    def _picked_report(self, prior_ctx: Any, answer: str) -> str | None:
        """The answer to "Which one do you mean?" names one of the reports we offered: use it, don't guess again."""
        name = offered_report_named(answer, prior_ctx.pending_clarification_question)
        catalog = default_report_selector.get_catalog() if name else {}
        return next((rid for rid, rep in catalog.items() if rep.get("name") == name), None)

    def _no_single_report(self, request: ChatRequest, session_id: str, t0: float, sel: Any) -> ChatResponse:
        """No report fits (NO_MATCH), or several fit equally (AMBIGUOUS: ask which one)."""
        if sel.domain_choice:
            first, second = (f"'{self._get_report_meta(c).get('name') or c}'" for c in sel.candidate_ids)
            return self._selector_reply(request, session_id, t0, "AMBIGUOUS",
                                        f"Do you want {first}, {second}, or both? For Txn, you can also say MW or UBR.")
        if sel.status == "AMBIGUOUS" and sel.candidate_ids:
            names = ", ".join(f"'{self._get_report_meta(c).get('name') or c}'" for c in sel.candidate_ids)
            return self._selector_reply(request, session_id, t0, "AMBIGUOUS",
                                        f"This question fits more than one NETIQ report: {names}. Which one do you mean?")
        return self._selector_reply(request, session_id, t0, "NO_MATCH", _no_report(request.query))

    def _unavailable_reply(
        self, request: ChatRequest, session_id: str, t0: float, report_id: str, rep_meta: dict[str, Any],
        circle: str | None = None,
    ) -> ChatResponse | None:
        """A plain 'not available yet' answer when the assistant can't fetch this report, else None."""
        reason = _unavailable_reason(report_id, rep_meta)
        if not reason:
            return None
        return self._selector_reply(request, session_id, t0, "NO_MATCH",
                                    f"I can't get '{rep_meta.get('name') or report_id}' yet: {reason}. "
                                    f"{_name_the_data(request.query)}".rstrip(), report_id=report_id,
                                    filters={"circle": circle} if circle else None)

    def _report_error(
        self, err: Exception, request: ChatRequest, session_id: str, report_id: str, report_name: str,
        t0: float, intent: str = "REPORT", agent: str = "REPORT_AGENT", column_filters: list[dict[str, Any]] = (),
    ) -> ChatResponse:
        """A failed report call as a plain ERROR answer (see _REPORT_ERRORS); a date or ID NETIQ didn't apply is a
        refusal, never a count."""
        if isinstance(err, (DateNotAppliedError, SearchNotAppliedError, ColumnNotAppliedError)):
            log.warning("condition_not_applied", extra={"report_id": report_id, "error_type": type(err).__name__,
                                                        "request_id": request.request_id})
            when = " and ".join(describe(f) for f in column_filters if f.get("date"))
            return self._selector_reply(
                request, session_id, t0, "NO_MATCH",
                (f"NETIQ didn't apply the date to '{report_name}': it sent records of other dates too. So I haven't given a "
                 f"count for {when}. Please use the date filter on the NETIQ screen for this report.")
                if isinstance(err, DateNotAppliedError) else
                (f"NETIQ can't filter '{report_name}' by {_and([f['header'] for f in column_filters if f.get('prove')])}: it sent "
                 "every record, so I haven't given a count. Please try another column.")
                if isinstance(err, ColumnNotAppliedError) else
                f"NETIQ didn't apply the search to '{report_name}': it sent every record, so I haven't given a count.",
                report_id=report_id)
        code, text = next((c, t) for cls, c, t in _REPORT_ERRORS if isinstance(err, cls))
        message = text.format(name=report_name)
        log.warning("report_call_failed", extra={"report_id": report_id, "error_type": type(err).__name__,
                                                 "request_id": request.request_id})
        if code is ErrorCode.SECURITY_VIOLATION:
            audit_log.warning("report_call_blocked", extra={"report_id": report_id, "request_id": request.request_id})
        return ChatResponse(
            request_id=request.request_id,
            session_id=session_id,
            status="ERROR",
            intent=intent,
            agent=agent,
            answer=f"{message} Reference: {request.request_id}.",
            report_id=report_id,
            errors=[StandardError(code=code, message=message, details={"report_id": report_id})],
            mode=settings.netiq_api_mode.value,
            execution_time_ms=int((time.perf_counter() - t0) * 1000),
        )

    # ------------------------------------------------------------------
    # Step 0: deterministic policy and scope guardrails
    # ------------------------------------------------------------------
    def _handle_guardrails(
        self,
        request: ChatRequest,
        user: UserContext,
        session_id: str,
        session_state: Any,
        t0: float,
    ) -> ChatResponse | None:
        query = request.query.strip()
        q_lower = query.lower()

        def _respond(
            status: str,
            answer: str,
            agent: str,
            sources: list[SourceReference] | None = None,
            warnings: list[str] | None = None,
            limitations: list[str] | None = None,
        ) -> ChatResponse:
            default_result_store.update_session(
                session_id=session_id,
                owner_username=user.username,
                user_question=request.query,
                assistant_answer=answer,
            )
            return ChatResponse(
                request_id=request.request_id,
                session_id=session_id,
                status=status,
                intent="KNOWLEDGE",
                agent=agent,
                answer=answer,
                sources=sources or [],
                warnings=warnings or [],
                limitations=limitations or [],
                mode=settings.netiq_api_mode.value,
                execution_time_ms=int((time.perf_counter() - t0) * 1000),
            )

        # A. Policy guards: prompt-injection, other users' data, change requests, off-topic
        guard = _guard_reply(query)
        if guard:
            status, answer, agent, _rt = guard
            return _respond(status, answer, agent)

        # A2. Bare follow-ups with no previous result to refer to -> ask for context
        if not session_state.last_result_id and _RE_NEEDS_CONTEXT.search(query) \
                and not default_report_selector.only_names_report(query):
            return _respond("AMBIGUOUS", _MSG_NEEDS_CONTEXT, "CLARIFY_AGENT")

        # Scope-limit answers (data NETIQ does not hold) for question-form queries
        scope = _scope_reply(query)
        if scope:
            status, answer, agent, _rt = scope
            return _respond(status, answer, agent)

        # D. Too vague to route: ask one short clarifying question
        if _is_vague(query) and not session_state.last_result_id:
            return _respond("AMBIGUOUS", _MSG_AMBIGUOUS, "CLARIFY_AGENT")

        return None

    async def process_chat(self, request: ChatRequest, user: UserContext) -> ChatResponse:
        """API first. A data question no NETIQ report could answer goes to the SQL Agent (read-only database)."""
        with sql_log.of_question(request.query, user.username):
            return await self._answer(request, user)

    async def _answer(self, request: ChatRequest, user: UserContext) -> ChatResponse:
        request = request.model_copy(update={"session_id": request.session_id or f"session-{uuid.uuid4().hex[:10]}"})
        refined = await self._refine_reply(request, user)  # "only Nokia", "hide vendor": cut the answer shown
        if refined is not None:
            return refined
        split = result_filter.split_question(request.query)
        if split:  # "ghost nodes in Bihar sorted by node name": fetch the data, then cut it
            reply = await self._process_chat_api_first(request.model_copy(update={"query": split[0]}), user)
            if reply.result_id and reply.table and reply.status == "SUCCESS":
                cut = await self._refine_reply(request.model_copy(update={"query": split[1]}), user, asked=request.query)
                if cut is not None:
                    return cut
        # "MW" after "RAN or MW?", "and Kerala?": the rest was asked earlier. The SQL Agent reads only these words, so it
        # would answer without that circle, vendor or condition. The chat route sends history for a follow-up only.
        saved = self._nlu_contexts.get((user.username, request.session_id))
        continues = bool(request.history or saved and saved[1].pending_original_question)
        try:
            reply = await self._process_chat_api_first(request, user)
            if continues or not _wants_sql_fallback(reply, request.query):
                return reply
            return await self._sql_fallback(request, user, reply) or reply
        finally:
            req_intents = getattr(self, "_last_request_intents", None)
            if req_intents is not None:
                req_intents.pop(request.request_id, None)

    async def _sql_fallback(self, request: ChatRequest, user: UserContext, api_reply: ChatResponse | None = None,
                            circle: str | None = None) -> ChatResponse | None:
        """The SQL Agent's rows (Oracle, read-only, the user's circles), or None to keep the API-first reply.

        No `api_reply`: no report was tried (stitching errors and paths). The rules read those, so the reading model isn't asked.
        """
        t0 = time.perf_counter()
        normalized_q = normalize_query(request.query)
        req_intents = getattr(self, "_last_request_intents", None)
        cached = req_intents.pop(request.request_id, None) if req_intents is not None else None
        if cached is not None and cached[0] == normalized_q and cached[1].extraction_status != ExtractionStatus.FAILED:
            intent_res = cached[1]
        elif api_reply is None:
            intent_res = None
        else:
            intent_res = await self.intent_service.understand(normalized_q, correlation_id=request.request_id)
        res = await default_sql_agent.run(
            normalized_q, user_context=user,
            request_context={"request_id": request.request_id},
            intent_result=None if intent_res is None or intent_res.extraction_status == ExtractionStatus.FAILED else intent_res,
            explicit_circle=circle)
        log.info("sql_fallback", extra={"request_id": request.request_id, "generation_status": res.status.value,
                                        "execution_status": res.execution_status})
        if res.execution_status != "EXECUTED":
            return None
        rows = [dict(zip(res.columns, r)) for r in res.rows]
        answer = res.answer
        session_id = api_reply.session_id if api_reply else request.session_id
        default_result_store.update_session(session_id=session_id, owner_username=user.username,
                                            user_question=request.query, assistant_answer=answer)
        return ChatResponse(
            request_id=request.request_id, session_id=session_id, status="SUCCESS" if rows else "EMPTY",
            intent="SQL", agent="SQL_AGENT", answer=answer, structured_data=rows,
            table=TablePayload(columns=_build_columns(rows), rows=rows, pagination=ReportPagination(
                page=0, size=len(rows), returnedRecords=len(rows), totalRecords=None if res.truncated else len(rows),
                hasNext=False)) if rows else None,
            limitations=["This answer doesn't come from a standard NETIQ report. Excel export isn't available for it yet."],
            mode=settings.netiq_api_mode.value,
            execution_time_ms=(api_reply and api_reply.execution_time_ms or 0) + int((time.perf_counter() - t0) * 1000),
        )

    def _only_the_values(self, counted: ChatResponse, values: str, request: ChatRequest, user: UserContext, named: list[str],
                         chosen: str | None, before: dict[str, Any], t0: float) -> ChatResponse:
        """The names of the circles, vendors or node types in a count, without the count (distinct_values.say). The chat's
        memory stays as it was `before`: "next page" or "only Bihar" would show the count."""
        if counted.status not in ("SUCCESS", "EMPTY"):  # NETIQ didn't answer
            return counted
        found = [str(v).strip() for v, n, *_ in (row.values() for row in counted.table.rows) if n] if counted.table else []
        names = {v.casefold(): circle_name(v) if values == "CIRCLE" else v for v in reversed(found) if v not in (BLANK, OTHER)}
        failed = counted.applied_filters.get("missing_circles") or []
        if values == "CIRCLE":
            where = " in your selection" if chosen else "" if "*" in user.permitted_circles else " you may see"
        else:
            where = _where(chosen or (named[0] if len(named) == 1 else None), user.permitted_circles, named, failed)
        answer = distinct_values.say(values, sorted(names.values(), key=str.casefold), request.query, where) + _missing(failed)
        if OTHER in found:
            answer += f" There are other {distinct_values.NOUNS[values]}s too, which I can't name here."
        vars(default_result_store.get_or_create_session(counted.session_id, user.username)).update(before)
        default_result_store.update_session(session_id=counted.session_id, owner_username=user.username,
                                            user_question=request.query, assistant_answer=answer)
        return self._selector_reply(request, counted.session_id, t0, "SUCCESS" if names else "EMPTY", answer).model_copy(
            update={"intent": counted.intent, "agent": counted.agent})

    async def _process_chat_api_first(self, request: ChatRequest, user: UserContext, counting: bool = False) -> ChatResponse:
        """Process a user chat request and return a standardized ChatResponse. `counting`: the question of
        `distinct_values.for_reports`, which a NETIQ report answers."""
        t0 = time.perf_counter()
        session_id = request.session_id or f"session-{uuid.uuid4().hex[:10]}"
        # Slang, short forms and typos become plain words for every step below
        said = in_report_words(normalize_query(request.query))
        request = request.model_copy(update={"query": dashboard.in_netiqs_words(said, _without_circles(said, circles_in_text(said)))})
        query = request.query
        q_lower = query.lower()

        # Fail-closed trusted authorization context (never trust client-supplied roles/circles)
        permitted_circles = list(user.permitted_circles)
        roles = list(user.roles)
        if not permitted_circles and not user.is_admin:
            raise PermissionError("User has no authorized circles assigned.")

        # Load/verify session ownership
        session_state = default_result_store.get_or_create_session(session_id, user.username)
        shown = session_state.last_answer_result_id  # the result the previous answer showed, if it showed one
        page = _asked_page(query, session_state.last_page) if session_state.last_report_id else None
        if page is not None:  # "next page": the last report again, same circle and filters, at that page
            request = request.model_copy(update={
                "query": f"show {session_state.last_report_name or session_state.last_report_id}",
                "circle": request.circle or session_state.last_circle,
                "filters": {**session_state.last_filters, **(request.filters or {}),
                            "report_id": session_state.last_report_id},
                "pagination": {**(request.pagination or {}), "page": page}})
            query = request.query
            q_lower = query.lower()
        if page is not None and session_state.refined and session_state.refined[2] == session_state.last_result_id \
                and session_state.refined[1] != result_filter.Spec():  # after "clear filters" there is a next page again
            return self._selector_reply(request, session_id, t0, "NO_MATCH", "There is no next page of the filtered "
                                        "table. Say 'clear filters' for the full list, then 'next page'.")
        if page is not None and (session_state.last_aggregation or session_state.last_filters.get("dashboard_figures")):
            return self._selector_reply(request, session_id, t0, "NO_MATCH", "The last answer was a count, and its table is "
                                        "whole: there is no next page. Ask 'show me the records' for the list behind it.")
        session_state.last_answer_result_id = None  # set again only when this answer shows a result
        if page is None and not (request.filters or {}).get("report_id") and (named := dashboard.other_side(
                " ".join(_without_circles(query, _extract_circles_from_text(query)).split()), session_state.last_report_id,
                session_state.last_filters.get("dashboard_figures"))):
            kept = session_state.last_filters  # "and the AI one?": the same circle, unless another is named
            where = _extract_circles_from_text(query) or ([kept["circle"]] if kept.get("circle") else list(kept.get("circles") or []))
            query = named + (f" in {_names(where)}" if where else "")
            request = request.model_copy(update={"query": query})
        if page is None and not (request.filters or {}).get("report_id") and stitching_page.asks_logic(
                query, _extract_circles_from_text):  # its words ("core node", "port", "VLAN") were taken for a report (28 Dec)
            return (self._handle_guardrails(request, user, session_id, session_state, t0)
                    or await self._handle_knowledge(request, user, session_id, t0))
        if page is None and _VENDOR_LEFT_OUT.search(query) and default_report_selector.select_report(query).status != "NO_MATCH":
            return self._selector_reply(request, session_id, t0, "NO_MATCH", "I can't leave a vendor out of a report: I can only show the "
                                        "vendors you name. For example, ask 'Samsung 4G nodes in Delhi', or 'vendor wise 4G nodes in Delhi' "
                                        "for the number of each vendor.")
        if page is None and not (request.filters or {}).get("report_id") and (menu := report_menu.asked(query)):
            return self._selector_reply(request, session_id, t0, "SUCCESS", menu)
        named = _extract_circles_from_text(query)
        values = None if counting else distinct_values.asks(  # "how many circle data are present"
            _without_circles(query, named), named, bool(shown))
        if page is None and not (request.filters or {}).get("report_id") and (values or not request.history
                and stitching.asks(query, _extract_circles_from_text)):  # no NETIQ report has it: they would drop "error category"
            if guarded := self._handle_guardrails(request, user, session_id, session_state, t0):
                return guarded
            chosen = request.circle or (request.filters or {}).get("circle")
            for c in named or [chosen]:
                try:
                    self.auth_service.authorize_report_query(user_permitted_circles=permitted_circles, requested_circle=c, user_roles=roles)
                except (UnauthorizedCircleError, AuthorizationError) as err:
                    raise PermissionError(str(err)) from err
            before = {**vars(session_state), "messages": list(session_state.messages)}
            found = settings.live_sql_execution_enabled and await self._sql_fallback(
                request, user, circle=None if named else chosen)
            if not values:
                return found or self._selector_reply(request, session_id, t0, "NO_MATCH", stitching.CANT_READ).model_copy(
                    update={"intent": "SQL", "agent": "SQL_AGENT"})
            if not found:  # NETIQ's node report counts them, only slower
                counted = distinct_values.for_reports(values, query) + (f" in {_names(named)}" if named else "")
                key = (user.username, session_id)
                asked_before = self._nlu_contexts.get(key)
                found = await self._process_chat_api_first(request.model_copy(update={"query": counted}), user, counting=True)
                self._nlu_contexts.pop(key, None)
                if asked_before:
                    self._nlu_contexts[key] = asked_before
            return self._only_the_values(found, values, request, user, named, chosen, before, t0)
        if page is None and ledger_lacks(query) and not _asks_about_netiq(query, circles_in_text(query)):
            return self._handle_guardrails(request, user, session_id, session_state, t0) or self._selector_reply(
                request, session_id, t0, "NO_MATCH", _MSG_NOT_IN_LEDGER)
        # A column condition ("where EARFCN DL is 1300") filters the report: its words are not a circle ("DL"), a
        # report or an ID, so every step below reads the question without them
        conds = [c for c in find_conditions(query, all_column_names(), all_date_names())
                 if c.said.lower() != "stitching"  # "where stitching is pending" is a status, not a column
                 and not (c.said.lower() == "confidence" and stitching_page.is_about(query, session_state.last_report_id))]
        stitch, one_site = None, None  # a number of NETIQ's Stitching page; one site's stitching ("why is BR0456 not stitched")
        if page is None and not (request.filters or {}).get("report_id") and not _asks_column_names(query):
            stitch, named = self._stitching_asked(query, conds, shown, session_state)
            one_site = None if stitch else stitching_page.asks_why_of_one(query) and stitching_page.one_id(query) or None
        if stitch and (stitch.refusal or any(c.dated and not is_today(c) for c in conds)):
            return self._selector_reply(request, session_id, t0, "NO_MATCH", stitch.refusal or stitching_page.NO_HISTORY, report_id=stitch.report_id or None)
        if stitch:
            filters = {**(request.filters or {}), **stitching_page.netiq_filters(stitch), "report_id": stitch.report_id}
            if stitch.each_circle and not named:
                filters["circles"] = _every_circle(permitted_circles, roles)
            request = request.model_copy(update={"filters": filters})
            query = f"show {self._get_report_meta(stitch.report_id).get('name')}" + (
                f" in {_names(named)}" if named else " for all circles" if stitch.report_id == stitching_page.CIRCLES else "")
            conds, session_state.last_aggregation = [], None
        elif one_site:
            request = request.model_copy(update={"filters": {**(request.filters or {}), "report_id": stitching_page.REPORT, "site_ids": one_site}})
            query, conds = f"show {self._get_report_meta(stitching_page.REPORT).get('name')} for site {one_site}", []
        elif STITCH_STATUS_LIST.search(query):  # "where is the edge VLAN mismatch?" asks for NETIQ's list of them
            query = re.sub(r"^\s*where\s+(?:is|are)\b", "show", query, flags=re.I)
        q_lower = query.lower()
        if any(c.operator == "IS_EMPTY" for c in conds) and (dashboard.names_a_card(query) or
                (sel := default_report_selector.select_report(query)).status == "MATCH"
                and sel.report_id in default_report_selector.missing_value_reports()):
            # "nodes without name": NETIQ's own report for it, not a condition on all nodes; "missing hardware": an audit issue
            conds = [c for c in conds if c.operator != "IS_EMPTY"]
        if conds:
            query = without(query, conds)
            q_lower = query.lower()
        conds = [c for c in conds if c.operator != "SO_FAR"]  # "as of today": every record NETIQ has
        if not conds and _THIS_DATE.search(query):
            if not session_state.last_dates:
                return self._selector_reply(request, session_id, t0, "AMBIGUOUS",
                                            "Which date do you mean? For example 'cabinet report for 20 October 2026'.")
            conds = list(session_state.last_dates)
            query = " ".join(_THIS_DATE.sub(" ", query).split())
            q_lower = query.lower()
        if page is None and not (request.filters or {}).get("report_id"):
            query, conds, by_type = _by_node_type(query, conds)
            q_lower = query.lower()
            if by_type:
                request = request.model_copy(update={"filters": {**(request.filters or {}), "report_id": by_type}})
        if page is None and stitch is None and not (request.filters or {}).get("report_id") and not _asks_column_names(query):
            only_ai = dashboard.inferred_list(query)  # "show me the AI inferred sites": the records behind the box's figure
            if every := only_ai[0] if only_ai else dashboard.inference_list(query):  # "total count of site inference": all of them
                request = request.model_copy(update={"filters": {**(request.filters or {}), "report_id": every}})
                conds = conds + ([ColumnCondition(*only_ai[1:], 0, 0)] if only_ai else [])
        conds = find_ids(query) + conds  # "MP7788 what change": asked in NETIQ's search box
        asked_conds, session_state.last_conditions = session_state.last_conditions, conds
        if session_state.asked_report_for_date and not conds:  # "cabinet report" answers "Which report ... for 20 Oct?"
            conds = session_state.last_conditions = asked_conds
        session_state.asked_report_for_date = False
        dated = [c for c in conds if c.dated and c.operator not in ("BAD_DATE", "MANY_DATES")]
        session_state.last_dates = dated or session_state.last_dates
        # "Give me all records for 20 Oct 2026": the last report again, for that date; "now for PB5678" after an ID: that ID
        id_again = any(c.operator == "SEARCH" for c in conds) and any(
            f.get("id") for f in session_state.last_filters.get("columns") or [])
        date_alone = bool(dated or id_again) and page is None and not (request.filters or {}).get("report_id") and _names_no_report(query)

        # "column names of RAN Cell Discovery": the columns of a dashboard's card, never its figures (QA's point 17, 24 Dec)
        asks_names = page is None and not conds and _asks_column_names(query)
        cards = None
        if asks_names and not (request.filters or {}).get("report_id"):
            cards, last = dashboard.columns_asked(query), session_state.last_report_id
            if cards is None and _names_no_report(_COLUMN_WORDS.sub(" ", query)):  # "what are its column names"
                if not last:
                    asked = ("Which report do you want the column names of? For example 'column names of RAN site report' or "
                             "'column names of RAN Cell Discovery'.")
                    default_result_store.update_session(session_id=session_id, owner_username=user.username,
                                                        user_question=request.query, assistant_answer=asked)
                    return self._selector_reply(request, session_id, t0, "AMBIGUOUS", asked)
                figures_asked = session_state.last_filters.get("dashboard_figures")
                cards = last if not figures_asked else dashboard.columns_asked(
                    f"{figures_asked} on {'RAN' if last == dashboard.RAN else 'Txn'} dashboard")
            elif cards is None and (sel := default_report_selector.select_report(query)).status == "MATCH":
                cards = sel.report_id
            elif cards is None and sel.status == "AMBIGUOUS":  # "column names of cells": 2G, 4G or 5G?
                reply = self._no_single_report(request, session_id, t0, sel)
                self._remember_question_asked(user.username, session_id, query, reply.answer)
                default_result_store.update_session(session_id=session_id, owner_username=user.username,
                                                    user_question=request.query, assistant_answer=reply.answer)
                return reply
            if isinstance(cards, str):  # a report, or the one an audit issue or a chart opens
                request = request.model_copy(update={"filters": {**(request.filters or {}), "report_id": cards}})
                where = _extract_circles_from_text(query)
                query = f"column names of {self._get_report_meta(cards).get('name') or cards}" + (f" in {_names(where)}" if where else "")
                cards = None

        # "vendor wise", "top 5 circles", "compare A and B": read here and taken out, so every step below reads the rest
        agg, count_note = None, ""
        if page is None and not asks_names and stitch is None and not _asks_circle_overview(query) and not _asks_my_circles(query):
            agg, query = find_aggregation(query)
            code = re.sub(r"\W", "", query).upper()
            if agg and code in CANONICAL_GEOGRAPHIC_CIRCLES:  # "KK vendor wise": the code alone is the circle
                query = f"in {circle_name(code)}"
        asked_agg, session_state.last_aggregation = session_state.last_aggregation, agg
        names_circle = _extract_circles_from_text(query)
        if agg is None and not asks_names and asked_agg is not None and shown and (names_circle or conds) and _names_no_report(query) \
                and not _WANTS_RECORDS.search(query) and "circle" not in (*asked_agg.by, *asked_agg.versus):
            agg = session_state.last_aggregation = asked_agg  # "now for Kerala": the same count
        records_again = agg is None and asked_agg is not None and shown and _WANTS_RECORDS.search(query)  # the list behind it
        vendors_in = dashboard.vendors_of(request.query) if page is None and not asks_names and not (request.filters or {}).get("report_id") and (
            agg is None or agg.by == ("vendor",) and not agg.versus) else None
        if vendors_in:  # "how many vendors are in Total NMS on the RAN dashboard": the list behind that figure, by its vendor
            agg = session_state.last_aggregation = agg or Aggregation(by=("vendor",), distinct=True)
            request = request.model_copy(update={"filters": {**(request.filters or {}), "report_id": vendors_in}})
            name = str(self._get_report_meta(vendors_in).get("name")).replace("MW / UBR", dashboard.txn_type(request.query) or "MW / UBR")
            query = f"show {name}" + (f" in {_names(names_circle)}" if names_circle else "")
            if vendors_in != "DASH_TOTAL_TXN_NMS" and dashboard.names_both(request.query):
                count_note = " These are the RAN vendors: for microwave, ask for the Txn dashboard."
        figures, figures_circles = self._dashboard_asked(query, agg, shown, session_state, request.query) if page is None and not asks_names and not (
            request.filters or {}).get("report_id") and all(is_today(c) for c in conds) else (None, [])
        if figures is None and any(c.dated for c in conds) and page is None and not (request.filters or {}).get("report_id") and (
                dashboard.names_a_card(request.query)):
            return self._selector_reply(request, session_id, t0, "NO_MATCH", "NETIQ's dashboard shows only its latest figures, so I can't "
                                        "give them for a date. Ask without the date to see them.", report_id=dashboard.RAN)
        if figures is None and agg is None and shown and session_state.last_report_id and page is None and not (
                request.filters or {}).get("report_id") and _ALL_CIRCLES_ALONE.match(query):
            agg = session_state.last_aggregation = asked_agg if asked_agg and "circle" not in (*asked_agg.by, *asked_agg.versus) else None
            request = request.model_copy(update={"circle": None, "filters": {**{
                k: v for k, v in session_state.last_filters.items() if k not in ("circle", "circles", "missing_circles", "group_total")},
                **(request.filters or {}), "report_id": session_state.last_report_id}})
            query = f"show {session_state.last_report_name or session_state.last_report_id} for all circles"
        if figures is None and (agg is not None or records_again) and not (request.filters or {}).get("report_id") and _names_no_report(query):
            if agg and asked_agg and shown and agg == Aggregation(limit=agg.limit, ascending=agg.ascending):  # "top 3"
                agg = session_state.last_aggregation = replace(asked_agg, limit=agg.limit, ascending=agg.ascending, distinct=False)
            if session_state.last_report_id:  # "vendor wise": the last report, its circle and its conditions
                kept = {k: v for k, v in session_state.last_filters.items()
                        if k not in ("group_total", "missing_circles", "show_columns", "followup_filter")}
                before = [kept["circle"]] if kept.get("circle") else list(kept.get("circles") or [])
                if agg and agg.versus == ("circle",) and len(names_circle) == 1 and before and names_circle[0] not in before:
                    kept.pop("circle", None)
                    kept["circles"], names_circle = [*before, names_circle[0]], []  # "compare with Bihar"
                    if shown and asked_agg and not agg.by and asked_agg.by != ("circle",):  # after "vendor wise": by vendor
                        agg = session_state.last_aggregation = replace(agg, by=asked_agg.by)
                    try:
                        for c in kept["circles"]:
                            self.auth_service.authorize_report_query(
                                user_permitted_circles=permitted_circles, requested_circle=c, user_roles=roles)
                    except (UnauthorizedCircleError, AuthorizationError) as err:
                        raise PermissionError(str(err)) from err
                elif names_circle or agg and agg.by == ("circle",):
                    kept.pop("circle", None)
                if names_circle:
                    kept.pop("circles", None)
                request = request.model_copy(update={
                    "circle": request.circle or kept.get("circle"),
                    "filters": {**kept, **(request.filters or {}), "report_id": session_state.last_report_id}})
                query = f"show {session_state.last_report_name or session_state.last_report_id}" + (
                    f" in {_names(names_circle)}" if names_circle else "")
            elif agg.by or agg.versus:
                query = "show RAN nodes" + (f" in {_names(names_circle)}" if names_circle else "")
                count_note = " You didn't name the data, so I counted RAN nodes. For microwave, ask for MW nodes."
            elif agg.figure and default_report_selector.select_report(agg.figure).status == "MATCH":  # "average hop capacity"
                query = f"show {agg.figure} {query}"
            else:
                asked = (f"Top {agg.limit} of what? For example 'top {agg.limit} vendors by MW nodes' or 'top {agg.limit} circles "
                         "by ghost nodes'." if agg.limit else
                         f"Which data should I take the {agg.figure} from? For example 'average {agg.figure} of MW capacity hops'.")
                default_result_store.update_session(session_id=session_id, owner_username=user.username,
                                                    user_question=request.query, assistant_answer=asked)
                return self._selector_reply(request, session_id, t0, "AMBIGUOUS", asked)
        q_lower = query.lower()

        # The Java Circle enum is the authoritative source for NETIQ's circles: how many, and their names.
        circle_total = len(CANONICAL_GEOGRAPHIC_CIRCLES)
        circles_said = f"NETIQ defines {circle_total} geographic circles"
        last_answer = session_state.messages[-1]["content"] if session_state.messages else ""
        if _FAILURE_IMPACT.search(query):
            return self._selector_reply(request, session_id, t0, "NO_MATCH", _MSG_FAILURE_IMPACT)
        if figures is None and (_asks_circle_overview(query)
                or (_NAME_THEM.match(query) and last_answer.startswith(circles_said))):
            names = ", ".join(f"{circle_name(c)} ({c})" for c in sorted(CANONICAL_GEOGRAPHIC_CIRCLES, key=circle_name))
            answer = f"{circles_said}: {names}."
            default_result_store.update_session(
                session_id=session_id, owner_username=user.username,
                user_question=request.query, assistant_answer=answer)
            return ChatResponse(
                request_id=request.request_id, session_id=session_id, status="SUCCESS",
                intent="KNOWLEDGE", agent="KNOWLEDGE_AGENT", answer=answer,
                metrics=[MetricCard(label="NETIQ Geographic Circles", value=circle_total)],
                mode=settings.netiq_api_mode.value,
                execution_time_ms=int((time.perf_counter() - t0) * 1000),
            )

        # Resolve requested circle (explicit param > filters > text extraction > session state)
        requested_circle = request.circle or (request.filters.get("circle") if request.filters else None)
        extracted_circles = _extract_circles_from_text(query)
        if not requested_circle and len(extracted_circles) == 1:
            requested_circle = extracted_circles[0]

        # 0. Policy and scope guardrails (deterministic, no LLM)
        guarded = self._handle_guardrails(request, user, session_id, session_state, t0)
        if guarded is not None:
            return guarded
        if _asks_my_circles(query):
            return await self._my_circles_reply(request, user, session_id, query, permitted_circles, t0)
        if cards is not None:
            return self._card_columns_reply(request, user, session_id, t0, cards)
        if figures:
            return await self._dashboard_reply(request, user, session_id, t0, figures, agg, figures_circles, permitted_circles,
                                               roles, today=bool(conds))
        if date_alone and not session_state.last_report_id:
            session_state.asked_report_for_date = True
            asked = (f"Which report do you want {describe_date(dated[0])}? For example 'cabinet report', 'ghost nodes in "
                     "Punjab' or '5G cells in Kerala'.")
            default_result_store.update_session(session_id=session_id, owner_username=user.username,
                                                user_question=request.query, assistant_answer=asked)
            return self._selector_reply(request, session_id, t0, "AMBIGUOUS", asked)
        if shown and not conds and _COUNT_FOLLOWUP.match(query):
            return self._count_reply(request, user, session_id, shown, permitted_circles, t0)
        if shown and _EXPLAIN_LAST.match(query):
            return self._explain_reply(request, user, session_id, shown, permitted_circles, t0)

        nlu_filters: dict[str, Any] = {}
        nlu_intent_res: IntentResult | None = None
        followup_report: str | None = None  # the report a follow-up carries over from the earlier question
        # Explicit circle + count after a report is a new scoped query against that report,
        # even when the user adds words ("now give me the count of AS circle") that prevent
        # the short-answer follow-up classifier from recognizing it.
        if (session_state.last_report_id and len(extracted_circles) == 1
                and _ASKS_HOW_MANY.search(query)
                and default_report_selector.select_report(query).status != "MATCH"):
            followup_report = session_state.last_report_id
        if date_alone:
            followup_report = session_state.last_report_id
        report_question = query  # the words the report is chosen from
        # NETIQ column conditions kept from the last answer: "next page" brings them in the request's filters
        carried = list((request.filters or {}).get("columns") or [])

        # 0b. Unified WBS 3.3 Hybrid NLU Pipeline (invoked once per request, including explicit report_id)
        if self.enable_hybrid_nlu:
            ctx_key = (user.username, session_id)
            now_mono = time.monotonic()
            cached = self._nlu_contexts.get(ctx_key)
            prior_ctx: ConversationContextHint | None = None
            if cached is not None:
                ts_saved, hint_saved = cached
                if (now_mono - ts_saved) > SESSION_IDLE_TIMEOUT:
                    self._nlu_contexts.pop(ctx_key, None)
                    prior_ctx = hint_saved.model_copy(update={"context_fresh": False})
                else:
                    prior_ctx = hint_saved

            explicit_report_id = (request.filters or {}).get("report_id")
            if prior_ctx is None and (session_state.last_result_id or explicit_report_id):
                prior_ctx = ConversationContextHint(
                    has_previous_result=bool(session_state.last_result_id),
                    previous_intent=IntentCategory.REPORT,
                    previous_report_id=explicit_report_id or session_state.last_report_id,
                    context_fresh=True,
                )
            elif prior_ctx is not None and (session_state.last_result_id or explicit_report_id):
                prior_ctx = prior_ctx.model_copy(
                    update={
                        "has_previous_result": bool(session_state.last_result_id) or prior_ctx.has_previous_result,
                        "previous_report_id": explicit_report_id or session_state.last_report_id or prior_ctx.previous_report_id,
                    }
                )

            # A bare "yes": to "Do you mean A or B?" it doesn't say which, so ask again; with nothing asked, it answers
            # nothing (the documents answered "Yes, the login screen requires...")
            asked = prior_ctx.pending_clarification_question if prior_ctx else None
            if is_yes(query) and not (asked and offered_report_named(query, asked)):
                session_state.last_conditions = asked_conds  # still waiting for the answer: keep its date
                session_state.last_aggregation = asked_agg
                again = (f"Please tell me which one you mean. {asked}" if asked else
                         "What would you like to see? For example 'ghost nodes in Bihar' or 'What is a ghost node?'.")
                default_result_store.update_session(session_id=session_id, owner_username=user.username,
                                                    user_question=request.query, assistant_answer=again)
                return self._selector_reply(request, session_id, t0, "AMBIGUOUS", again)

            # Preserve UI-navigation & platform-rule questions (no data anchors/circles/IDs) -> KnowledgeAgent
            if (
                (_UI_NAVIGATION.search(query) or _RULE_QUESTION.search(query) or _PLATFORM_HELP.search(query)
                 or _short_definition(query))
                and not date_alone
                and not agg
                and not extracted_circles
                and not requested_circle
                and not _HAS_RECORD_ID.search(query)
                and not _DATA_ANCHOR.search(query)
                and not _REPORT_VERBS.match(query)
            ):
                return await self._handle_knowledge(request, user, session_id, t0)

            if _asks_for_limits(query) and not (agg or date_alone or extracted_circles or requested_circle):
                return await self._handle_knowledge(request, user, session_id, t0, asked=_LIMITS_ASKED)

            intent_res: IntentResult = await self.intent_service.understand(
                query,
                context_hint=prior_ctx,
                correlation_id=request.request_id,
            )
            if date_alone:  # its report is known: nothing to classify or to clarify
                intent_res = intent_res.model_copy(update={
                    "intent": IntentCategory.REPORT, "extraction_status": ExtractionStatus.SUCCESS,
                    "needs_clarification": False, "clarification_question": None, "unsupported_reason": None,
                    "operations": [op for op in intent_res.operations if op == RequestedOperation.COUNT]})
            nlu_intent_res = intent_res
            if intent_res.extraction_status != ExtractionStatus.FAILED:
                if not hasattr(self, "_last_request_intents"):
                    self._last_request_intents: dict[str, tuple[str, IntentResult]] = {}
                if len(self._last_request_intents) >= 64:
                    self._last_request_intents.clear()
                self._last_request_intents[request.request_id] = (query, intent_res)

            def _save_nlu_ctx(hint: ConversationContextHint) -> None:
                if len(self._nlu_contexts) >= self._nlu_context_max_entries and ctx_key not in self._nlu_contexts:
                    oldest_key = min(self._nlu_contexts, key=lambda k: self._nlu_contexts[k][0])
                    self._nlu_contexts.pop(oldest_key, None)
                self._nlu_contexts[ctx_key] = (time.monotonic(), hint)

            # API first: the AI model asked to clarify, but the rules find exactly one report for this data question
            # ("which nodes have no name in bihar"). The rules' own clarifying questions are kept.
            if (intent_res.extraction_status == ExtractionStatus.NEEDS_CLARIFICATION
                    and intent_res.extraction_source != ExtractionSource.DETERMINISTIC
                    and not set(intent_res.operations) & {RequestedOperation.TOP_N, RequestedOperation.GROUP_BY,
                                                          RequestedOperation.COMPARE, RequestedOperation.TREND}
                    and (_rules_pick_report(query, requested_circle or extracted_circles) or says_report_name(query))):
                intent_res = nlu_intent_res = intent_res.model_copy(update={
                    "intent": IntentCategory.REPORT, "extraction_status": ExtractionStatus.SUCCESS,
                    "needs_clarification": False, "clarification_question": None})

            # API first, likewise, when the model sent report words to the documents: "ghost nodes" got "I couldn't find
            # an answer" (16 Dec server). Meaning questions ("what is a ghost node") stay there.
            if (intent_res.intent == IntentCategory.KNOWLEDGE
                    and intent_res.extraction_source != ExtractionSource.DETERMINISTIC
                    and _rules_pick_report(query, requested_circle or extracted_circles)):
                intent_res = nlu_intent_res = intent_res.model_copy(update={"intent": IntentCategory.REPORT})

            # The AI model asked something general, but one word is close to a report's words: ask about that word
            if (intent_res.extraction_status == ExtractionStatus.NEEDS_CLARIFICATION
                    and intent_res.extraction_source != ExtractionSource.DETERMINISTIC
                    and (_asks_for_data(query, requested_circle or extracted_circles) or not _ASKS_ABOUT.search(query))):
                guess = _did_you_mean(query)
                if guess:
                    return self._ask_did_you_mean(request, user, session_id, t0, query, guess, intent_res)

            # The AI model asked "Are you asking whether NETIQ replaces NMS ...? Please clarify." about a plain question
            # on NETIQ itself (16 Dec server): the documents answer it, and their relevance check refuses what they can't
            if (intent_res.extraction_status == ExtractionStatus.NEEDS_CLARIFICATION
                    and intent_res.extraction_source != ExtractionSource.DETERMINISTIC
                    and _asks_about_netiq(query, requested_circle or extracted_circles)):
                return await self._handle_knowledge(request, user, session_id, t0)

            # The model took a short follow-up ("about tool" after a document answer) for small talk, and the welcome
            # came back (16 Dec feedback): a reply that is no greeting, thanks or help request goes to the documents
            # (22 Dec: also when the caller sent no history, as after a question the chat asked back)
            if (intent_res.intent == IntentCategory.GREETING_OR_HELP and session_state.messages
                    and intent_res.extraction_source != ExtractionSource.DETERMINISTIC and not _is_small_talk(query)):
                first = prior_ctx.pending_original_question if prior_ctx else None  # "about tool" answers what we asked
                return await self._handle_knowledge(request, user, session_id, t0, asked=f"{first} {query}" if first else None)

            if _THANKS.match(query):  # a thank-you is small talk, with the model or without it
                intent_res = nlu_intent_res = intent_res.model_copy(update={
                    "intent": IntentCategory.GREETING_OR_HELP, "extraction_status": ExtractionStatus.SUCCESS,
                    "needs_clarification": False, "clarification_question": None})

            # Handle ExtractionStatus outcomes safely
            if intent_res.extraction_status == ExtractionStatus.NEEDS_CLARIFICATION:
                _save_nlu_ctx(ConversationContextHint(
                    has_previous_result=bool(session_state.last_result_id),
                    previous_intent=intent_res.intent or (prior_ctx.previous_intent if prior_ctx else None),
                    previous_operations=list(intent_res.operations),
                    previous_entities=intent_res.entities,
                    previous_report_id=session_state.last_report_id,
                    pending_clarification_question=intent_res.clarification_question,
                    pending_original_question=query,
                    context_fresh=True,
                ))
                clar_answer = intent_res.clarification_question or _MSG_AMBIGUOUS
                default_result_store.update_session(
                    session_id=session_id,
                    owner_username=user.username,
                    user_question=request.query,
                    assistant_answer=clar_answer,
                )
                return ChatResponse(
                    request_id=request.request_id,
                    session_id=session_id,
                    status="AMBIGUOUS",
                    intent=intent_res.intent.value if intent_res.intent else "KNOWLEDGE",
                    agent="CLARIFY_AGENT",
                    answer=clar_answer,
                    warnings=list(intent_res.warnings),
                    mode=settings.netiq_api_mode.value,
                    execution_time_ms=int((time.perf_counter() - t0) * 1000),
                )

            # "does it support ServiceNow tickets?": about the tool itself, so the documents answer or refuse it
            if (intent_res.extraction_status == ExtractionStatus.UNSUPPORTED
                    and intent_res.extraction_source != ExtractionSource.DETERMINISTIC
                    and re.search(r"\b(?:netiq|it|its|the\s+(?:tool|platform|system))\b", query, re.IGNORECASE)
                    and _asks_about_netiq(query, requested_circle or extracted_circles)):
                return await self._handle_knowledge(request, user, session_id, t0)

            if intent_res.extraction_status == ExtractionStatus.UNSUPPORTED:
                # the model's own reason ("No valid intent or operation can be derived") is no answer for a user
                unsup_answer = (intent_res.unsupported_reason if intent_res.extraction_source == ExtractionSource.DETERMINISTIC
                                else None) or _MSG_OFF_TOPIC
                default_result_store.update_session(
                    session_id=session_id,
                    owner_username=user.username,
                    user_question=request.query,
                    assistant_answer=unsup_answer,
                )
                return ChatResponse(
                    request_id=request.request_id,
                    session_id=session_id,
                    status="NO_MATCH",
                    intent="KNOWLEDGE",
                    agent="POLICY_GUARD",
                    answer=unsup_answer,
                    warnings=list(intent_res.warnings),
                    mode=settings.netiq_api_mode.value,
                    execution_time_ms=int((time.perf_counter() - t0) * 1000),
                )

            # API first (row 3.5): the AI model gave no route (off, busy or timed out), but the rules find one report
            # for a data question. Take the API route with what the rules found; every check below still runs.
            if intent_res.extraction_status == ExtractionStatus.FAILED and _rules_pick_report(
                    query, requested_circle or extracted_circles):
                intent_res = nlu_intent_res = intent_res.model_copy(
                    update={"intent": IntentCategory.REPORT, "extraction_status": ExtractionStatus.SUCCESS})

            if intent_res.extraction_status == ExtractionStatus.FAILED:
                guess = _did_you_mean(query) if (_asks_for_data(query, requested_circle or extracted_circles)
                                                 or not _ASKS_ABOUT.search(query)) else None
                if guess:  # the rules found no report because of one word we don't know
                    return self._ask_did_you_mean(request, user, session_id, t0, query, guess, intent_res)
                if _ASKS_FOR_A_REPORT.search(query) and default_report_selector.select_report(query).status == "NO_MATCH":
                    return self._selector_reply(request, session_id, t0, "NO_MATCH", _no_report(query))
                if (
                    len(query.split()) <= 5
                    and not extracted_circles
                    and not requested_circle
                    and not _HAS_RECORD_ID.search(query)
                    and not _REPORT_VERBS.match(query)
                    and not _REPORT_DATA_REQUEST.search(query)
                ) or _asks_about_netiq(query, requested_circle or extracted_circles) \
                        or not _asks_for_data(query, requested_circle or extracted_circles) \
                        or (_ASKS_ABOUT.match(query) and not (requested_circle or extracted_circles  # how-to
                                                              or _HAS_RECORD_ID.search(query))):  # "login nahi ho raha"
                    return await self._handle_knowledge(request, user, session_id, t0)
                return self._selector_reply(request, session_id, t0, "NO_MATCH", _no_report(query))

            # SUCCESS: store validated non-privileged context (clearing any stale pending clarification)
            _save_nlu_ctx(ConversationContextHint(
                has_previous_result=bool(session_state.last_result_id),
                previous_intent=intent_res.intent,
                previous_operations=list(intent_res.operations),
                previous_entities=intent_res.entities,
                previous_report_id=explicit_report_id or session_state.last_report_id,
                context_fresh=True,
            ))

            if intent_res.intent == IntentCategory.GREETING_OR_HELP:
                help_msg = "You're welcome! Ask me anything else about NETIQ whenever you need." if _THANKS.match(query) else (
                    "Hello! I'm the NETIQ assistant. Ask me for network reports (nodes, cells, MW links, audits), "
                    "how-to questions about NETIQ, or an Excel copy of any result. "
                    "Try 'ghost nodes in Bihar' or 'What is a ghost node?'."
                )
                default_result_store.update_session(
                    session_id=session_id,
                    owner_username=user.username,
                    user_question=request.query,
                    assistant_answer=help_msg,
                )
                return ChatResponse(
                    request_id=request.request_id,
                    session_id=session_id,
                    status="SUCCESS",
                    intent="KNOWLEDGE",
                    agent="HELP_AGENT",
                    answer=help_msg,
                    mode=settings.netiq_api_mode.value,
                    execution_time_ms=int((time.perf_counter() - t0) * 1000),
                )

            if intent_res.intent == IntentCategory.EXPORT:
                # Distinguish follow-up export of existing result vs new dataset export request
                is_new_dataset_export = bool(
                    not intent_res.followup_context.is_followup
                    and (conds or intent_res.entities.circles or intent_res.entities.vendors or intent_res.entities.domains or intent_res.entities.technologies)
                )
                if not is_new_dataset_export and session_state.last_result_id:
                    return ChatResponse(
                        request_id=request.request_id,
                        session_id=session_id,
                        result_id=session_state.last_result_id,
                        status="SUCCESS",
                        intent="EXPORT",
                        agent="EXPORT_TOOL",
                        answer=(
                            "Your Excel file is ready. Click the Export button below to download it."
                        ),
                        export=ExportInfo(available=True, resultId=session_state.last_result_id, formats=["XLSX"]),
                        mode=settings.netiq_api_mode.value,
                        execution_time_ms=int((time.perf_counter() - t0) * 1000),
                    )
                if not is_new_dataset_export:
                    return ChatResponse(
                        request_id=request.request_id,
                        session_id=session_id,
                        status="AMBIGUOUS",
                        intent="EXPORT",
                        agent="EXPORT_TOOL",
                        answer=_MSG_NEEDS_CONTEXT,
                        mode=settings.netiq_api_mode.value,
                        execution_time_ms=int((time.perf_counter() - t0) * 1000),
                    )
                # New data to export ("Download Nokia 4G cells in Punjab"): the API route fetches it below, and its
                # answer carries the Excel button. The earlier, unrelated result is never exported for it.

            if intent_res.intent == IntentCategory.KNOWLEDGE:
                return await self._handle_knowledge(request, user, session_id, t0)

            if intent_res.intent == IntentCategory.COMBINED:
                know_resp = await self._handle_knowledge(request, user, session_id, t0)
                report_note = ("The data part of your question wasn't fetched: I can't explain something "
                               "and fetch a report in one answer yet. Please ask for the report on its own.")
                return know_resp.model_copy(
                    update={"limitations": [*know_resp.limitations, report_note]}
                )

            # REPORT intent: enforce authorization on every requested circle & sub-request operand before downstream handlers
            circles_to_auth = list(intent_res.entities.circles) or ([requested_circle] if requested_circle else [])
            for sub in intent_res.sub_requests:
                for sc_circle in sub.entities.circles:
                    if sc_circle not in circles_to_auth:
                        circles_to_auth.append(sc_circle)
            for req_c in circles_to_auth:
                try:
                    self.auth_service.authorize_report_query(
                        user_permitted_circles=permitted_circles,
                        requested_circle=req_c,
                        user_roles=roles,
                    )
                except (UnauthorizedCircleError, AuthorizationError) as err:
                    raise PermissionError(str(err)) from err

            if RequestedOperation.COMPARE in intent_res.operations and not vs_in_report_name(query):
                # Allow simple homogeneous 2-circle comparison only when ReportSelector has a verified MATCH
                subs = intent_res.sub_requests
                is_homogeneous_2_circle = bool(
                    len(intent_res.entities.circles) == 2
                    and len(subs) == 2
                    and same_data(query)
                    and subs[0].entities.vendors == subs[1].entities.vendors
                    and subs[0].entities.technologies == subs[1].entities.technologies
                    and subs[0].entities.domains == subs[1].entities.domains
                    and (bool(intent_res.entities.domains) or default_report_selector.select_report(query).status in ("MATCH", "AMBIGUOUS"))
                )
                # the stitching report's own step says what it can't compare
                by_stitching = not is_homogeneous_2_circle and default_report_selector.select_report(query).report_id == stitching_page.REPORT
                if not is_homogeneous_2_circle and not by_stitching:
                    return ChatResponse(
                        request_id=request.request_id,
                        session_id=session_id,
                        status="NO_MATCH",
                        intent="COMPARISON",
                        agent="NLU_PIPELINE",
                        answer=(
                            "I understood the question, but I can't check that on NETIQ data yet, so I haven't shown any "
                            "records: they wouldn't match what you asked. I can compare circles, vendors or technologies on "
                            "the same data, for example 'compare ghost nodes in Delhi and Punjab'."
                        ),
                        limitations=["Comparison was not executed against an unverified single-report fallback."],
                        warnings=list(intent_res.warnings),
                        mode=settings.netiq_api_mode.value,
                        execution_time_ms=int((time.perf_counter() - t0) * 1000),
                    )
                if not by_stitching:
                    agg = session_state.last_aggregation = Aggregation(versus=("circle",))

            # "MW - Capacity Hop" answering "Which one do you mean?" picks a report; it is not a filter on the last result
            picks_report = prior_ctx is not None and offered_report_named(query, prior_ctx.pending_clarification_question)
            if session_state.last_result_id and not picks_report and not date_alone and (
                (intent_res.followup_context.is_followup and (
                    "vendors" in intent_res.followup_context.overridden_fields
                    or "technologies" in intent_res.followup_context.overridden_fields
                ))
                or any(q_lower.startswith(prefix) for prefix in ("show only ", "filter ", "only "))
            ):
                followup_report = _requery_report(session_state.last_report_id, intent_res, query)
                if not followup_report and not _asks_another_report(query, session_state.last_report_id,
                                                                    session_state.last_circle):
                    return await self._handle_followup_filter(  # only the rows on screen can be filtered
                        request=request,
                        user=user,
                        session_id=session_id,
                        last_result_id=session_state.last_result_id,
                        permitted_circles=permitted_circles,
                        t0=t0,
                    )
                if followup_report and followup_report != session_state.last_report_id:  # another technology:
                    intent_res = nlu_intent_res = intent_res.model_copy(  # the old node type is gone
                        update={"entities": intent_res.entities.model_copy(update={"node_types": []})})

            # Populate downstream ReportQuery filter payload with extracted NLU requirements
            ent = intent_res.entities
            explicit_circle_mentions = circles_in_text(query)
            if (not followup_report and session_state.last_report_id and len(explicit_circle_mentions) == 1
                    and len(ent.circles) == 1 and _ASKS_HOW_MANY.search(query) and not ent.report_candidates):
                followup_report = session_state.last_report_id
            id_kind = _lookup_filter(ent.report_candidates)
            lone_id = id_kind and not getattr(ent, id_kind, None) and _LOOKUP_ID.search(query)
            if lone_id:  # "site map of XYZ123": the look-up ID, said without "site id"
                ent = ent.model_copy(update={id_kind: [lone_id.group(1)]})
                intent_res = nlu_intent_res = intent_res.model_copy(update={"entities": ent})
            other_id = id_kind and not getattr(ent, id_kind, None) and next(
                (k for k in ("site_ids", "node_ids", "link_ids", "cell_ids") if k != id_kind and getattr(ent, k, None)), None)
            if other_id:  # "dependent sites for site X": that report looks up a node, not a site
                want, got = id_kind.removesuffix("_ids"), other_id.removesuffix("_ids")
                name = (default_report_selector.get_catalog().get(ent.report_candidates[0]) or {}).get("name", "This report")
                return self._selector_reply(request, session_id, t0, "NO_MATCH",
                    f"'{name}' looks up one {want} by its {want} ID, and your question gives a {got} ID. "
                    f"Please ask again with the {want} ID, for example '{name.split(' - ')[-1].lower()} of {want} <{want} ID>'.")
            if ent.vendors:
                nlu_filters["vendor"] = ent.vendors[0] if len(ent.vendors) == 1 else list(ent.vendors)
            if ent.technologies:
                nlu_filters["technology"] = ent.technologies[0] if len(ent.technologies) == 1 else list(ent.technologies)
            if ent.site_ids:
                nlu_filters["site_ids"] = list(ent.site_ids)
            if ent.node_ids:
                nlu_filters["node_ids"] = list(ent.node_ids)
            if ent.cell_ids:
                nlu_filters["cell_ids"] = list(ent.cell_ids)
            if ent.link_ids:
                nlu_filters["link_ids"] = list(ent.link_ids)
            if ent.ip_addresses:
                nlu_filters["ip_addresses"] = list(ent.ip_addresses)
            if ent.time_range is not None:
                nlu_filters["time_range"] = ent.time_range.model_dump(mode="json")
            if ent.limit is not None:
                nlu_filters["limit"] = ent.limit
            if ent.sort_direction is not None:
                nlu_filters["sort_direction"] = ent.sort_direction.value
            if ent.group_by:
                nlu_filters["group_by"] = list(ent.group_by)

            # Downstream operation & filter safety: do not silently execute unfiltered or partial-page aggregations
            unimplemented_ops = {
                op for op in intent_res.operations
                if op in {
                    RequestedOperation.TOP_N,
                    RequestedOperation.TREND,
                    RequestedOperation.GROUP_BY,
                    RequestedOperation.SUMMARY,
                }
            }
            if agg or _CIRCLE_WISE_COUNT.search(query) and _ASKS_HOW_MANY.search(query):
                unimplemented_ops -= {RequestedOperation.GROUP_BY, RequestedOperation.TOP_N}
            if _COLUMN_COUNT_REQUEST.search(query):
                unimplemented_ops.discard(RequestedOperation.GROUP_BY)
            if RequestedOperation.SUMMARY in unimplemented_ops and names_summary_report(query):
                unimplemented_ops.discard(RequestedOperation.SUMMARY)  # NETIQ has this summary ready-made
            if stitch or one_site:  # "Stitching - Circle Wise" is a report's name
                unimplemented_ops.clear()
            if stitching_page.score_asked(query)[0]:  # "confidence at least 90": NETIQ's stitching filter, not a top 90
                unimplemented_ops.discard(RequestedOperation.TOP_N)
            asked_domain = bool(prior_ctx and prior_ctx.pending_original_question and intent_res.followup_context.is_followup
                                and default_report_selector.select_report(prior_ctx.pending_original_question).domain_choice)
            # Several reports for one count: say so. None at all: the report step below says that, or asks "did you mean".
            # A follow-up keeps its earlier report, so its count is not refused. When the picker can't tell which
            # report ("records in FTTH report": node, port or link?), it asks which one and that report's total answers.
            if (RequestedOperation.COUNT in intent_res.operations and len(ent.report_candidates) > 1
                    and default_report_selector.select_report(query).status != "AMBIGUOUS"
                    and not explicit_report_id and not asked_domain and not picks_report
                    and not default_report_selector.select_report(query).domain_choice
                    and default_report_selector.select_report(query).report_id
                    not in default_report_selector.missing_value_reports()  # "cells where no EARFCN": NETIQ's own report
                    and not followup_report
                    and not (intent_res.followup_context.is_followup and session_state.last_report_id and ent.circles)):
                unimplemented_ops.add(RequestedOperation.COUNT)

            # Vendors and node types are checked once the report is chosen (_filter_refusal)
            lookup = _lookup_filter(ent.report_candidates)  # a look-up report uses its own kind of ID
            # an ID NETIQ can search for is checked once the report is chosen too (_condition_filters)
            search = any(c.operator == "SEARCH" for c in conds) and (
                len(ent.report_candidates) == 1  # or a node ID and "RAN or MW?" comes first
                or (ent.node_ids and not ent.site_ids and default_report_selector.select_report(query).domain_choice))
            has_unimplemented_filters = bool(
                (ent.site_ids and lookup != "site_ids" and not search)
                or (ent.node_ids and lookup != "node_ids" and not search)
                or (ent.cell_ids and not search)
                or (ent.link_ids and lookup != "link_ids")
                or ent.ip_addresses
                or (ent.technology_conjunction == TechnologyConjunction.AND and not asked_domain)  # "both": RAN and MW
                or any(f.field == "missing_concept" for f in ent.filters)
            ) and not (stitch or one_site)  # stitching_page read the question: its ID is NETIQ's stitching search
            if unimplemented_ops or has_unimplemented_filters or ent.time_range is not None:
                refusal = _rule_refusal(query)  # "removed sites in the past 3 weeks": the data itself can't be had
                if refusal:
                    return self._selector_reply(request, session_id, t0, "NO_MATCH", refusal,
                                                filters={"circle": ent.circles[0]} if len(ent.circles) == 1 else None)
                if not (unimplemented_ops or has_unimplemented_filters):  # only the date is in the way
                    return self._selector_reply(
                        request, session_id, t0, "NO_MATCH",
                        f"I couldn't read the date '{ent.time_range.raw_expression}'. Please write it like 20 Oct 2026, "
                        "or as a period: 'from 1 Oct 2026 to 20 Oct 2026', 'last 7 days'.")
                return ChatResponse(
                    request_id=request.request_id,
                    session_id=session_id,
                    status="NO_MATCH",
                    intent="REPORT",
                    agent="NLU_PIPELINE",
                    answer=(
                        f"I understood the question, but I can't do {_not_built_yet(unimplemented_ops)} on NETIQ data yet, "
                        "so I haven't shown any records: they wouldn't match what you asked. Ask for the report itself, "
                        "like 'ghost nodes in Bihar', and use the filter box above the table to narrow it down."
                    ),
                    limitations=[
                        "Unfiltered or partial first-page report data was not returned to avoid misrepresenting your filtered/aggregated request."
                    ],
                    warnings=list(intent_res.warnings),
                    mode=settings.netiq_api_mode.value,
                    execution_time_ms=int((time.perf_counter() - t0) * 1000),
                )

            if not requested_circle and len(ent.circles) == 1:
                requested_circle = ent.circles[0]
            if not requested_circle and session_state.last_circle and \
                    ent.requested_circle_scope != RequestedCircleScope.ALL and len(extracted_circles) < 2 \
                    and not (agg and agg.by == ("circle",)) and not (request.filters or {}).get("circles") \
                    and (intent_res.followup_context.is_followup or not any(c.operator == "SEARCH" for c in conds)):  # an ID is of any circle
                if _names_its_own_count(query, request.query):  # "Total count of Cabinet report": all circles
                    count_note += (f" This counts {'all circles' if '*' in permitted_circles else 'all your circles'}. For only "
                                   f"{circle_name(session_state.last_circle)}, add 'in {circle_name(session_state.last_circle)}'.")
                else:
                    requested_circle = session_state.last_circle  # "now show hardware audit" after Bihar: still Bihar

            # A follow-up names no report itself. A short answer to a question we asked ("4G", "UE") is read together
            # with the question it answers; otherwise ("now the same for Punjab") the report carried over is kept
            if intent_res.followup_context.is_followup:
                if prior_ctx is not None and prior_ctx.pending_original_question:
                    report_question = f"{prior_ctx.pending_original_question} {query}"
                    if not conds:  # "RAN" answers "how many nodes for 20 Oct": the date still counts
                        conds = session_state.last_conditions = asked_conds
                    agg = session_state.last_aggregation = agg or asked_agg  # and so does "vendor wise"
                    followup_report = self._picked_report(prior_ctx, query) or followup_report
                elif not followup_report and len(ent.report_candidates) == 1:
                    followup_report = ent.report_candidates[0]

        if not self.enable_hybrid_nlu:
            # 1. Handle Export Follow-Up ("Export the result", "Export to Excel")
            if any(w in q_lower for w in ("export", "download excel", "xlsx")) and session_state.last_result_id:
                elapsed_ms = int((time.perf_counter() - t0) * 1000)
                return ChatResponse(
                    request_id=request.request_id,
                    session_id=session_id,
                    result_id=session_state.last_result_id,
                    status="SUCCESS",
                    intent="EXPORT",
                    agent="EXPORT_TOOL",
                    answer=(
                        "Your Excel file is ready. Click the Export button below to download it."
                    ),
                    export=ExportInfo(available=True, resultId=session_state.last_result_id, formats=["XLSX"]),
                    mode=settings.netiq_api_mode.value,
                    execution_time_ms=elapsed_ms,
                )

            # 2. Handle Follow-Up Filter on Previous Result (e.g. "Show only Ericsson")
            if session_state.last_result_id and any(
                q_lower.startswith(prefix) for prefix in ("show only ", "filter ", "only ")
            ) and not _asks_another_report(query, session_state.last_report_id, session_state.last_circle):
                return await self._handle_followup_filter(
                    request=request,
                    user=user,
                    session_id=session_id,
                    last_result_id=session_state.last_result_id,
                    permitted_circles=permitted_circles,
                    t0=t0,
                )

            # 3. Handle Knowledge Questions
            if any(kw in q_lower for kw in ("explain", "difference between", "what is", "what happens", "sop-", "cplane", "uplane", "rsrp")) or (
                "severity" in q_lower and not _REPORT_VERBS.match(q_lower)
            ):
                return await self._handle_knowledge(request, user, session_id, t0)
            if (
                _KNOWLEDGE_QUESTION.search(query)
                and not requested_circle
                and not _HAS_RECORD_ID.search(query)
                and not _REPORT_DATA_REQUEST.search(query)
                and not _DEICTIC_DATA_REQUEST.search(query)
                and not _REPORT_VERBS.match(query)
            ):
                return await self._handle_knowledge(request, user, session_id, t0)
            if _UI_NAVIGATION.search(query) and not extracted_circles and not _HAS_RECORD_ID.search(query) \
                    and not _REPORT_DATA_REQUEST.search(query) and not _DEICTIC_DATA_REQUEST.search(query):
                return await self._handle_knowledge(request, user, session_id, t0)
            if _RULE_QUESTION.search(query) and not extracted_circles and not requested_circle \
                    and not _HAS_RECORD_ID.search(query) and not _DATA_ANCHOR.search(query) and not _REPORT_VERBS.match(query):
                return await self._handle_knowledge(request, user, session_id, t0)

        # 5. Authorize Circle before Report Execution
        try:
            authorized_circle = self.auth_service.authorize_report_query(
                user_permitted_circles=permitted_circles,
                requested_circle=requested_circle,
                user_roles=roles,
            )
        except UnauthorizedCircleError as err:
            raise PermissionError(str(err)) from err
        except AuthorizationError as err:
            raise PermissionError(str(err)) from err

        if not conds and not carried and followup_report and followup_report == session_state.last_report_id:
            carried = list(session_state.last_filters.get("columns") or [])  # "now for Delhi": the same condition

        # 6. Resolve Report ID (explicit filter > ReportSelector). No default report: if none fits, say so.
        explicit_report_id = (request.filters or {}).get("report_id")
        if explicit_report_id:
            report_id = explicit_report_id
            rep_meta = self._get_report_meta(report_id)
            if not rep_meta:
                return self._selector_reply(request, session_id, t0, "NO_MATCH",
                                            f"Report ID '{report_id}' does not exist in the verified catalog.")
        elif followup_report:
            report_id = followup_report
            rep_meta = self._get_report_meta(report_id)
        else:
            calc = _calculation_asked(report_question)
            if calc:  # "hops that can be upgraded": a report's whole list is not the answer
                return self._selector_reply(
                    request, session_id, t0, "NO_MATCH",
                    f"I understood the question, but I can't do {calc} on NETIQ data yet, so I haven't shown any "
                    "records: they wouldn't match what you asked. Ask for the report itself, like 'MW capacity hops "
                    "in Bihar', and use the filter box above the table to narrow it down.",
                    filters={"circle": authorized_circle} if authorized_circle else None)
            if not any(c.operator in ("IS_EMPTY", "IS_NOT_EMPTY") for c in conds) and not _KNOWLEDGE_QUESTION.search(report_question) and (
                    unknown := no_such_list(report_question)):  # "sites that don't have boards": never every site instead
                return self._selector_reply(request, session_id, t0, "NO_MATCH", unknown,
                                            filters={"circle": authorized_circle} if authorized_circle else None)
            sel = default_report_selector.select_report(report_question)
            if sel.domain_choice:
                ready = [c for c in sel.candidate_ids if _can_fetch(c, "*" in {p.strip() for p in permitted_circles})]
                if not ready:  # neither can be fetched: asking "which one?" would only lead to a refusal
                    names = " or ".join(f"'{self._get_report_meta(c).get('name') or c}'" for c in sel.candidate_ids)
                    return self._selector_reply(
                        request, session_id, t0, "NO_MATCH",
                        f"I can't show {names} for your circles yet: the live check hasn't confirmed that NETIQ "
                        "limits them to your circles. Users who may see every circle can already see them.",
                        filters={"circle": authorized_circle} if authorized_circle else None)
                if len(ready) == 1:  # only one of RAN and MW/UBR can be fetched: no question to ask
                    sel = ReportSelectionResult(status="MATCH", report_id=ready[0], candidate_ids=ready)
                elif _WANTS_BOTH.search(report_question) and agg:  # both, counted by the same column
                    if conds or set(agg.by) & set(PERIODS):
                        return self._selector_reply(request, session_id, t0, "NO_MATCH", "With a date or a condition I can count "
                                                    "one of them at a time. Please ask for RAN or for MW.")
                    return await self._aggregate_reply(
                        request=request, user=user, session_id=session_id, t0=t0, agg=agg, report_ids=sel.candidate_ids,
                        circle=authorized_circle, asked_circles=[], filters={}, column_filters=[], question=report_question,
                        permitted_circles=permitted_circles, roles=roles)
                elif _WANTS_BOTH.search(report_question):
                    return await self._counts_for_each(
                        request, user, session_id, t0, sel.candidate_ids, authorized_circle, permitted_circles, roles,
                        conds, report_question, prior_ctx.pending_original_question
                        if self.enable_hybrid_nlu and prior_ctx and prior_ctx.pending_original_question else report_question)
            report_id = sel.report_id
            rep_meta = self._get_report_meta(report_id) if report_id else {}
            # No report can be fetched for it and it doesn't ask for records: document retrieval answers, and its
            # relevance gate rejects unsupported questions. When nothing matched, only "which sites..." / "this node"
            # count as asking for records: off-topic questions often name a city or a number too.
            # It answers a question we asked about a report request, or it asks for an Excel file: both want records
            if report_question != query or agg or (nlu_intent_res is not None and nlu_intent_res.intent == IntentCategory.EXPORT):
                asks_for_data = True
            elif sel.status == "NO_MATCH":
                asks_for_data = bool(_REPORT_DATA_REQUEST.search(report_question)
                                     or _DEICTIC_DATA_REQUEST.search(report_question)
                                     or _ASKS_FOR_A_REPORT.search(report_question))
            else:  # report words alone ("site inventory") ask for records too, when we ask RAN or MW/UBR
                asks_for_data = _asks_for_data(report_question, requested_circle or extracted_circles) or (
                    sel.domain_choice and not _ASKS_ABOUT.search(report_question))
            guess = _did_you_mean(report_question) if sel.status == "NO_MATCH" and followup_report is None and (
                _asks_for_data(report_question, requested_circle or extracted_circles)
                or not _ASKS_ABOUT.search(report_question)) else None
            if guess:  # "what is the count of enob report": a word we don't know, close to a report's words
                return self._ask_did_you_mean(request, user, session_id, t0, report_question, guess, nlu_intent_res)
            if (sel.status != "MATCH" or _unavailable_reason(report_id, rep_meta)) and not asks_for_data:
                return await self._handle_knowledge(request, user, session_id, t0)
            refusal = None if report_id == "STITCHING_END_TO_END_SERVICE_REPORT" and stitching_page.score_asked(
                report_question)[0] or report_id in ("DASH_NEW_SITES", "DASH_REMOVED_SITES") else _rule_refusal(
                report_question)  # a business word NETIQ can't give: never another report (these two are NETIQ's own lists of it)
            if refusal:
                return self._selector_reply(request, session_id, t0, "NO_MATCH", refusal,
                                            filters={"circle": authorized_circle} if authorized_circle else None)
            if sel.status != "MATCH":
                reply = self._no_single_report(request, session_id, t0, sel)
                if reply.status == "AMBIGUOUS":
                    self._remember_question_asked(user.username, session_id, report_question, reply.answer)
                return reply

        named = sorted(set(extracted_circles) | set(nlu_intent_res.entities.circles if nlu_intent_res else []))
        # "ghost nodes in PB and HR": each circle asked on its own and joined (never one call for every circle);
        # "next page" brings them back in the filters. Every named circle was checked against the user's above.
        asked_circles = [] if authorized_circle else (
            named if len(named) > 1 else list((request.filters or {}).get("circles") or []))

        names = [header for _, header in screen_columns(report_id)] if _EMPTY_RECORDS.search(report_question) else []
        if names and not any(c.operator in ("IS_EMPTY", "IS_NOT_EMPTY") for c in conds) and not _COLUMN_COUNT_REQUEST.search(report_question):
            example, named_report = next((n for n in names if n.lower() in ("site id", "node id")), names[0]), rep_meta.get("name") or report_id
            return self._selector_reply(
                request, session_id, t0, "AMBIGUOUS",
                f"Which column should be empty? {named_report} has {', '.join(names[:12])}{f' and {len(names) - 12} more' if len(names) > 12 else ''}. "
                f"For example, ask '{named_report} where {example} is empty'.", report_id=report_id,
                filters={"circle": authorized_circle} if authorized_circle else None)

        # Column names are report metadata, not a request for the first page of live data.
        # "under created date column total count of 20 Oct 2026" has a condition: it asks for records.
        if _asks_column_names(report_question) and not conds:
            try:
                column_rows = [{"columnName": header, "field": field} for field, header in screen_columns(report_id)]
                if column_rows:
                    column_report_name = rep_meta.get("name") or report_id
                    more, not_sent = await self._columns_sent(report_id, authorized_circle, permitted_circles, column_rows,
                                                              request.request_id)
                    column_rows = [r for r in column_rows if r["field"] not in not_sent]
                    answer = f"{column_report_name} has {len(column_rows)} columns: {', '.join(r['columnName'] for r in column_rows)}."
                    if more:  # a newer NETIQ sends columns this list doesn't have yet ("Serving Plane")
                        column_rows += more
                        answer += (f" NETIQ also sends {', '.join(r['columnName'] for r in more)}." if len(more) <= 8 else
                                   f" NETIQ also sends {len(more)} more fields that its screen doesn't list; they are at the end "
                                   "of the table.")
                    default_result_store.update_session(
                        session_id=session_id, owner_username=user.username,
                        user_question=request.query, assistant_answer=answer,
                        report_id=report_id, report_name=column_report_name,
                        circle=authorized_circle,
                    )
                    col_meta = [ColumnMeta(field="columnName", label="Column Name"),
                                ColumnMeta(field="field", label="Field")]
                    return ChatResponse(
                        request_id=request.request_id, session_id=session_id, status="SUCCESS",
                        intent="REPORT", agent="REPORT_SELECTOR", answer=answer,
                        report_id=report_id, applied_filters={"circle": authorized_circle} if authorized_circle else {},
                        table=TablePayload(columns=col_meta, rows=column_rows,
                            pagination=ReportPagination(page=0, size=len(column_rows),
                                returnedRecords=len(column_rows), totalRecords=len(column_rows), hasNext=False)),
                        structured_data=column_rows, mode=settings.netiq_api_mode.value,
                        execution_time_ms=int((time.perf_counter() - t0) * 1000),
                    )
            except (OSError, ValueError, KeyError):
                log.exception("report_column_metadata_unavailable", extra={"report_id": report_id})

        id_note = ""
        ids_in = ((load_report_definition(report_id) or {}).get("api") or {}).get("ids_in_report")
        if ids_in and any(kind_of_id(c) for c in conds):  # "MW capacity hops of UP5678": the link report finds it
            id_note = f" NETIQ can't look up one ID in '{rep_meta.get('name') or report_id}', so this is from its link report."
            report_id, rep_meta = ids_in, self._get_report_meta(ids_in)
        unavailable = self._unavailable_reply(request, session_id, t0, report_id, rep_meta, authorized_circle)
        if unavailable:
            return unavailable
        refusal = _filter_refusal(report_id, rep_meta.get("name") or report_id,
                                  nlu_intent_res.entities if nlu_intent_res else None, report_question)
        if refusal:
            return self._selector_reply(request, session_id, t0, "NO_MATCH", refusal, report_id=report_id,
                                        filters={"circle": authorized_circle} if authorized_circle else None)

        # 7. Plan the call, check the plan, then make exactly the call that was checked
        report_name = rep_meta.get("name") or report_id
        column_filters, date_note = carried, id_note
        if len(conds) == 1 and is_today(conds[0]) and not date_columns(load_report_definition(report_id)):
            # "today's network change summary": a summary has no dates, and its latest numbers are today's
            conds, date_note = [], " This is NETIQ's latest data: the report has no dates, so I can't limit it to today."
        # not for the stitching report (`report_filters` below reads all of its question) or a report of one ID ("site map of AB1234")
        reads_it_itself = report_id == "STITCHING_END_TO_END_SERVICE_REPORT" or ((load_report_definition(report_id) or {}).get("api") or {}).get("id_param")
        left_over = None if page is not None or one_site or carried or stitch or reads_it_itself else unplaced_value(report_question)
        if left_over and left_over[1].lower() not in f"{report_id} {report_name}".lower():  # never every record instead
            return self._selector_reply(request, session_id, t0, "NO_MATCH", _left_over_reply(report_id, report_name, *left_over, conds),
                                        report_id=report_id, filters={"circle": authorized_circle} if authorized_circle else None)
        if conds and report_id != "STITCHING_END_TO_END_SERVICE_REPORT":  # stitching: its own filter, below
            column_filters, refusal = _condition_filters(report_id, report_name, conds)
            if refusal:
                return self._selector_reply(request, session_id, t0, "NO_MATCH", refusal, report_id=report_id,
                                            filters={"circle": authorized_circle} if authorized_circle else None)
            if date_alone:  # "cabinets where vendor is X", then "for 20 Oct": the first condition stays, a new date or
                #             ID takes the place of the old one
                kinds = {(bool(f.get("id")), bool(f.get("date"))) for f in column_filters}
                column_filters = [f for f in session_state.last_filters.get("columns") or []
                                  if (bool(f.get("id")), bool(f.get("date"))) not in kinds] + column_filters
        if any(f.get("id") for f in column_filters):  # the ID is asked as NETIQ's search or an ID column
            nlu_filters = {k: v for k, v in nlu_filters.items() if k not in ("site_ids", "node_ids", "cell_ids")}
        if stitch or one_site:  # the question was read by stitching_page
            nlu_filters = {}
        # NLU filters first, so the request's own filters win; the plan check drops any the report does not support
        filters = {k: v for k, v in {**nlu_filters, **(request.filters or {})}.items() if k not in _ROUTING_KEYS}
        if authorized_circle:
            filters["circle"] = authorized_circle
        if report_id == "STITCHING_END_TO_END_SERVICE_REPORT":  # NETIQ's own stitching filter
            netiq, left, refusal = stitching_page.report_filters(report_question, conds)
            if followup_report and followup_report == session_state.last_report_id:  # "what about Kerala": the same status
                netiq = {**{k: session_state.last_filters[k] for k in ("stitchingStatus", "planeType", "minConfidenceScore", "maxConfidenceScore",
                                                                      "drillType") if session_state.last_filters.get(k)}, **netiq}
            if left and not refusal:  # "where gateway IP is 10.1.1.1": a column of the report
                column_filters, refusal = _condition_filters(report_id, report_name, left)
            if refusal:
                return self._selector_reply(request, session_id, t0, "NO_MATCH", refusal, report_id=report_id,
                                            filters={"circle": authorized_circle} if authorized_circle else None)
            if over := stitching_page.link_filter(report_question):  # "stitched paths over UBR"
                column_filters = [*column_filters, over]
            filters.update(netiq)
            if site := filters.get("site_ids") or stitching_page.one_id(report_question):
                filters["site_ids"] = site[0] if isinstance(site, list) and len(site) == 1 else site  # NETIQ searches one site

        # Circle-wise / all-authorized-circle totals are calculated from one NETIQ total per
        # circle. A page's row count is never substituted for the backend total.
        if not agg and _CIRCLE_WISE_COUNT.search(report_question) and _ASKS_HOW_MANY.search(report_question):
            agg = Aggregation(by=("circle",), overall=True)
        if agg:
            return await self._aggregate_reply(
                request=request, user=user, session_id=session_id, t0=t0, agg=agg, report_ids=[report_id],
                circle=authorized_circle, asked_circles=asked_circles, filters=filters, column_filters=column_filters,
                permitted_circles=permitted_circles, roles=roles, question=report_question, note=date_note + count_note)
        if _COLUMN_COUNT_REQUEST.search(report_question):
            return await self._column_count_reply(
                request=request, user=user, session_id=session_id, report_id=report_id,
                report_name=report_name, circle=authorized_circle, filters=filters,
                permitted_circles=permitted_circles, t0=t0, circles=asked_circles, column_filters=column_filters,
            )
        # "only node id and node name of ghost nodes": just those columns; "next page" brings them in the filters
        shown_columns = (_picked_columns(report_question, report_id)
                         or list((request.filters or {}).get("show_columns") or []))
        pagination = request.pagination or {}
        step = ExecutionStep(step_id="step_1", tool="report_retrieval", report_id=report_id, parameters={
            "circle": authorized_circle, "filters": filters,
            "page": pagination.get("page", 0), "size": pagination.get("size", self.retrieval.default_page_size),
        })
        try:
            plan = self._checked_plan(PlanIntent.REPORT_QUERY, authorized_circle, [step], user, permitted_circles, roles)
            params = plan.steps[0].parameters
            applied_filters, page_num, page_size = params["filters"], params["page"], params["size"]
            report_query = ReportQuery(
                report_id=report_id,
                circle=authorized_circle,
                filters=applied_filters,
                page=page_num,
                size=page_size,
                column_filters=column_filters,
                columns=shown_columns,
                circles=asked_circles,
                skip_failed_circles=True,
            )
            if column_filters:  # kept with the answer: "next page" and "now for Delhi" ask with them again
                applied_filters = {**applied_filters, "columns": column_filters}
            if shown_columns:
                applied_filters = {**applied_filters, "show_columns": shown_columns}
            if asked_circles:
                applied_filters = {**applied_filters, "circles": asked_circles}
            page_result = await self.retrieval.get_single_page(
                query=report_query,
                user_permitted_circles=permitted_circles,
                correlation_id=request.request_id,
            )
            if not page_result.data and (spelled := await self._as_netiq_spells(report_query, permitted_circles, request.request_id)):
                again = await self.retrieval.get_single_page(
                    query=report_query.model_copy(update={"column_filters": spelled}),
                    user_permitted_circles=permitted_circles, correlation_id=request.request_id)
                if again.data:
                    page_result, column_filters = again, spelled
                    applied_filters = {**applied_filters, "columns": spelled}
        except _REPORT_ERROR_TYPES as err:
            reply = self._report_error(err, request, session_id, report_id, report_name, t0, column_filters=column_filters)
            if isinstance(err, CircleRequiredError):  # the next short reply ("DL") answers it
                self._remember_question_asked(user.username, session_id, report_question, reply.answer)
            return reply

        # Optional grouping if asked "grouped by vendor"
        rows = list(page_result.data)
        group_summary_metrics: list[MetricCard] = []
        if "grouped by vendor" in q_lower and rows and any("vendor" in r for r in rows):
            counts: dict[str, int] = {}
            for r in rows:
                v = str(r.get("vendor") or "Unknown")
                counts[v] = counts.get(v, 0) + 1
            rows = [{"vendor": v, "recordCount": c} for v, c in sorted(counts.items(), key=lambda x: -x[1])]
            group_summary_metrics.append(MetricCard(label="Distinct Vendors", value=len(rows)))

        if page_result.failed_circles:  # "how many are there?" and the Excel file name them too
            applied_filters = {**applied_filters, "missing_circles": page_result.failed_circles}
        if report_id in (stitching_page.SUMMARY, stitching_page.BOQ):
            answered = [c for c in joined_circles(authorized_circle, permitted_circles, asked_circles) if c not in page_result.failed_circles]
            if len(answered) == len(rows) > 1:  # one row for each circle: NETIQ's own row doesn't say which
                rows = [{"circle": circle_name(c), **r} for c, r in zip(answered, rows)]
        if stitch:
            rows = stitching_page.table(stitch, rows)
        columns = _build_columns(rows, None if report_id in (dashboard.RAN, dashboard.TXN) else report_id,
                                 [f["field"] for f in column_filters], bool(shown_columns))
        if report_id in (stitching_page.SUMMARY, stitching_page.BOQ) and "circle" in (rows or [{}])[0]:
            columns = [ColumnMeta(field="circle", label="Circle"), *(c for c in columns if c.field != "circle")]
        total_records = page_result.pagination.totalRecords if page_result.pagination.totalRecords is not None else len(rows)

        metrics = [
            MetricCard(label="Returned Records", value=len(rows)),
            MetricCard(label="Total Records", value=total_records),
            *group_summary_metrics,
        ]

        domain = rep_meta.get("domain") or page_result.domain
        source_ref = SourceReference(
            reportId=report_id,
            reportName=report_name,
            circle=page_result.circle or authorized_circle,
            domain=domain,
            dataVersion=page_result.source.dataVersion,
            dataAsOf=page_result.source.dataAsOf,
            mode=page_result.source.mode.value,
        )

        saved = default_result_store.save_result(
            owner_username=user.username,
            report_id=report_id,
            report_name=report_name,
            circle=source_ref.circle,
            domain=domain,
            columns=columns,
            rows=rows,
            sources=[source_ref],
            applied_filters=applied_filters,
            data_version=source_ref.dataVersion,
            data_as_of=source_ref.dataAsOf,
            mode=source_ref.mode,
            total_records=total_records,
            has_next=page_result.pagination.hasNext,
        )

        failed = page_result.failed_circles
        where = _where(source_ref.circle, permitted_circles, asked_circles, failed)
        title = _txn_title(report_name, applied_filters)  # "Txn → UBR - Port Inventory" when one Txn type was asked
        vendor = applied_filters.get("vendor")
        only = _only(applied_filters, column_filters)
        if report_id == "STITCHING_END_TO_END_SERVICE_REPORT" and isinstance(applied_filters.get("technology"), str):
            only = f" (only {applied_filters['technology']})" + only
        if shown_columns:
            only += f" (only {_column_headers(report_id, shown_columns)})"
        n = total_records if total_records is not None else len(rows)
        shown = _shown_rows(page_num, page_size, len(rows))
        typed = [f for f in column_filters
                 if f["operator"] == "EQUALS" and not f.get("date") and not _NUMBER.fullmatch(str(f["value"]))]
        if not rows:
            answer = (f"I found no records in {title}{where}{only}. "
                      + (f"NETIQ matches {typed[0]['header']} letter for letter: check the spelling as NETIQ shows it." if typed else
                         _search_tip(report_id) if any(f.get("id") for f in column_filters) else
                         _try_another_date(report_id, column_filters) if any(f.get("date") for f in column_filters) else
                         "Try it without the vendor, or for another circle." if vendor else
                         "Try another circle or a related report."))
        elif said := stitch and stitching_page.words(stitch, title, where, rows, request.query, _every_circle(permitted_circles, roles)) or (
                one_site and stitching_page.one_site(request.query, one_site, rows, n > len(rows))):
            answer = said
        elif total_records is not None and _ASKS_HOW_MANY.search(report_question):
            answer = (f"Here's {title}{where}{only}: {total_records:,} figures." if report_id in (dashboard.RAN, dashboard.TXN) else
                      f"There is 1 record in {title}{where}{only}. Here it is." if total_records == 1 else
                      f"There are {total_records:,} records in {title}{where}{only}. "
                      + (f"Here are {shown}." if total_records > len(rows) else "Here they are."))
        elif n > len(rows):
            things = "figures" if report_id in (dashboard.RAN, dashboard.TXN) else "records"
            answer = f"Here's {title}{where}{only}: {n:,} {things} in total. Showing {shown} below."
        elif _only_zeros(rows):  # 16 Dec server: the daily change summary was all zeros, shown as if it were data
            answer = (f"Every number in {title}{where}{only} is 0: NETIQ has no data for it yet. "
                      "Please check on the NETIQ screen, or ask the NETIQ team when it will be filled.")
        elif n == 1:  # a summary, a site map: one row needs no count
            answer = f"Here's {title}{where}{only}."
        else:
            thing = "figure" if report_id in (dashboard.RAN, dashboard.TXN) else "record"
            answer = f"Here's {title}{where}{only}: {n:,} {thing}{'' if n == 1 else 's'}."
        if rows and _ASKS_TYPES.search(report_question):  # the record count is not the number of types
            answer = (f"I can't count the different types yet. {title}{where}{only} has {n:,} records; "
                      f"here are {shown}.")
        if rows and report_id == "STITCHING_END_TO_END_SERVICE_REPORT" and _ASKS_HOW_MANY.search(report_question):
            answer += stitching_page.HOPS_NOTE + stitching_page.best_status_note(applied_filters.get("stitchingStatus"))
        if report_id == "STITCHING_END_TO_END_SERVICE_REPORT" and _WHY.search(report_question) and any(r.get("remarks") for r in rows):
            answer += " The Remarks column says why."
        if rows and page_result.vendor_totals and None not in page_result.vendor_totals.values():
            answer += " " + ", ".join(f"{v} {n:,}" for v, n in page_result.vendor_totals.items()) + "."
        answer += date_note + count_note + _missing(failed)
        if rows and any(f.get("date") for f in column_filters):
            note = ((load_report_definition(report_id) or {}).get("api") or {}).get("date_filter_note")
            answer += f" Note: {note}" if note else ""
        if rep_meta.get("answer_says"):  # said in the answer itself, e.g. "LAC is a 2G value" (catalog.yaml)
            answer = f"{answer} {rep_meta['answer_says']}"

        warnings: list[str] = list(plan.warnings)  # e.g. a filter this report does not support
        if source_ref.mode == "MOCK":
            warnings.append("MOCK mode active: data is served from offline synthetic test fixtures.")
        if not source_ref.dataAsOf:
            warnings.append("Data date unavailable from source.")
        if page_result.status == ReportStatus.PARTIAL and not failed:
            warnings.append(_PARTIAL_NOTE)
        warnings.extend(_no_data_notes(report_question))
        if rep_meta.get("answer_note"):  # what this report's numbers really cover (configs/reports/catalog.yaml)
            warnings.append(rep_meta["answer_note"])

        ResponseVerifier.verify_provenance_honesty(answer, source_ref.mode)
        evidence_item = ResponseVerifier.create_evidence_from_page(page_result)

        default_result_store.update_session(
            session_id=session_id,
            owner_username=user.username,
            user_question=request.query if stitch or one_site else query,  # the next question ("and partial?") reads it
            assistant_answer=answer,
            report_id=report_id,
            report_name=report_name,
            circle=source_ref.circle,
            domain=domain,
            result_id=saved.result_id,
            filters=applied_filters,
            page=page_num,
        )

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        return ChatResponse(
            request_id=request.request_id,
            session_id=session_id,
            result_id=saved.result_id,
            status=page_result.status.value,
            intent="REPORT",
            agent="REPORT_AGENT",
            answer=answer,
            metrics=metrics,
            table=TablePayload(
                columns=columns,
                rows=rows,
                pagination=ReportPagination(
                    page=page_num,
                    size=page_size,
                    returnedRecords=len(rows),
                    totalRecords=total_records,
                    hasNext=page_result.pagination.hasNext,
                ),
            ),
            sources=[source_ref],
            export=ExportInfo(available=True, resultId=saved.result_id, formats=["XLSX"]),
            execution_time_ms=elapsed_ms,
            warnings=warnings,
            structured_data=rows,
            report_id=report_id,
            applied_filters=applied_filters,
            source_api=page_result.source.endpoint,
            evidence=[evidence_item],
            data_version=source_ref.dataVersion,
            data_freshness=source_ref.dataAsOf,
            mode=source_ref.mode,
            pagination=page_result.pagination,
            limitations=warnings,
        )

    async def _counts_for_each(
        self, request: ChatRequest, user: UserContext, session_id: str, t0: float, report_ids: list[str],
        circle: str | None, permitted_circles: list[str], roles: list[str], conds: list[ColumnCondition],
        report_question: str, asked_question: str,
    ) -> ChatResponse:
        """'Both' to "RAN, MW/UBR, or both?": each report's total from NETIQ and their sum. One page of each.
        Lists of name and count (audit insights) are shown together instead: a sum of their rows means nothing."""
        lists = all(((load_report_definition(r) or {}).get("response_mapping") or {}).get("entry_columns")
                    for r in report_ids)
        parts, metrics, total, rows = [], [], 0, []
        for rid in report_ids:
            name = self._get_report_meta(rid).get("name") or rid
            column_filters, refusal = _condition_filters(rid, name, conds) if conds else ([], None)
            if refusal:
                parts.append(refusal)
                continue
            step = ExecutionStep(step_id="step_1", tool="report_retrieval", report_id=rid, parameters={
                "circle": circle, "filters": {"circle": circle} if circle else {},
                "page": 0, "size": self.retrieval.default_page_size})
            try:
                params = self._checked_plan(PlanIntent.REPORT_QUERY, circle, [step], user, permitted_circles,
                                            roles).steps[0].parameters
                page = await self.retrieval.get_single_page(
                    query=ReportQuery(report_id=rid, circle=circle, filters=params["filters"], page=0, size=params["size"],
                                      column_filters=column_filters),
                    user_permitted_circles=permitted_circles, correlation_id=request.request_id)
            except CircleRequiredError as err:  # the next short reply ("bihar") answers it, still for both
                reply = self._report_error(err, request, session_id, rid, name, t0)
                self._remember_question_asked(user.username, session_id, report_question, reply.answer)
                return reply
            except _REPORT_ERROR_TYPES as err:
                log.warning("report_call_failed", extra={"report_id": rid, "error_type": type(err).__name__,
                                                         "request_id": request.request_id})
                parts.append(f"'{name}': I couldn't get it right now.")
                continue
            if lists:
                rows += [{"domain": self._get_report_meta(rid).get("domain") or rid, **row} for row in page.data]
                continue
            n = page.pagination.totalRecords if page.pagination.totalRecords is not None else len(page.data)
            total += n
            only = f" where {' and '.join(describe(f) for f in column_filters)}" if column_filters else ""
            parts.append(f"'{name}'{only}: {n:,} record{'' if n == 1 else 's'}.")
            metrics.append(MetricCard(label=name, value=n))
        where = _where(circle, permitted_circles)
        if lists:
            names = " and ".join(f"'{self._get_report_meta(r).get('name') or r}'" for r in report_ids)
            answer = " ".join([f"Here are {names}{where} together.", *parts])
        else:
            metrics.append(MetricCard(label="Total", value=total))
            answer = ("I can't count the different types yet. " if _ASKS_TYPES.search(report_question) else "") \
                + f"Records{where}: " + " ".join(parts) + f" Total: {total:,} records. Name one of them to see its records."
        default_result_store.update_session(session_id=session_id, owner_username=user.username,
                                            user_question=request.query, assistant_answer=answer)
        self._remember_question_asked(user.username, session_id, asked_question, answer)  # "mw" then opens that one
        return ChatResponse(
            request_id=request.request_id, session_id=session_id, status="SUCCESS", intent="REPORT",
            agent="REPORT_AGENT", answer=answer, metrics=metrics, applied_filters={"circle": circle} if circle else {},
            table=TablePayload(columns=_build_columns(rows), rows=rows) if rows else None, structured_data=rows or None,
            mode=settings.netiq_api_mode.value, execution_time_ms=int((time.perf_counter() - t0) * 1000),
        )

    async def _my_circles_reply(self, request: ChatRequest, user: UserContext, session_id: str, query: str,
                                permitted_circles: list[str], t0: float) -> ChatResponse:
        """The circles this login may see. "Why can't I see all circles?" first gets the documents' answer (circle
        access goes by role), then the user's circles."""
        yours, count, every = _my_circles(permitted_circles, user.is_admin)
        if _WHY.search(query):
            reply = await self._handle_knowledge(request, user, session_id, t0)
            return reply.model_copy(update={"answer": f"{reply.answer} {yours}"})
        answer = yours if every else (
            f"{yours} Which circles you see depends on your NETIQ role; a NETIQ administrator can give you more.")
        default_result_store.update_session(session_id=session_id, owner_username=user.username,
                                            user_question=request.query, assistant_answer=answer)
        return ChatResponse(
            request_id=request.request_id, session_id=session_id, status="SUCCESS", intent="KNOWLEDGE",
            agent="KNOWLEDGE_AGENT", answer=answer, metrics=[MetricCard(label="Your Circles", value=count)],
            mode=settings.netiq_api_mode.value, execution_time_ms=int((time.perf_counter() - t0) * 1000))

    async def _handle_knowledge(
        self,
        request: ChatRequest,
        user: UserContext,
        session_id: str,
        t0: float,
        asked: str | None = None,
    ) -> ChatResponse:
        """An answer from the documents. `asked`: the question in the documents' words, when the user's own words miss it."""
        typed = request.query
        if asked:
            request = request.model_copy(update={"query": asked, "history": None})
        history = request.history or None  # the chat route sends it for a follow-up only (session history policy)
        if not history:  # a caller that sends none (/v1/chat): the same follow-up rule, on this chat's own turns
            turns = [SimpleNamespace(role=m.get("role", "user"), content=m.get("content", ""), meta={})
                     for m in default_result_store.get_or_create_session(session_id, user.username).messages]
            followup = history_for_question(request.query, turns)
            history = followup if followup != NO_HISTORY else None
        try:
            # The search is CPU work (embedding, reranker); in a worker thread it no longer blocks the server
            # for everyone else while it runs.
            top_docs = await asyncio.to_thread(_load_knowledge_docs, _search_text(request.query, history), 5)
        except Exception as exc:
            # Details stay in the log; the user gets a plain message (setup: run `python -m scripts.ingest_knowledge`).
            log.warning("knowledge_index_unavailable", extra={"error_type": type(exc).__name__, "error_code": str(exc)[:80]})
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            return ChatResponse(
                request_id=request.request_id,
                session_id=session_id,
                status="KNOWLEDGE_INDEX_UNAVAILABLE",
                intent="KNOWLEDGE",
                agent="KNOWLEDGE_AGENT",
                answer=_NO_SEARCH,
                mode=settings.netiq_api_mode.value,
                execution_time_ms=elapsed_ms,
            )

        if not top_docs:
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            return ChatResponse(
                request_id=request.request_id,
                session_id=session_id,
                status="NO_MATCH",
                intent="KNOWLEDGE",
                agent="KNOWLEDGE_AGENT",
                answer=_NOT_IN_DOCS,
                mode=settings.netiq_api_mode.value,
                execution_time_ms=elapsed_ms,
            )

        # Deterministic threshold check first, then LLM if available, with safe grounded fallback
        det_sev, det_rule = default_knowledge_agent.evaluate_threshold_rule(
            request.query,
            "\n".join(d.content for d in top_docs),
        )
        status = "SUCCESS"
        try:
            k_ans = await default_knowledge_agent.answer_question(request.query, documents=top_docs, history=history)
            answer_text = k_ans.answer
            cited = k_ans.cited_sources
            if k_ans.status in ("INSUFFICIENT_EVIDENCE", "REJECTED_UNSUPPORTED"):
                status = "NO_MATCH"  # a refusal is not a successful answer
                answer_text, cited = _NOT_IN_DOCS, []  # nothing found: no sources box either
        except Exception as exc:
            log.warning("knowledge_answer_generation_failed", extra={"error_type": type(exc).__name__})
            # The AI model did not answer (Ollama down or too slow): say so, and show the best passage.
            status = "ERROR"
            answer_text = (f"{_AI_DOWN}\n\n"
                           f"{(det_rule + '. ') if det_sev else ''}{_readable_excerpt(top_docs[0].content)}")
            cited = [top_docs[0].doc_id]
        # Users cannot open the documents, so the answer never names them; the sources list below keeps them.
        answer_text = _strip_document_references(answer_text, [d.doc_id for d in top_docs])
        if not answer_text:  # the answer was only a pointer into the documents ("see Section 22"), useless to the user
            return ChatResponse(
                request_id=request.request_id,
                session_id=session_id,
                status="NO_MATCH",
                intent="KNOWLEDGE",
                agent="KNOWLEDGE_AGENT",
                answer=_NOT_IN_DOCS,
                mode=settings.netiq_api_mode.value,
                execution_time_ms=int((time.perf_counter() - t0) * 1000),
            )

        sources = [
            SourceReference(
                reportId=None,
                reportName=d.title,
                domain=d.domain,
                mode=settings.netiq_api_mode.value,
                docId=d.doc_id,
            )
            for d in top_docs if d.doc_id in cited
        ]

        default_result_store.update_session(
            session_id=session_id,
            owner_username=user.username,
            user_question=typed,
            assistant_answer=answer_text,
        )

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        return ChatResponse(
            request_id=request.request_id,
            session_id=session_id,
            status=status,
            intent="KNOWLEDGE",
            agent="KNOWLEDGE_AGENT",
            answer=answer_text,
            sources=sources,
            mode=settings.netiq_api_mode.value,
            execution_time_ms=elapsed_ms,
        )

    async def _as_netiq_spells(self, query: ReportQuery, permitted_circles: list[str], request_id: str) -> list[dict[str, Any]] | None:
        """The same conditions with their values as NETIQ writes them ("failed" is "FAILED" there), when a question found
        nothing: NETIQ compares capitals too. None when no value has another spelling."""
        spelled = []
        for f in query.column_filters:
            value = f.get("value")
            if f["operator"] == "EQUALS" and not f.get("date") and isinstance(value, str) and value.upper() != value.lower():
                try:
                    near = await self.retrieval.get_single_page(query=query.model_copy(update={  # CONTAINS ignores capitals
                        "column_filters": [{**f, "operator": "CONTAINS"}], "columns": [], "page": 0}),
                        user_permitted_circles=permitted_circles, correlation_id=request_id)
                except _REPORT_ERROR_TYPES as err:  # the first answer stands: nothing found
                    log.info("value_spelling_not_checked", extra={"report_id": query.report_id, "error_type": type(err).__name__})
                    return None
                same = next((v for r in near.data if (v := str(r.get(f["field"]) or "")).lower() == value.lower()), None)
                f = {**f, "value": same or value.upper()}
            spelled.append(f)
        return spelled if spelled != list(query.column_filters) else None

    def _card_columns_reply(self, request: ChatRequest, user: UserContext, session_id: str, t0: float,
                            cards: list[tuple[str, str, str]]) -> ChatResponse:
        """The columns behind the cards of NETIQ's dashboards (`dashboard.columns_asked`), as its screen shows them."""
        lists = {name: card_columns(board, key) for name, board, key in cards}
        rows = [{**({"card": name} if len(lists) > 1 else {}), "columnName": header, "field": field}
                for name, columns in lists.items() for field, header in columns]
        if not lists:
            answer = ("Each audit issue opens its own report, with its own columns. Please name one, for example 'column names of "
                      "Duplicate IP' or 'column names of Missing Hardware'.")
        elif len(lists) <= 2:
            answer = " ".join(f"{name} has {len(columns)} columns: {', '.join(header for _, header in columns)}."
                              for name, columns in lists.items())
            if any("Discovery" in name for name in lists):
                answer += f" Every figure on {'this card' if len(lists) == 1 else 'a card'} opens a list with the same columns."
        else:
            answer = (f"These cards open a list of records: {', '.join(f'{name} ({len(columns)} columns)' for name, columns in lists.items())}. "
                      f"The table has the columns of each one. To see only one, ask for example 'column names of {next(iter(lists))}'.")
        default_result_store.update_session(session_id=session_id, owner_username=user.username,
                                            user_question=request.query, assistant_answer=answer)
        if not rows:
            return self._selector_reply(request, session_id, t0, "AMBIGUOUS", answer)
        return ChatResponse(
            request_id=request.request_id, session_id=session_id, status="SUCCESS", intent="REPORT", agent="REPORT_SELECTOR", answer=answer,
            table=TablePayload(
                columns=[*([ColumnMeta(field="card", label="Card")] if len(lists) > 1 else []),
                         ColumnMeta(field="columnName", label="Column Name"), ColumnMeta(field="field", label="Field")],
                rows=rows, pagination=ReportPagination(page=0, size=len(rows), returnedRecords=len(rows), totalRecords=len(rows), hasNext=False)),
            structured_data=rows, mode=settings.netiq_api_mode.value, execution_time_ms=int((time.perf_counter() - t0) * 1000))

    async def _columns_sent(self, report_id: str, circle: str | None, permitted_circles: list[str], listed: list[dict[str, str]],
                            request_id: str) -> tuple[list[dict[str, str]], set[str]]:
        """What a page of the running NETIQ's records says about our list of the report's columns: the fields it has that the
        list doesn't, and the `optional` columns it doesn't send (an older NETIQ). Nothing when it can't say. A page, not one
        record: NETIQ leaves out a field that is empty in a record."""
        one = circle or next((c for c in permitted_circles if "*" not in permitted_circles), None)
        try:
            page = await asyncio.wait_for(self.retrieval.get_single_page(
                ReportQuery(report_id=report_id, circle=one, filters={"circle": one} if one else {}, page=0, size=50),
                user_permitted_circles=permitted_circles, correlation_id=request_id), 30)
        except (*_REPORT_ERROR_TYPES, TimeoutError) as err:
            log.info("report_columns_not_checked", extra={"report_id": report_id, "error_type": type(err).__name__})
            return [], set()
        if page.source.mode.value != "LIVE" or not page.data:
            return [], set()
        def plain(name: str) -> str:
            return re.sub(r"[^a-z0-9]", "", name.lower())
        definition = load_report_definition(report_id) or {}
        mapping = definition.get("response_mapping") or {}
        aliases, fields = mapping.get("field_aliases") or {}, list(dict.fromkeys(k for row in page.data for k in row))
        sent = {plain(k) for k in fields}
        not_sent = set() if mapping.get("skips_empty_fields") else {
            f for c in definition.get("columns") or [] if c.get("optional") and (f := c.get("dto_accessor"))
            and not sent & {plain(f), plain(c.get("ui_column_id") or f)}}
        known = {plain(v) for r in listed for v in (r["field"].split(":")[-1], r["columnName"])} | {
            plain(v) for pair in aliases.items() for v in pair} | _NETIQ_INTERNAL
        return [{"columnName": _humanize_label(k), "field": k} for k in fields if plain(k) not in known], not_sent

    async def _column_count_reply(
        self, *, request: ChatRequest, user: UserContext, session_id: str, report_id: str,
        report_name: str, circle: str | None, filters: dict[str, Any],
        permitted_circles: list[str], t0: float, circles: list[str] = (), column_filters: list[dict[str, Any]] = (),
    ) -> ChatResponse:
        """Count non-empty values per report column over the retrieved dataset, marking truncation."""
        query = ReportQuery(report_id=report_id, circle=circle, filters=filters, page=0,
                            size=self.retrieval.default_page_size, circles=list(circles),
                            column_filters=list(column_filters))
        only = " where " + " and ".join(describe(f) for f in column_filters) if column_filters else ""
        if column_filters:
            filters = {**filters, "columns": list(column_filters)}
        exact: dict[str, int | None] = {}
        total = 0
        try:
            asked = [f for c in (load_report_definition(report_id) or {}).get("columns") or []
                     if (f := re.sub(r"^\[.*:\s*(\w+)\]$", r"\1", c.get("dto_accessor") or ""))]
            exact, total, dataset = await self.aggregator.filled(
                query, list(dict.fromkeys(asked)), user_permitted_circles=permitted_circles, correlation_id=request.request_id)
            if dataset.source.mode.value != "LIVE" or dataset.data and not exact:  # the sample data, or a report without a column list
                exact, dataset = {}, await self.retrieval.retrieve_bounded_dataset(
                    query, user_permitted_circles=permitted_circles, correlation_id=request.request_id)
        except CannotCountError:
            return self._selector_reply(request, session_id, t0, "NO_MATCH", f"NETIQ did not send a total for '{report_name}', "
                                        "and I will not guess one.", report_id=report_id)
        except _REPORT_ERROR_TYPES as err:
            return self._report_error(err, request, session_id, report_id, report_name, t0, column_filters=column_filters)

        if not dataset.data:
            return self._selector_reply(request, session_id, t0, "NO_MATCH",
                                        f"No records were returned for {report_name}{only}; column counts are unavailable.",
                                        report_id=report_id)
        field_labels: dict[str, str] = {}
        try:
            definition = load_report_definition(report_id)
            for col in definition.get("columns", []):
                field_name = str(col.get("dto_accessor") or col.get("ui_column_id") or "").strip()
                label = str(col.get("ui_header") or field_name).strip()
                if field_name:
                    field_labels.setdefault(field_name, label)
        except Exception:
            log.warning("report_column_metadata_unavailable", extra={"report_id": report_id})
        fields = list(dict.fromkeys(k for row in dataset.data for k in row))
        counts = count_non_null_by_column(dataset.data, fields)
        rows = [{"columnName": field_labels.get(item["column"], item["column"]),
                 "field": item["column"], "nonEmptyCount": item["nonEmptyCount"]} for item in counts]
        partial = dataset.status == ReportStatus.PARTIAL or dataset.pagination.hasNext
        note = (f" These figures cover only the {len(dataset.data):,} rows retrieved (NETIQ reports "
                f"{dataset.pagination.totalRecords:,} total); they are not full-report column totals."
                if partial and dataset.pagination.totalRecords is not None else
                " These figures cover only the retrieved rows; NETIQ did not provide a verified full-dataset total."
                if partial else " The dataset was fully retrieved.")
        answer = f"Non-empty value counts by column for {report_name}{only}: " + ", ".join(
            f"{r['columnName']}: {r['nonEmptyCount']:,}" for r in rows) + "." + note
        columns = [ColumnMeta(field="columnName", label="Column"),
                   ColumnMeta(field="field", label="Field"),
                   ColumnMeta(field="nonEmptyCount", label="Non-empty Values", type="integer")]
        if exact:  # every record of the report, counted by NETIQ
            partial = False
            rows = [{"columnName": field_labels.get(f, _humanize_label(f)), "field": f, "nonEmptyCount": n, "emptyCount": total - n}
                    for f, n in exact.items() if n is not None]
            skipped = [field_labels.get(f, _humanize_label(f)) for f, n in exact.items() if n is None]
            if not rows:
                return self._selector_reply(request, session_id, t0, "NO_MATCH", f"NETIQ can't count the columns of "
                                            f"'{report_name}', so I haven't given numbers.", report_id=report_id)
            where = _where(circle, permitted_circles, list(circles), [])
            answer = (f"{report_name}{where}{only} has {total:,} records. Records with a value in each column: "
                      + ", ".join(f"{r['columnName']} {r['nonEmptyCount']:,}" for r in rows) + "."
                      + (f" NETIQ can't count {_and(skipped)}." if skipped else ""))
            columns.append(ColumnMeta(field="emptyCount", label="Empty", type="integer"))
        source = SourceReference(
            reportId=report_id, reportName=report_name, circle=circle, domain=dataset.domain,
            dataVersion=dataset.source.dataVersion, dataAsOf=dataset.source.dataAsOf,
            mode=dataset.source.mode.value,
        )
        saved = default_result_store.save_result(
            owner_username=user.username, report_id=report_id, report_name=report_name,
            circle=circle, domain=dataset.domain, columns=columns, rows=rows, sources=[source],
            applied_filters=filters, data_version=dataset.source.dataVersion,
            data_as_of=dataset.source.dataAsOf, mode=dataset.source.mode.value,
            total_records=len(rows),
        )
        default_result_store.update_session(
            session_id=session_id, owner_username=user.username, user_question=request.query,
            assistant_answer=answer, report_id=report_id, report_name=report_name, circle=circle,
            domain=dataset.domain, result_id=saved.result_id, filters=filters,
        )
        warnings = [_PARTIAL_NOTE] if partial else []
        return ChatResponse(
            request_id=request.request_id, session_id=session_id, result_id=saved.result_id,
            status="PARTIAL" if partial else "SUCCESS", intent="REPORT", agent="REPORT_AGENT",
            answer=answer, metrics=[MetricCard(label="Columns Counted", value=len(rows)),
                                   MetricCard(label="Rows Analyzed", value=total if exact else len(dataset.data))],
            table=TablePayload(columns=columns, rows=rows,
                pagination=ReportPagination(page=0, size=len(rows), returnedRecords=len(rows),
                                            totalRecords=len(rows), hasNext=False)),
            sources=[source], export=ExportInfo(available=True, resultId=saved.result_id, formats=["XLSX"]),
            warnings=warnings, report_id=report_id, applied_filters=filters,
            mode=dataset.source.mode.value, structured_data=rows,
            execution_time_ms=int((time.perf_counter() - t0) * 1000),
        )

    async def _aggregate_reply(
        self, *, request: ChatRequest, user: UserContext, session_id: str, t0: float, agg: Aggregation, report_ids: list[str],
        circle: str | None, asked_circles: list[str], filters: dict[str, Any], column_filters: list[dict[str, Any]],
        permitted_circles: list[str], roles: list[str], question: str, note: str = "",
    ) -> ChatResponse:
        """Counts by a column, the top N, side by side and averages, worked out in Pandas on NETIQ's own numbers
        (src/tools/data_extraction/aggregation.py). `report_ids`: one report, or two set side by side (RAN and MW)."""
        report_id = report_ids[0]
        definition = load_report_definition(report_id) or {}
        api = definition.get("api") or {}
        report_name = self._get_report_meta(report_id).get("name") or report_id
        intent, agent = ("COMPARISON", "COMPARISON_AGENT") if agg.versus and agg.by != ("circle",) else ("REPORT", "REPORT_AGENT")
        access = {"user_permitted_circles": permitted_circles, "correlation_id": request.request_id}
        base = {k: v for k, v in filters.items() if k != "circle"}
        by_circle = agg.by == ("circle",)

        def say_no(text: str, status: str = "NO_MATCH") -> ChatResponse:
            return self._selector_reply(request, session_id, t0, status, text, report_id=report_id,
                                        filters={"circle": circle} if circle else None)

        # What can't be counted is said before any call
        if api.get("paged") is False or (definition.get("response_mapping") or {}).get("entry_columns"):
            return say_no(f"'{report_name}' holds ready-made numbers, not a list of records, so there is nothing to count or "
                          "compare in it. Ask for it as it is and I'll show you its numbers.")
        if ("circle" in agg.by or agg.versus == ("circle",)) and api.get("circle_filter") is False:
            return say_no(f"NETIQ doesn't split '{report_name}' by circle, so I can't count it circle by circle.")
        if len(agg.by) > 1:
            return say_no(f"I can count by one column at a time. Ask for '{report_name}' by {agg.by[0]} or by {agg.by[1]}.")
        if agg.by and agg.figure:
            return say_no(f"I can rank by the number of records only, not by {agg.figure}. "
                          f"Ask for example 'top {agg.limit or 5} {agg.by[0]}s by {report_name}'.")
        if not (agg.by or agg.versus or agg.figure or agg.rows_by):
            return say_no(f"Top {agg.limit} of what? For example 'top {agg.limit} vendors by MW nodes' or 'top {agg.limit} "
                          "circles by ghost nodes'.", "AMBIGUOUS")
        period = agg.by[0] if agg.by and agg.by[0] in PERIODS else None
        if period:  # "month wise": between the question's dates, or the last 12 months
            when, column_filters, why, usual = _period_asked(definition, report_name, period, column_filters, request.query)
            if why:
                return say_no(why)
            note = usual + note
        said, column = agg.figure or agg.rows_by or (agg.by[0] if agg.by and not (by_circle or period) else None), None
        if said == "vendor" and report_ids == ["RAN_SITE_INVENTORY"]:  # "which vendor has the most RAN sites"
            note += " NETIQ's site report has no vendor, so these are RAN nodes, not sites."
            report_id, report_ids = "RAN_NODE_INVENTORY", ["RAN_NODE_INVENTORY"]
            definition = load_report_definition(report_id) or {}
            api, report_name = definition.get("api") or {}, self._get_report_meta(report_id).get("name") or report_id
        fields: list[str] = []  # the column's own name in each report
        for rid in report_ids if said else []:
            found, why = split_column(load_report_definition(rid) or {}, said, question)
            if not found:
                return say_no(why, "AMBIGUOUS" if why.endswith("?") else "NO_MATCH")
            column, fields = column or found, [*fields, found["field"]]

        # The circles counted one by one: the ones the question names, else all the user may see
        permitted = {str(c).strip().upper() for c in permitted_circles if c}
        every = "*" in permitted or bool({"admin", "superuser"} & {r.lower() for r in roles})
        circles = list(asked_circles) or ([circle] if circle else sorted(
            CANONICAL_GEOGRAPHIC_CIRCLES if every else permitted & set(CANONICAL_GEOGRAPHIC_CIRCLES)))
        if not circles:
            return say_no("Your NETIQ login has no geographic circles available for this count.")
        if agg.versus == ("circle",) and len(circles) < 2:
            return say_no("Which circles should I compare? Please name two, for example 'in Punjab and Kerala'.", "AMBIGUOUS")

        # What stands side by side: (label, report, circle, joined circles, filters)
        kind, sides = None, [("", report_id, circle, asked_circles, base)]
        if len(report_ids) > 1:
            kind, sides = "report", [((self._get_report_meta(r).get("name") or r).split(" - ")[0], r, circle, asked_circles, base)
                                     for r in report_ids]
        elif agg.versus == ("circle",):
            if len(circles) > 6:
                return say_no("I can put up to 6 circles side by side. Please name them, for example 'in Punjab and Kerala'.")
            kind, sides = "circle", [(circle_name(c), report_id, c, [], base) for c in circles]
        elif agg.versus and set(agg.versus) <= {"MW", "UBR", "ALL"} and _TXN_NAME.match(report_name):
            base.pop("technology", None)
            kind, sides = "type", [(t, report_id, circle, asked_circles, {**base, **({"technology": t} if t != "ALL" else {})})
                                   for t in agg.versus]
        elif agg.versus and agg.versus[0] in VENDORS and api.get("vendor_filter") is not True:
            # NETIQ's vendor filter isn't checked for this report: count it by its vendor column (the parts must add up)
            column, why = split_column(definition, "vendor", question)
            if agg.by or not column:
                return say_no(f"NETIQ can't filter '{report_name}' by vendor, so I can't compare {_and(list(agg.versus))} "
                              + (f"by {agg.by[0]} in it. Ask without '{agg.by[0]}'." if agg.by else "in it."))
            kind, fields = "vendor", [column["field"]]
        elif agg.versus and agg.versus[0] in VENDORS:
            kind, sides = "vendor", [(v, report_id, circle, asked_circles, {**base, "vendor": v}) for v in agg.versus]
        elif agg.versus:
            family = next((f for f in _TECHNOLOGY_REPORTS if report_id in f.values()), {})
            if not set(agg.versus) <= set(family):
                return say_no(f"I can compare {_and(list(agg.versus))} for cells and for nodes (BTS, eNodeB, gNodeB), but not in "
                              f"'{report_name}'. Try 'compare 4G and 5G cells in Punjab'.")
            base, filters = ({k: v for k, v in f.items() if k != "technology"} for f in (base, filters))
            kind, sides = "technology", [(t, family[t], circle, asked_circles, base) for t in agg.versus]
        for _, rid, *_ in sides[1:]:
            unavailable = self._unavailable_reply(request, session_id, t0, rid, self._get_report_meta(rid), circle)
            if unavailable:
                return unavailable
        calls = [(i, s[1], c, [], s[4]) for i, s in enumerate(sides) for c in circles] if by_circle else [
            (i, *s[1:]) for i, s in enumerate(sides)]
        if period:
            starts, needed = period_starts(period, *when), 0
            needed = (len(starts) + 1) * sum(max(len(more), 1) for _, _, _, more, _ in calls)
            if needed > self.aggregator.max_calls:
                tip = "ask for fewer days, for example 'last 15 days', or month wise" if period == "day" else "ask for fewer months"
                return say_no(f"{len(starts)} {period}s need {needed} separate counts from NETIQ, which is too many for one answer. "
                              f"Please {tip}{', or name one circle' if len(calls) > 1 or len(asked_circles) > 1 else ''}.")
            column = {"field": "period", "header": period.title()}
        elif len(calls) > self.aggregator.max_calls:
            return say_no(f"That needs {len(calls)} separate counts from NETIQ. Please name fewer circles.")

        failed: list[str] = []
        warnings: list[str] = []
        name_of = circle_name if by_circle else str
        try:
            for c in dict.fromkeys(c for _, _, one, more, _ in calls for c in (one, *more) if c):
                self.auth_service.authorize_report_query(user_permitted_circles=permitted_circles, requested_circle=c,
                                                         user_roles=roles)
            queries: list[ReportQuery] = []
            for n in range(0, len(calls), 5):  # a plan holds at most 5 calls
                plan = self._checked_plan(PlanIntent.COMPARISON if agg.versus else PlanIntent.REPORT_QUERY, None, [
                    ExecutionStep(step_id=f"step_{n + j}", tool="report_retrieval", report_id=rid, parameters={
                        "circle": c, "filters": {**f, **({"circle": c} if c else {})}, "page": 0, "size": 1})
                    for j, (_, rid, c, _, f) in enumerate(calls[n:n + 5], 1)], user, permitted_circles, roles)
                warnings += [w for w in plan.warnings if w not in warnings]
                queries += [ReportQuery(report_id=s.report_id, circle=s.parameters["circle"], filters=s.parameters["filters"],
                                        page=0, size=1, circles=more,
                                        column_filters=column_filters[:-1] if period else column_filters)  # its dates: by_period
                            for s, (_, _, _, more, _) in zip(plan.steps, calls[n:n + 5])]
            if agg.rows_by:
                rows, total = await self.aggregator.top_rows(queries[0], column["field"], agg.limit, agg.ascending, **access)
                pages = []
            elif column:  # one split after another: each already asks NETIQ a few calls at a time
                splits = [await self.aggregator.by_period(q, column_filters[-1], starts, when[1] + timedelta(days=1), **access)
                          for q in queries] if period else [
                    await self.aggregator.split(q, f, **access, known=VENDORS if f == "vendor" else ())
                    for q, f in zip(queries, fields * len(queries) if len(fields) == 1 else fields)]
                other = split_column(definition, f"max {said.split()[-1]}", question)[0] if agg.figure else None
                if other and other != column and number_summary(splits[0].counts) is None:
                    # "average hop capacity": Capacity Range holds ranges, Calculative Max Capacity the numbers
                    with contextlib.suppress(CannotCountError):
                        numbers = await self.aggregator.split(queries[0], other["field"], **access)
                        if number_summary(numbers.counts):
                            column, splits = other, [numbers]
                pages, tables, totals = splits, [s.counts for s in splits], [s.total for s in splits]
            else:
                pages = await self.aggregator.totals(queries, **access)
                lost = [p for p in pages if isinstance(p, Exception)]
                if lost and (len(lost) >= min(len(pages), MAX_FAILED_CIRCLES) or len(sides) == 2 or kind not in (None, "circle")):
                    return self._report_error(lost[0], request, session_id, report_id, report_name, t0, intent=intent,
                                              agent=agent, column_filters=column_filters)
                failed = [calls[i][2] for i, p in enumerate(pages) if isinstance(p, Exception)]
                calls = [c for c, p in zip(calls, pages) if not isinstance(p, Exception)]
                pages = [p for p in pages if not isinstance(p, Exception)]
                if any(p.pagination.totalRecords is None for p in pages):
                    return say_no(f"NETIQ did not send a total for '{report_name}', and I will not guess one.")
                found = pd.DataFrame([(i, c, p.pagination.totalRecords) for (i, _, c, *_), p in zip(calls, pages)],
                                     columns=["side", "value", "recordCount"])
                adds_up = False
                if by_circle and every and len(circles) == len(CANONICAL_GEOGRAPHIC_CIRCLES) and not (failed or agg.versus) \
                        and pages[0].source.mode.value == "LIVE":  # records without a circle: NETIQ's own total has them too
                    whole = await self.aggregator.totals([queries[0].model_copy(update={
                        "circle": None, "filters": {k: v for k, v in queries[0].filters.items() if k != "circle"}})], **access)
                    everything = getattr(getattr(whole[0], "pagination", None), "totalRecords", None)
                    left = (everything or 0) - int(found["recordCount"].sum())
                    if everything is not None and left < 0:  # it sent the same records for several circles
                        return say_no(f"The circles of '{report_name}' don't add up to NETIQ's own total "
                                      f"({_records(everything)}), so I haven't given numbers by circle.")
                    adds_up = everything is not None
                    if left > 0:
                        found.loc[len(found)] = [0, BLANK, left]
                tables = [found[found["side"] == i][["value", "recordCount"]].sort_values(
                    "recordCount", ascending=False, kind="stable", ignore_index=True) for i in range(len(sides))]
                totals = [int(t["recordCount"].sum()) for t in tables]
        except CannotCountError as err:
            log.info("aggregation_refused", extra={"report_id": report_id, "reason": err.reason, "request_id": request.request_id})
            what, many = column["header"], f"{err.total:,}" if err.total is not None else "its"
            if err.reason == "no_total":
                return say_no(f"NETIQ did not send a total for '{report_name}', and I will not guess one.")
            if period:
                return say_no(f"The {period}s of '{report_name}' don't add up in NETIQ, so I haven't given a number.")
            if err.reason == "no_numbers":
                return say_no(f"{what} in '{report_name}' holds no numbers, so I can't rank the records by it.")
            return say_no((f"'{report_name}' has too many different {what} values to count each one"
                           if err.reason == "too_many" else f"NETIQ can't count '{report_name}' by {what} itself")
                          + f", and its {many} records are more than I can read one by one (up to {self.aggregator.max_rows:,}), "
                          "so I haven't given a number. Name a circle or add a condition to make the list smaller, or count it "
                          "by another column.")
        except _REPORT_ERROR_TYPES as err:
            return self._report_error(err, request, session_id, report_id, report_name, t0, intent=intent, agent=agent,
                                      column_filters=column_filters)

        # The answer in words and its table
        only = _only(base, column_filters)
        title = _txn_title(report_name, base) if kind != "technology" else _and([self._get_report_meta(s[1]).get("name") or s[1] for s in sides])
        title = _and([self._get_report_meta(r).get("name") or r for r in report_ids]) if kind == "report" else title
        title += ("" if kind == "circle" else _where(circle, permitted_circles, asked_circles, failed)) + only
        mode = pages[0].source.mode.value if pages else settings.netiq_api_mode.value
        header = "Circle" if by_circle else column["header"] if column else None
        field = "circle" if by_circle else column["field"] if column else None
        if agg.rows_by:
            answer = (f"I found no records in {title}." if not rows else
                      f"{'Bottom' if agg.ascending else 'Top'} {len(rows)} of {_records(total)} in {title}, by {header}.")
            columns = _build_columns(rows, report_id, [field] if field else ())
        elif agg.figure and (figures := number_summary(tables[0])):
            answer, total = say_figures(title, header, figures), totals[0]
            rows = [{"figure": k, "value": figures[v]} for k, v in (
                ("Average", "average"), ("Highest", "maximum"), ("Lowest", "minimum"), ("Sum", "sum"), ("Records", "records"))]
            columns = [ColumnMeta(field="figure", label=header), ColumnMeta(field="value", label="Value", type="number")]
        elif len(sides) == 1 and kind != "vendor":
            total = totals[0]
            if agg.overall:
                rows = [{"circle": "All authorized circles", "recordCount": total}]
                answer = f"{title}: {total:,} records across {len(circles) - len(failed)} authorized circles."
            elif period and not agg.limit:
                answer = say_periods(title, period, tables[0], total)
                rows = tables[0].rename(columns={"value": field}).to_dict("records") if total else []
            else:
                answer, table = say_counts(agg, title, header, tables[0], total,
                                           adds_up if by_circle else mode == "LIVE" and not period, name_of)
                if agg.figure and total:  # "501 - 1000": ranges and words have no average
                    answer = f"{header} is kept as text or ranges in NETIQ, so it has no average. Here are the records of each value. {answer}"
                rows = table.rename(columns={"value": field}).to_dict("records")
            columns = [ColumnMeta(field=field, label=header), ColumnMeta(field="recordCount", label="Total Records", type="integer"),
                       ColumnMeta(field="sharePercent", label="Share (%)", type="number")][:len(rows[0]) if rows else 3]
        else:
            if len(sides) == 1:  # vendors from one count by the vendor column
                labels = list(agg.versus)
                totals = [int(tables[0].loc[tables[0]["value"].str.casefold() == v.casefold(), "recordCount"].sum()) for v in labels]
            else:
                labels = [s[0] for s in sides if kind != "circle" or s[2] not in failed]
                tables, totals = zip(*[(t, n) for t, n, s in zip(tables, totals, sides) if s[0] in labels])
            total, table = sum(totals), side_by_side(dict(zip(labels, tables))) if agg.by else None
            if period:  # in the order of time, not the biggest first
                table = table.set_index("value").loc[list(starts.values())].reset_index()
            if labels[-1] == "ALL":  # NETIQ's own total next to its two types, not a third thing to compare
                *types, total = totals
                answer = f"{title}: {', '.join(f'{k} {n:,}' for k, n in zip(labels, totals))}."
                answer += "" if sum(types) == total else f" ALL is NETIQ's own total: MW and UBR together are {sum(types):,}."
            else:
                answer = say_side_by_side(title, dict(zip(labels, totals)), header if agg.by else None, table, name_of)
            if table is None:
                rows = [{kind: s, "recordCount": n} for s, n in zip(labels, totals)]
                columns = [ColumnMeta(field=kind, label=kind.title()), ColumnMeta(field="recordCount", label="Total Records", type="integer")]
            else:
                rows = table.rename(columns={"value": field}).to_dict("records")
                columns = [ColumnMeta(field=field, label=header), *(ColumnMeta(field=s, label=s, type="integer") for s in labels)]
                columns += [ColumnMeta(field="difference", label="Difference", type="integer")] if "difference" in table else []
        answer += note + _missing(failed)

        sources = [SourceReference(reportId=rid, reportName=self._get_report_meta(rid).get("name") or rid, circle=c,
                                   domain=self._get_report_meta(rid).get("domain"), dataVersion=p.source.dataVersion,
                                   dataAsOf=p.source.dataAsOf, mode=p.source.mode.value) for (_, rid, c, *_), p in zip(calls, pages)]
        joined = circles if by_circle or kind == "circle" else asked_circles
        applied = {**filters, **({"circles": joined} if joined and joined != [circle] else {}),
                   **({"columns": list(column_filters)} if column_filters else {}),
                   **({"missing_circles": failed} if failed else {}), "group_total": total}
        about = f"{report_name} ({'comparison' if agg.versus else f'by {header}'})"
        saved = default_result_store.save_result(
            owner_username=user.username, report_id=report_id, report_name=about, circle=circle, domain=definition.get("domain"),
            columns=columns, rows=rows, sources=sources, applied_filters=applied, data_version=None, data_as_of=None, mode=mode,
            total_records=len(rows))
        default_result_store.update_session(
            session_id=session_id, owner_username=user.username, user_question=request.query, assistant_answer=answer,
            report_id=report_id, report_name=report_name, circle=None if kind == "circle" else circle, domain=definition.get("domain"),
            result_id=saved.result_id, filters={k: v for k, v in applied.items() if (  # after a comparison: all its circles
                k != "circle" if kind == "circle" else k != "circles" or asked_circles)})
        default_result_store.get_or_create_session(session_id, user.username).last_aggregation = agg
        if mode == "MOCK":
            warnings.append("MOCK mode active: data is served from offline synthetic test fixtures.")
        meta = self._get_report_meta(report_id)
        warnings += _no_data_notes(question) + ([meta["answer_note"]] if meta.get("answer_note") else [])
        return ChatResponse(
            request_id=request.request_id, session_id=session_id, result_id=saved.result_id,
            status="PARTIAL" if failed else "SUCCESS" if rows else "EMPTY", intent=intent, agent=agent, answer=answer,
            metrics=[MetricCard(label="Overall Total Records", value=total),
                     MetricCard(label="Circles Counted" if by_circle else "Rows in the Table",
                                value=len(circles) - len(failed) if by_circle else len(rows))],
            table=TablePayload(columns=columns, rows=rows, pagination=ReportPagination(
                page=0, size=max(len(rows), 1), returnedRecords=len(rows), totalRecords=len(rows), hasNext=False)),
            sources=sources, export=ExportInfo(available=True, resultId=saved.result_id, formats=["XLSX"]),
            report_id=report_id, applied_filters=applied, warnings=warnings, limitations=warnings, mode=mode, structured_data=rows,
            execution_time_ms=int((time.perf_counter() - t0) * 1000),
        )

    async def _all_rows(self, prev: Any, permitted_circles: list[str], request_id: str) -> list[dict[str, Any]]:
        """Every record of a saved answer (it may hold only the first page), up to the retrieval limit. When NETIQ
        can't give them, the rows already held; the caller says how many records were searched."""
        if not prev.report_id or prev.total_records is None or prev.total_records <= len(prev.rows) \
                or prev.total_records > self.retrieval.max_retrieval_records:  # too many to read: keep the shown rows
            return prev.rows
        filters = {k: v for k, v in prev.applied_filters.items() if k not in ("followup_filter", "show_columns")}
        try:
            query = saved_query(prev.report_id, prev.circle, filters, page=0, size=self.retrieval.max_page_size)
            page = await self.retrieval.retrieve_bounded_dataset(
                query=query, user_permitted_circles=permitted_circles, correlation_id=request_id)
        except _REPORT_ERROR_TYPES as err:
            log.warning("filter_full_read_failed", extra={"error_type": type(err).__name__})
            return prev.rows
        rows = list(page.data)
        picked = prev.applied_filters.get("show_columns")
        if picked:
            rows = [{k: r.get(k) for k in picked} for r in rows]
        return rows if len(rows) >= len(prev.rows) else prev.rows

    async def _refine_reply(self, request: ChatRequest, user: UserContext, asked: str | None = None) -> ChatResponse | None:
        """The follow-up as a filter on the answer shown (rows, columns, sort, first N), or None for any other question.
        Follow-ups add up ("only Nokia", then "show only node name") until "clear filters" or a new question."""
        t0 = time.perf_counter()
        permitted_circles = list(user.permitted_circles)
        if not permitted_circles and not user.is_admin:
            return None
        session_id = request.session_id
        state = default_result_store.get_or_create_session(session_id, user.username)
        if not state.last_result_id or state.last_aggregation is not None or _asks_column_names(request.query) or (
                state.messages and state.messages[-1]["content"].rstrip().endswith("?")):
            return None
        chained = state.refined is not None and state.refined[2] == state.last_result_id
        base_id, spec_so_far = (state.refined[0], state.refined[1]) if chained else (
            state.last_result_id, result_filter.Spec())
        try:
            prev = default_result_store.get_result(result_id=base_id, username=user.username,
                                                   is_admin=user.is_admin, permitted_circles=permitted_circles)
        except (ResultNotFoundError, ResultAccessDeniedError):
            return None
        picked_report = (request.filters or {}).get("report_id")
        if not prev.rows or not prev.columns or (picked_report and picked_report != prev.report_id) \
                or (request.circle and prev.circle and request.circle != prev.circle):
            return None
        if prev.report_id in stitching_page.PAGE and stitching_page.narrowed(request.query, prev.report_id):
            return None  # "only 5G" after the stitching summary: its 5G figures, not its column "5G Sites"
        narrowed = stitching_page.narrowed(request.query, prev.report_id) if prev.report_id == stitching_page.REPORT \
            and _STARTS_A_FILTER.match(request.query) else None
        if narrowed:
            return await self._report_again(request, user, prev, narrowed)
        circle_names = {c: circle_name(c) for c in CANONICAL_GEOGRAPHIC_CIRCLES}
        columns = [(c.field, c.label) for c in prev.columns]
        read = lambda rows: result_filter.parse(request.query, columns, rows,  # noqa: E731
                                                circle_names=circle_names, vendors=_CANONICAL_VENDORS)
        partial = prev.total_records is not None and prev.total_records > len(prev.rows)
        rows = prev.rows
        spec = read(rows)
        if spec is None and partial and _STARTS_A_FILTER.match(request.query) and len(request.query.split()) <= 12:
            # the value may be on a later page ("only Huawei"): read every record, then read the words again
            rows = await self._all_rows(prev, permitted_circles, request.request_id)
            spec = read(rows)
        if spec is None or (spec.reset and not chained):
            return None
        # A circle, vendor or technology alone that NETIQ filters itself: the usual follow-up asks NETIQ again
        only_rows = spec.conditions and not (spec.columns or spec.hidden or spec.sort or spec.limit)
        if only_rows and len(spec.conditions) == 1 and len(spec.conditions[0].values) == 1 and not spec.conditions[0].negate:
            cond, api = spec.conditions[0], (load_report_definition(prev.report_id) or {}).get("api") or {} \
                if prev.report_id else {}
            name = " ".join(cond.fields).lower()
            if cond.op == "EQ" and (("circle" in name and cond.values[0] in circle_names)
                                    or "technology" in name
                                    or ("vendor" in name and api.get("vendor_filter") is True)):
                return None
        if partial and prev.total_records > self.retrieval.max_retrieval_records and spec.conditions:
            # too many records to read here: NETIQ filters all of them, where it can
            if only_rows and spec_so_far == result_filter.Spec() and (more := _netiq_conditions(prev, spec, rows)):
                reply = await self._report_again(
                    request, user, prev, {"columns": [*(prev.applied_filters.get("columns") or []), *more]})
                if reply.result_id:
                    return reply
            if re.search(r"\b(where|whose|with)\b", request.query, re.IGNORECASE) \
                    or any("circle" in f.lower() for c in spec.conditions for f in c.fields):
                return None  # the usual follow-up; no "0 matching" of the 50 rows shown for "except Kerala"
        if rows is prev.rows and partial:
            rows = await self._all_rows(prev, permitted_circles, request.request_id)

        spec = result_filter.Spec() if spec.reset else spec_so_far.merge(spec)
        fields = [f for f, _ in columns]
        if any("vendor" in f.lower() for c in spec.conditions for f in c.fields) \
                and not any(v for r in rows for k, v in r.items() if "vendor" in k.lower()):
            return None  # the records hold no vendor: the usual follow-up says so
        found, shown, matched = result_filter.apply(spec, rows, fields, circle_names)
        labels = dict(columns)
        said = result_filter.describe(spec, labels, circle_names)
        by_field = {c.field: c for c in prev.columns}
        table_columns = [by_field[f] for f in shown]
        searched_all = not partial or len(rows) >= prev.total_records

        new_filters = dict(prev.applied_filters)
        if said:
            new_filters["followup_filter"] = said
        saved = default_result_store.save_result(
            owner_username=user.username, report_id=prev.report_id, report_name=prev.report_name, circle=prev.circle,
            domain=prev.domain, columns=table_columns, rows=found, sources=prev.sources, applied_filters=new_filters,
            data_version=prev.data_version, data_as_of=prev.data_as_of, mode=prev.mode,
            total_records=len(found) if searched_all else None)

        name = prev.report_name or "the last answer"
        if not said:
            answer = f"Filters cleared. Here's {name} again: {len(found):,} record{'' if len(found) == 1 else 's'}."
        elif spec.conditions:
            answer = f"Filtered '{name}' for '{said}': {matched:,} matching record{'' if matched == 1 else 's'}."
        else:
            answer = f"Here's {name} ({said}): {len(found):,} record{'' if len(found) == 1 else 's'}."
        if spec.conditions and spec.limit:
            answer += f" Showing {len(found):,} of them."
        if not searched_all:
            answer += (f" This covers only the {len(rows):,} records shown; NETIQ has {prev.total_records:,} in all. "
                       "Add a circle, date or column condition to your question to narrow it.")
        answer += _missing(prev.applied_filters.get("missing_circles") or [])
        question = asked or request.query
        default_result_store.update_session(session_id=session_id, owner_username=user.username, user_question=question,
                                            assistant_answer=answer, result_id=saved.result_id, filters=new_filters)
        state.refined = (base_id if chained else self._keep_base(prev, rows, user), spec, saved.result_id)
        return ChatResponse(
            request_id=request.request_id, session_id=session_id, result_id=saved.result_id,
            status="SUCCESS" if found else "EMPTY", intent="REPORT", agent="REPORT_AGENT", answer=answer,
            metrics=[MetricCard(label="Filtered Records", value=len(found)),
                     MetricCard(label="Records Searched", value=len(rows))],
            table=TablePayload(columns=table_columns, rows=found, pagination=ReportPagination(
                page=0, size=max(len(found), 1), returnedRecords=len(found), totalRecords=len(found), hasNext=False)),
            sources=prev.sources, export=ExportInfo(available=True, resultId=saved.result_id, formats=["XLSX"]),
            mode=prev.mode, structured_data=found, report_id=prev.report_id, applied_filters=new_filters,
            execution_time_ms=int((time.perf_counter() - t0) * 1000),
        )

    async def _report_again(self, request: ChatRequest, user: UserContext, prev: Any, more: dict[str, Any]) -> ChatResponse:
        """The report of the last answer once more, with its circle and filters and `more`: NETIQ filters every record."""
        kept = {k: v for k, v in prev.applied_filters.items() if k not in ("followup_filter", "group_total")}
        return await self._process_chat_api_first(request.model_copy(update={
            "query": f"show {prev.report_name}", "circle": request.circle or prev.circle,
            "filters": {**kept, **(request.filters or {}), **more, "report_id": prev.report_id}}), user)

    def _keep_base(self, prev: Any, rows: list[dict[str, Any]], user: UserContext) -> str:
        """The unfiltered answer the next follow-ups cut again, with every record read for it."""
        if len(rows) <= len(prev.rows):
            return prev.result_id
        return default_result_store.save_result(
            owner_username=user.username, report_id=prev.report_id, report_name=prev.report_name, circle=prev.circle,
            domain=prev.domain, columns=prev.columns, rows=rows, sources=prev.sources,
            applied_filters=prev.applied_filters, data_version=prev.data_version, data_as_of=prev.data_as_of,
            mode=prev.mode, total_records=prev.total_records).result_id

    @staticmethod
    def _dashboard_asked(query: str, agg: Aggregation | None, shown: str | None, state: Any,
                         question: str) -> tuple[dashboard.Asked | None, list[str]]:
        """The RAN or Txn dashboard figures the question asks for, and its circles; (None, []) for any other question.
        `query`: the `question` without its counting words ("circle wise")."""
        if agg and not (agg == Aggregation(by=("circle",), limit=agg.limit, ascending=agg.ascending, overall=agg.overall)
                        or agg == Aggregation(versus=("circle",)) or agg == Aggregation(overall=True)):
            if not dashboard.names_a_card(question):
                return None, []  # "vendor wise", "RAN or MW", an average: the dashboard holds ready-made figures
            query, agg = question, None  # "capacity wise hops on the Txn dashboard" is the name of a chart
        ent = extract_entities_deterministic(query).entities
        circles = sorted({*ent.circles, *_extract_circles_from_text(query)})
        by_circle = bool(agg and agg.by)
        whole = {dashboard.RAN: "discovery count of the RAN dashboard", dashboard.TXN: "discovery count of the Txn dashboard"}.get(
            state.last_report_id) if shown and by_circle else None  # "circle wise" after the whole dashboard: every card's total
        last = (state.last_filters.get("dashboard_figures") or whole) if shown else None
        asked = dashboard.read_dashboard(query, by_circle=by_circle, names_circle=bool(circles), last=last)
        if last and not by_circle and (full := dashboard.next_figure(
                query, _without_circles(query, circles), last, dashboard.board_of(query, last, state.last_report_id),
                ent.vendors or extract_entities_deterministic(last).entities.vendors)):  # "and removed sites?"
            before = state.last_filters
            return dashboard.read_dashboard(full), circles or list(before.get("circles") or []) or [c for c in [before.get("circle")] if c]
        if asked is None and last:
            again = bool(_COUNT_FOLLOWUP.match(query))  # "how many are there?": the same figures again
            if again or _names_no_report(query) and (circles or agg or ent.requested_circle_scope == RequestedCircleScope.ALL):
                asked = dashboard.read_dashboard(last, by_circle=True)  # "now for Kerala", "circle wise"
                before = state.last_filters
                circles = circles or (list(before.get("circles") or []) or [c for c in [before.get("circle")] if c] if again else [])
        if asked and asked.gaps and not circles and not by_circle and last and "missing hardware" not in query.lower():
            circles = list(state.last_filters.get("circles") or []) or [c for c in [state.last_filters.get("circle")] if c]  # "its breakdown"
        if asked and asked.guessed and shown and state.last_report_id == dashboard.TXN:  # "NMS discovery" after the Txn dashboard
            asked = replace(asked, reports=(dashboard.TXN,), guessed=False)
        return asked, circles

    async def _dashboard_reply(
        self, request: ChatRequest, user: UserContext, session_id: str, t0: float, asked: dashboard.Asked, agg: Aggregation | None,
        circles: list[str], permitted_circles: list[str], roles: list[str], today: bool = False,
    ) -> ChatResponse:
        """The figures asked for from NETIQ's RAN or Txn dashboard (or both), for one circle, all of them, or circle by circle:
        the dashboard is asked once per circle, as its circle filter on the NETIQ screen does."""
        try:
            for c in circles:
                self.auth_service.authorize_report_query(user_permitted_circles=permitted_circles, requested_circle=c, user_roles=roles)
        except (UnauthorizedCircleError, AuthorizationError) as err:
            raise PermissionError(str(err)) from err
        permitted = {str(c).strip().upper() for c in permitted_circles if c}
        every = "*" in permitted or bool({"admin", "superuser"} & {r.lower() for r in roles})
        mine = sorted(CANONICAL_GEOGRAPHIC_CIRCLES if every else permitted & set(CANONICAL_GEOGRAPHIC_CIRCLES))
        by_circle = bool(agg and "circle" in (*agg.by, *agg.versus)) or len(circles) > 1 or not circles and not every and len(mine) > 1
        counted = circles or (mine if by_circle or not every else [])
        ent = extract_entities_deterministic(asked.question).entities
        if asked.elsewhere and not asked.instead:
            return self._selector_reply(request, session_id, t0, "NO_MATCH", asked.elsewhere, report_id=asked.reports[0])
        names, calls = {}, []
        for rid in asked.reports:
            meta = self._get_report_meta(rid)
            types = [] if rid == dashboard.RAN and dashboard.names_node_type(asked.question) else [
                n for n in ent.node_types if n.upper() != "GHOST"]  # "eNodeB", "Ghost Node" are figures of the RAN dashboard
            names[rid] = "RAN dashboard" if rid == dashboard.RAN else f"Txn{f' → {asked.technology}' if asked.technology else ''} dashboard"
            names[rid] += f" for {ent.vendors[0]}" if ent.vendors else ""
            no = self._unavailable_reply(request, session_id, t0, rid, meta)
            refusal = _filter_refusal(rid, meta.get("name") or rid, ent.model_copy(update={"circles": [], "node_types": types}))
            if no or refusal:
                return no or self._selector_reply(request, session_id, t0, "NO_MATCH", refusal, report_id=rid)
            only = {**({"vendor": ent.vendors[0]} if ent.vendors else {}),
                    **({"technology": asked.technology} if asked.technology and rid == dashboard.TXN else {})}
            whole = [None] if not counted or by_circle and not circles and every else []  # NETIQ's own figures for every circle
            if asked.gaps:  # one call per part of "Missing Hardware", as NETIQ's screen does
                if len(counted) > 6:
                    return self._selector_reply(request, session_id, t0, "NO_MATCH", "I can split Missing Hardware for up to 6 circles at "
                                                "a time. Please name the circles, for example 'missing hardware breakdown in Gujarat'.",
                                                report_id=rid)
                calls += [(gap, c, ReportQuery(report_id="AUDIT_MISSING_HARDWARE_INFO", circle=c, page=0, size=1, filters={
                    **only, "keyword": gap, **({"circle": c} if c else {})})) for c in (counted or [None]) for gap in asked.gaps]
                continue
            calls += [(rid, c, ReportQuery(report_id=rid, circle=c, filters={**only, **({"circle": c} if c else {})}, page=0,
                                           size=self.retrieval.max_page_size)) for c in [*whole, *counted]]  # never part of a dashboard
        pages: dict[tuple[str, str | None], ReportPage] = {}
        error: Exception | None = None
        try:
            for (rid, c, _), page in zip(calls, await self.aggregator.totals([q for *_, q in calls], permitted_circles, request.request_id)):
                if isinstance(page, Exception):
                    error = page
                else:
                    pages[rid, c] = page
        except _REPORT_ERROR_TYPES as err:
            pages, error = {}, err
        if asked.gaps:  # the parts of one circle become one page of figures; a part without an answer leaves the circle out
            parts, pages = pages, {}
            for c in counted or [None]:
                got = {gap: parts.get((gap, c)) for gap in asked.gaps}
                if all(got.values()):
                    pages[dashboard.RAN, c] = got[asked.gaps[0]].model_copy(update={"data": [
                        {"section": "Missing Hardware", "title": dashboard.GAPS[gap][0], "value": str(p.pagination.totalRecords or 0)}
                        for gap, p in got.items()]})
            calls = [(dashboard.RAN, c, q) for _, c, q in calls]
        failed = sorted({c for rid, c, _ in calls if c and (rid, c) not in pages})
        if not any(c in (key[1] for key in pages) for c in (counted or [None])):
            return self._report_error(error, request, session_id, asked.reports[0],
                                      self._get_report_meta(asked.reports[0]).get("name") or asked.reports[0], t0)

        tiles = {key: page.data if asked.gaps else dashboard.pick(page.data, asked.question, None if key[0] == dashboard.RAN else asked.technology or "ALL", by_circle)
                 for key, page in pages.items()}
        both, limit = len(asked.reports) > 1, agg.limit if agg else None
        said, rows, columns, cards, empty = [], {}, [], [], []
        for rid in asked.reports:
            got = {c: tiles[rid, c] for c in (counted or [None]) if tiles.get((rid, c))}
            if not got or not any(dashboard.number(r) for c in got for r in pages[rid, c].data):
                empty.append(names[rid])  # no figure at all, or every figure on it 0: NETIQ has no data behind it
                continue
            shown = list({t["title"]: t for ts in got.values() for t in ts}.values())
            if not by_circle:
                where = f" in {circle_name(counted[0])}" if counted else ""
                said.append(dashboard.say(names[rid], where, shown))
                more = [k for k in ("share", "status") if any(k in t for t in shown)]  # "94.5%", "Good"
                rows |= {(rid, t["section"], t["title"]): {**({"dashboard": names[rid]} if both else {}), **{
                    k: t.get(k) for k in ("section", "title", "value", *more, "prevValue", "changePercent")}} for t in shown}
                cards += [MetricCard(label=f"{names[rid]}: {t['title']}" if both else t["title"], value=dashboard.number(t)) for t in shown[:3]]
                continue
            figures = {c: {t["title"]: dashboard.number(t) for t in ts} for c, ts in got.items()}
            figures = {c: {t["title"]: f.get(t["title"], None if t["section"] in ("Audit Insights", "Discovery Health") else 0) for t in shown}
                       for c, f in figures.items()}  # Audit Insights is a top five: an issue not in it is unknown, not 0
            partial = any(n is None for f in figures.values() for n in f.values()) and shown[0]["section"] == "Audit Insights"
            first, lowest = shown[0]["title"], bool(agg and agg.ascending)
            order = sorted(figures, key=lambda c: ((figures[c][first] or 0) * (1 if lowest else -1), circle_name(c)))[:limit or None]
            whole = {t["title"]: dashboard.number(t) for t in tiles.get((rid, None)) or []}
            said.append(dashboard.say_by_circle(names[rid], shown, {c: figures[c] for c in order}, circle_name, None if failed or partial else whole,
                                                "All circles" if every and not circles else "Together", len(figures)))
            prefix = f"{names[rid]}: " if both else ""
            columns += [ColumnMeta(field=prefix + t["title"], label=prefix + t["title"], type="number" if "%" in t["title"] else "integer") for t in shown]
            for c in order:
                rows.setdefault(c, {"circle": c}).update({prefix + k: n for k, n in figures[c].items()})
            if "%" not in first:
                cards += [MetricCard(label=f"{prefix}{first}", value=sum(figures[c][first] or 0 for c in order))]
        if not said:
            if any(number for page in pages.values() for number in map(dashboard.number, page.data)):  # the card itself is missing
                return self._selector_reply(request, session_id, t0, "EMPTY", f"NETIQ sent no such figures for its {' or '.join(empty)}. "
                                            "Please check that card on the NETIQ screen.", report_id=asked.reports[0])
            where = f" in {_names(counted)}" if circles else ""
            return self._selector_reply(
                request, session_id, t0, "EMPTY", f"NETIQ has no figures on its {' or '.join(empty)}{where} yet: every number is 0. "
                "Please check on the NETIQ screen, or ask the NETIQ team when it will be filled.", report_id=asked.reports[0])
        table = list(rows.values())
        columns = [ColumnMeta(field="circle", label="Circle"), *columns] if by_circle else _build_columns(table)
        answer = " ".join([*([asked.elsewhere] if asked.elsewhere else []), *said]) + (
            f" NETIQ has no figures on its {empty[0]} yet." if empty else "")
        if failed:
            answer += (f" NETIQ didn't answer for {_names(failed)}, so {'its' if len(failed) == 1 else 'their'} figures are missing. "
                       "Please ask again in a few minutes.")
        last_circle = default_result_store.get_or_create_session(session_id, user.username).last_circle
        if last_circle and not circles and not by_circle and every:  # after an answer for one circle: said, never silent
            answer += f" This is for all circles. For only {circle_name(last_circle)}, add 'in {circle_name(last_circle)}'."
        if asked.guessed:
            answer += " These are RAN figures: for microwave, ask for the Txn dashboard."
        if today:
            answer += " This is NETIQ's latest data: a dashboard has no dates, so I can't limit it to today."

        report_id, meta = asked.reports[0], self._get_report_meta(asked.reports[0])
        circle = counted[0] if len(counted) == 1 else None
        applied = {**calls[-1][2].filters, "dashboard_figures": asked.question}
        applied.pop("circle", None)
        applied |= {**({"circle": circle} if circle else {"circles": circles} if circles else {}), **({"missing_circles": failed} if failed else {})}
        first_page = next(iter(pages.values()))
        mode = first_page.source.mode.value
        sources = [SourceReference(reportId=rid, reportName=self._get_report_meta(rid).get("name") or rid, circle=c,
                                   domain=self._get_report_meta(rid).get("domain"), dataVersion=p.source.dataVersion,
                                   dataAsOf=p.source.dataAsOf, mode=p.source.mode.value) for (rid, c), p in pages.items()]
        about = " and ".join(names[r] for r in asked.reports)
        saved = default_result_store.save_result(
            owner_username=user.username, report_id=report_id, report_name=about, circle=circle, domain=meta.get("domain"),
            columns=columns, rows=table, sources=sources, applied_filters=applied, data_version=None, data_as_of=None, mode=mode,
            total_records=len(table))
        default_result_store.update_session(
            session_id=session_id, owner_username=user.username, user_question=request.query, assistant_answer=answer,
            report_id=report_id, report_name=meta.get("name") or report_id, circle=circle, domain=meta.get("domain"),
            result_id=saved.result_id, filters=applied)
        default_result_store.get_or_create_session(session_id, user.username).last_aggregation = None
        self._nlu_contexts.pop((user.username, session_id), None)  # a question we had asked back is answered or left behind
        warnings = ["MOCK mode active: data is served from offline synthetic test fixtures."] if mode == "MOCK" else []
        warnings += [meta["answer_note"]] if meta.get("answer_note") else []
        return ChatResponse(
            request_id=request.request_id, session_id=session_id, result_id=saved.result_id, status="PARTIAL" if failed else "SUCCESS",
            intent="REPORT", agent="REPORT_AGENT", answer=answer, metrics=cards[:4],
            table=TablePayload(columns=columns, rows=table, pagination=ReportPagination(
                page=0, size=max(len(table), 1), returnedRecords=len(table), totalRecords=len(table), hasNext=False)),
            sources=sources, export=ExportInfo(available=True, resultId=saved.result_id, formats=["XLSX"]),
            report_id=report_id, applied_filters=applied, warnings=warnings, limitations=warnings, mode=mode, structured_data=table,
            execution_time_ms=int((time.perf_counter() - t0) * 1000),
        )

    async def _handle_followup_filter(
        self,
        request: ChatRequest,
        user: UserContext,
        session_id: str,
        last_result_id: str,
        permitted_circles: list[str],
        t0: float,
    ) -> ChatResponse:
        try:
            prev = default_result_store.get_result(
                result_id=last_result_id,
                username=user.username,
                is_admin=user.is_admin,
                permitted_circles=permitted_circles,
            )
        except (ResultNotFoundError, ResultAccessDeniedError) as err:
            raise PermissionError(str(err)) from err

        # Extract filter keyword (e.g., "show only ericsson" -> "ericsson")
        filter_term = re.sub(r"^(show\s+only|filter\s+by|filter|only|just)\s+", "", request.query.strip(), flags=re.IGNORECASE).strip().lower()
        filtered_rows = [
            r for r in prev.rows
            if any(filter_term in str(v).lower() for v in r.values() if v is not None)
        ]

        # "only Nokia" on records that hold no vendor (16 Dec server: 4G cells): searching them can only find 0
        if not filtered_rows and filter_term in _CANONICAL_VENDORS and not any(
                v for r in prev.rows for k, v in r.items() if "vendor" in k.lower()):
            answer = (f"The records of '{prev.report_name}' don't say which vendor they belong to, and NETIQ can't "
                      f"filter them by vendor yet, so I can't show only {_CANONICAL_VENDORS[filter_term]}.")
            default_result_store.update_session(session_id=session_id, owner_username=user.username,
                                                user_question=request.query, assistant_answer=answer)
            return self._selector_reply(request, session_id, t0, "NO_MATCH", answer, report_id=prev.report_id,
                                        filters=prev.applied_filters)

        new_filters = dict(prev.applied_filters)
        new_filters["followup_filter"] = filter_term
        partial = prev.total_records is not None and prev.total_records > len(prev.rows)

        saved = default_result_store.save_result(
            owner_username=user.username,
            report_id=prev.report_id,
            report_name=prev.report_name,
            circle=prev.circle,
            domain=prev.domain,
            columns=prev.columns,
            rows=filtered_rows,
            sources=prev.sources,
            applied_filters=new_filters,
            data_version=prev.data_version,
            data_as_of=prev.data_as_of,
            mode=prev.mode,
            total_records=None if partial else len(filtered_rows),
        )

        answer = f"Filtered '{prev.report_name}' for '{filter_term}': {len(filtered_rows)} matching records."
        if partial:  # only the first page was kept: never let it read as a count over all of NETIQ's records
            answer += (f" This covers only the {len(prev.rows)} records shown; NETIQ has {prev.total_records:,} in all. "
                       f"Ask the full question with '{filter_term}' to get all of them.")
        answer += _missing(prev.applied_filters.get("missing_circles") or [])
        default_result_store.update_session(
            session_id=session_id,
            owner_username=user.username,
            user_question=request.query,
            assistant_answer=answer,
            result_id=saved.result_id,
            filters=new_filters,
        )

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        return ChatResponse(
            request_id=request.request_id,
            session_id=session_id,
            result_id=saved.result_id,
            status="SUCCESS" if filtered_rows else "EMPTY",
            intent="REPORT",
            agent="REPORT_AGENT",
            answer=answer,
            metrics=[
                MetricCard(label="Filtered Records", value=len(filtered_rows)),
                MetricCard(label="Previous Records", value=len(prev.rows)),
            ],
            table=TablePayload(
                columns=prev.columns,
                rows=filtered_rows,
                pagination=ReportPagination(
                    page=0,
                    size=50,
                    returnedRecords=len(filtered_rows),
                    totalRecords=len(filtered_rows),
                    hasNext=False,
                ),
            ),
            sources=prev.sources,
            export=ExportInfo(available=True, resultId=saved.result_id, formats=["XLSX"]),
            mode=prev.mode,
            structured_data=filtered_rows,
            report_id=prev.report_id,
            applied_filters=new_filters,
            execution_time_ms=elapsed_ms,
        )


default_chat_service = ChatService()
