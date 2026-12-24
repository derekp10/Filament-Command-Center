"""Group 70.1 / 70.2: the Print Queue's send writes a kind only when every label of
it was read, says which labels left the queue, and writes each file once.

/api/print_batch_csv read each queued spool or filament with get_spool /
get_filament and skipped every one that came back empty: a spool Spoolman didn't
answer for, one it answered with an error, and one that was deleted all looked
alike, and the send still answered success. The page then emptied the whole
queue, so a label FCC couldn't read was lost unwritten, with no word of it. A
locations file FCC couldn't read wrote every place's label named by its id. And
with Overwrite off a send that wrote one file and was refused the next one (P-touch
holding it) left the first file holding rows that the resend added again.

Now, for each kind of label:
  * every label is read strictly (get_spool_answer / get_filament_answer): one
    Spoolman answers 404 for leaves the queue with words (`gone`); one it didn't
    answer, or answered with anything but its record, stops the reading, and
    nothing of the kind is written (`unread`): writing the rest would let the
    next send, with Overwrite on, replace them before they were printed;
  * the answer names the ids whose rows are in the file (`written`), so the page
    takes exactly those off the queue (tests/test_print_queue_send_70_js.py);
  * with Overwrite off every file that is there is checked before any is written;
  * with Overwrite on, a location send none of whose places has slots empties the
    last send's slot labels out of slots_to_print.csv;
  * the files' columns, their order, each row's values and its QR text are as
    before: they are P-touch templates' databases.

Since the group's review (r1-1 to r1-3): a send writes a kind's files all or none.
With Overwrite on, a file it had written before one it was refused is put back as it
was, or taken away when the send made it; with Overwrite off, rows it had added are
taken back out; a file FCC couldn't put back is named, with what it holds. An append
under a header saved with a byte-order mark fills each column, and a file holding
nothing (or only blanks) gets its header.

Driven on the real route and the real read helpers over the repo's Spoolman fake
(tests/spoolman_extra_fake.SpoolmanHTTPFake). Every CSV goes into tmp_path.
Red on dev b9d62439 (git archive), 25 of 27. Two pass there, the guards of the
P-touch contract (a spool label row as it was; an append leaves the slots file
alone). Two more are red there only for the answer's new keys and words, not for
what they guard (r5-3): one read per label (test_each_label_is_one_read: the base
read each label once too) and a slots file holding only its header
(test_a_slots_file_holding_only_its_header_isnt_written_again: the base didn't
write it again either). The review's six (the file put back, the file taken away,
the rows taken back out, the file named, the BOM header, the empty file) are red
on a8bec395 too, where the other 21 pass.
"""
from __future__ import annotations

import builtins
import csv
import json
import os
import sys

import pytest
import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import labels_csv  # noqa: E402
import locations_db  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402
from spoolman_extra_fake import SpoolmanHTTPFake  # noqa: E402

SM = "http://spoolman.test:7913"
TIMEOUT = requests.exceptions.ReadTimeout(
    "HTTPConnectionPool(host='spoolman.test', port=7913): Read timed out. (read timeout=3)")

SPOOL_HEADER = ["ID", "Brand", "Color", "Type", "Hex", "Red", "Green", "Blue", "Weight", "QR_Code"]


@pytest.fixture
def client():
    return app_module.app.test_client()


@pytest.fixture
def out(monkeypatch, tmp_path):
    """Every label CSV goes into tmp_path (they are P-touch's database sources)."""
    monkeypatch.setattr(app_module.config_loader, "load_config",
                        lambda: {"print_settings": {"csv_path": str(tmp_path / "labels.csv")}})
    return tmp_path


@pytest.fixture
def sm(monkeypatch):
    """A whole Spoolman over HTTP, read by the real spoolman_api helpers."""
    fake = SpoolmanHTTPFake()
    monkeypatch.setattr(spoolman_api.config_loader, "get_api_urls", lambda: (SM, "http://fb.test"))
    monkeypatch.setattr(spoolman_api.requests, "get", fake.get)
    return fake


