"""Filtering of a report answer in plain words: rows (circle, vendor, any column value), columns, sort, first N.

    "only Nokia"  "except Huawei"  "Nokia or Ericsson"  "vendor is not Nokia"  "node name contains PAT"
    "capacity more than 100"  "where vendor is empty"  "show only node id and vendor"  "hide ip column"
    "sort by node name desc"  "top 5 by capacity"  "first 10"  "clear filters"

No LLM. `parse` reads the words against the answer's own columns and values, and returns None unless EVERY word is
understood, so a new question is never mistaken for a filter.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any, Iterable

from app.orchestrator.entities import _CANONICAL_VENDORS
from src.session.identity import circles_in_text


@dataclass(frozen=True)
class Condition:
    fields: tuple[str, ...]  # a row passes when any of these columns matches
    op: str  # EQ, CONTAINS, STARTS, ENDS, GT, GE, LT, LE, EMPTY
    values: tuple[str, ...]  # any of them
    label: str
    negate: bool = False


@dataclass(frozen=True)
class Spec:
    conditions: tuple[Condition, ...] = ()
    columns: tuple[str, ...] = ()  # show only these
    hidden: tuple[str, ...] = ()
    sort: tuple[str, bool] | None = None  # (field, descending)
    limit: tuple[int, bool] | None = None  # (n, take from the end)
    reset: bool = False

    def merge(self, new: "Spec") -> "Spec":
        """The next follow-up on top of this one: a new condition on the same column replaces the old one."""
        again = {c.fields for c in new.conditions}
        return Spec(
            conditions=(*(c for c in self.conditions if c.fields not in again), *new.conditions),
            columns=new.columns or tuple(c for c in self.columns if c not in new.hidden),
            hidden=() if new.columns else tuple(dict.fromkeys((*self.hidden, *new.hidden))),
            sort=new.sort or self.sort,
            limit=new.limit or self.limit,
        )


_RESET = re.compile(
    r"^(?:please\s+)?(?:(?:clear|remove|reset|delete|undo)\s+(?:all\s+)?(?:the\s+|my\s+)?(?:filters?|filtering|sorting)"
    r"|show\s+(?:me\s+)?(?:all\s+(?:the\s+)?(?:columns|rows)|everything|the\s+full\s+(?:table|list)))[\s.!]*$", re.IGNORECASE)
# Words that carry no filter of their own
_FILLER = set("""a an the me us show give display list get see view want need i please pls kindly can could you now then
also and or of for from in on with where whose which that those these them it its is are was be only just sirf bas
filter filtered filtering by to as column columns field fields value values record records row rows entry entries result
results data details detail one ones table report this above circle circles vendor vendors dikhao do dena ka ke ki wale
wala having have has all out keep narrow down""".split())
# Without one of these a few words are a new question, not a filter
_TRIGGER = re.compile(r"[<>=]|\b(contains?|containing|starts?|starting|ends?|ending|empty|blank)\b|\b(only|just|sirf|bas|filter|filtered|where|whose|with|without|sort(?:ed)?|order(?:ed)?|arrange[d]?|"
                      r"hide|remove|drop|except|excluding|exclude|not|top|first|last|columns?|show|give|display|list|keep)\b",
                      re.IGNORECASE)
_NEGATE = {"not", "except", "excluding", "exclude", "without", "no", "non"}
_OPS = (
    ("EMPTY!", r"is\s+not\s+(?:empty|blank|null|missing)|has\s+a\s+value|is\s+(?:filled|present|available)"),
    ("EMPTY", r"is\s+(?:empty|blank|null|missing|not\s+(?:filled|present|available|set))"),
    ("EQ!", r"is\s+not(?:\s+equal\s+to)?|isn'?t|!=|<>|not\s+equals?(?:\s+to)?"),
    ("CONTAINS!", r"does\s+not\s+contain|not\s+containing"),
    ("CONTAINS", r"contains?|containing|includes?|including|like"),
    ("STARTS", r"starts?\s+with|starting\s+with|begins?\s+with|beginning\s+with"),
    ("ENDS", r"ends?\s+with|ending\s+with"),
    ("GE", r">=|at\s+least|(?:greater|more)\s+than\s+or\s+equal\s+to"),
    ("LE", r"<=|at\s+most|less\s+than\s+or\s+equal\s+to"),
    ("GT", r"(?:is\s+)?(?:greater|more|higher|bigger)\s+than|(?:is\s+)?(?:above|over)|>"),
    ("LT", r"(?:is\s+)?(?:less|lower|smaller|fewer)\s+than|(?:is\s+)?(?:below|under)|<"),
    ("EQ", r"is\s+equal\s+to|equals?(?:\s+to)?|is|=+|:"),
)
_SAYS = {"EQ": "is", "CONTAINS": "contains", "STARTS": "starts with", "ENDS": "ends with", "GT": "is more than",
         "GE": "is at least", "LT": "is less than", "LE": "is at most", "EMPTY": "is empty"}
_TOKEN = re.compile(r"\"[^\"]*\"|'[^']*'|>=|<=|!=|<>|[<>=:]|,|&|[^\s,&<>=!:\"'?;]+")


def _squash(text: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def _words(text: str) -> list[str]:
    return [t.rstrip(".") or t for t in _TOKEN.findall(text)]


def _column_index(columns: Iterable[tuple[str, str]]) -> dict[str, str]:
    """Every way to say a column: its header, its field, their plurals, and any word only one header has."""
    columns = list(columns)
    index: dict[str, str] = {}
    partial: dict[str, set[str]] = {}
    for name, label in columns:
        for said in (label, name):
            index.setdefault(_squash(said), name)
        parts = re.findall(r"[a-z0-9]+", label.lower())
        for i in range(len(parts)):
            for j in range(i + 1, len(parts) + 1):
                partial.setdefault("".join(parts[i:j]), set()).add(name)
    for said, names in partial.items():
        if len(names) == 1 and said not in _FILLER and len(said) > 1:
            index.setdefault(said, next(iter(names)))
    for said, name in list(index.items()):
        index.setdefault(said + "s", name)
    return index


def _column_at(words: list[str], i: int, index: dict[str, str]) -> tuple[str, int] | None:
    for n in range(min(6, len(words) - i), 0, -1):
        name = index.get(_squash(" ".join(words[i:i + n])))
        if name and all(_squash(w) for w in words[i:i + n]):  # "capacity <=" is not the column's name
            return name, n
    return None


def _columns_at(words: list[str], i: int, index: dict[str, str]) -> tuple[list[str], int]:
    """"node id, vendor and circle" from word i: the columns and how many words they take."""
    found, j = [], i
    while j < len(words):
        k = j
        while k < len(words) and words[k].lower() in {",", "&", "and", "the", "also"} and (found or words[k].lower() == "the"):
            k += 1
        hit = _column_at(words, k, index) if k < len(words) else None
        if not hit:
            break
        found.append(hit[0])
        j = k + hit[1]
    return found, j - i


def _value_at(words: list[str], i: int, rows: list[dict], fields: list[str],
              known: dict[str, tuple[tuple[str, ...], str]]) -> tuple[tuple[str, ...], str, int] | None:
    """A value of the answer's own rows at word i (or a known circle or vendor): (columns, value, words taken)."""
    for n in range(min(5, len(words) - i), 0, -1):
        said = " ".join(words[i:i + n]).strip("\"'")
        low = said.lower()
        if not low or (n == 1 and (low in _FILLER or low in _NEGATE or len(low) < 2 or low.isdigit())):
            continue
        hits = tuple(f for f in fields if any(str(r.get(f) if r.get(f) is not None else "").strip().lower() == low
                                               for r in rows))
        if low in known:
            known_fields, value = known[low]
            return tuple(dict.fromkeys((*known_fields, *hits))), value, n
        if hits:
            return hits, said, n
    return None


