"""NETIQ SQL Agent: schema-grounded Oracle 19c SQL planning, generation, validation and read-only execution.

generate(): steps 1-7 of the SQL Agent design (circle gate, schema readiness, focused schema, SQL from the rules or
the sql_agent model, guard, server-side circle filter, guard again). run(): steps 8-10, the read-only run on Oracle
(only while LIVE_SQL_EXECUTION_ENABLED is on; the agent checks the switch itself), the result check and the answer.
There is no mock database: with the switch off nothing runs and the answer says so.
"""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import replace
from decimal import Decimal
from typing import Any

import sqlglot
from sqlglot import exp

from app.llms.llm_client import LLMClient, default_llm_client
from app.sql import both_types, distinct_values, stitching
from app.sql.plan_cache import CachedSQLTemplate, SQLPlanTemplateCache, default_sql_plan_cache
from app.sql.planner import (
    _NODE_TYPES,
    _VENDORS,
    build_sql_query_plan,
    compile_deterministic_oracle_sql,
    named_node_types,
    named_vendors,
)
from app.sql.readiness_and_selector import check_schema_readiness_and_select
from app.sql.registry import UnifiedSchemaRegistry, get_schema_registry
from src.adapters.llm.provider import LLMProviderError
from src.observability import sql_log
from src.observability.audit import audit_log
from src.observability.correlation import request_id as get_correlation_id
from src.adapters.oracle.read_only import LiveSQLDisabledError, blocked_reply, run_read_only
from src.schemas.intent import CANONICAL_GEOGRAPHIC_CIRCLES, IntentResult
from src.schemas.sql_registry import (
    SchemaReadinessResult,
    SchemaReadinessStatus,
    SQLAgentResult,
    SQLGenerationStatus,
    SQLPerformanceProfile,
)
from src.schemas.user import UserContext
from src.security.circle_access import UnauthorizedCircleError
from src.security.destructive_guard import DESTRUCTIVE_REPLY, is_destructive_request
from src.security.sql_guard import OracleSQLGuard, SQLSecurityError
from src.session.identity import _ALIASES, circle_name, normalize_circle
from src.settings.env import settings

_READINESS_TO_GEN_STATUS = {
    SchemaReadinessStatus.UNSUPPORTED: SQLGenerationStatus.UNSUPPORTED,
    SchemaReadinessStatus.UNAUTHORIZED: SQLGenerationStatus.UNAUTHORIZED,
    SchemaReadinessStatus.NEEDS_CLARIFICATION: SQLGenerationStatus.NEEDS_CLARIFICATION,
    SchemaReadinessStatus.INSUFFICIENT_SCHEMA: SQLGenerationStatus.INSUFFICIENT_SCHEMA,
    SchemaReadinessStatus.DOMAIN_METADATA_PENDING: SQLGenerationStatus.DOMAIN_METADATA_PENDING,
    SchemaReadinessStatus.PARTIAL: SQLGenerationStatus.INSUFFICIENT_SCHEMA,
}


# The rules (app/sql/planner.py) read circle, vendor, node type, technology, missing TAC / site ID, counts, vendor-wise
# grouping, top / maximum and circle comparisons. Any other condition ("at site 42326_DL", "inactive", "greater than
# 4", "links DOWN", "per site") they would drop, giving a wrong number: those questions go to the sql_agent model.
# ponytail: a word list, not a parser; widen it when a question slips through with a condition left out.
_RULES_LEAVE_OUT = re.compile(
    r"\b\w+_[A-Z0-9]{2,}\b|\b[A-Z]{2,}[-_]?\d{3,}\w*\b|\b\d{4,}\b"  # a site / node / cell ID
    r"|\b(?:greater|more|less|fewer)\s+than\b|[<>]=?|\bat\s+(?:least|most)\b|\babove\b|\bbelow\b|\bexceed\w*"
    r"|\b(?:in)?active\b|\bdown\b|\blocked\b|\bunlocked\b|\b(?:en|dis)abled?\b|\boperational\b|\bundiscovered\b"
    r"|\bpeer\b|\bduplicate\w*\b|\bhaving\b|\bwhere\b|\bsingle\b|\bsince\b|\bbetween\s+\d|\blast\s+(?:week|month|day)"
    r"|\bper\s+(?!vendor\b)\w+|\b(?!vendor)\w+[-\s]wise\b|\bby\s+(?!vendor\b)(?:circle|site|technology|band|type)\b"
    r"|\bwithout\b|\bmissing\s+(?!tac\b|site\s+ids?\b)\w+|\bnot\b|\bband\b|\bearfcn\b|\bfrequenc\w*"
    r"|(?<!associated )(?<!linked )(?<!connected )(?<!mapped )\bwith\b(?!\s+(?:missing|no)\s)|\bwhose\b|\bmodulation\b|\bcapacity\b|\bconfig\w*|\bqam\b|\bxpic\b|\bghz\b"
    r"|\bproduct\s*type\b|\d\s*\+\s*\d",  # MW conditions: "links with 1024QAM", "1+0 links"
    re.IGNORECASE,
)


