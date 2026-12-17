"""Column conditions in a question: "where TAC ID is 41201", "with EARFCN DL above 1000", "count of site id column",
"created after 1 Dec 2025", "where site id is empty".

NETIQ's report APIs filter by a column themselves (the request's `columns`: key, operator, value or fromDate/toDate)
and send the total of every matching record, not one page. NETIQ skips a key it doesn't know without saying so and then
sends the unfiltered total, so a report applies a condition only to the columns in its `api.column_filters` (the keys
NETIQ's filter reads, from NETIQ's code), and only once the live check has proved NETIQ applies every one of them
(`api.column_filter: true`, written by scripts.verify_live_apis). Date columns are marked `data_type: TIMESTAMP`.
"""
import calendar
import re
from dataclasses import dataclass, replace
from datetime import date, timedelta
from functools import lru_cache
from typing import Any, Iterable

# NETIQ's operator, and how a question says it; "is not" is tried before "is"
_OPS = (
    ("NOT_EQUALS", r"is\s+not|isn'?t|is\s+other\s+than|other\s+than|not\s+equal\s+to|!=|<>"),
    ("CONTAINS", r"contains?|containing|includes?|including|is\s+like|like"),
    ("GREATER_THAN", r"(?:is\s+)?(?:greater|more|higher|bigger)\s+than|(?:is\s+)?above|(?:is\s+)?over|>"),
    ("LESS_THAN", r"(?:is\s+)?(?:less|fewer|lower|smaller)\s+than|(?:is\s+)?below|(?:is\s+)?under|<"),
    ("EQUALS", r"is\s+equal\s+to|equal\s+to|equals?|is|=+|:|of|as"),
)
_OP = "|".join(f"(?P<{name}>{words})" for name, words in _OPS)
SAYS = {"NOT_EQUALS": "is not", "CONTAINS": "contains", "GREATER_THAN": "is more than", "LESS_THAN": "is less than",
        "EQUALS": "is", "IS_EMPTY": "is empty", "IS_NOT_EMPTY": "has a value"}
DATE_OPS = {"AFTER", "BEFORE", "BETWEEN"}
DATE_TYPES = {"TIMESTAMP", "DATE"}
# "with", "has" after a word only: "Has site AP2233 completed SCFT?" is a yes/no question
_MARKER = r"(?:where|whose|(?<=\w\s)(?:with|having|have|has))\s+(?:(?:the|a|an)\s+)?"
_VALUE = r"(?P<val>\"[^\"]+\"|'[^']+'|[A-Za-z0-9][\w./:-]*)"
_NOT_A_VALUE = {"in", "for", "of", "the", "a", "an", "and", "or", "is", "are", "with", "where", "circle", "column",
                "columns", "field", "value", "values", "report", "all", "any", "to", "from", "on", "at", "located",
                "present", "available", "missing", "there", "it", "them", "that", "this", "each", "every",
                "blank", "empty", "null", "none", "nil", "zero", "no", "not", "wrong", "invalid", "duplicate",
                "duplicates", "mismatch", "mismatched", "after", "before", "since", "between", "until", "till",
                "filled", "set", "given"}
_FILTERED_ALREADY = {"circle", "vendor", "technology", "nodeType"}  # NETIQ's own filters: not column conditions
_FILTER_WORDS = {"circle", "circle name", "vendor", "vendor name", "technology", "tech", "node type", "domain"}
# "where PCI is 100" with a column no report has: still a condition (the report can't apply it), never a plain total
_UNKNOWN = re.compile(rf"\b(?:where|whose)\s+(?:(?:the|a|an)\s+)?(?P<col>(?!(?:no|not)\s)[a-z][a-z0-9]*(?:\s+[a-z0-9]+){{0,2}}?)\s+"
                      rf"(?:{_OP})\s+{_VALUE}", re.IGNORECASE)
# Empty values, NETIQ's IS_EMPTY: null, blank, "NA", "N/A", "null" and "-"
_EMPTY = r"empty|blank|missing|null|not\s+(?:filled(?:\s+in)?|available|present|set|given)"
_FILLED = r"not\s+(?:empty|blank|null|missing)|filled(?:\s+in)?|present|available|set|given"

# Dates as questions write them: 2025-12-01, 01/12/2025 (day first), 1 Dec 2025, Dec 1, 2025, today, yesterday
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MON = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?"
        r"|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?")
