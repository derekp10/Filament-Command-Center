"""Group 66.10, call 1 (Derek, 2026-12-05): Prusament's spool weights, with the used-weight
rule (c), the server half.

A Prusament page names the spool's total (its net filament) and its empty spool weight.
Correcting a spool's total keeps one of two things as it is, and the two can't both stay:
its used grams (remaining = the new total less what was used: right when the used grams
are what its prints were charged) or its grams left (used = the new total less what is
left: right when the grams left came from a scale, since FCC worked the used grams out
from the old total). Derek: "We should make sure we don't overwrite the existing used
filament if for some reason it was assumed to just be a base 1kg". So the correction
offers both, "Keep 300 g used: 765 g left" / "Keep 700 g left: 365 g used", keeping the
used grams unless FCC has a weighing of the spool on record (weigh_stamps.last), and the
apply route takes the choice (`keep: "used" | "left"`), keep-left writing the used weight
too, under the spool's lock.

  - The scan's diff (_compute_prusament_spool_weight_diff) carries `keep` for a total
    change: each choice's used and left, why one can't be made (`blocked`), the default,
    and the weighing it came from. A total only one choice can make is still offered with
    that one; when neither can be made the total isn't offered, and the overall refusal
    (`blocked`, which Edit Spool's list shows as the dashboard does) gives both reasons.
    It was keep-used's alone, "would leave ~0g against the 1100g already used — leaving
    the total unchanged (applying it would archive/unassign the spool)".
  - The apply route reads the spool through get_spool_answer (a 404's body is no spool),
    refuses a total or empty weight that changed since the screen showed it (`expected`,
    status "changed", nothing written), and notes keep-left's change of the used grams as
    FCC's own (weigh_stamps.note_own_change), so a print that ended before it isn't held
    as weighed.
  - GET /api/spool/prusament_weights answers the same diff for Edit Spool's list of
    Prusament's values, from the spool as Spoolman has it now.
  - weigh_stamps keeps every weighing (FCC's last weighing of a spool says how its grams
    left were found, however long ago); charges are still dropped after 14 days.

Offline, no browser. Base proof: on 0135f294 (no keep, no preview route, no `from`, no
note_own_change, weighings dropped after 14 days, the route reading get_spool, the old
refusal's words) 29 of the 31 cases fail; the other 2 hold what stays as it was: a charge
is still dropped after two weeks, and an empty weight alone.
"""
from __future__ import annotations

import contextlib
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from unittest.mock import patch  # noqa: E402

import pytest  # noqa: E402

import app as app_module  # noqa: E402
import print_deduct  # noqa: E402
import spoolman_api  # noqa: E402
import weigh_stamps  # noqa: E402

DIFF = app_module._compute_prusament_spool_weight_diff
APPLY = "/api/spool/prusament_apply_weights"
PREVIEW = "/api/spool/prusament_weights"
# get_spool hands back Spoolman's body whatever the status: a 404's reads as a spool.
NO_GET_SPOOL = "the route reads the spool through get_spool_answer"


@pytest.fixture
def client():
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


def _spool(initial=1000.0, used=300.0, tare=201.0, fil_weight=1000.0, fil_tare=None, archived=False, sid=42):
    return {"id": sid, "initial_weight": initial, "used_weight": used, "spool_weight": tare,
            "archived": archived,
            "filament": {"id": 7, "weight": fil_weight, "spool_weight": fil_tare, "vendor": {}}}


def _diff(spool, net, tare=201.0):
    return DIFF(spool, spool["filament"], {"weight": net, "spool_weight": tare})


# --------------------------------------------------------------------------- #
# The scan's diff                                                              #
# --------------------------------------------------------------------------- #

def test_a_total_change_offers_both_keeps_and_keeps_the_used_grams_with_no_weighing():
    diff = _diff(_spool(), 1065.0)
    assert diff["updates"] == {"initial_weight": 1065.0}, diff
    keep = diff["keep"]
    assert keep["default"] == "used" and keep["weighed"] is None, keep
    assert keep["used"] == {"used": 300.0, "left": 765.0, "blocked": None}, keep
    assert keep["left"] == {"used": 365.0, "left": 700.0, "blocked": None}, keep


def test_a_spool_fcc_weighed_keeps_its_grams_left():
    # A scale reading that left its 700 g (Group 66.10 review, A1: a weighing counts only
    # as a scale reading whose grams left still stand; test_prusament_keep_review_66_10.py).
    weigh_stamps.note(42, "the Quick-Weigh", at=time.time() - 3600, scale=True, left=700.0)
    keep = _diff(_spool(), 1065.0)["keep"]
    assert keep["default"] == "left", keep
    assert keep["weighed"]["how"] == "the Quick-Weigh", keep


