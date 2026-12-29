"""Unified Hybrid Intent Understanding Service (WBS 3.3 Phase 7).

Combines deterministic entity extraction, deterministic intent classification,
semantic completeness assessment, single-call structured LLM inference,
evidence-aware field-level merging, temporal validation, and strict
``IntentResult`` invariant construction.
"""

from __future__ import annotations

import asyncio
from datetime import date
import logging
import re
import time
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.agents.intent_classifier import (
    ConversationContextHint,
    DeterministicClassificationOutcome,
    IntentClassificationStageResult,
    IntentClassifier,
    SemanticClassifierProtocol,
)
from app.agents.semantic_classifier import (
    SemanticClassifier,
    SemanticErrorCategory,
    SemanticExtractionError,
)
from app.llms.report_selector import ReportSelector, vs_in_report_name
from app.orchestrator.entities import (
    DeterministicExtractionResult,
    DraftNormalizationResult,
    extract_entities_deterministic,
    normalize_intent_draft,
)
from src.schemas.intent import (
    EntityOrigin,
    EntityProvenance,
    ExtractedEntities,
    ExtractionSource,
    ExtractionStatus,
    FollowUpContext,
    IntentCategory,
    IntentExtractionDraft,
    IntentResult,
    RequestedCircleScope,
    RequestedOperation,
    SubRequest,
    TechnologyConjunction,
    TimeRange,
    UnresolvedEntity,
)

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Request-Local Diagnostics Contract
# ---------------------------------------------------------------------------

