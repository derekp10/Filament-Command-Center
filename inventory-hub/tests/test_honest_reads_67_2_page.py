"""Group 67.2, the page half: a filament's spool list FCC couldn't read says
"couldn't read", never "No spools found" (the task file's C5; Group 52's rule).

  - The filament window read a failed list as "No spools found." with a count of 0.
    Now the rows a good read drew stay (a fresh open has none, and draws none), a
    notice above them says why, and the count keeps its last number with a "?" and
    a dashed edge, its tooltip saying why. A good read takes the notice down.
  - Delete this filament… counted 0 on a failed read, so its warning lost its "will
    also delete N spools" line and its last step asked for the filament's number
    instead of CONFIRM; its catch fell back to the window's count (the toggle's,
    archived spools left out). Now it doesn't open without a count, and its warning
    names the archived spools it will delete too (C4).
  - Merge… counted 0 the same way, and a filament list it couldn't read said "No
    other filaments exist to merge into."; now neither opens it.
  - A label field's change marks the filament's spools' labels out of date; a
    failure to (a list FCC couldn't read, a refused write, no answer) was dropped
    unseen, and is said now (7 s).
  - The 📡 pill's list read /api/logs with no catch: with FCC not answering, a
    tap opened nothing and said nothing.

Hermetic, on the shared filament-window harness (tests/edit_filament_harness.py:
the REAL modals_details.html and modules in `isolated_page`, a fetch stub). Red on
dev c35c9f17 (git archive) for the reason each case names.
"""
from __future__ import annotations

import pytest

from edit_filament_harness import errors, filament, load, open_form, save

LOCKED = {"read_ok": False, "why": "Spoolman didn't answer in time.",
          "error": "Couldn't read filament #12's spools: Spoolman didn't answer in time."}
FIL = filament(id=12, name="Galaxy Black", vendor={"id": 4, "name": "Prusament", "empty_spool_weight": 193})
S57 = {"id": 57, "remaining_weight": 800, "location": "SHELF-1", "filament": {"id": 12}, "extra": {}}
S58 = {"id": 58, "remaining_weight": 0, "location": "", "archived": True, "filament": {"id": 12}, "extra": {}}


@pytest.fixture
def win(isolated_page):
    # ui_builder.js: a spool row's 🖨️ names its spool through SpoolCardBuilder.jsArg.
    page = load(isolated_page, {"/api/filament_details": FIL, "/api/spools_by_filament": [S57]},
                extra_modules=("ui_builder.js",))
    page.evaluate("() => { modals.filamentModal = new bootstrap.Modal(document.getElementById('filamentModal')); }")
    return page


def _open(page, silent=False):
    before = page.evaluate("() => window.__fetches.filter((f) => f.url.startsWith('/api/spools_by_filament')).length")
    page.evaluate("(s) => openFilamentDetails(12, s)", silent)
    page.wait_for_function("(n) => window.__fetches.filter((f) => f.url.startsWith('/api/spools_by_filament')).length > n",
                           arg=before)
    page.wait_for_timeout(80)
    return page


def _answer(page, value):
    page.evaluate("(v) => { window.__answers['/api/spools_by_filament'] = v; }", value)


def _window(page):
    return page.evaluate("""() => {
        const n = document.getElementById('fil-spools-read-notice');
        const b = document.getElementById('fil-spool-count');
        const list = document.getElementById('fil-spools-list');
        return {
            shown: document.getElementById('filamentModal').classList.contains('show'),
            notice: n && n.style.display !== 'none' ? n.textContent : null,
            count: b.textContent, read: b.dataset.read || null, tip: b.title || '',
            rows: list.querySelectorAll('.list-group-item').length,
            list: list.textContent,
        };
    }""")


def _toasts(page):
    return page.evaluate("() => Array.from(document.querySelectorAll('#toast-container .toast-msg'))"
                         ".map((t) => t.innerText)")


# ---------------------------------------------------------------------------
# The filament window
# ---------------------------------------------------------------------------

def test_a_first_read_that_fails_says_so_and_never_no_spools_found(win):
    """RED on dev: "No spools found." with a count of 0."""
    _answer(win, {"__status": 502, "__body": LOCKED})
    w = _window(_open(win))
    assert w["shown"]
    assert w["notice"] == ("⚠️ This filament's spools couldn't be read just now: Spoolman didn't answer in "
                           "time. FCC tries again every few seconds."), w
    assert "No spools found" not in w["list"] and w["rows"] == 0
    assert w["count"] == "?" and w["read"] == "failed" and "couldn't be read" in w["tip"], w
    assert errors(win) == []


