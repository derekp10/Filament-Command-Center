"""The routes behind a dryer box's 🔗 Slot → Toolhead Feeds say when FCC couldn't read the locations
file, in words, and never answer as if there were nothing in it.

- GET /api/dryer_box/<id>/bindings said "not_a_dryer_box" of a real box, and the page drew it as a
  box whose slots feed nothing.
- GET /api/printer_map said the printers have no toolheads, 200, and the page kept that for its life.
- PUT /api/dryer_box/<id>/bindings refused every toolhead ("not registered in printer_map").
- a toolhead's window: "No dryer box slots are bound to this toolhead yet", an empty list of slots
  to link, and "is not a dryer box" for a slot linked or unlinked, or tapped to load its spool.
A Save that landed is answered from what it saved: read again, a file a backup held by then gave "ltr"
for a box just turned, and no feeds for one just given some.
A feed to a toolhead that is gone (its row deleted, or no printer lists it) stays as it is, with a
warning, whatever else of the box is saved: linking another slot of its box was refused for it.
Two slots of one box linked or unlinked together are both saved: the second put the first one's feed back.

The page's half is tests/test_feeds_read_page.py. RED on 1cddaa0d, but for the cases named as pins.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import quote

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


@pytest.mark.parametrize("url, cant", [("/api/printer_map", "FCC can't list the toolheads"),
                                       ("/api/dryer_boxes/slots", "FCC can't list the dryer boxes' slots"),
                                       ("/api/machine/XL/toolhead_slots", "FCC can't tell which slots feed its toolheads")])
def test_a_list_with_the_file_unread_is_no_empty_list(client, unread, url, cant):
    r = client.get(url)
    assert (r.status_code, r.get_json()) == (502, {"error": "locations_unread", "msg": SAID.format(cant)})


def test_the_toolheads_are_listed_as_before(client, locs):
    """A pin."""
    assert client.get("/api/printer_map").get_json()["printers"] == {
        "XL": [{"location_id": "XL-1", "position": 0}, {"location_id": "XL-2", "position": 1}]}


def test_why_the_file_couldnt_be_read_is_in_the_servers_log(client, unread, monkeypatch):
    said = []
    monkeypatch.setattr(state.logger, "warning", lambda msg, *a: said.append(msg))
    client.get("/api/printer_map")
    assert len(said) == 1 and "locations.json couldn't be read (" in said[0] and "so FCC can't list the toolheads" in said[0], said


ODD = "<i>old</i> & odd"             # an id from before FCC refused such characters


@pytest.mark.parametrize("url, body", [("bindings", {"slot_targets": {"1": "NO<b>PE"}}), ("bindings", {}), ("bindings", {"slot_targets": {"2": "OLD-9<b>"}}),
                                       ("bindings/1", {"target": "NO<b>PE"}), ("bindings/2", {"target": None, "expected_target": "XL-1"}), ("bindings/1", {"target": "XL-1"})])
def test_the_activity_log_draws_a_places_id_as_text(client, locs, log, url, body):
    """The log draws HTML. RED on 1cddaa0d, the Save of a full box and of one slot alike."""
    rows = json.loads(locs.read_text(encoding="utf-8"))
    rows.append({"LocationID": ODD, "Type": "Dryer Box", "Max Spools": "2", "extra": {"slot_targets": {"2": "OLD-9<b>"}}})
    locs.write_text(json.dumps(rows), encoding="utf-8")
    client.put(f"/api/dryer_box/{quote(ODD, safe='')}/{url}", json=body)
    assert log
    for _, msg in log:
        assert "<i>" not in msg and "<B>" not in msg and msg.count("<b>") == msg.count("</b>"), msg
        assert "&lt;i&gt;old&lt;/i&gt; &amp; odd" in msg, msg


@pytest.mark.parametrize("url", ["bindings", "bindings/1"])
def test_a_place_that_isnt_there_is_text_in_the_log_too(client, locs, log, url):
    for text in (locs.read_text(encoding="utf-8"), "[{"):              # no such place, then no file FCC can read
        locs.write_text(text, encoding="utf-8")
        client.put(f"/api/dryer_box/{quote(ODD, safe='')}/{url}", json={"slot_targets": {}, "target": "XL-1"})
        assert "<i>" not in log.pop()[1]


@pytest.mark.parametrize("url, body", [("bindings", {"slot_targets": {"1": "XL-2"}}), ("bindings/2", {"target": "XL-2"}), ("bindings/1", {"target": None})])
def test_a_save_with_the_file_unread_says_so_and_changes_nothing(client, unread, log, url, body):
    before = unread.read_bytes()
    r = client.put(f"/api/dryer_box/LR-MDB-1/{url}", json=body)
    assert (r.status_code, r.get_json()) == (502, {"error": "locations_unread", "msg": SAID.format("LR-MDB-1's feeds weren't saved")})
    assert log == [("ERROR", "❌ Couldn't read the locations file, so LR-MDB-1's feeds weren't saved.")]
    assert unread.read_bytes() == before


@pytest.mark.parametrize("url, body, key, want", [
    ("bindings", {"slot_targets": {"1": " xl-2", "2": None}}, "slot_targets", {"1": "XL-2"}),
    ("bindings/2", {"target": "xl-2"}, "slot_targets", {"1": "XL-1", "2": "XL-2"}),
    ("slot_order", {"order": "RTL"}, "order", "rtl"),
])
def test_a_save_that_landed_is_answered_as_it_was_saved(client, locs, log, monkeypatch, url, body, key, want):
    """A backup holds the file right after FCC wrote it. A box just turned was drawn the old way round."""
    save = locations_db.save_locations_list

    def then_the_disk_refuses(rows):
        saved = save(rows)
        monkeypatch.setattr(locations_db, "load_locations_list", _refused)
        return saved

    monkeypatch.setattr(locations_db, "save_locations_list", then_the_disk_refuses)
    r = client.put(f"/api/dryer_box/LR-MDB-1/{url}", json=body)
    assert (r.status_code, r.get_json().get(key)) == (200, want)
    assert _extra(locs)["slot_order" if key == "order" else key] == want
    assert key != "order" or "set to RTL" in log[-1][1], log


def _refused():
    """The disk refuses the file, as load_locations_list answers it."""
    locations_db._LAST_READ.failed = True
    return []


@pytest.mark.parametrize("url, sent, action", [("quickswap", {"toolhead": "XL-1", "box": "LR-MDB-1", "slot": "1"}, "quickswap_failed"),
                                               ("quickswap/return", {"toolhead": "XL-1"}, "return_failed")])
def test_a_slot_tapped_or_a_return_with_the_file_unread_says_so_and_moves_nothing(client, unread, log, monkeypatch, url, sent, action):
    """"Not a dryer box", "not a registered toolhead", or an HTML 500. The page shows `error`."""
    monkeypatch.setattr(app_module.logic, "perform_smart_move", lambda *a, **k: pytest.fail("a spool was moved"))
    r = client.post(f"/api/{url}", json=sent)
    assert (r.status_code, r.get_json()["action"], r.get_json()["error"]) == (502, action, SAID.format("nothing was moved")), r.get_data(as_text=True)[:200]
    assert log == [("ERROR", "❌ Couldn't read the locations file, so nothing was moved.")]


def test_a_boxs_slot_order_with_the_file_unread_is_no_missing_box(client, unread):
    r = client.get("/api/dryer_box/LR-MDB-1/slot_order")
    assert (r.status_code, r.get_json()) == (502, {"error": "locations_unread", "msg": SAID.format("FCC can't show LR-MDB-1's slot order")})


def test_a_file_that_goes_unread_between_the_check_and_the_save_is_said_too(client, locs, log, monkeypatch):
    real = locations_db.get_active_printer_map

    def then_the_disk_refuses(*a):
        monkeypatch.setattr(locations_db, "load_locations_list", _refused)
        return real(*a)

    monkeypatch.setattr(locations_db, "get_active_printer_map", then_the_disk_refuses)
    before = locs.read_bytes()
    r = client.put("/api/dryer_box/LR-MDB-1/bindings", json={"slot_targets": {"1": "XL-2"}})
    assert (r.status_code, [e["reason"] for e in r.get_json()["errors"]]) == (
        400, ["couldn't read the locations file, so nothing was saved: try again in a moment"])
    assert locs.read_bytes() == before


GONE = "not a toolhead FCC knows (pick another, or None)"


def _extra(locs):
    return next(x for x in json.loads(locs.read_text(encoding="utf-8")) if isinstance(x, dict) and x["LocationID"] == "LR-MDB-1")["extra"]


def _box(locs):
    return _extra(locs)["slot_targets"]


@pytest.mark.parametrize("gone", ["OLD-9", "PRINTER:OLD", "XL"])
def test_a_feed_no_printer_has_is_refused_in_words(client, locs, log, gone):
    before = locs.read_bytes()
    r = client.put("/api/dryer_box/LR-MDB-1/bindings", json={"slot_targets": {"1": "XL-2", "2": gone}})
    assert (r.status_code, r.get_json()["errors"]) == (400, [{"slot": "2", "target": gone, "reason": GONE}])
    assert log[-1] == ("ERROR", f"❌ Feeds save rejected on <b>LR-MDB-1</b>: slot 2 → {gone}: {GONE}")
    assert locs.read_bytes() == before


@pytest.mark.parametrize("url, body, after", [
    ("bindings", {"slot_targets": {"1": "XL-2", "2": "old-9"}}, {"1": "XL-2", "2": "OLD-9"}),
    ("bindings", {"slot_targets": {"1": "XL-1", "2": None}}, {"1": "XL-1"}),
    ("bindings/1", {"target": "XL-2"}, {"1": "XL-2", "2": "OLD-9"}),
    ("bindings/1", {"target": None}, {"2": "OLD-9"}),
    ("bindings/2", {"target": None}, {"1": "XL-1"}),
], ids=["a Save", "a Save that clears it", "another slot linked", "another slot unlinked", "the slot itself unlinked"])
def test_a_feed_to_a_toolhead_that_is_gone_holds_nothing_up(client, locs, log, url, body, after):
    rows = json.loads(locs.read_text(encoding="utf-8"))
    rows[3]["extra"]["slot_targets"] = {"1": "XL-1", "2": "OLD-9"}
    locs.write_text(json.dumps(rows), encoding="utf-8")
    r = client.put(f"/api/dryer_box/LR-MDB-1/{url}", json=body)
    assert (r.status_code, _box(locs)) == (200, after), r.get_json()
    kept = [{"slot": "2", "target": "OLD-9", "reason": GONE}] if "2" in after else []
    assert [{**w, "target": w["target"].upper()} for w in r.get_json()["warnings"]] == kept
    assert len([m for c, m in log if c == "WARNING" and GONE in m]) == len(kept)


@pytest.mark.parametrize("odd", [[], ["1"], "", 0])
def test_feeds_that_are_no_feeds_are_refused(client, locs, log, odd):
    """A pin."""
    before = locs.read_bytes()
    assert client.put("/api/dryer_box/LR-MDB-1/bindings", json={"slot_targets": odd}).status_code == 400
    assert locs.read_bytes() == before


def test_a_row_that_is_no_location_holds_nothing_up(client, locs, log):
    """A hand edit: an HTML 500 at a Save, and for a toolhead's slots."""
    locs.write_text(json.dumps(["a hand edit", *ROWS]), encoding="utf-8")
    assert client.put("/api/dryer_box/LR-MDB-1/bindings", json={"slot_targets": {"1": "XL-2"}}).status_code == 200
    assert _box(locs) == {"1": "XL-2"}
    assert client.get("/api/machine/XL/toolhead_slots").get_json()["toolheads"] == {"XL-1": [], "XL-2": [{"box": "LR-MDB-1", "slot": "1"}]}


