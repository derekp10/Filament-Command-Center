"""L316 characterization tests — pins pre-carve behavior of the
/api/identify_scan audit-branch family (CMD:AUDIT activation, active-session
delegation, spool-branch ghost payload) and the /api/manage_contents
non-active-print branches (app.py 2296-3115). Generated from the 2026-07-01
coverage audit. Do not weaken these to make a refactor pass.

Everything here is host-runnable and offline: logic.resolve_scan is exercised
for real (its CMD:/ID:/LOC: prefix branches make no outbound calls) and every
Spoolman / logic side-effect surface is patched. Audit state is module-global
(state.AUDIT_SESSION), so an autouse fixture resets it around every test to
avoid poisoning other files in a shared sweep — the same idiom used by
tests/test_audit_session_endpoint.py and tests/test_audit_auto_park_unknown.py.
"""
from __future__ import annotations

import os
import sys
import time
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import state  # noqa: E402


@pytest.fixture
def client():
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


@pytest.fixture(autouse=True)
def _isolated_audit_session():
    """AUDIT_SESSION is a module-global dict mutated in place by the routes
    under test. Reset to the canonical inactive state before AND after each
    test so (a) a poisoned session from another file can't skew us and
    (b) we never leave an active session behind for the rest of the sweep."""
    state.reset_audit()
    yield
    state.reset_audit()


# ---------------------------------------------------------------------------
# 1. /api/identify_scan — CMD:AUDIT activation.
# ---------------------------------------------------------------------------

# PIN UPDATED DELIBERATELY (Group 58, 2026-11-02): every audit answer that was
# {'cmd':'clear'} is now AUDIT_SCAN, on which the page does nothing. 'clear' raised
# "Clear entire Buffer?" behind the audit panel whenever a spool was buffered, and
# that hidden prompt ate every later scan, a scanned Done included.
AUDIT_SCAN = {"type": "command", "cmd": "audit_scan"}


def test_cmd_audit_activates_session_and_answers_audit_scan(client):
    """CMD:AUDIT flips AUDIT_SESSION.active on, stamps the idle-watchdog
    timestamp, logs the two kickoff Activity-Log lines, and answers the
    scanner with AUDIT_SCAN.
    A pure-move that drops the timestamp stamp would break the 30-min
    idle-timeout watchdog with nothing else going red."""
    before = time.time()
    with patch.object(app_module.state, "add_log_entry") as log:
        r = client.post("/api/identify_scan",
                        json={"text": "CMD:AUDIT", "source": "barcode"})
    after = time.time()

    assert r.status_code == 200
    assert r.get_json() == AUDIT_SCAN
    assert state.AUDIT_SESSION["active"] is True
    ts = state.AUDIT_SESSION["last_activity_ts"]
    assert before <= ts <= after, f"watchdog ts not stamped fresh: {ts}"

    # Exactly two kickoff log lines, in order, with the pinned category/color.
    assert log.call_count == 2
    first_args = log.call_args_list[0][0]
    assert "AUDIT MODE STARTED" in first_args[0]
    assert first_args[1] == "INFO"
    assert first_args[2] == "ff00ff"
    second_args = log.call_args_list[1][0]
    # PIN UPDATED DELIBERATELY (L298 Phase 4, 2026-08-02): the line now states
    # the idle window. An audit that silently vanishes after 30 min reads as a
    # broken app rather than a timeout, so both the panel and the log say so —
    # and the minutes are derived from AUDIT_IDLE_TIMEOUT_SECONDS, never
    # hard-coded, so this assertion follows the constant.
    assert second_args[0] == (
        "Scan a Location label to begin checking. (Clears itself after "
        f"{state.AUDIT_IDLE_TIMEOUT_SECONDS // 60} min idle.)")


