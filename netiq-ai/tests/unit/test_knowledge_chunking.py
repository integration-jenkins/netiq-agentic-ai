from app.knowledge.vector_store import _chunks


def test_chunks_preserve_text_and_overlap():
    text = " ".join(f"word{i}" for i in range(180))
    chunks = _chunks(text, size=220, overlap=40)
    assert len(chunks) > 1
    assert chunks[0].startswith("word0")
    assert chunks[-1].endswith("word179")
    assert all(chunks)
    # Each adjacent chunk shares some words because overlap is enabled.
    for left, right in zip(chunks, chunks[1:]):
        assert set(left.split()).intersection(right.split())


def test_empty_text_returns_no_chunks():
    assert _chunks("  \n  ", size=300, overlap=30) == []


def test_the_vector_store_never_sends_chromadb_usage_pings(monkeypatch, tmp_path):
    import chromadb
    from app.knowledge import vector_store

    seen = {}

    class ClientThatRecordsSettings:
        def __init__(self, path, settings=None):
            seen["settings"] = settings

        def get_or_create_collection(self, **kwargs):
            return object()

    monkeypatch.setattr(vector_store, "_paths", lambda: (tmp_path, []))
    monkeypatch.setattr(chromadb, "PersistentClient", ClientThatRecordsSettings)
    vector_store.OfflineKnowledgeStore()
    assert seen["settings"] is not None and seen["settings"].anonymized_telemetry is False


def test_the_knowledge_store_is_created_once_when_threads_ask_at_the_same_time(monkeypatch):
    # The start-up warm-up and the first chat question can ask for the store together.
    import threading
    import time

    from app.knowledge import vector_store

    made = []

    class SlowStore:
        def __init__(self):
            time.sleep(0.2)
            made.append(self)

    monkeypatch.setattr(vector_store, "OfflineKnowledgeStore", SlowStore)
    monkeypatch.setattr(vector_store, "_default_store", None)
    got = []
    threads = [threading.Thread(target=lambda: got.append(vector_store.get_knowledge_store())) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(made) == 1 and len(got) == 4 and all(store is made[0] for store in got)
