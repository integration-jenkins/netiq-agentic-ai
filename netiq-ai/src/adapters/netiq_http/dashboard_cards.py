"""The cards of NETIQ's dashboard reply beside the discovery cards (`summary.*.kpis`): Audit Insights, Network Audit Overview,
AI Inference, Network IP Audit and the charts. Each figure becomes a row like a discovery tile: section, title, value.
The health of every discovery card and the changes since the previous data load are here too. The titles and the sums are the
ones of NETIQ's own screen (DashboardUtils.tsx, RecentAlert.tsx, interfaceAudit.tsx, Dashboard.tsx, TechnologyCard.tsx).
"""
from typing import Any

_NODE_TYPES = {"BTS": "BTS", "ENODEB": "eNodeB", "GNODEB": "gNodeB", "SRANBS": "SRAN", "GHOST": "Ghost"}


# Figures of a discovery card that NETIQ sends with its health and not as a tile
_WITH_HEALTH = {"notUpdatedNms": "Not Updated NMS", "gpsMissing": "Nodes Missing GPS", "duplicateSrNo": "Duplicate Sr No"}


def _number(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def _status(status: Any, percent: float) -> str:
    """The word on the card's badge. NETIQ's screen doesn't trust "Poor" or a missing word: it reads the percentage again."""
    if status and status not in ("Poor", "Unknown"):
        return str(status)
    return "Excellent" if percent >= 80 else "Good" if percent >= 60 else "Fair" if percent >= 40 else "Poor"


def dashboard_cards(reply: dict[str, Any]) -> list[dict[str, Any]]:
    """One row per figure; a card NETIQ didn't send has no rows (the Txn dashboard has no AI Inference or IP audit)."""
    figures: dict[tuple[str, str], Any] = {}

    def add(section: str, title: Any, value: Any) -> None:  # the same title twice (one per circle or vendor): added up
        figures[section, str(title)] = figures.get((section, str(title)), 0) + _number(value)

    for key, card in (reply.get("summary") or {}).items():
        health = (card or {}).get("health") or {}
        name = str(key).removesuffix("_INVENTORY").capitalize().replace("Nms", "NMS")
        for detail, title in _WITH_HEALTH.items():
            if detail in (health.get("details") or {}):
                add(str(key).replace("_", " ").title(), title, health["details"][detail])
        if isinstance(health.get("health"), (int, float)):
            percent = round(health["health"], 2)
            figures["Discovery Health", f"{name} Discovery Health (%)"] = percent
            figures["Discovery Health", f"{name} Discovery Status"] = _status(health.get("status"), percent)

    for name, count in sorted((reply.get("auditInsight") or {}).items(), key=lambda x: -_number(x[1])):
        add("Audit Insights", name, count)
    for audit in reply.get("auditSummary") or []:
        add("Network Audit", audit.get("name"), audit.get("total"))
        add("Network Audit", f"{audit.get('name')} Consistent Cases", audit.get("consistent"))
    if reply.get("auditSummary"):
        total, consistent = (sum(_number(a.get(k)) for a in reply["auditSummary"]) for k in ("total", "consistent"))
        add("Network Audit", "Total Issues", total)
        add("Network Audit", "Total Consistent Cases", consistent)
        add("Network Audit", "Consistency Rate (%)", round(consistent / total * 100) if total else 0)

    ai = {k: _number(v) for k, v in (reply.get("aiInference") or {}).items()}
    if ai:
        inferred = ai.get("PREDICTED_SITE", ai.get("AI_INFERRED", 0))
        cell_only = ai.get("SITE_BY_CELL", 0) + ai.get("CELL_ONLY", 0)
        add("AI Inference", "AI Inferred Sites", inferred)
        add("AI Inference", "Total Sites", ai.get("CORRECT_SITE", 0) + ai.get("SITE_BY_NODE", 0) + cell_only + ai.get("PREDICTED_SITE", 0))
        add("AI Inference", "Correct Sites", ai.get("CORRECT_SITE"))
        add("AI Inference", "Node Only Sites", ai.get("SITE_BY_NODE"))
        add("AI Inference", "Cell Only Sites", cell_only)
        for many, one in (("Nodes", "Node"), ("Cells", "Cell")):
            add("AI Inference", f"AI Predicted {many}", ai.get(f"AI_PREDICTED_{many.upper()}"))
            add("AI Inference", f"Total {many}", ai.get(f"TOTAL_{many.upper()}"))
            add("AI Inference", f"Correct {many}", ai.get(f"CORRECT_{many.upper()}"))
            add("AI Inference", f"Non Uniform {many}", ai.get(f"NON_UNIFORM_{many.upper()}"))
            add("AI Inference", f"{one} Prediction Accuracy (%)", ai.get(f"PREDICTION_ACCURACY_{one.upper()}"))

    for tech, audit in (reply.get("ipsummary") or {}).items():
        for issue, count in ((audit or {}).get("issueSummary") or {}).items():
            add("Network IP Audit", f"{issue} ({tech})", count)
        for plane in (audit or {}).get("planeSummary") or []:
            name = str(plane.get("planeTypeMapped") or "Unknown Plane").removesuffix(" IPs")
            add("Network IP Audit", f"{name} IPs ({tech})", plane.get("totalCount"))

    for kind, count in (reply.get("nodeDistribution") or {}).items():
        add("Node Distribution", _NODE_TYPES.get(str(kind).upper(), kind), count)
    for tech, bands in (reply.get("cellDistribution") or {}).items():
        for band, count in (bands or {}).items():
            add("Cell Distribution", f"{band} Cells ({tech})", count)

    for kind, change in (reply.get("nodeChangeSummary") or {}).items():
        name = _NODE_TYPES.get(str(kind).upper(), kind)
        for title, field in (("Changed vs Previous", "changedVsPrevious"), ("ID Changes", "idChange"), ("Name Changes", "nameChange"),
                             ("Technology Changes", "technologyChange"), ("Stable", "stable")):
            if field != "technologyChange" or (change or {}).get("technologyChangeApplicable", True):
                add("Technology Changes", f"{name} {title}", (change or {}).get(field))
    for kind, change in (reply.get("cellChangeSummary") or {}).items():
        for title, field in (("Cells Changed vs Previous", "changedVsPrevious"), ("Cell ID Changes", "cellIdChange"),
                             ("Cell Name Changes", "cellNameChange"), ("Cells Stable", "stable")):
            add("Technology Changes", f"{title} ({str(kind).removeprefix('CELL ')})", (change or {}).get(field))

    for vendors in (reply.get("vendorWiseNodeDistribution") or {}).values():  # {circle: {vendor: nodes}}
        for vendor, count in (vendors or {}).items():
            add("Vendor Wise Nodes", vendor, count)
    for capacity, count in (reply.get("capacityHopcategories") or {}).items():
        add("Capacity Wise Hops", capacity, count)
    for version in reply.get("nodeIpVersionDistribution") or []:
        add("Node IP Version", version.get("ipVersion"), version.get("count"))
    for link in reply.get("hopTypeGraph") or []:
        add("Link Configuration", link.get("linkConfiguration"), link.get("linkCount"))
    return [{"section": section, "title": title, "value": str(n)} for (section, title), n in figures.items()]
