"""Group 70b.3, the page half: printing the print queue, its print jobs, and Settings'
🏷️ Label Printers (static/js/modules/inv_print_queue.js, inv_label_print.js).

Since Group 70d.1 the 🛒 Queue window prints the queue itself (the 🖨️ Print labels… window that
stood over it is gone, its rules are here): each queued label drawn as it prints (GET
/api/labels/preview), the label printer to print on (this browser's last one, Derek's D4,
2026-12-16: "it prints for the printer attached to the pc/device") and the look (the Label layout
setting, switchable for one print: his D2, "I can fall back to the original version"); Print
posts the ticked keys it drew to POST /api/label_jobs, and the window stays up. Its print jobs
are listed at its top, and a job FCC is unsure of asks the person. Settings lists the label
printers with their tokens, adds, renames, makes a token again and takes one off the list, the
last two asking first, opening on Cancel.

Hermetic: the REAL modules, global.css and the window's real markup, on the page
print_queue_page_harness.py builds, so it runs under --offline. `fetch` answers each route in
its real shape (routes_label_jobs.py; the server half is test_label_jobs_70b.py).
"""
from __future__ import annotations

import json

import pytest

from conftest import contrast_offenders
from print_queue_page_harness import (ALL, GO, JOBS, LABELS, LOOK, LOOK_HELPER_OK, LOOK_LIST_HEAD, LPS, MODULES, NOTICE,
                                      PREVIEW, PRINTER, PRINTERS, QUEUE, S57, STATE, SUB, WINDOW, _job, _lab, _toasts,
                                      _wait_toasts, close_queue, drawn, keys_drawn, look_printer, look_printing, look_tape,
                                      no_errors, open_queue, pick, queue_page, reqs, row, tick)
from test_scanner_safe_dialogs_61_js import TYPE_BOX_JS


# The rest of Bootstrap's rules this window uses (the harness's stand-in has none of them): its
# column, without which the window's fixed height lets its foot run under what follows it on the
# page, and the grounds its words are read on (its yellow title bar, its dark body and foot).
def window_page(isolated_page, queue=QUEUE, printers=(PRINTERS[0],), **kw):
    """🛒 Queue's page (queue_page), with one label printer unless told otherwise."""
    return queue_page(isolated_page, queue, printers, **kw)


@pytest.fixture
def board(isolated_page):
    """🛒 Queue open on #57, #58 and SHELF-1, with two label printers."""
    return window_page(isolated_page, QUEUE, PRINTERS)


def _off(page, sel=GO):
    """Aria-disabled, never `disabled`: the keyboard stays on it, and a press does nothing."""
    el = page.locator(sel)
    assert el.get_attribute("disabled") is None, "a control disabled under the keyboard drops it on the page"
    return el.get_attribute("aria-disabled") == "true"


def _sent(page):
    """The prints sent, less their look, which has its own tests (…look_is_switched…, …names_the_look…)."""
    return [{k: v for k, v in p["body"].items() if k != "look"} for p in reqs(page, "POST", "/api/label_jobs")]


def _makes(page, labels=QUEUE, hold=False):
    """The next print makes a job of `labels`, and FCC lists that job from then on, as it does."""
    page.evaluate("""([job, hold]) => Object.defineProperty(window.__ans, 'make', { configurable: true, get() {
        window.__ans.jobs.body.jobs = [job];
        return { hold, status: 200, body: { success: true, jobs: [job], not_queued: [], in_job: [],
                 msg: '4 labels sent to the Computer room printer.', server_now: 1000 } }; } })""",
                  [_job("made", "waiting", labels=[dict(i) for i in labels]), hold])


def _refuses(page, status, body):
    page.evaluate("([status, body]) => { window.__ans.make = { status, body }; }", [status, body])


# --- the window prints the queue (Group 70d.1: the old 🖨️ Print labels… window's rules) ------

