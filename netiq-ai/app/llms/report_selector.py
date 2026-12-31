"""Report Selector: picks the NETIQ report that answers a question, or says honestly that none or several fit.

How a report is chosen (no AI model involved):
1. Each report in `configs/reports/catalog.yaml` is described by the words of its own name and domain, its report
   code when only that report uses it, and a few extra words from its columns (`_EXTRA_WORDS`).
2. Words are matched as whole words (plural "s" ignored), so "port" no longer matches inside "report".
3. A rare word ("ftth", "enodeb", "gateway") counts more than a common one ("mw", "node").
4. Result: MATCH (one report clearly fits), AMBIGUOUS (several fit equally: ask the user), or
   NO_MATCH (nothing fits well enough). Every report ID returned exists in the catalog.
"""

from functools import lru_cache
import math
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from src.session.identity import _NAME_IN_TEXT, circles_in_text
from src.settings.loader import load_report_catalog


class ReportSelectionResult(BaseModel):
    """Result of matching a query against the approved NETIQ report catalog."""
    model_config = ConfigDict(frozen=True)

    status: Literal["MATCH", "AMBIGUOUS", "NO_MATCH"]
    report_id: str | None = None
    report_name: str | None = None
    domain: str | None = None
    confidence: float = 0.0
    candidate_ids: list[str] = Field(default_factory=list)
    supported_filters: list[str] = Field(default_factory=list)
    explanation: str = ""
    domain_choice: bool = False  # the same data in RAN and MW/UBR, and the question names neither: ask which (or both)


