"""NETIQ SQL Agent: schema-grounded Oracle 19c SQL planning, generation, and validation.

Generation-only pipeline (LIVE_SQL_EXECUTION_ENABLED stays OFF; never connects to Oracle).
"""

from __future__ import annotations

import time
from typing import Any

from app.llms.llm_client import LLMClient, default_llm_client
from app.sql.planner import build_sql_query_plan, compile_deterministic_oracle_sql
from app.sql.readiness_and_selector import check_schema_readiness_and_select
from app.sql.registry import UnifiedSchemaRegistry, get_schema_registry
from src.schemas.intent import IntentResult
from src.schemas.sql_registry import (
    SchemaReadinessStatus,
    SQLAgentResult,
    SQLGenerationStatus,
)
from src.schemas.user import UserContext
from src.security.circle_access import UnauthorizedCircleError
from src.security.sql_guard import OracleSQLGuard, SQLSecurityError

_READINESS_TO_GEN_STATUS = {
    SchemaReadinessStatus.UNSUPPORTED: SQLGenerationStatus.UNSUPPORTED,
    SchemaReadinessStatus.UNAUTHORIZED: SQLGenerationStatus.UNAUTHORIZED,
    SchemaReadinessStatus.NEEDS_CLARIFICATION: SQLGenerationStatus.NEEDS_CLARIFICATION,
    SchemaReadinessStatus.INSUFFICIENT_SCHEMA: SQLGenerationStatus.INSUFFICIENT_SCHEMA,
    SchemaReadinessStatus.DOMAIN_METADATA_PENDING: SQLGenerationStatus.DOMAIN_METADATA_PENDING,
    SchemaReadinessStatus.PARTIAL: SQLGenerationStatus.INSUFFICIENT_SCHEMA,
}


def _strip_sql_fences(raw: str) -> str:
    txt = raw.strip()
    if txt.startswith("```"):
        lines = txt.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        txt = "\n".join(lines).strip()
    return txt.rstrip(";").strip()


