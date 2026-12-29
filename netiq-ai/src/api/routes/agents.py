"""Developer and administrator agent-testing API route (POST /v1/agents/test)."""

import time
from typing import Any
from fastapi import Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.agents.sql_agent import default_sql_agent
from app.llms.knowledge_agent import default_knowledge_agent
from app.llms.llm_client import default_llm_client
from app.llms.model_manager import default_model_manager
from app.llms.report_selector import default_report_selector
from app.orchestrator.chat_service import _load_knowledge_docs
from app.orchestrator.intent_understanding import IntentUnderstandingService
from app.orchestrator.planner import default_orchestration_planner
from src.schemas.intent import ExtractionStatus
from src.security.authentication import AuthManager, AuthenticationError

_intent_service = IntentUnderstandingService()


class AgentTestRequest(BaseModel):
    """Request payload for testing an individual NETIQ agent."""
    model_config = ConfigDict(extra="forbid")

    agent: str = Field(..., description="Agent ID ('intent_classifier', 'report_selector', 'orchestrator_planner', 'knowledge_agent', 'knowledge_retriever', 'sql_agent')")
    question: str = Field(..., min_length=1, max_length=4000, description="Input test question")
    circle: str | None = Field(default=None, description="Optional circle context")


class AgentTestResponse(BaseModel):
    """Standardized diagnostic response for developer agent testing."""
    status: str
    agent: str
    configured_model: str
    verified_model: dict[str, Any] | None = None
    output: Any = None
    structured_json: dict[str, Any] | list[Any] | None = None
    validation_status: str = "VALID"
    token_usage: dict[str, int] = Field(default_factory=dict)
    inference_latency_ms: int = 0
    total_latency_ms: int = 0
    error: str | None = None


