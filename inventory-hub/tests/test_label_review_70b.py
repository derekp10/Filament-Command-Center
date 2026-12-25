"""The review of Group 70b (2026-12-18): the server's and the drawing's fixes.

- A spool or swatch queued with its id as text ("57": the spool window's Edit passes its id
  as the window's text) is kept as Spoolman's number, and a job made with one still finds
  its record: the helper's drawing looked "57" up among numbers, called it gone, and took
  the label off the queue unprinted.
- A job that printed takes off the queue only the copies it printed: a copy added while
  its job held the label (a card's 🖨️ pressed again) was thrown away with the label.
- 📄 Send leaves out, and names, a label a helper is printing now (or one FCC is unsure of),
  and holds the labels it writes, so a helper's take meanwhile leaves them out: P-touch
  printed a label the helper printed too.
- A store file the disk refuses as FCC starts (a backup holding it) is read again at its
  next use, never read as an empty list, never written over meanwhile, and no helper is
  told its token is unknown.
- A spool list FCC couldn't read is said in words with no Spoolman address, the same words
  at every ask, so a waiting job's warning is said once.
- A helper's report of a try that a person printed again meanwhile counts, so it isn't
  printed twice.
- An unexpected error drawing a job is said in words, and in hub.log, never Flask's HTML.
- Print's words count copies; no_printer's words say what each door can do.
- A nameless filament's label prints no colour, never "None"; the copy look says when its
  words fit only under P-touch's smallest size; an accented brand keeps its accents.

On the real routes over test_label_jobs_70b's fixtures (a fresh queue, made-up records,
each test's own label printers and jobs): offline.
"""
from __future__ import annotations

import glob
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import config_loader  # noqa: E402
import label_jobs  # noqa: E402
import label_render  # noqa: E402
import label_sources  # noqa: E402
import labels_csv  # noqa: E402
import print_queue_store  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402

from test_label_jobs_70b import (  # noqa: E402,F401  (the fixtures, by name)
    client, queue, records, logs, clock, _add, _queue, _queued, _make, _auth, _next, _report, _restart,
    _spool_record)

needs_drawing = pytest.mark.skipif(not label_render.available()[0], reason="Pillow / freetype-py not installed")


# --- a text id ---------------------------------------------------------------------

def test_a_spool_id_queued_as_text_is_kept_as_its_number():
    print_queue_store.add([{"id": "57", "type": "spool", "display": "#57"},
                           {"id": " 12 ", "type": "filament", "display": "filament #12"},
                           {"id": "SHELF-1", "type": "location", "display": "SHELF-1"}])
    assert [i["id"] for i in state.GLOBAL_QUEUE] == [57, 12, "SHELF-1"]
    added, already, _refused = print_queue_store.add([{"id": 57, "type": "spool"}])
    assert added == [] and already == ["spool:57"], "57 and \"57\" are one label"


@needs_drawing
def test_a_spool_queued_as_text_prints_and_stays_queued_until_it_did(client):
    p = _add(client, "Room")
    print_queue_store.add([{"id": "57", "type": "spool", "display": "#57"}])
    assert _make(client, p, "spool:57").status_code == 200
    job = _next(client, p)
    assert job is not None and [i["id"] for i in job["labels"]] == [57]
    assert _queued() == ["spool:57"], "the label is the job's, never taken off as gone"


@needs_drawing
def test_a_job_made_with_a_text_id_before_the_fix_still_finds_its_record():
    drawn, gone = label_sources.draw([{"id": "57", "type": "spool", "display": "#57"},
                                      {"id": "12", "type": "filament", "display": "filament #12"}], "r")
    assert gone == [] and len(drawn) == 2


# --- copies added while a job holds the label --------------------------------------

@needs_drawing
def test_a_copy_added_while_its_job_prints_stays_in_the_queue_after_it(client, logs):
    p = _add(client, "Room")
    _queue(("spool", 57))
    _make(client, p, "spool:57")
    job = _next(client, p)
    r = client.post("/api/state/queue/copies", json={"key": "spool:57", "add": 1})
    assert r.status_code == 200
    assert r.get_json()["copies"] == 2 and r.get_json()["printing"] == 1, \
        "the answer says the job prints one, so the page can say the other waits"
    assert _report(client, p, job).status_code == 200
    assert state.GLOBAL_QUEUE == [{"id": 57, "type": "spool", "display": "spool 57"}], \
        "the copy added while it printed waits in the queue"
    assert any("#57 (1 more copy) stays in the print queue" in line[0] for line in logs)


