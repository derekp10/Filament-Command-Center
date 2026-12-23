"""Group 70b.3, the page half: the print queue's 🖨️ Print labels, its print jobs, and
Settings' 🏷️ Label Printers (static/js/modules/inv_label_print.js).

The print window shows each queued label drawn as it prints (GET /api/labels/preview), the
label printer to print on (this browser's last one, Derek's D4, 2026-12-16: "it prints for
the printer attached to the pc/device") and the look (the Label look setting, switchable for
one print: his D2, "I can fall back to the original version"); Print posts the keys it drew
to POST /api/label_jobs. The print queue window lists the jobs, and a job FCC is unsure of
asks the person. Settings lists the label printers with their tokens, adds, renames, makes a
token again and takes one off the list, the last two asking first, opening on Cancel.

Hermetic: the REAL overlay_mount.js, inv_core.js, inv_config.js (its danger confirm),
inv_label_print.js, the help registry and its words, global.css and the print queue window's
real markup, in `isolated_page`, so it runs under --offline. `fetch` answers each route in
its real shape (routes_label_jobs.py; the server half is test_label_jobs_70b.py).
"""
from __future__ import annotations

import json

import pytest

from conftest import contrast_offenders
from print_queue_page_harness import (GO, JOBS, LOOK, LPS, MODULES, NOTICE, PRINTER, PRINTERS, QUEUE, STATE, SUB, WINDOW,
                                      _job, no_errors, queue_page, reqs)
from test_scanner_safe_dialogs_61_js import TYPE_BOX_JS

LABEL = WINDOW + " .fcc-lp-label"        # the old print window's figures (Group 70d.1 took that window away)


@pytest.fixture
def board(isolated_page):
    """🛒 Queue open on #57, #58 and SHELF-1, with two label printers, and Settings' section."""
    return queue_page(isolated_page, QUEUE, PRINTERS)


def open_window(page):
    page.evaluate("() => window.openLabelPrint({})")
    page.wait_for_selector(LABEL)


# --- the print window ----------------------------------------------------------------

def test_the_window_draws_each_queued_label_and_names_it(board):
    page = board
    open_window(page)
    figs = page.locator(LABEL)
    assert figs.count() == 4
    names = [n.strip() for n in page.locator(WINDOW + " .fcc-lp-name").all_inner_texts()]
    assert names == ["#57", "#58", "SHELF-1", "SHELF-1 slot 1"]
    # One preview read, of every queued label, in FCC's own look (no look named).
    pv = reqs(page, "GET", "/api/labels/preview")
    assert len(pv) == 1
    assert "key=spool%3A57&key=spool%3A58&key=location%3ASHELF-1" in pv[0]["u"]
    assert "look=" not in pv[0]["u"]
    # A character the font lacks is said under its label.
    assert "“é” isn't in the label's font, so it prints as ?." in page.locator(LABEL).nth(1).inner_text()
    # A longer label is drawn longer: 0.7rem a millimetre.
    w = page.evaluate("""() => Array.from(document.querySelectorAll('#fcc-label-print .fcc-lp-label img'))
        .map((i) => i.style.width)""")
    assert w == ["33.98rem", "33.98rem", "42.28rem", "42.28rem"]
    assert "Places and their slots print in today's look either way." in page.locator(WINDOW).inner_text()
    assert page.locator(GO).inner_text() == "🖨️ Print 4 labels"
    no_errors(page)


def test_print_sends_the_keys_it_drew_to_this_browsers_printer(board):
    page = board
    page.evaluate("() => localStorage.setItem('fcc.labels.printer', 'p2')")
    open_window(page)
    assert page.locator(PRINTER).input_value() == "p2"
    # Its helper hasn't asked since FCC started: said, and printing is still allowed.
    assert "hasn't asked FCC for work since FCC started" in page.locator(STATE).inner_text()
    # A label queued while the window is open is left for the next print.
    page.evaluate("() => window.labelQueue.push({ id: 99, type: 'spool', display: '#99' })")
    page.locator(GO).click()
    page.wait_for_selector(WINDOW, state="detached")
    posts = reqs(page, "POST", "/api/label_jobs")
    # `shown`: what the window showed of each, so FCC prints nothing it didn't show (the
    # review of the 70 series).
    assert [p["body"] for p in posts] == [
        {"printer": "p2", "keys": ["spool:57", "spool:58", "location:SHELF-1"],
         "shown": {"spool:57": 1, "spool:58": 1, "location:SHELF-1": 1}, "look": "r"}]
    assert page.evaluate("localStorage.getItem('fcc.labels.printer')") == "p2"
    assert page.evaluate("window.__toasts") == [{"msg": "4 labels sent to “Computer room”.", "type": "success", "ms": 4000}]
    no_errors(page)


