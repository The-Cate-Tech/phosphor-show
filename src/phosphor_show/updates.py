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


def newer(run=subprocess.run) -> str | None:
    """The newer version in the Phosphor repository, or None. Installs nothing."""
    ask = ["dnf", "-q", "--assumeno", "check-update", "--refresh", "--disablerepo=*", "--enablerepo=phosphor", PACKAGE]
    try:
        r = run(ask, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise CheckError("The software source took too long to answer. Is this computer online?") from None
    except OSError as e:
        raise CheckError(str(e)) from None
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
    """GNOME Software on its Updates page. The person installs from there."""
    exe = shutil.which("gnome-software")
    if exe:
        subprocess.Popen([exe, "--mode=updates"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return bool(exe)
