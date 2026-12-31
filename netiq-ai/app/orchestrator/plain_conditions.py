"""A condition asked in plain words, put in the words of NETIQ's own lists before anything else reads the question.

"MW nodes that don't have any link", "nodes not present in the link report", "nodes jinka link nahi hai" all ask for NETIQ's
"Nodes With No Link". The lists of something missing are read from the report names in the catalog, so a new "X Missing Y"
report is understood without a new rule. Other words for a thing (coordinates: gps) are in configs/slang.yaml, `same_thing`.
A question that asks for none of NETIQ's lists stays as typed.
"""
import re
from functools import lru_cache

import yaml

from app.llms.report_selector import default_report_selector
from app.orchestrator.aggregation import VENDORS, _and
from app.sql import both_types
from src.settings.env import PROJECT_ROOT
from src.settings.loader import load_report_catalog

_I = re.IGNORECASE
_NOT = r"(?:(?:do|does|did|is|are|was|were|has|have|had|can|could)\s*(?:not|n['’]?t)|not|never)"
_HAS = (r"(?:have|has|having|had|got|get|contain(?:s|ing)?|carry(?:ing)?|show|hold|include|present|part|available|listed|found|mapped|"
        r"connected|linked|attached|associated|configured|assigned|there|in|to|with|on|under|from|of|by)")
# Before the thing: "don't have any", "not present in the", "without", "with zero"
_BEFORE = (rf"(?<![\w+./-])(?:{_NOT}\s+(?:{_HAS}\s+)+|(?:have|has|had)n['’]?t\s+|(?:no|zero|0|without|w/o|lack(?:s|ing)?|missing(?:\s+(?:from|in))?|"
           r"absent\s+(?:from|in)|bina|blank|empty|null)\s+)")
_FILL = (r"(?:(?:an?|any|the|their|its|single|even|one|of|koi|bhi|ek|valid|proper|mw|microwave|ubr|txn|tnx|transmission|ran|[2-5]g|"
         r"mapped|attached|assigned|linked|running)\s+)*")
# After it: "is missing", "is not available", "nahi hai"
_AFTER = (r"(?:\s+(?:values?|ids?|field|column|data))?\s+(?:(?:is|are|was|were)\s+)?(?:(?:not|(?:is|are)n['’]?t)\s+(?:there|present|available|"
          r"defined|configured|set|filled(?:\s+in)?|found|given|assigned|known|mapped|attached)|missing|absent|blank|empty|null|nil|"
          r"unavailable|nahi+n?|nhi|gayab|zero|0|ke\s+bina)\b")
_TAIL = re.compile(r"(?:\s+(?:reports?|inventory|list|values?|ids?|data|info(?:rmation)?|details?)\b)?(?:\s+(?:hai|hain|ho|h)\b)*"
                   r"(?:\s+(?:attached|mapped|configured|assigned|connected|running|at\s+all)\b)?(?:\s+(?:to|with|in|on|for)\s+(?:them|it|those)\b)?", _I)
_LEAD = re.compile(r"(?:\b(?:that|which|who|whose|where|jo|jin\w+|jis\w+|have|has|having|had|with|are|is|were|was|there|on|in|and|but|ones?|still)\s+)+$", _I)
_ALREADY_NOT = re.compile(rf"\b{_NOT}\s+$", _I)  # "cells that are not missing TAC"
_MISSING_LIST = re.compile(r"(.+?) (?:missing|with no) (.+)|(missing) (.+ info)")

_SIDE = r"(?:(?:ran|mw|microwave|ubr|txn|tnx|transmission|[2-5]g)\s+)"
_ITEM = r"(?:nodes?(?:\s+(?:ids?|names?))?|cells?(?:\s+(?:ids?|names?))?|links?|hops?|sites?|ips?(?:\s+address(?:es)?)?|equipments?|hardware|boards?|modules?)"
_KINDS = {"duplicate": r"duplicat(?:e[ds]?|ing)|repeat(?:ed|ing)|(?:not|non)[\s-]*unique", "orphan": r"orphan(?:ed|s)?", "ghost": r"ghosts?",
          "standalone": r"stand[\s-]*alone", "degraded": r"degraded", "non uniform": r"(?:non|not)[\s-]*uniform"}
