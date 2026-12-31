# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The slideshow: what the audience sees, what the presenter sees, and practising alone.

The engine paints each slide, as a whole or as a stack of layers when something on it moves;
motion.py says how the layers move; this module puts the pictures on the screens and keeps time.
"""

from __future__ import annotations

import time

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication, QDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from .. import motion
from . import theme
from .canvas import slide_image, to_image

FRAME = 16              # milliseconds
WORDS_PER_MINUTE = 130  # a calm speaking pace


def clock(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


class Slide:
    """One slide, painted and ready."""

    def __init__(self, doc, n: int, info: dict, width: int):
        self.n, self.info = n, info
        self.full = slide_image(doc, n, width)          # as it looks with everything there
        self.steps = motion.steps(info.get("animations"))
        self.layers: list[tuple[str, QImage, bool, QRectF]] = []     # (object, picture, visible at first, its place)
        self.extra: QImage | None = None
        if self.steps:
            self._load_layers(doc, info, width)

    def _load_layers(self, doc, info: dict, width: int) -> None:
        w, h = self.full.width(), self.full.height()
        got_w, got_h, stack = doc.slide_layers(self.n, w, h, slide_hash=info["hash"])
        doc.end_layers()
        page_w, page_h = (v * 2540 / 1440 for v in doc.size())      # hundredths of a millimetre
        for said, buf in stack:
            if buf is None:
                continue
            content = said.get("content") or {}
            moving = said.get("type") == "animated"
            b = content.get("bounds") or {}
            place = QRectF(b.get("x", 0) / page_w, b.get("y", 0) / page_h, b.get("width", page_w) / page_w, b.get("height", page_h) / page_h)
            self.layers.append((str(content.get("hash", "")) if moving else "", self._fit(to_image(doc, buf, got_w, got_h), w, h), bool(content.get("initVisible", True)), place))
        if not self.layers:                     # no stack to be had: show the slide whole
            self.steps = []
            return
        # Slide numbers, dates and footers aren't in the layers. What the full picture has and the
        # stack lacks is them, so that difference goes on top.
        base = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        base.fill(QColor("white"))
        p = QPainter(base)
        for _, picture, _, _ in self.layers:
            p.drawImage(0, 0, picture)
        p.end()
        a = np.frombuffer(base.constBits(), np.uint8).reshape(h, base.bytesPerLine() // 4, 4)[:, :w]
        full = self.full.convertToFormat(QImage.Format_ARGB32_Premultiplied)
        b = np.frombuffer(full.constBits(), np.uint8).reshape(h, full.bytesPerLine() // 4, 4)[:, :w].copy()
        same = np.abs(a.astype(np.int16) - b).max(axis=2) < 48
        moving = np.zeros((h, w), bool)
        for name, _, _, r in self.layers:       # never over something that moves
            if name:
                moving[max(0, int(r.top() * h)):int(r.bottom() * h) + 1, max(0, int(r.left() * w)):int(r.right() * w) + 1] = True
        same |= moving
        if (~same).any():
            b[same] = 0
            self.extra = QImage(b.tobytes(), w, h, w * 4, QImage.Format_ARGB32_Premultiplied).copy()

    @staticmethod
    def _fit(picture: QImage, w: int, h: int) -> QImage:
        """The engine rounds the height its own way, so a layer can be a line larger or smaller."""
        if (picture.width(), picture.height()) == (w, h):
            return picture
        return picture.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format_ARGB32_Premultiplied)

    def paint(self, p: QPainter, r: QRectF, done: int, t: float) -> None:
        """done: steps finished. t: seconds into the step after those, or -1 when none is running."""
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if not self.layers or (done >= len(self.steps) and not any(self._changed(name) for name, *_ in self.layers if name)):
            p.drawImage(r, self.full)
            return
        now = self.steps[done] if t >= 0 and done < len(self.steps) else None
        p.save()
        p.setClipRect(r, Qt.IntersectClip)
        for name, picture, visible, home in self.layers:
            if not name:
                p.drawImage(r, picture)
                continue
            s = motion.state(name, home, visible, self.steps[:done], now, t)
            if s.visible and s.opacity > 0 and s.w > 0 and s.h > 0:
                self._paint_object(p, r, picture, home, s)
        if self.extra:
            p.drawImage(r, self.extra)
        p.restore()

    def _changed(self, name: str) -> bool:
        """Does this object end up looking different from the finished slide?"""
        home = next(h for n, _, _, h in self.layers if n == name)
        s = motion.state(name, home, True, self.steps, None, 0)
        return not s.visible or s.opacity < 1 or abs(s.turn) > .01 or any(abs(a - b) > 1e-3 for a, b in ((s.x, home.center().x()), (s.y, home.center().y()), (s.w, home.width()), (s.h, home.height())))

    @staticmethod
    def _paint_object(p: QPainter, r: QRectF, picture: QImage, home: QRectF, s) -> None:
        p.save()
        box = QRectF(r.x() + home.x() * r.width(), r.y() + home.y() * r.height(), home.width() * r.width(), home.height() * r.height())
        p.translate(r.x() + s.x * r.width(), r.y() + s.y * r.height())
        p.rotate(s.turn)
        p.scale(s.w / home.width() if home.width() else 1, s.h / home.height() if home.height() else 1)
        p.translate(-box.center())
        opacity = s.opacity
        for kind, sub, u, forward in s.masks:
            if kind == "SlideWipe":
                p.setClipRect(box, Qt.IntersectClip)
                p.translate(0, box.height() * (1 - u))
                continue
            shape = motion.mask(kind, sub, box, u, forward)
            if shape is None:
                opacity *= u
            else:
                p.setClipPath(shape, Qt.IntersectClip)
        p.setOpacity(max(0.0, min(1.0, opacity)))
        p.drawImage(r, picture)
        p.restore()


class Show(QObject):
    """Where the talk is. Both windows draw from it."""

    changed = Signal()              # another slide or step
    tick = Signal()                 # something is moving
    ended = Signal()

    def __init__(self, deck, first: int, width: int, notes: dict[int, str], rehearsal: bool = False, target: int = 0, parent=None):
        super().__init__(parent)
        self.deck, self.width, self.notes, self.rehearsal, self.target = deck, width, notes, rehearsal, target
        info = deck.doc.presentation()
        self.endless = bool(info.get("isEndless"))
        # The hidden ones are left out, except the one the person starts from.
        self.order = [(i, s) for i, s in enumerate(info.get("slides", [])) if not deck.hidden(i) or i == first]
        if not self.order:
            raise RuntimeError("There is nothing to show: every slide is hidden.")
        self.at = next((k for k, (i, _) in enumerate(self.order) if i >= first), len(self.order) - 1)
        self._ready: dict[int, Slide] = {}
        self.old: QImage | None = None
        self.over = False               # past the last slide
        self.curtain = ""               # "black" or "white"
        self.done, self.step_start, self.change_start = 0, None, None
        self.started = time.monotonic()
        self.paused_at: float | None = None
        self.spent: dict[int, float] = {}
        self._since = self.started
        self._slide_open = self.started
        self.ink: dict[int, list[QPainterPath]] = {}
        self.pointer: QPointF | None = None     # the laser, as parts of the slide
        self.timer = QTimer(self, interval=FRAME, timeout=self._frame)
        self.auto = QTimer(self, singleShot=True, timeout=self.forward)
        self._open(change=True)

    # ---- slides ---------------------------------------------------------------------

    @property
    def index(self) -> int:
        return self.order[self.at][0]

    def slide(self, k: int) -> Slide | None:
        if not 0 <= k < len(self.order):
            return None
        if k not in self._ready:
            i, info = self.order[k]
            self._ready[k] = Slide(self.deck.doc, i, info, self.width)
            for far in [f for f in self._ready if abs(f - k) > 2 and f != self.at]:
                del self._ready[far]
        return self._ready[k]

    def _open(self, change: bool) -> None:
        s = self.slide(self.at)
        self.done, self.step_start = 0, None
        self._slide_open = time.monotonic()
        self.change_start = time.monotonic() if change and s.info.get("transitionType") else None
        self.auto.stop()
        if s.steps and s.steps[0].by_itself and self.change_start is None:
            self.step_start = time.monotonic()
        self._time_next()
        self.timer.start()
        self.changed.emit()
        QTimer.singleShot(60, lambda: self.slide(self.at + 1))      # have the next one ready

    def _time_next(self) -> None:
        wait = self.slide(self.at).info.get("nextSlideDuration")
        if wait and not self.rehearsal and self.paused_at is None:
            self.auto.start(int(wait))

    def _leave(self) -> None:
        now = time.monotonic()
        if self.paused_at is None:
            self.spent[self.index] = self.spent.get(self.index, 0) + now - self._since
        self._since = now

    def _picture(self) -> QImage:
        s = self.slide(self.at)
        out = QImage(s.full.size(), QImage.Format_ARGB32_Premultiplied)
        out.fill(QColor("black"))
        p = QPainter(out)
        s.paint(p, QRectF(out.rect()), self.done, -1)
        p.end()
        return out

    # ---- moving through the talk ----------------------------------------------------

    def forward(self) -> None:
        if self.curtain:
            self.curtain = ""
            return self.changed.emit()
        if self.over:
            return self.end()
        s = self.slide(self.at)
        if self.change_start is not None:           # a click during the change finishes it
            self.change_start = None
            if s.steps and s.steps[0].by_itself:
                self.step_start = time.monotonic()
            return self.changed.emit()
        if self.step_start is not None:
            self.done, self.step_start = self.done + 1, None
        if self.done < len(s.steps):
            self.step_start = time.monotonic()
            self.timer.start()
            return self.changed.emit()
        if self.at + 1 >= len(self.order):
            if self.endless:
                return self.jump(0)
            self._leave()
            self.over = True
            self.auto.stop()
            return self.changed.emit()
        self.old = self._picture()
        self._leave()
        self.at += 1
        self._open(change=True)

    def back(self) -> None:
        if self.curtain or self.over:
            self.curtain, self.over = "", False
            self._since = time.monotonic()
            return self.changed.emit()
        if self.step_start is not None:
            self.step_start = None
            return self.changed.emit()
        first = 1 if (s := self.slide(self.at)).steps and s.steps[0].by_itself else 0
        if self.done > first:
            self.done -= 1
            return self.changed.emit()
        if self.at:
            self._leave()
            self.at -= 1
            self._open(change=False)
            self.done = len(self.slide(self.at).steps)      # coming back, everything is there
            self.changed.emit()

    def jump(self, k: int) -> None:
        if 0 <= k < len(self.order):
            self._leave()
            self.over, self.curtain = False, ""
            self.at = k
            self._open(change=False)

    def jump_to_slide(self, i: int) -> None:
        k = next((k for k, (n, _) in enumerate(self.order) if n >= i), None)
        if k is not None:
            self.jump(k)

    def draw_curtain(self, which: str) -> None:
        self.curtain = "" if self.curtain == which else which
        self.changed.emit()

    def end(self) -> None:
        if not self.over:
            self._leave()
        self.timer.stop()
        self.auto.stop()
        self.ended.emit()

    # ---- time -----------------------------------------------------------------------

    def elapsed(self) -> float:
        return (self.paused_at if self.paused_at is not None else time.monotonic()) - self.started

    def here(self) -> float:
        now = self.paused_at if self.paused_at is not None else time.monotonic()
        return self.spent.get(self.index, 0) + (0 if self.over else now - self._since)

    def pause(self) -> None:
        now = time.monotonic()
        if self.paused_at is None:
            self._leave()
            self.paused_at = now
            self.auto.stop()
        else:
            gap = now - self.paused_at
            self.started += gap
            self._since = now
            self.paused_at = None
            self._time_next()
        self.changed.emit()

    def _frame(self) -> None:
        s, now = self.slide(self.at), time.monotonic()
        if self.change_start is not None and now - self.change_start >= s.info.get("transitionDuration", 700) / 1000:
            self.change_start = None
            self.old = None
            if s.steps and s.steps[0].by_itself:
                self.step_start = now
            self.changed.emit()
        if self.step_start is not None and now - self.step_start >= s.steps[self.done].length:
            self.done, self.step_start = self.done + 1, None
            self.changed.emit()
        if self.change_start is None and self.step_start is None:
            self.timer.stop()
        self.tick.emit()

    # ---- painting -------------------------------------------------------------------

    def paint(self, p: QPainter, r: QRectF, still: bool = False) -> None:
        """The audience's picture into r."""
        if self.over:
            p.fillRect(r, QColor("black"))
            p.setPen(QColor("#8a8f98"))
            f = QFont("Inter")
            f.setPixelSize(max(9, int(r.height() / 32)))
            p.setFont(f)
            p.drawText(r.adjusted(0, 0, 0, -r.height() * .06), Qt.AlignHCenter | Qt.AlignBottom, "End of the presentation. Click or press Esc to leave.")
            return
        if self.curtain:
            p.fillRect(r, QColor(self.curtain))
            return
        s, now = self.slide(self.at), time.monotonic()
        if self.change_start is not None and not still:
            u = min(1.0, (now - self.change_start) * 1000 / max(1, s.info.get("transitionDuration", 700)))
            u = u * u * (3 - 2 * u)                 # starts and stops softly
            new = QImage(s.full.size(), QImage.Format_ARGB32_Premultiplied)
            q = QPainter(new)
            s.paint(q, QRectF(new.rect()), 0, -1)
            q.end()
            old = self.old
            if old is None:
                old = QImage(new.size(), QImage.Format_ARGB32_Premultiplied)
                old.fill(QColor("black"))
            p.save()
            p.setClipRect(r)
            motion.paint_change(p, s.info, old, new, r, u)
            p.restore()
        else:
            s.paint(p, r, self.done, now - self.step_start if self.step_start is not None else -1)
        p.setRenderHint(QPainter.Antialiasing)
        for path in self.ink.get(self.index, []):
            p.save()
            p.translate(r.topLeft())
            p.scale(r.width(), r.height())
            pen = QPen(QColor("#ff5a52"), 3.5)
            pen.setCosmetic(True)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            p.restore()
        if self.pointer is not None:
            c = QPointF(r.x() + self.pointer.x() * r.width(), r.y() + self.pointer.y() * r.height())
            size = r.height() / 90
            p.setPen(Qt.NoPen)
            for k, alpha in ((2.6, 50), (1.7, 90), (1, 255)):
                glow = QColor("#ff3b30")
                glow.setAlpha(alpha)
                p.setBrush(glow)
                p.drawEllipse(c, size * k, size * k)

    def link_at(self, at: QPointF) -> dict | None:
        """A link or action button under a point (parts of the slide)."""
        w, h = (v * 2540 / 1440 for v in self.deck.doc.size())
        for i in self.order[self.at][1].get("interactions") or []:
            b = i.get("bounds") or {}
            if b and QRectF(b["x"] / w, b["y"] / h, b["width"] / w, b["height"] / h).contains(at):
                return i.get("clickAction") or {}
        return None


