"""One Type rule for every door (Group 71.4).

A location's Type is compared exactly at some doors, trimmed at others and without case at
others again, here and on the page. So a Type typed ' Dryer Box ' or 'dryer box' (a hand edit
of locations.json, or a custom Type typed in the location editor) was a Dryer Box at some
doors and a plain shelf at the rest: a head row typed 'tool head' that no printer lists held
two spools at once, and its slot label was refused.

The rule is applied once, where every row comes from: `locations_db.load_locations_list`
reads a Type that is one FCC knows, spacing and case aside, as that one
(`locations_db.canonical_type`), and the save route stores it so. Every reader then compares
the real thing, whichever way it does it. Any other Type is a person's own: kept as typed,
its spacing tidied.

Red on dev 03e6524b: the loader handed out the Type as the file holds it.
What this can't see: a test (or code) that hands a reader rows of its own, never through the
loader, still sees the Type as those rows hold it.
"""
from __future__ import annotations

import ast
import json
import os
import re
import sys

import pytest

HUB = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, HUB)

from app import app as flask_app  # noqa: E402
import label_sets  # noqa: E402
import locations_db  # noqa: E402
import logic  # noqa: E402
import state  # noqa: E402
from move_engine_harness import FakeSpoolman, _probe_for, run_move  # noqa: E402


@pytest.fixture
def client():
    flask_app.config["TESTING"] = True
    return flask_app.test_client()


@pytest.fixture
def on_file(tmp_path, monkeypatch):
    """Writes rows as a locations.json of the test's own and answers its path."""
    path = tmp_path / "locations.json"
    monkeypatch.setattr(locations_db, "JSON_FILE", str(path))

    def write(rows):
        path.write_text(json.dumps(rows), encoding="utf-8")
        return path
    return write


def _types_on_disk(path):
    return {r["LocationID"]: r.get("Type") for r in json.loads(path.read_text(encoding="utf-8"))}


# --- the rule -----------------------------------------------------------------

@pytest.mark.parametrize("typed, reads", [
    ("Dryer Box", "Dryer Box"),
    (" Dryer Box ", "Dryer Box"),
    ("dryer box", "Dryer Box"),
    ("DRYER  BOX", "Dryer Box"),
    ("dryer\tbox", "Dryer Box"),
    ("tool head", "Tool Head"),
    ("mmu slot", "MMU Slot"),
    (" no mmu direct load", "No MMU Direct Load"),
    ("printer", "Printer"),
    ("ROOM", "Room"),
    ("virtual room", "Virtual Room"),
    ("wall shelf", "Wall Shelf"),
    ("sliding drawer ", "Sliding Drawer"),
    ("Toolbox", "Toolbox"),                 # a person's own: no head, as before
    ("MMU Buffer", "MMU Buffer"),
    ("toolhead", "toolhead"),               # not a Type FCC has: 'Tool Head' is
    ("  My   Bin ", "My Bin"),
    ("my bin", "my bin"),
    ("", ""),
    ("   ", ""),
])
def test_a_type_reads_as_the_one_fcc_knows(typed, reads):
    assert locations_db.canonical_type(typed) == reads


@pytest.mark.parametrize("value", [None, 7, ["Dryer Box"], {"a": 1}, False])
def test_what_isnt_text_is_left_as_it_is(value):
    assert locations_db.canonical_type(value) == value


def test_the_loader_reads_every_rows_type_by_the_rule_and_nothing_else(on_file):
    rows = [
        {"LocationID": "BOX-1", "Name": " dryer box ", "Type": " dryer  box ", "Max Spools": "4",
         "extra": {"slot_targets": {"1": "HEAD-1"}, "note": " tool head "}},
        {"LocationID": "HEAD-1", "Name": "Head", "Type": "tool head", "Max Spools": "1"},
        {"LocationID": "P", "Name": "Printer", "Type": "PRINTER", "toolheads": [{"location_id": "HEAD-1"}]},
        {"LocationID": "BIN-1", "Name": "Bin", "Type": "My  Bin"},
        {"LocationID": "NONE-1", "Name": "No Type"},
        {"LocationID": "NULL-1", "Name": "Null", "Type": None},
        {"LocationID": "NUM-1", "Name": "Number", "Type": 5},
        "not a row",
    ]
    on_file(rows)
    got = locations_db.load_locations_list()
    want = json.loads(json.dumps(rows))
    want[0]["Type"], want[1]["Type"], want[2]["Type"], want[3]["Type"] = "Dryer Box", "Tool Head", "Printer", "My Bin"
    assert got == want
    checked, why = locations_db.load_locations_checked()
    assert why is None and checked == want[:-1]


