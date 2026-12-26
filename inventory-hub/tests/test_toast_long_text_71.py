"""A toast's words stay inside it, a run with no space in them too, and a long toast's are smaller
on a phone (Group 71.7).

RED on 03e6524b: Spoolman's raw error ("HTTPConnectionPool(host='...',") ran past the toast's
edge, and off the screen on a phone. Derek, 2026-12-26, of the two ways to mend it: "I think A is
good for desktop or large screens. B is best for mobile ... if it gets smaller on PC and the
screen's, further away, it's harder to read".

Hermetic: the real inv_core.js and global.css in `isolated_page`, so it runs under --offline.
"""
from __future__ import annotations

from pathlib import Path

import pytest

HUB = Path(__file__).resolve().parent.parent
RUN = "HTTPConnectionPool(host='spoolman.example.lan',port=7913):ReadTimeoutError"
LONG = f"❌ #57 was NOT assigned to HEAD-1: {RUN} (read timeout=15)"
SCREENS = {"desk": (1600, 1300), "laptop": (1024, 620), "tablet": (768, 1024), "phone": (390, 844), "small phone": (360, 640),
           "phone sideways": (844, 390)}
PHONES = ("phone", "small phone", "phone sideways")

BOX = """() => [...document.querySelectorAll('.toast-msg')].map((t) => {
    const r = t.getBoundingClientRect(), g = document.createRange();
    g.selectNodeContents(t);
    const w = g.getBoundingClientRect();
    return { left: r.left, right: r.right, height: r.height, wordsLeft: w.left, wordsRight: w.right,
             size: getComputedStyle(t).fontSize };
})"""


@pytest.fixture
def toasts(isolated_page):
    page = isolated_page
    page.set_content('<!doctype html><html><body><div id="toast-container"></div></body></html>')
    page.add_style_tag(content=(HUB / "static" / "css" / "global.css").read_text(encoding="utf-8")
                       # Bootstrap's own rule, whose stylesheet isn't here; and measured once it has popped in.
                       + "\n* { box-sizing: border-box; animation: none !important; }")
    page.add_script_tag(content="window.registerShortcut = () => {}; window.fetch = () => new Promise(() => {});")
    page.add_script_tag(content=(HUB / "static" / "js" / "modules" / "inv_core.js").read_text(encoding="utf-8"))
    return page


@pytest.mark.parametrize("screen", SCREENS)
def test_a_run_with_no_space_stays_inside_its_toast(toasts, screen):
    toasts.set_viewport_size(dict(zip(("width", "height"), SCREENS[screen])))
    toasts.evaluate("(m) => showToast(m, 'error')", LONG)
    [box] = toasts.evaluate(BOX)
    assert box["left"] <= box["wordsLeft"] and box["wordsRight"] <= box["right"], box
    assert 0 <= box["left"] and box["right"] <= SCREENS[screen][0], box


@pytest.mark.parametrize("screen", SCREENS)
def test_only_a_long_toast_on_a_phone_has_smaller_words(toasts, screen):
    toasts.set_viewport_size(dict(zip(("width", "height"), SCREENS[screen])))
    toasts.evaluate("(words) => words.forEach((m) => showToast(m, 'warning'))", ["x " * 45, "x " * 45 + "y", "Updated Spool #57"])
    assert [t["size"] for t in toasts.evaluate(BOX)] == ["32px", "20px" if screen in PHONES else "32px", "32px"]
    assert toasts.evaluate("[...document.querySelectorAll('.toast-msg')].every((t) => t.matches('.toast-warning'))")


@pytest.mark.parametrize("words", ["Updated Spool #57", "#57 → DRYBOX-1 slot 2",
                                   "❌ Slot 9 invalid for DRYBOX-1 (has 4 slots)"])
def test_words_that_fit_are_drawn_as_before(toasts, words):
    """A pin: the rule taken away again draws the same box."""
    toasts.evaluate("(m) => showToast(m, 'success')", words)
    [now] = toasts.evaluate(BOX)
    toasts.add_style_tag(content=".toast-msg { overflow-wrap: normal !important; }")
    assert toasts.evaluate(BOX) == [now] and now["size"] == "32px"
