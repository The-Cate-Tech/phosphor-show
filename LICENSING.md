# Phosphor Show: Licensing

## This project

GPL-3.0-or-later. Copyright (C) 2026 Dennis Walter Godowsky. The names "Phosphor" and "Phosphor Show" and the icon are trademarks; see [TRADEMARKS.md](TRADEMARKS.md).

## Rules every Phosphor app follows

- Third-party tools are called as separate programs where possible, never linked unless their licence is compatible and recorded here.
- GPL-2.0-only tools are only ever called as separate programs.
- Nothing proprietary is bundled or redistributed. Where a proprietary component is needed, the app points to the vendor or distro source and shows its licence before install.
- Model weights are never bundled; users load their own.

## Dependencies and notes (from planning; verify each before use)

- LibreOffice is MPL-2.0 (with some LGPL parts). It's used as an unmodified official binary, fetched and pinned, never committed: the same arrangement as Doc Doc (see its docs/FORK.md). Record it the same way.
- File formats: reading and writing .pptx follows the published ECMA-376 / ISO 29500 standard.
- Names: never use "PowerPoint", "Keynote" or "Slides" as product names, or in UI labels beyond plain compatibility statements ("Opens .pptx files"). Don't copy any vendor's icons, ribbon artwork or template designs.
- Fonts: bundle only OFL fonts (Inter, Carlito, Caladea and friends). Never bundle Microsoft fonts. If a deck asks for Calibri, substitute Carlito and say so.
- Templates, clip art, icons: all original, or CC0 with the source recorded in LICENSING.md. There's no "online templates" feature.
- Telemetry: check that the engine's update checks and crash reporting are off in the LibreOfficeKit configuration, and prove it with the offline test (`unshare -rn`) in CI.

## To verify before code

- [ ] Every item above checked against its current upstream licence file, with the date checked.
- [ ] Every Rust crate or Python package added gets a row here: name, licence, how it's used.
- [ ] Bundled fonts: Inter (OFL) and any others, with their licence files.
