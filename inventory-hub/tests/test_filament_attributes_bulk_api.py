"""L58 — Filament Attributes manager endpoints.

Integration tests against the running dev container. Each test snapshots the
target filament's attribute list and restores it on teardown, and (since
2026-08-05) operates on a scratch filament this module creates and deletes
itself rather than on whatever real record sorts first.

⚠️ OPT-IN ONLY — this module is `pytest.mark.integration` (2026-08-05).
Every test here exercises `remove_choice` / `sweep_unused`, and those endpoints
perform a schema force_reset followed by a restore of EVERY attribute-bearing
filament (150+ records). When one of those restores fails, that filament's
attributes are **permanently lost**, and the failure is reported only as a
count — the record id is never logged, so there is no way to tell what went.

Observed live on 2026-08-05: across a handful of runs the attribute-bearing
population fell 155 -> 153 -> 152 -> 151, and two real filaments ("Transition
Spool", "Blue (Azure Blue)") were emptied. This module carried NO integration
marker, so it ran on every routine sweep with the container up — meaning
ordinary verification runs were quietly destroying real inventory.

Gating it here stops the bleeding; the underlying endpoint bug is filed in
Feature-Buglist.md and is the real fix. Do not remove this marker until that
lands.
"""
from __future__ import annotations

import json
import os
import time

import pytest
import requests
from requests.exceptions import (
    ConnectionError as ReqConnectionError,
    ConnectTimeout,
    ReadTimeout,
)

# Group 32.2 — transport-level errors that a bounded retry rides out. NOT HTTP
# status errors (those are real responses and must never be retried away).
_TRANSPORT_ERRORS = (ReadTimeout, ConnectTimeout, ReqConnectionError)

# DOUBLE opt-in — see the module docstring.
#
# `pytest.mark.integration` alone is NOT sufficient and it was a mistake to
# claim it "stops the bleeding": Derek's pre-release sweep is exactly
# `RUN_INTEGRATION=1`, and under that flag these tests run and drive
# remove_choice/sweep_unused across the FULL real filament set — the same
# force_reset that destroyed 26 filaments' attributes. `sweep_unused
# {force:true}` with no subset also deletes every currently-untagged choice
# from the real schema, including one Derek added but hasn't tagged yet.
#
# So until the endpoint is fixed, these need a second, deliberate switch that no
# routine sweep sets. Run them with:
#     FCC_ALLOW_DESTRUCTIVE_ATTR_TESTS=1 RUN_INTEGRATION=1 pytest tests/test_filament_attributes_bulk_api.py
#
# ⚠️ Also still outstanding (filed): two tests here
# (`test_bulk_set_preserves_sibling_extras`, `test_sweep_preserves_sibling_extras`)
# still pick a REAL filament rather than the module's scratch record — only 4 of
# the 11 were converted. Fix those before relaxing this gate.
_DESTRUCTIVE_OPT_IN = os.environ.get(
    "FCC_ALLOW_DESTRUCTIVE_ATTR_TESTS", "").lower() in ("1", "true", "yes")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not _DESTRUCTIVE_OPT_IN,
        reason=(
            "destructive: exercises the remove_choice/sweep_unused force_reset "
            "that can PERMANENTLY destroy real filaments' extras (26 lost in dev "
            "before this was found). Set FCC_ALLOW_DESTRUCTIVE_ATTR_TESTS=1 to run."
        ),
    ),
]


def _req(method, url, *, attempts=4, backoff=0.75, **kwargs):
    """`requests` call with a bounded retry on TRANSPORT-level errors only.

    Under the saturated `RUN_INTEGRATION=1` sweep the dev container + Spoolman
    can blow a tight read timeout even though the request itself is fine — the
    two `test_bulk_set_*` flakes. This rides out that transient load WITHOUT
    masking a genuine slowdown: each attempt still enforces a real timeout, and
    after `attempts` the last error is re-raised (a consistently-slow server
    still fails the test). A 15 s floor per attempt gives a very tight caller
    value headroom under load; fast responses (e.g. a 400) return immediately
    regardless. Poll-not-fixed-sleep, per the conftest `require_server` idiom.
    """
    if kwargs.get("timeout") is not None:
        kwargs["timeout"] = max(kwargs["timeout"], 15)
    last = None
    for i in range(max(1, attempts)):
        try:
            return requests.request(method, url, **kwargs)
        except _TRANSPORT_ERRORS as e:
            last = e
            if i < attempts - 1:
                time.sleep(backoff * (i + 1))
    assert last is not None  # the loop always runs ≥1 attempt, so last is set
    raise last