def _known_values(rows: list[dict], columns: list[tuple[str, str]], circle_names: dict[str, str],
                  vendors: dict[str, str]) -> dict[str, tuple[tuple[str, ...], str]]:
    """Circles by name or code and vendors, even when no row holds them: "except Huawei" is still understood."""
    known: dict[str, tuple[tuple[str, ...], str]] = {}
    circle_cols = tuple(f for f, label in columns if "circle" in (f + label).lower())
    vendor_cols = tuple(f for f, label in columns if "vendor" in (f + label).lower())
    if circle_cols:
        for code, name in circle_names.items():
            known[name.lower()] = (circle_cols, code)
    if vendor_cols:
        for low, name in vendors.items():
            known[low.lower()] = (vendor_cols, name)
    return known


def parse(question: str, columns: list[tuple[str, str]], rows: list[dict], *,
          circle_names: dict[str, str] | None = None, vendors: dict[str, str] | None = None) -> Spec | None:
    """The filter a follow-up asks for, or None when it is not (wholly) a filter on this answer.

    columns: (field, header) of the answer. circle_names: {code: name}. vendors: {lower: NETIQ's spelling}.
    """
    text = " ".join(question.split()).strip(" ?.!")
    if not text or not columns:
        return None
    if _RESET.match(text):
        return Spec(reset=True)
    if not _TRIGGER.search(text):
        return None
    circle_names = circle_names or {}
    index = _column_index(columns)
    fields = [f for f, _ in columns]
    labels = dict(columns)
    known = _known_values(rows, columns, circle_names, vendors or {})
    conditions: list[Condition] = []
    selected: list[str] = []
    hidden: list[str] = []
    sort = limit = None

    def take(pattern: str) -> re.Match | None:
        return re.search(pattern, text, re.IGNORECASE)

    # "top 5 by capacity", "first 10", "last 3 rows"
    m = take(r"\b(top|bottom|first|last)\s+(\d{1,4})\b(?:\s+(?:rows?|records?|entries|results?|ones?))?")
    if m:
        n, word = int(m[2]), m[1].lower()
        rest = _words(text[m.end():])
        if rest[:1] and rest[0].lower() == "by":
            hit = _column_at(rest, 1, index)
            if not hit:
                return None
            sort = (hit[0], word in ("top", "first"))
            text = text[:m.start()] + " " + " ".join(rest[1 + hit[1]:])
        elif word in ("top", "bottom"):
            return None  # "top 3" of what: the counting step asks or answers that
        else:
            text = text[:m.start()] + " " + text[m.end():]
        limit = (n, word in ("last",))
        if n == 0:
            return None

    # "sort by node name desc"
    m = take(r"\b(?:sort(?:ed)?|order(?:ed)?|arranged?)\s+(?:(?:it|them|this|these|the\s+(?:table|list|rows|records))\s+)?"
             r"(?:by|on)\s+")
    if m:
        rest = _words(text[m.end():])
        hit = _column_at(rest, 0, index)
        if not hit:
            return None
        tail = " ".join(rest[hit[1]:])
        way = re.match(r"(?:in\s+)?(descending|desc|z\s*(?:to|-)\s*a|highest\s+first|largest\s+first|newest\s+first|"
                       r"reverse|ascending|asc|a\s*(?:to|-)\s*z|lowest\s+first|smallest\s+first|oldest\s+first)"
                       r"(?:\s+order)?\b", tail, re.IGNORECASE)
        desc = bool(way) and not re.match(r"asc|a\s*(to|-)|lowest|smallest|oldest", way[1], re.IGNORECASE)
        sort = (hit[0], desc)
        text = text[:m.start()] + " " + (tail[way.end():] if way else tail)

    words = _words(text)
    used = [False] * len(words)

    def mark(start: int, count: int) -> None:
        for k in range(start, start + count):
            used[k] = True

    # "hide vendor and ip columns"
    for i, w in enumerate(words):
        if used[i] or w.lower() not in ("hide", "remove", "drop", "exclude", "without"):
            continue
        found, n = _columns_at(words, i + 1, index)
        says_column = i + 1 + n < len(words) and words[i + 1 + n].lower() in ("column", "columns", "field", "fields")
        if found and (says_column or w.lower() in ("hide", "drop")):
            hidden += found
            mark(i, 1 + n + says_column)

    # "<column> <operator> <value>[ or <value>]"
    i = 0
    while i < len(words):
        hit = None if used[i] else _column_at(words, i, index)
        if not hit:
            i += 1
            continue
        name, n = hit
        rest = " ".join(words[i + n:])
        op = next(((code, mm) for code, pattern in _OPS
                   if (mm := re.match(rf"(?:{pattern})(?![a-z])", rest, re.IGNORECASE))), None)
        if not op:
            i += n
            continue
        code, negate = op[0].rstrip("!"), op[0].endswith("!")
        j = i + n + len(_words(op[1][0]))
        values: list[str] = []
        if code != "EMPTY":
            while j < len(words):
                if code == "EQ" and not negate and words[j].lower() == "not":
                    negate, j = True, j + 1
                    continue
                found = _value_at(words, j, rows, [name], known)
                value, size = (found[1], found[2]) if found else (words[j].strip("\"'"), 1)
                if not found and (value.lower() in _FILLER or value == ","):
                    return None
                values.append(value)
                j += size
                if j + 1 < len(words) and words[j].lower() in ("or", ",", "&", "and") \
                        and _value_at(words, j + 1, rows, [name], known):
                    j += 1
                    continue
                break
            if not values:
                return None
        conditions.append(Condition((name,), code, tuple(values), labels[name], negate))
        mark(i, j - i)
        i = j

    # "with empty vendor", "without node name", "with ip address"
    for i, w in enumerate(words):
        if used[i]:
            continue
        low = w.lower()
        if low in ("empty", "blank", "missing"):
            hit = _column_at(words, i + 1, index)
            if hit and not any(used[i + 1:i + 1 + hit[1]]):
                conditions.append(Condition((hit[0],), "EMPTY", (), labels[hit[0]]))
                mark(i, 1 + hit[1])
        elif low in ("with", "without"):
            hit = _column_at(words, i + 1, index)
            after = i + 1 + hit[1] if hit else 0
            if hit and not any(used[i + 1:after]) and after >= len(words):
                conditions.append(Condition((hit[0],), "EMPTY", (), labels[hit[0]], low == "with"))
                mark(i, 1 + hit[1])

    # values of the rows: "only Nokia", "Delhi and Punjab", "except Huawei"; then columns to show
    negate = False
    after_value: tuple[int, tuple[str, ...]] = (-1, ())  # "Nokia vendor": the column only says where to look
    i = 0
    while i < len(words):
        if used[i]:
            i += 1
            continue
        low = words[i].lower()
        if low in _NEGATE:
            negate, i = True, i + 1
            continue
        column = _column_at(words, i, index)
        value = _value_at(words, i, rows, fields, known)
        if value and (not column or value[2] > column[1]):
            names, said, n = value
            same = next((k for k, c in enumerate(conditions)
                         if c.op == "EQ" and c.negate == negate and set(c.fields) == set(names)), None)
            if same is None:
                conditions.append(Condition(names, "EQ", (said,), labels.get(names[0], names[0]), negate))
            else:
                conditions[same] = replace(conditions[same], values=(*conditions[same].values, said))
            i += n
            after_value = (i, names)
            continue
        if column:
            name, size = column
            follows = _value_at(words, i + size, rows, [name], known)  # "vendor Nokia"
            if (follows and name in follows[0]) or (after_value[0] == i and name in after_value[1]):
                i += size
                continue
            found, n = _columns_at(words, i, index)
            (hidden if negate else selected).extend(found)
            i += n
            continue
        if low not in _FILLER and low not in (",", "&"):
            return None  # a word we don't understand: not a filter
        i += 1

    spec = Spec(tuple(conditions), tuple(dict.fromkeys(selected)), tuple(dict.fromkeys(hidden)), sort, limit)
    return None if spec == Spec() else spec


