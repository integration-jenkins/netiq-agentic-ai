"""NETIQ's RAN and Txn dashboards: which of their figures a question asks for, and the answer in words.

A dashboard is not a list of records. It holds about 56 ready-made figures ("Total Nms", "New Nodes") on NETIQ's cards: NMS
Discovery, Site Discovery, Node Discovery... "Total NMS count of the RAN dashboard" asks for one of them, never for how many
figures there are (QA, 23 Dec: "There are 56 records in RAN - Dashboard").
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.llms.report_selector import asks_ledger
from app.orchestrator.screen_columns import card_columns

RAN, TXN = "RAN_DASHBOARD", "MW_TXN_DASHBOARD"

# NETIQ's section -> the words of a question for it, in the order of the cards on NETIQ's screen
_CARDS = {
    "Nms Inventory": re.compile(r"\bnms\b", re.IGNORECASE),
    "Site Inventory": re.compile(r"\bsites?\b", re.IGNORECASE),
    "Node Inventory": re.compile(r"\bnodes?\b", re.IGNORECASE),
    "Cell Inventory": re.compile(r"\bcells?\b", re.IGNORECASE),
    "Transmission Inventory": re.compile(r"\blinks?\b|\btransmission\s+(?:discovery|inventory)\b", re.IGNORECASE),
    "Hardware Inventory": re.compile(r"\b(?:hardware|hw)\b", re.IGNORECASE),
}
# NETIQ's other cards on the same dashboard (src/adapters/netiq_http/dashboard_cards.py), with the words for each
_MORE = {
    "Audit Insights": re.compile(r"\baudit\s+insights?\b|\btop\s+(?:\d+\s+)?(?:recurr\w+\s+)?audit\s+(?:issues?|anomal\w*)\b|"
                                 r"\bdata\s+validation\s+anomal\w*", re.IGNORECASE),
    "AI Inference": re.compile(r"\bai[\s-]*(?:(?:site|node|cell)s?\s+)?(?:infer\w*|predict\w*)\b(?!.*\bparameters?\b)|\b(?:site|node|cell)s?\s+inference\b|"
                               r"\b(?:node|cell)\s+only\s+sites?\b|\bcorrect\s+sites?\b", re.IGNORECASE),
    "Network IP Audit": re.compile(r"(?<!\bduplicate )\bip\s+audit\b", re.IGNORECASE),  # "Duplicate IP Audit" is a report
    "Discovery Health": re.compile(r"^(?=.*\b(?:health|status)\b)(?=.*\bdiscover(?:y|ies)\b)|\bdiscovery\s+baseline\b|\bnms\s+health\b|"
                                   r"^(?=.*\bhealth\b)(?=.*\bdashboards?\b)", re.IGNORECASE),
    # these need the word "dashboard" (or the chart's own name, _CHART): without it they are questions for NETIQ's reports
    "Network Audit": re.compile(r"\bnetwork\s+audit\b|\baudit\s+(?:overview|summary)\b", re.IGNORECASE),
    "Node Distribution": re.compile(r"\bnode\s+(?:type\s+)?distribution\b|\bnode\s+type\s*wise\b", re.IGNORECASE),
    "Cell Distribution": re.compile(r"\bcell\s+distribution\b|\b(?:fdd|tdd)\b", re.IGNORECASE),
    "Vendor Wise Nodes": re.compile(r"\bvendor[\s-]*wise\s+nodes?\b|\bnodes?\s+(?:by\s+vendor|vendor[\s-]*wise)\b", re.IGNORECASE),
    "Capacity Wise Hops": re.compile(r"\bcapacity[\s-]*wise\b|\bhops?\s+(?:capacity|categor\w*|by\s+capacity)\b", re.IGNORECASE),
    "Node IP Version": re.compile(r"\bip\s+versions?\b|\bipv[46]\b|\bdual[\s-]*stack\b", re.IGNORECASE),
    "Link Configuration": re.compile(r"\blink\s+config\w*\b", re.IGNORECASE),
    "Technology Changes": re.compile(r"^(?=.*\b(?:chang\w*|stable)\b)(?=.*\b(?:enodeb|gnodeb|bts|sran\w*|[245]g)s?\b)|\btechnology\s+chang\w*",
                                     re.IGNORECASE),
}
_BY_NAME = ("Audit Insights", "AI Inference", "Network IP Audit", "Discovery Health")
_CHART = {"Network Audit": re.compile(r"\bnetwork\s+audit\s+(?:overview|chart)\b|^(?=.*\bconsisten)(?=.*\bnetwork\s+audit\b)", re.IGNORECASE),
          "Node Distribution": re.compile(r"\bnode\s+(?:type\s+)?distribution\b", re.IGNORECASE),
          "Cell Distribution": re.compile(r"\bcell\s+distribution\b", re.IGNORECASE)}
# "node distribution by vendor", "band wise cell distribution": counted from the records, not read from the chart
_OTHER_SPLIT = re.compile(r"\b(?:vendor|manufacturer|oem|band|bandwidth|state|city|site)s?\b", re.IGNORECASE)
# Issues with the names of NETIQ's audit charts: "2G compliance count" is asked of them, no report has that name
_ISSUES = re.compile(r"\b2g\s+compliance\b|\bmissing\s+hardware\b|\bmissing\s+ip\s*(?:&|and)\s*comp\w*|\bnomenclature\s+issues?\b|"
                     r"\bduplicate\s+cells?\s+[245]g\b", re.IGNORECASE)
# What a "Missing Hardware" node lacks, as NETIQ's screen splits that figure: NETIQ's keyword -> (its label, the words for it)
GAPS = {
    "Cabinet Info": ("Cabinet Info Missing", re.compile(r"\bcabinet\s+info\w*", re.IGNORECASE)),
    "HW Version": ("HW Version Missing", re.compile(r"\b(?:hw|hardware)\s+versions?\b", re.IGNORECASE)),
    "Serial Number": ("Serial Number Missing", re.compile(r"\bserial\b", re.IGNORECASE)),
    "Board Name": ("Board Name Missing", re.compile(r"\bboard\s+names?\b", re.IGNORECASE)),
    "Product Code": ("Product Code Missing", re.compile(r"\bproduct\s+codes?\b", re.IGNORECASE)),
    "No Boards": ("No Boards Found", re.compile(r"\bno\s+boards?\b|\bwithout\s+(?:any\s+)?boards?\b", re.IGNORECASE)),
}
_BREAKDOWN = re.compile(r"\bbreak\s*-?\s*(?:down|up)s?\b|\bcategor\w*|\bsplit\b|\btypes?\b|\breasons?\b", re.IGNORECASE)
_ON_SCREEN = {"Network Audit": "Network Audit Overview", "Vendor Wise Nodes": "Vendor wise Node Distribution",
              "Capacity Wise Hops": "Capacity-wise Hop category", "Node IP Version": "Node IP Version Distribution"}
_RAN_ONLY = {"Network Audit", "AI Inference", "Network IP Audit", "Node Distribution", "Cell Distribution", "Technology Changes"}
_TXN_ONLY = {"Vendor Wise Nodes", "Capacity Wise Hops", "Node IP Version", "Link Configuration"}
_COUNTS = re.compile(r"\b(?:counts?|totals?|how\s+many|numbers?|kitn[aei]|figures?|kpis?|percent(?:age)?s?)\b|%", re.IGNORECASE)
_SUMMARY = re.compile(r"\b(?:summary|overview|highlights?|snapshot)\b", re.IGNORECASE)
_NOT_DONE = re.compile(r"\bnot\s+(?:yet\s+|been\s+)*(?:updated|changed|removed?|deleted?|new)\b", re.IGNORECASE)
_NO_UPDATE = re.compile(r"(?:\b(?:not|never|non|no|without)|n['’]t)[\s-]+(?:(?:yet|been|get|getting|any)\s+)*updat(?:e[sd]?|ion)\b", re.IGNORECASE)
_TOTAL_OF = re.compile(r"\btotal\s+(?:(?:number|count|no\.?)\s+of\s+)?(?:ran\s+)?(?:cells?|hardware)\b", re.IGNORECASE)
# The names of these pages in NETIQ's menu
_PAGES = {"radio": "RAN", "transport": "Txn", "microwave": "MW", "ubr": "UBR"}
_PAGE = re.compile(rf"\b({'|'.join(_PAGES)})\s+intelligence\b(?:\s+(?:view|dashboard|page))?", re.IGNORECASE)
_LIST = re.compile(r"\b(?:list|records?|details?|which|names?)\b", re.IGNORECASE)
_ABOUT = re.compile(r"\b(?:what\s+(?:is|are|does|do)|explain|meaning|matlab|means?|define|difference|why|where|how\s+(?:do|does|can|to|is|are)|kya\s+(?:hot[aei]|hai))\b",
                    re.IGNORECASE)
_REPORT = re.compile(r"\breports?\b|\brecommend\w*\b|\bfix\w*\b", re.IGNORECASE)
_OTHER_PAGE = re.compile(r"\b(?:(?<!discovery )baseline|scorecards?|network\s+health|deviat\w*|(?<!validation )(?<!audit )anomal\w*|utili[sz]\w*|refresh|rebuild|stitch\w*|ftth|wireline|lldp)\b", re.IGNORECASE)
# Tiles only the Txn dashboard shows ("Standalone MW", "RAN WITH TXN"): NETIQ's RAN screen hides them
_TXN_TILE = re.compile(r"\bstand[\s-]?alone\b|\bran\s+(?:with\s+(?:txn|tnx|mw)|matched)\b", re.IGNORECASE)
_VENDORS = re.compile(r"\b(?:vendor|manufacturer|oem|supplier)s?\b", re.IGNORECASE)
_BOTH = re.compile(r"\b(?:ran|txn|tnx|mw|ubr|microwave)\s*(?:and|&|,|aur)\s*(?:ran|txn|tnx|mw|ubr|microwave)\b", re.IGNORECASE)
_DASHBOARD_NAME = re.compile(r"\b(?:(?:ran|txn|tnx|mw|ubr|microwave)\s*(?:and|&|,|/|or|→|->)?\s*)+dashboards?\b", re.IGNORECASE)
# Other dashboards and pages of NETIQ, with their own reports ("AI RAN duplicate dashboard", "MW utilisation dashboard")
_ANOTHER = re.compile(r"\b(?:audit|baseline|deviat\w*|duplicate\w*|planned|insights?|anomal\w*|utili[sz]\w*|inference|inferred|refresh|rebuild|"
                      r"stitch\w*|ftth|wireline|scor\w*|lldp|compliance|validat\w*)\b", re.IGNORECASE)
_NMS_ITSELF = re.compile(r"\bnms\s+(?:servers?|ip|names?|config\w*|status|availab\w*|settings?|list)\b|\b(?:per|by|each)\s+nms\b|\bnms[\s-]*wise\b",
                         re.IGNORECASE)
_TOP = re.compile(r"\btop\b(?:\s+(\d+))?|\b(?:highest|biggest|most|largest)\b|\bsabse\b", re.IGNORECASE)
_TXN_WORD = re.compile(r"\b(?:txn|tnx|mw|ubr|microwave)\b", re.IGNORECASE)
_RAN_WORD = re.compile(r"\bran\b|\b[245]g\b", re.IGNORECASE)
_SAME_WORD = {"deleted": "removed", "remove": "removed", "removal": "removed", "delete": "removed", "deletion": "removed",
              "changed": "updated", "update": "updated", "updation": "updated",
              "newly": "new", "add": "new", "added": "new", "ghost": "orphan", "without": "no", "degraded": "degrade",
              "hw": "inventory", "hardware": "inventory", "serial": "sr", "earfcn": "erfcn", "sranb": "sran", "srans": "sran"}
_CAPITALS = re.compile(r"\b(?:nms|gps|lac|tac|erfcn|rsl|ran|id|ru|sr)\b", re.IGNORECASE)
# The names NETIQ's screen gives some tiles (Dashboard.tsx); None: the RAN screen doesn't show that tile
_ON_RAN = {"Orphan Nodes": "Ghost Node", "Ran Matched": None, "Stand Alone": None, "Stand Alone Ran": None, "Stand Alone No Gps": None}
_ON_TXN = {"Stand Alone": "Standalone {}", "Sites No Gps": "Site without Lat Long", "Stand Alone No Gps": "Txn Sites without Lat Long",
           "Stand Alone Ran": "Standalone RAN", "Ran Matched": "RAN with Txn"}


# For "column names of ...": a card -> its key in configs/dashboard_columns.yaml and the words for it
_LISTS = {"NMS": ("NMS_INVENTORY", r"nms"), "Site": ("SITE_INVENTORY", r"sites?"), "Node": ("NODE_INVENTORY", r"nodes?"),
          "Cell": ("CELL_INVENTORY", r"cells?"), "Transmission": ("TRANSMISSION_INVENTORY", r"(?:links?|hops?|transmission)"),
          "Hardware": ("HARDWARE_INVENTORY", r"(?:hardware|hw)")}
_TILE = re.compile(r"\b(?:dashboards?|kpis?|tabs?|tiles?|cards?|widgets?)\b", re.IGNORECASE)
# What NETIQ opens for an audit issue or a chart of a dashboard: one of its reports
_OPENS_ON_RAN = tuple((re.compile(words, re.IGNORECASE), report) for words, report in (
    (r"\bmissing\s+class\b|\bclass\s+attributes?\b", "AUDIT_MISSING_FIELDS"), (r"\bmissing\s+remarks?\b", "AUDIT_MISSING_REMARKS"),
    (r"\bnomenclature\b", "AUDIT_NOMENCLATURE"), (r"\bmissing\s+hardware\b", "AUDIT_HARDWARE_HEALTH"),
    (r"\bsite\s+id\s+(?:valid\w*|integrity|issues?|mismatch\w*|audit)\b", "AUDIT_SITE_ID_INTEGRITY"),
    (r"\bgps\s+(?:accuracy|valid\w*|issues?|audit)\b", "AUDIT_GPS_ACCURACY"), (r"\bcell\s+to\s+ru\b", "AUDIT_CELL_RU_MAPPING"),
    (r"\bmissing\s+ip\s*(?:&|and)\s*comp\w*", "AUDIT_IP_VALIDATION"), (r"\b2g\s+compliance\b", "AUDIT_MAPPING_RULES"),
    (r"\bduplicate\s+ip\b", "AUDIT_DUPLICATE_IP"), (r"\bduplicate\s+(?:hardware|hw|boards?|equipments?)\b", "AUDIT_DUPLICATE_EQUIPMENT"),
    (r"\bduplicate\s+nodes?\b", "AUDIT_DUPLICATE_NODE"),
    *((rf"\bduplicate\s+(?:cells?\s+{t}|{t}\s+cells?)\b|\b{t}\s+duplicate\s+cells?\b", f"AUDIT_DUPLICATE_{t.upper()}_CELL") for t in ("2g", "4g", "5g"))))
_OPENS_ON_TXN = tuple((re.compile(words, re.IGNORECASE), report) for words, report in (
    (r"\bnon[\s-]*match\w*\s+freq\w*", "MW_NON_MATCHED_FREQUENCY"), (r"\bnon[\s-]*match\w*\s+hop\s+types?\b", "MW_NON_MATCHED_HOP_TYPE"),
    (r"\bnon[\s-]*match\w*\s+(?:channel|bandwidth)\b", "MW_NON_MATCHED_CHANNEL_BANDWIDTH"),
    (r"\borphan\s+ran\b", "MW_ORPHAN_RAN_SITE_AUDIT"), (r"\borphan\s+(?:txn\s+)?links?\b", "MW_ORPHAN_TXN_LINKS"),
    (r"\borphan\s+nodes?\b", "MW_TXN_ORPHAN_NODES"), (r"\bmissing\s+(?:txn\s+)?links?\b", "MW_MISSING_TXN_LINKS")))
_CHART_OPENS = {"Node Distribution": "RAN_NODE_INVENTORY", "Vendor Wise Nodes": "MW_UBR_NODE_INVENTORY", "Capacity Wise Hops": "MW_CAPACITY_HOP",
                "Node IP Version": "MW_UBR_IP_INVENTORY", "Link Configuration": "MW_PLANNED_VS_CONFIGURED"}


@dataclass(frozen=True)
class Asked:
    reports: tuple[str, ...]  # the dashboards: RAN, Txn or both
    question: str  # the words the figures are picked by
    technology: str | None = None  # "MW" or "UBR": one type of the Txn dashboard
    guessed: bool = False  # the question names neither RAN nor Txn
    elsewhere: str | None = None  # a card the asked dashboard doesn't have: what to say about it
    instead: bool = False  # and the other dashboard's figures answer the question
    gaps: tuple[str, ...] = ()  # the split of "Missing Hardware" (keys of GAPS), which NETIQ counts one by one


def read_dashboard(question: str, *, by_circle: bool = False, names_circle: bool = False, last: str | None = None) -> Asked | None:
    """The dashboard figures a question asks for, or None: another question, or the whole dashboard. `last`: the words of
    the last dashboard answer, for "same for the Txn dashboard"."""
    if re.match(r"\W*(?:RAN|MW|UBR|MW / UBR|AI)\s+-\s+\w", question):  # "RAN - Total NMS", picked from the reports we offered
        return None
    question = _page_names(question)
    if gaps := _hardware_gaps(question):
        return Asked((RAN,), question, gaps=gaps)
    board, card = re.search(r"\bdashboards?\b", question, re.IGNORECASE), re.search(r"\bdiscover(?:y|ies)\b", question, re.IGNORECASE)
    counts = by_circle or bool(_COUNTS.search(question))
    more = _more_cards(question)
    if "Audit Insights" in more and _TOP.search(question) or "Discovery Health" in more and (
            board or any(words.search(question) for words in _CARDS.values())):
        counts = True  # "which is the top audit issue", "what is the health of NMS discovery": its figure, not its meaning
    if "Technology Changes" in more and not re.search(r"\b(?:list|records?|details?|which)\b", question, re.IGNORECASE):
        counts = True  # "4G cell name changes on the RAN dashboard"
    if "Network Audit" in more and re.search(r"\bconsisten", question, re.IGNORECASE):  # "consistency rate of the network audit"
        counts = True
    if last and _BREAKDOWN.search(question) and re.search(r"\bmissing\s+hardware\b", last, re.IGNORECASE) and not more:
        return Asked((RAN,), "missing hardware breakdown", gaps=tuple(GAPS))  # "give me its breakdown"
    if board and not more and _SUMMARY.search(question):  # "RAN dashboard summary": every card's total
        counts = True
    if more and not _OTHER_PAGE.search(question):
        if not counts and (_LIST.search(question) or _REPORT.search(question) or _ABOUT.search(question) and not names_circle):
            return None  # "show the AI site inference report", "what is AI inference?"
        ran, txn = bool(_RAN_WORD.search(_plain(question))), bool(_TXN_WORD.search(question))
        only = "RAN" if set(more) <= _RAN_ONLY else "Txn" if set(more) <= _TXN_ONLY else None
        reports = (RAN,) if only == "RAN" else (TXN,) if only == "Txn" else (RAN, TXN) if ran and txn else (TXN,) if txn else (RAN,)
        wrong = only == "RAN" and txn and not ran or only == "Txn" and ran and not txn
        if not wrong:
            return Asked(reports, question, txn_type(question), not (ran or txn or only))
        if only == "Txn" and re.search(r"\b[245]g\b", question, re.IGNORECASE):  # its figures aren't split by 2G, 4G and 5G
            return Asked(reports, question, elsewhere=f"NETIQ shows {more[0]} on its Txn dashboard only. Ask '{more[0]} count on Txn "
                                                      "dashboard' to see it.")
        there = (_TXN_WORD if only == "RAN" else re.compile(r"\bran\b", re.IGNORECASE)).sub(only, question)
        return Asked(reports, there, elsewhere=f"NETIQ shows {more[0]} on its {only} dashboard only, so these are the {only} figures.", instead=True)
    if _ANOTHER.search(question) or not counts and (_LIST.search(question) or _ABOUT.search(question) and not names_circle):
        return None
    if by_circle and not _COUNTS.search(question) and not card:  # "circle wise total NMS" loses its "total" on the way here
        question += " count"
    cards = [c for c, words in _CARDS.items() if words.search(question)]
    ran = bool(_RAN_WORD.search(question))
    txn = bool(_TXN_WORD.search(question)) or not ran and bool(re.search(r"\btransmission\b", question, re.IGNORECASE))
    if _TXN_TILE.search(question):  # "standalone RAN", "RAN with Txn": tiles of the Txn dashboard
        ran, txn = False, True
    asked = Asked((RAN, TXN) if ran and txn else (TXN,) if txn else (RAN,), question, txn_type(question), not (ran or txn))
    if (board and (cards or counts) or card and (cards or ran or txn)
            or cards == ["Nms Inventory"] and (counts and (ran or txn) or _NOT_DONE.search(question)) and not _NMS_ITSELF.search(question)
            or _TOTAL_OF.search(question) and len(cards) == 1 and not txn and not re.search(r"\b[245]g\b", question, re.IGNORECASE)):
        # "total NMS count in RAN", "how many NMS are not updated", "total cells in Bihar": no report counts 2G, 4G and 5G together
        return asked
    if board and last:
        return Asked(asked.reports, last, asked.technology, asked.guessed)
    return None


# The AI Insights Engine's Site, Node and Cell Inference lists hold every record; the AI's own cases ("AI inferred sites") are
# figures of the dashboard's AI Inference box. The other tabs of the engine are reports of their own.
_INFERENCE = re.compile(r"\binference\b|\bai\s+insights?\s+engine\b", re.IGNORECASE)
_OTHER_TAB = re.compile(r"\bduplicat\w*|\bupgrad\w*|\bimputat\w*|\bbaseline\b|\bmissing\b|\bparameters?\b|\b(?:to|2)[\s_-]+r?rus?\b", re.IGNORECASE)
_IN_THE_BOX = re.compile(r"\b(?:inferred|predict\w*|correct|(?:node|cell)s?\s+only|non[\s-]*uniform|accuracy|wrong|percent\w*|summary|overview|break\w*|"
                         r"dashboards?|box|cards?|tiles?|kpis?)\b|%", re.IGNORECASE)
_CONDITION = re.compile(r"(?<=\w)\s+where\b(?!\s+(?:is|are|do|does|can)\b)", re.IGNORECASE)  # "site inference where remark is empty"
_AI_CASES = re.compile(r"\bai[\s-]*(?:(?:site|node|cell)s?\s+)?(?:inferred|predicted)\b", re.IGNORECASE)
_SHOW = re.compile(r"\b(?:list|show|which|details?|records?|display|reports?)\b", re.IGNORECASE)
_TOTAL_KIND = re.compile(r"\btotal\s+(?:(?:number|count|no\.?)\s+of\s+)?(?:ran\s+)?(site|node|cell)s?\b(?!\s+inference)", re.IGNORECASE)


def _kinds(question: str) -> list[str]:
    return [k for k in ("site", "node", "cell") if re.search(rf"\b{k}s?\b", question, re.IGNORECASE)]


def inference_list(question: str) -> str | None:
    """"Total count of site inference", "total nodes in AI inference": NETIQ's list of every site, node or cell. None: the
    AI's own cases or another figure of the AI Inference box, a meaning, or not about inference."""
    if not _INFERENCE.search(question) or _IN_THE_BOX.search(question) or _OTHER_TAB.search(question) \
            or _ABOUT.search(_CONDITION.sub(" ", question)) and not _COUNTS.search(question):
        return None
    named, total = {k.lower() for k in re.findall(r"\b(site|node|cell)s?\s+inference\b", question, re.IGNORECASE)}, _TOTAL_KIND.search(question)
    if len(named) == 1 and (not re.search(r"\bai\b", question, re.IGNORECASE) or _REPORT.search(question) or not _COUNTS.search(question)):
        return f"AI_{named.pop().upper()}_INFERENCE"
    return f"AI_{total[1].upper()}_INFERENCE" if total and len(_kinds(question)) == 1 else None