def test_every_type_the_editor_offers_or_fcc_makes_is_known():
    """The location editor's own list, and the Types /api/locations makes rows with."""
    page = open(os.path.join(HUB, "static", "js", "modules", "inv_loc_mgr.js"), encoding="utf-8").read()
    block = re.search(r"const _LOC_BUILTIN_TYPES = \[(.*?)\];", page, re.S).group(1)
    offered = set(re.findall(r"\{ v: '([^']+)'", block))
    assert len(offered) == 14, offered
    route = open(os.path.join(HUB, "routes_locations.py"), encoding="utf-8").read()
    made = {n.value for d in ast.walk(ast.parse(route)) if isinstance(d, ast.Dict)
            for k, n in zip(d.keys, d.values)
            if isinstance(k, ast.Constant) and k.value == "Type" and isinstance(n, ast.Constant)}
    assert {"Virtual", "Unknown"} <= made, made
    assert offered | made <= locations_db.KNOWN_TYPES, (offered | made) - locations_db.KNOWN_TYPES


def test_only_the_loader_reads_the_file():
    """The rule holds for every row only while every row comes from locations_db: nothing else
    in the backend opens locations.json (startup_migrations copies it, whole, as a backup)."""
    found = []
    for name in sorted(os.listdir(HUB)):
        if not name.endswith(".py") or name == "locations_db.py":
            continue
        src = open(os.path.join(HUB, name), encoding="utf-8").read()
        for node in ast.walk(ast.parse(src)):
            if not isinstance(node, ast.Call):
                continue
            callee = ast.unparse(node.func).rsplit(".", 1)[-1]
            if callee in ("open", "read_text", "read_bytes", "load") and re.search(
                    r"JSON_FILE|locations\.json", ast.unparse(node)):
                found.append(f"{name}:{node.lineno}: {ast.unparse(node)}")
    assert not found, "read locations.json through locations_db.load_locations_list: " + "; ".join(found)


# --- the doors ----------------------------------------------------------------

def _spool(sid, location="", **extra):
    return {"id": sid, "location": location, "extra": dict(extra), "archived": False,
            "filament": {"id": 1, "name": "Black", "material": "PLA"}, "remaining_weight": 500,
            "initial_weight": 1000, "used_weight": 500}


@pytest.mark.parametrize("typed", ["Tool Head", "tool head", " Tool Head "])
def test_a_head_row_no_printer_lists_holds_one_spool_however_it_is_typed(on_file, typed):
    """RED on dev for the two variants: the engine filed the second spool beside the first."""
    on_file([{"LocationID": "HEAD-9", "Name": "Spare head", "Type": typed, "Max Spools": "1"},
             {"LocationID": "SHELF-1", "Name": "Shelf", "Type": "Shelf"}])
    rows = locations_db.load_locations_list()
    sm = FakeSpoolman({1: _spool(1, "SHELF-1"), 2: _spool(2, "SHELF-1")})
    for sid in (1, 2):
        res = run_move(sm, probe=_probe_for(set()), printer_map={}, locations=rows, target="HEAD-9", raw_spools=[sid])
        assert res.get("status") == "success", res
    assert sm.direct_at("HEAD-9") == [2], "two spools on one head"


