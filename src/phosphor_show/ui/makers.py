# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Windows that make something: a new deck, slides from an outline, a chart, a table."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFontDatabase, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from .. import objects, outline
from ..deck import DESIGN_DIR, designs
from .windows import _buttons, _title


class DesignList(QListWidget):
    """Every design as a picture of its cover."""

    def __init__(self, chosen: str = ""):
        super().__init__()
        self.setViewMode(QListWidget.IconMode)
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setIconSize(QSize(208, 117))
        self.setGridSize(QSize(228, 148))
        self.setAccessibleName("Designs")
        for name in designs():
            picture, icon = QPixmap(str(DESIGN_DIR / f"{name}.png")), QIcon()
            for mode in (QIcon.Normal, QIcon.Selected):     # or the chosen one is shown tinted
                icon.addPixmap(picture, mode)
            item = QListWidgetItem(icon, name)
            self.addItem(item)
            if name == chosen:
                self.setCurrentItem(item)
        if self.currentRow() < 0:
            self.setCurrentRow(0)
        self.setMinimumSize(704, 330)

    def name(self) -> str:
        return self.currentItem().text() if self.currentItem() else ""


class NewDeck(QDialog):
    """The first thing people see. choice: "blank", "outline", "open" or a recent file's path."""

    def __init__(self, design: str, recent: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("New presentation")
        self.choice = ""
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 14, 16, 14)
        box.addWidget(_title("Pick a design"))
        self.designs = DesignList(design)
        self.designs.itemDoubleClicked.connect(lambda _: self._pick("blank"))
        box.addWidget(self.designs, 1)
        recent = [r for r in recent if Path(r).is_file()][:5]
        if recent:
            box.addWidget(_title("Open again"))
            row = QHBoxLayout()
            for r in recent:
                b = QPushButton(Path(r).name if len(Path(r).name) < 30 else Path(r).name[:27] + "…")
                b.setToolTip(r)
                b.setAutoDefault(False)
                b.clicked.connect(lambda _=False, p=r: self._pick(p))
                row.addWidget(b)
            row.addStretch(1)
            box.addLayout(row)
        row = QHBoxLayout()
        for text, choice in (("Open a File…", "open"), ("Start from an Outline…", "outline")):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, c=choice: self._pick(c))
            row.addWidget(b)
        row.addStretch(1)
        cancel, go = QPushButton("Cancel"), QPushButton("Create")
        cancel.clicked.connect(self.reject)
        cancel.setAutoDefault(False)
        go.setObjectName("go")
        go.setDefault(True)
        go.clicked.connect(lambda: self._pick("blank"))
        row.addWidget(cancel)
        row.addWidget(go)
        box.addLayout(row)

    def _pick(self, choice: str) -> None:
        self.choice = choice
        self.accept()


class ChooseDesign(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Change the design")
        self.path = ""
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 14, 16, 14)
        self.designs = DesignList()
        self.designs.itemDoubleClicked.connect(lambda _: self.accept())
        box.addWidget(self.designs, 1)
        note = QLabel("The whole deck takes the new look. Text and pictures stay; colours you set by hand stay too.")
        note.setObjectName("dim")
        box.addWidget(note)
        row = QHBoxLayout()
        other = QPushButton("Take It from Another Presentation…")
        other.setAutoDefault(False)
        other.clicked.connect(self._file)
        row.addWidget(other)
        row.addLayout(_buttons(self, "Use This Design"), 1)
        box.addLayout(row)

    def _file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Take the design from", "", "Presentations (*.odp *.otp *.fodp *.pptx *.potx *.ppt)")
        if path:
            self.path = path
            self.accept()

    def result_design(self) -> str:
        return self.path or self.designs.name()


EXAMPLE = """# Title of the talk
Your name or a subtitle

## First slide
- A point
- Another point
  - Something below it
> What you want to say here goes into the notes

## Numbers
| Item | 2025 | 2026 |
| Rent | 900 | 950 |
"""


