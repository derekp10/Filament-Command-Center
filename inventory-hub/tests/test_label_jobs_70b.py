"""Group 70b.3: label printers and their print jobs (label_jobs.py, routes_label_jobs.py).

FCC keeps a list of label printers, each the helper on one PC or device, with a token
FCC made for it (D4; Derek, 2026-12-15: several PCs, each with its own printer and
token). The print queue's 🖨️ Print makes a job of the labels the page showed, every
label size together (Derek's D5, 2026-12-18), for one printer; that printer's helper
takes it, prints it and says how it went. Its labels leave the print queue only once the helper says they printed
(Group 70.1's rule); a failed job's stay. A job taken and never reported becomes
unsure, and FCC never sends it again by itself: a person says it printed, prints it
again, or cancels it. A report names its try, so a late report of an earlier try
changes nothing. A print writes nothing to Spoolman (D3).

Group 70b.2: a helper's job comes with its labels' pictures, drawn when it takes the job
from Spoolman's records (label_sources): a read that fails gives the job back to wait,
and a record that is gone leaves the job and the queue. The page's preview draws the
queued labels the same way.

On the real routes, over a fresh print queue in tmp_path (conftest gives each test its
own label printers and jobs) and made-up records (`records`). No Spoolman, no browser:
offline.
"""
from __future__ import annotations

import glob
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import base64  # noqa: E402
import io  # noqa: E402

import app as app_module  # noqa: E402
import label_jobs  # noqa: E402
import label_render  # noqa: E402
import label_sources  # noqa: E402
import locations_db  # noqa: E402
import print_queue_store  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402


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


def _spool_record(sid, fid=12):
    return {"id": sid, "remaining_weight": 500, "filament": _filament_record(fid)}


def _filament_record(fid):
    return {"id": fid, "name": "Galaxy Black", "material": "PLA", "color_hex": "3d3e3d",
            "vendor": {"id": 4, "name": "Northwind"}, "extra": {}}


@pytest.fixture(autouse=True)
def records(monkeypatch):
    """Made-up records for the labels' words: spools and filaments 1 to 300, and two
    places (a shelf, and a box of two slots). `records["fail"]` names a read that fails;
    `records["gone"]` the spool ids Spoolman no longer has."""
    rec = {"fail": None, "gone": set(), "reads": []}

    def spools(allow_archived=False):
        rec["reads"].append("spools")
        if rec["fail"] == "spools":
            return None, "Spoolman didn't answer"
        return [_spool_record(i) for i in range(1, 301) if i not in rec["gone"]], None

    def filaments():
        rec["reads"].append("filaments")
        if rec["fail"] == "filaments":
            return None, "Spoolman didn't answer"
        return [_filament_record(i) for i in range(1, 301)], None

    def locations():
        rec["reads"].append("locations")
        return [{"LocationID": "SHELF-1", "Name": "Shelf 1", "Type": "Shelf", "Max Spools": ""},
                {"LocationID": "DRYBOX-1", "Name": "Dry Box 1", "Type": "Dryer Box", "Max Spools": "2"}]

    monkeypatch.setattr(spoolman_api, "read_spool_list", spools)
    monkeypatch.setattr(spoolman_api, "read_filament_list", filaments)
    monkeypatch.setattr(locations_db, "load_locations_list", locations)
    monkeypatch.setattr(locations_db, "last_read_failed", lambda: rec["fail"] == "locations")
    return rec


@pytest.fixture
def logs(monkeypatch):
    lines = []
    monkeypatch.setattr(state, "add_log_entry", lambda msg, *a, **k: lines.append((msg,) + tuple(a)))
    return lines


@pytest.fixture
def clock(monkeypatch):
    now = {"t": 1800000000.0}
    monkeypatch.setattr(label_jobs, "_now", lambda: now["t"])
    return now


def _add(client, name):
    r = client.post("/api/label_printers", json={"name": name})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["printer"]


def _queue(*labels):
    """Queue labels given as (type, id)."""
    print_queue_store.add([{"id": i, "type": t, "display": f"{t} {i}"} for t, i in labels])


def _queued():
    return [f"{i['type']}:{i['id']}" for i in state.GLOBAL_QUEUE]


def _make(client, printer, *keys):
    return client.post("/api/label_jobs", json={"printer": printer["id"], "keys": list(keys)})


def _auth(printer):
    return {"Authorization": "Bearer " + printer["token"]}


def _next(client, printer):
    r = client.post("/api/label_jobs/next", json={}, headers=_auth(printer))
    assert r.status_code == 200, r.get_json()
    return r.get_json()["job"]


def _report(client, printer, job, printed=True, words=None, attempt=None):
    body = {"attempt": job["attempt"] if attempt is None else attempt, "printed": printed}
    if words is not None:
        body["words"] = words
    return client.post(f"/api/label_jobs/{job['id']}/report", json=body, headers=_auth(printer))


def _jobs(client):
    r = client.get("/api/label_jobs")
    assert r.status_code == 200
    return {j["id"]: j for j in r.get_json()["jobs"]}


def _restart():
    """FCC starts again: its memory is gone, and it reads its files."""
    label_jobs._PRINTERS = []
    label_jobs._JOBS = []
    label_jobs._SEEN.clear()
    label_jobs.load()


# --- printers -----------------------------------------------------------------

def test_a_printer_is_added_with_a_token_of_its_own_and_kept_across_a_restart(client):
    a = _add(client, "Computer room")
    b = _add(client, "  Living   room ")
    assert b["name"] == "Living room", "a name is kept trimmed, its inner spaces made one"
    assert a["id"] != b["id"] and a["token"] != b["token"]
    assert len(a["token"]) >= 16 and len(b["token"]) >= 16
    listed = client.get("/api/label_printers").get_json()["printers"]
    assert [(p["id"], p["name"], p["token"]) for p in listed] == [
        (a["id"], "Computer room", a["token"]), (b["id"], "Living room", b["token"])]
    _restart()
    again = client.get("/api/label_printers").get_json()["printers"]
    assert [(p["id"], p["token"]) for p in again] == [(a["id"], a["token"]), (b["id"], b["token"])], \
        "the printers and their tokens are kept across a restart"


def test_a_printer_needs_a_name_and_two_printers_never_share_one(client):
    for name in ("", "   ", None, 5, "x" * 41):
        r = client.post("/api/label_printers", json={"name": name})
        assert r.status_code == 400 and r.get_json()["error"] == "bad_name", name
    _add(client, "Computer room")
    r = client.post("/api/label_printers", json={"name": "computer ROOM"})
    assert r.status_code == 409 and r.get_json()["error"] == "name_taken"
    assert "Computer room" in r.get_json()["msg"]
    living = _add(client, "Living room")
    r = client.patch(f"/api/label_printers/{living['id']}", json={"name": "COMPUTER room"})
    assert r.status_code == 409, "a rename onto another printer's name is refused too"
    r = client.patch(f"/api/label_printers/{living['id']}", json={"name": "living ROOM"})
    assert r.status_code == 200 and r.get_json()["printer"]["name"] == "living ROOM", \
        "a printer may change its own name's case"


def test_a_helper_with_no_token_or_one_fcc_doesnt_know_gets_nothing(client):
    printer = _add(client, "Computer room")
    r = client.post("/api/label_jobs/next", json={})
    assert r.status_code == 401 and r.get_json()["error"] == "no_token"
    r = client.post("/api/label_jobs/next", json={}, headers={"Authorization": "Basic " + printer["token"]})
    assert r.status_code == 401, "only a Bearer token counts"
    r = client.post("/api/label_jobs/next", json={}, headers={"Authorization": "Bearer not-a-token-fcc-made"})
    assert r.status_code == 403 and r.get_json()["error"] == "bad_token"
    assert "Copy the token again from FCC's Settings" in r.get_json()["msg"]
    assert client.post("/api/label_jobs/next", json={}, headers=_auth(printer)).status_code == 200

    made = client.post(f"/api/label_printers/{printer['id']}/new_token").get_json()["printer"]
    assert made["token"] != printer["token"]
    assert client.post("/api/label_jobs/next", json={}, headers=_auth(printer)).status_code == 403, \
        "a token made again shuts out the old one"
    assert client.post("/api/label_jobs/next", json={}, headers=_auth(made)).status_code == 200

    assert client.delete(f"/api/label_printers/{printer['id']}").status_code == 200
    assert client.post("/api/label_jobs/next", json={}, headers=_auth(made)).status_code == 403, \
        "a printer taken off the list has no token any more"


