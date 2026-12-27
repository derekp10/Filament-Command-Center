"""Group 70c: a queued location is a label set (label_sets.py and its callers).

Derek, 2026-12-19: "you can't directly print slots for a box, or if you need more than one print
of the slots/location, you have to also print another whole set for just on item. A queued item
should probably contain indications for its sub prints in the print queue, so the user can modify
the amout of each". A location queued with a mode is a set: its own label, its slots' labels,
the locations inside it and theirs ("Every level down"), and the locations it sits in, each with
a count of its own. 🖨️ Print Location Label queues its own label at ×1 and the rest at ×0; 🖨️
Print its label set starts each label as its kind (⚙️ Settings) or the location's own choice
(Edit Location) says. A print job prints each label with a count as a part of its own, and a
set leaves the print queue only once all of it printed: a stop inside it keeps all of it
("anything at the location label or after would probably need to stay in the queue").

On the real routes and functions, over a fresh print queue in tmp_path (conftest gives each test
its own label printers and jobs) and a made-up tree of places. No Spoolman, no printer, no
browser: offline.
"""
from __future__ import annotations

import csv
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import config_loader  # noqa: E402
import label_jobs  # noqa: E402
import label_sets  # noqa: E402
import locations_db  # noqa: E402
import print_queue_store  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402

PRINTER = "Computer room"

ROWS = [
    {"LocationID": "ROOM-1", "Name": "Room", "Type": "Room", "parent_id": None},
    {"LocationID": "SHELF-1", "Name": "Shelf", "Type": "Wall Shelf", "parent_id": "ROOM-1"},
    {"LocationID": "SHELF-1-S1", "Name": "Top", "Type": "Section", "parent_id": "SHELF-1"},
    {"LocationID": "SHELF-1-S2", "Name": "Bottom", "Type": "Section", "parent_id": "SHELF-1"},
    {"LocationID": "BOX-1", "Name": "Box", "Type": "Dryer Box", "Max Spools": "2",
     "parent_id": "SHELF-1-S1", "extra": {"slot_targets": {"1": "HEAD-1"}}},
    {"LocationID": "CART-1", "Name": "Cart", "Type": "Cart", "parent_id": "ROOM-1"},
    {"LocationID": "CART-1-R1", "Name": "Cart row", "Type": "Cart", "parent_id": "CART-1"},
]


@pytest.fixture
def client():
    return app_module.app.test_client()


@pytest.fixture(autouse=True)
def queue(monkeypatch, tmp_path):
    """A fresh print queue file in tmp_path, read as FCC reads it at its start."""
    path = tmp_path / "data" / "print_queue.json"
    monkeypatch.setattr(print_queue_store, "_STORE_PATH", str(path))
    monkeypatch.setattr(print_queue_store, "_KEPT", False)
    monkeypatch.setattr(print_queue_store, "_UNREADABLE", None)
    monkeypatch.setattr(print_queue_store, "_REV", 0)
    monkeypatch.setattr(print_queue_store, "_SAID", set())
    monkeypatch.setattr(state, "GLOBAL_QUEUE", [])
    print_queue_store.load()
    return path


@pytest.fixture(autouse=True)
def places(monkeypatch, tmp_path):
    """The made-up tree of places, and a config whose kinds leave a Wall Shelf out; every
    label CSV goes into tmp_path. Answers the rows and the config, which a test may change."""
    rows = [dict(r) for r in ROWS]
    cfg = {label_sets.LEAVE_SETTING: ["Wall Shelf"],
           "print_settings": {"csv_path": str(tmp_path / "labels.csv")}}
    monkeypatch.setattr(locations_db, "load_locations_list", lambda: [dict(r) for r in rows])
    monkeypatch.setattr(locations_db, "last_read_failed", lambda: False)
    monkeypatch.setattr(config_loader, "load_config", lambda: cfg)
    monkeypatch.setattr(spoolman_api, "read_spool_list", lambda allow_archived=False: ([], None))
    monkeypatch.setattr(spoolman_api, "read_filament_list", lambda: ([], None))
    return rows, cfg


