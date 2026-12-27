"""A dryer box's 🔗 Slot → Toolhead Feeds never shows, or saves, feeds FCC didn't read.

Save sends every slot as the section shows it, and the section showed what it hadn't read:
- a box's feeds answered with an error drew every slot as "— None", left to right, so a Save
  cleared them all and turned the box, then said "✅ Saved 0 binding(s)";
- with no answer, or a late one, the feeds of the box opened before it stayed on screen, and a
  Save wrote those to this box;
- the list of toolheads to choose from, read once for the page's life, did the same to every
  box: one FCC couldn't read was kept as an empty one until a reload.
Now the section is emptied as a window opens, says what couldn't be read, with ↻ Try again, and
Save is off until this box's feeds are on screen. A feed to a toolhead no printer has any more
is shown as it is: it drew as "— None" too.

Also here: what a click and a Tab do in a slot's box.

The location window's real markup and modules in `isolated_page` (test_place_window_text_71's
`window`), FCC's answers made up in the page, nothing sent anywhere. The routes are in
tests/test_feeds_read_routes.py. RED on 1cddaa0d, but for the cases named as pins.
"""
from __future__ import annotations

import pytest

from test_place_window_text_71 import HUB, window  # noqa: F401  (window: the fixture)
from test_scanner_safe_dialogs_61_js import page61  # noqa: F401  (window stands on it)

FETCH = r"""() => {
    window.__sent = [];
    window.__let = {};                    // a held answer's name: lets it go
    window.__limits = [];
    AbortSignal.timeout = (ms) => {       // a request nobody answers is given up on, sooner here
        window.__limits.push(ms);
        const c = new AbortController();
        setTimeout(() => c.abort(new DOMException('signal timed out', 'TimeoutError')), 80);
        return c.signal;
    };
    window.fetch = (url, opts = {}) => {
        const u = String(url), method = (opts.method || 'GET').toUpperCase();
        if (method !== 'GET') window.__sent.push([method, u, JSON.parse(opts.body || 'null')]);
        const key = Object.keys(window.__answers).filter((k) => u.includes(k)).sort((a, b) => b.length - a.length)[0];
        let a = method === 'GET' ? window.__answers[key] : { body: { slot_targets: {}, warnings: [], order: 'ltr' } };
        if (a === undefined) a = { body: {} };
        const answer = () => ({ ok: !(a.status >= 400), status: a.status || 200, headers: { get: () => null },
            json: () => (a.html ? Promise.reject(new SyntaxError('Unexpected token <')) : Promise.resolve(JSON.parse(JSON.stringify(a.body)))) });
        if (a === 'no answer') return Promise.reject(new TypeError('Failed to fetch'));
        if (a === 'never') return new Promise((_, no) => { if (opts.signal) opts.signal.addEventListener('abort', () => no(opts.signal.reason)); });
        if (a.held) return new Promise((yes) => { window.__let[a.held] = () => yes(answer()); });
        return Promise.resolve(answer());
    };
}"""

HEADS = {"body": {"printers": {"XL": [{"location_id": f"XL-{n + 1}", "position": n} for n in range(5)]}}}
FEEDS = {"body": {"slot_targets": {"1": "XL-4", "3": "PRINTER:XL"}, "slot_order": "rtl"}}
OTHERS = {"body": {"slot_targets": {"1": "XL-1", "2": "XL-2", "3": "XL-3", "4": "XL-5"}, "slot_order": "ltr"}}
BOX, OTHER = "Bin 2", "PM-DB-XL-L"           # two dryer boxes of four slots (test_place_window_text_71's ROWS)
GOOD = {"/api/get_contents": {"body": []}, "/api/printer_map": HEADS, "Bin%202/bindings": FEEDS, "PM-DB-XL-L/bindings": OTHERS}
UNREAD = {"status": 502, "body": {"error": "locations_unread", "msg": "Couldn't read the locations file, a made-up reason."}}

