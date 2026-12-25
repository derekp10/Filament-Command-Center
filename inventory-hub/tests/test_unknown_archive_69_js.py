"""Group 69.1, the page half: the Unknown list's 📦 Archive lost spools.

Derek, 2026-12-09: once he has looked everywhere he would "0 out the weight so it auto
archives", and "Archive is meant for spools that are used up". The Unknown view
(inv_loc_mgr.js renderList) draws 📦 Archive lost spools… above its cards; it opens a tick
list (inv_lost_archive.js, window.openLostArchive) of the spools filed at Unknown itself,
none ticked; 📦 Archive N… asks one question (window.confirmActivePrint: every ticked spool
as a colour tile, opening on Cancel, its yes armed against a double click), and its yes posts
POST /api/unknown/archive {ids} (the server half: test_unknown_archive_69.py).

Hermetic: the REAL overlay_mount.js, inv_core.js, ui_builder.js, inv_cmd.js (processScan),
inv_loc_mgr.js, inv_lost_archive.js, the help registry and its words (shortcuts_registry.js,
help_texts.js), the real scan accumulator (test_scanner_safe_dialogs_61_js's `page61`) and
the Location window's real markup, in `isolated_page`, so it runs under --offline. `fetch`
answers the write-off route and the view's read in their real shapes.

Pinned: the button only in the Unknown view, only for a spool filed there (never a ghost);
no tick at open, Select all, a spool with no total that can't be ticked; the arrows, Space
and Enter; the question lists every ticked spool, opens on Cancel and takes no double click;
the answer's words toasted and the view read again; a refusal keeps the ticks and says why
on the window; no answer says FCC can't tell; Escape closes only the top window; a scan
closes the window and goes on (its Space ticks nothing), and while the question is up a scan
is held; both close with the Location window; Tab stays inside; the ?s open this help; text
is escaped; contrast. RED on e3b293a7: there is no button and no window. A double press does
what one did (review checklist 2): a pointer's double click on the button or on 📦 Archive
N…, a key's double press on the button, a double Enter on Cancel or on the question's Cancel;
those six RED on 8a9c7a7c.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from conftest import contrast_offenders
from test_scanner_safe_dialogs_61_js import page61  # noqa: F401  (page61: the fixture)

HUB = Path(__file__).resolve().parent.parent
MODULES = HUB / "static" / "js" / "modules"
GLOBAL_CSS = HUB / "static" / "css" / "global.css"
LOC_TEMPLATE = HUB / "templates" / "components" / "modals_loc_mgr.html"

BUTTON = "#manage-contents-list [data-lost-archive-open]"
WINDOW = "#fcc-lost-archive"
ROW = WINDOW + " .fcc-la-row"
ACTIVE = ROW + ".kb-active"
GO = WINDOW + " [data-la-go]"
ALL = WINDOW + " [data-la-all]"
NOTICE = WINDOW + " [data-la-notice]"
QUESTION = "#fcc-lost-archive-confirm"
YES = QUESTION + " .fcc-apc-yes"
NO = QUESTION + " .fcc-apc-no"

# The write-off route and the view's read again, as the server answers them; every other
# request goes to page61's stubs (identify_scan, log_event).
STUBS = r"""() => {
    // The QR library draws a canvas (a CDN's, so not here): each box keeps its text and an
    // empty canvas, with no words of its own for the contrast guard to score.
    window.QRCode = function (el, o) { el.dataset.qrText = o.text; el.appendChild(document.createElement('canvas')); };
    window.QRCode.CorrectLevel = { L: 1 };
    window.__posts = [];
    window.__reads = [];
    window.__toasts = [];
    window.__ticks = 0;
    window.__archive = { status: 200, body: { success: true, archived: [], stayed: [], failed: [], msg: 'Archived.' } };
    window.showToast = (msg, type, ms) => window.__toasts.push({ msg, type, ms });
    const answer = (a) => ({ ok: a.status < 400, status: a.status,
        json: () => (a.badJson ? Promise.reject(new SyntaxError('Unexpected token <'))
                               : Promise.resolve(JSON.parse(JSON.stringify(a.body)))) });
    const plain = window.fetch;
    window.fetch = function (url, opts) {
        const u = String(url);
        if (u.indexOf('/api/unknown/archive') !== -1) {
            window.__posts.push(JSON.parse(opts.body));
            const a = window.__archive;
            if (a.network) return Promise.reject(new TypeError('Failed to fetch'));
            if (a.hold) return new Promise((r) => { window.__release = () => r(answer(a)); });
            return Promise.resolve(answer(a));
        }
        if (u.indexOf('/api/get_contents') !== -1) {
            window.__reads.push(u);
            return Promise.resolve(answer({ status: 200, body: window.__after || [] }));
        }
        return plain(url, opts);
    };
    // A tick that reached the window (a Space or an Enter that ticked a box).
    document.addEventListener('change', (e) => {
        if (e.target && e.target.closest && e.target.closest('#fcc-lost-archive')) window.__ticks += 1;
    }, true);
}"""


def _row(sid, display, grams=600.0, capacity=1000.0, place="LR-MDB-1", slot="2", on="2026-11-01",
         location="UNKNOWN", ghost=False, color="72071C"):
    """A row of /api/get_contents?id=UNKNOWN (spoolman_api's location row)."""
    return {"id": sid, "display": display, "color": color, "color_direction": "longitudinal", "slot": "",
            "location": location, "archived": False, "is_ghost": ghost, "deployed_to": "XL-1" if ghost else None,
            "remaining_weight": grams, "initial_weight": capacity, "capacity": capacity,
            "details": {"lost_from": {"place": place, "slot": slot, "on": on}} if place else {}}


LOST = [
    _row(57, "#57 Prusament PLA (Galaxy Black)", 600.0),
    _row(58, "#58 Sunlu PETG (Orange)", 120.5, place="SHELF-2", slot="", on="2026-11-02", color="FF8800"),
    _row(60, "#60 Elegoo PLA (Gray)", 300.0, place=""),
]
NO_TOTAL = _row(61, "#61 Mystery PLA", None, capacity=None)


@pytest.fixture
def board(page61):
    """page61 with the real global.css, the Location window's markup, the help registry and
    the window's module; returns the page. (Not named `page`: --offline skips that name.)"""
    page = page61
    page.add_style_tag(content=GLOBAL_CSS.read_text(encoding="utf-8"))
    page.evaluate("""(markup) => {
        document.body.insertAdjacentHTML('beforeend',
            '<div id="buffer-zone"></div><div id="buffer-nav-deck"></div>' + markup);
    }""", LOC_TEMPLATE.read_text(encoding="utf-8"))
    for name in ("inv_lost_archive.js", "shortcuts_registry.js", "help_texts.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate(STUBS)
    page.evaluate("""() => {
        document.getElementById('manageModal').classList.add('show');
        state.locationsLoaded = true;
        state.heldSpools = [];
        state.allLocations = [{ LocationID: 'UNKNOWN', Name: 'Unknown', Type: 'Unknown' },
                              { LocationID: 'LR-MDB-2', Name: 'A cart', Type: 'Cart' }];
    }""")
    return page


def show(page, rows, place="UNKNOWN"):
    """The Location window's list view of `place`, drawn from `rows` as the heartbeat draws it."""
    page.evaluate("""([rows, place]) => {
        document.getElementById('manage-loc-id').value = place;
        state.lastLocRenderHash = null;
        window._renderManagePayload(place, rows);
    }""", [rows, place])


def open_window(page, rows=LOST):
    show(page, rows)
    page.locator(BUTTON).click()
    page.wait_for_selector(ROW)


def ticked(page):
    return page.evaluate("""() => Array.from(document.querySelectorAll('#fcc-lost-archive .fcc-la-chk'))
        .filter((c) => c.checked).map((c) => Number(c.value))""")


def text_of(locator):
    """A locator's words, a non-breaking hyphen read as the hyphen it stands for (a tile keeps
    a place id and a date whole with them)."""
    return locator.inner_text().replace("\u2011", "-")


def active(page):
    return page.locator(ACTIVE).get_attribute("data-la-id")


def focused(page):
    return page.evaluate("""() => { const a = document.activeElement;
        return a ? (a.closest('.fcc-la-row') ? 'row:' + a.closest('.fcc-la-row').dataset.laId
                    : (a.matches('[data-la-go]') ? 'go' : (a.matches('.fcc-apc-no') ? 'question-no'
                    : (a.matches('[data-lost-archive-open]') ? 'button' : a.tagName)))) : null; }""")


def ask(page, ids):
    """Tick `ids` by clicking them, then press 📦 Archive N…; returns once the question shows."""
    for sid in ids:
        page.locator(f'{ROW}[data-la-id="{sid}"] .fcc-la-chk').click()
    page.locator(GO).click()
    page.wait_for_selector(QUESTION + " .fcc-apc-panel")


def no_errors(page):
    assert page.evaluate("window.__errors") == []


# --- the button ----------------------------------------------------------------------

def test_the_button_shows_in_the_unknown_view_only(board):
    """Above the cards of the Unknown view, for the spools filed at Unknown itself; another
    place's view, or an Unknown view holding only a spool on a head whose old trail said
    Unknown (a ghost), has none."""
    page = board
    show(page, LOST)
    btn = page.locator(BUTTON)
    assert btn.count() == 1
    assert btn.inner_text().strip() == "📦 Archive lost spools…"
    # Above the first card.
    assert page.evaluate("""() => {
        const list = document.getElementById('manage-contents-list');
        const btn = list.querySelector('[data-lost-archive-open]');
        const card = list.querySelector('[data-spool-id]');
        return !!card && !!(btn.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING);
    }""")
    show(page, [dict(r, location="LR-MDB-2") for r in LOST], place="LR-MDB-2")
    assert page.locator(BUTTON).count() == 0
    show(page, [_row(70, "#70 On a head", ghost=True, location="UNKNOWN")])
    assert page.locator(BUTTON).count() == 0
    show(page, [])
    assert page.locator(BUTTON).count() == 0
    no_errors(page)


def test_the_location_windows_help_has_a_section_while_the_button_shows(board):
    """The Location window's help shows its 📦 section while the button is on screen: the
    section's own `when` finds the real button."""
    page = board
    show(page, LOST)
    found = page.evaluate("""() => {
        const sec = (window.fccHelpFor('location-window').sections || []).find((s) => /Archive lost spools/.test(s.title));
        return !!sec && !!document.querySelector(sec.when) && document.querySelector(sec.when).matches('[data-lost-archive-open]');
    }""")
    assert found


# --- the window ----------------------------------------------------------------------

def test_the_window_lists_the_lost_spools_with_none_ticked(board):
    page = board
    open_window(page)
    rows = page.locator(ROW)
    assert rows.count() == 3
    assert ticked(page) == []
    assert page.locator(GO).is_disabled()
    assert page.locator(GO).inner_text().strip() == "📦 Archive…"
    # The first spool is highlighted and holds the keyboard.
    assert active(page) == "57"
    assert focused(page) == "row:57"
    first = text_of(page.locator(f'{ROW}[data-la-id="57"]'))
    assert "#57 Prusament PLA (Galaxy Black)" in first
    assert "600 g left" in first
    assert "❓ Lost: LR-MDB-1 slot 2, on 2026-11-01" in first
    assert "❓ Lost: SHELF-2, on 2026-11-02" in text_of(page.locator(f'{ROW}[data-la-id="58"]'))
    # The place id and the date are drawn whole (non-breaking hyphens), so a narrow tile
    # never breaks "SHELF-" / "2" or "2026-11-" / "02".
    assert "SHELF\u20112, on 2026\u201111\u201102" in page.locator(f'{ROW}[data-la-id="58"]').inner_text()
    # A spool moved to Unknown by hand has no audit's note.
    assert "❓ At Unknown" in page.locator(f'{ROW}[data-la-id="60"]').inner_text()
    # Its ? is this window's help, and no QR is drawn in it.
    assert page.locator(f'{WINDOW} [data-fcc-help="lost-archive"]').count() == 1
    assert page.locator(f"{WINDOW} [data-qr-text], {WINDOW} canvas").count() == 0
    no_errors(page)


def test_select_all_ticks_every_spool_that_can_be_and_the_button_counts_them(board):
    page = board
    open_window(page, LOST + [NO_TOTAL])
    blocked = page.locator(f'{ROW}[data-la-id="61"]')
    assert blocked.locator(".fcc-la-chk").is_disabled()
    assert "No total on record, so it can't be set to 0 g" in blocked.inner_text()
    page.locator(ALL).click()
    assert ticked(page) == [57, 58, 60]
    assert page.locator(GO).inner_text().strip() == "📦 Archive 3…"
    assert page.locator(GO).is_enabled()
    page.locator(f'{ROW}[data-la-id="58"] .fcc-la-chk').click()
    assert ticked(page) == [57, 60]
    assert page.locator(GO).inner_text().strip() == "📦 Archive 2…"
    assert page.evaluate("(s) => document.querySelector(s).indeterminate", ALL)
    page.locator(ALL).click()
    assert ticked(page) == [57, 58, 60]
    page.locator(ALL).click()
    assert ticked(page) == []
    assert page.locator(GO).is_disabled()
    no_errors(page)


def test_arrows_move_the_highlight_and_space_or_enter_ticks(board):
    """↑ / ↓ move between the spools that can be ticked, wrapping; a person's Space or Enter
    ticks the highlighted one."""
    page = board
    open_window(page, LOST + [NO_TOTAL])
    page.keyboard.press("ArrowDown")
    assert active(page) == "58" and focused(page) == "row:58"
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")          # past #61, which can't be ticked: back to #57
    assert active(page) == "57"
    page.keyboard.press("ArrowUp")
    assert active(page) == "60"
    page.keyboard.press("Space")
    assert ticked(page) == [60]
    page.keyboard.press("ArrowUp")
    page.keyboard.press("Enter")
    assert ticked(page) == [58, 60]
    page.keyboard.press("Enter")
    assert ticked(page) == [60]
    # A click on a row highlights it, and its tick takes the keyboard.
    page.locator(f'{ROW}[data-la-id="57"] .fcc-spool-tile').click()
    assert active(page) == "57" and focused(page) == "row:57"
    assert ticked(page) == [57, 60]
    no_errors(page)


def test_tab_stays_inside_the_window(board):
    page = board
    open_window(page)
    for _ in range(9):
        page.keyboard.press("Tab")
        assert page.evaluate("() => !!document.activeElement.closest('#fcc-lost-archive')")
    for _ in range(9):
        page.keyboard.press("Shift+Tab")
        assert page.evaluate("() => !!document.activeElement.closest('#fcc-lost-archive')")


# --- the question --------------------------------------------------------------------

def test_the_question_lists_every_ticked_spool_and_opens_on_cancel(board):
    page = board
    open_window(page)
    ask(page, [57, 60])
    title = page.locator(QUESTION + " .fcc-apc-title").inner_text()
    assert "Archive 2 lost spools as used up?" in title
    msg = page.locator(QUESTION + " .fcc-apc-msg").inner_text()
    assert "0 g left" in msg and "Unknown" in msg and "weigh it" in msg
    tiles = page.locator(QUESTION + " .fcc-spool-tile")
    assert tiles.count() == 2
    assert "#57 Prusament PLA (Galaxy Black)" in tiles.nth(0).inner_text()
    assert "#60 Elegoo PLA (Gray)" in tiles.nth(1).inner_text()
    assert page.locator(YES).inner_text().strip() == "Archive them"
    page.wait_for_function("() => document.activeElement && document.activeElement.matches('#fcc-lost-archive-confirm .fcc-apc-no')")
    # Its ? is this window's help too.
    assert page.locator(f'{QUESTION} [data-fcc-help="lost-archive"]').count() == 1
    # Enter on Cancel cancels: nothing is sent, and the window and its ticks stay.
    page.keyboard.press("Enter")
    page.wait_for_selector(QUESTION, state="detached")
    assert page.evaluate("window.__posts") == []
    assert ticked(page) == [57, 60]
    assert focused(page) == "go"
    no_errors(page)


def test_one_spools_question_names_it(board):
    page = board
    open_window(page)
    ask(page, [58])
    assert "Archive #58 as used up?" in page.locator(QUESTION + " .fcc-apc-title").inner_text()
    assert page.locator(YES).inner_text().strip() == "Archive it"


def test_a_double_click_cant_answer_the_question(board):
    """The yes takes no click for 700 ms after the question opens (Group 62.3), so the second
    click of a double click on 📦 Archive N… archives nothing."""
    page = board
    open_window(page)
    page.evaluate("() => { delete window.fccQuestionArmMs; }")
    ask(page, [57])
    page.locator(YES).click()
    assert page.evaluate("window.__posts") == []
    assert page.locator(QUESTION).count() == 1
    page.wait_for_timeout(800)
    page.locator(YES).click()
    page.wait_for_function("() => window.__posts.length === 1")


# --- a double press (review checklist 2: the second press lands on what the first brought) --

def _centre(page, selector):
    box = page.locator(selector).first.bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def _lay_at(page, selector, x, y):
    """Lays `selector` (position: fixed) with its centre on (x, y), as the double-click sweep
    lays a door's button where its question's answer opens (test_double_click_questions_62_3_e2e),
    and checks a press there reaches it."""
    assert page.evaluate("""([sel, x, y]) => {
        const el = document.querySelector(sel);
        for (const [k, v] of [['position', 'fixed'], ['z-index', '5'], ['margin', '0'], ['left', '0px'], ['top', '0px']]) {
            el.style.setProperty(k, v, 'important');
        }
        for (let i = 0; i < 3; i++) {          // a transformed ancestor moves a fixed box: measure, shift
            const r = el.getBoundingClientRect();
            el.style.setProperty('left', (parseFloat(el.style.left) + x - (r.left + r.width / 2)) + 'px', 'important');
            el.style.setProperty('top', (parseFloat(el.style.top) + y - (r.top + r.height / 2)) + 'px', 'important');
        }
        const hit = document.elementFromPoint(x, y);
        return !!hit && (hit === el || el.contains(hit));
    }""", [selector, x, y])


def _double_click(page, x, y, gap_ms=200):
    """A person's double click at (x, y), its second press `gap_ms` after the first: what
    the first press opened has settled by then (a question lays itself out a frame after it
    opens, so a faster pair can land beside the button it means to reach), and a double
    click's second press starts under 700 ms after its first (Group 58's rule). The second
    is one press, its `detail` 2: Playwright's click_count=2 is a whole double click, two
    presses of its own."""
    page.mouse.click(x, y)
    page.wait_for_timeout(gap_ms)
    page.mouse.move(x, y)
    page.mouse.down(click_count=2)
    page.mouse.up(click_count=2)


def test_a_double_click_on_the_button_presses_nothing_in_the_window(board):
    """The window opens over the button: the second click of a double click on 📦 Archive lost
    spools… landed on the row under the pointer and ticked it (or on Select all, ✕ or Cancel).
    The opening press shields the next one (window.fccShieldNextPress)."""
    page = board
    open_window(page)
    x, y = _centre(page, f'{ROW}[data-la-id="57"] .fcc-spool-tile')
    page.keyboard.press("Escape")
    page.wait_for_selector(WINDOW, state="detached")
    page.wait_for_timeout(800)
    _lay_at(page, BUTTON, x, y)
    _double_click(page, x, y)
    page.wait_for_selector(ROW)
    page.wait_for_timeout(150)
    assert ticked(page) == [] and page.evaluate("window.__ticks") == 0
    assert page.locator(WINDOW).count() == 1
    # A click there a moment later is a person's: it ticks.
    page.wait_for_timeout(800)
    page.mouse.click(x, y)
    assert ticked(page) == [57]
    no_errors(page)


@pytest.mark.parametrize("key", ["Enter", "Space"])
def test_a_double_press_of_a_key_on_the_button_ticks_nothing(board, key):
    """The window gives the first spool the keyboard as it opens, so the second press of a
    double Enter or Space on 📦 Archive lost spools… ticked it."""
    page = board
    show(page, LOST)
    page.locator(BUTTON).focus()
    page.keyboard.press(key)
    page.keyboard.press(key)
    page.wait_for_selector(ROW)
    page.wait_for_timeout(150)
    assert ticked(page) == [] and page.evaluate("window.__ticks") == 0
    assert focused(page) == "row:57"
    page.wait_for_timeout(800)          # a moment only: the next press is a person's
    page.keyboard.press(key)
    assert ticked(page) == [57]
    no_errors(page)


def test_a_double_enter_on_cancel_closes_the_window_once(board):
    """Cancel gives the keyboard back to 📦 Archive lost spools…, so the second Enter of a
    double Enter on Cancel opened the window again."""
    page = board
    open_window(page)
    page.wait_for_timeout(800)          # past the opening click's shield
    page.locator(WINDOW + " [data-la-cancel]").focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    assert page.locator(WINDOW).count() == 0
    assert focused(page) == "button"
    page.wait_for_timeout(800)
    page.keyboard.press("Enter")        # a moment later it opens again
    page.wait_for_selector(ROW)
    no_errors(page)


def test_a_double_enter_on_the_questions_cancel_asks_once(board):
    """The question's Cancel gives the keyboard back to 📦 Archive N…, so the second Enter of
    a double Enter on Cancel asked the question again."""
    page = board
    open_window(page)
    ask(page, [57])
    page.wait_for_function("() => document.activeElement && document.activeElement.matches('#fcc-lost-archive-confirm .fcc-apc-no')")
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    assert page.locator(QUESTION).count() == 0
    assert focused(page) == "go"
    assert ticked(page) == [57] and page.evaluate("window.__posts") == []
    page.wait_for_timeout(800)
    page.keyboard.press("Enter")        # a moment later it asks again
    page.wait_for_selector(QUESTION + " .fcc-apc-panel")
    no_errors(page)


def test_a_double_click_on_archive_presses_nothing_in_the_question(board):
    """The question opens over the window, and its Cancel takes a click at once: the second
    click of a double click on 📦 Archive N…, landing on it, took the question away."""
    page = board
    open_window(page)
    ask(page, [57])
    x, y = _centre(page, NO)
    page.keyboard.press("Escape")
    page.wait_for_selector(QUESTION, state="detached")
    page.wait_for_timeout(800)
    _lay_at(page, GO, x, y)
    _double_click(page, x, y)
    page.wait_for_selector(QUESTION + " .fcc-apc-panel")
    page.wait_for_timeout(200)
    assert page.locator(QUESTION).count() == 1
    assert page.evaluate("window.__posts") == []
    no_errors(page)


# --- the answer ----------------------------------------------------------------------

def test_yes_sends_the_ticked_spools_toasts_the_answer_and_reads_the_list_again(board):
    page = board
    page.evaluate("""() => { window.__archive = { status: 200, body: {
        success: true, archived: [{ id: 57, grams: 600 }, { id: 60, grams: 300 }], stayed: [], failed: [],
        msg: 'Archived #57 and #60 at ❓ Unknown as used up: weigh one to bring it back.' } }; }""")
    open_window(page)
    ask(page, [57, 60])
    page.locator(YES).click()
    page.wait_for_selector(WINDOW, state="detached")
    assert page.evaluate("window.__posts") == [{"ids": [57, 60]}]
    assert page.evaluate("window.__toasts")[-1] == {
        "msg": "Archived #57 and #60 at ❓ Unknown as used up: weigh one to bring it back.", "type": "success", "ms": 4000}
    page.wait_for_function("() => window.__reads.some((u) => u.indexOf('id=UNKNOWN') !== -1)")
    no_errors(page)


def test_a_spool_left_alone_is_a_warning_toast(board):
    page = board
    page.evaluate("""() => { window.__archive = { status: 200, body: {
        success: true, archived: [{ id: 57, grams: 600 }], stayed: [{ id: 58, why: 'now at SHELF-2' }], failed: [],
        msg: 'Archived #57 at ❓ Unknown as used up: weigh it to bring it back. Left #58 alone: now at SHELF-2.' } }; }""")
    open_window(page)
    ask(page, [57, 58])
    page.locator(YES).click()
    page.wait_for_selector(WINDOW, state="detached")
    toast = page.evaluate("window.__toasts")[-1]
    assert toast["type"] == "warning" and toast["ms"] == 7000 and "Left #58 alone" in toast["msg"]


def test_a_refusal_keeps_the_ticks_and_says_why_on_the_window(board):
    """Refused before anything was read (an audit runs): the window stays, its ticks kept, and
    says why on its own line, since its toast is under it."""
    page = board
    words = "Archiving lost spools is off while an audit is running. Finish or cancel the audit first."
    page.evaluate("(w) => { window.__archive = { status: 200, body: { success: false, msg: w } }; }", words)
    open_window(page)
    ask(page, [57, 58])
    page.locator(YES).click()
    page.wait_for_function("(s) => { const n = document.querySelector(s); return n && !n.hidden; }", arg=NOTICE)
    assert page.locator(NOTICE).inner_text().strip() == words
    assert ticked(page) == [57, 58]
    assert page.locator(GO).is_enabled()
    assert page.evaluate("window.__toasts")[-1] == {"msg": words, "type": "warning", "ms": 7000}
    assert page.evaluate("window.__reads") == []
    no_errors(page)


@pytest.mark.parametrize("answer, said", [
    ({"network": True}, "FCC didn't answer"),
    ({"status": 502, "badJson": True}, "FCC's answer couldn't be read"),
])
def test_no_answer_says_fcc_cant_tell_and_reads_the_list_again(board, answer, said):
    page = board
    page.evaluate("(a) => { window.__archive = a; }", answer)
    open_window(page)
    ask(page, [57])
    page.locator(YES).click()
    page.wait_for_selector(WINDOW, state="detached")
    toast = page.evaluate("window.__toasts")[-1]
    assert toast["type"] == "warning" and toast["ms"] == 7000
    assert said in toast["msg"] and "can't tell whether those spools were archived" in toast["msg"]
    page.wait_for_function("() => window.__reads.length >= 1")
    page.wait_for_function("() => window.__logs.some((l) => /Archive lost spools/.test(l) && /#57/.test(l))")


def test_while_the_answer_is_out_the_window_takes_no_second_press(board):
    page = board
    page.evaluate("() => { window.__archive = { hold: true, status: 200, body: { success: true, archived: [{ id: 57, grams: 600 }], stayed: [], failed: [], msg: 'Archived #57.' } }; }")
    open_window(page)
    ask(page, [57])
    page.locator(YES).click()
    page.wait_for_function("(s) => { const n = document.querySelector(s); return n && !n.hidden; }", arg=NOTICE)
    assert "Archiving #57…" in page.locator(NOTICE).inner_text()
    assert page.locator(GO).is_disabled()
    assert page.locator(f"{ROW} .fcc-la-chk:not([disabled])").count() == 0
    page.evaluate("() => window.__release()")
    page.wait_for_selector(WINDOW, state="detached")
    assert len(page.evaluate("window.__posts")) == 1


# --- Escape, scans, the Location window ----------------------------------------------

def test_escape_closes_only_the_window_on_top(board):
    page = board
    open_window(page)
    ask(page, [57])
    page.wait_for_function("() => document.activeElement && document.activeElement.matches('.fcc-apc-no')")
    page.keyboard.press("Escape")
    page.wait_for_selector(QUESTION, state="detached")
    assert page.locator(WINDOW).count() == 1
    page.keyboard.press("Escape")
    page.wait_for_selector(WINDOW, state="detached")
    assert page.evaluate("() => document.getElementById('manageModal').classList.contains('show')")
    assert focused(page) == "button"
    assert page.evaluate("window.__posts") == []


def test_a_scan_closes_the_window_and_goes_on_and_its_space_ticks_nothing(board):
    """The window takes no scan: processScan closes it and the scan goes on, its answer on top.
    A label holding a Space, read with the keyboard on a tick, ticks nothing."""
    page = board
    open_window(page)
    assert focused(page) == "row:57"
    page.keyboard.type("LOC:Bin 2", delay=0)
    page.keyboard.press("Enter")
    page.wait_for_selector(WINDOW, state="detached")
    page.wait_for_function("() => window.__ids.some((r) => r.text === 'LOC:Bin 2')")
    assert page.evaluate("window.__ticks") == 0
    assert page.evaluate("window.__posts") == []


def test_while_the_question_is_up_a_scan_is_held(board):
    page = board
    open_window(page)
    ask(page, [57])
    page.wait_for_function("() => document.activeElement && document.activeElement.matches('.fcc-apc-no')")
    page.keyboard.type("ID:58", delay=0)
    page.keyboard.press("Enter")
    page.wait_for_function("(s) => { const l = document.querySelector(s + ' .fcc-apc-status'); return l && l.style.display !== 'none'; }",
                           arg=QUESTION)
    assert page.locator(QUESTION).count() == 1 and page.locator(WINDOW).count() == 1
    assert not page.evaluate("window.__ids.some((r) => r.text === 'ID:58')")
    assert page.evaluate("window.__posts") == []


@pytest.mark.parametrize("which", ["its own QR", "a bare CMD:CANCEL"])
def test_a_second_read_of_the_cancel_that_closed_the_question_keeps_the_window(board, which):
    """The review of Group 69, D3: a scanner reads its QR twice. The first read of the
    question's Cancel QR (or of a printed CMD:CANCEL) cancels the question, ticks kept; the
    second, the question gone, closed the window and every tick with it. Within 1.5 s it
    is that second read and is ignored, said on the window's line; the ticks stay."""
    page = board
    open_window(page)
    ask(page, [57, 58])
    sid = page.evaluate("(q) => document.querySelector(q + ' [id$=\"-no-qr\"]').id.replace(/-no-qr$/, '')",
                        QUESTION)
    text = f"CMD:CANCEL:{sid}" if which == "its own QR" else "CMD:CANCEL"
    page.keyboard.type(text, delay=0)
    page.keyboard.press("Enter")
    page.wait_for_selector(QUESTION, state="detached")
    assert ticked(page) == [57, 58]
    page.keyboard.type(text, delay=0)
    page.keyboard.press("Enter")
    page.wait_for_function("() => { const l = document.querySelector('#fcc-lost-archive [data-la-notice]');"
                           " return l && !l.hidden; }")
    assert page.locator(WINDOW).count() == 1, "the second read closed the window"
    assert ticked(page) == [57, 58]
    assert "second read" in text_of(page.locator("#fcc-lost-archive [data-la-notice]")).lower()
    assert page.evaluate("window.__posts") == []
    no_errors(page)


def test_a_cancel_read_well_after_closes_the_window_as_any_scan(board):
    """Past 1.5 s a CMD:CANCEL is meant: it closes the window, as any scan does."""
    page = board
    open_window(page)
    ask(page, [57])
    page.keyboard.type("CMD:CANCEL", delay=0)
    page.keyboard.press("Enter")
    page.wait_for_selector(QUESTION, state="detached")
    page.wait_for_timeout(1700)
    page.keyboard.type("CMD:CANCEL", delay=0)
    page.keyboard.press("Enter")
    page.wait_for_selector(WINDOW, state="detached")
    no_errors(page)


def test_the_window_and_its_question_close_with_the_location_window(board):
    page = board
    open_window(page)
    ask(page, [57])
    page.evaluate("""() => {
        const m = document.getElementById('manageModal');
        m.classList.remove('show');
        m.dispatchEvent(new Event('hidden.bs.modal'));
    }""")
    page.wait_for_selector(QUESTION, state="detached")
    page.wait_for_selector(WINDOW, state="detached")
    assert page.evaluate("window.__posts") == []


def test_a_bootstrap_window_opened_meanwhile_closes_it(board):
    page = board
    open_window(page)
    page.evaluate("() => document.dispatchEvent(new Event('show.bs.modal'))")
    page.wait_for_selector(WINDOW, state="detached")


# --- words and looks -----------------------------------------------------------------

def test_a_spools_words_are_text_in_the_window_and_the_question(board):
    page = board
    odd = _row(59, "#59 Robin's <b>Egg</b> & Blue", 250.0, place="SHELF-<i>2</i>")
    open_window(page, [odd])
    row = page.locator(f'{ROW}[data-la-id="59"]')
    assert "#59 Robin's <b>Egg</b> & Blue" in row.inner_text()
    assert "SHELF-<i>2</i>" in text_of(row)
    assert page.locator(f"{WINDOW} b, {WINDOW} i").count() == 0
    ask(page, [59])
    assert page.locator(f"{QUESTION} b, {QUESTION} i").count() == 0
    assert "#59 Robin's <b>Egg</b> & Blue" in page.locator(QUESTION + " .fcc-spool-tile").inner_text()


def test_the_window_and_its_question_are_readable(board):
    """Light text on the dark panel, the tiles' words included, in the window, a ticked row,
    its notice and its question (the contrast guard's helpers; the real dashboard's twin is
    test_contrast_guard.py's case, which needs the container)."""
    page = board
    page.evaluate("() => { window.__archive = { status: 200, body: { success: false, msg: 'Archiving lost spools is off while an audit is running.' } }; }")
    open_window(page, LOST + [NO_TOTAL])
    page.locator(f'{ROW}[data-la-id="58"] .fcc-la-chk').click()
    panel = page.locator(WINDOW + " .fcc-la-panel")
    # The scoring reaches the tiles' words (min_ratio=100 flags every text it scores).
    scored = {o.get("text", "")[:20] for o in contrast_offenders(panel, min_ratio=100)}
    assert any("#57" in t for t in scored) and any("Select all" in t for t in scored)
    assert contrast_offenders(panel) == []
    ask(page, [57])
    assert contrast_offenders(page.locator(QUESTION + " .fcc-apc-panel")) == []
    page.locator(YES).click()
    page.wait_for_function("(s) => { const n = document.querySelector(s); return n && !n.hidden; }", arg=NOTICE)
    assert contrast_offenders(panel) == []
