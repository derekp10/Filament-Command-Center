"""The review of Group 70d (2026-12-24), the 🛒 Queue window: seven reviewers, two checkers, 65
findings. Each test here was red on 4cfb927d, or is the control of one that was.

The page is the real one over FCC's real routes, with a pretend label helper (label_board.py).
"""
from __future__ import annotations

import pytest

import config_loader
import label_render
import label_sources
import print_queue_store
import spoolman_api
from label_board import (board, client, clock, drawings, jobs_drawn, make, posted, preview_walk, put,  # noqa: F401
                         queue, queued, read, records, report, rows, take, toasts, word)
from print_queue_page_harness import (ALL, CLEAR, CLEAR_CONFIRM, EXPORT, GO, INLINE, JOBS, LOOK, NOTICE, PREVIEW,
                                      REMOVE_CONFIRM, SUB, _drawn_toasts, again, close_queue, no_errors, open_queue,
                                      pick, row, tick)

PLACE = "location:SHELF-1"
READY = GO + ":not([aria-disabled])"


def _up(board, *keys, ready=True):
    """The window up on these queued labels, drawn."""
    for k in keys:
        put(k, **({"mode": "set"} if k.startswith("location:") else {}))
    read(board.page)
    open_queue(board.page, len(queued()))
    if ready:
        board.page.wait_for_selector(READY)
    return board.page


def _print(page, held):
    page.locator(GO).click()
    page.wait_for_selector(row(held) + "[data-pq-held]")


def _files(tmp_path):
    """{file name: its rows, less the heading} of what Export wrote."""
    return {p.name: p.read_text(encoding="utf-8").strip().splitlines()[1:] for p in tmp_path.glob("labels*.csv")}


def _exported(page):
    page.wait_for_function("() => window.__req.some((r) => r.u === '/api/print_batch_csv')")
    page.wait_for_function("(s) => !document.querySelector(s).hasAttribute('aria-busy')", arg=EXPORT)


# --- 📄 Export takes the ticked rows (Q1) -----------------------------------------------------------

def test_export_leaves_an_unticked_label_in_the_print_queue(board, tmp_path):
    page = _up(board, "spool:57", "spool:58", "spool:59")
    page.locator(tick("spool:58")).click()
    page.locator(tick("spool:59")).click()
    page.locator(EXPORT).click()
    _exported(page)
    assert [b["ids"] for b in posted(page, "/api/print_batch_csv")] == [[57]]
    assert queued() == {"spool:58": 1, "spool:59": 1}
    assert [len(r) for r in _files(tmp_path).values()] == [1]
    page.wait_for_function("(s) => !document.querySelector(s)", arg=row("spool:57"))
    assert page.evaluate("window.fccPrintQueue.isOpen()"), "the window closed over the labels left in it"
    assert [r[:3] for r in rows(page)] == [["spool:58", "", False], ["spool:59", "", False]]


def test_export_leaves_an_unticked_place_in_the_print_queue_with_no_label_printer(board, tmp_path):
    """With no label printer set up, Export is the only way to print: the ticks can only be about it."""
    assert board.client.delete(f"/api/label_printers/{board.printer['id']}").status_code == 200
    page = _up(board, PLACE, "spool:57", ready=False)
    page.wait_for_function("(s) => /5 labels/.test(document.querySelector(s).textContent)", arg=SUB)
    page.locator(tick(PLACE)).click()
    page.locator(EXPORT).click()
    _exported(page)
    assert queued() == {"spool:57": 1} or queued() == {PLACE: 1}
    assert queued() == {PLACE: 1}
    assert list(_files(tmp_path)) == ["labels_spool.csv"]


def test_export_with_nothing_ticked_writes_nothing_and_says_so(board, tmp_path):
    page = _up(board, "spool:57", "spool:58")
    page.locator(ALL).click()
    page.locator(EXPORT).click()
    page.wait_for_selector("#toast-container .toast-msg")
    assert [t for t, _c in _drawn_toasts(page)] == ["Nothing is ticked, so nothing was exported: tick the labels to export."]
    assert posted(page, "/api/print_batch_csv") == [] and _files(tmp_path) == {} and len(queued()) == 2