SEEN = r"""() => { const on = (el) => !!el && el.getClientRects().length > 0;
    const body = document.getElementById('feeds-body');
    return { section: on(document.getElementById('manage-feeds-section')), open: on(body),
        slots: Array.from(document.querySelectorAll('#feeds-rows select.feeds-select')).map((s) => s.value),
        boxes: Array.from(document.querySelectorAll('#feeds-rows .feeds-combo-input')).map((i) => i.value),
        order: (document.querySelector('input[name="feeds-slot-order"]:checked') || {}).value,
        rows: document.getElementById('feeds-rows').innerText.trim(),
        save: !Array.from(body.querySelectorAll('button')).find((b) => b.textContent.includes('Save Feeds')).disabled,
        turn: !document.getElementById('feeds-slot-order-rtl').disabled }; }"""


@pytest.fixture
def feeds(window):  # noqa: F811
    page = window
    page.evaluate(FETCH)
    page.set_viewport_size({"width": 1366, "height": 1300})     # with no Bootstrap here the window is a long page
    return page


def _open(page, box, **answers):
    page.evaluate("(a) => { window.__answers = a; window.__shown = 0; }", {**GOOD, **answers})
    page.evaluate("(id) => window.openManage(id)", box)
    page.wait_for_function("() => window.__shown > 0", timeout=5000)
    page.wait_for_timeout(30)


def _show(page):
    page.evaluate("() => { if (document.getElementById('feeds-toggle-btn').innerText === 'Show') window.toggleFeedsSection(); }")


def _save(page):
    """What a Save sends, however it is pressed."""
    page.evaluate("() => window.saveFeedsSection()")
    page.wait_for_timeout(30)
    return page.evaluate("() => window.__sent.splice(0)")


def _try_again(page):
    return page.locator("#feeds-rows").get_by_role("button", name="Try again")


FAILURES = [("an answer in words", UNREAD, "Couldn't read the locations file, a made-up reason."),
            ("an error page", {"status": 500, "html": True}, "HTTP 500"),
            ("no answer", "no answer", "FCC didn't answer"),
            ("nothing, ever", "never", "FCC didn't answer")]


@pytest.mark.parametrize("what", ["Bin%202/bindings", "/api/printer_map"], ids=["its feeds", "the toolheads"])
@pytest.mark.parametrize("answer, says", [f[1:] for f in FAILURES], ids=[f[0] for f in FAILURES])
def test_feeds_that_couldnt_be_read_are_said_and_never_saved(feeds, what, answer, says):
    page = feeds
    _open(page, OTHER)                                       # the box opened before it, its feeds read
    assert page.evaluate(SEEN)["slots"] == ["XL-1", "XL-2", "XL-3", "XL-5"]
    page.evaluate("() => { state.printerMap = null; }")
    _open(page, BOX, **{what: answer})
    _show(page)
    if answer == "never":
        seen = page.evaluate(SEEN)
        assert (seen["slots"], seen["save"], seen["rows"]) == ([], False, "Reading Bin 2's feeds…"), seen
    _try_again(page).wait_for(timeout=3000)
    seen = page.evaluate(SEEN)
    assert says in seen["rows"], seen
    assert (seen["slots"], seen["save"], seen["turn"], seen.get("order")) == ([], False, False, None), seen
    assert _save(page) == [], "a Save wrote feeds nobody read"

    page.evaluate("(a) => { window.__answers = a; }", GOOD)
    _try_again(page).click()
    page.wait_for_function("() => document.querySelectorAll('#feeds-rows select.feeds-select').length === 4")
    seen = page.evaluate(SEEN)
    assert seen["slots"] == ["XL-4", "", "PRINTER:XL", ""] and seen["order"] == "rtl" and seen["save"] and seen["turn"] and seen["open"], seen
    assert "Try again" not in seen["rows"]
    assert _save(page) == [["PUT", "/api/dryer_box/Bin%202/bindings", {"slot_targets": {"1": "XL-4", "2": None, "3": "PRINTER:XL", "4": None}}],
                           ["PUT", "/api/dryer_box/Bin%202/slot_order", {"order": "rtl"}]]