def test_several_printers_and_none_remembered_asks_for_a_pick_and_a_pick_alone_is_not_kept(board):
    page = board
    open_window(page)
    assert page.locator(PRINTER).input_value() == ""
    assert page.locator(GO).is_disabled()
    assert "Pick the label printer to print on" in page.locator(STATE).inner_text()
    page.locator(PRINTER).select_option("p1")
    assert page.locator(GO).is_enabled()
    assert "Its helper is running: it asked FCC for work" in page.locator(STATE).inner_text()
    # The dropdown alone writes nothing (a scan's letters typed on it move it): a print does.
    assert page.evaluate("localStorage.getItem('fcc.labels.printer')") is None
    page.locator(GO).click()
    page.wait_for_selector(WINDOW, state="detached")
    assert page.evaluate("localStorage.getItem('fcc.labels.printer')") == "p1"


def test_one_printer_is_picked_by_itself_and_none_says_where_to_add_one(board):
    page = board
    page.evaluate("() => { window.__ans.jobs.body.printers = [window.__PRINTERS[0]]; }")
    open_window(page)
    assert page.locator(PRINTER).input_value() == "p1"
    assert page.locator(GO).is_enabled()
    page.evaluate("() => window.closeLabelPrintForScan()")
    page.wait_for_selector(WINDOW, state="detached")
    page.evaluate("() => { window.__ans.jobs.body.printers = []; }")
    page.wait_for_timeout(750)                 # past the opener's double-press wait
    page.evaluate("() => window.openLabelPrint({})")
    page.wait_for_selector(LABEL)
    page.wait_for_function("() => /No label printer is set up yet/.test(document.querySelector('#fcc-label-print [data-lp-state]').textContent)")
    assert "under 🏷️ Label Printers" in page.locator(STATE).inner_text()
    assert page.locator(GO).is_disabled()


def test_a_helper_that_says_its_printer_isnt_ready_is_said(board):
    page = board
    page.evaluate("""() => { window.__ans.jobs.body.printers = [Object.assign({}, window.__PRINTERS[0],
        { helper_says: 'Out of tape' })]; }""")
    open_window(page)
    assert page.locator(STATE).inner_text() == (
        "Its helper says the printer isn't ready: Out of tape. The labels wait until it is.")


def test_the_look_is_switched_for_this_print_only(board):
    page = board
    open_window(page)
    assert page.locator(LOOK).input_value() == "r"
    page.locator(LOOK).select_option("copy")
    page.wait_for_function("() => window.__req.filter((r) => r.u.indexOf('/api/labels/preview') === 0).length === 2")
    pv = reqs(page, "GET", "/api/labels/preview")
    assert pv[1]["u"].endswith("&scale=1&look=copy")
    page.wait_for_selector(LABEL)
    page.locator(PRINTER).select_option("p1")
    page.locator(GO).click()
    page.wait_for_selector(WINDOW, state="detached")
    assert reqs(page, "POST", "/api/label_jobs")[0]["body"]["look"] == "copy"
    # Nothing was saved to the settings.
    assert not reqs(page, None, "/api/config")


def test_a_refusal_keeps_the_window_and_says_why(board):
    page = board
    page.evaluate("""() => { window.__ans.make = { status: 409, body: { success: false, error: 'nothing_to_print',
        msg: 'Nothing was sent to print: 3 labels are in a print job already.', not_queued: [], in_job: [] } }; }""")
    open_window(page)
    page.locator(PRINTER).select_option("p1")
    page.locator(GO).click()
    page.wait_for_function("() => !document.querySelector('#fcc-label-print [data-lp-notice]').hidden")
    assert page.locator(NOTICE).inner_text() == "Nothing was sent to print: 3 labels are in a print job already."
    assert page.locator(GO).is_enabled()
    assert page.evaluate("window.__toasts")[-1] == {
        "msg": "Nothing was sent to print: 3 labels are in a print job already.", "type": "warning", "ms": 7000}
    # Nothing remembered: nothing was printed.
    assert page.evaluate("localStorage.getItem('fcc.labels.printer')") is None