# Group 68's review, Y5: it carries the throwaway prefix, so the test-record sweep
# (conftest, Group 68.8) deletes one a killed run left. It was "__fcc_attr_test__",
# which no sweep matched.
SCRATCH_FILAMENT_NAME = "__fcc_test_attr_scratch__"


@pytest.fixture(scope="module")
def scratch_filament(api_base_url):
    """A filament this module OWNS, so it never mutates real inventory.

    The old `_pick_target` grabbed "the first non-archived filament" from the
    report — in practice a real one Derek uses (#55 "Green") — and rewrote its
    `filament_attributes`. Combined with the silent-no-op `_restore` (see
    below), that quietly accumulated every choice onto a record the user cares
    about, over months.

    Fixing `_restore` stops the accumulation, but targeting a stranger's data at
    all is the deeper flaw: a crash between mutate and teardown still leaves
    real inventory drifted. So the module now creates its own record through the
    app's public API and hard-deletes it afterwards (module scope keeps that to
    one create/delete for the whole file).

    Reused rather than recreated if a previous run died before teardown — the
    name is a fixed sentinel precisely so leftovers are recognisable and
    self-healing instead of piling up.
    """
    existing = None
    r = _req("get", f"{api_base_url}/api/filament_attributes/report", timeout=10)
    if r.ok and r.json().get("success"):
        existing = next(
            (f for f in r.json()["filaments"]
             if str(f.get("name", "")) == SCRATCH_FILAMENT_NAME),
            None,
        )

    # Group 38.10 — ADOPT means own it. `created_id` used to be set only on the
    # create branch, so an interrupted run left the scratch filament in dev
    # Spoolman permanently: the next run adopted it, skipped teardown for the
    # same reason, and re-leaked it forever. The fixture is self-healing by name
    # but was never self-CLEANING. Deleting an adopted record is safe — the name
    # is namespaced to this module and nothing else may create it.
    created_id = None
    if existing is not None:
        fid = existing["id"]
        created_id = fid
    else:
        c = _req(
            "post",
            f"{api_base_url}/api/create_filament",
            json={"data": {
                "name": SCRATCH_FILAMENT_NAME,
                "material": "PLA",
                "color_hex": "AABBCC",
                "weight": 1000,
                "spool_weight": 250,
                "density": 1.24,
                "diameter": 1.75,
            }},
            timeout=15,
        )
        if not (c.ok and (c.json() or {}).get("success")):
            pytest.skip(f"could not create scratch filament: {c.status_code} {c.text[:200]}")
        fid = ((c.json() or {}).get("filament") or {}).get("id")
        assert fid is not None, f"create_filament returned no id: {c.text[:200]}"
        created_id = fid

    yield fid

    if created_id is not None:
        # Cascade-delete (it has no spools, but the endpoint handles both).
        # Best-effort: a teardown that raises would mask the test's own result,
        # and a leftover scratch record is now recoverable by the next run's
        # adopt-then-delete path above.
        try:
            _req("delete", f"{api_base_url}/api/filament/{created_id}", timeout=15)
        except Exception:
            pass


def _pick_target(api_base_url: str, fid: int):
    """Return (filament_row, choices) for the module's own scratch filament.

    Kept as a helper with the same shape as before so the call sites read the
    same; the difference is WHICH filament it hands back — ours, not the first
    one that happens to sort to the top of the user's real inventory.
    """
    r = _req("get", f"{api_base_url}/api/filament_attributes/report", timeout=10)
    assert r.ok, r.text
    body = r.json()
    assert body.get("success"), body
    fil = next((f for f in body["filaments"] if f["id"] == fid), None)
    assert fil is not None, f"scratch filament #{fid} missing from the report"
    return fil, body.get("choices", [])


