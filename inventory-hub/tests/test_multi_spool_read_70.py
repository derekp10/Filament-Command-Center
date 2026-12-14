"""Group 70.4 (b): 🧵 Find Multi-Spool Filaments reads the spool list strictly.

/api/get_multi_spool_filaments answered [] when Spoolman didn't answer, answered an
error, or sent something that isn't a list, and the page said "No Multi-Spool
Filaments Found": the words of a good read that found none. It now reads through
spoolman_api.read_spool_list and answers a list it couldn't read as 502
{read_ok: false, error}, with a hub.log WARNING; a good read is the bare list, as
before. The page's words are pinned by tests/test_multi_spool_page_70_js.py.

The real route over the repo's Spoolman fake. Red on dev b9d62439: the three reads
that fail.
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import spoolman_api  # noqa: E402
from spoolman_extra_fake import SpoolmanHTTPFake  # noqa: E402

SM = "http://spoolman.test:7913"


@pytest.fixture
def sm(monkeypatch):
    fake = SpoolmanHTTPFake()
    monkeypatch.setattr(spoolman_api.config_loader, "get_api_urls", lambda: (SM, "http://fb.test"))
    monkeypatch.setattr(spoolman_api.requests, "get", fake.get)
    return fake


def _get():
    res = app_module.app.test_client().get("/api/get_multi_spool_filaments")
    return res.status_code, res.get_json()


def _spool(fake, sid, fid, name="Galaxy Black"):
    fake.add("spool", sid, filament={"id": fid, "name": name, "vendor": {"id": 1, "name": "Acme"}})


def test_a_list_spoolman_answers_with_an_error_is_no_none_found(sm):
    sm.list_reads_fail = True
    status, body = _get()
    assert status == 502
    assert body == {"read_ok": False, "error": "Spoolman answered HTTP 503"}


def test_no_answer_is_no_none_found(sm):
    sm.down = True
    status, body = _get()
    assert status == 502 and body["read_ok"] is False
    assert body["error"].startswith("Spoolman didn't answer")


def test_an_answer_that_isnt_a_list_is_no_none_found(sm):
    sm.script("GET", "/api/v1/spool", (200, {"detail": "boom"}))
    status, body = _get()
    assert status == 502
    assert body == {"read_ok": False, "error": "Spoolman's answer wasn't a list"}


def test_a_good_read_with_none_is_an_empty_list(sm):
    """Guard (green on the base too): one spool per filament is none to show."""
    _spool(sm, 1, 7)
    _spool(sm, 2, 8)
    assert _get() == (200, [])


def test_a_good_read_lists_the_filaments_with_several_spools(sm):
    """Guard (green on the base too)."""
    _spool(sm, 1, 7)
    _spool(sm, 2, 7)
    _spool(sm, 3, 8)
    assert _get() == (200, [{"id": 7, "display": "Acme - Galaxy Black", "count": 2, "spool_ids": [1, 2]}])
