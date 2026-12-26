"""The shared spool card (ui_builder.js, SpoolCardBuilder) draws Spoolman's free text as
text in every mode (Group 58 review of 7e3720f, R-6), hermetic.

The REAL inv_core.js (escHtml, getFilamentStyle, makeSwatchHtml, auditLostWords) and
ui_builder.js, in `isolated_page` (a chromium with no route to any network) through
test_slow_scan_slash_js's `scan_page`, so it runs under --offline; each card goes into
a real DOM, so markup in a name would make real elements.

The defect: the core card (search, a location's list, the buffer), the grid's tiles
(a spool stored in a slot, and one deployed from it), the Quick-Swap card and the
buffer's nav cards put the colour name, brand, material, legacy id and display into
their HTML as they came. After Done filed a spool whose filament is "Robin's <Egg> &
Blue" into a box, its Unslotted Items card read "Robin'S & Blue" and held a real <egg>
element. The picker and Printer Status variants already escaped theirs: they are
pinned here not to escape twice. RED on 99f4827 unless a test says it pins what was
already right.

Group 71.2: a place, a slot and a toolhead are text as well, and each button acts on the
very place its card names. The cards wrote them into their HTML and between quotes in
their handlers as they came, so in a place called "O'Brien <b>Shelf</b>" the 📍 badge, ✋,
⏏️ and ↩️ did nothing (a handler that didn't compile), and the ↩️'s own strip opened "Bin2"
for "Bin 2". Group 71.1: the line above the weight says the spool's old label's number,
"Legacy: 42" (a card a test staged with one read "[Legacy:"; the server never sent it).
RED on 03e6524b unless a test says it pins what was already right.
"""
from __future__ import annotations

import pytest

from test_slow_scan_slash_js import MODULES, scan_page  # noqa: F401  (scan_page: the fixture)

COLOUR = "Robin's <Egg> & Blue"
BRAND = "Brand<brandx>X</brandx>"
MATERIAL = "PLA<matx>+</matx>"
LEGACY = "LEG<legx>1</legx>"
ITEM = {"id": 303, "type": "spool", "display": f"#303 {BRAND} {MATERIAL} ({COLOUR})", "color": "72071C",
        "color_direction": "longitudinal", "location": "CR-MDB-1", "slot": "2", "remaining_weight": 500,
        "details": {"color_name": COLOUR, "brand": BRAND, "material": MATERIAL, "external_id": LEGACY,
                    "weight": 500}}
LINE2 = f"{BRAND} {MATERIAL}"

# Each mode and the free text it shows, as the person must read it.
CASES = [
    ("search", {}, {}, [MATERIAL, BRAND, COLOUR]),
    ("loc_list", {"locId": "CR-MDB-1", "index": 0}, {}, [MATERIAL, BRAND, COLOUR]),
    ("buffer", {"isFirst": True, "index": 0}, {}, [MATERIAL, BRAND, COLOUR]),
    ("loc_grid", {"slotNum": 2, "locId": "CR-MDB-1"}, {}, [f"#303 [Legacy: {LEGACY}]", LINE2, COLOUR]),
    ("loc_grid", {"slotNum": 2, "locId": "CR-MDB-1"}, {"is_ghost": True, "deployed_to": "XL-1"},
     [f"#303 [Legacy: {LEGACY}]", LINE2, COLOUR]),
    ("quickswap", {"box": "CR-MDB-1", "slot": "2", "toolhead": "XL-1"}, {}, [COLOUR, LINE2]),
    ("buffer_nav", {"navDirection": "prev", "navAction": "window.prevBuffer()"}, {}, [f"{BRAND} {MATERIAL} ({COLOUR})"]),
    ("buffer_nav", {"navDirection": "next", "navAction": "window.nextBuffer()"}, {}, [f"{BRAND} {MATERIAL} ({COLOUR})"]),
]
# Already escaped (Groups 40.1 and 50.4): the same words, never escaped twice.
ESCAPED_ALREADY = [("picker", {}, {}, [COLOUR, LINE2]), ("printer-status", {}, {}, [COLOUR, MATERIAL])]

BUILD = """([item, mode, opts]) => {
    const host = document.createElement('div');
    host.id = 'fcc-card-host';
    document.body.appendChild(host);
    host.innerHTML = window.SpoolCardBuilder.buildCard(item, mode, opts);
    const made = Array.from(host.querySelectorAll('egg, brandx, matx, legx')).map((e) => e.tagName.toLowerCase());
    const text = host.textContent.replace(/\\s+/g, ' ');
    host.remove();
    return { made, text };
}"""


@pytest.fixture
def cards(scan_page):
    scan_page.add_script_tag(content=(MODULES / "ui_builder.js").read_text(encoding="utf-8"))
    return scan_page


def _card(page, mode, opts, more):
    return page.evaluate(BUILD, [dict(ITEM, **more), mode, opts])


