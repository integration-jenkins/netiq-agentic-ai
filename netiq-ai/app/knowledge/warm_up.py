"""Warm up the knowledge path when the server starts, so the first question is not slow.

Cold, the first knowledge question took 14-23 s on the dev laptop: opening ChromaDB, building the
keyword index and loading the embedding and reranker models (about 3 s together), then loading the
LLM into Ollama. This runs one search and loads the LLM in a background thread at start-up.
"""
from __future__ import annotations

import logging
import threading
import time

import httpx

from src.settings.loader import load_knowledge_config, load_models_config

log = logging.getLogger(__name__)


def warm_up() -> None:
    """One real search (index, keyword index, embedding model, reranker) and one empty LLM prompt."""
    t = time.perf_counter()
    from app.knowledge import retrieval

    result = retrieval.retrieve("What is NETIQ?")  # never raises; it logs its own failures
    llm = "loaded"
    try:
        models = load_models_config()
        base_url = str(models.get("ollama_base_url", "http://127.0.0.1:11434")).rstrip("/")
        # Ollama loads a model into memory when it gets an empty prompt.
        httpx.post(f"{base_url}/api/generate",
                   json={"model": models["roles"]["knowledge_agent"]["model"], "prompt": "", "stream": False},
                   timeout=float(models.get("timeout_seconds", 60))).raise_for_status()
    except Exception as exc:
        llm = type(exc).__name__
    log.info("knowledge_warm_up", extra={"retrieval_status": result.status, "llm": llm,
                                         "ms": round((time.perf_counter() - t) * 1000)})


def start_warm_up() -> threading.Thread | None:
    """Start the warm-up in a background thread (the server does not wait for it), unless switched off."""
    if not (load_knowledge_config().get("retrieval") or {}).get("warm_up_on_start", True):
        return None
    thread = threading.Thread(target=warm_up, name="knowledge-warm-up", daemon=True)
    thread.start()
    return thread
