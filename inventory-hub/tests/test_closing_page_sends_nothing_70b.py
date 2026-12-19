"""A request a page sends as it closes never reaches a server past its routes.

Found by the full dev run of 2026-12-18 (Group 70b): it left a made-up spool, "FCC Test PETG
#999202", in dev's shared scan buffer. tests/test_deposit_card_race_e2e.py answers every buffer
request from a fake of its own, and two of its tests end with a deposit whose answer makes the
page save its buffer again. That save went out as the test's teardown closed the page (6 ms
after page.close() was called, by a throwaway request log), and landed in dev's buffer.

How (Playwright 1.58): once page.close() is called, the client holds each request of that page
a route would see, answering it no more (BrowserContext._on_route returns at once for a page
whose close was called), and Playwright's server keeps it as a route in flight. The teardown
then takes every route off the context (`page.context.unroute_all(behavior="ignoreErrors")`,
in nine e2e files). With no route left, the server drops the context's route interceptor, and
each route in flight whose handler that was goes on to the network
(server/browserContext.js removeRequestInterceptor -> Route.removeHandler -> continue): to dev.

The fix (conftest._leave_every_page_before_it_closes): Page.close first takes the page to
about:blank and makes one round trip with the browser, so every request the page sent is
answered by its routes while it is still open, and none is held for a later unroute to let
through. This test stands a server of its own for dev, on a free local port (no dev, no
Spoolman), and a page that saves its buffer every 2 ms, so a save is on its way whenever the
page closes. Red without the fix (its first round: the server got the page's save).
Skipped under --offline (it needs `browser`: an isolated browser can reach no server).
"""
from __future__ import annotations

import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import conftest  # noqa: E402

ROUNDS = 5
SAVES_BEFORE_CLOSE = 40
WAIT_AFTER_UNROUTE_S = 0.6

PAGE = b"""<!doctype html><html><head><title>closing page</title></head><body><script>
window.__saves = 0;
setInterval(() => {
    window.__saves += 1;
    fetch('/api/state/buffer', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({buffer: [{id: 999999, display: 'a closing page, save ' + window.__saves}]}),
    }).catch(() => {});
}, 2);
</script></body></html>"""


class _Recorder(ThreadingHTTPServer):
    """A server that stands for dev's FCC: it serves the page and notes every request."""

    daemon_threads = True

    def __init__(self):
        self.seen = []
        self.lock = threading.Lock()
        super().__init__(("127.0.0.1", 0), _Handler)

    def handle_error(self, request, client_address):
        # Chromium drops a connection when the page that opened it goes away: no news.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}/"

    def buffer_saves(self):
        with self.lock:
            return [s for s in self.seen if s[0] == "POST" and s[1].split("?")[0] == "/api/state/buffer"]


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _note(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        with self.server.lock:
            self.server.seen.append((self.command, self.path, body[:160]))

    def _answer(self, body, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._note()
        if self.path == "/":
            self._answer(PAGE, "text/html")
        else:
            self._answer(b"[]", "application/json")

    def do_POST(self):
        self._note()
        self._answer(b'{"success": true}', "application/json")


@pytest.fixture
def stand_in_for_dev():
    server = _Recorder()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def test_a_save_a_page_sends_as_it_closes_never_passes_its_routes(browser, stand_in_for_dev):
    """Close the page while its saves are on their way, then take every route off its context
    as the e2e teardowns do: the stand-in for dev hears none of them."""
    server = stand_in_for_dev
    for round_no in range(1, ROUNDS + 1):
        context = browser.new_context()
        conftest.own_the_buffer(context, [])
        page = context.new_page()
        page.goto(server.url)
        page.wait_for_function(f"() => window.__saves >= {SAVES_BEFORE_CLOSE}", timeout=10_000)
        assert server.buffer_saves() == [], (
            "the context's own buffer should answer the page's saves while it is open, "
            f"but the stand-in for dev heard {server.buffer_saves()[:2]}")
        page.close()
        context.unroute_all(behavior="ignoreErrors")
        time.sleep(WAIT_AFTER_UNROUTE_S)
        heard = server.buffer_saves()
        context.close()
        assert heard == [], (
            f"round {round_no}: a save the page sent as it closed reached the stand-in for dev once "
            f"the context's routes came off ({len(heard)} of them, the first {heard[0][2]!r}). "
            "Playwright holds such a request when page.close() is called and lets it through when "
            "the context's last route comes off: take the page to about:blank before it closes "
            "(conftest._leave_every_page_before_it_closes).")
