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

from test_printer_status_even_rows import BOOTSTRAP_STANDIN, GLOBAL_CSS
from test_printer_status_even_rows import PAGE as PS_PAGE
from test_printer_status_even_rows import PRELUDE as PS_PRELUDE

HUB = Path(__file__).resolve().parent.parent
MODULES = HUB / "static" / "js" / "modules"
LOC_MGR = HUB / "templates" / "components" / "modals_loc_mgr.html"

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
    """RED: the browser's words went into the line as they came, an element among them."""
    _open_grid(qs, loc=PRINTER, slots=FEED2, contents={BOX: []}, buffered=True)
    qs.evaluate("(s) => { window.__answers['/api/identify_scan'] = 'down'; document.querySelector(s).click(); }",
                f"{GRID} .fcc-qs-slot")
    qs.wait_for_selector(ASK)
    qs.locator("#fcc-quickswap-yes").click()
    got = _logged(qs)
    assert got["made"] == [] and got["text"] == "❌ Deposit network error: No answer from <egg>FCC</egg>", got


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
