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
    return Promise.resolve(a).then((said) => { const text = JSON.stringify(said);
        return { ok: true, status: 200, json: () => Promise.resolve(JSON.parse(text)), text: () => Promise.resolve(text) }; });
};
// The page's clock, which a test can move on: __T milliseconds ahead of the real one.
(() => { const now = Date.now.bind(Date); window.__T = 0; Date.now = () => now() + window.__T; })();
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


def _later(page, ms=750):
    """The page's clock moved on: past a double click's time, for which only a scan answers it."""
    page.evaluate("(ms) => { window.__T += ms; }", ms)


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
    _later(apage)
    apage.keyboard.press("Enter")
    apage.wait_for_selector(Q, state="detached")
    assert _answers(apage) == ["came_off"]


@pytest.mark.parametrize("sel,says", [(".fcc-apc-yes", "came_off"), (".fcc-apc-store", "out_of_date"), (".fcc-apc-no", "not_sure")])
def test_the_second_click_of_the_move_answers_nothing(apage, sel, says):
    """The tile that made the move can lie under one of the question's buttons: its second click,
    inside 700 ms, answers nothing, Not sure included (the question can't be asked again)."""
    apage.evaluate("() => { const at = Date.now(); window.__T = 0; Date.now = () => at + window.__T; }")
    _ask(apage)
    for _ in range(2):
        apage.locator(f"{Q} {sel}").click()
    assert _answers(apage) == [] and apage.locator(Q).count() == 1
    _later(apage)
    apage.locator(f"{Q} {sel}").click()
    apage.wait_for_selector(Q, state="detached")
    assert _answers(apage) == [says]


@pytest.mark.parametrize("key,sel", [("Enter", ".fcc-apc-no"), ("Enter", ".fcc-apc-yes"), ("Escape", ".fcc-apc-no"),
                                     (" ", ".fcc-apc-no")])
def test_a_key_meant_for_what_it_opened_over_answers_nothing(apage, key, sel):
    """The Enter that ends a number typed as it opened, the second of a double Enter on the move's
    own confirm, or a double Escape: "Not sure" was said unread. A scan, which nobody presses
    twice by accident, still answers it at once."""
    apage.evaluate("() => { const at = Date.now(); window.__T = 0; Date.now = () => at + window.__T; }")
    _ask(apage)
    apage.locator(f"{Q} {sel}").focus()
    apage.keyboard.press(key)
    assert _answers(apage) == [] and apage.locator(Q).count() == 1
    apage.evaluate("() => processScan('CMD:CANCEL', 'barcode')")
    apage.wait_for_selector(Q, state="detached")
    assert _answers(apage) == ["not_sure"]


def test_an_escape_held_down_answers_nothing(apage):
    """It closed the window the question opened over: its repeats never answer it."""
    _ask(apage)
    apage.keyboard.down("Escape")
    _later(apage)
    apage.keyboard.down("Escape")
    apage.keyboard.down("Escape")
    assert _answers(apage) == [] and apage.locator(Q).count() == 1
    apage.keyboard.up("Escape")
    apage.keyboard.press("Escape")
    apage.wait_for_selector(Q, state="detached")
    assert _answers(apage) == ["not_sure"]


BOX = """([cls, was]) => { const d = document.createElement('div');
    d.innerHTML = '<input id="under" type="text"><button type="button" id="under-btn">Go</button>';
    document.body.appendChild(d);
    window.__pressed = 0; document.getElementById('under-btn').onclick = () => { window.__pressed += 1; };
    const el = document.getElementById(was || 'under'); if (cls) el.className = cls; el.focus(); }"""
TYPED = "() => document.getElementById('under').value"
FOCUS = "() => document.activeElement.id || document.activeElement.tagName"


@pytest.mark.parametrize("by", ["a click", "Enter", "Escape", "its code", "a click, its help read first",
                                "the printing question"])
def test_the_keyboard_goes_back_to_the_box_it_was_in(apage, by):
    """A slot scanned with the cursor in a weight's box, at a run-out: after the answer the page had
    the keyboard, and the weight typed next went out as a scan."""
    apage.evaluate(BOX, ["", ""])
    if by == "the printing question":        # the older yes / no: the same way, since it is the same window
        apage.evaluate("""() => window.confirmActivePrint({ activePrint: { printer_name: 'XL', state: 'PRINTING', toolhead: 'XL-1' },
            onConfirm() {}, onCancel() {} })""")
        apage.wait_for_selector(".fcc-apc-no")
        apage.keyboard.press("Escape")
    else:
        _ask(apage)
        if "help" in by:                     # the list its ? opens hands the keyboard back, and is hidden then
            apage.locator(Q + " [data-fcc-help]").click()
            apage.locator("#fcc-help-view").wait_for()
            apage.keyboard.press("Escape")
            apage.locator("#fcc-help-view").wait_for(state="hidden")
        _later(apage)
        if by.startswith("a click"):
            apage.locator(Q + " .fcc-apc-no").click()
        elif by == "its code":
            apage.evaluate("() => processScan('CMD:CANCEL', 'barcode')")
        else:
            apage.keyboard.press(by)
    apage.wait_for_function("() => !document.querySelector('.fcc-apc-panel')")
    assert apage.evaluate(FOCUS) == "under"
    apage.keyboard.type("812")
    assert apage.evaluate(TYPED) == "812"


