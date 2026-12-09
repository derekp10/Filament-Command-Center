"""Group 68.9 (3): the double-click sweep's helper on a plain page, hermetic.

`Board.double_click_over` (test_audit_double_click_58_e2e.py) stages a double
click whose first press brings something under the pointer for the second.
A page too slow to bring it in a double click's time can't stage one, and the
helper used to fail the case (the full run of 2026-12-08: "the second press
came too late to be one", the page taking 2.6 s). Now such a case skips,
saying what it waited for and how long that took; only a page that never
brings it fails. Runs under --offline: `isolated_page` has no network.

Group 68's full run (also 2026-12-08): a second press that reached the page late
landed on the question its first press had opened, and the case failed on what a
person's next press does there. Both helpers, `double_click` too, now read how far
apart the page handled the two presses, on its own clock: 650 ms or more is no
double click to the page (it reads one only under 700 ms), and the case skips,
saying how far apart they came.
"""
from __future__ import annotations

import re
import time

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from test_audit_double_click_58_e2e import Board

# A button whose click brings a second one over it, after window.__bringAfter
# ms (never, when it is below 0). Each click is logged with its detail.
PAGE = """<!doctype html><html><body style="margin:0">
<button id="first" style="position:absolute;left:0;top:0;width:200px;height:100px">first</button>
<script>
  window.__clicks = [];
  window.__bringAfter = 0;
  document.getElementById('first').addEventListener('click', (e) => {
    window.__clicks.push('first:' + e.detail);
    if (window.__bringAfter < 0) return;
    setTimeout(() => {
      const b = document.createElement('button');
      b.id = 'brought';
      b.style.cssText = 'position:absolute;left:0;top:0;width:200px;height:100px';
      b.addEventListener('click', (ev) => window.__clicks.push('brought:' + ev.detail));
      document.body.appendChild(b);
    }, window.__bringAfter);
  });
</script></body></html>"""


def _board(page, bring_after_ms):
    page.set_content(PAGE)
    page.evaluate("(ms) => { window.__bringAfter = ms; }", bring_after_ms)
    return Board(page, None, (800, 600))


def test_its_second_press_lands_on_what_the_first_brought(isolated_page):
    board = _board(isolated_page, 50)
    board.double_click_over([100, 50], "#brought", "the second button")
    isolated_page.wait_for_function("() => window.__clicks.length === 2")
    assert isolated_page.evaluate("window.__clicks") == ["first:1", "brought:2"]


def test_a_page_too_slow_for_a_double_click_skips_the_case_saying_what_it_waited_for(isolated_page):
    """RED before 68.9: the helper gave up after 600 ms, and the case failed."""
    board = _board(isolated_page, 1500)
    with pytest.raises(pytest.skip.Exception) as caught:
        board.double_click_over([100, 50], "#brought", "the second button")
    words = str(caught.value)
    assert "to bring the second button under the pointer, longer than a double click" in words, words
    took = int(re.search(r"took (\d+) ms", words).group(1))
    assert 1400 <= took < 5000, words
    assert isolated_page.evaluate("window.__clicks") == ["first:1"]     # no second press was made


def test_a_page_that_never_brings_it_fails(isolated_page):
    board = _board(isolated_page, -1)
    with pytest.raises(PlaywrightTimeoutError):
        board.double_click_over([100, 50], "#brought", "the second button")


@pytest.mark.parametrize("how", ["double_click", "double_click_over"])
def test_a_second_press_the_page_saw_late_skips_the_case_saying_how_late(isolated_page, monkeypatch, how):
    """The run slows down between the two presses, and the page sees the second 900 ms
    after the first: a person's next press to it, so no double click was tested. RED on
    1db45021: the case went on, and failed on what that next press did (Group 68's full
    run: the keyboard on the page instead of on Back)."""
    board = _board(isolated_page, 50)
    mouse = type(isolated_page.mouse)
    down = mouse.down

    def late_second(self, *args, **kwargs):
        if kwargs.get("click_count") == 2:
            time.sleep(0.9)
        return down(self, *args, **kwargs)

    monkeypatch.setattr(mouse, "down", late_second)
    with pytest.raises(pytest.skip.Exception) as caught:
        if how == "double_click":
            board.double_click([100, 50])
        else:
            board.double_click_over([100, 50], "#brought", "the second button")
    words = str(caught.value)
    assert "longer than a double click: no real double click could be staged" in words, words
    apart = int(re.search(r"the page saw the second press (\d+) ms after the first", words).group(1))
    assert 850 <= apart < 5000, words


def test_a_double_click_the_page_saw_in_time_goes_on(isolated_page):
    """Both presses inside a double click's time by the page's clock: no skip, the second
    press is the double click's. RED on 1db45021: the page kept no list of its presses."""
    board = _board(isolated_page, -1)           # nothing comes: both presses land on the first button
    board.double_click([100, 50])
    isolated_page.wait_for_function("() => window.__clicks.length === 2")
    assert isolated_page.evaluate("window.__clicks") == ["first:1", "first:2"]
    seen = isolated_page.evaluate("window.__fccPresses")
    assert len(seen) == 2 and 0 < seen[1] - seen[0] < 650, seen