class HybridUnderstandingDiagnostics(BaseModel):
    """Concurrency-safe, request-local diagnostics for hybrid NLU execution."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    correlation_id: str | None = None
    extraction_source: ExtractionSource
    classification_outcome: DeterministicClassificationOutcome
    semantic_invoked: bool = False
    semantic_required: bool = False
    completeness_passed: bool = False
    completeness_gaps: list[str] = Field(default_factory=list)
    merge_conflicts: list[str] = Field(default_factory=list)
    final_status: ExtractionStatus
    model_calls: int = 0
    repair_retries: int = 0
    deterministic_extraction_ms: float = 0.0
    classification_ms: float = 0.0
    semantic_inference_ms: float = 0.0
    merge_ms: float = 0.0
    validation_ms: float = 0.0
    total_ms: float = 0.0
    error_category: str | None = None


# ---------------------------------------------------------------------------
# Helpers: Completeness, Temporal Validation, Candidate Compatibility, Merge
# ---------------------------------------------------------------------------

def _dedupe_str(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _dedupe_ops(ops: list[RequestedOperation]) -> list[RequestedOperation]:
    seen: set[RequestedOperation] = set()
    out: list[RequestedOperation] = []
    for op in ops:
        if op not in seen:
            seen.add(op)
            out.append(op)
    return out


def _dedupe_unresolved(items: list[UnresolvedEntity]) -> list[UnresolvedEntity]:
    seen: set[tuple[str, str, str]] = set()
    out: list[UnresolvedEntity] = []
    for u in items:
        key = (u.entity_type, u.raw_value.lower(), u.reason)
        if key not in seen:
            seen.add(key)
            out.append(u)
    return out


def assess_semantic_completeness(
    question: str,
    stage: IntentClassificationStageResult,
    *,
    context_hint: ConversationContextHint | None = None,
) -> tuple[bool, list[str]]:
    """Assess whether deterministic understanding is semantically complete without an LLM."""
    gaps: list[str] = []
    ent = stage.extraction.entities

    if stage.intent is None or stage.classification_outcome == DeterministicClassificationOutcome.SEMANTIC_REQUIRED:
        gaps.append("unresolved_intent")

    if stage.requires_semantic_understanding:
        gaps.append("semantic_understanding_flagged")

    # Ranking without limit
    if (
        RequestedOperation.TOP_N in stage.operations
        or re.search(r"\b(?:top|bottom|largest|highest|lowest)\b", question, re.IGNORECASE)
    ) and ent.limit is None:
        gaps.append("missing_requested_limit")

    # Grouping without dimension
    if RequestedOperation.GROUP_BY in stage.operations and not ent.group_by:
        gaps.append("missing_grouping_field")

    # Comparison without 2 operands
    if RequestedOperation.COMPARE in stage.operations and len(stage.sub_requests) < 2:
        gaps.append("incomplete_comparison_operands")

    # Indirect quantitative comparisons ("more X than Y") unless already resolved into 2 operands + COUNT
    if re.search(r"\b(?:more|fewer|less|greater|higher|lower)\b.*\bthan\b", question, re.IGNORECASE) and not (
        len(stage.sub_requests) >= 2 and RequestedOperation.COUNT in stage.operations
    ):
        gaps.append("indirect_comparison_detected")

    # Vague overview/summary report phrasing
    if re.search(r"\boverview\s+of\b", question, re.IGNORECASE):
        gaps.append("ambiguous_overview_phrasing")

    # General FTTH inventory without specific element/node/report
    if (
        ent.domains == ["FTTH"]
        and not ent.network_elements
        and not ent.node_types
        and not ent.report_candidates
    ):
        gaps.append("ambiguous_ftth_inventory")

    # Context-dependent query without validated context
    has_usable_ctx = bool(
        context_hint
        and context_hint.context_fresh
        and (context_hint.has_previous_result or context_hint.previous_intent is not None)
    )
    if stage.requires_previous_context and not has_usable_ctx:
        gaps.append("missing_previous_context")

    # Report request with no domain, technology, node_type, network_element, ID, or report candidate (unless explicit report_id in context_hint)
    has_explicit_report_ctx = bool(context_hint and context_hint.previous_report_id)
    if stage.intent == IntentCategory.REPORT and not has_explicit_report_ctx and not any([
        ent.domains,
        ent.technologies,
        ent.node_types,
        ent.network_elements,
        ent.report_candidates,
        ent.site_ids,
        ent.node_ids,
        ent.cell_ids,
        ent.link_ids,
        ent.ip_addresses,
    ]):
        gaps.append("missing_domain_or_report_target")

    return len(gaps) == 0, gaps


def _validate_temporal_merge(
    det_time: TimeRange | None,
    llm_time: TimeRange | None,
    warnings: list[str],
    unresolved: list[UnresolvedEntity],
) -> TimeRange | None:
    """Deterministic temporal expressions always take precedence over LLM dates."""
    if det_time is not None:
        if llm_time is not None and llm_time.start_date is not None:
            if llm_time.start_date.year < 2000 or llm_time.start_date.year > 2100:
                warnings.append(
                    f"Rejected hallucinated LLM calendar boundary ({llm_time.start_date}); "
                    f"preserved deterministic relative period '{det_time.relative_period or det_time.raw_expression}'."
                )
        return det_time

    if llm_time is not None:
        for d in (llm_time.start_date, llm_time.end_date):
            if d is not None and (d.year < 2000 or d.year > 2100):
                warnings.append(f"Rejected implausible LLM calendar date '{d}'.")
                unresolved.append(
                    UnresolvedEntity(
                        entity_type="time_range",
                        raw_value=llm_time.raw_expression,
                        reason="implausible_llm_calendar_date",
                        candidate_values=[],
                    )
                )
                return TimeRange(
                    raw_expression=llm_time.raw_expression,
                    relative_period=llm_time.relative_period,
                )
    return llm_time


def _filter_compatible_report_candidates(
    candidates: list[str],
    *,
    domains: list[str],
    node_types: list[str],
    network_elements: list[str],
    catalog: dict[str, dict[str, Any]],
    warnings: list[str],
    filters: list[Any] | None = None,
) -> tuple[list[str], list[str]]:
    """Validate report candidates and sync associated report_codes against catalog."""
    kept: list[str] = []
    kept_codes: list[str] = []
    has_missing_site_filter = any(
        getattr(f, "field", "") == "missing_concept" and "site" in str(getattr(f, "value", "")).lower()
        for f in (filters or [])
    )
    for cid in candidates:
        if cid not in catalog:
            warnings.append(f"Rejected unknown report candidate '{cid}' not in catalog.")
            continue
        entry = catalog[cid]
        c_domain = str(entry.get("domain", ""))
        # Grain check: do not keep MW_CAPACITY_HOP for node-grain query without hop
        if "node" in network_elements and "hop" not in network_elements and "HOP" in cid:
            warnings.append(f"Suppressed grain-mismatched report candidate '{cid}' for node-level request.")
            continue
        # Grain check: do not keep MW_UBR_SITE_INVENTORY when primary grain is node
        if "node" in network_elements and ("site" not in network_elements or has_missing_site_filter) and "SITE_INVENTORY" in cid:
            warnings.append(f"Suppressed site-grain report candidate '{cid}' for node-level request.")
            continue
        # Node type check: GHOST belongs to RAN, not MW
        if "GHOST" in node_types and c_domain.startswith("MW"):
            warnings.append(f"Suppressed domain-mismatched report candidate '{cid}' for GHOST node request.")
            continue
        if domains and c_domain and c_domain not in domains and not (
            "MW" in domains and "MW" in c_domain
        ):
            warnings.append(f"Suppressed domain-mismatched report candidate '{cid}' (domain={c_domain}).")
            continue
        if cid not in kept:
            kept.append(cid)
            r_code = entry.get("report_code")
            if isinstance(r_code, str) and r_code and r_code not in kept_codes:
                kept_codes.append(r_code)
    return kept, kept_codes


def _validate_post_merge_completeness(
    question: str,
    *,
    intent: IntentCategory | None,
    operations: list[RequestedOperation],
    entities: ExtractedEntities,
    sub_requests: list[SubRequest],
    unresolved: list[UnresolvedEntity],
    has_explicit_report_ctx: bool = False,
) -> tuple[bool, str | None]:
    """Final semantic completeness gate applied identically after merge."""
    if any(u.entity_type in {"circle", "circle_scope", "circle_exclusion"} for u in unresolved):
        return False, None

    if re.search(r"\boverview\s+of\b", question, re.IGNORECASE) and not re.search(
        r"\b(?:explain|records?|list|data|table)\b", question, re.IGNORECASE
    ):
        return False, "Would you like an explanation of the report or a summary of its actual records?"

    if intent == IntentCategory.REPORT:
        if RequestedOperation.TOP_N in operations and entities.limit is None:
            return False, "Please specify the ranking count (for example top 5 or top 10)."
        if RequestedOperation.GROUP_BY in operations and not entities.group_by:
            return False, "Please specify the grouping dimension (for example by vendor or by circle)."
        if RequestedOperation.COMPARE in operations and len(sub_requests) < 2 and not vs_in_report_name(question):
            return False, "Please specify both comparison operands (for example two circles or two vendors)."
        if (
            entities.domains == ["FTTH"]
            and not entities.network_elements
            and not entities.node_types
            and not entities.report_candidates
        ):
            return False, "Which FTTH inventory element or report would you like to view (for example OLT, ONT, or ports)?"
        if not has_explicit_report_ctx and not any([
            entities.domains,
            entities.technologies,
            entities.node_types,
            entities.network_elements,
            entities.report_candidates,
            entities.site_ids,
            entities.node_ids,
            entities.cell_ids,
            entities.link_ids,
            entities.ip_addresses,
        ]):
            return False, "Which data would you like? For example ghost nodes, eNodeBs, MW links or a GPS audit, and the circle (like Bihar)."

    return True, None


def _build_clarification_question(
    stage: IntentClassificationStageResult,
    unresolved: list[UnresolvedEntity],
    *,
    requires_prev_ctx: bool,
    llm_clarification: str | None = None,
) -> str:
    if stage.clarification_reason and "Empty" in stage.clarification_reason:
        return "Please enter a NETIQ network inventory, audit, or knowledge question."
    if requires_prev_ctx:
        return "This request depends on a previous result. Please run or specify the target report first."
    for u in unresolved:
        if u.entity_type == "circle" and u.candidate_values:
            return f"'{u.raw_value}' is ambiguous. Did you mean {' or '.join(u.candidate_values)}?"
        if u.entity_type == "circle":
            return f"Geographic circle '{u.raw_value}' is not a canonical NETIQ circle code; please specify a valid circle."
        # Both are not built yet (one answer for PAN India plus a circle, or "all except X"): say what can be asked.
        if u.entity_type == "circle_exclusion":
            return f"I can't leave a circle out yet ('{u.raw_value}'). Please name the circles you want, or ask for PAN India."
        if u.entity_type == "circle_scope" and u.candidate_values:
            named = ", ".join(u.candidate_values)
            return (f"I can show PAN India (all circles) or {named}, but not both in one answer yet. "
                    f"Please ask for one of them, for example 'for {u.candidate_values[0]} circle' or 'for PAN India'.")
        if u.entity_type == "circle_scope":
            return ("I can show PAN India (all circles) or named circles, but not both in one answer yet. "
                    "Please ask for one of them.")
    if llm_clarification and llm_clarification.strip():
        return llm_clarification.strip()
    return "Please clarify the missing report domain, circle, or metric details."


def _rebuild_provenance(
    question: str,
    entities: ExtractedEntities,
    source: ExtractionSource,
) -> list[EntityProvenance]:
    """Rebuild verified provenance entries grounded in final entity indices."""
    prov: list[EntityProvenance] = []
    q_lower = question.lower()

    def _origin(val: str) -> EntityOrigin:
        return EntityOrigin.EXPLICIT if val.lower() in q_lower else EntityOrigin.INFERRED

    for idx, c in enumerate(entities.circles):
        prov.append(EntityProvenance(
            entity_path=f"entities.circles[{idx}]",
            normalized_value=c,
            original_text=c,
            origin=_origin(c),
            extraction_source=source,
        ))
    for idx, v in enumerate(entities.vendors):
        prov.append(EntityProvenance(
            entity_path=f"entities.vendors[{idx}]",
            normalized_value=v,
            original_text=v,
            origin=_origin(v),
            extraction_source=source,
        ))
    for idx, t in enumerate(entities.technologies):
        prov.append(EntityProvenance(
            entity_path=f"entities.technologies[{idx}]",
            normalized_value=t,
            original_text=t,
            origin=_origin(t),
            extraction_source=source,
        ))
    if entities.limit is not None:
        prov.append(EntityProvenance(
            entity_path="entities.limit",
            normalized_value=entities.limit,
            original_text=str(entities.limit),
            origin=EntityOrigin.EXPLICIT if str(entities.limit) in q_lower else EntityOrigin.INFERRED,
            extraction_source=source,
        ))
    return prov


# ---------------------------------------------------------------------------
# Unified Service
# ---------------------------------------------------------------------------

class IntentUnderstandingService:
    """Stateless unified hybrid NLU pipeline combining deterministic + semantic stages."""

    def __init__(
        self,
        *,
        intent_classifier: IntentClassifier | None = None,
        semantic_classifier: SemanticClassifierProtocol | None = None,
        report_selector: ReportSelector | None = None,
    ) -> None:
        self._report_selector = report_selector or ReportSelector()
        self._intent_classifier = intent_classifier or IntentClassifier(report_selector=self._report_selector)
        self._semantic_classifier: SemanticClassifierProtocol = semantic_classifier or SemanticClassifier(
            report_selector=self._report_selector
        )

    async def understand(
        self,
        question: str,
        *,
        context_hint: ConversationContextHint | None = None,
        reference_date: date | None = None,
        correlation_id: str | None = None,
    ) -> IntentResult:
        """Run the unified hybrid understanding pipeline and return a validated ``IntentResult``."""
        result, _ = await self.understand_with_diagnostics(
            question,
            context_hint=context_hint,
            reference_date=reference_date,
            correlation_id=correlation_id,
        )
        return result

    async def understand_with_diagnostics(
        self,
        question: str,
        *,
        context_hint: ConversationContextHint | None = None,
        reference_date: date | None = None,
        correlation_id: str | None = None,
    ) -> tuple[IntentResult, HybridUnderstandingDiagnostics]:
        """Run the unified hybrid pipeline and return both ``IntentResult`` and request-local diagnostics."""
        t_start = time.perf_counter()
        raw_q = question if question is not None else ""
        safe_q = raw_q if raw_q.strip() else "(empty)"

        # Step 1-4: Single deterministic extraction
        t_det0 = time.perf_counter()
        det: DeterministicExtractionResult = extract_entities_deterministic(
            raw_q,
            reference_date=reference_date,
            report_selector=self._report_selector,
        )
        det_ms = round((time.perf_counter() - t_det0) * 1000, 2)

        # Step 5: Deterministic intent classification reusing det
        t_cls0 = time.perf_counter()
        stage: IntentClassificationStageResult = self._intent_classifier.classify(
            raw_q,
            extraction=det,
            context_hint=context_hint,
        )
        cls_ms = round((time.perf_counter() - t_cls0) * 1000, 2)

        # Step 3: Empty input & Security/Unsupported fast exit (Zero LLM calls)
        if not raw_q.strip():
            result = IntentResult(
                original_question=safe_q,
                intent=None,
                extraction_status=ExtractionStatus.NEEDS_CLARIFICATION,
                needs_clarification=True,
                clarification_question="Please enter a NETIQ network inventory, audit, or knowledge question.",
                extraction_source=ExtractionSource.DETERMINISTIC,
                warnings=list(det.warnings),
            )
            diag = HybridUnderstandingDiagnostics(
                correlation_id=correlation_id,
                extraction_source=ExtractionSource.DETERMINISTIC,
                classification_outcome=stage.classification_outcome,
                final_status=result.extraction_status,
                deterministic_extraction_ms=det_ms,
                classification_ms=cls_ms,
                total_ms=round((time.perf_counter() - t_start) * 1000, 2),
            )
            return result, diag

        if (
            stage.intent == IntentCategory.UNSUPPORTED
            and stage.classification_outcome == DeterministicClassificationOutcome.CLASSIFIED
        ):
            result = IntentResult(
                original_question=raw_q,
                intent=IntentCategory.UNSUPPORTED,
                operations=list(stage.operations),
                entities=det.entities,
                extraction_status=ExtractionStatus.UNSUPPORTED,
                unsupported_reason=stage.unsupported_reason or "Request is outside supported NETIQ capabilities.",
                extraction_source=ExtractionSource.DETERMINISTIC,
                warnings=list(det.warnings),
            )
            diag = HybridUnderstandingDiagnostics(
                correlation_id=correlation_id,
                extraction_source=ExtractionSource.DETERMINISTIC,
                classification_outcome=stage.classification_outcome,
                final_status=result.extraction_status,
                deterministic_extraction_ms=det_ms,
                classification_ms=cls_ms,
                total_ms=round((time.perf_counter() - t_start) * 1000, 2),
            )
            return result, diag

        # Step 6-9: Semantic Completeness Assessment & Deterministic Fast Path
        is_complete, gaps = assess_semantic_completeness(raw_q, stage, context_hint=context_hint)
        has_geo_unresolved = any(
            u.entity_type in {"circle", "circle_scope", "circle_exclusion"}
            for u in det.unresolved_entities
        )

        # Phase 8: Follow-Up & Pending Clarification Resolution with Validated Context
        has_usable_ctx = bool(
            context_hint
            and context_hint.context_fresh
            and (context_hint.has_previous_result or context_hint.previous_intent is not None)
        )
        is_ctx_turn = any(
            r in stage.matched_rules
            for r in ("pending_clarification_answer", "followup_context_expression", "followup_export")
        )
        if is_ctx_turn and has_usable_ctx and context_hint is not None:
            ctx_res = self._resolve_context_turn(
                raw_q,
                det=det,
                stage=stage,
                context_hint=context_hint,
            )
            diag = HybridUnderstandingDiagnostics(
                correlation_id=correlation_id,
                extraction_source=ctx_res.extraction_source,
                classification_outcome=stage.classification_outcome,
                completeness_passed=ctx_res.extraction_status == ExtractionStatus.SUCCESS,
                completeness_gaps=gaps,
                final_status=ctx_res.extraction_status,
                deterministic_extraction_ms=det_ms,
                classification_ms=cls_ms,
                total_ms=round((time.perf_counter() - t_start) * 1000, 2),
            )
            return ctx_res, diag

        # Deterministic clarification without LLM when intent is known & geo/context/FTTH clarification is clear
        if (has_geo_unresolved or stage.requires_previous_context or "ambiguous_ftth_inventory" in gaps) and stage.intent is not None and not any(
            g in {"unresolved_intent", "semantic_understanding_flagged", "indirect_comparison_detected", "ambiguous_overview_phrasing"}
            for g in gaps
        ):
            clar_q = (
                "Which FTTH inventory element or report would you like to view (for example OLT, ONT, or ports)?"
                if "ambiguous_ftth_inventory" in gaps
                else _build_clarification_question(
                    stage,
                    det.unresolved_entities,
                    requires_prev_ctx=stage.requires_previous_context and not (context_hint and context_hint.has_previous_result),
                )
            )
            result = IntentResult(
                original_question=raw_q,
                intent=stage.intent,
                operations=list(stage.operations),
                entities=det.entities,
                sub_requests=list(stage.sub_requests),
                followup_context=stage.follow_up,
                extraction_status=ExtractionStatus.NEEDS_CLARIFICATION,
                needs_clarification=True,
                clarification_question=clar_q,
                unresolved_entities=list(det.unresolved_entities),
                extraction_source=ExtractionSource.DETERMINISTIC,
                provenance=list(det.provenance),
                warnings=list(det.warnings),
            )
            diag = HybridUnderstandingDiagnostics(
                correlation_id=correlation_id,
                extraction_source=ExtractionSource.DETERMINISTIC,
                classification_outcome=stage.classification_outcome,
                completeness_passed=False,
                completeness_gaps=gaps,
                final_status=result.extraction_status,
                deterministic_extraction_ms=det_ms,
                classification_ms=cls_ms,
                total_ms=round((time.perf_counter() - t_start) * 1000, 2),
            )
            return result, diag

        # Pure deterministic fast path (zero LLM calls)
        if is_complete and stage.intent is not None and not stage.needs_clarification and not det.unresolved_entities:
            catalog = self._report_selector.get_catalog()
            fast_warnings = list(det.warnings)
            filtered_cands, filtered_codes = _filter_compatible_report_candidates(
                det.entities.report_candidates,
                domains=det.entities.domains,
                node_types=det.entities.node_types,
                network_elements=det.entities.network_elements,
                catalog=catalog,
                warnings=fast_warnings,
                filters=det.entities.filters,
            )
            fast_entities = ExtractedEntities(
                **{
                    **det.entities.model_dump(),
                    "report_candidates": filtered_cands,
                    "report_codes": filtered_codes if filtered_cands != det.entities.report_candidates else det.entities.report_codes,
                }
            )
            post_ok, post_clar = _validate_post_merge_completeness(
                raw_q,
                intent=stage.intent,
                operations=list(stage.operations),
                entities=fast_entities,
                sub_requests=list(stage.sub_requests),
                unresolved=list(det.unresolved_entities),
                has_explicit_report_ctx=bool(context_hint and context_hint.previous_report_id),
            )
            if not post_ok:
                result = IntentResult(
                    original_question=raw_q,
                    intent=stage.intent,
                    operations=list(stage.operations),
                    entities=fast_entities,
                    sub_requests=list(stage.sub_requests),
                    followup_context=stage.follow_up,
                    extraction_status=ExtractionStatus.NEEDS_CLARIFICATION,
                    needs_clarification=True,
                    clarification_question=post_clar or "Please clarify the missing request details.",
                    extraction_source=ExtractionSource.DETERMINISTIC,
                    provenance=list(det.provenance),
                    warnings=_dedupe_str(fast_warnings),
                )
            else:
                result = IntentResult(
                    original_question=raw_q,
                    intent=stage.intent,
                    operations=list(stage.operations),
                    entities=fast_entities,
                    sub_requests=list(stage.sub_requests),
                    followup_context=stage.follow_up,
                    extraction_status=ExtractionStatus.SUCCESS,
                    extraction_source=ExtractionSource.DETERMINISTIC,
                    provenance=list(det.provenance),
                    warnings=_dedupe_str(fast_warnings),
                )
            diag = HybridUnderstandingDiagnostics(
                correlation_id=correlation_id,
                extraction_source=ExtractionSource.DETERMINISTIC,
                classification_outcome=stage.classification_outcome,
                completeness_passed=True,
                final_status=result.extraction_status,
                deterministic_extraction_ms=det_ms,
                classification_ms=cls_ms,
                total_ms=round((time.perf_counter() - t_start) * 1000, 2),
            )
            return result, diag

        # Step 10: Invoke Structured Semantic Inference
        t_sem0 = time.perf_counter()
        model_calls = 0
        repair_retries = 0
        try:
            if hasattr(self._semantic_classifier, "classify_semantic_with_diagnostics"):
                draft, sem_stats = await self._semantic_classifier.classify_semantic_with_diagnostics(  # type: ignore[attr-defined]
                    raw_q,
                    stage_result=stage,
                    context_hint=context_hint,
                )
                model_calls = int(sem_stats.get("model_calls", 1))
                repair_retries = int(sem_stats.get("retry_count", 0))
            else:
                draft = await self._semantic_classifier.classify_semantic(
                    raw_q,
                    stage_result=stage,
                    context_hint=context_hint,
                )
                stats = getattr(self._semantic_classifier, "last_call_stats", {}) or {}
                model_calls = int(stats.get("model_calls", 1))
                repair_retries = int(stats.get("retry_count", 0))
        except asyncio.CancelledError:
            raise
        except SemanticExtractionError as err:
            sem_ms = round((time.perf_counter() - t_sem0) * 1000, 2)
            return self._handle_semantic_failure(
                raw_q,
                det=det,
                stage=stage,
                err=err,
                gaps=gaps,
                det_ms=det_ms,
                cls_ms=cls_ms,
                sem_ms=sem_ms,
                t_start=t_start,
                correlation_id=correlation_id,
            )
        except Exception as err:
            sem_ms = round((time.perf_counter() - t_sem0) * 1000, 2)
            wrapped = SemanticExtractionError(
                category=__import__("app.agents.semantic_classifier", fromlist=["SemanticErrorCategory"]).SemanticErrorCategory.PROVIDER_ERROR,
                message=type(err).__name__,
            )
            return self._handle_semantic_failure(
                raw_q,
                det=det,
                stage=stage,
                err=wrapped,
                gaps=gaps,
                det_ms=det_ms,
                cls_ms=cls_ms,
                sem_ms=sem_ms,
                t_start=t_start,
                correlation_id=correlation_id,
            )

        sem_ms = round((time.perf_counter() - t_sem0) * 1000, 2)

        # Step 11-18: Normalize, Evidence-Aware Merge, Validate Invariants
        t_merge0 = time.perf_counter()
        try:
            result, merge_conflicts = self._merge_and_build_result(
                raw_q,
                det=det,
                stage=stage,
                draft=draft,
                context_hint=context_hint,
            )
        except ValueError as err:  # pydantic's too: the model's reading breaks a rule, so it counts as no reading
            log.warning("model_reading_rejected", extra={"correlation_id": correlation_id, "error_type": type(err).__name__})
            return self._handle_semantic_failure(
                raw_q, det=det, stage=stage, gaps=gaps, det_ms=det_ms, cls_ms=cls_ms, sem_ms=sem_ms, t_start=t_start,
                err=SemanticExtractionError(category=SemanticErrorCategory.INVALID_SEMANTIC_REQUEST, message=type(err).__name__),
                correlation_id=correlation_id,
            )
        merge_ms = round((time.perf_counter() - t_merge0) * 1000, 2)

        diag = HybridUnderstandingDiagnostics(
            correlation_id=correlation_id,
            extraction_source=result.extraction_source,
            classification_outcome=stage.classification_outcome,
            semantic_invoked=True,
            semantic_required=True,
            completeness_passed=result.extraction_status == ExtractionStatus.SUCCESS,
            completeness_gaps=gaps,
            merge_conflicts=merge_conflicts,
            final_status=result.extraction_status,
            model_calls=model_calls,
            repair_retries=repair_retries,
            deterministic_extraction_ms=det_ms,
            classification_ms=cls_ms,
            semantic_inference_ms=sem_ms,
            merge_ms=merge_ms,
            total_ms=round((time.perf_counter() - t_start) * 1000, 2),
        )
        log.info(
            "hybrid_intent_understanding",
            extra={
                "correlation_id": correlation_id,
                "source": result.extraction_source.value,
                "status": result.extraction_status.value,
                "model_calls": model_calls,
                "retries": repair_retries,
                "total_ms": diag.total_ms,
            },
        )
        return result, diag

    def _resolve_context_turn(
        self,
        raw_q: str,
        *,
        det: DeterministicExtractionResult,
        stage: IntentClassificationStageResult,
        context_hint: ConversationContextHint,
    ) -> IntentResult:
        """Resolve follow-up or pending clarification using validated trusted context."""
        prev_ent = context_hint.previous_entities or ExtractedEntities()
        cur_ent = det.entities
        q_lower = raw_q.strip().lower()

        inherited_fields: list[str] = []
        overridden_fields: list[str] = []
        removed_fields: list[str] = []
        sub_requests: list[SubRequest] = []

        # Base intent and operations
        final_intent = stage.intent or context_hint.previous_intent or IntentCategory.REPORT
        final_ops = _dedupe_ops(list(context_hint.previous_operations) + list(stage.operations))

        # Pending clarification short-answer resolution
        if "pending_clarification_answer" in stage.matched_rules:
            circles = list(prev_ent.circles)
            scope = prev_ent.requested_circle_scope
            domains = list(prev_ent.domains)
            vendors = list(prev_ent.vendors)
            tech = list(prev_ent.technologies)
            tech_conj = prev_ent.technology_conjunction

            if re.fullmatch(r"(?:east|up\s+east|ue)[.?!]*", q_lower):
                circles = ["UE"]
                scope = RequestedCircleScope.SPECIFIC
                overridden_fields.append("circles")
            elif re.fullmatch(r"(?:west|up\s+west|uw)[.?!]*", q_lower):
                circles = ["UW"]
                scope = RequestedCircleScope.SPECIFIC
                overridden_fields.append("circles")
            elif cur_ent.circles:
                circles = list(cur_ent.circles)
                scope = RequestedCircleScope.SPECIFIC
                overridden_fields.append("circles")

            if cur_ent.domains:
                domains = list(cur_ent.domains)
                overridden_fields.append("domains")
            if cur_ent.vendors:
                vendors = list(cur_ent.vendors)
                overridden_fields.append("vendors")
            if cur_ent.technologies:
                tech = list(cur_ent.technologies)
                overridden_fields.append("technologies")
            if re.fullmatch(r"both[.?!]*", q_lower):
                tech_conj = TechnologyConjunction.AND
                overridden_fields.append("technology_conjunction")
            if re.fullmatch(r"explanation[.?!]*", q_lower):
                final_intent = IntentCategory.KNOWLEDGE
                final_ops = [RequestedOperation.EXPLAIN]
            elif re.fullmatch(r"summary[.?!]*", q_lower):
                final_intent = IntentCategory.REPORT
                final_ops = [RequestedOperation.SUMMARY]

            merged_ent = ExtractedEntities(
                circles=circles,
                requested_circle_scope=scope,
                domains=domains,
                vendors=vendors,
                technologies=tech,
                technology_conjunction=tech_conj,
                node_types=list(prev_ent.node_types),
                network_elements=list(prev_ent.network_elements),
                report_candidates=list(prev_ent.report_candidates),
                report_codes=list(prev_ent.report_codes),
                filters=list(prev_ent.filters),
                group_by=list(prev_ent.group_by),
                limit=prev_ent.limit,
                sort_direction=prev_ent.sort_direction,
            )
            return IntentResult(
                original_question=raw_q,
                intent=final_intent,
                operations=final_ops,
                entities=merged_ent,
                followup_context=FollowUpContext(
                    is_followup=True,
                    requires_previous_context=True,
                    inherited_fields=[f for f in ("vendors", "technologies", "domains", "network_elements") if f not in overridden_fields],
                    overridden_fields=overridden_fields,
                    referenced_result_id=context_hint.previous_report_id,
                ),
                extraction_status=ExtractionStatus.SUCCESS,
                extraction_source=ExtractionSource.CONTEXT,
                provenance=list(det.provenance),
                warnings=list(det.warnings),
            )

        # Follow-up Export
        if "followup_export" in stage.matched_rules:
            return IntentResult(
                original_question=raw_q,
                intent=IntentCategory.EXPORT,
                operations=_dedupe_ops([RequestedOperation.EXPORT, *stage.operations]),
                entities=ExtractedEntities(
                    circles=list(prev_ent.circles),
                    requested_circle_scope=prev_ent.requested_circle_scope,
                    domains=list(prev_ent.domains),
                    vendors=list(prev_ent.vendors),
                    technologies=list(prev_ent.technologies),
                    node_types=list(prev_ent.node_types),
                    network_elements=list(prev_ent.network_elements),
                    report_candidates=list(prev_ent.report_candidates),
                    export_format=cur_ent.export_format or "XLSX",
                ),
                followup_context=FollowUpContext(
                    is_followup=True,
                    requires_previous_context=True,
                    inherited_fields=["entities", "report_candidates"],
                    referenced_result_id=context_hint.previous_report_id,
                ),
                extraction_status=ExtractionStatus.SUCCESS,
                extraction_source=ExtractionSource.CONTEXT,
                provenance=list(det.provenance),
                warnings=list(det.warnings),
            )

        # Explicit filter removal ("Remove the vendor filter")
        circles = list(prev_ent.circles)
        scope = prev_ent.requested_circle_scope
        domains = list(prev_ent.domains)
        vendors = list(prev_ent.vendors)
        tech = list(prev_ent.technologies)
        limit = cur_ent.limit if cur_ent.limit is not None else prev_ent.limit
        sort_dir = cur_ent.sort_direction or prev_ent.sort_direction

        if re.search(r"\b(?:remove|clear)\s+(?:the\s+)?vendor\s+filter\b", q_lower):
            vendors = []
            removed_fields.append("vendors")
        elif re.search(r"\b(?:remove|clear)\s+(?:the\s+)?circle\s+filter\b", q_lower):
            circles = []
            scope = RequestedCircleScope.UNSPECIFIED
            removed_fields.append("circles")
        elif re.search(r"\b(?:remove|clear)\s+(?:the\s+)?(?:technology|tech)\s+filter\b", q_lower):
            tech = []
            removed_fields.append("technologies")

        # Explicit replacement vs addition
        if cur_ent.circles:
            if RequestedOperation.COMPARE in final_ops and prev_ent.circles and prev_ent.circles[0] != cur_ent.circles[0]:
                # "Compare with Maharashtra" -> compare prev circle vs current circle
                c1, c2 = prev_ent.circles[0], cur_ent.circles[0]
                circles = [c1, c2]
                scope = RequestedCircleScope.SPECIFIC
                sub_requests = [
                    SubRequest(
                        sub_request_id="op_1",
                        intent=IntentCategory.REPORT,
                        operations=[RequestedOperation.LIST],
                        entities=ExtractedEntities(
                            circles=[c1],
                            requested_circle_scope=RequestedCircleScope.SPECIFIC,
                            domains=domains,
                            vendors=vendors,
                            technologies=tech,
                            node_types=list(prev_ent.node_types),
                            network_elements=list(prev_ent.network_elements),
                        ),
                        question_segment=c1,
                    ),
                    SubRequest(
                        sub_request_id="op_2",
                        intent=IntentCategory.REPORT,
                        operations=[RequestedOperation.LIST],
                        entities=ExtractedEntities(
                            circles=[c2],
                            requested_circle_scope=RequestedCircleScope.SPECIFIC,
                            domains=domains,
                            vendors=vendors,
                            technologies=tech,
                            node_types=list(prev_ent.node_types),
                            network_elements=list(prev_ent.network_elements),
                        ),
                        question_segment=c2,
                    ),
                ]
            else:
                circles = list(cur_ent.circles)
                scope = RequestedCircleScope.SPECIFIC
                overridden_fields.append("circles")
        elif "circles" not in removed_fields and circles:
            inherited_fields.append("circles")

        if cur_ent.vendors:
            vendors = list(cur_ent.vendors)
            overridden_fields.append("vendors")
        elif "vendors" not in removed_fields and vendors:
            inherited_fields.append("vendors")

        if cur_ent.technologies:
            tech = list(cur_ent.technologies)
            overridden_fields.append("technologies")
        elif "technologies" not in removed_fields and tech:
            inherited_fields.append("technologies")

        if cur_ent.domains:
            domains = list(cur_ent.domains)
            overridden_fields.append("domains")
        elif domains:
            inherited_fields.append("domains")

        merged_ent = ExtractedEntities(
            circles=circles,
            requested_circle_scope=scope,
            domains=domains,
            vendors=vendors,
            technologies=tech,
            technology_conjunction=prev_ent.technology_conjunction,
            node_types=list(cur_ent.node_types or prev_ent.node_types),
            network_elements=list(cur_ent.network_elements or prev_ent.network_elements),
            report_candidates=list(prev_ent.report_candidates),
            report_codes=list(prev_ent.report_codes),
            filters=list(prev_ent.filters),
            group_by=list(cur_ent.group_by or prev_ent.group_by),
            limit=limit,
            sort_direction=sort_dir,
        )
        return IntentResult(
            original_question=raw_q,
            intent=final_intent,
            operations=final_ops or [RequestedOperation.LIST],
            entities=merged_ent,
            sub_requests=sub_requests,
            followup_context=FollowUpContext(
                is_followup=True,
                requires_previous_context=True,
                inherited_fields=inherited_fields,
                overridden_fields=overridden_fields,
                removed_fields=removed_fields,
                referenced_result_id=context_hint.previous_report_id,
            ),
            extraction_status=ExtractionStatus.SUCCESS,
            extraction_source=ExtractionSource.CONTEXT,
            provenance=list(det.provenance),
            warnings=list(det.warnings),
        )

    def _handle_semantic_failure(
        self,
        raw_q: str,
        *,
        det: DeterministicExtractionResult,
        stage: IntentClassificationStageResult,
        err: SemanticExtractionError,
        gaps: list[str],
        det_ms: float,
        cls_ms: float,
        sem_ms: float,
        t_start: float,
        correlation_id: str | None,
    ) -> tuple[IntentResult, HybridUnderstandingDiagnostics]:
        """Handle semantic inference failure without inventing business intent or marking UNSUPPORTED."""
        if stage.needs_clarification or det.unresolved_entities:
            clar_q = _build_clarification_question(
                stage,
                det.unresolved_entities,
                requires_prev_ctx=stage.requires_previous_context,
            )
            res = IntentResult(
                original_question=raw_q,
                intent=stage.intent,
                operations=list(stage.operations),
                entities=det.entities,
                followup_context=stage.follow_up,
                extraction_status=ExtractionStatus.NEEDS_CLARIFICATION,
                needs_clarification=True,
                clarification_question=clar_q,
                unresolved_entities=list(det.unresolved_entities),
                extraction_source=ExtractionSource.DETERMINISTIC,
                warnings=[*det.warnings, f"Semantic fallback clarification ({err.category.value})."],
            )
        else:
            # Non-routable technical FAILED outcome. No intent is invented, but what the rules found is kept, so the
            # chat can still route API-first (one report fits a data question) without dropping a vendor or a date.
            res = IntentResult(
                original_question=raw_q,
                intent=None,
                operations=list(stage.operations),
                entities=det.entities,
                sub_requests=list(stage.sub_requests),
                followup_context=stage.follow_up,
                extraction_status=ExtractionStatus.FAILED,
                needs_clarification=False,
                extraction_source=ExtractionSource.DETERMINISTIC,
                warnings=[*det.warnings, f"Semantic extraction failed ({err.category.value})."],
            )

        diag = HybridUnderstandingDiagnostics(
            correlation_id=correlation_id,
            extraction_source=ExtractionSource.DETERMINISTIC,
            classification_outcome=stage.classification_outcome,
            semantic_invoked=True,
            semantic_required=True,
            completeness_passed=False,
            completeness_gaps=gaps,
            final_status=res.extraction_status,
            model_calls=err.model_calls,
            repair_retries=err.retry_count,
            deterministic_extraction_ms=det_ms,
            classification_ms=cls_ms,
            semantic_inference_ms=sem_ms,
            error_category=err.category.value,
            total_ms=round((time.perf_counter() - t_start) * 1000, 2),
        )
        return res, diag

    def _merge_and_build_result(
        self,
        raw_q: str,
        *,
        det: DeterministicExtractionResult,
        stage: IntentClassificationStageResult,
        draft: IntentExtractionDraft,
        context_hint: ConversationContextHint | None,
    ) -> tuple[IntentResult, list[str]]:
        """Evidence-aware deterministic + semantic merge and final IntentResult validation."""
        norm: DraftNormalizationResult = normalize_intent_draft(draft, original_question=raw_q)
        warnings: list[str] = [*det.warnings, *norm.warnings]
        unresolved: list[UnresolvedEntity] = _dedupe_unresolved([
            *det.unresolved_entities,
            *norm.unresolved_entities,
        ])
        merge_conflicts: list[str] = []

        det_ent = det.entities
        llm_ent = norm.entities

        # 1. Intent selection: deterministic security/combined/export wins over contradictory LLM
        final_intent = stage.intent if (stage.intent is not None and stage.matched_rules != ["deferred_to_semantic_understanding"]) else draft.intent
        if final_intent == IntentCategory.UNSUPPORTED and stage.intent != IntentCategory.UNSUPPORTED:
            # Allow LLM to identify verified unsupported if deterministic missed it
            pass

        if final_intent == IntentCategory.UNSUPPORTED:
            reason = draft.unsupported_reason or stage.unsupported_reason or "Request is not supported in NETIQ AI."
            return IntentResult(
                original_question=raw_q,
                intent=IntentCategory.UNSUPPORTED,
                operations=[],
                entities=det_ent,
                extraction_status=ExtractionStatus.UNSUPPORTED,
                unsupported_reason=reason,
                extraction_source=ExtractionSource.HYBRID,
                warnings=_dedupe_str(warnings),
            ), merge_conflicts

        # 2. Geographic Merge Policy (Conservative: explicit deterministic > LLM)
        if det_ent.circles:
            merged_circles = list(det_ent.circles)
            merged_scope = RequestedCircleScope.SPECIFIC
            if llm_ent.requested_circle_scope == RequestedCircleScope.ALL:
                merge_conflicts.append("llm_all_rejected_for_explicit_circle")
                warnings.append("Preserved explicit circle(s); rejected model-suggested ALL scope.")
            extra_llm_circles = [c for c in llm_ent.circles if c not in det_ent.circles]
            if extra_llm_circles:
                merge_conflicts.append("llm_extra_or_contradictory_circle_rejected")
                warnings.append(f"Rejected unrequested/contradictory model circle(s): {extra_llm_circles}.")
        elif det.has_geographic_conflict or any(u.entity_type in {"circle", "circle_scope", "circle_exclusion"} for u in det.unresolved_entities):
            merged_circles = []
            merged_scope = RequestedCircleScope.UNSPECIFIED
            if llm_ent.requested_circle_scope == RequestedCircleScope.ALL or llm_ent.circles:
                merge_conflicts.append("llm_geo_rejected_due_to_unresolved_explicit_geo")
        elif det_ent.requested_circle_scope == RequestedCircleScope.ALL:
            merged_circles = []
            merged_scope = RequestedCircleScope.ALL
        else:
            # No explicit deterministic circles: accept validated LLM circles only if grounded in question or context
            if llm_ent.requested_circle_scope == RequestedCircleScope.ALL:
                if re.search(r"\b(?:pan[-\s_]?india|all\s+circles?)\b", raw_q, re.IGNORECASE):
                    merged_circles = []
                    merged_scope = RequestedCircleScope.ALL
                else:
                    merge_conflicts.append("ungrounded_llm_all_rejected")
                    merged_circles = []
                    merged_scope = RequestedCircleScope.UNSPECIFIED
            else:
                merged_circles = list(llm_ent.circles)
                merged_scope = RequestedCircleScope.SPECIFIC if merged_circles else RequestedCircleScope.UNSPECIFIED

        # 3. Field-level merge (explicit deterministic preserved; LLM fills gaps)
        merged_domains = _dedupe_str([*det_ent.domains, *llm_ent.domains])
        merged_vendors = _dedupe_str([*det_ent.vendors, *llm_ent.vendors])
        merged_tech = _dedupe_str([*det_ent.technologies, *llm_ent.technologies])
        merged_tech_conj = (
            det_ent.technology_conjunction
            if det_ent.technology_conjunction != TechnologyConjunction.UNSPECIFIED
            else llm_ent.technology_conjunction
        )
        merged_node_types = _dedupe_str([*det_ent.node_types, *llm_ent.node_types])
        merged_elements = _dedupe_str([*det_ent.network_elements, *llm_ent.network_elements])
        merged_group_by = _dedupe_str([*det_ent.group_by, *llm_ent.group_by])
        merged_filters = list(det_ent.filters) or list(llm_ent.filters)
        merged_limit = det_ent.limit if det_ent.limit is not None else llm_ent.limit
        merged_sort_dir = det_ent.sort_direction or llm_ent.sort_direction
        merged_sort_by = det_ent.sort_by or llm_ent.sort_by
        merged_export = det_ent.export_format or llm_ent.export_format
        merged_cmp_dim = det_ent.comparison_dimension or llm_ent.comparison_dimension

        merged_time = _validate_temporal_merge(det_ent.time_range, llm_ent.time_range, warnings, unresolved)

        # Report candidates: allow compatible LLM candidate, reject grain/domain mismatches & sync report_codes
        catalog = self._report_selector.get_catalog()
        raw_cands = _dedupe_str([*llm_ent.report_candidates, *det_ent.report_candidates])
        merged_cands, synced_codes = _filter_compatible_report_candidates(
            raw_cands,
            domains=merged_domains,
            node_types=merged_node_types,
            network_elements=merged_elements,
            catalog=catalog,
            warnings=warnings,
            filters=merged_filters,
        )

        # Operations merge
        merged_ops = _dedupe_ops([*stage.operations, *draft.operations])
        if final_intent == IntentCategory.KNOWLEDGE and RequestedOperation.EXPORT in merged_ops:
            merged_ops = [op for op in merged_ops if op != RequestedOperation.EXPORT]

        merged_entities = ExtractedEntities(
            circles=merged_circles,
            requested_circle_scope=merged_scope,
            domains=merged_domains,
            vendors=merged_vendors,
            technologies=merged_tech,
            technology_conjunction=merged_tech_conj,
            node_types=merged_node_types,
            network_elements=merged_elements,
            report_candidates=merged_cands,
            report_codes=synced_codes or list(det_ent.report_codes) or list(llm_ent.report_codes),
            site_ids=list(det_ent.site_ids) or list(llm_ent.site_ids),
            node_ids=list(det_ent.node_ids) or list(llm_ent.node_ids),
            cell_ids=list(det_ent.cell_ids) or list(llm_ent.cell_ids),
            link_ids=list(det_ent.link_ids) or list(llm_ent.link_ids),
            ip_addresses=list(det_ent.ip_addresses) or list(llm_ent.ip_addresses),
            statuses=_dedupe_str([*det_ent.statuses, *llm_ent.statuses]),
            severities=_dedupe_str([*det_ent.severities, *llm_ent.severities]),
            filters=merged_filters,
            group_by=merged_group_by,
            metrics=_dedupe_str([*det_ent.metrics, *llm_ent.metrics]),
            sort_direction=merged_sort_dir,
            sort_by=merged_sort_by,
            limit=merged_limit,
            time_range=merged_time,
            export_format=merged_export,
            comparison_dimension=merged_cmp_dim,
        )

        # 4. Compound / Comparison Sub-Requests Merge
        merged_sub_requests = list(norm.sub_requests)
        if not merged_sub_requests and stage.sub_requests:
            merged_sub_requests = list(stage.sub_requests)
        elif (
            RequestedOperation.COMPARE in merged_ops
            and len(merged_sub_requests) < 2
            and len(merged_circles) == 2
        ):
            # Construct independent comparison operands when shared attributes apply to both circles
            merged_sub_requests = [
                SubRequest(
                    sub_request_id=f"op_{idx + 1}",
                    intent=IntentCategory.REPORT,
                    operations=[op for op in merged_ops if op != RequestedOperation.COMPARE] or [RequestedOperation.LIST],
                    entities=ExtractedEntities(
                        circles=[c],
                        requested_circle_scope=RequestedCircleScope.SPECIFIC,
                        domains=merged_domains,
                        vendors=merged_vendors if len(merged_vendors) <= 1 else [],
                        technologies=merged_tech if len(merged_tech) <= 1 else [],
                        node_types=merged_node_types,
                        network_elements=merged_elements,
                    ),
                    question_segment=c,
                )
                for idx, c in enumerate(merged_circles)
            ]

        # 5. Follow-up context boundary (never fabricate context or trust model result IDs)
        has_prev = bool(context_hint and context_hint.has_previous_result)
        is_followup = stage.follow_up.is_followup or draft.is_followup
        requires_prev = stage.requires_previous_context or draft.requires_previous_context
        followup_ctx = FollowUpContext(
            is_followup=is_followup,
            requires_previous_context=requires_prev,
            referenced_result_id=context_hint.previous_report_id if has_prev and context_hint else None,
        )

        # 6. Final Clarification vs SUCCESS decision
        for term in draft.unresolved_terms:
            if term and not any(u.raw_value.lower() == term.lower() for u in unresolved):
                unresolved.append(
                    UnresolvedEntity(
                        entity_type="term",
                        raw_value=term,
                        reason="semantic_unresolved_term",
                        candidate_values=[],
                    )
                )

        has_geo_unresolved = any(
            u.entity_type in {"circle", "circle_scope", "circle_exclusion"}
            for u in unresolved
        )
        missing_prev = requires_prev and not has_prev
        post_ok, post_clar = _validate_post_merge_completeness(
            raw_q,
            intent=final_intent,
            operations=merged_ops,
            entities=merged_entities,
            sub_requests=merged_sub_requests,
            unresolved=unresolved,
            has_explicit_report_ctx=bool(context_hint and context_hint.previous_report_id),
        )
        needs_clar = bool(
            has_geo_unresolved
            or det.has_geographic_conflict
            or missing_prev
            or draft.needs_clarification
            or not post_ok
            or (final_intent == IntentCategory.COMBINED and len(merged_sub_requests) < 2)
        )

        status = ExtractionStatus.NEEDS_CLARIFICATION if needs_clar else ExtractionStatus.SUCCESS
        clar_q = (
            post_clar
            if (not post_ok and post_clar)
            else (
                _build_clarification_question(
                    stage,
                    unresolved,
                    requires_prev_ctx=missing_prev,
                    llm_clarification=draft.clarification_question,
                )
                if needs_clar
                else None
            )
        )

        provenance = _rebuild_provenance(raw_q, merged_entities, ExtractionSource.HYBRID)

        result = IntentResult(
            original_question=raw_q,
            intent=final_intent,
            operations=merged_ops,
            entities=merged_entities,
            sub_requests=merged_sub_requests,
            followup_context=followup_ctx,
            extraction_status=status,
            needs_clarification=needs_clar,
            clarification_question=clar_q,
            unresolved_entities=unresolved,
            extraction_source=ExtractionSource.HYBRID,
            provenance=provenance,
            warnings=_dedupe_str(warnings),
        )
        return result, merge_conflicts
