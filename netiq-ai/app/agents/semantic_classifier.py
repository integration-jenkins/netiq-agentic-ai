"""Structured LLM-based semantic intent & entity extraction (WBS 3.3 Phase 6).

Implements ``SemanticClassifierProtocol`` using the existing ``LLMClient`` and
``structured_understanding`` role (Qwen3 4B via Ollama) in a single structured
inference call returning a validated ``IntentExtractionDraft``.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
from enum import Enum
import logging
import re
import time
from typing import Any, Literal

from pydantic import ValidationError

from app.agents.intent_classifier import (
    ConversationContextHint,
    IntentClassificationStageResult,
)
from app.llms.llm_client import LLMClient, default_llm_client
from app.llms.model_registry import ModelVerificationError
from app.llms.prompts import SEMANTIC_UNDERSTANDING_SYSTEM_PROMPT
from app.llms.report_selector import ReportSelector
from app.orchestrator.entities import (
    DraftNormalizationResult,
    normalize_intent_draft,
)
from src.adapters.llm.provider import (
    LLMProviderError,
    OllamaConcurrencyLimitError,
    OllamaConnectionError,
    OllamaModelNotFoundError,
    OllamaTimeoutError,
)
from src.schemas.intent import (
    CANONICAL_GEOGRAPHIC_CIRCLES,
    IntentCategory,
    IntentExtractionDraft,
    RequestedOperation,
)

log = logging.getLogger(__name__)


class SemanticErrorCategory(str, Enum):
    """Typed failure categories distinguishing technical errors from UNSUPPORTED intent."""
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    MODEL_IDENTITY_FAILURE = "MODEL_IDENTITY_FAILURE"
    TIMEOUT = "TIMEOUT"
    CONNECTION_ERROR = "CONNECTION_ERROR"
    STRUCTURED_OUTPUT_UNSUPPORTED = "STRUCTURED_OUTPUT_UNSUPPORTED"
    INVALID_JSON = "INVALID_JSON"
    INVALID_SCHEMA = "INVALID_SCHEMA"
    INCOMPLETE_GENERATION = "INCOMPLETE_GENERATION"
    INVALID_SEMANTIC_REQUEST = "INVALID_SEMANTIC_REQUEST"
    PROVIDER_ERROR = "PROVIDER_ERROR"


class SemanticExtractionError(Exception):
    """Controlled failure raised when structured LLM extraction cannot produce a valid draft."""

    def __init__(
        self,
        category: SemanticErrorCategory,
        message: str,
        *,
        model_calls: int = 0,
        retry_count: int = 0,
    ) -> None:
        super().__init__(message)
        self.category = category
        self.message = message
        self.model_calls = model_calls
        self.retry_count = retry_count


_SENSITIVE_PATTERN_RE = re.compile(
    r"(?:password|secret|token|cookie|authorization|bearer|jsessionid)\s*[:=]\s*\S+",
    re.IGNORECASE,
)


def _sanitize_error_text(exc: Exception) -> str:
    """Return a safe, redacted error summary without leaking raw payloads or credentials."""
    text = str(exc).strip().replace("\n", " ")
    text = _SENSITIVE_PATTERN_RE.sub("[REDACTED]", text)
    if not text:
        return type(exc).__name__
    return f"{type(exc).__name__}: {text[:120]}"


_LAST_CALL_STATS_VAR: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "semantic_last_call_stats",
    default=None,
)


class SemanticClassifier:
    """Single-call structured semantic classifier implementing ``SemanticClassifierProtocol``."""

    def __init__(
        self,
        *,
        llm_client: LLMClient | None = None,
        role: str = "structured_understanding",
        format_mode: Literal["schema", "json"] = "schema",
        max_repair_retries: int = 1,
        report_selector: ReportSelector | None = None,
        overall_timeout_seconds: float | None = 15.0,
    ) -> None:
        if max_repair_retries < 0 or max_repair_retries > 1:
            raise ValueError("max_repair_retries must be 0 or 1 to preserve bounded latency.")
        self.llm_client = llm_client or default_llm_client
        self.role = role
        self.format_mode = format_mode
        self.max_repair_retries = max_repair_retries
        self._report_selector = report_selector or ReportSelector()
        self.overall_timeout_seconds = overall_timeout_seconds

    @property
    def last_call_stats(self) -> dict[str, Any]:
        """Request-local diagnostics for the current async context (concurrency-safe)."""
        return dict(_LAST_CALL_STATS_VAR.get() or {})

    def build_prompt_context(
        self,
        question: str,
        *,
        stage_result: IntentClassificationStageResult,
        context_hint: ConversationContextHint | None = None,
    ) -> str:
        """Build a compact, non-privileged prompt context for structured inference."""
        ent = stage_result.extraction.entities
        unresolved = [
            f"{u.entity_type}:{u.raw_value}({u.reason})"
            for u in stage_result.extraction.unresolved_entities
        ]
        # Discover relevant catalog candidates without inventing a new retrieval system
        catalog = self._report_selector.get_catalog()
        candidate_lines: list[str] = []
        for rep_id in ent.report_candidates[:5]:
            entry = catalog.get(rep_id, {})
            candidate_lines.append(
                f"{rep_id} (domain={entry.get('domain', '')}, name={entry.get('name', '')})"
            )
        if not candidate_lines:
            sel = self._report_selector.select_report(question)
            for cid in sel.candidate_ids[:5]:
                entry = catalog.get(cid, {})
                candidate_lines.append(
                    f"{cid} (domain={entry.get('domain', '')}, name={entry.get('name', '')})"
                )

        ctx_line = "none"
        if context_hint and context_hint.has_previous_result:
            ctx_line = (
                f"has_previous_result=true, previous_intent={context_hint.previous_intent.value if context_hint.previous_intent else 'unknown'}, "
                f"previous_domain={context_hint.previous_domain or 'unknown'}, "
                f"previous_report_id={context_hint.previous_report_id or 'unknown'}"
            )

        lines = [
            f"User Question: {question.strip()}",
            f"Deterministic Intent Hint: {stage_result.intent.value if stage_result.intent else 'UNDECIDED'} (rules={','.join(stage_result.matched_rules)})",
            f"Deterministic Operations: {[op.value for op in stage_result.operations]}",
            f"Verified Entities: circles={ent.circles}, scope={ent.requested_circle_scope.value}, domains={ent.domains}, vendors={ent.vendors}, technologies={ent.technologies}, node_types={ent.node_types}, site_ids={ent.site_ids}, node_ids={ent.node_ids}, cell_ids={ent.cell_ids}, link_ids={ent.link_ids}, ip_addresses={ent.ip_addresses}",
            f"Unresolved Mentions: {unresolved or 'none'}",
            f"Catalog Candidates: {candidate_lines or 'none (do not assume UNSUPPORTED solely from NO_MATCH)'}",
            f"Conversation Hint: {ctx_line}",
            f"Supported Intents: {[c.value for c in IntentCategory]}",
            f"Supported Operations: {[o.value for o in RequestedOperation]}",
            f"Canonical Geographic Circles ({len(CANONICAL_GEOGRAPHIC_CIRCLES)}): {sorted(CANONICAL_GEOGRAPHIC_CIRCLES)}",
            "Output strictly one IntentExtractionDraft JSON object:",
        ]
        return "\n".join(lines)

    def _resolve_format_payload(self) -> str | dict[str, Any]:
        if self.format_mode == "json":
            return "json"
        return IntentExtractionDraft.model_json_schema()

    def _validate_response_text(self, response_text: str, *, done: bool, done_reason: str | None) -> IntentExtractionDraft:
        if not done:
            raise SemanticExtractionError(
                SemanticErrorCategory.INCOMPLETE_GENERATION,
                "Model generation did not complete (done=false).",
            )
        if done_reason == "length":
            raise SemanticExtractionError(
                SemanticErrorCategory.INCOMPLETE_GENERATION,
                "Model generation hit token limit (done_reason=length); output may be truncated.",
            )
        cleaned = (response_text or "").strip()
        if not cleaned:
            raise SemanticExtractionError(
                SemanticErrorCategory.INVALID_JSON,
                "Model returned empty structured response.",
            )
        if cleaned.startswith("["):
            raise SemanticExtractionError(
                SemanticErrorCategory.INVALID_SCHEMA,
                "Unexpected top-level JSON array; expected IntentExtractionDraft object.",
            )
        try:
            return IntentExtractionDraft.model_validate_json(cleaned)
        except ValidationError as exc:
            # Distinguish JSON syntax error vs schema field/enum/extra validation error
            err_str = str(exc)
            if "Invalid JSON" in err_str or "EOF while parsing" in err_str:
                cat = (
                    SemanticErrorCategory.INCOMPLETE_GENERATION
                    if done_reason == "length"
                    else SemanticErrorCategory.INVALID_JSON
                )
            else:
                cat = SemanticErrorCategory.INVALID_SCHEMA
            raise SemanticExtractionError(
                cat,
                f"Structured output validation failed ({cat.value}).",
            ) from exc

    async def classify_semantic_with_diagnostics(
        self,
        question: str,
        *,
        stage_result: IntentClassificationStageResult,
        context_hint: ConversationContextHint | None = None,
    ) -> tuple[IntentExtractionDraft, dict[str, Any]]:
        """Run semantic classification and return both the draft and request-local diagnostics."""
        draft = await self.classify_semantic(
            question,
            stage_result=stage_result,
            context_hint=context_hint,
        )
        return draft, self.last_call_stats

    async def classify_semantic(
        self,
        question: str,
        *,
        stage_result: IntentClassificationStageResult,
        context_hint: ConversationContextHint | None = None,
    ) -> IntentExtractionDraft:
        """Infer structured intent and entities in a single Ollama call (bounded max 1 repair retry & deadline)."""
        coro = self._classify_semantic_impl(
            question,
            stage_result=stage_result,
            context_hint=context_hint,
        )
        if self.overall_timeout_seconds is not None and self.overall_timeout_seconds > 0:
            # Wait for a turn with the AI model first and keep it for both calls: on a busy server the deadline
            # used to run out while the question was still waiting behind other AI calls.
            turn = getattr(getattr(self.llm_client, "provider", None), "turn", None)
            try:
                async with turn() if turn else contextlib.nullcontext():
                    return await asyncio.wait_for(coro, timeout=self.overall_timeout_seconds)
            except asyncio.TimeoutError as exc:
                self._record_and_log(
                    model="timeout",
                    prompt_chars=0,
                    latency_ms=round(self.overall_timeout_seconds * 1000),
                    tokens_in=0,
                    tokens_out=0,
                    validation_ok=False,
                    error_category=SemanticErrorCategory.TIMEOUT.value,
                    retry_count=0,
                    model_calls=0,
                )
                raise SemanticExtractionError(
                    SemanticErrorCategory.TIMEOUT,
                    f"Semantic processing exceeded overall deadline ({self.overall_timeout_seconds}s).",
                    model_calls=0,
                    retry_count=0,
                ) from exc
        return await coro

    async def _classify_semantic_impl(
        self,
        question: str,
        *,
        stage_result: IntentClassificationStageResult,
        context_hint: ConversationContextHint | None = None,
    ) -> IntentExtractionDraft:
        """Infer structured intent and entities in a single Ollama call (bounded max 1 repair retry)."""
        clean_q = (question or "").strip()
        if not clean_q:
            raise SemanticExtractionError(
                SemanticErrorCategory.INVALID_SEMANTIC_REQUEST,
                "Cannot run semantic extraction on an empty question.",
            )

        prompt = self.build_prompt_context(
            clean_q,
            stage_result=stage_result,
            context_hint=context_hint,
        )
        fmt = self._resolve_format_payload()
        model_calls = 0
        retry_count = 0
        wall_start = time.perf_counter()

        last_err: SemanticExtractionError | None = None
        current_prompt = prompt

        for attempt in range(1 + self.max_repair_retries):
            if attempt > 0:
                retry_count += 1
                current_prompt = (
                    f"{prompt}\n\n"
                    f"Previous output failed {last_err.category.value if last_err else 'validation'}. "
                    "Return ONLY a valid, complete IntentExtractionDraft JSON object with no extra fields."
                )

            model_calls += 1
            try:
                result = await self.llm_client.generate_completion(
                    prompt=current_prompt,
                    system_prompt=SEMANTIC_UNDERSTANDING_SYSTEM_PROMPT,
                    role=self.role,
                    format=fmt,
                )
            except ModelVerificationError as exc:
                self._record_and_log(
                    model="blocked",
                    prompt_chars=len(current_prompt),
                    latency_ms=round((time.perf_counter() - wall_start) * 1000),
                    tokens_in=0,
                    tokens_out=0,
                    validation_ok=False,
                    error_category=SemanticErrorCategory.MODEL_IDENTITY_FAILURE.value,
                    retry_count=retry_count,
                    model_calls=model_calls,
                )
                raise SemanticExtractionError(
                    SemanticErrorCategory.MODEL_IDENTITY_FAILURE,
                    _sanitize_error_text(exc),
                    model_calls=model_calls,
                    retry_count=retry_count,
                ) from exc
            except OllamaModelNotFoundError as exc:
                raise SemanticExtractionError(
                    SemanticErrorCategory.MODEL_UNAVAILABLE,
                    _sanitize_error_text(exc),
                    model_calls=model_calls,
                    retry_count=retry_count,
                ) from exc
            except OllamaTimeoutError as exc:
                raise SemanticExtractionError(
                    SemanticErrorCategory.TIMEOUT,
                    _sanitize_error_text(exc),
                    model_calls=model_calls,
                    retry_count=retry_count,
                ) from exc
            except (OllamaConnectionError, OllamaConcurrencyLimitError) as exc:
                raise SemanticExtractionError(
                    SemanticErrorCategory.CONNECTION_ERROR,
                    _sanitize_error_text(exc),
                    model_calls=model_calls,
                    retry_count=retry_count,
                ) from exc
            except LLMProviderError as exc:
                msg = _sanitize_error_text(exc)
                cat = (
                    SemanticErrorCategory.STRUCTURED_OUTPUT_UNSUPPORTED
                    if "format" in msg.lower() or "schema" in msg.lower()
                    else SemanticErrorCategory.PROVIDER_ERROR
                )
                raise SemanticExtractionError(
                    cat,
                    msg,
                    model_calls=model_calls,
                    retry_count=retry_count,
                ) from exc

            try:
                draft = self._validate_response_text(
                    result.response_text,
                    done=result.done,
                    done_reason=result.done_reason,
                )
                self._record_and_log(
                    model=result.model,
                    prompt_chars=len(current_prompt),
                    latency_ms=round((time.perf_counter() - wall_start) * 1000),
                    tokens_in=result.metrics.prompt_eval_count_tokens,
                    tokens_out=result.metrics.eval_count_tokens,
                    validation_ok=True,
                    error_category=None,
                    retry_count=retry_count,
                    model_calls=model_calls,
                )
                return draft
            except SemanticExtractionError as val_err:
                last_err = SemanticExtractionError(
                    val_err.category,
                    val_err.message,
                    model_calls=model_calls,
                    retry_count=retry_count,
                )
                if attempt >= self.max_repair_retries:
                    self._record_and_log(
                        model=result.model,
                        prompt_chars=len(current_prompt),
                        latency_ms=round((time.perf_counter() - wall_start) * 1000),
                        tokens_in=result.metrics.prompt_eval_count_tokens,
                        tokens_out=result.metrics.eval_count_tokens,
                        validation_ok=False,
                        error_category=val_err.category.value,
                        retry_count=retry_count,
                        model_calls=model_calls,
                    )
                    raise last_err

        assert last_err is not None
        raise last_err

    def validate_semantic_draft(
        self,
        draft: IntentExtractionDraft,
        *,
        original_question: str,
        stage_result: IntentClassificationStageResult,
    ) -> DraftNormalizationResult:
        """NETIQ metadata validation boundary reusing Phase 4 normalization.

        Ensures explicit deterministic geographic requirements cannot be overwritten
        by model-generated values and does not mark the draft execution-ready.
        """
        norm = normalize_intent_draft(draft, original_question=original_question)
        det_unresolved_geo = [
            u for u in stage_result.extraction.unresolved_entities
            if u.entity_type in {"circle", "circle_scope", "circle_exclusion"}
        ]
        det_circles = stage_result.extraction.entities.circles
        combined_unresolved = list(norm.unresolved_entities)
        for u in det_unresolved_geo:
            if u not in combined_unresolved:
                combined_unresolved.append(u)

        needs_clar = norm.needs_clarification or bool(det_unresolved_geo) or stage_result.extraction.has_geographic_conflict
        clar_reason = norm.clarification_reason or stage_result.extraction.clarification_reason

        # Preserve explicit deterministic circles if model omitted them, or flag conflict
        if det_circles and not norm.entities.circles and norm.entities.requested_circle_scope.value == "ALL":
            needs_clar = True
            clar_reason = clar_reason or "Explicit deterministic circle cannot be overwritten by ALL scope."

        if combined_unresolved != norm.unresolved_entities or needs_clar != norm.needs_clarification:
            return DraftNormalizationResult(
                entities=norm.entities,
                sub_requests=norm.sub_requests,
                unresolved_entities=combined_unresolved,
                provenance=norm.provenance,
                warnings=norm.warnings,
                needs_clarification=needs_clar,
                clarification_reason=clar_reason,
            )
        return norm

    def _record_and_log(
        self,
        *,
        model: str,
        prompt_chars: int,
        latency_ms: int,
        tokens_in: int,
        tokens_out: int,
        validation_ok: bool,
        error_category: str | None,
        retry_count: int,
        model_calls: int,
    ) -> None:
        stats = {
            "role": self.role,
            "model": model,
            "prompt_chars": prompt_chars,
            "latency_ms": latency_ms,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "validation_ok": validation_ok,
            "error_category": error_category,
            "retry_count": retry_count,
            "model_calls": model_calls,
        }
        _LAST_CALL_STATS_VAR.set(stats)
        log.info("semantic_extraction", extra=stats)
