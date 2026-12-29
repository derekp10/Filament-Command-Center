"""Group 67.7: Merge Filament's page half, hermetic. Its route is pinned offline by
tests/test_filament_merge.py; nothing drove the page.

On the shared filament-window harness (tests/edit_filament_harness.py: the REAL
modals_details.html and modules in `isolated_page`, a fetch stub, so it runs under
--offline): the filament window's Merge… opens the picker with the source's spool
count, a target picked by its #id goes on to the MERGE question, Merge forever posts
the merge, toasts and closes the windows, and a merge that stopped part-way says which
spools moved and which didn't, on the question and in a 7 s toast (Group 67.5's
words), its buttons answering again and the keyboard on Cancel.
"""
from __future__ import annotations

import pytest

from edit_filament_harness import errors, filament, load

VENDOR = {"id": 4, "name": "Prusament", "empty_spool_weight": 193}
FIL = filament(id=12, name="Galaxy Black", vendor=VENDOR)
TGT = filament(id=13, name="Jet Black", vendor=VENDOR)
S57 = {"id": 57, "remaining_weight": 800, "location": "SHELF-1", "filament": {"id": 12}, "extra": {}}
S58 = {"id": 58, "remaining_weight": 0, "location": "", "archived": True, "filament": {"id": 12}, "extra": {}}
MERGE_URL = "/api/filament/12/merge_into/13"


@pytest.fixture
def win(isolated_page):
    page = load(isolated_page, {"/api/filament_details": FIL, "/api/spools_by_filament": [S57, S58],
                                "/api/filaments": {"success": True, "filaments": [FIL, TGT]}},
                extra_modules=("ui_builder.js",))
    page.evaluate("() => { modals.filamentModal = new bootstrap.Modal(document.getElementById('filamentModal')); }")
    page.evaluate("() => openFilamentDetails(12)")
    page.wait_for_function("() => document.getElementById('filamentModal').classList.contains('show')")
    page.wait_for_timeout(80)
    return page


def _overlay(page, oid):
    return page.evaluate("(id) => { const o = window.getOverlay && window.getOverlay(id); "
                         "return o ? o.element.textContent.replace(/\\s+/g, ' ').trim() : null; }", oid)


def _toasts(page):
    return page.evaluate("() => Array.from(document.querySelectorAll('#toast-container .toast-msg'))"
                         ".map((t) => t.innerText)")


def _to_question(page):
    """Merge… → the picker → #13 → Continue → the MERGE question."""
    page.evaluate("() => { document.getElementById('fil-detail-id').innerText = '12'; }")
    page.locator("#btn-fil-merge").evaluate("(b) => b.click()")
    page.wait_for_function("() => !!(window.getOverlay && window.getOverlay('fcc-merge-filament-overlay'))")
    picker = _overlay(page, "fcc-merge-filament-overlay")
    page.locator("#fcc-merge-target-input").fill("#13")
    page.locator("#fcc-merge-continue").click()
    page.wait_for_function("() => !!(window.getOverlay && window.getOverlay('fcc-merge-confirm-overlay'))")
    return picker


def _merge(page, answer):
    page.evaluate("(a) => { window.__answers['POST /api/filament/12/merge_into/13'] = a; }", answer)
    page.locator("#fcc-merge-confirm-input").fill("MERGE")
    page.locator("#fcc-merge-confirm-go").click()
    page.wait_for_timeout(150)


def test_the_picker_names_the_source_and_its_spools(win):
    picker = _to_question(win)
    assert "Moves every spool of #12 — Prusament PLA Galaxy Black (2 spools, archived ones too)" in picker, picker
    assert _overlay(win, "fcc-merge-filament-overlay") is None, "the picker closes for the question"
    question = _overlay(win, "fcc-merge-confirm-overlay")
    assert "2 spools (including archived) will move from" in question, question
    assert "#13 — Prusament PLA Jet Black" in question, question
    assert errors(win) == []


def test_a_target_that_isnt_listed_is_said_on_the_picker(win):
    win.evaluate("() => { document.getElementById('fil-detail-id').innerText = '12'; }")
    win.locator("#btn-fil-merge").evaluate("(b) => b.click()")
    win.wait_for_function("() => !!(window.getOverlay && window.getOverlay('fcc-merge-filament-overlay'))")
    win.locator("#fcc-merge-target-input").fill("#99")
    win.locator("#fcc-merge-continue").click()
    assert win.locator("#fcc-merge-target-err").inner_text() == "Pick a filament from the list, or type its number, like #42."
    assert _overlay(win, "fcc-merge-confirm-overlay") is None


def test_merge_forever_waits_for_the_word(win):
    _to_question(win)
    win.locator("#fcc-merge-confirm-input").fill("merge it")
    win.locator("#fcc-merge-confirm-go").click()
    assert win.locator("#fcc-merge-confirm-err").inner_text() == "Type MERGE exactly to confirm."
    assert not [p for p in win.evaluate("window.__posts") if p["url"] == MERGE_URL]


def test_a_merge_posts_toasts_and_closes_the_windows(win):
    _to_question(win)
    _merge(win, {"success": True, "reparented_spool_ids": [57, 58]})
    assert [p["url"] for p in win.evaluate("window.__posts") if p["url"] == MERGE_URL] == [MERGE_URL]
    assert ("Merged #12 — Prusament PLA Galaxy Black → #13 — Prusament PLA Jet Black (2 spools moved)"
            in _toasts(win)), _toasts(win)
    assert _overlay(win, "fcc-merge-confirm-overlay") is None
    assert not win.evaluate("() => document.getElementById('filamentModal').classList.contains('show')")
    assert errors(win) == []


def test_a_merge_that_stopped_part_way_says_which_moved_and_which_didnt(win):
    """Group 67.5's words. RED on 508843bc: it said only "Merge failed: Some spools could
    not be re-parented; source filament left in place."."""
    _to_question(win)
    _merge(win, {"__status": 502, "__body": {
        "success": False, "error": "Some spools could not be re-parented; source filament left in place.",
        "reparented_spool_ids": [57],
        "spool_errors": [{"spool_id": 58, "error": "Spoolman refused it: database is locked"}]}})
    words = ("Merge stopped part-way: moved spool #57 to filament #13, but couldn't move spool #58 "
             "(Spoolman refused it: database is locked). Filament #12 is kept: Merge again moves the rest.")
    assert win.locator("#fcc-merge-confirm-err").inner_text() == words
    assert words in _toasts(win), _toasts(win)
    assert win.evaluate("() => document.activeElement && document.activeElement.id") == "fcc-merge-confirm-cancel"
    assert win.locator("#fcc-merge-confirm-go").is_enabled(), "Merge forever answers again"
    assert _overlay(win, "fcc-merge-confirm-overlay"), "the question stays up"
    assert errors(win) == []


def test_a_merge_that_moved_nothing_says_so(win):
    """RED on 508843bc: "Merge failed: Some spools could not be re-parented; source
    filament left in place.", naming no spool."""
    _to_question(win)
    _merge(win, {"__status": 502, "__body": {
        "success": False, "error": "Some spools could not be re-parented; source filament left in place.",
        "reparented_spool_ids": [],
        "spool_errors": [{"spool_id": 57, "error": "Spoolman refused it: database is locked"},
                         {"spool_id": 58, "error": "Spoolman refused it: database is locked"}]}})
    assert win.locator("#fcc-merge-confirm-err").inner_text() == (
        "Merge stopped: couldn't move spools #57 and #58 (Spoolman refused it: database is locked), so nothing "
        "was moved. Filament #12 is kept: Merge again to try again.")
