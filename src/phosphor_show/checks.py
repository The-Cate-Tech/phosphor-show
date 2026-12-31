# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Will the back row be able to read it? Fixed rules over what is really on the slides.

Contrast follows the WCAG formula. The size limits are for a projected 16:9 slide: they scale
with the slide's height, since 18 points on a small slide is larger on the wall than on a big one.
"""

from __future__ import annotations

from dataclasses import dataclass

READABLE, SMALLEST = 18, 12         # points, on a slide 19.05 cm high
MOST_WORDS = 75


@dataclass
class Finding:
    slide: int          # from 0
    level: str          # "problem" or "advice"
    text: str
    item: int = -1


def _light(colour: str) -> float:
    parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (p / 12.92 if p <= .03928 else ((p + .055) / 1.055) ** 2.4 for p in parts)
    return .2126 * r + .7152 * g + .0722 * b


def contrast(a: str, b: str) -> float:
    x, y = sorted((_light(a), _light(b)), reverse=True)
    return (x + .05) / (y + .05)


def _hex(c: str) -> bool:
    return len(c) == 7 and c[0] == "#"


def check(content, fonts: set[str] | None = None) -> list[Finding]:
    out: list[Finding] = []
    grow = 19.05 / (content.height or 19.05)
    missing: dict[str, int] = {}
    for i, s in enumerate(content.slides):
        filled = [it for it in s.items if not it.empty]
        if not filled:
            out.append(Finding(i, "advice", "This slide is empty."))
            continue
        words = 0
        for it in s.items:
            if it.empty:
                out.append(Finding(i, "advice", "An empty text box is left over. It won't show when you present.", it.index))
                continue
            words += len(it.text.split()) if it.kind != "table" else 0
            if it.runs:
                small = min(it.runs, key=lambda r: r.size)
                if small.size * grow < SMALLEST - .2:
                    out.append(Finding(i, "problem", f"“{small.text[:40]}” is {small.size:.0f} points. Nobody past the front rows will read it.", it.index))
                elif small.size * grow < READABLE - .2:
                    out.append(Finding(i, "advice", f"“{small.text[:40]}” is {small.size:.0f} points. For the back row, use 18 or more.", it.index))
                behind = it.fill or s.background
                # A picture under the text would make this a guess, so it isn't judged then.
                covered = any(p.kind in ("picture", "shape") and p is not it and p.index < it.index and p.x <= it.x + it.w / 2 <= p.x + p.w and p.y <= it.y + it.h / 2 <= p.y + p.h for p in s.items)
                if _hex(behind) and not covered and it.kind != "table":        # a cell has its own colour
                    for r in it.runs:
                        if _hex(r.colour):
                            c = contrast(r.colour, behind)
                            if c < (3 if r.size * grow >= 24 else 4.5):
                                out.append(Finding(i, "problem", f"“{r.text[:40]}” is hard to see against its background (contrast {c:.1f}, should be {3 if r.size * grow >= 24 else 4.5} or more).", it.index))
                                break
                for r in it.runs:
                    if fonts and r.font and r.font.lower() not in fonts:
                        missing.setdefault(r.font, i)
            if it.kind in ("picture", "chart", "media") and not it.alt:
                out.append(Finding(i, "advice", f"This {it.kind} has no description for people who use a screen reader.", it.index))
            if it.x < -.5 or it.y < -.5 or it.x + it.w > content.width + .5 or it.y + it.h > content.height + .5:
                out.append(Finding(i, "advice", "Something hangs over the edge of the slide.", it.index))
        if not s.title:
            out.append(Finding(i, "advice", "No title. Screen readers and the slide list use it."))
        if words > MOST_WORDS:
            out.append(Finding(i, "advice", f"{words} words. People will read instead of listen; consider two slides."))
    for font, i in missing.items():
        out.append(Finding(i, "advice", f"The font {font} isn't on this computer, so another one stands in for it."))
    return out
