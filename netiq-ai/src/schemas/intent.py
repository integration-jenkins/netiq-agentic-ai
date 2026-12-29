"""Internal Pydantic v2 contracts for WBS 3.3 Intent Detection and Entity Extraction.

Architecture Role:
------------------
Defines strongly typed internal schemas representing the output of NETIQ natural-language
understanding. Separates untrusted LLM draft output (`IntentExtractionDraft`) from the
application-validated, normalized result (`IntentResult`).

Security & Domain Guarantees:
-----------------------------
1. Requested Scope vs. Authorization: `circles` and `requested_circle_scope` represent
   user-requested scope ONLY. Authenticated roles, permitted circles, and permission grants
   are strictly forbidden (`extra="forbid"`).
2. Canonical Geographic Circles: `ExtractedEntities.circles` accepts only the 23 verified
   NETIQ Java geographic circle codes (`CANONICAL_GEOGRAPHIC_CIRCLES`). Ambiguous (`UP`),
   unverified (`JH`), or domain pseudo-circles (`FTTH`, `WIRELINE`) are captured in
   `UnresolvedEntity` or `domains`.
3. Compound & Combined Preservation: `SubRequest` preserves distinct entity associations
   across comparison operands and combined knowledge+report questions.
4. Invariant Enforcement: Validates filter operator/value compatibility, date ordering,
   positive requested limits, circle-scope consistency, and clarification/failure states.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# ---------------------------------------------------------------------------
# Canonical NETIQ Geographic Circle Codes (from Java Circle enum)
# ---------------------------------------------------------------------------
CANONICAL_GEOGRAPHIC_CIRCLES: frozenset[str] = frozenset({
    "AP", "AS", "BR", "CN", "DL", "GJ", "HP", "HR",
    "JK", "KK", "KL", "KO", "MH", "MP", "MU", "NE",
    "OR", "PB", "RJ", "TN", "UE", "UW", "WB",
})


# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------
class IntentCategory(str, Enum):
    """High-level internal intent categories for NETIQ NLU."""
    REPORT = "REPORT"
    KNOWLEDGE = "KNOWLEDGE"
    COMBINED = "COMBINED"
    EXPORT = "EXPORT"
    GREETING_OR_HELP = "GREETING_OR_HELP"
    UNSUPPORTED = "UNSUPPORTED"


class RequestedOperation(str, Enum):
    """Typed operations requested by the user (multiple compatible ops allowed)."""
    LIST = "LIST"
    COUNT = "COUNT"
    GROUP_BY = "GROUP_BY"
    COMPARE = "COMPARE"
    TOP_N = "TOP_N"
    FILTER = "FILTER"
    SUMMARY = "SUMMARY"
    TREND = "TREND"
    DUPLICATE_ANALYSIS = "DUPLICATE_ANALYSIS"
    EXPLAIN = "EXPLAIN"
    EXPORT = "EXPORT"


class RequestedCircleScope(str, Enum):
    """User-requested geographic scope (never an authorization grant)."""
    UNSPECIFIED = "UNSPECIFIED"
    SPECIFIC = "SPECIFIC"
    ALL = "ALL"


class ExtractionSource(str, Enum):
    """Originating mechanism that produced an extraction or intent result."""
    DETERMINISTIC = "DETERMINISTIC"
    LLM = "LLM"
    HYBRID = "HYBRID"
    CONTEXT = "CONTEXT"


class EntityOrigin(str, Enum):
    """How a specific entity value was obtained."""
    EXPLICIT = "EXPLICIT"
    INFERRED = "INFERRED"
    INHERITED = "INHERITED"


class ExtractionStatus(str, Enum):
    """Processing outcome of the NLU understanding step."""
    SUCCESS = "SUCCESS"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    UNSUPPORTED = "UNSUPPORTED"
    FAILED = "FAILED"


class SortDirection(str, Enum):
    """Sort direction for ordered results."""
    ASC = "ASC"
    DESC = "DESC"


class TechnologyConjunction(str, Enum):
    """Logical conjunction semantics when multiple technologies are requested."""
    AND = "AND"
    OR = "OR"
    UNSPECIFIED = "UNSPECIFIED"


class FilterOperator(str, Enum):
    """Supported filter comparison operators."""
    EQ = "EQ"
    NEQ = "NEQ"
    IN = "IN"
    NOT_IN = "NOT_IN"
    CONTAINS = "CONTAINS"
    STARTS_WITH = "STARTS_WITH"
    GT = "GT"
    GTE = "GTE"
    LT = "LT"
    LTE = "LTE"
    BETWEEN = "BETWEEN"
    IS_NULL = "IS_NULL"
    IS_NOT_NULL = "IS_NOT_NULL"


FilterScalar = str | int | float | bool
FilterValue = FilterScalar | list[str | int | float] | None


# ---------------------------------------------------------------------------
# Nested Models
# ---------------------------------------------------------------------------
class EntityFilter(BaseModel):
    """Typed filter criterion requested by the user (independent of report support)."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    field: str = Field(..., min_length=1, description="Requested attribute or column name")
    operator: FilterOperator = Field(default=FilterOperator.EQ, description="Filter comparison operator")
    value: FilterValue = Field(default=None, description="Scalar or collection filter value")

    @model_validator(mode="after")
    def _validate_operator_value_compatibility(self) -> "EntityFilter":
        op = self.operator
        val = self.value

        if op in (FilterOperator.IS_NULL, FilterOperator.IS_NOT_NULL):
            if val is not None:
                raise ValueError(f"Operator '{op.value}' must not carry a literal filter value.")
            return self

        if op in (FilterOperator.IN, FilterOperator.NOT_IN):
            if not isinstance(val, list) or len(val) == 0:
                raise ValueError(f"Operator '{op.value}' requires a non-empty list value.")
            return self

        if op == FilterOperator.BETWEEN:
            if not isinstance(val, list) or len(val) != 2:
                raise ValueError("Operator 'BETWEEN' requires a 2-element [start, end] list value.")
            return self

        # Scalar operators
        if val is None or isinstance(val, list):
            raise ValueError(f"Operator '{op.value}' requires a single non-null scalar value.")
        return self