def test_the_window_draws_each_queued_label_and_names_it(board):
    page = board
    drawn_, widths = [], []
    for key in ("spool:57", "spool:58", "location:SHELF-1"):
        page.locator(pick(key)).click()
        while True:
            drawn_.append(page.locator(PREVIEW + " .fcc-pq-cap-id").inner_text())
            widths.append(page.evaluate("(s) => document.querySelector(s).style.width", PREVIEW + " img"))
            if key == "spool:58":
                # A character the font lacks is said under its label.
                assert "“é” isn't in the label's font, so it prints as ?." in page.locator(PREVIEW).inner_text()
            step = page.locator(PREVIEW + ' [data-pq-step="1"]')
            if not step.count() or step.get_attribute("aria-disabled") == "true":
                break
            step.click()
    assert drawn_ == ["#57", "#58", "SHELF-1", "SHELF-1 slot 1"]
    # A longer label is drawn longer: 0.7rem a millimetre.
    assert widths == ["33.98rem", "33.98rem", "42.28rem", "42.28rem"]
    assert "Layout changes spool and filament labels only." in page.locator(PREVIEW).inner_text()
    # One preview read, of every queued label, in FCC's own look (no look named).
    pv = reqs(page, "GET", "/api/labels/preview")
    assert len(pv) == 1
    assert "key=spool%3A57&key=spool%3A58&key=location%3ASHELF-1" in pv[0]["u"]
    assert "look=" not in pv[0]["u"]
    assert page.locator(GO).inner_text() == "🖨️ Print 4 labels"
    no_errors(page)


def test_print_sends_the_keys_it_drew_to_this_browsers_printer(isolated_page):
    page = window_page(isolated_page, QUEUE, PRINTERS, open_=False)
    page.evaluate("() => localStorage.setItem('fcc.labels.printer', 'p2')")
    open_queue(page, 3)
    assert page.locator(PRINTER).input_value() == "p2"
    # Its helper hasn't asked since FCC started: said, and printing is still allowed.
    assert "hasn't asked FCC for work since FCC started" in page.locator(STATE).inner_text()
    _makes(page)
    # A label queued a moment ago, not drawn yet, is left for the next print, and named (the
    # review of 70d.1: "4 labels sent", and nothing said of it).
    page.evaluate("() => window.labelQueue.push({ id: 99, type: 'spool', display: '#99' })")
    page.locator(GO).click()
    _wait_toasts(page, 1)
    # `shown`: what the window showed of each, so FCC prints nothing it didn't show (the
    # review of the 70 series).
    assert _sent(page) == [
        {"printer": "p2", "keys": ["spool:57", "spool:58", "location:SHELF-1"],
         "shown": {"spool:57": 1, "spool:58": 1, "location:SHELF-1": 1}}]
    assert page.evaluate("localStorage.getItem('fcc.labels.printer')") == "p2"
    assert _toasts(page) == [("4 labels sent to the Computer room printer. #99 wasn't sent: FCC hasn't drawn it yet. "
                              "It stays in the print queue.", "warning", 7000)]
    # The window stays up: the job shows at its top at once, and its labels are left out of
    # the next print, #99 waiting for it.
    assert page.locator(WINDOW).is_visible()
    assert page.locator(JOBS + ' [data-lj-id="made"]').is_visible()
    page.wait_for_function("(s) => !!document.querySelector(s)", arg=tick("spool:99"))
    assert {k: (page.locator(tick(k)).is_checked(), page.locator(row(k)).get_attribute("data-pq-held"))
            for k in ("spool:57", "spool:58", "location:SHELF-1", "spool:99")} == {
        "spool:57": (False, "1"), "spool:58": (False, "1"), "location:SHELF-1": (False, "1"), "spool:99": (True, None)}
    no_errors(page)


def test_print_names_the_look_the_window_drew(isolated_page):
    """FCC prints nothing the window didn't show: a print names the look its labels were
    drawn in, so a Label layout setting changed meanwhile (another browser's Settings) never
    prints a look nobody saw."""
    page = window_page(isolated_page)
    assert page.locator(LOOK).input_value() == "r"
    _makes(page)
    page.locator(GO).click()
    _wait_toasts(page, 1)
    assert [p["body"].get("look") for p in reqs(page, "POST", "/api/label_jobs")] == ["r"]


def test_a_label_queued_while_the_window_is_up_joins_it_and_print_waits_for_its_picture(isolated_page):
    page = window_page(isolated_page, QUEUE, labels=LABELS + [_lab("spool:99", qr="ID:99")])
    page.evaluate("() => { window.__ans.preview.hold = true; window.addToQueue({ id: 99, type: 'spool', display: '#99' }); }")
    page.wait_for_function("(s) => { const t = document.querySelector(s); return !!t && t.checked; }", arg=tick("spool:99"))
    page.wait_for_function("() => typeof window.__release === 'function'")
    # Only the new label is asked for, and Print waits until FCC has drawn it.
    pv = reqs(page, "GET", "/api/labels/preview")
    assert len(pv) == 2 and pv[1]["u"].count("key=") == 1 and "key=spool%3A99" in pv[1]["u"]
    assert _off(page)
    page.locator(GO).click(force=True)
    assert _sent(page) == []
    page.evaluate("() => window.__release()")
    page.wait_for_function("(s) => document.querySelector(s).textContent === '🖨️ Print 5 labels'", arg=GO)
    assert not _off(page)
    no_errors(page)


