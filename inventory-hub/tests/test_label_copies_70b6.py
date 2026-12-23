"""Group 70b.6: copies of a queued label (Derek, 2026-12-16: "I know there's certain
instances where I printed 1, 2, or 3 of the same label at any one time to use in
different locations for a reason. Being able to queue up multiple of the same label
from within the print queue would be useful").

FCC's print queue keeps a count per label (`copies`, 2 to MAX_COPIES; kept only when
more than one, so a label printed once is stored as it always was), set from the print
queue window's − and + through `POST /api/state/queue/copies`. Everything that prints
the queue honours it:
  * a print job keeps the copies its labels had when it was made, its helper gets each
    label's pictures that many times (a place's label with its slots' labels, each
    copy), and so do the printer's own commands;
  * 📄 Send writes a label's CSV row that many times (a place's slot rows too);
  * a job holds MAX_LABELS_PER_JOB labels at most, copies counted;
  * the Activity Log counts copies and names them ("#57 ×2").
A card's 🖨️ pressed again for a label the queue holds adds a copy (Derek, 2026-12-17:
"pressing multiple times could queue up multiple ... (As in changes the count)"): the same
route with {key, add: 1}, which adds to what FCC holds, at most MAX_COPIES, and says
`at_most` when FCC held that many already.

On the real routes over a fresh print queue in tmp_path, with label_jobs' tests'
made-up records and label_batch's Spoolman fake. Offline.
"""
from __future__ import annotations

import base64
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import label_jobs  # noqa: E402
import label_raster  # noqa: E402
import locations_db  # noqa: E402
import print_queue_store  # noqa: E402
import state  # noqa: E402
from test_label_batch_70 import _rows, _spool, out, sm  # noqa: E402,F401  (fixtures)
from test_label_jobs_70b import (  # noqa: E402,F401  (fixtures and helpers)
    _add, _auth, _make, _next_answer, _queue, _report, logs, queue, records)


@pytest.fixture
def client():
    return app_module.app.test_client()


def _copies(client, key, n):
    return client.post("/api/state/queue/copies", json={"key": key, "copies": n})


def _held():
    return {f"{i['type']}:{i['id']}": i.get("copies") for i in state.GLOBAL_QUEUE}


# --- the queue keeps a count per label -------------------------------------------

def test_the_queue_keeps_copies_only_when_more_than_one_and_never_past_the_most():
    clean = print_queue_store._clean
    assert clean({"id": 57, "type": "spool", "display": "x"}) == {"id": 57, "type": "spool", "display": "x"}
    assert clean({"id": 57, "copies": 1})["id"] == 57 and "copies" not in clean({"id": 57, "copies": 1})
    assert clean({"id": 57, "copies": 3})["copies"] == 3
    assert clean({"id": 57, "copies": 3.0})["copies"] == 3
    assert clean({"id": 57, "copies": 99})["copies"] == print_queue_store.MAX_COPIES == 10
    for odd in (True, 0, -2, "3", 2.5, None, [2]):
        assert "copies" not in clean({"id": 57, "copies": odd}), odd


def test_copies_are_set_from_the_queue_and_kept_across_a_restart(client, queue, monkeypatch):
    _queue(("spool", 57), ("location", "DRYBOX-1"))
    rev = print_queue_store.rev()
    r = _copies(client, "spool:57", 3)
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert body["success"] is True and body["copies"] == 3
    assert [i.get("copies") for i in body["queue"]] == [3, None]
    assert body["rev"] != rev, "a change counts a revision, so every page takes it"
    assert _copies(client, "spool:57", 3).get_json()["rev"] == body["rev"], "the same count changes nothing"
    # FCC starts again: the count is in its file.
    monkeypatch.setattr(state, "GLOBAL_QUEUE", [])
    monkeypatch.setattr(print_queue_store, "_KEPT", False)
    print_queue_store.load()
    assert _held() == {"spool:57": 3, "location:DRYBOX-1": None}
    assert json.loads(queue.read_text(encoding="utf-8"))["queue"][0]["copies"] == 3


def test_one_copy_drops_the_count_so_the_label_is_kept_as_it_always_was(client):
    _queue(("spool", 57))
    _copies(client, "spool:57", 2)
    r = _copies(client, "spool:57", 1)
    assert r.status_code == 200 and r.get_json()["queue"] == [{"id": 57, "type": "spool", "display": "spool 57"}]


