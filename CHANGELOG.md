# Changelog

## 0.1.1 — 2027-01-01

- **Check for updates gives a real answer.** It could say "the newest" when nobody had been able to look: `dnf`, run by an ordinary account, leaves the signed Phosphor repository out and still ends as if all were well. It now asks the system's package service first (PackageKit, the one behind GNOME Software and KDE Discover) and `dnf` only where that can't be asked. It reads what they say, not only how they end, and says "couldn't check" when a software source couldn't be read. With an update waiting it opens Discover on KDE and GNOME Software elsewhere.

## 0.1.0 — 2026-12-30

The first version you can use.

- Opens .odp, .pptx, .ppt, .ppsx, .potx, .otp and .fodp. Saves them too, and exports PDF and pictures.
- Eight designs, five layouts, text, pictures, shapes, tables, QR codes, symbols, links, comments, and charts whose numbers you can change later.
- Outline to slides and back.
- Transitions and animations, played in Show's own slideshow.
- Speaker view with notes, the next slide and a clock; laser pointer, pen, black screen; rehearsal with the time per slide.
- Check for the Back Row: small text, weak contrast, crowded slides, missing descriptions.
- Find a Command (Ctrl+/), which knows the words other programs use.
- Printing slides, notes and handouts, with a preview.
- Safety copies while you work.
- Optional assistant with a model on your own computer, and Phosphor Link for Local AI. Every suggestion waits for your yes.

## 0.0.0 — 2026-12-20

- Planning repo created: end goal, roadmap, decisions, architecture, licensing, privacy, test plan and the original handoff. No code yet.
