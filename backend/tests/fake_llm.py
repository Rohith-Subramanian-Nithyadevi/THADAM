"""TEST FIXTURE ONLY: a fake OpenAI-compatible model runtime for the F07 tests.

It answers from a script the test sets, never from a model, and records every request so the tests can check
what THADAM sends. Two flavours: "ollama" (also answers /api/tags with a model digest, as Ollama does) and
"llama-server" (only the OpenAI-compatible routes). Application code never imports this file.
"""
from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeRuntime:
    def __init__(self, flavour: str = "ollama", model: str = "qwen3:4b") -> None:
        self.flavour, self.model = flavour, model
        # str = message content to return; int = HTTP status to fail with; callable(user message) -> str
        self.replies: list = []
        self.default: str | None = None
        self.requests: list[dict] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep test output quiet
                pass

            def _send(self, status: int, body: dict) -> None:
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/v1/models":
                    return self._send(200, {"object": "list", "data": [{"id": fake.model, "object": "model"}]})
                if self.path == "/api/tags" and fake.flavour == "ollama":
                    return self._send(200, {"models": [{"name": fake.model, "model": fake.model,
                                                        "digest": "SYNTHETIC0digest" + "0" * 48}]})
                return self._send(404, {"error": "not found"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append({"path": self.path, "body": body})
                if self.path != "/v1/chat/completions":
                    return self._send(404, {"error": "not found"})
                reply = fake.replies.pop(0) if fake.replies else fake.default
                if reply is None:
                    return self._send(500, {"error": "no scripted reply"})
                if isinstance(reply, int):
                    return self._send(reply, {"error": "scripted failure"})
                if callable(reply):
                    reply = reply(next(m["content"] for m in body["messages"] if m["role"] == "user"))
                return self._send(200, {
                    "id": "chatcmpl-test", "object": "chat.completion", "model": fake.model,
                    "choices": [{"index": 0, "finish_reason": "stop",
                                 "message": {"role": "assistant", "content": reply}}],
                    "usage": {"prompt_tokens": 321, "completion_tokens": 45, "total_tokens": 366}})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}/v1"

    def __enter__(self) -> "FakeRuntime":
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.server.shutdown()
        self.server.server_close()

    def user_message(self, i: int = -1) -> str:
        return next(m["content"] for m in self.requests[i]["body"]["messages"] if m["role"] == "user")

    def system_message(self, i: int = -1) -> str:
        return next(m["content"] for m in self.requests[i]["body"]["messages"] if m["role"] == "system")


CANDIDATE = re.compile(r'\{"id": "(c\d+)", "type": "([a-z_]+)", "value": "([^"]*)"(?:, "as_written": "(?:[^"\\]|\\.)*")?'
                       r'(?:, "host_kind": "[a-z_]+")?\}')


def candidates(user_message: str) -> dict[tuple[str, str], str]:
    """(type, value) -> candidate id, read from the prompt THADAM sent."""
    return {(t, v): i for i, t, v in CANDIDATE.findall(user_message)}


def answer(labels=(), missed=()) -> str:
    """A well-formed model answer. labels: (candidate id, role, evidence); missed: (type, value, role, evidence)."""
    return json.dumps({"labels": [{"id": i, "role": r, "evidence": e} for i, r, e in labels],
                       "missed": [{"type": t, "value": v, "role": r, "evidence": e} for t, v, r, e in missed]})
