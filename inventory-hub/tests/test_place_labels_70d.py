"""Group 70d.2 / 70d.3: a place's window, the server half (label_sets.py and its routes).

Derek, 2026-12-20, at Group 70d's picture walk: a place's labels open in a window of their own
(✏️ Choose labels… from the queue, 🖨️ Print labels… from the location window), each label at
its default; *"Or, we could use p3, and just let the use use that interface to select the labes
that go to the queue? One button, defaults to the standard print things."* So the server hands
the window every label with its default (a kind's default from ⚙️ Settings' 📍 Location label
defaults, or the location's own override from Edit Location), takes a window's plan whole when
it adds a place, and sets many labels' counts at once for a place in the queue (its − and +,
Only its own label, Leave these out, Back to the defaults).

On the real routes and functions, over a fresh print queue in tmp_path and a made-up tree of
places (the same tree as Group 70c's tests). No Spoolman, no printer, no browser: offline.
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import config_loader  # noqa: E402
import label_sets  # noqa: E402
import locations_db  # noqa: E402
import print_queue_store  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402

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
def places(monkeypatch):
    """The made-up tree of places, and a config whose kinds leave a Wall Shelf out."""
    rows = [dict(r) for r in ROWS]
    cfg = {label_sets.LEAVE_SETTING: ["Wall Shelf"]}
    monkeypatch.setattr(locations_db, "load_locations_list", lambda: [dict(r) for r in rows])
    monkeypatch.setattr(locations_db, "last_read_failed", lambda: False)
    monkeypatch.setattr(config_loader, "load_config", lambda: cfg)
    monkeypatch.setattr(spoolman_api, "read_spool_list", lambda allow_archived=False: ([], None))
    return rows, cfg


def _entry(lid):
    return next((i for i in state.GLOBAL_QUEUE if (i.get("type") or "spool") == "location" and i.get("id") == lid), None)


def _members(view):
    return {m["key"]: m for m in view["members"]}


def _plan(client, lid, counts, mode="set", more=()):
    items = [{"id": lid, "type": "location", "display": lid.title(), "mode": mode, "counts": counts}]
    return client.post("/api/state/queue/add", json={"items": items + list(more)})


# --- each label's default ------------------------------------------------------------------

def test_a_queued_places_labels_carry_their_default_whatever_its_mode(client):
    """A place queued for its own label alone (🖨️ Print Location Label's 'label' mode) still
    tells the window each label's default, so its window can fold a label left out by default
    and put the defaults back: a Wall Shelf left out by its kind, the rest printing, and the
    places it sits in never by default."""
    r = client.post("/api/state/queue/add", json={"items": [{"id": "SHELF-1", "type": "location", "mode": "label"}]})
    assert r.status_code == 200, r.get_json()
    view = r.get_json()["sets"]["SHELF-1"]
    ms = _members(view)
    assert ms["location:SHELF-1"]["count"] == 1 and ms["location:SHELF-1"]["default"] == 0
    assert ms["location:SHELF-1-S1"]["count"] == 0 and ms["location:SHELF-1-S1"]["default"] == 1
    assert ms["slot:BOX-1:2"]["default"] == 1
    assert ms["location:ROOM-1"]["default"] == 0


def test_a_locations_own_override_is_its_labels_default(client, places):
    """Edit Location's 📍 Label default (the row's own override) wins over its kind's."""
    rows, _cfg = places
    next(r for r in rows if r["LocationID"] == "SHELF-1-S2")["extra"] = {label_sets.OWN: "leave"}
    ms = _members(label_sets.preview("SHELF-1"))
    assert ms["location:SHELF-1-S2"]["default"] == 0
    assert ms["location:SHELF-1-S1"]["default"] == 1


def test_preview_lists_every_label_at_its_default():
    """🖨️ Print labels… opens a place not queued as a plan: every label, at its default."""
    got = label_sets.preview("SHELF-1")
    ms = _members(got)
    assert list(ms) == ["location:ROOM-1", "location:SHELF-1", "location:SHELF-1-S1", "location:BOX-1",
                        "slot:BOX-1:1", "slot:BOX-1:2", "location:SHELF-1-S2"]
    assert {k: m["count"] for k, m in ms.items()} == {k: m["default"] for k, m in ms.items()}
    assert sum(m["count"] for m in ms.values()) == got["prints"] == 5


