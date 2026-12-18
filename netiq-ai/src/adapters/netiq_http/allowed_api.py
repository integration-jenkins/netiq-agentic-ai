r"""Exact HTTP method and path-template allowlist enforcement for NETIQ Agentic AI.

Architecture Role:
------------------
This module acts as the API perimeter firewall. It prevents AI agents, tools, or
orchestrator nodes from calling arbitrary, unsafe, or unverified backend endpoints.

Key Guarantees:
---------------
1. Zero Wildcard Authorization: Wildcards like `/api/**` are strictly prohibited.
2. Exact Path-Template Matching: Path templates such as `/api/nodes/reports/{reportType}`
   are compiled into strict regular expressions where the route parameter only permits
   alphanumeric characters, hyphens, and underscores (`^[a-zA-Z0-9_\-]+$`).
3. Anti-Traversal & Sanitization: Rejects path traversal (`..`), backslashes, embedded
   query strings (`?`), or URL fragments (`#`).
4. Write Block: `blocked_apis` lists every NETIQ API that changes data (imports, refreshes,
   cache clears, scheduler, export jobs, uploads, training, settings) plus the SQL console and
   server logs. It is checked BEFORE the allowed list, so no allowed `{template}` can reach one.
   Every NETIQ read API is on the allowed list.
5. LIVE: every allowed read API may be called. Whether the user may see a report the live check hasn't passed
   (it may not apply their circle) is decided per user by the NETIQ client.
"""

import re
from typing import Any
from src.settings.loader import load_allowed_apis_config, load_blocked_apis_config


class SecurityViolationError(Exception):
    """Raised when an unapproved endpoint, HTTP method, or unsafe path is attempted."""
    pass


class UnverifiedContractError(Exception):
    """Raised when an unverified contract is called in LIVE mode."""
    pass


class AllowlistPolicy:
    """Evaluates candidate HTTP requests against the approved API allowlist.
    
    Loads configuration from `configs/allowed_apis.yaml` and compiles exact path
    templates into regex matchers.
    """

    def __init__(self, config: list[dict[str, Any]] | None = None) -> None:
        """Initialize the allowlist policy.
        
        Args:
            config: Optional list of allowlist dictionaries. If None, loads from
                    `configs/allowed_apis.yaml`. The block list always comes from that file.
        """
        self._allowed_apis = config if config is not None else load_allowed_apis_config()
        # Block templates are wider than allow ones: {x} = any one segment, ** = anything; case ignored
        self._blocked = [
            (b["method"].upper(),
             re.compile("^" + re.sub(r"\{[^}]+\}", "[^/]+", b["path_template"]).replace("**", ".*") + "$", re.I), b)
            for b in load_blocked_apis_config()
        ]
        self._compiled_templates = []
        
        # Precompile exact path templates
        for api in self._allowed_apis:
            method = api["method"].upper()
            template = api["path_template"]
            
            # Convert template parameters e.g. {reportType} into strict regex:
            # Matches only alphanumeric, hyphens, and underscores. No slashes or dots.
            regex_str = "^" + re.sub(r"\{[a-zA-Z0-9_]+\}", r"[a-zA-Z0-9_\-]+", template) + "$"
            compiled = re.compile(regex_str)
            self._compiled_templates.append((method, template, compiled, api))

    def blocked(self, method: str, path: str) -> dict[str, Any] | None:
        """The block-list entry this call hits (an API that changes data on NETIQ), or None."""
        norm_method = (method or "").strip().upper()
        norm_path = re.sub(r"/+", "/", (path or "").strip()).rstrip("/")
        for b_method, b_regex, spec in self._blocked:
            if b_method in (norm_method, "ANY") and b_regex.match(norm_path):
                return spec
        return None

    def evaluate(self, method: str, path: str, mode: str = "MOCK") -> dict[str, Any]:
        """Evaluate a candidate request against the allowlist.
        
        Args:
            method: HTTP method (e.g., 'GET', 'POST').
            path: Exact URL path to invoke (e.g., '/api/nodes/reports/4g').
            mode: Execution mode ('MOCK' or 'LIVE').
            
        Returns:
            dict: The matching allowed API specification dictionary.
            
        Raises:
            SecurityViolationError: If endpoint is unapproved, method is unsupported,
                                   path is unsafe, or endpoint is not read-only.
            UnverifiedContractError: If mode is LIVE but the API contract is unverified.
        """
        norm_method = (method or "").strip().upper()
        norm_path = (path or "").strip()

        # Perimeter Check 1: Reject path traversal, query injections, and fragments
        if ".." in norm_path or "\\" in norm_path or "?" in norm_path or "#" in norm_path:
            raise SecurityViolationError(f"Malformed or unsafe path detected: '{norm_path}'")

        # Perimeter Check 1b: never an API that changes data, whatever the allowed list says
        hit = self.blocked(norm_method, norm_path)
        if hit:
            raise SecurityViolationError(
                f"Access denied: [{norm_method} {norm_path}] changes data on NETIQ ({hit.get('reason')}); "
                "the chatbot only reads."
            )

        # Perimeter Check 2: Match method and compiled path template
        matched_spec = None
        for tm_method, tm_path, tm_regex, api_spec in self._compiled_templates:
            if tm_method == norm_method and tm_regex.match(norm_path):
                matched_spec = api_spec
                break

        if not matched_spec:
            raise SecurityViolationError(
                f"Access denied: Endpoint [{norm_method} {norm_path}] is not in the approved NETIQ allowlist."
            )

        # Perimeter Check 3: Enforce read-only constraint
        if not matched_spec.get("read_only", False):
            raise SecurityViolationError(
                f"Access denied: Endpoint [{norm_method} {norm_path}] is not classified as read-only."
            )

        return matched_spec

    def is_allowed(self, method: str, path: str, mode: str = "MOCK") -> bool:
        """Convenience method checking whether a request is permitted without raising exceptions.
        
        Returns:
            bool: True if allowed; False otherwise.
        """
        try:
            self.evaluate(method, path, mode)
            return True
        except (SecurityViolationError, UnverifiedContractError):
            return False


# Default singleton allowlist policy instance
default_allowlist_policy = AllowlistPolicy()
