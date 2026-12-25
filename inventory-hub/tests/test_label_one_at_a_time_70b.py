"""Group 70b.7: a label printer prints one copy at a time (label_jobs.py, routes_label_jobs.py).

Derek, 2026-12-18: "if 3 were queued and somebody realizes after the fact that maybe they
clicked the print button too many times, we'll send it to print, and then wanted to stop the
prints. You should probably send them individually and clear them individually. That way we
can cancel mid-print on the first one if they only really needed the first one."

A helper that sends the printer's own commands and says `helper` 2 or more gets each picture
of a job on its own, and says after each which pictures are out (cut) and which is printing.
FCC takes each copy off the print queue once every picture of it is out, leaves out the
copies the queue's count no longer wants, answers what it still wants printed (`todo`), and
stops the job part-way at a person's Cancel. Any other helper, and the driver way, keep the
whole-job rules.

On the real routes, over a fresh print queue in tmp_path (conftest gives each test its own
label printers and jobs) and made-up records. No Spoolman, no printer, no browser: offline.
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
import spoolman_api  # noqa: E402
import state  # noqa: E402

PRINTER = "Computer room"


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


def _filament_record(fid):
    return {"id": fid, "name": "Galaxy Black", "material": "PLA", "color_hex": "3d3e3d",
            "vendor": {"id": 4, "name": "Northwind"}, "extra": {}}


@pytest.fixture(autouse=True)
def records(monkeypatch):
    """Made-up records: spools and filaments 1 to 300, a shelf, and a box of two slots (its
    label and its two slots' labels: three pictures a copy)."""
    monkeypatch.setattr(spoolman_api, "read_spool_list", lambda allow_archived=False: (
        [{"id": i, "remaining_weight": 500, "filament": _filament_record(12)} for i in range(1, 301)], None))
    monkeypatch.setattr(spoolman_api, "read_filament_list", lambda: (
        [_filament_record(i) for i in range(1, 301)], None))
    monkeypatch.setattr(locations_db, "load_locations_list", lambda: [
        {"LocationID": "SHELF-1", "Name": "Shelf 1", "Type": "Shelf", "Max Spools": ""},
        {"LocationID": "DRYBOX-1", "Name": "Dry Box 1", "Type": "Dryer Box", "Max Spools": "2"}])
    monkeypatch.setattr(locations_db, "last_read_failed", lambda: False)


@pytest.fixture
def logs(monkeypatch):
    lines = []
    monkeypatch.setattr(state, "add_log_entry", lambda msg, *a, **k: lines.append(msg))
    return lines


@pytest.fixture
def clock(monkeypatch):
    now = {"t": 1800000000.0}
    monkeypatch.setattr(label_jobs, "_now", lambda: now["t"])
    return now


# --- the steps a person and a helper take ------------------------------------------

def _printer(client):
    r = client.post("/api/label_printers", json={"name": PRINTER})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["printer"]


def _auth(printer):
    return {"Authorization": "Bearer " + printer["token"]}


def _queue(key, copies=1):
    kind, _, rid = key.partition(":")
    item = {"id": int(rid) if rid.isdigit() else rid, "type": kind, "display": key}
    if copies > 1:
        item["copies"] = copies
    print_queue_store.add([item])


def _held(key):
    """The copies the print queue holds of a label, 0 when it holds none."""
    for item in state.GLOBAL_QUEUE:
        if print_queue_store.key_of(item) == key:
            return print_queue_store.copies_of(item)
    return 0


def _make(client, printer, *keys):
    r = client.post("/api/label_jobs", json={"printer": printer["id"], "keys": list(keys)})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["jobs"][0]


def _take(client, printer, commands=True, helper=2):
    body = {"commands": commands}
    if helper is not None:
        body["helper"] = helper
    r = client.post("/api/label_jobs/next", json=body, headers=_auth(printer))
    assert r.status_code == 200, r.get_json()
    return r.get_json()


class Helper:
    """A helper printing one job one copy at a time: its words and its report, as the
    helper sends them (label_helper/fcc-label-helper.ps1)."""

    def __init__(self, client, printer, answer):
        self.client, self.printer, self.answer = client, printer, answer
        self.job = answer["job"]
        self.of = len(answer["labels"])

    def word(self, pages, printing):
        body = {"attempt": self.job["attempt"], "printed": len(pages) + (printing is not None),
                "of": self.of, "held": "", "pages": pages, "printing": printing}
        return self.client.post(f"/api/label_jobs/{self.job['id']}/progress", json=body,
                                headers=_auth(self.printer))

    def todo(self, pages, printing):
        r = self.word(pages, printing)
        assert r.status_code == 200, r.get_json()
        return r.get_json()["todo"]

    def report(self, printed, pages, printing=None, words=None, stopped=None, close=None, sent=None):
        body = {"attempt": self.job["attempt"], "printed": printed, "pages": pages, "printing": printing}
        for k, v in (("words", words), ("stopped", stopped), ("close", close), ("sent", sent)):
            if v is not None:
                body[k] = v
        return self.client.post(f"/api/label_jobs/{self.job['id']}/report", json=body,
                                headers=_auth(self.printer))

    def ended(self, *a, **k):
        r = self.report(*a, **k)
        assert r.status_code == 200, r.get_json()
        return r.get_json()["job"]


def _job(client, jid):
    r = client.get("/api/label_jobs")
    assert r.status_code == 200
    return {j["id"]: j for j in r.get_json()["jobs"]}[jid]


def _step(client, key, add):
    return client.post("/api/state/queue/copies", json={"key": key, "add": add})


def _started(client, key="spool:57", copies=3):
    """A printer, a label queued `copies` times, its job taken by a helper that prints one copy
    at a time."""
    printer = _printer(client)
    _queue(key, copies)
    _make(client, printer, key)
    return Helper(client, printer, _take(client, printer))


# --- the pictures, one at a time ------------------------------------------------------

def test_a_new_helpers_job_says_its_helper_while_fcc_draws_its_labels(client):
    """Between its printer's take and the plan FCC draws, a new helper's job reads follows
    false: its `helper` tells the page it isn't an older helper's (no "update the helper")."""
    printer = _printer(client)
    _queue("spool:57", 2)
    _make(client, printer, "spool:57")
    with label_jobs._LOCK:
        taken = label_jobs.take_next(label_jobs._printer(printer["id"]), {"commands": True, "helper": 2})
    assert taken["follows"] is False and taken["helper"] == 2
    seen = _job(client, taken["id"])
    assert seen["way"] == "commands" and seen["helper"] == 2


def test_a_helper_that_says_helper_2_gets_each_picture_on_its_own(client):
    h = _started(client, copies=3)
    a = h.answer
    assert "raster_pages" not in a
    assert [(lab["index"], lab["copy"], lab["part"], lab["key"]) for lab in a["labels"]] == [
        (0, 1, 0, "spool:57"), (1, 2, 0, "spool:57"), (2, 3, 0, "spool:57")]
    assert a["job"]["follows"] is True and a["job"]["way"] == "commands"
    opening = base64.b64decode(a["raster_open"])
    bodies = [base64.b64decode(b) for b in a["raster_bodies"]]
    close = base64.b64decode(a["raster_close"])
    assert opening == label_raster.opening() and close == label_raster.closing_page()
    # Written as the helper writes them, they are a whole job: three labels, closed.
    whole = opening + bodies[0] + label_raster.NEXT_PAGE + bodies[1] + label_raster.NEXT_PAGE + bodies[2] \
        + label_raster.LAST_PAGE
    assert len(label_raster.decode(whole, strict=True)) == 3
    # Stopped after the first, the blank closing page ends it.
    stopped = opening + bodies[0] + label_raster.NEXT_PAGE + close
    pages = label_raster.decode(stopped, strict=True)
    assert len(pages) == 2 and pages[-1]["blank"] and not pages[0]["blank"]


def test_any_other_helper_gets_todays_answer(client):
    printer = _printer(client)
    _queue("spool:57", 2)
    _make(client, printer, "spool:57")
    older = _take(client, printer, commands=True, helper=None)
    assert "raster_open" not in older and len(older["raster_pages"]) == 2
    assert all("index" not in lab for lab in older["labels"])
    assert older["job"]["follows"] is False and older["job"]["way"] == "commands"
    _queue("spool:58")
    _make(client, printer, "spool:58")
    driver = _take(client, printer, commands=False, helper=2)
    assert "raster_open" not in driver and "raster_pages" not in driver
    assert driver["job"]["follows"] is False and driver["job"]["way"] == "driver"


def test_each_copy_leaves_the_queue_once_it_is_out_never_while_it_is_only_printing(client):
    h = _started(client, copies=3)
    assert h.todo([], 0) == [1, 2]
    assert _held("spool:57") == 3, "printing isn't out: the label is still inside, uncut"
    assert h.todo([0], 1) == [2]
    assert _held("spool:57") == 2
    assert h.todo([0, 1], 2) == []
    assert _held("spool:57") == 1
    done = h.ended(True, [0, 1, 2])
    assert done["state"] == "printed" and done["words"] == ""
    assert _held("spool:57") == 0
    assert [c["printed"] for c in done["done_copies"]] == [3]


def test_a_places_copy_leaves_the_queue_only_once_its_label_and_its_slots_labels_are_out(client):
    h = _started(client, key="location:DRYBOX-1", copies=2)
    assert [(lab["copy"], lab["part"]) for lab in h.answer["labels"]] == [
        (1, 0), (1, 1), (1, 2), (2, 0), (2, 1), (2, 2)]
    h.todo([0, 1], 2)
    assert _held("location:DRYBOX-1") == 2, "its slots' labels aren't all out yet"
    h.todo([0, 1, 2], 3)
    assert _held("location:DRYBOX-1") == 1
    assert h.ended(True, [0, 1, 2, 3, 4, 5])["state"] == "printed"
    assert _held("location:DRYBOX-1") == 0


def test_repeated_late_and_out_of_order_words_take_nothing_twice(client):
    h = _started(client, copies=3)
    h.todo([0], 1)
    assert _held("spool:57") == 2
    h.todo([0], 1)
    assert _held("spool:57") == 2, "the same word again takes nothing more"
    assert h.todo([], 0) == [2], "a late word naming an earlier picture changes nothing"
    assert _held("spool:57") == 2
    h.todo([0, 1], 2)
    assert _held("spool:57") == 1
    h.todo([0], 1)
    assert _held("spool:57") == 1
    assert h.ended(True, [0, 1, 2])["state"] == "printed"
    assert _held("spool:57") == 0


def test_a_copy_printed_after_fcc_said_to_leave_it_out_is_printed_after_all(client):
    h = _started(client, copies=3)
    _step(client, "spool:57", -2)               # the person wants one, while the first prints
    assert h.todo([], 0) == []
    # FCC's answer never reached the helper, which printed the second copy all the same.
    assert h.todo([0], 1) == [], "done wins: the second copy isn't left out any more"
    done = h.ended(True, [0, 1])
    assert done["state"] == "printed"
    assert done["words"] == ("Printed 2 of its 3 labels: #57's other copy was left out (you lowered its "
                             "count while it printed).")
    assert _held("spool:57") == 0


# --- the person's cases ----------------------------------------------------------------

def test_three_lowered_to_one_while_the_first_prints_prints_one(client, logs):
    h = _started(client, copies=3)
    r = _step(client, "spool:57", -2)
    assert r.get_json()["copies"] == 1
    assert h.todo([], 0) == [], "the helper closes the job after the label it is on"
    done = h.ended(True, [0])
    assert done["state"] == "printed"
    assert done["words"] == ("Printed 1 of its 3 labels: #57's other 2 were left out (you lowered its count "
                             "while it printed).")
    assert done["done_copies"] == [{"key": "spool:57", "copies": 3, "printed": 1, "left_out": 2,
                                    "taken_off": 0, "stays": 0, "finishing": 0, "why": "lowered"}]
    assert _held("spool:57") == 0
    assert any(m == ("🖨️ Label printer “Computer room” printed 1 label: #57. 2 more copies of #57 were left out: "
                     "its count was lowered while it printed.") for m in logs), logs


def test_three_lowered_to_two_prints_two(client):
    h = _started(client, copies=3)
    _step(client, "spool:57", -1)
    assert h.todo([], 0) == [1]
    assert h.todo([0], 1) == []
    done = h.ended(True, [0, 1])
    assert done["words"] == ("Printed 2 of its 3 labels: #57's other copy was left out (you lowered its count "
                             "while it printed).")
    assert _held("spool:57") == 0


def test_a_label_taken_off_the_queue_while_it_prints_leaves_out_its_other_copies(client):
    h = _started(client, copies=3)
    print_queue_store.remove(["spool:57"])
    assert h.todo([], 0) == []
    done = h.ended(True, [0])
    assert done["words"] == ("Printed 1 of its 3 labels: #57's other 2 were left out (you took it off the print "
                             "queue while it printed).")
    assert done["done_copies"][0]["why"] == "removed", "the page words the row from FCC's reason"
    assert _held("spool:57") == 0


def test_copies_raised_while_it_prints_wait_for_the_next_print(client, logs):
    h = _started(client, copies=3)
    _step(client, "spool:57", 2)
    assert h.todo([], 0) == [1, 2]
    h.todo([0], 1)
    h.todo([0, 1], 2)
    done = h.ended(True, [0, 1, 2])
    assert done["state"] == "printed" and done["words"] == ""
    assert _held("spool:57") == 2, "the two added stay for the next print"
    assert any("(2 more copies) stays in the print queue" in m for m in logs), logs


def test_a_place_lowered_part_way_finishes_the_copy_it_is_on_and_leaves_out_the_next(client):
    h = _started(client, key="location:DRYBOX-1", copies=2)
    h.todo([0], 1)
    _step(client, "location:DRYBOX-1", -1)
    assert h.todo([0, 1], 2) == [], "its first copy's last slot label prints; its second copy is left out"
    done = h.ended(True, [0, 1, 2])
    assert done["state"] == "printed"
    assert done["words"] == ("Printed 1 of its 2 labels: DRYBOX-1's other copy was left out (you lowered its "
                             "count while it printed).")
    assert _held("location:DRYBOX-1") == 0


# --- the driver way, and older helpers ---------------------------------------------------

def test_a_job_windows_prints_is_cleared_as_a_whole(client):
    printer = _printer(client)
    _queue("spool:57", 3)
    _make(client, printer, "spool:57")
    a = _take(client, printer, commands=False, helper=2)
    job = a["job"]
    r = client.post(f"/api/label_jobs/{job['id']}/progress", headers=_auth(printer),
                    json={"attempt": job["attempt"], "printed": 3, "of": 3, "held": ""})
    assert r.status_code == 200 and "todo" not in r.get_json()
    assert _held("spool:57") == 3, "Windows' page count isn't labels cut: nothing leaves the queue at a word"
    r = client.post(f"/api/label_jobs/{job['id']}/report", headers=_auth(printer),
                    json={"attempt": job["attempt"], "printed": True})
    assert r.status_code == 200 and r.get_json()["job"]["state"] == "printed"
    assert _held("spool:57") == 0


# --- It printed, Print again, a restart -------------------------------------------------

def test_it_printed_takes_off_only_the_copy_fcc_couldnt_confirm(client):
    h = _started(client, copies=3)
    h.todo([0], 1)
    assert _held("spool:57") == 2
    _step(client, "spool:57", 1)                # a copy added for later
    # The printer stopped after the second label printed, before its helper sent the third.
    unsure = h.ended(None, [0], printing=1, words="the printer stopped answering", sent=[0, 1])
    assert unsure["state"] == "unsure"
    assert unsure["words"] == ("1 of its 3 labels printed; FCC can't tell whether the next one came out (the "
                               "printer stopped answering). The others weren't sent and stay in the print queue.")
    r = client.post(f"/api/label_jobs/{h.job['id']}/printed")
    assert r.status_code == 200
    done = r.get_json()["job"]
    assert done["state"] == "printed"
    assert done["words"] == ("You said the next one printed: #57 left the print queue. The rest weren't sent "
                             "and stay in the print queue: #57.")
    assert _held("spool:57") == 2, "the copy never sent and the one added stay"


def test_a_late_report_after_print_again_takes_nothing_twice(client, clock):
    h = _started(client, copies=3)
    h.todo([0], 1)
    assert _held("spool:57") == 2
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    assert _job(client, h.job["id"])["state"] == "unsure"
    assert client.post(f"/api/label_jobs/{h.job['id']}/again").status_code == 200
    late = h.report(True, [0, 1, 2])
    assert late.status_code == 200, late.get_json()
    assert late.get_json()["job"]["state"] == "printed"
    assert _held("spool:57") == 0, "copies 2 and 3 left the queue, copy 1 not a second time"


def test_print_again_keeps_the_trys_record_and_the_next_take_starts_afresh(client, clock):
    h = _started(client, copies=3)
    h.todo([0], 1)
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    assert _job(client, h.job["id"])["state"] == "unsure"
    assert client.post(f"/api/label_jobs/{h.job['id']}/again").status_code == 200
    kept = label_jobs._job(h.job["id"])
    assert kept["cleared"] == [["spool:57", 1]] and kept["plan"] == [["spool:57", 3, 1]]
    again = Helper(client, h.printer, _take(client, h.printer))
    assert again.job["labels"][0]["copies"] == 2, "the copies the queue holds now, the job's own at most"
    taken = label_jobs._job(h.job["id"])
    assert taken["cleared"] == [] and taken["out"] == [] and taken["plan"] == [["spool:57", 2, 1]]
    assert again.todo([], 0) == [1]


def test_a_restart_keeps_what_the_try_cleared(client):
    h = _started(client, copies=3)
    h.todo([0], 1)
    assert _held("spool:57") == 2
    label_jobs._JOBS = []
    label_jobs.load()
    h.todo([0], 1)
    assert _held("spool:57") == 2, "the record came back from the file: nothing twice"
    h.todo([0, 1], 2)
    assert _held("spool:57") == 1


def test_a_job_taken_before_70b7_keeps_the_whole_job_rules(client, tmp_path, clock):
    printer = _printer(client)
    _queue("spool:57", 2)
    path = tmp_path / "label_jobs.json"
    old = {"id": "lj-old", "printer": printer["id"], "printer_name": PRINTER, "kind": "spool", "look": "r",
           "labels": [{"id": 57, "type": "spool", "display": "#57", "copies": 2}], "state": "taken",
           "attempt": 1, "made_at": clock["t"] - 5, "taken_at": clock["t"] - 2}
    path.write_text(json.dumps({"jobs": [old]}), encoding="utf-8")
    label_jobs._JOBS = []
    label_jobs.load()
    seen = _job(client, "lj-old")
    assert seen["way"] == "" and seen["follows"] is False and seen["can_cancel"] is False
    assert client.post("/api/label_jobs/lj-old/cancel").status_code == 409
    r = client.post("/api/label_jobs/lj-old/report", headers=_auth(printer), json={"attempt": 1, "printed": True})
    assert r.status_code == 200 and _held("spool:57") == 0


# --- the disk, the queue's file --------------------------------------------------------

def test_a_job_file_the_disk_refuses_takes_nothing_off_the_queue(client, monkeypatch):
    h = _started(client, copies=3)
    real = label_jobs._save
    monkeypatch.setattr(label_jobs, "_save", lambda *a, **k: False)
    h.todo([0], 1)
    assert _held("spool:57") == 3, "not saved as cleared, so not taken off"
    monkeypatch.setattr(label_jobs, "_save", real)
    h.todo([0, 1], 2)
    assert _held("spool:57") == 1, "the next word, which names every picture out, clears both"


def test_a_queue_fcc_couldnt_read_leaves_nothing_out(client, monkeypatch):
    h = _started(client, copies=3)
    monkeypatch.setattr(state, "GLOBAL_QUEUE", [])          # as load() reads a file it can't read
    monkeypatch.setattr(print_queue_store, "_UNREADABLE", "it isn't JSON")
    assert h.todo([], 0) == [1, 2], "an empty queue FCC couldn't read never means every copy was taken off"


# --- Cancel ------------------------------------------------------------------------------

def test_cancel_stops_after_the_label_the_printer_is_on_and_keeps_the_rest_in_the_queue(client, logs):
    h = _started(client, copies=3)
    assert h.todo([], 0) == [1, 2]
    seen = _job(client, h.job["id"])
    assert seen["can_cancel"] is True and seen["in_flight"]["copy"] == 2, "it is on the second copy now"
    r = client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={})
    assert r.status_code == 200, r.get_json()
    asked = r.get_json()["job"]
    assert asked["words"] == label_jobs.CANCEL_COMMANDS_WORDS and asked["can_cancel"] is False
    w = h.word([0], 1)
    assert w.get_json()["todo"] == [] and w.get_json()["cancel"] is True
    done = h.ended(False, [0, 1], stopped="cancel", close="ok")
    assert done["state"] == "cancelled"
    assert done["words"] == "Cancelled after 2 of its 3 labels printed: #57 stays in the print queue."
    assert _held("spool:57") == 1
    assert any(m.startswith("🖨️ You cancelled the print job for label printer “Computer room” (3 labels: #57 ×3) while it "
                            "printed: it stops once the printer has printed the 2 labels it already has (#57 ×2). "
                            "The labels it doesn't print stay in the print queue.") for m in logs), logs


