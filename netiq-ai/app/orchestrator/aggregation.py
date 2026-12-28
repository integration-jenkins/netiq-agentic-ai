"""Counting questions: "vendor wise MW nodes", "top 5 circles by ghost nodes", "compare 4G and 5G cells in Punjab",
"average hop capacity". The counting words are read here and taken out, so every other step (report, circle, dates, IDs,
permissions) reads the rest as any other question. The numbers come from src/tools/data_extraction/aggregation.py.
"""
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, timedelta
from functools import lru_cache
from typing import Any

import pandas as pd

from app.llms.column_conditions import _norm, all_column_names, is_date
from app.llms.report_selector import vs_in_report_name
from app.orchestrator.entities import _CANONICAL_VENDORS
from src.session.identity import circles_in_text
from src.tools.data_extraction.aggregation import BLANK, ONE_EACH, OTHER, rank, with_share

VENDORS = tuple(dict.fromkeys(_CANONICAL_VENDORS.values()))


@dataclass(frozen=True)
class Aggregation:
    by: tuple[str, ...] = ()  # the column to count by, as the question says it: "vendor", "node type", "circle"
    limit: int | None = None  # top N; 1 for "which vendor has the most"
    ascending: bool = False  # the fewest first
    distinct: bool = False  # "how many different vendors"
    figure: str | None = None  # "average hop capacity": the average, highest, lowest and sum of this column; with `by`,
    #                            "top 5 vendors by hop capacity": a ranking the chat can't do yet, and says so
    rows_by: str | None = None  # "top 10 links by capacity": the records themselves, ranked by this column
    versus: tuple[str, ...] = ()  # side by side: vendors, technologies, or ("circle",) for the circles the question names
    overall: bool = False  # "across all circles": only the total of the circles


PERIODS = ("day", "month")  # counted by the record's Created Date (or Updated Date)
_PERIOD_WORDS = [(re.compile(words, re.IGNORECASE), plain) for words, plain in (
    (r"(\b(?:count|group)\w*\b.*?)\s+by\s+(?:the\s+)?(?:(?:creat\w+|insert\w*|(?:last\s+)?updated?)\s+)?date\b", r"\1 day wise"),
    (r"\b(?:day|date|din)[\s-]*wise\b|\bday\s+(?:by|on)\s+day\b"
     r"|\bdaily\b(?=\s+(?:counts?|trends?|totals?|numbers?|split|break\s*-?\s*(?:up|down))\b)", "day wise"),
    (r"\b(?:month|mahin[ae])[\s-]*wise\b|\bmonth\s+(?:by|on|over)\s+month\b"
     r"|\bmonthly\b(?=\s+(?:counts?|trends?|totals?|numbers?|split|break\s*-?\s*(?:up|down))\b)", "month wise"),
    (r"\bhar\s+(?:din|roz)\b", "har day"), (r"\bhar\s+mahin[ae]\b", "har month"),
    (r"\bmahin[ae](?=\s+ke\s+(?:hisaab|hisab|anusar)\b)", "month"), (r"\bdin(?=\s+ke\s+(?:hisaab|hisab|anusar)\b)", "day"))]
_BY_PERIOD = re.compile(r"\b(?:day|month)\s+wise\b|\b(?:by|per|each|every|har|which)\s+(?:day|month)\b", re.IGNORECASE)
_WHICH_DATE = re.compile(r"\b(?:(?:were|was|are|got|being)\s+)?(?:created|updated|modified)\b(?!\s+date)", re.IGNORECASE)
# Other words for a column that NETIQ's reports name differently
_SAME = {"manufacturer": "vendor", "oem": "vendor", "make": "vendor", "supplier": "vendor", "vendor name": "vendor",
         "state": "circle", "region": "circle", "circle name": "circle", "telecom circle": "circle", "tech": "technology"}
# Dashboard columns that are names of the records themselves ("RAN Nodes"), and words that are no column to count by
_NOT_A_GROUP = re.compile(r"(?:.*\b)?(?:nodes|cells|sites|links|hops|ports|boards|records|total|count|issues|changes?)"
                          r"|from|added|date|label|title|value|removed|remarks?|history|tile")
