"""
Contrast guard — catches gray-on-gray text anywhere inside the Phase 2/3
overlays and sections.

Background: we've chased the same class of bug repeatedly this round —
someone drops a Bootstrap `text-muted` onto a `bg-dark` surface and the
text becomes unreadable. Visual snapshots only catch the specific
placements they happen to capture; this test walks EVERY text-bearing
element in each new surface and asserts computed contrast meets
WCAG AA. If any future change re-introduces low-contrast text, this
fires with a list of exactly which elements.

Uses the `assert_contrast` fixture from conftest.py.
"""
from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect


TEST_BOX = "PM-DB-1"
TEST_TOOLHEAD = "XL-1"


@pytest.fixture
def bound_slot(borrow_box_bindings):
    """Bind PM-DB-1 slot 1 -> XL-1 so the Quick-Swap grid and Bind picker
    render populated rows. PM-DB-1 must be at its fixed baseline first and is
    put back to that baseline afterwards (conftest `borrow_box_bindings`)."""
    borrow_box_bindings(TEST_BOX, {"1": TEST_TOOLHEAD})


# ---------------------------------------------------------------------------
# Bind picker — the immediate offender that prompted this fix
# ---------------------------------------------------------------------------

@pytest.mark.usefixtures("require_server", "bound_slot")
def test_bind_picker_has_no_gray_on_gray_text(page: Page, open_manage_modal, assert_contrast):
    """The exact surface the user reported. Opens the picker, asserts
    every slot-row label meets AA contrast."""
    open_manage_modal(TEST_TOOLHEAD)
    page.locator("#quickswap-bind-slot-btn").click()
    overlay = page.locator("#fcc-bind-picker-overlay")
    # Bind picker fetches /api/dryer_boxes/slots before opening; 8s gives
    # headroom under sweep load, same pattern as other Group 9 timeouts.
    expect(overlay).to_be_visible(timeout=8000)
    # Let the slots list populate.
    expect(page.locator(".fcc-bind-picker-item").first).to_be_visible(timeout=3000)
    assert_contrast(overlay)


# ---------------------------------------------------------------------------
# Quick-Swap grid — populated toolhead view
# ---------------------------------------------------------------------------

@pytest.mark.usefixtures("require_server", "bound_slot")
def test_quickswap_section_has_no_gray_on_gray_text(page: Page, open_manage_modal, assert_contrast):
    open_manage_modal(TEST_TOOLHEAD)
    expect(page.locator(".fcc-qs-slot").first).to_be_visible(timeout=8000)
    assert_contrast(page.locator("#manage-quickswap-section"))


# ---------------------------------------------------------------------------
# Feeds editor — open state on a Dryer Box
# ---------------------------------------------------------------------------

@pytest.mark.usefixtures("require_server", "bound_slot")
def test_feeds_section_has_no_gray_on_gray_text(page: Page, open_manage_modal, assert_contrast):
    open_manage_modal(TEST_BOX)
    # Feeds starts collapsed; open it so the rows render and get asserted.
    page.locator("#feeds-toggle-btn").click()
    page.wait_for_timeout(400)
    assert_contrast(page.locator("#manage-feeds-section"))


# ---------------------------------------------------------------------------
# Confirm overlay — swap prompt
# ---------------------------------------------------------------------------

@pytest.mark.usefixtures("require_server", "bound_slot")
def test_quickswap_confirm_overlay_has_no_gray_on_gray_text(page: Page, open_manage_modal, assert_contrast):
    open_manage_modal(TEST_TOOLHEAD)
    expect(page.locator(".fcc-qs-slot").first).to_be_visible(timeout=8000)
    # Return-to-Slot opens the confirm overlay without needing a loaded spool
    # (it'll land on "nothing to return" if the toolhead is empty, which
    # still renders the same overlay shell we want to check).
    page.locator("#quickswap-return-btn").click()
    overlay = page.locator("#fcc-quickswap-confirm-overlay")
    # Group 40.6: a spool with no obvious slot opens the slot picker before the
    # confirm; Enter takes its highlight (nothing is written: no Yes here).
    page.wait_for_function(
        "!!document.getElementById('fcc-quickswap-confirm-overlay')"
        " || !!document.querySelector('#fcc-slot-picker [data-sp-state=\"ready\"]')", timeout=8000)
    if page.evaluate("!!document.querySelector('#fcc-slot-picker [data-sp-state=\"ready\"]')"):
        page.keyboard.press("Enter")
    # Overlay mount awaits a 3s active-print probe; 8s gives headroom
    # under sweep load (same fix as Group 14.2).
    expect(overlay).to_be_visible(timeout=8000)
    assert_contrast(overlay)


@pytest.mark.usefixtures("require_server")
def test_the_slot_pickers_cancel_qr_reads_while_it_loads_and_on_its_message(page: Page, base_url: str, assert_contrast):
    """Group 62.7(c): the slot picker draws its 📷 CANCEL QR from the start, in the loading
    view and on its "couldn't read" message too. Its read held in the page, then answered
    as failed; nothing sent."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    _read_only(page)
    conftest.quiet_heartbeat(page)
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openSlotPicker === 'function' && typeof state !== 'undefined'")
    page.evaluate("""() => { const real = window.fetch; window.__held = [];
        window.fetch = (url, opts) => (String(url).includes('/api/placement_options')
            ? new Promise((r) => window.__held.push(() => r(new Response(
                JSON.stringify({ read_ok: false, read_error: 'Spoolman did not answer' }),
                { status: 200, headers: { 'Content-Type': 'application/json' } }))))
            : real(url, opts));
        window.openSlotPicker({ location: 'LR-MDB-1', spool: 57 }); }""")
    picker = page.locator("#fcc-slot-picker")
    expect(picker.locator("[data-sp-state='loading'] .fcc-qr-caption")).to_be_visible()
    assert_contrast(picker)
    assert "CANCEL" in " ".join(o.get("text", "") for o in conftest.contrast_offenders(picker, min_ratio=100))
    page.evaluate("() => window.__held.forEach((f) => f())")
    expect(picker.locator("[data-sp-state='message'] .fcc-qr-caption")).to_be_visible()
    assert_contrast(picker)
    page.keyboard.press("Escape")
    expect(picker).to_have_count(0)


@pytest.mark.usefixtures("require_server")
def test_a_questions_held_off_scan_line_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 62.2: the printing yes / no and the Quick-Swap confirm hold off other scans
    now, and say on themselves why a scan did nothing (toasts sit under them), in the
    three-way's look. Each is drawn with nothing sent (every write answered in the
    browser, the printer's answer a stub), a label scanned and held off, the line scored,
    then Escape."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    _read_only(page)
    conftest.quiet_heartbeat(page)
    page.goto(base_url)
    page.wait_for_function("() => typeof window.confirmActivePrint === 'function'"
                           " && typeof window.quickSwapTap === 'function' && typeof state !== 'undefined'")
    page.evaluate("""() => window.confirmActivePrint({
        activePrint: { toolhead: 'XL-3', printer_name: 'XL', state: 'PRINTING' },
        msg: 'Moving #57 now will disrupt the print. Continue?', ids: { overlay: 'fcc-contrast-yes-no' } })""")
    question = page.locator("#fcc-contrast-yes-no")
    expect(question.locator(".fcc-apc-no")).to_be_visible()
    page.evaluate("() => window.processScan('LOC:SHELF-8', 'barcode')")
    expect(question.locator(".fcc-apc-status")).to_be_visible()
    assert_contrast(question)
    scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(question, min_ratio=100))
    assert "Answer the question on screen first" in scored, scored
    page.keyboard.press("Escape")
    expect(question).to_have_count(0)

    page.evaluate("""() => {
        window.checkPrinterForHead = () => Promise.resolve({ active: true, known: true, state: 'PRINTING', printer_name: 'XL' });
        const b = document.createElement('button');
        Object.assign(b.dataset, { toolhead: 'XL-1', box: 'LR-MDB-1', slot: '1', spoolId: '57', spoolLabel: 'PLA Red' });
        window.quickSwapTap(b); }""")
    swap = page.locator("#fcc-quickswap-confirm-overlay")
    expect(swap.locator(".fcc-confirm-qr-row")).to_be_visible(timeout=8000)
    page.evaluate("() => window.processScan('LOC:SHELF-9', 'barcode')")
    expect(swap.locator("#fcc-quickswap-confirm-status")).to_be_visible()
    assert_contrast(swap)
    scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(swap, min_ratio=100))
    assert "Yes, swap or No, cancel" in scored, scored
    page.keyboard.press("Escape")
    expect(swap).to_have_count(0)


@pytest.mark.usefixtures("require_server")
def test_the_delete_question_and_a_refused_deletes_reason_are_readable(page: Page, base_url: str, assert_contrast):
    """Group 62.8 made the delete question a mountOverlay, and the review of Group 62 puts
    a refused delete's reason on it (its toast is drawn under it). Each step is scored:
    the warning, the typed box with its mismatch line, and the refusal. Nothing reaches
    dev: every write is answered in the browser, the DELETE with {}, read as a refusal,
    and the spool id is made up."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    _read_only(page)
    conftest.quiet_heartbeat(page)
    page.goto(base_url)
    page.wait_for_function("() => typeof window.mountOverlay === 'function'"
                           " && !!document.getElementById('btn-spool-delete') && !!document.getElementById('detail-id')")
    page.evaluate("() => { document.getElementById('detail-id').innerText = '424242';"
                  " document.getElementById('btn-spool-delete').click(); }")
    question = page.locator("#fcc-spool-delete-overlay")
    confirm = question.locator("[data-fcc-delete-confirm]")
    expect(confirm).to_be_visible()
    assert_contrast(question)
    confirm.click()                                          # Continue →
    box = page.locator("#fcc-spool-delete-overlay-input")
    expect(box).to_be_focused()
    box.fill("1")
    confirm.click()                                          # Delete forever: no match
    err = page.locator("#fcc-spool-delete-overlay-err")
    expect(err).to_contain_text("Doesn't match")
    assert_contrast(question)
    box.fill("424242")
    confirm.click()
    expect(err).to_contain_text("Delete failed")
    assert_contrast(question)
    scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(question, min_ratio=100))
    assert "Delete failed" in scored, scored
    page.keyboard.press("Escape")
    expect(question).to_have_count(0)


@pytest.mark.usefixtures("require_server")
def test_edit_filaments_close_question_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 62.8: Edit Filament's "Close without saving?" is a mountOverlay. Read-only
    (the filament is read from dev, every write answered in the browser)."""
    from test_edit_filament_close_question_62_8_e2e import QUESTION, _open_dirty
    _open_dirty(page, base_url)
    page.keyboard.press("Escape")
    question = page.locator(QUESTION)
    expect(question).to_be_visible()
    assert_contrast(question)
    page.keyboard.press("Escape")                            # Keep Editing
    expect(question).to_have_count(0)


# ---------------------------------------------------------------------------
# Shortcuts overlay (? help)
# ---------------------------------------------------------------------------

@pytest.mark.usefixtures("require_server")
def test_shortcuts_overlay_has_no_gray_on_gray_text(page: Page, base_url: str, assert_contrast):
    page.goto(base_url)
    page.wait_for_selector("#btn-shortcuts-help", timeout=10000)
    page.locator("#btn-shortcuts-help").click()
    overlay = page.locator("#fcc-shortcuts-overlay")
    expect(overlay).to_be_visible(timeout=3000)
    assert_contrast(overlay)


# ---------------------------------------------------------------------------
# Printer Status widget (Group 9.3) — both expanded and collapsed views
# ---------------------------------------------------------------------------

@pytest.mark.usefixtures("require_server", "bound_slot")
def test_printer_status_widget_expanded_has_no_gray_on_gray_text(
    page: Page, base_url: str, assert_contrast
):
    page.goto(base_url)
    page.wait_for_selector("#buffer-zone", timeout=10000)
    page.wait_for_function(
        "() => document.querySelector('#printer-status-widget .fcc-ps-th')",
        timeout=8000,
    )
    assert_contrast(page.locator("#printer-status-widget"))


@pytest.mark.usefixtures("require_server")
def test_low_stock_panel_has_no_gray_on_gray_text(page: Page, base_url: str, assert_contrast):
    """Group 49.2a — the ⚠️ Low-stock list over the real dashboard: its tabs and
    filter, its rows on every list (one highlighted), tags and Buy links, the
    exclusion dialog, its error state, and the search panel's button
    that opens it, and since Group 69.6c a row's amber "+ 1 lost at ❓ Unknown" chip
    (on a Low row and an Out row, the Low one highlighted). /api/stock_report is
    stubbed, so no dev data is read, and nothing is saved. (Hermetic twin:
    test_low_stock_panel.py.)"""
    import json as _json
    answers = [
        (200, {
            "success": True, "threshold_g": 250.0, "filaments": 2, "spools": 3,
            "low": [{"filament_id": 88, "display": "Overture - PETG - Red Blue", "color": "BA0C2F,0047BB",
                     "color_direction": "coaxial", "grams": 220.4, "spools": 2, "spools_total": 2,
                     "attributes": ["Silk"], "excluded": None,
                     "buy_url": "https://shop.example/s?q=Overture",
                     "lost": {"spools": 1, "grams": 600.0, "unknown": 0,
                              "words": "+ 1 lost at \u2753 Unknown (600 g)"}}],
            "out": [{"filament_id": 20, "display": "Generic - PLA - Lipstick Red", "color": "ff0000",
                     "color_direction": "longitudinal", "grams": 0, "spools": 0, "spools_total": 1,
                     "attributes": [], "excluded": None, "buy_url": None,
                     "lost": {"spools": 2, "grams": None, "unknown": 2,
                              "words": "+ 2 lost at \u2753 Unknown (weight unknown)"}}],
            "excluded": [{"filament_id": 41, "display": "Sunlu - PLA - Glow Green", "color": "55ff55",
                              "color_direction": "longitudinal", "grams": 120.0, "spools": 2, "spools_total": 3,
                              "attributes": [], "buy_url": None,
                              "excluded": {"reason": "Discontinued", "code": "discontinued",
                                               "note": "Prusa stopped making it", "at": "2026-10-20"}}]}),
        (502, {"success": False, "error": "spoolman_unreachable", "msg": "x"}),
    ]

    def _answer(route):
        status, body = answers.pop(0) if len(answers) > 1 else answers[0]
        route.fulfill(status=status, content_type="application/json", body=_json.dumps(body))
    page.route("**/api/stock_report", _answer)
    page.goto(base_url)
    page.wait_for_function("() => window.SearchEngine && typeof window.openLowStockPanel === 'function'")
    page.evaluate("SearchEngine.open()")
    expect(page.locator("#global-search-low-stock")).to_be_visible()
    assert_contrast(page.locator("#global-search-low-stock"))
    page.locator("#global-search-low-stock").click()
    panel = page.locator("#fcc-low-stock-overlay .fcc-stock-panel")
    expect(panel.locator(".fcc-stock-row.kb-active")).to_have_count(1)
    expect(panel.locator(".fcc-stock-row.kb-active [data-stock-lost]")).to_have_count(1)   # 69.6c's chip
    import conftest   # local: keeps this file's header out of other branches' merges
    assert any("lost at" in o.get("text", "") for o in conftest.contrast_offenders(panel, min_ratio=100))
    assert_contrast(panel)
    for key in ("out", "excluded"):                  # every list, the excluded one with its note
        panel.locator(f"[data-stock-tab='{key}']").click()
        expect(panel.locator(".fcc-stock-row.kb-active")).to_have_count(1)
        assert_contrast(panel)
    panel.locator("[data-stock-filter]").fill("glow")
    assert_contrast(panel)
    page.keyboard.press("ArrowDown")                  # out of the filter, into the list
    page.keyboard.press("Delete")                     # the reason dialog (editing), over the real page
    dialog = page.locator("#fcc-low-stock-reason [data-stock-dialog]")
    expect(dialog).to_be_visible()
    assert_contrast(dialog)
    page.keyboard.press("Escape")
    page.evaluate("window.openLowStockPanel()")      # the error state
    expect(panel.locator("[role=alert]")).to_be_visible()
    assert_contrast(panel)


@pytest.mark.usefixtures("require_server")
def test_loose_spools_list_has_no_gray_on_gray_text(page: Page, base_url: str, assert_contrast):
    """Group 58.4 — the 🧺 Loose spools list over the real dashboard: its button in
    the Locations window, its rows (one highlighted) with their place headings and
    tags, a place with no row, its yellow notice, Try again hovered, and the good
    empty read. /api/loose_spools is stubbed, so no dev data is read, and the list
    writes nothing. (Hermetic twin: test_loose_spools_58_4_js.py.)"""
    import json as _json
    import conftest   # local: keeps this file's header out of other branches' merges
    answers = [
        {"read_ok": True, "read_error": None, "count": 3, "places": [
            {"id": "ZQ", "name": "A Room", "type": "Room", "spools": [
                {"id": 1, "display": "#1 Some Brand PLA (Gold)", "color": "F9E352",
                 "color_direction": "longitudinal", "remaining_weight": 912.5}]},
            {"id": "ZQ-CT-1", "name": "A Cart", "type": "Cart", "spools": [
                {"id": 2, "display": "#2 Some Brand PETG (Red Blue)", "color": "BA0C2F,0047BB",
                 "color_direction": "coaxial", "remaining_weight": None}]},
            {"id": "Old Shelf", "name": "Old Shelf", "type": "", "spools": [
                {"id": 3, "display": "#3 Some Brand PLA (White)", "color": "FFFFFF",
                 "color_direction": "longitudinal", "remaining_weight": 19}]}]},
        {"read_ok": False, "read_error": "couldn't read Spoolman (test)", "count": 0, "places": []},
        {"read_ok": True, "read_error": None, "count": 0, "places": []},
    ]

    def _answer(route):
        route.fulfill(status=200, content_type="application/json",
                      body=_json.dumps(answers.pop(0) if len(answers) > 1 else answers[0]))
    page.route("**/api/loose_spools", _answer)
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openLooseList === 'function' && typeof state !== 'undefined'")
    page.evaluate("window.openLocationsModal()")
    button = page.locator("#loc-loose-list-btn")
    expect(button).to_be_visible()
    # The guard scores a root's descendants, so the row of buttons is the root,
    # and the button is shown to be among what it scores.
    row = button.locator("..")
    assert_contrast(row)
    assert any("Loose spools" in o.get("text", "") for o in conftest.contrast_offenders(row, min_ratio=100))
    button.hover()
    assert_contrast(row)
    button.click()
    panel = page.locator("#fcc-loose-list .fcc-loose-panel")
    expect(panel.locator(".fcc-loose-row.kb-active")).to_have_count(1)
    assert_contrast(panel)
    page.keyboard.press("ArrowDown")
    assert_contrast(panel)
    page.evaluate("window.openLooseList({ host: document.getElementById('locMgrModal') })")      # the notice
    expect(panel.locator("[data-loose-notice]")).to_be_visible()
    assert_contrast(panel)
    panel.locator("[data-loose-retry]").hover()
    assert_contrast(panel)
    panel.locator("[data-loose-retry]").click()                                                 # the good empty read
    expect(panel.locator("[data-loose-state='empty']")).to_be_visible()
    assert_contrast(panel)


@pytest.mark.usefixtures("require_server")
def test_the_unknown_lists_archive_window_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 69.1: the Unknown view's 📦 Archive lost spools… over the real dashboard: its
    button (hovered too), the window (a row highlighted, a row ticked, a spool with no total
    that can't be ticked), its question, and the notice a refusal leaves on it. Made-up
    spools: /api/get_contents is answered in the browser, and so is every write
    (test_text_size_guard._read_only; the write-off's own refusal by a route of this test's),
    and the heartbeat is stopped, so nothing redraws the list and nothing reaches dev.
    (Hermetic twin: test_unknown_archive_69_js.py.)"""
    import json as _json
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only

    def _row(sid, display, grams, color, capacity=1000.0, place="SHELF-1", slot="2"):
        return {"id": sid, "display": display, "color": color, "color_direction": "longitudinal", "slot": "",
                "location": "UNKNOWN", "archived": False, "is_ghost": False, "deployed_to": None,
                "remaining_weight": grams, "initial_weight": capacity, "capacity": capacity,
                "details": {"lost_from": {"place": place, "slot": slot, "on": "2026-11-01"}} if place else {}}
    rows = [_row(901, "#901 Some Brand PLA (Gold)", 600.0, "F9E352"),
            _row(902, "#902 Some Brand PETG (Red Blue)", 120.5, "BA0C2F,0047BB", place=""),
            _row(903, "#903 Some Brand PLA (White)", None, "FFFFFF", capacity=None)]
    _read_only(page, extra_get={"/api/get_contents": rows})
    conftest.quiet_heartbeat(page)      # after: the newest route answers first
    page.route("**/api/unknown/archive", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=_json.dumps({"success": False, "msg": "Archiving lost spools is off while an audit is running."})))
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openLostArchive === 'function' && typeof state !== 'undefined'")
    page.evaluate("""() => {
        if (!state.allLocations.some((l) => l.LocationID === 'UNKNOWN')) {
            state.allLocations.push({ LocationID: 'UNKNOWN', Name: 'Unknown', Type: 'Unknown' });
        }
        state.locationsLoaded = true;
        state.heldSpools = [];
        window.openManage('UNKNOWN');
    }""")
    button = page.locator("#manage-contents-list [data-lost-archive-open]")
    expect(button).to_be_visible()
    # The guard scores a root's descendants: the button's row is the root, and the button
    # is shown to be among what it scores.
    bar = button.locator("..")
    assert_contrast(bar)
    assert any("Archive lost spools" in o.get("text", "") for o in conftest.contrast_offenders(bar, min_ratio=100))
    button.hover()
    assert_contrast(bar)
    button.click()
    panel = page.locator("#fcc-lost-archive .fcc-la-panel")
    expect(panel.locator(".fcc-la-row.kb-active")).to_have_count(1)
    assert_contrast(panel)
    panel.locator('.fcc-la-row[data-la-id="901"] .fcc-la-chk').click()          # a ticked row
    assert_contrast(panel)
    go = panel.locator("[data-la-go]")
    go.hover()
    assert_contrast(panel)
    go.click()
    question = page.locator("#fcc-lost-archive-confirm .fcc-apc-panel")
    expect(question).to_be_visible()
    assert_contrast(question)
    question.locator(".fcc-apc-yes").click()                                    # answered by the route above
    expect(panel.locator("[data-la-notice]")).to_be_visible()
    assert_contrast(panel)