# Same meaning, one spelling.
_ALIASES = {
    "microwave": "mw", "enb": "enodeb", "gnb": "gnodeb", "lte": "4g", "gsm": "2g", "ips": "ip",
    "imputed": "imputation", "latlong": "gps", "gw": "gateway",
    "stitch": "stitching", "stitched": "stitching", "unstitched": "stitching",
    "mplane": "m plane", "cplane": "c plane", "uplane": "u plane",  # "M-Plane" written without the hyphen
    # NETIQ's screen names: "TXN Node Validator", "Non-Matched Freq. HOP", "Non-Matched Channel BW. HOP", "Orphan Tnx Links"
    "validator": "validation", "freq": "frequency", "bw": "bandwidth", "tnx": "txn",
    "erfcn": "earfcn",  # a common misspelling (the NETIQ team's questionnaire)
}
# Words that never decide the report.
_GENERIC = {
    "", "a", "an", "the", "of", "and", "or", "to", "vs", "for", "in", "on", "all", "inventory", "report", "data",
    "detail", "network", "list", "show", "summary", "service", "end",
}
# Extra words a report answers, taken from its columns. Multi-word entries match only as a phrase.
_EXTRA_WORDS: dict[str, tuple[str, ...]] = {
    # A question about nodes at a site wants the node list; "sites" alone still goes to the RAN Site report (tie-break)
    "RAN_NODE_INVENTORY": ("site",),
    "RAN_ENODEB": ("4g node", "4g enodeb"),
    "RAN_GNODEB": ("5g node",),
    "RAN_BTS": ("2g node",),
    "RAN_CELL_4G": ("enodeb", "enodeb cell"),  # 4G cells sit on eNodeBs, 5G cells on gNodeBs, 2G cells on BTS
    "RAN_CELL_5G": ("gnodeb",),
    "RAN_CELL_2G": ("bts",),
    "DASH_DELETED_NMS": ("removed nms",),  # NETIQ says "Removed Sites" but "Deleted NMS"
    "DASH_REMOVED_LINKS": ("removed mw link", "removed ubr link", "removed txn link"),
    "RAN_GHOST_NODE": ("orphan node",),  # the RAN dashboard's "Orphan Nodes" are ghost nodes
    "RAN_IP_INVENTORY": ("gateway", "subnet", "transport", "interface ip"),
    "STITCHING_END_TO_END_SERVICE_REPORT": ("path", "n3", "user plane", "hub", "stitching issue", "e2e", "control plane",
                                            "u plane", "c plane", "uplane", "cplane"),
    # NETIQ's own Deviated Cells view: "cells that don't match the baseline" (the audit itself has every record)
    "AI_BASELINE_DEVIATED": ("baseline mismatch", "mismatch baseline", "baseline not match", "match baseline",
                             "baseline se mismatch", "mismatch against baseline", "mismatch with baseline",
                             "deviate from baseline", "baseline deviation", "baseline discrepancy", "audit discrepancy"),
    "AI_RAN_GPS_IMPUTATION": ("lat long", "missing gps"),
    "NETWORK_CHANGE_DETAILS": ("changed", "added", "removed", "name change", "configuration change", "config change"),
    "MW_CONFIGURATION_VALIDATION": ("modulation", "channel spacing"),
    "MW_PLANNED_VS_CONFIGURED": ("w r t planned", "wrt planned", "against planned", "than planned", "from planned",
                                 "compared to planned"),  # "hops running on low capacity w.r.t planned"
    "MW_TXN_DASHBOARD": ("transmission dashboard",),
    "AUDIT_HARDWARE_HEALTH": ("hardware health", "missing hardware"),  # "health" alone is not a network word
    "MW_TXN_ORPHAN_NODES": ("mw orphan node", "txn orphan node", "txn orphan"),  # "txn orphan": beats "orphan node"
    "MW_NON_MATCHED_CHANNEL_BANDWIDTH": ("non matched channel bandwidth", "bandwidth mismatch", "mismatched bandwidth"),  # without "hop" too
    "NH_NODES_MISSING_NAME": ("no name", "without name", "without a name", "unnamed node", "name missing", "missing name"),  # "orphan nodes" alone: the RAN ghost nodes
    "MW_NON_MATCHED_FREQUENCY": ("frequency mismatch", "mismatched frequency"),
    "MW_NON_MATCHED_HOP_TYPE": ("hop type mismatch", "mismatched hop type", "non matched hop"),  # "TXN Non Matched Hop"
    "NH_NODES_NO_CELL": ("without cell", "without any cell", "no cell"),
    "DASH_UPDATED_NODES": ("node were updated", "node got updated", "node updated"),
    "AUDIT_MAPPING_RULES": ("mapping rule", "2g compliance"),
    "SITE_TOPOLOGY": ("topology",),  # look-ups: the ID in the question goes to NETIQ (api.id_param)
    "SITE_MAP": ("site map",),
    "NODE_DEPENDENT_SITES": ("dependent site", "depend on node"),
    "MW_LINK_DEGRADATION_TREND": ("degradation trend", "link trend"),
    "DASH_NEW_CELLS": ("new 2g cell", "new 4g cell", "new 5g cell"),  # the technology goes to NETIQ as a filter
    "DASH_UPDATED_CELLS": ("updated 2g cell", "updated 4g cell", "updated 5g cell"),
    "DASH_REMOVED_CELLS": ("removed 2g cell", "removed 4g cell", "removed 5g cell"),
    # Everyday wordings of report names ("IPs without gateway", "4G duplicate cells", no "audit")
    "NH_DEGRADED_RSL_LINKS": ("degraded rsl", "rsl degraded", "low rsl", "bad rsl", "poor rsl", "weak rsl",
                              # NETIQ's only list of degraded links
                              "degraded link", "degraded mw link", "link degraded", "link are degraded", "link is degraded"),
    "AUDIT_DUPLICATE_IP": ("duplicate ip", "ip duplicate"),
    "NH_IP_MISSING_GATEWAY": ("without gateway", "no gateway"),
    "NH_IP_MISSING_VLAN": ("without vlan", "no vlan"),
    "DASH_STANDALONE_SITES": ("standalone site", "standalone mw site", "standalone ubr site", "standalone mw ubr site", "standalone txn site",
                              "standalone txn"),  # above "txn site"
    "DASH_STANDALONE_RAN_SITES": ("standalone ran site",),
    "DASH_STANDALONE_SITES_NO_GPS": ("standalone site with no gps", "standalone site without gps", "txn site without lat long",
                                     "txn site without gps"),
    "DASH_RAN_MATCHED_SITES": ("ran site with txn", "ran with txn"),
    "DASH_HARDWARE_MISSING_SERIAL": ("without serial number", "no serial number", "missing serial number", "serial number missing"),
    "AUDIT_DUPLICATE_2G_CELL": ("2g duplicate cell", "duplicate 2g cell", "duplicate cell"),  # "duplicate cell" alone: which of the three?
    "AUDIT_DUPLICATE_4G_CELL": ("4g duplicate cell", "duplicate 4g cell", "duplicate cell"),
    "AUDIT_DUPLICATE_5G_CELL": ("5g duplicate cell", "duplicate 5g cell", "duplicate cell"),
    "AUDIT_DUPLICATE_EQUIPMENT": ("duplicate equipment", "duplicate hardware"),
    # NETIQ's own smart shortcuts on its home screen, worded as NETIQ words them
    # ...and the audit summary NETIQ's dashboard shows ("latest audit result for RAN in Gujarat")
    "RAN_AUDIT_INSIGHTS": ("critical anomalies", "anomalies", "anomaly", "audit insight", "top audit issue",
                           "audit result", "audit summary", "audit status"),
    "MW_AUDIT_INSIGHTS": ("critical anomalies", "anomalies", "anomaly", "audit insight", "top audit issue",
                          "audit result", "audit summary", "audit status"),
    "AUDIT_GPS_ACCURACY": ("missing gps coordinate", "gps coordinate"),
    "AUDIT_DUPLICATE_NODE": ("duplicate node id", "duplicate node ids", "ran duplicate node"),
    # NETIQ's own names for a report, from its screens and its RAN data description, where they differ from ours
    "MW_UBR_NODE_INVENTORY": ("transmission node",),  # "Transmission Node Report"
    "MW_UBR_SITE_INVENTORY": ("txn site",),  # else "Txn" alone names the orphan audit (its code says txn)
    "AUDIT_MISSING_REMARKS": ("missing remark",),  # "Missing Remarks Report"
    "AUDIT_MISSING_FIELDS": ("missing field detector",),  # NETIQ's name only: "missing fields" alone is in other questions
    "AUDIT_IP_VALIDATION": ("ip address validation", "ip validation", "ip validator", "ip address validator"),  # "IP Address Validator"
}
_ONLY = re.compile(r"^\s*(?:(?:show|give)\s+(?:me\s+)?)?(?:only|just|sirf|bas)\s+(?:show\s+(?:me\s+)?)?", re.IGNORECASE)
_TECH_OR_VENDOR = re.compile(r"\b(?:2g|3g|4g|5g|mw|ubr|ftth|nokia|ericsson|huawei|zte|samsung)\b", re.IGNORECASE)
_AT_SITE = re.compile(r"\b(?:at|on|of|for|from|in)\s+(?:the\s+)?site(?:\s+id)?\s+(?=[\w.-]*\d)[\w.-]{5,}", re.IGNORECASE)
# NETIQ's Decommission Ledger: everything ever deleted from the network, one list per kind of record. "Removed" is not its
# word: that is the dashboard's list of what is gone since the last import. Nor is "deleted" next to "dashboard".
_DECOMMISSIONED = re.compile(r"\bdecom(?:m?is+ion\w*)?\b|\bretired\b", re.IGNORECASE)
_DELETED = re.compile(r"\b(?:deleted|deletion|delete\s+(?:ho|hu\w*|kiy\w*))\b", re.IGNORECASE)
_NOT_THE_LEDGER = re.compile(r"\b(?:dashboards?|cards?|tiles?|kpis?)\b|\b(?:not|non|never)[\s-]+(?:(?:yet|been|marked|as)\s+)*(?:decom|delet)",
                             re.IGNORECASE)