def inferred_list(question: str) -> tuple[str, str, str, str] | None:
    """"Show me the AI inferred sites": the records behind the box's figure, as (report, column, operator, value)."""
    kinds = _kinds(question)
    if not _AI_CASES.search(question) or not _SHOW.search(question) or _COUNTS.search(question) or _ABOUT.search(question) \
            or len(kinds) != 1 or _OTHER_TAB.search(question):
        return None
    if kinds == ["site"]:
        return "AI_SITE_INFERENCE", "remark", "CONTAINS", "Predicted Site ID"
    return f"AI_{kinds[0].upper()}_INFERENCE", "naming status", "EQUALS", "NON_UNIFORM"  # what NETIQ lists as "AI Predicted"


_LINK_AUDITS = {"AUDIT_CELL_RU_MAPPING": False, "AI_CELL_TO_RU_LINK_AUDIT": True, "AI_CELL_TO_RU_SUMMARY": True}
_NOT_AI = re.compile(r"\b(?:without|non|not|no)[\s-]*(?:the\s+)?ai\b|\b(?:actual|normal)\b", re.IGNORECASE)
_SIDE_WORDS = re.compile(r"(?:and|what|about|how|many|much|the|a|an|one|ones|now|then|ok|show|give|tell|me|also|only|just|same|for|in|of|is|are|there|"
                         r"count|total|number|version|reports?|audit|list|records?|cases?|inferred|predicted|inference|please|ai|wal[aei]|ka|ki|ke|aur|"
                         r"kitn\w+|sites?|nodes?|cells?|circles?)", re.IGNORECASE)