def test_several_printers_and_none_remembered_asks_for_a_pick_and_a_pick_alone_is_not_kept(board):
    page = board
    assert page.locator(PRINTER).input_value() == ""
    assert _off(page)
    assert "Pick the label printer to print on" in page.locator(STATE).inner_text()
    page.locator(GO).click(force=True)
    assert _sent(page) == [], "a press on Print with no printer picked sends nothing"
    page.locator(PRINTER).select_option("p1")
    assert not _off(page)
    assert page.locator(STATE).inner_text() == LOOK_HELPER_OK
    # The dropdown alone writes nothing (a scan's letters typed on it move it): a print does.
    assert page.evaluate("localStorage.getItem('fcc.labels.printer')") is None
    _makes(page)
    page.locator(GO).click()
    _wait_toasts(page, 1)
    assert _sent(page)[0]["printer"] == "p1"
    assert page.evaluate("localStorage.getItem('fcc.labels.printer')") == "p1"


def test_one_printer_is_picked_by_itself_and_none_says_where_to_add_one(isolated_page):
    page = window_page(isolated_page)
    assert page.locator(PRINTER).input_value() == "p1"
    assert not _off(page)
    close_queue(page)
    page.evaluate("() => { window.__ans.jobs.body.printers = []; }")
    open_queue(page, 3)
    page.wait_for_function("(s) => /No label printer is set up yet/.test(document.querySelector(s).textContent)", arg=STATE)
    assert "under 🏷️ Label Printers" in page.locator(STATE).inner_text()
    assert page.locator(PRINTER).input_value() == "" and page.locator(PRINTER).is_disabled()
    assert _off(page)
    page.locator(GO).click(force=True)
    assert _sent(page) == []


def test_a_helper_that_says_its_printer_isnt_ready_is_said(isolated_page):
    page = window_page(isolated_page, QUEUE, [dict(PRINTERS[0], helper_says="Out of tape")])
    assert page.locator(STATE).inner_text() == (
        "Its helper says the printer isn't ready: Out of tape. The labels wait until it is.")
    assert not _off(page), "the labels may be sent, and wait for it"


def test_the_look_is_switched_for_this_print_only(isolated_page):
    page = window_page(isolated_page)
    assert page.locator(LOOK).input_value() == "r"
    page.locator(LOOK).select_option("copy")
    page.wait_for_function("() => window.__req.filter((r) => r.u.indexOf('/api/labels/preview') === 0).length === 2")
    pv = reqs(page, "GET", "/api/labels/preview")
    assert pv[1]["u"].endswith("&scale=1&look=copy")
    drawn(page)
    _makes(page)
    page.locator(GO).click()
    _wait_toasts(page, 1)
    assert reqs(page, "POST", "/api/label_jobs")[0]["body"]["look"] == "copy"
    # Nothing was saved to the settings, and the window opens in FCC's own look again.
    assert not reqs(page, None, "/api/config")
    close_queue(page)
    open_queue(page, 3)
    assert "look=" not in reqs(page, "GET", "/api/labels/preview")[-1]["u"]
    assert page.locator(LOOK).input_value() == "r"


def test_a_refusal_keeps_the_window_and_says_why(isolated_page):
    page = window_page(isolated_page)
    said = "Nothing was sent to print: 3 labels are in a print job already."
    _refuses(page, 409, {"success": False, "error": "nothing_to_print", "msg": said, "not_queued": [], "in_job": []})
    page.locator(GO).click()
    page.wait_for_function("(s) => !document.querySelector(s).hidden && !/^Sending/.test(document.querySelector(s).textContent)",
                           arg=NOTICE)
    assert page.locator(NOTICE).inner_text() == said
    assert page.locator(WINDOW).is_visible() and not _off(page)
    assert _toasts(page)[-1] == (said, "warning", 7000)
    # The ticks are as they were, and the keyboard is on Print still.
    assert all(page.locator(tick(k)).is_checked() for k in keys_drawn(page))
    assert page.evaluate("document.activeElement.id") == "btn-queue-print"
    # Nothing remembered: nothing was printed.
    assert page.evaluate("localStorage.getItem('fcc.labels.printer')") is None