def test_seen_at_says_when_a_printers_helper_last_asked(client, clock):
    printer = _add(client, "Computer room")
    assert client.get("/api/label_printers").get_json()["printers"][0]["seen_at"] is None
    _next(client, printer)
    assert client.get("/api/label_printers").get_json()["printers"][0]["seen_at"] == clock["t"]
    assert client.get("/api/label_jobs").get_json()["printers"][0]["seen_at"] == clock["t"]
    assert "token" not in client.get("/api/label_jobs").get_json()["printers"][0], \
        "only Settings' read carries the tokens"


# --- making jobs ----------------------------------------------------------------

def test_a_job_holds_the_queued_labels_the_page_showed_every_label_size_together(client):
    """Derek's D5, 2026-12-18 ("If say theres a bunch of different types in the queue, just
    send them all along"): one job of spool and location labels, so a print through the
    printer's own commands starts with one blank lead-in of tape, not one per size."""
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("filament", 12), ("location", "SHELF-1:SLOT:3"), ("spool", 58))
    r = _make(client, printer, "spool:57", "location:SHELF-1:SLOT:3", "filament:12", "spool:99")
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    kinds = [(j["kind"], [f"{i['type']}:{i['id']}" for i in j["labels"]]) for j in body["jobs"]]
    assert kinds == [("mixed", ["spool:57", "location:SHELF-1:SLOT:3", "filament:12"])], \
        "every label size in one job, in the order the page sent"
    assert body["not_queued"] == ["spool:99"]
    assert "3 labels sent to “Computer room”." in body["msg"]
    assert "1 label wasn't in the print queue any more." in body["msg"]
    assert all(j["state"] == "waiting" and j["attempt"] == 0 for j in body["jobs"])
    assert _queued() == ["spool:57", "filament:12", "location:SHELF-1:SLOT:3", "spool:58"], \
        "making a job takes nothing off the print queue"

    r = _make(client, printer, "spool:57", "spool:58")
    assert r.status_code == 200
    assert [i["id"] for i in r.get_json()["jobs"][0]["labels"]] == [58]
    assert r.get_json()["in_job"] == ["spool:57"], "a label an open job holds is never put in a second"

    r = _make(client, printer, "spool:57")
    assert r.status_code == 409 and r.get_json()["error"] == "nothing_to_print"
    assert r.get_json()["msg"] == "Nothing was sent to print: 1 label is in a print job already."


def test_a_jobs_size_is_its_labels_size_and_a_restart_keeps_it(client, records):
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("filament", 12), ("location", "SHELF-1"), ("location", "DRYBOX-1"), ("spool", 58))
    assert [j["kind"] for j in _make(client, printer, "spool:57", "filament:12").get_json()["jobs"]] == ["spool"]
    assert [j["kind"] for j in _make(client, printer, "location:SHELF-1").get_json()["jobs"]] == ["location"]
    assert [j["kind"] for j in _make(client, printer, "location:DRYBOX-1", "spool:58").get_json()["jobs"]] \
        == ["mixed"]
    _restart()
    assert sorted(j["kind"] for j in _jobs(client).values()) == ["location", "mixed", "spool"]


def test_a_job_holds_its_most_labels_whatever_their_sizes_in_the_order_the_page_sent(client, monkeypatch):
    monkeypatch.setattr(label_jobs, "MAX_LABELS_PER_JOB", 3)
    printer = _add(client, "Computer room")
    _queue(("spool", 1), ("location", "SHELF-1"), ("spool", 2), ("location", "DRYBOX-1"))
    made = _make(client, printer, "spool:1", "location:SHELF-1", "spool:2", "location:DRYBOX-1").get_json()
    assert [(j["kind"], [f"{i['type']}:{i['id']}" for i in j["labels"]]) for j in made["jobs"]] == [
        ("mixed", ["spool:1", "location:SHELF-1", "spool:2"]), ("location", ["location:DRYBOX-1"])]


def test_a_job_for_a_printer_fcc_doesnt_know_or_with_no_labels_is_refused(client):
    printer = _add(client, "Computer room")
    _queue(("spool", 57))
    r = client.post("/api/label_jobs", json={"printer": "lp-gone", "keys": ["spool:57"]})
    assert r.status_code == 404 and r.get_json()["error"] == "no_printer"
    for keys in ([], None, "spool:57"):
        r = client.post("/api/label_jobs", json={"printer": printer["id"], "keys": keys})
        assert r.status_code == 400 and r.get_json()["error"] == "no_labels", keys
    assert label_jobs._JOBS == []


def test_each_helper_gets_only_its_own_printers_jobs_oldest_first(client, clock):
    computer = _add(client, "Computer room")
    living = _add(client, "Living room")
    _queue(("spool", 57), ("spool", 58), ("location", "SHELF-1"))
    _make(client, computer, "spool:57")
    clock["t"] += 1
    _make(client, living, "spool:58")
    clock["t"] += 1
    _make(client, computer, "location:SHELF-1")
    job = _next(client, living)
    assert [i["id"] for i in job["labels"]] == [58] and job["attempt"] == 1 and job["state"] == "taken"
    assert _next(client, living) is None, "the living room's helper never gets the computer room's jobs"
    first = _next(client, computer)
    second = _next(client, computer)
    assert [i["id"] for i in first["labels"]] == [57], "oldest first"
    assert [i["id"] for i in second["labels"]] == ["SHELF-1"]
    assert _next(client, computer) is None


def test_a_label_taken_off_the_queue_meanwhile_is_left_out_when_the_helper_takes_the_job(client, clock):
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("spool", 58), ("location", "SHELF-1"))
    _make(client, printer, "spool:57", "spool:58")
    clock["t"] += 1
    _make(client, printer, "location:SHELF-1")
    print_queue_store.remove(["spool:57"])            # sent to P-touch meanwhile
    job = _next(client, printer)
    assert [i["id"] for i in job["labels"]] == [58], "only what the queue still holds prints"
    print_queue_store.remove(["spool:58", "location:SHELF-1"])
    _report(client, printer, job, printed=False, words="Out of tape")
    clock["t"] += 1
    _queue(("spool", 60))
    _make(client, printer, "spool:60")
    taken = _next(client, printer)
    assert [i["id"] for i in taken["labels"]] == [60], \
        "a job left with no label is cancelled, and the next one is taken"
    states = {j["id"]: j["state"] for j in _jobs(client).values()}
    assert sorted(states.values()) == ["cancelled", "failed", "taken"]


# --- reports ------------------------------------------------------------------

def test_printed_takes_its_labels_off_the_queue_and_failed_keeps_them(client, logs):
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("filament", 12), ("spool", 59))
    _make(client, printer, "spool:57", "filament:12")
    job = _next(client, printer)
    r = _report(client, printer, job, printed=True)
    assert r.status_code == 200, r.get_json()
    assert sorted(r.get_json()["removed"]) == ["filament:12", "spool:57"]
    assert r.get_json()["job"]["state"] == "printed"
    assert _queued() == ["spool:59"]
    assert any("printed 2 labels: #57 and filament #12." in line[0] and line[1] == "SUCCESS" for line in logs)

    _make(client, printer, "spool:59")
    job = _next(client, printer)
    r = _report(client, printer, job, printed=False, words="  Out of\n tape ")
    assert r.status_code == 200
    assert r.get_json()["job"]["state"] == "failed" and r.get_json()["job"]["words"] == "Out of tape."
    assert _queued() == ["spool:59"], "a failed job's labels stay in the print queue"
    assert any("couldn't print 1 label (#59): Out of tape. They are still in the print queue." in line[0]
               and line[1] == "WARNING" for line in logs)
    _make(client, printer, "spool:59")
    job = _next(client, printer)
    r = _report(client, printer, job, printed=False)
    assert r.get_json()["job"]["words"] == "Its helper didn't say why."


