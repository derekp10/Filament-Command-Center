"""The Location Manager's place window draws what a place and a spool are called as text,
and its group headings say what a place is by its Type (Group 71.2 and 71.3).

- Its title put the LocationID and the Type into its HTML as they came, and so did the
  READY TO SLOT card a spool's colour, brand and material, and the Feeds list a toolhead's
  id and a printer's name.
- A list of several places (a printer's toolheads, a room's boxes) heads each group with
  🖨️ or 📦. It guessed from words in the id (PRINTER, CORE, XL, MK): opening the Core One
  INDX (RCOI) put 📦 over its toolheads, and a dryer box called PM-DB-XL-L got 🖨️. The
  row's Type says it now. Manage / View carried the id between quotes in its onclick, so an
  apostrophe in it left a dead button.
- A place is found whatever the case of its id, as the server finds it: a spool's Location
  is Spoolman's own text, and a scan's answer and the heartbeat give an id in capitals.
  A 📍 badge saying "lr-mdb-1" opened nothing, with a console line only; one FCC doesn't
  have says so now.

Hermetic: the REAL modules and the window's real markup in `isolated_page` (through
test_scanner_safe_dialogs_61_js's `page61`), `fetch` answering in the page, so it runs
under --offline. RED on 03e6524b, but for the cases named as pins.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from test_scanner_safe_dialogs_61_js import page61  # noqa: F401  (page61: the fixture)

HUB = Path(__file__).resolve().parent.parent
GLOBAL_CSS = HUB / "static" / "css" / "global.css"
LOC_TEMPLATE = HUB / "templates" / "components" / "modals_loc_mgr.html"

PLACE = "O'Brien <b>Shelf</b>"
COLOUR = "Robin's <egg>Egg</egg> & Blue"

STUBS = r"""() => {
    window.QRCode = function (el, o) { el.dataset.qrText = o.text; el.appendChild(document.createElement('canvas')); };
    window.QRCode.CorrectLevel = { L: 1 };
    window.__toasts = [];
    window.__opened = [];
    window.__shown = 0;
    window.__contents = [];
    window.__scan = null;
    modals.manageModal = { show: () => { window.__shown += 1; }, hide: () => {} };
    // Every toast: a bare showToast(...) in a module is inv_core.js's own, which appends
    // the toast and then hands its end to setTimeout: read it there.
    const plainTimeout = window.setTimeout;
    window.setTimeout = function (fn, ms, ...rest) {
        if (typeof fn === 'function' && fn.name === 'dismiss') {
            const box = document.getElementById('toast-container');
            const el = box && box.lastElementChild;
            if (el) window.__toasts.push({ msg: el.innerText, type: (el.className.match(/toast-(\w+)/g) || []).pop(), ms });
        }
        return plainTimeout.call(window, fn, ms, ...rest);
    };
    const json = (body, ok = true) => Promise.resolve({ ok, status: ok ? 200 : 502, headers: { get: () => null },
        json: () => Promise.resolve(JSON.parse(JSON.stringify(body))) });
    window.fetch = (url) => {
        const u = String(url);
        if (u.startsWith('/api/get_contents')) return json(window.__contents);
        if (u.startsWith('/api/printer_map')) return json({ printers: window.__printers || {} });
        if (u.includes('/bindings')) return json({ slot_targets: window.__targets || {}, slot_order: 'ltr' });
        if (u.startsWith('/api/identify_scan')) return json(window.__scan || {});
        return json({ success: true });
    };
    document.getElementById('manageModal').classList.add('show');
    state.locationsLoaded = true;
    state.heldSpools = [];
}"""


def _row(lid, type_, **more):
    return dict({"LocationID": lid, "Name": lid, "Type": type_, "Max Spools": "1"}, **more)


def _spool(sid, location, **more):
    return dict({"id": sid, "display": f"#{sid} Acme PLA (Red)", "color": "aa0000", "color_direction": "longitudinal",
                 "slot": "", "location": location, "archived": False, "is_ghost": False, "deployed_to": None,
                 "remaining_weight": 500, "details": {"color_name": "Red", "brand": "Acme", "material": "PLA"}}, **more)


ROWS = [
    _row("RCOI", "Printer", toolheads=[{"position": 0, "location_id": "RCOI-1"}, {"position": 1, "location_id": "RCOI-2"}]),
    _row("RCOI-1", "Tool Head"),
    _row("RCOI-2", "No MMU Direct Load"),
    _row("XL", "Printer"),
    _row("PM-DB-XL-L", "Dryer Box", **{"Max Spools": "4"}),
    _row("CORE-SHELF", "Shelf"),
    _row("LR-MDB-1", "Dryer Box", **{"Max Spools": "1"}),
    _row("Bin 2", "Dryer Box", **{"Max Spools": "4"}),
    _row(PLACE, "Shelf"),
]


@pytest.fixture
def window(page61):  # noqa: F811
    """The place window over ROWS. (Not named `page`: --offline skips that name.)"""
    page = page61
    page.add_style_tag(content=GLOBAL_CSS.read_text(encoding="utf-8")
                       + ".d-none { display: none !important; }")     # Bootstrap's, whose stylesheet isn't here
    page.evaluate("(markup) => document.body.insertAdjacentHTML('beforeend', markup)",
                  LOC_TEMPLATE.read_text(encoding="utf-8"))
    page.evaluate(STUBS)
    page.evaluate("(rows) => { state.allLocations = rows; }", ROWS)
    return page


def _list(page, place, spools):
    """The list view of `place`, drawn from `spools` as the heartbeat draws it."""
    page.evaluate("""([place, spools]) => {
        document.getElementById('manage-loc-id').value = place;
        state.lastLocRenderHash = null;
        window._renderManagePayload(place, spools);
    }""", [place, spools])


HEADS = "#manage-contents-list h5"


def _headings(page):
    return [" ".join(h.split()) for h in page.locator(HEADS).all_inner_texts()]


# --- the title and READY TO SLOT ---------------------------------------------------------

def test_the_title_says_the_place_and_its_type_as_text(window):
    window.evaluate("(loc) => window.updateManageTitle(loc)", _row(PLACE, "My <i>Rack</i>", Occupancy="--"))
    title = window.locator("#manageTitle")
    assert title.locator("b, i").count() == 0
    text = " ".join(title.inner_text().split())
    assert text.startswith(f"📍 {PLACE} My <i>Rack</i>"), text


def test_ready_to_slot_says_the_spool_as_text(window):
    item = _spool(57, "", details={"color_name": COLOUR, "brand": "A<bx>c</bx>me", "material": "PLA<mx>+</mx>"})
    window.evaluate("(item) => { state.heldSpools = [item]; renderManagerNav(); }", item)
    card = window.locator("#loc-mgr-nav-deck .nav-card-center")
    assert card.locator("egg, bx, mx").count() == 0
    text = " ".join(card.inner_text().split())
    assert COLOUR.upper() in text.upper() and "A<bx>c</bx>me PLA<mx>+</mx>".upper() in text.upper(), text


def test_the_feeds_list_says_a_toolhead_and_its_printer_as_text(window):
    """And picking the option still picks that very toolhead."""
    head, printer = "HEAD<b>1</b>", "Bob's <i>Big</i> Printer"
    window.evaluate("""([head, printer]) => {
        window.__printers = { [printer]: [{ location_id: head, position: 0 }] };
        window.renderFeedsSection({ LocationID: 'LR-MDB-1', Type: 'Dryer Box', 'Max Spools': '1' });
    }""", [head, printer])
    window.wait_for_selector("#feeds-rows .feeds-combo-input", state="attached")
    window.evaluate("() => { document.getElementById('feeds-body').style.display = 'block'; }")
    assert window.locator("#feeds-rows select option").nth(1).text_content() == f"{head} — Toolhead 1 on {printer}"
    window.locator("#feeds-rows .feeds-combo-input").focus()
    rows = window.locator("#feeds-rows .feeds-combo-item")
    assert window.locator("#feeds-rows b, #feeds-rows i").count() == 0
    assert rows.nth(1).inner_text() == f"{head} — Toolhead 1 on {printer}"
    rows.nth(1).click()
    assert window.locator("#feeds-rows .feeds-select").input_value() == head
    assert window.locator("#feeds-rows .feeds-combo-input").input_value() == f"{head} — Toolhead 1 on {printer}"


@pytest.mark.parametrize("wheel", [False, True], ids=["", "the wheel turned over it"])
def test_a_toast_that_goes_leaves_the_arrows_pick_in_the_feeds_list(window, wheel):
    """The mouse resting on a row, a toast over it, the arrows on another row. RED on 6e55881c:
    a toast takes the pointer now, so as it went the browser said the mouse had come onto the
    row under it, and Enter picked that toolhead. RED on 528b760b with the wheel, which a toast
    takes too: it brought no row anywhere."""
    window.set_viewport_size({"width": 1600, "height": 1000})
    window.evaluate("""() => {
        window.__printers = { P: [0, 1, 2, 3, 4].map((n) => ({ location_id: 'P-' + (n + 1), position: n })) };
        window.renderFeedsSection({ LocationID: 'Bin 2', Type: 'Dryer Box', 'Max Spools': '4' });
    }""")
    window.wait_for_selector("#feeds-rows .feeds-combo-input", state="attached")
    window.evaluate("""() => { document.getElementById('feeds-body').style.display = 'block';
        document.getElementById('manage-feeds-section').style.cssText = 'display:block;position:fixed;left:500px;top:215px;width:600px;z-index:5'; }""")
    window.locator("#feeds-rows .feeds-combo-input").first.focus()
    rows = window.locator("#feeds-rows .feeds-combo-list").first.locator(".feeds-combo-item")
    third = rows.nth(3).bounding_box()
    window.mouse.move(5, 5)
    window.mouse.move(third["x"] + 300, third["y"] + third["height"] / 2)
    lit = "() => (document.querySelector('.feeds-combo-item.kb-active') || {}).innerText"
    assert "P-3" in window.evaluate(lit)                          # the mouse still lights a row
    window.evaluate("""() => { showToast('Assigned', 'info', 600000);
        document.querySelectorAll('.toast-msg').forEach((t) => t.getAnimations().forEach((a) => a.finish())); }""")
    window.wait_for_function("([x, y]) => !!document.elementFromPoint(x, y).closest('.toast-msg')",
                             arg=[third["x"] + 300, third["y"] + third["height"] / 2])
    window.keyboard.press("ArrowUp")
    picked = window.evaluate(lit)
    assert picked and "P-3" not in picked
    if wheel:
        window.mouse.wheel(0, 100)
        window.wait_for_timeout(100)
    window.evaluate("() => { document.querySelector('.toast-msg').remove(); }")
    window.wait_for_timeout(250)                                  # the browser's own mouse event after it
    assert window.evaluate(lit) == picked
    window.keyboard.press("Enter")
    assert window.locator("#feeds-rows .feeds-select").first.input_value() == picked.split(" ")[0]


# --- the group headings ------------------------------------------------------------------

def test_a_nudge_of_the_mouse_leaves_the_arrows_pick_in_the_feeds_list(window):
    """The list opens under a mouse at rest, the arrows light a row, and a hand laid on the mouse
    moves it a pixel. RED on 4e6b4e9d: Enter bound the slot to the row under the mouse."""
    window.set_viewport_size({"width": 1600, "height": 1000})
    window.evaluate("""() => {
        window.__printers = { XL: [0, 1, 2, 3].map((n) => ({ location_id: 'XL-' + (n + 1), position: n })) };
        window.renderFeedsSection({ LocationID: 'Bin 2', Type: 'Dryer Box', 'Max Spools': '4' }); }""")
    window.wait_for_selector("#feeds-rows .feeds-combo-input", state="attached")
    window.evaluate("""() => { document.getElementById('feeds-body').style.display = 'block';
        document.getElementById('manage-feeds-section').style.cssText = 'display:block;position:fixed;left:500px;top:215px;width:600px;z-index:5'; }""")
    box = window.locator("#feeds-rows .feeds-combo-input").first
    rows = window.locator("#feeds-rows .feeds-combo-list").first.locator(".feeds-combo-item")
    middle = lambda n: (lambda b: (b["x"] + 200, b["y"] + b["height"] / 2))(rows.nth(n).bounding_box())
    lit = "() => (document.querySelector('.feeds-combo-item.kb-active') || { dataset: {} }).dataset.value"
    box.focus()
    at = middle(4)
    box.press("Escape")
    window.mouse.move(*at)
    box.focus()
    window.wait_for_timeout(150)
    for _ in range(2):
        window.keyboard.press("ArrowDown")
    picked = window.evaluate(lit)
    assert picked not in ("XL-4", None)
    window.mouse.move(at[0] + 1, at[1])
    window.wait_for_timeout(100)
    assert window.evaluate(lit) == picked
    window.mouse.move(*middle(3))
    assert window.evaluate(lit) == "XL-3"                         # onto another row: the mouse's
    window.keyboard.press("ArrowUp")
    window.mouse.move(*(v + 1 for v in middle(3)))
    window.keyboard.press("Enter")
    assert window.locator("#feeds-rows .feeds-select").first.input_value() == "XL-2"


def test_the_mouse_wheel_lights_the_row_it_brings_under_the_mouse_in_the_feeds_list(window):
    """Thirteen heads don't fit the list, so the wheel is how the mouse reaches the last ones. RED on
    81aeaf0a: the light stayed on the row that had scrolled away, and Enter bound the slot to it."""
    window.set_viewport_size({"width": 1600, "height": 1000})
    window.evaluate("""() => {
        window.__printers = { XL: Array.from({ length: 13 }, (_, n) => ({ location_id: 'XL-' + (n + 1), position: n })) };
        window.renderFeedsSection({ LocationID: 'Bin 2', Type: 'Dryer Box', 'Max Spools': '4' }); }""")
    window.wait_for_selector("#feeds-rows .feeds-combo-input", state="attached")
    window.evaluate("""() => { document.getElementById('feeds-body').style.display = 'block';
        document.getElementById('manage-feeds-section').style.cssText = 'display:block;position:fixed;left:500px;top:215px;width:600px;z-index:5'; }""")
    window.locator("#feeds-rows .feeds-combo-input").first.focus()
    row = window.locator("#feeds-rows .feeds-combo-list").first.locator(".feeds-combo-item").nth(2).bounding_box()
    at = [row["x"] + 200, row["y"] + row["height"] / 2]
    window.mouse.move(5, 5)
    window.mouse.move(*at)
    lit = "() => (document.querySelector('.feeds-combo-item.kb-active') || { dataset: {} }).dataset.value"
    was = window.evaluate(lit)
    under = "([x, y]) => document.elementFromPoint(x, y).closest('.feeds-combo-item').dataset.value"
    assert was and was == window.evaluate(under, at)
    window.mouse.wheel(0, 200)
    window.wait_for_function(f"([p, was]) => ({under})(p) !== was", arg=[at, was])
    window.wait_for_timeout(400)                                  # the wheel's own glide is over
    now = window.evaluate(under, at)
    assert window.evaluate(lit) == now
    window.keyboard.press("Enter")
    assert window.locator("#feeds-rows .feeds-select").first.input_value() == now


REST = (800, 520)


@pytest.fixture
def mouse_at_rest(isolated_page):
    """The mouse lies there before the page loads, and nobody moves it: name it before `window`."""
    isolated_page.mouse.move(*REST)


def _feeds(page, heads, targets=None, top=215):
    """Bin 2's Feeds section open, with `heads` toolheads of a printer to choose from; slot 1's box."""
    page.set_viewport_size({"width": 1600, "height": 1000})
    page.evaluate("""([heads, targets]) => {
        window.__printers = { XL: Array.from({ length: heads }, (_, n) => ({ location_id: 'XL-' + (n + 1), position: n })) };
        window.__targets = targets;
        window.renderFeedsSection({ LocationID: 'Bin 2', Type: 'Dryer Box', 'Max Spools': '4' }); }""", [heads, targets or {}])
    page.wait_for_selector("#feeds-rows .feeds-combo-input", state="attached")
    page.evaluate("""(top) => { document.getElementById('feeds-body').style.display = 'block';
        document.getElementById('manage-feeds-section').style.cssText = `display:block;position:fixed;left:500px;top:${top}px;width:600px;z-index:5`; }""", top)
    return page.locator("#feeds-rows .feeds-combo-input").first


FEED = "#feeds-rows .feeds-select"


def test_a_mouse_at_rest_since_the_page_loaded_takes_nothing_in_the_feeds_list(mouse_at_rest, window):
    """A toolhead typed, and the list comes up under the mouse. RED on 03e6524b and on 528b760b,
    where any spot was news until the mouse had moved once: Enter took the row under it."""
    box = _feeds(window, 13)
    box.fill("xl-1")
    third = window.locator("#feeds-rows .feeds-combo-list").first.locator(".feeds-combo-item").nth(2).bounding_box()
    box.press("Escape")
    _feeds(window, 13, top=215 + REST[1] - (third["y"] + third["height"] / 2)).select_text()
    window.keyboard.type("xl-1")
    under = window.evaluate("([x, y]) => (document.elementFromPoint(x, y).closest('.feeds-combo-item') || { dataset: {} }).dataset.value", list(REST))
    assert under == "XL-11", f"{under} came up under the mouse, so this tests nothing"
    window.wait_for_timeout(250)                                  # the browser's own mouse event for it
    window.keyboard.press("Enter")
    assert window.locator(FEED).first.input_value() == "XL-1"


@pytest.mark.parametrize("key, first", [("ArrowDown", ""), ("ArrowUp", "PRINTER:XL")])
def test_the_arrows_keep_the_row_they_light_in_sight_in_the_feeds_list(window, key, first):
    """Thirteen toolheads don't fit it. RED on 03e6524b: it never scrolled, so Enter took a row
    nobody could see lit, and the first ArrowUp lit the last row but one."""
    _feeds(window, 13).focus()
    lit = """() => { const list = document.querySelector('.feeds-combo-list'), row = list.querySelector('.kb-active');
        const l = list.getBoundingClientRect(), r = row.getBoundingClientRect();
        return [row.dataset.value, r.top >= l.top - 1 && r.bottom <= l.bottom + 1]; }"""
    window.keyboard.press(key)
    assert window.evaluate(lit) == [first, True]
    for n in range(14):
        window.keyboard.press(key)
        value, in_sight = window.evaluate(lit)
        assert in_sight, f"{value} is lit out of sight after {n + 2} presses"
    window.keyboard.press("Enter")
    assert window.locator(FEED).first.input_value() == value


@pytest.mark.parametrize("typed, feeds", [("", "XL-4"), ("xl-2", "XL-2")])
def test_enter_in_a_feeds_box_only_looked_at_keeps_the_toolhead_it_has(window, typed, feeds):
    """RED on 03e6524b with nothing typed: no row was lit, and Enter took the first, "— None", so
    the next Save would have cleared the slot's feed."""
    box = _feeds(window, 5, {"1": "XL-4"})
    assert box.input_value() == "XL-4 — Toolhead 4 on XL"
    box.select_text()                                             # as a Tab into it does
    window.keyboard.type(typed)
    window.keyboard.press("Enter")
    assert (window.locator(FEED).first.input_value(), box.input_value()) == (feeds, f"{feeds} — Toolhead {feeds[-1]} on XL")
    assert not window.locator("#feeds-rows .feeds-combo-list").first.is_visible()