_NUMBERS = {w: n for n, w in enumerate("one two three four five six seven eight nine ten".split(), 1)}
_N = rf"(?P<n>\d{{1,4}}|{'|'.join(_NUMBERS)})"
_LEAST = r"least|fewest|lowest|minimum|min|smallest|less|fewer|(?:sabse\s+)?kam"
_MOST = (rf"(?:the\s+)?(?:most|highest|maximum|max|largest|biggest|greatest|more|(?:sabse\s+)?(?:zy?ada|jy?ada)|(?P<least>{_LEAST}))"
         r"(?:\s+(?:number|count|no\.?|numbers|total)\s+of(?:\s+the)?)?")
_OF = r"(?:\s+(?:the\s+)?(?:number|count|no\.?|total(?:\s+number)?)\s+of)"
_AFTER = r"(?:\s+(?:counts?|split|break\s*-?\s*(?:up|down)|summary|distribution|totals?|numbers?|share|list)\b)?(?:\s+(?:of|for)\b(?:\s+the\b)?)?"
_SHARE = r"(?:split|share|break\s*-?\s*(?:up|down)|distribution|percentage|percent|proportion|ratio|mix|composition)"
_HOW_TO = re.compile(r"^\s*(?:please\s+)?(?:explain|describe|define|why|how\s+(?:do|does|did|to|can|is|are|should)|what\s+(?:does|do)\b"
                     r"|can\s+(?:i|we)|where\s+(?:is|do|can)|what\s+is\s+(?:an?|meant)\b)|\bmarket\s+share\b|\b(?:trends?|increases?d?|decreases?d?|growth|grew)\b"
                     r"|\bfilter\w*\s+(?:\w+\s+){0,4}?by\b", re.IGNORECASE)
_COUNTS = re.compile(rf"\b(?:how\s+many|counts?|number|total|kitn[aei]|{_SHARE})\b", re.IGNORECASE)
_COMPARE = re.compile(r"\b(?:compare|comparison|comparing)\b(?:\s+(?:of|between)\b)?(?:\s+the\b)?|\bdifference\s+between\b"
                      r"|\b(?:more|fewer|less|higher|lower|greater)\b(?=.*\bthan\b\s*(?!\d))", re.IGNORECASE)
_VERSUS = re.compile(r"\b(?:versus|vs\.?|than(?:\s+in)?)(?=\s)", re.IGNORECASE)
_JOIN = r"(?:\s*(?:,|/|&)\s*(?:and\s+)?|\s+(?:and|or|with|to|aur|against)\s+(?:the\s+)?)"
_TECH = {"2g": "2G", "3g": "3G", "4g": "4G", "5g": "5G", "bts": "2G", "enodeb": "4G", "gnodeb": "5G", "mw": "MW", "ubr": "UBR"}
_TYPE = r"(?:mw|microwave|ubr|urb|both|total|all(?!\s+(?:the\s+)?(?:circle|vendor|state|region|india)s?\b))"  # "urb": as typed by the QA team
_TYPES = re.compile(rf"(?:\b(?:for|of|with)\s+)?\b{_TYPE}(?:{_JOIN}{_TYPE})+\b", re.IGNORECASE)
_SEPARATELY = re.compile(r"\b(?:separately|individually|respectively|each)\b", re.IGNORECASE)
_DATA = re.compile(r"\b(node|cell|site|link|hop|board|port|cabinet|transceiver|ip|vlan)s?\b", re.IGNORECASE)
_FIGURE_WORDS = r"(?:capacity|distance|height|power|bandwidth|azimuth|tilt|rsl|frequency|spacing|speed)"


