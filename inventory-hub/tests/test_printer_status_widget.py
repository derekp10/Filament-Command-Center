"""
Group 9.3 — Printer Status at-a-glance widget.

Renders one row per printer with bound toolheads, each showing a stylized
schematic (color-tinted block + horizontal weight bar). Auto-refreshes on
`inventory:sync-pulse`. Click on a toolhead block opens the Location
Manager focused on that toolhead.
"""
from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from playwright.sync_api import Page, expect


TEST_BOX = "PM-DB-1"
TEST_TOOLHEAD = "XL-1"


@pytest.fixture
def bound_xl1(borrow_box_bindings):
    """Ensure XL-1 has at least one bound source slot so the widget shows
    a row for the XL printer. PM-DB-1 goes back to its fixed baseline on
    teardown (conftest `borrow_box_bindings`)."""
    borrow_box_bindings(TEST_BOX, {"1": TEST_TOOLHEAD})


@pytest.mark.usefixtures("require_server", "bound_xl1")
def test_widget_renders_for_bound_printer(page: Page, base_url):
    page.goto(base_url)
    page.wait_for_selector("#buffer-zone", timeout=10000)
    # Allow the initial aggregate fetch to land.
    page.wait_for_function(
        "() => { const w = document.getElementById('printer-status-widget'); "
        "return w && w.style.display !== 'none' && w.querySelector('.fcc-ps-row'); }",
        timeout=8000,
    )
    expect(page.locator("#printer-status-widget")).to_be_visible()
    # Other printers in the dev printer_map may also surface here; at
    # minimum the XL row must be present.
    assert page.locator(".fcc-ps-row").count() >= 1
    # Toolhead block should be present and clickable.
    th_block = page.locator(f".fcc-ps-th[data-toolhead='{TEST_TOOLHEAD}']").first
    expect(th_block).to_be_visible()


@pytest.mark.usefixtures("require_server", "bound_xl1")
def test_widget_toolhead_click_opens_quickswap(page: Page, base_url):
    page.goto(base_url)
    page.wait_for_selector("#buffer-zone", timeout=10000)
    page.wait_for_function(
        "() => document.querySelector('.fcc-ps-th')",
        timeout=12000,
    )
    # Click the toolhead block — should open the manage modal on that
    # toolhead so the user is one step from a Quick-Swap.
    page.locator(f".fcc-ps-th[data-toolhead='{TEST_TOOLHEAD}']").first.click()
    expect(page.locator("#manageModal")).to_be_visible(timeout=5000)
    # The Quick-Swap section should be visible since we opened a toolhead.
    expect(page.locator("#manage-quickswap-section")).to_be_visible(timeout=5000)


@pytest.mark.usefixtures("require_server", "bound_xl1")
def test_widget_collapsible(page: Page, base_url):
    """Collapsed mode hides the per-printer body and shows a single chip
    strip inline with the header — every toolhead from every printer in
    the user's printer order."""
    page.goto(base_url)
    page.wait_for_selector("#buffer-zone", timeout=10000)
    page.wait_for_function(
        "() => document.querySelector('.fcc-ps-th')",
        timeout=12000,
    )
    body = page.locator("#printer-status-widget .fcc-ps-body").first
    header_chips = page.locator("#printer-status-widget .fcc-ps-header-chips").first
    expect(body).to_be_visible()
    expect(header_chips).to_be_hidden()
    # Click header to collapse → header chip strip becomes the entire view.
    page.locator("#printer-status-widget .fcc-ps-header-bar").click()
    expect(body).to_be_hidden(timeout=2000)
    expect(header_chips).to_be_visible(timeout=2000)
    # Click again to re-expand.
    page.locator("#printer-status-widget .fcc-ps-header-bar").click()
    expect(body).to_be_visible(timeout=2000)
    expect(header_chips).to_be_hidden(timeout=2000)


