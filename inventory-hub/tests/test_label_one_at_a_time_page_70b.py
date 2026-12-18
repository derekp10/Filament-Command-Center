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
  its place, ✓ printed, until its job ends or the window opens again.
- The 🖨️ Print labels window leaves out a label a job is printing now.

Hermetic: the REAL overlay_mount.js, inv_core.js, inv_config.js, inv_queue.js,
inv_label_print.js and the help registry in `isolated_page` (test_label_copies_page_70b6's
page, its stand-in queue and job routes), so it runs under --offline. Every new field is read
as optional: an older FCC's answers keep today's words and buttons (test_label_print_page_70b.py
and test_label_copies_page_70b6.py pin those).
"""
from __future__ import annotations

import pytest

from conftest import contrast_offenders
from test_label_copies_page_70b6 import S57, S58, _drawn_toasts, _page, _row, _shown
from test_label_print_now_70b6 import _at_once, _made, _press, _toasts, _wait_toasts
from test_label_print_page_70b import GO, JOBS, LABEL, MODULES, WINDOW, _job, no_errors, reqs

Q = "#fcc-label-stop-question"
PANEL = Q + " .fcc-ls-panel"
S59 = {"id": 59, "type": "spool", "display": "#59"}
S60 = {"id": 60, "type": "spool", "display": "#60"}
SHELF = {"id": "SHELF-1", "type": "location", "display": "SHELF-1"}

KEEP_WORDS = "Stopping after the label the printer is on now: the labels it doesn't print stay in the print queue."
OFF_WORDS = ("Stopping after the label the printer is on now: you took the labels it doesn't print off the "
             "print queue.")
WINDOWS_WORDS = ("Windows has probably sent its labels to the printer already, so they may all print: FCC then "
                 "asks you whether it printed.")


def _dc(key, copies, printed=0, left_out=0, taken_off=0, stays=None, **extra):
    """One label's copies in a job (public(job)'s done_copies)."""
    d = {"key": key, "copies": copies, "printed": printed, "left_out": left_out, "taken_off": taken_off,
         "stays": copies - printed - left_out - taken_off if stays is None else stays}
    d.update(extra)
    return d


def _fl(key="spool:57", copy=1, part=0, parts=1):
    """The picture the printer is on (public(job)'s in_flight)."""
    return {"key": key, "copy": copy, "part": part, "parts": parts}


def _fjob(jid="j1", st="taken", labels=None, done=None, flight=None, **extra):
    """A job a new helper prints the printer's own way, copy by copy."""
    j = _job(jid, st, labels=labels or [dict(S57, copies=3)])
    j.update(way="commands", follows=True, can_cancel=True, helper=2, close="", cancel_take_off=False,
             done_copies=[_dc("spool:57", 3)] if done is None else done, in_flight=flight)
    j.update(extra)
    return j


def _djob(jid="j1", st="taken", labels=None, **extra):
    """A job printing through Windows' driver."""
    j = _job(jid, st, labels=labels or [dict(S57, copies=3)])
    j.update(way="driver", follows=False, can_cancel=True, helper=2, close="", cancel_take_off=False,
             done_copies=[_dc("spool:57", 3)], in_flight=None, held="")
    j.update(extra)
    return j


# FCC's print queue's remove (routes_state_pulse.py's shape), for the stand-in queue.
REMOVE_ROUTE = r"""() => {
    const before = window.fetch;
    window.fetch = function (url, opts) {
        if (String(url) === '/api/state/queue/remove') {
            const body = JSON.parse(opts.body);
            window.__req.push({ u: String(url), method: 'POST', body });
            window.__serverQueue = window.__serverQueue.filter((q) => !body.keys.includes(`${q.type}:${q.id}`));
            window.__rev += 1;
            const out = { success: true, queue: JSON.parse(JSON.stringify(window.__serverQueue)), rev: 'boot:' + window.__rev };
            return Promise.resolve({ ok: true, status: 200, headers: { get: () => null }, json: () => Promise.resolve(out) });
        }
        return before.apply(this, arguments);
    };
}"""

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
    page = _page(isolated_page, queue)
    page.evaluate("() => document.getElementById('queueModal').dispatchEvent(new Event('show.bs.modal', { bubbles: true }))")
    page.evaluate(REMOVE_ROUTE)
    return page


def _jobs(page, jobs):
    """FCC's job list is `jobs` from now on, and the page has read it."""
    page.evaluate("""async (jobs) => { window.__ans.jobs.body.jobs = jobs;
        await window.readLabelJobs(); await window.readLabelJobs(); }""", jobs)


def _answer(page, job):
    """FCC's answer to the next job action, and its job list from then on."""
    page.evaluate("(job) => { window.__ans.act.body.job = job; window.__ans.jobs.body.jobs = [job]; }", job)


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


def _copies_bodies(page):
    return [r["body"] for r in reqs(page, "POST", "/api/state/queue/copies")]


def _wait_drawn(page, n):
    page.wait_for_function(f"() => document.querySelectorAll('#toast-container .toast-msg').length >= {n}")


def _mark(page, key):
    return page.locator(_row(key) + " .fcc-queue-mark").inner_text()


def _y(page, key):
    return round(page.locator(_row(key)).bounding_box()["y"], 1)


# --- Cancel on a job being printed asks first -------------------------------------------

def test_cancel_on_a_job_being_printed_asks_first_and_keep_keeps_the_rest_queued(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=3)])
    job = _fjob(flight=_fl())
    _jobs(page, [job])
    row = page.locator(JOBS + " .fcc-lj-row")
    assert row.inner_text().startswith("⏳ Printing on “Computer room”: 3 labels (#57 ×3) · printing the 1st")
    _ask(page)
    assert page.locator(Q + " .fcc-ls-title").inner_text() == "Stop this print job?"
    assert page.locator(Q + " [data-ls-words]").inner_text() == (
        "It stops after the label the printer is on now (one more may come out if the printer already had it). "
        "#57 ×2 won't print.")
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
                           ".startsWith('🚫 Stopping after the label the printer is on')")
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
    _jobs(page, [dict(asked, state="cancelled", done_at=999, in_flight=None,
                      done_copies=[_dc("spool:57", 3, printed=1, taken_off=2)],
                      words="Cancelled after 1 of its 3 labels printed: you took #57's other 2 off the print queue.")])
    page.evaluate("() => { window.__serverQueue.splice(0, 1); loadQueue(); }")
    page.wait_for_function("() => window.labelQueue.length === 0")
    assert "Cancelled after 1 of its 3 labels printed: you took #57's other 2 off the print queue." in (
        page.locator(JOBS + " .fcc-lj-row").inner_text())
    assert page.locator("#queue-list-items .fcc-queue-row").count() == 0, "its job has ended: no ✓ printed row stays"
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