def test_a_weighing_from_long_ago_still_counts():
    """Weighings are kept for good now: a write that prunes the charges keeps them."""
    weigh_stamps.note(42, "the Quick-Weigh", at=time.time() - 40 * 24 * 3600, scale=True, left=700.0)
    weigh_stamps.note_charge(43, 5.0)                      # a write since, which prunes
    assert weigh_stamps.last(42) is not None
    assert _diff(_spool(), 1065.0)["keep"]["default"] == "left"


def test_charges_are_still_dropped_after_two_weeks():
    weigh_stamps.note_charge(44, 5.0, at=time.time() - 30 * 24 * 3600)
    weigh_stamps.note_charge(45, 5.0)
    assert weigh_stamps.charged_after(44, 0) == 0.0


def test_a_total_keeping_the_used_grams_cant_make_is_offered_keeping_the_grams_left():
    """1100 g used on a spool recorded as 1200 g, Prusament says 1000 g: keeping the used
    grams would leave nothing, keeping the 100 g left makes the used grams 900."""
    diff = _diff(_spool(initial=1200.0, used=1100.0, fil_weight=1200.0), 1000.0)
    assert diff["updates"] == {"initial_weight": 1000.0}, diff
    assert diff["blocked"] is None, diff
    keep = diff["keep"]
    assert keep["used"]["blocked"] and "1100" in keep["used"]["blocked"], keep
    assert keep["left"] == {"used": 900.0, "left": 100.0, "blocked": None}, keep
    assert keep["default"] == "left", keep


def test_each_row_says_where_its_figure_comes_from():
    """Edit Spool's list ticks a figure the spool only inherits (Prusament's fills its own
    blank one) and leaves one of its own unticked: each row says which (`from`)."""
    own = {r["key"]: r["from"] for r in _diff(_spool(), 1065.0, tare=193.0)["rows"]}
    assert own == {"initial_weight": "spool", "spool_weight": "spool"}, own
    spool = _spool(initial=0.0, tare=0.0, fil_tare=186.0)
    inherited = {r["key"]: (r["from"], r["current"]) for r in _diff(spool, 1065.0, tare=193.0)["rows"]}
    assert inherited == {"initial_weight": ("filament", 1000.0), "spool_weight": ("filament", 186.0)}, inherited
    spool = _spool(initial=None, tare=None, fil_weight=None, fil_tare=None)
    spool["filament"]["vendor"] = {"empty_spool_weight": 190.0}
    rows = {r["key"]: (r["from"], r["current"]) for r in _diff(spool, 1065.0, tare=193.0)["rows"]}
    assert rows == {"initial_weight": (None, None), "spool_weight": ("vendor", 190.0)}, rows


def test_neither_keep_possible_gives_both_reasons():
    """Nothing left on record (1050 of 1050 used) and Prusament's 1000 g under the used
    grams: no total is offered, and the words say why each way fails (they were keep-used's
    alone, with "~0g" and "archive/unassign")."""
    diff = _diff(_spool(initial=1050.0, used=1050.0, fil_weight=1050.0), 1000.0)
    assert "initial_weight" not in diff["updates"], diff
    assert diff["blocked"] == (
        "Prusament's total, 1000 g, isn't offered: neither way of changing it works. "
        "Keeping its 1050 g used would leave nothing on a 1000 g spool. "
        "Its record shows 1050 g used against a 1050 g total, so nothing is left to keep."), diff
    assert "keep" not in diff or diff["keep"] is None, diff


def test_keeping_the_grams_left_cant_go_under_them():
    """A spool recorded as 2000 g with 100 g used has 1900 g left: Prusament's 1000 g
    can't keep 1900 g left."""
    keep = _diff(_spool(initial=2000.0, used=100.0, fil_weight=2000.0), 1000.0)["keep"]
    assert keep["left"]["blocked"] and "1900" in keep["left"]["blocked"], keep
    assert keep["used"] == {"used": 100.0, "left": 900.0, "blocked": None}, keep
    assert keep["default"] == "used", keep


def test_with_no_total_on_record_only_the_used_grams_can_be_kept():
    weigh_stamps.note(42, "the Quick-Weigh")
    keep = _diff(_spool(initial=None, fil_weight=None), 1000.0)["keep"]
    assert keep["left"]["blocked"], keep
    assert keep["used"]["blocked"] is None and keep["used"]["left"] == 700.0, keep
    assert keep["default"] == "used", keep                  # the only one it can make