def test_cmd_audit_during_active_session_is_noop_preserves_state(client):
    """27.5 FIX — the CMD:AUDIT branch now checks for an active session FIRST:
    re-scanning CMD:AUDIT mid-audit no longer silently reset_audit()s and wipes
    in-progress scanned/expected/rogue state. It's a no-op that refreshes the
    idle watchdog and logs an 'is running already' info line; the user ends the
    audit explicitly via CMD:CANCEL/CMD:DONE. process_audit_scan is NOT called
    (no delegation) and the response is AUDIT_SCAN."""
    state.AUDIT_SESSION.update({
        "active": True,
        "location_id": "LR-MDB-1",
        "expected_items": [101, 102],
        "scanned_items": [101],
        "rogue_items": [999],
        "last_activity_ts": time.time() - 999.0,
    })
    before = time.time()
    with patch.object(app_module.state, "add_log_entry") as log, \
         patch.object(app_module.logic, "process_audit_scan") as pas:
        r = client.post("/api/identify_scan",
                        json={"text": "CMD:AUDIT", "source": "barcode"})

    assert r.get_json() == AUDIT_SCAN
    pas.assert_not_called()  # no-op, not delegation
    sess = state.AUDIT_SESSION
    assert sess["active"] is True
    assert sess["location_id"] == "LR-MDB-1"       # preserved
    assert sess["expected_items"] == [101, 102]     # preserved
    assert sess["scanned_items"] == [101]           # preserved
    assert sess["rogue_items"] == [999]             # preserved
    assert sess["last_activity_ts"] >= before       # watchdog refreshed
    assert any("An audit is running already" in c[0][0] for c in log.call_args_list)


# ---------------------------------------------------------------------------
# 2. /api/identify_scan — active-session delegation (pre-empts normal dispatch).
# ---------------------------------------------------------------------------

def test_active_audit_hijacks_spool_scan_and_refreshes_watchdog(client):
    """With an active audit session, an ID:<n> scan must be handed to
    logic.process_audit_scan and must NOT reach the normal spool branch. The
    route also refreshes last_activity_ts BEFORE delegating; when the handler
    reports an error the route now surfaces it (28.C2) rather than answering as a
    scan it took. An audit REFUSED this scan, so no label check runs: a real label
    read runs one only once the audit has taken the spool (Group 58.2, the next
    test)."""
    stale = time.time() - 999.0
    state.AUDIT_SESSION.update({
        "active": True,
        "location_id": "LR-MDB-1",
        "expected_items": [10],
        "scanned_items": [],
        "rogue_items": [],
        "last_activity_ts": stale,
    })
    before = time.time()
    with patch.object(app_module.logic, "process_audit_scan",
                      return_value={"status": "error", "msg": "not allowed"}) as pas, \
         patch.object(app_module.spoolman_api, "get_spool") as gs, \
         patch.object(app_module.spoolman_api, "update_spool") as us:
        r = client.post("/api/identify_scan",
                        json={"text": "ID:10", "source": "barcode"})
    after = time.time()

    # 28.C2 FIX — the audit handler's error status is now propagated to the
    # scanner UI as a renderable {'type':'error'} payload (the frontend toasts
    # it) instead of being discarded behind a bare command answer.
    assert r.get_json() == {"type": "error", "msg": "not allowed"}
    # PIN UPDATED DELIBERATELY (Derek, 2026-11-03, Group 58 H S2): the route also says how
    # the scan found its spool (routes_scan._audit_find_how): None for a real label read.
    pas.assert_called_once_with({"type": "spool", "id": 10}, how=None)
    gs.assert_not_called()   # normal spool branch never ran
    us.assert_not_called()   # label-verify write never ran
    ts = state.AUDIT_SESSION["last_activity_ts"]
    assert ts > stale and before <= ts <= after, "watchdog ts not refreshed"


