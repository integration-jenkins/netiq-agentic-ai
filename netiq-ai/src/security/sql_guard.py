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


APPROVED_SCHEMA: dict[str, set[str]] = load_approved_schema(settings.config_dir / "sql_allowlist.yaml")
CIRCLE_COLUMN = "CIRCLE"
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


def _circle_filter(node: exp.Expression) -> tuple[str, list[str]] | None:
    """(table alias, circles) for `circle = 'X'` or `circle IN ('X', 'Y')`; None for anything else."""
    if isinstance(node, exp.EQ):
        col, values = node.this, [node.expression]
        if isinstance(values[0], exp.Column):
            col, values = values[0], [col]
    elif isinstance(node, exp.In):
        col, values = node.this, node.expressions
    else:
        return None
    if not (isinstance(col, exp.Column) and col.name.upper() == CIRCLE_COLUMN):
        return None
    if not values or not all(isinstance(v, exp.Literal) and v.is_string for v in values):
        return None
    return col.table.upper(), [v.this for v in values]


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

        # 3. Read-Only Verification: MUST be a SELECT expression
        if not isinstance(ast, exp.Select):
            raise SQLSecurityError(
                f"Unauthorized SQL operation '{type(ast).__name__}'. Only read-only SELECT queries are permitted."
            )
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
        referenced_tables = set()
        for tbl in ast.find_all(exp.Table):
            # with its schema when it has one: SYS.RAN_CELLS is not the approved RAN_CELLS
            tbl_name = ".".join(p for p in (tbl.catalog, tbl.db, tbl.name) if p).strip('"').upper()
            if tbl_name not in APPROVED_SCHEMA:
                raise SQLSecurityError(
                    f"Access denied: Table or view '{tbl_name}' is not in the approved NETIQ schema."
                )
            referenced_tables.add(tbl_name)

        if not referenced_tables:
            raise SQLSecurityError("Query does not reference any approved schema tables.")

        # 6. Column Allowlist Verification
        all_allowed_columns = set(PSEUDO_COLUMNS)
        for t in referenced_tables:
            all_allowed_columns.update(APPROVED_SCHEMA[t])

        for col in ast.find_all(exp.Column):
            col_name = col.name.strip('"').upper()
            if col_name != "*" and col_name not in all_allowed_columns:
                raise SQLSecurityError(
                    f"Access denied: Column '{col_name}' does not exist in approved schema for tables {referenced_tables}."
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
                for circle in (_circle_filter(node) or ("", []))[1]:
                    if normalize_circle(circle) not in permitted:
                        raise UnauthorizedCircleError(
                            f"Access denied: Query targets unauthorized circle '{circle}'. Permitted: {sorted(permitted)}"
                        )
            # Every SELECT filters the tables it reads itself, subqueries too: a filter on the outer
            # query doesn't limit what `(SELECT MAX(x) FROM t)` reads.
            for select in ast.find_all(exp.Select):
                filtered = {f[0] for f in map(_circle_filter, _where_parts(select)) if f}
                from_ = select.args.get("from_")
                sources = ([from_.this] if from_ else []) + [j.this for j in select.args.get("joins") or []]
                for src in sources:
                    name = src.alias_or_name.upper()
                    if isinstance(src, exp.Table) and not (name in filtered or (len(sources) == 1 and "" in filtered)):
                        raise SQLSecurityError(
                            f"Query must have a circle filter on your circles ({', '.join(sorted(permitted))}) "
                            f"for '{name or 'each table'}', for example WHERE circle = '{sorted(permitted)[0]}'."
                        )

        return ast.sql(dialect="oracle")
