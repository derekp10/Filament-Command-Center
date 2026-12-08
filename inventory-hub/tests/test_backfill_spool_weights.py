"""
Backend API test for /api/backfill_spool_weights/<fid>.

Creates a throwaway filament with spool_weight=250 and two spools under it
(one with spool_weight=0, one with spool_weight=200), hits the backfill
endpoint, and asserts that only the zero-weight spool is rewritten.

Group 68.8: integration-only, since it writes dev's Spoolman, and every record
it makes carries the throwaway prefix, so the sweep finds a killed run's
leftovers. The filament sits on the shared test vendor. The no-inherit case
makes a vendor of its own with no empty weight: it used to set dev's first real
vendor's empty weight to 0 on every plain run (before its `try`, so a failed
create left it at 0), and put it back only when it had one.
"""
from __future__ import annotations

import pytest
import requests

import conftest

pytestmark = pytest.mark.integration


def _spool_comment(label: str) -> str:
    return f"Created by FCC integration test ({conftest._make_test_name(label)})"


@pytest.fixture
def backfill_test_filament(require_spoolman: str):
    """Create a filament with `spool_weight=250` plus two spools (one zero,
    one preset to 200g) so the backfill endpoint has both update + skip cases
    in scope. Local override of the conftest `throwaway_filament` fixture
    because the backfill endpoint needs two controlled-weight spools, not
    just a bare filament.
    """
    spoolman_url = require_spoolman
    vendor_id = conftest._ensure_test_vendor(spoolman_url)
    if vendor_id is None:
        pytest.skip("couldn't find or make the test vendor in Spoolman")

    fil = requests.post(
        f"{spoolman_url}/api/v1/filament",
        json={
            "name": conftest._make_test_name("backfill"),
            "material": "PLA",
            "vendor_id": vendor_id,
            "spool_weight": 250,  # The inheritable value the endpoint should propagate.
            "density": 1.24,
            "diameter": 1.75,
            "color_hex": "FFFFFF",
        },
        timeout=5,
    )
    assert fil.ok, fil.text
    fil_made = fil.json()
    fid = fil_made["id"]

    created_spools = []
    try:
        s_zero = requests.post(
            f"{spoolman_url}/api/v1/spool",
            json={"filament_id": fid, "spool_weight": 0, "used_weight": 0,
                  "comment": _spool_comment("backfill_zero")},
            timeout=5,
        )
        assert s_zero.ok, s_zero.text
        created_spools.append(s_zero.json())

        s_set = requests.post(
            f"{spoolman_url}/api/v1/spool",
            json={"filament_id": fid, "spool_weight": 200, "used_weight": 0,
                  "comment": _spool_comment("backfill_set")},
            timeout=5,
        )
        assert s_set.ok, s_set.text
        created_spools.append(s_set.json())

        yield {
            "fid": fid,
            "zero_sid": created_spools[0]["id"],
            "set_sid": created_spools[1]["id"],
        }
    finally:
        for spool in created_spools:
            conftest._delete_record(spoolman_url, "spool", spool["id"], made=spool)
        conftest._delete_record(spoolman_url, "filament", fid, made=fil_made)


def test_backfill_updates_only_zero_weight_spools(
    require_server: str, dev_spoolman_url: str, backfill_test_filament
):
    api_base_url = require_server
    fid = backfill_test_filament["fid"]
    zero_sid = backfill_test_filament["zero_sid"]
    set_sid = backfill_test_filament["set_sid"]

    resp = requests.post(f"{api_base_url}/api/backfill_spool_weights/{fid}", timeout=10)
    assert resp.ok, resp.text
    body = resp.json()
    assert body.get("success") is True, body
    assert body["target_weight"] == 250
    assert body["source"] == "filament"
    assert body["updated"] == 1, body
    assert body["skipped"] == 1, body
    assert zero_sid in body["updated_ids"]
    assert set_sid not in body["updated_ids"]

    # Verify Spoolman now reports the backfilled weight on the zero spool and
    # leaves the preset one alone.
    after_zero = requests.get(f"{dev_spoolman_url}/api/v1/spool/{zero_sid}", timeout=5).json()
    after_set = requests.get(f"{dev_spoolman_url}/api/v1/spool/{set_sid}", timeout=5).json()
    assert float(after_zero.get("spool_weight") or 0) == 250.0
    assert float(after_set.get("spool_weight") or 0) == 200.0


def test_backfill_rejects_filament_without_inheritable_weight(
    require_server: str, require_spoolman: str
):
    """Neither the filament nor its vendor has an empty weight: a vendor made
    for this test, with none, and deleted after it."""
    api_base_url = require_server
    spoolman_url = require_spoolman
    made = requests.post(
        f"{spoolman_url}/api/v1/vendor",
        json={"name": conftest._make_test_name("backfill_vendor"),
              "comment": "Auto-created by FCC integration tests"},
        timeout=5,
    )
    assert made.ok, made.text
    vendor_made = made.json()
    vendor_id = vendor_made["id"]
    assert made.json().get("empty_spool_weight") is None

    fid = fil_made = None
    try:
        fil = requests.post(
            f"{spoolman_url}/api/v1/filament",
            json={
                "name": conftest._make_test_name("backfill_no_inherit"),
                "material": "PLA",
                "vendor_id": vendor_id,
                "spool_weight": 0,
                "density": 1.24,
                "diameter": 1.75,
                "color_hex": "FFFFFF",
            },
            timeout=5,
        )
        assert fil.ok, fil.text
        fil_made = fil.json()
        fid = fil_made["id"]

        resp = requests.post(f"{api_base_url}/api/backfill_spool_weights/{fid}", timeout=10)
        assert resp.status_code == 400
        body = resp.json()
        assert body.get("success") is False
        assert "inheritable" in (body.get("msg") or "").lower()
    finally:
        if fid is not None:
            conftest._delete_record(spoolman_url, "filament", fid, made=fil_made)
        conftest._delete_record(spoolman_url, "vendor", vendor_id, made=vendor_made)
