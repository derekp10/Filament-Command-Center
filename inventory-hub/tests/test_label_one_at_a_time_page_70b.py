"""Group 70b.7, the page half: copies one at a time.

Derek, 2026-12-18: "if 3 were queued and somebody realizes after the fact that maybe they
clicked the print button too many times, we'll send it to print, and then wanted to stop the
prints. You should probably send them individually and clear them individually. That way we
can cancel mid-print on the first one if they only really needed the first one."

FCC's print jobs gain `way`, `follows`, `can_cancel`, `done_copies`, `in_flight` and
`cancel_take_off` (label_jobs.public), and the copies route takes `add` from -9 to 10 and
answers `printing`, `printing_way`, `printing_follows` and `at_least` (routes_state_pulse.py).
The page (inv_label_print.js, inv_queue.js, help_texts.js):

- Cancel on a job being printed copy by copy asks first, "Stop this print job?": Stop: keep
  them in the print queue, Stop: take them off the print queue, Don't stop. On a job printing
  through Windows: Cancel it in Windows' print queue, Don't cancel.
- A job's row says how far it has got, from done_copies and in_flight, and a job whose helper
  can't stop part-way says so.
- The queue list's − and + send one fewer or one more and say what that does to the job
  printing the label; a label a job holds has a mark; a row whose last copy printed stays in
  its place, ✓ printed, with ↻ Print again, until the window opens again (Group 70d.1, Derek's
  B5 (ii), 2026-12-20: "I'm afraid that replacing the quantity with a check prevents a reprint
  if needed on something already printed"; it used to leave once its job ended).
- The window's Print leaves out a label a job is printing now.

The review of 70b.7: after its helper's first word a job has two copies under way, the one
printed and not yet cut and the one handed next (`done_copies`' `finishing`, `in_flight`'s
`nth`), so the tests feed FCC's own shapes (_t1, _t2; label_jobs.public, as the server tests
read them), never a state FCC can't send.

Hermetic: the REAL modules and the print queue window's own markup in `isolated_page`
(print_queue_page_harness.py's page), so it runs under --offline. Every new field is read
as optional: an older FCC's answers keep today's words and buttons (test_label_print_page_70b.py
and test_label_copies_page_70b6.py pin those).
"""
from __future__ import annotations

import pytest

from conftest import contrast_offenders
from print_queue_page_harness import (GO, JOBS, LIST, MODULES, S57, S58, SHELF, _at_once, _drawn_toasts, _job, _made,
                                      _press, _toasts, _wait_toasts, again as _again, close_queue, look_printing, no_errors,
                                      open_queue, queue_page, reqs, row as _row, tick as _tick)


def _page(isolated_page, queue, window_open=True):
    return queue_page(isolated_page, queue, open_=window_open)


def _shown(page, key):
    return page.locator(_row(key) + " .fcc-queue-copy-n").inner_text()


Q = "#fcc-label-stop-question"
PANEL = Q + " .fcc-ls-panel"
S59 = {"id": 59, "type": "spool", "display": "#59"}
S60 = {"id": 60, "type": "spool", "display": "#60"}

KEEP_WORDS = ("Stopping once the printer has printed the labels it already has: the labels it doesn't print stay "
              "in the print queue.")
OFF_WORDS = ("Stopping once the printer has printed the labels it already has: you took the labels it doesn't "
             "print off the print queue.")
STOPPING = "🚫 Stopping after the labels the printer has"
WINDOWS_WORDS = ("Windows has probably sent its labels to the printer already, so they may all print: FCC then "
                 "asks you whether it printed.")


def _dc(key, copies, printed=0, left_out=0, taken_off=0, stays=None, **extra):
    """One label's copies in a job (public(job)'s done_copies)."""
    d = {"key": key, "copies": copies, "printed": printed, "left_out": left_out, "taken_off": taken_off,
         "stays": copies - printed - left_out - taken_off if stays is None else stays}
    d.update(extra)
    return d


def _fl(key="spool:57", copy=1, part=0, parts=1, nth=None):
    """The picture its helper was handed last (public(job)'s in_flight); `nth`, its place among
    the job's copies that print, is the copy's own number unless given."""
    return {"key": key, "copy": copy, "part": part, "parts": parts, "nth": copy if nth is None else nth}


def _fjob(jid="j1", st="taken", labels=None, done=None, flight=None, **extra):
    """A job a new helper prints the printer's own way, copy by copy. With a picture handed and
    no `done` given, it is #57 ×3 before its helper's first word: copy 1 under way."""
    j = _job(jid, st, labels=labels or [dict(S57, copies=3)])
    j.update(way="commands", follows=True, can_cancel=True, helper=2, close="", cancel_take_off=False,
             done_copies=[_dc("spool:57", 3, finishing=1 if flight else 0)] if done is None else done,
             in_flight=flight)
    j.update(extra)
    return j


def _t1(jid="j1", **extra):
    """#57 ×3 after its helper's first word, as FCC sends it: copy 1 printed and not yet cut,
    copy 2 handed next (in_flight), both under way (`finishing`), and copy 3 to stop."""
    return _fjob(jid, done=[_dc("spool:57", 3, finishing=2)], flight=_fl(copy=2, nth=2), **extra)


def _t2(jid="j1", **extra):
    """After its second word: copy 1 cut and off the queue, copies 2 and 3 under way, so
    nothing is left to stop (`can_cancel` false)."""
    return _fjob(jid, done=[_dc("spool:57", 3, printed=1, finishing=2)], flight=_fl(copy=3, nth=3),
                 can_cancel=False, **extra)


def _djob(jid="j1", st="taken", labels=None, **extra):
    """A job printing through Windows' driver."""
    j = _job(jid, st, labels=labels or [dict(S57, copies=3)])
    j.update(way="driver", follows=False, can_cancel=True, helper=2, close="", cancel_take_off=False,
             done_copies=[_dc("spool:57", 3)], in_flight=None, held="")
    j.update(extra)
    return j


# The print-job fields of the copies route's answer, as FCC works them out for #57 (spec 4,
# printing_copies): a job printing copy by copy prints the copy it is on plus the copies it
# hasn't started that the queue still holds; one printing through Windows, or with an older
# helper, prints all it has; a waiting one prints what the queue holds, at most its own.
PRINTING = r"""([way, follows, planned, pending]) => { window.__printing = (key, now) => {
    if (key !== 'spool:57') return {};
    const printing = way === 'commands' && follows ? pending + Math.min(planned - pending, Math.max(0, now - pending))
        : (way === '' ? Math.min(planned, now) : planned);
    return { printing, printing_way: way, printing_follows: follows }; }; }"""


def _board(isolated_page, queue):
    """The print queue window, open (its show event starts the job list's reads), holding `queue`."""
    return _page(isolated_page, queue)


def _jobs(page, jobs):
    """FCC's job list is `jobs` from now on, and the page has read it."""
    page.evaluate("""async (jobs) => { window.__ans.jobs.body.jobs = jobs;
        await window.readLabelJobs(); await window.readLabelJobs(); }""", jobs)


def _answer(page, job):
    """FCC's answer to the next job action, and its job list from that action on."""
    page.evaluate("(job) => { window.__ans.act.body.job = job; window.__ans.act.jobs = [job]; }", job)


def _ask(page, jid=None):
    sel = f'{JOBS} [data-lj-id="{jid}"] [data-lj-act="cancel"]' if jid else f'{JOBS} [data-lj-act="cancel"]'
    page.locator(sel).click()
    page.wait_for_selector(PANEL)


def _focused_answer(page):
    return page.evaluate("() => (document.activeElement && document.activeElement.dataset.ls) || null")


def _wait_focus(page, answer):
    page.wait_for_function(f"() => document.activeElement && document.activeElement.dataset.ls === '{answer}'")


def _cancels(page):
    return [r["body"] for r in reqs(page, "POST", "/api/label_jobs/") if r["u"].endswith("/cancel")]


def _prints(page):
    """What the window's 🖨️ Print sent (each one makes print jobs)."""
    return [r["body"] for r in reqs(page, "POST", "/api/label_jobs") if r["u"] == "/api/label_jobs"]


def _wait_ticked(page, n):
    """🖨️ Print stands ready to print `n` labels: a press of it would."""
    page.wait_for_function("([s, words]) => { const b = document.querySelector(s); "
                           "return b.textContent === words && b.getAttribute('aria-disabled') !== 'true'; }",
                           arg=[GO, f"🖨️ Print {n} label" + ("" if n == 1 else "s")])


def _keyboard_stays_and_enter_prints_nothing(page):
    """The keyboard is in the print queue window, on something: and the person's next Enter,
    well past the moment a double press is guarded for, does nothing they didn't ask for."""
    assert page.evaluate("""() => { const a = document.activeElement;
        return !!a && a !== document.body && document.getElementById('queueModal').contains(a); }""")
    page.wait_for_timeout(800)
    sent = len(reqs(page, "POST"))
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    assert _prints(page) == [], "an Enter after the answer printed the queue"
    assert [r["u"] for r in reqs(page, "POST")[sent:]] == []


