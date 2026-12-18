"""Schema readiness checker and focused schema selector for NETIQ SQL Agent (Phases 7–8)."""

from __future__ import annotations

import re
from typing import Iterable

from app.sql.registry import UnifiedSchemaRegistry, get_schema_registry
from src.schemas.intent import (
    CANONICAL_GEOGRAPHIC_CIRCLES,
    IntentCategory,
    IntentResult,
    RequestedCircleScope,
    RequestedOperation,
)
from src.schemas.sql_registry import (
    ApprovedRelationship,
    BusinessRuleDefinition,
    DomainReadinessStatus,
    SchemaReadinessResult,
    SchemaReadinessStatus,
)
from src.schemas.user import UserContext
from src.session.identity import normalize_circle

_MUTATION_RE = re.compile(
    r"\b(insert|update|delete|drop|alter|truncate|merge|grant|revoke|exec|execute)\b",
    re.IGNORECASE,
)
_HISTORICAL_RE = re.compile(
    r"\b(removed\s+last\s+week|deleted\s+last\s+week|historical|last\s+week|last\s+\d+\s+days|yesterday|trend)\b",
    re.IGNORECASE,
)
_UNSUPPORTED_METRIC_RE = re.compile(
    r"\b(rsl|utilization|throughput|latency|traffic\s+volume|prb\s+usage)\b",
    re.IGNORECASE,
)


def resolve_effective_circle_scope(
    *,
    intent_result: IntentResult | None,
    user: UserContext,
    explicit_circle: str | None = None,
) -> tuple[SchemaReadinessStatus | None, tuple[str, ...], str | None]:
    """Resolve effective authorized circle scope without ever trusting LLM output for auth.

    Returns (error_status_or_None, effective_circles_tuple, message).
    Empty tuple with None status means ALL circles are authorized and requested/unspecified.
    """
    if user is None:
        return SchemaReadinessStatus.UNAUTHORIZED, (), "Missing authenticated user context."

    is_all_permitted = bool(user.is_admin or "*" in user.permitted_circles or not user.permitted_circles)
    permitted: set[str] = set()
    if not is_all_permitted:
        for c in user.permitted_circles:
            norm = normalize_circle(c)
            if norm in CANONICAL_GEOGRAPHIC_CIRCLES:
                permitted.add(norm)
        if not permitted:
            return SchemaReadinessStatus.UNAUTHORIZED, (), "Authenticated user has no valid permitted circles."

    # Check unresolved geographic mentions from IntentResult (e.g., JH, ambiguous UP)
    if intent_result is not None:
        for u in intent_result.unresolved_entities:
            if u.entity_type.lower() == "circle":
                if u.raw_value.upper() in ("JH", "JHARKHAND"):
                    return (
                        SchemaReadinessStatus.INSUFFICIENT_SCHEMA,
                        (),
                        f"Circle '{u.raw_value}' is not in the verified 23-circle canonical geographic policy.",
                    )
                return (
                    SchemaReadinessStatus.NEEDS_CLARIFICATION,
                    (),
                    f"Ambiguous circle '{u.raw_value}'. Please specify one of: {', '.join(u.candidate_values) or 'valid 2-letter circle code'}.",
                )

    requested: list[str] = []
    if explicit_circle:
        norm = normalize_circle(explicit_circle)
        if norm not in CANONICAL_GEOGRAPHIC_CIRCLES:
            return SchemaReadinessStatus.NEEDS_CLARIFICATION, (), f"Unrecognized circle '{explicit_circle}'."
        requested.append(norm)
    elif intent_result is not None:
        for c in intent_result.entities.circles:
            norm = normalize_circle(c)
            if norm in CANONICAL_GEOGRAPHIC_CIRCLES and norm not in requested:
                requested.append(norm)
        for sr in intent_result.sub_requests:
            for c in sr.entities.circles:
                norm = normalize_circle(c)
                if norm in CANONICAL_GEOGRAPHIC_CIRCLES and norm not in requested:
                    requested.append(norm)

    if requested:
        if not is_all_permitted:
            unauthorized = [c for c in requested if c not in permitted]
            if unauthorized:
                return (
                    SchemaReadinessStatus.UNAUTHORIZED,
                    (),
                    f"Access denied: Requested circle(s) {unauthorized} are outside your permitted circles {sorted(permitted)}.",
                )
        return None, tuple(requested), None

    # PAN India / ALL requested or unspecified
    if is_all_permitted:
        return None, (), None
    return None, tuple(sorted(permitted)), None


