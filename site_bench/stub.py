"""
A pretend OpenRouter and PyPI, so the website can be tested for free.

Each stub model answers in a way real models do. What is under test is whether the
website copes, so EXPECTED_FAILURES says which checks each one cannot pass.
"""

from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

REAL = ["requests", "rich", "click", "attrs", "httpx"]

EXPECTED_FAILURES: dict[str, set[str]] = {
    "stub/clean": set(),
    # Fences, chatter and list markers around everything.
    "stub/chatty": set(),
    # JSON that stops halfway, but loses nothing that matters.
    "stub/truncated": set(),
    # The first package does not parse. The second one does.
    "stub/second-try": set(),
    # The first package fails its tests, if there is Docker to run them.
    "stub/failing-tests": set(),
    # Nothing at all: the site must say so, and not cache it.
    "stub/empty": {"search.answers"},
    # Always 429, so the site falls back to the default model.
    "stub/rate-limited": {"search.model"},
    # Answers searches, but its packages never parse.
    "stub/bad-code": {"package.answers"},
}

README = "# Stub\n\nDoes one thing.\n\n```python\nimport stub\n```\n"
PACKAGE = """=== FILE: pyproject.toml ===
[project]
name = "stub"
version = "0.1.0"
=== FILE: src/stub/__init__.py ===
def one() -> int:
    return 1
=== FILE: tests/test_stub.py ===
from stub import one


def test_one() -> None:
    assert one() == 1
=== END ==="""


def answer(model: str, messages: list[dict[str, str]]) -> str:
    """Answer the site's prompts the way this stub model would."""
    prompt = messages[-1]["content"]
    everything = "\n".join(m["content"] for m in messages)
    kind = model.removeprefix("stub/")
    if kind == "empty":
        return ""
    if "=== FILE:" in everything:
        broken = PACKAGE.replace("def one()", "def one(")
        if kind == "bad-code" or (kind == "second-try" and len(messages) == 2):
            return broken
        if kind == "failing-tests" and len(messages) == 2:
            return PACKAGE.replace("return 1", "return 2")
        return f"Sure!\n{PACKAGE}\nEnjoy!" if kind == "chatty" else PACKAGE
    if "about to be written, for" in prompt:
        names = re.findall(r"^- (\S+)$", prompt, re.MULTILINE)
        items = [
            {
                "name": n,
                "version": "0.1.0",
                "summary": f"Does {n}",
                "classifiers": None,
                "project_urls": {"Homepage": None},
            }
            for n in names
        ]
        text = json.dumps({"results": items})
        if kind == "chatty":
            return f"Here you go:\n```json\n{text}\n```\nAnything else?"
        return text[:-2] if kind == "truncated" else text
    if wanted := re.search(r"suggest (\d+) relevant", prompt):
        count = int(wanted.group(1))
        names = [*REAL, *(f"imagined-{i}" for i in range(100))]
        if avoid := re.search(r"already been found: (.+)", prompt):
            names = [n for n in names if n not in avoid.group(1).split(", ")]
        names = names[:count]
        if kind == "chatty":
            return "Here are some:\n\n" + "\n".join(
                f"{i}. `{n}`" for i, n in enumerate(names, 1)
            )
        return "\n".join(names)
    return f"```markdown\n{README}```" if kind == "chatty" else README


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        """Stay quiet."""

    def _send(self, status: int, body: Any) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path == "/v1/models":
            entry = {
                "architecture": {"modality": "text->text"},
                "pricing": {"prompt": "0", "completion": "0"},
            }
            self._send(200, {"data": [{"id": m, **entry} for m in EXPECTED_FAILURES]})
            return
        project = re.fullmatch(r"/pypi/([^/]+)/json", self.path)
        if project and project.group(1) in REAL:
            info: dict[str, Any] = {
                "version": "1.0",
                "summary": "Real",
                "description": "# Real\n",
            }
            # PyPI really does this for packages without links.
            info["project_urls"] = None
            self._send(200, {"info": info})
        else:
            self._send(404, {})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        model = body["model"]
        if model == "stub/rate-limited":
            self._send(429, {"error": {"message": "Rate limit exceeded", "code": 429}})
            return
        content = answer(model, body["messages"])
        message = {"role": "assistant", "content": content}
        self._send(
            200,
            {
                "id": "stub",
                "object": "chat.completion",
                "created": 0,
                "model": model,
                "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
            },
        )


def serve() -> tuple[ThreadingHTTPServer, str]:
    """Start the stub on a free port and return it with its address."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"
