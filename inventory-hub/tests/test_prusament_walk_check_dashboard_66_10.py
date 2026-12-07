"""The walk check of Group 66.10's picture-walk fixes on the dashboard (2026-12-06): the
matched Prusament window's hold (walk 9, 3c4b407e).

Derek's rule at the walk stands: an Update holds the next scan until its answer is in, so
each answer is read with its own spool. What the check found:

  - D1: a window closed (Done, Escape) or replaced by the next spool's window while its
    Update's answer was on its way left the hold standing with nothing on screen. A scan
    read then waited unseen for up to 30 s, a person's Enter or Space on the page did
    nothing, and a click acted at once, ahead of the scans read before it. While such a
    hold stands the page is dimmed now, as a scan being answered dims it, its words naming
    the spool, under every window and the toasts, and cleared once the answer frees the
    hold. On a window that replaced the holding one (the next spool's), a person's Enter
    did nothing while a Space or a click pressed: it presses now as they do.
  - D3, points 2 and 3: an answer with nothing to change (`noop`: the spool holds
    Prusament's figures already) held the scans until Done like a refusal; it frees them
    at once, the window saying why as before. And while the answer is out the window says
    the next scan waits for it (it said nothing until the answer came).

Hermetic: the matched window on Group 66.2's harness (the real inv_cmd.js and inv_core.js
in `isolated_page`), with the scan accumulator lifted from scripts.html; everything runs
under --offline. Base proof: on 70dff623 every case fails but the guards, which pass there
too.
"""
from __future__ import annotations

import copy

import conftest
from test_matched_window_review_66_10 import BEHIND, GLOBAL_CSS, TEMPS
from test_prusament_keep_dashboard_66_10 import APPLY, _open, _res
from test_prusament_verify_dashboard_66_10 import (
    HOLD_NOTE, SUCCESS, UNREAD_57, _hold_note, _hold_update, _queued, _scan_typed, _scanning, _sent,
)
from test_wizard_prusament_guard_66_2 import _toasts, wiz  # noqa: F401  (the fixture)

DIM = "#fcc-scan-wait-overlay"
WAITING_57 = "Waiting for FCC's answer to Spool #57's weight update: the next scan waits for it."
WAIT_NOTE = "The next scan waits for FCC's answer."


def _dim(page):
    """The dim's words while it is on screen, else None."""
    return page.evaluate("""(sel) => { const d = document.querySelector(sel);
        return d && d.getClientRects().length ? d.innerText : null; }""", DIM)


def _center(page, sel):
    box = page.locator(sel).bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def _answer(page, answer):
    page.evaluate("(a) => window.__held[a[0]](a[1])", [APPLY, answer])


def _closed_while_answering(page, sid=57):
    """Spool `sid`'s window, its Update pressed and its answer held, then Done."""
    _hold_update(page, sid)
    page.locator("#pm-done").click()
    page.wait_for_selector("#fcc-prusament-matched-overlay", state="detached")
    page.wait_for_timeout(50)                    # the dim is drawn once the close is heard


# --- D1: a hold whose window is gone -------------------------------------------------------

def test_a_window_closed_while_its_answer_is_out_dims_the_page_naming_the_spool(wiz):  # noqa: F811
    """Update, then Done before the answer (a slow Spoolman): the scans still wait for the
    answer, and the page says so; the answer clears it, its toast read with nothing over it,
    and the scan goes on. RED on 70dff623: nothing on screen (no dim, no window, no word)
    while the scan waited."""
    _scanning(wiz)
    _closed_while_answering(wiz)
    _scan_typed(wiz, "ID:58")
    wiz.wait_for_timeout(300)
    assert _sent(wiz) == [] and _queued(wiz) == ["ID:58"], (_sent(wiz), _queued(wiz))
    words = _dim(wiz)
    assert words and WAITING_57 in words, f"nothing on screen says the scan waits: {words!r}"
    _answer(wiz, {"status": "error", "msg": UNREAD_57})
    wiz.wait_for_function("() => window.__scanPosts.length === 1", timeout=3000)
    assert _sent(wiz) == ["ID:58"]
    assert wiz.locator(DIM).count() == 0
    assert any(UNREAD_57 in t["m"] for t in _toasts(wiz)), _toasts(wiz)
    assert wiz.evaluate("window.__errors") == []