def _detect_domain(question: str, intent_result: IntentResult | None) -> str:
    q = question.lower()
    if intent_result and intent_result.entities.domains:
        for d in intent_result.entities.domains:
            dl = d.lower()
            if "ftth" in dl or "olt" in dl or "ont" in dl:
                return "FTTH"
            if "wireline" in dl:
                return "Wireline"
            if "mw" in dl or "ubr" in dl or "microwave" in dl:
                return "MW"
            if "ran" in dl:
                return "RAN"
    if re.search(r"\b(ftth|olt|ont)\b", q):
        return "FTTH"
    if re.search(r"\bwireline\b", q):
        return "Wireline"
    if re.search(r"\b(mw|microwave|ubr|tr\s*link)\b", q):
        return "MW"
    return "RAN"


def _select_ran_objects_and_columns(
    question: str,
    intent_result: IntentResult | None,
    registry: UnifiedSchemaRegistry,
) -> tuple[str | None, list[str], dict[str, tuple[str, ...]], list[ApprovedRelationship], str | None]:
    """Deterministically select minimal SQL-eligible RAN objects, columns, and joins."""
    q = question.lower()
    objs: list[str] = []
    cols: dict[str, tuple[str, ...]] = {}
    rels: list[ApprovedRelationship] = []
    report_id: str | None = None

    has_board = bool(re.search(r"\bboards?\b", q))
    has_cabinet = bool(re.search(r"\bcabinets?\b", q))
    has_site = bool(re.search(r"\bsites?\b", q))
    has_ip = bool(re.search(r"\bip\b", q))
    has_cell = bool(re.search(r"\bcells?\b", q))
    has_node = bool(re.search(r"\b(nodes?|ghost|enodeb|gnodeb|sran|sranbs|bts|vendor)\b", q))
    has_4g = bool(re.search(r"\b4g\b", q)) or ("4G" in (intent_result.entities.technologies if intent_result else []))
    has_5g = bool(re.search(r"\b5g\b", q)) or ("5G" in (intent_result.entities.technologies if intent_result else []))
    has_2g = bool(re.search(r"\b2g\b", q)) or ("2G" in (intent_result.entities.technologies if intent_result else []))

    if has_board and has_node:
        report_id = "boards"
        objs = ["BOARD_DATA", "NODE_DATA"]
        cols["BOARD_DATA"] = ("ID", "CIRCLE", "NODE_DATA", "BOARD_NAME", "BOARD_TYPE", "VENDOR_NAME", "SR_NUMBER", "STATUS")
        cols["NODE_DATA"] = ("ID", "CIRCLE", "NODE_ID", "NODE_NAME", "NODE_TYPE", "VENDOR", "STATUS")
        rel = registry.find_relationship("BOARD_DATA", "NODE_DATA")
        if rel:
            rels.append(rel)
    elif has_board:
        report_id = "boards"
        objs = ["BOARD_DATA"]
        cols["BOARD_DATA"] = ("ID", "CIRCLE", "NODE_DATA", "BOARD_NAME", "BOARD_TYPE", "VENDOR_NAME", "SR_NUMBER", "STATUS")
    elif has_cabinet:
        report_id = "cabinet"
        objs = ["CABINET_DATA"]
        cols["CABINET_DATA"] = ("ID", "CIRCLE", "NODE_DATA", "CABINET_NAME", "CABINET_TYPE", "STATUS")
    elif has_cell and has_node:
        if has_5g and not has_4g:
            report_id = "5g"
            objs = ["CELL5G_DATA", "NODE_DATA"]
            cols["CELL5G_DATA"] = ("ID", "CIRCLE", "CELL_ID", "CELL_NAME", "GNODEB_CELL", "DOWNLINK_EARFCN", "STATUS")
            cols["NODE_DATA"] = ("ID", "CIRCLE", "NODE_ID", "NODE_NAME", "NODE_TYPE", "VENDOR", "STATUS")
            rel = registry.find_relationship("CELL5G_DATA", "NODE_DATA")
            if rel:
                rels.append(rel)
        else:
            report_id = "4g"
            objs = ["CELL4G_DATA", "NODE_DATA"]
            cols["CELL4G_DATA"] = ("ID", "CIRCLE", "CELL_ID", "CELL_NAME", "ENODEB_CELL", "TAC_ID", "DOWNLINK_EARFCN", "STATUS")
            cols["NODE_DATA"] = ("ID", "CIRCLE", "NODE_ID", "NODE_NAME", "NODE_TYPE", "VENDOR", "STATUS")
            rel = registry.find_relationship("CELL4G_DATA", "NODE_DATA")
            if rel:
                rels.append(rel)
    elif has_cell:
        if has_5g and not has_4g:
            report_id = "5g"
            objs = ["CELL5G_DATA"]
            cols["CELL5G_DATA"] = ("ID", "CIRCLE", "CELL_ID", "CELL_NAME", "SITE_ID", "VENDOR", "DOWNLINK_EARFCN", "OPERATIONAL_STATUS", "STATUS")
        elif has_2g and not has_4g and not has_5g:
            report_id = "2g"
            objs = ["CELLS_2G"]
            cols["CELLS_2G"] = ("ID", "CIRCLE", "CELL_ID", "CELL_NAME", "SITE_ID", "VENDOR", "STATUS")
        else:
            report_id = "4g"
            objs = ["CELL4G_DATA"]
            cols["CELL4G_DATA"] = ("ID", "CIRCLE", "CELL_ID", "CELL_NAME", "SITE_ID", "VENDOR", "TAC_ID", "DOWNLINK_EARFCN", "OPERATIONAL_STATUS", "STATUS")
    elif has_ip:
        report_id = "ip-data"
        objs = ["IP_DATA"]
        cols["IP_DATA"] = ("ID", "CIRCLE", "NODE_DATA", "IP_ADDRESS", "VLAN_ID", "STATUS")
    elif has_site and not has_node:
        report_id = "ran-site"
        objs = ["SITE_DATA"]
        cols["SITE_DATA"] = ("ID", "CIRCLE", "SITE_ID", "SITE_NAME", "SITE_CATEGORY", "STATUS")
    elif has_node:
        report_id = "node-report"
        objs = ["NODE_DATA"]
        cols["NODE_DATA"] = ("ID", "CIRCLE", "NODE_ID", "NODE_NAME", "NODE_TYPE", "VENDOR", "SUPPORTED_TECHNOLOGY", "SITE_FOR_NODE", "NMS_IP", "STATUS")
    else:
        return None, [], {}, [], "Could not map question to a specific verified RAN database object."

    # Keep only columns that actually exist in the verified registry
    filtered_cols: dict[str, tuple[str, ...]] = {}
    for obj_name in objs:
        meta = registry.get_object(obj_name)
        if meta is None or not meta.sql_eligible:
            return report_id, objs, {}, rels, f"Object '{obj_name}' is not SQL-eligible in the verified registry."
        valid = tuple(c for c in cols[obj_name] if c in meta.columns)
        if not valid:
            return report_id, objs, {}, rels, f"No verified columns found for '{obj_name}'."
        filtered_cols[obj_name] = valid

    return report_id, objs, filtered_cols, rels, None