@needs_drawing
def test_a_job_that_printed_at_least_what_the_queue_holds_now_takes_the_label_off(client):
    p = _add(client, "Room")
    _queue(("spool", 57))
    print_queue_store.set_copies("spool:57", 3)
    _make(client, p, "spool:57")
    job = _next(client, p)
    print_queue_store.set_copies("spool:57", 1)
    _report(client, p, job)
    assert _queued() == []


@needs_drawing
def test_it_printed_takes_off_only_what_the_job_printed(client, clock):
    p = _add(client, "Room")
    _queue(("spool", 57))
    _make(client, p, "spool:57")
    job = _next(client, p)
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    assert client.get("/api/label_jobs").status_code == 200        # the sweep: unsure
    print_queue_store.add_copies("spool:57", 2)
    r = client.post(f"/api/label_jobs/{job['id']}/printed")
    assert r.status_code == 200, r.get_json()
    assert state.GLOBAL_QUEUE == [{"id": 57, "type": "spool", "display": "spool 57", "copies": 2}]


def test_take_printed_answers_what_left_and_what_stays():
    _queue(("spool", 57), ("spool", 58), ("location", "SHELF-1"))
    print_queue_store.set_copies("spool:58", 4)
    gone, left = print_queue_store.take_printed([{"id": 57, "type": "spool"}, {"id": "58", "type": "spool"},
                                                 {"id": 99, "type": "spool"}])
    assert gone == ["spool:57"] and left == {"spool:58": 3}
    assert _queued() == ["spool:58", "location:SHELF-1"]


# --- 📄 Send and a label a helper is printing --------------------------------------

@pytest.fixture
def csv_out(monkeypatch, tmp_path):
    out = tmp_path / "csv"
    out.mkdir()
    monkeypatch.setattr(config_loader, "load_config",
                        lambda: {"print_settings": {"csv_path": str(out / "x.csv")}})
    monkeypatch.setattr(spoolman_api, "get_spool_answer", lambda sid: (_spool_record(int(sid)), True))
    return out


def _send(client, *ids):
    return client.post("/api/print_batch_csv", json={"ids": list(ids), "mode": "spool", "clear_old": True,
                                                     "from_queue": True})


def _csv_ids(out):
    path = out / "labels_spool.csv"
    if not path.exists():
        return []
    rows = path.read_text(encoding="utf-8-sig").splitlines()[1:]
    return [r.split(",")[0] for r in rows]


@needs_drawing
def test_send_leaves_out_a_label_a_helper_is_printing_and_says_so(client, csv_out):
    p = _add(client, "Room")
    _queue(("spool", 57), ("spool", 58))
    _make(client, p, "spool:57")
    job = _next(client, p)
    r = _send(client, 57, 58)
    body = r.get_json()
    assert r.status_code == 200 and body["written"] == [58]
    assert body["in_print_job"] == [57]
    assert "#57's label is with a label printer now, so it wasn't written" in body["msg"]
    assert _csv_ids(csv_out) == ["58"], "P-touch gets only the label nobody is printing"
    assert _queued() == ["spool:57"], "it stays queued until its job says it printed"
    _report(client, p, job)
    assert _queued() == []


def test_send_with_every_label_in_a_print_job_writes_nothing_and_says_why(client, csv_out, clock):
    p = _add(client, "Room")
    _queue(("spool", 57))
    _make(client, p, "spool:57")
    label_jobs.take_next(label_jobs.printer_for_token(p["token"]))
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1                    # unsure: it may have printed
    body = _send(client, 57).get_json()
    assert body["written"] == [] and body["in_print_job"] == [57] and body["msg"]
    assert _csv_ids(csv_out) == []


def test_a_take_while_a_send_writes_a_label_leaves_that_label_out(client):
    """The labels a send writes are its own until it ends: a helper taking a job meanwhile
    leaves them out, as it does a label sent before it took the job."""
    p = _add(client, "Room")
    _queue(("spool", 57), ("spool", 58))
    _make(client, p, "spool:57", "spool:58")
    mine, theirs = label_jobs.reserve_for_send(["spool:57"])
    assert mine == ["spool:57"] and theirs == []
    try:
        job = label_jobs.take_next(label_jobs.printer_for_token(p["token"]))
    finally:
        label_jobs.release_send(mine)
    assert [i["id"] for i in job["labels"]] == [58]
    assert label_jobs._SENDING == {}


