"""The review of Group 70d (2026-12-24): keys and presses in the queue window and a place's.

Each test is one confirmed finding, driven with a real mouse and keyboard in the real page
(print_queue_page_harness / label_board; hermetic, so it runs under --offline). "The second
press" is a double click's or a double tap's, 150 to 250 ms after the first at the same spot.
"""
from __future__ import annotations

import pytest

from label_board import board, client, clock, put, queue, read, records, report, take, toasts  # noqa: F401
from print_queue_page_harness import (GO, JOBS, S57, S58, WINDOW, _job, close_queue, no_errors, open_queue, queue_page,
                                      reqs)

PHONE = (390, 844)
CLICKS = """(s) => { window.__clicks = [];
    document.querySelector(s).addEventListener('click', (e) => window.__clicks.push((e.target.closest('button') || e.target).textContent.trim()), true); }"""


def _middle(page, sel):
    b = page.locator(sel).bounding_box()
    return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2


def _twice(page, x, y, gap=180):
    """A double click at one spot, its second press `gap` ms after the first."""
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.up()
    page.wait_for_timeout(gap)
    page.mouse.down(click_count=2)
    page.mouse.up(click_count=2)


def _failed():
    return _job("j9", "failed", labels=[dict(S57)], words="The printer is off.", done_at=950)


# --- K1: opening the window ---------------------------------------------------------------------

@pytest.mark.parametrize("size", [PHONE, (1600, 1300)])
def test_a_double_press_on_the_queue_button_reaches_nothing_in_the_window(isolated_page, size):
    page = queue_page(isolated_page, queue=[S57, S58], jobs=[_failed()], size=size, open_=False,
                      html='<button id="open-q" onclick="openQueueModal()">🛒 Queue</button>')
    open_queue(page, 2)
    again = JOBS + " [data-lj-act='again']"
    x, y = _middle(page, again)
    close_queue(page)
    # 🛒 Queue lies where the failed job's Send the job again will be.
    page.evaluate("([x, y]) => { const b = document.getElementById('open-q'); "
                  "b.style.cssText = `position:fixed;left:${x - 40}px;top:${y - 12}px;width:80px;height:24px;z-index:1`; }", [x, y])
    page.evaluate(CLICKS, WINDOW)
    _twice(page, x, y)
    page.wait_for_selector(WINDOW + ".show")
    page.wait_for_timeout(100)
    assert page.evaluate("window.__clicks") == [], "the second press pressed the failed job's button"
    assert reqs(page, "POST", "/api/label_jobs/") == []
    # A press of its own, later, is a person's.
    page.wait_for_timeout(750)
    page.mouse.click(x, y)
    page.wait_for_function("() => window.__req.some((r) => r.method === 'POST' && r.u.endsWith('/again'))")
    no_errors(page)


# --- K8: Print ------------------------------------------------------------------------------------

@pytest.mark.parametrize("size", [PHONE, (1600, 1300)])
def test_a_double_press_on_print_is_one_press(board, size):
    page = board.page
    page.set_viewport_size({"width": size[0], "height": size[1]})
    put("spool:57")
    put("spool:58")
    read(page)
    open_queue(page, 2)
    page.wait_for_selector(GO + ":not([aria-disabled])")
    page.evaluate(CLICKS, WINDOW)
    x, y = _middle(page, GO)
    _twice(page, x, y)
    page.wait_for_selector(JOBS + " [data-lj-id]")
    page.wait_for_timeout(100)
    assert page.evaluate("window.__clicks") == ["🖨️ Print 2 labels"], "the second press reached the window"
    assert len(reqs(page, "POST", "/api/label_jobs")) == 1
    no_errors(page)


# --- what the tests below share ---------------------------------------------------------------------

PLACE = "#fcc-place-labels"
ACTIVE = """() => { const a = document.activeElement; if (!a || a === document.body) return 'the page';
    const row = a.closest('[data-queue-key]');
    if (a.matches('li[data-queue-key]')) return 'the row ' + a.dataset.queueKey;
    return (row ? row.dataset.queueKey + ' ' : '') + (a.id || a.textContent.trim()); }"""


def _keyboard(page):
    return page.evaluate(ACTIVE)


def _under(page, x, y):
    """The control under a point: its words, or its id."""
    return page.evaluate("""([x, y]) => { const e = document.elementFromPoint(x, y); const b = e && e.closest('button, input, select, label');
        return b ? (b.id || b.textContent.trim()) : (e ? e.id || e.className : ''); }""", [x, y])