def test_no_answer_says_fcc_cant_tell_and_print_again_is_safe(board):
    page = board
    page.evaluate("() => { window.__ans.make = { network: true }; }")
    open_window(page)
    page.locator(PRINTER).select_option("p1")
    page.locator(GO).click()
    page.wait_for_function("() => !document.querySelector('#fcc-label-print [data-lp-notice]').hidden")
    words = page.locator(NOTICE).inner_text()
    assert words.startswith("FCC didn't answer, so the page can't tell whether the labels were sent to print.")
    assert "Print again sends only the labels no job holds." in words
    assert page.locator(GO).is_enabled()
    assert page.evaluate("window.__toasts")[-1]["ms"] == 7000


def test_a_double_click_on_print_sends_one_print(board):
    page = board
    page.evaluate("() => { window.__ans.make.hold = true; }")
    open_window(page)
    page.locator(PRINTER).select_option("p1")
    page.locator(GO).dblclick()
    page.wait_for_timeout(100)
    assert len(reqs(page, "POST", "/api/label_jobs")) == 1
    assert page.locator(GO).is_disabled()               # while it is on its way
    page.evaluate("() => window.__release()")
    page.wait_for_selector(WINDOW, state="detached")
    assert len(reqs(page, "POST", "/api/label_jobs")) == 1


def test_a_gone_label_is_named_and_a_preview_fcc_couldnt_draw_is_said(board):
    page = board
    page.evaluate("""() => { window.__ans.preview.body.labels = window.__LABELS.slice(0, 1);
        window.__ans.preview.body.gone = [{ key: 'spool:58', why: 'no longer in Spoolman' }]; }""")
    open_window(page)
    gone = page.locator(WINDOW + " .fcc-lp-gone").inner_text()
    assert gone == ("⚠️ #58: no longer in Spoolman. It won't print, and leaves the print queue when the "
                    "printer takes this job.")
    page.evaluate("() => window.closeLabelPrintForScan()")
    page.wait_for_timeout(750)
    page.evaluate("""() => { window.__ans.preview = { status: 503, body: { success: false, error: 'labels_unavailable',
        msg: "FCC can't draw labels here: Pillow isn't installed." } }; window.openLabelPrint({}); }""")
    page.wait_for_selector(WINDOW + " .fcc-lp-error")
    assert page.locator(WINDOW + " .fcc-lp-error").inner_text() == "FCC can't draw labels here: Pillow isn't installed."
    assert page.locator(GO).is_disabled()


def test_the_window_takes_no_scan_and_closes_with_the_print_queue(board):
    page = board
    open_window(page)
    page.evaluate("() => window.closeLabelPrintForScan()")
    page.wait_for_selector(WINDOW, state="detached")
    page.wait_for_timeout(750)
    open_window(page)
    # Its host closing (mountOverlay's cascade) closes it too, and it opens again after.
    page.evaluate("() => document.getElementById('queueModal').dispatchEvent(new Event('hidden.bs.modal'))")
    page.wait_for_selector(WINDOW, state="detached")
    assert page.evaluate("() => { const h = window.openLabelPrint({}); return !!h; }") is False   # within 700 ms
    page.wait_for_timeout(750)
    assert page.evaluate("() => !!window.openLabelPrint({})") is True
    # processScan closes it: the call is in place, below the stale-QR guards.
    src = (MODULES / "inv_cmd.js").read_text(encoding="utf-8")
    assert "if (window.closeLabelPrintForScan) window.closeLabelPrintForScan();" in src


def test_an_empty_queue_opens_nothing(board):
    page = board
    page.evaluate("() => { window.labelQueue.length = 0; }")
    assert page.evaluate("() => !!window.openLabelPrint({})") is False
    assert page.evaluate("window.__toasts")[-1]["msg"] == "The print queue is empty: queue some labels first."


def test_escape_closes_it_and_the_keyboard_goes_back_to_the_button(board):
    page = board
    page.locator("#btn-queue-print").focus()
    page.keyboard.press("Enter")
    page.wait_for_selector(LABEL)
    page.keyboard.press("Escape")
    page.wait_for_selector(WINDOW, state="detached")
    assert page.evaluate("document.activeElement.id") == "btn-queue-print"


def test_its_help_button_names_its_help(board):
    page = board
    open_window(page)
    assert page.locator(WINDOW + " [data-fcc-help]").get_attribute("data-fcc-help") == "label-print"


def test_the_window_is_readable(board):
    page = board
    page.evaluate("""() => { window.__ans.preview.body.labels[0].cramped = 'a word was broken to fit its line'; }""")
    open_window(page)
    page.locator(PRINTER).select_option("p1")
    panel = page.locator(WINDOW + " .fcc-lp-panel")
    scored = {o.get("text", "")[:24] for o in contrast_offenders(panel, min_ratio=100)}
    assert any(t.startswith("Its helper is running") for t in scored), scored
    assert contrast_offenders(panel) == []