def test_a_row_that_is_no_location_hides_no_toolheads_slots(locs):
    """The heartbeat's own read of them: an HTML 500 for every widget."""
    locs.write_text(json.dumps(["a hand edit", *ROWS]), encoding="utf-8")
    heads = {"XL-1": {"printer_name": "XL", "position": 0}}
    assert locations_db.get_bindings_for_machine("XL", heads)["toolheads"] == {"XL-1": [{"box": "LR-MDB-1", "slot": "1"}]}


def test_a_save_still_saves(client, locs, log):
    """A pin."""
    r = client.put("/api/dryer_box/LR-MDB-1/bindings", json={"slot_targets": {"1": "XL-2", "2": None}})
    assert (r.status_code, r.get_json()["slot_targets"]) == (200, {"1": "XL-2"})
    assert _extra(locs) == {"slot_targets": {"1": "XL-2"}, "slot_order": "RTL"}


def test_two_slots_of_one_box_saved_together_are_both_saved(client, locs, log, monkeypatch):
    """The second was read before the first was in the file (a slow disk), and wrote the box as it was."""
    import threading
    import time
    client.put("/api/dryer_box/LR-MDB-1/bindings", json={"slot_targets": {"1": "XL-1", "2": "XL-2"}})
    saving, real, answers = threading.Event(), locations_db.save_locations_list, {}

    def slow(rows):
        first = not saving.is_set()
        saving.set()
        if first:
            time.sleep(0.4)
        return real(rows)
    monkeypatch.setattr(locations_db, "save_locations_list", slow)

    def unlink(slot):
        answers[slot] = app_module.app.test_client().put(f"/api/dryer_box/LR-MDB-1/bindings/{slot}", json={"target": None}).get_json()["slot_targets"]
    one, two = (threading.Thread(target=unlink, args=(s,)) for s in ("1", "2"))
    one.start()
    assert saving.wait(5)
    two.start()
    one.join()
    two.join()
    kept = next(r for r in json.loads(locs.read_text(encoding="utf-8")) if r["LocationID"] == "LR-MDB-1")["extra"]["slot_targets"]
    assert (kept, answers) == ({}, {"1": {"2": "XL-2"}, "2": {}})


def test_a_one_slot_save_holds_up_no_other_while_its_request_comes_in(client, locs, log):
    """One whose phone lost its Wi-Fi half-way would have held every save of a location."""
    import io
    import threading
    free = []

    class Body(io.BytesIO):
        def readinto(self, b):
            def other():
                free.append(locations_db._WRITE_LOCK.acquire(timeout=0.5))
                if free[-1]:
                    locations_db._WRITE_LOCK.release()
            t = threading.Thread(target=other)
            t.start()
            t.join()
            return super().readinto(b)
    r = client.put("/api/dryer_box/LR-MDB-1/bindings/2", input_stream=Body(b'{"target": "XL-2"}'), content_type="application/json")
    assert (r.status_code, r.get_json()["slot_targets"]) == (200, {"1": "XL-1", "2": "XL-2"})
    assert free and all(free)
