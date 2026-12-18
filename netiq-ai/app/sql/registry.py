"""Unified Schema Registry and metadata reconciliation for NETIQ SQL Agent.

Loads and reconciles:
- docs/data-model/for-sql-agent/data_model.json
- docs/data-model/team-mapping/schema_map.json
- docs/data-model/team-mapping/table_mapping.json
- docs/data-model/team-mapping/source_manifest.json
- docs/data-model/for-sql-agent/reports_mapping.json
- configs/sql_domains/*.yaml (extensible domain business metadata)
"""

from __future__ import annotations

import json
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from src.schemas.sql_registry import (
    AccessClassification,
    ApprovedRelationship,
    BusinessRuleDefinition,
    CircleScopeStrategy,
    DatabaseObjectMetadata,
    DomainReadinessStatus,
    MetadataReconciliationReport,
    SchemaColumnInfo,
    SemanticFieldMapping,
)
from src.settings.env import settings

_ALLOW_CLASSIFICATIONS = {
    AccessClassification.ALLOW,
    AccessClassification.ALLOW_REPORT_VIEW,
    AccessClassification.ALLOW_REFERENCE,
}

_CURRENT_ROW_TABLES = {
    "NODE_DATA",
    "SITE_DATA",
    "CELL4G_DATA",
    "CELL5G_DATA",
    "CELLS_2G",
    "BOARD_DATA",
    "CABINET_DATA",
    "IP_DATA",
    "CORE_IP_DATA",
}

_REVIEW_OBJECTS_IN_DOCS = (
    "NODE_DUPLICATE_SUMMARY",
    "CELL2G_DUPLICATE_SUMMARY",
    "CELL4G_DUPLICATE_SUMMARY",
    "CELL5G_DUPLICATE_SUMMARY",
    "IP_AUDIT_REPORT_MV",
    "SITE_ID_VALIDATION_VIEW",
    "NODE_VIEW",
)


class RegistryLoadError(RuntimeError):
    """Raised when security-critical SQL metadata is missing or malformed."""


class UnifiedSchemaRegistry:
    """Cached, immutable runtime registry of NETIQ Oracle objects, relationships, and rules."""

    def __init__(
        self,
        *,
        objects: dict[str, DatabaseObjectMetadata],
        relationships: tuple[ApprovedRelationship, ...],
        semantic_mappings: tuple[SemanticFieldMapping, ...],
        business_rules: tuple[BusinessRuleDefinition, ...],
        unresolved_fields: dict[str, str],
        pending_domains: dict[str, str],
        report_to_objects: dict[str, tuple[str, ...]],
        reconciliation: MetadataReconciliationReport,
    ) -> None:
        self._objects = objects
        self._relationships = relationships
        self._semantic_mappings = semantic_mappings
        self._business_rules = business_rules
        self._unresolved_fields = unresolved_fields
        self._pending_domains = pending_domains
        self._report_to_objects = report_to_objects
        self._reconciliation = reconciliation

    @property
    def objects(self) -> dict[str, DatabaseObjectMetadata]:
        return self._objects

    @property
    def reconciliation(self) -> MetadataReconciliationReport:
        return self._reconciliation

    @property
    def relationships(self) -> tuple[ApprovedRelationship, ...]:
        return self._relationships

    @property
    def semantic_mappings(self) -> tuple[SemanticFieldMapping, ...]:
        return self._semantic_mappings

    @property
    def business_rules(self) -> tuple[BusinessRuleDefinition, ...]:
        return self._business_rules

    @property
    def unresolved_fields(self) -> dict[str, str]:
        return self._unresolved_fields

    @property
    def pending_domains(self) -> dict[str, str]:
        return self._pending_domains

    @property
    def report_to_objects(self) -> dict[str, tuple[str, ...]]:
        return self._report_to_objects

    def get_object(self, name: str) -> DatabaseObjectMetadata | None:
        return self._objects.get(name.upper())

    def get_sql_eligible_objects(self) -> dict[str, DatabaseObjectMetadata]:
        return {k: v for k, v in self._objects.items() if v.sql_eligible}

    def get_domain_readiness(self, domain: str | None) -> tuple[DomainReadinessStatus, str]:
        if not domain:
            return DomainReadinessStatus.READY, "Domain not restricted."
        norm = domain.strip()
        for pending_key, reason in self._pending_domains.items():
            if pending_key.lower() == norm.lower() or pending_key.lower() in norm.lower():
                return DomainReadinessStatus.METADATA_PENDING, reason
        return DomainReadinessStatus.READY, f"Domain '{domain}' metadata is ready."

    def build_allowlist_mapping(self) -> dict[str, list[str]]:
        """Build sorted table -> sorted approved physical columns for sql_allowlist.yaml."""
        eligible = self.get_sql_eligible_objects()
        return {
            name: sorted(obj.column_names)
            for name, obj in sorted(eligible.items())
        }

    def build_circle_strategies(self) -> dict[str, CircleScopeStrategy]:
        return {
            name: obj.circle_scope_strategy
            for name, obj in self.get_sql_eligible_objects().items()
        }

    def find_relationship(self, obj_a: str, obj_b: str) -> ApprovedRelationship | None:
        a, b = obj_a.upper(), obj_b.upper()
        for rel in self._relationships:
            if not rel.approved:
                continue
            if (rel.left_object == a and rel.right_object == b) or (
                rel.left_object == b and rel.right_object == a
            ):
                return rel
        return None