def test_active_audit_runs_the_label_check_once_it_has_taken_the_spool(client):
    """Group 58.2: the success path of the test above. The audit still gets the scan
    first, in the same call (plus `how`, Group 58 H S2), then a real label read of a spool with
    no status is confirmed: the same full-extras write as outside an audit. The rules
    around it are tests/test_audit_no_label_58.py, on the real write functions."""
    state.AUDIT_SESSION.update({
        "active": True,
        "location_id": "LR-MDB-1",
        "expected_items": [10],
        "scanned_items": [],
        "rogue_items": [],
        "last_activity_ts": time.time(),
    })
    with patch.object(app_module.logic, "process_audit_scan",
                      return_value={"status": "success"}) as pas, \
         patch.object(app_module.spoolman_api, "get_spool_answer",
                      return_value=({"id": 10, "extra": {"container_slot": "2"}}, True)) as read, \
         patch.object(app_module.spoolman_api, "update_spool", return_value={"id": 10}) as us, \
         patch.object(app_module.state, "add_log_entry") as log:
        r = client.post("/api/identify_scan",
                        json={"text": "ID:10", "source": "barcode"})

    assert r.get_json() == AUDIT_SCAN
    # PIN UPDATED DELIBERATELY (Group 58 H S2): `how` None, a real label read.
    pas.assert_called_once_with({"type": "spool", "id": 10}, how=None)
    read.assert_called_once_with(10)
    us.assert_called_once_with(10, {"extra": {"container_slot": "2", "needs_label_print": False}})
    log.assert_called_once_with("✔️ Spool #10 Label Verified", "SUCCESS", "00ff00")
    assert state.AUDIT_SESSION["found_by"] == {"10": "label"}


def test_active_audit_hijacks_location_scan(client):
    """LOC:<id> during an active audit is delegated to process_audit_scan;
    the normal location branch (contents lookup + '🔎' log) must not run."""
    state.AUDIT_SESSION.update({
        "active": True,
        "last_activity_ts": time.time(),
    })
    with patch.object(app_module.logic, "process_audit_scan",
                      return_value={"status": "success"}) as pas, \
         patch.object(app_module.spoolman_api,
                      "get_spools_at_location_detailed") as gl:
        r = client.post("/api/identify_scan",
                        json={"text": "LOC:LR-MDB-1", "source": "barcode"})

    assert r.get_json() == AUDIT_SCAN
    # PIN UPDATED DELIBERATELY (Group 58 H S2): the route says how every scan found a
    # spool; a location scan reads no label, and its `how` goes unused.
    pas.assert_called_once_with({"type": "location", "id": "LR-MDB-1"}, how="")
    gl.assert_not_called()


def test_inactive_audit_location_scan_uses_normal_branch(client):
    """Control for the hijack tests: with NO active audit session, the same
    LOC: scan flows to the normal location branch and returns the pinned
    {'type':'location', 'id', 'display', 'contents'} shape. The branch reads
    strictly since the Group 42 review (a Spoolman blip read as "empty"; a
    failed read now adds `contents_error`, test_review_fixes_42.py)."""
    with patch.object(app_module.logic, "process_audit_scan") as pas, \
         patch.object(app_module.spoolman_api, "get_spools_at_location_detailed_strict",
                      return_value=[]) as gl, \
         patch.object(app_module.state, "add_log_entry") as log:
        r = client.post("/api/identify_scan",
                        json={"text": "LOC:LR-MDB-1", "source": "barcode"})

    pas.assert_not_called()
    gl.assert_called_once_with("LR-MDB-1")
    assert r.get_json() == {
        "type": "location",
        "id": "LR-MDB-1",
        "display": "LOC: LR-MDB-1",
        "contents": [],
    }
    assert any("0 item(s)" in c[0][0] for c in log.call_args_list)