# The words the rules read, or that change nothing ("show me", "kitne ... hai"). Any other word may be a condition
# ("outdoor", "Ceragon"), which the rules would drop: they'd count too many and say SUCCESS (26 Dec).
# ponytail: a missing everyday word costs a model call or a refusal, never a wrong number; add it here when it shows up.
_RULES_READ = frozenset(f"""
a an the this that these those there here is are was were be been do does did done has have had can could would will
i we you me my our us it its s to of in on at for from by and or with also please pls kindly just now right current
currently today so far show give list display get got fetch find tell provide return pull see check want need know let
view what whats which who how many much no missing empty blank present available exist exists existing any every each all
some overall entire whole full total totals number numbers count counts sum compare comparison vs versus between
difference top most maximum largest highest group grouped per wise one two three only both unique distinct
associated corresponding parent their support supports supporting pan
netiq network database db system inventory report reports record records row rows data detail details info information
node nodes site sites cell cells link links hop hops board boards cabinet cabinets ip ips address addresses tac id ids
mw microwave ran tr transmission vendor vendors manufacturer oem circle circles state region india
me mein ka ki ke ko se hai hain kitne kitna kitni dikhao batao bata do dedo sab sabhi kya aur chahiye mujhe
{" ".join(_VENDORS)} {" ".join(f"{t} {t}s" for t in _NODE_TYPES)}
""".split())
_CIRCLE_WORDS = re.compile(r"\b(?:" + "|".join(re.escape(n) for n in sorted({*_ALIASES, *_ALIASES.values()}, key=len, reverse=True))
                           + r")\b|\b[245]g\b", re.IGNORECASE)


_READ_SAFE_PHRASES = re.compile(
    r"\b(?:where\s+(?:tac|site\s*ids?)\s+is\s+not\s+null|(?:tac|site\s*ids?)\s+is\s+not\s+null)\b",
    re.IGNORECASE,
)


def _rules_leave_out_a_condition(question: str) -> bool:
    cleaned = _READ_SAFE_PHRASES.sub(" ", question)
    return bool(_RULES_LEAVE_OUT.search(cleaned)
                or set(re.findall(r"[a-z]+", _CIRCLE_WORDS.sub(" ", cleaned.lower()))) - _RULES_READ)


# Words the model writes as SQL syntax (ORDER BY, AVG), not as a name or a value.
_SAID_AS_SYNTAX = frozenset("sort sorted order ordered ascending descending average percentage latest newest oldest "
                            "lowest least minimum smallest".split())

_STATE = re.compile(r"\b(?:(?:in)?active|down|(?:un)?locked|(?:en|dis)abled?|operational|undiscovered)\b")
_STATE_COLUMN = re.compile(r"active|admin|oper|lock|state|enabl|discover")


def _model_left_out(question: str, sql: str) -> list[str]:
    """What the question names and the model's SQL doesn't mention: a condition the model dropped ("Ceragon", "Nokia",
    a site ID, "down"), or a vendor it made up. The guard can't see this: such SQL is safe, but it answers another
    question."""
    asked, said = question.lower(), sql.lower()
    exact = re.findall(r"\b[245]g\b|\b\w*\d{3,}\w*\b", asked)
    exact += [v.lower() for v in (*named_vendors(asked), *named_node_types(asked))]
    made_up = [f"{v.lower()} (not asked)" for v in _VENDORS if f"'{v.lower()}'" in said and v.lower() not in asked]
    state = _STATE.findall(asked) if not _STATE_COLUMN.search(said) else []  # "down" is IS_ACTIVE = 0: any state column
    # The other conditions in _RULES_LEAVE_OUT are written in too many ways to check here; the prompt explains them
    words = set(re.findall(r"[a-z]+", _RULES_LEAVE_OUT.sub(" ", _CIRCLE_WORDS.sub(" ", asked))))
    words -= _RULES_READ | _SAID_AS_SYNTAX
    # ponytail: the first 4 letters, so "sectors" finds SECTOR_ID; a synonym ("antenna height" for AGL) is refused
    names = re.findall(r"[a-z]+", said)
    return ([w for w in dict.fromkeys(exact) if w not in said] + state + made_up
            + sorted(w for w in words if not any(n.startswith(w[:4]) for n in names)))