def other_side(question: str, last_report: str | None, figures: str | None) -> str | None:
    """"And the AI one?", "without AI", "and total sites?" after a Cell-to-RU or an inference answer: the question in full.
    `figures`: the last question to a dashboard, when the last answer was its figures."""
    off = _NOT_AI.search(question)
    if not last_report or not all(_SIDE_WORDS.fullmatch(w) for w in re.findall(r"\w+", _NOT_AI.sub(" ", question))):
        return None
    ai, kinds = not off and bool(re.search(r"\bai\b", question, re.IGNORECASE)), _kinds(question)
    count = "total count of " if _COUNTS.search(question) else ""
    if last_report in _LINK_AUDITS:
        if kinds or not (ai or off) or ai == _LINK_AUDITS[last_report]:
            return None
        return f"{count}{'AI ' if ai else ''}cell to RU link audit"
    listed = re.fullmatch(r"AI_(SITE|NODE|CELL)_INFERENCE", last_report)
    if not listed and not (last_report == RAN and figures and _more_cards(figures) == ["AI Inference"]):
        return None
    before = [listed[1].lower()] if listed else _kinds(figures or "")
    kind = kinds or before
    side = ai or not off and not listed and not re.search(r"\btotal\b", question, re.IGNORECASE)  # the AI's cases, or every record
    if len(kind) != 1 or not (ai or off or kinds) or (kind == before and side == (not listed)):
        return None
    return f"count of AI inferred {kind[0]}s" if side else f"total count of {kind[0]} inference"