def test_a_refresh_that_fails_keeps_the_rows_and_marks_the_count(win):
    """RED on dev: the rows went and the window said "No spools found." (count 0)."""
    _answer(win, [S57, S58])
    w = _window(_open(win))
    assert w["rows"] == 2 and w["count"] == "2" and w["notice"] is None and w["read"] is None
    _answer(win, {"__status": 502, "__body": LOCKED})
    w = _window(_open(win, silent=True))
    assert w["rows"] == 2, "a refresh that fails keeps the rows a good read drew"
    assert w["notice"].endswith("These are from the last answer. FCC tries again every few seconds."), w
    assert w["count"] == "2?" and w["read"] == "failed" and "2 is the count from the last answer" in w["tip"], w
    _answer(win, [S57, S58])
    w = _window(_open(win, silent=True))
    assert w["notice"] is None and w["count"] == "2" and w["read"] is None and w["tip"] == "", w


def test_fcc_not_answering_reads_as_couldnt_read_too(win):
    _answer(win, [S57])
    _open(win)
    _answer(win, "__reject__")
    w = _window(_open(win, silent=True))
    assert w["rows"] == 1 and w["count"] == "1?"
    assert w["notice"].startswith("⚠️ This filament's spools couldn't be read just now: FCC didn't answer."), w


def test_a_read_of_the_other_toggle_keeps_nothing_of_this_one(win):
    """The rows on screen are the toggle's last answer; a failed read for the other
    toggle has no rows to keep, so it draws none rather than the wrong list."""
    _answer(win, [S57])
    _open(win)
    _answer(win, {"__status": 502, "__body": LOCKED})
    win.evaluate("() => { document.getElementById('toggle-show-archived').checked = true; }")
    w = _window(_open(win, silent=True))
    assert w["rows"] == 0 and w["count"] == "?" and "These are from the last answer" not in w["notice"], w


# ---------------------------------------------------------------------------
# Delete this filament… and Merge…
# ---------------------------------------------------------------------------

def _press(page, button_id):
    page.evaluate("() => { document.getElementById('fil-detail-id').innerText = '12'; }")
    page.locator(f"#{button_id}").evaluate("(b) => b.click()")
    page.wait_for_timeout(120)


def _overlay(page, oid):
    return page.evaluate("(id) => { const o = window.getOverlay && window.getOverlay(id); "
                         "return o ? o.element.textContent : null; }", oid)


@pytest.mark.parametrize("answer", [{"__status": 502, "__body": LOCKED}, "__reject__"], ids=["502", "no_answer"])
def test_delete_doesnt_open_without_a_count(win, answer):
    """RED on dev: it opened with no cascade warning, asking for the filament's
    number instead of CONFIRM (or fell back to the window's count)."""
    _answer(win, answer)
    _press(win, "btn-fil-delete")
    assert _overlay(win, "fcc-filament-delete-overlay") is None
    assert "Couldn't count #12's spools, so nothing was deleted. Try again in a moment." in _toasts(win)
    assert not [p for p in win.evaluate("window.__posts") if p["method"] == "DELETE"]


def test_delete_names_the_archived_spools_it_deletes_too(win):
    """C4: the server deletes archived spools with the others now, so the warning
    says how many of its count are archived."""
    _answer(win, [S57, S58])
    _press(win, "btn-fil-delete")
    text = _overlay(win, "fcc-filament-delete-overlay")
    assert text and "This filament has 2 spools, 1 of them archived." in text, text


@pytest.mark.parametrize("answer", [{"__status": 502, "__body": LOCKED}, "__reject__"], ids=["502", "no_answer"])
def test_merge_doesnt_open_without_a_count(win, answer):
    """RED on dev: it opened with a count of 0."""
    win.evaluate("(f) => { window.__answers['/api/filaments'] = {success: true, filaments: [f, "
                 "Object.assign({}, f, {id: 13, name: 'Jet Black'})]}; }", FIL)
    _answer(win, answer)
    _press(win, "btn-fil-merge")
    assert _overlay(win, "fcc-merge-filament-overlay") is None
    assert "Couldn't count #12's spools, so nothing was merged. Try again in a moment." in _toasts(win)


def test_merge_doesnt_open_without_the_filament_list(win):
    """RED on dev: "No other filaments exist to merge into."."""
    win.evaluate("() => { window.__answers['/api/filaments'] = {success: false, filaments: []}; }")
    _answer(win, [S57])
    _press(win, "btn-fil-merge")
    assert _overlay(win, "fcc-merge-filament-overlay") is None
    toasts = _toasts(win)
    assert "Couldn't read the filament list, so nothing was merged. Try again in a moment." in toasts, toasts
    assert not any("No other filaments exist" in t for t in toasts)