_KIND = "|".join(_KINDS.values())
_KIND_AFTER = re.compile(rf"\b(?P<side>{_SIDE}*)(?P<item>{_ITEM})(?P<where>(?:\s+(?:in|of|for|from)\s+\w+(?:\s+pradesh)?)?)\s+"
                         rf"(?:(?:that|which|jo|are|is|were|was|being|have|has|been|got|get|marked|found|as)\s+)+(?P<kind>{_KIND})\b(?:\s+{_ITEM})?", _I)
_KIND_BEFORE = re.compile(rf"\b(?P<kind>{_KIND})\s+(?P<side>{_SIDE}+)(?P<item>(?:nodes?|cells?|links?))\b", _I)  # "duplicate RAN nodes"
_REPEATED = re.compile(rf"\brepeat(?:ed|ing)\s+(?={_SIDE}*{_ITEM}\b)", _I)
_MANY = r"(?:more\s+than\s+(?:one|1)|multiple|several|two|2|different|another|ek\s+se\s+(?:zyada|jyada))"
_TWICE = re.compile(r"\s*\b(?:twice|thrice|(?:two|three|multiple|several|2|3|do|teen)\s+(?:times|baar)|more\s+than\s+(?:once|one\s+time)|baar\s+baar)\b"
                    rf"|(?:\s*\b(?:used|shared|assigned|configured|present|found))?\s+(?:by|on|in|at|across|to|with)\s+{_MANY}\s+(?:nodes?|sites?|cells?|devices?)\b", _I)
_SAME = re.compile(r"\b(?:the\s+)?same\s+", _I)
_REPEATS_CLAUSE = re.compile(r"\s+(?:(?:that|which|jo)\s+)?(?:(?:are|is|have|has|being|get|got|coming|comes?|appear(?:s|ing)?|listed|present|shown)\s+)*"
                             r"(?:(?:node|cell)\s+(?:ids?|names?))?\s*$", _I)

_LINKS = re.compile(rf"\b{_SIDE}*(?P<item>hops?|links?)\b", _I)
_DIFFER = (r"(?:(?:(?:is|are|do|does|did)\s*)?(?:not|n['’]?t)\s+(?:the\s+)?(?:same|match(?:ing|ed)?|equal|identical)|different|differs?|"
           r"mismatch(?:ed|ing)?|unequal|match\s+(?:nahi+n?|nhi)(?:\s+(?:kar|ho)\w*)?|alag)")
_PLAN = re.compile(rf"\b(?:(?:whose|where|with|the|their)\s+)*(?:config\w*\s+)?(?:(?:is|are)\s+)?(?:{_DIFFER}|not\s+as\s+per|deviat\w+)\s+"
                   r"(?:(?:from|with|to|than|as|the)\s+)*plan(?:ned|s)?\b", _I)
_SETTINGS = {"frequency": r"freq(?:uency|uencies)?", "hop type": r"hop\s+types?",
             "channel bandwidth": r"(?:channel\s+)?(?:bandwidths?|bw)|channel\s+(?:spacing|width)"}
_WEAK = re.compile(r"\b(?:(?:whose|where|having|with|that|have|has|the)\s+)*(?:(?:weak|low|poor|bad|kharab)\s+(?:(?:received|receive|rx)\s+)?(?:signals?|rsl)(?:\s+(?:strength|level))?"
                   r"|(?:signals?|rsl)(?:\s+(?:strength|level))?\s+(?:is|are|hai)?\s*(?:very\s+|too\s+)?(?:weak|low|poor|bad|kharab))\b", _I)
