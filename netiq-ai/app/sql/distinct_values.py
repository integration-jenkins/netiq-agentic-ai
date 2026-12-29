"""Which circles, vendors or node types have data: "how many circle data are present", "list all vendors" (29 Dec).

NETIQ's node tables answer it: one row per value, with its nodes. The chat asks `asks` whether a question is only that,
the SQL planner asks `column` what to count: "how many vendors" is not the number of nodes.
"""
from __future__ import annotations

import re

NOUNS = {"CIRCLE": "circle", "VENDOR": "vendor", "NODE_TYPE": "node type"}
_ONE = {"CIRCLE": r"circle", "VENDOR": r"(?:vendor|manufacturer|oem)", "NODE_TYPE": r"node\s*type"}
_FILLER = r"\s+(?:(?:me|all|the|of|are|different|distinct|unique)\s+)*"
_COUNTED = rf"\b(?:how\s+many|number\s+of|no\.?\s+of|counts?|total|kitn[aei]|distinct|different|unique){_FILLER}"
_LISTED = rf"\b(?:which|what|list|names?|show|give|tell){_FILLER}"
_OTHER_NOUN = r"(?!\s*-?\s*wise\b|\s+(?:nodes?|cells?|sites?|links?|ids?)\b)"  # "how many vendor nodes" counts nodes
_PHRASES = {column: re.compile(rf"{_COUNTED}{one}s?\b{_OTHER_NOUN}|{_LISTED}{one}s\b{_OTHER_NOUN}|\b{one}s?\s+(?:names?|list)\b", re.I)
            for column, one in _ONE.items()}
# A question of only these words asks nothing else. ponytail: a new word costs the longer way round, never a wrong answer
_PLAIN = frozenset("""how many number no of count counts total kitne kitna kitni which what whats are is the a all list name names show
me give tell different distinct unique do does we have has there present available exist exists existing deployed in for and on
and netiq network database db data system ran mw microwave ubr node nodes current currently now please hai hain ka ki ke ko mein kya batao
dikhao circle circles vendor vendors manufacturer manufacturers oem oems type types""".split())
_DATA = re.compile(r"\b(?:data|database|db|nodes?|records?)\b", re.I)
_WHOLE_NETIQ = re.compile(rf"{_DATA.pattern}|\b(?:netiq|network|ran|mw|microwave|ubr)\b", re.I)
_TYPES = (("MW", re.compile(r"\b(?:mw|microwave)\b", re.I)), ("UBR", re.compile(r"\bubr\b", re.I)), ("RAN", re.compile(r"\bran\b", re.I)))


def column(question: str) -> str | None:
    """The column whose different values are asked for, or None: "how many nodes in Bihar" counts records."""
    return next((c for c, phrase in _PHRASES.items() if phrase.search(question)), None)


def without(question: str) -> str:
    """The question without "how many vendors": what is left may be a condition."""
    found = column(question)
    return _PHRASES[found].sub(" ", question) if found else question


def _said(question: str) -> list[str]:
    return [name for name, words in _TYPES if words.search(question)]


def asks(question: str, circles: list[str], after_a_report: bool) -> str | None:
    """The column, when the question asks nothing else (it comes without the names of its `circles`)."""
    found = column(question)
    if not found or set(re.findall(r"[^\W\d_]+|\d\w*", question.lower())) - _PLAIN:
        return None
    if len(_said(question)) > 1:  # "in RAN and MW": two answers, which the reports' own steps ask about or give
        return None
    if found == "CIRCLE" and (circles or not _DATA.search(question)):  # "how many circles are there": all 23 NETIQ has
        return None
    return found if circles or not after_a_report or _WHOLE_NETIQ.search(question) else None  # else: that report's vendors


def say(found: str, names: list[str], question: str, where: str) -> str:
    """"Data is present for 3 vendors in Bihar: Nokia, Samsung and ZTE." Only the names, as the user wants it (29 Dec): no
    numbers of records, and not the table or report they were read from."""
    data = " ".join([*_said(question), "data"])
    noun = NOUNS[found] + ("s" if len(names) > 1 else "")
    if not names:
        return f"I found no {noun} in the {data}{where}."
    listed = " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
    return f"{data[0].upper()}{data[1:]} is present for {len(names)} {noun}{where}: {listed}."


def for_reports(found: str, question: str) -> str:
    """The same question in the words the count of a NETIQ report reads, for when the database can't be read."""
    data = f"{(_said(question) or ['RAN'])[0]} nodes"  # always named: else the chat's last report is counted
    return f"which circles have {data}" if found == "CIRCLE" else f"how many different {NOUNS[found]}s are in {data}"
