"""Group 69.6c, the page: a ⚠️ Low stock row says how many of its filament's
spools are at ❓ Unknown, which its stock no longer counts (Derek, 2026-12-09,
call 3 (b): "Stop counting, say so").

The server sends each such row `lost` ({spools, grams, unknown, words}, the words
from stock_report.lost_words: "+ 1 lost at ❓ Unknown (600 g)"); the row draws the
words as an amber chip after its stock (`[data-stock-lost]`), puts them in the
row's tooltip, and the filter finds them ("lost"). An Out row counts its spools
archived or empty without the lost ones ("0 g · 2 spools archived or empty", or
"0 g in stock" when every spool it has is lost). A row without `lost` (every row
from an older FCC) is drawn as before.

Hermetic: the `panel` fixture of test_low_stock_panel.py (the real overlay_mount,
inv_core and inv_stock modules with the real global.css in `isolated_page`), so
it runs under --offline.
"""
from __future__ import annotations

import copy
import json

from conftest import contrast_offenders
from test_low_stock_panel import (BODY, FILTER, PANEL, REPORT, _answer, _row_texts, _tab, _tabs, _wait_state,
                                  panel)  # noqa: F401 (panel: the fixture)

CHIP = BODY + " [data-stock-lost]"


def _lost_report():
    rep = copy.deepcopy(REPORT)
    # Galaxy Black: 151 g it can find, and 600 g at Unknown.
    rep["low"][0]["lost"] = {"spools": 1, "grams": 600.0, "unknown": 0, "words": "+ 1 lost at ❓ Unknown (600 g)"}
    # Lipstick Red: 3 spools on record, 2 used up and 1 at Unknown of unknown weight.
    rep["out"][0]["spools_total"] = 3
    rep["out"][0]["lost"] = {"spools": 1, "grams": 0.0, "unknown": 1,
                             "words": "+ 1 lost at ❓ Unknown (weight unknown)"}
    return rep


def _chips(page):
    return page.evaluate(f"""() => Array.from(document.querySelectorAll({json.dumps(CHIP)}))
        .map((c) => [c.closest('.fcc-stock-row').dataset.fid, c.textContent.trim(), c.getAttribute('title')])""")


def test_a_low_row_says_its_lost_spools_beside_its_stock(panel):
    page, open_ = panel
    open_(_answer(_lost_report()))
    _wait_state(page, "ready")
    rows = _row_texts(page)
    assert rows[0]["fid"] == "164" and rows[0]["meta"] == "151 g · 1 spool"
    chips = _chips(page)
    assert [c[:2] for c in chips] == [["164", "+ 1 lost at ❓ Unknown (600 g)"]], chips
    assert chips[0][2].startswith("Not counted in stock: FCC has these spools at ❓ Unknown"), chips
    # Still one line at the desktop width, the chip after the stock and before the buttons.
    assert rows[0]["height"] <= 36 and max(rows[0]["tops"]) - min(rows[0]["tops"]) < 6, rows[0]
    order = page.evaluate(f"""() => Array.from(document.querySelector({json.dumps(BODY)} + ' .fcc-stock-row')
        .children).map((c) => c.className.split(' ')[0])""")
    assert order.index("fcc-stock-meta") + 1 == order.index("fcc-stock-lost") < order.index("fcc-stock-buy"), order
    # The row's tooltip says it too.
    title = page.locator(BODY + " .fcc-stock-row").first.get_attribute("title")
    assert title == "Prusament - PLA - Galaxy Black — + 1 lost at ❓ Unknown (600 g)"


def test_an_out_row_counts_its_lost_spools_apart_from_the_used_up_ones(panel):
    page, open_ = panel
    rep = _lost_report()
    # A third filament whose only spool is at Unknown.
    only = copy.deepcopy(rep["out"][0])
    only.update({"filament_id": 21, "display": "Generic - PLA - Mint", "spools_total": 1, "attributes": [],
                 "lost": {"spools": 1, "grams": 600.0, "unknown": 0, "words": "+ 1 lost at ❓ Unknown (600 g)"}})
    rep["out"].insert(1, only)
    open_(_answer(rep))
    _wait_state(page, "ready")
    _tab(page, "out")
    assert [(r["fid"], r["meta"]) for r in _row_texts(page)] == [
        ("20", "0 g · 2 spools archived or empty"),
        ("21", "0 g in stock"),
        ("29", "0 g · no spool on record")]
    assert [c[:2] for c in _chips(page)] == [["20", "+ 1 lost at ❓ Unknown (weight unknown)"],
                                             ["21", "+ 1 lost at ❓ Unknown (600 g)"]]


def test_lost_finds_them_in_the_filter(panel):
    page, open_ = panel
    open_(_answer(_lost_report()))
    _wait_state(page, "ready")
    page.locator(FILTER).fill("lost")
    assert [t[1] for t in _tabs(page)] == ["1/2", "1/2", "0/1"]
    assert [r["fid"] for r in _row_texts(page)] == ["164"]


def test_an_excluded_row_says_its_lost_spools_too(panel):
    page, open_ = panel
    rep = _lost_report()
    rep["excluded"][0]["lost"] = {"spools": 2, "grams": 700.0, "unknown": 0,
                                  "words": "+ 2 lost at ❓ Unknown (700 g)"}
    open_(_answer(rep))
    _wait_state(page, "ready")
    _tab(page, "excluded")
    assert [c[:2] for c in _chips(page)] == [["41", "+ 2 lost at ❓ Unknown (700 g)"]]


def test_the_lost_words_are_text(panel):
    page, open_ = panel
    rep = _lost_report()
    rep["low"][0]["lost"]["words"] = "+ 1 lost <b>here</b> & there"
    open_(_answer(rep))
    _wait_state(page, "ready")
    assert page.locator(CHIP).text_content().strip() == "+ 1 lost <b>here</b> & there"
    assert page.locator(CHIP + " b").count() == 0


def test_a_row_with_no_lost_spools_has_no_chip(panel):
    page, open_ = panel
    open_(_answer(REPORT))
    _wait_state(page, "ready")
    for key in ("low", "out", "excluded"):
        _tab(page, key)
        assert page.locator(CHIP).count() == 0, key
    assert [(r["fid"], r["meta"]) for r in _row_texts(page)] == [("41", "≥ 120 g · 2 spools")]


def test_the_lost_chip_is_readable(panel):
    page, open_ = panel
    open_(_answer(_lost_report()))
    _wait_state(page, "ready")
    assert page.locator(CHIP).count() == 1
    assert contrast_offenders(page.locator(PANEL)) == []
    scored = [o["text"] for o in contrast_offenders(page.locator(PANEL), min_ratio=100)]
    assert any("lost at" in t for t in scored), scored               # the chip is scored
    page.keyboard.press("ArrowDown")                                  # a highlighted row with a chip
    page.keyboard.press("ArrowUp")
    assert contrast_offenders(page.locator(PANEL)) == []
    _tab(page, "out")
    assert contrast_offenders(page.locator(PANEL)) == []