def test_a_report_of_an_earlier_try_or_another_printers_job_changes_nothing(client):
    computer = _add(client, "Computer room")
    living = _add(client, "Living room")
    _queue(("spool", 57))
    _make(client, computer, "spool:57")
    job = _next(client, computer)
    r = _report(client, computer, job, attempt=0)
    assert r.status_code == 409 and r.get_json()["error"] == "old_attempt"
    r = _report(client, computer, job, attempt=True)
    assert r.status_code == 409, "a bool is no try number"
    r = _report(client, living, job)
    assert r.status_code == 404 and r.get_json()["error"] == "no_job"
    r = client.post(f"/api/label_jobs/{job['id']}/report", json={"attempt": 1, "printed": "yes"},
                    headers=_auth(computer))
    assert r.status_code == 400 and r.get_json()["error"] == "bad_report"
    assert _queued() == ["spool:57"] and _jobs(client)[job["id"]]["state"] == "taken"
    assert _report(client, computer, job).status_code == 200
    r = _report(client, computer, job)
    assert r.status_code == 409 and r.get_json()["error"] == "not_taken"


def test_a_job_taken_and_not_reported_becomes_unsure_and_is_never_sent_again_by_itself(client, clock, logs):
    printer = _add(client, "Computer room")
    _queue(("spool", 57))
    _make(client, printer, "spool:57")
    job = _next(client, printer)
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S - 1
    assert _jobs(client)[job["id"]]["state"] == "taken"
    clock["t"] += 2
    seen = _jobs(client)[job["id"]]
    assert seen["state"] == "unsure"
    assert "hasn't said within 10 minutes whether it printed" in seen["words"]
    unsure_lines = [line for line in logs if "hasn't said within 10 minutes" in line[0]]
    assert len(unsure_lines) == 1 and unsure_lines[0][1] == "WARNING"
    _jobs(client)
    assert len([line for line in logs if "hasn't said within 10 minutes" in line[0]]) == 1, "said once"
    assert _next(client, printer) is None, "an unsure job is never sent again by itself"
    assert _make(client, printer, "spool:57").status_code == 409, "its labels are still held by it"
    r = _report(client, printer, job, printed=True)
    assert r.status_code == 200 and r.get_json()["job"]["state"] == "printed", \
        "the late report of the same try still counts"
    assert _queued() == []


def test_a_person_settles_a_job_fcc_is_unsure_of(client, clock):
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("spool", 58), ("spool", 59))

    def unsure(key):
        _make(client, printer, key)
        job = _next(client, printer)
        clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
        assert _jobs(client)[job["id"]]["state"] == "unsure"
        return job

    one = unsure("spool:57")
    r = client.post(f"/api/label_jobs/{one['id']}/printed")
    assert r.status_code == 200 and r.get_json()["removed"] == ["spool:57"]
    assert r.get_json()["job"]["state"] == "printed" and r.get_json()["job"]["words"] == "You said it printed."
    assert client.post(f"/api/label_jobs/{one['id']}/printed").status_code == 409

    two = unsure("spool:58")
    r = client.post(f"/api/label_jobs/{two['id']}/again")
    assert r.status_code == 200 and r.get_json()["job"]["state"] == "waiting"
    retry = _next(client, printer)
    assert retry["id"] == two["id"] and retry["attempt"] == 2
    r = _report(client, printer, two, attempt=1)
    assert r.status_code == 409 and r.get_json()["error"] == "old_attempt", \
        "the first try's late report changes nothing once it prints again"
    assert _report(client, printer, retry).status_code == 200

    three = unsure("spool:59")
    r = client.post(f"/api/label_jobs/{three['id']}/cancel")
    assert r.status_code == 200 and r.get_json()["job"]["state"] == "cancelled"
    assert _queued() == ["spool:59"], "a cancelled job's labels stay in the print queue"
    assert _make(client, printer, "spool:59").status_code == 200, "and can go in a new job"


def test_print_again_keeps_only_the_labels_still_queued_and_in_no_other_job(client):
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("spool", 58))
    _make(client, printer, "spool:57", "spool:58")
    job = _next(client, printer)
    _report(client, printer, job, printed=False, words="Cover open")
    print_queue_store.remove(["spool:58"])
    other = _make(client, printer, "spool:57").get_json()["jobs"][0]
    r = client.post(f"/api/label_jobs/{job['id']}/again")
    assert r.status_code == 409 and r.get_json()["error"] == "nothing_left"
    client.post(f"/api/label_jobs/{other['id']}/cancel")
    r = client.post(f"/api/label_jobs/{job['id']}/again")
    assert r.status_code == 200
    assert [i["id"] for i in r.get_json()["job"]["labels"]] == [57]
    assert client.post(f"/api/label_jobs/{job['id']}/again").status_code == 409, "a waiting job is waiting already"
    assert client.post(f"/api/label_jobs/{job['id']}/cancel").status_code == 200
    taken_job = _make(client, printer, "spool:57").get_json()["jobs"][0]
    assert client.post("/api/label_jobs/next", json={"commands": True}, headers=_auth(printer)).status_code == 200
    r = client.post(f"/api/label_jobs/{taken_job['id']}/cancel")
    assert r.status_code == 409 and "older label helper" in r.get_json()["msg"], \
        "a job an older helper prints the printer's own way can't be stopped part-way (Group 70b.7)"
    assert client.post("/api/label_jobs/lj-none/cancel").status_code == 404


def test_taking_a_printer_off_the_list_cancels_its_waiting_jobs_and_a_taken_one_becomes_unsure(client, clock):
    computer = _add(client, "Computer room")
    living = _add(client, "Living room")
    _queue(("spool", 57), ("spool", 58), ("spool", 59))
    _make(client, computer, "spool:57")
    clock["t"] += 1
    _make(client, computer, "spool:58")
    _make(client, living, "spool:59")
    taken = _next(client, computer)
    r = client.delete(f"/api/label_printers/{computer['id']}")
    assert r.status_code == 200 and r.get_json()["cancelled"] == 1 and r.get_json()["unsure"] == 1
    states = sorted((j["printer_name"], j["state"]) for j in _jobs(client).values())
    assert states == [("Computer room", "cancelled"), ("Computer room", "unsure"), ("Living room", "waiting")]
    assert _jobs(client)[taken["id"]]["words"].startswith("Its label printer was taken off FCC's list")
    assert _queued() == ["spool:57", "spool:58", "spool:59"]
    assert client.delete(f"/api/label_printers/{computer['id']}").status_code == 404
    r = client.post(f"/api/label_jobs/{taken['id']}/again")
    assert r.status_code == 404 and r.get_json()["error"] == "no_printer", \
        "a job whose printer is gone can't print again"


def test_renaming_a_printer_carries_its_open_jobs(client):
    printer = _add(client, "Computer room")
    _queue(("spool", 57))
    job = _make(client, printer, "spool:57").get_json()["jobs"][0]
    r = client.patch(f"/api/label_printers/{printer['id']}", json={"name": "Office"})
    assert r.status_code == 200
    assert _jobs(client)[job["id"]]["printer_name"] == "Office"
    assert client.patch("/api/label_printers/lp-none", json={"name": "Shop"}).status_code == 404


# --- the stores ---------------------------------------------------------------

