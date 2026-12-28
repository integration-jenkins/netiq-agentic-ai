"""Deterministic NETIQ entity extraction and canonical entity normalization.

This module implements Phase 4 of WBS 3.3:
- Extracts explicit NETIQ entities from natural-language questions offline
  without Ollama, Java APIs, or Oracle access.
- Normalizes raw entity values (from free text or ``IntentExtractionDraft`` /
  ``DraftExtractedEntities``) into validated ``ExtractedEntities`` contracts.
- Reuses ``src.session.identity._ALIASES`` and ``CANONICAL_GEOGRAPHIC_CIRCLES``
  while isolating ambiguous (``UP``), unresolved (``JH``, ``ROTN``, ``ROB``),
  and domain pseudo-circle tokens (``FTTH``, ``WIRELINE``).
"""

from __future__ import annotations

from datetime import date, timedelta
import re
from typing import Iterable

from pydantic import BaseModel, ConfigDict, Field

from app.llms.report_selector import ReportSelector
from src.schemas.intent import (
    CANONICAL_GEOGRAPHIC_CIRCLES,
    DraftExtractedEntities,
    EntityFilter,
    EntityOrigin,
    EntityProvenance,
    ExtractedEntities,
    ExtractionSource,
    FilterOperator,
    IntentExtractionDraft,
    RequestedCircleScope,
    RequestedOperation,
    SortDirection,
    SubRequest,
    TechnologyConjunction,
    TimeRange,
    UnresolvedEntity,
)
from src.session.identity import _ALIASES as _IDENTITY_CIRCLE_ALIASES
from src.session.identity import _ALL_TOKENS as _IDENTITY_ALL_TOKENS


# ---------------------------------------------------------------------------
# Circle Normalization Tables (built on src.session.identity._ALIASES)
# ---------------------------------------------------------------------------

_AMBIGUOUS_CIRCLE_ALIASES: dict[str, list[str]] = {
    "UP": ["UE", "UW"],
    "U.P.": ["UE", "UW"],
    "U P": ["UE", "UW"],
    "UTTAR PRADESH": ["UE", "UW"],
}

_UNRESOLVED_NON_CANONICAL_CIRCLES: dict[str, str] = {
    "JH": "unverified_or_non_canonical_circle",
    "JHARKHAND": "unverified_or_non_canonical_circle",
    "ROTN": "sub_circle_excluded_from_general_mapping",
    "ROB": "sub_circle_excluded_from_general_mapping",
}

_DOMAIN_PSEUDO_CIRCLES: dict[str, str] = {
    "FTTH": "FTTH",
    "WIRELINE": "Wireline",
}

def _build_canonical_circle_alias_map() -> dict[str, str]:
    """Build normalized alias -> canonical 2-letter circle code map."""
    mapping: dict[str, str] = {code: code for code in CANONICAL_GEOGRAPHIC_CIRCLES}
    for alias, target in _IDENTITY_CIRCLE_ALIASES.items():
        upper_alias = alias.strip().upper()
        if upper_alias in _AMBIGUOUS_CIRCLE_ALIASES:
            continue
        if target in CANONICAL_GEOGRAPHIC_CIRCLES:
            mapping[upper_alias] = target

    # Additional punctuation/spacing variants for UP East / UP West
    mapping.update({
        "UP EAST": "UE",
        "UP-EAST": "UE",
        "UP_EAST": "UE",
        "UTTAR PRADESH - EAST": "UE",
        "UTTAR PRADESH-EAST": "UE",
        "UP WEST": "UW",
        "UP-WEST": "UW",
        "UP_WEST": "UW",
        "UTTAR PRADESH - WEST": "UW",
        "UTTAR PRADESH-WEST": "UW",
    })
    return mapping


CANONICAL_CIRCLE_ALIAS_MAP: dict[str, str] = _build_canonical_circle_alias_map()

_ALL_CIRCLE_SCOPE_PHRASES: tuple[str, ...] = (
    "ALL CIRCLES",
    # 23 Dec server: "cabinet report for All circle" kept the last circle; Hinglish sabhi / saare = all
    "ALL CIRCLE", "ALL THE CIRCLES", "ALL THE CIRCLE", "EVERY CIRCLE",
    "SABHI CIRCLES", "SABHI CIRCLE", "SAARE CIRCLES", "SAARE CIRCLE", "SARE CIRCLES", "SARE CIRCLE",
    "ALL_CIRCLES",
    "ALL-CIRCLES",
    "PAN INDIA",
    "PAN-INDIA",
    "PAN_INDIA",
    "ACROSS INDIA",
    "NATIONWIDE",
)

# Short 2-letter codes that frequently collide with common English words
_CONTEXT_SENSITIVE_SHORT_CODES = frozenset({"OR", "AS", "KA"})  # lowercase "ka" is Hinglish "of" ("bihar ka node")
_UP_PHRASAL_EXCLUSION_RE = re.compile(
    r"\b(?:up\s+and\s+running|follow\s+up|look\s+up|back\s+up|clean\s+up|set\s+up|bring\s+up|come\s+up)\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Domain, Technology, Node Type, Vendor & Network Element Vocabularies
# ---------------------------------------------------------------------------

_DOMAIN_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bmixed\s+mw\s*/\s*ubr\b|\bmw\s*/\s*ubr\b", re.IGNORECASE), "MW / UBR"),
    (re.compile(r"\bmicrowave\b|\bmw\b", re.IGNORECASE), "MW"),
    (re.compile(r"\bubr\b", re.IGNORECASE), "UBR"),
    (re.compile(r"\bftth\b|\bfiber\s+to\s+the\s+home\b", re.IGNORECASE), "FTTH"),
    (re.compile(r"\bwireline\b|\bfixed\s+line\b", re.IGNORECASE), "Wireline"),
    (re.compile(r"\bran\b|\bradio\s+access\b", re.IGNORECASE), "RAN"),
    (re.compile(r"\bstitching\b", re.IGNORECASE), "Stitching"),
]

_TECHNOLOGY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b2g\b", re.IGNORECASE), "2G"),
    (re.compile(r"\b3g\b", re.IGNORECASE), "3G"),
    (re.compile(r"\b4g\b|\blte\b", re.IGNORECASE), "4G"),
    (re.compile(r"\b5g\b|\bnr\b", re.IGNORECASE), "5G"),
    (re.compile(r"\bmicrowave\b|\bmw\b", re.IGNORECASE), "MW"),
    (re.compile(r"\bubr\b", re.IGNORECASE), "UBR"),
    (re.compile(r"\bftth\b", re.IGNORECASE), "FTTH"),
    (re.compile(r"\bwireline\b", re.IGNORECASE), "WIRELINE"),
]

_NODE_TYPE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\be-?node-?b(?:s)?\b|\benb(?:s)?\b", re.IGNORECASE), "ENODEB"),
    (re.compile(r"\bg-?node-?b(?:s)?\b|\bgnb(?:s)?\b", re.IGNORECASE), "GNODEB"),
    (re.compile(r"\bsran(?:bs)?\b", re.IGNORECASE), "SRANBS"),
    (re.compile(r"\bghost\s+node(?:s)?\b|\bghost\b", re.IGNORECASE), "GHOST"),
    (re.compile(r"\bbts(?:s)?\b", re.IGNORECASE), "BTS"),
    (re.compile(r"\bnode-?b(?:s)?\b", re.IGNORECASE), "NODEB"),
    (re.compile(r"\bolt(?:s)?\b", re.IGNORECASE), "OLT"),
    (re.compile(r"\bont(?:s)?\b", re.IGNORECASE), "ONT"),
]

