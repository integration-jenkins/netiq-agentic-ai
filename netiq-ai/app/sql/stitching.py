"""Stitching questions only NETIQ's table STITCHING_LINEAR_DATA can answer: error category and remark, paths, last mile,
"stitched till L2" and the suggestions. NETIQ's own error report views are this table's rows that are not fully stitched.

One row is one RAN node of a site in one technology. The rules read the question here, so no model is needed; what they
can't read stays in `Reading.rest`, and the SQL Agent then asks the model instead of dropping a condition.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from src.schemas.sql_registry import SQLFilterSpec
from src.session.identity import circles_in_text

TABLE = "STITCHING_LINEAR_DATA"
CIRCLES_SQL = f"SELECT DISTINCT CIRCLE FROM {TABLE} FETCH FIRST 100 ROWS ONLY"  # it holds only some (31 Dec, server: BR and RJ)
VENDORS = ("nokia", "ericsson", "huawei", "zte", "samsung")
_VENDOR = r"\b(?:vendors?|manufacturers?|oems?)\b"

ERRORS = ("BLANK_GATEWAY_AND_VLAN", "BLANK_GATEWAY_IP", "BLANK_VLAN", "NO_TX_NODE", "NO_VLAN_ON_MW_PORT", "NO_VLAN_ON_WIRELINE_SITE",
          "MW_CHAIN_NO_WIRELINE", "UBR_CHAIN_NO_WIRELINE", "FTTH_CHAIN_NO_WIRELINE", "MW_LINK_NOT_FOUND", "UBR_LINK_NOT_FOUND",
          "MISSING_TX_HOP", "VLAN_MISMATCH", "GATEWAY_IP_NOT_FOUND_IN_WIRELINE", "NO_L2_L3_REACHED", "MISSING_AGW", "MISSING_CORE")
_CODE = r"\b(" + "|".join(ERRORS) + r")\b(?:\s+(?:flags?|errors?|categor(?:y|ies)))?"
_ID = r"\b([\w-]*\d[\w-]*_[a-z]{2}|[a-z]{2,}-?\d{3,}[\w-]*)\b"  # BHAOU-02_BR, 0456_BR, BR0456, MRBTS-938394
_TILL_L2 = r"\b(?:till|upto|up\s+to|until)\s+(?:the\s+)?l2\b"

# What the question calls a column, and the columns a list then shows. The first one must be filled when it is counted
_SHOWN = (
    (r"\bsuggested\s+l2(?:\s*pops?)?\b", ("SUGGESTED_L2_POP", "MATCH_BASIS")),
    (r"\b(?:ai\s+)?suggest(?:ed|ions?)\b(?:\s+(?:paths?|routes?|domains?))?|\bmatch\s+basis\b|\breference\s+services?(?:\s+ids?)?\b",
     ("SUGGESTED_PATH", "SUGGESTED_DOMAIN", "SUGGESTED_L2_POP", "MATCH_BASIS", "REFERENCE_SERVICE_ID")),
    (r"\bavailable\s+(?:paths?|routes?|domains?)\b(?:\s+chains?)?", ("AVAILABLE_PATH", "AVAILABLE_DOMAIN_CHAIN")),
    (r"\blast\s+verified\b(?:\s+(?:sites?|nodes?))?(?:\s+(?:ids?|names?))?",
     ("LAST_VERIFIED_SITE", "LAST_VERIFIED_NODE_ID", "LAST_VERIFIED_NODE_NAME")),
    (r"\berror\s*(?:remarks?|reasons?)\b|\bremarks?\b|\breasons?\b", ("ERROR_REMARK",)),
    (r"\berror[\s_]*(?:categor(?:y|ies)|types?|codes?)\b|\berrors?\b", ("ERROR_CATEGORY",)),
    (r"\bpcm\b(?:\s*paths?)?", ("PCM_PATH",)),
    (r"\blast\s+miles?\b", ("LAST_MILE",)),
    (r"\bagw\b(?:\s+(?:sites?|nodes?))?", ("AGW_SITE", "AGW_NODE")),
    (r"\b(?:l2|access)\s*pops?\b", ("L2_POP",)),
    (_VENDOR, ("VENDOR",)),
)
_GROUPS = (("ERROR_CATEGORY", r"error[\s_]*(?:categor(?:y|ies)|types?|codes?)|errors?"), ("LAST_MILE", r"last\s+miles?"),
           ("TECHNOLOGY", r"technolog(?:y|ies)|tech"), ("CIRCLE", r"circles?"), ("STITCHING_STATUS", r"(?:stitching\s+)?status(?:es)?"),
           ("AGW_SITE", r"agws?(?:\s+sites?)?"), ("L2_POP", r"(?:l2|access)\s*pops?"),
           ("VENDOR", r"vendors?|manufacturers?|oems?"))
_ALWAYS_FILLED = {"TECHNOLOGY", "CIRCLE", "STITCHING_STATUS"}
_PLANES = (("UPLANE", r"\bu(?:ser)?[\s-]?plane\b"), ("CPLANE", r"\bc(?:ontrol)?[\s-]?plane\b"), ("MPLANE", r"\bm(?:anagement)?[\s-]?plane\b"))
_LAST_MILE_IS = r"\blast\s+mile\s*(?:is|=|as|on|over|via|type)?\s*(mw|microwave|ubr|ftth|pop)\b|\b(mw|microwave|ubr|ftth|pop)\s+last\s+mile\b"
_NOT_FULLY = r"\bnot\s+(?:fully|completely)\s+stitched\b|\b(?:stitching\s+)?error\s+reports?\b"
_STATUSES = (("STITCHED TILL L2", rf"(?:\bstitched\s+)?(?:only\s+)?{_TILL_L2}"), ("UNSTITCHED", r"\bun[\s-]?stitched\b|\bnot\s+stitched\b"),
             ("FULLY STITCHED", r"\b(?:(?:fully|completely)\s+)?stitched\b"))
_COUNTED = re.compile(r"\bhow\s+many\b|\bcounts?\b|\bnumber\s+of\b|\bkitn[aei]\b|\btotal\b", re.I)
_GLUE = re.compile(r"\b(?:with|where|whose|having|by|per|is|as|along|common|stitch(?:ing)?|services?|paths?|flags?|saath|sath"
                   r"|download|export|(?:in\s+)?excel)\b|§|=", re.I)
# Words the SQL Agent's word list lets pass because its own rules read them. Left over here, they are a lost condition
_UNREAD = re.compile(r"\b(?:no|missing|empty|blank|wise|vendors?|manufacturer|oem|cabinets?|boards?|tac|difference|most|maximum|largest|highest|top)\b", re.I)
_NONE = r"\b(?:no|without|missing|empty|blank)\s+(?:an?\s+|any\s+)?"
_BEHIND = rf"\b(agw|l2|access)(?:\s*pops?|\s+sites?)?\s*(?:is\s+|=\s*)?{_ID}"  # "sites with L2 pop 1234_BR": not that site

_ONLY_HERE = re.compile(rf"\berror[\s_]*(?:categor|remark)|{_TILL_L2}|\bpcm\b|\blast\s+mile\b|\bavailable\s+(?:path|route|domain)|\blast\s+verified\b"
                        r"|\bsuggested\s+(?:path|route|l2|domain)|\bmatch\s+basis\b|\breference\s+service|\bstitching\s+error\s+report"
                        rf"|\berror\s+report\b.*\bsuggest|{_CODE}", re.I)
_ONE_SITES = re.compile(r"\bagw\b|\b(?:l2|access)\s*pop\b", re.I)  # "AGW of 0456_BR"; without a site, NETIQ's page has the AGWs
_MEANING = re.compile(r"^\s*(?:what\s+(?:is|are|does|do|if)|why|how\s+(?:is|are|does|do|to)|define|explain|describe|meaning)\b"
                      r"|\bmean\w*\b|\bmatlab\b|\bkya\s+h(?:ai|ota|oti)\b", re.I)
_NUMBER = re.compile(rf"{_COUNTED.pattern}|[\s-]wise\b|\btop\b", re.I)

CANT_READ = ("I can't read the error categories, paths and suggestions of stitching right now, so I haven't given a list or a number "
             "that could be wrong. You can ask for the totals, for example 'stitching summary of Bihar', or for one site, for example "
             "'why is BR0456 not stitched'. If this keeps happening, please tell the NETIQ team.")


def about(question: str) -> bool:
    """The question names something only this table has."""
    return bool(_ONLY_HERE.search(question) or _ONE_SITES.search(question) and re.search(_ID, question, re.I))


def asks(question: str, circles_of: Callable[[str], list[str]] = circles_in_text) -> bool:
    """`about`, and it wants records or a number: "what is a PCM path" is for the documents, "... of 0456_BR" is not."""
    return about(question) and (not _MEANING.search(question) or bool(
        _NUMBER.search(question) or re.search(_ID, question, re.I) or circles_of(question)))


def table_of(column: str) -> str:
    """The vendor is no column of this table: it is the vendor of the row's RAN node."""
    return "NODE_DATA" if column == "VENDOR" else TABLE


