"""Column conditions in a question: "where TAC ID is 41201", "with EARFCN DL above 1000", "count of site id column",
"created after 1 Dec 2025", "where site id is empty".

NETIQ's report APIs filter by a column themselves (the request's `columns`: key, operator, value or fromDate/toDate)
and send the total of every matching record, not one page. NETIQ skips a key it doesn't know without saying so and then
sends the unfiltered total, so a report applies a condition only to the columns in its `api.column_filters` (the keys
NETIQ's filter reads, from NETIQ's code), and only once the live check has proved NETIQ applies every one of them
(`api.column_filter: true`, written by scripts.verify_live_apis). Date columns are marked `data_type: TIMESTAMP`.

A column's name next to a value is a condition whatever words or signs are around them ("for BTS ID - BSC-1/BCF-6", "LAC=1837",
"BSC-1/BCF-6 as BTS ID"; `_free_condition`): the names come from the reports, so a new report's columns are read too. A value no
rule could place is found by `unplaced_value`, so the chat can say it instead of showing every record.

A date needs no column name ("cabinet report for 20 October 2026", "yesterday's cells"): the report's created date is
used, or its last-updated date when the question says "updated", "changed" or "modified" (`report_column`). The dates
NETIQ filters a report by are its `api.date_filters` ({reply field: NETIQ's key}); the client checks each one when asked.
"""
import calendar
import re
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Any, Iterable

from src.adapters.netiq_http.response_adapters import INDIA
from src.schemas.intent import CANONICAL_GEOGRAPHIC_CIRCLES
from src.session.identity import circles_in_text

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
_VALUE = r"(?P<val>\"[^\"]+\"|'[^']+'|[A-Za-z0-9][\w./:+-]*)"
_NOT_A_VALUE = {"in", "for", "of", "the", "a", "an", "and", "or", "is", "are", "with", "where", "circle", "column",
                "columns", "field", "value", "values", "report", "all", "any", "to", "from", "on", "at", "located",
                "present", "available", "missing", "there", "it", "them", "that", "this", "each", "every",
                "blank", "empty", "null", "none", "nil", "zero", "no", "not", "wrong", "invalid", "duplicate",
                "duplicates", "mismatch", "mismatched", "after", "before", "since", "between", "until", "till",
                "filled", "set", "given"}
_FILTERED_ALREADY = {"circle", "vendor", "technology", "nodeType"}  # NETIQ's own filters: not column conditions
_FILTER_WORDS = {"circle", "circle name", "vendor", "vendor name", "technology", "tech", "node type", "domain"}
# The same, when the question calls them a column ("eNodeB under the Node Type column"): then they are one -> their fields
_AS_COLUMN = {"vendor": {"vendor", "manufacturer"}, "vendor name": {"vendor", "manufacturer"}, "node type": {"nodetype"},
              "technology": {"technology", "supportedtechnology", "supportedtech"},
              "tech": {"technology", "supportedtechnology", "supportedtech"}}
# "how many LOCKED under the admin status column", "under the node type column total count of eNodeB" (QA's point 18, 24 Dec)
_COUNT_OF = r"(?:(?:total|exact|overall)\s+)?(?:(?:count|number|no\.?)\s+of|how\s+many|kitn[aei]|total|count)"
_WORDS = r"\"[^\"]+\"|'[^']+'|[A-Za-z0-9][\w./:&-]*(?:\s+[\w./:&-]+){0,2}?"
_THINGS = r"(?:records?|rows?|entries|values?|sites?|nodes?|cells?|cabinets?|boards?|links?|hops?|items?)"
_JOINING = {"in", "for", "of", "the", "a", "an", "and", "or", "with", "where", "circle", "column", "each", "every", "any", "all"}
_NOT_COUNTED = {"unique", "distinct", "different", "type", "types", "wise", "report", "reports", "circles", "name", "names", "total",
                "count", "number"}
# "where PCI is 100" with a column no report has: still a condition (the report can't apply it), never a plain total
_UNKNOWN = re.compile(rf"\b(?:where|whose)\s+(?:(?:the|a|an)\s+)?(?P<col>(?!(?:no|not)\s)[a-z][a-z0-9]*(?:\s+[a-z0-9]+){{0,2}}?)\s+"
                      rf"(?:{_OP})\s+{_VALUE}", re.IGNORECASE)
# "how many ABC under the flavour column", with a column no report has
_NEW_COL = r"(?:under|in|within)\s+(?:the\s+)?(?P<col>(?!(?:this|that|same|which|each|every|any|all|first|second|last|other)\s)[a-z]\w*(?:\s+\w+){0,2}?)\s+(?:column|field)\b"
_UNKNOWN_UNDER = (
    re.compile(rf"\b{_COUNT_OF}\s+(?:the\s+)?(?P<val>{_WORDS})\s+(?:(?:is|are|present|available|there|listed|shown)\s+)*{_NEW_COL}", re.IGNORECASE),
    re.compile(rf"\b(?P<at>{_NEW_COL})[\s,:-]*(?:(?:what|is|are|the|give|show|tell|me|provide|please)\s+)*{_COUNT_OF}\s+(?:the\s+)?"
               rf"(?P<val>{_WORDS})(?=\s*(?:$|[?.!,]|\b(?:in|for|of|from|under|on|at|and|where|with)\b))", re.IGNORECASE))
# Empty values, NETIQ's IS_EMPTY: null, blank, "NA", "N/A", "null" and "-"
_EMPTY = r"empty|blank|missing|null|not\s+(?:filled(?:\s+in)?|available|present|set|given)"
_FILLED = r"not\s+(?:empty|blank|null|missing)|filled(?:\s+in)?|present|available|set|given"

# "where flavour is not empty" with a column no report has
_UNKNOWN_EMPTY = re.compile(r"\b(?:where|whose)\s+(?:(?:the|a|an)\s+)?(?P<col>(?!(?:no|not)\s)[a-z][a-z0-9]*(?:\s+[a-z0-9]+){0,2}?)\s+"
                            r"(?:is|are)\s+(?P<no>not\s+)?(?P<state>empty|blank|null|filled)\b", re.IGNORECASE)

