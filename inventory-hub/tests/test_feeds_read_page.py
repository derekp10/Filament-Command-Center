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


def test_a_late_answer_draws_no_slots_once_a_place_that_is_no_toolhead_is_open(heads):
    page = heads
    _head(page, "RCOI-1", **_holds(57, held="late"))
    _open(page, BOX)
    page.evaluate("() => window.__let.late()")
    page.wait_for_timeout(40)
    assert page.evaluate(DRAWN) == []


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


DRAWN = "() => Array.from(document.querySelectorAll('#quickswap-grid [data-spool-id]')).map((b) => b.dataset.spoolId)"


def _holds(sid, **more):
    spool = {"id": sid, "display": f"#{sid} Acme", "color": "aa0000", "slot": "1", "location": BOX, "is_ghost": False,
             "remaining_weight": 500, "details": {"brand": "Acme", "material": "PLA", "color_name": "Red"}}
    return {"/api/get_contents?ids": {"body": {"read_ok": True, "contents": {BOX: [spool]}}, **more}}


def _draw(page, silent, **answers):
    """RCOI-1's slots asked for: as its window opens and after a change, or by a heartbeat (`silent`)."""
    page.evaluate("(a) => { window.__answers = a; }", {**GOOD, **FEEDS_IT, **answers})
    page.evaluate("(s) => window.renderQuickSwapSection(window.fccPlaceRow('RCOI-1'), { silent: s })", silent)
    page.wait_for_timeout(40)


@pytest.mark.parametrize("newer", [False, True], ids=["then a change", "then a heartbeat"])
@pytest.mark.parametrize("older", [False, True], ids=["a change", "a heartbeat"])
def test_an_older_answer_draws_no_slots_over_a_newer_one(heads, older, newer):
    """The spool that had left the slot came back on its tile, until the next heartbeat."""
    page = heads
    _head(page, "RCOI-1", **_holds(57))
    _draw(page, older, **_holds(57, held="late"))
    _draw(page, newer, **_holds(99))
    assert page.evaluate(DRAWN) == ["99"]
    page.evaluate("() => window.__let.late()")
    page.wait_for_timeout(40)
    assert page.evaluate(DRAWN) == ["99"]
    _draw(page, older, **_holds(57, held="late"))
    _draw(page, newer, **{"/api/machine/": {"body": {"toolheads": {}, "printer_pool": []}}})      # its last slot unlinked
    page.evaluate("() => window.__let.late()")
    page.wait_for_timeout(40)
    assert (page.evaluate(DRAWN), page.evaluate(QUICKSWAP)["link"]) == ([], True)


def test_an_older_read_that_fails_says_nothing_over_the_slots(heads):
    """The window's own, given up on after a heartbeat had drawn them: "⚠️ FCC didn't answer" stood
    over tiles that were right."""
    page = heads
    _head(page, "RCOI-1")
    _draw(page, False, **{"/api/printer_map": "never"})
    _draw(page, True, **_holds(57))
    page.wait_for_timeout(150)
    assert (page.evaluate(DRAWN), page.evaluate(QUICKSWAP)["says"]) == (["57"], "")


def test_why_the_slots_couldnt_be_read_stays_when_an_older_answer_comes(heads):
    page = heads
    _head(page, "RCOI-1", **_holds(57))
    _draw(page, False, **_holds(57, held="late"))
    _draw(page, False, **{"/api/machine/": UNREAD})
    page.evaluate("() => window.__let.late()")
    page.wait_for_timeout(40)
    assert (page.evaluate(DRAWN), page.evaluate(QUICKSWAP)["says"]) == ([], "⚠️ " + UNREAD["body"]["msg"])


@pytest.mark.parametrize("what, answer", [("/api/machine/", UNREAD), ("/api/get_contents?ids", {"body": {"read_ok": False, "contents": {}}})], ids=["the slots", "their spools"])
def test_a_heartbeat_that_couldnt_read_holds_up_no_window(heads, what, answer):
    """The window's own answer came after it, and good: it must draw. (The slots: a pin.)"""
    page = heads
    _head(page, "RCOI-1")
    _draw(page, False, **_holds(57, held="late"))
    _draw(page, True, **{what: answer})
    page.evaluate("() => window.__let.late()")
    page.wait_for_timeout(60)
    assert page.evaluate(DRAWN) == ["57"]


def test_a_heartbeat_that_finds_the_same_slots_leaves_their_tiles_be(heads):
    """A pin: drawn again, they flicker, and a tile under the mouse loses its press."""
    page = heads
    _head(page, "RCOI-1", **_holds(57))
    _draw(page, True, **_holds(57))
    page.evaluate("() => { document.querySelector('#quickswap-grid [data-spool-id]').dataset.same = '1'; }")
    _draw(page, True, **_holds(57))
    assert page.locator("#quickswap-grid [data-same]").count() == 1


@pytest.mark.parametrize("first, said", [
    ({"/api/machine/": UNREAD}, "Couldn't read the locations file"),
    ({"/api/": "no answer"}, "FCC didn't answer"),
    ({"/api/machine/": {"body": {"toolheads": {}, "printer_pool": []}}}, UNSLOTTED),
], ids=["the locations file wasn't read", "FCC didn't answer", "none were bound"])
def test_the_slots_come_once_they_are_read_whatever_spoolman_does(heads, first, said):
    """The section went on saying that FCC hadn't answered, or said nothing at all, for as long as Spoolman
    was away."""
    page = heads
    page.evaluate("(a) => { window.__answers = a; state.printerMap = null; window.openManage('RCOI-1'); }",
                  first if "/api/" in first else {**GOOD, **FEEDS_IT, **first})
    page.wait_for_timeout(60)
    assert said in page.evaluate(QUICKSWAP)["says"]
    _draw(page, True, **{"/api/get_contents?ids": {"body": {"read_ok": False, "contents": {}}}})
    assert page.evaluate(QUICKSWAP) == {"says": "", "link": False, "slots": [f"{BOX}|1"]}
    assert f"couldn't read {BOX}" in page.locator("#quickswap-grid").inner_text()
    _draw(page, True, **_holds(57))
    assert (page.evaluate(DRAWN), page.evaluate(QUICKSWAP)["says"]) == (["57"], "")