def test_a_plan_names_the_queued_places_that_print_each_label_too(client):
    """A label two queued places count prints with each of them. The queue's rows said so (Group
    70c); the place's own window says it now, before the place is queued too."""
    r = client.post("/api/state/queue/add", json={"items": [
        {"id": "BOX-1", "type": "location", "mode": "set"}, {"id": "CART-1", "type": "location", "mode": "set"}]})
    assert r.status_code == 200, r.get_json()
    ms = _members(label_sets.preview("SHELF-1"))
    assert {k: m["also"] for k, m in ms.items() if m["also"]} == {
        k: [{"id": "BOX-1", "count": 1}] for k in ("location:BOX-1", "slot:BOX-1:1", "slot:BOX-1:2")}
    # Its own entry, once it is in the queue, is never named beside its own labels.
    client.post("/api/state/queue/add", json={"items": [{"id": "SHELF-1", "type": "location", "mode": "set"}]})
    ms = _members(label_sets.preview("SHELF-1"))
    assert ms["location:SHELF-1-S1"]["also"] == [] and ms["slot:BOX-1:1"]["also"] == [{"id": "BOX-1", "count": 1}]


# --- a plan added whole ----------------------------------------------------------------------

def test_a_places_plan_joins_the_queue_whole_at_its_counts(client):
    """Add from a place's window queues the place at the window's counts, keeping only the
    counts that differ from each label's default, so a label put back to its default follows
    its kind again."""
    r = _plan(client, "SHELF-1", {"location:SHELF-1-S2": 0, "slot:BOX-1:1": 2, "location:ROOM-1": 1,
                                  "location:SHELF-1-S1": 1})
    body = r.get_json()
    assert r.status_code == 200, body
    assert "location:SHELF-1" in body["added"]
    assert body["planned"] == [{"key": "location:SHELF-1", "what": "added", "prints": 6}]
    entry = _entry("SHELF-1")
    assert entry["mode"] == "set"
    assert entry["counts"] == {"location:SHELF-1-S2": 0, "slot:BOX-1:1": 2, "location:ROOM-1": 1}
    assert body["sets"]["SHELF-1"]["prints"] == 6


def test_a_plans_spool_labels_join_the_queue_with_it(client):
    """The spool labels a place's window adds go in the same request, as ordinary spool rows."""
    r = _plan(client, "SHELF-1", {}, more=[{"id": 57, "type": "spool"}, {"id": 58, "type": "spool"}])
    assert r.status_code == 200, r.get_json()
    keys = [f"{i.get('type') or 'spool'}:{i.get('id')}" for i in state.GLOBAL_QUEUE]
    assert keys == ["location:SHELF-1", "spool:57", "spool:58"]


def test_a_plan_for_a_place_queued_meanwhile_adds_nothing(client):
    """A place queued from another window while this one was open: the plan adds nothing,
    not its spools either, and says why; the queued place stays as it was."""
    client.post("/api/state/queue/add", json={"items": [{"id": "SHELF-1", "type": "location", "mode": "label"}]})
    before = [dict(i) for i in state.GLOBAL_QUEUE]
    r = _plan(client, "SHELF-1", {"location:SHELF-1-S1": 2}, more=[{"id": 57, "type": "spool"}])
    body = r.get_json()
    assert r.status_code == 409 and body["error"] == "queued_meanwhile", body
    assert "SHELF-1 is in the print queue already" in body["msg"] and "🛒 Queue" in body["msg"]
    assert state.GLOBAL_QUEUE == before