def test_a_printers_file_fcc_cant_read_is_never_read_as_empty_and_written_over(client, logs):
    path = label_jobs._PRINTERS_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write('{"printers": [ {"id": "lp-1", "name": "Shop", "token": "')
    _restart()
    assert client.get("/api/label_printers").get_json()["printers"] == []
    warn = [line for line in logs if "couldn't read its list of label printers" in line[0]]
    assert len(warn) == 1 and warn[0][1] == "WARNING"
    _restart()
    assert len([line for line in logs if "couldn't read its list of label printers" in line[0]]) == 1, \
        "said once"
    with open(path, encoding="utf-8") as f:
        assert f.read().startswith('{"printers": [ {"id": "lp-1"'), "reading it wrote nothing"
    printer = _add(client, "Computer room")
    aside = glob.glob(path + ".unreadable-*")
    assert len(aside) == 1, "the unreadable file is set aside, never written over"
    with open(aside[0], encoding="utf-8") as f:
        assert '"lp-1"' in f.read()
    with open(path, encoding="utf-8") as f:
        assert [p["id"] for p in json.load(f)["printers"]] == [printer["id"]]
    assert any(line[1] == "ERROR" and os.path.basename(aside[0]) in line[0] for line in logs)


def test_a_jobs_file_fcc_cant_read_reads_as_no_jobs_and_is_set_aside_at_the_next_job(client, logs):
    printer = _add(client, "Computer room")
    path = label_jobs._JOBS_PATH
    with open(path, "w", encoding="utf-8") as f:
        f.write("[not json")
    _restart()
    assert _jobs(client) == {}
    assert any("couldn't read its label print jobs" in line[0] for line in logs)
    _queue(("spool", 57))
    assert _make(client, printer, "spool:57").status_code == 200
    assert len(glob.glob(path + ".unreadable-*")) == 1
    with open(path, encoding="utf-8") as f:
        assert len(json.load(f)["jobs"]) == 1


def test_jobs_are_kept_across_a_restart_and_a_bad_entry_is_skipped(client):
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("spool", 58))
    _make(client, printer, "spool:57")
    job = _next(client, printer)
    path = label_jobs._JOBS_PATH
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    data["jobs"].append({"id": "lj-bad", "printer": printer["id"], "state": "lost", "labels": []})
    data["jobs"].append("not a job")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    _restart()
    seen = _jobs(client)
    assert list(seen) == [job["id"]] and seen[job["id"]]["state"] == "taken" and seen[job["id"]]["attempt"] == 1
    assert _report(client, printer, job).status_code == 200, "a report after a restart still counts"


def test_finished_jobs_are_pruned_to_the_newest_and_open_ones_are_kept(client, clock, monkeypatch):
    monkeypatch.setattr(label_jobs, "KEEP_FINISHED", 2)
    printer = _add(client, "Computer room")
    _queue(*[("spool", n) for n in range(1, 6)])
    for n in range(1, 5):
        clock["t"] += 1
        _make(client, printer, f"spool:{n}")
        _report(client, printer, _next(client, printer))
    _make(client, printer, "spool:5")
    with open(label_jobs._JOBS_PATH, encoding="utf-8") as f:
        kept = [(j["state"], j["labels"][0]["id"]) for j in json.load(f)["jobs"]]
    assert sorted(kept) == [("printed", 3), ("printed", 4), ("waiting", 5)]


def test_every_log_line_escapes_a_printers_name_its_labels_and_a_helpers_words(client, logs):
    printer = _add(client, "<b>Shop</b> & co")
    _queue(("location", "A<1>"))
    _make(client, printer, "location:A<1>")
    job = _next(client, printer)
    _report(client, printer, job, printed=False, words="<script>x</script>")
    client.patch(f"/api/label_printers/{printer['id']}", json={"name": "<i>Den</i>"})
    client.post(f"/api/label_printers/{printer['id']}/new_token")
    client.delete(f"/api/label_printers/{printer['id']}")
    assert len(logs) >= 6
    for line in logs:
        text = line[0]
        for raw in ("<b>", "<i>", "<script>", "A<1>"):
            assert raw not in text, text
    joined = " ".join(line[0] for line in logs)
    assert "&lt;b&gt;Shop&lt;/b&gt; &amp; co" in joined and "A&lt;1&gt;" in joined
    assert "&lt;script&gt;x&lt;/script&gt;" in joined and "&lt;i&gt;Den&lt;/i&gt;" in joined


def test_a_print_writes_nothing_to_spoolman(client, monkeypatch):
    """D3: a scan of the new label is still what confirms it, so no step of a job
    writes to Spoolman. (Its labels' words are read: `records` answers those reads.)"""
    import requests
    import spoolman_api

    def refuse(*a, **k):
        raise AssertionError("a print job reached Spoolman")

    for name in ("get", "post", "put", "patch", "delete", "request"):
        monkeypatch.setattr(requests, name, refuse)
    monkeypatch.setattr(spoolman_api, "update_spool", refuse)
    monkeypatch.setattr(spoolman_api, "update_filament", refuse)
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("filament", 12))
    _make(client, printer, "spool:57", "filament:12")
    job = _next(client, printer)
    assert _report(client, printer, job).status_code == 200
    assert _queued() == []


# --- the labels' pictures (Group 70b.2) ----------------------------------------

def _png(b64):
    from PIL import Image
    return Image.open(io.BytesIO(base64.b64decode(b64)))


def _next_answer(client, printer):
    return client.post("/api/label_jobs/next", json={}, headers=_auth(printer))


def test_a_helpers_job_comes_with_each_labels_picture_in_the_look_its_preview_showed(client, monkeypatch):
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("filament", 12), ("location", "DRYBOX-1"))
    made = client.post("/api/label_jobs", json={"printer": printer["id"], "look": "copy",
                                                "keys": ["spool:57", "filament:12", "location:DRYBOX-1"]})
    assert made.status_code == 200, made.get_json()
    assert {j["look"] for j in made.get_json()["jobs"]} == {"copy"}
    assert len(made.get_json()["jobs"]) == 1, "every label size in one job (Derek's D5)"
    # The printer's own commands keep every size in one job (D5); through Windows' driver each
    # size is a job of its own (the review of the 70 series).
    first = client.post("/api/label_jobs/next", json={"commands": True}, headers=_auth(printer)).get_json()
    assert [(lab["key"], lab["kind"]) for lab in first["labels"]] == [
        ("spool:57", "spool"), ("filament:12", "filament"),
        ("location:DRYBOX-1", "location"), ("location:DRYBOX-1", "slot"), ("location:DRYBOX-1", "slot")], \
        "a box of two slots prints its slot labels too, as its slots CSV does"
    assert [lab["look"] for lab in first["labels"][:2]] == ["copy", "copy"]
    for lab in first["labels"][:2]:
        img = _png(lab["png"])
        assert (img.mode, img.size) == ("1", (lab["width_dots"], 128))
        assert (lab["length_dots"], lab["margin_dots"], lab["dpi_along"], lab["dpi_across"]) == (688, 28, 360, 180)
    assert first["labels"][2]["length_dots"] == 856


def test_a_go_between_that_asks_for_commands_gets_the_job_as_the_printers_own(client):
    """Group 70b.5: {"commands": true} adds the job as raster commands, one piece per picture
    in the answer's `labels` (`raster_pages`, for a go-between that sends one at a time and
    waits for the printer to say each printed): the first opens the job, each reads back
    (label_raster.decode) to exactly its picture, and joined they are the whole job; without
    it, none."""
    import label_raster
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("filament", 12), ("spool", 58))
    _make(client, printer, "spool:57", "filament:12")
    _make(client, printer, "spool:58")
    first = client.post("/api/label_jobs/next", json={"commands": True}, headers=_auth(printer)).get_json()
    assert "raster" not in first, "the job comes in pieces only"
    pieces = [base64.b64decode(p) for p in first["raster_pages"]]
    assert len(pieces) == len(first["labels"]) == 2
    opening = b"\x00" * 100 + b"\x1b\x40\x1b\x69\x61\x01"
    assert pieces[0].startswith(opening) and not pieces[1].startswith(b"\x00")
    assert len(label_raster.decode(b"".join(pieces))) == 2, "joined, they are the whole job"
    for i, (piece, lab) in enumerate(zip(pieces, first["labels"])):
        (page,) = label_raster.decode(piece if i == 0 else opening + piece)
        img = _png(lab["png"])
        assert img.size == (lab["width_dots"], 128)
        assert page["rows"] == [[0 if img.getpixel((x, y)) else 1 for x in range(img.width)] for y in range(128)]
        assert page["last"] == (i == 1)
    second = _next_answer(client, printer).get_json()
    assert "raster_pages" not in second and "raster" not in second and second["labels"]


