"""Group 70d.1: the one 🛒 Queue window, which lists the print queue, previews its labels and
prints them (static/js/modules/inv_print_queue.js; Derek's design, 2026-12-20 to 22).

Hermetic: the REAL modules, global.css and the window's real markup, on the page
print_queue_page_harness.py builds (FCC's queue, print jobs and previews answered in the
page), so it runs under --offline.
"""
from __future__ import annotations

import json

from conftest import contrast_offenders
from print_queue_page_harness import (ALL, CLEAR, CLEAR_CONFIRM, F12, GO, INLINE, JOBS, LABELS, LIST, LOOK,
                                      LOOK_HELPER_OK, LOOK_LIST_HEAD, NOTICE, PREVIEW, PRINTER, PRINTERS, QUEUE, REMOVE_CONFIRM, ROWS,
                                      S57, S58, SHELF, STATE, SUB, WINDOW, _job, _lab, _toasts, _view, _wait_toasts,
                                      again, choose, close_queue, drawn, groups_drawn, keys_drawn, look_printing, look_tape,
                                      look_tape_tip, no_errors, open_queue, pick, queue_page, reqs, row, tick)


def test_the_window_lists_the_queue_by_kind_and_draws_every_label_once(isolated_page):
    page = queue_page(isolated_page, [SHELF, S57, F12, S58],
                      labels=LABELS + [_lab("filament:12", kind="filament", qr="FIL:12")])
    assert [(h.split(" (")[0], keys) for h, keys in groups_drawn(page)] == [
        ("Spools", ["spool:57", "spool:58"]), ("Filaments", ["filament:12"]), ("Places", ["location:SHELF-1"])]
    asked = reqs(page, "GET", "/api/labels/preview")
    assert len(asked) == 1, asked                              # one read draws them all
    assert page.locator(GO).inner_text() == "🖨️ Print 5 labels"   # SHELF-1's label and its slot's
    no_errors(page)


def test_a_desktop_previews_the_first_row_and_a_pick_shows_another(isolated_page):
    page = queue_page(isolated_page, QUEUE)
    assert page.locator(PREVIEW + " .fcc-pq-cap-id").inner_text() == "#57"
    page.locator(pick("spool:58")).click()
    assert page.locator(PREVIEW + " .fcc-pq-cap-id").inner_text() == "#58"
    assert page.locator(row("spool:58")).get_attribute("data-pq-picked") == "1"
    no_errors(page)


def test_the_tape_line_counts_what_prints(isolated_page):
    page = queue_page(isolated_page, [S57, S58])
    assert page.locator(SUB).inner_text() == look_tape(2, 2, 9.7)
    no_errors(page)


def test_closing_and_opening_it_again_reads_the_labels_afresh(isolated_page):
    page = queue_page(isolated_page, [S57])
    close_queue(page)
    assert not page.locator(WINDOW).is_visible()
    open_queue(page, 1)
    assert len(reqs(page, "GET", "/api/labels/preview")) == 2
    assert keys_drawn(page) == ["spool:57"] and page.locator(LIST).is_visible()
    no_errors(page)


def test_a_place_that_prints_nothing_reads_dimmed_and_any_other_doesnt(isolated_page):
    """Derek at 70c's picture walk, (b): a place's row is dimmed only when it prints nothing."""
    page = queue_page(isolated_page, [dict(SHELF, mode="set"), {"id": "BOX-1", "type": "location", "display": "Box", "mode": "set"},
                                      {"id": "BOX-9", "type": "location", "display": "Box", "mode": "set"}], labels=[],
                      sets={"SHELF-1": _view(2, "2 labels: 2 Sections; its own label at ×0"),
                            "BOX-1": _view(0, "no labels: its own label and 2 Slots at ×0"),
                            "BOX-9": _view(0, "", gone=True)})
    page.wait_for_function("(s) => !!document.querySelector(s)", arg=row("BOX-1").replace("BOX-1", "location:BOX-1") + " .fcc-pq-line2")
    silent = {k: page.locator(row(k)).get_attribute("data-pq-nothing") for k in keys_drawn(page)}
    assert silent == {"location:SHELF-1": None, "location:BOX-1": "1", "location:BOX-9": "1"}
    ink = lambda k: page.evaluate("(s) => getComputedStyle(document.querySelector(s)).color", row(k) + " .fcc-q-id")
    assert ink("location:BOX-1") == ink("location:BOX-9") != ink("location:SHELF-1")
    assert contrast_offenders(page.locator(row("location:BOX-1") + " [data-pq-pick]")) == []
    assert contrast_offenders(page.locator(row("location:BOX-9") + " [data-pq-pick]")) == []
    no_errors(page)


# --- helpers ---------------------------------------------------------------------------------

S59 = {"id": 59, "type": "spool", "display": "#59"}
PHONE = (390, 844)
CAP = " .fcc-pq-cap-id"
FOCUS = """() => { const a = document.activeElement; if (!a || a === document.body) return 'page';
    const row = a.closest('[data-queue-key]'); const at = row ? row.dataset.queueKey + ' ' : '';
    if (a === row) return at + 'row';
    for (const n of ['data-pq-pick', 'data-pq-tick', 'data-queue-copies', 'data-queue-remove', 'data-pq-choose',
                     'data-pq-again', 'data-pq-step']) {
        if (a.hasAttribute(n)) return at + n.replace(/^data-(pq-|queue-)/, '')
            + (/copies|step/.test(n) ? ' ' + a.getAttribute(n) : ''); }
    return at + (a.id || a.tagName); }"""


def _focus(page):
    """What the keyboard is on: "spool:57 pick", "queue-list-items", "btn-queue-print", "page"."""
    return page.evaluate(FOCUS)


def _pictured(page, box):
    """The label whose picture `box` shows ("#58", "SHELF-1-A")."""
    return page.locator(box + " img").get_attribute("alt").removeprefix("The label for ")


def _caption(page):
    return page.locator(PREVIEW + CAP).inner_text()


def _ticks(page):
    """{key: ticked} of the queued rows drawn."""
    return page.evaluate("""() => Object.fromEntries(Array.from(document.querySelectorAll('#queueModal [data-pq-tick]'))
        .map((c) => [c.dataset.pqTick, c.checked]))""")


def _prints(page):
    return [r["body"] for r in reqs(page, "POST", "/api/label_jobs") if r["u"] == "/api/label_jobs"]


def _adds(page):
    return [r["body"]["items"] for r in reqs(page, "POST", "/api/state/queue/add")]


def _lab_of(item, copies=1):
    return dict(item, copies=copies) if copies > 1 else dict(item)


def _follows(jid, labels, done, st="taken", **more):
    """A job a new helper prints the printer's own way, copy by copy (label_jobs.public)."""
    return dict(_job(jid, st, labels=labels), way="commands", follows=True, helper=2, can_cancel=st == "taken",
                done_copies=[dict({"copies": 1, "printed": 0, "left_out": 0, "taken_off": 0, "stays": 0, "finishing": 0},
                                  **d) for d in done], **more)


def _fcc_says(page, jobs):
    """FCC's print jobs are `jobs` from now on, and the page has read them."""
    page.evaluate("(j) => { window.__ans.jobs.body.jobs = j; return window.readLabelJobs(); }", jobs)


def _fcc_queue(page, queue):
    """FCC's print queue is `queue` now (a job, or another window, changed it), and the page's
    own poll has read it."""
    page.evaluate("(q) => { window.__serverQueue = q; window.__rev += 1; }", [dict(i) for i in queue])
    page.wait_for_function("(k) => JSON.stringify(window.labelQueue.map((i) => i.type + ':' + i.id)) === k",
                           arg=json.dumps([f"{i['type']}:{i['id']}" for i in queue], separators=(",", ":")))


def _made_job(page, job, msg="Sent."):
    page.evaluate("""([job, msg]) => { window.__ans.make = { status: 200, body: { success: true, jobs: [job],
        not_queued: [], in_job: [], msg, server_now: 1000 } }; window.__ans.jobs.body.jobs = [job]; }""", [job, msg])


def _hold_preview(page):
    page.evaluate("() => { window.__release = null; window.__ans.preview.hold = true; }")


def _release_preview(page):
    page.evaluate("() => { window.__ans.preview.hold = false; window.__release(); }")


def _off(page, selector=GO):
    return page.locator(selector).get_attribute("aria-disabled") == "true"


def _centre(page, selector):
    box = page.locator(selector).bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def _press_anyway(page, selector):
    """A click on a button that may be aria-disabled (Playwright's own waits until it isn't)."""
    page.mouse.click(*_centre(page, selector))


def _asked(page, question):
    """`question` is up, and the keyboard on its Cancel (mountOverlay hands it over a task later)."""
    page.wait_for_function("(s) => { const q = document.querySelector(s); const a = document.activeElement; "
                           "return !!q && q.contains(a) && a.dataset.dc === 'no'; }", arg=question)


def _double_click(page, selector):
    page.mouse.dblclick(*_centre(page, selector))


PLACE = dict(SHELF, mode="set", counts={})
PLACE_LABELS = [_lab("part:SHELF-1|location:SHELF-1", kind="location", mm=60.4, qr="LOC:SHELF-1",
                     entry="location:SHELF-1", member="location:SHELF-1", copies=1),
                _lab("part:SHELF-1|location:SHELF-1-A", kind="location", mm=60.4, qr="LOC:SHELF-1-A",
                     entry="location:SHELF-1", member="location:SHELF-1-A", copies=2),
                _lab("part:SHELF-1|location:SHELF-1-B", kind="location", mm=60.4, qr="LOC:SHELF-1-B",
                     entry="location:SHELF-1", member="location:SHELF-1-B", copies=1)]


def _member(mid, count, name=""):
    return {"key": f"location:{mid}", "kind": "location", "id": mid, "slot": None, "name": name, "type": "Shelf",
            "rel": "self" if mid == "SHELF-1" else "inside", "depth": 0 if mid == "SHELF-1" else 1, "count": count,
            "changed": False, "also": []}