@pytest.mark.parametrize("typed", ["Dryer Box", " Dryer Box ", "dryer box"])
def test_a_box_slot_feeds_its_head_however_the_box_is_typed(on_file, typed):
    """RED on dev for the variants: the engine took the box for a plain place, so a spool put in
    a slot that feeds a head stayed in the box."""
    on_file([{"LocationID": "BOX-1", "Name": "Box", "Type": typed, "Max Spools": "4",
              "extra": {"slot_targets": {"1": "HEAD-1"}}},
             {"LocationID": "HEAD-1", "Name": "Head", "Type": "Tool Head", "Max Spools": "1"}])
    rows = locations_db.load_locations_list()
    sm = FakeSpoolman({1: _spool(1)})
    res = run_move(sm, probe=_probe_for(set()), printer_map={"HEAD-1": {"printer_name": "P", "position": 0}},
                   locations=rows, target="BOX-1", raw_spools=[1], target_slot="1")
    assert res.get("status") == "success", res
    assert sm.direct_at("HEAD-1") == [1] and sm.direct_at("BOX-1") == [], sm.spools


@pytest.mark.parametrize("typed", ["Dryer Box", " Dryer Box ", "dryer box", "tool head", " Printer"])
def test_a_slot_label_is_taken_however_the_type_is_typed(on_file, client, monkeypatch, typed):
    """RED on dev for every variant: "Slot scan target … invalid", a 400."""
    on_file([{"LocationID": "PLACE-1", "Name": "Place", "Type": typed, "Max Spools": "4"}])
    moves = []
    monkeypatch.setattr(logic, "perform_smart_move", lambda *a, **k: moves.append(a) or {"status": "success"})
    monkeypatch.setattr(state, "GLOBAL_BUFFER", [{"id": 42, "display": "Test spool"}])
    monkeypatch.setattr(state, "add_log_entry", lambda *a, **k: None)
    r = client.post("/api/identify_scan", json={"text": "LOC:PLACE-1:SLOT:1", "source": "barcode"})
    assert r.status_code == 200 and r.get_json()["action"] == "assignment_done", r.get_json()
    assert moves and moves[0][0] == "PLACE-1"


# --- the save -----------------------------------------------------------------

def _save(client, old_id, **row):
    return client.post("/api/locations", json={"old_id": old_id, "new_data": row})


def test_a_typed_variant_of_a_type_is_saved_as_that_type(on_file, client, monkeypatch):
    """RED on dev: ' dryer  box ' went into the file as typed (the editor trims a custom Type,
    another caller needn't), and the box was no box at half the doors."""
    monkeypatch.setattr(state, "add_log_entry", lambda *a, **k: None)
    path = on_file([{"LocationID": "SHELF-1", "Name": "Shelf", "Type": "Shelf", "Max Spools": "", "parent_id": None}])
    r = _save(client, "", LocationID="BOX-7", Name="Box", Type=" dryer  box ", **{"Max Spools": "4"})
    assert r.status_code == 200 and r.get_json()["success"], r.get_json()
    assert _types_on_disk(path) == {"SHELF-1": "Shelf", "BOX-7": "Dryer Box"}
    r = _save(client, "", LocationID="BIN-7", Name="Bin", Type=" My  Bin ", **{"Max Spools": "1"})
    assert r.status_code == 200 and _types_on_disk(path)["BIN-7"] == "My Bin"


def test_a_box_saved_with_its_type_typed_another_way_keeps_its_feeds(on_file, client, monkeypatch):
    """RED on dev: 'dryer box' read as another Type than the box had, so its slot feeds were
    dropped with the save."""
    monkeypatch.setattr(state, "add_log_entry", lambda *a, **k: None)
    path = on_file([{"LocationID": "BOX-1", "Name": "Box", "Type": "Dryer Box", "Max Spools": "4",
                     "parent_id": None, "extra": {"slot_targets": {"1": "HEAD-1"}}}])
    r = _save(client, "BOX-1", LocationID="BOX-1", Name="Box one", Type="dryer box", **{"Max Spools": "4"})
    assert r.status_code == 200, r.get_json()
    row = json.loads(path.read_text(encoding="utf-8"))[0]
    assert row["Type"] == "Dryer Box" and row["extra"]["slot_targets"] == {"1": "HEAD-1"}, row


