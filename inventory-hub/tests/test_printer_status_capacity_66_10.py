"""Group 66.10, fold (iii) (Derek, 2026-12-05: "A, fold all three into 66.10"): Printer
Status's weight bar is a share of the spool's total by the server's rule
(spoolman_api.effective_initial_weight: its own total, else its filament's net weight),
never of 1000 g.

The bar used the spool's own `initial_weight` and, without one, 1000 g (24.K): a 750 g
spool whose total lives only on its filament (Spoolman's own fallback) read 40% full at
300 g instead of 40% of 750, and a spool with no total anywhere read as a share of a
kilogram nobody recorded. The head's item now carries `capacity` (the rule's answer, or
None), and with no total known the bar shows no fill and says why in its tooltip. On dev
(a copy of prod, read 2026-12-05) all 267 spools in stock have a total of their own, so
today's bars are unchanged.

Hermetic: the backend half calls the item builder on made-up records; the page half
runs the real widget in `isolated_page` (test_printer_status_even_rows's harness), so
both run under --offline. Base proof: every case fails on 01e0709a (no `capacity` on the
item; the page divides by 1000).

Review of Group 66.10 (D6): an own total of 0 g is a total (the server's rule keeps it), so
its bar's title says the total is 0 g, never that the spool has none of its own. Its case
fails on 923015db (one title for both).
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import spoolman_api  # noqa: E402
from test_printer_status_even_rows import _build, _feed  # noqa: E402


def _spool(**kw):
    rec = {"id": 501, "location": "ZC-1", "remaining_weight": 300.0, "used_weight": 450.0,
           "archived": False, "extra": {},
           "filament": {"id": 7, "name": "Galaxy Black", "material": "PLA", "color_hex": "333333",
                        "vendor": {"id": 1, "name": "Maker"}, "weight": 750.0}}
    for k, v in kw.items():
        if k == "fil":
            rec["filament"].update(v)
        else:
            rec[k] = v
    return rec


@pytest.mark.parametrize("spool, want", [
    (_spool(initial_weight=1000.0), 1000.0),                                 # its own total
    (_spool(), 750.0),                                                       # its filament's net
    (_spool(initial_weight=None), 750.0),
    (_spool(fil={"weight": None}), None),                                    # nothing known
    (_spool(initial_weight=0, fil={"weight": 750.0}), 0.0),                  # an own 0 is a real 0
], ids=["own", "filament", "own-null", "none", "own-zero"])
def test_the_heads_item_carries_the_spools_total(spool, want):
    item = spoolman_api._build_location_match(spool, "ZC-1", False)
    assert item is not None
    assert item["capacity"] == want, item
    assert item["capacity"] == spoolman_api.effective_initial_weight(spool)
    [bucketed] = spoolman_api.bucket_spools_by_location(["ZC-1"], spools=[spool])["ZC-1"]
    assert bucketed["capacity"] == want


def _item(sid, grams, **kw):
    item = {"id": sid, "display": f"#{sid} Test", "color": "00AAFF", "color_direction": "longitudinal",
            "remaining_weight": grams}
    item.update(kw)
    return item


FLEET = {"ZZ Capacity": {"state": {"state": "IDLE", "is_active": False}, "toolheads": [
    {"id": "ZC-1", "position": 0, "unbound": False, "loaded_count": 1,
     "item": _item(8201, 250, initial_weight=500, capacity=500)},              # own total: 50%
    {"id": "ZC-2", "position": 1, "unbound": False, "loaded_count": 1,
     "item": _item(8202, 300, initial_weight=None, capacity=750)},             # the filament's: 40%
    {"id": "ZC-3", "position": 2, "unbound": False, "loaded_count": 1,
     "item": _item(8203, 250, initial_weight=None, capacity=None)},            # none: no fill
    {"id": "ZC-4", "position": 3, "unbound": False, "loaded_count": 1,
     "item": _item(8204, 600, initial_weight=500, capacity=500)},              # over: capped at 100%
    {"id": "ZC-5", "position": 4, "unbound": False, "loaded_count": 1,
     "item": _item(8205, 0, initial_weight=0, capacity=0)},                    # a total of 0: no fill
]}}

BARS_JS = """() => Object.fromEntries(Array.from(document.querySelectorAll(
    '#printer-status-widget .fcc-ps-th[data-toolhead]')).map((t) => {
        const bar = t.querySelector('.fcc-ps-th-bar');
        const fill = t.querySelector('.fcc-ps-th-bar-fill');
        return [t.dataset.toolhead, {width: fill ? fill.style.width : null,
                                    unknown: bar ? bar.dataset.capacity === 'unknown' : null,
                                    capacity: bar ? (bar.dataset.capacity || null) : null,
                                    title: bar ? (bar.getAttribute('title') || '') : null}];
    }))"""


@pytest.fixture
def widget(isolated_page):
    page = isolated_page
    _build(page)
    yield page
    assert page.evaluate("window.__errors") == []


def test_the_bar_is_a_share_of_the_spools_total(widget):
    widget.set_viewport_size({"width": 1600, "height": 1300})
    _feed(widget, FLEET)
    bars = widget.evaluate(BARS_JS)
    assert bars["ZC-1"]["width"] == "50%", bars
    assert bars["ZC-2"]["width"] == "40%", bars          # was 30%: 300 of an assumed 1000
    assert bars["ZC-4"]["width"] == "100%", bars
    for th in ("ZC-1", "ZC-2", "ZC-4"):
        assert not bars[th]["unknown"] and not bars[th]["capacity"], bars
    # Group 66.10's picture walk: every bar says what it is a share of (RED on 430db1bb: no title).
    assert bars["ZC-1"]["title"] == "The bar shows 250 g left of its 500 g total.", bars
    assert bars["ZC-2"]["title"] == ("The bar shows 300 g left of 750 g, its filament's net weight "
                                     "(the spool has no total of its own)."), bars
    assert bars["ZC-4"]["title"] == "The bar shows 600 g left of its 500 g total.", bars


def test_a_spool_with_no_total_known_gets_no_fill_and_says_why(widget):
    widget.set_viewport_size({"width": 1600, "height": 1300})
    _feed(widget, FLEET)
    bars = widget.evaluate(BARS_JS)
    assert bars["ZC-3"]["width"] == "0%", bars            # was 25%: 250 of an assumed 1000
    assert bars["ZC-3"]["unknown"], bars
    assert "total" in bars["ZC-3"]["title"] and "1000" not in bars["ZC-3"]["title"], bars
    assert "none of its own" in bars["ZC-3"]["title"], bars
    assert bars["ZC-3"]["title"].startswith("The bar can't show how much is left: "), bars


def test_a_spool_whose_total_is_0_g_says_so(widget):
    """Review of Group 66.10 (D6). RED on the base: its title said "it has none of its own,
    and its filament has no net weight", which is false for a spool with a total of 0 g."""
    widget.set_viewport_size({"width": 1600, "height": 1300})
    _feed(widget, FLEET)
    bars = widget.evaluate(BARS_JS)
    assert bars["ZC-5"]["width"] == "0%", bars
    assert bars["ZC-5"]["capacity"] == "zero", bars
    assert bars["ZC-5"]["title"] == ("The bar can't show how much is left: this spool's total is 0 g. "
                                     "Set its total in Edit Spool."), bars


