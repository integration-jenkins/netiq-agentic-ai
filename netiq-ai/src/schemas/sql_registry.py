"""Strongly typed Pydantic v2 contracts for NETIQ SQL schema registry, readiness, and query planning.

Separates physical Oracle metadata, access classification, deployment verification,
business terminology, approved join relationships, and runtime SQL query plans.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AccessClassification(str, Enum):
    ALLOW = "Allow"
    ALLOW_REPORT_VIEW = "Allow (report view)"
    ALLOW_REFERENCE = "Allow (reference)"
    REVIEW = "Review"
    DENY = "Deny"
    NOT_NEEDED = "Not needed"


class CircleScopeStrategy(str, Enum):
    CIRCLE = "CIRCLE"
    CIRCLE_ID = "CIRCLE_ID"
    DERIVED_SITE_ID_SUFFIX = "DERIVED_SITE_ID_SUFFIX"
    REFERENCE_PUBLIC = "REFERENCE_PUBLIC"
    RELATIONSHIP_DERIVED = "RELATIONSHIP_DERIVED"
    NONE = "NONE"


class DomainReadinessStatus(str, Enum):
    READY = "READY"
    METADATA_PENDING = "DOMAIN_METADATA_PENDING"


class SchemaReadinessStatus(str, Enum):
    READY = "READY"
    PARTIAL = "PARTIAL"
    INSUFFICIENT_SCHEMA = "INSUFFICIENT_SCHEMA"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    UNSUPPORTED = "UNSUPPORTED"
    UNAUTHORIZED = "UNAUTHORIZED"
    DOMAIN_METADATA_PENDING = "DOMAIN_METADATA_PENDING"


class SQLGenerationStatus(str, Enum):
    SUCCESS = "SUCCESS"
    READY_DETERMINISTIC = "SUCCESS"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    INSUFFICIENT_SCHEMA = "INSUFFICIENT_SCHEMA"
    UNSUPPORTED = "UNSUPPORTED"
    UNAUTHORIZED = "UNAUTHORIZED"
    DOMAIN_METADATA_PENDING = "DOMAIN_METADATA_PENDING"
    GUARD_REJECTED = "GUARD_REJECTED"
    FAILED = "FAILED"


class SchemaColumnInfo(BaseModel):
    """Physical Oracle column combined with optional report UI/DTO/business metadata."""

    model_config = ConfigDict(frozen=True)

    name: str
    data_type: str
    raw_type: str = ""
    nullable: bool = True
    position: int = 0
    is_primary_key: bool = False
    is_pii_like: bool = False
    comment: str | None = None
    ui_label: str | None = None
    dto_accessor: str | None = None
    business_meaning: str | None = None
    business_synonyms: tuple[str, ...] = ()
    supported_operators: tuple[str, ...] = ("=", "!=", "IN", "NOT IN", "IS NULL", "IS NOT NULL")
    supported_aggregations: tuple[str, ...] = ("COUNT", "COUNT_DISTINCT")
    allowed_values: tuple[str, ...] = ()
    source_reference: str | None = None
    sql_eligible: bool = False


class ApprovedRelationship(BaseModel):
    """Verified physical join path between two SQL-eligible database objects."""

    model_config = ConfigDict(frozen=True)

    relationship_id: str
    left_object: str
    left_column: str
    right_object: str
    right_column: str
    join_type: str = "INNER"
    cardinality: str = "MANY_TO_ONE"
    business_purpose: str
    same_circle: bool = False  # joined by a node's name, which another circle can have too: the circles must match as well
    circle_scope_rule: str = "Both sides must satisfy authorized circle scope where applicable."
    expected_grain: str = ""
    deduplication_note: str | None = None
    evidence: str = "data_model.json / schema_map.json"
    approved: bool = True


class DatabaseObjectMetadata(BaseModel):
    """Unified metadata record for one Oracle table, view, or materialized view."""

    model_config = ConfigDict(frozen=True)

    name: str
    domain: str
    object_type: str
    business_description: str = ""
    access_classification: AccessClassification
    access_reason: str = ""
    in_deployed_schema: bool = False
    schema_documented: bool = True
    business_mapped: bool = False
    access_approved: bool = False
    deployment_verified: bool = False
    sql_eligible: bool = False
    primary_key: tuple[str, ...] = ()
    business_identity_key: tuple[str, ...] = ()
    columns: dict[str, SchemaColumnInfo] = Field(default_factory=dict)
    foreign_keys: tuple[str, ...] = ()
    circle_scope_strategy: CircleScopeStrategy = CircleScopeStrategy.NONE
    current_record_predicate: str | None = None
    report_associations: tuple[str, ...] = ()
    source_provenance: str | None = None
    metadata_version: str = "2026-12-18"

    @property
    def column_names(self) -> set[str]:
        return set(self.columns.keys())


class SemanticFieldMapping(BaseModel):
    """Report/domain-scoped mapping from a business term to a physical Oracle column."""

    model_config = ConfigDict(frozen=True)

    term: str
    synonyms: tuple[str, ...] = ()
    domain: str = "RAN"
    report_scope: str = "*"  # '*' for domain-wide or specific report code / object name
    object_name: str
    column_name: str
    ui_label: str | None = None
    dto_accessor: str | None = None
    note: str | None = None


class BusinessRuleDefinition(BaseModel):
    """Deterministic SQL business rule grounded in NETIQ metadata."""

    model_config = ConfigDict(frozen=True)

    rule_id: str
    domain: str
    title: str
    description: str
    sql_pattern: str
    applies_to_objects: tuple[str, ...] = ()


class MetadataReconciliationReport(BaseModel):
    """Programmatic reconciliation summary across data_model, schema_map, and reports_mapping."""

    model_config = ConfigDict(frozen=True)

    metadata_version: str
    total_objects: int
    object_type_counts: dict[str, int]
    total_columns: int
    access_counts: dict[str, int]
    deployed_allow_objects: int
    undeployed_allow_objects: tuple[str, ...]
    sql_eligible_objects: int
    blocked_no_circle_strategy: tuple[str, ...]
    reports_count: int
    report_domain_counts: dict[str, int]
    objects_in_data_model_missing_in_schema_map: tuple[str, ...] = ()
    objects_in_schema_map_missing_in_data_model: tuple[str, ...] = ()
    review_objects_noted_in_docs: tuple[str, ...] = ()
    unresolved_mapping_gaps: tuple[str, ...] = ()


class SchemaReadinessResult(BaseModel):
    """Output of Phase 8 schema readiness & focused schema selection."""

    model_config = ConfigDict(frozen=True)

    status: SchemaReadinessStatus
    domain: str | None = None
    report_id: str | None = None
    selected_objects: tuple[str, ...] = ()
    selected_columns: dict[str, tuple[str, ...]] = Field(default_factory=dict)
    approved_relationships: tuple[ApprovedRelationship, ...] = ()
    required_business_rules: tuple[BusinessRuleDefinition, ...] = ()
    missing_objects: tuple[str, ...] = ()
    missing_fields: tuple[str, ...] = ()
    missing_rules: tuple[str, ...] = ()
    clarification_question: str | None = None
    reason: str = ""
    focused_schema_ddl: str = ""


class SQLFilterSpec(BaseModel):
    """Structured filter predicate for deterministic/planned Oracle SQL."""

    model_config = ConfigDict(frozen=True)

    object_name: str
    column_name: str
    operator: str
    bind_name: str | None = None
    value: Any = None
    raw_expression: str | None = None


class SQLQueryPlan(BaseModel):
    """Typed intermediate SQL query plan before Oracle SQL generation/compilation."""

    model_config = ConfigDict(frozen=True)

    request_id: str
    domain: str
    report_id: str | None = None
    operations: tuple[str, ...] = ()
    database_objects: tuple[str, ...] = ()
    projection_columns: tuple[tuple[str, str, str | None], ...] = ()  # (object, column, alias)
    filters: tuple[SQLFilterSpec, ...] = ()
    aggregations: tuple[str, ...] = ()
    distinct_identity: str | None = None
    group_by: tuple[tuple[str, str], ...] = ()  # (object, column)
    approved_joins: tuple[ApprovedRelationship, ...] = ()
    order_by: tuple[tuple[str, str], ...] = ()  # (expr_or_col, ASC|DESC)
    requested_limit: int | None = None
    effective_row_limit: int = 100
    effective_circle_scope: tuple[str, ...] = ()  # empty tuple means ALL circles authorized
    required_business_rules: tuple[str, ...] = ()
    mapping_evidence: tuple[str, ...] = ()
    metadata_version: str = "2026-12-18"
    readiness_status: SchemaReadinessStatus = SchemaReadinessStatus.READY


class SQLPerformanceProfile(BaseModel):
    """Granular stage-by-stage latency and token metrics across the SQL Agent lifecycle."""

    model_config = ConfigDict(frozen=True)

    correlation_id: str | None = None
    intent_detection_ms: float = 0.0
    registry_access_ms: float = 0.0
    readiness_validation_ms: float = 0.0
    schema_selection_ms: float = 0.0
    sql_planning_ms: float = 0.0
    cache_lookup_ms: float = 0.0
    deterministic_compile_ms: float = 0.0
    llm_queue_wait_ms: float = 0.0
    model_load_ms: float = 0.0
    prompt_eval_ms: float = 0.0
    token_generation_ms: float = 0.0
    sql_validation_ms: float = 0.0
    circle_enforcement_ms: float = 0.0
    sql_repair_ms: float = 0.0
    oracle_connect_ms: float = 0.0
    privilege_check_ms: float = 0.0
    sql_execution_ms: float = 0.0
    result_fetch_ms: float = 0.0
    response_composition_ms: float = 0.0
    generation_total_ms: float = 0.0
    execution_total_ms: float = 0.0
    end_to_end_ms: float = 0.0
    cache_hit: bool = False
    prompt_tokens: int = 0
    output_tokens: int = 0


class SQLAgentResult(BaseModel):
    """Structured output of SQLAgent.generate() / SQLAgent.run()."""

    model_config = ConfigDict(frozen=True)

    status: SQLGenerationStatus
    question: str
    resolved_domain: str | None = None
    resolved_report: str | None = None
    readiness: SchemaReadinessResult
    query_plan: SQLQueryPlan | None = None
    generation_path: str = "NONE"  # DETERMINISTIC | LLM | CACHE | NONE
    generated_sql: str | None = None
    final_sql: str | None = None
    bind_parameters: dict[str, Any] = Field(default_factory=dict)
    validation_status: str = "NOT_GENERATED"
    validation_error: str | None = None
    clarification_question: str | None = None
    model_used: str | None = None
    llm_invoked: bool = False
    repair_attempts: int = 0
    cache_hit: bool = False
    generation_latency_ms: int = 0
    execution_latency_ms: int = 0
    total_latency_ms: int = 0
    live_execution: bool = False
    # Steps 8-10 (SQLAgent.run): the read-only run on Oracle, only while LIVE_SQL_EXECUTION_ENABLED is on
    execution_status: str = "NOT_RUN"  # NOT_RUN | EXECUTION_OFF | EXECUTED | FAILED
    execution_error: str | None = None  # the database's own words, for the log: never shown to the user
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    truncated: bool = False  # Oracle had more rows than the row limit
    answer: str | None = None  # the plain reply: what the rows show, or why nothing ran
    performance: SQLPerformanceProfile | None = None