def _snapshot_attrs(api_base_url: str, fid: int):
    r = _req("get", f"{api_base_url}/api/filaments/{fid}", timeout=5)
    if not r.ok:
        # fall back to the report — same shape, just slower
        r2 = _req("get", f"{api_base_url}/api/filament_attributes/report", timeout=10)
        body = r2.json()
        fil = next((f for f in body["filaments"] if f["id"] == fid), None)
        assert fil is not None
        return list(fil["attributes"])
    body = r.json() or {}
    # /api/filaments/<id> returns {success: true, data: {...filament...}}
    fil = body.get("data") if isinstance(body.get("data"), dict) else body
    extras = (fil or {}).get("extra") or {}
    raw = extras.get("filament_attributes")
    if raw is None or raw == "":
        return []
    if isinstance(raw, list):
        return [str(x) for x in raw]
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(x) for x in parsed]
    except Exception:
        pass
    return [str(raw)]


def _restore(api_base_url: str, fid: int, original):
    """Restore the filament's attribute list to its original snapshot, and
    PROVE it happened.

    ⚠️ This used to be a silent no-op, and it corrupted real dev inventory for
    months. It POSTed `{"id":…, "field": "extra.filament_attributes", "value":…}`
    — but /api/update_filament accepts exactly ONE contract, `{id, data}`, and
    has no field/value branch at all. So `payload.get('data')` was empty and the
    endpoint answered `{"success": false, "msg": "No fields to update."}`
    WITHOUT EVER LOOKING AT THE VALUE. It failed identically for every value,
    not just an empty list.

    Nothing checked the response, so each run kept the one attribute it had
    added. That is how filament #55 silently accumulated all 28 choices while
    every other filament had <= 2 — a 14x outlier sitting exactly on this
    module's target, which then wedged the suite permanently ("no candidate
    choice available") with no way to recover on its own.

    Two changes make that impossible to repeat: send the shape the endpoint
    actually accepts, and ASSERT the record really came back to the snapshot.
    A restore that silently does nothing is now a loud test failure.
    """
    r = _req(
        "post",
        f"{api_base_url}/api/update_filament",
        json={"id": fid, "data": {"extra": {
            "filament_attributes": json.dumps(original)}}},
        timeout=10,
    )
    assert r.ok, f"restore HTTP {r.status_code}: {r.text[:300]}"
    body = r.json()
    assert body.get("success"), (
        f"restore of filament #{fid} was REJECTED: {body}. Left drifted — do not "
        "ignore this, it is how dev inventory got corrupted before."
    )
    after = _snapshot_attrs(api_base_url, fid)
    assert sorted(after) == sorted(original), (
        f"restore of filament #{fid} reported success but did NOT take: "
        f"{sorted(after)} != {sorted(original)}"
    )


@pytest.mark.usefixtures("require_server")
def test_report_shape(api_base_url):
    """Report returns choices, filaments, counts in the documented shape."""
    r = requests.get(f"{api_base_url}/api/filament_attributes/report", timeout=10)
    assert r.ok, r.text
    body = r.json()
    assert body.get("success") is True
    assert isinstance(body.get("choices"), list)
    assert isinstance(body.get("filaments"), list)
    assert isinstance(body.get("counts"), dict)
    # counts keys must be a subset of choices.
    extra_keys = set(body["counts"].keys()) - set(body["choices"])
    assert not extra_keys, f"counts has keys not in choices: {extra_keys}"
    # Every filament entry has the documented keys.
    if body["filaments"]:
        f = body["filaments"][0]
        for key in ("id", "name", "material", "vendor", "color_hex", "archived", "attributes"):
            assert key in f, f"filament entry missing key: {key}"