def _copies_bodies(page):
    return [r["body"] for r in reqs(page, "POST", "/api/state/queue/copies")]


def _wait_drawn(page, n):
    page.wait_for_function(f"() => document.querySelectorAll('#toast-container .toast-msg').length >= {n}")


def _mark(page, key):
    return page.locator(_row(key) + " .fcc-queue-mark").inner_text()


def _y(page, key):
    return round(page.locator(_row(key)).bounding_box()["y"], 1)


def _y_in_list(page, key):
    """Where a row stands in the list. The list itself moves as the print jobs above it take
    more or less room (they are at the window's top since Group 70d.1)."""
    return round(page.locator(_row(key)).bounding_box()["y"] - page.locator(LIST).bounding_box()["y"], 1)


# --- Cancel on a job being printed asks first -------------------------------------------

def test_cancel_on_a_job_being_printed_asks_first_and_keep_keeps_the_rest_queued(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3)])
    job = _fjob(flight=_fl())
    _jobs(page, [job])
    row = page.locator(JOBS + " .fcc-lj-row")
    assert row.inner_text().startswith(look_printing("Computer room", "3 labels (#57 ×3)", "printing the 1st", nth="1st", of=3))
    _ask(page)
    assert page.locator(Q + " .fcc-ls-title").inner_text() == "Stop this print job?"
    assert page.locator(Q + " [data-ls-words]").inner_text() == (
        "It stops once the printer has printed the label it already has (1 copy of #57). #57 ×2 won't print.")
    assert page.locator(Q + " [data-ls]").all_inner_texts() == [
        "Stop: keep them in the print queue", "Stop: take them off the print queue", "Don't stop"]
    _wait_focus(page, "keep")
    assert _cancels(page) == [], "the question asks first: nothing is sent until it is answered"
    _answer(page, dict(job, cancel_asked=1000))
    page.locator(Q + ' [data-ls="keep"]').click()
    page.wait_for_function("() => window.__toasts.length > 0")
    assert _cancels(page) == [{"take_off": False}]
    assert page.locator(Q).count() == 0
    assert page.evaluate("window.__toasts")[-1] == {"msg": KEEP_WORDS, "type": "success", "ms": 4000}
    page.wait_for_function("() => document.querySelector('#queue-label-jobs [data-lj-id=\"j1\"]').innerText"
                           f".startsWith('{STOPPING}')")
    assert page.locator(JOBS + " [data-lj-act]").count() == 0, "a job being stopped has no Cancel"
    no_errors(page)


def test_the_persons_case_stop_after_the_first_copy_and_take_the_rest_off(isolated_page):
    """Derek's own case: #57 queued three times by a press too many; the first copy is printing,
    and only that one was needed."""
    page = _board(isolated_page, [dict(S57, copies=3)])
    job = _fjob(flight=_fl())
    _jobs(page, [job])
    assert _mark(page, "spool:57") == "🖨️ printing: 1 of 3"
    _ask(page)
    asked = dict(job, cancel_asked=1000, cancel_take_off=True, done_copies=[_dc("spool:57", 3, taken_off=2)])
    _answer(page, asked)
    page.locator(Q + ' [data-ls="off"]').click()
    page.wait_for_function("() => window.__toasts.length > 0")
    assert _cancels(page) == [{"take_off": True}]
    assert page.evaluate("window.__toasts")[-1]["msg"] == OFF_WORDS
    # FCC took the two copies not started off its queue: the list shows the one printing now.
    page.evaluate("() => { delete window.__serverQueue[0].copies; loadQueue(); }")
    page.wait_for_function(f"() => document.querySelector('{_row('spool:57')} .fcc-queue-copy-n').innerText === '×1'")
    assert _mark(page, "spool:57") == "🚫 stopping"
    # That copy printed and the job ended: FCC's list says so, and the label has left the queue.
    _jobs(page, [dict(asked, state="cancelled", done_at=1001, in_flight=None,
                      done_copies=[_dc("spool:57", 3, printed=1, taken_off=2)],
                      words="Cancelled after 1 of its 3 labels printed: you took #57's other 2 off the print queue.")])
    page.evaluate("() => { window.__serverQueue.splice(0, 1); loadQueue(); }")
    page.wait_for_function("() => window.labelQueue.length === 0")
    assert "Cancelled after 1 of its 3 labels printed: you took #57's other 2 off the print queue." in (
        page.locator(JOBS + " .fcc-lj-row").inner_text())
    # (Its row, ✓ printed: test_a_label_printed_before_a_stop_stays_whichever_read_comes_first.)
    no_errors(page)


def test_dont_stop_and_escape_send_nothing_and_give_the_keyboard_back_to_cancel(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3)])
    _jobs(page, [_fjob(flight=_fl())])
    _ask(page)
    page.locator(Q + ' [data-ls="no"]').click()
    page.wait_for_function("() => !document.getElementById('fcc-label-stop-question')")
    assert _cancels(page) == []
    assert page.evaluate("document.activeElement.dataset.ljAct") == "cancel"
    # By the keyboard: Enter on Cancel asks, Escape is Don't stop.
    page.keyboard.press("Enter")
    page.wait_for_selector(PANEL)
    _wait_focus(page, "keep")
    page.keyboard.press("Escape")
    page.wait_for_function("() => !document.getElementById('fcc-label-stop-question')")
    assert _cancels(page) == []
    assert page.evaluate("document.activeElement.dataset.ljAct") == "cancel"
    assert page.evaluate("document.getElementById('queueModal').classList.contains('show')"), (
        "Escape answered the question alone, not the print queue window under it")
    no_errors(page)


def test_the_question_keeps_the_keyboard_and_enter_presses_the_answer_it_is_on(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3)])
    job = _fjob(flight=_fl())
    _jobs(page, [job])
    _ask(page)
    _wait_focus(page, "keep")
    page.keyboard.press("Tab")
    assert _focused_answer(page) == "off"
    page.keyboard.press("Tab")
    assert _focused_answer(page) == "no"
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.dataset.fccHelp") == "label-stop", "its ? is a stop too"
    page.keyboard.press("Tab")
    assert _focused_answer(page) == "keep", "Tab stays in the question"
    page.keyboard.press("Shift+Tab")
    assert page.evaluate("document.activeElement.dataset.fccHelp") == "label-stop"
    page.keyboard.press("ArrowRight")
    assert _focused_answer(page) == "keep"
    page.keyboard.press("ArrowLeft")
    assert _focused_answer(page) == "no", "the arrows go round"
    page.keyboard.press("ArrowLeft")
    assert _focused_answer(page) == "off"
    _answer(page, dict(job, cancel_asked=1000, cancel_take_off=True))
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__toasts.length > 0")
    assert _cancels(page) == [{"take_off": True}]
    assert page.evaluate("window.__toasts")[-1]["msg"] == OFF_WORDS
    no_errors(page)


def test_an_answer_keeps_the_keyboard_in_the_window_where_an_enter_prints_nothing(isolated_page):
    """The answer pressed from the keyboard goes with the question, and the job being stopped has
    no Cancel any more: the keyboard stays in the window, never on the page, so the next Tab goes
    on from there. Group 70d.1: it went to 🖨️ Print labels, which opened a window then and prints
    now, so a person who had just stopped a print printed #58 with their next Enter."""
    page = _board(isolated_page, [dict(S57, copies=3), dict(S58)])
    job = _fjob(flight=_fl())
    _jobs(page, [job])
    _wait_ticked(page, 1)                       # #58: no job holds it
    page.locator(JOBS + ' [data-lj-act="cancel"]').focus()
    page.keyboard.press("Enter")
    page.wait_for_selector(PANEL)
    _wait_focus(page, "keep")
    page.wait_for_timeout(750)                  # past the double press the opening Enter guards
    _answer(page, dict(job, cancel_asked=1000))
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__toasts.length > 0")
    assert _cancels(page) == [{"take_off": False}]
    page.wait_for_function("() => document.activeElement && document.activeElement !== document.body", timeout=3000)
    _keyboard_stays_and_enter_prints_nothing(page)
    no_errors(page)


def test_a_double_enter_on_cancel_presses_nothing_in_the_question(isolated_page):
    """The second Enter of a double Enter on the job's Cancel lands on the question, which opens on
    Stop: keep them in the print queue: it presses nothing for a moment."""
    page = _board(isolated_page, [dict(S57, copies=3)])
    job = _fjob(flight=_fl())
    _jobs(page, [job])
    page.locator(JOBS + ' [data-lj-act="cancel"]').focus()
    page.keyboard.press("Enter")
    page.wait_for_selector(PANEL)
    _wait_focus(page, "keep")
    page.keyboard.press("Enter")
    page.wait_for_timeout(150)
    assert _cancels(page) == [] and page.locator(PANEL).count() == 1
    page.wait_for_timeout(700)
    _answer(page, dict(job, cancel_asked=1000))
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__toasts.length > 0")
    assert _cancels(page) == [{"take_off": False}]
    no_errors(page)