PLACE_SETS = {"SHELF-1": _view(4, "4 labels: its own label and 3 Shelves",
                               members=[_member("SHELF-1", 1), _member("SHELF-1-A", 2), _member("SHELF-1-B", 1)])}


# --- the preview -----------------------------------------------------------------------------

def test_the_arrows_and_the_step_buttons_go_through_a_places_labels(isolated_page):
    page = queue_page(isolated_page, [S57, PLACE], labels=[LABELS[0]] + PLACE_LABELS, sets=PLACE_SETS)
    page.locator(pick("location:SHELF-1")).click()
    n = page.locator(PREVIEW + " .fcc-pq-step-n")
    before, after = PREVIEW + ' [data-pq-step="-1"]', PREVIEW + ' [data-pq-step="1"]'
    assert (_caption(page), n.inner_text(), _off(page, before), _off(page, after)) == ("SHELF-1", "1 of 3", True, False)
    page.locator(after).click()
    assert (_caption(page), n.inner_text(), _off(page, before)) == ("SHELF-1-A", "2 of 3", False)
    assert page.locator(PREVIEW + " .fcc-pq-cap-n").inner_text() == "×2"
    page.locator(after).click()
    _press_anyway(page, after)                                    # the end: nothing, and nothing wraps
    assert (_caption(page), n.inner_text(), _off(page, after)) == ("SHELF-1-B", "3 of 3", True)
    page.locator(pick("location:SHELF-1")).focus()
    page.keyboard.press("ArrowLeft")
    assert (_caption(page), _focus(page)) == ("SHELF-1-A", "location:SHELF-1 pick")
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowLeft")
    assert _caption(page) == "SHELF-1"
    page.keyboard.press("ArrowRight")
    assert _caption(page) == "SHELF-1-A"
    # Another row, and back: its labels start at the first again.
    page.locator(pick("spool:57")).click()
    assert _caption(page) == "#57" and page.locator(after).count() == 0
    page.locator(pick("location:SHELF-1")).click()
    assert (_caption(page), n.inner_text()) == ("SHELF-1", "1 of 3")
    no_errors(page)


def test_a_step_button_keeps_the_keyboard_to_the_end_of_the_labels(isolated_page):
    page = queue_page(isolated_page, [PLACE], labels=PLACE_LABELS, sets=PLACE_SETS)
    page.locator(PREVIEW + ' [data-pq-step="1"]').focus()
    for want in ("SHELF-1-A", "SHELF-1-B", "SHELF-1-B"):
        page.keyboard.press("Enter")
        assert (_caption(page), _focus(page)) == (want, "step 1")
    no_errors(page)


def test_a_long_place_id_breaks_in_its_line_and_is_measured_again_when_the_window_turns(isolated_page):
    """A place's id is kept whole, and one longer than its line breaks in it: in the list and under
    the label, and, left out before, in the preview's heading (a tablet held upright). Turned with
    the window open, the preview's lines are measured again."""
    lid = "WORKSHOP-UPSTAIRS-WALL-NORTH-SHELF-NUMBER-12"
    page = queue_page(isolated_page, [{"id": lid, "type": "location", "display": lid, "mode": "set", "counts": {}}],
                      labels=[_lab(f"part:{lid}|location:{lid}", kind="location", mm=60.4, qr="LOC:" + lid,
                                   entry="location:" + lid, member="location:" + lid, copies=1)],
                      sets={lid: _view(1, "its own label", members=[_member(lid, 1)])}, size=(820, 1180))
    lines = """() => Object.fromEntries([['row', '.fcc-q-words'], ['caption', '.fcc-pq-cap'], ['heading', '.fcc-pq-pv-head, [data-pq-pvhead]']]
        .map(([k, s]) => { const e = document.querySelector(s.split(', ').map((x) => '#queueModal ' + x).join(', '));
            return [k, e.scrollWidth > e.clientWidth + 1 ? 'runs off' : (e.classList.contains('fcc-keep-whole-off') ? 'broken' : 'whole')]; }))"""
    assert page.evaluate(lines) == {"row": "broken", "caption": "broken", "heading": "broken"}
    page.set_viewport_size({"width": 1600, "height": 1180})         # turned: whole again where it fits
    page.wait_for_function(f"() => {{ const l = ({lines})(); return l.caption === 'whole' && l.heading === 'whole'; }}")
    page.set_viewport_size({"width": 820, "height": 1180})
    page.wait_for_function(f"() => {{ const l = ({lines})(); return l.caption === 'broken' && l.heading === 'broken'; }}")
    no_errors(page)


def test_up_and_down_pick_the_row_above_and_below(isolated_page):
    page = queue_page(isolated_page, [S57, S58, SHELF])
    page.locator(pick("spool:57")).focus()
    page.keyboard.press("ArrowUp")                                # the top: it stays
    assert (_focus(page), _caption(page)) == ("spool:57 pick", "#57")
    page.keyboard.press("ArrowDown")
    assert (_focus(page), _caption(page)) == ("spool:58 pick", "#58")
    page.keyboard.press("ArrowDown")                              # past the group's heading
    assert (_focus(page), _caption(page)) == ("location:SHELF-1 pick", "SHELF-1")
    page.keyboard.press("ArrowDown")
    assert _focus(page) == "location:SHELF-1 pick"
    page.keyboard.press("ArrowUp")
    assert (_focus(page), _caption(page)) == ("spool:58 pick", "#58")
    no_errors(page)


def test_on_a_phone_a_picked_rows_labels_open_under_it_and_close_again(isolated_page):
    page = queue_page(isolated_page, [S57, S58], size=PHONE)
    assert page.locator(INLINE).count() == 0 and not page.locator(PREVIEW).is_visible()
    page.locator(pick("spool:58")).click()
    assert _pictured(page, row("spool:58") + " [data-pq-inline]") == "#58"
    assert page.locator(INLINE).count() == 1 and page.locator(INLINE + " img").is_visible()
    page.locator(pick("spool:57")).click()                        # one row's at a time
    assert page.locator(INLINE).count() == 1
    assert _pictured(page, row("spool:57") + " [data-pq-inline]") == "#57"
    page.wait_for_timeout(750)                                    # not a double tap's second press
    page.locator(pick("spool:57")).click()
    assert page.locator(INLINE).count() == 0
    _double_click(page, pick("spool:58"))                         # a double tap opens it, once
    assert page.locator(row("spool:58") + " [data-pq-inline]").count() == 1
    no_errors(page)


def test_on_a_phone_a_places_labels_step_under_its_row(isolated_page):
    page = queue_page(isolated_page, [S57, PLACE], labels=[LABELS[0]] + PLACE_LABELS, sets=PLACE_SETS, size=PHONE)
    page.locator(pick("location:SHELF-1")).click()
    page.locator(INLINE + ' [data-pq-step="1"]').click()
    assert _pictured(page, INLINE) == "SHELF-1-A"
    assert page.locator(INLINE + " .fcc-pq-step-n").inner_text() == "2 of 3"
    page.locator(INLINE + ' [data-pq-step="1"]').press("Enter")
    assert (_pictured(page, INLINE), _focus(page)) == ("SHELF-1-B", "location:SHELF-1 step 1")
    no_errors(page)


def test_a_row_that_leaves_hands_the_preview_to_the_first_row_queued(isolated_page):
    page = queue_page(isolated_page, [S57, S58])
    page.locator(pick("spool:58")).click()
    _fcc_queue(page, [S57])                                       # another window took #58 off
    page.wait_for_function("(s) => document.querySelector(s).innerText === '#57'", arg=PREVIEW + CAP)
    assert keys_drawn(page) == ["spool:57"]
    assert page.locator(row("spool:57")).get_attribute("data-pq-picked") == "1"
    no_errors(page)


# --- what prints: the ticks, the tape line and Print ---------------------------------------------

def test_the_tape_line_and_print_count_only_the_ticked_labels_copies_included(isolated_page):
    page = queue_page(isolated_page, [dict(S57, copies=3), S58, SHELF])
    go, sub = page.locator(GO), page.locator(SUB)
    # 3 x 48.54 + 48.54 + 2 x 60.4 mm: SHELF-1's own label and its slot's.
    assert (go.inner_text(), sub.inner_text()) == ("🖨️ Print 6 labels", look_tape(6, 6, 31.496, sizes=2))
    page.locator(tick("location:SHELF-1")).click()
    assert (go.inner_text(), sub.inner_text()) == ("🖨️ Print 4 labels", look_tape(4, 6, 19.4))
    page.locator(row("spool:57") + ' [data-queue-copies="1"]').click()
    assert (go.inner_text(), sub.inner_text()) == ("🖨️ Print 5 labels", look_tape(5, 7, 24.3))
    page.locator(tick("spool:57")).click()
    assert (go.inner_text(), sub.inner_text()) == ("🖨️ Print 1 label", look_tape(1, 7, 4.9))
    page.locator(tick("spool:58")).click()
    assert go.inner_text() == "🖨️ Print" and _off(page)
    assert sub.inner_text() == "None of the 7 labels ticked: tick the ones to print."
    _press_anyway(page, GO)
    assert _prints(page) == []
    no_errors(page)


def test_all_ticks_and_unticks_every_row_and_shows_when_only_some_are(isolated_page):
    page = queue_page(isolated_page, QUEUE)
    all_ = page.locator(ALL)
    state = lambda: page.evaluate("(s) => { const a = document.querySelector(s); return [a.checked, a.indeterminate]; }", ALL)
    assert state() == [True, False]
    page.locator(tick("spool:57")).click()
    assert state() == [False, True]
    all_.click()
    assert state() == [True, False] and set(_ticks(page).values()) == {True}
    all_.click()
    assert state() == [False, False] and set(_ticks(page).values()) == {False}
    no_errors(page)