_DAY_MON = rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MON})(?:,?\s+(\d{{4}}))?"
_MON_DAY = rf"({_MON})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?"
_DATE = rf"(?:\d{{4}}-\d{{1,2}}-\d{{1,2}}|\d{{1,2}}[-/.]\d{{1,2}}[-/.]\d{{2,4}}|{_DAY_MON}|{_MON_DAY}|today|yesterday)"
_DATE = re.sub(r"\((?!\?)", "(?:", _DATE)  # the same shapes without their groups, to find a date in a question
_DATE_TAIL = (rf"(?:(?:is|was|were|are)\s+)?(?:"
              rf"(?:between|from)\s+(?P<d1>{_DATE})\s+(?:and|to|till|until)\s+(?P<d2>{_DATE})"
              rf"|(?:(?:in|during|within|over)\s+)?(?:the\s+)?(?:last|past)\s+(?P<ndays>\d+)\s+days?"
              rf"|in\s+(?P<month>{_MON})(?:\s+(?P<my>\d{{4}}))?(?!\s*\d)"
              rf"|(?:(?P<dop>on\s+or\s+after|after|since|from|on\s+or\s+before|before|until|till|up\s+to|on)\s+)?"
              rf"(?P<d>{_DATE}))\b")
# "... where TAC ID is 41201 and admin status is LOCKED": after one condition, "and" or "," starts the next one
_NEXT = re.compile(r"\s*(?:(?:,\s*)?(?:and|&)\s+|,\s*)(?:also\s+)?", re.IGNORECASE)
_PROBE = "where "
# "created after ...", "last updated before ...": the record's created / last-updated date
_DATE_WORD = re.compile(rf"\b(?:last\s+)?(?P<dw>created|added|updated|modified|changed)(?:\s+date)?\s+{_DATE_TAIL}",
                        re.IGNORECASE)


@dataclass(frozen=True)
class ColumnCondition:
    said: str  # the column as the question names it, in lower case: "tac id"
    operator: str  # NETIQ's: EQUALS, NOT_EQUALS, CONTAINS, GREATER_THAN, LESS_THAN, IS_EMPTY, IS_NOT_EMPTY, AFTER,
    #                BEFORE, BETWEEN; or BAD_DATE (a date the chat can't read, in `value`)
    value: str | None  # None for IS_EMPTY / IS_NOT_EMPTY; yyyy-mm-dd for dates (BETWEEN: the first day)
    start: int  # where the condition is in the question: every step reads the question without it
    end: int
    to_value: str | None = None  # BETWEEN: the last day


def is_date(column: dict[str, Any]) -> bool:
    return str(column.get("data_type") or "").upper() in DATE_TYPES


def as_filter(cond: ColumnCondition, field: str, header: str, dated: bool = False) -> dict[str, Any]:
    """The condition as sent to NETIQ (key, operator, value or fromDate/toDate) and kept with the answer's filters
    (field, header, date), so "next page" and a follow-up on the same report keep it."""
    f = {"key": field, "operator": cond.operator, "field": field, "header": header, "date": dated}
    if cond.operator == "BETWEEN":
        return {**f, "fromDate": cond.value, "toDate": cond.to_value}
    return {**f, "value": cond.value}


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {_MONTHS[d.month - 1].title()} {d.year}"


def describe(f: dict[str, Any]) -> str:
    """In words: "TAC ID is 41201", "Cell Name has a value", "Created Date is between 1 Nov 2025 and 30 Nov 2025"."""
    h, op, v = f["header"], f["operator"], f.get("value")
    if op == "BETWEEN":
        return f"{h} is between {_day(f['fromDate'])} and {_day(f['toDate'])}"
    if op == "AFTER":  # NETIQ: after the start of that day
        return f"{h} is on or after {_day(v)}"
    if op == "BEFORE":
        return f"{h} is before {_day(v)}"
    if f.get("date") and op == "EQUALS":
        return f"{h} is on {_day(v)}"
    return f"{h} {SAYS[op]}" if v is None else f"{h} {SAYS[op]} {v}"


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[-_/.]+", " ", text.lower()).split())


