"""Oracle 19c SQL Security Guard, Schema Allowlisting, and Anti-Injection Validator.

Architecture Role:
------------------
Parses and validates all agent-generated SQL queries using SQLGlot (Oracle dialect).
Guarantees:
1. Strict Read-Only: one SELECT only. No DDL, DML, PL/SQL, FOR UPDATE, SELECT INTO, package calls
   (DBMS_*, UTL_*) or functions Oracle does not ship (a user-defined function can write).
2. Verified Schema Only: every table and column must be in configs/sql_allowlist.yaml.
3. Multi-Tenant Isolation: a user who sees only some circles must filter every table on their own circles.
4. Mandatory Row Limits: `FETCH FIRST n ROWS ONLY` or `ROWNUM <= n`, at most limits.yaml sql.max_rows.
5. Injection Resistance: Detects tautologies (1=1), comment injections, and union leaks.
6. Safe Execution Gate: queries run only through src/adapters/oracle/read_only.py, switched off by default.
"""

import re
from pathlib import Path
from typing import Any

import sqlglot
import sqlglot.expressions as exp

from src.schemas.user import UserContext
from src.security.circle_access import UnauthorizedCircleError
from src.session.identity import normalize_circle
from src.settings.env import settings
from src.settings.loader import load_limits_config, load_yaml_file


class SQLSecurityError(Exception):
    """Raised when a SQL query violates security policies or schema allowlists."""
    pass


def load_approved_schema(path: Path) -> dict[str, set[str]]:
    """Tables and columns the SQL Agent may read, from a file like configs/sql_allowlist.yaml."""
    tables = load_yaml_file(path).get("tables") or {}
    return {str(t).upper(): {str(c).upper() for c in cols} for t, cols in tables.items()}


def load_circle_strategies(path: Path) -> dict[str, str]:
    """Per-object circle scope strategy from configs/sql_allowlist.yaml."""
    raw = load_yaml_file(path).get("circle_strategies") or {}
    return {str(t).upper(): str(s) for t, s in raw.items()}


APPROVED_SCHEMA: dict[str, set[str]] = load_approved_schema(settings.config_dir / "sql_allowlist.yaml")
CIRCLE_STRATEGIES: dict[str, str] = load_circle_strategies(settings.config_dir / "sql_allowlist.yaml")
CIRCLE_COLUMN = "CIRCLE"
CIRCLE_COLUMNS = {"CIRCLE", "CIRCLE_ID"}
PSEUDO_COLUMNS = {"ROWNUM"}
# Oracle functions sqlglot has no name for. Any other unnamed function is refused.
PLAIN_FUNCTIONS = {"TRUNC"}


def _and_parts(cond: exp.Expression | None) -> list[exp.Expression]:
    """The conditions every row must meet: the parts joined by AND, not those inside an OR."""
    if cond is None:
        return []
    cond = cond.unnest()
    if isinstance(cond, exp.And):
        return _and_parts(cond.this) + _and_parts(cond.expression)
    return [cond]


def _where_parts(select: exp.Select) -> list[exp.Expression]:
    where = select.args.get("where")
    return _and_parts(where.this) if where is not None else []


def _circle_filter(
    node: exp.Expression,
    bind_params: dict[str, Any] | None = None,
) -> tuple[str, list[str]] | None:
    """(table alias, circles) for `circle = 'X'` / `circle = :b` / `circle IN (...)`; None otherwise."""
    if isinstance(node, exp.EQ):
        col, values = node.this, [node.expression]
        if isinstance(values[0], exp.Column):
            col, values = values[0], [col]
    elif isinstance(node, exp.In):
        col, values = node.this, node.expressions
    else:
        return None
    if not (isinstance(col, exp.Column) and col.name.upper() in CIRCLE_COLUMNS):
        return None
    if not values:
        return None
    resolved: list[str] = []
    for v in values:
        if isinstance(v, exp.Literal) and v.is_string:
            resolved.append(str(v.this))
        elif isinstance(v, exp.Placeholder) and bind_params is not None:
            bkey = str(v.name).lstrip(":")
            if bkey not in bind_params:
                return None
            bval = bind_params[bkey]
            if isinstance(bval, (list, tuple)):
                resolved.extend(str(x) for x in bval)
            else:
                resolved.append(str(bval))
        else:
            return None
    return col.table.upper(), resolved


