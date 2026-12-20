> Kept as written when the repo was created. Later changes go in DECISIONS.md, not here.

# Phosphor Show — Handoff

The presentation maker for the suite. It opens and saves the formats people actually get sent (.pptx, .odp), with zero telemetry and clean licensing.

- Repo The-Cate-Tech/phosphor-show. App ID io.github.the_cate_tech.PhosphorShow. Command `phosphor-show`.
- Icon: a black projector screen on a tripod with white frame and leg lines, "Show" in green on the screen.
- Stack: Python + PySide6, sharing Doc Doc's engine. LibreOffice (official build, unmodified, pinned by SHA-256) through LibreOfficeKit, using the Impress module. Reuse Doc Doc's C shim (`lokshim.c`) and its tile-painting fix.

## What sets it apart

- Real .pptx and .odp fidelity from day one, because it uses the same engine as Doc Doc. Writing a .pptx engine from scratch is years of work, and engine bugs get fixed once for both apps.
- Outline to deck: write a plain outline (or pick a Note). A deterministic layout engine turns headings into slides, bullets into content and image links into picture slides. A model is optional for suggesting splits and titles.
- Rehearse with a coach: practise out loud. Whisper transcribes locally and Show reports pace (words per minute), long pauses, filler words and time per slide against your target. Nothing leaves the PC.
- Phone remote: Phosphor Link shows the next slide, the notes and a timer, and moves the slides. It uses Tailscale or the LAN, with no cloud relay.
- Projector-safe mode: one switch checks contrast and minimum font size, and warns about text that won't read from the back row.
- Phosphor Modern decks: original templates in the suite look (dark, white lines, green accents), plus light versions for printing.

## v0.1 scope

- Open, edit and save .odp and .pptx. Export to PDF.
- Slide sorter, text and images, the template picker (5 original templates).
- Presenter view on a second display: current and next slide, notes, timer.

## Later

- Outline to deck, the rehearsal coach, the phone remote.
- Export to video (slides plus timings through Film's GES engine, or ffmpeg).
- Embedded charts from Doc Doc's spreadsheet.

## Phosphor and local models

- The model drafts slide titles and speaker notes from a source note, and suggests where to split dense slides. Every suggestion is shown as a diff to accept.
- Facts and numbers in slides are never generated: the model works only from the source text it's given.
- Bus tools: `open`, `outline_to_deck`, `propose_notes`, `present_next`/`present_prev`, `rehearsal_report`.
- Fence: the model never saves over a file. Changes are proposals in the open document.

## Licensing notes

- LibreOffice is MPL-2.0 (with some LGPL parts). It's used as an unmodified official binary, fetched and pinned, never committed: the same arrangement as Doc Doc (see its docs/FORK.md). Record it the same way.
- File formats: reading and writing .pptx follows the published ECMA-376 / ISO 29500 standard.
- Names: never use "PowerPoint", "Keynote" or "Slides" as product names, or in UI labels beyond plain compatibility statements ("Opens .pptx files"). Don't copy any vendor's icons, ribbon artwork or template designs.
- Fonts: bundle only OFL fonts (Inter, Carlito, Caladea and friends). Never bundle Microsoft fonts. If a deck asks for Calibri, substitute Carlito and say so.
- Templates, clip art, icons: all original, or CC0 with the source recorded in LICENSING.md. There's no "online templates" feature.
- Telemetry: check that the engine's update checks and crash reporting are off in the LibreOfficeKit configuration, and prove it with the offline test (`unshare -rn`) in CI.

## Open questions for Dennis

1. Is the name "Show" OK? Alternatives: "Stage", "Deck".
2. Default slide size 16:9 with Night or Light templates first?
3. Should Show wait until Doc Doc's engine work (find/replace, print, page setup) is stable?
