"""Group 70's review (r2-1, r2-3, r2-4, r2-5): FCC keeps the label print queue.

The queue was each browser's own copy (localStorage) plus a list in FCC's memory that
every page replaced whole at each change, and a page's first read after a load put its
saved copy back whenever FCC's list was empty. So a label another browser had sent came
back from a stale copy and was printed again (r2-1), an FCC restart emptied every open
page's queue (r2-4), and two windows wrote over each other's changes (r2-5). And a send
the page gave up waiting for (180 s) went on writing, while the page said to look in the
file and send again, and the resend added every label a second time (r2-3).

Now (print_queue_store.py, routes_state_pulse.py, labels_csv.py):
  * FCC keeps the queue in data/print_queue.json, across restarts; a file it can't
    read is never read as empty and written over: it is set aside;
  * a page sends each change on its own (add, remove, clear), and FCC merges it; an
    older page's whole list is taken as it always was;
  * the queue's read says FCC's revision and whether it keeps a queue file;
  * a send from today's page (`from_queue`) writes only the labels still queued, takes
    off the queue the ones it wrote or found gone, and names the rest (`not_queued`),
    and two sends of one kind take turns, so a resend never writes a label twice.

On the real routes over a fresh store in tmp_path (and, for the sends, the label
tests' Spoolman fake). Red on a8bec395 (the group before its review's fixes), with
print_queue_store.py dropped in so the file imports: 11 of 13. The two guards pass
there (an older page's send, and a send that couldn't write leaving the queue).
"""
from __future__ import annotations

import json
import os
import sys
import threading

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import labels_csv  # noqa: E402
import print_queue_store  # noqa: E402
import state  # noqa: E402
from test_label_batch_70 import _rows, _spool, out, sm  # noqa: E402,F401  (fixtures)


@pytest.fixture
def client():
    return app_module.app.test_client()


@pytest.fixture
def store(monkeypatch, tmp_path):
    """A fresh queue file in tmp_path, read as FCC reads it at its start."""
    path = tmp_path / "data" / "print_queue.json"
    monkeypatch.setattr(print_queue_store, "_STORE_PATH", str(path))
    monkeypatch.setattr(print_queue_store, "_KEPT", False)
    monkeypatch.setattr(print_queue_store, "_UNREADABLE", None)
    monkeypatch.setattr(print_queue_store, "_REV", 0)
    monkeypatch.setattr(print_queue_store, "_SAID", set())
    monkeypatch.setattr(state, "GLOBAL_QUEUE", [])
    print_queue_store.load()
    return path


@pytest.fixture
def logs(monkeypatch):
    lines = []
    monkeypatch.setattr(state, "add_log_entry", lambda msg, *a, **k: lines.append((msg,) + tuple(a)))
    return lines


def _restart(monkeypatch):
    """FCC starts again: its memory is gone, and it reads the file."""
    monkeypatch.setattr(state, "GLOBAL_QUEUE", [])
    monkeypatch.setattr(print_queue_store, "_KEPT", False)
    print_queue_store.load()


def _keys(items):
    return [f"{i['type']}:{i['id']}" for i in items]


S57 = {"id": 57, "type": "spool", "display": "#57 Acme PLA"}
S58 = {"id": 58, "type": "spool", "display": "#58 Acme PLA"}
F12 = {"id": 12, "type": "filament", "display": "Filament #12"}
SHELF = {"id": "SHELF-1", "type": "location", "display": "Location: SHELF-1"}


# --- FCC keeps the queue ------------------------------------------------------------

def test_a_label_queued_is_still_queued_after_fcc_restarts(client, store, monkeypatch):
    """r2-4: the queue was in FCC's memory only, so a restart emptied it."""
    body = client.post("/api/state/queue/add", json={"items": [S57, F12]}).get_json()
    assert body["success"] is True and _keys(body["queue"]) == ["spool:57", "filament:12"]
    _restart(monkeypatch)
    assert client.get("/api/state/queue").get_json() == [S57, F12]
    assert json.loads(store.read_text(encoding="utf-8")) == {"queue": [S57, F12]}


