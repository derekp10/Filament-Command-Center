"""Group 66.10, the review's fixes checked again (2026-12-06, workflow wf_78b88088-7b2): the
server half.

Derek's rule (c) for a Prusament total correction keeps the spool's grams left only when
a scale gave them, and the review's fix (A1) starts the keep on them only while they still
stand: the record's grams left are the reading's less what FCC charged since. The check
found where that went wrong, and what else the fixes left:

  - The store dropped every charge older than 14 days, while a weighing is kept for good:
    once a print charged after a reading was 14 days old, the reading read as "moved", its
    words blaming a change FCC can't place (it was FCC's own charge), and the keep started
    on the used grams. A spool's charges made after its last weighing now stay.
  - Edit Spool stamped a reading's grams left from the spool write's answer, before the
    same Save's filament write: a net weight typed in that Save (the reading's capacity)
    wasn't in it, so the reading counted for nothing.
  - A reading that set the total (a spool with no net known and nothing used) wrote no
    used weight, so it was never stamped, and the keep then recorded the spool as full.
    The page says so (`used_based_on.derived`), and the route stamps it.
  - B2: a weighing after the screen worked its keeps out, its used grams within a gram of
    the record, slipped past the used-grams check: the screen now says which weighing its
    keep was chosen against (`expected.weighed_at`), and a newer one refuses the change.
  - E6: the keeps' grams, their reasons and the Activity Log round once, to tenths, halves
    up, so the page (which shows them as they come) never reads 299.7 beside a reason's 299.6.
  - A store set aside twice in one second keeps both.
  - The un-hide line says what the route knows: a tag picker added it again.
  - [7]: an Edit Spool write whose answer was lost, with nothing to read it back, said only
    "Failed to update Spool …": the page took its weights as never sent, and a figure put
    back in a box afterwards matched the page's baseline and was left out of the next Save,
    while the lost write may have written the other one. The answer now says
    `may_have_saved`, and a move it didn't make says FCC couldn't tell, never "Nothing was
    saved". A refusal Spoolman answered still says nothing of the kind.
  - E9: a weights answer says when the server wrote an Activity Log line of its own
    (`logged`), so the dashboard logs an answer that came after its window was gone only
    when the server didn't.

The check's round 3 (fixcheck3, 2026-12-06, v1-N1): a scale reading over the spool's total is
saved as full, and the stamp kept the record's capped grams left as the scale's, so a
Prusament total correction started on keeping them (1000 g left, 12 g used, for a spool the
scale read at 1012 g). The stamp keeps what the scale read (`read`), and the keep's basis
"capped" starts on the used grams. Its cases fail on 4d868f6d but for the guards.

Offline: the real routes over tests/spoolman_extra_fake.SpoolmanHTTPFake, through
test_prusament_keep_review_66_10's fixtures. Base proof: every case but the three guards
fails on d6fee8ba.
"""
from __future__ import annotations

import copy
import glob
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import weigh_stamps  # noqa: E402
from test_prusament_keep_review_66_10 import (  # noqa: E402,F401  (fixtures and helpers)
    APPLY, EDIT, _isolate_state, _keep, _preview, _rec, _weigh, client, lines, spoolman)

DAY = 24 * 3600


def _with_filament(spoolman, weight):
    """Spool #42's filament as a record of its own (Edit Spool's filament write needs one),
    its net `weight`; the spool's nested copy is the same until _join."""
    fil = dict(copy.deepcopy(_rec(spoolman)["filament"]), weight=weight)
    _rec(spoolman)["filament"] = copy.deepcopy(fil)
    spoolman.add("filament", 7, {}, **{k: v for k, v in fil.items() if k not in ("id", "extra")})


def _join(spoolman):
    """The spool's nested filament as Spoolman's next read of the spool joins it."""
    _rec(spoolman)["filament"]["weight"] = spoolman.records["filament"][7]["weight"]


# --------------------------------------------------------------------------- #
# A charge made after a weighing stays, however old                            #
# --------------------------------------------------------------------------- #