def test_export_with_every_label_in_a_print_job_says_to_cancel_it_first(board, tmp_path):
    for k in ("spool:57", "spool:58"):
        put(k)
    make(board, "spool:57", "spool:58")             # its printer is off: the job waits
    read(board.page)
    page = board.page
    open_queue(page, 2)
    page.wait_for_selector(row("spool:57") + "[data-pq-held]")
    page.locator(EXPORT).click()
    page.wait_for_selector("#toast-container .toast-msg")
    assert [t for t, _c in _drawn_toasts(page)] == [
        "Every label here is in a print job, so there is nothing to export. Cancel the job at the top first, then tick its labels."]
    assert _files(tmp_path) == {} and len(queued()) == 2


def test_the_export_buttons_words_say_what_it_takes(board):
    page = _up(board, "spool:57")
    assert "the ticked labels" in page.locator(EXPORT).get_attribute("title")


# --- ✓ printed rows go by FCC's clock, not the job's id (Q2) -----------------------------------------

def _failed_job(board, key):
    make(board, key)
    job = take(board, commands=False)["job"]
    return report(board, job, False, words="The printer is out of tape")


def test_a_failed_job_sent_again_from_the_window_keeps_the_row_it_printed(board):
    put("spool:57")
    put("spool:58")
    assert _failed_job(board, "spool:57")["state"] == "failed"
    board.clock["t"] += 60
    page = board.page
    read(page)
    open_queue(page, 2)
    page.wait_for_selector(JOBS + ' [data-lj-act="again"]')
    page.locator(JOBS + ' [data-lj-act="again"]').click()
    page.wait_for_selector(row("spool:57") + "[data-pq-held]")
    job = take(board, commands=False)["job"]
    assert report(board, job, True)["state"] == "printed" and queued() == {"spool:58": 1}
    read(page)
    page.wait_for_selector(row("spool:57") + "[data-queue-done]")
    assert [r[:2] for r in rows(page)] == [["spool:57", "✓ printed"], ["spool:58", ""]]
    assert page.locator(again("spool:57")).is_visible()


def test_sending_a_failed_job_again_brings_back_no_label_printed_weeks_ago(board):
    """FCC lists its 20 newest finished jobs: with one of them sent again, an older one takes its place."""
    for n in range(21):
        put(f"spool:{101 + n}")
        make(board, f"spool:{101 + n}")
        assert report(board, take(board, commands=False)["job"], True)["state"] == "printed"
        board.clock["t"] += 86400
    put("spool:57")
    _failed_job(board, "spool:57")
    board.clock["t"] += 600
    page = board.page
    read(page)
    open_queue(page, 1)
    page.wait_for_selector(JOBS + ' [data-lj-act="again"]')
    page.locator(JOBS + ' [data-lj-act="again"]').click()
    page.wait_for_selector(row("spool:57") + "[data-pq-held]")
    read(page)
    assert [r[0] for r in rows(page)] == ["spool:57"], rows(page)


# --- a label FCC couldn't draw (Q3) -------------------------------------------------------------------

def _spoolman(monkeypatch, up):
    good = spoolman_api.read_spool_list
    if up:
        monkeypatch.undo()
    else:
        monkeypatch.setattr(spoolman_api, "read_spool_list", lambda allow_archived=False: (None, "Read timed out"))
    return good


def test_a_ticked_label_that_couldnt_be_drawn_is_named_when_print_leaves_it_out(board, monkeypatch):
    page = _up(board, "spool:57", "spool:58")
    page.evaluate("() => { window.fccLabelDrawAgainMs = 60000; }")
    monkeypatch.setattr(spoolman_api, "read_spool_list", lambda allow_archived=False: (None, "Read timed out"))
    put("spool:59")
    read(page)
    page.wait_for_function("(s) => !document.querySelector(s).hidden", arg=NOTICE)
    assert page.locator(NOTICE).inner_text().endswith("This window tries again by itself.")
    assert page.locator(SUB).inner_text() == "2 labels, about 10 cm of tape. #59 isn't drawn yet."
    page.locator(GO).click()
    page.wait_for_function("() => window.__toasts.length > 0")
    left = "#59 wasn't sent: FCC hasn't drawn it yet. It stays in the print queue."
    assert posted(page)[-1]["keys"] == ["spool:57", "spool:58"]
    assert toasts(page) == [(f"2 labels sent to the Computer room printer. {left}", "warning")]
    assert page.locator(NOTICE).inner_text() == left
    assert page.locator(tick("spool:59")).is_checked()