def test_cmd_cancel_during_audit_ends_session_cleanly(client):
    """Deactivation path: CMD:CANCEL while active routes through the audit
    delegation into the REAL process_audit_scan, which emits the Audit
    Report + 'Audit Mode Ended.' log lines and reset_audit()s. The route's
    pre-delegation timestamp refresh is deliberately ordered BEFORE the
    handler so the reset wins — final last_activity_ts is back to 0.0.
    PIN UPDATED DELIBERATELY (Group 58): the answer that ended the audit says
    so (`audit_ended`), so the page can tell its own end from anyone else's."""
    state.AUDIT_SESSION.update({
        "active": True,
        "audit_id": "boot-7",
        "location_id": "LR-MDB-1",
        "expected_items": [],
        "scanned_items": [],
        "rogue_items": [],
        "last_activity_ts": time.time(),
    })
    log_calls = []
    with patch.object(app_module.state, "add_log_entry",
                      side_effect=lambda *a, **k: log_calls.append(a)), \
         patch.object(app_module.spoolman_api, "get_spool") as gs, \
         patch.object(app_module.spoolman_api, "update_spool") as us:
        r = client.post("/api/identify_scan",
                        json={"text": "CMD:CANCEL", "source": "barcode"})

    assert r.get_json() == {**AUDIT_SCAN, "audit_ended": {"id": "boot-7", "why": "cancel"}}
    assert state.AUDIT_SESSION["active"] is False
    assert state.AUDIT_SESSION["last_activity_ts"] == 0.0
    assert any("Audit Report" in c[0] for c in log_calls)
    assert any("Audit Mode Ended." in c[0] for c in log_calls)
    # Cancel with nothing missing/rogue makes no Spoolman writes.
    gs.assert_not_called()
    us.assert_not_called()


# ---------------------------------------------------------------------------
# 3. /api/identify_scan — spool-branch ghost payload.
# ---------------------------------------------------------------------------

GHOST_SPOOL = {
    "id": 9,
    "location": "XL-1",
    "extra": {
        "physical_source": '"PM-DB-XL-L"',      # JSON-wrapped, as stored
        "physical_source_slot": '"3"',
    },
    "remaining_weight": 500,
}

DISPLAY_INFO = {
    "text": "PLA Galaxy",
    "color": "#ff0000",
    "slot": "1",
    "details": {"brand": "Prusament"},
}


def test_spool_scan_ghost_payload_full_shape(client):
    """Ghost computation: quote-stripped extra.physical_source differing from
    the live location (case-insensitive) flips is_ghost, swaps `location` to
    the physical source, exposes the live location as `deployed_to`, and
    lets extra.physical_source_slot OVERRIDE the display slot. Keyboard
    source skips the label-verify write entirely. Exact response-dict pin."""
    with patch.object(app_module.spoolman_api, "get_spool",
                      return_value=dict(GHOST_SPOOL)) as gs, \
         patch.object(app_module.spoolman_api, "format_spool_display",
                      return_value=dict(DISPLAY_INFO)), \
         patch.object(app_module.spoolman_api, "update_spool") as us:
        r = client.post("/api/identify_scan",
                        json={"text": "ID:9", "source": "keyboard"})

    gs.assert_called_once_with(9)
    us.assert_not_called()  # keyboard source never flips needs_label_print
    assert r.get_json() == {
        "type": "spool",
        "id": 9,
        "display": "PLA Galaxy",
        "color": "#ff0000",
        "color_direction": "longitudinal",   # default when info omits it
        "remaining_weight": 500,
        "details": {"brand": "Prusament"},
        "archived": False,
        "location": "PM-DB-XL-L",            # quote-stripped physical source
        "is_ghost": True,
        "slot": "3",                          # ghost slot overrides display '1'
        "deployed_to": "XL-1",                # live location moved here
        "label_already_verified": False,
    }