def test_print_sends_the_ticked_keys_as_shown_stays_open_and_holds_what_it_sent(isolated_page):
    page = queue_page(isolated_page, [dict(S57, copies=3), S58, PLACE], labels=LABELS[:2] + PLACE_LABELS, sets=PLACE_SETS)
    page.wait_for_function("(s) => document.querySelector(s).textContent.includes('4 labels')", arg=row("location:SHELF-1"))
    page.locator(tick("spool:58")).click()
    job = _job("j1", "waiting", labels=[_lab_of(S57, 3)] + [
        {"id": f"SHELF-1|location:{m}", "type": "part", "display": m, "copies": c}
        for m, c in (("SHELF-1", 1), ("SHELF-1-A", 2), ("SHELF-1-B", 1))])
    _made_job(page, job, "7 labels sent to the Computer room printer.")
    page.locator(GO).click()
    page.wait_for_selector(row("location:SHELF-1") + "[data-pq-held]")
    sent = _prints(page)
    assert len(sent) == 1 and sent[0]["printer"] == "p1"
    assert sent[0]["keys"] == ["spool:57", "location:SHELF-1"]
    assert sent[0]["shown"] == {"spool:57": 3, "location:SHELF-1": {
        "location:SHELF-1": 1, "location:SHELF-1-A": 2, "location:SHELF-1-B": 1}}
    assert page.locator(WINDOW).is_visible()
    assert _toasts(page) == [("7 labels sent to the Computer room printer.", "success", 4000)]
    assert page.locator(JOBS + ' [data-lj-id="j1"]').is_visible()
    for key in ("spool:57", "location:SHELF-1"):
        assert page.locator(tick(key)).get_attribute("aria-disabled") == "true"
        _press_anyway(page, tick(key))                           # a press on it ticks nothing
    assert _ticks(page) == {"spool:57": False, "spool:58": False, "location:SHELF-1": False}
    assert _off(page) and page.locator(GO).inner_text() == "🖨️ Print"
    assert not page.locator(NOTICE).is_visible()
    no_errors(page)


def test_a_label_a_job_held_and_holds_no_more_stays_unticked(isolated_page):
    """Print never grows by itself: a cancelled job's labels are there to tick again."""
    page = queue_page(isolated_page, [S57, S58], jobs=[_job("j1", "waiting")])
    page.wait_for_selector(row("spool:57") + "[data-pq-held]")
    assert _ticks(page) == {"spool:57": False, "spool:58": True}
    _fcc_says(page, [_job("j1", "cancelled", done_at=1001)])
    page.wait_for_selector(row("spool:57") + ":not([data-pq-held])")
    assert _ticks(page) == {"spool:57": False, "spool:58": True}
    assert page.locator(GO).inner_text() == "🖨️ Print 1 label"
    page.evaluate("() => window.fccPrintQueue.redraw()")
    assert _ticks(page)["spool:57"] is False
    page.locator(tick("spool:57")).click()
    assert _ticks(page)["spool:57"] is True and page.locator(GO).inner_text() == "🖨️ Print 2 labels"
    no_errors(page)


def test_print_waits_while_a_ticked_label_is_being_drawn(isolated_page):
    page = queue_page(isolated_page, [S57])
    _hold_preview(page)
    _fcc_queue(page, [S57, S58])                                  # a label queued while the window is up
    page.wait_for_function("() => !!window.__release")
    assert _off(page) and page.locator(GO).get_attribute("title") == "Drawing the labels as they print…"
    _press_anyway(page, GO)
    assert _prints(page) == []
    page.locator(tick("spool:58")).click()                        # unticked, it holds nothing up
    assert not _off(page) and page.locator(GO).inner_text() == "🖨️ Print 1 label"
    page.locator(tick("spool:58")).click()
    assert _off(page)
    _release_preview(page)
    page.wait_for_function("(s) => document.querySelector(s).textContent === '🖨️ Print 2 labels'", arg=GO)
    assert not _off(page)
    no_errors(page)


def test_a_drawing_that_comes_late_shows_on_its_own_row_only(isolated_page):
    page = queue_page(isolated_page, [S57, S58], labels=LABELS[:2] + [_lab("spool:59", qr="ID:59")])
    _hold_preview(page)
    _fcc_queue(page, [S57, S58, S59])
    page.wait_for_function("() => !!window.__release")
    page.locator(pick("spool:59")).click()
    assert page.locator(PREVIEW + " .fcc-pq-pv-wait").inner_text() == "Drawing its labels…"
    page.locator(pick("spool:58")).click()
    _release_preview(page)
    page.wait_for_function("(s) => document.querySelector(s).textContent === '🖨️ Print 3 labels'", arg=GO)
    assert _caption(page) == "#58"
    page.locator(pick("spool:59")).click()
    assert _caption(page) == "#59"
    no_errors(page)


def test_a_drawing_that_comes_after_the_window_closed_changes_nothing(isolated_page):
    page = queue_page(isolated_page, [S57], open_=False)
    _hold_preview(page)
    page.evaluate("() => window.openQueueModal()")
    page.wait_for_function("() => !!window.__release")
    page.evaluate("() => { window.__first = window.__release; window.__release = null; }")
    close_queue(page)
    page.evaluate("() => { window.openQueueModal(); }")           # opened again: it asks afresh
    page.wait_for_function("() => !!window.__release")
    page.evaluate("() => window.__first()")
    assert _off(page) and page.locator(SUB).inner_text().startswith("Drawing")
    _release_preview(page)
    drawn(page)
    assert not _off(page) and _caption(page) == "#57"
    no_errors(page)


def test_a_print_fcc_refuses_as_changed_draws_again_and_says_why(isolated_page):
    page = queue_page(isolated_page, [S57, S58])
    msg = "The print queue changed since this window drew it, so nothing was printed."
    page.evaluate("(m) => { window.__ans.make = { status: 409, body: { success: false, error: 'changed', msg: m } }; }", msg)
    page.locator(GO).click()
    page.wait_for_function("(s) => !document.querySelector(s).hidden && !/^Sending/.test(document.querySelector(s).textContent)",
                           arg=NOTICE)
    assert page.locator(NOTICE).inner_text() == msg and _toasts(page) == [(msg, "warning", 7000)]
    assert len(reqs(page, "GET", "/api/labels/preview")) == 2 and _ticks(page) == {"spool:57": True, "spool:58": True}
    assert not _off(page) and len(_prints(page)) == 1
    no_errors(page)


def test_print_with_no_answer_says_fcc_cant_tell_and_keeps_the_labels(isolated_page):
    page = queue_page(isolated_page, [S57])
    page.evaluate("() => { window.__ans.make = { network: true }; }")
    page.locator(GO).click()
    _wait_toasts(page, 1)
    msg, tone, ms = _toasts(page)[0]
    assert "can't tell whether the labels were sent" in msg and (tone, ms) == ("warning", 7000)
    assert page.locator(NOTICE).inner_text() == msg and page.locator(NOTICE).get_attribute("data-tone") == "warn"
    assert _ticks(page) == {"spool:57": True} and not _off(page) and _focus(page) == "btn-queue-print"
    no_errors(page)


# --- a row whose label printed ---------------------------------------------------------------------

def test_a_printed_row_stays_in_its_place_until_the_window_closes(isolated_page):
    taken = _follows("j1", [S57, S58], [{"key": "spool:57", "stays": 1, "finishing": 1}, {"key": "spool:58", "stays": 1}],
                     in_flight={"key": "spool:57", "copy": 1, "part": 0, "parts": 1, "nth": 1})
    page = queue_page(isolated_page, [S57, S58, S59], labels=LABELS[:2] + [_lab("spool:59", qr="ID:59")], jobs=[taken])
    page.wait_for_selector(row("spool:57") + "[data-pq-held]")
    _fcc_queue(page, [S58, S59])                                  # FCC took #57 off as it came out
    page.wait_for_selector(row("spool:57") + "[data-queue-done]")
    assert keys_drawn(page) == ["spool:57", "spool:58", "spool:59"]
    ended = _follows("j1", [S57, S58], [{"key": "spool:57", "printed": 1}, {"key": "spool:58", "printed": 1}],
                     st="printed", done_at=1001)
    _fcc_says(page, [ended])
    _fcc_queue(page, [S59])
    page.wait_for_selector(row("spool:58") + "[data-queue-done]")
    assert keys_drawn(page) == ["spool:57", "spool:58", "spool:59"]
    for key in ("spool:57", "spool:58"):
        assert page.locator(row(key) + " .fcc-queue-mark").inner_text() == "✓ printed"
        assert page.locator(again(key)).is_visible()
        assert page.locator(row(key) + " [data-queue-remove]," + tick(key)).count() == 0
    assert page.locator(GO).inner_text() == "🖨️ Print 1 label"   # #59 alone
    page.locator(pick("spool:57")).click()
    assert _caption(page) == "#57" and "As it printed." in page.locator(PREVIEW).inner_text()
    _fcc_says(page, [])                                           # FCC lists the job no more
    assert keys_drawn(page) == ["spool:57", "spool:58", "spool:59"]
    close_queue(page)
    open_queue(page, 1)
    assert keys_drawn(page) == ["spool:59"]
    no_errors(page)


def _printed_page(isolated_page, item, labels, job_labels, sets=None, more=()):
    """The window up on `item` (and `more`), whose label a job prints while it is up."""
    job = _follows("j1", job_labels, [{"key": f"{lb['type']}:{lb['id']}", "copies": lb.get("copies", 1),
                                       "stays": lb.get("copies", 1), "finishing": 1} for lb in job_labels],
                   in_flight={"key": f"{job_labels[0]['type']}:{job_labels[0]['id']}", "copy": 1, "part": 0, "parts": 1, "nth": 1})
    page = queue_page(isolated_page, [item, *more], labels=labels, jobs=[job], sets=sets)
    key = f"{item['type']}:{item['id']}"
    page.wait_for_selector(row(key) + "[data-pq-held]")
    _fcc_says(page, [_follows("j1", job_labels, [{"key": f"{lb['type']}:{lb['id']}", "copies": lb.get("copies", 1),
                                                  "printed": lb.get("copies", 1)} for lb in job_labels],
                              st="printed", done_at=1001)])
    _fcc_queue(page, list(more))
    page.wait_for_selector(row(key) + "[data-queue-done]")
    return page


