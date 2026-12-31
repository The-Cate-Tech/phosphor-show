# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Charts and tables, written as a one-slide OpenDocument file that is then pasted into the deck.

They arrive as the engine's own chart and table objects: editable in Show, and saved as real
charts and tables in .pptx and .odp, never as pictures.
"""

from __future__ import annotations

from xml.sax.saxutils import escape

_NS = {"office": "office:1.0", "style": "style:1.0", "text": "text:1.0", "table": "table:1.0", "draw": "drawing:1.0", "presentation": "presentation:1.0",
       "chart": "chart:1.0", "fo": "xsl-fo-compatible:1.0", "svg": "svg-compatible:1.0"}
XMLNS = "".join(f' xmlns:{k}="urn:oasis:names:tc:opendocument:xmlns:{v}"' for k, v in _NS.items())
CHART_KINDS = {"column": "Columns", "bar": "Bars", "line": "Lines", "area": "Area", "pie": "Pie", "donut": "Donut", "scatter": "Scatter"}
_CLASS = {"column": "bar", "bar": "bar", "line": "line", "area": "area", "pie": "circle", "donut": "ring", "scatter": "scatter"}
PALETTE = ["#1baf7a", "#4a86e8", "#e8a33d", "#d9534f", "#8e6bd8", "#2fb5c4", "#8a8f98", "#c2559d"]


def number(value) -> float | None:
    try:
        return float(str(value).replace(",", "").replace("%", "").strip())
    except ValueError:
        return None


def _doc(automatic: str, body: str) -> str:
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<office:document{XMLNS} office:version="1.3" office:mimetype="application/vnd.oasis.opendocument.presentation">
<office:automatic-styles><style:page-layout style:name="PM"><style:page-layout-properties fo:page-width="33.867cm" fo:page-height="19.05cm"/></style:page-layout>{automatic}</office:automatic-styles>
<office:master-styles><style:master-page style:name="Default" style:page-layout-name="PM"/></office:master-styles>
<office:body><office:presentation><draw:page draw:name="p" draw:master-page-name="Default">{body}</draw:page></office:presentation></office:body></office:document>'''


def _col(i: int) -> str:
    out = ""
    while True:
        out = chr(65 + i % 26) + out
        i = i // 26 - 1
        if i < 0:
            return out


def chart(spec: dict, ink: str = "#222222", w: float = 22, h: float = 11.5) -> str:
    """spec: kind, title, stacked, legend, rows: [["", "Series 1", ...], ["Label", 1, ...], ...]"""
    kind, rows = spec["kind"], spec["rows"]
    cols, last = len(rows[0]), len(rows)
    cls = _CLASS[kind]
    colours = spec.get("colours") or PALETTE
    text = lambda size, bold="normal": f'<style:text-properties fo:color="{ink}" fo:font-size="{size}pt" fo:font-weight="{bold}" fo:font-family="Carlito"/>'
    styles = [
        f'<style:style style:name="c0" style:family="chart"><style:graphic-properties draw:stroke="none" draw:fill="none"/>{text(14)}</style:style>',
        f'<style:style style:name="ct" style:family="chart">{text(20, "bold")}</style:style>',
        f'<style:style style:name="cl" style:family="chart"><style:graphic-properties draw:stroke="none" draw:fill="none"/>{text(14)}</style:style>',
        f'<style:style style:name="cp" style:family="chart"><style:chart-properties chart:vertical="{str(kind == "bar").lower()}" chart:stacked="{str(bool(spec.get("stacked"))).lower()}" chart:include-hidden-cells="false" chart:auto-position="true" chart:auto-size="true"/></style:style>',
        f'<style:style style:name="ca" style:family="chart"><style:chart-properties chart:display-label="true" chart:logarithmic="false" chart:gap-width="60" chart:overlap="{100 if spec.get("stacked") else -5}"/><style:graphic-properties svg:stroke-color="{ink}"/>{text(14)}</style:style>',
        f'<style:style style:name="cg" style:family="chart"><style:graphic-properties svg:stroke-color="{ink}" svg:stroke-opacity="25%"/></style:style>',
        '<style:style style:name="cw" style:family="chart"><style:graphic-properties draw:stroke="none" draw:fill="none"/></style:style>']
    fill = lambda name, c: (f'<style:style style:name="{name}" style:family="chart"><style:chart-properties chart:symbol-type="automatic"/>'
                            f'<style:graphic-properties draw:fill="solid" draw:fill-color="{c}" svg:stroke-color="{c}" svg:stroke-width="0.1cm" draw:stroke="{"solid" if kind in ("line", "scatter") else "none"}"/></style:style>')
    count = max(cols - 1, last - 1)
    styles += [fill(f"s{i}", colours[i % len(colours)]) for i in range(count)]
    series = []
    for i in range(1, cols):
        c = _col(i)
        points = "".join(f'<chart:data-point chart:style-name="s{j}"/>' for j in range(last - 1)) if kind in ("pie", "donut") else f'<chart:data-point chart:repeated="{last - 1}"/>'
        domain = f'<chart:domain table:cell-range-address="local-table.$A$2:.$A${last}"/>' if kind == "scatter" else ""
        series.append(f'<chart:series chart:style-name="s{i - 1}" chart:values-cell-range-address="local-table.${c}$2:.${c}${last}" chart:label-cell-address="local-table.${c}$1" chart:class="chart:{cls}">{domain}{points}</chart:series>')

    def cell(v):
        x = number(v)
        return (f'<table:table-cell office:value-type="float" office:value="{x!r}"><text:p>{escape(str(v))}</text:p></table:table-cell>' if x is not None and str(v).strip()
                else f'<table:table-cell office:value-type="string"><text:p>{escape(str(v))}</text:p></table:table-cell>')
    label = lambda v: cell(v) if kind == "scatter" else f'<table:table-cell office:value-type="string"><text:p>{escape(str(v))}</text:p></table:table-cell>'
    line = lambda r, head=False: "<table:table-row>" + label(r[0]) + "".join((label if head else cell)(v) for v in r[1:]) + "</table:table-row>"
    table = (f'<table:table table:name="local-table"><table:table-header-columns><table:table-column/></table:table-header-columns><table:table-columns><table:table-column table:number-columns-repeated="{cols - 1}"/></table:table-columns>'
             f'<table:table-header-rows>{line(rows[0], True)}</table:table-header-rows><table:table-rows>{"".join(line(r) for r in rows[1:])}</table:table-rows></table:table>')
    title = f'<chart:title chart:style-name="ct"><text:p>{escape(spec["title"])}</text:p></chart:title>' if spec.get("title") else ""
    legend = '<chart:legend chart:legend-position="bottom" chart:style-name="cl"/>' if spec.get("legend", cols > 2 or kind in ("pie", "donut")) else ""
    categories = "" if kind == "scatter" else f'<chart:categories table:cell-range-address="local-table.$A$2:.$A${last}"/>'
    inner = (f'<office:document{XMLNS} office:version="1.3" office:mimetype="application/vnd.oasis.opendocument.chart"><office:automatic-styles>{"".join(styles)}</office:automatic-styles>'
             f'<office:body><office:chart><chart:chart svg:width="{w}cm" svg:height="{h}cm" chart:class="chart:{cls}" chart:style-name="c0">{title}{legend}'
             f'<chart:plot-area chart:style-name="cp" chart:data-source-has-labels="both" table:cell-range-address="local-table.$A$1:.${_col(cols - 1)}${last}">'
             f'<chart:axis chart:dimension="x" chart:name="primary-x" chart:style-name="ca">{categories}</chart:axis>'
             f'<chart:axis chart:dimension="y" chart:name="primary-y" chart:style-name="ca"><chart:grid chart:style-name="cg" chart:class="major"/></chart:axis>'
             f'{"".join(series)}<chart:wall chart:style-name="cw"/></chart:plot-area>{table}</chart:chart></office:chart></office:body></office:document>')
    return _doc("", f'<draw:frame draw:layer="layout" svg:x="2cm" svg:y="2cm" svg:width="{w}cm" svg:height="{h}cm"><draw:object>{inner}</draw:object></draw:frame>')


def table(rows: list[list], header: bool = True, ink: str = "#222222", accent: str = "#1baf7a", on_accent: str = "#ffffff", w: float = 26, size: int = 18) -> str:
    cols = max(len(r) for r in rows)
    rows = [[str(v) for v in r] + [""] * (cols - len(r)) for r in rows]
    line = f"0.02cm solid {ink}"
    cell = lambda name, fill, colour, bold: (
        f'<style:style style:name="{name}" style:family="table-cell"><style:graphic-properties draw:fill="{"solid" if fill else "none"}" draw:fill-color="{fill or "#ffffff"}" draw:textarea-vertical-align="middle" fo:padding-left="0.3cm" fo:padding-right="0.3cm" fo:padding-top="0.15cm" fo:padding-bottom="0.15cm"/>'
        f'<style:paragraph-properties fo:border-bottom="{line}" fo:border-top="none" fo:border-left="none" fo:border-right="none"/>'
        f'<style:text-properties fo:color="{colour}" fo:font-size="{size}pt" fo:font-weight="{bold}"/></style:style>')
    words = lambda name, colour, bold: (
        f'<style:style style:name="{name}" style:family="text"><style:text-properties fo:color="{colour}" fo:font-size="{size}pt" fo:font-weight="{bold}"/></style:style>')
    automatic = (words("Th", on_accent, "bold") + words("Td", ink, "normal") + cell("th", accent, on_accent, "bold") + cell("td", "", ink, "normal")
                 + f'<style:style style:name="co" style:family="table-column"><style:table-column-properties style:column-width="{w / cols:.3f}cm"/></style:style>'
                 + '<style:style style:name="ro" style:family="table-row"><style:table-row-properties style:row-height="1.2cm"/></style:style>')
    body = "".join(
        '<table:table-row table:style-name="ro">' + "".join(
            f'<table:table-cell table:style-name="{"th" if header and i == 0 else "td"}"><text:p><text:span text:style-name="{"Th" if header and i == 0 else "Td"}">{escape(v)}</text:span></text:p></table:table-cell>' for v in r) + "</table:table-row>"
        for i, r in enumerate(rows))
    return _doc(automatic, f'<draw:frame draw:layer="layout" svg:x="2cm" svg:y="2cm" svg:width="{w}cm" svg:height="{1.2 * len(rows)}cm">'
                f'<table:table table:use-first-row-styles="true"><table:table-column table:style-name="co" table:number-columns-repeated="{cols}"/>{body}</table:table></draw:frame>')
