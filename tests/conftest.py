# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# The engine a source checkout uses, found before the folders below are swapped for empty ones.
_engine = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share", "phosphor-show/engine/program")
if _engine.is_dir():
    os.environ.setdefault("PSHOW_ENGINE", str(_engine))
# A throwaway profile, so tests never touch the real one.
os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp(prefix="pshow-test-data-")
os.environ["XDG_RUNTIME_DIR"] = tempfile.mkdtemp(prefix="pshow-test-run-")
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="pshow-test-config-")
os.environ["XDG_STATE_HOME"] = tempfile.mkdtemp(prefix="pshow-test-state-")


_status = 0

# As on many work computers. The engine must stay offline even for the addresses on this list.
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "localhost,127.0.0.1"


def pytest_sessionfinish(session, exitstatus):
    global _status
    _status = int(exitstatus)


def pytest_unconfigure(config):
    # The engine crashes in its own exit handlers when its host process exits the normal
    # way. Once pytest has printed everything, leave directly, as the app itself does.
    lok = sys.modules.get("phosphor_show.engine.lok")
    if lok is not None and lok._started:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(_status)
