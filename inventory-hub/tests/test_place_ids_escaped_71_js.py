"""Group 71.2, outside the spool cards: a place's id, a slot, and Spoolman's own names are
text in every view that holds the cards, and a JS string in an inline handler. Hermetic.

The place editor took any text for a LocationID, a spool's location in Spoolman is
whatever somebody typed there, and a colour, a material or an extra field's name is free
text; the views below put them into their HTML and their click handlers as they came. A
box named "O'Brien <b>Shelf</b>" made a real <b>, lost its words, and its header's click
was a syntax error (the apostrophe ended the string), so it opened nothing.

Each view runs for real: the shipped modules and their own openers, over the shipped
markup, in `isolated_page` (a chromium with no route to any network), so it runs under
--offline; only the server's answers are stood in for. Each test asks the same three
things of a view: nothing in it is an element made from a name, every word reads as it is
(no word lost, no "&amp;"), and a click (or what the page sends) names exactly that place,
slot or spool, its spaces kept.

RED on 03e6524b unless a test says it pins what was already right. The spool cards
themselves (ui_builder.js) are tests/test_card_free_text_escaped_js.py's, and a value
between quotes in an inline handler is red anywhere: tests/test_inline_handler_args.py.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from edit_filament_harness import errors, filament, load, open_form, posts_to
from test_printer_status_even_rows import BOOTSTRAP_STANDIN, GLOBAL_CSS
from test_printer_status_even_rows import PAGE as PS_PAGE
from test_printer_status_even_rows import PRELUDE as PS_PRELUDE
from test_wizard_advanced_search_66_8_js import PANEL_PRELUDE
from test_wizard_label_status_58_5 import PRELUDE as WIZ_PRELUDE
from test_wizard_native_clear_54_5 import _details

HUB = Path(__file__).resolve().parent.parent
MODULES = HUB / "static" / "js" / "modules"
COMPONENTS = HUB / "templates" / "components"
LOC_MGR = COMPONENTS / "modals_loc_mgr.html"

# A place, a toolhead (an id the page compares in capitals), a slot and a spool, each with
# what HTML reads as its own: a quote of each kind, an element, an ampersand, and spaces.
BOX = "O'Brien <b>Shelf</b> 2"
BOX2 = 'Bin "9" <b>Shelf</b> & Co'
HEAD = "HEAD \"1\" <B>SHELF</B>'S"
HEAD2 = "HEAD 2 & <B>SHELF</B>"
SLOT = "4 <b>Shelf</b>"
SPOOL = "#57 Robin's <Egg> & Blue \"x\""
BUFFERED = {"id": 57, "display": SPOOL, "color": "72071C", "color_direction": "longitudinal"}

# window.__look(element or selector): the elements a name made (every <b> of FCC's own
# holds a whole id, never the bare word), and the text as a person reads it.
LOOK = r"""
window.__look = (where) => {
    const el = typeof where === 'string' ? document.querySelector(where) : where;
    if (!el) return null;
    return { made: Array.from(el.querySelectorAll('egg, b'))
                 .filter((e) => e.tagName !== 'B' || /^\s*shelf\s*$/i.test(e.textContent)).map((e) => e.outerHTML),
             text: el.textContent.replace(/\s+/g, ' ').trim(), title: el.getAttribute('title'),
             data: Object.assign({}, el.dataset) };
};
// An Activity Log line as the page draws it: HTML (inv_core.js puts it into the log's innerHTML).
window.__asLog = (msg) => { const d = document.createElement('div'); d.innerHTML = msg; return window.__look(d); };
"""


def _look(page, where):
    got = page.evaluate("(w) => window.__look(w)", where)
    assert got is not None, f"nothing on the page is {where}"
    return got


def _is_text(got, *words):
    """No element made from a name, and each of `words` there as it is."""
    assert got["made"] == [], got
    for w in words:
        assert w in got["text"], f"{w!r} isn't in {got['text']!r}"
    assert "&amp;" not in got["text"] and "&lt;" not in got["text"], f"escaped twice: {got['text']!r}"


# --- THE QUICK-SWAP GRID ---------------------------------------------------------------

def _quickswap_markup():
    """The Quick-Swap section and its bind picker, as the page has them."""
    src = LOC_MGR.read_text(encoding="utf-8")
    a = src.index('<div id="manage-quickswap-section"')
    b = src.index("<!-- Phase 2: Dryer Box", a)
    assert 'id="quickswap-grid"' in src[a:b] and 'id="fcc-bind-picker-list"' in src[a:b]
    return src[a:b]


QS_STUBS = r"""
window.__sent = []; window.__opened = []; window.__toasts = []; window.__logs = []; window.__errors = [];
window.__answers = {};
window.addEventListener('error', (e) => window.__errors.push(String(e.message)));
window.fetch = (url, opts) => {
    const u = String(url), body = opts && opts.body ? JSON.parse(opts.body) : null;
    window.__sent.push({ url: u, method: (opts && opts.method) || 'GET', body });
    const key = Object.keys(window.__answers).find((k) => u.startsWith(k));
    const a = key ? window.__answers[key] : {};
    if (a === 'down') return Promise.reject(new TypeError('No answer from <egg>FCC</egg>'));
    return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify(a)),
                             json: () => Promise.resolve(JSON.parse(JSON.stringify(a))) });
};
window.__si = window.setInterval; window.setInterval = () => 0;
"""

QS_READY = r"""([locs, map]) => {
    window.setInterval = window.__si;
    state.allLocations = locs; state.printerMap = map; state.heldSpools = [];
    // The grid reads the printers' toolheads again each time it opens (2026-12-27).
    window.__answers['/api/printer_map'] = { printers: map };
    window.showToast = (m, t, ms) => window.__toasts.push({ m, t, ms });
    window.logClientEvent = (m, lvl) => window.__logs.push(m);
    window.openManage = (...a) => window.__opened.push(a);
    window.checkPrinterForHead = () => Promise.resolve({ active: false, known: true, state: 'IDLE', printer_name: 'Big One' });
}"""

PRINTER = {"LocationID": "BIG <b>Shelf</b>'s", "Name": "Big One", "Type": "Printer",
           "toolheads": [{"location_id": HEAD, "position": 0}, {"location_id": HEAD2, "position": 1}]}
HEAD_ROW = {"LocationID": HEAD, "Name": "Left head", "Type": "Tool Head", "Max Spools": "1"}
LOCS = [PRINTER, HEAD_ROW, {"LocationID": HEAD2, "Name": "Right head", "Type": "Tool Head", "Max Spools": "1"},
        {"LocationID": BOX, "Name": "A box", "Type": "Dryer Box", "Max Spools": "4"},
        {"LocationID": BOX2, "Name": "Another", "Type": "Dryer Box", "Max Spools": "1"}]
GRID = "#quickswap-grid"
ASK = "#fcc-quickswap-confirm-overlay"


@pytest.fixture
def qs(isolated_page):
    page = isolated_page
    page.set_default_timeout(8000)
    page.set_content('<!doctype html><html><head><meta charset="utf-8"></head><body><div id="toast-container"></div>'
                     f'<div id="manageModal" class="modal show">{_quickswap_markup()}</div></body></html>')
    page.add_script_tag(content=QS_STUBS + LOOK)
    for name in ("overlay_mount.js", "inv_core.js", "ui_builder.js", "inv_cmd.js", "inv_quickswap.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate(QS_READY, [LOCS, {"Big One": PRINTER["toolheads"]}])
    return page


def _open_grid(page, loc=None, slots=None, pool=None, contents=None, buffered=False, ready=".fcc-qs-slot"):
    """Opens the Quick-Swap grid of `loc` as the Location Manager does, over these answers."""
    page.evaluate("""([slots, pool, contents, buffered]) => {
        window.__answers['/api/machine/'] = { toolheads: slots, printer_pool: pool };
        window.__answers['/api/get_contents?ids='] = contents === null ? { read_ok: false, contents: {} }
            : { read_ok: true, contents };
        state.heldSpools = buffered ? [buffered] : [];
    }""", [slots or {}, pool or [], contents if contents != "unread" else None, BUFFERED if buffered else None])
    page.evaluate("(loc) => window.renderQuickSwapSection(loc)", loc or HEAD_ROW)
    page.wait_for_selector(f"{GRID} {ready}", state="attached")


FEED = {HEAD: [{"box": BOX, "slot": SLOT}]}


def test_a_boxs_header_reads_whole_and_opens_that_box(qs):
    """RED: a real <b>, and the click was a syntax error ("missing ) after argument list")."""
    _open_grid(qs, slots=FEED, contents={BOX: []})
    got = _look(qs, f"{GRID} a")
    _is_text(got)
    assert got["text"] == BOX and got["title"] == f"Open {BOX} — Close returns here", got
    qs.evaluate("(s) => document.querySelector(s).click()", f"{GRID} a")
    assert qs.evaluate("() => [window.__opened, window.__errors]") == [[[BOX]], []]


def test_an_empty_slots_tile_reads_whole_and_names_its_slot(qs):
    """RED: a real <b>, `data-toolhead` cut at its first quote."""
    _open_grid(qs, slots=FEED, contents={BOX: []})
    got = _look(qs, f"{GRID} .fcc-qs-slot")
    _is_text(got, f"Slot {SLOT}", "empty slot")
    assert (got["data"]["box"], got["data"]["slot"], got["data"]["toolhead"]) == (BOX, SLOT, HEAD), got["data"]
    assert got["title"] == f"{BOX} slot {SLOT} is empty — scan a spool into the buffer to deposit here", got


@pytest.mark.parametrize("single", [False, True], ids=["a-feed", "a-single-slot-box"])
def test_a_deposit_tile_and_its_question_read_whole_and_name_that_slot(qs, single):
    """The tile, the question it opens, and what the question's yes sends. RED: the tile and
    the question's body made elements of the spool's name and of the ids, and the id read
    back from the tile was cut at its quote."""
    _open_grid(qs, slots={HEAD: [{"box": BOX, "slot": SLOT, "single_slot": single}]}, contents={BOX: []}, buffered=True)
    got = _look(qs, f"{GRID} .fcc-qs-slot")
    _is_text(got, f"Slot {SLOT}", SPOOL)
    assert (got["data"]["box"], got["data"]["slot"], got["data"]["toolhead"]) == (BOX, SLOT, HEAD), got["data"]
    assert got["title"] == (f"Put the buffered spool in {BOX} (it is not loaded onto {HEAD})" if single else
                            f"Drop the buffered spool into {BOX} slot {SLOT} (auto-deploys to {HEAD})"), got
    qs.evaluate("(s) => document.querySelector(s).click()", f"{GRID} .fcc-qs-slot")
    qs.wait_for_selector(ASK)
    asked = _look(qs, ASK)
    _is_text(asked, f"Deposit {SPOOL} into {BOX} slot {SLOT}?", f"Spool: {SPOOL}")
    _is_text(asked, *([f"Puts it in {BOX}. It is not loaded onto {HEAD}: {BOX} is attached to {HEAD} because",
                       f"scan {HEAD}'s label."] if single else
                      [f"Drops it into {BOX}:SLOT:{SLOT}. Because this slot is bound to {HEAD}, it auto-deploys",
                       f"If {HEAD} currently has another spool"]))
    qs.locator("#fcc-quickswap-yes").click()
    qs.wait_for_function("() => window.__sent.some((s) => s.url === '/api/identify_scan')")
    sent = qs.evaluate("() => window.__sent.find((s) => s.url === '/api/identify_scan').body")
    assert sent["text"] == f"LOC:{BOX}:SLOT:{SLOT}" and sent["spool_id"] == 57, sent
    assert sent.get("expected_feed") == (None if single else HEAD), sent
    assert qs.evaluate("() => window.__errors") == []


def test_a_slot_two_spools_claim_says_so_whole(qs):
    """RED: a real <b>, and the reason a tap gives (data-why) cut at the id's quote."""
    claim = [{"id": i, "display": f"#{i} One", "slot": "2", "location": BOX2} for i in (57, 58)]
    _open_grid(qs, slots={HEAD: [{"box": BOX2, "slot": "2"}]}, contents={BOX2: claim})
    got = _look(qs, f"{GRID} .fcc-qs-slot")
    _is_text(got, f"#57 and #58 both claim slot 2 — open {BOX2} to sort them")
    why = f"FCC's records put #57 and #58 in {BOX2} slot 2; move one of them, then swap"
    assert got["title"] == why and got["data"]["why"] == why, got


