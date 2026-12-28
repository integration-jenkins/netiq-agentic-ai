"""Structured execution planning and pre-execution validation engine."""

import json
import uuid
from typing import Any
from app.llms.llm_client import default_llm_client
from app.llms.report_selector import default_report_selector
from src.adapters.netiq_http.allowed_api import default_allowlist_policy
from src.adapters.netiq_http.client import report_path
from src.schemas.execution_plan import ExecutionPlan, ExecutionStep, PlanIntent
from src.schemas.reports import ReportQuery
from src.schemas.user import UserContext
from src.security.circle_access import CircleAccessPolicy, UnauthorizedCircleError
from src.session.identity import normalize_circle
from src.settings.env import settings
from src.settings.loader import load_limits_config, load_report_catalog, load_report_definition

# Approved agent execution tools
APPROVED_TOOLS = {
    "report_retrieval",
    "knowledge_retrieval",
    "sql_retrieval",
}


# Reports NETIQ has, but the assistant cannot call yet (reports with no API at all are found from their YAML).
# The 3 MW views share a report code with MW_PLANNED_VS_CONFIGURED in the catalog, but NETIQ's Java code serves them
# from POST /api/plannedVsConfigured/{parameter} (filters.type CONFIGURATION_VALIDATION / PLANNED_NOT_DEPLOYED):
# calling the shared code would show the planned-vs-configured link table under their names. That API is on the
# allowed list (read-only); what's missing is the {type} and filters.type NETIQ's own screen sends for each view.
_SETUP_NOT_FINISHED = "NETIQ has this report, but the assistant's setup for it is not finished"
_NOT_SET_UP = {
    "MW_CONFIGURATION_VALIDATION": _SETUP_NOT_FINISHED,
    "MW_PLANNED_VS_CONFIGURED_ALL_VALIDATION": _SETUP_NOT_FINISHED,
    "MW_MIDS_VALIDATION": _SETUP_NOT_FINISHED,
}


class PlanValidationError(Exception):
    """Raised when an execution plan fails pre-flight validation."""
    pass


_NO_API = "NETIQ doesn't offer this report through the assistant"


def unavailable_reason(report_id: str) -> str | None:
    """Why the assistant can't call this report yet, or None when it can."""
    if not (load_report_definition(report_id).get("api") or {}).get("path"):
        return _NO_API
    return _NOT_SET_UP.get(report_id)