# Dates as questions write them: 2025-12-01, 01/12/2025 (day first), 1 Dec 2025, 1-Dec-25, Dec 1, 2025, today, kal
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MON = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?"
        r"|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?")
_D = r"\d{1,2}(?:st|nd|rd|th)?"
_Y = r"(?:19|20)\d\d"
_WORD_DAYS = {"today": 0, "aaj": 0, "yesterday": 1, "kal": 1, "day before yesterday": 2, "parso": 2, "parson": 2}
_DAY = (rf"(?:\d{{4}}[-/.]\d{{1,2}}[-/.]\d{{1,2}}|\d{{1,2}}[-/]\d{{1,2}}[-/](?:\d{{4}}|\d\d)|\d{{1,2}}\.\d{{1,2}}\.\d{{4}}"
        rf"|{_D}[\s-]*(?:of\s+)?{_MON}(?:[,\s-]+{_Y}|-\d\d|\s*'\d\d)?|{_MON}[\s-]+{_D}(?:,?\s+{_Y})?"
        r"|day\s+before\s+yesterday|today|yesterday|aaj|kal|parson?)")
_MONTH = rf"{_MON}[\s,'-]*{_Y}"
_NUMBERS = {w: n for n, ws in {1: "one ek", 2: "two do", 3: "three teen", 4: "four char", 5: "five", 6: "six", 7: "seven",
                               8: "eight", 9: "nine", 10: "ten", 12: "twelve", 14: "fourteen", 15: "fifteen",
                               20: "twenty", 30: "thirty", 60: "sixty", 90: "ninety"}.items() for w in ws.split()}
# "last 7 days", "past 2 weeks", "last month", Hinglish "pichle hafte": counted back from today (configs/business_rules)
_UNIT = r"(?:hours?|hrs?|days?|din|weeks?|haft\w*|months?|mahin\w*|years?|saal)"
_LAST = (rf"(?:(?:last|past|previous|pich+l\w+)\s*(?:(?:\d+|{'|'.join(_NUMBERS)})\s*)?{_UNIT}"
         r"|(?:(?:last|past)\s+)?(?:[17]|\d{2,3})d\b)")  # "30d"; "3d" is a map
_THIS = r"(?:(?:this|current)\s+(?:week|month|year)|(?:this|is)\s+(?:haft\w*|mahin\w*|saal))(?!\s*-?\s*wise)"
_UNIT_DAYS = {"d": 1, "w": 7, "m": 30, "y": 365, "s": 365}
_OPS_BEFORE = {"AFTER": r"after|later\s+than", "SINCE": r"since|(?:starting\s+)?from|on\s+or\s+after",
               "BEFORE": r"before|earlier\s+than|prior\s+to",
               "TILL": r"till|until|up\s?to|on\s+or\s+before|as\s+(?:of|on)",
               "ON": r"on|in|for|of|during|dated|within|over"}
# Hinglish says it after the date: "20 oct ke baad", "20 oct se", "20 oct tak", "20 oct ka data"
_OPS_AFTER = {"AFTER": r"ke\s+baad", "BEFORE": r"se\s+pa?e?hle", "TILL": r"tak", "SINCE": r"se|onwards?",
              "ON": r"ke\s+liye|ka|ki|ke|ko|wal[aei]"}


def _any_op(ops: dict[str, str], tag: str) -> str:
    # "on or after" before "on": the longer words first
    return "|".join(f"(?P<{tag}{op}>{ops[op]})" for op in sorted(ops, key=lambda o: o == "ON"))


_START, _END = r"(?<![\w./:'-])", r"(?:['\u2019]s)?(?![\w/-]|[.:]\d)"
_WHEN = re.compile(rf"{_START}(?:(?:{_any_op(_OPS_BEFORE, 'b')})\s+)?(?:the\s+)?(?:(?:date|day|month|year)\s+(?:(?:of|is)\s+)?)?"
                   rf"(?:(?P<day>{_DAY})|(?P<last>{_LAST})|(?P<this>{_THIS})|(?P<month>{_MONTH})|(?P<mon>{_MON})|(?P<year>{_Y}))"
                   rf"{_END}(?:\s+(?:{_any_op(_OPS_AFTER, 'a')})\b)?", re.IGNORECASE)
# "from 1 Oct to 20 Oct", "1-20 Oct 2026", "20 oct se 25 oct tak"; "20 and 21 Oct" is a list unless it says "between"
_FROM_TO = re.compile(rf"{_START}(?P<lead>(?:(?:between|from|for|in|of|on|during|the|dated)\s+)*)(?P<more>(?:{_D}\s*,\s*)+)?"
                      # "1-20 Oct": a day alone only before another day, so "20-Oct-26" stays one day
                      rf"(?P<d1>{_DAY}|{_MONTH}|{_MON}|{_D}(?=\W*(?:[a-z]{{2,5}}\W+)?\d{{1,2}}(?:st|nd|rd|th)?[\s-]*(?:of\s+)?{_MON}))"
                      rf"(?:['\u2019]s)?\s*(?:(?P<to>\bto\b|\btill\b|\buntil\b|\bse\b|-|\u2013)"
                      rf"|(?P<list>\band\b|&|,|\bor\b|\baur\b|\bya\b))\s*(?P<d2>{_DAY}|{_MONTH}|{_MON}){_END}(?:\s+tak\b)?",
                      re.IGNORECASE)