# "Update site", "sites were removed": what people type for NETIQ's "Updated Sites", "Removed Sites"
_THINGS = r"(?:(?:ran|mw|ubr|txn|tnx|[245]g)\s+)*(?:sites?|nodes?|cells?|links?|nms|hardware|hw)\b"
_DONE = {"update": "updated", "updates": "updated", "remove": "removed", "delete": "deleted", "add": "new", "added": "new"}
_THING_DONE = re.compile(rf"\b({_THINGS})\s+(?:(?:that|which|have|has|had|been|were|was|are|is|got|get|newly|recently)\s+)*"
                         r"(updated|removed|deleted|added)\b", re.IGNORECASE)
_THING_DO = re.compile(rf"\b({_THINGS})\s+(updates?|remove|delete|add)\b", re.IGNORECASE)
_COUNT_OF_DO = re.compile(r"\b((?:counts?|totals?|numbers?|list|records?|how\s+many|kitn[aei]|which|show(?:\s+me)?|give\s+me)\s+(?:of\s+)?(?:(?:all|the)\s+)*)"
                          rf"(update|remove|delete|add)(?=\s+{_THINGS})", re.IGNORECASE)
_GONE = re.compile(rf"\bdeleted(\s+{_THINGS})", re.IGNORECASE)
_UPDATE_COUNT = re.compile(rf"^(\W*)update(?=\s+{_THINGS}\s+(?:counts?|totals?)\b)", re.IGNORECASE)
_KIND_WORDS = r"updat(?:e[sd]?|ion)|modified|remov(?:ed?|al)|delet(?:ed?|ion)|add(?:ed)?|new(?:ly)?|total"
_PLAIN_WORDS = re.compile(rf"(?:{_KIND_WORDS}|sites?|nodes?|cells?|links?|nms|hardware|hw|ran|mw|ubr|txn|tnx|[245]g|dashboards?|recently|"
                          r"counts?|numbers?|no|list|records?|reports?|how|many|kitn[aei]|which|what|about|show|give|tell|get|got|me|us|please|pls|can|"
                          r"could|you|i|want|need|the|a|an|all|any|one|ones|that|there|and|also|aur|now|then|ok|okay|of|in|on|for|from|is|are|was|were|"
                          r"have|has|had|been|circles?|nokia|ericsson|huawei|zte|samsung|ceragon|nec|aviat)", re.IGNORECASE)
