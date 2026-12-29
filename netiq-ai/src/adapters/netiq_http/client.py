"""Asynchronous HTTP client for approved NETIQ Java APIs with MOCK and LIVE support.

Architecture Role:
------------------
This client is the single gateway through which report data requests leave the Python
application. It abstracts away the difference between local offline MOCK development
and live integration with the NETIQ Java Spring Boot backend.

Key Guarantees:
---------------
1. Dual-Mode Operation:
   - MOCK Mode: Reads version-controlled synthetic test fixtures from `data/fixtures/`
     without making any external network requests.
   - LIVE Mode: Gated strictly behind contract verification and production eligibility.
2. Perimeter Enforcement: Every call validates HTTP method and exact path against
   the `AllowlistPolicy` before transmission.
3. Multi-Tenant Circle Isolation: Validates that the requested circle matches the
   user's authorized circle list via `CircleAccessPolicy`.
4. Production-Ready Resilience: Includes reusable connection pooling (`httpx.AsyncClient`),
   configurable timeouts, bounded idempotent retries, payload byte limits (5 MB default),
   and correlation tracking (`X-Correlation-ID`).
5. Provenance Integrity: Never silently substitutes MOCK data when a LIVE call fails.
"""

import asyncio
import json
import logging
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote
import uuid
from zipfile import BadZipFile
import httpx

from src.adapters.netiq_http.allowed_api import (
    AllowlistPolicy,
    SecurityViolationError,
    UnverifiedContractError,
    default_allowlist_policy,
)
from src.adapters.netiq_http.response_adapters import (
    BaseResponseAdapter,
    MalformedResponseError,
    ResponseAdapterRegistry,
    india_time,
)
from src.observability.correlation import request_id
from src.schemas.errors import ErrorCode, StandardError
from src.schemas.intent import CANONICAL_GEOGRAPHIC_CIRCLES
from src.schemas.metadata import ReportDefinition
from src.schemas.reports import ReportMode, ReportPage, ReportQuery
from src.security.authentication import AuthManager
from src.security.circle_access import CircleAccessPolicy, UnauthorizedCircleError
from src.settings.env import ApiMode, settings
from src.settings.loader import load_limits_config, load_report_definition
from src.tools.export.excel import xlsx_from_csv_zip

log = logging.getLogger(__name__)  # -> logs/tools.log

LEDGER_PATH = "/api/deleted-reports"  # NETIQ's Decommission Ledger: what was deleted from the network

# A date no record has, for each way a date is asked: NETIQ must answer it with no rows
_NO_SUCH_DATE = {"EQUALS": {"value": "1900-01-01"}, "AFTER": {"value": "2100-01-01"}, "BEFORE": {"value": "1900-01-01"},
                 "BETWEEN": {"fromDate": "1900-01-01", "toDate": "1900-01-02"}}


def _on_date(day: str, cond: dict[str, Any], slack: int = 0) -> bool:
    """A record's day (yyyy-mm-dd) meets the date condition, give or take `slack` days."""
    def moved(value: str, days: int) -> str:
        return (date.fromisoformat(value) + timedelta(days=days)).isoformat()
    op, value = cond["operator"], cond.get("value")
    if op == "AFTER":
        return day >= moved(value, -slack)
    if op == "BEFORE":
        return day < moved(value, slack)
    first, last = (cond["fromDate"], cond["toDate"]) if op == "BETWEEN" else (value, value)
    return moved(first, -slack) <= day <= moved(last, slack)


def _mock_matches(row: dict[str, Any], cond: dict[str, Any]) -> bool:
    """One column condition on one fixture row, the way NETIQ's buildRobustPredicate applies it: EQUALS letter for
    letter (numbers as numbers, a date for its whole day), CONTAINS in any case, GREATER/LESS_THAN as numbers, AFTER
    from the start of that day, BEFORE that day, BETWEEN both days included, IS_EMPTY also for "NA", "N/A", "null", "-"."""
    if cond["key"] == "search":
        return any(str(cond["value"]).lower() in str(v).lower() for v in row.values())
    have, want, op = row.get(cond.get("field") or cond["key"]), cond.get("value"), cond["operator"]
    if op in ("IS_EMPTY", "IS_NOT_EMPTY"):
        empty = have is None or str(have).strip().lower() in ("", "na", "n/a", "null", "-")
        return empty == (op == "IS_EMPTY")
    if have is None:
        return False
    if op in ("AFTER", "BEFORE", "BETWEEN") or (op == "EQUALS" and cond.get("date")):
        return _on_date(str(india_time(have))[:10], cond)
    try:
        a, b = float(have), float(want)
    except (TypeError, ValueError):
        a, b = str(have), str(want)
    return {"EQUALS": lambda: a == b, "NOT_EQUALS": lambda: a != b,
            "CONTAINS": lambda: str(want).lower() in str(have).lower(),
            "GREATER_THAN": lambda: a > b, "LESS_THAN": lambda: a < b}[op]()