@pytest.mark.parametrize("leave, typed", [("Escape", "xl-2"), ("a click elsewhere", "xl-")])
def test_a_feeds_box_left_half_typed_says_the_toolhead_its_slot_has(window, leave, typed):
    """RED on 03e6524b: the box went on saying "xl-2" while the slot, and so a Save, kept XL-4.
    PIN UPDATED DELIBERATELY (2026-12-27): a click elsewhere, 💾 Save's too, takes what was typed when it
    names one toolhead alone (test_feeds_read_page.py); it kept XL-4, so "xl-2" then Save saved XL-4."""
    box = _feeds(window, 5, {"1": "XL-4"})
    box.select_text()
    window.keyboard.type(typed)
    window.keyboard.press("Escape") if leave == "Escape" else window.mouse.click(5, 5)
    assert not window.locator("#feeds-rows .feeds-combo-list").first.is_visible()
    assert (window.locator(FEED).first.input_value(), box.input_value()) == ("XL-4", "XL-4 — Toolhead 4 on XL")


def test_a_feeds_box_come_back_to_half_typed_goes_on_from_there(window):
    """Another program's window came up in the middle of typing: the browser tells the box so, and the
    box is still where its keyboard is. RED on 03e6524b: the whole list was drawn again under "xl-2",
    and Enter took its first row, "— None"."""
    box = _feeds(window, 5, {"1": "XL-4"})
    box.select_text()
    window.keyboard.type("xl-2")
    box.evaluate("(el) => ['blur', 'focus'].forEach((t) => el.dispatchEvent(new FocusEvent(t)))")
    assert box.input_value() == "xl-2"
    assert window.locator("#feeds-rows .feeds-combo-list").first.locator(".feeds-combo-item").all_inner_texts() == ["XL-2 — Toolhead 2 on XL"]
    window.keyboard.press("Enter")
    assert (window.locator(FEED).first.input_value(), box.input_value()) == ("XL-2", "XL-2 — Toolhead 2 on XL")


