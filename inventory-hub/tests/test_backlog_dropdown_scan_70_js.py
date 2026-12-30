"""Group 70.4 (d): a scan read while the Label Backlog's Type or Sort dropdown has the
keyboard, in a real browser.

The Backlog window stays open while each new label is scanned on (its help asks for
that), and the scan accumulator (scripts.html) skips only text fields, so a scan with
the keyboard on one of its dropdowns reached Chromium's own typeahead first: "ID:57"
set Sort to "ID Descending", "FIL:12" set Type to "Filaments Only", and the list was
read again that way. Group 61's rule for the location editor's dropdowns now holds
there too, through the same helpers (window.fccSelectScan, inv_core.js).

Runs the REAL scan accumulator (scripts.html's keydown block, lifted as it is), the
REAL inv_core.js and inv_backlog.js and the window's real markup
(modals_missing_labels.html) in `isolated_page` (a chromium with no route to any
network), so it runs under --offline. The keys are Playwright's, real key presses, so
Chromium's typeahead runs as it does for a person: a synthetic KeyboardEvent never
moves a <select>.

Pinned: a scan at a scanner's pace, a slow scanner's and between, on Sort and on Type,
puts the dropdown back with one toast naming it, reaches processScan whole and once,
and the list is read last the way the dropdown shows; a person's jump just before a
scan stays, and isn't glued to the scan; a person's jump and Enter keep their pick and
send no scan (on the page, "Unknown code"). RED on b9d62439.

Group 70's review: a fast person's pick and Enter stay a person's (a burst is judged at
the Enter, r3-2); a person's Enter after an arrow sends no scan (r3-3); a scan's letters
read the list no extra time, a person's typeahead pick is read once it is judged (their
Enter, a key that ends it, leaving the dropdown, or 2 s on), and only the newest read
is drawn (r3-1). Those nine are red on a8bec395, where the eleven above pass.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from test_low_stock_glance_57_js import BOOTSTRAP_HIDDEN, MODULES, PRELUDE
from test_slow_scan_slash_js import STUBS, _accumulator

HUB = Path(__file__).resolve().parent.parent
MARKUP = (HUB / "templates" / "components" / "modals_missing_labels.html").read_text(encoding="utf-8")

PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>{css}</style></head><body>
<button class="btn btn-info" id="btn-backlog-count">🏷️ Backlog (0)</button>
{modal}
</body></html>"""

SORT = "#backlog-sort"
TYPE = "#backlog-filter"
BACK = "{name} is back to \"{option}\": the scan's letters had changed it"


def _shown_modal():
    """The window's real markup, shown (as Bootstrap leaves it once it is open)."""
    shown = MARKUP.replace('class="modal fade" id="backlogModal"', 'class="modal fade show" id="backlogModal"', 1)
    assert shown != MARKUP, "the Backlog window's markup changed: teach this test its root"
    return shown


@pytest.fixture
def backlog(isolated_page):
    page = isolated_page
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_content(PAGE.format(css=BOOTSTRAP_HIDDEN, modal=_shown_modal()))
    page.add_script_tag(content=PRELUDE + STUBS)
    for name in ("overlay_mount.js", "inv_core.js", "ui_builder.js", "inv_backlog.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.add_script_tag(content=_accumulator())        # last, as on the page
    page.evaluate("""() => {
        window.__toasts = [];
        window.showToast = (m, t, ms) => window.__toasts.push({ m, t, ms });
        window.__backlogAnswers = [{ status: 200, body: { success: true, items: [] } }];
    }""")
    yield page
    assert errors == [], errors


def _state(page):
    return page.evaluate("""() => ({
        sort: document.querySelector('#backlog-sort').value,
        type: document.querySelector('#backlog-filter').value,
        scans: window.__scans.slice(),
        toasts: window.__toasts.map((t) => t.m),
        urls: window.__backlogUrls.slice(),
    })""")


def _scan(page, text, delay):
    page.keyboard.type(text, delay=delay)
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)


SPEEDS = [5, 60, 160]      # ms a key: a scanner, a slow one, one slower than a burst


@pytest.mark.parametrize("label", ["ID:57", "OLD:12"])
@pytest.mark.parametrize("delay", SPEEDS, ids=lambda d: f"{d}ms")
def test_a_scan_on_sort_puts_it_back_and_goes_out_whole(backlog, delay, label):
    """ "ID:57" jumps Sort to "ID Descending" and "OLD:12" to "Oldest First" by
    typeahead before its ':' comes."""
    page = backlog
    page.focus(SORT)
    _scan(page, label, delay)
    got = _state(page)
    assert got["sort"] == "created_newest", got
    assert got["scans"] == [label], got
    assert got["toasts"] == [BACK.format(name="Sort", option="Newest First (Created Date)")], got
    assert got["urls"] and "sort=created_newest" in got["urls"][-1], got   # read last the way it shows


@pytest.mark.parametrize("delay", [5, 160], ids=lambda d: f"{d}ms")
def test_a_scan_on_type_keeps_all_types(backlog, delay):
    page = backlog
    page.focus(TYPE)
    _scan(page, "FIL:12", delay)
    got = _state(page)
    assert got["type"] == "all", got
    assert got["scans"] == ["FIL:12"], got
    assert got["toasts"] == [BACK.format(name="Type", option="All Types")], got
    assert got["urls"] and "filter=all" in got["urls"][-1], got