def test_an_empty_weight_alone_has_no_keep():
    diff = _diff(_spool(tare=None), 1000.0, tare=193.0)
    assert diff["updates"] == {"spool_weight": 193.0}, diff
    assert not diff.get("keep"), diff


# --------------------------------------------------------------------------- #
# The apply route                                                              #
# --------------------------------------------------------------------------- #

class _Lock:
    def __init__(self, seen):
        self.seen = seen

    @contextlib.contextmanager
    def __call__(self, sid):
        self.seen.append(("enter", sid))
        try:
            yield
        finally:
            self.seen.append(("exit", sid))


def _post(client, live, body, answered=True, write=None, seen=None):
    seen = [] if seen is None else seen
    lines = []

    def _write(sid, data):
        seen.append(("write", sid, dict(data)))
        if write is not None:
            return write(sid, data)
        return {"id": sid}

    with patch.object(spoolman_api, "get_spool_answer", return_value=(live, answered)), \
         patch.object(spoolman_api, "get_spool", side_effect=AssertionError(NO_GET_SPOOL)), \
         patch.object(spoolman_api, "spool_lock", _Lock(seen)), \
         patch.object(spoolman_api, "update_spool_or_raise", side_effect=_write), \
         patch("state.add_log_entry", side_effect=lambda m, *a, **k: lines.append(m)):
        res = client.post(APPLY, json=body).get_json()
    return res, seen, lines


def _writes(seen):
    return [s for s in seen if s[0] == "write"]


def test_keep_left_writes_the_used_grams_too_under_the_lock(client):
    res, seen, lines = _post(client, _spool(), {"spool_id": 42, "updates": {"initial_weight": 1065.0},
                                                "keep": "left"})
    assert res["status"] == "success", res
    assert seen == [("enter", 42), ("write", 42, {"initial_weight": 1065.0, "used_weight": 365.0}),
                    ("exit", 42)], seen
    assert res["keep"] == "left" and res["left"] == 700.0 and res["used"] == 365.0, res
    assert any("kept its 700 g left" in m for m in lines), lines


def test_keep_used_is_the_old_write(client):
    for body in ({"spool_id": 42, "updates": {"initial_weight": 1065.0}, "keep": "used"},
                 {"spool_id": 42, "updates": {"initial_weight": 1065.0}}):
        res, seen, lines = _post(client, _spool(), body)
        assert res["status"] == "success", res
        assert _writes(seen) == [("write", 42, {"initial_weight": 1065.0})], seen
        assert res["keep"] == "used" and res["left"] == 765.0 and res["used"] == 300.0, res
        assert any("kept its 300 g used" in m for m in lines), lines


def test_keep_lefts_change_is_fccs_own_so_a_print_isnt_held_as_weighed(client):
    end_at = time.time() - 60
    res, _seen, _lines = _post(client, _spool(), {"spool_id": 42, "updates": {"initial_weight": 1065.0},
                                                  "keep": "left"})
    assert res["status"] == "success", res
    assert weigh_stamps.charged_after(42, end_at) == pytest.approx(65.0)
    # A print whose end read saw 300 g used, charged after the correction: the 65 g
    # are FCC's own, so the change it sees is no weighing.
    assert print_deduct._weighed_info(42, 300.0, 365.0, end_at) is None


def test_a_correction_down_notes_a_negative_change(client):
    end_at = time.time() - 60
    res, seen, _lines = _post(client, _spool(initial=1100.0, fil_weight=1100.0),
                              {"spool_id": 42, "updates": {"initial_weight": 1065.0}, "keep": "left"})
    assert res["status"] == "success", res
    assert _writes(seen)[0][2] == {"initial_weight": 1065.0, "used_weight": 265.0}, seen
    assert weigh_stamps.charged_after(42, end_at) == pytest.approx(-35.0)


def test_a_total_changed_since_the_screen_showed_it_writes_nothing(client):
    res, seen, _lines = _post(client, _spool(initial=1050.0),
                              {"spool_id": 42, "updates": {"initial_weight": 1065.0}, "keep": "left",
                               "expected": {"initial_weight": 1000.0, "spool_weight": 201.0}})
    assert res["status"] == "changed", res
    assert "1050" in res["msg"] and "1000" in res["msg"], res
    assert _writes(seen) == [], seen


def test_an_empty_weight_changed_since_the_screen_showed_it_writes_nothing(client):
    res, seen, _lines = _post(client, _spool(tare=250.0),
                              {"spool_id": 42, "updates": {"spool_weight": 193.0},
                               "expected": {"spool_weight": 201.0}})
    assert res["status"] == "changed", res
    assert _writes(seen) == [], seen


