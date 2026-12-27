"""Group 70e.2 / 70e.3, the page half: Settings' 🏷️ Label Printers says how to set up the PC a label
printer is plugged into (static/js/modules/inv_label_print.js).

Derek's pick of 2026-12-24, of the two ways drawn for him: "I'd say go with a first, the powershell,
methiod, but if people aren't ok with that (a lot of malware happens this way.), the file mentiod is
below available." So: the line to paste first, the file below it, and what it runs to be read. The
token is only for a manual set-up. A printer turns green by itself once its PC is set up.

Hermetic: the real module and Settings' real markup on print_queue_page_harness.py's page, opened at
an address of its own (http://fcc.example:8000, answered in the browser), since the line is made of
the address the page came from. FCC's half is tests/test_label_helper_setup_70e.py.
"""
from __future__ import annotations

import pytest

from conftest import contrast_offenders
from print_queue_page_harness import LPS, PRINTERS, QUEUE, no_errors, queue_page, reqs

FCC = "http://fcc.example:8000"
LINE = f"irm {FCC}/label-helper/workshop | iex"


def _p(pid, name, **more):
    return {"id": pid, "name": name, "token": f"tok-{pid}", "made_at": 1, "seen_at": None, "helper_says": "", "pc": "",
            "files": None, "set_up": f"/label-helper/{name.lower()}", "waits": "", "by_hand": False, "token_at": 1, **more}


NEW = _p("p2", "Workshop", waits="added")
SHOP = dict(NEW, waits="", pc="SHOP-PC", seen_at=999, files="aaa")     # its set-up is done
UP = _p("p1", "Den", pc="DEN-PC", seen_at=999, files="aaa")


@pytest.fixture
def card(isolated_page):
    p = isolated_page
    p.route(f"{FCC}/**", lambda route: route.fulfill(status=200, content_type="text/html", body="<!doctype html><title>FCC</title>"))
    p.goto(f"{FCC}/")
    queue_page(p, QUEUE, PRINTERS, open_=False)
    p.evaluate("""() => { window.fccLabelWatchMs = 60; window.__opened = []; window.open = (u, t, f) => { window.__opened.push([u, t, f]); };
        window.__got = []; document.addEventListener('click', (e) => { const a = e.target.closest && e.target.closest('a[download]');
            if (a) { e.preventDefault(); window.__got.push(a.getAttribute('href')); } }, true); }""")
    return p


def _fcc_has(page, printers, files="aaa", now=1000):
    page.evaluate("""([ps, files, now]) => Object.assign(window.__ans.printers.body,
        { success: true, printers: ps, helper_files: files, server_now: now })""", [printers, files, now])


def _settings(page, printers, **kw):
    _fcc_has(page, printers, **kw)
    page.evaluate("() => window.renderLabelPrinters()")
    page.wait_for_selector(LPS + " .fcc-lps-add")


def _row(page, pid="p2"):
    return page.locator(f'{LPS} [data-lps-id="{pid}"]')


def _press(page, act, pid="p2"):
    _row(page, pid).locator(f'[data-lps-act="{act}"]').click()


def _buttons(page, pid="p2"):
    return _row(page, pid).locator(".fcc-lps-acts button").all_inner_texts()


def _state(page, pid="p2"):
    return _row(page, pid).locator("[data-lps-state]").inner_text()


def _notice(page, holding):
    page.wait_for_function("(w) => document.querySelector('#config-label-printers [data-lps-notice]').innerText.includes(w)", arg=holding)
    return page.locator(LPS + " [data-lps-notice]").inner_text()


def _focus(page):
    return page.evaluate("() => document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.lpsAct || '' : ''")


def test_a_printer_with_no_pc_set_up_shows_the_line_first_and_the_file_below(card):
    page = card
    _settings(page, [UP, NEW])
    assert _state(page) == "⏳ Not set up yet. On the Windows PC this printer is plugged into:"
    steps = _row(page).locator(".fcc-lps-step")
    assert steps.count() == 3
    assert _row(page).locator("[data-lps-line]").inner_text() == LINE
    assert steps.nth(1).inner_text().endswith("Open the Start menu, type PowerShell and press Enter. Right-click in its window to paste "
                                              "the line, then press Enter.")
    # Derek, 2026-12-25, of this card: "The PowerShell method requires you to download files already and then have them
    # in the right spot." It needs none, and says so.
    assert steps.nth(2).inner_text().endswith("The line does the rest: it downloads the label helper from this FCC, installs it and connects "
                                              "it to this printer. The label icon shows by the clock, and this turns green.")
    assert "A lot of malware arrives as a line to paste, so read this one first if you like." in _row(page).inner_text()
    assert _buttons(page) == ["⬇️ Download it as a file instead", "📄 Read what it runs", "Manual set-up…", "Remove…"]
    # A printer that prints already shows none of it, and its token to nobody.
    assert _state(page, "p1") == "✓ Its helper is running on DEN-PC, and the label printer is on."
    assert _row(page, "p1").locator(".fcc-lps-step").count() == 0
    assert _buttons(page, "p1") == ["Set up its PC…", "Manual set-up…", "Remove…"]
    assert "tok-p" not in page.locator(LPS).inner_text()
    _press(page, "hand")
    # The other way, and it ends in the same icon (Derek: "does this by hand method also start up the TSR").
    hand = " ".join(_row(page).locator("[data-lps-hand]").inner_text().split())
    assert hand.startswith("For what the set-up doesn't do, such as two label printers on one PC: you put the helper's files there yourself. ")
    assert "then double-click FCC label helper.cmd: the same label icon shows by the clock." in hand
    assert "Hide manual set-up" in _buttons(page)
    _press(page, "move", "p1")
    assert contrast_offenders(page.locator("#configModal")) == []
    no_errors(page)