def test_cancel_can_take_the_labels_it_doesnt_print_off_the_queue(client, logs):
    h = _started(client, copies=3)
    h.todo([], 0)
    r = client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={"take_off": True})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["job"]["words"] == label_jobs.CANCEL_TAKE_OFF_WORDS
    assert r.get_json()["job"]["cancel_take_off"] is True
    assert _held("spool:57") == 2, "the third copy left the queue; the second, which its helper has, may print"
    # "1 copy of #57": #57 was queued 3 times, and 2 stay (the check of the review of 70b.7).
    assert any(m.endswith("You took 1 copy of #57 off the print queue.") for m in logs), logs
    assert h.todo([0], 1) == []
    done = h.ended(False, [0, 1], stopped="cancel", close="ok")
    assert done["state"] == "cancelled"
    assert done["words"] == "Cancelled after 2 of its 3 labels printed: you took #57's other copy off the print queue."
    assert _held("spool:57") == 0


def test_a_job_printing_its_last_label_has_nothing_left_to_stop(client):
    h = _started(client, copies=2)
    assert h.todo([], 0) == [1]
    seen = _job(client, h.job["id"])
    assert seen["can_cancel"] is False
    r = client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={})
    assert r.status_code == 409 and r.get_json()["error"] == "last_label"
    assert r.get_json()["msg"] == "That job is printing its last label, so there is nothing left to stop."