@pytest.fixture
def logs(monkeypatch):
    lines = []
    monkeypatch.setattr(state, "add_log_entry", lambda msg, *a, **k: lines.append((msg,) + tuple(a)))
    return lines


def _spool(fake, sid, *, left=500.0, color="Galaxy Black", material="PLA", vendor="Acme"):
    return fake.add("spool", sid, remaining_weight=left, used_weight=1000 - (left or 0),
                    initial_weight=1000,
                    filament={"id": 100 + sid, "name": color, "material": material,
                              "color_hex": "112233", "vendor": {"id": 1, "name": vendor},
                              "extra": {}})


def _filament(fake, fid, *, color="Blue"):
    return fake.add("filament", fid, name=color, material="PETG", color_hex="0000FF",
                    vendor={"id": 2, "name": "Maker"}, settings_extruder_temp=240,
                    settings_bed_temp=80, density=1.27)


def _send(client, ids, mode="spool", overwrite=True):
    return client.post("/api/print_batch_csv",
                       json={"ids": ids, "mode": mode, "clear_old": overwrite}).get_json()


def _rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.reader(f))


def _spool_gets(fake):
    return [p for p in fake.gets if p.startswith("/api/v1/spool/")]


# --- spools and filaments: read strictly --------------------------------------

def test_a_deleted_spool_leaves_the_queue_in_words_and_the_rest_are_written(client, out, sm, logs):
    _spool(sm, 57)
    _spool(sm, 60)
    body = _send(client, [57, 59, 60])
    assert body["success"] is True
    assert body["written"] == [57, 60]
    assert body["gone"] == [{"id": 59, "why": "it is no longer in Spoolman"}]
    assert body["unread"] == []
    assert body["msg"] == ("Wrote 2 spool labels to labels_spool.csv. Spool #59 is no longer in "
                           "Spoolman, so its label was taken off the queue.")
    rows = _rows(out / "labels_spool.csv")
    assert [r[0] for r in rows[1:]] == ["57", "60"]
    warn = [t for t in logs if t[1] == "WARNING"]
    assert len(warn) == 1 and "Spool #59 is no longer in Spoolman" in warn[0][0]


@pytest.mark.parametrize("answer, how", [
    (TIMEOUT, "it didn't answer"),
    ((500, {"message": "database is locked"}), "it answered with an error"),
    ((401, {"detail": "Not authenticated"}), "it answered with an error"),
    ((200, {"id": 999, "remaining_weight": 1}), "it answered with an error"),
])
def test_a_spool_fcc_couldnt_read_writes_no_spool_label_and_keeps_them_all(client, out, sm, logs, answer, how):
    """Spoolman's error bodies (the 🧪 item "No test drives the label CSV with
    Spoolman's error bodies"): none of them is a label, and none of them is a
    deleted spool either."""
    _spool(sm, 57)
    _spool(sm, 60)
    sm.script("GET", "/api/v1/spool/58", answer)
    _spool(sm, 58)
    (out / "labels_spool.csv").write_text("ID\nold\n", encoding="utf-8")
    body = _send(client, [57, 58, 60])
    assert body["success"] is False
    assert body["written"] == [] and body["gone"] == []
    assert body["unread"] == [{"id": 58, "why": how}]
    assert body["msg"] == (f"Couldn't read spool #58 from Spoolman ({how}), so no spool labels "
                           f"were written. They stay in the queue: export again in a moment, or take "
                           f"#58 off the queue to export the rest.")
    # Reading stops at the first label it couldn't read: #60 is never asked for.
    assert _spool_gets(sm) == ["/api/v1/spool/57", "/api/v1/spool/58"]
    # Overwrite on, and still nothing written: the file is as it was.
    assert (out / "labels_spool.csv").read_text(encoding="utf-8") == "ID\nold\n"
    warn = [t for t in logs if t[1] == "WARNING"]
    assert len(warn) == 1 and "Couldn't read spool #58" in warn[0][0]


