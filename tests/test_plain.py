# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Everything that needs no engine: outlines, edits, formulas, timelines, the connector's texts."""

import json
import math
import re
from pathlib import Path

import pytest
from PySide6.QtCore import QRectF

from phosphor_show import checks, flat, motion, outline, plan, tools
from phosphor_show.ai import assistant
from phosphor_show.places import PLACES

ROOT = Path(__file__).resolve().parent.parent


def test_outline_marked():
    s = outline.parse("# Talk\nBy me\n\n## One\n- a\n  - b\n* c\n> note 1\n> note 2\n\n## Two\n| x | y |\n|---|---|\n| 1 | 2 |\n---\n- loose")
    assert [x["title"] for x in s] == ["Talk", "One", "Two", ""]
    assert s[0]["cover"] and s[0]["body"] == [(0, "By me")]
    assert s[1]["body"] == [(0, "a"), (1, "b"), (0, "c")] and s[1]["notes"] == "note 1\nnote 2"
    assert s[2]["rows"] == [["x", "y"], ["1", "2"]]
    assert s[3]["body"] == [(0, "loose")]


def test_outline_plain_text_and_marks_inside():
    s = outline.parse("First\npoint one\npoint two\n\nSecond\npoint three")
    assert [(x["title"], len(x["body"])) for x in s] == [("First", 2), ("Second", 1)]
    assert outline.parse("## **Bold** [link](http://x) `code`")[0]["title"] == "Bold link code"
    assert outline.parse("") == [] == outline.parse("\n---\n\n")


def test_outline_front_matter_and_long_slides():
    s = outline.parse("---\ntitle: x\n---\n## Long\n" + "\n".join(f"- p{i}" for i in range(9)))
    assert [len(x["body"]) for x in s] == [7, 2] and s[1]["title"] == "Long (continued)"
    many = outline.parse("## L\n" + "\n".join(f"- p{i}" for i in range(50)))
    assert sum(len(x["body"]) for x in many) == 50 and all(len(x["body"]) != 1 for x in many)


def edit(**k):
    return [k]


@pytest.mark.parametrize("bad", [
    "text", [], [{"do": "save_file", "path": "/etc/passwd"}], edit(do="set_title", slide=9, text="x"), edit(do="set_title", slide=0, text="x"),
    edit(do="set_title", slide="1", text="x"), edit(do="set_title", slide=True, text="x"), edit(do="set_title", slide=1), edit(do="set_title", slide=1, text="x", file="y"),
    edit(do="add_chart", slide=1, kind="pie", labels=["a"], series=[{"name": "s", "values": [1, 2]}]), edit(do="add_chart", slide=1, kind="3d", labels=["a"], series=[]),
    edit(do="add_chart", slide=1, kind="pie", labels=["a"], series=[{"name": "s", "values": ["1"]}]),
    edit(do="apply_design", name="../../x"), edit(do="set_transition", name="Explode"), edit(do="add_outline", after=0, outline=""), edit(do="set_title", slide=1, text="x" * 5000),
    [{"do": "delete_slide", "slide": 1}, {"do": "delete_slide", "slide": 2}], [{"do": "delete_slide", "slide": 1}] * 61, [None], [{"do": ["x"]}] if False else [{"do": None}],
])
def test_bad_edits_are_refused(bad):
    assert plan.validate(bad, 2)


def test_edits_cannot_reach_files():
    """The fence: no edit has a field that could name a file or an address."""
    fields = {k for f, _, _ in plan.EDITS.values() for k in f}
    assert not fields & {"path", "file", "url", "uri", "folder", "command", "href"}


def test_new_numbers_are_flagged():
    e = {"do": "set_title", "slide": 1, "text": "Up 37% to 1,200 in 3 steps"}
    assert plan.new_numbers(e, "we sold 1200") == ["37"]
    assert plan.new_numbers({"do": "add_chart", "slide": 1, "kind": "pie", "labels": ["a"], "series": [{"name": "s", "values": [12.5]}]}, "12.5") == []


def test_points():
    assert plan._points(["a", "- b", "c\n- d"]) == [(0, "a"), (1, "b"), (0, "c"), (1, "d")]
    assert plan._points(["- a"]) == [(0, "a")]


def test_formulas_are_arithmetic_only():
    n = {"x": .5, "y": .25, "width": .2, "height": .1, "pi": math.pi}
    assert motion.number("1+height/2", n) == pytest.approx(1.05)
    assert motion.number("y-sin(pi*$)/3", {**n, "t_": .5}) == pytest.approx(.25 - 1 / 3)
    for nasty in ("__import__('os').system('x')", "x.__class__", "(lambda: 1)()", "[1]*9", "9**9**9", "x if x else y", "open('/etc/passwd')", "1/0", "", "(" * 500):
        assert motion.number(nasty, n) == 0.0


def tree(*effects):
    return {"root": {"nodeType": "TimingRoot", "children": [{"nodeType": "MainSequence", "children": list(effects)}]}}