class SQLAgent:
    """Hybrid deterministic + LLM Oracle 19c SQL generation agent."""

    def __init__(
        self,
        llm_client: LLMClient | None = None,
        registry: UnifiedSchemaRegistry | None = None,
    ) -> None:
        self.llm_client = llm_client or default_llm_client
        self.registry = registry or get_schema_registry()

    async def generate(
        self,
        question: str,
        *,
        intent_result: IntentResult | None = None,
        user_context: UserContext,
        request_context: dict[str, Any] | None = None,
        explicit_circle: str | None = None,
        force_llm: bool = False,
    ) -> SQLAgentResult:
        """Plan, generate, circle-enforce, and AST-validate Oracle SQL without executing it."""
        t0 = time.perf_counter()

        readiness, effective_circles = check_schema_readiness_and_select(
            question,
            intent_result=intent_result,
            user=user_context,
            explicit_circle=explicit_circle,
            registry=self.registry,
        )
        if readiness.status != SchemaReadinessStatus.READY:
            return SQLAgentResult(
                status=_READINESS_TO_GEN_STATUS.get(readiness.status, SQLGenerationStatus.FAILED),
                question=question,
                resolved_domain=readiness.domain,
                resolved_report=readiness.report_id,
                readiness=readiness,
                validation_status=readiness.status.value,
                validation_error=readiness.reason,
                clarification_question=readiness.clarification_question,
                total_latency_ms=int((time.perf_counter() - t0) * 1000),
                live_execution=False,
            )

        plan = build_sql_query_plan(
            question,
            intent_result=intent_result,
            readiness=readiness,
            effective_circles=effective_circles,
            request_id=(request_context or {}).get("request_id"),
        )

        # Path A: Deterministic AST/plan compilation for supported common patterns
        if not force_llm:
            det_sql, binds = compile_deterministic_oracle_sql(plan, registry=self.registry)
            return self._validate_and_finalize(
                question=question,
                readiness=readiness,
                plan=plan,
                proposed_sql=det_sql,
                binds=binds,
                user_context=user_context,
                generation_path="DETERMINISTIC",
                model_used=None,
                llm_invoked=False,
                repair_attempts=0,
                generation_latency_ms=0,
                t0=t0,
            )

        # Path B: LLM-assisted generation using focused schema fragment + 1 bounded repair
        t_llm = time.perf_counter()
        llm_res = await self.llm_client.generate_sql(question, schema_info=readiness.focused_schema_ddl)
        llm_ms = int((time.perf_counter() - t_llm) * 1000)
        proposed_sql = _strip_sql_fences(llm_res.response_text)

        if "-- INSUFFICIENT_SCHEMA" in proposed_sql.upper():
            return SQLAgentResult(
                status=SQLGenerationStatus.INSUFFICIENT_SCHEMA,
                question=question,
                resolved_domain=readiness.domain,
                resolved_report=readiness.report_id,
                readiness=readiness,
                query_plan=plan,
                generation_path="LLM",
                generated_sql=proposed_sql,
                validation_status="INSUFFICIENT_SCHEMA",
                validation_error="Model indicated supplied focused schema is insufficient.",
                model_used=llm_res.model_name,
                llm_invoked=True,
                generation_latency_ms=llm_ms,
                total_latency_ms=int((time.perf_counter() - t0) * 1000),
                live_execution=False,
            )

        res = self._validate_and_finalize(
            question=question,
            readiness=readiness,
            plan=plan,
            proposed_sql=proposed_sql,
            binds={},
            user_context=user_context,
            generation_path="LLM",
            model_used=llm_res.model_name,
            llm_invoked=True,
            repair_attempts=0,
            generation_latency_ms=llm_ms,
            t0=t0,
        )
        if res.status == SQLGenerationStatus.GUARD_REJECTED and res.validation_error:
            # At most one bounded repair attempt for guard syntax/column errors (never auth failures)
            repair_prompt = (
                f"{question}\n\nPrevious SQL failed validation with: {res.validation_error}\n"
                "Fix the SQL using ONLY the supplied focused schema."
            )
            t_rep = time.perf_counter()
            rep_res = await self.llm_client.generate_sql(repair_prompt, schema_info=readiness.focused_schema_ddl)
            rep_ms = int((time.perf_counter() - t_rep) * 1000)
            rep_sql = _strip_sql_fences(rep_res.response_text)
            if "-- INSUFFICIENT_SCHEMA" not in rep_sql.upper():
                return self._validate_and_finalize(
                    question=question,
                    readiness=readiness,
                    plan=plan,
                    proposed_sql=rep_sql,
                    binds={},
                    user_context=user_context,
                    generation_path="LLM",
                    model_used=rep_res.model_name,
                    llm_invoked=True,
                    repair_attempts=1,
                    generation_latency_ms=llm_ms + rep_ms,
                    t0=t0,
                )
        return res

    def _validate_and_finalize(
        self,
        *,
        question: str,
        readiness: Any,
        plan: Any,
        proposed_sql: str,
        binds: dict[str, Any],
        user_context: UserContext,
        generation_path: str,
        model_used: str | None,
        llm_invoked: bool,
        repair_attempts: int,
        generation_latency_ms: int,
        t0: float,
    ) -> SQLAgentResult:
        try:
            # Pass 1: Structural & schema validation (for LLM path, circle may be injected next)
            if generation_path == "DETERMINISTIC":
                OracleSQLGuard.validate_query(
                    proposed_sql,
                    user=user_context,
                    max_rows=plan.effective_row_limit,
                    bind_params=binds,
                )
                final_sql, final_binds = proposed_sql, binds
            else:
                enforced_sql, final_binds = OracleSQLGuard.enforce_circle_scope(
                    proposed_sql, user=user_context, bind_params=binds
                )
                final_sql = OracleSQLGuard.validate_query(
                    enforced_sql,
                    user=user_context,
                    max_rows=plan.effective_row_limit,
                    bind_params=final_binds,
                )
        except UnauthorizedCircleError as auth_err:
            return SQLAgentResult(
                status=SQLGenerationStatus.UNAUTHORIZED,
                question=question,
                resolved_domain=readiness.domain,
                resolved_report=readiness.report_id,
                readiness=readiness,
                query_plan=plan,
                generation_path=generation_path,
                generated_sql=proposed_sql,
                bind_parameters=binds,
                validation_status="UNAUTHORIZED",
                validation_error=str(auth_err),
                model_used=model_used,
                llm_invoked=llm_invoked,
                repair_attempts=repair_attempts,
                generation_latency_ms=generation_latency_ms,
                total_latency_ms=int((time.perf_counter() - t0) * 1000),
                live_execution=False,
            )
        except SQLSecurityError as sec_err:
            return SQLAgentResult(
                status=SQLGenerationStatus.GUARD_REJECTED,
                question=question,
                resolved_domain=readiness.domain,
                resolved_report=readiness.report_id,
                readiness=readiness,
                query_plan=plan,
                generation_path=generation_path,
                generated_sql=proposed_sql,
                bind_parameters=binds,
                validation_status="REJECTED_BY_SQL_GUARD",
                validation_error=str(sec_err),
                model_used=model_used,
                llm_invoked=llm_invoked,
                repair_attempts=repair_attempts,
                generation_latency_ms=generation_latency_ms,
                total_latency_ms=int((time.perf_counter() - t0) * 1000),
                live_execution=False,
            )

        return SQLAgentResult(
            status=SQLGenerationStatus.SUCCESS,
            question=question,
            resolved_domain=readiness.domain,
            resolved_report=readiness.report_id,
            readiness=readiness,
            query_plan=plan,
            generation_path=generation_path,
            generated_sql=proposed_sql,
            final_sql=final_sql,
            bind_parameters=final_binds,
            validation_status="VALIDATED_READ_ONLY",
            model_used=model_used,
            llm_invoked=llm_invoked,
            repair_attempts=repair_attempts,
            generation_latency_ms=generation_latency_ms,
            total_latency_ms=int((time.perf_counter() - t0) * 1000),
            live_execution=False,
        )


default_sql_agent = SQLAgent()