class TimeRange(BaseModel):
    """Requested time expression and optional explicit date/datetime boundaries."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    raw_expression: str = Field(..., min_length=1, description="Original user time phrase")
    start_date: date | None = Field(default=None, description="Explicit start date")
    end_date: date | None = Field(default=None, description="Explicit end date")
    start_datetime: datetime | None = Field(default=None, description="Explicit start timestamp")
    end_datetime: datetime | None = Field(default=None, description="Explicit end timestamp")
    relative_period: str | None = Field(default=None, description="Normalized relative period token (e.g. 'LAST_7_DAYS')")
    timezone: str | None = Field(default=None, description="Optional IANA timezone or offset")

    @model_validator(mode="after")
    def _validate_boundary_ordering(self) -> "TimeRange":
        if self.start_date is not None and self.end_date is not None:
            if self.start_date > self.end_date:
                raise ValueError(f"start_date ({self.start_date}) cannot be after end_date ({self.end_date}).")
        if self.start_datetime is not None and self.end_datetime is not None:
            if self.start_datetime > self.end_datetime:
                raise ValueError(f"start_datetime ({self.start_datetime}) cannot be after end_datetime ({self.end_datetime}).")
        return self


class EntityProvenance(BaseModel):
    """Lightweight audit record of how an entity value was extracted."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    entity_path: str = Field(..., min_length=1, description="Target field path (e.g. 'entities.circles[0]')")
    normalized_value: str | int | float | bool | list[str] | None = Field(
        default=None, description="Canonical normalized value"
    )
    original_text: str = Field(..., min_length=1, description="Raw substring from the user query")
    origin: EntityOrigin = Field(..., description="EXPLICIT, INFERRED, or INHERITED")
    extraction_source: ExtractionSource = Field(..., description="DETERMINISTIC, LLM, HYBRID, or CONTEXT")