@pytest.mark.usefixtures("require_server", "bound_xl1")
def test_collapsed_header_chip_clickable(page: Page, base_url):
    """A chip in the collapsed header strip is a Quick-Swap entry point,
    same as the expanded block."""
    page.goto(base_url)
    page.wait_for_selector("#buffer-zone", timeout=10000)
    page.wait_for_function(
        "() => document.querySelector('.fcc-ps-th')",
        timeout=12000,
    )
    page.locator("#printer-status-widget .fcc-ps-header-bar").click()
    chip = page.locator(
        f"#printer-status-widget .fcc-ps-header-chips .fcc-ps-mini[data-toolhead='{TEST_TOOLHEAD}']"
    ).first
    expect(chip).to_be_visible(timeout=3000)
    chip.click()
    expect(page.locator("#manageModal")).to_be_visible(timeout=5000)
    expect(page.locator("#manage-quickswap-section")).to_be_visible(timeout=5000)


@pytest.mark.usefixtures("require_server", "bound_xl1")
def test_collapsed_strip_shows_printer_state(page: Page, base_url):
    """The collapsed header strip leads each printer group with a state chip
    (buglist 2026-06-13) so live printer state is visible WITHOUT expanding the
    widget. Same color vocabulary as the expanded badge (shared _stateMeta)."""
    page.goto(base_url)
    page.wait_for_selector("#buffer-zone", timeout=10000)
    # Wait for the bulk-pulse payload (which carries `state`) to render a badge.
    page.wait_for_function(
        "() => document.querySelectorAll('#printer-status-widget .fcc-ps-state').length > 0",
        timeout=12000,
    )
    # Collapse so the header chip strip is the active view.
    page.evaluate(
        "() => { localStorage.setItem('fcc.printerStatus.collapsed', '0');"
        "        if (window.togglePrinterStatusWidget) window.togglePrinterStatusWidget(); }"
    )
    page.wait_for_timeout(300)
    groups = page.locator("#printer-status-widget .fcc-ps-header-chips .fcc-ps-printer-group")
    assert groups.count() >= 1, "collapsed strip should render at least one printer group"
    # Each group leads with a compact state chip.
    chip = page.locator(
        "#printer-status-widget .fcc-ps-header-chips "
        ".fcc-ps-printer-group .fcc-ps-state.fcc-ps-state-chip"
    ).first
    expect(chip).to_be_visible(timeout=3000)
    assert chip.inner_text().strip(), "state chip must show the printer state text"


@pytest.mark.usefixtures("require_server")
def test_widget_visual_collapsed_baseline(page: Page, base_url, snapshot):
    """Pin the collapsed-state header layout, on a made-up fleet
    (conftest.stub_printer_fleet: a PRINTING printer with two loaded heads
    and an empty one, an IDLE printer with two unbound heads). The capture of
    dev's live printers matched only while the snapshot comparator ignored
    colour: their states, spools and grams change with every print
    (readability review, 2026-10-21). No dev binding is borrowed any more."""
    from conftest import stub_printer_fleet
    stub_printer_fleet(page)
    page.goto(base_url)
    page.wait_for_selector("#buffer-zone", timeout=10000)
    page.wait_for_function(
        "() => document.querySelector(\".fcc-ps-th[data-toolhead='ZV-1']\")"
        " && document.querySelectorAll('#printer-status-widget .fcc-ps-header-chips .fcc-ps-state').length === 2",
        timeout=12000,
    )
    # Collapse via the toggle so only the header shell is visible.
    page.evaluate("() => { localStorage.setItem('fcc.printerStatus.collapsed', '1'); }")
    page.evaluate("() => { if (window.togglePrinterStatusWidget) {"
                  "  localStorage.setItem('fcc.printerStatus.collapsed', '0');"
                  "  window.togglePrinterStatusWidget();"
                  "} }")
    page.wait_for_timeout(300)
    snapshot(page.locator("#printer-status-widget"), "printer-status-widget-collapsed")


# Group 45.5: two made-up printers and NO dryer-box binding anywhere (every
# toolhead_slots answer is empty), one head loaded. Every source the widget
# reads is stubbed, as in the 46.3 label tests below, so no dev box is touched.
# This test used to clear EVERY dryer box in dev, Derek's real multi-slot boxes
# included, and put back whatever it had found (Derek chose stubbed data,
# 2026-10-13).
_UNBOUND_FLEET = {
    "ZZ Unbound A": [{"location_id": "ZA-1", "position": 0}, {"location_id": "ZA-2", "position": 1}],
    "ZZ Unbound B": [{"location_id": "ZB-1", "position": 0}],
}
_UNBOUND_ITEM = {"id": 9011, "color": "00AAFF", "color_direction": "longitudinal",
                 "remaining_weight": 640, "initial_weight": 1000, "display": "#9011 Unbound Test"}


