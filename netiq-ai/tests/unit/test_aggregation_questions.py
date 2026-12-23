"""How a counting question is read (app/orchestrator/aggregation.py): what to count by, the top N, what is compared. Its
words are taken out, so the report, circle, date and permission steps read the rest as any other question."""
import pytest

from app.orchestrator.aggregation import find_aggregation, split_column
from src.settings.loader import load_report_definition


def _read(question):
    agg, rest = find_aggregation(question)
    return agg, " ".join(rest.split())


@pytest.mark.parametrize("question,by,rest", [
    ("vendor wise count of MW nodes in Gujarat", "vendor", "MW nodes in Gujarat"),
    ("vendor-wise MW nodes in Gujarat", "vendor", "MW nodes in Gujarat"),
    ("MW nodes in Gujarat vendorwise", "vendor", "MW nodes in Gujarat"),
    ("RAN nodes by node type", "node type", "RAN nodes"),
    ("node type wise RAN nodes in Maharashtra", "node type", "RAN nodes in Maharashtra"),
    ("total number of MW nodes per vendor in Assam", "vendor", "total number of MW nodes in Assam"),
    ("MW nodes in Assam grouped by vendor", "vendor", "MW nodes in Assam"),
    ("break down the MW nodes of Kerala by vendor", "vendor", "MW nodes of Kerala"),
    ("4G cells in Assam band wise", "band", "4G cells in Assam"),
    ("percentage of RAN nodes by node type in Bihar", "node type", "RAN nodes in Bihar"),
    ("distribution of vendors in MW nodes", "vendor", "in MW nodes"),
    ("what's the vendor split in karnataka?", "vendor", "in karnataka?"),
    ("KK vendor wise", "vendor", "KK"),
    ("har vendor ke kitne MW nodes hai", "vendor", "kitne MW nodes hai"),
    ("MW nodes vendor ke hisaab se", "vendor", "MW nodes"),
    ("circle wise ghost nodes", "circle", "ghost nodes"),
    ("how many 4G cells in each circle", "circle", "how many 4G cells"),
    ("foo wise MW nodes", "foo", "MW nodes"),
])
def test_count_by_a_column(question, by, rest):
    agg, left = _read(question)
    assert agg.by == (by,) and not agg.limit and not agg.versus and left == rest


@pytest.mark.parametrize("question,by,limit,lowest,rest", [
    ("top 5 vendors by MW nodes", "vendor", 5, False, "MW nodes"),
    ("top five vendors with the most MW nodes in Kerala", "vendor", 5, False, "MW nodes in Kerala"),
    ("top 3 circles by number of ghost nodes", "circle", 3, False, "ghost nodes"),
    ("bottom 3 circles by MW nodes", "circle", 3, True, "MW nodes"),
    ("which vendor has the most MW nodes in Kerala", "vendor", 1, False, "MW nodes in Kerala"),
    ("which circle has the fewest ghost nodes", "circle", 1, True, "ghost nodes"),
    ("vendor with the highest number of MW nodes", "vendor", 1, False, "MW nodes"),
    ("kis circle me sabse zyada ghost nodes hai", "circle", 1, False, "ghost nodes hai"),
    ("Show the top 10 circles with the highest number of missing gateway IP records.", "circle", 10, False,
     "Show missing gateway IP records."),
    ("top 10 sites by number of 4G cells", "site", 10, False, "4G cells"),
])
def test_top_n(question, by, limit, lowest, rest):
    agg, left = _read(question)
    assert (agg.by, agg.limit, agg.ascending) == ((by,), limit, lowest) and left == rest


def test_top_n_alone_keeps_the_last_grouping():
    agg, _ = _read("show only top 3")
    assert agg.by == () and agg.limit == 3
    agg, _ = _read("which one has the least?")
    assert agg.by == () and agg.limit == 1 and agg.ascending


@pytest.mark.parametrize("question,by,rest", [
    ("how many different vendors are in MW nodes", "vendor", "in MW nodes"),
    ("how many types of boards are there in Punjab", "board type", "boards in Punjab"),
    ("which vendors are deployed in Assam", "vendor", "in Assam"),
    ("Which vendors are deployed in the Karnataka circle, and what is the share of each?", "vendor", "in the Karnataka circle?"),
    ("how many circles have ghost nodes", "circle", "ghost nodes"),
])
def test_how_many_different(question, by, rest):
    agg, left = _read(question)
    assert agg.by == (by,) and agg.distinct and left == rest