def test_a_cancel_that_came_too_late_ends_printed(client):
    h = _started(client, copies=3)
    h.todo([], 0)
    assert client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={}).status_code == 200
    # Its next word never reached FCC; the helper printed the rest from its own list.
    done = h.ended(True, [0, 1, 2])
    assert done["state"] == "printed" and done["words"] == "Printed before your Cancel reached its helper."
    assert _held("spool:57") == 0


def test_a_cancel_whose_closing_page_failed_says_a_label_may_be_inside(client):
    h = _started(client, copies=3)
    h.todo([], 0)
    client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={})
    h.todo([0], 1)
    done = h.ended(False, [0], printing=1, stopped="cancel", close="silent")
    assert done["state"] == "cancelled"
    # "came out": FCC counts the labels cut, and one printed may be inside (the check of the
    # review of Group 70b.7).
    assert done["words"] == ("Cancelled after 1 of its 3 labels came out: #57 ×2 stays in the print queue. "
                             + label_jobs.INSIDE_WORDS)
    assert _held("spool:57") == 2, "the label that may be inside stays, in case it was spoiled"


def test_a_cancel_whose_closing_page_printed_before_its_trouble_says_no_label_is_inside(client):
    """The blank page that ends a stopped job printed (so the label before it was cut and is
    out), then the printer stopped answering: no label can be inside, so its words don't say
    one may be (the helper names nothing as printing)."""
    h = _started(client, copies=3)
    h.todo([], 0)
    client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={})
    h.todo([0], 1)
    done = h.ended(None, [0, 1], printing=None, close="error")
    assert done["state"] == "cancelled"
    assert done["words"] == "Cancelled after 2 of its 3 labels printed: #57 stays in the print queue."
    assert _held("spool:57") == 1