def test_the_printers_own_commands_print_every_size_in_one_job_after_one_opening(client):
    """Derek's D5, 2026-12-18: a job of spool and location labels goes to a go-between that
    sends the printer's own commands as one print, each page with its own length: one
    opening, so the print starts with one blank lead-in of tape, not one per size."""
    import label_raster
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("location", "SHELF-1"), ("filament", 12))
    _make(client, printer, "spool:57", "location:SHELF-1", "filament:12")
    answer = client.post("/api/label_jobs/next", json={"commands": True}, headers=_auth(printer)).get_json()
    assert [lab["key"] for lab in answer["labels"]] == ["spool:57", "location:SHELF-1", "filament:12"]
    assert len({lab["length_dots"] for lab in answer["labels"]}) == 2, "two label sizes"
    pieces = [base64.b64decode(p) for p in answer["raster_pages"]]
    opening = b"\x00" * 100 + b"\x1b\x40\x1b\x69\x61\x01"
    assert [p.startswith(opening) for p in pieces] == [True, False, False], "one job: one opening"
    pages = label_raster.decode(b"".join(pieces), strict=True)
    assert [len(p["rows"][0]) for p in pages] == [lab["width_dots"] for lab in answer["labels"]]
    assert [p["last"] for p in pages] == [False, False, True]


def test_a_helper_that_prints_copies_one_at_a_time_gets_every_size_in_one_job_too(client):
    import label_raster
    printer = _add(client, "Computer room")
    _queue(("location", "SHELF-1"), ("spool", 57))
    _make(client, printer, "location:SHELF-1", "spool:57")
    a = client.post("/api/label_jobs/next", json={"commands": True, "helper": 2},
                    headers=_auth(printer)).get_json()
    assert [lab["key"] for lab in a["labels"]] == ["location:SHELF-1", "spool:57"]
    bodies = [base64.b64decode(b) for b in a["raster_bodies"]]
    stream = (base64.b64decode(a["raster_open"]) + bodies[0] + label_raster.NEXT_PAGE + bodies[1]
              + label_raster.LAST_PAGE)
    pages = label_raster.decode(stream, strict=True)
    assert [len(p["rows"][0]) for p in pages] == [lab["width_dots"] for lab in a["labels"]]
    assert pages[0]["rows"] != pages[1]["rows"] and len(pages[0]["rows"][0]) != len(pages[1]["rows"][0])


def test_a_job_made_with_no_look_prints_in_the_label_look_setting(client, monkeypatch):
    printer = _add(client, "Computer room")
    _queue(("spool", 57))
    monkeypatch.setattr(label_sources, "look", lambda: "copy")
    assert _make(client, printer, "spool:57").get_json()["jobs"][0]["look"] == "copy"
    assert client.post("/api/label_jobs", json={"printer": printer["id"], "keys": ["spool:57"],
                                                "look": "bold"}).status_code in (400, 409)


def test_a_job_fcc_couldnt_read_the_words_of_waits_again_said_once(client, records, logs):
    printer = _add(client, "Computer room")
    _queue(("spool", 57))
    _make(client, printer, "spool:57")
    records["fail"] = "spools"
    for _ in range(2):
        r = _next_answer(client, printer)
        assert r.status_code == 502 and r.get_json()["error"] == "unread"
        assert "couldn't read the spools" in r.get_json()["msg"]
    job = list(_jobs(client).values())[0]
    assert job["state"] == "waiting" and "couldn't read the spools" in job["words"]
    assert sum("couldn't hand the label printer" in line[0] for line in logs) == 1, "said once, not at every ask"
    records["fail"] = None
    r = _next_answer(client, printer).get_json()
    assert r["job"]["state"] == "taken" and len(r["labels"]) == 1
    assert r["job"]["attempt"] == 3, "every take is a try, so a report of a try given back is refused"


def test_a_record_no_longer_there_leaves_the_job_and_the_queue_and_the_rest_print(client, records, logs):
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("spool", 58))
    _make(client, printer, "spool:57", "spool:58")
    records["gone"].add(57)
    r = _next_answer(client, printer).get_json()
    assert [lab["key"] for lab in r["labels"]] == ["spool:58"]
    assert [f"{i['type']}:{i['id']}" for i in r["job"]["labels"]] == ["spool:58"]
    assert _queued() == ["spool:58"]
    assert any("taken off the print queue" in line[0] and "#57" in line[0] for line in logs)


def test_a_job_whose_every_record_is_gone_is_cancelled_and_the_next_is_taken(client, records):
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("location", "SHELF-1"))
    _make(client, printer, "spool:57")
    _make(client, printer, "location:SHELF-1")
    records["gone"].add(57)
    r = _next_answer(client, printer).get_json()
    assert [lab["key"] for lab in r["labels"]] == ["location:SHELF-1"]
    states = sorted(j["state"] for j in _jobs(client).values())
    assert states == ["cancelled", "taken"]


@pytest.mark.parametrize("way", ["commands", "driver"])
def test_a_record_gone_from_a_job_of_both_sizes_leaves_the_other_size_to_print(client, records, way):
    """The printer's own commands keep every size in one job (D5). Through Windows' driver
    each size is a job of its own (the review of the 70 series), so the spool's job, its
    one label gone, is cancelled, and the place's is taken in its place."""
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("location", "SHELF-1"))
    _make(client, printer, "spool:57", "location:SHELF-1")
    records["gone"].add(57)
    r = client.post("/api/label_jobs/next", json={"commands": way == "commands"},
                    headers=_auth(printer)).get_json()
    assert [lab["key"] for lab in r["labels"]] == ["location:SHELF-1"]
    assert r["job"]["kind"] == "location", "a job's size is its labels' as they stand now"
    assert sorted(j["state"] for j in _jobs(client).values()) == (
        ["taken"] if way == "commands" else ["cancelled", "taken"])


def test_a_helper_hears_in_words_when_this_fcc_cant_draw_labels(client, monkeypatch):
    printer = _add(client, "Computer room")
    _queue(("spool", 57))
    _make(client, printer, "spool:57")

    def unavailable(*a, **k):
        raise label_render.Unavailable("FCC can't draw labels yet: test.")

    monkeypatch.setattr(label_render, "draw", unavailable)
    r = _next_answer(client, printer)
    assert r.status_code == 503 and r.get_json()["msg"] == "FCC can't draw labels yet: test."
    assert list(_jobs(client).values())[0]["state"] == "waiting"


def test_the_preview_draws_each_queued_label_as_it_prints(client):
    r = client.get("/api/labels/preview?key=spool:57&key=location:DRYBOX-1&look=r&scale=1")
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert body["look"] == "r"
    assert [(lab["key"], lab["kind"], lab["look"]) for lab in body["labels"]] == [
        ("spool:57", "spool", "r"), ("location:DRYBOX-1", "location", "copy"),
        ("location:DRYBOX-1", "slot", "copy"), ("location:DRYBOX-1", "slot", "copy")]
    img = _png(body["labels"][0]["png"])
    assert img.size == (688, 340), "the whole label on 24 mm of tape, its dots square"
    png = client.get("/api/labels/preview.png?key=spool:57&scale=2")
    assert png.status_code == 200 and png.mimetype == "image/png"
    assert _png(base64.b64encode(png.data)).size == (1376, 680)


def test_the_preview_refuses_what_it_cant_draw_in_words(client, records):
    for url, code, error in (("/api/labels/preview", 400, "no_labels"),
                             ("/api/labels/preview?key=bin:1", 400, "bad_key"),
                             ("/api/labels/preview?key=spool:5x", 400, "bad_key"),
                             ("/api/labels/preview?key=spool:57&look=bold", 400, "bad_look"),
                             ("/api/labels/preview?key=spool:57&scale=9", 400, "bad_scale"),
                             ("/api/labels/preview.png?key=spool:57&n=3", 404, "no_label")):
        r = client.get(url)
        assert (r.status_code, r.get_json()["error"]) == (code, error), url
        assert r.get_json()["msg"]
    records["gone"].add(57)
    r = client.get("/api/labels/preview?key=spool:57&key=spool:58")
    assert [g["key"] for g in r.get_json()["gone"]] == ["spool:57"]
    assert [lab["key"] for lab in r.get_json()["labels"]] == ["spool:58"]
    records["fail"] = "filaments"
    r = client.get("/api/labels/preview?key=filament:12")
    assert r.status_code == 502 and r.get_json()["error"] == "unread"


