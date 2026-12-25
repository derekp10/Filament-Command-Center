"""Group 67.6: a stray scan never answers an HTML 500, and a locations file FCC
couldn't read is never read as "no locations".

  - resolve_scan's fallback for a word with no prefix (step 8) read locations.json
    unguarded. A file that isn't valid JSON raised (an HTML 500, which the page
    called "Scan Error", and during an audit "FCC didn't answer"); one the disk
    refused read as no locations ("Unknown Code" for a place that exists); and a
    hand-edited row with no LocationID raised. The slot-label scan's map (C12),
    `/api/locations` and the move engine read the file the same way, so that one
    row broke the dashboard and every move.
  - A file the disk refused read as no locations everywhere: a move onto a head
    went on as if the head were a plain place, and a save that added a row left
    the file holding only that row (every other location gone).
  - A bare-number scan read a Spoolman that didn't answer as "ID Not Found", or
    went on to open the filament of that number when only the spool's read had
    failed; the LEGACY: prefix and a link did the same through the legacy-id
    lookups.

The scans and the move engine run on the repo's Spoolman fake over HTTP
(tests/spoolman_extra_fake.py), on a locations.json of the test's own. "The disk
refused" is modelled as a file FCC has no read permission on: its reads raise
PermissionError, while a save still goes through, as it does in a folder FCC can
write (the atomic save writes a temp file and renames it over the old one).
Red on dev c35c9f17 (git archive) for the reason each case names.
"""
from __future__ import annotations

import builtins
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app import app as flask_app  # noqa: E402
import locations_db  # noqa: E402
import logic  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402
from spoolman_extra_fake import SpoolmanHTTPFake  # noqa: E402

SM = "http://spoolman.test:7913"
CORRUPT = '[{"LocationID": "SHELF-1", "Name": "Shelf 1",'
UNREAD_SCAN = "Couldn't read the locations file, so FCC couldn't check that scan. Scan it again in a moment."
UNREAD_SLOT = "Couldn't read the locations file, so nothing was moved. Scan it again in a moment."
UNREAD_MOVE = "Couldn't read the locations file, so nothing was moved. Try again in a moment."

ROWS = [
    {"LocationID": "BOX-1", "Name": "Box 1", "Type": "Dryer Box", "Max Spools": "4", "extra": {}},
    {"LocationID": "SHELF-1", "Name": "Shelf 1", "Type": "Shelf", "Max Spools": ""},
    {"LocationID": "SHELF-2", "Name": "Shelf 2", "Type": "Shelf", "Max Spools": ""},
]
# Three rows a hand edit can leave: no LocationID, a number, not a row at all.
BAD_ROWS = [{"Name": "A shelf with no id", "Type": "Shelf"},
            {"LocationID": 12, "Name": "A number", "Type": "Shelf"},
            "not a row"]


@pytest.fixture
def client():
    flask_app.config["TESTING"] = True
    return flask_app.test_client()


@pytest.fixture
def locs(tmp_path, monkeypatch):
    """locations.json in a folder of the test's own, holding ROWS."""
    path = tmp_path / "locations.json"
    path.write_text(json.dumps(ROWS), encoding="utf-8")
    monkeypatch.setattr(locations_db, "JSON_FILE", str(path))
    return path


def _ids_on_disk(path):
    with open(path, encoding="utf-8") as f:
        return [r.get("LocationID") if isinstance(r, dict) else r for r in json.load(f)]


@pytest.fixture
def refuse_reads(locs, monkeypatch):
    """The disk refuses to open the test's locations.json for reading; `switch['on']`
    turns that off (a read that failed a moment ago, then works)."""
    switch = {"on": True}
    real_open = builtins.open
    target = os.path.normcase(os.path.abspath(str(locs)))

    def refusing_open(file, mode="r", *a, **k):
        if (switch["on"] and isinstance(file, (str, os.PathLike))
                and not any(c in mode for c in "wax+")
                and os.path.normcase(os.path.abspath(os.fspath(file))) == target):
            raise PermissionError(13, "Permission denied", str(file))
        return real_open(file, mode, *a, **k)

    monkeypatch.setattr(locations_db, "open", refusing_open, raising=False)
    return switch