class OrchestrationPlanner:
    """Generates and validates structured execution plans before tool execution."""

    def __init__(self) -> None:
        self._catalog = None

    def _get_catalog_report_ids(self) -> set[str]:
        if self._catalog is None:
            cat = load_report_catalog()
            self._catalog = {r["id"] for r in cat.get("reports", []) if "id" in r}
        return self._catalog

    def validate_plan(self, plan: ExecutionPlan, user: UserContext | None = None) -> ExecutionPlan:
        """Validate execution plan structure, dependencies, tool allowlist, and user permissions.
        
        Guarantees:
        1. Tool Allowlist: Every tool in every step must be in APPROVED_TOOLS.
        2. Report Verification: Any report_id must exist in catalog.yaml.
        3. Acyclic Dependencies: Step dependencies must reference earlier steps with no cycles.
        4. Circle Permissions: User must have access to plan's requested circle.
        5. Step Count: Maximum 5 steps permitted.
        6. SQL Safety Gate: sql_retrieval tool rejected if live SQL is disabled (the setting alone decides).
        7. Report calls: the report can be called, its exact API is on the allowed list (and verified for LIVE),
           filters it does not support are dropped with a warning, and page / size are clamped to the limits.
        """
        # Step limit
        if len(plan.steps) > 5:
            raise PlanValidationError(f"Plan exceeds maximum limit of 5 steps (found {len(plan.steps)}).")

        # Circle permission: the plan's circle and every step's circle
        if user:
            for circle in dict.fromkeys([plan.circle, *(s.parameters.get("circle") for s in plan.steps)]):
                if circle:
                    CircleAccessPolicy.validate_circle_access(
                        user_permitted_circles=user.permitted_circles,
                        requested_circle=circle,
                        user_roles=user.roles,
                    )

        catalog_ids = self._get_catalog_report_ids()
        seen_step_ids: set[str] = set()
        steps: list[ExecutionStep] = []
        warnings = list(plan.warnings)

        for step in plan.steps:
            # 1. Tool check
            if step.tool not in APPROVED_TOOLS:
                raise PlanValidationError(f"Step '{step.step_id}' references unapproved tool '{step.tool}'.")

            # 2. Report ID check
            if step.tool == "report_retrieval":
                if not step.report_id:
                    raise PlanValidationError(f"Step '{step.step_id}' is a report_retrieval tool but missing 'report_id'.")
                if step.report_id not in catalog_ids:
                    raise PlanValidationError(
                        f"Step '{step.step_id}' references unverified report_id '{step.report_id}'. Not in catalog."
                    )
                step = self._check_report_call(step, warnings)

            # 3. SQL execution check
            if step.tool == "sql_retrieval":
                if not settings.live_sql_execution_enabled:  # no admin bypass
                    raise PlanValidationError(
                        f"Step '{step.step_id}' requests SQL retrieval, but live SQL execution is disabled."
                    )

            # 4. Dependency check
            for dep in step.depends_on:
                if dep == step.step_id:
                    raise PlanValidationError(f"Circular dependency: Step '{step.step_id}' depends on itself.")
                if dep not in seen_step_ids:
                    raise PlanValidationError(
                        f"Invalid dependency: Step '{step.step_id}' depends on '{dep}', which is not defined before it."
                    )

            seen_step_ids.add(step.step_id)
            steps.append(step)

        # Return updated plan marked as validated
        return ExecutionPlan(
            plan_id=plan.plan_id,
            intent=plan.intent,
            circle=plan.circle,
            steps=steps,
            validated=True,
            explanation=plan.explanation,
            warnings=warnings,
        )

    def _check_report_call(self, step: ExecutionStep, warnings: list[str]) -> ExecutionStep:
        """The report can be called on an allowed API; drop unsupported filters (with a warning); clamp page and size."""
        reason = unavailable_reason(step.report_id)
        if reason:
            raise PlanValidationError(f"Step '{step.step_id}': report '{step.report_id}' can't be called: {reason}.")
        report = load_report_definition(step.report_id)
        api = report["api"]
        try:  # a look-up's path holds the asked ID: check the path that will really be called
            path = report_path(ReportQuery(report_id=step.report_id, filters=step.parameters.get("filters") or {}), api)
        except ValueError as err:
            raise PlanValidationError(f"Step '{step.step_id}': {err}") from err
        default_allowlist_policy.evaluate(api.get("method", "POST"), path, settings.netiq_api_mode.value)

        params = dict(step.parameters)
        if "filters" in params:
            supported = {f["name"] for f in report.get("filters") or []}
            for name in params["filters"]:
                if name not in supported:
                    warnings.append(f"Filter '{name}' was not used: '{report.get('name', step.report_id)}' does not support it.")
            params["filters"] = {k: v for k, v in params["filters"].items() if k in supported}
        limits = load_limits_config().get("pagination", {})
        if "page" in params:
            params["page"] = max(int(params["page"]), 0)
        if "size" in params:
            params["size"] = min(max(int(params["size"]), 1), int(limits.get("max_page_size", 500)))
        return step.model_copy(update={"parameters": params})

    async def create_plan(self, query: str, user: UserContext | None = None) -> ExecutionPlan:
        """Create a structured, validated execution plan for user query.
        
        Uses deterministic routing when feasible, and validates against catalog.
        """
        # Extract circle if present
        circle = None
        for c in ["DL", "MH", "MU", "BR", "PUNJAB", "BIHAR", "MUMBAI", "DELHI"]:
            if c.lower() in query.lower().split() or f"'{c.lower()}'" in query.lower():
                circle = normalize_circle(c)  # NETIQ's own codes: Mumbai is MU, not MH
                break

        # Check report matching
        report_res = default_report_selector.select_report(query)

        steps: list[ExecutionStep] = []
        intent = PlanIntent.REPORT_QUERY.value

        if "impact" in query.lower() or "backhaul" in query.lower() or "associated" in query.lower():
            intent = PlanIntent.NETWORK_IMPACT_ANALYSIS.value
            # Step 1: RAN Cell report
            steps.append(ExecutionStep(
                step_id="step_1",
                tool="report_retrieval",
                report_id="RAN_CELL_4G" if "RAN_CELL_4G" in self._get_catalog_report_ids() else "MW_UBR_NODE_INVENTORY",
                parameters={"circle": circle} if circle else {},
                depends_on=[],
            ))
            # Step 2: Microwave link check
            steps.append(ExecutionStep(
                step_id="step_2",
                tool="report_retrieval",
                report_id="MW_TRANSMISSION_LINK_INVENTORY",
                parameters={"circle": circle} if circle else {},
                depends_on=["step_1"],
            ))
        elif report_res.status == "MATCH" and report_res.report_id:
            steps.append(ExecutionStep(
                step_id="step_1",
                tool="report_retrieval",
                report_id=report_res.report_id,
                parameters={"circle": circle} if circle else {},
                depends_on=[],
            ))
        elif "sop" in query.lower() or "definition" in query.lower() or "what is" in query.lower():
            intent = PlanIntent.KNOWLEDGE_LOOKUP.value
            steps.append(ExecutionStep(
                step_id="step_1",
                tool="knowledge_retrieval",
                parameters={"query": query},
                depends_on=[],
            ))
        else:
            # No default report: a plan is only made when one report fits.
            raise PlanValidationError(
                f"No single NETIQ report fits this question ({report_res.status}"
                + (f": {', '.join(report_res.candidate_ids)}" if report_res.candidate_ids else "") + ")."
            )

        plan = ExecutionPlan(
            plan_id=str(uuid.uuid4()),
            intent=intent,
            circle=circle,
            steps=steps,
            validated=False,
            explanation=f"Execution plan generated for intent '{intent}'.",
        )

        return self.validate_plan(plan, user)


default_orchestration_planner = OrchestrationPlanner()
