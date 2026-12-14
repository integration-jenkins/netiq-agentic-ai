"""LLM provider adapter for local Ollama inference in NETIQ Agentic AI.

Architecture Role:
------------------
This module acts as the infrastructure adapter for local offline LLM inference.
It communicates with the Ollama REST API (`/api/generate`, `/api/chat`, `/api/tags`, `/api/show`),
gathers granular performance metrics (speed, latency, token throughput), and translates
low-level HTTP/JSON payloads into typed completion results.

Key Guarantees:
---------------
1. Configurable Model Name: The model name is a configuration setting and can be overridden.
2. Speed and Quality Metrics: Captures wall duration, eval tokens/sec, and prompt eval duration.
3. Concurrency Limits: Enforces bounded async concurrency via semaphore to protect GPU VRAM.
4. Fail-Closed Error Handling: Cleanly maps connection, model-missing, and timeout errors without leaking secrets.
"""

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from contextvars import ContextVar
from functools import lru_cache
from typing import Any
import httpx
from pydantic import BaseModel, ConfigDict, Field

from src.settings.env import settings
from src.settings.loader import load_models_config

log = logging.getLogger(__name__)  # -> logs/llm.log


class LLMMetrics(BaseModel):
    """Performance and speed metrics returned by Ollama runtime."""
    model_config = ConfigDict(frozen=True)

    total_duration_seconds: float = Field(..., description="Total wall-clock duration in seconds")
    eval_count_tokens: int = Field(default=0, description="Tokens generated in output response")
    eval_tokens_per_second: float = Field(default=0.0, description="Generation speed (eval tokens / sec)")
    prompt_eval_count_tokens: int = Field(default=0, description="Tokens processed in input prompt")
    prompt_eval_duration_seconds: float = Field(default=0.0, description="Prompt ingestion duration in seconds")


class LLMResult(BaseModel):
    """Normalized output from local LLM completion."""
    model_config = ConfigDict(frozen=True)

    model: str = Field(..., description="Actual model name used for generation")
    response_text: str = Field(..., description="Generated completion text")
    metrics: LLMMetrics = Field(..., description="Speed and latency performance metrics")
    done: bool = Field(default=True, description="Whether generation completed successfully")
    done_reason: str | None = Field(default=None, description="Optional completion stop reason (e.g. 'stop', 'length')")


class LLMProviderError(Exception):
    """Base exception for LLM provider errors."""
    pass


class OllamaConnectionError(LLMProviderError):
    """Raised when Ollama daemon cannot be reached."""
    pass


class OllamaModelNotFoundError(LLMProviderError):
    """Raised when requested model is not downloaded or available on Ollama."""
    pass


class OllamaTimeoutError(LLMProviderError):
    """Raised when an inference call times out."""
    pass


class OllamaConcurrencyLimitError(LLMProviderError):
    """Raised when concurrent inference capacity is saturated."""
    pass


_HAS_TURN: ContextVar[bool] = ContextVar("llm_has_turn", default=False)


@lru_cache(maxsize=None)
def _shared_queue(limit: int) -> asyncio.Semaphore:
    """One queue for every AI call in the process: answers and background chat summaries take turns."""
    return asyncio.Semaphore(limit)


