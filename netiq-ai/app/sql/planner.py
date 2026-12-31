"""Structured SQL query planner and deterministic Oracle SQL builder (Phases 9–10A)."""

from __future__ import annotations

import re
import uuid
from typing import Any

from app.sql import both_types, distinct_values, stitching
from app.sql.registry import UnifiedSchemaRegistry, get_schema_registry
from src.schemas.intent import IntentResult, RequestedOperation
from src.schemas.sql_registry import (
    SchemaReadinessResult,
    SchemaReadinessStatus,
    SQLFilterSpec,
    SQLQueryPlan,
)
from src.settings.loader import load_limits_config

_VENDORS = stitching.VENDORS
_NODE_TYPES = {
    "ghost": "GHOST",
    "enodeb": "ENODEB", 
    "enb": "ENODEB",
    "gnodeb": "GNODEB",
    "gnb": "GNODEB",
    "sran": "SRANBS",
    "sranbs": "SRANBS",
    "bts": "BTS",
}


def named_vendors(q_lower: str) -> tuple[str, ...]:
    """Every vendor the question names, as the database holds it."""
    return tuple(v.upper() for v in _VENDORS if re.search(rf"\b{v}\b", q_lower))


def named_node_types(q_lower: str) -> tuple[str, ...]:
    """Every node type the question names ("eNodeBs" too), each once."""
    return tuple(dict.fromkeys(t for kw, t in _NODE_TYPES.items() if re.search(rf"\b{kw}s?\b", q_lower)))