KEYS = [("Next", "Space, →, ↓, Enter, Page Down, click"), ("Back", "←, ↑, Backspace, Page Up"), ("Go to a slide", "its number, then Enter"), ("First, last slide", "Home, End"),
        ("Laser pointer", "L"), ("Pen", "P"), ("Wipe the pen away", "E"), ("Black screen", "B or ."), ("White screen", "W or ,"), ("Pause the clock", "K"), ("Leave", "Esc")]


class _Keys:
    """The same keys in both windows."""

    _typed = ""

    def keyPressEvent(self, event) -> None:
        s, key, text = self.show_, event.key(), event.text().lower()
        if text.isdigit():
            self._typed += text
            return
        typed, self._typed = self._typed, ""
        if key in (Qt.Key_Return, Qt.Key_Enter) and typed:
            s.jump_to_slide(int(typed) - 1)
        elif key in (Qt.Key_Space, Qt.Key_Right, Qt.Key_Down, Qt.Key_Return, Qt.Key_Enter, Qt.Key_PageDown) or text == "n":
            s.forward()
        elif key in (Qt.Key_Left, Qt.Key_Up, Qt.Key_Backspace, Qt.Key_PageUp):
            s.back()
        elif key == Qt.Key_Home:
            s.jump(0)
        elif key == Qt.Key_End:
            s.jump(len(s.order) - 1)
        elif key == Qt.Key_Escape:
            s.end()
        elif text in ("b", "."):
            s.draw_curtain("black")
        elif text in ("w", ","):
            s.draw_curtain("white")
        elif text == "k":
            s.pause()
        elif text == "e":
            s.ink.pop(s.index, None)
            s.tick.emit()
        elif text in ("l", "p"):
            self.set_tool("laser" if text == "l" else "pen")
        elif text == "?" or key == Qt.Key_F1:
            self.show_keys()

    def set_tool(self, which: str) -> None:
        for w in self.show_.views:
            w.tool = "" if w.tool == which else which
            w.setCursor(Qt.ArrowCursor if not w.tool else Qt.BlankCursor if w.tool == "laser" else Qt.CrossCursor)
        self.show_.pointer = None
        self.show_.tick.emit()

    def show_keys(self) -> None:
        pass