class OutlineWindow(QDialog):
    """Text on the left, the slides it will make on the right."""

    def __init__(self, text: str = "", fresh: bool = False, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Outline")
        self.resize(860, 560)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 14, 16, 14)
        hint = QLabel("“# ” makes the cover, “## ” a slide, “- ” a point (two spaces before it: a level below), “> ” a speaker note, “| a | b |” a table.")
        hint.setObjectName("dim")
        hint.setWordWrap(True)
        box.addWidget(hint)
        row = QHBoxLayout()
        self.text = QPlainTextEdit(text)
        self.text.setPlaceholderText(EXAMPLE)
        self.text.setAccessibleName("Outline")
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        row.addWidget(self.text, 3)
        self.list = QListWidget()
        self.list.setAccessibleName("Slides this makes")
        row.addWidget(self.list, 2)
        box.addLayout(row, 1)
        low = QHBoxLayout()
        load = QPushButton("Load a Text File…")
        load.setAutoDefault(False)
        load.clicked.connect(self._load)
        copy = QPushButton("Copy All")
        copy.setAutoDefault(False)
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.text.toPlainText()))
        low.addWidget(load)
        low.addWidget(copy)
        low.addLayout(_buttons(self, "Create the Deck" if fresh else "Add as New Slides"), 1)
        box.addLayout(low)
        self.text.textChanged.connect(self._refresh)
        self._refresh()

    def _load(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load an outline", "", "Text (*.md *.markdown *.txt);;All files (*)")
        if path:
            self.text.setPlainText(Path(path).read_text(encoding="utf-8", errors="replace")[:500_000])

    def slides(self) -> list[dict]:
        return outline.parse(self.text.toPlainText())

    def _refresh(self) -> None:
        self.list.clear()
        found = self.slides()
        for i, s in enumerate(found, 1):
            extra = [f"{len(s['body'])} points"] if s["body"] and not s["cover"] else []
            extra += ["a table"] if s["rows"] else []
            extra += ["notes"] if s["notes"] else []
            self.list.addItem(f"{i}. {s['title'] or '(no title)'}" + (f"   {', '.join(extra)}" if extra else ""))
        self.go.setEnabled(bool(found))


class Grid(QTableWidget):
    """A small sheet to type or paste numbers into."""

    def __init__(self, rows: list[list], least=(8, 5)):
        super().__init__(max(least[0], len(rows) + 2), max(least[1], max((len(r) for r in rows), default=0) + 1))
        for i, r in enumerate(rows):
            for j, v in enumerate(r):
                self.setItem(i, j, QTableWidgetItem(str(v)))
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.verticalHeader().setDefaultSectionSize(26)
        QShortcut(QKeySequence.Paste, self, self.paste, context=Qt.WidgetShortcut)
        QShortcut(QKeySequence.Delete, self, self.wipe, context=Qt.WidgetShortcut)

    def paste(self) -> None:
        """Cells from a spreadsheet or a web page arrive as lines with tabs."""
        top, left = max(0, self.currentRow()), max(0, self.currentColumn())
        lines = [line.split("\t") for line in QApplication.clipboard().text().rstrip("\n").splitlines()][:500]
        if not lines:
            return
        self.setRowCount(max(self.rowCount(), top + len(lines) + 1))
        self.setColumnCount(max(self.columnCount(), min(40, left + max(map(len, lines)))))
        for i, r in enumerate(lines):
            for j, v in enumerate(r[:40]):
                self.setItem(top + i, left + j, QTableWidgetItem(v.strip()))

    def wipe(self) -> None:
        for i in self.selectedItems():
            i.setText("")

    def rows(self) -> list[list[str]]:
        """What is filled in, without the empty rows and columns after it."""
        cells = [[(self.item(i, j).text().strip() if self.item(i, j) else "") for j in range(self.columnCount())] for i in range(self.rowCount())]
        last = max((i for i, r in enumerate(cells) if any(r)), default=-1)
        wide = max((j for r in cells for j, v in enumerate(r) if v), default=-1)
        return [r[:wide + 1] for r in cells[:last + 1]]


class ChartWindow(QDialog):
    def __init__(self, spec: dict | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Chart data" if spec else "New chart")
        self.resize(640, 480)
        spec = spec or {"kind": "column", "title": "", "stacked": False, "rows": [["", "Series 1", "Series 2"], ["First", 4, 2], ["Second", 3, 5], ["Third", 6, 4]]}
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 14, 16, 14)
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        self.kind = QComboBox()
        for key, name in objects.CHART_KINDS.items():
            self.kind.addItem(name, key)
        self.kind.setCurrentIndex(max(0, self.kind.findData(spec.get("kind"))))
        self.title = QLineEdit(spec.get("title", ""), placeholderText="None")
        self.stacked = QCheckBox("Stack the series on top of each other", checked=bool(spec.get("stacked")))
        form.addRow("Kind", self.kind)
        form.addRow("Title", self.title)
        form.addRow("", self.stacked)
        box.addLayout(form)
        self.grid = Grid(spec["rows"])
        box.addWidget(self.grid, 1)
        self.note = QLabel()
        self.note.setObjectName("dim")
        self.note.setWordWrap(True)
        box.addWidget(self.note)
        box.addLayout(_buttons(self, "Update the Chart" if parent and spec.get("ref") else "Insert"))
        self.grid.itemChanged.connect(self._refresh)
        self.kind.currentIndexChanged.connect(self._refresh)
        self._refresh()

    def problem(self) -> str:
        rows = self.grid.rows()
        if len(rows) < 2 or len(rows[0]) < 2:
            return "Labels go in the first column, names in the first row, numbers in between."
        for i, r in enumerate(rows[1:], 2):
            for j, v in enumerate(r[1:], 2):
                if v and objects.number(v) is None:
                    return f"“{v}” in row {i} isn't a number."
        if not any(objects.number(v) is not None for r in rows[1:] for v in r[1:]):
            return "There are no numbers yet."
        if self.kind.currentData() == "scatter" and any(objects.number(r[0]) is None for r in rows[1:]):
            return "For a scatter chart, the first column needs numbers too."
        return ""

    def _refresh(self) -> None:
        wrong = self.problem()
        self.note.setText(wrong or "You can paste cells from a spreadsheet here.")
        self.go.setEnabled(not wrong)
        self.stacked.setEnabled(self.kind.currentData() in ("column", "bar", "area"))

    def spec(self) -> dict:
        return {"kind": self.kind.currentData(), "title": self.title.text().strip(), "stacked": self.stacked.isChecked() and self.stacked.isEnabled(), "rows": self.grid.rows()}


class TableWindow(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New table")
        self.resize(640, 420)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 14, 16, 14)
        self.grid = Grid([["", "", ""]])
        box.addWidget(self.grid, 1)
        self.header = QCheckBox("The first row is a header", checked=True)
        box.addWidget(self.header)
        note = QLabel("Type here or paste cells from a spreadsheet. You can change everything on the slide later.")
        note.setObjectName("dim")
        box.addWidget(note)
        box.addLayout(_buttons(self, "Insert"))
        self.grid.itemChanged.connect(lambda: self.go.setEnabled(bool(self.grid.rows())))
        self.go.setEnabled(False)