_LEDGER_LISTS = {"NMS": r"nms|ems", "SITES": r"sites?", "NODES": r"nodes?|enodebs?|gnodebs?|nodebs?|bts|sran\w*", "CELLS": r"cells?",
                 "HARDWARE": r"hardware|hw|boards?|modules?|equipments?"}
_NOT_IN_LEDGER = re.compile(r"\b(?:links?|hops?|cabinets?|transceivers?|sfps?|ports?|rr?us?|vlans?)\b", re.IGNORECASE)
_LEDGER_SIDES = {"RAN": r"ran|[2-5]g|lte|enodebs?|gnodebs?|nodebs?|bts|sran\w*|cells?", "TXN": r"mw|ubr|txn|tnx|transmission|transport|microwave"}
# Words that name a place or a column, not the records asked for: "nodes at site AB1234", "only Site ID of the nodes"
_LEDGER_NOT_A_LIST = re.compile(r"\b(?:at|on|of|for|from|in|under)\s+(?:the\s+)?(?:site|node|cell)(?:\s+id)?\s+(?=[\w.-]*\d)[\w.-]{4,}"
                                r"|\b(?:site|node|cell|nms|ems|board)\s+(?:ids?|names?|types?|ip|category)\b", re.IGNORECASE)


def asks_ledger(question: str) -> bool:
    """"Decommissioned RAN sites", "deleted nodes in Bihar": about what was deleted from the network, kept in NETIQ's ledger."""
    if _NOT_THE_LEDGER.search(question):
        return False
    return bool(_DECOMMISSIONED.search(question)) or bool(_DELETED.search(question)) and not (
        _NOT_IN_LEDGER.search(question) and not _ledger_kinds(question))  # "deleted MW links": the dashboard has those


def _ledger_kinds(question: str) -> list[str]:
    said = _LEDGER_NOT_A_LIST.sub(" ", question)
    found = [[k for k, words in _LEDGER_LISTS.items() if re.search(rf"\b(?:{words})\b", q, re.IGNORECASE)] for q in (said, question)]
    return found[0] or found[1]


def ledger_lacks(question: str) -> bool:
    """Decommissioned links, cabinets...: the chat has no ledger list of them."""
    return asks_ledger(question) and bool(_NOT_IN_LEDGER.search(question)) and not _ledger_kinds(question)


def _ledger_list(question: str, catalog: dict[str, Any]) -> ReportSelectionResult:
    """The ledger list a question asks for, or which ones to choose from."""
    if ledger_lacks(question):
        return ReportSelectionResult(status="NO_MATCH", explanation="The Decommission Ledger lists have no such records.")
    kinds = _ledger_kinds(question)
    sides = [s for s, words in _LEDGER_SIDES.items() if re.search(rf"\b(?:{words})\b", question, re.IGNORECASE)] or [*_LEDGER_SIDES]
    lists = [r for s in sides for k in kinds or _LEDGER_LISTS if (r := f"LEDGER_{s}_{k}") in catalog]
    if len(lists) != 1:
        return ReportSelectionResult(status="AMBIGUOUS", candidate_ids=lists, domain_choice=len(kinds) == 1 and len(lists) == 2,
                                     explanation=f"The Decommission Ledger has several lists for this: {lists}.")
    rep = catalog[lists[0]]
    return ReportSelectionResult(status="MATCH", report_id=lists[0], report_name=rep.get("name"), domain=rep.get("domain"), confidence=1.0,
                                 candidate_ids=lists, supported_filters=["circle"],
                                 explanation="The question asks for what was deleted from the network: NETIQ's Decommission Ledger.")