def build_sql_query_plan(
    question: str,
    *,
    intent_result: IntentResult | None,
    readiness: SchemaReadinessResult,
    effective_circles: tuple[str, ...],
    request_id: str | None = None,
) -> SQLQueryPlan:
    """Build a typed SQLQueryPlan grounded in verified readiness & business rules."""
    q_lower = question.lower()
    limits = load_limits_config().get("sql", {})
    hard_cap = int(limits.get("max_rows", 1000))

    req_limit: int | None = intent_result.entities.limit if intent_result else None
    ops: list[str] = [op.value for op in intent_result.operations] if intent_result else []

    if re.search(r"\b(how\s+many|counts?|number\s+of)\b", q_lower) and "COUNT" not in ops:
        ops.append("COUNT")
    if re.search(r"\b(vendor-wise|by\s+vendor|per\s+vendor|group\s+by)\b", q_lower) and "GROUP_BY" not in ops:
        ops.append("GROUP_BY")
    if re.search(r"\b(maximum|most|largest|highest|top\s+\d+|top\s+one)\b", q_lower):
        if "TOP_N" not in ops:
            ops.append("TOP_N")
        if "COUNT" not in ops:
            ops.append("COUNT")
        if "vendor" in q_lower and "GROUP_BY" not in ops:
            ops.append("GROUP_BY")
        if req_limit is None:  # no question reading: "top 5" is 5, "the most" is 1
            top = re.search(r"\btop\s+(\d+)", q_lower)
            req_limit = int(top[1]) if top else 1
    primary_obj = readiness.selected_objects[0]
    stitched = stitching.read(question) if primary_obj == stitching.TABLE else None
    if stitched:
        if stitched.counts and "COUNT" not in ops:
            ops.append("COUNT")
        if stitched.versus and "COMPARE" not in ops:
            ops.append("COMPARE")
        req_limit = req_limit or stitched.limit
    # "how many vendors", "which circles have data": one row per vendor or circle, not the number of nodes
    values = distinct_values.column(question) if not stitched and "TOP_N" not in ops else None
    values_in = next((o for o in readiness.selected_objects if values in readiness.selected_columns.get(o, ())), None)
    if values_in and "COUNT" not in ops:
        ops.append("COUNT")
    if primary_obj == "NODE_MW_DATA" and both_types.asks(question):
        ops.append("SITES_WITH_BOTH")
    if not ops:
        ops.append("LIST")

    effective_limit = min(req_limit or 100, hard_cap)
    avail_cols = set(readiness.selected_columns.get(primary_obj, ()))

    filters: list[SQLFilterSpec] = []
    # Vendor filter: prefer structured NLU entities, fall back to text
    nlu_vendors = tuple(v.upper() for v in intent_result.entities.vendors) if intent_result and intent_result.entities.vendors else ()
    vendors = nlu_vendors or named_vendors(q_lower)
    vendor_col = next((c for c in ("VENDOR", "VENDOR_NAME") if c in avail_cols), None)
    if vendors and vendor_col:
        filters.append(SQLFilterSpec(object_name=primary_obj, column_name=vendor_col, operator="UPPER_TRIM_EQ", bind_name="vendor", value=vendors))

    # Node type filter (only when node type explicitly asked, never inferred solely from 4G/5G)
    nlu_ntypes = tuple(nt.upper() for nt in intent_result.entities.node_types) if intent_result and intent_result.entities.node_types else ()
    node_types = nlu_ntypes or named_node_types(q_lower)
    if "GHOST" in node_types:
        node_types = ("GHOST",)  # a node has one type: "ghost eNodeBs" is not "ghost or eNodeB", so the model reads it
    if node_types and "NODE_TYPE" in avail_cols:
        filters.append(SQLFilterSpec(object_name=primary_obj, column_name="NODE_TYPE", operator="=", bind_name="node_type", value=node_types))

    if primary_obj == "NODE_MW_DATA" and "NODE_CATEGORY" in avail_cols and not re.search(r"\bubr\b", q_lower):
        # one table for MW and UBR nodes; NETIQ's own reports tell them apart by this column
        filters.append(SQLFilterSpec(object_name=primary_obj, column_name="NODE_CATEGORY", operator="=", bind_name="node_category", value=("MW",)))

    # Supported technology filter on NODE_DATA
    if primary_obj == "NODE_DATA" and "SUPPORTED_TECHNOLOGY" in avail_cols:
        nlu_techs = {t.upper() for t in intent_result.entities.technologies} if intent_result and intent_result.entities.technologies else set()
        for tech in ("2G", "4G", "5G"):
            if tech in nlu_techs or re.search(rf"\b{tech.lower()}\b", q_lower):
                filters.append(
                    SQLFilterSpec(
                        object_name="NODE_DATA",
                        column_name="SUPPORTED_TECHNOLOGY",
                        operator="INSTR_GT_0",
                        bind_name=f"tech_{tech.lower()}",
                        value=tech,
                    )
                )

    # Missing / IS NOT NULL business filters (Oracle-correct TRIM IS NULL / IS NOT NULL)
    if re.search(r"\bmissing\s+tac\b", q_lower) and "TAC_ID" in avail_cols:
        filters.append(SQLFilterSpec(object_name=primary_obj, column_name="TAC_ID", operator="IS_NULL_OR_BLANK"))
    elif re.search(r"\btac\s+is\s+not\s+null\b|\bwith\s+tac\b", q_lower) and "TAC_ID" in avail_cols:
        filters.append(SQLFilterSpec(object_name=primary_obj, column_name="TAC_ID", operator="IS_NOT_NULL"))
    if re.search(r"\b(?:missing|no|empty|blank)\s+site\s*ids?\b", q_lower):
        if "SITE_FOR_NODE" in avail_cols:
            filters.append(SQLFilterSpec(object_name=primary_obj, column_name="SITE_FOR_NODE", operator="IS_NULL"))
        elif "SITE_ID" in avail_cols and primary_obj != "SITE_DATA":  # "4G cells with no site ID"
            filters.append(SQLFilterSpec(object_name=primary_obj, column_name="SITE_ID", operator="IS_NULL_OR_BLANK"))
    elif re.search(r"\bsite\s*ids?\s+is\s+not\s+null\b", q_lower):
        if "SITE_FOR_NODE" in avail_cols:
            filters.append(SQLFilterSpec(object_name=primary_obj, column_name="SITE_FOR_NODE", operator="IS_NOT_NULL"))
        elif "SITE_ID" in avail_cols:
            filters.append(SQLFilterSpec(object_name=primary_obj, column_name="SITE_ID", operator="IS_NOT_NULL"))

    # Grouping & projections
    group_by: list[tuple[str, str]] = []
    projections: list[tuple[str, str, str | None]] = []
    aggregations: list[str] = []
    order_by: list[tuple[str, str]] = []
    distinct_identity: str | None = None

    if stitched:
        filters += stitched.filters
        group_by += [(stitching.table_of(c), c) for c in stitched.groups]

    if values_in:
        filters.append(SQLFilterSpec(object_name=values_in, column_name=values, operator="IS_NOT_NULL"))
        group_by.append((values_in, values))

    is_count = "COUNT" in ops
    is_group = "GROUP_BY" in ops or "COMPARE" in ops or "TOP_N" in ops

    if "COMPARE" in ops and len(effective_circles) >= 2 and "CIRCLE" in avail_cols:
        group_by.append((primary_obj, "CIRCLE"))

    if ("vendor" in q_lower and ("GROUP_BY" in ops or "TOP_N" in ops)) and "VENDOR" in avail_cols:
        if (primary_obj, "VENDOR") not in group_by:
            group_by.append((primary_obj, "VENDOR"))

    if is_count:  # two vendors or node types named: a number for each, not one sum
        group_by += [(f.object_name, f.column_name) for f in filters
                     if isinstance(f.value, tuple) and len(f.value) > 1 and (f.object_name, f.column_name) not in group_by]

    if is_count and primary_obj == "SITE_DATA" and "SITE_ID" in avail_cols:
        distinct_identity = "SITE_DATA.SITE_ID"
        aggregations.append("COUNT(DISTINCT s.SITE_ID)")
        for g_obj, g_col in group_by:
            projections.append((g_obj, g_col, None))
        projections.append((primary_obj, "SITE_ID", "SITE_COUNT"))
    elif is_count and stitched:
        # a node stored twice repeats the row it is joined to, so with a vendor the rows are counted by their ID
        counted = stitched.distinct or ("ID" if readiness.approved_relationships else None)
        if counted:
            distinct_identity = f"{primary_obj}.{counted}"
        aggregations.append(f"COUNT(DISTINCT {counted})" if counted else "COUNT(*)")
        if group_by:  # the largest group first
            order_by.append((_count_name(distinct_identity), "DESC"))
    elif stitched:
        projections += [(stitching.table_of(c), c, None) for c in stitched.columns]
    elif is_count:
        aggregations.append("COUNT(*)")
        for g_obj, g_col in group_by:
            projections.append((g_obj, g_col, None))
        if "TOP_N" in ops or values_in:
            order_by.append(("RECORD_COUNT", "DESC"))
    else:
        for obj_name in readiness.selected_objects:
            for cname in readiness.selected_columns.get(obj_name, ())[:6]:
                if cname != "STATUS":
                    projections.append((obj_name, cname, None))

    return SQLQueryPlan(
        request_id=request_id or str(uuid.uuid4()),
        domain=readiness.domain or "RAN",
        report_id=readiness.report_id,
        operations=tuple(ops),
        database_objects=readiness.selected_objects,
        projection_columns=tuple(projections),
        filters=tuple(filters),
        aggregations=tuple(aggregations),
        distinct_identity=distinct_identity,
        group_by=tuple(group_by),
        approved_joins=readiness.approved_relationships,
        order_by=tuple(order_by),
        requested_limit=req_limit,
        effective_row_limit=effective_limit,
        effective_circle_scope=effective_circles,
        required_business_rules=tuple(r.rule_id for r in readiness.required_business_rules),
        mapping_evidence=(f"report={readiness.report_id or 'custom'}",),
        readiness_status=SchemaReadinessStatus.READY,
    )


