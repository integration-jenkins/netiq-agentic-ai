"""Counts, totals, group-by, top-N and side-by-side comparisons of a NETIQ report, worked out in Python (Pandas).

The AI model never does the maths. The numbers are NETIQ's own, so they match the same report on the NETIQ screen:

- NETIQ sends 50 records at a time and a report can hold 100,000, so a big report is not downloaded. NETIQ is asked for its
  own total of each value of the column ("vendor is Nokia"), and for the records with any other value, until none is left.
- The parts must add up to NETIQ's total for the whole question. NETIQ skips a column it doesn't filter by without saying
  so; then the parts don't add up and no number is given (CannotCountError).
- A small report, or a column NETIQ doesn't filter by, is read row by row, only when every record can be read.
"""
from __future__ import annotations

import asyncio
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import pandas as pd

from src.schemas.reports import ReportMode, ReportPage, ReportQuery, ReportSource, ReportStatus
from src.settings.loader import load_limits_config, load_report_definition, netiq_column_key
from src.tools.data_extraction.retrieval import (MAX_FAILED_CIRCLES, NO_ANSWER_ERRORS, ReportRetrievalService, RetrievalError,
                                                 UnknownColumnError, column_keys)

BLANK, OTHER = "(blank)", "Other"
_NO_VALUE = {"", "na", "n/a", "null", "-"}  # what NETIQ's own IS_EMPTY counts as empty, besides null
_SAMPLE = 20  # records asked to see which values there are
_ONE_NUMBER = r"^\s*~?\s*(-?\d+(?:\.\d+)?)\s*(?:[A-Za-z/%]+)?\s*$"  # "400", "~700", "28 MHz"; not "501 - 1000"
_FIRST_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")  # "501 - 1000" is ranked by 501
# A column with a value of its own on nearly every record: asking NETIQ value by value would never end
ONE_EACH = re.compile(r"(?:^|_|(?<=[a-z]))(?:id|ip|cgi|mac|serial|address|latitude|longitude|date)(?:no|number|key)?$|"
                       r"(?:^|(?<=[a-z]))(?:node|site|cell|link|port|enodeb|gnodeb|bts)\d?_?name$", re.IGNORECASE)


# ---------------------------------------------------------------- Pandas: only the rows they are given
def _frame(values: Iterable[Any]) -> pd.DataFrame:
    s = pd.Series(list(values), dtype=object).value_counts(sort=False)
    return _biggest_first(pd.DataFrame({"value": s.index.astype(str), "recordCount": s.to_numpy(dtype="int64")}))


def _biggest_first(counts: pd.DataFrame, ascending: bool = False) -> pd.DataFrame:
    return counts.sort_values(["recordCount", "value"], ascending=[ascending, True], ignore_index=True,
                              key=lambda c: c.str.casefold() if c.name == "value" else c)


def value_counts(rows: Iterable[dict[str, Any]], field: str) -> pd.DataFrame:
    """Records per value of one column (value, recordCount), biggest first; empty values together as "(blank)"."""
    values = (row.get(field) for row in rows)
    return _frame(BLANK if v is None or str(v).strip().lower() in _NO_VALUE else str(v) for v in values)


def rank(counts: pd.DataFrame, limit: int, ascending: bool = False) -> pd.DataFrame:
    """The top (or bottom) N values; one level with the last place is kept too. "(blank)" and "Other" are no value."""
    named = _biggest_first(counts[~counts["value"].isin([BLANK, OTHER])], ascending)
    pick = named.nsmallest if ascending else named.nlargest
    return _biggest_first(pick(limit, "recordCount", keep="all"), ascending)


def with_share(counts: pd.DataFrame, total: int) -> pd.DataFrame:
    """Each value's percentage of every record."""
    return counts.assign(sharePercent=(counts["recordCount"] / max(total, 1) * 100).round(1))