@pytest.mark.parametrize("answer", ["held", "no answer"])
def test_a_toolheads_slots_go_as_the_window_turns_to_another_place(heads, answer):
    """They stayed under the next one's name while it was read, and for good when FCC didn't answer."""
    page = heads
    _head(page, "RCOI-1", **_holds(57))
    page.evaluate("(a) => { window.__answers = a; }", {**GOOD, "/api/get_contents": {"body": [], "held": "it"} if answer == "held" else answer})
    page.evaluate("(b) => window.openManage(b)", BOX)
    page.wait_for_timeout(60)
    assert page.evaluate("() => document.getElementById('manage-loc-id').value") == BOX
    assert not page.locator("#manage-quickswap-section").is_visible()
    page.evaluate("() => document.dispatchEvent(new CustomEvent('inventory:buffer-updated'))")      # nor drawn again by a scan
    page.wait_for_timeout(60)
    assert not page.locator("#manage-quickswap-section").is_visible()
    assert _head(page, "RCOI-1", **_holds(57))["says"] == "" and page.evaluate(DRAWN) == ["57"]


def test_the_same_toolhead_opened_again_keeps_its_section_while_it_is_read(heads):
    """A pin: it would go and come back."""
    page = heads
    _head(page, "RCOI-1", **_holds(57))
    page.evaluate("(a) => { window.__answers = a; window.openManage('RCOI-1'); }", {**GOOD, "/api/get_contents": {"body": [], "held": "it"}})
    page.wait_for_timeout(60)
    assert page.locator("#manage-quickswap-section").is_visible() and page.evaluate(DRAWN) == ["57"]


SILENT = {"/api/": "no answer"}
NOTICE = "() => { const n = document.getElementById('manage-read-notice'); return n && n.getClientRects().length ? n.innerText : ''; }"
BACK = """() => { document.getElementById('manageModal').classList.add('show'); window.refreshManageView(document.getElementById('manage-loc-id').value);
    document.dispatchEvent(new CustomEvent('inventory:sync-pulse')); }"""


@pytest.mark.parametrize("way", ["there and back", "straight there", "opened anew"])
def test_a_toolheads_window_fcc_didnt_answer_for_fills_in_once_it_does(heads, way):
    """Its slots, ↩️ Return and 🔗 Link a slot… were gone until it was opened again, and nothing on it said why."""
    page = heads
    if way != "opened anew":
        _head(page, "RCOI-2" if way == "straight there" else "RCOI-1", **_holds(57))
    page.evaluate("""(a) => { window.__answers = a; window.__shown = 0; window.__qr = {};
        window.QRCode = function (el, o) { window.__qr[el.id] = o.text; }; window.QRCode.CorrectLevel = {}; }""", SILENT)
    for place in ([BOX] if way == "there and back" else []) + ["RCOI-1"]:
        page.evaluate("(p) => window.openManage(p)", place)
        page.wait_for_timeout(60)
    assert page.evaluate("() => window.__shown") > 0 and "FCC didn't answer" in page.evaluate(NOTICE) and "RCOI-1" in page.evaluate(NOTICE)
    seen = page.evaluate(QUICKSWAP)
    assert "FCC didn't answer" in seen["says"] and not seen["slots"], seen
    page.wait_for_function("() => window.__qr['manage-loc-qr-mini'] === 'LOC:RCOI-1'", timeout=2000)      # the last place's stayed
    page.evaluate("(a) => { window.__answers = a; }", {**GOOD, **FEEDS_IT, **_holds(57)})
    page.evaluate(BACK)                                      # the next heartbeat
    page.wait_for_timeout(150)
    assert (page.evaluate(DRAWN), page.evaluate(QUICKSWAP)["says"], page.evaluate(NOTICE)) == (["57"], "", "")


def test_a_box_fcc_didnt_answer_for_says_so_and_its_feeds_can_be_asked_for_again(feeds):
    page = feeds
    _open(page, OTHER)
    page.evaluate("(a) => { window.__answers = a; }", SILENT)
    page.evaluate("(b) => window.openManage(b)", BOX)
    page.wait_for_timeout(60)
    _show(page)
    _try_again(page).wait_for(timeout=2000)
    assert "FCC didn't answer" in page.evaluate(NOTICE) and BOX in page.evaluate(NOTICE) and not page.evaluate(SEEN)["save"]
    page.evaluate("(a) => { window.__answers = a; }", GOOD)
    _try_again(page).click()
    page.wait_for_function("() => document.querySelectorAll('#feeds-rows select.feeds-select').length === 4")
    assert page.evaluate(SEEN)["slots"] == ["XL-4", "", "PRINTER:XL", ""]


def test_spoolmans_silence_is_still_called_spoolmans(feeds):
    """A pin: the route says so, FCC itself having answered."""
    page = feeds
    _open(page, BOX, **{"/api/get_contents": {"status": 502, "body": {"error": "a made-up reason"}}})
    assert "Spoolman didn't answer" in page.evaluate(NOTICE) and "FCC didn't" not in page.evaluate(NOTICE)


def test_the_keys_of_a_boxs_window_are_its_own_after_a_toolheads(heads):
    """The toolhead's tiles, hidden, still took them: an arrow left the keyboard on the page, and a Q did nothing."""
    page = heads
    _head(page, "RCOI-1", **_holds(57))
    _open(page, BOX)
    page.evaluate("""() => { document.getElementById('manageModal').classList.add('show'); window.__q = 0;
        window.addEventListener('keydown', (e) => { if (e.key === 'q') window.__q += 1; }); document.getElementById('feeds-toggle-btn').focus(); }""")
    for k in ("ArrowDown", "ArrowRight", "ArrowUp", "q"):
        page.keyboard.press(k)
        assert page.evaluate("() => document.activeElement.id") == "feeds-toggle-btn", k
    assert page.evaluate("() => window.__q") == 1


