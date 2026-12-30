"""NETIQ's Stitching page in the chat (24 Dec): which of its numbers a question asks, and that number in words.

Each part of the page has its own report: the top cards, the AI inferred status and the average confidence come from the
summary; the map's panel from the BOQ; the chart (4GU, 4GC, 5GU, 5GC, 2G) and its NOC insight from the technology statistics;
the circles from the circle statistics. A list ("unresolved services in Punjab") is the stitching report, with NETIQ's own
filters (`report_filters`). NETIQ counts sites by their best status: a site with one stitched service is Stitched.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any, Callable

from app.llms.report_selector import STITCH_STATUS_LIST, UNSTITCHED
from src.session.identity import circle_name, circles_in_text

REPORT, SUMMARY, BOQ = "STITCHING_END_TO_END_SERVICE_REPORT", "STITCHING_SUMMARY", "STITCHING_BOQ"
CIRCLES, TECH = "STITCHING_CIRCLE_STATS", "STITCHING_TECH_PLANE"
LINKS, CONFIDENCE = "STITCHING_LINK_TYPES", "STITCHING_CONFIDENCE"
PAGE = {SUMMARY, BOQ, CIRCLES, TECH, LINKS, CONFIDENCE}


@dataclass(frozen=True)
class Ask:
    """One number, chart or panel of the page. `refusal`: NETIQ doesn't have it, said in words."""
    report_id: str = ""
    figure: str = ""
    statuses: tuple[str, ...] = ()
    filters: dict[str, Any] = field(default_factory=dict)
    item: Any = None        # the node type, the plane, the link type
    limit: int = 0          # "top 5 circles"
    each_circle: bool = False  # "circle wise average confidence": one call for each circle
    lowest: bool = False
    refusal: str = ""


# ------------------------------------------------------------------------------------------- the words of the page
STATUS = (("UNRESOLVED", re.compile(UNSTITCHED.pattern + r"|\bunresolved\b", re.I)), ("STITCHED", re.compile(r"\bfully\s+stitched\b", re.I)),
          ("PARTIAL", re.compile(r"\bpartial\w*(?:\s+stit?ch\w*)?", re.I)),
          ("SUGGESTED", re.compile(r"\b(?:ai[\s-]+)?suggest(?:ed|ions?)\b", re.I)),
          ("ERROR", re.compile(r"\b(?:stitching\s+)?errors?\b", re.I)),
          ("STITCHED", re.compile(r"\bstit?ched\b(?!\s+(?:report|data|output|vlan|ip|network|map)\b)", re.I)))  # after "partially stitched"
STATUSES = {"STITCHED", "PARTIAL", "UNRESOLVED", "SUGGESTED", "ERROR"}
# A status: its number of sites in NETIQ's summary, and its words in a question
SITES = {"STITCHED": ("stitched", "stitched"), "PARTIAL": ("partial", "partially stitched"),
         "UNRESOLVED": ("unresolved", "unstitched"), "SUGGESTED": ("aiSuggested", "suggested")}
PLANE = (("UPLANE", re.compile(r"\bu(?:ser)?[\s-]?plane\b", re.I)),
         ("CPLANE", re.compile(r"\bc(?:ontrol)?[\s-]?plane\b", re.I)),
         ("MPLANE", re.compile(r"\bm(?:anagement|gmt)?[\s-]?plane\b", re.I)), ("ABIS", re.compile(r"\babis\b", re.I)))
PLANE_NAMES = {"UPLANE": "user plane", "CPLANE": "control plane", "MPLANE": "management plane", "ABIS": "Abis"}
ONE_SITE = re.compile(r"\b[A-Z]{2,3}\d{3,}[A-Z0-9_-]*\b", re.I)
_NAMED_ID = re.compile(r"\b(?:site|service)(?:\s+id)?\s+(?!\d+g\b)((?=[\w./-]*\d)[\w./-]{3,})", re.I)  # "site BHGAY-58_BR", "service ID S123"
# "confidence < 80%", "confidence between 60 and 80": NETIQ's min / max confidence score (whole numbers 0-100)
SCORE = re.compile(r"\bconfidence(?:\s+scores?)?\s*(?:is\s+|of\s+)?(?:(?P<op><=|>=|<|>|below|under|less\s+than|above|over|more\s+than|at\s+least"
                   r"|at\s+most)\s*(?P<n>\d{1,3})|(?:between|from)\s+(?P<lo>\d{1,3})\s*%?\s*(?:and|to|-)\s*(?P<hi>\d{1,3}))\s*%?", re.I)
_LOW_SCORE = re.compile(r"\blow(?:er)?[\s-]+(?:stitching\s+)?confidence\b|\bconfidence\s+is\s+low\b", re.I)

_STITCH = re.compile(r"\bstit?ch|\bun-?stit?ch", re.I)
_PAGE_WORDS = re.compile(r"\bnoc\s+insights?\b|\bai[\s-]+(?:inferred\s+status|stitched)\b|\bpath\s+status\b|\b[45]g[\s-]?[uc]\b|"
                         r"\bsuggested\s+sites\b", re.I)
_NOT_A_FIGURE = re.compile(
    r"^\s*(?:why|how\s+(?:is|are|does|do|did|can|to)\b)|\bcalculat|\bmeans?\b|\bmeaning\b|\bmatlab\b|\bcache\b|\bdefin|\bexplain\b|\blogic\b|"
    r"\balgorithm\b|\brules?\b|\bsteps?\b|\bwho\s+can\b|\bcolumns?\b|\bcolumn\s+names?\b|\braw\b|"
    r"\b(?:nokia|ericsson|huawei|zte|samsung|ceragon|siklu)\b", re.I)
_HOW_IS_IT = re.compile(r"^\s*how(?:'s|\s+is)\s+(?:the\s+)?stit?ching\s+(?:in|of|for|going|doing|now|today)\b", re.I)
_WHAT_IS_IT = re.compile(r"^\s*what(?:'s|\s+is|\s+are)\s+(?:an?\s+)?(?:noc\s+insights?|ai[\s-]+\w+(?:\s+status)?|path\s+status|map\s+view)\s*\??\s*$", re.I)
_COUNT = re.compile(r"\b(?:how\s+many|count|number\s+of|total|kitn\w+|percent\w*|compare|comparison|vs|versus|top|most|highest|least|lowest|"
                    r"fewest|statistics|stats|figures?|kpis?)\b|%", re.I)
_ASKS_COUNT = re.compile(r"\b(?:how\s+many|count|number\s+of|total|kitn\w+|percentage|which\s+circles?)\b", re.I)
_LIST = re.compile(r"\b(?:list|records?|rows?|reports?|details\s+of|vlans?|ips?|hops?)\b", re.I)
_REPORT_ITSELF = re.compile(r"\b(?:reports?|records?|rows?)\b", re.I)
_WHOLE = re.compile(r"\b(?:summary|overview|status|complete|completed|completion|done|coverage|progress|percent\w*|kitn\w+|cards?|kpis?|dashboard|"
                    r"page|statistics|stats|health|performance|quality|rate|compar\w*|vs|versus)\b|%", re.I)