_AND = re.compile(r"^\W*(?:and|also|aur|now|ok(?:ay)?|what\s+about|how\s+about)\b", re.IGNORECASE)
_LISTED = re.compile(r"\b(?:list|records?|reports?|which|show)\b", re.IGNORECASE)


def _only_plain(rest: str) -> bool:
    return all(_PLAIN_WORDS.fullmatch(w) for w in re.findall(r"\w+", rest))


def in_netiqs_words(question: str, rest: str) -> str:
    """"Total count of update site", "how many sites were removed": NETIQ's own "updated site", "removed sites". `rest`: the
    question without its circles. One more word in it (an ID, a date, "not", "without GPS", "to 500") and it stays as typed: it
    asks something else, or it is a request to change data, which the checks after this refuse."""
    if not _only_plain(rest):
        return question
    done = lambda verb: _DONE.get(verb.lower(), verb)  # noqa: E731
    said = _THING_DONE.sub(lambda m: f"{done(m[2])} {m[1]}", question)
    if _COUNTS.search(question):
        said = _THING_DO.sub(lambda m: f"{done(m[2])} {m[1]}", said)
    said = _UPDATE_COUNT.sub(r"\1updated", _COUNT_OF_DO.sub(lambda m: m[1] + done(m[2]), said))
    if not asks_ledger(said):  # "deleted sites" alone are the Decommission Ledger's; on the dashboard they are "Removed Sites"
        said = _GONE.sub(r"removed\1", said)
    return re.sub(r"\b(new|updated|removed|deleted)\s+\1\b", r"\1", said, flags=re.IGNORECASE)  # "new sites have been added"


def board_of(question: str, last: str, last_report: str | None) -> str:
    """The dashboard a follow-up is about: the one it names, else the one of the last answer (`last`, its question)."""
    said = question if _RAN_WORD.search(question) or _TXN_WORD.search(question) else last
    ran, txn = "RAN" if _RAN_WORD.search(said) or said is last and last_report == RAN else "", txn_type(said) or "Txn"
    return f"{ran} and {txn} dashboard" if ran and _TXN_WORD.search(said) else f"{ran or txn} dashboard"


def next_figure(question: str, rest: str, last: str, board: str, vendors: list[str]) -> str | None:
    """"And removed sites?", "what about nodes?" after a dashboard figure (`last`, its question): the question in full, with
    what it leaves out taken from the last one."""
    if not _AND.search(question) or _LISTED.search(question) or not _only_plain(rest):
        return None
    changes = {"new", "updated", "removed"}
    kinds, cards = _words(question) & {*changes, "total"}, [c for c, words in _CARDS.items() if words.search(question)]
    if not kinds and not cards:
        return None
    kinds, cards = kinds & changes or kinds or _words(last) & changes or {"total"}, cards or [c for c, words in _CARDS.items() if words.search(last)]
    if len(kinds) != 1 or len(cards) != 1:
        return None
    named = {"Transmission Inventory": "links"}.get(cards[0]) or cards[0].split()[0].lower()
    where = "Txn dashboard" if named == "links" and "RAN" in board else board
    return " ".join([*vendors, *kinds, named, "count on", where])


def columns_asked(question: str) -> list[tuple[str, str, str]] | str | None:
    """What "column names of ..." asks for on NETIQ's dashboards: its cards as (name, "RAN" or "Txn", key in
    configs/dashboard_columns.yaml); the ID of the report an audit issue or a chart opens; [] when every issue of the card
    has its own report; None: the question is not about a dashboard."""
    question = _page_names(question)
    board, tile = re.search(r"\bdashboards?\b", question, re.IGNORECASE), _TILE.search(question)
    ran, txn = bool(_RAN_WORD.search(question)), bool(_TXN_WORD.search(question) or re.search(r"\btransmission\b", question, re.IGNORECASE))
    if _TXN_TILE.search(question):
        ran, txn = False, True
    boards = [b for b, said in (("RAN", ran), ("Txn", txn)) if said] or ["RAN", "Txn"]
    kind = txn_type(question) or "Txn"

    def cards(found: list[str]) -> list[tuple[str, str, str]]:
        on = {c: [b for b in ("RAN", "Txn") if card_columns(b, _LISTS[c][0])] for c in found}
        return [(f"{kind if b == 'Txn' else b} {c} Discovery", b, _LISTS[c][0]) for b in ("RAN", "Txn") for c in found
                if b in on[c] and (b in boards or len(on[c]) == 1 and len(found) == 1)]  # cells are on the RAN dashboard only

    if named := [c for c, (_, words) in _LISTS.items() if re.search(rf"\b{words}\s+discover(?:y|ies)\b", question, re.IGNORECASE)]:
        return cards(named)
    if not re.search(r"\bai\b|\blink\s+audit\b|\bftth\b|\bwireline\b", question, re.IGNORECASE):
        if txn and not ran and board and re.search(r"\bduplicate\s+nodes?\b", question, re.IGNORECASE):
            return [(f"{kind} Duplicate Nodes", "Txn", "DUPLICATE_NODES")]
        for words, report in _OPENS_ON_TXN if txn else _OPENS_ON_RAN:
            if words.search(question):
                return report
    more = _more_cards(question)
    if "AI Inference" in more and (tile or not _REPORT.search(question)):  # "AI site inference report" is a report of its own
        site, node = (re.search(w, question, re.IGNORECASE) for w in (r"\bsites?\b", r"\b(?:nodes?|cells?)\b"))
        return [c for c, said in ((("AI Inference (sites)", "RAN", "AI_INFERENCE_SITE"), site),
                                  (("AI Inference (nodes and cells)", "RAN", "AI_INFERENCE_NODE_CELL"), node)) if said or not (site or node)]
    if "Network IP Audit" in more:
        gap = "Core" if re.search(r"\bcore\b", question, re.IGNORECASE) else "IP" if re.search(r"\bmissing\b", question, re.IGNORECASE) else None
        return [(f"Network IP Audit, Missing {gap}", "RAN", f"IP_AUDIT_MISSING_{gap.upper()}") if gap else ("Network IP Audit", "RAN", "IP_AUDIT")]
    if opens := next((_CHART_OPENS[c] for c in more if c in _CHART_OPENS), None):
        return opens
    if {"Audit Insights", "Network Audit"} & set(more):
        return []
    total = re.search(r"\btotal\s+(?:(?:ran|txn|tnx|mw|ubr)\s+)?(nms|sites?|nodes?|cells?|links?|hops?|hardware)\b", question, re.IGNORECASE)
    if _OTHER_PAGE.search(question) or board and _ANOTHER.search(question) or not (tile or total):
        return None  # "AI RAN duplicate dashboard", "new nodes report"
    found = [c for c, (_, words) in _LISTS.items() if re.search(rf"\b{words}\b", total[1] if total else question, re.IGNORECASE)]
    return cards(found or list(_LISTS)) if found or board or ran or txn else None


