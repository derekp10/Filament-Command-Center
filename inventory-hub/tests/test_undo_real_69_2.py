"""Group 69's review (A1, A2) on dev's real Spoolman (integration: RUN_INTEGRATION=1 or
--run-integration).

An ordinary Undo keeps each spool's `registered` time and archived state from the move's
own read (`logic._undo_ident`) and checks them against its own read right before it
writes: a spool whose number a newer spool has now is dropped and named (dev's and prod's
Spoolman give a deleted highest id to the next spool made, Group 68.9), and one archived
since the move is left where it is. The offline fakes store whatever a test gives them,
so only a real Spoolman shows that the two reads agree for a spool that is still the same
one, and that a deleted number really comes back on the next spool made:

1. a spool moved and undone goes back (its identity matched, nothing dropped);
2. a spool archived after the move stays where it is, named in `left_alone`;
3. a deleted spool's number given to the next spool made: Undo writes nothing to that
   spool and names it (skipped when the throwaway isn't Spoolman's highest spool id, or
   another spool took the number meanwhile, since only then is it given again).

Never prod: conftest refuses a DEV_SPOOLMAN_URL on prod's port. The spools are
throwaways (conftest's fixtures, or this file's own with the test prefix, each deleted
only while it is still the record made, conftest._delete_record), and the two places are
rows this file adds to the run's own copy of locations.json (FCC_DATA_DIR, never dev's
live file) and takes out again. Every Undo here runs in this process, on its own stack,
never dev FCC's.
"""
from __future__ import annotations

import os
import time

import pytest
import requests
from unittest.mock import patch

import conftest
import locations_db
import logic
import spoolman_api
import state

pytestmark = pytest.mark.integration

A, B = "FCCTEST-G69-UNDO-A", "FCCTEST-G69-UNDO-B"


@pytest.fixture
def two_places():
    """Two plain places (Carts) in the run's own copy of locations.json."""
    data_dir = os.environ.get("FCC_DATA_DIR")
    assert data_dir, "conftest gives a host run its own data folder: this test never writes dev's"
    assert os.path.abspath(locations_db.JSON_FILE).startswith(os.path.abspath(data_dir)), locations_db.JSON_FILE
    rows = locations_db.load_locations_list()
    assert not locations_db.last_read_failed()
    rows = [r for r in rows if r.get("LocationID") not in (A, B)]
    for lid in (A, B):
        rows.append({"LocationID": lid, "Location": "", "Device Identifier": "", "Device Type": "",
                     "Type": "Cart", "Order": "", "Row": "", "Max Spools": "", "Name": f"FCC test {lid}",
                     "Label Printed": "", "parent_id": ""})
    assert locations_db.save_locations_list(rows) is not False
    try:
        yield
    finally:
        kept = [r for r in locations_db.load_locations_list() if r.get("LocationID") not in (A, B)]
        locations_db.save_locations_list(kept)


@pytest.fixture
def own_stack():
    """This process's Undo stack, emptied for the test and put back after it."""
    saved = list(state.UNDO_STACK)
    state.UNDO_STACK.clear()
    try:
        yield state.UNDO_STACK
    finally:
        state.UNDO_STACK[:] = saved


def _spool(url, sid):
    r = requests.get(f"{url}/api/v1/spool/{sid}", timeout=10)
    r.raise_for_status()
    return r.json()


def _file_at(url, sid, place):
    """Put a spool somewhere through Spoolman itself, not FCC (no Undo record)."""
    requests.patch(f"{url}/api/v1/spool/{sid}", json={"location": place}, timeout=10).raise_for_status()


def _move_to_b(url, sid):
    """FCC's own move A -> B; its Undo record."""
    _file_at(url, sid, A)
    answer = logic.perform_smart_move(B, [sid])
    assert _spool(url, sid).get("location") == B, answer
    rec = state.UNDO_STACK[-1]
    assert rec["idents"][str(sid)]["registered"], rec     # the check has something to compare
    return rec


