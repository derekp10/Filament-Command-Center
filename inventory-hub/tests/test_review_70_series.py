"""The review of the 70 series (2026-12-22): Group 70c's diff and four late 70b commits,
reviewed by area and each finding checked by a second agent (notes kept in the git-ignored
.captures/g70-review-2026-12-22/). These are the server's fixes, each red on the code before
them. The page's are in test_review_70_series_page.py.

Offline: the 70c tests' made-up tree of places, print queue and label printers, through
FCC's own routes."""
import builtins
import json
import os
import threading
import time

import pytest

import config_loader  # noqa: E402
import label_jobs  # noqa: E402
import label_sets  # noqa: E402
import print_queue_store  # noqa: E402
import spoolman_api  # noqa: E402

from test_location_label_sets_70c import (  # noqa: F401  (fixtures, used by name)
    Helper, _auth, _csv, _make, _press, _printer, _printing, _send, _shelf_job, _step, _take, client, logs,
    places, queue)


def _cancel(client, h, take_off=False):
    r = client.post(f"/api/label_jobs/{h.job['id']}/cancel", json={"take_off": True} if take_off else {})
    assert r.status_code == 200, r.get_json()


def _post_job(client, printer, keys, **more):
    return client.post("/api/label_jobs", json=dict({"printer": printer["id"], "keys": keys}, **more))


# --- the red: a place queued with no mode, while a job prints it whole -------------------

def test_a_count_change_on_a_place_queued_with_no_mode_waits_while_a_job_holds_it_whole(client):
    """A place queued from an older page (no mode) prints as one label, its own and its
    slots' at its copies; a count changed on one of its labels made it a set the job couldn't
    follow, and its copies were lost from the queue. Now such a change waits for the job,
    in words, and changes nothing."""
    print_queue_store.add([{"id": "BOX-1", "type": "location", "display": "Location: BOX-1"}])
    assert print_queue_store.set_copies("location:BOX-1", 3) == 3
    printer = _printer(client)
    job = _make(client, printer, "location:BOX-1")
    assert [label_jobs._key(i) for i in job["labels"]] == ["location:BOX-1"]
    before = print_queue_store.location("location:BOX-1")
    for r in (_step(client, "BOX-1", "slot:BOX-1:1", 1),
              client.post("/api/state/queue/counts", json={"key": "location:BOX-1", "counts": {"slot:BOX-1:1": 4}}),
              client.post("/api/state/queue/add", json={"items": [{"id": "BOX-1", "type": "location",
                                                                   "display": "Box", "mode": "label"}]})):
        body = r.get_json()
        assert r.status_code == 409 and body["error"] == "printing_whole", body
        assert body["msg"] == "A print job is printing BOX-1's labels now: change its counts once it is done."
    assert print_queue_store.location("location:BOX-1") == before


# --- a place the locations file doesn't hold, or no longer holds --------------------------

def test_a_press_on_a_place_the_locations_file_doesnt_hold_adds_nothing_and_says_why(client):
    r = client.post("/api/state/queue/add", json={"items": [{"id": "UNKNOWN", "type": "location",
                                                             "display": "Unknown", "mode": "label"}]})
    body = r.get_json()
    assert r.status_code == 404 and body["error"] == "gone", body
    assert body["msg"] == ("UNKNOWN isn't in your locations file, so FCC has no labels to draw for it. Add it in "
                           "the Location Manager first.")
    assert print_queue_store.location("location:UNKNOWN") is None


def test_send_takes_off_a_set_whose_place_left_the_locations_file(client, places):
    rows, _cfg = places
    _press(client, "BOX-1", "label")
    rows[:] = [r for r in rows if r["LocationID"] != "BOX-1"]
    body = _send(client, ["BOX-1"])
    assert body["success"] is True, body
    assert "BOX-1 is no longer in your locations file, so its labels were taken off the queue." in body["msg"]
    assert "×0" not in body["msg"]
    assert print_queue_store.location("location:BOX-1") is None


def test_print_takes_off_a_set_whose_place_left_the_locations_file_and_says_so(client, places, logs):
    rows, _cfg = places
    printer = _printer(client)
    _press(client, "BOX-1", "label")
    _press(client, "CART-1", "label")
    rows[:] = [r for r in rows if r["LocationID"] != "BOX-1"]
    r = _post_job(client, printer, ["location:BOX-1", "location:CART-1"])
    body = r.get_json()
    assert r.status_code == 200, body
    assert "BOX-1 is no longer in your locations file, so its labels left the print queue." in body["msg"]
    assert body["sets_left_out"] == {"empty": [], "gone": ["location:BOX-1"]}
    assert print_queue_store.location("location:BOX-1") is None
    assert any("BOX-1 is no longer in the locations file" in line for line in logs)


