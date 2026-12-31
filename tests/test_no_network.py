# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""What may open a connection, and where to (docs/PRIVACY.md). Two files, each for one reason."""

import re
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parent.parent / "src" / "phosphor_show"
NETWORK = re.compile(r"^\s*(?:import|from)\s+(socket|ssl|urllib|http|requests|httpx|aiohttp|ftplib|smtplib|xmlrpc|websockets?)\b"
                     r"|QtNetwork|QtWebSockets|QtWebEngine|QNetworkAccessManager|QDesktopServices", re.M)
ALLOWED = {"bus.py", "ai/local.py"}


def test_only_two_files_can_connect():
    assert {p.relative_to(PACKAGE).as_posix() for p in PACKAGE.rglob("*.py") if NETWORK.search(p.read_text())} == ALLOWED


def test_the_link_is_a_unix_socket():
    text = (PACKAGE / "bus.py").read_text()
    assert "AF_INET" not in text and "AF_UNIX" in text


def test_the_model_is_only_ever_on_this_computer():
    text = (PACKAGE / "ai/local.py").read_text()
    assert set(re.findall(r"https?://[^\s\"'{]+", text)) == {"http://127.0.0.1:"}
    assert "ProxyHandler({})" in text and "redirect_request" in text and "0.0.0.0" not in text


def test_a_redirect_is_not_followed():
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from phosphor_show.ai import local
    hits = []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.end_headers()

        def log_message(self, *a):
            pass
    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    with pytest.raises(local.ModelError):
        local._ask(s.server_port, "/v1/models")
    assert hits == ["/v1/models"]
    s.shutdown()


def test_shim_has_no_network_code():
    shim = (PACKAGE.parent.parent / "native" / "lokshim.c").read_text()
    assert not re.search(r"<sys/socket\.h>|<netdb\.h>|<curl/|connect\s*\(|getaddrinfo", shim)
