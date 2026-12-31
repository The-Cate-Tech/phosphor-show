# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The main window: slides on the left, the slide in the middle, its notes below, and one panel
on the right that is only there when it's needed."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import qtawesome as qta
from PySide6.QtCore import QObject, QSize, QStandardPaths, QStringListModel, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QFontDatabase, QIcon, QKeySequence, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListView, QMainWindow, QMenu, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QSlider, QSplitter, QStackedWidget, QToolBar, QToolButton, QVBoxLayout, QWidget, QWidgetAction,
)

from .. import __version__, bus, checks, journal, outline, plan, recovery, settings, tools, updates
from ..deck import LAYOUTS, SIZES as SLIDE_SIZES, Deck
from ..engine import lok
from ..places import PLACES
from . import helper, makers, present, theme, windows
from .canvas import Canvas, slide_image
from .dialogs import DialogHost, EnginePanel, visible_panels
from .find import FindBar
from .slides import SlideList

APP_NAME = "Phosphor Show"

OPEN_FILTER = ("Presentations (*.odp *.otp *.fodp *.pptx *.ppsx *.potx *.ppt *.pps *.pot *.sxi *.key);;"
               "OpenDocument (*.odp *.otp *.fodp);;PowerPoint files (*.pptx *.ppsx *.potx *.ppt *.pps *.pot);;Outlines (*.md *.markdown *.txt);;All files (*)")
