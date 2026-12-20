# Phosphor Show

The presentation maker for the suite. It opens and saves the formats people actually get sent (.pptx, .odp), with zero telemetry and clean licensing.

> **Status: planning.** No code yet. This repo holds the goals, decisions and plans so the idea is fully written down before development starts. Part of the [Phosphor suite](https://github.com/The-Cate-Tech/phosphor-suite) by Cate-Tech.

## End goal

Make, open and present real .pptx and .odp decks on Linux with full fidelity, zero telemetry and clean licensing, plus a private rehearsal coach and a phone remote.

## What it will do

- Real .pptx and .odp fidelity from day one, because it uses the same engine as Doc Doc. Writing a .pptx engine from scratch is years of work, and engine bugs get fixed once for both apps.
- Outline to deck: write a plain outline (or pick a Note). A deterministic layout engine turns headings into slides, bullets into content and image links into picture slides. A model is optional for suggesting splits and titles.
- Rehearse with a coach: practise out loud. Whisper transcribes locally and Show reports pace (words per minute), long pauses, filler words and time per slide against your target. Nothing leaves the PC.
- Phone remote: Phosphor Link shows the next slide, the notes and a timer, and moves the slides. It uses Tailscale or the LAN, with no cloud relay.
- Projector-safe mode: one switch checks contrast and minimum font size, and warns about text that won't read from the back row.
- Phosphor Modern decks: original templates in the suite look (dark, white lines, green accents), plus light versions for printing.

## First release (v0.1)

- Open, edit and save .odp and .pptx. Export to PDF.
- Slide sorter, text and images, the template picker (5 original templates).
- Presenter view on a second display: current and next slide, notes, timer.

See [ROADMAP.md](ROADMAP.md) for what comes after.

## How it fits the suite

Group: **Everyday utilities**.

- Doc Doc (shared LibreOfficeKit engine and shim)
- Notes (outline to deck)
- Phosphor Link (remote)
- Film (export to video)

Every Phosphor app follows the same rules: zero telemetry, works fully without AI, a local model may only propose and a person approves, GPL-3.0-or-later, RHEL/Rocky 10+ first.

## Where things will live

| What | Where |
|---|---|
| Settings | `~/.config/phosphor-show/` |
| App data and the change journal | `~/.local/share/phosphor-show/journal.jsonl` |
| Cache (safe to delete) | `~/.cache/phosphor-show/` |
| Phosphor bus socket (off by default) | `$XDG_RUNTIME_DIR/phosphor-show.sock` (mode 0600) |
| Templates (shipped) | `/usr/share/phosphor-show/templates/` |
| Pinned LibreOffice engine | fetched by SHA-256 into `~/.local/share/phosphor-show/engine/` (as Doc Doc does) |

## Identity

- Command: `phosphor-show`
- App ID: `io.github.the_cate_tech.PhosphorShow`
- Repo: `The-Cate-Tech/phosphor-show`

## Docs

| File | What's in it |
|---|---|
| [ROADMAP.md](ROADMAP.md) | v0.1 scope, what comes later, milestones |
| [DECISIONS.md](DECISIONS.md) | Every decision so far, numbered, with the reason |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Stack, parts, paths, how Phosphor connects |
| [OPEN-QUESTIONS.md](OPEN-QUESTIONS.md) | What must be decided before code |
| [LICENSING.md](LICENSING.md) | Licence, every dependency and how it's used |
| [PRIVACY.md](PRIVACY.md) | Exactly what touches the network, and what never does |
| [TESTING.md](TESTING.md) | The manual and CI test plan |
| [docs/HANDOFF.md](docs/HANDOFF.md) | The original planning brief, kept as written |
| [docs/ICON.md](docs/ICON.md) | Icon spec |
| [CHANGELOG.md](CHANGELOG.md), [TRADEMARKS.md](TRADEMARKS.md) | History, name and icon rules |

## Licence

GPL-3.0-or-later. Copyright (C) 2026 Dennis Walter Godowsky. See [LICENSE](LICENSE) and [LICENSING.md](LICENSING.md).
