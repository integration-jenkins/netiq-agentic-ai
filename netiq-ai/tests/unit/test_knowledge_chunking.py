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