def _named_circles(question: str, intent_result: IntentResult | None) -> set[str]:
    """The circles the question names: from the question reading, or from the words when the reading is missing or
    has none (the reading model timed out: "Mumbai me Huawei ke kitne nodes" must still be Mumbai only)."""
    if intent_result is not None and intent_result.entities.circles:
        return set(intent_result.entities.circles)
    from app.orchestrator.chat_service import _extract_circles_from_text  # lazy: the chat service imports this agent
    return set(_extract_circles_from_text(question))


_TECH_TABLE = {"2G": "CELLS_2G", "4G": "CELL4G_DATA", "5G": "CELL5G_DATA"}
_EMPTY = r"(?:missing|no|without|empty|blank)\s+"


def _plan_leaves_out(question: str, plan: Any, intent_result: IntentResult | None) -> str | None:
    """What the question names that the rule-built SQL doesn't apply, or None when it keeps all of it.

    The planner reads a vendor, node type, technology or missing TAC / site ID from the words, then drops it when
    the chosen table has no such column ("4G cells from Nokia": CELL4G_DATA has no VENDOR). Checking the finished
    plan catches every such case, however the question is phrased.
    """
    q = question.lower()
    applied = {f.column_name: f.value for f in plan.filters}
    values = distinct_values.column(question)
    if values and "TOP_N" not in plan.operations and plan.database_objects[0] != stitching.TABLE \
            and values not in {column for _, column in plan.group_by}:
        return "what to count"
    if set(named_vendors(q)) - set(applied.get("VENDOR") or applied.get("VENDOR_NAME") or ()):
        return "vendor"
    if set(named_node_types(q)) - set(applied.get("NODE_TYPE") or ()):
        return "node type"
    for tech in re.findall(r"\b([245]g)\b", q):
        if _TECH_TABLE[tech.upper()] not in plan.database_objects and not applied.keys() & {"SUPPORTED_TECHNOLOGY", "TECHNOLOGY"}:
            return "technology"
    if re.search(rf"\b{_EMPTY}tac\b", q) and "TAC_ID" not in applied:
        return "missing TAC"
    if re.search(rf"\b{_EMPTY}site", q) and not {"SITE_FOR_NODE", "SITE_ID"} & applied.keys():
        return "missing site ID"
    named = _named_circles(question, intent_result)
    if named and not named <= set(plan.effective_circle_scope):  # empty scope = every circle, so a named one is lost
        return "circle"
    return None


def _model_request(question: str, row_limit: int, circles: tuple[str, ...] = ()) -> str:
    """The question plus what the model must keep to: the circle codes it names and the row limit.

    Without the codes the model gives up on "in Bihar": it can't tell that CIRCLE holds 'BR'.
    """
    where = (f"\nCircles: filter CIRCLE IN ({', '.join(repr(c) for c in circles)}) (NETIQ circle codes)."
             if circles else "")
    return f"{question}{where}\nRow limit: end with FETCH FIRST {row_limit} ROWS ONLY."


def _loose_or(sql: str) -> bool:
    """A WHERE whose top is an OR ("STATUS IS NULL OR STATUS <> 'DELETE' AND ..." without brackets): the OR cancels
    every other condition. NETIQ's current-rows rule is always AND-ed, so a top-level OR is always this mistake."""
    try:
        tree = sqlglot.parse_one(sql, read="oracle")
    except Exception:  # the guard reports SQL it can't read
        return False
    return any(isinstance(w.this, exp.Or) for w in tree.find_all(exp.Where))


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _words(column: str) -> str:
    """SITE_ID -> "site ID": short words (MW, ID, 4G) keep their capitals."""
    return " ".join(w if len(w) <= 2 or any(ch.isdigit() for ch in w) else w.lower()
                    for w in re.split(r"[^A-Za-z0-9]+", column) if w)


def _plural(noun: str, n: int = 2) -> str:
    return noun if n == 1 or noun.endswith("s") else noun + "s"


def _counted(column: str) -> str:
    """What a count column counts: MW_NODE_COUNT -> "MW nodes", CELLS -> "cells", COUNT(*) -> "records"."""
    words = [w for w in re.split(r"[^A-Za-z0-9]+", column.upper())
             if w and w not in ("COUNT", "TOTAL", "NO", "OF", "NUM", "NUMBER", "RECORD", "RECORDS")]
    return _plural(_words("_".join(words))) if words else "records"


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)


def _shown(value: Any) -> str:
    return f"{value:,}" if _is_number(value) else str(value)


def _scope(circles: tuple[str, ...], user: UserContext) -> str:
    """The circles the SQL searched; only without one, what the user may see."""
    if circles:
        return _and(sorted(circle_name(c) for c in circles))
    return "all circles" if "*" in user.permitted_circles else \
        f"your circles ({_and(sorted(circle_name(c) for c in user.permitted_circles))})"


