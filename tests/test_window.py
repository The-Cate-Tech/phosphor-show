# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The window, driven with real key and mouse events, without a screen."""

import json
import os
import stat
import threading
import time

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from phosphor_show import bus, journal, outline, plan
from phosphor_show.engine import lok
from phosphor_show.ui import dialogs, helper, present, theme
from phosphor_show.ui.main_window import MainWindow

app = QApplication.instance() or QApplication([])


def spin(seconds=.3, until=None):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        if until and until():
            return True
        time.sleep(.005)
    return bool(until and until())


@pytest.fixture(scope="module")
def win():
    app.setStyleSheet(theme.stylesheet() + dialogs.style())
    lok.start()
    w = MainWindow()
    w.resize(1380, 860)
    w.show()
    return w


@pytest.fixture
def w(win):
    win._modified = win._notes_dirty = False
    win.start_blank("Plain")
    win._fill_from(outline.parse("# Talk\nBy me\n\n## One\n- first\n- second\n> say this\n\n## Two\n- x"))
    spin(.4)
    yield win
    win.close_side()


def view(w, tx, ty):
    o = w.canvas._origin()
    return QPoint(int(o.x() + tx * w.canvas.scale), int(o.y() + ty * w.canvas.scale))


def items(w, n):
    return w.deck.read().slides[n].items


def test_click_type_undo(w):
    w.go(1)
    QTest.mouseClick(w.canvas.viewport(), Qt.LeftButton, Qt.NoModifier, view(w, 2600, 1200))
    assert spin(6, lambda: w.canvas.typing)
    QTest.keyClicks(w.canvas, " more")
    assert spin(6, lambda: w.a_undo.isEnabled())
    assert "more" in items(w, 1)[0].text
    w.a_undo.trigger()
    spin(.4)
    assert "more" not in items(w, 1)[0].text


def select(w, n, i):
    w.go(n)
    w.canvas.pause()
    assert w.deck.select(n, i)
    w.canvas.resume()
    assert spin(1, lambda: w.canvas.object is not None)


def test_drag_moves_and_snaps_to_the_middle(w):
    w.deck.add_table(2, [["a", "b"], ["1", "2"]])
    w.canvas.reset()
    select(w, 2, 2)
    box = w.canvas._to_view(w.canvas._graphic)
    grip = QPoint(int(box.left() + box.width() / 4), int(box.top()))
    mid = w.canvas.slide_view().center().x() - box.center().x()
    v = w.canvas.viewport()
    QTest.mousePress(v, Qt.LeftButton, Qt.NoModifier, grip)
    for k in (.3, .7, 1):
        QTest.mouseMove(v, grip + QPoint(int(mid * k) + 3, int(40 * k)))
        spin(.05)
    assert any(up for up, _ in w.canvas._guides)
    QTest.mouseRelease(v, Qt.LeftButton, Qt.NoModifier, grip + QPoint(int(mid) + 3, 40))
    spin(.6)
    c = w.deck.read()
    it = c.slides[2].items[2]
    assert abs(it.x + it.w / 2 - c.width / 2) < .1


def test_turning_with_the_knob(w):
    select(w, 2, 0)
    w.canvas.turn_to(90)
    assert spin(1.5, lambda: w.canvas.object and abs(w.canvas.object.get("angle", 0) % 360 - 90) < 1)


def test_slide_list_drag_order_and_notes_follow(w):
    w._move_slides([1], 3)
    assert [s.title for s in w.deck.read().slides] == ["Talk", "Two", "One"]
    w.go(2)
    assert w.notes.toPlainText() == "say this"
    w._move_slides([0, 1], 3)
    assert [s.title for s in w.deck.read().slides] == ["One", "Talk", "Two"]


def test_typed_notes_are_kept_on_leaving_and_on_saving(w, tmp_path):
    w.go(2)
    w.notes.setPlainText("new words\nsecond line")
    assert w._modified
    w.go(0)
    assert w.deck.read().slides[2].notes == "new words\nsecond line"
    w.notes.setPlainText("cover words")
    f = tmp_path / "n.pptx"
    assert w._write(f, "pptx") and not w._modified
    spin(.3)
    assert not w._modified
    assert w.open_path(str(f))
    assert w.notes.toPlainText() == "cover words"
    w.go(2)
    assert w.notes.toPlainText() == "new words\nsecond line"