def test_the_read_says_fccs_revision_and_whether_it_keeps_a_queue_file(client, store):
    r = client.get("/api/state/queue")
    assert r.get_json() == []
    assert r.headers["X-FCC-Queue-Kept"] == "no"          # no file yet: a page may give FCC its copy
    boot, n = r.headers["X-FCC-Queue-Rev"].rsplit(":", 1)
    body = client.post("/api/state/queue/add", json={"items": [S57]}).get_json()
    assert body["rev"] == f"{boot}:{int(n) + 1}"
    r = client.get("/api/state/queue")
    assert r.headers["X-FCC-Queue-Kept"] == "yes"
    assert r.headers["X-FCC-Queue-Rev"] == body["rev"]


def test_add_queues_each_label_once_in_order(client, store):
    body = client.post("/api/state/queue/add", json={"items": [
        S57, dict(S57, id="57"), F12, SHELF,
        {"id": True, "type": "spool"}, {"id": 5, "type": "printer"}, {"type": "spool"}, "57"]}).get_json()
    assert body["added"] == ["spool:57", "filament:12", "location:SHELF-1"]
    assert body["already"] == ["spool:57"]
    assert body["refused"] == 4
    assert _keys(body["queue"]) == ["spool:57", "filament:12", "location:SHELF-1"]
    again = client.post("/api/state/queue/add", json={"items": [F12]}).get_json()
    assert again["added"] == [] and again["already"] == ["filament:12"] and again["rev"] == body["rev"]


def test_two_windows_keep_each_others_labels(client, store):
    """r2-5: each page posted its whole list, so the second window's change dropped the
    label the first had queued."""
    client.post("/api/state/queue/add", json={"items": [S57]})
    client.post("/api/state/queue/add", json={"items": [S58]})            # another window
    body = client.post("/api/state/queue/remove", json={"keys": ["spool:57"]}).get_json()
    assert body["removed"] == ["spool:57"] and _keys(body["queue"]) == ["spool:58"]
    body = client.post("/api/state/queue/clear", json={}).get_json()
    assert body["cleared"] == 1 and body["queue"] == []


def test_a_change_that_isnt_a_list_writes_nothing(client, store):
    assert client.post("/api/state/queue/add", json={"items": {"id": 57}}).status_code == 400
    assert client.post("/api/state/queue/remove", data="not json").status_code == 400
    assert client.get("/api/state/queue").get_json() == []
    assert not store.exists()


def test_an_older_pages_whole_list_is_taken_as_it_always_was(client, store, monkeypatch):
    """Guard: a page from before the review posts its whole list, and FCC keeps it."""
    assert client.post("/api/state/queue", json={"queue": [S57, S58]}).get_json() == {"success": True}
    _restart(monkeypatch)
    assert client.get("/api/state/queue").get_json() == [S57, S58]


def test_a_queue_file_fcc_cant_read_is_set_aside_never_written_over(client, store, monkeypatch, logs):
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text("{ not json", encoding="utf-8")
    _restart(monkeypatch)
    assert client.get("/api/state/queue").get_json() == []
    assert [t[1] for t in logs] == ["WARNING"]
    assert "couldn't read its print queue" in logs[0][0] and "Label Backlog" in logs[0][0]
    _restart(monkeypatch)                                                    # said once a run
    assert len(logs) == 1
    client.post("/api/state/queue/add", json={"items": [S57]})
    aside = [p for p in os.listdir(store.parent) if p.startswith("print_queue.json.unreadable-")]
    assert len(aside) == 1
    assert (store.parent / aside[0]).read_text(encoding="utf-8") == "{ not json"
    assert json.loads(store.read_text(encoding="utf-8")) == {"queue": [S57]}
    assert logs[-1][1] == "ERROR" and aside[0] in logs[-1][0]


# --- a send takes its labels off FCC's queue (r2-3) ----------------------------------

def _send(client, ids, overwrite=False, **more):
    return client.post("/api/print_batch_csv", json=dict(
        {"ids": ids, "mode": "spool", "clear_old": overwrite}, **more)).get_json()