def test_a_filament_fcc_couldnt_read_writes_no_swatch_label(client, out, sm):
    _filament(sm, 12)
    sm.script("GET", "/api/v1/filament/13", (503, {"message": "unavailable"}))
    _filament(sm, 13)
    body = _send(client, [12, 13], mode="filament")
    assert body["success"] is False and body["written"] == []
    assert body["unread"] == [{"id": 13, "why": "it answered with an error"}]
    assert body["msg"].startswith("Couldn't read filament #13 from Spoolman (it answered with an "
                                  "error), so no swatch labels were written.")
    assert not (out / "labels_swatch.csv").exists()


def test_a_deleted_filament_leaves_the_queue(client, out, sm):
    _filament(sm, 12)
    body = _send(client, [12, 14], mode="filament")
    assert body["success"] is True and body["written"] == [12]
    assert body["gone"] == [{"id": 14, "why": "it is no longer in Spoolman"}]
    assert body["msg"] == ("Wrote 1 swatch label to labels_swatch.csv. Filament #14 is no longer "
                           "in Spoolman, so its label was taken off the queue.")
    assert [r[0] for r in _rows(out / "labels_swatch.csv")[1:]] == ["12"]


def test_every_label_gone_writes_nothing_and_says_so(client, out, sm):
    body = _send(client, [70, 71])
    assert body["success"] is True and body["written"] == []
    assert [g["id"] for g in body["gone"]] == [70, 71]
    assert body["msg"] == ("Spools #70 and #71 are no longer in Spoolman, so their labels were "
                           "taken off the queue. No spool labels were written.")
    assert not (out / "labels_spool.csv").exists()


def test_an_id_that_isnt_a_number_is_never_read_and_leaves_the_queue_escaped_in_the_log(client, out, sm, logs):
    _spool(sm, 57)
    body = _send(client, [57, "<b>x</b>"])
    assert body["success"] is True and body["written"] == [57]
    assert body["gone"] == [{"id": "<b>x</b>", "why": "it isn't a spool number"}]
    assert "“<b>x</b>” isn't a spool number" in body["msg"]         # a toast is text
    assert _spool_gets(sm) == ["/api/v1/spool/57"]
    warn = [t[0] for t in logs if t[1] == "WARNING"]
    assert len(warn) == 1
    assert "&lt;b&gt;x&lt;/b&gt;" in warn[0] and "<b>" not in warn[0]  # the log is HTML


def test_one_label_named_twice_is_read_once_and_written_once(client, out, sm):
    _spool(sm, 57)
    body = _send(client, [57, "57", 57])
    assert body["success"] is True
    assert body["written"] == [57, "57"]        # each form the page sent, once
    assert _spool_gets(sm) == ["/api/v1/spool/57"]
    assert [r[0] for r in _rows(out / "labels_spool.csv")[1:]] == ["57"]


def test_each_label_is_one_read(client, out, sm):
    for sid in range(1, 31):
        _spool(sm, sid)
    body = _send(client, list(range(1, 31)))
    assert body["success"] is True and len(body["written"]) == 30
    assert len(sm.gets) == 30


def test_a_spool_with_no_weight_on_record_gets_a_label_with_the_weight_blank(client, out, sm):
    """Spoolman answers remaining_weight: null for a spool whose weight it can't
    work out; formatting None failed every spool label of the send."""
    _spool(sm, 57)
    _spool(sm, 58, left=None)
    body = _send(client, [57, 58])
    assert body["success"] is True and body["written"] == [57, 58]
    rows = {r[0]: dict(zip(_rows(out / "labels_spool.csv")[0], r))
            for r in _rows(out / "labels_spool.csv")[1:]}
    assert rows["57"]["Weight"] == "500g"
    assert rows["58"]["Weight"] == ""