# --- a store file the disk refuses at the start ------------------------------------

def test_a_printers_file_the_disk_refuses_at_the_start_is_read_again_never_read_as_empty(client, clock, logs):
    a = _add(client, "Room")
    path = label_jobs._PRINTERS_PATH
    os.replace(path, path + ".real")
    os.makedirs(path)                    # opening it is refused (an OSError), as a lock is
    try:
        _restart()
        r = client.get("/api/label_printers")
        assert r.status_code == 503 and r.get_json()["error"] == "store_unread"
        assert "list of label printers" in r.get_json()["msg"]
        r = client.post("/api/label_jobs/next", json={}, headers=_auth(a))
        assert r.status_code == 503, "a helper is never told its token is unknown meanwhile"
        r = client.post("/api/label_printers", json={"name": "Garage"})
        assert r.status_code == 503, "nothing is written over the file meanwhile"
        assert client.get("/api/label_jobs").status_code == 503
    finally:
        os.rmdir(path)
        os.replace(path + ".real", path)
    assert not glob.glob(path + ".unreadable-*"), "the good file is never set aside"
    assert not any("Add a label printer again" in line[0] for line in logs)
    clock["t"] += label_jobs.RETRY_BUSY_S + 1
    listed = client.get("/api/label_printers").get_json()["printers"]
    assert [p["token"] for p in listed] == [a["token"]], "read again once the disk lets go of it"
    assert _next(client, a) is None


def test_a_jobs_file_the_disk_refuses_keeps_its_jobs_for_when_it_is_read(client, clock):
    a = _add(client, "Room")
    _queue(("spool", 57))
    _make(client, a, "spool:57")
    path = label_jobs._JOBS_PATH
    os.replace(path, path + ".real")
    os.makedirs(path)
    try:
        _restart()
        r = _make(client, a, "spool:57")
        assert r.status_code == 503, "no second job is made for a label the unread file holds"
    finally:
        os.rmdir(path)
        os.replace(path + ".real", path)
    clock["t"] += label_jobs.RETRY_BUSY_S + 1
    jobs = client.get("/api/label_jobs").get_json()["jobs"]
    assert [j["state"] for j in jobs] == ["waiting"]


# --- a list FCC couldn't read, in words ---------------------------------------------

def test_a_spool_list_fcc_couldnt_read_is_said_in_words_once(client, monkeypatch, logs):
    p = _add(client, "Room")
    _queue(("spool", 57))
    _make(client, p, "spool:57")
    n = {"i": 0}

    def unread(allow_archived=False):
        n["i"] += 1
        return None, (f"Spoolman didn't answer (HTTPConnectionPool(host='192.168.1.29', port=7913): Max retries "
                      f"exceeded with url: /api/v1/spool (Caused by ConnectTimeoutError(<urllib3.connection."
                      f"HTTPConnection object at 0x{1000 + n['i']:x}>, 'Connection to 192.168.1.29 timed out.')))")

    monkeypatch.setattr(spoolman_api, "read_spool_list", unread)
    words = []
    for _ in range(3):
        r = client.post("/api/label_jobs/next", json={}, headers=_auth(p))
        assert r.status_code == 502
        words.append(r.get_json()["msg"])
    assert len(set(words)) == 1, "the same words at every ask"
    assert "192.168" not in words[0] and "0x" not in words[0] and "HTTPConnection" not in words[0]
    assert "FCC couldn't reach Spoolman." in words[0]
    said = [line for line in logs if "couldn't hand the label printer" in line[0]]
    assert len(said) == 1, "a waiting job's warning is said once"


# --- a report of a try printed again since ---------------------------------------------

@needs_drawing
def test_a_report_of_a_try_printed_again_since_counts_and_it_isnt_printed_twice(client, clock, logs):
    p = _add(client, "Room")
    _queue(("spool", 57))
    _make(client, p, "spool:57")
    job = _next(client, p)
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    client.get("/api/label_jobs")                                  # unsure
    assert client.post(f"/api/label_jobs/{job['id']}/again").status_code == 200
    r = _report(client, p, job)                                    # the helper's report of that try
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["job"]["state"] == "printed"
    assert _queued() == []
    assert _next(client, p) is None, "nothing is printed a second time"
    assert any("after you pressed Send the job again" in line[0] for line in logs)


