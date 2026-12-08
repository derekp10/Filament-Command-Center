"""Group 68.9 (3): the double-click sweep's helper on a plain page, hermetic.

`Board.double_click_over` (test_audit_double_click_58_e2e.py) stages a double
click whose first press brings something under the pointer for the second.
A page too slow to bring it in a double click's time can't stage one, and the
helper used to fail the case (the full run of 2026-12-08: "the second press
came too late to be one", the page taking 2.6 s). Now such a case skips,
saying what it waited for and how long that took; only a page that never
brings it fails. Runs under --offline: `isolated_page` has no network.
"""
from __future__ import annotations

import re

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
