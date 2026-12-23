"""Must-pass cases of the orchestrator test set (tests/datasets/orchestrator_testset.jsonl, "must_pass": true).

The whole set is scored with `python -m scripts.eval_orchestrator`; these cases must never fail. The AI model is
replaced by a stand-in (no Ollama needed), so a case checks the route, report, filters, status and refusal text.
"""
import pytest

from scripts.eval_orchestrator import chat_service_without_model, load_cases, run_case

MUST_PASS = [case for case in load_cases() if case.get("must_pass")]

CASES = [pytest.param(case, id=case["id"]) for case in MUST_PASS]


def test_the_test_set_has_must_pass_cases():
    assert len(MUST_PASS) >= 30


@pytest.fixture(scope="module")
def service():
    return chat_service_without_model()


@pytest.mark.anyio
@pytest.mark.parametrize("case", CASES)
async def test_must_pass_case(case, service):
    result = await run_case(case, service)
    assert result["passed"], (f"{case['question']!r} failed {result['failed']}: got {result['got_route']} / "
                              f"{result['got_report']} / {result['got_status']} / {result['got_filters']}")
