"""The knowledge path is warmed up when the server starts, so the first real question is not slow."""
import threading

import httpx
from fastapi.testclient import TestClient

import app.knowledge.retrieval as retrieval_package
from app.knowledge import warm_up as warm
from app.knowledge.retrieval.schemas import RetrievalResult
from src.settings.loader import load_models_config


def test_warm_up_runs_one_search_and_loads_the_knowledge_llm(monkeypatch):
    searched, posted = [], []
    monkeypatch.setattr(retrieval_package, "retrieve", lambda q, **kw: searched.append(q) or RetrievalResult("FOUND", q))

    class Ok:
        def raise_for_status(self):
            return None

    monkeypatch.setattr(httpx, "post", lambda url, json, timeout: posted.append((url, json)) or Ok())
    warm.warm_up()
    models = load_models_config()
    assert len(searched) == 1
    assert posted == [(models["ollama_base_url"].rstrip("/") + "/api/generate",
                       {"model": models["roles"]["knowledge_agent"]["model"], "prompt": "", "stream": False})]


def test_warm_up_never_raises_when_ollama_and_the_index_are_down(monkeypatch):
    monkeypatch.setattr(retrieval_package, "retrieve",
                        lambda q, **kw: RetrievalResult("RETRIEVAL_ERROR", q, error="index_unavailable"))

    def refused(*args, **kwargs):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(httpx, "post", refused)
    warm.warm_up()  # must simply return


def test_server_start_runs_the_warm_up_in_the_background(monkeypatch):
    from src.api.app import create_app

    ran = threading.Event()
    monkeypatch.setattr(warm, "warm_up", ran.set)
    with TestClient(create_app()):
        assert ran.wait(timeout=5)


def test_warm_up_can_be_switched_off_in_the_settings(monkeypatch):
    ran = []
    monkeypatch.setattr(warm, "warm_up", lambda: ran.append(1))
    monkeypatch.setattr(warm, "load_knowledge_config", lambda: {"retrieval": {"warm_up_on_start": False}})
    assert warm.start_warm_up() is None and ran == []
