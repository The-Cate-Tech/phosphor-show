# Phosphor Show: Decisions

Numbered, never renumbered. A changed decision gets a new entry that says which one it replaces and why. D1–D9 are suite-wide and identical in every Phosphor repo.

### D1. Licence: GPL-3.0-or-later

Copyright held by Dennis Walter Godowsky personally, not the LLC. Names and icons are trademarks (see TRADEMARKS.md); forks rename. Matches every Phosphor app.

### D2. Docs before code

This repo starts as plans only, so the goals, paths and decisions are written down before development and don't get lost.

### D3. Zero telemetry, offline by default

No crash reporters, no analytics, no network code unless a feature needs it. Network features are off by default and announced first. CI proves it with `--selftest` under `unshare -rn`.

### D4. Main target: RHEL/Rocky 10+

It must work first and best there. Fedora, Debian and Arch are tested too.

### D5. Packages

AppImage, RPM (el10, `rpmbuild -ta` on clean Rocky, the reference build), .deb (Debian stable), Arch PKGBUILD, Flatpak (Flathub-shaped, not submitted yet), source tarball with vendored deps, SHA256SUMS.

### D6. Propose, preview, apply, journal, undo

Phosphor and local models only ever propose. A person approves every change in a preview. Applied changes are journaled and undoable where the job allows. There is no auto-apply switch.

### D7. Facts from code, words from the model

A deterministic engine computes, reads and checks. A model only explains, names, summarises and drafts, and its output is always labelled as AI. The app works fully with no model loaded.

### D8. Never run the GUI as root

Privileged steps go through a small helper with narrow polkit actions, one action per job.

### D9. Phosphor Modern look