def test_the_toolheads_fcc_couldnt_read_are_read_again_at_the_next_window(feeds):
    """They were kept as an empty list for the page's life: every box drew as "— None" until a reload."""
    page = feeds
    _open(page, OTHER, **{"/api/printer_map": UNREAD})
    assert page.evaluate("() => state.printerMap") is None
    _open(page, BOX)
    assert page.evaluate(SEEN)["slots"] == ["XL-4", "", "PRINTER:XL", ""]


def test_a_toolheads_window_keeps_no_empty_list_either(feeds):
    """Quick-Swap's section reads the same list first when a toolhead's window opens first."""
    page = feeds
    page.add_script_tag(content=(HUB / "static/js/modules/inv_quickswap.js").read_text(encoding="utf-8"))
    _open(page, "RCOI-1", **{"/api/printer_map": UNREAD})
    page.wait_for_function("() => document.getElementById('quickswap-empty').getClientRects().length > 0")
    said = page.locator("#quickswap-empty").inner_text()
    assert "a made-up reason" in said and "No printer lists this place" not in said, said
    assert page.evaluate("() => state.printerMap") is None
    _open(page, BOX)
    assert page.evaluate(SEEN)["slots"] == ["XL-4", "", "PRINTER:XL", ""]


def test_a_late_answer_about_the_box_open_before_draws_nothing(feeds):
    page = feeds
    _open(page, OTHER, **{"PM-DB-XL-L/bindings": {**OTHERS, "held": "late"}})
    _open(page, BOX)
    page.evaluate("() => window.__let.late()")
    page.wait_for_timeout(50)
    assert page.evaluate(SEEN)["slots"] == ["XL-4", "", "PRINTER:XL", ""]


def test_another_box_in_the_same_window_takes_the_last_ones_feeds_away_at_once(feeds):
    """Scanned while the first one's Feeds are open: its title and id were the new box's while
    Spoolman was still being asked, over feeds that were not, and Save wrote them there."""
    page = feeds
    _open(page, OTHER)
    _show(page)
    page.evaluate("(a) => { window.__answers = a; }", {**GOOD, "/api/get_contents": {"body": [], "held": "contents"}})
    page.evaluate("(id) => window.openManage(id)", BOX)
    assert page.locator("#manage-loc-id").input_value() == BOX
    assert page.evaluate(SEEN)["slots"] == []
    assert _save(page) == []
    page.evaluate("() => window.__let.contents()")
    page.wait_for_function("() => document.querySelectorAll('#feeds-rows select.feeds-select').length === 4")
    assert page.evaluate(SEEN)["slots"] == ["XL-4", "", "PRINTER:XL", ""]


@pytest.mark.parametrize("stored", ["OLD-9", "PRINTER:OLD"])
def test_a_feed_to_a_toolhead_no_printer_has_is_shown_and_sent_as_it_is(feeds, stored):
    """FCC refuses it, naming the slot, until the person picks another: a Save cleared it unseen."""
    page = feeds
    _open(page, BOX, **{"Bin%202/bindings": {"body": {"slot_targets": {"1": "XL-4", "2": stored}, "slot_order": "ltr"}}})
    seen = page.evaluate(SEEN)
    assert seen["slots"] == ["XL-4", stored, "", ""]
    assert seen["boxes"][1].startswith(stored) and "None" not in seen["boxes"][1], seen["boxes"]
    assert _save(page)[0][2] == {"slot_targets": {"1": "XL-4", "2": stored, "3": None, "4": None}}
    box = page.locator("#feeds-rows .feeds-combo-input").nth(1)
    _show(page)
    box.click()
    page.keyboard.type("xl-2")
    page.keyboard.press("Enter")
    assert page.evaluate(SEEN)["slots"] == ["XL-4", "XL-2", "", ""]