def _real_guard(page):
    """The window waits its real 400 ms on what came under a press by itself."""
    page.evaluate("() => { delete window.fccSlidMs; }")


def _place(board, lid="SHELF-1", live=False, **size):
    page = board.page
    if size:
        page.set_viewport_size(size)
    if live:
        put(f"location:{lid}", mode="set")
        read(page)
    assert page.evaluate("(l) => window.openPlaceLabels({ id: l })", lid) is True
    page.wait_for_selector(PLACE + " [data-pl-main]")
    page.wait_for_function("() => !document.querySelector('#fcc-place-labels').textContent.includes('Reading')")
    page.wait_for_timeout(750)          # past the shield and the quiet keys of the press that opened it
    return page


def _total(page):
    return page.locator(PLACE + " .fcc-pl-total").inner_text()


# --- K2: a place's window -----------------------------------------------------------------------------

@pytest.mark.parametrize("live", [False, True])
@pytest.mark.parametrize("sel", ["[data-pl-only]", "[data-pl-every]", '[data-pl-leave="location:SHELF-1"]',
                                 '[data-pl-open="location:SHELF-1"]'])
def test_a_double_click_in_a_places_window_is_one_press(board, sel, live):
    """Only its own label, pressed twice, put every label back: Back to the defaults had come under
    the second press."""
    board.records.cfg["label_set_leave_out"] = ["Section"]      # SHELF-1 opens with its Sections folded
    page = _place(board, live=live)
    page.evaluate(CLICKS, PLACE)
    x, y = _middle(page, f"{PLACE} {sel}")
    _twice(page, x, y)
    page.wait_for_timeout(100)
    assert len(page.evaluate("window.__clicks")) == 1, "the second press reached the window"
    no_errors(page)


def test_minus_and_plus_take_a_double_click_as_two(board):
    page = _place(board)
    plus = f'{PLACE} [data-pl-step="1"][data-pl-key="location:SHELF-1"]'
    _twice(page, *_middle(page, plus))
    page.wait_for_function("(s) => document.querySelector(s).textContent.includes('its own label ×3')", arg=PLACE + " .fcc-pl-total")
    no_errors(page)


def test_a_double_enter_on_a_show_button_leaves_it_shown(board):
    page = _place(board)
    every = PLACE + " [data-pl-every]"
    page.locator(every).focus()
    for _ in range(2):
        page.keyboard.press("Enter")
        page.wait_for_timeout(120)
    assert page.locator(every).inner_text() == "Show only what prints"
    page.wait_for_timeout(700)                      # a press of its own
    page.keyboard.press("Enter")
    page.wait_for_function("(s) => document.querySelector(s).textContent.includes('Show every label')", arg=every)
    no_errors(page)


# --- K3: a row's words on a phone ------------------------------------------------------------------------

def test_a_double_tap_on_a_rows_words_reaches_nothing_the_second_time(isolated_page):
    page = queue_page(isolated_page, queue=[S57, S58], size=PHONE)
    page.evaluate(CLICKS, WINDOW)
    words = "#queue-list-items [data-pq-pick='spool:58']"
    _twice(page, *_middle(page, words))
    page.wait_for_timeout(100)
    assert len(page.evaluate("window.__clicks")) == 1
    assert page.locator(words).get_attribute("aria-pressed") == "true"
    # A tap of its own folds it again.
    page.wait_for_timeout(750)
    page.mouse.click(*_middle(page, words))
    page.wait_for_function("(s) => document.querySelector(s).getAttribute('aria-pressed') === 'false'", arg=words)
    no_errors(page)


# --- K4, K14: what came under a press by itself -------------------------------------------------------------