def test_an_answer_hands_the_keyboard_to_print_labels_never_to_the_page(isolated_page):
    """The answer pressed from the keyboard goes with the question, and the job being stopped has
    no Cancel any more: the keyboard goes to the window's 🖨️ Print labels, as a queue row that
    went by itself hands it on, so the next Tab or Enter stays in the window."""
    page = _board(isolated_page, [dict(S57, copies=3)])
    job = _fjob(flight=_fl())
    _jobs(page, [job])
    page.locator(JOBS + ' [data-lj-act="cancel"]').focus()
    page.keyboard.press("Enter")
    page.wait_for_selector(PANEL)
    _wait_focus(page, "keep")
    page.wait_for_timeout(750)                  # past the double press the opening Enter guards
    _answer(page, dict(job, cancel_asked=1000))
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__toasts.length > 0")
    assert _cancels(page) == [{"take_off": False}]
    page.wait_for_function("() => document.activeElement && document.activeElement.id === 'btn-queue-print'",
                           timeout=3000)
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
    assert page.locator(JOBS + " .fcc-lj-row").inner_text().startswith("⏳ Printing on “Computer room”")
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
        "🖨️ “Computer room”: 3 labels (#57 ×3) · printing the 1st")
    panel = page.locator(PANEL)
    scored = {o.get("text", "")[:12] for o in contrast_offenders(panel, min_ratio=100)}
    assert any(t.startswith("Stop: keep") for t in scored) and any(t.startswith("It stops aft") for t in scored), scored
    assert contrast_offenders(panel) == []
    # The first copy printed meanwhile: its words say what won't print now.
    _jobs(page, [dict(job, done_copies=[_dc("spool:57", 3, printed=1)], in_flight=_fl(copy=2))])
    assert page.locator(Q + " [data-ls-words]").inner_text().endswith(" 1 copy of #57 won't print.")
    # The job ended meanwhile: there is nothing left to stop, so the question closes and says so.
    _jobs(page, [dict(job, state="printed", done_at=1000, in_flight=None)])
    page.wait_for_function("() => !document.getElementById('fcc-label-stop-question')")
    assert page.evaluate("window.__toasts")[-1] == {
        "msg": "That print job isn't printing any more, so there is nothing to stop: the list says where it is.",
        "type": "info", "ms": 7000}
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
        _fjob("j1", done=[_dc("spool:57", 3, printed=1)], flight=_fl(copy=2)),
        _fjob("j2", labels=[dict(SHELF, copies=2)], done=[_dc("location:SHELF-1", 2)],
              flight=_fl("location:SHELF-1", copy=1, part=3, parts=6)),
    ])
    rows = page.locator(JOBS + " .fcc-lj-row")
    assert "⏳ Printing on “Computer room”: 3 labels (#57 ×3) · 1 printed, printing the 2nd" in rows.nth(0).inner_text()
    assert "2 labels (SHELF-1 ×2) · printing the 1st (slot label 3 of 5)" in rows.nth(1).inner_text()
    # Copies FCC left out, and why.
    _jobs(page, [_fjob("j1", done=[_dc("spool:57", 3, printed=1, left_out=2, why="lowered")])])
    assert "3 labels (#57 ×3) · 1 printed; #57's other 2 left out (its count was lowered)" in rows.nth(0).inner_text()
    # A cancel asked: how each way stops.
    _jobs(page, [_fjob("j1", flight=_fl(), cancel_asked=1000), _djob("j2", cancel_asked=1000)])
    assert rows.nth(0).inner_text().startswith("🚫 Stopping after the label the printer is on")
    assert rows.nth(1).inner_text().startswith("🚫 Cancelling in Windows")
    assert contrast_offenders(page.locator(JOBS)) == []
    no_errors(page)


