"""Group 72's question on a real page: the real overlay_mount.js, inv_core.js, ui_builder.js,
slot_picker.js, inv_cmd.js and global.css in `isolated_page` (no route to any network), its
move's answers made up. Its words and its answers through FCC are test_print_change_question_72_js.py's.

What only a browser can say: Derek's color tiles side by side (his pick of 2026-12-27), one above
the other on a phone; a swatch on its number's own line; nothing cut or past the window; the
keyboard on Not sure; a double click that answers nothing; the move's toasts, which would run out
unseen under the question; and the picker loop, whose next picker opens in the same breath.
"""
from __future__ import annotations

import conftest
import pytest

from print_queue_page_harness import BOOTSTRAP_STAND_IN, GLOBAL_CSS, HUB
from test_print_change_question_72_js import _change
from test_slow_scan_confirms_js import MODULES

SCRIPTS = ("overlay_mount.js", "shortcuts_registry.js", "help_texts.js", "inv_core.js", "ui_builder.js", "slot_picker.js",
           "inv_cmd.js")
STUBS = r"""
window.__posts = []; window.__answers = {};
window.fetch = (url, opts) => {
    const u = String(url), body = opts && opts.body ? JSON.parse(opts.body) : null;
    if (opts && opts.method && opts.method !== 'GET') window.__posts.push([u, body]);
    const key = Object.keys(window.__answers).find((k) => u.startsWith(k));
    let a = key ? window.__answers[key] : {};
    if (typeof a === 'function') a = a(body);
    const text = JSON.stringify(a);
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(JSON.parse(text)), text: () => Promise.resolve(text) });
};
window.__si = window.setInterval; window.setInterval = () => 0;
"""
Q = "#fcc-print-change-question"
SAID = {"success": True, "recorded": "came_off", "msg": "x", "spools": _change()["spools"],
        "short": "HEAD-1: #42 came off at ~42% of job 1142, and #229 prints from there."}


def _help_window():
    """The help window's own markup, out of the dashboard's."""
    src = (HUB / "templates" / "dashboard.html").read_text(encoding="utf-8")
    start = src.index('<div id="fcc-shortcuts-overlay-backdrop"')
    return src[start:src.index('id="fcc-shortcuts-foot"', start)] + "></div></div>"


# The QR library is not there: its codes' room is, as on the page.
STYLE = (BOOTSTRAP_STAND_IN + ".btn-warning{background-color:#ffc107;border-color:#ffc107;color:#000}"
         ".position-fixed{position:fixed}.fcc-qr-card > div{width:78px;height:78px;box-sizing:border-box}")


@pytest.fixture
def apage(isolated_page):
    page = isolated_page
    page.set_content(f"<!doctype html><html><head><meta charset='utf-8'><style>{STYLE}</style></head>"
                     f"<body><div id='toast-container'></div>{_help_window()}</body></html>")
    page.add_style_tag(content=GLOBAL_CSS.read_text(encoding="utf-8"))
    page.add_script_tag(content=STUBS)
    for name in SCRIPTS:
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate("(said) => { window.setInterval = window.__si; delete window.fccQuestionArmMs;"
                  " window.__answers['/api/print_change'] = said; }", SAID)
    page.set_viewport_size({"width": 1600, "height": 1300})
    return page


def _ask(page, *changes):
    page.evaluate("(cs) => { window.askPrintChange({ print_changes: cs }); }", list(changes) or [_change()])
    page.wait_for_selector(Q)


def _answers(page):
    return [b["answer"] for u, b in page.evaluate("() => window.__posts") if u == "/api/print_change"]


def _boxes(page, sel):
    return page.evaluate("(s) => Array.from(document.querySelectorAll(s)).map((e) => { const r = e.getBoundingClientRect();"
                         " return { x: r.x, y: r.y, w: r.width, h: r.height, right: r.right, bottom: r.bottom }; })", sel)


LONG = {"42": {"id": 42, "name": "Another Maker PETG (Transparent Orange Glow, second batch)",
               "display": "#42 [Legacy: 107] Another Maker PETG (Transparent Orange Glow, second batch)",
               "color": "ff8c1a,ffd27a", "color_direction": "coaxial", "grams": 38.0},
        "229": {"id": 229, "name": "Another Maker PETG (Transparent Orange Glow)",
                "display": "#229 Another Maker PETG (Transparent Orange Glow)", "color": "ff8c1a", "grams": 675.0}}
SIZES = [(1600, 1300, 1), (1366, 620, 1), (1600, 1300, 1.35), (390, 844, 1), (390, 844, 1.35), (844, 390, 1)]