def test_on_a_phone_a_tap_lands_on_nothing_the_window_moved_under_it(board):
    """A print job ends: its line shrinks, and the whole window moves, its foot too. A tap on its way
    to Multi-spool… printed."""
    page = board.page
    page.set_viewport_size({"width": PHONE[0], "height": PHONE[1]})
    put("spool:57", 3)
    put("spool:80")
    make_and_take(board, "spool:57")
    read(page)
    open_queue(page, 2)
    page.wait_for_selector(GO + ":not([aria-disabled])")
    _real_guard(page)
    page.wait_for_timeout(750)
    was = page.locator(GO).bounding_box()
    report(board, board.job, True, pages=[0, 1, 2], printing=None, sent=[0, 1, 2])
    page.evaluate("() => window.readLabelJobs()")
    page.wait_for_function("() => !document.querySelector('#queue-label-jobs .fcc-lj-stopat')")
    # Print lies now where something else was a moment ago.
    x, y = _middle(page, GO)
    assert not was["y"] <= y <= was["y"] + was["height"], "the window didn't move: this test means nothing"
    page.mouse.click(x, y)
    page.wait_for_timeout(100)
    assert reqs(page, "POST", "/api/label_jobs") == [], "the tap printed"
    assert page.locator(WINDOW + ".show").count() == 1, "the tap closed the window"
    # What hasn't moved under it, and a press later, go on.
    page.wait_for_timeout(450)
    page.locator(GO).click()
    page.wait_for_function("() => window.__req.some((r) => r.method === 'POST' && r.u === '/api/label_jobs')")
    no_errors(page)


def make_and_take(board, *keys):
    from label_board import make, word
    make(board, *keys)
    board.job = take(board)["job"]
    word(board, board.job, [], 0, 3)


def test_a_press_on_what_didnt_move_goes_on(board):
    """A job made elsewhere lands on top at 1600x1300: the rows slide, the foot doesn't."""
    from label_board import make
    page = board.page
    put("spool:57")
    put("spool:58")
    read(page)
    open_queue(page, 2)
    page.wait_for_selector(GO + ":not([aria-disabled])")
    page.locator("#queue-list-items [data-pq-tick='spool:57']").click()
    _real_guard(page)
    x, y = _middle(page, GO)
    make(board, "spool:57")
    page.evaluate("() => window.readLabelJobs()")
    page.wait_for_selector(JOBS + " [data-lj-id]")
    page.mouse.click(x, y)
    page.wait_for_function("() => window.__req.some((r) => r.method === 'POST' && r.u === '/api/label_jobs')")
    assert [r["body"]["keys"] for r in reqs(page, "POST", "/api/label_jobs")] == [["spool:58"]]
    no_errors(page)


def test_a_quick_run_of_ticks_counts_each_one_though_the_line_wraps(isolated_page):
    """At Extra Large on a small screen the first untick made the tape line a line longer, the rows
    slid, and the next tick did nothing."""
    page = queue_page(isolated_page, queue=[S57, S58], size=PHONE)
    _real_guard(page)
    sub = WINDOW + " [data-pq-sub]"
    page.evaluate("(s) => { const e = document.querySelector(s); e.style.flex = '0 0 auto'; e.style.width = `${e.getBoundingClientRect().width + 1}px`; }", sub)
    page.wait_for_timeout(500)
    ticks = ["#queue-list-items [data-pq-tick='spool:%d']" % i for i in (57, 58)]
    was = _middle(page, ticks[1])
    page.mouse.click(*_middle(page, ticks[0]))
    now = _middle(page, ticks[1])
    assert now[1] - was[1] > 4, "the rows didn't slide: this test means nothing"
    page.wait_for_timeout(150)
    page.mouse.click(*now)
    assert [page.locator(t).is_checked() for t in ticks] == [False, False]
    no_errors(page)


# --- K5: Print has the keyboard ---------------------------------------------------------------------------------

def test_print_has_the_keyboard_once_the_window_is_up(isolated_page):
    page = queue_page(isolated_page, queue=[S57, S58])
    assert _keyboard(page) == "btn-queue-print"
    no_errors(page)


# --- K6: › on a phone ----------------------------------------------------------------------------------------------

def test_the_next_label_button_stays_under_the_finger(board):
    """Each › drew the row again with a picture that had no height yet, and the list was thrown
    back: a person had to scroll down again after every label."""
    page = board.page
    page.set_viewport_size({"width": PHONE[0], "height": 640})
    for i in (57, 58, 59, 60):
        put(f"spool:{i}")
    put("location:SHELF-1", mode="set")
    read(page)
    open_queue(page, 5)
    page.wait_for_selector(GO + ":not([aria-disabled])")
    page.locator("#queue-list-items [data-pq-pick='location:SHELF-1']").click()
    nxt = "#queue-list-items [data-pq-step='1']"
    page.wait_for_selector(nxt)
    page.wait_for_function("(s) => { const i = document.querySelector('#queue-list-items [data-pq-inline] img'); return i && i.naturalWidth > 0; }", arg=nxt)
    page.locator(nxt).scroll_into_view_if_needed()
    x, y = _middle(page, nxt)
    for n in (2, 3, 4):
        page.wait_for_timeout(750)
        page.mouse.click(x, y)
        page.wait_for_function("(w) => { const e = document.querySelector('#queue-list-items .fcc-pq-step-n'); return e && e.textContent === w; }",
                               arg=f"{n} of 4")
        assert abs(_middle(page, nxt)[1] - y) < 2, f"› moved from {y} to {_middle(page, nxt)[1]}"
    no_errors(page)


