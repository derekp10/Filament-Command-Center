"""Group 70b.6 on the page: copies of a queued label, and the print-at-once switch in the
print queue window.

Copies (Derek, 2026-12-16: "Being able to queue up multiple of the same label from
within the print queue would be useful"): each row of 🛒 Queue's list has − ×N + beside
its ❌, which set how many of that label print (POST /api/state/queue/copies, FCC's
count; at most 10). The window (Group 70d.1: one window lists, previews and prints the
queue) says a label's copies under its picture too, and counts them in its Print button
and its line of tape; a 🖨️ that prints at once says how many copies it prints, from the
job FCC made.

The switch (Derek's (b), 2026-12-16): the print queue window shows This Browser's Label
print buttons too, one setting in two places, so the two never disagree.

Hermetic: the REAL modules and the window's own markup, in `isolated_page`
(print_queue_page_harness.py's page), so it runs under --offline.
"""
from __future__ import annotations

from conftest import contrast_offenders
from print_queue_page_harness import (AT_ONCE, GO, LIST, PREVIEW, PRINTERS, QUEUE_IT, ROWS, S57, S58, SHELF, SUB, WINDOW,
                                      _at_once, _drawn_toasts, _job, _made, _press, _toasts, _wait_toasts, close_queue,
                                      look_tape, no_errors, open_queue, pick as _pick, queue_page, reqs, row as _row,
                                      tick as _tick)


def _page(isolated_page, queue, printers=(PRINTERS[0],), window_open=True, jobs=None):
    return queue_page(isolated_page, queue, printers, jobs=jobs, open_=window_open)


def _shown(page, key):
    return page.locator(_row(key) + " .fcc-queue-copy-n").inner_text()


# --- copies in the print queue's list ------------------------------------------------

def test_a_cards_print_button_pressed_again_adds_a_copy_and_the_list_shows_it(isolated_page):
    """Derek, 2026-12-17: "pressing multiple times could queue up multiple ... (As in changes
    the count)". The second press of a double press counts once."""
    page = _page(isolated_page, [])
    page.evaluate("() => { window.fccLabelPressAgainMs = 200; }")
    _press(page, S57)
    _press(page, S57)                     # a double press: one label, no copy
    page.wait_for_function("() => window.__serverQueue.length === 1")
    page.wait_for_selector("#toast-container .toast-msg")
    assert reqs(page, "POST", "/api/state/queue/copies") == []
    page.wait_for_timeout(250)
    _press(page, S57)
    page.wait_for_function("() => window.__serverQueue[0].copies === 2")
    assert [r["body"] for r in reqs(page, "POST", "/api/state/queue/copies")] == [{"key": "spool:57", "add": 1}]
    page.wait_for_function("() => document.querySelectorAll('#toast-container .toast-msg').length === 2")
    assert [t[0] for t in _drawn_toasts(page)] == [
        "Added #57's label to the print queue.",
        "Added another copy of #57's label: it prints 2 copies now."]
    page.wait_for_function(f"() => document.querySelector('{_row('spool:57')} .fcc-queue-copy-n')"
                           ".innerText === '×2'")
    no_errors(page)


def test_each_queued_label_has_its_copies_and_plus_asks_fcc_for_one_more(isolated_page):
    page = _page(isolated_page, [dict(S57), dict(S58)])
    assert _shown(page, "spool:57") == "×1"
    minus = page.locator(_row("spool:57") + ' [data-queue-copies="-1"]')
    plus = page.locator(_row("spool:57") + ' [data-queue-copies="1"]')
    assert minus.is_disabled() and plus.is_enabled()
    assert plus.get_attribute("aria-label") == "One more copy of #57's label"
    plus.click()
    page.wait_for_function("() => window.__serverQueue[0].copies === 2")
    # Group 70b.7: one more, as FCC holds it now (a print job takes each copy off as it prints).
    assert [r["body"] for r in reqs(page, "POST", "/api/state/queue/copies")] == [{"key": "spool:57", "add": 1}]
    assert _shown(page, "spool:57") == "×2"
    assert page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').is_enabled()
    assert _shown(page, "spool:58") == "×1"
    page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').click()
    page.wait_for_function("() => window.__serverQueue[0].copies === undefined")
    assert [r["body"] for r in reqs(page, "POST", "/api/state/queue/copies")][-1] == {"key": "spool:57", "add": -1}
    assert _shown(page, "spool:57") == "×1"
    no_errors(page)