@pytest.mark.usefixtures("require_server")
def test_bulk_set_add_then_remove(api_base_url, scratch_filament):
    """Bulk-add a choice, verify it lands, then bulk-remove and verify
    the list is back to the original."""
    target, choices = _pick_target(api_base_url, scratch_filament)
    fid = target["id"]
    original = _snapshot_attrs(api_base_url, fid)
    # Pick a choice that the filament does NOT currently have so add is
    # a real change, not a no-op. "Basic" is almost always in the dev
    # choice set; fall back to the first available choice if not.
    candidate = next((c for c in choices if c not in original), None)
    assert candidate, "no candidate choice available — every choice already on target"

    try:
        r = _req(
            "post",
            f"{api_base_url}/api/filament_attributes/bulk_set",
            json={"filament_ids": [fid], "add": [candidate]},
            timeout=10,
        )
        assert r.ok, r.text
        body = r.json()
        assert body.get("success") is True, body
        assert body.get("updated") == 1, body
        assert body.get("unchanged") == 0
        assert not body.get("errors"), body["errors"]
        after_add = _snapshot_attrs(api_base_url, fid)
        assert candidate in after_add, after_add

        # Idempotent re-add → unchanged.
        r2 = _req(
            "post",
            f"{api_base_url}/api/filament_attributes/bulk_set",
            json={"filament_ids": [fid], "add": [candidate]},
            timeout=10,
        )
        body2 = r2.json()
        assert body2.get("updated") == 0
        assert body2.get("unchanged") == 1

        # Remove brings it back out.
        r3 = _req(
            "post",
            f"{api_base_url}/api/filament_attributes/bulk_set",
            json={"filament_ids": [fid], "remove": [candidate]},
            timeout=10,
        )
        body3 = r3.json()
        assert body3.get("updated") == 1
        after_remove = _snapshot_attrs(api_base_url, fid)
        assert candidate not in after_remove
        # And we're back to where we started.
        assert sorted(after_remove) == sorted(original)
    finally:
        _restore(api_base_url, fid, original)


@pytest.mark.usefixtures("require_server")
def test_bulk_set_validates_payload(api_base_url, scratch_filament):
    """Empty filament_ids or empty add+remove → 400 with a useful message."""
    r1 = _req(
        "post",
        f"{api_base_url}/api/filament_attributes/bulk_set",
        json={"filament_ids": [], "add": ["x"]},
        timeout=5,
    )
    assert r1.status_code == 400
    assert "filament_ids" in r1.json().get("msg", "").lower()

    target, _ = _pick_target(api_base_url, scratch_filament)
    r2 = _req(
        "post",
        f"{api_base_url}/api/filament_attributes/bulk_set",
        json={"filament_ids": [target["id"]]},
        timeout=5,
    )
    assert r2.status_code == 400


@pytest.mark.usefixtures("require_server")
def test_add_choice_then_remove_unused_round_trips(api_base_url):
    """Schema-level add + remove on an unused test choice — verifies the
    DELETE+POST recreate path lands the new choices array without
    corrupting siblings. Test choice name is deliberately distinctive
    so a leftover from a crashed test is easy to spot + manually clean."""
    test_choice = "L58_TEST_unused_choice"
    # Be safe: if a prior run left it, remove first.
    r0 = requests.get(f"{api_base_url}/api/filament_attributes/report", timeout=10).json()
    if test_choice in r0.get("choices", []):
        requests.post(
            f"{api_base_url}/api/filament_attributes/remove_choice",
            json={"choice": test_choice, "force": True, "purge": True}, timeout=120,
        )
    try:
        r_add = requests.post(
            f"{api_base_url}/api/filament_attributes/add_choice",
            json={"choice": test_choice}, timeout=10,
        )
        assert r_add.ok and r_add.json().get("success"), r_add.text
        report = requests.get(f"{api_base_url}/api/filament_attributes/report", timeout=10).json()
        assert test_choice in report["choices"]
        assert report["counts"].get(test_choice, 0) == 0

        # Unused choice → remove should succeed without needing force.
        r_rm = requests.post(
            f"{api_base_url}/api/filament_attributes/remove_choice",
            json={"choice": test_choice, "purge": True}, timeout=120,
        )
        body = r_rm.json()
        assert body.get("success") is True, body
        assert body.get("stripped") == 0
        # Sanity: every filament that previously had attrs still has them.
        report_after = requests.get(f"{api_base_url}/api/filament_attributes/report", timeout=10).json()
        assert test_choice not in report_after["choices"]
        # Total non-empty attribute lists should match (the test choice
        # was unused, so stripping it cannot have changed any count).
        for c, n in report["counts"].items():
            if c == test_choice:
                continue
            assert report_after["counts"].get(c, 0) == n, (
                f"sibling choice {c!r} count drifted: {n} → {report_after['counts'].get(c, 0)}"
            )
    finally:
        # Make absolutely sure the test choice is gone even on failure.
        rr = requests.get(f"{api_base_url}/api/filament_attributes/report", timeout=10).json()
        if test_choice in rr.get("choices", []) + rr.get("hidden_choices", []):
            requests.post(
                f"{api_base_url}/api/filament_attributes/remove_choice",
                json={"choice": test_choice, "force": True, "purge": True}, timeout=120,
            )