def test_the_label_look_settings_choices_are_the_looks_fcc_draws():
    import config_schema
    field = config_schema.get_field(label_sources.LOOK_SETTING)
    assert field.choices == label_sources.LOOK_CHOICES == list(label_sources._LOOK_OF)
    assert field.default == label_sources.DEFAULT_LOOK
    assert sorted(label_sources._LOOK_OF.values()) == sorted(label_jobs.LOOKS)


def test_a_helper_says_it_is_there_and_why_its_printer_isnt_ready_without_taking_a_job(client, clock):
    printer = _add(client, "Computer room")
    _queue(("spool", 57))
    _make(client, printer, "spool:57")
    assert client.post("/api/label_jobs/hello", json={}).status_code == 401
    r = client.post("/api/label_jobs/hello", json={"printer_says": "  it is off or   unplugged "},
                    headers=_auth(printer))
    assert r.status_code == 200 and r.get_json()["waiting"] == 1
    listed = client.get("/api/label_printers").get_json()["printers"][0]
    assert (listed["helper_says"], listed["seen_at"]) == ("it is off or unplugged", clock["t"])
    assert list(_jobs(client).values())[0]["state"] == "waiting", "a hello takes no job"
    _next(client, printer)
    assert client.get("/api/label_printers").get_json()["printers"][0]["helper_says"] == "", \
        "a helper that takes a job had its printer ready"


def test_a_helpers_words_end_their_sentence_in_the_log_line(client, logs):
    printer = _add(client, "Computer room")
    _queue(("spool", 57))
    _make(client, printer, "spool:57")
    job = _next(client, printer)
    assert _report(client, printer, job, printed=False, words="it is out of tape").status_code == 200
    line = [m for m, *_ in logs if "couldn't print" in m][0]
    assert "it is out of tape. They are still in the print queue." in line
    assert list(_jobs(client).values())[0]["words"] == "it is out of tape."


# --- Group 70b.5: a go-between that sends the printer's own commands -------------------

def _status(errors1=0, errors2=0, width=24, media=0x01, kind=0x00):
    """A Brother label printer's 32-byte status (its Raster Command Reference, 4.4), as hex."""
    r = bytearray(32)
    r[0], r[1], r[2], r[3] = 0x80, 0x20, 0x42, 0x30
    r[8], r[9], r[10], r[11], r[18] = errors1, errors2, width, media, kind
    return r.hex()


def test_a_go_between_whose_printer_cant_print_takes_no_job_and_settings_hears_why(client):
    """FCC words the printer's own status (label_raster.read_status), so a go-between on a PC,
    a Pi or the NAS words nothing itself. A printer that can't print FCC's labels now takes no
    job; its words are kept for Settings, as a hello's are, until a job is taken."""
    printer = _add(client, "Computer room")
    _queue(("spool", 57))
    _make(client, printer, "spool:57")
    for status, words in ((_status(errors1=0x01, media=0x00), "There is no tape in the printer."),
                          (_status(errors2=0x10), "The printer's cover is open."),
                          (_status(width=12), "The printer holds 12 mm tape: FCC's labels need 24 mm tape."),
                          ("not hex", "The printer's status couldn't be read"),
                          ("80" * 31, "The printer's status couldn't be read"),
                          (12, "The printer's status couldn't be read")):
        r = client.post("/api/label_jobs/next", json={"commands": True, "printer_status": status},
                        headers=_auth(printer))
        body = r.get_json()
        assert r.status_code == 200 and body["job"] is None and body["printer_ok"] is False, (status, body)
        assert body["printer_says"].startswith(words), body["printer_says"]
        assert client.get("/api/label_printers").get_json()["printers"][0]["helper_says"] == body["printer_says"]
        assert list(_jobs(client).values())[0]["state"] == "waiting", "no job is taken for a printer that can't print"
    body = client.post("/api/label_jobs/next", json={"commands": True, "printer_status": _status()},
                       headers=_auth(printer)).get_json()
    assert body["job"]["state"] == "taken" and body["raster_pages"]
    assert client.get("/api/label_printers").get_json()["printers"][0]["helper_says"] == ""


def test_a_go_between_says_its_printers_status_in_a_hello(client):
    printer = _add(client, "Computer room")

    def hello(**body):
        r = client.post("/api/label_jobs/hello", json=body, headers=_auth(printer))
        assert r.status_code == 200
        b = r.get_json()
        return b["printer_ok"], b["printer_says"], client.get("/api/label_printers").get_json()["printers"][0]["helper_says"]

    assert hello(printer_status=_status(errors2=0x20)) == (False, "The printer is too hot: let it cool down.",
                                                          "The printer is too hot: let it cool down.")
    assert hello(printer_status=_status()) == (True, "", "")
    assert hello(printer_status=_status(), printer_says="2 other print jobs wait in its Windows queue") == (
        False, "2 other print jobs wait in its Windows queue", "2 other print jobs wait in its Windows queue")
    r = client.post("/api/label_jobs/hello", json={"printer_says": "it is off"}, headers=_auth(printer)).get_json()
    assert "printer_ok" not in r, "a helper that sends no status hears no word of one"


# --- a helper's word of how far a job has got (Group 70b.5: one label at a time) -----------

def _progress(client, printer, job, printed, of=None, attempt=None):
    body = {"attempt": job["attempt"] if attempt is None else attempt, "printed": printed}
    if of is not None:
        body["of"] = of
    return client.post(f"/api/label_jobs/{job['id']}/progress", json=body, headers=_auth(printer))


def test_a_helper_saying_how_far_a_long_job_has_got_keeps_it_from_turning_unsure(client, clock):
    """A job of many labels takes longer than TAKEN_TIMEOUT_S to print (about 7 seconds a
    label: 200 take some 25 minutes). The helper's word after each label restarts that clock,
    and the page's list says how far it has got; ten minutes of silence still makes it
    unsure. Before, a job over about 85 labels turned unsure while it printed, and its Print
    again could print it twice."""
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("spool", 58))
    _make(client, printer, "spool:57", "spool:58")
    job = _next(client, printer)
    assert job["progress"] is None and _jobs(client)[job["id"]]["progress"] is None
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S - 1
    r = _progress(client, printer, job, 1, 2)
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["job"]["state"] == "taken"
    assert r.get_json()["job"]["progress"] == {"printed": 1, "of": 2}
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S - 1          # 20 minutes after it was taken
    seen = _jobs(client)[job["id"]]
    assert seen["state"] == "taken" and seen["progress"] == {"printed": 1, "of": 2}
    clock["t"] += 2                                        # 10 minutes since its last word
    assert _jobs(client)[job["id"]]["state"] == "unsure"


def test_a_word_from_a_helper_still_printing_a_job_fcc_turned_unsure_takes_it_again(client, clock, logs):
    """A label that took the helper more than TAKEN_TIMEOUT_S: FCC turned the job unsure, and
    the helper's next word says it is printing after all, so nobody prints it again meanwhile."""
    printer = _add(client, "Computer <b>room</b>")
    _queue(("spool", 57), ("spool", 58), ("spool", 59))
    _make(client, printer, "spool:57", "spool:58", "spool:59")
    job = _next(client, printer)
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    assert _jobs(client)[job["id"]]["state"] == "unsure"
    r = _progress(client, printer, job, 2, 3)
    assert r.status_code == 200, r.get_json()
    back = r.get_json()["job"]
    assert back["state"] == "taken" and back["words"] == "" and back["progress"] == {"printed": 2, "of": 3}
    line = [m for m, *_ in logs if "after all" in m]
    assert line == ["🖨️ Label printer “Computer &lt;b&gt;room&lt;/b&gt;” is printing 3 labels "
                    "(#57, #58 and #59) after all: 2 of 3 printed so far."]
    assert client.post(f"/api/label_jobs/{job['id']}/again").status_code == 409, \
        "a job its helper is printing can't be printed again"
    assert _report(client, printer, job, printed=True).get_json()["job"]["state"] == "printed"