@pytest.mark.usefixtures("require_server")
def test_audit_panel_and_pill_are_readable(page: Page, base_url: str, assert_contrast):
    """Group 58: the audit panel had no guard. Every kind of tile, the refusal
    notice, the note, the buttons, and the pill the panel leaves behind on the
    dark page, hovered too. Read-only: the session is a sample, and the heartbeat
    is stopped so nothing closes the panel."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import SAMPLE_AUDIT, _read_only
    _read_only(page, extra_get={"/api/audit_session": SAMPLE_AUDIT})
    conftest.quiet_heartbeat(page)      # after: the newest route answers first
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openAuditPanel === 'function' && typeof state !== 'undefined'")
    page.evaluate("() => { state.auditActive = true; window.updateAuditVisuals(); }")
    panel = page.locator("#fcc-audit-panel-overlay")
    expect(panel.locator("#fcc-audit-panel-done")).to_be_visible()
    page.evaluate("() => window.auditPanelNotice('Already auditing LR-MDB-1. Finish first!')")
    assert_contrast(panel)
    scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(panel, min_ratio=100))
    for words in ("Already auditing", "is filed here", "Extra (found here", "Loaded from here", "#134", "#242",
                  "LR-MDB-2 slot 3", "on XL-4", "extra", "loaded", "scanned", "Asks before moving",
                  "Ends it, nothing moves", "clears itself",
                  # Group 58.2: the Last found strip and what a tile says about a label.
                  "Last found", "#57 is marked: it needs a label", "undo that", "Needs a label", "Scan to mark it",
                  "found, no label read", "needs a label", "label status unknown", "No label to scan?",
                  # Derek's answers of 2026-11-03: a tile's QR (its badge under its name), an
                  # Extra taken back, the strip's 🖨️ and 🔎 Find a spool.
                  "or scan its QR", "not scanned", "Not here after all?", "Add to print queue", "Find a spool",
                  # His second look (sample 5a(i)): the spools still to find first, each group headed;
                  # the Last found box's "↩ Put back" (P7).
                  "Not scanned (1)", "Found (2)", "Put back"):
        assert words in scored, (words, scored)
    # The tile with a QR: the QR's white box holds no text, and its badge moved under the name.
    assert panel.locator("[data-audit-tile='99'] .fcc-audit-tile-qr").count() == 1
    panel.locator("#fcc-audit-label-undo").hover()
    page.wait_for_timeout(200)          # Bootstrap's colour transition
    assert_contrast(panel)
    panel.locator("#fcc-audit-put-back").hover()   # his second look (P7): the box's "↩ Put back"
    page.wait_for_timeout(200)
    assert_contrast(panel)
    # The strip's 🖨️ (2026-11-03, B), for #57, flagged here: under the mouse, then once the
    # label is queued, when it says so and its hover looks like no press. The queue's own
    # 2 s read is answered here with the same queue, so dev's can't change it.
    import json
    panel.locator("#fcc-audit-label-queue").hover()
    page.wait_for_timeout(200)
    assert_contrast(panel)
    queued = [{"id": 57, "type": "spool", "display": "#57"}]
    page.route("**/api/state/queue", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(queued) if route.request.method == "GET" else "{}"))
    page.mouse.move(0, 0)
    page.evaluate("(q) => { window.labelQueue.push(q); window.updateQueueUI(); }", queued[0])
    expect(panel.locator("#fcc-audit-label-queue")).to_contain_text("In the print queue")
    assert_contrast(panel)
    panel.locator("#fcc-audit-label-queue").hover()
    page.wait_for_timeout(200)
    assert_contrast(panel)
    page.mouse.move(0, 0)
    # The strip's other lines are that one's own element and class; each is drawn here.
    for line, row in (("No label was read for #99", {"id": 99, "label_read": False, "flagged_here": False, "label_status": None}),
                      ("#100 is still flagged for a new label", {"id": 100, "label_read": True, "flagged_here": False, "label_status": True}),
                      ("#134's label was read", {"id": 134, "label_read": True, "flagged_here": False, "label_status": False}),
                      # Group 58's review: what a spool off the list is, on the same line.
                      ("Extra: FCC has #134 at LR-MDB-2 slot 3", {"id": 134, "label_read": True, "flagged_here": False,
                                                                  "label_status": False, "rogue": True, "where": "LR-MDB-2 slot 3"}),
                      ("#242 is loaded on XL-4 from here", {"id": 242, "label_read": False, "flagged_here": False,
                                                            "label_status": None, "trail": True, "where": "XL-4"})):
        sample = dict(SAMPLE_AUDIT, last_found=dict(SAMPLE_AUDIT["last_found"], **row))
        page.evaluate("(s) => { const plain = window.fetchT; window.fetchT = (u, ...r) => String(u).includes('/api/audit_session')"
                      " ? Promise.resolve({ json: () => Promise.resolve(s) }) : plain(u, ...r); window.refreshAuditSession(); }", sample)
        expect(panel.locator("#fcc-audit-last-found [role=status]")).to_contain_text(line)
        assert_contrast(panel)
    # Every button that changes colour under the mouse, and a tile of each kind you can
    # press: a tile's hover is a filter, and a brighter one would lift its dark band under
    # its light text. The guard reads brightness() (test_contrast_guard_compositing.py,
    # and test_audit_panel_58_js.py on a real tile).
    for hovered in ("#fcc-audit-panel-needlabel", "#fcc-audit-panel-done", "#fcc-audit-panel-cancel",
                    "#fcc-audit-panel-close", "[data-audit-tile='99']", "[data-audit-tile='57']",
                    # 2026-11-03: an Extra's tile is a button now, and the panel's 🔎.
                    "[data-audit-tile='134']", "#fcc-audit-panel-find",
                    # His second look (section H, (a)): a found tile's own 🏷️, marked here
                    # (#57, yellow with the tag on its dark backing) and not (#100, #134).
                    "[data-audit-tag='57']", "[data-audit-tag='100']", "[data-audit-tag='134']"):
        panel.locator(hovered).hover()
        page.wait_for_timeout(200)      # Bootstrap's colour transition
        assert_contrast(panel)
    # And a 🏷️ on a spool flagged before the audit: its dashed yellow edge.
    flagged = dict(SAMPLE_AUDIT, expected=[dict(r, label_status=True, flagged_here=False) if r["id"] == 100 else r
                                           for r in SAMPLE_AUDIT["expected"]])
    page.evaluate("(s) => { const plain = window.fetchT; window.fetchT = (u, ...r) => String(u).includes('/api/audit_session')"
                  " ? Promise.resolve({ json: () => Promise.resolve(s) }) : plain(u, ...r); window.refreshAuditSession(); }", flagged)
    expect(panel.locator("[data-audit-tag='100'][data-audit-tag-state='flagged']")).to_have_count(1)
    assert_contrast(panel)
    panel.locator("[data-audit-tag='100']").hover()
    page.wait_for_timeout(200)
    assert_contrast(panel)
    page.mouse.move(0, 0)
    # The Last found box with no spool in it, others found: "Nothing is selected" (P2, P7).
    page.evaluate("(s) => { const plain = window.fetchT; window.fetchT = (u, ...r) => String(u).includes('/api/audit_session')"
                  " ? Promise.resolve({ json: () => Promise.resolve(s) }) : plain(u, ...r); window.refreshAuditSession(); }",
                  dict(SAMPLE_AUDIT, last_found=None))
    expect(panel.locator("#fcc-audit-last-none")).to_contain_text("Nothing is selected")
    assert_contrast(panel)
    page.keyboard.press("Escape")
    pill = page.locator("#fcc-audit-pill")
    expect(pill).to_be_visible()
    assert_contrast(pill)
    assert "audit: LR-MDB-1" in " ".join(o.get("text", "") for o in conftest.contrast_offenders(pill, min_ratio=100))
    pill.hover()
    assert_contrast(pill)


@pytest.mark.usefixtures("require_server")
def test_audit_find_window_is_readable(page: Page, base_url: str, assert_contrast):
    """Derek's answers of 2026-11-03, A2: 🔎 Find a spool over the audit panel. Its box and
    hint, each kind of row (every "where", both tags) with the highlighted one and a
    hovered one, the panel's refusal said on it, "Searching…" over older rows (review of
    7e3720f, P-7), a failed search with Try again hovered, and "No spool matches". The session and the search are the routes' shapes, served to
    this browser alone; nothing is picked."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_audit_find_and_tiles_58_js import SEARCH_ROWS
    from test_text_size_guard import SAMPLE_AUDIT, _read_only
    _read_only(page, extra_get={"/api/audit_session": SAMPLE_AUDIT,
                                "/api/search": {"success": True, "results": SEARCH_ROWS}})
    conftest.quiet_heartbeat(page)      # after: the newest route answers first
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openAuditFind === 'function' && typeof state !== 'undefined'")
    page.evaluate("() => { state.auditActive = true; window.updateAuditVisuals(); }")
    panel = page.locator("#fcc-audit-panel-overlay")
    expect(panel.locator("#fcc-audit-panel-done")).to_be_visible()
    panel.locator("#fcc-audit-panel-find").click()
    find = page.locator("#fcc-audit-find")
    expect(find.locator("[data-find-box]")).to_be_focused()
    assert_contrast(find)
    scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(find, min_ratio=100))
    for words in ("Find a spool", "A spool here with no label", "Type a name, color, brand or number.", "Esc closes"):
        assert words in scored, (words, scored)
    find.locator("[data-find-box]").fill("glow")
    expect(find.locator(".fcc-find-row")).to_have_count(len(SEARCH_ROWS))
    page.keyboard.press("ArrowDown")                 # the highlighted row, with the keyboard on it
    page.evaluate("() => window.auditPanelNotice('Already auditing LR-MDB-1. Finish first!')")
    assert_contrast(find)
    scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(find, min_ratio=100))
    for words in ("#99 Some Brand PLA (Glow Blue)", "📍 LR-MDB-1 slot 2", "on the list", "✅ found",
                  "🔗 loaded from LR-MDB-2 slot 4", "❓ Lost: CR-CT-1 slot 2", "Unassigned", "Already auditing"):
        assert words in scored, (words, scored)
    find.locator(".fcc-find-row[data-find-id='200']").hover()
    page.wait_for_timeout(200)
    assert_contrast(find)
    # A newer search on its way over the older rows: "Searching…" at the box's end (review
    # of 7e3720f, P-7). Its answer never comes here.
    page.mouse.move(0, 0)
    page.evaluate("() => { const plain = window.fetchT; window.fetchT = (u, ...r) => String(u).includes('/api/search')"
                  " ? new Promise(() => {}) : plain(u, ...r); }")
    find.locator("[data-find-box]").fill("glow blue")
    expect(find.locator("[data-find-busy]")).to_have_text("Searching…")
    assert_contrast(find)
    assert "Searching…" in " ".join(o.get("text", "") for o in conftest.contrast_offenders(find, min_ratio=100))
    # A failed search, and one that matches nothing.
    page.evaluate("() => { const plain = window.fetchT; window.fetchT = (u, ...r) => String(u).includes('/api/search')"
                  " ? Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ success: false,"
                  " msg: \"Spoolman didn't answer (timed out).\" }) }) : plain(u, ...r); }")
    find.locator("[data-find-box]").fill("glow b")
    expect(find.locator("[data-find-retry]")).to_be_visible()
    find.locator("[data-find-retry]").hover()
    page.wait_for_timeout(200)
    assert_contrast(find)
    assert "Couldn't search" in " ".join(o.get("text", "") for o in conftest.contrast_offenders(find, min_ratio=100))
    page.evaluate("() => { const plain = window.fetchT; window.fetchT = (u, ...r) => String(u).includes('/api/search')"
                  " ? Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ success: true, results: [] }) })"
                  " : plain(u, ...r); }")
    page.mouse.move(0, 0)
    find.locator("[data-find-box]").fill("nothing like it")
    expect(find).to_contain_text("No spool matches")
    assert_contrast(find)
    page.keyboard.press("Escape")
    expect(find).to_have_count(0)


@pytest.mark.usefixtures("require_server")
def test_audit_panel_with_nothing_to_list_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 58: the panel's plain lines, which no sample with tiles draws: before its
    first answer, before a place is scanned, and at a place with nothing filed. Each
    line is proved scored: the guard skips an element it can't read."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only, walk_empty_audit_panel
    _read_only(page)
    conftest.quiet_heartbeat(page)      # after: the newest route answers first
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openAuditPanel === 'function' && typeof state !== 'undefined'")
    lines = iter(("Loading audit state", "Scan a location's label to start.", "Nothing is filed here."))

    def check(panel):
        assert_contrast(panel)
        scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(panel, min_ratio=100))
        assert next(lines) in scored, scored
    walk_empty_audit_panel(page, page.locator("#fcc-audit-panel-overlay"), check)


@pytest.mark.usefixtures("require_server")
@pytest.mark.parametrize("size", ["Standard", "Extra Large"])
def test_audit_done_question_is_readable(page: Page, base_url: str, assert_contrast, size):
    """Group 58: Done's question over the panel: its two lists, each line's reason, "and
    N more", the hold-off's line, the QR captions in the buttons' tones, and the
    panel's Loose spools button, hovered. Drawn from the route's shape with nothing
    sent, and answered with Escape."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import SAMPLE_AUDIT, SAMPLE_QUESTION, _read_only
    page.add_init_script("(() => { try { localStorage.setItem('fcc.textSize', %r); } catch (e) {} })();" % size)
    _read_only(page, extra_get={"/api/audit_session": SAMPLE_AUDIT})
    conftest.quiet_heartbeat(page)      # after: the newest route answers first
    page.goto(base_url)
    page.wait_for_function("() => typeof window.askAuditDone === 'function' && typeof state !== 'undefined'")
    page.evaluate("() => { state.auditActive = true; window.updateAuditVisuals(); }")
    panel = page.locator("#fcc-audit-panel-overlay")
    expect(panel.locator("#fcc-audit-panel-done")).to_be_visible()
    assert_contrast(panel)
    assert "Loose spools" in " ".join(o.get("text", "") for o in conftest.contrast_offenders(panel, min_ratio=100))
    panel.locator("#fcc-audit-panel-loose").hover()
    page.wait_for_timeout(200)          # Bootstrap's colour transition
    assert_contrast(panel)
    page.mouse.move(0, 0)
    page.evaluate("(q) => window.askAuditDone(q)", SAMPLE_QUESTION)
    overlay = page.locator("#fcc-audit-done-question")
    expect(overlay.locator(".fcc-confirm-qr-row")).to_be_visible()
    page.evaluate("() => window.processScan('CMD:DONE', 'barcode')")      # the hold-off's line
    expect(overlay.locator(".fcc-apc-status")).to_be_visible()
    assert_contrast(overlay)
    scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(overlay, min_ratio=100))
    # PIN UPDATED DELIBERATELY (Derek's C, 2026-11-03, for his look): the sample files an
    # Extra here too, so its title and its Yes say both, and its own section lists it.
    # And again (builder B, Q1): every spool a colour tile, each of the tiles' looks
    # ("missing", "extra", "stay"), the place named instead of "here", and no "and N more".
    for words in ("Park 3 at Unknown and file 1 in LR-MDB-1?", "Not scanned, to park at Unknown (3)", "Left where they are (12)",
                  "#134", "605g (slot 2)", "605g", "moved to XL-4", "no longer in Spoolman", "#253", "Do both",
                  "Back to the audit", "Answer the question", "Enter goes back",
                  "Found in LR-MDB-1, FCC had it elsewhere (1)", "#500", "from LR-MDB-2 slot 3"):
        assert words in scored, (words, scored)
    assert "more" not in scored
    assert overlay.locator(".fcc-spool-tile").count() == 16
    # Its lists scrolled to their end, when they scroll: the last tiles under the frame.
    overlay.locator(".fcc-apc-sections").evaluate("(b) => { b.scrollTop = b.scrollHeight; }")
    assert_contrast(overlay)
    assert sum("SCAN" in t.upper() for t in [o["text"] for o in conftest.contrast_offenders(overlay, min_ratio=100)]) >= 2
    page.keyboard.press("Escape")
    expect(overlay).to_have_count(0)


@pytest.mark.usefixtures("require_server")
@pytest.mark.parametrize("width, height, size", [(1600, 1300, "Standard"), (1366, 768, "Extra Large"), (390, 844, "Standard")])
def test_audit_report_window_is_readable(page: Page, base_url: str, assert_contrast, width, height, size):
    """Group 58, Derek's second look (builder B, Q2): the report window after Done's Yes,
    every kind of group and tile (each its own look), the needs-a-label tag, the foot, the
    Close hovered, and scrolled to its end where it scrolls; and the report line's 📝 Read
    the report button on the Activity Log's dark rows, hovered. Drawn from the route's
    shape (test_audit_report_window_58_js.FULL, pinned there), nothing sent."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_audit_report_window_58_js import FULL, LOG_ROW
    from test_text_size_guard import _read_only
    page.set_viewport_size({"width": width, "height": height})
    page.add_init_script("(() => { try { localStorage.setItem('fcc.textSize', %r); } catch (e) {} })();" % size)
    _read_only(page)
    conftest.quiet_heartbeat(page)      # after: the newest route answers first
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openAuditReport === 'function' && typeof state !== 'undefined'")
    page.evaluate("(r) => window.openAuditReport(r, { after: true })", FULL)
    report = page.locator("#fcc-audit-report")
    expect(report.locator("#fcc-audit-report-close")).to_be_focused()
    # Its notice line (builder B, resumed): a scan read during the park, dropped once the
    # audit was over, says so on the window, as the real queue does it.
    page.evaluate("() => window.auditScanOutlived({ text: 'ID:57', auditOf: 'boot-1' })")
    expect(report.locator("#fcc-audit-report-notice")).to_be_visible()
    # Bootstrap's colour transition, to its end (a fixed wait read it halfway on a busy run):
    # the focused Close takes its hover colours (Bootstrap 5.3's .btn:focus-visible).
    settled = "(sel) => document.querySelector(sel).getAnimations().length === 0"
    page.wait_for_function(settled, arg="#fcc-audit-report-close")
    assert_contrast(report)
    scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(report, min_ratio=100))
    for words in ("Audit Report: LR-MDB-1", "Found 2 of 6.", "Parked at Unknown (2)", "Filed in LR-MDB-1 (1)",
                  "Left where they are (2)", "Couldn't be moved (1)", "Loaded from LR-MDB-1 (1)",
                  # Review 3, R3S-5: the group and the tag say the audit marked them.
                  "Marked as needing a label (1)", "from LR-MDB-2 slot 3", "marked as needing a label", "moved to CR-CT-1", "loaded on XL-2",
                  "Its line in the Activity Log", "Close", "ID:57 did nothing"):   # R3S-6's words
        assert words in scored, (words, scored)
    report.locator("#fcc-audit-report-close").hover()
    page.wait_for_timeout(50)
    page.wait_for_function(settled, arg="#fcc-audit-report-close")
    assert_contrast(report)
    page.mouse.move(0, 0)
    page.wait_for_timeout(50)
    page.wait_for_function(settled, arg="#fcc-audit-report-close")
    report.locator(".fcc-audit-report-body").evaluate("(b) => { b.scrollTop = b.scrollHeight; }")
    assert_contrast(report)
    page.keyboard.press("Escape")
    expect(report).to_have_count(0)
    page.evaluate("(row) => window._renderLogsPayload({ logs: [row], status: { spoolman: true } }, true)", LOG_ROW)
    logs = page.locator("#live-logs")
    expect(logs.locator(".fcc-audit-report-open")).to_have_count(1)
    assert_contrast(logs)
    assert "Read the report" in " ".join(o.get("text", "") for o in conftest.contrast_offenders(logs, min_ratio=100))
    logs.locator(".fcc-audit-report-open").hover()
    page.wait_for_timeout(50)
    page.wait_for_function(settled, arg="#live-logs .fcc-audit-report-open")
    assert_contrast(logs)


@pytest.mark.usefixtures("require_server")
def test_the_label_lines_flag_it_again_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 69.6a: the 🏷️ Flag #57 again button on the WARNING line a label read writes when
    it cleared a "needs a new label" flag, on the Activity Log's dark rows, at rest and
    hovered. The line is the server's own words (test_label_scan_says_69_6a.py), drawn as
    the heartbeat draws it; nothing is sent."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_label_scan_says_69_6a_js import LINE
    from test_text_size_guard import _read_only
    _read_only(page)
    conftest.quiet_heartbeat(page)      # after: the newest route answers first
    page.goto(base_url)
    page.wait_for_function("() => typeof window._renderLogsPayload === 'function' && typeof state !== 'undefined'")
    row = {"time": "01:12:13", "type": "WARNING", "color": "ffaa00", "msg": LINE}
    page.evaluate("(row) => window._renderLogsPayload({ logs: [row], status: { spoolman: true } }, true)", row)
    logs = page.locator("#live-logs")
    expect(logs.locator(".fcc-reflag-btn")).to_have_count(1)
    assert_contrast(logs)
    scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(logs, min_ratio=100))
    assert "Flag #57 again" in scored and "Confirmed Spool #57" in scored, scored   # (each text cut short)
    settled = "(sel) => document.querySelector(sel).getAnimations().length === 0"
    logs.locator(".fcc-reflag-btn").hover()
    page.wait_for_timeout(50)
    page.wait_for_function(settled, arg="#live-logs .fcc-reflag-btn")
    assert_contrast(logs)


@pytest.mark.usefixtures("require_server")
def test_legacy_picker_during_an_audit_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 58, Derek's second look (builder B, Q3): the legacy shared-label picker over the
    audit panel, its spools under where each stands in the audit, its line naming the
    audit's place. The session is the route's shape, served to this browser alone; nothing
    is picked."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import SAMPLE_AUDIT, _read_only
    _read_only(page, extra_get={"/api/audit_session": SAMPLE_AUDIT})
    conftest.quiet_heartbeat(page)      # after: the newest route answers first
    page.goto(base_url)
    page.wait_for_function("() => typeof window.showLegacySpoolPicker === 'function' && typeof state !== 'undefined'")
    page.evaluate("() => { state.auditActive = true; window.updateAuditVisuals(); }")
    expect(page.locator("#fcc-audit-panel-tally")).to_contain_text("Auditing LR-MDB-1")
    page.evaluate("""() => { const spool = (id, at) => ({ id, remaining_weight: 800, location: at, archived: false,
            filament_id: 7, filament_name: 'Contrast Black', material: 'PLA', vendor_name: 'FCC Test', display: '#' + id });
        window.showLegacySpoolPicker({ legacy_id: '999120', candidates: [spool(99, 'LR-MDB-1'), spool(57, 'LR-MDB-1'),
            spool(134, 'LR-MDB-2'), spool(242, 'XL-4'), spool(999135, 'ZZ-CONTRAST-1')] }); }""")
    picker = page.locator("#fcc-legacy-picker-overlay")
    expect(picker.locator("#fcc-legacy-picker-audit")).to_be_visible()
    assert picker.locator("optgroup").count() == 5
    assert_contrast(picker)
    scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(picker, min_ratio=100))
    assert "The audit of" in scored and "LR-MDB-1" in scored, scored
    page.click("#fcc-legacy-picker-cancel")


@pytest.mark.usefixtures("require_server")
def test_lost_spools_are_readable(page: Page, base_url: str, assert_contrast):
    """Group 58: a lost spool's badge on the buffer card (over its filament's colours),
    on the search card, and the sentence in the spool window. Read-only: the spool is a
    sample of the routes' shape, and the buffer is this page's own."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import SAMPLE_LOST, SAMPLE_LOST_DETAILS, _read_only, draw_lost_cards
    _read_only(page, extra_get={"/api/spool_details": SAMPLE_LOST_DETAILS})
    conftest.own_the_buffer(page, [SAMPLE_LOST])    # after: the newest route answers first
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openLooseList === 'function' && state.heldSpools.length === 1")
    card = page.locator(f".buffer-item[data-spool-id='{SAMPLE_LOST['id']}']")
    badge = card.locator(".badge.bg-warning").first
    expect(badge).to_have_text("❓ Lost: LR-MDB-1 slot 2")
    assert_contrast(card)
    assert any("Lost: LR-MDB-1 slot 2" in o.get("text", "") for o in conftest.contrast_offenders(card, min_ratio=100))
    cards = draw_lost_cards(page)       # the search card and the Unknown list's
    assert_contrast(cards)
    scored = [o.get("text", "") for o in conftest.contrast_offenders(cards, min_ratio=100)]
    assert sum("Lost: LR-MDB-1 slot 2" in text for text in scored) == 2, scored
    cards.evaluate("(box) => box.remove()")
    page.evaluate("(sid) => { openSpoolDetails(sid); }", SAMPLE_LOST["id"])
    window_badge = page.locator("#detail-location-badge")
    expect(window_badge).to_have_text("❓ Marked lost by the audit of LR-MDB-1 slot 2 on 2026-11-01")
    # Group 68.10: scored once the window is shown (its words are filled in before it is).
    page.wait_for_function("() => document.getElementById('spoolModal').classList.contains('show')")
    row = window_badge.locator("..")    # the guard scores a root's descendants
    assert_contrast(row)
    assert any("Marked lost" in o.get("text", "") for o in conftest.contrast_offenders(row, min_ratio=100))


@pytest.mark.usefixtures("require_server")
def test_low_stock_title_bar_button_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 57.2 — the ⚠️ count in the title bar (Bootstrap's outline-warning
    on the dark bar): out of the box Low and Out in count pills (57.3: white on
    #444), and as one number (Settings -> Low stock count), hovered, and stale
    after a read that failed: "Out 11?" (and the 🏷️ Backlog count's "(53)?",
    Group 57 review round 2, whose "?" is drawn in the button's padding). Read-only: the heartbeat is
    dev's own; the failed read is stubbed, without a reload, so the count kept
    is the one painted before it. The guard scores a root's descendants, so the
    bar's buttons row is the root, and the counts are shown to be among what
    it scores."""
    import json as _json
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    _read_only(page)
    failing = {"on": False}

    def pulse(route):
        resp = route.fetch()
        body = resp.json()
        if failing["on"]:
            for key in ("low_stock", "label_backlog"):
                if key in body:
                    body[key] = {"read_ok": False, "read_error": "couldn't read Spoolman's spools (test)"}
        route.fulfill(response=resp, body=_json.dumps(body))
    page.route("**/api/dashboard_pulse*", pulse)
    page.goto(base_url)
    num = page.locator("#btn-low-stock-count [data-low-stock-count]")
    page.wait_for_function("() => { const n = document.querySelector('#btn-low-stock-count [data-low-stock-count]');"
                           " return !!n && /^\\d+$/.test(n.textContent.trim()); }", timeout=20000)
    row = page.locator("nav.navbar .fcc-titlebar-actions")
    assert_contrast(row)
    scored = lambda: [o.get("text", "").strip() for o in conftest.contrast_offenders(row, min_ratio=100)]
    pills = [page.locator(f"#btn-low-stock-count [data-{k}-count]").text_content().strip() for k in ("low", "out")]
    assert all(n in scored() for n in pills), (pills, scored())
    page.locator("#btn-low-stock-count").hover()
    assert_contrast(row)
    # One number (Settings -> Low stock count), shown live.
    page.evaluate("() => document.documentElement.setAttribute('data-fcc-low-count', 'one')")
    assert_contrast(row)
    assert num.text_content().strip() in scored(), scored()
    page.evaluate("() => document.documentElement.setAttribute('data-fcc-low-count', 'both')")

    page.wait_for_function(r"() => /\(\d+\)/.test(document.getElementById('btn-backlog-count').textContent)",
                           timeout=20000)
    failing["on"] = True
    page.wait_for_function("() => ['btn-low-stock-count', 'btn-backlog-count'].every((id) =>"
                           " document.getElementById(id).dataset.read === 'failed')", timeout=20000)
    page.mouse.move(5, 300)
    assert_contrast(row)
    marks = [o.get("text", "").strip() for o in conftest.contrast_offenders(row, min_ratio=100)]
    assert marks.count("?") >= 2, marks             # both "?" marks are scored


