"""The columns NETIQ's screen shows for a report or behind a dashboard card: its headers, in its order.

The chat's tables and its answers to "column names of ..." use them, so both read as on NETIQ's screen (QA's points 17 and
19, 24 Dec). A report's own columns are in its file (configs/reports; `on_screen: false`: NETIQ sends the field, its screen
doesn't show it); the cards of the RAN and Txn dashboards are in configs/dashboard_columns.yaml.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Iterable

from src.settings.env import settings
from src.settings.loader import load_report_definition, load_yaml_file


@lru_cache(maxsize=1)
def _cards() -> dict[str, dict[str, list[list[str]]]]:
    return load_yaml_file(settings.config_dir / "dashboard_columns.yaml")["cards"]


def card_columns(dashboard: str, card: str) -> list[tuple[str, str]]:
    """(field, header) of a card's list. `dashboard`: "RAN" or "Txn"; `card`: NETIQ's own name, "CELL_INVENTORY"."""
    return [(field, header) for field, header in _cards()[dashboard].get(card, [])]


def screen_columns(report_id: str) -> list[tuple[str, str]]:
    """(field, header) of a report's columns as on NETIQ's screen; [] when we don't know them."""
    definition = load_report_definition(report_id) or {}
    asked = ((definition.get("api") or {}).get("body_extra") or {}).get("filters") or {}
    if asked.get("dashboard") and not definition.get("columns"):  # "RAN - New Cells": the list behind a figure of the dashboard
        return card_columns("RAN" if asked.get("subCategory") == "RAN" else "Txn", asked["dashboard"])
    found = []
    for col in definition.get("columns") or []:
        field = re.sub(r"^\[.*:\s*(\w+)\]$", r"\1", str(col.get("dto_accessor") or col.get("ui_column_id") or "").strip())
        if field and col.get("on_screen") is not False:
            found.append((field, str(col.get("ui_header") or field).strip()))
    return list(dict.fromkeys(found))


def _plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def table_headers(report_id: str, keys: Iterable[str], also: Iterable[str] = (), picked: bool = False) -> dict[str, str | None]:
    """{field of the rows: its header on NETIQ's screen, or None} for a table of this report, in the order of the screen.

    A field the screen doesn't show is left out, unless the question asked for it (`also`) or the rows hardly fit the
    columns we know (then every field is shown). `picked`: the user chose the columns, so they stay as they are.
    """
    keys = list(keys)
    aliases: dict[str, Any] = ((load_report_definition(report_id) or {}).get("response_mapping") or {}).get("field_aliases") or {}
    by_name = {_plain(k): k for k in reversed(keys)}
    listed, screen = screen_columns(report_id), {}
    for field, header in listed:
        names = (field, aliases.get(field), *(k for k, v in aliases.items() if v == field))
        key = next((k for n in names if n and (k := n if n in keys else by_name.get(_plain(n)))), None)
        if key:
            screen.setdefault(key, header)
    if picked:
        return {k: screen.get(k) for k in keys}
    rest = [k for k in keys if k not in screen]
    if screen and 2 * len(screen) >= len({field for field, _ in listed}):
        rest = [k for k in rest if k in {"circle", *also}]
    return {**screen, **dict.fromkeys(rest)}