def test_no_answer_says_fcc_cant_tell_and_print_again_is_safe(isolated_page):
    page = window_page(isolated_page)
    page.evaluate("() => { window.__ans.make = { network: true }; }")
    page.locator(GO).click()
    page.wait_for_function("(s) => /^FCC didn't answer/.test(document.querySelector(s).textContent)", arg=NOTICE)
    words = page.locator(NOTICE).inner_text()
    assert words.startswith("FCC didn't answer, so the page can't tell whether the labels were sent to print.")
    assert "Print sends only the labels no job holds, so pressing it again prints nothing twice." in words
    assert not _off(page)
    assert _toasts(page)[-1] == (words, "warning", 7000)
    # As it says: the job FCC made after all holds its labels, and another press sends nothing.
    page.evaluate("(job) => { window.__ans.jobs.body.jobs = [job]; return window.readLabelJobs(); }",
                  _job("made", "waiting", labels=[dict(i) for i in QUEUE]))
    page.wait_for_function("(s) => document.querySelector(s).getAttribute('aria-disabled') === 'true'", arg=GO)
    page.locator(GO).click(force=True)
    assert len(_sent(page)) == 1


@pytest.mark.parametrize("answer", ["slow", "at once"])
def test_a_double_click_on_print_sends_one_print(isolated_page, answer):
    page = window_page(isolated_page)
    _makes(page, hold=answer == "slow")
    page.locator(GO).dblclick()
    if answer == "slow":
        assert len(_sent(page)) == 1
        assert _off(page)                                # while it is on its way
        page.evaluate("() => window.__release()")
    _wait_toasts(page, 1)
    # Its job holds the labels now: neither the second click nor another press prints them again.
    assert _off(page)
    page.locator(GO).click(force=True)
    assert len(_sent(page)) == 1
    no_errors(page)


def test_a_double_enter_on_print_sends_one_print_and_the_keyboard_stays_on_it(isolated_page):
    page = window_page(isolated_page)
    _makes(page, hold=True)
    page.locator(GO).focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    assert len(_sent(page)) == 1
    page.evaluate("() => window.__release()")
    _wait_toasts(page, 1)
    page.keyboard.press("Enter")
    assert len(_sent(page)) == 1
    assert page.evaluate("document.activeElement.id") == "btn-queue-print"


def test_a_gone_label_is_named_and_never_counted(isolated_page):
    page = window_page(isolated_page, QUEUE, open_=False)
    page.evaluate("""() => { window.__ans.preview.body.labels = window.__LABELS.slice(0, 1);
        window.__ans.preview.body.gone = [{ key: 'spool:58', why: 'no longer in Spoolman' }]; }""")
    open_queue(page, 3)
    # Said as soon as the labels are drawn, with nothing picked: on its own row.
    assert "no longer in Spoolman" in page.locator(row("spool:58")).inner_text()
    page.locator(pick("spool:58")).click()
    assert page.locator(PREVIEW + " .fcc-pq-pv-gone").inner_text() == (
        "⚠️ #58: no longer in Spoolman. It won't print, and leaves the print queue when the "
        "printer takes the job.")
    assert page.locator(GO).inner_text() == "🖨️ Print 1 label"
    _makes(page)
    page.locator(GO).click()
    _wait_toasts(page, 1)
    # Its key goes with the print, with nothing shown of it: that is how it leaves the queue.
    sent = _sent(page)[0]
    assert "spool:58" in sent["keys"] and "spool:58" not in sent["shown"]


def _not_drawn(isolated_page):
    page = window_page(isolated_page, QUEUE, open_=False)
    page.evaluate("""() => { window.__drawn = window.__ans.preview;
        window.__ans.preview = { status: 503, body: { success: false, error: 'labels_unavailable',
        msg: "FCC can't draw labels here: Pillow isn't installed." } }; }""")
    open_queue(page, 3)
    return page


def test_a_preview_fcc_couldnt_draw_is_said(isolated_page):
    page = _not_drawn(isolated_page)
    said = "FCC can't draw labels here: Pillow isn't installed."
    assert page.locator(NOTICE).inner_text() == said
    assert said in page.locator(PREVIEW).inner_text()
    assert _off(page)
    page.locator(GO).click(force=True)
    assert _sent(page) == []


def test_labels_fcc_couldnt_draw_are_never_nothing_to_print(isolated_page):
    """Three labels wait in the queue: the line above them says they couldn't be drawn (as
    the old print window's did), and Print's words never ask for a tick that is there."""
    page = _not_drawn(isolated_page)
    assert "couldn't be drawn" in page.locator(SUB).inner_text()
    assert page.locator(GO).get_attribute("title") != "Tick a label to print it."