def _more_cards(question: str) -> list[str]:
    """NETIQ's cards beside the discovery cards that the question names."""
    question = _page_names(question)
    board = re.search(r"\bdashboards?\b", question, re.IGNORECASE)
    only_txn = _TXN_WORD.search(question) and not _RAN_WORD.search(question)
    found = [c for c, words in _MORE.items() if words.search(question) and (
        board or c in _BY_NAME or c in _CHART and _CHART[c].search(question) and not only_txn)]
    if "AI Inference" in found and (_OTHER_TAB.search(question) or inference_list(question)):  # a tab of the AI Insights Engine
        found.remove("AI Inference")
    if "Node Distribution" in found or "Cell Distribution" in found:
        if _OTHER_SPLIT.search(question):
            found = [c for c in found if c not in ("Node Distribution", "Cell Distribution")]
    if only_txn:  # its dashboard has a node chart of its own, by vendor
        found = list(dict.fromkeys("Vendor Wise Nodes" if c == "Node Distribution" else c for c in found))
    if not found and not only_txn and _ISSUES.search(question) and _COUNTS.search(question):
        found = ["Audit Insights"]
    return [c for c in found if c != "Node IP Version" or "Network IP Audit" not in found]


def _page_names(question: str) -> str:
    """"Radio Intelligence" is what NETIQ's menu calls its RAN dashboard. Also "update nahi hue": not updated."""
    question = re.sub(r"\bupdated?\s+nah?in?\b|\bnah?in?\s+updated?\b", "not updated", question, flags=re.IGNORECASE)
    question = _NO_UPDATE.sub(" not updated", question)  # "never updated", "with no update", "haven't been updated"
    question = re.sub(r"\b(?:an|latest)\s+update\s+(?:on|about)\b", " ", question, flags=re.IGNORECASE)  # news, not the Updated figure
    return _PAGE.sub(lambda m: f"{_PAGES[m[1].lower()]} dashboard", question)


def _hardware_gaps(question: str) -> tuple[str, ...]:
    """"missing hardware breakdown", "how many nodes have cabinet info missing": the parts of the Missing Hardware figure."""
    if _TXN_WORD.search(question) and not _RAN_WORD.search(question) or _REPORT.search(question):
        return ()
    named = tuple(k for k, (_, words) in GAPS.items() if words.search(question))
    if re.search(r"\bmissing\s+hardware\b", question, re.IGNORECASE):
        return named or (tuple(GAPS) if _BREAKDOWN.search(question) else ())
    cabinet = named == ("Cabinet Info",) and re.search(r"\bmissing\b|\bwithout\b", question, re.IGNORECASE)
    return named if cabinet and _COUNTS.search(question) and not _ANOTHER.search(question) else ()


def _plain(question: str) -> str:
    """The question without "2G", "4G", "5G": the technology of an audit, not a word for the RAN dashboard."""
    return re.sub(r"\b[245]g\b", " ", question, flags=re.IGNORECASE)


def txn_type(question: str) -> str | None:
    """"MW" or "UBR" when the question names one of them."""
    ubr, mw = re.search(r"\bubr\b", question, re.IGNORECASE), re.search(r"\b(?:mw|microwave)\b", question, re.IGNORECASE)
    return "MW" if mw and not ubr else "UBR" if ubr and not mw else None


def vendors_of(question: str) -> str | None:
    """"How many vendors are in Total NMS on the RAN dashboard?": the list behind that figure, to be counted by its vendor.
    None when the question doesn't ask for the vendors of a dashboard's NMS or nodes."""
    question = _page_names(question)
    board, ran, txn = re.search(r"\bdashboards?\b", question, re.IGNORECASE), _RAN_WORD.search(question), _TXN_WORD.search(question)
    if not _VENDORS.search(question) or _ANOTHER.search(question) or _NMS_ITSELF.search(question):
        return None
    if "Vendor Wise Nodes" in _more_cards(question) and txn and not ran:  # the Txn dashboard's own chart
        return None
    cards = [c for c, words in _CARDS.items() if words.search(question)]
    # "vendors on the RAN dashboard" alone: also Total NMS, where every vendor is (ZTE has servers, but no nodes there)
    if cards == ["Nms Inventory"] and (board or ran or txn or re.search(r"\btotal\s+nms\b", question, re.IGNORECASE)) or board and not cards:
        return "DASH_TOTAL_TXN_NMS" if txn and not ran else "DASH_TOTAL_NMS"
    if board and cards in (["Node Inventory"], ["Site Inventory"]):  # NETIQ's site list has no vendor: its nodes do
        return "MW_UBR_NODE_INVENTORY" if txn and not ran else "RAN_NODE_INVENTORY"
    return None


def names_node_type(question: str) -> bool:
    """"eNodeB count on RAN dashboard": a figure of the Node Distribution chart, when no other discovery card is named."""
    return bool(_more_cards(question)) or {c for c, words in _CARDS.items() if words.search(question)} <= {"Node Inventory"}


def names_both(question: str) -> bool:
    """"on the RAN and Txn dashboard"."""
    return bool(_RAN_WORD.search(question) and _TXN_WORD.search(question))


def names_a_card(question: str) -> bool:
    """A card beside the discovery cards: "capacity wise hops on Txn dashboard" is a chart, not a count by capacity. Only the
    Vendor Wise chart splits by vendor: "vendor wise audit insights" is no figure of the dashboard."""
    more = _more_cards(question)
    return bool(_hardware_gaps(question)) or bool(more) and ("Vendor Wise Nodes" in more or not _VENDORS.search(question))