@pytest.mark.usefixtures("require_server")
def test_remove_choice_in_use_requires_force(api_base_url, scratch_filament):
    """Remove without `force` on an in-use choice → 200 with
    success=false, needs_confirm=true, usage_count>0. The schema is
    NOT modified — the next report still shows the choice."""
    test_choice = "L58_TEST_in_use_choice"
    target, _ = _pick_target(api_base_url, scratch_filament)
    fid = target["id"]
    original = _snapshot_attrs(api_base_url, fid)
    # Add the choice + tag the target filament with it.
    requests.post(
        f"{api_base_url}/api/filament_attributes/add_choice",
        json={"choice": test_choice}, timeout=10,
    )
    requests.post(
        f"{api_base_url}/api/filament_attributes/bulk_set",
        json={"filament_ids": [fid], "add": [test_choice]}, timeout=10,
    )
    try:
        r = requests.post(
            f"{api_base_url}/api/filament_attributes/remove_choice",
            json={"choice": test_choice, "purge": True}, timeout=120,
        )
        body = r.json()
        assert body.get("success") is False
        assert body.get("needs_confirm") is True
        assert body.get("usage_count") == 1
        # Choice still present in the schema.
        rep = requests.get(f"{api_base_url}/api/filament_attributes/report", timeout=10).json()
        assert test_choice in rep["choices"]
        assert test_choice in _snapshot_attrs(api_base_url, fid)

        # Re-send with force → succeeds, strips the tag, removes the choice.
        r2 = requests.post(
            f"{api_base_url}/api/filament_attributes/remove_choice",
            json={"choice": test_choice, "force": True, "purge": True}, timeout=120,
        )
        body2 = r2.json()
        assert body2.get("success") is True
        assert body2.get("stripped") == 1
        rep2 = requests.get(f"{api_base_url}/api/filament_attributes/report", timeout=10).json()
        assert test_choice not in rep2["choices"]
        assert test_choice not in _snapshot_attrs(api_base_url, fid)
    finally:
        _restore(api_base_url, fid, original)
        rr = requests.get(f"{api_base_url}/api/filament_attributes/report", timeout=10).json()
        if test_choice in rr.get("choices", []) + rr.get("hidden_choices", []):
            requests.post(
                f"{api_base_url}/api/filament_attributes/remove_choice",
                json={"choice": test_choice, "force": True, "purge": True}, timeout=120,
            )


@pytest.mark.usefixtures("require_server")
def test_sweep_unused_preview_then_commit(api_base_url):
    """Sweep unused choices is the user-triggered replacement for the
    boot-time auto-promote that was drained 2026-05-20. Two-step round-
    trip: preview (no force) returns the list, commit (force=true)
    actually removes them via DELETE+POST recreate."""
    test_choice = "L58_TEST_sweep_choice"
    # Make sure our test choice is present but unused.
    rep0 = requests.get(f"{api_base_url}/api/filament_attributes/report", timeout=10).json()
    if test_choice not in rep0["choices"]:
        requests.post(
            f"{api_base_url}/api/filament_attributes/add_choice",
            json={"choice": test_choice}, timeout=10,
        )
    # Sanity: usage must be zero for the test to mean anything.
    rep_pre = requests.get(f"{api_base_url}/api/filament_attributes/report", timeout=10).json()
    assert rep_pre["counts"].get(test_choice, 0) == 0
    pre_choice_count = len(rep_pre["choices"])

    try:
        # Preview — no force.
        r_prev = requests.post(
            f"{api_base_url}/api/filament_attributes/sweep_unused",
            json={}, timeout=120,
        )
        body_prev = r_prev.json()
        assert body_prev.get("success") is True, body_prev
        assert test_choice in body_prev.get("unused", []), body_prev
        # Schema is NOT modified by the preview call.
        rep_mid = requests.get(f"{api_base_url}/api/filament_attributes/report", timeout=10).json()
        assert test_choice in rep_mid["choices"]
        unused_to_sweep = body_prev["unused"]

        # Commit.
        r_commit = requests.post(
            f"{api_base_url}/api/filament_attributes/sweep_unused",
            json={"force": True}, timeout=30,
        )
        body_commit = r_commit.json()
        assert body_commit.get("success") is True, body_commit
        assert test_choice in body_commit.get("removed", [])
        # Choice count drops by exactly the number swept.
        rep_after = requests.get(f"{api_base_url}/api/filament_attributes/report", timeout=10).json()
        assert test_choice not in rep_after["choices"]
        assert len(rep_after["choices"]) == pre_choice_count - len(unused_to_sweep), (
            f"choice count should drop by {len(unused_to_sweep)}: "
            f"{pre_choice_count} → {len(rep_after['choices'])}"
        )
        # In-use choices survived.
        for c in rep_pre["choices"]:
            if rep_pre["counts"].get(c, 0) > 0:
                assert c in rep_after["choices"], f"in-use choice {c!r} was incorrectly swept"
    finally:
        # If somehow it's still around, clean up.
        rr = requests.get(f"{api_base_url}/api/filament_attributes/report", timeout=10).json()
        if test_choice in rr.get("choices", []) + rr.get("hidden_choices", []):
            requests.post(
                f"{api_base_url}/api/filament_attributes/remove_choice",
                json={"choice": test_choice, "force": True, "purge": True}, timeout=120,
            )