def test_a_word_about_a_job_a_person_answered_an_earlier_try_or_another_printers_job_is_refused(client, clock):
    """The helper sends no more of a job FCC refuses its word about: a person said it printed,
    or printed it again, or another try has it."""
    a = _add(client, "Computer room")
    b = _add(client, "Living room")
    _queue(("spool", 57), ("spool", 58))
    _make(client, a, "spool:57")
    job = _next(client, a)
    r = _progress(client, b, job, 1)
    assert r.status_code == 404 and r.get_json()["error"] == "no_job"
    r = client.post(f"/api/label_jobs/{job['id']}/progress", json={"attempt": 1, "printed": 1})
    assert r.status_code == 401
    for bad in (-1, "1", True, None, 1.5, label_jobs.MAX_PICTURES + 1):
        r = _progress(client, a, job, bad)
        assert r.status_code == 400 and r.get_json()["error"] == "bad_progress", bad
    r = _progress(client, a, job, 1, attempt=0)
    assert r.status_code == 409 and r.get_json()["error"] == "old_attempt"
    # FCC turns it unsure, and a person says it printed: the helper's next word is refused.
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    assert client.post(f"/api/label_jobs/{job['id']}/printed").status_code == 200
    r = _progress(client, a, job, 1)
    assert r.status_code == 409 and r.get_json()["error"] == "not_taken"
    assert "the helper sends no more of it" in r.get_json()["msg"]
    # Printed again: waiting, no try has it; taken again, the first try's word is an earlier try's.
    _make(client, a, "spool:58")
    two = _next(client, a)
    _progress(client, a, two, 0, 1)
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    assert client.post(f"/api/label_jobs/{two['id']}/again").status_code == 200
    r = _progress(client, a, two, 1)
    assert r.status_code == 409 and r.get_json()["error"] == "not_taken"
    retry = _next(client, a)
    assert retry["attempt"] == 2 and retry["progress"] is None, "a new try starts with no word"
    r = _progress(client, a, two, 1)        # the first try's
    assert r.status_code == 409 and r.get_json()["error"] == "old_attempt"


def test_a_helpers_word_is_bounded_and_kept_across_a_restart(client, clock):
    printer = _add(client, "Computer room")
    _queue(("spool", 57))
    _make(client, printer, "spool:57")
    job = _next(client, printer)
    assert _progress(client, printer, job, 5, 3).get_json()["job"]["progress"] == {"printed": 3, "of": 3}, \
        "never more printed than it prints"
    assert _progress(client, printer, job, 2, 0).get_json()["job"]["progress"] == {"printed": 2, "of": None}, \
        "an `of` of nothing is no `of`"
    assert _progress(client, printer, job, 2).get_json()["job"]["progress"] == {"printed": 2, "of": None}
    clock["t"] += 100
    _progress(client, printer, job, 1, 1)
    _restart()
    kept = _jobs(client)[job["id"]]
    assert kept["progress"] == {"printed": 1, "of": 1} and kept["heard_at"] == clock["t"]
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S - 1
    assert _jobs(client)[job["id"]]["state"] == "taken", "the clock counts from its last word, after a restart too"


def test_a_helper_that_cant_tell_whether_a_job_printed_makes_it_unsure_at_once(client, logs):
    """The printer took the job and never said it printed (Group 70b.5): FCC asks the person at
    once, as it does after ten minutes of silence, and its labels stay in the print queue."""
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("spool", 58))
    _make(client, printer, "spool:57", "spool:58")
    job = _next(client, printer)
    r = _report(client, printer, job, printed=None, words="the printer said it printed 1 of 2 labels")
    assert r.status_code == 200 and r.get_json()["removed"] == []
    assert _jobs(client)[job["id"]]["state"] == "unsure"
    assert _jobs(client)[job["id"]]["words"] == "the printer said it printed 1 of 2 labels."
    assert _queued() == ["spool:57", "spool:58"]
    line = [m for m, *_ in logs if "may have printed" in m][0]
    assert "the printer said it printed 1 of 2 labels. FCC won't send them again by itself" in line
    r = client.post(f"/api/label_jobs/{job['id']}/printed")
    assert r.status_code == 200 and r.get_json()["removed"] == ["spool:57", "spool:58"]


def test_a_failed_print_says_why_in_the_printers_own_words_first(client):
    printer = _add(client, "Computer room")
    _queue(("spool", 57), ("spool", 58))
    _make(client, printer, "spool:57")
    _make(client, printer, "spool:58")

    def report(job, printed, words, status):
        body = {"attempt": job["attempt"], "printed": printed, "words": words, "printer_status": status}
        r = client.post(f"/api/label_jobs/{job['id']}/report", json=body, headers=_auth(printer))
        assert r.status_code == 200, r.get_json()
        return _jobs(client)[job["id"]]

    first = report(_next(client, printer), False, "it stopped after printing 0 of 1 labels",
                   _status(errors2=0x01, kind=0x02))
    assert (first["state"], first["words"]) == (
        "failed", "The tape needs changing: it is used up, or isn't a kind this printer takes. "
                  "It stopped after printing 0 of 1 labels.")
    second = report(_next(client, printer), None, "", _status(errors2=0x10, kind=0x02))
    assert (second["state"], second["words"]) == ("unsure", "The printer's cover is open.")


def test_a_report_says_printed_true_false_or_null(client):
    printer = _add(client, "Computer room")
    _queue(("spool", 57))
    _make(client, printer, "spool:57")
    job = _next(client, printer)
    for body in ({"attempt": job["attempt"]}, {"attempt": job["attempt"], "printed": 0},
                 {"attempt": job["attempt"], "printed": "yes"}, {"attempt": job["attempt"], "printed": []}):
        r = client.post(f"/api/label_jobs/{job['id']}/report", json=body, headers=_auth(printer))
        assert r.status_code == 400 and r.get_json()["error"] == "bad_report", body
    assert _jobs(client)[job["id"]]["state"] == "taken"


# --- a job Windows holds (2026-12-17) -------------------------------------------------------
# Derek: "canceling a print that came from windows might be a bad idea ... letting them know
# theres a pending print and let them decide". The helper never cancels a Windows job by itself:
# its word says why Windows holds one, the job list shows it with a Cancel, and a person's Cancel
# reaches the helper as FCC's answer to its next word.

def _held_word(client, printer, job, held, printed=0, of=2):
    body = {"attempt": job["attempt"], "printed": printed, "of": of, "held": held}
    return client.post(f"/api/label_jobs/{job['id']}/progress", json=body, headers=_auth(printer))


def _held_job(client, printer, keys=("spool:57", "spool:58")):
    _queue(*[(k.split(":")[0], int(k.split(":")[1])) for k in keys])
    _make(client, printer, *keys)
    return _next(client, printer)


def test_a_job_windows_holds_says_why_once_in_the_activity_log_and_in_the_list(client, clock, logs):
    printer = _add(client, "Computer <b>room</b>")
    job = _held_job(client, printer)
    r = _held_word(client, printer, job, "the printer is <off> or unplugged")
    assert r.status_code == 200 and r.get_json()["cancel"] is False
    seen = _jobs(client)[job["id"]]
    assert seen["state"] == "taken" and seen["held"] == "the printer is <off> or unplugged"
    assert seen["held_since"] == clock["t"] and seen["cancel_asked"] is None
    lines = [m for m, *_ in logs if m.startswith("⏸️")]
    assert lines == ["⏸️ Windows is holding 2 labels (#57 and #58) for label printer “Computer &lt;b&gt;room&lt;/b&gt;”: "
                     "The printer is &lt;off&gt; or unplugged. They print once it is ready, or press Cancel on the job "
                     "in the print queue window to cancel them."]
    clock["t"] += 10
    _held_word(client, printer, job, "the printer is <off> or unplugged")
    assert len([m for m, *_ in logs if m.startswith("⏸️")]) == 1, "said once, not at every word"
    assert _jobs(client)[job["id"]]["held_since"] == clock["t"] - 10, "held since its first word"
    # Windows prints it once the printer is back: the list no longer says it is held.
    _held_word(client, printer, job, "", printed=1)
    seen = _jobs(client)[job["id"]]
    assert seen["held"] == "" and seen["held_since"] is None
    # A word from the printer's own commands (no `held`) is no hold either.
    assert _progress(client, printer, job, 1, 2).get_json()["job"]["held"] == ""