# --- an unexpected error drawing a job -------------------------------------------------

def test_an_unexpected_error_drawing_a_job_is_said_in_words_and_in_hub_log(client, monkeypatch):
    p = _add(client, "Room")
    _queue(("spool", 57))
    _make(client, p, "spool:57")

    def broken(*a, **k):
        raise KeyError("Brand")

    logged = []
    monkeypatch.setattr(label_sources, "draw", broken)
    monkeypatch.setattr(state.logger, "exception", lambda msg, *a, **k: logged.append(msg))
    r = client.post("/api/label_jobs/next", json={}, headers=_auth(p))
    assert r.status_code == 500 and r.is_json, "never Flask's HTML page"
    assert r.get_json()["error"] == "draw_failed" and "hub.log" in r.get_json()["msg"]
    assert logged and "couldn't draw job" in logged[0]
    assert [j["state"] for j in client.get("/api/label_jobs").get_json()["jobs"]] == ["waiting"]


# --- words ------------------------------------------------------------------------------

def test_print_counts_copies_in_its_words(client):
    p = _add(client, "Room")
    _queue(("spool", 57))
    print_queue_store.set_copies("spool:57", 3)
    r = _make(client, p, "spool:57")
    assert r.get_json()["msg"] == "3 labels sent to the Room printer."


def test_no_printer_says_what_each_door_can_do(client):
    p = _add(client, "Room")
    q = _add(client, "Garage")
    _queue(("spool", 57))
    _make(client, p, "spool:57")
    job = label_jobs.take_next(label_jobs.printer_for_token(p["token"]))
    label_jobs.report(label_jobs.printer_for_token(p["token"]), job["id"], job["attempt"], False, "out of tape")
    assert client.delete(f"/api/label_printers/{p['id']}").status_code == 200
    r = _make(client, p, "spool:57")
    assert r.status_code == 404
    assert r.get_json()["msg"] == ("That label printer isn't in FCC's list any more: choose another printer "
                                   "in this window.")
    r = client.post(f"/api/label_jobs/{job['id']}/again")
    assert r.status_code == 404
    assert r.get_json()["msg"] == ("That label printer isn't in FCC's list any more: its labels are still in "
                                   "the print queue: pick another printer at the top of 🛒 Queue and print them "
                                   "from there.")
    assert "This Browser" not in r.get_json()["msg"]
    assert _make(client, q, "spool:57").status_code == 200


# --- drawing ----------------------------------------------------------------------------

def test_a_nameless_filament_prints_no_colour_never_none():
    assert labels_csv.get_color_name({"name": None, "extra": {}}) == ""
    row = labels_csv.filament_label_row({"id": 12, "name": None, "material": "PLA", "extra": {}}, 12)
    assert row["Color"] == ""


@needs_drawing
def test_the_copy_look_says_when_its_words_fit_only_under_the_smallest_size():
    long_id = "LIVING-ROOM-WALL-NORTH-SHELF-3-LEFT-HAND-SIDE-BOX-SEVEN"
    row = {"LocationID": long_id, "Name": long_id, "Cleaned_Name": long_id, "QR_Code": "LOC:SHELF-1"}
    label = label_render.draw("location", row, "copy")
    assert label.cramped, "its words are drawn under P-touch's smallest size: the preview warns"
    short = label_render.draw("location", {"LocationID": "SHELF-1", "Name": "Shelf 1", "Cleaned_Name": "Shelf 1",
                                           "QR_Code": "LOC:SHELF-1"}, "copy")
    assert short.cramped == ""


@needs_drawing
def test_an_accented_brand_keeps_its_accents_on_the_tape(monkeypatch):
    above = []
    real = label_render._Canvas.dot

    def dot(self, x, y):
        if y < 0:
            above.append((x, y))
        real(self, x, y)

    monkeypatch.setattr(label_render._Canvas, "dot", dot)
    row = {"ID": 7, "Brand": "ÉLÉGOO", "Color": "Red", "Type": "PLA", "Hex": "FF0000", "Red": 255, "Green": 0,
           "Blue": 0, "Weight": "", "QR_Code": "ID:7", "filament_id": 3, "filament_vendor_id": 4}
    label = label_render.draw("spool", row, "r")
    assert label.arrangement, label.arrangement
    assert above == [], "no dot of the brand's accents is drawn off the tape's edge"