def test_a_spool_label_row_is_as_it_was(client, out, sm):
    """Guard of the P-touch contract (green on the base too): the core columns,
    their order, the values and the QR text."""
    _spool(sm, 57)
    body = _send(client, [57])
    assert body["success"] is True
    rows = _rows(out / "labels_spool.csv")
    assert rows[0][:len(SPOOL_HEADER)] == SPOOL_HEADER
    row = dict(zip(rows[0], rows[1]))
    assert row["ID"] == "57"
    assert row["Brand"] == "Acme"
    assert row["Hex"] == "112233"
    assert (row["Red"], row["Green"], row["Blue"]) == ("17", "34", "51")
    assert row["Weight"] == "500g"
    assert row["QR_Code"] == "ID:57"


# --- locations ------------------------------------------------------------------

def test_a_locations_file_fcc_couldnt_read_writes_no_location_label(client, out, sm, logs, monkeypatch):
    """67.6's rule: a file FCC couldn't read is never "no locations". The base
    wrote every place named by its own id."""
    monkeypatch.setattr(locations_db, "load_locations_list", lambda: [])
    monkeypatch.setattr(locations_db, "last_read_failed", lambda: True)
    body = _send(client, ["SHELF-1", "BOX-2"], mode="location")
    assert body["success"] is False and body["written"] == []
    assert [u["id"] for u in body["unread"]] == ["SHELF-1", "BOX-2"]
    assert body["msg"] == ("Couldn't read the locations file, so no location labels were written. "
                           "They stay in the queue: export again in a moment.")
    assert not (out / "labels_locations.csv").exists()
    assert any(t[1] == "WARNING" and "Couldn't read the locations file" in t[0] for t in logs)


def test_a_locations_file_that_isnt_json_writes_no_location_label(client, out, sm, monkeypatch):
    def _corrupt():
        try:
            json.loads("[{")
        except json.JSONDecodeError as e:
            raise locations_db.LocationsCorruptError("locations.json", e)
    monkeypatch.setattr(locations_db, "load_locations_list", _corrupt)
    body = _send(client, ["SHELF-1"], mode="location")
    assert body["success"] is False and body["written"] == []
    assert body["unread"] == [{"id": "SHELF-1", "why": "the locations file couldn't be read"}]
    assert not (out / "labels_locations.csv").exists()


def _places(monkeypatch, rows):
    monkeypatch.setattr(locations_db, "load_locations_list", lambda: rows)


def test_overwrite_empties_the_last_sends_slot_labels_when_no_place_has_slots(client, out, sm, monkeypatch):
    _places(monkeypatch, [{"LocationID": "SHELF-1", "Name": "Shelf 1"}])
    (out / "slots_to_print.csv").write_text(
        "LocationID,Slot,Name,Cleaned_Name,QR_Code\nBOX-2,Slot 1,Box 2 Slot 1,Box 2 Slot 1,LOC:BOX-2:SLOT:1\n",
        encoding="utf-8")
    body = _send(client, ["SHELF-1"], mode="location")
    assert body["success"] is True and body["written"] == ["SHELF-1"]
    assert _rows(out / "slots_to_print.csv") == [["LocationID", "Slot", "Name", "Cleaned_Name", "QR_Code"]]
    assert body["msg"] == ("Wrote 1 location label to labels_locations.csv. slots_to_print.csv was "
                           "emptied, as none of these places has slots.")
    assert {"name": "slots_to_print.csv", "written": True, "emptied": True} in body["files"]


def test_append_leaves_the_slots_file_alone(client, out, sm, monkeypatch):
    """Guard: with Overwrite off a send only adds, so the slot labels stay."""
    _places(monkeypatch, [{"LocationID": "SHELF-1", "Name": "Shelf 1"}])
    stale = "LocationID,Slot,Name,Cleaned_Name,QR_Code\nBOX-2,Slot 1,B,B,LOC:BOX-2:SLOT:1\n"
    (out / "slots_to_print.csv").write_text(stale, encoding="utf-8")
    body = _send(client, ["SHELF-1"], mode="location", overwrite=False)
    assert body["success"] is True
    assert (out / "slots_to_print.csv").read_text(encoding="utf-8") == stale