@pytest.mark.parametrize("w,h,text", SIZES, ids=[f"{w}x{h}@{t}" for w, h, t in SIZES])
@pytest.mark.parametrize("spools", ["short names", "long names"])
def test_nothing_is_cut_and_the_tiles_stand_as_derek_picked(apage, w, h, text, spools):
    apage.set_viewport_size({"width": w, "height": h})
    apage.evaluate("(t) => { document.documentElement.style.fontSize = `${16 * t}px`; }", text)
    _ask(apage, _change(spools=LONG) if spools == "long names" else _change())
    panel = _boxes(apage, Q + " .fcc-apc-panel")[0]
    assert panel["x"] >= 0 and panel["right"] <= w, panel
    tiles = _boxes(apage, Q + " .fcc-spool-tile")
    assert len(tiles) == 2
    if w == 390:
        assert tiles[1]["y"] >= tiles[0]["bottom"] and abs(tiles[0]["x"] - tiles[1]["x"]) < 1, tiles
    else:
        assert abs(tiles[0]["y"] - tiles[1]["y"]) < 1 and tiles[1]["x"] >= tiles[0]["right"], tiles
    cut = apage.evaluate("""(q) => Array.from(document.querySelectorAll(q + ' .fcc-apc-panel *'))
        .filter((e) => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).display !== 'inline' && e.clientWidth)
        .map((e) => [e.className, e.textContent.trim().slice(0, 60), e.clientWidth, e.scrollWidth])""", Q)
    assert cut == [], cut
    out = [b for b in _boxes(apage, Q + " .fcc-apc-panel button, " + Q + " .fcc-confirm-qr-cell")
           if b["x"] < panel["x"] or b["right"] > panel["right"] + 0.5]
    assert out == [], out
    # A swatch never stands on another line than its number.
    apart = apage.evaluate("""(q) => Array.from(document.querySelectorAll(q + ' .fcc-spool-ref .fcc-keep-whole'))
        .map((e) => e.getClientRects().length)""", Q)
    assert len(apart) == 5 and set(apart) == {1}, apart      # the words name three, the yes and the store one each
    assert conftest.contrast_offenders(apage.locator(Q + " .fcc-apc-panel")) == []
    # Its last word is reached: the whole question is on the page, or scrolls.
    apage.locator(Q + " .fcc-apc-hint").scroll_into_view_if_needed()
    hint = _boxes(apage, Q + " .fcc-apc-hint")[0]
    assert 0 <= hint["y"] and hint["bottom"] <= h + 1, hint


def test_the_keyboard_opens_on_not_sure_and_walks_the_three_answers(apage):
    _ask(apage)
    on = lambda: apage.evaluate("() => (document.activeElement.className.match(/fcc-apc-(yes|store|no)/) || [''])[0]")
    hint = lambda: apage.locator(Q + " .fcc-apc-hint").inner_text()
    seen = [(on(), hint())]
    for key in ("ArrowRight", "ArrowRight", "ArrowRight"):
        apage.keyboard.press(key)
        seen.append((on(), hint()))
    assert seen == [("fcc-apc-no", "Enter or Esc leaves it for the print's review"),
                    ("fcc-apc-yes", "Enter says it came off · Esc leaves it for the print's review"),
                    ("fcc-apc-store", "Enter says FCC had it wrong · Esc leaves it for the print's review"),
                    ("fcc-apc-no", "Enter or Esc leaves it for the print's review")], seen
    apage.keyboard.press("ArrowRight")
    apage.keyboard.press("Enter")
    apage.wait_for_selector(Q, state="detached")
    assert _answers(apage) == ["came_off"]


@pytest.mark.parametrize("sel,at_once", [(".fcc-apc-yes", False), (".fcc-apc-store", False), (".fcc-apc-no", True)])
def test_the_second_click_of_the_move_answers_nothing(apage, sel, at_once):
    """The button that made the move can lie under the question's own: its second click, inside
    700 ms, records nothing. Not sure, which records nothing, takes it."""
    apage.evaluate("() => { const base = Date.now(); window.__T = 0; Date.now = () => base + window.__T; }")
    _ask(apage)
    apage.locator(f"{Q} {sel}").click()
    assert (_answers(apage) == ["not_sure"]) if at_once else (_answers(apage) == [] and apage.locator(Q).count() == 1)
    if not at_once:
        apage.evaluate("() => { window.__T = 750; }")
        apage.locator(f"{Q} {sel}").click()
        apage.wait_for_selector(Q, state="detached")
        assert _answers(apage) == [{".fcc-apc-yes": "came_off", ".fcc-apc-store": "out_of_date"}[sel]]


TOASTS = """() => Array.from(document.querySelectorAll('#toast-container .toast-msg'))
    .filter((t) => t.style.opacity !== '0').map((t) => t.innerText.replace(/\\s+/g, ' ').trim())"""