def test_it_didnt_print_on_a_job_that_printed_some_copies_never_says_its_label_is_still_queued(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=2)])
    job = _fjob(st="unsure", done=[_dc("spool:57", 3, printed=1)], flight=_fl(copy=2))
    _jobs(page, [job])
    _answer(page, dict(job, state="cancelled", done_at=1000, in_flight=None))
    page.locator(JOBS + ' [data-lj-act="cancel"]').click()          # It didn't print
    page.wait_for_function("() => window.__toasts.length > 0")
    assert _cancels(page) == [{}], "an unsure job's It didn't print asks nothing"
    assert page.evaluate("window.__toasts")[-1]["msg"] == (
        "Cancelled after 1 of its 3 labels printed: #57 ×2 stays in the print queue.")
    no_errors(page)


def test_it_printed_on_a_job_printed_copy_by_copy_names_the_label_fcc_couldnt_confirm(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=2)])
    job = _fjob(st="unsure", done=[_dc("spool:57", 3, printed=1)], flight=_fl(copy=2))
    _jobs(page, [job])
    _answer(page, dict(job, state="printed", done_at=1000, in_flight=None, done_copies=[_dc("spool:57", 3, printed=2)]))
    page.locator(JOBS + ' [data-lj-act="printed"]').click()
    page.wait_for_function("() => window.__toasts.length > 0")
    assert page.evaluate("window.__toasts")[-1]["msg"] == (
        "Marked printed: #57's label that FCC couldn't confirm left the print queue; "
        "the other one wasn't sent and stays.")
    no_errors(page)


