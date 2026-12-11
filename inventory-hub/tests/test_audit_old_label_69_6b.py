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


def two_spools_one_row(env, **extra):
    """Two spools of the filament the old sheet's row names, #57 (with `extra`) and #58,
    both at LR-MDB-1: the row's link opens the legacy picker (resolve_scan's ambiguous
    answer). In dev's copy of Derek's data 36 of the 135 legacy numbers have two or more
    spools (2026-12-09)."""
    old_label_spool(env, 57, **extra)
    filament = {"id": 7, "name": "Red", "material": "PLA", "color_hex": "72071C", "external_id": "120",
                "vendor": {"id": 1, "name": "Some Brand"}, "extra": {}}
    env["fake"].add("spool", 58, {}, location="LR-MDB-1", remaining_weight=300.0, used_weight=700.0,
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


# --- an old label whose row has several spools: the legacy picker's pick --------------------
# Claude's check of the group (2026-12-10): the link opens the legacy picker, and its pick
# came back as a typed ID: (Group 61's rule: a pick from the list is no label scan), so the
# audit said "no label read" of a spool found by its old label. The ambiguous answer now says
# the scan was a scanner's read of an old label (`old_label`), and the page sends the pick
# with source "old_label" (inv_cmd.js), which reads no label and says how the spool was found.

def test_an_old_labels_row_with_two_spools_marks_its_picker(env):
    """RED on f0825ee1: the ambiguous answer had no `old_label`."""
    two_spools_one_row(env)
    start(env, "LR-MDB-1")
    answer = scan_answer(LINK, source="barcode")
    assert answer["type"] == "ambiguous"
    assert sorted(c["id"] for c in answer["candidates"]) == [57, 58]
    assert answer["old_label"] is True
    assert scan_answer(LINK, source="keyboard")["old_label"] is False      # typed or pasted: typing
    assert scan_answer("LEG:120", source="barcode")["old_label"] is False   # no LEG: label exists
    assert env["fake"].patches == []


@pytest.mark.parametrize("status", [True, False, None], ids=["flagged", "confirmed", "no-status"])
def test_the_pick_after_an_old_label_is_said_so_and_writes_nothing(env, status):
    """RED on f0825ee1: "Found #57, no label read"."""
    two_spools_one_row(env, **({} if status is None else {"needs_label_print": status}))
    start(env, "LR-MDB-1")
    answer = scan_answer("ID:57", source="old_label")
    assert answer["heard"].startswith("Found #57 by its old label"), answer["heard"]
    assert found_by(57) == logic.AUDIT_FOUND_BY_OLD_LABEL
    row = panel_row(57)
    assert row["old_label"] is True and row["label_read"] is False
    assert env["fake"].patches == []


def test_a_real_label_read_after_the_pick_wins(env):
    two_spools_one_row(env)
    start(env, "LR-MDB-1")
    scan_answer("ID:57", source="old_label")
    scan_answer("ID:57", source="barcode")
    row = panel_row(57)
    assert row["label_read"] is True and row["old_label"] is False


def test_the_picks_source_is_never_a_label_read(env):
    """A pin: outside an audit too, so a flagged spool picked after its old label keeps its
    flag (only a scanner's ID: read is a label read, routes_scan._is_label_read)."""
    import routes_scan
    assert routes_scan._is_label_read("old_label", "ID:57") is False
    two_spools_one_row(env, needs_label_print=True)
    scan_answer("ID:57", source="old_label", ask=False)
    assert env["fake"].patches == []
