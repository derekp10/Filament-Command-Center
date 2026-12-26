"""A card holds the number on its spool's old label, however long it is (Group 71's review).

71.1 gave the cards "Legacy: 142". Spoolman's own import writes a long one with no space in
it ("prusament_pla_prusagalaxyblack_1000_175_n"): on a 320 to 330 px card it pushed the
⚖️ weight 45 to 56 px past the card, and in a slot's tile it ran past the tile's edge. And a
DEPLOYED tile floated its weight beside the number: at Large and Extra Large an ordinary
"#303 [Legacy: 142]" left no room for it, and it fell into the brand's line.

Hermetic: the REAL ui_builder.js and global.css in `isolated_page`, over the few Bootstrap
rules the cards use, so it runs under --offline.
"""
from __future__ import annotations

from pathlib import Path

import pytest

HUB = Path(__file__).resolve().parent.parent
MODULES = HUB / "static" / "js" / "modules"
GLOBAL_CSS = HUB / "static" / "css" / "global.css"

BOOTSTRAP_STANDIN = """
*, *::before, *::after { box-sizing: border-box; }
body { margin: 0; font-family: "Segoe UI", system-ui, sans-serif; line-height: 1.5; }
.d-flex { display: flex !important; } .flex-column { flex-direction: column !important; }
.flex-wrap { flex-wrap: wrap !important; } .flex-grow-1 { flex-grow: 1 !important; }
.justify-content-between { justify-content: space-between !important; }
.justify-content-around { justify-content: space-around !important; }
.justify-content-center { justify-content: center !important; }
.align-items-center { align-items: center !important; }
.gap-1 { gap: .25rem !important; } .gap-2 { gap: .5rem !important; }
.text-nowrap { white-space: nowrap !important; } .text-center { text-align: center !important; }
.w-100 { width: 100% !important; } .mt-auto { margin-top: auto !important; }
.ps-1 { padding-left: .25rem !important; } .px-1 { padding-left: .25rem !important; padding-right: .25rem !important; }
.badge { display: inline-block; padding: .35em .65em; font-size: .75em; font-weight: 700; line-height: 1; }
.fs-5 { font-size: 1.25rem !important; }
"""

LONG = "prusament_pla_prusagalaxyblack_1000_175_n"
DEPLOYED = {"is_ghost": True, "deployed_to": "HEAD-1"}

DRAW = r"""([mode, opts, more, legacy, width]) => {
    const host = document.getElementById('host');
    host.style.width = width + 'px';
    host.innerHTML = '<div' + (mode === 'loc_grid' ? ' id="slot-grid-container" style="grid-template-columns: 1fr;"' : '') + '></div>';
    const item = Object.assign({ id: 303, type: 'spool', display: '#303', color: '72071C', color_direction: 'longitudinal',
        location: 'BOX-1', slot: '2', remaining_weight: 1000,
        details: { color_name: 'Galaxy Black', brand: 'Prusament', material: 'PLA', external_id: legacy, weight: 1000 } }, more);
    host.firstElementChild.innerHTML = window.SpoolCardBuilder.buildCard(item, mode, opts);
    const card = host.firstElementChild.firstElementChild;
    const box = card.getBoundingClientRect();
    const past = Array.from(card.querySelectorAll('*')).map((e) => e.getBoundingClientRect())
        .filter((r) => r.width && r.height && r.right > box.right + 1).length;
    const words = (el) => { const r = document.createRange(); r.selectNodeContents(el); return Array.from(r.getClientRects()); };
    const cut = Array.from(card.querySelectorAll('.fcc-subtext, .text-line-1')).some((e) => words(e).some((r) => r.right > box.right + 1));
    const weight = Array.from(card.querySelectorAll('[onclick*="openQuickWeigh"]')).pop();
    const w = weight.getBoundingClientRect();
    const at = document.elementFromPoint(w.left + w.width / 2, w.top + w.height / 2);
    const one = card.querySelector('.text-line-1');
    const two = card.querySelector('.text-line-2');
    return { past, cut, says: card.textContent.replace(/\s+/g, ' '), pressed: !!at && (at === weight || weight.contains(at)),
             inside: w.right <= box.right + 1, tall: Math.round(box.height),
             beside: !one || !one.contains(weight) || w.bottom <= two.getBoundingClientRect().top + 1,
             lines: one ? new Set(words(one).map((r) => Math.round(r.top / 8))).size : 0 };
}"""

