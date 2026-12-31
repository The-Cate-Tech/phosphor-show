# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""`phosphor-show --selftest`: is this installation whole? Makes a deck, changes it, saves it in every
format and reads each file back. Uses a throwaway profile; no window, no network."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path


def run() -> int:
    failed = 0

    def check(what: str, ok, seen="") -> None:
        nonlocal failed
        failed += not ok
        print(("ok    " if ok else "FAIL  ") + what + (f"\n      {seen}" if seen and not ok else ""), flush=True)

    from .engine import lok                 # before the folders are swapped: it knows where the engine is

    os.environ["PSHOW_ENGINE"] = lok.find_engine()
    with tempfile.TemporaryDirectory(prefix="pshow-selftest-") as d:
        for name in ("CONFIG", "STATE", "DATA"):
            os.environ[f"XDG_{name}_HOME"] = str(Path(d, name))
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from . import checks, outline, plan, tools
        from .deck import DESIGN_DIR, Deck, designs

        check("the window's libraries load", __import__("importlib").import_module("phosphor_show.ui.main_window"))
        lok.start(str(Path(d, "profile")))
        check("8 designs with pictures", len(designs()) == 8 and all((DESIGN_DIR / f"{n}.png").is_file() for n in designs()))
        deck = Deck.new("Phosphor Night")
        deck.add_outline(outline.parse("# Self test\nEverything at once\n\n## Points\n- one\n  - below\n- two\n> said, not shown\n\n## Numbers\n| a | b |\n| 1 | 2 |"))
        deck.finish()
        edits = [{"do": "add_slide", "after": 3, "title": "Chart"}, {"do": "set_transition", "name": "Push"}, {"do": "apply_design", "name": "Harvest"},
                 {"do": "add_chart", "slide": 1, "kind": "column", "title": "T", "labels": ["x", "y"], "series": [{"name": "s", "values": [1, 2]}]}]
        check("edits are valid", not plan.validate(edits, deck.count()))
        plan.apply(deck, edits)
        content = deck.read(charts=True)
        check("4 slides, levels, notes, table and chart", len(content.slides) == 4 and (1, "below") in content.slides[1].items[1].lines and content.slides[1].notes == "said, not shown"
              and content.slides[2].first("table") and content.charts,
              tools.deck_text(content).replace("\n", " / "))
        check("the back row can read it", not [f for f in checks.check(content) if f.level == "problem"])
        for ext in ("odp", "pptx", "ppt", "ppsx", "potx", "otp", "fodp", "pdf"):
            out = Path(d, f"deck.{ext}")
            ok = deck.doc.save_as(out, ext) and out.stat().st_size > 2000
            if ok and ext != "pdf":
                again = lok.Document(out, helper=True)
                ok = again.parts() == 4 and again.is_presentation()
                if ok and ext in ("odp", "pptx"):
                    from . import flat
                    back = flat.read(again, charts=True)
                    ok = back.slides[1].notes == "said, not shown" and bool(back.charts) and back.slides[1].title == "Points"
                again.close()
                deck.doc.activate()
            check(f"save and reopen .{ext}", ok)
        w, h, layers = deck.doc.slide_layers(1, 640, 360)
        deck.doc.end_layers()
        check("the slideshow gets its pictures", w and h and layers)
        check("tools and guide", len(tools.schema()) == 12 and "show_propose" in tools.instructions())
        check("no web access left open", "NO_PROXY" not in os.environ)
        print("All good." if not failed else f"{failed} failed.")
        sys.stdout.flush()
        os._exit(1 if failed else 0)        # the engine's own exit handlers crash inside another program