class UnresolvedEntity(BaseModel):
    """Captures an entity mention that could not be safely normalized."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    entity_type: str = Field(..., min_length=1, description="Entity category (e.g. 'circle', 'vendor', 'report_code')")
    raw_value: str = Field(..., min_length=1, description="Original unnormalized user text")
    reason: str = Field(..., min_length=1, description="Why normalization failed or remained ambiguous")
    candidate_values: list[str] = Field(default_factory=list, description="Possible canonical candidates if known")


class FollowUpContext(BaseModel):
    """Contextual understanding for multi-turn follow-up queries (not session storage)."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    is_followup: bool = Field(default=False, description="True if query builds on prior conversation turn")
    requires_previous_context: bool = Field(default=False, description="True if previous report/result context is needed")
    inherited_fields: list[str] = Field(default_factory=list, description="Entity fields carried over from previous turn")
    overridden_fields: list[str] = Field(default_factory=list, description="Entity fields replaced in this turn")
    removed_fields: list[str] = Field(default_factory=list, description="Entity fields explicitly cleared in this turn")
    referenced_result_id: str | None = Field(
        default=None,
        description="Server-validated result ID referenced by follow-up (never populated by LLM)"
    )


# ---------------------------------------------------------------------------
# Entity Containers: Draft (LLM-facing) vs Validated (Application-facing)
# ---------------------------------------------------------------------------
class _BaseExtractedEntities(BaseModel):
    """Shared entity fields reused across draft and validated layers."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    domains: list[str] = Field(default_factory=list, description="NETIQ domains (e.g. RAN, MW, FTTH, Wireline, AI)")
    requested_circle_scope: RequestedCircleScope = Field(
        default=RequestedCircleScope.UNSPECIFIED,
        description="Requested geographic scope (UNSPECIFIED, SPECIFIC, ALL)"
    )
    vendors: list[str] = Field(default_factory=list, description="Requested equipment vendors")
    technologies: list[str] = Field(default_factory=list, description="Requested technologies (2G, 4G, 5G, MW, UBR, FTTH)")
    technology_conjunction: TechnologyConjunction = Field(
        default=TechnologyConjunction.UNSPECIFIED,
        description="Logical conjunction for multiple technologies (AND, OR, UNSPECIFIED)"
    )
    node_types: list[str] = Field(default_factory=list, description="Requested node types (e.g. eNodeB, gNodeB, BTS, OLT)")
    network_elements: list[str] = Field(default_factory=list, description="Network element nouns (Cell, Node, Site, Port, Link)")
    report_candidates: list[str] = Field(default_factory=list, description="Matched catalog report IDs")
    report_codes: list[str] = Field(default_factory=list, description="Matched catalog report codes")
    site_ids: list[str] = Field(default_factory=list, description="Case-preserved site identifiers")
    node_ids: list[str] = Field(default_factory=list, description="Case-preserved node identifiers")
    cell_ids: list[str] = Field(default_factory=list, description="Case-preserved cell identifiers")
    link_ids: list[str] = Field(default_factory=list, description="Case-preserved link identifiers")
    ip_addresses: list[str] = Field(default_factory=list, description="IPv4/IPv6 addresses")
    statuses: list[str] = Field(default_factory=list, description="Operational statuses (UP, DOWN, ACTIVE, etc.)")
    severities: list[str] = Field(default_factory=list, description="Alarm/audit severities")
    filters: list[EntityFilter] = Field(default_factory=list, description="Structured filter criteria")
    group_by: list[str] = Field(default_factory=list, description="Grouping dimensions")
    metrics: list[str] = Field(default_factory=list, description="Requested aggregation metrics")
    sort_direction: SortDirection | None = Field(default=None, description="Requested sort direction")
    sort_by: str | None = Field(default=None, description="Requested sort field")
    limit: int | None = Field(default=None, gt=0, description="User-requested row limit (distinct from API page size)")
    time_range: TimeRange | None = Field(default=None, description="Requested time range")
    export_format: Literal["XLSX"] | None = Field(default=None, description="Requested export format")
    comparison_dimension: str | None = Field(default=None, description="Dimension being compared (circle, vendor, etc.)")


class DraftExtractedEntities(_BaseExtractedEntities):
    """Untrusted LLM-facing entity container permitting raw unnormalized circle strings."""
    circles: list[str] = Field(default_factory=list, description="Raw circle names or codes inferred from text")

    @field_validator("*", mode="before")
    @classmethod
    def _drop_empty_text(cls, value: Any) -> Any:
        """The model sent circles=[""] for "how many circle data present": the question ended in an error (29 Dec)."""
        return [v for v in value if not (isinstance(v, str) and not v.strip())] if isinstance(value, list) else value


class ExtractedEntities(_BaseExtractedEntities):
    """Normalized, validated entity container enforcing canonical geographic circle invariants."""
    circles: list[str] = Field(default_factory=list, description="Canonical 2-letter NETIQ geographic circle codes")

    @field_validator("circles")
    @classmethod
    def _validate_canonical_circles(cls, v: list[str]) -> list[str]:
        for code in v:
            if code not in CANONICAL_GEOGRAPHIC_CIRCLES:
                raise ValueError(
                    f"Invalid canonical geographic circle code '{code}'. "
                    "Ambiguous ('UP'), unverified ('JH'), or domain pseudo-circles ('FTTH', 'WIRELINE') "
                    "must be recorded in unresolved_entities or domains instead."
                )
        return v

    @model_validator(mode="after")
    def _validate_circle_scope_invariants(self) -> "ExtractedEntities":
        if self.requested_circle_scope == RequestedCircleScope.SPECIFIC and len(self.circles) == 0:
            raise ValueError("RequestedCircleScope.SPECIFIC requires at least one canonical circle code in 'circles'.")
        if self.requested_circle_scope == RequestedCircleScope.ALL and len(self.circles) > 0:
            raise ValueError("RequestedCircleScope.ALL cannot simultaneously specify specific geographic circles.")
        if self.requested_circle_scope == RequestedCircleScope.UNSPECIFIED and len(self.circles) > 0:
            raise ValueError("RequestedCircleScope.UNSPECIFIED cannot contain geographic circles; use SPECIFIC.")
        return self


# ---------------------------------------------------------------------------
# Sub-Request Models (Compound Comparisons & Combined Knowledge+Report)
# ---------------------------------------------------------------------------
class DraftSubRequest(BaseModel):
    """Untrusted LLM sub-request preserving per-operand entity associations."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    sub_request_id: str = Field(..., min_length=1)
    intent: IntentCategory
    operations: list[RequestedOperation] = Field(default_factory=list)
    entities: DraftExtractedEntities = Field(default_factory=DraftExtractedEntities)
    question_segment: str = Field(..., min_length=1)