def _determine_circle_strategy(
    obj_name: str,
    area: str,
    access: AccessClassification,
    col_names: set[str],
) -> CircleScopeStrategy:
    if access == AccessClassification.ALLOW_REFERENCE and "CIRCLE" not in col_names and "CIRCLE_ID" not in col_names:
        return CircleScopeStrategy.REFERENCE_PUBLIC
    if area == "Wireline" and "SITE_ID" in col_names:
        return CircleScopeStrategy.DERIVED_SITE_ID_SUFFIX
    if "CIRCLE" in col_names:
        return CircleScopeStrategy.CIRCLE
    if "CIRCLE_ID" in col_names:
        return CircleScopeStrategy.CIRCLE_ID
    return CircleScopeStrategy.NONE


def _load_json_required(path: Path) -> Any:
    if not path.is_file():
        raise RegistryLoadError(f"Required metadata file missing: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RegistryLoadError(f"Malformed metadata JSON in {path}: {exc}") from exc


def build_unified_schema_registry(project_root: Path | None = None) -> UnifiedSchemaRegistry:
    """Load, validate, and reconcile all NETIQ SQL metadata into an immutable registry."""
    root = project_root or settings.project_root
    dm_path = root / "docs" / "data-model" / "for-sql-agent" / "data_model.json"
    rm_path = root / "docs" / "data-model" / "for-sql-agent" / "reports_mapping.json"
    sm_path = root / "docs" / "data-model" / "team-mapping" / "schema_map.json"
    tm_path = root / "docs" / "data-model" / "team-mapping" / "table_mapping.json"
    sf_path = root / "docs" / "data-model" / "team-mapping" / "source_manifest.json"

    dm = _load_json_required(dm_path)
    sm = _load_json_required(sm_path)
    rm = _load_json_required(rm_path)
    tm = _load_json_required(tm_path) if tm_path.is_file() else {}
    sf = _load_json_required(sf_path) if sf_path.is_file() else {}

    if not isinstance(dm.get("objects"), list) or not isinstance(sm.get("tables"), dict):
        raise RegistryLoadError("data_model.json or schema_map.json missing expected root keys.")

    # Load domain configs (RAN + pending domains)
    domains_dir = root / "configs" / "sql_domains"
    semantic_mappings: list[SemanticFieldMapping] = []
    relationships: list[ApprovedRelationship] = []
    business_rules: list[BusinessRuleDefinition] = []
    unresolved_fields: dict[str, str] = {}
    pending_domains: dict[str, str] = {}

    if domains_dir.is_dir():
        for yaml_file in sorted(domains_dir.glob("*.yaml")):
            data = yaml.safe_load(yaml_file.read_text(encoding="utf-8")) or {}
            if "pending_domains" in data:
                for d_name, info in (data.get("pending_domains") or {}).items():
                    pending_domains[str(d_name)] = str((info or {}).get("reason", "Domain metadata pending."))
                continue
            domain_name = str(data.get("domain", "RAN"))
            for item in data.get("semantic_mappings") or []:
                semantic_mappings.append(
                    SemanticFieldMapping(
                        term=str(item["term"]).lower(),
                        synonyms=tuple(str(s).lower() for s in item.get("synonyms") or []),
                        domain=domain_name,
                        report_scope=str(item.get("report_scope", "*")),
                        object_name=str(item["object_name"]).upper(),
                        column_name=str(item["column_name"]).upper(),
                        ui_label=item.get("ui_label"),
                        dto_accessor=item.get("dto_accessor"),
                        note=item.get("note"),
                    )
                )
            for rel in data.get("approved_relationships") or []:
                relationships.append(ApprovedRelationship(**rel))
            for rule in data.get("business_rules") or []:
                business_rules.append(
                    BusinessRuleDefinition(
                        rule_id=str(rule["rule_id"]),
                        domain=domain_name,
                        title=str(rule["title"]),
                        description=str(rule["description"]),
                        sql_pattern=str(rule["sql_pattern"]),
                        applies_to_objects=tuple(str(x).upper() for x in rule.get("applies_to_objects") or []),
                    )
                )
            for uf in data.get("unresolved_fields") or []:
                unresolved_fields[str(uf["term"]).lower()] = str(uf["reason"])

    # Map reports -> source objects
    report_to_objects: dict[str, tuple[str, ...]] = {}
    object_to_reports: dict[str, list[str]] = {}
    for rep in rm.get("reports") or []:
        code = str(rep.get("code") or rep.get("name") or "")
        sources = tuple(str(s).upper() for s in rep.get("sources") or [])
        if code and code != "Not established":
            report_to_objects[code] = sources
        for src in sources:
            object_to_reports.setdefault(src, []).append(str(rep.get("name") or code))

    sm_tables: dict[str, Any] = sm["tables"]
    dm_by_name = {str(o["name"]).upper(): o for o in dm["objects"]}
    dm_names = set(dm_by_name.keys())
    sm_names = {k.upper() for k in sm_tables.keys()}

    missing_in_sm = tuple(sorted(dm_names - sm_names))
    missing_in_dm = tuple(sorted(sm_names - dm_names))

    # Build semantic lookup by (object, column)
    sem_by_col: dict[tuple[str, str], SemanticFieldMapping] = {
        (m.object_name, m.column_name): m for m in semantic_mappings
    }

    objects: dict[str, DatabaseObjectMetadata] = {}
    type_counts: Counter[str] = Counter()
    access_counts: Counter[str] = Counter()
    total_cols = 0
    deployed_allow = 0
    undeployed_allow: list[str] = []
    blocked_no_circle: list[str] = []

    # Tables that get the current-rows filter: the RAN list plus every domain file's "Current rows only" rule (mw.yaml)
    current_row_tables = _CURRENT_ROW_TABLES | {
        o for r in business_rules if "current rows" in r.title.lower() for o in r.applies_to_objects}
    for obj_name, raw_obj in sorted(dm_by_name.items()):
        obj_type = str(raw_obj.get("type", "Table"))
        area = str(raw_obj.get("area", "Unknown"))
        access = AccessClassification(raw_obj["access"])
        in_deployed = bool(raw_obj.get("in_deployed_schema", False))
        type_counts[obj_type] += 1
        access_counts[access.value] += 1

        raw_sm = sm_tables.get(obj_name, {})
        raw_cols = raw_sm.get("columns") or []
        total_cols += len(raw_cols)
        col_names = {str(c["name"]).upper() for c in raw_cols}

        circle_strategy = _determine_circle_strategy(obj_name, area, access, col_names)
        is_allow = access in _ALLOW_CLASSIFICATIONS
        if is_allow:
            if in_deployed:
                deployed_allow += 1
            else:
                undeployed_allow.append(obj_name)

        sql_eligible = is_allow and in_deployed and circle_strategy != CircleScopeStrategy.NONE
        if is_allow and in_deployed and circle_strategy == CircleScopeStrategy.NONE:
            blocked_no_circle.append(obj_name)

        columns_dict: dict[str, SchemaColumnInfo] = {}
        for c in raw_cols:
            cname = str(c["name"]).upper()
            sem = sem_by_col.get((obj_name, cname))
            columns_dict[cname] = SchemaColumnInfo(
                name=cname,
                data_type=str(c.get("type") or "VARCHAR2"),
                raw_type=str(c.get("raw_type") or ""),
                nullable=bool(c.get("nullable", True)),
                position=int(c.get("position", 0)),
                is_primary_key=bool(c.get("is_primary_key", False)),
                is_pii_like=bool(c.get("is_pii_like", False)),
                comment=c.get("comment"),
                ui_label=sem.ui_label if sem else None,
                dto_accessor=sem.dto_accessor if sem else None,
                business_meaning=sem.note if sem else None,
                business_synonyms=sem.synonyms if sem else (),
                source_reference=str(raw_obj.get("sql_source") or "schema_map.json"),
                sql_eligible=sql_eligible,
            )

        tm_entry = tm.get(obj_name, {}) if isinstance(tm, dict) else {}
        sf_entry = sf.get(obj_name, {}) if isinstance(sf, dict) else {}
        desc = str(tm_entry.get("description") or raw_obj.get("access_reason") or "")
        prov = str(raw_obj.get("sql_source") or sf_entry.get("sql_source") or "") or None

        objects[obj_name] = DatabaseObjectMetadata(
            name=obj_name,
            domain=area,
            object_type=obj_type,
            business_description=desc,
            access_classification=access,
            access_reason=str(raw_obj.get("access_reason") or ""),
            in_deployed_schema=in_deployed,
            schema_documented=obj_name in sm_names,
            business_mapped=area == "RAN" or obj_name in ("CIRCLE_DATA_VERSION", "SITE_DATA", "NODE_DATA"),
            access_approved=is_allow,
            deployment_verified=in_deployed,
            sql_eligible=sql_eligible,
            primary_key=tuple(str(x).upper() for x in raw_obj.get("primary_key") or []),
            business_identity_key=("CIRCLE", "NODE_ID", "NODE_TYPE") if obj_name == "NODE_DATA" else (),
            columns=columns_dict,
            circle_scope_strategy=circle_strategy,
            current_record_predicate="(STATUS IS NULL OR STATUS <> 'DELETE')" if obj_name in current_row_tables else None,
            report_associations=tuple(object_to_reports.get(obj_name, [])),
            source_provenance=prov,
        )

    # Validate approved relationships point to SQL-eligible objects and real columns
    validated_rels: list[ApprovedRelationship] = []
    for rel in relationships:
        left_obj = objects.get(rel.left_object)
        right_obj = objects.get(rel.right_object)
        ok = (
            left_obj is not None
            and right_obj is not None
            and left_obj.sql_eligible
            and right_obj.sql_eligible
            and rel.left_column in left_obj.columns
            and rel.right_column in right_obj.columns
        )
        validated_rels.append(rel.model_copy(update={"approved": ok}))

    report_domains = Counter(str(r.get("domain") or "Unknown") for r in rm.get("reports") or [])

    reconciliation = MetadataReconciliationReport(
        metadata_version="2026-12-18",
        total_objects=len(objects),
        object_type_counts=dict(type_counts),
        total_columns=total_cols,
        access_counts=dict(access_counts),
        deployed_allow_objects=deployed_allow,
        undeployed_allow_objects=tuple(sorted(undeployed_allow)),
        sql_eligible_objects=sum(1 for o in objects.values() if o.sql_eligible),
        blocked_no_circle_strategy=tuple(sorted(blocked_no_circle)),
        reports_count=len(rm.get("reports") or []),
        report_domain_counts=dict(report_domains),
        objects_in_data_model_missing_in_schema_map=missing_in_sm,
        objects_in_schema_map_missing_in_data_model=missing_in_dm,
        review_objects_noted_in_docs=_REVIEW_OBJECTS_IN_DOCS,
        unresolved_mapping_gaps=tuple(f"{k}: {v}" for k, v in sorted(unresolved_fields.items())),
    )

    return UnifiedSchemaRegistry(
        objects=objects,
        relationships=tuple(validated_rels),
        semantic_mappings=tuple(semantic_mappings),
        business_rules=tuple(business_rules),
        unresolved_fields=unresolved_fields,
        pending_domains=pending_domains,
        report_to_objects=report_to_objects,
        reconciliation=reconciliation,
    )


@lru_cache(maxsize=1)
def get_schema_registry() -> UnifiedSchemaRegistry:
    """Return cached, immutable runtime UnifiedSchemaRegistry."""
    return build_unified_schema_registry()


def write_sql_allowlist_yaml(output_path: Path | None = None) -> Path:
    """Regenerate configs/sql_allowlist.yaml from verified SQL-eligible registry objects."""
    registry = get_schema_registry()
    target = output_path or (settings.config_dir / "sql_allowlist.yaml")
    payload = {
        "metadata_version": registry.reconciliation.metadata_version,
        "generated_from": "data_model.json + schema_map.json (Allow/Allow (report view)/Allow (reference), deployed=true, verified circle strategy)",
        "circle_strategies": {
            k: v.value for k, v in sorted(registry.build_circle_strategies().items())
        },
        "tables": registry.build_allowlist_mapping(),
    }
    header = (
        "# Verified NETIQ Oracle SQL allowlist generated from UnifiedSchemaRegistry.\n"
        "# Review, Deny, Not needed, undeployed, and un-scoped objects are excluded.\n"
    )
    target.write_text(header + yaml.safe_dump(payload, sort_keys=False, default_flow_style=None), encoding="utf-8")
    return target
