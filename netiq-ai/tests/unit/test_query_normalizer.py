import pytest

from app.orchestrator.query_normalizer import normalize_query


@pytest.mark.parametrize("typed, understood", [
    ("wat tym is it", "what time is it"),
    ("pls shw 4G cells in delih", "please show 4G cells in delhi"),
    ("bro hw mny sitse in biahr?", "how many sites in bihar?"),
    ("comapre vendr invnetory", "compare vendor inventory"),
    ("shwo dupliacte nodse plzzz", "show duplicate nodes please"),
    ("dlt the cell", "delete the cell"),
])
def test_chat_typing_is_understood(typed, understood):
    assert normalize_query(typed) == understood


@pytest.mark.parametrize("typed", [
    "Show eNodeB nodes for Delhi",
    "details of BH-BHI04 and 42326_DL",
    "MW links in HR, UP and WB",
    "kitne cells hai Bihar mein",
    "find node \"tym pls\"",
    "What is the CPLANE and UPLANE difference?",
])
def test_correct_text_and_ids_are_not_changed(typed):
    assert normalize_query(typed) == typed