def test_a_reading_older_than_14_days_still_stands_with_the_charges_since(client, spoolman):
    """The sweep's case (orange): weighed 30 days ago, 680 g left; FCC charged 20 g 25 days
    ago and 10 g yesterday, so the record's 650 g is exactly the reading less FCC's charges.
    RED on d6fee8ba: yesterday's write dropped the 20 g charge, so the reading read as
    'moved' and the keep started on the used grams."""
    now = time.time()
    weigh_stamps.note(42, "the Quick-Weigh", at=now - 30 * DAY, scale=True, left=680.0)
    weigh_stamps.note_charge(42, 20.0, at=now - 25 * DAY)
    weigh_stamps.note_charge(42, 10.0, at=now - 1 * DAY)
    _rec(spoolman)["used_weight"] = 350.0
    keep = _keep(client)
    assert keep["basis"] == "scale" and keep["default"] == "left", keep
    assert keep["left"] == {"used": 362.0, "left": 650.0, "blocked": None}, keep


def test_another_spools_charge_never_drops_a_charge_made_after_a_weighing(client, spoolman):
    """RED on d6fee8ba: a charge to #99 today dropped #42's 25-day-old charge."""
    now = time.time()
    weigh_stamps.note(42, "the Quick-Weigh", at=now - 30 * DAY, scale=True, left=680.0)
    weigh_stamps.note_charge(42, 20.0, at=now - 25 * DAY)
    weigh_stamps.note_charge(99, 5.0)
    _rec(spoolman)["used_weight"] = 340.0
    assert weigh_stamps.charges_after(42, now - 30 * DAY) == 20.0
    assert _keep(client)["basis"] == "scale"


def test_charges_older_than_14_days_with_no_weighing_after_them_still_go():
    """The store still forgets an old charge no weighing needs (one before the spool's last
    weighing, or of a spool never weighed), and keeps #78's charge made after its weighing.
    RED on d6fee8ba at that last line (the 20-day-old charge was dropped)."""
    now = time.time()
    weigh_stamps.note_charge(77, 5.0, at=now - 40 * DAY)             # never weighed
    weigh_stamps.note_charge(78, 6.0, at=now - 40 * DAY)             # before its weighing
    weigh_stamps.note(78, "the Quick-Weigh", at=now - 30 * DAY, scale=True, left=500.0)
    weigh_stamps.note_charge(78, 7.0, at=now - 20 * DAY)             # after it: kept
    weigh_stamps.note_charge(77, 3.0, at=now - 1 * DAY)
    assert weigh_stamps.charged_after(77, 0) == 3.0
    assert weigh_stamps.charged_after(78, 0) == 7.0


# --------------------------------------------------------------------------- #
# Edit Spool's reading, stamped with the net the same Save writes               #
# --------------------------------------------------------------------------- #

def test_a_reading_with_the_net_filled_in_in_the_same_save_is_the_scales(client, spoolman):
    """RED on d6fee8ba: the stamp's grams left came from the spool write's answer, which
    still held the filament with no net, so the reading counted for nothing ('none')."""
    _with_filament(spoolman, None)
    _rec(spoolman).update(used_weight=0.0)
    res = client.post(EDIT, json={
        "spool_id": 42, "filament_id": 7,
        "spool_data": {"used_weight": 320.0},                # 1000 typed as net; 881 - 201 = 680 left
        "filament_data": {"weight": 1000.0},
        "used_based_on": {"mode": "reading", "scale": True}}).get_json()
    assert res.get("success"), res
    assert weigh_stamps.last(42)["left"] == 680.0
    _join(spoolman)
    keep = _keep(client, net=1012)
    assert keep["basis"] == "scale" and keep["default"] == "left", keep


def test_a_reading_with_the_net_changed_in_the_same_save_is_the_scales(client, spoolman):
    """RED on d6fee8ba: the stamp took the old net, 12 g off, so the reading read as 'moved'."""
    _with_filament(spoolman, 1000.0)
    res = client.post(EDIT, json={
        "spool_id": 42, "filament_id": 7,
        "spool_data": {"used_weight": 332.0},                # 1012 typed as net; 680 left
        "filament_data": {"weight": 1012.0},
        "used_based_on": {"mode": "reading", "scale": True}}).get_json()
    assert res.get("success"), res
    assert weigh_stamps.last(42)["left"] == 680.0
    _join(spoolman)
    keep = _keep(client, net=1020)
    assert keep["basis"] == "scale" and keep["default"] == "left", keep