@pytest.mark.usefixtures("require_server", "bound_slot")
def test_printer_status_widget_collapsed_has_no_gray_on_gray_text(
    page: Page, base_url: str, assert_contrast
):
    """Collapsed strip recurringly hits the text-muted footgun — pinned
    here so it can't slip back in. Empty toolheads' "empty" label is a
    common offender (Bootstrap text-muted is too dark for our bg)."""
    page.goto(base_url)
    page.wait_for_selector("#buffer-zone", timeout=10000)
    page.wait_for_function(
        "() => document.querySelector('#printer-status-widget .fcc-ps-th')",
        timeout=8000,
    )
    page.locator("#printer-status-widget .fcc-ps-header-bar").click()
    expect(page.locator("#printer-status-widget .fcc-ps-header-chips")).to_be_visible(
        timeout=2000
    )
    assert_contrast(page.locator("#printer-status-widget"))


# ---------------------------------------------------------------------------
# Spool window — the slicer profile row (Group 48.2)
# ---------------------------------------------------------------------------

@pytest.mark.usefixtures("require_server")
def test_spool_window_slicer_profile_row_is_readable(page: Page, base_url: str, assert_contrast):
    """Stubbed spool, so dev data can't change what is drawn."""
    import json as _json
    payload = {"id": 999001, "archived": False, "location": "Room LR", "comment": "", "used_weight": 100.0,
               "remaining_weight": 900.0, "extra": {},
               "filament": {"id": 555001, "name": "Test Color", "material": "PLA", "color_hex": "ff8800",
                            "weight": 1000, "vendor": {"name": "TestVendor"},
                            "extra": {"slicer_profile": '"Prusament PLA"'}}}
    page.route("**/api/spool_details*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=_json.dumps(payload)))
    page.goto(base_url)
    page.wait_for_function("typeof openSpoolDetails === 'function' && modals && modals.spoolModal", timeout=10000)
    page.evaluate("openSpoolDetails(999001)")
    row = page.locator("#spool-detail-slicer-profile-row")
    expect(row).to_contain_text("Prusament PLA", timeout=5000)
    # Group 68.10: scored once the window is shown (its words are filled in before it is).
    page.wait_for_function("() => document.getElementById('spoolModal').classList.contains('show')")
    assert_contrast(row)


# ---------------------------------------------------------------------------
# Group 52.1b: "Spoolman didn't answer" notices (Location Manager + backlog)
# ---------------------------------------------------------------------------

def _notice_offenders(notice, element_id):
    """Group 45.12: a read notice is a text-only div, and the guard scores a
    root's DESCENDANTS only, so passed as its own root it was never judged
    (Group 52's two checks below passed it, and any paint passed). It is
    judged through its parent, wherever its script puts it, after a proof that
    it is scored there (_reads1_scored), and only its own offenders count: its
    parent also holds text that isn't this test's (the manager's nav deck,
    hidden views, whose children the guard still walks). A notice painted
    #555 on #444 is reported at 1.31:1 (the hermetic twin:
    test_contrast_guard_compositing's text-only-element test)."""
    import conftest   # local: keeps this file's header out of other branches' merges
    parent = notice.locator("..")
    assert _reads1_scored(parent, element_id), f"#{element_id} isn't scored through its parent"
    return [o for o in conftest.contrast_offenders(parent) if o["id"] == element_id]


@pytest.mark.usefixtures("require_server")
def test_manage_read_notice_has_no_gray_on_gray_text(page: Page, open_manage_modal):
    """Shown only when a contents read fails: the strict reads of TEST_BOX
    answer 502 here, as the server does when Spoolman times out. Read-only,
    with the page's own empty buffer (nothing in the nav deck, and nothing
    saved back to dev's). Judged through its parent (_notice_offenders)."""
    import conftest   # local: keeps this file's header out of other branches' merges

    def _down(route):
        if "strict=1" in route.request.url:
            route.fulfill(status=502, content_type="application/json",
                          body='{"error": "Couldn\'t read PM-DB-1 from Spoolman (Read timed out.)."}')
        else:
            route.continue_()

    conftest.own_the_buffer(page, [])
    page.route(lambda url: f"/api/get_contents?id={TEST_BOX}&" in url, _down)
    # The heartbeat's manage section would read dev's real contents and clear
    # the notice before the check (conftest.quiet_heartbeat's move).
    page.route("**/api/dashboard_pulse*", lambda route: route.abort())
    open_manage_modal(TEST_BOX)
    notice = page.locator("#manage-read-notice")
    expect(notice).to_be_visible(timeout=8000)
    offenders = _notice_offenders(notice, "manage-read-notice")
    assert offenders == [], offenders


@pytest.mark.usefixtures("require_server")
def test_the_feeds_read_notice_is_readable(page: Page, open_manage_modal, assert_contrast):
    """A dryer box whose feeds FCC couldn't read says why, with ↻ Try again, where its slots would
    be. Read-only: the read is answered in the page. The slot order's two buttons beside it are
    off then, and drawn dimmed as any control that is off (Bootstrap's 0.65)."""
    import conftest

    page.route(f"**/api/dryer_box/{TEST_BOX}/bindings", lambda route: route.fulfill(
        status=502, content_type="application/json",
        body='{"error": "locations_unread", "msg": "Couldn\'t read the locations file, so FCC can\'t show PM-DB-1\'s feeds. Try again in a moment."}'))
    open_manage_modal(TEST_BOX)
    page.locator("#feeds-toggle-btn").click()
    notice = page.locator("#feeds-rows .fcc-feeds-unread")
    expect(notice.get_by_role("button", name="Try again")).to_be_visible(timeout=8000)
    rows = page.locator("#feeds-rows")
    seen = " ".join(o["text"] for o in conftest.contrast_offenders(rows, min_ratio=100))
    assert "Couldn't read the locations file" in seen and "Try again" in seen, f"the notice isn't scored: {seen}"
    assert_contrast(rows)
    expect(page.locator("#feeds-body input[type=radio]:enabled")).to_have_count(0)


@pytest.mark.usefixtures("require_server")
def test_backlog_read_notice_has_no_gray_on_gray_text(page: Page, base_url: str):
    """Shown when a backlog refresh fails while the window lists rows: the
    first answer lists one (fake) row, every later one fails. Read-only, with
    the page's own empty buffer. Judged through its parent (_notice_offenders)."""
    import json   # local: keeps this file's header out of other branches' merges
    import conftest
    answers = {"n": 0}
    row = {"id": 999531, "type": "spool", "registered": "2026-10-19T00:00:00",
           "filament": {"material": "PLA", "name": "Contrast Red", "color_hex": "c0392b",
                        "vendor": {"name": "FCC Test"}}}

    def _pending(route):
        answers["n"] += 1
        body = ({"success": True, "items": [row]} if answers["n"] == 1
                else {"success": False, "msg": "Spoolman didn't answer the spool list (HTTP 503)"})
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    conftest.own_the_buffer(page, [])
    page.route("**/api/print_queue/pending*", _pending)
    page.goto(base_url)
    page.wait_for_selector("#btn-backlog-count", timeout=10000)
    page.evaluate("window.openBacklogModal()")
    expect(page.locator(".backlog-row").first).to_be_visible(timeout=8000)
    page.evaluate("window.fetchBacklog()")
    notice = page.locator("#backlog-read-notice")
    expect(notice).to_be_visible(timeout=8000)
    offenders = _notice_offenders(notice, "backlog-read-notice")
    assert offenders == [], offenders


@pytest.mark.usefixtures("require_server")
def test_the_filament_windows_spool_read_notice_and_count_are_readable(page: Page, base_url: str):
    """Group 67.2: a spool list FCC couldn't read keeps the window's rows, says why
    above them (Group 52's read-notice look) and marks the count with a "?" and a
    dashed edge. Read-only: a made-up filament whose spool list answers 502, with
    the page's own empty buffer. The notice is judged through its parent
    (_notice_offenders), and so is the count."""
    import json   # local: keeps this file's header out of other branches' merges
    import conftest
    fil = {"id": 999612, "name": "Contrast Black", "material": "PLA", "color_hex": "222222",
           "vendor": {"id": 1, "name": "FCC Test"}, "extra": {}}
    conftest.own_the_buffer(page, [])
    conftest.quiet_heartbeat(page)
    page.route("**/api/filament_details*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(fil)))
    page.route("**/api/spools_by_filament*", lambda route: route.fulfill(
        status=502, content_type="application/json", body=json.dumps({
            "read_ok": False, "why": "Spoolman didn't answer in time.",
            "error": "Couldn't read filament #999612's spools: Spoolman didn't answer in time."})))
    page.goto(base_url)
    page.wait_for_function("typeof openFilamentDetails === 'function' && modals && modals.filamentModal",
                           timeout=10000)
    page.evaluate("openFilamentDetails(999612)")
    notice = page.locator("#fil-spools-read-notice")
    expect(notice).to_be_visible(timeout=8000)
    assert _notice_offenders(notice, "fil-spools-read-notice") == []
    count = page.locator("#fil-spool-count")
    expect(count).to_have_attribute("data-read", "failed")
    parent = count.locator("..")
    assert _reads1_scored(parent, "fil-spool-count"), "#fil-spool-count isn't scored through its parent"
    assert [o for o in conftest.contrast_offenders(parent) if o["id"] == "fil-spool-count"] == []


# ---------------------------------------------------------------------------
# Group 52 review, reads-1: "Spoolman didn't answer" in the Printer Status
# widget and the Locations table (hermetic twin: test_pulse_spool_read_reads1_page.py)
# ---------------------------------------------------------------------------

_READS1_DOWN = {"ok": False, "error": "Spoolman didn't answer (Read timed out. (read timeout=5))"}


def _reads1_scored(root, element_id):
    """The guard walks a root's DESCENDANTS, never the root itself, so a
    text-only notice passed as its own root is never scored. Check it through
    its parent, and prove it is scored: at an impossible ratio it is reported."""
    import conftest   # local: keeps this file's header out of other branches' merges
    return any(o["id"] == element_id for o in conftest.contrast_offenders(root, min_ratio=100))


@pytest.mark.usefixtures("require_server")
def test_printer_status_read_notice_has_no_gray_on_gray_text(page: Page, base_url: str, assert_contrast):
    """Shown when the heartbeat's spool read fails: every heartbeat here answers
    a failed read for one made-up printer, whose head is then "? not read".
    Routed answers only: no dev data is read or written. Expanded and collapsed
    (the notice sits outside the body the collapsed view hides)."""
    import json
    pulse = {"printer_status": {"ZZ Read Printer": {"state": None, "toolheads": [
                 {"id": "ZR-1", "position": 0, "item": None, "unbound": False, "loaded_count": 0}]}},
             "spool_read": _READS1_DOWN}
    page.route("**/api/dashboard_pulse*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(pulse)))
    page.goto(base_url)
    notice = page.locator("#printer-status-read-notice")
    expect(notice).to_be_visible(timeout=10000)
    expect(page.locator("#printer-status-widget .fcc-ps-th-unread").first).to_be_visible(timeout=5000)
    widget = page.locator("#printer-status-widget")
    assert _reads1_scored(widget, "printer-status-read-notice")
    assert_contrast(widget)
    page.locator("#printer-status-widget .fcc-ps-header-bar").click()
    expect(page.locator("#printer-status-widget .fcc-ps-header-chips")).to_be_visible(timeout=2000)
    expect(notice).to_be_visible()
    assert_contrast(widget)


@pytest.mark.usefixtures("require_server")
def test_location_table_read_notice_has_no_gray_on_gray_text(page: Page, base_url: str, assert_contrast):
    """Shown when the table's spool read fails: /api/locations answers its
    'failed' header and every heartbeat a failed read, with made-up rows FCC
    has no earlier count for (each then shows "?"). Routed answers only: no dev
    data is read or written. Only the notice and the "?" cells are judged
    here; the rest of the table is the same as ever."""
    import json
    import conftest
    rows = [{"LocationID": "Unassigned", "Name": "Workbench / Unsorted", "Type": "Virtual",
             "Occupancy": "0 items", "Max Spools": 0, "parent_id": None, "Synthesized": True},
            {"LocationID": "ZZ-RD-1", "Name": "Read Test Box", "Type": "Dryer Box", "Max Spools": "4",
             "Occupancy": "0/4", "OccupancyRaw": 0, "parent_id": None},
            {"LocationID": "UNKNOWN", "Name": "Unknown (Physically Lost)", "Type": "Unknown",
             "Occupancy": "0 items", "Max Spools": 0, "parent_id": None, "Synthesized": True}]

    def _locations(route):
        if route.request.method != "GET":
            route.continue_()
            return
        route.fulfill(status=200, content_type="application/json",
                      headers={"X-FCC-Spool-Read": "failed"}, body=json.dumps(rows))

    page.route("**/api/locations", _locations)
    page.route("**/api/dashboard_pulse*", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"locations": rows, "spool_read": _READS1_DOWN})))
    page.goto(base_url)
    page.wait_for_selector(".deck-btn, #command-buffer", timeout=10000)
    page.evaluate("window.openLocationsModal && window.openLocationsModal()")
    conftest.wait_modal_settled(page, "locMgrModal")
    notice = page.locator("#loc-read-notice")
    expect(notice).to_be_visible(timeout=10000)
    expect(page.locator("#location-table .loc-count-unread").first).to_be_visible(timeout=5000)
    body = page.locator("#locMgrModal .modal-body")
    assert _reads1_scored(body, "loc-read-notice")
    offenders = [o for o in conftest.contrast_offenders(body)
                 if o["id"] == "loc-read-notice" or "loc-count-unread" in str(o.get("className") or "")]
    assert offenders == [], offenders
    for cell in page.locator("#location-table td.col-status").all():
        assert_contrast(cell)


@pytest.mark.usefixtures("require_server")
@pytest.mark.parametrize("size", ["Standard", "Extra Large"])
def test_qr_questions_are_readable(page: Page, base_url: str, assert_contrast, size):
    """Each "📷 Scan to …" QR wears its button's colour (Derek, 2026-10-21):
    amber, cyan, grey, light, dark and purple captions on the dark dialogs,
    and the captions are now label size. The move question in its four shapes
    and "Record it as coming from…" are opened with no-op answers and closed
    with Escape: nothing is moved or recorded.

    Since 2026-10-22 each QR sits under its own button, the buttons spread to
    match (test_qr_under_buttons_e2e.py): the buttons and their QRs share one
    grid, the record-source's slots without a QR sit on a line above it. Both
    are judged here, at Standard and Extra Large.

    Since 2026-10-23 "No box" is purple (btn-purple: white on #6f42c1, 6.5:1;
    hovered #5e38a4) and so is its QR caption (#a98eda): Derek found the grey
    too close to Cancel's. RED on 15ce8f4 (product files at 15ce8f4 under
    this test): No box was white on grey rgb(108, 117, 125)."""
    import conftest
    page.add_init_script("(() => { try { localStorage.setItem('fcc.textSize', %r); } catch (e) {} })();" % size)
    page.goto(base_url)
    page.wait_for_function("() => typeof window.confirmActivePrint === 'function'"
                           " && typeof _askRecordSource === 'function'")
    questions = (
        "{ title: 'Load #57 onto XL-1?', msg: 'A test question.', printing: false,"
        "  onConfirm() {}, onCancel() {}, onStore() {}, ids: { overlay: 'fcc-cg-question' } }",
        "{ title: 'Load #57 onto XL-1?', msg: 'A test question.', printing: true,"
        "  onConfirm() {}, onCancel() {}, onStore() {}, ids: { overlay: 'fcc-cg-question' } }",
        "{ title: 'Store #57 in LR-MDB-1 slot 1?', msg: 'A test question.', noLoad: true, printing: false,"
        "  onConfirm() {}, onCancel() {}, onStore() {}, ids: { overlay: 'fcc-cg-question' } }",
        "{ activePrint: { printer_name: 'XL', state: 'PRINTING', toolhead: 'XL-1' }, msg: 'A test question.',"
        "  onConfirm() {}, onCancel() {}, ids: { overlay: 'fcc-cg-question' } }",
    )
    for opts in questions:
        page.evaluate("() => window.confirmActivePrint(" + opts + ")")
        overlay = page.locator("#fcc-cg-question")
        expect(overlay.locator(".fcc-confirm-qr-row")).to_be_visible()
        assert_contrast(overlay)
        # The captions are judged (the walker skips only the root).
        scored = [o["text"] for o in conftest.contrast_offenders(overlay, min_ratio=100)]
        assert sum("SCAN" in t.upper() for t in scored) >= 2, scored
        page.keyboard.press("Escape")
        expect(overlay).to_have_count(0)
    page.evaluate("""() => { window.__cgRs = _askRecordSource({ head: 'XL-1', spool_location: '', feeds: [
        { box: 'LR-MDB-1', slot: '1', free: true }, { box: 'LR-MDB-1', slot: '2', free: false, claimed_by: 99 }] }, 57, null); }""")
    # The buttons with QRs and the QRs themselves (one grid): the free slot,
    # No box, Cancel. Not the line above them, which holds the disabled slot
    # button ("holds #99", Bootstrap's btn-outline-secondary): 3.56:1, and was
    # before these changes (a disabled control; reported separately, colours
    # untouched here).
    row = page.locator("#fcc-record-source .fcc-rs-btns")
    expect(row.locator(".fcc-confirm-qr-row")).to_be_visible()
    assert_contrast(row)
    scored = [o["text"] for o in conftest.contrast_offenders(row, min_ratio=100)]
    assert sum("SCAN" in t.upper() for t in scored) == 3, scored
    # The slot's box id and "slot 1" are each kept whole in a span
    # (2026-10-22 review), so each is judged as its own text.
    assert any(t.startswith("No box") for t in scored) and "LR-MDB-1" in scored and "slot 1" in scored, scored
    # No box has its own purple (Derek, 2026-10-23: grey, it and its QR were
    # too close to Cancel's): white on Bootstrap's purple, hovered too, and its
    # QR caption the lighter purple, each judged above.
    def no_box_and_its_caption():
        by_text = {o["text"]: o for o in conftest.contrast_offenders(row, min_ratio=100)}
        caption = next((o for t, o in by_text.items() if "SCAN: NO BOX" in t.upper()), None)
        return by_text.get("No box"), caption, by_text
    no_box_settled = """() => { const b = document.querySelector('#fcc-record-source .fcc-rs-none');
        return !!b && b.getAnimations().length === 0; }"""   # Bootstrap's 0.15 s colour transition
    page.wait_for_function(no_box_settled, timeout=5000)
    nobox, caption, seen = no_box_and_its_caption()
    assert nobox and (nobox["fg"], nobox["bg"]) == ("rgb(255, 255, 255)", "rgb(111, 66, 193)"), seen
    assert caption and caption["fg"] == "rgb(169, 142, 218)", seen
    page.hover("#fcc-record-source .fcc-rs-none")
    page.wait_for_timeout(50)
    page.wait_for_function(no_box_settled, timeout=5000)
    assert_contrast(row)
    nobox, _caption, seen = no_box_and_its_caption()
    assert nobox and (nobox["fg"], nobox["bg"]) == ("rgb(255, 255, 255)", "rgb(94, 56, 164)"), seen
    page.keyboard.press("Escape")
    expect(page.locator("#fcc-record-source")).to_have_count(0)
    # Two free slots: they sit on the line above (cyan, enabled), No box and
    # Cancel share the grid with their two QRs.
    page.evaluate("""() => { window.__cgRs = _askRecordSource({ head: 'XL-1', spool_location: '', feeds: [
        { box: 'LR-MDB-1', slot: '1', free: true }, { box: 'PM-DB-XL-L', slot: '1', free: true }] }, 57, null); }""")
    panel = page.locator("#fcc-record-source .fcc-rs-panel")
    expect(panel.locator(".fcc-confirm-qr-row")).to_be_visible()
    assert_contrast(panel)
    scored = [o["text"] for o in conftest.contrast_offenders(panel, min_ratio=100)]
    assert "PM-DB-XL-L" in scored and "slot 1" in scored, scored
    # No box (it has the focus here) and its QR, the first, are purple too:
    # with the focus Bootstrap draws it in its hover purple.
    page.wait_for_function(no_box_settled, timeout=5000)
    by_text = {o["text"]: o for o in conftest.contrast_offenders(panel, min_ratio=100)}
    nobox = by_text.get("No box")
    assert nobox and nobox["bg"] in ("rgb(111, 66, 193)", "rgb(94, 56, 164)"), by_text
    assert any("SCAN: NO BOX" in t.upper() and o["fg"] == "rgb(169, 142, 218)" for t, o in by_text.items()), by_text
    page.keyboard.press("Escape")


# Two printers as the INDX and the XL are (8 heads and 5), with spools and
# their material lines, for the even rows under each name (Derek, 2026-10-22
# and 2026-10-23).
EVEN_ROWS_FLEET = {
    "ZZ Contrast INDX": {"state": {"state": "IDLE", "is_active": False}, "heads": [
        (f"ZC-{i}", i in (1, 4), {"id": 9500 + i, "color": "E0A030" if i == 1 else "1B1B1B",
                                  "color_direction": "longitudinal", "remaining_weight": 64 if i == 4 else 811,
                                  "initial_weight": 1000, "display": f"#{9500 + i} Contrast Spool",
                                  "details": {"material": "Polycarbonate" if i == 1 else "PETG"}}
         if i in (1, 4) else None) for i in range(1, 9)]},
    "ZZ Contrast XL": {"state": {"state": "PRINTING", "is_active": True}, "heads": [
        (f"ZD-{i}", True, {"id": 9510 + i, "color": "F0F0F0", "color_direction": "longitudinal",
                           "remaining_weight": 432, "initial_weight": 1000, "display": f"#{9510 + i} Contrast White",
                           "details": {"material": "PLA"}} if i == 2 else None) for i in range(1, 6)]},
}


