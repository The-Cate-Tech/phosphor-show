# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The edits a model may propose. This list is the fence: what isn't here can't be asked for.

A proposal is a list of edits. Each is checked against the open deck, described in plain words for
the preview, and carried out only after a person ticks it and presses Apply. No edit can save,
open, delete or name a file, change a setting, or reach outside the open deck.

Slide numbers count from 1 and mean the deck as it was when the proposal was made, however many
slides the edits before it add or remove.
"""

from __future__ import annotations

import re

from . import objects, outline
from .deck import TRANSITIONS, Deck, designs

MOST_EDITS, MOST_TEXT = 60, 4000

_S = {"type": "integer", "minimum": 1, "description": "Slide number, from 1"}
_T = {"type": "string"}
_LIST = {"type": "array", "items": _T}

# name: (fields, required, what it does)
EDITS: dict[str, tuple[dict, list[str], str]] = {
    "add_slide": ({"after": {"type": "integer", "minimum": 0, "description": "Put it after this slide; 0 for the start"},
                   "layout": {"type": "string", "enum": ["content", "cover", "two", "title", "statement"]}, "title": _T,
                   "points": {**_LIST, "description": "One entry per bullet. Start an entry with '- ' to put it one level below the entry before it"},
                   "notes": _T}, ["after", "title"], "Add a slide"),
    "set_title": ({"slide": _S, "text": _T}, ["slide", "text"], "Replace a slide's title"),
    "set_points": ({"slide": _S, "points": _LIST}, ["slide", "points"], "Replace a slide's bullets"),
    "set_notes": ({"slide": _S, "text": _T}, ["slide", "text"], "Replace a slide's speaker notes"),
    "delete_slide": ({"slide": _S}, ["slide"], "Delete a slide"),
    "duplicate_slide": ({"slide": _S}, ["slide"], "Copy a slide"),
    "move_slide": ({"slide": _S, "to": _S}, ["slide", "to"], "Move a slide"),
    "hide_slide": ({"slide": _S, "hidden": {"type": "boolean"}}, ["slide", "hidden"], "Leave a slide out of the show, or bring it back"),
    "add_chart": ({"slide": _S, "kind": {"type": "string", "enum": list(objects.CHART_KINDS)}, "title": _T,
                   "labels": {**_LIST, "description": "The categories"},
                   "series": {"type": "array", "items": {"type": "object", "properties": {"name": _T, "values": {"type": "array", "items": {"type": "number"}}}, "required": ["name", "values"]}}},
                  ["slide", "kind", "labels", "series"], "Add a chart. Only with numbers the user gave"),
    "add_chart_slide": ({}, [], "Add a slide with a chart on it. Only with numbers the user gave"),
    "add_table": ({"slide": _S, "rows": {"type": "array", "items": _LIST, "description": "The first row is the header"}}, ["slide", "rows"], "Add a table"),
    "set_transition": ({"slides": {"type": "array", "items": {"type": "integer"}, "description": "Empty for all slides"},
                        "name": {"type": "string", "enum": list(TRANSITIONS)}}, ["name"], "Set how slides change"),
    "apply_design": ({"name": {"type": "string", "enum": designs()}}, ["name"], "Give the whole deck another look"),
    "add_outline": ({"after": {"type": "integer", "minimum": 0}, "outline": {"type": "string", "description": "Markdown: '## Title', '- point', '> speaker note'"}},
                    ["after", "outline"], "Turn an outline into slides"),
}
_chart = EDITS["add_chart"][0]
EDITS["add_chart_slide"] = ({"after": EDITS["add_slide"][0]["after"], "title": _T, **{k: _chart[k] for k in ("kind", "labels", "series")}},
                            ["after", "title", "kind", "labels", "series"], EDITS["add_chart_slide"][2])
_KEEP = {"set_title": "title", "set_points": "points", "set_notes": "notes"}


def schema() -> dict:
    """One JSON schema for a list of edits."""
    kinds = []
    for name, (fields, need, about) in EDITS.items():
        kinds.append({"type": "object", "description": about, "properties": {"do": {"const": name}, **fields},
                      "required": ["do", *need], "additionalProperties": False})
    return {"type": "array", "maxItems": MOST_EDITS, "items": {"anyOf": kinds}}


def _points(entries: list[str]) -> list[tuple[int, str]]:
    out = []
    for e in entries:
        for line in str(e).splitlines():
            m = re.match(r"(\s*)([-*•]\s+)?(.*)", line)
            if m[3].strip():
                out.append((1 if m[2] and out else 0, m[3].strip()))
    return out


def _bad_value(value, rule: dict) -> str:
    kind = rule.get("type")
    good = {"integer": lambda v: isinstance(v, int) and not isinstance(v, bool), "string": lambda v: isinstance(v, str),
            "boolean": lambda v: isinstance(v, bool), "array": lambda v: isinstance(v, list), "object": lambda v: isinstance(v, dict),
            "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)}[kind]
    if not good(value):
        return f"should be {'an' if kind[0] in 'aio' else 'a'} {kind}"
    if "enum" in rule and value not in rule["enum"]:
        return "should be one of: " + ", ".join(rule["enum"])
    if kind == "integer" and value < rule.get("minimum", value):
        return f"should be {rule['minimum']} or more"
    if kind == "string" and len(value) > MOST_TEXT:
        return "is too long"
    if kind == "array":
        if len(value) > 200:
            return "has too many entries"
        for v in value:
            wrong = _bad_value(v, rule["items"])
            if wrong:
                return "has an entry that " + wrong
    if kind == "object":
        for k in rule.get("required", []):
            if k not in value:
                return f"lacks “{k}”"
        for k, v in value.items():
            if k in rule["properties"]:
                wrong = _bad_value(v, rule["properties"][k])
                if wrong:
                    return f"“{k}” {wrong}"
    return ""


def validate(edits, count: int) -> list[str]:
    """What is wrong with a proposal, in words a model can act on. Empty: nothing."""
    if not isinstance(edits, list) or not edits:
        return ["“edits” should be a list with at least one edit."]
    if len(edits) > MOST_EDITS:
        return [f"At most {MOST_EDITS} edits at a time."]
    out = []
    for i, e in enumerate(edits, 1):
        if not isinstance(e, dict) or e.get("do") not in EDITS:
            out.append(f"Edit {i}: “do” should be one of: {', '.join(EDITS)}.")
            continue
        fields, need, _ = EDITS[e["do"]]
        problems = [f"“{k}” is missing" for k in need if k not in e] + [f"there is no “{k}”" for k in e if k != "do" and k not in fields]
        for k, v in e.items():
            if k in fields:
                wrong = _bad_value(v, fields[k])
                if wrong:
                    problems.append(f"“{k}” {wrong}")
        if not problems:
            numbers = [e[k] for k in ("slide", "to", "after") if k in e] + list(e.get("slides", []))
            if any(n > count or n < 0 for n in numbers) or any(n < 1 for n in e.get("slides", [])):
                problems.append(f"the deck has {count} slide{'s' if count != 1 else ''}")
            if e["do"] in ("add_chart", "add_chart_slide") and (not e["labels"] or not e["series"] or any(len(s["values"]) != len(e["labels"]) for s in e["series"])):
                problems.append("every series needs exactly one value per label")
            if e["do"] == "add_table" and (len(e["rows"]) < 1 or not e["rows"][0]):
                problems.append("a table needs at least one row with one cell")
            if e["do"] == "add_outline" and not outline.parse(e["outline"]):
                problems.append("the outline is empty")
        if problems:
            out.append(f"Edit {i} ({e['do']}): " + "; ".join(problems) + ".")
    if not out and count and len({e["slide"] for e in edits if e["do"] == "delete_slide"}) >= count and not any(e["do"].startswith("add_") and e["do"] != "add_chart" for e in edits):
        out.append("That would delete every slide. A deck needs at least one.")
    return out


def tidy(edits):
    """Small models often give every bar a series of its own. One value each, one per label, can
    only mean one thing: a single series."""
    for e in edits if isinstance(edits, list) else []:
        try:
            if e["do"] in ("add_chart", "add_chart_slide") and len(e["series"]) == len(e["labels"]) > 1 and all(len(s["values"]) == 1 for s in e["series"]):
                e["series"] = [{"name": e.get("title") or "Values", "values": [s["values"][0] for s in e["series"]]}]
        except (KeyError, TypeError):
            continue
    return edits


def _numbers(text: str) -> set[str]:
    return {re.sub(r"[,\s]", "", n).rstrip(".") for n in re.findall(r"\d[\d,]*\.?\d*", text)}


def words(e: dict) -> str:
    """Everything an edit would put on a slide."""
    out = [str(e.get(k, "")) for k in ("title", "text", "notes", "outline")] + [str(p) for p in e.get("points", [])]
    out += [str(x) for x in e.get("labels", [])] + [f"{s['name']} " + " ".join(f"{v:g}" for v in s["values"]) for s in e.get("series", [])]
    return "\n".join(out + [str(c) for r in e.get("rows", []) for c in r])


def new_numbers(e: dict, known: str) -> list[str]:
    """Numbers in an edit that stand neither in the deck nor in what the person wrote."""
    seen = _numbers(known)
    return sorted(n for n in _numbers(words(e)) - seen if not re.fullmatch(r"[1-9]|10", n))


def before(e: dict, content) -> str:
    """What the edit replaces."""
    if e["do"] not in _KEEP:
        return ""
    s = content.slides[e["slide"] - 1]
    if e["do"] == "set_title":
        return s.title
    if e["do"] == "set_notes":
        return s.notes
    it = s.first("body", "subtitle")
    return it.text if it else ""


def after(e: dict) -> str:
    if e["do"] in ("set_title", "set_notes"):
        return e["text"]
    if e["do"] == "add_outline":
        return e["outline"]
    if e["do"] == "add_table":
        return "\n".join("  |  ".join(r) for r in e["rows"])
    if e["do"] in ("add_chart", "add_chart_slide"):
        return "\n".join([e.get("title", ""), "  |  ".join(["", *(s["name"] for s in e["series"])]),
                          *("  |  ".join([label, *(f"{s['values'][i]:g}" for s in e["series"])]) for i, label in enumerate(e["labels"]))]).strip("\n")
    lines = [("    – " if level else "• ") + t for level, t in _points(e.get("points", []))]
    notes = ["", "Notes: " + e["notes"]] if e.get("notes") else []
    return "\n".join(([e["title"]] if e["do"] == "add_slide" else []) + lines + notes)


def describe(e: dict, content=None) -> str:
    do, n = e["do"], e.get("slide")
    where = f"slide {n}"
    if content and n and n <= len(content.slides) and content.slides[n - 1].title:
        title = content.slides[n - 1].title
        where += f" (“{title if len(title) <= 40 else title[:39] + '…'}”)"
    at = "at the start" if e.get("after") == 0 else f"after slide {e.get('after')}"
    return {
        "add_slide": lambda: f"Add a slide {at}: “{e['title'][:60]}”", "set_title": lambda: f"New title for {where}",
        "set_points": lambda: f"New text for {where}", "set_notes": lambda: f"New speaker notes for {where}",
        "delete_slide": lambda: f"Delete {where}", "duplicate_slide": lambda: f"Copy {where}", "move_slide": lambda: f"Move {where} to place {e['to']}",
        "hide_slide": lambda: f"Leave {where} out of the show" if e["hidden"] else f"Bring {where} back into the show",
        "add_chart": lambda: f"Add a chart to {where} ({objects.CHART_KINDS[e['kind']].lower()})", "add_chart_slide": lambda: f"Add a slide {at} with a chart: “{e['title'][:60]}”",
        "add_table": lambda: f"Add a table to {where}",
        "set_transition": lambda: f"Slide change “{e['name']}” for " + ("all slides" if not e.get("slides") else "slide " + ", ".join(map(str, e["slides"]))),
        "apply_design": lambda: f"Give the deck the design “{e['name']}”",
        "add_outline": lambda: f"Add {len(outline.parse(e['outline']))} slides from an outline {at}",
    }[do]()


def apply(deck: Deck, edits: list[dict], done=None) -> int:
    """Carry out edits that were checked and approved. Returns how many. done(i) after each."""
    ids = deck.ids()

    def at(n: int) -> int:                  # where slide n of the old deck is now, from 0
        try:
            return deck.ids().index(ids[n - 1])
        except ValueError:
            raise RuntimeError(f"Slide {n} is gone; an edit before this one deleted it.") from None

    def chart(n: int, e: dict) -> None:
        rows = [["", *(s["name"] for s in e["series"])]] + [[label, *(s["values"][k] for s in e["series"])] for k, label in enumerate(e["labels"])]
        deck.add_chart(n, {"kind": e["kind"], "title": e.get("title", ""), "rows": rows})

    last: dict[int, int] = {}               # added after the same slide: keep them in order
    try:
        for i, e in enumerate(edits):
            do = e["do"]
            if do in ("add_slide", "add_chart_slide", "add_outline"):
                place = deck.ids().index(last[e["after"]]) if e["after"] in last else at(e["after"]) if e["after"] else -1
                if do != "add_outline":
                    n = deck.add_slide(max(0, place), e.get("layout", "content"))
                    if place < 0:
                        deck.move(n, 0)
                        n = 0
                    deck.fill(n, e["title"], _points(e.get("points", [])), e.get("notes", ""))
                    if do == "add_chart_slide":
                        chart(n, {**e, "title": ""})
                    last[e["after"]] = deck.ids()[n]
                else:
                    made = deck.add_outline(outline.parse(e["outline"]), max(0, place))
                    if place < 0:
                        deck.move(0, made[-1])
                        made = [m - 1 for m in made]
                    last[e["after"]] = deck.ids()[made[-1]]
            elif do in ("set_title", "set_points"):
                n = at(e["slide"])
                kinds = ("title",) if do == "set_title" else ("body", "subtitle", "text")
                box = deck.read().slides[n].first(*kinds)
                if box is None:
                    raise RuntimeError(f"Slide {e['slide']} has no box for that text.")
                deck.set_text(n, box.index, e["text"].replace("\n", " ") if do == "set_title" else _points(e["points"]))
            elif do == "set_notes":
                if not deck.set_notes(at(e["slide"]), e["text"]):
                    raise RuntimeError("The speaker notes could not be written.")
            elif do == "delete_slide":
                deck.delete(at(e["slide"]))
            elif do == "duplicate_slide":
                deck.duplicate(at(e["slide"]))
            elif do == "move_slide":
                deck.move(at(e["slide"]), min(e["to"], deck.count()) - 1)
            elif do == "hide_slide":
                deck.hide(at(e["slide"]), e["hidden"])
            elif do == "add_chart":
                chart(at(e["slide"]), e)
            elif do == "add_table":
                deck.add_table(at(e["slide"]), e["rows"])
            elif do == "set_transition":
                deck.set_transition([at(n) for n in e.get("slides", [])] or list(range(deck.count())), e["name"])
            elif do == "apply_design":
                deck.apply_design(e["name"])
            if done:
                done(i)
    finally:
        deck.finish()
    return len(edits)