def test_a_printer_error_part_way_keeps_the_rest_and_the_label_inside_in_the_queue(client):
    h = _started(client, copies=3)
    h.todo([], 0)
    h.todo([0], 1)
    done = h.ended(False, [0], printing=1, stopped="error", words="the printer says: no tape")
    assert done["state"] == "failed"
    assert done["words"] == ("1 of its 3 labels came out before the printer stopped: the printer says: no tape. "
                             "#57 ×2 stays in the print queue. " + label_jobs.INSIDE_WORDS)
    assert _held("spool:57") == 2


# --- the queue's copies answers ---------------------------------------------------------

def test_the_queue_windows_minus_and_plus_step_by_one_never_below_one(client):
    _queue("spool:57", 3)
    body = _step(client, "spool:57", -1).get_json()
    assert (body["copies"], body["at_least"], body["at_most"]) == (2, False, False)
    body = _step(client, "spool:57", -9).get_json()
    assert (body["copies"], body["at_least"]) == (1, True)
    body = _step(client, "spool:57", -1).get_json()
    assert (body["copies"], body["at_least"]) == (1, True), "❌ takes a label off, never −"
    assert body["printing"] == 0 and body["printing_way"] == "" and body["printing_follows"] is False


def test_the_copies_answers_say_what_its_print_job_will_still_print(client):
    h = _started(client, copies=3)
    body = _step(client, "spool:57", -1).get_json()
    assert (body["printing"], body["printing_way"], body["printing_follows"]) == (2, "commands", True)
    r = client.post("/api/state/queue/copies", json={"key": "spool:57", "copies": 3})
    assert r.status_code == 409 and r.get_json()["error"] == "stale_page", \
        "an older page's count may be from before copies left the queue"
    printer2 = h.printer
    _queue("spool:58", 3)
    _make(client, printer2, "spool:58")
    body = _step(client, "spool:58", -1).get_json()
    assert (body["printing"], body["printing_way"]) == (2, ""), "a waiting job prints what the queue holds"
    assert client.post("/api/state/queue/copies", json={"key": "spool:58", "copies": 3}).status_code == 200


