"""Group 66.10, call 1 (Derek, 2026-12-05): the dashboard's matched Prusament scan offers the
total's correction with the used-weight rule (c).

A scanned Prusament QR that matches a spool opens the matched window, whose "Update spool
weights" corrected the total keeping the spool's used grams, always. Derek: "I do like the
idea of updating from the dashboard too", and a spool assumed at 1000 g must not have its
used grams rewritten unasked. Now the window shows both choices under the total, "Keep 300
g used: 765 g left" / "Keep 700 g left: 365 g used", starting on the one the server chose
(the grams left when FCC weighed the spool, else the used grams) and saying why, a choice
that can't be made greyed out with its reason; Update sends the choice (`keep`) and what the
window showed (`expected`), and a spool that changed since is said, nothing more written.

Hermetic, on Group 66.2's harness (the real inv_cmd.js), under --offline. Base proof: on
0135f294 every case but the last fails (no choices drawn, no `keep` sent); the last holds
that an answer from an older FCC, with no choices, draws and sends as before.
"""
from __future__ import annotations

import copy

from test_wizard_prusament_guard_66_2 import _toasts, wiz  # noqa: F401  (the fixture)

APPLY = "/api/spool/prusament_apply_weights"

SW = {
    "updates": {"initial_weight": 1065.0},
    "rows": [{"key": "initial_weight", "label": "Filament when full", "current": 1000.0, "scanned": 1065.0}],
    "used": 300.0,
    "remaining": {"current": 700.0, "new": 765.0},
    "blocked": None,
    "keep": {"default": "used", "weighed": None,
             "used": {"used": 300.0, "left": 765.0, "blocked": None},
             "left": {"used": 365.0, "left": 700.0, "blocked": None}},
}


def _res(sw=None, sid=58):
    return {"type": "prusament_matched", "status": "ok", "spool_id": sid, "filament_id": 7,
            "filament_name": "Prusament PLA Galaxy Black", "filled": [], "conflicts": [],
            "spool_weight": copy.deepcopy(SW if sw is None else sw)}


def _open(page, res):
    page.evaluate("(r) => window.promptPrusamentMatched(r)", res)
    page.wait_for_selector("#fcc-prusament-matched-overlay #pm-weight-section")


def _section(page):
    return page.locator("#pm-weight-section").inner_text()


def _keeps(page):
    """Change how… pressed, when the window shows FCC's pick alone (66.10's picture walk,
    walk 1: the two keeps show only then)."""
    page.evaluate("() => { const b = document.querySelector('#pm-keep-change'); if (b) b.click(); }")


def _radio(page, value):
    _keeps(page)
    return page.locator(f"#pm-weight-section input[name='pm-keep'][value='{value}']")


def _update(page):
    page.locator("#pm-update-weights").click()
    page.wait_for_function("(u) => window.__posts.some((p) => p.url === u)", arg=APPLY)
    return page.evaluate("(u) => window.__posts.filter((p) => p.url === u).pop().body", APPLY)


def test_the_matched_window_offers_both_keeps_and_says_why_it_chose(wiz):  # noqa: F811
    _open(wiz, _res())
    # PIN UPDATED DELIBERATELY (66.10's picture walk, walk 1): FCC's pick alone, then the two
    # keeps once Change how… is pressed.
    assert "Keeps its 300 g used, so 765 g left (FCC has no scale reading of it on record)." in _section(wiz)
    assert _radio(wiz, "used").is_checked() and not _radio(wiz, "left").is_checked()
    text = _section(wiz)
    assert "Keep 300 g used: 765 g left" in text and "Keep 700 g left: 365 g used" in text, text
    assert "Chosen because FCC has no scale reading of it on record." in text, text
    assert wiz.evaluate("window.__errors") == []


def test_update_sends_the_keep_chosen_and_what_the_window_showed(wiz):  # noqa: F811
    wiz.evaluate("(u) => { window.__answers[u] = { status: 'success', updates: { initial_weight: 1065 },"
                 " keep: 'left', used: 365, left: 700 }; }", APPLY)
    _open(wiz, _res())
    _radio(wiz, "left").check()
    body = _update(wiz)
    # Review of Group 66.10 (B2): with the used grams the keep was chosen against, and (the
    # check of the review's fixes) the weighing it was chosen against: none on record here.
    assert body == {"spool_id": 58, "updates": {"initial_weight": 1065.0}, "keep": "left",
                    "expected": {"initial_weight": 1000.0, "used_weight": 300.0, "weighed_at": None}}, body
    wiz.wait_for_function("() => !document.getElementById('fcc-prusament-matched-overlay')")
    assert any("Spool #58" in t["m"] and "kept its 700 g left" in t["m"] and t["k"] == "success"
               for t in _toasts(wiz)), _toasts(wiz)


def test_a_spool_fcc_weighed_starts_on_keeping_its_grams_left(wiz):  # noqa: F811
    sw = copy.deepcopy(SW)
    sw["keep"]["default"] = "left"
    sw["keep"]["weighed"] = {"at": 1763600000, "how": "the Quick-Weigh"}
    _open(wiz, _res(sw))
    assert _radio(wiz, "left").is_checked() and not _radio(wiz, "used").is_checked()
    text = _section(wiz)
    assert "Chosen because it was weighed on the Quick-Weigh (" in text, text
    assert "so its grams left came from the scale." in text, text


