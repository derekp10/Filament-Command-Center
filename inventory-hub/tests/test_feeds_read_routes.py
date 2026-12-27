"""The routes behind a dryer box's 🔗 Slot → Toolhead Feeds say when FCC couldn't read the locations
file, in words, and never answer as if there were nothing in it.

- GET /api/dryer_box/<id>/bindings said "not_a_dryer_box" of a real box, and the page drew it as a
  box whose slots feed nothing.
- GET /api/printer_map said the printers have no toolheads, 200, and the page kept that for its life.
- PUT /api/dryer_box/<id>/bindings refused every toolhead ("not registered in printer_map"), and
  said that of one no printer has any more, which the page now shows and sends as it is.

The page's half is tests/test_feeds_read_page.py. RED on 1cddaa0d, but for the cases named as pins.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as app_module  # noqa: E402
import locations_db  # noqa: E402
import state  # noqa: E402

ROWS = [
    {"LocationID": "XL", "Type": "Printer", "Name": "XL",
     "toolheads": [{"location_id": "XL-1", "position": 0}, {"location_id": "XL-2", "position": 1}]},
    {"LocationID": "XL-1", "Type": "Tool Head", "Max Spools": "1"},
    {"LocationID": "XL-2", "Type": "Tool Head", "Max Spools": "1"},
    {"LocationID": "LR-MDB-1", "Type": "Dryer Box", "Max Spools": "2",
     "extra": {"slot_targets": {"1": "xl-1", "2": None}, "slot_order": "RTL"}},
    {"LocationID": "ODD-DB", "Type": "Dryer Box", "Max Spools": "2", "extra": "a hand edit"},
    {"LocationID": "SHELF-1", "Type": "Shelf", "Max Spools": "9"},
]
SAID = "Couldn't read the locations file, so {}. Try again in a moment."


@pytest.fixture
def client():
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


@pytest.fixture
def locs(tmp_path, monkeypatch):
    f = tmp_path / "locations.json"
    f.write_text(json.dumps(ROWS), encoding="utf-8")
    monkeypatch.setattr(locations_db, "JSON_FILE", str(f))
    return f


@pytest.fixture
def log(monkeypatch):
    lines = []
    monkeypatch.setattr(state, "add_log_entry", lambda msg, category="INFO", color_hex=None, meta=None: lines.append((category, msg)))
    return lines


@pytest.fixture(params=["refused", "not JSON"])
def unread(request, locs, monkeypatch):
    """The file is there and can't be read: a backup holds it, or its JSON is broken."""
    if request.param == "not JSON":
        locs.write_text("[{", encoding="utf-8")
        return locs
    import builtins
    real = builtins.open

    def refuse(file, *a, **k):
        if str(file) == str(locs):
            raise PermissionError(13, "Permission denied", str(file))
        return real(file, *a, **k)

    monkeypatch.setattr(builtins, "open", refuse)
    return locs


def test_a_boxs_feeds_are_answered_as_they_are_stored(client, locs):
    """A pin, but for the hand-edited row, which answered an HTML 500."""
    r = client.get("/api/dryer_box/lr-mdb-1/bindings")
    assert (r.status_code, r.get_json()["slot_order"]) == (200, "rtl")
    assert {k: (v or "").upper() for k, v in r.get_json()["slot_targets"].items()} == {"1": "XL-1", "2": ""}
    r = client.get("/api/dryer_box/ODD-DB/bindings")
    assert (r.status_code, r.get_json()["slot_targets"], r.get_json()["slot_order"]) == (200, {}, "ltr")


@pytest.mark.parametrize("place", ["SHELF-1", "NOWHERE-1"])
def test_a_place_that_isnt_a_dryer_box_is_said_in_words(client, locs, place):
    r = client.get(f"/api/dryer_box/{place}/bindings")
    assert (r.status_code, r.get_json()["error"]) == (404, "not_a_dryer_box")
    assert r.get_json()["msg"] == f"{place} isn't a dryer box in FCC any more, so it has no feeds."


def test_a_boxs_feeds_with_the_file_unread_are_no_missing_box(client, unread):
    r = client.get("/api/dryer_box/LR-MDB-1/bindings")
    assert (r.status_code, r.get_json()) == (502, {"error": "locations_unread", "msg": SAID.format("FCC can't show LR-MDB-1's feeds")})


def test_the_toolheads_with_the_file_unread_are_no_empty_list(client, unread):
    r = client.get("/api/printer_map")
    assert (r.status_code, r.get_json()) == (502, {"error": "locations_unread", "msg": SAID.format("FCC can't list the toolheads")})


def test_the_toolheads_are_listed_as_before(client, locs):
    """A pin."""
    assert client.get("/api/printer_map").get_json()["printers"] == {
        "XL": [{"location_id": "XL-1", "position": 0}, {"location_id": "XL-2", "position": 1}]}


def test_a_save_with_the_file_unread_says_so_and_changes_nothing(client, unread, log):
    before = unread.read_bytes()
    r = client.put("/api/dryer_box/LR-MDB-1/bindings", json={"slot_targets": {"1": "XL-2"}})
    assert (r.status_code, r.get_json()) == (502, {"error": "locations_unread", "msg": SAID.format("LR-MDB-1's feeds weren't saved")})
    assert log == [("ERROR", "❌ Feeds of <b>LR-MDB-1</b> weren't saved: FCC couldn't read the locations file.")]
    assert unread.read_bytes() == before


def test_a_file_that_goes_unread_between_the_check_and_the_save_is_said_too(client, locs, log, monkeypatch):
    real = locations_db.get_active_printer_map

    def then_the_disk_refuses(*a):
        monkeypatch.setattr(locations_db, "load_locations_list", refused)
        return real(*a)

    def refused():
        locations_db._LAST_READ.failed = True
        return []

    monkeypatch.setattr(locations_db, "get_active_printer_map", then_the_disk_refuses)
    before = locs.read_bytes()
    r = client.put("/api/dryer_box/LR-MDB-1/bindings", json={"slot_targets": {"1": "XL-2"}})
    assert (r.status_code, [e["reason"] for e in r.get_json()["errors"]]) == (
        400, ["couldn't read the locations file, so nothing was saved: try again in a moment"])
    assert locs.read_bytes() == before


@pytest.mark.parametrize("gone", ["OLD-9", "PRINTER:OLD", "XL"])
def test_a_feed_no_printer_has_is_refused_in_words(client, locs, log, gone):
    before = locs.read_bytes()
    r = client.put("/api/dryer_box/LR-MDB-1/bindings", json={"slot_targets": {"1": "XL-2", "2": gone}})
    assert (r.status_code, r.get_json()["errors"]) == (
        400, [{"slot": "2", "target": gone, "reason": "not in your printers any more: pick another toolhead, or None"}])
    assert log[-1] == ("ERROR", f"❌ Feeds save rejected on <b>LR-MDB-1</b>: slot 2 → {gone}: not in your printers any more: "
                                "pick another toolhead, or None")
    assert locs.read_bytes() == before


def test_a_save_still_saves(client, locs, log):
    """A pin."""
    r = client.put("/api/dryer_box/LR-MDB-1/bindings", json={"slot_targets": {"1": "XL-2", "2": None}})
    assert (r.status_code, r.get_json()["slot_targets"]) == (200, {"1": "XL-2"})
    box = next(x for x in json.loads(locs.read_text(encoding="utf-8")) if x["LocationID"] == "LR-MDB-1")
    assert box["extra"] == {"slot_targets": {"1": "XL-2"}, "slot_order": "RTL"}