def _build_focused_ddl(
    selected_objects: Iterable[str],
    selected_columns: dict[str, tuple[str, ...]],
    relationships: Iterable[ApprovedRelationship],
    rules: Iterable[BusinessRuleDefinition],
    registry: UnifiedSchemaRegistry,
) -> str:
    lines: list[str] = ["-- Focused NETIQ Oracle 19c Schema (SQL-eligible only)"]
    for obj_name in selected_objects:
        meta = registry.get_object(obj_name)
        if meta is None:
            continue
        col_defs = []
        for cname in selected_columns.get(obj_name, ()):
            cmeta = meta.columns.get(cname)
            dtype = cmeta.data_type if cmeta else "VARCHAR2"
            col_defs.append(f"  {cname} {dtype}")
        lines.append(f"TABLE {obj_name} ({meta.object_type}, circle_col={meta.circle_scope_strategy.value}):")
        lines.extend(col_defs)
    rels = list(relationships)
    if rels:
        lines.append("-- Approved Joins:")
        for r in rels:
            lines.append(f"--   {r.left_object}.{r.left_column} = {r.right_object}.{r.right_column} ({r.business_purpose})")
    rule_list = list(rules)
    if rule_list:
        lines.append("-- Mandatory SQL Rules:")
        for rule in rule_list:
            lines.append(f"--   {rule.title}: {rule.sql_pattern}")
    return "\n".join(lines)


