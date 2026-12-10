"""The question embedding is computed once per store and text; stores never share vectors."""
from app.knowledge.retrieval import vector_search


class CountingStore:
    def __init__(self, value: float) -> None:
        self.calls = 0
        self.value = value

    def _embed(self, texts):
        self.calls += 1
        return [[self.value, 0.0] for _ in texts]


def test_same_question_is_embedded_once():
    store = CountingStore(1.0)
    first = vector_search.embed_query(store, "What is RSL?", "instr")
    second = vector_search.embed_query(store, "What is RSL?", "instr")
    assert first == second == [1.0, 0.0]
    assert store.calls == 1


def test_different_text_or_instruction_is_a_new_embedding():
    store = CountingStore(1.0)
    vector_search.embed_query(store, "What is RSL?", "")
    vector_search.embed_query(store, "What is RSL?", "instr")
    vector_search.embed_query(store, "What is a VLAN?", "")
    assert store.calls == 3


def test_stores_do_not_share_cached_vectors():
    a, b = CountingStore(1.0), CountingStore(2.0)
    assert vector_search.embed_query(a, "q") == [1.0, 0.0]
    assert vector_search.embed_query(b, "q") == [2.0, 0.0]


def test_returned_vector_can_be_modified_without_poisoning_the_cache():
    store = CountingStore(1.0)
    v = vector_search.embed_query(store, "q")
    v[0] = 99.0
    assert vector_search.embed_query(store, "q") == [1.0, 0.0]


def test_cache_is_bounded(monkeypatch):
    monkeypatch.setattr(vector_search, "_EMBED_CACHE_SIZE", 3)
    store = CountingStore(1.0)
    for i in range(10):
        vector_search.embed_query(store, f"question {i}")
    assert len(store._query_vectors) == 3