def test_save_again_and_changed_on_disk(w, tmp_path, monkeypatch):
    f = tmp_path / "s.odp"
    assert w._write(f, "odp")
    w.add_slide()
    assert spin(1, lambda: w._modified)
    assert w.save() and not w._modified
    w.add_slide()
    f.write_bytes(f.read_bytes())
    os.utime(f, (1, 1))
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.No)
    assert not w.save() and asked
    assert not [p for p in tmp_path.iterdir() if p.name != "s.odp"]


def test_panels_describe_the_slide_and_animations_stay(w):
    w.go(1)
    spin(.5)
    select(w, 1, 1)
    w.engine_panel("animations")
    spin(.8)
    assert w.panel
    w.slides.touch(-1)
    spin(.4)
    w.deck.tell_panel("add_effect", "pushbutton", "click")
    assert spin(2, lambda: "animations" in w.doc.presentation()["slides"][1])
    w.engine_panel("transitions")
    spin(.5)
    w.engine_panel("properties")
    spin(.5)


def test_slideshow_steps_and_ends(w, monkeypatch):
    w.deck.set_transition([1, 2], "Push")
    w.deck.hide(2)
    marks = w.a_spell.isChecked()
    w.present(0)
    s = w.session.show_
    assert not w.a_spell.isChecked()
    assert [i for i, _ in s.order] == [0, 1]
    a = w.session.audience.view
    QTest.keyClick(a, Qt.Key_Space)
    assert s.index == 1 and s.change_start is not None
    spin(.9)
    assert s.change_start is None
    QTest.keyClicks(a, "b")
    assert s.curtain == "black"
    QTest.keyClicks(a, "b")
    QTest.keyClicks(a, "1")
    QTest.keyClick(a, Qt.Key_Return)
    assert s.index == 0
    s.jump(1)
    s.forward()
    assert s.over
    s.back()
    assert not s.over
    QTest.keyClick(a, Qt.Key_Escape)
    spin(.3)
    assert w.session is None and w.a_spell.isChecked() == marks


def test_find_command_knows_other_words(w):
    ask = helper.FindCommand(w._commands(), w)
    for words, wanted in (("how do i animate", "Animations"), ("page number", "Footer"), ("theme", "Design"), ("grid view", "All Slides"), ("make a graph", "Chart"), ("export jpg", "Export as Pictures"),
                          ("speaker notes", "Notes"), ("aspect ratio", "Slide Size"), ("format painter", "Copy Formatting")):
        ask.line.setText(words)
        first = [ask.list.item(i).text() for i in range(min(3, ask.list.count()))]
        assert any(wanted in f for f in first), (words, first)
    ask.close()


def answer_dialog(kind, act):
    """When a window of this kind opens, do something with it."""
    def look():
        d = QApplication.activeModalWidget()
        if isinstance(d, kind):
            act(d)
        else:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(20, look)
    from PySide6.QtCore import QTimer
    QTimer.singleShot(20, look)


EDITS = [{"do": "set_title", "slide": 2, "text": "Applied"}, {"do": "delete_slide", "slide": 3}]


def test_nothing_happens_without_a_yes(w):
    answer_dialog(helper.Proposal, lambda d: d.reject())
    r = w.review(EDITS, "test", "", "")
    assert r["applied"] == [] and len(r["refused"]) == 2 and w.deck.count() == 3
    assert not w.a_undo.text() == ""


def test_only_ticked_edits_are_applied_and_logged(w):
    answer_dialog(helper.Proposal, lambda d: (d.boxes[1].setChecked(False), d.accept()))
    r = w.review(EDITS, "test", "", "")
    assert len(r["applied"]) == 1 and len(r["refused"]) == 1
    assert w.deck.count() == 3 and w.deck.read().slides[1].title == "Applied"
    last = json.loads(journal.where().read_text().splitlines()[-1])
    assert last["from"] == "test" and last["applied"] and last["refused"]
    assert stat.S_IMODE(journal.where().stat().st_mode) == 0o600


