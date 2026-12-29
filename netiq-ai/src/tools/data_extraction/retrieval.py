"""Deterministic report data retrieval service consuming standardized responses.

Architecture Role:
------------------
This service provides deterministic data extraction tools for AI agents and workflows.
Instead of allowing agents or LLMs to construct arbitrary HTTP queries or parse raw JSON,
they interact with this service.

Key Guarantees:
---------------
1. Consumes Normalized Models: Operates exclusively on typed `ReportPage` models.
2. Bounded Pagination: Enforces safety limits (`max_retrieval_pages`, `max_retrieval_records`)
   from `configs/limits.yaml` to prevent runaway memory usage.
3. Infinite Loop Prevention: Detects non-advancing page numbers and zero-record pages
   with `hasNext=True`, terminating safely.
4. Contradiction Rejection: Validates pagination math; rejects any backend response where
   `returnedRecords != len(data)` or negative counts are present.
5. Aggregate Optimization: Prefers backend total count calculations over downloading
   millions of records to count them.
"""

import asyncio
import copy
import logging
import re
import time
from collections.abc import AsyncIterator
from typing import Any
from src.adapters.netiq_http.client import BackendTimeoutError, BackendUnavailableError, NetIQHttpClient
from src.adapters.netiq_http.response_adapters import NetiqReportError
from src.schemas.errors import ErrorCode, StandardError
from src.schemas.reports import ReportPage, ReportPagination, ReportQuery, ReportStatus
from src.settings.loader import load_limits_config, load_report_definition

log = logging.getLogger(__name__)


# NETIQ gave no answer for one circle: the other circles can still be shown. A refused circle or a filter NETIQ didn't
# apply is never skipped. After this many circles NETIQ is down: stop, don't wait for each one to time out.
NO_ANSWER_ERRORS = (BackendTimeoutError, BackendUnavailableError, NetiqReportError)
MAX_FAILED_CIRCLES = 3


class RetrievalError(Exception):
    """Base exception for data retrieval operations."""
    pass


class ContradictoryPaginationError(RetrievalError):
    """Raised when backend pagination metadata contradicts the returned data array."""
    pass


class PaginationLimitExceededError(RetrievalError):
    """Raised when a query attempts to retrieve data beyond configured safety ceilings."""
    pass


class UnknownColumnError(RetrievalError):
    """A column was asked for that the report doesn't have."""


def joined_circles(circle: str | None, user_permitted_circles: list[str] | None,
                   asked: list[str] | tuple[str, ...] = ()) -> list[str]:
    """The circles answered together: the ones a question names ("in PB and HR"), or all of a user's circles when
    they may see several (not all) and named none."""
    if circle:
        return []
    if len(asked) > 1:
        return list(dict.fromkeys(asked))
    circles = [c.strip() for c in user_permitted_circles or []]
    return [] if len(circles) < 2 or "*" in circles else circles


def _vendors(query: ReportQuery) -> list[str]:
    """The vendors a question names together ("Nokia and Ericsson"). NETIQ's filter takes one name: it reads a list as one
    text and finds nothing."""
    asked = query.filters.get("vendor")
    return list(dict.fromkeys(asked)) if isinstance(asked, list) else []


def _parts(query: ReportQuery, user_permitted_circles: list[str] | None) -> list[ReportQuery]:
    """The calls that make up one answer: one for each circle and vendor asked together; [] when one call does it."""
    circles, vendors = joined_circles(query.circle, user_permitted_circles, query.circles), _vendors(query)
    return [query.model_copy(update={"circle": c, "circles": [], "filters": {**query.filters, **({"vendor": v} if v else {})}})
            for c in circles or [query.circle] for v in vendors or [None]] if circles or vendors else []


def _with_vendor(rows: list[dict[str, Any]], part: ReportQuery, query: ReportQuery) -> list[dict[str, Any]]:
    """Of several vendors, whose record it is: NETIQ's RAN reports filter by the vendor but don't send it."""
    if not _vendors(query) or query.columns:
        return rows
    return [row if row.get("vendor") else {**row, "vendor": part.filters["vendor"]} for row in rows]