def test_the_words_of_a_failed_drawing_go_once_the_labels_are_drawn(isolated_page):
    page = _not_drawn(isolated_page)
    page.evaluate("() => { window.__ans.preview = window.__drawn; window.updateQueueUI(); }")
    page.wait_for_function("(s) => document.querySelector(s).textContent === '🖨️ Print 4 labels'", arg=GO)
    assert not page.locator(NOTICE).is_visible(), page.locator(NOTICE).inner_text()


# (Retired: the old print window closed on a scan, and with the window it was over. The 🛒 Queue
# window stays up under a scan, below; the Stop question still closes on one:
# test_label_one_at_a_time_page_70b.py::test_a_scan_closes_the_question_and_stops_nothing.)
def test_the_window_stays_up_under_a_scan(board):
    page = board
    page.locator(tick("spool:58")).uncheck()
    # processScan calls it for every scan: the call is in place, below the stale-QR guards.
    src = (MODULES / "inv_cmd.js").read_text(encoding="utf-8")
    assert "if (window.closeLabelPrintForScan) window.closeLabelPrintForScan();" in src
    page.evaluate("() => window.closeLabelPrintForScan()")
    assert page.locator(WINDOW).is_visible()
    assert page.evaluate("() => window.fccPrintQueue.isOpen()") is True
    assert not page.locator(tick("spool:58")).is_checked()
    assert page.locator(GO).inner_text() == "🖨️ Print 3 labels"


def test_an_empty_queue_says_so_and_prints_nothing(isolated_page):
    page = window_page(isolated_page, [])
    assert page.locator("#queue-empty-msg").is_visible()
    assert "Your print queue is empty." in page.locator("#queue-empty-msg").inner_text()
    assert "the print queue is empty" in page.locator(PREVIEW).inner_text()
    assert page.locator(SUB).inner_text() == "Nothing to print."
    assert _off(page) and page.locator(GO).get_attribute("title") == "Nothing to print yet."
    assert not page.locator(ALL).is_visible()
    page.locator(GO).click(force=True)
    assert _sent(page) == [] and reqs(page, "GET", "/api/labels/preview") == []
    no_errors(page)


# (Retired: Escape on the old print window gave the keyboard back to its 🖨️ Print labels…
# button. That button and window are gone; Escape is Bootstrap's own on #queueModal.)
def test_the_keyboard_starts_on_print_and_is_never_taken_from_where_the_person_put_it(isolated_page):
    page = window_page(isolated_page, QUEUE, open_=False)
    page.evaluate("() => { window.__ans.preview.hold = true; }")
    page.evaluate("() => window.openQueueModal()")
    page.wait_for_function("() => typeof window.__release === 'function'")
    page.locator(pick("spool:58")).focus()
    page.evaluate("() => window.__release()")
    drawn(page)
    assert page.evaluate("document.activeElement.dataset.pqPick") == "spool:58"
    close_queue(page)
    page.evaluate("() => { document.activeElement.blur(); window.__ans.preview.hold = false; }")
    open_queue(page, 3)
    assert page.evaluate("document.activeElement.id") == "btn-queue-print"


def test_the_keyboard_starts_on_print_when_the_printers_are_read_last(isolated_page):
    """The first 🛒 Queue of a page reads the label printers as it draws the labels: whichever
    answer comes last, the keyboard is on Print once it can print."""
    page = window_page(isolated_page, open_=False)
    page.evaluate("() => { window.__ans.jobs.hold = true; }")
    open_queue(page, 3)
    assert _off(page)
    page.evaluate("() => { window.__ans.jobs.hold = false; window.__release(); }")
    page.wait_for_function("(s) => document.querySelector(s).getAttribute('aria-disabled') !== 'true'", arg=GO)
    assert page.evaluate("document.activeElement.id") == "btn-queue-print"


def test_its_help_button_names_its_help(board):
    page = board
    assert page.locator(WINDOW + " .modal-header [data-fcc-help]").get_attribute("data-fcc-help") == "print-queue"


def test_the_window_is_readable(isolated_page):
    page = window_page(isolated_page, QUEUE, open_=False)
    page.evaluate("""() => { window.__ans.preview.body.labels[0].cramped = 'a word was broken to fit its line'; }""")
    open_queue(page, 3)
    window = page.locator(WINDOW + " .modal-content")
    scored = {o.get("text", "")[:24] for o in contrast_offenders(window, min_ratio=100)}
    for words in ("🖨️ Labels to print", LOOK_HELPER_OK, LOOK_LIST_HEAD, "⚠️ A tight fit: a word was broken", "Preview:"):
        assert any(t.startswith(words[:24]) for t in scored), (words, scored)
    assert contrast_offenders(window) == []
    # And with a refusal said.
    _refuses(page, 409, {"success": False, "error": "nothing_to_print", "msg": "Nothing was sent to print."})
    page.locator(GO).click()
    page.wait_for_function("(s) => /^Nothing was sent/.test(document.querySelector(s).textContent)", arg=NOTICE)
    assert contrast_offenders(window) == []