def _stub_unbound_fleet(page: Page):
    def handle(route):
        url = urlsplit(route.request.url)
        if url.path == "/api/printer_map":
            body = {"printers": _UNBOUND_FLEET}
        elif url.path.startswith("/api/machine/") and url.path.endswith("/toolhead_slots"):
            body = {"toolheads": {}, "printer_pool": []}
        elif url.path == "/api/get_contents":
            wanted = (parse_qs(url.query).get("id") or [""])[0].upper()
            body = [_UNBOUND_ITEM] if wanted == "ZA-2" else []
        elif url.path == "/api/dashboard_pulse":
            body = {}
        else:
            route.continue_()
            return
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
    page.route("**/api/**", handle)


@pytest.mark.usefixtures("require_server")
def test_other_sync_pulse_sources_still_refresh_the_widget_at_once(page: Page, base_url):
    """Group 45.8 stopped the widget's client fan-out on HEARTBEAT ticks (the
    tick's printer_status section already rendered it; see
    test_dashboard_pulse_frontend). Any other source, such as an eject, a
    details save or a review, must still refresh it right away instead of
    waiting up to a heartbeat (5-30 s)."""
    page.goto(base_url)
    expect(page.locator("#printer-status-widget .fcc-ps-row").first).to_be_attached(timeout=15000)
    with page.expect_request(lambda r: urlsplit(r.url).path == "/api/printer_map", timeout=5000):
        page.evaluate("() => document.dispatchEvent(new CustomEvent('inventory:sync-pulse',"
                      " { detail: { source: 'eject' } }))")


@pytest.mark.usefixtures("require_server")
def test_widget_shows_unbound_printers_with_placeholder(page: Page, base_url):
    """L140 + box-bounding fix: with zero bound dryer-slots the widget
    previously hid EVERY printer (the symptom that hid Core One on prod
    when only XL had slot_targets). After the fix, every printer in
    printer_map renders. An unbound toolhead that is EMPTY gets the
    "🔗 no bound slot" placeholder; an unbound toolhead that HOLDS a spool
    surfaces the spool (occupancy keys off the toolhead, not the dryer
    box) while keeping the fcc-ps-th-unbound class + 🔗 hint.

    The stubbed heartbeat carries no printer_status, so this also pins the
    Group 45.8 fallback: such a tick still runs the client fan-out."""
    _stub_unbound_fleet(page)
    page.goto(base_url)
    widget = page.locator("#printer-status-widget")
    # Every printer renders although none has a bound slot.
    for name in _UNBOUND_FLEET:
        expect(widget.locator(f".fcc-ps-row[data-printer='{name}']")).to_have_count(1, timeout=10000)
    expect(widget).to_be_visible()

    def tile(th):
        return widget.locator(f".fcc-ps-body .fcc-ps-th[data-toolhead='{th}']").first

    for th in ("ZA-1", "ZA-2", "ZB-1"):
        assert "fcc-ps-th-unbound" in (tile(th).get_attribute("class") or "").split(), th
    # Unbound and empty: the bare placeholder.
    for th in ("ZA-1", "ZB-1"):
        assert tile(th).get_attribute("data-spool-id") is None, th
        assert "no bound slot" in (tile(th).text_content() or ""), th
    # Unbound and loaded: the spool still shows (box-bounding fix), hint kept.
    loaded = tile("ZA-2")
    assert loaded.get_attribute("data-spool-id") == "9011"
    text = loaded.text_content() or ""
    assert "640" in text and "no bound slot" in text, text