def test_a_change_of_total_alone_redraws_the_bar(widget):
    widget.set_viewport_size({"width": 1600, "height": 1300})
    _feed(widget, FLEET)
    fleet = {"ZZ Capacity": {**FLEET["ZZ Capacity"], "toolheads": [
        dict(th, item=dict(th["item"], capacity=600)) if th["id"] == "ZC-2" else th
        for th in FLEET["ZZ Capacity"]["toolheads"]]}}
    _feed(widget, fleet)
    assert widget.evaluate(BARS_JS)["ZC-2"]["width"] == "50%"     # 300 of 600, the grams unchanged


# --- Group 66.10's picture walk (Derek, 2026-12-06) ------------------------------------------
# "Leaving it blank just reads that it's full, and nothing is wrong": a bar FCC can't fill is
# striped orange across its width, and the tile's own hover says what the bar is a share of.

LOOK_JS = """() => Object.fromEntries(Array.from(document.querySelectorAll(
    '#printer-status-widget .fcc-ps-th[data-toolhead]')).map((t) => {
        const bar = t.querySelector('.fcc-ps-th-bar');
        const cs = getComputedStyle(bar);
        return [t.dataset.toolhead, {image: cs.backgroundImage, tile: t.getAttribute('title') || ''}];
    }))"""