_SO_FAR = re.compile(r"\b(?:as\s+(?:of|on)|till|until|up\s?to|aaj)\s+(?:date|now|today|tak)\b|\bso\s+far\b|\bab\s+tak\b", re.IGNORECASE)
# "20 octber 2026": looks like a date and isn't one
_ODD_DATE = re.compile(rf"{_START}\d{{1,2}}\s*(?:st|nd|rd|th)?\s*[a-z]{{3,10}},?\s+20[1-3]\d\b", re.IGNORECASE)
# "Oct 1-20": read as 1 Oct, its end would be lost
_ODD_RANGE = re.compile(rf"{_START}{_MON}\s+{_D}\s*(?:-|\u2013|\bto\b|\band\b|,)\s*{_D}(?![\w-])(?:,?\s+{_Y})?", re.IGNORECASE)
# "... where TAC ID is 41201 and admin status is LOCKED": after one condition, "and" or "," starts the next one
_NEXT = re.compile(r"\s*(?:(?:,\s*)?(?:and|&)\s+|,\s*)(?:also\s+)?", re.IGNORECASE)
_PROBE = "where "

# ---- a column's name next to its value, in any wording (30 Dec)
_LEAD = (r"(?:where|whose|with|having|has|have|for|of|by|under|on|in|at|from|jisk[aei]|jink[aei]|the|a|an|belong(?:s|ing)?\s+to|"
         r"filter(?:ed)?(?:\s+(?:by|on))?|matching)\s+")
_LEAST = r"at\s*least|at\s*most|>=|<="  # NETIQ has only "more than" and "less than": said, not dropped
_SIGN = rf"{_LEAST}|!=|<>|<|>|[=:~#\u2013\u2014\u2192]+>?|-+>?"
_SAID_OP = "|".join(words.removesuffix("|of|as") for _, words in _OPS) + "|as"  # not "of": "site id of 4G cells"
_FREE_VALUE = r"(?P<val>\"[^\"]+\"|'[^']+'|-?\d[\w./:+-]*|[A-Za-z][\w./:&-]*)"
_ID_LIKE = r"(?=[\w./:-]*\d)(?=[\w./:-]*[A-Za-z_/.-])[\w./:-]{5,}"  # a value that can stand before its column
# Names that count or are ordinary words: a number next to them isn't their value ("total links 5", "from 1", "2g cells 1800")
_NO_VALUE_NAME = re.compile(r"(?:cells?|sites?|nodes?|links?|boards?|records?|services?|issues?|errors?|changes|deviations|attributes|params)(?:[245]g)?"
                            r"|(?:.* )?(?:cells|sites|nodes|links|boards|records|services|issues|errors|changes|deviations|attributes|params)(?:[245]g)?"
                            r"|[245] g|report .*|site ?[12ab]|to|from|date|count|value|range|title|section|bts|sran|enodeb|gnodeb|"
                            r"history|hops|change|high severity|low severity|medium severity")
_NEEDS_A_SIGN = re.compile(r"(?!(?:port|slot|shelf|lac|rac|cgi|mcc|mnc|ems|lat|lon|bcch|freq2g|earfcn|latitude|longitude|frequency|modulation|"
                           r"subnet|vlan\d?|odu\d)$)[a-z]+")  # "status 5", "type 2" say too little; "status = 5" is clear
_SIGNED = re.compile(r"\b(?:rss|rsl|lat|lon|latitude|longitude|power)\b")
_NOT_AN_ID = re.compile(r"(?:(?:[2-5]g|nr|lte|mw|ubr|ran|and|or)[/_-]?)+|\d+(?:st|nd|rd|th|d|h|days?|weeks?|months?|hrs?|gb|mb|mbps|gbps|[gmk]hz|qam|km|m|k)",
                        re.IGNORECASE)
_STATE_NAME = re.compile(r"\b(?:status|state|severity|enabled|active|flag|risk)$")
_STATES = frozenset("""locked unlocked enabled disabled active inactive up down yes no true false high medium low critical major minor pending
open closed verified unverified failed passed matched unmatched used unused reusable""".split())
_ASKS_MEANING = re.compile(r"\b(?:mean\w*|matlab|what\s+(?:happens|if)|why|explain|difference|kyu\w*)\b", re.IGNORECASE)
_LEFT_VALUE = re.compile(r"(?<![\w./:-])(?=[\w./:-]*[A-Za-z])(?=(?:[\w./:-]*\d){2})[\w./:-]{5,}[\w]")
# "PCI = 100", "PCI 100": a name that is no report's column
_LEFT_PAIR = re.compile(r"\b(?P<name>[A-Za-z]\w*)\s*(?:[<>]=?|!=|=+)\s*(?P<v1>-?\w[\w./-]*)|"
                        r"\b(?!(?:TOP|LAST|FIRST|BOTTOM|NEXT|PAGE|ONLY|THE|AND|FOR)\b)(?P<caps>[A-Z]{3,})\s+(?P<v2>\d{2,})\b(?![-/.:]\d)")
_LEFT_NUMBER = re.compile(r"(?:\bor|\bya|\baur|\band|,)\s+(?!(?:19|20)\d\d\b)(\d{3,})\s*(?=$|[?.!,]|(?:in|for|of|ka|ke|ki|and|or)\b)", re.IGNORECASE)
# "created after ...", "last updated before ...": the record's created / last-updated date
_DATE_WORD = re.compile(r"\b(?:last\s+)?(?P<dw>created|added|updated|modified|changed)(?:\s+(?:date|column|field))*"
                        r"\s+(?:(?:is|was|were|are)\s+)?", re.IGNORECASE)
# Which date the question is about when it names no column
_SAYS_UPDATED = re.compile(r"\b(?:updat\w+|modif\w+|changed|refresh\w*)\b", re.IGNORECASE)
_SAYS_CREATED = re.compile(r"\b(?:creat(?:ed|ion)|inserted|insert\s+date)\b", re.IGNORECASE)
CREATED, UPDATED, ANY_DATE = "created date", "last updated date", "date"
_CREATED_NAME = re.compile(r"creat|insert|first|added|detect|discover", re.IGNORECASE)
_UPDATED_NAME = re.compile(r"updat|modif", re.IGNORECASE)

