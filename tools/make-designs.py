#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Writes the designs in src/phosphor_show/designs. All original: plain shapes and colours, no
pictures, nothing taken from another program's templates. Each design is a flat OpenDocument file
with two masters, "<Name>" for content and "<Name> Cover" for title slides, and one slide of each.

    python3 tools/make-designs.py
"""
from pathlib import Path
from xml.sax.saxutils import quoteattr as q

OUT = Path(__file__).resolve().parent.parent / "src/phosphor_show/designs"
W, H = 33.867, 19.05        # 16:9, in cm

# name: (background, ink, quiet ink, accent, heading font, text font, motif)
DESIGNS = {
    "Phosphor Night": ("#0d0f13", "#f2f4f8", "#9aa3b2", "#33ff8a", "Inter", "Inter", "line"),
    "Phosphor Paper": ("#ffffff", "#14171d", "#5b6472", "#0b7a43", "Inter", "Inter", "line"),
    "Slate": ("#1f2a38", "#f4f7fb", "#a9b8cb", "#7cc4ff", "Carlito", "Carlito", "band"),
    "Plain": ("#ffffff", "#1a1a1a", "#666666", "#1a1a1a", "Carlito", "Carlito", "none"),
    "Chalk": ("#23352c", "#f7f5ec", "#b9c9bd", "#ffd866", "Caladea", "Carlito", "frame"),
    "Harvest": ("#fbf6ec", "#33261a", "#7b6752", "#b4490f", "Caladea", "Carlito", "band"),
    "Ember": ("#1c1213", "#fbeeea", "#c5a8a2", "#ff8a5c", "Inter", "Inter", "corner"),
    "Lagoon": ("#f2fafa", "#10343a", "#4d6f75", "#007c89", "Carlito", "Carlito", "corner"),
}


def style(name, family, inner, parent=None, extra=""):
    p = f' style:parent-style-name={q(parent)}' if parent else ""
    shown = f' style:display-name={q(name.replace("_20_", " "))}' if "_20_" in name else ""
    return f'<style:style style:name={q(name)}{shown} style:family="{family}"{p}{extra}>{inner}</style:style>'


def text(size, colour, font, bold=False):
    w = "bold" if bold else "normal"
    return (f'<style:text-properties fo:color="{colour}" style:font-name={q(font)} fo:font-family={q(font)} fo:font-size="{size}pt" '
            f'fo:font-weight="{w}" fo:language="en" fo:country="US"/>')


def enc(name):
    return "".join(c if c.isalnum() else f"_{ord(c):02x}_" for c in name)


def rect(x, y, w, h, fill):
    return f'<draw:rect draw:style-name="{fill}" draw:layer="backgroundobjects" svg:x="{x}cm" svg:y="{y}cm" svg:width="{w}cm" svg:height="{h}cm"/>'


def motif(kind, cover):
    if kind == "line":
        return rect(2.2, 12.3, 5, .1, "acc") if cover else rect(1.7, 3.55, W - 3.4, .035, "quiet") + rect(1.7, 3.5, 3.2, .1, "acc")
    if kind == "band":
        return rect(0, 0, 1.1, H, "acc") if cover else rect(0, 0, W, .38, "acc")
    if kind == "frame":
        m = .7
        return "".join((rect(m, m, W - 2 * m, .05, "quiet"), rect(m, H - m, W - 2 * m, .05, "quiet"),
                        rect(m, m, .05, H - 2 * m, "quiet"), rect(W - m, m, .05, H - 2 * m, "quiet"))) + (rect(2.2, 12.3, 5, .1, "acc") if cover else "")
    if kind == "corner":
        pts = "0,0 1000,0 1000,1000"
        s = 7 if cover else 2.2
        return (f'<draw:polygon draw:style-name="acc" draw:layer="backgroundobjects" svg:x="{W - s}cm" svg:y="0cm" svg:width="{s}cm" svg:height="{s}cm" '
                f'svg:viewBox="0 0 1000 1000" draw:points="{pts}"/>')
    return ""


def frame(cls, st, x, y, w, h, body, placeholder=True, family="presentation"):
    ph = ' presentation:placeholder="true"' if placeholder else ""
    return (f'<draw:frame presentation:style-name={q(st)} draw:layer="layout" svg:x="{x}cm" svg:y="{y}cm" svg:width="{w}cm" svg:height="{h}cm" '
            f'presentation:class="{cls}"{ph}><draw:text-box>{body}</draw:text-box></draw:frame>')


def build(name, spec):
    bg, ink, quiet, accent, head, body, kind = spec
    masters, styles = [], []
    for title, cover in ((name, False), (name + " Cover", True)):
        e = enc(title)
        t_size, t_col = (48, ink) if cover else (34, ink)
        align = "start"
        styles.append(style(f"{e}-background", "presentation", f'<style:graphic-properties draw:stroke="none" draw:fill="solid" draw:fill-color="{bg}"/>'))
        styles.append(style(f"{e}-title", "presentation",
            f'<style:graphic-properties draw:stroke="none" draw:fill="none" draw:textarea-vertical-align="{"bottom" if cover else "middle"}" draw:auto-grow-height="false" draw:fit-to-size="shrink-to-fit" style:shrink-to-fit="true"/>'
            f'<style:paragraph-properties fo:text-align="{align}" fo:line-height="95%"/>' + text(t_size, t_col, head, True)))
        styles.append(style(f"{e}-subtitle", "presentation",
            '<style:graphic-properties draw:stroke="none" draw:fill="none" draw:textarea-vertical-align="top" draw:auto-grow-height="false"/>'
            f'<style:paragraph-properties fo:text-align="{align}"/>' + text(24, quiet, body)))
        bullets = "".join(
            f'<text:list-level-style-bullet text:level="{i}" text:bullet-char="{"•" if i % 2 else "–"}"><style:list-level-properties text:space-before="{(i - 1) * .9:.2f}cm" text:min-label-width="0.8cm"/>'
            f'<style:text-properties fo:font-family="Liberation Sans" fo:color="{accent}" fo:font-size="100%"/></text:list-level-style-bullet>' for i in range(1, 10))
        for i in range(1, 10):
            size = max(16, 26 - (i - 1) * 3)
            gp = ('<style:graphic-properties draw:stroke="none" draw:fill="none" draw:textarea-vertical-align="top" draw:auto-grow-height="false" draw:fit-to-size="shrink-to-fit" style:shrink-to-fit="true">'
                  f'<text:list-style style:name="{e}-outline1">{bullets}</text:list-style></style:graphic-properties>') if i == 1 else ""
            styles.append(style(f"{e}-outline{i}", "presentation", gp + f'<style:paragraph-properties fo:margin-top="{.35 if i == 1 else .2}cm" fo:margin-bottom="0cm" fo:line-height="105%"/>'
                                + text(size, ink if i < 3 else quiet, body), f"{e}-outline{i - 1}" if i > 1 else None))
        styles.append(style(f"{e}-notes", "presentation", '<style:graphic-properties draw:stroke="none" draw:fill="none"/>' + text(14, "#000000", "Carlito")))
        styles.append(style(f"{e}-backgroundobjects", "presentation", '<style:graphic-properties draw:shadow="hidden"/>' + text(12, quiet, body)))
        tx = 2.2 if cover else 1.7
        title_box = frame("title", f"{e}-title", tx, 4.2 if cover else .9, W - 2 * tx, 7.4 if cover else 2.4, "")
        out_box = frame("outline", f"{e}-outline1", tx, 12.9 if cover else 4.3, W - 2 * tx, 3.6 if cover else 12.4, "")
        foot = ""
        if not cover:
            foot = "".join(f'<draw:frame presentation:style-name="foot{a}" draw:text-style-name="p{a}" draw:layer="backgroundobjects" svg:x="{x}cm" svg:y="17.45cm" svg:width="{w}cm" svg:height="1cm" presentation:class="{c}"><draw:text-box><text:p text:style-name="p{a}">{f}</text:p></draw:text-box></draw:frame>'
                for c, x, w, a, f in (("date-time", 1.7, 7, "start", "<presentation:date-time/>"), ("footer", 10.4, 13, "center", "<presentation:footer/>"),
                                      ("page-number", W - 8.7, 7, "end", "<text:page-number>&lt;number&gt;</text:page-number>")))
        notes = ('<presentation:notes style:page-layout-name="PMN"><draw:page-thumbnail presentation:style-name=' + q(f"{e}-title") +
                 ' draw:layer="backgroundobjects" svg:x="2.8cm" svg:y="2.1cm" svg:width="15.4cm" svg:height="8.7cm"/>'
                 + frame("notes", f"{e}-notes", 2.1, 12.4, 16.8, 13, "") + "</presentation:notes>")
        masters.append(f'<style:master-page style:name={q(e)} style:display-name={q(title)} style:page-layout-name="PM" draw:style-name="{"cover" if cover else "content"}-bg">'
                       f'{motif(kind, cover)}{title_box}{out_box}{foot}{notes}</style:master-page>')
    c, k = enc(name), enc(name + " Cover")
    page = lambda n, m, layout, a, b, note: (
        f'<draw:page draw:name="{n}" draw:style-name="dp" draw:master-page-name="{m}" presentation:presentation-page-layout-name="{layout}">{a}{b}'
        f'<presentation:notes draw:style-name="dpn"><draw:page-thumbnail draw:layer="layout" svg:x="2.8cm" svg:y="2.1cm" svg:width="15.4cm" svg:height="8.7cm" draw:page-number="{note}" presentation:class="page"/>'
        + frame("notes", f"{m}-notes", 2.1, 12.4, 16.8, 13, "") + "</presentation:notes></draw:page>")
    pages = page("cover", k, "AL0", frame("title", f"{k}-title", 2.2, 4.2, W - 4.4, 7.4, ""), frame("subtitle", f"{k}-subtitle", 2.2, 12.9, W - 4.4, 3.6, ""), 1)
    pages += page("content", c, "AL1", frame("title", f"{c}-title", 1.7, .9, W - 3.4, 2.4, ""), frame("outline", f"{c}-outline1", 1.7, 4.3, W - 3.4, 12.4, ""), 2)
    fonts = "".join(f'<style:font-face style:name={q(f)} svg:font-family={q(f)}/>' for f in sorted({head, body, "Carlito"}))
    solid = lambda n, col: style(n, "graphic", f'<style:graphic-properties draw:stroke="none" draw:fill="solid" draw:fill-color="{col}"/>')
    foots = "".join(style(f"foot{a}", "presentation", '<style:graphic-properties draw:stroke="none" draw:fill="none" draw:textarea-vertical-align="middle" draw:auto-grow-height="false"/>')
                    + style(f"p{a}", "paragraph", f'<style:paragraph-properties fo:text-align="{a}"/>' + text(12, quiet, body)) for a in ("start", "center", "end"))
    dp = '<style:drawing-page-properties draw:fill="solid" draw:fill-color="{}" draw:background-size="border"/>'
    ns = {"office": "office", "style": "style", "text": "text", "table": "table", "draw": "drawing", "presentation": "presentation"}
    xmlns = "".join(f' xmlns:{a}="urn:oasis:names:tc:opendocument:xmlns:{b}:1.0"' for a, b in ns.items())
    xmlns += "".join(f' xmlns:{a}="urn:oasis:names:tc:opendocument:xmlns:{b}-compatible:1.0"' for a, b in (("fo", "xsl-fo"), ("svg", "svg")))
    layout = lambda n, a, b: f'<style:presentation-page-layout style:name="{n}">{a}{b}</style:presentation-page-layout>'
    ph = lambda o, x, y, w, h: f'<presentation:placeholder presentation:object="{o}" svg:x="{x}cm" svg:y="{y}cm" svg:width="{w}cm" svg:height="{h}cm"/>'
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<!-- A Phosphor Show design. Written by tools/make-designs.py. Copyright (C) 2026 Dennis Godowsky, GPL-3.0-or-later;
     decks made from it are yours, with no licence attached (docs/LICENSING.md). -->
<office:document{xmlns} office:version="1.3" office:mimetype="application/vnd.oasis.opendocument.presentation">
<office:font-face-decls>{fonts}</office:font-face-decls>
<office:styles>
<style:default-style style:family="graphic"><style:graphic-properties draw:fill-color="{accent}" svg:stroke-color="{quiet}" fo:wrap-option="no-wrap"/>{text(18, ink, body)}</style:default-style>
{style("standard", "graphic", f'<style:graphic-properties draw:stroke="solid" svg:stroke-width="0cm" svg:stroke-color="{quiet}" draw:fill="solid" draw:fill-color="{accent}" draw:textarea-vertical-align="middle"/><style:paragraph-properties fo:text-align="center"/>' + text(18, bg, body))}
{"".join(styles)}
{layout("AL0", ph("title", 2.2, 4.2, W - 4.4, 7.4), ph("subtitle", 2.2, 12.9, W - 4.4, 3.6))}
{layout("AL1", ph("title", 1.7, .9, W - 3.4, 2.4), ph("outline", 1.7, 4.3, W - 3.4, 12.4))}
</office:styles>
<office:automatic-styles>
<style:page-layout style:name="PM"><style:page-layout-properties fo:margin="0cm" fo:page-width="{W}cm" fo:page-height="{H}cm" style:print-orientation="landscape"/></style:page-layout>
<style:page-layout style:name="PMN"><style:page-layout-properties fo:margin="0cm" fo:page-width="21cm" fo:page-height="29.7cm" style:print-orientation="portrait"/></style:page-layout>
{style("content-bg", "drawing-page", dp.format(bg))}{style("cover-bg", "drawing-page", dp.format(bg))}
{style("dp", "drawing-page", '<style:drawing-page-properties presentation:background-visible="true" presentation:background-objects-visible="true" presentation:display-footer="true" presentation:display-page-number="true" presentation:display-date-time="false"/>')}
{style("dpn", "drawing-page", '<style:drawing-page-properties presentation:display-header="false"/>')}
{solid("acc", accent)}{solid("quiet", quiet)}{foots}
</office:automatic-styles>
<office:master-styles>
<draw:layer-set><draw:layer draw:name="layout"/><draw:layer draw:name="background"/><draw:layer draw:name="backgroundobjects"/><draw:layer draw:name="controls"/><draw:layer draw:name="measurelines"/></draw:layer-set>
{"".join(masters)}
</office:master-styles>
<office:body><office:presentation>{pages}</office:presentation></office:body>
</office:document>
'''


OUT.mkdir(parents=True, exist_ok=True)
for n, s in DESIGNS.items():
    (OUT / f"{n}.fodp").write_text(build(n, s), encoding="utf-8")
print(f"wrote {len(DESIGNS)} designs")