@pytest.mark.parametrize("late", ["the window's own", "a heartbeat's"])
def test_the_tile_the_keyboard_is_on_keeps_it(heads, late):
    """An answer asked for before the arrows were used drew the grid again under them."""
    page = heads
    _head(page, "RCOI-1", **_holds(57))
    if late == "the window's own":
        _draw(page, False, **{**_holds(57), "/api/printer_map": {**RCOI, "held": "late"}})
        _draw(page, True, **_holds(57))
    else:
        _draw(page, True, **_holds(99, held="late"))
    page.keyboard.press("ArrowRight")
    on = "() => [document.activeElement.dataset.spoolId, document.querySelectorAll('.fcc-qs-slot.kb-active').length]"
    assert page.evaluate(on) == ["57", 1]
    page.evaluate("(a) => { window.__answers = a; window.__let.late(); }", {**GOOD, **FEEDS_IT, **_holds(99)})
    page.wait_for_timeout(60)
    assert page.evaluate(on) == ["57", 1]
    page.evaluate("() => document.activeElement.blur()")
    _draw(page, True, **_holds(99))
    assert page.evaluate(DRAWN) == ["99"], "the next heartbeat"


# --- "Bind a Slot": every box's slots, to link one to the toolhead or to unlink one ----------------

PICKER_CSS = """.d-flex { display: flex } .flex-column { flex-direction: column } .justify-content-between { justify-content: space-between }
.align-items-center { align-items: center } .py-2 { padding: 8px 0 } .position-fixed { position: fixed } .top-50 { top: 20% } .start-50 { left: 20% }"""
SMALL_LIST = PICKER_CSS + "#fcc-bind-picker-list { max-height: 200px !important; overflow-y: auto !important; }"
FORTY = [(str(n), None) for n in range(1, 21)] + [(str(n), "XL-1") for n in range(21, 41)]
ROWS_SAY = """() => Array.from(document.querySelectorAll('.fcc-bind-picker-item')).map((r) => r.innerText.replace(/\\s+/g, ' ').trim())"""
TOP = "() => document.getElementById('fcc-bind-picker-list').scrollTop"
LIT = "() => { const r = document.querySelector('.fcc-bind-picker-item.kb-active'); return r ? r.innerText.match(/slot (\\w+)/)[1] : null; }"
IN_SIGHT = """() => { const a = document.querySelector('.fcc-bind-picker-item.kb-active').getBoundingClientRect(),
    b = document.getElementById('fcc-bind-picker-list').getBoundingClientRect(); return a.top >= b.top - 1 && a.bottom <= b.bottom + 1; }"""
BEHIND = """() => { const b = document.createElement('button'); b.id = 'behind';
    b.style.cssText = 'position:fixed; inset:0; width:100vw; height:100vh; z-index:1;'; window.__behind = 0;
    ['pointerdown', 'mousedown', 'click'].forEach((t) => b.addEventListener(t, () => { window.__behind += 1; }));
    document.body.appendChild(b); }"""


def _listed(*slots):
    return {"/api/dryer_boxes/slots": {"body": {"slots": [{"box": BOX, "slot": s, "target": t} for s, t in slots]}}}


def _picker(page):
    """The list of slots, up, and any key that opened it long gone."""
    page.evaluate("() => window.openBindSlotPicker()")
    page.locator("#fcc-bind-picker-overlay").wait_for(state="visible")
    page.locator(".fcc-bind-picker-item").first.wait_for()


def _press(page, at, count=1):
    page.mouse.move(*at)
    page.mouse.down(click_count=count)
    page.mouse.up(click_count=count)


