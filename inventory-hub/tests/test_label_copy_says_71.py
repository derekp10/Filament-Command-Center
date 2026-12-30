"""Group 71.8: a Copy button in Settings' 🏷️ Label Printers says on the spot whether it worked
(static/js/modules/inv_label_print.js, _copyText).

Derek, 2026-12-25, setting his own PC up: he pressed 📋 Copy, nothing pasted, and nothing near
the button had said whether it copied. What FCC said of it stood under the Add one row, below
two steps, five buttons and the manual set-up.

Pinned: the button itself reads "✓ Copied" for some seconds, as wide as before, then its own
words again (a second press starts the time again); the words sit right under what was copied,
in room kept for them, so nothing on the card moves; the line stays selected, so Ctrl+C copies
it by hand (pressed for real here, and pasted), as a click on the line selects it again; the
token's box stays masked, with nothing selected; a copy the browser refuses is never
"✓ Copied", its words say so and the field is shown and selected as before; a screen reader
hears the words; and a list drawn again, or gone, meanwhile leaves no error.

And since 2026-12-26 a note under the line, there before any press, says that a click on it and
Ctrl+C copies it too. His ad blocker had stopped the button: uBlock Origin takes a page's own copy
of a line that downloads and runs something for an attack, and answers as if it had copied it.
Derek: "I want to keep the copy button because in most cases maybe people don't run that
particular software. A note in there that if clicking the copy button doesn't work, just manually
copying and pasting should work". Such a copy is never "✓ Copied" either.

Hermetic: test_label_printers_settings_70e.py's page (the real module, global.css and Settings'
markup, at an address of its own). The clipboard is the headless browser's own, in its memory.
"""
from __future__ import annotations

import pytest

from conftest import contrast_offenders
from print_queue_page_harness import LPS, no_errors, reqs
from test_label_printers_settings_70e import LINE, NEW, UP, _fcc_has, _focus, _press, _row, _settings, card  # noqa: F401 (card: a fixture)

LINE_SAID = "Copied. Paste it in PowerShell, as step 2 says. If nothing pastes, press Ctrl+C here, with the line selected."
LINE_REFUSED = "It wasn't copied: the browser or an ad blocker stopped it. Press Ctrl+C here, with the line selected."
NOTE = "If the button doesn't copy it, click the line and press Ctrl+C. Some ad blockers stop the button and show a warning."
TOKEN_SAID = ('Copied. Paste it into the helper\'s settings file, on its "token" line. If nothing pastes, show it and copy it from '
              'its box.')
TOKEN_REFUSED = "This browser wouldn't copy it. Press Ctrl+C here, with the token shown and selected."

# How the page may copy: the browser's copy command, a secure page's clipboard in a browser with
# no such command, or not at all. Or an ad blocker stops the page's own copy of the set-up's line
# and answers as if it had worked, whichever way the page copies, and lets any other text through:
# at FCC's usual plain http, and on a secure page.
WAYS = """(way) => {
    window.__copied = [];
    window.addEventListener('copy', (e) => window.__copied.push(e.clipboardData.getData('text/plain')));
    const stops = (t) => way.startsWith('blocked') && String(t).trim().endsWith('| iex');
    const secure = ['clipboard', 'blocked, secure page'].includes(way);
    Object.defineProperty(window, 'isSecureContext', { configurable: true, value: secure });
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: !secure ? undefined
        : { writeText: (t) => { if (!stops(t)) window.__copied.push(t); return Promise.resolve(); } } });
    window.__command = document.execCommand;
    if (way === 'refused' || way === 'clipboard') document.execCommand = () => false;
    if (way.startsWith('blocked')) document.execCommand = (what) => stops(document.getSelection()) || window.__command.call(document, what);
}"""

# Every box drawn on the card, to a tenth of a pixel, with what it is; from the card's own corner,
# since a press can scroll the page.
BOXES = """() => { const card = document.getElementById('config-label-printers'), at = card.getBoundingClientRect();
    return Array.from(card.querySelectorAll('*')).filter((e) => e.getClientRects().length).map((e) => { const r = e.getBoundingClientRect();
        return [e.tagName, e.dataset.lpsAct || e.className || '', ...[r.x - at.x, r.y - at.y, r.width, r.height].map((n) => Math.round(n * 10) / 10)]; }); }"""


def _says(page, act, pid="p2"):
    """The words under what a Copy button copies, and their tone."""
    el = _row(page, pid).locator(f'[data-lps-says="{act}"]')
    return el.inner_text(), el.get_attribute("data-tone") or ""


def _reads(page, act, pid="p2"):
    return _row(page, pid).locator(f'[data-lps-act="{act}"]').inner_text().strip()