@pytest.fixture
def logged(monkeypatch):
    """The Activity Log lines as (message, level), and hub.log's warnings."""
    lines, warnings = [], []
    monkeypatch.setattr(state, "add_log_entry",
                        lambda msg, *a, **k: lines.append((msg, a[0] if a else None)))
    real_warning = state.logger.warning
    monkeypatch.setattr(state.logger, "warning",
                        lambda msg, *a, **k: (warnings.append(str(msg)), real_warning(msg, *a, **k)))
    return lines, warnings


def _fake():
    """Spool #57 on SHELF-2 (filament 12, whose legacy id is 39); filament 57 (so a
    spool read that fails can't be taken for a filament's number)."""
    fake = SpoolmanHTTPFake(filters=("filament.id",), fields={
        entity: [{"key": key, "field_type": kind, "name": key} for key, kind in keys.items()]
        for entity, keys in spoolman_api._FCC_EXTRA_FIELD_TYPES.items()})
    fake.add("filament", 12, name="Galaxy Black", external_id="39", vendor=None)
    fake.add("filament", 57, name="Jet Black", external_id="", vendor=None)
    fake.add("spool", 57, filament={"id": 12, "name": "Galaxy Black"}, location="SHELF-2",
             initial_weight=1000, used_weight=100, extra={})
    return fake


@pytest.fixture
def wire(monkeypatch):
    def _wire(fake):
        monkeypatch.setattr(spoolman_api.config_loader, "get_api_urls", lambda: (SM, "http://fb.test"))
        monkeypatch.setattr(spoolman_api.requests, "get", fake.get)
        monkeypatch.setattr(spoolman_api.requests, "patch", fake.patch)
        monkeypatch.setattr(spoolman_api.requests, "delete", fake.delete)
        monkeypatch.setattr(spoolman_api, "_RAW_EXTRAS_RETRY_DELAY_S", 0)
        for name in ("_FIELD_SCHEMA_CACHE", "_SPOOLMAN_VERSION_CACHE"):
            getattr(spoolman_api, name, {}).clear()
        return fake
    return _wire


# ---------------------------------------------------------------------------
# resolve_scan's word fallback (step 8)
# ---------------------------------------------------------------------------

def test_a_word_scan_with_a_corrupt_file_says_couldnt_read(locs, logged):
    """RED on dev: LocationsCorruptError raised out of resolve_scan."""
    lines, warnings = logged
    locs.write_text(CORRUPT, encoding="utf-8")
    assert logic.resolve_scan("SHELF<b>1") == {"type": "error", "msg": UNREAD_SCAN}
    assert lines == [("⚠️ A scan of SHELF&lt;b&gt;1 did nothing: FCC couldn't read the locations "
                      "file to check it.", "WARNING")], lines
    assert any("couldn't read the locations file" in w and "LocationsCorruptError" in w for w in warnings)


def test_a_word_scan_with_a_file_the_disk_refused_says_couldnt_read(locs, refuse_reads, logged):
    """RED on dev: it read as no locations, "Unknown Code (Use LOC: prefix)" for a
    place that exists."""
    assert logic.resolve_scan("SHELF-1") == {"type": "error", "msg": UNREAD_SCAN}


def test_a_word_scan_skips_a_row_it_cant_key_and_names_it(locs, logged):
    """RED on dev: `row['LocationID'].upper()` raised on the row with no id (and on
    the number, and on the string)."""
    _, warnings = logged
    locs.write_text(json.dumps(ROWS[:1] + BAD_ROWS + ROWS[1:]), encoding="utf-8")
    assert logic.resolve_scan("SHELF-2") == {"type": "location", "id": "SHELF-2"}
    assert logic.resolve_scan("nowhere") == {"type": "error", "msg": "Unknown Code (Use LOC: prefix)"}
    said = [w for w in warnings if "row(s) have no LocationID" in w]
    assert said == ["locations.json: 3 row(s) have no LocationID FCC can read (row 2, 3, 4), "
                    "so FCC skips them. Fix them in the file by hand."], warnings