def test_spool_scan_non_ghost_when_location_matches_source_case_insensitive(client):
    """location == physical_source compared case-insensitively → NOT a ghost:
    `location` stays the RAW stored location string (no canonicalization),
    deployed_to is None, and the slot comes from format_spool_display even
    though a physical_source_slot extra is present."""
    spool = {
        "id": 9,
        "location": "pm-db-xl-l",             # lower-case on purpose
        "extra": {
            "physical_source": '"PM-DB-XL-L"',
            "physical_source_slot": '"4"',
        },
        "remaining_weight": 250,
        "archived": True,
    }
    with patch.object(app_module.spoolman_api, "get_spool", return_value=spool), \
         patch.object(app_module.spoolman_api, "format_spool_display",
                      return_value=dict(DISPLAY_INFO)):
        r = client.post("/api/identify_scan",
                        json={"text": "ID:9", "source": "keyboard"})

    assert r.get_json() == {
        "type": "spool",
        "id": 9,
        "display": "PLA Galaxy",
        "color": "#ff0000",
        "color_direction": "longitudinal",
        "remaining_weight": 250,
        "details": {"brand": "Prusament"},
        "archived": True,
        "location": "pm-db-xl-l",             # raw casing preserved
        "is_ghost": False,
        "slot": "1",                           # from display info, not the extra
        "deployed_to": None,
        "label_already_verified": False,
    }


def test_spool_scan_ghost_without_slot_extra_keeps_display_slot(client):
    """Ghost with NO physical_source_slot extra: is_ghost still flips, but
    final_slot falls back to the format_spool_display slot."""
    spool = {
        "id": 9,
        "location": "XL-1",
        "extra": {"physical_source": '"PM-DB-XL-L"'},
        "remaining_weight": 500,
    }
    with patch.object(app_module.spoolman_api, "get_spool", return_value=spool), \
         patch.object(app_module.spoolman_api, "format_spool_display",
                      return_value=dict(DISPLAY_INFO)):
        r = client.post("/api/identify_scan",
                        json={"text": "ID:9", "source": "keyboard"})
    body = r.get_json()
    assert body["is_ghost"] is True
    assert body["location"] == "PM-DB-XL-L"
    assert body["deployed_to"] == "XL-1"
    assert body["slot"] == "1"


def test_spool_scan_unknown_spool_returns_error_payload(client):
    """27.10 FIX — get_spool → None (deleted/unknown id) now returns a
    renderable scan-failure payload {'type':'error','msg':...} (the frontend
    toasts res.type=='error') plus a WARNING Activity-Log line, instead of
    falling through to the bare, unrenderable {'type':'spool','id':N}."""
    with patch.object(app_module.spoolman_api, "get_spool", return_value=None), \
         patch.object(app_module.spoolman_api, "format_spool_display") as fsd, \
         patch.object(app_module.state, "add_log_entry") as log:
        r = client.post("/api/identify_scan",
                        json={"text": "ID:424242", "source": "keyboard"})
    fsd.assert_not_called()
    assert r.get_json() == {"type": "error", "msg": "Spool #424242 not found"}
    assert any("not found" in c[0][0] for c in log.call_args_list)


def test_filament_scan_unknown_filament_returns_error_payload(client):
    """27.10 FIX (filament side) — get_filament → None returns the same
    renderable {'type':'error'} scan-failure payload + WARNING log rather than
    the bare {'type':'filament','id':N} the UI would try to open as real."""
    with patch.object(app_module.spoolman_api, "get_filament", return_value=None), \
         patch.object(app_module.state, "add_log_entry") as log:
        r = client.post("/api/identify_scan",
                        json={"text": "FIL:99999", "source": "keyboard"})
    assert r.get_json() == {"type": "error", "msg": "Filament #99999 not found"}
    assert any("not found" in c[0][0] for c in log.call_args_list)


# ---------------------------------------------------------------------------
# 4. /api/manage_contents — remove-action result mapping.
# ---------------------------------------------------------------------------