def _words(text: str) -> set[str]:
    text = re.sub(r"\bnon[\s-]?uniform", "non uniform", re.sub(r"\bstand[\s-]?alone", "stand alone", _DASHBOARD_NAME.sub(" ", text.lower())))
    text = re.sub(r"\blat(?:itude)?s?\s*(?:/|&|,|-|and\s)?\s*long(?:itude)?s?\b", "gps", text)
    text = re.sub(r"\bmissing\s+gps\b", "no gps", re.sub(r"\bran\s+with\s+(?:txn|tnx|mw)\b", "matched", text))
    text = re.sub(r"\binfer\w*|\bpredicted\b", "inferred", text)
    for tech, node in (("2g", "bts"), ("4g", "enodeb"), ("5g", "gnodeb")):
        text = re.sub(rf"\b{tech}\s+nodes?\b", node, text)
    words = {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", text)}
    return {_SAME_WORD.get(w, w) for w in words}


def _tile(row: dict[str, Any], kind: str | None) -> dict[str, Any] | None:
    """One figure with the name shown ("Total Cells2g" -> "Total Cells (2G)"), its technology and the words that name it.
    `kind`: None for the RAN dashboard, "ALL", "MW" or "UBR" for Txn. None: NETIQ's screen doesn't show this tile."""
    title = str(row.get("title") or "")
    if row.get("section") not in _CARDS:
        m = re.search(r"\s*\(([245]G)\)$", title)
        name = title[:m.start()] if m else title
        return {**row, "section": row.get("section"), "title": title, "base": name, "tech": m[1] if m else None,
                "words": _words(name) - {"with", "case", "vs", "previou"}, "also": None}
    on_screen = _ON_RAN if kind is None else _ON_TXN
    screen = on_screen.get(title, title)
    if screen is None:
        return None
    m = re.search(r"\s*([25]g)$", title, re.IGNORECASE)
    tech = (m[1].upper() if m else "4G") if row.get("section") == "Cell Inventory" else None  # NETIQ's plain "Total Cells": 4G
    name = _CAPITALS.sub(lambda w: w[0].upper(), title[:m.start()] if m else title).replace("Trans Link", "Links")
    if row.get("section") == "Hardware Inventory":
        name = name.replace("Inventory", "Hardware")
    if screen != title:
        name = screen.format("MW/UBR" if kind == "ALL" else kind)
    words = _words(title[:m.start()] if m else title) - {"discovered", "tran", "with"}
    return {**row, "section": row.get("section"), "title": f"{name} ({tech})" if tech else name, "base": name, "tech": tech,
            "words": {"matched"} if title == "Ran Matched" else words, "also": _words(name) if screen != title and "{}" not in screen else None}


def _named(tiles: list[dict[str, Any]], said: set[str], several: bool) -> list[dict[str, Any]]:
    """The tiles whose name is in the question; of "Stand Alone" and "Standalone RAN" only the longer one it names."""
    found = {id(t): w for t in tiles for w in (t["words"], t["also"]) if w and w <= said}
    named = [t for t in tiles if id(t) in found and not any(found[id(t)] < w for w in found.values())]
    if several:
        return named
    return [t for t in named if "total" not in t["words"]] or named  # "total count of new nodes" asks for the new ones only


def pick(rows: list[dict[str, Any]], question: str, kind: str | None = None, by_circle: bool = False) -> list[dict[str, Any]]:
    """The figures the question asks for: the ones it names ("new nodes"), a card's total ("NMS count"), a whole card ("NMS
    discovery"), or every card's total ("discovery count"). `kind`: None for RAN, "ALL", "MW" or "UBR" for Txn."""
    order, said = list(_CARDS), _words(question)  # the order of the cards on NETIQ's screen
    tiles = sorted(filter(None, (_tile(r, kind) for r in rows)), key=lambda t: order.index(t["section"]) if t["section"] in order else 9)
    techs = {t.upper() for t in re.findall(r"\b[245]g\b", question, re.IGNORECASE)}
    tiles = [t for t in tiles if not (techs and t["tech"]) or t["tech"] in techs]
    if not by_circle:
        _add_shares(tiles)
    several = bool(re.search(r"\band\b|\baur\b|[,&+]", _BOTH.sub(" ", question)))
    more = _more_cards(question)
    if more:
        return _pick_more([t for t in tiles if t["section"] in _MORE and not (
            by_circle and "%" in t["title"] and t["section"] != "Discovery Health")], more, question, by_circle)
    others = [t for t in tiles if t["section"] in _MORE and t["section"] not in (
        "AI Inference", "Vendor Wise Nodes", "Discovery Health", "Technology Changes") and t["title"] not in _ALL_ISSUES]
    tiles = [t for t in tiles if t["section"] in _CARDS]
    cards = [c for c, words in _CARDS.items() if words.search(question)]
    if "modified" in said and "Transmission Inventory" not in cards:  # only links have a Modified figure beside the Updated one
        said.add("updated")
    named = _named(tiles, said, several) or _once(_named(others, said, several))  # "eNodeB count", "missing VLAN count"
    if _NOT_DONE.search(question):  # "sites not updated" is not the Updated Sites figure, and only NMS has its own
        named = [t for t in named if "not" in t["words"]]
        return named
    if change := said & {"new", "updated", "removed"}:  # "updated sites" that NETIQ didn't send: said so, never the total instead
        named = [t for t in named if several or change & t["words"]]
    if named:
        return _with_all_cells(named)
    if change:
        return [t for t in tiles if change & t["words"] and "not" not in t["words"] and (not cards or t["section"] in cards)]
    totals = [t for t in tiles if "total" in t["words"]]
    if not cards:
        return _with_all_cells(totals)
    inside = [t for t in tiles if t["section"] in cards]
    whole = re.search(r"\bdiscover", question, re.IGNORECASE) or not _COUNTS.search(question)
    return _with_all_cells(inside if whole else [t for t in totals if t["section"] in cards] or inside)


_ALL_ISSUES = ("Total Issues", "Total Consistent Cases", "Consistency Rate (%)")  # over the whole Network Audit Overview


def _add_shares(tiles: list[dict[str, Any]]) -> None:
    """The percentages NETIQ shows beside a figure, rounded as on its screen: "Correct Sites 300 (75%)", "eNodeB 500 (56%)"."""
    inference = {t["title"].removeprefix("Total "): number(t) for t in tiles if t["section"] == "AI Inference" and t["title"].startswith("Total ")}
    nodes = [t for t in tiles if t["section"] == "Node Distribution"]
    for t in tiles:
        whole = sum(map(number, nodes)) if t in nodes else 0 if t["title"].startswith("Total ") or t["section"] != "AI Inference" else \
            inference.get(t["title"].rsplit(" ", 1)[-1], 0)
        if whole:
            share = number(t) / whole * 100
            digits = (2 if 0 < share < 1 else 0) if t in nodes else 1
            t["share"] = (f"{share:.{digits}f}".rstrip("0").rstrip(".") if digits else f"{share:.0f}") + "%"


def _once(tiles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each title once: NETIQ has "GPS issue" in both Audit Insights and the Network Audit chart."""
    return list({t["title"]: t for t in reversed(tiles)}.values())[::-1]


def _pick_more(tiles: list[dict[str, Any]], more: list[str], question: str, by_circle: bool) -> list[dict[str, Any]]:
    """The figures of Audit Insights, AI Inference, Network IP Audit or a chart: the ones named, else the whole card."""
    said = _words(question)
    if "Discovery Health" in more:
        rows = {t["title"]: t for t in tiles if t["section"] == "Discovery Health"}
        cards = [c.split()[0].lower() for c, words in _CARDS.items() if words.search(question)]
        health = [{**t, "status": (rows.get(title.replace("Health (%)", "Status")) or {}).get("value")}
                  for title, t in rows.items() if "%" in title]
        return [t for t in health if t["title"].split()[0].lower() in cards] or health
    if "Audit Insights" in more:
        # Audit Insights is the top five of the Network Audit chart: a type outside it, or every circle's number, is in the chart
        chart = [t for t in tiles if t["section"] == "Network Audit" and t["title"] not in _ALL_ISSUES]
        inside = [t for t in tiles if t["section"] in more]
        named = _once(_named(inside + chart, said, False))
        full = [t for t in chart if "Consistent" not in t["title"]]
        top = _TOP.search(question)
        first = int(top[1] or (1 if re.search(r"\b(?:issue|anomaly|insight)\b", question, re.IGNORECASE) else 5)) if top else None
        return named or (full if by_circle and full else _once(inside)[:first])
    inside = [t for t in tiles if t["section"] in more]
    if more == ["Network Audit"]:
        named = _named([t for t in inside if t["title"] not in _ALL_ISSUES], said, False)
        whole = [t for t in inside if t["title"] in _ALL_ISSUES]
        rest = sorted((t for t in inside if t not in whole and "Consistent" not in t["title"]), key=number, reverse=True)
        if not named and (said & {"total", "all", "rate", "percent", "percentage"} or "consistent" in said):
            return [t for t in whole if ("Consist" in t["title"]) == bool(said & {"consistent", "consistency", "rate", "percent", "percentage"})]
        return named or [*(whole if not by_circle else whole[:1]), *rest]
    if more == ["AI Inference"]:
        said |= {"ai"}
        if only := re.search(r"\b(total\s+)?(node|cell)s?\s+only\b", question, re.IGNORECASE):  # "total cell only": NETIQ's tile
            kinds = [{only[2].lower(), "only"}, *([{only[2].lower(), "total"}] if only[1] else [])]  # "Cell Only", or the total alone
            return [t for t in inside if any(k <= t["words"] for k in kinds)]
        if total := re.search(r"\btotal\s+(?:number\s+of\s+)?(site|node|cell)s?\b", question, re.IGNORECASE):  # not "total AI inferred sites"
            return [t for t in inside if {total[1].lower(), "total"} <= t["words"]]
        tabs = {w for w in ("site", "node", "cell") if w in said}  # NETIQ's Site, Node and Cell tabs
        inside = [t for t in inside if not tabs or tabs & t["words"]]
        if _SUMMARY.search(question) or _BREAKDOWN.search(question):
            return inside
        named = _named(inside, said, False)  # "correct sites in AI inference": "AI inference" is the card there
        return [t for t in named if not t["title"].startswith("AI ")] or named or inside
    named = _named(inside, said, False)
    if not named:  # "missing core count": Missing Core Details
        own = said - set("network ip audit count total of on in the ran dashboard node cell link hop capacity wise distribution "
                         "version configuration vendor".split())
        best = max((len(t["words"] & own) for t in inside), default=0)
        named = [t for t in inside if best and len(t["words"] & own) == best]
    return named or [t for t in inside if "Consistent" not in t["title"]]


def number(tile: dict[str, Any]) -> int | float:
    try:
        n = float(str(tile.get("value") or 0).replace(",", ""))
    except ValueError:
        return 0
    return int(n) if n.is_integer() else n


PERCENT = " (%)"


def _figure(tile: dict[str, Any]) -> tuple[str, str]:
    """The name and the number as said: ("NMS Discovery Health", "75% (Good)"), ("Correct Sites", "300 (75%)")."""
    extra = tile.get("status") or tile.get("share")
    return tile["title"].removesuffix(" (%)"), f"{number(tile):,}{'%' if '(%)' in tile['title'] else ''}{f' ({extra})' if extra else ''}"


def _with_all_cells(tiles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """NETIQ's Cell Discovery card shows the 2G, 4G and 5G cells in one figure, but sends them one by one."""
    cells = [t for t in tiles if t["section"] == "Cell Inventory" and t["tech"] and "total" in t["words"]]
    if len(cells) < 2:
        return tiles
    now, before = sum(map(number, cells)), sum(number({"value": t.get("prevValue")}) for t in cells)
    total = {**cells[0], "title": "Total Cells", "tech": None, "value": str(now), "prevValue": str(before),
             "changePercent": f"{(now - before) / before * 100:+.2f}%" if before else ""}
    at = tiles.index(cells[0])
    return [*tiles[:at], total, *tiles[at:]]


def say(name: str, where: str, tiles: list[dict[str, Any]]) -> str:
    """"On NETIQ's RAN dashboard in Bihar: Total NMS 12, New Discovered NMS 0"."""
    if len(tiles) == 1:
        t = tiles[0]
        before = f" (previous {int(t['prevValue']):,}, change {t.get('changePercent')})" if str(t.get("prevValue") or "").isdigit() else ""
        title, n = _figure(t)
        return f"On NETIQ's {name}{where}, {title} is {n}{before}."
    if {t["section"] for t in tiles} == {"Network IP Audit"}:  # "Missing VLAN 9 (2G 1, 4G 5, 5G 3)" without a sum NETIQ doesn't show
        kinds: dict[str, list[dict[str, Any]]] = {}
        for t in tiles:
            kinds.setdefault(t["base"], []).append(t)
        issues = {k: v for k, v in kinds.items() if not re.search(r"Plane IPs$|^ABIS IPs$", k)} or kinds
        listed = "; ".join(f"{k}: " + ", ".join(f"{t['tech']} {number(t):,}" for t in ts) for k, ts in issues.items())
        rest = f" The table has all {len(tiles)} figures." if len(issues) < len(kinds) else ""
        return f"On NETIQ's {name}{where}, Network IP Audit: {listed}.{rest}"
    card = tiles[0]["section"]
    if card in _MORE and {t["section"] for t in tiles} == {card}:
        where = f"{where}, {_ON_SCREEN.get(card, card)}"
    shown = tiles
    if card == "Network Audit":
        shown = tiles[:8]  # the totals, then the biggest issues
    elif len(tiles) > 6:
        shown = [t for t in tiles if "total" in t["words"] or t["title"].startswith("AI ") or "Changed vs" in t["title"]] or tiles[:6]
    more = "" if len(shown) == len(tiles) else f" The table has all {len(tiles)} figures."
    colon = ":" if card in ("Capacity Wise Hops", "Link Configuration") else ""  # "0 – 250: 60"
    return f"On NETIQ's {name}{where}: " + ", ".join(f"{title}{colon} {n}" for title, n in map(_figure, shown)) + f".{more}"


def say_by_circle(name: str, tiles: list[dict[str, Any]], counts: dict[str, dict[str, int | None]], circle: Callable[[str], str],
                  whole: dict[str, int] | None, everyone: str, of: int) -> str:
    """The first figure circle by circle, then each figure for all of them. `counts`: {circle: {figure: number}}, in the order
    shown; `whole`: NETIQ's own figures for every circle; `of`: how many circles were counted (more than shown for a top 3)."""
    first = tiles[0]["title"]
    some = [c for c in counts if counts[c][first]]
    percent = "%" if "(%)" in first else ""
    listed = ", ".join(f"{circle(c)} {counts[c][first]:,}{percent}" for c in some[:10]) + (f" and {len(some) - 10} more in the table" if len(some) > 10 else "")
    text = f"{first.removesuffix(' (%)')} by circle on NETIQ's {name}: {listed or 'none in any circle'}."
    if len(counts) < of:
        return text + f" These are {len(counts)} of the {of} circles."
    none = [circle(c) for c in counts if counts[c][first] == 0]  # not the unknown ones (None)
    if some and none:
        text += " None in " + (", ".join(none[:5]) + (f" and {len(none) - 5} more" if len(none) > 5 else "")) + "."
    if percent:  # percentages don't add up: NETIQ's own one for all circles, if it was asked
        return text + (f" All circles: {', '.join(f'{k.removesuffix(PERCENT)} {n:,}%' for k, n in whole.items())}." if whole else "")
    sums = {t["title"]: sum(c[t["title"]] or 0 for c in counts.values()) for t in tiles}
    text += f" {everyone}: " + ", ".join(f"{k} {n:,}" for k, n in list(sums.items())[:8]) + "."
    off = [k for k in list(sums)[:8] if whole and k in whole and whole[k] != sums[k]]
    if off:
        text += " NETIQ's own figure for all circles differs: " + ", ".join(f"{k} {whole[k]:,}" for k in off) + "."
    if tiles[0]["section"] == "Audit Insights" and any(n is None for c in counts.values() for n in c.values()):
        text += " NETIQ lists only the top five issues of each circle here, so an empty cell means the issue isn't in that circle's top five."
    return text