@pytest.fixture
def logs(monkeypatch):
    lines = []
    monkeypatch.setattr(state, "add_log_entry", lambda msg, *a, **k: lines.append(msg))
    return lines


def _members(lid):
    tree, _sett = label_sets.read()
    return [m["key"] for m in label_sets.members(tree, lid)]


def _press(client, lid, mode):
    r = client.post("/api/state/queue/add", json={"items": [{"id": lid, "type": "location",
                                                             "display": "Location: " + lid, "mode": mode}]})
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def _step(client, lid, member, add):
    body = {"key": "location:" + lid, "add": add}
    if member is not None:
        body["member"] = member
    return client.post("/api/state/queue/copies", json=body)


def _counts(lid):
    """Each label of `lid`'s entry and its count now, {} when the queue holds no entry."""
    entry = print_queue_store.location("location:" + lid)
    if entry is None:
        return {}
    tree, sett = label_sets.read()
    ms = label_sets.members(tree, lid)
    return label_sets.counts(entry, tree, ms, sett)


def _printing(lid):
    return {k: n for k, n in _counts(lid).items() if n}


# --- what a set holds, and what each label starts at ---------------------------------

def test_a_set_holds_the_places_above_it_itself_its_slots_and_every_level_down():
    assert _members("SHELF-1") == [
        "location:ROOM-1",
        "location:SHELF-1",
        "location:SHELF-1-S1", "location:BOX-1", "slot:BOX-1:1", "slot:BOX-1:2",
        "location:SHELF-1-S2"]
    assert _members("BOX-1") == [
        "location:ROOM-1", "location:SHELF-1", "location:SHELF-1-S1",
        "location:BOX-1", "slot:BOX-1:1", "slot:BOX-1:2"]
    assert _members("NOWHERE") == []


def test_print_location_label_starts_its_own_label_alone_and_print_its_label_set_follows_the_kinds(client):
    answer = _press(client, "SHELF-1", "label")
    assert answer["pressed"] == [{"key": "location:SHELF-1", "what": "added", "prints": 1, "added": 0}]
    assert _printing("SHELF-1") == {"location:SHELF-1": 1}
    # Print its label set on the same entry: each label at ×0 rises to what its kind says
    # (a Wall Shelf is left out, so the shelf's own label keeps the 1 the person gave it).
    answer = _press(client, "SHELF-1", "set")
    assert answer["pressed"][0]["what"] == "filled" and answer["pressed"][0]["added"] == 5
    assert _printing("SHELF-1") == {"location:SHELF-1": 1, "location:SHELF-1-S1": 1, "location:BOX-1": 1,
                                    "slot:BOX-1:1": 1, "slot:BOX-1:2": 1, "location:SHELF-1-S2": 1}
    # The places it sits in start at ×0 either way.
    assert _counts("SHELF-1")["location:ROOM-1"] == 0
    # A set pressed again has nothing left at ×0 to raise.
    assert _press(client, "SHELF-1", "set")["pressed"][0]["what"] == "already"


def test_print_location_label_pressed_again_adds_one_to_its_own_label_up_to_ten(client):
    for _ in range(3):
        _press(client, "BOX-1", "label")
    assert _printing("BOX-1") == {"location:BOX-1": 3}
    for _ in range(10):
        last = _press(client, "BOX-1", "label")
    assert last["pressed"][0]["what"] == "at_most"
    assert _printing("BOX-1") == {"location:BOX-1": 10}


def test_a_locations_own_choice_wins_over_its_kind(client, places):
    rows, _cfg = places
    # The shelf prints although its kind is left out; one section is left out although its kind
    # prints; the box's slots are left out.
    rows[1]["extra"] = {label_sets.OWN: "print"}
    rows[3]["extra"] = {label_sets.OWN: "leave"}
    rows[4]["extra"] = dict(rows[4]["extra"], **{label_sets.OWN_SLOTS: "leave"})
    _press(client, "SHELF-1", "set")
    assert _printing("SHELF-1") == {"location:SHELF-1": 1, "location:SHELF-1-S1": 1, "location:BOX-1": 1}


