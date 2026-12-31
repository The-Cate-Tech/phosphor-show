# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The assistant panel, the preview where a person approves edits, the checks panel and Find a Command."""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QPlainTextEdit, QPushButton,
    QScrollArea, QTextBrowser, QVBoxLayout, QWidget,
)

from ..places import score
from .. import checks, plan
from ..ai import assistant, local
from . import theme


class Proposal(QDialog):
    """Every edit with what is there now and what would be there. Nothing happens without Apply."""

    def __init__(self, edits: list[dict], content, known: str, source: str, why: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Suggested changes")
        self.resize(720, 560)
        self.edits = edits
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 14, 16, 14)
        head = QLabel(f"{source} suggests:" + (f" {why}" if why else ""))
        head.setTextFormat(Qt.PlainText)
        head.setWordWrap(True)
        head.setObjectName("value")
        box.addWidget(head)
        note = QLabel("Written by AI. Read it before you apply it; Undo takes it back.")
        note.setObjectName("dim")
        box.addWidget(note)
        body = QWidget()
        rows = QVBoxLayout(body)
        rows.setContentsMargins(0, 4, 8, 4)
        self.boxes: list[QCheckBox] = []
        for e in edits:
            card = QFrame()
            card.setObjectName("card")
            card.setStyleSheet(f"QFrame#card {{ background: {theme.PANEL_FACE}; border: 1px solid {theme.PANEL_EDGE}; border-radius: 6px; }}")
            inner = QVBoxLayout(card)
            tick = QCheckBox(plan.describe(e, content).replace("&", "&&"), checked=True)
            tick.toggled.connect(self._count)
            self.boxes.append(tick)
            inner.addWidget(tick)
            old, new = plan.before(e, content), plan.after(e)
            if old or new:
                grid = QGridLayout()
                grid.setContentsMargins(22, 0, 0, 0)
                grid.setHorizontalSpacing(16)
                for col, (name, text) in enumerate((("Now", old), ("New", new)) if old else (("", new),)):
                    t = QLabel(text[:3000])
                    t.setTextFormat(Qt.PlainText)
                    t.setWordWrap(True)
                    t.setAlignment(Qt.AlignTop)
                    t.setTextInteractionFlags(Qt.TextSelectableByMouse)
                    if name:
                        h = QLabel(name)
                        h.setObjectName("dim")
                        grid.addWidget(h, 0, col)
                    if name != "Now":
                        t.setStyleSheet(f"color: {theme.GREEN}; background: transparent;")
                    grid.addWidget(t, 1, col)
                    grid.setColumnStretch(col, 1)
                inner.addLayout(grid)
            strange = plan.new_numbers(e, known)
            if strange:
                warn = QLabel("Check " + ", ".join(strange[:8]) + ": " + ("this number is" if len(strange) == 1 else "these numbers are") + " neither in your deck nor in what you wrote.")
                warn.setWordWrap(True)
                warn.setStyleSheet(f"color: {theme.AMBER}; background: transparent; padding-left: 22px;")
                inner.addWidget(warn)
            rows.addWidget(card)
        rows.addStretch(1)
        area = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        area.setWidget(body)
        box.addWidget(area, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        no, self.go = QPushButton("Don't Change Anything"), QPushButton()
        no.clicked.connect(self.reject)
        no.setAutoDefault(False)
        self.go.setObjectName("go")
        self.go.setAutoDefault(False)           # Enter must not approve by accident
        self.go.clicked.connect(self.accept)
        row.addWidget(no)
        row.addWidget(self.go)
        box.addLayout(row)
        self._count()

    def _count(self) -> None:
        n = sum(b.isChecked() for b in self.boxes)
        self.go.setText("Apply" if n == len(self.boxes) else f"Apply {n} of {len(self.boxes)}")
        self.go.setEnabled(n > 0)

    def chosen(self) -> list[dict]:
        return [e for e, b in zip(self.edits, self.boxes) if b.isChecked()]

    def left_out(self) -> list[dict]:
        return [e for e, b in zip(self.edits, self.boxes) if not b.isChecked()]


class _Work(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, job, parent: QObject):
        super().__init__(parent)
        self.job = job

    def run(self) -> None:
        try:
            self.done.emit(self.job())
        except Exception as e:      # shown to the person as it is
            self.failed.emit(str(e) or type(e).__name__)


READY = [("What could be clearer?", "Read the deck and suggest changes that make it clearer. Keep my meaning."),
         ("Notes for this slide", "Write speaker notes for the slide on screen, from what is on it."),
         ("Shorten this slide", "Shorten the text of the slide on screen and move details into its notes."),
         ("Split this slide", "Split the slide on screen into two if it holds more than one idea.")]


class AssistantPanel(QWidget):
    """Optional. Everything else in Show works without it."""

    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.model: local.Model | None = None
        self.talk: list[tuple[str, str]] = []
        self.work: _Work | None = None
        self._stop = False
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 10, 12, 12)
        self.state = QLabel()
        self.state.setWordWrap(True)
        self.state.setObjectName("dim")
        box.addWidget(self.state)
        row = QHBoxLayout()
        self.load, self.use, self.eject = QPushButton("Load a Model…"), QPushButton("Use a Running One"), QPushButton("Eject")
        self.load.clicked.connect(self._load)
        self.use.clicked.connect(self._use)
        self.eject.clicked.connect(self._eject)
        for b in (self.load, self.use, self.eject):
            row.addWidget(b)
        box.addLayout(row)
        self.said = QTextBrowser()
        self.said.setOpenLinks(False)
        self.said.setAccessibleName("Conversation")
        self.said.setStyleSheet(f"QTextBrowser {{ background: {theme.INPUT_BG}; border: 1px solid {theme.BTN_EDGE}; border-radius: 5px; padding: 6px; }}")
        box.addWidget(self.said, 1)
        self.ready = QWidget()
        grid = QGridLayout(self.ready)
        grid.setContentsMargins(0, 0, 0, 0)
        for i, (text, request) in enumerate(READY):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, r=request: self.ask(r))
            grid.addWidget(b, i // 2, i % 2)
        box.addWidget(self.ready)
        self.line = QPlainTextEdit()
        self.line.setPlaceholderText("Say what you'd like, or ask where something is")
        self.line.setAccessibleName("Your request")
        self.line.setFixedHeight(64)
        self.line.installEventFilter(self)
        box.addWidget(self.line)
        self.send = QPushButton("Ask")
        self.send.setObjectName("go")
        self.send.clicked.connect(lambda: self.ask(self.line.toPlainText()))
        box.addWidget(self.send)
        self._show_state()

    def eventFilter(self, watched, event) -> bool:
        if watched is self.line and event.type() == event.Type.KeyPress and event.key() in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers() & Qt.ShiftModifier:
            self.ask(self.line.toPlainText())
            return True
        return super().eventFilter(watched, event)

    def _show_state(self, busy: str = "") -> None:
        on = self.model is not None
        self.load.setVisible(not on)
        self.use.setVisible(not on)
        self.eject.setVisible(on or bool(busy))
        self.eject.setText("Stop" if busy else "Eject")
        for w in (self.load, self.use, self.line, self.send, self.ready):
            w.setEnabled(not busy)
        for w in (self.said, self.ready, self.line, self.send):
            w.setVisible(on)
        self.state.setText(busy or (f"{self.model.name or 'A model'} is ready. It runs on this computer and only suggests; you decide." if on else
                           "Optional. A language model on this computer can suggest text, notes and slides, and show you where things are. "
                           "It never changes anything by itself, and your deck doesn't leave this computer.\n\nLoad a .gguf file you have, or use the one Phosphor Local AI, LM Studio or Ollama is running."))
        if not on:
            self.layout().addStretch(1) if self.layout().count() < 7 else None

    def _add(self, who: str, text: str, colour: str) -> None:
        from html import escape
        self.said.append(f'<p style="margin: 6px 0;"><span style="color: {colour}; font-weight: 600;">{escape(who)}</span><br>{escape(text).replace(chr(10), "<br>")}</p>')

    def _start(self, job, done, busy: str) -> None:
        self._stop = False
        self._show_state(busy)
        self.work = _Work(job, self)
        self.work.done.connect(done)
        self.work.failed.connect(self._failed)
        self.work.start()

    def _failed(self, why: str) -> None:
        self._show_state()
        if self.model is None:
            self.state.setText(why)
        else:
            self._add("Show", why, theme.AMBER)

    def _load(self) -> None:
        path = self.window_.ask_model_file()
        if path:
            self._start(lambda: local.Model.load(path, stop=lambda: self._stop), self._loaded, "Loading the model. A large one can take a minute.")

    def _loaded(self, model) -> None:
        self.model = model
        self._show_state()
        self.line.setFocus()

    def _use(self) -> None:
        self._start(local.running, self._found, "Looking for a model on this computer…")

    def _found(self, servers) -> None:
        self._show_state()
        if not servers:
            self.state.setText("No model is running on this computer. Load one in Phosphor Local AI, LM Studio or Ollama, or load a .gguf file here.")
            return
        if len(servers) == 1:
            return self._loaded(local.Model(servers[0][0], servers[0][2]))
        menu = QMenu(self)
        for port, who, name in servers:
            menu.addAction(f"{who}: {name or 'no name'}", lambda p=port, n=name: self._loaded(local.Model(p, n)))
        menu.popup(self.use.mapToGlobal(self.use.rect().bottomLeft()))

    def _eject(self) -> None:
        self._stop = True
        model, self.model = self.model, None
        if model:
            model.eject()
        self.talk.clear()
        self.said.clear()
        if not (self.work and self.work.isRunning()):
            self._show_state()

    def ask(self, request: str) -> None:
        request = request.strip()
        if not request or not self.model or (self.work and self.work.isRunning()):
            return
        self.window_.keep_notes()
        content, slide, model, talk = self.window_.deck.read(charts=True), self.window_.deck.doc.part(), self.model, list(self.talk)
        self._add("You", request, theme.ACCENT)
        self.line.clear()
        self._start(lambda: assistant.propose(model, request, content, slide, talk), lambda answer: self._answered(request, content, answer), "Thinking…")

    def _answered(self, request: str, content, answer: dict) -> None:
        self._show_state()
        if self.model is None:              # ejected while it was thinking
            return
        said = answer["say"]
        self._add(f"AI ({self.model.name or 'model'})", said, theme.GREEN)
        self.talk += [("user", request), ("assistant", said)]
        if answer["open"]:
            self.window_.show_place(answer["open"])
        if answer.get("dropped") and not answer["edits"]:
            self._add("Show", "The model's suggestion couldn't be used. Try asking in other words, or a larger model.", theme.AMBER)
        if answer["edits"]:
            known = "\n".join([request, *(t for r, t in self.talk if r == "user")])
            result = self.window_.review(answer["edits"], self.model.name or "The model", "", known)
            self._add("Show", result["said"], theme.DIM)
            self.talk.append(("user", f"(Show reports: {result['said']})"))

    def close_model(self) -> None:
        self._stop = True
        if self.model:
            self.model.eject()
            self.model = None


class ChecksPanel(QWidget):
    """What the back row would trouble over. A click goes to the slide."""

    go = Signal(int, int)

    def __init__(self):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 10, 12, 12)
        self.head = QLabel()
        self.head.setWordWrap(True)
        self.head.setObjectName("dim")
        box.addWidget(self.head)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setAccessibleName("Findings")
        self.list.itemClicked.connect(lambda i: self.go.emit(*i.data(Qt.UserRole)))
        box.addWidget(self.list, 1)
        self.again = QPushButton("Check Again")
        box.addWidget(self.again)

    def show_findings(self, found: list[checks.Finding], slides: int) -> None:
        from PySide6.QtGui import QColor
        self.list.clear()
        bad = sum(f.level == "problem" for f in found)
        self.head.setText("Nothing stands out. Text is large enough and easy to see." if not found else
                          f"{bad} to fix, {len(found) - bad} to consider, on {slides} slides. These are fixed rules, not opinions.")
        for f in sorted(found, key=lambda f: (f.level != "problem", f.slide)):
            item = QListWidgetItem(f"Slide {f.slide + 1}: {f.text}")
            item.setForeground(QColor(theme.AMBER if f.level == "problem" else theme.LABEL))
            item.setData(Qt.UserRole, (f.slide, f.item))
            self.list.addItem(item)


