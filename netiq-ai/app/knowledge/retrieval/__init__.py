"""Hybrid retrieval: BM25 + vector search, RRF fusion, relevance gate and source references."""
from .retrieval_pipeline import retrieve
from .schemas import FOUND, NOT_FOUND, RETRIEVAL_ERROR, Passage, RetrievalResult, SourceReference

__all__ = ["retrieve", "FOUND", "NOT_FOUND", "RETRIEVAL_ERROR", "Passage", "RetrievalResult", "SourceReference"]