def click(target, leaves, kind="OnClick"):
    return {"begin": "OnNext", "children": [{"begin": "0s", "children": [{"nodeType": kind, "presetClass": "Entrance", "begin": "0.25s", "children": [{**x, "targetElement": target} for x in leaves]}]}]}


def test_timeline():
    st = motion.steps(tree(click("a", [{"nodeName": "Set", "attributeName": "Visibility", "to": "visible", "dur": "0.001s"},
                                       {"nodeName": "Animate", "attributeName": "Y", "values": "1+height/2;y", "keyTimes": "0;1", "dur": "0.5s"}])))
    assert len(st) == 1 and st[0].length == pytest.approx(.75) and not st[0].by_itself
    home = QRectF(.1, .4, .2, .2)
    s = motion.state("a", home, False, [], None, 0)
    assert not s.visible
    s = motion.state("a", home, False, [], st[0], .1)
    assert not s.visible                                    # its delay isn't over
    s = motion.state("a", home, False, [], st[0], .5)
    assert s.visible and s.y == pytest.approx((1.1 + .5) / 2)
    s = motion.state("a", home, False, st, None, 0)
    assert s.visible and s.y == pytest.approx(.5)
    assert motion.steps(tree(click("a", [{"nodeName": "Set"}], "WithPrevious")))[0].by_itself
    assert motion.steps(None) == [] == motion.steps({"root": {}})


@pytest.mark.parametrize("kind,sub", [("BarWipe", "TopToBottom"), ("BarWipe", "LeftToRight"), ("BlindWipe", "Vertical"), ("BarnDoorWipe", "Horizontal"), ("IrisWipe", "Rectangle"), ("EllipseWipe", "Circle"),
                                      ("FourBoxWipe", "CornersOut"), ("PineWheelWipe", "4Blade"), ("FanWipe", "CenterTop"), ("CheckerBoardWipe", "Down"), ("CheckerBoardWipe", "Across"), ("RandomBarWipe", "Vertical"),
                                      ("Dissolve", ""), ("WaterfallWipe", "HorizontalRight")])
@pytest.mark.parametrize("forward", [True, False])
def test_masks_start_empty_and_end_full(kind, sub, forward):
    r = QRectF(0, 0, 160, 90)
    pts = [(x, y) for x in (3, 41, 80.5, 157) for y in (3, 44, 87)]
    from PySide6.QtCore import QPointF
    first, last = motion.mask(kind, sub, r, 0.0, forward), motion.mask(kind, sub, r, 1.0, forward)
    assert not any(first.contains(QPointF(*p)) for p in pts)
    assert all(last.contains(QPointF(*p)) for p in pts)


def test_contrast_is_wcag():
    assert checks.contrast("#000000", "#ffffff") == pytest.approx(21)
    assert checks.contrast("#777777", "#ffffff") == pytest.approx(4.48, abs=.01)


def test_checks():
    run = lambda size, colour: [flat.Run("words", size, colour, "Inter")]
    item = lambda i, kind, size=30, colour="#000000", **k: flat.Item(i, kind, 1, 1, 10, 3, [(0, "words")], run(size, colour), **k)
    page = flat.Slide("s", "m", [item(0, "title"), item(1, "body", 9), item(2, "text", 30, "#eeeeee"), flat.Item(3, "picture", 0, 0, 5, 5), flat.Item(4, "body", empty=True)], "", "#ffffff")
    said = " ".join(f.text for f in checks.check(flat.Content([page], 33.87, 19.05)))
    for word in ("9 points", "hard to see", "screen reader", "left over"):
        assert word in said
    good = flat.Slide("s", "m", [item(0, "title"), item(1, "body", 24)], "", "#ffffff")
    assert checks.check(flat.Content([good], 33.87, 19.05)) == []


def test_reading_a_models_answer():
    assert assistant.read('<think>{"say": "no"}</think>Sure!\n```json\n{"say": "hi", "edits": [{"do": "x"}], "open": "notes"}\n```')["say"] == "hi"
    assert assistant.read("just words") == {"say": "just words", "edits": [], "open": ""}
    assert assistant.read('{"say": "a", "edits": "all", "open": "rm -rf"}') == {"say": "a", "edits": [], "open": ""}


def test_connector_file_and_guide_agree_with_the_tools():
    shipped = json.loads((ROOT / "data/phosphor-show.tools.json").read_text())
    assert shipped == tools.connector()
    names = {t["function"]["name"] for t in tools.schema()}
    assert set(shipped["asks_user"]) <= names
    mentioned = set(re.findall(r"show_(\w+)", tools.instructions()))
    assert mentioned <= names and {"status", "read_deck", "propose"} <= mentioned
    # every example edit in the guide is one Show accepts
    examples = [json.loads(m) for m in re.findall(r'\{"do".*?\}(?=[,\n]|$)(?![^{]*\}\])', tools.instructions(), re.M)]
    assert len(examples) >= 12
    for e in examples:
        assert plan.validate([e], 9) == [], e


