"""Schema readiness checker and focused schema selector for NETIQ SQL Agent (Phases 7–8)."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Iterable

from app.sql import both_types, distinct_values, stitching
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
_UNSUPPORTED_METRIC_RE = re.compile(  # and the state words read from them: asked for these, the model invented LINK_TYPE = 'DEGRADED'
    r"\b(rsl|utilization|throughput|latency|traffic\s+volume|prb\s+usage"
    r"|degrad\w*|congest\w*|overload\w*|faulty|unhealthy|unstable|weak)\b",
    re.IGNORECASE,
)


def resolve_effective_circle_scope(
    *,
    intent_result: IntentResult | None,
    user: UserContext,
    explicit_circle: str | tuple[str, ...] | None = None,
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
        for c in (explicit_circle,) if isinstance(explicit_circle, str) else explicit_circle:
            norm = normalize_circle(c)
            if norm not in CANONICAL_GEOGRAPHIC_CIRCLES:
                return SchemaReadinessStatus.NEEDS_CLARIFICATION, (), f"Unrecognized circle '{c}'."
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
    if stitching.about(question):  # first: "last mile is UBR" is no question about UBR links
        return "Stitching"
    if both_types.asks(question):
        return "MW"
    if intent_result and intent_result.entities.domains:
        for d in intent_result.entities.domains:
            dl = d.lower()
            if "ftth" in dl or "olt" in dl or "ont" in dl:
                return "FTTH"
            if "wireline" in dl:
                return "Wireline"
            if "mw" in dl or "microwave" in dl:
                return "MW"
            if "ubr" in dl:
                return "UBR"
            if "ran" in dl:
                return "RAN"
    if re.search(r"\b(ftth|olt|ont)\b", q):
        return "FTTH"
    if re.search(r"\bwireline\b", q):
        return "Wireline"
    if re.search(r"\bubr\b", q) and not re.search(r"\b(mw|microwave)\b", q):
        return "UBR"
    if re.search(r"\b(mw|microwave|tr\s*link)\b", q):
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
    has_node = bool(re.search(r"\b(nodes?|ghost|enodebs?|gnodebs?|enbs?|gnbs?|sran|sranbs|bts|vendors?|nokia|ericsson|huawei|zte|samsung)\b", q))  # a vendor lives on NODE_DATA, so cells need the node join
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
            cols["CELL5G_DATA"] = ("ID", "CIRCLE", "CELL_ID", "CELL_NAME", "SITE_ID", "GNODEB_CELL", "DOWNLINK_EARFCN",
                                   "STATUS")
            cols["NODE_DATA"] = ("ID", "CIRCLE", "NODE_ID", "NODE_NAME", "NODE_TYPE", "VENDOR", "STATUS")
            rel = registry.find_relationship("CELL5G_DATA", "NODE_DATA")
            if rel:
                rels.append(rel)
        else:
            report_id = "4g"
            objs = ["CELL4G_DATA", "NODE_DATA"]
            cols["CELL4G_DATA"] = ("ID", "CIRCLE", "CELL_ID", "CELL_NAME", "SITE_ID", "ENODEB_CELL", "TAC_ID",
                                   "DOWNLINK_EARFCN", "STATUS")
            cols["NODE_DATA"] = ("ID", "CIRCLE", "NODE_ID", "NODE_NAME", "NODE_TYPE", "VENDOR", "STATUS")
            rel = registry.find_relationship("CELL4G_DATA", "NODE_DATA")
            if rel:
                rels.append(rel)
    elif has_cell:
        if has_5g and not has_4g:
            report_id = "5g"
            objs = ["CELL5G_DATA"]
            cols["CELL5G_DATA"] = ("ID", "CIRCLE", "CELL_ID", "CELL_NAME", "SITE_ID", "DOWNLINK_EARFCN",
                                   "STATUS")
        elif has_2g and not has_4g and not has_5g:
            report_id = "2g"
            objs = ["CELLS_2G"]
            cols["CELLS_2G"] = ("ID", "CIRCLE", "CELL_ID", "CELL_NAME", "SITE_ID", "STATUS")
        else:
            report_id = "4g"
            objs = ["CELL4G_DATA"]
            cols["CELL4G_DATA"] = ("ID", "CIRCLE", "CELL_ID", "CELL_NAME", "SITE_ID", "TAC_ID", "DOWNLINK_EARFCN",
                                   "STATUS")
    elif has_ip:
        report_id = "ip-data"
        objs = ["IP_DATA"]
        cols["IP_DATA"] = ("ID", "CIRCLE", "NODE_DATA", "IP_ADDRESS", "VLAN_ID", "STATUS")
    elif has_site and not has_node:
        report_id = "ran-site"
        objs = ["SITE_DATA"]
        cols["SITE_DATA"] = ("ID", "CIRCLE", "SITE_ID", "SITE_NAME", "SITE_CATEGORY", "STATUS")
        if has_2g or has_4g or has_5g:  # "sites with 5G": a site's technology is on its nodes
            objs.append("NODE_DATA")
            cols["NODE_DATA"] = ("ID", "CIRCLE", "NODE_ID", "NODE_TYPE", "SUPPORTED_TECHNOLOGY", "SITE_FOR_NODE", "STATUS")
            rel = registry.find_relationship("NODE_DATA", "SITE_DATA")
            if rel:
                rels.append(rel)
    elif has_node or distinct_values.column(q):  # "how many circles have data"
        report_id = "node-report"
        objs = ["NODE_DATA"]
        cols["NODE_DATA"] = ("ID", "CIRCLE", "NODE_ID", "NODE_NAME", "NODE_TYPE", "VENDOR", "SUPPORTED_TECHNOLOGY", "SITE_FOR_NODE",
                             "NMS_IP", "STATUS")
    else:
        return None, [], {}, [], "Could not map question to a specific verified RAN database object."

    return _keep_real_columns(q, report_id, objs, cols, rels, registry)


def _select_mw_objects_and_columns(
    question: str,
    intent_result: IntentResult | None,
    registry: UnifiedSchemaRegistry,
) -> tuple[str | None, list[str], dict[str, tuple[str, ...]], list[ApprovedRelationship], str | None]:
    """MW objects, columns and joins for a question (configs/sql_domains/mw.yaml holds the joins and rules)."""
    q = question.lower()
    has_link = bool(re.search(r"\b(links?|hops?|tr\s*links?|transmission)\b", q))
    has_board = bool(re.search(r"\bboards?\b", q))
    has_ip = bool(re.search(r"\bips?\b", q))
    has_node = bool(re.search(r"\b(nodes?|ne|nes|equipment|devices?|product\s*type|sw\s*version|software)\b", q))
    node_cols = ("ID", "CIRCLE", "NODE_ID", "NODE_NAME", "NODE_TYPE", "VENDOR", "PRODUCT_TYPE", "SITE_ID",
                 "NODE_IP_ADDRESS", "SW_VERSION", "NODE_CATEGORY", "STATUS")
    objs: list[str]
    cols: dict[str, tuple[str, ...]] = {}
    if both_types.asks(question):
        report_id, objs = "mw-links", both_types.tables(question)
        cols["TR_LINK_MW_DATA"] = ("ID", "CIRCLE", "LINK_ID", "NODE_CATEGORY", "NODE1_DATA", "NODE2_DATA", "STATUS")
    elif has_board:
        report_id, objs = "mw-boards", ["BOARD_MW_DATA", "NODE_MW_DATA"] if has_node else ["BOARD_MW_DATA"]
        cols["BOARD_MW_DATA"] = ("ID", "CIRCLE", "NODE_DATA", "NODE_ID", "NODE_NAME", "BOARD_NAME", "BOARD_TYPE",
                                 "VENDOR", "SERIAL_NUMBER", "STATUS")
    elif has_link and has_node:  # "links of Huawei nodes": the link table, joined to both end nodes
        report_id, objs = "mw-links", ["TR_LINK_MW_DATA", "NODE_MW_DATA"]
        cols["TR_LINK_MW_DATA"] = ("ID", "CIRCLE", "LINK_ID", "LINK_NAME", "LINK_TYPE", "NODE1_DATA", "NODE2_DATA",
                                   "NODE1_ID", "NODE2_ID", "FREQBAND", "MODULATION", "LINK_CONFIGURATION", "STATUS")
    elif has_link:  # NETIQ's own MW link report view: its counts match the NETIQ screen
        report_id, objs = "mw-links", ["VW_MW_TR_LINK_REPORT"]
        cols["VW_MW_TR_LINK_REPORT"] = ("ID", "CIRCLE", "LINK_ID", "LINK_NAME", "LINK_TYPE", "NODE1_ID", "NODE1_NAME",
                                        "NODE2_ID", "NODE2_NAME", "SITE1", "SITE2", "VENDOR", "FREQBAND",
                                        "MODULATION", "LINK_CONFIGURATION", "HOP_CAPACITY", "STATUS")
    elif has_ip:
        report_id, objs = "mw-ip", ["IP_MW_DATA", "NODE_MW_DATA"] if has_node else ["IP_MW_DATA"]
        cols["IP_MW_DATA"] = ("ID", "CIRCLE", "NODE_DATA", "NODE_ID", "IP_TYPE", "SUBNET_MASK", "STATUS")
    else:
        report_id, objs = "mw-node", ["NODE_MW_DATA"]
    if "NODE_MW_DATA" in objs:
        cols["NODE_MW_DATA"] = node_cols
    rels = [r for r in registry.relationships if r.approved and {r.left_object, r.right_object} <= set(objs)]
    return _keep_real_columns(q, report_id, objs, cols, rels, registry)


def _select_stitching_columns(
    question: str,
    intent_result: IntentResult | None,
    registry: UnifiedSchemaRegistry,
) -> tuple[str | None, list[str], dict[str, tuple[str, ...]], list[ApprovedRelationship], str | None]:
    """The stitching result table with all its columns: one row per RAN node of a site and technology. A vendor is on that node."""
    meta = registry.get_object(stitching.TABLE)
    objs, rels = [stitching.TABLE], []
    cols = {stitching.TABLE: tuple(meta.columns) if meta else ()}
    if stitching.names_vendor(question) and (rel := registry.find_relationship(stitching.TABLE, "NODE_DATA")):
        objs, rels = [stitching.TABLE, "NODE_DATA"], [rel]
        cols["NODE_DATA"] = ("CIRCLE", "NODE_ID", "VENDOR", "STATUS")
    return _keep_real_columns(question.lower(), "stitching-linear", objs, cols, rels, registry)


def _keep_real_columns(
    q: str,
    report_id: str | None,
    objs: list[str],
    cols: dict[str, tuple[str, ...]],
    rels: list[ApprovedRelationship],
    registry: UnifiedSchemaRegistry,
) -> tuple[str | None, list[str], dict[str, tuple[str, ...]], list[ApprovedRelationship], str | None]:
    # Keep only columns that actually exist in the verified registry
    filtered_cols: dict[str, tuple[str, ...]] = {}
    for obj_name in objs:
        meta = registry.get_object(obj_name)
        if meta is None or not meta.sql_eligible:
            return report_id, objs, {}, rels, f"Object '{obj_name}' is not SQL-eligible in the verified registry."
        wanted = cols[obj_name] + tuple(c for c in _state_columns(q) if c not in cols[obj_name])
        valid = tuple(c for c in wanted if c in meta.columns)
        if not valid:
            return report_id, objs, {}, rels, f"No verified columns found for '{obj_name}'."
        filtered_cols[obj_name] = valid

    return report_id, objs, filtered_cols, rels, None


def _state_columns(q: str) -> tuple[str, ...]:
    """The state columns a question asks about ("inactive cells", "locked cells"): only then does the model see them,
    so it doesn't add a state filter nobody asked for."""
    cols: tuple[str, ...] = ()
    if re.search(r"\b(?:in)?active\b|\bdeactivated\b", q):
        cols += ("IS_ACTIVE",)
    if re.search(r"\b(?:un)?lock(?:ed)?\b|\badmin\w*\b", q):
        cols += ("CELL_ADMIN_STATUS", "ADMIN_STATE")
    return cols