def _squash(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def column_keys(report_id: str, names: list[str], row_keys: list[str] | tuple[str, ...] = ()) -> list[str]:
    """The row field of each asked column, in the asked order: "Node ID" (the header NETIQ shows), "nodeId" (its field)
    or "node ids" all give nodeId. Raises UnknownColumnError for a name the report doesn't have."""
    definition = load_report_definition(report_id)
    aliases = (definition.get("response_mapping") or {}).get("field_aliases") or {}
    fields: dict[str, list[str]] = {}
    for col in definition.get("columns") or []:
        keys = [k for k in (aliases.get(col.get("dto_accessor")), col.get("ui_column_id"), col.get("dto_accessor")) if k]
        for name in (col.get("ui_header"), *keys):
            if name:
                fields.setdefault(_squash(name), keys)
    for key in row_keys:  # a field NETIQ sends that the report file doesn't list
        fields.setdefault(_squash(key), [key])
    picked = []
    for name in names:
        keys = fields.get(_squash(name)) or fields.get(_squash(name).removesuffix("s"))
        if not keys:
            raise UnknownColumnError(f"No column '{name}' in '{definition.get('name') or report_id}'.")
        picked.append(next((k for k in keys if k in row_keys), keys[0]))
    return list(dict.fromkeys(picked))


def saved_query(report_id: str, circle: str | None, applied_filters: dict[str, Any] | None, **page: int) -> ReportQuery:
    """The NETIQ query of a saved answer: its filters, its column conditions ("columns") and its picked columns."""
    filters = dict(applied_filters or {})
    return ReportQuery(report_id=report_id, circle=circle, column_filters=filters.pop("columns", None) or [],
                       columns=filters.pop("show_columns", None) or [], circles=filters.pop("circles", None) or [],
                       filters={k: v for k, v in filters.items() if k not in ("missing_circles", "group_total")}, **page)


def _with_columns(query: ReportQuery, page: ReportPage) -> ReportPage:
    """The page with only the asked columns (`query.columns`); NETIQ itself always sends every column."""
    keys = column_keys(query.report_id, query.columns, list(dict.fromkeys(k for row in page.data for k in row)))
    return page.model_copy(update={"data": [{k: row.get(k) for k in keys} for row in page.data]})


class ReportRetrievalService:
    """Consumes standardized ReportPage responses with deterministic pagination bounds."""

    def __init__(self, http_client: NetIQHttpClient | None = None) -> None:
        """Initialize retrieval service with HTTP client and configured limits.
        
        Args:
            http_client: NetIQ HTTP client instance (defaults to NetIQHttpClient).
        """
        self.http_client = http_client or NetIQHttpClient()
        limits = load_limits_config().get("pagination", {})
        self.default_page_size = int(limits.get("default_page_size", 50))
        self.max_page_size = int(limits.get("max_page_size", 500))
        self.max_retrieval_pages = int(limits.get("max_retrieval_pages", 10))
        self.max_retrieval_records = int(limits.get("max_retrieval_records", 1000))

    async def get_single_page(
        self,
        query: ReportQuery,
        user_permitted_circles: list[str] | None = None,
        correlation_id: str | None = None,
    ) -> ReportPage:
        """Fetch a single standardized page of report data.
        
        Clamps requested page size to `max_page_size` and verifies pagination consistency.
        
        Args:
            query: Normalized query parameters.
            user_permitted_circles: Circles caller is authorized to view.
            correlation_id: Tracking ID for request tracing.
            
        Returns:
            ReportPage: Canonical standardized report page.
            
        Raises:
            ContradictoryPaginationError: If backend pagination fields are contradictory.
        """
        # Clamp page size to configured safety ceiling
        if query.size > self.max_page_size:
            query = query.model_copy(update={"size": self.max_page_size})

        parts = _parts(query, user_permitted_circles)
        if parts:  # NETIQ answers a call without a circle with every circle: ask each circle on its own instead
            return await self._joined_page(query, parts, user_permitted_circles, correlation_id)
        page = await self.http_client.execute_report_query(
            query=query,
            user_permitted_circles=user_permitted_circles,
            correlation_id=correlation_id,
        )
        self._validate_pagination_consistency(page.pagination, len(page.data))
        return _with_columns(query, page) if query.columns else page

    async def _joined_page(self, query: ReportQuery, parts: list[ReportQuery], user_permitted_circles: list[str] | None,
                           correlation_id: str | None) -> ReportPage:
        """One page of the circles (and vendors) read one after another, as if they were one report (page 2 runs on into
        the next one). The total is their totals added up."""
        end = (query.page + 1) * query.size
        joined = await self._every_part(query, [p.model_copy(update={"page": 0}) for p in parts], query.page + 1, end,
                                        user_permitted_circles, correlation_id)
        rows, total = joined.data[end - query.size:end], joined.pagination.totalRecords
        return ReportPage(reportId=joined.reportId, domain=joined.domain, circle=None, data=rows, source=joined.source,
                          failed_circles=joined.failed_circles, vendor_totals=joined.vendor_totals,
                          status=ReportStatus.PARTIAL if joined.failed_circles else ReportStatus.SUCCESS,
                          pagination=ReportPagination(page=query.page, size=query.size, returnedRecords=len(rows),
                                                      totalRecords=total, hasNext=joined.pagination.hasNext
                                                      if total is None else end < total))

    async def _every_part(self, query: ReportQuery, parts: list[ReportQuery], max_pages: int, max_records: int,
                          user_permitted_circles: list[str] | None, correlation_id: str | None) -> ReportPage:
        """Every page of each circle and vendor, one after another, sharing one row limit. Each is asked at least once,
        so its total is known. With `query.skip_failed_circles`, a circle NETIQ doesn't answer for is left out and named
        in `failed_circles`; a vendor is never left out."""
        # ponytail: a circle that fails on page 1 and answers on page 2 shifts the rows; keep the skipped circles with
        # the answer if that bites
        rows: list[dict[str, Any]] = []
        totals: list[int | None] = []
        failed: list[str] = []
        partial = more = False
        first, by_vendor = None, {}
        for part in parts:
            room = max_records - len(rows)
            ask = part.model_copy(update={"size": 1}) if room <= 0 else part
            try:
                page = await self._read_pages(ask, max_pages, max(room, 1), user_permitted_circles, correlation_id)
            except NO_ANSWER_ERRORS:
                failed.append(part.circle)
                if not query.skip_failed_circles or _vendors(query) or len(failed) in (len(parts), MAX_FAILED_CIRCLES):
                    raise
                continue
            first = first or page
            rows += _with_vendor(page.data[:max(room, 0)], part, query)
            totals.append(page.pagination.totalRecords)
            if _vendors(query):
                vendor, n = part.filters["vendor"], page.pagination.totalRecords
                by_vendor[vendor] = None if n is None or by_vendor.get(vendor, 0) is None else by_vendor.get(vendor, 0) + n
            partial = partial or page.status == ReportStatus.PARTIAL or len(page.data) > room
            more = more or page.pagination.hasNext
        total = None if None in totals else sum(totals)
        return ReportPage(reportId=first.reportId, domain=first.domain, circle=None, data=rows, source=first.source,
                          status=ReportStatus.PARTIAL if partial or failed else ReportStatus.SUCCESS,
                          failed_circles=failed, vendor_totals=by_vendor,
                          pagination=ReportPagination(page=0, size=len(rows) or query.size, returnedRecords=len(rows),
                                                      totalRecords=total, hasNext=partial or more))

    async def every_page(self, query: ReportQuery, user_permitted_circles: list[str] | None) -> AsyncIterator[list[dict[str, Any]]]:
        """Every record of a saved answer, page by page in NETIQ's order, for its Excel file (limits: `export` in
        configs/limits.yaml). A circle NETIQ fails on, or the end of the time, just ends it early: the caller compares
        what came with the answer's total. It raises only when nothing came at all."""
        # ponytail: NETIQ sorts these pages as it likes; if a file ever repeats a record, ask with `sort_by`
        limits = self.http_client.export_limits
        size, end, sent, failure = limits["page_size"], time.monotonic() + limits["pages_seconds"], 0, None
        for part in _parts(query, user_permitted_circles) or [query]:
            page, pages = 0, 1  # the first page says how many there are
            while page < pages:
                asked = [self.get_single_page(part.model_copy(update={"circles": [], "page": p, "size": size}), user_permitted_circles)
                         for p in range(page, min(pages, page + limits["parallel_pages"]))]
                try:
                    came = await asyncio.wait_for(asyncio.gather(*asked), max(end - time.monotonic(), 0.01))
                except Exception as err:  # noqa: BLE001 - what came before stays in the file
                    failure = err
                    log.warning("excel_page_failed", extra={"report_id": query.report_id, "circle": part.circle, "page": page,
                                                            "error": f"{type(err).__name__}: {str(err)[:200]}"})
                    break
                for found in came:
                    if found.data:
                        sent += len(found.data)
                        yield _with_vendor(found.data, part, query)
                page, total = page + len(came), came[0].pagination.totalRecords
                pages = -(-total // size) if total is not None else page + came[-1].pagination.hasNext
        if failure and not sent:
            raise failure

    async def retrieve_bounded_dataset(
        self,
        query: ReportQuery,
        max_pages: int | None = None,
        max_records: int | None = None,
        user_permitted_circles: list[str] | None = None,
        correlation_id: str | None = None,
    ) -> ReportPage:
        """Retrieve multi-page results up to safe deterministic bounds.
        
        Paginates sequentially while respecting safety ceilings:
        - Stops if `hasNext` becomes False.
        - Stops if `pages_retrieved >= max_pages`.
        - Stops if `total_records >= max_records`.
        - Stops if loop detects duplicate page or zero returned records.
        - Marks `status=PARTIAL` if pagination was truncated by safety limits.
        
        Args:
            query: Initial query specification.
            max_pages: Maximum pages to retrieve (capped by system limit).
            max_records: Maximum total rows to accumulate (capped by system limit).
            user_permitted_circles: User's circle scope.
            correlation_id: Request tracking ID.
            
        Returns:
            ReportPage: Aggregated report page containing accumulated rows.
        """
        effective_max_pages = min(max_pages or self.max_retrieval_pages, self.max_retrieval_pages)
        effective_max_records = min(max_records or self.max_retrieval_records, self.max_retrieval_records)

        query = query.model_copy(update={"page": query.page or 0, "size": min(query.size, self.max_page_size),
                                         "skip_failed_circles": False})  # a file or a column count needs every circle
        parts = _parts(query, user_permitted_circles)
        if parts:
            return await self._every_part(query, parts, effective_max_pages, effective_max_records,
                                          user_permitted_circles, correlation_id)
        return await self._read_pages(query, effective_max_pages, effective_max_records, user_permitted_circles,
                                      correlation_id)

    async def _read_pages(self, current_query: ReportQuery, effective_max_pages: int, effective_max_records: int,
                          user_permitted_circles: list[str] | None, correlation_id: str | None) -> ReportPage:
        """Pages of one circle (or of every circle, for a user who may see all) one after another, within the limits."""
        first_page = await self.get_single_page(
            query=current_query,
            user_permitted_circles=user_permitted_circles,
            correlation_id=correlation_id,
        )

        all_rows = list(first_page.data)
        current_page_obj = first_page
        pages_retrieved = 1

        # Track visited page numbers to prevent infinite loops
        seen_pages = {first_page.pagination.page}

        while (
            current_page_obj.pagination.hasNext
            and pages_retrieved < effective_max_pages
            and len(all_rows) < effective_max_records
        ):
            next_page_num = current_page_obj.pagination.page + 1
            if next_page_num in seen_pages:
                # Contradiction: page number did not advance
                break
            seen_pages.add(next_page_num)

            # Prevent requesting further pages if current page returned zero records
            if current_page_obj.pagination.returnedRecords == 0:
                break

            current_query = current_query.model_copy(update={"page": next_page_num})
            next_page = await self.get_single_page(
                query=current_query,
                user_permitted_circles=user_permitted_circles,
                correlation_id=correlation_id,
            )

            if len(next_page.data) == 0:
                break

            all_rows.extend(next_page.data)
            current_page_obj = next_page
            pages_retrieved += 1

        # Check if dataset was truncated by safety bounds
        is_partial = current_page_obj.pagination.hasNext and (
            pages_retrieved >= effective_max_pages or len(all_rows) >= effective_max_records
        )
        if len(all_rows) > effective_max_records:
            all_rows = all_rows[:effective_max_records]

        consolidated_pagination = ReportPagination(
            page=first_page.pagination.page,
            size=len(all_rows) if all_rows else first_page.pagination.size,
            returnedRecords=len(all_rows),
            totalRecords=first_page.pagination.totalRecords,
            hasNext=is_partial or current_page_obj.pagination.hasNext,
        )

        final_status = ReportStatus.PARTIAL if is_partial else first_page.status

        return ReportPage(
            reportId=first_page.reportId,
            domain=first_page.domain,
            status=final_status,
            circle=first_page.circle,
            data=all_rows,
            pagination=consolidated_pagination,
            source=first_page.source,
        )

    def _validate_pagination_consistency(self, p: ReportPagination, actual_count: int) -> None:
        """Reject contradictory backend pagination metadata.
        
        Guarantees that `returnedRecords` strictly equals the actual length of
        the data array, and that page numbers and sizes are positive.
        """
        if p.returnedRecords != actual_count:
            raise ContradictoryPaginationError(
                f"Contradictory pagination: returnedRecords ({p.returnedRecords}) does not match "
                f"actual row count ({actual_count})."
            )
        if p.totalRecords is not None and p.totalRecords < 0:
            raise ContradictoryPaginationError(
                f"Contradictory pagination: totalRecords cannot be negative ({p.totalRecords})."
            )
        if p.page < 0:
            raise ContradictoryPaginationError(f"Contradictory pagination: page cannot be negative ({p.page}).")
        if p.size <= 0:
            raise ContradictoryPaginationError(f"Contradictory pagination: size must be positive ({p.size}).")