@lru_cache(maxsize=1)
def _patterns() -> dict[str, re.Pattern]:
    names = {n for n in all_column_names()
             if len(n) > 3 and not ONE_EACH.search(n.replace(" ", "")) and not _NOT_A_GROUP.fullmatch(n)}
    names |= {"vendor", "circle", "node type", "technology", "domain", "band", "capacity", "site", *PERIODS, *_SAME}
    # "vendors", "categories": the longest name first

    def either(words: set[str]) -> str:
        return "|".join(r"[\s_-]+".join(map(re.escape, n.split())) for n in sorted(words, key=len, reverse=True))

    alts, every = either(names), either(names | {n for n in all_column_names() if len(n) > 3})
    col, col2 = rf"(?P<by>{alts})(?:e?s)?", rf"(?P<by2>{alts})(?:e?s)?"
    two = rf"{col}(?:[\s-]*wise)?(?:\s*(?:,|&|and|aur)\s*{col2})?"
    ends = r"(?=\s*(?:$|[?.!,;]|(?:in|for|of|on|at|and|with|where|from|across|ke|ka|ki|me|mein|hai|as)\b))"
    texts = {
        "top_alone": rf"^\s*(?:(?:show|give|only|just|the|me)\s+)*(?:top|(?P<least>bottom|lowest|last))\s+{_N}\s*(?:only)?\s*[?.!]*$",
        "most_alone": rf"^\s*(?:and\s+|so\s+)?(?:which|who|kaun\s*sa|konsa)\s+(?:one\s+|vendor\s+|circle\s+)?(?:is|has|have)\s+{_MOST}\s*[?.!]*$",
        "top": (rf"\b(?:the\s+)?(?:(?:top|highest|(?P<low>bottom|lowest))\s+{_N}|top)\s+{col}\b"
                rf"(?:\s+(?:with|by|having|in\s+terms\s+of|based\s+on)\b(?:\s+{_MOST}|{_OF})?(?:\s+the\b)?)?"),
        "top_rows": rf"\b(?:the\s+)?(?:top|(?P<low>bottom|lowest))\s+{_N}\s+(?P<what>(?:\w+\s+){{1,9}}?)(?:by|with\s+(?:the\s+)?(?:highest|lowest))\s+"
                    rf"(?P<metric>{alts})\b",
        "which_most": rf"\b(?:which|what|kis|kaun\s*sa|konsa)\s+(?:{_N}\s+)?{col}\s+(?:has|have|had|having|with|contains?|holds?|me|mein|ke\s+paas)\s+{_MOST}\b",
        "with_most": rf"\b(?:the\s+)?{col}\s+(?:with|having)\s+{_MOST}\b",
        "distinct": (rf"\b(?:how\s+many|number\s+of|count(?:\s+of)?|list(?:\s+of)?|show|what\s+are|what|which|kitn[ei])\s+(?:the\s+)?(?:all\s+)?"
                     rf"(?:different|distinct|unique)\s+{col}\b(?:\s+(?:are|is)(?:\s+(?:there|present|deployed|used))?)?"),
        "which_are": (r"\b(?:which|what|how\s+many)\s+(?:all\s+)?(?P<by>vendor|manufacturer|oem|node\s+type|technology)s\s+(?:are|is|do\s+we\s+have|have)"
                      r"\b(?:\s+(?:there|present|deployed|used|available|installed))?"),
        "circles_have": r"\b(?:which|how\s+many)\s+(?P<by>circle)s\s+(?:have|has|contain)\b",
        "types": (r"\b(?:how\s+many|number\s+of|what|which|kitn[ei])\s+(?:are\s+the\s+)?(?:different\s+|distinct\s+)?(?P<kind>types?|models?|kinds?|categor(?:y|ies))\s+of\s+"
                  r"(?P<what>\w+?)(?P<s>s?)\b(?:\s+(?:are|is)(?:\s+(?:there|present|deployed|used))?)?"),
        "group": (rf"(?:,\s*|\band\s+)?\b(?:count|group|split|break|broken|categori[sz]|classif|divid|segregat|bifurcat|sort)\w*(?:\s+(?:up|down|it|them))?"
                  rf"\s+(?:by|per|on|into|as\s+per)\s+(?:the\s+)?{two}\b"),
        "break_of": (rf"\b(?:break|split|group|divide|classify|categori[sz]e)(?:\s+(?:up|down))?\s+(?:the\s+)?(?P<what>.+?)\s+(?:by|per|into)\s+(?:the\s+)?{col}\b"),
        "wise": rf"\b{two}[\s-]*wise\b{_AFTER}",
        "any_wise": rf"\b(?P<by>{every})[\s-]*wise\b{_AFTER}",  # "node id wise": said to be too many
        "hisaab": rf"\b{col}\s+ke\s+(?:hisaab|hisab|anusar)(?:\s+se)?\b",
        "split": rf"\b(?:what(?:'s|\s+is)\s+)?(?:the\s+)?{col}\s+{_SHARE}\b(?:\s+of\b(?:\s+the\b)?)?",
        "split_of": rf"\b(?:what(?:'s|\s+is)\s+)?(?:the\s+)?{_SHARE}\s+(?:of|by|across|among)\s+(?:the\s+|each\s+|every\s+|all\s+)?{col}\b",
        "by": rf"\b(?:by|per)\s+(?:the\s+)?(?P<by>(?!site\b){alts})(?:e?s)?(?:\s+and\s+{col2})?\b{ends}",
        "each": rf"\b(?:for|in|of|across|from)?\s*(?P<each>each|every|har)\s+{col}\b(?:\s+ke\b)?",
        "odd_wise": rf"\b(?P<by>(?!(?:other|like|step|length|clock|column|field)\b)[a-z]{{3,}})(?:\s+|-)wise\b{_AFTER}",
        "figure": rf"\b(?:the\s+)?(?:average|avg\.?|mean|sum\s+of|total\s+sum\s+of)\s+(?:value\s+of\s+)?(?:the\s+)?(?P<metric>{alts})\b(?:\s+of\b)?",
        "extreme": (rf"\b(?:the\s+)?(?:maximum|max|highest|minimum|min|lowest)\s+(?:value\s+of\s+)?(?:the\s+)?"
                    rf"(?P<metric>(?:\w+\s+){{0,2}}?{_FIGURE_WORDS})\b(?:\s+of\b)?"),
    }
    return {k: re.compile(v, re.IGNORECASE) for k, v in texts.items()}