# --- K7, K9, K13: closing a question or a window ----------------------------------------------------------------------

def test_a_double_enter_on_done_doesnt_open_the_window_again(board):
    page = board.page
    put("location:SHELF-1", mode="set")
    read(page)
    open_queue(page, 1)
    choose = "#queue-list-items [data-pq-choose]"
    page.locator(choose).click()
    page.wait_for_selector(PLACE + " [data-pl-done]")
    page.wait_for_timeout(750)
    page.locator(PLACE + " [data-pl-done]").focus()
    page.keyboard.press("Enter")
    page.wait_for_selector(PLACE, state="detached")
    page.wait_for_timeout(120)
    page.keyboard.press("Enter")
    page.wait_for_timeout(150)
    assert page.locator(PLACE).count() == 0, "the second Enter opened the window again"
    assert _keyboard(page) == "location:SHELF-1 ✏️ Choose labels…"
    page.wait_for_timeout(700)
    page.keyboard.press("Enter")                    # a press of its own
    page.wait_for_selector(PLACE)
    no_errors(page)


@pytest.mark.parametrize("button, question", [("#queue-list-items [data-queue-remove]", "#fcc-queue-remove-confirm"),
                                              ("[data-pq-clear]", "#fcc-queue-clear-confirm")])
def test_a_questions_cancel_pressed_twice_asks_once(isolated_page, button, question):
    page = queue_page(isolated_page, queue=[S57, S58])
    no = question + " [data-dc='no']"
    # By the keyboard: the second Enter on the button it came from does nothing.
    page.locator(WINDOW + " " + button).first.click()
    page.wait_for_selector(no)
    page.wait_for_timeout(50)
    page.keyboard.press("Enter")
    page.wait_for_selector(question, state="detached")
    page.wait_for_timeout(120)
    page.keyboard.press("Enter")
    page.wait_for_timeout(100)
    assert page.locator(question).count() == 0, "the second Enter asked again"
    # By a pointer: the second press reaches nothing behind it.
    page.wait_for_timeout(700)
    page.locator(WINDOW + " " + button).first.click()
    page.wait_for_selector(no)
    page.evaluate(CLICKS, WINDOW)
    _twice(page, *_middle(page, no))
    page.wait_for_timeout(100)
    assert page.evaluate("window.__clicks") == [], "the second press reached the window behind"
    assert len(page.evaluate("window.labelQueue")) == 2
    no_errors(page)


def test_the_keyboard_after_a_yes_is_on_the_next_row_and_presses_nothing_there(isolated_page):
    page = queue_page(isolated_page, queue=[S57, S58])
    page.locator("#queue-list-items li[data-queue-key='spool:57'] [data-queue-remove]").focus()
    page.keyboard.press("Enter")
    yes = "#fcc-queue-remove-confirm [data-dc='yes']"
    page.wait_for_selector(yes)
    page.wait_for_timeout(50)
    page.locator(yes).focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.labelQueue.length === 1")
    page.wait_for_timeout(50)
    assert _keyboard(page) == "the row spool:58"
    page.keyboard.press("Enter")
    page.wait_for_timeout(100)
    assert len(page.evaluate("window.labelQueue")) == 1 and page.locator("#fcc-queue-remove-confirm").count() == 0
    # Clear's yes leaves it on the window, its list being gone.
    page.locator(WINDOW + " [data-pq-clear]").focus()
    page.wait_for_timeout(700)
    page.keyboard.press("Enter")
    yes = "#fcc-queue-clear-confirm [data-dc='yes']"
    page.wait_for_selector(yes)
    page.wait_for_timeout(50)
    page.locator(yes).focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.labelQueue.length === 0")
    page.wait_for_timeout(50)
    assert _keyboard(page) == "queueModal"
    no_errors(page)