def test_the_scan_route_answers_json_never_an_html_500(locs, client, logged):
    """RED on dev: the route answered Flask's HTML 500, which the page's catch read as
    "Scan Error" (during an audit, "FCC didn't answer")."""
    locs.write_text(CORRUPT, encoding="utf-8")
    r = client.post("/api/identify_scan", json={"text": "SHELF-1"})
    assert r.status_code == 200
    assert r.get_json() == {"type": "error", "msg": UNREAD_SCAN}


# ---------------------------------------------------------------------------
# The slot-label scan (C12)
# ---------------------------------------------------------------------------

@pytest.fixture
def no_move(monkeypatch):
    calls = []
    monkeypatch.setattr(logic, "perform_smart_move", lambda *a, **k: calls.append((a, k)) or {"status": "success"})
    monkeypatch.setattr(state, "GLOBAL_BUFFER", [])
    return calls


@pytest.mark.parametrize("how", ["corrupt", "refused"])
def test_a_slot_label_scan_says_couldnt_read_and_moves_nothing(locs, client, logged, no_move, how, monkeypatch, request):
    """RED on dev: a corrupt file answered an HTML 500, and one the disk refused said
    BOX-1 was no box ("assignment_bad_target", 400)."""
    if how == "corrupt":
        locs.write_text(CORRUPT, encoding="utf-8")
    else:
        request.getfixturevalue("refuse_reads")
    lines, _ = logged
    r = client.post("/api/identify_scan", json={"text": "LOC:BOX-1:SLOT:2"})
    assert r.status_code == 200
    assert r.get_json() == {"type": "error", "msg": UNREAD_SLOT}
    assert no_move == []
    assert ("⚠️ Slot scan <b>BOX-1</b> slot 2 did nothing: FCC couldn't read the locations file.",
            "WARNING") in lines


def test_a_slot_label_scan_skips_a_row_it_cant_key(locs, client, logged, no_move):
    """RED on dev: the map raised on the row with no LocationID (an HTML 500)."""
    locs.write_text(json.dumps(ROWS[:1] + BAD_ROWS + ROWS[1:]), encoding="utf-8")
    r = client.post("/api/identify_scan", json={"text": "LOC:BOX-1:SLOT:2"})
    assert r.status_code < 500
    body = r.get_json()
    assert isinstance(body, dict) and body.get("msg") != UNREAD_SLOT, body
    assert body.get("action") != "assignment_bad_target", body


# ---------------------------------------------------------------------------
# A bare number, the LEGACY: prefix and a link: Spoolman's answer, not a guess
# ---------------------------------------------------------------------------

UNREAD_57 = "Couldn't check 57 with Spoolman, so FCC can't tell what it is. Scan it again in a moment."


def test_a_bare_number_with_spoolman_down_says_couldnt_check(wire, logged):
    """RED on dev: "ID Not Found"."""
    lines, _ = logged
    fake = wire(_fake())
    fake.down = True
    assert logic.resolve_scan("57") == {"type": "error", "msg": UNREAD_57}
    assert lines == [("⚠️ A scan of 57 did nothing: FCC couldn't check it with Spoolman.", "WARNING")]
    assert fake.gets == ["/api/v1/spool/57"], "nothing is guessed after a read that couldn't tell"


def test_a_spool_read_that_failed_never_opens_the_filament_of_that_number(wire, logged):
    """RED on dev: the spool's 503 body was no spool, so the scan went on and opened
    filament #57, which the person never asked for."""
    fake = wire(_fake())
    fake.script("GET", "/api/v1/spool/57", (503, {"message": "database is locked"}))
    assert logic.resolve_scan("57") == {"type": "error", "msg": UNREAD_57}
    assert "/api/v1/filament/57" not in fake.gets