CARDS = [("search", {}, {}, 330), ("loc_list", {"locId": "BOX-1", "index": 0}, {}, 320), ("buffer", {"index": 0}, {}, 330),
         ("loc_grid", {"slotNum": 2, "locId": "BOX-1"}, {}, 210), ("loc_grid", {"slotNum": 2, "locId": "BOX-1"}, DEPLOYED, 210)]
CARD_IDS = ["search", "a-places-list", "buffer", "slot-tile", "deployed-tile"]


@pytest.fixture
def cards(isolated_page):
    page = isolated_page
    page.set_viewport_size({"width": 1280, "height": 1200})
    css = BOOTSTRAP_STANDIN + GLOBAL_CSS.read_text(encoding="utf-8")
    page.set_content(f"<!doctype html><html><head><meta charset='utf-8'><style>{css}</style></head>"
                     "<body style='background:#111; margin:20px;'><div id='host'></div></body></html>")
    page.add_script_tag(content="window.registerShortcut = function () {}; window.labelPrintPress = () => {}; window.openQuickWeigh = () => {};")
    for name in ("inv_core.js", "ui_builder.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    return page


@pytest.mark.parametrize("size", ["standard", "xlarge"])
@pytest.mark.parametrize("mode, opts, more, width", CARDS, ids=CARD_IDS)
def test_a_long_old_number_wraps_and_the_weight_stays_on_the_card(cards, mode, opts, more, width, size):
    cards.evaluate("(s) => document.documentElement.setAttribute('data-fcc-text-size', s)", size)
    got = cards.evaluate(DRAW, [mode, opts, more, LONG, width])
    none = cards.evaluate(DRAW, [mode, opts, more, "", width])      # at Extra Large a button leaves so narrow a card anyway
    assert LONG in got["says"]                                      # the whole number
    assert (got["past"], got["cut"], got["inside"], got["pressed"]) == (none["past"], False, True, True), got
    assert none["past"] == 0 or size == "xlarge", none


# (Text size, tile width): what a four-slot box's window gives a tile, 1600 px wide and on a laptop.
TILES = [("standard", 265), ("standard", 245), ("large", 277), ("large", 237), ("xlarge", 228), ("xlarge", 218)]


@pytest.mark.parametrize("size, width", TILES)
def test_a_deployed_tiles_weight_stays_beside_its_number(cards, size, width):
    """RED on the change's own code at Large 237 px and at Extra Large: "Prusament ⚖️ [1000g]
    / PLA". And RED on 4e6b4e9d at Extra Large: the number took three lines beside the weight
    ("#303", "[Legacy:", "142]"); with no room for both on one line, the weight goes under it."""
    cards.evaluate("(s) => document.documentElement.setAttribute('data-fcc-text-size', s)", size)
    got = cards.evaluate(DRAW, ["loc_grid", {"slotNum": 2, "locId": "BOX-1"}, DEPLOYED, "142", width])
    assert got["beside"] is True and "#303 [Legacy: 142]" in got["says"] and "⚖️ [1000g]" in got["says"], got
    assert got["lines"] <= 2, got
    none = cards.evaluate(DRAW, ["loc_grid", {"slotNum": 2, "locId": "BOX-1"}, DEPLOYED, "", width])
    assert none["beside"] is True and none["lines"] == 1 and "Legacy" not in none["says"], none


@pytest.mark.parametrize("mode, opts, more, width", CARDS, ids=CARD_IDS)
def test_a_short_number_leaves_the_card_as_tall_as_it_was(cards, mode, opts, more, width):
    """A pin: at Standard, where the number and the weight fit beside each other."""
    width = max(width, 265)
    short = cards.evaluate(DRAW, [mode, opts, more, "142", width])
    none = cards.evaluate(DRAW, [mode, opts, more, "", width])
    if mode == "loc_grid":
        assert short["tall"] == none["tall"] and short["lines"] == none["lines"] == 1
    assert (short["past"], short["pressed"]) == (0, True)