_CANONICAL_VENDORS: dict[str, str] = {
    "nokia": "Nokia",
    "ericsson": "Ericsson",
    "huawei": "Huawei",
    "zte": "ZTE",
    "samsung": "Samsung",
    "nec": "NEC",
    "ceragon": "Ceragon",
    "cambium": "Cambium",
    "radwin": "Radwin",
    "juniper": "Juniper",
    "cisco": "Cisco",
    "ciena": "Ciena",
    "tejas": "Tejas",
    "mavenir": "Mavenir",
    "alcatel": "Alcatel-Lucent",
    "alcatel-lucent": "Alcatel-Lucent",
}

_NETWORK_ELEMENT_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bethernet\s+port(?:s)?\b", re.IGNORECASE), "Ethernet port"),
    (re.compile(r"\bport(?:s)?\b", re.IGNORECASE), "port"),
    (re.compile(r"\bcell(?:s)?\b", re.IGNORECASE), "cell"),
    (re.compile(r"\bsite(?:s)?\b", re.IGNORECASE), "site"),
    (re.compile(r"\bnode(?:s)?\b", re.IGNORECASE), "node"),
    (re.compile(r"\blink(?:s)?\b", re.IGNORECASE), "link"),
    (re.compile(r"\bhop(?:s)?\b", re.IGNORECASE), "hop"),
    (re.compile(r"\bcard(?:s)?\b", re.IGNORECASE), "card"),
    (re.compile(r"\bshel(?:f|ves)\b", re.IGNORECASE), "shelf"),
    (re.compile(r"\bslot(?:s)?\b", re.IGNORECASE), "slot"),
    (re.compile(r"\bantenna(?:s)?\b", re.IGNORECASE), "antenna"),
    (re.compile(r"\bboard(?:s)?\b", re.IGNORECASE), "board"),
    (re.compile(r"\binterface(?:s)?\b", re.IGNORECASE), "interface"),
    (re.compile(r"\brack(?:s)?\b", re.IGNORECASE), "rack"),
    (re.compile(r"\bcircuit(?:s)?\b", re.IGNORECASE), "circuit"),
]

_STATUS_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bunlocked\b", re.IGNORECASE), "UNLOCKED"),
    (re.compile(r"\blocked\b", re.IGNORECASE), "LOCKED"),
    (re.compile(r"\binactive\b", re.IGNORECASE), "INACTIVE"),
    (re.compile(r"\bactive\b", re.IGNORECASE), "ACTIVE"),
    *((re.compile(rf"\b{word}\b", re.IGNORECASE), word.upper())
      for word in ("degraded", "congested", "overloaded", "faulty", "unhealthy", "unstable")),
    (re.compile(r"\bduplicate(?:s)?\b", re.IGNORECASE), "DUPLICATE"),
    (re.compile(r"\b(?:node|site|cell|link)s?\s+(?:is\s+|are\s+)?down\b|\bdown\s+(?:node|site|cell|link)s?\b", re.IGNORECASE), "DOWN"),
    (re.compile(r"\b(?:node|site|cell|link)s?\s+(?:is\s+|are\s+)?up\b", re.IGNORECASE), "UP"),
]

_MISSING_CONCEPT_PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"\bmissing\s+site\s+id(?:s)?\b", re.IGNORECASE), "siteId", "missing site IDs"),
    (re.compile(r"\b(?:site[-\s]+related\s+info(?:rmation)?\s+is\s+incomplete|incomplete\s+site(?:[-\s]+related)?\s+info(?:rmation)?)\b", re.IGNORECASE), "site_info", "incomplete site-related information"),
    (re.compile(r"\bmissing\s+remarks?\b", re.IGNORECASE), "remarks", "missing remarks"),
    (re.compile(r"\bmissing\s+lat(?:itude)?\s*(?:/|and)?\s*long(?:itude)?\b", re.IGNORECASE), "lat_long", "missing lat/long"),
    (re.compile(r"\bmissing\s+(?:cell|node|link)\s+id(?:s)?\b", re.IGNORECASE), "identifier", "missing identifier"),
]

_NUMBER_WORDS: dict[str, int] = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "thirty": 30, "sixty": 60, "ninety": 90,
}

def _parse_int_or_word(token: str) -> int | None:
    cleaned = token.strip().lower()
    if cleaned.lstrip("-").isdigit():
        return int(cleaned)
    return _NUMBER_WORDS.get(cleaned)

# Conservative explicit ID patterns: require digits/underscores/hyphens so normal words don't match
_ID_TOKEN = r"([A-Za-z0-9][A-Za-z0-9_-]*\d[A-Za-z0-9_-]*)"
_SITE_ID_RE = re.compile(rf"\bsite(?:\s+id|\s*_\s*id)?\s*[:=#]?\s*{_ID_TOKEN}\b", re.IGNORECASE)
_NODE_ID_RE = re.compile(rf"\bnode(?:\s+id|\s*_\s*id)?\s*[:=#]?\s*{_ID_TOKEN}\b", re.IGNORECASE)
_CELL_ID_RE = re.compile(rf"\bcell(?:\s+id|\s*_\s*id)?\s*[:=#]?\s*{_ID_TOKEN}\b", re.IGNORECASE)
# "hop BR-HOP-1001" names a link too; "hop 1+0" is a hop type, not an ID
_LINK_ID_RE = re.compile(rf"\b(?:link|hop)(?:\s+id|\s*_\s*id)?\s*[:=#]?\s*{_ID_TOKEN}\b(?!\+)", re.IGNORECASE)

_IPV4_RE = re.compile(
    r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b"
)
_IPV6_RE = re.compile(
    r"(?<![A-Za-z0-9:])(?:[0-9a-fA-F]{0,4}:){2,7}[0-9a-fA-F]{0,4}(?![A-Za-z0-9:])"
)


# ---------------------------------------------------------------------------
# Result Models
# ---------------------------------------------------------------------------

class DeterministicExtractionResult(BaseModel):
    """Typed output of deterministic entity extraction prior to LLM fusion."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    entities: ExtractedEntities = Field(default_factory=ExtractedEntities)
    unresolved_entities: list[UnresolvedEntity] = Field(default_factory=list)
    provenance: list[EntityProvenance] = Field(default_factory=list)
    operation_hints: list[RequestedOperation] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    has_geographic_conflict: bool = Field(default=False)
    has_ambiguous_entities: bool = Field(default=False)
    needs_clarification: bool = Field(default=False)
    clarification_reason: str | None = Field(default=None)
    requires_semantic_understanding: bool = Field(default=False)


class DraftNormalizationResult(BaseModel):
    """Typed output of normalizing an untrusted DraftExtractedEntities or IntentExtractionDraft."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    entities: ExtractedEntities = Field(default_factory=ExtractedEntities)
    sub_requests: list[SubRequest] = Field(default_factory=list)
    unresolved_entities: list[UnresolvedEntity] = Field(default_factory=list)
    provenance: list[EntityProvenance] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    needs_clarification: bool = Field(default=False)
    clarification_reason: str | None = Field(default=None)


# ---------------------------------------------------------------------------
# Internal Helpers
# ---------------------------------------------------------------------------

