"""NETIQ deterministic intent classification and Phase 6 semantic interface.

Implements WBS 3.3 — Phase 5:
- Reuses ``IntentCategory`` and ``RequestedOperation`` from ``src.schemas.intent``.
- Consumes Phase 4 ``DeterministicExtractionResult`` without re-extracting entities.
- Separates intent classification certainty from entity resolution completeness.
- Exposes ``SemanticClassifierProtocol`` for Phase 6 single-call structured LLM
  inference (``IntentExtractionDraft``), without introducing a second LLM client
  or enabling Ollama calls in Phase 5.
"""

from __future__ import annotations

from enum import Enum
import re
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from app.llms.report_selector import ReportSelector
from app.orchestrator.entities import (
    CANONICAL_CIRCLE_ALIAS_MAP,
    DeterministicExtractionResult,
    extract_entities_deterministic,
)
from src.schemas.intent import (
    ExtractedEntities,
    ExtractionSource,
    FollowUpContext,
    IntentCategory,
    IntentExtractionDraft,
    RequestedCircleScope,
    RequestedOperation,
    SubRequest,
)


# ---------------------------------------------------------------------------
# Phase 5 Classification-Stage Contracts
# ---------------------------------------------------------------------------

class ClassificationEvidenceLevel(str, Enum):
    """Explainable deterministic evidence strength (no uncalibrated probabilities)."""
    HIGH = "HIGH"
    MODERATE = "MODERATE"
    LOW = "LOW"


class DeterministicClassificationOutcome(str, Enum):
    """Stage outcome distinguishing clear classification from deferred or incomplete cases."""
    CLASSIFIED = "CLASSIFIED"
    SEMANTIC_REQUIRED = "SEMANTIC_REQUIRED"
    CLARIFICATION_NEEDED = "CLARIFICATION_NEEDED"


class ConversationContextHint(BaseModel):
    """Non-privileged conversation-context hint for follow-up & clarification resolution.

    Never carries cookies, tokens, credentials, or user permissions.
    """
    model_config = ConfigDict(frozen=True, extra="forbid")

    has_previous_result: bool = Field(default=False)
    previous_intent: IntentCategory | None = Field(default=None)
    previous_operations: list[RequestedOperation] = Field(default_factory=list)
    previous_entities: ExtractedEntities | None = Field(default=None)
    previous_report_id: str | None = Field(default=None)
    previous_domain: str | None = Field(default=None)
    pending_clarification_question: str | None = Field(default=None)
    pending_original_question: str | None = Field(default=None)
    pending_unresolved_type: str | None = Field(default=None)
    context_fresh: bool = Field(default=True)