def test_a_spool_with_its_own_total_keeps_it_whatever_net_the_save_writes(client, spoolman):
    """Guard: a spool's own total is its capacity, so a net written beside it changes
    nothing of the reading's grams left."""
    _with_filament(spoolman, 1000.0)
    _rec(spoolman).update(initial_weight=900.0)
    res = client.post(EDIT, json={
        "spool_id": 42, "filament_id": 7,
        "spool_data": {"used_weight": 220.0},                # 900 - 220 = 680 left
        "filament_data": {"weight": 1012.0},
        "used_based_on": {"mode": "reading", "scale": True}}).get_json()
    assert res.get("success"), res
    assert weigh_stamps.last(42)["left"] == 680.0


def test_a_reading_that_set_the_total_is_stamped(client, spoolman):
    """A spool with no net known and nothing used: Weigh from Scale puts what is on the
    spool (850 g) in Total and leaves Total Used at 0, so the Save writes the total alone.
    RED on d6fee8ba: nothing was stamped, and the keep then started on 'Keep 0 g used: 1000 g
    left', recording the spool as full."""
    _with_filament(spoolman, None)
    _rec(spoolman).update(used_weight=0.0)
    res = client.post(EDIT, json={
        "spool_id": 42, "filament_id": 7,
        "spool_data": {"initial_weight": 850.0, "spool_weight": 250.0},
        "used_based_on": {"mode": "reading", "scale": True, "derived": True}}).get_json()
    assert res.get("success"), res
    stamp = weigh_stamps.last(42)
    assert stamp and stamp["how"] == "Edit Spool" and stamp["scale"] is True and stamp["left"] == 850.0, stamp
    keep = _keep(client, net=1000)
    assert keep["basis"] == "scale" and keep["default"] == "left", keep
    assert keep["left"] == {"used": 150.0, "left": 850.0, "blocked": None}, keep


def test_a_total_typed_by_hand_is_no_weighing(client, spoolman):
    """Guard: a total written with no reading behind it (no `derived`) stamps nothing."""
    _with_filament(spoolman, None)
    res = client.post(EDIT, json={"spool_id": 42, "filament_id": 7,
                                  "spool_data": {"initial_weight": 850.0}}).get_json()
    assert res.get("success"), res
    assert weigh_stamps.last(42) is None


# --------------------------------------------------------------------------- #
# B2: a weighing after the screen worked its keeps out                          #
# --------------------------------------------------------------------------- #

def test_a_weighing_after_the_keeps_were_worked_out_refuses_the_change(client, spoolman, lines):
    """The check's variant: the list was read with no weighing on record; a scale reading
    within a gram of the record was saved before the person's Update. RED on d6fee8ba:
    keeping the used grams then moved that fresh reading by the whole correction."""
    offer = _preview(client, net=1012)["offer"]
    assert offer["keep"]["weighed"] is None
    weigh_stamps.note(42, "the Quick-Weigh", scale=True, left=700.5)
    _rec(spoolman)["used_weight"] = 299.5
    res = client.post(APPLY, json={"spool_id": 42, "updates": {"initial_weight": 1012.0}, "keep": "used",
                                   "expected": {"initial_weight": 1000.0, "used_weight": 300.0,
                                                "weighed_at": None}}).get_json()
    assert res["status"] == "changed", res
    assert res["msg"] == ("Spool #42 was weighed on the Quick-Weigh after you chose how to keep its grams, "
                          "so nothing was changed. Look at it again and choose."), res
    assert _rec(spoolman)["initial_weight"] is None
    assert [m for m, c in lines if c == "WARNING" and "was weighed on the Quick-Weigh" in m], lines