_PERCENT = re.compile(r"\bpercent\w*\b|%|\bpct\b|\bratio\b|\brate\b", re.I)
_HOP_AVERAGE = re.compile(r"\b(?:average|avg|mean)\b.*\bhops?\b|\bhops?\b.*\b(?:average|avg|per\s+(?:path|service))\b", re.I)
_HISTORY = re.compile(r"\btrends?\b|\bhistory\b|\bover\s+time\b|\bgrowth\b|\b(?:last|previous|past)\s+(?:\d+\s+)?(?:days?|weeks?|months?|years?)\b|"
                      r"\b(?:day|week|month)[\s-]*wise\b|\bimproved?\b", re.I)
_CIRCLE_WISE = re.compile(r"\bcircle[\s-]*wise\b|\b(?:by|per|each|every|which|across|all|top|bottom)\s+(?:the\s+)?(?:\d+\s+)?circles?\b", re.I)
_HAS_DATA = re.compile(r"\bcircles?\b.*\b(?:ha(?:s|ve)|with|without|no|not)\b.*\bstit?ching\b(?!\s+(?:percent|%))|\bstit?ching\s+data\b.*\bcircles?\b", re.I)
_TECH_WISE = re.compile(r"\b(?:technology|technologies|tech|plane)[\s-]*wise\b|\b(?:by|per|each|which)\s+(?:technology|technologies|tech|plane)\b|"
                        r"\bsite\s+stat\w+\b|\b[45]g[\s-]?[uc]\b|\bnoc\s+insights?\b|\b4g\s+(?:vs|versus|and)\s+5g\b", re.I)
_INSIGHT = re.compile(r"\binsights?\b|\bwhich\s+(?:technology|tech|plane)\b", re.I)
_TOP = re.compile(r"\b(?:top|bottom)\s+(\d{1,2})\b", re.I)
_LOWEST = re.compile(r"\b(?:lowest|least|fewest|minimum|worst|bottom)\b", re.I)
_LINK_WISE = re.compile(r"\blink[\s-]*types?\b(?!\s*(?:is\b|=|contains\b))", re.I)
_MEDIA = (("MW", re.compile(r"\bmw\b|\bmicrowave\b", re.I)), ("UBR", re.compile(r"\bubr\b", re.I)),
          ("FTTH", re.compile(r"\bftth\b|\bfib(?:er|re)\b", re.I)), ("L2", re.compile(r"\bl2\b", re.I)), ("L3", re.compile(r"\bl3\b", re.I)),
          ("Wireline", re.compile(r"\bwireline\b", re.I)))
_OVER = re.compile(r"\b(?:over|via|through|using|on)\s+(?:the\s+)?(?=(?:mw|microwave|ubr|ftth|fib(?:er|re)|l2|l3|wireline)\b)", re.I)
_CONFIDENCE_WISE = re.compile(r"\bconfidence\b.*\b(?:ranges?|distribution|spread|buckets?|histogram|bands?|breakdown|wise)\b", re.I)

# How stitching works: parts of the logic ("the steps", "the flags"), and words only the logic has ("hop chain", "Default_AP")
_LOGIC_PART = re.compile(
    r"\b(?:steps?|logic|rules?|algorithm|layers?|inputs?|feeds?|examples?|formula|flags?|categor(?:y|ies)|score\s+(?:bands?|ranges?)|points?|"
    r"conditions?|targets?|thresholds?|alert\s+limits?|improvements?|enhancements?|placeholders?|entity|who\s+changed|fix|improve|increase|raise|flow|samjha\w*|"
    r"apis?|difference|explain|describe|used\s+for|(?:done|made)\s+by|owns?|owner)\b", re.I)
_LOGIC_OF = re.compile(r"\bstit?ch|\bconfidence\s+score|\bai\s+audit\b", re.I)
_LOGIC_TERM = re.compile(
    r"^\s*(?:what\s+(?:if|happens)|agar)\b.*\b(?:vlans?|wireline|mw|ubr|ftth|ran\s+node|cascade|gateway)\b|"
    r"\bparent\s+(?:tx|transmission|node|uniqueness|rule)|\bprobability\s+match|\bconnection\s+hierarchy\b|\bcloud\s+connection\b|\bip\s+cloud\b|\bdefault\s+lat\w*\b|"
    r"\bfree\s+inventory\b|\binventory\s+mismatch\s+remark|\bscore\s+breakdown\b|\bconfidence\s+levels?\b|\bgives?\s+\d+\s+points?\b|"
    r"^\s*(?:no|missing|blank|suspect|gateway|vlan|mw|ubr|ftth|l2|agw|tx|free|proximity)_\w+(?:\s+(?:flag|error))?\s*\??\s*$|\b[57]0\s*(?:%|percent)\s+threshold\b|\bhop\s+chains?\b|\bproximity\b|\bloop\s+(?:prevention|avoid)|\bhaversine\b|\bsame[\s-]service\b|"
    r"\b(?:alternate|another)\s+ip\b|\bkey\s+id\b|\bcondition\s+[a1-4]\b|\bcase\s+[a-d]\b|\bgap\s+types?\b|\bfeedback\s+loop\b|"
    r"\b(?:coloco|default|infered|inferred)[_\s](?:ap|agw|mw)\b|\bservice\s+type\b|\bvlan\s+(?:match(?:ing)?|group)\b|"
    r"\b(?:internal|external)\s+links?\b|\binternal\s+(?:or|and|vs)\s+external\b|\b(?:6|10)\s*km\b|\bl[23]_(?:me|loc|port)_\w+.*\b(?:kya|kaha\w*|where|from|mean\w*|matlab)\b|"
    r"\bremarks?\b.*\b(?:shown|when|mean\w*)\b|\bexamples?\b.*\bpaths?\b|\bmw\b.*\bubr\b.*\b(?:which\s+one|kaun\w*|choose|chosen|prefer\w*|priority)\b|"
    r"\b(?:default|preferred|priority|chosen)\b.*\b(?:interfaces?|ports?)\b|\bports?\b.*\b(?:priority|preferred|chosen)\b|"
    r"\bcore\s+node\b.*\b(?:plane|used|kaunsa)\b|\bplane\b.*\bcore\s+node\b|\b(?:which|what|kaunsa)\b.*\bplane\b.*\bcore\b|\bagw\b|\baccess\s+pop\b|"
    r"\bwhat\s+does\s+stit?ching\s+do\b|\bplanes?\b.*\b(?:defined|classified)\b|\bvlans?\b.*\b(?:wireline|mw)\b.*\b(?:which\s+one|chosen|prefer\w*)\b|"
    r"\bwireline\s+(?:vs|or|versus)\s+mw\b|\bmw\s+(?:vs|or|versus)\s+wireline\b|\bai\s+suggestions?\b.*\b(?:change|appl\w+|written|automatic\w*)\b|"
    # an error or a flag by its name, with "cause", "meaning", "fix"; "services with NO_TX_NODE" are records
    r"\b(?:no|missing|blank|suspect|gateway|vlan|mw|ubr|ftth|l2|agw|tx|free|proximity)_\w+.*\b(?:cause|reason|mean\w*|matlab|kya|kyu\w*|kyo\w*|kaise|why|fix|solve)\b|"
    r"\b(?:cause|reason|meaning|why|fix|solve)\b.*\b(?:no|missing|blank|suspect|gateway|vlan|mw|ubr|ftth|l2|agw|tx|free|proximity)_\w+", re.I)
