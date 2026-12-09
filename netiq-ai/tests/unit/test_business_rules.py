"""Business rules (configs/business_rules.yaml): the file passes its checks and real questions find their rules."""
import pytest
from pydantic import ValidationError

from src.schemas.business_rules import BusinessRules
from src.settings import loader

RULES = loader.load_business_rules()
EXAMPLES = [(r.id, q) for r in RULES.business_rules for q in r.examples]


def _ids(question):
    return {r.id for r in RULES.find(question)}


@pytest.mark.parametrize("rule_id, question", EXAMPLES)
def test_every_real_example_question_finds_its_rule(rule_id, question):
    assert rule_id in _ids(question)


def test_rules_without_an_example_are_reached_through_another_rule():
    linked = {i for r in RULES.business_rules for i in r.also_use}
    assert {r.id for r in RULES.business_rules if not r.examples} <= linked


@pytest.mark.parametrize("question, expected", [
    ("Share all the details of a site BH-BHI04", {"site_details", "board", "mw_node", "cell"}),  # Q1
    ("Which RAN nodes are installed at BH-BHI04?", {"ran_node", "operational_status", "vendor"}),  # Q2
    ("What percentage of links are not deployed as per plan in UE circle ?", {"not_deployed_as_per_plan"}),  # Q25
    ("How many sites have been removed since past 3 weeks in UW circle", {"removed_site", "time_window"}),  # Q33
])
def test_netiq_team_questions_bring_in_what_their_answers_need(question, expected):
    assert expected <= _ids(question)


@pytest.mark.parametrize("question", ["What is NetIQ ?", "How can you help me?",
                                      "What happens when a user's report permission is removed?"])
def test_general_questions_find_no_rule(question):
    assert _ids(question) == set()


def test_conflicts_carry_what_the_ai_does():
    conflicts = [r for r in RULES.business_rules if "conflict_with_netiq_team" in r.gap_types]
    assert conflicts and all(r.ai_does_for_now for r in conflicts)


def _rule(**changes):
    rule = {"id": "x", "word": "X", "match_words": ["x"], "area": "a", "priority": "high", "meaning": "m",
            "counting_rule": "c", "netiq_report": "r", "fetch_status": "available", "based_on": "NETIQ code"}
    return rule | changes


@pytest.mark.parametrize("rules", [
    [_rule(gap="something missing")],  # gap without what the AI does
    [_rule(fetch_status="api_not_allowed", gap="g", gap_types=["missing_in_netiq"], ai_does_for_now="a",
           who_can_close="our_team")],  # not on the allowed list, but gap type does not say so
    [_rule(), _rule()],  # same id twice
    [_rule(also_use=["nope"])],  # link to a rule that does not exist
    [_rule(colour="red")],  # unknown field (a typo)
    [_rule(fetch_status="yes")],  # unknown code
])
def test_bad_rules_are_refused(rules):
    with pytest.raises(ValidationError):
        BusinessRules.model_validate({"business_rules": rules})


def test_loader_refuses_a_bad_file(tmp_path, monkeypatch):
    (tmp_path / "business_rules.yaml").write_text("business_rules: []\n", encoding="utf-8")
    monkeypatch.setattr(loader, "settings", loader.settings.model_copy(update={"config_dir": tmp_path}))
    loader.load_business_rules.cache_clear()
    try:
        with pytest.raises(loader.ConfigurationError):
            loader.load_business_rules()
    finally:
        loader.load_business_rules.cache_clear()  # the next caller reads the real file again
