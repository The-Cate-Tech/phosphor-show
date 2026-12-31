# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Slide changes and animations, played from the engine's description of them.

LibreOffice tells what happens on a slide as a tree of timed steps, the same model .odp and .pptx
files use. This module turns the tree into steps (one per click), and works out for any moment
where each object is, how large, how turned, how see-through, and which part of it shows.
What it doesn't know (3D slide changes, sounds, text that changes colour) falls back to a fade or
is left out; docs/TESTING.md lists it.
"""

from __future__ import annotations

import ast
import math
import operator
import random
import re
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainterPath, QPolygonF

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow}
_CALLS = {"sin": math.sin, "cos": math.cos, "abs": abs, "sqrt": math.sqrt, "min": min, "max": max, "exp": math.exp}


def number(text: str, names: dict[str, float]) -> float:
    """The small formulas in animations ("1+height/2", "y-sin(pi*$)/3"). Arithmetic only: the text
    comes from a file, so it is taken apart and never executed."""
    def value(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name) and node.id in names:
            return names[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            a, b = value(node.left), value(node.right)
            if isinstance(node.op, ast.Pow) and (abs(a) > 1e3 or abs(b) > 8):
                raise ValueError("too large")
            return _OPS[type(node.op)](a, b)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            return -value(node.operand) if isinstance(node.op, ast.USub) else value(node.operand)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _CALLS and not node.keywords:
            return float(_CALLS[node.func.id](*(value(a) for a in node.args)))
        raise ValueError("not arithmetic")
    try:
        if len(text) > 200:
            raise ValueError
        return value(ast.parse(text.replace("$", "t_").replace("^", "**").strip(), mode="eval").body)
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, TypeError, RecursionError):
        return 0.0


def seconds(text, default: float = 0.0) -> float:
    m = re.fullmatch(r"\s*([\d.]+)\s*(ms|s)?\s*", str(text if text is not None else ""))
    return float(m[1]) / (1000 if m[2] == "ms" else 1) if m else default


# ---- which part shows ----------------------------------------------------------------------

def _pie(r: QRectF, start: float, sweep: float) -> QPainterPath:
    d = math.hypot(r.width(), r.height())
    box = QRectF(r.center().x() - d, r.center().y() - d, 2 * d, 2 * d)
    p = QPainterPath(r.center())
    p.arcTo(box, start, sweep)
    p.closeSubpath()
    return p


def mask(kind: str, sub: str, r: QRectF, u: float, forward: bool = True) -> QPainterPath | None:
    """The part of r that shows when a change is u (0 to 1) done; None means: fade instead."""
    kind, sub, p, w, h = kind or "", sub or "", QPainterPath(), r.width(), r.height()
    p.setFillRule(Qt.WindingFill)           # pieces that touch or overlap still count as one

    def whole_minus(path):
        q = QPainterPath()
        q.addRect(r)
        return q.subtracted(path)
    if kind == "BarWipe" and sub != "FadeOverColor":
        if sub == "TopToBottom":
            p.addRect(QRectF(r.x(), r.y() if forward else r.bottom() - h * u, w, h * u))
        else:
            p.addRect(QRectF(r.x() if forward else r.right() - w * u, r.y(), w * u, h))
        return p
    if kind in ("BlindWipe", "BlindsWipe"):
        for i in range(8):
            if sub == "Vertical":
                p.addRect(QRectF(r.x() + i * w / 8, r.y(), w / 8 * u, h))
            else:
                p.addRect(QRectF(r.x(), r.y() + i * h / 8, w, h / 8 * u))
        return p
    if kind == "BarnDoorWipe":
        v = u if forward else 1 - u
        band = QRectF(r.x(), r.center().y() - h * v / 2, w, h * v) if sub == "Horizontal" else QRectF(r.center().x() - w * v / 2, r.y(), w * v, h)
        p.addRect(band)
        return p if forward else whole_minus(p)
    if kind in ("IrisWipe", "EllipseWipe", "RoundRectWipe", "MiscShapeWipe", "PlusWipe"):
        v = u if forward else 1 - u
        k = math.sqrt(2) if kind == "EllipseWipe" else 1
        box = QRectF(0, 0, w * v * k, h * v * k)
        box.moveCenter(r.center())
        if kind == "EllipseWipe":
            p.addEllipse(box)
        elif sub == "Diamond":
            box = QRectF(0, 0, w * v * 2, h * v * 2)
            box.moveCenter(r.center())
            p.addPolygon(QPolygonF([QPointF(box.center().x(), box.top()), QPointF(box.right(), box.center().y()), QPointF(box.center().x(), box.bottom()), QPointF(box.left(), box.center().y())]))
        else:
            p.addRect(box)
        return p if forward else whole_minus(p)
    if kind in ("FourBoxWipe", "BoxWipe"):
        v = u if forward else 1 - u
        for x in (r.x(), r.right() - w / 2 * v):
            for y in (r.y(), r.bottom() - h / 2 * v):
                p.addRect(QRectF(x, y, w / 2 * v, h / 2 * v))
        return p if forward else whole_minus(p)
    if kind in ("PineWheelWipe", "PinWheelWipe", "ClockWipe", "SingleSweepWipe"):
        blades = int((re.match(r"(\d)", sub) or [0, "1"])[1]) or 1
        for i in range(blades):
            p = p.united(_pie(r, 90 + i * 360 / blades, -360 / blades * u))
        return p
    if kind in ("FanWipe", "DoubleSweepWipe", "DoubleFanWipe"):
        return _pie(r, 90 - 180 * u, 360 * u)
    if kind == "CheckerBoardWipe":
        cw, ch = w / 8, h / 6
        for i in range(9):
            for j in range(7):
                if sub == "Across":
                    p.addRect(QRectF(r.x() + (i - (j % 2) / 2) * cw, r.y() + j * ch, cw * u, ch).intersected(r))
                else:
                    p.addRect(QRectF(r.x() + i * cw, r.y() + (j - (i % 2) / 2) * ch, cw, ch * u).intersected(r))
        return p
    if kind in ("RandomBarWipe", "Dissolve"):
        rnd = random.Random(7)
        if kind == "Dissolve":
            cells = [(i, j) for i in range(32) for j in range(18)]
            rnd.shuffle(cells)
            for i, j in cells[:round(len(cells) * u)]:
                p.addRect(QRectF(r.x() + i * w / 32, r.y() + j * h / 18, w / 32 + 1, h / 18 + 1))
        else:
            bars = list(range(64))
            rnd.shuffle(bars)
            for i in bars[:round(64 * u)]:
                p.addRect(QRectF(r.x() + i * w / 64, r.y(), w / 64 + 1, h) if sub == "Vertical" else QRectF(r.x(), r.y() + i * h / 64, w, h / 64 + 1))
        return p
    if kind in ("WaterfallWipe", "DiagonalWipe"):
        x = r.x() + (w + h) * u
        p.addPolygon(QPolygonF([QPointF(r.x() - h, r.y()), QPointF(x, r.y()), QPointF(x - h, r.bottom()), QPointF(r.x() - h, r.bottom())]))
        return p.intersected(whole_minus(QPainterPath()))
    return None


_FROM = {"FromTop": (0, -1), "FromBottom": (0, 1), "FromLeft": (-1, 0), "FromRight": (1, 0), "FromTopLeft": (-1, -1), "FromTopRight": (1, -1),
         "FromBottomLeft": (-1, 1), "FromBottomRight": (1, 1)}


def paint_change(p, slide: dict, old, new, r: QRectF, u: float) -> None:
    """Paint the moment u of the change from picture old to picture new."""
    from PySide6.QtGui import QColor
    kind, sub, forward = slide.get("transitionType", ""), slide.get("transitionSubtype", ""), slide.get("transitionDirection", True)
    dx, dy = _FROM.get(sub, (1, 0))
    w, h = r.width(), r.height()
    if kind == "PushWipe" and sub.startswith("Comb"):
        for i in range(8):
            side = 1 if i % 2 else -1
            band = QRectF(r.x(), r.y() + i * h / 8, w, h / 8 + 1) if sub.endswith("Horizontal") else QRectF(r.x() + i * w / 8, r.y(), w / 8 + 1, h)
            move = QPointF(side * w, 0) if sub.endswith("Horizontal") else QPointF(0, side * h)
            p.save()
            p.setClipRect(band)
            p.drawImage(r.translated(move * -u), old)
            p.drawImage(r.translated(move * (1 - u)), new)
            p.restore()
    elif kind == "PushWipe":
        p.drawImage(r.translated(-dx * w * u, -dy * h * u), old)
        p.drawImage(r.translated(dx * w * (1 - u), dy * h * (1 - u)), new)
    elif kind == "SlideWipe":
        if forward:
            p.drawImage(r, old)
            p.drawImage(r.translated(dx * w * (1 - u), dy * h * (1 - u)), new)
        else:
            p.drawImage(r, new)
            p.drawImage(r.translated(dx * w * u, dy * h * u), old)
    elif sub == "FadeOverColor":
        through = QColor(slide.get("transitionFadeColor", "#000000"))
        p.fillRect(r, through)
        p.setOpacity(1 - 2 * u if u < .5 else 2 * u - 1)
        p.drawImage(r, old if u < .5 else new)
        p.setOpacity(1)
    else:
        shape = mask(kind, sub, r, u, forward)
        p.drawImage(r, old)
        if shape is None:
            p.setOpacity(u)
            p.drawImage(r, new)
            p.setOpacity(1)
        else:
            p.save()
            p.setClipPath(shape)
            p.drawImage(r, new)
            p.restore()


# ---- animations ----------------------------------------------------------------------------

@dataclass
class Leaf:
    target: str
    start: float
    dur: float
    node: dict


@dataclass
class Step:
    """What one click sets off."""
    leaves: list[Leaf] = field(default_factory=list)
    by_itself: bool = False             # runs without a click, as the slide opens

    @property
    def length(self) -> float:
        return max((x.start + x.dur for x in self.leaves), default=0.0)


def steps(animations: dict | None) -> list[Step]:
    out: list[Step] = []

    def walk(node: dict, start: float, step: Step) -> float:
        begin = start + seconds(node.get("begin"))
        kids = node.get("children") or []
        if not kids:
            target = str(node.get("targetElement", ""))
            if target:
                step.leaves.append(Leaf(target, begin, max(0.0, seconds(node.get("dur"), 0.0)), node))
            return begin + seconds(node.get("dur"), 0.0)
        end = begin
        if node.get("nodeName") == "Iterate":           # letter by letter: shown as one
            begin += 0
        for kid in kids:
            end = max(end, walk(kid, begin, step))
        return end

    def find(node: dict):
        if node.get("nodeType") == "MainSequence":
            return node
        for kid in node.get("children") or []:
            hit = find(kid)
            if hit:
                return hit
        return None
    main = find((animations or {}).get("root") or {})
    for i, kid in enumerate((main or {}).get("children") or []):
        step = Step()
        walk({**kid, "begin": None}, 0, step)
        text = str(kid.get("begin", ""))
        step.by_itself = i == 0 and text not in ("OnNext", "Indefinite", "indefinite") and (_first_type(kid) in ("WithPrevious", "AfterPrevious"))
        if _first_type(kid) in ("WithPrevious", "AfterPrevious") and i == 0:
            step.by_itself = True
        if step.leaves:
            out.append(step)
    return out


def _first_type(node: dict) -> str:
    if node.get("presetClass") or node.get("nodeType") in ("OnClick", "WithPrevious", "AfterPrevious"):
        return node.get("nodeType", "")
    for kid in node.get("children") or []:
        hit = _first_type(kid)
        if hit:
            return hit
    return ""


@dataclass
class State:
    visible: bool = True
    x: float = 0.0              # the middle, as a part of the slide's width and height
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0
    turn: float = 0.0
    opacity: float = 1.0
    masks: list = field(default_factory=list)


def _along(node: dict, u: float, names: dict[str, float]) -> float | None:
    values = [v for v in str(node.get("values", "")).split(";") if v.strip()]
    if not values:
        ends = [node.get("from"), node.get("to")]
        if ends[1] is None and node.get("by") is not None:
            return number(str(node["by"]), names) * u
        if ends[1] is None:
            return None
        values = [str(ends[0]) if ends[0] is not None else "", str(ends[1])]
    points = [number(v, names) if v else None for v in values]
    if points[0] is None:
        points[0] = names.get("start", 0.0)
    times = [seconds(t) for t in str(node.get("keyTimes", "")).split(";") if t.strip()]
    if len(times) != len(points):
        times = [i / max(1, len(points) - 1) for i in range(len(points))]
    if node.get("calcMode") == "Discrete":
        v = next((p for t, p in reversed(list(zip(times, points))) if u >= t), points[0])
    else:
        v = points[-1]
        for (t0, a), (t1, b) in zip(zip(times, points), list(zip(times, points))[1:]):
            if u <= t1:
                v = a + (b - a) * ((u - t0) / (t1 - t0) if t1 > t0 else 1)
                break
    if node.get("formula"):
        v = number(str(node["formula"]), {**names, "t_": v})
    return v


def state(target: str, home: QRectF, visible: bool, done: list[Step], now: Step | None, t: float) -> State:
    """How an object looks t seconds into the step `now`, with all of `done` behind it.
    home: its place, as parts of the slide's width and height."""
    s = State(visible, home.center().x(), home.center().y(), home.width(), home.height())
    names = {"x": s.x, "y": s.y, "width": s.w, "height": s.h, "pi": math.pi, "e": math.e}
    for step, at in [(d, math.inf) for d in done] + ([(now, t)] if now else []):
        for leaf in step.leaves:
            if leaf.target != target or at < leaf.start:
                continue
            node, name = leaf.node, leaf.node.get("attributeName", "")
            ended = leaf.dur <= 0 or at >= leaf.start + leaf.dur
            u = 1.0 if ended else (at - leaf.start) / leaf.dur
            if str(node.get("autoReverse", "")).lower() == "true" or node.get("autoReverse") is True:
                u = 0.0 if ended else 1 - abs(2 * u - 1)
            kind = node.get("nodeName", "")
            if kind == "Set":
                if name == "Visibility":
                    s.visible = node.get("to") == "visible"
                elif name == "Opacity":
                    s.opacity = number(str(node.get("to", 1)), names)
            elif kind == "TransitionFilter":
                out = str(node.get("transitionMode", node.get("mode", ""))).lower() == "out"
                v = 1 - u if out else u
                if not ended or out:
                    forward = node.get("transitionDirection") != "reverse"
                    s.masks.append((node.get("transitionType", ""), node.get("transitionSubType", ""), v, forward))
                elif not out:
                    s.masks.clear()
            elif kind == "Animate" and name in ("X", "Y", "Width", "Height", "Rotate", "Opacity"):
                key = {"X": "x", "Y": "y", "Width": "w", "Height": "h", "Rotate": "turn", "Opacity": "opacity"}[name]
                v = _along(node, u, {**names, "start": getattr(s, key)})
                if v is not None:
                    setattr(s, key, v)
            elif kind == "AnimateTransform":
                what = node.get("transformType", "")
                if what == "Scale":
                    pair = str(node.get("by") or node.get("to") or "1,1").split(",")
                    kx, ky = number(pair[0], names), number(pair[-1], names)
                    s.w, s.h = s.w * (1 + (kx - 1) * u), s.h * (1 + (ky - 1) * u)
                elif what == "Rotate":
                    s.turn += number(str(node.get("by") or node.get("to") or 0), names) * u
            elif kind == "AnimateMotion" and node.get("path"):
                at_x, at_y = _on_path(str(node["path"]), u)
                s.x, s.y = names["x"] + at_x, names["y"] + at_y
    return s


_paths: dict[str, QPainterPath] = {}


def _on_path(text: str, u: float) -> tuple[float, float]:
    """A point on a motion path (the M, L, C and Z of SVG; numbers are parts of the slide)."""
    if text not in _paths:
        path, last = QPainterPath(), QPointF(0, 0)
        for cmd, rest in re.findall(r"([MLCZmlcz])([^MLCZmlcz]*)", text[:20000]):
            nums = [float(v) for v in re.findall(r"-?\d*\.?\d+(?:e-?\d+)?", rest)]
            pts = [QPointF(a, b) for a, b in zip(nums[::2], nums[1::2])]
            if cmd.islower():
                pts = [q + last for q in pts]
            if cmd in "Mm" and pts:
                path.moveTo(pts[0])
                for q in pts[1:]:
                    path.lineTo(q)
            elif cmd in "Ll":
                for q in pts:
                    path.lineTo(q)
            elif cmd in "Cc":
                for i in range(0, len(pts) - 2, 3):
                    path.cubicTo(*pts[i:i + 3])
            elif cmd in "Zz":
                path.closeSubpath()
            last = path.currentPosition()
        _paths[text] = path
    q = _paths[text].pointAtPercent(max(0.0, min(1.0, u)))
    return q.x(), q.y()