def test_edit_full_bindings_opens_the_section_on_a_failed_read_too(feeds):
    page = feeds
    page.evaluate("() => { window._fccAutoExpandFeeds = true; }")
    _open(page, BOX, **{"Bin%202/bindings": UNREAD})
    assert page.evaluate(SEEN)["open"], "the person came for the feeds, and nothing said why there are none"
    _open(page, OTHER)
    assert not page.evaluate(SEEN)["open"], "the next box's section opened by itself"


def test_try_again_from_the_keyboard_leaves_the_keyboard_in_the_section(feeds):
    page = feeds
    _open(page, BOX, **{"Bin%202/bindings": UNREAD})
    _show(page)
    _try_again(page).focus()
    page.evaluate("(a) => { window.__answers = a; }", GOOD)
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelectorAll('#feeds-rows select.feeds-select').length === 4")
    assert page.evaluate("() => document.getElementById('feeds-body').contains(document.activeElement)")
    page.keyboard.press("Enter")                             # a double press's second
    assert page.evaluate("() => window.__sent") == []


# --- a slot's box ------------------------------------------------------------------------------

def _boxes(page):
    _open(page, BOX)
    _show(page)
    return page.locator("#feeds-rows .feeds-combo-input")


def _lists(page):
    return page.evaluate("() => Array.from(document.querySelectorAll('#feeds-rows .feeds-combo-list')).map((l) => l.getClientRects().length > 0)")


def test_what_is_typed_after_a_click_takes_the_place_of_the_boxs_words(feeds):
    """It joined them ("XL-4 — Toolhead 4 on XLxl-2") and matched nothing."""
    page = feeds
    boxes = _boxes(page)
    boxes.nth(0).click()
    page.keyboard.type("xl-2")
    assert boxes.nth(0).input_value() == "xl-2"
    boxes.nth(0).click()                                     # half typed: a click only puts the caret
    page.keyboard.press("End")
    page.keyboard.type("x")
    assert boxes.nth(0).input_value() == "xl-2x"
    page.keyboard.press("Backspace")
    page.keyboard.press("Enter")
    assert page.evaluate(SEEN)["slots"][0] == "XL-2"


@pytest.mark.parametrize("did, slot", [("typed", "XL-2"), ("arrows", "XL-1"), ("looked", "XL-4"), ("typed nothing it has", "XL-4"), ("mouse", "XL-4")])
def test_tab_takes_what_was_typed_or_lit_by_the_arrows_and_shuts_the_list(feeds, did, slot):
    """Its list stayed open over the next box, and what was typed was lost. The mouse passing over
    the list picks nothing for a person who only tabs through."""
    page = feeds
    boxes = _boxes(page)
    page.locator("#feeds-toggle-btn").focus()
    page.keyboard.press("Tab")
    assert _lists(page) == [True, False, False, False]
    if did == "typed":
        page.keyboard.type("xl-2")
    elif did == "arrows":
        page.keyboard.press("ArrowDown")
        page.keyboard.press("ArrowDown")
    elif did == "typed nothing it has":
        page.keyboard.type("zzz")
    elif did == "mouse":
        row = page.locator("#feeds-rows .feeds-combo-list").first.locator(".feeds-combo-item").nth(3).bounding_box()
        page.mouse.move(4, 4)                                # it is on the page already, and moves onto the list
        page.mouse.move(row["x"] + 40, row["y"] + 12)
        assert page.locator("#feeds-rows .feeds-combo-list .kb-active").count() == 1
    page.keyboard.press("Tab")
    assert page.evaluate(SEEN)["slots"][0] == slot
    assert boxes.nth(0).input_value() == f"{slot} — Toolhead {slot[-1]} on XL"
    assert _lists(page) == [False, True, False, False], "the first box's list is still open"
    assert page.evaluate("() => document.activeElement.dataset.slot") == "2"
