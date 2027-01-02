# Phosphor Show: Testing

Everything here was run by Claude on 2026-12-30, in containers. **Nobody has used 0.1.0 on a real desktop, with a real projector or a real printer yet.** The list at the end says what's open.

## Automatic

- 137 tests: `python -m pytest`. The deck operations run on the real engine. The window is driven with real key and mouse events, without a screen.
- `phosphor-show --selftest`: makes a deck, changes it, saves it in eight formats and reads each back. Also part of the RPM build.

| Area | What the tests cover |
|---|---|
| Decks | Outline in and out, move, copy, delete, hide, notes, all designs, chart kinds, charts surviving .odp and .pptx, undo of a whole suggestion |
| Files | Read-only files, leftover lock files, changed on disk, not a deck at all, safety copies, decks with a password never copied |
| Window | Click and type, undo, drag with snapping, turning, reordering, notes on leaving and saving, panels, slideshow keys |
| Assistant | Good, wrong and nonsense answers from a stand-in server; nothing applied without a yes; only ticked edits applied |
| Phosphor Link | Off by default, socket permissions, every tool, a refused tool, no suggestions during a slideshow |
| Network | Only two files can open a connection; the model address is this computer only; no redirect followed |

## Under load

The engine wasn't made to be driven this fast, so the same jobs were run again and again, several at once:

| What | Result |
|---|---|
| Self test, 3 at a time | 75 of 75 passed |
| A whole deck with chart, table, notes, suggestion window and speaker view, 6 at a time | 42 of 42 passed |

Before the last fixes, the second one crashed in about one run of three (DECISIONS D17, D18).

## With a real model

Qwen3.5-2B (Q4_K_M) in llama.cpp b12977, ten everyday requests on a three-slide deck. Nothing was applied by itself.

- **Right (6):** a warmer design, "how do I make things fly in", a fade between all slides, deleting, renaming and moving a slide.
- **Half right (1):** a summary slide, with one line the deck didn't say ("our busiest month"). Read what a model writes.
- **Wrong (3):** speaker notes that only asked a question back; no answer to "What's the title of slide 2?"; a bar chart with its numbers arranged wrongly. Show now straightens that chart out; there's a test for it, but the model wasn't asked again.

That is the small end. Larger models weren't tried.

## With Phosphor Local AI's own code

Local AI 0.20.0's linking code (`phosphor/apps.py`), without its window or a model, drove Show's window through the real command: switched off, status, reading all or one slide, going to a slide, a chart accepted, a delete turned down, the same question again (not passed on, as it should be), two edits at once. All 12 tools are offered. Before this check its main tool would have been left out (DECISIONS D24).

## The RPM

| What | Result |
|---|---|
| Built on Rocky 10 with no network, self test included | works |
| Installed on a clean Rocky 10 with only BaseOS and AppStream | works, 55 MB of other packages, 1 GB on disk |
| Self test as an ordinary user with no network at all (`unshare -rn`) | passes |
| Window opened with a .pptx under mutter (GNOME's compositor, Wayland, no real screen) | opens and stays open |
| `phosphor-show link on` without a terminal | refused, as it should be |
| Removed again | nothing left behind outside the home folder |

## Not tested

- A real GNOME session, two real screens, a projector, SELinux enforcing.
- A real printer. The command for `lp` is tested, printing isn't.
- Phosphor Local AI's window with a real model and Show. Only its linking code was used (below).
- Decks from many different programs. Only files made by Show, LibreOffice and python-pptx were opened.
- Screen readers. High-resolution screens with a scale other than 100%.
- Fedora, AlmaLinux and RHEL itself.

## 0.1.1: the update check (2027-01-01)

By Claude, in a Rocky 10.3 container or a cloud computer. Dennis has not tested this version.

- Tested: its tests for the assistant, the update check and plain data (tests/test_assistant.py, tests/test_plain.py). The engine's own tests were not run again; the engine didn't change.
- The check is tested against what PackageKit and dnf really said on Rocky 10.3 and Fedora 45, recorded with Phosphor Local AI 0.21.0: an update waiting, nothing waiting, the service gone, the signing key missing, the repository out of reach.
- Not tested: the button clicked in Phosphor Show's window, on GNOME or on KDE.