def test_what_the_screen_showed_within_a_gram_still_writes(client):
    res, seen, _lines = _post(client, _spool(),
                              {"spool_id": 42, "updates": {"initial_weight": 1065.0}, "keep": "left",
                               "expected": {"initial_weight": 1000.4, "spool_weight": 201.0}})
    assert res["status"] == "success", res
    assert len(_writes(seen)) == 1, seen


def test_keep_left_with_nothing_left_writes_nothing(client):
    res, seen, _lines = _post(client, _spool(used=1000.0),
                              {"spool_id": 42, "updates": {"initial_weight": 1065.0}, "keep": "left"})
    assert res["status"] == "blocked", res
    assert _writes(seen) == [], seen


def test_keep_left_under_the_grams_left_writes_nothing(client):
    res, seen, _lines = _post(client, _spool(initial=2000.0, used=100.0, fil_weight=2000.0),
                              {"spool_id": 42, "updates": {"initial_weight": 1000.0}, "keep": "left"})
    assert res["status"] == "blocked", res
    assert "1900" in res["msg"], res
    assert _writes(seen) == [], seen


def test_an_archived_spool_is_still_refused(client):
    res, seen, _lines = _post(client, _spool(archived=True),
                              {"spool_id": 42, "updates": {"initial_weight": 1065.0}, "keep": "left"})
    assert res["status"] == "blocked", res
    assert _writes(seen) == [], seen


def test_a_spool_spoolman_has_no_record_of(client):
    res, seen, _lines = _post(client, {"message": "No spool with ID 42 found."},
                              {"spool_id": 42, "updates": {"initial_weight": 1065.0}})
    assert res["status"] == "error" and res["msg"] == "There is no Spool #42 in Spoolman.", res
    assert _writes(seen) == [], seen


def test_a_spool_fcc_couldnt_read(client):
    res, seen, _lines = _post(client, None, {"spool_id": 42, "updates": {"initial_weight": 1065.0}},
                              answered=False)
    assert res["status"] == "error", res
    assert res["msg"].startswith("Couldn't read Spool #42 from Spoolman"), res
    assert _writes(seen) == [], seen


def test_a_refusal_is_said_in_words(client):
    def refuse(sid, data):
        raise spoolman_api.SpoolmanRejection('HTTP 500: {"message": "database is locked"}')

    res, _seen, lines = _post(client, _spool(), {"spool_id": 42, "updates": {"initial_weight": 1065.0},
                                                 "keep": "left"}, write=refuse)
    assert res["status"] == "error", res
    assert "database is locked" in res["msg"] and "HTTP 500" not in res["msg"], res
    assert weigh_stamps.charged_after(42, 0) == 0.0            # nothing landed: nothing noted


def test_a_lost_answer_that_landed_is_a_success(client):
    """update_spool's timeout is a read timeout: the write may have landed. Read back, it is
    answered as saved and its change is noted."""
    after = dict(_spool(), initial_weight=1065.0, used_weight=365.0)

    def lost(sid, data):
        raise spoolman_api.SpoolmanRejection("Read timed out. (read timeout=2)")

    with patch.object(spoolman_api, "get_spool_answer", side_effect=[(_spool(), True), (after, True)]), \
         patch.object(spoolman_api, "spool_lock", _Lock([])), \
         patch.object(spoolman_api, "take_unanswered", return_value=None), \
         patch.object(spoolman_api, "get_spool", side_effect=AssertionError(NO_GET_SPOOL)), \
         patch.object(spoolman_api, "update_spool_or_raise", side_effect=lost):
        res = client.post(APPLY, json={"spool_id": 42, "updates": {"initial_weight": 1065.0},
                                       "keep": "left"}).get_json()
    assert res["status"] == "success", res
    assert weigh_stamps.charged_after(42, 0) == pytest.approx(65.0)


def test_a_lost_answer_fcc_cant_check_says_so(client):
    def lost(sid, data):
        raise spoolman_api.SpoolmanRejection("Read timed out. (read timeout=2)")

    with patch.object(spoolman_api, "get_spool_answer", side_effect=[(_spool(), True), (None, False)]), \
         patch.object(spoolman_api, "spool_lock", _Lock([])), \
         patch.object(spoolman_api, "take_unanswered", return_value=None), \
         patch.object(spoolman_api, "get_spool", side_effect=AssertionError(NO_GET_SPOOL)), \
         patch.object(spoolman_api, "update_spool_or_raise", side_effect=lost):
        res = client.post(APPLY, json={"spool_id": 42, "updates": {"initial_weight": 1065.0},
                                       "keep": "left"}).get_json()
    assert res["status"] == "error" and res.get("may_have_saved") is True, res
    assert res["msg"].startswith("FCC couldn't tell whether Spool #42's weights changed"), res


