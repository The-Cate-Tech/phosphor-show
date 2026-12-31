# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Is there a newer Show? Asked only when the person clicks, and it's dnf that asks, not Show."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

PACKAGE = "phosphor-show"


class CheckError(RuntimeError):
    pass


def from_package() -> bool:
    """Installed by dnf or GNOME Software, which then also bring the updates."""
    return Path(__file__).is_relative_to("/usr") and shutil.which("dnf") is not None


def read_packagekit(code: int, out: str) -> tuple[bool, str | None]:
    """What `pkcon -p get-updates` said about us: (answered, newer version or None).
    PackageKit is the service behind GNOME Software and KDE Discover. It holds the repository's
    key, so an ordinary account gets a real answer from it (the suite's rule: SOFTWARE-MANAGERS.md
    in The-Cate-Tech/phosphor-packages). It exits with 5 when nothing is waiting, and otherwise
    lists "Kind  name-version-release.arch (repository)". Not answered: dnf gets the question."""
    if code == 5:
        return True, None
    if code != 0:
        return False, None
    for word in out.split():
        if word.startswith(PACKAGE + "-") and word[len(PACKAGE) + 1:len(PACKAGE) + 2].isdigit():
            return True, word[len(PACKAGE) + 1:].split(":")[-1].split("-")[0]
    return True, None


def _ask_packagekit(timeout: int, run=None) -> tuple[bool, str | None]:
    import os
    import shutil
    import subprocess
    if run is None and not shutil.which("pkcon"):
        return False, None
    try:
        p = (run or subprocess.run)(["pkcon", "-p", "get-updates"], capture_output=True, text=True, timeout=timeout,
                                    stdin=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired):
        return False, None
    return read_packagekit(p.returncode, p.stdout or "")


def dnf_skipped(err: str) -> bool:
    """dnf run by an ordinary account skips a signed repository whose key isn't in that account's
    cache, and still exits with 0. That must never read as "the newest"."""
    return "GPG" in err or "Ignoring repositories" in err


SKIPPED = "Couldn't check from this account. Your software app shows any update."


def _open_updates_page() -> bool:
    """The software manager's updates page: Discover on KDE, GNOME Software elsewhere, whichever
    of the two is installed."""
    import os
    import shutil
    import subprocess
    gnome, kde = ["gnome-software", "--mode=updates"], ["plasma-discover", "--mode", "update"]
    order = [kde, gnome] if "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper() else [gnome, kde]
    for cmd in order:
        exe = shutil.which(cmd[0])
        if exe:
            subprocess.Popen([exe, *cmd[1:]], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
            return True
    return False


def newer(run=subprocess.run) -> str | None:
    """The newer version that is waiting, or None. PackageKit is asked first, dnf only where
    PackageKit isn't running. Needs no password, accepts no signing key, installs nothing."""
    import os
    answered, version = _ask_packagekit(120, None if run is subprocess.run else run)
    if answered:
        return version
    ask = ["dnf", "-q", "--assumeno", "check-update", "--refresh", PACKAGE]
    try:
        r = run(ask, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"})
    except subprocess.TimeoutExpired:
        raise CheckError("The software source took too long to answer. Is this computer online?") from None
    except OSError as e:
        raise CheckError(str(e)) from None
    if dnf_skipped(r.stderr or ""):
        raise CheckError(SKIPPED)
    if r.returncode == 0:
        return None
    if r.returncode == 100:
        for line in r.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].rpartition(".")[0] == PACKAGE:
                return parts[1].split(":")[-1].rpartition("-")[0]
        return "a newer version"
    said = (r.stderr or r.stdout).strip().splitlines()
    raise CheckError(said[-1] if said else f"dnf stopped (exit {r.returncode}).")


def open_software() -> bool:
    """The software manager on its Updates page. The person installs from there."""
    return _open_updates_page()