class View(_Keys, QWidget):
    """The picture itself: fills the audience's screen, or sits in the presenter's window."""

    def __init__(self, show: Show, small: bool = False, parent=None):
        super().__init__(parent)
        self.show_, self.small, self.tool, self._path = show, small, "", None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Slide on screen")
        self.setMinimumSize(200, 120)
        show.changed.connect(self.update)
        show.tick.connect(self.update)
        self._hide = QTimer(self, interval=2000, singleShot=True, timeout=self._hide_pointer)

    def _hide_pointer(self) -> None:
        if not self.small and not self.tool:
            self.setCursor(Qt.BlankCursor)

    def area(self) -> QRectF:
        size = self.show_.slide(self.show_.at).full.size()
        k = min(self.width() / size.width(), self.height() / size.height())
        w, h = size.width() * k, size.height() * k
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.PANEL_BG if self.small else "black"))
        r = self.area()
        if self.show_.curtain and not self.small:
            r = QRectF(self.rect())
        self.show_.paint(p, r)
        if self.small:
            p.setClipping(False)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(theme.BTN_EDGE), 1))
            p.drawRect(r.adjusted(0, 0, -1, -1))

    def _part(self, at: QPointF) -> QPointF:
        r = self.area()
        return QPointF((at.x() - r.x()) / r.width(), (at.y() - r.y()) / r.height())

    def mousePressEvent(self, event) -> None:
        self.setFocus()
        if self.tool == "pen" and event.button() == Qt.LeftButton:
            self._path = QPainterPath(self._part(event.position()))
            self.show_.ink.setdefault(self.show_.index, []).append(self._path)
        elif event.button() == Qt.RightButton:
            self.show_.back()
        elif event.button() == Qt.LeftButton and self.tool != "pen":
            action = self.show_.link_at(self._part(event.position()))
            if not action or not self._follow(action):
                self.show_.forward()

    def _follow(self, action: dict) -> bool:
        s, kind = self.show_, str(action.get("action", "")).lower()
        if "next" in kind:
            s.forward()
        elif "prev" in kind:
            s.back()
        elif "first" in kind:
            s.jump(0)
        elif "last" in kind:
            s.jump(len(s.order) - 1)
        elif "stop" in kind:
            s.end()
        elif kind == "bookmark":
            name = str(action.get("bookmark", ""))
            target = next((i for i, x in s.order if name in (x.get("name"), s.deck.doc.part_name(i), x.get("hash"))), None)
            if target is None:
                return False
            s.jump_to_slide(target)
        else:
            return False            # web links wait: a slideshow shouldn't open a browser on a click meant for "next"
        return True

    def mouseMoveEvent(self, event) -> None:
        at = self._part(event.position())
        if self.tool == "laser":
            self.show_.pointer = at if 0 <= at.x() <= 1 and 0 <= at.y() <= 1 else None
            self.show_.tick.emit()
        elif self._path is not None and event.buttons() & Qt.LeftButton:
            self._path.lineTo(at)
            self.show_.tick.emit()
        elif not self.tool and not self.small:
            self.setCursor(Qt.ArrowCursor)
            self._hide.start()

    def mouseReleaseEvent(self, _event) -> None:
        self._path = None

    def wheelEvent(self, event) -> None:
        if event.angleDelta().y() < 0:
            self.show_.forward()
        elif event.angleDelta().y() > 0:
            self.show_.back()