def test_the_moves_toasts_wait_for_the_answer(apage):
    """They stand under the question for 4 to 7 seconds, unread. Taken off as it opens, they are
    said again after it, each for its whole time, with the answer's own under them."""
    apage.evaluate("""() => { showToast('✅ Loaded #229 into DRYBOX-1:1', 'success', 4000, { 229: { name: 'Acme PETG (White)', color: 'ffffff' } });
        showToast('⚠️ #42 is still in DRYBOX-1', 'warning', 7000); }""")
    _ask(apage)
    assert apage.evaluate(TOASTS) == []
    apage.wait_for_timeout(600)
    apage.keyboard.press("Enter")
    apage.wait_for_function("() => document.querySelectorAll('#toast-container .toast-msg').length === 3")
    assert apage.evaluate(TOASTS) == ["✅ Loaded #229 Acme PETG (White) into DRYBOX-1:1", "⚠️ #42 is still in DRYBOX-1",
                                      "🔁 HEAD-1: #42 Acme PETG (White) came off at ~42% of job 1142, and "
                                      "#229 Acme PETG (Black) prints from there."]
    assert apage.evaluate("() => Array.from(document.querySelectorAll('#toast-container .toast-msg')).map((t) => t._fccSaid[2])"
                          ) == [4000, 7000, 4000]


def test_two_changes_say_the_toasts_once(apage):
    apage.evaluate("() => showToast('✅ Loaded #229 into DRYBOX-1:1', 'success', 4000)")
    _ask(apage, _change("a"), _change("b", toolhead="HEAD-2"))
    apage.keyboard.press("Escape")
    apage.wait_for_function("(q) => (document.querySelector(q + ' .fcc-apc-title') || {}).textContent === '🔁 HEAD-2 changed mid-print'", arg=Q)
    assert apage.evaluate(TOASTS) == []
    apage.keyboard.press("Escape")
    apage.wait_for_function("() => document.querySelectorAll('#toast-container .toast-msg').length === 3")
    said = apage.evaluate(TOASTS)
    assert said[0].startswith("✅ Loaded #229") and all(s.startswith("🔁 HEAD-1") for s in said[1:]), said


def test_a_name_in_a_toast_is_only_text(apage):
    apage.evaluate("""() => showToast('✋ #42 → <i>your</i> buffer', 'info', 4000,
        { 42: { name: '<img src=x onerror="window.__hacked = 1">', color: '"><b>x</b>' } })""")
    assert apage.locator("#toast-container .toast-msg").inner_text().replace("\n", "") \
        == '✋ #42 <img src=x onerror="window.__hacked = 1"> → <i>your</i> buffer'
    assert apage.evaluate("() => [document.querySelectorAll('#toast-container img, #toast-container i, #toast-container b').length,"
                          " window.__hacked || 0]") == [0, 0]


def test_its_help_opens_and_answers_nothing(apage):
    _ask(apage)
    btn = apage.locator(Q + " [data-fcc-help]")
    assert btn.get_attribute("data-fcc-help") == "print-change-question"
    btn.click()
    help_view = apage.locator("#fcc-help-view")
    help_view.wait_for()
    assert "HEAD-1's grams between the two there" in help_view.inner_text()
    apage.keyboard.press("Escape")
    help_view.wait_for(state="hidden")
    assert apage.locator(Q).count() == 1 and _answers(apage) == []
    apage.keyboard.press("Escape")
    apage.wait_for_selector(Q, state="detached")
    assert _answers(apage) == ["not_sure"]


def test_it_asks_after_the_picker_loops_last_spool(apage):
    """A box's label with two spools in the buffer: the first goes onto a toolhead that prints,
    and the second's picker opens in the same breath as its answer. The question comes once both
    are placed, never under or over a picker. (The picker's window is stood in for.)"""
    apage.evaluate("""(change) => {
        window.__order = [];
        state.heldSpools = [{ id: 57, display: '#57' }, { id: 58, display: '#58' }];
        const asked = () => !!document.querySelector('#fcc-print-change-question');
        window.openSlotPicker = ({ location, spool }) => { window.__order.push([`picker for ${spool}`, asked()]);
            return new Promise((r) => setTimeout(() => { window.__order.push([`picked for ${spool}`, asked()]);
                r({ kind: 'slot', box: location, slot: spool === 57 ? '1' : '2', send: { slot: '1' }, expected_feed: '' }); }, 700)); };
        window.__answers['/api/smart_move'] = (body) => Object.assign({ status: 'success', failures: {} },
            body.spools[0] === 57 ? { print_changes: [change] } : {});
        window._placeBufferWithPicker('DRYBOX-1');
    }""", _change())
    apage.wait_for_selector(Q)
    assert apage.evaluate("() => window.__order") == [["picker for 57", False], ["picked for 57", False],
                                                      ["picker for 58", False], ["picked for 58", False]]
    moves = [b["spools"] for u, b in apage.evaluate("() => window.__posts") if u == "/api/smart_move"]
    assert moves == [[57], [58]] and apage.evaluate("() => state.heldSpools") == []