# What a column means, for the SQL model: the names alone don't say (from NETIQ's Java code and the team's mapping)
_COLUMN_NOTES = {
    "IS_ACTIVE": "1 = active, 0 = inactive",
    "CELL_ADMIN_STATUS": "'LOCKED' or 'UNLOCKED'",
    "SUPPORTED_TECHNOLOGY": "technologies as text, e.g. '4G,5G'",
    "SITE_FOR_NODE": "SITE_DATA.ID of the node's site",
    "NODE_DATA": "NODE_DATA.ID of the node this row belongs to",
    "ENODEB_CELL": "NODE_DATA.ID of the cell's eNodeB",
    "GNODEB_CELL": "NODE_DATA.ID of the cell's gNodeB",
    "NODE1_DATA": "NODE_MW_DATA.ID of the link's first end node",
    "NODE2_DATA": "NODE_MW_DATA.ID of the link's second end node",
    "STITCHING_STATUS": "'FULLY STITCHED', 'Stitched till L2' or 'Unstitched': compare UPPER(...)",
    "ERROR_CATEGORY": "one or more codes joined with '|', e.g. NO_TX_NODE: use INSTR; empty when fully stitched",
    "SERVICE_PLANE": "UPLANE, CPLANE, MPLANE joined with '|': use INSTR",
    "LAST_MILE": "MW, UBR, FTTH or POP",
    "SERVICE_ID": "the row's services, joined with ','",
}