class AudienceWindow(QWidget):
    def __init__(self, show: Show):
        super().__init__()
        self.setWindowTitle("Phosphor Show: slideshow")
        self.view = View(show)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.view)

    def closeEvent(self, event) -> None:
        self.view.show_.end()
        event.accept()


class PresenterWindow(_Keys, QWidget):
    """For the person speaking: this slide, the next one, the notes and the time."""

    def __init__(self, show: Show):
        super().__init__()
        self.show_, self.tool = show, ""
        self.setWindowTitle("Phosphor Show: rehearsal" if show.rehearsal else "Phosphor Show: presenter")
        self.resize(1200, 760)
        grid = QGridLayout(self)
        grid.setContentsMargins(16, 14, 16, 14)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)
        top = QHBoxLayout()
        self.time = QLabel("0:00")
        self.time.setStyleSheet(f"font-size: 30px; font-weight: 600; color: {theme.HOVER_FG}; background: transparent;")
        self.time.setAccessibleName("Time since the start")
        self.here, self.now = QLabel(), QLabel()
        for w in (self.here, self.now):
            w.setStyleSheet(f"font-size: 15px; color: {theme.DIM}; background: transparent;")
        top.addWidget(self.time)
        top.addSpacing(18)
        top.addWidget(self.here)
        top.addStretch(1)
        top.addWidget(self.now)
        grid.addLayout(top, 0, 0, 1, 2)
        self.progress = QProgressBar(textVisible=False)
        self.progress.setFixedHeight(6)
        self.progress.setVisible(show.target > 0)
        grid.addWidget(self.progress, 1, 0, 1, 2)
        self.view = View(show, small=True)
        grid.addWidget(self.view, 2, 0, 2, 1)
        self.next = QLabel(alignment=Qt.AlignCenter)
        self.next.setMinimumSize(280, 170)
        self.next.setAccessibleName("Next slide")
        grid.addWidget(self.next, 2, 1)
        self.notes = QPlainTextEdit(readOnly=True)
        self.notes.setAccessibleName("Notes")
        self.notes.setFocusPolicy(Qt.ClickFocus)
        self.size_ = 18
        grid.addWidget(self.notes, 3, 1)
        row = QHBoxLayout()
        self.where = QLabel()
        self.buttons = {}
        for name, text, slot in (("back", "‹  Back", show.back), ("forward", "Next  ›", show.forward), ("pause", "Pause clock", show.pause), ("black", "Black", lambda: show.draw_curtain("black")),
                                 ("laser", "Laser", lambda: self.set_tool("laser")), ("pen", "Pen", lambda: self.set_tool("pen")), ("smaller", "A−", lambda: self._letters(-2)), ("larger", "A+", lambda: self._letters(2)),
                                 ("keys", "Keys", self.show_keys), ("end", "End", show.end)):
            b = QPushButton(text)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, s=slot: s())
            self.buttons[name] = b
            if name == "pause":
                row.addSpacing(10)
                row.addWidget(self.where)
                row.addStretch(1)
            if name == "end":
                row.addSpacing(12)
            row.addWidget(b)
        self.buttons["forward"].setObjectName("go")
        self.buttons["smaller"].setToolTip("Smaller notes")
        self.buttons["larger"].setToolTip("Larger notes")
        grid.addLayout(row, 4, 0, 1, 2)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        grid.setRowStretch(2, 2)
        grid.setRowStretch(3, 3)
        self._letters(0)
        show.changed.connect(self._refresh)
        self._second = QTimer(self, interval=250, timeout=self._clock)
        self._second.start()
        self._refresh()

    def _letters(self, by: int) -> None:
        self.size_ = max(12, min(48, self.size_ + by))
        self.notes.setStyleSheet(f"QPlainTextEdit {{ font-size: {self.size_}px; color: {theme.HOVER_FG}; padding: 8px; }}")

    def _refresh(self) -> None:
        s = self.show_
        self.where.setText("The end" if s.over else f"Slide {s.at + 1} of {len(s.order)}")
        self.notes.setPlainText("" if s.over else s.notes.get(s.index, ""))
        self.buttons["pause"].setText("Go on" if s.paused_at is not None else "Pause clock")
        QTimer.singleShot(80, self._show_next)
        self._clock()

    def _show_next(self) -> None:
        s = self.show_
        after = None if s.over else s.slide(s.at + 1)
        if after is None:
            self.next.setText("No more slides")
            return
        from PySide6.QtGui import QPixmap
        dpr = self.devicePixelRatioF()
        size = self.next.size() * dpr
        pm = QPixmap.fromImage(after.full.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        q = QPainter(pm)
        q.setPen(QPen(QColor(theme.BTN_EDGE), dpr))
        q.drawRect(0, 0, pm.width() - 1, pm.height() - 1)
        q.end()
        pm.setDevicePixelRatio(dpr)
        self.next.setPixmap(pm)

    def _clock(self) -> None:
        s, gone = self.show_, self.show_.elapsed()
        self.time.setText(clock(gone))
        said = len(s.notes.get(s.index, "").split())
        self.here.setText(f"this slide {clock(s.here())}" + (f", about {clock(said * 60 / WORDS_PER_MINUTE)} by its notes" if said > 10 else ""))
        self.now.setText(time.strftime("%H:%M"))
        if s.target:
            self.progress.setMaximum(s.target * 60)
            self.progress.setValue(min(s.target * 60, int(gone)))
            late = gone > s.target * 60
            self.time.setStyleSheet(f"font-size: 30px; font-weight: 600; color: {theme.AMBER if late else theme.HOVER_FG}; background: transparent;")

    def show_keys(self) -> None:
        d = QDialog(self)
        d.setWindowTitle("Keys while presenting")
        g = QGridLayout(d)
        g.setContentsMargins(18, 16, 18, 16)
        g.setHorizontalSpacing(22)
        for i, (what, key) in enumerate(KEYS):
            g.addWidget(QLabel(what), i, 0)
            k = QLabel(key)
            k.setObjectName("value")
            g.addWidget(k, i, 1)
        d.exec()

    def closeEvent(self, event) -> None:
        self._second.stop()
        self.show_.end()
        event.accept()


class RehearsalReport(QDialog):
    """How long each slide took. Numbers only; nothing is recorded or kept."""

    def __init__(self, show: Show, titles: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Rehearsal")
        self.resize(560, 460)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 14, 16, 14)
        total = sum(show.spent.values())
        said = f"{clock(total)} in all, {len(show.spent)} slides."
        if show.target:
            over = total - show.target * 60
            said += f" That is {clock(abs(over))} {'over' if over > 0 else 'under'} your {show.target} minutes."
        head = QLabel(said)
        head.setObjectName("value")
        head.setWordWrap(True)
        box.addWidget(head)
        self.table = QTableWidget(len(show.spent), 4)
        self.table.setHorizontalHeaderLabels(["Slide", "Title", "Time", "Pace"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        typical = total / max(1, len(show.spent))
        for row, (i, t) in enumerate(sorted(show.spent.items())):
            words = len(show.notes.get(i, "").split())
            pace = f"{words / t * 60:.0f} words a minute" if words > 10 and t > 5 else ""
            for col, text in enumerate((str(i + 1), titles[i] if i < len(titles) else "", clock(t), pace)):
                item = QTableWidgetItem(text)
                if col == 2 and t > 2 * typical and t > 60:
                    item.setForeground(QColor(theme.AMBER))
                    item.setToolTip("Much longer than the others")
                self.table.setItem(row, col, item)
        box.addWidget(self.table, 1)
        note = QLabel("The pace counts the words in your notes. 110 to 150 a minute is easy to follow.")
        note.setObjectName("dim")
        note.setWordWrap(True)
        box.addWidget(note)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close)
        box.addLayout(row)


class StartShow(QDialog):
    """Only when there is a choice to make: two screens, or a rehearsal."""

    def __init__(self, rehearsal: bool, minutes: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Rehearse")
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 14, 16, 14)
        text = QLabel("Speak as you would to the audience and turn the slides yourself. At the end you see how long each one took.")
        text.setWordWrap(True)
        text.setMinimumWidth(380)
        box.addWidget(text)
        row = QHBoxLayout()
        row.addWidget(QLabel("The talk should take"))
        self.minutes = QSpinBox(minimum=0, maximum=240, suffix=" minutes", specialValueText="as long as it takes")
        self.minutes.setValue(minutes)
        row.addWidget(self.minutes)
        row.addStretch(1)
        box.addLayout(row)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel, go = QPushButton("Cancel"), QPushButton("Start")
        go.setObjectName("go")
        go.setDefault(True)
        cancel.clicked.connect(self.reject)
        go.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(go)
        box.addLayout(row)


class Session(QObject):
    """Opens the windows on the right screens and closes them again."""

    finished = Signal()

    def __init__(self, deck, first: int, notes: dict[int, str], window: QWidget, rehearsal: bool = False, target: int = 0, presenter: bool = True):
        super().__init__(window)
        here = window.screen()
        others = [s for s in QApplication.screens() if s is not here]
        stage = others[0] if others else here
        dpr = stage.devicePixelRatio()
        w, h = deck.doc.size()
        room = stage.size()
        width = min(3840, max(640, round(min(room.width(), room.height() * w / h) * dpr)))
        self.show_ = Show(deck, first, width, notes, rehearsal, target, self)
        self.audience = self.presenter = None
        self.show_.views = []
        self._closing = False
        if not rehearsal:
            self.audience = AudienceWindow(self.show_)
            self.show_.views.append(self.audience.view)
            self.audience.setScreen(stage)
            self.audience.setGeometry(stage.geometry())
            self.audience.showFullScreen()
            if self.audience.windowHandle():
                self.audience.windowHandle().setScreen(stage)       # how Wayland is told
        if rehearsal or (others and presenter):
            self.presenter = PresenterWindow(self.show_)
            self.show_.views.append(self.presenter.view)
            self.presenter.setScreen(here)
            self.presenter.showMaximized()
            self.presenter.activateWindow()
            self.presenter.view.setFocus()
        else:
            self.audience.activateWindow()
            self.audience.view.setFocus()
        self.show_.ended.connect(self._close)

    def _close(self) -> None:
        if self._closing:
            return
        self._closing = True
        for w in (self.audience, self.presenter):
            if w:
                w.close()
                w.deleteLater()
        self.finished.emit()