def _mock_column_filter(raw_json: dict[str, Any], conditions: list[dict[str, Any]]) -> dict[str, Any]:
    """MOCK: the fixture rows that meet every condition, with their count as the total, as NETIQ would send it."""
    rows = [r for r in raw_json["data"] if all(_mock_matches(r, c) for c in conditions)]
    return {**raw_json, "data": rows,
            "pagination": {**(raw_json.get("pagination") or {}), "totalRecords": len(rows), "hasNext": False}}


def report_request_body(query: ReportQuery, api_meta: dict[str, Any], circle: str | None) -> dict[str, Any]:
    """The JSON body of a POST report call, as the Java report APIs read it (checked on the local NETIQ).

    The running NETIQ filters by `filters.circle` only (a top-level circle alone is ignored); like the NETIQ screen we
    send both, and only the checked `circle`. Vendor/technology/subCategory are read from `filters`. A null `columns`
    or `filters` gives a bare HTTP 500, and a null overrides Java's own defaults, so unset values are left out.
    Java `columns` are column filters ({key, operator, value}), not column names: the question's column conditions.
    An ID in the question (key "search") goes to NETIQ's own search box, `filters.search`.
    Txn (MW and UBR): NETIQ's Type switch (ALL / MW / UBR) is `filters.subCategory`; most Txn reports ignore
    `technology`, so one type asked is sent as subCategory too, and both types are ALL (nothing sent).
    """
    filters = {k: v[0] if isinstance(v, list) and len(v) == 1 else v
               for k, v in query.filters.items() if v is not None and k != "circle"}
    tech = filters.get("technology")
    kinds = {p.strip().upper() for t in (tech if isinstance(tech, list) else [tech]) if isinstance(t, str)
             for p in t.split("/")}
    if kinds and kinds <= {"MW", "UBR"}:
        if len(kinds) == 1:
            filters["subCategory"] = kinds.pop()
        else:  # NETIQ would read the list as the one text "[MW, UBR]" and find nothing
            del filters["technology"]
    if circle:
        filters["circle"] = circle
    filters.update({"search": c["value"] for c in query.column_filters if c["key"] == "search"})
    body = {
        "page": query.page,
        "size": query.size,
        "filters": filters,
        "columns": [{k: c[k] for k in ("key", "operator", "value", "fromDate", "toDate") if c.get(k) is not None}
                    for c in query.column_filters if c["key"] != "search"],
        **{k: v for k, v in (("circle", circle), ("sortBy", query.sort_by),
                             ("sortDirection", query.sort_direction)) if v is not None},
    }
    if api_meta.get("vendor_column") and filters.get("vendor"):
        body["columns"].append({"key": "vendor", "operator": "EQUALS", "value": filters.pop("vendor")})
    if api_meta.get("technology_column") and filters.get("technology"):
        body["columns"].append({"key": api_meta["technology_column"], "operator": "CONTAINS", "value": filters.pop("technology")})
    if api_meta.get("path") == LEDGER_PATH:  # it skips a condition without a value ("is empty", "between") and sends every record
        body["columns"] = [{**c, "value": c.get("value") or c.get("fromDate") or "-"} for c in body["columns"]]
    if api_meta.get("node_type"):  # node-report serves 6 reports; NETIQ picks the node type from this field
        body["nodeType"] = api_meta["node_type"]
    return body


def report_path(query: ReportQuery, api_meta: dict[str, Any]) -> str:
    """The API path; a look-up by ID (`api.id_param` in: path) gets the asked ID in place of {name}.

    The ID is URL-encoded, so a "/" or ".." in it can't change the path: the allowlist then refuses it.
    """
    path, idp = api_meta.get("path", ""), api_meta.get("id_param")
    if idp and idp.get("in") == "path":
        path = path.replace("{" + idp["name"] + "}", quote(lookup_id(query, idp), safe=""))
    return path