_LEFT_OVER = re.compile(rf"(?:,?\s*\band\s+)?(?:\bwhat(?:\s+is|'s)?\s+)?(?:\b(?:the|their|its)\s+)?\b{_SHARE}\s+of\s+(?:each(?:\s+one)?|them|all)\b"
                        rf"|\b(?:what(?:\s+is|'s)\s+)?(?:the\s+)?{_SHARE}\s+of\s+(?:the\s+)?", re.IGNORECASE)


def _said(name: str) -> str:
    name = _norm(name)
    return _SAME.get(name, name)


def _cut(text: str, m: re.Match, put: str = " ") -> str:
    return text[:m.start()] + put + text[m.end():]


def _tidy(text: str) -> str:
    text = re.sub(r"\s+([?.!,;])", r"\1", " ".join(text.split()))
    return re.sub(r"(?:\s+(?:by|per|and|of|with)|[\s,;])+(?=[?.!]*$)", "", re.sub(r"^[\s,;.]+(?:(?:and|by|of|for\s+the)\s+)?", "", text))


def _named_together(text: str, words: dict[str, str]) -> tuple[tuple[str, ...], str]:
    """The vendors or technologies named one after the other ("Nokia and Ericsson"), and the text with only the first."""
    one = rf"(?:{'|'.join(sorted(map(re.escape, words), key=len, reverse=True))})s?"
    m = re.search(rf"\b({one})((?:{_JOIN}{one})+)\b", text, re.IGNORECASE)
    if not m:
        return (), text
    found = tuple(dict.fromkeys(words[w.lower()] for w in re.findall(rf"\b({one[:-2]})s?\b", m[0], re.IGNORECASE)))
    return (found, _cut(text, m, m[1])) if len(found) > 1 else ((), text)


def same_data(text: str) -> bool:
    """One kind of record in the question: "MW nodes in Delhi and MW hops in Punjab" can't be set side by side."""
    return len({w.lower() for w in _DATA.findall(text)}) < 2