def test_a_word_that_comes_after_a_person_answered_still_counts_what_came_out(client, clock, logs):
    """A person said "It didn't print" on a job FCC was unsure of, and then its helper's word
    says the label did come out: it leaves the print queue, once, said in the Activity Log
    (the queue's count never changes unsaid), and the helper hears no more is wanted of that
    job."""
    h = _started(client, copies=3)
    h.todo([], 0)
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    assert _job(client, h.job["id"])["state"] == "unsure"
    assert client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={}).status_code == 200
    r = h.word([0], 1)
    assert r.status_code == 409 and r.get_json()["error"] == "not_taken"
    assert _held("spool:57") == 2, "the first copy came out after all"
    late = [m for m in logs if "after all" in m]
    assert late == ["🖨️ Label printer “Computer room” printed #57 after all (its helper's word came after you "
                    "answered for the job), so it left the print queue."], late
    assert h.word([0], 1).status_code == 409
    assert _held("spool:57") == 2, "and leaves the queue once"
    assert len([m for m in logs if "after all" in m]) == 1, "and is said once"


def test_a_cancel_its_helper_never_answers_is_asked_about_in_words_for_its_way(client, clock, logs):
    h = _started(client, copies=3)
    h.todo([], 0)
    r = client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={"take_off": True})
    assert r.status_code == 200 and _held("spool:57") == 2
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    seen = _job(client, h.job["id"])
    assert seen["state"] == "unsure"
    # It names what It printed would take (the check of the review of Group 70b.7): the one
    # printing and the one handed next.
    assert seen["words"] == ("You cancelled it while it printed, and its helper hasn't said within 10 minutes how "
                             "far it got, so FCC can't tell whether its first 2 labels came out: say whether "
                             "they did.")
    assert any("while label printer “Computer room” printed them, and its helper hasn't said" in m for m in logs)
    assert _held("spool:57") == 2, "the copies under way stay: they may have printed"
    printer = h.printer
    _queue("spool:58", 2)
    _make(client, printer, "spool:58")
    driver = _take(client, printer, commands=False, helper=2)
    r = client.post(f"/api/label_jobs/{driver['job']['id']}/cancel", json={})
    assert r.get_json()["job"]["words"] == label_jobs.CANCEL_DRIVER_WORDS, "a new helper hears it within 10 s"
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    assert _job(client, driver["job"]["id"])["words"] == (
        "You cancelled it while Windows printed it, and its helper hasn't said within 10 minutes whether it "
        "cancelled it there: check Windows' print queue, then say whether its labels printed.")


# --- the review of 70b.7 ------------------------------------------------------------------

def test_after_the_first_word_two_copies_are_under_way_and_the_page_hears_both(client):
    """The review of 70b.7 (contract-1, page-1): once FCC answers the first word, its helper
    writes the next label as soon as the printer is ready, so the one printed and not yet cut
    and the one written after it both print whatever a stop does. done_copies says so
    (`finishing`), and in_flight names the newest with its place among the copies that print."""
    h = _started(client, copies=3)
    seen = _job(client, h.job["id"])
    assert seen["done_copies"][0]["finishing"] == 1 and seen["in_flight"]["nth"] == 1
    h.todo([], 0)
    seen = _job(client, h.job["id"])
    d = seen["done_copies"][0]
    assert (d["printed"], d["stays"], d["finishing"]) == (0, 3, 2), d
    assert (seen["in_flight"]["copy"], seen["in_flight"]["nth"]) == (2, 2)
    h.todo([0], 1)
    seen = _job(client, h.job["id"])
    d = seen["done_copies"][0]
    assert (d["printed"], d["stays"], d["finishing"]) == (1, 2, 2), d
    assert (seen["in_flight"]["copy"], seen["in_flight"]["nth"], seen["can_cancel"]) == (3, 3, False)


def test_a_copy_left_out_isnt_counted_before_the_copy_printing(client):
    """A job of #57 x2 then #58: #57's second copy lowered away while its first prints, so
    #58 is the second label that prints, never the third."""
    printer = _printer(client)
    _queue("spool:57", 2)
    _queue("spool:58")
    _make(client, printer, "spool:57", "spool:58")
    h = Helper(client, printer, _take(client, printer))
    _step(client, "spool:57", -1)
    assert h.todo([], 0) == [2]
    seen = _job(client, h.job["id"])
    assert (seen["in_flight"]["key"], seen["in_flight"]["nth"]) == ("spool:58", 2)


def test_an_unsure_job_whose_helper_sent_two_labels_names_both_and_it_printed_takes_both(client):
    """The review of 70b.7 (server-2, contract-2): the printer printed the first label, its
    helper wrote the second whole, then the printer went silent. Both may have come out: the
    words name both and It printed takes both off, never leaving the second to print again."""
    h = _started(client, copies=3)
    h.todo([], 0)
    unsure = h.ended(None, [], printing=0, sent=[0, 1],
                     words="the printer took label 2 of 3 and didn't say it printed it (the 1 before it printed)")
    assert unsure["state"] == "unsure"
    assert unsure["words"] == ("FCC can't tell whether its first 2 labels came out (the printer took label 2 of 3 "
                               "and didn't say it printed it (the 1 before it printed)). The others weren't sent "
                               "and stay in the print queue.")
    r = client.post(f"/api/label_jobs/{h.job['id']}/printed")
    assert r.status_code == 200, r.get_json()
    done = r.get_json()["job"]
    assert done["words"] == ("You said its first 2 labels printed: #57 ×2 left the print queue. The rest "
                             "weren't sent and stay in the print queue: #57.")
    assert _held("spool:57") == 1, "the third copy, never sent, stays"


def test_an_unsure_job_whose_helper_sent_one_label_names_only_that_one(client):
    """The printer stopped (an error) right after the first label printed, before its helper
    wrote the second: only the first may have come out."""
    h = _started(client, copies=3)
    h.todo([], 0)
    unsure = h.ended(None, [], printing=0, sent=[0], words="it stopped after printing 1 of 3 labels")
    assert unsure["words"] == ("FCC can't tell whether its first label came out (it stopped after printing 1 of 3 "
                               "labels). The others weren't sent and stay in the print queue.")
    client.post(f"/api/label_jobs/{h.job['id']}/printed")
    assert _held("spool:57") == 2