def test_a_groups_icon_comes_from_its_rows_type(window):
    """RCOI's own heads under 🖨️ whatever their ids say; a box and a shelf whose ids hold
    XL and CORE, and a place FCC has no row for, under 📦."""
    _list(window, "RCOI", [_spool(1, "RCOI-1"), _spool(2, "RCOI-2"), _spool(3, "PM-DB-XL-L"),
                           _spool(4, "CORE-SHELF"), _spool(5, "MK-NOWHERE"), _spool(6, "XL")])
    assert sorted(_headings(window)) == sorted(
        ["🖨️ RCOI-1", "🖨️ RCOI-2", "🖨️ XL", "📦 PM-DB-XL-L", "📦 CORE-SHELF", "📦 MK-NOWHERE"])


def test_a_heading_says_its_place_as_text_and_its_button_opens_that_place(window):
    _list(window, "RCOI", [_spool(1, PLACE), _spool(2, "RCOI-1")])
    assert window.locator("#manage-contents-list h5 b").count() == 0
    assert sorted(_headings(window)) == sorted([f"📦 {PLACE}", "🖨️ RCOI-1"])
    window.evaluate("() => { window.openManage = (id) => window.__opened.push(id); }")
    buttons = window.get_by_role("button", name="Manage / View")
    assert buttons.count() == 2
    for i in range(2):
        buttons.nth(i).click()
    assert sorted(window.evaluate("window.__opened")) == sorted([PLACE, "RCOI-1"])