def test_a_box_fcc_couldnt_read_is_named_whole(qs):
    """Its tile, and a single-slot box's header. RED: a real <b> in each, titles cut."""
    _open_grid(qs, slots={HEAD: [{"box": BOX2, "slot": "1", "single_slot": True}]}, contents="unread")
    tile, head = _look(qs, f"{GRID} .fcc-qs-slot"), _look(qs, f"{GRID} .fcc-qs-attached")
    _is_text(tile, f"couldn't read {BOX2}")
    _is_text(head, f"couldn't read {BOX2} from Spoolman")
    why = f"FCC couldn't read {BOX2} from Spoolman just now — reopen the view to try again"
    assert tile["title"] == why and tile["data"]["why"] == why, tile
    assert head["title"] == (f"FCC couldn't read {BOX2} from Spoolman just now, so it can't tell whether "
                             "its spool is on the head"), head


def test_an_attached_boxs_label_reads_whole(qs):
    """RED: its title was cut at the box's quote."""
    ghost = {"id": 50, "display": "#50 One", "slot": "1", "is_ghost": True, "deployed_to": HEAD2, "location": BOX2}
    _open_grid(qs, loc=dict(HEAD_ROW, LocationID=HEAD2), slots={HEAD2: [{"box": BOX2, "slot": "1", "single_slot": True}]},
               contents={BOX2: [ghost]}, ready=".fcc-qs-attached")
    got = _look(qs, f"{GRID} .fcc-qs-attached")
    _is_text(got, "attached — follows #50")
    assert got["title"] == f"{BOX2} follows its spool #50, which is loaded on {HEAD2}", got


def test_a_stale_attachment_reads_whole_and_unbind_names_that_box(qs):
    """RED: Unbind asked about a box and a head cut at their quotes."""
    _open_grid(qs, slots={HEAD: [{"box": BOX2, "slot": "1", "single_slot": True}]}, contents={BOX2: []},
               ready=".fcc-qs-unbind")
    got = _look(qs, f"{GRID} .fcc-qs-attached")
    _is_text(got, f"attached, but its spool isn't on {HEAD}")
    assert got["title"] == f"{BOX2} is still attached to {HEAD}, but its spool isn't on {HEAD}", got
    assert _look(qs, f"{GRID} .fcc-qs-unbind")["title"] == f"Detach {BOX2} from {HEAD}"
    qs.evaluate("(s) => document.querySelector(s).click()", f"{GRID} .fcc-qs-unbind")
    sent = qs.evaluate("() => window.__sent.filter((s) => s.method === 'PUT')")
    assert [(s["url"], s["body"]) for s in sent] == [
        (qs.evaluate("(b) => `/api/dryer_box/${encodeURIComponent(b)}/bindings/1`", BOX2),
         {"target": None, "expected_target": HEAD})], sent