def test_labels_a_blip_left_undrawn_are_drawn_by_themselves_once_spoolman_answers(board, monkeypatch):
    page = board.page
    page.evaluate("() => { window.fccLabelDrawAgainMs = 250; }")
    good = spoolman_api.read_spool_list
    monkeypatch.setattr(spoolman_api, "read_spool_list", lambda allow_archived=False: (None, "Read timed out"))
    put("spool:57")
    read(page)
    open_queue(page, 1)
    page.wait_for_function("(s) => !document.querySelector(s).hidden", arg=NOTICE)
    page.wait_for_timeout(700)
    tries = drawings(page)
    assert 2 <= tries <= 5, tries                       # asked again, one at a time, and not in a loop
    monkeypatch.setattr(spoolman_api, "read_spool_list", good)
    page.wait_for_selector(READY)
    assert page.locator(GO).inner_text() == "🖨️ Print 1 label" and not page.locator(NOTICE).is_visible()
    page.wait_for_function("(s) => document.activeElement === document.querySelector(s)", arg=GO)
    asked = drawings(page)
    page.wait_for_timeout(700)
    assert drawings(page) == asked, "a label that is drawn is asked for again"


def test_asking_again_never_turns_print_off_for_the_labels_that_are_drawn(board, monkeypatch):
    page = _up(board, "spool:57")
    page.evaluate("() => { window.fccLabelDrawAgainMs = 60000; }")
    monkeypatch.setattr(spoolman_api, "read_spool_list", lambda allow_archived=False: (None, "Read timed out"))
    put("spool:59")
    read(page)
    page.wait_for_function("(s) => !document.querySelector(s).hidden", arg=NOTICE)
    # The next try is on its way, and FCC takes its time: #57 can be printed all the while.
    page.evaluate("""() => { const f = window.fetch; window.__held = 0;
        window.fetch = (u, o) => { if (!String(u).startsWith('/api/labels/preview?')) return f(u, o);
            window.__held += 1; return new Promise(() => {}); };
        window.fccLabelDrawAgainMs = 0; window.updateQueueUI(); }""")
    put("spool:60")
    read(page)                                          # a label of its own, drawn: Print waits for that one
    page.wait_for_function("() => window.__held === 1")
    page.locator(tick("spool:60")).click()
    page.wait_for_selector(READY)
    assert page.locator(GO).inner_text() == "🖨️ Print 1 label"


def test_an_fcc_that_cant_draw_labels_at_all_is_not_asked_again_and_again(board, monkeypatch):
    page = board.page
    page.evaluate("() => { window.fccLabelDrawAgainMs = 50; }")

    def _no(*_a, **_k):
        raise label_render.Unavailable("FCC can't draw labels here: Pillow isn't installed.")
    monkeypatch.setattr(label_sources, "draw", _no)
    put("spool:57")
    read(page)
    open_queue(page, 1)
    page.wait_for_function("(s) => !document.querySelector(s).hidden", arg=NOTICE)
    page.wait_for_timeout(700)
    assert drawings(page) == 1
    assert page.locator(NOTICE).inner_text() == "FCC can't draw labels here: Pillow isn't installed."


# --- a print stopped part-way (Q4) --------------------------------------------------------------------

def _stop(page, words):
    page.wait_for_selector(JOBS + ' [data-lj-act="cancel"]')
    page.locator(JOBS + ' [data-lj-act="cancel"]').click()
    page.wait_for_selector("#fcc-label-stop-question")
    page.locator("#fcc-label-stop-question button", has_text=words).click()
    page.wait_for_selector("#fcc-label-stop-question", state="detached")


def _stopped_after(board, keys, held, out, **more):
    """Print pressed on `keys`, stopped with "take them off" while the first label prints, and the
    printer finishing the `out` pictures it had."""
    page = _up(board, *keys) if keys else board.page
    if more.get("before"):
        more["before"](page)
    _print(page, held)
    got = take(board)
    job, of = got["job"], len(got["labels"])
    word(board, job, [], 0, of)
    read(page)
    _stop(page, "take them off")
    word(board, job, [], 0, of)
    ended = report(board, job, False, pages=out, printing=None, stopped=True, close=True, sent=out)
    read(page)
    page.wait_for_selector(row(held) + "[data-queue-done]")
    return page, ended