_DEFAULT_DOMAIN_WORD = "ran"  # a question that names no domain means RAN, so "ran" missing from it is no penalty
# ...except for data both RAN and MW/UBR hold: then the question that names neither domain asks "RAN, MW/UBR or both?"
_RAN_AND_MW = {
    "RAN_NODE_INVENTORY": "MW_UBR_NODE_INVENTORY", "RAN_BOARD_HARDWARE": "MW_UBR_BOARD_HARDWARE",
    "RAN_IP_INVENTORY": "MW_UBR_IP_INVENTORY", "RAN_SITE_INVENTORY": "MW_UBR_SITE_INVENTORY",
    "AUDIT_DUPLICATE_NODE": "MW_DUPLICATE_NODE_AUDIT", "RAN_AUDIT_INSIGHTS": "MW_AUDIT_INSIGHTS",
}
_MW_AND_RAN = {mw: ran for ran, mw in _RAN_AND_MW.items()}  # "duplicate nodes" alone lands on the MW one
_NAMES_A_DOMAIN = {"ran", "mw", "ubr", "txn", "transmission", "link", "hop", "2g", "3g", "4g", "5g", "enodeb", "gnodeb",
                   "bts", "nodeb", "sran", "cell", "ftth", "wireline", "olt", "ont"}
_FIXED_CIRCLE_DOMAINS = {"FTTH": {"ftth", "olt", "ont", "fibre", "fiber", "gpon"}, "Wireline": {"wireline"}}
# "Cells Missing LAC" matches only as that phrase: "cells ARE missing lac", "cells without lac" name it too
_MISSING_FIELD = re.compile(r"^(?:cell|node|ip|hardware) missing (.+)$")
# A summary-only report (catalog `summary_only: true`) answers only questions that ask for a summary.
_SUMMARY_WORDS = re.compile(r"\b(summary|summaries|overview|overall|stats?|statistics|kpis?)\b")
# Stitching (also typed "stiching"): "which sites are unstitched" lists the stitching report's Unresolved services;
# "stitching status / how complete" is NETIQ's stitching summary (stitched, partial, unresolved counts). Not "why".
UNSTITCHED = re.compile(r"\bun-?stit?ch\w*|\bnot\s+(?:yet\s+)?stit?ch\w*|\bstit?ch\w*\s+(?:nahi|nhi|not)\b|\bno\s+stit?ch\w*"
                        r"|\bwithout\s+(?:any\s+)?stit?ch\w*|\bstit?ching\s+(?:is\s+|are\s+)?pending\b|\bpending\s+(?:for\s+)?stit?ching\b", re.I)
_STITCH_PROGRESS = re.compile(r"\bstit?ch\w*\b.*\b(?:status|complete|completed|done|coverage|progress|percent|percentage|kitna|kitni)\b|\b(?:status|coverage|progress)\b.*\bstit?ch", re.I)
_NOT_A_STITCH_ASK = re.compile(r"^\s*why\b|\bcalculat|\bmeans?\b|\bmeaning\b|\bmatlab\b|\bcache\b", re.I)
# "how many sites are stitched": NETIQ's summary counts the sites of each status. Its report lists hops, so its total is no
# answer; it is still the one for a technology, a vendor, a plane, one ID or the hops themselves (24 Dec)
_STITCH_COUNT = re.compile(
    r"^(?=.*(?:\b(?:how\s+many|count|number\s+of|total|kitn\w+|percent\w*|compare|comparison|vs|versus|top|most|highest"
    r"|least|lowest|(?:each|every|per|by)\s+circles?)\b|\bcircle[\s-]*wise|%))(?=.*stit?ch)"
    r"(?=.*(?:stit?ched|\bpartial|\bunresolved|\bsuggested|\bnot\s+(?:yet\s+)?stit?ch|\bstit?ch\w*\s+(?:nahi|nhi)))"
    r"(?!.*(?:\b(?:\w-?)?plane\b|\babis\b|\bconfidence\b|\bhops?\b|\blinks?\b|\brecords?\b|\brows?\b|\bvlans?\b|\bip\b"
    r"|\d{3,}))(?!(?=.*\breports?\b)(?!.*(?:\b(?:sites?|services?|summary|overview|percent\w*|circle[\s-]*wise)\b|%)))", re.I)
_STITCHED_LIST = re.compile(r"\bstit?ched\b.*\b(?:services?|sites?|paths?)\b|\b(?:services?|sites?|paths?)\b.*\bstit?ched\b", re.I)