@pytest.mark.usefixtures("require_server")
def test_printer_status_even_rows_are_readable(page: Page, base_url: str, assert_contrast):
    """Printer Status with each printer's name, the info line under it
    (2026-10-24: the state badge, then the 🛑 review count) and its tiles
    under that in even rows (Derek, 2026-10-22 / 2026-10-23: the 8 heads
    4 + 4 at this size), at Extra Large, the material lines 1.2 high: every
    tile, name, badge and 🛑 review count readable, the red ATTENTION badge
    too. A made-up fleet and made-up reviews in this page only
    (conftest.stub_printer_fleet); nothing is written."""
    import json as _json
    import conftest
    fleet = dict(EVEN_ROWS_FLEET)
    fleet["ZZ Contrast Attention"] = {"state": {"state": "ATTENTION", "is_active": False}, "heads": [
        (f"ZT-{i}", True, None) for i in range(1, 3)]}
    conftest.stub_printer_fleet(page, fleet)
    pending = [{"printer_name": "ZZ Contrast INDX", "job_id": f"c{i}", "kind": "cancel"} for i in range(3)] + \
              [{"printer_name": "ZZ Contrast Attention", "job_id": "t0", "kind": "cancel"}]
    page.route("**/api/cancel_deduct/pending*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=_json.dumps({"pending": pending})))
    page.add_init_script("(() => { try { localStorage.setItem('fcc.textSize', 'Extra Large'); } catch (e) {} })();")
    page.goto(base_url)
    page.wait_for_function("() => document.querySelectorAll('#printer-status-widget .fcc-ps-row').length === 3"
                           " && document.querySelector('#printer-status-widget .fcc-ps-toolheads[data-rows=\"4+4\"]')"
                           " && document.querySelectorAll('#printer-status-widget .fcc-ps-info .fcc-ps-count .fcc-cr-chip').length === 2",
                           timeout=45_000)
    widget = page.locator("#printer-status-widget")
    assert_contrast(widget)
    scored = [o["text"] for o in conftest.contrast_offenders(widget, min_ratio=100)]
    assert any(t == "Polycarbonate" for t in scored) and any(t.startswith("ZC-8") for t in scored), scored
    assert "ZZ Contrast INDX" in scored and "🛑 3" in scored and "🛑 1" in scored, scored
    assert {"IDLE", "PRINTING", "ATTENTION"} <= set(scored), scored


@pytest.mark.usefixtures("require_server")
def test_printer_status_on_a_phone_and_its_wrapped_strip_are_readable(page: Page, base_url: str, assert_contrast):
    """The 2026-10-23 review's layouts: on a 390 px phone the tiles start at
    the row's edge, a printer between two others shows both arrows beside
    its name, and the collapsed strip wraps a printer's chips onto a
    second line. Every tile, name, arrow, badge, chip and 🛑 count readable
    there. A made-up fleet and reviews in this page only; nothing written."""
    import json as _json
    import conftest
    fleet = dict(EVEN_ROWS_FLEET)
    fleet["ZZ Contrast Middle"] = {"state": {"state": "PAUSED", "is_active": False}, "heads": [
        (f"ZM-{i}", True, None) for i in range(1, 4)]}
    conftest.stub_printer_fleet(page, fleet)
    pending = [{"printer_name": "ZZ Contrast Middle", "job_id": f"m{i}", "kind": "cancel"} for i in range(2)]
    page.route("**/api/cancel_deduct/pending*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=_json.dumps({"pending": pending})))
    page.add_init_script("(() => { try { localStorage.setItem('fcc.printerStatus.order', JSON.stringify("
                         "['ZZ Contrast INDX', 'ZZ Contrast Middle', 'ZZ Contrast XL'])); } catch (e) {} })();")
    page.set_viewport_size({"width": 390, "height": 900})
    page.goto(base_url)
    page.wait_for_function("() => document.querySelectorAll('#printer-status-widget .fcc-ps-row.fcc-ps-edge').length === 3"
                           " && document.querySelector('#printer-status-widget .fcc-ps-info .fcc-cr-chip')",
                           timeout=45_000)
    widget = page.locator("#printer-status-widget")
    assert_contrast(widget)
    scored = [o["text"] for o in conftest.contrast_offenders(widget, min_ratio=100)]
    assert "▲" in scored and "▼" in scored and "🛑 2" in scored and "PAUSED" in scored, scored
    page.locator("#printer-status-widget .fcc-ps-header-bar").click()
    expect(page.locator("#printer-status-widget .fcc-ps-header-chips")).to_be_visible(timeout=2000)
    page.set_viewport_size({"width": 700, "height": 900})
    # The INDX's heads don't fit in 700 px: they scroll sideways in their own
    # box (Group 50.1, Derek's fallback; they wrapped onto a second line before).
    scrolls = page.evaluate("""() => { const box = document.querySelector('#printer-status-widget .fcc-ps-printer-group .fcc-ps-strip-heads');
        return !!box && box.scrollWidth > box.clientWidth + 1; }""")
    assert scrolls, "the INDX's heads should scroll sideways at 700 px"
    assert_contrast(widget)
    scored = [o["text"] for o in conftest.contrast_offenders(widget, min_ratio=100)]
    assert any(t.startswith("ZC-8") for t in scored) and "🛑 2" in scored, scored


@pytest.mark.usefixtures("require_server")
def test_settings_this_browser_section_is_readable(page: Page, base_url: str, assert_contrast):
    """Settings -> 🖥️ This Browser, with the per-browser Text size control
    (readability, 2026-10-21): its label, the help lines under each setting
    (now the section help's 0.55 grey: at 0.45 they were 4.4:1 on the black
    card) and the selects. Read-only: Settings is opened and closed, nothing
    is saved."""
    import conftest
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openConfigModal === 'function'")
    page.evaluate("() => window.openConfigModal()")
    select = page.locator('.cfgset-input[data-key="fcc.textSize"]')
    expect(select).to_be_visible(timeout=15000)
    section = page.locator("#config-generated-settings > div.mb-3", has=select)
    assert "This Browser" in section.inner_text()
    assert_contrast(section)
    # The help lines and the labels are judged (the walker skips only the root).
    scored = [o["text"] for o in conftest.contrast_offenders(section, min_ratio=100)]
    assert any(t.startswith("Text size") for t in scored), scored
    assert any(t.startswith("How big FCC's text is") for t in scored), scored
    # The select itself: light text on its dark field.
    colours = select.evaluate("(el) => { const s = getComputedStyle(el); return [s.color, s.backgroundColor]; }")
    assert colours == ["rgb(255, 255, 255)", "rgb(33, 37, 41)"], colours


@pytest.mark.usefixtures("require_server")
def test_load_report_with_its_lens_on_a_dark_backing_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 58, Derek's second look (2026-11-03, sample 4(ii)): the 🔎 on the cyan Load
    report (Settings -> Filament Attributes) sits on a small dark round backing, as the 🏷️
    on Needs a label does. Its words are judged, at rest and hovered. Read-only: Settings is
    opened and closed, nothing is loaded. PIN UPDATED DELIBERATELY (review 3, Derek
    2026-11-04): the magnifier on the backing is drawn, an SVG with no text node for this
    guard to judge, so the backing holds no text; each colour the drawing paints stands out
    from the backing by 3:1 at least (WCAG's rule for a graphic), pinned by
    test_icon_on_dark_circle_js.py::test_each_drawn_colour_stands_out_from_the_backing."""
    import conftest
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openConfigModal === 'function'")
    page.evaluate("() => window.openConfigModal()")
    button = page.locator("#btn-config-attrs-scan")
    expect(button).to_be_visible(timeout=15000)
    header = page.locator("#config-sections .card-header", has=button)
    assert_contrast(header)
    scored = [o["text"] for o in conftest.contrast_offenders(header, min_ratio=100)]
    assert any("Load report" in t for t in scored), scored
    assert button.locator(".fcc-ico-on-light > svg.fcc-ico-svg").count() == 1
    assert button.locator(".fcc-ico-on-light").evaluate("(e) => e.textContent") == ""
    button.hover()
    page.wait_for_timeout(200)          # Bootstrap's colour transition
    assert_contrast(header)


@pytest.mark.usefixtures("require_server")
def test_unmeasured_review_cards_are_readable(page: Page, base_url: str, assert_contrast):
    """Group 56.3: the 🛑 Review's "couldn't measure" cards, one per reason (a
    completion whose footer couldn't be read, one that lists no filament, one
    whose file FCC couldn't download, and the older "replaced" card): the header,
    the filename, the banner with its bold reason, and Discard all readable. Made-up
    reviews in this page only; nothing is written."""
    import json as _json
    import conftest
    pending = []
    for i, reason in enumerate(["no_footer", "empty_footer", "no_download", None,
                                "unreadable_moves", "unsampled", "compute_failed"]):
        rec = {"printer_name": "ZZ Contrast XL", "job_id": f"u{i}", "filename": "/usb/RACCOON~1.BGC",
               "progress": 1.0, "total_grams": 0.0, "spools": [], "ambiguous": False,
               "kind": "progress_unknown", "usage_map": None}
        if reason:
            rec["unmeasured_reason"] = reason
        pending.append(rec)
    page.route("**/api/cancel_deduct/pending*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=_json.dumps({"pending": pending})))
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openCancelReview === 'function'")
    page.evaluate("() => window.openCancelReview()")
    page.wait_for_selector('#fcc-cancel-review-overlay .fcc-cr-card[data-job="u3"]', timeout=15000)
    overlay = page.locator("#fcc-cancel-review-overlay")
    assert_contrast(overlay)
    scored = " | ".join(o["text"] for o in conftest.contrast_offenders(overlay, min_ratio=100))
    for words in ("filament footer couldn't be read", "filament footer lists no filament",
                  "download or read the print's file", "replaced", "read the moves",
                  "ended before FCC read its progress", "deduct kept failing",
                  "/usb/RACCOON~1.BGC", "Discard"):
        assert words in scored, (words, scored)
    page.keyboard.press("Escape")


def test_lost_contact_review_lines_are_readable(page: Page, base_url: str):
    """Group 65.1 (1): a review whose end FCC saw only after it lost sight of the print
    says so in a 📡 line under its file name (a ❓ card, a 🛑 card, and a "couldn't
    measure" card restart recovery opened). Each line readable on its card. Made-up
    reviews in this page only; nothing is written."""
    import json as _json
    import time as _time
    import conftest
    now = _time.time()
    lost = {"progress": 0.3, "seen_at": now - 9600, "lost_at": now - 9480, "back_at": now, "back_state": "IDLE",
            "why": "lost"}
    row = {"sid": 9001, "toolhead": "ZZ-1", "position": 0, "grams": 12.4, "current_used": 100.0,
           "initial_weight": 1000.0, "remaining_before": 900.0, "remaining_after": 887.6,
           "display": "#9001 Contrast PLA", "color": "c0392b", "ambiguous": False}
    base = {"printer_name": "ZZ Contrast XL", "filename": "/usb/LOST~1.BGC", "progress": 0.3,
            "total_grams": 12.4, "kind": "partial"}
    pending = [dict(base, job_id="l1", ambiguous=True, spools=[row], lost_contact=lost),
               dict(base, job_id="l2", ambiguous=False, spools=[dict(row, sid=9002)],
                    lost_contact=dict(lost, back_state="STOPPED")),
               dict(base, job_id="l3", ambiguous=True, spools=[], total_grams=0.0, kind="progress_unknown",
                    unmeasured_reason="unsampled", usage_map=None, lost_contact=dict(lost, why="restart"))]
    page.route("**/api/cancel_deduct/pending*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=_json.dumps({"pending": pending})))
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openCancelReview === 'function'")
    page.evaluate("() => window.openCancelReview()")
    page.wait_for_selector('#fcc-cancel-review-overlay .fcc-cr-card[data-job="l3"] .fcc-cr-lost', timeout=15000)
    overlay = page.locator("#fcc-cancel-review-overlay")
    offenders = [o for o in conftest.contrast_offenders(overlay)
                 if "lost contact" in (o.get("text") or "") or "last saw this print" in (o.get("text") or "")]
    assert offenders == [], offenders
    # Proved scored (the guard keeps each text's start, so the lines are found by theirs).
    scored = [o["text"] for o in conftest.contrast_offenders(overlay, min_ratio=100)]
    assert sum("FCC lost contact with ZZ Contrast XL" in (t or "") for t in scored) == 2, scored
    assert any("FCC last saw this print" in (t or "") for t in scored), scored
    page.keyboard.press("Escape")


def test_review_basis_controls_are_readable(page: Page, base_url: str):
    """Group 65.1 (1b): a card whose download kept its figures offers Charge the whole
    print and "How far it got: [ ] %" with Work it out, and says the basis it was worked
    out at. Each readable on its card. A made-up review in this page only; nothing is
    written."""
    import json as _json
    import conftest
    figures = {"footer": {"0": 40.0}, "by_pct": {"0": [round(0.4 * i, 4) for i in range(101)]}}
    row = {"sid": 9001, "toolhead": "ZZ-1", "position": 0, "grams": 24.8, "current_used": 100.0,
           "initial_weight": 1000.0, "remaining_before": 900.0, "remaining_after": 875.2,
           "display": "#9001 Contrast PLA", "color": "c0392b", "ambiguous": False}
    pending = [{"printer_name": "ZZ Contrast XL", "job_id": "b1", "filename": "/usb/BASIS~1.BGC", "progress": 0.62,
                "seen_progress": 0.3, "basis": 62, "rev": 1, "total_grams": 24.8, "kind": "partial",
                "ambiguous": True, "spools": [row], "figures": figures}]
    page.route("**/api/cancel_deduct/pending*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=_json.dumps({"pending": pending})))
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openCancelReview === 'function'")
    page.evaluate("() => window.openCancelReview()")
    page.wait_for_selector('#fcc-cancel-review-overlay .fcc-cr-card[data-job="b1"] .fcc-cr-basis', timeout=15000)
    basis = page.locator('#fcc-cancel-review-overlay .fcc-cr-card[data-job="b1"]')
    words = ("Charge the whole print", "How far it got", "Work it out", "Worked out at 62%")
    assert [o for o in conftest.contrast_offenders(basis) if any(w in (o.get("text") or "") for w in words)] == []
    scored = [o.get("text") or "" for o in conftest.contrast_offenders(basis, min_ratio=100)]
    for w in words:
        assert any(w in t for t in scored), (w, scored)
    page.keyboard.press("Escape")


@pytest.mark.usefixtures("require_server")
def test_scan_holding_pickers_notice_lines_are_readable(page: Page, base_url: str, assert_contrast):
    """Group 61 review: the notice line of each picker that holds scans (the
    legacy-ID duplicate picker's and the parent tree picker's), with the note a
    refused scan is given. Opened from the page's own functions with made-up
    spools and places; nothing is read or written."""
    import conftest
    page.goto(base_url)
    page.wait_for_function("() => typeof window.showLegacySpoolPicker === 'function'"
                           " && typeof _renderParentTreePicker === 'function'")
    note = "#999 isn't one of the spools listed: pick one of them, queue a new label, add a new spool, or Cancel"
    page.evaluate("""(note) => {
        const spool = (id) => ({ id, remaining_weight: 800, location: 'ZZ-CONTRAST-1', archived: false, filament_id: 7,
            filament_name: 'Contrast Black', material: 'PLA', vendor_name: 'FCC Test', display: '#' + id });
        window.showLegacySpoolPicker({ legacy_id: '999120', candidates: [spool(999134), spool(999135)] });
        document.getElementById('fcc-legacy-picker-flash').textContent = note;
    }""", note)
    picker = page.locator("#fcc-legacy-picker-overlay")
    expect(picker).to_be_visible(timeout=5000)
    assert_contrast(picker)
    assert any(o.get("id") == "fcc-legacy-picker-flash"
               for o in conftest.contrast_offenders(picker, min_ratio=100)), "the picker's notice line was never scored"
    page.click("#fcc-legacy-picker-cancel")
    page.evaluate("""() => {
        const rows = [{ LocationID: 'ZZ-CONTRAST-ROOM', Name: 'Contrast Room', Type: 'Room' },
                      { LocationID: 'ZZ-CONTRAST-BOX', Name: 'Contrast Box', Type: 'Dryer Box' }];
        _renderParentTreePicker(rows, 'ZZ-CONTRAST-BOX', document.getElementById('edit-parent'),
            document.getElementById('locModal'));
    }""")
    tree = page.locator("#fcc-parent-tree-picker")
    expect(tree).to_be_visible(timeout=5000)
    page.evaluate("""() => { document.querySelector('#fcc-parent-tree-picker .fcc-tp-flash').textContent =
        "ZZ-CONTRAST-BOX isn't one of the parents offered here (this location itself, one inside it, or not a place): pick a parent, or close the picker with ✕"; }""")
    assert_contrast(tree)
    assert any("fcc-tp-flash" in (o.get("className") or "")
               for o in conftest.contrast_offenders(tree, min_ratio=100)), "the tree picker's notice line was never scored"
    page.click("#fcc-parent-tree-picker [data-tp='cancel']")


# The coloured dialog headers (Group 58, builder B, Q4). global.css's `.modal-title`
# cyan beat each header's own text colour: on #confirmModal's yellow (every Undo Last
# Move and "Clear entire Buffer?" question) 1.09:1, on the 🧵 Multi-Spool Search's cyan,
# and on the red of the safety interlock (and of "Clear Queue?", an overlay since Group
# 70d.1: test_the_print_queue_window_is_readable). Each opened as the page
# opens it (the gating dialogs through their helpers), scored from its .modal-content
# (the guard scores descendants), and closed on its safe answer. Nothing is written.
# The safety interlock's header only: its message, Bootstrap's danger red on the dark
# body, is 3.84:1 (28 px bold, which WCAG's large-text 3:1 lets pass and FCC's 4.5 rule
# doesn't), a red Derek chose, left for him (builder B's open question).
COLOURED_HEADERS = {
    "confirmModal": ("() => requestConfirmation('Clear entire Buffer?', () => {})", "() => confirmAction(false)",
                     ".modal-content", ["Confirmation", "Clear entire Buffer?"]),
    "safetyModal": ("() => promptSafety('A probe of the header?', () => {})", "() => confirmSafety(false)",
                    ".modal-header", ["SAFETY INTERLOCK"]),
    "multiSpoolModal": ("() => bootstrap.Modal.getOrCreateInstance(document.getElementById('multiSpoolModal')).show()",
                        "() => bootstrap.Modal.getInstance(document.getElementById('multiSpoolModal')).hide()",
                        ".modal-content", ["Multi-Spool Search", "Add All to Queue"]),
}


def _show_dialog(page: Page, modal_id: str, opener: str):
    """`opener` run, and Bootstrap's shown.bs.modal waited for."""
    page.evaluate("""(id) => { window.__shown = window.__shown || {}; window.__shown[id] = false;
        document.getElementById(id).addEventListener('shown.bs.modal', () => { window.__shown[id] = true; }, { once: true }); }""",
                  modal_id)
    page.evaluate(opener)
    page.wait_for_function("(id) => window.__shown[id] === true", arg=modal_id, timeout=10_000)


@pytest.mark.usefixtures("require_server")
@pytest.mark.parametrize("modal_id", list(COLOURED_HEADERS))
def test_a_coloured_dialog_header_is_readable(page: Page, base_url: str, assert_contrast, modal_id):
    """RED on 1ad5de6: each title was the app-wide cyan on its header (1.09, 2.56, 1.11
    and 2.56:1). Now #confirmModal's header is dark with a yellow title (Derek's (b)), and
    every other coloured header's title takes the text colour its own markup names."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    opener, closer, root, words = COLOURED_HEADERS[modal_id]
    _read_only(page)
    conftest.quiet_heartbeat(page)      # after: the newest route answers first
    page.goto(base_url)
    page.wait_for_function("() => typeof requestConfirmation === 'function' && typeof bootstrap !== 'undefined'")
    _show_dialog(page, modal_id, opener)
    content = page.locator(f"#{modal_id} {root}")
    assert_contrast(content)
    scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(content, min_ratio=100))
    for word in words:
        assert word in scored, (word, scored)
    page.evaluate(closer)
    conftest.wait_modal_settled(page, modal_id)


@pytest.mark.usefixtures("require_server")
@pytest.mark.parametrize("size", [(1600, 1300), (390, 844)], ids=["desktop", "phone"])
def test_the_print_queue_window_is_readable(page: Page, base_url: str, assert_contrast, size):
    """Group 70d.1's one window: its print jobs (one being printed, one that asks, one that
    failed), its controls, every kind of row (a place that prints nothing dimmed, one a job holds,
    the row picked), the preview with its notes, and 🗑️ Clear's question."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from print_queue_page_harness import CLEAR, CLEAR_CONFIRM, S58, SHELF_SUM, WINDOW, _job, pick, real_queue_page
    from test_label_one_at_a_time_page_70b import _t1
    jobs = [_t1(), _job("j2", "unsure", labels=[dict(S58)], words="The printer stopped answering."),
            _job("j3", "failed", words="No tape in the printer.", done_at=990)]
    real_queue_page(page, base_url, size, jobs)
    window = page.locator(WINDOW + " .modal-content")
    assert_contrast(window)
    for key in ("spool:58", "filament:12", "location:SHELF-1", "location:BOX-9"):
        page.locator(pick(key)).evaluate("(el) => el.click()")
        assert_contrast(window)
    scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(window, min_ratio=100))
    for word in ("Labels to print", SHELF_SUM, "BOX-9", "Clear", "Export", "Print", "Computer room", "No tape"):
        assert word in scored, (word, scored[:1500])
    page.locator(CLEAR).evaluate("(el) => el.click()")
    page.wait_for_selector(CLEAR_CONFIRM)
    assert_contrast(page.locator(CLEAR_CONFIRM))


@pytest.mark.usefixtures("require_server")
def test_the_confirm_header_is_dark_with_a_thick_yellow_line_and_a_bigger_yellow_title(page: Page, base_url: str):
    """Derek, 2026-11-03: (b), a dark header with a yellow title, "but A is functional and
    reads more like a warning because of the yellow used ... easier to scan and work with
    if the laptop doing the work is a bit of distance away": so a thicker yellow line under
    it and a bigger title. The ⚠️ on dark needs no backing."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    _read_only(page)
    conftest.quiet_heartbeat(page)
    page.goto(base_url)
    page.wait_for_function("() => typeof requestConfirmation === 'function' && typeof bootstrap !== 'undefined'")
    _show_dialog(page, "confirmModal", COLOURED_HEADERS["confirmModal"][0])
    look = page.evaluate("""() => {
        const head = document.querySelector('#confirmModal .modal-header');
        const title = head.querySelector('.modal-title');
        const h = getComputedStyle(head), t = getComputedStyle(title);
        return { bg: h.backgroundColor, line: parseFloat(h.borderBottomWidth), lineColour: h.borderBottomColor,
                 lineStyle: h.borderBottomStyle, colour: t.color, px: parseFloat(t.fontSize),
                 plainH5: parseFloat(getComputedStyle(document.documentElement).fontSize) * 1.25,
                 backing: !!title.querySelector('.fcc-ico-on-light') }; }""")
    assert look["bg"] == "rgb(43, 43, 43)", look                    # #2b2b2b, FCC's dark dialog header
    assert look["line"] >= 4 and look["lineStyle"] == "solid" and look["lineColour"] == "rgb(255, 193, 7)", look
    assert look["colour"] == "rgb(255, 193, 7)", look               # Bootstrap's warning yellow
    assert look["px"] >= look["plainH5"] * 1.25, look               # a quarter bigger than an h5, at least
    assert look["backing"] is False, look
    page.evaluate(COLOURED_HEADERS["confirmModal"][1])
    conftest.wait_modal_settled(page, "confirmModal")


@pytest.mark.usefixtures("require_server")
def test_the_wizards_price_from_the_filament_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 54.8: a new spool of a filament priced 25 shows the filament's price
    marked "↩ from filament", in the Pricing & Metadata section's summary and beside
    Price Paid once the section is open. The filament is a stub, every write is
    answered in the browser, and nothing is saved. Each root is scored from its
    parent (the guard scores descendants only), and the mark is proved scored."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    filament = {"id": 9002, "name": "Ocean Blue", "material": "PLA", "color_hex": "1E6FD9", "weight": 1000.0,
                "spool_weight": 200.0, "price": 25.0, "extra": {},
                "vendor": {"id": 9003, "name": "Example Brand", "extra": {}}}
    _read_only(page, extra_get={"/api/filament_details": filament})
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openNewSpoolFromFilamentWizard === 'function'"
                           " && typeof state !== 'undefined' && state.locationsLoaded", timeout=45_000)
    page.evaluate("() => { window.openNewSpoolFromFilamentWizard(9002); }")
    page.wait_for_function("() => document.getElementById('wiz-status-msg').innerText.includes('pre-filled')"
                           " && document.getElementById('wiz-spool-price').value === '25'", timeout=15_000)
    conftest.wait_modal_settled(page, "wizardModal")
    toggle = page.locator('button.fcc-wiz-section-toggle[data-bs-target="#wiz-spool-metadata-panel"]')
    expect(toggle.locator(".fcc-wiz-section-summary")).to_have_text("$25 ↩ from filament")
    # The toggle's ▾ is left out: a state glyph, not text (#6c757d on #1a1a1a, 3.71:1,
    # over WCAG's 3:1 for a control's parts), and older than 54.8.
    offenders = [o for o in conftest.contrast_offenders(toggle)
                 if "fcc-wiz-section-chevron" not in (o.get("className") or "")]
    assert offenders == [], offenders
    scored = [o.get("text") for o in conftest.contrast_offenders(toggle, min_ratio=100)]
    assert "↩ from filament" in scored and any(t.startswith("$25") for t in scored), scored
    page.evaluate("() => bootstrap.Collapse.getOrCreateInstance("
                  "document.getElementById('wiz-spool-metadata-panel'), { toggle: false }).show()")
    badge = page.locator("#wiz-spool-price-inherited-badge")
    expect(badge).to_be_visible()
    column = badge.locator("xpath=ancestor::div[contains(@class, 'col-md-4')][1]")
    assert_contrast(column)
    assert any(o.get("id") == "wiz-spool-price-inherited-badge"
               for o in conftest.contrast_offenders(column, min_ratio=100)), "the price's badge was never scored"
    conftest.close_wizard(page)


def test_the_wizards_tare_from_the_filament_is_readable(page: Page, base_url: str):
    """Group 54 review (L1): a new spool of a filament with a 200 g empty weight shows
    "tare 200g ↩ from filament" in the closed Weight & Scale summary, in the price
    summary's look (the same colours, scored here too). The filament is a stub, every
    write is answered in the browser, and nothing is saved. The summary is scored from
    its toggle (the guard scores descendants only), and the mark is proved scored."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    filament = {"id": 9002, "name": "Ocean Blue", "material": "PLA", "color_hex": "1E6FD9", "weight": 1000.0,
                "spool_weight": 200.0, "price": 25.0, "extra": {},
                "vendor": {"id": 9003, "name": "Example Brand", "extra": {}}}
    _read_only(page, extra_get={"/api/filament_details": filament})
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openNewSpoolFromFilamentWizard === 'function'"
                           " && typeof state !== 'undefined' && state.locationsLoaded", timeout=45_000)
    page.evaluate("() => { window.openNewSpoolFromFilamentWizard(9002); }")
    page.wait_for_function("() => document.getElementById('wiz-status-msg').innerText.includes('pre-filled')"
                           " && document.getElementById('wiz-spool-empty_weight').value === '200'", timeout=15_000)
    conftest.wait_modal_settled(page, "wizardModal")
    toggle = page.locator('button.fcc-wiz-section-toggle[data-bs-target="#wiz-spool-weight-panel"]')
    expect(toggle.locator(".fcc-wiz-section-summary")).to_have_text("1000g left · tare 200g ↩ from filament")
    # The toggle's ▾ is left out, as in the price case: a state glyph, older than 54.
    offenders = [o for o in conftest.contrast_offenders(toggle)
                 if "fcc-wiz-section-chevron" not in (o.get("className") or "")]
    assert offenders == [], offenders
    scored = [o.get("text") for o in conftest.contrast_offenders(toggle, min_ratio=100)]
    assert "↩ from filament" in scored and any("tare 200g" in t for t in scored), scored
    conftest.close_wizard(page)