_TABLE_NOTES = {
    "CELL4G_DATA": "every row is one 4G cell", "CELL5G_DATA": "every row is one 5G cell",
    "CELLS_2G": "every row is one 2G cell", "NODE_DATA": "RAN nodes (eNodeB, gNodeB, BTS ...)",
    "SITE_DATA": "RAN sites", "BOARD_DATA": "boards fitted in RAN nodes", "CABINET_DATA": "cabinets of RAN nodes",
    "NODE_MW_DATA": "MW nodes (one row per node)", "TR_LINK_MW_DATA": "MW links, each between two MW nodes",
    "VW_MW_TR_LINK_REPORT": "NETIQ's MW link report: one row per MW link", "BOARD_MW_DATA": "boards fitted in MW nodes",
    "IP_MW_DATA": "IP addresses of MW nodes",
    "STITCHING_LINEAR_DATA": "stitching result, one row per RAN node of a site and technology: count sites with COUNT(DISTINCT SITE_ID)",
}


@lru_cache(maxsize=128)
def _cached_focused_ddl(
    objects_key: tuple[str, ...],
    columns_key: tuple[tuple[str, tuple[str, ...]], ...],
    rel_ids: tuple[str, ...],
    rule_ids: tuple[str, ...],
    metadata_version: str,
) -> str:
    reg = get_schema_registry()
    cols_map = dict(columns_key)
    lines: list[str] = [f"-- Focused NETIQ Oracle 19c Schema (v{metadata_version})"]
    for obj_name in objects_key:
        meta = reg.get_object(obj_name)
        if meta is None:
            continue
        col_defs = []
        for cname in cols_map.get(obj_name, ()):
            cmeta = meta.columns.get(cname)
            dtype = cmeta.data_type if cmeta else "VARCHAR2"
            note = _COLUMN_NOTES.get(cname)
            col_defs.append(f"  {cname} {dtype}" + (f"  -- {note}" if note else ""))
        note = f"  -- {_TABLE_NOTES[obj_name]}" if obj_name in _TABLE_NOTES else ""
        lines.append(f"TABLE {obj_name} ({meta.object_type}, circle_col={meta.circle_scope_strategy.value}):{note}")
        lines.extend(col_defs)
    if rel_ids:
        lines.append("-- Approved Joins:")
        for r in reg.relationships:
            if r.relationship_id in rel_ids:
                lines.append(f"--   {r.left_object}.{r.left_column} = {r.right_object}.{r.right_column}"
                             + (f" AND {r.left_object}.CIRCLE = {r.right_object}.CIRCLE" if r.same_circle else "") + f" ({r.business_purpose})")
    if rule_ids:
        rule_list = [r for r in reg.business_rules if r.rule_id in rule_ids]
        must = [r for r in rule_list if "current rows" in r.title.lower()]
        how = [r for r in rule_list if r not in must]
        if must:
            lines.append("-- Mandatory SQL Rules:")
            lines.extend(f"--   {r.title}: {r.sql_pattern}" for r in must)
        if how:
            lines.append("-- How to write a condition, only when the question asks for it (the values are examples):")
            lines.extend(f"--   {r.title}: {r.sql_pattern}" for r in how)
    return "\n".join(lines)


def _build_focused_ddl(
    selected_objects: Iterable[str],
    selected_columns: dict[str, tuple[str, ...]],
    relationships: Iterable[ApprovedRelationship],
    rules: Iterable[BusinessRuleDefinition],
    registry: UnifiedSchemaRegistry,
) -> str:
    objs_key = tuple(selected_objects)
    cols_key = tuple((o, selected_columns.get(o, ())) for o in objs_key)
    rel_ids = tuple(r.relationship_id for r in relationships)
    rule_ids = tuple(r.rule_id for r in rules)
    return _cached_focused_ddl(
        objs_key, cols_key, rel_ids, rule_ids, registry.reconciliation.metadata_version
    )


def check_schema_readiness_and_select(
    question: str,
    *,
    intent_result: IntentResult | None,
    user: UserContext,
    explicit_circle: str | tuple[str, ...] | None = None,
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

    select = {"MW": _select_mw_objects_and_columns, "Stitching": _select_stitching_columns}.get(domain, _select_ran_objects_and_columns)
    report_id, objs, cols, rels, sel_err = select(question, intent_result, reg)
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
