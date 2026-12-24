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
