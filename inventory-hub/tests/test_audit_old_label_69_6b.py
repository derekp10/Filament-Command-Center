"""Group 69.6b: a spool an audit finds by a scanner's read of its OLD label says so.

Derek's call 2 (2026-12-09), (c): "Say it, write nothing." And the question's premise
was wrong: "NO QR CODES EXIST WITH LEG:! ... Legacy QR codes will have a QR that links
to the old google Sheet Link, which contains the legacy ID in the link, because it links
to a row in the sheet, the RowID and the ID are the same". So an old label is a link to
a row of the old sheet (logic.sheet_link_row, resolve_scan's link branch's `range=`
test), read by a scanner; a typed LEG: is FCC's own shortcut, read as typing.

Such a find is its own kind (`found_by` "old_label", the panel row's `old_label`), said
"Found #57 by its old label" in the find's line and `heard`, never "no label read" and
never a label read: nothing is written, whatever the spool's label status. A real ID:
label read of the spool, before or after, wins.

On the real routes over tests/spoolman_extra_fake.SpoolmanHTTPFake. RED on e3b293a7
unless a test says it pins what was already right. The panel's words are
test_audit_old_label_69_6b_js.py.
"""
from __future__ import annotations

import pytest

import app as app_module
import logic
from test_audit_session_58 import _wire, env, log_text, scan_answer, session, start  # noqa: F401  (env: the fixture)

LINK = "https://docs.google.com/spreadsheets/d/1AbCdEf/edit#gid=0&range=120:120"


def old_label_spool(env, sid=57, legacy="120", **extra):
    """A spool at LR-MDB-1 whose filament carries the old sheet's row: its old label's
    link finds it, as resolve_scan reads one (the filament's legacy id)."""
    filament = {"id": 7, "name": "Red", "material": "PLA", "color_hex": "72071C", "external_id": legacy,
                "vendor": {"id": 1, "name": "Some Brand"}, "extra": {}}
    env["fake"].add("filament", 7, {}, name="Red", material="PLA", color_hex="72071C", external_id=legacy)
    env["fake"].add("spool", sid, _wire(extra), location="LR-MDB-1", remaining_weight=500.0, used_weight=100.0,
                    initial_weight=1000.0, archived=False, filament=filament)


def panel_row(sid):
    body = app_module.app.test_client().get("/api/audit_session").get_json()
    return next(r for key in ("expected", "rogue", "trail") for r in body[key] if r["id"] == sid)


def found_by(sid):
    return (session().get("found_by") or {}).get(str(sid))


def test_a_scanners_read_of_an_old_label_is_said_so_and_writes_nothing(env):
    old_label_spool(env)
    start(env, "LR-MDB-1")
    answer = scan_answer(LINK, source="barcode")
    assert answer["heard"] == "Found #57 by its old label (All found!)"
    assert "✅ Found #57 by its old label (All found!)" in log_text(env)
    assert found_by(57) == logic.AUDIT_FOUND_BY_OLD_LABEL
    row = panel_row(57)
    assert row["old_label"] is True and row["label_read"] is False and row["found"] is True
    assert env["fake"].patches == []


@pytest.mark.parametrize("status", [True, False, None], ids=["flagged", "confirmed", "no-status"])
def test_it_never_touches_the_label_status(env, status):
    extra = {} if status is None else {"needs_label_print": status}
    old_label_spool(env, **extra)
    start(env, "LR-MDB-1")
    scan_answer(LINK, source="barcode")
    assert env["fake"].patches == []
    assert panel_row(57)["label_status"] is status


def test_a_typed_leg_shortcut_is_no_old_label(env):
    """A pin: LEG: is FCC's own shortcut, typed; it finds the spool with no label read."""
    old_label_spool(env)
    start(env, "LR-MDB-1")
    answer = scan_answer("LEG:120", source="keyboard")
    assert answer["heard"] == "Found #57, no label read (All found!)"
    assert found_by(57) == logic.AUDIT_FOUND_NO_LABEL and panel_row(57)["old_label"] is False


def test_leg_from_a_scanner_is_no_old_label_either(env):
    """No LEG: label exists (Derek): one that came from a scanner is read as any other
    find with no label read."""
    old_label_spool(env)
    start(env, "LR-MDB-1")
    answer = scan_answer("LEG:120", source="barcode")
    assert answer["heard"] == "Found #57, no label read (All found!)"
    assert panel_row(57)["old_label"] is False


def test_a_typed_link_is_no_old_label(env):
    """A pin: a link typed or pasted is typing."""
    old_label_spool(env)
    start(env, "LR-MDB-1")
    answer = scan_answer(LINK, source="keyboard")
    assert answer["heard"] == "Found #57, no label read (All found!)"
    assert panel_row(57)["old_label"] is False


def test_a_real_label_read_after_it_wins(env):
    old_label_spool(env)
    start(env, "LR-MDB-1")
    scan_answer(LINK, source="barcode")
    scan_answer("ID:57", source="barcode")
    row = panel_row(57)
    assert row["label_read"] is True and row["old_label"] is False


def test_an_old_label_read_after_a_real_one_never_takes_it_back(env):
    old_label_spool(env)
    start(env, "LR-MDB-1")
    scan_answer("ID:57", source="barcode")
    scan_answer(LINK, source="barcode")
    row = panel_row(57)
    assert row["label_read"] is True and row["old_label"] is False


@pytest.mark.parametrize("text, row", [
    (LINK, "120"),
    ("https://docs.google.com/spreadsheets/d/1AbCdEf/edit#gid=0&range%3D121", "121"),
    ("docs.google.com/spreadsheets/d/x/edit?range=7", "7"),
    ("https://docs.google.com/spreadsheets/d/1AbCdEf/edit#gid=0", None),
    ("https://prusament.com/spool/17705/5b1d2fbe8f/?range=4", None),
    ("LEG:120", None),
    ("LEGACY:120", None),
    ("ID:57", None),
    ("120", None),
])
def test_the_one_test_of_an_old_label(text, row):
    assert logic.sheet_link_row(text) == row


def test_it_matches_what_the_scan_path_reads():
    """resolve_scan reads the same row from the same link (its link branch's `range=`)."""
    seen = []
    original = logic._resolve_legacy_spool_lookup
    try:
        logic._resolve_legacy_spool_lookup = lambda key: seen.append(key) or {"type": "spool", "id": 57}
        assert logic.resolve_scan(LINK) == {"type": "spool", "id": 57}
    finally:
        logic._resolve_legacy_spool_lookup = original
    assert seen == [logic.sheet_link_row(LINK)]