@pytest.mark.usefixtures("require_server")
def test_occupied_unbound_toolhead_shows_spool(page: Page, base_url):
    """Box-bounding fix (deterministic, injected payload — no live-data
    dependency): a toolhead with NO dryer-box binding (`unbound: true`) but
    a spool loaded must render the SPOOL, not the bare "no bound slot"
    placeholder, while keeping the fcc-ps-th-unbound class + a 🔗 hint. Pins
    both the expanded tile and the collapsed compact chip."""
    page.goto(base_url)
    page.wait_for_selector("#printer-status-widget", timeout=10000)
    page.wait_for_function(
        "() => typeof window.refreshPrinterStatusWidgetFromAggregate === 'function'",
        timeout=8000,
    )
    # Inject a synthetic printer whose only toolhead is unbound + loaded.
    page.evaluate(
        """() => window.refreshPrinterStatusWidgetFromAggregate({
            'ZZ Test Printer': {
                state: null,
                toolheads: [{
                    id: 'ZZ-1', position: 0, unbound: true,
                    item: { id: 9001, color: '00AAFF', color_direction: 'longitudinal',
                            remaining_weight: 712, display: '#9001 Test Spool' }
                }]
            }
        })"""
    )
    widget = page.locator("#printer-status-widget")
    # Expanded: the unbound tile carries the spool id (occupancy surfaced) AND
    # the 🔗 "no bound slot" hint (discoverability retained).
    tile = widget.locator(".fcc-ps-th-unbound[data-spool-id='9001']").first
    expect(tile).to_be_visible(timeout=4000)
    assert "no bound slot" in tile.inner_text(), "🔗 unbound hint must remain on the loaded tile"
    # It must NOT be the bare placeholder (placeholder has no data-spool-id and
    # no weight body); confirm the spool weight chip rendered.
    assert "712" in tile.inner_text(), "loaded spool weight must render, not be masked"
    # Collapsed: the compact chip shows the swatch + weight + 🔗, not just 🔗.
    page.locator("#printer-status-widget .fcc-ps-header-bar").click()
    chip = widget.locator(".fcc-ps-header-chips .fcc-ps-mini[data-toolhead='ZZ-1']").first
    expect(chip).to_be_visible(timeout=3000)
    chip_txt = chip.inner_text()
    assert "712" in chip_txt, "collapsed chip must show occupancy weight for a loaded unbound toolhead"


@pytest.mark.usefixtures("require_server")
def test_bar_scales_to_initial_weight(page: Page, base_url):
    """24.K — the weight bar fills relative to the spool's OWN initial_weight,
    not a hard-coded 1000g denominator. A 500g spool full at 250g must read
    50%, not 25%. With no total known (66.10 fold (iii): no `capacity`, no own
    total) it shows no fill, never a share of 1000 g, and the 100% cap holds for
    an over-measured spool (remaining > initial). The capacity rule itself is
    tested offline in test_printer_status_capacity_66_10.py."""
    page.goto(base_url)
    page.wait_for_selector("#printer-status-widget", timeout=10000)
    page.wait_for_function(
        "() => typeof window.refreshPrinterStatusWidgetFromAggregate === 'function'",
        timeout=8000,
    )
    page.evaluate(
        """() => window.refreshPrinterStatusWidgetFromAggregate({
            'ZZ Scale Test': { state: null, toolheads: [
                { id: 'ZS-1', position: 0, unbound: false,
                  item: { id: 8101, color: '00AAFF', remaining_weight: 250,
                          initial_weight: 500, display: '#8101 half-of-500g' } },
                { id: 'ZS-2', position: 1, unbound: false,
                  item: { id: 8102, color: '00AAFF', remaining_weight: 250,
                          display: '#8102 no-initial' } },
                { id: 'ZS-3', position: 2, unbound: false,
                  item: { id: 8103, color: '00AAFF', remaining_weight: 600,
                          initial_weight: 500, display: '#8103 over-cap' } }
            ]}
        })"""
    )
    widget = page.locator("#printer-status-widget")
    fill1 = widget.locator(".fcc-ps-th[data-toolhead='ZS-1'] .fcc-ps-th-bar-fill").first
    expect(fill1).to_be_visible(timeout=4000)
    assert fill1.evaluate("el => el.style.width") == "50%", "250/500 should fill 50%"
    # No total known → no fill (66.10 fold (iii); 24.K divided by 1000 here).
    w2 = widget.locator(".fcc-ps-th[data-toolhead='ZS-2'] .fcc-ps-th-bar-fill").first.evaluate(
        "el => el.style.width"
    )
    assert w2 == "0%", f"a spool with no total known should show no fill, got {w2}"
    # Over-measured spool (remaining > initial) stays capped at 100%.
    w3 = widget.locator(".fcc-ps-th[data-toolhead='ZS-3'] .fcc-ps-th-bar-fill").first.evaluate(
        "el => el.style.width"
    )
    assert w3 == "100%", f"600/500 should cap at 100%, got {w3}"