def test_a_slots_file_holding_only_its_header_isnt_written_again(client, out, sm, monkeypatch):
    _places(monkeypatch, [{"LocationID": "SHELF-1", "Name": "Shelf 1"}])
    slots = out / "slots_to_print.csv"
    slots.write_text("LocationID,Slot,Name,Cleaned_Name,QR_Code\n", encoding="utf-8")
    before = os.stat(slots).st_mtime_ns
    os.utime(slots, ns=(before - 10_000_000_000, before - 10_000_000_000))
    stamp = os.stat(slots).st_mtime_ns
    body = _send(client, ["SHELF-1"], mode="location")
    assert body["success"] is True
    assert body["msg"] == "Wrote 1 location label to labels_locations.csv."
    assert os.stat(slots).st_mtime_ns == stamp


# --- a file another program holds ------------------------------------------------

def _lock(monkeypatch, name, modes=("a",)):
    """Make `open` refuse `name` in the given modes, as a file P-touch holds."""
    real_open = builtins.open

    def _open(path, mode="r", *a, **k):
        if os.path.basename(str(path)) == name and any(m in mode for m in modes):
            raise PermissionError(13, "The process cannot access the file because it is being "
                                      "used by another process", str(path))
        return real_open(path, mode, *a, **k)
    monkeypatch.setattr(labels_csv, "open", _open, raising=False)


def test_append_checks_every_file_before_writing_any(client, out, sm, monkeypatch, logs):
    """Overwrite off: the slots file is held, so the locations file isn't added to
    either. The base added the place's row, then failed on the slots file, and the
    resend added it again."""
    _places(monkeypatch, [{"LocationID": "BOX-2", "Name": "Box 2", "Max Spools": "2"}])
    main = out / "labels_locations.csv"
    main.write_text("LocationID,Name,Cleaned_Name,QR_Code\nOLD,Old,Old,LOC:OLD\n", encoding="utf-8")
    (out / "slots_to_print.csv").write_text("LocationID,Slot,Name,Cleaned_Name,QR_Code\n", encoding="utf-8")
    _lock(monkeypatch, "slots_to_print.csv")
    body = _send(client, ["BOX-2"], mode="location", overwrite=False)
    assert body["success"] is False and body.get("locked") is True
    assert body["written"] == []
    assert main.read_text(encoding="utf-8") == "LocationID,Name,Cleaned_Name,QR_Code\nOLD,Old,Old,LOC:OLD\n"
    assert body["msg"] == ("slots_to_print.csv is locked: P-touch or another program has it open, so "
                           "no location labels were written. Close it there, then export again.")
    assert body["files"] == [{"name": "slots_to_print.csv", "written": False}]
    assert any(t[1] == "ERROR" and "slots_to_print.csv is locked" in t[0] for t in logs)


def test_append_to_a_file_that_isnt_there_yet_writes_its_header(client, out, sm):
    """Guard of the check: it never makes an empty file. (Red on the base only for
    its words.)"""
    _spool(sm, 57)
    body = _send(client, [57], overwrite=False)
    assert body["success"] is True
    assert body["msg"] == "Added 1 spool label to labels_spool.csv."
    rows = _rows(out / "labels_spool.csv")
    assert rows[0][:len(SPOOL_HEADER)] == SPOOL_HEADER and rows[1][0] == "57"


def _hold_at_replace(monkeypatch, name):
    """Make the overwrite's os.replace refuse `name`, as a file P-touch holds."""
    real_replace = os.replace

    def _replace(src, dst, *a, **k):
        if os.path.basename(str(dst)) == name:
            raise PermissionError(13, "held", str(dst))
        return real_replace(src, dst, *a, **k)
    monkeypatch.setattr(labels_csv.os, "replace", _replace)