def test_remove_legacy_require_confirm_string_translated_to_json(client):
    """perform_smart_eject's legacy 'REQUIRE_CONFIRM' string return is
    translated to a {success:false, require_confirm:true} JSON with the
    unassign prompt. Also pins the default kwargs the route forwards
    (confirmed=False, confirm_active_print=False).
    Group 39.6 flipped the text on purpose: it was "Spool is already in a room.
    Confirm true unassign to nowhere?", which a toolhead spool got as well; it
    now names the spool and where it is."""
    rows = [{"LocationID": "CR", "Type": "Room", "Max Spools": "0"}]
    with patch.object(app_module.logic, "perform_smart_eject",
                      return_value="REQUIRE_CONFIRM") as eject, \
         patch.object(app_module.spoolman_api, "get_spool",
                      return_value={"id": 55, "location": "CR", "extra": {}}), \
         patch.object(app_module.locations_db, "load_locations_list", return_value=rows), \
         patch.object(app_module.locations_db, "get_active_printer_map", return_value={}):
        r = client.post("/api/manage_contents",
                        json={"action": "remove", "spool_id": "55"})
    assert r.get_json() == {
        "success": False,
        "require_confirm": True,
        "confirm_types": ["unassign"],
        "msg": "#55 is loose in CR with no saved home. Unassign it?",
    }
    eject.assert_called_once_with(
        55, confirmed_unassign=False, confirm_active_print=False, report={})


def test_remove_true_maps_to_success_and_confirmed_flag_passthrough(client):
    """perform_smart_eject → True maps to {success: true} plus the spool id and
    whatever the eject put in `report` (Group 42.5a: where it went, which box
    let go; this mock fills nothing); the caller's `confirmed` flag rides
    through as confirmed_unassign."""
    with patch.object(app_module.logic, "perform_smart_eject",
                      return_value=True) as eject:
        r = client.post("/api/manage_contents", json={
            "action": "remove", "spool_id": "55", "confirmed": True,
        })
    assert r.get_json() == {"success": True, "spool_id": 55}
    eject.assert_called_once_with(
        55, confirmed_unassign=True, confirm_active_print=False, report={})


NOT_MOVED = "#55 may not have moved: Spoolman refused it or didn't answer. Check where it is, then try again."


@pytest.mark.parametrize("eject_result", [False, None])
def test_remove_falsy_result_says_it_may_not_have_moved(client, eject_result):
    """Any falsy non-string eject result (False or None): refused, or its answer
    was lost, so the words claim neither. RED before: "DB Update Failed"."""
    with patch.object(app_module.logic, "perform_smart_eject",
                      return_value=eject_result):
        r = client.post("/api/manage_contents",
                        json={"action": "remove", "spool_id": "55"})
    assert r.get_json() == {"success": False, "msg": NOT_MOVED}


def test_remove_non_numeric_spool_input_is_spool_not_found(client):
    """remove (unlike add) does NOT run resolve_scan — a prefixed scan code
    like 'ID:55' fails isdigit() and dead-ends at 'Spool not found'."""
    with patch.object(app_module.logic, "perform_smart_eject") as eject:
        r = client.post("/api/manage_contents",
                        json={"action": "remove", "spool_id": "ID:55"})
    assert r.get_json() == {"success": False, "msg": "Spool not found"}
    eject.assert_not_called()


# ---------------------------------------------------------------------------
# 5. /api/manage_contents — add-action result mapping.
# ---------------------------------------------------------------------------

def test_add_resolve_error_message_passes_through(client):
    """resolve_scan → {'type':'error'} short-circuits before any move; the
    resolver's msg is surfaced verbatim."""
    with patch.object(app_module.logic, "resolve_scan",
                      return_value={"type": "error", "msg": "boom"}), \
         patch.object(app_module.logic, "perform_smart_move") as mv:
        r = client.post("/api/manage_contents", json={
            "action": "add", "location": "LR-MDB-1", "spool_id": "garbage",
        })
    assert r.get_json() == {"success": False, "msg": "boom"}
    mv.assert_not_called()


@pytest.mark.parametrize("resolution", [
    None,                                   # resolver came up empty
    {"type": "location", "id": "LR-MDB-1"},  # resolved, but not to a spool
])
def test_add_non_spool_resolution_is_spool_not_found(client, resolution):
    """A None or non-spool/non-error resolution leaves spool_id unset and
    dead-ends at the generic 'Spool not found' guard."""
    with patch.object(app_module.logic, "resolve_scan",
                      return_value=resolution), \
         patch.object(app_module.logic, "perform_smart_move") as mv:
        r = client.post("/api/manage_contents", json={
            "action": "add", "location": "LR-MDB-1", "spool_id": "whatever",
        })
    assert r.get_json() == {"success": False, "msg": "Spool not found"}
    mv.assert_not_called()