def test_its_answers_wait_out_a_double_click_and_a_pointers_answer_shields_the_next_press(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3)])
    job = _fjob(flight=_fl())
    _jobs(page, [job])
    page.evaluate("() => { delete window.fccQuestionArmMs; }")
    _ask(page)
    page.evaluate("""() => { window.__shields = 0; const real = window.fccShieldNextPress;
        window.fccShieldNextPress = () => { window.__shields += 1; return real(); }; }""")
    page.locator(Q + ' [data-ls="keep"]').click()          # the second click of a double click on Cancel
    page.wait_for_timeout(100)
    assert _cancels(page) == [] and page.locator(PANEL).count() == 1
    assert page.evaluate("window.__shields") == 0
    page.wait_for_timeout(700)
    _answer(page, dict(job, cancel_asked=1000))
    page.locator(Q + ' [data-ls="keep"]').click()
    page.wait_for_function("() => window.__toasts.length > 0")
    assert _cancels(page) == [{"take_off": False}]
    assert page.evaluate("window.__shields") == 1, "the press that closed it shields the next press"
    no_errors(page)


def test_a_job_printing_through_windows_asks_whether_to_cancel_it_in_windows(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3)])
    job = _djob()
    _jobs(page, [job])
    assert page.locator(JOBS + " .fcc-lj-row").inner_text().startswith(look_printing("Computer room"))
    _ask(page)
    assert page.locator(Q + " .fcc-ls-title").inner_text() == "Stop this print job?"
    assert page.locator(Q + " [data-ls-words]").inner_text() == WINDOWS_WORDS
    assert page.locator(Q + " [data-ls]").all_inner_texts() == ["Cancel it in Windows' print queue", "Don't cancel"]
    _wait_focus(page, "no")
    page.keyboard.press("Escape")
    page.wait_for_function("() => !document.getElementById('fcc-label-stop-question')")
    assert _cancels(page) == []
    # (A second click on Cancel within 700 ms of the first, at its spot, is a double click's
    # second press: the shield every job button has keeps it from reaching anything.)
    page.wait_for_timeout(750)
    _ask(page)
    _answer(page, dict(job, cancel_asked=1000))
    page.locator(Q + ' [data-ls="windows"]').click()
    page.wait_for_function("() => window.__toasts.length > 0")
    assert _cancels(page) == [{}]
    assert page.evaluate("window.__toasts")[-1] == {
        "msg": "Cancelling: its helper cancels it in Windows' print queue. " + WINDOWS_WORDS,
        "type": "success", "ms": 4000}
    page.wait_for_function("() => document.querySelector('#queue-label-jobs .fcc-lj-row').innerText"
                           ".startsWith('🚫 Cancelling in Windows')")
    assert _mark(page, "spool:57") == "🚫 cancelling in Windows"
    no_errors(page)


def test_a_held_job_keeps_its_one_press_cancel(isolated_page):
    """Waiting, held and unsure jobs keep today's buttons (spec 8): only a job being printed asks."""
    page = _board(isolated_page, [dict(S57, copies=3)])
    held = _djob(held="the printer is out of tape")
    _jobs(page, [held])
    _answer(page, dict(held, cancel_asked=1000))
    page.locator(JOBS + ' [data-lj-act="cancel"]').click()
    page.wait_for_function("() => window.__toasts.length > 0")
    assert page.locator(Q).count() == 0
    assert _cancels(page) == [{}]
    no_errors(page)


def test_the_question_has_its_help_is_readable_and_follows_its_job(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3)])
    job = _fjob(flight=_fl())
    _jobs(page, [job])
    _ask(page)
    assert page.locator(Q + " .fcc-help-btn").get_attribute("data-fcc-help") == "label-stop"
    assert page.evaluate("window.fccHelpKeyForOverlayId('fcc-label-stop-question')") == "label-stop"
    assert page.locator(Q + " [data-ls-job]").inner_text() == (
        "🖨️ On the Computer room printer: 3 labels (#57 ×3) · printing the 1st")
    panel = page.locator(PANEL)
    scored = {o.get("text", "")[:12] for o in contrast_offenders(panel, min_ratio=100)}
    assert any(t.startswith("Stop: keep") for t in scored) and any(t.startswith("It stops onc") for t in scored), scored
    assert contrast_offenders(panel) == []
    # Its helper's first word meanwhile: the printer has two copies now, and the words follow.
    _jobs(page, [_t1()])
    assert page.locator(Q + " [data-ls-words]").inner_text() == (
        "It stops once the printer has printed the 2 labels it already has (#57 ×2). 1 copy of #57 won't print.")
    assert page.locator(Q + " [data-ls-job]").inner_text() == (
        "🖨️ On the Computer room printer: 3 labels (#57 ×3) · 1 printed, printing the 2nd")
    # The job ended meanwhile: there is nothing left to stop. The question stays where it is and
    # says so, its stops turned off (the check of the review of 70b.7: it closed under the
    # pointer), and is still readable.
    _jobs(page, [dict(job, state="printed", done_at=1001, in_flight=None)])
    page.wait_for_function("() => document.querySelector('#fcc-label-stop-question [data-ls=\"keep\"]').disabled")
    assert page.locator(Q + " [data-ls-title]").inner_text() == "Nothing to stop now"
    assert page.locator(Q + " [data-ls-words]").inner_text() == (
        "That print job isn't printing any more, so there is nothing to stop: the list says where it is.")
    assert page.locator(Q + " [data-ls]").all_inner_texts() == [
        "Stop: keep them in the print queue", "Stop: take them off the print queue", "Close"]
    assert page.evaluate("window.__toasts.length") == 0, "the question says it: no toast under it"
    assert contrast_offenders(panel) == []
    page.locator(Q + ' [data-ls="no"]').click()
    page.wait_for_function("() => !document.getElementById('fcc-label-stop-question')")
    assert _cancels(page) == []
    no_errors(page)


def test_a_scan_closes_the_question_and_stops_nothing(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3)])
    _jobs(page, [_fjob(flight=_fl())])
    _ask(page)
    page.evaluate("() => window.closeLabelPrintForScan()")
    page.wait_for_function("() => !document.getElementById('fcc-label-stop-question')")
    assert _cancels(page) == []
    no_errors(page)


def test_a_job_whose_helper_cant_stop_part_way_says_so_once_with_no_cancel(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3)])
    old = _fjob(follows=False, can_cancel=False, helper=1, done_copies=[], in_flight=None)
    _jobs(page, [old])
    row = page.locator(JOBS + " .fcc-lj-row")
    words = "Its helper can't stop a job part-way: update the label helper on the PC the printer is plugged into."
    assert row.inner_text().count(words) == 1
    assert row.locator("[data-lj-act]").count() == 0
    assert contrast_offenders(page.locator(JOBS)) == []
    # A new helper's job whose plan FCC hasn't stored yet reads follows false for a moment.
    _jobs(page, [dict(old, helper=2)])
    assert words not in page.locator(JOBS + " .fcc-lj-row").inner_text()
    no_errors(page)


# --- What a job's row says ----------------------------------------------------------------

def test_a_jobs_row_says_how_far_it_has_got_copy_by_copy(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3), dict(SHELF, copies=2)])
    _jobs(page, [
        _t1("j1"),
        _fjob("j2", labels=[dict(SHELF, copies=2)], done=[_dc("location:SHELF-1", 2, finishing=0)],
              flight=_fl("location:SHELF-1", copy=1, part=3, parts=6)),
    ])
    rows = page.locator(JOBS + " .fcc-lj-row")
    assert look_printing("Computer room", "3 labels (#57 ×3)", "1 printed, printing the 2nd", nth="2nd", of=3) in rows.nth(0).inner_text()
    first = look_printing("Computer room", "2 labels (SHELF-1 ×2)", "printing the 1st", nth="1st", of=2)
    assert first + " (slot label 3 of 5)" in rows.nth(1).inner_text()
    # Copies FCC left out, and why.
    _jobs(page, [_fjob("j1", done=[_dc("spool:57", 3, printed=1, left_out=2, why="lowered")])])
    left_out = "1 printed; #57's other 2 left out (its count was lowered)"
    assert look_printing("Computer room", "3 labels (#57 ×3)", left_out) in rows.nth(0).inner_text()
    # A cancel asked: how each way stops.
    _jobs(page, [_fjob("j1", flight=_fl(), cancel_asked=1000), _djob("j2", cancel_asked=1000)])
    assert rows.nth(0).inner_text().startswith(STOPPING)
    assert rows.nth(1).inner_text().startswith("🚫 Cancelling in Windows")
    # After its second word: the 3rd copy is the one it is on, and the two before it printed.
    _jobs(page, [_t2("j1")])
    third = look_printing("Computer room", "3 labels (#57 ×3)", "2 printed, printing the 3rd", nth="3rd", of=3)
    assert third in rows.nth(0).inner_text()
    assert _mark(page, "spool:57") == "🖨️ printing: 3 of 3"
    assert contrast_offenders(page.locator(JOBS)) == []
    no_errors(page)