@pytest.mark.usefixtures("require_server")
def test_l56_printer_status_payload_includes_state(api_base_url):
    """L56 — dashboard_pulse's printer_status section must carry each
    printer's PrusaLink state alongside the toolhead list, so a printer's
    live PRINTING / IDLE / OFFLINE shows even between weight changes. The
    state probe reads PrusaLink directly and has no dryer-box dependency
    (neither does occupancy or auto-deduct — both key off the toolhead).
    Probe direct from PrusaLink and pass through; widget rendering tested
    separately."""
    r = requests.get(
        f"{api_base_url}/api/dashboard_pulse?include=printer_status", timeout=15
    )
    assert r.ok, f"dashboard_pulse failed: {r.status_code} {r.text}"
    payload = r.json().get("printer_status") or {}
    assert payload, "expected at least one printer in printer_status"
    for name, info in payload.items():
        assert "state" in info, f"printer {name!r} missing 'state' key"
        st = info["state"]
        # PrusaLink reachable → dict with state + is_active; unreachable → None.
        # Both are valid per L56 (we surface OFFLINE in the UI for None).
        assert st is None or (
            isinstance(st, dict) and "state" in st and "is_active" in st
        ), f"printer {name!r} state malformed: {st!r}"


@pytest.mark.usefixtures("require_server", "bound_xl1")
def test_l56_state_badge_renders_in_widget(page: Page, base_url):
    """L56 — the printer-state badge renders for every printer the widget
    shows. Critically, the badge must SURVIVE a subsequent sync-pulse:
    the legacy `_aggregate()` path returns rows without `state`, and an
    earlier draft of this fix let that path wipe the badge between bulk
    pulses. Wait through a sync-pulse cycle and assert the badge sticks."""
    page.goto(base_url)
    page.wait_for_selector("#buffer-zone", timeout=10000)
    page.wait_for_function(
        "() => document.querySelectorAll('#printer-status-widget .fcc-ps-state').length > 0",
        timeout=12000,
    )
    initial_count = page.evaluate(
        "() => document.querySelectorAll('#printer-status-widget .fcc-ps-state').length"
    )
    assert initial_count > 0, "no state badges rendered on first pulse"
    # Force a sync-pulse to trigger the legacy `_aggregate()` re-render.
    page.evaluate(
        "() => document.dispatchEvent(new CustomEvent('inventory:sync-pulse'))"
    )
    page.wait_for_timeout(500)
    after_count = page.evaluate(
        "() => document.querySelectorAll('#printer-status-widget .fcc-ps-state').length"
    )
    assert after_count == initial_count, (
        f"sync-pulse wiped state badges (initial={initial_count}, after={after_count})"
    )


@pytest.mark.usefixtures("require_server", "bound_xl1")
def test_l361_toolhead_click_survives_rerender(page: Page, base_url):
    """L361 — clicking a toolhead tile must still open the manage modal
    even when the widget has just re-rendered (which happens frequently
    when a printer is actively PRINTING and the state badge / weight
    tick over). The fix moved the click handler to event delegation on
    the widget root, so the handler survives an arbitrary number of
    body re-renders. Without delegation, clicks that landed on a newly-
    rendered toolhead element silently dropped because the per-element
    listener belonged to the prior render generation.
    """
    page.goto(base_url)
    page.wait_for_selector("#buffer-zone", timeout=10000)
    page.wait_for_function(
        "() => document.querySelector('.fcc-ps-th')",
        timeout=12000,
    )
    # Force several full re-renders (mimics rapid sync-pulse during print).
    page.evaluate(
        """() => {
            const w = document.getElementById('printer-status-widget');
            const body = w.querySelector('.fcc-ps-body');
            const saved = body.innerHTML;
            // Wipe + restore three times so any per-element listener is
            // orphaned. Delegation on the widget root survives.
            for (let i = 0; i < 3; i++) {
                body.innerHTML = '';
                body.innerHTML = saved;
            }
        }"""
    )
    page.locator(f".fcc-ps-th[data-toolhead='{TEST_TOOLHEAD}']").first.click()
    expect(page.locator("#manageModal")).to_be_visible(timeout=5000)


