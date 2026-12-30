"""precision@k and recall@k of the document search (scripts/eval_retrieval.py)."""
from scripts.eval_retrieval import precision_recall

A, B = ("guide.md", "4.1"), ("guide.md", "7")


def _passages(*sections):
    return [{"source_file": "guide.md", "section": s} for s in sections]


def test_precision_counts_right_passages_and_recall_counts_right_sections():
    found = _passages("4.1.2", "9", "4.1", "7.3", "2")  # two passages of 4.1, one of 7, two others
    assert precision_recall(found, [A, B], 1) == (1.0, 0.5)
    assert precision_recall(found, [A, B], 3) == (2 / 3, 0.5)  # 4.1 twice is one section found
    assert precision_recall(found, [A, B], 5) == (3 / 5, 1.0)


def test_nothing_right_or_nothing_sent():
    assert precision_recall(_passages("40.1", "70"), [A, B], 5) == (0.0, 0.0)  # 40.1 is not a part of 4.1
    assert precision_recall([], [A], 5) == (0.0, 0.0)


def test_a_section_named_twice_counts_once_and_fewer_passages_still_divide_by_k():
    assert precision_recall(_passages("4.1"), [A, A], 5) == (1 / 5, 1.0)