_RECORDS_WANTED = re.compile(r"^\s*(?:show|list|give|get|export|download|fetch|display|find|count|pull|open)\b|\blist\b", re.I)
_NEVER_LOGIC = re.compile(r"[\s-]wise\b|\b(?:sites?|services?|nodes?|records?|links?|paths?)\s+(?:with|where|having|whose)\b|\bflags?\s+(?:is|=|contains)\b", re.I)
# "What score does stitched till L2 have": the score a status stands for, not the score of records
_SCORE_OF_STATUS = re.compile(
    r"^(?=.*\bscores?\b)(?=.*\b(?:(?:un)?stitched|partial|suggested|unresolved)\b)"
    r"(?!.*\b(?:sites|services|nodes|hops|links|records|average|avg|mean|above|below|under|over|less|more|than|between|how\s+many)\b)", re.I)
_PARTS_COUNTED = re.compile(r"\b(?:points?|steps?|layers?|conditions?|categor(?:y|ies)|phases?|types?\s+of)\b", re.I)

# The map's panel: its three groups and their parts, as on the screen; then what else the same reply counts
_GROUPS = (("RAN", "nodes", (("eNodeB", "enodebSites"), ("gNodeB", "gnodebSites"), ("SRAN", "sranSites"))),
           ("Transport", "nodes", (("Microwave", "mwNodes"), ("UBR", "ubrNodes"), ("Fiber", "ftthNodes"))),
           ("Core", "nodes", (("Control Plane", "cplaneCore"), ("User Plane", "uplaneCore"), ("Abis", "abisCore"))))
_MAP = re.compile(r"\bmap\s+view\b|\bmap\s+(?:details|panel)\b|\bboq\b|\bbill\s+of\s+quantit", re.I)
_LINK = r"\s+(?:radio\s+)?links?\b"
_ITEMS = tuple((re.compile(rf"\b(?:{words})", re.I), name, key) for words, name, key in (
    ("(?:mw|microwave)" + _LINK, "Microwave links", "mwLinks"), ("ubr" + _LINK, "UBR links", "ubrLinks"),
    ("(?:ftth|fib(?:er|re))" + _LINK, "Fiber links", "ftthLinks"), ("wireline" + _LINK, "Wireline links", "wirelineLinks"),
    (r"l2\s+circuits?\b", "L2 circuits", "l2Circuits"), (r"l3\s+circuits?\b", "L3 circuits", "l3Circuits"),
    (r"(?:2g|gsm)\s+cells?\b", "2G cells", "cells2g"), (r"(?:4g|lte)\s+cells?\b", "4G cells", "cells4g"), (r"(?:5g|nr)\s+cells?\b", "5G cells", "cells5g"),
    (r"(?:enodebs?|enbs?)\b", "eNodeB", "enodebSites"), (r"(?:gnodebs?|gnbs?)\b", "gNodeB", "gnodebSites"), (r"bts\b", "BTS", "btsSites"),
    (r"(?:sran|single\s+ran)\b", "SRAN", "sranSites"), (r"(?:control|c)[\s-]?plane\s+(?:core|nodes?)\b", "Control Plane core nodes", "cplaneCore"),
    (r"(?:user|u)[\s-]?plane\s+(?:core|nodes?)\b", "User Plane core nodes", "uplaneCore"), (r"abis\s+(?:core|nodes?)\b", "Abis core nodes", "abisCore"),
    (r"(?:mw|microwave)(?:\s+(?:nodes?|sites?))?\b", "Microwave nodes", "mwNodes"), (r"ubr(?:\s+(?:nodes?|sites?))?\b", "UBR nodes", "ubrNodes"),
    (r"(?:ftth|fib(?:er|re))(?:\s+(?:nodes?|sites?))?\b", "Fiber nodes", "ftthNodes"), (r"wireline(?:\s+nodes?)?\b", "Wireline nodes", "wirelineNodes"),
    (r"l2\s+nodes?\b", "L2 nodes", "l2Nodes"), (r"l3\s+nodes?\b", "L3 nodes", "l3Nodes"),
    (r"ran\s+nodes?\b", "RAN", None), (r"transport(?:\s+nodes?)?\b|transmission\s+nodes?\b", "Transport", None), (r"core(?:\s+nodes?)?\b", "Core", None)))
_NODE_TECH = {"eNodeB": "4G", "gNodeB": "5G", "BTS": "2G"}

MSG_ONE_STATUS = (
    "NETIQ's stitching report shows one status at a time, so I haven't shown any records. Please ask for one, for example "
    "'stitched services in Gujarat'. For the number of sites in every status, ask 'stitching summary of Gujarat'.")
HOPS_NOTE = " Each record is one hop of a path, so one service can have several records."


def best_status_note(status: str | None) -> str:
    """NETIQ lists a Partial service only when its site has no Stitched one (and so on down): said with a count of services."""
    better = {"PARTIAL": "Stitched", "SUGGESTED": "Stitched or Partial", "UNRESOLVED": "Stitched, Partial or Suggested"}.get(status or "")
    return f" NETIQ counts them only at sites that have no {better} service." if better else ""


_NO_HOPS = ("NETIQ doesn't work out the average number of hops in a path, so I can't give it. I can show the hops of one site's path "
            "(ask 'E2E path <site ID>') or how many hops go over each link type (ask 'link type wise stitching in Gujarat').")
NO_HISTORY = ("NETIQ keeps only its latest stitching result, so I can't show a trend or an earlier date. Ask without the date for the "
              "latest numbers, for example 'stitching summary of Gujarat'.")
_NOT_BY_NODE = ("NETIQ counts stitched, partial and unresolved sites by technology, plane and circle, not by {0}, so I haven't given a "
                "number that would ignore it. You can ask 'how many stitched 4G sites in Gujarat' or 'how many {0} in stitching in Gujarat'.")
_NO_DATA = "NETIQ has no stitching data yet"


def asks_logic(question: str, circles_of: Callable[[str], list[str]] = circles_in_text) -> bool:
    """How stitching works ("the steps", "which port is chosen", "NO_TX_NODE cause"): the documents answer it. False for
    NETIQ's numbers and records, and for one site or circle."""
    no_planes = re.sub(r"\b[ucm]p\b(?=.*\bplanes?\b)", " ", question, flags=re.I)  # "MP" is a circle too
    if _NEVER_LOGIC.search(question) or one_id(question) or circles_of(no_planes) or (_ASKS_COUNT.search(question) and not (
            _PARTS_COUNTED.search(question) or _SCORE_OF_STATUS.search(question))):
        return False
    if _SCORE_OF_STATUS.search(question):
        return True
    if _LOGIC_OF.search(question) and _LOGIC_PART.search(question):
        return True
    return bool(_LOGIC_TERM.search(question)) and not _RECORDS_WANTED.search(question)


def one_id(question: str) -> str | None:
    """The one site or service a question names: NETIQ's stitching search takes either."""
    found = list(dict.fromkeys(_NAMED_ID.findall(question) or ONE_SITE.findall(question)))
    return found[0] if len(found) == 1 else None