POOL = [{"box": BOX2, "slot": SLOT}]


@pytest.mark.parametrize("what", ["unread", "deposit", "empty"])
def test_a_printer_pool_tile_reads_whole(qs, what):
    """RED: a real <b> in each, and its data and title cut at the box's quote."""
    _open_grid(qs, loc=PRINTER, pool=POOL, contents="unread" if what == "unread" else {BOX2: []},
               buffered=what == "deposit", ready=".fcc-qs-pool")
    got = _look(qs, f"{GRID} .fcc-qs-pool")
    _is_text(got, f"Slot {SLOT}", *{"unread": [f"couldn't read {BOX2}"], "deposit": [BOX2, SPOOL], "empty": [BOX2]}[what])
    assert (got["data"]["box"], got["data"]["slot"], got["data"]["toolhead"]) == (BOX2, SLOT, ""), got["data"]
    assert got["title"] == {
        "unread": f"FCC couldn't read {BOX2} from Spoolman just now — reopen the view to try again",
        "deposit": f"Drop the buffered spool into {BOX2} slot {SLOT} (printer pool — no toolhead auto-deploy)",
        "empty": f"{BOX2} slot {SLOT} is empty — scan a spool into the buffer to deposit here"}[what], got


def test_a_printer_pool_deposits_question_reads_whole(qs):
    """RED: a real <b> of the box's id, and an element of the spool's name."""
    _open_grid(qs, loc=PRINTER, pool=[{"box": BOX, "slot": SLOT}], contents={BOX: []}, buffered=True, ready=".fcc-qs-pool")
    qs.evaluate("(s) => document.querySelector(s).click()", f"{GRID} .fcc-qs-pool")
    qs.wait_for_selector(ASK)
    _is_text(_look(qs, ASK), f"Deposit {SPOOL} into {BOX} slot {SLOT}?", f"Spool: {SPOOL}",
             f"Drops it into {BOX}:SLOT:{SLOT} (printer pool).")


def test_a_printers_view_names_each_tiles_head_whole(qs):
    """RED: "→ HEAD "1" SHELF'S", the id's own <B> an element."""
    _open_grid(qs, loc=PRINTER, slots=FEED, contents={BOX: []})
    _is_text(_look(qs, f"{GRID} .fcc-qs-slot"), f"→ {HEAD}")


def test_the_taps_question_names_its_head_whole(qs):
    """The tap on a spool's card (the card is ui_builder.js's: its data- attributes are
    set here as the browser reads them back). RED: a real <b> in "onto HEAD …"."""
    qs.evaluate("""([head, box, slot, label]) => { const b = document.createElement('button');
        Object.assign(b.dataset, { toolhead: head, box, slot, spoolId: '57', spoolLabel: label });
        window.quickSwapTap(b); }""", [HEAD, BOX, SLOT, SPOOL])
    qs.wait_for_selector(ASK)
    _is_text(_look(qs, ASK), SPOOL, f"This moves that spool onto {HEAD}.")
    qs.locator("#fcc-quickswap-yes").click()
    qs.wait_for_function("() => window.__sent.some((s) => s.url === '/api/quickswap')")
    sent = qs.evaluate("() => window.__sent.find((s) => s.url === '/api/quickswap').body")
    assert (sent["toolhead"], sent["box"], str(sent["slot"])) == (HEAD, BOX, SLOT), sent


def test_nothing_to_return_names_the_printer_whole(qs):
    """RED: a real <b>. A printer with no head loaded."""
    _open_grid(qs, loc=PRINTER, slots=FEED, contents={BOX: []})
    qs.evaluate("() => { window.__answers['/api/get_contents?id='] = []; window.returnToolheadToSlot(); }")
    qs.wait_for_selector(ASK)
    vth = PRINTER["LocationID"].upper()
    _is_text(_look(qs, ASK), f"Nothing to return on {vth}", f"No toolhead on {vth} is currently loaded")


def test_the_bind_list_reads_whole_and_binds_that_slot(qs):
    """🔗 Bind a Slot… on a printer: its toolhead list and each slot's row. RED: a real <b>
    in the rows and in the options, and an option's value cut at the id's quote, so the
    slot was bound to a head FCC doesn't have."""
    _open_grid(qs, loc=PRINTER, slots=FEED, contents={BOX: []})
    qs.evaluate("""([a, b, slot, head]) => { window.__answers['/api/dryer_boxes/slots'] =
        { slots: [{ box: a, box_name: 'A box', slot, target: head }, { box: b, box_name: 'Another', slot: '1', target: null }] };
        window.openBindSlotPicker(); }""", [BOX, BOX2, SLOT, HEAD2])
    qs.wait_for_selector("#fcc-bind-picker-list .fcc-bind-picker-item")
    rows = [qs.evaluate("(i) => window.__look(document.querySelectorAll('.fcc-bind-picker-item')[i])", i) for i in (0, 1)]
    _is_text(rows[0], BOX, f"slot {SLOT}", f"→ {HEAD2}")
    _is_text(rows[1], BOX2, "slot 1", "unbound")
    options = qs.evaluate("() => Array.from(document.querySelectorAll('#fcc-bind-picker-toolhead-select option'))"
                          ".map((o) => [o.value, o.textContent, o.children.length])")
    assert options == [[HEAD, f"{HEAD} — Toolhead 1 on Big One", 0], [HEAD2, f"{HEAD2} — Toolhead 2 on Big One", 0]]
    qs.locator("#fcc-bind-picker-toolhead-select").select_option(index=0)
    qs.locator(".fcc-bind-picker-item").nth(1).click()
    sent = qs.evaluate("() => window.__sent.filter((s) => s.method === 'PUT')")
    assert [(s["url"], s["body"]) for s in sent] == [
        (qs.evaluate("(b) => `/api/dryer_box/${encodeURIComponent(b)}/bindings/1`", BOX2), {"target": HEAD})], sent


# An Activity Log line is HTML where it is drawn, and the page's own lines reach it as they are
# sent (state.add_log_entry escapes nothing), so what they name is escaped as they are written.
FEED2 = {HEAD2: [{"box": BOX, "slot": SLOT}]}


def _logged(page):
    page.wait_for_function("() => window.__logs.length > 0")
    lines = page.evaluate("() => window.__logs.map((m) => window.__asLog(m))")
    assert len(lines) == 1, lines
    return lines[0]


def test_a_deposit_with_no_answer_is_logged_as_text(qs):
    """RED: the line held the browser's own words as they came, an element among them. It names the
    place now, as text."""
    _open_grid(qs, loc=PRINTER, slots=FEED2, contents={BOX: []}, buffered=True)
    qs.evaluate("(s) => { window.__answers['/api/identify_scan'] = 'down'; document.querySelector(s).click(); }",
                f"{GRID} .fcc-qs-slot")
    qs.wait_for_selector(ASK)
    qs.locator("#fcc-quickswap-yes").click()
    got = _logged(qs)
    assert got["made"] == [] and got["text"] == (
        f"⚠️ FCC didn't answer, so the page can't tell whether the spool went into {BOX} slot {SLOT}. "
        "The grid shows what FCC has: look before you press it again."), got


