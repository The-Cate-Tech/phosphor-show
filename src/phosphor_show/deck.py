# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""What can be done to a deck, one plain call each. The window, the outline import, a local model's
approved proposals and Phosphor's tool calls all go through here, so they can't differ.

Slides are counted from 0 here, and from 1 everywhere a person or a model sees them.
"""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

from . import flat, objects
from .engine import lok

DESIGN_DIR = Path(__file__).resolve().parent / "designs"

# name: (shown, the engine's layout, masters a PowerPoint-made deck may keep for it)
LAYOUTS = {
    "cover": ("Title slide", "AUTOLAYOUT_TITLE", ("Title Slide",)),
    "content": ("Title and text", "AUTOLAYOUT_TITLE_CONTENT", ("Title and Content",)),
    "two": ("Two columns", "AUTOLAYOUT_TITLE_2CONTENT", ("Two Content",)),
    "title": ("Title only", "AUTOLAYOUT_TITLE_ONLY", ("Title Only",)),
    "statement": ("One big statement", "AUTOLAYOUT_ONLY_TEXT", ("Section Header",)),
    "over": ("Text above text", "AUTOLAYOUT_TITLE_CONTENT_OVER_CONTENT", ()),
    "side": ("Text beside two boxes", "AUTOLAYOUT_TITLE_CONTENT_2CONTENT", ()),
    "four": ("Four boxes", "AUTOLAYOUT_TITLE_4CONTENT", ()),
    "six": ("Six boxes", "AUTOLAYOUT_TITLE_6CONTENT", ()),
    "blank": ("Blank", "AUTOLAYOUT_NONE", ("Blank",)),
}
TRANSITIONS = ("None", "Wipe", "Wheel", "Uncover", "Bars", "Checkers", "Shape", "Box", "Wedge", "Venetian", "Fade", "Cut", "Cover", "Dissolve", "Comb", "Push", "Split", "Diagonal")
SIZES = {"Widescreen (16:9)": (33867, 19050), "Widescreen (16:10)": (30480, 19050), "Standard (4:3)": (25400, 19050),
         "A4": (29700, 21000), "Letter": (27940, 21590), "Portrait (9:16)": (19050, 33867), "Square": (19050, 19050)}
_PANELS = {"properties": ".uno:SidebarDeck.PropertyDeck", "transitions": ".uno:SlideChangeWindow", "animations": ".uno:CustomAnimation"}
NOTES_OBJECT = 16


LOOKS = {"Phosphor Night": "dark, green on near-black, a terminal", "Phosphor Paper": "light, calm green accents", "Plain": "white, black text, nothing else",
         "Slate": "dark blue-grey, business", "Chalk": "blackboard, school", "Harvest": "light and warm, cream and orange", "Ember": "dark and warm, red and orange",
         "Lagoon": "light and fresh, blue and teal"}


def designs() -> list[str]:
    names = [p.stem for p in DESIGN_DIR.glob("*.fodp")]
    first = ["Phosphor Night", "Phosphor Paper", "Plain"]
    return [f for f in first if f in names] + sorted(set(names) - set(first))


def _find(node, control: str):
    """The newest description of one control inside a panel message."""
    if isinstance(node, dict):
        if node.get("id") == control and "type" in node:
            return node
        for child in node.get("children", []):
            found = _find(child, control)
            if found:
                return found
    return None


class Deck:
    def __init__(self, doc: lok.Document):
        self.doc = doc
        self.panel: str | None = None
        self.panel_open = False
        self._masters: list[str] = []       # as the panel lists them

    @classmethod
    def new(cls, design: str = "Phosphor Night") -> "Deck":
        path = DESIGN_DIR / f"{design}.fodp"
        deck = cls(lok.Document(path if path.exists() else DESIGN_DIR / "Plain.fodp"))
        deck.doc.untitled = True
        deck.delete(1)
        deck.go(0)
        return deck

    # ---- looking --------------------------------------------------------------------

    def count(self) -> int:
        return self.doc.parts()

    def ids(self) -> list[int]:
        """A number per slide that stays with it when it moves."""
        return [self.doc.part_info(i).get("hash", -1) for i in range(self.count())]

    def read(self, charts: bool = False) -> flat.Content:
        return flat.read(self.doc, charts)

    def undo_depth(self) -> int:
        try:
            return len(json.loads(self.doc.values(".uno:Undo")).get("actions", []))
        except ValueError:
            return 0

    # ---- keeping the engine whole ---------------------------------------------------

    _tender = False

    def _transform(self, *commands: dict) -> None:
        if self._tender and commands[0].get("JumpToSlide") != self.doc.part():
            self.finish()
        self.doc.transform(*commands)
        self._tender = True

    def finish(self) -> None:
        """Call this when an edit is done, before the person carries on.

        After its slide editing commands, LibreOffice 26.2 is left half without its window. The next
        paste from outside the deck would crash it, and so, now and then, would going to another
        slide. The notes view and back builds that window again (DECISIONS D17). go() and
        _transform() see to it by themselves; everything else calls this first."""
        if self._tender:
            back, self._tender = self.doc.part(), False
            self._view(".uno:NotesMode", True)
            self._leave_notes(back)

    def _view(self, command: str, notes: bool) -> None:
        """The engine changes views in several steps after the command itself is done."""
        self.doc.do(command)
        until = time.monotonic() + 3
        while time.monotonic() < until:
            self.doc.settle()
            if bool(self.doc.part_info(0).get("mode")) == notes:
                break
        # Views are rebuilt pane by pane, each step asking for the next through the engine's own
        # queue. Every settle() lets at least one step pass; the last pane is the slide list, and
        # deleting a slide before it exists crashes the engine (DECISIONS D17).
        for _ in range(16):
            self.doc.settle()

    def _leave_notes(self, n: int) -> None:
        doc = self.doc
        self._view(".uno:NormalMultiPaneGUI", False)
        self.go(n)
        self._tender = False
        # What happened on the notes page means nothing to the slide view.
        keep = (lok.STATE_CHANGED, lok.JSDIALOG)
        doc._held = [e for e in doc._held + doc._drain() if e[0] in keep] + [(lok.INVALIDATE_TILES, "EMPTY"), (lok.GRAPHIC_SELECTION, "EMPTY"), (lok.CURSOR_VISIBLE, "false")]

    def _slides_change(self, run) -> list[int]:
        """Run something that adds or removes slides and wait until it has happened. The engine
        reports a command as done even when it had to drop it, so what counts is the slides."""
        before = self.ids()
        for _ in range(3):
            run()
            until = time.monotonic() + 1.5
            while time.monotonic() < until:
                self.doc.settle()
                now = self.ids()
                if now != before:
                    return [i for i, h in enumerate(now) if h not in before]
                time.sleep(.005)
        raise RuntimeError("The engine did not change the slides.")

    # ---- slides ---------------------------------------------------------------------

    def go(self, n: int) -> None:
        n = max(0, min(self.count() - 1, n))
        if self._tender and n != self.doc.part():
            self.finish()
        self.doc.set_part(n)

    @staticmethod
    def _master_for(layout: str, now: str, names: list[str]) -> str | None:
        """A design here has two masters; a deck from PowerPoint often has one per layout."""
        base = now.removesuffix(" Cover")
        if f"{base} Cover" in names:
            return f"{base} Cover" if layout == "cover" else base if base in names else None
        return next((m for m in LAYOUTS[layout][2] if m in names), now if now in names else None)

    def add_slide(self, after: int, layout: str = "content", master: str | None = None) -> int:
        """Returns the new slide's number."""
        if master is None:
            content = self.read()
            master = self._master_for(layout, content.slides[after].master, content.masters)
        if not master:
            self.finish()

        def run():
            self.go(after)
            if master:
                self._transform({"JumpToSlide": after}, {"InsertMasterSlideByName": master})
            else:
                self.doc.do(".uno:InsertPage")
        new = self._slides_change(run)[0]
        self.go(new)
        self.set_layout(new, layout)
        return new

    def set_layout(self, n: int, layout: str) -> None:
        self.go(n)
        self._transform({"JumpToSlide": n}, {"ChangeLayoutByName": LAYOUTS[layout][1]})
        self.doc.settle()
        self.go(n)

    def duplicate(self, n: int) -> int:
        self.finish()
        new = self._slides_change(lambda: (self.go(n), self.doc.do(".uno:DuplicatePage")))[0]
        self.go(new)
        return new

    def delete(self, n: int) -> None:
        if self.count() < 2:
            return
        self.finish()
        self._slides_change(lambda: (self.go(n), self.doc.do(".uno:DeletePage")))
        self.go(min(n, self.count() - 1))

    def move(self, n: int, to: int) -> None:
        """Slide n ends up as slide number `to`."""
        if n == to:
            return
        self.finish()
        self.go(n)
        for i in range(self.count()):
            self.doc.select_part(i, int(i == n))
        self.doc.move_selected(to if to > n else to - 1)      # -1: before the first
        self.doc.settle()
        self.go(to)

    def rename(self, n: int, name: str) -> None:
        self._transform({"JumpToSlide": n}, {"RenameSlide": name})
        self.doc.settle()
        self.go(n)

    def hidden(self, n: int) -> bool:
        return not self.doc.part_info(n).get("visible", 1)

    def hide(self, n: int, hidden: bool = True) -> None:
        self.finish()
        self.go(n)
        self.doc.do(".uno:HideSlide" if hidden else ".uno:ShowSlide")
        self.doc.settle()

    def set_size(self, w: int, h: int) -> None:
        self.finish()
        values = {"AttributePageSize.Width": w, "AttributePageSize.Height": h}
        self.doc.do(".uno:AttributePageSize", json.dumps({k: {"type": "long", "value": str(v)} for k, v in values.items()}))
        self.doc.settle()

    # ---- text -----------------------------------------------------------------------

    def set_text(self, n: int, item: int, lines: list[tuple[int, str]] | str) -> None:
        """Replace a text object's words and keep its look. lines: (level, text)."""
        if isinstance(lines, str):
            lines = [(0, t) for t in lines.split("\n")]
        if any(level for level, _ in lines):
            wanted = [text for _, text in lines]
            for _ in range(3):
                self._type_levels(n, item, lines)
                if [text for _, text in self.read().slides[n].items[item].lines] == wanted:
                    return None
            raise RuntimeError("The text did not arrive on the slide.")
        edit: list[dict] = [{"SelectText": []}, {"InsertText": "\n".join(t for _, t in lines)}]
        self._transform({"JumpToSlide": n}, {f"EditTextObject.{item}": edit})
        self.doc.settle()
        self.go(n)

    def _into_text(self) -> bool:
        """F2 puts the text cursor into the selected box. Wait for it: a Delete that comes too early
        would take the box itself."""
        for _ in range(3):
            self.doc.key(0, 769)
            if self.doc.wait_for(lambda kind, said: kind == lok.CURSOR_VISIBLE and said.strip() == "true" or None, 1):
                self.doc.settle()
                return True
        return False

    def _type_levels(self, n: int, item: int, lines: list[tuple[int, str]]) -> None:
        """Bullets below bullets, the way a person makes them: Enter, Tab, Shift+Tab."""
        doc = self.doc
        if not self.select(n, item):
            raise RuntimeError("The text box was not found on the slide.")
        if not self._into_text():
            return
        doc.do(".uno:SelectAll")
        doc.settle()
        now = 0
        for i, (level, text) in enumerate(lines):
            if i:
                doc.settle()
                doc.paste("\n")                # not the Enter key: that would also set off autocorrect
                doc.settle()
            level = min(level, now + 1) if i else 0
            while now != level:
                doc.key(9, 1282 | (0 if level > now else 4096))
                now += 1 if level > now else -1
            doc.settle()                    # keys and pasted text travel separately: keep them in order
            if text:
                doc.paste(text)
        doc.settle()
        doc.key(0, 1281)
        doc.key(0, 1281)
        doc.settle()

    def set_notes(self, n: int, text: str) -> bool:
        """Write a slide's speaker notes, and look whether they are really there."""
        return any(self._write_notes(n, text) and self.read().slides[n].notes.strip() == text.strip() for _ in range(3))

    def _write_notes(self, n: int, text: str) -> bool:
        """Notes live on a page of their own behind each slide; go there, write, come back."""
        doc = self.doc
        self.go(n)
        self._view(".uno:NotesMode", True)
        self.go(n)
        ok = False
        for _ in range(12):
            if f'"type":{NOTES_OBJECT},' in self._tab():
                ok = True
                break
        if ok:
            if not self._into_text():
                self._leave_notes(n)
                return False
            doc.do(".uno:SelectAll")
            doc.settle()
            if text:
                doc.paste(text)
            else:
                doc.key(0, 1286)
            doc.settle()
            doc.key(0, 1281)
            doc.key(0, 1281)
        self._leave_notes(n)
        return ok

    # ---- the engine's side panel ----------------------------------------------------

    def _panel_control(self, control: str, seconds: float = 0.0):
        """The newest state of a control among the messages not yet handed to the window."""
        self.doc._held += self.doc._drain()
        for kind, payload in reversed(self.doc._held):
            if kind == lok.JSDIALOG and control in payload:
                node = self._in_message(payload, control)
                if node:
                    self._seen[control] = node
                    return node
        return self._seen.get(control)

    _seen: dict = {}

    @staticmethod
    def _in_message(payload: str, control: str):
        try:
            m = json.loads(payload)
        except ValueError:
            return None
        return _find(m.get("control"), control) or _find(m, control)

    def note_panel(self, message: dict) -> None:
        """The window passes every panel message by here, so the newest state is known."""
        for control in ("masterslide", "transitions_icons"):
            node = _find(message.get("control"), control) or _find(message, control)
            if node:
                self._seen = {**self._seen, control: node}
                if control == "masterslide" and node.get("entries"):
                    self._masters = [str(e) for e in node["entries"]]

    def open_panel(self, which: str) -> None:
        if self._tender and (not self.panel_open or self.panel != which):
            self.finish()
        if not self.panel_open:
            self.doc.do(".uno:SidebarShow")
            self.panel_open, self.panel = True, "properties"
            self._wait_panel("masterslide")
        if self.panel != which:
            self.doc.do(_PANELS[which])
            self.panel = which
            self._wait_panel({"transitions": "transitions_icons", "animations": "add_effect"}.get(which, "masterslide"))
        self.doc.settle()

    def _wait_panel(self, control: str) -> None:
        def seen(kind, payload):
            if kind != lok.JSDIALOG or f'"{control}"' not in payload:
                return None
            node = self._in_message(payload, control)
            if not node or (control in ("masterslide", "transitions_icons") and not node.get("entries")):
                return None
            self._seen = {**self._seen, control: node}
            if control == "masterslide":
                self._masters = [str(e) for e in node["entries"]]
            return True
        self.doc.wait_for(seen, 1.5)

    def point_panel(self, item: int = -1) -> None:
        """Make the panel look at the slide being edited.

        Painting another slide (for the list, or the slideshow) leaves the engine's panels pointing
        at that one, and an animation added then is lost without a word (DECISIONS D18). Going to
        another slide and back sets them right; `item` is selected again afterwards."""
        n = self.doc.part()
        if self.count() > 1:
            self.doc.set_part(n + 1 if n + 1 < self.count() else n - 1)
        self.doc.set_part(n)
        self.doc.settle()
        if item >= 0:
            self.select(n, item)

    def tell_panel(self, control: str, kind: str, command: str, data="") -> None:
        self.doc.dialog("0", {"id": control, "type": kind, "cmd": command, "data": data})

    def set_transition(self, slides: list[int], name: str) -> None:
        names = [t.lower() for t in TRANSITIONS]
        back = self.doc.part()
        self.open_panel("transitions")
        for n in slides:
            self.go(n)
            self.doc.settle()
            self.tell_panel("transitions_icons", "iconview", "activate", names.index(name.lower()))
            self.doc.settle()
            if names.index(name.lower()):       # the engine's own 2 seconds feel slow in a talk
                self.tell_panel("transition_duration", "spinfield", "change", "0.7")
                self.doc.settle()
        self.go(back)

    def set_master(self, n: int, name: str) -> None:
        self.open_panel("properties")
        self.go(n)
        self.doc.settle()
        self.tell_panel("masterslide", "combobox", "selected", f"{self._masters.index(name)};{name}")
        self.doc.settle()

    # ---- designs --------------------------------------------------------------------

    def apply_design(self, source: str | Path) -> None:
        """Give every slide the look of a design, or of any other presentation file."""
        path = DESIGN_DIR / f"{source}.fodp"
        path = path if path.exists() else Path(source)
        self.finish()
        back, slides = self.doc.part(), self.count()
        now = self.read().slides
        covers = [any(i.kind == "subtitle" for i in s.items) or s.master.endswith(" Cover") for s in now]
        if all(s.master == (f"{source} Cover" if c else source) for s, c in zip(now, covers)):
            return                      # already wears it; a second copy would be called "1_Plain"
        other = lok.Document(path, helper=True)
        try:
            for part in range(min(2, other.parts())):
                other.set_part(part)
                other.do(".uno:CopySlide")
                other.settle()
                self._slides_change(lambda: (self.go(self.count() - 1), self.doc.do(".uno:PasteSlide")))
        finally:
            other.close()
            self.doc.activate()
        came = [s.master for s in self.read().slides[slides:]]
        if not came:
            raise RuntimeError("That file's design could not be read.")
        self._masters = []
        self._seen = {}
        # The panel lists the new masters once it has been told to look again.
        for turn in range(4):
            self.go(slides)
            self.open_panel("properties")
            if self._wait_masters(came):
                break
            self.open_panel("transitions")      # away and back: it describes itself anew
        else:
            raise RuntimeError("The engine did not take the new design.")
        cover, plain = came[0], came[-1]
        for n in range(slides):
            self.set_master(n, cover if covers[n] else plain)
        for _ in came:
            self.delete(self.count() - 1)
        self._repaint_objects()
        self.go(back)

    def _repaint_objects(self) -> None:
        """Charts and tables carry their own ink. Rebuild those the new background swallowed."""
        from .checks import contrast
        content = self.read(charts=True)
        for n, s in enumerate(content.slides):
            for it in sorted(s.items, key=lambda i: -i.index):
                inks = [content.charts.get(it.ref, {}).get("ink", "")] if it.kind == "chart" else [r.colour for r in it.runs[-1:]] if it.kind == "table" else []
                if not (inks and len(inks[0]) == 7 and contrast(inks[0], s.background) < 3) or not (it.rows or it.ref):
                    continue
                ink, accent, on = self._colours(content, n)
                box = (it.x, it.y, it.w, it.h)
                if not self.select(n, it.index):
                    continue
                self.doc.key(0, 1286)
                self.doc.settle()
                if it.kind == "chart":
                    self._carry(objects.chart(content.charts[it.ref], ink, round(it.w, 2), round(it.h, 2)), n, box, "chart")
                else:
                    self._carry(objects.table(it.rows, True, ink, accent, on, round(it.w, 2), round(it.runs[-1].size)), n, box[:2], "table")

    def _wait_masters(self, names: list[str]) -> bool:
        def seen(kind, payload):
            if kind == lok.JSDIALOG and '"masterslide"' in payload:
                node = self._in_message(payload, "masterslide")
                if node and set(names) <= {str(e) for e in node.get("entries", [])}:
                    self._seen = {**self._seen, "masterslide": node}
                    self._masters = [str(e) for e in node["entries"]]
                    return True
            return None
        for kind, payload in self.doc._held:
            if seen(kind, payload):
                return True
        return bool(self.doc.wait_for(seen, 1.5))

    def insert_deck(self, path: str | Path, after: int) -> int:
        """Bring every slide of another file in, each with its own look."""
        self.finish()
        other = lok.Document(path, helper=True)
        count = 0
        try:
            for part in range(other.parts()):
                other.set_part(part)
                other.do(".uno:CopySlide")
                other.settle()
                self._slides_change(lambda: (self.go(after + count), self.doc.do(".uno:PasteSlide")))
                count += 1
        finally:
            other.close()
            self.doc.activate()
        self._masters = []
        return count

    # ---- charts and tables ----------------------------------------------------------

    def _bring(self, source: str, n: int, count: int, kind: str) -> bool:
        """One try, with a helper document of its own."""
        with tempfile.NamedTemporaryFile("w", suffix=".fodp", prefix="pshow-object-", encoding="utf-8") as f:
            f.write(source)
            f.flush()
            other = lok.Document(f.name, helper=True)
            try:
                for _ in range(4):
                    other.do(".uno:SelectAll")
                    other.settle()
                    other.do(".uno:Copy")
                    other.settle()
                    self.go(n)
                    self.doc.key(0, 1281)
                    self.doc.settle()
                    if other.carry_clipboard_to(self.doc):
                        self.go(n)
                        self.doc.do(".uno:Paste")
                        if self._arrived(n, count, kind):
                            return True
                    other.settle()
                return False
            finally:
                other.close()       # only now: until it has arrived, the object still belongs there
                self.doc.activate()

    def _carry(self, source: str, n: int, box: tuple, kind: str) -> None:
        """Bring a prepared chart or table into slide n and put it in its place.

        Two documents, two clipboards and an engine that works in its own time: what arrives is
        looked at before it counts, and anything else is taken off again."""
        self.finish()
        count = self.objects(n)
        if not any(self._bring(source, n, count, kind) for _ in range(3)):
            raise RuntimeError(f"The {kind} did not arrive on the slide.")
        # The new object is the last one on the slide; it isn't always left selected.
        if not self.select(n, count):
            raise RuntimeError(f"The new {kind} could not be selected.")
        self.place(*box)

    def _arrived(self, n: int, count: int, kind: str) -> bool:
        until = time.monotonic() + 1
        while time.monotonic() < until:
            self.doc.settle()
            items = self.read().slides[n].items
            if len(items) > count:
                if len(items) == count + 1 and items[-1].kind == kind:
                    return True
                for i in range(len(items) - 1, count - 1, -1):      # something else was on the clipboard
                    if self.select(n, i):
                        self.doc.key(0, 1286)
                        self.doc.settle()
                return False
        return False

    def place(self, x: float, y: float, w: float | None = None, h: float | None = None) -> None:
        """Put the selected object somewhere. Centimetres."""
        values = {"TransformPosX": x, "TransformPosY": y, **({"TransformWidth": w, "TransformHeight": h} if w and h else {})}
        self.doc.do(".uno:TransformDialog", json.dumps({k: {"type": "long", "value": str(round(v * 1440 / 2.54))} for k, v in values.items()}))
        self.doc.settle()

    def free_box(self, content: flat.Content, n: int) -> tuple[float, float, float, float]:
        """Where a new object fits: an empty box if the slide has one, else under the title."""
        s, w, h = content.slides[n], content.width, content.height
        empty = next((i for i in s.items if i.empty and i.kind in ("body", "text") and i.w > 3), None)
        if empty:
            return empty.x, empty.y, empty.w, empty.h
        title = s.first("title")
        top = title.y + title.h + .5 if title and title.y + title.h < h * .6 else h * .08
        texts = [i for i in s.items if i.kind in ("body", "text", "subtitle") and not i.empty and i.y + i.h / 2 > top]
        if texts:                               # beside what is written there
            return w * .52, top, w * .42, h * .92 - top
        return w * .06, top, w * .88, h * .92 - top

    def _colours(self, content: flat.Content, n: int) -> tuple[str, str, str]:
        from .checks import contrast
        s = content.slides[n]
        ink = next((r.colour for i in s.items for r in i.runs if r.colour), "")
        dark = contrast(s.background, "#ffffff") > contrast(s.background, "#000000")
        if not ink or contrast(ink, s.background) < 4.5:
            ink = "#f2f4f8" if dark else "#1a1a1a"
        return ink, ("#33ff8a" if dark else "#0b7a43"), ("#0d0f13" if dark else "#ffffff")

    def add_chart(self, n: int, spec: dict, box: tuple | None = None) -> None:
        content = self.read()
        ink, _, _ = self._colours(content, n)
        box = box or self.free_box(content, n)
        self._drop_empty(content, n)
        self._carry(objects.chart(spec, ink, round(box[2], 2), round(box[3], 2)), n, box, "chart")

    def add_table(self, n: int, rows: list[list], header: bool = True) -> None:
        content = self.read()
        ink, accent, on = self._colours(content, n)
        x, y, w, h = self.free_box(content, n)
        self._drop_empty(content, n)
        size = 18 if len(rows) <= 8 else 14
        self._carry(objects.table(rows, header, ink, accent, on, round(w, 2), size), n, (x, y), "table")

    def _drop_empty(self, content: flat.Content, n: int) -> None:
        """The empty box the new object takes the place of."""
        empty = next((i for i in content.slides[n].items if i.empty and i.kind in ("body", "text") and i.w > 3), None)
        if empty and self.select(n, empty.index):
            self.doc.key(0, 1286)
            self.doc.settle()

    def objects(self, n: int) -> int:
        return len(self.read().slides[n].items)

    def select(self, n: int, item: int) -> bool:
        """Select one object on a slide, the way a person would: with the Tab key."""
        self.finish()
        doc = self.doc
        self.go(n)
        doc.key(0, 1281)
        doc.key(0, 1281)
        doc.settle()
        for _ in range(60):
            picked = self._tab()
            if f'"OrdNum":{item},' in picked:
                return True
            if not picked:
                return False
        return False

    def _tab(self) -> str:
        """Tab to the next object; what the engine says about it, or "" when there is none."""
        doc = self.doc
        doc.settle()
        doc._held += doc._drain()
        doc.key(9, 1282)
        doc.settle()
        # The report comes a moment after the key itself is done.
        return doc.wait_for(lambda k, p: p if k == lok.GRAPHIC_SELECTION and "{" in p else None, .6) or ""

    # ---- whole outlines -------------------------------------------------------------

    def add_outline(self, slides: list[dict], after: int | None = None) -> list[int]:
        """Slides from outline.parse(). With after=None they fill a new, empty deck."""
        made = []
        fresh = after is None
        at = 0 if fresh else after
        for i, s in enumerate(slides):
            layout = "cover" if s.get("cover") else "content" if s.get("body") or not s.get("rows") else "title"
            if fresh and i == 0:
                if layout != "cover":
                    at = self.add_slide(0, layout)
                    self.delete(0)
                    at = 0
            else:
                at = self.add_slide(at, layout)
            self.fill(at, s.get("title", ""), s.get("body", []), s.get("notes", ""))
            if s.get("rows"):
                self.add_table(at, s["rows"])
            made.append(at)
        return made

    def fill(self, n: int, title: str = "", body=(), notes: str = "") -> None:
        if title:
            self.set_text(n, 0, title)
        if body:
            self.set_text(n, 1, [b if isinstance(b, tuple) else (0, str(b)) for b in body])
        if notes:
            if not self.set_notes(n, notes):
                raise RuntimeError("The speaker notes could not be written.")
