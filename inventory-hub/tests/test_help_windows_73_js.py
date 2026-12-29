"""Every window Group 73 gave help draws its ? and opens its own words, and so does the ? key: the
whole dashboard offline, the page FCC serves with its own scripts (whole_page_harness.py), what it
reads made up (help_windows_73.py). With the real Bootstrap and SweetAlert2, on dev's page:
test_in_app_help_73_e2e.py. The words' form: test_help_texts_55.py.
"""
from __future__ import annotations

import pytest

from help_windows_73 import ANSWERS, IDS, POSTED, WINDOWS, open_window
from whole_page_harness import whole_page

LIST = "#fcc-shortcuts-overlay"
SHOWN = "(b) => b.getClientRects().length > 0"
# The windows Group 73's task file names, by the key of their help.
KEYS = {"location-editor", "parent-picker", "location-qr", "loose-list", "old-label", "force-location", "audit-panel",
        "audit-done", "audit-report", "audit-find", "bulk-move", "edit-filament", "vendor-editor", "merge-filament",
        "delete-question", "prusament-match", "wizard-weigh", "settings", "print-review", "low-stock", "search", "multi-spool"}


@pytest.fixture
def pg(isolated_page):
    page = whole_page(isolated_page, {**ANSWERS, **POSTED}, config={"fcc.bulkMove.enabled": True})
    page.set_default_timeout(8_000)
    return page


def _up(page):
    return page.evaluate("(s) => document.querySelector(s).style.display === 'block'", LIST)


def test_the_list_holds_every_window():
    assert {w[1] for w in WINDOWS} == KEYS


@pytest.mark.parametrize("window", WINDOWS, ids=IDS)
def test_a_window_draws_its_question_mark_and_opens_its_own_help(pg, window):
    _name, key, _opener, sel, _then, first = window
    win = open_window(pg, window)
    marks = [b for b in win.locator("[data-fcc-help]").element_handles() if b.evaluate(SHOWN)]
    assert [b.get_attribute("data-fcc-help") for b in marks] == [key], [b.evaluate("(b) => b.outerHTML") for b in marks]
    assert marks[0].evaluate("(b) => b.tagName + ' ' + b.type") == "BUTTON button"
    assert (marks[0].get_attribute("aria-label") or "").startswith("Help: how this ")
    # The ? key opens the same help (where a box or a list has the keyboard, it is typed there).
    assert pg.evaluate("() => window.fccHelpContextKey()") == key
    entry = pg.evaluate("(k) => window.fccHelpFor(k)", key)
    marks[0].evaluate("(b) => b.click()")
    assert _up(pg)
    assert pg.locator("#fcc-shortcuts-title").inner_text() == "❓ " + entry["title"]
    said = pg.evaluate("() => Array.from(document.querySelectorAll('#fcc-help-view > *'))"
                       ".map((e) => [e.className, e.innerText.trim()])")
    if first:      # a question's own words come first, then its window's, under the window's name
        assert said[0] == ["fcc-help-sub", first], said[:3]
        assert ["fcc-help-sub", entry["title"]] in said, said
    else:
        assert said[0][0] == "fcc-help-lines" and said[0][1].startswith(entry["lines"][0]), said[:2]
    assert all(line in pg.locator("#fcc-help-view").inner_text() for line in entry["lines"])
    pg.keyboard.press("Escape")
    assert not _up(pg) and pg.evaluate("(s) => !!document.querySelector(s)", sel), "Esc closes the help alone"
    assert pg.fcc_errors == []


# Every key a window of FCC's has as its own (shortcuts_registry.js's rows): Enter and Escape are the help's.
KEYS_OF_WINDOWS = ["n", "q", "d", "a", "m", "1", "2", "/", "Delete", "Shift+Delete", "Shift+B", "ArrowDown", "ArrowUp",
                   "ArrowRight", "ArrowLeft", "Home", "End"]
LOOK = """(s) => { const w = document.querySelector(s); return w && {
    html: w.outerHTML, typed: Array.from(w.querySelectorAll('input, select, textarea')).map((e) => [e.value, e.checked]),
    open: Array.from(document.querySelectorAll('.modal.show, .offcanvas.show, [data-overlay-mount="1"]')).map((e) => e.id) }; }"""


@pytest.mark.parametrize("window", WINDOWS, ids=IDS)
def test_a_windows_own_keys_rest_while_its_help_is_open(pg, window):
    sel = window[3]
    win = open_window(pg, window)
    mark = next(b for b in win.locator("[data-fcc-help]").element_handles() if b.evaluate(SHOWN))
    mark.evaluate("(b) => b.click()")
    assert _up(pg)
    before, sent = pg.evaluate(LOOK, sel), list(pg.fcc_posts)
    for key in KEYS_OF_WINDOWS:
        pg.keyboard.press(key)
        pg.wait_for_timeout(45)         # a person's pace: faster is a scanner's
    assert _up(pg), "the help stays"
    assert pg.evaluate(LOOK, sel) == before
    assert pg.fcc_posts == sent
