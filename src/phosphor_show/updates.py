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


def read_packagekit(code: int, out: str, err: str = "") -> tuple[bool, str | None]:
    """What `pkcon -p get-updates` said about us: (answered, newer version or None).
    PackageKit is the service behind GNOME Software and KDE Discover. It holds the repository's
    key, so an ordinary account gets a real answer from it (the suite's rule: SOFTWARE-MANAGERS.md
    in The-Cate-Tech/phosphor-packages). Its exit code can't be believed by itself: it is 0 when
    the service can't be reached, and 5 both for "no updates" and for a repository it couldn't
    read. So its words are read too. Not answered: dnf gets the question."""
    for word in out.split():
        if word.startswith(PACKAGE + "-"):
            version = word[len(PACKAGE) + 1:].split(":")[-1].split("-")[0]
            if version[:1].isdigit():
                return True, version
    said = f"{out}\n{err}".lower()
    failed = ("fatal error", "failed to contact", "failed to get", "error:", "not complete", "cannot", "could not")
    finished = any(ln.startswith("Status:") and ln[7:].strip() == "Finished" for ln in out.splitlines())
    return code in (0, 5) and finished and not any(f in said for f in failed), None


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
    return read_packagekit(p.returncode, p.stdout or "", p.stderr or "")


def dnf_skipped(said: str) -> bool:
    """Do dnf's messages say that it couldn't read a repository? Run by an ordinary account it
    leaves out a signed repository whose key isn't in that account's cache, or one it can't
    reach, and still ends with 0. That must never read as "the newest". dnf 4 names the
    repository, dnf 5 marks each thing that went wrong with ">>>"."""
    low = said.lower()
    signs = ("ignoring repositories", "failed to download metadata", "errors during downloading metadata",
             "importing gpg key", "importing openpgp key", "failed to retrieve gpg key", "signature verification",
             "signing key not found", "failed to synchronize", "cannot download repo", "usable url not found", "curl error")
    return any(s in low for s in signs) or any(ln.lstrip().startswith(">>> ") for ln in low.splitlines())


SKIPPED = "Couldn't check. Your software app shows any update."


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
    ask = ["dnf", "--assumeno", "check-update", "--refresh", PACKAGE]
    try:
        r = run(ask, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"})
    except subprocess.TimeoutExpired:
        raise CheckError("The software source took too long to answer. Is this computer online?") from None
    except OSError as e:
        raise CheckError(str(e)) from None
    if dnf_skipped(f"{r.stdout}\n{r.stderr}"):
        raise CheckError(SKIPPED)
    if r.returncode == 0:
        return None
    if r.returncode == 100:
        for line in r.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].rpartition(".")[0] == PACKAGE:
                return parts[1].split(":")[-1].rpartition("-")[0]
        return None  # updates for other packages only
    said = (r.stderr or r.stdout).strip().splitlines()
    raise CheckError(said[-1] if said else f"dnf stopped (exit {r.returncode}).")


def open_software() -> bool:
    """The software manager on its Updates page. The person installs from there."""
    return _open_updates_page()