# Holds the page's own /api/locations load back 2.5 s (the in-page fetch-delay
# lever from Group 38), so an early openManage always lands in the gap.
_DELAY_LOCATIONS_JS = """(() => {
    const orig = window.fetch;
    window.fetch = (url, opts) => {
        const u = typeof url === 'string' ? url : (url && url.url) || '';
        if (u === '/api/locations') {
            return new Promise(r => setTimeout(r, 2500)).then(() => orig(url, opts));
        }
        return orig(url, opts);
    };
})();"""


@pytest.mark.usefixtures("require_server")
def test_openmanage_before_the_first_locations_load_opens_when_it_lands(page: Page, base_url):
    """Group 45.8: the widget now paints from the first heartbeat, ~100 ms after
    load, sooner than the cold /api/locations load (1-2 s on dev). openManage()
    did nothing for an id it hadn't loaded yet, so a tile clicked in that gap
    was lost; test_l361_toolhead_click_survives_rerender went red on it. The
    open is now parked until the load lands."""
    page.add_init_script(_DELAY_LOCATIONS_JS)
    page.goto(base_url, wait_until="domcontentloaded")
    page.wait_for_function("() => typeof window.openManage === 'function'", timeout=10000)
    assert page.evaluate("() => state.allLocations.length") == 0, (
        "the locations landed before the click; the gap this pins was not exercised")
    page.evaluate("(id) => window.openManage(id)", TEST_TOOLHEAD)
    expect(page.locator("#manageModal")).to_be_visible(timeout=10000)
    expect(page.locator("#manage-loc-id")).to_have_value(TEST_TOOLHEAD)


@pytest.mark.usefixtures("require_server")
def test_dashboard_primes_all_locations_for_openmanage(page: Page, base_url, api_base_url):
    """Regression (2026-06-01): the L206 adaptive pulse only fetched
    /api/locations when the Location Manager TABLE was visible, so on the
    bare dashboard `state.allLocations` stayed [] — and openManage() looks the
    id up in allLocations and bails silently if missing. That silently broke
    clicking ANY dashboard surface that calls openManage (Printer Status
    widget tiles, spool-card location badges): the click did nothing, no error.
    Fix primes allLocations at startup. This pins it: WITHOUT opening the
    Location Manager, openManage() on a real location must open the modal."""
    # Pick a real location id from the live payload (prefer a toolhead — the
    # reported surface — else any location).
    loc_payload = requests.get(f"{api_base_url}/api/locations", timeout=10).json()
    loc_list = loc_payload if isinstance(loc_payload, list) else loc_payload.get("locations", [])
    toolhead_types = {"tool head", "no mmu direct load", "mmu slot"}
    target = next(
        (l.get("LocationID") for l in loc_list
         if str(l.get("Type", "")).lower() in toolhead_types and l.get("LocationID")),
        None,
    ) or next((l.get("LocationID") for l in loc_list if l.get("LocationID")), None)
    assert target, "no locations available to test openManage against"

    page.goto(base_url)
    page.wait_for_selector("#buffer-zone", timeout=10000)
    page.wait_for_function("() => typeof window.openManage === 'function'", timeout=8000)
    # Let the startup fetchLocations() prime land (single cold fetch populates
    # the location table rows).
    page.wait_for_function(
        "() => document.querySelector('#location-table tr')", timeout=8000
    )
    # Crucially: do NOT open the Location Manager first. openManage must work
    # straight off the dashboard.
    page.evaluate("(id) => window.openManage(id)", target)
    expect(page.locator("#manageModal")).to_be_visible(timeout=5000)


# --- Group 46.3: the toolhead label setting (Settings → This Browser) ---------
# Every source the widget reads answers with the same made-up printer (ZZ-1 empty,
# ZZ-3 = position 2 loaded), and the dashboard pulse carries no printer status, so
# the page's own first render and every later refresh paint the same tiles: no
# race with live data (review finding frontend-8).
_LABEL_KEY = "fcc.printerStatus.toolheadLabel"
_LABEL_ITEM = {"id": 9003, "color": "00AAFF", "color_direction": "longitudinal",
               "remaining_weight": 512, "initial_weight": 1000, "display": "#9003 Label Test"}


