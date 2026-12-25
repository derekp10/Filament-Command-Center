"""Group 67.5 (C9): spoolman_api.refusal_words never puts Spoolman's address in front of
a person.

refusal_words turns LAST_SPOOLMAN_ERROR into words a person reads (Group 58). Text it
didn't know came back as it was, and requests' own words name the address they asked:
a Settings typo ("192.168.1.29:79 13") read "Failed to parse: http://192.168.1.29:79 13/
api/v1/spool/5". Now an address FCC can't use at all says where to put it right
(Settings, 🔌 Connection, Spoolman host / IP and Spoolman port), a secure connection
that failed says so, and in any other text, and in what Spoolman itself said, every
address reads "Spoolman's address". The log line a failed write leaves keeps the full
text (unchanged: refusal_words is only for what a person reads).

The exception texts are requests 2's own, captured on this PC (2026-12-07), but the
SSL one, which is its shape. RED on 508843bc where the case says so.
"""
from __future__ import annotations

import os
import re
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import spoolman_api  # noqa: E402

BAD_ADDRESS = ("Spoolman's address in Settings isn't one FCC can use: check Spoolman host / IP "
               "and Spoolman port under 🔌 Connection.")
ADDRESS = re.compile(r"192\.168|127\.0\.0|spoolman\.(lan|test)|https?://|:7913|port=")


@pytest.mark.parametrize("text", [
    "Failed to parse: http://192.168.1.29:79 13/api/v1/spool/5",
    "Failed to parse: http://192.168.1.29:abc/api/v1/spool/5",
    "Invalid URL 'http://:7913/api/v1/spool/5': No host supplied",
    "No connection adapters were found for '192.168.1.29:7913/api/v1/spool/5'",
    "No connection adapters were found for 'htp://192.168.1.29:7913/api/v1/spool/5'",
    "Invalid URL 'spoolman.lan/api/v1/spool/5': No scheme supplied. Perhaps you meant "
    "https://spoolman.lan/api/v1/spool/5?",
], ids=["space_in_port", "letters_in_port", "no_host", "no_scheme_adapter", "bad_scheme", "missing_schema"])
def test_an_address_fcc_cant_use_says_where_to_put_it_right(text):
    """RED on 508843bc: the text came back as it was, the address in it."""
    assert spoolman_api.refusal_words(text) == BAD_ADDRESS


def test_a_secure_connection_that_failed_says_so():
    """RED on 508843bc: "FCC couldn't reach Spoolman." (its text holds "Max retries
    exceeded"): it was reached, its certificate wasn't one FCC could check."""
    text = ("HTTPSConnectionPool(host='spoolman.lan', port=443): Max retries exceeded with url: "
            "/api/v1/info (Caused by SSLError(SSLCertVerificationError(1, '[SSL: "
            "CERTIFICATE_VERIFY_FAILED] certificate verify failed: self-signed certificate "
            "(_ssl.c:1000)')))")
    assert spoolman_api.refusal_words(text) == "FCC couldn't make a secure connection to Spoolman."


@pytest.mark.parametrize("text, words", [
    ("HTTPConnectionPool(host='127.0.0.1', port=1): Max retries exceeded with url: /api/v1/spool/5 "
     "(Caused by ConnectTimeoutError(<HTTPConnection(host='127.0.0.1', port=1) at 0x250750a2510>, "
     "'Connection to 127.0.0.1 timed out. (connect timeout=2)'))", "FCC couldn't reach Spoolman."),
    ("HTTPConnectionPool(host='192.168.1.29', port=7913): Read timed out. (read timeout=15)",
     "Spoolman didn't answer in time."),
], ids=["connect_timeout", "read_timeout"])
def test_the_words_it_knew_are_unchanged(text, words):
    assert spoolman_api.refusal_words(text) == words


@pytest.mark.parametrize("text, words", [
    ("couldn't read PM-DB-9 at http://192.168.1.29:7913/api/v1/spool?location=PM-DB-9",
     "couldn't read PM-DB-9 at Spoolman's address"),
    ("HTTPConnectionPool(host='192.168.1.29', port=7913): something FCC has no words for",
     "Spoolman's address: something FCC has no words for"),
    ("proxy said 192.168.1.29:7913 is down", "proxy said Spoolman's address is down"),
    ("version 0.27.1 is too old", "version 0.27.1 is too old"),
], ids=["url", "pool", "ip_and_port", "a_version_is_no_address"])
def test_text_it_doesnt_know_keeps_no_address(text, words):
    """RED on 508843bc (but the version): the address came back with the text."""
    assert spoolman_api.refusal_words(text) == words


def test_what_spoolman_said_keeps_no_address_either():
    """A proxy's plain-text body in an HTTP refusal."""
    words = spoolman_api.refusal_words("HTTP 502: upstream http://192.168.1.29:7913 refused the connection")
    assert words == "Spoolman refused it: upstream Spoolman's address refused the connection", words


@pytest.mark.parametrize("text", [
    "Failed to parse: http://192.168.1.29:79 13/api/v1/spool/5",
    "HTTPSConnectionPool(host='spoolman.lan', port=443): Max retries exceeded with url: /x "
    "(Caused by SSLError('[SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1000)'))",
    "HTTPConnectionPool(host='192.168.1.29', port=7913): Max retries exceeded with url: /x "
    "(Caused by NewConnectionError('Failed to establish a new connection: [WinError 10061]'))",
    "503 Server Error: Service Unavailable for url: http://192.168.1.29:7913/api/v1/spool",
    "anything at all, said by https://spoolman.lan:7913/api",
])
def test_no_address_ever_reaches_a_person(text):
    words = spoolman_api.refusal_words(text)
    assert not ADDRESS.search(words), words