class FindCommand(QDialog):
    """Type what you want to do; press Enter. For people who know it from another program."""

    def __init__(self, entries: list[tuple[str, str, str, object]], parent=None):
        """entries: (what it's called, where it is, other words for it, run)"""
        super().__init__(parent)
        self.setWindowTitle("Find a command")
        self.resize(520, 400)
        self.entries, self.chosen = entries, None
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 12, 12, 12)
        self.line = QLineEdit(placeholderText="What would you like to do?  e.g. animate, page number, background")
        self.line.setAccessibleName("Command")
        self.list = QListWidget()
        self.list.setAccessibleName("Commands")
        box.addWidget(self.line)
        box.addWidget(self.list, 1)
        self.line.textChanged.connect(self._refresh)
        self.line.returnPressed.connect(self._run)
        self.line.installEventFilter(self)
        self.list.itemActivated.connect(lambda _: self._run())
        self.list.itemClicked.connect(lambda _: self._run())
        self._refresh()

    def eventFilter(self, watched, event) -> bool:
        if watched is self.line and event.type() == event.Type.KeyPress and event.key() in (Qt.Key_Down, Qt.Key_Up):
            self.list.setCurrentRow(max(0, min(self.list.count() - 1, self.list.currentRow() + (1 if event.key() == Qt.Key_Down else -1))))
            return True
        return super().eventFilter(watched, event)

    score = staticmethod(score)

    SMALL = {"a", "an", "the", "to", "my", "of", "on", "in", "how", "do", "i", "can", "where", "is", "add", "make", "change", "set"}

    def _refresh(self) -> None:
        asked = self.line.text().lower().split()
        asked = [w for w in asked if w not in self.SMALL] or asked
        ranked = sorted(((self.score(asked, n, w), -i, e) for i, e in enumerate(self.entries) for n, _, w, _ in [e]), key=lambda t: (t[0], t[1]), reverse=True)
        self.list.clear()
        for points, _, e in ranked[:40] if asked else [(1, 0, e) for e in self.entries[:40]]:
            if points:
                item = QListWidgetItem(f"{e[0]}    {e[1]}")
                item.setData(Qt.UserRole, self.entries.index(e))
                self.list.addItem(item)
        self.list.setCurrentRow(0)

    def _run(self) -> None:
        if self.list.currentItem():
            self.chosen = self.entries[self.list.currentItem().data(Qt.UserRole)][3]
            self.accept()