def _row_limit(select: exp.Select) -> int | None:
    """The most rows the query can return: FETCH FIRST n ROWS, or ROWNUM <= n that every row must meet."""
    fetch = select.args.get("limit")
    if isinstance(fetch, exp.Fetch):
        options = fetch.args.get("limit_options")
        if options is not None and options.args.get("percent"):
            return None  # a share of the table is not a row cap
        count = fetch.args.get("count")
        if count is None:
            return 1  # FETCH FIRST ROW ONLY
        return int(count.this) if count.is_int else None
    if isinstance(fetch, exp.Limit):
        return int(fetch.expression.this) if fetch.expression.is_int else None
    for cond in _where_parts(select):
        if (isinstance(cond, (exp.LTE, exp.LT)) and isinstance(cond.this, exp.Column)
                and cond.this.name.upper() == "ROWNUM" and cond.expression.is_int):
            n = int(cond.expression.this)
            return n if isinstance(cond, exp.LTE) else n - 1
    return None


class OracleSQLGuard:
    """Enterprise Oracle 19c SQL policy enforcer and AST validator."""

    TAUTOLOGY_PATTERN = re.compile(r"\b(1\s*=\s*1|'a'\s*=\s*'a'|0\s*=\s*0)\b", re.IGNORECASE)
    COMMENT_PATTERN = re.compile(r"(--|/\*|\*/)")

    @classmethod
    def validate_query(
        cls,
        sql: str,
        user: UserContext | None = None,
        max_rows: int | None = None,
        enforce_live_gate: bool = True,
        bind_params: dict[str, Any] | None = None,
        allowed_tables: set[str] | None = None,
    ) -> str:
        """Validate an Oracle SQL query against security policies and approved schema.

        Args:
            sql: Raw SQL query string.
            user: The calling user. Required: without one the circles can't be checked.
            max_rows: Optional row limit ceiling (e.g. 10 for 'top 10' query), never above limits.yaml sql.max_rows.
            enforce_live_gate: Kept for callers; the live gate is in src/adapters/oracle/read_only.py.

        Returns:
            str: Normalized Oracle SQL query string.

        Raises:
            SQLSecurityError: If query violates read-only, schema, limit, circle-filter or injection rules.
            UnauthorizedCircleError: If query attempts unauthorized circle access.
        """
        if not sql or not sql.strip():
            raise SQLSecurityError("Empty SQL query is prohibited.")

        clean_sql = sql.strip().rstrip(";")

        # 1. Multi-statement and Comment Injection Check
        if ";" in clean_sql:
            raise SQLSecurityError("Multiple SQL statements separated by semicolons are prohibited.")
        if cls.COMMENT_PATTERN.search(clean_sql):
            raise SQLSecurityError("SQL comments (-- or /* */) are prohibited in agent-generated queries.")
        if cls.TAUTOLOGY_PATTERN.search(clean_sql):
            raise SQLSecurityError("Tautological SQL injection patterns (e.g. 1=1) are prohibited.")

        # 2. Parse with SQLGlot (Oracle dialect)
        try:
            statements = sqlglot.parse(clean_sql, read="oracle")
        except Exception as pe:
            raise SQLSecurityError(f"Oracle SQL parse error: {pe}") from pe

        if not statements or len(statements) != 1:
            raise SQLSecurityError("Query must contain exactly one valid SQL statement.")

        ast = statements[0]

        # 3. Read-Only Verification: MUST be a plain single SELECT (no UNION/INTERSECT/EXCEPT)
        if not isinstance(ast, exp.Select):
            raise SQLSecurityError(
                f"Unauthorized SQL operation '{type(ast).__name__}'. Only read-only SELECT queries are permitted."
            )
        if list(ast.find_all(exp.Union, exp.Intersect, exp.Except)):
            raise SQLSecurityError("Set operations (UNION, INTERSECT, EXCEPT) are prohibited.")
        if ast.args.get("locks"):
            raise SQLSecurityError("SELECT ... FOR UPDATE is prohibited: it locks rows.")
        if ast.args.get("into"):
            raise SQLSecurityError("SELECT ... INTO is prohibited: only plain read-only SELECT queries are permitted.")

        # 4. Functions: standard Oracle functions only, no package calls (DBMS_LOCK.SLEEP, UTL_HTTP.REQUEST)
        for node in ast.find_all(exp.Dot, exp.Anonymous):
            if isinstance(node, exp.Dot) or node.name.upper() not in PLAIN_FUNCTIONS:
                raise SQLSecurityError(
                    f"Calling the function '{node.sql(dialect='oracle')}' is prohibited. "
                    "Only standard Oracle functions are permitted."
                )

        # 5. Table Allowlist Verification (a database link, table@link, is not on the list either)
        effective_allow = (
            {t.upper() for t in allowed_tables} & set(APPROVED_SCHEMA.keys())
            if allowed_tables is not None
            else APPROVED_SCHEMA.keys()
        )
        referenced_tables = set()
        for tbl in ast.find_all(exp.Table):
            # with its schema when it has one: SYS.CELL4G_DATA is not the approved CELL4G_DATA
            tbl_name = ".".join(p for p in (tbl.catalog, tbl.db, tbl.name) if p).strip('"').upper()
            if tbl_name not in APPROVED_SCHEMA:
                raise SQLSecurityError(
                    f"Access denied: Table or view '{tbl_name}' is not in the approved NETIQ schema."
                )
            if tbl_name not in effective_allow:
                raise SQLSecurityError(
                    f"Access denied: Table or view '{tbl_name}' is outside the selected schema context {sorted(effective_allow)}."
                )
            referenced_tables.add(tbl_name)

        if not referenced_tables:
            raise SQLSecurityError("Query does not reference any approved schema tables.")

        # Reject SELECT * and table.* while permitting COUNT(*)
        for star in ast.find_all(exp.Star):
            if not isinstance(star.parent, exp.Count):
                raise SQLSecurityError("SELECT * / table.* is prohibited; list required physical columns explicitly.")

        # 6. Alias-Aware Column Allowlist Verification
        for select in ast.find_all(exp.Select):
            alias_to_table: dict[str, str] = {}
            select_tables: list[str] = []
            from_ = select.args.get("from_")
            sources = ([from_.this] if from_ else []) + [j.this for j in select.args.get("joins") or []]
            for src in sources:
                if isinstance(src, exp.Table):
                    t_name = ".".join(p for p in (src.catalog, src.db, src.name) if p).strip('"').upper()
                    select_tables.append(t_name)
                    alias_to_table[src.alias_or_name.strip('"').upper()] = t_name
                    alias_to_table[t_name] = t_name

            select_aliases = {
                expr.alias.strip('"').upper()
                for expr in select.expressions
                if isinstance(expr, exp.Alias) and expr.alias
            }

            # Validate columns belonging directly to this SELECT (not nested subqueries checked in their own iteration)
            for col in select.find_all(exp.Column):
                if col.find_ancestor(exp.Select) is not select:
                    continue
                col_name = col.name.strip('"').upper()
                if col_name == "*" or col_name in PSEUDO_COLUMNS:
                    continue
                tbl_qual = col.table.strip('"').upper() if col.table else ""
                if tbl_qual:
                    target_table = alias_to_table.get(tbl_qual)
                    if not target_table:
                        # Check enclosing SELECTs for correlated subquery references
                        parent_sel = select.parent_select
                        while parent_sel is not None and not target_table:
                            p_from = parent_sel.args.get("from_")
                            p_sources = ([p_from.this] if p_from else []) + [
                                j.this for j in parent_sel.args.get("joins") or []
                            ]
                            for p_src in p_sources:
                                if isinstance(p_src, exp.Table):
                                    p_tbl = ".".join(
                                        p for p in (p_src.catalog, p_src.db, p_src.name) if p
                                    ).strip('"').upper()
                                    if p_src.alias_or_name.strip('"').upper() == tbl_qual or p_tbl == tbl_qual:
                                        target_table = p_tbl
                                        break
                            parent_sel = parent_sel.parent_select
                    if not target_table:
                        raise SQLSecurityError(
                            f"Access denied: Unknown table alias '{tbl_qual}' for column '{col_name}'."
                        )
                    if col_name not in APPROVED_SCHEMA[target_table]:
                        raise SQLSecurityError(
                            f"Access denied: Column '{col_name}' does not exist in approved schema for table '{target_table}'."
                        )
                else:
                    # Allow legitimate SELECT aliases in ORDER BY / GROUP BY
                    if col_name in select_aliases and col.find_ancestor(exp.Order, exp.Group) is not None:
                        continue
                    matching = [t for t in select_tables if col_name in APPROVED_SCHEMA[t]]
                    if not matching:
                        raise SQLSecurityError(
                            f"Access denied: Column '{col_name}' does not exist in approved schema for tables {set(select_tables)}."
                        )
                    if len(matching) > 1:
                        raise SQLSecurityError(
                            f"Ambiguous unqualified column '{col_name}' across tables {matching}; qualify with table alias."
                        )

        # 7. Row limit, read from the query itself: FETCH FIRST n ROWS ONLY or ROWNUM <= n
        cap = load_limits_config()["sql"]["max_rows"]
        if max_rows is not None:
            cap = min(cap, max_rows)
        limit = _row_limit(ast)
        if limit is None:
            raise SQLSecurityError(
                "Query missing mandatory row limit. Must include 'FETCH FIRST <n> ROWS ONLY' or 'ROWNUM <= <n>'."
            )
        if limit > cap:
            raise SQLSecurityError(f"Requested row limit {limit} exceeds permitted limit of {cap}.")

        # 8. Circle filter: a user who sees only some circles filters every table on them
        if user is None:
            raise SQLSecurityError("Query has no user, so its circles can't be checked.")
        if not user.is_admin and "*" not in user.permitted_circles:
            # Names and codes are read with NETIQ's own list: Mumbai is MU, not Maharashtra (MH).
            permitted = {normalize_circle(c) for c in user.permitted_circles}
            for node in ast.find_all(exp.EQ, exp.In):
                parsed = _circle_filter(node, bind_params=bind_params)
                for circle in (parsed or ("", []))[1]:
                    if normalize_circle(circle) not in permitted:
                        raise UnauthorizedCircleError(
                            f"Access denied: Query targets unauthorized circle '{circle}'. Permitted: {sorted(permitted)}"
                        )
            # Every SELECT filters the tables it reads itself, subqueries too: a filter on the outer
            # query doesn't limit what `(SELECT MAX(x) FROM t)` reads.
            for select in ast.find_all(exp.Select):
                filtered = {
                    f[0]
                    for f in (_circle_filter(part, bind_params=bind_params) for part in _where_parts(select))
                    if f
                }
                from_ = select.args.get("from_")
                sources = ([from_.this] if from_ else []) + [j.this for j in select.args.get("joins") or []]
                for src in sources:
                    if not isinstance(src, exp.Table):
                        continue
                    t_name = ".".join(p for p in (src.catalog, src.db, src.name) if p).strip('"').upper()
                    if CIRCLE_STRATEGIES.get(t_name) == "REFERENCE_PUBLIC":
                        continue
                    name = src.alias_or_name.upper()
                    if not (name in filtered or (len(sources) == 1 and "" in filtered)):
                        raise SQLSecurityError(
                            f"Query must have a circle filter on your circles ({', '.join(sorted(permitted))}) "
                            f"for '{name or 'each table'}', for example WHERE circle = '{sorted(permitted)[0]}'."
                        )

        return ast.sql(dialect="oracle")

    @classmethod
    def enforce_circle_scope(
        cls,
        sql: str,
        user: UserContext,
        bind_params: dict[str, Any] | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """Safely wrap WHERE and inject server-owned circle predicates on every sensitive table."""
        binds = dict(bind_params or {})
        if user.is_admin or "*" in user.permitted_circles or not user.permitted_circles:
            return sql, binds

        permitted = sorted({normalize_circle(c) for c in user.permitted_circles})
        ast = sqlglot.parse_one(sql.strip().rstrip(";"), read="oracle")
        if not isinstance(ast, exp.Select):
            raise SQLSecurityError("Cannot inject circle scope into non-SELECT statement.")

        placeholders = []
        for idx, code in enumerate(permitted):
            bname = f"auth_circle_{idx + 1}"
            binds[bname] = code
            placeholders.append(exp.Placeholder(this=bname))

        for select in ast.find_all(exp.Select):
            existing_filtered = {
                f[0]
                for f in (_circle_filter(part, bind_params=binds) for part in _where_parts(select))
                if f
            }
            from_ = select.args.get("from_")
            sources = ([from_.this] if from_ else []) + [j.this for j in select.args.get("joins") or []]
            added_preds: list[exp.Expression] = []
            for src in sources:
                if not isinstance(src, exp.Table):
                    continue
                t_name = ".".join(p for p in (src.catalog, src.db, src.name) if p).strip('"').upper()
                strategy = CIRCLE_STRATEGIES.get(t_name, "CIRCLE")
                if strategy == "REFERENCE_PUBLIC":
                    continue
                if strategy not in ("CIRCLE", "CIRCLE_ID"):
                    raise SQLSecurityError(f"Object '{t_name}' lacks a safe server-side circle scope strategy.")
                alias = src.alias_or_name.upper()
                if alias in existing_filtered or (len(sources) == 1 and "" in existing_filtered):
                    continue
                col_expr = exp.column(strategy, table=src.alias_or_name if src.alias_or_name else None)
                if len(placeholders) == 1:
                    added_preds.append(exp.EQ(this=col_expr, expression=placeholders[0]))
                else:
                    added_preds.append(exp.In(this=col_expr, expressions=list(placeholders)))

            if added_preds:
                combined_added = added_preds[0]
                for p in added_preds[1:]:
                    combined_added = exp.And(this=combined_added, expression=p)
                where = select.args.get("where")
                if where is not None and where.this is not None:
                    wrapped = exp.Paren(this=where.this)
                    select.set("where", exp.Where(this=exp.And(this=wrapped, expression=combined_added)))
                else:
                    select.set("where", exp.Where(this=combined_added))

        # Keep only the circle binds the SQL uses: when the query already names the circle nothing is added, and
        # Oracle refuses a bind the SQL doesn't use (python-oracledb DPY-4008).
        used = {p.name for p in ast.find_all(exp.Placeholder)}
        return ast.sql(dialect="oracle"), {k: v for k, v in binds.items() if not k.startswith("auth_circle_") or k in used}
