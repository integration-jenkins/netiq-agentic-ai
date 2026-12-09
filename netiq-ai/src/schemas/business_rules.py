"""NETIQ business rules schema (`configs/business_rules.yaml`).

Each rule says what a business word in a user's question means, how NETIQ counts it,
which NETIQ report holds it, and what the AI does while a gap is open.
`BusinessRules.find(question)` returns the rules whose match words appear in a question.
"""

import re
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

FetchStatus = Literal["available", "partly", "api_not_allowed", "no_netiq_api", "no_data_in_netiq"]
GapType = Literal[
    "conflict_with_netiq_team", "conflict_inside_netiq", "two_meanings", "question_not_clear",
    "agent_cannot_fetch_yet", "missing_in_netiq", "data_quality", "login_access_limit",
]
WhoCanClose = Literal["our_team", "netiq_team", "our_team_and_netiq_team", "no_fix_needed", "cannot_be_closed"]


def _normalise(text: str) -> str:
    """Lower case; anything but letters, digits, '+' and '%' becomes a space (AI-inferred = ai inferred)."""
    return " ".join(re.sub(r"[^a-z0-9+%]+", " ", text.lower()).split())


@lru_cache(maxsize=None)
def _pattern(match_words: tuple[str, ...]) -> re.Pattern[str]:
    """One regex for a rule: any match word as whole words, each word may take a plural s / es."""
    phrases = (r"\s".join(re.escape(w) + "(?:s|es)?" for w in _normalise(p).split()) for p in match_words)
    return re.compile(r"(?<![a-z0-9+])(?:" + "|".join(phrases) + r")(?![a-z0-9+])")


class BusinessRule(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9_]+$")
    word: str = Field(min_length=1)
    match_words: tuple[str, ...] = Field(min_length=1)
    also_use: tuple[str, ...] = ()  # rule ids the answer also needs (from the NETIQ team's expected answers)
    area: str = Field(min_length=1)
    priority: Literal["high", "medium"]
    meaning: str = Field(min_length=1)
    counting_rule: str = Field(min_length=1)
    netiq_report: str = Field(min_length=1)
    fetch_status: FetchStatus
    based_on: str = Field(min_length=1)
    gap: str | None = None
    gap_types: tuple[GapType, ...] = ()
    ai_does_for_now: str | None = None
    who_can_close: WhoCanClose | None = None
    questions: tuple[str, ...] = ()
    examples: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _check(self) -> "BusinessRule":
        if any(not _normalise(w) for w in self.match_words):
            raise ValueError(f"{self.id}: empty match word")
        parts = [bool(self.gap), bool(self.gap_types), bool(self.ai_does_for_now), self.who_can_close is not None]
        if any(parts) and not all(parts):
            raise ValueError(f"{self.id}: gap, gap_types, ai_does_for_now and who_can_close go together")
        if self.fetch_status != "available" and not self.ai_does_for_now:
            raise ValueError(f"{self.id}: fetch_status {self.fetch_status} needs ai_does_for_now")
        if self.fetch_status == "api_not_allowed" and "agent_cannot_fetch_yet" not in self.gap_types:
            raise ValueError(f"{self.id}: api_not_allowed needs gap type agent_cannot_fetch_yet")
        return self

    def matches(self, question: str) -> bool:
        return bool(_pattern(self.match_words).search(_normalise(question)))


class BusinessRules(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    business_rules: tuple[BusinessRule, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self) -> "BusinessRules":
        for field in ("id", "word"):
            values = [getattr(r, field) for r in self.business_rules]
            dupes = sorted({v for v in values if values.count(v) > 1})
            if dupes:
                raise ValueError(f"duplicate rule {field}: {dupes}")
        ids = {r.id for r in self.business_rules}
        for r in self.business_rules:
            bad = [i for i in r.also_use if i not in ids or i == r.id]
            if bad:
                raise ValueError(f"{r.id}: also_use names unknown or own rule ids: {bad}")
        return self

    def find(self, question: str) -> list[BusinessRule]:
        """Rules whose match words appear in the question, plus their also_use rules, in file order."""
        found = {r.id for r in self.business_rules if r.matches(question)}
        found |= {i for r in self.business_rules if r.id in found for i in r.also_use}
        return [r for r in self.business_rules if r.id in found]