def test_it_didnt_print_on_a_job_that_printed_some_copies_never_says_its_label_is_still_queued(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=2)])
    job = _fjob(st="unsure", done=[_dc("spool:57", 3, printed=1)], flight=_fl(copy=2))
    _jobs(page, [job])
    _answer(page, dict(job, state="cancelled", done_at=1001, in_flight=None))
    page.locator(JOBS + ' [data-lj-act="cancel"]').click()          # It didn't print
    page.wait_for_function("() => window.__toasts.length > 0")
    assert _cancels(page) == [{}], "an unsure job's It didn't print asks nothing"
    assert page.evaluate("window.__toasts")[-1]["msg"] == (
        "Cancelled after 1 of its 3 labels printed: #57 ×2 stays in the print queue.")
    no_errors(page)


def test_it_printed_on_a_job_printed_copy_by_copy_says_fccs_own_words(isolated_page):
    """The review of 70b.7, contract-4 / page-3: the toast named the label its helper was handed
    next (#58), which was the one that stayed, and called it never sent; FCC's own words name the
    labels it took off."""
    page = _board(isolated_page, [dict(S57), dict(S58)])
    job = _fjob(st="unsure", labels=[dict(S57), dict(S58)],
                done=[_dc("spool:57", 1, finishing=1), _dc("spool:58", 1, finishing=1)], flight=_fl("spool:58", nth=2))
    _jobs(page, [job])
    words = "You said its last 2 labels printed: #57 and #58 left the print queue."
    _answer(page, dict(job, state="printed", done_at=1001, in_flight=None, words=words,
                       done_copies=[_dc("spool:57", 1, printed=1), _dc("spool:58", 1, printed=1)]))
    page.locator(JOBS + ' [data-lj-act="printed"]').click()
    page.wait_for_function("() => window.__toasts.length > 0")
    assert page.evaluate("window.__toasts")[-1] == {"msg": words, "type": "success", "ms": 4000}
    no_errors(page)


def test_it_printed_with_no_words_from_fcc_names_no_label_it_cant_vouch_for(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=2)])
    job = _fjob(st="unsure", done=[_dc("spool:57", 3, printed=1, finishing=1)], flight=_fl(copy=2, nth=2))
    _jobs(page, [job])
    _answer(page, dict(job, state="printed", done_at=1001, in_flight=None, words="",
                       done_copies=[_dc("spool:57", 3, printed=2)]))
    page.locator(JOBS + ' [data-lj-act="printed"]').click()
    page.wait_for_function("() => window.__toasts.length > 0")
    assert page.evaluate("window.__toasts")[-1]["msg"] == (
        "Marked printed: the labels FCC couldn't confirm left the print queue; the other one stays.")
    no_errors(page)


@pytest.mark.parametrize("state, done, said", [
    ("cancelled", [_dc("spool:57", 3, printed=1, taken_off=2)],
     ("#57's print job was cancelled after 1 copy of its 3 printed: you took the other 2 off the print queue.",
      "info", 4000)),
    ("cancelled", [_dc("spool:57", 3, printed=1)],
     ("#57's print job was cancelled after 1 copy of its 3 printed: the other 2 stay in the print queue.",
      "info", 4000)),
    ("printed", [_dc("spool:57", 3, printed=1, left_out=2)],
     ("1 copy of #57's label printed on the Computer room printer; the other 2 were left out.", "success", 4000)),
    # The check of the review of 70b.7 (W3): FCC can be unsure of two labels, and its words name
    # them; the toast said "Say whether the last one came out".
    ("unsure", [_dc("spool:57", 3, printed=1, finishing=2)],
     ("FCC can't tell whether all of 3 copies of #57's label printed on the Computer room printer. Answer it in 🛒 Queue's "
      "job list.", "warning", 7000)),
])
def test_print_at_once_says_what_printed_of_a_job_printed_copy_by_copy(isolated_page, state, done, said):
    page = _page(isolated_page, [dict(S57, copies=3)], window_open=False)
    _at_once(page)
    _made(page, _job("j1", "waiting", labels=[dict(S57, copies=3)]))
    _press(page, S57)
    _wait_toasts(page, 1)
    page.evaluate("(job) => { window.__ans.jobs.body.jobs = [job]; }", _fjob("j1", state, done=done, done_at=1001))
    _wait_toasts(page, 2)
    assert _toasts(page)[1] == said
    no_errors(page)


# --- The queue list: − and +, the marks, the rows that stay --------------------------------

def test_the_persons_case_minus_twice_while_the_first_copy_prints(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3)])
    _jobs(page, [_fjob(flight=_fl())])
    page.evaluate(PRINTING, ["commands", True, 3, 1])
    minus = page.locator(_row("spool:57") + ' [data-queue-copies="-1"]')
    minus.click()
    page.wait_for_function("() => window.__serverQueue[0].copies === 2")
    _wait_drawn(page, 1)
    minus.click()
    page.wait_for_function("() => window.__serverQueue[0].copies === undefined")
    _wait_drawn(page, 2)
    assert _copies_bodies(page) == [{"key": "spool:57", "add": -1}, {"key": "spool:57", "add": -1}]
    assert _drawn_toasts(page) == [
        ["#57: 2 copies left to print, counting the one printing now; its other one won't print.",
         "toast-msg toast-info"],
        ["#57: 1 copy left to print, the one printing now; its other 2 won't print.", "toast-msg toast-info"]]
    assert _shown(page, "spool:57") == "×1"
    no_errors(page)


def test_plus_while_a_job_prints_says_the_new_copy_waits_for_the_next_print(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3)])
    _jobs(page, [_fjob(flight=_fl())])
    page.evaluate(PRINTING, ["commands", True, 3, 1])
    page.locator(_row("spool:57") + ' [data-queue-copies="1"]').click()
    page.wait_for_function("() => window.__serverQueue[0].copies === 4")
    _wait_drawn(page, 1)
    assert _copies_bodies(page) == [{"key": "spool:57", "add": 1}]
    assert _drawn_toasts(page) == [[
        "#57: 1 more copy waits in the print queue for the next print; its print job prints the 3 it has.",
        "toast-msg toast-info"]]
    no_errors(page)


def test_minus_on_a_label_a_job_prints_whole_says_it_prints_them_all(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3)])
    _jobs(page, [_djob()])
    page.evaluate(PRINTING, ["driver", False, 3, 0])
    page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').click()
    _wait_drawn(page, 1)
    # An older helper the printer's own way prints every copy too.
    _jobs(page, [_fjob(follows=False, helper=1, can_cancel=False, done_copies=[], in_flight=None)])
    page.evaluate(PRINTING, ["commands", False, 3, 0])
    page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').click()
    _wait_drawn(page, 2)
    assert _drawn_toasts(page) == [
        ["#57's print job prints its 3 copies all the same: Windows has the whole job. "
         "To stop it, press Cancel… on the job at the top of the print queue.", "toast-msg toast-warning"],
        ["#57's print job prints its 3 copies all the same: its printer's helper can't leave copies out "
         "(update the label helper).", "toast-msg toast-warning"]]
    no_errors(page)


def test_minus_on_a_label_whose_job_waits_says_how_many_it_prints(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3)])
    _jobs(page, [_job("j1", "waiting", labels=[dict(S57, copies=3)])])
    page.evaluate(PRINTING, ["", False, 3, 0])
    page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').click()
    _wait_drawn(page, 1)
    assert _drawn_toasts(page) == [["#57's print job prints 2 copies when its printer takes it.",
                                    "toast-msg toast-info"]]
    no_errors(page)


def test_minus_on_a_label_a_job_took_before_fcc_said_how_it_prints_says_it_prints_them_all(isolated_page):
    """A job its printer took before FCC recorded how it prints (one taken across FCC's update:
    `printing_way` ''): it prints what it took, never "when its printer takes it"."""
    page = _board(isolated_page, [dict(S57, copies=3)])
    _jobs(page, [_job("j1", "taken", labels=[dict(S57, copies=3)])])
    page.evaluate("""() => { window.__printing = (key) => (key === 'spool:57'
        ? { printing: 3, printing_way: '', printing_follows: false } : {}); }""")
    page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').click()
    _wait_drawn(page, 1)
    assert _drawn_toasts(page) == [["#57's print job prints its 3 copies all the same.",
                                    "toast-msg toast-warning"]]
    no_errors(page)


def test_minus_that_finds_one_copy_left_says_the_copy_printing_now_finishes(isolated_page):
    """A copy printed since the list was drawn: the page shows ×2, FCC holds 1, and a step down stops at 1."""
    page = _board(isolated_page, [dict(S57, copies=2)])
    _jobs(page, [_fjob(labels=[dict(S57, copies=2)], done=[_dc("spool:57", 2, printed=1)], flight=_fl(copy=2))])
    page.evaluate(PRINTING, ["commands", True, 2, 1])
    page.evaluate("""() => { delete window.__serverQueue[0].copies;
        document.querySelector('[data-queue-key="spool:57"] [data-queue-copies="-1"]').click(); }""")
    _wait_drawn(page, 1)
    assert _drawn_toasts(page) == [["#57's copy printing now finishes: ❌ takes the label off, but not that copy.",
                                    "toast-msg toast-warning"]]
    assert _shown(page, "spool:57") == "×1"
    no_errors(page)


