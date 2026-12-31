# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The deck operations, on the real engine."""

import zipfile

import pytest

from phosphor_show import flat, outline, plan, tools
from phosphor_show.deck import Deck, designs
from phosphor_show.engine import lok


@pytest.fixture
def deck():
    d = Deck.new("Plain")
    d.add_outline(outline.parse("# Talk\nBy me\n\n## One\n- a\n  - b\n- c\n> note\n\n## Two\n- x"))
    d.finish()
    yield d
    d.finish()
    d.doc.close()


def titles(d):
    return [s.title for s in d.read().slides]


def test_outline_becomes_slides_and_back(deck):
    c = deck.read()
    assert [s.master for s in c.slides] == ["Plain Cover", "Plain", "Plain"]
    assert c.slides[1].items[1].lines == [(0, "a"), (1, "b"), (0, "c")] and c.slides[1].notes == "note"
    again = outline.parse(outline.write(c))
    assert [s["title"] for s in again] == ["Talk", "One", "Two"] and again[1]["body"] == [(0, "a"), (1, "b"), (0, "c")]


def test_move_duplicate_delete_hide(deck):
    deck.move(0, 2)
    assert titles(deck) == ["One", "Two", "Talk"]
    deck.move(2, 0)
    assert titles(deck) == ["Talk", "One", "Two"]
    deck.move(2, 1)
    assert titles(deck) == ["Talk", "Two", "One"]
    deck.duplicate(1)
    assert titles(deck) == ["Talk", "Two", "Two", "One"]
    deck.hide(1)
    assert [deck.hidden(i) for i in range(4)] == [False, True, False, False]
    deck.hide(1, False)
    assert not deck.hidden(1)
    for _ in range(9):
        deck.delete(0)
    assert deck.count() == 1


def test_notes_replace_clear_and_keep_lines(deck):
    assert deck.set_notes(1, "line 1\nline 2 ünï")
    assert deck.read().slides[1].notes == "line 1\nline 2 ünï"
    assert deck.set_notes(1, "")
    assert deck.read().slides[1].notes == ""


@pytest.mark.parametrize("name", designs())
def test_every_design_applies_and_is_readable(deck, name):
    from phosphor_show import checks
    deck.add_table(2, [["h1", "h2"], ["1", "2"]])
    deck.apply_design(name)
    c = deck.read()
    assert [s.master for s in c.slides] == [f"{name} Cover", name, name] and titles(deck) == ["Talk", "One", "Two"]
    assert not [f for f in checks.check(c) if f.level == "problem"]


def test_a_chart_is_a_real_chart_in_every_format(deck, tmp_path):
    rows = [["", "S1", "S2"], ["A", 1, 2.5], ["B", 3, 4]]
    deck.add_chart(2, {"kind": "column", "title": "Costs", "rows": rows})
    for ext in ("odp", "pptx"):
        out = tmp_path / f"c.{ext}"
        assert deck.doc.save_as(out, ext)
        d = lok.Document(out, helper=True)
        c = flat.read(d, charts=True)
        d.close()
        deck.doc.activate()
        spec = next(iter(c.charts.values()))
        assert spec["kind"] == "column" and spec["title"] == "Costs" and [[str(v) for v in r[1:]] for r in spec["rows"][1:]] == [["1", "2.5"], ["3", "4"]]
    assert any(n.startswith("ppt/charts/") for n in zipfile.ZipFile(tmp_path / "c.pptx").namelist())


@pytest.mark.parametrize("kind", ["bar", "line", "area", "pie", "donut", "scatter"])
def test_chart_kinds(deck, kind):
    deck.add_chart(2, {"kind": kind, "title": "", "rows": [["", "S"], [1, 1], [2, 3]]})
    assert [c["kind"] for c in deck.read(charts=True).charts.values()] == [kind]


def test_a_plan_counts_slides_as_they_were(deck):
    edits = [{"do": "delete_slide", "slide": 1}, {"do": "set_title", "slide": 3, "text": "Second"}, {"do": "add_slide", "after": 2, "title": "New", "points": ["p"]},
             {"do": "add_slide", "after": 2, "title": "Newer"}, {"do": "set_transition", "slides": [2], "name": "Push"}]
    assert plan.validate(edits, 3) == []
    plan.apply(deck, edits)
    assert titles(deck) == ["One", "New", "Newer", "Second"]
    assert deck.doc.presentation()["slides"][0].get("transitionType") == "PushWipe"


def test_undo_takes_a_plan_back(deck):
    before = titles(deck)
    depth = deck.undo_depth()
    plan.apply(deck, [{"do": "set_title", "slide": 2, "text": "Changed"}, {"do": "delete_slide", "slide": 3}])
    for _ in range(deck.undo_depth() - depth):
        deck.doc.do(".uno:Undo")
        deck.doc.settle()
    assert titles(deck) == before


def test_opening_leaves_nothing_beside_the_file_and_ignores_locks(tmp_path):
    d = Deck.new("Plain")
    f = tmp_path / "a.odp"
    assert d.doc.save_as(f, "odp")
    d.doc.close()
    (tmp_path / ".~lock.a.odp#").write_text(",someone,elsewhere,01.01.2026 00:00,file:///x;")
    f.chmod(0o444)
    d = Deck(lok.Document(f))
    d.add_slide(0)
    assert d.count() == 2                       # still editable
    assert sorted(p.name for p in tmp_path.iterdir()) == [".~lock.a.odp#", "a.odp"]
    d.finish()
    d.doc.close()


def test_the_model_sees_text_notes_and_numbers(deck):
    deck.add_chart(2, {"kind": "pie", "title": "P", "rows": [["", "S"], ["q", 41], ["r", 2]]})
    said = tools.deck_text(deck.read(charts=True))
    for word in ("=== Slide 2: One", "  - b", "Speaker notes: note", "41"):
        assert word in said


def test_jumping_about_right_after_an_edit(deck):
    """After its slide editing commands the engine used to crash on the next jump (D17)."""
    for turn in range(12):
        deck.set_text(turn % 3, 0, f"T{turn}")
        deck.go((turn + 1) % 3)
        assert not deck._tender
    assert titles(deck) == ["T9", "T10", "T11"]
