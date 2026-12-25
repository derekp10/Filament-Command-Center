"""L316 characterization tests — pins pre-carve behavior of the wizard/vendor/CRUD
write-surface error paths (app.py 546-1364). Generated from the 2026-07-01
coverage audit. Do not weaken these to make a refactor pass.

Surfaces pinned (all host-runnable, no live server / no live Spoolman):
  - POST /api/edit_spool_wizard   — update_spool/update_filament rejection
    branches (LAST_SPOOLMAN_ERROR surfacing), the compute_dirty_extras +
    SYSTEM_MANAGED_EXTRAS guard, and the get_spool-None raw-forward fallthrough.
  - POST /api/create_filament     — success log + Spoolman-rejection 500.
  - PATCH /api/vendors/<vid>      — success (delegation + _format_vendor_edit_log
    activity line), SpoolmanRejection -> 400 with error body, generic 500.
  - POST /api/external/fields/add_choice — delegation + verbatim passthrough.
  - GET  /api/external/search     — {success, source, results} envelope,
    ValueError vs generic-Exception mapping, default source.
  - GET  /api/filaments           — deliberate raw-proxy quirk (extras returned
    JSON-double-encoded, no parse_inbound_data).

Every outbound call is mocked via monkeypatch on app_module.spoolman_api /
app_module.external_parsers / app_module.requests — the point of this file is
a fast offline safety net for the pure-move modularization.
"""
from __future__ import annotations

import os
import sys
from unittest.mock import MagicMock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
import app as app_module  # noqa: E402


# --- shared helpers ---------------------------------------------------------


def _client():
    return app_module.app.test_client()


def _names_free(monkeypatch):
    """PIN UPDATED DELIBERATELY (Group 66.1): a rename reads the vendor list first, to
    refuse a name another vendor has (spoolman_api.read_vendor_list). These pins are
    about the write after it: the list holds only the vendor itself, so the new name is
    free."""
    monkeypatch.setattr(app_module.spoolman_api, "read_vendor_list", lambda: ([{"id": 5, "name": "Old"}], None))


def _capture_logs(monkeypatch):
    """Capture every state.add_log_entry call as (msg, args, kwargs)."""
    calls = []
    monkeypatch.setattr(
        app_module.state, "add_log_entry",
        lambda msg, *a, **k: calls.append((msg, a, k)),
    )
    return calls


class _FakeResp:
    """Minimal stand-in for a requests.Response (only .ok / .json used here)."""

    def __init__(self, ok, payload=None):
        self.ok = ok
        self._payload = payload

    def json(self):
        return self._payload


# ============================================================================
# POST /api/edit_spool_wizard — rejection / guard branches
# ============================================================================


def test_wizard_update_spool_rejection_surfaces_spoolman_error(monkeypatch):
    """update_spool -> None surfaces LAST_SPOOLMAN_ERROR verbatim in BOTH the
    msg ('Failed to update Spool <id>: <body>') and the `error` key, and no
    24.F weight-breakdown log line fires for the failed write."""
    pre = {"id": 42, "archived": False, "initial_weight": 1000,
           "used_weight": 200, "remaining_weight": 800}
    monkeypatch.setattr(app_module.spoolman_api, "get_spool", lambda sid: pre)
    monkeypatch.setattr(app_module.spoolman_api, "update_spool", lambda sid, data: None)
    monkeypatch.setattr(app_module.spoolman_api, "LAST_SPOOLMAN_ERROR",
                        "HTTP 400: Unknown extra field", raising=False)
    calls = _capture_logs(monkeypatch)

    r = _client().post("/api/edit_spool_wizard", json={
        "spool_id": 42,
        "spool_data": {"used_weight": 550},
    })
    body = r.get_json()
    assert body["success"] is False
    assert body["msg"] == "Failed to update Spool 42: HTTP 400: Unknown extra field"
    assert body["error"] == "HTTP 400: Unknown extra field"
    assert [c for c in calls if "Weight updated" in c[0]] == []