@pytest.mark.parametrize("browser_copies", [True, False])
def test_copy_takes_the_whole_line_or_leaves_it_selected(card, browser_copies):
    """On FCC's usual plain-http address the clipboard isn't offered: the browser's own copy command, or
    the line selected for Ctrl+C."""
    page = card
    page.evaluate("""(works) => { Object.defineProperty(window, 'isSecureContext', { configurable: true, value: false });
        Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined });
        if (!works) document.execCommand = () => false;
        window.__copied = []; window.addEventListener('copy', (e) => window.__copied.push(e.clipboardData.getData('text/plain'))); }""",
                  browser_copies)
    _settings(page, [NEW])
    _press(page, "copy_line")
    # Selected either way since Group 71.8, and said right under it (test_label_copy_says_71.py).
    said = _row(page).locator('[data-lps-says="copy_line"]').inner_text()
    assert page.evaluate("window.getSelection().toString()") == LINE
    if browser_copies:
        assert said.startswith("Copied. Paste it in PowerShell") and page.evaluate("window.__copied") == [LINE]
        assert _focus(page) == "copy_line"
    else:
        assert said == "It wasn't copied: the browser or an ad blocker stopped it. Press Ctrl+C here, with the line selected."
    no_errors(page)


def test_the_file_instead_and_back_again(card):
    page = card
    _settings(page, [NEW])
    _press(page, "way_file")
    text = _row(page).inner_text()
    assert "If the browser asks about the file, choose Keep." in text and "press More info, then Run anyway." in text
    assert "The file does the rest: it downloads the label helper from this FCC, installs it and connects it to this printer." in text
    assert _row(page).locator("[data-lps-line]").count() == 0 and page.evaluate("window.__got") == []
    assert _buttons(page)[0] == "📋 Paste a line into PowerShell instead" and _focus(page) == "file"
    page.wait_for_timeout(750)                      # a double click's second press downloads nothing
    _press(page, "file")
    assert page.evaluate("window.__got") == ["/label-helper/workshop/file"]
    assert _notice(page, "Downloading") == "Downloading “Set up FCC label printing.cmd”: open it on the PC the printer is plugged into."
    page.wait_for_timeout(750)
    _press(page, "way_line")
    assert _row(page).locator("[data-lps-line]").inner_text() == LINE and _focus(page) == "copy_line"
    no_errors(page)


def test_a_double_click_changes_the_steps_once(card):
    page = card
    _settings(page, [UP, NEW])
    _row(page).locator('[data-lps-act="way_file"]').dblclick()
    assert page.evaluate("window.__got") == [] and _buttons(page)[0] == "📋 Paste a line into PowerShell instead"
    page.wait_for_timeout(750)
    _row(page, "p1").locator('[data-lps-act="move"]').dblclick()
    assert _row(page, "p1").locator(".fcc-lps-step").count() == 3
    assert "On the Windows PC it is plugged into now: (the helper on DEN-PC stops printing for it once another PC is set up)" in \
        _row(page, "p1").inner_text()
    assert _buttons(page, "p1")[2] == "Hide the steps"


def test_what_it_runs_can_be_read_first(card):
    page = card
    _settings(page, [NEW])
    _press(page, "read")
    assert page.evaluate("window.__opened") == [["/label-helper/workshop", "_blank", "noopener"]]


def test_it_turns_green_by_itself_once_its_pc_is_set_up(card):
    """Step 3's promise. Nobody presses anything on this page."""
    page = card
    _settings(page, [UP, NEW])
    _row(page).locator('[data-lps-act="copy_line"]').focus()
    _fcc_has(page, [UP, SHOP])
    page.wait_for_selector(f'{LPS} [data-lps-id="p2"][data-lps-kind="ok"]')
    assert _state(page) == "✓ Its helper is running on SHOP-PC, and the label printer is on."
    assert _notice(page, "SHOP-PC") == "SHOP-PC is set up: the Workshop printer's helper runs there now."
    assert _row(page).locator(".fcc-lps-step").count() == 0
    assert _focus(page) == "move", "the button it was on is gone: the keyboard stays on this printer"
    # Its label printer goes off: said in place.
    _fcc_has(page, [UP, dict(SHOP, helper_says="it is off or unplugged")])
    page.wait_for_selector(f'{LPS} [data-lps-id="p2"][data-lps-kind="warn"]')
    assert _state(page) == "⚠️ Its helper on SHOP-PC says the printer isn't ready: it is off or unplugged. The labels wait until it is."
    no_errors(page)


