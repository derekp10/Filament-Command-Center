"""Group 67.5: the attributes manager's refusals in words, and Remove (HIDE) hides
nothing after a partial failure (C8).

Bulk add / remove (/api/filament_attributes/bulk_set): a refused write's `msg` was
LAST_SPOOLMAN_ERROR as it was ("HTTP 422: {…}", requests' words with Spoolman's
address), and a call where every filament failed had no top-level `msg`, so the page
toasted "Bulk-set failed: unknown". Now each `msg` is in refusal_words' words, the
answer names the failures (`failed_words`, grouped by reason), a call that changed
nothing says so in `msg`, and the Activity Log's WARNING line names each filament with
its raw text, escaped.

Remove a tag (HIDE, /api/filament_attributes/remove_choice): it hid the tag whenever
one strip landed, so a filament whose strip failed kept a tag no picker showed. Now
any failure hides nothing: the answer says which filaments kept it and why, and a
second Remove strips only those (the only carriers left), then hides it.

On the repo's Spoolman fake (tests/spoolman_extra_fake.py), with the real routes and
the real update_filament. RED on 508843bc where the case says so.
"""
from __future__ import annotations

import json
import os
import sys

import pytest
import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import attr_migration  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402
from spoolman_extra_fake import SpoolmanHTTPFake  # noqa: E402

SM = "http://spoolman.test:7913"
FIELDS = {"filament": [{"key": "filament_attributes", "name": "Filament Attributes", "field_type": "choice",
                        "multi_choice": True, "choices": ["Basic", "Doomed", "Silk"]}]}
LOCKED = (500, {"message": "database is locked"})
UNREACHED = requests.exceptions.ConnectionError(
    "HTTPConnectionPool(host='192.168.1.29', port=7913): Max retries exceeded with url: /api/v1/filament/2 "
    "(Caused by NewConnectionError('Failed to establish a new connection: [WinError 10061]'))")


@pytest.fixture
def client():
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as c:
        yield c


@pytest.fixture
def sm(monkeypatch):
    fake = SpoolmanHTTPFake(fields=FIELDS)
    for fid, attrs in ((1, ["Basic", "Doomed"]), (2, ["Doomed"]), (3, ["Doomed", "Silk"]), (4, ["Basic"])):
        fake.add("filament", fid, {"filament_attributes": json.dumps(attrs)}, name=f"PLA {fid}", material="PLA")
    monkeypatch.setattr(app_module.config_loader, "get_api_urls", lambda: (SM, "http://fb.test"))
    monkeypatch.setattr(requests, "get", fake.get)
    monkeypatch.setattr(requests, "patch", fake.patch)
    monkeypatch.setattr(spoolman_api, "_RAW_EXTRAS_RETRY_DELAY_S", 0)
    for name in ("_FIELD_SCHEMA_CACHE", "_SPOOLMAN_VERSION_CACHE"):
        getattr(spoolman_api, name).clear()
    lines = []
    monkeypatch.setattr(state, "add_log_entry",
                        lambda msg, category="INFO", color_hex=None, meta=None: lines.append((category, msg)))
    fake.lines = lines
    return fake


def _attrs(fake, fid):
    return json.loads(fake.records["filament"][fid]["extra"]["filament_attributes"])


def _bulk(client, ids, **op):
    r = client.post("/api/filament_attributes/bulk_set", json=dict({"filament_ids": ids}, **op))
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    return r.get_json()


# --- bulk add / remove ------------------------------------------------------------

def test_a_refused_write_is_said_in_words_and_logged_raw(client, sm):
    """RED on 508843bc: the msg was "HTTP 500: {"message": "database is locked"}"."""
    sm.script("PATCH", "/api/v1/filament/2", LOCKED)
    body = _bulk(client, [1, 2], add=["Silk"])
    assert body["success"] is True and body["updated"] == 1, body
    assert body["errors"] == [{"id": 2, "msg": "Spoolman refused it: database is locked"}]
    assert body["failed_words"] == "#2 (Spoolman refused it: database is locked)"
    assert "msg" not in body, "a call that changed something needs no top-level msg"
    [(level, line)] = sm.lines
    assert level == "WARNING" and "1 error(s)" in line, line
    assert line.endswith(': #2 (HTTP 500: {"message": "database is locked"}).'), line


def test_nothing_changed_has_a_top_level_msg(client, sm):
    """RED on 508843bc: no msg, so the page toasted "Bulk-set failed: unknown"."""
    for fid in (1, 2, 3):
        sm.script("PATCH", f"/api/v1/filament/{fid}", LOCKED)
    body = _bulk(client, [1, 2, 3, 99], remove=["Doomed"])
    assert body["success"] is False, body
    assert body["msg"] == ("Couldn't change any of the 4 filaments: #1, #2 and #3 (Spoolman refused it: "
                           "database is locked); #99 (filament not found)."), body["msg"]


def test_one_filament_is_named_in_the_singular(client, sm):
    sm.script("PATCH", "/api/v1/filament/2", UNREACHED)
    body = _bulk(client, [2], remove=["Doomed"])
    assert body["msg"] == "Couldn't change filament #2 (FCC couldn't reach Spoolman).", body["msg"]
    assert "192.168" not in json.dumps(body), "no address reaches the page"
    [(level, line)] = sm.lines
    assert "192.168.1.29" in line, "the log line keeps the full text"