@pytest.mark.parametrize("question", ["the change's", "the printing one"])
def test_a_scanners_second_enter_never_saves_what_is_typed_in_the_box(apage, question):
    """A scanner set to end with CR LF answers the question by its code while a weight is typed
    and not saved: the answer gives the box the keyboard, and the scan's second Enter saved it."""
    apage.evaluate(BOX, ["", ""])
    apage.evaluate("""() => { window.__saved = 0; const box = document.getElementById('under'); box.value = '812';
        box.addEventListener('keydown', (e) => { if (e.key === 'Enter') window.__saved += 1; }); }""")
    if question == "the change's":
        _ask(apage)
    else:
        apage.evaluate("""() => window.confirmActivePrint({ activePrint: { printer_name: 'XL', state: 'PRINTING', toolhead: 'XL-1' },
            onConfirm() {}, onCancel() {} })""")
        apage.wait_for_selector(".fcc-apc-no")
    _later(apage)
    held = apage.evaluate("""async () => { const box = document.getElementById('under'), at = Date.now();
        const enter = () => { const e = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true });
            document.activeElement.dispatchEvent(e); return e.defaultPrevented; };
        state.scanBuffer = 'CMD:CANCEL';                     // the scan's first Enter, as the page reads it
        enter();
        state.lastScanEnterAt = at; state.scanBuffer = '';
        processScan('CMD:CANCEL', 'barcode');
        for (let i = 0; i < 400 && document.activeElement !== box; i += 1) await new Promise((r) => setTimeout(r, 5));
        window.__T -= Date.now() - at - 20;                  // its second Enter, 20 ms after
        return [document.activeElement.id, enter(), window.__saved]; }""")
    assert held == ["under", True, 0], held
    _later(apage, 900)
    apage.keyboard.press("Enter")           # a person's, afterwards, saves
    assert apage.evaluate("() => window.__saved") == 1


def test_what_is_scanned_or_typed_after_the_answer_keeps_its_own_enter(apage):
    """A label scanned into the box right after the answer was swallowed: nothing was sent, and
    nothing said."""
    apage.evaluate(BOX, ["", ""])
    apage.evaluate("""() => { window.__enters = 0; document.getElementById('under').addEventListener('keydown',
        (e) => { if (e.key === 'Enter') window.__enters += 1; }); }""")
    _ask(apage)
    _later(apage)
    freeze = "() => { const at = Date.now(); Date.now = () => at; }"      # all of it in the same 0.7 s
    apage.evaluate(freeze)
    apage.keyboard.press("Enter")
    apage.wait_for_selector(Q, state="detached")
    assert apage.evaluate(FOCUS) == "under"
    apage.keyboard.press("Enter")           # the second press of a double Enter: still nothing
    assert apage.evaluate("() => window.__enters") == 0
    apage.keyboard.type("ID:301")
    apage.keyboard.press("Enter")
    assert (apage.evaluate(TYPED), apage.evaluate("() => window.__enters")) == ("ID:301", 1)


def test_the_keyboard_goes_back_to_a_prompt_that_was_still_opening(apage):
    """The same save's own prompt (its label is out of date), opened as the question is queued: its
    button gets the keyboard a tick after the question is on the page."""
    apage.evaluate("""(c) => { window.askPrintChange({ print_changes: [c] });
        window.mountOverlay({ id: 'label-prompt', content: '<button type="button" id="queue">Queue it</button>',
            initialFocus: '#queue' }); }""", _change())
    apage.wait_for_selector(Q)
    apage.wait_for_timeout(100)
    top = apage.evaluate("() => window.isTopOverlay(document.querySelector('#fcc-print-change-question'))")
    assert top and "fcc-apc-no" in apage.evaluate("() => document.activeElement.className")
    _later(apage)
    apage.keyboard.press("Escape")
    apage.wait_for_selector(Q, state="detached")
    assert apage.evaluate(FOCUS) == "queue"


def test_the_key_that_answered_it_presses_nothing_under_it(apage):
    """The button that made the move has the keyboard again: a double Enter's second press isn't its."""
    apage.evaluate(BOX, ["", "under-btn"])
    _ask(apage)
    _later(apage)
    apage.keyboard.press("Enter")
    apage.wait_for_selector(Q, state="detached")
    apage.keyboard.press("Enter")
    assert (apage.evaluate(FOCUS), apage.evaluate("() => window.__pressed"), _answers(apage)) == ("under-btn", 0, ["not_sure"])
    _later(apage)
    apage.keyboard.press("Enter")
    assert apage.evaluate("() => window.__pressed") == 1