def test_wizard_update_spool_rejection_fallback_message(monkeypatch):
    """When LAST_SPOOLMAN_ERROR is unset (None) the rejection branch falls back
    to the generic 'Spoolman rejected the update' text in `error`. Nothing says
    Spoolman refused it, so since Group 66.10 (the check of its review fixes, [7])
    the write may have landed, and since that check's round 2 (F1) `msg` says so
    in the filament half's words."""
    pre = {"id": 42, "archived": False, "used_weight": 200}
    monkeypatch.setattr(app_module.spoolman_api, "get_spool", lambda sid: pre)
    monkeypatch.setattr(app_module.spoolman_api, "update_spool", lambda sid, data: None)
    monkeypatch.setattr(app_module.spoolman_api, "LAST_SPOOLMAN_ERROR", None, raising=False)
    _capture_logs(monkeypatch)

    r = _client().post("/api/edit_spool_wizard", json={
        "spool_id": 42,
        "spool_data": {"used_weight": 550},
    })
    body = r.get_json()
    assert body["success"] is False
    assert body["msg"] == ("FCC couldn't tell whether Spool #42's changes saved: Spoolman's answer "
                           "couldn't be read. Save again to send them again.")
    assert body["may_have_saved"] is True
    assert body["error"] == "Spoolman rejected the update"


def test_wizard_update_filament_rejection_surfaces_spoolman_error(monkeypatch):
    """update_filament -> None returns the filament-flavored rejection in words
    ("Filament #5's changes weren't saved: <refusal_words>", Group 66.9 review round 3),
    with the raw LAST_SPOOLMAN_ERROR under `error`."""
    monkeypatch.setattr(app_module.spoolman_api, "update_filament", lambda fid, data: None)
    monkeypatch.setattr(app_module.spoolman_api, "LAST_SPOOLMAN_ERROR",
                        "HTTP 422: bad density", raising=False)
    _capture_logs(monkeypatch)

    r = _client().post("/api/edit_spool_wizard", json={
        "spool_id": 77,
        "filament_id": 5,
        "filament_data": {"name": "X"},
        # no spool_data -> spool branch skipped entirely
    })
    body = r.get_json()
    assert body["success"] is False
    # PIN UPDATED DELIBERATELY (Group 66.9 review round 3, R3S3 / R3W9): the words a
    # person reads come through refusal_words; the raw text stays in `error`.
    assert body["msg"] == "Filament #5's changes weren't saved: Spoolman refused it: bad density."
    assert body["error"] == "HTTP 422: bad density"
    assert body["filament_may_have_saved"] is False


def test_wizard_spool_committed_before_filament_rejection(monkeypatch):
    """28.B5 FIX — the spool is written FIRST; a subsequent filament rejection
    still returns success:False (the filament failure is real), but the response
    now reports the partial persist honestly: spool_saved:True and a msg that
    says the spool part landed."""
    pre = {"id": 77, "archived": False, "initial_weight": 1000,
           "used_weight": 200, "remaining_weight": 800}
    post = {"id": 77, "archived": False, "initial_weight": 1000,
            "used_weight": 550, "remaining_weight": 450}
    spool_writes = []
    monkeypatch.setattr(app_module.spoolman_api, "get_spool", lambda sid: pre)
    monkeypatch.setattr(
        app_module.spoolman_api, "update_spool",
        lambda sid, data: (spool_writes.append((sid, data)), post)[1])
    monkeypatch.setattr(app_module.spoolman_api, "update_filament", lambda fid, data: None)
    monkeypatch.setattr(app_module.spoolman_api, "LAST_SPOOLMAN_ERROR",
                        "HTTP 422: nope", raising=False)
    _capture_logs(monkeypatch)

    r = _client().post("/api/edit_spool_wizard", json={
        "spool_id": 77,
        "spool_data": {"used_weight": 550},
        "filament_id": 5,
        "filament_data": {"name": "X"},
    })
    body = r.get_json()
    assert len(spool_writes) == 1, "spool write must have been attempted before the filament save"
    assert spool_writes[0][0] == 77
    assert body["success"] is False
    assert body["spool_saved"] is True
    # PIN UPDATED DELIBERATELY (Group 66.9 review round 3, R3S3 / R3W9).
    assert body["msg"] == "Spool saved, but filament #5's changes weren't saved: Spoolman refused it: nope."