def _circles_with_stitching(user: UserContext, **connected: Any) -> set[str]:
    """The circles the stitching table has rows for, of those the user may see."""
    sql, binds = OracleSQLGuard.enforce_circle_scope(stitching.CIRCLES_SQL, user=user)
    return {normalize_circle(c) for (c,) in run_read_only(sql, user, binds=binds, **connected).rows if c}


def _describe_values(question: str, plan: Any, rows: list[tuple], user: UserContext) -> str:
    """"3 vendors have RAN nodes in Bihar: Samsung 900, ...", or the circles with data and those without."""
    table, column = plan.group_by[0]
    counts: dict[str, list] = {}
    for value, n in rows:  # the most common spelling first: "NOKIA " is Nokia too
        counts.setdefault(str(value).strip().upper(), [str(value).strip(), 0])[1] += n
    data = {"NODE_DATA": "RAN nodes", "NODE_MW_DATA": "MW nodes"}.get(plan.database_objects[0], "records")
    named = {code: f"{circle_name(code)} ({code})" if column == "CIRCLE" else name for code, (name, _) in counts.items()}
    items = [f"{named[code]} {n:,}" for code, (_, n) in sorted(counts.items(), key=lambda c: -c[1][1])]
    conditions = any(f.operator != "IS_NOT_NULL" and f.column_name != "NODE_CATEGORY" for f in plan.filters)
    answer = (f"{len(items)} {_plural(distinct_values.NOUNS[column], len(items))} {'has' if len(items) == 1 else 'have'} "
              f"{'matching ' if conditions else ''}{data}"
              f"{'' if column == 'CIRCLE' else ' in ' + _scope(plan.effective_circle_scope, user)}: {_and(items)}.")
    if column == "CIRCLE" and not conditions:
        none = sorted(set(plan.effective_circle_scope or CANONICAL_GEOGRAPHIC_CIRCLES) - set(counts), key=circle_name)
        if none:
            answer += f" No {data} for {len(none)} {_plural('circle', len(none))}: {_and([f'{circle_name(c)} ({c})' for c in none])}."
    if table == "NODE_DATA" and not re.search(r"\b(?:ran|[245]g|cells?|\w*nodebs?|bts|sran\w*)\b", question, re.IGNORECASE):
        answer += " You didn't name the data, so I counted RAN nodes. For microwave, ask for MW nodes."
    return answer


def _describe_rows(columns: list[str], rows: list[tuple], truncated: bool, user: UserContext,
                   circles: tuple[str, ...] = (), asked: int | None = None) -> str:
    """Step 9: the answer in words: "MW nodes by vendor in Haryana and Punjab: Ceragon 167 and Cambium 1." No rows:
    say so, never invent any."""
    scope = _scope(circles, user)
    if not rows:
        return f"I found no matching records for this in {scope}."
    more = (f" These are the first {len(rows):,}; there are more. Ask a narrower question to see the rest."
            if truncated else "")
    if len(rows) == 1 and len(columns) == 1:
        value = rows[0][0]
        name = _counted(columns[0]) if _is_number(value) else _words(columns[0])
        return f"{name[:1].upper()}{name[1:]} in {scope}: {_shown(value)}."
    if len(columns) == 2 and all(_is_number(r[1]) for r in rows):  # a count per vendor, per circle, ...
        items = [f"{r[0]} {_shown(r[1])}" for r in rows[:10]]
        listed = _and(items) if len(rows) <= 10 else ", ".join(items) + f" and {len(rows) - 10:,} more in the table"
        name, group = _counted(columns[1]), _words(columns[0])
        only = (f" Only {len(rows)} {_plural(group, len(rows))} found." if asked and len(rows) < asked and not truncated
                else "")
        return f"{name[:1].upper()}{name[1:]} by {group} in {scope}: {listed}.{only}{more}"
    if truncated:
        return (f"Here are the first {len(rows):,} records in {scope}; there are more. "
                "Ask a narrower question to see the rest.")
    return f"Found {len(rows):,} {_plural('record', len(rows))} in {scope}; they're in the table below."


