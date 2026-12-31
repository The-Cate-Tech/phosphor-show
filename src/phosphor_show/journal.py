# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""What a model proposed and what was applied: ~/.local/share/phosphor-show/journal.jsonl,
readable by the user only. Kept to the newest 500 entries."""

from __future__ import annotations

import json
import os
import time

from . import settings

MOST = 500


def where():
    return settings.data_dir() / "journal.jsonl"


def add(source: str, deck: str, applied: list[str], refused: list[str]) -> None:
    line = json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "from": source, "deck": deck, "applied": applied, "refused": refused}, ensure_ascii=False)
    target = where()
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        old = target.read_text(encoding="utf-8").splitlines()[-(MOST - 1):]
    except OSError:
        old = []
    fresh = target.with_suffix(".new")
    fd = os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join([*old, line]) + "\n")
    os.replace(fresh, target)