def test_edit_spools_prusament_link_words_are_readable(page: Page, base_url: str):
    """Group 66.3 (Derek's (B)): Edit Spool's "📷 Link this spool to its Prusament QR" box,
    its row's badge (green when the QR links at Save, amber when it won't) and its note
    line, on the wizard's dark ground. The spool, the owner check and the QR's page are
    stubs, every write is answered in the browser, and nothing is saved. Scored from the
    box (the guard scores descendants only), the words proved scored."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    qr = "https://prusament.com/spool/17705/abc123def0"
    spool = {"id": 9101, "archived": False, "extra": {}, "initial_weight": 1000.0, "used_weight": 100.0,
             "remaining_weight": 900.0, "spool_weight": 0.0, "location": "", "registered": "2026-02-11T04:07:24Z",
             "filament": {"id": 9102, "name": "Galaxy Black", "material": "PLA", "color_hex": "111111",
                          "weight": 1000.0, "spool_weight": 193.0, "extra": {},
                          "vendor": {"id": 9, "name": "Prusament", "extra": {}}}}
    template = {"name": "Prusament PLA Galaxy Black", "material": "PLA", "vendor": {"name": "Prusament"},
                "color_name": "Galaxy Black", "weight": 1012.0, "weight_is_default": False, "spool_weight": 193.0,
                "external_link": qr, "purchase_link": "", "extra": {"prusament_manufacturing_date": "2026-03-01",
                                                                    "prusament_length_m": "336"}}
    _read_only(page, extra_get={
        "/api/spool_details": spool,
        "/api/prusament/linked_spools": {"success": True, "spool_id": "17705", "spool_hash": "abc123def0", "spools": []},
        "/api/external/search": {"success": True, "results": [template]},
    })
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openEditWizard === 'function'"
                           " && typeof state !== 'undefined' && state.locationsLoaded", timeout=45_000)
    page.evaluate("() => { window.openEditWizard(9101); }")
    page.wait_for_function("() => wizardState.mode === 'edit_spool'"
                           " && !document.getElementById('btn-wiz-submit').disabled", timeout=15_000)
    conftest.wait_modal_settled(page, "wizardModal")
    row = page.locator("[data-spool-row-idx='0'] input")
    box = page.locator("#wiz-spool-rows-box")
    row.fill(qr)
    row.press("Tab")
    page.wait_for_function("() => wizardState.spoolRows[0].status === 'linked-new'", timeout=10_000)
    assert conftest.contrast_offenders(box) == []
    scored = " ".join(o.get("text") or "" for o in conftest.contrast_offenders(box, min_ratio=100))
    assert "Links at Save" in scored and "Prusament says 1012 g" in scored, scored   # the walker cuts long text
    # Amber: a link that isn't a Prusament spool's (no request needed).
    row.fill("https://example.com/not-a-spool")
    row.press("Tab")
    page.wait_for_function("() => wizardState.spoolRows[0].status === 'refused'", timeout=10_000)
    assert conftest.contrast_offenders(box) == []
    scored = " ".join(o.get("text") or "" for o in conftest.contrast_offenders(box, min_ratio=100))
    assert "Not a Prusament spool's link" in scored, scored
    page.evaluate("() => { wizardState.isDirty = false; }")
    conftest.close_wizard(page)


def test_edit_spools_list_of_prusaments_values_is_readable(page: Page, base_url: str):
    """Group 66.10: the list under Edit Spool's link box of the values on Prusament's page
    that differ from the filament's (a ticked fill, an unticked overwrite with its colour
    swatches), its buttons, and after Put ticked values in the form its "✓ in the form" rows
    and the words line, on the wizard's dark ground. The spool, the owner check and the
    QR's page are stubs; Apply writes nothing, every write is answered in the browser, and
    nothing is saved. Scored from the rows box (the guard scores descendants only), the
    words proved scored."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    qr = "https://prusament.com/spool/17705/abc123def0"
    spool = {"id": 9101, "archived": False, "extra": {}, "initial_weight": 1000.0, "used_weight": 100.0,
             "remaining_weight": 900.0, "spool_weight": 0.0, "location": "", "registered": "2026-02-11T04:07:24Z",
             "filament": {"id": 9102, "name": "Black (Galaxy Black)", "material": "PLA", "color_hex": "292929",
                          "weight": 1000.0, "spool_weight": 193.0, "settings_extruder_temp": 215,
                          "settings_bed_temp": 60, "extra": {},
                          "vendor": {"id": 9, "name": "Prusament", "extra": {}}}}
    template = {"name": "Prusament PLA Prusa Galaxy Black", "material": "PLA", "vendor": {"name": "Prusament"},
                "color_name": "Prusa Galaxy Black", "color_hex": "4b4545", "weight": 1012.0,
                "weight_is_default": False, "spool_weight": 193.0, "settings_extruder_temp": 205,
                "settings_bed_temp": 60, "external_link": qr + "/", "purchase_link": "",
                "extra": {"prusament_manufacturing_date": "2026-03-01", "prusament_length_m": "336",
                          "nozzle_temp_max": "225", "bed_temp_max": "65"}}
    _read_only(page, extra_get={
        "/api/spool_details": spool,
        "/api/prusament/linked_spools": {"success": True, "spool_id": "17705", "spool_hash": "abc123def0", "spools": []},
        "/api/external/search": {"success": True, "results": [template]},
    })
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openEditWizard === 'function'"
                           " && typeof state !== 'undefined' && state.locationsLoaded", timeout=45_000)
    page.evaluate("() => { window.openEditWizard(9101); }")
    page.wait_for_function("() => wizardState.mode === 'edit_spool'"
                           " && !document.getElementById('btn-wiz-submit').disabled", timeout=15_000)
    conftest.wait_modal_settled(page, "wizardModal")
    row = page.locator("[data-spool-row-idx='0'] input")
    box = page.locator("#wiz-spool-rows-box")
    row.fill(qr)
    row.press("Tab")
    page.wait_for_function("() => wizardState.spoolRows[0].status === 'linked-new'"
                           " && !!document.getElementById('wiz-prusa-offer-apply')", timeout=10_000)
    assert conftest.contrast_offenders(box) == []
    scored = " ".join(o.get("text") or "" for o in conftest.contrast_offenders(box, min_ratio=100))
    for words in ("fill", "overwrite", "#4B4545", "Nozzle Max", "Put ticked values in the form", "Not now"):
        assert words in scored, (words, scored)
    page.locator("#wiz-prusa-offer-apply").click()
    page.wait_for_function("() => !!document.querySelector('#wiz-spool-prusa-offer [data-offer-applied]')", timeout=5_000)
    assert conftest.contrast_offenders(box) == []
    scored = " ".join(o.get("text") or "" for o in conftest.contrast_offenders(box, min_ratio=100))
    # PIN UPDATED DELIBERATELY (66.10's picture walk, picture 2): the filament's values are
    # put in the filament's boxes; the spool's weights wait on the list.
    assert "in the form" in scored and "Put in the filament's boxes" in scored, scored
    page.evaluate("() => { wizardState.isDirty = false; }")
    conftest.close_wizard(page)


def _prusament_list_open(page: Page, base_url: str, weights):
    """Edit Spool on a stub spool, its link box given a QR, the list's reads answered: the
    spool, the owner check, the QR's page and the spool's weights (`weights`, the answer to
    GET /api/spool/prusament_weights). Every write is answered in the browser."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    qr = "https://prusament.com/spool/17705/abc123def0"
    spool = {"id": 9101, "archived": False, "extra": {}, "initial_weight": 1000.0, "used_weight": 100.0,
             "remaining_weight": 900.0, "spool_weight": 0.0, "location": "", "registered": "2026-02-11T04:07:24Z",
             "filament": {"id": 9102, "name": "Black (Galaxy Black)", "material": "PLA", "color_hex": "292929",
                          "weight": 1000.0, "spool_weight": 193.0, "settings_extruder_temp": 215,
                          "settings_bed_temp": 60, "extra": {},
                          "vendor": {"id": 9, "name": "Prusament", "extra": {}}}}
    template = {"name": "Prusament PLA Prusa Galaxy Black", "material": "PLA", "vendor": {"name": "Prusament"},
                "color_name": "Prusa Galaxy Black", "color_hex": "4b4545", "weight": 1012.0,
                "weight_is_default": False, "spool_weight": 186.0, "settings_extruder_temp": 205,
                "settings_bed_temp": 60, "external_link": qr + "/", "purchase_link": "",
                "extra": {"prusament_manufacturing_date": "2026-03-01", "prusament_length_m": "336",
                          "nozzle_temp_max": "225", "bed_temp_max": "65"}}
    _read_only(page, extra_get={
        "/api/spool_details": spool,
        "/api/prusament/linked_spools": {"success": True, "spool_id": "17705", "spool_hash": "abc123def0", "spools": []},
        "/api/external/search": {"success": True, "results": [template]},
        "/api/spool/prusament_weights": weights,
    })
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openEditWizard === 'function'"
                           " && typeof state !== 'undefined' && state.locationsLoaded", timeout=45_000)
    page.evaluate("() => { window.openEditWizard(9101); }")
    page.wait_for_function("() => wizardState.mode === 'edit_spool'"
                           " && !document.getElementById('btn-wiz-submit').disabled", timeout=15_000)
    conftest.wait_modal_settled(page, "wizardModal")
    row = page.locator("[data-spool-row-idx='0'] input")
    row.fill(qr)
    row.press("Tab")
    page.wait_for_function("() => { const o = (wizardState.spoolRows[0] || {}).offer;"
                           " return wizardState.spoolRows[0].status === 'linked-new' && !!o && o.state === 'ready'"
                           " && !!o.weights && o.weights.state !== 'loading'; }", timeout=10_000)
    page.wait_for_timeout(100)
    return page.locator("#wiz-spool-rows-box")


def _scored(box, *words):
    import conftest
    scored = " ".join(o.get("text") or "" for o in conftest.contrast_offenders(box, min_ratio=100))
    for w in words:
        assert w in scored, (w, scored)


def test_edit_spools_list_of_prusaments_weights_is_readable(page: Page, base_url: str):
    """Group 66.10, call 1: the spool's own weight rows in Edit Spool's list of Prusament's
    values (an overwrite with its two keeps under it, one greyed out with why, then why the
    other was chosen; a fill showing what the spool inherits), after Put ticked values in
    the form their "✓ at Save" and "keeping its" lines, on the wizard's dark ground. The
    stubs and the browser answer every read and write, and nothing is saved. Scored from
    the rows box (the guard scores descendants only), the words proved scored."""
    import conftest
    keep = {"default": "used", "weighed": None,
            "used": {"used": 100.0, "left": 912.0, "blocked": None},
            "left": {"used": None, "left": None,
                     "blocked": "It has no total on record, so FCC can't tell how much is left on it."}}
    weights = {"success": True, "offer": {
        "updates": {"initial_weight": 1012.0, "spool_weight": 186.0},
        "rows": [{"key": "initial_weight", "label": "Filament when full", "current": 1000.0, "scanned": 1012.0, "from": "spool"},
                 {"key": "spool_weight", "label": "Empty spool", "current": 193.0, "scanned": 186.0,
                  "from": "filament"}],
        "used": 100.0, "remaining": {"current": 900.0, "new": 912.0}, "blocked": None, "keep": keep}}
    box = _prusament_list_open(page, base_url, weights)
    page.wait_for_selector("#wiz-spool-prusa-offer [data-offer-row='weight:initial_weight']", timeout=5_000)
    # 66.10's picture walk (walk 1): FCC's pick alone, then the two keeps after Change how….
    assert conftest.contrast_offenders(box) == []
    _scored(box, "Keeps its 100 g used, so 912 g left", "Change how")
    page.locator("#wiz-spool-prusa-offer [data-offer-keep-change]").click()
    page.wait_for_selector("#wiz-spool-prusa-offer input[name='wiz-prusa-keep']", timeout=5_000)
    page.wait_for_timeout(750)        # the list takes no key's click for 700 ms after a press
    assert conftest.contrast_offenders(box) == []
    _scored(box, "Spool's total", "Spool's empty weight", "from filament", "When the total changes",
            "Keep 100 g used", "Keep the grams left", "It has no total on record", "Chosen because")
    page.locator("#wiz-spool-prusa-offer [data-offer-row='weight:initial_weight'] .fcc-wiz-offer-tick").check()
    page.locator("#wiz-prusa-offer-apply").click()
    page.wait_for_function("() => document.querySelectorAll('#wiz-spool-prusa-offer [data-offer-applied]').length >= 2",
                           timeout=5_000)
    assert conftest.contrast_offenders(box) == []
    # The guard keeps an element's first 80 characters, and the list's words line starts with
    # the filament's boxes: the line is proved scored by its start, its weights sentence read whole.
    _scored(box, "at Save", "keeping its 100 g used", "Put in the filament's boxes")
    words = page.locator("#wiz-spool-prusa-offer .fcc-wiz-offer-words").inner_text()
    assert "aren't put in their boxes in Weight & Scale" in words, words
    # 66.10's picture walk (picture 2): Weight & Scale's line of what Save writes there, its
    # section open, and the same in its summary row (scored from its toggle).
    toggle = page.locator("button.fcc-wiz-section-toggle[data-bs-target='#wiz-spool-weight-panel']")
    if toggle.get_attribute("aria-expanded") != "true":
        toggle.click()
    page.wait_for_function("() => document.getElementById('wiz-spool-weight-panel').classList.contains('show')"
                           " && !document.getElementById('wiz-spool-weight-panel').classList.contains('collapsing')",
                           timeout=5_000)
    panel = page.locator("#wiz-spool-weight-panel")
    # "+ Add Printed Wt (g)" (2026-03) is Bootstrap's red, about 3.4:1 here: left out by its
    # words, as the buglist's item on Bootstrap's red on FCC's dark windows says (the full run
    # of 2026-12-06 found it, the first run to score this section whole).
    offenders = [o for o in conftest.contrast_offenders(panel) if "Add Printed Wt" not in (o.get("text") or "")]
    assert offenders == [], offenders
    _scored(panel, "At Save, from Prusament: total 1012 g (keeping 100 g used, so 912 g left)")
    # The toggle's ▾ is left out, as in the tare case: a state glyph, older than 54.
    offenders = [o for o in conftest.contrast_offenders(toggle)
                 if "fcc-wiz-section-chevron" not in (o.get("className") or "")]
    assert offenders == [], offenders
    _scored(toggle, "at Save, from Prusament: total 1012 g")
    page.evaluate("() => { wizardState.isDirty = false; }")
    conftest.close_wizard(page)


def test_edit_spools_weights_notes_are_readable(page: Page, base_url: str):
    """Group 66.10, call 1: the list's two lines about the spool's weights, on the wizard's
    dark ground: Prusament's total that neither keep can take (amber, ⚠️), and a read of the
    weights that failed, with its ↻ Read its weights again. Stubs and the browser answer
    every read and write, and nothing is saved."""
    import conftest
    refused = ("Prusament's total, 1012 g, isn't offered: neither way of changing it works. "
               "Keeping its 1100 g used would leave nothing on a 1012 g spool. "
               "Its record shows 1100 g used against a 1000 g total, so nothing is left to keep.")
    box = _prusament_list_open(page, base_url, {"success": True, "offer": {
        "updates": {}, "rows": [], "used": 1100.0, "remaining": {"current": -100.0, "new": -100.0},
        "blocked": refused, "blocked_fix": {"total": 1012.0, "empty": False, "why": (
            "this spool's record shows 1100 g used against a 1000 g total, which can't be right")}}})
    page.wait_for_selector("#wiz-spool-prusa-offer .fcc-wiz-offer-wblocked", timeout=5_000)
    assert conftest.contrast_offenders(box) == []
    _scored(box, "Prusament's total, 1012 g, isn't offered yet")
    # A read that fails: the route's 502 words, as the page shows them.
    page.route("**/api/spool/prusament_weights*", lambda route: route.fulfill(
        status=502, content_type="application/json",
        body='{"success": false, "msg": "Couldn\'t read Spool #9101 from Spoolman, so its weights can\'t be compared. Try again in a moment."}'))
    page.evaluate("() => { _wizLoadWeights(wizardState.spoolRows[0]); }")
    page.wait_for_selector("#wiz-prusa-weights-retry", timeout=5_000)
    assert conftest.contrast_offenders(box) == []
    _scored(box, "Couldn't read Spool #9101", "Read its weights again")
    page.evaluate("() => { wizardState.isDirty = false; }")
    conftest.close_wizard(page)


def test_the_dashboards_prusament_keeps_are_readable(page: Page, base_url: str):
    """Group 66.10, call 1: the matched Prusament window (a dashboard scan of a spool's
    Prusament QR) on its dark ground: the two keeps under the total (one greyed out with
    why) and why the other was chosen, and the whole window around them: its muted words
    ("— Spool #N", "Temps already current") and its green ones, which Bootstrap 5.3 drew
    in its own shades there (the muted ones all but invisible) until the window joined
    global.css's dark-container rules. Then an older FCC's answer (no keeps: the
    Remaining line, its muted "(used … kept)" and green new figure) with temps filled
    ("🌡️ Backfilled"). Opened with made-up answers: nothing is read or written, and each
    is closed with Done. Review of Group 66.10 (E2): then the weight section's notice, the
    one place an Update's answer is read (the toast layer is under the window), in its
    error tone (Bootstrap's own red was 3.17:1 there) and its warning tone, from made-up
    answers."""
    import json
    import conftest
    from test_text_size_guard import _read_only
    _read_only(page)
    page.goto(base_url)
    page.wait_for_function("() => typeof window.promptPrusamentMatched === 'function'"
                           " && typeof state !== 'undefined' && state.locationsLoaded", timeout=45_000)
    res = {"type": "prusament_matched", "status": "ok", "spool_id": 9101, "filament_id": 9102,
           "filament_name": "Prusament PLA Galaxy Black", "filled": [], "conflicts": [],
           "spool_weight": {
               "updates": {"initial_weight": 1065.0},
               "rows": [{"key": "initial_weight", "label": "Filament when full", "current": 1000.0, "scanned": 1065.0,
                         "from": "spool"}],
               "used": 300.0, "remaining": {"current": 700.0, "new": 765.0}, "blocked": None,
               "keep": {"default": "used", "weighed": None,
                        "used": {"used": 300.0, "left": 765.0, "blocked": None},
                        "left": {"used": None, "left": None,
                                 "blocked": "It has no total on record, so FCC can't tell how much is left on it."}}}}
    page.evaluate("(r) => window.promptPrusamentMatched(r)", res)
    window_ = page.locator("#fcc-prusament-matched-overlay")
    page.locator("#fcc-prusament-matched-overlay #pm-weight-section").wait_for(timeout=5_000)
    # 66.10's picture walk (walk 1): FCC's pick alone, then the two keeps after Change how….
    assert conftest.contrast_offenders(window_) == []
    _scored(window_, "Keeps its 300 g used, so 765 g left", "Change how")
    page.locator("#pm-keep-change").click()
    assert conftest.contrast_offenders(window_) == []
    _scored(window_, "When the total changes", "Keep 300 g used", "Keep the grams left",
            "It has no total on record", "Chosen because", "Spool #9101",
            "No blank temperatures to fill in", "weights for this spool differ from FCC's")
    page.locator("#pm-done").click()
    page.wait_for_selector("#fcc-prusament-matched-overlay", state="detached", timeout=5_000)
    # An older FCC's answer: no keeps, so the Remaining line; and temps it filled.
    older = dict(res, filled=["settings_extruder_temp"])
    older["spool_weight"] = {k: v for k, v in res["spool_weight"].items() if k != "keep"}
    page.evaluate("(r) => window.promptPrusamentMatched(r)", older)
    page.locator("#fcc-prusament-matched-overlay #pm-weight-section").wait_for(timeout=5_000)
    assert conftest.contrast_offenders(window_) == []
    _scored(window_, "Filled in from Prusament's page", "Remaining", "used 300g kept", "765g")
    page.locator("#pm-done").click()
    apply_path = "**/api/spool/prusament_apply_weights"
    for answer, words in (
            ({"status": "error", "msg": "Spool #9101's weights weren't changed: Spoolman refused it: database is locked."},
             "database is locked"),
            ({"status": "changed", "msg": "Spool #9101's total is 1050 g now, not the 1000 g shown when you chose, "
                                          "so nothing was changed. Look at it again and choose."},
             "1050 g now")):
        # One parameter: Playwright hands a two-parameter handler the request as its second.
        page.route(apply_path, (lambda a: lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(a)))(answer))
        page.evaluate("(r) => window.promptPrusamentMatched(r)", res)
        page.locator("#fcc-prusament-matched-overlay #pm-update-weights").click()
        page.wait_for_function("() => { const n = document.querySelector('#fcc-prusament-matched-overlay #pm-weight-notice');"
                               " return n && n.style.display !== 'none' && n.textContent.length > 0; }", timeout=5_000)
        section = page.locator("#fcc-prusament-matched-overlay #pm-weight-section")
        assert [o for o in conftest.contrast_offenders(section) if o.get("id") == "pm-weight-notice"] == []
        _scored(section, words)
        # 66.10's picture walk (walk 9): the window says the next scan waits until Done.
        assert [o for o in conftest.contrast_offenders(window_) if o.get("id") == "pm-hold-note"] == []
        _scored(window_, "The next scan waits until you press Done")
        page.unroute(apply_path)
        page.keyboard.press("Escape")
        page.wait_for_selector("#fcc-prusament-matched-overlay", state="detached", timeout=5_000)
    # The walk check (D1): a window closed while its Update's answer is out leaves the page
    # dimmed, its words naming the spool, until the answer comes (held here, then answered).
    held = []
    page.route(apply_path, lambda route: held.append(route))
    page.evaluate("(r) => window.promptPrusamentMatched(r)", res)
    page.locator("#fcc-prusament-matched-overlay #pm-update-weights").click()
    page.wait_for_function("() => !!(state.scanWaits && state.scanWaits.size)", timeout=5_000)
    page.locator("#pm-done").click()
    dim = page.locator("#fcc-scan-wait-overlay")
    dim.wait_for(timeout=5_000)
    assert conftest.contrast_offenders(dim) == []
    # The guard keeps an element's first 80 characters: the line is proved scored by its
    # start, its words read whole.
    _scored(dim, "Spool #9101", "the next scan waits")
    assert "the next scan waits for it" in dim.inner_text(), dim.inner_text()
    for _ in range(100):
        if held:
            break
        page.wait_for_timeout(50)
    held[0].fulfill(status=200, content_type="application/json",
                    body=json.dumps({"status": "noop", "msg": "Nothing to update"}))
    page.wait_for_selector("#fcc-scan-wait-overlay", state="detached", timeout=5_000)
    page.unroute(apply_path)


def test_the_add_wizards_density_and_material_notes_are_readable(page: Page, base_url: str):
    """Group 66.10, calls 3 and 6 (c): New Manual Form's note under Density (a guess) and
    its note under Material (a word that isn't one of the person's tags, with Make it a
    tag), on the wizard's dark ground. Filled from a made-up page; every write is answered
    in the browser, and nothing is created."""
    import conftest
    from test_text_size_guard import _read_only
    _read_only(page)
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openWizardModal === 'function'"
                           " && typeof state !== 'undefined' && state.locationsLoaded", timeout=45_000)
    page.evaluate("() => { window.openWizardModal(); }")
    page.wait_for_function("() => !!document.getElementById('wiz-fil-material')", timeout=15_000)
    conftest.wait_modal_settled(page, "wizardModal")
    page.evaluate("() => wizardSelectType('manual')")
    page.wait_for_function("() => !!document.getElementById('chip-container-fil-filament_attributes')", timeout=10_000)
    # A word that is no tag of dev's list and no line in the density table.
    page.evaluate("""() => window.applyFilamentFieldsFromTemplate({
        name: 'Prusament PETG Zircon Grey 1kg', material: 'PETG Zircon', color_name: 'Grey',
        color_hex: '808080', vendor: { name: 'Prusament' }, weight: 1000, weight_is_default: false,
        spool_weight: 193, diameter: 1.75, density: 1.27, density_source: 'fcc_table', extra: {} })""")
    page.wait_for_function("() => { const n = document.getElementById('wiz-fil-material-note');"
                           " return !!n && n.style.display !== 'none' && !!n.querySelector('button'); }", timeout=5_000)
    page.wait_for_function("() => { const n = document.getElementById('wiz-fil-density-note');"
                           " return !!n && n.style.display !== 'none'; }", timeout=5_000)
    for sel, words in (("#wiz-fil-material-note", ("isn't one of your tags", "Make it a tag")),
                       ("#wiz-fil-density-note", ("guess",))):
        parent = page.locator(sel).locator("xpath=..")
        offenders = [o for o in conftest.contrast_offenders(parent)]
        assert offenders == [], (sel, offenders)
        _scored(parent, *words)
    page.evaluate("() => { wizardState.isDirty = false; }")
    conftest.close_wizard(page)


def test_the_missing_tare_questions_offer_is_readable(page: Page, base_url: str):
    """Group 63.9(a), Derek's option 2 (2026-11-19, the Group 63 review's round 4): a
    new spool's offered empty weight is a "Use about 245 g" button beside its words,
    on the missing-tare question's dark ground. Scored from the dialog (the guard
    scores descendants only), both proved scored. Every write is answered in the
    browser, and the question is cancelled: nothing is saved."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    _read_only(page)
    page.goto(base_url)
    page.wait_for_function("() => typeof window.promptMissingEmptyWeight === 'function'"
                           " && typeof window.newSpoolTareOfferWords === 'function'", timeout=45_000)
    page.evaluate("() => { window.promptMissingEmptyWeight({ prefill: 245,"
                  " offer: window.newSpoolTareOfferWords(1245, 1000, 245) }); }")
    expect(page.locator("#fcc-missing-empty-weight-overlay-use-offer")).to_be_visible()
    dialog = page.locator("#fcc-missing-empty-weight-overlay [role=dialog]")
    mine = ("Use about 245", "If this spool is new and full")   # the guard trims a text to ~80 characters
    offenders = [o for o in conftest.contrast_offenders(dialog) if any(m in (o.get("text") or "") for m in mine)]
    assert offenders == [], offenders
    scored = [o.get("text") or "" for o in conftest.contrast_offenders(dialog, min_ratio=100)]
    assert all(any(m in t for t in scored) for m in mine), scored
    page.locator("#fcc-missing-empty-weight-overlay-cancel").click()