def test_a_set_that_would_print_nothing_starts_its_own_label(client, places):
    _rows, cfg = places
    cfg[label_sets.LEAVE_SETTING] = ["Wall Shelf", "Section", "Dryer Box"]
    cfg[label_sets.LEAVE_SLOTS_SETTING] = True
    _press(client, "SHELF-1", "set")
    assert _printing("SHELF-1") == {"location:SHELF-1": 1}


def test_a_location_from_an_older_page_prints_its_label_and_slots_at_its_copies_and_a_step_keeps_them(client):
    print_queue_store.add([{"id": "BOX-1", "type": "location", "display": "Location: BOX-1", "copies": 2}])
    assert _printing("BOX-1") == {"location:BOX-1": 2, "slot:BOX-1:1": 2, "slot:BOX-1:2": 2}
    r = _step(client, "BOX-1", "slot:BOX-1:2", -2)
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["count"] == 0
    entry = print_queue_store.location("location:BOX-1")
    assert entry["mode"] == "label" and "copies" not in entry
    assert _printing("BOX-1") == {"location:BOX-1": 2, "slot:BOX-1:1": 2}


def test_a_label_stepped_back_to_its_start_follows_the_kinds_again(client):
    _press(client, "SHELF-1", "set")
    assert _step(client, "SHELF-1", "location:SHELF-1-S2", 1).get_json()["count"] == 2
    assert _step(client, "SHELF-1", "location:SHELF-1-S2", -1).get_json()["count"] == 1
    assert print_queue_store.location("location:SHELF-1").get("counts") in (None, {})
    # Down to 0, never below; a place above it raised from 0.
    r = _step(client, "SHELF-1", "location:SHELF-1-S2", -5)
    assert r.get_json()["count"] == 0 and r.get_json()["at_least"] is True
    assert _step(client, "SHELF-1", "location:ROOM-1", 1).get_json()["count"] == 1


def test_the_queues_answers_carry_each_sets_view(client):
    answer = _press(client, "BOX-1", "set")
    view = answer["sets"]["BOX-1"]
    assert view["mode"] == "set" and view["prints"] == 3 and view["gone"] is False
    keys = [m["key"] for m in view["members"]]
    assert keys[:3] == ["location:ROOM-1", "location:SHELF-1", "location:SHELF-1-S1"]
    _press(client, "SHELF-1", "set")
    got = client.get("/api/state/queue/sets").get_json()
    # BOX-1 is counted in both entries: each says the other counts it too.
    box_in_box = next(m for m in got["sets"]["BOX-1"]["members"] if m["key"] == "location:BOX-1")
    assert box_in_box["also"] == [{"id": "SHELF-1", "count": 1}]


def test_a_set_follows_the_locations_file(client, places):
    rows, _cfg = places
    _press(client, "SHELF-1", "set")
    rows[:] = [r for r in rows if r["LocationID"] != "SHELF-1-S2"]
    assert "location:SHELF-1-S2" not in _counts("SHELF-1")
    rows[:] = [r for r in rows if r["LocationID"] != "SHELF-1"]
    got = client.get("/api/state/queue/sets").get_json()
    assert got["sets"]["SHELF-1"]["gone"] is True


def test_the_locations_file_unread_is_said_in_words(client, monkeypatch):
    _press(client, "SHELF-1", "set")
    monkeypatch.setattr(locations_db, "last_read_failed", lambda: True)
    r = client.get("/api/state/queue/sets")
    assert r.status_code == 503 and r.get_json()["msg"] == label_sets.UNREAD_WORDS
    r = _step(client, "SHELF-1", "location:SHELF-1-S1", 1)
    assert r.status_code == 503
    # Print Location Label still counts its own label without the file.
    _press(client, "BOX-1", "label")
    assert _press(client, "BOX-1", "label")["pressed"][0]["what"] == "more"


# --- print jobs: a set's labels print as parts, and the set leaves the queue whole -------

def _printer(client):
    r = client.post("/api/label_printers", json={"name": PRINTER})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["printer"]


def _auth(printer):
    return {"Authorization": "Bearer " + printer["token"]}


def _make(client, printer, *keys):
    r = client.post("/api/label_jobs", json={"printer": printer["id"], "keys": list(keys)})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["jobs"][0]