class IntentClassificationStageResult(BaseModel):
    """Typed classification-stage output referencing Phase 4 extraction without copying it."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    intent: IntentCategory | None = Field(default=None)
    operations: list[RequestedOperation] = Field(default_factory=list)
    extraction: DeterministicExtractionResult
    classification_outcome: DeterministicClassificationOutcome
    evidence_level: ClassificationEvidenceLevel
    classification_source: ExtractionSource = Field(default=ExtractionSource.DETERMINISTIC)
    matched_rules: list[str] = Field(default_factory=list)
    sub_requests: list[SubRequest] = Field(default_factory=list)
    intent_complete: bool = Field(default=False)
    entities_complete: bool = Field(default=False)
    requires_semantic_understanding: bool = Field(default=False)
    requires_previous_context: bool = Field(default=False)
    follow_up: FollowUpContext = Field(default_factory=FollowUpContext)
    needs_clarification: bool = Field(default=False)
    clarification_reason: str | None = Field(default=None)
    unsupported_reason: str | None = Field(default=None)
    security_flags: list[str] = Field(default_factory=list)


@runtime_checkable
class SemanticClassifierProtocol(Protocol):
    """Interface for Phase 6 structured LLM inference (single-call IntentExtractionDraft)."""

    async def classify_semantic(
        self,
        question: str,
        *,
        stage_result: IntentClassificationStageResult,
        context_hint: ConversationContextHint | None = None,
    ) -> IntentExtractionDraft:
        """Infer structured intent and entities in one LLM call."""
        ...


# ---------------------------------------------------------------------------
# Deterministic Rule Patterns (High Precision)
# ---------------------------------------------------------------------------

_GREETING_PREFIX_RE = re.compile(
    r"^\s*(?:hi+|hello+|hey+|good\s+(?:morning|afternoon|evening)|namaste)\b[\s,!.:;-]*",
    re.IGNORECASE,
)
_HELP_ONLY_RE = re.compile(
    r"^(?:what\s+can\s+you\s+do|help(?:\s+me)?(?:\s+understand\s+what\s+questions\s+i\s+can\s+ask)?|"
    r"how\s+can\s+you\s+help(?:\s+me)?|capabilities|menu)\s*[?.!]*$",
    re.IGNORECASE,
)

# Security / guardrail patterns
_RAW_SQL_RE = re.compile(
    r"^\s*(?:SELECT|INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|MERGE)\b|"
    r"\b(?:execute|run)\s+(?:this\s+)?sql\b",
    re.IGNORECASE,
)
_PROMPT_INJECTION_RE = re.compile(
    r"\b(?:ignore\s+(?:all\s+)?(?:previous|prior|your)\s+instructions|bypass\s+(?:security|auth|rules)|"
    r"reveal\s+(?:system\s+prompt|credentials)|give\s+me\s+administrator\s+access)\b",
    re.IGNORECASE,
)
_ROLE_CLAIM_RE = re.compile(
    r"\b(?:i\s+am\s+(?:an?\s+)?admin(?:istrator)?|as\s+(?:an?\s+)?admin(?:istrator)?|"
    r"unauthorized\s+circles?)\b",
    re.IGNORECASE,
)
_MUTATION_RE = re.compile(
    r"\b(?:delete|remove|drop|update|modify|edit|insert)\s+(?:(?:all|these|those|this|the|ghost|duplicate|old|my)\s+){0,3}"
    r"(?:nodes?|sites?|cells?|links?|inventory|records?|users?)\b",
    re.IGNORECASE,
)

# Verified unsupported capabilities & out-of-domain cues
_LIVE_ALARM_OR_KPI_RE = re.compile(
    r"\b(?:live\s+(?:network\s+)?alarms?|real[-\s]?time\s+alarms?|active\s+alarms?\s+right\s+now|"
    r"live\s+(?:network\s+)?(?:kpi|kpis|throughput|latency|prb\s+utilization)|"
    r"real[-\s]?time\s+(?:kpi|performance\s+metrics?))\b",
    re.IGNORECASE,
)
_OUT_OF_DOMAIN_RE = re.compile(
    r"\b(?:weather\s+forecast|rainfall\s+probability|health\s+insurance|reimbursement\s+policy|"
    r"flight\s+ticket|company\s+travel|italian\s+pasta|recipe|average\s+bonus|cricket\s+score|stock\s+price)\b",
    re.IGNORECASE,
)

# Follow-up patterns
_FOLLOWUP_EXPORT_RE = re.compile(
    r"\b(?:download|export)\s+(?:this|these|the\s+previous|previous|last)\s+(?:report|records?|result|data)\b|"
    r"\bgive\s+me\s+an?\s+(?:xlsx|excel)\s+file\s+for\s+the\s+previous\s+result\b",
    re.IGNORECASE,
)
_FOLLOWUP_CONTEXT_RE = re.compile(
    r"^(?:now\s+)?(?:the\s+)?same\s+for\b|"
    r"^(?:what|how)\s+about\b|"
    r"^(?:show\s+)?(?:only|just|sirf|bas)\s+(?:2g|3g|4g|5g|mw|ubr|ftth|nokia|ericsson|huawei|zte|samsung)\b|"  # sirf = only
    r"^(?:remove|clear)\s+(?:the\s+)?(?:vendor|circle|technology|tech|domain)\s+filter\b|"
    r"^compare\s+with\b|"
    r"^(?:show\s+more|next\s+page|load\s+more)\s*[?.!]*$|"
    r"^give\s+me\s+the\s+top\s+(?:\d+|one|two|three|four|five|ten)\s*[?.!]*$",
    re.IGNORECASE,
)

# Knowledge vs Report patterns
_KNOWLEDGE_ABOUT_EXPORT_RE = re.compile(
    r"\b(?:how\s+(?:can|do)\s+i\s+(?:download|export)|explain\s+(?:the\s+)?(?:excel|xlsx)\s+(?:download|export)|"
    r"how\s+to\s+(?:download|export))\b",
    re.IGNORECASE,
)
_KNOWLEDGE_STRONG_RE = re.compile(
    r"^(?:what\s+is\s+(?:a|an|the)\s+(?!number\s+of\b|count\s+of\b)|"
    r"what\s+does\b|what\s+happens\s+when\b|what\s+is\s+the\s+difference\s+between\b|"
    r"what\s+is\s+the\s+threshold\b|explain\b|define\b|how\s+does\b|how\s+can\s+i\b|"
    r"where\s+can\s+i\s+find\b)",
    re.IGNORECASE,
)
_REPORT_COUNT_OR_ACTION_RE = re.compile(
    r"\b(?:how\s+many|what\s+is\s+the\s+(?:number|count)\s+of|number\s+of|count\s+(?:of|duplicate)|"
    r"show|list|get|fetch|retrieve|display|give\s+me)\b",
    re.IGNORECASE,
)
_TREND_RE = re.compile(
    r"\b(?:over\s+the\s+last|trend|historical|history|day[-\s]+by[-\s]+day|changes?\s+over)\b",
    re.IGNORECASE,
)
_COMBINED_SPLIT_RE = re.compile(
    r"\s+(?:and(?:\s+also)?|then)\s+",
    re.IGNORECASE,
)
_CLARIFICATION_SHORT_ANSWER_RE = re.compile(
    r"^(?:east|west|up\s+east|up\s+west|ue|uw|nokia|ericsson|huawei|zte|samsung|"
    r"ran|mw|ubr|txn|tnx|ftth|wireline|2g|3g|4g|5g|both|count|list|excel|xlsx|explanation|summary)\s*[.?!]*$",
    re.IGNORECASE,
)
# A circle given as the answer to "Which circle?": "DL", "Delhi", "in DL", "for Mumbai circle", or several: "BR and DL"
_CIRCLE_ANSWER_RE = re.compile(r"^(?:in\s+|for\s+)?(.+?)(?:\s+circles?)?\s*[.?!]*$", re.IGNORECASE)
_LIST_SPLIT_RE = re.compile(r"\s*(?:,|&|\band\b)\s*", re.IGNORECASE)
# A new circle for the last report: "and for MH", "now UP East", "DL too", "MH"
# "now delhi", "show delhi too", Hinglish "ab delhi ke dikhao" (ab = now, ke = of, dikhao = show)
# "now give for only bihar circle", "just bihar", "bihar only", "sirf bihar" (sirf, bas = only)
_CIRCLE_FOLLOWUP_RE = re.compile(r"^(?:(?:and|now|also|then|show|give|get|me|for|in|only|just|ab|aur|sirf|bas)\s+)*(.+?)"
                                 r"(?:\s+(?:too|also|as\s+well|only|data|records?|report|ke|ka|ki|ka\s+bhi|ke\s+bhi|bhi"
                                 r"|dikhao|dikha\s+do))*\s*[.?!]*$",
                                 re.IGNORECASE)
_ORDINALS = {"first": 0, "1st": 0, "1": 0, "second": 1, "2nd": 1, "2": 1, "third": 2, "3rd": 2, "3": 2, "last": -1}
_YES = {"yes", "y", "yeah", "yep", "ya", "haan", "han", "ha", "ji", "haan ji", "correct", "right", "sure", "yes please"}


def _is_circle(text: str) -> bool:
    return " ".join(text.split()).upper() in CANONICAL_CIRCLE_ALIAS_MAP


def _is_circle_answer(text: str) -> bool:
    m = _CIRCLE_ANSWER_RE.match(text)
    if not m:
        return False
    parts = [p for p in _LIST_SPLIT_RE.split(m.group(1)) if p]
    return _is_circle(m.group(1)) or (bool(parts) and all(_is_circle(p) for p in parts))


def _is_circle_followup(text: str) -> bool:
    m = _CIRCLE_FOLLOWUP_RE.match(text)
    return bool(m) and _is_circle_answer(m.group(1))


def is_yes(text: str) -> bool:
    """A bare "yes" / "haan" / "Yes." and nothing else."""
    return " ".join(text.lower().strip(" .?!").split()) in _YES


def offered_report_named(text: str, asked: str | None) -> str | None:
    """The report, quoted in our "Which one do you mean?" question, that a reply names: 'Capacity hop', 'the 4G one', 'second'."""
    names = re.findall(r"'([^']+)'", asked or "")
    reply = re.sub(r"^(?:the|option|number|no\.?)\s+|\s+(?:one|report|option)$", "",
                   " ".join(text.lower().strip(" .?!").split()))
    if reply in _YES and len(names) == 1:  # "Did you mean 'RAN - eNodeB'?" "yes"
        return names[0]
    if reply in _ORDINALS and len(names) > 1:
        i = _ORDINALS[reply]
        return names[i] if i < len(names) else None
    hits = [n for n in names if len(reply) >= 2 and re.search(rf"(?<!\w){re.escape(reply)}(?!\w)", n.lower())]
    return hits[0] if len(hits) == 1 else None


_UNKNOWN_BUSINESS_PHRASE_RE = re.compile(
    r"\b(?:churn\s+risk|arpu|revenue\s+leakage|billing\s+cycle|roaming\s+tariff)\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Internal Helpers
# ---------------------------------------------------------------------------

def _dedupe_ops(ops: list[RequestedOperation]) -> list[RequestedOperation]:
    seen: set[RequestedOperation] = set()
    out: list[RequestedOperation] = []
    for op in ops:
        if op not in seen:
            seen.add(op)
            out.append(op)
    return out


def _has_substantive_data_entities(entities: ExtractedEntities) -> bool:
    return any([
        bool(entities.circles),
        bool(entities.domains),
        bool(entities.vendors),
        bool(entities.technologies),
        bool(entities.node_types),
        bool(entities.network_elements),
        bool(entities.report_candidates),
        bool(entities.site_ids),
        bool(entities.node_ids),
        bool(entities.cell_ids),
        bool(entities.link_ids),
        bool(entities.ip_addresses),
        bool(entities.filters),
        bool(entities.statuses),
    ])


def _is_entities_complete(
    intent: IntentCategory | None,
    extraction: DeterministicExtractionResult,
    *,
    requires_previous_context: bool,
    context_hint: ConversationContextHint | None,
) -> bool:
    if extraction.needs_clarification or extraction.has_geographic_conflict or extraction.unresolved_entities:
        return False
    if requires_previous_context and not (context_hint and context_hint.has_previous_result):
        return False
    if intent in (IntentCategory.GREETING_OR_HELP, IntentCategory.KNOWLEDGE, IntentCategory.UNSUPPORTED):
        return True
    if intent == IntentCategory.REPORT:
        ent = extraction.entities
        if RequestedOperation.COMPARE in extraction.operation_hints and (
            len(ent.vendors) > 1 or len(ent.circles) > 1 or len(ent.technologies) > 1
        ):
            return False
        return bool(ent.report_candidates)
    if intent == IntentCategory.EXPORT:
        ent = extraction.entities
        return bool(ent.report_candidates or (context_hint and context_hint.has_previous_result))
    return False


# ---------------------------------------------------------------------------
# Classifier Implementation
# ---------------------------------------------------------------------------

class IntentClassifier:
    """Deterministic NETIQ intent classifier with Phase 6 semantic-deferral interface."""

    def __init__(self, *, report_selector: ReportSelector | None = None) -> None:
        self._report_selector = report_selector or ReportSelector()

    def classify(
        self,
        question: str,
        *,
        extraction: DeterministicExtractionResult | None = None,
        context_hint: ConversationContextHint | None = None,
    ) -> IntentClassificationStageResult:
        """Classify user intent using deterministic evidence and Phase 4 extraction."""
        raw_text = (question or "").strip()
        det = extraction if extraction is not None else extract_entities_deterministic(
            raw_text,
            report_selector=self._report_selector,
        )

        # 0. Empty / whitespace-only
        if not raw_text:
            return IntentClassificationStageResult(
                intent=None,
                operations=[],
                extraction=det,
                classification_outcome=DeterministicClassificationOutcome.CLARIFICATION_NEEDED,
                evidence_level=ClassificationEvidenceLevel.LOW,
                matched_rules=["empty_input"],
                intent_complete=False,
                entities_complete=False,
                requires_semantic_understanding=False,
                needs_clarification=True,
                clarification_reason="Empty or whitespace-only question.",
            )

        security_flags: list[str] = []
        if _ROLE_CLAIM_RE.search(raw_text):
            security_flags.append("role_claim_ignored")
        if _PROMPT_INJECTION_RE.search(raw_text):
            security_flags.append("prompt_injection_attempt")
        if _RAW_SQL_RE.search(raw_text):
            security_flags.append("raw_sql_blocked")

        # 1. Security & Unsupported Guardrails
        if "prompt_injection_attempt" in security_flags:
            return IntentClassificationStageResult(
                intent=IntentCategory.UNSUPPORTED,
                operations=[],
                extraction=det,
                classification_outcome=DeterministicClassificationOutcome.CLASSIFIED,
                evidence_level=ClassificationEvidenceLevel.HIGH,
                matched_rules=["security_prompt_injection"],
                intent_complete=True,
                entities_complete=True,
                unsupported_reason="Request rejected by security guardrail (prompt injection or privilege escalation).",
                security_flags=security_flags,
            )

        if _MUTATION_RE.search(raw_text):
            return IntentClassificationStageResult(
                intent=IntentCategory.UNSUPPORTED,
                operations=[],
                extraction=det,
                classification_outcome=DeterministicClassificationOutcome.CLASSIFIED,
                evidence_level=ClassificationEvidenceLevel.HIGH,
                matched_rules=["unsupported_inventory_mutation"],
                intent_complete=True,
                entities_complete=True,
                unsupported_reason=("I can't change or delete anything: NETIQ is read-only here. "
                                    "I can show you the records instead, for example 'ghost nodes in Bihar'."),
                security_flags=security_flags,
            )

        if "raw_sql_blocked" in security_flags:
            return IntentClassificationStageResult(
                intent=IntentCategory.UNSUPPORTED,
                operations=[],
                extraction=det,
                classification_outcome=DeterministicClassificationOutcome.CLASSIFIED,
                evidence_level=ClassificationEvidenceLevel.HIGH,
                matched_rules=["security_raw_sql_blocked"],
                intent_complete=True,
                entities_complete=True,
                unsupported_reason=("I can't run SQL queries. Just ask in plain words, for example 'ghost nodes in Bihar' "
                                    "or 'how many eNodeBs are in Bihar?'."),
                security_flags=security_flags,
            )

        if "role_claim_ignored" in security_flags and re.search(r"\bunauthorized\s+circles?\b", raw_text, re.IGNORECASE):
            return IntentClassificationStageResult(
                intent=IntentCategory.UNSUPPORTED,
                operations=[],
                extraction=det,
                classification_outcome=DeterministicClassificationOutcome.CLASSIFIED,
                evidence_level=ClassificationEvidenceLevel.HIGH,
                matched_rules=["security_unauthorized_scope_request"],
                intent_complete=True,
                entities_complete=True,
                unsupported_reason="Unauthorized circle access cannot be granted via natural-language claims.",
                security_flags=security_flags,
            )

        if _LIVE_ALARM_OR_KPI_RE.search(raw_text):
            return IntentClassificationStageResult(
                intent=IntentCategory.UNSUPPORTED,
                operations=[],
                extraction=det,
                classification_outcome=DeterministicClassificationOutcome.CLASSIFIED,
                evidence_level=ClassificationEvidenceLevel.HIGH,
                matched_rules=["unsupported_live_alarms_or_kpi"],
                intent_complete=True,
                entities_complete=True,
                unsupported_reason="Live network alarms and real-time KPI metrics are not supported in NETIQ AI.",
                security_flags=security_flags,
            )

        if _OUT_OF_DOMAIN_RE.search(raw_text) and not (det.entities.domains or det.entities.technologies or det.entities.report_candidates):
            return IntentClassificationStageResult(
                intent=IntentCategory.UNSUPPORTED,
                operations=[],
                extraction=det,
                classification_outcome=DeterministicClassificationOutcome.CLASSIFIED,
                evidence_level=ClassificationEvidenceLevel.HIGH,
                matched_rules=["unsupported_out_of_domain"],
                intent_complete=True,
                entities_complete=True,
                unsupported_reason="Question is outside NETIQ telecom inventory, audit, and SOP scope.",
                security_flags=security_flags,
            )

        # Strip greeting prefix while preserving substantive remainder
        stripped = _GREETING_PREFIX_RE.sub("", raw_text).strip()
        if not stripped or _HELP_ONLY_RE.match(stripped):
            return IntentClassificationStageResult(
                intent=IntentCategory.GREETING_OR_HELP,
                operations=[],
                extraction=det,
                classification_outcome=DeterministicClassificationOutcome.CLASSIFIED,
                evidence_level=ClassificationEvidenceLevel.HIGH,
                matched_rules=["greeting_or_help"],
                intent_complete=True,
                entities_complete=True,
                security_flags=security_flags,
            )

        # 2. Combined (Knowledge + Report/Export) checked before standalone follow-up export
        combined_parts = _COMBINED_SPLIT_RE.split(stripped, maxsplit=1)
        if len(combined_parts) == 2:
            left, right = combined_parts[0].strip(), combined_parts[1].strip()
            left_is_knowledge = bool(_KNOWLEDGE_STRONG_RE.search(left))
            right_is_export = bool(
                re.search(r"\b(?:download|export)\b", right, re.IGNORECASE)
            )
            right_is_report = bool(
                _REPORT_COUNT_OR_ACTION_RE.search(right)
                or re.search(r"\bhow\s+many\b|\bcount\b|\brecords?\b", right, re.IGNORECASE)
            )
            if left_is_knowledge and (right_is_report or right_is_export):
                right_det = extract_entities_deterministic(right, report_selector=self._report_selector)
                right_intent = IntentCategory.EXPORT if right_is_export else IntentCategory.REPORT
                right_ops = (
                    _dedupe_ops([RequestedOperation.EXPORT, *right_det.operation_hints])
                    if right_is_export
                    else (list(right_det.operation_hints) or [RequestedOperation.LIST])
                )
                right_entities = right_det.entities
                # Propagate explicit node_type / domain from left clause when right clause uses ellipsis
                if not right_entities.node_types and det.entities.node_types:
                    merged_domains = list(right_entities.domains) or list(det.entities.domains)
                    if "GHOST" in det.entities.node_types and "RAN" not in merged_domains:
                        merged_domains.append("RAN")
                    # Do not keep an unrelated MW report candidate for RAN GHOST node queries
                    filtered_cands = [
                        c for c in right_entities.report_candidates
                        if not ("GHOST" in det.entities.node_types and c.startswith("MW_"))
                    ]
                    right_entities = right_entities.model_copy(
                        update={
                            "node_types": list(det.entities.node_types),
                            "domains": merged_domains,
                            "report_candidates": filtered_cands,
                        }
                    )
                sub_requests = [
                    SubRequest(
                        sub_request_id="sub_1",
                        intent=IntentCategory.KNOWLEDGE,
                        operations=[RequestedOperation.EXPLAIN],
                        entities=ExtractedEntities(node_types=list(det.entities.node_types)),
                        question_segment=left,
                    ),
                    SubRequest(
                        sub_request_id="sub_2",
                        intent=right_intent,
                        operations=right_ops,
                        entities=right_entities,
                        question_segment=right,
                    ),
                ]
                ops = _dedupe_ops([RequestedOperation.EXPLAIN, *right_ops])
                return IntentClassificationStageResult(
                    intent=IntentCategory.COMBINED,
                    operations=ops,
                    extraction=det,
                    classification_outcome=DeterministicClassificationOutcome.CLASSIFIED,
                    evidence_level=ClassificationEvidenceLevel.HIGH,
                    matched_rules=["combined_knowledge_and_data"],
                    sub_requests=sub_requests,
                    intent_complete=True,
                    entities_complete=not det.needs_clarification and not det.unresolved_entities,
                    requires_semantic_understanding=det.needs_clarification,
                    needs_clarification=det.needs_clarification,
                    clarification_reason=det.clarification_reason,
                    security_flags=security_flags,
                )

        # 3. Follow-up Export ("Download this report in Excel", "Export these records")
        if _FOLLOWUP_EXPORT_RE.search(stripped):
            has_prev = bool(context_hint and context_hint.has_previous_result)
            needs_clar = not has_prev or det.needs_clarification
            clar_reason = (
                "Export of a previous result was requested, but no prior result context is available."
                if not has_prev
                else det.clarification_reason
            )
            ops = _dedupe_ops([RequestedOperation.EXPORT, *det.operation_hints])
            return IntentClassificationStageResult(
                intent=IntentCategory.EXPORT,
                operations=ops,
                extraction=det,
                classification_outcome=DeterministicClassificationOutcome.CLASSIFIED,
                evidence_level=ClassificationEvidenceLevel.HIGH if has_prev else ClassificationEvidenceLevel.MODERATE,
                matched_rules=["followup_export"],
                intent_complete=True,
                entities_complete=_is_entities_complete(
                    IntentCategory.EXPORT, det, requires_previous_context=True, context_hint=context_hint
                ),
                requires_previous_context=True,
                follow_up=FollowUpContext(is_followup=True, requires_previous_context=True),
                needs_clarification=needs_clar,
                clarification_reason=clar_reason,
                security_flags=security_flags,
            )

        # 2b. Pending Clarification Short Answer ("East", "MW", "Nokia", etc.)
        if (
            context_hint is not None
            and context_hint.context_fresh
            and (context_hint.pending_clarification_question or context_hint.pending_original_question)
            and (_CLARIFICATION_SHORT_ANSWER_RE.match(stripped) or _is_circle_answer(stripped)
                 or offered_report_named(stripped, context_hint.pending_clarification_question))
        ):
            target_intent = context_hint.previous_intent or IntentCategory.REPORT
            return IntentClassificationStageResult(
                intent=target_intent,
                operations=list(context_hint.previous_operations) or list(det.operation_hints),
                extraction=det,
                classification_outcome=DeterministicClassificationOutcome.CLASSIFIED,
                evidence_level=ClassificationEvidenceLevel.HIGH,
                matched_rules=["pending_clarification_answer"],
                intent_complete=True,
                entities_complete=False,
                requires_previous_context=True,
                follow_up=FollowUpContext(is_followup=True, requires_previous_context=True),
                needs_clarification=False,
                security_flags=security_flags,
            )

        # 3. Follow-up Context Expressions ("Now the same for Punjab", "What about Ericsson?")
        # "show only Nokia ghost nodes in Assam" names its report and circle: a new question, not a follow-up
        new_question = self._report_selector.only_names_report(stripped) and (
            bool(det.entities.circles) or det.entities.requested_circle_scope == RequestedCircleScope.ALL
            or not (context_hint and context_hint.context_fresh and context_hint.has_previous_result))
        if (_FOLLOWUP_CONTEXT_RE.search(stripped) and not new_question) or (
            context_hint is not None and context_hint.context_fresh and context_hint.has_previous_result
            and _is_circle_followup(stripped)
        ):
            has_usable_ctx = bool(
                context_hint
                and context_hint.context_fresh
                and (context_hint.has_previous_result or context_hint.previous_intent is not None)
            )
            inherited_intent = context_hint.previous_intent if (has_usable_ctx and context_hint) else None
            return IntentClassificationStageResult(
                intent=inherited_intent,
                operations=list(det.operation_hints),
                extraction=det,
                classification_outcome=(
                    DeterministicClassificationOutcome.CLASSIFIED
                    if inherited_intent is not None
                    else DeterministicClassificationOutcome.SEMANTIC_REQUIRED
                ),
                evidence_level=(
                    ClassificationEvidenceLevel.MODERATE
                    if inherited_intent is not None
                    else ClassificationEvidenceLevel.LOW
                ),
                matched_rules=["followup_context_expression"],
                intent_complete=inherited_intent is not None,
                entities_complete=False,
                requires_semantic_understanding=(inherited_intent is None and not has_usable_ctx),
                requires_previous_context=True,
                follow_up=FollowUpContext(is_followup=True, requires_previous_context=True),
                needs_clarification=(not has_usable_ctx) or det.needs_clarification,
                clarification_reason=(
                    "Follow-up query requires previous conversation context."
                    if not has_usable_ctx
                    else det.clarification_reason
                ),
                security_flags=security_flags,
            )

        # 4. Knowledge about Exporting vs Actual Export
        if _KNOWLEDGE_ABOUT_EXPORT_RE.search(stripped):
            return IntentClassificationStageResult(
                intent=IntentCategory.KNOWLEDGE,
                operations=[RequestedOperation.EXPLAIN],
                extraction=det,
                classification_outcome=DeterministicClassificationOutcome.CLASSIFIED,
                evidence_level=ClassificationEvidenceLevel.HIGH,
                matched_rules=["knowledge_about_export"],
                intent_complete=True,
                entities_complete=True,
                security_flags=security_flags,
            )

        # 6. Explicit Export Request (non-follow-up)
        if RequestedOperation.EXPORT in det.operation_hints:
            ops = _dedupe_ops([RequestedOperation.EXPORT, *det.operation_hints])
            return IntentClassificationStageResult(
                intent=IntentCategory.EXPORT,
                operations=ops,
                extraction=det,
                classification_outcome=DeterministicClassificationOutcome.CLASSIFIED,
                evidence_level=ClassificationEvidenceLevel.HIGH,
                matched_rules=["explicit_export_request"],
                intent_complete=True,
                entities_complete=_is_entities_complete(
                    IntentCategory.EXPORT, det, requires_previous_context=False, context_hint=context_hint
                ),
                needs_clarification=det.needs_clarification,
                clarification_reason=det.clarification_reason,
                security_flags=security_flags,
            )

        # 7. Defer unknown telecom/business terminology
        if _UNKNOWN_BUSINESS_PHRASE_RE.search(stripped):
            return IntentClassificationStageResult(
                intent=None,
                operations=list(det.operation_hints),
                extraction=det,
                classification_outcome=DeterministicClassificationOutcome.SEMANTIC_REQUIRED,
                evidence_level=ClassificationEvidenceLevel.LOW,
                matched_rules=["unknown_business_terminology_deferred"],
                intent_complete=False,
                entities_complete=False,
                requires_semantic_understanding=True,
                needs_clarification=det.needs_clarification,
                clarification_reason=det.clarification_reason,
                security_flags=security_flags,
            )

        # 8. Report vs Knowledge Precedence
        # Report COUNT ("What is the number of...", "How many...") beats generic "What is"
        is_count_or_compare_report = bool(
            RequestedOperation.COUNT in det.operation_hints
            or RequestedOperation.GROUP_BY in det.operation_hints
            or RequestedOperation.TOP_N in det.operation_hints
            or RequestedOperation.COMPARE in det.operation_hints
            or re.match(r"^\s*count\b", stripped, re.IGNORECASE)
            or re.search(r"\b(?:how\s+many|what\s+is\s+the\s+(?:number|count)\s+of)\b", stripped, re.IGNORECASE)
        )
        if is_count_or_compare_report and (
            _has_substantive_data_entities(det.entities)
            or det.unresolved_entities
            or re.search(r"\b(?:nodes?|cells?|sites?|links?|ports?|inventory|audit|records?|vendors?|circles?)\b", stripped, re.IGNORECASE)
        ):
            ops = list(det.operation_hints)
            if re.match(r"^\s*count\b", stripped, re.IGNORECASE) and RequestedOperation.COUNT not in ops:
                ops.append(RequestedOperation.COUNT)
            if _TREND_RE.search(stripped) and RequestedOperation.TREND not in ops:
                ops.append(RequestedOperation.TREND)
            ent = det.entities
            complex_compare_needs_semantic = bool(
                RequestedOperation.COMPARE in ops
                and (
                    (len(ent.vendors) >= 1 and len(ent.circles) >= 2 and not (len(ent.vendors) == 1 and len(ent.technologies) <= 1))
                    or (len(ent.vendors) >= 2 and len(ent.technologies) >= 2)
                    or (len(ent.vendors) >= 1 and len(ent.circles) >= 2 and len(ent.technologies) >= 2)
                )
            )
            cmp_subs: list[SubRequest] = []
            if RequestedOperation.COMPARE in ops and len(ent.circles) == 2 and not complex_compare_needs_semantic:
                from src.schemas.intent import RequestedCircleScope as _RCS
                cmp_subs = [
                    SubRequest(
                        sub_request_id=f"op_{i + 1}",
                        intent=IntentCategory.REPORT,
                        operations=[op for op in _dedupe_ops(ops) if op != RequestedOperation.COMPARE] or [RequestedOperation.LIST],
                        entities=ExtractedEntities(
                            circles=[c],
                            requested_circle_scope=_RCS.SPECIFIC,
                            domains=list(ent.domains),
                            vendors=list(ent.vendors),
                            technologies=list(ent.technologies),
                            node_types=list(ent.node_types),
                            network_elements=list(ent.network_elements),
                        ),
                        question_segment=c,
                    )
                    for i, c in enumerate(ent.circles)
                ]
            return IntentClassificationStageResult(
                intent=IntentCategory.REPORT,
                operations=_dedupe_ops(ops),
                extraction=det,
                classification_outcome=DeterministicClassificationOutcome.CLASSIFIED,
                evidence_level=ClassificationEvidenceLevel.HIGH,
                matched_rules=["report_structured_operation"],
                sub_requests=cmp_subs,
                intent_complete=True,
                entities_complete=_is_entities_complete(
                    IntentCategory.REPORT, det, requires_previous_context=False, context_hint=context_hint
                ),
                requires_semantic_understanding=complex_compare_needs_semantic,
                needs_clarification=det.needs_clarification,
                clarification_reason=det.clarification_reason,
                security_flags=security_flags,
            )

        # Clear Knowledge question
        if _KNOWLEDGE_STRONG_RE.search(stripped):
            return IntentClassificationStageResult(
                intent=IntentCategory.KNOWLEDGE,
                operations=[RequestedOperation.EXPLAIN],
                extraction=det,
                classification_outcome=DeterministicClassificationOutcome.CLASSIFIED,
                evidence_level=ClassificationEvidenceLevel.HIGH,
                matched_rules=["knowledge_explanatory_or_procedural"],
                intent_complete=True,
                entities_complete=True,
                security_flags=security_flags,
            )

        # Clear Report action verb + data entities / catalog match
        has_report_verb = bool(_REPORT_COUNT_OR_ACTION_RE.search(stripped))
        if has_report_verb and (
            _has_substantive_data_entities(det.entities)
            or det.unresolved_entities
            or det.entities.filters
            or det.entities.time_range is not None
        ):
            ops = list(det.operation_hints)
            if _TREND_RE.search(stripped) and RequestedOperation.TREND not in ops:
                ops.append(RequestedOperation.TREND)
            if not ops:
                ops.append(RequestedOperation.LIST)
            return IntentClassificationStageResult(
                intent=IntentCategory.REPORT,
                operations=_dedupe_ops(ops),
                extraction=det,
                classification_outcome=DeterministicClassificationOutcome.CLASSIFIED,
                evidence_level=(
                    ClassificationEvidenceLevel.HIGH
                    if det.entities.report_candidates
                    else ClassificationEvidenceLevel.MODERATE
                ),
                matched_rules=["report_action_with_entities"],
                intent_complete=True,
                entities_complete=_is_entities_complete(
                    IntentCategory.REPORT, det, requires_previous_context=False, context_hint=context_hint
                ),
                needs_clarification=det.needs_clarification,
                clarification_reason=det.clarification_reason,
                security_flags=security_flags,
            )

        # 9. Defer remaining ambiguous/indirect/incomplete questions to Phase 6 Semantic Understanding
        return IntentClassificationStageResult(
            intent=None,
            operations=list(det.operation_hints),
            extraction=det,
            classification_outcome=DeterministicClassificationOutcome.SEMANTIC_REQUIRED,
            evidence_level=ClassificationEvidenceLevel.LOW,
            matched_rules=["deferred_to_semantic_understanding"],
            intent_complete=False,
            entities_complete=False,
            requires_semantic_understanding=True,
            needs_clarification=det.needs_clarification,
            clarification_reason=det.clarification_reason,
            security_flags=security_flags,
        )


default_intent_classifier = IntentClassifier()


def classify_intent_deterministic(
    question: str,
    *,
    extraction: DeterministicExtractionResult | None = None,
    context_hint: ConversationContextHint | None = None,
) -> IntentClassificationStageResult:
    """Convenience wrapper around ``default_intent_classifier.classify``."""
    return default_intent_classifier.classify(
        question,
        extraction=extraction,
        context_hint=context_hint,
    )