# --- the ticks (Group 70b.6) ----------------------------------------------------------
# Derek, 2026-12-16: "some sort of print queue manager where we can like either
# specifically print one or all"; "checkboxes within the print queue is fine".

TICKS = WINDOW + " [data-pq-tick]"


def test_each_label_has_a_tick_and_print_sends_only_the_ticked_ones(isolated_page):
    page = window_page(isolated_page)
    # One tick per queued label, every one ticked: a place's covers its slot's label.
    assert page.locator(TICKS).count() == 3
    assert all(page.locator(TICKS).nth(i).is_checked() for i in range(3))
    assert page.locator(ALL).is_visible() and page.locator(ALL).is_checked()
    page.locator(tick("spool:58")).uncheck()
    assert page.locator(GO).inner_text() == "🖨️ Print 3 labels"
    assert page.evaluate("(s) => document.querySelector(s).indeterminate", ALL) is True
    assert page.locator(SUB).inner_text() == look_tape(3, 4, 16.9, sizes=2)
    page.locator(tick("location:SHELF-1")).uncheck()
    assert [page.locator(TICKS).nth(i).is_checked() for i in range(3)] == [True, False, False]
    assert page.locator(GO).inner_text() == "🖨️ Print 1 label"
    assert page.locator(SUB).inner_text() == look_tape(1, 4, 4.9)
    _makes(page, [S57])
    page.locator(GO).click()
    _wait_toasts(page, 1)
    assert _sent(page) == [{"printer": "p1", "keys": ["spool:57"], "shown": {"spool:57": 1}}]
    # The rest stay in the print queue, unticked: the window takes nothing off it, and a print
    # never grows by itself.
    assert [i["id"] for i in page.evaluate("window.labelQueue")] == [57, 58, "SHELF-1"]
    assert not reqs(page, "POST", "/api/state/queue/")
    assert [page.locator(TICKS).nth(i).is_checked() for i in range(3)] == [False, False, False]
    no_errors(page)


def test_all_unticks_every_label_and_print_waits_for_a_tick(isolated_page):
    page = window_page(isolated_page)
    page.locator(ALL).uncheck()
    assert _off(page)
    assert page.locator(GO).get_attribute("title") == "Tick a label to print it."
    assert page.locator(SUB).inner_text() == "None of the 4 labels ticked: tick the ones to print."
    page.locator(GO).click(force=True)
    assert _sent(page) == []
    page.locator(tick("spool:57")).check()
    assert page.locator(GO).inner_text() == "🖨️ Print 1 label"
    assert not _off(page)
    page.locator(ALL).check()
    assert page.locator(GO).inner_text() == "🖨️ Print 4 labels"
    assert all(page.locator(TICKS).nth(i).is_checked() for i in range(3))
    assert page.locator(SUB).inner_text() == look_tape(4, 4, 21.8, sizes=2)


def test_a_tick_outlives_the_look_switched_and_keeps_the_keyboard(isolated_page):
    page = window_page(isolated_page)
    box = page.locator(tick("spool:58"))
    box.focus()
    page.keyboard.press("Space")
    assert not box.is_checked()
    # The keyboard stays on the tick, through a redraw of the list too.
    on = "document.activeElement && document.activeElement.dataset.pqTick"
    assert page.evaluate(on) == "spool:58"
    page.evaluate("() => { window.labelQueue.find((i) => i.id === 58).copies = 2; window.updateQueueUI(); }")
    assert page.locator(row("spool:58") + " .fcc-queue-copy-n").inner_text() == "×2"
    assert page.evaluate(on) == "spool:58" and not box.is_checked()
    page.locator(LOOK).select_option("copy")
    page.wait_for_function("() => window.__req.filter((r) => r.u.indexOf('/api/labels/preview') === 0).length === 2")
    drawn(page)
    assert not page.locator(tick("spool:58")).is_checked()
    assert page.locator(GO).inner_text() == "🖨️ Print 3 labels"


def test_one_queued_label_has_its_tick_and_no_all(isolated_page):
    page = window_page(isolated_page, [S57])
    assert page.locator(TICKS).count() == 1
    assert not page.locator(ALL).is_visible()
    assert page.locator(GO).inner_text() == "🖨️ Print 1 label"