HELD_SLOTS = ("slots_to_print.csv is locked: P-touch or another program has it open, so no "
              "location labels were written. Close it there, then export again.")


def test_overwrite_puts_back_the_file_written_before_a_held_one(client, out, sm, monkeypatch):
    """Overwrite on: the locations file was replaced, then the slots file was held. A
    kind is written all or none (Group 70's review, r1-2), so the locations file is put
    back byte for byte (Excel's BOM and line ends included), the labels stay queued with
    nothing of them in any file, and the words name only the file that was held. Its
    first version left the new locations file in place."""
    _places(monkeypatch, [{"LocationID": "BOX-2", "Name": "Box 2", "Max Spools": "2"}])
    main = out / "labels_locations.csv"
    old = b"\xef\xbb\xbfLocationID,Name,Cleaned_Name,QR_Code\r\nOLD,Old,Old,LOC:OLD\r\n"
    main.write_bytes(old)
    _hold_at_replace(monkeypatch, "slots_to_print.csv")
    body = _send(client, ["BOX-2"], mode="location")
    assert body["success"] is False and body["locked"] is True and body["written"] == []
    assert body["msg"] == HELD_SLOTS
    assert body["files"] == [{"name": "slots_to_print.csv", "written": False}]
    assert main.read_bytes() == old


def test_overwrite_takes_away_a_file_it_made_before_a_held_one(client, out, sm, monkeypatch):
    """The same, with no locations file before the send: the one it made goes."""
    _places(monkeypatch, [{"LocationID": "BOX-2", "Name": "Box 2", "Max Spools": "2"}])
    _hold_at_replace(monkeypatch, "slots_to_print.csv")
    body = _send(client, ["BOX-2"], mode="location")
    assert body["success"] is False and body["msg"] == HELD_SLOTS
    assert not (out / "labels_locations.csv").exists()


def test_append_puts_back_the_rows_it_added_when_the_next_file_fails(client, out, sm, monkeypatch, logs):
    """Overwrite off, a slots file that passed the check and then failed at its write
    (the disk, say): the locations file loses the row this send added, so the resend
    adds it once. The words name the file that failed (r1-3: they named the locations
    file for both)."""
    _places(monkeypatch, [{"LocationID": "BOX-2", "Name": "Box 2", "Max Spools": "2"}])
    main = out / "labels_locations.csv"
    old = "LocationID,Name,Cleaned_Name,QR_Code\nOLD,Old,Old,LOC:OLD\n"
    main.write_text(old, encoding="utf-8")
    (out / "slots_to_print.csv").write_text("LocationID,Slot,Name,Cleaned_Name,QR_Code\n", encoding="utf-8")
    real_write = labels_csv._write_label_csv

    def _write(path, *a, **k):
        if os.path.basename(str(path)) == "slots_to_print.csv":
            raise OSError(28, "No space left on device")
        return real_write(path, *a, **k)
    monkeypatch.setattr(labels_csv, "_write_label_csv", _write)
    body = _send(client, ["BOX-2"], mode="location", overwrite=False)
    assert body["success"] is False and "locked" not in body and body["written"] == []
    assert body["msg"] == ("Couldn't write slots_to_print.csv: [Errno 28] No space left on device. "
                           "No location labels were written, and they stay in the queue.")
    assert body["files"] == [{"name": "slots_to_print.csv", "written": False}]
    assert main.read_text(encoding="utf-8") == old
    assert any(t[1] == "ERROR" and "(slots_to_print.csv)" in t[0] for t in logs)