@pytest.mark.parametrize("mode, opts, more, shows", CASES,
                         ids=[f"{c[0]}{'-' + c[1]['navDirection'] if 'navDirection' in c[1] else ''}"
                              f"{'-deployed' if c[2].get('is_ghost') else ''}" for c in CASES])
def test_every_card_draws_spoolmans_free_text_as_text(cards, mode, opts, more, shows):
    got = _card(cards, mode, opts, more)
    assert got["made"] == [], (mode, got)
    for words in shows:
        assert words in got["text"], (mode, words, got["text"])


@pytest.mark.parametrize("mode, opts, more, shows", ESCAPED_ALREADY, ids=[c[0] for c in ESCAPED_ALREADY])
def test_the_variants_that_escaped_already_still_escape_once(cards, mode, opts, more, shows):
    """Pins what was already right: no element, the words as they are, and no "&amp;"
    or "&lt;" from a second escape."""
    got = _card(cards, mode, opts, more)
    assert got["made"] == [], (mode, got)
    for words in shows:
        assert words in got["text"], (mode, words, got["text"])
    assert "&amp;" not in got["text"] and "&lt;" not in got["text"], got["text"]


def test_an_ordinary_spools_card_is_the_same_words(cards):
    """Pins what was already right: an ordinary name reads exactly as before, with no
    escape showing."""
    item = dict(ITEM, display="#57 Some Brand PLA (Red)",
                details={"color_name": "Red", "brand": "Some Brand", "material": "PLA", "weight": 500})
    got = cards.evaluate(BUILD, [item, "loc_list", {"locId": "LR-MDB-1", "index": 0}])
    assert "PLA Some Brand Red" in got["text"] and "&" not in got["text"], got["text"]


# --- Group 71.1: the old label's number --------------------------------------------------

LEGACY_LINE = """([item, mode, opts]) => {
    const host = document.createElement('div');
    host.innerHTML = window.SpoolCardBuilder.buildCard(item, mode, opts);
    const line = host.querySelector('.fcc-subtext');
    return line ? line.textContent.trim() : null;
}"""
CORE_CARDS = [("search", {}), ("loc_list", {"locId": "SHELF-1", "index": 0}), ("buffer", {"isFirst": True, "index": 0})]


@pytest.mark.parametrize("mode, opts", CORE_CARDS, ids=[c[0] for c in CORE_CARDS])
def test_a_spool_card_says_its_old_labels_number(cards, mode, opts):
    def line(legacy, **more):
        return cards.evaluate(LEGACY_LINE, [dict(ITEM, details=dict(ITEM["details"], external_id=legacy), **more), mode, opts])
    assert line("42") == "Legacy: 42"
    assert line("Row 12 b") == "Legacy: Row 12 b"       # whole, not its first word
    assert line(LEGACY) == f"Legacy: {LEGACY}"          # as text (no element: the test above)
    assert line("") == "" and line(None) == ""


def test_a_filaments_card_says_no_old_number(cards):
    """Pins what was already right: a filament's own number is not a spool's old label."""
    item = dict(ITEM, type="filament", id=5, details=dict(ITEM["details"], external_id="42"))
    assert cards.evaluate(LEGACY_LINE, [item, "search", {}]) == ""


# --- Group 71.2: a place is text in a card, and its buttons act on that place ---------------

PLACE = "O'Brien <b>Shelf</b> & \"2\""
SLOT = "2<u>b</u>"
HEAD = "HEAD <i>'1'</i>"
PLACED = dict(ITEM, location=PLACE, slot=SLOT)
GHOST = dict(PLACED, is_ghost=True, deployed_to=HEAD)

# Builds the card, then presses everything in it that has a handler, each with recorders in
# place of the functions a handler calls. `made`: the elements a place's markup became.
PRESS_ALL = """([item, mode, opts]) => {
    const host = document.createElement('div');
    document.body.appendChild(host);
    host.innerHTML = window.SpoolCardBuilder.buildCard(item, mode, opts);
    const calls = [], errors = [];
    for (const name of ['openManage', 'ejectSpool', 'returnDeployedSpool', 'moveSpoolFromCard', 'processScan',
                        'openSpoolDetails', 'openEditWizard', 'labelPrintPress', 'openQuickWeigh', 'quickSwapTap',
                        'removeBufferItem', 'prevBuffer', 'nextBuffer', 'handleSlotInteraction']) {
        window[name] = (...args) => { calls.push([name, ...args.map((a) => (a instanceof Element ? { ...a.dataset } : a))]); };
    }
    const onError = (e) => { errors.push(String(e.message)); e.preventDefault(); };
    window.addEventListener('error', onError);
    for (const el of host.querySelectorAll('[onclick]')) {
        try { el.dispatchEvent(new MouseEvent('click', { bubbles: false, cancelable: true })); } catch (e) { errors.push(String(e)); }
    }
    window.removeEventListener('error', onError);
    const out = { calls, errors, made: host.querySelectorAll('b, i, u').length,
                  text: host.textContent.replace(/\\s+/g, ' '),
                  titles: Array.from(host.querySelectorAll('[title]')).map((e) => e.title) };
    host.remove();
    return out;
}"""