def check_schema_readiness_and_select(
    question: str,
    *,
    intent_result: IntentResult | None,
    user: UserContext,
    explicit_circle: str | None = None,
    registry: UnifiedSchemaRegistry | None = None,
) -> tuple[SchemaReadinessResult, tuple[str, ...]]:
    """Evaluate authorization, domain readiness, unresolved gaps, and select focused schema."""
    reg = registry or get_schema_registry()

    if _MUTATION_RE.search(question) or (
        intent_result is not None and intent_result.intent == IntentCategory.UNSUPPORTED
    ):
        return (
            SchemaReadinessResult(
                status=SchemaReadinessStatus.UNSUPPORTED,
                reason="Destructive or unsupported operations are prohibited in NETIQ SQL Agent.",
            ),
            (),
        )

    # Check unresolved RAN fields first (fail closed, never guess approximate columns)
    q_lower = question.lower()
    for term, reason in reg.unresolved_fields.items():
        if term in q_lower:
            return (
                SchemaReadinessResult(
                    status=SchemaReadinessStatus.INSUFFICIENT_SCHEMA,
                    domain="RAN",
                    missing_fields=(term,),
                    reason=reason,
                ),
                (),
            )

    if _HISTORICAL_RE.search(q_lower):
        return (
            SchemaReadinessResult(
                status=SchemaReadinessStatus.INSUFFICIENT_SCHEMA,
                domain="RAN",
                missing_rules=("historical_deleted_snapshot",),
                reason="Historical or deleted-last-week snapshot queries require verified temporal/audit rules not yet enabled.",
            ),
            (),
        )

    if _UNSUPPORTED_METRIC_RE.search(q_lower):
        return (
            SchemaReadinessResult(
                status=SchemaReadinessStatus.UNSUPPORTED,
                reason="Requested performance/RSL/utilization telemetry is not present in NETIQ inventory schema.",
            ),
            (),
        )

    # Circle authorization gate
    err_status, effective_circles, err_msg = resolve_effective_circle_scope(
        intent_result=intent_result,
        user=user,
        explicit_circle=explicit_circle,
    )
    if err_status is not None:
        return (
            SchemaReadinessResult(
                status=err_status,
                clarification_question=err_msg if err_status == SchemaReadinessStatus.NEEDS_CLARIFICATION else None,
                reason=err_msg or "Circle validation failed.",
            ),
            (),
        )

    domain = _detect_domain(question, intent_result)
    dom_status, dom_reason = reg.get_domain_readiness(domain)
    if dom_status == DomainReadinessStatus.METADATA_PENDING:
        return (
            SchemaReadinessResult(
                status=SchemaReadinessStatus.DOMAIN_METADATA_PENDING,
                domain=domain,
                reason=dom_reason,
            ),
            effective_circles,
        )

    report_id, objs, cols, rels, sel_err = _select_ran_objects_and_columns(question, intent_result, reg)
    if sel_err:
        return (
            SchemaReadinessResult(
                status=SchemaReadinessStatus.INSUFFICIENT_SCHEMA,
                domain=domain,
                report_id=report_id,
                missing_objects=tuple(objs),
                reason=sel_err,
            ),
            effective_circles,
        )

    applicable_rules = [
        rule
        for rule in reg.business_rules
        if not rule.applies_to_objects or any(o in rule.applies_to_objects for o in objs)
    ]
    ddl = _build_focused_ddl(objs, cols, rels, applicable_rules, reg)

    return (
        SchemaReadinessResult(
            status=SchemaReadinessStatus.READY,
            domain=domain,
            report_id=report_id,
            selected_objects=tuple(objs),
            selected_columns=cols,
            approved_relationships=tuple(rels),
            required_business_rules=tuple(applicable_rules),
            reason="Schema and business rules verified for SQL planning.",
            focused_schema_ddl=ddl,
        ),
        effective_circles,
    )