def lookup_id(query: ReportQuery, idp: dict[str, str]) -> str:
    """The one ID a look-up report needs, from the question's site/node/link IDs."""
    ids = query.filters.get(idp["filter"]) or []
    ids = [ids] if isinstance(ids, str) else ids
    if len(ids) != 1:
        raise ValueError(f"This report looks up exactly one {idp['filter'][:-1].replace('_', ' ')}; got {len(ids)}.")
    return str(ids[0])


def report_request(query: ReportQuery, api_meta: dict[str, Any], circle: str | None) -> tuple[dict | None, Any]:
    """(query parameters, JSON body) of one report call; exactly one of them is set.

    GET: the filters become query parameters, renamed where the API names them its own way (`api.param_names`, e.g.
    circle -> circles, technology -> tech). POST: the usual report body, or `api.body_style` "circle_list" (a list of
    circles; NETIQ answers [] with nothing, so all circles = every circle code) or "stitching" (the stitching filter).
    """
    body = report_request_body(query, api_meta, circle)
    if api_meta.get("method", "POST").upper() == "GET":
        names, idp = api_meta.get("param_names") or {}, api_meta.get("id_param") or {}
        params = {names.get(k, k): v for k, v in body["filters"].items() if k != idp.get("filter")}
        if idp.get("in") == "query":
            params[idp["name"]] = lookup_id(query, idp)
        fixed = (api_meta.get("body_extra") or {}).get("filters") or {}  # a parameter NETIQ insists on
        return {**fixed, **params, "page": query.page, "size": query.size}, None
    style = api_meta.get("body_style")
    if style == "circle_list":
        return None, [circle] if circle else sorted(CANONICAL_GEOGRAPHIC_CIRCLES)
    if style == "stitching":
        # NETIQ's StitchingFilterRequest: its own status filter ("unstitched sites"), plane, technology 2G/4G/5G and one
        # site (siteSearch), its own lists (drillType) and column filters; anything not set keeps NETIQ's default (ALL)
        f = {k: v[0] if isinstance(v, list) and len(v) == 1 else v for k, v in query.filters.items()}
        extra = {"stitchingStatus": f.get("stitchingStatus"), "planeType": f.get("planeType"),
                 "minConfidenceScore": f.get("minConfidenceScore"), "maxConfidenceScore": f.get("maxConfidenceScore"),
                 "drillType": f.get("drillType"), "columns": body["columns"] or None,
                 "technology": f.get("technology") if f.get("technology") in ("2G", "4G", "5G") else None,
                 "siteSearch": f.get("site_ids") if isinstance(f.get("site_ids"), str) else None}
        return None, {"circles": [circle] if circle else [], "page": query.page, "size": query.size,
                      **{k: v for k, v in extra.items() if v not in (None, "")}}
    extra = api_meta.get("body_extra") or {}  # e.g. the Network Health tile (auditSubCategory), a dashboard tile (filters)
    fixed = {k: v for k, v in (extra.get("filters") or {}).items() if v != "ALL" or k not in body["filters"]}  # "ALL": a default only
    names = api_meta.get("param_names") or {}  # the AI duplicates list calls the technology "tech"
    return None, {**body, **extra, "filters": {**{names.get(k, k): v for k, v in body["filters"].items()}, **fixed}}


def ledger_export_body(query: ReportQuery, report: dict[str, Any], circle: str | None) -> dict[str, Any]:
    """The body of the ledger's own export. It takes no column conditions: a "contains" goes into its filters, a date into
    its date range (the update date only). It would drop any other condition without saying so, so then there is no file."""
    api = report["api"]
    body = report_request(query, api, circle)[1]
    filters, updated = body["filters"], list(api["date_filters"].values())[-1]
    for c in body["columns"]:
        key, op, value = c["key"], c["operator"], c["value"]
        if key == updated and op in ("AFTER", "BEFORE", "EQUALS", "BETWEEN"):
            if op != "BEFORE":
                filters["fromDate"] = value
            if op != "AFTER":  # "before the 23rd" ends on the 22nd
                filters["toDate"] = str(date.fromisoformat(value) - timedelta(days=1)) if op == "BEFORE" else c.get("toDate") or value
        elif op == "CONTAINS" and key not in api["date_filters"].values():
            filters[key] = value
        else:
            raise NetIQClientError(f"NETIQ's ledger file can't be narrowed by '{key}' {op}.")
    return {"format": "csv", "exportAll": True, "filters": filters, **({"circle": circle} if circle else {}),
            "columns": [{"key": c["dto_accessor"], "label": c["ui_header"]} for c in report["columns"]
                        if c.get("on_screen") is not False]}