def test_under_that_dim_a_click_does_what_a_key_does(wiz):  # noqa: F811
    """The same, a dashboard control behind: while the hold stands a person's Enter, Space
    and click on it all do nothing (scans read before them wait), and once the answer is in
    they all press it. RED on 70dff623: the click pressed it at once, while the Enter and
    the Space did nothing."""
    _scanning(wiz)
    wiz.evaluate(BEHIND)
    _closed_while_answering(wiz)
    wiz.wait_for_timeout(750)                    # past Done's own double-click shield
    x, y = _center(wiz, "#behind")
    wiz.locator("#behind").focus()
    wiz.keyboard.press("Enter")
    wiz.keyboard.press(" ")
    wiz.wait_for_timeout(100)
    by_key = wiz.evaluate("window.__behind")
    wiz.mouse.click(x, y)
    wiz.wait_for_timeout(100)
    by_click = wiz.evaluate("window.__behind") - by_key
    assert (by_key, by_click) == (0, 0), f"keys pressed it {by_key} time(s), a click {by_click}"
    _answer(wiz, SUCCESS)
    wiz.wait_for_function("() => !state.scanWaits || state.scanWaits.size === 0", timeout=3000)
    assert wiz.locator(DIM).count() == 0
    wiz.mouse.click(x, y)
    wiz.locator("#behind").focus()
    wiz.keyboard.press("Enter")
    wiz.wait_for_timeout(100)
    assert wiz.evaluate("window.__behind") == 2
    assert wiz.evaluate("window.__errors") == []


def test_an_enter_on_the_next_spools_window_presses_as_a_click_does(wiz):  # noqa: F811
    """#58's window takes the place of #57's while #57's answer is out (#58's scan went out
    before #57's Update was pressed), and a scan read now waits for #57's answer. The dim is
    under #58's window, which stays usable: an Enter on its Done closes it, as a Space or a
    click does, and the dim then says what the scans wait for. RED on 70dff623: the Enter
    did nothing (while scans waited a press could go only inside #57's window, gone), while
    a Space or a click closed it."""
    _scanning(wiz)
    _hold_update(wiz, 57)
    wiz.evaluate("(r) => window.promptPrusamentMatched(r)", _res(sid=58))
    wiz.wait_for_function("() => document.getElementById('fcc-prusament-matched-overlay')"
                          ".innerText.includes('Spool #58')")
    _scan_typed(wiz, "ID:59")
    wiz.wait_for_timeout(300)
    assert _queued(wiz) == ["ID:59"], _queued(wiz)
    x, y = _center(wiz, "#pm-done")
    assert wiz.evaluate("(p) => document.elementFromPoint(p[0], p[1]).id", [x, y]) == "pm-done"
    dim_under = wiz.locator(DIM).count()
    wiz.locator("#pm-done").focus()
    wiz.keyboard.press("Enter")
    wiz.wait_for_timeout(300)
    assert wiz.locator("#fcc-prusament-matched-overlay").count() == 0, "an Enter on #58's Done did nothing"
    assert dim_under == 1, "no dim under #58's window"
    words = _dim(wiz)
    assert words and WAITING_57 in words, words
    assert _sent(wiz) == [] and _queued(wiz) == ["ID:59"], (_sent(wiz), _queued(wiz))
    _answer(wiz, SUCCESS)
    wiz.wait_for_function("() => window.__scanPosts.length === 1", timeout=3000)
    assert _sent(wiz) == ["ID:59"]
    assert wiz.locator(DIM).count() == 0
    assert wiz.evaluate("window.__errors") == []


def test_the_dims_words_are_readable(wiz):  # noqa: F811
    """The dim's words, in the processing dim's label look (light blue on dark blue), on the
    page with global.css. RED on 70dff623: there is no dim."""
    wiz.add_style_tag(content=GLOBAL_CSS.read_text(encoding="utf-8"))
    _closed_while_answering(wiz)
    assert wiz.locator(DIM).count() == 1, "no dim"
    dim = wiz.locator(DIM)
    assert conftest.contrast_offenders(dim) == []
    scored = " ".join(o.get("text") or "" for o in conftest.contrast_offenders(dim, min_ratio=100))
    assert "Spool #57" in scored, scored


def test_scans_held_under_the_dim_go_out_in_the_order_read(wiz):  # noqa: F811
    """Guard: two scans read under the dim go out in the order read once the answer frees
    them (the first is never answered here, so the second waits behind it)."""
    _scanning(wiz)
    _closed_while_answering(wiz)
    _scan_typed(wiz, "ID:58")
    _scan_typed(wiz, "LOC:SHELF-1")
    wiz.wait_for_timeout(300)
    assert _queued(wiz) == ["ID:58", "LOC:SHELF-1"], _queued(wiz)
    _answer(wiz, SUCCESS)
    wiz.wait_for_function("() => window.__scanPosts.length === 1", timeout=3000)
    wiz.wait_for_timeout(300)
    assert _sent(wiz) == ["ID:58"] and _queued(wiz) == ["LOC:SHELF-1"], (_sent(wiz), _queued(wiz))


def test_a_success_after_the_window_was_replaced_frees_everything(wiz):  # noqa: F811
    """Guard: #57's answer, a success, comes while #58's window is up: the hold goes, and
    with it the dim under that window, and #58's window stays."""
    _scanning(wiz)
    _hold_update(wiz, 57)
    wiz.evaluate("(r) => window.promptPrusamentMatched(r)", _res(sid=58))
    _answer(wiz, SUCCESS)
    wiz.wait_for_function("() => !state.scanWaits || state.scanWaits.size === 0", timeout=3000)
    wiz.wait_for_timeout(50)
    assert wiz.locator(DIM).count() == 0
    assert "Spool #58" in wiz.locator("#fcc-prusament-matched-overlay").inner_text()