def _far(page):
    """The section's own line, under the Add one row."""
    return page.locator(LPS + " [data-lps-notice]").inner_text()


def _selected(page):
    return page.evaluate("() => window.getSelection().toString()")


def _stop_the_clock(page):
    """From here the page's timers run only as the test lets time go by (page.clock.run_for)."""
    page.clock.install(time=0)
    page.clock.pause_at(1000)


def _card(page, way, printers=None):
    page.evaluate(WAYS, way)
    _settings(page, printers or [NEW])


# --- it worked -------------------------------------------------------------------------------

@pytest.mark.parametrize("way", ["clipboard", "command"])
def test_a_copied_line_is_said_on_its_button_and_right_under_it(card, way):
    """RED on 3863629a: the button read "📋 Copy" as before, and the words stood under Add one."""
    page = card
    _card(page, way)
    assert (_reads(page, "copy_line"), _says(page, "copy_line")) == ("📋 Copy", ("", ""))
    before = page.evaluate(BOXES)
    _press(page, "copy_line")
    page.wait_for_function("() => window.__copied.length")
    assert page.evaluate("window.__copied") == [LINE]
    assert _reads(page, "copy_line") == "✓ Copied"
    assert _says(page, "copy_line") == (LINE_SAID, "")
    assert (_far(page), _selected(page), _focus(page)) == ("", LINE, "copy_line")
    # Right under the line and its button, over step 2, and nothing on the card has moved for it.
    line = _row(page).locator(".fcc-lps-step .fcc-lps-row").bounding_box()
    said = _row(page).locator('[data-lps-says="copy_line"]').bounding_box()
    step2 = _row(page).locator(".fcc-lps-step").nth(1).bounding_box()
    assert 0 <= said["y"] - (line["y"] + line["height"]) <= 12 and said["y"] + said["height"] <= step2["y"]
    assert page.evaluate(BOXES) == before
    no_errors(page)


@pytest.mark.parametrize("width", [390, 700, 1000, 1600])
@pytest.mark.parametrize("size", ["", "xlarge"])
def test_nothing_on_the_card_moves_at_any_width_or_text_size(card, width, size):
    """The words' room is kept from the start, and a Copy button is as wide with either of its
    words, and as tall as the Show beside it."""
    page = card
    page.set_viewport_size({"width": width, "height": 1000})
    if size:
        page.evaluate("(s) => document.documentElement.setAttribute('data-fcc-text-size', s)", size)
    _card(page, "command")
    _press(page, "hand")
    before = page.evaluate(BOXES)
    _press(page, "copy_line")
    _press(page, "copy")
    assert (_reads(page, "copy_line"), _reads(page, "copy")) == ("✓ Copied", "✓ Copied")
    assert page.evaluate(BOXES) == before
    show, copy, line = (_row(page).locator(f'[data-lps-act="{act}"]').bounding_box()["height"] for act in ("show", "copy", "copy_line"))
    assert abs(copy - show) < 0.6 and line < show + 0.6, (show, copy, line)


@pytest.mark.parametrize("clicked_away", [False, True])
def test_ctrl_c_copies_the_line_by_hand(card, clicked_away):
    """What the words promise, with the real keys: nothing pasted, so back here and Ctrl+C. A
    click somewhere else first takes the selection away, and one on the line brings it back."""
    page = card
    _card(page, "clipboard")            # says it copied, and puts nothing in the browser's clipboard
    page.evaluate("() => { document.body.insertAdjacentHTML('beforeend', '<textarea id=\"ps\"></textarea>'); }")
    _press(page, "copy_line")
    page.wait_for_function("() => window.__copied.length")
    if clicked_away:
        page.locator(LPS + " .fcc-lps-intro").click()
        assert _selected(page) == ""
        _row(page).locator("[data-lps-line]").click()
    page.keyboard.press("Control+c")
    page.focus("#ps")
    page.keyboard.press("Control+v")
    assert page.locator("#ps").input_value().strip() == LINE


def test_the_button_says_so_for_some_seconds_and_a_second_press_starts_them_again(card):
    page = card
    _card(page, "command")
    _stop_the_clock(page)
    _press(page, "copy_line")
    page.clock.run_for(3500)
    assert _reads(page, "copy_line") == "✓ Copied"
    _press(page, "copy_line")
    page.clock.run_for(3500)
    assert _reads(page, "copy_line") == "✓ Copied", "the second press started the time again"
    page.clock.run_for(1000)
    assert _reads(page, "copy_line") == "📋 Copy"
    assert _says(page, "copy_line")[0] == LINE_SAID, "the words stay for as long as it takes to paste it"
    no_errors(page)


# --- the note, there before a press ------------------------------------------------------------