def test_a_count_fcc_cant_take_or_a_label_not_queued_changes_nothing_in_words(client):
    _queue(("spool", 57))
    for bad in (0, 11, True, "2", 2.5, None):
        r = _copies(client, "spool:57", bad)
        assert r.status_code == 400 and r.get_json()["error"] == "bad_copies", bad
        assert r.get_json()["msg"] == "Copies is a whole number from 1 to 10."
    r = client.post("/api/state/queue/copies", json={"copies": 2})
    assert r.status_code == 400 and r.get_json()["error"] == "bad_key"
    r = client.post("/api/state/queue/copies", data="not json", content_type="application/json")
    assert r.status_code == 400
    r = _copies(client, "spool:58", 2)
    assert r.status_code == 404
    assert r.get_json() == {"success": False, "error": "not_queued",
                            "msg": "That label isn't in the print queue any more.",
                            "queue": [{"id": 57, "type": "spool", "display": "spool 57"}],
                            "rev": print_queue_store.rev()}
    assert _held() == {"spool:57": None}


def test_adding_a_label_queued_already_keeps_its_copies(client):
    _queue(("spool", 57))
    _copies(client, "spool:57", 2)
    r = client.post("/api/state/queue/add", json={"items": [{"id": 57, "type": "spool", "display": "again"}]})
    assert r.status_code == 200 and _held() == {"spool:57": 2}


def _add_copy(client, key, more=1):
    return client.post("/api/state/queue/copies", json={"key": key, "add": more})


def test_a_press_again_adds_a_copy_to_what_fcc_holds_up_to_the_most(client):
    """A card's 🖨️ pressed again adds one to what FCC holds, never to what a page last
    saw, so two browsers' presses both count; at the most, nothing changes, and the
    answer says so."""
    _queue(("spool", 57), ("filament", 12))
    rev = print_queue_store.rev()
    r = _add_copy(client, "spool:57")
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert (body["success"], body["copies"], body["at_most"]) == (True, 2, False)
    assert [i.get("copies") for i in body["queue"]] == [2, None]
    assert body["rev"] != rev, "a change counts a revision, so every page takes it"
    # Another browser set five meanwhile: this press makes it six, not three.
    _copies(client, "spool:57", 5)
    assert _add_copy(client, "spool:57").get_json()["copies"] == 6
    # Up to the most, never past it.
    body = _add_copy(client, "spool:57", 9).get_json()
    assert (body["copies"], body["at_most"]) == (10, False)
    rev = body["rev"]
    body = _add_copy(client, "spool:57").get_json()
    assert (body["success"], body["copies"], body["at_most"]) == (True, 10, True)
    assert body["rev"] == rev, "at the most, nothing changed"
    assert _held() == {"spool:57": 10, "filament:12": None}
    assert print_queue_store.add_copies("spool:58") is None
    assert print_queue_store.add_copies("filament:12") == (1, 2)


def test_an_add_fcc_cant_take_or_a_label_not_queued_changes_nothing_in_words(client):
    _queue(("spool", 57))
    # Group 70b.7: a step down by up to 9 is the queue window's − (test_label_one_at_a_time_70b).
    for bad in (0, 11, True, "1", 1.5, -10):
        r = _add_copy(client, "spool:57", bad)
        assert r.status_code == 400 and r.get_json()["error"] == "bad_copies", bad
        assert r.get_json()["msg"] == "Add is a whole number from -9 to 10, never 0."
    r = client.post("/api/state/queue/copies", json={"key": "spool:57", "add": 1, "copies": 3})
    assert r.status_code == 400
    assert r.get_json()["msg"] == "Send copies (how many print) or add (how many more), not both."
    r = client.post("/api/state/queue/copies", json={"add": 1})
    assert r.status_code == 400 and r.get_json()["error"] == "bad_key"
    r = _add_copy(client, "spool:58")
    assert r.status_code == 404
    assert r.get_json() == {"success": False, "error": "not_queued",
                            "msg": "That label isn't in the print queue any more.",
                            "queue": [{"id": 57, "type": "spool", "display": "spool 57"}],
                            "rev": print_queue_store.rev()}
    assert _held() == {"spool:57": None}


# --- FCC's own printing prints each copy ---------------------------------------------

