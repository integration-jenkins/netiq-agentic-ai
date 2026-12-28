"""Unit tests for Orchestration Planner and structured plan validation."""

import pytest
from app.orchestrator.planner import (
    OrchestrationPlanner,
    PlanValidationError,
    default_orchestration_planner,
)
from src.schemas.execution_plan import ExecutionPlan, ExecutionStep
from src.schemas.user import UserContext
from src.security.circle_access import UnauthorizedCircleError


def test_valid_structured_plan_validation():
    """A well-formed plan with approved tools, verified reports, and valid dependencies passes."""
    planner = OrchestrationPlanner()
    plan = ExecutionPlan(
        plan_id="plan-001",
        intent="NETWORK_IMPACT_ANALYSIS",
        circle="BR",
        steps=[
            ExecutionStep(
                step_id="step_1",
                tool="report_retrieval",
                report_id="RAN_CELL_4G",
                parameters={"circle": "BR"},
                depends_on=[],
            ),
            ExecutionStep(
                step_id="step_2",
                tool="report_retrieval",
                report_id="MW_TRANSMISSION_LINK_INVENTORY",
                parameters={"circle": "BR"},
                depends_on=["step_1"],
            ),
        ],
    )
    validated = planner.validate_plan(plan)
    assert validated.validated is True
    assert len(validated.steps) == 2


def test_unapproved_tool_rejected():
    """Referencing an unapproved tool must raise PlanValidationError."""
    planner = OrchestrationPlanner()
    plan = ExecutionPlan(
        plan_id="plan-bad-tool",
        intent="REPORT_QUERY",
        steps=[
            ExecutionStep(
                step_id="step_1",
                tool="arbitrary_unapproved_scraper",
                parameters={},
            )
        ],
    )
    with pytest.raises(PlanValidationError, match="references unapproved tool"):
        planner.validate_plan(plan)


def test_unverified_report_id_rejected():
    """Referencing a report ID not in catalog.yaml must be rejected."""
    planner = OrchestrationPlanner()
    plan = ExecutionPlan(
        plan_id="plan-fake-report",
        intent="REPORT_QUERY",
        steps=[
            ExecutionStep(
                step_id="step_1",
                tool="report_retrieval",
                report_id="FABRICATED_REPORT_ID_999",
                parameters={},
            )
        ],
    )
    with pytest.raises(PlanValidationError, match="references unverified report_id"):
        planner.validate_plan(plan)


def test_circular_dependency_rejected():
    """Circular dependencies must be caught and rejected."""
    planner = OrchestrationPlanner()
    plan = ExecutionPlan(
        plan_id="plan-circular",
        intent="REPORT_QUERY",
        steps=[
            ExecutionStep(
                step_id="step_1",
                tool="report_retrieval",
                report_id="RAN_CELL_4G",
                depends_on=["step_1"],  # depends on itself
            )
        ],
    )
    with pytest.raises(PlanValidationError, match="Circular dependency"):
        planner.validate_plan(plan)


def test_invalid_forward_dependency_rejected():
    """Depending on a step not yet executed must be rejected."""
    planner = OrchestrationPlanner()
    plan = ExecutionPlan(
        plan_id="plan-forward-dep",
        intent="REPORT_QUERY",
        steps=[
            ExecutionStep(
                step_id="step_1",
                tool="report_retrieval",
                report_id="RAN_CELL_4G",
                depends_on=["step_2"],  # step_2 is not defined before step_1
            ),
            ExecutionStep(
                step_id="step_2",
                tool="report_retrieval",
                report_id="MW_UBR_NODE_INVENTORY",
                depends_on=[],
            ),
        ],
    )
    with pytest.raises(PlanValidationError, match="is not defined before it"):
        planner.validate_plan(plan)


def test_exceeding_max_steps_rejected():
    """Plans with more than 5 steps must be rejected."""
    planner = OrchestrationPlanner()
    steps = [
        ExecutionStep(
            step_id=f"step_{i}",
            tool="knowledge_retrieval",
            parameters={"q": f"test_{i}"},
        )
        for i in range(1, 7)  # 6 steps
    ]
    with pytest.raises(Exception):  # Pydantic or planner validation
        plan = ExecutionPlan(
            plan_id="plan-too-many-steps",
            intent="REPORT_QUERY",
            steps=steps,
        )
        planner.validate_plan(plan)