def test_a_job_windows_prints_can_be_cancelled_and_says_its_labels_may_print_all_the_same(client, clock, logs):
    """Group 70b.7 (Derek, 2026-12-18: "if 3 were queued and somebody realizes after the fact
    that maybe they clicked the print button too many times ... wanted to stop the prints"):
    a job Windows is printing can be cancelled now, as a held one could: its helper's next
    word hears it and cancels it in Windows' print queue. Windows has probably sent its labels
    to the printer already, so its words say they may all print, and an older helper, which
    says how far Windows has got once a minute, hears it within a minute. (It was refused:
    only a held job could be cancelled.)"""
    printer = _add(client, "Computer room")
    job = _held_job(client, printer)            # an older helper's take: it says no version
    r = client.post(f"/api/label_jobs/{job['id']}/cancel")
    assert r.status_code == 200, r.get_json()
    got = r.get_json()["job"]
    assert got["state"] == "taken" and got["cancel_asked"] == clock["t"] and got["way"] == "driver"
    assert got["words"] == label_jobs.CANCEL_DRIVER_WORDS + " Its helper hears this within a minute."
    assert "they may all print" in got["words"] and got["can_cancel"] is False
    assert any(m.startswith("🖨️ You cancelled the print job for “Computer room” (2 labels: #57 and #58) while "
                            "Windows printed it") for m, *_ in logs)
    clock["t"] += 10
    r = _held_word(client, printer, job, "")
    assert r.status_code == 200 and r.get_json()["cancel"] is True and "todo" not in r.get_json()
    r = _report(client, printer, job, printed=False,
                words="you cancelled it in FCC, so the helper cancelled it in Windows' print queue before it printed")
    assert r.status_code == 200
    done = r.get_json()["job"]
    assert done["state"] == "cancelled" and done["words"] == "Cancelled before Windows printed it."
    assert _queued() == ["spool:57", "spool:58"]


def test_a_persons_cancel_of_a_held_job_reaches_its_helper_which_says_how_it_ended(client, clock, logs):
    printer = _add(client, "Computer room")
    job = _held_job(client, printer)
    _held_word(client, printer, job, "the printer is out of tape")
    r = client.post(f"/api/label_jobs/{job['id']}/cancel")
    assert r.status_code == 200
    asked = r.get_json()["job"]
    assert asked["state"] == "taken" and asked["cancel_asked"] == clock["t"]
    assert asked["words"] == "You cancelled it: its helper cancels it in Windows' print queue."
    assert any(m.startswith("🖨️ You cancelled the print job for “Computer room” (2 labels: #57 and #58), which "
                            "Windows was holding") for m, *_ in logs)
    assert client.post(f"/api/label_jobs/{job['id']}/cancel").status_code == 200, "a second press changes nothing"
    assert len([m for m, *_ in logs if m.startswith("🖨️ You cancelled")]) == 1
    # The helper's next word hears it, cancels the job in Windows and reports: nothing printed.
    clock["t"] += 10
    r = _held_word(client, printer, job, "the printer is out of tape")
    assert r.status_code == 200 and r.get_json()["cancel"] is True
    assert len([m for m, *_ in logs if m.startswith("⏸️")]) == 1, "no hold is said after the Cancel"
    r = _report(client, printer, job, printed=False,
                words="you cancelled it in FCC, so the helper cancelled it in Windows' print queue before it printed")
    assert r.status_code == 200
    done = _jobs(client)[job["id"]]
    assert done["state"] == "cancelled" and done["held"] == ""
    assert done["words"] == "Cancelled while Windows was holding it: it didn't print."
    assert _queued() == ["spool:57", "spool:58"], "its labels stay in the print queue"
    assert any("its helper cancelled it in Windows' print queue before it printed" in m for m, *_ in logs)
    assert client.post(f"/api/label_jobs/{job['id']}/again").status_code == 200, "and can be printed again"


def test_a_held_job_that_printed_before_the_cancel_reached_its_helper_counts_as_printed(client, clock, logs):
    printer = _add(client, "Computer room")
    job = _held_job(client, printer)
    _held_word(client, printer, job, "the printer is off or unplugged")
    client.post(f"/api/label_jobs/{job['id']}/cancel")
    r = _report(client, printer, job, printed=True)
    assert r.status_code == 200 and sorted(r.get_json()["removed"]) == ["spool:57", "spool:58"]
    done = _jobs(client)[job["id"]]
    assert done["state"] == "printed" and done["words"] == "Printed before your Cancel reached its helper."
    assert any(m.endswith("#57 and #58 (before your Cancel reached its helper).") for m, *_ in logs)


def test_a_cancel_that_may_have_come_too_late_is_one_fcc_asks_about(client, clock):
    printer = _add(client, "Computer room")
    job = _held_job(client, printer)
    _held_word(client, printer, job, "Windows stopped printing it after 1 of its 2 labels, and doesn't say why", 1)
    client.post(f"/api/label_jobs/{job['id']}/cancel")
    _report(client, printer, job, printed=None, words=(
        "you cancelled it in FCC while Windows was printing it, so the helper cancelled it in Windows' print "
        "queue: some of its labels may have printed"))
    done = _jobs(client)[job["id"]]
    assert done["state"] == "unsure" and done["held"] == ""
    assert _queued() == ["spool:57", "spool:58"]


def test_a_cancel_its_helper_never_hears_says_to_check_windows_print_queue(client, clock, logs):
    """The helper went quiet after the Cancel (closed, or the PC off): Windows may still hold the
    job and print it once the printer is back, so FCC says to check there."""
    printer = _add(client, "Computer room")
    job = _held_job(client, printer)
    _held_word(client, printer, job, "the printer is off or unplugged")
    client.post(f"/api/label_jobs/{job['id']}/cancel")
    clock["t"] += label_jobs.TAKEN_TIMEOUT_S + 1
    seen = _jobs(client)[job["id"]]
    assert seen["state"] == "unsure" and seen["held"] == ""
    assert seen["words"] == ("You cancelled it while Windows was holding it, and its helper hasn't said within 10 "
                             "minutes whether it did: Windows' print queue may still hold it, so check there.")
    assert any("Windows' print queue may still hold them: check there" in m for m, *_ in logs)
    # Its helper comes back and hears the Cancel at its next word.
    r = _held_word(client, printer, job, "the printer is off or unplugged")
    assert r.get_json()["cancel"] is True
    assert r.get_json()["job"]["state"] == "taken"
    assert r.get_json()["job"]["words"] == "You cancelled it: its helper cancels it in Windows' print queue."


def test_a_hold_and_a_cancel_are_kept_across_a_restart_and_a_new_try_starts_with_neither(client, clock):
    printer = _add(client, "Computer room")
    job = _held_job(client, printer)
    _held_word(client, printer, job, "the printer is off or unplugged")
    client.post(f"/api/label_jobs/{job['id']}/cancel")
    _restart()
    kept = _jobs(client)[job["id"]]
    assert kept["held"] == "the printer is off or unplugged" and kept["cancel_asked"] == clock["t"]
    _report(client, printer, job, printed=False, words="you cancelled it in FCC")
    assert client.post(f"/api/label_jobs/{job['id']}/again").status_code == 200
    retry = _next(client, printer)
    assert retry["held"] == "" and retry["cancel_asked"] is None and retry["held_since"] is None