# --- the label defaults, kept by Type -------------------------------------------

PRINTER = {"LocationID": "P", "Name": "Printer one", "Type": "Printer", "Max Spools": "0", "parent_id": None,
           "toolheads": [{"location_id": "P-1", "position": 0}]}


def _save_as_it_is(client, row):
    """The location editor's Save with nothing changed: it sends the row as it was read."""
    new = {k: row.get(k) for k in ("LocationID", "Name", "Type", "Max Spools", "parent_id")}
    r = client.post("/api/locations", json={"old_id": row["LocationID"], "new_data": new})
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def test_a_head_typed_by_hand_that_its_printer_doesnt_list_says_so_when_saved(on_file, client, monkeypatch):
    """A Type typed 'tool head' made a row every door took for a shelf; its Save turned it into
    a Tool Head and put it on its printer's list. The loader reads it as one now, so that Save
    changed no Type and said nothing, with the printer status, the feeds and the print deducts
    not seeing the head (the review of this rule). RED on the rule's own code."""
    monkeypatch.setattr(state, "add_log_entry", lambda *a, **k: None)
    path = on_file([PRINTER, {"LocationID": "P-1", "Name": "", "Type": "Tool Head", "Max Spools": "1", "parent_id": "P"},
                    {"LocationID": "P-2", "Name": "", "Type": "tool head", "Max Spools": "1", "parent_id": "P"},
                    {"LocationID": "S-1", "Name": "", "Type": "Shelf", "Max Spools": "", "parent_id": "P"}])
    rows = {r["LocationID"]: r for r in locations_db.load_locations_list()}
    said = _save_as_it_is(client, rows["P-2"])
    assert said["warning"].startswith("P-2 isn't on printer P's toolhead list yet, so printer status, feeds "
                                      "and print deducts won't see it"), said
    listed = next(r for r in json.loads(path.read_text(encoding="utf-8")) if r["LocationID"] == "P")["toolheads"]
    assert [t["location_id"] for t in listed] == ["P-1"]            # a plain Save never puts one back on the list
    for other in ("P-1", "S-1", "P"):
        assert _save_as_it_is(client, rows[other]) == {"success": True}


def test_a_label_default_kept_under_another_spelling_still_counts():
    """config.json keeps the kinds left out of a place's labels as their Types' text. One kept
    while the rows read 'dryer box' must still mean Dryer Box, or its labels would print again."""
    leave, _slots = label_sets.setting({"label_set_leave_out": ["dryer box", " My  Bin", "(no type)", 5, ""]})
    assert leave == {"Dryer Box", "My Bin", "(no type)"}


# --- the shared sets ------------------------------------------------------------

def test_the_shared_tests_of_a_type():
    heads = {t for t in locations_db.KNOWN_TYPES if locations_db.is_head_or_printer_type(t)}
    assert heads == set(locations_db.TOOLHEAD_TYPES) | {"Printer"}
    assert {t for t in locations_db.KNOWN_TYPES if locations_db.is_room_type(t)} == {"Room", "Virtual Room"}
    for t in ("Toolbox", "MMU Buffer", "", None, "Shelf"):
        assert not locations_db.is_head_or_printer_type(t) and not locations_db.is_room_type(t), t


def test_no_door_writes_the_head_or_printer_set_by_hand():
    """`TOOLHEAD_TYPES | {...}` was written out at five doors, each its own way."""
    found = []
    for name in sorted(os.listdir(HUB)):
        if name.endswith(".py") and name != "locations_db.py":
            for node in ast.walk(ast.parse(open(os.path.join(HUB, name), encoding="utf-8").read())):
                if (isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr)
                        and "TOOLHEAD_TYPES" in ast.unparse(node)):
                    found.append(f"{name}:{node.lineno}: {ast.unparse(node)}")
    assert not found, "use locations_db.is_head_or_printer_type: " + "; ".join(found)
