"""A new location's ID can't have ', ", < or > in it (Group 71.2; Derek approved the plan
2026-12-26: "The location editor refuses ', ", < and > in a new ID, because QR codes for an ID
with quotes don't scan back").

The page draws several QR codes (LOC:, CMD:DEPOSIT:) with an ID's quotes taken out, so the code
names a place that isn't there. A place that has one of them already keeps its ID and can still
be edited; only a new or changed ID is refused. The same for a new toolhead's ID in Settings,
Toolheads, which makes a location of it.

Red on dev 03e6524b: each was saved.
"""
from __future__ import annotations

import json
import os
import re
import sys

import pytest

HUB = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, HUB)

from app import app as flask_app  # noqa: E402
import locations_db  # noqa: E402
import state  # noqa: E402

WORDS = "A Location ID can't have ' \" < or > in it. Use letters, numbers, spaces, - or _."
OLD = "O'BRIEN'S SHELF"
ROWS = [
    {"LocationID": OLD, "Name": "Shelf", "Type": "Shelf", "Max Spools": "", "parent_id": None},
    {"LocationID": "P", "Name": "Printer one", "Type": "Printer", "Max Spools": "0", "parent_id": None,
     "toolheads": [{"location_id": "P-1", "position": 0}]},
    {"LocationID": "P-1", "Name": "Head", "Type": "Tool Head", "Max Spools": "1", "parent_id": "P"},
]


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "locations.json"
    path.write_text(json.dumps(ROWS), encoding="utf-8")
    monkeypatch.setattr(locations_db, "JSON_FILE", str(path))
    monkeypatch.setattr(state, "add_log_entry", lambda *a, **k: None)
    flask_app.config["TESTING"] = True
    c = flask_app.test_client()
    c.ids = lambda: [r["LocationID"] for r in json.loads(path.read_text(encoding="utf-8"))]
    return c


def _save(client, old_id, new_id, **row):
    row = {"LocationID": new_id, "Name": "A place", "Type": "Shelf", "Max Spools": "", **row}
    return client.post("/api/locations", json={"old_id": old_id, "new_data": row})


@pytest.mark.parametrize("bad", ["BOX'1", 'BOX"1', "BOX<1", "BOX>1", "<b>BOX</b>"])
def test_a_new_id_with_one_is_refused_and_nothing_is_saved(client, bad):
    before = client.ids()
    r = _save(client, "", bad)
    assert r.status_code == 400 and r.get_json() == {"success": False, "error": WORDS}
    r = _save(client, OLD, bad)             # a rename to one too
    assert r.status_code == 400 and r.get_json() == {"success": False, "error": WORDS}
    assert client.ids() == before


@pytest.mark.parametrize("good", ["BOX-1", "Bin 2", "SHELF_3", "A.B:C", "BIN #4", "Küche-1", "R&D-1"])
def test_every_other_id_is_taken_as_before(client, good):
    r = _save(client, "", good)
    assert r.status_code == 200 and r.get_json()["success"], r.get_json()
    assert good in client.ids()


def test_a_place_that_has_one_already_can_still_be_edited_and_renamed(client):
    assert _save(client, OLD, OLD, Name="New name").status_code == 200
    assert OLD in client.ids()
    assert _save(client, OLD, "SHELF-9").status_code == 200
    assert "SHELF-9" in client.ids() and OLD not in client.ids()


def test_a_new_toolheads_id_is_held_to_it_too(client):
    head = {"printer_name": "Printer one", "position": 0}
    r = client.put("/api/printer_map", json={"printer_map": {"P-1": head, "P-2'": dict(head, position=1)}})
    assert r.status_code == 400 and r.get_json() == {"ok": False, "error": WORDS}, r.get_json()
    r = client.put("/api/printer_map", json={"printer_map": {"P-1": head, "P-2": dict(head, position=1)}})
    assert r.status_code == 200, r.get_json()
    assert "P-2" in client.ids()