def test_print_again_puts_a_spool_back_at_one_copy(isolated_page):
    page = _printed_page(isolated_page, dict(S57, copies=3), LABELS[:1], [_lab_of(S57, 3)])
    page.locator(again("spool:57")).click()
    page.wait_for_selector(row("spool:57") + ":not([data-queue-done])")
    assert _adds(page) == [[S57]]                                 # no copies: ×1
    assert page.locator(row("spool:57") + " .fcc-queue-copy-n").inner_text() == "×1"
    assert page.evaluate("window.__serverQueue") == [S57]
    no_errors(page)


PART_LABELS = [{"id": f"SHELF-1|location:{m}", "type": "part", "display": m, **({"copies": c} if c > 1 else {})}
               for m, c in (("SHELF-1", 1), ("SHELF-1-A", 2))]
# The place's own plan (label_sets.preview): what FCC would print of it afresh.
PLAN = """(plan) => { const before = window.fetch; window.__planAsks = 0;
    window.fetch = function (url) {
        if (String(url).indexOf('/api/label_sets/preview?id=SHELF-1') === 0) {
            window.__planAsks += 1;
            return new Promise((r) => { window.__plan = () => r({ ok: true, status: 200, headers: { get: () => null },
                json: () => Promise.resolve(plan) }); if (!window.__holdPlan) window.__plan(); });
        }
        return before.apply(this, arguments); }; }"""


def _printed_place(isolated_page):
    """SHELF-1's own label and SHELF-1-A's ×2 printed; SHELF-1-B was at ×0."""
    sets = {"SHELF-1": _view(3, "3 labels", members=[_member("SHELF-1", 1), _member("SHELF-1-A", 2), _member("SHELF-1-B", 0)])}
    page = _printed_page(isolated_page, PLACE, PLACE_LABELS[:2], PART_LABELS, sets=sets)
    page.evaluate(PLAN, {"success": True, "members": [_member("SHELF-1", 1), _member("SHELF-1-A", 1), _member("SHELF-1-B", 1)]})
    return page


def test_print_again_puts_a_place_back_at_the_counts_its_job_printed(isolated_page):
    page = _printed_place(isolated_page)
    page.locator(again("location:SHELF-1")).click()
    _wait_toasts(page, 1)
    assert _adds(page) == [[{"id": "SHELF-1", "type": "location", "display": "SHELF-1", "mode": "set", "counts": {
        "location:SHELF-1": 1, "location:SHELF-1-A": 2, "location:SHELF-1-B": 0}}]]
    assert _toasts(page) == [("SHELF-1's 3 labels are back in the print queue, as they printed.", "success", 4000)]
    assert page.locator(choose("location:SHELF-1")).is_visible() and page.locator(again("location:SHELF-1")).count() == 0
    no_errors(page)


def test_a_double_click_on_print_again_queues_the_label_once(isolated_page):
    page = _printed_page(isolated_page, S57, LABELS[:1], [S57])
    _double_click(page, again("spool:57"))
    page.wait_for_selector(row("spool:57") + ":not([data-queue-done])")
    assert _adds(page) == [[S57]] and page.evaluate("window.__serverQueue") == [S57]
    assert page.locator(REMOVE_CONFIRM).count() == 0              # its ❌ lies there now
    no_errors(page)


def test_a_double_enter_on_print_again_leaves_the_keyboard_on_the_row(isolated_page):
    page = _printed_page(isolated_page, S57, LABELS[:1], [S57])
    page.locator(again("spool:57")).focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    page.wait_for_selector(row("spool:57") + ":not([data-queue-done])")
    assert _adds(page) == [[S57]] and _focus(page) == "spool:57 row"
    no_errors(page)


# --- 🗑️ Clear -----------------------------------------------------------------------------------------

def test_clear_asks_first_opening_on_cancel_and_cancel_changes_nothing(isolated_page):
    page = queue_page(isolated_page, QUEUE)
    page.locator(CLEAR).click()
    _asked(page, CLEAR_CONFIRM)
    text = page.locator(CLEAR_CONFIRM).inner_text()
    assert "Clear the print queue?" in text and "All 3 labels leave the print queue, and none of them prints." in text
    page.keyboard.press("Enter")
    page.wait_for_selector(CLEAR_CONFIRM, state="detached")
    assert keys_drawn(page) == ["spool:57", "spool:58", "location:SHELF-1"]
    assert reqs(page, "POST", "/api/state/queue") == []
    assert page.evaluate("document.activeElement.hasAttribute('data-pq-clear')")
    page.wait_for_timeout(750)                                    # not a double Enter's second press
    page.keyboard.press("Enter")                                  # asked again, Escape is Cancel, the window stays
    _asked(page, CLEAR_CONFIRM)
    page.keyboard.press("Escape")
    page.wait_for_selector(CLEAR_CONFIRM, state="detached")
    assert page.locator(WINDOW).is_visible() and reqs(page, "POST", "/api/state/queue") == []
    no_errors(page)


def test_clears_yes_empties_the_queue_and_a_double_click_on_clear_never_reaches_it(isolated_page):
    page = queue_page(isolated_page, [S57, S58])
    page.evaluate("() => { delete window.fccQuestionArmMs; }")    # the real 700 ms
    _double_click(page, CLEAR)
    _asked(page, CLEAR_CONFIRM)
    page.locator(CLEAR_CONFIRM + ' [data-dc="yes"]').click()      # too soon: it takes no click yet
    assert reqs(page, "POST", "/api/state/queue") == [] and page.locator(CLEAR_CONFIRM).is_visible()
    page.locator(CLEAR_CONFIRM + ' [data-dc="yes"]').focus()
    page.keyboard.press("Enter")                                  # a key's press never waits
    page.wait_for_function("() => window.__serverQueue.length === 0")
    page.wait_for_function("(s) => document.querySelectorAll(s).length === 0", arg=ROWS)
    # The labels its question counted, and no other (the review of 70d.1).
    assert [(r["u"], r["body"]) for r in reqs(page, "POST", "/api/state/queue")] == [
        ("/api/state/queue/remove", {"keys": ["spool:57", "spool:58"]})]
    assert "Your print queue is empty." in page.locator(WINDOW).inner_text()
    assert page.locator(SUB).inner_text() == "Nothing to print." and _off(page)
    page.locator(CLEAR).click()                                   # nothing to ask about
    assert page.locator(CLEAR_CONFIRM).count() == 0
    no_errors(page)


# --- the dropdowns and a scanner -----------------------------------------------------------------------

def test_a_scans_letters_move_neither_the_printer_nor_the_look(isolated_page):
    printers = [PRINTERS[0], dict(PRINTERS[1], name="Living room"), {"id": "p3", "name": "Office", "made_at": 902,
                                                                  "seen_at": 998, "helper_says": ""}]
    page = queue_page(isolated_page, [S57], printers=printers)
    page.locator(PRINTER).select_option("p1")
    asked = len(reqs(page, "GET", "/api/labels/preview"))
    for sel, text in ((PRINTER, "LOC:OLD-1"), (LOOK, "today"), (PRINTER, "lo"), (LOOK, "ID:57")):
        page.locator(sel).focus()
        page.keyboard.type(text)
        if ":" in text:
            page.keyboard.press("Enter")
            assert [page.locator(PRINTER).input_value(), page.locator(LOOK).input_value()] == ["p1", "r"], text
        else:                                                     # a person's jump, put back by hand
            page.locator(sel).select_option("p1" if sel == PRINTER else "r")
            page.locator(GO).focus()
    assert _prints(page) == [] and page.locator(WINDOW).is_visible()
    # No label was drawn again in another look by a scan.
    looks = {r["u"].split("look=")[-1] for r in reqs(page, "GET", "/api/labels/preview")[asked:]}
    assert "copy" not in looks
    no_errors(page)


def test_the_look_draws_every_label_again_and_goes_with_the_print(isolated_page):
    page = queue_page(isolated_page, [S57])
    page.locator(LOOK).select_option("copy")
    page.wait_for_function("() => window.__req.some((r) => /look=copy/.test(r.u))")
    drawn(page)
    page.locator(GO).click()
    page.wait_for_function("() => window.__req.some((r) => r.u === '/api/label_jobs' && r.method === 'POST')")
    assert _prints(page)[0]["look"] == "copy"
    no_errors(page)


def test_with_two_printers_and_none_remembered_print_waits_for_a_pick(isolated_page):
    page = queue_page(isolated_page, [S57], printers=PRINTERS)
    page.wait_for_function("(s) => document.querySelector(s).options.length === 3", arg=PRINTER)
    assert _off(page) and page.locator(GO).get_attribute("title") == "Pick a label printer first."
    _press_anyway(page, GO)
    assert _prints(page) == []
    page.locator(PRINTER).select_option("p1")
    assert not _off(page) and page.locator(STATE).inner_text() == LOOK_HELPER_OK
    no_errors(page)


# --- the keyboard, through redraws -----------------------------------------------------------------------