@pytest.mark.parametrize("ends", ["its Enter", "left there"])
def test_it_never_opens_into_what_is_being_typed(apage, ends):
    """A number typed by hand into the Location Manager's box, or a slow scanner's label: the
    question cut it in two, one half in the box and the other refused as a scan."""
    apage.evaluate(BOX, ["", ""])
    apage.keyboard.type("30")
    apage.evaluate("(c) => { window.askPrintChange({ print_changes: [c] }); }", _change())
    for part in "1 of LR":
        apage.wait_for_timeout(350)
        apage.keyboard.type(part)
    _later(apage, 1500)                      # a moment's thought
    apage.wait_for_timeout(300)
    assert apage.locator(Q).count() == 0 and apage.evaluate(TYPED) == "301 of LR"
    if ends == "its Enter":
        apage.keyboard.press("Enter")
    else:
        _later(apage, 2000)
    apage.wait_for_selector(Q, timeout=1500)
    assert apage.evaluate(TYPED) == "301 of LR"


@pytest.mark.parametrize("how", ["saved", "left there"])
def test_it_waits_for_a_reading_typed_into_a_weight_box(apage, how):
    """81 stayed in the box of 812, and the next Enter saved it. A number left standing in a box
    holds the question up twenty seconds, not for good."""
    apage.evaluate(BOX, ["fcc-weight-box", ""])
    apage.keyboard.type("81")
    apage.evaluate("(c) => { window.askPrintChange({ print_changes: [c] }); }", _change())
    _later(apage, 6000)                      # looking at the scale
    apage.wait_for_timeout(600)
    assert apage.locator(Q).count() == 0
    apage.keyboard.type("2")
    assert apage.evaluate(TYPED) == "812"
    if how == "saved":
        apage.keyboard.press("Enter")
    else:
        _later(apage, 20000)
    apage.wait_for_selector(Q, timeout=1500)


def test_what_fcc_says_of_an_answer_is_read_before_the_next_question(apage):
    """Two spools onto two toolheads: the first answer's refusal ran out its seven seconds behind
    the second question, unread."""
    apage.evaluate("""() => { window.__answers['/api/print_change'] = (b) => (b.key !== 'a' ? { success: true, msg: 'x', short: 'HEAD-2: noted.' }
        : new Promise((r) => { window.__refuse = () => r({ success: false, why: 'ended', msg: 'Job 1142 ended before your answer.' }); })); }""")
    _ask(apage, _change("a"), _change("b", toolhead="HEAD-2"))
    _later(apage)
    apage.keyboard.press("ArrowRight")
    apage.keyboard.press("Enter")
    apage.wait_for_selector(Q, state="detached")
    apage.wait_for_timeout(700)
    assert apage.locator(Q).count() == 0, "the next question opened before FCC answered the first"
    apage.evaluate("() => window.__refuse()")
    apage.wait_for_selector(Q)
    assert apage.evaluate(TOASTS) == []      # it waits with the rest
    _later(apage)
    apage.keyboard.press("Escape")
    apage.wait_for_function("() => document.querySelectorAll('#toast-container .toast-msg').length === 2")
    assert apage.evaluate(TOASTS) == ["⚠️ Job 1142 ended before your answer.", "🔁 HEAD-2: noted."]
    assert apage.evaluate("() => Array.from(document.querySelectorAll('#toast-container .toast-msg')).map((t) => t._fccSaid[2])") == [7000, 4000]


TOASTS = """() => Array.from(document.querySelectorAll('#toast-container .toast-msg'))
    .filter((t) => t.style.opacity !== '0').map((t) => t.innerText.replace(/\\s+/g, ' ').trim())"""


def test_the_moves_toasts_wait_for_the_answer(apage):
    """They stand under the question for 4 to 7 seconds, unread. Taken off as it opens, they are
    said again after it, each for its whole time, with the answer's own under them."""
    apage.evaluate("""() => { showToast('✅ Loaded #229 into DRYBOX-1:1', 'success', 4000, { 229: { name: 'Acme PETG (White)', color: 'ffffff' } });
        showToast('⚠️ #42 is still in DRYBOX-1', 'warning', 7000); }""")
    _ask(apage)
    assert apage.evaluate(TOASTS) == []
    _later(apage)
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
    _later(apage)
    apage.keyboard.press("Escape")
    apage.wait_for_function("(q) => (document.querySelector(q + ' .fcc-apc-title') || {}).textContent === '🔁 HEAD-2 changed mid-print'", arg=Q)
    assert apage.evaluate(TOASTS) == []
    _later(apage)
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
    _later(apage)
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