_WEAK_LINK = re.compile(rf"\b(?:weak|poor|bad|kharab)\s+({_SIDE}*)(?:links?|hops?)\b", _I)
_TXN = r"(?:(?:mw|microwave|ubr|txn|tnx|transmission)(?:\s*(?:/|or|and|,)\s*(?:mw|ubr))*)"
_UNLINKED = re.compile(rf"\b(?:un-?linked|un-?connected|dis-?connected|isolated)\s+(?P<side>{_SIDE}*)nodes?\b", _I)
# "Lacking PCI", "that don't have a PCI": the column conditions read "without PCI"
_DONT_HAVE = re.compile(rf"(\b{_ITEM}\b[^?.]*?)\s+(?:(?:that|which|who|jo)\s+)?(?:(?:do|does|did)\s*(?:not|n['’]?t)\s+(?:have|has|contain|carry|show)|"
                        r"(?:have|has)n['’]?t(?:\s+got)?|not\s+having|lack(?:s|ing)?)\s+(?:(?:an?|any|the|their|its)\s+)*", _I)
# A meaning, the AI's own lists and the stitching report's conditions are read by the steps after this
_NOT_HERE = re.compile(r"^\s*(?:why|when|explain|define|what\s+(?:is|are|does)\s+(?:an?|the\s+meaning)|how\s+(?:is|are|does|do)\b)\b"
                       r"|\b(?:ai|imput\w*|predict\w*|suggest\w*|infer\w*|stit?ch\w*)\b", _I)
# What NETIQ keeps records of: "sites without boards" is no list of its own
_RECORDS = r"(?:sites?|nodes?|cells?|links?|hops?|boards?|cabinets?|transceivers?|sfps?|ports?|vlans?|ips?|gateways?)(?!\s+(?:ids?|names?|types?)\b)"
# "4G cells without PCI" when no report has the column. A vendor ("nodes without Nokia") is a condition of its own
_WITHOUT = re.compile(r"\bwithout\s+(?:(?:an?|any|the)\s+)?(?P<thing>(?!(?:\w+ing|filters?|conditions?|limits?|circles?|vendors?|changes?|"
                      rf"{'|'.join(VENDORS)})\b)[a-z][\w-]*)(?=\s*(?:$|[?.!,]|\b(?:in|of|for)\b))", _I)


@lru_cache(maxsize=1)
def ready_lists() -> dict[str, tuple[str, str]]:
    """NETIQ's lists of something missing, by their own names: NH_CELLS_MISSING_TAC is ("cells", "tac")."""
    found = {}
    for r in load_report_catalog().get("reports", []):
        m = r.get("phrase_only") and _MISSING_LIST.fullmatch(str(r.get("name", "")).split(" - ", 1)[-1].lower())
        if m:
            found[r["id"]] = (m[1], m[2]) if m[1] else ("nodes", m[4])  # "Missing Hardware Info" is a list of nodes
    return found


@lru_cache(maxsize=None)
def _said(thing: str) -> str:
    """The thing in any of its words: gps, coordinates, lat long."""
    same = yaml.safe_load((PROJECT_ROOT / "configs" / "slang.yaml").read_text(encoding="utf-8")).get("same_thing") or {}
    one = thing[:-1] if thing.endswith("s") and thing != "gps" else thing
    words = sorted({one, *same.get(one, [])}, key=len, reverse=True)
    return "|".join(r"[\s/-]*".join(map(re.escape, re.split(r"[\s/-]+", w))) + r"(?:e?s)?" for w in words)


def _absent(thing: str, question: str) -> re.Match | None:
    """Where the question says this thing (a pattern) is missing."""
    for words in (rf"{_BEFORE}{_FILL}(?P<thing>{thing})\b", rf"\b(?P<thing>{thing})\b{_AFTER}(?!\s+{_FILL}(?:tac|lac|earfcn)\b)"):
        for m in re.finditer(words, question, _I):
            if not _ALREADY_NOT.search(question[:m.start()]):
                return m
    return None


def _asked_for(what: str, question: str, gone: re.Match) -> re.Match | None:
    """The records asked for (a pattern): before the words that say what is missing, or right after them ("empty TAC cells")."""
    for m in re.finditer(rf"\b(?:{what})\b", question, _I):
        if m.end() <= gone.start() and not (gone["thing"].lower().startswith("name") and gone.start("thing") - m.end() == 1) \
                or m.start() - gone.end() == 1:  # "node name": a column
            return m
    return None