def test_copies_stop_at_ten_and_the_keyboard_stays_on_the_row(isolated_page):
    page = _page(isolated_page, [dict(S57, copies=9), dict(S58)])
    assert _shown(page, "spool:57") == "×9"
    page.locator(_row("spool:57") + ' [data-queue-copies="1"]').focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__serverQueue[0].copies === 10")
    assert _shown(page, "spool:57") == "×10"
    plus = page.locator(_row("spool:57") + ' [data-queue-copies="1"]')
    assert plus.get_attribute("aria-disabled") == "true"
    # + is off at ten, and keeps the keyboard (the review of the 70 series: a disabled button
    # dropped it, and the keyboard jumped to −), so pressed again it changes nothing.
    assert page.evaluate("""() => { const a = document.activeElement;
        return [a.dataset.queueCopies, a.closest('[data-queue-key]').getAttribute('data-queue-key')]; }""") == [
        "1", "spool:57"]
    sent = len(reqs(page, "POST", "/api/state/queue/copies"))
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    assert len(reqs(page, "POST", "/api/state/queue/copies")) == sent
    assert _shown(page, "spool:57") == "×10"
    page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__serverQueue[0].copies === 9")
    assert page.evaluate("document.activeElement.dataset.queueCopies") == "-1"


def test_a_copies_change_fcc_didnt_answer_says_so_and_the_next_read_puts_it_right(isolated_page):
    page = _page(isolated_page, [dict(S57)])
    page.evaluate("() => { window.__copiesFails = true; }")
    page.locator(_row("spool:57") + ' [data-queue-copies="1"]').click()
    page.wait_for_selector("#toast-container .toast-msg")
    assert _drawn_toasts(page) == [[
        "⚠️ FCC didn't answer, so #57's copies may not have changed. Check the 🛒 Queue.", "toast-msg toast-warning"]]
    # The queue's next read (every 2 s) shows FCC's count again.
    page.wait_for_function(f"() => document.querySelector('{_row('spool:57')} .fcc-queue-copy-n').innerText === '×1'",
                           timeout=6000)


def test_a_label_another_page_took_off_says_so(isolated_page):
    page = _page(isolated_page, [dict(S57), dict(S58)])
    page.evaluate("() => { window.__serverQueue.splice(0, 1); }")     # another page printed #57
    page.locator(_row("spool:57") + ' [data-queue-copies="1"]').click()
    page.wait_for_function("() => window.labelQueue.length === 1")
    page.wait_for_selector("#toast-container .toast-msg")
    assert _drawn_toasts(page) == [["That label isn't in the print queue any more.", "toast-msg toast-warning"]]
    assert page.locator(ROWS).count() == 1


# --- copies in what the window prints --------------------------------------------------

def test_the_window_shows_each_labels_copies_and_counts_them(isolated_page):
    """Group 70d.1: the print window's "×2: prints 2 copies" under a label is the row's ×2, and
    the ×2 under the label's picture in the preview. A place an older page queued with no mode
    prints its own label and its slots' as one, at its copies."""
    page = _page(isolated_page, [dict(S57, copies=2), dict(S58), dict(SHELF, copies=3)])
    assert [_shown(page, k) for k in ("spool:57", "spool:58", "location:SHELF-1")] == ["×2", "×1", "×3"]
    count = page.locator(PREVIEW + " .fcc-pq-cap-n")
    assert count.inner_text() == "×2", "the first row's label is in the preview from the start"
    page.locator(_pick("spool:58")).click()
    assert count.inner_text() == "×1"
    page.locator(_pick("location:SHELF-1")).click()
    assert page.locator(PREVIEW + " .fcc-pq-cap-id").inner_text() == "SHELF-1" and count.inner_text() == "×3"
    page.locator(PREVIEW + ' [data-pq-step="1"]').click()
    assert page.locator(PREVIEW + " .fcc-pq-cap-id").inner_text() == "SHELF-1 slot 1"
    assert count.inner_text() == "×3", "its slots' labels print as many times"
    # 57 twice, 58 once, SHELF-1 and its slot three times each.
    assert page.locator(GO).inner_text() == "🖨️ Print 9 labels"
    # Every size prints in one job (Derek's D5, 2026-12-18): one blank lead-in, but one a
    # size through Windows' driver, which prints each size as a Windows job of its own.
    assert page.locator(SUB).inner_text() == look_tape(9, 9, 50.8, sizes=2)
    page.locator(_tick("location:SHELF-1")).uncheck()
    assert page.locator(GO).inner_text() == "🖨️ Print 3 labels"
    # Labels of one size: one lead-in either way.
    assert page.locator(SUB).inner_text() == look_tape(3, 9, 14.6, sizes=1)
    no_errors(page)