def test_minus_that_stops_at_one_while_the_printer_has_two_copies_names_both(isolated_page):
    """The check of the review of 70b.7 (P4): after its helper's first word the printer has two
    copies (the one printing and the one sent after it), and both finish; it said "that copy"."""
    page = _board(isolated_page, [dict(S57, copies=2)])
    _jobs(page, [_t1()])
    page.evaluate(PRINTING, ["commands", True, 3, 2])
    page.evaluate("""() => { delete window.__serverQueue[0].copies;
        document.querySelector('[data-queue-key="spool:57"] [data-queue-copies="-1"]').click(); }""")
    _wait_drawn(page, 1)
    assert _drawn_toasts(page) == [["#57's 2 copies its printer has already finish: ❌ takes the label off, but "
                                    "not those.", "toast-msg toast-warning"]]
    no_errors(page)


def test_minus_while_the_printer_has_two_copies_says_they_are_in_it(isolated_page):
    """P4: the words for the copies left to print count the two its printer has."""
    page = _board(isolated_page, [dict(S57, copies=3)])
    _jobs(page, [_t1()])
    page.evaluate(PRINTING, ["commands", True, 3, 2])
    page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').click()
    _wait_drawn(page, 1)
    assert _drawn_toasts(page) == [["#57: 2 copies left to print, all in its printer already; its other one "
                                    "won't print.", "toast-msg toast-info"]]
    no_errors(page)


def test_an_older_fcc_refusing_a_step_down_is_sent_the_count_once(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3)])
    page.evaluate("() => { window.__oldCopies = true; }")
    page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').click()
    page.wait_for_function("() => window.__serverQueue[0].copies === 2")
    assert _copies_bodies(page) == [{"key": "spool:57", "add": -1}, {"key": "spool:57", "copies": 2}]
    page.locator(_row("spool:57") + ' [data-queue-copies="1"]').click()
    page.wait_for_function("() => window.__serverQueue[0].copies === 3")
    assert _copies_bodies(page)[-1] == {"key": "spool:57", "add": 1}
    page.wait_for_timeout(200)
    assert _drawn_toasts(page) == [], "the older FCC set the count: nothing to warn of, and nothing new to say"
    assert _shown(page, "spool:57") == "×3"
    no_errors(page)


def test_a_queued_label_a_print_job_holds_says_so(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3), dict(S58), dict(S59), dict(SHELF), dict(S60)])
    _jobs(page, [
        _fjob("j1", flight=_fl()),
        _djob("j2", labels=[dict(S58)], done_copies=[_dc("spool:58", 1)]),
        _job("j3", "waiting", labels=[dict(S59)]),
        _job("j4", "unsure", labels=[dict(SHELF)]),
        _job("j5", "taken", labels=[dict(S60)]),                 # an older FCC's job
    ])
    assert _mark(page, "spool:57") == "🖨️ printing: 1 of 3"
    assert _mark(page, "spool:58") == "🖨️ printing through Windows"
    assert _mark(page, "spool:59") == "⏳ waiting for the Computer room printer"
    assert _mark(page, "location:SHELF-1") == "❓ may have printed: answer above"
    assert _mark(page, "spool:60") == "🖨️ printing"
    rows = page.locator("#queue-list-items")
    scored = {o.get("text", "")[:12] for o in contrast_offenders(rows, min_ratio=100)}
    assert any(t.startswith("🖨️ printing") for t in scored) and any(t.startswith("❓ may have") for t in scored), scored
    assert contrast_offenders(rows) == []
    # A label in a pill or box: the named size.
    assert page.evaluate("""() => { const p = document.createElement('span'); p.style.fontSize = 'var(--fcc-fs-label)';
        document.body.appendChild(p); const want = getComputedStyle(p).fontSize; p.remove();
        return Array.from(document.querySelectorAll('.fcc-queue-mark')).every((m) => getComputedStyle(m).fontSize === want); }""")
    # The job ended: no mark.
    _jobs(page, [])
    assert page.locator("#queue-list-items .fcc-queue-mark").count() == 0
    no_errors(page)


def test_a_row_whose_last_copy_printed_stays_in_its_place_with_print_again(isolated_page):
    page = _board(isolated_page, [dict(S57), dict(S58), dict(S59)])
    job = _fjob(labels=[dict(S57), dict(S58)], done=[_dc("spool:57", 1), _dc("spool:58", 1)], flight=_fl())
    _jobs(page, [job])
    before = {k: _y(page, k) for k in ("spool:58", "spool:59")}
    # #57's copy is out: FCC takes it off the queue, and the printer goes on to #58.
    _jobs(page, [dict(job, done_copies=[_dc("spool:57", 1, printed=1), _dc("spool:58", 1)], in_flight=_fl("spool:58"))])
    page.evaluate("() => { window.__serverQueue.splice(0, 1); loadQueue(); }")
    page.wait_for_function("() => window.labelQueue.length === 2")
    done = page.locator(_row("spool:57"))
    assert done.get_attribute("data-queue-done") == "1"
    assert done.locator(".fcc-queue-mark").inner_text() == "✓ printed"
    assert {k: _y(page, k) for k in ("spool:58", "spool:59")} == before, "no row moved under the pointer"
    in_list = {k: _y_in_list(page, k) for k in ("spool:58", "spool:59")}
    # Its queue buttons are gone (its label isn't in the queue any more), and ↻ Print again is there.
    assert done.locator("[data-queue-remove], [data-queue-copies], [data-pq-tick]").count() == 0
    assert done.locator(".fcc-q-btnrow button").all_inner_texts() == ["↻ Print again"]
    assert _mark(page, "spool:58") == "🖨️ printing: 1 of 1"
    scored = {o.get("text", "")[:9] for o in contrast_offenders(page.locator(LIST), min_ratio=100)}
    assert "✓ printed" in scored and "↻ Print a" in scored, scored
    assert contrast_offenders(page.locator(LIST)) == []
    # The job ended (#58 printed too): both rows stay where they were, for the rest of the
    # window's opening (Group 70d.1; the row left then before).
    _jobs(page, [dict(job, state="printed", done_at=1001, in_flight=None,
                      done_copies=[_dc("spool:57", 1, printed=1), _dc("spool:58", 1, printed=1)])])
    page.evaluate("() => { window.__serverQueue.splice(0, 1); loadQueue(); }")
    page.wait_for_function("() => window.labelQueue.length === 1")
    assert [page.locator(_row(k)).get_attribute("data-queue-done") for k in ("spool:57", "spool:58", "spool:59")] == [
        "1", "1", None]
    assert {k: _y_in_list(page, k) for k in ("spool:58", "spool:59")} == in_list
    # ↻ Print again puts #57 back in the print queue, once.
    page.locator(_again("spool:57")).click()
    page.wait_for_function("() => window.__serverQueue.some((q) => q.id === 57)")
    assert [r["body"]["items"] for r in reqs(page, "POST", "/api/state/queue/add")] == [[S57]]
    assert page.locator(_row("spool:57")).get_attribute("data-queue-done") is None
    no_errors(page)


@pytest.mark.parametrize("first", ["the queue", "the jobs"])
def test_a_label_printed_before_a_stop_stays_whichever_read_comes_first(isolated_page, first):
    """Group 70d.1: Derek's own case again, #57 ×3 stopped after its first copy, the other two
    taken off. #57 printed, so its row stays, ✓ printed, with ↻ Print again. The page reads the
    queue every 2 s and the jobs every 3 s, so FCC's end of the job reaches it in either order:
    the row must not hang on which came first."""
    page = _board(isolated_page, [dict(S57)])
    asked = _fjob(flight=_fl(), cancel_asked=1000, cancel_take_off=True, can_cancel=False,
                  done=[_dc("spool:57", 3, taken_off=2, finishing=1)])
    _jobs(page, [asked])
    ended = dict(asked, state="cancelled", done_at=1001, in_flight=None,
                 done_copies=[_dc("spool:57", 3, printed=1, taken_off=2)],
                 words="Cancelled after 1 of its 3 labels printed: you took #57's other 2 off the print queue.")

    def queue_read():
        page.evaluate("() => { window.__serverQueue.splice(0, 1); loadQueue(); }")
        page.wait_for_function("() => window.labelQueue.length === 0")

    if first == "the queue":
        queue_read()
        _jobs(page, [ended])
    else:
        _jobs(page, [ended])
        queue_read()
    done = page.locator(_row("spool:57"))
    assert done.count() == 1, "#57 printed: its row stays"
    assert done.get_attribute("data-queue-done") == "1"
    assert page.locator(_again("spool:57")).count() == 1
    no_errors(page)