# "unresolved sites in Punjab", "sites that are partial": statuses only NETIQ's stitching has, so the word itself is not needed
STITCH_STATUS_LIST = re.compile(
    r"^(?!.*\b(?:gps|parameters?|cells?|nodes?|boards?|hardware|upgrade|audits?|issues?|ip|links?|names?|locations?)\b)(?=.*(?:"
    r"\b(?:partial(?:ly)?|unresolved)\s+(?:[245]g\s+)?(?:sites?|services?|paths?)\b|\b(?:sites?|services?|paths?)\s+(?:\w+\s+){0,2}(?:partial|unresolved)\b"
    r"|\bsuggested\s+(?:services?|paths?)\b|\b(?:services?|paths?)\s+(?:\w+\s+){0,2}suggested\b))"
    # and the lists NETIQ's Stitching page opens itself
    r"|\bedge\s+rout\w+\s+(?:discrepanc|issue|problem)|\bedge\s+vlans?\s+mis-?match|\bun-?assigned\s+(?:service\s+)?node\s+identifiers?\b"
    r"|\blow(?:er)?[\s-]+confidence\s+(?:services?|paths?|sites?)\b", re.I)


def counts_stitched_sites(question: str) -> bool:
    """"How many sites are stitched", "circle wise unstitched sites", "stitched vs partial": NETIQ's summary has the number."""
    return bool(_STITCH_COUNT.search(question)) and not (_NOT_A_STITCH_ASK.search(question) or _TECH_OR_VENDOR.search(question))


# NETIQ has two reports called "Cell-to-RU Link Audit": the Network Health Scorecard's (the cells whose mapping failed), and
# the AI Insights Engine's (every cell, with the radio unit the AI suggests). Only "AI" asks for the second (QA, 24 Dec)
_RU = r"(?:r?rus?|radio[\s_-]+units?)\b"
_CELL_TO_RU = re.compile(rf"\bcells?[\s_-]+(?:to|2)[\s_-]+{_RU}|\br?rus?[\s_-]+to[\s_-]+cells?\b"
                         rf"|\b{_RU}[\s_-]+(?:mapping|link)|\bcells?[\s_-]+{_RU}[\s_-]+audit", re.I)
_BY_AI = re.compile(r"\bai\b|suggest|\bpredict|\binfer|\bconfidence\b|\bcompleteness\b|\binsights?\s+engine\b", re.I)
# The same for duplicates: "AI duplicate nodes" is the engine's Duplicates tab, "duplicate nodes" is the audit
_AI_DUPLICATES = {"AI_DUPLICATE_NODE_IDS": re.compile(r"\b(?:nodes?|sites?)\b", re.I), "AI_DUPLICATE_CELL_NAMES": re.compile(r"\bcells?\b", re.I)}
_SAYS_AI = re.compile(r"\bai\b(?!.*\b(?:ip|hardware|boards?|equipments?|mw|ubr|txn|dashboard|resolution)\b)", re.I)
_A_SUMMARY = re.compile(r"\bsummar|\boverview\b|\bstat(?:s|istics)\b|\bkpis?\b", re.I)  # only the AI one has a summary

_MIN_SCORE = 2.0  # below this the best report is a guess, not a match
_NON_MATCHED = ("MW_NON_MATCHED_FREQUENCY", "MW_NON_MATCHED_HOP_TYPE", "MW_NON_MATCHED_CHANNEL_BANDWIDTH")
# Word weights use the catalog size they were tuned on, not the current one: a bigger catalog would make every word
# heavier and push one-word questions ("show nodes") over _MIN_SCORE. New reports still make the words they share lighter.
_WEIGHT_BASE = 61


def _words(text: str) -> list[str]:
    words = []
    for w in re.split(r"[^a-z0-9]+", text.lower()):
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        words.append(_ALIASES.get(w, w))
    return [w for w in words if w not in _GENERIC]


@lru_cache(maxsize=1)
def _vendor_or_circle() -> re.Pattern[str]:
    """A vendor's or a circle's name. In "standalone Nokia sites" it stands inside the report's name without being part of it."""
    from app.orchestrator.entities import _CANONICAL_VENDORS  # here: that module imports this one
    return re.compile(rf"\bnew\s+delhi\b|\b(?:{'|'.join(map(re.escape, sorted(_CANONICAL_VENDORS, reverse=True)))})\b(?:'s)?|{_NAME_IN_TEXT.pattern}", re.IGNORECASE)