def test_a_keep_that_cant_be_made_is_greyed_out_with_why(wiz):  # noqa: F811
    sw = copy.deepcopy(SW)
    sw["keep"] = {"default": "left", "weighed": None,
                  "used": {"used": 1100.0, "left": -100.0,
                           "blocked": "Keeping its 1100 g used would leave nothing on a 1000 g spool."},
                  "left": {"used": 900.0, "left": 100.0, "blocked": None}}
    _open(wiz, _res(sw))
    assert _radio(wiz, "used").is_disabled() and _radio(wiz, "left").is_checked()
    text = _section(wiz)
    assert "Keeping its 1100 g used would leave nothing on a 1000 g spool." in text, text
    assert "Keep 1100 g used" in text and "765" not in text, text


def test_a_spool_that_changed_since_says_so_and_writes_nothing_more(wiz):  # noqa: F811
    msg = ("Spool #58's total is 1050 g now, not the 1000 g shown when you chose, so nothing was changed. "
           "Look at it again and choose.")
    wiz.evaluate("(a) => { window.__answers[a[0]] = { status: 'changed', msg: a[1] }; }", [APPLY, msg])
    _open(wiz, _res())
    _update(wiz)
    wiz.wait_for_function("(m) => document.getElementById('pm-weight-section').innerText.includes(m)", arg=msg)
    assert wiz.locator("#pm-update-weights").is_disabled()
    assert any(msg in t["m"] and t["k"] == "warning" for t in _toasts(wiz)), _toasts(wiz)


def test_an_answer_with_no_keep_draws_and_sends_as_before(wiz):  # noqa: F811
    sw = copy.deepcopy(SW)
    sw.pop("keep")
    _open(wiz, _res(sw))
    text = _section(wiz)
    assert "765g" in text and "pm-keep" not in wiz.locator("#pm-weight-section").inner_html(), text
    body = _update(wiz)
    assert "keep" not in body and body["updates"] == {"initial_weight": 1065.0}, body


# --- Picture walk (Derek, 2026-12-06, walk 1): FCC's pick alone, and "Change how…" ---------

def test_the_matched_window_shows_fccs_pick_alone_until_change_how(wiz):  # noqa: F811
    """RED on <base>: both keeps were drawn every time."""
    _open(wiz, _res())
    text = _section(wiz)
    assert "Keeps its 300 g used, so 765 g left (FCC has no scale reading of it on record)." in text, text
    assert "Change how…" in text, text
    assert "Keep 300 g used: 765 g left" not in text and "When the total changes" not in text, text
    wiz.locator("#pm-keep-change").click()
    text = _section(wiz)
    assert "Keep 300 g used: 765 g left" in text and "Keep 700 g left: 365 g used" in text, text
    assert "Keeps its" not in text and "Change how" not in text, text
    assert wiz.evaluate("() => document.activeElement ? document.activeElement.value : null") == "used"
    assert wiz.evaluate("window.__errors") == []


def test_update_with_the_keeps_unopened_sends_fccs_pick(wiz):  # noqa: F811
    """Guard: the hidden keeps still send the one picked."""
    wiz.evaluate("(u) => { window.__answers[u] = { status: 'success', updates: { initial_weight: 1065 },"
                 " keep: 'used', used: 300, left: 765 }; }", APPLY)
    _open(wiz, _res())
    body = _update(wiz)
    assert body["keep"] == "used", body


def test_change_how_by_a_pointer_shields_the_next_press(wiz):  # noqa: F811
    """RED on <base>. The keeps come where the button was: a double click's second press
    must change no keep; a key's press has no second press."""
    wiz.evaluate("() => { window.__shields = 0; const f = window.fccShieldNextPress;"
                 " window.fccShieldNextPress = (...a) => { window.__shields += 1; return f && f(...a); }; }")
    _open(wiz, _res())
    wiz.locator("#pm-keep-change").click()
    assert wiz.evaluate("window.__shields") == 1
    _open(wiz, _res())
    wiz.evaluate("() => { window.__shields = 0; }")     # the first window's going shields as well (Group 73)
    wiz.locator("#pm-keep-change").focus()
    wiz.keyboard.press("Enter")
    wiz.wait_for_function("() => !document.getElementById('pm-keep').hidden")
    assert wiz.evaluate("window.__shields") == 0


def test_a_held_window_shows_no_keep(wiz):  # noqa: F811
    """While the spool is open in Edit Spool nothing is offered to update, so no keep is shown:
    the total's row and why the window holds it.

    PIN UPDATED DELIBERATELY (the walk check of 66.10's picture walk, 2026-12-06, D5): the
    window said FCC's pick there ("Keeps its 300 g used, so 765 g left …"), which read as what
    would happen, though nothing could be updated; the scan after the wizard closes works the
    keep out again from the spool as its Save left it. RED on 70dff623. (Before the walk, a
    Change how… there showed two greyed-out keeps and left the keyboard on the page.)"""
    from test_wizard_prusament_guard_66_2 import _open_edit
    _open_edit(wiz)
    _open(wiz, _res(sid=57))
    text = _section(wiz)
    assert "Keeps its" not in text and "When the total changes" not in text, text
    assert wiz.locator("#pm-keep-pick").count() == 0 and wiz.locator("#pm-keep").count() == 0
    assert "Filament when full" in text and "#57 is open in the wizard" in text, text
    assert wiz.locator("#pm-keep-change").count() == 0
    assert wiz.locator("#pm-update-weights").count() == 0
    assert wiz.evaluate("window.__errors") == []