def test_add_without_spool_input_is_spool_not_found(client):
    """Missing spool_id: resolve_scan is never even called."""
    with patch.object(app_module.logic, "resolve_scan") as rs:
        r = client.post("/api/manage_contents",
                        json={"action": "add", "location": "LR-MDB-1"})
    assert r.get_json() == {"success": False, "msg": "Spool not found"}
    rs.assert_not_called()


def test_add_returns_perform_smart_move_result_verbatim(client):
    """Happy path: the perform_smart_move dict is jsonify'd UNCHANGED (no
    success-key normalization), the location is strip().upper()
    canonicalized, and slot/origin/confirm flags pass through."""
    sentinel = {"status": "success", "moved": [7], "auto_deployed_to": "XL-1"}
    with patch.object(app_module.logic, "resolve_scan",
                      return_value={"type": "spool", "id": 7}) as rs, \
         patch.object(app_module.logic, "perform_smart_move",
                      return_value=sentinel) as mv:
        r = client.post("/api/manage_contents", json={
            "action": "add",
            "location": " lr-mdb-1 ",
            "spool_id": "ID:7",
            "slot": "2",
            "origin": "buffer",
        })
    assert r.get_json() == sentinel
    rs.assert_called_once_with("ID:7")
    args, kwargs = mv.call_args
    assert args == ("LR-MDB-1", [7])
    # Group 40.0c: plus "Just store it" (auto_deploy) and the confirmed fed heads;
    # 40.0e: plus the slot an earlier answer picked (kept only while free).
    assert kwargs == {
        "target_slot": "2",
        "origin": "buffer",
        "auto_deploy": True,
        "confirm_active_print": [],
        "confirmed_fed_heads": [],
        "picked_slot": None,
        # Group 40.3: the feed a replay's question named (None: no check).
        "expected_feed": None,
        # Group 40.3 review: heads the page saw printing (none here).
        "seen_printing": [],
        # Swap option C: the grid's Swap (`swap: true`); not a Swap here.
        "swap_out": False,
        # Group 40.5: the Printer picker's "came from" answer (none here: the
        # engine's silent 13.6 rule).
        "record_source": None,
        # Group 51.6 / 51.7: what the screen showed on the head and in the
        # Swap / Overwrite slot (None: no check).
        "expected_residents": None,
        "expected_occupant": None,
    }


# ---------------------------------------------------------------------------
# 6. /api/manage_contents — clear_location mapping.
# ---------------------------------------------------------------------------