@pytest.mark.usefixtures("require_server")
def test_sweep_unused_respects_choices_subset(api_base_url):
    """The styled sweep overlay lets the user uncheck individual tags
    to keep them. UI sends `choices: [subset]` — server must intersect
    with the freshly-computed unused list (so a stale UI can't ask us
    to sweep a now-tagged choice) and remove ONLY the selected subset."""
    keep = "L58_TEST_sweep_subset_KEEP"
    nuke = "L58_TEST_sweep_subset_NUKE"
    try:
        for c in (keep, nuke):
            requests.post(f"{api_base_url}/api/filament_attributes/add_choice",
                          json={"choice": c}, timeout=10)
        # Preview confirms both are unused.
        prev = requests.post(f"{api_base_url}/api/filament_attributes/sweep_unused",
                             json={}, timeout=30).json()
        assert keep in prev["unused"]
        assert nuke in prev["unused"]

        # Commit with `choices: [nuke]` — only nuke should be removed.
        r = requests.post(f"{api_base_url}/api/filament_attributes/sweep_unused",
                          json={"force": True, "choices": [nuke]}, timeout=120)
        body = r.json()
        assert body.get("success") is True
        assert body.get("removed") == [nuke], body
        rep = requests.get(f"{api_base_url}/api/filament_attributes/report",
                           timeout=10).json()
        assert keep in rep["choices"], "kept tag should survive subset sweep"
        assert nuke not in rep["choices"], "selected tag should be swept"

        # Bonus: stale-client guard — passing a choice that's NOT unused
        # (or doesn't exist) is silently filtered out, not honored.
        r2 = requests.post(f"{api_base_url}/api/filament_attributes/sweep_unused",
                           json={"force": True, "choices": ["nonexistent_choice"]},
                           timeout=30).json()
        assert r2.get("success") is True
        assert r2.get("removed") == [], r2
    finally:
        for c in (keep, nuke):
            rr = requests.get(f"{api_base_url}/api/filament_attributes/report",
                              timeout=10).json()
            if c in rr.get("choices", []) + rr.get("hidden_choices", []):
                requests.post(f"{api_base_url}/api/filament_attributes/remove_choice",
                              json={"choice": c, "force": True, "purge": True}, timeout=120)