def _count_name(distinct_identity: str | None) -> str:
    """The count column's name, which the answer reads: SITE_COUNT -> "sites"."""
    return "RECORD_COUNT" if not distinct_identity or distinct_identity.endswith(".ID") else "NODE_COUNT" if distinct_identity.endswith("NODE_ID") else "SITE_COUNT"


def _bind_values(flt: SQLFilterSpec, binds: dict[str, Any]) -> str:
    """"= :vendor", or "IN (:vendor, :vendor_2)" when the question names two. Adds the values to `binds`."""
    names = [f"{flt.bind_name}_{i}" if i > 1 else str(flt.bind_name) for i in range(1, len(flt.value) + 1)]
    binds.update(zip(names, flt.value))
    return f"= :{names[0]}" if len(names) == 1 else f"IN ({', '.join(f':{n}' for n in names)})"


def compile_deterministic_oracle_sql(
    plan: SQLQueryPlan,
    registry: UnifiedSchemaRegistry | None = None,
) -> tuple[str, dict[str, Any]]:
    """Compile a validated SQLQueryPlan into parameterized Oracle 19c SQL + bind params."""
    if "SITES_WITH_BOTH" in plan.operations:
        return both_types.compile_sql(plan.database_objects, plan.effective_circle_scope, "COUNT" in plan.operations, plan.effective_row_limit)
    reg = registry or get_schema_registry()
    aliases = {obj: f"t{i + 1}" for i, obj in enumerate(plan.database_objects)}
    primary_obj = plan.database_objects[0]
    p_alias = aliases[primary_obj]

    # SELECT clause
    select_parts: list[str] = []
    if plan.distinct_identity and "COUNT" in plan.operations:
        for g_obj, g_col in plan.group_by:
            select_parts.append(f"{aliases[g_obj]}.{g_col}")
        counted = plan.distinct_identity.rsplit(".", 1)[1]
        select_parts.append(f"COUNT(DISTINCT {p_alias}.{counted}) AS {_count_name(plan.distinct_identity)}")
    elif "COUNT" in plan.operations:
        for g_obj, g_col in plan.group_by:
            select_parts.append(f"{aliases[g_obj]}.{g_col}")
        select_parts.append("COUNT(*) AS RECORD_COUNT")
    else:
        for obj_name, col_name, col_alias in plan.projection_columns:
            expr = f"{aliases[obj_name]}.{col_name}"
            select_parts.append(f"{expr} AS {col_alias}" if col_alias else expr)

    # FROM + approved JOINs
    from_clause = f"FROM {primary_obj} {p_alias}"
    join_clauses: list[str] = []
    joined = {primary_obj}
    for rel in plan.approved_joins:
        if rel.left_object in joined and rel.right_object in aliases and rel.right_object not in joined:
            la, ra = aliases[rel.left_object], aliases[rel.right_object]
            join_clauses.append(
                f"{rel.join_type} JOIN {rel.right_object} {ra} ON {la}.{rel.left_column} = {ra}.{rel.right_column}"
                + (f" AND {la}.CIRCLE = {ra}.CIRCLE" if rel.same_circle else "")
            )
            joined.add(rel.right_object)
        elif rel.right_object in joined and rel.left_object in aliases and rel.left_object not in joined:
            la, ra = aliases[rel.left_object], aliases[rel.right_object]
            join_clauses.append(
                f"{rel.join_type} JOIN {rel.left_object} {la} ON {la}.{rel.left_column} = {ra}.{rel.right_column}"
            )
            joined.add(rel.left_object)

    # WHERE clause (bind parameters only, never string-interpolated user values)
    where_parts: list[str] = []
    binds: dict[str, Any] = {}

    # Current-row predicates per object
    for obj_name in plan.database_objects:
        meta = reg.get_object(obj_name)
        if meta and meta.current_record_predicate:
            a = aliases[obj_name]
            where_parts.append(f"({a}.STATUS IS NULL OR {a}.STATUS <> 'DELETE')")

    # Authorized circle predicates per object (expanded named bind placeholders)
    if plan.effective_circle_scope:
        circle_placeholders: list[str] = []
        for idx, c_code in enumerate(plan.effective_circle_scope):
            bname = f"circle_{idx + 1}"
            binds[bname] = c_code
            circle_placeholders.append(f":{bname}")
        in_list = ", ".join(circle_placeholders)
        for obj_name in plan.database_objects:
            a = aliases[obj_name]
            if len(circle_placeholders) == 1:
                where_parts.append(f"{a}.CIRCLE = {circle_placeholders[0]}")
            else:
                where_parts.append(f"{a}.CIRCLE IN ({in_list})")

    # Plan filters
    for flt in plan.filters:
        a = aliases[flt.object_name]
        if flt.operator == "UPPER_TRIM_EQ" and flt.bind_name:
            where_parts.append(f"UPPER(TRIM({a}.{flt.column_name})) {_bind_values(flt, binds)}")
        elif flt.operator == "=" and flt.bind_name:
            where_parts.append(f"{a}.{flt.column_name} {_bind_values(flt, binds)}")
        elif flt.operator == "INSTR_GT_0" and flt.bind_name:
            binds[flt.bind_name] = flt.value
            where_parts.append(f"INSTR({a}.{flt.column_name}, :{flt.bind_name}) > 0")
        elif flt.operator == "IS_NULL":
            where_parts.append(f"{a}.{flt.column_name} IS NULL")
        elif flt.operator == "IS_NOT_NULL":
            where_parts.append(f"{a}.{flt.column_name} IS NOT NULL")
        elif flt.operator == "IS_NULL_OR_BLANK":
            # In Oracle SQL '' is NULL, so TRIM(col) IS NULL covers both NULL and whitespace-only strings
            where_parts.append(f"({a}.{flt.column_name} IS NULL OR TRIM({a}.{flt.column_name}) IS NULL)")

    once = "DISTINCT " if any(r.same_circle for r in plan.approved_joins) and "COUNT" not in plan.operations else ""
    parts = [f"SELECT {once}{', '.join(select_parts)}", from_clause]
    parts.extend(join_clauses)
    if where_parts:
        parts.append("WHERE " + " AND ".join(where_parts))
    if plan.group_by:
        gb_exprs = [f"{aliases[g_obj]}.{g_col}" for g_obj, g_col in plan.group_by]
        parts.append("GROUP BY " + ", ".join(gb_exprs))
    if plan.order_by:
        ob_exprs = [f"{expr} {direction}" for expr, direction in plan.order_by]
        parts.append("ORDER BY " + ", ".join(ob_exprs))
    parts.append(f"FETCH FIRST {plan.effective_row_limit} ROWS ONLY")

    return " ".join(parts), binds
