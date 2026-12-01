"""BM25 keyword search over the same chunks (and chunk IDs) that ChromaDB stores."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any

from .metadata_filter import matches
from .schemas import Candidate

# Codes stay one token ("sop-ran-402", "9.10.6", "4g", "mw/ubr"); a trailing full stop is dropped.
_TOKEN = re.compile(r"[a-z0-9]+(?:[-./][a-z0-9]+)*")
_PARTS = re.compile(r"[-/]")
_STOPWORDS = frozenset(
    # English
    "a an and are as at be by can do does for from has have how i in into is it its me my of on or "
    "our so than that the their them then there these this to was we what when where which who why "
    "will with you your here please tell show give about"
    # Hinglish fillers seen in user questions
    " kya hai hain ka ki ke ko me mein se aur kaise kaun kab kyu kyun batao bata"
    .split()
)

Chunk = tuple[str, str, dict[str, Any]]  # (chunk_id, text, metadata)


def tokenize(text: str) -> list[str]:
    """Lowercase words without stopwords; codes with - or / also add their parts."""
    tokens: list[str] = []
    for token in _TOKEN.findall(text.lower()):
        if token not in _STOPWORDS:
            tokens.append(token)
        if _PARTS.search(token):
            tokens.extend(p for p in _PARTS.split(token) if p and p not in _STOPWORDS)
    return tokens


class BM25Index:
    """Okapi BM25 kept in memory; about 600 chunks build in well under a second."""

    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = 0.75) -> None:
        self.chunks = list(chunks)
        self.k1, self.b = k1, b
        self._tf = [Counter(tokenize(text)) for _, text, _ in self.chunks]
        self._len = [sum(tf.values()) for tf in self._tf]
        self._avg_len = sum(self._len) / len(self._len) if self._len else 0.0
        self._postings: dict[str, list[int]] = defaultdict(list)
        for i, tf in enumerate(self._tf):
            for term in tf:
                self._postings[term].append(i)
        n = len(self.chunks)
        self._idf = {t: math.log(1 + (n - len(ids) + 0.5) / (len(ids) + 0.5)) for t, ids in self._postings.items()}

    def search(self, query: str, top_n: int, filters: dict[str, Any] | None = None) -> list[Candidate]:
        scores: dict[int, float] = defaultdict(float)
        for term in set(tokenize(query)):
            for i in self._postings.get(term, ()):
                tf = self._tf[i][term]
                norm = 1 - self.b + self.b * self._len[i] / self._avg_len
                scores[i] += self._idf[term] * tf * (self.k1 + 1) / (tf + self.k1 * norm)
        ranked = sorted((i for i in scores if matches(self.chunks[i][2], filters)), key=lambda i: -scores[i])
        return [
            Candidate(chunk_id=self.chunks[i][0], text=self.chunks[i][1], metadata=self.chunks[i][2],
                      rank=rank, score=scores[i])
            for rank, i in enumerate(ranked[:top_n], start=1)
        ]


_cache: dict[str, Any] = {}


def index_for(store: Any, k1: float = 1.5, b: float = 0.75) -> BM25Index:
    """The BM25 index for the store's ChromaDB collection, rebuilt only when the collection changes.

    Built from the chunks ChromaDB already holds, so both searches always share the same chunk IDs.
    ponytail: the key is (collection id, chunk count); a re-ingest with the same count reuses the old
    index until restart. Use a content version from ingestion if that ever happens.
    """
    collection = store.collection
    key = (str(collection.id), collection.count(), k1, b)
    if _cache.get("key") != key:
        got = collection.get(include=["documents", "metadatas"])
        chunks = [(i, doc or "", dict(m or {})) for i, doc, m in zip(got["ids"], got["documents"], got["metadatas"])]
        _cache["index"], _cache["key"] = BM25Index(chunks, k1, b), key
    return _cache["index"]
