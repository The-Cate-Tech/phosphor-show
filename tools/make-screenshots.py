# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The pictures for the README and the software store, taken from the real program without a screen.

    QT_QPA_PLATFORM=offscreen PYTHONPATH=src python tools/make-screenshots.py docs/img"""

import os
import sys
import tempfile
import time
from pathlib import Path

from phosphor_show.engine import lok

os.environ["PSHOW_ENGINE"] = lok.find_engine()
for name in ("CONFIG", "STATE", "DATA"):
    os.environ[f"XDG_{name}_HOME"] = tempfile.mkdtemp()

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from phosphor_show import outline
from phosphor_show.ui import dialogs, helper, theme
from phosphor_show.ui.main_window import MainWindow

DECK = """# A garden for Mill Street
What it takes, and what the street gets back

## The empty lot has been waiting nine years
- Owned by the town, no plans for it
- Sun from ten until six
- Water runs along the fence
  - One connection is enough
> Ask who remembers the bakery that stood here.

## Most of the money goes into soil
> Say where each number comes from. The soil quote is from September.

## Who does what
| Job | Who | When |
| Clear the lot | Everyone | March 14 |
| Build twelve beds | Ana and Joel | March 28 |
| Plant | The school | April 18 |

## Say yes tonight
- Sign up for one Saturday
- Lend a tool
- Tell a neighbour
"""


def main() -> int:
    out = Path(sys.argv[1])
    app = QApplication.instance() or QApplication([])
    from PySide6.QtGui import QFontDatabase, QFont
    for f in (Path(helper.__file__).parent.parent / "fontfiles").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(f))
    app.setFont(QFont("Inter", 10))
    app.setStyleSheet(theme.stylesheet() + dialogs.style())
    lok.start()

    def spin(s):
        end = time.time() + s
        while time.time() < end:
            app.processEvents()
            time.sleep(.005)
    w = MainWindow()
    w.resize(1400, 860)
    w.show()
    w.start_blank("Phosphor Night")
    w._fill_from(outline.parse(DECK))
    w.deck.add_chart(2, {"kind": "bar", "title": "", "rows": [["", "Dollars"], ["Soil", 1850], ["Timber", 940], ["Water connection", 620], ["Tools", 310]]})
    w.deck.finish()
    w.setWindowTitle("Mill Street garden.odp - Phosphor Show")
    w.canvas.reset()
    w.go(2)
    w.slides.touch(-1)
    spin(3)
    w.grab().save(str(out / "main.png"))

    def approve():
        d = app.activeModalWidget()
        if isinstance(d, helper.Proposal):
            d.resize(760, 400)
            spin(.6)
            d.grab().save(str(out / "approve.png"))
            d.reject()
        else:
            QTimer.singleShot(50, approve)
    QTimer.singleShot(50, approve)
    w.review([{"do": "set_title", "slide": 2, "text": "Nine years empty, sunny all day"},
              {"do": "set_notes", "slide": 4, "text": "Thank Ana and Joel. Ask for two more people with a truck on March 28."},
              {"do": "add_slide", "after": 4, "title": "What if it rains?", "points": ["We meet at the school instead", "The planting day moves by one week"]}],
             "Qwen3.5-2B", "Shorter title, notes for the jobs, and a slide for the question people will ask.", "it rains, meet at the school, move by one week")
    w._start_session(2, rehearsal=True, target=10)
    p = w.session.presenter
    p.showNormal()
    p.resize(1400, 860)
    spin(2)
    p.grab().save(str(out / "presenter.png"))
    sys.stdout.flush()
    os._exit(0)


main()