def test_print_at_once_says_how_many_copies_it_prints(isolated_page):
    page = _page(isolated_page, [dict(S57, copies=2)], window_open=False)
    _at_once(page)
    _made(page, _job("j1", "waiting", labels=[dict(S57, copies=2)]))
    _press(page, S57)
    _wait_toasts(page, 1)
    assert _toasts(page) == [("Printing 2 copies of #57's label on the Computer room printer.", "info", 4000)]
    page.evaluate("(job) => { window.__ans.jobs.body.jobs = [job]; }",
                  _job("j1", "failed", labels=[dict(S57, copies=2)], words="The printer says: no tape", done_at=999))
    _wait_toasts(page, 2)
    assert _toasts(page)[1] == (
        "2 copies of #57's label didn't print on the Computer room printer: The printer says: no tape. "
        "They're still in the print queue.", "error", 7000)


def test_the_job_list_counts_and_names_copies(isolated_page):
    page = _page(isolated_page, [dict(S57, copies=2)],
                 jobs=[_job("j1", "waiting", labels=[dict(S57, copies=2), dict(S58)])])
    page.wait_for_function("() => !document.getElementById('queue-label-jobs').hidden")
    text = page.locator("#queue-label-jobs .fcc-lj-main").inner_text()
    assert "3 labels (#57 ×2, #58)" in text, text


def test_the_copies_are_readable(isolated_page):
    page = _page(isolated_page, [dict(S57, copies=2), dict(S58)])
    rows = page.locator(LIST)
    scored = {o.get("text", "")[:6] for o in contrast_offenders(rows, min_ratio=100)}
    assert "×2" in scored and "+" in scored, scored
    preview = page.locator(PREVIEW)
    assert any(o.get("text", "") == "×2" for o in contrast_offenders(preview, min_ratio=100))
    assert contrast_offenders(preview) == []
    assert contrast_offenders(rows) == []


# --- the switch in the print queue window (Derek's (b)) -------------------------------

PREF = "#queue-print-pref"


def test_the_queue_windows_switch_is_this_browsers_setting_kept_in_step_with_settings(isolated_page):
    page = _page(isolated_page, [dict(S57)])
    assert page.locator(PREF).input_value() == QUEUE_IT
    assert page.locator(PREF + " option:checked").inner_text() == "Add the label to this queue"
    page.locator(PREF).select_option(AT_ONCE)
    assert page.evaluate("localStorage.getItem('fcc.labels.printButton')") == AT_ONCE
    assert page.locator("#pref").input_value() == AT_ONCE, "Settings' own select follows"
    assert page.locator("#btn-print-action").inner_text() == "🖨️ Print Label"
    page.locator("#pref").select_option(QUEUE_IT)
    assert page.locator(PREF).input_value() == QUEUE_IT
    assert page.evaluate("localStorage.getItem('fcc.labels.printButton')") == QUEUE_IT
    # Another tab of this browser changed it: the window shows it as it is now when it opens.
    page.evaluate("(v) => localStorage.setItem('fcc.labels.printButton', v)", AT_ONCE)
    close_queue(page)
    assert page.locator(PREF).input_value() == QUEUE_IT
    open_queue(page, 1)
    assert page.locator(PREF).input_value() == AT_ONCE
    no_errors(page)


def test_a_scans_letters_never_move_the_queue_windows_switch(isolated_page):
    page = _page(isolated_page, [dict(S57)])
    page.locator(PREF).focus()
    page.keyboard.type("print")
    assert page.locator(PREF).input_value() == QUEUE_IT
    assert page.evaluate("localStorage.getItem('fcc.labels.printButton')") is None


def test_the_queue_windows_switch_is_readable(isolated_page):
    page = _page(isolated_page, [dict(S57)])
    box = page.locator(WINDOW + " .fcc-pq-controls")
    scored = {o.get("text", "").strip()[:12] for o in contrast_offenders(box, min_ratio=100)}
    assert any(t.startswith("🖨️ on spool") for t in scored) and any(t.startswith("Add the labe") for t in scored), scored
    assert contrast_offenders(box) == []
    # Whose setting it is: a line under it once, its tooltip since Group 70d.1.
    assert page.locator(PREF).get_attribute("title") == (
        "For this browser, as in ⚙️ Settings, under 🖥️ This Browser.")