def test_a_group_still_folds_and_the_place_itself_is_loose(window):
    """Pins what was already right: ☁️ over the spools filed at the place itself, with no
    button, and the − folding a group's cards away and bringing them back."""
    _list(window, "RCOI", [_spool(1, "RCOI"), _spool(2, "RCOI-1")])
    assert _headings(window)[0] == "☁️ Loose / Floating"
    assert window.get_by_role("button", name="Manage / View").count() == 1
    toggle = window.locator("#manage-contents-list .btn-outline-light").first
    card = window.locator('#manage-contents-list [data-spool-id="1"]')
    assert card.is_visible()
    toggle.click()
    assert toggle.inner_text() == "+" and not card.is_visible()
    toggle.click()
    assert toggle.inner_text() == "-" and card.is_visible()


# --- a place is found whatever its case ----------------------------------------------------

def _open(page, lid):
    page.evaluate("(id) => window.openManage(id)", lid)
    page.wait_for_function("() => window.__shown > 0 || window.__toasts.length > 0", timeout=5000)
    return page.locator("#manage-loc-id").input_value()


def test_a_spools_place_typed_in_another_case_opens_that_place(window):
    assert _open(window, "lr-mdb-1") == "LR-MDB-1"
    assert "📍 LR-MDB-1" in window.locator("#manageTitle").inner_text()
    assert window.evaluate("window.__toasts") == []


