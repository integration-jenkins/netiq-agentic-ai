"""Optional cross-encoder reranking: ms-marco-MiniLM-L-6-v2 as ONNX on CPU (no torch needed).

A cross-encoder reads the question and one passage together and scores how well the passage answers it.
Measured 1 Dec 2026 on 200 approved questions, CPU only: right passage first 53% -> 63%, about 0.33 s
per question. onnxruntime and tokenizers are already installed with chromadb.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Callable

from .schemas import Passage

Scorer = Callable[[str, list[str]], list[float]]


class OnnxCrossEncoder:
    """Scores (question, passage) pairs with a local ONNX model; higher means more relevant."""

    def __init__(self, model_file: str | Path, tokenizer_file: str | Path, max_length: int = 512) -> None:
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self._np = np
        self.tokenizer = Tokenizer.from_file(str(tokenizer_file))
        self.tokenizer.enable_truncation(max_length=max_length)
        self.tokenizer.enable_padding()
        self.session = ort.InferenceSession(str(model_file), providers=["CPUExecutionProvider"])
        self._inputs = {i.name for i in self.session.get_inputs()}

    def __call__(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        encoded = self.tokenizer.encode_batch([(query, text) for text in texts])
        feeds = {"input_ids": [e.ids for e in encoded],
                 "attention_mask": [e.attention_mask for e in encoded],
                 "token_type_ids": [e.type_ids for e in encoded]}
        arrays = {k: self._np.array(v, dtype=self._np.int64) for k, v in feeds.items() if k in self._inputs}
        logits = self.session.run(None, arrays)[0]
        return [float(row[0]) for row in logits]


@lru_cache(maxsize=2)
def load(model_file: str, tokenizer_file: str, max_length: int = 512) -> OnnxCrossEncoder:
    """Loaded once per process; raises if the model files are missing."""
    missing = [f for f in (model_file, tokenizer_file) if not Path(f).is_file()]
    if missing:
        raise FileNotFoundError(f"reranker model file missing: {missing[0]}")
    return OnnxCrossEncoder(model_file, tokenizer_file, max_length)


def rerank(query: str, passages: list[Passage], scorer: Scorer, top_n: int) -> list[Passage]:
    """Re-order the first `top_n` passages by the scorer; any after them keep their place at the end."""
    head, tail = passages[:top_n], passages[top_n:]
    for p, score in zip(head, scorer(query, [p.text for p in head])):
        p.rerank_score = float(score)
    return sorted(head, key=lambda p: -(p.rerank_score or 0.0)) + tail