def test_after_a_refusal_queue_label_lets_the_scan_go(wiz):  # noqa: F811
    """Guard: Queue label closes the window and lets the held scan go, as Done does, and no
    dim is drawn (nothing waits any more)."""
    _scanning(wiz)
    wiz.evaluate("() => { window.addToQueueWithToast = () => {}; }")
    _hold_update(wiz, 57)
    _scan_typed(wiz, "ID:58")
    _answer(wiz, {"status": "error", "msg": UNREAD_57})
    wiz.wait_for_function("() => document.getElementById('pm-hold-note').style.display !== 'none'")
    wiz.wait_for_timeout(500)                    # a person's Enter, not a CR LF scanner's second
    wiz.locator("#pm-queue-label").focus()
    wiz.keyboard.press("Enter")
    wiz.wait_for_selector("#fcc-prusament-matched-overlay", state="detached")
    wiz.wait_for_function("() => window.__scanPosts.length === 1", timeout=3000)
    assert _sent(wiz) == ["ID:58"]
    assert wiz.locator(DIM).count() == 0


# --- D3: what the window says while its answer is out, and nothing to change -------------

def test_while_its_answer_is_out_the_window_says_the_next_scan_waits_for_it(wiz):  # noqa: F811
    """D3, point 3: a scan read while "Updating…" shows waited with no word on the window. It
    says so now; a refusal then keeps Derek's words (the scans wait until Done). Its window
    being up, the page isn't dimmed. RED on 70dff623: no words while the answer was out."""
    _scanning(wiz)
    _hold_update(wiz, 57)
    assert _hold_note(wiz) == WAIT_NOTE, _hold_note(wiz)
    _scan_typed(wiz, "ID:58")
    wiz.wait_for_timeout(300)
    assert _queued(wiz) == ["ID:58"], _queued(wiz)
    assert wiz.locator(DIM).count() == 0
    _answer(wiz, {"status": "error", "msg": UNREAD_57})
    wiz.wait_for_function("(m) => document.getElementById('pm-weight-notice').textContent.includes(m)", arg=UNREAD_57)
    assert _hold_note(wiz) == HOLD_NOTE, _hold_note(wiz)
    assert wiz.locator(DIM).count() == 0
    assert wiz.evaluate("window.__errors") == []


def test_a_success_that_leaves_the_temps_up_takes_its_words_away(wiz):  # noqa: F811
    """With the temps still to answer, a success keeps the window up without its weight
    section: the scan goes on, and the window no longer says it waits. RED on 70dff623: no
    words while the answer was out."""
    _scanning(wiz)
    res = _res(sid=57)
    res["conflicts"] = copy.deepcopy(TEMPS)
    wiz.evaluate("(u) => { window.__answers[u] = '__hold__'; }", APPLY)
    _open(wiz, res)
    wiz.locator("#pm-update-weights").click()
    wiz.wait_for_function("(u) => window.__held && window.__held[u]", arg=APPLY)
    assert _hold_note(wiz) == WAIT_NOTE, _hold_note(wiz)
    _scan_typed(wiz, "ID:58")
    _answer(wiz, SUCCESS)
    wiz.wait_for_function("() => window.__scanPosts.length === 1", timeout=3000)
    assert wiz.locator("#pm-weight-section").count() == 0 and wiz.locator("#pm-temp-section").count() == 1
    assert _hold_note(wiz) is None, _hold_note(wiz)


def test_nothing_to_change_lets_the_next_scan_go_at_once(wiz):  # noqa: F811
    """D3, point 2: `noop` (the spool holds Prusament's figures already) refuses nothing, so
    the scan read meanwhile goes on at once; the window says why, as before, and no longer
    that the scans wait. RED on 70dff623: the scan waited until Done, the window saying so."""
    _scanning(wiz)
    _hold_update(wiz, 57)
    _scan_typed(wiz, "ID:58")
    wiz.wait_for_timeout(300)
    assert _queued(wiz) == ["ID:58"], _queued(wiz)
    _answer(wiz, {"status": "noop", "msg": "Nothing to update"})
    wiz.wait_for_timeout(600)
    assert _sent(wiz) == ["ID:58"], f"the scan still waits: sent {_sent(wiz)}, held {_queued(wiz)}"
    assert "Spool #57: Nothing to update" in wiz.locator("#pm-weight-notice").inner_text()
    assert _hold_note(wiz) is None, _hold_note(wiz)
    assert wiz.evaluate("() => state.scanWaits.size") == 0
    assert wiz.evaluate("window.__errors") == []
