# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""A plain outline, or a Markdown note, becomes slides. Fixed rules, no model involved.

    # Title of the talk          a cover slide (the first one), its next line is the subtitle
    ## A slide                   a slide with that title
    - a point                    a bullet; indent with two spaces or a tab for a level below
    > said, not shown            speaker notes
    | a | b |                    a table
    ---                          a new slide without a title

A plain text without any marks works too: a line on its own starts a slide, the lines under it are
its points, an empty line ends it. A slide with more than eight points continues on another.
"""

from __future__ import annotations

import re

MOST_POINTS = 8


def _clean(text: str) -> str:
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return re.sub(r"(\*\*|__|`)(.+?)\1", r"\2", text).strip()


def parse(source: str) -> list[dict]:
    lines = source.expandtabs(4).splitlines()
    if lines and lines[0].strip() == "---":         # a note's front matter
        for i, line in enumerate(lines[1:], 1):
            if line.strip() == "---":
                lines = lines[i + 1:]
                break
    marked = any(re.match(r"\s*(#{1,6}\s|[-*+]\s|\d+[.)]\s)", line) for line in lines)
    slides: list[dict] = []
    now: dict | None = None
    fresh = True

    def start(title="", cover=False):
        nonlocal now
        now = {"title": _clean(title), "body": [], "notes": [], "rows": [], "cover": cover}
        slides.append(now)

    for raw in lines:
        line = raw.strip()
        if not line:
            fresh = True
            continue
        head = re.match(r"(#{1,6})\s+(.*)", line)
        if head:
            start(head[2], cover=len(head[1]) == 1 and not slides)
        elif re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", line):
            now = None
        elif line.startswith(">"):
            if now is None:
                start()
            now["notes"].append(_clean(line.lstrip("> ")))
        elif line.startswith("|") and line.endswith("|"):
            if now is None:
                start()
            cells = [_clean(c) for c in line.strip("|").split("|")]
            if not all(re.fullmatch(r":?-+:?", c) for c in cells if c):
                now["rows"].append(cells)
        elif not marked and (now is None or fresh):
            start(line, cover=False)
        else:
            if now is None:
                start()
            bullet = re.match(r"(\s*)([-*+•]|\d+[.)])\s+(.*)", raw)
            text = _clean(bullet[3] if bullet else line)
            level = min(4, len(bullet[1]) // 2) if bullet else 0
            if text:
                now["body"].append((level, text))
        fresh = False
    out: list[dict] = []
    for s in slides:
        if not (s["title"] or s["body"] or s["rows"] or s["notes"]):
            continue
        s["notes"] = "\n".join(s["notes"])
        body = s["body"]
        if s["cover"]:
            out.append({**s, "body": [(0, t) for _, t in body[:2]]})
            if body[2:]:
                out.append({**s, "cover": False, "body": body[2:], "notes": "", "rows": []})
            continue
        first = True
        while first or body:
            part, body = body[:MOST_POINTS], body[MOST_POINTS:]
            # Never leave one lonely point for the next slide.
            if len(body) == 1:
                body = part[-1:] + body
                part = part[:-1]
            out.append({**s, "title": s["title"] + ("" if first else " (continued)"), "body": part,
                        "notes": s["notes"] if first else "", "rows": s["rows"] if first else []})
            first = False
    return out


def write(content) -> str:
    """The deck as an outline; parse() reads it back."""
    out = []
    for i, s in enumerate(content.slides):
        sub = s.first("subtitle")
        cover = i == 0 and sub is not None
        out.append(("# " if cover else "## ") + (s.title or f"Slide {i + 1}"))
        for it in s.items:
            if it.kind in ("body", "subtitle", "text") and not it.empty:
                out += ["  " * level + ("" if it.kind == "subtitle" else "- ") + text for level, text in it.lines if text.strip()]
        out += ["> " + line for line in s.notes.splitlines() if line.strip()]
        out.append("")
    return "\n".join(out)
