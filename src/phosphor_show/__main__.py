# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
from __future__ import annotations

import json
import sys

HELP = """Usage: phosphor-show [FILE]
       phosphor-show --outline NOTES.md OUT.pptx [DESIGN]

  FILE           a presentation (.odp .pptx .ppt ...) or an outline (.md .txt)
  --outline      make a deck from an outline without opening a window
  --check FILE   list what the back row would trouble over
  link on|off    let Phosphor Local AI use the open deck, or stop it
  call TOOL ARGS use one of Show's tools; ARGS is a JSON object
  --tool-schema  the tools, as OpenAI-style function definitions
  --tool-guide   instructions for a model, meant as its first input
  --version      print the version
  --selftest     make, change, save and reopen a deck in every format, then quit
  --help         this text"""


def _link(words: list[str]) -> int:
    from . import settings

    values = settings.load()
    if words[:1] == ["on"]:
        # A model that runs commands must not be able to allow itself.
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            print("Type this in a terminal yourself: phosphor-show link on", file=sys.stderr)
            return 1
        values["link"] = True
        settings.save(values)
        print("Phosphor Link is on. If Show is open, start it again or allow it under Tools, Phosphor Link.")
    elif words[:1] == ["off"]:
        values["link"] = False
        settings.save(values)
        print("Phosphor Link is off. A window that is open keeps it until it closes.")
    else:
        print("Phosphor Link is " + ("on" if values["link"] else "off"))
    return 0


def _call(words: list[str]) -> int:
    from . import bus, settings, tools

    names = [t["function"]["name"] for t in tools.schema()]
    try:
        args = json.loads(words[1]) if len(words) > 1 else {}
    except ValueError:
        args = None
    if not words or words[0] not in names:
        reply = {"ok": False, "error": "The tools are: " + ", ".join(names)}
    elif not isinstance(args, dict):
        reply = {"ok": False, "error": "The arguments should be one JSON object."}
    elif words[0] == "designs":
        reply = {"ok": True, "result": {"designs": tools.designs()}}
    else:
        reply = bus.call(words[0], args)
        if not reply["ok"] and not settings.load()["link"] and "isn't open" in reply["error"]:
            reply["error"] = tools.OFF
    print(json.dumps(reply, ensure_ascii=False))
    return 0 if reply["ok"] else 1


def _leave(code: int) -> int:
    import os

    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)      # the engine's own exit handlers crash inside another program


def _outline(words: list[str]) -> int:
    from pathlib import Path

    from . import outline
    from .deck import Deck, designs
    from .engine import lok

    if len(words) < 2 or Path(words[1]).suffix.lstrip(".").lower() not in lok.SAVE_FILTERS:
        print(HELP, file=sys.stderr)
        return 2
    if len(words) > 2 and words[2] not in designs():
        print("The designs are: " + ", ".join(designs()), file=sys.stderr)
        return 2
    slides = outline.parse(Path(words[0]).read_text(encoding="utf-8", errors="replace"))
    if not slides:
        print("There is nothing in that outline.", file=sys.stderr)
        return 1
    deck = Deck.new(*words[2:3])
    deck.add_outline(slides)
    deck.finish()
    ok = deck.doc.save_as(words[1])
    print(f"{words[1]}: {deck.count()} slides" if ok else f"Could not write {words[1]}")
    return _leave(0 if ok else 1)


def _check(words: list[str]) -> int:
    from . import checks, flat
    from .engine import lok

    found = checks.check(flat.read(lok.Document(words[0])))
    for f in found:
        print(f"Slide {f.slide + 1}: {f.text}")
    if not found:
        print("Nothing stands out.")
    return _leave(1 if any(f.level == "problem" for f in found) else 0)


def main() -> int:
    words = sys.argv[1:]
    if words[:1] == ["link"]:
        return _link(words[1:])
    if words[:1] == ["call"]:
        return _call(words[1:])
    if words[:1] == ["--outline"]:
        return _outline(words[1:])
    if words[:1] == ["--check"] and len(words) == 2:
        return _check(words[1:])
    if "--version" in words:
        from . import __version__

        print(f"Phosphor Show {__version__}")
        return 0
    if "--help" in words or "-h" in words:
        print(HELP)
        return 0
    if "--selftest" in words:
        from .selftest import run

        return run()
    for flag in ("--tool-schema", "--tool-guide"):
        if flag in words:
            from . import tools

            print({"--tool-schema": lambda: json.dumps(tools.schema(), ensure_ascii=False, indent=1), "--tool-guide": tools.instructions}[flag]())
            return 0
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QFontDatabase
    from PySide6.QtWidgets import QApplication

    from . import settings
    from .engine import lok
    from .ui import dialogs, theme
    from .ui.main_window import APP_NAME, MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("io.github.the_cate_tech.PhosphorShow")
    # The font list shows what the engine can use: Show's fonts, the engine's, the system's.
    for folder in (lok.FONT_DIR, lok.engine_fonts()):
        for font in sorted(folder.glob("*.[to]tf")):
            QFontDatabase.addApplicationFont(str(font))
    app.setStyleSheet(theme.stylesheet() + dialogs.style())
    chosen = settings.load()
    lok.start(author=chosen["author"], spelling=chosen["spelling"])
    window = MainWindow()
    paths = [a for a in words if not a.startswith("-")]
    window.show()

    def begin() -> None:
        opened = bool(paths) and window.open_path(paths[0])
        if not opened:
            window.start_blank()
            if not window.offer_recovery() and not paths:
                window.new_deck()
        else:
            window.offer_recovery()
    QTimer.singleShot(0, begin)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