def _take(client, printer):
    r = client.post("/api/label_jobs/next", json={"commands": True, "helper": 2}, headers=_auth(printer))
    assert r.status_code == 200, r.get_json()
    return r.get_json()


class Helper:
    def __init__(self, client, printer, answer):
        self.client, self.printer, self.answer = client, printer, answer
        self.job = answer["job"]
        self.of = len(answer["labels"])

    def todo(self, pages, printing):
        body = {"attempt": self.job["attempt"], "printed": len(pages) + (printing is not None),
                "of": self.of, "held": "", "pages": pages, "printing": printing}
        r = self.client.post(f"/api/label_jobs/{self.job['id']}/progress", json=body, headers=_auth(self.printer))
        assert r.status_code == 200, r.get_json()
        return r.get_json()["todo"]

    def ended(self, printed, pages, printing=None, stopped=None, close=None):
        body = {"attempt": self.job["attempt"], "printed": printed, "pages": pages, "printing": printing}
        if stopped:
            body["stopped"] = stopped
        if close:
            body["close"] = close
        r = self.client.post(f"/api/label_jobs/{self.job['id']}/report", json=body, headers=_auth(self.printer))
        assert r.status_code == 200, r.get_json()
        return r.get_json()["job"]


SHELF_PARTS = ["location:SHELF-1-S1", "location:BOX-1", "slot:BOX-1:1", "slot:BOX-1:2", "location:SHELF-1-S2"]


def _part(member, lid="SHELF-1"):
    return label_sets.part_key(lid, member)


def _shelf_job(client):
    printer = _printer(client)
    _press(client, "SHELF-1", "set")
    job = _make(client, printer, "location:SHELF-1")
    assert [label_jobs._key(i) for i in job["labels"]] == [_part(m) for m in SHELF_PARTS]
    return Helper(client, printer, _take(client, printer))


def test_a_set_prints_each_of_its_labels_with_a_count_one_picture_a_copy(client):
    h = _shelf_job(client)
    assert [lab["key"] for lab in h.answer["labels"]] == [_part(m) for m in SHELF_PARTS]
    assert [(lab["copy"], lab["part"]) for lab in h.answer["labels"]] == [(1, 0)] * 5
    # An open job holds the set: making another job of it names it as in a job already.
    r = client.post("/api/label_jobs", json={"printer": h.printer["id"], "keys": ["location:SHELF-1"]})
    assert r.status_code == 409 and r.get_json()["in_job"] == ["location:SHELF-1"]


def test_a_sets_labels_that_came_out_stay_in_the_queue_until_all_of_it_has(client):
    h = _shelf_job(client)
    before = _counts("SHELF-1")
    h.todo([0, 1], 2)
    assert _counts("SHELF-1") == before, "a set leaves the queue whole, never label by label"
    h.todo([0, 1, 2, 3], 4)
    assert _counts("SHELF-1") == before
    done = h.ended(True, [0, 1, 2, 3, 4])
    assert done["state"] == "printed"
    assert print_queue_store.location("location:SHELF-1") is None


def test_a_stop_inside_a_set_keeps_all_of_it_in_the_queue_as_it_was(client, logs):
    h = _shelf_job(client)
    before = _counts("SHELF-1")
    h.todo([0], 1)
    r = client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={})
    assert r.status_code == 200, r.get_json()
    done = h.ended(False, [0, 1], stopped="cancel", close="ok")
    assert done["state"] == "cancelled"
    assert _counts("SHELF-1") == before
    assert ("SHELF-1 stays in the print queue as it was, the 2 labels of it that came out included"
            in done["words"]), done["words"]