@pytest.mark.parametrize("press, sends", [
    ("[data-idx='1'] .fcc-bind-picker-unbind", ("2", None)),              # its row stays there, which links it
    ("[data-idx='0'] > div:first-child", ("1", "RCOI-2")),                # the list closes
    ("#fcc-bind-picker-close", None),
], ids=["Unbind", "a slot picked", "its ✕"])
def test_a_double_click_in_the_list_of_slots_changes_one(heads, press, sends):
    """The second press linked the slot just unlinked, or pressed what lay behind the list, unasked."""
    page = heads
    _head(page, "RCOI-2", **_listed(("1", None), ("2", "XL-1"), ("3", "XL-2")))
    page.add_style_tag(content=PICKER_CSS)
    page.evaluate(BEHIND)
    page.evaluate("() => window.openBindSlotPicker()")
    button = page.locator(press if press.startswith("#") else f".fcc-bind-picker-item{press}")
    button.wait_for()
    page.wait_for_timeout(750)
    b = button.bounding_box()
    at = (b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    want = [["PUT", f"/api/dryer_box/Bin%202/bindings/{sends[0]}", {"target": sends[1]}]] if sends else []
    _press(page, at)
    page.wait_for_timeout(150)
    _press(page, at, count=2)
    page.wait_for_timeout(60)
    assert (page.evaluate("() => window.__sent"), page.evaluate("() => window.__behind")) == (want, 0)
    page.wait_for_timeout(600)
    _press(page, at)
    page.wait_for_timeout(60)
    assert len(page.evaluate("() => window.__sent")) + page.evaluate("() => window.__behind") > len(want), "a press of its own, later, is a person's"


def test_a_key_on_the_lists_close_button_holds_no_press_of_the_mouse(heads):
    page = heads
    _head(page, "RCOI-2", **_listed(("1", "XL-1")))
    page.add_style_tag(content=PICKER_CSS)
    page.evaluate(BEHIND)
    page.evaluate("() => window.openBindSlotPicker()")
    page.locator(".fcc-bind-picker-item").wait_for()
    page.wait_for_timeout(750)
    b = page.locator("#fcc-bind-picker-overlay h5").bounding_box()
    at = (b["x"] + 5, b["y"] + 5)
    _press(page, at)                                         # on its title: it stays open
    page.locator("#fcc-bind-picker-close").focus()
    page.keyboard.press("Space")
    page.locator("#fcc-bind-picker-overlay").wait_for(state="hidden")
    assert page.evaluate("() => window.__behind") == 0
    _press(page, at)
    assert page.evaluate("() => window.__behind") > 0


def test_a_double_click_that_opens_the_list_of_slots_links_none(heads):
    """The list came up under the pointer between its two presses, and a slot in it takes one press.
    Its first covers the page here, the worst place it can come up."""
    page = heads
    _head(page, "RCOI-2", **_listed(("1", "XL-1")))
    page.add_style_tag(content=PICKER_CSS + ".fcc-bind-picker-item { position: fixed; inset: 0; z-index: 30000; }")
    b = page.locator("#quickswap-empty button").bounding_box()
    at = (b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    _press(page, at)
    page.locator(".fcc-bind-picker-item").wait_for()
    _press(page, at, count=2)
    page.wait_for_timeout(60)
    assert page.evaluate("() => window.__sent") == []
    page.wait_for_timeout(700)
    _press(page, at)
    page.wait_for_timeout(60)
    assert len(page.evaluate("() => window.__sent")) == 1


@pytest.mark.parametrize("button, key", [("#quickswap-bind-slot-btn", "Enter"), ("#quickswap-empty button", "Enter"), ("#quickswap-bind-slot-btn", "Space")])
def test_a_double_press_of_a_key_that_opens_the_list_of_slots_links_none(heads, button, key):
    """The first opens it, with its first slot lit and the keyboard in its search; an Enter linked it."""
    page = heads
    _head(page, "RCOI-2", **_listed(("1", None), ("2", "XL-1")))
    page.locator(button).focus()
    page.keyboard.press(key)
    page.locator(".fcc-bind-picker-item").first.wait_for()
    page.wait_for_timeout(200)
    page.keyboard.press(key)
    page.wait_for_timeout(60)
    assert (page.evaluate("() => window.__sent"), page.locator("#fcc-bind-picker-search").input_value()) == ([], "")
    page.wait_for_timeout(600)
    page.keyboard.press("Enter")                             # a press of its own
    page.wait_for_timeout(60)
    assert page.evaluate("() => window.__sent") == [["PUT", "/api/dryer_box/Bin%202/bindings/1", {"target": "RCOI-2"}]]


@pytest.mark.parametrize("second", ["pressed again", "held down"])
def test_a_double_shift_delete_unlinks_one_slot(heads, second):
    """The slot unlinked stays where it is, in a search for its toolhead too, where the next one came
    under the highlight."""
    page = heads
    _head(page, "RCOI-2", **_listed(("1", None), ("2", "XL-1"), ("3", "XL-1")))
    _picker(page)
    page.keyboard.type("xl-1")
    page.keyboard.down("Shift")
    page.keyboard.down("Delete")
    for _ in range(3 if second == "held down" else 1):
        page.wait_for_timeout(300)
        if second == "pressed again":
            page.keyboard.up("Delete")
        page.keyboard.down("Delete")
    page.wait_for_timeout(60)
    one = ["PUT", "/api/dryer_box/Bin%202/bindings/2", {"target": None}]
    assert page.evaluate("() => window.__sent") == [one]
    assert page.evaluate(LIT) == "2" and "unbound" in page.evaluate(ROWS_SAY)[0]
    page.keyboard.up("Delete")
    page.wait_for_timeout(700)
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Delete")                            # a press of its own, on a slot of its own
    page.wait_for_timeout(60)
    assert page.evaluate("() => window.__sent") == [one, ["PUT", "/api/dryer_box/Bin%202/bindings/3", {"target": None}]]


@pytest.mark.parametrize("then", ["closed", "another one's window", "a dryer box's window", "a dryer box's, not read yet"])
def test_the_list_of_slots_comes_up_only_in_the_window_it_was_asked_in(heads, then):
    """Answered once that had gone, it stood open in the next one, linking slots to the toolhead before."""
    page = heads
    listed = _listed(("1", None))
    _head(page, "RCOI-2", **listed)
    page.evaluate("(a) => { window.__answers = a; window.openBindSlotPicker(); }",
                  {**GOOD, **FEEDS_IT, "/api/dryer_boxes/slots": {**listed["/api/dryer_boxes/slots"], "held": "list"}})
    if then == "closed":                                     # and the same one opened again
        page.evaluate("() => { modals.manageModal.hide = () => {}; window.closeManage(); window.closeBindSlotPicker(); }")
        _head(page, "RCOI-2")
    elif then == "a dryer box's, not read yet":
        page.evaluate("(a) => { window.__answers = a; }", {**GOOD, "/api/get_contents": {"body": [], "held": "it"}})
        page.evaluate("(b) => { window.openManage(b); window.__let.list(); }", BOX)
        page.wait_for_timeout(60)
        assert not page.locator("#fcc-bind-picker-overlay").is_visible()
        assert page.evaluate("() => document.activeElement.id") != "fcc-bind-picker-search"
        page.evaluate("() => window.__let.it()")
        page.wait_for_timeout(60)
    elif then == "a dryer box's window":
        _open(page, BOX)
    else:
        _head(page, "RCOI-1")
    page.evaluate("() => window.__let.list()")
    page.wait_for_timeout(60)
    if then.startswith("a dryer box's"):
        _head(page, "RCOI-1")
    assert not page.locator("#fcc-bind-picker-overlay").is_visible()
    page.evaluate("(a) => { window.__answers = a; window.openBindSlotPicker(); }", {**GOOD, **FEEDS_IT, **listed})
    page.locator(".fcc-bind-picker-item").wait_for(timeout=3000)
    _open(page, BOX)                                         # and one that is up goes with its window
    _head(page, "RCOI-1")
    assert not page.locator("#fcc-bind-picker-overlay").is_visible()


@pytest.mark.parametrize("older", ["held", "never"], ids=["its slots", "that FCC didn't answer"])
def test_an_older_list_of_slots_is_never_drawn_over_a_newer_one(heads, older):
    """Asked for twice, the first answered last: the highlight went back to the first slot, which an
    Enter then linked, or "FCC didn't answer" stood where the slots had been."""
    page = heads
    listed = _listed(("1", None), ("2", None), ("3", None))
    _head(page, "RCOI-2", **listed)
    late = "never" if older == "never" else {**_listed(("1", None))["/api/dryer_boxes/slots"], "held": "list"}
    page.evaluate("(a) => { window.__answers = a; window.openBindSlotPicker(); }", {**GOOD, **FEEDS_IT, "/api/dryer_boxes/slots": late})
    page.evaluate("(a) => { window.__answers = a; window.openBindSlotPicker(); }", {**GOOD, **FEEDS_IT, **listed})
    page.locator(".fcc-bind-picker-item").first.wait_for()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    page.evaluate("() => { if (window.__let.list) window.__let.list(); }")
    page.wait_for_timeout(200)
    assert (page.evaluate(LIT), page.locator(".fcc-bind-picker-item").count()) == ("3", 3)
    page.keyboard.press("Enter")
    page.wait_for_timeout(60)
    assert page.evaluate("() => window.__sent") == [["PUT", "/api/dryer_box/Bin%202/bindings/3", {"target": "RCOI-2"}]]


def test_an_older_list_of_slots_is_better_than_why_a_newer_one_couldnt_be_read(heads):
    page = heads
    listed = _listed(("1", None), ("2", None))
    _head(page, "RCOI-2", **listed)
    page.evaluate("(a) => { window.__answers = a; window.openBindSlotPicker(); }",
                  {**GOOD, **FEEDS_IT, "/api/dryer_boxes/slots": {**listed["/api/dryer_boxes/slots"], "held": "list"}})
    page.evaluate("(a) => { window.__answers = a; window.openBindSlotPicker(); }", {**GOOD, **FEEDS_IT, "/api/dryer_boxes/slots": UNREAD})
    page.locator("#fcc-bind-picker-list", has_text="⚠️").wait_for()
    page.evaluate("() => window.__let.list()")
    page.wait_for_timeout(60)
    assert page.locator(".fcc-bind-picker-item").count() == 2 and page.evaluate(LIT) == "1"


@pytest.mark.parametrize("key, sends", [("Enter", "RCOI-2"), ("Shift+Delete", None)])
@pytest.mark.parametrize("how", ["feeds it already", "its link refused", "its unlink refused"])
def test_the_lit_slot_is_the_one_clicked(heads, how, key, sends):
    """A click that changed nothing left the first slot lit, and the next key acted on the one clicked."""
    page = heads
    _head(page, "RCOI-2", **_listed(("1", "XL-1"), ("2", None), ("3", "RCOI-2" if how == "feeds it already" else "XL-3")))
    page.add_style_tag(content=PICKER_CSS)
    _picker(page)
    page.wait_for_timeout(750)
    page.evaluate("() => { window.__answers['PUT 3'] = { status: 502, body: { msg: 'made up' } }; }")
    page.locator(".fcc-bind-picker-item[data-idx='2'] " + (".fcc-bind-picker-unbind" if "unlink" in how else "> div:first-child")).click()
    page.wait_for_timeout(750)
    assert page.evaluate(LIT) == "3" and page.evaluate("() => window.__sent.splice(0).length") == (0 if how == "feeds it already" else 1)
    page.locator("#fcc-bind-picker-search").focus()
    page.keyboard.press("ArrowUp")
    page.keyboard.press(key)
    page.wait_for_timeout(60)
    assert page.evaluate("() => window.__sent") == ([["PUT", "/api/dryer_box/Bin%202/bindings/2", {"target": sends}]] if sends else []), "from there, the arrows go on"


def test_the_list_asked_for_again_while_it_is_up_goes_until_it_is_read(heads):
    """A printer's list, a toolhead picked in it: its title went back to the first toolhead over the rows of
    the one picked, and a click took a slot from that one."""
    page = heads
    listed = _listed(("1", None), ("2", "RCOI-2"))
    _head(page, "RCOI", **listed)
    page.add_style_tag(content=PICKER_CSS)
    _picker(page)
    page.locator("#fcc-bind-picker-toolhead-select").select_option("RCOI-2")
    assert "already feeds" in page.evaluate(ROWS_SAY)[1]
    page.evaluate("(a) => { window.__answers = a; window.openBindSlotPicker(); }",
                  {**GOOD, **FEEDS_IT, "/api/dryer_boxes/slots": {**listed["/api/dryer_boxes/slots"], "held": "list"}})
    assert not page.locator("#fcc-bind-picker-overlay").is_visible()
    page.evaluate("() => window.__let.list()")
    page.locator("#fcc-bind-picker-overlay").wait_for(state="visible")
    assert (page.evaluate(ROWS_SAY)[1], page.evaluate("() => document.activeElement.id")) == ("Bin 2 slot 2 → RCOI-2 🔗✖ Unbind", "fcc-bind-picker-search")


@pytest.mark.parametrize("root", [16, 20], ids=["Standard", "Extra Large"])
def test_a_row_keeps_its_height_once_its_unbind_button_goes(heads, root):
    """The rows below it moved up under the pointer, by the 6 px the button is taller than the words.
    Bootstrap's sizes are written in here."""
    page = heads
    _head(page, "RCOI-2", **_listed(("1", "XL-1"), ("2", "XL-2")))
    page.add_style_tag(content=PICKER_CSS + f"""* {{ box-sizing: border-box }} html {{ font-size: {root}px }} body {{ line-height: 1.5 }}
        .btn-sm {{ display: inline-block; border: 1px solid; padding: .25rem .5rem; font-size: .875rem; line-height: 1.5 }} .small {{ font-size: .875em }}
        .py-2 {{ padding-top: .5rem; padding-bottom: .5rem }} .border-bottom {{ border-bottom: 1px solid }} #fcc-bind-picker-overlay {{ width: 700px }}""")
    _picker(page)
    heights = "() => Array.from(document.querySelectorAll('.fcc-bind-picker-item')).map((r) => r.getBoundingClientRect().height)"
    was = page.evaluate(heights)
    button = page.locator(".fcc-bind-picker-unbind").first.bounding_box()["height"]
    assert was[0] >= button + root + 1, "it holds its button"
    page.keyboard.press("Shift+Delete")
    page.wait_for_timeout(60)
    assert "unbound" in page.evaluate(ROWS_SAY)[0] and page.evaluate(heights) == was


@pytest.mark.parametrize("by", ["Shift+Del", "the mouse"])
def test_a_slot_unlinked_stays_where_it_is(heads, by):
    """FCC lists the slots that feed nothing first, and the list was read again: it moved under the pointer
    and the highlight, where the next click or Enter linked another slot."""
    page = heads
    listed = _listed(*FORTY)
    listed["/api/dryer_boxes/slots"]["body"]["slots"][:0] = [{"box": OTHER, "slot": "35", "target": "XL-1"}]      # another box's slot of that name
    _head(page, "RCOI-2", **listed)
    page.add_style_tag(content=SMALL_LIST)
    _picker(page)
    for _ in range(35):
        page.keyboard.press("ArrowDown")
    assert page.evaluate(LIT) == "35"
    was, rows, reads = page.evaluate(TOP), page.evaluate(ROWS_SAY), page.evaluate("() => window.__got.length")
    page.evaluate("(a) => { window.__answers = a; }", {**GOOD, **FEEDS_IT, "/api/dryer_boxes/slots": UNREAD})
    if by == "Shift+Del":
        page.keyboard.press("Shift+Delete")
    else:
        page.locator(".fcc-bind-picker-item[data-idx='35'] .fcc-bind-picker-unbind").click()
        page.locator("#fcc-bind-picker-search").focus()
    page.wait_for_timeout(80)
    want = [r.replace("→ XL-1 🔗✖ Unbind", "◦ unbound") if n == 35 else r for n, r in enumerate(rows)]
    assert (page.evaluate(ROWS_SAY), page.evaluate(TOP), page.evaluate(LIT)) == (want, was, "35")
    assert not [u for u in page.evaluate("(n) => window.__got.slice(n)", reads) if "dryer_boxes" in u]
    page.keyboard.press("Enter")
    page.wait_for_timeout(60)
    assert page.evaluate("() => window.__sent") == [["PUT", "/api/dryer_box/Bin%202/bindings/35", {"target": x}] for x in (None, "RCOI-2")]


def test_the_arrows_keep_the_lit_slot_in_sight(heads):
    """More slots than the list has room for: the highlight went out of sight, and an Enter linked it."""
    page = heads
    _head(page, "RCOI-2", **_listed(*FORTY))
    page.add_style_tag(content=SMALL_LIST)
    _picker(page)
    for _ in range(12):
        page.keyboard.press("ArrowDown")
    assert page.evaluate(LIT) == "13" and page.evaluate(IN_SIGHT)
    for _ in range(13):
        page.keyboard.press("ArrowUp")
    assert page.evaluate(LIT) == "40" and page.evaluate(IN_SIGHT), "from the first, up goes to the last"


@pytest.mark.parametrize("did", ["opened again", "typed", "another toolhead"])
def test_a_list_that_starts_at_its_first_slot_shows_it(heads, did):
    """The browser keeps how far a list was scrolled: the highlight went back to the first slot, out of
    sight, and an Enter linked it."""
    page = heads
    _head(page, "RCOI" if did == "another toolhead" else "RCOI-2", **_listed(*FORTY))      # a printer's window lists its toolheads to pick from
    page.add_style_tag(content=SMALL_LIST)
    _picker(page)
    for _ in range(30):
        page.keyboard.press("ArrowDown")
    assert page.evaluate(TOP) > 400
    if did == "opened again":
        page.keyboard.press("Escape")
        _picker(page)
    elif did == "typed":
        page.keyboard.press("b")
    else:
        page.locator("#fcc-bind-picker-toolhead-select").select_option("RCOI-2")
    assert page.evaluate(LIT) == "1" and page.evaluate(IN_SIGHT)


@pytest.mark.parametrize("scrolled", ["fcc-bind-picker-list", "fcc-bind-picker-overlay"], ids=["the list", "all of it, on a low screen"])
@pytest.mark.parametrize("key, sends", [("Enter", "RCOI-2"), ("Shift+Delete", None)])
def test_a_key_acts_on_the_lit_slot_only_in_sight(heads, key, sends, scrolled):
    """The wheel took the list elsewhere: the press linked, or unlinked, a slot nobody saw. It shows it
    now, and a double press's second does no more."""
    page = heads
    _head(page, "RCOI-2", **_listed(*FORTY[20:], *FORTY[:20]))
    page.add_style_tag(content=SMALL_LIST + ("#fcc-bind-picker-overlay { max-height: 90px !important; overflow-y: auto !important; }" if "overlay" in scrolled else ""))
    _picker(page)
    page.wait_for_timeout(750)
    in_sight = IN_SIGHT.replace("fcc-bind-picker-list", scrolled)
    assert page.evaluate(in_sight)
    page.evaluate("(id) => { const el = document.getElementById(id); el.scrollTop = el.scrollTop ? 0 : 60; }", scrolled)      # just above the list, behind its search
    assert not page.evaluate(in_sight)
    page.keyboard.press(key)
    page.wait_for_timeout(150)
    page.keyboard.press(key)
    page.wait_for_timeout(60)
    assert (page.evaluate("() => window.__sent"), page.evaluate(LIT), page.evaluate(in_sight)) == ([], "21", True)
    page.wait_for_timeout(700)
    page.keyboard.press(key)                                 # a press of its own
    page.wait_for_timeout(60)
    assert page.evaluate("() => window.__sent") == [["PUT", "/api/dryer_box/Bin%202/bindings/21", {"target": sends}]]


def test_a_list_opened_again_shows_what_fcc_has_now(heads):
    """Not what this page saved before: the slot was given to another toolhead elsewhere since."""
    page = heads
    _head(page, "RCOI-2", **_listed(("1", None), ("2", "XL-1")))
    _picker(page)
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Shift+Delete")
    page.wait_for_timeout(60)
    assert "unbound" in page.evaluate(ROWS_SAY)[1]
    page.keyboard.press("Escape")
    page.evaluate("(a) => { window.__answers = a; }", {**GOOD, **FEEDS_IT, **_listed(("1", None), ("2", "XL-3"))})
    _picker(page)
    assert "→ XL-3" in page.evaluate(ROWS_SAY)[1]


@pytest.mark.parametrize("next_list", ["up", "on its way"])
def test_a_link_answered_late_closes_no_other_list_and_shows_in_it(heads, next_list):
    """Its answer closed whatever list was up by then: the next toolhead's, or one the person had just
    asked for, whose button then seemed to do nothing. Read before the link was saved, that list said the
    slot fed nothing, and an Enter took it from where it had just gone."""
    page = heads
    listed = _listed(*FORTY)
    _head(page, "RCOI-2", **listed)
    page.add_style_tag(content=SMALL_LIST)
    _picker(page)
    page.evaluate("(a) => { window.__answers = a; }", {**GOOD, **FEEDS_IT, "PUT 1": {"body": {"slot_targets": {}, "warnings": []}, "held": "put"}})
    page.keyboard.press("Enter")
    page.keyboard.press("Escape")
    held = {"held": "list"} if next_list == "on its way" else {}
    _head(page, "RCOI-1", **{"/api/dryer_boxes/slots": {**listed["/api/dryer_boxes/slots"], **held}})
    page.evaluate("() => window.openBindSlotPicker()")
    page.wait_for_timeout(60)
    if next_list == "up":
        page.evaluate("() => { document.getElementById('fcc-bind-picker-list').scrollTop = 700; }")
    was = page.evaluate(TOP)
    page.evaluate("(a) => { window.__answers = a; window.__let.put(); }", {**GOOD, **FEEDS_IT, "/api/dryer_boxes/slots": UNREAD})
    page.wait_for_timeout(60)
    page.evaluate("() => { if (window.__let.list) window.__let.list(); }")
    page.locator("#fcc-bind-picker-overlay").wait_for(state="visible", timeout=2000)
    assert page.locator("#fcc-bind-picker-toolhead").inner_text() == "RCOI-1"
    rows = page.evaluate(ROWS_SAY)
    assert len(rows) == 40 and "→ RCOI-2" in rows[0], rows[:2]
    assert (page.evaluate(LIT), page.evaluate(TOP)) == ("1", was), "it moved nothing"
    page.wait_for_timeout(750)
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")                             # its own answer closes it
    page.locator("#fcc-bind-picker-overlay").wait_for(state="hidden", timeout=2000)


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
        _open(page, BOX, **({"Bin%202/bindings": UNREAD} if tone == "error" else {}))
        page.evaluate("() => window.__let.save()")
        page.wait_for_timeout(60)
        assert (page.evaluate(STATUS), page.evaluate(SEEN)["save"]) == ("", tone == "success")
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
    page.wait_for_function("() => !document.getElementById('feeds-save-btn').disabled", timeout=3000)
    assert "Save again to send" in page.evaluate(STATUS)


@pytest.mark.parametrize("then", ["another box is opened", "its window is closed"])
@pytest.mark.parametrize("what", ["PUT bindings", "PUT slot_order"])
def test_a_save_fcc_never_answered_says_where_to_look_once_its_section_is_gone(feeds, what, then):
    """"Save again to send them again": opened again, the box shows the feeds FCC has, and that is what
    a Save sends."""
    page = feeds
    _open(page, OTHER, **{what: "never"})
    page.evaluate("() => { window.__toasts = []; window.saveFeedsSection(); }")
    if then == "its window is closed":
        page.evaluate("() => { modals.manageModal.hide = () => {}; window.closeManage(); }")
    else:
        _open(page, BOX, **{what: "never"})
    page.wait_for_function("() => window.__toasts.some((t) => t.msg.includes(\"FCC didn't answer\"))", timeout=3000)
    said = " ".join(t["msg"] for t in page.evaluate("() => window.__toasts"))
    assert f"Open {OTHER}'s Feeds to see what FCC has." in said and "Save again" not in said, said


@pytest.mark.parametrize("held", ["PUT bindings", "PUT slot_order"])
def test_the_same_box_opened_again_while_its_save_is_out_waits_for_it(feeds, held):
    """Its label scanned again, say. Its feeds were read before the Save had landed and drawn as they
    were, "✅ Saved" came under them, and the next Save wrote the old ones back."""
    page = feeds
    _open(page, BOX, **{held: {"body": {"slot_targets": {"1": "XL-2"}, "warnings": [], "order": "rtl"}, "held": "save"}})
    page.evaluate("() => { window.__toasts = []; window.saveFeedsSection(); }")
    page.wait_for_timeout(30)
    page.evaluate("(id) => { window.__got = []; window.openManage(id); }", BOX)
    page.wait_for_timeout(60)
    seen = page.evaluate(SEEN)
    assert (seen["slots"], seen["save"], seen["rows"]) == ([], False, "Reading Bin 2's feeds…"), seen
    assert not [u for u in page.evaluate("() => window.__got") if u.endswith("/bindings")], "read before its Save was answered"
    saved = {"body": {"slot_targets": {"1": "XL-2"}, "slot_order": "ltr"}}
    page.evaluate("(a) => { window.__answers = a; window.__let.save(); }", {**GOOD, "Bin%202/bindings": saved})
    page.wait_for_function("() => document.querySelectorAll('#feeds-rows select.feeds-select').length === 4", timeout=3000)
    seen = page.evaluate(SEEN)
    assert (seen["slots"], seen["order"], seen["save"], page.evaluate(STATUS)) == (["XL-2", "", "", ""], "ltr", True, ""), seen
    assert any(f"Saved feeds for {BOX}" in t["msg"] for t in page.evaluate("() => window.__toasts"))


@pytest.mark.parametrize("moved", [False, True], ids=["the keyboard on Save", "moved on meanwhile"])
def test_a_box_has_one_save_out_at_a_time(feeds, moved):
    """Two could land in either order. Another box's is its own."""
    page = feeds
    _open(page, BOX, **{"PUT bindings": {"body": {"slot_targets": {"1": "XL-4"}, "warnings": []}, "held": "save"}})
    _show(page)
    page.locator("#feeds-save-btn").focus()
    page.keyboard.press("Enter")
    assert page.locator("#feeds-save-btn").is_disabled() and page.evaluate(STATUS) == "Saving…"
    assert [s[1] for s in _save(page)] == ["/api/dryer_box/Bin%202/bindings"], "a second one went out"
    if moved:
        page.locator("#feeds-rows .feeds-combo-input").nth(1).focus()
    page.evaluate("() => window.__let.save()")
    page.wait_for_function("() => !document.getElementById('feeds-save-btn').disabled", timeout=3000)
    assert page.evaluate(STATUS) == "✅ Saved 1 binding(s)"
    assert page.evaluate("() => document.activeElement.id || document.activeElement.dataset.slot") == ("2" if moved else "feeds-save-btn")
    assert [s[1] for s in _save(page)] == ["/api/dryer_box/Bin%202/slot_order", "/api/dryer_box/Bin%202/bindings"]


def test_a_save_that_is_out_holds_up_no_other_boxs(feeds):
    page = feeds
    _open(page, BOX, **{"PUT bindings": {"body": {"slot_targets": {}}, "held": "save"}})
    page.evaluate("() => window.saveFeedsSection()")
    _open(page, OTHER)
    seen = page.evaluate(SEEN)
    assert (seen["slots"], seen["save"]) == (["XL-1", "XL-2", "XL-3", "XL-5"], True), seen
    assert [s[1] for s in _save(page)][1:] == ["/api/dryer_box/PM-DB-XL-L/bindings", "/api/dryer_box/PM-DB-XL-L/slot_order"]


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


def test_a_fed_slot_past_the_boxs_count_is_shown_and_kept(feeds):
    """Its Max Spools raised in another browser, or lowered under a slot that feeds something: only
    as many slots as the page counted were drawn, and a Save, which sends those, cleared the rest."""
    page = feeds
    odd = "<b>7</b>"                                         # a hand edit
    fed = {"1": "XL-4", "6": None, "11": "XL-1", "5": "PRINTER:XL", odd: "XL-2"}
    _open(page, BOX, **{"Bin%202/bindings": {"body": {"slot_targets": fed, "slot_order": "ltr"}}})
    assert page.evaluate(SEEN)["slots"] == ["XL-4", "", "", "", "PRINTER:XL", "XL-1", "XL-2"]
    assert page.locator("#feeds-rows .badge").all_text_contents() == [f"Slot {n}" for n in (1, 2, 3, 4, 5, 11, odd)]
    assert _save(page)[0][2] == {"slot_targets": {"1": "XL-4", "2": None, "3": None, "4": None, "5": "PRINTER:XL", "11": "XL-1", odd: "XL-2"}}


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


def test_escape_keeps_the_toolhead_whatever_was_typed(feeds):
    """A pin."""
    page = feeds
    _boxes(page).nth(0).click()
    page.keyboard.type("xl-2")
    page.keyboard.press("Escape")
    assert (page.evaluate(SEEN)["slots"][0], page.evaluate(SEEN)["boxes"][0], _lists(page)) == ("XL-4", "XL-4 — Toolhead 4 on XL", [False] * 4)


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


@pytest.mark.parametrize("did, slot", [("typed", "XL-2"), ("arrows", "XL-1"), ("typed after an arrow", "XL-2"), ("looked", "XL-4"), ("typed nothing it has", "XL-4"),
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
    elif did == "typed after an arrow":                      # the list is drawn again: its lit row is gone
        page.keyboard.press("ArrowDown")
        page.keyboard.type("xl-2")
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


ALIKE = {"XL": [{"location_id": f"XL-{n + 1}", "position": n} for n in range(10)], "A": [{"location_id": "AXL-2", "position": 0}],
         "Solo": [{"location_id": "SOLO", "position": 0}]}


@pytest.mark.parametrize("leave", ["Enter", "Tab", "Save"])
@pytest.mark.parametrize("typed", ["xl-1", "solo", "xl-2 "], ids=["XL-10 is there", "its printer's pool is there", "AXL-2 comes first"])
def test_a_toolheads_whole_id_names_it_alone(feeds, typed, leave):
    """Others hold it in their name, so it counted as several: the slot kept the toolhead it had, and
    Save said "✅ Saved". Enter took the first of them (a pin where that is the one typed)."""
    page = feeds
    _open(page, BOX, **{"/api/printer_map": {"body": {"printers": ALIKE}}})
    _show(page)
    page.locator("#feeds-rows .feeds-combo-input").nth(0).click()
    page.keyboard.type(typed)
    if leave == "Save":
        page.locator("#feeds-save-btn").click()
    else:
        page.keyboard.press(leave)
    assert page.evaluate(SEEN)["slots"][0] == typed.strip().upper()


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