def test_a_filament_read_that_failed_says_couldnt_check(wire, logged):
    """RED on dev: "ID Not Found" (the 503 body was no filament, and the legacy
    lookups found nothing)."""
    fake = wire(_fake())
    fake.script("GET", "/api/v1/filament/58", (503, {"message": "database is locked"}))
    res = logic.resolve_scan("58")
    assert res == {"type": "error", "msg": UNREAD_57.replace("57", "58")}


def test_a_legacy_list_read_that_failed_says_couldnt_check(wire, logged):
    """RED on dev: "ID Not Found": the spool and filament reads answered 404, and the
    legacy lookups read a list Spoolman refused as "no such legacy id"."""
    fake = wire(_fake())
    fake.list_reads_fail = True
    assert logic.resolve_scan("58") == {"type": "error", "msg": UNREAD_57.replace("57", "58")}


def test_a_legacy_spool_list_that_failed_never_opens_the_filament_instead(wire, logged):
    """RED on dev: legacy id 39 names filament 12; its spool list failed, read as "no
    spools", and the scan opened the filament."""
    fake = wire(_fake())
    fake.script("GET", "/api/v1/spool", (503, {"message": "database is locked"}))
    assert logic.resolve_scan("39") == {
        "type": "error", "msg": UNREAD_57.replace("57", "39")}


def test_answers_spoolman_gave_still_read_as_before(wire, logged):
    """Not red: a spool is a spool, a legacy id finds its spool, and a number nothing
    holds is "ID Not Found", with no line in the Activity Log."""
    lines, _ = logged
    wire(_fake())
    assert logic.resolve_scan("57") == {"type": "spool", "id": 57}
    assert logic.resolve_scan("39") == {"type": "spool", "id": 57}
    assert logic.resolve_scan("4242") == {"type": "error", "msg": "ID Not Found"}
    assert logic.resolve_scan("LEGACY:4242") == {"type": "error", "msg": "Legacy Spool ID 4242 not found"}
    assert lines == []


def test_a_legacy_prefix_with_spoolman_down_says_couldnt_check(wire, logged):
    """RED on dev: "Legacy Spool ID 39 not found"."""
    fake = wire(_fake())
    fake.down = True
    assert logic.resolve_scan("LEGACY:39") == {
        "type": "error",
        "msg": "Couldn't check legacy id 39 with Spoolman, so FCC can't tell what it is. Scan it again in a moment."}


def test_a_link_with_spoolman_down_says_couldnt_check(wire, logged):
    """RED on dev: "Unknown/Invalid Link"."""
    lines, _ = logged
    fake = wire(_fake())
    fake.down = True
    res = logic.resolve_scan("https://docs.google.com/spreadsheets/d/x/edit#gid=0&range=39")
    assert res == {"type": "error",
                   "msg": "Couldn't check that link with Spoolman, so FCC can't tell what it is. "
                          "Scan it again in a moment."}
    assert len(lines) == 1 and lines[0][0].startswith("⚠️ A scan of https://docs.google.com/")


# ---------------------------------------------------------------------------
# The move engine
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("how", ["corrupt", "refused"])
def test_a_move_refuses_when_the_locations_file_cant_be_read(locs, wire, logged, how, request):
    """RED on dev: a corrupt file raised out of the engine (an HTML 500 at every
    door), and one the disk refused read as no locations, so the move went on with
    every place unknown (a head read as a plain place) and wrote the spool."""
    fake = wire(_fake())
    if how == "corrupt":
        locs.write_text(CORRUPT, encoding="utf-8")
    else:
        request.getfixturevalue("refuse_reads")
    lines, _ = logged
    res = logic.perform_smart_move("SHELF-1", ["57"])
    assert res == {"status": "error", "blocked_reason": "locations_unread",
                   "msg": UNREAD_MOVE, "failures": {}}
    assert fake.patches == []
    assert lines == [("⚠️ Move to SHELF-1 refused: FCC couldn't read the locations file. "
                      "Nothing was moved.", "WARNING")]
    assert logic.smart_move_failure(res, 57) == UNREAD_MOVE