def test_a_place_stopped_part_way_never_shows_the_labels_that_never_came_out_as_printed(board):
    page, ended = _stopped_after(board, [PLACE], PLACE, [0, 1])
    assert [d["printed"] for d in ended["done_copies"]] == [1, 1, 0, 0] and queued() == {}
    assert rows(page) == [[PLACE, "✓ 2 of 4 printed", None, True]]
    assert preview_walk(page) == [["SHELF-1", "×1", "As it printed.", False], ["SHELF-1-S1", "×1", "As it printed.", False],
                                  ["SHELF-1-S2", "×0", "Didn't print.", True], ["SHELF-1-S3", "×0", "Didn't print.", True]]


def test_on_a_phone_the_line_under_a_label_that_never_came_out_says_so(board):
    board.page.set_viewport_size({"width": 390, "height": 844})
    page, _ended = _stopped_after(board, [PLACE], PLACE, [0, 1])
    page.locator(pick(PLACE)).click()
    line = page.locator(INLINE + " .fcc-pq-cap-one")
    assert line.inner_text() == "As it printed: 60 mm, ×1"
    for _ in range(2):
        page.locator(INLINE + ' [data-pq-step="1"]').click()
    assert line.inner_text() == "Didn't print."


def test_print_again_on_a_place_stopped_part_way_brings_back_the_labels_that_didnt_print_too(board):
    page, _ended = _stopped_after(board, [PLACE], PLACE, [0, 1])
    btn = page.locator(again(PLACE))
    assert btn.get_attribute("title") == "Put SHELF-1's labels back in the print queue, the ones that didn't print too"
    btn.click()
    page.wait_for_selector(tick(PLACE))
    assert queued() == {PLACE: 1}
    assert toasts(page)[-1] == ("SHELF-1's 4 labels are back in the print queue, the 2 that didn't print too.", "success")
    page.wait_for_selector(READY)
    assert page.locator(GO).inner_text() == "🖨️ Print 4 labels"


def test_a_label_stopped_after_its_first_copy_says_how_many_printed(board):
    put("spool:57", 3)
    read(board.page)
    open_queue(board.page, 1)
    board.page.wait_for_selector(READY)
    page, ended = _stopped_after(board, [], "spool:57", [0])
    assert [(d["copies"], d["printed"], d["taken_off"]) for d in ended["done_copies"]] == [(3, 1, 2)]
    assert rows(page) == [["spool:57", "✓ 1 of 3 printed", None, True]]
    assert preview_walk(page) == [["#57", "×1", "As it printed.", False]]


def test_a_place_that_printed_whole_reads_printed(board):
    page = _up(board, PLACE)
    _print(page, PLACE)
    got = take(board)
    job, of = got["job"], len(got["labels"])
    word(board, job, [], 0, of)
    assert report(board, job, True, pages=[0, 1, 2, 3], printing=None, sent=[0, 1, 2, 3])["state"] == "printed"
    read(page)
    page.wait_for_selector(row(PLACE) + "[data-queue-done]")
    assert rows(page) == [[PLACE, "✓ printed", None, True]]
    assert {w[2] for w in preview_walk(page)} == {"As it printed."}


def test_a_label_a_stop_took_off_before_it_came_out_never_reads_printed(board):
    """#57 is being printed when the tape runs out just after Stop: take them off. Nothing came out,
    and #58, which the printer was handed next, was taken off the print queue."""
    page = _up(board, "spool:57", "spool:58", "spool:59")
    _print(page, "spool:57")
    got = take(board)
    job, of = got["job"], len(got["labels"])
    word(board, job, [], 0, of)
    read(page)
    _stop(page, "take them off")
    report(board, job, False, words="The printer is out of tape.", pages=[], printing=0, stopped=True, close=False, sent=[0])
    page.evaluate("() => { loadQueue(); }")             # the page's poll of the queue comes first, then of the jobs
    page.wait_for_function("(n) => window.labelQueue.length === n", arg=len(queued()))
    page.evaluate("() => window.readLabelJobs()")
    page.wait_for_function("(n) => document.querySelectorAll('#queue-list-items [data-queue-key]').length === n", arg=len(queued()))
    assert not any("printed" in r[1] for r in rows(page)), rows(page)


# --- what ❌ and 🗑️ Clear say of a print job (Q5, Q9) -------------------------------------------------

