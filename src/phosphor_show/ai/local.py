# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""A model on this computer. Two ways, both off until the user chooses one:

  Load a model    a .gguf file the user picks, run by llama.cpp's `llama-server` (the user's own,
                  or the copy Phosphor Local AI fetched). Eject stops it.
  Use one that is running    Phosphor Local AI, LM Studio, Ollama or any server with the OpenAI
                  chat interface, on this computer.

This is the only file in Show that opens an internet-type connection, and it refuses every address
except this computer's own (127.0.0.1). Proxies are ignored, so nothing can be sent round that.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

# port: who usually answers there
KNOWN = {8083: "Phosphor Local AI", 8081: "Strata", 1234: "LM Studio", 11434: "Ollama", 8080: "llama.cpp"}
_open = urllib.request.build_opener(urllib.request.ProxyHandler({}), type("NoRedirect", (urllib.request.HTTPRedirectHandler,), {"redirect_request": lambda *a, **k: None})).open


class ModelError(RuntimeError):
    pass


def _ask(port: int, path: str, body: dict | None = None, timeout: float = 2.0):
    if not 0 < int(port) < 65536:
        raise ModelError("That isn't a port number.")
    request = urllib.request.Request(f"http://127.0.0.1:{int(port)}{path}", data=json.dumps(body).encode() if body else None,
                                     headers={"Content-Type": "application/json"})
    try:
        with _open(request, timeout=timeout) as r:
            return json.loads(r.read(16 << 20))
    except urllib.error.HTTPError as e:
        raise ModelError(f"The model's server said no ({e.code}): {e.read(400).decode('utf-8', 'replace')}") from e
    except (OSError, ValueError) as e:
        raise ModelError(f"No usable answer from the model ({e}).") from e


def running() -> list[tuple[int, str, str]]:
    """(port, who, model) for every server found on this computer."""
    out = []
    for port, who in KNOWN.items():
        try:
            models = _ask(port, "/v1/models", timeout=.4).get("data") or []
        except (ModelError, AttributeError):
            continue
        out.append((port, who, Path(str(models[0].get("id", ""))).name if models else ""))
    return out


def find_server() -> str | None:
    found = os.environ.get("PSHOW_LLAMA") or shutil.which("llama-server")
    if found:
        return found
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "phosphor/llama.cpp"
    for path in [base / "current/llama-server", *sorted(base.glob("*/llama-server"), reverse=True)]:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


class Model:
    """Something that answers."""

    def __init__(self, port: int, name: str, process: subprocess.Popen | None = None):
        self.port, self.name, self.process = port, name, process

    @classmethod
    def load(cls, gguf: str, stop=lambda: False, wait: float = 300) -> "Model":
        server = find_server()
        if not server:
            raise ModelError("llama.cpp's llama-server isn't on this computer. Phosphor Local AI brings it along: install that and load a model once, or use a model that is already running.")
        with open(gguf, "rb") as f:
            if f.read(4) != b"GGUF":
                raise ModelError(f"{Path(gguf).name} isn't a GGUF model file.")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env = {k: v for k, v in os.environ.items() if k not in ("LD_LIBRARY_PATH", "PYTHONHOME", "PYTHONPATH", "FONTCONFIG_FILE")}
        process = subprocess.Popen([server, "-m", gguf, "--host", "127.0.0.1", "--port", str(port), "-c", "8192", "--jinja"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, env=env, start_new_session=True)
        model = cls(port, Path(gguf).name, process)
        until = time.monotonic() + wait
        while time.monotonic() < until and not stop():
            if process.poll() is not None:
                raise ModelError("The model didn't load. It may be too big for this computer's memory, or damaged.")
            try:
                _ask(port, "/health", timeout=1)
                return model
            except ModelError:
                time.sleep(.3)
        model.eject()
        raise ModelError("Stopped." if stop() else "The model took too long to load.")

    def chat(self, messages: list[dict], schema: dict | None = None, timeout: float = 600) -> str:
        body = {"messages": messages, "temperature": .3, "stream": False, "max_tokens": 3000}
        if self.name and not self.process:
            body["model"] = self.name
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}
        try:
            return _ask(self.port, "/v1/chat/completions", body, timeout)["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError) as e:
            raise ModelError("The model's answer had an unexpected shape.") from e

    def eject(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(5)