def test_the_weighing_the_keep_was_chosen_against_lets_it_go(client, spoolman):
    """Guard: the same weighing the screen showed is no change."""
    weigh_stamps.note(42, "the Quick-Weigh", scale=True, left=700.0)
    offer = _preview(client, net=1012)["offer"]
    at = offer["keep"]["weighed"]["at"]
    res = client.post(APPLY, json={"spool_id": 42, "updates": {"initial_weight": 1012.0}, "keep": "left",
                                   "expected": {"initial_weight": 1000.0, "used_weight": 300.0,
                                                "weighed_at": at}}).get_json()
    assert res["status"] == "success", res


# --------------------------------------------------------------------------- #
# E6: one rounding, to tenths                                                  #
# --------------------------------------------------------------------------- #

def test_the_keeps_figures_round_as_their_reasons_do(client, spoolman):
    """RED on d6fee8ba: the keep said 299.65 g (the page showed 299.7) beside a reason of
    299.6 g."""
    _rec(spoolman).update(initial_weight=400.0, used_weight=299.6451)
    keep = _preview(client, net=300)["offer"]["keep"]
    assert keep["used"]["used"] == 299.6, keep
    assert keep["used"]["blocked"] == "Keeping its 299.6 g used would leave nothing on a 300 g spool.", keep
    assert keep["left"] == {"used": 199.6, "left": 100.4, "blocked": None}, keep


def test_a_keep_of_the_grams_left_writes_and_says_one_figure(client, spoolman, lines):
    """RED on d6fee8ba: it wrote 199.65 g used and answered 100.35 g left, while the
    Activity Log said 100.3 g and the page 100.4 g."""
    _rec(spoolman).update(initial_weight=400.0, used_weight=299.6451)
    res = client.post(APPLY, json={"spool_id": 42, "updates": {"initial_weight": 300.0}, "keep": "left",
                                   "expected": {"initial_weight": 400.0, "used_weight": 299.6451}}).get_json()
    assert res["status"] == "success", res
    assert (res["used"], res["left"]) == (199.6, 100.4), res
    assert _rec(spoolman)["used_weight"] == 199.6
    assert [m for m, c in lines if "kept its 100.4 g left (199.6 g used)" in m], lines


# --------------------------------------------------------------------------- #
# The store set aside twice in one second                                       #
# --------------------------------------------------------------------------- #

def test_a_store_set_aside_twice_in_one_second_keeps_both(monkeypatch):
    """RED on d6fee8ba: the second set-aside took the first's name and wrote over it."""
    path = weigh_stamps._STORE_PATH
    monkeypatch.setattr(weigh_stamps.time, "time", lambda: 1.9e9)
    for broken in ("{broken one", "{broken two"):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(broken)
        weigh_stamps.note_charge(1, 5.0)
    held = []
    for aside in glob.glob(path + ".unreadable-*"):
        with open(aside, encoding="utf-8") as fh:
            held.append(fh.read())
    assert sorted(held) == ["{broken one", "{broken two"], held


# --------------------------------------------------------------------------- #
# The un-hide line                                                             #
# --------------------------------------------------------------------------- #

def test_the_unhide_line_says_a_tag_picker_added_it(client, monkeypatch, lines):
    """RED on d6fee8ba: it said the tag went onto a filament, which the route can't know
    (a typed chip posts at Enter, before any Save, and can be removed)."""
    import attr_migration
    import spoolman_api
    monkeypatch.setattr(spoolman_api, "update_extra_field_choices", lambda *a, **k: {"success": True})
    monkeypatch.setattr(attr_migration, "load_hidden_choices", lambda: ["Silk"])
    monkeypatch.setattr(attr_migration, "unhide_choice", lambda c: [])
    res = client.post("/api/external/fields/add_choice",
                      json={"entity_type": "filament", "key": "filament_attributes", "new_choice": "Silk"})
    assert res.get_json().get("unhidden") is True
    said = [m for m, c in lines if "un-hid choice" in m]
    assert said == ["🏷️ Filament Attributes: un-hid choice 'Silk' (added again from a tag picker)"], said


# --------------------------------------------------------------------------- #
# [7]: an Edit Spool write whose answer was lost                               #
# --------------------------------------------------------------------------- #

