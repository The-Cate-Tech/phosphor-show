#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# Build this version's RPM on Rocky 10, put it on a GitHub release, and add it to the Phosphor
# repository. The RPM is about 250 MB: too big for a branch, so it has to be a release.
#
#   scripts/release.sh
#
# Run it from a clean clone, as yourself. It asks for your password (build tools) and for the
# signing key's passphrase. It can be started again after a stop: finished steps are skipped.
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; cd "$SRC"
. scripts/pins.sh
V="$(app_version "$SRC")"; REPO="The-Cate-Tech/phosphor-show"
PK="${PHOSPHOR_PACKAGES:-$HOME/Documents/phosphor-packages/phosphor-packages}"
[ "$(id -u)" -ne 0 ] || die "Run this as yourself, without sudo."
command -v gh >/dev/null && gh auth status >/dev/null 2>&1 || die "The GitHub command isn't signed in. Run: gh auth login"
[ -f "$PK" ] || die "phosphor-packages isn't at $PK"
[ -z "$(git status --porcelain)" ] || die "This clone has changes of its own. Start from a fresh one."
R="dist/phosphor-show-$V-1.el10.x86_64.rpm"

if [ ! -f dist/SHA256SUMS ]; then
    say "Build tools (dnf asks for your password)"
    sudo dnf install -y gcc git curl tar zstd binutils python3 python3-pip rpm-build dnf-plugins-core
    sudo dnf builddep -y packaging/rpm/phosphor-show.spec
    say "Building. This takes a while, and the last part is quiet."
    make rpm
    [ -f "$R" ] || die "The build didn't make $R"
    (cd dist && sha256sum "$(basename "$R")" > SHA256SUMS)
fi
say "Store check"
python3 "$PK" audit "$R"
if gh release view "v$V" -R "$REPO" >/dev/null 2>&1; then
    say "v$V is already on GitHub"
else
    say "Publishing v$V on GitHub"
    awk -v v="## $V " 'index($0, v) == 1 {on = 1; next} /^## / {on = 0} on' CHANGELOG.md > dist/notes.md
    gh release create "v$V" "$R" dist/SHA256SUMS -R "$REPO" --target "$(git rev-parse HEAD)" --title "Phosphor Show $V" --notes-file dist/notes.md
fi
say "Adding it to the Phosphor repository"
python3 "$PK" add phosphor-show
say "Done. Phosphor Show $V is on its way to Software."
