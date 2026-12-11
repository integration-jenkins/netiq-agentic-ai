"""Check each allowed NETIQ report API against a real NETIQ, and mark the ones that work for LIVE mode.

Run from netiq-ai/:
    python -m scripts.verify_live_apis                  # check only: prints a table, writes logs/verify_live_apis.json
    python -m scripts.verify_live_apis --write          # also marks the results in the report YAMLs and allowed_apis.yaml
    python -m scripts.verify_live_apis --base-url http://netiq-host:6061 --circle BR --ids RAN_ENODEB MW_UBR_NODE_INVENTORY

Each report is called once for 1 row, read-only, with the same request the chatbot sends (`report_request`).
- PASS: NETIQ answers HTTP 200, the chatbot can read the reply, and every column in the report YAML is a field of the row.
- NO_DATA: "No Data Found!!" - the columns can't be checked, so the report is left as it is.
- FAIL: anything else (HTTP error, unreadable reply, NETIQ error message, YAML columns missing from the reply).
A PASS report is called twice more, with a vendor and a circle no network has. A different reply means NETIQ applies
that filter. The same reply for the made-up circle is a FAIL: NETIQ ignores the circle, so every user would see all circles.
With --write, PASS reports get `verification_status: VERIFIED` + `production_eligible: true` and FAIL reports go back to
UNVERIFIED/false; PASS reports also get `vendor_filter: true/false`. An API in configs/allowed_apis.yaml is marked VERIFIED when at least one of its reports passes, and
UNVERIFIED when all of its checked reports fail. Rerun it on the server: its data, not the laptop's, decides there.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import httpx

from app.orchestrator.planner import unavailable_reason
from src.adapters.netiq_http.allowed_api import AllowlistPolicy, SecurityViolationError
from src.adapters.netiq_http.client import report_path, report_request
from src.adapters.netiq_http.response_adapters import ResponseAdapterRegistry
from src.schemas.reports import ReportMode, ReportQuery, ReportStatus
from src.settings.env import PROJECT_ROOT, settings
from src.settings.loader import load_catalog_config, load_report_definition

ALLOWED_APIS = PROJECT_ROOT / "configs" / "allowed_apis.yaml"
RESULTS = PROJECT_ROOT / "logs" / "verify_live_apis.json"
NO_SUCH_VENDOR = "NO_SUCH_VENDOR_CHECK"  # a vendor no network has: NETIQ applies the vendor filter if it sends no rows
NO_SUCH_CIRCLE = "ZZ"  # a circle code no network has


def reports_to_check(ids: list[str] | None = None) -> list[tuple[dict, str, Path]]:
    """(report definition, allowed API id, YAML file) for every report the chatbot may call on an allowed read-only API."""
    out, allowed = [], AllowlistPolicy()  # read fresh from configs/allowed_apis.yaml
    for entry in load_catalog_config()["reports"]:
        if (ids and entry["id"] not in ids) or unavailable_reason(entry["id"]):
            continue
        report = load_report_definition(entry["id"])
        try:
            path = re.sub(r"\{[^}]+\}", "ID1", report["api"]["path"])  # a look-up's ID placeholder
            api_spec = allowed.evaluate(report["api"]["method"], path, mode="MOCK")
        except SecurityViolationError:
            continue
        out.append((report, api_spec["id"], PROJECT_ROOT / entry["file_path"]))
    return out


def _call(http: httpx.Client, report: dict, circle: str | None, vendor: str | None = None,
          sample_id: str | None = None) -> httpx.Response:
    api, idp = report["api"], report["api"].get("id_param")
    filters = {"vendor": vendor} if vendor else {}
    if idp:
        filters[idp["filter"]] = [sample_id]
    query = ReportQuery(report_id=report["id"], circle=circle, page=0, size=1, filters=filters)
    params, body = report_request(query, api, circle)
    return http.request(api["method"].upper(), report_path(query, api), params=params, json=body)


def check_report(http: httpx.Client, report: dict, circle: str | None = None, vendor: str | None = None,
                 sample_id: str | None = None) -> dict:
    """Call one report for 1 row and judge the reply: verdict PASS / NO_DATA / FAIL, with a short note.

    A PASS also gets `vendor_filter`: True when NETIQ applies the vendor filter, False when it ignores it.
    A look-up by ID (`api.id_param`) needs `sample_id`; it takes no circle or vendor, so those are not probed.
    """
    api = report["api"]
    result = {"report_id": report["id"], "path": api["path"], "http": None, "total": None}
    if api.get("id_param") and not sample_id:
        return {**result, "verdict": "NO_DATA", "note": "a look-up by ID: run with --sample-id <an ID> to check it"}
    try:
        resp = _call(http, report, circle, vendor, sample_id)
    except httpx.HTTPError as e:
        return {**result, "verdict": "FAIL", "note": f"no answer: {type(e).__name__}"}
    result["http"] = resp.status_code
    if resp.status_code != 200:
        return {**result, "verdict": "FAIL", "note": f"HTTP {resp.status_code}"}
    try:  # the same reading as the chatbot's client
        page = ResponseAdapterRegistry.get_adapter(report).adapt(
            raw_json=resp.json(), report_id=report["id"], domain=report.get("domain", "RAN"), endpoint=api["path"],
            report_code=report.get("report_code", report["id"]), mode=ReportMode.LIVE, circle=circle,
            query_page=0, query_size=1)
    except Exception as e:  # noqa: BLE001 - any reading failure is a FAIL, named in the note
        return {**result, "verdict": "FAIL", "note": f"{type(e).__name__}: {str(e)[:120]}"}
    result["total"] = page.pagination.totalRecords
    result["rows"] = page.data
    if page.status == ReportStatus.EMPTY or not page.data:
        return {**result, "verdict": "NO_DATA", "note": "no rows, so the columns can't be checked"}
    if not any(v for row in page.data for v in row.values()):  # a summary of zeros: nothing to compare circles with
        return {**result, "verdict": "NO_DATA", "note": "only zeros and blanks, so the filters can't be checked"}
    expected = [c["dto_accessor"] for c in report.get("columns", []) if c.get("dto_accessor")]
    aliases = (report.get("response_mapping") or {}).get("field_aliases") or {}  # the reader renames these
    missing = [c for c in expected if aliases.get(c, c) not in page.data[0]]
    if missing:
        return {**result, "verdict": "FAIL",
                "note": f"{len(missing)} of {len(expected)} YAML columns not in the reply: {', '.join(missing[:6])}"}
    passed = {**result, "verdict": "PASS", "note": f"all {len(expected)} columns found"}
    if vendor is None and circle != NO_SUCH_CIRCLE and not api.get("id_param"):
        passed["vendor_filter"] = not _same_reply(passed, check_report(http, report, circle, vendor=NO_SUCH_VENDOR))
        if _same_reply(passed, check_report(http, report, NO_SUCH_CIRCLE)):
            return {**passed, "verdict": "FAIL",
                    "note": "NETIQ ignores the circle: a circle that doesn't exist gave the same reply"}
    return passed


def _same_reply(a: dict, b: dict) -> bool:
    """Both calls gave rows, and the same ones (equal totals when NETIQ sends one: row order may differ per call)."""
    if not (a.get("rows") and b.get("rows")):
        return False
    return a["total"] == b["total"] if a["total"] is not None else a["rows"] == b["rows"]


def set_flags(text: str, block_start: str, flags: dict[str, str]) -> str:
    """Set `key: value` lines inside one YAML block (the block's first line starts with `block_start`, the rest are
    indented). Lines outside the block, such as a column's own verification_status, are not touched."""
    block = re.search(rf"^{re.escape(block_start)}[ \t]*\r?\n(?:[ \t]+[^\n]*\n?)*", text, re.M)
    if not block:
        raise ValueError(f"no block starting with {block_start!r}")
    body = block.group()
    nl = "\r\n" if "\r\n" in body else "\n"
    first = re.search(r"\n([ \t]+)\S", body)
    indent = first.group(1) if first else "  "
    for key, value in flags.items():
        body, found = re.subn(rf"^([ \t]+{key}:)[ \t]*[^\s#]+", rf"\g<1> {value}", body, count=1, flags=re.M)
        if not found:  # a new flag goes at the end of the block
            body = (body if body.endswith("\n") else body + nl) + f"{indent}{key}: {value}{nl}"
    return text[:block.start()] + body + text[block.end():]


