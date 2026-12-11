"""NETIQ APIs that change data are never called; every NETIQ read API is on the allowed list (11 Dec).

configs/allowed_apis.yaml `blocked_apis` lists every NETIQ API that writes (imports, refreshes, cache clears,
scheduler, export jobs, uploads, training, settings) plus the SQL console and the server logs. The block list is
checked before the allowed list, so no allowed template (for example a `{type}` one) can let a write API through.
"""

import re

import pytest

from src.adapters.netiq_http.allowed_api import AllowlistPolicy, SecurityViolationError, UnverifiedContractError
from src.settings.loader import load_allowed_apis_config, load_blocked_apis_config


def _sample(template: str) -> str:
    return re.sub(r"\{[^}]+\}", "x1", template)


def test_known_write_apis_are_on_the_block_list():
    policy = AllowlistPolicy()
    for method, path in [
        ("POST", "/api/db-console/execute"), ("GET", "/api/refresh"), ("GET", "/api/data/parse"),
        ("POST", "/api/data/import"), ("GET", "/api/data/refresh/RAN"), ("POST", "/api/nodes/node-report/async-job"),
        ("POST", "/api/nodes/mw-tr-link/trigger-scheduler"), ("GET", "/api/v1/stitching/cache/clear"),
        ("POST", "/api/v1/stitching/cache/clear"), ("POST", "/api/v1/ai/cell-to-ru/train"),
        ("POST", "/api/frequency/sync"), ("PUT", "/api/nms-config/5"), ("POST", "/api/data/import/run"),
        ("GET", "/api/logs"),
    ]:
        assert policy.blocked(method, path), f"{method} {path} is not on the block list"


def test_block_list_beats_an_allowed_template_that_matches():
    wide = [{"method": "GET", "path_template": "/api/{entityType}", "read_only": True,
             "contract_status": "VERIFIED", "production_eligible": True}]
    policy = AllowlistPolicy(config=wide)
    assert policy.evaluate("GET", "/api/report-filters", "LIVE")  # the template itself works
    for path in ("/api/refresh", "/API/Refresh", "//api/refresh/", "/api/logs"):
        with pytest.raises(SecurityViolationError, match="only reads"):
            policy.evaluate("GET", path, "LIVE")


def test_every_blocked_api_is_refused():
    policy = AllowlistPolicy()
    blocked = load_blocked_apis_config()
    assert len(blocked) >= 50
    for b in blocked:
        with pytest.raises(SecurityViolationError):
            policy.evaluate(b["method"], _sample(b["path_template"]), "MOCK")


def test_no_allowed_api_is_on_the_block_list():
    policy = AllowlistPolicy()
    for a in load_allowed_apis_config():
        assert a["read_only"] is True and a["method"] in ("GET", "POST"), a["id"]
        assert policy.blocked(a["method"], _sample(a["path_template"])) is None, a["id"]


def test_read_apis_are_allowed_but_need_the_live_check_first():
    policy = AllowlistPolicy()
    for method, path in [("GET", "/api/dashboard/Txn"),  # the RAN dashboard passed the live check (11 Dec)
                         ("GET", "/api/v1/ai/mw-degradation/summary"), ("POST", "/api/deleted-reports"),
                         ("GET", "/api/v1/stitching/node/dependent-sites")]:  # site topology passed (11 Dec)
        assert policy.evaluate(method, path, "MOCK")
        with pytest.raises(UnverifiedContractError):
            policy.evaluate(method, path, "LIVE")