@pytest.mark.usefixtures("require_server")
def test_sweep_unused_preserves_in_use_choices(api_base_url, scratch_filament):
    """A choice with usage > 0 must NOT appear in the unused preview,
    even alongside other zero-usage choices that are being swept. Catches
    a snapshot-vs-current-state bug in the usage computation."""
    test_choice = "L58_TEST_sweep_in_use"
    target, _ = _pick_target(api_base_url, scratch_filament)
    fid = target["id"]
    original = _snapshot_attrs(api_base_url, fid)
    requests.post(
        f"{api_base_url}/api/filament_attributes/add_choice",
        json={"choice": test_choice}, timeout=10,
    )
    requests.post(
        f"{api_base_url}/api/filament_attributes/bulk_set",
        json={"filament_ids": [fid], "add": [test_choice]}, timeout=10,
    )
    try:
        r = requests.post(
            f"{api_base_url}/api/filament_attributes/sweep_unused",
            json={}, timeout=120,
        )
        body = r.json()
        assert body.get("success") is True
        assert test_choice not in body.get("unused", []), (
            f"in-use choice {test_choice!r} should NOT be in sweep list"
        )
    finally:
        _restore(api_base_url, fid, original)
        rr = requests.get(f"{api_base_url}/api/filament_attributes/report", timeout=10).json()
        if test_choice in rr.get("choices", []) + rr.get("hidden_choices", []):
            requests.post(
                f"{api_base_url}/api/filament_attributes/remove_choice",
                json={"choice": test_choice, "force": True, "purge": True}, timeout=120,
            )


@pytest.mark.usefixtures("require_server")
def test_add_choice_validation(api_base_url):
    """add_choice rejects empty / oversized choice names."""
    r1 = requests.post(
        f"{api_base_url}/api/filament_attributes/add_choice",
        json={"choice": "   "}, timeout=5,
    )
    assert r1.status_code == 400
    r2 = requests.post(
        f"{api_base_url}/api/filament_attributes/add_choice",
        json={"choice": "x" * 200}, timeout=5,
    )
    assert r2.status_code == 400


@pytest.mark.usefixtures("require_server")
def test_sweep_preserves_sibling_extras(api_base_url):
    """L58 data-safety regression. The sweep's restore PATCH used to send
    only {extra: {filament_attributes: "..."}} which made Spoolman
    replace the whole `extra` sub-document, silently wiping every
    sibling (product_url, nozzle_temp_max, original_color, ...) on
    every filament that had attrs. Caught by the bimodal-state signal
    in dev/prod: filaments were either has-attrs-only or has-siblings-
    only, never both. Fix is to snapshot the FULL extras dict and
    PATCH the whole thing back. Derek's 2026-05-19 prod boot ('112
    filaments restored') is the same bug firing through
    ensure_filament_attributes_cleaned."""
    import requests as _req
    SPOOLMAN_URL = "http://192.168.1.29:7913"

    # Find a filament with non-trivial sibling extras but no current
    # attribute tags, so we can tag it and force the restore path.
    raw = _req.get(f"{SPOOLMAN_URL}/api/v1/filament", timeout=10).json()
    target = None
    for f in raw:
        extras = f.get("extra") or {}
        siblings = {k: v for k, v in extras.items()
                    if k != "filament_attributes" and v not in (None, "", "[]", '""')}
        if len(siblings) >= 2 and not extras.get("filament_attributes"):
            target = f
            break
    if not target:
        pytest.skip("no filament with siblings-only extras in dev DB — can't exercise restore path")
    fid = target["id"]
    pre_extras = dict(target["extra"])
    pre_sib_keys = {k for k in pre_extras if k != "filament_attributes"
                    and pre_extras[k] not in (None, "", "[]", '""')}

    probe_tag = "L58_REGRESSION_sibling_probe"
    filler_tag = "L58_REGRESSION_sweep_filler"
    try:
        # Set up: tag the target so it has attrs + siblings. Add the
        # filler so sweep has zero-usage work to do.
        r1 = requests.post(f"{api_base_url}/api/filament_attributes/add_choice",
                           json={"choice": probe_tag}, timeout=10)
        assert r1.ok
        requests.post(f"{api_base_url}/api/filament_attributes/bulk_set",
                      json={"filament_ids": [fid], "add": [probe_tag]}, timeout=10)
        requests.post(f"{api_base_url}/api/filament_attributes/add_choice",
                      json={"choice": filler_tag}, timeout=10)

        # Run sweep. The filler is unused → swept. The target keeps probe_tag.
        r2 = requests.post(f"{api_base_url}/api/filament_attributes/sweep_unused",
                           json={"force": True}, timeout=60)
        body = r2.json()
        assert body.get("success") is True, body
        assert filler_tag in body.get("removed", []), body
        assert probe_tag not in body.get("removed", []), body

        # The keystone assertion: every sibling extra on the target survives.
        post = _req.get(f"{SPOOLMAN_URL}/api/v1/filament/{fid}", timeout=10).json()
        post_extras = dict((post or {}).get("extra") or {})
        post_sib_keys = {k for k in post_extras if k != "filament_attributes"
                         and post_extras[k] not in (None, "", "[]", '""')}
        wiped = pre_sib_keys - post_sib_keys
        assert not wiped, (
            f"sweep wiped sibling extras {sorted(wiped)} on filament #{fid} — "
            f"restore PATCH must send the FULL extras dict, not just "
            f"filament_attributes"
        )
        # And values, not just keys, must be preserved.
        for k in pre_sib_keys:
            assert post_extras.get(k) == pre_extras[k], (
                f"sibling {k!r} value changed by sweep: "
                f"{pre_extras[k]!r} → {post_extras.get(k)!r}"
            )
    finally:
        # Restore filament state regardless of outcome.
        requests.post(f"{api_base_url}/api/filament_attributes/bulk_set",
                      json={"filament_ids": [fid], "remove": [probe_tag]}, timeout=10)
        for c in (probe_tag, filler_tag):
            rr = requests.get(f"{api_base_url}/api/filament_attributes/report",
                              timeout=10).json()
            if c in rr.get("choices", []) + rr.get("hidden_choices", []):
                requests.post(f"{api_base_url}/api/filament_attributes/remove_choice",
                              json={"choice": c, "force": True, "purge": True}, timeout=60)