def _rewrite(path: Path, block_start: str, verified: bool, status_key: str, extra: dict[str, str] | None = None) -> None:
    text = path.read_text(encoding="utf-8", newline="")  # newline="" keeps the file's own line endings
    flags = {status_key: "VERIFIED" if verified else "UNVERIFIED", "production_eligible": str(verified).lower()}
    path.write_text(set_flags(text, block_start, {**flags, **(extra or {})}), encoding="utf-8", newline="")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base-url", default=settings.netiq_api_base_url)
    ap.add_argument("--circle", default=None, help="circle code for every call (default: none = all circles)")
    ap.add_argument("--ids", nargs="*", help="only these report IDs")
    ap.add_argument("--write", action="store_true", help="mark the results in the YAML files")
    ap.add_argument("--sample-id", help="a site/node/link ID that exists, for the look-up reports in --ids")
    args = ap.parse_args()

    results, api_of, file_of = [], {}, {}
    with httpx.Client(base_url=args.base_url, timeout=httpx.Timeout(120, connect=10),
                      headers={"Accept": "application/json"}) as http:
        for report, api_id, path in reports_to_check(args.ids):
            r = check_report(http, report, args.circle, sample_id=args.sample_id)
            api_of[r["report_id"]], file_of[r["report_id"]] = api_id, path
            r.pop("rows", None)  # NETIQ data stays out of the log file
            results.append({**r, "api_id": api_id})
            vendor = {True: "  vendor filter works", False: "  vendor filter IGNORED"}.get(r.get("vendor_filter"), "")
            print(f"{r['verdict']:8} {r['report_id']:45} HTTP {r['http']}  total={r['total']}  {r['note']}{vendor}", flush=True)

    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(json.dumps(results, indent=2), encoding="utf-8")
    counts = {v: sum(r["verdict"] == v for r in results) for v in ("PASS", "NO_DATA", "FAIL")}
    print(f"\n{len(results)} reports checked at {args.base_url}: {counts}. Details: {RESULTS}")

    if args.write:
        for r in results:
            if r["verdict"] != "NO_DATA":
                vendor = r.get("vendor_filter")
                _rewrite(file_of[r["report_id"]], "api:", r["verdict"] == "PASS", "verification_status",
                         None if vendor is None else {"vendor_filter": str(vendor).lower()})
        for api_id in sorted(set(api_of.values())):
            verdicts = {r["verdict"] for r in results if r["api_id"] == api_id}
            if "PASS" in verdicts or verdicts == {"FAIL"}:
                _rewrite(ALLOWED_APIS, f"- id: {api_id}", "PASS" in verdicts, "contract_status")
        print("Marked in the report YAMLs and configs/allowed_apis.yaml (NO_DATA reports left as they were).")


if __name__ == "__main__":
    main()