@dataclass(frozen=True)
class ColumnCondition:
    said: str  # the column as the question names it, in lower case: "tac id"
    operator: str  # NETIQ's: EQUALS, NOT_EQUALS, CONTAINS, GREATER_THAN, LESS_THAN, IS_EMPTY, IS_NOT_EMPTY, AFTER,
    #                BEFORE, BETWEEN; or BAD_DATE (a date the chat can't read, in `value`), MANY_DATES (several days
    #                that are no range, in `value`), SO_FAR ("as of today": every record, no condition), SEARCH (an ID)
    value: str | None  # None for IS_EMPTY / IS_NOT_EMPTY; yyyy-mm-dd for dates (BETWEEN: the first day)
    start: int  # where the condition is in the question: every step reads the question without it
    end: int
    to_value: str | None = None  # BETWEEN: the last day
    dated: bool = False  # it gives a date; `said` is then the column's name, CREATED, UPDATED or ANY_DATE
    also: tuple[int, int] | None = None  # the column's own words elsewhere: "under created date column ... of 20 Oct"


def is_date(column: dict[str, Any]) -> bool:
    return str(column.get("data_type") or "").upper() in DATE_TYPES


# IDs written without "site" or "node". NETIQ's own end in the circle ("BSPAT-12_BR", "42326_DL", "10.119.22.41_BR") or
# are the vendor's ("MRBTS-123456") or start with a state ("BH-BHI04"); people also write circle + number ("MP7788").
_CIRCLE = "|".join(sorted(CANONICAL_GEOGRAPHIC_CIRCLES | {"KA", "UP"}))
_ID_ALONE = re.compile(rf"(?<![\w./-])(?:(?=[\w.-]*\d[\w.-]*\d)[\w.-]+_(?:{_CIRCLE})|[A-Z]{{1,3}}BTS-\d+|[A-Z]{{2}}-[A-Z]{{2,}}\d{{2,}}"
                       rf"|(?:{_CIRCLE})\d{{3,}}(?:_\w+)*)(?![\w-])", re.IGNORECASE)
_ID_NAMED = re.compile(r"\b(site|node|cell)(?:[\s_]*id)?\s*[:=#]?\s*(?=[\w-]*\d)([A-Z0-9][\w-]{4,})(?![\w.-])", re.IGNORECASE)


def find_ids(question: str) -> list[ColumnCondition]:
    """The site, node and cell IDs in a question, for NETIQ's own search box (operator SEARCH, `said` = the kind of ID).
    Their words stay in the question: a report that looks one site up reads the ID from it."""
    named = {m[2]: m[1].lower() for m in _ID_NAMED.finditer(question)}
    alone = {m[0]: "node" if re.search(r"BTS-\d|^\d+\.\d+\.", m[0], re.IGNORECASE) else
             "cell" if re.search(r"_[LGNUW]\d{3,4}(?:_|$)", m[0], re.IGNORECASE) else "site"
             for m in _ID_ALONE.finditer(question)}
    return [ColumnCondition(kind, "SEARCH", value, 0, 0) for value, kind in {**alone, **named}.items()]


def kind_of_id(cond: ColumnCondition) -> str | None:
    """site, node or cell when the condition is an ID: "MP7788", "where site id is PB1234"."""
    if cond.operator == "SEARCH":
        return cond.said
    m = re.fullmatch(r"(site|node|cell)(?: id)?", cond.said)
    return m[1] if m and cond.operator == "EQUALS" and find_ids(f"{m[1]} {cond.value}") else None


def id_filter(definition: dict[str, Any], kind: str, value: str) -> dict[str, Any] | None:
    """An ID as kept with the answer: NETIQ's search box when it finds this kind of ID on the report (the client sends it
    as `filters.search`), else the report's own ID column; None when NETIQ can't look it up there."""
    api = definition.get("api") or {}
    f = {"operator": "CONTAINS", "value": value, "date": False, "id": True}
    if kind in (api.get("search_finds") or []):
        return {"key": "search", "field": "search", "header": "ID or name", **f}
    key = (api.get("id_columns") or {}).get(kind)
    if not key:
        return None
    field = next((c["dto_accessor"] for c in definition.get("columns") or []
                  if str(c.get("dto_accessor") or "").replace("_", "").lower() == key.lower()), key)
    return {"key": key, "field": field, "header": f"{kind.title()} ID", **f}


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


def describe_date(cond: ColumnCondition) -> str:
    """A date before its report is known: "for 20 Oct 2026", "from 1 Oct 2026 to 20 Oct 2026"."""
    if cond.operator == "BETWEEN":
        return f"from {_day(cond.value)} to {_day(cond.to_value)}"
    return {"AFTER": "from {} on", "BEFORE": "before {}"}.get(cond.operator, "for {}").format(_day(cond.value))


def is_today(cond: ColumnCondition) -> bool:
    return cond.dated and cond.operator == "EQUALS" and cond.value == india_today().isoformat()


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
            full = re.sub(r"\bsw\b", "software", re.sub(r"\bhw\b", "hardware", name))
            for said in {name, full} - {"", *_FILTER_WORDS}:  # "Circle Name" in a report: still NETIQ's circle filter
                names.setdefault(said, field)
    return names


def india_today() -> date:
    return datetime.now(INDIA).date()


def _last_such(day: int, month: int, today: date) -> date:
    """No year said: the last such day, not a future one."""
    d = date(today.year, month, day)
    return d.replace(year=d.year - 1) if d > today else d