def test_a_printed_row_goes_when_the_window_opens_again(isolated_page):
    page = _board(isolated_page, [dict(S57), dict(S58)])
    job = _fjob(labels=[dict(S57), dict(S58)], done=[_dc("spool:57", 1), _dc("spool:58", 1)], flight=_fl())
    _jobs(page, [job])
    _jobs(page, [dict(job, done_copies=[_dc("spool:57", 1, printed=1), _dc("spool:58", 1)], in_flight=_fl("spool:58"))])
    page.evaluate("() => { window.__serverQueue.splice(0, 1); loadQueue(); }")
    page.wait_for_function(f"() => !!document.querySelector('{_row('spool:57')}[data-queue-done]')")
    close_queue(page)
    open_queue(page, 1)
    assert page.locator(_row("spool:57")).count() == 0
    assert page.locator(_row("spool:58")).count() == 1
    # The jobs read after it opened bring it back no more than the opening did.
    _jobs(page, page.evaluate("window.__ans.jobs.body.jobs"))
    assert page.locator(_row("spool:57")).count() == 0
    no_errors(page)


def test_the_keyboard_on_a_row_that_printed_stays_on_that_row(isolated_page):
    """The review of 70b.7, page-2: the keyboard was on #57's −, and its last copy printed. It
    stays on #57's row, ✓ printed, where an Enter presses nothing, and Tab goes on from there:
    handed to the next row's −, the person's next Enter lowered a label nobody chose."""
    page = _board(isolated_page, [dict(S57, copies=2), dict(S58, copies=2)])
    job = _fjob(labels=[dict(S57, copies=2)], done=[_dc("spool:57", 2, finishing=2)], flight=_fl(copy=2))
    _jobs(page, [job])
    page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').focus()
    _jobs(page, [dict(job, done_copies=[_dc("spool:57", 2, printed=2)], in_flight=None)])
    page.evaluate("() => { window.__serverQueue.splice(0, 1); loadQueue(); }")
    page.wait_for_function("() => window.labelQueue.length === 1")
    assert page.evaluate("document.activeElement.getAttribute('data-queue-key')") == "spool:57"
    assert page.locator(_row("spool:57")).get_attribute("data-queue-done") == "1"
    page.keyboard.press("Enter")
    page.keyboard.press("Space")
    page.wait_for_timeout(200)
    assert _copies_bodies(page) == [] and reqs(page, "POST", "/api/state/queue/remove") == []
    # Its job ends with the keyboard still there: the row stays (Group 70d.1), the keyboard on
    # it, an Enter still presses nothing, and Tab goes on from there, to the row's own buttons.
    _jobs(page, [dict(job, state="printed", done_at=1001, done_copies=[_dc("spool:57", 2, printed=2)], in_flight=None)])
    page.wait_for_function(f"() => !document.querySelector('{JOBS} [data-lj-state=\"taken\"]')")
    assert page.evaluate("document.activeElement.getAttribute('data-queue-key')") == "spool:57"
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    assert [r["u"] for r in reqs(page, "POST") if "/api/state/queue/" in r["u"] or r["u"] == "/api/label_jobs"] == []
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.getAttribute('data-pq-pick')") == "spool:57", "Tab goes on from the row"
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.getAttribute('data-pq-again')") == "spool:57"
    no_errors(page)


def test_the_keyboard_on_a_remove_never_goes_to_another_rows_remove(isolated_page):
    """page-2, the review's own case: the keyboard on #57's ❌; #57's only copy printed and FCC
    took it off the queue before the person pressed Enter. The keyboard stays on #57's ✓ printed
    row, and the Enter takes off nothing (handed to #58's ❌, it took #58 off)."""
    page = _board(isolated_page, [dict(S57), dict(S58), dict(S59)])
    job = _fjob(labels=[dict(S57), dict(S58)], done=[_dc("spool:57", 1, finishing=1), _dc("spool:58", 1, finishing=1)],
                flight=_fl("spool:58", nth=2))
    _jobs(page, [job])
    page.locator(_row("spool:57") + " [data-queue-remove]").focus()
    _jobs(page, [dict(job, done_copies=[_dc("spool:57", 1, printed=1), _dc("spool:58", 1, finishing=1)])])
    page.evaluate("() => { window.__serverQueue.splice(0, 1); loadQueue(); }")
    page.wait_for_function("() => window.labelQueue.length === 2")
    assert page.evaluate("document.activeElement.getAttribute('data-queue-key')") == "spool:57"
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    assert reqs(page, "POST", "/api/state/queue/remove") == []
    assert page.evaluate("window.__serverQueue.map((q) => q.id)") == [58, 59]
    no_errors(page)


def test_the_keyboard_on_a_label_taken_off_elsewhere_stays_in_the_list(isolated_page):
    """Another window took #57 off while the keyboard was on its −: the keyboard stays in the
    list, never on #58's −."""
    page = _board(isolated_page, [dict(S57, copies=2), dict(S58, copies=2)])
    page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').focus()
    page.evaluate("() => { window.__serverQueue.splice(0, 1); loadQueue(); }")
    page.wait_for_function("() => window.labelQueue.length === 1")
    assert page.evaluate("document.activeElement.id") == "queue-list-items"
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    assert _copies_bodies(page) == []
    no_errors(page)


def test_a_label_taken_off_here_leaves_at_once_and_no_other_row_takes_the_keyboard(isolated_page):
    """❌ is the person's own: its row never stays as ✓ printed, and the next row's ❌ doesn't
    take the keyboard (a second Enter would take that label off too). Since Group 70c ❌ asks
    first, opening on Cancel."""
    page = _board(isolated_page, [dict(S57, copies=2), dict(S58)])
    _jobs(page, [_fjob(labels=[dict(S57, copies=2)], done=[_dc("spool:57", 2, printed=1)], flight=_fl(copy=2))])
    page.locator(_row("spool:57") + " [data-queue-remove]").focus()
    page.keyboard.press("Enter")
    # The question takes the keyboard a moment after it is drawn (mountOverlay's initialFocus).
    page.wait_for_function("() => document.activeElement && document.activeElement.dataset.dc === 'no'")
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.dataset.dc || null") == "yes"
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__serverQueue.length === 1 && window.labelQueue.length === 1")
    assert page.locator(_row("spool:57")).count() == 0
    assert page.evaluate("document.activeElement.dataset.queueRemove || null") is None
    assert reqs(page, "POST", "/api/state/queue/remove")[-1]["body"] == {"keys": ["spool:57"]}
    # And 🖨️ Print doesn't take it either (Group 70d.1: it prints now), once the list has drawn
    # again: a second Enter prints nothing.
    _wait_ticked(page, 1)
    page.wait_for_timeout(400)
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    assert _prints(page) == [] and len(reqs(page, "POST", "/api/state/queue/remove")) == 1
    no_errors(page)


# --- Print, in the same window (Group 70d.1: it was a 🖨️ Print labels window over this one) ---

def test_print_leaves_out_a_label_a_job_is_printing_and_follows_the_queue(isolated_page):
    page = _board(isolated_page, [dict(S57), dict(S58), dict(SHELF)])
    job = _fjob(labels=[dict(S57)], done=[_dc("spool:57", 1)], flight=_fl())
    _jobs(page, [job])
    tick57 = page.locator(_tick("spool:57"))
    assert not tick57.is_checked() and tick57.get_attribute("aria-disabled") == "true"
    assert tick57.get_attribute("title") == "In a print job: Print leaves it out."
    assert tick57.get_attribute("aria-label") == "#57: in a print job, so Print leaves it out"
    assert page.locator(_row("spool:57")).get_attribute("data-pq-held") == "1"
    assert _mark(page, "spool:57") == "🖨️ printing: 1 of 1", "its row says so"
    tick57.click(force=True)            # aria-disabled, never disabled: a person's click reaches it
    assert not tick57.is_checked(), "a label a job is printing can't be ticked"
    assert page.locator(GO).inner_text() == "🖨️ Print 3 labels"          # #58, SHELF-1 and its slot
    # Another browser's − or + while the window is up: its count follows the queue.
    page.evaluate("() => { window.__serverQueue[1].copies = 2; loadQueue(); }")
    page.wait_for_function(f"() => document.querySelector('{_row('spool:58')} .fcc-queue-copy-n').innerText === '×2'")
    assert page.locator(GO).inner_text() == "🖨️ Print 4 labels"
    # The job ended: the label can be ticked again, but isn't ticked by itself.
    _jobs(page, [dict(job, state="printed", done_at=1001, in_flight=None)])
    page.wait_for_function(f"() => !document.querySelector('{_row('spool:57')}[data-pq-held]')")
    assert not tick57.is_checked() and tick57.get_attribute("aria-disabled") is None
    assert page.locator(GO).inner_text() == "🖨️ Print 4 labels"
    page.locator(GO).click()
    page.wait_for_function("() => window.__req.some((r) => r.u === '/api/label_jobs' && r.method === 'POST')")
    assert [(p["keys"], p["shown"]) for p in _prints(page)] == [
        (["spool:58", "location:SHELF-1"], {"spool:58": 2, "location:SHELF-1": 1})]
    # Ticked by the person, it counts again.
    tick57.check()
    assert page.locator(GO).inner_text() == "🖨️ Print 5 labels"
    no_errors(page)


# --- Help -------------------------------------------------------------------------------

