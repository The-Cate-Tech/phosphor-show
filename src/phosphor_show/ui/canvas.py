# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The slide canvas: a Qt widget that shows and edits one slide of the deck the engine holds.

The engine renders the slide as square tiles and reports what changed; this widget keeps the
tiles, paints the ones in view and passes keys and mouse input back. The cursor, the selection,
the frame around a selected object and the snapping guides are drawn here, on top.
"""

from __future__ import annotations

import json
from collections import OrderedDict

from PySide6.QtCore import QBuffer, QMimeData, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QContextMenuEvent, QGuiApplication, QImage, QPainter, QPen
from PySide6.QtWidgets import QAbstractScrollArea, QMenu

from .. import pasting
from ..engine import lok
from . import theme

TILE = 256          # logical pixels per tile side
CACHE_TILES = 160   # about 40 MB at 1x
MARGIN = 26         # dark space around the slide, logical pixels
HANDLE = 8          # the squares on a selected object
EDGE = 7            # how near the frame counts as on it
SNAP = 6            # how near a guide pulls
MARKER = "application/x-phosphor-show"      # on the clipboard: this came from here

SHIFT, CTRL, ALT = 4096, 8192, 16384

# Qt key -> the engine's key code (com.sun.star.awt.Key)
_KEYS = {
    Qt.Key_Down: 1024, Qt.Key_Up: 1025, Qt.Key_Left: 1026, Qt.Key_Right: 1027,
    Qt.Key_Home: 1028, Qt.Key_End: 1029, Qt.Key_PageUp: 1030, Qt.Key_PageDown: 1031,
    Qt.Key_Return: 1280, Qt.Key_Enter: 1280, Qt.Key_Escape: 1281, Qt.Key_Tab: 1282,
    Qt.Key_Backtab: 1282, Qt.Key_Backspace: 1283, Qt.Key_Space: 1284,
    Qt.Key_Insert: 1285, Qt.Key_Delete: 1286,
}


def _ints(payload: str) -> list[int]:
    out = []
    for part in payload.replace(";", ",").split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            out.append(int(part))
    return out


def _spelling(payload: str) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """(suggestions, other spelling actions) from the engine's right-click menu.

    Each is (text, command). The engine's full menu is long and mostly opens LibreOffice
    dialogs, which Show does not show, so only the spelling entries are taken from it.
    """
    try:
        items = json.loads(payload).get("menu", [])
    except (ValueError, AttributeError):
        return [], []
    suggestions, actions = [], []
    for item in items:
        command = item.get("command", "")
        text = item.get("text", "").replace("~", "")
        if command.startswith(".uno:SpellCheckApplySuggestion"):
            suggestions.append((text, command))
        elif command.startswith((".uno:SpellCheckIgnoreAll", ".uno:AddToWordbook")):
            actions.append((text, command))
    return suggestions[:6], actions


class Canvas(QAbstractScrollArea):
    state_changed = Signal(str, str)    # ".uno:Bold", "true"
    modified = Signal()
    dialog_message = Signal(str)        # a window or panel the engine described
    engine_event = Signal(int, str)     # search results, context and the rest
    slide_touched = Signal(int)         # this slide looks different now (-1: any of them)
    object_opened = Signal(dict)        # an object that text can't go into was double-clicked
    selected = Signal(object)           # the selected object's description, or None
    files_dropped = Signal(list)
    menu_extra = None                   # set by the window: more entries for the right-click menu
    before_paste = None                 # set by the window: Deck.finish

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: lok.Document | None = None
        self.zoom = 1.0
        self.fit = True                         # the whole slide, following the window's size
        self.grid = False
        self._tiles: OrderedDict[tuple[int, int], QImage] = OrderedDict()
        self._size = (1, 1)
        self._cursor: tuple[int, int, int, int] | None = None
        self._cursor_on = True
        self.typing = False                     # the text cursor is in an object
        self._selection: list[tuple[int, int, int, int]] = []
        self._graphic: tuple[int, int, int, int] | None = None
        self.object: dict | None = None         # what the engine says about the selected object
        self._others: list[QRectF] = []         # where the other objects are, for the guides
        self._grab: dict | None = None
        self._guides: list[tuple[bool, float]] = []
        self._dragging = False
        self._menu_at: QPoint | None = None
        self._menu_wait = QTimer(self, interval=300, singleShot=True, timeout=self._show_menu)
        self._set_scale()
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.setAcceptDrops(True)
        self.setAccessibleName("Slide")
        self.viewport().setMouseTracking(True)
        self._pump = QTimer(self, interval=15, timeout=self.drain)
        self._blink = QTimer(self, interval=530, timeout=self._toggle_cursor)

    # ---- the slide ------------------------------------------------------------------

    def set_document(self, doc: lok.Document | None) -> None:
        self.doc = doc
        self.reset()
        if doc:
            self._pump.start()
            self._blink.start()
            self.zoom_changed()
        else:
            self._pump.stop()
            self._blink.stop()

    def reset(self) -> None:
        """Another slide, or the same one with nothing selected: forget what was drawn on top."""
        self._tiles.clear()
        self._cursor = None
        self.typing = False
        self._menu_at = None
        self._menu_wait.stop()
        self._selection = []
        self._graphic = self._grab = None
        self._guides = []
        if self.object is not None:
            self.object = None
            self.selected.emit(None)
        if self.doc:
            self._size = self.doc.size()
        self._layout()
        self.viewport().update()

    def pause(self) -> None:
        self._pump.stop()

    def resume(self) -> None:
        if self.doc:
            self._pump.start()

    def set_zoom(self, zoom: float) -> None:
        self.fit = False
        self._zoom_to(zoom)

    def _zoom_to(self, zoom: float) -> None:
        zoom = max(0.1, min(4.0, zoom))
        if abs(zoom - self.zoom) < 1e-3:
            return
        self.zoom = zoom
        self._set_scale()
        self._tiles.clear()
        self._layout()
        self.viewport().update()

    def fit_slide(self) -> None:
        self.fit = True
        w, h = (v * 96 / 1440 for v in self._size)
        room_w, room_h = self.viewport().width() - 2 * MARGIN, self.viewport().height() - 2 * MARGIN
        if w > 1 and room_w > 40 and room_h > 40:
            self._zoom_to(min(room_w / w, room_h / h))

    def _set_scale(self) -> None:
        # Whole twips per tile, so neighbouring tiles meet without a seam.
        self._tile_twips = max(1, round(TILE * 1440 / (96 * self.zoom)))
        self.scale = TILE / self._tile_twips     # logical pixels per twip

    def _layout(self) -> None:
        w, h = (int(v * self.scale) + 2 * MARGIN for v in self._size)
        vw, vh = self.viewport().width(), self.viewport().height()
        self.horizontalScrollBar().setRange(0, max(0, w - vw))
        self.horizontalScrollBar().setPageStep(vw)
        self.verticalScrollBar().setRange(0, max(0, h - vh))
        self.verticalScrollBar().setPageStep(vh)
        self.verticalScrollBar().setSingleStep(40)

    def _origin(self) -> QPoint:
        w, h = (int(v * self.scale) for v in self._size)
        x = max(MARGIN, (self.viewport().width() - w) // 2) - self.horizontalScrollBar().value()
        y = max(MARGIN, (self.viewport().height() - h) // 2) - self.verticalScrollBar().value()
        return QPoint(x, y)

    def slide_view(self) -> QRectF:
        return QRectF(QPointF(self._origin()), QRectF(0, 0, self._size[0] * self.scale, self._size[1] * self.scale).size())

    def _to_twips(self, pos: QPointF | QPoint) -> tuple[int, int]:
        o = self._origin()
        return int((pos.x() - o.x()) / self.scale), int((pos.y() - o.y()) / self.scale)

    def _to_view(self, r) -> QRectF:
        o = self._origin()
        return QRectF(o.x() + r[0] * self.scale, o.y() + r[1] * self.scale, r[2] * self.scale, r[3] * self.scale)

    # ---- engine events --------------------------------------------------------------

    def drain(self) -> None:
        if not self.doc:
            return
        dirty, touched, menu = False, set(), None
        for kind, payload in self.doc.events():
            if kind == lok.INVALIDATE_TILES:
                nums = _ints(payload)
                if len(nums) >= 5 and nums[4] != self.doc.part():
                    touched.add(nums[4])
                    continue
                if len(nums) >= 4:
                    self._drop_tiles(*nums[:4])
                    touched.add(self.doc.part())
                else:
                    self._tiles.clear()
                    touched.add(self.doc.part() if payload.strip().endswith(f"{self.doc.part()}") else -1)
                dirty = True
                self.modified.emit()
            elif kind == lok.INVALIDATE_VISIBLE_CURSOR:
                nums = _ints(payload.partition("{")[0])
                if len(nums) >= 4:
                    self._cursor = tuple(nums[:4])
                    self._cursor_on = True
                    self._blink.start()
                    if self.typing:
                        self._keep_visible(self._cursor)
                    dirty = True
            elif kind == lok.CURSOR_VISIBLE:
                self.typing = payload.strip() == "true"
                dirty = True
            elif kind == lok.TEXT_SELECTION:
                nums = _ints(payload)
                self._selection = [tuple(nums[i:i + 4]) for i in range(0, len(nums) - 3, 4)]
                dirty = True
            elif kind == lok.GRAPHIC_SELECTION:
                self._take_selection(payload)
                dirty = True
                self.engine_event.emit(kind, payload)
            elif kind == lok.DOCUMENT_SIZE_CHANGED:
                if self.doc.size() != self._size:
                    self._size = self.doc.size()
                    self._tiles.clear()
                    self._layout()
                    if self.fit:
                        self.fit_slide()
                        self.zoom_changed()
                touched.add(-1)
                dirty = True
            elif kind == lok.JSDIALOG:
                self.dialog_message.emit(payload)
            elif kind == lok.CONTEXT_MENU:
                menu = payload
            elif kind == lok.STATE_CHANGED:
                name, sep, value = payload.partition("=")
                if sep and not payload.lstrip().startswith("{"):
                    self.state_changed.emit(name, value)
            else:
                self.engine_event.emit(kind, payload)
            if not self.doc:            # a slot closed the deck
                return
        for part in {-1} if -1 in touched else touched:
            self.slide_touched.emit(part)
        if dirty:
            self.viewport().update()
        if menu is not None and self._menu_at is not None:
            self._show_menu(menu)

    def _take_selection(self, payload: str) -> None:
        nums = _ints(payload.partition("{")[0])
        self._graphic = tuple(nums[:4]) if len(nums) >= 4 else None
        self._grab = None
        self._guides = []
        said = None
        if self._graphic and "{" in payload:
            try:
                said = json.loads("{" + payload.partition("{")[2])
            except ValueError:
                said = {}
            said["angle"] = nums[4] / 100 if len(nums) > 4 else 0
            here = said.get("OrdNum")
            k = 1440 / 2540
            self._others = [QRectF(r[0] * k, r[1] * k, r[2] * k, r[3] * k) for i, r in enumerate(said.get("ObjectRectangles") or [])
                            if len(r) >= 4 and i != here]
        self.object = said if self._graphic else None
        self.selected.emit(self.object)

    def _drop_tiles(self, x: int, y: int, w: int, h: int) -> None:
        t = self._tile_twips
        for key in [k for k in self._tiles if k[0] * t < x + w and (k[0] + 1) * t > x and k[1] * t < y + h and (k[1] + 1) * t > y]:
            del self._tiles[key]

    def _keep_visible(self, r) -> None:
        if self.fit:
            return
        view, bar, vh = self._to_view(r), self.verticalScrollBar(), self.viewport().height()
        if view.top() < 20:
            bar.setValue(bar.value() + int(view.top()) - 60)
        elif view.bottom() > vh - 20:
            bar.setValue(bar.value() + int(view.bottom()) - vh + 60)

    def _toggle_cursor(self) -> None:
        self._cursor_on = not self._cursor_on
        if self._cursor and self.typing:
            self.viewport().update(self._to_view(self._cursor).toAlignedRect().adjusted(-3, -3, 3, 3))

    # ---- painting -------------------------------------------------------------------

    def _tile(self, i: int, j: int) -> QImage:
        key = (i, j)
        img = self._tiles.get(key)
        if img is not None:
            self._tiles.move_to_end(key)
            return img
        dpr = self.devicePixelRatioF()
        px, t = round(TILE * dpr), self._tile_twips
        img = to_image(self.doc, self.doc.paint(px, px, i * t, j * t, t, t), px, px)
        img.setDevicePixelRatio(dpr)
        self._tiles[key] = img
        while len(self._tiles) > CACHE_TILES:
            self._tiles.popitem(last=False)
        return img

    def paintEvent(self, event) -> None:
        p = QPainter(self.viewport())
        p.fillRect(event.rect(), QColor(theme.VIEW_BG))
        if not self.doc:
            return
        o, slide = self._origin(), self.slide_view()
        area = slide.toAlignedRect() & event.rect()
        p.save()
        p.setClipRect(slide.adjusted(1, 1, -1, -1))     # not the engine's own line around the page
        if not area.isEmpty():
            for j in range(max(0, (area.top() - o.y()) // TILE), (area.bottom() - o.y()) // TILE + 1):
                for k in range(max(0, (area.left() - o.x()) // TILE), (area.right() - o.x()) // TILE + 1):
                    p.drawImage(QPoint(o.x() + k * TILE, o.y() + j * TILE), self._tile(k, j))
        if self.grid:
            self._paint_grid(p, slide)
        if self._selection:
            fill = QColor(theme.ACCENT)
            fill.setAlpha(80)
            for r in self._selection:
                p.fillRect(self._to_view(r), fill)
        if self._cursor and self.typing and self._cursor_on and self.hasFocus():
            c = self._to_view(self._cursor)
            bar = QRectF(c.x(), c.y(), max(1.6, c.width()), c.height())
            p.fillRect(bar.adjusted(-1, 0, 1, 0), QColor("#ffffff"))       # readable on any slide
            p.fillRect(bar, QColor("#101216"))
        p.restore()
        p.setPen(QPen(QColor(theme.PAGE_EDGE), 1))
        p.drawRect(slide.adjusted(-0.5, -0.5, 0.5, 0.5))
        p.setPen(QPen(QColor(theme.GREEN), 1, Qt.DashLine))
        for upright, at in self._guides:
            if upright:
                p.drawLine(QPointF(o.x() + at * self.scale, slide.top()), QPointF(o.x() + at * self.scale, slide.bottom()))
            else:
                p.drawLine(QPointF(slide.left(), o.y() + at * self.scale), QPointF(slide.right(), o.y() + at * self.scale))
        if self._graphic:
            self._paint_frame(p)

    def _paint_grid(self, p: QPainter, slide: QRectF) -> None:
        line = QColor("#808894")
        line.setAlpha(70)
        p.setPen(QPen(line, 1))
        step = slide.width() / 16
        for i in range(1, 16):
            p.drawLine(QPointF(slide.left() + i * step, slide.top()), QPointF(slide.left() + i * step, slide.bottom()))
        y = slide.top() + step
        while y < slide.bottom():
            p.drawLine(QPointF(slide.left(), y), QPointF(slide.right(), y))
            y += step

    def _paint_frame(self, p: QPainter) -> None:
        box = self._grab["now"] if self._grab else self._to_view(self._graphic)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(theme.ACCENT), 1.4, Qt.DashLine if self.typing else Qt.SolidLine))
        p.setBrush(Qt.NoBrush)
        p.drawRect(box)
        p.setPen(QPen(QColor(theme.PANEL_BG), 1))
        p.setBrush(QColor(theme.ACCENT))
        for h in self._handles(box):
            p.drawRect(h)
        if not self.typing:
            knob = self._knob(box)
            p.setPen(QPen(QColor(theme.ACCENT), 1.4))
            p.drawLine(QPointF(box.center().x(), box.top()), knob.center())
            p.drawEllipse(knob)
            if self._grab and self._grab.get("turn") is not None:
                p.setPen(QColor(theme.HOVER_FG))
                p.drawText(knob.center() + QPointF(12, 4), f"{self._grab['turn']:.0f}°")

    def _handles(self, box: QRectF) -> list[QRectF]:
        xs, ys = (box.left(), box.center().x(), box.right()), (box.top(), box.center().y(), box.bottom())
        points = [(xs[i], ys[j]) for j in range(3) for i in range(3) if (i, j) != (1, 1)]
        return [QRectF(x - HANDLE / 2, y - HANDLE / 2, HANDLE, HANDLE) for x, y in points]

    @staticmethod
    def _knob(box: QRectF) -> QRectF:
        return QRectF(box.center().x() - 5, box.top() - 27, 10, 10)

    def resizeEvent(self, event) -> None:
        self._layout()
        if self.fit:
            self.fit_slide()
            self.zoom_changed()
        super().resizeEvent(event)

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        self.viewport().update()

    # ---- moving, sizing and turning -------------------------------------------------

    def _on_frame(self, at: QPointF) -> str:
        """What the pointer is on: "0".."7" a handle, "turn", "edge", "inside" or ""."""
        if not self._graphic:
            return ""
        box = self._to_view(self._graphic)
        for i, h in enumerate(self._handles(box)):
            if h.adjusted(-3, -3, 3, 3).contains(at):
                return str(i)
        if not self.typing and self._knob(box).adjusted(-4, -4, 4, 4).contains(at):
            return "turn"
        if box.adjusted(-EDGE, -EDGE, EDGE, EDGE).contains(at) and not box.adjusted(EDGE, EDGE, -EDGE, -EDGE).contains(at):
            return "edge"
        return "inside" if box.contains(at) else ""

    def _drag(self, at: QPointF, free: bool, plain: bool) -> None:
        g, box = self._grab, self._grab["box"]
        d = at - g["press"]
        self._guides = []
        if g["on"] == "turn":
            c = box.center()
            import math
            angle = math.degrees(math.atan2(c.x() - at.x(), c.y() - at.y())) % 360
            near = round(angle / 15) * 15
            g["turn"] = angle if plain else near % 360
            return
        if g["on"] in ("edge", "inside"):
            now = box.translated(d)
            if free:                    # Shift: straight across or straight down
                now = box.translated(QPointF(d.x(), 0) if abs(d.x()) > abs(d.y()) else QPointF(0, d.y()))
            if not plain:
                now.translate(self._snap(now))
            g["now"], g["to"] = now, g["from"] + (now.topLeft() - box.topLeft())
            return
        i = int(g["on"])
        i += i >= 4                     # 3 x 3 without the middle
        col, row = i % 3 - 1, i // 3 - 1
        w, h = max(8.0, box.width() + col * d.x()), max(8.0, box.height() + row * d.y())
        keep = (self.object or {}).get("type") in (22, 23)      # a picture or chart keeps its shape
        if col and row and (keep != free):
            k = max(w / box.width(), h / box.height())
            w, h = box.width() * k, box.height() * k
        now = QRectF(box.left() if col >= 0 else box.right() - w, box.top() if row >= 0 else box.bottom() - h, w, h)
        g["now"] = now
        g["to"] = QPointF((now.left(), now.center().x(), now.right())[col + 1], (now.top(), now.center().y(), now.bottom())[row + 1])

    def _snap(self, box: QRectF) -> QPointF:
        """Pull towards the middle and edges of the slide and of the other objects."""
        lines_x = [0, self._size[0] / 2, self._size[0]] + [v for r in self._others for v in (r.left(), r.center().x(), r.right())]
        lines_y = [0, self._size[1] / 2, self._size[1]] + [v for r in self._others for v in (r.top(), r.center().y(), r.bottom())]
        o, move = self._origin(), []
        for upright, lines, points in ((True, lines_x, (box.left(), box.center().x(), box.right())), (False, lines_y, (box.top(), box.center().y(), box.bottom()))):
            start = o.x() if upright else o.y()
            best = min(((start + v * self.scale - pt, v) for v in lines for pt in points), key=lambda t: abs(t[0]))
            if abs(best[0]) <= SNAP:
                self._guides.append((upright, best[1]))
                move.append(best[0])
            else:
                move.append(0)
        return QPointF(*move)

    # ---- input ----------------------------------------------------------------------

    @staticmethod
    def _mods(event) -> int:
        m, out = event.modifiers(), 0
        if m & Qt.ShiftModifier:
            out |= SHIFT
        if m & Qt.ControlModifier:
            out |= CTRL
        if m & Qt.AltModifier:
            out |= ALT
        return out

    def keyPressEvent(self, event) -> None:
        if not self.doc:
            return
        key, mods, text = event.key(), self._mods(event), event.text()
        if mods & CTRL and not mods & ALT:
            if key == Qt.Key_C:
                return self.copy()
            if key == Qt.Key_X:
                return self.cut()
            if key == Qt.Key_V:
                return self.paste_plain() if mods & SHIFT else self.paste()
            if key == Qt.Key_Insert:
                return self.copy()
        if mods == SHIFT and key == Qt.Key_Insert:
            return self.paste()
        if mods == SHIFT and key == Qt.Key_Delete:
            return self.cut()
        code = _KEYS.get(key, 0)
        if not code:
            if Qt.Key_A <= key <= Qt.Key_Z:
                code = 512 + key - Qt.Key_A
            elif Qt.Key_0 <= key <= Qt.Key_9:
                code = 256 + key - Qt.Key_0
            elif Qt.Key_F1 <= key <= Qt.Key_F12:
                code = 768 + key - Qt.Key_F1
        char = ord(text[0]) if text and text.isprintable() and not mods & CTRL else 0
        if key in (Qt.Key_Return, Qt.Key_Enter):
            char = 13
        elif key in (Qt.Key_Tab, Qt.Key_Backtab):
            char = 9
        if not code and not char:
            return super().keyPressEvent(event)
        self.doc.key(char, code | mods)

    def inputMethodEvent(self, event) -> None:
        if self.doc and event.commitString():
            self.doc.type_text(event.commitString())

    def _button(self, event) -> int:
        return {Qt.LeftButton: 1, Qt.RightButton: 4}.get(event.button(), 2)

    def mousePressEvent(self, event) -> None:
        if not self.doc:
            return
        self.setFocus()
        at = event.position()
        if event.button() == Qt.LeftButton and self._graphic and not event.modifiers() & Qt.ShiftModifier:
            on = self._on_frame(at)
            if on and not (on == "inside" and self.typing):
                box = self._to_view(self._graphic)
                start = self._handles(box)[int(on)].center() if on.isdigit() else at
                self._grab = {"on": on, "from": start, "to": start, "press": at, "box": box, "now": QRectF(box)}
                return
        x, y = self._to_twips(at)
        self.doc.mouse(lok.MOUSE_DOWN, x, y, 1, self._button(event), self._mods(event))
        self._dragging = event.button() == Qt.LeftButton

    def mouseDoubleClickEvent(self, event) -> None:
        if not self.doc or event.button() != Qt.LeftButton:
            return
        self._grab = None
        if self.object is not None and self._graphic and self._to_view(self._graphic).contains(event.position()) and self.object.get("type") in (22, 23, 34):
            self.object_opened.emit(self.object)        # 22 picture, 23 chart or other object, 34 media
            return
        x, y = self._to_twips(event.position())
        self.doc.mouse(lok.MOUSE_DOWN, x, y, 2, 1, self._mods(event))
        self.doc.mouse(lok.MOUSE_UP, x, y, 2, 1, self._mods(event))

    def mouseMoveEvent(self, event) -> None:
        at = event.position()
        if self._grab:
            if (at - self._grab["press"]).manhattanLength() > 3 or self._grab.get("moving"):
                self._grab["moving"] = True
                self._drag(at, bool(event.modifiers() & Qt.ShiftModifier), bool(event.modifiers() & Qt.AltModifier))
                self.viewport().update()
            return
        if not event.buttons():
            on = self._on_frame(at) if self.doc else ""
            shape = {"edge": Qt.SizeAllCursor, "turn": Qt.CrossCursor, "0": Qt.SizeFDiagCursor, "7": Qt.SizeFDiagCursor, "2": Qt.SizeBDiagCursor,
                     "5": Qt.SizeBDiagCursor, "1": Qt.SizeVerCursor, "6": Qt.SizeVerCursor, "3": Qt.SizeHorCursor, "4": Qt.SizeHorCursor,
                     "inside": Qt.IBeamCursor if self.typing else Qt.SizeAllCursor}.get(on, Qt.ArrowCursor)
            self.viewport().setCursor(shape)
            return
        if self.doc and self._dragging:
            x, y = self._to_twips(at)
            self.doc.mouse(lok.MOUSE_MOVE, x, y, 1, 1, self._mods(event))

    def mouseReleaseEvent(self, event) -> None:
        if not self.doc:
            return
        x, y = self._to_twips(event.position())
        if self._grab:
            g, self._grab = self._grab, None
            self._guides = []
            if g.get("turn") is not None:
                self.turn_to(g["turn"])
            elif g.get("moving") and not g["on"].isdigit():
                # Moved by exact numbers: the engine takes a drag inside a table for selecting cells.
                left, top = self._to_twips(g["now"].topLeft())
                was = self._to_twips(g["box"].topLeft())
                gx, gy = self._graphic[:2]
                self.doc.do(".uno:TransformDialog", json.dumps({k: {"type": "long", "value": str(v)} for k, v in
                                                                (("TransformPosX", gx + left - was[0]), ("TransformPosY", gy + top - was[1]))}))
            elif g.get("moving"):
                self.doc.graphic(0, *self._to_twips(g["from"]))
                self.doc.graphic(1, *self._to_twips(g["to"]))
            else:                       # a plain click after all: let the engine have it
                self.doc.mouse(lok.MOUSE_DOWN, x, y, 1, 1, self._mods(event))
                self.doc.mouse(lok.MOUSE_UP, x, y, 1, 1, self._mods(event))
            self.viewport().update()
            return
        self.doc.mouse(lok.MOUSE_UP, x, y, 1, self._button(event), self._mods(event))
        self._dragging = False
        if event.button() == Qt.LeftButton and not event.modifiers():
            QTimer.singleShot(250, lambda: self._start_typing(x, y))
        if event.button() == Qt.RightButton:
            # The engine answers with what is under the pointer (a misspelling, say). If it
            # says nothing, the plain menu still opens.
            self._menu_at = event.position().toPoint()
            self._menu_wait.start()

    def _start_typing(self, x: int, y: int) -> None:
        """One click in a text box starts typing. On a busy computer the engine now and then only
        selects the box; then this is the second click."""
        g = self._graphic
        if self.doc and not self.typing and self._grab is None and g and (self.object or {}).get("type") in (16, 20, 21) \
                and g[0] <= x <= g[0] + g[2] and g[1] <= y <= g[1] + g[3]:
            self.doc.mouse(lok.MOUSE_DOWN, x, y, 1, 1, 0)
            self.doc.mouse(lok.MOUSE_UP, x, y, 1, 1, 0)

    def turn_to(self, degrees: float) -> None:
        x, y, w, h = self._graphic
        values = {"TransformRotationDeltaAngle": round((degrees - (self.object or {}).get("angle", 0)) * 100), "TransformRotationX": x + w // 2, "TransformRotationY": y + h // 2}
        self.doc.do(".uno:TransformDialog", json.dumps({k: {"type": "long", "value": str(v)} for k, v in values.items()}))

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.ControlModifier:
            self.set_zoom(self.zoom * (1.1 if event.angleDelta().y() > 0 else 1 / 1.1))
            self.zoom_changed()
        elif self.verticalScrollBar().maximum() == 0 and self.doc:
            self.turned(-1 if event.angleDelta().y() > 0 else 1)
        else:
            super().wheelEvent(event)

    def zoom_changed(self) -> None:     # these two are replaced by the window
        pass

    def turned(self, by: int) -> None:
        pass

    def dragEnterEvent(self, event) -> None:
        if any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, event) -> None:
        self.files_dropped.emit([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()])
        event.acceptProposedAction()

    def focusInEvent(self, event) -> None:
        self.viewport().update()
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self.viewport().update()
        super().focusOutEvent(event)

    # ---- right-click menu -----------------------------------------------------------

    def contextMenuEvent(self, event) -> None:
        # Right-clicks are handled in mouseReleaseEvent; this is the Menu key and Shift+F10.
        if self.doc and event.reason() == QContextMenuEvent.Keyboard:
            r = self._to_view(self._cursor) if self._cursor else QRectF(20, 20, 1, 1)
            self._menu_at = r.bottomLeft().toPoint()
            self._show_menu()
        event.accept()

    def _show_menu(self, payload: str = "") -> None:
        at, self._menu_at = self._menu_at, None
        self._menu_wait.stop()
        if at is None or not self.doc:
            return
        menu = self.build_menu(payload)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        menu.popup(self.viewport().mapToGlobal(at))

    def build_menu(self, payload: str = "") -> QMenu:
        menu = QMenu(self)
        suggestions, actions = _spelling(payload)

        def spelling(entries, bold):
            for text, command in entries:
                a = menu.addAction(text.replace("&", "&&"))
                if bold:
                    f = a.font()
                    f.setBold(True)
                    a.setFont(f)
                a.triggered.connect(lambda _=False, c=command: self.doc and self.doc.command(c))

        if suggestions or actions:
            spelling(suggestions, True)
            if not suggestions:
                menu.addAction("No suggestions").setEnabled(False)
            menu.addSeparator()
            spelling(actions, False)
            menu.addSeparator()
        selected = bool(self._selection)
        held = QGuiApplication.clipboard().mimeData()
        can_paste = bool(held and (held.hasText() or held.hasHtml() or held.hasImage()))
        selected = selected or bool(self._graphic)
        for text, slot, enabled in (
            ("Cut\tCtrl+X", self.cut, selected),
            ("Copy\tCtrl+C", self.copy, selected),
            ("Paste\tCtrl+V", self.paste, can_paste),
            ("Paste Without Formatting\tCtrl+Shift+V", self.paste_plain, can_paste),
            ("Delete", self.delete_selection, selected),
            (None, None, None),
            ("Select All\tCtrl+A", self.select_all, True),
        ):
            if text is None:
                menu.addSeparator()
                continue
            a = menu.addAction(text)
            a.setEnabled(enabled)
            a.triggered.connect(lambda _=False, s=slot: s())
        if self.menu_extra:
            self.menu_extra(menu)
        return menu

    # ---- clipboard ------------------------------------------------------------------

    # Copying puts three forms on the desktop's clipboard (formatted text, RTF, plain text), so
    # other programs get what they can use, plus a marker. Pasting something that carries the
    # current marker uses the engine's own copy, which keeps everything, pictures included.

    _copies = 0

    def _stamp(self) -> bytes:
        return f"{id(self)}-{self._copies}".encode()

    def copy(self) -> None:
        text = self.doc.selection() if self.doc else ""
        if not self.doc or not (text or self._graphic):
            return
        data = QMimeData()
        if text:
            for mime in ("text/html", "text/rtf"):
                rich = self.doc.selection(mime)
                if rich and mime == "text/html":
                    data.setHtml(rich)
                elif rich:
                    data.setData(mime, rich.encode())
            data.setText(text)
        self.doc.command(".uno:Copy")
        self._copies += 1
        data.setData(MARKER, self._stamp())
        QGuiApplication.clipboard().setMimeData(data)

    def cut(self) -> None:
        if self.doc and (self._graphic or self.doc.selection()):
            self.copy()
            self.delete_selection()

    def delete_selection(self) -> None:
        if self.doc and (self._graphic or self.doc.selection()):
            self.doc.key(0, 1286)

    def select_all(self) -> None:
        if self.doc:
            self.doc.command(".uno:SelectAll")

    def paste_plain(self) -> None:
        if self.before_paste:
            self.before_paste()
        text = QGuiApplication.clipboard().text()
        if self.doc and text:
            self.doc.paste(text)

    def paste(self) -> None:
        if self.before_paste:
            self.before_paste()
        """Keep the look the text had where it was copied."""
        data = QGuiApplication.clipboard().mimeData()
        if not self.doc or not data:
            return
        if data.hasFormat(MARKER) and bytes(data.data(MARKER)) == self._stamp():
            self.doc.command(".uno:Paste")
        elif data.hasHtml() and data.html().strip():
            self.doc.paste(pasting.clean(data.html()), "text/html")
        elif data.hasImage():
            self._paste_image(data)
        else:
            self.paste_plain()

    def paste_matching(self) -> None:
        if self.before_paste:
            self.before_paste()
        """Keep headings, lists, links, bold and italic; take this deck's font and colours."""
        data = QGuiApplication.clipboard().mimeData()
        if self.doc and data and data.hasHtml() and data.html().strip():
            self.doc.paste(pasting.clean(data.html(), match=True), "text/html")
        else:
            self.paste_plain()

    def _paste_image(self, data) -> None:
        image = QImage(data.imageData())
        if not image.isNull():
            buf = QBuffer()
            buf.open(QBuffer.WriteOnly)
            image.save(buf, "PNG")
            self.doc.paste(bytes(buf.data()), "image/png")