# --- the ticks (Group 70b.6) ----------------------------------------------------------
# Derek, 2026-12-16: "some sort of print queue manager where we can like either
# specifically print one or all"; "checkboxes within the print queue is fine".

TICK = WINDOW + " [data-lp-tick]"
ALL = WINDOW + " [data-lp-all]"
SUB = WINDOW + " [data-lp-sub]"


def _tick(key):
    return WINDOW + f' [data-lp-tick="{key}"]'


def test_each_label_has_a_tick_and_print_sends_only_the_ticked_ones(board):
    page = board
    open_window(page)
    # One tick per queued label, every one ticked: a place's covers its slot's label.
    assert page.locator(TICK).count() == 3
    assert all(page.locator(TICK).nth(i).is_checked() for i in range(3))
    assert page.locator(WINDOW + " [data-lp-pick]").is_visible()
    assert page.locator(ALL).is_checked()
    page.locator(_tick("spool:58")).uncheck()
    assert page.locator(GO).inner_text() == "🖨️ Print 3 labels"
    assert page.locator(WINDOW + ' .fcc-lp-label[data-lp-key="spool:58"]').get_attribute("data-lp-off") == ""
    assert page.evaluate("document.querySelector('#fcc-label-print [data-lp-all]').indeterminate") is True
    sub = page.locator(SUB).inner_text()
    assert sub.startswith("3 of 4 labels ticked, about ") and sub.endswith("The others stay in the print queue."), sub
    page.locator(_tick("location:SHELF-1")).uncheck()
    offs = page.evaluate("""() => Array.from(document.querySelectorAll('#fcc-label-print .fcc-lp-label'))
        .map((f) => f.hasAttribute('data-lp-off'))""")
    assert offs == [False, True, True, True]
    assert page.locator(GO).inner_text() == "🖨️ Print 1 label"
    page.locator(PRINTER).select_option("p1")
    page.locator(GO).click()
    page.wait_for_selector(WINDOW, state="detached")
    assert [p["body"] for p in reqs(page, "POST", "/api/label_jobs")] == [
        {"printer": "p1", "keys": ["spool:57"], "shown": {"spool:57": 1}, "look": "r"}]
    # The rest stay in the print queue: the window takes nothing off it.
    assert [i["id"] for i in page.evaluate("window.labelQueue")] == [57, 58, "SHELF-1"]
    no_errors(page)


def test_all_unticks_every_label_and_print_waits_for_a_tick(board):
    page = board
    open_window(page)
    page.locator(PRINTER).select_option("p1")
    page.locator(ALL).uncheck()
    assert page.locator(GO).is_disabled()
    assert page.locator(GO).get_attribute("title") == "Tick a label to print it."
    assert page.locator(SUB).inner_text() == "None of the 4 labels ticked: tick the ones to print."
    page.locator(_tick("spool:57")).check()
    assert page.locator(GO).inner_text() == "🖨️ Print 1 label"
    assert page.locator(GO).is_enabled()
    page.locator(ALL).check()
    assert page.locator(GO).inner_text() == "🖨️ Print 4 labels"
    assert all(page.locator(TICK).nth(i).is_checked() for i in range(3))
    assert page.locator(SUB).inner_text().startswith("4 labels, about ")


def test_a_tick_outlives_the_look_switched_and_keeps_the_keyboard(board):
    page = board
    open_window(page)
    tick = page.locator(_tick("spool:58"))
    tick.focus()
    page.keyboard.press("Space")
    assert not tick.is_checked()
    # A tick draws nothing again, so the keyboard stays on it.
    assert page.evaluate("document.activeElement && document.activeElement.dataset.lpTick") == "spool:58"
    page.locator(LOOK).select_option("copy")
    page.wait_for_function("() => window.__req.filter((r) => r.u.indexOf('/api/labels/preview') === 0).length === 2")
    page.wait_for_selector(_tick("spool:58"))
    assert not page.locator(_tick("spool:58")).is_checked()
    assert page.locator(GO).inner_text() == "🖨️ Print 3 labels"


