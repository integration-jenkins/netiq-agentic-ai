"""Thinking stays on for the knowledge agent without starving or failing the answer."""
import json

import httpx
import pytest

from src.adapters.llm.provider import OllamaProvider


def _provider(handler):
    return OllamaProvider(transport=httpx.MockTransport(handler))


def _ok(text, reason="stop"):
    return httpx.Response(200, json={"response": text, "done": True, "done_reason": reason,
                                     "eval_count": 5, "eval_duration": 50_000_000})


@pytest.mark.anyio
async def test_knowledge_role_keeps_thinking_and_gets_room_for_it():
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return _ok("answer")

    await _provider(handler).generate("q", role="knowledge_agent", max_tokens=80)
    assert seen[0]["think"] is True
    assert seen[0]["options"]["num_predict"] >= 320


@pytest.mark.anyio
async def test_model_that_cannot_think_is_asked_once_then_remembered():
    seen = []

    def handler(req):
        body = json.loads(req.content)
        seen.append(body)
        if body.get("think"):
            return httpx.Response(400, json={"error": "model does not support thinking"})
        return _ok("answer")

    p = _provider(handler)
    assert (await p.generate("q", role="knowledge_agent", max_tokens=80)).response_text == "answer"
    assert len(seen) == 2 and "think" in seen[0] and "think" not in seen[1]
    await p.generate("q", role="knowledge_agent", max_tokens=80)
    assert len(seen) == 3 and "think" not in seen[2]  # no failed call the second time


@pytest.mark.anyio
async def test_empty_answer_after_thinking_hit_the_limit_is_retried_without_thinking():
    seen = []

    def handler(req):
        body = json.loads(req.content)
        seen.append(body)
        return _ok("", "length") if body.get("think") else _ok("short answer")

    res = await _provider(handler).generate("q", role="knowledge_agent", max_tokens=80)
    assert res.response_text == "short answer"
    assert seen[1]["think"] is False and seen[1]["options"]["num_predict"] == 80


@pytest.mark.anyio
async def test_wait_until_idle_returns_when_no_question_is_running():
    await _provider(lambda r: _ok("x")).wait_until_idle(poll_seconds=0.01)