@pytest.mark.parametrize("state, done, said", [
    ("cancelled", [_dc("spool:57", 3, printed=1, taken_off=2)],
     ("#57's print job was cancelled after 1 copy of its 3 printed: you took the other 2 off the print queue.",
      "info", 4000)),
    ("cancelled", [_dc("spool:57", 3, printed=1)],
     ("#57's print job was cancelled after 1 copy of its 3 printed: the other 2 stay in the print queue.",
      "info", 4000)),
    ("printed", [_dc("spool:57", 3, printed=1, left_out=2)],
     ("1 copy of #57's label printed on “Computer room”; the other 2 were left out.", "success", 4000)),
])
def test_print_at_once_says_what_printed_of_a_job_printed_copy_by_copy(isolated_page, state, done, said):
    page = _page(isolated_page, [dict(S57, copies=3)], window_open=False)
    _at_once(page)
    _made(page, _job("j1", "waiting", labels=[dict(S57, copies=3)]))
    _press(page, S57)
    _wait_toasts(page, 1)
    page.evaluate("(job) => { window.__ans.jobs.body.jobs = [job]; }", _fjob("j1", state, done=done, done_at=999))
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
         "To stop it, press Cancel on the job below.", "toast-msg toast-warning"],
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
    assert _mark(page, "spool:59") == "⏳ waiting for “Computer room”"
    assert _mark(page, "location:SHELF-1") == "❓ may have printed: answer below"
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


def test_a_row_whose_last_copy_printed_stays_in_its_place_until_its_job_ends(isolated_page):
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
    assert done.locator("button").evaluate_all(
        "(bs) => bs.every((b) => getComputedStyle(b).visibility === 'hidden')"), "its buttons are gone from use"
    assert done.locator("[data-queue-remove]").is_disabled()
    assert _mark(page, "spool:58") == "🖨️ printing: 1 of 1"
    scored = {o.get("text", "")[:9] for o in contrast_offenders(page.locator("#queue-list-items"), min_ratio=100)}
    assert "✓ printed" in scored, scored
    assert contrast_offenders(page.locator("#queue-list-items")) == []
    # The job ended: the row goes.
    _jobs(page, [dict(job, state="printed", done_at=1000, in_flight=None,
                      done_copies=[_dc("spool:57", 1, printed=1), _dc("spool:58", 1, printed=1)])])
    page.wait_for_function(f"() => !document.querySelector('{_row('spool:57')}')")
    no_errors(page)


def test_a_printed_row_goes_when_the_window_opens_again(isolated_page):
    page = _board(isolated_page, [dict(S57), dict(S58)])
    job = _fjob(labels=[dict(S57), dict(S58)], done=[_dc("spool:57", 1), _dc("spool:58", 1)], flight=_fl())
    _jobs(page, [job])
    _jobs(page, [dict(job, done_copies=[_dc("spool:57", 1, printed=1), _dc("spool:58", 1)], in_flight=_fl("spool:58"))])
    page.evaluate("() => { window.__serverQueue.splice(0, 1); loadQueue(); }")
    page.wait_for_function(f"() => !!document.querySelector('{_row('spool:57')}[data-queue-done]')")
    page.evaluate("() => document.getElementById('queueModal').dispatchEvent(new Event('show.bs.modal', { bubbles: true }))")
    page.wait_for_function(f"() => !document.querySelector('{_row('spool:57')}')")
    assert page.locator("#queue-list-items .fcc-queue-row").count() == 1
    no_errors(page)


def test_the_keyboard_on_a_row_that_printed_goes_to_the_same_button_on_the_next_row(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=2), dict(S58, copies=2)])
    job = _fjob(labels=[dict(S57, copies=2)], done=[_dc("spool:57", 2, printed=1)], flight=_fl(copy=2))
    _jobs(page, [job])
    page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').focus()
    _jobs(page, [dict(job, done_copies=[_dc("spool:57", 2, printed=2)], in_flight=None)])
    page.evaluate("() => { window.__serverQueue.splice(0, 1); loadQueue(); }")
    page.wait_for_function("() => window.labelQueue.length === 1")
    assert page.evaluate("""() => { const a = document.activeElement;
        return [a.dataset.queueCopies, a.closest('[data-queue-key]').getAttribute('data-queue-key')]; }""") == [
        "-1", "spool:58"]
    no_errors(page)