def test_one_queued_label_has_its_tick_and_no_all(board):
    page = board
    page.evaluate("() => { window.labelQueue.splice(1); window.__ans.preview.body.labels = [window.__LABELS[0]]; }")
    open_window(page)
    assert page.locator(TICK).count() == 1
    assert page.locator(WINDOW + " [data-lp-pick]").is_hidden()
    assert page.locator(GO).inner_text() == "🖨️ Print 1 label"


def test_the_ticks_are_readable(board):
    page = board
    open_window(page)
    page.locator(_tick("spool:58")).uncheck()
    panel = page.locator(WINDOW + " .fcc-lp-panel")
    scored = {o.get("text", "")[:24] for o in contrast_offenders(panel, min_ratio=100)}
    assert any(t.startswith("Untick a label") for t in scored), scored
    assert any(t.startswith("All") for t in scored), scored
    assert contrast_offenders(panel) == []


# --- the print jobs ------------------------------------------------------------------

def _show_jobs(page, jobs):
    page.evaluate("(jobs) => { window.__ans.jobs.body.jobs = jobs; }", jobs)
    page.evaluate("() => document.dispatchEvent(Object.assign(new Event('show.bs.modal'), {}))")
    page.evaluate("() => document.getElementById('queueModal').dispatchEvent(new Event('show.bs.modal', { bubbles: true }))")
    page.wait_for_function("() => !document.getElementById('queue-label-jobs').hidden")


def test_the_print_queue_lists_open_jobs_a_failed_one_and_the_last_few_done(board):
    page = board
    _show_jobs(page, [
        _job("j1", "waiting", name="Computer <b>room</b>"),
        _job("j2", "unsure", words="Its helper took it and hasn't said within 10 minutes whether it printed."),
        _job("j3", "failed", words="Out of tape.", done_at=990),
        _job("j4", "printed", done_at=970),
        _job("j5", "printed", done_at=100),                 # long ago: not shown
    ])
    rows = page.locator(JOBS + " .fcc-lj-row")
    # The job that asks the person comes first (the review of Group 70b), the rest in FCC's order.
    assert [rows.nth(i).get_attribute("data-lj-id") for i in range(rows.count())] == ["j2", "j1", "j3", "j4"]
    assert rows.nth(1).inner_text().startswith("🖨️ Waiting for “Computer <b>room</b>”: 1 label (#57)")
    acts = lambda i: [b.inner_text() for b in rows.nth(i).locator("[data-lj-act]").all()]  # noqa: E731
    assert acts(1) == ["Cancel"]
    assert acts(0) == ["It printed", "Print again", "It didn't print"]
    assert acts(2) == ["Print again"]
    assert acts(3) == []
    assert "Out of tape." in rows.nth(2).inner_text()
    assert contrast_offenders(page.locator(JOBS)) == []


def test_a_job_being_printed_says_how_far_its_helper_has_got(board):
    """Group 70b.5: the helper says after each label how far a job has got, and the list
    shows it while the job prints; before its first word, and once it is no longer being
    printed, it says nothing of it."""
    page = board
    two = [{"id": 57, "type": "spool", "display": "#57"}, {"id": 58, "type": "spool", "display": "#58"}]
    _show_jobs(page, [
        dict(_job("j1", "taken", labels=two), progress={"printed": 1, "of": 2}),
        dict(_job("j2", "taken"), progress=None),
        dict(_job("j3", "taken"), progress={"printed": 0, "of": None}),
        dict(_job("j4", "unsure"), progress={"printed": 1, "of": 1}),
    ])
    rows = page.locator(JOBS + " .fcc-lj-row")
    text = lambda i: rows.nth(i).inner_text()  # noqa: E731
    # The job FCC is unsure of asks the person, so it comes first (the review of Group 70b).
    assert "printed so far" not in text(0), "only a job being printed says it"
    assert "⏳ Printing on “Computer room”: 2 labels (#57, #58) · 1 of 2 printed so far" in text(1)
    assert "printed so far" not in text(2), "no word yet: nothing said"
    assert "1 label (#57) · 0 printed so far" in text(3)
    assert contrast_offenders(page.locator(JOBS)) == []
    no_errors(page)


def test_a_job_that_asks_the_person_is_never_one_of_the_older_jobs_left_out(board):
    """The review of Group 70b: an older unsure job sat behind six newer waiting ones as
    "and 1 older job", with no way to answer it, while its label read as "in a print job
    already: the job list follows it"."""
    page = board
    _show_jobs(page, [_job(f"w{i}", "waiting", made_at=995 - i) for i in range(6)]
               + [_job("old", "unsure", made_at=900, words="Its helper took it and hasn't said.")])
    rows = page.locator(JOBS + " .fcc-lj-row")
    assert rows.nth(0).get_attribute("data-lj-id") == "old"
    assert [b.inner_text() for b in rows.nth(0).locator("[data-lj-act]").all()] == [
        "It printed", "Print again", "It didn't print"]
    assert "and 1 older job" in page.locator(JOBS).inner_text()
    no_errors(page)