def test_schema_is_json_and_every_edit_is_in_it():
    kinds = {k["properties"]["do"]["const"] for k in plan.schema()["items"]["anyOf"]}
    assert kinds == set(plan.EDITS)
    json.dumps(tools.schema())
    assert set(assistant.schema()["properties"]["open"]["enum"]) == {"", *PLACES}


def test_one_series_per_bar_is_straightened_out():
    e = [{"do": "add_chart_slide", "after": 1, "title": "T", "kind": "bar", "labels": ["a", "b"], "series": [{"name": "a", "values": [1]}, {"name": "b", "values": [2]}]}]
    assert plan.tidy(e)[0]["series"] == [{"name": "T", "values": [1, 2]}] and plan.validate(e, 1) == []
    assert plan.tidy([{"do": "add_chart"}, 5]) and plan.tidy(None) is None


def test_where_questions_are_looked_up():
    from phosphor_show.places import fitting
    for ask, place in (("How do I make things fly in when I click?", "animations"), ("Where do I change the slide size?", "slide_size"), ("how can I print handouts", "print"),
                       ("How do I add page numbers?", "footer")):
        assert place in fitting(ask), (ask, fitting(ask))
    assert fitting("Add a slide about bread") == [] and fitting("Delete slide 3") == []


def test_the_guide_fits_the_suite():
    text = tools.guide()
    assert text.startswith("# Phosphor Show\n") and "## For a local AI\n" in text
    for part in text.split("\n### ")[1:]:
        question = part.split("\n")[0]
        assert "Phosphor Show" in question and question.endswith("?") and part.split("\n", 1)[1].strip()
    assert tools.connector()["guide"] == "/usr/share/phosphor/guides/phosphor-show.md"
    assert json.loads((ROOT / "data/phosphor-show.tools.json").read_text()) == tools.connector()


def test_versions_and_names_agree():
    from phosphor_show import __version__ as v
    app = "io.github.the_cate_tech.PhosphorShow"
    assert f'version = "{v}"' in (ROOT / "pyproject.toml").read_text()
    assert re.search(rf"^Version:\s+{re.escape(v)}$", (ROOT / "packaging/rpm/phosphor-show.spec").read_text(), re.M)
    meta = (ROOT / f"data/{app}.metainfo.xml").read_text()
    assert f'<release version="{v}"' in meta and f"## {v} — " in (ROOT / "CHANGELOG.md").read_text()
    assert f"Icon={app}" in (ROOT / f"data/{app}.desktop").read_text() and (ROOT / f"data/icons/hicolor/256x256/apps/{app}.png").is_file()


def test_local_ai_can_offer_every_tool():
    """Its rule (docs/APPS.md there): plain values or lists of plain values, or the tool is left out."""
    simple = {"string", "integer", "number", "boolean"}
    for t in tools.schema():
        for name, spec in t["function"]["parameters"]["properties"].items():
            assert (spec["items"]["type"] if spec["type"] == "array" else spec["type"]) in simple, (t["function"]["name"], name)
            assert len(spec.get("enum", [])) <= 32


@pytest.mark.parametrize("tool,args,kinds", [
    ("propose_slides", {"after": 1, "outline": "## A\n- b"}, ["add_outline"]),
    ("propose_text", {"slide": 2, "title": "T", "points": ["a", "- b"], "notes": "n"}, ["set_title", "set_points", "set_notes"]),
    ("propose_chart", {"after": 1, "title": "T", "kind": "bar", "labels": ["a", "b"], "values": [1, 2]}, ["add_chart_slide"]),
    ("propose_order", {"action": "delete", "slide": 2}, ["delete_slide"]),
    ("propose_order", {"action": "copy", "slide": 2}, ["duplicate_slide"]),
    ("propose_order", {"action": "move", "slide": 2, "to": 1}, ["move_slide"]),
    ("propose_order", {"action": "bring_back", "slide": 2}, ["hide_slide"]),
    ("propose_look", {"design": "Ember", "transition": "Fade"}, ["apply_design", "set_transition"]),
    ("propose", {"edits": ['{"do": "delete_slide", "slide": 1}', '[{"do": "set_title", "slide": 2, "text": "x"}]']}, ["delete_slide", "set_title"]),
])
def test_flat_tools_become_edits(tool, args, kinds):
    edits = tools.edits_from(tool, args)
    assert [e["do"] for e in edits] == kinds and plan.validate(edits, 3) == []


@pytest.mark.parametrize("tool,args", [("propose_text", {"slide": 1}), ("propose_look", {}), ("propose_order", {"action": "move", "slide": 1}), ("propose_order", {"action": "burn", "slide": 1}),
                                       ("propose", {"edits": ["not json"]}), ("rm", {})])
def test_flat_tools_say_what_is_missing(tool, args):
    with pytest.raises(ValueError):
        tools.edits_from(tool, args)