def test_the_keyboard_stays_on_a_rows_control_through_a_redraw(isolated_page):
    page = queue_page(isolated_page, [S57, S58, PLACE], labels=LABELS[:2] + PLACE_LABELS, sets=PLACE_SETS)
    page.wait_for_function("(s) => document.querySelector(s).textContent.includes('4 labels')", arg=row("location:SHELF-1"))
    controls = [("spool:58", '[data-pq-tick]', "tick"), ("spool:58", '[data-pq-pick]', "pick"),
                ("spool:58", '[data-queue-copies="1"]', "copies 1"), ("spool:58", '[data-queue-copies="-1"]', "copies -1"),
                ("spool:58", '[data-queue-remove]', "remove"), ("location:SHELF-1", '[data-pq-choose]', "choose"),
                ("location:SHELF-1", '[data-queue-remove]', "remove")]
    queue = [S57, S58, PLACE]
    for i, (key, sel, want) in enumerate(controls):
        page.locator(row(key) + " " + sel).focus()
        # Every row drawn again, by a label queued in front, then taken off, by another window.
        queue = [S59] + queue if i % 2 == 0 else queue[1:]
        _fcc_queue(page, queue)
        page.wait_for_function("([s, n]) => document.querySelectorAll(s).length === n", arg=[ROWS, len(queue)])
        assert _focus(page) == f"{key} {want}"
    no_errors(page)


def test_a_minus_and_a_plus_keep_the_keyboard_to_the_end_of_their_range(isolated_page):
    page = queue_page(isolated_page, [dict(S57, copies=2)], labels=LABELS[:1])
    page.locator(row("spool:57") + ' [data-queue-copies="-1"]').focus()
    for _ in range(3):
        page.keyboard.press("Enter")
        assert _focus(page) == "spool:57 copies -1"
    assert page.locator(row("spool:57") + " .fcc-queue-copy-n").inner_text() == "×1"
    assert [r["body"] for r in reqs(page, "POST", "/api/state/queue/copies")] == [{"key": "spool:57", "add": -1}]
    no_errors(page)


def test_a_row_another_window_took_off_leaves_the_keyboard_on_the_list(isolated_page):
    """Never on the next row's ❌ or +, nor on 🖨️ Print, 🗑️ Clear or 📄 Export."""
    page = queue_page(isolated_page, [S57, S58], labels=LABELS[:2])
    page.locator(row("spool:57") + " [data-queue-remove]").focus()
    _fcc_queue(page, [S58])
    page.wait_for_function("(s) => document.querySelectorAll(s).length === 1", arg=ROWS)
    assert _focus(page) == "queue-list-items"
    page.keyboard.press("Enter")
    page.keyboard.press(" ")
    assert reqs(page, "POST", "/api/state/queue") == [] and page.locator(REMOVE_CONFIRM).count() == 0
    no_errors(page)


def test_a_row_that_printed_keeps_the_keyboard_on_the_row_not_on_print_again(isolated_page):
    job = _follows("j1", [S57], [{"key": "spool:57", "stays": 1, "finishing": 1}],
                   in_flight={"key": "spool:57", "copy": 1, "part": 0, "parts": 1, "nth": 1})
    page = queue_page(isolated_page, [S57, S58], labels=LABELS[:2], jobs=[job])
    page.wait_for_selector(row("spool:57") + "[data-pq-held]")
    page.locator(row("spool:57") + ' [data-queue-copies="1"]').focus()
    _fcc_queue(page, [S58])
    page.wait_for_selector(row("spool:57") + "[data-queue-done]")
    assert _focus(page) == "spool:57 row"
    page.keyboard.press("Enter")
    page.keyboard.press(" ")
    assert _adds(page) == [] and reqs(page, "POST", "/api/state/queue") == []
    no_errors(page)


def test_a_drawing_never_takes_the_keyboard_from_where_the_person_put_it(isolated_page):
    page = queue_page(isolated_page, [S57], labels=LABELS[:2])
    page.locator(pick("spool:57")).focus()
    _fcc_queue(page, [S57, S58])
    page.wait_for_function("(s) => document.querySelector(s).textContent === '🖨️ Print 2 labels'", arg=GO)
    assert _focus(page) == "spool:57 pick"
    no_errors(page)


def test_a_step_button_that_goes_away_leaves_the_keyboard_in_the_preview(isolated_page):
    """Another window took SHELF-1 off and queued #58: › went with SHELF-1's preview. The preview
    keeps the keyboard whether or not it is long enough to scroll (Chromium lets the keyboard into
    a box that scrolls: a short preview dropped it on the page)."""
    page = queue_page(isolated_page, [S57, PLACE], labels=LABELS[:2] + PLACE_LABELS, sets=PLACE_SETS)
    page.add_style_tag(content=PREVIEW + " { overflow:visible !important; }")
    page.locator(pick("location:SHELF-1")).click()
    page.locator(PREVIEW + ' [data-pq-step="1"]').focus()
    _fcc_queue(page, [S57, S58])
    page.wait_for_function("(s) => document.querySelector(s).textContent === '🖨️ Print 2 labels'", arg=GO)
    assert page.evaluate("(s) => document.activeElement === document.querySelector(s)", PREVIEW)
    page.keyboard.press("Enter")
    assert _prints(page) == []
    no_errors(page)


def test_a_label_queued_meanwhile_leaves_the_list_where_it_was_scrolled(isolated_page):
    many = [{"id": n, "type": "spool", "display": f"#{n}"} for n in range(100, 140)]
    page = queue_page(isolated_page, many, labels=[_lab(f"spool:{n}", qr=f"ID:{n}") for n in range(100, 141)])
    page.evaluate("(s) => { document.querySelector(s).scrollTop = 600; }", LIST)
    _fcc_queue(page, many + [{"id": 140, "type": "spool", "display": "#140"}])
    page.wait_for_function("(s) => document.querySelector(s).textContent === '🖨️ Print 41 labels'", arg=GO)
    assert page.evaluate("(s) => document.querySelector(s).scrollTop", LIST) == 600
    no_errors(page)


# --- a second press ------------------------------------------------------------------------------------------

def test_a_double_press_on_print_makes_one_job(isolated_page):
    page = queue_page(isolated_page, [S57])
    _made_job(page, _job("j1", "waiting"))
    _double_click(page, GO)
    page.wait_for_selector(row("spool:57") + "[data-pq-held]")
    page.locator(GO).focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    assert len(_prints(page)) == 1
    no_errors(page)


def test_a_double_enter_on_print_while_the_answer_is_out_makes_one_job(isolated_page):
    page = queue_page(isolated_page, [S57])
    page.evaluate("() => { window.__release = null; window.__ans.make.hold = true; }")
    page.locator(GO).focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    page.wait_for_function("() => !!window.__release")
    assert len(_prints(page)) == 1 and _off(page) and _focus(page) == "btn-queue-print"
    page.evaluate("(job) => { window.__ans.make.body.jobs = [job]; window.__ans.jobs.body.jobs = [job]; window.__release(); }", _job("j1", "waiting"))
    page.wait_for_selector(row("spool:57") + "[data-pq-held]")
    assert len(_prints(page)) == 1
    no_errors(page)


def test_a_double_click_on_choose_labels_opens_the_places_window_once(isolated_page):
    page = queue_page(isolated_page, [PLACE], labels=PLACE_LABELS, sets=PLACE_SETS)
    page.evaluate("() => { window.__opened = []; window.openPlaceLabels = (o) => { window.__opened.push([o.id, o.host.id]); return {}; }; }")
    _double_click(page, choose("location:SHELF-1"))
    assert page.evaluate("window.__opened") == [["SHELF-1", "queueModal"]]
    no_errors(page)


def test_a_double_press_on_a_rows_remove_takes_nothing_off(isolated_page):
    page = queue_page(isolated_page, [S57, S58], labels=LABELS[:2])
    page.evaluate("() => { delete window.fccQuestionArmMs; }")
    _double_click(page, row("spool:57") + " [data-queue-remove]")
    _asked(page, REMOVE_CONFIRM)
    page.keyboard.press("Escape")
    page.wait_for_selector(REMOVE_CONFIRM, state="detached")
    page.locator(row("spool:57") + " [data-queue-remove]").focus()
    page.keyboard.press("Enter")                                  # it opens on Cancel
    _asked(page, REMOVE_CONFIRM)
    page.keyboard.press("Enter")
    page.wait_for_selector(REMOVE_CONFIRM, state="detached")
    assert keys_drawn(page) == ["spool:57", "spool:58"] and reqs(page, "POST", "/api/state/queue") == []
    assert _focus(page) == "spool:57 remove"
    no_errors(page)


def test_opening_the_window_while_it_is_up_changes_nothing(isolated_page):
    page = queue_page(isolated_page, [S57, S58], labels=LABELS[:2])
    page.locator(tick("spool:57")).click()
    page.locator(pick("spool:58")).click()
    page.locator(pick("spool:58")).focus()
    before = len(page.evaluate("window.__req"))
    page.evaluate("() => window.openQueueModal()")
    assert (_ticks(page), _caption(page), _focus(page)) == ({"spool:57": False, "spool:58": True}, "#58", "spool:58 pick")
    sent = [r["u"] for r in page.evaluate("window.__req")[before:] if not r["u"].startswith("/api/label_jobs")]
    assert sent == [] and page.locator(GO).inner_text() == "🖨️ Print 1 label"
    no_errors(page)


# --- product bugs found writing these (2026-12-23): red until each is fixed ----------------------------

def test_a_look_picked_while_the_labels_are_drawn_ends_drawn_in_it(isolated_page):
    page = queue_page(isolated_page, [S57], open_=False)
    _hold_preview(page)
    page.evaluate("() => window.openQueueModal()")
    page.wait_for_function("() => !!window.__release")
    page.locator(LOOK).select_option("copy")
    _release_preview(page)
    page.wait_for_function("(s) => document.querySelector(s).textContent === '🖨️ Print 1 label'", arg=GO, timeout=4000)
    assert not _off(page) and page.locator(LOOK).input_value() == "copy"
    assert "look=copy" in reqs(page, "GET", "/api/labels/preview")[-1]["u"]
    no_errors(page)


