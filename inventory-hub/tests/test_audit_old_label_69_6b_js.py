"""Group 69.6b's page half: the audit panel says a spool was found by its old label.

Hermetic, so it runs under --offline: test_audit_no_label_58_js's `live` page (the real
overlay_mount.js, inv_core.js, inv_cmd.js, the real scan accumulator and global.css),
every request through the REAL routes on the real session over the fake Spoolman. The
scan is a scanner's read of an old label, a link to a row of the old sheet (Derek,
2026-12-09: "Legacy QR codes will have a QR that links to the old google Sheet Link").

Derek's call 2, (c): the Last found box says "#57 was found by its old label: it has
no FCC label yet" (or ", not its FCC label" for a spool whose FCC label is confirmed),
and the tile "found by its old label", where both said no label was read.

RED on e3b293a7 unless a test says it pins what was already right.
"""
from __future__ import annotations

from test_audit_no_label_58_js import audit, begin, live, page61, scanned, strip_says, tile_says  # noqa: F401
from test_audit_old_label_69_6b import LINK, old_label_spool, two_spools_one_row
from test_audit_session_58 import env, session  # noqa: F401  (env: the fixture)


def test_the_last_found_box_and_the_tile_say_its_old_label_was_read(live, env):
    old_label_spool(env)
    begin(live, env)
    scanned(live, LINK, source="barcode")
    strip_says(live, "#57 was found by its old label: it has no FCC label yet")
    tile_says(live, 57, "✅ found by its old label")
    assert "no label read" not in live.text_content(".fcc-audit-tile-cell:has(> [data-audit-tile='57'])")
    assert env["fake"].patches == []


def test_a_confirmed_fcc_label_is_said_as_not_read(live, env):
    old_label_spool(env, needs_label_print=False)
    begin(live, env)
    scanned(live, LINK, source="barcode")
    strip_says(live, "#57 was found by its old label, not its FCC label")


def test_a_flag_still_says_it_needs_a_new_label(live, env):
    """A pin: the flag's own words come first, as for any find."""
    old_label_spool(env, needs_label_print=True)
    begin(live, env)
    scanned(live, LINK, source="barcode")
    strip_says(live, "#57 is still flagged for a new label")
    tile_says(live, 57, "✅ found by its old label")


def test_a_typed_link_still_reads_no_label_read(live, env):
    """A pin."""
    old_label_spool(env)
    begin(live, env)
    scanned(live, LINK, source="keyboard")
    strip_says(live, "No label was read for #57")
    tile_says(live, 57, "✅ found, no label read")


def test_the_legacy_pickers_pick_after_an_old_label_says_so(live, env):
    """When the old sheet's row has several spools, the link opens the legacy picker over the
    panel, and its pick was said as "no label read" (Claude's check of the group, 2026-12-10).
    RED on f0825ee1."""
    two_spools_one_row(env)
    begin(live, env)
    scanned(live, LINK, source="barcode")
    live.wait_for_selector("#fcc-legacy-picker-overlay")
    live.select_option("#fcc-legacy-picker-sel", "57")
    live.click("#fcc-legacy-picker-use")
    strip_says(live, "#57 was found by its old label: it has no FCC label yet")
    tile_says(live, 57, "✅ found by its old label")
    assert env["fake"].patches == []


def test_a_typed_links_pick_still_reads_no_label_read(live, env):
    """A pin: a link typed or pasted is typing, and so is its pick."""
    two_spools_one_row(env)
    begin(live, env)
    scanned(live, LINK, source="keyboard")
    live.wait_for_selector("#fcc-legacy-picker-overlay")
    live.select_option("#fcc-legacy-picker-sel", "57")
    live.click("#fcc-legacy-picker-use")
    strip_says(live, "No label was read for #57")