def test_the_help_names_the_buttons_a_person_sees(isolated_page):
    js = (MODULES / "help_texts.js").read_text(encoding="utf-8")
    assert "key: 'label-stop'" in js and "match: { overlay: 'fcc-label-stop-question' }" in js
    for words in ("Stop: keep them in the print queue", "Stop: take them off the print queue", "Don\\'t stop",
                  "Cancel it in Windows\\' print queue", "Don\\'t cancel"):
        assert words in js, words
    assert "Each copy leaves the queue as its printer prints it" in js
    assert "✓ printed" in js


# --- The review of Group 70b.7 ---------------------------------------------------------------

def test_after_the_first_word_the_row_the_mark_and_the_question_agree(isolated_page):
    """page-1 / contract-1: the row said "printing the 1st" beside the mark's "2 of 3", and the
    question said one copy more "won't print" than a stop stops (copies 1 and 2 both print)."""
    page = _board(isolated_page, [dict(S57, copies=3)])
    _jobs(page, [_t1()])
    assert page.locator(JOBS + " .fcc-lj-row").inner_text().startswith(
        look_printing("Computer room", "3 labels (#57 ×3)", "1 printed, printing the 2nd", nth="2nd", of=3))
    assert _mark(page, "spool:57") == "🖨️ printing: 2 of 3"
    _ask(page)
    assert page.locator(Q + " [data-ls-words]").inner_text() == (
        "It stops once the printer has printed the 2 labels it already has (#57 ×2). 1 copy of #57 won't print.")
    no_errors(page)


def test_the_question_stays_up_once_nothing_is_left_to_stop_and_an_enter_meant_for_it_stops_nothing(isolated_page):
    """page-4, and the check of the review of 70b.7 (P1): its job's next word left nothing to stop
    (can_cancel false). The question stays up and says so, its stops turned off and Don't stop now
    Close, the keyboard moved from Stop to Close: an Enter meant for Stop closes it and stops
    nothing, and the keyboard goes to the job list, where a Space presses nothing. (It closed by
    itself, and a click meant for it reached the print queue window under it.)"""
    page = _board(isolated_page, [dict(S57, copies=3)])
    _jobs(page, [_t1()])
    _ask(page)
    _wait_focus(page, "keep")
    _jobs(page, [_t2()])
    page.wait_for_function("() => document.querySelector('#fcc-label-stop-question [data-ls=\"keep\"]').disabled")
    assert page.locator(Q + " [data-ls-title]").inner_text() == "Nothing to stop now"
    assert page.locator(Q + " [data-ls-words]").inner_text() == (
        "That print job is printing its last labels now, so there is nothing left to stop: the list says how it goes.")
    assert page.evaluate("() => Array.from(document.querySelectorAll('#fcc-label-stop-question [data-ls]'))"
                         ".map((b) => [b.dataset.ls, b.innerText, b.disabled])") == [
        ["keep", "Stop: keep them in the print queue", True], ["off", "Stop: take them off the print queue", True],
        ["no", "Close", False]]
    assert page.locator(Q + " [data-ls-foot]").inner_text() == "Tab moves · Enter presses · Esc: Close"
    assert _focused_answer(page) == "no"
    assert page.evaluate("window.__toasts.length") == 0
    page.keyboard.press("ArrowLeft")            # the arrows skip the stops turned off
    assert _focused_answer(page) == "no"
    page.keyboard.press("Enter")                # meant for Stop: keep them in the print queue
    page.wait_for_function("() => !document.getElementById('fcc-label-stop-question')")
    assert page.evaluate("document.activeElement.id") == "queue-label-jobs"
    assert page.locator(JOBS + ' [data-lj-act="cancel"]').count() == 0
    page.keyboard.press("Space")
    page.wait_for_timeout(200)
    assert _cancels(page) == [] and _prints(page) == []
    no_errors(page)


def test_a_click_meant_for_a_stop_after_its_job_moved_on_presses_nothing(isolated_page):
    """The check of the review of 70b.7 (P1): the person reads the question and goes to press
    Stop: take them off the print queue; its job's next word leaves nothing to stop just before
    the click. The question is still where it was, that stop turned off: the click presses
    nothing. (It closed, and the click landed on the print queue window under it: at 1366x768
    with four labels queued, on #60's ❌, which took #60 off.)"""
    page = _board(isolated_page, [dict(S57, copies=3), dict(S58), dict(S59), dict(S60)])
    page.set_viewport_size({"width": 1366, "height": 768})
    _jobs(page, [_t1()])
    _ask(page)
    page.wait_for_timeout(800)                  # past its answers' arming: the person read it
    box = page.locator(Q + ' [data-ls="off"]').bounding_box()
    spot = [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2]
    page.mouse.move(*spot)
    _jobs(page, [_t2()])
    page.wait_for_timeout(150)
    page.mouse.click(*spot)
    page.wait_for_timeout(300)
    assert page.evaluate("""([x, y]) => { const el = document.elementFromPoint(x, y);
        const b = el && el.closest('#fcc-label-stop-question [data-ls]');
        return b ? [b.dataset.ls, b.disabled] : null; }""", spot) == ["off", True]
    assert _cancels(page) == []
    assert reqs(page, "POST", "/api/state/queue/remove") == []
    assert page.evaluate("() => window.__serverQueue.map((q) => q.type + ':' + q.id)") == [
        "spool:57", "spool:58", "spool:59", "spool:60"]
    page.locator(Q + ' [data-ls="no"]').click()        # Close
    page.wait_for_function("() => !document.getElementById('fcc-label-stop-question')")
    assert _cancels(page) == []
    no_errors(page)


def test_a_double_enter_on_an_answer_presses_nothing_the_keyboard_is_handed(isolated_page):
    """page-5: a key's answer hands the keyboard on, Don't stop's to the job's Cancel and a stop's
    to somewhere in the window. The second Enter of a double Enter there presses nothing: it
    asked again, with the keyboard on Stop, or opened the print window (since Group 70d.1 it
    would print #58)."""
    page = _board(isolated_page, [dict(S57, copies=3), dict(S58)])
    job = _t1()
    _jobs(page, [job])
    _wait_ticked(page, 1)
    page.locator(JOBS + ' [data-lj-act="cancel"]').focus()
    page.keyboard.press("Enter")
    page.wait_for_selector(PANEL)
    _wait_focus(page, "keep")
    page.wait_for_timeout(750)                  # past the double press the opening Enter guards
    page.keyboard.press("ArrowLeft")
    assert _focused_answer(page) == "no"
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    assert page.locator(Q).count() == 0, "Don't stop's second Enter asked nothing again"
    assert page.evaluate("document.activeElement.dataset.ljAct") == "cancel" and _cancels(page) == []
    # A moment later the job's Cancel asks, as ever.
    page.wait_for_timeout(700)
    page.keyboard.press("Enter")
    page.wait_for_selector(PANEL)
    _wait_focus(page, "keep")
    page.wait_for_timeout(750)
    _answer(page, dict(job, cancel_asked=1000, can_cancel=False))
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__toasts.length > 0")
    page.wait_for_timeout(300)
    assert _cancels(page) == [{"take_off": False}], "one stop, sent once"
    assert _prints(page) == [], "the second Enter printed nothing"
    # (Where the keyboard goes: test_an_answer_keeps_the_keyboard_in_the_window_where_an_enter_prints_nothing.)
    no_errors(page)


def test_a_row_whose_copy_is_being_cut_stays_when_the_queue_is_read_before_the_jobs(isolated_page):
    """contract-3: in a job of #57 and #58, #57's copy is printed and being cut while the printer
    goes on to #58 (FCC's in_flight names #58). The queue's read, every 2 s, lands before the
    jobs' read, every 3 s, two times in three: it finds #57 gone before the jobs say it printed.
    Its row stays, ✓ printed, and the rows under it don't move."""
    page = _board(isolated_page, [dict(S57), dict(S58), dict(S59)])
    w1 = _fjob(labels=[dict(S57), dict(S58)], done=[_dc("spool:57", 1, finishing=1), _dc("spool:58", 1, finishing=1)],
               flight=_fl("spool:58", nth=2))
    _jobs(page, [w1])
    assert _mark(page, "spool:57") == "🖨️ printing: 1 of 1", "its copy is in the printer still"
    assert _mark(page, "spool:58") == "🖨️ printing: 1 of 1"
    before = {k: _y(page, k) for k in ("spool:58", "spool:59")}
    page.evaluate("() => { window.__serverQueue.splice(0, 1); loadQueue(); }")
    page.wait_for_function("() => window.labelQueue.length === 2")
    assert page.locator(_row("spool:57")).get_attribute("data-queue-done") == "1"
    assert {k: _y(page, k) for k in ("spool:58", "spool:59")} == before, "no row moved under the pointer"
    no_errors(page)