def column_names(columns: Iterable[dict[str, Any]]) -> dict[str, str]:
    """{a name a question may use for a column: its reply field}: the header ("tac id" for TAC ID) and the field's own
    words ("cell admin status" for cellAdminStatus)."""
    names: dict[str, str] = {}
    for c in columns:
        field = c.get("dto_accessor")
        if not field or field in _FILTERED_ALREADY:
            continue
        for name in (_norm(c.get("ui_header") or ""), _norm(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", field))):
            if name and name not in _FILTER_WORDS:  # "Circle Name" in a report: still NETIQ's circle filter
                names.setdefault(name, field)
    return names


def parse_date(text: str, today: date) -> date | None:
    """The day a question means, or None when it isn't a real day ("31 Feb"). No year: the last such day."""
    t = " ".join(text.lower().split())
    if t in ("today", "yesterday"):
        return today - timedelta(days=t == "yesterday")
    try:
        if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", t):
            return date(int(m[3]) + (2000 if len(m[3]) == 2 else 0), int(m[2]), int(m[1]))
        if m := re.fullmatch(_DAY_MON, t):
            day, mon, year = m[1], m[2], m[3]
        elif m := re.fullmatch(_MON_DAY, t):
            mon, day, year = m[1], m[2], m[3]
        else:
            return None
        d = date(int(year or today.year), _MONTHS.index(mon[:3]) + 1, int(day))
        return d.replace(year=d.year - 1) if not year and d > today else d
    except ValueError:
        return None


def _date_condition(said: str, m: re.Match, today: date) -> ColumnCondition:
    """A date condition from the question's words, as NETIQ applies it: AFTER is "after the start of that day"."""
    def cond(op, value, to=None):
        return ColumnCondition(said, op, value, m.start(), m.end(), to)

    if m.group("ndays"):  # "last 7 days": today and the 6 days before
        return cond("AFTER", (today - timedelta(days=max(int(m.group("ndays")), 1) - 1)).isoformat())
    if m.group("month"):
        mon = _MONTHS.index(m.group("month").lower()[:3]) + 1
        year = int(m.group("my") or today.year)
        if not m.group("my") and date(year, mon, 1) > today:
            year -= 1
        return cond("BETWEEN", date(year, mon, 1).isoformat(), date(year, mon, calendar.monthrange(year, mon)[1]).isoformat())
    if m.group("d1"):
        days = [parse_date(m.group(g), today) for g in ("d1", "d2")]
        if None in days:
            return cond("BAD_DATE", m.group("d1") if days[0] is None else m.group("d2"))
        first, last = sorted(days)
        return cond("BETWEEN", first.isoformat(), last.isoformat())
    d = parse_date(m.group("d"), today)
    if d is None:
        return cond("BAD_DATE", m.group("d"))
    op = " ".join((m.group("dop") or "on").lower().split())
    if op in ("after", "since", "from", "on or after"):
        return cond("AFTER", (d + timedelta(days=op == "after")).isoformat())
    if op in ("before", "until", "till", "up to", "on or before"):
        return cond("BEFORE", (d + timedelta(days=op != "before")).isoformat())
    return cond("EQUALS", d.isoformat())


def _value(m: re.Match) -> str | None:
    v = m.group("val")
    if v[0] in "\"'":
        return v[1:-1].strip() or None
    return None if v.lower() in _NOT_A_VALUE else v


def _op(m: re.Match) -> str:
    return next((name for name, _ in _OPS if m.group(name)), "EQUALS")


def _alts(names: tuple[str, ...]) -> str:
    return "|".join(r"[\s_-]+".join(map(re.escape, n.split())) for n in sorted(names, key=len, reverse=True)) or "(?!)"


@lru_cache(maxsize=512)
def _patterns(names: tuple[str, ...], date_names: tuple[str, ...]) -> tuple[re.Pattern, ...]:
    alts, dates = _alts(names), _alts(date_names)
    has_value = re.compile(rf"\b(?:count\s+of\s+(?:the\s+)?(?P<nn>{alts})\s+(?:columns?|fields?|values?)\b|"
                           rf"how\s+many\s+(?P<nn2>{alts})\s+values\b)", re.IGNORECASE)
    dated = re.compile(rf"\b{_MARKER}(?P<col>{dates})\s+{_DATE_TAIL}", re.IGNORECASE)
    empty_after = re.compile(rf"\b{_MARKER}(?P<col>{alts})\s+(?:(?:is|are|was|were)\s+)?(?P<state>{_FILLED}|{_EMPTY})\b",
                             re.IGNORECASE)
    empty_before = re.compile(rf"(?:(?<=\w\s)(?:with|having|have|has)\s+(?:no|empty|blank|missing)\s+|"
                              rf"(?<=\w\s)without\s+(?:(?:a|an|the|any)\s+)?|(?<=\w\s)missing\s+)(?P<col>{alts})\b",
                              re.IGNORECASE)
    named = re.compile(rf"\b{_MARKER}(?P<col>{alts})\s+(?:(?:{_OP})\s+)?{_VALUE}", re.IGNORECASE)
    return has_value, dated, empty_after, empty_before, named


def find_condition(question: str, names: Iterable[str], date_names: Iterable[str] = (),
                   today: date | None = None) -> ColumnCondition | None:
    """The first column condition in the question, for these column names (see `column_names`; `date_names` are the
    date columns among them), or None.

    A condition is a column after "where", "with", "having"... with an optional comparison and a value ("where TAC
    ID is 41201", "with freq band 1800"); "count of <column> column" (records with a value in it); an empty value
    ("without site id", "where site id is blank"); or a date ("created after 1 Dec 2025", "where last updated date is
    before 2025-12-01"). "where <words> is <value>" is a condition even when no column has those words, so the chat can
    say the report has no such column.
    """
    today = today or date.today()
    names = tuple(sorted({_norm(n) for n in names if n}))
    if names:
        has_value, dated, empty_after, empty_before, named = _patterns(names, tuple(sorted({_norm(n) for n in date_names})))
        m = has_value.search(question)
        if m:  # "count of" stays in the question: it still asks how many
            said = "nn" if m.group("nn") else "nn2"
            return ColumnCondition(_norm(m.group(said)), "IS_NOT_EMPTY", None, m.start(said), m.end())
        m = dated.search(question)
        if m:
            return _date_condition(_norm(m.group("col")), m, today)
        m = _DATE_WORD.search(question)
        if m:
            said = "created date" if m.group("dw").lower() in ("created", "added") else "last updated date"
            return _date_condition(said, m, today)
        m = empty_after.search(question)
        if m:
            filled = re.fullmatch(_FILLED, m.group("state"), re.IGNORECASE)
            return ColumnCondition(_norm(m.group("col")), "IS_NOT_EMPTY" if filled else "IS_EMPTY", None,
                                   m.start(), m.end())
        m = empty_before.search(question)
        if m:
            return ColumnCondition(_norm(m.group("col")), "IS_EMPTY", None, m.start(), m.end())
        for m in named.finditer(question):
            value = _value(m)
            said_op = any(m.group(name) for name, _ in _OPS)
            # "with freq band 1800": with no comparison word the value needs a digit or quotes ("with lat long")
            if value is not None and (said_op or m.group("val")[0] in "\"'" or any(ch.isdigit() for ch in value)):
                return ColumnCondition(_norm(m.group("col")), _op(m), value, m.start(), m.end())
    m = _UNKNOWN.search(question)
    if m and _value(m) is not None and _norm(m.group("col")) not in _FILTER_WORDS:
        return ColumnCondition(_norm(m.group("col")), _op(m), _value(m), m.start(), m.end())
    return None


def _blank(text: str, cond: ColumnCondition) -> str:
    return text[:cond.start] + " " * (cond.end - cond.start) + text[cond.end:]  # same length: the places stay


def find_conditions(question: str, names: Iterable[str], date_names: Iterable[str] = (),
                    today: date | None = None) -> list[ColumnCondition]:
    """Every column condition in the question (see `find_condition`); NETIQ applies them all together. After one
    condition, "and" or "," starts the next without its own "where": "where TAC ID is 41201 and admin status is
    LOCKED", "created after 1 Dec 2025 and without site id". Places are in the question as asked."""
    found: list[ColumnCondition] = []
    text = question
    cond = find_condition(text, names, date_names, today)
    while cond is not None:
        found.append(cond)
        text = _blank(text, cond)
        cond = None
        m = _NEXT.match(text, found[-1].end)
        nxt = find_condition(_PROBE + text[m.end():], names, date_names, today) if m else None
        if nxt is not None and nxt.start <= len(_PROBE):  # it starts right after the "and"
            cond = replace(nxt, start=m.start(), end=nxt.end + m.end() - len(_PROBE))
        else:  # another condition elsewhere in the question
            cond = find_condition(text, names, date_names, today)
    return found


def without(question: str, conds: Iterable[ColumnCondition]) -> str:
    """The question without its conditions, to choose the report: "how many 4G cells in Bihar"."""
    for cond in conds:
        question = _blank(question, cond)
    return " ".join(question.split())


def report_column(definition: dict[str, Any], cond: ColumnCondition) -> dict[str, Any] | None:
    """The report's column the condition names, or None when the report has no such column."""
    field = column_names(definition.get("columns") or []).get(cond.said)
    return next((c for c in definition["columns"] if c["dto_accessor"] == field), None) if field else None


@lru_cache(maxsize=1)
def _all_columns() -> tuple[dict[str, Any], ...]:
    from src.settings.loader import load_catalog_config, load_report_definition

    columns: list[dict[str, Any]] = []
    for rep in load_catalog_config().get("reports", []):
        try:
            columns += load_report_definition(rep["id"]).get("columns") or []
        except Exception:  # noqa: BLE001 - a report without a file has no columns to name
            continue
    return tuple(columns)


@lru_cache(maxsize=1)
def all_column_names() -> tuple[str, ...]:
    """Every column name of every report in the catalog: a condition is found before the report is chosen."""
    return tuple(sorted(column_names(_all_columns())))


@lru_cache(maxsize=1)
def all_date_names() -> tuple[str, ...]:
    """The names of every report's date columns ("created date")."""
    return tuple(sorted(column_names(c for c in _all_columns() if is_date(c))))
