"""Group 67.3 (C7): a refused slot-order save says why, in words, in the Activity Log
and to the page.

PUT /api/dryer_box/<id>/slot_order answered a refusal as a 400 with no line anywhere
("location not found", "type 'Shelf' is not a Dryer Box"), and the page never read the
answer, so the box looked turned until a reload. Now each refusal is a sentence a
person reads (locations_db.set_dryer_box_slot_order) and the route writes it as one
WARNING Activity Log line. The id comes from the URL and the words echo the request,
so the line escapes both; the success line escapes the id too. A locations file FCC
couldn't read is never "no such location" (Group 67.6's rule), a corrupt one answers
words instead of a 500, a row FCC can't key is skipped and kept, and a body that
isn't an object is "no slot order was sent".

The page half is tests/test_slot_order_page_67_3_js.py. RED on 508843bc where the case
says so.
"""
from __future__ import annotations

import copy
import json
import os
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import locations_db  # noqa: E402
import state  # noqa: E402

ROWS = [
    {"LocationID": "LR-MDB-1", "Type": "Dryer Box", "Max Spools": "4", "Name": "box", "extra": {}},
    {"LocationID": "A&B<i>-DB", "Type": "Dryer Box", "Max Spools": "2", "Name": "odd", "extra": {}},
    {"LocationID": "SHELF-1", "Type": "Shelf", "Name": "shelf", "extra": {}},
    {"LocationID": "NOTYPE-1", "Name": "no type", "extra": {}},
]


@pytest.fixture
def client():
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


@pytest.fixture
def log(monkeypatch):
    lines = []
    monkeypatch.setattr(state, "add_log_entry",
                        lambda msg, category="INFO", color_hex=None, meta=None: lines.append((category, msg)))
    return lines


@pytest.fixture
def store():
    box = {"rows": copy.deepcopy(ROWS), "saves": 0}

    def _save(rows):
        box["rows"] = copy.deepcopy(rows)
        box["saves"] += 1
        return True

    with patch.object(locations_db, "load_locations_list", side_effect=lambda: copy.deepcopy(box["rows"])), \
         patch.object(locations_db, "save_locations_list", side_effect=_save):
        yield box


def _put(client, loc_id, body):
    from urllib.parse import quote
    return client.put(f"/api/dryer_box/{quote(loc_id, safe='')}/slot_order",
                      data=json.dumps(body), content_type="application/json")


def _refused(resp):
    assert resp.status_code == 400, (resp.status_code, resp.get_data(as_text=True)[:300])
    body = resp.get_json()
    assert body["error"] == "invalid_request"
    return body["msg"]


def test_a_bad_order_is_said_and_logged_escaped(client, store, log):
    """RED on 508843bc: no line anywhere."""
    msg = _refused(_put(client, "LR-MDB-1", {"order": "<b>up</b>"}))
    assert msg == "'<b>up</b>' isn't a slot order (it is ltr or rtl), so nothing was saved.", msg
    [(level, line)] = log
    assert level == "WARNING", log
    assert line == ("⚠️ Slot order for <b>LR-MDB-1</b> wasn't saved: '&lt;b&gt;up&lt;/b&gt;' isn't a slot "
                    "order (it is ltr or rtl), so nothing was saved."), line
    assert store["saves"] == 0


def test_a_long_order_is_cut_in_the_words(client, store, log):
    msg = _refused(_put(client, "LR-MDB-1", {"order": "x" * 300}))
    assert msg == "'" + "x" * 40 + "…' isn't a slot order (it is ltr or rtl), so nothing was saved.", msg


@pytest.mark.parametrize("body", [{}, {"order": ""}, {"order": None}, [1, 2], "rtl"],
                         ids=["no_key", "blank", "null", "a_list", "a_string"])
def test_no_order_is_said(client, store, log, body):
    """RED on 508843bc for a body that isn't an object: an HTML 500 (`'list' object
    has no attribute 'get'`)."""
    msg = _refused(_put(client, "LR-MDB-1", body))
    assert msg == "No slot order was sent (it is ltr or rtl), so nothing was saved.", msg
    assert [lv for lv, _ in log] == ["WARNING"]