def test_a_deposit_another_question_stopped_is_logged_as_text(qs):
    """Return's question takes the screen while the deposit asks the printer. RED: the
    line held an element of the spool's name and one of the box's id."""
    _open_grid(qs, loc=PRINTER, slots=FEED2, contents={BOX: []}, buffered=True)
    qs.evaluate("""(s) => { window.__free = []; window.__answers['/api/get_contents?id='] = [];
        window.checkPrinterForHead = () => new Promise((r) => window.__free.push(
            () => r({ active: false, known: true, state: 'IDLE', printer_name: 'Big One' })));
        document.querySelector(s).click(); window.returnToolheadToSlot(); }""", f"{GRID} .fcc-qs-slot")
    qs.wait_for_function("() => window.__free.length === 2")
    qs.evaluate("() => window.__free.forEach((f) => f())")
    got = _logged(qs)
    assert got["made"] == [] and got["text"] == (
        f"ℹ️ Deposit of {SPOOL} into {BOX} slot {SLOT} not sent: another question took the screen"), got


def test_a_refused_return_is_logged_as_text(qs):
    """RED: a real <b> of the head's id and an element of the server's words."""
    _open_grid(qs, loc=dict(HEAD_ROW, LocationID=HEAD2), slots=FEED2, contents={BOX: []})
    qs.evaluate("""() => { window.__answers['/api/quickswap/return'] = { action: 'other', error: 'No <egg>slot</egg>' };
        window.returnToolheadToSlot(); }""")
    got = _logged(qs)
    assert got["made"] == [] and got["text"] == (
        f"❌ Return off {HEAD2} failed before anything moved: No <egg>slot</egg>"), got


# --- PRINTER STATUS --------------------------------------------------------------------

TILE = "#printer-status-widget .fcc-ps-body .fcc-ps-th"
ITEM = {"id": 57, "display": SPOOL, "color": "72071C", "color_direction": "longitudinal", "remaining_weight": 500,
        "initial_weight": 1000, "details": {"material": "PLA <egg>HF</egg>"}}


