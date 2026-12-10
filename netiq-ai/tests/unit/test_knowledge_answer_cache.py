import pytest

from app.llms import knowledge_agent as ka
from app.llms.knowledge_agent import KnowledgeAgent, KnowledgeDocument
from src.adapters.llm.provider import LLMMetrics, LLMResult


class FakeClient:
    def __init__(self):
        self.calls = 0

    async def generate_completion(self, **kw):
        self.calls += 1
        return LLMResult(model="m", response_text="NETIQ audits network inventory.",
                         metrics=LLMMetrics(total_duration_seconds=0.1))


DOC = KnowledgeDocument(doc_id="d1", title="t", domain="NETIQ", content="NETIQ audits network inventory.")


@pytest.mark.anyio
async def test_same_question_and_evidence_calls_the_model_once(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(ka, "default_llm_client", fake)
    agent = KnowledgeAgent()
    a = await agent.answer_question("What does NETIQ do?", documents=[DOC])
    b = await agent.answer_question("What does NETIQ do?", documents=[DOC])
    assert a == b and fake.calls == 1


@pytest.mark.anyio
async def test_different_evidence_or_history_is_not_served_from_cache(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(ka, "default_llm_client", fake)
    agent = KnowledgeAgent()
    other = KnowledgeDocument(doc_id="d2", title="t", domain="NETIQ", content="Other text.")
    await agent.answer_question("What does NETIQ do?", documents=[DOC])
    await agent.answer_question("What does NETIQ do?", documents=[other])
    await agent.answer_question("What does NETIQ do?", documents=[DOC], history="User: hi")
    assert fake.calls == 3
