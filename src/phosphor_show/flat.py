# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Reads what is on every slide: texts, sizes, colours, places, notes, chart numbers.

The engine writes a copy of the open deck as OpenDocument into a private folder, and this
module reads that. It works the same whatever format the deck came from. Nothing here guesses:
the checks, the outline and what a model gets to see all come from this one reading.
"""

from __future__ import annotations

import re
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

NS = {k: f"urn:oasis:names:tc:opendocument:xmlns:{v}:1.0" for k, v in {
    "office": "office", "style": "style", "text": "text", "table": "table", "draw": "drawing", "pres": "presentation",
    "svg": "svg-compatible", "fo": "xsl-fo-compatible", "chart": "chart"}.items()}


def n(tag: str) -> str:
    p, _, t = tag.partition(":")
    return f"{{{NS[p]}}}{t}"


def cm(value: str | None) -> float:
    m = re.match(r"(-?[\d.]+)(cm|mm|in|pt)?", value or "")
    return float(m[1]) * {"cm": 1, "mm": .1, "in": 2.54, "pt": 2.54 / 72, None: 1}[m[2]] if m else 0.0


@dataclass
class Run:
    text: str
    size: float         # points
    colour: str         # "#rrggbb" or ""
    font: str


@dataclass
class Item:
    index: int          # the engine's number for the object on its slide
    kind: str           # title, subtitle, body, text, picture, chart, table, media, shape, line, group
    x: float = 0
    y: float = 0
    w: float = 0
    h: float = 0
    lines: list[tuple[int, str]] = field(default_factory=list)      # (level, text)
    runs: list[Run] = field(default_factory=list)
    alt: str = ""
    empty: bool = False
    ref: str = ""                   # the embedded object's folder, for a chart
    fill: str = ""
    rows: list[list[str]] = field(default_factory=list)             # a table's cells

    @property
    def text(self) -> str:
        return "\n".join(t for _, t in self.lines)


@dataclass
class Slide:
    name: str
    master: str
    items: list[Item]
    notes: str
    background: str
    layout: str = ""

    def first(self, *kinds: str) -> Item | None:
        return next((i for i in self.items if i.kind in kinds), None)

    @property
    def title(self) -> str:
        t = self.first("title")
        return t.text.replace("\n", " ").strip() if t else ""


@dataclass
class Content:
    slides: list[Slide]
    width: float
    height: float
    charts: dict[str, dict] = field(default_factory=dict)
    masters: list[str] = field(default_factory=list)


class _Styles:
    def __init__(self, *roots):
        self.by: dict[tuple[str, str], ET.Element] = {}
        self.default: dict[str, ET.Element] = {}
        self.masters: dict[str, ET.Element] = {}
        self.layouts: dict[str, ET.Element] = {}
        for root in roots:
            for s in root.iter(n("style:style")):
                self.by[s.get(n("style:family")), s.get(n("style:name"))] = s
            for s in root.iter(n("style:default-style")):
                self.default[s.get(n("style:family"))] = s
            for m in root.iter(n("style:master-page")):
                self.masters[m.get(n("style:name"))] = m
            for m in root.iter(n("style:page-layout")):
                self.layouts[m.get(n("style:name"))] = m

    def value(self, chain: list[tuple[str, str | None]], group: str, attr: str) -> str:
        """The nearest setting: each (family, style) in turn, with everything it is based on."""
        for family, name in chain:
            seen = 0
            while name and seen < 20:
                s = self.by.get((family, name))
                if s is None:
                    break
                props = s.find(n(group))
                if props is not None and props.get(n(attr)) and not (attr == "fo:font-size" and props.get(n(attr)).endswith("%")):
                    return props.get(n(attr))
                name, seen = s.get(n("style:parent-style-name")), seen + 1
        d = self.default.get("graphic")
        props = d.find(n(group)) if d is not None else None
        return props.get(n(attr), "") if props is not None else ""


def _plain(e: ET.Element) -> str:
    out = [e.text or ""]
    for c in e:
        if c.tag == n("text:s"):
            out.append(" " * int(c.get(n("text:c"), "1")))
        elif c.tag == n("text:tab"):
            out.append("\t")
        elif c.tag == n("text:line-break"):
            out.append("\n")
        elif c.tag not in (n("office:annotation"),):
            out.append(_plain(c))
        out.append(c.tail or "")
    return "".join(out)


def _paragraphs(box: ET.Element, level: int = 0):
    for c in box:
        if c.tag in (n("text:p"), n("text:h")):
            yield level, c
        elif c.tag == n("text:list"):
            for item in c:
                yield from _paragraphs(item, level + 1)


class _Reader:
    def __init__(self, st: _Styles):
        self.st = st

    def runs(self, box, base: list, outline: str | None):
        lines, runs = [], []
        for level, p in _paragraphs(box):
            lines.append((max(0, level - 1), _plain(p)))
            deep = [("presentation", re.sub(r"outline1$", f"outline{max(1, level)}", outline))] if outline else []

            def walk(e, chain):
                look = lambda a: self.st.value(chain, "style:text-properties", a)
                def add(t):
                    if t and t.strip():
                        runs.append(Run(t.strip(), cm(look("fo:font-size") or "18pt") / 2.54 * 72, look("fo:color"),
                                        (look("fo:font-family") or look("style:font-name")).strip("'\"")))
                add(e.text)
                for c in e:
                    if c.tag == n("text:span") or c.tag == n("text:a"):
                        walk(c, [("text", c.get(n("text:style-name"))), *chain])
                    add(c.tail)
            walk(p, [("paragraph", p.get(n("text:style-name"))), *base[:1], *deep, *base[1:]])
        return lines, runs

    def item(self, i: int, e: ET.Element) -> Item:
        cls = e.get(n("pres:class"), "")
        it = Item(i, "shape", *(cm(e.get(n(f"svg:{a}"))) for a in ("x", "y", "width", "height")))
        it.empty = e.get(n("pres:placeholder")) == "true"
        it.alt = " ".join(filter(None, (e.findtext(n("svg:title")), e.findtext(n("svg:desc")))))
        name = e.get(n("pres:style-name"))
        base = [("presentation", name)] if name else [("graphic", e.get(n("draw:style-name")))]
        if self.st.value(base, "style:graphic-properties", "draw:fill") == "solid":
            it.fill = self.st.value(base, "style:graphic-properties", "draw:fill-color")
        box = e.find(n("draw:text-box"))
        if box is None and e.tag not in (n("draw:frame"), n("draw:g")):
            box = e
        if e.tag == n("draw:g"):
            it.kind = "group"
            for c in e:
                sub = self.item(0, c)
                it.lines += sub.lines
                it.runs += sub.runs
        elif e.tag in (n("draw:line"), n("draw:connector"), n("draw:measure")):
            it.kind = "line"
        elif e.find(n("table:table")) is not None:
            it.kind = "table"
            it.rows = [["\n".join(_plain(p) for p in cell.iter(n("text:p"))) for cell in row.iter(n("table:table-cell"))] for row in e.iter(n("table:table-row"))]
            for cell in e.iter(n("table:table-cell")):
                a, b = self.runs(cell, [("table-cell", cell.get(n("table:style-name")))], None)
                it.lines += a
                it.runs += b
        elif e.find(n("draw:object")) is not None or e.find(n("draw:object-ole")) is not None:
            o = e.find(n("draw:object"))
            it.kind = "chart"
            it.ref = (o.get("{http://www.w3.org/1999/xlink}href", "") if o is not None else "").removeprefix("./")
        elif e.find(n("draw:plugin")) is not None:
            it.kind = "media"
        elif e.find(n("draw:image")) is not None:
            it.kind = "picture"
        if box is not None:
            outline = self.st.by.get(("presentation", name)) if cls == "outline" else None
            parent = outline.get(n("style:parent-style-name")) if outline is not None else None
            it.lines, it.runs = self.runs(box, base, parent)
            if cls or e.tag == n("draw:frame"):
                it.kind = {"title": "title", "subtitle": "subtitle", "outline": "body"}.get(cls, "text")
        if cls and it.empty:
            it.kind = {"title": "title", "subtitle": "subtitle", "outline": "body"}.get(cls, it.kind)
        return it


def _shown(name: str) -> str:
    return re.sub(r"_([0-9a-f]{2})_", lambda x: chr(int(x[1], 16)), name)


SHAPES = {"frame", "custom-shape", "rect", "ellipse", "circle", "line", "polyline", "polygon", "path", "connector", "g", "measure", "caption", "regular-polygon", "control"}


def parse(content: bytes, styles: bytes) -> Content:
    c, s = ET.fromstring(content), ET.fromstring(styles)
    st = _Styles(s, c)
    reader = _Reader(st)
    slides, size = [], (28.0, 15.75)
    for page in c.iter(n("draw:page")):
        master = page.get(n("draw:master-page-name"), "")
        m = st.masters.get(master)
        bg = st.value([("drawing-page", page.get(n("draw:style-name")))], "style:drawing-page-properties", "draw:fill")
        chain = [("drawing-page", page.get(n("draw:style-name")))] if bg == "solid" else []
        if m is not None:
            chain.append(("drawing-page", m.get(n("draw:style-name"))))
            lay = st.layouts.get(m.get(n("style:page-layout-name")))
            props = lay.find(n("style:page-layout-properties")) if lay is not None else None
            if props is not None:
                size = cm(props.get(n("fo:page-width"))), cm(props.get(n("fo:page-height")))
        background = st.value(chain, "style:drawing-page-properties", "draw:fill-color") or "#ffffff"
        items, i = [], 0
        for e in page:
            if e.tag.startswith("{" + NS["draw"] + "}") and e.tag.rpartition("}")[2] in SHAPES:
                items.append(reader.item(i, e))
                i += 1
        notes = ""
        block = page.find(n("pres:notes"))
        if block is not None:
            for f in block.iter(n("draw:frame")):
                if f.get(n("pres:class")) == "notes" and f.find(n("draw:text-box")) is not None:
                    notes = "\n".join(_plain(p) for _, p in _paragraphs(f.find(n("draw:text-box"))))
        slides.append(Slide(page.get(n("draw:name"), ""), _shown(master), items, notes, background,
                            page.get(n("pres:presentation-page-layout-name"), "")))
    return Content(slides, *size, masters=[_shown(m) for m in st.masters])


def chart_data(content: bytes) -> dict:
    """A chart's kind, title and numbers, as charts.build() takes them."""
    root = ET.fromstring(content)
    chart = root.find(".//" + n("chart:chart"))
    if chart is None:
        return {}
    st = _Styles(root)
    area = chart.find(n("chart:plot-area"))
    look = lambda a: st.value([("chart", area.get(n("chart:style-name")))], "style:chart-properties", a) if area is not None else ""
    kind = {"bar": "column", "circle": "pie", "ring": "donut"}.get(chart.get(n("chart:class"), "").partition(":")[2], chart.get(n("chart:class"), "").partition(":")[2])
    if kind == "column" and look("chart:vertical") == "true":
        kind = "bar"
    rows = []
    for row in chart.iter(n("table:table-row")):
        cells = []
        for cell in row:
            value = cell.get(n("office:value"))
            cells += [value if value is not None else "".join(_plain(p) for p in cell.iter(n("text:p")))] * int(cell.get(n("table:number-columns-repeated"), "1"))
        rows.append(cells)
    title = chart.find(n("chart:title"))
    return {"kind": kind, "title": "".join(_plain(p) for p in title.iter(n("text:p"))) if title is not None else "",
            "ink": next((s.find(n("style:text-properties")).get(n("fo:color"), "") for s in root.iter(n("style:style"))
                         if s.find(n("style:text-properties")) is not None and s.find(n("style:text-properties")).get(n("fo:color"))), ""),
            "stacked": look("chart:stacked") == "true", "legend": chart.find(n("chart:legend")) is not None, "rows": rows}


def read(doc, charts: bool = False) -> Content:
    with tempfile.TemporaryDirectory(prefix="pshow-read-") as d:
        copy = Path(d, "deck.odp")
        if not doc.save_as(copy, "odp"):
            raise RuntimeError("The engine could not write a copy of the deck to read.")
        with zipfile.ZipFile(copy) as z:
            out = parse(z.read("content.xml"), z.read("styles.xml"))
            if charts:
                for slide in out.slides:
                    for it in slide.items:
                        if it.ref:
                            try:
                                out.charts[it.ref] = chart_data(z.read(it.ref + "/content.xml"))
                            except KeyError:
                                pass
    return out