def test_an_edit_whose_answer_was_lost_may_have_saved(client, spoolman):
    """The write landed and its answer was lost; nothing reads a plain weight write back.
    RED on d6fee8ba: the answer said nothing of it, so the page read its weights as never
    sent."""
    spoolman.lost = "landed"
    res = client.post(EDIT, json={"spool_id": 42, "spool_data": {"used_weight": 250.0}}).get_json()
    assert _rec(spoolman)["used_weight"] == 250.0
    assert res.get("success") is False and res.get("may_have_saved") is True, res


def test_an_edit_spoolman_refused_says_nothing_may_have_saved(client, spoolman, monkeypatch):
    """Guard: a refusal Spoolman answered wrote nothing, and says so."""
    import spoolman_api as sm
    from spoolman_extra_fake import _Resp
    monkeypatch.setattr(sm.requests, "patch",
                        lambda url, json=None, timeout=None, **kw: _Resp(422, {"detail": "nope (test)"}))
    res = client.post(EDIT, json={"spool_id": 42, "spool_data": {"used_weight": 250.0}}).get_json()
    assert _rec(spoolman)["used_weight"] == 300.0
    assert res.get("success") is False and not res.get("may_have_saved"), res


def test_a_move_after_a_lost_answer_never_says_nothing_was_saved(client, spoolman):
    """A Save that changes the Location writes its other edits first; that write's answer
    was lost. RED on d6fee8ba: "Nothing was saved, and #42 was not moved", while the used
    weight had landed."""
    spoolman.lost = "landed"
    res = client.post(EDIT, json={"spool_id": 42, "spool_data": {
        "used_weight": 250.0, "location": "SHELF-2"}}).get_json()
    assert _rec(spoolman)["used_weight"] == 250.0
    assert res.get("may_have_saved") is True and res.get("location_moved") is False, res
    assert "Nothing was saved" not in res["msg"], res
    # Its words since the check's round 2 (F1; tests/test_prusament_selfcheck_66_10.py).
    assert res["msg"].endswith("#42 was not moved to SHELF-2: that Save moves it too."), res


# --------------------------------------------------------------------------- #
# E9: an answer says when the server logged it                                 #
# --------------------------------------------------------------------------- #

def test_the_weights_answers_the_server_logged_say_so(client, spoolman, monkeypatch, lines):
    """A success, a `changed` and a refused write each have a line of the server's own, so a
    window gone before them logs none again. RED on d6fee8ba: no `logged`."""
    ok = client.post(APPLY, json={"spool_id": 42, "updates": {"spool_weight": 193.0},
                                  "expected": {"spool_weight": 201.0}}).get_json()
    assert ok["status"] == "success" and ok.get("logged") is True, ok
    changed = client.post(APPLY, json={"spool_id": 42, "updates": {"spool_weight": 190.0},
                                       "expected": {"spool_weight": 201.0}}).get_json()
    assert changed["status"] == "changed" and changed.get("logged") is True, changed
    import spoolman_api as sm
    from spoolman_extra_fake import _Resp
    monkeypatch.setattr(sm.requests, "patch",
                        lambda url, json=None, timeout=None, **kw: _Resp(422, {"detail": "nope (test)"}))
    refused = client.post(APPLY, json={"spool_id": 42, "updates": {"spool_weight": 190.0},
                                       "expected": {"spool_weight": 193.0}}).get_json()
    assert refused["status"] == "error" and refused.get("logged") is True, refused
    assert [m for m, c in lines if c == "ERROR" and "Prusament weight apply failed" in m], lines


def test_the_weights_answers_the_server_didnt_log_say_nothing_of_it(client, spoolman):
    """Guard: a spool FCC couldn't read, an archived one and nothing to change have no line
    of the server's own."""
    nothing = client.post(APPLY, json={"spool_id": 42, "updates": {}}).get_json()
    assert nothing["status"] == "noop" and "logged" not in nothing, nothing
    _rec(spoolman)["archived"] = True
    blocked = client.post(APPLY, json={"spool_id": 42, "updates": {"spool_weight": 190.0}}).get_json()
    assert blocked["status"] == "blocked" and "logged" not in blocked, blocked
    spoolman.down = True
    unread = client.post(APPLY, json={"spool_id": 42, "updates": {"spool_weight": 190.0}}).get_json()
    assert unread["status"] == "error" and "logged" not in unread, unread