def _put(question: str, asked: re.Match, name: str, gone: tuple[int, int]) -> str:
    """The question with the report's name in place of the records asked for, and without the words of the condition."""
    start, end = gone
    end += _TAIL.match(question, end).end() - end
    lead = _LEAD.search(question[:start])
    start = max(lead.start(), asked.end()) if lead and asked.end() <= start else start
    cut = sorted([(start, end, " "), (*asked.span(), name)], reverse=True)
    for a, b, text in cut:
        question = question[:a] + text + question[b:]
    return re.sub(r"\s+([?.!,])", r"\1", " ".join(question.split()))


def _missing(question: str) -> str | None:
    unlinked = _UNLINKED.search(question)
    if unlinked:
        return question[:unlinked.start()] + (unlinked["side"] or "") + "nodes with no link" + question[unlinked.end():]
    names = {r["id"]: str(r["name"]).split(" - ", 1)[-1].lower() for r in load_report_catalog().get("reports", [])}
    for report, (what, thing) in sorted(ready_lists().items(), key=lambda x: (-len(x[1][0].split()), -len(x[1][1]))):
        gone = _absent(_said(thing), question)
        asked = gone and _asked_for(_said(what), question, gone)
        if asked:
            name = names[report] if names[report].startswith(what) else f"{what} {names[report]}"
            if thing == "gps" and re.search(rf"\b{_TXN}\s+(?:\w+\s+)?$", question[:asked.start()], _I):  # MW and UBR sites have their own list
                name = "txn sites without gps"
            return _put(question, asked, name, gone.span())
    for what, thing, name in ((rf"ran\s+sites?|sites?\s+(?:present\s+)?in\s+ran", rf"{_TXN}(?!\s+(?:links?|hops?))(?:\s+sites?)?", "standalone ran sites"),
                              (rf"{_TXN}\s+sites?|sites?\s+(?:present\s+)?in\s+{_TXN}", r"ran(?:\s+sites?)?", None)):
        gone = _absent(thing, question)
        asked = gone and _asked_for(what, question, gone)
        if asked:
            return _put(question, asked, name or f"standalone {re.search(_TXN, asked[0], _I)[0]} sites", gone.span())
    return None


def _of_kind(m: re.Match) -> str:
    """"ran duplicate nodes", the order of NETIQ's names; "orphan txn links" is a name of its own."""
    kind = next(k for k, words in _KINDS.items() if re.fullmatch(words, m["kind"], _I))
    order = (kind, m["side"].strip()) if re.match(r"links?$", m["item"], _I) and re.match(r"t[xn]n|tnx|transm", m["side"], _I) else (m["side"].strip(), kind)
    return " ".join(filter(None, (*order, m["item"])))


def _several_times(question: str) -> str | None:
    """"RAN nodes that have the same node id twice", "same ip used on more than one node": NETIQ's duplicates."""
    twice = _TWICE.search(question)
    item = twice and re.search(rf"\b(?P<side>{_SIDE}*)(?P<item>{_ITEM})\b", question[:twice.start()], _I)
    if not item or not (_SAME.search(question) or twice[0].split()[-1].lower() in ("twice", "thrice", "times", "time", "once", "baar")
                        or re.match(r"ips?\b", item["item"], _I)):
        return None
    before = _REPEATS_CLAUSE.sub("", _SAME.sub("", question[item.end():twice.start()]))
    return " ".join(f"{_SAME.sub('', question[:item.start()])}{item['side']}duplicate {item['item']}{before}{question[twice.end():]}".split())


