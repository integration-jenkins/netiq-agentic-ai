"""A stand-in NETIQ for counting tests: it holds every record, filters and pages them the way NETIQ does, and (like NETIQ)
skips a column it doesn't filter by without saying so. Each answer is checked against the records themselves."""
from src.adapters.netiq_http.client import BackendTimeoutError, _mock_matches
from src.schemas.reports import ReportMode, ReportPage, ReportPagination, ReportSource


class FakeNetiq:
    def __init__(self, rows, ignores=(), hides=(), down=(), by_report=None, no_circles=False):
        self.rows, self.by_report = rows, by_report or {}
        self.ignores, self.hides, self.down = set(ignores), set(hides), set(down)  # columns not filtered / not sent; circles
        self.no_circles = no_circles  # it takes no notice of the circle
        self.sent = []

    def matching(self, query):
        rows = self.by_report.get(query.report_id, self.rows)
        kind = str(query.filters.get("technology") or "")
        return [r for r in rows if (self.no_circles or query.circle in (None, r.get("circle")))
                and query.filters.get("vendor") in (None, r.get("vendor"))
                and (kind not in ("MW", "UBR") or r.get("domain", kind) == kind)
                and all(_mock_matches(r, {**c, "field": c["key"]}) for c in query.column_filters if c["key"] not in self.ignores)]

    async def execute_report_query(self, query, user_permitted_circles=None, correlation_id=None):
        self.sent.append(query)
        if query.circle in self.down:
            raise BackendTimeoutError("no answer")
        rows = self.matching(query)
        start = query.page * query.size
        data = [{k: None if k in self.hides else v for k, v in r.items()} for r in rows[start:start + query.size]]
        return ReportPage(
            reportId=query.report_id, domain="RAN", circle=query.circle, data=data, pagination=ReportPagination(
                page=query.page, size=query.size, returnedRecords=len(data), totalRecords=len(rows),
                hasNext=start + query.size < len(rows)),
            source=ReportSource(apiId="netiq", reportCode="x", endpoint="/x", mode=ReportMode.LIVE, contractStatus="VERIFIED"))


def nodes(**counts):
    """nodes(Nokia=300, Ericsson=120): MW nodes, spread over three circles and two node types, some without a type."""
    rows = []
    for vendor, n in counts.items():
        for i in range(n):
            rows.append({"nodeId": f"{vendor}-{i}", "vendor": vendor if vendor != "none" else None,
                         "nodeType": None if i % 10 == 9 else "IDU" if i % 3 else "ODU",
                         "circle": ("GJ", "KL", "PB")[i % 3], "domain": "MW", "hopCapacity": (100, 200, 400)[i % 3]})
    return rows
