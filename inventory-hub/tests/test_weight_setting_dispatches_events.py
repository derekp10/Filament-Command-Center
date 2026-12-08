"""
Regression guard for the "buffer cards don't always update" backlog item.

The buglist asks: every weight-setting code path should fire
`inventory:sync-pulse` (or `inventory:locations-changed`) so dashboard
cards refresh in lockstep. Frontend polling (inv_core.js) catches
backend-only writes eventually, but interactive paths MUST dispatch
synchronously — otherwise the user sees stale data until the next poll.

Two layers of coverage:

1. **Static guard** — grep-based asserts that each known weight-setting
   path still contains its dispatch. If someone refactors one out, this
   test fails loud instead of silently breaking the refresh chain.
2. **E2E spy** — navigates to the dashboard, attaches a CustomEvent spy,
   scans a made-up spool into the page's own buffer (its scan answered in
   the page), and asserts `inventory:buffer-updated` fires when the page adds
   it. Confirms the event system is wired live (not just present in source).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

JS_DIR = Path(__file__).resolve().parents[1] / "static" / "js" / "modules"


def _read(name: str) -> str:
    return (JS_DIR / name).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. Static guard — each weight-setting path dispatches a refresh event
# ---------------------------------------------------------------------------

def test_wizard_save_dispatches_sync_pulse():
    """inv_wizard.js must fire `inventory:sync-pulse` after a save so
    dashboard cards rebind. This is the path the buglist flagged as the
    likely gap for manual-weight-zero saves."""
    src = _read("inv_wizard.js")
    assert re.search(r"dispatchEvent\s*\(\s*new\s+CustomEvent\(\s*['\"]inventory:sync-pulse['\"]", src), \
        "inv_wizard.js lost its inventory:sync-pulse dispatch on wizard save"


def test_weigh_out_dispatches_sync_pulse():
    """inv_weigh_out.js must fire `inventory:sync-pulse` after a manual
    weigh-out so buffer + location cards see the new weight."""
    src = _read("inv_weigh_out.js")
    assert re.search(r"dispatchEvent\s*\(\s*new\s+CustomEvent\(\s*['\"]inventory:sync-pulse['\"]", src), \
        "inv_weigh_out.js lost its inventory:sync-pulse dispatch on weigh save"


def test_force_location_override_dispatches_sync_pulse():
    """inv_details.js Force Location override writes to Spoolman then
    must fire sync-pulse so the dashboard reflects the new location."""
    src = _read("inv_details.js")
    assert re.search(r"dispatchEvent\s*\(\s*new\s+CustomEvent\(\s*['\"]inventory:sync-pulse['\"]", src), \
        "inv_details.js lost its inventory:sync-pulse dispatch on force-location save"


def test_quickswap_dispatches_locations_changed():
    """Quick-Swap rewires a spool's location; inv_quickswap.js must fire
    `inventory:locations-changed` so the location manager + dashboard
    repaint without waiting for the polling loop."""
    src = _read("inv_quickswap.js")
    assert re.search(r"dispatchEvent\s*\(\s*new\s+CustomEvent\(\s*['\"]inventory:locations-changed['\"]", src), \
        "inv_quickswap.js lost its inventory:locations-changed dispatch on swap"


def test_cmd_buffer_assign_dispatches_locations_changed():
    """inv_cmd.js context-assign path must fire locations-changed after
    a move — this is the bulk-buffer-to-location path at smart_move."""
    src = _read("inv_cmd.js")
    assert re.search(r"dispatchEvent\s*\(\s*new\s+CustomEvent\(\s*['\"]inventory:locations-changed['\"]", src), \
        "inv_cmd.js lost its inventory:locations-changed dispatch on smart_move"


def test_core_polling_dispatches_sync_pulse():
    """inv_core.js's poll loop is the safety net for backend-only writes
    (filabridge auto-deduct, auto-archive). It MUST keep dispatching
    sync-pulse on each poll — otherwise nothing refreshes the UI after
    a usage event."""
    src = _read("inv_core.js")
    assert re.search(r"dispatchEvent\s*\(\s*new\s+CustomEvent\(\s*['\"]inventory:sync-pulse['\"]", src), \
        "inv_core.js polling loop lost its sync-pulse dispatch"


def test_buffer_assign_dispatches_buffer_updated():
    """Scan → buffer updates must fire `inventory:buffer-updated` so the
    Quick-Swap/Location Manager overlays see newly-held spools. Matching
    dispatchers in inv_cmd.js."""
    src = _read("inv_cmd.js")
    assert re.search(r"dispatchEvent\s*\(\s*new\s+CustomEvent\(\s*['\"]inventory:buffer-updated['\"]", src), \
        "inv_cmd.js lost its inventory:buffer-updated dispatch"


# ---------------------------------------------------------------------------
# 2. E2E spy — confirm buffer-updated actually fires on a live scan
# ---------------------------------------------------------------------------

# A made-up spool, as the route answers a spool scan (routes_scan.py's spool branch).
_SPOOL = 868072
_SPOOL_ANSWER = {
    "type": "spool", "id": _SPOOL, "display": "Test Spool", "color": "ff0000",
    "color_direction": "longitudinal", "remaining_weight": 500.0, "details": {},
    "archived": False, "location": "", "is_ghost": False, "slot": "", "deployed_to": None,
    "label_already_verified": False,
}


@pytest.mark.usefixtures("require_server")
def test_scan_fires_buffer_updated_event(page, base_url):
    """Live end-to-end check: a spool scan the page adds to its buffer fires
    `inventory:buffer-updated` there. Group 68.7: the page owns its buffer and
    its scan of a made-up spool is answered in the page, so nothing reaches
    dev. Before, the test emptied dev's shared buffer, read dev's whole spool
    list for an id, and passed on the heartbeat's own sync-pulse whatever the
    scan did (an `ID:` scan hasn't put a spool in the server's buffer for a
    long time: the page adds it, then saves its buffer)."""
    import conftest
    held = conftest.own_the_buffer(page, [])

    def answer(route):
        try:
            sent = str((route.request.post_data_json or {}).get("text", ""))
        except ValueError:
            sent = ""
        if sent == f"ID:{_SPOOL}":
            route.fulfill(status=200, content_type="application/json", body=json.dumps(_SPOOL_ANSWER))
        else:
            route.fallback()
    page.route("**/api/identify_scan", answer)
    # The buffer's live refresh would ask dev for the made-up spool.
    page.route("**/api/spools/refresh", lambda route: route.fulfill(
        status=200, content_type="application/json", body="{}"))
    page.goto(base_url)
    page.wait_for_function("() => typeof window.processScan === 'function' && Array.isArray(state?.heldSpools)",
                           timeout=15_000)

    # Install a counter — each fire bumps window.__ev_count.
    page.evaluate(
        """() => {
            window.__ev_count = { 'inventory:buffer-updated': 0 };
            document.addEventListener('inventory:buffer-updated', () => {
                window.__ev_count['inventory:buffer-updated']++;
            });
        }"""
    )
    page.evaluate("(text) => window.processScan(text, 'test')", f"ID:{_SPOOL}")
    page.wait_for_function("() => window.__ev_count['inventory:buffer-updated'] > 0", timeout=10_000)
    assert page.evaluate("() => state.heldSpools.map(s => s.id)") == [_SPOOL]
    # The page saved its buffer, with the spool, to its own endpoint.
    for _ in range(50):
        if [s.get("id") for s in held["buffer"]] == [_SPOOL]:
            break
        page.wait_for_timeout(100)
    assert [s.get("id") for s in held["buffer"]] == [_SPOOL], held["buffer"]