def test_a_finished_jobs_age_never_counts_seconds(board):
    """The review of Group 70b: "10 s ago" changed at every 3 s poll, and the whole list was
    drawn again each time, its buttons and its spoken region with it."""
    page = board
    _show_jobs(page, [_job("j1", "printed", done_at=995)])
    assert "just now" in page.locator(JOBS).inner_text()
    assert " s ago" not in page.locator(JOBS).inner_text()
    no_errors(page)


def test_a_job_windows_holds_says_why_with_a_cancel_and_a_cancelled_one_says_so(board):
    """2026-12-17 (Derek: "letting them know theres a pending print and let them decide"): the
    helper never cancels a Windows job by itself. A job it says Windows is holding says why, with
    a Cancel; one a person cancelled says its helper cancels it there, with no button."""
    page = board
    _show_jobs(page, [
        dict(_job("j1", "taken", name="Computer <b>room</b>"), held="the printer is off or <unplugged>",
             held_since=980, progress={"printed": 0, "of": 1}),
        dict(_job("j2", "taken", words="You cancelled it: its helper cancels it in Windows' print queue."),
             held="the printer is off or unplugged", cancel_asked=995),
        dict(_job("j3", "taken"), held="", progress={"printed": 1, "of": 2}),
    ])
    rows = page.locator(JOBS + " .fcc-lj-row")
    text = lambda i: rows.nth(i).inner_text()  # noqa: E731
    acts = lambda i: [b.inner_text() for b in rows.nth(i).locator("[data-lj-act]").all()]  # noqa: E731
    assert text(0).startswith("⏸️ Held by Windows for “Computer <b>room</b>”: 1 label (#57) · 0 of 1 printed so far")
    assert "Windows is holding it: the printer is off or <unplugged>. It prints once the printer is ready." in text(0)
    assert acts(0) == ["Cancel"] and rows.nth(0).get_attribute("data-lj-held") == "1"
    assert text(1).startswith("🚫 Cancelling on “Computer room”")
    assert "You cancelled it: its helper cancels it in Windows' print queue." in text(1)
    assert acts(1) == [] and rows.nth(1).get_attribute("data-lj-held") is None
    assert text(2).startswith("⏳ Printing on") and acts(2) == [], "a job its helper is printing has no Cancel"
    assert contrast_offenders(page.locator(JOBS)) == []
    no_errors(page)


def test_cancel_on_a_held_job_asks_fcc_and_says_its_helper_cancels_it(board):
    page = board
    held = dict(_job("j1", "taken"), held="the printer is out of tape")
    _show_jobs(page, [held])
    page.evaluate("""(job) => { const asked = Object.assign({}, job, { cancel_asked: 1000,
        words: "You cancelled it: its helper cancels it in Windows' print queue." });
        window.__ans.act.body.job = asked; window.__ans.jobs.body.jobs = [asked]; }""", held)
    page.locator(JOBS + ' [data-lj-act="cancel"]').click()
    page.wait_for_function("() => window.__toasts.length > 0")
    assert reqs(page, "POST", "/api/label_jobs/j1/cancel")
    assert page.evaluate("window.__toasts")[-1] == {
        "msg": "Cancelling: its helper cancels it in Windows' print queue, and its label stays in the print queue.",
        "type": "success", "ms": 4000}
    page.wait_for_function("() => document.querySelector('#queue-label-jobs [data-lj-id=\"j1\"]').innerText.startsWith('🚫 Cancelling')")


def test_it_printed_asks_fcc_and_the_list_says_so(board):
    page = board
    _show_jobs(page, [_job("j2", "unsure")])
    # FCC's answer, and its list from then on, say it printed.
    page.evaluate("""() => { const done = Object.assign({}, window.__ans.jobs.body.jobs[0],
        { state: 'printed', done_at: 1000, words: 'You said it printed.' });
        window.__ans.act.body.job = done; window.__ans.jobs.body.jobs = [done]; }""")
    page.locator(JOBS + ' [data-lj-act="printed"]').click()
    page.wait_for_function("() => document.querySelector('#queue-label-jobs [data-lj-id=\"j2\"]').dataset.ljState === 'printed'")
    assert reqs(page, "POST", "/api/label_jobs/j2/printed")
    assert page.evaluate("window.__toasts")[-1] == {
        "msg": "Marked printed: its 1 label left the print queue.", "type": "success", "ms": 4000}