def test_a_heading_in_another_case_opens_the_rows_own_place(window):
    _list(window, "RCOI", [_spool(1, "rcoi-1"), _spool(2, "RCOI-2")])
    assert "🖨️ RCOI-1" in _headings(window)
    window.evaluate("() => { window.openManage = (id) => window.__opened.push(id); }")
    window.locator("#manage-contents-list > div").filter(has_text="RCOI-1").get_by_role(
        "button", name="Manage / View").click()
    assert window.evaluate("window.__opened") == ["RCOI-1"]


def test_one_box_has_one_heading_however_its_spools_spell_it(window):
    """"Bin 2" typed in Spoolman, "BIN 2" after a move of FCC's. RED on 03e6524b (Group 71's
    review): two headings, a box's spools apart."""
    _list(window, "RCOI", [_spool(1, "Bin 2"), _spool(2, "BIN 2"), _spool(3, "RCOI-1"), _spool(4, "NOWHERE-1")])
    assert sorted(_headings(window)) == sorted(["📦 Bin 2", "🖨️ RCOI-1", "📦 NOWHERE-1"])
    boxed = window.locator("#manage-contents-list > div").filter(has_text="Bin 2")
    assert boxed.locator("[data-spool-id]").evaluate_all("(els) => els.map((e) => e.dataset.spoolId)") == ["1", "2"]