def test_a_mixed_job_stopped_inside_a_set_clears_what_printed_before_it_and_keeps_the_rest(client, logs,
                                                                                        monkeypatch):
    printer = _printer(client)
    print_queue_store.add([{"id": 57, "type": "spool", "display": "#57"}])
    _press(client, "SHELF-1", "set")
    print_queue_store.add([{"id": 58, "type": "spool", "display": "#58"}])
    monkey = {i: {"id": i, "remaining_weight": 500,
                  "filament": {"id": 12, "name": "Galaxy Black", "material": "PLA", "color_hex": "3d3e3d",
                               "vendor": {"id": 4, "name": "Northwind"}, "extra": {}}} for i in (57, 58)}
    monkeypatch.setattr(spoolman_api, "read_spool_list",
                        lambda allow_archived=False: (list(monkey.values()), None))
    _make(client, printer, "spool:57", "location:SHELF-1", "spool:58")
    h = Helper(client, printer, _take(client, printer))
    assert len(h.answer["labels"]) == 7
    h.todo([0, 1], 2)
    assert "spool:57" not in print_queue_store.keys(), "a label before the set clears as it prints"
    r = client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={})
    assert r.status_code == 200, r.get_json()
    done = h.ended(False, [0, 1, 2, 3], stopped="cancel", close="ok")
    assert done["state"] == "cancelled"
    assert set(print_queue_store.keys()) == {"location:SHELF-1", "spool:58"}
    assert _printing("SHELF-1") == {m: 1 for m in SHELF_PARTS}


def test_a_stop_that_takes_the_rest_off_takes_the_whole_set_off(client):
    h = _shelf_job(client)
    h.todo([0], 1)
    r = client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={"take_off": True})
    assert r.status_code == 200, r.get_json()
    assert print_queue_store.location("location:SHELF-1") is None
    done = h.ended(False, [0, 1], stopped="cancel", close="ok")
    assert done["state"] == "cancelled"
    assert print_queue_store.location("location:SHELF-1") is None


def test_a_label_lowered_to_0_while_its_set_prints_is_left_out_and_the_set_still_clears(client):
    h = _shelf_job(client)
    h.todo([], 0)
    r = _step(client, "SHELF-1", "location:SHELF-1-S2", -1)
    assert r.status_code == 200 and r.get_json()["count"] == 0
    assert h.todo([0], 1) == [2, 3]
    done = h.ended(True, [0, 1, 2, 3])
    assert done["state"] == "printed"
    assert print_queue_store.location("location:SHELF-1") is None


def test_a_label_raised_while_its_set_prints_stays_in_the_queue_for_the_next_print(client, logs):
    h = _shelf_job(client)
    h.todo([], 0)
    assert _step(client, "SHELF-1", "slot:BOX-1:1", 1).get_json()["count"] == 2
    done = h.ended(True, [0, 1, 2, 3, 4])
    assert done["state"] == "printed"
    assert _printing("SHELF-1") == {"slot:BOX-1:1": 1}


def test_printing_info_of_a_set_counts_its_labels_a_job_still_prints(client):
    h = _shelf_job(client)
    assert label_jobs.printing_info("location:SHELF-1")["printing"] == 5
    h.todo([0, 1], 2)
    info = label_jobs.printing_info("location:SHELF-1")
    assert info["follows"] is True and info["printing"] == 3
    assert label_jobs.printing_info(_part("slot:BOX-1:2"))["printing"] == 1


def test_a_set_at_0_everywhere_is_said_and_makes_no_job(client):
    printer = _printer(client)
    _press(client, "BOX-1", "label")
    _step(client, "BOX-1", None, -1)
    r = client.post("/api/label_jobs", json={"printer": printer["id"], "keys": ["location:BOX-1"]})
    assert r.status_code == 409
    assert "every label of BOX-1 is at ×0" in r.get_json()["msg"]


# --- the print window's preview, and 📄 Send -----------------------------------------

def test_the_preview_draws_a_sets_labels_under_its_entry(client):
    _press(client, "BOX-1", "set")
    _step(client, "BOX-1", "slot:BOX-1:2", 1)
    r = client.get("/api/labels/preview?key=location:BOX-1&scale=1")
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    got = [(lab["entry"], lab["member"], lab["copies"]) for lab in body["labels"]]
    assert got == [("location:BOX-1", "location:BOX-1", 1), ("location:BOX-1", "slot:BOX-1:1", 1),
                   ("location:BOX-1", "slot:BOX-1:2", 2)]
    assert body["sets"]["location:BOX-1"]["prints"] == 4


def _send(client, ids):
    return client.post("/api/print_batch_csv", json={"ids": ids, "mode": "location", "clear_old": True,
                                                     "from_queue": True}).get_json()


