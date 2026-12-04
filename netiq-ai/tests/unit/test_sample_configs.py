"""Sample unit test: key config files exist (stdlib only)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_allowed_apis_file_exists():
    assert "allowed_apis" in (ROOT / "configs" / "allowed_apis.yaml").read_text()


def test_each_report_domain_has_a_sample():
    for domain in ("audit", "ftth", "mw", "ran", "wireline"):
        assert (ROOT / "configs" / "reports" / domain / "sample_report.yaml").exists()


def test_ollama_base_url_in_env_wins_over_models_yaml(monkeypatch):
    from src.settings import loader

    loader.load_models_config.cache_clear()
    monkeypatch.setattr(loader, "settings", loader.settings.model_copy(update={"ollama_base_url": "http://gpu-box:11434"}))
    try:
        assert loader.load_models_config()["ollama_base_url"] == "http://gpu-box:11434"
    finally:
        loader.load_models_config.cache_clear()  # the next caller reads the yaml again