def test_no_such_location_is_said_in_words(client, store, log):
    """RED on 508843bc: "location not found", and no line."""
    msg = _refused(_put(client, "A&B<s>", {"order": "rtl"}))
    assert msg == "There is no location A&B<s> in FCC, so its slot order wasn't saved.", msg
    [(level, line)] = log
    assert level == "WARNING" and "<b>A&amp;B&lt;s&gt;</b>" in line and "A&B<s>" not in line, line
    assert "There is no location A&amp;B&lt;s&gt; in FCC" in line, line


@pytest.mark.parametrize("loc_id, words", [
    ("SHELF-1", "SHELF-1's Type is Shelf, not Dryer Box, so it has no slot order to save."),
    ("NOTYPE-1", "NOTYPE-1 has no Type, so it isn't a Dryer Box and has no slot order to save."),
], ids=["shelf", "no_type"])
def test_a_place_that_isnt_a_dryer_box_is_said(client, store, log, loc_id, words):
    """RED on 508843bc: "type 'Shelf' is not a Dryer Box" / "type 'None' …", no line."""
    assert _refused(_put(client, loc_id, {"order": "rtl"})) == words
    assert [lv for lv, _ in log] == ["WARNING"]


def test_an_unreadable_file_is_never_no_such_location(client, log):
    """The disk refused the file: load_locations_list answers [] and marks the read
    failed. RED on 508843bc: "location not found"."""
    def _load():
        locations_db._LAST_READ.failed = True
        return []
    with patch.object(locations_db, "load_locations_list", side_effect=_load), \
         patch.object(locations_db, "save_locations_list") as save:
        msg = _refused(_put(client, "LR-MDB-1", {"order": "rtl"}))
    assert msg == ("Couldn't read the locations file, so LR-MDB-1's slot order wasn't saved. "
                   "Try again in a moment."), msg
    save.assert_not_called()
    locations_db.forget_read_failure()


def test_a_corrupt_file_answers_words_not_a_500(client, log):
    """RED on 508843bc: LocationsCorruptError raised out of the route."""
    err = locations_db.LocationsCorruptError(
        "locations.json", json.JSONDecodeError("Expecting value", '{"a": }', 6))
    with patch.object(locations_db, "load_locations_list", side_effect=err), \
         patch.object(locations_db, "save_locations_list") as save:
        msg = _refused(_put(client, "LR-MDB-1", {"order": "rtl"}))
    assert msg == ("Couldn't read the locations file (it isn't valid JSON: hub.log says where), "
                   "so LR-MDB-1's slot order wasn't saved."), msg
    save.assert_not_called()


def test_a_refused_save_is_said(client, log):
    with patch.object(locations_db, "load_locations_list", side_effect=lambda: copy.deepcopy(ROWS)), \
         patch.object(locations_db, "save_locations_list", return_value=False):
        msg = _refused(_put(client, "LR-MDB-1", {"order": "rtl"}))
    assert "save failed" in msg.lower() and "LR-MDB-1" in msg, msg
    assert msg == ("The save failed: FCC couldn't write the locations file, so LR-MDB-1's slot order "
                   "wasn't saved. hub.log says why."), msg


def test_a_row_fcc_cant_key_is_skipped_and_kept(client, log):
    """Group 67.6's rule in _find_location: a row that isn't an object is skipped,
    never raised on, and the save writes it back as it was. RED on 508843bc: an HTML
    500 (`'str' object has no attribute 'get'`)."""
    rows = ["not a row", 7] + copy.deepcopy(ROWS)
    saved = {}

    def _save(new):
        saved["rows"] = copy.deepcopy(new)
        return True
    with patch.object(locations_db, "load_locations_list", side_effect=lambda: copy.deepcopy(rows)), \
         patch.object(locations_db, "save_locations_list", side_effect=_save):
        resp = _put(client, "LR-MDB-1", {"order": "rtl"})
    assert resp.status_code == 200, resp.get_data(as_text=True)[:300]
    assert saved["rows"][:2] == ["not a row", 7], saved["rows"][:3]
    assert saved["rows"][2]["extra"]["slot_order"] == "rtl"


def test_the_success_line_escapes_the_id(client, store, log):
    """RED on 508843bc: `<b>A&B<i>-DB</b>` went into the log's HTML as it was."""
    resp = _put(client, "A&B<i>-DB", {"order": "RTL"})
    assert resp.status_code == 200 and resp.get_json() == {"location": "A&B<i>-DB", "order": "rtl"}
    [(level, line)] = log
    assert level == "INFO" and line == "🔁 Slot order for <b>A&amp;B&lt;i&gt;-DB</b> set to RTL", line
