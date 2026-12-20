# Phosphor Show: Roadmap

## End goal

Make, open and present real .pptx and .odp decks on Linux with full fidelity, zero telemetry and clean licensing, plus a private rehearsal coach and a phone remote.

## Milestones

| Version | Meaning |
|---|---|
| 0.0 (now) | Planning repo. Docs only. Open questions answered here first. |
| 0.1 | First usable release: the scope below, all packages, tested on Rocky 10 first. |
| 0.2+ | The "Later" list, one item at a time, each with its own decision entry. |
| 1.0 | Feature-complete for the end goal, tested on Petra and clean installs, docs current. |

## v0.1 scope

- Open, edit and save .odp and .pptx. Export to PDF.
- Slide sorter, text and images, the template picker (5 original templates).
- Presenter view on a second display: current and next slide, notes, timer.

## Later

- Outline to deck, the rehearsal coach, the phone remote.
- Export to video (slides plus timings through Film's GES engine, or ffmpeg).
- Embedded charts from Doc Doc's spreadsheet.

## Before code starts

1. Answer [OPEN-QUESTIONS.md](OPEN-QUESTIONS.md) and move each answer into [DECISIONS.md](DECISIONS.md).
2. Verify and record every licence listed in [LICENSING.md](LICENSING.md).
3. Make the icon with `tools/make-icon.py` per [docs/ICON.md](docs/ICON.md).
4. Copy the design tokens from Phosphor Mic.