def _csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.reader(f))


def test_send_writes_each_label_of_a_set_at_its_count(client, tmp_path):
    _press(client, "SHELF-1", "set")
    _step(client, "SHELF-1", "location:SHELF-1-S2", 1)
    body = _send(client, ["SHELF-1"])
    assert body["success"] is True, body
    rows = _csv(tmp_path / "labels_locations.csv")
    assert [r[0] for r in rows[1:]] == ["SHELF-1-S1", "BOX-1", "SHELF-1-S2", "SHELF-1-S2"]
    slots = _csv(tmp_path / "slots_to_print.csv")
    assert len(slots) == 3, slots
    assert print_queue_store.location("location:SHELF-1") is None


def test_send_keeps_a_set_that_prints_nothing_and_says_why(client, tmp_path):
    _press(client, "BOX-1", "label")
    _step(client, "BOX-1", None, -1)
    body = _send(client, ["BOX-1"])
    assert body["success"] is True, body
    assert "BOX-1 prints nothing" in body["msg"]
    assert print_queue_store.location("location:BOX-1") is not None


# --- ⚙️ Settings' kinds, and Edit Location's own choice -------------------------------

def test_the_kinds_list_is_a_small_tree_and_a_change_is_saved(client, places, monkeypatch, logs):
    _rows, cfg = places
    written = []

    def write(change):
        changes = change(dict(cfg))
        written.append(dict(changes))
        cfg.update(changes)
        return True, None

    monkeypatch.setattr(config_loader, "_write_merged_config", write)
    body = client.get("/api/label_sets/kinds").get_json()
    kinds = {k["kind"]: k for k in body["kinds"]}
    assert kinds["Wall Shelf"]["choice"] == "leave" and kinds["Section"]["choice"] == "print"
    assert kinds["Slots"]["slots"] is True
    r = client.post("/api/label_sets/kinds", json={"kind": "Section", "choice": "leave"})
    assert r.status_code == 200, r.get_json()
    assert written == [{label_sets.LEAVE_SETTING: ["Section", "Wall Shelf"]}]
    assert {k["kind"]: k["choice"] for k in r.get_json()["kinds"]}["Section"] == "leave"
    r = client.post("/api/label_sets/kinds", json={"slots": True, "choice": "leave"})
    assert r.status_code == 200 and written[-1] == {label_sets.LEAVE_SLOTS_SETTING: True}
    assert client.post("/api/label_sets/kinds", json={"kind": "Section", "choice": "maybe"}).status_code == 400


def test_a_location_with_no_type_follows_the_kinds_lists_no_type_line(client, places):
    """The kinds list names a row with no Type "(no type)"; that line's setting reaches it
    (it compared the bare blank Type, so the line changed nothing)."""
    rows, cfg = places
    rows.append({"LocationID": "BIN-1", "Name": "Bin", "Type": "", "parent_id": "ROOM-1"})
    kinds = {k["kind"]: k for k in client.get("/api/label_sets/kinds").get_json()["kinds"]}
    assert kinds[label_sets.NO_TYPE]["ids"] == ["BIN-1"] and kinds[label_sets.NO_TYPE]["choice"] == "print"
    cfg[label_sets.LEAVE_SETTING] = ["Wall Shelf", label_sets.NO_TYPE]
    _press(client, "ROOM-1", "set")
    assert _counts("ROOM-1")["location:BIN-1"] == 0
    kinds = {k["kind"]: k for k in client.get("/api/label_sets/kinds").get_json()["kinds"]}
    assert kinds[label_sets.NO_TYPE]["choice"] == "leave"