def names_vendor(question: str) -> bool:
    return bool(re.search(rf"{_VENDOR}|\b(?:{'|'.join(VENDORS)})\b", question, re.I))


@dataclass(frozen=True)
class Reading:
    filters: tuple[SQLFilterSpec, ...]
    groups: tuple[str, ...]
    columns: tuple[str, ...]  # what a list shows
    counts: bool
    distinct: str | None  # count sites or nodes, not rows
    versus: bool  # "compare Bihar and Punjab": a number for each circle
    limit: int | None  # "first 20"
    rest: str  # the words not read here


def read(question: str) -> Reading:
    text = question
    filters: list[SQLFilterSpec] = []

    def take(pattern: str) -> re.Match | None:
        nonlocal text
        found = re.search(pattern, text, re.I)
        if found:
            text = re.sub(pattern, " § ", text, flags=re.I)
        return found

    def add(column: str, operator: str, value: object = None) -> None:
        filters.append(SQLFilterSpec(object_name=table_of(column), column_name=column, operator=operator, value=value,
                                     bind_name=None if value is None else column.lower()))

    codes = {c.upper() for c in re.findall(_CODE, text, re.I)}
    if len(codes) == 1:
        take(_CODE)
        add("ERROR_CATEGORY", "INSTR_GT_0", codes.pop())  # one row can hold several, joined with "|"
    if re.search(r"\b(?:sites|services|nodes)\b", text, re.I) and (pop := take(_BEHIND)):
        add("AGW_SITE" if pop[1].lower() == "agw" else "L2_POP", "UPPER_TRIM_EQ", (pop[2].upper(),))
    ids = {i.upper() for i in re.findall(_ID, text, re.I)}
    one = len(ids) == 1
    if one:
        value = ids.pop()
        node = take(rf"\b(?:ran\s+)?node\s+(?:id\s+)?{_ID}")
        site = take(rf"\bsite\s+(?:id\s+)?{_ID}") or re.fullmatch(r".*_[A-Z]{2}|[A-Z]{2}\d+", value)  # 0456_BR, BR0456
        take(_ID)
        add("RAN_NODE_ID" if node or not site else "SITE_ID", "UPPER_TRIM_EQ", (value,))

    report = take(_NOT_FULLY)
    if report:
        take(r"\bwithout\s+(?:ai\s+)?suggest\w*")  # the report's name: it has no suggestions
    statuses = tuple(name for name, words in _STATUSES if take(words)) or (("STITCHED TILL L2", "UNSTITCHED") if report else ())
    if statuses:
        add("STITCHING_STATUS", "UPPER_TRIM_EQ", statuses)
    if mile := take(_LAST_MILE_IS):
        value = (mile[1] or mile[2]).upper()
        add("LAST_MILE", "INSTR_GT_0", "MW" if value == "MICROWAVE" else value)
    planes = [name for name, words in _PLANES if re.search(words, text, re.I)]
    if len(planes) == 1:  # a node's services are joined: "CPLANE|UPLANE"
        take(dict(_PLANES)[planes[0]])
        add("SERVICE_PLANE", "INSTR_GT_0", planes[0])
    techs = tuple(dict.fromkeys(t.upper() for t in re.findall(r"\b[245]g\b", text, re.I)))
    if techs:
        add("TECHNOLOGY", "=", techs)

    vendors = tuple(v.upper() for v in VENDORS if take(rf"\b{v}\b"))
    if vendors:
        add("VENDOR", "UPPER_TRIM_EQ", vendors)

    groups = [column for column, name in _GROUPS if take(
        rf"\b(?:{name})[\s-]*wise\b|\b(?:by|per|each|every)\s+(?:{name})\b|\b(?:top(?:\s+\d+)?|most\s+common)\s+(?:{name})\b"
        rf"|\bwhich\s+(?:{name})\b(?=.*\b(?:most|max\w*|highest)\b)|\b(?:breakdown|distribution|split)\s+(?:of|by)\s+(?:{name})\b")]
    if not groups and not one and take(r"\berror\s+categories\b"):  # "list the error categories in Bihar"
        groups = ["ERROR_CATEGORY"]
    versus = bool(re.search(r"\bcompare\b|\bversus\b|\bvs\b", text, re.I))
    counts = bool(groups or versus or _COUNTED.search(text))
    distinct = None
    empty = [columns for words, columns in _SHOWN if take(f"{_NONE}(?:{words})")]
    for columns in empty:
        add(columns[0], "IS_NULL")
    shown = [columns for words, columns in _SHOWN if take(words)]
    if counts:
        distinct = "SITE_ID" if re.search(r"\bsites?\b", text, re.I) else "RAN_NODE_ID" if re.search(r"\bnodes?\b", text, re.I) else None
    if mile and ("LAST_MILE",) not in shown:
        shown.append(("LAST_MILE",))
    # "sites with a suggested path": the empty ones are no answer. One site's empty value is one
    filled = [c for c in groups if c not in _ALWAYS_FILLED]
    filled += [columns[0] for columns in shown if columns[0].startswith("SUGGESTED") or counts or not statuses]
    if not one and not report:
        for column in dict.fromkeys(filled):
            if column not in {f.column_name for f in filters}:
                add(column, "IS_NOT_NULL")

    columns = ["CIRCLE", "SITE_ID", *(["SERVICE_ID"] if re.search(r"\bservices?\b", text, re.I) else []), "RAN_NODE_ID", "TECHNOLOGY",
               "STITCHING_STATUS"]
    if report or not (shown or empty):
        columns += ["ERROR_CATEGORY", "ERROR_REMARK", "LAST_VERIFIED_SITE", "AVAILABLE_PATH"]
    columns += [c for part in shown for c in part]
    if groups:
        take(r"\b(?:most|max\w*|highest|largest|top(?:\s+\d+)?)\b")  # the largest group comes first
    first = take(r"\b(?:first|top)\s+(\d+)\b")
    rest = _UNREAD.sub(" without ", _GLUE.sub(" ", text))
    return Reading(tuple(filters), tuple(groups), tuple(dict.fromkeys(columns)), counts, distinct, versus,
                   int(first[1]) if first else None, rest)
