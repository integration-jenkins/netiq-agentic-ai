"""How many reports, and which, a part of NETIQ's menu has: "how many reports are in Validation of RAN in the Network Health
Scorecard". The menu itself is configs/report_menu.yaml."""
import re
from functools import lru_cache

import yaml

from app.orchestrator.aggregation import _and
from src.settings.env import PROJECT_ROOT

_MODULES = {"Network Health Scorecard": r"(?:network\s+)?health\s+score\s*cards?|score\s*cards?",
            "Network Truth Repository": r"(?:network\s+)?truth\s+repositor(?:y|ies)",
            "AI Insights Engine": r"(?:ai\s+)?insights?\s+engine", "Decommission Ledger": r"(?:decommission(?:ed)?\s+)?ledger"}
# The second level, by the first word of its name; "suite", "log" ... name it without its module
_SECTIONS = {"RAN": r"ran|radio", "T": r"transport|transmission|txn|tnx|mw|microwave", "FTTH": r"ftth", "Wireline": r"wireline"}
_SECTION_WORDS = r"audit\s+suites?|suites?|repositor(?:y|ies)|decommission\s+logs?|inference\s+intelligence"
_FAMILIES = {"Configuration Validator": r"(?:configuration\s+)?validat(?:ion|or)s?", "Mapping Compliance Audit": r"mapping(?:\s+compliance)?(?:\s+audit)?",
             "Duplicate Detector": r"duplicates?(?:\s+detectors?)?"}
_ASKS = re.compile(r"\b(?:how\s+many|number\s+of|count|total|kitn[aei]|which|what|list|names?|kaun\w*|konsi|konse)\b", re.I)
_THINGS = re.compile(r"\b(?:reports?|audits?|validators?|checks)\b", re.I)
# With these gone and nothing left over, the question asks about the menu; anything else ("nodes", "yesterday") is about records
_FILLER = re.compile(
    r"\b(?:how|many|number|count|total|kitn[aei]|which|what|list|names?|kaun\w*|konsi|konse|reports?|audits?|validators?|checks|is|are|was|there|present|"
    r"available|exists?|shown|comes?|coming|falls?|belongs?|do|does|we|you|have|has|give|show|tell|me|us|please|all|the|a|of|in|on|at|under|inside|for|from|and|to|its?|this|"
    r"tabs?|famil(?:y|ies)|sections?|modules?|menus?|pages?|parts?|categor(?:y|ies)|netiq|hain?|h|me|mein|ki|ke|ka|kya|batao|dikhao|sab|sabhi)\b|[^\w]+", re.I)


@lru_cache(maxsize=1)
def _reports() -> tuple[tuple[str, str, str, str], ...]:
    """(module, section, family or "", report) for every report of the menu."""
    menu = yaml.safe_load((PROJECT_ROOT / "configs" / "report_menu.yaml").read_text(encoding="utf-8"))
    return tuple((module, section, family, name) for module, sections in menu.items() for section, inside in sections.items()
                 for family, names in (inside.items() if isinstance(inside, dict) else [("", inside)]) for name in names)


def asked(question: str) -> str | None:
    """The answer to a question about the menu's reports, or None: another question."""
    if not (_ASKS.search(question) and _THINGS.search(question)):
        return None
    left, named = question, []
    for names in (_MODULES, _SECTIONS, _FAMILIES):
        after = _SECTION_WORDS if names is _SECTIONS else None
        found = {n for n, words in names.items() if re.search(rf"\b(?:{words})\b", left, re.I)}
        for n in found:
            left = re.sub(rf"\b(?:{names[n]})\b", " ", left, flags=re.I)
        if after:
            suffix = re.search(rf"\b(?:{after})\b", left, re.I)
            left = re.sub(rf"\b(?:{after})\b", " ", left, flags=re.I)
        named.append(found)
    modules, sections, families = named
    whole = re.search(r"\bnetiq\b", question, re.I)
    if _FILLER.sub("", left) or not (modules or sections and suffix or whole):
        return None
    found = [r for r in _reports() if (not modules or r[0] in modules) and (not sections or any(r[1].startswith(s) for s in sections))
             and (not suffix or modules or re.search(rf"\b(?:{suffix[0]})\b", r[1], re.I))]
    found = [r for r in found if r[2] in families] or found  # the Transport Audit Suite has no families
    modules = list(dict.fromkeys(r[0] for r in found))
    if len(modules) != 1:
        counts = ", ".join(f"{m} {sum(r[0] == m for r in found)}" for m in modules)
        return (f"NETIQ's menu has {len(found)} reports: {counts}. To see their names, ask for example 'which reports are in the "
                f"{modules[0]}'.") if found else None
    groups: dict[str, list[str]] = {}
    for _, section, family, name in found:
        groups.setdefault(f"{section} → {family}" if family else section, []).append(name)
    if len(groups) == 1:
        group, names = next(iter(groups.items()))
        return f"The {modules[0]} has {len(names)} reports under {group}: {_and(names, most=99)}."
    return f"The {modules[0]} has {len(found)} reports: " + "; ".join(f"{g} {len(n)} ({', '.join(n)})" for g, n in groups.items()) + "."