def test_the_keyboard_after_a_jobs_button_stays_in_the_window(board):
    from label_board import make
    page = board.page
    put("spool:57")
    put("spool:58")
    make(board, "spool:57")
    read(page)
    open_queue(page, 2)
    cancel = JOBS + " [data-lj-act='cancel']"
    page.locator(cancel).focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__req.some((r) => r.method === 'POST' && r.u.endsWith('/cancel'))")
    page.wait_for_function("() => document.activeElement && document.activeElement !== document.body")
    assert _keyboard(page).startswith("queue-label-jobs"), _keyboard(page)
    no_errors(page)


# --- K10: the print jobs' buttons -------------------------------------------------------------------------------------------

def test_a_press_meant_for_one_jobs_cancel_doesnt_cancel_another(board):
    from label_board import jobs_drawn, make
    page = board.page
    put("spool:57")
    put("spool:58")
    make(board, "spool:57")
    read(page)
    open_queue(page, 2)
    _real_guard(page)
    page.wait_for_timeout(450)
    x, y = _middle(page, JOBS + " [data-lj-act='cancel']")
    make(board, "spool:58")                         # another device's, on top
    page.evaluate("() => window.readLabelJobs()")
    page.wait_for_function("() => document.querySelectorAll('#queue-label-jobs [data-lj-id]').length === 2")
    assert _under(page, x, y) == "Cancel"
    page.mouse.click(x, y)
    page.wait_for_timeout(100)
    assert [j[0] for j in jobs_drawn(page)] == ["waiting", "waiting"]
    assert not [r for r in reqs(page, "POST", "/api/label_jobs/") if r["u"].endswith("/cancel")]
    no_errors(page)


def test_an_enter_meant_for_stop_doesnt_answer_the_job(board):
    page = board.page
    put("spool:57", 3)
    make_and_take(board, "spool:57")
    read(page)
    open_queue(page, 1)
    stop = JOBS + " [data-lj-ask='follows']"
    page.locator(stop).focus()
    report(board, board.job, None, pages=[0], printing=1, sent=[0, 1])      # its helper lost the printer
    page.evaluate("() => window.readLabelJobs()")
    page.wait_for_selector(JOBS + " [data-lj-act='printed']")
    page.keyboard.press("Enter")
    page.wait_for_timeout(100)
    assert not reqs(page, "POST", "/api/label_jobs/"), "the Enter answered for the person"
    assert _keyboard(page).startswith("queue-label-jobs")
    no_errors(page)


# --- K11, K12: quick presses in a place's window ------------------------------------------------------------------------------------

def test_quick_presses_on_plus_count_each_one_while_fcc_answers(board):
    page = _place(board, live=True)
    page.evaluate("""() => { const f = window.fetch; window.fetch = (u, o) => f(u, o).then((r) =>
        new Promise((done) => { setTimeout(() => done(r), 120); })); }""")
    plus = f'{PLACE} [data-pl-step="1"][data-pl-key="location:SHELF-1"]'
    x, y = _middle(page, plus)
    page.mouse.move(x, y)
    for _ in range(5):
        page.mouse.down()
        page.wait_for_timeout(60)
        page.mouse.up()
        page.wait_for_timeout(35)
    page.wait_for_timeout(900)
    assert "its own label ×6" in _total(page), _total(page)
    assert state_counts()["location:SHELF-1"] == 6
    no_errors(page)


def state_counts():
    import label_sets
    import state
    view = label_sets.views([dict(i) for i in state.GLOBAL_QUEUE])["SHELF-1"]
    return {m["key"]: m["count"] for m in view["members"]}


@pytest.mark.parametrize("live", [False, True])
def test_the_first_plus_leaves_the_tile_under_the_finger(board, live):
    """Back to the defaults shows at the first − or +: on a phone it took a line more, and the next
    tap landed under the +."""
    for i in range(4, 16):
        board.records.rows.append({"LocationID": f"SHELF-1-S{i}", "Name": f"Row {i}", "Type": "Section", "parent_id": "SHELF-1"})
    page = _place(board, live=live, width=PHONE[0], height=PHONE[1])
    plus = f'{PLACE} [data-pl-step="1"][data-pl-key="location:SHELF-1"]'
    x, y = _middle(page, plus)
    page.mouse.click(x, y)
    page.wait_for_selector(PLACE + " [data-pl-defaults]")
    page.wait_for_timeout(150)
    assert abs(_middle(page, plus)[1] - y) < 2, "the + slid away from the finger"
    page.mouse.click(x, y)
    page.wait_for_function("(s) => document.querySelector(s).textContent.includes('its own label ×3')", arg=PLACE + " .fcc-pl-total")
    no_errors(page)