def test_print_says_a_set_it_left_out_at_0(client):
    printer = _printer(client)
    _press(client, "BOX-1", "label")
    _step(client, "BOX-1", None, -1)
    _press(client, "CART-1", "label")
    body = _post_job(client, printer, ["location:BOX-1", "location:CART-1"]).get_json()
    assert body["success"] is True, body
    assert ("BOX-1 prints nothing (every label of it is at ×0), so it stays in the print queue."
            in body["msg"])
    assert print_queue_store.location("location:BOX-1") is not None


# --- 📄 Send of slot labels alone ----------------------------------------------------------

def _lock(monkeypatch, path):
    """The labels file held by another program (P-touch): opening it to write, or replacing
    it, is refused."""
    real_open, real_replace = builtins.open, os.replace
    held = os.path.abspath(str(path))

    def opened(file, mode="r", *a, **k):
        if isinstance(file, (str, os.PathLike)) and os.path.abspath(str(file)) == held and any(c in mode for c in "aw+"):
            raise PermissionError(13, "locked by another program")
        return real_open(file, mode, *a, **k)

    def replaced(src, dst, *a, **k):
        if os.path.abspath(str(dst)) == held:
            raise PermissionError(13, "locked by another program")
        return real_replace(src, dst, *a, **k)

    monkeypatch.setattr(builtins, "open", opened)
    monkeypatch.setattr(os, "replace", replaced)


def _slots_only(client):
    _press(client, "BOX-1", "label")
    _step(client, "BOX-1", None, -1)                 # its own label ×0
    _step(client, "BOX-1", "slot:BOX-1:1", 1)        # its slot 1 ×1


def test_a_send_of_slot_labels_alone_never_waits_on_the_labels_file(client, tmp_path, monkeypatch):
    _slots_only(client)
    main = tmp_path / "labels_locations.csv"
    main.write_text("LocationID,Name\nOLD-1,Old\n", encoding="utf-8")
    _lock(monkeypatch, main)
    body = client.post("/api/print_batch_csv", json={"ids": ["BOX-1"], "mode": "location", "clear_old": False,
                                                     "from_queue": True}).get_json()
    assert body["success"] is True, body
    assert body["msg"] == "Added 1 slot label to slots_to_print.csv.", body["msg"]
    monkeypatch.undo()
    assert len(_csv(tmp_path / "slots_to_print.csv")) == 2
    assert main.read_text(encoding="utf-8") == "LocationID,Name\nOLD-1,Old\n"


def test_an_overwrite_of_slot_labels_alone_empties_the_labels_file_or_says_it_couldnt(client, tmp_path, monkeypatch):
    _slots_only(client)
    main = tmp_path / "labels_locations.csv"
    main.write_text("LocationID,Name\nOLD-1,Old\n", encoding="utf-8")
    _lock(monkeypatch, main)
    body = client.post("/api/print_batch_csv", json={"ids": ["BOX-1"], "mode": "location", "clear_old": True,
                                                     "from_queue": True}).get_json()
    assert body["success"] is True, body
    assert body["msg"] == ("Wrote 1 slot label to slots_to_print.csv. labels_locations.csv is open in another "
                           "program, so it still holds an earlier send's location labels."), body["msg"]


# --- ⚙️ Settings: two kinds at once ---------------------------------------------------------

@pytest.fixture
def config_file(monkeypatch, tmp_path):
    """A config.json of the test's own, read and written by config_loader itself."""
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"mine": "kept", label_sets.LEAVE_SETTING: ["Wall Shelf"]}), encoding="utf-8")
    monkeypatch.setattr(config_loader, "get_config_path", lambda: (str(path), "TEST"))
    monkeypatch.setattr(config_loader, "_BUSY_WAITS", (0, 0))
    return path


def _left_out(path, *kinds):
    return json.loads(path.read_text(encoding="utf-8")) == {"mine": "kept", label_sets.LEAVE_SETTING: sorted(kinds)}


def test_two_kinds_changed_at_once_both_stay(config_file, monkeypatch):
    """Each pick reads the list, changes its kind and writes the whole list: two at once lost
    one. Each write is slow, so every pick has asked before the first has landed."""
    write = config_loader._write_config_atomic
    monkeypatch.setattr(config_loader, "_write_config_atomic", lambda *a: (time.sleep(0.1), write(*a))[1])
    picks = [threading.Thread(target=label_sets.set_kind, args=(kind, "leave")) for kind in ("Section", "Cart", "Row")]
    for t in picks:
        t.start()
    for t in picks:
        t.join(10)
    assert _left_out(config_file, "Cart", "Row", "Section", "Wall Shelf")