def test_a_change_never_takes_what_a_person_is_typing(card):
    page = card
    _settings(page, [UP, NEW])
    name = _row(page).locator("[data-lps-name]")
    name.fill("Work bench")
    page.locator(LPS + " [data-lps-new]").fill("Gara")
    name.focus()
    page.evaluate("() => document.activeElement.setSelectionRange(4, 4)")
    _fcc_has(page, [dict(UP, pc="", seen_at=None, files=None, waits="removed"), NEW])
    page.wait_for_selector(f'{LPS} [data-lps-id="p1"][data-lps-kind="new"]')
    assert name.input_value() == "Work bench" and page.locator(LPS + " [data-lps-new]").input_value() == "Gara"
    assert _row(page).locator('[data-lps-act="rename"]').is_enabled()
    assert page.evaluate("() => [document.activeElement.id, document.activeElement.selectionStart]") == ["lps-name-p2", 4]


def test_words_alone_change_in_place(card):
    """A read every few seconds that drew the list again would lose a press, and have a screen reader
    say it all again."""
    page = card
    quiet = dict(UP, seen_at=100)
    _settings(page, [quiet], now=1000)
    assert _state(page, "p1") == ("⚠️ Its helper on DEN-PC last asked FCC for work 15 min ago, so it may not be running: open the Start menu "
                                  "there and type FCC label helper. The labels wait for it.")
    page.evaluate("() => { document.querySelector('#config-label-printers [data-lps-id]').__same = true; }")
    _fcc_has(page, [quiet], now=1300)
    page.wait_for_function("() => document.querySelector('#config-label-printers [data-lps-state]').innerText.includes('20 min ago')")
    assert page.evaluate("() => document.querySelector('#config-label-printers [data-lps-id]').__same") is True


def test_nothing_is_read_once_settings_is_closed(card):
    page = card
    _settings(page, [NEW])
    page.wait_for_function("() => window.__req.filter((r) => r.u === '/api/label_printers').length > 2")
    page.evaluate("() => { document.getElementById('configModal').style.display = 'none'; }")
    page.wait_for_timeout(200)
    before = len(reqs(page, "GET", "/api/label_printers"))
    page.wait_for_timeout(300)
    assert len(reqs(page, "GET", "/api/label_printers")) == before


def test_a_read_that_fails_leaves_the_steps_and_says_so(card):
    page = card
    _settings(page, [NEW])
    page.evaluate("() => { window.__was = window.__ans.printers; window.__ans.printers = { network: true }; }")
    before = len(reqs(page, "GET", "/api/label_printers"))
    page.wait_for_function("(n) => window.__req.filter((r) => r.u === '/api/label_printers').length > n + 1", arg=before)
    assert _row(page).locator("[data-lps-line]").inner_text() == LINE
    stale = page.locator(LPS + " [data-lps-stale]")
    assert stale.is_visible() and stale.inner_text() == "FCC didn't answer just now, so this may be out of date."
    page.evaluate("() => { window.__ans.printers = window.__was; }")
    _fcc_has(page, [SHOP])
    page.wait_for_selector(f'{LPS} [data-lps-id="p2"][data-lps-kind="ok"]')
    assert not stale.is_visible()


@pytest.mark.parametrize("printer,words", [
    (dict(UP, files="old"), "FCC has a newer helper: on DEN-PC, right-click its label icon by the clock and choose Update it."),
    (dict(UP, pc="", files=""), "It is an older helper, which runs in a window of its own. Press Set up its PC… for the one with an icon by "
                                "the clock."),
    (dict(UP, files=""), ""),                       # put there by hand: it can't be updated from its icon
    (UP, ""),
])
def test_an_older_helper_is_said(card, printer, words):
    page = card
    _settings(page, [printer])
    more = _row(page, "p1").locator(".fcc-lps-small")
    assert (more.first.inner_text() if more.count() else "") == words


def test_remove_says_where_its_helper_still_is(card):
    """Derek, 2026-12-24: "a way and a reminder to decommission that later on"."""
    page = card
    _settings(page, [UP])
    _press(page, "remove", "p1")
    page.wait_for_selector("#fcc-lps-confirm")
    assert "Then take the helper off DEN-PC too: right-click its label icon by the clock, and choose Remove it from this PC." in \
        page.locator("#fcc-lps-confirm").inner_text()


def test_a_new_token_is_under_by_hand_and_says_its_helper_stops(card):
    page = card
    _settings(page, [UP])
    _press(page, "hand", "p1")
    assert f"put FCC's address ({FCC}) and this token in it" in " ".join(_row(page, "p1").locator("[data-lps-hand]").inner_text().split())
    page.wait_for_timeout(750)
    _press(page, "new_token", "p1")
    page.wait_for_selector("#fcc-lps-confirm")
    assert "Its helper prints nothing until it has the new one: set its PC up again, or copy the new token into its settings file." in \
        page.locator("#fcc-lps-confirm").inner_text()
