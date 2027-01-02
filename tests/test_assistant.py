# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The assistant against a stand-in model server, and the update check against a stand-in dnf."""

import json
import threading
import types
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from phosphor_show import flat, updates
from phosphor_show.ai import assistant, local


@pytest.fixture
def server():
    class H(BaseHTTPRequestHandler):
        answers, asked = [], []

        def _send(self, data):
            body = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self._send({"data": [{"id": "/models/tiny.gguf"}]})

        def do_POST(self):
            H.asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self._send({"choices": [{"message": {"content": H.answers.pop(0)}}]})

        def log_message(self, *a):
            pass
    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield types.SimpleNamespace(port=s.server_port, answers=H.answers, asked=H.asked)
    s.shutdown()


def content():
    return flat.Content(slides=[flat.Slide(n, "Plain", [], "", "#ffffff") for n in "ab"], width=33.9, height=19.05)


def ask(server, request, *answers):
    server.answers += [a if isinstance(a, str) else json.dumps(a) for a in answers]
    return assistant.propose(local.Model(server.port, "tiny"), request, content(), 0, [])


def test_a_running_model_is_found(server, monkeypatch):
    monkeypatch.setattr(local, "KNOWN", {server.port: "Test"})
    assert local.running() == [(server.port, "Test", "tiny.gguf")]


def test_a_good_answer_comes_through(server):
    out = ask(server, "Delete slide 2", {"say": "I suggest deleting it.", "edits": [{"do": "delete_slide", "slide": 2}], "open": ""})
    assert out["edits"] == [{"do": "delete_slide", "slide": 2}] and len(server.asked) == 1
    assert server.asked[0]["response_format"]["json_schema"]["schema"]["required"] == ["say", "edits", "open"]


def test_thinking_aloud_and_code_blocks_are_cut_off(server):
    out = ask(server, "x", '<think>{"say": "no"}</think>```json\n{"say": "yes", "edits": [], "open": "nowhere"}\n```')
    assert out == {"say": "yes", "edits": [], "open": ""}


def test_a_wrong_edit_gets_one_second_chance(server):
    bad, good = [{"do": "delete_slide", "slide": 9}], [{"do": "delete_slide", "slide": 1}]
    out = ask(server, "x", {"say": "a", "edits": bad, "open": ""}, {"say": "b", "edits": good, "open": ""})
    assert out["edits"] == good and "the deck has 2 slides" in server.asked[1]["messages"][-1]["content"]


def test_what_stays_wrong_is_dropped_and_said(server):
    bad = {"say": "a", "edits": [{"do": "delete_slide", "slide": 9}, {"do": "set_title", "slide": 1, "text": "t"}], "open": ""}
    out = ask(server, "x", bad, bad)
    assert out["edits"] == [{"do": "set_title", "slide": 1, "text": "t"}] and out["dropped"]


def test_a_where_question_never_changes_the_deck(server):
    out = ask(server, "How do I make things fly in when I click?", {"say": "Here.", "edits": [{"do": "set_transition", "name": "Wipe"}], "open": "chart"})
    assert out["edits"] == [] and out["open"] == "animations"


def test_nonsense_is_shown_as_text(server):
    assert ask(server, "x", "I can't do that")["say"] == "I can't do that"


@pytest.mark.parametrize("code,out,found", [(0, "", None), (100, "\nphosphor-show.x86_64   0.2.0-1.el10   phosphor\n", "0.2.0"), (100, "vim.x86_64  9.1-2  appstream\n", None)])
def test_update_check(code, out, found):
    assert updates.newer(lambda *a, **k: types.SimpleNamespace(returncode=code, stdout=out, stderr="")) == found


def test_update_check_says_what_went_wrong():
    with pytest.raises(updates.CheckError, match="no such repo"):
        updates.newer(lambda *a, **k: types.SimpleNamespace(returncode=1, stdout="", stderr="Error: no such repo"))


def test_update_check_asks_packagekit_first():
    """The suite's rule (SOFTWARE-MANAGERS.md in phosphor-packages): PackageKit, then dnf."""
    assert updates.read_packagekit(5, "Status: \tFinished\nResults:\nThere are no updates available at this time.\n") == (True, None)
    assert updates.read_packagekit(0, "Results:\nAvailable    phosphor-show-1:0.9.1-1.el10.x86_64 (phosphor)\n") == (True, "0.9.1")
    assert updates.read_packagekit(0, "Status: \tFinished\nResults:\nSecurity bash-5.2-1.el10.x86_64 (baseos)\nAvailable phosphor-show-extras-1.0-1.noarch (x)\n") == (True, None)
    assert updates.read_packagekit(7, "") == (False, None)
    # PackageKit's exit code can't be believed by itself (seen on Rocky 10.3 and Fedora 45)
    gone = "Failed to contact PackageKit: Error calling StartServiceByName for org.freedesktop.PackageKit\n"
    assert updates.read_packagekit(0, gone) == (False, None)
    assert updates.read_packagekit(5, "Status: \tFinished\n", "Error: Failed to download metadata") == (False, None)
    asked = []

    def run(cmd, **k):
        asked.append(cmd[0])
        return types.SimpleNamespace(returncode=0, stdout="Available phosphor-show-0.9.1-1.el10.x86_64 (phosphor)\n", stderr="")
    assert updates.newer(run) == "0.9.1" and asked == ["pkcon"]


@pytest.mark.parametrize("said", [
    "Importing GPG key 0xA53D7305:\n",
    "Error: Failed to download metadata for repo 'phosphor': Cannot download repomd.xml\nIgnoring repositories: phosphor\n",
    ">>> repomd.xml GPG signature verification error: Signing key not found\n",
])
def test_a_repository_dnf_skipped_is_never_the_newest(said):
    def run(cmd, **k):
        assert "-q" not in cmd  # dnf doesn't say which repositories it ignores when it is told to be quiet
        if cmd[0] == "pkcon":
            return types.SimpleNamespace(returncode=7, stdout="", stderr="")
        return types.SimpleNamespace(returncode=0, stdout="", stderr=said)
    with pytest.raises(updates.CheckError, match="Couldn't check"):
        updates.newer(run)
