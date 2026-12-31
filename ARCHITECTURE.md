# Phosphor Show: Architecture

## Parts

| File | What it does |
|---|---|
| `native/lokshim.c` | The only C: loads LibreOfficeKit, passes calls on, collects its events |
| `engine/lok.py` | `Document`: open, paint, click, type, save. Views, settling, private copies |
| `deck.py` | `Deck`: slides, layouts, notes, designs, charts, tables, transitions. Checks each result |
| `flat.py`, `objects.py`, `outline.py` | Reads a deck as text and objects; makes charts and tables; outlines in and out |
| `plan.py` | The list of edits a model may propose: check, describe, apply |
| `checks.py` | "Can the back row read it?": size, contrast, crowding, descriptions |
| `tools.py`, `bus.py`, `guide.md` | Phosphor Link: the tools, the socket, the guide |
| `ai/` | The assistant: finds or loads a model on this computer, asks it, reads its answer |
| `motion.py`, `ui/present.py` | The slideshow: the engine's layers, Show's timing, transitions and effects |
| `places.py` | Where things are, in the words of other programs |
| `ui/` | The window |

## How an edit from a model travels

1. The model sends a list of edits (the assistant), or calls one of Phosphor Link's propose tools.
2. `plan.validate` answers with what is wrong, in words. Nothing is guessed, with one exception: a chart with one value per series is straightened out.
3. `Proposal` shows every edit, what it replaces, and numbers that came from nowhere.
4. What the person ticked goes through `plan.apply`, then into the journal.

## Where things live

| What | Where |
|---|---|
| Settings | `~/.config/phosphor-show/` |
| Safety copies, journal of applied and refused suggestions | `~/.local/state/phosphor-show/` |
| Phosphor Link's socket (only while it is on) | `$XDG_RUNTIME_DIR/phosphor-show.sock`, mode 0600 |
| Program, Python, Qt, engine (RPM) | `/usr/lib64/phosphor-show/` |
| For Phosphor Local AI (RPM) | `/usr/share/phosphor/tools/phosphor-show.json`, `/usr/share/phosphor/guides/phosphor-show.md` |

## Phosphor Link

The contract is the suite's: [CONNECTOR.md](https://github.com/The-Cate-Tech/phosphor-doctor/blob/main/docs/CONNECTOR.md). Off until the person switches it on, in Show or with `phosphor-show link on` in a real terminal.

| Tool | Does |
|---|---|
| `status`, `read_deck`, `check_deck` | Look only |
| `go_to`, `show_me` | Bring a slide or a panel on screen |
| `present` | Start, next, previous, black, end |
| `propose_slides`, `propose_text`, `propose_chart`, `propose_order`, `propose_look`, and `propose` for several at once | Show what would change and wait for the person. Never during a slideshow |

No tool saves, opens or deletes a file. Local AI's side, from 0.20.0, is described in its [docs/APPS.md](https://github.com/The-Cate-Tech/phosphor/blob/main/docs/APPS.md).