class NetIQClientError(Exception):
    """Base exception for all NetIQ HTTP client failures."""
    pass


class BackendUnavailableError(NetIQClientError):
    """Raised when backend gateway cannot be reached or returns HTTP 5xx."""
    pass


class BackendTimeoutError(NetIQClientError):
    """Raised when a request times out during connect or socket read."""
    pass


class LookupNeedsAllCirclesError(NetIQClientError):
    """A look-up by ID (`api.id_param`) sends no circle, so NETIQ answers for a record in any circle: only a user who
    may see every circle ("*") gets it."""


def _sees_every_circle(circles: list[str] | None) -> bool:
    return circles is not None and "*" in {c.strip() for c in circles}


def _live_checked(api_meta: dict) -> bool:
    """The live check passed this report: NETIQ applies the circle and sends the columns we expect."""
    return api_meta.get("verification_status") == "VERIFIED" and bool(api_meta.get("production_eligible", False))


class NeedsRecheckError(NetIQClientError):
    """A report switched on while NETIQ had nothing in any circle (verify_live_apis `checked_empty`) now sends records.
    They were never checked (does NETIQ apply the circle? are the columns right?), so they are not shown."""


class DateNotAppliedError(NetIQClientError):
    """NETIQ sent records of other dates than the one asked: it skips a column it doesn't filter by, without saying so."""


class SearchNotAppliedError(NetIQClientError):
    """NETIQ's search box or ID column does nothing on this report: it sent records for an ID no record has."""


class ColumnNotAppliedError(NetIQClientError):
    """NETIQ can't filter this report by the column asked: it sent records for a value no record has."""


class CircleRequiredError(NetIQClientError):
    """The user may see several circles (not all) and no circle was chosen, so NETIQ is not called.

    NETIQ's report APIs need no login and answer a call without a circle with EVERY circle, so the user must
    name one. Users with one circle get it automatically; users with all circles ("*") may ask for PAN India.
    """