def _number(value: Any) -> float | None:
    try:
        return float(str(value).replace(",", "").strip().rstrip("%"))
    except ValueError:
        return None


def _matches(cond: Condition, row: dict[str, Any], circle_names: dict[str, str]) -> bool:
    def one(name: str) -> bool:
        raw = row.get(name)
        text = "" if raw is None else str(raw).strip().lower()
        if cond.op == "EMPTY":
            return text in ("", "na", "n/a", "null", "-")
        for value in cond.values:
            want = value.lower()
            if cond.op == "EQ":
                number = _number(want)
                if text == want or (number is not None and _number(text) == number):
                    return True
                if "circle" in name.lower() and text == circle_names.get(value.upper(), "").lower() != "":
                    return True
            elif cond.op == "CONTAINS" and want in text:
                return True
            elif cond.op == "STARTS" and text.startswith(want):
                return True
            elif cond.op == "ENDS" and text.endswith(want):
                return True
            elif cond.op in ("GT", "GE", "LT", "LE"):
                have, limit = _number(text), _number(want)
                pair = (have, limit) if have is not None and limit is not None else (
                    (text, want) if re.match(r"\d{4}-\d\d-\d\d", want) and text else None)  # ISO dates compare as text
                if pair and {"GT": pair[0] > pair[1], "GE": pair[0] >= pair[1],
                             "LT": pair[0] < pair[1], "LE": pair[0] <= pair[1]}[cond.op]:
                    return True
        return False

    return any(one(f) for f in cond.fields) != cond.negate