def test_the_open_place_asked_for_in_another_case_is_no_step_deeper(window):
    """Its window closes at the first ✕: the same place under another spelling went on the
    window's way back."""
    _open(window, "LR-MDB-1")
    window.evaluate("() => window.openManage('lr-mdb-1')")
    assert window.evaluate("window.manageNavStack") == []


def _window_that_closes(window):
    """The ✕'s close, counted, the window up until then."""
    window.evaluate("""() => { window.__hides = 0;
        modals.manageModal.hide = () => { window.__hides += 1; }; window.fetchLocations = () => {}; }""")


def test_a_place_that_couldnt_be_opened_leaves_the_window_one_x_from_closed(window):
    """RED on 03e6524b (Group 71's review): the open place went on its own way back, so the
    next ✕ drew it again and the window looked stuck."""
    _window_that_closes(window)
    _open(window, "LR-MDB-1")
    window.evaluate("() => window.openManage('NOWHERE-1')")
    assert window.evaluate("[window.manageNavStack, window.__toasts.map((t) => t.type)]") == [[], ["toast-warning"]]
    window.evaluate("() => window.closeManage()")
    assert window.evaluate("[window.__hides, window.__shown]") == [1, 1]


def test_the_x_passes_over_a_place_that_is_gone(window):
    """Deleted while a place opened from it was up: its ✕ goes back to the one before it."""
    _window_that_closes(window)
    for place in ("RCOI", "Bin 2", "LR-MDB-1"):
        _open(window, place)
    assert window.evaluate("window.manageNavStack") == ["RCOI", "Bin 2"]
    window.evaluate("() => { state.allLocations = state.allLocations.filter((l) => l.LocationID !== 'Bin 2'); }")
    window.evaluate("() => window.closeManage()")
    assert window.locator("#manage-loc-id").input_value() == "RCOI"
    assert window.evaluate("[window.manageNavStack, window.__toasts, window.__hides]") == [[], [], 0]