def test_a_move_goes_on_past_a_row_it_cant_key(locs, wire, logged):
    """RED on dev: the engine's map raised on the row with no LocationID, so every
    move failed."""
    fake = wire(_fake())
    locs.write_text(json.dumps(ROWS[:1] + BAD_ROWS + ROWS[1:]), encoding="utf-8")
    res = logic.perform_smart_move("SHELF-1", ["57"])
    assert res.get("status") == "success", res
    assert fake.records["spool"][57]["location"] == "SHELF-1"


# ---------------------------------------------------------------------------
# A save never replaces a file FCC couldn't read
# ---------------------------------------------------------------------------

def test_a_save_never_replaces_a_file_the_disk_refused(locs, refuse_reads, logged):
    """RED on dev: the read came back as no rows, and the save of that list plus one
    new row replaced the file: every other location gone."""
    rows = locations_db.load_locations_list()
    assert rows == [] and locations_db.last_read_failed() is True
    rows.append({"LocationID": "SHELF-9", "Name": "New", "Type": "Shelf"})
    assert locations_db.save_locations_list(rows) is False
    refuse_reads["on"] = False
    assert _ids_on_disk(locs) == ["BOX-1", "SHELF-1", "SHELF-2"]


def test_a_save_built_from_a_read_that_failed_a_moment_ago_is_refused(locs, refuse_reads, logged):
    """RED on dev: the file could be read again by the time of the save, and the list
    built from the failed read replaced it."""
    rows = locations_db.load_locations_list()
    refuse_reads["on"] = False
    rows.append({"LocationID": "SHELF-9", "Name": "New", "Type": "Shelf"})
    assert locations_db.save_locations_list(rows) is False
    assert _ids_on_disk(locs) == ["BOX-1", "SHELF-1", "SHELF-2"]


def test_a_new_location_through_the_route_never_wipes_the_file(locs, refuse_reads, client, logged):
    """RED on dev: POST /api/locations answered success and left one row in the file."""
    r = client.post("/api/locations", json={
        "old_id": None, "new_data": {"LocationID": "SHELF-9", "Name": "New", "Type": "Shelf"}})
    assert r.status_code == 500 and r.get_json()["success"] is False
    refuse_reads["on"] = False
    assert _ids_on_disk(locs) == ["BOX-1", "SHELF-1", "SHELF-2"]


WRAPPED = {"locations": ["the rows, wrapped by a hand edit"]}


def test_a_file_whose_root_isnt_a_list_reads_as_unreadable(locs, logged):
    """The review of Group 67 (A2). RED on ae9e6595: ([], None), "no locations"."""
    locs.write_text(json.dumps(WRAPPED), encoding="utf-8")
    assert locations_db.load_locations_checked() == (
        None, "it holds a JSON dict where a list of locations should be")


def test_a_save_built_from_a_file_whose_root_isnt_a_list_is_refused(locs, logged):
    """The review of Group 67 (A2). RED on ae9e6595: the save answered True and the
    file held only the new row."""
    locs.write_text(json.dumps(WRAPPED), encoding="utf-8")
    rows = locations_db.load_locations_list()
    assert rows == [] and locations_db.last_read_failed() is True
    rows.append({"LocationID": "SHELF-9", "Name": "New", "Type": "Shelf"})
    assert locations_db.save_locations_list(rows) is False
    assert json.loads(locs.read_text(encoding="utf-8")) == WRAPPED


def test_a_word_scan_with_a_file_whose_root_isnt_a_list_says_couldnt_read(locs, logged):
    """The review of Group 67 (A2). RED on ae9e6595: "Unknown Code (Use LOC: prefix)" for
    a place that exists."""
    locs.write_text(json.dumps(WRAPPED), encoding="utf-8")
    assert logic.resolve_scan("SHELF-1") == {"type": "error", "msg": UNREAD_SCAN}


UNREAD_DELETE = "Couldn't read the locations file, so SHELF-1 wasn't deleted. Try again in a moment."
UNREAD_PICKER = ("Couldn't read the locations file, so the picker can't show where this goes. "
                 "Try again in a moment.")