def test_user_circle_authorization_enforced_in_plan():
    """User without access to plan's circle must be blocked."""
    planner = OrchestrationPlanner()
    user = UserContext(
        username="delhi_analyst",
        roles=["analyst"],
        permitted_circles=["DL"],
        is_admin=False,
    )
    plan = ExecutionPlan(
        plan_id="plan-circle-violation",
        intent="REPORT_QUERY",
        circle="BR",  # Bihar circle
        steps=[
            ExecutionStep(
                step_id="step_1",
                tool="report_retrieval",
                report_id="RAN_CELL_4G",
                parameters={"circle": "BR"},
            )
        ],
    )
    with pytest.raises(UnauthorizedCircleError, match="not authorized to access circle 'BR'"):
        planner.validate_plan(plan, user=user)


# --- Checks before a call (design doc: Routing, API Tools and Sync, section 5.3) ---

def _one_step(report_id="RAN_CELL_4G", tool="report_retrieval", **parameters):
    return ExecutionPlan(plan_id="p", intent="REPORT_QUERY",
                         steps=[ExecutionStep(step_id="step_1", tool=tool, report_id=report_id, parameters=parameters)])


def test_sql_step_rejected_even_for_admin_when_sql_is_off(monkeypatch):
    from app.orchestrator import planner as planner_module
    monkeypatch.setattr(planner_module.settings, "live_sql_execution_enabled", False)
    admin = UserContext(username="admin", is_admin=True)
    with pytest.raises(PlanValidationError, match="live SQL execution is disabled"):
        OrchestrationPlanner().validate_plan(_one_step(report_id=None, tool="sql_retrieval"), user=admin)


def test_report_that_cannot_be_called_is_rejected(monkeypatch):
    from app.orchestrator import planner as planner_module
    with pytest.raises(PlanValidationError, match="not finished"):  # the stitching report is set up (18 Dec)
        OrchestrationPlanner().validate_plan(_one_step("MW_CONFIGURATION_VALIDATION"))
    monkeypatch.setattr(planner_module, "load_report_definition", lambda _: {"api": None})  # every report has an API since 24 Dec
    with pytest.raises(PlanValidationError, match="doesn't offer this report"):
        OrchestrationPlanner().validate_plan(_one_step())


def test_api_not_on_the_allowed_list_is_a_security_error(monkeypatch):
    from app.orchestrator import planner as planner_module
    from src.adapters.netiq_http.allowed_api import AllowlistPolicy, SecurityViolationError
    monkeypatch.setattr(planner_module, "default_allowlist_policy", AllowlistPolicy(config=[]))
    with pytest.raises(SecurityViolationError):
        OrchestrationPlanner().validate_plan(_one_step())


def test_filters_the_report_does_not_support_are_dropped_with_a_warning():
    plan = OrchestrationPlanner().validate_plan(_one_step(filters={"vendor": "Nokia", "status": "DOWN"}))
    assert plan.steps[0].parameters["filters"] == {"vendor": "Nokia"}
    assert len(plan.warnings) == 1 and "'status'" in plan.warnings[0]


def test_page_and_size_are_clamped_to_the_limits():
    plan = OrchestrationPlanner().validate_plan(_one_step(page=-3, size=5000))
    assert (plan.steps[0].parameters["page"], plan.steps[0].parameters["size"]) == (0, 500)


def test_every_step_circle_is_checked():
    user = UserContext(username="delhi_analyst", permitted_circles=["DL"])
    plan = ExecutionPlan(plan_id="p", intent="COMPARISON", steps=[
        ExecutionStep(step_id="step_1", tool="report_retrieval", report_id="RAN_CELL_4G", parameters={"circle": "DL"}),
        ExecutionStep(step_id="step_2", tool="report_retrieval", report_id="RAN_CELL_4G", parameters={"circle": "BR"}),
    ])
    with pytest.raises(UnauthorizedCircleError):
        OrchestrationPlanner().validate_plan(plan, user=user)