def test_a_label_put_back_with_print_again_is_ticked(isolated_page):
    page = _printed_page(isolated_page, S57, LABELS[:1], [S57])
    page.locator(again("spool:57")).click()
    page.wait_for_selector(row("spool:57") + ":not([data-queue-done])")
    assert _ticks(page) == {"spool:57": True}
    assert page.locator(GO).inner_text() == "🖨️ Print 1 label" and not _off(page)
    no_errors(page)


def test_a_label_its_job_left_out_never_reads_printed(isolated_page):
    """Another window took #58 off while its job waited: FCC left it out, and the job ended
    'printed' with #57's label alone."""
    page = queue_page(isolated_page, [S57, S58], labels=LABELS[:2], jobs=[_job("j1", "waiting", labels=[S57, S58])])
    page.wait_for_selector(row("spool:58") + "[data-pq-held]")
    _fcc_queue(page, [S57])
    page.wait_for_function("(s) => document.querySelectorAll(s).length === 1", arg=ROWS)
    _fcc_says(page, [_follows("j1", [S57, S58], [{"key": "spool:57", "printed": 1},
                                                 {"key": "spool:58", "left_out": 1, "why": "removed"}],
                              st="printed", done_at=1001)])
    _fcc_queue(page, [])
    page.wait_for_selector(row("spool:57") + "[data-queue-done]")
    assert keys_drawn(page) == ["spool:57"]
    no_errors(page)


def test_a_row_picked_with_the_arrows_is_scrolled_into_view(isolated_page):
    many = [{"id": n, "type": "spool", "display": f"#{n}"} for n in range(100, 140)]
    page = queue_page(isolated_page, many, labels=[_lab(f"spool:{i['id']}", qr=f"ID:{i['id']}") for i in many])
    page.locator(pick("spool:100")).focus()
    for _ in range(30):
        page.keyboard.press("ArrowDown")
    assert (_focus(page), _caption(page)) == ("spool:130 pick", "#130")
    seen = page.evaluate("""(s) => { const l = document.querySelector(s).getBoundingClientRect();
        const r = document.activeElement.getBoundingClientRect(); return r.top >= l.top - 1 && r.bottom <= l.bottom + 1; }""", LIST)
    assert seen, "the picked row, and the keyboard on it, are out of the list's view"
    no_errors(page)


def test_a_printed_row_keeps_its_place_when_the_queue_is_read_before_the_jobs(isolated_page):
    """A job through Windows takes its labels off the queue all at once: the page reads the
    queue every 2 s and the jobs every 3 s, so for a moment it knows only that they went."""
    job = dict(_job("j1", "taken", labels=[S57]), way="driver", follows=False, can_cancel=True)
    page = queue_page(isolated_page, [S57, S58], labels=LABELS[:2], jobs=[job])
    page.wait_for_selector(row("spool:57") + "[data-pq-held]")
    page.locator(pick("spool:57")).click()
    page.evaluate("(j) => { window.__ans.jobs = { network: true, status: 200, body: window.__ans.jobs.body }; }", None)
    _fcc_queue(page, [S58])
    page.evaluate("() => { window.__ans.jobs.network = false; }")
    _fcc_says(page, [dict(job, state="printed", done_at=1001, can_cancel=False)])
    page.wait_for_selector(row("spool:57") + "[data-queue-done]")
    assert keys_drawn(page) == ["spool:57", "spool:58"]
    no_errors(page)


def test_a_double_enter_on_the_title_bars_queue_button_prints_nothing(isolated_page):
    """The old print window left Enter and Space alone for 700 ms when a key opened it: the
    second press of a double Enter landed on Print, which had the keyboard by then."""
    page = queue_page(isolated_page, [S57], open_=False,
                      html='<button id="btn-queue-count" onclick="openQueueModal()">🛒 Queue</button>')
    # The usual order: FCC lists its printers at once, and the labels are drawn a moment later.
    _hold_preview(page)
    page.locator("#btn-queue-count").focus()
    page.keyboard.press("Enter")
    page.wait_for_function("(s) => document.querySelector(s).value === 'p1'", arg=PRINTER)
    page.wait_for_function("() => !!window.__release")
    _release_preview(page)
    page.wait_for_function("(s) => document.querySelector(s).getAttribute('aria-disabled') !== 'true'", arg=GO)
    page.keyboard.press("Enter")                                  # well under 700 ms after the first
    assert _prints(page) == []
    no_errors(page)


def test_a_double_enter_on_a_places_print_again_adds_it_once(isolated_page):
    page = _printed_place(isolated_page)
    page.evaluate("() => { window.__holdPlan = true; window.__plans = 0; }")
    page.locator(again("location:SHELF-1")).focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    page.wait_for_function("() => !!window.__plan")
    assert page.evaluate("window.__planAsks") == 1, "the second press asked, and would add it, again"
    page.evaluate("() => window.__plan()")
    _wait_toasts(page, 1)
    assert len(_adds(page)) == 1
    no_errors(page)


def test_a_printer_picked_by_its_letter_survives_the_next_read_of_the_jobs(isolated_page):
    page = queue_page(isolated_page, [S57], printers=PRINTERS)
    page.wait_for_function("(s) => document.querySelector(s).options.length === 3", arg=PRINTER)
    page.locator(PRINTER).focus()
    page.keyboard.type("L")                                       # "Living room", as the browser jumps
    assert page.locator(PRINTER).input_value() == "p2"
    page.evaluate("() => window.readLabelJobs()")                 # read every 3 s while the window is up
    page.locator(pick("spool:57")).focus()                        # the pick is the person's: it counts now
    assert page.locator(PRINTER).input_value() == "p2"
    no_errors(page)


def test_a_draw_that_works_takes_back_the_words_of_the_one_that_failed(isolated_page):
    page = queue_page(isolated_page, [S57], labels=LABELS[:2], open_=False)
    page.evaluate("() => { window.__ans.preview.network = true; window.openQueueModal(); }")
    page.wait_for_function("(s) => /couldn't be drawn/.test(document.querySelector(s).textContent)", arg=NOTICE)
    page.evaluate("() => { window.__ans.preview.network = false; }")
    _fcc_queue(page, [S57, S58])                                  # the next change draws them all
    page.wait_for_function("(s) => document.querySelector(s).textContent === '🖨️ Print 2 labels'", arg=GO)
    assert not page.locator(NOTICE).is_visible(), page.locator(NOTICE).inner_text()
    no_errors(page)


def test_a_queue_whose_labels_couldnt_be_drawn_never_says_nothing_to_print(isolated_page):
    page = queue_page(isolated_page, [S57], open_=False)
    page.evaluate("() => { window.__ans.preview.network = true; window.openQueueModal(); }")
    page.wait_for_function("(s) => /couldn't be drawn/.test(document.querySelector(s).textContent)", arg=NOTICE)
    assert page.locator(SUB).inner_text() != "Nothing to print."
    assert page.locator(GO).get_attribute("title") != "Tick a label to print it."   # #57 is ticked
    no_errors(page)


def test_a_printed_labels_preview_says_the_copies_it_printed(isolated_page):
    page = _printed_page(isolated_page, dict(S57, copies=3), LABELS[:1], [_lab_of(S57, 3)])
    page.locator(pick("spool:57")).click()
    text = page.locator(PREVIEW).inner_text()
    assert "As it printed." in text and "×1" not in text, text
    no_errors(page)


def test_a_stop_answered_by_a_key_never_hands_the_keyboard_to_print(isolated_page):
    """Print prints the queue now; it opened a window when Group 70b.7 gave it the keyboard."""
    job = _follows("j1", [dict(S57, copies=3)], [{"key": "spool:57", "copies": 3, "stays": 3, "finishing": 1}],
                   in_flight={"key": "spool:57", "copy": 1, "part": 0, "parts": 1, "nth": 1})
    page = queue_page(isolated_page, [dict(S57, copies=3), S58], labels=LABELS[:2], jobs=[job])
    page.wait_for_selector(row("spool:57") + "[data-pq-held]")
    stopping = dict(job, cancel_asked=True, can_cancel=False)
    page.evaluate("(j) => { window.__ans.act.body.job = j; }", stopping)
    page.locator(JOBS + ' [data-lj-act="cancel"]').focus()
    page.keyboard.press("Enter")
    page.wait_for_selector("#fcc-label-stop-question")
    # It has the keyboard: a busy page hands it over a moment after it is drawn, and a key
    # pressed before that asked again.
    page.wait_for_function("() => document.activeElement.dataset.ls === 'keep'")
    # Past the question's own quiet time (700 ms after the key that opened it).
    page.evaluate("() => { const now = Date.now.bind(Date); Date.now = () => now() + 1000; }")
    page.evaluate("(j) => { window.__ans.act.jobs = [j]; }", stopping)
    page.keyboard.press("Enter")                                  # Stop: keep them
    _wait_toasts(page, 1)
    assert _focus(page) != "btn-queue-print"
    no_errors(page)


def test_a_double_click_on_print_never_prints_a_queue_that_changed_under_it(isolated_page):
    page = queue_page(isolated_page, [S57])
    page.evaluate("""() => { window.__ans.make = { status: 409, body: { success: false, error: 'changed',
        msg: 'The print queue changed since this window drew it, so nothing was printed.' } }; }""")
    x, y = _centre(page, GO)
    page.mouse.click(x, y)
    page.wait_for_function("(s) => /changed since/.test(document.querySelector(s).textContent)", arg=NOTICE)
    page.mouse.down(click_count=2)                                # the double click's second press, under 700 ms after
    page.mouse.up(click_count=2)
    assert len(_prints(page)) == 1
    no_errors(page)


def test_a_queue_of_one_deleted_spool_can_be_cleared_by_print_as_it_says(isolated_page):
    page = queue_page(isolated_page, [S57], labels=[], open_=False)
    page.evaluate("() => { window.__ans.preview.body.gone = [{ key: 'spool:57', why: 'no longer in Spoolman' }]; }")
    open_queue(page, 1)
    assert "leaves the print queue when the printer takes the job" in page.locator(PREVIEW).inner_text()
    assert not _off(page), page.locator(GO).get_attribute("title")
    no_errors(page)