@pytest.mark.parametrize("lid,counts,mode,status,error", [
    ("SHELF-1", {"location:SHELF-1-S1": 0, "location:SHELF-1-S2": 0, "location:BOX-1": 0,
                 "slot:BOX-1:1": 0, "slot:BOX-1:2": 0, "location:SHELF-1": 0}, "set", 400, "nothing"),
    ("SHELF-9", {}, "set", 404, "gone"),
    ("SHELF-1", {"location:SHELF-1-S1": 11}, "set", 400, "bad_counts"),
    ("SHELF-1", {"location:SHELF-1-S1": True}, "set", 400, "bad_counts"),
    ("SHELF-1", {"location:SHELF-1-S1": "2"}, "set", 400, "bad_counts"),
    ("SHELF-1", ["location:SHELF-1-S1"], "set", 400, "bad_counts"),
    ("SHELF-1", {"location:SHELF-1-S1": 2}, "label", 400, "bad_mode"),
])
def test_a_plan_that_cant_be_added_adds_nothing(client, lid, counts, mode, status, error):
    r = _plan(client, lid, counts, mode=mode, more=[{"id": 57, "type": "spool"}])
    body = r.get_json()
    assert r.status_code == status and body["error"] == error, body
    assert body.get("msg")
    assert state.GLOBAL_QUEUE == []


def test_a_plan_leaves_out_a_label_the_file_no_longer_holds(client):
    """A label that left the locations file while the window was open is left out, not an error."""
    r = _plan(client, "SHELF-1", {"location:SHELF-1-S1": 2, "location:GONE-1": 3})
    assert r.status_code == 200, r.get_json()
    assert _entry("SHELF-1")["counts"] == {"location:SHELF-1-S1": 2}


# --- counts set at once ----------------------------------------------------------------------

def test_the_window_sets_many_labels_of_a_queued_place_at_once(client):
    """Leave these out, Only its own label and the like: one request sets every label it names,
    the rest as they were; setting them all back to their defaults keeps no counts at all."""
    client.post("/api/state/queue/add", json={"items": [{"id": "SHELF-1", "type": "location", "mode": "set"}]})
    r = client.post("/api/state/queue/counts", json={"key": "location:SHELF-1", "counts": {
        "location:SHELF-1-S1": 0, "location:SHELF-1-S2": 0, "location:SHELF-1": 1}})
    body = r.get_json()
    assert r.status_code == 200 and body["what"] == "changed", body
    assert body["prints"] == 4  # its own label, BOX-1 and its two slots
    assert body["sets"]["SHELF-1"]["prints"] == 4
    again = client.post("/api/state/queue/counts", json={"key": "location:SHELF-1", "counts": {
        "location:SHELF-1-S1": 0}}).get_json()
    assert again["what"] == "same"
    back = client.post("/api/state/queue/counts", json={"key": "location:SHELF-1", "counts": {
        "location:SHELF-1-S1": 1, "location:SHELF-1-S2": 1, "location:SHELF-1": 0}}).get_json()
    assert back["what"] == "changed" and back["prints"] == 5
    assert _entry("SHELF-1").get("counts", {}) == {}


@pytest.mark.parametrize("body,status,error", [
    ({"key": "location:SHELF-1", "counts": {"location:SHELF-1-S1": 2}}, 404, "not_queued"),
    ({"key": "spool:57", "counts": {"location:SHELF-1-S1": 2}}, 400, "bad_key"),
    ({"key": "location:", "counts": {"location:SHELF-1-S1": 2}}, 400, "bad_key"),
    ({"key": "location:SHELF-1", "counts": {}}, 400, "bad_counts"),
    ({"key": "location:SHELF-1"}, 400, "bad_counts"),
])
def test_the_counts_route_refuses_what_it_cant_set(client, body, status, error):
    r = client.post("/api/state/queue/counts", json=body)
    got = r.get_json()
    assert r.status_code == status and got["error"] == error, got
    assert got.get("msg")


def test_the_counts_route_refuses_a_count_it_cant_take(client):
    client.post("/api/state/queue/add", json={"items": [{"id": "SHELF-1", "type": "location", "mode": "set"}]})
    before = [dict(i) for i in state.GLOBAL_QUEUE]
    for bad in (11, -1, True, "1", 1.5):
        r = client.post("/api/state/queue/counts", json={"key": "location:SHELF-1", "counts": {"location:SHELF-1-S1": bad}})
        assert r.status_code == 400 and r.get_json()["error"] == "bad_counts", bad
    assert state.GLOBAL_QUEUE == before