def test_a_bar_fcc_cant_fill_is_striped_orange(widget):
    """RED on 430db1bb: the track stayed its faint grey, which read as nothing wrong."""
    widget.set_viewport_size({"width": 1600, "height": 1300})
    _feed(widget, FLEET)
    look = widget.evaluate(LOOK_JS)
    for th in ("ZC-3", "ZC-5"):
        assert "repeating-linear-gradient" in look[th]["image"], look
        assert "rgb(253, 126, 20)" in look[th]["image"], look
    for th in ("ZC-1", "ZC-2", "ZC-4"):
        assert look[th]["image"] == "none", look


def test_the_tiles_hover_says_what_the_bar_shows(widget):
    """The bar is 6 px tall, so its own hover is hard to find: the tile's says it too.
    RED on 430db1bb."""
    widget.set_viewport_size({"width": 1600, "height": 1300})
    _feed(widget, FLEET)
    look = widget.evaluate(LOOK_JS)
    # PIN UPDATED DELIBERATELY (the walk check of 66.10's picture walk, D4): the grams left
    # once, in the bar's words (the tile said "250g remaining." before them too).
    assert "ZC-1 — #8201 Test — The bar shows 250 g left of its 500 g total. Click to open ZC-1" in look["ZC-1"]["tile"], look
    assert "remaining" not in look["ZC-1"]["tile"], look
    assert "The bar can't show how much is left: FCC doesn't know this spool's total" in look["ZC-3"]["tile"], look
    assert "this spool's total is 0 g. Set its total in Edit Spool. Click to open ZC-5" in look["ZC-5"]["tile"], look


def test_a_total_that_becomes_the_spools_own_redraws_the_words(widget):
    """The same grams, now the spool's own total instead of its filament's: the words follow
    (the render hash counts where the total comes from). RED on 430db1bb."""
    widget.set_viewport_size({"width": 1600, "height": 1300})
    _feed(widget, FLEET)
    fleet = {"ZZ Capacity": {**FLEET["ZZ Capacity"], "toolheads": [
        dict(th, item=dict(th["item"], initial_weight=750)) if th["id"] == "ZC-2" else th
        for th in FLEET["ZZ Capacity"]["toolheads"]]}}
    _feed(widget, fleet)
    bars = widget.evaluate(BARS_JS)
    assert bars["ZC-2"]["width"] == "40%", bars
    assert bars["ZC-2"]["title"] == "The bar shows 300 g left of its 750 g total.", bars


# --- The walk check of 66.10's picture walk (2026-12-06, D4) ----------------------------------

def test_the_tiles_hover_gives_the_grams_left_once_as_its_chip_shows_them(widget):
    """The tile's hover gave the grams left twice ("250g remaining." and "The bar shows 249.6
    g left of its 500 g total."), and the tenths went stale: the render hash counts whole
    grams, so 249.5 after a 0.1 g charge drew nothing and the words kept 249.6. Now once,
    whole, as the tile's chip shows them. RED on 70dff623."""
    widget.set_viewport_size({"width": 1600, "height": 1300})
    tail = " Click to open ZC-1: what it holds, and its Quick-Swap slots."
    for grams, shown in ((249.6, 250), (249.5, 250), (249.4, 249)):
        _feed(widget, {"ZZ Capacity": {**FLEET["ZZ Capacity"], "toolheads": [
            dict(th, item=dict(th["item"], remaining_weight=grams)) if th["id"] == "ZC-1" else th
            for th in FLEET["ZZ Capacity"]["toolheads"]]}})
        words = f"The bar shows {shown} g left of its 500 g total."
        assert widget.evaluate(BARS_JS)["ZC-1"]["title"] == words, grams
        assert widget.evaluate(LOOK_JS)["ZC-1"]["tile"] == f"ZC-1 — #8201 Test — {words}{tail}", grams
        chip = widget.evaluate("() => document.querySelector("
                               "'#printer-status-widget .fcc-ps-th[data-toolhead=ZC-1] .fcc-ps-chip .ms-auto').textContent")
        assert chip.strip() == f"{shown}g", (grams, chip)