class OllamaProvider:
    """Async client communicating with local Ollama daemon with concurrency and latency tracking."""

    def __init__(
        self,
        base_url: str | None = None,
        default_model: str | None = None,
        timeout_seconds: float | None = None,
        max_concurrency: int | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Initialize the Ollama provider adapter."""
        try:
            cfg = load_models_config()
            cfg_model = cfg.get("default_model")
            cfg_url = cfg.get("ollama_base_url")
            cfg_timeout = cfg.get("timeout_seconds")
        except Exception:
            cfg_model, cfg_url, cfg_timeout = None, None, None

        self.base_url = (base_url or cfg_url or settings.ollama_base_url).rstrip("/")
        self.default_model = default_model or cfg_model or settings.default_llm_model
        self.timeout = float(timeout_seconds or cfg_timeout or settings.llm_timeout_seconds)
        self.concurrency_limit = max_concurrency or settings.llm_max_concurrency
        self._semaphore = _shared_queue(self.concurrency_limit)
        self._no_think_models: set[str] = set()   # models Ollama said cannot think: never sent `think` again
        self._foreground = 0                      # user-facing calls running now (see wait_until_idle)

        self._transport = transport
        self._http: httpx.AsyncClient | None = None
        self._http_loop: asyncio.AbstractEventLoop | None = None

    @property
    def _client(self) -> httpx.AsyncClient:
        """One HTTP client per event loop: a client made in a loop that has closed fails with "Event loop is closed"."""
        loop = asyncio.get_running_loop()
        if self._http is None or self._http_loop is not loop:
            self._http, self._http_loop = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=httpx.Timeout(self.timeout, connect=5.0),
                transport=self._transport,
                limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
            ), loop
        return self._http

    @asynccontextmanager
    async def turn(self):
        """Wait for a turn with the AI model and keep it for several calls, so their time limit starts after the wait."""
        if _HAS_TURN.get():
            yield
            return
        async with self._semaphore:
            token = _HAS_TURN.set(True)
            try:
                yield
            finally:
                _HAS_TURN.reset(token)

    async def close(self) -> None:
        """Close HTTP client session."""
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    async def __aenter__(self) -> "OllamaProvider":
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.close()

    async def list_installed_models_detailed(self) -> list[dict[str, Any]]:
        """Fetch raw model metadata list (name, digest, size) from Ollama /api/tags."""
        try:
            resp = await self._client.get("/api/tags")
            if resp.status_code == 200:
                return resp.json().get("models", [])
            return []
        except httpx.RequestError as e:
            raise OllamaConnectionError(f"Failed to connect to Ollama at {self.base_url}: {e}") from e

    async def list_installed_models(self) -> list[str]:
        """Fetch list of model tags currently installed in local Ollama daemon."""
        models = await self.list_installed_models_detailed()
        return [m.get("name") for m in models if m.get("name")]

    async def get_running_models(self) -> list[dict[str, Any]]:
        """Query Ollama /api/ps for currently loaded models and VRAM usage."""
        try:
            resp = await self._client.get("/api/ps")
            if resp.status_code == 200:
                return resp.json().get("models", [])
            return []
        except httpx.RequestError as e:
            raise OllamaConnectionError(f"Failed to query running models at {self.base_url}: {e}") from e

    async def inspect_model(self, model_name: str) -> dict[str, Any]:
        """Query Ollama /api/show to inspect real physical model details."""
        try:
            resp = await self._client.post("/api/show", json={"name": model_name})
            if resp.status_code == 200:
                return resp.json()
            elif resp.status_code == 404:
                raise OllamaModelNotFoundError(f"Model '{model_name}' not found in Ollama repository.")
            else:
                raise LLMProviderError(f"Ollama returned HTTP {resp.status_code} during model inspection.")
        except httpx.RequestError as e:
            raise OllamaConnectionError(f"Failed to inspect model '{model_name}' at {self.base_url}: {e}") from e

    async def wait_until_idle(self, poll_seconds: float = 0.5, max_wait_seconds: float = 120.0) -> None:
        """Background work (chat summaries) calls this so it never competes with a question the user is waiting on.

        Ollama runs one prompt at a time per model, so a background call that starts first makes the user's
        answer wait for it (summaries took 3-69 s in llm.log).
        """
        waited = 0.0
        while self._foreground > 0 and waited < max_wait_seconds:
            await asyncio.sleep(poll_seconds)
            waited += poll_seconds

    async def generate(
        self,
        prompt: str,
        model: str | None = None,
        system_prompt: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        role: str | None = None,
        format: str | dict[str, Any] | None = None,
    ) -> LLMResult:
        """Execute text completion and return normalized result with speed metrics."""
        selected_model = model or self.default_model
        selected_temp = temperature if temperature is not None else 0.0
        selected_num_predict = max_tokens
        base_num_predict = max_tokens  # the limit without the thinking allowance
        selected_think: bool | None = None

        # Check role configurations from models.yaml
        if role:
            try:
                cfg = load_models_config()
                role_cfg = cfg.get("roles", {}).get(role, {})
                if not model and "model" in role_cfg:
                    selected_model = role_cfg["model"]
                if temperature is None and "temperature" in role_cfg:
                    selected_temp = float(role_cfg["temperature"])
                if max_tokens is None and "max_tokens" in role_cfg:
                    selected_num_predict = int(role_cfg["max_tokens"])
                base_num_predict = selected_num_predict
                if "think" in role_cfg:
                    selected_think = bool(role_cfg["think"])
                    # Thinking tokens count against num_predict. A tight answer limit (80) would be spent on the
                    # reasoning and leave an empty answer, so a thinking role gets its own, larger limit.
                    if selected_think and selected_num_predict and role_cfg.get("thinking_max_tokens"):
                        selected_num_predict = max(selected_num_predict, int(role_cfg["thinking_max_tokens"]))
            except Exception:
                pass

        # Normalize model name if alias or display name was provided
        try:
            from app.llms.model_registry import normalize_model_name
            normalized = normalize_model_name(selected_model)
            if normalized:
                selected_model = normalized
        except Exception:
            pass

        payload: dict[str, Any] = {
            "model": selected_model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": selected_temp,
            },
        }

        if system_prompt:
            payload["system"] = system_prompt
        if selected_think is not None and not (selected_think and selected_model in self._no_think_models):
            payload["think"] = selected_think
        if selected_num_predict:
            payload["options"]["num_predict"] = selected_num_predict
        if format:
            payload["format"] = format
        try:
            keep_alive = load_models_config().get("keep_alive")
        except Exception:
            keep_alive = None
        if keep_alive:
            payload["keep_alive"] = keep_alive

        async def post(body: dict[str, Any]) -> httpx.Response:
            try:
                return await self._client.post("/api/generate", json=body)
            except httpx.TimeoutException as te:
                raise OllamaTimeoutError(f"Inference request timed out after {self.timeout}s: {te}") from te
            except httpx.RequestError as re:
                raise OllamaConnectionError(
                    f"Cannot connect to local Ollama instance at {self.base_url}. Ensure 'ollama serve' is running."
                ) from re

        is_background = role == "chat_summarizer"
        if not is_background:
            self._foreground += 1
        try:
            return await self._generate_locked(payload, post, selected_model, role, prompt, base_num_predict)
        finally:
            if not is_background:
                self._foreground -= 1

    async def _generate_locked(self, payload: dict[str, Any], post: Any, selected_model: str,
                               role: str | None, prompt: str, base_num_predict: int | None) -> LLMResult:
        # Apply concurrency guard (one shared queue; a caller that already has a turn keeps it)
        async with self.turn():
            wall_start = time.perf_counter()
            log_fields = {"model": selected_model, "role": role or "default", "prompt_chars": len(prompt)}
            try:
                resp = await post(payload)
                # A model that cannot think answers HTTP 400 to `think`. Remember it and ask again without it,
                # so a later question does not pay for a failed call first.
                if resp.status_code == 400 and payload.get("think") and "think" in resp.text.lower():
                    self._no_think_models.add(selected_model)
                    payload = {k: v for k, v in payload.items() if k != "think"}
                    resp = await post(payload)

                # Thinking used the whole token limit and left no answer: ask once more without thinking
                # (bounded by the role's normal, small limit) rather than return an empty answer.
                if resp.status_code == 200 and payload.get("think"):
                    first = resp.json()
                    if not str(first.get("response", "")).strip() and first.get("done_reason") == "length":
                        retry = {**payload, "think": False}
                        retry["options"] = {**payload["options"]}
                        if base_num_predict:
                            retry["options"]["num_predict"] = base_num_predict
                        log.warning("llm_thinking_exhausted_limit", extra=log_fields)
                        resp = await post(retry)

                wall_duration = time.perf_counter() - wall_start

                if resp.status_code == 404:
                    raise OllamaModelNotFoundError(
                        f"Model '{selected_model}' not found on Ollama. Please install it offline via Ollama."
                    )
                elif resp.status_code != 200:
                    raise LLMProviderError(f"Ollama returned HTTP {resp.status_code}: {resp.text}")

                data = resp.json()
                eval_count = data.get("eval_count", 0)
                eval_duration_sec = data.get("eval_duration", 0) / 1e9
                tok_per_sec = (eval_count / eval_duration_sec) if eval_duration_sec > 0 else 0.0
                prompt_eval_count = data.get("prompt_eval_count", 0)
                prompt_eval_duration_sec = data.get("prompt_eval_duration", 0) / 1e9

                metrics = LLMMetrics(
                    total_duration_seconds=round(wall_duration, 4),
                    eval_count_tokens=eval_count,
                    eval_tokens_per_second=round(tok_per_sec, 2),
                    prompt_eval_count_tokens=prompt_eval_count,
                    prompt_eval_duration_seconds=round(prompt_eval_duration_sec, 4),
                )
            except Exception as exc:  # one llm.log line for a failed call too, then the same error as before
                log.warning("llm_call", extra={**log_fields, "status": "error", "error_type": type(exc).__name__,
                                               "error": str(exc)[:300],
                                               "latency_ms": round((time.perf_counter() - wall_start) * 1000)})
                raise

            log.info("llm_call", extra={**log_fields, "status": "ok", "latency_ms": round(wall_duration * 1000),
                                        "tokens_in": prompt_eval_count, "tokens_out": eval_count,
                                        "tokens_per_sec": metrics.eval_tokens_per_second})
            return LLMResult(
                model=selected_model,
                response_text=data.get("response", "").strip(),
                metrics=metrics,
                done=data.get("done", True),
                done_reason=data.get("done_reason"),
            )


# Default singleton provider instance
default_llm_provider = OllamaProvider()