def test_a_job_prints_each_label_as_many_times_as_it_was_queued(client, logs):
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("filament", 12), ("location", "DRYBOX-1"))
    _copies(client, "spool:57", 2)
    _copies(client, "location:DRYBOX-1", 2)
    made = _make(client, printer, "spool:57", "filament:12", "location:DRYBOX-1").get_json()
    assert made["success"] is True
    (job,) = made["jobs"]
    assert [(lab["id"], lab.get("copies")) for lab in job["labels"]] == [(57, 2), (12, None), ("DRYBOX-1", 2)], \
        "every label size in one job (Derek's D5, 2026-12-18)"
    # The printer's own commands keep every size in one job (D5); through Windows' driver each
    # size is a job of its own (the review of the 70 series).
    first = client.post("/api/label_jobs/next", json={"commands": True}, headers=_auth(printer)).get_json()
    assert [(lab["key"], lab["kind"]) for lab in first["labels"]] == [
        ("spool:57", "spool"), ("spool:57", "spool"), ("filament:12", "filament")] + [
        ("location:DRYBOX-1", "location"), ("location:DRYBOX-1", "slot"), ("location:DRYBOX-1", "slot")] * 2, \
        "each copy of a place prints its label and its slots' labels"
    sent = [m for m, *_ in logs if m.startswith("🖨️ ") and "sent to the label printer" in m]
    assert sent == ["🖨️ 5 labels sent to the label printer “Computer room”: #57 ×2, filament #12 and DRYBOX-1 ×2."]
    _report(client, printer, first["job"], printed=True)
    assert any(m == "🖨️ Label printer “Computer room” printed 5 labels: #57 ×2, filament #12 and DRYBOX-1 ×2."
               for m, *_ in logs)
    assert state.GLOBAL_QUEUE == []


def test_the_printers_own_commands_print_each_copy_too(client):
    printer = _add(client, "Computer room")
    _queue(("spool", 57))
    _copies(client, "spool:57", 3)
    _make(client, printer, "spool:57")
    answer = client.post("/api/label_jobs/next", json={"commands": True}, headers=_auth(printer)).get_json()
    assert len(answer["labels"]) == 3
    pieces = [base64.b64decode(p) for p in answer["raster_pages"]]
    assert len(pieces) == 3, "each copy is a piece of its own, sent and confirmed on its own"
    assert len(label_raster.decode(b"".join(pieces))) == 3


def test_a_job_keeps_the_copies_its_labels_had_when_it_was_made(client):
    printer = _add(client, "Computer room")
    _queue(("spool", 57))
    _copies(client, "spool:57", 2)
    _make(client, printer, "spool:57")
    _copies(client, "spool:57", 4)
    answer = _next_answer(client, printer).get_json()
    assert len(answer["labels"]) == 2


def test_a_job_holds_its_most_labels_with_copies_counted(client, monkeypatch):
    monkeypatch.setattr(label_jobs, "MAX_LABELS_PER_JOB", 4)
    printer = _add(client, "Computer room")
    _queue(("spool", 1), ("spool", 2), ("spool", 3))
    _copies(client, "spool:1", 3)
    _copies(client, "spool:2", 2)
    made = _make(client, printer, "spool:1", "spool:2", "spool:3").get_json()
    assert [[lab["id"] for lab in j["labels"]] for j in made["jobs"]] == [[1], [2, 3]]


# --- 📄 Send writes each copy ------------------------------------------------------

def _send(client, ids, mode="spool"):
    return client.post("/api/print_batch_csv", json={
        "ids": ids, "mode": mode, "clear_old": True, "from_queue": True}).get_json()


def test_a_send_writes_a_labels_row_as_many_times_as_it_was_queued(client, out, sm):
    _spool(sm, 57)
    _spool(sm, 58)
    _queue(("spool", 57), ("spool", 58))
    _copies(client, "spool:57", 2)
    body = _send(client, [57, 58])
    assert body["success"] is True and body["written"] == [57, 58]
    assert [r[0] for r in _rows(out / "labels_spool.csv")[1:]] == ["57", "57", "58"]
    assert state.GLOBAL_QUEUE == []


def test_a_send_writes_a_places_slot_rows_with_each_copy(client, out, sm, monkeypatch):
    monkeypatch.setattr(locations_db, "load_locations_list", lambda: [
        {"LocationID": "DRYBOX-1", "Name": "Dry Box 1", "Type": "Dryer Box", "Max Spools": "2"}])
    _queue(("location", "DRYBOX-1"))
    _copies(client, "location:DRYBOX-1", 2)
    body = _send(client, ["DRYBOX-1"], mode="location")
    assert body["success"] is True
    assert [r[0] for r in _rows(out / "labels_locations.csv")[1:]] == ["DRYBOX-1", "DRYBOX-1"]
    assert [r[1] for r in _rows(out / "slots_to_print.csv")[1:]] == ["Slot 1", "Slot 2", "Slot 1", "Slot 2"]


def test_an_older_pages_send_writes_one_of_each_as_it_always_did(client, out, sm):
    """Guard: a send that doesn't name the queue (an older page) reads no copies."""
    _spool(sm, 57)
    _queue(("spool", 57))
    _copies(client, "spool:57", 2)
    body = client.post("/api/print_batch_csv", json={"ids": [57], "mode": "spool", "clear_old": True}).get_json()
    assert body["success"] is True
    assert [r[0] for r in _rows(out / "labels_spool.csv")[1:]] == ["57"]