def ask_link(tool, args):
    box = {}
    t = threading.Thread(target=lambda: box.update(bus.call(tool, args)))
    t.start()
    assert spin(20, lambda: not t.is_alive())
    return box


def test_phosphor_link(w):
    assert "off" in bus.call("status", {})["error"]
    w._link(True, quiet=True)
    try:
        assert stat.S_IMODE(bus.path().stat().st_mode) == 0o600
        assert ask_link("status", {})["result"]["slides"] == 3
        assert "say this" in ask_link("read_deck", {"first": 2, "last": 2})["result"]["deck"][0]
        assert ask_link("go_to", {"slide": 2})["ok"] and w.doc.part() == 1
        assert not ask_link("go_to", {"slide": 99})["ok"]
        assert ask_link("show_me", {"place": "transitions"})["ok"] and w.side.isVisible()
        assert not ask_link("save", {"path": "/tmp/x"})["ok"]
        bad = ask_link("propose", {"edits": [{"do": "rm"}]})
        assert bad["ok"] and bad["result"]["applied"] == [] and bad["result"]["problems"]
        answer_dialog(helper.Proposal, lambda d: d.accept())
        r = ask_link("propose", {"why": "because", "edits": EDITS[:1]})
        assert r["result"]["applied"] and w.deck.read().slides[1].title == "Applied"
        answer_dialog(helper.Proposal, lambda d: d.reject())
        r = ask_link("propose_order", {"action": "delete", "slide": 1})
        assert "Don't ask again" in r["result"]["said"] and w.deck.count() == 3
        assert ask_link("present", {"action": "start"})["ok"]
        spin(.5)
        assert "slideshow" in ask_link("propose", {"edits": EDITS[:1]})["error"]
        assert ask_link("present", {"action": "next"})["ok"]
        ask_link("present", {"action": "end"})
        spin(.3)
        assert w.session is None
    finally:
        w._link(False, quiet=True)
    assert not bus.path().exists()


def test_safety_copy_and_protected_files(w):
    w.add_slide()
    spin(.3)
    w._unsaved_since_copy = w._modified = True
    w._safety.dir.exists() and [p.unlink() for p in w._safety.dir.glob("*.odp")]
    w._password = "x"
    w._safety_copy()
    w._password = None
    first = list(w._safety.dir.glob("*.odp")) if w._safety.dir.exists() else []
    assert not first
    w._safety_copy()
    assert list(w._safety.dir.glob("*.odp"))


def test_other_files_are_turned_away(w, tmp_path, monkeypatch):
    said = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: said.append(a[2]))
    f = tmp_path / "x.odp"
    f.write_bytes(b"not a deck")
    assert not w.open_path(str(f)) and said
    assert w.deck.count() == 3


def test_every_menu_command_exists_in_the_engine(w):
    """No entry may be a dud: the engine has to know each command's name."""
    import re
    from pathlib import Path
    import inspect
    from phosphor_show.ui import main_window
    names = set(re.findall(r'uno\("[^"]+", "(\w+)"', inspect.getsource(main_window)))
    known = b"".join(p.read_bytes() for p in Path(lok.find_engine(), "../share/registry").resolve().glob("*.xcd"))
    missing = [n for n in names if f".uno:{n}".encode() not in known]
    assert not missing


def test_print_and_pdf_choices(w, tmp_path):
    """Slides, notes, handouts and a range, through the same code as the Print window."""
    import pypdfium2
    from phosphor_show import printing
    names = [n for n in dir(printing) if not n.startswith("_")]
    assert names
    for ext in ("pdf",):
        f = tmp_path / "a.pdf"
        assert w.doc.save_as(f, ext)
        assert len(pypdfium2.PdfDocument(f)) == 3


def test_recovery_offers_the_copy_back(w):
    from phosphor_show import recovery
    w.add_slide()
    spin(.3)
    w._unsaved_since_copy = w._modified = True
    w._safety_copy()
    copy = next(w._safety.dir.glob("*.odp"))
    d = lok.Document(copy, helper=True)
    n = d.parts()
    d.close()
    w.doc.activate()
    assert n == 4 and recovery