@pytest.mark.usefixtures("require_server")
def test_bulk_set_preserves_sibling_extras(api_base_url):
    """Regression for the L58 root cause: a bulk-op stripping siblings.
    Spoolman PATCH on `extra` REPLACES the dict, so a partial payload
    can silently wipe nozzle_temp_max, product_url, etc. Our endpoint
    routes through spoolman_api.update_filament which merges. Pick a
    filament that already has at least one non-attribute extra and
    confirm it survives the bulk-set."""
    r = requests.get(f"{api_base_url}/api/filament_attributes/report", timeout=10)
    body = r.json()
    choices = body.get("choices", [])

    target_fid = None
    sibling_key = None
    sibling_val = None
    for f in body["filaments"]:
        if f["archived"]:
            continue
        full = requests.get(f"{api_base_url}/api/filaments/{f['id']}", timeout=5)
        if not full.ok:
            continue
        body_full = full.json() or {}
        fil = body_full.get("data") if isinstance(body_full.get("data"), dict) else body_full
        extras = (fil or {}).get("extra") or {}
        for k, v in extras.items():
            if k != "filament_attributes" and v not in (None, "", "[]"):
                target_fid = f["id"]
                sibling_key = k
                sibling_val = v
                break
        if target_fid:
            break

    if not target_fid:
        pytest.skip("no filament with a sibling extra in dev DB — can't test merge guard")

    candidate = next((c for c in choices if c not in (
        _snapshot_attrs(api_base_url, target_fid))), None)
    if not candidate:
        pytest.skip("no available choice for add — target has every choice")

    original = _snapshot_attrs(api_base_url, target_fid)
    try:
        requests.post(
            f"{api_base_url}/api/filament_attributes/bulk_set",
            json={"filament_ids": [target_fid], "add": [candidate]},
            timeout=10,
        )
        full_after = requests.get(f"{api_base_url}/api/filaments/{target_fid}", timeout=5).json()
        fil_after = full_after.get("data") if isinstance(full_after.get("data"), dict) else full_after
        after_extras = (fil_after or {}).get("extra") or {}
        assert sibling_key in after_extras, (
            f"sibling extra {sibling_key!r} was wiped by bulk-set "
            f"(had {sibling_val!r}, got {after_extras.get(sibling_key)!r})"
        )
        # Value preserved too (modulo Spoolman's JSON-string wire form).
        assert str(after_extras[sibling_key]) == str(sibling_val), (
            f"sibling extra {sibling_key!r} value changed: "
            f"{sibling_val!r} → {after_extras[sibling_key]!r}"
        )
    finally:
        _restore(api_base_url, target_fid, original)