def test_a_persons_jump_just_before_a_scan_stays_and_isnt_glued_to_it(backlog):
    """A person picks Brand (A-Z) by its letter, and a scan follows a moment later,
    past the typeahead's 1 s reset but inside the accumulator's 2 s: Sort stays on the
    person's pick, and the scan goes out without the person's letter in front."""
    page = backlog
    page.focus(SORT)
    page.keyboard.press("b")
    page.wait_for_timeout(1200)
    _scan(page, "ID:57", 5)
    got = _state(page)
    assert got["sort"] == "brand_asc", got
    assert got["scans"] == ["ID:57"], got
    assert got["toasts"] == [BACK.format(name="Sort", option="Brand (A-Z)")], got
    assert got["urls"] and "sort=brand_asc" in got["urls"][-1], got


def test_a_persons_jump_and_enter_keep_their_pick_and_send_no_scan(backlog):
    page = backlog
    page.focus(TYPE)
    page.keyboard.type("sp", delay=200)
    page.wait_for_timeout(300)
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    got = _state(page)
    assert got["type"] == "spool", got
    assert got["scans"] == [], got
    assert got["toasts"] == [], got
    assert got["urls"] and "filter=spool" in got["urls"][-1], got


def test_a_persons_letter_and_enter_on_sort_keep_brand_and_send_no_scan(backlog):
    page = backlog
    page.focus(SORT)
    page.keyboard.press("b")
    page.wait_for_timeout(300)
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    got = _state(page)
    assert got["sort"] == "brand_asc", got
    assert got["scans"] == [], got
    assert got["toasts"] == [], got


# --- Group 70's review: r3-1, r3-2, r3-3 ----------------------------------------------

def _reads(page):
    return page.evaluate("() => window.__backlogUrls.length")


@pytest.mark.parametrize("where, typed, value", [(TYPE, "spo", "spool"), (SORT, "bra", "brand_asc")],
                         ids=["type", "sort"])
def test_a_fast_persons_pick_and_enter_stay_a_persons(backlog, where, typed, value):
    """r3-2: three keys inside 150 ms were marked a scan as they came, so a fast
    person's "spo" and Enter was put back, toasted and sent as a scan ("Unknown code").
    A burst is judged at the Enter, with the Enter's time, as the location editor
    judges it."""
    page = backlog
    page.focus(where)
    page.keyboard.type(typed, delay=50)
    page.wait_for_timeout(300)
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    got = _state(page)
    assert got["type" if where == TYPE else "sort"] == value, got
    assert got["scans"] == [] and got["toasts"] == [], got
    assert got["urls"] and value in got["urls"][-1], got


def test_a_persons_enter_after_an_arrow_sends_no_scan(backlog):
    """r3-3: the arrow ended the guard's run, so at the Enter it had no keys and left the
    Enter to the scan accumulator, which sent the person's "s" as a scan."""
    page = backlog
    page.focus(TYPE)
    page.keyboard.press("s")
    page.wait_for_timeout(150)
    page.keyboard.press("ArrowDown")
    page.wait_for_timeout(300)
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    got = _state(page)
    assert got["type"] == "filament", got
    assert got["scans"] == [] and got["toasts"] == [], got
    assert got["urls"] and "filter=filament" in got["urls"][-1], got


@pytest.mark.parametrize("where, label, shown", [(TYPE, "FIL:12", "filter=all"), (SORT, "ID:57", "sort=created_newest")],
                         ids=["type", "sort"])
@pytest.mark.parametrize("delay", [5, 160], ids=lambda d: f"{d}ms")
def test_a_scans_letters_read_the_list_no_extra_time(backlog, where, label, shown, delay):
    """r3-1: the scan's first letters moved the dropdown, and each change read the list
    that way (filtered to filaments, which dropped the ticks of the spool rows); the
    put-back read it again. A change the guard hasn't judged reads nothing: the list is
    read once, the way the dropdown shows once the scan is judged."""
    page = backlog
    page.focus(where)
    before = _reads(page)
    _scan(page, label, delay)
    got = _state(page)
    assert got["scans"] == [label], got
    assert len(got["urls"]) - before == 1, got["urls"][before:]
    assert shown in got["urls"][-1], got


def test_a_persons_pick_with_no_enter_is_read_once_the_dropdown_is_left(backlog):
    """A person's typeahead pick and no Enter: read once the keyboard leaves it."""
    page = backlog
    page.focus(TYPE)
    before = _reads(page)
    page.keyboard.press("f")
    page.wait_for_timeout(300)
    assert _reads(page) == before                      # their keys aren't judged yet
    page.focus(SORT)
    page.wait_for_timeout(200)
    got = _state(page)
    assert got["type"] == "filament" and got["scans"] == [], got
    assert len(got["urls"]) - before == 1 and "filter=filament" in got["urls"][-1], got


def test_only_the_newest_read_is_drawn(backlog):
    """r3-1: two reads that land the other way round: the older one, drawn last, showed
    the list it was asked for under a dropdown that had moved on."""
    page = backlog
    old = {"success": True, "items": [{"type": "filament", "id": 901, "material": "PLA", "name": "Old",
                                       "vendor": {"name": "V"}, "color_hex": "336699"}]}
    new = {"success": True, "items": [{"type": "filament", "id": 902, "material": "PLA", "name": "New",
                                       "vendor": {"name": "V"}, "color_hex": "336699"}]}
    page.evaluate("""([a, b]) => { window.__backlogAnswers = [a, b]; window.fetchBacklog(); window.fetchBacklog(); }""",
                  [{"status": 200, "body": old, "hold": "older"}, {"status": 200, "body": new}])
    page.wait_for_function("() => !!document.getElementById('backlog-item-902-filament')")
    page.evaluate("() => window.__release('older')")
    page.wait_for_timeout(200)
    rows = page.evaluate("() => Array.from(document.querySelectorAll('.backlog-row')).map(r => r.id)")
    assert rows == ["backlog-item-902-filament"], rows
