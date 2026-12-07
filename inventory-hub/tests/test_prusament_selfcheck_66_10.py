"""Group 66.10, the check of the review's fixes, round 2 (2026-12-06, read inline): what it
found in that round's own fixes.

  - F1 ([7]'s words): an Edit Spool write whose answer was lost answered `may_have_saved`,
    but its words still began "Failed to update Spool 42:" with requests' own text
    (Spoolman's address included), and with a Location change, "Failed to update … FCC
    couldn't tell whether it saved". The page shows them as they come, so a write that may
    well have landed read as one that failed. They now say FCC couldn't tell, in words
    (spoolman_api.refusal_words), and what Save again does, as the filament half's lost
    answer says it. A refusal Spoolman answered keeps its words (a standalone follow-up).
  - F2 (E6's rounding): the keeps' figures went to tenths through decimal, which raised for a
    weight that isn't a finite number or is past decimal's precision (round() never did), so
    a Prusament scan or Edit Spool's weights read of such a record answered an error. They
    round as round() did there.

Offline: the real routes over tests/spoolman_extra_fake.SpoolmanHTTPFake, through
test_prusament_keep_review_66_10's fixtures. Base proof: on d38d7e31 every case fails but
the two guards (a refusal's words, the tenths' halves) and the NaN one (decimal passes a NaN
through quietly; it is here for the fallback).
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import routes_scan  # noqa: E402
from test_prusament_keep_review_66_10 import (  # noqa: E402,F401  (fixtures and helpers)
    EDIT, _isolate_state, _rec, client, lines, spoolman)


# --------------------------------------------------------------------------- #
# F1: a lost edit's words                                                      #
# --------------------------------------------------------------------------- #

def test_a_lost_edit_says_fcc_couldnt_tell_in_words(client, spoolman):
    """RED on d38d7e31: "Failed to update Spool 42: http://spoolman.test…: Read timed out.",
    for a write that had landed."""
    spoolman.lost = "landed"
    res = client.post(EDIT, json={"spool_id": 42, "spool_data": {"used_weight": 250.0}}).get_json()
    assert _rec(spoolman)["used_weight"] == 250.0
    assert res.get("success") is False and res.get("may_have_saved") is True, res
    assert res["msg"] == ("FCC couldn't tell whether Spool #42's changes saved: Spoolman didn't answer "
                          "in time. Save again to send them again."), res
    assert "spoolman.test" not in res["msg"] and "Failed" not in res["msg"], res


def test_a_lost_edit_with_a_move_says_the_next_save_moves_it(client, spoolman):
    """The Save's other edits go first; that write's answer was lost, so the move waits. RED on
    d38d7e31: "Failed to update Spool 42: … FCC couldn't tell whether it saved, and #42 was not
    moved." """
    spoolman.lost = "landed"
    res = client.post(EDIT, json={"spool_id": 42, "spool_data": {
        "used_weight": 250.0, "location": "SHELF-2"}}).get_json()
    assert res.get("may_have_saved") is True and res.get("location_moved") is False, res
    assert res["msg"] == ("FCC couldn't tell whether Spool #42's changes saved: Spoolman didn't answer "
                          "in time. Save again to send them again. #42 was not moved to SHELF-2: that "
                          "Save moves it too."), res


def test_a_lost_edit_to_unassigned_names_it(client, spoolman):
    """RED on d38d7e31, as above."""
    spoolman.lost = "landed"
    res = client.post(EDIT, json={"spool_id": 42, "spool_data": {
        "used_weight": 250.0, "location": ""}}).get_json()
    assert res.get("may_have_saved") is True, res
    assert res["msg"].endswith(" #42 was not moved to Unassigned: that Save moves it too."), res


def test_a_refusal_keeps_its_words(client, spoolman, monkeypatch):
    """Guard: a refusal Spoolman answered wrote nothing, and says so as before."""
    import spoolman_api as sm
    from spoolman_extra_fake import _Resp
    monkeypatch.setattr(sm.requests, "patch",
                        lambda url, json=None, timeout=None, **kw: _Resp(422, {"detail": "nope (test)"}))
    res = client.post(EDIT, json={"spool_id": 42, "spool_data": {"used_weight": 250.0}}).get_json()
    assert not res.get("may_have_saved"), res
    assert res["msg"].startswith("Failed to update Spool 42: HTTP 422"), res


# --------------------------------------------------------------------------- #
# F2: the keeps' rounding never raises                                         #
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("used", [float("inf"), float("nan"), 1e27, 1e300])
def test_the_keeps_figures_never_raise(used):
    """RED on d38d7e31: decimal.InvalidOperation."""
    out = routes_scan._pm_keep_math(used, 1000.0, 1012.0)
    assert set(out) == {"used", "left"}
    assert isinstance(routes_scan._pm_grams(used), str)


def test_a_record_used_past_any_figure_still_reads(client, spoolman):
    """Edit Spool's weights read of such a record answers. RED on d38d7e31: it raised."""
    _rec(spoolman)["used_weight"] = 1e27
    r = client.get("/api/spool/prusament_weights?id=42&net=1012&tare=186")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert r.get_json().get("success") is True


def test_the_tenths_still_round_halves_up():
    """Guard for the fix: the figures E6 rounds are as before."""
    assert routes_scan._pm_tenth(100.35) == 100.4
    assert routes_scan._pm_tenth(299.65) == 299.7
    assert routes_scan._pm_tenth(-0.05) == -0.1
