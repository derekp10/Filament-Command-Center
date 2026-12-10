"""
API-path E2E test for Phase 1 slot-QR assignment: the opt-in happy path.

It moves a real spool, so it runs only when EXPLICIT_SPOOL_FOR_ASSIGNMENT_TEST
is set (a throwaway spool the user approves for real movement). The server reads
its own buffer to choose what a slot scan loads, so the test means dev's shared
buffer (`shared_buffer`): it seeds it with the spool and puts back what it held.

Group 68.7: the four guard cases that were here (no buffer, a bad target, a bad
slot, the clear endpoint) emptied dev's buffer and wrote ERROR lines to dev's
Activity Log on every run. The same route runs offline in
tests/test_assignment_logic.py (no buffer, bad Type, missing target, slot
range, the clear endpoint), which pins what they pinned.
"""
from __future__ import annotations

import os

import pytest


@pytest.mark.skipif(
    not os.environ.get("EXPLICIT_SPOOL_FOR_ASSIGNMENT_TEST"),
    reason="Happy-path test moves a real spool; set EXPLICIT_SPOOL_FOR_ASSIGNMENT_TEST=<spool_id> to enable.",
)
@pytest.mark.shared_buffer
@pytest.mark.usefixtures("require_server")
def test_slot_scan_happy_path_moves_real_spool(api_base_url):
    """Opt-in test that actually moves a real spool. User must set the env var.

    Group 40.0c: the scan is posted the way a current page sends it, with
    `confirmed_fed_heads` (a request without it is told to reload whenever the
    slot's head runs a spool from elsewhere). When the slot's head does run one,
    the server asks first; a happy-path test never confirms loading over a live
    spool, so it skips, naming that spool."""
    import requests
    spool_id = int(os.environ["EXPLICIT_SPOOL_FOR_ASSIGNMENT_TEST"])
    target = os.environ.get("EXPLICIT_TARGET_FOR_ASSIGNMENT_TEST", "LR-MDB-1")
    target_slot = os.environ.get("EXPLICIT_SLOT_FOR_ASSIGNMENT_TEST", "1")

    before = requests.get(f"{api_base_url}/api/state/buffer", timeout=5)
    before.raise_for_status()
    kept = before.json()
    try:
        # Seed the server's buffer with the spool.
        r = requests.post(
            f"{api_base_url}/api/state/buffer",
            json={"buffer": [{"id": spool_id, "display": "test", "color": "ffffff"}]},
            timeout=5,
        )
        assert r.ok

        r = requests.post(f"{api_base_url}/api/identify_scan",
                          json={"text": f"LOC:{target}:SLOT:{target_slot}", "source": "test",
                                "confirmed_fed_heads": []}, timeout=10)
        r.raise_for_status()
        result = r.json()
        if result.get("action") == "assignment_requires_confirm" and result.get("confirm_type") == "head_fed":
            fed = (result.get("fed_heads") or [{}])[0]
            pytest.skip(f"{fed.get('toolhead')} runs #{(fed.get('resident') or {}).get('id')} from elsewhere; "
                        f"the slot scan asks first (40.0c), and this test won't load over a live spool")
        assert result["action"] in ("assignment_done", "assignment_partial")
        assert result["moved"] == spool_id
    finally:
        requests.post(f"{api_base_url}/api/state/buffer", json={"buffer": kept}, timeout=5)