def test_the_keyboard_on_the_last_row_that_printed_goes_to_its_jobs_cancel(isolated_page):
    page = _board(isolated_page, [dict(S57, copies=2)])
    job = _fjob(labels=[dict(S57, copies=2), dict(S58)], done=[_dc("spool:57", 2, printed=1), _dc("spool:58", 1)],
                flight=_fl(copy=2))
    _jobs(page, [job])
    page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').focus()
    _jobs(page, [dict(job, done_copies=[_dc("spool:57", 2, printed=2), _dc("spool:58", 1)], in_flight=_fl("spool:58"))])
    page.evaluate("() => { window.__serverQueue.splice(0, 1); loadQueue(); }")
    page.wait_for_function("() => window.labelQueue.length === 0")
    assert page.evaluate("document.activeElement.dataset.ljAct") == "cancel"
    assert page.locator(_row("spool:57")).get_attribute("data-queue-done") == "1"
    no_errors(page)


def test_a_label_taken_off_here_leaves_at_once_and_no_other_row_takes_the_keyboard(isolated_page):
    """❌ is the person's own: its row never stays as ✓ printed, and the next row's ❌ doesn't
    take the keyboard (a second Enter would take that label off too)."""
    page = _board(isolated_page, [dict(S57, copies=2), dict(S58)])
    _jobs(page, [_fjob(labels=[dict(S57, copies=2)], done=[_dc("spool:57", 2, printed=1)], flight=_fl(copy=2))])
    page.locator(_row("spool:57") + " [data-queue-remove]").focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__serverQueue.length === 1 && window.labelQueue.length === 1")
    assert page.locator(_row("spool:57")).count() == 0
    assert page.evaluate("document.activeElement.dataset.queueRemove || null") is None
    assert reqs(page, "POST", "/api/state/queue/remove")[-1]["body"] == {"keys": ["spool:57"]}
    no_errors(page)


# --- The print window ---------------------------------------------------------------------

def test_the_print_window_leaves_out_a_label_a_job_is_printing_and_follows_the_queue(isolated_page):
    page = _board(isolated_page, [dict(S57), dict(S58), dict(SHELF)])
    job = _fjob(labels=[dict(S57)], done=[_dc("spool:57", 1)], flight=_fl())
    _jobs(page, [job])
    page.evaluate("() => window.openLabelPrint({})")
    page.wait_for_selector(LABEL)
    tick57 = page.locator(WINDOW + ' [data-lp-tick="spool:57"]')
    assert not tick57.is_checked() and tick57.get_attribute("aria-disabled") == "true"
    fig = page.locator(WINDOW + ' .fcc-lp-label[data-lp-key="spool:57"]')
    assert "🖨️ printing now: Print leaves it out" in fig.inner_text()
    tick57.click(force=True)            # aria-disabled, never disabled: a person's click reaches it
    assert not tick57.is_checked(), "a label a job is printing can't be ticked"
    assert page.locator(GO).inner_text() == "🖨️ Print 3 labels"          # #58, SHELF-1 and its slot
    panel = page.locator(WINDOW + " .fcc-lp-panel")
    scored = {o.get("text", "")[:12] for o in contrast_offenders(panel, min_ratio=100)}
    assert any(t.startswith("🖨️ printing") for t in scored), scored
    assert contrast_offenders(panel) == []
    # A − or + pressed while the window is up: its count follows the queue.
    page.evaluate("() => { window.__serverQueue[1].copies = 2; loadQueue(); }")
    page.wait_for_function("() => !!document.querySelector('#fcc-label-print .fcc-lp-label[data-lp-key=\"spool:58\"] .fcc-lp-copies')")
    assert page.locator(WINDOW + ' .fcc-lp-label[data-lp-key="spool:58"] .fcc-lp-copies').inner_text() == (
        "×2: prints 2 copies")
    assert page.locator(GO).inner_text() == "🖨️ Print 4 labels"
    # The job ended: the label can be ticked again, but isn't ticked by itself.
    _jobs(page, [dict(job, state="printed", done_at=1000, in_flight=None)])
    page.wait_for_function("() => !document.querySelector('#fcc-label-print [data-lp-held-note]')")
    assert not tick57.is_checked() and tick57.get_attribute("aria-disabled") is None
    page.locator(GO).click()
    page.wait_for_function("() => window.__req.some((r) => r.u === '/api/label_jobs' && r.method === 'POST')")
    sent = [r["body"] for r in reqs(page, "POST", "/api/label_jobs") if r["u"] == "/api/label_jobs"][-1]
    assert sent["keys"] == ["spool:58", "location:SHELF-1"]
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