# --------------------------------------------------------------------------- #
# The preview for Edit Spool's list                                           #
# --------------------------------------------------------------------------- #

def _preview(client, live, query, answered=True):
    with patch.object(spoolman_api, "get_spool_answer", return_value=(live, answered)), \
         patch.object(spoolman_api, "get_spool", side_effect=AssertionError(NO_GET_SPOOL)):
        return client.get(PREVIEW, query_string=query)


def test_the_preview_answers_the_scans_diff_from_the_spool_as_it_is(client):
    r = _preview(client, _spool(), {"id": 42, "net": 1065, "tare": 201})
    body = r.get_json()
    assert r.status_code == 200 and body["success"] is True, body
    offer = body["offer"]
    assert offer["updates"] == {"initial_weight": 1065.0}, offer
    assert offer["keep"]["default"] == "used" and offer["keep"]["left"]["left"] == 700.0, offer


def test_the_preview_takes_no_made_up_total(client):
    body = _preview(client, _spool(tare=None), {"id": 42, "net": 1000, "net_default": 1, "tare": 193}).get_json()
    assert body["offer"]["updates"] == {"spool_weight": 193.0}, body


def test_the_preview_of_a_spool_needing_nothing_is_none(client):
    body = _preview(client, _spool(), {"id": 42, "net": 1000, "tare": 201}).get_json()
    assert body == {"success": True, "offer": None, "why": "same"}, body   # Group 66.10 review, B4


def test_the_preview_says_when_it_couldnt_read(client):
    r = _preview(client, None, {"id": 42, "net": 1065, "tare": 201}, answered=False)
    assert r.status_code == 502 and r.get_json()["success"] is False, r.get_json()
    assert "Couldn't read Spool #42" in r.get_json()["msg"]


def test_the_preview_of_a_spool_spoolman_has_no_record_of(client):
    r = _preview(client, {"message": "No spool with ID 42 found."}, {"id": 42, "net": 1065, "tare": 201})
    assert r.status_code == 404 and r.get_json()["msg"] == "There is no Spool #42 in Spoolman.", r.get_json()


def test_the_preview_refuses_a_bad_request(client):
    r = client.get(PREVIEW, query_string={"net": 1065})
    assert r.status_code == 400 and r.get_json()["success"] is False, r.get_json()


# --- Group 66.10's picture walk (Derek, 2026-12-06, picture 5) --------------------------------
# "How were we to know that it was off ... It means the user has to back out of the change,
# re-weigh it, then come back again to fix it.": a total neither keep can take says what is
# wrong with the record, for a page to say how to put it right.

@pytest.mark.parametrize("spool, net, fix", [
    (dict(initial=1000.0, used=1100.0, fil_weight=1000.0), 1012.0,
     {"total": 1012.0, "empty": False,
      "why": "this spool's record shows 1100 g used against a 1000 g total, which can't be right"}),
    (dict(initial=1050.0, used=1050.0, fil_weight=1050.0), 1000.0,
     {"total": 1000.0, "empty": True,
      "why": "this spool's record shows nothing left on it (1050 g used of its 1050 g total)"}),
    (dict(initial=None, used=1100.0, fil_weight=None), 1012.0,
     {"total": 1012.0, "empty": False,
      "why": "this spool has no total on record, so FCC can't tell how much is left on it"}),
    (dict(initial=3000.0, used=1100.0, fil_weight=3000.0), 1012.0,
     {"total": 1012.0, "empty": False,
      "why": "this spool's record shows 1100 g used and 1900 g left, which can't both be right on a 1012 g spool"}),
], ids=["used-past-total", "nothing-left", "no-total", "both-too-big"])
def test_a_total_neither_keep_can_take_says_whats_wrong_with_the_record(spool, net, fix):
    """RED on 430db1bb: only the `blocked` words, which say why each keep fails."""
    diff = _diff(_spool(**spool), net)
    assert diff["blocked"], diff
    assert diff["blocked_fix"] == fix, diff


def test_an_offered_total_has_no_fix():
    diff = _diff(_spool(initial=1000.0, used=300.0), 1012.0)
    assert diff["blocked"] is None and "blocked_fix" not in diff, diff