def test_the_ticks_are_readable(isolated_page):
    page = window_page(isolated_page)
    page.locator(tick("spool:58")).uncheck()
    window = page.locator(WINDOW + " .modal-content")
    scored = {o.get("text", "")[:24] for o in contrast_offenders(window, min_ratio=100)}
    assert any(t.startswith(look_tape(3, 4, 16.9, sizes=2)[:24]) for t in scored), scored
    assert any(t.startswith("All") for t in scored), scored
    assert contrast_offenders(window) == []


# --- the print jobs ------------------------------------------------------------------

def _show_jobs(page, jobs):
    page.evaluate("(jobs) => { window.__ans.jobs.body.jobs = jobs; return window.readLabelJobs(); }", jobs)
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
    assert rows.nth(1).inner_text().startswith(f"🖨️ Waiting for {look_printer('Computer <b>room</b>')}: 1 label (#57)")
    acts = lambda i: [b.inner_text() for b in rows.nth(i).locator("[data-lj-act]").all()]  # noqa: E731
    assert acts(1) == ["Cancel"]
    assert acts(0) == ["It printed", "Send the job again", "It didn't print"]
    assert acts(2) == ["Send the job again"]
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
    assert look_printing("Computer room", "2 labels (#57, #58)", "1 of 2 printed so far") in text(1)
    assert "printed so far" not in text(2), "no word yet: nothing said"
    assert look_printing("Computer room", "1 label (#57)", "0 printed so far") in text(3)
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
        "It printed", "Send the job again", "It didn't print"]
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
    assert text(0).startswith(f"⏸️ Held by Windows for {look_printer('Computer <b>room</b>')}: 1 label (#57) · 0 of 1 printed so far")
    assert "Windows is holding it: the printer is off or <unplugged>. It prints once the printer is ready." in text(0)
    assert acts(0) == ["Cancel"] and rows.nth(0).get_attribute("data-lj-held") == "1"
    assert text(1).startswith(f"🚫 Cancelling on {look_printer('Computer room')}")
    assert "You cancelled it: its helper cancels it in Windows' print queue." in text(1)
    assert acts(1) == [] and rows.nth(1).get_attribute("data-lj-held") is None
    assert text(2).startswith(look_printing("Computer room", "1 label (#57)", "1 of 2 printed so far")) and acts(2) == [], "a job its helper is printing has no Cancel"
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


@pytest.fixture
def settings(isolated_page):
    """Settings' section with 🛒 Queue closed: in FCC the two windows are never up together."""
    return window_page(isolated_page, QUEUE, PRINTERS, open_=False)


def _settings(page, printers=SETTINGS_PRINTERS):
    page.evaluate("(p) => { window.__ans.printers.body.printers = p; }", printers)
    page.evaluate("() => window.renderLabelPrinters()")
    page.wait_for_selector(LPS + " .fcc-lps-add")


def _by_hand(page, pid):
    """A printer's token is under Set it up by hand… (Group 70e): FCC's own set-up needs none."""
    page.locator(f'{LPS} [data-lps-id="{pid}"] [data-lps-act="hand"]').click()
    page.wait_for_selector(f'{LPS} [data-lps-id="{pid}"] [data-lps-token-box]')


def test_settings_lists_each_printer_with_its_token_hidden_until_asked(settings):
    page = settings
    _settings(page)
    rows = page.locator(LPS + " [data-lps-id]")
    assert rows.count() == 2 and page.locator(LPS + " [data-lps-token-box]").count() == 0
    _by_hand(page, "p1")
    token = rows.nth(0).locator("[data-lps-token-box]")
    assert "tok-aaaa" not in token.input_value()
    rows.nth(0).locator('[data-lps-act="show"]').click()
    assert token.input_value() == "tok-aaaa"
    assert rows.nth(0).locator('[data-lps-act="show"]').inner_text() == "Hide"
    assert "Its helper is running" in rows.nth(0).inner_text()
    assert "Its helper hasn't asked FCC for work since FCC started" in rows.nth(1).inner_text()
    assert contrast_offenders(page.locator("#configModal")) == []
    no_errors(page)