async def test_agent(
    body: AgentTestRequest,
    authorization: str | None = Header(default=None, alias="Authorization"),
    x_netiq_api_key: str | None = Header(default=None, alias="X-NETIQ-API-KEY"),
) -> AgentTestResponse:
    """Execute and inspect an individual agent. Restricted to developers/administrators."""
    try:
        user = AuthManager.authenticate_incoming_request(authorization=authorization, api_key=x_netiq_api_key)
    except AuthenticationError as err:
        raise HTTPException(status_code=401, detail=str(err))

    if not (user.is_admin or user.has_role("developer")):
        raise HTTPException(
            status_code=403,
            detail="Forbidden: Developer or administrator privileges required for agent testing.",
        )

    t0 = time.perf_counter()
    configured_model = default_model_manager.get_configured_model(role=body.agent)
    cap = default_model_manager.get_model_capability(configured_model)
    verified_meta = cap.model_dump() if cap else None

    try:
        if body.agent == "intent_classifier":
            res = await default_llm_client.classify_intent(body.question)
            return AgentTestResponse(
                status="SUCCESS",
                agent=body.agent,
                configured_model=configured_model,
                verified_model=verified_meta,
                output=res.response_text,
                structured_json={"intent": res.response_text},
                token_usage={
                    "prompt_tokens": res.metrics.prompt_eval_count_tokens,
                    "completion_tokens": res.metrics.eval_count_tokens,
                },
                inference_latency_ms=int(res.metrics.total_duration_seconds * 1000),
                total_latency_ms=int((time.perf_counter() - t0) * 1000),
            )

        if body.agent == "report_selector":
            sel = default_report_selector.select_report(body.question)
            return AgentTestResponse(
                status="SUCCESS",
                agent=body.agent,
                configured_model=configured_model,
                verified_model=verified_meta,
                output=sel.explanation,
                structured_json=sel.model_dump(),
                validation_status=sel.status,
                total_latency_ms=int((time.perf_counter() - t0) * 1000),
            )

        if body.agent == "orchestrator_planner":
            plan = await default_orchestration_planner.create_plan(body.question, user=user)
            return AgentTestResponse(
                status="SUCCESS",
                agent=body.agent,
                configured_model=configured_model,
                verified_model=verified_meta,
                output=plan.explanation,
                structured_json=plan.model_dump(),
                validation_status="VALIDATED" if plan.validated else "UNVALIDATED",
                total_latency_ms=int((time.perf_counter() - t0) * 1000),
            )

        if body.agent == "knowledge_retriever":
            try:
                docs = _load_knowledge_docs(body.question, top_k=5)
                matched = [d.model_dump() for d in docs]
            except Exception as exc:
                raise HTTPException(status_code=503, detail=f"Knowledge index unavailable: {exc}") from exc
            return AgentTestResponse(
                status="SUCCESS",
                agent=body.agent,
                configured_model=configured_model,
                verified_model=verified_meta,
                output=f"Retrieved {len(matched)} local knowledge documents.",
                structured_json=matched,
                total_latency_ms=int((time.perf_counter() - t0) * 1000),
            )

        if body.agent == "knowledge_agent":
            try:
                docs = _load_knowledge_docs(body.question, top_k=5)
            except Exception as exc:
                raise HTTPException(status_code=503, detail=f"Knowledge index unavailable: {exc}") from exc
            ans = await default_knowledge_agent.answer_question(body.question, documents=docs)
            return AgentTestResponse(
                status="SUCCESS",
                agent=body.agent,
                configured_model=configured_model,
                verified_model=verified_meta,
                output=ans.answer,
                structured_json=ans.model_dump(),
                validation_status=ans.status,
                total_latency_ms=int((time.perf_counter() - t0) * 1000),
            )

        if body.agent == "sql_agent":
            intent_res = await _intent_service.understand(body.question)
            usable_intent = None if intent_res.extraction_status == ExtractionStatus.FAILED else intent_res
            sql_res = await default_sql_agent.run(  # rows come from Oracle only while LIVE_SQL_EXECUTION_ENABLED is on
                body.question,
                intent_result=usable_intent,
                user_context=user,
                explicit_circle=body.circle,
            )
            return AgentTestResponse(
                status=sql_res.status.value,
                agent=body.agent,
                configured_model=configured_model,
                verified_model=verified_meta,
                output=sql_res.answer or sql_res.final_sql or sql_res.validation_error or sql_res.readiness.reason,
                structured_json={
                    "generation_status": sql_res.status.value,
                    "question": sql_res.question,
                    "resolved_domain": sql_res.resolved_domain,
                    "resolved_report": sql_res.resolved_report,
                    "extracted_entities": intent_res.entities.model_dump(mode="json"),
                    "selected_database_objects": list(sql_res.readiness.selected_objects),
                    "selected_physical_columns": {k: list(v) for k, v in sql_res.readiness.selected_columns.items()},
                    "approved_relationships": [r.model_dump() for r in sql_res.readiness.approved_relationships],
                    "applied_business_rules": [r.rule_id for r in sql_res.readiness.required_business_rules],
                    "generation_path": sql_res.generation_path,
                    "generated_sql": sql_res.generated_sql,
                    "final_sql": sql_res.final_sql,
                    "bind_parameters": sorted(sql_res.bind_parameters.keys()),
                    "validation_status": sql_res.validation_status,
                    "execution_status": sql_res.execution_status,
                    "columns": sql_res.columns,
                    "rows": sql_res.rows,
                    "truncated": sql_res.truncated,
                    "missing_schema": {
                        "objects": list(sql_res.readiness.missing_objects),
                        "fields": list(sql_res.readiness.missing_fields),
                        "rules": list(sql_res.readiness.missing_rules),
                    },
                    "llm_invoked": sql_res.llm_invoked,
                    "cache_hit": sql_res.cache_hit,
                    "execution_latency_ms": sql_res.execution_latency_ms,
                    "performance": sql_res.performance.model_dump() if sql_res.performance else None,
                    "live_execution": sql_res.live_execution,
                },
                validation_status=sql_res.validation_status,
                inference_latency_ms=sql_res.generation_latency_ms,
                total_latency_ms=int((time.perf_counter() - t0) * 1000),
                error=sql_res.validation_error,
            )

        raise HTTPException(status_code=400, detail=f"Unknown agent '{body.agent}'.")

    except HTTPException:
        raise
    except Exception as err:
        return AgentTestResponse(
            status="ERROR",
            agent=body.agent,
            configured_model=configured_model,
            verified_model=verified_meta,
            validation_status="ERROR",
            total_latency_ms=int((time.perf_counter() - t0) * 1000),
            error=str(err),
        )