def test_the_empty_weight_prompts_notice_is_readable(page: Page, base_url: str):
    """Group 54 review R5-1: the post-archive empty-weight prompt can carry a notice
    (the weigh page's "Spool #99 is archived but still at …", which the prompt
    would otherwise hide under it): its alert line in the prompt's own yellow label
    look, on the prompt's dark ground. The filament is a stub, every write is
    answered in the browser, and nothing is saved. Scored from the dialog (the
    guard scores descendants only), and the notice is proved scored."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    filament = {"id": 9004, "name": "Ocean Blue", "material": "PLA", "spool_weight": None,
                "vendor": {"id": 9005, "name": "Example Brand", "empty_spool_weight": None}}
    _read_only(page, extra_get={"/api/filament_details": filament})
    page.goto(base_url)
    page.wait_for_function("() => typeof window.showArchiveEmptyWeightPrompt === 'function'"
                           " && typeof state !== 'undefined' && state.locationsLoaded", timeout=45_000)
    page.evaluate("() => { window.showArchiveEmptyWeightPrompt(99, 9004, null,"
                  " { notice: \"Spool #99 is archived but still at Shelf 1: FCC couldn't take it off there.\" }); }")
    notice = page.locator("#fcc-archive-empty-overlay #fcc-archive-empty-notice")
    expect(notice).to_be_visible()
    dialog = page.locator("#fcc-archive-empty-overlay [data-fcc-weight-keys]")
    offenders = [o for o in conftest.contrast_offenders(dialog) if "still at Shelf 1" in (o.get("text") or "")]
    assert offenders == [], offenders
    scored = [o.get("text") for o in conftest.contrast_offenders(dialog, min_ratio=100)]
    assert any("still at Shelf 1" in (t or "") for t in scored), scored
    page.locator("#fcc-archive-later").click()


def test_the_empty_weight_prompts_add_ons_line_is_readable(page: Page, base_url: str):
    """Group 65.3: both empty-spool prompts carry a line about clips, caps and edge
    guards: the post-archive prompt's "Take off any clip, cap or edge guards before you
    weigh it: …", and the missing-tare question's (a Gross reading with no empty weight)
    "Weigh the empty spool as the full one was weighed, with any clip, cap or edge guards
    off: …" (the group's first review reworded both, 41503f1f). Each line on its prompt's
    dark ground, scored from the dialog and proved scored, by words within the first 80
    characters the guard reports. A stub filament, every write answered in the browser,
    nothing saved."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    filament = {"id": 9004, "name": "Ocean Blue", "material": "PLA", "spool_weight": None,
                "vendor": {"id": 9005, "name": "Example Brand", "empty_spool_weight": None}}
    _read_only(page, extra_get={"/api/filament_details": filament})
    page.goto(base_url)
    page.wait_for_function("() => typeof window.showArchiveEmptyWeightPrompt === 'function'"
                           " && typeof window.promptMissingEmptyWeight === 'function'"
                           " && typeof state !== 'undefined' && state.locationsLoaded", timeout=45_000)
    words = "Take off any clip, cap or edge guards before you weigh it"
    page.evaluate("() => { window.showArchiveEmptyWeightPrompt(99, 9004, null); }")
    expect(page.locator("#fcc-archive-empty-overlay #fcc-archive-empty-addons")).to_be_visible()
    dialog = page.locator("#fcc-archive-empty-overlay [data-fcc-weight-keys]")
    assert [o for o in conftest.contrast_offenders(dialog) if words in (o.get("text") or "")] == []
    assert any(words in (o.get("text") or "") for o in conftest.contrast_offenders(dialog, min_ratio=100))
    page.locator("#fcc-archive-later").click()
    expect(page.locator("#fcc-archive-empty-overlay")).to_have_count(0)
    # The missing-tare question (no Promise handed back: evaluate would wait on it).
    page.evaluate("() => { window.promptMissingEmptyWeight({ vendor: 'Example Brand', material: 'PLA',"
                  " color: 'Ocean Blue', allowSkip: true }); }")
    expect(page.locator("#fcc-missing-empty-weight-overlay-addons")).to_be_visible()
    question = page.locator("#fcc-missing-empty-weight-overlay [role=dialog]")
    words = "Weigh the empty spool as the full one was weighed, with any clip, cap"
    assert [o for o in conftest.contrast_offenders(question) if words in (o.get("text") or "")] == []
    assert any(words in (o.get("text") or "") for o in conftest.contrast_offenders(question, min_ratio=100))
    page.keyboard.press("Escape")


def test_the_refill_question_is_readable(page: Page, base_url: str):
    """Group 63.1: the question a refill after a toolhead asks (window.askRefillPlace):
    its title, words, answers (Back on the head greyed out, its reason line in yellow)
    and the scan line, on its dark ground. Made-up names; every write is answered in
    the browser, and Leave it Unassigned closes it, so nothing is moved. Scored from
    the panel (the guard scores descendants only), and the reason line is proved
    scored."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    _read_only(page)
    page.goto(base_url)
    page.wait_for_function("() => typeof window.askRefillPlace === 'function'"
                           " && typeof state !== 'undefined' && state.locationsLoaded", timeout=45_000)
    page.evaluate("() => { window.askRefillPlace(42, { place: 'HEAD-1', room: 'ROOM-1', held_by: [99] }); }")
    panel = page.locator("#fcc-refill-place .fcc-refill-panel")
    expect(panel).to_be_visible()
    assert conftest.contrast_offenders(panel) == [], conftest.contrast_offenders(panel)
    scored = [o.get("text") for o in conftest.contrast_offenders(panel, min_ratio=100)]
    assert any("HEAD-1 holds #99 now" in (t or "") for t in scored), scored
    page.locator("#fcc-refill-leave").click()


def test_the_mid_print_change_question_is_readable(page: Page, base_url: str):
    """Group 72: the question after a spool is changed on a toolhead in the middle of a print, at a
    pause and while it prints: its words with each spool's swatch and name, its two tiles, its
    answers, the codes' captions and its hint, then the toast that names both spools. Made-up
    spools; every write is answered in the browser. Each part is proved scored."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_print_change_question_72_js import _change
    from test_text_size_guard import _read_only
    _read_only(page)
    page.goto(base_url)
    page.wait_for_function("() => typeof window.askPrintChange === 'function' && typeof state !== 'undefined'")
    for key, over in (("a", {}), ("b", {"printing": True, "where": "printing"})):
        page.evaluate("(c) => { window.askPrintChange({ print_changes: [c] }); }", _change(key, **over))
        panel = page.locator("#fcc-print-change-question .fcc-apc-panel")
        expect(panel).to_be_visible()
        assert conftest.contrast_offenders(panel) == [], conftest.contrast_offenders(panel)
        scored = " ".join(o.get("text") or "" for o in conftest.contrast_offenders(panel, min_ratio=100))
        for words in ("changed mid-print", "of job 1142", "This print had", "38g before this print", "came off here",
                      "was on it all along", "Not sure", "FCC had it wrong", "leaves it for the print's review"):
            assert words.lower() in scored.lower(), (words, scored)
        page.keyboard.press("Escape")
        expect(panel).to_have_count(0)
    page.evaluate("""(spools) => ['success', 'info', 'warning', 'error'].forEach((t) => showToast(
        '🔁 HEAD-1: #42 came off at ~42% of job 1142, and #229 prints from there.', t, 60000, spools))""", _change()["spools"])
    toasts = page.locator("#toast-container")
    expect(toasts.locator(".toast-msg", has_text="Acme PETG (Black)")).to_have_count(4)
    assert conftest.contrast_offenders(toasts) == [], conftest.contrast_offenders(toasts)


@pytest.mark.usefixtures("require_server")
def test_the_in_app_help_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 55.3: a dialog's ? button (white on FCC's dark header) and the help it opens
    (its lines, its section title, its keys, All shortcuts), over a toolhead's window, whose
    help has its Quick-Swap part and keys (Group 55 review, R3-5: a dryer box's help has
    neither, so they were never scored). Every write is answered in the browser. Each part
    is proved scored: the guard scores descendants only, so the header is the root."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    _read_only(page)
    page.goto(base_url)
    page.wait_for_function(
        "() => typeof state === 'object' && Array.isArray(state.allLocations) && state.allLocations.length > 0",
        timeout=15_000)
    # A toolhead a dryer box slot feeds, so its window has the Quick-Swap grid.
    head = page.evaluate("""() => {
        for (const r of state.allLocations) {
            const t = (r && r.extra && r.extra.slot_targets) || {};
            for (const v of Object.values(t)) {
                const h = state.allLocations.find((x) => x.LocationID === v);
                if (h && window.isToolheadType(h.Type)) return h.LocationID;
            }
        }
        return null;
    }""")
    if not head:
        pytest.skip("no dryer box slot on dev feeds a toolhead")
    page.evaluate("(id) => window.openManage(id)", head)
    expect(page.locator("#manageModal")).to_be_visible(timeout=8000)
    page.wait_for_function("() => document.querySelectorAll('#quickswap-grid .fcc-qs-slot').length > 0", timeout=10_000)
    header = page.locator("#manageModal .modal-header")
    assert_contrast(header)
    scored = [o.get("text") for o in conftest.contrast_offenders(header, min_ratio=100)]
    assert "?" in scored, scored
    page.locator('#manageModal [data-fcc-help="location-window"]').click()
    overlay = page.locator("#fcc-shortcuts-overlay")
    # The window's help has a section per part on screen (Quick-Swap here, and 🖨️ Labels):
    # wait for the toolhead's own, by its name.
    expect(page.locator("#fcc-help-view .fcc-help-sub", has_text="Quick-Swap")).to_be_visible()
    assert_contrast(overlay)
    scored = " ".join(o.get("text") or "" for o in conftest.contrast_offenders(overlay, min_ratio=100))
    for words in ("Quick-Swap (a toolhead or a printer)", "Put the keyboard on the Quick-Swap grid", "All shortcuts"):
        assert words in scored, (words, scored[:400])


def _the_question_mark_is_scored(conftest, root):
    scored = [o.get("text") for o in conftest.contrast_offenders(root, min_ratio=100)]
    assert "?" in scored, scored


@pytest.mark.usefixtures("require_server")
@pytest.mark.parametrize("modal_id", ["locMgrModal", "spoolModal", "filamentModal", "wizardModal",
                                      "weighOutModal", "queueModal", "backlogModal"])