def test_past_three_under_one_reason_they_are_counted(client, sm):
    for fid in (5, 6, 7, 8):
        sm.add("filament", fid, {"filament_attributes": json.dumps(["Basic"])}, name=f"PLA {fid}", material="PLA")
        sm.script("PATCH", f"/api/v1/filament/{fid}", LOCKED)
    body = _bulk(client, [5, 6, 7, 8], add=["Silk"])
    assert body["msg"] == ("Couldn't change any of the 4 filaments: 4 filaments (Spoolman refused it: "
                           "database is locked)."), body["msg"]
    [(level, line)] = sm.lines
    for fid in (5, 6, 7, 8):
        assert f"#{fid} (HTTP 500" in line, "the log line names each"


def test_the_log_line_escapes_typed_tags_and_spoolmans_text(client, sm):
    sm.script("PATCH", "/api/v1/filament/4", (422, {"detail": [{"msg": "<b>bad</b> & worse"}]}))
    _bulk(client, [4], add=["Silk <Gold>"])
    [(level, line)] = sm.lines
    assert "<Gold>" not in line and "Silk &lt;Gold&gt;" in line, line
    assert "<b>" not in line and "&lt;b&gt;bad&lt;/b&gt; &amp; worse" in line, line


def test_a_clean_call_is_as_before(client, sm):
    body = _bulk(client, [1, 4], add=["Silk"])
    assert body == {"success": True, "updated": 2, "unchanged": 0, "errors": []}
    assert _attrs(sm, 1) == ["Basic", "Doomed", "Silk"]


# --- Remove a tag (HIDE, C8) ------------------------------------------------------

def _remove(client, choice="Doomed"):
    r = client.post("/api/filament_attributes/remove_choice", json={"choice": choice, "force": True})
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    return r.get_json()


def test_a_partial_strip_hides_nothing_and_says_which_kept_it(client, sm):
    """RED on 508843bc: success, the tag hidden, and #2 kept a tag no picker showed."""
    sm.script("PATCH", "/api/v1/filament/2", LOCKED)
    body = _remove(client)
    assert body["success"] is False and body["mode"] == "hidden" and body["stripped"] == 2, body
    assert attr_migration.load_hidden_choices() == [], "nothing hidden"
    assert body["msg"] == ("Took “Doomed” off 2 of the 3 filaments that had it, but not off #2 "
                           "(Spoolman refused it: database is locked), so it wasn't hidden. Remove it "
                           "again to take it off the rest and hide it."), body["msg"]
    assert _attrs(sm, 1) == ["Basic"] and _attrs(sm, 3) == ["Silk"] and _attrs(sm, 2) == ["Doomed"]
    [(level, line)] = sm.lines
    assert level == "WARNING" and "database is locked" in line and "#2" in line, line


def test_a_second_remove_strips_only_the_rest_then_hides(client, sm):
    sm.script("PATCH", "/api/v1/filament/2", LOCKED)
    _remove(client)
    sm.patches.clear()
    sm.lines.clear()
    body = _remove(client)
    assert body["success"] is True and body["stripped"] == 1, body
    assert [(entity, fid) for entity, fid, _ in sm.patches] == [("filament", 2)], sm.patches
    assert attr_migration.load_hidden_choices() == ["Doomed"]
    assert _attrs(sm, 2) == []


def test_a_strip_that_fails_everywhere_is_said_in_words(client, sm):
    for fid in (1, 2, 3):
        sm.script("PATCH", f"/api/v1/filament/{fid}", UNREACHED)
    body = _remove(client)
    assert body["success"] is False and body["stripped"] == 0, body
    assert body["msg"] == ("Couldn't take “Doomed” off #1, #2 and #3 (FCC couldn't reach "
                           "Spoolman), so it wasn't hidden."), body["msg"]
    assert attr_migration.load_hidden_choices() == []
    [(level, line)] = sm.lines
    assert level == "ERROR" and "192.168.1.29" in line, "the line keeps the full text"
    assert "192.168" not in json.dumps(body)


def test_the_hide_lines_escape_the_tag(client, sm, monkeypatch):
    FIELDS_ODD = {"filament": [dict(FIELDS["filament"][0], choices=["Basic", "A<b>&"])]}
    monkeypatch.setattr(sm, "fields", {e: list(fs) for e, fs in FIELDS_ODD.items()})
    sm.records["filament"][2]["extra"]["filament_attributes"] = json.dumps(["A<b>&"])
    sm.script("PATCH", "/api/v1/filament/2", LOCKED)
    _remove(client, "A<b>&")
    [(level, line)] = sm.lines
    assert "<b>" not in line and "A&lt;b&gt;&amp;" in line, line
    sm.lines.clear()
    body = _remove(client, "A<b>&")
    assert body["success"] is True, body
    [(level, line)] = sm.lines
    assert "<b>" not in line and "A&lt;b&gt;&amp;" in line, line