def _job_state(board, state):
    """#57 and #58 in a print job in this state; the page has read it."""
    make(board, "spool:57", "spool:58")
    if state == "waiting":
        return
    if state == "windows":
        take(board, commands=False)
        return
    if state == "an older helper":
        take(board, commands=True, helper=None)
        return
    got = take(board)
    word(board, got["job"], [], 0, len(got["labels"]))
    if state == "unsure":
        board.clock["t"] += 3600
        read(board.page)


CLEARS = {
    "waiting": ["All 3 labels leave the print queue, and none of them prints."],
    "windows": ["All 3 labels leave the print queue.",
                "2 labels print anyway: Windows has them already. Cancel that print job, at the top of the print queue, to stop them.",
                "The others don't print."],
    "an older helper": ["All 3 labels leave the print queue.",
                        "2 labels print anyway: their printer's helper can't leave labels out of a print job.", "The others don't print."],
    "one at a time": ["All 3 labels leave the print queue.", "2 labels print anyway: the printer has them already.",
                      "The others don't print."],
    "unsure": ["All 3 labels leave the print queue.",
               "2 labels may have printed already: answer that print job at the top of the print queue.", "The others don't print."],
}
REMOVES = {
    "waiting": "Its label won't print.",
    "windows": "A print job is printing it through Windows, which has its labels already, so they print anyway: "
               "Cancel that job, at the top of the print queue, to stop it.",
    "an older helper": "A print job is printing it now, and its printer's helper can't leave labels out of a print job, "
                       "so it prints anyway.",
    "one at a time": "A print job is printing it now: the label its printer has already still print, and the rest won't.",
    "unsure": "Its print job may have printed it already: answer that job at the top of the print queue.",
}


@pytest.mark.parametrize("state", list(CLEARS))
def test_clear_and_remove_say_what_a_print_job_prints_all_the_same(board, state):
    for k in ("spool:57", "spool:58", "spool:59"):
        put(k)
    _job_state(board, state)
    page = board.page
    read(page)
    open_queue(page, 3)
    page.wait_for_selector(row("spool:57") + "[data-pq-held]")
    page.locator(CLEAR).click()
    page.wait_for_selector(CLEAR_CONFIRM + " [data-dc='yes']")
    text = page.locator(CLEAR_CONFIRM).inner_text()
    assert [s for s in CLEARS[state] if s not in text] == [], text
    page.locator(CLEAR_CONFIRM + " [data-dc='no']").click()
    page.wait_for_selector(CLEAR_CONFIRM, state="detached")
    page.wait_for_timeout(750)
    page.locator(row("spool:57") + " [data-queue-remove]").click()
    page.wait_for_selector(REMOVE_CONFIRM + " [data-dc='yes']")
    assert REMOVES[state] in page.locator(REMOVE_CONFIRM).inner_text()


def test_clears_question_on_one_place_counts_its_labels(board):
    page = _up(board, PLACE)
    page.locator(CLEAR).click()
    page.wait_for_selector(CLEAR_CONFIRM + " [data-dc='yes']")
    text = page.locator(CLEAR_CONFIRM).inner_text()
    assert "SHELF-1's 4 labels leave the print queue, and none of them prints." in text
    assert "🖨️ Print labels… in SHELF-1's window adds them again." in text


def test_clear_takes_only_the_labels_its_question_counted(board):
    page = _up(board, "spool:57", "spool:58")
    page.locator(CLEAR).click()
    page.wait_for_selector(CLEAR_CONFIRM + " [data-dc='yes']")
    put("spool:59")                                     # queued on the other computer while the question is up
    page.locator(CLEAR_CONFIRM + " [data-dc='yes']").click()
    page.wait_for_function("() => window.labelQueue.length === 1")
    assert queued() == {"spool:59": 1}
    assert page.locator(row("spool:59")).count() == 1


# --- the ticks as the window opens, and a label queued again (Q6, Q11) ---------------------------------

def test_a_window_opened_after_its_job_failed_opens_with_every_row_ticked(board):
    page = _up(board, "spool:57", "spool:58")
    _print(page, "spool:58")
    close_queue(page)
    job = take(board)["job"]
    assert report(board, job, False, words="No tape in the printer", pages=[], printing=None, sent=[])["state"] == "failed"
    open_queue(page, 2)
    page.wait_for_selector(JOBS + ' [data-lj-state="failed"]')
    page.wait_for_selector(READY)
    assert [r[2] for r in rows(page)] == [True, True]