def to_image(doc, buf, w: int, h: int) -> QImage:
    """Pixels from the engine as a picture of their own."""
    img = QImage(buf, w, h, w * 4, QImage.Format_ARGB32_Premultiplied).copy()
    return img if doc.bgra else img.rgbSwapped()


def slide_image(doc, part: int, width: int) -> QImage:
    w, h = doc.size()
    height = max(1, round(width * h / max(1, w)))
    return _without_rim(to_image(doc, doc.paint_part(part, width, height, 0, 0, w, h), width, height))


def _without_rim(img: QImage) -> QImage:
    """The engine draws a thin line around the page. Cover it with the pixels just inside."""
    w, h, k = img.width(), img.height(), 2
    if w < 12 or h < 12:
        return img
    inside = img.copy()
    p = QPainter(img)
    p.setCompositionMode(QPainter.CompositionMode_Source)
    p.drawImage(QRectF(0, 0, k, h), inside, QRectF(k, 0, 1, h))
    p.drawImage(QRectF(w - k, 0, k, h), inside, QRectF(w - k - 1, 0, 1, h))
    inside = img.copy()
    p.drawImage(QRectF(0, 0, w, k), inside, QRectF(0, k, w, 1))
    p.drawImage(QRectF(0, h - k, w, k), inside, QRectF(0, h - k - 1, w, 1))
    p.end()
    return img
