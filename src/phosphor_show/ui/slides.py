# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The slide list: a strip beside the slide, and the same thing as a wall of all slides (the sorter)."""

from __future__ import annotations

from PySide6.QtCore import QItemSelectionModel, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem, QStyle, QStyledItemDelegate

from . import theme
from .canvas import slide_image


class _Look(QStyledItemDelegate):
    def sizeHint(self, option, index) -> QSize:
        return self.parent().cell()

    def paint(self, p: QPainter, option, index) -> None:
        view: SlideList = self.parent()
        r, n = option.rect, index.row()
        w, h = view.picture()
        x = r.x() + (r.width() - w) // 2 if view.wall else r.x() + 30
        box = QRect(x, r.y() + 8, w, h)
        picture, hidden = view.pictures.get(index.data(Qt.UserRole)), index.data(Qt.UserRole + 1)
        p.fillRect(box, QColor(theme.INPUT_BG))
        if hidden:
            p.setOpacity(.35)
        if picture is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(box, picture)
        p.setOpacity(1)
        on = bool(option.state & QStyle.State_Selected)
        p.setPen(QPen(QColor(theme.ACCENT if on else theme.PAGE_EDGE), 2 if on else 1))
        p.drawRect(box.adjusted(-1, -1, 0, 0))
        f = QFont(p.font())
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(QColor(theme.HOVER_FG if on else theme.DIM))
        label = f"{n + 1}" + ("  hidden" if hidden else "")
        if view.wall:
            p.drawText(QRect(box.x(), box.bottom() + 5, w, 16), Qt.AlignLeft, label)
        else:
            p.drawText(QRect(r.x(), box.y(), 24, 16), Qt.AlignRight, f"{n + 1}")
            if hidden:
                p.drawText(QRect(box.x() + 6, box.y() + 4, w, 16), Qt.AlignLeft, "hidden")


class SlideList(QListWidget):
    picked = Signal(int)                # the person chose another slide
    moved = Signal(list, int)           # these slides, to before this place
    opened = Signal(int)
    menu_wanted = Signal(object)

    def __init__(self, wall: bool = False, parent=None):
        super().__init__(parent)
        self.wall = wall
        self.deck = None
        self.pictures: dict[int, object] = {}
        self._stale: set[int] = set()
        self._size = (16, 9)
        self._quiet = False
        self.setItemDelegate(_Look(self))
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDropIndicatorShown(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setAccessibleName("All slides" if wall else "Slides")
        if wall:
            self.setViewMode(QListWidget.IconMode)
            self.setResizeMode(QListWidget.Adjust)
            self.setMovement(QListWidget.Snap)
            self.setSpacing(6)
        self.setStyleSheet(f"QListWidget {{ background: {theme.PANEL_BG}; border: none; border-radius: 0; }}")
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda at: self.menu_wanted.emit(self.viewport().mapToGlobal(at)))
        self.currentRowChanged.connect(lambda n: None if self._quiet or n < 0 else self.picked.emit(n))
        self.itemDoubleClicked.connect(lambda i: self.opened.emit(self.row(i)))
        self._paint_timer = QTimer(self, interval=0, timeout=self._paint_one)

    def picture(self) -> tuple[int, int]:
        w = 236 if self.wall else max(90, self.viewport().width() - 42)
        return w, max(20, round(w * self._size[1] / max(1, self._size[0])))

    def cell(self) -> QSize:
        w, h = self.picture()
        return QSize(w + 16, h + 28) if self.wall else QSize(w + 34, h + 16)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if not self.wall:
            self.scheduleDelayedItemsLayout()
            self.touch(-1)

    def set_deck(self, deck) -> None:
        self.deck = deck
        self.pictures.clear()
        self.refresh()

    def refresh(self) -> None:
        """Match the list to the deck: slides may have come, gone or moved."""
        if not self.deck:
            return
        self._size = self.deck.doc.size()
        info = [self.deck.doc.part_info(i) for i in range(self.deck.count())]
        self._quiet = True
        while self.count() > len(info):
            self.takeItem(self.count() - 1)
        while self.count() < len(info):
            self.addItem(QListWidgetItem())
        ids = set()
        for i, part in enumerate(info):
            item, key = self.item(i), part.get("hash", -i)
            ids.add(key)
            item.setData(Qt.UserRole, key)
            item.setData(Qt.UserRole + 1, not part.get("visible", 1))
            item.setData(Qt.AccessibleTextRole, f"Slide {i + 1}" + ("" if part.get("visible", 1) else ", hidden"))
            if key not in self.pictures:
                self._stale.add(i)
        for gone in set(self.pictures) - ids:
            del self.pictures[gone]
        self._quiet = False
        self.show_current(self.deck.doc.part())
        self._paint_timer.start()
        self.viewport().update()

    def show_current(self, n: int) -> None:
        if n != self.currentRow() and 0 <= n < self.count():
            self._quiet = True
            self.setCurrentRow(n, QItemSelectionModel.ClearAndSelect)
            self._quiet = False

    def chosen(self) -> list[int]:
        rows = sorted(self.row(i) for i in self.selectedItems())
        return rows or ([self.currentRow()] if self.currentRow() >= 0 else [])

    def touch(self, n: int) -> None:
        """Slide n looks different now; -1 for all."""
        self._stale |= set(range(self.count())) if n < 0 else {n}
        if self.isVisible():
            self._paint_timer.start()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._paint_timer.start()

    def _paint_one(self) -> None:
        """One picture per turn, those in view first, so typing never waits for the list."""
        self._stale = {n for n in self._stale if n < self.count()}
        if not self._stale or not self.deck or not self.isVisible():
            return self._paint_timer.stop()
        view = self.viewport().rect()
        seen = [n for n in self._stale if self.visualItemRect(self.item(n)).intersects(view)]
        if not seen:                    # the rest wait until they are scrolled into view
            return self._paint_timer.stop()
        n = min(seen)
        self._stale.discard(n)
        w = round(self.picture()[0] * self.devicePixelRatioF())
        self.pictures[self.item(n).data(Qt.UserRole)] = slide_image(self.deck.doc, n, w)
        self.viewport().update()

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        super().scrollContentsBy(dx, dy)
        if self._stale:
            self._paint_timer.start()

    def dropEvent(self, event) -> None:
        """The engine moves the slides; the list only says where."""
        if event.source() is not self:
            return event.ignore()
        at = event.position().toPoint()
        item = self.itemAt(at)
        if item is None:
            row = self.count()
        else:
            r = self.visualItemRect(item)
            late = at.x() > r.center().x() if self.wall else at.y() > r.center().y()
            row = self.row(item) + late
        rows = self.chosen()
        event.setDropAction(Qt.IgnoreAction)
        event.accept()
        QTimer.singleShot(0, lambda: self.moved.emit(rows, row))