def test_a_label_queued_meanwhile_never_hands_the_keyboard_to_print(isolated_page):
    """Print has the keyboard once the window's labels are first drawn, never at a later draw:
    #57's row went with its ❌ answered by a key, and another window queued #59."""
    page = queue_page(isolated_page, [S57, S58], labels=LABELS[:2] + [_lab("spool:59", qr="ID:59")])
    page.locator(row("spool:57") + " [data-queue-remove]").focus()
    page.keyboard.press("Enter")
    _asked(page, REMOVE_CONFIRM)
    page.locator(REMOVE_CONFIRM + ' [data-dc="yes"]').focus()
    page.keyboard.press("Enter")
    page.wait_for_function("(s) => document.querySelectorAll(s).length === 1", arg=ROWS)
    _fcc_queue(page, [S58, S59])
    page.wait_for_function("(s) => document.querySelector(s).textContent === '🖨️ Print 2 labels'", arg=GO)
    page.keyboard.press("Enter")
    assert _prints(page) == [] and _focus(page) != "btn-queue-print"
    no_errors(page)


def test_the_second_space_of_a_double_press_prints_nothing_either_and_a_later_enter_does(isolated_page):
    """The rule above for Space, whose press is its keyup's, and its end: 700 ms after the key that
    opened the window, a person's Enter on Print prints."""
    page = queue_page(isolated_page, [S57], open_=False)
    page.evaluate("""() => { const b = document.createElement('button'); b.id = 'opener'; b.textContent = 'Queue';
        b.addEventListener('click', () => window.openQueueModal()); document.body.prepend(b); b.focus(); }""")
    page.keyboard.press("Space")
    page.wait_for_function("(s) => document.activeElement === document.querySelector(s)", arg=GO)
    page.keyboard.press("Space")
    page.wait_for_timeout(200)
    assert _prints(page) == [] and _focus(page) == "btn-queue-print"
    page.wait_for_timeout(750)
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__req.some((r) => r.method === 'POST' && r.u === '/api/label_jobs')")
    assert [p["keys"] for p in _prints(page)] == [["spool:57"]]
    no_errors(page)


def test_a_click_on_the_queue_button_then_enter_prints(isolated_page):
    """Only a key's double press waits: opened with the mouse, Print has the keyboard and Enter
    prints at once."""
    page = queue_page(isolated_page, [S57], open_=False)
    page.evaluate("""() => { const b = document.createElement('button'); b.id = 'opener'; b.textContent = 'Queue';
        b.style.cssText = 'position:fixed;left:0;top:0'; b.addEventListener('click', () => window.openQueueModal());
        document.body.prepend(b); }""")
    page.locator("#opener").click()
    page.wait_for_function("(s) => document.activeElement === document.querySelector(s)", arg=GO)
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__req.some((r) => r.method === 'POST' && r.u === '/api/label_jobs')")
    no_errors(page)


def test_a_label_no_longer_in_spoolman_says_so_on_its_own_row(isolated_page):
    """Its row was as any other, ticked, and Print's count left it out with no word why; only its
    preview, once picked, said it."""
    page = queue_page(isolated_page, [S57, S58], labels=[_lab("spool:57")], open_=False)
    page.evaluate("() => { window.__ans.preview.body.gone = [{ key: 'spool:58', why: 'no longer in Spoolman' }]; }")
    open_queue(page, 2)
    assert page.locator(row("spool:58") + " .fcc-pq-warn").inner_text() == "It's no longer in Spoolman, so it won't print."
    assert page.locator(row("spool:58")).get_attribute("data-pq-nothing") == "1"
    assert page.locator(row("spool:57") + " .fcc-pq-warn").count() == 0
    assert page.locator(row("spool:57")).get_attribute("data-pq-nothing") is None
    assert contrast_offenders(page.locator(row("spool:58"))) == []
    no_errors(page)


def test_a_printed_row_keeps_the_picture_it_printed_with_through_a_look_change(isolated_page):
    page = queue_page(isolated_page, [S57, S58], labels=[_lab("spool:57"), _lab("spool:58", qr="ID:58")])
    _fcc_says(page, [_job("j1", "taken")])
    _fcc_queue(page, [S58])
    _fcc_says(page, [_job("j1", "printed", done_at=1001)])
    page.wait_for_selector(again("spool:57"))
    page.locator(LOOK).select_option("copy")
    drawn(page)
    page.locator(pick("spool:57")).click()
    assert page.locator(PREVIEW + " img").count() == 1
    assert "didn't draw it" not in page.locator(PREVIEW).inner_text()
    no_errors(page)


def test_a_label_put_back_and_printed_again_by_a_job_that_is_stopped_comes_back_unticked(isolated_page):
    """↻ Print again ticks its label once. When the job that then takes it is stopped, the label
    it gives back is unticked as any other (Print never grows by itself)."""
    page = queue_page(isolated_page, [S57, S58], labels=[_lab("spool:57"), _lab("spool:58", qr="ID:58")])
    _fcc_says(page, [_job("j1", "taken")])
    _fcc_queue(page, [S58])
    _fcc_says(page, [_job("j1", "printed", done_at=1001)])
    page.locator(again("spool:57")).click()
    page.wait_for_selector(tick("spool:57"))
    assert _ticks(page) == {"spool:57": True, "spool:58": True}
    drawn(page)
    page.locator(tick("spool:58")).uncheck()
    _made_job(page, _job("j2", "waiting", made_at=995))
    page.wait_for_selector(GO + ":not([aria-disabled])")
    page.locator(GO).click()
    page.wait_for_selector(row("spool:57") + "[data-pq-held]")
    _fcc_says(page, [_job("j2", "cancelled", done_at=1001)])
    page.wait_for_selector(row("spool:57") + ":not([data-pq-held])")
    assert _ticks(page) == {"spool:57": False, "spool:58": False}
    no_errors(page)


def test_a_press_that_lands_as_the_rows_slide_presses_nothing(isolated_page):
    """The print jobs are above the list: when one ends, its line goes and the rows move up under
    the pointer. A − meant for #58 landed on #59."""
    s59 = {"id": 59, "type": "spool", "display": "#59", "copies": 3}
    page = queue_page(isolated_page, [dict(S57, copies=3), dict(S58, copies=3), s59],
                      labels=[_lab("spool:57"), _lab("spool:58", qr="ID:58"), _lab("spool:59", qr="ID:59")])
    _fcc_says(page, [_job("j1", "taken"), _job("j2", "taken", labels=[dict(S58)])])
    page.evaluate("() => { delete window.fccSlidMs; }")
    page.wait_for_timeout(500)
    minus = row("spool:59") + ' [data-queue-copies="-1"]'
    was = _centre(page, minus)
    # Both jobs end: their lines go, and #59's row moves up.
    page.evaluate("() => { window.__ans.jobs.body.jobs = []; return window.readLabelJobs(); }")
    page.wait_for_function("([s, y]) => document.querySelector(s).getBoundingClientRect().bottom < y",
                           arg=[minus, was[1]])
    page.mouse.click(*_centre(page, minus))
    page.wait_for_timeout(100)
    assert reqs(page, "POST", "/api/state/queue/copies") == [], "a press as the rows slid landed on a row"
    page.wait_for_timeout(450)
    page.mouse.click(*_centre(page, minus))
    page.wait_for_function("() => window.__req.some((r) => r.u === '/api/state/queue/copies')")
    assert [r["body"] for r in reqs(page, "POST", "/api/state/queue/copies")] == [{"key": "spool:59", "add": -1}]
    no_errors(page)


def test_a_press_that_lands_as_the_printers_line_grows_presses_nothing(isolated_page):
    """The printer's line is always there (Derek, 2026-12-23), and FCC changes it by itself: on a
    phone its warning takes more lines, and the rows move down under the finger."""
    page = queue_page(isolated_page, [dict(S57, copies=3), dict(S58, copies=3)], labels=LABELS[:2], size=PHONE)
    page.evaluate("() => { delete window.fccSlidMs; }")
    page.wait_for_timeout(500)
    minus = row("spool:57") + ' [data-queue-copies="-1"]'
    was = _centre(page, minus)
    page.evaluate("() => { window.__ans.jobs.body.printers[0].seen_at = null; return window.readLabelJobs(); }")
    page.wait_for_function("([s, y]) => document.querySelector(s).getBoundingClientRect().top > y", arg=[minus, was[1]])
    page.mouse.click(*_centre(page, minus))
    page.wait_for_timeout(100)
    assert reqs(page, "POST", "/api/state/queue/copies") == [], "a press as the rows slid landed on a row"
    page.wait_for_timeout(450)
    page.mouse.click(*_centre(page, minus))
    page.wait_for_function("() => window.__req.some((r) => r.u === '/api/state/queue/copies')")
    assert [r["body"] for r in reqs(page, "POST", "/api/state/queue/copies")] == [{"key": "spool:57", "add": -1}]
    no_errors(page)


def test_clears_question_is_readable_and_keeps_tab(isolated_page):
    """It was a second Bootstrap window (#clearQueueConfirmModal), held to both by the contrast guard
    and test_modal_focus_trap.py; FCC's danger question (settingsDangerConfirm) since Group 70d.1."""
    page = queue_page(isolated_page, [S57])
    page.locator(CLEAR).click()
    _asked(page, CLEAR_CONFIRM)
    assert contrast_offenders(page.locator(CLEAR_CONFIRM)) == []
    scored = " ".join(o.get("text", "") for o in contrast_offenders(page.locator(CLEAR_CONFIRM), min_ratio=100))
    for words in ("Clear the print queue?", "Clear it", "Cancel"):
        assert words in scored, (words, scored)
    for key in ["Tab"] * 5 + ["Shift+Tab"] * 5:
        page.keyboard.press(key)
        assert page.evaluate("(s) => document.querySelector(s).contains(document.activeElement)", CLEAR_CONFIRM), key
    page.keyboard.press("Escape")
    page.wait_for_selector(CLEAR_CONFIRM, state="detached")
    assert keys_drawn(page) == ["spool:57"]
    no_errors(page)