def apply(spec: Spec, rows: list[dict[str, Any]], fields: list[str],
          circle_names: dict[str, str] | None = None) -> tuple[list[dict[str, Any]], list[str], int]:
    """(rows to show, fields to show, how many rows match before "first N")."""
    out = [r for r in rows if all(_matches(c, r, circle_names or {}) for c in spec.conditions)]
    if spec.sort:
        name, desc = spec.sort

        def key(row: dict[str, Any]) -> tuple:
            number = _number(row.get(name))
            return (0, number, "") if number is not None else (1, 0.0, str(row.get(name)).lower())

        filled = sorted((r for r in out if r.get(name) not in (None, "")), key=key, reverse=desc)
        out = filled + [r for r in out if r.get(name) in (None, "")]
    matched = len(out)
    if spec.limit:
        n, from_end = spec.limit
        out = out[-n:] if from_end else out[:n]
    shown = [f for f in (spec.columns or fields) if f in fields and f not in spec.hidden]
    shown = shown or list(fields)
    return [{f: r.get(f) for f in shown} for r in out], shown, matched


def describe(spec: Spec, labels: dict[str, str], circle_names: dict[str, str] | None = None) -> str:
    """The filter in words; a single plain value ("only Nokia") stays just that value."""
    parts = []
    for c in spec.conditions:
        if c.op == "EQ" and not c.negate and len(spec.conditions) == 1 and len(c.values) == 1:
            parts.append(c.values[0].lower())
            continue
        says = _SAYS[c.op]
        if c.negate:
            says = {"is": "is not", "is empty": "has a value", "contains": "does not contain"}.get(says, "not " + says)
        shown = [(circle_names or {}).get(v, v) if "circle" in c.label.lower() else v for v in c.values]
        parts.append(f"{c.label} {says} {' or '.join(shown)}".strip())
    text = " and ".join(parts)
    if spec.sort:
        text += f"{', ' if text else ''}sorted by {labels.get(spec.sort[0], spec.sort[0])}" + (" (high to low)" if spec.sort[1] else "")
    if spec.limit:
        text += f"{', ' if text else ''}{'last' if spec.limit[1] else 'first'} {spec.limit[0]}"
    if spec.columns:
        text += f"{', ' if text else ''}columns: {', '.join(labels.get(f, f) for f in spec.columns)}"
    if spec.hidden:
        text += f"{', ' if text else ''}hidden: {', '.join(labels.get(f, f) for f in spec.hidden)}"
    return text