def parse_date(text: str, today: date, year: int | None = None) -> date | None:
    """The day a question means, or None when it isn't a real day ("31 Feb"). No year: `year`, or the last such day."""
    t = " ".join(text.lower().split())
    if t in _WORD_DAYS:
        return today - timedelta(days=_WORD_DAYS[t])
    try:
        if m := re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", t):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", t):
            day, mon, y = int(m[1]), int(m[2]), int(m[3]) + (2000 if len(m[3]) == 2 else 0)
            return date(y, day, mon) if mon > 12 >= day else date(y, mon, day)  # 10/20/2026 can only be 20 Oct
        mon = re.search(r"[a-z]{3,}", re.sub(r"(?<=\d)(?:st|nd|rd|th)|\bof\b", " ", t))
        numbers = re.findall(r"\d+", t)
        if not mon or not numbers:
            return None
        month, day = _MONTHS.index(mon[0][:3]) + 1, int(numbers[0])
        said = int(numbers[1]) + (2000 if len(numbers[1]) == 2 else 0) if len(numbers) > 1 else year
        return date(said, month, day) if said else _last_such(day, month, today)
    except ValueError:
        return None


def _year_said(text: str) -> int | None:
    m = re.search(rf"\b{_Y}\b", text)
    return int(m[0]) if m else None


def _month_span(text: str, today: date, year: int | None = None) -> tuple[date, date]:
    mon = _MONTHS.index(re.search(r"[a-z]{3}", text.lower())[0]) + 1
    first = date(_year_said(text) or year or _last_such(1, mon, today).year, mon, 1)
    return first, first.replace(day=calendar.monthrange(first.year, mon)[1])


def _span(text: str, today: date, year: int | None = None) -> tuple[date, date] | None:
    """The first and last day of "20 Oct 2026" or "October 2026"; None when it isn't a real day."""
    if re.fullmatch(rf"{_MON}(?:[\s,'-]*{_Y})?", text.strip(), re.IGNORECASE):
        return _month_span(text, today, year)
    d = parse_date(text, today, year)
    return (d, d) if d else None