def test_wizard_extras_diff_uses_system_managed_guard(monkeypatch):
    """The extras diff funnels through spoolman_api.compute_dirty_extras with
    system_managed=SYSTEM_MANAGED_EXTRAS (the Item-4 fix): a system-managed key
    the JS sends (container_slot) is STRIPPED from the update payload and a
    warning is logged, while a legitimately-dirty sibling extra goes through."""
    original = {"id": 42, "archived": False,
                "extra": {"container_slot": '"XL-1"', "purchase_url": '"old"'}}
    diff_calls = []
    real_diff = app_module.spoolman_api.compute_dirty_extras

    def spy_diff(existing, requested, **kw):
        diff_calls.append((existing, requested, kw))
        return real_diff(existing, requested, **kw)

    sent = {}
    monkeypatch.setattr(app_module.spoolman_api, "get_spool", lambda sid: original)
    monkeypatch.setattr(app_module.spoolman_api, "compute_dirty_extras", spy_diff)
    monkeypatch.setattr(
        app_module.spoolman_api, "update_spool",
        lambda sid, data: sent.update({"sid": sid, "data": data}) or {"id": sid})
    fake_logger = MagicMock()
    monkeypatch.setattr(app_module.state, "logger", fake_logger)
    _capture_logs(monkeypatch)

    r = _client().post("/api/edit_spool_wizard", json={
        "spool_id": 42,
        "spool_data": {"extra": {"container_slot": "XL-9", "purchase_url": "new"}},
    })
    assert r.get_json()["success"] is True
    # The guard frozenset is passed by keyword — the enforcement seam.
    assert len(diff_calls) == 1
    assert diff_calls[0][2] == {
        "system_managed": app_module.spoolman_api.SYSTEM_MANAGED_EXTRAS}
    # Only the non-system-managed dirty extra reaches update_spool.
    assert sent["data"] == {"extra": {"purchase_url": "new"}}
    warn_msgs = [str(c.args[0]) for c in fake_logger.warning.call_args_list]
    assert any("refused to write system-managed extras" in m for m in warn_msgs)


def test_wizard_get_spool_none_fails_closed_no_raw_forward(monkeypatch):
    """27.1 FIX — when the pre-fetch blips (get_spool -> None) the handler now
    FAILS CLOSED: without the original record it can't run the dirty-diff OR
    the SYSTEM_MANAGED strip, so forwarding the raw payload (which carries
    container_slot / physical_source) would reopen the Item-4 slot-clobber
    window. update_spool is NEVER called; the response surfaces the error.

    Group 53 review (r3-3): the error is in words of its own. It used to be
    LAST_SPOOLMAN_ERROR, which get_spool never sets: the "HTTP 503" this test
    puts there, as an earlier write would, was never this read's, and since 53.2
    a refused filament create's text showed as the reason the edit failed."""
    called = []
    monkeypatch.setattr(app_module.spoolman_api, "get_spool", lambda sid: None)
    monkeypatch.setattr(
        app_module.spoolman_api, "update_spool",
        lambda sid, data: called.append((sid, data)) or {"id": sid})
    monkeypatch.setattr(app_module.spoolman_api, "LAST_SPOOLMAN_ERROR",
                        "HTTP 503: Spoolman unavailable", raising=False)
    _capture_logs(monkeypatch)

    payload = {"used_weight": 550,
               "extra": {"container_slot": "XL-9", "purchase_url": "x"}}
    r = _client().post("/api/edit_spool_wizard", json={
        "spool_id": 42,
        "spool_data": payload,
    })
    body = r.get_json()
    assert body["success"] is False
    assert called == []  # raw-payload PATCH refused — no slot-clobber
    words = ("Couldn't read Spool 42 from Spoolman before the edit, so nothing was saved. "
             "Try again in a moment.")
    assert body["error"] == words
    assert body["msg"] == f"Failed to update Spool 42: {words}"
    assert "HTTP 503" not in body["msg"]


def test_wizard_no_dirty_changes_skips_update_spool(monkeypatch):
    """An edit whose fields all equal the current spool produces an empty dirty
    diff — update_spool is never called and the response is still success."""
    original = {"id": 42, "archived": False, "comment": "same", "used_weight": 200}

    def _boom(sid, data):
        raise AssertionError("update_spool must not be called for a no-op edit")

    monkeypatch.setattr(app_module.spoolman_api, "get_spool", lambda sid: original)
    monkeypatch.setattr(app_module.spoolman_api, "update_spool", _boom)
    _capture_logs(monkeypatch)

    r = _client().post("/api/edit_spool_wizard", json={
        "spool_id": 42,
        "spool_data": {"comment": "same"},
    })
    body = r.get_json()
    # `archived_now` since the 2026-10-20 review: the page sets its Archived box from it.
    assert body == {"success": True, "spool_id": 42, "archived_now": False}


# ============================================================================
# POST /api/create_filament
# ============================================================================