@pytest.mark.parametrize("width", [390, 1600])
def test_the_line_has_a_note_before_a_press_and_what_the_press_did_takes_its_place(card, width):
    page = card
    page.set_viewport_size({"width": width, "height": 1000})
    _card(page, "command")
    _press(page, "hand")
    note = _row(page).locator("[data-lps-note]")
    assert note.count() == 1 and note.is_visible() and note.inner_text() == NOTE, "at the line only, not at the token"
    assert note.evaluate("(e) => !e.closest('[aria-hidden]')")
    line, said = _row(page).locator(".fcc-lps-step .fcc-lps-row").bounding_box(), note.bounding_box()
    step2 = _row(page).locator(".fcc-lps-step").nth(1).bounding_box()
    assert 0 <= said["y"] - (line["y"] + line["height"]) <= 12 and said["y"] + said["height"] <= step2["y"]
    _press(page, "copy")
    assert note.is_visible()
    before = page.evaluate(BOXES)
    _press(page, "copy_line")
    assert _says(page, "copy_line") == (LINE_SAID, "") and note.is_hidden()
    assert page.evaluate(BOXES) == before
    no_errors(page)


@pytest.mark.parametrize("way", ["blocked", "blocked, secure page"])
def test_a_copy_an_ad_blocker_stopped_is_never_said_as_copied(card, way):
    """RED on 03d0dac4 for the secure page: it answers that it copied, and FCC said "✓ Copied"."""
    page = card
    _card(page, way)
    page.evaluate("() => { document.body.insertAdjacentHTML('beforeend', '<textarea id=\"ps\"></textarea>'); }")
    _press(page, "copy_line")
    page.wait_for_function("() => document.querySelector('[data-lps-says=\"copy_line\"]').textContent")
    assert (_reads(page, "copy_line"), _says(page, "copy_line")) == ("📋 Copy", (LINE_REFUSED, "warn"))
    assert page.evaluate("window.__copied") == [] and _selected(page) == LINE
    # What the words, and the note, promise: a person's own Ctrl+C is let through.
    page.keyboard.press("Control+c")
    page.focus("#ps")
    page.keyboard.press("Control+v")
    assert page.locator("#ps").input_value().strip() == LINE
    # And the token's button works.
    _press(page, "hand")
    _press(page, "copy")
    page.wait_for_function("() => window.__copied.length === 2")
    assert page.evaluate("window.__copied[1]") == "tok-p2" and _reads(page, "copy") == "✓ Copied"
    no_errors(page)


# --- the token -------------------------------------------------------------------------------

@pytest.mark.parametrize("way", ["clipboard", "command"])
def test_a_copied_token_stays_hidden_and_is_said_under_its_box(card, way):
    """RED on 3863629a, as the line's."""
    page = card
    _card(page, way)
    _press(page, "hand")
    box = _row(page).locator("[data-lps-token-box]")
    masked = box.input_value()
    assert (_reads(page, "copy"), set(masked)) == ("Copy", {"•"})
    _press(page, "copy")
    page.wait_for_function("() => window.__copied.length")
    assert page.evaluate("window.__copied") == ["tok-p2"]
    assert (_reads(page, "copy"), _says(page, "copy")) == ("✓ Copied", (TOKEN_SAID, ""))
    assert (box.input_value(), _selected(page), _far(page), _focus(page)) == (masked, "", "", "copy")
    assert _says(page, "copy_line") == ("", ""), "said under the token, not under the line"
    # Shown already, it stays shown.
    _press(page, "show")
    _press(page, "copy")
    page.wait_for_function("() => window.__copied.length === 2")
    assert (_says(page, "copy")[0], box.input_value(), _reads(page, "show")) == (TOKEN_SAID, "tok-p2", "Hide")
    no_errors(page)


# --- it didn't -------------------------------------------------------------------------------

def test_a_line_the_browser_wouldnt_copy_is_never_said_as_copied(card):
    """RED on 3863629a only for where it is said: that stood under Add one."""
    page = card
    _card(page, "refused")
    before = page.evaluate(BOXES)
    _press(page, "copy_line")
    assert (_reads(page, "copy_line"), _says(page, "copy_line")) == ("📋 Copy", (LINE_REFUSED, "warn"))
    assert (_selected(page), _far(page)) == (LINE, "")
    assert page.evaluate(BOXES) == before
    # The browser copies after all: the words are a success's again.
    page.evaluate("() => { document.execCommand = window.__command; }")
    _press(page, "copy_line")
    assert (_reads(page, "copy_line"), _says(page, "copy_line")) == ("✓ Copied", (LINE_SAID, ""))
    # And one refused while the button still says so takes it back.
    page.evaluate("() => { document.execCommand = () => false; }")
    _press(page, "copy_line")
    assert (_reads(page, "copy_line"), _says(page, "copy_line")) == ("📋 Copy", (LINE_REFUSED, "warn"))
    no_errors(page)