def test_the_preview_says_what_a_set_holds_before_it_is_queued(client, places, monkeypatch):
    """A location's window asks what its set would print (🖨️ Print its label set (N)) and
    Edit Location what its kind says, with nothing queued."""
    rows, _cfg = places
    got = client.get("/api/label_sets/preview?id=SHELF-1").get_json()
    # Its two Sections, BOX-1 and BOX-1's two slots sit under it; a Wall Shelf is left out.
    assert got["success"] is True and got["inside"] == 5 and got["prints"] == 5, got
    assert got["kind"] == "Wall Shelf" and got["kind_choice"] == "leave" and got["own"] == "", got
    assert got["summary"] == label_sets.view({"id": "SHELF-1", "type": "location", "mode": "set"},
                                             *label_sets.read(), {})["summary"]
    box = client.get("/api/label_sets/preview?id=box-1").get_json()
    assert box["id"] == "BOX-1" and box["slots"] == 2 and box["slots_choice"] == "print", box
    assert box["inside"] == 2 and box["prints"] == 3, box
    rows[4] = dict(rows[4], extra={"slot_targets": {"1": "HEAD-1"}, "label_set": "leave", "label_set_slots": "leave"})
    box = client.get("/api/label_sets/preview?id=BOX-1").get_json()
    assert box["own"] == "leave" and box["own_slots"] == "leave", box
    assert box["prints"] == 1, box          # nothing would print: its own label starts at ×1
    leaf = client.get("/api/label_sets/preview?id=CART-1-R1").get_json()
    assert leaf["inside"] == 0 and leaf["prints"] == 1, leaf
    assert print_queue_store.snapshot()[0] == []       # nothing was queued
    r = client.get("/api/label_sets/preview?id=NOPE-9")
    assert r.status_code == 404 and r.get_json()["error"] == "not_found"
    assert client.get("/api/label_sets/preview").status_code == 400
    monkeypatch.setattr(locations_db, "last_read_failed", lambda: True)
    r = client.get("/api/label_sets/preview?id=SHELF-1")
    assert r.status_code == 503 and r.get_json()["msg"] == label_sets.UNREAD_WORDS


def test_following_its_kind_adds_no_extra_to_a_location_that_has_none(client, places, monkeypatch):
    """Every Edit Location save sends its choice, '' to follow its kind: a location with no
    extra of its own is saved with none (an empty one was written onto every location saved)."""
    saved = []
    monkeypatch.setattr(locations_db, "save_locations_list", lambda lst: saved.append(lst) or True)
    new = {"LocationID": "CART-1", "Name": "Cart", "Type": "Cart", "Max Spools": "1", "parent_id": "ROOM-1",
           "label_set": "", "label_set_slots": ""}
    r = client.post("/api/locations", json={"old_id": "CART-1", "new_data": new})
    assert r.status_code == 200, r.get_json()
    cart = next(x for x in saved[-1] if x["LocationID"] == "CART-1")
    assert "extra" not in cart and "label_set" not in cart, cart
    r = client.post("/api/locations", json={"old_id": "", "new_data": dict(new, LocationID="CART-2", label_set="leave")})
    assert r.status_code == 200, r.get_json()
    assert next(x for x in saved[-1] if x["LocationID"] == "CART-2")["extra"] == {"label_set": "leave"}


def test_edit_locations_own_choice_is_kept_in_its_extra_beside_its_feeds(client, places, monkeypatch):
    rows, _cfg = places
    saved = []
    monkeypatch.setattr(locations_db, "save_locations_list", lambda lst: saved.append(lst) or True)
    new = {"LocationID": "BOX-1", "Name": "Box", "Type": "Dryer Box", "Max Spools": "2",
           "parent_id": "SHELF-1-S1", "label_set": "leave", "label_set_slots": "print"}
    r = client.post("/api/locations", json={"old_id": "BOX-1", "new_data": new})
    assert r.status_code == 200, r.get_json()
    box = next(x for x in saved[-1] if x["LocationID"] == "BOX-1")
    assert box["extra"] == {"slot_targets": {"1": "HEAD-1"}, "label_set": "leave", "label_set_slots": "print"}
    assert "label_set" not in box
    rows[:] = saved[-1]
    r = client.post("/api/locations", json={"old_id": "BOX-1", "new_data": dict(new, label_set="",
                                                                               label_set_slots=None)})
    assert r.status_code == 200, r.get_json()
    box = next(x for x in saved[-1] if x["LocationID"] == "BOX-1")
    assert box["extra"] == {"slot_targets": {"1": "HEAD-1"}}
    r = client.post("/api/locations", json={"old_id": "BOX-1", "new_data": dict(new, label_set="maybe")})
    assert r.status_code == 400
