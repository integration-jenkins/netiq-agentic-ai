"""Fail-closed YAML configuration loader for NETIQ Agentic AI.

Architecture Role:
------------------
This module provides safe, cached loading of YAML configuration files from `configs/`.
It implements a fail-closed policy: if a required configuration file is missing,
inaccessible, or contains malformed YAML syntax, it immediately raises a `ConfigurationError`
rather than falling back to unvalidated defaults.

Key Functions:
--------------
- `load_yaml_file`: Base safe file reader.
- `load_limits_config`: Loads pagination, HTTP timeouts, and retrieval bounds.
- `load_allowed_apis_config`: Loads the exact method/path allowlist.
- `load_blocked_apis_config`: Loads the NETIQ APIs that change data (never called, checked first).
- `load_catalog_config`: Loads the master report catalogue and reconciliation logs.
- `load_report_definition`: Resolves individual report definitions from domain files.
"""

from functools import lru_cache
from pathlib import Path
from typing import Any
import yaml
from pydantic import ValidationError

from src.schemas.business_rules import BusinessRules
from src.settings.env import settings


class ConfigurationError(Exception):
    """Raised when configuration files cannot be loaded, are missing, or contain invalid syntax."""
    pass


def load_yaml_file(path: Path) -> Any:
    """Safely load and parse a YAML file fail-closed.
    
    Args:
        path: Path to the YAML file.
        
    Returns:
        Parsed YAML content (typically a dictionary or list).
        
    Raises:
        ConfigurationError: If the file does not exist or contains invalid YAML.
    """
    if not path.is_file():
        raise ConfigurationError(f"Required configuration file not found: {path}")
    try:
        with open(path, "r", encoding="utf-8") as f:
            content = yaml.safe_load(f)
            return content if content is not None else {}
    except yaml.YAMLError as e:
        raise ConfigurationError(f"Invalid YAML syntax in {path}: {e}") from e
    except Exception as e:
        raise ConfigurationError(f"Error reading configuration file {path}: {e}") from e


@lru_cache(maxsize=1)
def load_limits_config() -> dict[str, Any]:
    """Load runtime limits configuration from `configs/limits.yaml`.
    
    Cached to minimize filesystem I/O during high-frequency query evaluation.
    """
    path = settings.config_dir / "limits.yaml"
    data = load_yaml_file(path)
    if "limits" not in data:
        raise ConfigurationError(f"Malformed limits configuration in {path}: 'limits' key missing")
    return data["limits"]


@lru_cache(maxsize=1)
def load_allowed_apis_config() -> list[dict[str, Any]]:
    """Load approved API allowlist from `configs/allowed_apis.yaml`.
    
    Cached for fast perimeter evaluation by AllowlistPolicy.
    """
    path = settings.config_dir / "allowed_apis.yaml"
    data = load_yaml_file(path)
    if not isinstance(data, dict) or "allowed_apis" not in data:
        raise ConfigurationError(f"Malformed allowed_apis configuration in {path}: 'allowed_apis' key missing")
    return data.get("allowed_apis", [])


@lru_cache(maxsize=1)
def load_blocked_apis_config() -> list[dict[str, Any]]:
    """NETIQ APIs that change data, plus the SQL console and server logs (`blocked_apis` in allowed_apis.yaml).

    Fail closed: a missing or empty list is a configuration error, not "nothing blocked".
    """
    path = settings.config_dir / "allowed_apis.yaml"
    blocked = (load_yaml_file(path) or {}).get("blocked_apis")
    if not blocked:
        raise ConfigurationError(f"Malformed allowed_apis configuration in {path}: 'blocked_apis' list missing")
    return blocked


@lru_cache(maxsize=1)
def load_catalog_config() -> dict[str, Any]:
    """Load master report catalog configuration from `configs/reports/catalog.yaml`."""
    path = settings.reports_config_dir / "catalog.yaml"
    data = load_yaml_file(path)
    if not isinstance(data, dict) or "reports" not in data:
        raise ConfigurationError(f"Malformed catalog configuration in {path}: 'reports' key missing")
    return data


# Alias for compatibility
load_report_catalog = load_catalog_config


@lru_cache(maxsize=1)
def load_models_config() -> dict[str, Any]:
    """Load model configuration from `configs/models.yaml`."""
    path = settings.config_dir / "models.yaml"
    data = load_yaml_file(path)
    if not isinstance(data, dict) or "models" not in data:
        raise ConfigurationError(f"Malformed models configuration in {path}: 'models' key missing")
    models = data["models"]
    if "ollama_base_url" in settings.model_fields_set:  # OLLAMA_BASE_URL in .env (a server's own) wins over the yaml
        models["ollama_base_url"] = settings.ollama_base_url
    return models


@lru_cache(maxsize=1)
def load_knowledge_config() -> dict[str, Any]:
    """Load knowledge retrieval configuration from `configs/knowledge.yaml`."""
    path = settings.config_dir / "knowledge.yaml"
    data = load_yaml_file(path)
    if not isinstance(data, dict) or not isinstance(data.get("knowledge"), dict):
        raise ConfigurationError(f"Malformed knowledge configuration in {path}: 'knowledge' key missing")
    return data["knowledge"]


@lru_cache(maxsize=1)
def load_business_rules() -> BusinessRules:
    """Load and check NETIQ business rules from `configs/business_rules.yaml`; refuse the file if any check fails."""
    path = settings.config_dir / "business_rules.yaml"
    try:
        return BusinessRules.model_validate(load_yaml_file(path))
    except ValidationError as e:
        raise ConfigurationError(f"Invalid business rules in {path}: {e}") from e


def netiq_column_key(definition: dict[str, Any], field: str) -> str:
    """NETIQ's own name for a report's column, as its column filter takes it: "node_id" of the cabinet report is
    "nodeId" there. NETIQ skips a name it doesn't know. "Circle" is only the reply's spelling of "circle"."""
    sent = ((definition.get("response_mapping") or {}).get("field_aliases") or {}).get(field)
    if (definition.get("api") or {}).get("body_style") == "stitching":  # its columns are "aEndSiteId", its reply "aendSiteId"
        return sent if isinstance(sent, str) else field
    return sent if isinstance(sent, str) and sent.lower() != field.lower() else field


def load_report_definition(report_id: str) -> dict[str, Any]:
    """Load an individual report definition by report ID or report code.
    
    Searches `catalog.yaml` and follows `file_path` to load the complete domain YAML.
    
    Args:
        report_id: Unique identifier (e.g., 'RAN_CELL_4G') or report code (e.g., '4g').
        
    Returns:
        dict: Complete report definition metadata.
        
    Raises:
        ConfigurationError: If report ID is not registered in the catalog.
    """
    catalog = load_catalog_config()
    for report in catalog.get("reports", []):
        if report.get("id") == report_id or report.get("report_code") == report_id:
            file_path_str = report.get("file_path")
            if file_path_str:
                domain_path = settings.project_root / file_path_str
                if domain_path.is_file():
                    return load_yaml_file(domain_path)
            return report
    raise ConfigurationError(f"Report ID '{report_id}' not found in catalog")


def clear_config_cache() -> None:
    """Clear cached configurations (used during testing to force reload)."""
    load_limits_config.cache_clear()
    load_allowed_apis_config.cache_clear()
    load_blocked_apis_config.cache_clear()
    load_catalog_config.cache_clear()
    load_models_config.cache_clear()
    load_knowledge_config.cache_clear()
    load_business_rules.cache_clear()