def test_a_token_the_browser_wouldnt_copy_is_shown_and_selected(card):
    page = card
    _card(page, "refused")
    _press(page, "hand")
    _press(page, "copy")
    box = _row(page).locator("[data-lps-token-box]")
    assert (_reads(page, "copy"), _says(page, "copy")) == ("Copy", (TOKEN_REFUSED, "warn"))
    assert (box.input_value(), _reads(page, "show"), _far(page)) == ("tok-p2", "Hide", "")
    assert page.evaluate("() => { const b = document.activeElement; return [b.dataset.lpsTokenBox !== undefined, b.selectionStart, b.selectionEnd]; }") \
        == [True, 0, len("tok-p2")]
    no_errors(page)


# --- said to a screen reader, and a list drawn again ------------------------------------------

def test_a_screen_reader_hears_the_button_and_the_words(card):
    """The place the words come up in is there before the press, or nothing would be announced,
    and the button's name is only what shows."""
    page = card
    _card(page, "command")
    place = _row(page).locator('[data-lps-says="copy_line"]')
    assert place.get_attribute("role") == "status"
    page.evaluate("() => { document.querySelector('[data-lps-says=\"copy_line\"]').__same = true; }")
    assert _row(page).get_by_role("button", name="📋 Copy", exact=True).count() == 1
    _press(page, "copy_line")
    assert _row(page).get_by_role("button", name="✓ Copied", exact=True).count() == 1
    assert _row(page).get_by_role("button", name="📋 Copy", exact=True).count() == 0
    assert page.evaluate("() => document.querySelector('[data-lps-says=\"copy_line\"]').__same") is True


def test_the_printers_read_again_with_nothing_new_take_none_of_it_away(card):
    """Settings reads them every 3 s while a person goes to PowerShell and back."""
    page = card
    _card(page, "command")
    _press(page, "copy_line")
    n = len(reqs(page, "GET", "/api/label_printers"))
    page.wait_for_function("(n) => window.__req.filter((r) => r.u.startsWith('/api/label_printers')).length >= n", arg=n + 3)
    assert (_reads(page, "copy_line"), _says(page, "copy_line"), _selected(page)) == ("✓ Copied", (LINE_SAID, ""), LINE)
    no_errors(page)


def test_a_list_drawn_again_or_gone_meanwhile_leaves_nothing_broken(card):
    """The printers are read every 3 s, and a change draws the list again; Settings can close."""
    page = card
    _card(page, "command", [UP, NEW])
    _stop_the_clock(page)
    _press(page, "copy_line")
    assert _reads(page, "copy_line") == "✓ Copied"
    page.evaluate("() => { document.querySelector('[data-lps-act=\"copy_line\"]').__old = true; }")
    _fcc_has(page, [dict(UP, pc="", seen_at=None, files=None, waits="removed"), NEW])
    page.evaluate("() => window.renderLabelPrinters({ quiet: true })")
    page.wait_for_function("""() => { const b = document.querySelector('[data-lps-id="p2"] [data-lps-act="copy_line"]'); return b && !b.__old; }""")
    # Drawn afresh: the selection went with the old line, and nothing claims it.
    assert (_reads(page, "copy_line"), _says(page, "copy_line"), _selected(page)) == ("📋 Copy", ("", ""), "")
    page.clock.run_for(5000)
    _press(page, "copy_line")
    assert _reads(page, "copy_line") == "✓ Copied"
    page.evaluate("() => { document.getElementById('config-label-printers').innerHTML = ''; }")
    page.clock.run_for(5000)
    no_errors(page)


@pytest.mark.parametrize("way", ["command", "refused"])
def test_what_a_copy_says_is_readable(card, way):
    """By the contrast guard's own measure (test_contrast_guard.py scores the real page's)."""
    page = card
    _card(page, way)
    _press(page, "hand")
    root = page.locator("#configModal")
    assert contrast_offenders(root) == []
    assert any(NOTE[:40] in o["text"] for o in contrast_offenders(root, min_ratio=100))
    _press(page, "copy_line")
    _press(page, "copy")
    assert contrast_offenders(root) == []
    scored = [o["text"] for o in contrast_offenders(root, min_ratio=100)]
    for words in ([LINE_SAID, TOKEN_SAID, "✓ Copied"] if way == "command" else [LINE_REFUSED, TOKEN_REFUSED]):
        assert any(words[:40] in t for t in scored), (words, scored)