# --- the look Derek picked, A beside B, one part at a time (2026-12-23) -----------------------

BLUE, YELLOW = "rgb(110, 223, 246)", "rgb(255, 193, 7)"
EMPTY = WINDOW + " #queue-empty-msg"
BOX = """(sels) => sels.map((s) => { const e = document.querySelector(s); if (!e || !e.getClientRects().length) return null;
    const r = e.getBoundingClientRect(); return { x: r.left, y: r.top, right: r.right, bottom: r.bottom }; })"""


def _css(page, selector, prop):
    return page.locator(selector).first.evaluate("(e, p) => getComputedStyle(e)[p]", prop)


def test_the_job_being_printed_is_one_short_line_its_labels_in_its_tooltip(isolated_page):
    """1: "I guess b. I do like the blue on a though. for where it's printing at"."""
    job = _follows("j1", [S57, S58, S59], [{"key": "spool:57", "printed": 1}, {"key": "spool:58", "stays": 1, "finishing": 1},
                                           {"key": "spool:59", "stays": 1}],
                   in_flight={"key": "spool:58", "copy": 1, "part": 0, "parts": 1, "nth": 2})
    page = queue_page(isolated_page, [S58, S59], labels=[LABELS[1], _lab("spool:59", qr="ID:59")], jobs=[job])
    line = JOBS + " .fcc-lj-main"
    page.wait_for_selector(line)
    words = " ".join(page.locator(line).inner_text().split())
    assert words.startswith(look_printing("Computer room", nth="2nd", of=3)), words
    assert "#57" not in words.split("A stop")[0]
    assert page.locator(line).get_attribute("title") == "3 labels: #57, #58, #59"
    assert _css(page, JOBS + " .fcc-lj-state", "color") == BLUE
    assert _css(page, JOBS + " .fcc-lj-row", "borderTopColor") == YELLOW
    # No heading over it: the region is named for a screen reader instead.
    assert "Print jobs" not in page.locator(JOBS).inner_text()
    assert page.locator(JOBS).get_attribute("aria-label") == "Print jobs"
    no_errors(page)


def test_the_tape_line_is_short_and_keeps_the_rest_in_its_tooltip(isolated_page):
    """2: "go with the short one-line version, a while nice, is a bit wordy"."""
    page = queue_page(isolated_page, QUEUE)
    assert page.locator(SUB).inner_text() == look_tape(4, 4, 21.8)
    assert page.locator(SUB).get_attribute("title") == look_tape_tip(4, 4, sizes=2)
    page.locator(tick("location:SHELF-1")).click()
    assert page.locator(SUB).inner_text() == look_tape(2, 4, 9.7)
    assert page.locator(SUB).get_attribute("title") == look_tape_tip(2, 4)
    assert page.locator(SUB + " b").inner_text() == "2 of 4 labels"       # the count stands out
    page.locator(tick("spool:57")).click()
    page.locator(tick("spool:58")).click()                                # nothing ticked: no tape, so no tooltip
    assert "tape" not in page.locator(SUB).inner_text() and not page.locator(SUB).get_attribute("title")
    no_errors(page)


def test_a_metre_of_tape_or_more_reads_in_metres(isolated_page):
    page = queue_page(isolated_page, [dict(S57, copies=10), dict(S58, copies=10), dict(S59, copies=2)],
                      labels=LABELS[:2] + [_lab("spool:59", qr="ID:59")])
    assert page.locator(SUB).inner_text() == look_tape(22, 22, 106.8) == "22 labels, about 1.1 m of tape"
    no_errors(page)


def test_both_boxes_start_level_under_their_headings(isolated_page):
    """3: "go with the lined up boxes": the list wears a name that stays true while its rows go
    from waiting to printing to printed."""
    page = queue_page(isolated_page, QUEUE, size=(1300, 900))
    heads = page.locator(WINDOW + " .fcc-pq-listhead")
    assert [t.split("\n")[0].strip() for t in heads.all_inner_texts()] == [LOOK_LIST_HEAD, "Preview: #57's label"]
    list_, pane, h1, h2 = page.evaluate(BOX, [LIST, PREVIEW, WINDOW + " .fcc-pq-listpane .fcc-pq-listhead > span",
                                              WINDOW + " .fcc-pq-pvpane .fcc-pq-listhead > span"])
    assert abs(list_["y"] - pane["y"]) < 1.5, (list_, pane)
    assert abs(h1["y"] - h2["y"]) < 3 and h2["x"] >= list_["right"], (h1, h2)
    page.locator(pick("location:SHELF-1")).click()
    assert heads.nth(1).inner_text().replace("\u2011", "-") == "Preview: SHELF-1's labels"
    no_errors(page)


def test_the_printers_line_is_there_whether_its_helper_runs_or_not(isolated_page):
    """4: "A and both ... knowing if its available is useful" (where it sits on a desktop:
    test_label_windows_fit_70d_e2e.py)."""
    page = queue_page(isolated_page, QUEUE, size=(1300, 900))
    assert page.locator(STATE).inner_text() == LOOK_HELPER_OK and page.locator(STATE).get_attribute("data-tone") == "ok"
    page.evaluate("() => { window.__ans.jobs.body.printers[0].seen_at = 280; return window.readLabelJobs(); }")
    page.wait_for_selector(STATE + '[data-tone="warn"]')
    assert "may not be running" in page.locator(STATE).inner_text()
    assert contrast_offenders(page.locator(WINDOW + " .fcc-pq-controls")) == []
    page.set_viewport_size({"width": PHONE[0], "height": PHONE[1]})
    pref, state = page.evaluate(BOX, ["#queue-print-pref", STATE])
    assert state["y"] >= pref["bottom"], "on a phone it has a line of its own"
    no_errors(page)


def test_on_a_phone_the_card_setting_stays_above_the_list_with_its_words_whole(isolated_page):
    """5: "A, this should probably be more handy, than at the bottom of a n+ long list"."""
    page = queue_page(isolated_page, QUEUE, size=PHONE)
    pref, list_ = page.evaluate(BOX, ["#queue-print-pref", LIST])
    assert pref["bottom"] < list_["y"], (pref, list_)
    room = page.evaluate("""() => { const s = document.getElementById('queue-print-pref'), c = getComputedStyle(s);
        const x = document.createElement('canvas').getContext('2d'); x.font = c.font;
        return s.clientWidth - parseFloat(c.paddingLeft) - parseFloat(c.paddingRight)
            - Math.max(...Array.from(s.options).map((o) => x.measureText(o.text).width)); }""")
    assert room >= 0, f"its longest choice is cut by {-room:.0f} px"
    no_errors(page)


def test_on_a_phone_one_line_under_an_open_label_says_how_it_prints(isolated_page):
    """6: "B"."""
    page = _printed_page(isolated_page, S57, LABELS[:2], [_lab_of(S57)], more=[S58])
    page.set_viewport_size({"width": PHONE[0], "height": PHONE[1]})
    page.wait_for_function("(s) => !document.querySelector(s).getClientRects().length", arg=PREVIEW)
    for key, said in (("spool:58", "As it prints: 49 mm, ×1"), ("spool:57", "As it printed: 49 mm, ×1")):
        page.locator(pick(key)).click()
        page.wait_for_selector(row(key) + " [data-pq-inline] img")
        words = [w for w in page.locator(INLINE).inner_text().split("\n") if w.strip()]
        # #58 holds a character its font lacks: that note stays, under the line.
        assert words[0] == said and all(w.startswith("⚠️") for w in words[1:]), words
    no_errors(page)


def test_on_a_phone_a_printed_row_closes_the_space_its_tick_had(isolated_page):
    """7: "B" (and 2026-12-22: "Theres a sizable gap on the check mark on phone though")."""
    page = _printed_page(isolated_page, S57, LABELS[:2], [_lab_of(S57)], more=[S58])
    left = [row(k) + " .fcc-q-words" for k in ("spool:57", "spool:58")]
    printed, waiting = page.evaluate(BOX, left)
    assert abs(printed["x"] - waiting["x"]) < 5, "on a desktop the names stay in one line"
    page.set_viewport_size({"width": PHONE[0], "height": PHONE[1]})
    page.wait_for_function("(s) => !document.querySelector(s).getClientRects().length", arg=PREVIEW)
    printed, waiting = page.evaluate(BOX, left)
    edge = page.evaluate(BOX, [row("spool:57")])[0]["x"]
    assert printed["x"] < waiting["x"] - 20 and printed["x"] - edge < 60, (edge, printed, waiting)
    no_errors(page)


def test_an_empty_queue_draws_its_words_and_no_empty_boxes(isolated_page):
    page = queue_page(isolated_page, [S57], size=(1300, 900))
    assert page.locator(LIST).is_visible() and page.locator(PREVIEW).is_visible()
    page.locator(pick("spool:57")).focus()
    _fcc_queue(page, [])
    page.wait_for_selector(EMPTY)
    assert not page.locator(LIST).is_visible() and not page.locator(PREVIEW).is_visible()
    # The keyboard stays in the window, where an Enter presses nothing.
    assert page.evaluate("(s) => document.querySelector(s).contains(document.activeElement)", WINDOW)
    page.keyboard.press("Enter")
    assert page.locator(WINDOW).is_visible() and not _prints(page)
    _fcc_queue(page, [S58])                                       # one comes back: so do both boxes
    page.wait_for_selector(row("spool:58"))
    assert page.locator(LIST).is_visible() and page.locator(PREVIEW).is_visible()
    no_errors(page)