class SubRequest(BaseModel):
    """Validated sub-request preserving distinct entity associations."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    sub_request_id: str = Field(..., min_length=1)
    intent: IntentCategory
    operations: list[RequestedOperation] = Field(default_factory=list)
    entities: ExtractedEntities = Field(default_factory=ExtractedEntities)
    question_segment: str = Field(..., min_length=1)


# ---------------------------------------------------------------------------
# Top-Level Contracts: LLM Draft vs Final Validated IntentResult
# ---------------------------------------------------------------------------
class IntentExtractionDraft(BaseModel):
    """Model-facing structured output schema for Ollama JSON-Schema inference.

    Contains only fields that an LLM can legitimately infer from user text.
    Server-owned fields (provenance, auth, session IDs, result IDs) are excluded
    and any extra fields are strictly rejected.
    """
    model_config = ConfigDict(frozen=True, extra="forbid")

    intent: IntentCategory
    operations: list[RequestedOperation] = Field(default_factory=list)
    entities: DraftExtractedEntities = Field(default_factory=DraftExtractedEntities)
    sub_requests: list[DraftSubRequest] = Field(default_factory=list)
    is_followup: bool = False
    requires_previous_context: bool = False
    unresolved_terms: list[str] = Field(default_factory=list)
    needs_clarification: bool = False
    clarification_question: str | None = None
    unsupported_reason: str | None = None
    confidence: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Optional non-authoritative model confidence; never used for authorization or sole acceptance.",
    )


class IntentResult(BaseModel):
    """Final validated internal NLU contract consumed by ChatService / OrchestrationPlanner."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    original_question: str = Field(..., min_length=1, description="Original unmodified user question")
    intent: IntentCategory | None = Field(
        default=None,
        description="Classified intent category (None only when extraction_status == FAILED)"
    )
    operations: list[RequestedOperation] = Field(default_factory=list)
    entities: ExtractedEntities = Field(default_factory=ExtractedEntities)
    sub_requests: list[SubRequest] = Field(default_factory=list)
    followup_context: FollowUpContext = Field(default_factory=FollowUpContext)
    extraction_status: ExtractionStatus = Field(default=ExtractionStatus.SUCCESS)
    needs_clarification: bool = Field(default=False)
    clarification_question: str | None = Field(default=None)
    unresolved_entities: list[UnresolvedEntity] = Field(default_factory=list)
    unsupported_reason: str | None = Field(default=None)
    extraction_source: ExtractionSource = Field(default=ExtractionSource.DETERMINISTIC)
    provenance: list[EntityProvenance] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_result_invariants(self) -> "IntentResult":
        status = self.extraction_status

        if status == ExtractionStatus.FAILED:
            if self.intent is not None:
                raise ValueError("A FAILED extraction must not retain a routable business intent (intent must be None).")
            if self.needs_clarification:
                raise ValueError("A FAILED extraction cannot simultaneously have needs_clarification=True.")
            return self

        if self.intent is None and status != ExtractionStatus.NEEDS_CLARIFICATION:
            raise ValueError(f"ExtractionStatus.{status.value} requires a non-null 'intent'.")

        if status == ExtractionStatus.NEEDS_CLARIFICATION:
            if not self.needs_clarification:
                object.__setattr__(self, "needs_clarification", True)
            if not (self.clarification_question and self.clarification_question.strip()):
                raise ValueError("ExtractionStatus.NEEDS_CLARIFICATION requires a non-empty 'clarification_question'.")
        elif self.needs_clarification:
            raise ValueError("needs_clarification=True is only valid when extraction_status == NEEDS_CLARIFICATION.")

        if self.intent == IntentCategory.UNSUPPORTED and status == ExtractionStatus.SUCCESS:
            raise ValueError("IntentCategory.UNSUPPORTED cannot have ExtractionStatus.SUCCESS.")

        if status == ExtractionStatus.SUCCESS and any(
            u.entity_type in {"circle", "circle_scope", "circle_exclusion"}
            for u in self.unresolved_entities
        ):
            raise ValueError("Unresolved geographic requirements cannot have ExtractionStatus.SUCCESS.")

        if status == ExtractionStatus.UNSUPPORTED:
            if self.intent != IntentCategory.UNSUPPORTED:
                raise ValueError("ExtractionStatus.UNSUPPORTED requires intent == IntentCategory.UNSUPPORTED.")
            if not (self.unsupported_reason and self.unsupported_reason.strip()):
                raise ValueError("ExtractionStatus.UNSUPPORTED requires a non-empty 'unsupported_reason'.")

        if self.intent == IntentCategory.COMBINED and status == ExtractionStatus.SUCCESS:
            if len(self.sub_requests) < 2:
                raise ValueError("IntentCategory.COMBINED with SUCCESS status requires at least 2 sub_requests.")

        return self