def statuses_in(question: str) -> list[str]:
    """Every stitching status a question names: "partially stitched" is PARTIAL only."""
    found = []
    for status, words in STATUS:
        if words.search(question):
            question = words.sub(" ", question)
            found.append(status)
    return list(dict.fromkeys(found))


def is_about(question: str, last_report: str | None) -> bool:
    """"Confidence below 80" is NETIQ's own stitching filter here, not a column of another report."""
    return bool(_STITCH.search(question)) or (last_report or "").startswith("STITCHING_")


def score_asked(question: str) -> tuple[dict[str, int], str]:
    """({min / max confidence score}, the question without it)."""
    found, m = {}, SCORE.search(question)
    if m and m["op"]:
        op, n = re.sub(r"\s+", " ", m["op"].lower()), min(int(m["n"]), 100)
        if op in ("<", "below", "under", "less than", "<=", "at most"):
            found["maxConfidenceScore"] = n if op in ("<=", "at most") else max(n - 1, 0)
        else:
            found["minConfidenceScore"] = n if op in (">=", "at least") else min(n + 1, 100)
    elif m:
        lo, hi = sorted(min(int(m[k]), 100) for k in ("lo", "hi"))
        found = {"minConfidenceScore": lo, "maxConfidenceScore": hi}
    elif low := _LOW_SCORE.search(question):  # NETIQ's own "Low Confidence" list: a score below 80
        return {"maxConfidenceScore": 79}, question[:low.start()] + " " + question[low.end():]
    return found, question[:m.start()] + " " + question[m.end():] if m else question


def _tech(question: str) -> str | None:
    found = {t.upper() for t in re.findall(r"\b([245]g)(?:[\s-]?[uc])?\b", question, re.I)}
    return found.pop() if len(found) == 1 else None


def _plane(question: str) -> str | None:
    short = re.search(r"\b[45]g[\s-]?([uc])\b", question, re.I)
    return {"U": "UPLANE", "C": "CPLANE"}[short[1].upper()] if short else next((p for p, words in PLANE if words.search(question)), None)


def _item(question: str) -> tuple[str, str | None] | None:
    return next(((name, key) for words, name, key in _ITEMS if words.search(question)), None)


def asked(question: str, on_page: bool = False) -> Ask | None:
    """The number of the Stitching page a question asks. None: a list, one site, a meaning, or not about the page.
    `on_page`: the last answer was one of the page's numbers, so "and partial?" needs no word "stitching"."""
    about = on_page or _STITCH.search(question) or _PAGE_WORDS.search(question) or STITCH_STATUS_LIST.search(question)
    if _HOW_IS_IT.search(question):
        question = f"stitching summary {question[question.lower().index('ing') + 3:]}"
    if not about or _WHAT_IS_IT.search(question) or _NOT_A_FIGURE.search(question) or ONE_SITE.search(question) or _NAMED_ID.search(question):
        return None
    if _HOP_AVERAGE.search(question):
        return Ask(refusal=_NO_HOPS)
    if _HISTORY.search(question):
        return Ask(refusal=NO_HISTORY)
    named = statuses_in(re.sub(r"\bai[\s-]+stit?ched\b|\bpath\s+status\b", " ", question, flags=re.I))
    statuses = tuple(s for s in SITES if s in named)
    count, score = bool(_COUNT.search(question)), score_asked(question)[0]
    tech, plane = _tech(question), _plane(question)
    by = {k: v for k, v in (("technology", tech), ("planeType", plane)) if v}
    one_status = {"stitchingStatus": statuses[0]} if len(statuses) == 1 else {}
    item, each = _item(question), bool(_CIRCLE_WISE.search(question))
    if _REPORT_ITSELF.search(question) and not on_page and not statuses and not re.search(
            r"\b(?:summary|overview|percent\w*|sites|services|link[\s-]*types?|statistics|insights?|ranges?|average|avg)\b|%", question, re.I):
        return None  # "total count of all circle stitching reports": the report's own records

    if _HAS_DATA.search(question) and each and not statuses and not re.search(r"\b(?:most|highest|least|lowest|fewest|best|worst)\b", question, re.I):
        return Ask(CIRCLES, "data", lowest=bool(re.search(r"\b(?:no|not|without|missing)\b|n't\b", question, re.I)))
    if each and not score and not re.search(r"\bconfidence\b", question, re.I) and not (item and not statuses) and not _MAP.search(question):
        top = _TOP.search(question)
        single = re.search(r"\bwhich\s+circle\b(?!s)", question, re.I) and _COUNT.search(question)
        return Ask(CIRCLES, "percent" if _PERCENT.search(question) else "status", statuses or ("STITCHED",), by,
                   limit=int(top[1]) if top else 1 if single else 0, lowest=bool(_LOWEST.search(question)))
    media = next((m for m, words in _MEDIA if words.search(question)), None)
    if _LINK_WISE.search(question) or (count and media and re.search(r"\bhops?\b", question, re.I)):
        return Ask(LINKS, "links", statuses, {**one_status, **({"technology": tech} if tech else {})}, item=media)
    if _CONFIDENCE_WISE.search(question):
        return Ask(CONFIDENCE, "ranges", statuses, {**one_status, **({"technology": tech} if tech else {})})
    if score:
        return Ask(SUMMARY, "scored", statuses, {**one_status, **score, **by}, each_circle=each) if _ASKS_COUNT.search(question) else None
    if re.search(r"\bconfidence\b", question, re.I):
        return None if re.search(r"\b(?:where|list|report)\b", question, re.I) else Ask(
            SUMMARY, "confidence", statuses, {**one_status, **({"technology": tech} if tech else {})}, item=plane, each_circle=each)
    if _MAP.search(question) and not item:
        return Ask(BOQ, "map", each_circle=each)
    # "how many eNodeB", "MW links in the stitching map": the map's panel, which knows no status
    if item and item[0] in _NODE_TECH and statuses and count:  # NETIQ's summary splits by technology: an eNodeB is 4G
        return Ask(SUMMARY, "status", statuses, {"technology": _NODE_TECH[item[0]]}, item=item[0])
    if item and (count or _MAP.search(question)) and not re.search(r"\bservices?\b", question, re.I):
        return Ask(refusal=_NOT_BY_NODE.format(item[0] if item[1] else f"{item[0]} nodes")) if statuses else Ask(
            BOQ, "map", item=item, each_circle=each)
    if _LIST.search(question) and not on_page and not re.search(r"\b(?:summary|overview|percent\w*)\b|%|\bhow\s+many\s+(?:sites|services)\b", question, re.I):
        return None  # "how many records are in the stitching report", "stitched report": the list itself
    if _TECH_WISE.search(question):
        figure = "most" if _INSIGHT.search(question) else "chart"
        several = tuple(t for t in ("2G", "4G", "5G") if re.search(rf"\b{t}\b", question, re.I))
        return Ask(TECH, figure, statuses, by, item=several if len(several) > 1 else None, lowest=bool(_LOWEST.search(question)))
    if re.search(r"\bservices?\b", question, re.I) and count and len(statuses) < 2 and not _WHOLE.search(re.sub(r"\bkitn\w+", " ", question)):
        return Ask(SUMMARY, "services", statuses, {**one_status, **({"technology": tech} if tech else {})}, item=plane)
    if re.search(r"\bai[\s-]+(?:inferred|stitched|analysis)\b|\bpath\s+status\b|\bpotential\s+improvement\b", question, re.I):
        return Ask(SUMMARY, "ai")
    if re.search(r"\berrors?\b", question, re.I) and (count or on_page) and not statuses:  # "partial and errors": see `_summary`
        return Ask(SUMMARY, "errors", filters=by)
    if tech and plane and (count or on_page) and "SUGGESTED" not in statuses:
        return Ask(TECH, "chart", statuses, by)
    if statuses and (count or on_page or _STITCH.search(question) and _WHOLE.search(question)) and not (
            _WHOLE.search(question) and not count and statuses == ("STITCHED",) and re.search(r"\bstatus\b", question, re.I)):
        return Ask(SUMMARY, "status", statuses, by)
    if re.search(r"\bsites?\b", question, re.I) and count and not _WHOLE.search(question):
        return Ask(SUMMARY, "sites", item=tech)
    if _PERCENT.search(question):
        return Ask(SUMMARY, "status", ("STITCHED",), by)  # "stitch %", "stitch rate"
    if _WHOLE.search(question):
        return Ask(SUMMARY, "all", filters=by)
    return None