def test_a_settings_file_that_is_only_busy_loses_no_label_default(config_file, monkeypatch):
    """Found by Group 71's review: a backup program holds the file for one read. FCC then reads
    its older copy, and a change worked out from that lost the one made last."""
    assert label_sets.set_kind("Row", "leave")[0] and label_sets.set_kind("Shelf", "leave")[0]
    left = [1]

    def held(file, mode="r", *a, **k):
        if str(file) == str(config_file) and "r" in mode and left:
            left.pop()
            raise PermissionError(13, "Permission denied", str(file))
        return open(file, mode, *a, **k)

    monkeypatch.setattr(config_loader, "open", held, raising=False)
    assert label_sets.set_kind("Cart", "leave")[:2] == (True, None) and left == []
    assert _left_out(config_file, "Cart", "Row", "Shelf", "Wall Shelf")


# --- a print job's stop, and its words -----------------------------------------------------

def test_a_stop_that_takes_the_rest_off_keeps_a_label_raised_while_it_printed(client):
    """Stop: take them off takes a set's labels in the job off (Derek's 70c.2 rule, those
    that printed included); one raised after the job was made stays for the next print."""
    h = _shelf_job(client)                           # SHELF-1's own label at ×0: its kind is left out
    h.todo([0], 1)
    assert _step(client, "SHELF-1", "location:SHELF-1", 1).get_json()["count"] == 1
    _cancel(client, h, take_off=True)
    assert _printing("SHELF-1") == {"location:SHELF-1": 1}
    done = h.ended(False, [0, 1], stopped="cancel", close="ok")
    assert done["state"] == "cancelled"
    assert _printing("SHELF-1") == {"location:SHELF-1": 1}


def test_a_label_left_inside_the_printer_after_its_set_was_taken_off_isnt_said_to_stay(client):
    h = _shelf_job(client)
    h.todo([0], 1)
    _cancel(client, h, take_off=True)
    done = h.ended(False, [0], printing=1, stopped="cancel", close="error")
    assert done["state"] == "cancelled"
    assert label_jobs.INSIDE_TAKEN_WORDS in done["words"], done["words"]
    assert "It stays in the print queue in case it was spoiled" not in done["words"]
    assert print_queue_store.location("location:SHELF-1") is None


def test_it_printed_on_a_job_unsure_inside_a_set_says_the_set_stays_whole(client):
    h = _shelf_job(client)
    h.todo([0], 1)
    unsure = h.ended(None, [0], printing=1)
    assert unsure["state"] == "unsure", unsure
    r = client.post(f"/api/label_jobs/{h.job['id']}/printed", json={})
    assert r.status_code == 200, r.get_json()
    words = r.get_json()["job"]["words"]
    # S1 was out, and "the next 2" (BOX-1, and slot 1 its helper was handed) printed.
    assert "SHELF-1 stays in the print queue as it was, the 3 labels of it that came out included" \
        in words, words


def test_a_stop_in_a_later_job_of_a_split_set_says_so(client, places, monkeypatch):
    """A set bigger than a job is split across jobs, and the first job's labels leave the
    queue as they print: a stop in a later job never says the set stays as it was."""
    rows, _cfg = places
    rows.extend({"LocationID": f"SHELF-1-S{n}", "Name": f"Shelf {n}", "Type": "Section", "parent_id": "SHELF-1"}
                for n in (3, 4, 5))
    monkeypatch.setattr(label_jobs, "MAX_LABELS_PER_JOB", 4)
    printer = _printer(client)
    _press(client, "SHELF-1", "set")                 # 8 labels: 5 Sections, a Dryer Box, 2 Slots
    r = _post_job(client, printer, ["location:SHELF-1"])
    assert r.status_code == 200 and len(r.get_json()["jobs"]) == 2, r.get_json()
    first = Helper(client, printer, _take(client, printer))
    assert first.ended(True, [0, 1, 2, 3])["state"] == "printed"
    second = Helper(client, printer, _take(client, printer))
    second.todo([], 0)
    _cancel(client, second)
    done = second.ended(False, [0, 1], stopped="cancel", close="ok")
    assert done["state"] == "cancelled"
    assert ("SHELF-1 stays in the print queue as this print job found it, the 2 labels of it that "
            "came out included") in done["words"], done["words"]
    assert "as it was" not in done["words"]


def test_a_label_that_left_its_set_when_the_locations_file_changed_isnt_said_as_taken_off(client, places):
    rows, _cfg = places
    h = _shelf_job(client)
    h.todo([], 0)
    next(r for r in rows if r["LocationID"] == "BOX-1")["Max Spools"] = "1"     # its slots leave the set
    h.todo([0], 1)
    done = h.ended(True, [0, 1, 4])
    assert done["state"] == "printed", done
    assert "its place changed in the locations file" in done["words"], done["words"]
    assert "you took it off the print queue" not in done["words"]


# --- a set printed while the locations file couldn't be read -------------------------------