def _dedupe_preserve_order(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def _overlaps_spans(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    return any(not (end <= s or start >= e) for s, e in spans)


def _add_provenance(
    provenance: list[EntityProvenance],
    entity_path: str,
    normalized_value: str | int | float | bool | list[str] | None,
    original_text: str,
    origin: EntityOrigin = EntityOrigin.EXPLICIT,
    source: ExtractionSource = ExtractionSource.DETERMINISTIC,
) -> None:
    provenance.append(
        EntityProvenance(
            entity_path=entity_path,
            normalized_value=normalized_value,
            original_text=original_text,
            origin=origin,
            extraction_source=source,
        )
    )


def normalize_geographic_circle(
    raw_value: str,
) -> tuple[str | None, UnresolvedEntity | None, str | None]:
    """Normalize a single raw circle string.

    Returns ``(canonical_code, unresolved_entity, domain_redirect)``.
    """
    cleaned = raw_value.strip()
    if not cleaned:
        return None, UnresolvedEntity(
            entity_type="circle",
            raw_value=raw_value,
            reason="empty_circle_value",
            candidate_values=[],
        ), None

    # The AI model sometimes adds to the name: "Bihar (BR)", or broken text such as "MU'],'vendors':[...". The name
    # is the leading run of letters ("J&K", "UP-East" and "North East" keep theirs).
    cleaned = re.sub(r"\s*\((east|west|north|south)\)", r" \1", cleaned, flags=re.I)  # "Uttar Pradesh (East)"
    lead = re.match(r"[A-Za-z&][A-Za-z&.\s-]*", cleaned)
    upper = re.sub(r"\s+", " ", (lead.group(0) if lead else cleaned).strip(" .-").upper())
    upper = re.sub(r"(?<=\w) CIRCLES?$", "", upper)  # "Bihar Circle"

    if upper in _DOMAIN_PSEUDO_CIRCLES:
        return None, None, _DOMAIN_PSEUDO_CIRCLES[upper]

    if upper in _AMBIGUOUS_CIRCLE_ALIASES:
        return None, UnresolvedEntity(
            entity_type="circle",
            raw_value=raw_value,
            reason="ambiguous_circle",
            candidate_values=list(_AMBIGUOUS_CIRCLE_ALIASES[upper]),
        ), None

    if upper in _UNRESOLVED_NON_CANONICAL_CIRCLES:
        return None, UnresolvedEntity(
            entity_type="circle",
            raw_value=raw_value,
            reason=_UNRESOLVED_NON_CANONICAL_CIRCLES[upper],
            candidate_values=[],
        ), None

    if upper in CANONICAL_CIRCLE_ALIAS_MAP:
        return CANONICAL_CIRCLE_ALIAS_MAP[upper], None, None

    return None, UnresolvedEntity(
        entity_type="circle",
        raw_value=raw_value,
        reason="unknown_circle_value",
        candidate_values=[],
    ), None


def _extract_identifiers(
    question: str,
    provenance: list[EntityProvenance],
) -> tuple[list[str], list[str], list[str], list[str], list[str], list[tuple[int, int]]]:
    """Extract explicit network IDs and IP addresses conservatively, returning covered spans."""
    spans: list[tuple[int, int]] = []
    site_ids: list[str] = []
    node_ids: list[str] = []
    cell_ids: list[str] = []
    link_ids: list[str] = []
    ip_addresses: list[str] = []

    for pattern, bucket, field_name in (
        (_SITE_ID_RE, site_ids, "site_ids"),
        (_NODE_ID_RE, node_ids, "node_ids"),
        (_CELL_ID_RE, cell_ids, "cell_ids"),
        (_LINK_ID_RE, link_ids, "link_ids"),
    ):
        for match in pattern.finditer(question):
            val = match.group(1)
            if val not in bucket:
                idx = len(bucket)
                bucket.append(val)
                _add_provenance(provenance, f"entities.{field_name}[{idx}]", val, match.group(0))
            spans.append(match.span(1))

    for ip_re in (_IPV4_RE, _IPV6_RE):
        for match in ip_re.finditer(question):
            val = match.group(0)
            if val not in ip_addresses:
                idx = len(ip_addresses)
                ip_addresses.append(val)
                _add_provenance(provenance, f"entities.ip_addresses[{idx}]", val, val)
            spans.append(match.span())

    return site_ids, node_ids, cell_ids, link_ids, ip_addresses, spans


def _is_safe_short_code_context(question: str, start: int, end: int, token: str) -> bool:
    """Prevent lowercase English 'or'/'as', Hinglish 'ka' or 'RAN OR MW' conjunctions from matching OR/AS/KA."""
    if token not in _CONTEXT_SENSITIVE_SHORT_CODES:
        return True
    # Short codes OR / AS / KA must be strictly uppercase in text
    if question[start:end] != token:
        return False
    before = question[:start].rstrip()
    after = question[end:].lstrip()
    # Reject conjunctions like "RAN OR MW" or "2G OR 4G"
    conj_re = re.compile(r"\b(?:ran|mw|ubr|ftth|2g|3g|4g|5g|nokia|ericsson|huawei|zte)\b$", re.IGNORECASE)
    after_conj_re = re.compile(r"^(?:ran|mw|ubr|ftth|2g|3g|4g|5g|nokia|ericsson|huawei|zte)\b", re.IGNORECASE)
    if token == "OR" and conj_re.search(before) and after_conj_re.search(after):
        return False
    # Require a circle cue or list separator nearby
    cue_before = re.search(r"(?:\bin|\bfor|\bfrom|\bof|\bcircle(?:s)?|,|&|\band|\()\s*$", before, re.IGNORECASE)
    cue_after = re.match(r"^(?:,|&|\band\b|\bcircle(?:s)?\b|\))", after, re.IGNORECASE)
    return bool(cue_before or cue_after)


def _extract_circles_and_scope(
    question: str,
    masked_spans: list[tuple[int, int]],
    provenance: list[EntityProvenance],
    unresolved: list[UnresolvedEntity],
    warnings: list[str],
) -> tuple[list[str], RequestedCircleScope, bool, bool]:
    """Extract canonical circles, scope, conflicts, and unresolved circle mentions."""
    matched_spans: list[tuple[int, int]] = list(masked_spans)
    circles: list[str] = []
    has_all_scope = False
    has_conflict = False
    has_ambiguous = False

    # Mask phrasal "up" idioms before matching circles
    for m in _UP_PHRASAL_EXCLUSION_RE.finditer(question):
        matched_spans.append(m.span())

    # 1. Detect ALL-circle phrases ("Pan India", "all circles", etc.)
    for phrase in sorted(_ALL_CIRCLE_SCOPE_PHRASES, key=len, reverse=True):
        pat = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(phrase)}(?![A-Za-z0-9_])", re.IGNORECASE)
        for m in pat.finditer(question):
            if _overlaps_spans(m.start(), m.end(), matched_spans):
                continue
            has_all_scope = True
            matched_spans.append(m.span())
            _add_provenance(provenance, "entities.requested_circle_scope", "ALL", m.group(0))

    # 2. Longest-match-first across all circle terms (canonical, ambiguous, unresolved)
    all_terms: list[str] = (
        list(CANONICAL_CIRCLE_ALIAS_MAP.keys())
        + list(_AMBIGUOUS_CIRCLE_ALIASES.keys())
        + list(_UNRESOLVED_NON_CANONICAL_CIRCLES.keys())
    )
    all_terms = sorted(set(all_terms), key=len, reverse=True)

    exclusion_prefix_re = re.compile(
        r"\b(?:except|excluding|exclude|without|not\s+in|other\s+than)\s+$",
        re.IGNORECASE,
    )

    circle_hits: list[tuple[int, str, str]] = []

    for term in all_terms:
        if len(term) <= 2 and term in CANONICAL_GEOGRAPHIC_CIRCLES:
            pat = re.compile(rf"(?<![A-Za-z0-9_-]){re.escape(term)}(?![A-Za-z0-9_-])")
        else:
            pat = re.compile(rf"(?<![A-Za-z0-9_-]){re.escape(term)}(?![A-Za-z0-9_-])", re.IGNORECASE)

        for m in pat.finditer(question):
            if _overlaps_spans(m.start(), m.end(), matched_spans):
                continue
            if not _is_safe_short_code_context(question, m.start(), m.end(), term):
                continue

            if term == "UP" and question[m.start():m.end()] != "UP":
                continue

            matched_spans.append(m.span())
            raw_substr = question[m.start():m.end()]
            prefix = question[max(0, m.start() - 30):m.start()]
            is_excluded = bool(exclusion_prefix_re.search(prefix))

            code, unresolved_item, _ = normalize_geographic_circle(raw_substr)
            if is_excluded:
                has_conflict = True
                unresolved.append(
                    UnresolvedEntity(
                        entity_type="circle_exclusion",
                        raw_value=raw_substr,
                        reason="geographic_exclusion_not_supported",
                        candidate_values=[code] if code else (unresolved_item.candidate_values if unresolved_item else []),
                    )
                )
                warnings.append(f"Geographic exclusion for '{raw_substr}' requires clarification.")
                continue

            if code is not None:
                circle_hits.append((m.start(), code, raw_substr))
            elif unresolved_item is not None:
                unresolved.append(unresolved_item)
                if unresolved_item.reason == "ambiguous_circle":
                    has_ambiguous = True
                warnings.append(f"Circle mention '{raw_substr}' could not be uniquely resolved ({unresolved_item.reason}).")

    for _, code, raw_substr in sorted(circle_hits, key=lambda item: item[0]):
        if code not in circles:
            idx = len(circles)
            circles.append(code)
            _add_provenance(provenance, f"entities.circles[{idx}]", code, raw_substr)

    # 3. Resolve geographic scope invariants safely
    if has_all_scope and (circles or has_conflict):
        has_conflict = True
        conflict_candidates = list(circles)
        warnings.append(
            "Conflicting geographic scope: global ('ALL') scope combined with specific or excluded circles."
        )
        unresolved.append(
            UnresolvedEntity(
                entity_type="circle_scope",
                raw_value="ALL + specific/excluded circles",
                reason="conflicting_geographic_scope",
                candidate_values=conflict_candidates,
            )
        )
        return [], RequestedCircleScope.UNSPECIFIED, has_conflict, has_ambiguous

    if has_conflict:
        return [], RequestedCircleScope.UNSPECIFIED, has_conflict, has_ambiguous

    if has_all_scope:
        return [], RequestedCircleScope.ALL, False, has_ambiguous

    if circles:
        return circles, RequestedCircleScope.SPECIFIC, False, has_ambiguous

    return [], RequestedCircleScope.UNSPECIFIED, False, has_ambiguous


def _extract_vocabulary(
    question: str,
    patterns: list[tuple[re.Pattern[str], str]],
    field_name: str,
    provenance: list[EntityProvenance],
    suppress_if_present: dict[str, str] | None = None,
) -> list[str]:
    results: list[str] = []
    for pat, canonical in patterns:
        if suppress_if_present and canonical in suppress_if_present:
            if suppress_if_present[canonical] in results:
                continue
        match = pat.search(question)
        if match and canonical not in results:
            idx = len(results)
            results.append(canonical)
            _add_provenance(provenance, f"entities.{field_name}[{idx}]", canonical, match.group(0))
    return results


def _extract_vendors(question: str, provenance: list[EntityProvenance]) -> list[str]:
    vendors: list[str] = []
    for key, canonical in _CANONICAL_VENDORS.items():
        pat = re.compile(rf"\b{re.escape(key)}\b", re.IGNORECASE)
        match = pat.search(question)
        if match and canonical not in vendors:
            idx = len(vendors)
            vendors.append(canonical)
            _add_provenance(provenance, f"entities.vendors[{idx}]", canonical, match.group(0))
    return vendors


def _extract_time_range(
    question: str,
    reference_date: date | None,
    provenance: list[EntityProvenance],
    unresolved: list[UnresolvedEntity],
    warnings: list[str],
) -> TimeRange | None:
    # Explicit YYYY-MM-DD range
    between_re = re.search(
        r"\b(?:from|between)\s+(\d{4}-\d{2}-\d{2})\s+(?:to|and)\s+(\d{4}-\d{2}-\d{2})\b",
        question,
        re.IGNORECASE,
    )
    if between_re:
        raw_expr = between_re.group(0)
        try:
            start_d = date.fromisoformat(between_re.group(1))
            end_d = date.fromisoformat(between_re.group(2))
            if start_d > end_d:
                warnings.append(f"Invalid date range ordering in '{raw_expr}'.")
                unresolved.append(
                    UnresolvedEntity(
                        entity_type="time_range",
                        raw_value=raw_expr,
                        reason="start_date_after_end_date",
                        candidate_values=[],
                    )
                )
                return None
            tr = TimeRange(raw_expression=raw_expr, start_date=start_d, end_date=end_d)
            _add_provenance(provenance, "entities.time_range", raw_expr, raw_expr)
            return tr
        except ValueError:
            warnings.append(f"Invalid explicit date in '{raw_expr}'.")
            unresolved.append(
                UnresolvedEntity(
                    entity_type="time_range",
                    raw_value=raw_expr,
                    reason="invalid_calendar_date",
                    candidate_values=[],
                )
            )
            return None

    # Relative patterns (supports digits or spelled-out number words)
    # Convention:
    # - "last N days": N calendar days INCLUDING reference_date -> [ref - (N - 1), ref]
    # - "previous N days": N completed calendar days EXCLUDING reference_date -> [ref - N, ref - 1]
    prev_days_re = re.search(
        r"\bprevious\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten|fourteen|fifteen|twenty|thirty|sixty|ninety)\s+days?\b",
        question,
        re.IGNORECASE,
    )
    if prev_days_re:
        days = _parse_int_or_word(prev_days_re.group(1))
        if days is not None and days > 0:
            raw_expr = prev_days_re.group(0)
            start_d = (reference_date - timedelta(days=days)) if reference_date else None
            end_d = (reference_date - timedelta(days=1)) if reference_date else None
            tr = TimeRange(
                raw_expression=raw_expr,
                start_date=start_d,
                end_date=end_d,
                relative_period=f"PREVIOUS_{days}_DAYS",
            )
            _add_provenance(provenance, "entities.time_range", tr.relative_period, raw_expr)
            return tr

    last_days_re = re.search(
        r"\blast\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten|fourteen|fifteen|twenty|thirty|sixty|ninety)\s*days?\b",  # "last 15days" too
        question,
        re.IGNORECASE,
    )
    if last_days_re:
        days = _parse_int_or_word(last_days_re.group(1))
        if days is not None and days > 0:
            raw_expr = last_days_re.group(0)
            # Inclusive N-day window ending on reference_date: [ref - (days - 1), ref]
            start_d = (reference_date - timedelta(days=days - 1)) if reference_date else None
            end_d = reference_date
            tr = TimeRange(
                raw_expression=raw_expr,
                start_date=start_d,
                end_date=end_d,
                relative_period=f"LAST_{days}_DAYS",
            )
            _add_provenance(provenance, "entities.time_range", tr.relative_period, raw_expr)
            return tr

    # "last 3 months", "past 2 weeks", Hinglish "pichle 2 hafte": that many weeks, months or days, ending on reference_date
    last_span_re = re.search(
        r"\b(?:last|past|previous|pichh?le)\s+(\d+|two|three|four|five|six|seven|eight|nine|ten|twelve)\s+"
        r"(weeks?|months?|hafte|hafton|mahine|mahino|mahina|din)\b",
        question,
        re.IGNORECASE,
    )
    if last_span_re:
        n = _parse_int_or_word(last_span_re.group(1))
        unit = {"h": "WEEK", "w": "WEEK", "d": "DAY"}.get(last_span_re.group(2)[0].lower(), "MONTH")
        if n is not None and n > 0:
            raw_expr = last_span_re.group(0)
            start_d = (reference_date - timedelta(days=n * {"WEEK": 7, "DAY": 1}.get(unit, 30))) if reference_date else None
            tr = TimeRange(raw_expression=raw_expr, start_date=start_d, end_date=reference_date,
                           relative_period=f"LAST_{n}_{unit}S")
            _add_provenance(provenance, "entities.time_range", tr.relative_period, raw_expr)
            return tr

    for pat, token, offset in (
        # Hinglish too: aaj (today), is hafte (this week), pichle mahine (last month); not "kal" (yesterday or
        # tomorrow) and not "is week wise"
        (re.compile(r"\b(?:today|aaj)\b", re.IGNORECASE), "TODAY", 0),
        (re.compile(r"\byesterday\b", re.IGNORECASE), "YESTERDAY", 1),
        (re.compile(r"\b(?:this|is)\s+(?:week|hafte|hafta)\b(?!\s*-?\s*wise)", re.IGNORECASE), "THIS_WEEK", None),
        (re.compile(r"\b(?:last|pichh?le)\s+(?:week|hafte|hafta)\b", re.IGNORECASE), "LAST_WEEK", 7),
        (re.compile(r"\b(?:this|is)\s+(?:month|mahine|mahina)\b(?!\s*-?\s*wise)", re.IGNORECASE), "THIS_MONTH", None),
        (re.compile(r"\b(?:last|pichh?le)\s+(?:month|mahine|mahina)\b", re.IGNORECASE), "LAST_MONTH", 30),
    ):
        m = pat.search(question)
        if m:
            raw_expr = m.group(0)
            start_d = (reference_date - timedelta(days=offset)) if (reference_date and offset is not None) else None
            end_d = start_d if token in {"TODAY", "YESTERDAY"} else reference_date
            tr = TimeRange(
                raw_expression=raw_expr,
                start_date=start_d,
                end_date=end_d,
                relative_period=token,
            )
            _add_provenance(provenance, "entities.time_range", token, raw_expr)
            return tr

    return None


def _extract_operations_and_limits(
    question: str,
    provenance: list[EntityProvenance],
    unresolved: list[UnresolvedEntity],
    warnings: list[str],
) -> tuple[
    list[RequestedOperation],
    list[str],
    SortDirection | None,
    int | None,
    str | None,
    str | None,
]:
    ops: list[RequestedOperation] = []
    group_by: list[str] = []
    sort_dir: SortDirection | None = None
    limit: int | None = None
    export_format: str | None = None
    comparison_dimension: str | None = None

    is_conceptual_count_q = bool(
        re.match(r"^\s*(?:how\s+does|explain|what\s+does)\b", question, re.IGNORECASE)
    )
    if not is_conceptual_count_q and re.search(
        r"\b(?:how\s+many|what\s+is\s+the\s+(?:number|count)\s+of|number\s+of|total\s+count|(?:records?|rows?)\s+count|total\s+number\s+of|"
        r"(?:cell|node|site|link|port|vendor|circle)\s+counts?|count\s+(?:of|duplicate))\b|^\s*count\b",
        question,
        re.IGNORECASE,
    ):
        ops.append(RequestedOperation.COUNT)

    if re.search(r"\b(?:compare|comparison|versus|vs\.?)\b|\b(?:more|fewer|less|greater|higher|lower)\b.*\bthan\b", question, re.IGNORECASE):
        ops.append(RequestedOperation.COMPARE)
        if re.search(r"\b(?:more|fewer|less)\b.*\bthan\b", question, re.IGNORECASE) and RequestedOperation.COUNT not in ops:
            ops.append(RequestedOperation.COUNT)
        if re.search(r"\bcircle(?:s)?\b", question, re.IGNORECASE):
            comparison_dimension = "circle"
        elif re.search(r"\bvendor(?:s)?\b", question, re.IGNORECASE):
            comparison_dimension = "vendor"
        elif re.search(r"\b(?:2g|3g|4g|5g|technolog(?:y|ies))\b", question, re.IGNORECASE):
            comparison_dimension = "technology"

    for dim_pat, dim_name in (
        (re.compile(r"\bvendor[-\s]+wise\b|\bby\s+vendor\b|\bper\s+vendor\b|\b(?:top|bottom|first)\s+\S+\s+vendors?\b|\bwhich\s+vendor\b|\bvendor\s+with\s+the\s+(?:most|fewest|highest|lowest|largest|smallest)\b", re.IGNORECASE), "vendor"),
        (re.compile(r"\bcircle[-\s]+wise\b|\bby\s+circle\b|\bper\s+circle\b|\b(?:top|bottom|first)\s+\S+\s+circles?\b|\bwhich\s+circles?\b|\bcircle\s+with\s+the\s+(?:most|fewest|highest|lowest|largest|smallest)\b", re.IGNORECASE), "circle"),
        (re.compile(r"\btechnology[-\s]+wise\b|\bby\s+technology\b", re.IGNORECASE), "technology"),
        (re.compile(r"\bdomain[-\s]+wise\b|\bby\s+domain\b", re.IGNORECASE), "domain"),
    ):
        m = dim_pat.search(question)
        if m:
            if RequestedOperation.GROUP_BY not in ops:
                ops.append(RequestedOperation.GROUP_BY)
            if dim_name not in group_by:
                idx = len(group_by)
                group_by.append(dim_name)
                _add_provenance(provenance, f"entities.group_by[{idx}]", dim_name, m.group(0))

    top_match = re.search(
        r"\b(top|bottom|first)\s+(-?\d+|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty)\b",
        question,
        re.IGNORECASE,
    )
    if top_match:
        kw = top_match.group(1).lower()
        val = _parse_int_or_word(top_match.group(2))
        if val is None or val <= 0:
            warnings.append(f"Invalid requested limit '{val}' in '{top_match.group(0)}'.")
            unresolved.append(
                UnresolvedEntity(
                    entity_type="limit",
                    raw_value=top_match.group(0),
                    reason="non_positive_limit",
                    candidate_values=[],
                )
            )
        else:
            limit = val
            ops.append(RequestedOperation.TOP_N)
            _add_provenance(provenance, "entities.limit", val, top_match.group(0))
            sort_dir = SortDirection.ASC if kw == "bottom" else SortDirection.DESC
    elif re.search(r"\b(?:largest|most|highest)\b", question, re.IGNORECASE) and not re.search(r"\bthan\b", question, re.IGNORECASE):
        limit = 1
        ops.append(RequestedOperation.TOP_N)
        sort_dir = SortDirection.DESC
        _add_provenance(provenance, "entities.limit", 1, "superlative_top_1")
    elif re.search(r"\b(?:smallest|fewest|lowest|least)\b", question, re.IGNORECASE) and not re.search(r"\bthan\b", question, re.IGNORECASE):
        limit = 1
        ops.append(RequestedOperation.TOP_N)
        sort_dir = SortDirection.ASC
        _add_provenance(provenance, "entities.limit", 1, "superlative_bottom_1")

    if sort_dir is None:
        if re.search(r"\b(?:highest|most|largest|descending)\b", question, re.IGNORECASE):
            sort_dir = SortDirection.DESC
        elif re.search(r"\b(?:lowest|least|smallest|ascending)\b", question, re.IGNORECASE):
            sort_dir = SortDirection.ASC

    if re.search(r"\b(?:export|download|excel|xlsx)\b", question, re.IGNORECASE):
        ops.append(RequestedOperation.EXPORT)
        export_format = "XLSX"
        _add_provenance(provenance, "entities.export_format", "XLSX", "export/excel")
    elif re.search(r"\bcsv\b", question, re.IGNORECASE):
        ops.append(RequestedOperation.EXPORT)
        warnings.append("CSV export format requested; only XLSX is natively supported in ExtractedEntities.")
        unresolved.append(
            UnresolvedEntity(
                entity_type="export_format",
                raw_value="CSV",
                reason="unsupported_export_format",
                candidate_values=["XLSX"],
            )
        )

    if not ops and re.search(r"\b(?:list|show|get|fetch|display|find|give\s+me)\b", question, re.IGNORECASE):
        ops.append(RequestedOperation.LIST)

    return _dedupe_ops(ops), group_by, sort_dir, limit, export_format, comparison_dimension


def _dedupe_ops(ops: list[RequestedOperation]) -> list[RequestedOperation]:
    seen: set[RequestedOperation] = set()
    out: list[RequestedOperation] = []
    for op in ops:
        if op not in seen:
            seen.add(op)
            out.append(op)
    return out


# ---------------------------------------------------------------------------
# Main Public Functions
# ---------------------------------------------------------------------------

def extract_entities_deterministic(
    question: str,
    *,
    reference_date: date | None = None,
    report_selector: ReportSelector | None = None,
) -> DeterministicExtractionResult:
    """Extract and normalize NETIQ entities deterministically from ``question``."""
    text = (question or "").strip()
    provenance: list[EntityProvenance] = []
    unresolved: list[UnresolvedEntity] = []
    warnings: list[str] = []

    if not text:
        return DeterministicExtractionResult(
            warnings=["Empty input question provided."],
            needs_clarification=True,
            clarification_reason="Empty question.",
        )

    site_ids, node_ids, cell_ids, link_ids, ip_addresses, id_spans = _extract_identifiers(
        text, provenance
    )

    circles, circle_scope, has_conflict, has_ambiguous = _extract_circles_and_scope(
        text, id_spans, provenance, unresolved, warnings
    )

    domains = _extract_vocabulary(text, _DOMAIN_PATTERNS, "domains", provenance)
    technologies = _extract_vocabulary(text, _TECHNOLOGY_PATTERNS, "technologies", provenance)
    node_types = _extract_vocabulary(text, _NODE_TYPE_PATTERNS, "node_types", provenance)
    vendors = _extract_vendors(text, provenance)
    network_elements = _extract_vocabulary(
        text,
        _NETWORK_ELEMENT_PATTERNS,
        "network_elements",
        provenance,
        suppress_if_present={"port": "Ethernet port"},
    )
    statuses = _extract_vocabulary(text, _STATUS_PATTERNS, "statuses", provenance)

    filters: list[EntityFilter] = []
    for pat, field_key, raw_label in _MISSING_CONCEPT_PATTERNS:
        m = pat.search(text)
        if m:
            filters.append(
                EntityFilter(
                    field="missing_concept",
                    operator=FilterOperator.EQ,
                    value=raw_label,
                )
            )
            _add_provenance(provenance, f"entities.filters[{len(filters)-1}]", raw_label, m.group(0))

    time_range = _extract_time_range(text, reference_date, provenance, unresolved, warnings)
    ops, group_by, sort_dir, limit, export_format, comparison_dim = _extract_operations_and_limits(
        text, provenance, unresolved, warnings
    )

    report_candidates: list[str] = []
    report_codes: list[str] = []
    selector = report_selector or ReportSelector()
    selection = selector.select_report(text)
    if selection.status == "MATCH" and selection.report_id:
        report_candidates.append(selection.report_id)
        _add_provenance(
            provenance,
            "entities.report_candidates[0]",
            selection.report_id,
            selection.report_name or selection.report_id,
            origin=EntityOrigin.INFERRED,
        )
        catalog_entry = selector.get_catalog().get(selection.report_id, {})
        report_code = catalog_entry.get("report_code")
        if isinstance(report_code, str) and report_code:
            report_codes.append(report_code)
            _add_provenance(
                provenance,
                "entities.report_codes[0]",
                report_code,
                report_code,
                origin=EntityOrigin.INFERRED,
            )
    elif selection.status == "AMBIGUOUS" and selection.candidate_ids:
        report_candidates.extend(selection.candidate_ids)

    # Flag semantic understanding need for comparisons, implicit/missing report, or ambiguous/explanatory queries
    requires_semantic = bool(
        RequestedOperation.COMPARE in ops
        or not report_candidates
        or has_ambiguous
        or has_conflict
        or re.search(r"\b(?:what\s+is|how\s+does|explain|why|difference\s+between|meaning\s+of)\b", text, re.IGNORECASE)
    )

    needs_clarification = bool(has_conflict or has_ambiguous)
    clarification_reason = None
    if has_conflict:
        clarification_reason = "Conflicting or unsupported geographic circle scope."
    elif has_ambiguous:
        clarification_reason = "Ambiguous circle mention (for example 'UP' can mean UP East 'UE' or UP West 'UW')."

    tech_conjunction = TechnologyConjunction.UNSPECIFIED
    if len(technologies) >= 2:
        if re.search(r"\b(?:both|all)\b.*\b(?:and|&)\b", text, re.IGNORECASE):
            tech_conjunction = TechnologyConjunction.AND
        elif re.search(r"\b(?:2g|3g|4g|5g|lte|nr|mw|ubr|ftth)\s+(?:or|\/)\s+(?:2g|3g|4g|5g|lte|nr|mw|ubr|ftth)\b", text, re.IGNORECASE):
            tech_conjunction = TechnologyConjunction.OR
        elif re.search(r"\b(?:2g|3g|4g|5g|lte|nr)\s+and\s+(?:2g|3g|4g|5g|lte|nr)\b", text, re.IGNORECASE):
            tech_conjunction = TechnologyConjunction.AND

    entities = ExtractedEntities(
        circles=circles,
        requested_circle_scope=circle_scope,
        domains=domains,
        vendors=vendors,
        technologies=technologies,
        technology_conjunction=tech_conjunction,
        node_types=node_types,
        network_elements=network_elements,
        report_candidates=report_candidates,
        report_codes=report_codes,
        site_ids=site_ids,
        node_ids=node_ids,
        cell_ids=cell_ids,
        link_ids=link_ids,
        ip_addresses=ip_addresses,
        statuses=statuses,
        filters=filters,
        group_by=group_by,
        sort_direction=sort_dir,
        limit=limit,
        time_range=time_range,
        export_format=export_format,  # type: ignore[arg-type]
        comparison_dimension=comparison_dim,
    )

    return DeterministicExtractionResult(
        entities=entities,
        unresolved_entities=unresolved,
        provenance=provenance,
        operation_hints=ops,
        warnings=warnings,
        has_geographic_conflict=has_conflict,
        has_ambiguous_entities=has_ambiguous,
        needs_clarification=needs_clarification,
        clarification_reason=clarification_reason,
        requires_semantic_understanding=requires_semantic,
    )


def normalize_draft_entities(
    draft_entities: DraftExtractedEntities,
    *,
    original_question: str = "",
    path_prefix: str = "entities",
) -> DraftNormalizationResult:
    """Normalize a ``DraftExtractedEntities`` object into validated ``ExtractedEntities``."""
    provenance: list[EntityProvenance] = []
    unresolved: list[UnresolvedEntity] = []
    warnings: list[str] = []

    domains: list[str] = []
    normalized_circles: list[str] = []
    has_conflict = False
    has_ambiguous = False

    _CANONICAL_DOMAINS_MAP: dict[str, str] = {
        "ran": "RAN",
        "mw": "MW",
        "microwave": "MW",
        "ubr": "UBR",
        "mw / ubr": "MW / UBR",
        "mw/ubr": "MW / UBR",
        "ftth": "FTTH",
        "wireline": "Wireline",
        "ai": "AI",
        "stitching": "Stitching",
        "network": "Network",
    }
    _CANONICAL_TECH_MAP: dict[str, str] = {
        "2g": "2G",
        "3g": "3G",
        "4g": "4G",
        "lte": "4G",
        "5g": "5G",
        "nr": "5G",
        "mw": "MW",
        "microwave": "MW",
        "ubr": "UBR",
        "ftth": "FTTH",
        "wireline": "WIRELINE",
    }
    _CANONICAL_NODE_TYPE_MAP: dict[str, str] = {
        "enodeb": "ENODEB",
        "e-nodeb": "ENODEB",
        "enb": "ENODEB",
        "gnodeb": "GNODEB",
        "g-nodeb": "GNODEB",
        "gnb": "GNODEB",
        "sran": "SRANBS",
        "sranbs": "SRANBS",
        "ghost": "GHOST",
        "ghost node": "GHOST",
        "bts": "BTS",
        "nodeb": "NODEB",
        "olt": "OLT",
        "ont": "ONT",
    }

    def _origin_for_raw(raw_text: str) -> EntityOrigin:
        if original_question and raw_text.strip() and raw_text.strip().lower() in original_question.lower():
            return EntityOrigin.EXPLICIT
        return EntityOrigin.INFERRED

    # Validate & normalize domains
    for raw_dom in draft_entities.domains:
        dom_key = re.sub(r"\s+", " ", raw_dom.strip()).lower()
        if not dom_key:
            continue
        if dom_key in _CANONICAL_DOMAINS_MAP:
            canon_dom = _CANONICAL_DOMAINS_MAP[dom_key]
            if canon_dom not in domains:
                domains.append(canon_dom)
                _add_provenance(
                    provenance,
                    f"{path_prefix}.domains[{len(domains)-1}]",
                    canon_dom,
                    raw_dom,
                    origin=_origin_for_raw(raw_dom),
                    source=ExtractionSource.HYBRID,
                )
        else:
            unresolved.append(
                UnresolvedEntity(
                    entity_type="domain",
                    raw_value=raw_dom,
                    reason="unsupported_domain",
                    candidate_values=[],
                )
            )
            warnings.append(f"Unsupported domain '{raw_dom}' preserved as unresolved.")

    for idx, raw_circle in enumerate(draft_entities.circles):
        raw_upper = raw_circle.strip().upper()
        if raw_upper in _IDENTITY_ALL_TOKENS:
            # Handled via scope below
            continue
        code, unresolved_item, domain_redirect = normalize_geographic_circle(raw_circle)
        if domain_redirect:
            if domain_redirect not in domains:
                domains.append(domain_redirect)
            _add_provenance(
                provenance,
                f"{path_prefix}.domains",
                domain_redirect,
                raw_circle,
                origin=_origin_for_raw(raw_circle),
                source=ExtractionSource.HYBRID,
            )
            continue
        if code is not None:
            if code not in normalized_circles:
                normalized_circles.append(code)
                _add_provenance(
                    provenance,
                    f"{path_prefix}.circles[{len(normalized_circles)-1}]",
                    code,
                    raw_circle,
                    origin=_origin_for_raw(raw_circle),
                    source=ExtractionSource.HYBRID,
                )
        elif unresolved_item is not None:
            if (unresolved_item.reason == "unknown_circle_value" and original_question
                    and raw_circle.strip().lower() not in original_question.lower()):
                # The AI model wrote a "circle" the user never typed ("report_candidates"): its noise, not a question
                warnings.append(f"Ignored circle '{raw_circle}': it is not in the question.")
                continue
            unresolved.append(unresolved_item)
            if unresolved_item.reason == "ambiguous_circle":
                has_ambiguous = True
            warnings.append(f"Unresolved circle '{raw_circle}': {unresolved_item.reason}.")

    # Resolve scope safely — ALL cannot override specific or unresolved geographic entities
    has_unresolved_geo = any(
        u.entity_type in {"circle", "circle_scope", "circle_exclusion"}
        for u in unresolved
    )
    scope = draft_entities.requested_circle_scope
    if scope == RequestedCircleScope.ALL and (normalized_circles or has_unresolved_geo):
        has_conflict = True
        warnings.append("Draft specified ALL circle scope alongside specific or unresolved circles.")
        unresolved.append(
            UnresolvedEntity(
                entity_type="circle_scope",
                raw_value=", ".join(draft_entities.circles) or "ALL",
                reason="conflicting_all_and_specific_circles",
                candidate_values=list(normalized_circles),
            )
        )
        normalized_circles = []
        scope = RequestedCircleScope.UNSPECIFIED
    elif normalized_circles and scope == RequestedCircleScope.UNSPECIFIED:
        scope = RequestedCircleScope.SPECIFIC
    elif not normalized_circles and scope == RequestedCircleScope.SPECIFIC:
        scope = RequestedCircleScope.UNSPECIFIED

    # Normalize vendors while preserving unknown vendor mentions with INFERRED provenance
    normalized_vendors: list[str] = []
    for v in draft_entities.vendors:
        v_clean = v.strip()
        if not v_clean:
            continue
        canonical_v = _CANONICAL_VENDORS.get(v_clean.lower(), v_clean)
        if canonical_v not in normalized_vendors:
            normalized_vendors.append(canonical_v)
            _add_provenance(
                provenance,
                f"{path_prefix}.vendors[{len(normalized_vendors)-1}]",
                canonical_v,
                v_clean,
                origin=_origin_for_raw(v_clean),
                source=ExtractionSource.HYBRID,
            )

    # Validate & normalize technologies
    normalized_technologies: list[str] = []
    for raw_tech in draft_entities.technologies:
        t_key = raw_tech.strip().lower()
        if not t_key:
            continue
        if t_key in _CANONICAL_TECH_MAP:
            canon_t = _CANONICAL_TECH_MAP[t_key]
            if canon_t not in normalized_technologies:
                normalized_technologies.append(canon_t)
                _add_provenance(
                    provenance,
                    f"{path_prefix}.technologies[{len(normalized_technologies)-1}]",
                    canon_t,
                    raw_tech,
                    origin=_origin_for_raw(raw_tech),
                    source=ExtractionSource.HYBRID,
                )
        else:
            unresolved.append(
                UnresolvedEntity(
                    entity_type="technology",
                    raw_value=raw_tech,
                    reason="unsupported_technology",
                    candidate_values=[],
                )
            )
            warnings.append(f"Unsupported technology '{raw_tech}' rejected from normalized entities.")

    # Validate & normalize node types
    normalized_node_types: list[str] = []
    for raw_nt in draft_entities.node_types:
        nt_key = re.sub(r"\s+", " ", raw_nt.strip()).lower()
        if not nt_key:
            continue
        if nt_key in _CANONICAL_NODE_TYPE_MAP:
            canon_nt = _CANONICAL_NODE_TYPE_MAP[nt_key]
            if canon_nt not in normalized_node_types:
                normalized_node_types.append(canon_nt)
                _add_provenance(
                    provenance,
                    f"{path_prefix}.node_types[{len(normalized_node_types)-1}]",
                    canon_nt,
                    raw_nt,
                    origin=_origin_for_raw(raw_nt),
                    source=ExtractionSource.HYBRID,
                )
        else:
            unresolved.append(
                UnresolvedEntity(
                    entity_type="node_type",
                    raw_value=raw_nt,
                    reason="unsupported_node_type",
                    candidate_values=[],
                )
            )
            warnings.append(f"Unsupported node_type '{raw_nt}' rejected from normalized entities.")

    # Validate report_candidates and report_codes against actual NETIQ catalog
    catalog = ReportSelector().get_catalog()
    valid_report_candidates: list[str] = []
    for rep_id in draft_entities.report_candidates:
        if rep_id in catalog:
            if rep_id not in valid_report_candidates:
                valid_report_candidates.append(rep_id)
        else:
            unresolved.append(
                UnresolvedEntity(
                    entity_type="report_candidate",
                    raw_value=rep_id,
                    reason="hallucinated_or_unknown_report_id",
                    candidate_values=[],
                )
            )
            warnings.append(f"Unknown report candidate '{rep_id}' rejected against catalog.")

    valid_catalog_codes = {
        str(entry.get("report_code"))
        for entry in catalog.values()
        if entry.get("report_code")
    }
    valid_report_codes: list[str] = []
    for rep_code in draft_entities.report_codes:
        if rep_code in valid_catalog_codes:
            if rep_code not in valid_report_codes:
                valid_report_codes.append(rep_code)
        else:
            unresolved.append(
                UnresolvedEntity(
                    entity_type="report_code",
                    raw_value=rep_code,
                    reason="hallucinated_or_unknown_report_code",
                    candidate_values=[],
                )
            )
            warnings.append(f"Unknown report code '{rep_code}' rejected against catalog.")

    # Validate limit safely
    limit = draft_entities.limit
    if limit is not None and limit <= 0:
        warnings.append(f"Draft contained non-positive limit '{limit}'; cleared.")
        unresolved.append(
            UnresolvedEntity(
                entity_type="limit",
                raw_value=str(limit),
                reason="non_positive_limit",
                candidate_values=[],
            )
        )
        limit = None

    entities = ExtractedEntities(
        circles=normalized_circles,
        domains=_dedupe_preserve_order(domains),
        requested_circle_scope=scope,
        vendors=normalized_vendors,
        technologies=normalized_technologies,
        technology_conjunction=draft_entities.technology_conjunction,
        node_types=normalized_node_types,
        network_elements=_dedupe_preserve_order(draft_entities.network_elements),
        report_candidates=valid_report_candidates,
        report_codes=valid_report_codes,
        site_ids=list(draft_entities.site_ids),
        node_ids=list(draft_entities.node_ids),
        cell_ids=list(draft_entities.cell_ids),
        link_ids=list(draft_entities.link_ids),
        ip_addresses=list(draft_entities.ip_addresses),
        statuses=_dedupe_preserve_order(draft_entities.statuses),
        severities=_dedupe_preserve_order(draft_entities.severities),
        filters=list(draft_entities.filters),
        group_by=_dedupe_preserve_order(draft_entities.group_by),
        metrics=_dedupe_preserve_order(draft_entities.metrics),
        sort_direction=draft_entities.sort_direction,
        sort_by=draft_entities.sort_by,
        limit=limit,
        time_range=draft_entities.time_range,
        export_format=draft_entities.export_format,
        comparison_dimension=draft_entities.comparison_dimension,
    )

    needs_clarification = bool(has_conflict or has_ambiguous)
    clarification_reason = None
    if has_conflict:
        clarification_reason = "Conflicting ALL and specific circle scope in draft."
    elif has_ambiguous:
        clarification_reason = "Ambiguous circle mention in draft requires clarification."

    return DraftNormalizationResult(
        entities=entities,
        unresolved_entities=unresolved,
        provenance=provenance,
        warnings=warnings,
        needs_clarification=needs_clarification,
        clarification_reason=clarification_reason,
    )


def normalize_intent_draft(
    draft: IntentExtractionDraft,
    *,
    original_question: str = "",
) -> DraftNormalizationResult:
    """Normalize top-level entities and each compound ``SubRequest`` independently."""
    top_result = normalize_draft_entities(
        draft.entities,
        original_question=original_question,
        path_prefix="entities",
    )

    sub_requests: list[SubRequest] = []
    all_unresolved = list(top_result.unresolved_entities)
    all_provenance = list(top_result.provenance)
    all_warnings = list(top_result.warnings)
    needs_clarification = top_result.needs_clarification
    clarification_reason = top_result.clarification_reason

    for idx, sub in enumerate(draft.sub_requests):
        sub_norm = normalize_draft_entities(
            sub.entities,
            original_question=sub.question_segment,
            path_prefix=f"sub_requests[{idx}].entities",
        )
        sub_requests.append(
            SubRequest(
                sub_request_id=sub.sub_request_id,
                intent=sub.intent,
                operations=list(sub.operations),
                entities=sub_norm.entities,
                question_segment=sub.question_segment,
            )
        )
        all_unresolved.extend(sub_norm.unresolved_entities)
        all_provenance.extend(sub_norm.provenance)
        all_warnings.extend(sub_norm.warnings)
        if sub_norm.needs_clarification:
            needs_clarification = True
            clarification_reason = clarification_reason or sub_norm.clarification_reason

    return DraftNormalizationResult(
        entities=top_result.entities,
        sub_requests=sub_requests,
        unresolved_entities=all_unresolved,
        provenance=all_provenance,
        warnings=all_warnings,
        needs_clarification=needs_clarification,
        clarification_reason=clarification_reason,
    )
