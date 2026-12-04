"""Verify that NETIQ's focused prompts and token budgets reach Ollama."""

import asyncio
import json

import httpx

from app.llms.llm_client import LLMClient
from src.adapters.llm.provider import OllamaProvider


def test_llm_client_sends_compact_role_prompts_with_bounded_output():
    requests = []

    def ollama_response(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "response": "REPORT",
                "eval_count": 1,
                "eval_duration": 1000000,
                "prompt_eval_count": 10,
                "prompt_eval_duration": 1000000,
                "done": True,
            },
        )

    provider = OllamaProvider(transport=httpx.MockTransport(ollama_response))
    client = LLMClient(provider=provider)

    async def send_requests() -> None:
        await client.classify_intent("Show RAN inventory")
        await client.select_report("Show 4G cells", ["RAN_CELL_4G"])
        await client.generate_sql("Count cells", "TABLE ran_cells (cell_id, circle)")
        await provider.close()

    asyncio.run(send_requests())

    classifier, selector, sql_agent = requests
    assert classifier["options"]["num_predict"] == 8
    assert classifier["think"] is False
    assert "COMPARISON" in classifier["system"]
    assert selector["options"]["num_predict"] == 24
    assert selector["think"] is False
    assert "never guess" in selector["system"]
    assert sql_agent["options"]["num_predict"] == 512
    assert "think" not in sql_agent
    assert "Never invent schema details" in sql_agent["system"]
    assert "Schema:" in sql_agent["prompt"]