@pytest.fixture(params=["refused", "wrapped", "corrupt"])
def unread_file(request, locs, monkeypatch):
    """locations.json FCC can't read: the disk refuses it, its root isn't a list, or it
    isn't valid JSON."""
    if request.param == "refused":
        request.getfixturevalue("refuse_reads")
    else:
        locs.write_text(json.dumps(WRAPPED) if request.param == "wrapped" else CORRUPT, encoding="utf-8")
    return request.param


def test_delete_location_with_an_unreadable_file_says_couldnt_read(locs, unread_file, client, logged):
    """The review of Group 67 (A4). RED on ae9e6595: 409 "SHELF-1 isn't a saved location"
    (refused, wrapped), and an HTML 500 (corrupt)."""
    lines, _warnings = logged
    r = client.delete("/api/locations?id=SHELF-1")
    assert (r.status_code, r.get_json()) == (502, {"success": False, "msg": UNREAD_DELETE, "error": UNREAD_DELETE})
    assert lines == [(f"⚠️ Delete refused: {UNREAD_DELETE}", "WARNING")], lines


def test_the_slot_picker_with_an_unreadable_file_says_couldnt_read(locs, unread_file, client, logged):
    """The review of Group 67 (A4). RED on ae9e6595: 404 "BOX-1 isn't in the location
    list" (refused, wrapped), and an HTML 500 (corrupt)."""
    r = client.get("/api/placement_options?location=BOX-1")
    assert r.status_code == 502, r.get_data(as_text=True)[:200]
    assert r.get_json() == {"error": "locations_unread", "location": "BOX-1", "msg": UNREAD_PICKER}


def test_a_save_after_a_good_read_still_saves(locs, logged):
    """Not red: the guard refuses only a file it couldn't read."""
    rows = locations_db.load_locations_list()
    rows.append({"LocationID": "SHELF-9", "Name": "New", "Type": "Shelf"})
    assert locations_db.save_locations_list(rows) is True
    assert _ids_on_disk(locs) == ["BOX-1", "SHELF-1", "SHELF-2", "SHELF-9"]


def test_editing_a_location_keeps_a_row_it_cant_key(locs, client, logged):
    """RED on dev: the edit's filter raised on the row with no LocationID, so no
    location could be saved; now that row stays in the file as it was."""
    locs.write_text(json.dumps(ROWS + BAD_ROWS[:1]), encoding="utf-8")
    r = client.post("/api/locations", json={
        "old_id": "SHELF-1", "new_data": {"LocationID": "SHELF-1", "Name": "Top shelf", "Type": "Shelf",
                                          "Max Spools": ""}})
    assert r.status_code == 200 and r.get_json()["success"] is True, r.get_json()
    with open(locs, encoding="utf-8") as f:
        on_disk = json.load(f)
    assert {"Name": "A shelf with no id", "Type": "Shelf"} in on_disk
    assert next(r for r in on_disk if r.get("LocationID") == "SHELF-1")["Name"] == "Top shelf"


# ---------------------------------------------------------------------------
# GET /api/locations
# ---------------------------------------------------------------------------

def test_the_locations_list_says_couldnt_read_for_a_file_the_disk_refused(locs, refuse_reads, client, wire, logged):
    """RED on dev: 200 with only Spoolman's own locations, every row of the file gone
    from the table. Now the corrupt file's answer: the page keeps the table it has."""
    wire(_fake())
    r = client.get("/api/locations")
    assert r.status_code == 500
    assert r.get_json() == {"error": "locations_unread", "msg": "Couldn't read the locations file."}


def test_the_locations_list_skips_a_row_it_cant_key(locs, client, wire, logged):
    """RED on dev: KeyError on the row with no LocationID, an HTML 500 at every load
    of the dashboard."""
    wire(_fake())
    locs.write_text(json.dumps(ROWS[:1] + BAD_ROWS + ROWS[1:]), encoding="utf-8")
    r = client.get("/api/locations")
    assert r.status_code == 200
    ids = {row.get("LocationID") for row in r.get_json()}
    assert {"BOX-1", "SHELF-1", "SHELF-2"} <= ids