def test_a_refused_job_action_is_said(board):
    page = board
    _show_jobs(page, [_job("j1", "waiting")])
    page.evaluate("""() => { window.__ans.act = { status: 409, body: { success: false, error: 'not_cancellable',
        msg: "That job is with its printer now, so it can't be cancelled." } }; }""")
    page.locator(JOBS + ' [data-lj-act="cancel"]').click()
    page.wait_for_function("() => window.__toasts.length > 0")
    assert page.evaluate("window.__toasts")[-1] == {
        "msg": "That job is with its printer now, so it can't be cancelled.", "type": "warning", "ms": 7000}


# --- Settings' label printers --------------------------------------------------------

SETTINGS_PRINTERS = [dict(PRINTERS[0], token="tok-aaaa"), dict(PRINTERS[1], token="tok-bbbb")]


def _settings(page, printers=SETTINGS_PRINTERS):
    page.evaluate("(p) => { window.__ans.printers.body.printers = p; }", printers)
    page.evaluate("() => window.renderLabelPrinters()")
    page.wait_for_selector(LPS + " .fcc-lps-add")


def test_settings_lists_each_printer_with_its_token_hidden_until_asked(board):
    page = board
    _settings(page)
    rows = page.locator(LPS + " [data-lps-id]")
    assert rows.count() == 2
    token = rows.nth(0).locator("[data-lps-token-box]")
    assert "tok-aaaa" not in token.input_value()
    rows.nth(0).locator('[data-lps-act="show"]').click()
    assert token.input_value() == "tok-aaaa"
    assert rows.nth(0).locator('[data-lps-act="show"]').inner_text() == "Hide"
    assert "Its helper is running" in rows.nth(0).inner_text()
    assert "hasn't asked FCC for work since FCC started" in rows.nth(1).inner_text()
    assert contrast_offenders(page.locator("#configModal")) == []
    no_errors(page)


def test_copy_on_a_plain_http_fcc_puts_the_token_in_the_clipboard_inside_settings_focus_trap(board):
    """The review of Group 70b: on FCC's usual plain-http address the clipboard isn't offered,
    and the copy command's hidden box sat outside Settings' window, where Bootstrap's focus
    trap took the focus back: the copy had nothing selected, and the page said "Token
    copied". Here the clipboard isn't offered, and a focus trap as Bootstrap's stands in."""
    page = board
    page.evaluate("""() => {
        Object.defineProperty(window, 'isSecureContext', { configurable: true, value: false });
        Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined });
        const modal = document.getElementById('configModal');
        document.addEventListener('focusin', (e) => {
            if (!modal.contains(e.target)) modal.querySelector('button').focus();
        });
        window.__copied = [];
        window.addEventListener('copy', (e) => window.__copied.push(e.clipboardData.getData('text/plain')));
    }""")
    _settings(page)
    page.locator(LPS + ' [data-lps-id="p1"] [data-lps-act="copy"]').click()
    page.wait_for_function("() => document.querySelector('#config-label-printers [data-lps-notice]').innerText")
    assert page.evaluate("window.__copied") == ["tok-aaaa"]
    assert page.locator(LPS + " [data-lps-notice]").inner_text().startswith("Token copied")
    no_errors(page)


def test_a_copy_the_browser_doesnt_make_shows_the_token_selected(board):
    page = board
    page.evaluate("""() => {
        Object.defineProperty(window, 'isSecureContext', { configurable: true, value: false });
        Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined });
        document.execCommand = () => false;
    }""")
    _settings(page)
    page.locator(LPS + ' [data-lps-id="p1"] [data-lps-act="copy"]').click()
    page.wait_for_function("() => document.querySelector('#config-label-printers [data-lps-notice]').innerText")
    assert "press Ctrl+C" in page.locator(LPS + " [data-lps-notice]").inner_text()
    box = page.locator(LPS + ' [data-lps-id="p1"] [data-lps-token-box]')
    assert box.input_value() == "tok-aaaa"
    assert page.evaluate("document.activeElement.dataset.lpsTokenBox !== undefined")
    no_errors(page)