def test_create_filament_success_logs_and_returns_filament(monkeypatch):
    """Happy path: create_filament result echoed under `filament`, and a
    SUCCESS/00ff00 Activity-Log entry names the new id + material + name."""
    created = {"id": 7, "material": "PLA", "name": "X"}
    seen = {}
    monkeypatch.setattr(
        app_module.spoolman_api, "create_filament",
        lambda data: seen.update({"data": data}) or created)
    calls = _capture_logs(monkeypatch)

    r = _client().post("/api/create_filament",
                       json={"data": {"material": "PLA", "name": "X"}})
    body = r.get_json()
    assert r.status_code == 200
    assert body["success"] is True
    assert body["filament"] == created
    assert seen["data"] == {"material": "PLA", "name": "X"}
    assert len(calls) == 1
    msg, args, _ = calls[0]
    assert "Filament #7 created (PLA: X)" in msg
    assert args == ("SUCCESS", "00ff00")


def test_create_filament_rejection_surfaces_last_spoolman_error(monkeypatch):
    """28.B4 FIX — create_filament -> None now surfaces LAST_SPOOLMAN_ERROR in
    the msg (matching api_create_vendor and the CLAUDE.md error-surfacing
    convention), still at HTTP 500 and with no SUCCESS log."""
    monkeypatch.setattr(app_module.spoolman_api, "create_filament", lambda data: None)
    monkeypatch.setattr(app_module.spoolman_api, "LAST_SPOOLMAN_ERROR",
                        "HTTP 400: vendor_id unknown", raising=False)
    calls = _capture_logs(monkeypatch)

    r = _client().post("/api/create_filament",
                       json={"data": {"material": "PLA", "name": "X"}})
    body = r.get_json()
    assert r.status_code == 500
    assert body["success"] is False
    # Group 67.5: Spoolman's refusal in words (refusal_words), never its raw answer
    assert body["msg"] == "Couldn't create the filament: Spoolman refused it: vendor_id unknown."
    assert calls == []  # no SUCCESS log on rejection


def test_create_filament_exception_returns_500_with_str(monkeypatch):
    """An exception inside the create maps to HTTP 500, its text in a sentence
    (Group 67.5: it was str(e) alone)."""
    def _boom(data):
        raise RuntimeError("kaput")

    monkeypatch.setattr(app_module.spoolman_api, "create_filament", _boom)
    _capture_logs(monkeypatch)

    r = _client().post("/api/create_filament",
                       json={"data": {"material": "PLA"}})
    assert r.status_code == 500
    body = r.get_json()
    assert body == {"success": False, "msg": "Couldn't create the filament: kaput."}


# ============================================================================
# PATCH /api/vendors/<vid>
# ============================================================================


def test_update_vendor_success_forwards_data_and_logs_diff(monkeypatch):
    """Happy path: the route forwards `data` VERBATIM to update_vendor_or_raise
    (the extra-merge lives inside spoolman_api.update_vendor, not the route),
    returns {success, vendor}, and writes the _format_vendor_edit_log
    before->after line at SUCCESS/00ff00."""
    before = {"id": 5, "name": "Old", "extra": {"website": "a"}}
    updated = {"id": 5, "name": "New", "extra": {"website": "b"}}
    seen = {}
    _names_free(monkeypatch)
    monkeypatch.setattr(app_module.spoolman_api, "get_vendor", lambda vid: before)
    monkeypatch.setattr(
        app_module.spoolman_api, "update_vendor_or_raise",
        lambda vid, data: seen.update({"vid": vid, "data": data}) or updated)
    calls = _capture_logs(monkeypatch)

    payload = {"name": "New", "extra": {"website": "b"}}
    r = _client().patch("/api/vendors/5", json={"data": payload})
    body = r.get_json()
    assert r.status_code == 200
    assert body == {"success": True, "vendor": updated}
    assert seen["vid"] == 5
    assert seen["data"] == payload  # verbatim — no route-level merge
    assert len(calls) == 1
    msg, args, _ = calls[0]
    assert "Vendor #5 edited" in msg
    assert "name: Old → New" in msg
    assert "extra.website: a → b" in msg
    assert args == ("SUCCESS", "00ff00")