def _stub_label_printer(page: Page):
    def handle(route):
        url = urlsplit(route.request.url)
        if url.path == "/api/printer_map":
            body = {"printers": {"ZZ Label Printer": [{"location_id": "ZZ-1", "position": 0},
                                                      {"location_id": "ZZ-3", "position": 2}]}}
        elif url.path.startswith("/api/machine/") and url.path.endswith("/toolhead_slots"):
            body = {"toolheads": {"ZZ-1": [{"box": "ZZ-BOX"}], "ZZ-3": [{"box": "ZZ-BOX"}]}}
        elif url.path == "/api/get_contents":
            wanted = (parse_qs(url.query).get("id") or [""])[0].upper()
            body = [_LABEL_ITEM] if wanted == "ZZ-3" else []
        elif url.path == "/api/dashboard_pulse":
            body = {}
        else:
            route.continue_()
            return
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
    page.route("**/api/**", handle)


def _label_tile(page: Page, toolhead: str):
    return page.locator(f"#printer-status-widget .fcc-ps-th[data-toolhead='{toolhead}']").first


@pytest.mark.usefixtures("require_server")
@pytest.mark.parametrize("mode,loaded,empty", [
    (None, "ZZ-3", "ZZ-1"), ("By ID", "ZZ-3", "ZZ-1"), ("By number", "3", "1"),
    ("By Tool + number", "Tool 3", "Tool 1"),
    # A browser's pick from before Group 50.1 (one of Derek's own heads as a choice's name), rewritten at load.
    ("XL-3", "ZZ-3", "ZZ-1"), ("3", "3", "1"), ("Tool 3", "Tool 3", "Tool 1"),
])
def test_toolhead_label_setting(page: Page, base_url, mode, loaded, empty):
    """46.3 (Derek's "Tool 1", counting from 1 like the printer's screen). The
    tile's visible label changes, and since Group 50.1 the folded strip's ring
    follows it too (Derek, 2026-10-25: he expected the setting to reach the
    strip); data-toolhead and the tooltip keep the full id. HEAD proof (46.3):
    every mode showed the full id. PIN UPDATED DELIBERATELY (Group 50.1,
    2026-10-29): the strip kept the full id until then, and the choices were
    named after one of Derek's heads (XL-3 / 3 / Tool 3) until Derek asked for
    plain words."""
    _stub_label_printer(page)
    if mode is not None:
        page.add_init_script(f"try {{ localStorage.setItem({json.dumps(_LABEL_KEY)}, {json.dumps(mode)}); }} catch (e) {{}}")
    page.goto(base_url)
    tile = _label_tile(page, "ZZ-3")
    expect(tile.locator(".fcc-ps-th-id")).to_have_text(loaded, timeout=10000)
    assert "ZZ-3" in (tile.get_attribute("title") or ""), "the tooltip keeps the full id"
    expect(_label_tile(page, "ZZ-1").locator(".fcc-ps-th-id")).to_have_text(empty, timeout=4000)
    ring = page.locator(
        "#printer-status-widget .fcc-ps-header-chips .fcc-ps-mini[data-toolhead='ZZ-3'] .fcc-ps-ring").first
    assert (ring.text_content() or "").strip() == loaded, "the folded strip follows the label setting"


@pytest.mark.usefixtures("require_server")
def test_changing_the_label_mode_repaints_the_same_data(page: Page, base_url):
    """The label mode is part of the widget's fingerprint. Without it, unchanged
    printer data skipped the repaint, so a Settings change would show only after
    the next spool change. The data here can't change: every source is stubbed."""
    _stub_label_printer(page)
    page.goto(base_url)
    label = _label_tile(page, "ZZ-3").locator(".fcc-ps-th-id")
    expect(label).to_have_text("ZZ-3", timeout=10000)
    page.evaluate("(k) => localStorage.setItem(k, 'By Tool + number')", _LABEL_KEY)
    page.evaluate("() => window.refreshPrinterStatusWidget()")
    expect(label).to_have_text("Tool 3", timeout=5000)