_SMALL = re.compile(r"(?:and|also|now|then|ok|only|just|what|about|how|many|much|show|give|tell|me|the|a|for|in|of|is|are|there|by|with|vs|versus|or|has|have|"
                    r"which|most|least|highest|lowest|fewest|top|total|number|count|please|aur|ab|kitn\w+|ka|ki|ke|hai|me|mein|sites?|services?|paths?|"
                    r"\d+|overall|wise|each|per|all|circles?)", re.I)
_PAGE_WORD = re.compile(r"(?:un)?-?stit?ch\w*|partial\w*|unresolved|suggest\w*|errors?|percent\w*|%|[245]g[uc]?|user|control|plane|abis|average|avg|confidence|"
                        r"scores?|ranges?|technolog\w+|tech|link|types?|noc|insights?|map|view|details|status|summary|ai|inferred|path|circle-?wise", re.I)


def stays_on_page(question: str, last_report: str) -> bool:
    """"And partial?", "only 5G", "technology wise": nothing but words of the page. "How many 4G cells" is a report of its own."""
    if last_report == BOQ and _item(question):
        question = next(words for words, *_ in _ITEMS if words.search(question)).sub(" partial ", question)
    tokens = re.findall(r"[\w-]+|%", question)
    return all(_SMALL.fullmatch(t) or _PAGE_WORD.fullmatch(t) for t in tokens) and any(_PAGE_WORD.fullmatch(t) or re.fullmatch("circles?|wise", t, re.I) for t in tokens)


def narrowed(question: str, last_report: str) -> dict[str, Any]:
    """"Only partial", "only 5G" after the stitching report or a number of the page: NETIQ's filters for it, or {}."""
    if not stays_on_page(question, last_report):
        return {}
    statuses, tech, plane = statuses_in(question), _tech(question), _plane(question)
    if len(statuses) > 1 and last_report == REPORT:
        return {}  # NETIQ filters the report by one status
    return {**({"stitchingStatus": statuses[0]} if statuses else {}), **({"technology": tech} if tech else {}),
            **({"planeType": plane} if plane else {}), **score_asked(question)[0]}


def next_ask(question: str, before: list[str], last_report: str, last_filters: dict[str, Any]) -> Ask | None:
    """"And partial?", "only 5G", "what about Kerala" after a number of the page: the new number, or the same one again.
    `before`: the earlier questions, newest first."""
    new = asked(question, on_page=True)
    if new:
        return new if new.report_id != BOQ or new.item is None or last_report == BOQ or _MAP.search(question) else None
    before_ask, before = next(((a, q) for q in before if (a := asked(q, on_page=True)) and a.report_id == last_report), (None, ""))
    if before_ask is None:
        return None
    tech, plane = _tech(question), _plane(question)
    if not (tech or plane):  # "what about Kerala" after "only 5G": still 5G
        kept = {k: last_filters[k] for k in ("technology", "planeType", "stitchingStatus", "minConfidenceScore", "maxConfidenceScore") if last_filters.get(k)}
        return replace(before_ask, filters={**before_ask.filters, **kept})
    return asked(f"{re.sub(r'[245]g', ' ', before, flags=re.I) if tech else before} {tech or ''} {PLANE_NAMES.get(plane or '', '')}", True) or before_ask


# ----------------------------------------------------------------------------------------------- the answer in words
def _row_name(row: dict[str, Any]) -> str:
    tech, plane = str(row.get("technology") or ""), str(row.get("planeType") or "")
    return "2G (Abis)" if tech == "2G" else f"{tech} {PLANE_NAMES.get(plane, plane)}".strip()