def test_a_job_whose_helper_went_silent_counts_the_label_it_was_handed_as_unconfirmed(client, clock):
    """No report at all (its helper went silent after FCC answered a word): FCC can't tell
    whether the label it handed it was written, so It printed takes off both the one printing
    and the one handed, and the words say so."""
    h = _started(client, copies=3)
    h.todo([], 0)
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    assert _job(client, h.job["id"])["state"] == "unsure"
    done = client.post(f"/api/label_jobs/{h.job['id']}/printed").get_json()["job"]
    assert done["words"] == ("You said its first 2 labels printed: #57 ×2 left the print queue. The rest "
                             "weren't sent and stay in the print queue: #57.")
    assert _held("spool:57") == 1


def test_a_final_report_the_disk_refuses_is_refused_and_taken_when_sent_again(client, monkeypatch, logs):
    """The review of 70b.7 (server-1): the job file the disk refuses as the last copy leaves
    the queue never ends the job with that printed copy still queued. The report is refused
    (503), so its helper sends it again, and then it counts."""
    h = _started(client, copies=3)
    h.todo([], 0)
    h.todo([0], 1)
    h.todo([0, 1], 2)
    assert _held("spool:57") == 1
    real = label_jobs._save
    monkeypatch.setattr(label_jobs, "_save", lambda *a, **k: False)
    r = h.report(True, [0, 1, 2])
    assert r.status_code == 503 and r.get_json()["error"] == "store_busy", r.get_json()
    assert _job(client, h.job["id"])["state"] == "taken", "not ended with a copy still queued"
    assert _held("spool:57") == 1
    monkeypatch.setattr(label_jobs, "_save", real)
    done = h.ended(True, [0, 1, 2])
    assert done["state"] == "printed" and done["words"] == ""
    assert _held("spool:57") == 0
    assert not any("raised while it printed" in m for m in logs), logs


def test_it_printed_the_disk_refuses_changes_nothing_and_counts_when_pressed_again(client, monkeypatch):
    h = _started(client, copies=3)
    h.todo([], 0)
    h.ended(None, [], printing=0, sent=[0], words="it stopped after printing 1 of 3 labels")
    real = label_jobs._save
    monkeypatch.setattr(label_jobs, "_save", lambda *a, **k: False)
    r = client.post(f"/api/label_jobs/{h.job['id']}/printed")
    assert r.status_code == 503 and r.get_json()["msg"] == label_jobs.UNSAVED_WORDS
    assert _job(client, h.job["id"])["state"] == "unsure" and _held("spool:57") == 3
    monkeypatch.setattr(label_jobs, "_save", real)
    r = client.post(f"/api/label_jobs/{h.job['id']}/printed")
    assert r.status_code == 200 and _held("spool:57") == 2


def test_a_cancel_the_printer_cut_short_says_its_words_and_that_a_label_may_be_inside(client):
    """The review of 70b.7 (server-3, helper-2): a person cancelled, then the printer stopped
    before the blank closing page (its cover opened). The first label printed and isn't out:
    FCC says so, in the printer's own words, and never "before any printed" beside it."""
    h = _started(client, copies=3)
    client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={})
    assert h.word([], 0).get_json()["cancel"] is True
    done = h.ended(None, [], printing=0, stopped="cancel", close="error", sent=[0],
                   words="The printer's cover is open. It stopped after printing 1 of 3 labels.")
    assert done["state"] == "cancelled"
    assert done["words"] == ("Cancelled before any of its 3 labels came out: #57 ×3 stays in the print queue. "
                             "The printer's cover is open. It stopped after printing 1 of 3 labels. "
                             + label_jobs.INSIDE_WORDS)
    assert _held("spool:57") == 3


def test_a_cancel_whose_helper_lost_the_printer_before_the_closing_page_says_a_label_may_be_inside(client):
    """No close at all (its helper lost the printer's device before it sent the blank page),
    and a label printed and not out: it may be inside."""
    h = _started(client, copies=3)
    h.todo([], 0)
    client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={})
    h.todo([0], 1)
    done = h.ended(None, [0], printing=1, stopped="cancel",
                   words="the helper couldn't finish sending it (the printer's device went away)")
    assert done["words"] == ("Cancelled after 1 of its 3 labels came out: #57 ×2 stays in the print queue. The "
                             "helper couldn't finish sending it (the printer's device went away). "
                             + label_jobs.INSIDE_WORDS)


def test_a_cancel_whose_closing_page_ran_out_of_tape_says_so(client):
    h = _started(client, copies=3)
    h.todo([], 0)
    client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={})
    h.todo([0], 1)
    done = h.ended(None, [0], printing=1, stopped="cancel", close="error",
                   words="There is no tape in the printer. You cancelled it in FCC after 2 of 3 labels printed")
    assert done["words"].startswith("Cancelled after 1 of its 3 labels came out: #57 ×2 stays in the print queue. "
                                    "There is no tape in the printer.")
    assert done["words"].endswith(label_jobs.INSIDE_WORDS)


def test_a_clean_cancel_says_nothing_of_the_helpers_own_words(client):
    h = _started(client, copies=3)
    h.todo([], 0)
    client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={})
    h.todo([0], 1)
    done = h.ended(None, [0, 1], printing=None, stopped="cancel", close="ok",
                   words="you cancelled it in FCC after 2 of 3 labels printed, so the helper sent no more")
    assert done["words"] == "Cancelled after 2 of its 3 labels printed: #57 stays in the print queue."


def test_a_count_lowered_to_the_copies_under_way_reads_lowered_never_removed(client, logs):
    """The review of 70b.7 (server-5): lowered to the copies already under way, the queue
    held none once the printed copy left it, and the reason read as taken off."""
    h = _started(client, copies=3)
    assert h.todo([], 0) == [1, 2]
    _step(client, "spool:57", -2)
    assert h.todo([0], 1) == []
    done = h.ended(True, [0, 1])
    assert done["words"] == ("Printed 2 of its 3 labels: #57's other copy was left out (you lowered its count "
                             "while it printed).")
    assert done["done_copies"][0]["why"] == "lowered"
    assert not any("taken off the print queue while it printed" in m for m in logs), logs