SAVE_FILTERS = {
    "OpenDocument Presentation (*.odp)": "odp",
    "PowerPoint 2007 and later (*.pptx)": "pptx",
    "PowerPoint 97-2003 (*.ppt)": "ppt",
    "PowerPoint show, opens straight into the slideshow (*.ppsx)": "ppsx",
    "OpenDocument template (*.otp)": "otp",
    "PowerPoint template (*.potx)": "potx",
}
PICTURES = "Pictures (*.png *.jpg *.jpeg *.svg *.webp *.gif *.bmp *.tif *.tiff *.emf *.wmf)"
PICTURE_ENDS = (".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".emf", ".wmf")
OUTLINE_ENDS = (".md", ".markdown", ".txt")
SIZES = ["10", "12", "14", "16", "18", "20", "24", "28", "32", "36", "40", "48", "60", "72", "96"]
SHAPES = {
    "Boxes": {"Rectangle": "BasicShapes.rectangle", "Rounded box": "BasicShapes.round-rectangle", "Ellipse": "BasicShapes.ellipse", "Triangle": "BasicShapes.isosceles-triangle",
              "Diamond": "BasicShapes.diamond", "Hexagon": "BasicShapes.hexagon", "Cylinder": "BasicShapes.can", "Cube": "BasicShapes.cube"},
    "Arrows": {"Right": "ArrowShapes.right-arrow", "Left": "ArrowShapes.left-arrow", "Up": "ArrowShapes.up-arrow", "Down": "ArrowShapes.down-arrow",
               "Both ways": "ArrowShapes.left-right-arrow", "Pentagon": "ArrowShapes.pentagon-right", "Chevron": "ArrowShapes.chevron", "Around": "ArrowShapes.circular-arrow"},
    "Callouts": {"Speech box": "CalloutShapes.rectangular-callout", "Round speech box": "CalloutShapes.round-callout", "Thought cloud": "CalloutShapes.cloud-callout"},
    "Stars and signs": {"Star": "StarShapes.star5", "Burst": "StarShapes.bang", "Banner": "StarShapes.horizontal-scroll", "Heart": "SymbolShapes.heart", "Sun": "SymbolShapes.sun",
                        "Cloud": "SymbolShapes.cloud", "Lightning": "SymbolShapes.lightning", "Cross": "BasicShapes.cross"},
    "Flowchart": {"Step": "FlowChartShapes.flowchart-process", "Decision": "FlowChartShapes.flowchart-decision", "Start or end": "FlowChartShapes.flowchart-terminator",
                  "Data": "FlowChartShapes.flowchart-data", "Document": "FlowChartShapes.flowchart-document"},
}
LINES = {"Line": "Line", "Line with an arrow": "LineArrowEnd", "Arrow both ways": "LineArrows", "Connector": "Connector", "Connector with an arrow": "ConnectorArrowEnd",
         "Curved connector": "ConnectorCurveArrowEnd", "Free drawing": "Freeline_Unfilled"}
COLOURS = [
    ("Black", "000000"), ("Dark grey", "444444"), ("Grey", "808080"), ("Light grey", "C0C0C0"), ("White", "FFFFFF"),
    ("Dark red", "9C1C1C"), ("Red", "E03131"), ("Orange", "E8730C"), ("Gold", "C99700"), ("Brown", "7A4B1E"),
    ("Dark green", "1B6E3A"), ("Green", "2F9E44"), ("Teal", "0B7285"), ("Light blue", "339AF0"), ("Blue", "1864AB"),
    ("Navy", "152A5C"), ("Indigo", "4C3FB5"), ("Purple", "862E9C"), ("Pink", "D6336C"), ("Plum", "5C1F4A"),
]

def _args(**values) -> str:
    """Engine arguments; the type follows from the value, and __ stands for a dot."""
    kinds = {bool: "boolean", int: "long", str: "string"}
    return json.dumps({k.replace("__", "."): {"type": kinds[type(v)], "value": str(v).lower() if isinstance(v, bool) else str(v)}
                       for k, v in values.items()})


class FontList(QStringListModel):
    """Font names, each drawn in its own letters when it comes into view."""

    def data(self, index, role=Qt.DisplayRole):
        if role == Qt.FontRole:
            name = super().data(index, Qt.DisplayRole)
            # A symbol font can't spell its own name; those stay in the interface font.
            if name and QFontDatabase.WritingSystem.Latin in QFontDatabase.writingSystems(name):
                return QFont(name, 12)
            return None
        return super().data(index, role)


class FontBox(QComboBox):
    """A plain drop-down: click anywhere on it for the list. With the list open, typing the
    first letters jumps to a font."""

    def __init__(self):
        super().__init__()
        # The buttons' pictures come from icon fonts loaded into this program; not for writing.
        icons = {name for name in qta._instance().fontname.values()}
        self.setModel(FontList(sorted(
            (f for f in QFontDatabase.families() if f not in icons and not QFontDatabase.isPrivateFamily(f)), key=str.lower), self))
        self.setMaxVisibleItems(16)
        view = QListView()
        view.setUniformItemSizes(True)          # or every font is loaded just to measure it
        view.setMinimumWidth(300)
        self.setView(view)

    def show_font(self, name: str) -> None:
        """Show what the text uses, also when that font isn't installed here."""
        self.setPlaceholderText(name)
        self.setCurrentIndex(self.findText(name, Qt.MatchFixedString))


class _Ask(QObject):
    """Carries a request from the link's thread into the window's."""

    arrived = Signal(object)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.deck: Deck | None = None
        self.settings = settings.load()
        self._password: str | None = None      # of the protected file that is open
        self._safety: recovery.SafetyCopy | None = None
        self._unsaved_since_copy = False
        self._modified = False
        self._syncing = False
        self._busy = 0
        self._context = ""
        self._notes: dict[int, str] = {}        # by the slide's own number, which moves with it
        self._notes_dirty = False
        self.session: present.Session | None = None
        self.panel: EnginePanel | None = None
        self.setWindowIcon(QIcon(str(Path(__file__).resolve().parent.parent / "assets" / "phosphor-show.svg")))
        self.resize(1320, 860)
        self._build_middle()
        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_status()
        self._on_state(".uno:SpellOnline", str(self.settings["spelling"]).lower())
        self._safety_timer = QTimer(self, timeout=self._safety_copy)
        self._start_safety_timer()
        self._list_timer = QTimer(self, interval=120, singleShot=True, timeout=self._refresh_slides)
        self._ask = _Ask()
        self._ask.arrived.connect(self._serve)
        self.bus: bus.Bus | None = None
        if self.settings["link"]:
            self._link(True, quiet=True)
        self.a_link_phosphor.setChecked(self.bus is not None)

    # ---- construction ---------------------------------------------------------------

    def _build_middle(self) -> None:
        self.canvas = c = Canvas(self)
        c.state_changed.connect(self._on_state)
        c.engine_event.connect(self._on_engine)
        c.modified.connect(self._touched)
        c.object_opened.connect(self._open_object)
        c.selected.connect(self._follow_object)
        c.files_dropped.connect(self._dropped)
        c.dialog_message.connect(self._on_dialog)
        c.menu_extra = self._context_menu
        c.zoom_changed = self._show_zoom
        c.turned = lambda by: self.go(self.deck.doc.part() + by)
        self.dialogs = DialogHost(self, on_close=c.setFocus)
        self.find_bar = FindBar(self)
        self.slides, self.sorter = SlideList(), SlideList(wall=True)
        for w in (self.slides, self.sorter):
            w.picked.connect(self.go)
            w.moved.connect(self._move_slides)
            w.menu_wanted.connect(self._slide_menu)
            w.installEventFilter(self)
        self.slides.opened.connect(lambda _: c.setFocus())
        self.sorter.opened.connect(lambda n: (self.a_sorter.setChecked(False), self._show_sorter(False), self.go(n)))
        c.slide_touched.connect(self._slide_touched)
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Notes: what you want to say on this slide. Only you see them.")
        self.notes.setAccessibleName("Speaker notes")
        self.notes.setStyleSheet(f"QPlainTextEdit {{ background: {theme.INPUT_BG}; border: none; border-radius: 0; padding: 8px 12px; font-size: 13px; color: {theme.HOVER_FG}; }}")
        self.notes.textChanged.connect(self._notes_typed)
        self.notes.installEventFilter(self)
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.find_bar)
        self.upright = QSplitter(Qt.Vertical)
        self.upright.addWidget(c)
        self.upright.addWidget(self.notes)
        self.upright.setStretchFactor(0, 1)
        self.upright.setSizes([600, 92])
        self.upright.setChildrenCollapsible(False)
        column.addWidget(self.upright, 1)
        self.middle = QStackedWidget()
        self.middle.addWidget(page)
        self.middle.addWidget(self.sorter)
        # the panel on the right
        self.side = QWidget()
        self.side.setObjectName("side")
        box = QVBoxLayout(self.side)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(14, 8, 8, 4)
        self.side_title = QLabel()
        self.side_title.setObjectName("panelTitle")
        close = QToolButton(text="✕", toolTip="Close this panel")
        close.setAccessibleName("Close this panel")
        close.clicked.connect(self.close_side)
        head.addWidget(self.side_title)
        head.addStretch(1)
        head.addWidget(close)
        box.addLayout(head)
        self.side_stack = QStackedWidget()
        self.engine_area = QScrollArea(widgetResizable=True)
        self.assistant = helper.AssistantPanel(self)
        self.checks = helper.ChecksPanel()
        self.checks.go.connect(self._go_to_finding)
        self.checks.again.clicked.connect(self.check)
        for w in (self.engine_area, self.assistant, self.checks):
            self.side_stack.addWidget(w)
        box.addWidget(self.side_stack, 1)
        self.side.hide()
        self.across = QSplitter(Qt.Horizontal)
        for w in (self.slides, self.middle, self.side):
            self.across.addWidget(w)
        self.across.setStretchFactor(1, 1)
        self.across.setSizes([196, 820, 330])
        self.across.setChildrenCollapsible(False)
        self.slides.setMinimumWidth(130)
        self.side.setMinimumWidth(290)
        self.setCentralWidget(self.across)
        self.notes.setVisible(self.settings["notes"])

    def _act(self, text, icon=None, shortcut=None, slot=None, uno=None, checkable=False, tip=None):
        a = QAction(text, self)
        if icon:
            a.setIcon(qta.icon(icon, color=theme.LABEL, color_active=theme.HOVER_FG, color_disabled=theme.DISABLED))
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
            a.setShortcutContext(Qt.WindowShortcut)
        a.setCheckable(checkable)
        a.setToolTip(f"{tip or text}" + (f"  ({QKeySequence(shortcut).toString(QKeySequence.NativeText)})" if shortcut else ""))
        if uno:
            a.setData(uno)
            a.triggered.connect(lambda _=False, u=uno: self._uno(u))
        elif slot:
            a.triggered.connect(slot)
        return a

    def _on_canvas(self, slot):
        """Run a canvas action from a menu, button or shortcut, then go back to the page."""
        def run(_=False):
            slot()
            self.canvas.setFocus()
        return run

    def _build_actions(self):
        A = self._act
        uno = lambda text, command, icon=None, key=None, check=False, tip=None: A(text, icon, key, uno=".uno:" + command, checkable=check, tip=tip)
        self.a_new = A("New…", "ph.file-plus", QKeySequence.New, self.new_deck)
        self.a_open = A("Open…", "ph.folder-open", QKeySequence.Open, self.open_dialog)
        self.a_save = A("Save", "ph.floppy-disk", QKeySequence.Save, self.save)
        self.a_save_as = A("Save As…", None, QKeySequence.SaveAs, self.save_as)
        self.a_pdf = A("Export as PDF…", "ph.file-pdf", None, self.export_pdf)
        self.a_pictures = A("Export as Pictures…", None, None, self.export_pictures)
        self.a_print = A("Print…", "ph.printer", QKeySequence.Print, self.print_deck)
        self.a_properties = uno("Properties…", "SetDocumentProperties")
        self.a_settings = A("Settings…", None, "Ctrl+,", self.open_settings)
        self.a_quit = A("Quit", None, QKeySequence.Quit, self.close)
        self.a_undo = uno("Undo", "Undo", "ph.arrow-counter-clockwise", QKeySequence.Undo)
        self.a_redo = uno("Redo", "Redo", "ph.arrow-clockwise", QKeySequence.Redo)
        on = self._on_canvas
        self.a_cut = A("Cut", "ph.scissors", None, on(self.canvas.cut))
        self.a_copy = A("Copy", "ph.copy", None, on(self.canvas.copy))
        self.a_paste = A("Paste", "ph.clipboard", None, on(self.canvas.paste))
        self.a_paste_match = A("Paste to Match This Deck", None, "Ctrl+Alt+V", on(self.canvas.paste_matching))
        self.a_paste_plain = A("Paste Without Formatting", None, None, on(self.canvas.paste_plain))
        for a, keys in ((self.a_cut, "Ctrl+X"), (self.a_copy, "Ctrl+C"), (self.a_paste, "Ctrl+V"), (self.a_paste_plain, "Ctrl+Shift+V")):
            a.setShortcut(QKeySequence(keys))
            a.setShortcutContext(Qt.WidgetShortcut)     # elsewhere these belong to the box being typed in
        self.a_painter = uno("Copy Formatting", "FormatPaintbrush", "ph.paint-brush", None, True, "Copy Formatting: click it, then the object to change")
        self.a_all = uno("Select All", "SelectAll")
        self.a_find = A("Find…", "ph.magnifying-glass", QKeySequence.Find, lambda: self.find_bar.open())
        self.a_replace = A("Find and Replace…", None, "Ctrl+H", lambda: self.find_bar.open(True))
        self.a_next = A("Find Next", None, "F3", lambda: self.find_bar.find() if self.find_bar.what.text() else self.find_bar.open())
        self.a_previous = A("Find Previous", None, "Shift+F3", lambda: self.find_bar.find(True))
        self.a_command = A("Find a Command…", "ph.question", "Ctrl+/", self.find_command, tip="Find a command: type what you want to do")
        # slides
        self.a_slide = A("New Slide", "ph.plus", "Ctrl+M", lambda: self.add_slide())
        self.a_duplicate = A("Duplicate Slide", None, "Ctrl+Shift+D", self.duplicate_slides)
        self.a_delete_slide = A("Delete Slide", None, None, self.delete_slides)
        self.a_hide = A("Hide Slide", None, None, self.hide_slides, checkable=True)
        self.a_rename = A("Rename Slide…", None, None, self.rename_slide)
        self.a_up = A("Move Slide Up", None, "Ctrl+Shift+Up", lambda: self._shift_slide(-1))
        self.a_down = A("Move Slide Down", None, "Ctrl+Shift+Down", lambda: self._shift_slide(1))
        self.a_insert_deck = A("Slides from Another File…", None, None, self.insert_deck)
        self.a_design = A("Design…", "ph.palette", None, self.change_design, tip="Design: change the look of the whole deck")
        self.a_size = A("Slide Size…", None, None, self.slide_size)
        self.a_footer = uno("Footer and Slide Numbers…", "HeaderAndFooter")
        self.a_master = A("Edit the Master Slides", None, None, self._master_view, checkable=True)
        # put in
        self.a_text = uno("Text Box", "Text", "mdi6.format-text", None, False, "Text box: click it, then type")
        self.a_picture = A("Picture…", "ph.image", None, self.insert_picture)
        self.a_chart = A("Chart…", "ph.chart-bar", None, self.insert_chart)
        self.a_table = A("Table…", "ph.table", None, self.insert_table)
        self.a_media = A("Sound or Video…", None, None, self.insert_media)
        self.a_link = uno("Link…", "HyperlinkDialog", "ph.link", "Ctrl+K")
        self.a_symbol = uno("Special Character…", "InsertSymbol")
        self.a_qr = uno("QR Code…", "InsertQrCode")
        self.a_comment = A("Comment…", None, "Ctrl+Alt+C", self.add_comment)
        self.a_shapes = A("Shapes", "mdi6.shape-outline", None, lambda: self.shapes_button.showMenu())
        # letters
        self.a_bold = uno("Bold", "Bold", "ph.text-bolder", QKeySequence.Bold, True)
        self.a_italic = uno("Italic", "Italic", "ph.text-italic", QKeySequence.Italic, True)
        self.a_under = uno("Underline", "Underline", "ph.text-underline", QKeySequence.Underline, True)
        self.a_strike = uno("Strikethrough", "Strikeout", "ph.text-strikethrough", None, True)
        self.a_shadow = uno("Shadow", "Shadowed", None, None, True)
        self.a_super = uno("Superscript", "SuperScript", None, "Ctrl+Shift+P", True)
        self.a_sub = uno("Subscript", "SubScript", None, "Ctrl+Shift+B", True)
        self.a_grow, self.a_shrink = uno("Larger", "Grow", None, "Ctrl+]"), uno("Smaller", "Shrink", None, "Ctrl+[")
        self.a_clear = uno("Clear Formatting", "SetDefault", "ph.eraser")
        self.a_left = uno("Align Left", "LeftPara", "ph.text-align-left", "Ctrl+L", True)
        self.a_centre = uno("Centre", "CenterPara", "ph.text-align-center", "Ctrl+E", True)
        self.a_right = uno("Align Right", "RightPara", "ph.text-align-right", "Ctrl+R", True)
        self.a_justify = uno("Justify", "JustifyPara", None, "Ctrl+J", True)
        self.a_bullets = uno("Bulleted List", "DefaultBullet", "ph.list-bullets", None, True)
        self.a_numbers = uno("Numbered List", "DefaultNumbering", "ph.list-numbers", None, True)
        self.a_demote = uno("One Level Down", "OutlineRight", "mdi6.format-indent-increase", None, False, "One level down  (Tab)")
        self.a_promote = uno("One Level Up", "OutlineLeft", "mdi6.format-indent-decrease", None, False, "One level up  (Shift+Tab)")
        self.a_character, self.a_paragraph = uno("Character…", "FontDialog"), uno("Paragraph…", "ParagraphDialog")
        self.a_list_dialog = uno("Bullets and Numbers…", "OutlineBullet")
        self.a_columns = uno("Text Settings…", "TextAttributes")
        # objects
        self.a_position = uno("Position and Size…", "TransformDialog", None, "F4")
        self.a_area, self.a_line = uno("Fill, Shadow and Transparency…", "FormatArea"), uno("Line…", "FormatLine")
        self.a_describe = uno("Describe for Screen Readers…", "ObjectTitleDescription")
        self.a_group, self.a_ungroup = uno("Group", "FormatGroup", None, "Ctrl+Shift+G"), uno("Ungroup", "FormatUngroup", None, "Ctrl+Alt+Shift+G")
        self._object_actions = [self.a_position, self.a_area, self.a_line, self.a_describe, self.a_group, self.a_ungroup]
        self.a_crop = uno("Crop", "Crop")
        # view and show
        self.a_notes = A("Notes Below the Slide", None, None, self._toggle_notes, checkable=True)
        self.a_notes.setChecked(self.settings["notes"])
        self.a_sorter = A("All Slides at Once", "ph.squares-four", "Ctrl+Alt+1", self._show_sorter, checkable=True)
        self.a_outline = A("Outline…", None, "Ctrl+Alt+2", self.show_outline)
        self.a_grid = A("Grid", None, None, self._toggle_grid, checkable=True)
        self.a_fit = A("Fit the Slide", None, "Ctrl+0", self._fit)
        self.a_zoom_in = A("Zoom In", None, QKeySequence.ZoomIn, lambda: self._zoom_to(self.canvas.zoom * 1.15))
        self.a_zoom_out = A("Zoom Out", None, QKeySequence.ZoomOut, lambda: self._zoom_to(self.canvas.zoom / 1.15))
        self.a_properties_panel = A("Slide", None, None, lambda: self.engine_panel("properties"))
        self.a_transitions = A("Slide Changes", "ph.arrows-left-right", None, lambda: self.engine_panel("transitions"), tip="Slide changes: how one slide turns into the next")
        self.a_animations = A("Animations", "ph.sparkle", None, lambda: self.engine_panel("animations"), tip="Animations: make parts appear one at a time")
        self.a_assistant = A("Assistant", "ph.chat-circle-dots", "Ctrl+Shift+A", lambda: self.show_side("Assistant", self.assistant), tip="Assistant: optional help from a model on this computer")
        self.a_present = A("Present from the Start", "ph.play", "F5", lambda: self.present(0))
        self.a_present_here = A("Present from This Slide", None, "Shift+F5", lambda: self.present(self.deck.doc.part()))
        self.a_rehearse = A("Rehearse…", "ph.timer", None, self.rehearse)
        self.a_check = A("Check for the Back Row", "ph.eye", None, self.check, tip="Can the back row read it? Checks size, contrast and more")
        self.a_spell = uno("Check Spelling as You Type", "SpellOnline", None, None, True)
        self.a_thesaurus = uno("Thesaurus…", "ThesaurusDialog", None, "Shift+F7")
        self.a_link_phosphor = A("Allow Phosphor Link", None, None, lambda on: self._link(on), checkable=True)
        self._checks = {a.data(): a for a in (
            self.a_painter, self.a_bold, self.a_italic, self.a_under, self.a_strike, self.a_shadow, self.a_super, self.a_sub, self.a_left, self.a_centre, self.a_right,
            self.a_justify, self.a_bullets, self.a_numbers, self.a_spell)}
        t = lambda text, command: A(text, uno=".uno:" + command)
        self._table_actions = [
            t("Insert Row Above", "InsertRowsBefore"), t("Insert Row Below", "InsertRowsAfter"), t("Insert Column Left", "InsertColumnsBefore"), t("Insert Column Right", "InsertColumnsAfter"), None,
            t("Delete Row", "DeleteRows"), t("Delete Column", "DeleteColumns"), t("Delete Table", "DeleteTable"), None, t("Merge Cells", "MergeCells"), t("Split Cells…", "SplitCell"), None,
            t("Even Columns", "DistributeColumns"), t("Even Rows", "DistributeRows"), None, t("Table Properties…", "TableDialog")]

    @staticmethod
    def _put(menu, actions) -> None:
        for a in actions:
            menu.addAction(a) if a is not None else menu.addSeparator()

    def _build_menus(self):
        bar, m = self.menuBar(), None

        def menu(name, actions):
            nonlocal m
            m = bar.addMenu(name)
            self._put(m, actions)
            return m
        menu("File", [self.a_new, self.a_open])
        self.recent_menu = m.addMenu("Open Again")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        self._put(m, [None, self.a_save, self.a_save_as, self.a_pdf, self.a_pictures, None, self.a_print, None, self.a_properties, self.a_settings, None, self.a_quit])
        menu("Edit", [self.a_undo, self.a_redo, None, self.a_cut, self.a_copy, self.a_paste, self.a_paste_match, self.a_paste_plain, self.a_painter, None, self.a_all, None,
                      self.a_find, self.a_replace, self.a_next, self.a_previous])
        menu("View", [self.a_sorter, self.a_outline, self.a_notes, self.a_grid, None, self.a_properties_panel, self.a_transitions, self.a_animations, self.a_assistant, None,
                      self.a_fit, self.a_zoom_in, self.a_zoom_out])
        menu("Slide", [self.a_slide])
        self._fill_layouts(m.addMenu("New Slide With"), new=True)
        self._fill_layouts(m.addMenu("Change Layout"), new=False)
        self._put(m, [self.a_duplicate, self.a_delete_slide, self.a_hide, self.a_rename, self.a_up, self.a_down, self.a_insert_deck, None,
                      self.a_design, self.a_size, self.a_footer, self.a_master])
        menu("Insert", [self.a_text, self.a_picture, self.a_chart, self.a_table])
        self._fill_shapes(m.addMenu("Shape"))
        self._put(m, [self.a_media, None, self.a_link, self.a_symbol, self.a_qr, self.a_comment, None])
        fields = m.addMenu("Date and Numbers")
        for text, uno in (("Slide Number", "InsertPageField"), ("Number of Slides", "InsertPagesField"), ("Slide Title", "InsertPageTitleField"), ("Date (today's)", "InsertDateFieldFix"),
                          ("Date (always the current one)", "InsertDateFieldVar"), ("Time (always the current one)", "InsertTimeFieldVar")):
            fields.addAction(text, lambda u=uno: self._uno(".uno:" + u))
        menu("Format", [self.a_character, self.a_paragraph, self.a_list_dialog, self.a_columns, None, self.a_bold, self.a_italic, self.a_under, self.a_strike, self.a_shadow, self.a_super, self.a_sub,
                        self.a_grow, self.a_shrink])
        case = m.addMenu("Change Case")
        for text, uno in (("Sentence case", "ChangeCaseToSentenceCase"), ("lower case", "ChangeCaseToLower"), ("UPPER CASE", "ChangeCaseToUpper"), ("Capitalize Every Word", "ChangeCaseToTitleCase")):
            case.addAction(text, lambda u=uno: self._uno(".uno:" + u))
        self._put(m, [None, self.a_left, self.a_centre, self.a_right, self.a_justify])
        self._fill_spacing(m.addMenu("Line Spacing"))
        self._put(m, [self.a_bullets, self.a_numbers, self.a_demote, self.a_promote, None, self.a_clear])
        self.arrange_menu = menu("Arrange", [self.a_position, self.a_area, self.a_line, self.a_describe, None])
        self._fill_arrange(m)
        self.table_menu = m.addMenu("Table")
        self._put(self.table_menu, self._table_actions)
        menu("Show", [self.a_present, self.a_present_here, self.a_rehearse, None, self.a_transitions, self.a_animations])
        m.addAction(self._act("Loop and Other Show Settings…", uno=".uno:PresentationDialog"))
        m.addAction("Keys While Presenting", self.show_keys)
        menu("Tools", [self.a_check, self.a_spell, self.a_thesaurus, None, self.a_assistant])
        link = m.addMenu("Phosphor Link")
        link.addAction(self.a_link_phosphor)
        link.addAction("How It Works…", self.show_howto)
        link.addAction("What Was Changed…", self.show_journal)
        menu("Help", [self.a_command])
        m.addAction("Coming from Another Program…", self.show_switching)
        if updates.from_package():
            m.addAction("Check for Updates…", self.check_updates)
        m.addAction("About Phosphor Show", self.about)

    def _fill_layouts(self, menu: QMenu, new: bool) -> QMenu:
        for key, (text, *_ ) in LAYOUTS.items():
            menu.addAction(text, (lambda k=key: self.add_slide(k)) if new else (lambda k=key: self.set_layout(k)))
        return menu

    def _fill_shapes(self, menu: QMenu) -> QMenu:
        for group, shapes in SHAPES.items():
            sub = menu.addMenu(group)
            for name, command in shapes.items():
                sub.addAction(name, lambda c=command: self._uno(".uno:" + c))
        sub = menu.addMenu("Lines and connectors")
        for name, command in LINES.items():
            sub.addAction(name, lambda c=command: self._uno(".uno:" + c))
        return menu

    def _fill_spacing(self, menu: QMenu) -> QMenu:
        for text, uno in (("Single", "SpacePara1"), ("1.5", "SpacePara15"), ("Double", "SpacePara2")):
            menu.addAction(text, lambda u=uno: self._uno(".uno:" + u))
        menu.addSeparator()
        menu.addAction("More Space Between Points", lambda: self._uno(".uno:ParaspaceIncrease"))
        menu.addAction("Less Space Between Points", lambda: self._uno(".uno:ParaspaceDecrease"))
        menu.addSeparator()
        menu.addAction("Exact…", lambda: self._uno(".uno:ParagraphDialog"))
        return menu

    def _fill_arrange(self, menu: QMenu) -> None:
        def sub(name, entries):
            into = menu.addMenu(name)
            for e in entries:
                if e is None:
                    into.addSeparator()
                else:
                    a = into.addAction(e[0], lambda u=e[1]: self._uno(".uno:" + u))
                    self._object_actions.append(a)
        sub("Order", [("To the Front", "BringToFront"), ("Forward", "Forward"), ("Backward", "Backward"), ("To the Back", "SendToBack")])
        sub("Align", [("Left", "ObjectAlignLeft"), ("Centre", "AlignCenter"), ("Right", "ObjectAlignRight"), None, ("Top", "AlignUp"), ("Middle", "AlignMiddle"), ("Bottom", "AlignDown")])
        sub("Space Evenly", [("Across", "DistributeHorzDistance"), ("Down", "DistributeVertDistance")])
        sub("Turn and Flip", [("Turn Right 90°", "RotateRight"), ("Turn Left 90°", "RotateLeft"), None, ("Flip Across", "FlipHorizontal"), ("Flip Upside Down", "FlipVertical")])
        self._put(menu, [self.a_group, self.a_ungroup, None, self.a_crop])
        self._object_actions.append(self.a_crop)

    def _colour_picker(self, menu: QMenu, colours, none: str, choose, more) -> QMenu:
        body = QWidget()
        grid = QGridLayout(body)
        grid.setContentsMargins(8, 6, 8, 6)
        grid.setSpacing(4)
        for i, (name, rgb) in enumerate(colours):
            b = QPushButton()
            b.setFixedSize(24, 24)
            b.setToolTip(name)
            b.setAccessibleName(name)
            b.setStyleSheet(f"background: #{rgb}; border: 1px solid {theme.BTN_EDGE}; border-radius: 4px; padding: 0;")
            b.clicked.connect(lambda _=False, v=rgb: (self._close_menus(), choose(int(v, 16))))
            grid.addWidget(b, i // 5, i % 5)
        menu.addAction(none, lambda: choose(-1))
        act = QWidgetAction(menu)
        act.setDefaultWidget(body)
        menu.addAction(act)
        menu.addAction("More…", more)
        return menu

    @staticmethod
    def _close_menus() -> None:
        from PySide6.QtWidgets import QApplication
        while QApplication.activePopupWidget():
            QApplication.activePopupWidget().close()

    def _colour_button(self, icon: str, tip: str, menu: QMenu, attr: str, repeat) -> QToolButton:
        """Click to use the last colour again, the arrow to pick another."""
        b = QToolButton()
        b.setPopupMode(QToolButton.MenuButtonPopup)
        b.setMenu(menu)
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        b.clicked.connect(repeat)
        setattr(self, attr, b)
        b.icon_name = icon
        return b

    def _tint(self, button: QToolButton, rgb: int) -> None:
        pm = QPixmap(36, 36)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        qta.icon(button.icon_name, color=theme.LABEL).paint(p, 4, 0, 28, 28)
        p.fillRect(4, 29, 28, 6, QColor(rgb) if rgb >= 0 else QColor(theme.DIM))
        p.end()
        button.setIcon(QIcon(pm))

    def _row(self, name: str) -> QToolBar:
        tb = QToolBar(name, self)
        tb.setMovable(False)
        tb.setIconSize(QSize(18, 18))
        tb.setContextMenuPolicy(Qt.PreventContextMenu)
        self.addToolBar(tb)
        return tb

    def _menu_button(self, icon: str, tip: str, menu: QMenu) -> QToolButton:
        b = QToolButton()
        b.setIcon(qta.icon(icon, color=theme.LABEL, color_active=theme.HOVER_FG))
        b.setPopupMode(QToolButton.InstantPopup)
        b.setMenu(menu)
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        return b

    def _build_toolbar(self):
        def put(tb, actions):
            for a in actions:
                tb.addAction(a) if a is not None else tb.addSeparator()
        tb = self._row("Slides")
        put(tb, [self.a_new, self.a_open, self.a_save, self.a_undo, self.a_redo, None])
        slide = QToolButton()
        slide.setDefaultAction(self.a_slide)
        slide.setPopupMode(QToolButton.MenuButtonPopup)
        slide.setMenu(self._fill_layouts(QMenu(self), new=True))
        slide.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        tb.addWidget(slide)
        put(tb, [self.a_design, None, self.a_text, self.a_picture])
        self.shapes_button = self._menu_button("mdi6.shape-outline", "Shapes", self._fill_shapes(QMenu(self)))
        tb.addWidget(self.shapes_button)
        put(tb, [self.a_chart, self.a_table, self.a_link, None, self.a_transitions, self.a_animations, self.a_check, self.a_assistant, self.a_command])
        gap = QWidget()
        gap.setSizePolicy(gap.sizePolicy().Policy.Expanding, gap.sizePolicy().Policy.Preferred)
        gap.setStyleSheet("background: transparent;")
        tb.addWidget(gap)
        play = QToolButton()
        play.setObjectName("go")
        play.setText("Present")
        play.setIcon(qta.icon("ph.play", color=theme.GREEN))
        play.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        play.setPopupMode(QToolButton.MenuButtonPopup)
        play.setToolTip("Present from the start  (F5)")
        play.clicked.connect(lambda: self.present(0))
        menu = QMenu(self)
        self._put(menu, [self.a_present, self.a_present_here, self.a_rehearse])
        play.setMenu(menu)
        tb.addWidget(play)

        self.addToolBarBreak()
        tb = self._row("Formatting")
        self.font_box = FontBox()
        self.font_box.setFixedWidth(190)
        self.font_box.setToolTip("Font")
        self.font_box.setAccessibleName("Font")
        self.font_box.activated.connect(self._apply_font)
        tb.addWidget(self.font_box)
        self.size_box = QComboBox()
        self.size_box.setEditable(True)
        self.size_box.addItems(SIZES)
        self.size_box.setFixedWidth(64)
        self.size_box.setToolTip("Font size")
        self.size_box.setAccessibleName("Font size")
        self.size_box.activated.connect(self._apply_size)
        self.size_box.lineEdit().returnPressed.connect(self._apply_size)
        tb.addWidget(self.size_box)
        tb.addSeparator()
        put(tb, [self.a_bold, self.a_italic, self.a_under, self.a_strike])
        self._ink, self._fill, self._edge = 0xE03131, 0x339AF0, 0xFFFFFF
        inks = self._colour_picker(QMenu(self), COLOURS, "Automatic", self._set_ink, lambda: self._uno(".uno:FontDialog"))
        tb.addWidget(self._colour_button("mdi6.format-color-text", "Text colour", inks, "ink_button", lambda: self._set_ink(self._ink)))
        self._tint(self.ink_button, self._ink)
        put(tb, [None, self.a_left, self.a_centre, self.a_right])
        tb.addWidget(self._menu_button("mdi6.format-line-spacing", "Line spacing", self._fill_spacing(QMenu(self))))
        put(tb, [self.a_bullets, self.a_numbers, self.a_promote, self.a_demote, None])
        fills = self._colour_picker(QMenu(self), COLOURS, "None", self._set_fill, lambda: self._uno(".uno:FormatArea"))
        tb.addWidget(self._colour_button("ph.paint-bucket", "Fill colour of the object", fills, "fill_button", lambda: self._set_fill(self._fill)))
        self._tint(self.fill_button, self._fill)
        edges = self._colour_picker(QMenu(self), COLOURS, "None", self._set_edge, lambda: self._uno(".uno:FormatLine"))
        tb.addWidget(self._colour_button("ph.pencil-line", "Line colour of the object", edges, "edge_button", lambda: self._set_edge(self._edge)))
        self._tint(self.edge_button, self._edge)
        order = QMenu(self)
        self._put(order, [self.a_position, None])
        for name in ("Order", "Align", "Space Evenly", "Turn and Flip"):
            order.addMenu(next(a.menu() for a in self.arrange_menu.actions() if a.menu() and a.text() == name))
        self._put(order, [self.a_group, self.a_ungroup])
        tb.addWidget(self._menu_button("ph.stack", "Arrange", order))
        put(tb, [self.a_painter, self.a_clear])
        for w in (self.font_box, self.size_box):
            w.setFocusPolicy(Qt.ClickFocus)

    def _build_status(self):
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.slide_label, self.tip_label = QLabel("Slide 1 of 1"), QLabel("")
        sb.addWidget(self.slide_label)
        sb.addWidget(self.tip_label, 1)
        self.link_label = QLabel("")
        sb.addPermanentWidget(self.link_label)
        self.zoom_label = QLabel("100%")
        self.zoom_slider = QSlider(Qt.Horizontal)
        self.zoom_slider.setRange(10, 300)
        self.zoom_slider.setFixedWidth(120)
        self.zoom_slider.setFocusPolicy(Qt.NoFocus)
        self.zoom_slider.setAccessibleName("Zoom")
        self.zoom_slider.valueChanged.connect(lambda v: self._zoom_to(v / 100))
        sb.addPermanentWidget(self.zoom_slider)
        sb.addPermanentWidget(self.zoom_label)

    # ---- engine commands ------------------------------------------------------------

    @property
    def doc(self) -> lok.Document | None:
        return self.deck.doc if self.deck else None

    def _uno(self, command: str, args: str | None = None) -> None:
        if self.deck and not self._syncing:
            self.doc.command(command, args)
            self.canvas.setFocus()

    def _apply_font(self) -> None:
        self._uno(".uno:CharFontName", json.dumps({"CharFontName.FamilyName": {"type": "string", "value": self.font_box.currentText()}}))

    def _apply_size(self) -> None:
        try:
            size = float(self.size_box.currentText().replace(",", "."))
        except ValueError:
            return
        if 1 <= size <= 999:
            self._uno(".uno:FontHeight", json.dumps({"FontHeight.Height": {"type": "float", "value": f"{size:g}"}}))

    def _set_ink(self, rgb: int) -> None:
        if rgb >= 0:
            self._ink = rgb
            self._tint(self.ink_button, rgb)
        self._uno(".uno:Color", _args(Color=rgb))

    def _set_fill(self, rgb: int) -> None:
        if rgb < 0:
            return self._uno(".uno:FillStyle", json.dumps({"FillStyle": {"type": "string", "value": "NONE"}}))
        self._fill = rgb
        self._tint(self.fill_button, rgb)
        self._uno(".uno:FillColor", json.dumps({"FillColor": {"type": "string", "value": f"{rgb:06X}"}}))

    def _set_edge(self, rgb: int) -> None:
        if rgb < 0:
            return self._uno(".uno:XLineStyle", json.dumps({"XLineStyle": {"type": "string", "value": "NONE"}}))
        self._edge = rgb
        self._tint(self.edge_button, rgb)
        self._uno(".uno:XLineColor", json.dumps({"XLineColor": {"type": "string", "value": f"{rgb:06X}"}}))

    def work(self, job, said: str = ""):
        """Run a deck job that takes several engine steps: the slide view holds still meanwhile."""
        if not self.deck:
            return None
        self._safety_copy()                 # several engine steps in a row: never risk unsaved work on them
        self.canvas.pause()
        self._busy += 1
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            return job()
        except (RuntimeError, OSError, ValueError) as e:
            QApplication.restoreOverrideCursor()
            QApplication.setOverrideCursor(Qt.ArrowCursor)
            QMessageBox.warning(self, APP_NAME, (said + "\n\n" if said else "") + str(e))
            return None
        finally:
            self.deck.finish()
            self._busy -= 1
            QApplication.restoreOverrideCursor()
            self._touched()
            self.canvas.reset()
            self.canvas.resume()
            self._refresh_slides()

    # ---- slides ---------------------------------------------------------------------

    def go(self, n: int) -> None:
        if not self.deck or not 0 <= n < self.deck.count():
            return
        if n != self.doc.part():
            self.keep_notes()
            self.doc.key(0, 1281)
            self.deck.go(n)
            self.canvas.reset()
        self._show_slide()

    def _show_slide(self) -> None:
        """Everything around the slide that depends on which one it is."""
        n, count = self.doc.part(), self.deck.count()
        for w in (self.slides, self.sorter):
            w.show_current(n)
        self.slide_label.setText(f"Slide {n + 1} of {count}")
        self.a_hide.setChecked(self.deck.hidden(n))
        self.a_delete_slide.setEnabled(count > 1)
        self._load_notes()

    def _refresh_slides(self) -> None:
        if self.deck and not self._busy:
            self.slides.refresh()
            self.sorter.refresh()
            self._show_slide()

    def _slide_touched(self, n: int) -> None:
        for w in (self.slides, self.sorter):
            w.touch(n)
        if self.deck and self.slides.count() != self.deck.count():
            self._list_timer.start()

    def _chosen(self) -> list[int]:
        rows = (self.sorter if self.middle.currentIndex() else self.slides).chosen()
        return rows or [self.doc.part()]

    def add_slide(self, layout: str = "content") -> None:
        self.keep_notes()
        at = self.doc.part()
        self.work(lambda: self.deck.add_slide(at, layout), "The slide could not be added.")
        self.canvas.setFocus()

    def set_layout(self, layout: str) -> None:
        self.work(lambda: self.deck.set_layout(self.doc.part(), layout))

    def duplicate_slides(self) -> None:
        self.keep_notes()
        self.work(lambda: [self.deck.duplicate(n) for n in reversed(self._chosen())])

    def delete_slides(self) -> None:
        rows = self._chosen()
        if len(rows) >= self.deck.count():
            rows = rows[1:]             # a deck keeps at least one
        self._notes_dirty = False
        self.work(lambda: [self.deck.delete(n) for n in reversed(rows)])

    def hide_slides(self, hidden: bool) -> None:
        at = self.doc.part()
        self.work(lambda: ([self.deck.hide(n, hidden) for n in self._chosen()], self.deck.go(at)))

    def rename_slide(self) -> None:
        n = self.doc.part()
        name, ok = QInputDialog.getText(self, "Rename slide", "Name (used in links and the slide list):", text=self.doc.part_name(n))
        if ok and name.strip():
            self.work(lambda: self.deck.rename(n, name.strip()))

    def _shift_slide(self, by: int) -> None:
        n = self.doc.part()
        if 0 <= n + by < self.deck.count():
            self.keep_notes()
            self.work(lambda: self.deck.move(n, n + by))

    def _move_slides(self, rows: list[int], before: int) -> None:
        if not rows or before in rows and len(rows) == 1:
            return
        self.keep_notes()

        def job():
            ids = self.deck.ids()
            stay = [h for i, h in enumerate(ids) if i not in rows]
            place = sum(1 for i in range(min(before, len(ids))) if i not in rows)
            wanted = stay[:place] + [ids[r] for r in rows] + stay[place:]
            for to, h in enumerate(wanted):
                self.deck.move(self.deck.ids().index(h), to)
            self.deck.go(wanted.index(ids[rows[0]]))
        self.work(job)

    def insert_deck(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Slides from another file", self._folder(), OPEN_FILTER)
        if path:
            self.keep_notes()
            at = self.doc.part()
            self.work(lambda: self.deck.insert_deck(path, at), f"The slides of {Path(path).name} could not be added.")
            self._read_notes()

    def change_design(self) -> None:
        ask = makers.ChooseDesign(self)
        if ask.exec():
            self.keep_notes()
            self.work(lambda: self.deck.apply_design(ask.result_design()), "The design could not be changed.")

    def slide_size(self) -> None:
        names = list(SLIDE_SIZES)
        w, h = (round(v * 2540 / 1440) for v in self.doc.size())
        now = next((i for i, s in enumerate(SLIDE_SIZES.values()) if abs(s[0] / s[1] - w / h) < .01), 0)
        name, ok = QInputDialog.getItem(self, "Slide size", "Size. Text and pictures stay where they are, so look through the slides afterwards.", names, now, False)
        if ok:
            self.work(lambda: self.deck.set_size(*SLIDE_SIZES[name]))

    def _master_view(self, on: bool) -> None:
        """The masters are edited like slides, in the same place."""
        self.keep_notes()
        self.doc.command(".uno:SlideMasterPage" if on else ".uno:NormalMultiPaneGUI")
        self.doc.settle()
        self.canvas.reset()
        self.slides.setEnabled(not on)
        self.notes.setEnabled(not on)
        self.tip_label.setText("You are editing the master. What you change here changes every slide that uses it. Slide, Edit the Master Slides goes back." if on else "")

    def _slide_menu(self, at) -> None:
        m = QMenu(self)
        m.setAttribute(Qt.WA_DeleteOnClose)
        self._put(m, [self.a_slide])
        self._fill_layouts(m.addMenu("Change Layout"), new=False)
        self._put(m, [None, self.a_duplicate, self.a_delete_slide, self.a_hide, self.a_rename, None, self.a_transitions, self.a_present_here])
        m.popup(at)

    def eventFilter(self, watched, event) -> bool:
        kind = event.type()
        if watched in (self.slides, self.sorter) and kind == event.Type.KeyPress:
            if event.key() == Qt.Key_Delete:
                self.delete_slides()
                return True
            if event.key() in (Qt.Key_Return, Qt.Key_Enter) and watched is self.slides:
                self.add_slide()
                return True
        if watched is self.notes and kind == event.Type.FocusOut:
            QTimer.singleShot(0, self.keep_notes)
        return super().eventFilter(watched, event)

    # ---- notes ----------------------------------------------------------------------

    def _read_notes(self) -> None:
        """Once per opened deck: the engine only gives notes without their line breaks otherwise."""
        try:
            self._notes = dict(zip(self.deck.ids(), (s.notes for s in self.deck.read().slides)))
        except (RuntimeError, OSError, ValueError):
            self._notes = {}
        self._load_notes()

    def _load_notes(self) -> None:
        if self._notes_dirty:
            return
        text = self._notes.get(self.deck.ids()[self.doc.part()], "")
        if text != self.notes.toPlainText():
            self._syncing = True
            self.notes.setPlainText(text)
            self._syncing = False
        self._notes_of = self.deck.ids()[self.doc.part()]

    _notes_of = -1

    def _notes_typed(self) -> None:
        if not self._syncing:
            self._notes_dirty = True
            self._modified = True
            self._touched()
            self._retitle()

    def keep_notes(self) -> None:
        """Write typed notes into the deck. Runs before anything that leaves the slide or reads the deck."""
        if not self._notes_dirty or not self.deck or self._busy:
            return
        self._notes_dirty = False
        text, ids = self.notes.toPlainText(), self.deck.ids()
        if self._notes_of not in ids:
            return
        self._notes[self._notes_of] = text
        n, back = ids.index(self._notes_of), self.doc.part()
        self.canvas.pause()
        self._busy += 1
        try:
            if not self.deck.set_notes(n, text):
                self._notes_dirty = True
                QMessageBox.warning(self, APP_NAME, "The notes of this slide could not be stored. They are still in the box below the slide; copy them to be safe.")
            self.deck.go(back)
        finally:
            self._busy -= 1
            self.canvas.reset()
            self.canvas.resume()

    def _toggle_notes(self, on: bool) -> None:
        self.keep_notes()
        self.notes.setVisible(on)
        self.settings["notes"] = on
        self._keep_settings()

    # ---- putting things in ----------------------------------------------------------

    def insert_picture(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Picture", self._folder(), PICTURES)
        for path in paths:
            self._add_picture(path)

    def _add_picture(self, path: str) -> None:
        self._uno(".uno:InsertGraphic", _args(FileName=Path(path).as_uri(), AsLink=False))

    def insert_media(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Sound or video", self._folder(), "Sound and video (*.mp4 *.webm *.mkv *.mov *.mp3 *.ogg *.oga *.ogv *.wav *.flac *.m4a);;All files (*)")
        if path:
            self._uno(".uno:InsertAVMedia", _args(URL=Path(path).as_uri(), IsLink=False))
            self.tip_label.setText("The file is in the deck. Show's own slideshow displays its first picture; it doesn't play sound or video yet.")

    def insert_chart(self) -> None:
        ask = makers.ChartWindow(parent=self)
        if ask.exec():
            n = self.doc.part()
            self.work(lambda: self.deck.add_chart(n, ask.spec()), "The chart could not be added.")

    def insert_table(self) -> None:
        ask = makers.TableWindow(self)
        if ask.exec():
            n = self.doc.part()
            self.work(lambda: self.deck.add_table(n, ask.grid.rows(), ask.header.isChecked()), "The table could not be added.")

    def _open_object(self, said: dict) -> None:
        """Double-click on something that text can't go into."""
        if said.get("type") == 22:
            return self._uno(".uno:TransformDialog")
        n, index = self.doc.part(), said.get("OrdNum", -1)
        content = self.deck.read(charts=True)
        items = content.slides[n].items
        it = items[index] if 0 <= index < len(items) else None
        spec = content.charts.get(it.ref) if it else None
        if not spec or not spec.get("rows") or spec["kind"] not in makers.objects.CHART_KINDS:
            self.tip_label.setText("Show can't edit what is inside this object. It stays as it is.")
            return
        ask = makers.ChartWindow({**spec, "ref": it.ref}, self)
        if not ask.exec():
            return

        def job():
            new = {**ask.spec(), "legend": spec.get("legend", True)}
            if self.deck.select(n, index):
                self.doc.key(0, 1286)
                self.doc.settle()
                self.deck.add_chart(n, new, (it.x, it.y, it.w, it.h))
        self.work(job, "The chart could not be updated.")

    def add_comment(self) -> None:
        text, ok = QInputDialog.getMultiLineText(self, "Comment", "Your remark on this slide:")
        if ok and text.strip():
            self._uno(".uno:InsertAnnotation", _args(Text=text.strip()))

    def _dropped(self, paths: list[str]) -> None:
        for path in paths:
            low = path.lower()
            if low.endswith(PICTURE_ENDS):
                self._add_picture(path)
            elif len(paths) == 1 and self._may_discard():
                self.open_path(path)

    def show_outline(self) -> None:
        self.keep_notes()
        ask = makers.OutlineWindow(outline.write(self.deck.read()), parent=self)
        if ask.exec():
            at = self.doc.part()
            self.work(lambda: self.deck.add_outline(ask.slides(), at), "The outline could not be turned into slides.")
            self._read_notes()

    # ---- what is selected -----------------------------------------------------------

    def _follow_object(self, said) -> None:
        on = said is not None
        for a in self._object_actions:
            a.setEnabled(on)
        self.table_menu.setEnabled(bool(on and said.get("type") == 35))
        if on and said.get("type") == 23:
            self.tip_label.setText("Double-click a chart to change its numbers.")
        elif not self.a_master.isChecked():
            self.tip_label.setText("")

    def _context_menu(self, menu: QMenu) -> None:
        said = self.canvas.object
        menu.addSeparator()
        if said is None:
            return self._put(menu, [self.a_slide, self.a_properties_panel, self.a_design])
        if said.get("type") == 35:
            self._put(menu.addMenu("Table"), self._table_actions)
        for a in self.arrange_menu.actions():
            if a.menu() and a.text() == "Order":
                menu.addMenu(a.menu())
        self._put(menu, [self.a_animations, self.a_link, None, self.a_position, self.a_area, self.a_line, self.a_describe])

    def _on_dialog(self, payload: str) -> None:
        try:
            m = json.loads(payload)
        except ValueError:
            return
        if m.get("jsontype") not in ("sidebar", "notebookbar"):
            return self.dialogs.handle(payload)
        self.deck.note_panel(m)
        if not self.engine_area.isVisible():
            self._panel_stale = True
            if m.get("children") and not m.get("action"):
                self._panel_message = m
            return
        self._panel_change(m)

    _panel_message: dict | None = None
    _panel_stale = False

    def _panel_change(self, m: dict) -> None:
        if m.get("children") is not None and not m.get("action"):
            parts = visible_panels(m)
            if parts:
                self.panel = EnginePanel(parts, self._panel_send)
                self.engine_area.setWidget(self.panel)
        elif self.panel and m.get("action") == "update" and m.get("control"):
            self.panel.update_control(m["control"])
        elif self.panel and m.get("action") == "action" and m.get("data"):
            self.panel.action(m["data"])

    def _panel_send(self, window: str, args: dict) -> None:
        if self.deck:
            self.doc.dialog(window, args)

    def engine_panel(self, which: str) -> None:
        """The engine's own panel for the slide, its change or its animations, drawn here."""
        titles = {"properties": "Slide", "transitions": "Slide Changes", "animations": "Animations"}
        self.show_side(titles[which], self.engine_area)
        if self.deck.panel == which and self.panel and not self._panel_stale:
            return
        self._panel_stale = False
        self.canvas.drain()
        picked = (self.canvas.object or {}).get("OrdNum", -1)
        if self.deck.panel == which:            # its description was thrown away: have it told again
            self.deck.open_panel("transitions" if which == "properties" else "properties")
        self.deck.open_panel(which)
        self.canvas.drain()
        self.canvas.pause()
        self.deck.point_panel(picked)
        self.canvas.resume()
        self.canvas.drain()

    def show_side(self, title: str, what: QWidget) -> None:
        self.side_title.setText(title)
        self.side_stack.setCurrentWidget(what)
        self.side.show()

    def close_side(self) -> None:
        self.side.hide()
        self._panel_stale = True
        self._slide_touched(-1)
        self.canvas.setFocus()

    # ---- what the engine reports ----------------------------------------------------

    def _on_engine(self, kind: int, payload: str) -> None:
        if kind in (lok.SEARCH_NOT_FOUND, lok.SEARCH_RESULT):
            self.find_bar.on_event(kind, payload)
        elif kind == lok.SET_PART:
            nums = [int(v) for v in payload.replace(",", " ").split() if v.isdigit()]
            if nums and not self._busy:
                self.canvas.reset()
                self._list_timer.start()

    def _on_state(self, name: str, value: str) -> None:
        self._syncing = True
        try:
            if name in self._checks:
                self._checks[name].setChecked(value == "true")
            elif name == ".uno:CharFontName" and value:
                self.font_box.show_font(value)
            elif name == ".uno:FontHeight" and value:
                size = value.split()[0]
                size = size.rstrip("0").rstrip(".") if "." in size else size
                self.size_box.setEditText("" if size == "0" else size)     # 0: mixed sizes
            elif name == ".uno:PageStatus":
                self._list_timer.start()
            elif name == ".uno:ModifiedStatus":
                # Recovered work counts as unsaved until it is saved, whatever the engine thinks.
                self._modified = value == "true" or self._leftover is not None or self._notes_dirty
                self._retitle()
            elif name in (".uno:Undo", ".uno:Redo"):
                (self.a_undo if name.endswith("Undo") else self.a_redo).setEnabled(value != "disabled")
        finally:
            self._syncing = False

    # ---- view -----------------------------------------------------------------------

    def _show_sorter(self, on: bool) -> None:
        self.keep_notes()
        self.middle.setCurrentIndex(int(on))
        self.slides.setVisible(not on)
        (self.sorter if on else self.canvas).setFocus()

    def _toggle_grid(self, on: bool) -> None:
        self.canvas.grid = on
        self.canvas.viewport().update()

    def _fit(self) -> None:
        self.canvas.fit_slide()
        self._show_zoom()

    def _zoom_to(self, zoom: float) -> None:
        self.canvas.set_zoom(zoom)
        self._show_zoom()

    def _show_zoom(self) -> None:
        pct = round(self.canvas.zoom * 100)
        self.zoom_label.setText(f"{pct}%")
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(pct)
        self.zoom_slider.blockSignals(False)

    def _retitle(self) -> None:
        name = "Untitled" if not self.deck or self.doc.untitled else self.doc.path.name
        self.setWindowTitle(f"{'• ' if self._modified else ''}{name} — {APP_NAME}")

    # ---- the slideshow --------------------------------------------------------------

    def _spelling_marks(self, on: bool) -> None:
        """The red lines under words are painted into the slide, so they go away before anyone else sees it."""
        if self.a_spell.isChecked() != on:
            self.doc.command(".uno:SpellOnline")
            self.doc.settle()
            self.doc.wait_for(lambda k, p: True if k == lok.STATE_CHANGED and p.startswith(".uno:SpellOnline=") else None, 1)
            self.canvas.drain()

    def present(self, first: int = 0) -> None:
        if self.session or not self.deck:
            return
        self._start_session(first)

    def rehearse(self) -> None:
        ask = present.StartShow(True, self.settings["target_minutes"], self)
        if ask.exec():
            self.settings["target_minutes"] = ask.minutes.value()
            self._keep_settings()
            self._start_session(0, rehearsal=True, target=ask.minutes.value())

    def _start_session(self, first: int, rehearsal: bool = False, target: int = 0) -> None:
        if self.a_master.isChecked():
            self.a_master.setChecked(False)
            self._master_view(False)
        self.keep_notes()
        self.doc.key(0, 1281)
        self.doc.settle()
        self._marks = self.a_spell.isChecked()
        self._spelling_marks(False)
        self.canvas.pause()
        notes = {i: self._notes.get(h, "") for i, h in enumerate(self.deck.ids())}
        try:
            self.session = present.Session(self.deck, first, notes, self, rehearsal, target)
        except RuntimeError as e:
            self.canvas.resume()
            self._spelling_marks(self._marks)
            QMessageBox.information(self, APP_NAME, str(e))
            return
        self.session.finished.connect(self._show_over)

    def _show_over(self) -> None:
        session, self.session = self.session, None
        self.canvas.resume()
        self._spelling_marks(self._marks)
        self.go(session.show_.index)
        if self.engine_area.isVisible():
            self.deck.point_panel()
        self.activateWindow()
        self.canvas.setFocus()
        if session.show_.rehearsal:
            present.RehearsalReport(session.show_, [s.title for s in self.deck.read().slides], self).exec()
        session.deleteLater()

    def show_keys(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("Keys while presenting")
        box.setText("<table cellspacing=6>" + "".join(f"<tr><td>{a}</td><td>&nbsp;&nbsp;<b>{b}</b></td></tr>" for a, b in present.KEYS) + "</table>")
        box.exec()

    # ---- checks and help ------------------------------------------------------------

    def check(self) -> None:
        self.keep_notes()
        have = {f.lower() for f in QFontDatabase.families()}
        self.checks.show_findings(checks.check(self.deck.read(), have), self.deck.count())
        self.show_side("Can the back row read it?", self.checks)

    def _go_to_finding(self, slide: int, item: int) -> None:
        self.go(slide)
        if item >= 0:
            self.canvas.pause()
            self.deck.select(slide, item)
            self.canvas.resume()
            self.canvas.setFocus()

    def _commands(self) -> list[tuple]:
        """Every menu entry, with the other words people know it by."""
        extra = {getattr(self, action): f"{about} {words}" for action, about, words in PLACES.values()}
        out, seen = [], set()

        def walk(menu, path):
            for a in menu.actions():
                if a.menu():
                    walk(a.menu(), path + [a.text()])
                elif a.text() and a.isEnabled() and id(a) not in seen:
                    seen.add(id(a))
                    out.append((a.text(), " › ".join(path), " ".join(path) + " " + extra.get(a, ""), a.trigger))
        for top in self.menuBar().actions():
            walk(top.menu(), [top.text()])
        return out

    def find_command(self) -> None:
        ask = helper.FindCommand(self._commands(), self)
        if ask.exec() and ask.chosen:
            QTimer.singleShot(0, ask.chosen)

    def show_place(self, place: str) -> str:
        """Open what a model (or the help) points at. Only opens; never changes the deck."""
        action, about, _ = PLACES[place]
        a: QAction = getattr(self, action)
        quiet = {"a_properties_panel", "a_transitions", "a_animations", "a_check", "a_assistant", "a_find", "a_footer", "a_position"}
        if action in quiet:
            a.trigger()
        else:
            where = next((path for text, path, _, run in self._commands() if run == a.trigger), "")
            self.tip_label.setText(f"{a.text().rstrip('…')}: in the menu {where}. {about}" if where else about)
        return about

    def show_switching(self) -> None:
        rows = (("Slide Master, theme builder", "Slide, Edit the Master Slides"), ("Theme, template, designer", "Design, in the top row"), ("Transitions, motion between slides", "Slide Changes"),
                ("Animation pane, motion", "Animations"), ("Slide sorter, grid view", "View, All Slides at Once"), ("Presenter view", "opens by itself with a second screen"),
                ("Selection of layouts", "the arrow beside New Slide"), ("Format Painter, paint format", "the brush in the second row"), ("Accessibility checker", "Check for the Back Row"),
                ("Speaker notes", "the box below the slide"), ("Import from a document", "View, Outline"), ("Share, download as", "File, Save As or Export"))
        QMessageBox.information(self, "Coming from another program", "<p>Your .pptx and .odp files open as they are, and Save keeps their kind. From Google Slides: File, Download, .pptx, and open that.</p><table cellspacing=6>"
                                + "".join(f"<tr><td>{a}</td><td>&nbsp;&nbsp;<b>{b}</b></td></tr>" for a, b in rows) + "</table><p>Anything else: press Ctrl+/ and type what you want to do.</p>")

    # ---- suggestions from a model ---------------------------------------------------

    def ask_model_file(self) -> str:
        path, _ = QFileDialog.getOpenFileName(self, "Load a model", self.settings["model_folder"] or str(Path.home()), "Models (*.gguf)")
        if path:
            self.settings["model_folder"] = str(Path(path).parent)
            self._keep_settings()
        return path

    def review(self, edits: list[dict], source: str, why: str, known: str) -> dict:
        """Show proposed edits and apply what the person ticks. The only way a model's edits get in."""
        self.keep_notes()
        content = self.deck.read(charts=True)
        wrong = plan.validate(plan.tidy(edits), len(content.slides))
        if wrong:
            return {"applied": [], "refused": [], "said": "Nothing was applied. " + " ".join(wrong), "problems": wrong}
        ask = helper.Proposal(edits, content, known + "\n" + tools.deck_text(content, most=1_000_000), source, why, self)
        self.raise_()
        self.activateWindow()
        agreed = bool(ask.exec())
        chosen, refused = (ask.chosen(), ask.left_out()) if agreed else ([], edits)
        applied: list[str] = []
        names = {id(e): plan.describe(e, content) for e in edits}
        if chosen:
            self._notes_dirty = False
            self.work(lambda: plan.apply(self.deck, chosen, lambda i: applied.append(names[id(chosen[i])])), "Not everything could be applied. Undo takes back what was.")
            self._read_notes()
        left = [names[id(e)] for e in refused]
        failed = len(chosen) - len(applied)
        journal.add(source, "" if self.doc.untitled else str(self.doc.path), applied, left)
        said = (f"{len(applied)} applied" if applied else "nothing applied") + (f", {len(left)} turned down" if left else "") + (f", {failed} failed" if failed else "") + "."
        return {"applied": applied, "refused": left, "said": said[0].upper() + said[1:]}

    def _link(self, on: bool, quiet: bool = False) -> None:
        if on and not self.bus:
            try:
                self.bus = bus.Bus(self._from_link)
            except (RuntimeError, OSError) as e:
                self.a_link_phosphor.setChecked(False)
                if not quiet:
                    QMessageBox.warning(self, APP_NAME, f"Phosphor Link could not start: {e}")
                return
        elif not on and self.bus:
            self.bus.close()
            self.bus = None
        if self.settings["link"] != on and not quiet:
            self.settings["link"] = on
            self._keep_settings()
        self.link_label.setText("Phosphor Link on" if on else "")
        self.link_label.setToolTip("Phosphor Local AI on this computer can read this deck and suggest changes. Tools, Phosphor Link switches it off.")

    def _from_link(self, tool: str, args: dict):
        """On the link's thread: hand the question to the window and wait for its answer."""
        box = {"tool": tool, "args": args, "ready": threading.Event()}
        self._ask.arrived.emit(box)
        if not box["ready"].wait(3600 if tool.startswith("propose") else 60):
            raise RuntimeError("Show is busy. Try again in a moment.")
        if "error" in box:
            raise RuntimeError(box["error"])
        return box["result"]

    def _serve(self, box: dict) -> None:
        try:
            box["result"] = self._answer(box["tool"], box["args"])
        except Exception as e:          # goes back to the asker; the window lives on
            box["error"] = str(e) or type(e).__name__
        finally:
            box["ready"].set()

    def _answer(self, tool: str, args: dict):
        if not self.deck:
            raise RuntimeError("No presentation is open in Show.")
        if tool == "status":
            return {"file": "" if self.doc.untitled else self.doc.path.name, "slides": self.deck.count(), "on_screen": self.doc.part() + 1, "unsaved": self._modified,
                    "presenting": self.session is not None}
        if tool == "present":
            action = args.get("action")
            if action not in tools.SHOWS:
                raise ValueError("“action” should be one of: " + ", ".join(tools.SHOWS))
            if action == "start":
                if not self.session:
                    QTimer.singleShot(0, lambda: self.present(self.doc.part()))
                return {"presenting": True}
            if not self.session:
                raise RuntimeError("No slideshow is running.")
            s = self.session.show_
            {"next": s.forward, "previous": s.back, "end": s.end, "black": lambda: s.draw_curtain("black")}[action]()
            return {"presenting": self.session is not None, "slide": s.index + 1, "notes": s.notes.get(s.index, "")}
        if self.session or QApplication.activeModalWidget():
            raise RuntimeError("The user is in the middle of something in Show (a slideshow or an open window). Ask again when they're done.")
        if tool.startswith("propose"):
            answer = self.review(tools.edits_from(tool, args), "Phosphor Local AI", str(args.get("why", ""))[:400], "")
            if answer["refused"] and not answer["applied"]:
                answer["said"] = "The user said no. Don't ask again; ask what they would like instead."
            return answer
        if tool == "show_me":
            if args.get("place") not in PLACES:
                raise ValueError("“place” should be one of: " + ", ".join(PLACES))
            self.raise_()
            return {"shown": self.show_place(args["place"])}
        if tool == "go_to":
            n = args.get("slide")
            if not isinstance(n, int) or not 1 <= n <= self.deck.count():
                raise ValueError(f"“slide” should be 1 to {self.deck.count()}.")
            self.go(n - 1)
            return {"on_screen": n}
        self.keep_notes()
        return tools.answer(tool, args, self.deck)

    def _text_window(self, title: str, text: str) -> None:
        d = QDialog(self)
        d.setWindowTitle(title)
        d.resize(680, 540)
        box = QVBoxLayout(d)
        view = QPlainTextEdit(text, readOnly=True)
        box.addWidget(view)
        d.exec()

    def show_howto(self) -> None:
        self._text_window("Phosphor Link", tools.guide().split("## Phosphor Show and a local AI")[1].split("## For a local AI")[0].replace("### ", "").replace("**", "").strip())

    def show_journal(self) -> None:
        try:
            lines = [json.loads(x) for x in journal.where().read_text(encoding="utf-8").splitlines()]
        except (OSError, ValueError):
            lines = []
        text = "\n\n".join(f"{x['time'][:16].replace('T', ' ')}  {x['from']}  {Path(x['deck']).name or 'Untitled'}\n" + "\n".join(["  applied: " + a for a in x["applied"]] + ["  turned down: " + r for r in x["refused"]])
                           for x in reversed(lines))
        self._text_window("What models suggested", text or "Nothing yet. Everything a model suggests, and what you did with it, is listed here.")

    # ---- files ----------------------------------------------------------------------

    def _set_deck(self, deck: Deck) -> None:
        old = self.deck
        self.dialogs.close_all()
        self.canvas.set_document(None)
        self._end_safety()
        self.panel, self._panel_message, self._panel_stale = None, None, False
        if self.side_stack.currentWidget() is self.engine_area:
            self.side.hide()
        self.engine_area.setWidget(QWidget())
        if old:
            old.doc.close()
            deck.doc.activate()          # or the engine reports nothing about it until the first key
        self.deck = deck
        self._modified = self._notes_dirty = False
        self._password = None
        for a in (self.a_master, self.a_sorter):
            a.setChecked(False)
        self.slides.setEnabled(True)
        self.notes.setEnabled(True)
        self._show_sorter(False)
        self.canvas.before_paste = deck.finish
        self.canvas.set_document(deck.doc)
        self.canvas.fit_slide()
        self._show_zoom()
        self.slides.set_deck(deck)
        self.sorter.set_deck(deck)
        self._safety = recovery.SafetyCopy(None if deck.doc.untitled else deck.doc.path)
        self._unsaved_since_copy = False
        self._follow_object(None)
        self._read_notes()
        self._show_slide()
        self._retitle()
        self.canvas.setFocus()

    def _may_discard(self) -> bool:
        self.keep_notes()
        if self.deck:
            self.canvas.drain()
        if not self._modified:
            return True
        box = QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        box.setText("Save changes to this presentation?")
        box.setStandardButtons(QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Save)
        choice = box.exec()
        if choice == QMessageBox.Save:
            return self.save()
        return choice == QMessageBox.Discard

    def start_blank(self, design: str | None = None) -> None:
        self._set_deck(Deck.new(design or self.settings["design"]))

    def new_deck(self) -> None:
        ask = makers.NewDeck(self.settings["design"], self.settings["recent"], self)
        if not ask.exec():
            return
        if ask.choice == "open":
            return self.open_dialog()
        if ask.choice not in ("blank", "outline"):
            if self._may_discard():
                self.open_path(ask.choice)
            return
        slides = []
        if ask.choice == "outline":
            text = makers.OutlineWindow(fresh=True, parent=self)
            if not text.exec():
                return
            slides = text.slides()
        if self._may_discard():
            self.start_blank(ask.designs.name())
            if slides:
                self._fill_from(slides)

    def _fill_from(self, slides: list[dict]) -> None:
        self.work(lambda: (self.deck.add_outline(slides), self.deck.go(0)), "The outline could not be turned into slides.")
        self._read_notes()

    def _folder(self) -> str:
        """Where the file windows start: next to the open file, or the chosen folder."""
        if self.deck and not self.doc.untitled:
            return str(self.doc.path.parent)
        chosen = self.settings["save_folder"]
        if chosen and Path(chosen).is_dir():
            return chosen
        return QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or str(Path.home())

    def open_dialog(self) -> None:
        if not self._may_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open", self._folder(), OPEN_FILTER)
        if path:
            self.open_path(path)

    def _fill_recent(self) -> None:
        self.recent_menu.clear()
        for path in self.settings["recent"]:
            if Path(path).is_file():
                self.recent_menu.addAction(Path(path).name.replace("&", "&&"), lambda p=path: self._may_discard() and self.open_path(p)).setToolTip(path)
        if self.recent_menu.isEmpty():
            self.recent_menu.addAction("Nothing yet").setEnabled(False)

    def _remember(self, path: Path) -> None:
        self.settings["recent"] = [str(path), *(p for p in self.settings["recent"] if p != str(path))][:10]
        self._keep_settings()

    def _ask_password(self, name: str, wrong: bool) -> str | None:
        text, ok = QInputDialog.getText(
            self, "Password", ("That password didn't open it. " if wrong else "") + f"Password for {name}:", QLineEdit.Password)
        return text if ok else None

    def open_path(self, path: str) -> bool:
        if path.lower().endswith(OUTLINE_ENDS):
            try:
                slides = outline.parse(Path(path).read_text(encoding="utf-8", errors="replace"))
            except OSError as e:
                QMessageBox.warning(self, APP_NAME, f"Could not open {Path(path).name}: {e.strerror}.")
                return False
            self.start_blank()
            if slides:
                self._fill_from(slides)
            return bool(slides)
        password = None
        while True:
            try:
                doc = lok.Document(path, password)
                break
            except lok.PasswordNeeded:
                password = self._ask_password(Path(path).name, password is not None)
                if password is None:
                    return False
            except lok.EngineError as e:
                QMessageBox.warning(self, APP_NAME, str(e))
                return False
        if not doc.is_presentation():
            doc.close()
            if self.deck:
                self.doc.activate()
            QMessageBox.warning(self, APP_NAME, f"{Path(path).name} isn't a presentation.")
            return False
        self._set_deck(Deck(doc))
        self._password = password
        self._remember(doc.path)
        return True

    # ---- safety copies --------------------------------------------------------------

    def _start_safety_timer(self) -> None:
        minutes = self.settings["safety_minutes"]
        self._safety_timer.stop()
        if minutes:
            self._safety_timer.start(minutes * 60_000)

    def _touched(self) -> None:
        self._unsaved_since_copy = True

    def _safety_copy(self) -> None:
        # A password-protected file gets no safety copy: the copy would hold its text in the open.
        if self.deck and self._safety and self._modified and self._unsaved_since_copy and not self._password and not self.dialogs.open and not self.session and not self._busy:
            self.keep_notes()
            if self._safety.write(self.doc):
                self._unsaved_since_copy = False

    def _end_safety(self) -> None:
        """The deck was saved, or closed on purpose: its copies have done their job."""
        if self._leftover:
            shutil.rmtree(self._leftover, ignore_errors=True)
            self._leftover = None
        if self._safety:
            self._safety.remove()
            self._safety = None

    def offer_recovery(self) -> bool:
        """At start: is there work a crashed session left behind?"""
        found = recovery.leftovers()
        if not found:
            return False
        ask = windows.RecoverWindow(found, self)
        ask.exec()
        chosen = found[max(0, ask.index())]
        if ask.choice == "delete":
            shutil.rmtree(chosen["dir"], ignore_errors=True)
        elif ask.choice == "open" and self.open_path(str(chosen["copy"])):
            # Opened as a new, unsaved deck: the original is never overwritten unasked.
            self.settings["recent"] = [p for p in self.settings["recent"] if p != str(chosen["copy"])]
            self._keep_settings()
            self.doc.untitled = True
            self._recovered = Path(chosen["original"]).stem if chosen.get("original") else ""
            self._modified = True
            self._leftover = chosen["dir"]
            self._retitle()
            return True
        return False

    _recovered = ""
    _leftover: Path | None = None

    # ---- printing, exporting, settings ----------------------------------------------

    def print_deck(self) -> None:
        self.keep_notes()
        with tempfile.TemporaryDirectory(prefix="pshow-print-") as d:
            def make(notes: bool) -> str:
                pdf = Path(d, "notes.pdf" if notes else "slides.pdf")
                options = {"ExportNotesPages": {"type": "boolean", "value": "true"}, "ExportOnlyNotesPages": {"type": "boolean", "value": "true"}} if notes else None
                if not pdf.exists() and not self.doc.save_as(pdf, "pdf", options=options):
                    raise RuntimeError("Could not prepare the slides for printing.")
                return str(pdf)
            title = "Untitled" if self.doc.untitled else self.doc.path.name
            try:
                windows.PrintWindow(make, title, self.doc.part() + 1, self).exec()
            except RuntimeError as e:
                QMessageBox.warning(self, APP_NAME, str(e))
        self.canvas.setFocus()

    def export_pdf(self) -> None:
        self.keep_notes()
        ask = windows.PdfOptions(self.deck.count(), self)
        if not ask.exec():
            return
        start = str(Path(self._folder(), "Untitled.pdf")) if self.doc.untitled else str(self.doc.path.with_suffix(".pdf"))
        path, _ = QFileDialog.getSaveFileName(self, "Export as PDF", start, "PDF (*.pdf)")
        if path:
            target = Path(path if path.lower().endswith(".pdf") else path + ".pdf")
            if not self.doc.save_as(target, "pdf", options=ask.options()):
                QMessageBox.warning(self, APP_NAME, f"Could not export {target.name}.")
            else:
                self.tip_label.setText(f"Saved {target.name}.")

    def export_pictures(self) -> None:
        ask = windows.PictureOptions(self.deck.count(), self)
        if not ask.exec():
            return
        folder = QFileDialog.getExistingDirectory(self, "Where to put the pictures", self._folder())
        if not folder:
            return
        stem = "Slide" if self.doc.untitled else self.doc.path.stem
        end = "png" if ask.kind.currentText() == "PNG" else "jpg"
        slides = [self.doc.part()] if ask.which.currentIndex() else range(self.deck.count())
        targets = {n: Path(folder, f"{stem} {n + 1:02d}.{end}") for n in slides}
        there = [t.name for t in targets.values() if t.exists()]
        if there and QMessageBox.question(self, APP_NAME, f"{len(there)} of these pictures are already there ({there[0]}…). Replace them?") != QMessageBox.Yes:
            return
        marks = self.a_spell.isChecked()
        self._spelling_marks(False)
        failed = [t.name for n, t in targets.items() if not slide_image(self.doc, n, ask.width_.value()).convertToFormat(windows.QImage.Format_RGB32).save(str(t), None, 92)]
        self._spelling_marks(marks)
        self.canvas.reset()
        if failed:
            QMessageBox.warning(self, APP_NAME, "Could not write " + ", ".join(failed[:5]) + ".")
        else:
            self.tip_label.setText(f"Saved {len(targets)} picture{'s' if len(targets) != 1 else ''} in {folder}.")

    def _keep_settings(self) -> None:
        try:
            settings.save(self.settings)
        except OSError as e:
            self.tip_label.setText(f"Could not keep the settings: {e.strerror}.")

    def open_settings(self) -> None:
        w = windows.SettingsWindow(self.settings, self)
        if w.exec():
            self.settings = w.result_values()
            self._keep_settings()
            self._start_safety_timer()
            if self.a_spell.isChecked() != self.settings["spelling"]:
                self._uno(".uno:SpellOnline")          # it only knows how to flip

    def save(self) -> bool:
        if not self.deck:
            return False
        ext = self.doc.path.suffix.lstrip(".").lower()
        if self.doc.untitled or ext not in (*SAVE_FILTERS.values(), "fodp"):
            return self.save_as()
        return self._write(self.doc.path, ext)

    def save_as(self) -> bool:
        if not self.deck:
            return False
        kinds = SAVE_FILTERS.values()
        if self.doc.untitled:
            first = next((s for s in [self._recovered, *(x.title for x in self.deck.read().slides[:1])] if s), "Untitled")
            start = Path(self._folder(), "".join(c for c in first if c not in '/\\:*?"<>|\n').strip()[:60] or "Untitled").with_suffix("") .as_posix() + ".odp"
        else:
            start = str(self.doc.path if self.doc.path.suffix.lstrip(".").lower() in kinds else self.doc.path.with_suffix(".odp"))
        now = Path(start).suffix.lstrip(".").lower()
        path, chosen = QFileDialog.getSaveFileName(self, "Save As", start, ";;".join(SAVE_FILTERS), next(k for k, v in SAVE_FILTERS.items() if v == now))
        if not path:
            return False
        ext, target = SAVE_FILTERS.get(chosen, "odp"), Path(path)
        typed = target.suffix.lstrip(".").lower()
        if typed in kinds and (typed == ext or typed != now):
            ext = typed
        elif typed in kinds:                    # the name still has the old ending: the list decides
            target = target.with_suffix("." + ext)
            if target.exists() and QMessageBox.question(self, APP_NAME, f"{target.name} is already there. Replace it?") != QMessageBox.Yes:
                return False
        else:
            target = target.with_name(target.name + "." + ext)
        return self._write(target, ext)

    def _write(self, target: Path, ext: str) -> bool:
        self.keep_notes()
        if self._password and not self._confirm_open_text(target):
            return False
        if not self.doc.untitled and target.resolve() == self.doc.path and target.exists() and target.stat().st_mtime_ns != self.doc.stamp:
            if QMessageBox.question(self, APP_NAME, f"{target.name} was changed by another program since you opened it. Replace it with what you have here?") != QMessageBox.Yes:
                return False
        # Written beside the target first: a full disk or a crash never costs the file that was there.
        fresh = target.with_name(f".{target.name}.{os.getpid()}.part.{ext}")
        ok = self.doc.save_as(fresh, ext, take_ownership=True)
        try:
            if ok and fresh.stat().st_size:
                if target.exists():
                    shutil.copymode(target, fresh)
                os.replace(fresh, target.resolve() if target.is_symlink() else target)
            else:
                ok = False
        except OSError:
            ok = False
        finally:
            fresh.unlink(missing_ok=True)
        if not ok:
            QMessageBox.warning(self, APP_NAME, f"Could not save {target.name}. What was there before is unchanged.")
            return False
        self.doc.path = target.resolve()
        self.doc.stamp = self.doc.path.stat().st_mtime_ns
        self.doc.untitled = False
        self._saved()
        self._remember(self.doc.path)
        return True

    def _saved(self) -> None:
        self.canvas.drain()
        self._modified = False
        self._password = None
        self._recovered = ""
        self._end_safety()
        self._safety = recovery.SafetyCopy(self.doc.path)
        self._unsaved_since_copy = False
        self._retitle()
        self.tip_label.setText(f"Saved {self.doc.path.name}.")

    def _confirm_open_text(self, target: Path) -> bool:
        """Show can open a protected file but not yet write one, and must say so."""
        box = QMessageBox(QMessageBox.Warning, APP_NAME, "This file was protected by a password. Show can't put the password back yet.", parent=self)
        box.setInformativeText(f"Saving will write {target.name} without a password, so anyone who has the file can read it.")
        go = box.addButton("Save Without a Password", QMessageBox.AcceptRole)
        box.setDefaultButton(box.addButton(QMessageBox.Cancel))
        box.exec()
        return box.clickedButton() is go

    def check_updates(self) -> None:
        """dnf asks the Phosphor repository; installing is left to GNOME Software."""
        QApplication.setOverrideCursor(Qt.WaitCursor)
        with ThreadPoolExecutor(1) as pool:
            job = pool.submit(updates.newer)
            while not job.done():
                QApplication.processEvents()
                time.sleep(.02)
        QApplication.restoreOverrideCursor()
        try:
            found = job.result()
        except updates.CheckError as e:
            QMessageBox.warning(self, "Updates", f"The check didn't work.\n\n{e}")
            return
        if not found:
            QMessageBox.information(self, "Updates", f"{APP_NAME} {__version__} is the newest.")
        elif QMessageBox.question(self, "Updates", f"{APP_NAME} {found} is available; you have {__version__}.\n\nOpen Software to install it? Save your work first.") == QMessageBox.Yes:
            if not updates.open_software():
                QMessageBox.information(self, "Updates", "No software app was found here. In a terminal: sudo dnf upgrade phosphor-show")

    def about(self) -> None:
        QMessageBox.about(
            self, f"About {APP_NAME}",
            f"<b>{APP_NAME}</b> {__version__}<br>by Dennis Godowsky, a.k.a. Cate-Tech<br><br>"
            "The presentation maker of the Phosphor suite. Free software under the GNU GPL, version 3 or later.<br><br>"
            "The engine is <b>LibreOffice</b> (MPL-2.0), used unmodified through LibreOfficeKit. Show is not affiliated with or endorsed by "
            "The Document Foundation, Microsoft or Google; their product names are used only to say which files open.<br><br>"
            "No telemetry, no account. Your presentations stay on this computer.")

    def closeEvent(self, event) -> None:
        if self.session:
            self.session.show_.end()
        if not self._may_discard():
            event.ignore()
            return
        self.dialogs.close_all()
        self.assistant.close_model()
        if self.bus:
            self.bus.close()
        self.canvas.set_document(None)
        self._end_safety()
        if self.deck:
            self.doc.close()
            self.deck = None
        event.accept()
        # The engine's own exit handlers crash when run inside a host process (a known
        # LibreOfficeKit trait), so once every deck is closed and saved, leave directly.
        os._exit(0)