def number_summary(counts: pd.DataFrame) -> dict[str, Any] | None:
    """Sum, average, highest and lowest of a number column, from its records per value; None when it holds no numbers."""
    named = counts[~counts["value"].isin([BLANK, OTHER])]
    numbers = pd.to_numeric(named["value"].astype(str).str.extract(_ONE_NUMBER, expand=False), errors="coerce")
    if named.empty or numbers.isna().any() or (counts["value"] == OTHER).any():
        return None
    records, total = int(named["recordCount"].sum()), float((numbers * named["recordCount"]).sum())
    plain = lambda n: int(n) if float(n).is_integer() else round(float(n), 2)  # noqa: E731
    return {"records": records, "blank": int(counts["recordCount"].sum()) - records, "sum": plain(total),
            "average": plain(total / records), "maximum": plain(numbers.max()), "minimum": plain(numbers.min()),
            "approximate": bool(named["value"].astype(str).str.contains("~").any())}


def side_by_side(columns: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One row per value and one count column per label ("Gujarat", "Kerala"); two labels also get their difference."""
    table = pd.concat({label: c.set_index("value")["recordCount"] for label, c in columns.items()}, axis=1).fillna(0).astype("int64")
    table = table.loc[table.sum(axis=1).sort_values(ascending=False, kind="stable").index]
    if len(columns) == 2:
        first, second = columns
        table["difference"] = table[first] - table[second]
    return table.rename_axis("value").reset_index()


def count_by_field(rows: Iterable[dict[str, Any]], field: str, *, include_null: bool = False) -> list[dict[str, Any]]:
    """Value-frequency rows for one field, biggest first; an empty value is left out unless `include_null`."""
    values = [None if v is None or (isinstance(v, str) and not v.strip()) else str(v) for v in (row.get(field) for row in rows)]
    return _frame(BLANK if v is None else v for v in values if v is not None or include_null).to_dict("records")


def count_non_null_by_column(rows: Iterable[dict[str, Any]], columns: Iterable[str] | None = None) -> list[dict[str, Any]]:
    """Count non-empty values per column for the supplied rows only."""
    materialized = list(rows)
    names = list(columns) if columns is not None else list(dict.fromkeys(k for row in materialized for k in row))
    table = pd.DataFrame(materialized, dtype=object).reindex(columns=names)
    filled = table.notna() & table.map(lambda v: not (isinstance(v, str) and not v.strip()))
    return [{"column": name, "nonEmptyCount": int(filled[name].sum())} for name in names]


def sum_circle_counts(counts: Iterable[tuple[str, int]]) -> tuple[list[dict[str, Any]], int]:
    """Build circle/count rows and their overall sum; reject unknown/negative counts."""
    pairs = list(counts)
    for circle, count in pairs:
        if not isinstance(count, int) or count < 0:
            raise ValueError(f"Invalid total for circle {circle!r}: {count!r}")
    table = pd.DataFrame(pairs, columns=["circle", "recordCount"])
    return table.to_dict("records"), int(table["recordCount"].sum())


# ---------------------------------------------------------------- the same on a whole NETIQ report
class CannotCountError(RetrievalError):
    """The report can't be split by this column with numbers that are sure: too many different values ("too_many"), or
    NETIQ doesn't filter by it, or the numbers don't add up ("not_applied"); or it can't be ranked by it ("no_numbers"); or NETIQ sent no
    total at all ("no_total")."""

    def __init__(self, reason: str, total: int | None) -> None:
        super().__init__(f"{reason} ({total} records)")
        self.reason, self.total = reason, total


@dataclass(frozen=True)
class Split:
    counts: pd.DataFrame  # value, recordCount: biggest first; they add up to `total`
    total: int
    source: ReportSource


class ReportAggregator:
    """Counts a NETIQ report by the values of one column, and several reports or circles side by side."""

    def __init__(self, retrieval: ReportRetrievalService) -> None:
        self.retrieval = retrieval
        limits = load_limits_config().get("aggregation", {})
        self.parallel_calls = int(limits.get("parallel_calls", 3))
        self.max_values = int(limits.get("max_values", 40))
        self.max_rounds = int(limits.get("max_rounds", 12))
        self.max_calls = int(limits.get("max_calls", 60))
        self.max_rows = min(int(limits.get("max_rows", 1000)), retrieval.max_retrieval_records)
        self._values: dict[tuple[str, str], list[str]] = {}  # the values seen last time: asked at once the next time

    async def totals(self, queries: Sequence[ReportQuery], user_permitted_circles: list[str] | None = None,
                     correlation_id: str | None = None) -> list[ReportPage | Exception]:
        """Each query's page in the same order, a few calls at a time, or its error where NETIQ gave no answer. After
        MAX_FAILED_CIRCLES of those NETIQ is down, so the rest is not asked. Any other error is raised."""
        gate, silent, broken = asyncio.Semaphore(self.parallel_calls), [], []

        async def one(query: ReportQuery) -> ReportPage | Exception:
            async with gate:
                if broken or len(silent) >= MAX_FAILED_CIRCLES:
                    return (broken or silent)[-1]
                try:
                    return await self.retrieval.get_single_page(query, user_permitted_circles, correlation_id)
                except NO_ANSWER_ERRORS as err:
                    silent.append(err)
                    return err
                except Exception as err:  # noqa: BLE001 - raised below, once no call is running any more
                    broken.append(err)
                    return err

        pages = await asyncio.gather(*(one(q) for q in queries))
        if broken:
            raise broken[0]
        return pages

    async def split(self, query: ReportQuery, field: str, *, known: Sequence[str] = (),
                    user_permitted_circles: list[str] | None = None, correlation_id: str | None = None) -> Split:
        """Records per value of the column `field` (NETIQ's own name for it), over every record of the query.

        `known`: values to try when NETIQ filters by the column but doesn't send it (the vendor of a RAN node).
        """
        key = netiq_column_key(load_report_definition(query.report_id) or {}, field)

        async def ask(*asked: tuple[int, list[tuple[str, str | None]]]) -> list[ReportPage]:
            pages = await self.totals([query.model_copy(update={
                "page": 0, "size": size, "columns": [], "skip_failed_circles": False, "column_filters": [
                    *query.column_filters, *({"key": key, "field": field, "header": field, "operator": op, "value": v,
                                              "date": False} for op, v in conds)]}) for size, conds in asked],
                user_permitted_circles, correlation_id)
            for page in pages:
                if isinstance(page, Exception):
                    raise page
            return pages

        def seen_in(page: ReportPage) -> list[str]:
            return [v for v in value_counts(page.data, self._row_key(query.report_id, field, page.data))["value"] if v != BLANK]

        first = (await ask((_SAMPLE, [])))[0]
        total = first.pagination.totalRecords
        if total is None and not first.pagination.hasNext:
            total = len(first.data)
        if total is None:
            raise CannotCountError("no_total", None)
        if total <= len(first.data):
            return Split(value_counts(first.data, self._row_key(query.report_id, field, first.data)), total, first.source)
        if ONE_EACH.search(field):
            return await self._from_rows(query, field, "too_many", total, user_permitted_circles, correlation_id)

        spot = (query.report_id, field)
        counts: dict[str, int] = {}
        untried = [v for v in known]
        todo = list(dict.fromkeys(self._values.get(spot, []) + seen_in(first)))
        blank = left = None
        for _ in range(self.max_rounds):
            if not todo:  # NETIQ doesn't send this column: try the values we know, a few at a time
                todo, untried = untried[:5], untried[5:]
            new = [v for v in todo if v not in counts]
            if not new:
                break
            if len(counts) + len(new) > self.max_values:
                return await self._from_rows(query, field, "too_many", total, user_permitted_circles, correlation_id)
            rest, *each = await ask(
                (_SAMPLE, [("IS_NOT_EMPTY", None), *(("NOT_EQUALS", v) for v in [*counts, *new])]),
                *((1, [("EQUALS", v)]) for v in new), *([(1, [("IS_EMPTY", None)])] if blank is None else []))
            if blank is None:
                blank = each.pop().pagination.totalRecords
            counts |= {v: page.pagination.totalRecords for v, page in zip(new, each)}
            left = rest.pagination.totalRecords
            if not left or left == total:  # all counted, or NETIQ took no notice of the column
                break
            todo = seen_in(rest)
        else:
            return await self._from_rows(query, field, "too_many", total, user_permitted_circles, correlation_id)
        named = {v: n for v, n in counts.items() if n}
        hidden = bool(known) and not untried  # values NETIQ has but doesn't send: their number is known, not their names
        adds_up = named and None not in named.values() and (not left or hidden) and sum(named.values()) + (left or 0) + (blank or 0) == total
        if not adds_up and first.source.mode == ReportMode.LIVE:  # the stand-in (MOCK) replies carry made-up totals
            return await self._from_rows(query, field, "not_applied", total, user_permitted_circles, correlation_id)
        self._values[spot] = list(named)
        parts = {**named, **({OTHER: left} if left else {}), **({BLANK: blank} if blank else {})}
        table = pd.DataFrame({"value": list(parts), "recordCount": list(parts.values())}).astype({"recordCount": "int64"})
        return Split(_biggest_first(table), total if adds_up else sum(parts.values()), first.source)

    async def by_period(self, query: ReportQuery, dated: dict[str, Any], starts: dict[date, str], end: date, *,
                        user_permitted_circles: list[str] | None = None, correlation_id: str | None = None) -> Split:
        """Records per day or month, in the order of time. `dated`: the date column as a NETIQ filter; `starts`: the first
        day of each part with its name; `end`: the day after the last part.

        NETIQ is asked how many records are before each of these days; the difference of two is the part between them.
        Its own "on this day" and "between" also take a record of 00:00:00 the next day, so that one would count twice.
        """
        column = {k: v for k, v in dated.items() if k not in ("fromDate", "toDate")}
        pages = await self.totals([query.model_copy(update={"page": 0, "size": 1, "columns": [], "skip_failed_circles": False,
                                                            "column_filters": [*query.column_filters, {
                                                                **column, "operator": "BEFORE", "value": day.isoformat()}]})
                                   for day in (*starts, end)], user_permitted_circles, correlation_id)
        for page in pages:
            if isinstance(page, Exception):
                raise page
        before = [page.pagination.totalRecords for page in pages]
        if None in before:
            raise CannotCountError("no_total", None)
        counts = [after - first for first, after in zip(before, before[1:])]
        if min(counts) < 0:  # fewer records before a later day: these are not counts by date
            raise CannotCountError("not_applied", None)
        return Split(pd.DataFrame({"value": list(starts.values()), "recordCount": counts}), sum(counts), pages[-1].source)

    async def filled(self, query: ReportQuery, fields: Sequence[str] = (), *, user_permitted_circles: list[str] | None = None,
                     correlation_id: str | None = None) -> tuple[dict[str, int | None], int, ReportPage]:
        """How many records of the whole query have a value in each column (the rows' own columns, or `fields`), the total
        and a page of it. NETIQ counts the empty ones; None: it can't count that column."""
        access = {"user_permitted_circles": user_permitted_circles, "correlation_id": correlation_id}
        first = await self.retrieval.get_single_page(query.model_copy(update={"page": 0, "size": _SAMPLE, "columns": []}), **access)
        total = first.pagination.totalRecords
        if first.source.mode != ReportMode.LIVE:  # the stand-in (MOCK) replies carry made-up totals
            return {}, total or 0, first
        if total is None:
            raise CannotCountError("no_total", None)
        sent = {self._row_key(query.report_id, f, first.data): f for f in fields}
        sent = {k: f for k, f in sent.items() if first.data and k in first.data[0]}
        if total <= max(self.max_rows, len(first.data)):
            rows = first.data if total <= len(first.data) else (await self.rows(query, total, **access)).data
            return {f: c["nonEmptyCount"] for f, c in zip(sent.values(), count_non_null_by_column(rows, sent))}, total, first

        definition = load_report_definition(query.report_id) or {}

        async def count(operator: str, asked: list[str]) -> dict[str, int | None]:
            pages = await self.totals([query.model_copy(update={"page": 0, "size": 1, "columns": [], "column_filters": [
                *query.column_filters, {"key": netiq_column_key(definition, f), "field": f, "header": f,
                                         "operator": operator, "date": False}]}) for f in asked], **access)
            return {f: None if isinstance(p, Exception) else p.pagination.totalRecords for f, p in zip(asked, pages)}

        asked = list(sent.values())[:self.max_calls]
        empty = await count("IS_EMPTY", asked)
        blank_in = {f: any(r.get(k) in (None, "") for r in first.data) for k, f in sent.items()}
        # "every record" is also what NETIQ sends for a column it doesn't filter by, and 0 can't be when a blank was seen
        unsure = [f for f in asked if empty[f] == total or (empty[f] == 0 and blank_in[f])]
        value = await count("IS_NOT_EMPTY", unsure) if unsure else {}
        return {f: None if empty.get(f) is None or (f in value and value[f] != total - empty[f]) else total - empty[f]
                for f in sent.values()}, total, first

    async def rows(self, query: ReportQuery, total: int, reason: str = "too_many", user_permitted_circles: list[str] | None = None,
                   correlation_id: str | None = None) -> ReportPage:
        """Every record of the query, or CannotCountError when there are too many to read."""
        if total > self.max_rows:
            raise CannotCountError(reason, total)
        page = await self.retrieval.retrieve_bounded_dataset(
            query.model_copy(update={"page": 0, "size": 100, "columns": []}), max_records=self.max_rows,
            user_permitted_circles=user_permitted_circles, correlation_id=correlation_id)
        if page.source.mode == ReportMode.LIVE and (page.status == ReportStatus.PARTIAL or len(page.data) != page.pagination.totalRecords):
            raise CannotCountError(reason, total)
        return page

    async def top_rows(self, query: ReportQuery, field: str, limit: int, ascending: bool = False, *,
                       user_permitted_circles: list[str] | None = None,
                       correlation_id: str | None = None) -> tuple[list[dict[str, Any]], int]:
        """The records with the highest (or lowest) number in a column, and the total of the query. NETIQ can't sort by a
        column: a small report is read whole; for a big one NETIQ is asked for the records of the highest values."""
        access = {"user_permitted_circles": user_permitted_circles, "correlation_id": correlation_id}

        def ranked(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            key = self._row_key(query.report_id, field, rows)
            numbers = pd.Series([_FIRST_NUMBER.search(str(r.get(key) or "")) for r in rows], dtype=object).map(
                lambda m: float(m[0]), na_action="ignore").dropna().astype(float)
            order = numbers.sort_values(ascending=ascending, kind="stable").index
            return [rows[i] for i in order]

        first = await self.retrieval.get_single_page(query.model_copy(update={"page": 0, "size": 1}), user_permitted_circles,
                                                     correlation_id)
        total = first.pagination.totalRecords
        if total is None or total <= self.max_rows:
            best = ranked((await self.rows(query, total or 0, **access)).data)[:limit]
        else:
            split, best = await self.split(query, field, **access), []
            for value in (r["value"] for r in ranked([{field: v} | {"value": v} for v in split.counts["value"]
                                                      if v not in (BLANK, OTHER)])):
                page = await self.retrieval.get_single_page(query.model_copy(update={
                    "page": 0, "size": limit - len(best), "column_filters": [*query.column_filters, {
                        "key": netiq_column_key(load_report_definition(query.report_id) or {}, field), "field": field, "header": field,
                        "operator": "EQUALS", "value": value, "date": False}]}),
                    user_permitted_circles, correlation_id)
                best += page.data
                if len(best) >= limit:
                    break
        if total and not best:
            raise CannotCountError("no_numbers", total)
        return best, total if total is not None else len(best)

    async def _from_rows(self, query: ReportQuery, field: str, reason: str, total: int,
                         user_permitted_circles: list[str] | None, correlation_id: str | None) -> Split:
        page = await self.rows(query, total, reason, user_permitted_circles, correlation_id)
        counts = value_counts(page.data, self._row_key(query.report_id, field, page.data))
        if not counts.empty and list(counts["value"]) == [BLANK] and reason == "not_applied":
            raise CannotCountError(reason, total)  # the column is not in the rows either
        return Split(counts, len(page.data), page.source)

    @staticmethod
    def _row_key(report_id: str, field: str, rows: list[dict[str, Any]]) -> str:
        """The column's name in the rows: the chat renames some ("vendor" is "Vendor" there)."""
        keys = list(dict.fromkeys(k for row in rows for k in row))
        same = next((k for k in keys if k.replace("_", "").lower() == field.replace("_", "").lower()), None)
        if same:
            return same
        try:
            return column_keys(report_id, [field], keys)[0]
        except UnknownColumnError:
            return field