def test_each_windows_help_button_is_readable(page: Page, base_url: str, assert_contrast, modal_id):
    """Group 55.3: every daily window's ? in its header, plain and hovered: white on FCC's
    dark headers, dark on the Print Queue's yellow (global.css). Opened as the browser
    tests open them; every write is answered in the browser."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_in_app_help_55_e2e import WINDOWS
    from test_text_size_guard import _read_only
    opener = {w[0]: w[2] for w in WINDOWS}[modal_id]
    _read_only(page)
    page.goto(base_url)
    page.wait_for_function(
        "() => typeof state === 'object' && typeof bootstrap !== 'undefined' && typeof window.openHelp === 'function'",
        timeout=15_000)
    if page.evaluate(opener) is False:
        pytest.skip(f"dev's search found nothing to show in #{modal_id}")
    expect(page.locator(f"#{modal_id}")).to_be_visible(timeout=10_000)
    conftest.wait_modal_settled(page, modal_id)
    header = page.locator(f"#{modal_id} .modal-header")
    assert_contrast(header)
    _the_question_mark_is_scored(conftest, header)
    header.locator("[data-fcc-help]").hover()
    page.wait_for_timeout(200)
    assert_contrast(header)
    page.mouse.move(0, 0)


@pytest.mark.usefixtures("require_server")
def test_the_help_buttons_scripts_draw_are_readable(page: Page, base_url: str, assert_contrast):
    """Group 55.3: the move question's ? (top right of its panel), the Quick-Weigh's
    (beside its ×) and the box picker's (beside its ✕), each scored on its own dark
    surface. Nothing is sent: the question's answers are local, the Quick-Weigh's spool
    is made up, and the picker only reads and is cancelled."""
    import json as _json
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_in_app_help_55_e2e import THREE_WAY_JS
    from test_text_size_guard import _read_only
    spool = {"id": 9061, "initial_weight": 1000, "used_weight": 200, "spool_weight": 200, "archived": False,
             "filament": {"id": 9062, "name": "Help Test", "material": "PLA", "weight": 1000,
                          "spool_weight": 200, "color_hex": "336699", "vendor": {"id": 9063, "name": "Example"}}}
    _read_only(page, extra_get={"/api/spool_details": spool})
    page.goto(base_url)
    page.wait_for_function(
        "() => typeof window.confirmActivePrint === 'function' && typeof window.fccHelpKeyForOverlayId === 'function'"
        " && typeof state === 'object' && Array.isArray(state.allLocations) && state.allLocations.length > 0",
        timeout=15_000)
    page.evaluate(THREE_WAY_JS)
    question = page.locator("#fcc-active-print-confirm-overlay")
    expect(question.locator("[data-fcc-help]")).to_be_visible()
    assert_contrast(question)
    _the_question_mark_is_scored(conftest, question)
    page.keyboard.press("Escape")
    expect(question).to_have_count(0)
    # The Quick-Swap question's (Group 55 review, R4-3), on a made-up tile: nothing is answered.
    page.evaluate("""() => { const b = document.createElement('button');
        Object.assign(b.dataset, { toolhead: 'HEAD-1', box: 'DRYBOX-1', slot: '2', spoolLabel: '#42 Example PLA' });
        window.quickSwapTap(b); }""")
    swap = page.locator("#fcc-quickswap-confirm-overlay")
    expect(swap.locator("[data-fcc-help]")).to_be_visible(timeout=10_000)
    _the_question_mark_is_scored(conftest, swap)
    assert not [o for o in conftest.contrast_offenders(swap) if (o.get("text") or "").strip() == "?"]
    page.keyboard.press("Escape")
    expect(swap).to_have_count(0)
    page.evaluate("() => window.openQuickWeigh(9061)")
    weigh = page.locator("#fcc-weight-entry-overlay")
    expect(weigh.locator("[data-fcc-help]")).to_be_visible(timeout=10_000)
    _the_question_mark_is_scored(conftest, weigh)
    assert not [o for o in conftest.contrast_offenders(weigh) if (o.get("text") or "").strip() == "?"]
    page.keyboard.press("Escape")
    expect(weigh).to_have_count(0)
    box = page.evaluate("""() => { const r = state.allLocations.find((x) => x.Type === 'Dryer Box'
        && parseInt(x['Max Spools'], 10) > 1); return r && r.LocationID; }""")
    if not box:
        pytest.skip("dev has no dryer box with slots to open the picker on")
    page.evaluate("(loc) => { window.openSlotPicker({ location: loc, spool: 1 }); }", box)
    head = page.locator("#fcc-slot-picker .card-header")
    expect(head.locator("[data-fcc-help]")).to_be_visible(timeout=10_000)
    page.wait_for_selector("#fcc-slot-picker .fcc-sp-tile", timeout=15_000)
    assert_contrast(head)
    _the_question_mark_is_scored(conftest, head)
    page.keyboard.press("Escape")
    expect(page.locator("#fcc-slot-picker")).to_have_count(0)


# Hotfix 2026-11-11 (the print-end deduct): the 🛑 Review card's new surfaces. This
# line keeps the block's first decorator inside it when a merge sets it beside
# another block of tests added at the same place.
@pytest.mark.usefixtures("require_server")
def test_print_end_review_notes_are_readable(page: Page, base_url: str, assert_contrast):
    """Hotfix 2026-11-11: the 🛑 Review's new surfaces from the print-end read: the
    amber note under a held line, the blue note under a row whose head holds another
    spool now, the neutral lead above held lines, the no_spool card's neutral banner
    and the held spool_changed banner. Made-up reviews in this page only; nothing is
    written. The offline check of the notes' colours and size is
    test_cancel_review_heads_words_js.py."""
    import json as _json
    import conftest
    words = {"end": "when the print ended", "start": "when the print started", "during": "during the print"}
    heads = [{"toolhead": "HEAD-5", "position": 4, "sid": 229, "sids": [229]},
             {"toolhead": "HEAD-7", "position": 6, "sid": 243, "sids": [243]},
             {"toolhead": "HEAD-5", "position": 4, "sid": 42, "when": "start"}]
    held_note = "HEAD-5 had #42 when the print started and #229 when the print ended. Pick the spool it used."

    def _card(job, kind, **extra):
        rec = {"printer_name": "ZZ Contrast INDX", "job_id": job, "filename": "/usb/F.BGC", "progress": 0.42,
               "total_grams": 95.0, "spools": [], "ambiguous": False, "kind": kind, "heads_source": "print_end",
               "heads_words": words, "heads_at_end": heads, "unresolved_notes": {"4": held_note}}
        rec.update(extra)
        return rec
    row = {"sid": 243, "toolhead": "HEAD-7", "position": 6, "grams": 10.0, "current_used": 700.0,
           "initial_weight": 1000.0, "remaining_before": 300.0, "remaining_after": 290.0,
           "display": "ZZ Contrast spool", "color": "ff0000", "ambiguous": False}
    pending = [
        _card("p1", "partial", spools=[row], unresolved_usage={"4": 85.0},
              row_notes={"243": "#300 is on HEAD-7 now; #243 was on it when the print ended."}),
        _card("p2", "no_spool", usage_map={"4": 85.0}),
        _card("p3", "spool_changed", auto_split=False, changed_positions=[4], spools=[row],
              unresolved_usage={"4": 85.0}),
    ]
    page.route("**/api/cancel_deduct/pending*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=_json.dumps({"pending": pending})))
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openCancelReview === 'function'")
    page.evaluate("() => window.openCancelReview()")
    page.wait_for_selector('#fcc-cancel-review-overlay .fcc-cr-card[data-job="p3"] .fcc-cr-line-note',
                           timeout=15000)
    overlay = page.locator("#fcc-cancel-review-overlay")
    assert_contrast(overlay)
    # Each element's text is scored by its first 80 characters (contrast_offenders).
    scored = " | ".join(o["text"] for o in conftest.contrast_offenders(overlay, min_ratio=100))
    for said in ("had #42 when the print started", "is on HEAD-7 now", "isn't sure which spool printed",
                 "isn't sure which spool it came from", "changed mid-print on HEAD-5"):
        assert said in scored, (said, scored)
    page.keyboard.press("Escape")


@pytest.mark.usefixtures("require_server")
def test_review_sets_are_readable(page: Page, base_url: str, assert_contrast):
    """Hotfix 2026-11-11, scope B: a head's spools as a set on the 🛑 Review card.
    A split set's header, its sub-caption and each row's stretch of the print
    ("start → 19%, ran out"), and a held set's header, its "to split" count, its
    lines (each spool, when FCC saw it there, an empty grams box) and its note.
    Made-up reviews in this page only; nothing is written. The offline check of
    their colours and sizes is test_cancel_review_sets_js.py."""
    import json as _json
    import conftest
    words = {"end": "when the print ended", "start": "when the print started", "during": "during the print"}
    heads = [{"toolhead": "HEAD-5", "position": 4, "sid": 229, "sids": [229]},
             {"toolhead": "HEAD-5", "position": 4, "sid": 42, "when": "start"}]

    def _row(sid, grams, segments, runout=False):
        return {"sid": sid, "toolhead": "HEAD-5", "position": 4, "grams": grams, "current_used": 700.0,
                "initial_weight": 1000.0, "remaining_before": 300.0, "remaining_after": 300.0 - grams,
                "display": f"ZZ Contrast spool {sid}", "color": "ff0000", "ambiguous": False,
                "auto_split": True, "runout": runout, "segments": segments}
    note = ("FCC saw #42 when the print started and #229 when the print ended, but not when it changed: "
            "split the 84 g between them, or put it all on one.")
    pending = [
        {"printer_name": "ZZ Contrast INDX", "job_id": "s1", "filename": "/usb/F.BGC", "progress": 0.42,
         "total_grams": 84.0, "ambiguous": False, "kind": "partial", "heads_source": "print_end",
         "heads_words": words, "heads_at_end": heads,
         "spools": [_row(42, 30.0, [{"from": None, "to": 0.19, "runout": True}], runout=True),
                    _row(229, 54.0, [{"from": 0.19, "to": 0.42, "runout": False}])]},
        {"printer_name": "ZZ Contrast INDX", "job_id": "s2", "filename": "/usb/F.BGC", "progress": 0.42,
         "total_grams": 84.0, "ambiguous": False, "kind": "partial", "heads_source": "print_end",
         "heads_words": words, "heads_at_end": heads, "spools": [], "unresolved_usage": {"4": 84.0},
         "unresolved_notes": {"4": note},
         "unresolved_sets": {"4": [{"sid": 42, "when": "start", "display": "ZZ Contrast spool 42",
                                    "color": "222222", "remaining": 12.5},
                                   {"sid": 229, "when": "end", "display": "ZZ Contrast spool 229",
                                    "color": "ff0000", "remaining": 800.0}]}},
    ]
    page.route("**/api/cancel_deduct/pending*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=_json.dumps({"pending": pending})))
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openCancelReview === 'function'")
    page.evaluate("() => window.openCancelReview()")
    page.wait_for_selector('#fcc-cancel-review-overlay .fcc-cr-card[data-job="s2"] .fcc-cr-set-left',
                           timeout=15000)
    overlay = page.locator("#fcc-cancel-review-overlay")
    assert_contrast(overlay)
    # Each element's text is scored by its first 80 characters (contrast_offenders).
    scored = " | ".join(o["text"] for o in conftest.contrast_offenders(overlay, min_ratio=100))
    for said in ("had 2 spools this print", "split at the swaps FCC recorded", "start → 19%",
                 "ran out", "19% → 42%", "84 g to split", "when the print started",
                 "FCC saw #42 when the print started"):
        assert said in scored, (said, scored)
    page.keyboard.press("Escape")


@pytest.mark.usefixtures("require_server")
def test_review_picker_box_words_are_readable(page: Page, base_url: str, assert_contrast):
    """Hotfix 2026-11-11, scope D: the words beside the 🛑 Review picker's "#ID"
    box. Its hint (the box opened empty, muted), what it can't read (amber: a
    location's label scanned into it) and the spool it names (muted). A made-up
    review in this page only, and a made-up spool answered in the page; nothing is
    written (Apply is never pressed). The offline check of the colours and the size
    is test_cancel_review_picker_scan_js.py."""
    import json as _json
    import conftest
    words = {"end": "when the print ended", "start": "when the print started", "during": "during the print"}
    pending = [{"printer_name": "ZZ Contrast INDX", "job_id": "d1", "filename": "/usb/F.BGC", "progress": 0.42,
                "total_grams": 99.0, "ambiguous": False, "kind": "no_spool", "heads_source": "print_end",
                "heads_words": words, "usage_map": {"4": 84.0, "5": 10.0, "6": 5.0},
                "heads_at_end": [{"toolhead": "HEAD-5", "position": 4, "sid": None, "sids": []}]}]
    spool = {"success": True, "data": {"id": 57, "filament": {"name": "ZZ Contrast Blue"},
                                       "location": "SHELF-1", "remaining_weight": 400.0}}
    page.route("**/api/cancel_deduct/pending*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=_json.dumps({"pending": pending})))
    page.route("**/api/spools/57", lambda route: route.fulfill(
        status=200, content_type="application/json", body=_json.dumps(spool)))
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openCancelReview === 'function'")
    page.evaluate("() => window.openCancelReview()")
    page.wait_for_selector('#fcc-cancel-review-overlay .fcc-cr-card[data-job="d1"]', timeout=15000)
    card = '#fcc-cancel-review-overlay .fcc-cr-card[data-job="d1"]'
    for line in ("4", "5", "6"):
        page.select_option(f'{card} .fcc-cr-pick[data-line="{line}"]', "other")
    page.fill(f'{card} .fcc-cr-other[data-line="5"]', "LOC:SHELF-1")
    page.press(f'{card} .fcc-cr-other[data-line="5"]', "Enter")
    page.fill(f'{card} .fcc-cr-other[data-line="6"]', "57")
    page.press(f'{card} .fcc-cr-other[data-line="6"]', "Enter")
    page.wait_for_function(
        "() => ((document.querySelector('.fcc-cr-other-info[data-line=\"6\"]') || {}).textContent || '')"
        ".includes('ZZ Contrast Blue')", timeout=10000)
    overlay = page.locator("#fcc-cancel-review-overlay")
    assert_contrast(overlay)
    # Each element's text is scored by its first 80 characters (contrast_offenders).
    scored = " | ".join(o["text"] for o in conftest.contrast_offenders(overlay, min_ratio=100))
    for said in ("Type the spool's number, or scan its label.", "is a location's label, not a spool's",
                 "#57 ZZ Contrast Blue (SHELF-1)"):
        assert said in scored, (said, scored)
    page.keyboard.press("Escape")


@pytest.mark.usefixtures("require_server")
def test_review_card_notices_are_readable(page: Page, base_url: str, assert_contrast):
    """Hotfix 2026-11-11, the review's fixes: a set whose grams aren't placed says
    so in the set (`.fcc-cr-set-alert`), and what stops an Apply is said on the
    🛑 Review card itself, beside its buttons (`.fcc-cr-card-notice`). Confirm is
    pressed over a set left empty, which the page stops before any request (one
    set's words are said in the set alone); a second press posts, and the confirm
    route, answered in the page, refuses it, so nothing can be written. Made-up
    reviews in this page only. The offline check of their colours and size is
    test_cancel_review_review_fixes_js.py.

    Round 2 (R1, 2026-11-12): while the first press waits for the second, the set's
    words are an orange box and the button is orange with dark words, saying what
    the second press does; both are scored as drawn, with the pointer on the button
    (its hover look, which the keyboard's focus shares) and off it, and the button
    is scored again once the second press has put it back. The offline check of
    those colours is test_cancel_review_set_yes_js.py."""
    import json as _json
    import conftest
    words = {"end": "when the print ended", "start": "when the print started", "during": "during the print"}
    pending = [{"printer_name": "ZZ Contrast INDX", "job_id": "n1", "filename": "/usb/F.BGC", "progress": 0.42,
                "total_grams": 84.0, "ambiguous": False, "kind": "partial", "heads_source": "print_end",
                "heads_words": words, "spools": [], "unresolved_usage": {"4": 84.0},
                "heads_at_end": [{"toolhead": "HEAD-5", "position": 4, "sid": 229, "sids": [229]},
                                 {"toolhead": "HEAD-5", "position": 4, "sid": 42, "when": "start"}],
                "unresolved_sets": {"4": [{"sid": 42, "when": "start", "display": "ZZ Contrast spool 42",
                                           "color": "222222", "remaining": 12.5},
                                          {"sid": 229, "when": "end", "display": "ZZ Contrast spool 229",
                                           "color": "ff0000", "remaining": 800.0}]}}]
    page.route("**/api/cancel_deduct/pending*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=_json.dumps({"pending": pending})))
    page.route("**/api/cancel_deduct/confirm*", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=_json.dumps({"status": "error", "msg": "stub: nothing applied"})))
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openCancelReview === 'function'")
    page.evaluate("() => window.openCancelReview()")
    card = '#fcc-cancel-review-overlay .fcc-cr-card[data-job="n1"]'
    button = f"{card} .fcc-cr-confirm"

    def _drawn(looks):
        # Bootstrap eases a button's colours over 0.15 s: score it once it is drawn
        # in one of `looks` ([background, words], as getComputedStyle gives them).
        page.wait_for_function(
            "([sel, looks]) => { const b = document.querySelector(sel); if (!b) return false;"
            " const cs = getComputedStyle(b);"
            " return looks.some(([bg, fg]) => cs.backgroundColor === bg && cs.color === fg); }",
            arg=[button, looks], timeout=5000)
    black, white = "rgb(0, 0, 0)", "rgb(255, 255, 255)"
    orange, orange_hover = ["rgb(253, 126, 20)", black], ["rgb(253, 145, 55)", black]
    green, green_hover = ["rgb(25, 135, 84)", white], ["rgb(21, 115, 71)", white]
    page.wait_for_selector(button, timeout=15000)
    page.click(button)
    page.wait_for_selector(f"{card} .fcc-cr-set-alert", state="visible", timeout=5000)
    assert not page.locator(f"{card} .fcc-cr-card-notice").is_visible()
    overlay = page.locator("#fcc-cancel-review-overlay")
    # The waiting state (round 2, R1): the button says what the second press does,
    # in orange, and the set's words are an orange box.
    assert page.locator(button).inner_text() == "⚠️ Yes, leave 84 g uncharged"
    box = page.evaluate(
        "(sel) => { const cs = getComputedStyle(document.querySelector(sel));"
        " return [cs.backgroundColor, cs.borderLeftColor, cs.color]; }", f"{card} .fcc-cr-set-alert")
    assert box == ["rgb(58, 30, 8)", "rgb(253, 126, 20)", "rgb(255, 224, 194)"], box
    page.hover(button)
    _drawn([orange_hover])
    assert_contrast(overlay)
    # Each element's text is scored by its first 80 characters (contrast_offenders).
    scored = " | ".join(o["text"] for o in conftest.contrast_offenders(overlay, min_ratio=100))
    for said in ("⚠️ T4 · HEAD-5: none of its 84 g are placed", "T4 · HEAD-5: FCC saw 2 spools on it",
                 "⚠️ Yes, leave 84 g uncharged"):
        assert said in scored, (said, scored)
    page.mouse.move(0, 0)
    _drawn([orange, orange_hover])
    assert_contrast(overlay)
    # The second press posts; the route above refuses it, and the card says so.
    page.wait_for_timeout(750)  # past the double-click shield, so the press counts
    page.click(button)
    page.wait_for_selector(f"{card} .fcc-cr-card-notice", state="visible", timeout=5000)
    # The press that went out put the button back: its own words, in green.
    _drawn([green, green_hover])
    assert page.locator(button).inner_text() == "Confirm deduct"
    assert_contrast(overlay)
    scored = " | ".join(o["text"] for o in conftest.contrast_offenders(overlay, min_ratio=100))
    assert "stub: nothing applied" in scored, scored
    page.keyboard.press("Escape")


@pytest.mark.usefixtures("require_server")
def test_review_yes_naming_a_plain_line_is_readable(page: Page, base_url: str, assert_contrast):
    """Round 2's review (2026-11-12): while the set check waits for its second
    press, a held line that isn't a set and that the press charges nothing to is
    counted in the orange Yes, and the line by the buttons names it. Scored as
    drawn, the pointer off the button. A made-up review in this page only, and
    nothing is pressed a second time (the confirm route is answered in the page all
    the same), so nothing is written. The offline check is
    test_cancel_review_set_yes_js.py."""
    import json as _json
    import conftest
    words = {"end": "when the print ended", "start": "when the print started", "during": "during the print"}
    pending = [{"printer_name": "ZZ Contrast INDX", "job_id": "n2", "filename": "/usb/F.BGC", "progress": 0.42,
                "total_grams": 104.0, "ambiguous": False, "kind": "partial", "heads_source": "print_end",
                "heads_words": words, "spools": [], "unresolved_usage": {"4": 84.0, "6": 20.0},
                "heads_at_end": [{"toolhead": "HEAD-5", "position": 4, "sid": 229, "sids": [229]},
                                 {"toolhead": "HEAD-7", "position": 6, "sid": 243, "sids": [243]},
                                 {"toolhead": "HEAD-5", "position": 4, "sid": 42, "when": "start"}],
                "unresolved_sets": {"4": [{"sid": 42, "when": "start", "display": "ZZ Contrast spool 42",
                                           "color": "222222", "remaining": 12.5},
                                          {"sid": 229, "when": "end", "display": "ZZ Contrast spool 229",
                                           "color": "ff0000", "remaining": 800.0}]}}]
    page.route("**/api/cancel_deduct/pending*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=_json.dumps({"pending": pending})))
    page.route("**/api/cancel_deduct/confirm*", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=_json.dumps({"status": "error", "msg": "stub: nothing applied"})))
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openCancelReview === 'function'")
    page.evaluate("() => window.openCancelReview()")
    card = '#fcc-cancel-review-overlay .fcc-cr-card[data-job="n2"]'
    button = f"{card} .fcc-cr-confirm"
    notice = f"{card} .fcc-cr-card-notice"
    page.wait_for_selector(button, timeout=15000)
    page.click(button)
    page.wait_for_selector(notice, state="visible", timeout=5000)
    assert page.locator(button).inner_text() == "⚠️ Yes, leave 104 g uncharged"
    assert page.locator(notice).inner_text() == (
        "⚠️ Yes below charges nothing to T6 · HEAD-7, leaving its 20 g uncharged.")
    page.mouse.move(0, 0)
    # Bootstrap eases a button's colours over 0.15 s: score it once it is orange.
    page.wait_for_function(
        "(sel) => { const cs = getComputedStyle(document.querySelector(sel));"
        " return cs.backgroundColor === 'rgb(253, 126, 20)' && cs.color === 'rgb(0, 0, 0)'; }",
        arg=button, timeout=5000)
    overlay = page.locator("#fcc-cancel-review-overlay")
    assert_contrast(overlay)
    # Each element's text is scored by its first 80 characters (contrast_offenders).
    scored = " | ".join(o["text"] for o in conftest.contrast_offenders(overlay, min_ratio=100))
    for said in ("⚠️ Yes below charges nothing to T6 · HEAD-7", "⚠️ Yes, leave 104 g uncharged",
                 "⚠️ T4 · HEAD-5: none of its 84 g are placed"):
        assert said in scored, (said, scored)
    # Derek's picture check of round 2 ("some bolding on T6, like there was on the
    # others, so that it reads as a toolhead"): T6's name is bold on its line and in
    # the line by the buttons, as the set's header draws T4's; both are scored.
    drawn = page.evaluate(
        "(card) => Array.from(document.querySelectorAll(`${card} .fcc-cr-set-head > span:first-child, "
        "${card} .fcc-cr-line-head, ${card} .fcc-cr-notice-head`))"
        ".map((el) => [el.textContent, Number(getComputedStyle(el).fontWeight)])", card)
    assert sorted(t for t, _ in drawn) == ["T4 · HEAD-5: FCC saw 2 spools on it", "T6 · HEAD-7", "T6 · HEAD-7"], drawn
    assert all(w >= 600 for _, w in drawn), drawn
    assert scored.split(" | ").count("T6 · HEAD-7") == 2, scored
    page.keyboard.press("Escape")


def test_the_weighed_spool_note_on_a_review_card_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 64, Decision 1 (Derek, 2026-11-20: "both should be heavily noted in the
    UI"): a spool weighed (or changed) after its print ended says so in a loud note
    (`.fcc-cr-weighed`) on the uncharged-grams card's held line and on a review
    row, its two looks (FCC knows the weighing came after the print: 0 g filled in;
    it can't tell: the print's grams filled in). Made-up reviews in this page only;
    nothing is written. The offline check of the notes is test_weighed_card_64_js.py."""
    import json as _json
    import conftest
    words = {"end": "when the print ended", "start": "when the print started", "during": "during the print"}
    known = ("#200 on HEAD-1 was weighed on the Quick-Weigh at 14:05, after this print ended (at 13:50), "
             "so the scale already counted its 12.40 g")
    unsure = ("#300 on HEAD-2 changed weight after this print ended (at 13:50) (50.00 g used then, "
              "54.00 g now), and FCC can't tell whether the scale counted this print's 3.60 g")
    held = {"printer_name": "ZZ Contrast XL", "job_id": "w1#shortfall", "shortfall_of": "w1",
            "filename": "/usb/F.BGC", "progress": 1.0, "total_grams": 16.0, "spools": [], "ambiguous": False,
            "kind": "shortfall", "rev": 0, "heads_source": "print_end", "heads_words": words,
            "unresolved_usage": {"0": 12.4, "1": 3.6}, "shortfall_prefill": {"0": 0.0, "1": 3.6},
            "shortfall_causes": {
                "0": {"why": "weighed", "sid": 200, "toolhead": "HEAD-1", "archived": False,
                      "known_order": True, "words": known},
                "1": {"why": "weighed", "sid": 300, "toolhead": "HEAD-2", "archived": False,
                      "known_order": False, "words": unsure}},
            "heads_at_end": [{"toolhead": "HEAD-1", "position": 0, "sid": 200, "sids": [200]},
                             {"toolhead": "HEAD-2", "position": 1, "sid": 300, "sids": [300]}]}
    row = {"sid": 200, "toolhead": "HEAD-1", "position": 0, "grams": 12.4, "current_used": 100.0,
           "initial_weight": 1000.0, "remaining_before": 900.0, "remaining_after": 887.6,
           "display": "ZZ Contrast spool 200", "color": "ff0000", "ambiguous": False,
           "prefill": 0.0, "weighed": {"words": known, "known_order": True}}
    partial = {"printer_name": "ZZ Contrast XL", "job_id": "w2", "filename": "/usb/G.BGC", "progress": 0.5,
               "total_grams": 12.4, "spools": [row], "ambiguous": False, "kind": "partial",
               "heads_source": "print_end", "heads_words": words,
               "heads_at_end": [{"toolhead": "HEAD-1", "position": 0, "sid": 200, "sids": [200]}]}
    def _score(rec, wants):
        page.unroute("**/api/cancel_deduct/pending*")
        page.route("**/api/cancel_deduct/pending*", lambda route: route.fulfill(
            status=200, content_type="application/json", body=_json.dumps({"pending": [rec]})))
        page.goto(base_url)
        page.wait_for_function("() => typeof window.openCancelReview === 'function'")
        page.evaluate("() => window.openCancelReview()")
        card = f'#fcc-cancel-review-overlay .fcc-cr-card[data-job="{rec["job_id"]}"]'
        page.wait_for_selector(f"{card} .fcc-cr-weighed", timeout=15000)
        assert page.locator(f"{card} .fcc-cr-weighed").count() == len(wants)
        notes = page.locator(card)
        assert_contrast(notes)
        scored = " | ".join(o["text"] for o in conftest.contrast_offenders(notes, min_ratio=100))
        for want in wants:
            assert want in scored, (want, scored)
        page.keyboard.press("Escape")

    page.route("**/api/cancel_deduct/pending*", lambda route: route.fulfill(
        status=200, content_type="application/json", body="{}"))
    # (the report cuts each element's text, so each note is found by its start)
    _score(held, ["Weighed after this print ended: 0 g filled in",
                  "Changed weight after this print ended: check its grams first"])
    _score(partial, ["Weighed after this print ended: 0 g filled in"])


@pytest.mark.usefixtures("require_server")
def test_the_review_panels_outcome_line_and_held_card_head_are_readable(page: Page, base_url: str,
                                                                          assert_contrast):
    """Group 64 full review (PI1, WD1): a Confirm that takes its card away while
    another keeps the 🛑 Review panel up says its outcome on the panel's own line
    (`#fcc-cr-panel-notice`, the card banner's look), and an uncharged-grams card of
    held lines heads itself with why they are held. Made-up reviews and answers in
    this page only; nothing is written. The offline checks are in
    test_weighed_card_64_js.py."""
    import json as _json
    import conftest
    words = {"end": "when the print ended", "start": "when the print started", "during": "during the print"}
    known = ("#200 on HEAD-1 was weighed on the Quick-Weigh at 14:05, after this print ended (at 13:50), "
             "so the scale already counted its 12.40 g")
    row = {"sid": 200, "toolhead": "HEAD-1", "position": 0, "grams": 12.4, "current_used": 100.0,
           "initial_weight": 1000.0, "remaining_before": 900.0, "remaining_after": 887.6,
           "display": "ZZ Contrast spool 200", "color": "ff0000", "ambiguous": False,
           "prefill": 0.0, "weighed": {"words": known, "known_order": True}}
    partial = {"printer_name": "ZZ Contrast XL", "job_id": "o1", "filename": "/usb/G.BGC", "progress": 0.5,
               "total_grams": 12.4, "spools": [row], "ambiguous": False, "kind": "partial",
               "heads_source": "print_end", "heads_words": words,
               "heads_at_end": [{"toolhead": "HEAD-1", "position": 0, "sid": 200, "sids": [200]}]}
    held = {"printer_name": "ZZ Contrast XL", "job_id": "o2#shortfall", "shortfall_of": "o2",
            "filename": "/usb/F.BGC", "progress": 1.0, "total_grams": 12.4, "spools": [], "ambiguous": False,
            "kind": "shortfall", "rev": 0, "heads_source": "print_end", "heads_words": words,
            "unresolved_usage": {"0": 12.4}, "shortfall_prefill": {"0": 0.0},
            "shortfall_causes": {"0": {"why": "weighed", "sid": 200, "toolhead": "HEAD-1", "archived": False,
                                       "known_order": True, "words": known}},
            "heads_at_end": [{"toolhead": "HEAD-1", "position": 0, "sid": 200, "sids": [200]}]}
    answer = {"status": "confirmed", "applied": [], "errors": [], "shortfall_g": 0.0, "settled_unsure": False,
              "left_weighed": [{"line": "0", "sid": 200, "grams": 12.4, "known_order": True}]}
    page.route("**/api/cancel_deduct/pending*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=_json.dumps({"pending": [partial, held]})))
    page.route("**/api/cancel_deduct/confirm*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=_json.dumps(answer)))
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openCancelReview === 'function'")
    page.evaluate("() => window.openCancelReview()")
    card = '#fcc-cancel-review-overlay .fcc-cr-card[data-job="o1"]'
    page.wait_for_selector(card, timeout=15000)
    page.click(f"{card} .fcc-cr-confirm")
    page.wait_for_function("() => { const n = document.getElementById('fcc-cr-panel-notice');"
                           " return !!(n && n.style.display !== 'none' && n.textContent); }", timeout=15000)
    dialog = page.locator("#fcc-cancel-review-overlay [role=dialog]")
    assert_contrast(dialog)
    scored = " | ".join(o["text"] for o in conftest.contrast_offenders(dialog, min_ratio=100))
    # (the report cuts each element's text, so each is found by its start)
    for want in ("Left 12.4g uncharged on #200", "⚖️ ZZ Contrast XL — 12.4g held: #200 was weighed",
                 "FCC held these grams instead of charging them"):
        assert want in scored, (want, scored)
    page.keyboard.press("Escape")


def test_the_wizards_filament_tare_from_its_brand_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 66.7 (Derek's D2 (a)): Edit Spool of a spool whose filament has no empty
    weight of its own shows its brand's 167 g in the filament's Spool Wt box, marked
    "↩ from vendor" beside the label and in the closed Physical Specs summary ("167g tare
    ↩ from vendor"), in the spool box's look. The spool is a stub, every write is answered
    in the browser, and nothing is saved. Each root is scored from its parent (the guard
    scores descendants only), and each mark is proved scored."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    vendor = {"id": 9003, "name": "Example Brand", "extra": {}, "empty_spool_weight": 167.0}
    filament = {"id": 9002, "name": "Ocean Blue", "material": "PLA", "color_hex": "1E6FD9", "weight": 1000.0,
                "extra": {}, "vendor": vendor}
    spool = {"id": 9001, "filament": filament, "initial_weight": 1000.0, "used_weight": 100.0,
             "remaining_weight": 900.0, "location": "", "extra": {}, "archived": False}
    _read_only(page, extra_get={"/api/spool_details": spool,
                                "/api/external/vendors": {"success": True, "vendors": [vendor]}})
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openEditWizard === 'function'"
                           " && typeof state !== 'undefined' && state.locationsLoaded", timeout=45_000)
    page.evaluate("() => { window.openEditWizard(9001); }")
    page.wait_for_function("() => wizardState.mode === 'edit_spool'"
                           " && document.getElementById('wiz-fil-empty_weight').value === '167'"
                           " && !document.getElementById('btn-wiz-submit').disabled", timeout=15_000)
    conftest.wait_modal_settled(page, "wizardModal")
    toggle = page.locator('button.fcc-wiz-section-toggle[data-bs-target="#wiz-fil-physical-panel"]')
    expect(toggle.locator(".fcc-wiz-section-summary")).to_contain_text("167g tare ↩ from vendor")
    # The toggle's ▾ is left out, as in the price case: a state glyph, older than 66.
    offenders = [o for o in conftest.contrast_offenders(toggle)
                 if "fcc-wiz-section-chevron" not in (o.get("className") or "")]
    assert offenders == [], offenders
    scored = [o.get("text") for o in conftest.contrast_offenders(toggle, min_ratio=100)]
    assert "↩ from vendor" in scored, scored
    page.evaluate("() => bootstrap.Collapse.getOrCreateInstance("
                  "document.getElementById('wiz-fil-physical-panel'), { toggle: false }).show()")
    badge = page.locator("#wiz-fil-empty-inherited-badge")
    expect(badge).to_be_visible()
    column = badge.locator("xpath=ancestor::div[contains(@class, 'col-md-3')][1]")
    assert_contrast(column)
    assert any(o.get("id") == "wiz-fil-empty-inherited-badge"
               for o in conftest.contrast_offenders(column, min_ratio=100)), "the filament's badge was never scored"
    conftest.close_wizard(page)


def test_edit_filaments_tare_from_its_brand_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 66.7 (Derek's D2 (a)): Edit Filament of a filament with no empty weight of its
    own shows its manufacturer's 167 g on the Specs tab, marked "↩ from vendor" beside the
    label, in the wizard's badge look. The filament is handed to the window, its vendor
    list is a stub and every write is answered in the browser, so nothing is saved. The
    badge is scored from its column and proved scored."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    vendor = {"id": 9003, "name": "Example Brand", "extra": {}, "empty_spool_weight": 167.0}
    _read_only(page, extra_get={"/api/vendors": {"success": True, "vendors": [vendor]}})
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openEditFilamentForm === 'function'"
                           " && typeof state !== 'undefined' && state.locationsLoaded", timeout=45_000)
    fil = {"id": 9002, "name": "Ocean Blue", "material": "PLA", "color_hex": "1E6FD9", "weight": 1000.0,
           "extra": {}, "vendor": vendor}
    page.evaluate("(f) => { window.openEditFilamentForm(f); }", fil)
    conftest.wait_modal_settled(page, "editFilamentModal")
    page.locator("#editfil-tab-specs-btn").click()
    # Group 68.10: scored once its tab is shown (Bootstrap adds .show 0.15 s after the click).
    page.wait_for_function("() => document.getElementById('editfil-tab-specs').classList.contains('show')")
    badge = page.locator("#editfil-spool-weight-inherited-badge")
    expect(badge).to_be_visible()
    assert page.locator("#editfil-spool-weight").input_value() == "167"
    column = badge.locator("xpath=ancestor::div[contains(@class, 'col-6')][1]")
    assert_contrast(column)
    assert any(o.get("id") == "editfil-spool-weight-inherited-badge"
               for o in conftest.contrast_offenders(column, min_ratio=100)), "the badge was never scored"
    # Derek's walk pick (b), 2026-11-25: the amber "(vendor: N g)" note is hidden while the
    # badge shows, and back once a figure is typed (nothing is saved): scored there, proved.
    note = page.locator("#editfil-vendor-wt-hint")
    expect(note).to_be_hidden()
    page.locator("#editfil-spool-weight").fill("190")
    expect(note).to_be_visible()
    expect(note).to_have_text("(vendor: 167g)")
    expect(badge).to_be_hidden()
    assert_contrast(column)
    assert any(o.get("id") == "editfil-vendor-wt-hint"
               for o in conftest.contrast_offenders(column, min_ratio=100)), "the note was never scored"


def test_edit_filaments_unread_manufacturer_note_is_readable(page: Page, base_url: str, assert_contrast):
    """Review round 2 of Group 66 (Q1-04): with the manufacturer list unread, a name Edit
    Filament can't check is said under the Vendor box, in the "(vendor: N g)" hint's amber.
    The filament is handed to the window, its vendor list answers that it couldn't be read,
    and every write is answered in the browser, so nothing is saved. Scored from its
    column, the note proved scored."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    _read_only(page, extra_get={"/api/vendors": {"success": False, "msg": "Spoolman didn't answer"}})
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openEditFilamentForm === 'function'"
                           " && typeof state !== 'undefined' && state.locationsLoaded", timeout=45_000)
    vendor = {"id": 9003, "name": "Example Brand", "extra": {}}
    fil = {"id": 9002, "name": "Ocean Blue", "material": "PLA", "color_hex": "1E6FD9", "weight": 1000.0,
           "extra": {}, "vendor": vendor}
    page.evaluate("(f) => { window.openEditFilamentForm(f); }", fil)
    conftest.wait_modal_settled(page, "editFilamentModal")
    page.locator("#editfil-vendor-name").fill("Exmaple Brand")
    note = page.locator("#editfil-vendor-unread-note")
    expect(note).to_be_visible()
    assert "Couldn't read the manufacturer list" in note.inner_text()
    column = note.locator("xpath=ancestor::div[contains(@class, 'col-6')][1]")
    assert_contrast(column)
    assert any(o.get("id") == "editfil-vendor-unread-note"
               for o in conftest.contrast_offenders(column, min_ratio=100)), "the note was never scored"


def test_the_wizards_unsaved_changes_question_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 66.2 (review round 1, R3-09): the wizard's "Unsaved Changes" question, and the
    line under its buttons that says a scan was held off while it is up, on its dark
    ground. Every write is answered in the browser; the question is answered Keep Editing,
    and nothing is saved. Scored from the overlay (the guard scores descendants only), the
    line proved scored."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    _read_only(page)
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openWizardModal === 'function' && typeof window.processScan === 'function'"
                           " && typeof state !== 'undefined' && state.locationsLoaded", timeout=45_000)
    page.evaluate("() => { window.openWizardModal(); }")
    conftest.wait_modal_settled(page, "wizardModal")
    page.evaluate("() => { wizardState.isDirty = true; window.openWizardModal(); }")
    page.wait_for_selector("#fcc-wiz-dirty-confirm")
    page.evaluate("() => window.processScan('ID:57', 'barcode')")
    flash = page.locator("#fcc-wiz-dirty-flash")
    expect(flash).not_to_have_text("")
    root = page.locator("#fcc-wiz-unsaved-changes")
    assert_contrast(root)
    scored = " ".join(o.get("text") or "" for o in conftest.contrast_offenders(root, min_ratio=100))
    assert "Unsaved Changes" in scored and flash.inner_text()[:20] in scored, scored
    page.locator("#fcc-wiz-dirty-cancel").click()
    page.evaluate("() => { wizardState.isDirty = false; }")
    conftest.close_wizard(page)


def test_edit_spools_qr_question_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 66.2 (review round 1, R3-04): Edit Spool's "A Prusament QR was scanned"
    question (Keep Editing / Start an Add / Link it), and its line saying a scan was held
    off while it is up, on its dark ground. The spool is a stub, every write is answered
    in the browser, and the question is answered Keep Editing: nothing is saved. Scored
    from the overlay (the guard scores descendants only), the line proved scored."""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only
    filament = {"id": 9002, "name": "Ocean Blue", "material": "PLA", "color_hex": "1E6FD9", "weight": 1000.0,
                "extra": {}, "vendor": {"id": 9003, "name": "Example Brand", "extra": {}}}
    spool = {"id": 9001, "filament": filament, "initial_weight": 1000.0, "used_weight": 100.0,
             "remaining_weight": 900.0, "location": "", "extra": {}, "archived": False}
    _read_only(page, extra_get={"/api/spool_details": spool})
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openEditWizard === 'function' && typeof window.processScan === 'function'"
                           " && typeof state !== 'undefined' && state.locationsLoaded", timeout=45_000)
    page.evaluate("() => { window.openEditWizard(9001); }")
    page.wait_for_function("() => wizardState.mode === 'edit_spool'"
                           " && !document.getElementById('btn-wiz-submit').disabled", timeout=15_000)
    conftest.wait_modal_settled(page, "wizardModal")
    page.evaluate("() => { window.wizardAskQrInEdit('https://prusament.com/spool/17705/abc123def0/'); }")
    page.wait_for_selector("#fcc-wiz-qr-keep")
    page.evaluate("() => window.processScan('ID:57', 'barcode')")
    flash = page.locator("#fcc-wiz-qr-flash")
    expect(flash).not_to_have_text("")
    root = page.locator("#fcc-wiz-qr-in-edit")
    assert_contrast(root)
    scored = " ".join(o.get("text") or "" for o in conftest.contrast_offenders(root, min_ratio=100))
    assert "A Prusament QR was scanned" in scored and flash.inner_text()[:20] in scored, scored
    page.locator("#fcc-wiz-qr-keep").click()
    page.evaluate("() => { wizardState.isDirty = false; }")
    conftest.close_wizard(page)


def _merge_page_66_9(page, base_url):
    """Group 66.9's manufacturer editor, merge window and question on the dev container,
    every answer served in this browser (read-only: nothing is merged, nothing written).
    The dry run answers a plan with every kind of line; the merge itself a refusal."""
    import json as _json
    from conftest import quiet_heartbeat
    from test_text_size_guard import _read_only
    from test_vendor_merge_page_66_9 import PARTIAL, PLAN, VENDORS, options
    plan = dict(PLAN, plan=dict(
        PLAN["plan"], label_change=True,
        kept_own_words=["Sunlu #35's notes “old notes” isn't kept: Sunlu #4 has its own (“new notes”)."],
        weight_note={"moved_without_own": [160], "from_g": None, "to_g": 167.0, "kept_without_own": [101]}))
    _read_only(page, extra_get={"/api/vendors": VENDORS, "/api/vendors/35/merge_options": options(35)})

    def merge(route, request):
        body = _json.loads(request.post_data or "{}")
        if body.get("dry_run"):
            route.fulfill(status=200, content_type="application/json", body=_json.dumps(plan))
        else:
            route.fulfill(status=502, content_type="application/json", body=_json.dumps(PARTIAL))
    page.route("**/api/vendors/35/merge_into/4", merge)
    quiet_heartbeat(page)               # after: the newest route answers first
    page.goto(base_url, wait_until="domcontentloaded")
    page.wait_for_function("() => typeof window.openVendorEditModal === 'function'"
                           " && typeof window.openVendorMerge === 'function'", timeout=45_000)
    page.evaluate("() => { window.fccQuestionArmMs = 0; window.openVendorEditModal(35); }")
    page.wait_for_selector("#vendoredit-twin-note:not(.d-none)")
    return plan


@pytest.mark.usefixtures("require_server")
def test_the_manufacturer_merge_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 66.9: the editor's same-name note and 🔗 Merge… (judged by their ids: the
    editor's older labels hold text-muted), the merge window (its column header, a pair with
    its keep / merge / editing / kind tags, every manufacturer and the open one's row, the
    highlighted and a hovered row, the notice line both ways, "No manufacturer matches", a
    failed read with Try again hovered) and its question (the pair in columns, the filaments
    that move with a tag, each kind of line, a refusal on its line, ⇄ hovered), then both on
    a phone, where each manufacturer's facts are words under its name (the walk's look,
    2026-11-30). Read-only: every answer is served in this browser."""
    import json
    import conftest   # local: keeps this file's header out of other branches' merges
    plan = _merge_page_66_9(page, base_url)
    for root, eid in (("#vendorEditModal .modal-body", "vendoredit-twin-note"),
                      ("#vendorEditModal .modal-footer", "vendoredit-merge")):
        scored = conftest.contrast_offenders(page.locator(root), min_ratio=100)
        assert any(o.get("id") == eid for o in scored), (eid, scored)
        bad = [o for o in conftest.contrast_offenders(page.locator(root)) if o.get("id") == eid]
        assert not bad, bad
    page.locator("#vendoredit-merge").click()
    win = page.locator("#fcc-vendor-merge")
    expect(win.locator("[data-vm-body][data-vm-state='ready']")).to_have_count(1)
    assert_contrast(win)
    scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(win, min_ratio=100))
    for words in ("Merge manufacturers", "Manufacturer", "Filaments", "Empty spool", "Possible duplicates", "keep",
                  "merge", "editing", "same name", "Sunlu #4", "167 g", "none", "Esc closes"):
        assert words in scored, (words, scored)
    page.keyboard.press("ArrowDown")
    assert_contrast(win)
    win.locator("button.fcc-vm-row").nth(1).hover()
    page.wait_for_timeout(200)
    assert_contrast(win)
    page.mouse.move(0, 0)
    for tone in ("", "warn"):
        page.evaluate("""(t) => { const n = document.querySelector('#fcc-vendor-merge [data-vm-notice]');
            n.hidden = false; n.textContent = 'Merged Sunlu #35 into Sunlu #4: 4 filaments moved, Sunlu #35 deleted.';
            if (t) n.dataset.tone = t; else delete n.dataset.tone; }""", tone)
        assert_contrast(win)
    win.locator("[data-vm-box]").fill("zzz")
    expect(win).to_contain_text("No manufacturer matches")
    assert_contrast(win)
    win.locator("[data-vm-box]").fill("")
    page.wait_for_timeout(800)          # past the double-click shield
    win.locator("button.fcc-vm-row").first.click()
    q = page.locator("#fcc-vendor-merge-confirm")
    expect(q.locator('[data-vmq="yes"]')).to_be_enabled()
    assert_contrast(q)
    scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(q, min_ratio=100))
    # Each line's start: the guard keeps only the start of a long line's text.
    for words in ("Filaments", "Empty spool", "keep", "Sunlu #4", "167 g", "Delete Sunlu #35", "PETG - Green",
                  "Matte", "#160", "External ID", "isn't kept", "Their labels print", "1 of them has no empty",
                  "A merge can't be undone."):
        assert words in scored, (words, scored)
    q.locator('[data-vmq="yes"]').click()
    expect(q.locator("[data-vmq-flash]")).to_contain_text("still holds #162")
    expect(q.locator('[data-vmq="yes"]')).to_be_enabled()
    assert_contrast(q)
    q.locator('[data-vmq="swap"]').hover()
    page.wait_for_timeout(200)
    assert_contrast(q)
    page.keyboard.press("Escape")       # the question
    page.keyboard.press("Escape")       # the window
    expect(win).to_have_count(0)
    page.route("**/api/vendors/35/merge_options", lambda route, request: route.fulfill(
        status=502, content_type="application/json",
        body='{"success": false, "msg": "Couldn\'t read the manufacturers from Spoolman, so the list can\'t be shown. Try again in a moment."}'))
    page.wait_for_timeout(800)
    page.locator("#vendoredit-merge").click()
    expect(win.locator("[data-vm-retry]")).to_be_visible()
    win.locator("[data-vm-retry]").hover()
    page.wait_for_timeout(200)
    assert_contrast(win)
    page.keyboard.press("Escape")
    # The question's plan that failed, its Try again hovered (review round 1, T4).
    page.unroute("**/api/vendors/35/merge_options")
    page.route("**/api/vendors/35/merge_into/4", lambda route, request: route.fulfill(
        status=502, content_type="application/json",
        body='{"success": false, "msg": "Couldn\'t read manufacturer #35 from Spoolman, so nothing was merged. Try again in a moment."}'))
    page.wait_for_timeout(800)
    page.locator("#vendoredit-merge").click()
    expect(win.locator("[data-vm-body][data-vm-state='ready']")).to_have_count(1)
    page.wait_for_timeout(800)
    win.locator("button.fcc-vm-row").first.click()
    expect(q.locator('[data-vmq="retry"]')).to_be_visible()
    q.locator('[data-vmq="retry"]').hover()
    page.wait_for_timeout(200)
    assert_contrast(q)
    assert "Couldn't check the merge" in " ".join(
        o.get("text", "") for o in conftest.contrast_offenders(q, min_ratio=100))
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    # On a phone (the walk's look): each manufacturer's facts are words under its name.
    page.unroute("**/api/vendors/35/merge_into/4")
    page.route("**/api/vendors/35/merge_into/4", lambda route, request: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(plan)))
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(800)
    page.locator("#vendoredit-merge").click()
    expect(win.locator("[data-vm-body][data-vm-state='ready']")).to_have_count(1)
    expect(win.locator(".fcc-vm-pair .fcc-vm-l1 .fcc-vm-f")).to_have_text(
        "42 filaments · 167 g empty spool", use_inner_text=True)
    assert_contrast(win)
    page.wait_for_timeout(800)
    win.locator("button.fcc-vm-row").first.click()
    expect(q.locator('[data-vmq="yes"]')).to_be_enabled()
    assert_contrast(q)
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")


@pytest.mark.usefixtures("require_server")
def test_what_settings_copy_buttons_say_is_readable(page: Page, base_url: str, assert_contrast):
    """Group 71.8: a Copy button in Settings' 🏷️ Label Printers reading "✓ Copied", and the
    words right under what it copied, both ways: copied, and a copy the browser refused. The
    printer is made up and nothing is written. (test_label_copy_says_71.py has how they work,
    and scores the same words with no server.)"""
    import conftest   # local: keeps this file's header out of other branches' merges
    from test_text_size_guard import _read_only, _shown
    _read_only(page, extra_get={"/api/label_printers": {
        "success": True, "server_now": 1000, "helper_files": "aaa",
        "printers": [{"id": "p1", "name": "Garage", "token": "made-up", "made_at": 1, "seen_at": None,
                      "helper_says": "", "pc": "", "files": None, "set_up": "/label-helper/garage",
                      "waits": "added", "by_hand": False, "token_at": 1}]}})
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openConfigModal === 'function'")
    _shown(page, "configModal", "() => window.openConfigModal()")
    card = page.locator("#config-label-printers")
    card.locator('[data-lps-act="hand"]').click()
    assert_contrast(card)       # the note under the line, there until a press
    assert "click the line and press Ctrl+C" in " ".join(o.get("text", "") for o in conftest.contrast_offenders(card, min_ratio=100))
    for refused in (False, True):
        if refused:
            page.evaluate("""() => { Object.defineProperty(window, 'isSecureContext', { configurable: true, value: false });
                document.execCommand = () => false; }""")
        for act in ("copy_line", "copy"):
            card.locator(f'[data-lps-act="{act}"]').click()
            expect(card.locator(f'[data-lps-says="{act}"]')).to_contain_text(
                "Copied." if not refused else "It wasn't copied" if act == "copy_line" else "wouldn't copy it")
        assert_contrast(card)
        scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(card, min_ratio=100))
        for words in (("It wasn't copied", "This browser wouldn't copy it") if refused
                      else ("✓ Copied", "Copied. Paste it in PowerShell", "Copied. Paste it into the helper")):
            assert words in scored, (words, scored)


@pytest.mark.usefixtures("require_server")
def test_the_location_badges_and_their_colors_in_settings_are_readable(page: Page, base_url: str, assert_contrast):
    """Group 71.5: every Type's badge in the Locations list, on the page's own styles, a picked
    color among them, and Settings' 🎨 Location badge colors: its rows, a save that landed, one
    FCC refused and a list it couldn't read again. The answers are made up, nothing is written.
    (test_type_badge_71.py and test_type_badge_colors_page_71.py have how they work, and score
    them with no server.)"""
    import json
    import conftest   # local: keeps this file's header out of other branches' merges
    import locations_db
    from test_text_size_guard import _hide, _read_only, _shown
    types = sorted(locations_db.KNOWN_TYPES) + ["Attic", "Parts Bin"]
    rows = [{"LocationID": f"P-{i}", "Name": f"Place {i}", "Type": t, "Occupancy": "0/1", "Max Spools": "1", "parent_id": None}
            for i, t in enumerate(types)]
    rows[-1]["TypeColor"] = "#c3cad3"
    # FCC's answer always holds this row; the page adds it to one that doesn't.
    rows.insert(0, {"LocationID": "Unassigned", "Name": "Workbench / Unsorted", "Type": "Virtual", "Occupancy": "0 items",
                    "Max Spools": 0, "parent_id": None, "Synthesized": True})
    kinds = [{"kind": "Printer", "types": ["Printer"], "count": 2, "color": None},
             {"kind": "Tool Head", "types": ["Tool Head", "MMU Slot"], "count": 6, "color": None},
             {"kind": "Attic", "types": ["Attic"], "count": 1, "color": "#c3cad3"}]
    read = {"success": True, "kinds": kinds}
    said = {"GET": read, "POST": {"success": True}}
    _read_only(page, extra_get={"/api/locations": rows, "/api/dashboard_pulse": {"locations": rows}})
    page.route("**/api/type_badges", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(said[route.request.method])))
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openConfigModal === 'function'")

    _shown(page, "locMgrModal", "() => window.openLocationsModal()")
    expect(page.locator("#location-table .col-type .badge")).to_have_count(len(rows), timeout=10000)
    table = page.locator("#location-table")
    of_badges = lambda found: [o for o in found if "badge" in str(o.get("className") or "") and o["text"] in types]  # noqa: E731
    assert {o["text"] for o in of_badges(conftest.contrast_offenders(table, min_ratio=100))} == set(types)
    assert of_badges(conftest.contrast_offenders(table)) == []
    _hide(page, "locMgrModal")

    _shown(page, "configModal", "() => window.openConfigModal()")
    card = page.locator("#config-type-colors")
    expect(card.locator('[data-tc-kind="Attic"] [data-tc-reset]')).to_be_visible()
    page.evaluate("() => { HTMLInputElement.prototype.click = () => {}; }")       # the browser's color box stays shut
    pick = """([kind, color]) => { document.querySelector(`#config-type-colors [data-tc-kind="${kind}"] [data-tc-pick]`).click();
        const i = document.querySelector('#config-type-colors [data-tc-input]'); i.value = color;
        ['input', 'change'].forEach((t) => i.dispatchEvent(new Event(t, { bubbles: true }))); }"""
    page.evaluate(pick, ["Printer", "#224466"])
    expect(card.locator('[data-tc-kind="Printer"] [data-tc-said]')).to_have_text("Saved.")
    said["POST"] = {"success": False, "msg": "Couldn't save the color for toolheads: a made-up reason."}
    page.evaluate(pick, ["Tool Head", "#c3cad3"])
    expect(card.locator('[data-tc-kind="Tool Head"] [data-tc-said]')).to_have_text("Not saved.")
    expect(page.locator(".toast-msg").last).to_contain_text("a made-up reason")
    said["GET"] = {"success": False, "msg": "FCC couldn't read the locations file."}
    page.evaluate("() => window.renderTypeColors()")
    expect(card.locator("[data-tc-why]")).to_contain_text("The list shows what FCC said last.")
    page.evaluate(pick, ["Tool Head", "#112233"])
    expect(card.locator('[data-tc-kind="Tool Head"] [data-tc-said]')).to_have_text("Not saved.")
    page.evaluate(pick, ["Printer", "#334455"])
    expect(card.locator('[data-tc-kind="Printer"] [data-tc-said]')).to_have_text("Not saved.")
    said["POST"] = {"success": True}
    page.evaluate(pick, ["Printer", "#445566"])
    expect(card.locator('[data-tc-kind="Printer"] [data-tc-said]')).to_have_text("Saved.")
    assert_contrast(card)
    scored = " ".join(o.get("text", "") for o in conftest.contrast_offenders(card, min_ratio=100))
    for words in ("Each kind of location has its own badge color", "FCC couldn't read the locations file.", "Try again", "2 locations",
                  "Back to the default", "Change color…", "Saved.", "Not saved.",
                  "Unassigned, Unknown and locations only Spoolman has keep their own look."):
        assert words in scored, (words, scored)