def _compared(text: str) -> tuple[tuple[str, ...], str] | None:
    """What a comparison sets side by side, or None when the rules can't tell (different data on each side)."""
    circles = circles_in_text(text)
    vendors, no_vendors = _named_together(text, _CANONICAL_VENDORS)
    techs, one_tech = _named_together(text, _TECH)
    said_vendors = {v for k, v in _CANONICAL_VENDORS.items() if re.search(rf"\b{re.escape(k)}\b", text, re.IGNORECASE)}
    said_techs = {t for k, t in _TECH.items() if re.search(rf"\b{k}s?\b", text, re.IGNORECASE)}
    if vendors and set(vendors) == said_vendors and len(said_techs) < 2:
        return vendors, re.sub(rf"\b{re.escape(vendors[0])}\b\s*", "", no_vendors, count=1, flags=re.IGNORECASE)
    if techs and set(techs) == said_techs and len(said_vendors) < 2:
        return techs, one_tech
    alone = len(circles) == 1 and re.fullmatch(r"\W*(?:it|this|that|them|these|same|with|to|and|against|the|circle|\W)*\W*",
                                               re.sub(r"\b(?:with|to|against)\s+[\w ]+$", "with", text), re.IGNORECASE)
    if (len(circles) > 1 or alone) and same_data(text) and len(said_vendors) < 2 and len(said_techs) < 2 and not (
            re.search(r"\bran\b", text, re.IGNORECASE) and re.search(r"\b(?:mw|ubr)\b", text, re.IGNORECASE)):
        return ("circle",), text
    return None


def _types_asked(text: str) -> tuple[tuple[str, ...], str]:
    """"MW node report MW, UBR and ALL counts": the three figures of NETIQ's Type switch, and the text without them."""
    m = _TYPES.search(text)
    named = set(re.findall(r"[a-z]+", m[0].lower())) if m else set()
    if not (m and _COUNTS.search(text) and named & {"mw", "microwave"} and named & {"ubr", "urb"}
            and (named & {"all", "both", "total"} or _SEPARATELY.search(text))):
        return (), text
    rest = _SEPARATELY.sub(" ", _COMPARE.sub(" ", _cut(text, m)))
    return ("MW", "UBR", "ALL"), rest if re.search(r"\b(?:mw|ubr|txn|microwave)\b", rest, re.IGNORECASE) else f"Txn {rest}"


def _periods_said(text: str) -> str:
    """"daily count", "datewise", "har mahine", "monthly trend of": in the words read below ("day wise", "month wise")."""
    for words, plain in _PERIOD_WORDS:
        text = words.sub(plain, text)
    return re.sub(r"\b(?:trends?|growth)\b(?:\s+(?:of|for|in)\b)?", " ", text, flags=re.IGNORECASE) if _BY_PERIOD.search(text) else text


def find_aggregation(question: str) -> tuple[Aggregation | None, str]:
    """What the question counts, and the question without those words; (None, the question) when it counts nothing."""
    text = _periods_said(question)
    if _HOW_TO.search(text):
        return None, question
    p, agg = _patterns(), Aggregation()
    types, text = _types_asked(text)
    if types:
        agg = Aggregation(versus=types)

    m = p["top_alone"].match(text)
    if m:
        return Aggregation(limit=_number(m["n"]), ascending=bool(m["least"])), ""
    m = p["most_alone"].match(text)
    if m:
        return Aggregation(limit=1, ascending=bool(m["least"])), ""

    compares = not types and bool(_COMPARE.search(text) or _VERSUS.search(text)) and not vs_in_report_name(question)
    if compares:
        plain = " ".join(_VERSUS.sub("and", _COMPARE.sub(" ", text)).split())
        found = _compared(plain)
        if not found or (re.search(r"\bdifference\s+between\b", text, re.IGNORECASE) and found[0] != ("circle",)):
            return None, question
        agg, text = Aggregation(versus=found[0]), found[1]

    # 1. the most, the top N, how many different
    for kind in ("top_rows", "top", "which_most", "with_most", "distinct", "which_are", "circles_have", "types"):
        m = p[kind].search(text)
        if not m:
            continue
        said = m.groupdict()
        if kind == "top_rows":
            metric, what = _said(said["metric"]), _said(said["what"]).removesuffix("s")
            agg = replace(agg, limit=_number(said["n"]), ascending=bool(said["low"]),
                          **({"by": (what,), "figure": metric} if what in ("vendor", "circle") else {"rows_by": metric}))
            text = _cut(text, m, " " if agg.by else f" {said['what']}")
        elif kind == "types":
            agg = replace(agg, by=(f"{said['what'].lower()} {'model' if said['kind'].lower().startswith('model') else 'type'}",), distinct=True)
            text = _cut(text, m, f" {said['what']}{said['s']} ")
        elif kind in ("distinct", "which_are", "circles_have"):
            agg = replace(agg, by=(_said(said["by"]),), distinct=True)
            text = _cut(text, m)
        else:
            low = bool(said.get("low") or said.get("least"))
            agg = replace(agg, by=(_said(said["by"]),), limit=_number(said.get("n")) or (5 if kind == "top" else 1), ascending=low)
            text = _cut(text, m)
        break

    # 2. by which column
    if not agg.by and not agg.rows_by:
        for kind in ("break_of", "group", "wise", "any_wise", "hisaab", "split", "split_of", "by", "each", "odd_wise"):
            m = p[kind].search(text)
            if not m or (kind == "each" and not (_COUNTS.search(text) or m["each"].lower() == "har")):
                continue
            said = m.groupdict()
            by = tuple(dict.fromkeys(_said(b) for b in (said["by"], said.get("by2")) if b))
            agg, text = replace(agg, by=by), _cut(text, m, f" {said.get('what') or ''} ")
            more = p["wise"].search(text) if len(by) == 1 else None
            if more and _said(more["by"]) not in by:  # "day wise vendor wise": both, as in "day and vendor wise"
                agg, text = replace(agg, by=(*by, _said(more["by"]))), _cut(text, more)
            break

    # 3. the average of a column
    if not agg.by and not agg.rows_by and not agg.versus:
        m = p["figure"].search(text) or p["extreme"].search(text)
        if m:
            agg, text = replace(agg, figure=_said(m["metric"])), _cut(text, m)

    if agg == Aggregation():
        return None, question
    if agg.by:
        text = _LEFT_OVER.sub(" ", text)
    if set(agg.by) & set(PERIODS):  # "nodes updated month wise": which date is counted, not the list "Updated Nodes"
        text = _WHICH_DATE.sub(" ", text)
    if "circle" in agg.by and not agg.versus:
        techs, one_tech = _named_together(text, _TECH)
        if len(techs) > 1:  # "how many 4G and 5G cells in each circle": side by side
            agg, text = replace(agg, versus=techs), one_tech
        elif len(agg.by) > 1:  # "circle and vendor wise": the circles side by side
            agg = replace(agg, versus=("circle",), by=tuple(b for b in agg.by if b != "circle"))
    return agg, _tidy(text)


