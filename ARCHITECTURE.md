# Phosphor Show: Architecture

Planned design. Nothing here is built yet; update this file as code lands.

## Stack

Python + PySide6, sharing Doc Doc's engine. LibreOffice (official build, unmodified, pinned by SHA-256) through LibreOfficeKit, using the Impress module. Reuse Doc Doc's C shim (`lokshim.c`) and its tile-painting fix.

## Parts

- **Window** (`phosphor-show`): PySide6 in the Phosphor Modern look.
- **Engine**: the deterministic core. Everything the app knows comes from here, never from a model.
- **Bus** (off by default): JSON lines over `$XDG_RUNTIME_DIR/phosphor-show.sock`. `phosphor-show --tool-schema` prints OpenAI-style function definitions so Phosphor or any local model runner can find the tools.

## Where things will live

| What | Where |
|---|---|
| Settings | `~/.config/phosphor-show/` |
| App data and the change journal | `~/.local/share/phosphor-show/journal.jsonl` |
| Cache (safe to delete) | `~/.cache/phosphor-show/` |
| Phosphor bus socket (off by default) | `$XDG_RUNTIME_DIR/phosphor-show.sock` (mode 0600) |
| Templates (shipped) | `/usr/share/phosphor-show/templates/` |
| Pinned LibreOffice engine | fetched by SHA-256 into `~/.local/share/phosphor-show/engine/` (as Doc Doc does) |

## Phosphor and local models

- The model drafts slide titles and speaker notes from a source note, and suggests where to split dense slides. Every suggestion is shown as a diff to accept.
- Facts and numbers in slides are never generated: the model works only from the source text it's given.
- Bus tools: `open`, `outline_to_deck`, `propose_notes`, `present_next`/`present_prev`, `rehearsal_report`.
- Fence: the model never saves over a file. Changes are proposals in the open document.

Planned bus tools: `open`, `outline_to_deck`, `propose_notes`, `present_next`, `present_prev`, `rehearsal_report`.

**Fence:** the model never saves over a file. Changes are proposals in the open document.

The model transport is a loopback llama-server or a running Phosphor, both off by default. Models are user-loaded GGUFs and never bundled.

## Suite connections

- Doc Doc (shared LibreOfficeKit engine and shim)
- Notes (outline to deck)
- Phosphor Link (remote)
- Film (export to video)