def test_update_vendor_delete_sentinel_renders_cleared(monkeypatch):
    """Group 23.4 contract: an extra sent as DELETE_EXTRA_SENTINEL renders as
    '→ (cleared)' in the activity line and the raw token never leaks."""
    before = {"id": 5, "name": "Old", "extra": {"website": "a"}}
    monkeypatch.setattr(app_module.spoolman_api, "get_vendor", lambda vid: before)
    monkeypatch.setattr(app_module.spoolman_api, "update_vendor_or_raise",
                        lambda vid, data: {"id": 5, "name": "Old"})
    calls = _capture_logs(monkeypatch)

    sentinel = app_module.spoolman_api.DELETE_EXTRA_SENTINEL
    r = _client().patch("/api/vendors/5",
                        json={"data": {"extra": {"website": sentinel}}})
    assert r.get_json()["success"] is True
    assert len(calls) == 1
    msg = calls[0][0]
    assert "extra.website: a → (cleared)" in msg
    assert sentinel not in msg


def test_update_vendor_rejection_maps_to_400_with_error_body(monkeypatch):
    """SpoolmanRejection -> HTTP 400 with the rejection body verbatim in msg
    (the modal's 7s-toast source) plus an ERROR/ff4444 activity entry naming
    the vendor id."""
    _names_free(monkeypatch)
    monkeypatch.setattr(app_module.spoolman_api, "get_vendor", lambda vid: {"id": 5, "name": "Old"})

    def _reject(vid, data):
        raise app_module.spoolman_api.SpoolmanRejection("HTTP 400: name must be unique")

    monkeypatch.setattr(app_module.spoolman_api, "update_vendor_or_raise", _reject)
    calls = _capture_logs(monkeypatch)

    r = _client().patch("/api/vendors/5", json={"data": {"name": "Dup"}})
    body = r.get_json()
    assert r.status_code == 400
    assert body == {"success": False, "msg": "HTTP 400: name must be unique"}
    assert len(calls) == 1
    msg, args, _ = calls[0]
    assert "Vendor #5 edit rejected" in msg
    assert "HTTP 400: name must be unique" in msg
    assert args == ("ERROR", "ff4444")


def test_update_vendor_generic_exception_maps_to_500(monkeypatch):
    """A non-SpoolmanRejection exception maps to HTTP 500 with msg == str(e)
    and does NOT write an activity-log entry (only logger.error)."""
    _names_free(monkeypatch)
    monkeypatch.setattr(app_module.spoolman_api, "get_vendor", lambda vid: {"id": 5})

    def _boom(vid, data):
        raise RuntimeError("kaput")

    monkeypatch.setattr(app_module.spoolman_api, "update_vendor_or_raise", _boom)
    calls = _capture_logs(monkeypatch)

    r = _client().patch("/api/vendors/5", json={"data": {"name": "X"}})
    assert r.status_code == 500
    assert r.get_json() == {"success": False, "msg": "kaput"}
    assert calls == []


# ============================================================================
# POST /api/external/fields/add_choice
# ============================================================================


def test_add_choice_delegates_and_passes_result_through(monkeypatch):
    """The route wraps the single new_choice in a LIST for
    update_extra_field_choices and returns the delegate's result dict
    verbatim (extra keys included)."""
    seen = {}
    result = {"success": True, "msg": "Choices updated", "extra_key": 123}
    monkeypatch.setattr(
        app_module.spoolman_api, "update_extra_field_choices",
        lambda entity_type, key, new_choices: seen.update(
            {"args": (entity_type, key, new_choices)}) or result)

    r = _client().post("/api/external/fields/add_choice", json={
        "entity_type": "filament",
        "key": "filament_attributes",
        "new_choice": "Silk",
    })
    assert r.status_code == 200
    assert seen["args"] == ("filament", "filament_attributes", ["Silk"])
    assert r.get_json() == result


def test_add_choice_missing_field_returns_400(monkeypatch):
    """28.B6 FIX — a missing required field is a client validation error → HTTP
    400 (was 200), with the same msg; the schema-write delegate is never called."""
    called = []
    monkeypatch.setattr(
        app_module.spoolman_api, "update_extra_field_choices",
        lambda *a: called.append(a))

    r = _client().post("/api/external/fields/add_choice", json={
        "entity_type": "filament",
        "key": "filament_attributes",
    })
    assert r.status_code == 400
    assert r.get_json() == {"success": False, "msg": "Missing required fields."}
    assert called == []


# ============================================================================
# GET /api/external/search
# ============================================================================


def test_external_search_envelope_and_query_strip(monkeypatch):
    """Happy path pins the {success, source, results} envelope and that the q
    param is .strip()ed before reaching external_parsers.search_external."""
    seen = {}
    results = [{"name": "Galaxy Black", "material": "PLA"}]
    monkeypatch.setattr(
        app_module.external_parsers, "search_external",
        lambda source, query: seen.update({"args": (source, query)}) or results)

    r = _client().get("/api/external/search",
                      query_string={"source": "prusament", "q": "  XYZ  "})
    assert r.status_code == 200
    assert seen["args"] == ("prusament", "XYZ")
    assert r.get_json() == {"success": True, "source": "prusament", "results": results}