def _last_first_day(text: str, today: date) -> date:
    """The first day of "last 7 days" (today and the 6 days before), "last month", "this week"."""
    t = text.lower()
    n = re.search(r"\d+", t)
    count = int(n[0]) if n else next((_NUMBERS[w] for w in t.split() if w in _NUMBERS), 1)
    unit = re.search(rf"(?:{_UNIT}|d)\s*$", t)[0]
    if re.match(r"(?:hou|hr)", unit):
        return today - timedelta(days=-(-count // 24))
    # "haft..." is a week in Hinglish; the other units start with their own letter
    return today - timedelta(days=max(count, 1) * (7 if unit.startswith("h") else _UNIT_DAYS[unit[0]]) - 1)


def _this_first_day(text: str, today: date) -> date:
    unit = text.lower().split()[-1]
    if unit[0] in "wh":
        return today - timedelta(days=today.weekday())
    return today.replace(day=1) if unit[0] == "m" else today.replace(month=1, day=1)


def _range(m: re.Match, today: date) -> tuple[str, str, str | None]:
    """The operator and dates of "from 1 Oct to 20 Oct 2025": a side without a year takes the other side's."""
    one, two = m.group("d1"), m.group("d2")
    y1, y2 = _year_said(one), _year_said(two)
    last = _span(two, today, y1)
    if last is None:
        return "BAD_DATE", two, None
    if re.fullmatch(_D, one, re.IGNORECASE):  # "1 to 20 Oct": the same month, or the one before ("25 to 5 Nov")
        day, month = int(re.match(r"\d+", one)[0]), last[0]
        if day > month.day:
            month = month.replace(day=1) - timedelta(days=1)
        try:
            first = (month.replace(day=day),) * 2
        except ValueError:
            return "BAD_DATE", one, None
    else:
        first = _span(one, today, y2 or last[0].year)
    if first is None:
        return "BAD_DATE", one, None
    if first[0] > last[1]:
        if y1 and y2:
            first, last = last, first
        elif y1:  # "25 Dec 2025 to 5 Jan"
            last = tuple(d.replace(year=d.year + 1) for d in last)
        elif first[0].month != 2 or first[0].day != 29:  # "25 Dec to 5 Jan 2026"
            first = tuple(d.replace(year=d.year - 1) for d in first)
    if m.group("more") or (m.group("list") and "between" not in m.group("lead").lower()
                           and (last[0] - first[1]).days != 1):
        return "MANY_DATES", " ".join(m.group(0).split()), None
    return "BETWEEN", first[0].isoformat(), last[1].isoformat()


def _when(m: re.Match, today: date) -> tuple[str, str | None, str | None]:
    """The operator and dates of one date or period, as NETIQ applies them: AFTER is "from the start of that day"."""
    op = next((k for tag, ops in (("b", _OPS_BEFORE), ("a", _OPS_AFTER)) for k in ops if m.group(tag + k)), "ON")
    if m.group("last") or m.group("this"):  # up to today
        first = _last_first_day(m.group("last"), today) if m.group("last") else _this_first_day(m.group("this"), today)
        if m.group("bBEFORE") or m.group("aBEFORE"):
            return "BEFORE", first.isoformat(), None
        return "AFTER", first.isoformat(), None
    if m.group("year"):
        span = date(int(m.group("year")), 1, 1), date(int(m.group("year")), 12, 31)
    else:
        text = m.group("day") or m.group("month") or m.group("mon")
        span = _span(text, today)
        if span is None:
            return "BAD_DATE", text, None
    first, last = span
    if op == "AFTER":
        return "AFTER", (last + timedelta(days=1)).isoformat(), None
    if op == "SINCE":
        return "AFTER", first.isoformat(), None
    if op == "BEFORE":
        return "BEFORE", first.isoformat(), None
    if op == "TILL":
        return "BEFORE", (last + timedelta(days=1)).isoformat(), None
    return ("EQUALS", first.isoformat(), None) if first == last else ("BETWEEN", first.isoformat(), last.isoformat())


def _date_at(text: str, pos: int, today: date) -> tuple[tuple[str, str | None, str | None], int] | None:
    """The date that starts at `pos` (right after a column's name), and where it ends."""
    if m := _FROM_TO.match(text, pos):
        return _range(m, today), m.end()
    if m := _WHEN.match(text, pos):
        return _when(m, today), m.end()
    return None


def _bare_date(question: str, date_names: re.Pattern, today: date) -> ColumnCondition | None:
    """A date with no column name before it: "for 20 October 2026", "yesterday's", "last 7 days"."""
    if m := _SO_FAR.search(question):
        return ColumnCondition(ANY_DATE, "SO_FAR", None, m.start(), m.end())
    if m := _ODD_RANGE.search(question):
        return ColumnCondition(ANY_DATE, "BAD_DATE", m[0], m.start(), m.end(), dated=True)
    found = _FROM_TO.search(question)
    if found:
        when = _range(found, today)
    else:
        # a month or a year alone needs "in", "for", "since"...: "cells may be locked", "EARFCN 2050"
        found = next((m for m in _WHEN.finditer(question) if not (m.group("mon") or m.group("year"))
                      or any(m.group("b" + op) for op in _OPS_BEFORE)
                      or re.match(r"(?:the\s+)?(?:month|year)\b", m.group(0), re.IGNORECASE)), None)
        # "1/2/10" is a board's slot as often as a day: a two-digit year needs "on", "for"...
        if found and re.fullmatch(r"\d{1,2}[-/]\d{1,2}[-/]\d\d", found.group("day") or "") \
                and not any(found.group("b" + op) for op in _OPS_BEFORE):
            found = None
        if found is None:
            odd = _ODD_DATE.search(question)
            return ColumnCondition(ANY_DATE, "BAD_DATE", odd[0], odd.start(), odd.end(), dated=True) if odd else None
        when = _when(found, today)
    rest = question[:found.start()] + " " * (found.end() - found.start()) + question[found.end():]
    named = date_names.search(rest)
    said = _norm(named.group("col")) if named else (UPDATED if _SAYS_UPDATED.search(rest) and not _SAYS_CREATED.search(rest)
                                                    else CREATED if _SAYS_CREATED.search(rest) else ANY_DATE)
    return ColumnCondition(said, when[0], when[1], found.start(), found.end(), when[2], True,
                           named.span() if named else None)


def _value(m: re.Match) -> str | None:
    v = m.group("val")
    if v[0] in "\"'":
        return v[1:-1].strip() or None
    return None if v.lower() in _NOT_A_VALUE else v


def _op(m: re.Match) -> str:
    return next((name for name, _ in _OPS if m.group(name)), "EQUALS")


def _counted_value(text: str, col: str) -> str | None:
    """The value in "count of <text> under the <col> column": "LOCKED cells" is LOCKED; None for "records", "each vendor"."""
    if text[0] in "\"'":
        return text[1:-1].strip() or None
    text = re.sub(rf"\s+{_THINGS}$|^(?:the|all)\s+", "", text.strip(), flags=re.IGNORECASE)
    words = set(_norm(text).split())
    if words & (_NOT_COUNTED | _JOINING) or words <= _NOT_A_VALUE or words <= {w + s for w in col.split() for s in ("", "s")} or re.fullmatch(
            _THINGS, text, re.IGNORECASE):
        return None
    return text


def _alts(names: tuple[str, ...]) -> str:
    return "|".join(r"[\s_-]+".join(map(re.escape, n.split())) for n in sorted(names, key=len, reverse=True)) or "(?!)"


@lru_cache(maxsize=512)
def _patterns(names: tuple[str, ...], date_names: tuple[str, ...]) -> tuple[re.Pattern, ...]:
    alts, dates = _alts(names), _alts(date_names)
    has_value = re.compile(rf"\b(?:count\s+of\s+(?:the\s+)?(?P<nn>{alts})\s+(?:columns?|fields?|values?)\b|"
                           rf"how\s+many\s+(?P<nn2>{alts})\s+values\b)", re.IGNORECASE)
    # "where created date is ..."; a date after any other column too ("where site id is after 1 Dec 2025"): refused later
    dated = re.compile(rf"\b{_MARKER}(?P<col>{dates}|{alts}|date|day)(?:\s+(?:column|field))?\s+(?:(?:is|was|were|are)\s+)?",
                       re.IGNORECASE)
    date_named = re.compile(rf"\b(?:(?:in|under|by|as\s+per|using|on|with|from|based\s+on)\s+)?(?:the\s+)?(?P<col>{dates})"
                            r"(?:\s+(?:column|field))?\b", re.IGNORECASE)
    empty_after = re.compile(rf"\b{_MARKER}(?P<col>{alts})\s+(?:(?:is|are|was|were)\s+)?(?P<state>{_FILLED}|{_EMPTY})\b",
                             re.IGNORECASE)
    empty_before = re.compile(rf"(?:(?<=\w\s)(?:with|having|have|has)\s+(?:no|empty|blank|missing)\s+|"
                              rf"(?<=\w\s)without\s+(?:(?:a|an|the|any)\s+)?|(?<=\w\s)missing\s+|(?<=\w\s)(?:empty|blank|null)\s+"
                              rf"(?:(?:values?|records?|rows?|entries)\s+(?:in|under|of|for)\s+(?:the\s+)?)?)"
                              rf"(?!(?:records?|rows?|values?|data)\b)(?P<col>{_alts((*names, *_AS_COLUMN))})\b(?!\s+(?:reports?|inventory)\b)",
                              re.IGNORECASE)
    named = re.compile(rf"\b{_MARKER}(?P<col>{alts})\s+(?:(?:{_OP})\s+)?{_VALUE}", re.IGNORECASE)
    before, column = r"(?:under|in|within|from|of|for)\s+(?:the\s+)?", rf"(?P<col>{_alts((*names, *_AS_COLUMN))})\s+(?:column|field)\b"
    value_under = re.compile(rf"\b(?:{_COUNT_OF}|with|having|(?:show|list)(?:\s+(?:me|all|only|of))*)\s+(?:the\s+)?(?P<val>{_WORDS})\s+"
                             rf"(?:(?:is|are|present|available|there|listed|shown)\s+)*{before}{column}", re.IGNORECASE)
    under_value = re.compile(rf"\b(?P<at>(?:{before})?{column})(?:\s+(?:of|in)\s+[\w /-]{{1,40}}?\s+report\b)?[\s,:-]*(?:(?:me(?:in)?|what|is|are|the|give|show|tell|provide|please)\s+)*"
                             rf"{_COUNT_OF}\s+(?:the\s+)?(?P<val>{_WORDS})"
                             r"(?=\s*(?:$|[?.!,]|\b(?:in|for|of|from|under|on|at|and|where|with|hai|hain|ka|ki|ke)\b))", re.IGNORECASE)
    as_column = re.compile(rf"\bcount\s+of\s+(?:the\s+)?(?P<nn>{_alts(tuple(_AS_COLUMN))})\s+(?:column|field)\b", re.IGNORECASE)
    return has_value, dated, empty_after, empty_before, named, date_named, value_under, under_value, as_column


@lru_cache(maxsize=512)
def _free_patterns(names: tuple[str, ...]) -> tuple[re.Pattern, re.Pattern]:
    col = rf"(?P<col>{_alts(tuple(n for n in names if not _NO_VALUE_NAME.fullmatch(n)))})"
    after = re.compile(rf"(?:\b{_LEAD})*\b{col}(?:\s+(?:column|field|value|number)\b)?(?:\s+(?P<word>{_SAID_OP}|{_LEAST})\s+(?:[=:-]+\s+)?|"
                       rf"\s*(?P<sign>{_SIGN})\s*|\s+){_FREE_VALUE}", re.IGNORECASE)
    before = re.compile(rf"(?:\b{_LEAD})*(?<![\w./:-])(?P<val>{_ID_LIKE})\s+(?P<word>(?:(?:as|is|wal[aei]|the|[=:-]+)\s+)*){col}\b", re.IGNORECASE)
    return after, before


def _free_value(question: str, m: re.Match, col: str) -> str | None:
    """The value after a column's name, or None when the word there isn't one ("show cell name 4g", "site id report")."""
    said, sign, word = m.group("val"), m.group("sign") or "", m.group("word")
    if said[0] in "\"'":
        return said[1:-1].strip() or None
    v = said.rstrip(".,:;/-")
    if question[m.end("col"):m.start("val")] == "-" and _NEEDS_A_SIGN.fullmatch(col):
        return None  # "Severity-1": one word, not a sign
    if not v or v.lower() in _NOT_A_VALUE or _NOT_AN_ID.fullmatch(v) or _NEEDS_A_SIGN.fullmatch(col) and not (word or sign):
        return None
    if any(ch.isdigit() for ch in v):
        if re.match(r"\s+(?:records?|rows?|results?|entries|pages?)\b", question[m.end():], re.IGNORECASE):
            return None  # "LAC 10 records"
        return "-" + v if sign == "-" and question[m.start("val") - 1] == "-" and _SIGNED.search(col) else v
    if _ASKS_MEANING.search(question):
        return None
    if _STATE_NAME.search(col) and v.lower() in _STATES:
        return v
    if circles_in_text(v) or v.lower() in _column_words():
        return None
    return v if sign.strip("=:~") == "" and sign or v.isupper() and len(v) > 2 and question != question.upper() else None


def _free_condition(question: str, names: tuple[str, ...]) -> ColumnCondition | None:
    """The first column name with a value next to it: "LAC 1837", "BTS ID - BSC-1/BCF-6", "BSC-1/BCF-6 as BTS ID"."""
    after, before = _free_patterns(names)
    at = 0
    while m := after.search(question, at):
        col, value = _norm(m.group("col")), _free_value(question, m, _norm(m.group("col")))
        op = m.group("word") or m.group("sign") or "="
        if re.fullmatch(_LEAST, op, re.IGNORECASE):
            op = "AT_MOST" if op == "<=" or "most" in op.lower() else "AT_LEAST"
        else:
            op = next((name for name, words in _OPS if re.fullmatch(words, op, re.IGNORECASE)), "EQUALS")
        cond = value and ColumnCondition(col, op, value, m.start(), m.end())
        if cond and not (op == "EQUALS" and kind_of_id(cond)):  # "site id BR0456": NETIQ's own search box (`find_ids`)
            return cond
        at = m.start("val")
    for m in before.finditer(question):
        v = m.group("val").rstrip(".,:;/-")
        if not (_NOT_AN_ID.fullmatch(v) or _WHEN.fullmatch(v) or find_ids(v) and not m.group("word").strip()):
            return ColumnCondition(_norm(m.group("col")), "EQUALS", v, m.start(), m.end())
    return None


def unplaced_value(text: str) -> tuple[str | None, str] | None:
    """A value left in the question (without its conditions) that no rule could place, and the name before it if there is one:
    "2g cells for BSC-1/BCF-664", "LAC 1837 or 1838", "PCI 100". An answer without it would hold every record."""
    ids = {c.value for c in find_ids(text)}
    for m in _LEFT_VALUE.finditer(text):
        if not (_NOT_AN_ID.fullmatch(m[0]) or _WHEN.fullmatch(m[0]) or m[0] in ids or any(i in m[0] or m[0] in i for i in ids)):
            return None, m[0]
    if m := _LEFT_NUMBER.search(text):
        return None, m[1]
    m = _LEFT_PAIR.search(text)
    return (m["name"] or m["caps"], m["v1"] or m["v2"]) if m else None


def find_condition(question: str, names: Iterable[str], date_names: Iterable[str] = (),
                   today: date | None = None) -> ColumnCondition | None:
    """The first column condition in the question, for these column names (see `column_names`; `date_names` are the
    date columns among them), or None.

    A condition is a column after "where", "with", "having"... with an optional comparison and a value ("where TAC
    ID is 41201", "with freq band 1800"); "count of <column> column" (records with a value in it); an empty value
    ("without site id", "where site id is blank"); or a date, with its column ("created after 1 Dec 2025", "where last
    updated date is before 2025-12-01") or without one ("for 20 October 2026", "yesterday"). "where <words> is <value>" is a condition even when no column has those words, so the chat can
    say the report has no such column.
    """
    today = today or india_today()
    names = tuple(sorted({_norm(n) for n in names if n}))
    if names:
        dates = tuple(sorted({_norm(n) for n in date_names}))
        has_value, dated, empty_after, empty_before, named, date_named, value_under, under_value, as_column = _patterns(names, dates)
        for m in (*value_under.finditer(question), *under_value.finditer(question)):
            col = _norm(m.group("col"))
            value = _counted_value(m.group("val"), col) if col not in dates else None
            if value:  # the words "count of" stay in the question
                return ColumnCondition(col, "CONTAINS" if col in _AS_COLUMN and col != "node type" else "EQUALS", value,
                                       m.start("val"), m.end("val") if m.re is under_value else m.end(),
                                       also=m.span("at") if m.re is under_value else None)
        m = has_value.search(question) or as_column.search(question)
        if m:  # "count of" stays in the question: it still asks how many
            said = "nn" if m.group("nn") else "nn2"
            return ColumnCondition(_norm(m.group(said)), "IS_NOT_EMPTY", None, m.start(said), m.end())
        for m in (*dated.finditer(question), *_DATE_WORD.finditer(question)):
            at = _date_at(question, m.end(), today)
            if at is None:
                continue
            word = m.groupdict().get("dw")
            said = _norm(m.group("col")) if not word else CREATED if word.lower() in ("created", "added") else UPDATED
            (op, value, to), end = at
            # a value like "2026" or "1/2/25" after any other column is its value, not a day
            if not word and said not in (*dates, ANY_DATE, "day") and not re.search(rf"{_MON}|{_Y}[-/.]|[-/.]{_Y}",
                                                                                   question[m.end():end], re.IGNORECASE):
                continue
            return ColumnCondition(ANY_DATE if said == "day" else said, op, value, m.start(), end, to, True)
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
        if free := _free_condition(question, tuple(n for n in names if n not in dates)):
            return free
    m = _UNKNOWN_EMPTY.search(question)
    if m:
        empty = (m.group("state").lower() == "filled") == bool(m.group("no"))
        return ColumnCondition(_norm(m.group("col")), "IS_EMPTY" if empty else "IS_NOT_EMPTY", None, m.start(), m.end())
    m = _UNKNOWN.search(question)
    if m and _value(m) is not None and _norm(m.group("col")) not in _FILTER_WORDS:
        return ColumnCondition(_norm(m.group("col")), _op(m), _value(m), m.start(), m.end())
    dated_alone = _bare_date(question, date_named, today) if names else None
    if dated_alone:
        return dated_alone
    for m in filter(None, (words.search(question) for words in _UNKNOWN_UNDER)):
        if (value := _counted_value(m.group("val"), _norm(m.group("col")))) and _norm(m.group("col")) not in _FILTER_WORDS:
            at = m.span("at") if "at" in m.re.groupindex else None
            return ColumnCondition(_norm(m.group("col")), "EQUALS", value, m.start("val"), m.end("val") if at else m.end(), also=at)
    return None


def _blank(text: str, cond: ColumnCondition) -> str:
    for start, end in filter(None, ((cond.start, cond.end), cond.also)):
        text = text[:start] + " " * (end - start) + text[end:]  # same length: the places stay
    return text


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


def _date_kind(column: dict[str, Any]) -> str:
    name = f"{column.get('ui_header') or ''} {column.get('dto_accessor') or ''}"
    return UPDATED if _UPDATED_NAME.search(name) else CREATED if _CREATED_NAME.search(name) else ANY_DATE


def date_columns(definition: dict[str, Any]) -> list[dict[str, Any]]:
    """The report's date columns, the created date first and the last-updated date last."""
    order = (CREATED, ANY_DATE, UPDATED)
    return sorted((c for c in definition.get("columns") or [] if is_date(c)), key=lambda c: order.index(_date_kind(c)))


def report_column(definition: dict[str, Any], cond: ColumnCondition) -> dict[str, Any] | None:
    """The report's column the condition names, or None when the report has no such column. Reports name their dates in
    many ways (Created Date, Insert Date, Detected): "created" finds the report's own; no name at all, its first date."""
    field = column_names(definition.get("columns") or []).get(cond.said)
    if not field:  # "where vendor is empty", "eNodeB under the node type column": a column here, not NETIQ's own filter
        fields = _AS_COLUMN.get(cond.said, {cond.said})
        field = next((c["dto_accessor"] for c in definition.get("columns") or [] if c.get("dto_accessor")
                      and (c["dto_accessor"].lower() in fields or _norm(c.get("ui_header") or "") == cond.said)), None)
    if field:
        return next((c for c in definition["columns"] if c["dto_accessor"] == field), None)
    if not (cond.dated or cond.said in (CREATED, UPDATED)):
        return None
    kind = UPDATED if _UPDATED_NAME.search(cond.said) else CREATED if _CREATED_NAME.search(cond.said) else cond.said
    if kind == ANY_DATE and str(definition.get("id")).startswith("LEDGER_"):  # "decommissioned last week": NETIQ's own range
        kind = UPDATED
    dates = date_columns(definition)
    return next((c for c in dates if kind in (ANY_DATE, _date_kind(c))), None) or next(
        (c for c in dates if kind == UPDATED and "detected" in c["dto_accessor"].lower()), None)  # "changed": Detected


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
def _column_words() -> frozenset[str]:
    """The words of the columns' names and of the networks: capitals there are no value ("site id LAC", "node name RAN")."""
    return frozenset(w for n in all_column_names() for w in n.split()) - _STATES | {"ran", "mw", "ubr", "txn", "netiq", "ftth", "lte", "gsm", "sran"}


@lru_cache(maxsize=1)
def all_date_names() -> tuple[str, ...]:
    """The names of every report's date columns ("created date")."""
    return tuple(sorted(column_names(c for c in _all_columns() if is_date(c))))