# A fresh question that also says how to cut the answer: "ghost nodes in Bihar sorted by node name",
# "vendor and node name columns of ghost nodes in Bihar", "cabinets in Delhi except Huawei"
_TAIL = re.compile(r"[\s,]+(?:and\s+|but\s+)?((?:sort(?:ed)?|order(?:ed)?|arranged?)\s+(?:by|on)\s+.+|"
                   r"(?:except|excluding|but\s+not|hide|hiding)\s+.+)$", re.IGNORECASE)
_HEAD = re.compile(r"^(?:(?:please\s+)?(?:show|give|list|get|display)\s+(?:me\s+)?)?(?:(?:only|just)\s+)?(?:the\s+)?"
                   r"(.+?)\s+columns?\s+(?:of|from|for|in)\s+(?!.*\bcolumns?\b)(.+)$", re.IGNORECASE)
_NOT_A_PICK = re.compile(r"\b(count|total|number|how\s+many|names?\s+of\s+the|what|which|all)\b", re.IGNORECASE)


_EXCEPT_VENDOR_IN = re.compile(rf"(exc\w+\s+(?:.*\b)?(?:{'|'.join(map(re.escape, _CANONICAL_VENDORS))}))(\s+(?:in|of|for|from)\s+.+)$", re.IGNORECASE)


def split_question(question: str) -> tuple[str, str] | None:
    """(the data to fetch, how to cut it), or None."""
    text = " ".join(question.split()).strip(" ?.!")
    m = _HEAD.match(text)
    if m and not _NOT_A_PICK.search(m[1]):
        return f"show {m[2]}", f"show only {m[1]} columns"
    m = _TAIL.search(text)
    if not m or not m.start():
        return None
    data, cut = text[:m.start()], m[1]
    there = _EXCEPT_VENDOR_IN.match(cut)  # "MW nodes except Nokia in Bihar": Bihar is not left out
    return (data + there[2], there[1]) if there and circles_in_text(there[2]) else (data, cut)