def _not_generated_reply(res: SQLAgentResult, user: UserContext) -> str:
    """Why no SQL was written, in plain words (steps 1-7 stopped)."""
    if res.validation_status == "DESTRUCTIVE_REQUEST":
        return DESTRUCTIVE_REPLY
    if res.status == SQLGenerationStatus.NEEDS_CLARIFICATION and res.clarification_question:
        return res.clarification_question
    if res.status == SQLGenerationStatus.UNAUTHORIZED:
        return blocked_reply(UnauthorizedCircleError(res.validation_error or ""), user)
    if res.status == SQLGenerationStatus.GUARD_REJECTED:
        return blocked_reply(SQLSecurityError(res.validation_error or ""), user)
    if res.status == SQLGenerationStatus.FAILED:
        return "The SQL model didn't answer just now, so I didn't guess a query. Please try again in a few minutes."
    return ("NETIQ's database map doesn't cover this question yet, so I can't write a query for it safely. "
            "The NETIQ team can add the tables it needs.")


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
        plan_cache: SQLPlanTemplateCache | None = None,
    ) -> None:
        self.llm_client = llm_client or default_llm_client
        self.registry = registry or get_schema_registry()
        self.plan_cache = plan_cache or default_sql_plan_cache

    async def run(
        self,
        question: str,
        *,
        user_context: UserContext,
        intent_result: IntentResult | None = None,
        request_context: dict[str, Any] | None = None,
        explicit_circle: str | None = None,
        force_llm: bool = False,
        connect: Any = None,
    ) -> SQLAgentResult:
        """All 10 steps (_run), and a line in logs/sql_queries.log."""
        res = await self._run(question, user_context=user_context, intent_result=intent_result, request_context=request_context,
                              explicit_circle=explicit_circle, force_llm=force_llm, connect=connect)
        sql_log.add(res, user_context.username)
        return res

    async def _run(
        self,
        question: str,
        *,
        user_context: UserContext,
        intent_result: IntentResult | None,
        request_context: dict[str, Any] | None,
        explicit_circle: str | None,
        force_llm: bool,
        connect: Any,
    ) -> SQLAgentResult:
        """All 10 steps: generate (1-7), then run read-only on Oracle (8), check the rows (9) and answer (10).

        Step 8 runs only while LIVE_SQL_EXECUTION_ENABLED is on; the agent checks it here, and run_read_only
        checks it again. Rows only ever come from Oracle: off, failed or timed out means no rows and a plain reason.
        """
        t_run0 = time.perf_counter()
        res = await self.generate(
            question, intent_result=intent_result, user_context=user_context, request_context=request_context,
            explicit_circle=explicit_circle, force_llm=force_llm,
        )
        if res.status != SQLGenerationStatus.SUCCESS:
            return res.model_copy(update={"answer": _not_generated_reply(res, user_context)})
        if not settings.live_sql_execution_enabled:
            return res.model_copy(update={"execution_status": "EXECUTION_OFF",
                                          "answer": blocked_reply(LiveSQLDisabledError(), user_context)})
        plan = res.query_plan
        bound = {str(v) for v in (res.bind_parameters or {}).values()}
        searched = plan.effective_circle_scope or tuple(
            c for c in _named_circles(question, intent_result) if f"'{c}'" in res.final_sql or c in bound)
        connected = {"connect": connect} if connect else {}
        have: set[str] | None = None  # the circles in the stitching table, where the answer depends on them
        db_timings: dict[str, float] = {}
        t_exec0 = time.perf_counter()
        try:
            out = await asyncio.to_thread(
                run_read_only, res.final_sql, user_context, max_rows=plan.effective_row_limit,
                binds=res.bind_parameters, timing_out=db_timings, **connected,
            )
            exec_total_ms = (time.perf_counter() - t_exec0) * 1000
            # One circle with a result has data. A 0 can also mean that the table has nothing for that circle
            if stitching.TABLE in res.final_sql and not (len(searched) == 1 and any(map(any, out.rows))):
                have = await asyncio.to_thread(_circles_with_stitching, user_context, **connected)
        except Exception as err:  # run_read_only has written the audit line; the user gets the plain reason
            exec_ms = int((time.perf_counter() - t_exec0) * 1000)
            return res.model_copy(update={
                "execution_status": "FAILED",
                "execution_error": str(err),
                "execution_latency_ms": exec_ms,
                "total_latency_ms": int((time.perf_counter() - t_run0) * 1000),
                "answer": blocked_reply(err, user_context),
            })
        no_data = have is not None and not have.intersection(searched or have)
        if no_data:
            out = replace(out, rows=[])  # not a table with a 0 in it
        truncated = out.truncated or (plan.requested_limit is None and len(out.rows) >= plan.effective_row_limit)
        t_comp = time.perf_counter()
        values = distinct_values.column(question)
        by_value = out.rows and res.generation_path != "LLM" and [c for _, c in plan.group_by] == [values]
        answer = _describe_values(question, plan, out.rows, user_context) if by_value else _describe_rows(
            out.columns, out.rows, truncated, user_context,
            searched if have is None else tuple(have.intersection(searched or have)), plan.requested_limit)
        if any(r.same_circle for r in plan.approved_joins):  # an inner join: rows whose node is in no node list are not in it
            answer += " Sites whose vendor isn't known are left out."
        if no_data:
            answer = (f"This stitching data isn't available for {_scope(searched, user_context) if searched else 'any circle'} yet, "
                      "so I can't give a number or a list."
                      + (f" It's available for {_scope(tuple(have), user_context)}." if have else ""))
        elif have is not None and (lacking := set(searched or CANONICAL_GEOGRAPHIC_CIRCLES) - have):
            others = _scope(tuple(lacking), user_context) if searched else "the other circles"
            answer += f" This data isn't available for {others} yet."
        comp_ms = (time.perf_counter() - t_comp) * 1000
        end_to_end_ms = (time.perf_counter() - t_run0) * 1000
        perf = (res.performance or SQLPerformanceProfile()).model_copy(update={
            "oracle_connect_ms": db_timings.get("oracle_connect_ms", 0.0),
            "privilege_check_ms": db_timings.get("privilege_check_ms", 0.0),
            "sql_execution_ms": db_timings.get("sql_execution_ms", 0.0),
            "result_fetch_ms": db_timings.get("result_fetch_ms", 0.0),
            "response_composition_ms": round(comp_ms, 3),
            "execution_total_ms": round(exec_total_ms, 3),
            "end_to_end_ms": round(end_to_end_ms, 3),
        })
        audit_log.info("sql_agent_lifecycle", extra={
            "correlation_id": perf.correlation_id,
            "generation_path": res.generation_path,
            "cache_hit": res.cache_hit,
            "validation_status": res.validation_status,
            "repair_attempts": res.repair_attempts,
            "execution_total_ms": round(exec_total_ms, 3),
            "end_to_end_ms": round(end_to_end_ms, 3),
        })
        return res.model_copy(update={
            "execution_status": "EXECUTED", "live_execution": True, "columns": out.columns,
            "rows": [list(r) for r in out.rows], "truncated": truncated,
            "execution_latency_ms": int(exec_total_ms),
            "total_latency_ms": int(end_to_end_ms),
            "answer": answer,
            "performance": perf,
        })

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
        """Steps 1-7: plan, generate, circle-enforce and validate Oracle SQL. Doesn't run it: run() does."""
        t0 = time.perf_counter()
        corr_id = (request_context or {}).get("request_id") or get_correlation_id()
        if is_destructive_request(question):  # before the schema, the rules or the model see it
            reason = "The question asks to delete or change data."
            audit_log.warning("sql_request_blocked", extra={
                "user": user_context.username, "question": question, "reason": reason})
            return SQLAgentResult(
                status=SQLGenerationStatus.GUARD_REJECTED, question=question,
                readiness=SchemaReadinessResult(status=SchemaReadinessStatus.UNSUPPORTED, reason=reason),
                validation_status="DESTRUCTIVE_REQUEST", validation_error=reason,
                total_latency_ms=int((time.perf_counter() - t0) * 1000), live_execution=False,
                performance=SQLPerformanceProfile(correlation_id=corr_id, end_to_end_ms=round((time.perf_counter() - t0) * 1000, 3)),
            )
        named = _named_circles(question, intent_result)
        if explicit_circle is None and (len(named) == 1 or named and (stitching.about(question) or distinct_values.column(question))) \
                and not (intent_result and intent_result.entities.circles):
            explicit_circle = tuple(sorted(named))  # the reading is missing: the circles come from the words

        t_ready = time.perf_counter()
        readiness, effective_circles = check_schema_readiness_and_select(
            question,
            intent_result=intent_result,
            user=user_context,
            explicit_circle=explicit_circle,
            registry=self.registry,
        )
        readiness_ms = (time.perf_counter() - t_ready) * 1000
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
                performance=SQLPerformanceProfile(
                    correlation_id=corr_id,
                    readiness_validation_ms=round(readiness_ms, 3),
                    end_to_end_ms=round((time.perf_counter() - t0) * 1000, 3),
                ),
            )

        t_plan = time.perf_counter()
        plan = build_sql_query_plan(
            question,
            intent_result=intent_result,
            readiness=readiness,
            effective_circles=effective_circles,
            request_id=corr_id,
        )
        planning_ms = (time.perf_counter() - t_plan) * 1000
        meta_ver = self.registry.reconciliation.metadata_version
        norm_q_for_cache = _CIRCLE_WORDS.sub("<CIRCLE>", question)
        cache_key = SQLPlanTemplateCache.build_key(
            normalized_question=norm_q_for_cache,
            operations=plan.operations,
            report_id=plan.report_id,
            selected_objects=plan.database_objects,
            join_ids=tuple(r.relationship_id for r in plan.approved_joins),
            # the question's "4G" and "5G" both read <CIRCLE> above, but their SQL has other bind names (29 Dec)
            filters=tuple((f.column_name, f.operator, f.bind_name, len(f.value) if isinstance(f.value, tuple) else 1)
                          for f in plan.filters),
            circle_arity=len(plan.effective_circle_scope),
            row_limit=plan.effective_row_limit,
            metadata_version=meta_ver,
        )
        can_use_deterministic = (
            not force_llm
            and not _rules_leave_out_a_condition(
                stitching.read(question).rest if plan.database_objects[0] == stitching.TABLE
                else both_types.without(question) if "SITES_WITH_BOTH" in plan.operations else distinct_values.without(question))
            and _plan_leaves_out(question, plan, intent_result) is None
        )

        # Path 0: Safe SQL template cache lookup (never caches binds/permissions/rows; re-validates every hit)
        if can_use_deterministic:
            t_cache = time.perf_counter()
            cached = self.plan_cache.get(cache_key, metadata_version=meta_ver)
            cache_ms = (time.perf_counter() - t_cache) * 1000
            if cached is not None:
                _, fresh_binds = compile_deterministic_oracle_sql(plan, registry=self.registry)
                return self._validate_and_finalize(
                    question=question,
                    readiness=readiness,
                    plan=plan,
                    proposed_sql=cached.sql_template,
                    binds=fresh_binds,
                    user_context=user_context,
                    generation_path="CACHE",
                    model_used=cached.model_used,
                    llm_invoked=False,
                    repair_attempts=0,
                    generation_latency_ms=0,
                    t0=t0,
                    cache_hit=True,
                    perf_seed={
                        "correlation_id": corr_id,
                        "readiness_validation_ms": round(readiness_ms, 3),
                        "sql_planning_ms": round(planning_ms, 3),
                        "cache_lookup_ms": round(cache_ms, 3),
                    },
                )

        # Path A: Deterministic AST/plan compilation for supported common patterns, when it keeps every condition
        if can_use_deterministic:
            t_comp = time.perf_counter()
            det_sql, binds = compile_deterministic_oracle_sql(plan, registry=self.registry)
            comp_ms = (time.perf_counter() - t_comp) * 1000
            res = self._validate_and_finalize(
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
                perf_seed={
                    "correlation_id": corr_id,
                    "readiness_validation_ms": round(readiness_ms, 3),
                    "sql_planning_ms": round(planning_ms, 3),
                    "deterministic_compile_ms": round(comp_ms, 3),
                },
            )
            if res.status == SQLGenerationStatus.SUCCESS and res.final_sql:
                self.plan_cache.put(
                    cache_key,
                    CachedSQLTemplate(
                        sql_template=res.final_sql,
                        generation_path="DETERMINISTIC",
                        report_id=plan.report_id,
                        selected_objects=plan.database_objects,
                        model_used=None,
                        metadata_version=meta_ver,
                        created_at=time.monotonic(),
                    ),
                )
            return res

        # Path B: LLM-assisted generation using focused schema fragment + 1 bounded repair
        t_llm = time.perf_counter()
        request = _model_request(question, plan.effective_row_limit,
                                 plan.effective_circle_scope or tuple(sorted(_named_circles(question, intent_result))))
        try:
            llm_res = await self.llm_client.generate_sql(request, schema_info=readiness.focused_schema_ddl)
        except (LLMProviderError, TimeoutError, OSError) as err:  # model busy or down: say so, no guessed SQL
            return SQLAgentResult(
                status=SQLGenerationStatus.FAILED, question=question, resolved_domain=readiness.domain,
                resolved_report=readiness.report_id, readiness=readiness, query_plan=plan, generation_path="LLM",
                validation_status="MODEL_UNAVAILABLE", validation_error=f"The SQL model didn't answer: {type(err).__name__}",
                llm_invoked=True, total_latency_ms=int((time.perf_counter() - t0) * 1000), live_execution=False,
            )
        llm_ms = int((time.perf_counter() - t_llm) * 1000)
        proposed_sql = _strip_sql_fences(llm_res.response_text)

        left_out = _model_left_out(question, proposed_sql)
        if left_out or "-- INSUFFICIENT_SCHEMA" in proposed_sql.upper():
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
                validation_error=(f"The model's SQL doesn't match the question: {', '.join(left_out)}." if left_out else
                                  "Model indicated supplied focused schema is insufficient."),
                model_used=llm_res.model,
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
            model_used=llm_res.model,
            llm_invoked=True,
            repair_attempts=0,
            generation_latency_ms=llm_ms,
            t0=t0,
        )
        if res.status == SQLGenerationStatus.GUARD_REJECTED and res.validation_error:
            # At most one bounded repair attempt for guard syntax/column errors (never auth failures)
            repair_prompt = (
                f"{request}\n\nPrevious SQL failed validation with: {res.validation_error}\n"
                "Fix the SQL using ONLY the supplied focused schema."
            )
            t_rep = time.perf_counter()
            try:
                rep_res = await self.llm_client.generate_sql(repair_prompt, schema_info=readiness.focused_schema_ddl)
            except (LLMProviderError, TimeoutError, OSError):
                return res  # the first answer's guard refusal stands
            rep_ms = int((time.perf_counter() - t_rep) * 1000)
            rep_sql = _strip_sql_fences(rep_res.response_text)
            if "-- INSUFFICIENT_SCHEMA" not in rep_sql.upper() and not _model_left_out(question, rep_sql):
                return self._validate_and_finalize(
                    question=question,
                    readiness=readiness,
                    plan=plan,
                    proposed_sql=rep_sql,
                    binds={},
                    user_context=user_context,
                    generation_path="LLM",
                    model_used=rep_res.model,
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
        cache_hit: bool = False,
        perf_seed: dict[str, Any] | None = None,
    ) -> SQLAgentResult:
        t_val0 = time.perf_counter()
        enforce_ms = 0.0
        allowed_ctx = set(readiness.selected_objects) if readiness and readiness.selected_objects else None
        try:
            # Pass 1: Structural & schema validation (restricted to selected schema context)
            if generation_path in ("DETERMINISTIC", "CACHE"):
                OracleSQLGuard.validate_query(
                    proposed_sql,
                    user=user_context,
                    max_rows=plan.effective_row_limit,
                    bind_params=binds,
                    allowed_tables=allowed_ctx,
                )
                final_sql, final_binds = proposed_sql, binds
            else:
                if _loose_or(proposed_sql):
                    raise SQLSecurityError("An OR condition is not in brackets, so it cancels the other conditions. "
                                           "Put each OR group in brackets.")
                if re.search(r"\bstatus\s+is\s+null\s+and\s+(?:\w+\.)?status\s*(?:<>|!=)", proposed_sql, re.IGNORECASE):
                    raise SQLSecurityError("STATUS can't be NULL and also differ from 'DELETE', so no row matches. "
                                           "Write (STATUS IS NULL OR STATUS <> 'DELETE').")
                t_enf = time.perf_counter()
                enforced_sql, final_binds = OracleSQLGuard.enforce_circle_scope(
                    proposed_sql, user=user_context, bind_params=binds
                )
                enforce_ms = (time.perf_counter() - t_enf) * 1000
                final_sql = OracleSQLGuard.validate_query(
                    enforced_sql,
                    user=user_context,
                    max_rows=plan.effective_row_limit,
                    bind_params=final_binds,
                    allowed_tables=allowed_ctx,
                )
        except UnauthorizedCircleError as auth_err:
            val_ms = (time.perf_counter() - t_val0) * 1000
            end_ms = (time.perf_counter() - t0) * 1000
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
                cache_hit=cache_hit,
                generation_latency_ms=generation_latency_ms,
                total_latency_ms=int(end_ms),
                live_execution=False,
                performance=SQLPerformanceProfile(**(perf_seed or {}), sql_validation_ms=round(val_ms, 3), circle_enforcement_ms=round(enforce_ms, 3), generation_total_ms=round(end_ms, 3), end_to_end_ms=round(end_ms, 3), cache_hit=cache_hit),
            )
        except SQLSecurityError as sec_err:
            val_ms = (time.perf_counter() - t_val0) * 1000
            end_ms = (time.perf_counter() - t0) * 1000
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
                cache_hit=cache_hit,
                generation_latency_ms=generation_latency_ms,
                total_latency_ms=int(end_ms),
                live_execution=False,
                performance=SQLPerformanceProfile(**(perf_seed or {}), sql_validation_ms=round(val_ms, 3), circle_enforcement_ms=round(enforce_ms, 3), generation_total_ms=round(end_ms, 3), end_to_end_ms=round(end_ms, 3), cache_hit=cache_hit),
            )

        val_ms = (time.perf_counter() - t_val0) * 1000
        end_ms = (time.perf_counter() - t0) * 1000
        perf = SQLPerformanceProfile(
            **(perf_seed or {}),
            sql_validation_ms=round(val_ms, 3),
            circle_enforcement_ms=round(enforce_ms, 3),
            generation_total_ms=round(end_ms, 3),
            end_to_end_ms=round(end_ms, 3),
            cache_hit=cache_hit,
        )
        audit_log.info("sql_agent_lifecycle", extra={
            "correlation_id": perf.correlation_id,
            "generation_path": generation_path,
            "cache_hit": cache_hit,
            "validation_status": "VALIDATED_READ_ONLY",
            "repair_attempts": repair_attempts,
            "end_to_end_ms": round(end_ms, 3),
        })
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
            cache_hit=cache_hit,
            generation_latency_ms=generation_latency_ms,
            total_latency_ms=int(end_ms),
            live_execution=False,
            performance=perf,
        )


default_sql_agent = SQLAgent()