def test_a_waiting_job_waits_while_fcc_cant_read_its_print_queue(client, monkeypatch, logs):
    """The review of 70b.7 (server-4): the print queue reads as empty while FCC can't read
    its file, and a take cancelled every waiting job as having none of its labels left."""
    printer = _printer(client)
    _queue("spool:57", 2)
    job = _make(client, printer, "spool:57")
    monkeypatch.setattr(state, "GLOBAL_QUEUE", [])
    monkeypatch.setattr(print_queue_store, "_UNREADABLE", "it isn't JSON")
    a = _take(client, printer)
    assert a["job"] is None
    assert _job(client, job["id"])["state"] == "waiting"
    assert _take(client, printer)["job"] is None
    said = [m for m in logs if "can't read its print queue file" in m]
    assert said == [label_jobs.QUEUE_UNREAD_TAKE_WORDS], "said once"


def test_print_again_while_fcc_cant_read_its_print_queue_says_so(client, monkeypatch, clock):
    h = _started(client, copies=2)
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    assert _job(client, h.job["id"])["state"] == "unsure"
    monkeypatch.setattr(state, "GLOBAL_QUEUE", [])
    monkeypatch.setattr(print_queue_store, "_UNREADABLE", "it isn't JSON")
    r = client.post(f"/api/label_jobs/{h.job['id']}/again")
    assert r.status_code == 503 and r.get_json()["error"] == "queue_unread"
    assert r.get_json()["msg"] == label_jobs.QUEUE_UNREAD_AGAIN_WORDS
    assert _job(client, h.job["id"])["state"] == "unsure"


def test_the_copies_answers_say_an_unsure_job_prints_nothing_by_itself(client):
    """The review of 70b.7 (contract-7, page-7): the copies answers carry the job's state and
    its helper's version, and a job FCC is unsure of prints nothing until a person answers."""
    h = _started(client, copies=3)
    h.todo([], 0)
    h.ended(None, [], printing=0, sent=[0], words="it stopped after printing 1 of 3 labels")
    body = _step(client, "spool:57", -1).get_json()
    assert (body["printing"], body["printing_state"], body["printing_helper"]) == (0, "unsure", 2)


def test_the_copies_answers_name_a_new_helper_while_fcc_draws_its_job(client):
    printer = _printer(client)
    _queue("spool:57", 3)
    _make(client, printer, "spool:57")
    with label_jobs._LOCK:
        label_jobs.take_next(label_jobs._printer(printer["id"]), {"commands": True, "helper": 2})
    body = _step(client, "spool:57", -1).get_json()
    assert (body["printing_way"], body["printing_follows"], body["printing_helper"]) == ("commands", False, 2)
    body = _step(client, "spool:58", 1)
    assert body.status_code == 404


def test_send_words_follow_how_the_job_holding_a_label_clears_it():
    import labels_csv
    whole = labels_csv._in_job_words("spool", [("spool", "57")], {("spool", "57"): "whole"})
    assert whole == ("Spool #57's label is with a label printer now, so it wasn't written: it leaves the print "
                     "queue once that print job says it printed.")
    ask = labels_csv._in_job_words("spool", [("spool", "57"), ("spool", "58")],
                                   {("spool", "57"): "ask", ("spool", "58"): "ask"})
    # A job FCC is unsure of may be with no printer, and the words say what to answer (the check
    # of the review of 70b.7: "until you say in the print queue window").
    assert ask == ("The labels of spools #57 and #58 are in a print job FCC is unsure of, so they weren't "
                   "written: they stay in the print queue until you say whether they printed, at the top of "
                   "the print queue window.")
    one = labels_csv._in_job_words("spool", [("spool", "57")], {("spool", "57"): "ask"})
    assert one == ("Spool #57's label is in a print job FCC is unsure of, so it wasn't written: it stays in the "
                   "print queue until you say whether it printed, at the top of the print queue window.")
    mixed = labels_csv._in_job_words("spool", [("spool", "57"), ("spool", "58")],
                                     {("spool", "57"): "copy", ("spool", "58"): "whole"})
    assert mixed.startswith("Spool #57's label is with a label printer now, so it wasn't written: each copy leaves")
    assert mixed.endswith("Spool #58's label is with a label printer now, so it wasn't written: it leaves the print "
                          "queue once that print job says it printed.")


# --- the check of the review's fixes (2026-12-18) ---------------------------------------------

def _refuse_saves_while(monkeypatch, step):
    """Run `step` with every save of FCC's job and queue files refused, as a disk Carbonite or
    a backup holds."""
    real = label_jobs._save
    monkeypatch.setattr(label_jobs, "_save", lambda *a, **k: False)
    try:
        return step()
    finally:
        monkeypatch.setattr(label_jobs, "_save", real)


def test_a_swept_job_names_the_labels_it_printed_would_take(client, clock):
    """S1: its helper went silent with copy 2 printing and copy 3 handed to it. The words name
    both, as It printed takes both off (they said only that FCC couldn't tell how it went)."""
    h = _started(client, copies=4)
    h.todo([], 0)
    h.todo([0], 1)                      # copy 1 out, copy 2 printing, copy 3 handed
    assert _held("spool:57") == 3
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    seen = _job(client, h.job["id"])
    assert seen["state"] == "unsure"
    assert seen["words"] == ("1 of its 4 labels printed; its helper hasn't said within 10 minutes how the rest "
                             "went, so FCC can't tell whether the next 2 came out.")
    done = client.post(f"/api/label_jobs/{h.job['id']}/printed").get_json()["job"]
    assert done["words"] == ("You said the next 2 printed: #57 ×2 left the print queue. The rest weren't sent and "
                             "stay in the print queue: #57.")
    assert _held("spool:57") == 1


def test_it_didnt_print_takes_off_a_copy_that_printed_whose_clear_the_disk_refused(client, clock, monkeypatch):
    """S2: copy 1 came out, but the disk refused the save that takes it off the queue, then its
    helper went silent. It didn't print keeps the two FCC couldn't confirm and takes copy 1
    off, as its words say: it stayed, and the next print printed it again."""
    h = _started(client, copies=3)
    h.todo([], 0)
    _refuse_saves_while(monkeypatch, lambda: h.todo([0], 1))
    assert _held("spool:57") == 3, "copy 1 is out, but its clear wasn't saved"
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    assert _job(client, h.job["id"])["state"] == "unsure"
    done = client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={}).get_json()["job"]
    assert done["state"] == "cancelled"
    assert done["words"] == ("Cancelled after 1 of its 3 labels printed. You said the next 2 didn't print: #57 ×2 "
                             "stays in the print queue.")
    assert _held("spool:57") == 2


