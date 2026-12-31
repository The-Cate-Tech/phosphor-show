# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Where things are, for people coming from another presentation program.

"Find a Command" (Ctrl+/) searches these words along with every menu entry, and a model can point
at a place by name. name: (the window's action, what to say, other words people use for it)
"""

from __future__ import annotations

import re

PLACES: dict[str, tuple[str, str, str]] = {
    "new_from_design": ("a_new", "Start a deck: pick a design, or paste an outline.", "template theme blank presentation gallery"),
    "designs": ("a_design", "Change the look of the whole deck.", "theme template designer variants colours master look style"),
    "new_slide": ("a_slide", "Add a slide. The arrow beside it has the layouts.", "insert page add layout"),
    "layouts": ("a_properties_panel", "Layout, background and master of this slide are in the Slide panel.", "change layout reset placeholder background format page"),
    "transitions": ("a_transitions", "How one slide changes into the next, and automatic timing.", "motion effect between slides fade push morph wipe advance automatically timing"),
    "animations": ("a_animations", "Make parts of a slide appear one at a time. Select an object first.", "fly in fade in click build motion entrance exit emphasis effect appear click by click pane"),
    "present": ("a_present", "Start the slideshow from the first slide.", "slideshow play run show full screen from beginning"),
    "present_here": ("a_present_here", "Start the slideshow from this slide.", "from current slide play"),
    "rehearse": ("a_rehearse", "Practise with a clock and see the time per slide.", "timings coach practice record timer rehearse"),
    "notes": ("a_notes", "What you want to say; only you see it.", "speaker notes script presenter"),
    "sorter": ("a_sorter", "All slides at once, to reorder them.", "grid view overview slide sorter light table reorder"),
    "outline": ("a_outline", "The text of the deck as an outline, or turn one into slides.", "text only import word document markdown outline view"),
    "text_box": ("a_text", "Add a box to type in.", "textbox insert words label"),
    "shapes": ("a_shapes", "Lines, arrows, boxes, stars, callouts.", "draw rectangle circle arrow line callout diagram icon"),
    "picture": ("a_picture", "Put in a picture file.", "image photo logo insert"),
    "chart": ("a_chart", "Columns, lines, pies, from numbers you type or paste.", "graph diagram pie bar data spreadsheet"),
    "table": ("a_table", "Rows and columns.", "grid cells"),
    "footer": ("a_footer", "Slide numbers, date and footer text.", "page number date header"),
    "slide_size": ("a_size", "Widescreen, standard, portrait or paper.", "page setup aspect ratio 4:3 16:9 portrait"),
    "arrange": ("a_position", "Exact place, size and turn of an object.", "position size rotate align order front back group distribute"),
    "find": ("a_find", "Find and replace words in the whole deck.", "search replace"),
    "check": ("a_check", "Will the back row be able to read it?", "accessibility checker contrast small text readability"),
    "comments": ("a_comment", "Leave a remark on the slide.", "review note feedback"),
    "spelling": ("a_spell", "Spelling as you type.", "proof language grammar"),
    "export_pdf": ("a_pdf", "Save as PDF: slides, notes or handouts.", "download pdf handout share send"),
    "export_pictures": ("a_pictures", "Every slide as a picture file.", "png jpg jpeg image export download"),
    "print": ("a_print", "Slides, notes pages or several slides per sheet.", "printer handout paper"),
    "assistant": ("a_assistant", "Suggestions from a model on this computer. Optional.", "ai copilot gemini help write generate assistant"),
    "link": ("a_link_phosphor", "Let Phosphor Local AI help with this deck.", "phosphor connect voice model tools"),
}


def score(asked: list[str], name: str, words: str) -> int:
    total = 0
    name_words, more = name.lower().replace("…", "").split(), words.lower().split()
    for a in asked:
        if a in name_words:
            total += 10
        elif any(w.startswith(a) for w in name_words):
            total += 7
        elif a in more:
            total += 5
        elif any(w.startswith(a) for w in more):
            total += 3
        elif len(a) > 3 and any(w.startswith(a[:4]) for w in name_words + more):
            total += 1
    return total


_SMALL = set("a an the i my me do does how to can could you is are in on of for it this that where what when with and or make things thing find put get want would like please show slide slides deck".split())
_ASKS_WHERE = re.compile(r"^\s*(how (do|can|would|to)\b|where\b|is there a way|can i\b)", re.I)


def fitting(request: str, most: int = 3) -> list[str]:
    """The places a "how do I" or "where is" question is probably about, best first."""
    if not _ASKS_WHERE.match(request):
        return []
    asked = [w for w in re.findall(r"[a-z0-9:]+", request.lower()) if w not in _SMALL]
    marks = {n: score(asked, n.replace("_", " "), about + " " + words) for n, (_, about, words) in PLACES.items()}
    return [n for n in sorted(marks, key=lambda n: -marks[n]) if marks[n] > 1][:most]