def test_settings_adds_a_printer_and_puts_the_keyboard_on_its_copy(board):
    page = board
    _settings(page, [])
    assert "No label printer yet." in page.locator(LPS).inner_text()
    page.evaluate("""() => { window.__ans.printerChange.body.printer = { id: 'p9', name: 'Garage', token: 'tok-9' };
        window.__ans.printers.body.printers = [{ id: 'p9', name: 'Garage', made_at: 1000, seen_at: null,
                                                  helper_says: '', token: 'tok-9' }]; }""")
    page.locator(LPS + " [data-lps-new]").fill("Garage")
    page.locator(LPS + " [data-lps-new]").press("Enter")
    page.wait_for_selector(LPS + ' [data-lps-id="p9"]')
    assert reqs(page, "POST", "/api/label_printers")[-1]["body"] == {"name": "Garage"}
    assert page.locator(LPS + " [data-lps-notice]").inner_text().startswith("Added “Garage”.")
    assert page.evaluate("document.activeElement.dataset.lpsAct") == "copy"


def test_a_scanned_label_never_becomes_a_printers_name(board):
    page = board
    _settings(page, [])
    box = page.locator(LPS + " [data-lps-new]")
    box.focus()
    page.evaluate(TYPE_BOX_JS, ["ID:57", 10, True, {}])
    assert page.evaluate("window.__scans") == [{"text": "ID:57", "source": "barcode"}]
    assert box.input_value() == ""
    assert not reqs(page, "POST", "/api/label_printers")


def test_remove_asks_first_opening_on_cancel(board):
    page = board
    _settings(page)
    page.locator(LPS + ' [data-lps-id="p1"] [data-lps-act="remove"]').click()
    page.wait_for_selector("#fcc-lps-confirm")
    page.wait_for_function("() => document.activeElement && document.activeElement.dataset.dc === 'no'")
    assert "Take “Computer room” off the list?" in page.locator("#fcc-lps-confirm").inner_text()
    page.keyboard.press("Enter")                                   # Cancel: nothing sent
    page.wait_for_selector("#fcc-lps-confirm", state="detached")
    assert not reqs(page, "DELETE")
    # A press on Remove… shields the next one for 700 ms (the second press of a double
    # click could land on the question's yes): a person's next press comes later.
    page.wait_for_timeout(750)
    page.locator(LPS + ' [data-lps-id="p1"] [data-lps-act="remove"]').click()
    page.wait_for_selector("#fcc-lps-confirm")
    page.evaluate("() => { window.__ans.printerChange.body = { success: true, cancelled: 2, unsure: 0, warning: null }; }")
    page.locator('#fcc-lps-confirm [data-dc="yes"]').click()
    page.wait_for_function("() => window.__req.some((r) => r.method === 'DELETE')")
    assert reqs(page, "DELETE")[0]["u"] == "/api/label_printers/p1"
    page.wait_for_function("() => /off the list/.test(document.querySelector('#config-label-printers [data-lps-notice]').textContent)")
    assert page.locator(LPS + " [data-lps-notice]").inner_text() == (
        "“Computer room” is off the list. 2 jobs waiting for it were cancelled.")


def test_a_refused_rename_is_said_on_the_section(board):
    page = board
    _settings(page)
    name = page.locator(LPS + ' [data-lps-id="p1"] [data-lps-name]')
    save = page.locator(LPS + ' [data-lps-id="p1"] [data-lps-act="rename"]')
    assert save.is_disabled()
    name.fill("Living room")
    assert save.is_enabled()
    page.evaluate("""() => { window.__ans.printerChange = { status: 409, body: { success: false, error: 'name_taken',
        msg: 'A label printer named “Living room” is in the list already.' } }; }""")
    save.click()
    page.wait_for_function("() => !document.querySelector('#config-label-printers [data-lps-notice]').hidden")
    assert page.locator(LPS + " [data-lps-notice]").inner_text() == "A label printer named “Living room” is in the list already."
    assert reqs(page, "PATCH")[0]["body"] == {"name": "Living room"}


def test_a_list_fcc_couldnt_read_says_so_with_try_again(board):
    page = board
    page.evaluate("() => { window.__ans.printers = { network: true }; window.renderLabelPrinters(); }")
    page.wait_for_selector(LPS + ' [data-lps-act="retry"]')
    assert "FCC didn't answer, so the label printers couldn't be listed." in page.locator(LPS).inner_text()


def test_the_help_words_name_no_scan_code_and_the_queue_help_names_print(board):
    js = (MODULES / "help_texts.js").read_text(encoding="utf-8")
    assert "key: 'label-print'" in js
    assert "🖨️ Print labels… shows each label as it will print" in js
    assert json.dumps("CMD:") not in js