def test_an_unsure_job_printed_copy_by_copy_says_what_its_buttons_do(isolated_page):
    """contract-8: It printed takes off only the labels FCC couldn't confirm, and It didn't print
    keeps them queued; the copies that printed have left the queue already."""
    page = _board(isolated_page, [dict(S57, copies=2)])
    _jobs(page, [_fjob(st="unsure", done=[_dc("spool:57", 3, printed=1, finishing=1)], flight=_fl(copy=2, nth=2))])
    titles = {b.get_attribute("data-lj-act"): b.get_attribute("title")
              for b in page.locator(JOBS + " [data-lj-act]").all()}
    assert titles["printed"] == (
        "The labels FCC couldn't confirm came out: they leave the print queue. The ones never sent stay.")
    assert titles["cancel"] == ("The labels FCC couldn't confirm didn't come out: the job is closed and they stay "
                                "in the print queue. The ones that printed have left it already.")
    no_errors(page)


def test_an_unsure_job_a_stop_took_labels_off_says_what_its_buttons_do_and_fccs_words(isolated_page):
    """The check of the review of 70b.7 (P3): Stop: take them off took copy 3 off, then FCC lost
    sight of the job. Its buttons said the ones never sent stay and that some printed, and It
    didn't print said "its 3 labels stay"; FCC's own words say what stays."""
    page = _board(isolated_page, [dict(S57, copies=2)])
    job = _fjob(st="unsure", cancel_asked=1000, cancel_take_off=True,
                done=[_dc("spool:57", 3, taken_off=1, finishing=2)], flight=_fl(copy=2, nth=2))
    _jobs(page, [job])
    titles = {b.get_attribute("data-lj-act"): b.get_attribute("title")
              for b in page.locator(JOBS + " [data-lj-act]").all()}
    assert titles["printed"] == ("The labels FCC couldn't confirm came out: they leave the print queue. The ones "
                                 "your stop took off have left it already.")
    assert titles["cancel"] == ("The labels FCC couldn't confirm didn't come out: the job is closed and they stay "
                                "in the print queue. The ones your stop took off have left it already.")
    words = ("Cancelled. You said its first 2 labels didn't print: #57 ×2 stays in the print queue; you took 1 "
             "copy of #57 off the print queue.")
    _answer(page, dict(job, state="cancelled", done_at=1001, in_flight=None, words=words))
    page.locator(JOBS + ' [data-lj-act="cancel"]').click()          # It didn't print
    page.wait_for_function("() => window.__toasts.length > 0")
    assert page.evaluate("window.__toasts")[-1] == {"msg": words, "type": "success", "ms": 4000}
    no_errors(page)


def test_an_unsure_job_that_printed_nothing_never_says_some_printed(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3)])
    _jobs(page, [_fjob(st="unsure", done=[_dc("spool:57", 3, finishing=2)], flight=_fl(copy=2, nth=2))])
    titles = {b.get_attribute("data-lj-act"): b.get_attribute("title")
              for b in page.locator(JOBS + " [data-lj-act]").all()}
    assert titles["cancel"] == ("The labels FCC couldn't confirm didn't come out: the job is closed and they stay "
                                "in the print queue.")
    no_errors(page)


def test_minus_on_a_label_whose_job_fcc_is_unsure_of_says_to_answer_it(isolated_page):
    """contract-7: a job FCC is unsure of prints nothing by itself (FCC answers printing 0); the
    toast said copies were "left to print, counting the one printing now"."""
    page = _board(isolated_page, [dict(S57, copies=3)])
    _jobs(page, [_fjob(st="unsure", done=[_dc("spool:57", 3, finishing=2)], flight=_fl(copy=2, nth=2))])
    page.evaluate("""() => { window.__printing = (key) => (key === 'spool:57'
        ? { printing: 0, printing_way: 'commands', printing_follows: true, printing_state: 'unsure',
            printing_helper: 2 } : {}); }""")
    page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').click()
    _wait_drawn(page, 1)
    assert _drawn_toasts(page) == [[
        "#57: the print queue holds 2 copies now. Its print job may have printed: answer it at the top of the print queue.",
        "toast-msg toast-info"]]
    no_errors(page)


def test_minus_while_fcc_draws_a_new_helpers_job_never_says_to_update_the_helper(isolated_page):
    """page-7: FCC is still drawing a new helper's job (no plan stored yet, so it reads follows
    false): the job follows the print queue's count once it starts, and the helper is up to date."""
    page = _board(isolated_page, [dict(S57, copies=3)])
    _jobs(page, [_fjob(follows=False, can_cancel=False, done_copies=[], in_flight=None)])
    page.evaluate("""() => { window.__printing = (key) => (key === 'spool:57'
        ? { printing: 3, printing_way: 'commands', printing_follows: false, printing_state: 'taken',
            printing_helper: 2 } : {}); }""")
    page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').click()
    _wait_drawn(page, 1)
    assert _drawn_toasts(page) == [[
        "#57's print job is being handed to its printer now: it prints 2 copies once it starts, as the print "
        "queue holds now.", "toast-msg toast-info"]]
    no_errors(page)


# Bootstrap 5.3's rules these rows use, written out: the test page loads no Bootstrap (its CDN).
BS_ROWS = """
*, *::before, *::after { box-sizing: border-box; }
body { margin:0; font-family: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
       font-size:1rem; line-height:1.5; }
.modal { position:fixed; top:0; left:0; z-index:1055; width:100%; height:100%; overflow-x:hidden; overflow-y:auto; }
.modal-dialog { position:relative; width:auto; margin:.5rem; }
@media (min-width:576px) { .modal-dialog { max-width:var(--bs-modal-width); margin:1.75rem auto; } }
.modal-content { position:relative; display:flex; flex-direction:column; width:100%; }
.modal-body { position:relative; flex:1 1 auto; padding:1rem; }
.list-group { display:flex; flex-direction:column; padding-left:0; margin-bottom:0; }
.list-group-item { position:relative; display:block; padding:.5rem 1rem; border:1px solid #6c757d; }
.d-flex { display:flex !important; } .d-inline-flex { display:inline-flex !important; }
.flex-column { flex-direction:column !important; }
.justify-content-between { justify-content:space-between !important; }
.align-items-center { align-items:center !important; }
.flex-shrink-0 { flex-shrink:0 !important; }
.text-truncate { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.ms-2 { margin-left:.5rem !important; } .me-2 { margin-right:.5rem !important; }
.btn { display:inline-block; padding:.375rem .75rem; font-size:1rem; line-height:1.5; border:1px solid transparent; }
.btn-sm { padding:.25rem .5rem; font-size:.875rem; }
.fw-bold { font-weight:700 !important; }
"""

ROW_ROOM = """() => Array.from(document.querySelectorAll('#queue-list-items .fcc-queue-row')).map((row) => {
    const text = row.querySelector('.fcc-queue-text').getBoundingClientRect();
    const mark = row.querySelector('.fcc-queue-mark');
    const x = row.querySelector('[data-queue-remove]').getBoundingClientRect();
    const box = document.querySelector('#queueModal .modal-content').getBoundingClientRect();
    return { key: row.dataset.queueKey, name: Math.round(text.width),
             below: mark ? mark.getBoundingClientRect().top >= text.bottom - 1 : null,
             past: Math.round(x.right - box.right) };
})"""


@pytest.mark.parametrize("width, height, size", [(1600, 1300, "standard"), (1600, 1300, "xlarge"),
                                                 (1366, 768, "standard"), (390, 844, "standard")])
def test_a_rows_mark_takes_no_room_from_its_name_nor_pushes_its_buttons_out(isolated_page, width, height, size):
    """page-6: the mark sat beside the buttons, nowrap: a held label's name shrank to nothing in
    the 500 px window, a long printer name hid the whole label, and on a phone ❌ went past the
    window's edge. It is on a line of its own under the name now: each name keeps the room it has
    with no mark, and every ❌ is inside the window."""
    queue = [dict(S57, display="Prusament - PLA - Galaxy Black", copies=3),
             dict(S58, display="Sunlu - PETG - Transparent Blue"),
             dict(S59, display="Polymaker - PLA - Teal Green"),
             dict(S60, display="Elegoo - PLA - Matte Red")]
    page = _board(isolated_page, queue)
    page.add_style_tag(content=BS_ROWS)
    page.set_viewport_size({"width": width, "height": height})
    page.evaluate("(s) => document.documentElement.setAttribute('data-fcc-text-size', s)", size)
    page.wait_for_timeout(50)
    bare = {r["key"]: r for r in page.evaluate(ROW_ROOM)}
    _jobs(page, [_fjob(labels=[dict(S57, copies=3), dict(S58)], done=[_dc("spool:57", 3, finishing=2), _dc("spool:58", 1)],
                       flight=_fl(copy=2, nth=2)),
                 _job("j3", "waiting", labels=[dict(S59)], name="Label printer in the garage"),
                 _job("j4", "unsure", labels=[dict(S60)])])
    page.wait_for_timeout(50)
    marked = page.evaluate(ROW_ROOM)
    assert [r["below"] for r in marked] == [True, True, True, True], marked
    for r in marked:
        assert abs(r["name"] - bare[r["key"]]["name"]) <= 1, (r, bare[r["key"]])
        assert r["past"] <= 0, r
    no_errors(page)