def test_the_heartbeat_redraws_a_place_with_small_letters_in_its_id(window):
    """The heartbeat asks for "BIN 2", so the open window's cards never changed."""
    _open(window, "Bin 2")
    drew = window.evaluate("(s) => window._renderManagePayload('BIN 2', [s])", _spool(9, "Bin 2", slot="3"))
    assert drew is True
    assert window.locator('#slot-grid-container [data-spool-id="9"], #slot-grid-container').first.inner_text().count("#9") >= 1


def test_a_scan_of_a_box_with_small_letters_in_its_id_opens_its_slot_picker(window):
    """The server answers a location scan in capitals. The buffer went to the box with no
    slot asked."""
    window.evaluate("""() => {
        window.__picker = [];
        window.openSlotPicker = (o) => { window.__picker.push(o.loc || o.box || o.location || JSON.stringify(o)); return Promise.resolve(null); };
        window.__scan = { type: 'location', id: 'BIN 2', display: 'LOC: BIN 2', contents: [] };
        state.heldSpools = [{ id: 57, display: '#57', color: 'aa0000' }];
    }""")
    window.evaluate("() => processScan('LOC:Bin 2', 'barcode')")
    window.wait_for_function("() => window.__picker.length > 0", timeout=3000)
    assert window.evaluate("window.__picker.length") == 1


