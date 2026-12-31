# Phosphor Show: Licensing

## This project

GPL-3.0-or-later. Copyright (C) 2026 Dennis Walter Godowsky. The names "Phosphor" and "Phosphor Show" and the icon are trademarks; see [TRADEMARKS.md](TRADEMARKS.md).

## Rules every Phosphor app follows

- Third-party tools are called as separate programs where possible, never linked unless their licence is compatible and recorded here.
- GPL-2.0-only tools are only ever called as separate programs.
- Nothing proprietary is bundled or redistributed. Where a proprietary component is needed, the app points to the vendor or distro source and shows its licence before install.
- Model weights are never bundled; users load their own.

## What Show uses

Every part with version, licence and source is in [THIRD-PARTY.md](THIRD-PARTY.md). The short version:

- **LibreOffice** (MPL-2.0): the official binary, unmodified, fetched and checked by SHA-256, never committed here. MPL-2.0 is compatible with GPL-3.0-or-later. Its own notices stay beside it.
- **Qt and PySide6** (LGPL-3.0): separate `.so` files that can be replaced.
- **File formats:** .pptx is read and written by LibreOffice, after the published ECMA-376 / ISO 29500 standard.
- **Names:** other companies' product names appear only in plain statements about which files open.
- **Fonts:** only free ones. Inter comes with Show, and the engine brings Carlito, Caladea, Liberation and others. When a deck asks for a font you don't have, Show says which one is used instead.
- **Designs, icon, pictures:** original, made by the scripts in `tools/`.

The RPM carries every licence text in `/usr/lib64/phosphor-show/doc/` and says where the source of each part is.