def period_starts(period: str, first: date, last: date) -> dict[date, str]:
    """The first day of each day or month from `first` to `last`, with its name: "28 Dec 2026", "Dec 2026"."""
    starts, day = {}, first
    while day <= last:
        starts[day] = f"{day:%d %b %Y}".lstrip("0") if period == "day" else f"{day:%b %Y}"
        day = day + timedelta(days=1) if period == "day" else (day.replace(day=1) + timedelta(days=32)).replace(day=1)
    return starts


def usual_period(period: str, last: date) -> date:
    """The first day counted when the question names none: 30 days, or 12 months."""
    return last - timedelta(days=29) if period == "day" else date(last.year - (last.month < 12), last.month % 12 + 1, 1)


def _number(text: str | None) -> int | None:
    return None if not text else int(text) if text.isdigit() else _NUMBERS[text.lower()]


def split_column(definition: dict[str, Any], said: str, question: str = "") -> tuple[dict[str, str] | None, str]:
    """The report's column for "node type", "capacity"...: ({field, header}, ""), or (None, what to say instead)."""
    names: dict[str, dict[str, str]] = {}
    shown: list[str] = []
    for c in definition.get("columns") or []:
        field = re.sub(r"^\[.*:\s*(\w+)\]$", r"\1", c.get("dto_accessor") or "")  # "[badge accessor: nodeType]"
        if not field:
            continue
        header = "Vendor" if field == "vendor" else c.get("ui_header") or field
        if header.isupper():  # "CAPACITY RANGE" -> "Capacity Range"; short names stay: "IF Board 1"
            header = " ".join(w if (len(w) < 4 and w not in ("MAX", "MIN", "HOP", "ON")) or "/" in w else w.capitalize()
                              for w in header.split())
        col = {"field": field, "header": header, "date": is_date(c)}
        for name in (_norm(header), _norm(c.get("ui_header") or ""), _norm(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", field))):
            names.setdefault(name, col)
        if field != "circle" and not ONE_EACH.search(field) and not is_date(c) and header not in shown:
            shown.append(col["header"])
    if (definition.get("api") or {}).get("vendor_filter") is True:  # NETIQ filters by it even where it isn't a column
        names.setdefault("vendor", {"field": "vendor", "header": "Vendor", "date": False})
        shown = shown if "Vendor" in shown else ["Vendor", *shown]
    noun, _, kind = said.rpartition(" ")
    if noun and kind in ("type", "model") and said not in names:  # "types of boards": NETIQ's Board Name is the kind of board
        said = next((n for n in (f"{noun} type", f"{noun} model", f"{noun} product name", f"{noun} name") if n in names), said)
    words = set(said.split())
    found = {n: c for n, c in names.items() if n == said} or {n: c for n, c in names.items() if words <= set(n.split())}
    asked = set(_norm(question).split())
    fields = {c["field"]: c for c in found.values()}
    if len(fields) > 1:  # "capacity wise hop count": Hop Capacity, not Ethernet Capacity
        best = max(len(asked & (set(n.split()) - words)) for n in found)
        near = {c["field"]: c for n, c in found.items() if len(asked & (set(n.split()) - words)) == best} if best else {}
        same = {c["field"]: c for n, c in found.items() if n in (f"{said} id", f"node {said}")}
        fields = near if len(near) == 1 else same if len(same) == 1 else fields
    name = definition.get("name") or "This report"
    if len(fields) == 1:
        col = next(iter(fields.values()))
        if col["date"]:
            return None, f"I can count '{name}' day wise or month wise, but not by each {col['header']} value."
        return {"field": col["field"], "header": col["header"]}, ""
    if fields:
        *some, last = [c["header"] for c in fields.values()]
        return None, f"'{name}' has more than one column for '{said}': {', '.join(some)} or {last}. Which one do you mean?"
    return None, (f"'{name}' has no column called '{said}', so I haven't counted anything. "
                  f"You can count it by {', '.join(shown[:8])} or circle.")


# ---------------------------------------------------------------- the answer in words (written by rules, never by the model)
def _records(n: int) -> str:
    return f"{n:,} record{'' if n == 1 else 's'}"


def _and(names: list[str], most: int = 8) -> str:
    names = names if len(names) <= most else [*names[:most], f"{len(names) - most} more"]
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def _listed(rows: list[dict[str, Any]], name: Callable[[str], str], most: int = 8) -> str:
    """"Ceragon 300 (71.4%), Huawei 100 (23.8%) and 4 more in the table"."""
    said = [f"{name(r['value'])} {r['recordCount']:,} ({r['sharePercent']:g}%)" for r in rows[:most]]
    return ", ".join(said) + (f" and {len(rows) - most} more in the table" if len(rows) > most else "")


def say_counts(agg: Aggregation, title: str, header: str, counts: pd.DataFrame, total: int, proven: bool,
               name: Callable[[str], str] = str) -> tuple[str, pd.DataFrame]:
    """The answer for one count by a column, and its table. `title` is the report with its circle and conditions."""
    shares = with_share(counts, total)
    named = rank(shares, max(len(shares), 1), agg.ascending)
    rows = named.to_dict("records")
    empty = {v: int(shares.loc[shares["value"] == v, "recordCount"].sum()) for v in (BLANK, OTHER)}
    if not total:
        return f"I found no records in {title}, so there is nothing to count by {header}.", shares.iloc[:0]
    if not rows:
        return f"None of the {_records(total)} in {title} has a {header}.", shares
    nothing = [name(r["value"]) for r in rows if not r["recordCount"]]  # circles without a record
    if agg.limit == 1:
        best = [r for r in rows if r["recordCount"] == rows[0]["recordCount"]]
        n, many, word = rows[0]["recordCount"], len(best) > 1, "fewest" if agg.ascending else "most"
        who = _and([name(r["value"]) for r in best])
        answer = (f"{who} {'have' if many else 'has'} no records in {title}. All together: {_records(total)}." if not n else
                  f"{who} {'have' if many else 'has'} the {word} records in {title}: {n:,} of {total:,} "
                  f"({rows[0]['sharePercent']:g}%){' each' if many else ''}.")
        rest = [r for r in rows[len(best):] if r["recordCount"]]
        answer += f" Next: {_listed(rest[:2], name)}." if rest else ""
        table = named
    elif agg.limit:
        table = rank(shares, agg.limit, agg.ascending)
        answer = (f"{'Bottom' if agg.ascending else 'Top'} {len(table)} by {header} in {title}: "
                  f"{_listed(table.to_dict('records'), name)}. All together: {_records(total)}.")
    else:
        table, rows = shares, [r for r in rows if r["recordCount"]]
        kinds = f"vendor{'' if len(rows) == 1 else 's'}" if header == "Vendor" else f"different {header} value{'' if len(rows) == 1 else 's'}"
        answer = (f"{title} has {len(rows)} {kinds}: {_listed(rows, name)}. "
                  f"All together: {_records(total)}." if agg.distinct else
                  f"{title}, by {header}: {_listed(rows, name)}. All together: {_records(total)}.")
        answer += f" {_and(nothing, 5)} {'has' if len(nothing) == 1 else 'have'} none." if nothing else ""
    if empty[BLANK]:
        answer += f" {_records(empty[BLANK])} {'has' if empty[BLANK] == 1 else 'have'} no {header}."
    if empty[OTHER]:
        answer += f" {_records(empty[OTHER])} {'has' if empty[OTHER] == 1 else 'have'} another {header}, which NETIQ doesn't name here."
    return answer + (" The parts add up to NETIQ's own total." if proven else ""), table


def say_periods(title: str, period: str, counts: pd.DataFrame, total: int) -> str:
    """The answer for a count by day or month; the table has every one of them, in the order of time."""
    if not total:
        return f"I found no records in {title}."
    rows = counts.to_dict("records")
    filled = [r for r in rows if r["recordCount"]]
    top = max(r["recordCount"] for r in rows)
    best = [r["value"] for r in rows if r["recordCount"] == top]
    answer = f"{title}, by {period}: {_records(total)} in {len(rows)} {period}{'' if len(rows) == 1 else 's'}."
    if len(filled) <= 12:
        answer += " " + ", ".join(f"{r['value']} {r['recordCount']:,}" for r in filled) + "."
    if len(rows) > 1:
        answer += f" The most: {top:,}{' each' if len(best) > 1 else ''} {'in' if period == 'month' else 'on'} {_and(best, 3)}."
        none = len(rows) - len(filled)
        answer += f" {none} {period}{' has' if none == 1 else 's have'} none." if none else ""
    return answer


def say_side_by_side(title: str, totals: dict[str, int], header: str | None = None, table: pd.DataFrame | None = None,
                     name: Callable[[str], str] = str) -> str:
    """"MW nodes in Punjab: Ceragon 300, Huawei 100. Ceragon has 200 more, 3 times as many." With a column: also where the
    two differ most."""
    order = sorted(totals, key=lambda k: -totals[k])
    first, last = order[0], order[-1]
    gap = totals[first] - totals[last]
    answer = f"{title}{f', by {header}, side by side' if header else ''}: {', '.join(f'{k} {n:,}' for k, n in totals.items())}."
    if not gap:
        answer += f" {'Both' if len(order) == 2 else 'All'} have the same number."
    elif len(order) == 2:
        times = totals[first] / totals[last] if totals[last] else 0
        answer += f" {first} has {gap:,} more" + (f", {times:.1f} times as many.".replace(".0 times", " times") if times >= 1.5 else ".")
    else:
        answer += f" {first} has the most: {gap:,} more than {last}, which has the fewest."
    if table is not None and "difference" in table and table["difference"].any():
        r = table.loc[table["difference"].abs().idxmax()]
        a, b = list(totals) if r["difference"] > 0 else list(totals)[::-1]
        value = f"records without a {header}" if r["value"] == BLANK else name(r["value"])
        answer += f" The biggest difference is {value}: {abs(int(r['difference'])):,} more in {a} than in {b}."
    return answer


def say_figures(title: str, header: str, figures: dict[str, Any]) -> str:
    """The average, highest, lowest and sum of a number column."""
    blank = f" {_records(figures['blank'])} without a {header} {'is' if figures['blank'] == 1 else 'are'} left out." if figures["blank"] else ""
    about = "about " if figures["approximate"] else ""
    return (f"The average {header} in {title} is {about}{figures['average']:,}. Highest: {figures['maximum']:,}, lowest: "
            f"{figures['minimum']:,}, sum: {figures['sum']:,}, over {_records(figures['records'])}.{blank}")
