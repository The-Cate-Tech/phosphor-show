# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Phosphor Link: JSON lines over $XDG_RUNTIME_DIR/phosphor-show.sock, a Unix socket that exists
only on this computer and only for this user (mode 0600). Off until the user allows it.

    request  {"id": 1, "tool": "status", "args": {}}
    reply    {"id": 1, "ok": true, "result": ...}   or   {"id": 1, "ok": false, "error": "..."}

The window listens; `phosphor-show call TOOL ARGS` is the other end.
"""

from __future__ import annotations

import json
import os
import socket
import threading
from pathlib import Path

MOST = 1 << 20
MOST_CLIENTS = 8


def path() -> Path | None:
    base = os.environ.get("XDG_RUNTIME_DIR")        # never /tmp, where another account could be first
    return Path(base, "phosphor-show.sock") if base else None


class Bus:
    """hand(tool, args) runs on a thread of its own and returns the result or raises."""

    def __init__(self, hand):
        self.hand, self.where = hand, path()
        if not self.where:
            raise RuntimeError("Phosphor Link needs a normal desktop session.")
        if self.where.exists():
            if _connect(self.where):
                raise RuntimeError("Another Phosphor Show window already has the link.")
            self.where.unlink()
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(str(self.where))
        os.chmod(self.where, 0o600)
        self.listener.listen(4)
        self.room = threading.Semaphore(MOST_CLIENTS)
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                client, _ = self.listener.accept()
            except OSError:
                return
            if not self.room.acquire(blocking=False):
                client.close()
                continue
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    def _serve(self, client: socket.socket) -> None:
        try:
            with client, client.makefile("rwb") as f:
                for line in iter(lambda: f.readline(MOST + 1), b""):
                    if len(line) > MOST:
                        return
                    number = None
                    try:
                        ask = json.loads(line)
                        number = ask.get("id")
                        args = ask.get("args") or {}
                        if not isinstance(args, dict):
                            raise ValueError("“args” should be an object.")
                        reply = {"id": number, "ok": True, "result": self.hand(str(ask.get("tool", "")), args)}
                    except Exception as e:      # whatever went wrong belongs in the answer
                        reply = {"id": number, "ok": False, "error": str(e) or type(e).__name__}
                    f.write(json.dumps(reply, ensure_ascii=False).encode() + b"\n")
                    f.flush()
        except OSError:
            pass
        finally:
            self.room.release()

    def close(self) -> None:
        self.listener.close()
        self.where.unlink(missing_ok=True)


def _connect(where: Path) -> socket.socket | None:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.connect(str(where))
        return s
    except OSError:
        s.close()
        return None


def call(tool: str, args: dict) -> dict:
    where = path()
    s = _connect(where) if where and where.exists() else None
    if not s:
        return {"ok": False, "error": "Phosphor Show isn't open, or Phosphor Link is off in it. Ask the user to open Show and allow it under Tools, Phosphor Link."}
    with s, s.makefile("rwb") as f:
        f.write(json.dumps({"id": 1, "tool": tool, "args": args}).encode() + b"\n")
        f.flush()
        line = f.readline()
    if not line:
        return {"ok": False, "error": "Phosphor Show closed before it answered."}
    reply = json.loads(line)
    reply.pop("id", None)
    return reply
