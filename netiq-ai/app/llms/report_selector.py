"""Report Selector: picks the NETIQ report that answers a question, or says honestly that none or several fit.

How a report is chosen (no AI model involved):
1. Each report in `configs/reports/catalog.yaml` is described by the words of its own name and domain, its report
   code when only that report uses it, and a few extra words from its columns (`_EXTRA_WORDS`).
2. Words are matched as whole words (plural "s" ignored), so "port" no longer matches inside "report".
3. A rare word ("ftth", "enodeb", "gateway") counts more than a common one ("mw", "node").
4. Result: MATCH (one report clearly fits), AMBIGUOUS (several fit equally: ask the user), or
   NO_MATCH (nothing fits well enough). Every report ID returned exists in the catalog.
"""

import math
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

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


# Same meaning, one spelling.
_ALIASES = {
    "microwave": "mw", "enb": "enodeb", "gnb": "gnodeb", "lte": "4g", "gsm": "2g", "ips": "ip",
    "imputed": "imputation", "latlong": "gps", "gw": "gateway",
    "stitch": "stitching", "stitched": "stitching", "unstitched": "stitching",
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
    "RAN_ENODEB": ("4g node",),
    "RAN_GNODEB": ("5g node",),
    "RAN_BTS": ("2g node",),
    "RAN_CELL_4G": ("enodeb",),  # 4G cells sit on eNodeBs, 5G cells on gNodeBs, 2G cells on BTS
    "RAN_CELL_5G": ("gnodeb",),
    "RAN_CELL_2G": ("bts",),
    "RAN_GHOST_NODE": ("orphan node",),  # the RAN dashboard's "Orphan Nodes" are ghost nodes
    "RAN_IP_INVENTORY": ("gateway", "subnet", "transport"),
    "STITCHING_END_TO_END_SERVICE_REPORT": ("path", "n3", "user plane", "hub"),
    "AI_RAN_GPS_IMPUTATION": ("lat long",),
    "NETWORK_CHANGE_DETAILS": ("changed", "added", "removed", "name change"),
    "MW_CONFIGURATION_VALIDATION": ("modulation", "channel spacing"),
}
_DEFAULT_DOMAIN_WORD = "ran"  # a question that names no domain means RAN, so "ran" missing from it is no penalty
_MIN_SCORE = 2.0  # below this the best report is a guess, not a match


def _words(text: str) -> list[str]:
    words = []
    for w in re.split(r"[^a-z0-9]+", text.lower()):
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        words.append(_ALIASES.get(w, w))
    return [w for w in words if w not in _GENERIC]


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
            df: dict[str, int] = {}
            for k in keys.values():
                for key in k:
                    df[key] = df.get(key, 0) + 1
            n = len(catalog)
            # A phrase counts as that many rare words.
            self._index = (name_words, keys, {key: math.log(n / c) * len(key.split()) for key, c in df.items()})
        return self._index

    def select_report(self, query: str) -> ReportSelectionResult:
        """Deterministically match user query to verified report in catalog."""
        catalog = self._get_catalog()
        if not catalog:
            return ReportSelectionResult(status="NO_MATCH", explanation="Report catalog is empty or unavailable.")

        q = query.lower()
        # Link degradation over time and capacity span two reports: ask which one.
        if "degradation" in q and ("microwave" in q or "mw" in q):
            candidates = [c for c in ("MW_CAPACITY_HOP", "MW_TRANSMISSION_LINK_INVENTORY") if c in catalog]
            return ReportSelectionResult(
                status="AMBIGUOUS", candidate_ids=candidates,
                explanation=f"The question fits several reports: {candidates}.",
            )

        name_words, keys, weight = self._get_index()
        q_words = _words(query)
        q_text = f" {' '.join(q_words)} "
        q_set = set(q_words)

        ranked: list[tuple[float, int, bool, str]] = []
        for rep_id, rep_keys in keys.items():
            matched = {k for k in rep_keys if (f" {k} " in q_text if " " in k else k in q_set)}
            score = sum(weight[k] for k in matched)
            if score <= 0:
                continue
            missing = len(name_words[rep_id] - matched - {_DEFAULT_DOMAIN_WORD})  # name words the user did not say
            not_inventory = "inventory" not in catalog[rep_id].get("name", "").lower()  # on a tie, the plain inventory wins
            ranked.append((score, missing, not_inventory, rep_id))

        if not ranked:
            return ReportSelectionResult(status="NO_MATCH", explanation="No report in catalog matches the query.")

        ranked.sort(key=lambda r: (-r[0], r[1], r[2]))
        top_score, top_missing, top_not_inventory, top_id = ranked[0]
        if top_score < _MIN_SCORE:
            return ReportSelectionResult(
                status="NO_MATCH", candidate_ids=[r[3] for r in ranked[:3]],
                explanation="Query has insufficient match confidence against catalog reports.",
            )

        tied = [r[3] for r in ranked if math.isclose(r[0], top_score) and r[1:3] == (top_missing, top_not_inventory)]
        if len(tied) > 1:
            return ReportSelectionResult(
                status="AMBIGUOUS", candidate_ids=tied,
                explanation=f"The question fits several reports equally: {tied}.",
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