class NetIQHttpClient:
    """Enterprise client for NETIQ telecom inventory integration."""

    def __init__(
        self,
        base_url: str | None = None,
        mode: ApiMode | None = None,
        allowlist_policy: AllowlistPolicy | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        read_timeout: float | None = None,
    ) -> None:
        """Initialize the NetIQ HTTP client.
        
        Args:
            base_url: Base URL for NETIQ Spring Boot backend (e.g. 'http://localhost:8080').
            mode: ApiMode.MOCK or ApiMode.LIVE (defaults to settings.netiq_api_mode).
            allowlist_policy: Policy enforcing endpoint whitelisting.
            transport: Optional custom transport (e.g., `httpx.MockTransport` for testing).
            read_timeout: Seconds to wait for one reply (defaults to the limit in configs/limits.yaml).
        """
        self.base_url = (base_url or settings.netiq_api_base_url).rstrip("/")
        self.mode = mode or settings.netiq_api_mode
        self._proved: set[tuple[str, str, str]] = set()  # (report, column, operator) NETIQ was seen to apply
        self.allowlist_policy = allowlist_policy or default_allowlist_policy
        self._limits = load_limits_config()

        # Load HTTP operational limits
        http_cfg = self._limits.get("http", {})
        self.connect_timeout = float(http_cfg.get("connect_timeout_seconds", 5.0))
        self.read_timeout = read_timeout or float(http_cfg.get("read_timeout_seconds", 15.0))
        self.max_retries = int(http_cfg.get("max_retries", 2))
        self.max_response_bytes = int(http_cfg.get("max_response_bytes", 5242880))  # 5 MB
        self.export_limits = dict(self._limits["export"])

        # Reusable async HTTP client with connection pool
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(self.read_timeout, connect=self.connect_timeout),
            transport=transport,
            limits=httpx.Limits(max_keepalive_connections=20, max_connections=50),
        )

    async def close(self) -> None:
        """Close client sessions and connection pool."""
        await self._client.aclose()

    async def __aenter__(self) -> "NetIQHttpClient":
        """Async context manager entry."""
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Async context manager exit."""
        await self.close()

    def _resolve_fixture_path(self, report_code: str, report_id: str) -> Path:
        """Locate appropriate synthetic test fixture on disk for MOCK mode.
        
        Maps report codes and IDs to representative fixtures under `data/fixtures/`.
        """
        clean_code = (report_code or "").lower().replace("-", "_")
        clean_id = (report_id or "").lower()

        candidate_map = {
            "4g": "ran_cell_4g.json",
            "5g": "ran_cell_5g.json",
            "node_report": "ran_node_inventory.json",
            "ran_node_inventory": "ran_node_inventory.json",
            "mw_node": "mw_node_inventory.json",
            "mw_duplicate_node": "mw_duplicate_nodes.json",
            "ftth_node": "ftth_node_inventory.json",
            "wireline_node": "wireline_node_inventory.json",
            "missing_remarks": "audit_missing_remarks.json",
            "ai_daily_network_change_summary": "ai_daily_change_summary.json",
        }

        filename = candidate_map.get(clean_code) or candidate_map.get(clean_id)
        if filename:
            path = settings.fixtures_dir / filename
            if path.is_file():
                return path

        own = settings.fixtures_dir / f"{clean_id}.json"  # a report's own sample reply, e.g. ran_dashboard.json
        if own.is_file():
            return own

        # Default fallback fixture for unmapped mock reports
        fallback = settings.fixtures_dir / "sample_report_response.json"
        if fallback.is_file():
            return fallback
        return settings.fixtures_dir / "ran_node_inventory.json"

    async def execute_report_query(
        self,
        query: ReportQuery,
        user_permitted_circles: list[str] | None = None,
        correlation_id: str | None = None,
    ) -> ReportPage:
        """Execute a report query through MOCK fixtures or verified LIVE backend.
        
        Execution Pipeline:
        1. Load version-controlled report metadata definition from catalog.
        2. Validate multi-tenant circle boundaries against user's permitted circles.
        3. Evaluate requested endpoint against strict API allowlist.
        4. Mode Branch:
           - In MOCK mode: Load synthetic fixture and normalize via response adapter.
           - In LIVE mode: Enforce contract verification status. Transmit HTTP request,
             handle timeouts, validate payload size, and normalize response.
             
        Args:
            query: Normalized query parameters.
            user_permitted_circles: Circles authorized for the caller.
            correlation_id: Unique tracking ID for distributed logging.
            
        Returns:
            ReportPage: Canonical standardized response.
            
        Raises:
            UnauthorizedCircleError: If circle authorization fails.
            CircleRequiredError: If the user may see several circles and none was chosen.
            SecurityViolationError: If endpoint is unapproved or hazardous.
            UnverifiedContractError: If LIVE mode attempted on unverified contract.
            NetIQClientError: If network or backend failure occurs.
        """
        # One tools.log line per call (time, rows, or the error); the work itself is below.
        started = time.perf_counter()
        fields = {"report_id": query.report_id, "mode": self.mode.value, "circle": query.circle}
        try:
            page = await self._execute_report_query(query, user_permitted_circles, correlation_id)
            await self._check_dates(query, page, user_permitted_circles, correlation_id)
            await self._check_search(query, page, user_permitted_circles, correlation_id)
            await self._check_columns(query, page, user_permitted_circles, correlation_id)
        except Exception as exc:
            log.warning("netiq_api_call", extra={**fields, "status": "error", "error_type": type(exc).__name__,
                                                 "error": str(exc)[:300],
                                                 "latency_ms": round((time.perf_counter() - started) * 1000)})
            raise
        log.info("netiq_api_call", extra={**fields, "status": "ok", "rows": len(page.data),
                                          "latency_ms": round((time.perf_counter() - started) * 1000)})
        return page

    async def _check_dates(self, query: ReportQuery, page: ReportPage, user_permitted_circles: list[str] | None,
                           correlation_id: str | None) -> None:
        """Raise DateNotAppliedError unless NETIQ really applied each date of the query, so no total counts other dates.

        The rows must be of the date (a day of slack: a NETIQ server may count a day in UTC). When there are more
        records than rows, the same question for a date no record has must give nothing; asked once per report and
        column. The live check's own proof (`api.column_filter`) needs neither.
        """
        definition = load_report_definition(query.report_id)
        api = definition.get("api") or {}
        dates = [c for c in query.column_filters if c.get("date") and c["operator"] in _NO_SUCH_DATE]
        if self.mode != ApiMode.LIVE or not page.data or not dates or api.get("column_filter") is True:
            return
        aliases = (definition.get("response_mapping") or {}).get("field_aliases") or {}
        for cond in dates:
            proof = (query.report_id, cond["key"], cond["operator"])
            days = [str(row.get(aliases.get(cond["field"], cond["field"])) or "")[:10] for row in page.data]
            # A report whose filter also matches the node's date rightly shows cells of other dates
            if not api.get("date_filter_note") and any(d and not _on_date(d, cond, slack=1) for d in days):
                raise DateNotAppliedError(f"NETIQ sent other dates for '{query.report_id}' {cond['key']}")
            total = page.pagination.totalRecords
            if proof in self._proved or (total is not None and total <= len(days)
                                               and all(d and _on_date(d, cond) for d in days)):
                continue
            none = await self._execute_report_query(
                query.model_copy(update={"page": 0, "size": 1, "column_filters": [{**cond, **_NO_SUCH_DATE[cond["operator"]]}]}),
                user_permitted_circles, correlation_id)
            if none.data:
                raise DateNotAppliedError(f"NETIQ ignores {cond['key']} on '{query.report_id}'")
            self._proved.add(proof)

    async def _check_search(self, query: ReportQuery, page: ReportPage, user_permitted_circles: list[str] | None,
                            correlation_id: str | None) -> None:
        """Raise SearchNotAppliedError unless NETIQ looks the ID up on this report (its search box, or the ID column):
        an ID no record has must find nothing. Asked once per report; some reports take the search and ignore it."""
        search = [c for c in query.column_filters if c.get("id")]
        if self.mode != ApiMode.LIVE or not page.data or not search:
            return
        proof = (query.report_id, search[0]["key"], "CONTAINS")
        if proof in self._proved:
            return
        none = await self._execute_report_query(
            query.model_copy(update={"page": 0, "size": 1, "column_filters": [{**search[0], "value": "zz-no-such-id-zz"}]}),
            user_permitted_circles, correlation_id)
        if none.data:
            raise SearchNotAppliedError(f"NETIQ ignores the search on '{query.report_id}'")
        self._proved.add(proof)

    async def _check_columns(self, query: ReportQuery, page: ReportPage, user_permitted_circles: list[str] | None,
                             correlation_id: str | None) -> None:
        """Raise ColumnNotAppliedError unless NETIQ filters by each column condition marked `prove` (one the live check
        hasn't proven): a value no record has must find nothing. Asked once per report and column."""
        for cond in query.column_filters:
            proof = (query.report_id, cond["key"], "VALUE")
            if self.mode != ApiMode.LIVE or not page.data or not cond.get("prove") or proof in self._proved:
                continue
            try:
                none = await self._execute_report_query(query.model_copy(update={"page": 0, "size": 1, "column_filters": [
                    {**{k: v for k, v in cond.items() if k not in ("fromDate", "toDate")}, "operator": "EQUALS", "value": "1900-01-01"}]}),
                    user_permitted_circles, correlation_id)
            except NetIQClientError as exc:
                raise ColumnNotAppliedError(f"NETIQ fails on {cond['key']} of '{query.report_id}'") from exc
            if none.data:
                raise ColumnNotAppliedError(f"NETIQ ignores {cond['key']} on '{query.report_id}'")
            self._proved.add(proof)

    async def _execute_report_query(
        self,
        query: ReportQuery,
        user_permitted_circles: list[str] | None,
        correlation_id: str | None,
    ) -> ReportPage:
        # The request ID of the question goes to the Java API, so both sides log the same ID.
        corr_id = correlation_id or request_id() or str(uuid.uuid4())

        # Step 1: Load report metadata definition
        report_meta = load_report_definition(query.report_id)
        report_id = report_meta.get("id", query.report_id)
        domain = report_meta.get("domain", "RAN")
        rep_code = report_meta.get("report_code", query.report_id)

        api_meta = report_meta.get("api")
        if not api_meta:
            raise NetIQClientError(
                f"Report '{report_id}' does not have an approved API mapping established in source metadata."
            )

        method = api_meta.get("method", "POST").upper()
        path = report_path(query, api_meta)
        contract_status = api_meta.get("verification_status", "UNVERIFIED")

        # Step 2: Multi-tenant circle authorization validation
        effective_circle = self._checked_circle(report_id, query, user_permitted_circles)
        if api_meta.get("id_param") and user_permitted_circles is not None and \
                "*" not in {c.strip() for c in user_permitted_circles}:
            raise LookupNeedsAllCirclesError(f"'{report_id}' looks up by ID in any circle; the user may not see all.")

        # Step 3: Perimeter security evaluation against allowlist
        self.allowlist_policy.evaluate(method=method, path=path, mode=self.mode.value)

        # Step 4A: MOCK Execution Branch
        if self.mode == ApiMode.MOCK:
            fixture_path = self._resolve_fixture_path(rep_code, report_id)
            if not fixture_path.is_file():
                raise NetIQClientError(f"Fixture file missing for MOCK execution: {fixture_path}")

            try:
                with open(fixture_path, "r", encoding="utf-8") as f:
                    raw_json = json.load(f)
            except Exception as e:
                raise MalformedResponseError(f"Failed to read synthetic fixture at {fixture_path}: {e}") from e
            if query.column_filters and isinstance(raw_json.get("data"), list):
                raw_json = _mock_column_filter(raw_json, query.column_filters)

            # Pass through the exact same response normalization adapter as LIVE
            adapter = ResponseAdapterRegistry.get_adapter(report_meta)
            normalized_page = adapter.adapt(
                raw_json=raw_json,
                report_id=report_id,
                domain=domain,
                endpoint=path,
                report_code=rep_code,
                mode=ReportMode.MOCK,
                circle=effective_circle,
                contract_status=contract_status,
                query_page=query.page,
                query_size=query.size,
            )
            return normalized_page

        # Step 4B: LIVE. Every read report is open to a user who may see every circle. A report the live check hasn't
        # passed may not apply the circle, so a user limited to some circles gets checked reports only.
        if not _live_checked(api_meta) and not _sees_every_circle(user_permitted_circles):
            raise UnverifiedContractError(
                f"Refusing to execute LIVE query on unverified contract: [{method} {path}]. "
                "Production LIVE execution requires confirmed backend contract verification."
            )

        headers = {
            "X-Correlation-ID": corr_id,
            "Accept": "application/json",
            "Content-Type": "application/json",
            **AuthManager.get_auth_headers(),
        }

        params, body = report_request(query, api_meta, effective_circle)

        # Bounded retry loop for idempotent requests
        last_error = None
        for attempt in range(self.max_retries + 1):
            try:
                if method == "POST":
                    resp = await self._client.post(path, json=body, headers=headers)
                elif method == "GET":
                    # GET reports read each filter as a query parameter; the circle is the checked one (see body)
                    resp = await self._client.get(path, params=params, headers=headers)
                else:
                    raise SecurityViolationError(f"Unsupported HTTP method: {method}")

                # Enforce response payload size limit to prevent memory exhaustion
                if len(resp.content) > self.max_response_bytes:
                    raise NetIQClientError(
                        f"Response payload exceeded max size limit of {self.max_response_bytes} bytes."
                    )

                if resp.status_code >= 500:
                    raise BackendUnavailableError(f"NETIQ backend returned HTTP {resp.status_code}: {resp.text}")
                elif resp.status_code >= 400:
                    raise NetIQClientError(f"NETIQ backend returned HTTP {resp.status_code}: {resp.text}")

                raw_json = resp.json()

                # Normalize response using adapter
                adapter = ResponseAdapterRegistry.get_adapter(report_meta)
                page = adapter.adapt(
                    raw_json=raw_json,
                    report_id=report_id,
                    domain=domain,
                    endpoint=path,
                    report_code=rep_code,
                    mode=ReportMode.LIVE,
                    circle=effective_circle,
                    contract_status=contract_status,
                    query_page=query.page,
                    query_size=query.size,
                )
                if api_meta.get("checked_empty") and not _sees_every_circle(user_permitted_circles) and any(
                        v for row in page.data for v in (row.values() if isinstance(row, dict) else [row])):
                    raise NeedsRecheckError(f"'{report_id}' was switched on with no records and now has some")
                return page

            except httpx.TimeoutException as te:
                last_error = BackendTimeoutError(f"Request timeout connecting to {path}: {te}")
            except httpx.RequestError as re:
                last_error = BackendUnavailableError(f"Network error communicating with NETIQ backend: {re}")

        raise last_error or BackendUnavailableError(f"Failed to execute LIVE request to {path}")

    @staticmethod
    def _checked_circle(report_id: str, query: ReportQuery, user_permitted_circles: list[str] | None) -> str | None:
        """The circle to send: the user's own if they have one, else the asked one if they may see it."""
        if user_permitted_circles is None:
            return query.circle
        effective_circle = CircleAccessPolicy.validate_circle_access(
            user_permitted_circles=user_permitted_circles,
            requested_circle=query.circle,
        )
        if effective_circle is None and "*" not in {c.strip() for c in user_permitted_circles}:
            raise CircleRequiredError(f"No circle chosen for '{report_id}'; the user may see several circles.")
        return effective_circle

    async def export_report_file(
        self,
        query: ReportQuery,
        user_permitted_circles: list[str] | None,
        correlation_id: str | None = None,
        total: int | None = None,
    ) -> bytes:
        """NETIQ's own Excel file with every record of a node report (POST /api/nodes/{reportType}/export) or of a
        Decommission Ledger list (a CSV in a ZIP, made into Excel here; `total`: the records the answer counted).

        Same report, checked circle and filters as the report call. LIVE only, one try (it is a long call), and only
        the direct download: never the export job, which writes a job and a file on NETIQ.
        """
        started = time.perf_counter()
        fields = {"report_id": query.report_id, "mode": self.mode.value, "circle": query.circle, "call": "export"}
        try:
            content = await self._export_report_file(query, user_permitted_circles, correlation_id, total)
        except Exception as exc:
            log.warning("netiq_api_call", extra={**fields, "status": "error", "error_type": type(exc).__name__,
                                                 "error": str(exc)[:300],
                                                 "latency_ms": round((time.perf_counter() - started) * 1000)})
            raise
        log.info("netiq_api_call", extra={**fields, "status": "ok", "bytes": len(content),
                                          "latency_ms": round((time.perf_counter() - started) * 1000)})
        return content

    async def _export_report_file(
        self,
        query: ReportQuery,
        user_permitted_circles: list[str] | None,
        correlation_id: str | None,
        total: int | None,
    ) -> bytes:
        report_meta = load_report_definition(query.report_id)
        report_id = report_meta.get("id", query.report_id)
        api_meta = report_meta.get("api") or {}
        path = api_meta.get("path", "")
        if self.mode != ApiMode.LIVE:
            raise NetIQClientError("NETIQ export is used in LIVE mode only.")
        ledger, max_bytes = path == LEDGER_PATH, self.export_limits["max_bytes"]
        if api_meta.get("method", "POST").upper() != "POST" or not (ledger or path.startswith("/api/nodes/reports/")):
            raise NetIQClientError(f"Report '{report_id}' has no NETIQ export (not a node report API).")
        if not _live_checked(api_meta) and not _sees_every_circle(user_permitted_circles):
            raise UnverifiedContractError(f"Refusing NETIQ export of unverified report '{report_id}'.")

        circle = self._checked_circle(report_id, query, user_permitted_circles)
        export_path = path.replace("/api/nodes/reports/", "/api/nodes/", 1) + "/export"
        self.allowlist_policy.evaluate(method="POST", path=export_path, mode=self.mode.value)

        headers = {"X-Correlation-ID": correlation_id or request_id() or str(uuid.uuid4()),
                   "Content-Type": "application/json", **AuthManager.get_auth_headers()}
        body = ledger_export_body(query, report_meta, circle) if ledger else {
            **report_request_body(query, api_meta, circle), "exportFormat": "XLSX"}
        try:
            # ponytail: whole file in memory, bounded by max_records/max_bytes; stream to disk if files grow
            resp = await self._client.post(export_path, json=body, headers=headers, timeout=httpx.Timeout(
                self.export_limits["read_timeout_seconds"], connect=self.connect_timeout))
        except httpx.TimeoutException as te:
            raise BackendTimeoutError(f"NETIQ export timed out: {te}") from te
        except httpx.RequestError as re:
            raise BackendUnavailableError(f"Network error during NETIQ export: {re}") from re
        if resp.status_code >= 400:
            raise NetIQClientError(f"NETIQ export returned HTTP {resp.status_code}: {resp.text[:300]}")
        if ledger:
            try:
                content, rows = await asyncio.to_thread(xlsx_from_csv_zip, resp.content, max_bytes)
            except (BadZipFile, ValueError) as err:
                raise MalformedResponseError(f"NETIQ's ledger export did not send a readable CSV file: {err}") from err
            if total is not None and rows != total:
                raise MalformedResponseError(f"NETIQ's ledger file has {rows} records, the answer {total}.")
            return content
        if "spreadsheetml" not in resp.headers.get("content-type", "") or not resp.content.startswith(b"PK"):
            raise MalformedResponseError(f"NETIQ export did not send an Excel file ({resp.headers.get('content-type')}).")
        if len(resp.content) > max_bytes:
            raise NetIQClientError(f"NETIQ export file is bigger than {max_bytes} bytes.")
        return resp.content