@pytest.fixture
def ps(isolated_page):
    page = isolated_page
    page.set_default_timeout(8000)
    page.set_content(PS_PAGE.format(standin=BOOTSTRAP_STANDIN, css=GLOBAL_CSS.read_text(encoding="utf-8")))
    page.add_script_tag(content=PS_PRELUDE + LOOK)
    for name in ("inv_core.js", "ui_builder.js", "inv_printer_status.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate("() => { window.__opened = []; window.openManage = (...a) => window.__opened.push(a); }")
    return page


@pytest.mark.parametrize("head, starts", [
    ({"item": None, "unread": True}, "{h} — Spoolman didn't answer, so FCC couldn't check what is loaded here."),
    ({"item": None, "unbound": True}, "{h} — no dryer-box slot is bound to this toolhead."),
    ({"item": None}, "{h} — empty. Click to open {h}."),
    ({"item": ITEM, "loaded_count": 1}, "{h} — " + SPOOL + " — The bar shows 500 g left"),
], ids=["not-read", "no-bound-slot", "empty", "loaded"])
def test_an_open_tile_reads_whole_and_opens_that_head(ps, head, starts):
    """RED: a real <b> of the head's id, its title and `data-toolhead` cut at the id's
    quote, so a click opened a head FCC doesn't have."""
    row = {"id": HEAD, "position": 0, "unbound": False, "loaded_count": 0, **head}
    ps.evaluate("(rows) => window.refreshPrinterStatusWidgetFromAggregate(rows)",
                {"Big One": {"id": "BIG", "state": None, "toolheads": [row]}})
    got = _look(ps, TILE)
    _is_text(got, HEAD, *(["PLA <egg>HF</egg>"] if head["item"] else []))
    assert _look(ps, f"{TILE} .fcc-ps-th-id")["text"] == HEAD
    assert got["data"]["toolhead"] == HEAD and got["title"].startswith(starts.format(h=HEAD)), got
    ps.locator(TILE).click()
    assert ps.evaluate("() => [window.__opened, window.__errors]") == [[[HEAD]], []]


def test_a_doubled_heads_chip_names_its_head_whole(ps):
    """Its title escaped only the double quote. RED: an id holding "&amp;" read "&" there
    (the browser decodes an attribute), naming a head FCC doesn't have."""
    head = 'HEAD "3" &amp; CO'
    row = {"id": head, "position": 0, "unbound": False, "item": ITEM, "loaded_count": 2, "loaded_ids": [57, 58]}
    ps.evaluate("(rows) => window.refreshPrinterStatusWidgetFromAggregate(rows)",
                {"Big One": {"id": "BIG", "state": None, "toolheads": [row]}})
    got = _look(ps, f"{TILE} .fcc-ps-th-doubled")
    assert got["title"] == (f"{head} holds #57 and #58 — a toolhead holds one spool. Open {head} and eject "
                            "the one that isn't loaded."), got


# --- THE SEARCH PANEL'S MATERIALS --------------------------------------------------------

# A name that holds "&amp;" itself: escaping the quote or the "<" alone still loses it.
MATERIAL = 'PLA "Odd" <b>Shelf</b> &amp; Co'


@pytest.fixture
def search(isolated_page):
    page = isolated_page
    page.set_default_timeout(8000)
    page.set_content('<!doctype html><html><head><meta charset="utf-8"></head><body><div id="toast-container"></div>'
                     + (COMPONENTS / "offcanvas_search.html").read_text(encoding="utf-8") + "</body></html>")
    page.add_script_tag(content=PANEL_PRELUDE + LOOK)
    page.evaluate("""(materials) => { window.__searched = [];
        window.__si = window.setInterval; window.setInterval = () => 0;
        window.fetch = (url) => { const u = String(url);
            if (u.startsWith('/api/search')) window.__searched.push(new URLSearchParams(u.split('?')[1]).get('material'));
            return Promise.resolve({ ok: true, status: 200,
                json: () => Promise.resolve({ success: true, materials, results: [] }) }); }; }""", [MATERIAL, "PETG"])
    for name in ("overlay_mount.js", "inv_core.js", "inv_search.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate("async () => { window.setInterval = window.__si; window.SearchEngine.init();"
                  " await window.SearchEngine.fetchMaterials(); }")
    return page


def test_the_search_panel_lists_each_material_whole_and_searches_for_it(search):
    """RED: the option's value was "PLA " (cut at the quote), so a search for it asked for a
    material nobody has."""
    options = search.evaluate("() => Array.from(document.querySelectorAll('#global-search-material option'))"
                              ".map((o) => [o.value, o.textContent, o.children.length])")
    assert options == [["", "Any Mat", 0], [MATERIAL, MATERIAL, 0], ["PETG", "PETG", 0]]
    search.locator("#global-search-material").select_option(index=1)
    search.wait_for_function("() => window.__searched.length > 0")
    assert search.evaluate("() => window.__searched[window.__searched.length - 1]") == MATERIAL


def test_a_picked_material_stays_when_the_list_is_read_again(search):
    """RED: the list never matched the options it had drawn, so each read drew it again and
    put the pick back to "Any Mat"."""
    search.locator("#global-search-material").select_option(index=1)
    search.evaluate("() => window.SearchEngine.fetchMaterials()")
    assert search.locator("#global-search-material").evaluate("(s) => s.selectedIndex") == 1


# --- FORCE LOCATION, MERGE AND EDIT FILAMENT (inv_details.js) ------------------------------

# SweetAlert2 comes from a CDN: a stand-in that draws `html` as it does and runs the caller's
# own hooks (didOpen, preConfirm, willClose).
SWAL = r"""
window.Swal = { fire: (o) => new Promise((resolve) => {
    const box = document.createElement('div');
    box.id = 'swal-standin';
    box.innerHTML = `<div>${o.title}</div>${o.html}<button class="swal2-confirm">${o.confirmButtonText}</button>`
        + '<button class="swal2-cancel">Cancel</button>';
    (o.target || document.body).appendChild(box);
    const close = (answer) => { if (o.willClose) o.willClose(); box.remove(); resolve(answer); };
    window.Swal.getPopup = () => box;
    window.Swal.clickConfirm = () => close({ isConfirmed: true, value: o.preConfirm() });
    window.Swal.close = () => close({ isConfirmed: false });
    box.querySelector('.swal2-confirm').onclick = () => window.Swal.clickConfirm();
    if (o.didOpen) o.didOpen(box);
}) };
"""

ROOM = 'Back "room" <b>Shelf</b>'
PLACES = [{"LocationID": BOX, "Name": "Left", "Type": "Section"}, {"LocationID": BOX2, "Name": ROOM, "Type": "Section"},
          {"LocationID": "O'Brien & <b>Shelf</b> 3", "Name": "A box", "Type": "Dryer Box", "Max Spools": "4"}]
MANY = PLACES[2]["LocationID"]              # a box of four slots: its picker opens
BRAND = {"id": 4, "name": "Some <egg>Brand</egg>"}
SRC = filament(id=12, name="Robin's <b>Shelf</b> &amp; \"Blue\"", vendor=BRAND)
TGT = filament(id=13, name="Jet \"Black\" <b>Shelf</b> &amp; Co", vendor=BRAND)
SRC_LABEL = "#12 — Some <egg>Brand</egg> PLA Robin's <b>Shelf</b> &amp; \"Blue\""
TGT_LABEL = '#13 — Some <egg>Brand</egg> PLA Jet "Black" <b>Shelf</b> &amp; Co'


@pytest.fixture
def details(isolated_page):
    isolated_page.set_default_timeout(8000)
    page = load(isolated_page, {
        "/api/locations": PLACES, "/api/manage_contents": {"status": "success", "success": True},
        "/api/filament_details": SRC, "/api/filaments": {"success": True, "filaments": [SRC, TGT]},
        "/api/spools_by_filament": [{"id": 57, "remaining_weight": 800, "location": "SHELF-1",
                                     "filament": {"id": 12}, "extra": {}}],
    }, extra_modules=("ui_builder.js",))
    page.add_script_tag(content=SWAL + LOOK)
    return page


def _force_location(page, current=""):
    page.evaluate("(loc) => { window.promptEditLocation(57, loc, { fromCard: true }); }", current)
    page.wait_for_selector(".swal-loc-item")


def _moved_to(page):
    page.wait_for_function("() => window.__posts.some((p) => p.url === '/api/manage_contents')")
    return [(p["body"]["spool_id"], p["body"]["location"]) for p in posts_to(page, "/api/manage_contents")]


def test_force_locations_list_reads_whole_and_moves_to_the_place_picked(details):
    """RED: a real <b>, and the place's `data-id` cut at the id's quote, so Force Move sent
    the spool to "Bin ", a place FCC doesn't have."""
    _force_location(details)
    got = _look(details, ".swal-loc-item:nth-child(3)")
    _is_text(got, f"{ROOM} ({BOX2})")
    assert got["data"]["id"] == BOX2, got
    details.locator(".swal-loc-item").nth(2).click()
    details.locator(".swal2-confirm").click()
    assert _moved_to(details) == [(57, BOX2)]
    assert errors(details) == []


def test_force_locations_list_opens_on_the_spools_place_whatever_its_case(details):
    """A move of FCC's files a spool in capitals. RED on 03e6524b: no row was marked as where
    it is (Group 71's review)."""
    _force_location(details, BOX2.upper())
    marked = details.evaluate("""() => Array.from(document.querySelectorAll('.swal-loc-item'))
        .filter((i) => i.style.background && i.style.background !== 'transparent').map((i) => i.dataset.id)""")
    assert marked == [BOX2]
    details.locator(".swal2-confirm").click()
    assert _moved_to(details) == [(57, BOX2)]


LIT = "() => (document.querySelector('.swal-loc-item.kb-active') || { dataset: {} }).dataset.id"


def _middle_of(page, row):
    b = page.locator(".swal-loc-item").nth(row).bounding_box()
    return b["x"] + 40, b["y"] + b["height"] / 2


@pytest.mark.parametrize("comes", ["nudge", "toast", "scroll"])
def test_the_arrows_pick_in_force_locations_list_stays_while_the_mouse_rests(details, comes):
    """The list opens under a mouse at rest, and the arrows light another row. RED: a hand laid on
    the mouse moves it a pixel (4e6b4e9d), or a toast over the list goes, and the browser says the
    mouse has come onto the row under it (6e55881c): each cleared the pick, and Enter did nothing.
    The arrows scroll the list, and the browser says so too: each time they began again at the top
    of the list (03e6524b)."""
    details.evaluate("""() => { window.__answers['/api/locations'] = window.__answers['/api/locations'].concat(
        Array.from({ length: 40 }, (_, n) => ({ LocationID: 'BIN-' + (n + 10), Name: 'Bin', Type: 'Shelf' }))); }""")
    _force_location(details)
    x, y = _middle_of(details, 2)
    details.evaluate("() => { window.Swal.close(); }")
    details.mouse.move(x, y)
    _force_location(details)
    details.wait_for_timeout(150)                                   # the browser's own word that it is over the list
    if comes == "toast":
        details.evaluate("""() => { const t = document.createElement('div'); t.id = 'over'; document.body.appendChild(t);
            t.style.cssText = 'position:fixed;inset:0;z-index:99999;background:#400'; }""")
        details.wait_for_timeout(150)
    presses = 25 if comes == "scroll" else 2
    for _ in range(presses):
        details.locator("#swal-override-search").press("ArrowDown")
        details.wait_for_timeout(20 if comes == "scroll" else 0)
    picked = details.locator(".swal-loc-item").nth(presses - 1).get_attribute("data-id")
    assert details.evaluate(LIT) == picked
    if comes == "toast":
        details.evaluate("() => { document.getElementById('over').remove(); }")
    elif comes == "nudge":
        details.mouse.move(x + 1, y)
    details.wait_for_timeout(250)
    assert details.evaluate(LIT) == picked
    details.mouse.move(*_middle_of(details, details.locator(".swal-loc-item").evaluate_all(
        "(rows, [x, y]) => rows.indexOf(document.elementFromPoint(x, y).closest('.swal-loc-item')) - 1", [x, y])))
    assert details.evaluate(LIT) is None                            # onto another row: the pick is the mouse's


def test_the_mouse_wheel_lights_the_row_it_brings_under_the_mouse_in_force_location(details):
    """The wheel is the mouse's own hand: the row it brings under the mouse lights, and an arrow's
    pick is given up. RED on 81aeaf0a: no row lit until the mouse left the one it was on. A key
    pressed after it, and the arrows' own scroll leaves their pick alone again."""
    details.evaluate("""() => { window.__answers['/api/locations'] = window.__answers['/api/locations'].concat(
        Array.from({ length: 40 }, (_, n) => ({ LocationID: 'BIN-' + (n + 10), Name: 'Bin', Type: 'Shelf' }))); }""")
    _force_location(details)
    x, y = _middle_of(details, 2)
    details.mouse.move(x, y)
    details.locator("#swal-override-search").press("ArrowDown")
    assert details.evaluate(LIT) is not None
    under = """([x, y]) => { const r = document.elementFromPoint(x, y).closest('.swal-loc-item');
        return [r.dataset.id, getComputedStyle(r).backgroundColor]; }"""
    was = details.evaluate(under, [x, y])[0]
    details.mouse.wheel(0, 120)
    details.wait_for_function(f"([p, was]) => {{ const [id, look] = ({under})(p); return id !== was && look === 'rgb(34, 34, 34)'; }}",
                              arg=[[x, y], was])
    assert details.evaluate(LIT) is None
    for _ in range(25):
        details.locator("#swal-override-search").press("ArrowDown")
        details.wait_for_timeout(20)
    details.wait_for_timeout(250)
    assert details.evaluate(LIT) == details.locator(".swal-loc-item").nth(24).get_attribute("data-id")


@pytest.mark.parametrize("place", ["SHELF-1", "BIN  2", BOX2])
def test_the_spool_windows_pencil_opens_force_location_on_the_spools_own_place(details, place):
    """Its ✏️, then Force Move with no pick. RED on 03e6524b for the place with two spaces:
    the badge was read back as drawn, one space, and the spool was filed in a place FCC
    doesn't have (Group 71's review)."""
    details.evaluate("""([place]) => {
        window.__answers['/api/spool_details'] = { id: 57, location: place, extra: {}, used_weight: 1,
            remaining_weight: 999, filament: window.__answers['/api/filament_details'] };
        window.__answers['/api/locations'] = window.__answers['/api/locations'].concat(
            [{ LocationID: 'BIN  2', Name: 'Two', Type: 'Shelf' }, { LocationID: 'SHELF-1', Name: 'One', Type: 'Shelf' }]);
        modals.spoolModal = new bootstrap.Modal(document.getElementById('spoolModal'));
        openSpoolDetails(57);
    }""", [place])
    details.wait_for_function("(p) => document.getElementById('detail-location-badge').textContent === p", arg=place)
    details.evaluate("() => document.querySelector(\"#spoolModal [onclick^='promptEditLocation']\").click()")
    details.wait_for_selector(".swal-loc-item", state="attached")
    details.evaluate("() => document.querySelector('.swal2-confirm').click()")
    assert _moved_to(details) == [("57", place)]          # the window holds its number as text


def test_a_force_move_with_no_pick_keeps_the_place_it_opened_on(details):
    """RED: the list opened on "Bin " (the place cut at its quote), so a Force Move with no
    pick filed the spool there."""
    _force_location(details, BOX2)
    details.locator(".swal2-confirm").click()
    assert _moved_to(details) == [(57, BOX2)]


LOG_LINES = {
    "a card's failed read": (
        """() => { window.fetchT = () => Promise.reject(new TypeError('No answer from <egg>FCC</egg>'));
                   window.moveSpoolFromCard(57, 'buffer'); }""",
        "⚠️ ✏️ on #57: Couldn't read #57 from Spoolman, so FCC can't show where it is: nothing was opened. "
        "Try again in a few seconds (No answer from <egg>FCC</egg>)."),
    "a card's spool that is gone": (
        """() => { window.__answers['/api/spool_details'] = { __status: 404, __body: { error: 'No <egg>spool</egg> #57.' } };
                   window.moveSpoolFromCard(57, 'buffer'); }""",
        "⚠️ ✏️ on #57: No <egg>spool</egg> #57."),
    "a question before an unassign": (
        """() => { window.__answers['/api/manage_contents'] = { status: 'requires_confirm', confirm_type: 'active_print',
                       msg: 'HEAD 2 & <B>SHELF</B> is printing', active_prints: [] };
                   window.confirmActivePrint = () => {}; window.fccForceMove(57, '', [], { fromCard: true }); }""",
        f"⚠️ Force Location of #57 needs an active-print confirm: {HEAD2} is printing"),
    "a question before a move": (
        """() => { window.__answers['/api/manage_contents'] = { status: 'requires_confirm',
                       msg: 'HEAD 2 & <B>SHELF</B> is printing' };
                   window.askMoveConfirm = () => {};
                   window.fccForceMove(57, 'SHELF-1', [{ LocationID: 'SHELF-1', Type: 'Shelf' }], { fromCard: true }); }""",
        f"⚠️ Force Location of #57 needs a confirm: {HEAD2} is printing"),
    "a box's picker that was closed": (
        "() => { window.openSlotPicker = () => {}; window.placeOneWithPicker = () => Promise.resolve({ outcome: 'stopped' });"
        f" window.fccForceMove(57, {MANY!r}, {PLACES!r}, {{ fromCard: true }}); }}",
        f"ℹ️ Force Location of #57 into {MANY}: the picker was closed, nothing moved"),
}


@pytest.mark.parametrize("case", LOG_LINES)
def test_a_line_force_location_logs_is_text(details, case):
    """Drawn as the Activity Log draws it. RED: each held an element made from a place's
    id, or from the words it was given."""
    acts, words = LOG_LINES[case]
    details.evaluate(acts)
    details.wait_for_function("() => window.__posts.some((p) => p.url === '/api/log_event')")
    lines = details.evaluate("() => window.__posts.filter((p) => p.url === '/api/log_event')"
                             ".map((p) => window.__asLog(p.body.msg))")
    assert [(line["made"], line["text"]) for line in lines] == [([], words)]


PICKER = "#fcc-merge-filament-overlay"
QUESTION = "#fcc-merge-confirm-overlay"


def _merge_picker(page):
    page.evaluate("() => { modals.filamentModal = new bootstrap.Modal(document.getElementById('filamentModal'));"
                  " openFilamentDetails(12); }")
    page.wait_for_function("() => document.getElementById('filamentModal').classList.contains('show')")
    page.locator("#btn-fil-merge").evaluate("(b) => b.click()")
    page.wait_for_selector(PICKER)


def test_merges_picker_names_the_filament_whole(details):
    """RED: an element of its brand, one of its name, and "&" for the name's "&amp;"."""
    _merge_picker(details)
    got = _look(details, PICKER)
    assert got["made"] == [] and f"Moves every spool of {SRC_LABEL} (1 spool" in got["text"], got


def test_merges_list_offers_each_filament_by_its_whole_name(details):
    """The list's option is what the browser puts in the box. RED: it read "&" for the
    name's "&amp;" (only the double quote was escaped)."""
    _merge_picker(details)
    assert details.evaluate("() => Array.from(document.querySelectorAll('#fcc-merge-target-list option'))"
                            ".map((o) => o.value)") == [TGT_LABEL]


def test_merges_question_names_both_filaments_whole_and_merges_them(details):
    """RED: elements made from both names, in a question about what is deleted."""
    _merge_picker(details)
    details.locator("#fcc-merge-target-input").fill(TGT_LABEL)          # as a pick from the list fills it
    details.locator("#fcc-merge-continue").click()
    details.wait_for_selector(QUESTION)
    got = _look(details, QUESTION)
    assert got["made"] == [], got
    assert f"{SRC_LABEL} → {TGT_LABEL} Then {SRC_LABEL} will be permanently deleted" in got["text"], got
    details.locator("#fcc-merge-confirm-input").fill("MERGE")
    details.locator("#fcc-merge-confirm-go").click()
    details.wait_for_function("() => window.__posts.some((p) => p.url === '/api/filament/12/merge_into/13')")
    details.wait_for_selector("#toast-container .toast-msg")
    toast = details.locator("#toast-container .toast-msg").first.text_content()
    assert f"Merged {SRC_LABEL} → {TGT_LABEL}" in toast, toast          # a toast is text already


def test_a_typed_colour_stays_as_typed_when_the_colours_are_reordered(details):
    """RED: the box was drawn again with what came before the quote."""
    open_form(details, filament(id=12, multi_color_hexes="112233,445566,778899", multi_color_direction="coaxial"))
    boxes = "#editfil-color-extras input[type='text']"
    details.locator(boxes).nth(0).fill('a"b<c')
    details.locator("#editfil-color-extras [data-role='down']").nth(0).click()
    assert details.evaluate("(s) => Array.from(document.querySelectorAll(s)).map((i) => i.value)", boxes) == [
        "#778899", 'a"b<c']


# --- THE LABEL BACKLOG ---------------------------------------------------------------------

def test_mark_printed_names_the_row_it_is_on(isolated_page):
    """A pin, green before Group 71 too: the button's type goes into its click as a JS string."""
    page = isolated_page
    page.set_default_timeout(8000)
    page.set_content('<!doctype html><html><head><meta charset="utf-8"></head><body><div id="toast-container"></div>'
                     + (COMPONENTS / "modals_missing_labels.html").read_text(encoding="utf-8") + "</body></html>")
    page.add_script_tag(content=QS_STUBS)
    for name in ("overlay_mount.js", "inv_core.js", "ui_builder.js", "inv_backlog.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    rows = [{"type": "spool", "id": 57, "filament": {"name": "Red", "material": "PLA"}},
            {"type": "filament", "id": 12, "name": "Blue", "material": "PLA"}]
    page.evaluate("(items) => { window.__answers['/api/print_queue/pending'] = { success: true, items };"
                  " window.fetchBacklog(); }", rows)
    page.wait_for_function("() => document.querySelectorAll('#backlog-list .btn-success').length === 2")
    for i in (0, 1):
        page.locator("#backlog-list .btn-success").nth(i).evaluate("(b) => b.click()")
        page.wait_for_function("() => document.querySelectorAll('#backlog-list .btn-success').length === 2")
    sent = page.evaluate("() => window.__sent.filter((s) => s.url === '/api/print_queue/mark_printed').map((s) => s.body)")
    assert sent == [{"id": 57, "type": "spool"}, {"id": 12, "type": "filament"}]
    assert page.evaluate("() => window.__errors") == []


# --- THE WIZARD ----------------------------------------------------------------------------

# An extra field's name and a choice of one (Spoolman's settings take any text), and a new
# choice a letter away from it. Each holds "&amp;" itself: the windows escaped "<" alone.
FIELD = 'Bed "Max" <b>Shelf</b> &amp; Co'
ODD = 'Odd "Quote" <b>Shelf</b> &amp; Co'
NEW = 'Od "Quote" <b>Shelf</b> &amp; Co'
WIZ_FIELDS = {"success": True, "fields": {
    "filament": [
        {"entity_type": "filament", "field_type": "text", "key": "bed_note", "name": FIELD, "order": 1},
        {"entity_type": "filament", "field_type": "choice", "multi_choice": True, "key": "filament_attributes",
         "name": FIELD, "order": 2, "choices": ["Matte", ODD]}],
    "spool": [
        {"entity_type": "spool", "field_type": "text", "key": "bed_note", "name": FIELD, "order": 1},
        {"entity_type": "spool", "field_type": "text", "key": "shelf_note", "name": "Shelf Note", "order": 2}]}}
WIZ_FIL = dict(_details()["filament"], name='Red "x" <b>Shelf</b> &amp; Co',
               vendor={"id": 2, "name": "Some <egg>Brand</egg>", "extra": {}})
CHIP_FIELD = "#wizard-ms-fil-filament_attributes"
NEW_OPTION = "#fcc-wiz-newchoice"


@pytest.fixture
def wizard(isolated_page):
    page = isolated_page
    page.set_default_timeout(8000)
    page.set_content('<!doctype html><html><head><meta charset="utf-8"></head><body><div id="toast-container"></div>'
                     + (COMPONENTS / "modals_wizard.html").read_text(encoding="utf-8") + "</body></html>")
    page.add_script_tag(content=WIZ_PRELUDE + LOOK)
    for name in ("overlay_mount.js", "inv_core.js", "choice_validation.js", "weight_utils.js",
                 "empty_weight_field.js", "inv_wizard.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate("(a) => { Object.assign(window.__answers, a); }", {
        "/api/external/fields": WIZ_FIELDS, "/api/external/vendors": {"success": True, "vendors": [WIZ_FIL["vendor"]]},
        "/api/locations": [{"LocationID": "SHELF-1", "Name": "Shelf", "Type": "Section"}],
        "/api/filaments": {"success": True, "filaments": [WIZ_FIL]}, "/api/filament_details": WIZ_FIL,
        "/api/spool_details": dict(_details(), filament=WIZ_FIL)})
    return page


def _new_filament(page):
    """The wizard on New Manual Form, its extra fields drawn."""
    page.evaluate("async () => { await window.openWizardModal(); window.wizardSelectType('manual'); }")
    page.wait_for_selector("#wiz_spool_ef_shelf_note", state="attached")


def _options(page, select):
    return page.evaluate("(s) => Array.from(document.querySelectorAll(s + ' option'))"
                         ".map((o) => [o.value, o.textContent, o.children.length])", select)


def test_an_extra_fields_name_is_text_on_its_row_and_its_link_button(wizard):
    """RED: a real <b> in the label, and the button's title cut at the name's quote."""
    _new_filament(wizard)
    row = "#wiz-spool-dynamic-extra-fields [data-extra-key='bed_note']"
    label, button = _look(wizard, f"{row} label"), _look(wizard, f"{row} .wizard-sync-btn")
    assert (label["made"], label["text"], button["title"]) == (
        [], f"{FIELD}🔗", f"Synced with Filament's {FIELD}. Click to unlink.")


def test_a_fields_link_button_asks_by_whole_names_and_links_its_own_field(wizard):
    """Its click carries the field's key. RED: the list of filament fields read "&" for a
    name's own "&amp;"."""
    _new_filament(wizard)
    button = ".wizard-sync-btn[data-sync-target='%s']"
    wizard.locator(button % "bed_note").click()                 # linked as drawn, so this unlinks it
    assert _look(wizard, button % "bed_note")["title"] == "Unlinked. Click to sync with a Filament field."
    wizard.locator(button % "shelf_note").click()               # the filament has no such field: it asks which
    wizard.wait_for_selector("#fcc-wiz-fieldsync-sel")
    assert _options(wizard, "#fcc-wiz-fieldsync-sel") == [
        ["", "-- Select a Field --", 0], ["bed_note", FIELD, 0], ["filament_attributes", FIELD, 0]]
    wizard.locator("#fcc-wiz-fieldsync-sel").select_option("bed_note")
    wizard.locator("#fcc-wiz-fieldsync-confirm").click()
    assert _look(wizard, button % "shelf_note")["title"] == f"Synced with Filament's {FIELD}. Click to unlink."


def test_a_new_options_windows_name_the_field_and_the_value_whole(wizard):
    """The ➕ on a field of tags: what to add, "did you mean", then the last question. RED:
    each read "&" for a name's own "&amp;"."""
    _new_filament(wizard)
    wizard.locator(f"{CHIP_FIELD} + .wizard-multichoice-add").click()
    said = [_look(wizard, NEW_OPTION)]
    wizard.locator("#fcc-wiz-newchoice-input").fill(NEW)
    wizard.locator("#fcc-wiz-newchoice-confirm").click()
    said.append(_look(wizard, NEW_OPTION))
    wizard.locator("#fcc-wiz-sugg-add").click()
    said.append(_look(wizard, NEW_OPTION))
    words = [f"➕ Add New {FIELD} Enter the new value",
             f'🤔 Did you mean {ODD}? A similar {FIELD} already exists. Pick the existing one (recommended) or add '
             f'"{NEW}" as a brand-new value. Add "{NEW}" as new Use "{ODD}"',
             f'⚠️ Add permanent new {FIELD}? Add "{NEW}" as a permanent new {FIELD}? Spoolman']
    assert [(s["made"], s["text"][:len(w)]) for s, w in zip(said, words)] == [([], w) for w in words]
    wizard.locator("#fcc-wiz-addnew-confirm").click()
    wizard.wait_for_selector(f"{CHIP_FIELD} .dynamic-chip")
    assert wizard.evaluate("() => window.__posts.map((p) => p.body)") == [
        {"entity_type": "filament", "key": "filament_attributes", "new_choice": NEW}]
    assert _look(wizard, f"{CHIP_FIELD} .dynamic-chip")["data"]["value"] == NEW


def _chips(page):
    return page.evaluate("(s) => Array.from(document.querySelectorAll(s)).map((c) => c.dataset.value)",
                         f"{CHIP_FIELD} .dynamic-chip")


@pytest.mark.parametrize("typed_first", [False, True], ids=["in-the-window", "in-the-tags-box"])
def test_the_tag_fcc_suggests_is_added_when_it_is_used(wizard, typed_first):
    """"Did you mean Matte?", Use "Matte" (Group 71's review). RED on 03e6524b: the window
    closed with no tag and no word, what was typed gone, and the filament was saved without
    it."""
    _new_filament(wizard)
    if typed_first:
        wizard.locator("#wiz_fil_ef_filament_attributes").click()
        wizard.locator("#wiz_fil_ef_filament_attributes").press_sequentially("Mate")
    wizard.locator(f"{CHIP_FIELD} + .wizard-multichoice-add").click()
    if not typed_first:
        wizard.locator("#fcc-wiz-newchoice-input").fill("Mate")
    wizard.locator("#fcc-wiz-newchoice-confirm").click()
    wizard.locator("#fcc-wiz-sugg-use").click()
    assert _chips(wizard) == ["Matte"] and wizard.locator(NEW_OPTION).count() == 0
    assert wizard.evaluate("() => [window.__posts, window.__errors]") == [[], []]


@pytest.mark.parametrize("by", ["mouse", "keyboard"])
def test_a_tag_with_two_spaces_is_picked_whole(wizard, by):
    """RED on 03e6524b: read back as drawn, its two spaces were one, so the filament got
    another tag, and Spoolman a new choice."""
    wizard.evaluate("(t) => { window.__answers['/api/external/fields'].fields.filament[1].choices = ['Silk', t]; }",
                    "Carbon  Fiber")
    _new_filament(wizard)
    box = wizard.locator("#wiz_fil_ef_filament_attributes")
    box.click()
    if by == "mouse":
        wizard.locator(f"{CHIP_FIELD} .autocomplete-option").nth(1).click()
    else:
        for key in ("ArrowDown", "ArrowDown", "Enter"):
            box.press(key)
    assert _chips(wizard) == ["Carbon  Fiber"]
    assert wizard.evaluate("() => window.__posts") == []


def test_an_option_added_with_the_plus_is_picked_by_the_mouse(wizard):
    """A pin: the option the ➕ puts in the field's list takes a press as the list's own do
    (its handler was text with two values between quotes in it)."""
    _new_filament(wizard)
    wizard.locator(f"{CHIP_FIELD} + .wizard-multichoice-add").click()
    wizard.locator("#fcc-wiz-newchoice-input").fill("Glossy")
    wizard.locator("#fcc-wiz-newchoice-confirm").click()
    wizard.locator("#fcc-wiz-addnew-confirm").click()
    wizard.locator(f"{CHIP_FIELD} .dynamic-chip").click()       # taken off again
    assert wizard.locator(f"{CHIP_FIELD} .dynamic-chip").count() == 0
    wizard.locator("#wiz_fil_ef_filament_attributes").click()   # its box: the list opens
    wizard.locator(f"{CHIP_FIELD} .autocomplete-option", has_text="Glossy").click()
    assert wizard.evaluate("(s) => Array.from(document.querySelectorAll(s)).map((c) => c.dataset.value)",
                           f"{CHIP_FIELD} .dynamic-chip") == ["Glossy"]
    assert wizard.evaluate("() => window.__errors") == []


@pytest.mark.parametrize("opens", [
    "async () => { await window.openWizardModal(); window.wizardSelectType('existing'); }",
    "() => { window.openCloneWizard(57); }",
    "() => { window.openNewSpoolFromFilamentWizard(7); }",
    "async () => { await window.openWizardModal(); window.wizardAutoSwitchToExisting(window.__answers['/api/filament_details']); }",
], ids=["the-list", "a-clone", "a-new-spool", "a-scan-that-knows-it"])
def test_an_existing_filament_reads_whole_in_the_wizard(wizard, opens):
    """RED: its brand's and its name's tags were taken for elements, and "&amp;" read "&"."""
    wizard.evaluate(opens)
    wizard.wait_for_function("() => !!document.querySelector('#wiz-existing-results option[value=\"7\"]')")
    assert _options(wizard, "#wiz-existing-results") == [
        ["7", 'Some <egg>Brand</egg> PLA - Red "x" <b>Shelf</b> &amp; Co (ID: 7)', 0]]


def test_a_move_the_wizard_was_refused_is_logged_as_text(wizard):
    """RED: a real <b> of the head's id, which the server's words name."""
    msg = f"Saved your other changes, but #57 was not moved: {HEAD2} is printing."
    wizard.evaluate("""(msg) => window.wizardEditLocationNotMoved({ success: false, msg },
        { spoolId: 57, location: 'X', fields: {}, host: null, placement: null })""", msg)
    lines = wizard.evaluate("() => window.__posts.filter((p) => p.url === '/api/log_event')"
                            ".map((p) => window.__asLog(p.body.msg))")
    assert [(line["made"], line["text"]) for line in lines] == [([], f"❌ Wizard edit: {msg}")]


def test_the_differences_panel_shows_a_colour_as_text(wizard):
    """RED: the page's colour made elements, in its cell and in its swatch."""
    wizard.evaluate("""() => window.wizardRenderFilamentMismatchPanel(7, [{ key: 'color_hex', label: 'Color',
        kind: 'color', stored: '72071C', scanned: '"><b>Shelf</b>' }])""")
    got = _look(wizard, "#wiz-fil-mismatch-panel")
    assert got["made"] == [] and '#"><b>Shelf</b>' in got["text"], got


def test_a_closed_color_sections_row_shows_a_typed_colour_as_text(wizard):
    """RED: a real <b> of what was typed in the colour's box."""
    _new_filament(wizard)
    wizard.locator("#wiz-fil-color_name").fill("Red")
    wizard.locator("#wiz-fil-color_hex_0").fill("<b>Shelf</b>")
    wizard.evaluate("() => window.wizardRefreshAllSectionSummaries()")
    got = _look(wizard, "[data-bs-target='#wiz-fil-color-panel'] .fcc-wiz-section-summary")
    assert got["made"] == [] and "<b>Shelf</b>" in got["text"], got


def test_a_spool_rows_link_and_badge_are_text(wizard):
    """The rows are drawn again when the count changes. RED: a pasted link's "&amp;" read
    "&" in the box from then on, and the page's date made an element."""
    link = "https://prusament.com/spool/1/a1b2c3d4e5/?from=a&amp;b"
    _new_filament(wizard)
    wizard.evaluate("""(url) => { Object.assign(wizardState.spoolRows[0], { url, status: 'ok',
        override: { initial_weight: 1012, extra: { prusament_manufacturing_date: '"2026 <b>Shelf</b>"' } } }); }""", link)
    wizard.locator("#wiz-spool-qty").fill("2")
    row = "[data-spool-row-idx='0']"
    badge = _look(wizard, f"{row} .badge")
    assert (wizard.locator(f"{row} input[type='url']").input_value(), badge["made"], badge["text"]) == (
        link, [], "✓ 1012g · 2026 <b>Shelf</b>")