def test_print_again_never_prints_a_copy_that_printed_whose_clear_the_disk_refused(client, clock, monkeypatch):
    """S2: the same, answered with Print again: copy 1 printed, so only the other two print."""
    h = _started(client, copies=3)
    h.todo([], 0)
    _refuse_saves_while(monkeypatch, lambda: h.todo([0], 1))
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    r = client.post(f"/api/label_jobs/{h.job['id']}/again")
    assert r.status_code == 200, r.get_json()
    assert _held("spool:57") == 2
    again = _take(client, h.printer)
    assert len(again["labels"]) == 2, "copy 1 printed: it doesn't print again"


def test_a_report_whose_save_the_disk_refused_changes_nothing_until_it_comes_again(client, monkeypatch):
    """S2: a 503 changes nothing, so the job still reads copy 3 as printing (it read as
    printed while the queue still held it), and the report sent again ends it."""
    h = _started(client, copies=3)
    h.todo([], 0)
    h.todo([0], 1)
    h.todo([0, 1], 2)
    r = _refuse_saves_while(monkeypatch, lambda: h.report(True, [0, 1, 2], sent=[0, 1, 2]))
    assert r.status_code == 503 and r.get_json()["error"] == "store_busy"
    seen = _job(client, h.job["id"])
    assert seen["state"] == "taken"
    assert seen["done_copies"][0]["printed"] == 2
    assert seen["in_flight"]["copy"] == 3
    assert _held("spool:57") == 1
    done = h.ended(True, [0, 1, 2], sent=[0, 1, 2])
    assert done["state"] == "printed"
    assert _held("spool:57") == 0


def test_it_didnt_print_after_a_stop_that_took_labels_off_keeps_both_labels_under_way(client, clock, logs):
    """S3: Stop: take them off took copy 3 off; the printer then went silent. It didn't print
    keeps copies 1 and 2, the ones the stop let finish (the one handed next left the queue
    unsaid), and the words count the copy taken off as one of three."""
    h = _started(client, copies=3)
    h.todo([], 0)                       # copy 1 printing, copy 2 handed
    r = client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={"take_off": True})
    assert r.status_code == 200, r.get_json()
    assert _held("spool:57") == 2
    assert logs[-1].endswith("it stops once the printer has printed the 2 labels it already has (#57 ×2). You "
                             "took 1 copy of #57 off the print queue.")
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    seen = _job(client, h.job["id"])
    assert seen["words"] == ("You cancelled it while it printed, and its helper hasn't said within 10 minutes how "
                             "far it got, so FCC can't tell whether its first 2 labels came out: say whether they "
                             "did.")
    done = client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={}).get_json()["job"]
    assert done["state"] == "cancelled"
    assert done["words"] == ("Cancelled. You said its first 2 labels didn't print: #57 ×2 stays in the print "
                             "queue; you took 1 copy of #57 off the print queue.")
    assert _held("spool:57") == 2
    assert logs[-1] == ("🖨️ Print job for label printer “Computer room” (3 labels: #57 ×3): Cancelled. You said its first 2 "
                        "labels didn't print: #57 ×2 stays in the print queue; you took 1 copy of #57 off the "
                        "print queue.")


def test_it_printed_after_a_stop_that_took_labels_off_takes_the_two_under_way(client, clock):
    h = _started(client, copies=3)
    h.todo([], 0)
    client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={"take_off": True})
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    done = client.post(f"/api/label_jobs/{h.job['id']}/printed").get_json()["job"]
    assert done["state"] == "printed"
    assert done["words"] == "You said its first 2 labels printed: #57 ×2 left the print queue."
    assert _held("spool:57") == 0


def test_it_didnt_print_names_the_labels_its_question_named(client):
    """W3: FCC asked about the next 2; It didn't print said "the next one"."""
    h = _started(client, copies=4)
    h.todo([], 0)
    h.todo([0], 1)
    unsure = h.ended(None, [0], printing=1, sent=[0, 1, 2], words="the printer stopped answering")
    assert unsure["words"] == ("1 of its 4 labels printed; FCC can't tell whether the next 2 came out (the "
                               "printer stopped answering). The others weren't sent and stay in the print queue.")
    done = client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={}).get_json()["job"]
    assert done["words"] == ("Cancelled after 1 of its 4 labels printed. You said the next 2 didn't print: #57 ×3 "
                             "stays in the print queue.")
    assert _held("spool:57") == 3


def test_a_report_that_sent_nothing_ends_failed_and_asks_nothing(client, logs):
    """S6: the helper sent the printer nothing, so nothing can have printed: the job fails,
    its labels stay, and nobody is asked whether it printed (It printed would have taken a
    label off that never went out)."""
    h = _started(client, copies=3)
    done = h.ended(None, [], None, sent=[],
                   words="the helper couldn't finish sending it (the printer's device went away)")
    assert done["state"] == "failed"
    assert done["words"] == ("The helper couldn't finish sending it (the printer's device went away). #57 ×3 "
                             "stays in the print queue.")
    assert _held("spool:57") == 3
    assert logs[-1].startswith("⚠️ Label printer “Computer room” couldn't print 3 labels (#57 ×3): ")


def test_a_stop_finishes_a_places_copy_under_way_with_its_slots_labels(client, logs):
    """S4: a place's copy is its label and its slots' labels. A Stop while its first copy
    prints lets that copy finish (it was cut short after its label, and the words said none
    printed) and stops before the second."""
    h = _started(client, key="location:DRYBOX-1", copies=2)
    assert h.todo([], 0) == [1, 2, 3, 4, 5]
    seen = _job(client, h.job["id"])
    assert seen["can_cancel"] is True
    assert [(d["finishing"], d["stays"]) for d in seen["done_copies"]] == [(1, 2)]
    r = client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={})
    assert r.status_code == 200, r.get_json()
    assert logs[-1] == ("🖨️ You cancelled the print job for label printer “Computer room” (2 labels: DRYBOX-1 ×2) while it "
                        "printed: it stops once the printer has printed the label it already has (1 copy of "
                        "DRYBOX-1). The labels it doesn't print stay in the print queue.")
    r = h.word([0], 1)                  # its first slot's label prints: the second still comes
    assert (r.get_json()["todo"], r.get_json()["cancel"]) == ([2], False)
    r = h.word([0, 1], 2)               # the copy's last picture is printing: now it stops
    assert (r.get_json()["todo"], r.get_json()["cancel"]) == ([], True)
    done = h.ended(True, [0, 1, 2], sent=[0, 1, 2])
    assert done["state"] == "cancelled"
    assert done["words"] == "Cancelled after 1 of its 2 labels printed: DRYBOX-1 stays in the print queue."
    assert _held("location:DRYBOX-1") == 1
