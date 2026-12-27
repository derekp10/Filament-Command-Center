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

Also here: what a click and a Tab do in a slot's box, and a toolhead's Quick-Swap section, which
reads the same list.

The location window's real markup and modules in `isolated_page` (test_place_window_text_71's
`window`), FCC's answers made up in the page, nothing sent anywhere. The routes are in
tests/test_feeds_read_routes.py. RED on 1cddaa0d, but for the cases named as pins.
"""
from __future__ import annotations

import pytest

from test_place_window_text_71 import HUB, window  # noqa: F401  (window: the fixture)
from test_scanner_safe_dialogs_61_js import page61  # noqa: F401  (window stands on it)

FETCH = r"""() => {
    window.__sent = []; window.__got = [];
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
        if (method === 'GET') window.__got.push(u);
        if (method !== 'GET') window.__sent.push([method, u, JSON.parse(opts.body || 'null')]);
        const key = method === 'GET' ? Object.keys(window.__answers).filter((k) => u.includes(k)).sort((a, b) => b.length - a.length)[0]
            : `${method} ${u.split('/').pop()}`;             // "PUT bindings", "PUT slot_order"
        let a = window.__answers[key];
        if (a === undefined && method !== 'GET') a = { body: { slot_targets: {}, warnings: [], order: 'ltr' } };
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
    page.add_style_tag(content=".position-relative { position: relative } .position-absolute { position: absolute } .w-100 { width: 100% }")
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


def test_the_toolheads_are_read_with_every_boxs_feeds(feeds):
    """Another browser added XL-5 since this page read them: the slot it feeds said no printer has it."""
    page = feeds
    fewer = {"body": {"printers": {"XL": HEADS["body"]["printers"]["XL"][:4]}}}
    _open(page, OTHER, **{"/api/printer_map": fewer})
    _open(page, OTHER)
    assert page.evaluate(SEEN)["boxes"][3] == "XL-5 — Toolhead 5 on XL"


# --- a toolhead's Quick-Swap section ------------------------------------------------------------

RCOI = {"body": {"printers": {**HEADS["body"]["printers"], "R": [{"location_id": "RCOI-1", "position": 0}, {"location_id": "RCOI-2", "position": 1}]}}}
FEEDS_IT = {"/api/printer_map": RCOI, "/api/machine/": {"body": {"toolheads": {"RCOI-1": [{"box": BOX, "slot": "1"}], "RCOI-2": []}, "printer_pool": []}},
            "/api/get_contents?ids": {"body": {"read_ok": True, "contents": {BOX: []}}}}
UNSLOTTED = "No dryer box slots are bound to this toolhead yet."
QUICKSWAP = r"""() => { const el = document.getElementById('quickswap-empty'), on = el.getClientRects().length > 0;
    return { says: on ? el.innerText.replace(/\s+/g, ' ').trim() : '', link: on && !!el.querySelector('[onclick*="openBindSlotPicker"]'),
        slots: Array.from(document.querySelectorAll('#quickswap-grid .fcc-qs-slot')).map((b) => `${b.dataset.box}|${b.dataset.slot}`) }; }"""


@pytest.fixture
def heads(feeds):
    feeds.add_script_tag(content=(HUB / "static/js/modules/inv_quickswap.js").read_text(encoding="utf-8"))
    return feeds


def _head(page, head, **answers):
    page.evaluate("() => { state.printerMap = null; }")
    _open(page, head, **{**FEEDS_IT, **answers})
    page.wait_for_timeout(60)
    return page.evaluate(QUICKSWAP)


@pytest.mark.parametrize("what", ["/api/printer_map", "/api/machine/"], ids=["the toolheads", "their slots"])
@pytest.mark.parametrize("answer, says", [f[1:] for f in FAILURES], ids=[f[0] for f in FAILURES])
def test_a_toolheads_slots_that_couldnt_be_read_are_said(heads, what, answer, says):
    """They read as "No dryer box slots are bound to this toolhead yet", or "No printer lists this
    place", and that list was kept as an empty one."""
    page = heads
    _head(page, "RCOI-1", **{what: answer})
    page.wait_for_function("() => document.getElementById('quickswap-empty').innerText.includes('⚠️')", timeout=3000)
    seen = page.evaluate(QUICKSWAP)
    assert says in seen["says"] and UNSLOTTED not in seen["says"] and "No printer lists" not in seen["says"], seen
    if what == "/api/printer_map":
        assert page.evaluate("() => state.printerMap") is None
    assert _head(page, "RCOI-2") == {"says": f"{UNSLOTTED} 🔗 Link a slot…", "link": True, "slots": []}, "the last window's words stayed"


def test_fccs_words_there_are_text(heads):
    odd = "<b>made</b> & up"
    seen = _head(heads, "RCOI-1", **{"/api/printer_map": {"status": 502, "body": {"msg": odd}}})
    assert odd in seen["says"] and heads.locator("#quickswap-empty b").count() == 0, seen


@pytest.mark.parametrize("answer, says", [f[1:] for f in FAILURES], ids=[f[0] for f in FAILURES])
def test_settings_says_why_it_cant_list_the_toolheads(feeds, answer, says):
    """⚙️ Settings, 🖨️ Printers & Toolheads. An answer in words drew an editor with no toolheads."""
    page = feeds
    page.add_script_tag(content=(HUB / "static/js/modules/inv_settings.js").read_text(encoding="utf-8"))
    page.evaluate("""(a) => { window.__answers = { '/api/printer_map': a };
        document.body.insertAdjacentHTML('beforeend', '<div id="config-printer-map"></div>'); window.renderPrinterMap(); }""", answer)
    host = page.locator("#config-printer-map")
    host.locator(".alert").wait_for(timeout=3000)
    assert says in host.inner_text() and host.locator("#pm-save, #pm-add").count() == 0, host.inner_text()


def test_the_last_toolheads_slots_go_as_the_next_one_opens(heads):
    """They stayed until its own were read, and a late answer about the first drew them there."""
    page = heads
    assert _head(page, "RCOI-1")["slots"]
    slow = {**GOOD, **FEEDS_IT, "/api/printer_map": {**RCOI, "held": "map"}}
    page.evaluate("(a) => { window.__answers = a; }", slow)
    page.evaluate("() => window.renderQuickSwapSection(window.fccPlaceRow('RCOI-1'))")
    page.evaluate("(a) => { window.__answers = a; }", {**GOOD, **FEEDS_IT, "/api/printer_map": {**RCOI, "held": "next"}})
    page.evaluate("() => window.renderQuickSwapSection(window.fccPlaceRow('RCOI-2'))")
    assert page.evaluate(QUICKSWAP) == {"says": "", "link": False, "slots": []}
    page.evaluate("() => { window.__let.next(); window.__let.map(); }")
    page.wait_for_timeout(100)
    assert page.evaluate(QUICKSWAP) == {"says": f"{UNSLOTTED} 🔗 Link a slot…", "link": True, "slots": []}


def test_the_link_button_keeps_the_keyboard_through_a_refresh(heads):
    page = heads
    _head(page, "RCOI-2")
    page.locator("#quickswap-empty button").focus()
    page.evaluate("() => window.renderQuickSwapSection(window.fccPlaceRow('RCOI-2'), { silent: true })")
    page.wait_for_timeout(100)
    assert page.evaluate("() => document.activeElement.tagName === 'BUTTON' && document.activeElement.textContent.includes('Link a slot')")
    assert page.evaluate("() => window.__got.filter((u) => u === '/api/printer_map').length") == 1, "each heartbeat asked for the toolheads again"


def test_a_place_no_printer_lists_leaves_its_words_behind_too(heads):
    page = heads
    assert "No printer lists this place" in _head(page, "RCOI-1", **{"/api/printer_map": HEADS})["says"]
    assert _head(page, "RCOI-2")["link"]


def test_the_slots_come_back_at_the_next_refresh(heads):
    """Drawn, emptied by a read that failed, then the same slots read again: they counted as drawn."""
    page = heads
    drawn = _head(page, "RCOI-1")
    assert drawn == {"says": "", "link": False, "slots": [f"{BOX}|1"]}
    assert _head(page, "RCOI-1", **{"/api/printer_map": UNREAD})["slots"] == []
    page.evaluate("(a) => { window.__answers = a; }", {**GOOD, **FEEDS_IT})
    page.evaluate("() => window.renderQuickSwapSection(window.fccPlaceRow('RCOI-1'), { silent: true })")
    page.wait_for_timeout(100)
    assert page.evaluate(QUICKSWAP) == drawn


@pytest.mark.parametrize("head", ["RCOI-1", "RCOI-2"], ids=["its slots", "its words"])
def test_a_heartbeats_refresh_that_couldnt_be_read_keeps_what_is_drawn(heads, head):
    """It asks again at the next: a blip of one is no news to a person."""
    page = heads
    drawn = _head(page, head)
    assert drawn["slots"] or drawn["link"], drawn
    page.evaluate("(a) => { window.__answers = a; }", {**GOOD, **FEEDS_IT, "/api/machine/": UNREAD})
    page.evaluate("(id) => window.renderQuickSwapSection(window.fccPlaceRow(id), { silent: true })", head)
    page.wait_for_timeout(100)
    assert page.evaluate(QUICKSWAP) == drawn


@pytest.mark.parametrize("answer, says", [f[1:] for f in FAILURES[:3]], ids=[f[0] for f in FAILURES[:3]])
def test_the_box_slots_to_link_that_couldnt_be_read_are_said(heads, answer, says):
    """Its list said "No matching slots." """
    page = heads
    _head(page, "RCOI-2", **{"/api/dryer_boxes/slots": answer})
    page.evaluate("() => { window.__toasts = []; window.openBindSlotPicker(); }")
    page.wait_for_timeout(100)
    shown = page.locator("#fcc-bind-picker-list").inner_text() + " ".join(str(t) for t in page.evaluate("() => window.__toasts"))
    assert says in shown and "No matching slots" not in shown, shown


STATUS = "() => document.getElementById('feeds-status').innerText"


def test_a_save_answered_once_another_box_is_open_says_nothing_under_it(feeds):
    """It said "✅ Saved 4 binding(s)", or why the first box's were refused, under the next one."""
    page = feeds
    for said, tone in ({"body": {"slot_targets": {}, "warnings": []}}, "success"), \
                      ({"status": 400, "body": {"errors": [{"slot": "2", "target": "NOPE", "reason": "made up"}]}}, "error"):
        _open(page, OTHER, **{"PUT bindings": {**said, "held": "save"}, "PUT slot_order": {"status": 400, "body": {"msg": "A made-up order."}}})
        page.evaluate("() => { window.__toasts = []; window.saveFeedsSection(); }")
        assert page.evaluate(STATUS) == "Saving…"
        _open(page, BOX)
        page.evaluate("() => window.__let.save()")
        page.wait_for_timeout(60)
        assert page.evaluate(STATUS) == ""
        toasts = page.evaluate("() => window.__toasts")
        assert any(OTHER in str(t) and tone in str(t) for t in toasts), f"nothing said which box it was: {toasts}"


@pytest.mark.parametrize("what", ["PUT bindings", "PUT slot_order"])
def test_a_save_fcc_never_answers_is_given_up_on(feeds, what):
    """"Saving…" stayed up for as long as the browser waited, and the slot order was never sent."""
    page = feeds
    _open(page, BOX, **{what: "never"})
    page.evaluate("() => window.saveFeedsSection()")
    page.wait_for_function("() => document.getElementById('feeds-status').innerText.includes(\"FCC didn't answer\")", timeout=3000)
    page.wait_for_function("() => window.__sent.some((s) => s[1].endsWith('/slot_order'))", timeout=3000)


@pytest.mark.parametrize("answer, says", [({"status": 502, "body": {"error": "locations_unread", "msg": "Couldn't read it, made up."}}, "Couldn't read it, made up."),
                                          ({"status": 400, "body": {"errors": [{"slot": "*", "target": "Bin 2", "reason": "made up"}]}}, "Bin 2: made up"),
                                          ({"status": 400, "body": {"error": "missing_slot_targets"}}, "missing_slot_targets")])
def test_a_refused_save_says_why_under_its_button(feeds, answer, says):
    page = feeds
    _open(page, BOX, **{"PUT bindings": answer})
    _save(page)
    assert page.evaluate(STATUS) == says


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
    seen = page.evaluate(SEEN)
    assert (seen["slots"], seen["section"]) == ([], False), seen
    assert _save(page) == []
    page.evaluate("() => window.__let.contents()")
    page.wait_for_function("() => document.querySelectorAll('#feeds-rows select.feeds-select').length === 4")
    assert page.evaluate(SEEN)["slots"] == ["XL-4", "", "PRINTER:XL", ""]


def test_the_same_box_opened_again_keeps_what_was_picked_while_its_contents_are_read(feeds):
    """Its label scanned again, say: its feeds are its own until they are read afresh."""
    page = feeds
    boxes = _boxes(page)
    page.evaluate("(a) => { window.__answers = a; }", {**GOOD, "/api/get_contents": {"body": [], "held": "contents"}})
    page.evaluate("(id) => window.openManage(id)", BOX)
    assert boxes.nth(0).is_visible() and _save(page)[0][2]["slot_targets"]["1"] == "XL-4"
    page.evaluate("() => window.__let.contents()")


@pytest.mark.parametrize("stored", ["OLD-9", "PRINTER:OLD"])
def test_a_feed_to_a_toolhead_no_printer_has_is_shown_and_sent_as_it_is(feeds, stored):
    """FCC keeps it, and says so, until the person picks another: a Save cleared it unseen."""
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


def test_a_places_id_and_fccs_words_are_text(feeds):
    page = feeds
    odd = "<b>made</b> & up"
    page.evaluate("() => { state.allLocations.push({ LocationID: 'A<b>b</b>', Type: 'Dryer Box', 'Max Spools': '2' }); }")
    _open(page, "A<b>b</b>", **{"/bindings": {**UNREAD, "held": "odd", "body": {"msg": odd}}})
    assert page.locator("#feeds-rows").text_content() == "Reading A<b>b</b>'s feeds…"
    page.evaluate("() => window.__let.odd()")
    page.wait_for_timeout(50)
    assert odd in page.locator("#feeds-rows").text_content() and page.locator("#feeds-rows b").count() == 0


def test_a_toolheads_window_leaves_the_flag_for_no_later_box(feeds):
    page = feeds
    page.evaluate("() => { window._fccAutoExpandFeeds = true; }")
    _open(page, "RCOI-1")
    _open(page, BOX)
    assert not page.evaluate(SEEN)["open"]


def test_edit_full_bindings_opens_the_section_on_a_failed_read_too(feeds):
    """A pin."""
    page = feeds
    page.evaluate("() => { window._fccAutoExpandFeeds = true; }")
    _open(page, BOX, **{"Bin%202/bindings": UNREAD})
    assert page.evaluate(SEEN)["open"], "the person came for the feeds, and nothing said why there are none"
    _open(page, OTHER)
    assert not page.evaluate(SEEN)["open"], "the next box's section opened by itself"


def test_a_double_click_on_try_again_reaches_no_box_that_comes_up_there(feeds):
    """Slot 1's covers the page here, the worst place it can come up."""
    page = feeds
    _open(page, BOX, **{"Bin%202/bindings": UNREAD})
    _show(page)
    page.add_style_tag(content="#feeds-rows .feeds-combo-input[data-slot='1'] { position: fixed; inset: 0; width: 100vw; height: 100vh; z-index: 30000; }")
    page.evaluate("(a) => { window.__answers = a; }", GOOD)
    b = _try_again(page).bounding_box()
    page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    page.mouse.down()
    page.mouse.up()
    page.wait_for_function("() => document.querySelectorAll('#feeds-rows select.feeds-select').length === 4")
    page.mouse.down(click_count=2)
    page.mouse.up(click_count=2)
    assert _lists(page) == [False] * 4
    page.wait_for_timeout(750)
    page.mouse.down()
    page.mouse.up()
    assert _lists(page)[0], "a press of its own, later, is a person's"


def test_a_box_that_has_no_slots_any_more_saves_nothing(feeds):
    """Its Max Spools set to 0 in the location's editor, and the same box opened again."""
    page = feeds
    _open(page, BOX)
    page.evaluate("(id) => { window.fccPlaceRow(id)['Max Spools'] = '0'; }", BOX)
    _open(page, BOX)
    seen = page.evaluate(SEEN)
    assert (seen["slots"], seen["save"]) == ([], False), seen
    assert _save(page) == []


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


@pytest.mark.parametrize("did, slot", [("typed", "XL-2"), ("arrows", "XL-1"), ("looked", "XL-4"), ("typed nothing it has", "XL-4"),
                                      ("typed what several have", "XL-4"), ("emptied", "XL-4"), ("mouse", "XL-4")])
def test_tab_takes_what_was_typed_or_lit_by_the_arrows_and_shuts_the_list(feeds, did, slot):
    """Its list stayed open over the next box, and what was typed was lost. What names several
    toolheads names none, and the mouse passing over the list picks nothing for a person who only
    tabs through."""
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
    elif did == "typed what several have":
        page.keyboard.type("xl")
    elif did == "emptied":
        page.keyboard.press("Delete")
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


def test_a_click_with_words_selected_leaves_the_selection(feeds):
    """Dragged over half the words: the click that ends the drag selected them all."""
    page = feeds
    box = _boxes(page).nth(0)
    box.click()
    box.evaluate("(el) => el.setSelectionRange(0, 4)")
    box.dispatch_event("click")
    assert box.evaluate("(el) => el.value.slice(el.selectionStart, el.selectionEnd)") == "XL-4"


@pytest.mark.parametrize("label", ["ID:57", "LOC:XL-2"])
def test_a_label_scanned_in_a_slots_box_is_a_scan(feeds, label):
    """It landed in the box, "No matches", and went nowhere: no toast, no log line."""
    page = feeds
    page.evaluate("() => { window.__scans = []; window.processScan = (text, source) => window.__scans.push([text, source]); }")
    boxes = _boxes(page)
    boxes.nth(0).click()
    page.keyboard.type(label)
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__scans.length", timeout=3000)
    assert page.evaluate("() => window.__scans.map((s) => s[0])") == [label]
    seen = page.evaluate(SEEN)
    assert (seen["slots"][0], seen["boxes"][0]) == ("XL-4", "XL-4 — Toolhead 4 on XL"), seen


@pytest.mark.parametrize("typed, sends", [("xl-2", "XL-2"), ("xl", "XL-4"), ("zzz", "XL-4")])
def test_a_save_pressed_right_after_typing_sends_what_was_typed(feeds, typed, sends):
    """The box went back to the toolhead it had, and Save saved that one: "✅ Saved"."""
    page = feeds
    boxes = _boxes(page)
    boxes.nth(0).click()
    page.keyboard.type(typed)
    page.locator("#feeds-save-btn").click()
    page.wait_for_timeout(30)
    assert page.evaluate("() => window.__sent")[0][2]["slot_targets"]["1"] == sends
    assert boxes.nth(0).input_value() == f"{sends} — Toolhead {sends[-1]} on XL"


def test_another_window_taking_the_keyboard_leaves_what_was_typed(feeds):
    page = feeds
    boxes = _boxes(page)
    boxes.nth(0).click()
    page.keyboard.type("xl-2")
    page.evaluate("() => document.activeElement.dispatchEvent(new FocusEvent('blur'))")       # the box is still the page's active one
    assert boxes.nth(0).input_value() == "xl-2" and _lists(page)[0]


def test_a_toolhead_picked_with_the_mouse_leaves_the_keyboard_in_its_box(feeds):
    """A Tab goes on to the next slot, and a click opens the list again (after an Enter it did
    nothing: the box had the keyboard already)."""
    page = feeds
    boxes = _boxes(page)
    boxes.nth(1).click()
    page.locator("#feeds-rows .feeds-combo-list").nth(1).get_by_text("XL-3 — ").click()
    assert (page.evaluate(SEEN)["slots"][1], _lists(page)) == ("XL-3", [False] * 4)
    page.keyboard.press("Tab")
    assert page.evaluate("() => document.activeElement.dataset.slot") == "3"
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    assert (page.evaluate(SEEN)["slots"][1:3], _lists(page)) == (["XL-3", "XL-1"], [False] * 4)
    boxes.nth(2).click()
    assert _lists(page) == [False, False, True, False]