def test_a_file_fcc_couldnt_put_back_is_named_with_what_it_holds(client, out, sm, monkeypatch):
    """When the file written first can't be put back either, the words say it holds
    this send's labels now, and how to send again without doubling them."""
    _places(monkeypatch, [{"LocationID": "BOX-2", "Name": "Box 2", "Max Spools": "2"}])
    (out / "labels_locations.csv").write_text("LocationID,Name,Cleaned_Name,QR_Code\nOLD,Old,Old,LOC:OLD\n",
                                              encoding="utf-8")
    (out / "slots_to_print.csv").write_text("LocationID,Slot,Name,Cleaned_Name,QR_Code\n", encoding="utf-8")
    real_write = labels_csv._write_label_csv

    def _write(path, *a, **k):
        if os.path.basename(str(path)) == "slots_to_print.csv":
            raise OSError(28, "No space left on device")
        return real_write(path, *a, **k)
    monkeypatch.setattr(labels_csv, "_write_label_csv", _write)
    monkeypatch.setattr(labels_csv, "_put_back", lambda path, before: False)
    body = _send(client, ["BOX-2"], mode="location", overwrite=False)
    assert body["success"] is False and body["written"] == []
    assert body["msg"] == ("Couldn't write slots_to_print.csv: [Errno 28] No space left on device. "
                           "labels_locations.csv was written before slots_to_print.csv, and FCC couldn't "
                           "put it back as it was, so it holds these location labels now. They stay in the "
                           "queue: take their rows out of labels_locations.csv before sending again, or it "
                           "will hold them twice.")
    assert body["files"] == [{"name": "slots_to_print.csv", "written": False},
                             {"name": "labels_locations.csv", "written": True}]


# --- a file that holds nothing, or Excel's BOM (Group 70's review, r1-1) ----------

def test_append_under_a_bom_header_fills_each_column(client, out, sm):
    """A labels file Excel saved has a BOM before its first name: the header was read
    as "\\ufeffID", and every row added under it went out with its ID blank (no QR)."""
    _spool(sm, 57)
    main = out / "labels_spool.csv"
    main.write_bytes(("﻿" + ",".join(SPOOL_HEADER) + "\r\n").encode("utf-8"))
    body = _send(client, [57], overwrite=False)
    assert body["success"] is True
    rows = _rows(main)
    assert rows[1][SPOOL_HEADER.index("ID")] == "57"
    assert rows[1][SPOOL_HEADER.index("QR_Code")] == "ID:57"


def test_append_to_a_file_that_holds_nothing_writes_its_header(client, out, sm):
    """A labels file emptied by hand (blank lines, or only a BOM) gets its header, so
    P-touch never reads the first label as the field names."""
    _spool(sm, 57)
    main = out / "labels_spool.csv"
    main.write_bytes(b"\xef\xbb\xbf\r\n\r\n")
    body = _send(client, [57], overwrite=False)
    assert body["success"] is True
    rows = [r for r in _rows(main) if r]
    assert rows[0][:len(SPOOL_HEADER)] == SPOOL_HEADER and rows[1][0] == "57"


def test_a_held_slots_file_doesnt_stop_an_overwrite_with_no_slots(client, out, sm, monkeypatch):
    _places(monkeypatch, [{"LocationID": "SHELF-1", "Name": "Shelf 1"}])
    (out / "slots_to_print.csv").write_text(
        "LocationID,Slot,Name,Cleaned_Name,QR_Code\nBOX-2,Slot 1,B,B,LOC:BOX-2:SLOT:1\n", encoding="utf-8")
    real_replace = os.replace

    def _replace(src, dst, *a, **k):
        if os.path.basename(str(dst)) == "slots_to_print.csv":
            raise PermissionError(13, "held", str(dst))
        return real_replace(src, dst, *a, **k)
    monkeypatch.setattr(labels_csv.os, "replace", _replace)
    body = _send(client, ["SHELF-1"], mode="location")
    assert body["success"] is True and body["written"] == ["SHELF-1"]
    assert body["msg"] == ("Wrote 1 location label to labels_locations.csv. slots_to_print.csv is "
                           "open in another program, so it still holds an earlier send's slot labels.")
    assert {"name": "slots_to_print.csv", "written": False, "emptied": False} in body["files"]
