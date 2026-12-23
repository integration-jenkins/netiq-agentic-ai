"""Turns chat typing (slang, short forms, typos, jumbled letters) into plain words before routing.

Word lists live in configs/slang.yaml. IDs, numbers, circle codes, acronyms and quoted text are left alone.
Spelling correction needs pyspellchecker (to know which words are already real); without it only
the slang list applies.
"""

from __future__ import annotations

import logging
import re
from functools import lru_cache

import yaml

from src.session.identity import _ALIASES
from src.settings.env import PROJECT_ROOT
from src.settings.loader import load_report_catalog

log = logging.getLogger(__name__)

_QUOTED = re.compile(r"(\"[^\"]*\"|(?<!\w)'[^']*'(?!\w)|`[^`]*`)")
# A whole word: not part of an ID, file name, address or number (BH-BHI04, 42326_DL, site.xlsx, b/w).
_WORD = re.compile(r"(?<![\w@/\\.\-'])[A-Za-z0-9]+(?![\w@/\\\-']|\.\w)")


@lru_cache(maxsize=1)
def _lists() -> tuple[dict[str, str], frozenset[str], frozenset[str]]:
    data = yaml.safe_load((PROJECT_ROOT / "configs" / "slang.yaml").read_text(encoding="utf-8"))
    slang = {str(k).lower(): str(v) for k, v in data["slang"].items()}
    # Every word of a report name is a word typos are fixed to: "enoeb" -> "enodeb", "nomenclatre" -> "nomenclature"
    names = " ".join(str(r.get("name", "")) for r in load_report_catalog().get("reports", []))
    vocabulary = frozenset(data["vocabulary"]) | {w for w in re.findall(r"[a-z]+", names.lower()) if len(w) >= 4}
    known = set(data["never_change"]) | vocabulary
    known.update(w for name in _ALIASES for w in name.lower().split())
    for path in (PROJECT_ROOT / "knowledge_base").rglob("*.md"):  # words our own documents use
        known.update(re.findall(r"[a-z]+", path.read_text(encoding="utf-8", errors="ignore").lower()))
    return slang, vocabulary, frozenset(known)


@lru_cache(maxsize=1)
def _english():
    try:
        from spellchecker import SpellChecker
    except ImportError:
        log.warning("pyspellchecker is not installed: spelling correction is off")
        return None
    return SpellChecker()


def _distance(a: str, b: str) -> int:
    """Edits between two words; swapping two neighbouring letters counts as one."""
    rows = [list(range(len(b) + 1))]
    for i, ca in enumerate(a, 1):
        row = [i]
        for j, cb in enumerate(b, 1):
            cost = min(rows[i - 1][j] + 1, row[j - 1] + 1, rows[i - 1][j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cost = min(cost, rows[i - 2][j - 2] + 1)
            row.append(cost)
        rows.append(row)
    return rows[-1][-1]


def _correct(word: str) -> str | None:
    """The one vocabulary word a misspelt or jumbled word stands for, or None when unsure."""
    _, vocabulary, known = _lists()
    english = _english()
    if len(word) < 4 or not word.isalpha() or english is None or word in known or word in english:
        return None
    jumbled = [v for v in vocabulary if sorted(v) == sorted(word)]
    first_kept = [v for v in jumbled if v[0] == word[0]]
    if len(first_kept) == 1:
        return first_kept[0]
    if len(word) >= 5 and len(jumbled) == 1:
        return jumbled[0]
    limit = 2 if len(word) >= 8 else 1
    scored = sorted((_distance(word, v), v) for v in vocabulary
                    if v[0] == word[0] and abs(len(v) - len(word)) <= limit)
    if not scored or scored[0][0] > limit or (len(scored) > 1 and scored[1][0] == scored[0][0]):
        return None  # nothing close, or two equally close words: do not guess
    return scored[0][1]


def close_words(word: str) -> list[str]:
    """Report words an unknown word may stand for when it is too far off to fix by itself ("enob": "enodeb")."""
    _, vocabulary, known = _lists()
    english = _english()
    word = word.lower()
    if len(word) < 4 or not word.isalpha() or english is None or word in known or word in english:
        return []
    scored = sorted((_distance(word, v), v) for v in vocabulary if v[0] == word[0] and abs(len(v) - len(word)) <= 2)
    return [v for d, v in scored if d <= 2][:3]


def _word(match: re.Match, shouting: bool) -> str:
    original = match.group(0)
    if original.isupper() and len(original) <= 4 and not shouting:
        return original  # an acronym or circle code: MW, HW, DL
    slang = _lists()[0]
    word = original.lower()
    # "plzzz" -> "plz", "celll" -> "cell"
    forms = [word]
    if re.search(r"([a-z])\1\1", word):
        forms += [re.sub(r"([a-z])\1{2,}", r"\1", word), re.sub(r"([a-z])\1{2,}", r"\1\1", word)]
    for form in forms:
        if form in slang:
            return slang[form]
    for form in forms[1:]:
        if form in _lists()[1]:
            return form
    return _correct(word) or original


# "after applying the Created Date = 20 Oct 2026 filter", the words of NETIQ's filter box: "where Created Date is 20 Oct 2026"
_APPLYING = re.compile(r"\b(?:after|by|on|when|with)\s+(?:applying|filtering|selecting|setting)(?:\s+(?:by|on|for))?(?:\s+(?:the|a))?"
                       r"(?:\s+filters?(?:\s+(?:of|on|as|for|by))?)?\s+(?:the\s+)?", re.IGNORECASE)
_DATE_EQUALS = re.compile(r"(\bdate)(?:\s*(?:={1,2}|:)\s*|\s+equals?(?:\s+to)?\s+)(?=\d|[a-z]{3,9}\s+\d)", re.IGNORECASE)
_FILTER_AFTER = re.compile(r"((?:=|\bis|\bwhere\b.*|\bdate)\s+\S.*?\b20\d\d)\s+filters?\b(?:\s+applied)?", re.IGNORECASE)


def _filter_words(text: str) -> str:
    return _FILTER_AFTER.sub(r"\1", _DATE_EQUALS.sub(r"\1 is ", _APPLYING.sub("where ", text)))


def normalize_query(text: str) -> str:
    """The question in plain words. Returns the text unchanged when there is nothing to fix."""
    text = _filter_words((text or "").strip())
    slang = _lists()[0]
    shouting = text.isupper()
    parts = _QUOTED.split(text)
    for i in range(0, len(parts), 2):  # odd parts are quoted text
        for phrase in (k for k in slang if " " in k):
            pattern = rf"(?<![\w-]){r'\s+'.join(map(re.escape, phrase.split()))}(?![\w-])"
            parts[i] = re.sub(pattern, slang[phrase], parts[i], flags=re.IGNORECASE)
        parts[i] = _WORD.sub(lambda m: _word(m, shouting), parts[i])
    result = "".join(parts)
    if result == text:
        return text
    result = re.sub(r"[ \t]{2,}", " ", result)  # gaps left by removed filler words
    result = re.sub(r" +([,.?!])", r"\1", result).strip(" ,")
    return result if re.search(r"\w", result) else text