def _two_sides(question: str) -> str | None:
    """"Hops where frequency is different at both ends", "different from the plan", "with weak signal": NETIQ's list for it."""
    if re.search(r"\bai\b", question, _I) or not (links := _LINKS.search(question)):
        return None
    if plan := _PLAN.search(question):
        return _put(question, links, f"planned vs configured {links['item']}", plan.span())
    if weak := _WEAK.search(question):
        return _put(question, links, links[0][:-len(links["item"])] + "degraded rsl links", weak.span())
    named = {n: m for n, words in _SETTINGS.items() if not re.search(r"\bplan", question, _I)
             and (m := re.search(rf"\b(?:{words})\b(?:\s+\w+){{0,2}}?\s*{_DIFFER}\b|\b{_DIFFER}\s+(?:{words})\b", question, _I))}
    said = [n for n, words in _SETTINGS.items() if re.search(rf"\b(?:{words})\b", question, _I)]
    if len(named) != 1 or len(said) != 1:
        return None
    (name, m), = named.items()
    links = next((x for x in _LINKS.finditer(question) if x.end() <= m.start() or x.start() >= m.end()), None)
    return links and _put(question, links, f"non-matched {name} hops", m.span())


def in_report_words(question: str) -> str:
    """The question with its condition in NETIQ's own words: "how many MW nodes with no link in Bihar"."""
    if _NOT_HERE.search(question) or default_report_selector.names_missing_list(question):
        return question
    if said := _missing(question) or _several_times(question) or _two_sides(question):
        return said
    said = _KIND_AFTER.sub(lambda m: m[0] if re.search(r"\b(?:where|whose|if)\s+(?:the\s+)?$", question[:m.start()], _I)  # said of other records
                           else _of_kind(m) + m["where"], question)
    said = _REPEATED.sub("duplicate ", said)
    said = _WEAK_LINK.sub(r"\1degraded rsl links", _KIND_BEFORE.sub(_of_kind, said))
    return _DONT_HAVE.sub(lambda m: m[0] if re.search(r"\b(?:i|we|you|they)$", m[1], _I) else f"{m[1]} without ", said)


def no_such_list(question: str) -> str | None:
    """"Sites that don't have boards", "nodes that have links": the plain answer that NETIQ has no such list, with the lists it
    does have. None when the question says nothing of the kind, or NETIQ has the list."""
    if _NOT_HERE.search(question):
        return None
    if both_types.asks(question):  # the SQL Agent can answer it, when it is on
        return "NETIQ has no ready list of the sites that have both MW and UBR, so I haven't shown any records. Ask for the MW sites or the UBR sites."
    names = {r["id"]: str(r["name"]) for r in load_report_catalog().get("reports", []) if r["id"] in ready_lists()}
    lists = {r: n.split(" - ", 1)[-1] for r, n in names.items()}
    report = default_report_selector.select_report(question).report_id
    others = report in ready_lists() and not re.search(rf"\b(?:{_said(ready_lists()[report][0].split()[-1])})\b", question, _I)  # "cells without vlan": it lists IPs
    if not others and default_report_selector.names_missing_list(question) or any(n.lower() in question.lower() for n in lists.values()):
        if names.get(report, "").startswith("MW / UBR") and re.search(r"\bran\b", question, _I) and not re.search(_TXN, question, _I):
            return f"NETIQ keeps '{lists[report]}' for MW and UBR only, so there is no such list for RAN. Ask for it with MW, UBR or Txn."
        return None
    for report, (what, thing) in ready_lists().items():
        has = re.search(rf"\b(?:have|has|having)\s+{_FILL}(?P<thing>{_said(thing)})(?=\s*(?:$|[?.!,]|\b(?:in|of|for)\b))", question, _I)
        if has and _asked_for(_said(what), question, has):
            return (f"NETIQ has no ready list of {what} that have {has['thing'].lower()}, so I haven't shown any records. It has the opposite "
                    f"list, '{lists[report]}': ask for that one, or for all {what}.")
    gone = _absent(_RECORDS, question) or _WITHOUT.search(question)
    asked = gone and _asked_for(r"sites?|nodes?|cells?|links?|hops?", question, gone)
    if not asked or asked.start() > gone.start() or asked[0].lower().rstrip("s") == gone["thing"].lower().rstrip("s"):
        return None
    what = asked[0].lower().rstrip("s") + "s"
    has = [f"'{n}'" for r, n in lists.items() if ready_lists()[r][0] == what]
    return (f"NETIQ has no ready list of {what} without {gone['thing']}, so I haven't shown any records: the full list would hold "
            f"every one of the {what}." + (f" For {what} it has {_and(has)}." if has else ""))