def _make_spool(url, filament_id, location=""):
    """A throwaway spool of this file's own, with the test prefix (the sweep's mark)."""
    r = requests.post(f"{url}/api/v1/spool", timeout=10, json={
        "filament_id": filament_id, "initial_weight": 1000, "used_weight": 0, "location": location,
        "comment": f"Created by FCC integration test ({conftest._make_test_name('spool')})"})
    r.raise_for_status()
    return r.json()


def _highest_spool_id(url):
    r = requests.get(f"{url}/api/v1/spool", timeout=20,
                     params={"allow_archived": "true", "sort": "id:desc", "limit": 1})
    r.raise_for_status()
    rows = r.json()
    return rows[0]["id"] if rows else None


def test_an_ordinary_undo_puts_a_real_spool_back(require_spoolman, throwaway_spool, two_places, own_stack):
    url = require_spoolman
    sid = throwaway_spool["id"]
    with patch.object(spoolman_api.config_loader, "get_api_urls", return_value=(url, None)):
        rec = _move_to_b(url, sid)
        assert rec["idents"][str(sid)] == {"registered": str(_spool(url, sid)["registered"]).strip(),
                                           "archived": False}, rec
        answer = logic.perform_undo(expected_id=rec["id"])
    assert answer.get("success") is True, answer
    assert not answer.get("dropped") and not answer.get("left_alone"), answer
    assert _spool(url, sid).get("location") == A


def test_a_real_spool_archived_after_the_move_stays_where_it_is(require_spoolman, throwaway_spool, two_places,
                                                                 own_stack):
    url = require_spoolman
    sid = throwaway_spool["id"]
    with patch.object(spoolman_api.config_loader, "get_api_urls", return_value=(url, None)):
        rec = _move_to_b(url, sid)
        requests.patch(f"{url}/api/v1/spool/{sid}", json={"archived": True}, timeout=10).raise_for_status()
        answer = logic.perform_undo(expected_id=rec["id"])
    after = _spool(url, sid)
    assert after.get("location") == B and after.get("archived") is True, after
    assert [a["id"] for a in answer.get("left_alone") or []] == [sid], answer
    assert f"#{sid} was archived after the move" in answer["msg"], answer


def test_a_real_number_given_to_a_newer_spool_is_never_written(require_spoolman, throwaway_filament, two_places,
                                                                own_stack):
    url = require_spoolman
    made = _make_spool(url, throwaway_filament["id"])
    sid = made["id"]
    made_gone = False
    newer = None
    try:
        with patch.object(spoolman_api.config_loader, "get_api_urls", return_value=(url, None)):
            rec = _move_to_b(url, sid)
            if _highest_spool_id(url) != sid:
                pytest.skip(f"#{sid} isn't Spoolman's highest spool id, so a new spool won't be given its number")
            requests.delete(f"{url}/api/v1/spool/{sid}", timeout=10).raise_for_status()
            made_gone = True
            time.sleep(1.1)                   # `registered` counts whole seconds
            newer = _make_spool(url, throwaway_filament["id"], location=B)
            if newer["id"] != sid:
                pytest.skip(f"Spoolman gave the new spool #{newer['id']}, not #{sid}'s number "
                            f"(another spool was made meanwhile)")
            assert str(newer["registered"]) != str(made["registered"]), (made, newer)
            answer = logic.perform_undo(expected_id=rec["id"])
        assert _spool(url, sid).get("location") == B, answer      # the newer spool stayed put
        assert answer.get("dropped") == [sid], answer
        assert f"#{sid} is no longer in Spoolman (its number is a newer spool's now)." in answer["msg"], answer
    finally:
        if newer is not None:
            conftest._delete_record(url, "spool", newer["id"], made=newer)
        if not made_gone:
            conftest._delete_record(url, "spool", sid, made=made)