def _pressed(page, item, mode, opts):
    got = page.evaluate(PRESS_ALL, [item, mode, opts])
    assert got["errors"] == [], got["errors"]
    got["of"] = lambda name: [c[1:] for c in got["calls"] if c[0] == name]
    return got


def _words(text):
    return " ".join(text.split())


def test_the_search_cards_place_badge_opens_that_place(cards):
    got = _pressed(cards, PLACED, "search", {})
    assert got["made"] == 0 and _words(PLACE) in _words(got["text"]), got["text"]
    assert got["of"]("openManage") == [[PLACE]]
    assert got["of"]("moveSpoolFromCard") == [[303, "search"]]
    got = _pressed(cards, GHOST, "search", {})
    assert got["made"] == 0 and _words(f"Deployed: {PLACE} (Slot {SLOT})") in _words(got["text"]), got["text"]
    assert got["of"]("openManage") == [[PLACE]]


def test_the_buffer_cards_place_badge_opens_that_place(cards):
    opts = {"isFirst": True, "index": 0}
    got = _pressed(cards, PLACED, "buffer", opts)
    assert got["made"] == 0 and _words(PLACE) in _words(got["text"]), got["text"]
    assert got["of"]("openManage") == [[PLACE]]
    got = _pressed(cards, GHOST, "buffer", opts)
    assert got["made"] == 0 and _words(f"Deployed: {PLACE} (Slot {SLOT})") in _words(got["text"]), got["text"]
    assert got["of"]("openManage") == [[PLACE]]


def test_the_list_cards_buttons_act_on_that_place(cards):
    """The card itself and ✋ PICK take the spool into the buffer from there; 🗑️ takes it off."""
    got = _pressed(cards, PLACED, "loc_list", {"locId": PLACE, "index": 0})
    assert got["made"] == 0, got["text"]
    assert sorted(got["of"]("ejectSpool")) == sorted([[303, PLACE, True], [303, PLACE, True], [303, PLACE, False]])


def test_a_deployed_list_cards_return_names_its_box_its_slot_and_its_toolhead(cards):
    got = _pressed(cards, GHOST, "loc_list", {"locId": "A Room", "index": 0})
    assert got["made"] == 0 and _words(HEAD) in _words(got["text"]), got["text"]
    assert got["of"]("returnDeployedSpool") == [[PLACE, 303, SLOT, HEAD, "A Room"]]


def test_the_grids_buttons_act_on_that_place(cards):
    opts = {"slotNum": 2, "locId": PLACE}
    got = _pressed(cards, PLACED, "loc_grid", opts)
    assert got["made"] == 0
    assert sorted(got["of"]("ejectSpool")) == sorted([[303, PLACE, True], [303, PLACE, False]])
    got = _pressed(cards, GHOST, "loc_grid", opts)
    assert got["made"] == 0 and _words(HEAD) in _words(got["text"]), got["text"]
    assert got["of"]("returnDeployedSpool") == [[PLACE, 303, 2, HEAD, PLACE]]
    assert got["of"]("ejectSpool") == [[303, PLACE, False]]
    assert any(HEAD in t for t in got["titles"]), got["titles"]


def test_the_quick_swap_card_keeps_its_box_its_slot_and_its_toolhead_whole(cards):
    """Its tap reads them back from the card (`dataset`); its ⏏️ names the box."""
    name = "Robin's <Egg> & \"Blue\""
    got = _pressed(cards, dict(PLACED, display=name), "quickswap",
                   {"box": PLACE, "slot": SLOT, "toolhead": HEAD, "showToolhead": True, "titleAttr": f"From {PLACE}"})
    assert got["made"] == 0, got["text"]
    assert _words(f"Slot {SLOT}") in _words(got["text"]) and _words(f"→ {HEAD}") in _words(got["text"]), got["text"]
    [[card]] = got["of"]("quickSwapTap")
    assert {k: card[k] for k in ("box", "slot", "toolhead", "spoolLabel")} == {
        "box": PLACE, "slot": SLOT, "toolhead": HEAD, "spoolLabel": name}
    assert got["of"]("ejectSpool") == [[303, PLACE, False]]
    assert f"From {PLACE}" in got["titles"], got["titles"]


@pytest.mark.parametrize("place", ["Bin 2", "SHELF-2"])
def test_a_place_with_a_space_keeps_it(cards, place):
    """"Bin 2" went to the ↩️ as "Bin2" (its strip kept letters, digits and _.:- only)."""
    item = dict(ITEM, location=place, slot="2", is_ghost=True, deployed_to="Head 1")
    got = _pressed(cards, item, "loc_list", {"locId": place, "index": 0})
    assert got["of"]("returnDeployedSpool") == [[place, 303, "2", "Head 1", place]]