Dark theme, thin white structure lines, phosphor green for meaning. Tokens copied from Phosphor Mic. Word icon per the suite design guide (https://github.com/The-Cate-Tech/phosphor-suite/blob/main/DESIGN-GUIDE.md).

### D10. Stack

Python + PySide6 and LibreOffice (official build, unmodified, pinned by SHA-256) through LibreOfficeKit, using the Impress module, with a small C shim (`native/lokshim.c`) that began as Doc-Docs'. Only Show's own copy of the engine is ever used, never a LibreOffice that happens to be installed: a different version behaves differently, and Rocky 10 has none.

### D11. The name stays "Show", and it's a presentation maker of its own (Dennis, 2026-12-30)

It should feel familiar to people coming from any other program, with nothing proprietary from any of them: no copied icons, templates, names or screen layout. "Find a Command" (Ctrl+/) knows the words other programs use, so people can type "slide sorter" or "format painter" and get there.

### D12. The engine's own panels are drawn by Show

Transitions, animations and slide properties are LibreOffice's own controls, sent as descriptions (JSON dialogs) and drawn with Show's widgets. That gives every effect the engine knows without rebuilding each one.

### D13. Every change goes through one list of edits

Outline import, the assistant and Phosphor Link all use the same small vocabulary (`plan.py`): checked, put into words, shown with a box to tick, applied, written to the journal, undoable. There is no other way in for a model. Slide numbers in a list always mean the deck as it was before the list.

### D14. A model suggests, and the program looks things up

A small model shouldn't guess where a button is. Show finds the place with fixed rules and lets the model choose among what fits. A "where is" question never changes the deck. Numbers in a suggestion that stand neither in the deck nor in the request are marked. Tested with a 2-billion-parameter model, because that's what many people can run.

### D15. The guide follows the suite's format

`src/phosphor_show/guide.md` is installed as `/usr/share/phosphor/guides/phosphor-show.md`. People read it, Local AI's CH7 shows it (from 0.20.0), and its section "For a local AI" can be given to a model as its first input. That is optional, and Local AI's choice to offer.

### D16. The engine's "disable active content" switch stays off

It sounds like protection against macros, but it also deletes every chart when a file is opened, and saving then loses them. Macros are switched off by their own setting instead.

### D17. The engine's window is repaired after its slide editing commands

After `.uno:TransformDocumentStructure`, LibreOffice 26.2 is left half without its window. Pasting from outside then crashes it, and so, now and then, does going to another slide. Going to the notes view and back builds the window again. `Deck.go()`, `Deck._transform()` and `Deck.finish()` see to it. The engine also has two notions of what is "current", the view and the frame that commands go to. While a second document is open, every call goes by way of that one, so that both are set.

### D18. Other slides are painted through a view of their own

Painting another slide leaves the view it is painted through pointing at that one. The next move, animation or format is then lost without a word. So thumbnails get a second view of the same deck, made when needed (about 20 ms) and removed before anything is edited. Left standing on a slide that is then deleted, it would crash the engine.

### D19. Show edits a private copy

A file is copied to a private folder, edited there and written back on saving. A forgotten lock file or a read-only file otherwise makes the engine ignore commands without saying so. If the file changed on disk in the meantime, Show asks before it overwrites it.

### D20. One RPM with everything inside

Python, Qt and the engine come along, pinned and checked by SHA-256, because Rocky 10 has neither LibreOffice nor PySide6. It builds with no network, needs nothing outside BaseOS and AppStream, and passes its own self test during the build. The price is the size, about 250 MB.

### D21. Results are checked, not assumed

The engine reports a command as done even when it dropped it. So Show looks at the deck after each step (a new slide, a chart, notes, bullets), tries again a few times, and says so if it still didn't work. Before every job of several steps, a safety copy is written.

### D22. Eight designs, all original

Phosphor Night and Paper, Plain, Slate, Chalk, Harvest, Ember, Lagoon. Made by `tools/make-designs.py` from numbers in that file. Each is checked for contrast.

### D23. Updates: only on a click, and only from the Phosphor repository

Help, Check for Updates asks `dnf`, and installing is left to GNOME Software. Show itself opens no connection for it.

### D24. Phosphor Link's tools are flat

Local AI offers a tool only when every argument is a plain value or a list of plain values, so that it can check each one. A single tool taking a list of edit objects would have been left out without a word. So there is one small tool per kind of change, which small models also handle better, and `propose` for several at once, with each edit as text. All of them end in the same window with boxes to tick. After a no the answer says "don't ask again", and Local AI keeps to that for the rest of the turn.

### D25. Check for updates asks PackageKit first (2026-12-30)

The suite's rule since 2026-12-30; the evidence and the options that were turned down are in SOFTWARE-MANAGERS.md in The-Cate-Tech/phosphor-packages. Found with Phosphor Mic on Rocky 10.3: `dnf check-update` run by an ordinary account skips a signed repository (the key isn't in that account's dnf cache and `--assumeno` declines it) and still exits with 0, so the button said "the newest" with an update waiting. PackageKit, the service behind GNOME Software and KDE Discover, holds the key and answers correctly for any account, whichever repository the package came from. So: `pkcon -p get-updates` first; dnf only where that can't be asked, and a repository dnf skipped is reported as "couldn't check". Never `-y`, never a key accepted, nothing installed, no forced refresh (it can ask for a password). The answer is as fresh as PackageKit's cache. To install, the button opens Discover on KDE and GNOME Software elsewhere. Known gap: Fedora Workstation 44 and later, where GNOME Software no longer uses PackageKit; nothing was tested on Fedora.

### D26. Check for updates reads the words, not the exit code (2027-01-01)

The suite's rule as first written believed PackageKit's exit code. Phosphor Local AI 0.21.0 measured both programs on Rocky 10.3 and Fedora 45: `pkcon` ends with 0 when its service is gone, and with 5 both for "no updates" and for a repository it couldn't read; `dnf -q` doesn't print "Ignoring repositories"; dnf 5 marks trouble with `>>>` and names no repository. So the words are read too, `-q` is gone, and anything that isn't a clear answer is "couldn't check". The recorded answers are in the tests.