def test_a_send_writes_only_the_labels_still_queued_and_takes_them_off(client, out, sm, store):
    """A label that left the queue since the page drew it (another send wrote it) isn't
    written again, and the answer names it; the ones written leave FCC's queue."""
    _spool(sm, 57)
    _spool(sm, 58)
    _spool(sm, 59)
    print_queue_store.add([S57, S58, F12])
    body = _send(client, [57, 58, 59], from_queue=True)
    assert body["success"] is True and body["written"] == [57, 58]
    assert body["not_queued"] == [59]
    assert body["msg"] == ("Added 2 spool labels to labels_spool.csv. Spool #59's label had left the print "
                           "queue already (another send wrote it, or it was taken off), so it wasn't "
                           "written again.")
    assert [r[0] for r in _rows(out / "labels_spool.csv")[1:]] == ["57", "58"]
    assert _keys(print_queue_store.snapshot()[0]) == ["filament:12"]


def test_a_send_takes_a_deleted_spools_label_off_the_queue(client, out, sm, store):
    _spool(sm, 57)
    print_queue_store.add([S57, S58])                 # #58 is no longer in Spoolman
    body = _send(client, [57, 58], from_queue=True)
    assert body["written"] == [57] and body["gone"] == [{"id": 58, "why": "it is no longer in Spoolman"}]
    assert print_queue_store.snapshot()[0] == []


def test_a_send_that_couldnt_write_leaves_the_queue_as_it_was(client, out, sm, store, monkeypatch):
    """Guard: nothing written, nothing taken off."""
    _spool(sm, 57)
    print_queue_store.add([S57])

    def _boom(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(labels_csv, "_write_label_csv", _boom)
    body = _send(client, [57], from_queue=True)
    assert body["success"] is False and body["written"] == []
    assert _keys(print_queue_store.snapshot()[0]) == ["spool:57"]


def test_a_send_with_nothing_left_queued_writes_nothing(client, out, sm, store):
    _spool(sm, 57)
    body = _send(client, [57], from_queue=True)
    assert body["success"] is True and body["written"] == [] and body["not_queued"] == [57]
    assert not (out / "labels_spool.csv").exists()


def test_an_older_pages_send_is_written_as_it_always_was(client, out, sm, store):
    """Guard: no `from_queue` (a page from before the review, or a test): every label
    sent is written, and FCC's queue is left alone."""
    _spool(sm, 57)
    print_queue_store.add([S58])
    body = _send(client, [57])
    assert body["written"] == [57] and "not_queued" not in body
    assert _keys(print_queue_store.snapshot()[0]) == ["spool:58"]


def test_two_sends_of_one_kind_take_turns_and_the_second_writes_nothing_again(out, sm, store, monkeypatch):
    """A page that gave up waiting for a slow send, and sent again: the second waits for
    the first, then finds its labels off the queue, so the file holds each once."""
    _spool(sm, 57)
    print_queue_store.add([S57])
    inside, release = threading.Event(), threading.Event()
    real_write = labels_csv._write_label_csv

    def _slow(path, *a, **k):
        if not inside.is_set():
            inside.set()
            release.wait(10)
        return real_write(path, *a, **k)
    monkeypatch.setattr(labels_csv, "_write_label_csv", _slow)
    answers = {}

    def send(name):
        c = app_module.app.test_client()
        answers[name] = c.post("/api/print_batch_csv", json={
            "ids": [57], "mode": "spool", "clear_old": False, "from_queue": True}).get_json()
    first = threading.Thread(target=send, args=("first",))
    second = threading.Thread(target=send, args=("second",))
    try:
        first.start()
        assert inside.wait(10)
        second.start()
        second.join(0.5)
        waited = second.is_alive()
    finally:
        release.set()
        first.join(10)
        second.join(10)
    assert waited, "the second send of a kind ran beside the first"
    assert answers["first"]["written"] == [57]
    assert answers["second"]["written"] == [] and answers["second"]["not_queued"] == [57]
    assert [r[0] for r in _rows(out / "labels_spool.csv")[1:]] == ["57"]
