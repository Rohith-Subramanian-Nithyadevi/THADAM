"""One adapter for the local model runtime (F07, DECISIONS B3).

Ollama (development) and llama.cpp `llama-server` (demo) both speak the OpenAI-compatible
`/v1/chat/completions` API, so the same request goes to either. The runtime runs on this machine; nothing here
reaches the internet (ARCHITECTURE §6).

The request asks for JSON that follows a schema (`response_format: json_schema`). A runtime may ignore that
(the dossier reports Gemma 4 on Ollama doing so with thinking off), so callers must always validate the answer;
this module only moves text.

Errors never carry the model's answer or the prompt, so they can be logged.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import httpx

from app.config import Settings


class LlmUnavailable(Exception):
    """The runtime did not answer at all (not running, refused, connect timeout). Nothing was asked."""


class LlmError(Exception):
    """The runtime answered with an error, timed out while answering, or sent something unreadable."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class Reply:
    text: str
    model: str
    latency_ms: int
    tokens_in: int | None
    tokens_out: int | None


class LlmClient:
    def __init__(self, base_url: str, model: str, timeout: float, disable_thinking: bool = True,
                 max_tokens: int = 1024) -> None:
        self.base_url, self.model = base_url.rstrip("/"), model
        self.timeout, self.disable_thinking, self.max_tokens = timeout, disable_thinking, max_tokens

    def chat(self, system: str, user: str, schema: dict, schema_name: str) -> Reply:
        body = {
            "model": self.model, "temperature": 0, "stream": False, "max_tokens": self.max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": schema_name, "strict": True, "schema": schema}},
        }
        if self.disable_thinking:
            # OpenAI-compatible thinking switch; Ollama maps "none" to think=false for models that allow it.
            body["reasoning_effort"] = "none"
        started = time.monotonic()
        try:
            resp = httpx.post(f"{self.base_url}/chat/completions", json=body,
                              timeout=httpx.Timeout(self.timeout, connect=5.0))
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise LlmUnavailable(exc.__class__.__name__) from None
        except httpx.TimeoutException:
            raise LlmError("timeout") from None
        except httpx.HTTPError as exc:
            raise LlmError(f"transport_{exc.__class__.__name__}"[:40]) from None
        latency = int((time.monotonic() - started) * 1000)
        if resp.status_code == 404:  # model not downloaded, or wrong address: no complaint is at fault, so the work waits
            raise LlmUnavailable("http_404")
        if resp.status_code != 200:
            raise LlmError(f"http_{resp.status_code}")
        try:
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            if not isinstance(text, str):
                raise TypeError
        except (ValueError, KeyError, IndexError, TypeError):
            raise LlmError("unreadable_reply") from None
        usage = data.get("usage") or {}
        return Reply(text=text, model=str(data.get("model") or self.model), latency_ms=latency,
                     tokens_in=usage.get("prompt_tokens"), tokens_out=usage.get("completion_tokens"))

    def model_digest(self) -> str | None:
        """The model file's digest, for reproducibility. Ollama reports it at /api/tags; llama-server does not
        report one, so the answer there is None (stored as NULL = not known), never a made-up value."""
        root = self.base_url.removesuffix("/v1")
        try:
            resp = httpx.get(f"{root}/api/tags", timeout=5.0)
            if resp.status_code != 200:
                return None
            for m in resp.json().get("models", []):
                if self.model in (m.get("name"), m.get("model")):
                    digest = m.get("digest")
                    return str(digest)[:128] if digest else None
        except (httpx.HTTPError, ValueError, AttributeError):
            return None
        return None


def client_for(settings: Settings) -> LlmClient:
    return LlmClient(settings.llm_base_url, settings.llm_model, timeout=settings.llm_timeout_seconds,
                     disable_thinking=settings.llm_disable_thinking, max_tokens=settings.llm_max_tokens)