@pytest.mark.parametrize("question,figure,rest", [
    ("average hop capacity in Punjab", "hop capacity", "in Punjab"),
    ("what is the maximum hop capacity of MW hops in Assam", "hop capacity", "what is MW hops in Assam"),
])
def test_average_of_a_column(question, figure, rest):
    agg, left = _read(question)
    assert agg.figure == figure and not agg.by and left == rest


def test_top_records_by_a_column():
    agg, left = _read("top 10 MW links by hop capacity in Punjab")
    assert (agg.rows_by, agg.limit, agg.by, left) == ("hop capacity", 10, (), "MW links in Punjab")


@pytest.mark.parametrize("question,versus,by,rest", [
    ("compare Nokia and Ericsson RAN nodes in Punjab", ("Nokia", "Ericsson"), (), "RAN nodes in Punjab"),
    ("compare 4G and 5G cells in Punjab", ("4G", "5G"), (), "4G cells in Punjab"),
    ("Compare eNodeB and gNodeB counts in Punjab.", ("4G", "5G"), (), "eNodeB counts in Punjab."),
    ("compare ghost nodes in Delhi, Haryana and Punjab", ("circle",), (), "ghost nodes in Delhi, Haryana and Punjab"),
    ("ghost nodes in Delhi vs Haryana", ("circle",), (), "ghost nodes in Delhi and Haryana"),
    ("are there more ghost nodes in Delhi than Haryana", ("circle",), (), "are there ghost nodes in Delhi and Haryana"),
    ("compare MW nodes vendor wise in Gujarat and Kerala", ("circle",), ("vendor",), "MW nodes in Gujarat and Kerala"),
    ("How many 4G and 5G cells are present in each circle", ("4G", "5G"), ("circle",), "How many 4G cells are present"),
    ("compare with Bihar", ("circle",), (), "with Bihar"),
    ("circle and vendor wise MW nodes in Gujarat and Kerala", ("circle",), ("vendor",), "MW nodes in Gujarat and Kerala"),
])
def test_side_by_side(question, versus, by, rest):
    agg, left = _read(question)
    assert (agg.versus, agg.by) == (versus, by) and left == rest


@pytest.mark.parametrize("question", [
    "ghost nodes in Bihar", "How do I filter the inventory by vendor and technology?", "filter by vendor", "Compare",
    "nodes by vendor Nokia", "Show planned vs configured MW link mismatches for Punjab", "planned vs configured mw report",
    "difference between 4G and 5G", "Explain N2 vs N3.", "Show the parent BSC of each BTS in Haryana",
    "compare MW nodes in Delhi and MW hops in Punjab", "Compare Nokia 4G cells in Maharashtra with Ericsson 5G cells in Gujarat", "Compare Nokia in Karnataka vs Ericsson in Mumbai",
    "Show the last 30 days trend of total 5G sites by circle.", "Compare RSL of this MW link for the last 7 days.",
    "how many MW nodes in Bihar", "overall total count of RAN node inventory across all circles", "4G and 5G cells in Punjab",
    "How does NETIQ calculate the stitch percentage?", "Can two people share one login?", "what does vendor wise mean",
    "Where do I see the most critical issues first?", "What is the market share of each mobile operator in India?",
    "column wise count of RAN site report", "Which circles had the largest increase in missing VLAN records this week?",
    "Which cells lack a radio unit, and which RRU is most likely?", "Give me today's top 10 data-quality issues.",
])
def test_other_questions_are_left_alone(question):
    assert find_aggregation(question) == (None, question)


@pytest.mark.parametrize("report,said,question,field", [
    ("MW_CAPACITY_HOP", "capacity", "capacity wise hop count", "hopCapacity"),
    ("MW_UBR_NODE_INVENTORY", "vendor", "", "vendor"),
    ("MW_UBR_NODE_INVENTORY", "manufacturer", "", "vendor"),
    ("RAN_NODE_INVENTORY", "node type", "", "nodeType"),
    ("RAN_NODE_INVENTORY", "type", "", "nodeType"),
    ("RAN_BOARD_HARDWARE", "board type", "", "board_name"),  # NETIQ's board name is the kind of board
    ("FTTH_HARDWARE", "board type", "", "boardType"),
])
def test_the_report_s_own_column_for_the_words(report, said, question, field):
    assert split_column(load_report_definition(report), said, question)[0]["field"] == field


def test_a_column_the_report_does_not_have_names_the_ones_it_has():
    column, says = split_column(load_report_definition("MW_UBR_NODE_INVENTORY"), "foo", "")
    assert column is None and "'foo'" in says and "Node Type, Vendor" in says