def test_external_search_default_source_is_spoolman(monkeypatch):
    """Absent source param defaults to 'spoolman' — both in the delegate call
    and echoed back in the envelope."""
    seen = {}
    monkeypatch.setattr(
        app_module.external_parsers, "search_external",
        lambda source, query: seen.update({"args": (source, query)}) or [])

    r = _client().get("/api/external/search", query_string={"q": "abc"})
    assert seen["args"] == ("spoolman", "abc")
    assert r.get_json() == {"success": True, "source": "spoolman", "results": []}


def test_external_search_unknown_source_valueerror_mapping(monkeypatch):
    """ValueError (unknown source) maps to HTTP 200 {success:False, msg} with
    the exception text VERBATIM (no 'An error occurred' wrapper)."""
    def _unknown(source, query):
        raise ValueError("Unknown external source: bogus")

    monkeypatch.setattr(app_module.external_parsers, "search_external", _unknown)

    r = _client().get("/api/external/search",
                      query_string={"source": "bogus", "q": "x"})
    assert r.status_code == 200
    assert r.get_json() == {"success": False, "msg": "Unknown external source: bogus"}


def test_external_search_generic_exception_mapping(monkeypatch):
    """Any non-ValueError exception maps to the wrapped
    'An error occurred pulling data: <e>' msg (still HTTP 200)."""
    def _boom(source, query):
        raise RuntimeError("upstream 503")

    monkeypatch.setattr(app_module.external_parsers, "search_external", _boom)

    r = _client().get("/api/external/search",
                      query_string={"source": "prusament", "q": "x"})
    assert r.status_code == 200
    body = r.get_json()
    assert body["success"] is False
    assert body["msg"] == "An error occurred pulling data: upstream 503"


# ============================================================================
# GET /api/filaments — deliberate raw-proxy quirk
# ============================================================================


def test_filaments_raw_proxy_preserves_double_encoded_extras(monkeypatch):
    """The proxy returns Spoolman's filament list RAW — extra values stay
    JSON-double-encoded ('"Prusa PLA"' keeps its quotes) because the route
    deliberately bypasses parse_inbound_data; the wizard JS compensates.
    A refactor that 'helpfully' routes this through spoolman_api unwrapping
    would break the wizard's quote-stripping. Also pins the upstream URL."""
    payload = [{
        "id": 1,
        "name": "Test",
        "extra": {"slicer_profile": '"Prusa PLA"', "price_total": "24.99"},
    }]
    seen = {}

    def fake_get(url, timeout=None, **kw):
        seen["url"] = url
        return _FakeResp(True, payload)

    monkeypatch.setattr(app_module.config_loader, "get_api_urls",
                        lambda: ("http://sm.test:9999", "http://fb.test/api"))
    monkeypatch.setattr(app_module.requests, "get", fake_get)

    r = _client().get("/api/filaments")
    assert r.status_code == 200
    body = r.get_json()
    assert seen["url"] == "http://sm.test:9999/api/v1/filament"
    assert body["success"] is True
    assert body["filaments"] == payload
    # The load-bearing quirk: the wrapping quotes survive byte-for-byte.
    assert body["filaments"][0]["extra"]["slicer_profile"] == '"Prusa PLA"'


def test_filaments_fetch_failure_returns_success_false_empty_list(monkeypatch):
    """Both failure modes — requests.get raising AND a non-ok response — map
    to HTTP 200 {'success': False, 'filaments': []} (no error body surfaced)."""
    monkeypatch.setattr(app_module.config_loader, "get_api_urls",
                        lambda: ("http://sm.test:9999", "http://fb.test/api"))

    def _raise(url, timeout=None, **kw):
        raise RuntimeError("connection refused")

    monkeypatch.setattr(app_module.requests, "get", _raise)
    r = _client().get("/api/filaments")
    assert r.status_code == 200
    assert r.get_json() == {"success": False, "filaments": []}

    monkeypatch.setattr(app_module.requests, "get",
                        lambda url, timeout=None, **kw: _FakeResp(False))
    r2 = _client().get("/api/filaments")
    assert r2.status_code == 200
    assert r2.get_json() == {"success": False, "filaments": []}