def table(ask: Ask, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rows to show: only the asked technology or plane, Suggested worked out (NETIQ leaves it out of these two
    replies: it is the sites that are none of the other three), circles by name and in the asked order."""
    if ask.report_id in (TECH, LINKS, CONFIDENCE):
        rows = _added_up(rows)
    if ask.report_id in (TECH, CIRCLES):
        rows = [{**r, "suggested": max(0, (r.get("totalSites") or 0) - sum(r.get(k) or 0 for k in ("stitched", "partial", "unresolved")))}
                for r in rows]
    if ask.report_id == TECH:
        rows = [r for r in rows if ask.filters.get("technology") in (None, r.get("technology")) and (not ask.item or r.get("technology") in ask.item)
                and ask.filters.get("planeType") in (None, r.get("planeType"))]
    if ask.report_id == SUMMARY and ask.statuses and len(rows) > 1:
        rows = sorted(rows, key=lambda r: -(r.get(SITES[ask.statuses[0]][0]) or 0))
    if ask.report_id == CIRCLES:
        rows = [{**r, "circle": circle_name(str(r.get("circle")))} for r in rows if r.get("circle")]
        key = _circle_value(ask)
        rows.sort(key=lambda r: (key(r) if ask.lowest and ask.limit else -key(r), r["circle"]))
        rows = rows[:ask.limit or None] if ask.limit > 1 else rows
    return rows


def _added_up(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rows of several circles as one table: a site or a hop is in one circle, so the counts add up."""
    names = ("technology", "planeType", "linkType", "range")
    out: dict[tuple, dict[str, Any]] = {}
    for r in rows:
        row = out.setdefault(tuple(r.get(n) for n in names), {k: v for k, v in r.items() if k in names})
        for k, v in r.items():
            if k not in names and isinstance(v, (int, float)):
                row[k] = (row.get(k) or 0) + v
    if len(out) < len(rows) and (total := sum(r.get("count") or 0 for r in out.values())):  # NETIQ's own shares are of one circle
        for r in out.values():
            r["percentage"] = round(100 * (r.get("count") or 0) / total, 1)
    return list(out.values())


def netiq_filters(ask: Ask) -> dict[str, Any]:
    """The filters to send: the technology chart is asked whole, and its rows are picked here."""
    return {} if ask.report_id == TECH else ask.filters


def _circle_value(ask: Ask):
    status = ask.statuses[0] if ask.statuses else "STITCHED"
    key = "suggested" if status == "SUGGESTED" else SITES[status][0]
    if ask.figure == "percent":
        return lambda r: round(100 * (r.get(key) or 0) / r["totalSites"], 2) if r.get("totalSites") else 0
    return lambda r: r.get("totalSites" if ask.figure == "data" else key) or 0


def _share(n: float, total: float) -> str:
    return f"{round(100 * n / total, 2):g}%"


def _kind(ask: Ask) -> str:
    """"5G user plane " before "sites"."""
    return "".join(f"{w} " for w in (ask.filters.get("technology"), PLANE_NAMES.get(ask.filters.get("planeType") or "")) if w)


def _statuses(ask: Ask, row: dict[str, Any], kind: str = "") -> str:
    total = row["totalSites"]
    return ", ".join(f"{row[key]:,}{'' if i else f' of {total:,} {kind}sites'} are {s.title()}"
                     + ("" if s == "UNRESOLVED" and ask.report_id == SUMMARY else f" ({_share(row[key], total)})")  # NETIQ's own share has the errors in it
                     for i, (s, key) in enumerate((s, "suggested" if s == "SUGGESTED" and "suggested" in row else SITES[s][0]) for s in ask.statuses))


def _said(ask: Ask, r: dict[str, Any], kind: str) -> str:
    """One row of the summary, or of the map's panel, in words."""
    if ask.report_id == BOQ:
        return _map(ask, r)
    if not r.get("totalSites"):
        return f"NETIQ has no {kind}sites like that in its stitching data" if kind or ask.filters else _NO_DATA
    if ask.figure == "services" and all(r.get(k) is None for k in ("cplaneServices", "uplaneServices")):
        ask = replace(ask, figure="status" if ask.statuses else "all")
    planes = [(PLANE_NAMES[p], r.get(k)) for p, k in (("CPLANE", "cplaneServices"), ("UPLANE", "uplaneServices"), ("ABIS", "abisServices"))]
    if ask.figure == "services":
        total, are = sum(n or 0 for _, n in planes), f" are {ask.statuses[0].title()}" if len(ask.statuses) == 1 else ""
        if ask.item in PLANE_NAMES and ask.item != "MPLANE":
            return f"{dict(planes)[PLANE_NAMES[ask.item]] or 0:,} {kind}{PLANE_NAMES[ask.item]} services{are}"
        if ask.filters.get("technology") in ("4G", "5G") and not r.get("abisServices"):
            planes.pop()  # Abis is a 2G link: "0 Abis" says nothing about 4G or 5G
        return f"{total:,} {kind}services{are}: {_and(f'{n or 0:,} {p}' for p, n in planes)}"
    if ask.figure == "confidence":
        by_plane = {"CPLANE": "cplaneConfidence", "UPLANE": "uplaneConfidence", "ABIS": "abisConfidence"}
        if ask.item in by_plane and r.get(by_plane[ask.item]) is not None:
            return f"the average confidence of the {kind}{PLANE_NAMES[ask.item]} is {r[by_plane[ask.item]]:g} out of 100"
        parts = [f"{PLANE_NAMES[p]} {r[k]:g}" for p, k in by_plane.items() if r.get(k)]
        return f"the average {kind}confidence is {r.get('avgConfidence') or 0:g} out of 100" + (f" ({', '.join(parts)})" if parts else "")
    if ask.figure == "sites":
        have = {t: r.get(f"sites{t.lower()}") for t in ("4G", "5G", "2G")}
        if ask.item in have and have[ask.item] is not None:
            return f"{have[ask.item]:,} sites have {ask.item}, of {r['totalSites']:,} in stitching"
        return f"{r['totalSites']:,} sites" + "".join(f"{', ' if i else ' ('}{n:,} with {t}" for i, (t, n) in enumerate(have.items()) if n is not None) + ")"
    if ask.figure == "errors":
        return f"{r.get('errorCount') or 0:,} {kind}services have a stitching error"
    if ask.figure == "scored":
        return f"{r['totalSites']:,} {kind}sites have a {'' if len(ask.statuses) != 1 else ask.statuses[0].title() + ' '}service"
    if ask.figure == "ai":
        return (f"{r.get('aiSuggested') or 0:,} sites are Suggested ({r.get('aiSuggestedPct') or 0:g}%): AI found a likely path for them, so accepting it would "
                f"stitch that many more. Stitched {r.get('stitchedPct') or 0:g}%, Partial {r.get('partialPct') or 0:g}%, Unresolved {r.get('unresolvedPct') or 0:g}%")
    if ask.figure == "all" or any(r.get(SITES[s][0]) is None for s in ask.statuses):
        return (f"{r['totalSites']:,} {kind}sites: " + ", ".join(
            f"{r[k]:,} {name}{'' if r.get(pct) is None else f' ({r[pct]:g}%)'}" for name, k, pct in (
                ("Stitched", "stitched", "stitchedPct"), ("Partial", "partial", "partialPct"), ("Suggested", "aiSuggested", "aiSuggestedPct"),
                ("Unresolved", "unresolved", "unresolvedPct")) if r.get(k) is not None)
                + (f". The average confidence is {r['avgConfidence']:g} out of 100" if r.get("avgConfidence") else ""))
    return _statuses(ask, r, kind)


def _map(ask: Ask, r: dict[str, Any]) -> str:
    if not any(isinstance(v, (int, float)) and v for v in r.values()):
        return _NO_DATA
    groups = {name: (sum(r.get(k) or 0 for _, k in parts), ", ".join(f"{p} {r.get(k) or 0:,}" for p, k in parts)) for name, _, parts in _GROUPS}
    if ask.item and ask.item[1]:
        return f"{r.get(ask.item[1]) or 0:,} {ask.item[0]}"
    if ask.item:
        total, parts = groups[ask.item[0]]
        return f"{total:,} {ask.item[0]} nodes ({parts})"
    return "; ".join(f"{name} {total:,} ({parts})" for name, (total, parts) in groups.items())


def _and(parts: Any) -> str:
    parts = list(parts)
    return " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)


def words(ask: Ask, title: str, where: str, rows: list[dict[str, Any]], question: str, every_circle: list[str] = ()) -> str | None:
    """The answer, from the rows of `table`. None: no words for these rows, so the usual "Here's …" is said."""
    if not rows:
        return None
    kind = "" if ask.report_id == TECH else _kind(ask)
    if ask.report_id in (SUMMARY, BOQ):
        return _summary(ask, title, where, rows, question, kind)
    if ask.report_id == CIRCLES:
        return _circles(ask, rows, kind, every_circle)
    if ask.report_id == TECH:
        return _chart(ask, title, where, rows)
    if ask.report_id == LINKS:
        total, only = sum(r.get("count") or 0 for r in rows), _kind(ask) + (ask.statuses[0].title() + " " if len(ask.statuses) == 1 else "")
        of = [r for r in rows if ask.item and re.search(rf"\b{ask.item}\b", str(r.get("linkType")).split("(")[0], re.I)]
        if ask.item:
            n = sum(r.get("count") or 0 for r in of)
            return f"{title}{where}: {n:,} of {total:,} {only}hops{f' ({_share(n, total)})' if total else ''} go over {ask.item}."
        return (f"{title}{where}: {total:,} {only}hops. " + ", ".join(f"{r.get('linkType')} {r.get('count') or 0:,}{f' ({_share(r.get('count') or 0, total)})' if total else ''}"
                                                              for r in rows) + ".")
    return (f"{title}{where}" + (f" ({_kind(ask).strip()})" if _kind(ask) else "") + ". " + ", ".join(
        f"{r.get('range')}: {r.get('count') or 0:,} sites ({r.get('percentage') or 0:g}%)" for r in rows)
        + ". A site whose services have different scores is counted in each range.")


def _summary(ask: Ask, title: str, where: str, rows: list[dict[str, Any]], question: str, kind: str) -> str:
    score = ""
    if ask.figure == "scored":
        lo, hi = ask.filters.get("minConfidenceScore"), ask.filters.get("maxConfidenceScore")
        score = " with Confidence " + (f"{hi} or less" if lo is None else f"{lo} or more" if hi is None else f"{lo} to {hi}")
    if len(rows) == 1:
        text = f"{title}{where}: {_said(ask, rows[0], kind)}{score}."
    elif len(rows) <= 6 or ask.figure != "status" or ask.report_id != SUMMARY:
        shown = rows[:6]
        text = f"{title}{where}. " + " ".join(f"{r.get('circle')}: {_said(ask, r, kind)}{score}." for r in shown)
        text += " The table has every circle." if len(rows) > len(shown) else ""
    else:
        text = _together(ask, title, rows, kind)
    if ask.figure == "status" and ask.item:
        text += f" NETIQ counts these by technology, so {ask.item} is {ask.filters['technology']} here."
    if ask.figure == "status" and re.search(r"\berrors?\b", question, re.I):  # "partial and errors": both
        text += f" {sum(r.get('errorCount') or 0 for r in rows):,} services have a stitching error."
    if ask.figure == "services" and " services are " in text:
        text += best_status_note(ask.statuses[0])
    if " sites are " in text and re.search(r"\bservices?\b", question, re.I):
        text += " NETIQ counts sites here, not services: a site with at least one stitched service is Stitched."
    return text


def _together(ask: Ask, title: str, rows: list[dict[str, Any]], kind: str) -> str:
    """Many circles: all together, then the first and the last (the rows are in order of the asked number)."""
    first = "suggested" if ask.statuses[0] == "SUGGESTED" and "suggested" in rows[0] else SITES[ask.statuses[0]][0]
    keys = {"totalSites", *("suggested" if s == "SUGGESTED" and "suggested" in rows[0] else SITES[s][0] for s in ask.statuses)}
    together = {k: sum(r.get(k) or 0 for r in rows) for k in keys}
    if not together["totalSites"]:
        return f"{title}: {_NO_DATA}."
    return (f"{title}. In {len(rows)} circles together: {_statuses(ask, together, kind)}. Most {ask.statuses[0].title()}: {rows[0]['circle']} "
            f"({rows[0].get(first) or 0:,}). Fewest: {rows[-1]['circle']} ({rows[-1].get(first) or 0:,}). The table has every circle.")


def _circles(ask: Ask, rows: list[dict[str, Any]], kind: str, every_circle: list[str]) -> str:
    if ask.figure != "data" and not any(r.get("totalSites") for r in rows):
        return "NETIQ has no stitching data yet for these circles."
    title = "Stitching - Circle Wise"
    if ask.figure == "data":
        have = sorted(r["circle"] for r in rows if r.get("totalSites"))
        lacks = sorted({circle_name(c) for c in every_circle} - set(have))
        return (f"NETIQ has stitching data for {len(have)} circle{'' if len(have) == 1 else 's'}: {_and(have)}." if have else "NETIQ has no stitching data yet.") + (
            f" It has none for {_and(lacks)}." if lacks and have else "")
    status, value = ask.statuses[0].title(), _circle_value(ask)
    mark = "%" if ask.figure == "percent" else ""
    if ask.limit:
        shown = rows[:ask.limit]
        head = f"{'Lowest' if ask.lowest else 'Highest'} {status}{' %' if mark else ' sites'}"
        return f"{title}{f' (only {kind.strip()})' if kind else ''}. {head}: " + ", ".join(f"{r['circle']} {value(r):,g}{mark}" if mark else f"{r['circle']} {value(r):,}" for r in shown) + (
            f". The table has every circle." if len(rows) > len(shown) else ".")
    if mark:
        return (f"{title}{f' (only {kind.strip()})' if kind else ''}. {status} % of the sites: " + ", ".join(f"{r['circle']} {value(r):g}%" for r in rows[:6])
                + (". The table has every circle." if len(rows) > 6 else "."))
    return _together(ask, title, rows, kind)


def _chart(ask: Ask, title: str, where: str, rows: list[dict[str, Any]]) -> str:
    if ask.figure == "most":
        # NETIQ's NOC insight: the group with the most Unresolved sites, or the most Partial when none is Unresolved
        status = ask.statuses[0] if ask.statuses else "UNRESOLVED" if any(r.get("unresolved") for r in rows) else "PARTIAL"
        key = "suggested" if status == "SUGGESTED" else SITES[status][0]
        order = sorted(rows, key=lambda r: (r.get(key) or 0) * (1 if ask.lowest else -1))
        top = order[0]
        if not top.get("totalSites"):
            return f"{title}{where}: {_NO_DATA}."
        return (f"{title}{where}: {_row_name(top)} has the {'fewest' if ask.lowest else 'most'} {status.title()} sites: {top.get(key) or 0:,} of "
                f"{top['totalSites']:,} ({_share(top.get(key) or 0, top['totalSites'])})." + (" Next: " + ", ".join(
                    f"{_row_name(r)} {r.get(key) or 0:,} of {r.get('totalSites') or 0:,}" for r in order[1:3]) + "." if len(order) > 1 else ""))
    if len(rows) == 1 and ask.statuses and rows[0].get("totalSites"):
        return f"{title}{where}: {_statuses(ask, rows[0], _kind(ask))}."
    return f"{title}{where}. " + " ".join(
        f"{_row_name(r)}: {r.get('totalSites') or 0:,} sites, {r.get('stitched') or 0:,} Stitched, {r['suggested']:,} Suggested, {r.get('partial') or 0:,} "
        f"Partial, {r.get('unresolved') or 0:,} Unresolved." for r in rows)


# ------------------------------------------------------------------------------- the stitching report and its filters
_EDGE = "Edge Routing Discrepancy"  # NETIQ's list of the L2, L3 and Wireline hops that are not stitched
# The lists NETIQ's page opens from its own menu. VLAN Mismatch and Unassigned Identifiers come with a status there.
_DRILLS = ((re.compile(r"\bvlans?\s*(?:id\s+)?(?:mis-?match\w*|differ\w*|not\s+match\w*)|\bmis-?match\w*\s+vlans?\b", re.I), "VLAN Mismatch", "PARTIAL"),
           (re.compile(r"\bedge\s+rout\w+(?:\s+(?:discrepanc\w+|issues?|problems?))?", re.I), _EDGE, None),
           (re.compile(r"\bun-?assigned\s+(?:service\s+)?(?:node\s+)?(?:identifiers?|ids?|nodes?)\b", re.I), "Unassigned Identifiers", "UNRESOLVED"))
_CONDITION = re.compile(
    r"\bwhere\b|\bmissing\b|\bdiffer\w*|\bmismatch\w*|\bwithout\b|\bcompar\w*|\bvs\b|\bversus\b|\bissues?\b"
    r"|\bproblems?\b|\bbroken\b|\bconfidence\b|[<>]|\bless\s+than\b|\bmore\s+than\b|\bbelow\b|\babove\b|\braw\b"
    r"|\bincomplete\b", re.I)
_MSG_CONDITION = (
    "I can't apply that condition to the stitching report, so I haven't shown rows that would ignore it. NETIQ's "
    "stitching report filters by status (Stitched, Partial, Unresolved, Suggested, Error), plane (user / control), "
    "technology (2G / 4G / 5G), confidence, one site, circle and its own columns: for example 'unresolved stitching in Bihar', "
    "'VLAN mismatch in stitching in Bihar', 'stitching report where Link Type is UBR' or 'E2E path <site ID>'.")

_MSG_ONE_LINK = ("NETIQ's stitching report takes one link type at a time, so I haven't shown any records. Please ask for one, for example "
                 "'stitched paths over UBR in Gujarat'. For all of them, ask 'link type wise stitching in Gujarat'.")


def report_filters(question: str, conds: list[Any]) -> tuple[dict[str, Any], list[Any], str | None]:
    """(NETIQ's own stitching filters, the conditions left for the report's columns, or why the question can't be asked)."""
    found, rest = {}, re.sub(r"^\s*where\s+(?:is|are)\b|\bwhere\s+(?:the\s+)?(?=stit?ching\s+(?:is|are)\b)", " ", question, flags=re.I)
    several = len(statuses_in(question)) > 1 and not one_id(question)
    for pattern, drill, status in _DRILLS:
        if pattern.search(rest) and not re.search(r"\braw\b", rest, re.I):
            found["drillType"], rest = drill, pattern.sub(" ", rest)
            found.update({"stitchingStatus": status} if status else {})
            break
    if found.get("drillType") != _EDGE and len(_media_over(question)) > 1:
        return found, [], _MSG_ONE_LINK
    # "is site AB1234 stitched", "why is AB1234 unresolved": every row of the site, with its status
    if not one_id(question):
        for key, choices in (("stitchingStatus", STATUS), ("planeType", PLANE)):
            value, pattern = next(((v, p) for v, p in choices if p.search(rest)), (None, None))
            if value:
                found[key], rest = value, pattern.sub(" ", rest)
    elif plane := _plane(rest):
        found["planeType"] = plane
    # "where status is unresolved" names a filter NETIQ applies, not another condition
    rest = re.sub(r"\bwhere\s+(?:the\s+)?(?:stitching\s+)?(?:status|plane(?:\s+type)?|technology|tech)\s+(?:is|=)", " ", rest, flags=re.I)
    score, rest = score_asked(rest)
    found.update(score)
    left = []
    for c in (c for c in conds if c.operator != "SEARCH"):
        said, value = c.said.lower(), str(c.value).strip()
        if c.operator == "EQUALS" and re.fullmatch(r"(?:stitching\s+)?status", said) and value.upper() in STATUSES:
            found["stitchingStatus"] = value.upper()
        elif c.operator == "EQUALS" and re.fullmatch(r"(?:ran\s+)?site(?:\s+id)?", said):
            found["site_ids"] = value
        elif c.operator == "EQUALS" and re.fullmatch(r"tech(?:nology)?", said) and value.upper() in ("2G", "4G", "5G"):
            found["technology"] = value.upper()
        elif re.fullmatch(r"confidence(?:\s+score)?", said) and score:
            continue
        else:
            left.append(c)
    if left:  # a column of the report: "where gateway IP is 10.1.1.1"
        return found, left, MSG_ONE_STATUS if several else _MSG_CONDITION if _CONDITION.search(re.sub(r"\bwhere\b", " ", rest, flags=re.I)) else None
    return found, [], MSG_ONE_STATUS if several else _MSG_CONDITION if _CONDITION.search(rest) else None


def _media_over(question: str) -> list[str]:
    over = _OVER.search(question)
    return [m for m, words in _MEDIA if words.search(question, over.end())] if over else []


def link_filter(question: str) -> dict[str, Any] | None:
    """"Stitched paths over UBR": the report's Link Type column."""
    media = [] if _DRILLS[1][0].search(question) else _media_over(question)
    return {"key": "linkType", "field": "linkType", "header": "Link Type", "operator": "CONTAINS", "value": media[0], "prove": True} if media else None


_ASKS_ONE_SITE = re.compile(r"\bwhy\b|\bis\b|\bstatus\b|\breason\b|\bconfidence\b|\bkyu\w*\b|\bkya\b|\bhas\b|\bfail\w*\b", re.I)


def asks_why_of_one(question: str) -> bool:
    """"Why is BR0456 not stitched", "stitching status of BR0456": one ID, and stitching."""
    return bool(one_id(question) and (_STITCH.search(question) or re.search(r"\bunresolved\b|\bpartial", question, re.I))
                and _ASKS_ONE_SITE.search(question) and not re.search(r"\braw\b|\bcompar|\bwhere\b|\breport\b", question, re.I))


def one_site(question: str, site: str, rows: list[dict[str, Any]], more: bool) -> str | None:
    """"BR0456: 1 of its 2 services is Stitched, 1 is Partial. 4G user plane is Partial (confidence 72): <NETIQ's remark>"."""
    if not asks_why_of_one(question):
        return None
    services: dict[str, dict[str, Any]] = {}
    for r in rows:  # one row for each hop: the first remark of a service says why
        kept = services.setdefault(str(r.get("serviceId")), dict(r))
        kept["remarks"] = kept.get("remarks") or r.get("remarks")
    if not any(s.get("stitchingStatus") for s in services.values()):
        return None
    by_status: dict[str, int] = {}
    for s in services.values():
        name = str(s.get("stitchingStatus") or "without a status").title()
        by_status[name] = by_status.get(name, 0) + 1
    order = sorted(by_status.items(), key=lambda kv: (kv[0] != "Stitched", -kv[1]))
    are = [f"{n:,}{'' if i else f' of its {len(services):,} service' + ('' if len(services) == 1 else 's')} {'is' if n == 1 else 'are'} {name}"
           for i, (name, n) in enumerate(order)]
    open_ones = [s for s in services.values() if str(s.get("stitchingStatus")).title() != "Stitched"]
    text = f"{site}: {', '.join(are)}{' in the records shown' if more else ''}."
    for s in open_ones[:3]:
        score = s.get("confidenceScore")
        text += (f" {_row_name(s)} is {str(s.get('stitchingStatus')).title()}" + (f" (confidence {score:g})" if isinstance(score, (int, float)) else "")
                 + (f": {str(s['remarks']).strip().rstrip('.')}." if s.get("remarks") else ". NETIQ gives no reason for it."))
    return text + (f" The table has the other {len(open_ones) - 3:,}." if len(open_ones) > 3 else "")