def test_a_set_printed_while_the_locations_file_couldnt_be_read_leaves_once_it_reads(client, monkeypatch, logs):
    _press(client, "BOX-1", "label")                 # its own label ×1, its slots ×0
    _press(client, "CART-1", "label")
    _step(client, "CART-1", None, -1)                # left at ×0 by hand: it stays
    real = label_sets.read

    def unread():
        raise label_sets.Unread("FCC couldn't read the locations file.")

    monkeypatch.setattr(label_sets, "read", unread)
    gone, _left = label_sets.take_parts({label_sets.part_key("BOX-1", "location:BOX-1"): 1})
    assert gone == []
    assert print_queue_store.location("location:BOX-1")["settle"] is True
    monkeypatch.setattr(label_sets, "read", real)
    assert client.get("/api/state/queue/sets").status_code == 200
    assert print_queue_store.location("location:BOX-1") is None
    assert print_queue_store.location("location:CART-1") is not None
    assert any("printed while FCC couldn't read the locations file" in line for line in logs)


# --- a helper printing through Windows takes one label size at a time --------------------

def test_a_helper_printing_through_windows_takes_one_label_size_at_a_time(client, monkeypatch, logs):
    """Through Windows' driver each label size is a Windows job of its own, and a later size
    that failed after an earlier one printed could only be answered all or nothing. Such a
    helper now takes one size at a time; one sending the printer's own commands keeps every
    size in one job (Derek's D5)."""
    spool = {"id": 57, "remaining_weight": 500,
             "filament": {"id": 12, "name": "Galaxy Black", "material": "PLA", "color_hex": "3d3e3d",
                          "vendor": {"id": 4, "name": "Northwind"}, "extra": {}}}
    monkeypatch.setattr(spoolman_api, "read_spool_list", lambda allow_archived=False: ([spool], None))
    printer = _printer(client)
    print_queue_store.add([{"id": 57, "type": "spool", "display": "#57"}])
    _press(client, "CART-1", "label")
    made = _post_job(client, printer, ["spool:57", "location:CART-1"]).get_json()
    assert [j["kind"] for j in made["jobs"]] == ["mixed"], made
    r = client.post("/api/label_jobs/next", json={}, headers=_auth(printer))
    body = r.get_json()
    assert r.status_code == 200 and body["job"]["kind"] == "spool", body
    assert [lab["key"] for lab in body["labels"]] == ["spool:57"]
    jobs = client.get("/api/label_jobs").get_json()["jobs"]
    waiting = [j for j in jobs if j["state"] == "waiting"]
    assert [[label_jobs._key(i) for i in j["labels"]] for j in waiting] == [[label_sets.part_key("CART-1", "location:CART-1")]]
    assert any("prints through Windows, so FCC sends it one label size at a time" in line for line in logs)
    # Once the first is answered, the rest is the next job its helper takes.
    first = body["job"]
    r = client.post(f"/api/label_jobs/{first['id']}/report", json={"attempt": first["attempt"], "printed": True},
                    headers=_auth(printer))
    assert r.status_code == 200, r.get_json()
    r = client.post("/api/label_jobs/next", json={}, headers=_auth(printer))
    assert [lab["key"] for lab in r.get_json()["labels"]] == [label_sets.part_key("CART-1", "location:CART-1")]


# --- Print never prints what its window didn't show ----------------------------------------

def test_print_refuses_when_a_sets_labels_moved_since_the_window_showed_them(client):
    printer = _printer(client)
    _press(client, "BOX-1", "label")                 # its own label ×1
    shown = {"location:BOX-1": {"location:BOX-1": 1}}
    _step(client, "BOX-1", "slot:BOX-1:1", 1)        # raised elsewhere while the window was up
    r = _post_job(client, printer, ["location:BOX-1"], shown=shown)
    body = r.get_json()
    assert r.status_code == 409 and body["error"] == "changed", body
    assert body["msg"].startswith("The print queue changed while this window was up (BOX-1), so nothing was printed.")
    assert label_jobs.printing_info("location:BOX-1")["printing"] == 0
    shown["location:BOX-1"]["slot:BOX-1:1"] = 1
    assert _post_job(client, printer, ["location:BOX-1"], shown=shown).status_code == 200


def test_print_refuses_a_label_whose_copies_moved_and_an_older_page_is_unchecked(client):
    printer = _printer(client)
    print_queue_store.add([{"id": 57, "type": "spool", "display": "#57"}])
    assert print_queue_store.set_copies("spool:57", 2) == 2
    r = _post_job(client, printer, ["spool:57"], shown={"spool:57": 1})
    assert r.status_code == 409 and r.get_json()["error"] == "changed", r.get_json()
    assert _post_job(client, printer, ["spool:57"]).status_code == 200