# --------------------------------------------------------------------------- #
# The check's round 3 (v1-N1): a reading over the spool's total               #
# --------------------------------------------------------------------------- #

def test_a_quick_weigh_reading_over_the_total_keeps_the_used_grams(client, spoolman):
    """A new spool (its filament's net 1000 g, nothing used) weighed on the Quick-Weigh at
    1213 g gross with its 201 g empty weight: 1012 g on the scale, more than its 1000 g total,
    so the page saves nothing used and the record says 1000 g left. The stamp keeps what the
    scale read, and a Prusament total of 1012 g starts on keeping the used grams (1012 g
    left, as the scale read). RED on 4d868f6d: the stamp kept the record's 1000 g as the
    scale's, and the keep started on 1000 g left, 12 g used."""
    _rec(spoolman)["used_weight"] = 0.0
    _weigh(client, "gross", 0.0, 1213.0, tare=201.0)
    stamp = weigh_stamps.last(42)
    assert (stamp["left"], stamp.get("read")) == (1000.0, 1012.0), stamp
    keep = _keep(client, net=1012)
    assert (keep["basis"], keep["default"], keep["used"]["left"]) == ("capped", "used", 1012.0), keep


def test_a_reading_at_the_total_is_no_capped_reading(client, spoolman):
    """Guard: 1000 g on the scale, exactly its total, keeps no `read`, and the keep starts on
    the grams left, as before."""
    _rec(spoolman)["used_weight"] = 0.0
    _weigh(client, "gross", 0.0, 1201.0, tare=201.0)
    assert "read" not in weigh_stamps.last(42)
    keep = _keep(client, net=1012)
    assert (keep["basis"], keep["default"]) == ("scale", "left"), keep


def test_an_edit_spool_reading_over_the_total_keeps_the_used_grams(client, spoolman):
    """Edit Spool's Weigh from Scale says what the scale read for a reading over the total
    (`used_based_on.read`), and the stamp keeps it. RED on 4d868f6d: the stamp didn't, and
    the keep started on the capped grams left."""
    _with_filament(spoolman, 1000.0)
    _rec(spoolman).update(used_weight=300.0)
    res = client.post(EDIT, json={
        "spool_id": 42, "filament_id": 7, "spool_data": {"used_weight": 0.0},
        "used_based_on": {"mode": "reading", "scale": True, "read": 1012.0}}).get_json()
    assert res.get("success"), res
    stamp = weigh_stamps.last(42)
    assert (stamp["left"], stamp.get("read")) == (1000.0, 1012.0), stamp
    keep = _keep(client, net=1012)
    assert (keep["basis"], keep["default"]) == ("capped", "used"), keep


@pytest.mark.parametrize("based", [
    {"mode": "reading", "scale": False, "read": 1012.0},
    {"mode": "reading", "scale": True, "read": True},
    {"mode": "reading", "scale": True, "read": -5},
    {"mode": "reading", "scale": True, "read": "x"},
    {"mode": "reading", "scale": True, "read": 1000.0},
], ids=["not a scale reading", "a bool", "under 0", "not a number", "not over the total"])
def test_an_edit_spool_read_that_isnt_one_is_left_out(client, spoolman, based):
    """Guard."""
    _with_filament(spoolman, 1000.0)
    _rec(spoolman).update(used_weight=300.0)
    res = client.post(EDIT, json={
        "spool_id": 42, "filament_id": 7, "spool_data": {"used_weight": 0.0},
        "used_based_on": based}).get_json()
    assert res.get("success"), res
    assert "read" not in weigh_stamps.last(42)


@pytest.mark.parametrize("read,kept", [(1012.0, 1012.0), (1000.04, None), (None, None), (float("nan"), None)],
                         ids=["over the grams left", "within a box's rounding", "none", "not a number"])
def test_a_stamp_keeps_what_the_scale_read_only_over_the_grams_left(read, kept):
    weigh_stamps.note(42, "the Quick-Weigh", scale=True, left=1000.0, read=read)
    assert weigh_stamps.last(42).get("read") == kept