def test_copy_on_a_plain_http_fcc_puts_the_token_in_the_clipboard_inside_settings_focus_trap(settings):
    """The review of Group 70b: on FCC's usual plain-http address the clipboard isn't offered,
    and the copy command's hidden box sat outside Settings' window, where Bootstrap's focus
    trap took the focus back: the copy had nothing selected, and the page said "Token
    copied". Here the clipboard isn't offered, and a focus trap as Bootstrap's stands in."""
    page = settings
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
    _by_hand(page, "p1")
    page.locator(LPS + ' [data-lps-id="p1"] [data-lps-act="copy"]').click()
    page.wait_for_function("() => document.querySelector('#config-label-printers [data-lps-notice]').innerText")
    assert page.evaluate("window.__copied") == ["tok-aaaa"]
    assert page.locator(LPS + " [data-lps-notice]").inner_text().startswith("Token copied")
    no_errors(page)


def test_a_copy_the_browser_doesnt_make_shows_the_token_selected(settings):
    page = settings
    page.evaluate("""() => {
        Object.defineProperty(window, 'isSecureContext', { configurable: true, value: false });
        Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined });
        document.execCommand = () => false;
    }""")
    _settings(page)
    _by_hand(page, "p1")
    page.locator(LPS + ' [data-lps-id="p1"] [data-lps-act="copy"]').click()
    page.wait_for_function("() => document.querySelector('#config-label-printers [data-lps-notice]').innerText")
    assert "press Ctrl+C" in page.locator(LPS + " [data-lps-notice]").inner_text()
    box = page.locator(LPS + ' [data-lps-id="p1"] [data-lps-token-box]')
    assert box.input_value() == "tok-aaaa"
    assert page.evaluate("document.activeElement.dataset.lpsTokenBox !== undefined")
    no_errors(page)


def test_settings_adds_a_printer_and_puts_the_keyboard_on_its_copy(settings):
    page = settings
    _settings(page, [])
    assert "No label printer yet." in page.locator(LPS).inner_text()
    page.evaluate("""() => { window.__ans.printerChange.body.printer = { id: 'p9', name: 'Garage', token: 'tok-9' };
        window.__ans.printers.body.printers = [{ id: 'p9', name: 'Garage', made_at: 1000, seen_at: null,
                                                  helper_says: '', token: 'tok-9', waits: 'added' }]; }""")
    page.locator(LPS + " [data-lps-new]").fill("Garage")
    page.locator(LPS + " [data-lps-new]").press("Enter")
    page.wait_for_selector(LPS + ' [data-lps-id="p9"]')
    assert reqs(page, "POST", "/api/label_printers")[-1]["body"] == {"name": "Garage"}
    assert page.locator(LPS + " [data-lps-notice]").inner_text().startswith("Added “Garage”.")
    assert page.evaluate("document.activeElement.dataset.lpsAct") == "copy_line"


def test_a_scanned_label_never_becomes_a_printers_name(settings):
    page = settings
    _settings(page, [])
    box = page.locator(LPS + " [data-lps-new]")
    box.focus()
    page.evaluate(TYPE_BOX_JS, ["ID:57", 10, True, {}])
    assert page.evaluate("window.__scans") == [{"text": "ID:57", "source": "barcode"}]
    assert box.input_value() == ""
    assert not reqs(page, "POST", "/api/label_printers")


def test_remove_asks_first_opening_on_cancel(settings):
    page = settings
    _settings(page)
    page.locator(LPS + ' [data-lps-id="p1"] [data-lps-act="remove"]').click()
    page.wait_for_selector("#fcc-lps-confirm")
    page.wait_for_function("() => document.activeElement && document.activeElement.dataset.dc === 'no'")
    asked = page.locator("#fcc-lps-confirm").inner_text()
    assert "Take “Computer room” off the list?" in asked
    assert ("If its helper starts by itself when you log in to a PC, turn that off on that PC too: Windows Settings, Apps, "
            "Startup, FCC label helper.") in asked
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


def test_a_refused_rename_is_said_on_the_section(settings):
    page = settings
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


def test_a_list_fcc_couldnt_read_says_so_with_try_again(settings):
    page = settings
    page.evaluate("() => { window.__ans.printers = { network: true }; window.renderLabelPrinters(); }")
    page.wait_for_selector(LPS + ' [data-lps-act="retry"]')
    assert "FCC didn't answer, so the label printers couldn't be listed." in page.locator(LPS).inner_text()


def test_the_help_words_name_no_scan_code_and_the_queue_help_names_print(settings):
    js = (MODULES / "help_texts.js").read_text(encoding="utf-8")
    assert "key: 'print-queue'" in js and "match: { modal: 'queueModal' }" in js
    assert "🖨️ Print and 📄 Export CSV take the ticked rows" in js
    assert "key: 'label-print'" not in js, "the old print window's help went with it"
    assert json.dumps("CMD:") not in js