def test_a_label_its_job_let_go_while_the_window_is_up_stays_unticked(board):
    """The rule itself: Print never grows by itself."""
    page = _up(board, "spool:57", "spool:58")
    _print(page, "spool:58")
    job = take(board)["job"]
    report(board, job, False, words="No tape in the printer", pages=[], printing=None, sent=[])
    read(page)
    page.wait_for_selector(row("spool:58") + ":not([data-pq-held])")
    assert [r[2] for r in rows(page)] == [False, False]


def test_a_label_queued_again_while_the_window_is_up_is_ticked(board):
    page = _up(board, "spool:57", "spool:58")
    page.locator(tick("spool:57")).click()
    page.locator(row("spool:57") + " [data-queue-remove]").click()
    page.locator(REMOVE_CONFIRM + " [data-dc='yes']").click()
    page.wait_for_function("() => window.labelQueue.length === 1")
    page.evaluate("() => window.addManyToQueue([{ id: 57, type: 'spool', display: '#57' }])")
    page.wait_for_selector(tick("spool:57"))
    assert [r[2] for r in rows(page)] == [True, True]


def test_a_label_taken_off_while_a_job_held_it_and_queued_again_is_ticked(board):
    page = _up(board, "spool:57", "spool:58")
    page.locator(tick("spool:58")).click()
    _print(page, "spool:57")
    page.locator(row("spool:57") + " [data-queue-remove]").click()
    page.locator(REMOVE_CONFIRM + " [data-dc='yes']").click()
    page.wait_for_function("() => window.labelQueue.length === 1")
    assert take(board)["job"] is None                   # nothing of it is queued any more
    read(page)
    page.evaluate("() => window.addManyToQueue([{ id: 57, type: 'spool', display: '#57' }])")
    page.wait_for_selector(tick("spool:57"))
    assert {r[0]: r[2] for r in rows(page)} == {"spool:58": False, "spool:57": True}


# --- more than 200 rows (Q7), one look (Q8) ------------------------------------------------------------

def test_past_200_rows_print_takes_the_first_200_ticked_and_the_rest_the_next_time(board):
    page = board.page
    for i in range(1, 206):
        put(f"spool:{i}")
    read(page)
    open_queue(page, 205)
    page.wait_for_selector(READY)
    assert page.locator(GO).inner_text() == "🖨️ Print 200 labels"
    assert page.locator(SUB).inner_text().endswith(
        "FCC prints 200 rows at a time: 5 more ticked rows wait for the next print.")
    marks = {r[0]: r[1] for r in rows(page)}
    assert [k for k, m in marks.items() if m == "⏳ waits for the next print"] == [f"spool:{i}" for i in range(201, 206)]
    # A row past them is drawn by itself when it is picked.
    page.evaluate("() => window.fccPrintQueue.pick('spool:205')")
    page.wait_for_selector(PREVIEW + " img[alt='The label for #205']")
    # Unticking an early row brings a later one in.
    page.locator(tick("spool:3")).click()
    page.wait_for_function("(s) => document.querySelector(s).textContent === '🖨️ Print 200 labels'", arg=GO)
    page.wait_for_selector(READY)
    page.locator(GO).click()
    page.wait_for_function("() => window.__req.filter((r) => r.u === '/api/label_jobs' && r.method === 'POST').length === 1")
    page.wait_for_selector(row("spool:1") + "[data-pq-held]")
    first = posted(page)[0]["keys"]
    assert len(first) == 200 and "spool:3" not in first and first[-1] == "spool:201"
    page.wait_for_function("(s) => document.querySelector(s).textContent === '🖨️ Print 4 labels'", arg=GO)
    page.wait_for_selector(READY)
    page.wait_for_timeout(750)                          # past the first press's shield: a press of its own
    page.locator(GO).click()
    page.wait_for_function("() => window.__req.filter((r) => r.u === '/api/label_jobs' && r.method === 'POST').length === 2")
    assert posted(page)[1]["keys"] == [f"spool:{i}" for i in range(202, 206)]