class ReportSelector:
    """Matches user questions against the verified NETIQ report catalog."""

    def __init__(self) -> None:
        self._catalog_cache: dict[str, dict[str, Any]] | None = None
        self._index: tuple[dict[str, set[str]], dict[str, set[str]], dict[str, float]] | None = None

    def get_catalog(self) -> dict[str, dict[str, Any]]:
        """Public accessor for the cached report catalog."""
        return self._get_catalog()

    def _get_catalog(self) -> dict[str, dict[str, Any]]:
        """Load and cache report definitions from configs/reports/catalog.yaml."""
        if self._catalog_cache is None:
            raw_cat = load_report_catalog()
            reports_list = raw_cat.get("reports", []) if isinstance(raw_cat, dict) else []
            self._catalog_cache = {r["id"]: r for r in reports_list if "id" in r}
        return self._catalog_cache

    def _get_index(self) -> tuple[dict[str, set[str]], dict[str, set[str]], dict[str, float]]:
        """Per report: its name words and all its match keys; per key: its weight (rarer = heavier)."""
        if self._index is None:
            catalog = self._get_catalog()
            codes = [r.get("report_code", "") for r in catalog.values()]
            name_words: dict[str, set[str]] = {}
            keys: dict[str, set[str]] = {}
            for rep_id, rep in catalog.items():
                name_words[rep_id] = set(_words(rep.get("name", "")))
                k = name_words[rep_id] | set(_words(rep.get("domain", "")))
                code = rep.get("report_code", "")
                if code and code != "Not established" and codes.count(code) == 1:  # a shared code can't tell reports apart
                    k |= set(_words(code))
                k |= {" ".join(_words(e)) for e in _EXTRA_WORDS.get(rep_id, ())}
                if _DEFAULT_DOMAIN_WORD not in _words(rep.get("domain", "")):
                    k.discard(_DEFAULT_DOMAIN_WORD)  # "RAN" in an MW or AI report's name is its subject, not its domain
                keys[rep_id] = k
            # A `phrase_only` report (one per NETIQ audit type) matches only its name as a phrase, so its common words
            # ("duplicate", "cell", "audit") don't pull other questions. The phrase weighs what its words weigh.
            side = {r for r, rep in catalog.items() if rep.get("summary_only") or rep.get("phrase_only")}
            phrases: set[str] = set()
            for rep_id in (r for r in side if catalog[r].get("phrase_only")):
                phrase = " ".join(_words(catalog[rep_id].get("name", "").split(" - ", 1)[-1]))
                name_words[rep_id] = {phrase}
                keys[rep_id] = {phrase} | {" ".join(_words(e)) for e in _EXTRA_WORDS.get(rep_id, ())}
                field = _MISSING_FIELD.match(phrase)
                if field:
                    keys[rep_id] |= {f"missing {field[1]}", f"without {field[1]}", f"no {field[1]}"}
                if " with no " in phrase:  # "Sites With No GPS": "sites without gps" too
                    keys[rep_id].add(phrase.replace(" with no ", " without "))
                phrases.add(phrase)  # its _EXTRA_WORDS hints keep the usual weight
            # Summary-only and phrase-only reports don't make other reports' words rarer: they count only for words
            # no other report has.
            df: dict[str, int] = {}
            summary_df: dict[str, int] = {}
            for rep_id, k in keys.items():
                counts = summary_df if rep_id in side else df
                for key in k - phrases:
                    counts[key] = counts.get(key, 0) + 1
            for key, c in summary_df.items():
                df.setdefault(key, c)
            # A phrase counts as that many rare words.
            weight = {key: max(math.log(_WEIGHT_BASE / c), 0.0) * len(key.split()) for key, c in df.items()}
            for p in phrases:
                weight[p] = sum(weight.get(w, math.log(_WEIGHT_BASE)) for w in p.split())
            self._index = (name_words, keys, weight)
        return self._index

    def only_names_report(self, question: str) -> bool:
        """"show only Nokia ghost nodes in Assam", "only 4G cells": the words after "only" name a report themselves, so it
        can be a question of its own. "show only Nokia", "only 4G" need the answer before them."""
        rest = _ONLY.sub("", question)
        return (rest != question and self.select_report(rest).status == "MATCH"
                and self.select_report(_TECH_OR_VENDOR.sub(" ", rest)).status != "NO_MATCH")

    def missing_value_reports(self) -> set[str]:
        """NETIQ's reports about missing values ("nodes without name", "cells missing TAC"): a question that picks one
        asks for that report, not for an "is empty" condition on another report."""
        _, keys, _ = self._get_index()
        return {rep for rep, k in keys.items() if any(re.search(r"\b(?:missing|without|no)\b", w) for w in k)}

    def names_missing_list(self, question: str) -> bool:
        """The question already has NETIQ's words for a list of something missing ("txn sites without gps", "no gateway")."""
        report, said = self.select_report(question).report_id, f" {' '.join(_words(question))} "
        return report in self.missing_value_reports() and not report.startswith("AI_") and any(
            " " in k and f" {k} " in said and re.search(r"\b(?:missing|without|no)\b", k) for k in self._get_index()[1][report])

    def select_report(self, query: str) -> ReportSelectionResult:
        """Deterministically match user query to verified report in catalog."""
        catalog = self._get_catalog()
        if not catalog:
            return ReportSelectionResult(status="NO_MATCH", explanation="Report catalog is empty or unavailable.")

        rest = _AT_SITE.sub(" ", query)
        if rest != query:  # "MW nodes at site AB1234": "site" says where, it doesn't name the report
            found = self.select_report(rest)
            if found.status != "NO_MATCH":
                return found

        if asks_ledger(query) and "LEDGER_RAN_SITES" in catalog:
            return _ledger_list(query, catalog)
        q = query.lower()
        wants_summary = bool(_SUMMARY_WORDS.search(q))
        # "why are sites unresolved in Bihar" is the list, whose Remarks say why; without a circle it is a question for the documents
        why_here = q.lstrip().startswith("why") and not re.search(r"\bcalculat|\bmean", q) and circles_in_text(query)
        stitch = None if _NOT_A_STITCH_ASK.search(q) and not why_here else (
            "STITCHING_SUMMARY" if counts_stitched_sites(q) else
            "STITCHING_END_TO_END_SERVICE_REPORT" if UNSTITCHED.search(q) or STITCH_STATUS_LIST.search(q) else
            "STITCHING_SUMMARY" if _STITCH_PROGRESS.search(q) else
            "STITCHING_END_TO_END_SERVICE_REPORT" if _STITCHED_LIST.search(q) else None)
        if stitch in catalog:
            rep = catalog[stitch]
            return ReportSelectionResult(
                status="MATCH", report_id=stitch, report_name=rep.get("name"), domain=rep.get("domain"),
                confidence=1.0, candidate_ids=[stitch], supported_filters=["circle"],
                explanation="Stitching: unstitched sites are the report's Unresolved rows; status is the summary.")
        if _CELL_TO_RU.search(q) and not _A_SUMMARY.search(q):
            link = "AI_CELL_TO_RU_LINK_AUDIT" if _BY_AI.search(q) else "AUDIT_CELL_RU_MAPPING"
            if link in catalog:
                rep = catalog[link]
                return ReportSelectionResult(
                    status="MATCH", report_id=link, report_name=rep.get("name"), domain=rep.get("domain"), confidence=1.0,
                    candidate_ids=[link], supported_filters=["circle"],
                    explanation="NETIQ has two Cell-to-RU link audits: the AI one is for questions that say AI.")
        if re.search(r"\bduplicat", q) and _SAYS_AI.search(q) and not _A_SUMMARY.search(q) and set(_AI_DUPLICATES) <= catalog.keys():
            named = [r for r, words in _AI_DUPLICATES.items() if words.search(q)]
            if len(named) != 1:
                return ReportSelectionResult(status="AMBIGUOUS", candidate_ids=list(_AI_DUPLICATES),
                                             explanation="The AI finds duplicate node IDs and duplicate cell names.")
            rep = catalog[named[0]]
            return ReportSelectionResult(status="MATCH", report_id=named[0], report_name=rep.get("name"), domain=rep.get("domain"),
                                         confidence=1.0, candidate_ids=named, supported_filters=["circle"],
                                         explanation="The AI Insights Engine's duplicates: the question says AI.")
        if re.search(r"\bduplicate\s+ip(?:\s+address)?\b", q) and "AUDIT_DUPLICATE_IP" in catalog:
            rep = catalog["AUDIT_DUPLICATE_IP"]
            return ReportSelectionResult(
                status="MATCH", report_id="AUDIT_DUPLICATE_IP", report_name=rep.get("name"),
                domain=rep.get("domain"), confidence=1.0, candidate_ids=["AUDIT_DUPLICATE_IP"],
                supported_filters=["circle"], explanation="Matched the dedicated duplicate-IP audit.",
            )
        # Link degradation over time and capacity span two reports: ask which one.
        if "degradation" in q and ("microwave" in q or "mw" in q) and not wants_summary and "trend" not in q:
            candidates = [c for c in ("MW_CAPACITY_HOP", "MW_TRANSMISSION_LINK_INVENTORY") if c in catalog]
            return ReportSelectionResult(
                status="AMBIGUOUS", candidate_ids=candidates,
                explanation=f"The question fits several reports: {candidates}.",
            )

        # Settings that differ between a hop's two ends: NETIQ checks frequency, hop type and channel bandwidth in
        # three reports. A question naming several of them (or none) asks which one.
        if re.search(r"\bmismatch|\bnon[\s-]?matched\b", q) and re.search(r"\b(?:a\s*(?:and|&|/)\s*z|both)\s+ends?\b", q):
            kinds = [r"\bfrequenc", r"\bhop\s+type\b", r"\bchannel\s+(?:width|bandwidth|bw|spacing)\b|\bbandwidth\b"]
            if sum(bool(re.search(k, q)) for k in kinds) != 1:
                candidates = [c for c in _NON_MATCHED if c in catalog]
                return ReportSelectionResult(status="AMBIGUOUS", candidate_ids=candidates,
                                             explanation=f"The question fits several reports: {candidates}.")

        name_words, keys, weight = self._get_index()
        q = re.sub(r"\bend[\s-]*to[\s-]*end\b", "e2e", q)  # "end" and "to" alone are filler words
        q_words = _words(q)
        if "txn" in q_words and not {"mw", "ubr"} & set(q_words):  # Txn is MW and UBR together (NETIQ's Type: ALL)
            q_words += ["mw", "ubr"]  # at the end, so phrases such as "txn orphan node" still match
        # as asked | without vendor and circle names, so "standalone Nokia sites" still says "standalone sites"
        q_text = f" {' '.join(q_words)} | {' '.join(_words(_vendor_or_circle().sub(' ', q)))} "
        q_set = set(q_words)

        ranked: list[tuple[float, int, bool, bool, str]] = []
        for rep_id, rep_keys in keys.items():
            if rep_id in _AI_DUPLICATES:  # only for questions that say AI, above
                continue
            summary_only = bool(catalog[rep_id].get("summary_only"))
            if summary_only and (not wants_summary or catalog[rep_id].get("domain") == "Stitching" and not re.search("stit?ch", q)):
                continue  # "Stitching - Circle Wise" is no answer to "total nodes across all circles"
            matched = {k for k in rep_keys if (f" {k} " in q_text if " " in k else k in q_set)}
            score = sum(weight[k] for k in matched)
            if score <= 0:
                continue
            missing = len(name_words[rep_id] - matched - {_DEFAULT_DOMAIN_WORD})  # name words the user did not say
            not_inventory = "inventory" not in catalog[rep_id].get("name", "").lower()  # on a tie, the plain inventory wins
            # on a tie, a summary question gets the summary report
            ranked.append((score, missing, not summary_only, not_inventory, rep_id))

        # FTTH and Wireline data has no state circle (NETIQ files it under fixed circles FTTH / WIRELINE): their reports
        # win a generic word ("link", "port") only when the question names them or nothing else fits
        named = {d for d, words in _FIXED_CIRCLE_DOMAINS.items() if q_set & words}
        others = [r for r in ranked if catalog[r[4]].get("domain") not in _FIXED_CIRCLE_DOMAINS
                  or catalog[r[4]].get("domain") in named]
        ranked = others or ranked

        if not ranked:
            return ReportSelectionResult(status="NO_MATCH", explanation="No report in catalog matches the query.")

        ranked.sort(key=lambda r: (-r[0], r[1], r[2], r[3]))
        top_score, top_id = ranked[0][0], ranked[0][4]
        # A light word still names a report when it is that report's whole name ("nodes in bihar": RAN Node Inventory).
        whole_name = ranked[0][1] == 0 and not any(r[1] == 0 and math.isclose(r[0], top_score) for r in ranked[1:])
        if top_score < _MIN_SCORE and not whole_name:
            return ReportSelectionResult(
                status="NO_MATCH", candidate_ids=[r[4] for r in ranked[:3]],
                explanation="Query has insufficient match confidence against catalog reports.",
            )

        tied = [r[4] for r in ranked if math.isclose(r[0], top_score) and r[1:4] == ranked[0][1:4]]
        if len(tied) > 1:
            return ReportSelectionResult(
                status="AMBIGUOUS", candidate_ids=tied,
                explanation=f"The question fits several reports equally: {tied}.",
            )

        pair = _RAN_AND_MW.get(top_id) or _MW_AND_RAN.get(top_id)
        # "nodes across RAN and MW": both named, so both are wanted (the chat counts each and adds them up)
        names_both = "ran" in q_set and bool(q_set & {"mw", "ubr", "microwave"})
        if pair in catalog and (not q_set & _NAMES_A_DOMAIN or names_both):
            ran_mw = [top_id, pair] if top_id in _RAN_AND_MW else [pair, top_id]
            return ReportSelectionResult(
                status="AMBIGUOUS", candidate_ids=ran_mw, domain_choice=True,
                explanation=f"RAN and MW/UBR both hold this and the question names neither: {ran_mw}.",
            )

        matched_rep = catalog[top_id]
        return ReportSelectionResult(
            status="MATCH",
            report_id=top_id,
            report_name=matched_rep.get("name"),
            domain=matched_rep.get("domain"),
            confidence=round(min(top_score / 6.0, 1.0), 2),
            candidate_ids=[top_id],
            supported_filters=["circle", "node_id", "status"],
            explanation=f"Deterministically matched report '{top_id}' from catalog.",
        )


default_report_selector = ReportSelector()


def vs_in_report_name(query: str) -> bool:
    """The question names a report whose own name has 'vs' in it ('planned vs configured summary'):
    that 'vs' is part of the name, not a comparison of two things."""
    sel = default_report_selector.select_report(query)
    return sel.status == "MATCH" and bool(re.search(r"\b(vs|versus)\b", (sel.report_name or "").lower()))


def says_report_name(query: str) -> bool:
    """The question is just a report's name ("missing parameter predictions"): nothing in it to clarify."""
    sel = default_report_selector.select_report(query)
    return sel.status == "MATCH" and set(_words(query)) <= set(_words(sel.report_name or ""))


def names_summary_report(query: str) -> bool:
    """The question names a ready-made NETIQ summary report, so its 'summary' is that report, not a calculation."""
    sel = default_report_selector.select_report(query)
    entry = default_report_selector.get_catalog().get(sel.report_id or "", {})
    return sel.status == "MATCH" and bool(entry.get("summary_only") or "summary" in (sel.report_name or "").lower())
