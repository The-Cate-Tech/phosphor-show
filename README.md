# Phosphor Show

Make and present slides on your own computer. Opens and saves .pptx and .odp. No account, no cloud, no telemetry.

![Phosphor Show](docs/img/main.png)

> **0.1.0 is new.** It was tested in Rocky 10 containers, not yet on a real desktop with a real projector. Keep a copy of decks that matter. [TESTING.md](TESTING.md) says exactly what was tried.

## Install

On Rocky, RHEL or AlmaLinux 10:

```bash
sudo dnf install https://the-cate-tech.github.io/phosphor-packages/phosphor-repo.rpm
sudo dnf install phosphor-show
```

It's about 250 MB, because it brings its own LibreOffice engine: Rocky 10 has none. After that it's in GNOME Software, and updates come like any other.

## What it does

- **Write:** eight designs, layouts, bullets, tables, charts, shapes, pictures, QR codes, comments. Or paste an outline and get slides.
- **Move:** transitions, and things that appear one at a time.
- **Present:** the audience sees the slide; you see your notes, the next slide and a clock. Laser pointer, pen, black screen, rehearsal.
- **Check:** tells you what the back row won't be able to read. Fixed rules, no AI.
- **Share:** .pptx, .odp, PDF, pictures, handouts.

![While you present](docs/img/presenter.png)

## Coming from another program?

Press **Ctrl+/** and type the word you know: "format painter", "slide sorter", "build", "theme". Your .pptx files open directly. From Google Slides, use File, Download first. Help, Coming from Another Program lists what's where.

## A model on your own computer, if you like

Tools, Assistant uses a model that is already running (Phosphor Local AI, LM Studio, Ollama) or a GGUF file. It can write notes, suggest slides and open the right panel when you ask where something is. **It can't change anything by itself:** you see each suggestion and choose. Show marks numbers that didn't come from you.

![Suggestions wait for your yes](docs/img/approve.png)

[Phosphor Local AI](https://github.com/The-Cate-Tech/phosphor) 0.20.0 and later can do the same by voice: read the deck, suggest changes, turn the slides. Off until you allow it in both apps.

## Not yet

- Sound and video don't play in the slideshow; they show as a still picture.
- You can open a deck with a password but not set one.
- Effects Show can't play are shown as a simple fade. The file keeps the original.
- Spelling marks show in the small pictures on the left while spelling is on.

More in [ROADMAP.md](ROADMAP.md).

## AI assistance

The code, documents, designs and icon of 0.1.0 were written with Claude Opus 5.6 (Anthropic), to Dennis Godowsky's design and decisions. The tests in [TESTING.md](TESTING.md) were run by Claude in containers. Show contains no AI model.

The policy for the whole suite: [AI-POLICY.md](AI-POLICY.md).

## More

[Guide, as questions](src/phosphor_show/guide.md) · [DECISIONS.md](DECISIONS.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [PRIVACY.md](PRIVACY.md) · [LICENSING.md](LICENSING.md) · [THIRD-PARTY.md](THIRD-PARTY.md) · [TESTING.md](TESTING.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [CHANGELOG.md](CHANGELOG.md) · [TRADEMARKS.md](TRADEMARKS.md) · [The original brief](docs/HANDOFF.md)

GPL-3.0-or-later. Copyright (C) 2026 Dennis Walter Godowsky. Part of the [Phosphor suite](https://github.com/The-Cate-Tech/phosphor-suite).

The engine is LibreOffice, unmodified. Show isn't made by or connected with The Document Foundation, Microsoft or Google.