# --- Group 45.8 review: a heartbeat section that failed, or predates a change ---
# One made-up printer with one head, ZF-1. The client fan-out (printer_map,
# toolhead_slots, get_contents) is stubbed to see one spool there; the
# heartbeat's printer_status section is stubbed separately, verbatim.
_FEED_PRINTER = "ZZ Feed Printer"
_FEED_HEAD = "ZF-1"


def _feed_item(sid):
    return {"id": sid, "color": "00AAFF", "color_direction": "longitudinal",
            "remaining_weight": 500, "initial_weight": 1000, "display": f"#{sid} Feed Test"}


def _stub_feed(page: Page, pulse_status, contents_sid):
    def handle(route):
        url = urlsplit(route.request.url)
        if url.path == "/api/printer_map":
            body = {"printers": {_FEED_PRINTER: [{"location_id": _FEED_HEAD, "position": 0}]}}
        elif url.path.startswith("/api/machine/") and url.path.endswith("/toolhead_slots"):
            body = {"toolheads": {_FEED_HEAD: [{"box": "ZZ-BOX"}]}, "printer_pool": []}
        elif url.path == "/api/get_contents":
            wanted = (parse_qs(url.query).get("id") or [""])[0].upper()
            body = [_feed_item(contents_sid)] if wanted == _FEED_HEAD else []
        elif url.path == "/api/dashboard_pulse":
            body = {"printer_status": pulse_status}
        else:
            route.continue_()
            return
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
    page.route("**/api/**", handle)


def _feed_tile(page: Page):
    return page.locator(
        f"#printer-status-widget .fcc-ps-body .fcc-ps-th[data-toolhead='{_FEED_HEAD}']").first


@pytest.mark.usefixtures("require_server")
def test_a_failed_printer_status_section_falls_back_to_the_fan_out(page: Page, base_url):
    """The server sends printer_status: {error: "..."} when it can't build the
    section. The widget used to take that for printer data, throw in its
    fingerprint (aborting the tick before its event), and sit on the loading
    skeleton until the 15 s load fallback. Now that tick takes the fan-out."""
    _stub_feed(page, {"error": "boom"}, 9201)
    page.goto(base_url)
    expect(_feed_tile(page)).to_have_attribute("data-spool-id", "9201", timeout=6000)


_RECORD_TILE_JS = """(head) => {
    window.__fccTileSeq = [];
    const body = document.querySelector('#printer-status-widget .fcc-ps-body');
    const read = () => {
        const t = body.querySelector(`.fcc-ps-th[data-toolhead='${head}']`);
        const v = t ? t.getAttribute('data-spool-id') : null;
        const seq = window.__fccTileSeq;
        if (seq[seq.length - 1] !== v) seq.push(v);
    };
    new MutationObserver(read).observe(body, {childList: true, subtree: true, attributes: true});
}"""


@pytest.mark.usefixtures("require_server")
def test_a_tick_older_than_a_local_change_cannot_leave_the_old_spool_up(page: Page, base_url):
    """The heartbeat here always reports the OLD spool (#9301, a snapshot taken
    before the change); the fan-out sees the new one (#9302). The server reads
    Spoolman before it probes the printers, so in real use such a tick can land
    right after a Quick-Swap's own refresh. After a local change, a tick's stale
    repaint is followed by a fan-out: the new spool is back at once instead of
    staying hidden until the next tick."""
    stale = {_FEED_PRINTER: {"state": None, "toolheads": [
        {"id": _FEED_HEAD, "position": 0, "unbound": False, "item": _feed_item(9301)}]}}
    _stub_feed(page, stale, 9302)
    page.goto(base_url)
    tile = _feed_tile(page)
    expect(tile).to_have_attribute("data-spool-id", "9301", timeout=10000)   # the first tick
    page.evaluate(_RECORD_TILE_JS, _FEED_HEAD)
    page.evaluate("() => document.dispatchEvent(new CustomEvent('inventory:locations-changed'))")
    # The change's own refresh shows the new spool, then the next tick repaints the old one.
    page.wait_for_function(
        """() => { const s = window.__fccTileSeq || [];
                   const i = s.indexOf('9302');
                   return i >= 0 && s.indexOf('9301', i) > i; }""", timeout=12000)
    expect(tile).to_have_attribute("data-spool-id", "9302", timeout=5000)