# ---------------------------------------------------------------------------
# A label field's change: what it couldn't mark is said
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("answer, said", [
    ({"success": False, "msg": "Filament #7 was saved, but FCC couldn't list its spools to mark their labels "
                               "for a reprint: Spoolman didn't answer in time.", "flagged": [], "errors": []},
     "Filament #7 was saved, but FCC couldn't list its spools to mark their labels for a reprint: "
     "Spoolman didn't answer in time."),
    ({"success": True, "flagged": [5], "errors": [{"id": 9, "error": "HTTP 500: x"}]},
     "Couldn't mark #9 as needing a new label: Spoolman refused the change."),
    ("__reject__",
     "Filament #7 was saved, but FCC didn't answer when it marked its spools' labels for a reprint."),
    # The review of Group 67 (A5): each spool's own words. RED on ae9e6595: "Spoolman refused
    # the change." of every one, a mark that may have landed included.
    ({"success": True, "flagged": [], "errors": [
        {"id": 9, "error": "x", "words": "Spoolman refused it: database is locked.", "may_have_saved": False},
        {"id": 10, "error": "x", "words": "Spoolman refused it: database is locked.", "may_have_saved": False}]},
     "Couldn't mark #9, #10 as needing a new label: Spoolman refused it: database is locked."),
    ({"success": True, "flagged": [], "errors": [
        {"id": 9, "error": "x", "words": "Spoolman didn't answer in time.", "may_have_saved": True}]},
     "FCC couldn't tell whether #9 was marked as needing a new label: Spoolman didn't answer in time."),
], ids=["list_unread", "a_spool_refused", "no_answer", "in_words", "answer_lost"])
def test_a_label_field_change_says_what_it_couldnt_mark(isolated_page, answer, said):
    """RED on dev: each was dropped (`.catch(() => {})`, and only `flagged` read)."""
    page = load(isolated_page, {"/api/filament/7/flag_spool_labels": answer})
    open_form(page, filament())
    page.locator("#editfil-name").fill("Crimson")
    save(page)
    page.wait_for_timeout(150)
    assert said in _toasts(page), _toasts(page)


# ---------------------------------------------------------------------------
# The 📡 pill's list
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("answer", ["__reject__", {"__status": 500, "__body": {"error": "x"}}], ids=["no_answer", "500"])
def test_the_log_pill_says_when_fcc_didnt_answer(isolated_page, answer):
    """RED on dev: no catch, so a tap opened nothing and said nothing."""
    page = load(isolated_page, {"/api/logs": answer})
    page.evaluate("() => window.openLogPillOverlay()")
    page.wait_for_timeout(120)
    assert page.evaluate("() => !!(window.getOverlay && window.getOverlay('fcc-log-pill-overlay'))") is False
    assert ("FCC didn't answer, so the Activity Log couldn't be shown. Try again in a moment."
            in _toasts(page)), _toasts(page)
    assert errors(page) == []


# ---------------------------------------------------------------------------
# Review of Group 67.1 (doors-F3): the filament window's refresh
# ---------------------------------------------------------------------------

def test_a_filament_the_refresh_cant_read_is_said_once_not_at_every_heartbeat(win):
    """The window refreshes its filament at every heartbeat (silently). A filament FCC
    couldn't read raised the same 7 s error toast each time, as long as the window
    stayed open; the spool window says an answer the same as the last only once.
    RED on 508843bc: three toasts."""
    _open(win)
    gone = "Couldn't read filament #12 from Spoolman. Try again in a moment."
    win.evaluate("(g) => { window.__answers['/api/filament_details'] = {__status: 502, __body: {error: g}}; }", gone)
    for _ in range(3):
        n = win.evaluate("() => window.__fetches.filter((f) => f.url.startsWith('/api/filament_details')).length")
        win.evaluate("() => openFilamentDetails(12, true)")
        win.wait_for_function("(n) => window.__fetches.filter((f) => f.url.startsWith('/api/filament_details'))"
                              ".length > n", arg=n)
        win.wait_for_timeout(80)
    assert _toasts(win).count(gone) == 1, _toasts(win)
    other = "There is no filament #12 in Spoolman."
    win.evaluate("(g) => { window.__answers['/api/filament_details'] = {__status: 404, __body: {error: g}}; }", other)
    win.evaluate("() => openFilamentDetails(12, true)")
    win.wait_for_timeout(150)
    assert _toasts(win).count(other) == 1, "a different answer is said"
    assert errors(win) == []