def test_a_printer_or_a_place_that_has_one_already_isnt_stuck_with_it(client):
    """Its ID can't be changed while it has toolheads, so a second toolhead under it, and a
    place there already, still join its list (Group 71's review)."""
    rows = [{"LocationID": "D'S", "Name": "Printer two", "Type": "Printer", "Max Spools": "0", "parent_id": None,
             "toolheads": [{"location_id": "D'S-1", "position": 0}]},
            {"LocationID": "D'S-1", "Name": "", "Type": "Tool Head", "Max Spools": "1", "parent_id": "D'S"},
            {"LocationID": "P-9'", "Name": "", "Type": "Tool Head", "Max Spools": "1", "parent_id": "P"}]
    with open(locations_db.JSON_FILE, "w", encoding="utf-8") as f:
        json.dump(ROWS + rows, f)
    one, two = {"printer_name": "Printer one", "position": 0}, {"printer_name": "Printer two", "position": 0}
    heads = {"P-1": one, "D'S-1": two, "D'S-2": dict(two, position=1), "P-9'": dict(one, position=8)}
    r = client.put("/api/printer_map", json={"printer_map": heads})
    assert r.status_code == 200, r.get_json()
    assert sorted(locations_db.get_active_printer_map()) == sorted(heads)
    for bad in ("D'S-3'", "E'S-1"):                                     # one more of its own, and a new printer's
        r = client.put("/api/printer_map", json={"printer_map": dict(heads, **{bad: dict(two, position=2)})})
        assert r.status_code == 400 and r.get_json() == {"ok": False, "error": WORDS}, bad


# --- what a label can't carry back, or nobody could see (Group 71's review) -------------------

@pytest.mark.parametrize("typed, saved", [("BOX 3 ", "BOX 3"), (" BOX  3", "BOX 3")])
def test_a_new_ids_spaces_are_tidied(client, typed, saved):
    """Its label says "LOC:BOX 3": the place "BOX 3 " was listed twice, and its slots took
    nothing (RED on 03e6524b)."""
    assert _save(client, "", typed).status_code == 200
    assert saved in client.ids() and typed not in client.ids()


def test_a_place_with_two_spaces_in_its_id_keeps_it_at_an_edit(client):
    """Spools are filed there under it: only the spaces at its ends go."""
    with open(locations_db.JSON_FILE, "w", encoding="utf-8") as f:
        json.dump([dict(ROWS[0], LocationID="BIN  2 ")], f)
    assert _save(client, "BIN  2 ", "BIN  2 ", Name="New name").status_code == 200
    assert client.ids() == ["BIN  2"]


@pytest.mark.parametrize("bad, words", [
    ("BIN:SLOT:3", "A Location ID can't have :SLOT: or CMD: in it: FCC's own labels use them."),
    ("cmd:3", "A Location ID can't have :SLOT: or CMD: in it: FCC's own labels use them."),
    ("Unknown", "Unknown is one of FCC's own lists, so a location can't have that ID."),
    (" unassigned", "Unassigned is one of FCC's own lists, so a location can't have that ID."),
])
def test_an_id_fcc_reads_as_something_else_is_refused(client, bad, words):
    """A label of the first two answered "isn't a valid load target" and "Malformed Command";
    the last two were saved, listed nowhere, and couldn't be deleted (RED on 03e6524b)."""
    before = client.ids()
    for old in ("", OLD):
        r = _save(client, old, bad)
        assert r.status_code == 400 and r.get_json() == {"success": False, "error": words}, r.get_json()
    assert client.ids() == before


def test_the_page_says_the_same_words():
    page = open(os.path.join(HUB, "static", "js", "modules", "inv_loc_mgr.js"), encoding="utf-8").read()
    said = re.search(r"const _LOC_ID_REFUSED_WORDS = (?P<q>['\"`])(.*?)(?P=q);", page)
    assert said and said.group(2).replace("\\'", "'").replace('\\"', '"') == WORDS == locations_db.ID_REFUSED_WORDS