def test_all_and_export_reach_every_row_past_200(board, tmp_path):
    page = board.page
    for i in range(1, 204):
        put(f"spool:{i}")
    read(page)
    open_queue(page, 203)
    page.locator(ALL).click()
    assert not any(r[2] for r in rows(page))
    page.locator(ALL).click()
    page.locator(tick("spool:2")).click()
    page.locator(EXPORT).click()
    _exported(page)
    assert queued() == {"spool:2": 1}
    assert [len(r) for r in _files(tmp_path).values()] == [202]


def test_print_sends_the_look_each_label_was_drawn_in(board):
    """⚙️ Settings' Label layout changes on another computer while the window is up, then a label is queued."""
    page = _up(board, "spool:57")
    board.records.cfg["label_look"] = "P-touch style"
    put("spool:58")
    read(page)
    page.wait_for_function("(s) => document.querySelector(s).textContent === '🖨️ Print 2 labels'", arg=GO)
    page.wait_for_selector(READY)
    assert page.locator(LOOK).input_value() == "r"
    page.locator(GO).click()
    page.wait_for_function("() => window.__req.some((r) => r.u === '/api/label_jobs' && r.method === 'POST')")
    assert posted(page)[-1]["look"] == "r"
    asked = [r["u"] for r in page.evaluate("window.__req") if r["u"].startswith("/api/labels/preview?")]
    assert "look=" not in asked[0] and all("&look=r" in u for u in asked[1:]) and len(asked) > 1
    close_queue(page)
    open_queue(page, 2)                                 # the next opening takes FCC's setting
    page.wait_for_function("(s) => document.querySelector(s).value === 'copy'", arg=LOOK)


# --- words (Q12, Q13, Q15, W2) --------------------------------------------------------------------------

@pytest.mark.parametrize("state", ["waiting", "one at a time", "unsure"])
def test_a_held_rows_tick_says_it_is_in_a_print_job(board, state):
    for k in ("spool:57", "spool:58"):
        put(k)
    _job_state(board, state)
    page = board.page
    read(page)
    open_queue(page, 2)
    page.wait_for_selector(row("spool:57") + "[data-pq-held]")
    box = page.locator(tick("spool:57"))
    assert box.get_attribute("title") == "In a print job: Print leaves it out."
    assert box.get_attribute("aria-label") == "#57: in a print job, so Print leaves it out"
    assert page.locator(GO).get_attribute("title") == "Every label here is in a print job now."


def test_the_remove_button_of_a_place_says_labels(board):
    page = _up(board, PLACE, "spool:57")
    for key, words in ((PLACE, "Take SHELF-1's labels off the print queue"), ("spool:57", "Take #57's label off the print queue")):
        btn = page.locator(row(key) + " [data-queue-remove]")
        assert (btn.get_attribute("title"), btn.get_attribute("aria-label")) == (words, words)


def test_a_places_row_says_when_fcc_couldnt_read_the_locations_file(board, monkeypatch):
    import label_sets
    page = _up(board, PLACE)
    line = row(PLACE) + " .fcc-pq-sum"
    assert page.locator(line).inner_text() == "4 labels: its own label and 3 Sections"
    monkeypatch.setattr(label_sets, "read", lambda: (_ for _ in ()).throw(label_sets.Unread(label_sets.UNREAD_WORDS)))
    page.evaluate("() => window.readLabelSets()")
    page.wait_for_selector(row(PLACE) + " .fcc-pq-warn")
    assert page.locator(line).inner_text() == "4 labels: its own label and 3 Sections"
    assert page.locator(row(PLACE) + " .fcc-pq-warn").inner_text() == "⚠️ " + label_sets.UNREAD_WORDS


def test_a_lost_changes_log_line_escapes_the_place(board):
    page = board.page
    page.evaluate("""() => { const f = window.fetch;
        window.fetch = (u, o) => (String(u).startsWith('/api/state/queue/copies') ? Promise.reject(new TypeError('gone')) : f(u, o)); }""")
    page.evaluate("() => window.queueSend('/api/state/queue/copies', {}, \"FCC didn't answer about <b>BOX</b>.\")")
    page.wait_for_function("() => window.__req.some((r) => r.u === '/api/log_event')")
    line = posted(page, "/api/log_event")[-1]["msg"]
    assert "<b>" not in line and "&lt;b&gt;BOX&lt;/b&gt;" in line
    assert toasts(page) == []                           # inv_core.js draws the toast itself, as text
    no_errors(page)