def test_clear_location_ejects_unslotted_and_surfaces_slotted_survivors(client):
    """27.6 FIX — clear_location still skips ghosts (documented ALEX FIX) AND
    still does NOT auto-eject slotted spools (loaded into a toolhead/MMU —
    ejecting them on a bulk clear would unassign a live feed), but it no longer
    reports a bare success: the slotted survivors are surfaced in the response
    (ejected[] + skipped_slotted[] + msg) and a WARNING Activity-Log line names
    them. Only unslotted spools ('' / 'None' / missing) get perform_smart_eject,
    each with confirm_active_print=True (bulk clear bypasses per-spool prompts)."""
    contents = [
        {"id": 1, "is_ghost": True, "slot": ""},   # ghost → skipped (not surfaced)
        {"id": 2, "slot": "2"},                     # slotted → kept + surfaced
        {"id": 3, "slot": ""},                      # empty slot → ejected
        {"id": 4, "slot": "None"},                  # 'None' string → ejected
        {"id": 5},                                  # no slot key → ejected
    ]
    # Group 41.2: the strict reader, and an eject answer that really is True
    # (a MagicMock answer now counts as failed, as any non-True result does).
    with patch.object(app_module.spoolman_api, "get_spools_at_location_detailed_strict",
                      return_value=contents) as gl, \
         patch.object(app_module.locations_db, "load_locations_list",
                      return_value=[{"LocationID": "LR-MDB-1", "Type": "Dryer Box", "Max Spools": "4"}]), \
         patch.object(app_module.locations_db, "get_active_printer_map", return_value={}), \
         patch.object(app_module.logic, "_active_print_info_for_location",
                      return_value=None) as ap, \
         patch.object(app_module.logic, "perform_smart_eject", return_value=True) as eject, \
         patch.object(app_module.state, "add_log_entry") as log:
        r = client.post("/api/manage_contents", json={
            "action": "clear_location", "location": "lr-mdb-1",
        })

    body = r.get_json()
    assert body["success"] is True
    assert body["ejected"] == [3, 4, 5]
    assert body["skipped_slotted"] == [2]          # slotted survivor surfaced
    assert "left in place" in body["msg"]
    gl.assert_called_once_with("LR-MDB-1")   # strip().upper() canonicalized
    ap.assert_called_once_with("LR-MDB-1")
    ejected = [c[0][0] for c in eject.call_args_list]
    assert ejected == [3, 4, 5]
    for c in eject.call_args_list:
        assert c[1] == {"confirmed_unassign": False, "confirm_active_print": True}
    assert any("in a slot left in place" in c[0][0]
               for c in log.call_args_list)


def test_clear_location_confirm_flag_skips_active_print_probe(client):
    """confirm_active_print=True bypasses the pre-flight printer probe
    entirely (it is not merely ignored — never called)."""
    with patch.object(app_module.spoolman_api, "get_spools_at_location_detailed_strict",
                      return_value=[{"id": 3, "slot": "", "location": "XL-1"}]), \
         patch.object(app_module.locations_db, "load_locations_list",
                      return_value=[{"LocationID": "XL-1", "Type": "Tool Head", "Max Spools": "1"}]), \
         patch.object(app_module.locations_db, "get_active_printer_map",
                      return_value={"XL-1": {"printer_name": "XL", "position": 0}}), \
         patch.object(app_module.logic, "_active_print_info_for_location") as ap, \
         patch.object(app_module.logic, "perform_smart_eject", return_value=True) as eject:
        r = client.post("/api/manage_contents", json={
            "action": "clear_location", "location": "XL-1",
            "confirm_active_print": True,
        })
    body = r.get_json()
    assert body["success"] is True and body["ejected"] == [3], body
    ap.assert_not_called()
    eject.assert_called_once_with(3, confirmed_unassign=False, confirm_active_print=True)


# ---------------------------------------------------------------------------
# 7. /api/manage_contents — force_unassign + unknown-action mapping.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("result,expected", [
    (True, {"success": True}),
    (False, {"success": False, "msg": NOT_MOVED}),
    (None, {"success": False, "msg": NOT_MOVED}),
])
def test_force_unassign_truthiness_mapping(client, result, expected):
    """force_unassign maps any truthy result to success and any falsy one to
    the words that it may not have moved (no Spoolman error surfaced)."""
    with patch.object(app_module.logic, "perform_force_unassign",
                      return_value=result) as fu:
        r = client.post("/api/manage_contents",
                        json={"action": "force_unassign", "spool_id": "55"})
    assert r.get_json() == expected
    fu.assert_called_once_with(55, confirm_active_print=False)


def test_unknown_action_returns_unknown_action_msg(client):
    """28.C1 FIX — an unrecognized action is rejected up front with an accurate
    'Unknown action: <action>' message instead of dead-ending at the misleading
    'Spool not found' guard (nothing was looked up)."""
    r = client.post("/api/manage_contents",
                    json={"action": "frobnicate", "spool_id": "55"})
    assert r.get_json() == {"success": False, "msg": "Unknown action: frobnicate"}