def test_a_scan_of_a_box_with_small_letters_and_nothing_in_the_buffer_opens_it(window):
    """A box of several slots opens its window; a place FCC finds no row for gives up its
    first spool. RED on 03e6524b: the server answers "BIN 2", no row was found by it, and the
    box's first spool went into the buffer."""
    window.evaluate("""([spool]) => {
        window.__contents = [spool];
        window.__scan = { type: 'location', id: 'BIN 2', display: 'LOC: BIN 2', contents: [spool] };
        window.renderBuffer = () => {}; state.heldSpools = [];
    }""", [_spool(9, "Bin 2", slot="3")])
    window.evaluate("() => processScan('LOC:Bin 2', 'barcode')")
    window.wait_for_function("() => state.heldSpools.length > 0 || window.__shown > 0", timeout=3000)
    assert window.evaluate("[state.heldSpools.length, window.__shown]") == [0, 1]
    assert window.locator("#manage-loc-id").input_value() == "Bin 2"


def test_a_view_asked_for_in_capitals_is_read_again(window):
    """After a move the page draws the open place again by the id the answer gave (a pin)."""
    window.evaluate("(s) => { window.__contents = [s]; }", _spool(9, "Bin 2", slot="3"))
    _open(window, "Bin 2")
    window.evaluate("() => { document.getElementById('slot-grid-container').innerHTML = ''; state.lastLocRenderHash = null; }")
    assert window.evaluate("() => window.refreshManageView('BIN 2')") is True
    window.wait_for_function("() => document.getElementById('slot-grid-container').textContent.includes('#9')", timeout=3000)


def test_a_place_fcc_doesnt_have_says_so(window):
    _open(window, "NOWHERE-1")
    assert window.evaluate("window.__toasts") == [
        {"msg": "Couldn't open NOWHERE-1: it isn't in the location list.", "type": "toast-warning", "ms": 7000}]
    assert window.evaluate("window.__shown") == 0
