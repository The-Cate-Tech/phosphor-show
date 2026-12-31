#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Small pictures of every design's cover and content slide, for the design window. Needs the engine:

    PYTHONPATH=src QT_QPA_PLATFORM=offscreen python3 tools/render-designs.py
"""
import os

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter

from phosphor_show.deck import DESIGN_DIR, Deck, designs
from phosphor_show.ui.canvas import slide_image

app = QGuiApplication([])
for name in designs():
    deck = Deck.new(name)
    deck.fill(0, name, ["A subtitle for your talk"])
    deck.add_slide(0, "content")
    deck.fill(1, "A slide", ["First point", (1, "Below it"), "Second point"])
    out = QImage(416, 234, QImage.Format_RGB32)
    p = QPainter(out)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    deck.go(0)
    p.drawImage(QRect(0, 0, 416, 234), slide_image(deck.doc, 0, 1248).scaled(416, 234, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
    deck.go(1)
    box = QRect(222, 14, 180, 101)
    p.drawImage(box, slide_image(deck.doc, 1, 1248).scaled(180, 101, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
    p.setPen(Qt.gray)
    p.drawRect(box.adjusted(-1, -1, 0, 0))
    p.end()
    out.save(str(DESIGN_DIR / f"{name}.png"))
    deck.doc.close()
os._exit(0)
