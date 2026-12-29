"""Group 72's second review: what no test of the charge with no card noticed when it was broken
on purpose. Two run-outs in one print, a spool that went back on its head, a share smaller than
the printer's path holds, several spools of one head each with its own trouble, and every
reason why FCC still asks that no test made appear.

Whole prints, on the rig of test_print_change_deduct_72.py.
"""
from __future__ import annotations

import pytest

import print_deduct
import print_monitor
from test_print_change_deduct_72 import (  # noqa: F401
    INDX, _asks, _finish, _isolated, _record_had, _shown, back_on, p, ran_out, swapped)


def _lose_sight(p, clock="13:40"):
    """The INDX stops answering for good at `clock` (FCC counts three misses)."""
    p.state = None
    for second in ("00", "20", "40", "59"):
        p.at(f"{clock}:{second}").tick()


def _ends_unseen(p):
    """... and the print is over when FCC sees the printer again, at 15:00."""
    p.progress = 1.0
    p.at("15:00").tick("FINISHED").tick("FINISHED")
    return p


def _unread_at_its_charge(monkeypatch, sid):
    """Spoolman answers for `sid` when FCC plans the charge, and not a moment later."""
    real, seen = print_deduct._spool_read, []

    def _read(s):
        seen.append(str(s))
        return None if str(s) == str(sid) and seen.count(str(sid)) == 2 else real(s)
    monkeypatch.setattr(print_deduct, "_spool_read", _read)


# =========================================================================== #
# Several spools on one head                                                  #
# =========================================================================== #

def test_two_run_outs_each_zeroed_are_settled_with_no_card(swapped):
    """What the scale counted of both is asked of no spool: 30.08 g and 27.92 g."""
    p = swapped
    p.at("13:21").weigh(42, 0.0)
    p.at("13:40").tick("ATTENTION", 0.70)
    p.at("13:42").swap(300)
    p.at("13:43").tick("PRINTING", 0.70)
    p.at("13:50").weigh(229, 0.0)
    _finish(p)
    assert (p.card, p.rest) == (None, None)
    assert (p.used(42), p.used(229), p.used(300)) == (1000.0, 1000.0, 31.28)
    assert p.ledger["counted"] == 58.0 and p.ledger["grams"] == 123.5
    assert [m.split(" at a swap (at ")[1][:5] for m in p.said("wasn't charged")] == ["13:06", "13:40"]


def test_two_heads_each_with_a_zeroed_spool(ran_out):
    p = ran_out
    p.swap(229)
    p.swap(300, pos=6)
    p.at("13:09").tick("PRINTING", 0.42)
    p.at("13:21").weigh(42, 0.0)
    p.at("13:22").weigh(243, 0.0)
    _finish(p)
    assert (p.card, p.rest, p.used(229), p.used(300)) == (None, None, 64.2, 48.72)
    assert p.ledger["counted"] == 61.68 and len(p.said("wasn't charged")) == 2


def test_a_share_smaller_than_the_path_holds_is_still_charged(p, monkeypatch):
    """#42 came off at a plain pause after 1.5 g: no run-out, so no remnant is in its share."""
    monkeypatch.setattr(print_deduct.config_loader, "load_config", lambda: {"path_filament_g": {INDX: 2.0}})
    p.figures[0.42] = {4: 1.5, 6: 31.6, 7: 9.2}
    p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
    p.swap(229)
    p.at("13:10").tick("PRINTING", 0.42)
    _finish(p)
    assert (p.used(42), p.used(229), p.card, p.rest) == (963.7, 92.78, None, None)


def test_the_new_spools_record_ran_out_and_is_named_as_the_cause(swapped):
    """#42 took its whole share: the 14.2 g left over are #229's, whose record had 40 g."""
    _record_had(swapped, 229, 960.0)
    p = _finish(swapped)
    assert (p.used(42), p.used(229)) == (992.28, 1000.0)
    assert p.rest["unresolved_usage"] == {"4": 14.2}
    assert (p.rest["shortfall_causes"]["4"]["why"], p.rest["shortfall_causes"]["4"]["sid"]) == ("ran_out", 229)


def test_a_run_outs_remnant_is_a_part_of_what_its_head_asks_for(swapped, monkeypatch):
    """2 g were still in the path: #42 is charged 32.08 g, so 1 g #229's record can't take is
    1 g too few, and never hides behind the remnant."""
    monkeypatch.setattr(print_deduct.config_loader, "load_config", lambda: {"path_filament_g": {INDX: 2.0}})
    _record_had(swapped, 229, 946.8)
    p = _finish(swapped)
    assert (p.used(42), p.used(229)) == (994.28, 1000.0)
    assert p.rest["unresolved_usage"] == {"4": 1.0} and p.rest["shortfall_causes"]["4"]["sid"] == 229


def test_two_refused_writes_and_the_grams_of_one(swapped):
    """#42 went back on at 70% for the rest of the print, #229 off there with too little on record: a line says that.
    Spoolman refused both, so the card tries both again, and what is left over is #42's."""
    p = swapped
    p.at("13:40").tick("ATTENTION", 0.70).at("13:42").swap(42)
    p.at("13:43").tick("PRINTING", 0.70)
    _record_had(p, 42, 980.0)
    _record_had(p, 229, 990.0)
    for sid in (42, 229):
        p.sm.script("PATCH", f"/api/v1/spool/{sid}", (500, {"message": "nope"}))
    _finish(p)
    said, cause = p.said("weren't charged"), p.rest["shortfall_causes"]["4"]
    assert len(said) == 1 and "#229 Acme PETG (Snow White) had only 10.0g left, so 17.92g" in said[0]
    assert {r["sid"]: r["grams"] for r in p.rest["spools"]} == {42: 20.0, 229: 10.0}
    assert p.rest["unresolved_usage"] == {"4": 36.36} and (cause["why"], cause["sid"]) == ("ran_out", 42)


def test_what_a_refused_write_couldnt_have_covered_is_its_own_spools(swapped):
    """#42's record had 20 g for its 30.08, and Spoolman refused them. #229 took its share. The card tries
    those again, and a line says the rest: no other spool owes it."""
    _record_had(swapped, 42, 980.0)
    swapped.sm.script("PATCH", "/api/v1/spool/42", (500, {"message": "nope"}))
    p = _finish(swapped)
    assert [(r["sid"], r["grams"]) for r in p.rest["spools"]] == [(42, 20.0)]
    assert p.rest["unresolved_usage"] == {} and len(p.said("so 10.08g of this print weren't charged")) == 1
    assert (p.ledger["shortfall"], p.ledger["short"]) == (20.0, 10.08)


def test_what_it_couldnt_have_covered_waits_with_it_when_it_came_off_as_it_printed(p):
    p.tick("PRINTING", 0.10).at("13:06").tick("PRINTING", 0.42)
    p.swap(229)
    _record_had(p, 42, 980.0)
    p.sm.script("PATCH", "/api/v1/spool/42", (500, {"message": "nope"}))
    _finish(p)
    assert [(r["sid"], r["grams"]) for r in p.rest["spools"]] == [(42, 20.0)]
    assert p.rest["unresolved_usage"] == {"4": 10.08} and p.rest["shortfall_causes"]["4"]["sid"] == 42


def test_the_old_spool_weighed_between_the_plan_and_its_charge(swapped, monkeypatch):
    """The scale counted it a moment before FCC would have charged it: one line, no card."""
    real, seen = print_deduct._spool_read, []

    def _read(sid):
        seen.append(str(sid))
        if str(sid) == "42" and seen.count("42") == 2:
            swapped.at("15:10").weigh(42, 6.0)
        return real(sid)
    monkeypatch.setattr(print_deduct, "_spool_read", _read)
    p = _finish(swapped)
    assert (p.used(42), p.used(229), p.card, p.rest) == (994.0, 64.2, None, None)
    assert p.ledger["counted"] == 30.08 and len(p.said("wasn't charged")) == 1


def test_the_old_spool_changed_between_the_plan_and_its_charge(swapped, monkeypatch):
    """On Spoolman's own page, so FCC can't tell what the change counted: its grams wait."""
    real, seen = print_deduct._spool_read, []

    def _read(sid):
        seen.append(str(sid))
        if str(sid) == "42" and seen.count("42") == 2:
            swapped.spool(42)["used_weight"] = 994.0
        return real(sid)
    monkeypatch.setattr(print_deduct, "_spool_read", _read)
    p = _finish(swapped)
    words = ("#42 on RCOI-5 changed weight after it came off (at 13:06) (962.20 g used then, 994.00 g now), and FCC "
             "can't tell whether the scale counted this print's 30.08 g")
    assert (p.used(42), p.used(229), p.card) == (994.0, 64.2, None)
    assert p.rest["unresolved_usage"] == p.rest["shortfall_prefill"] == {"4": 30.08}
    assert p.rest["shortfall_causes"]["4"]["words"] == words
    assert words.replace("#42", "#42 Acme PETG (White)") in _shown(p.said("FCC charged nothing to it yet")[0])


def test_the_old_spool_on_a_head_the_print_never_used_is_no_doubt(swapped):
    """#42 has filament left, and waits on RCOI-1 for the next print."""
    swapped.put(42, "RCOI-1")
    p = _finish(swapped)
    assert (p.used(42), p.used(229), p.card, p.rest) == (992.28, 64.2, None, None)


# =========================================================================== #
# A spool that went back on, and was weighed                                  #
# =========================================================================== #

def test_weighed_at_the_pause_that_put_it_back_on(back_on):
    """At 13:41, with the print standing at 70%: off its head since 13:06, and back on only
    when the print goes on."""
    back_on.at("13:41").weigh(42, 60.0)
    back_on.at("13:42").swap(42)
    back_on.at("13:43").tick("PRINTING", 0.70)
    p = _finish(back_on)
    assert p.card is None and p.rest is None
    assert p.used(42) == round(940.0 + 26.28, 2) and p.ledger["counted"] == 30.08


def test_weighed_while_it_printed_its_last_stretch(back_on):
    """Back on at 70% and never off again: the scale counted a part of that stretch."""
    back_on.swap(42)
    back_on.at("13:43").tick("PRINTING", 0.70)
    back_on.at("14:00").weigh(42, 5.0)
    _asks(_finish(back_on), "#42 was weighed on Quick-Weigh at 14:00, after it went back on RCOI-5", counted=30.08,
          by="13:06")


def _off_for_good(back_on):
    """#42 went back on at 70% and came off again at 80%, at 14:10, for #300."""
    back_on.swap(42)
    back_on.at("13:43").tick("PRINTING", 0.70)
    back_on.at("14:10").tick("PAUSED", 0.80)
    back_on.figures[0.80] = {4: 70.0, 6: 60.0, 7: 17.0}
    back_on.swap(300)
    return back_on.at("14:12").tick("PRINTING", 0.80)


def test_weighed_after_it_came_off_for_good_counts_both_its_stretches(back_on):
    p = _off_for_good(back_on)
    p.at("14:20").weigh(42, 900.0)
    _finish(p)
    assert (p.card, p.rest) == (None, None)
    assert (p.used(42), p.used(229), p.used(300)) == (100.0, 37.92, 19.28)
    assert p.ledger["counted"] == 42.08
    (line,) = p.said("wasn't charged")
    assert "It left RCOI-5 at a swap (at 14:10) and was weighed on Quick-Weigh at 14:20" in line


def test_weighed_between_its_stretches_is_no_doubt_of_the_second(back_on):
    """The weighing at 13:41 was before #42 went back on: its 12 g from 70% to 80% are owed."""
    back_on.at("13:41").weigh(42, 900.0)
    p = _finish(_off_for_good(back_on.at("13:42")))
    assert (p.card, p.rest, p.used(42)) == (None, None, 112.0)
    assert p.ledger["counted"] == 30.08


def test_unread_at_its_charge_it_owes_only_what_no_scale_counted(back_on, monkeypatch):
    """Weighed while it was off its head: the row asks for its last stretch, not the first."""
    back_on.at("13:41").weigh(42, 900.0)
    back_on.at("13:42").swap(42)
    back_on.at("13:43").tick("PRINTING", 0.70)
    _unread_at_its_charge(monkeypatch, 42)
    p = _finish(back_on)
    assert [(r["sid"], r["grams"]) for r in p.rest["spools"]] == [(42, 26.28)]
    assert p.ledger["counted"] == 30.08


# =========================================================================== #
# Every reason why FCC still asks                                             #
# =========================================================================== #

def test_the_heads_werent_read_when_the_print_ended(swapped):
    p = swapped.at("15:00").tick("PRINTING", 0.99)
    p.sm.list_reads_fail = True
    p.during = lambda: setattr(p.sm, "list_reads_fail", False)
    p.tick("FINISHED", 1.0)
    _asks(p, "FCC read no spool on the toolheads when the print ended")


def test_its_rows_warn_of_a_weighing_all_the_same(swapped):
    """#42 was zeroed after it came off, and #243 went on the scale as the print ran on. The card of a
    failed read filled in both rows whole with no word of it, and a Confirm counted them twice."""
    p = swapped.at("13:12")
    p.weigh(42, 0.0)
    p.at("13:20").tick("PRINTING", 0.50).weigh(243, 847.3)
    p.at("15:00").tick("PRINTING", 0.99)
    p.sm.list_reads_fail = True
    p.during = lambda: setattr(p.sm, "list_reads_fail", False)
    p.tick("FINISHED", 1.0)
    rows = {r["sid"]: (r["grams"], r.get("prefill"), (r.get("weighed") or {}).get("known_order"))
            for r in p.card["spools"]}
    assert rows == {42: (30.08, 0.0, True), 229: (54.2, None, None), 243: (75.32, 75.32, False),
                    231: (21.9, None, None)}


def test_a_head_changed_on_spoolmans_own_page(swapped):
    """FCC was told of RCOI-5's change, and RCOI-7's only shows in its spool at the end."""
    swapped.put(243, "CR-CT-2-R1")
    swapped.put(300, "RCOI-7")
    _asks(_finish(swapped), "a change on RCOI-7 has no answer")


def test_two_spools_on_the_head_at_the_end(swapped):
    swapped.put(229, "CR-CT-2-R1")
    swapped.put(42, "RCOI-5")
    swapped.put(300, "RCOI-5")
    _asks(_finish(swapped), "#42 and #300 were on RCOI-5 when the print ended, and you had named #229")


def test_the_heads_as_the_next_print_found_them(swapped):
    """The end went by unseen, and job 1143 is printing: the reason says when FCC looked."""
    p = swapped.at("15:00").tick("PRINTING", 0.99)
    p.put(229, "CR-CT-2-R1")
    p.put(300, "RCOI-5")
    heads = {"heads": print_deduct._capture_print_heads(INDX, "http://fb"), "source": "job_change", "at_s": p.now}
    print_deduct.deduct_completed_print(
        INDX, "/usb/BRACKET.BGC", 1142, start_spools={"4": 42, "6": 243, "7": 231},
        swap_log=print_monitor._PRINT_TRACKER[INDX]["swap_log"], end_heads=heads)
    _asks(p, "#300 was on RCOI-5 when the next print started, and you had named #229")


def test_the_old_spool_was_ejected_before_the_new_one_was_scanned(p):
    """RCOI-5 stood idle while the INDX printed on: no read of #42 as it came off, so a weight
    changed on Spoolman's own page since would go unseen."""
    p.tick("PRINTING", 0.10)
    p.at("13:10").put(42, "CR-CT-2-R1")
    p.at("13:12").tick("PRINTING", 0.42)
    p.swap(229)
    _asks(_finish(p), "FCC didn't see what #42 had used when it came off RCOI-5")


def test_the_new_spool_was_weighed_while_fcc_couldnt_see_the_print(swapped):
    _lose_sight(swapped)
    swapped.at("14:30").weigh(229, 930.0)
    _asks(_ends_unseen(swapped), "#229 was weighed on Quick-Weigh at 14:30, while FCC had it on RCOI-5")


def test_the_old_spool_zeroed_while_fcc_couldnt_see_the_print_is_no_doubt(swapped):
    """It had come off before that, so the scale counted its whole share."""
    _lose_sight(swapped)
    swapped.at("14:30").weigh(42, 0.0)
    p = _ends_unseen(swapped)
    assert (p.used(42), p.used(229), p.card, p.rest) == (1000.0, 64.2, None, None)


def test_a_spool_that_went_onto_a_head_that_was_empty(p):
    """RCOI-7 held nothing when the print started, so its grams go to the spool on it at the
    end: #42, which printed on RCOI-5 before."""
    p.put(243, "CR-CT-2-R1")
    p.at("13:00").tick("PRINTING", 0.10)
    p.at("13:06").tick("ATTENTION", 0.42)
    p.at("13:08").swap(229)
    assert p.load(42, pos=6) is None
    p.at("13:09").tick("PRINTING", 0.42)
    _asks(_finish(p), "#42 printed on RCOI-7 and RCOI-5")


def test_one_change_fcc_couldnt_see_and_one_it_could(p):
    """#229 went on while the printer was out of sight, #300 at the pause at 70%: the split at
    70% stands on nothing, so the card fills in none of the three."""
    p.tick("PRINTING", 0.10)
    p.at("13:05").tick("PRINTING", 0.30)
    _lose_sight(p, "13:06")
    p.swap(229)
    p.at("13:30").tick("PRINTING", 0.42)
    p.at("13:40").tick("ATTENTION", 0.70)
    p.at("13:42").swap(300)
    p.at("13:43").tick("PRINTING", 0.70)
    p.figures[0.30] = {4: 20.0, 6: 20.0, 7: 5.0}
    card = _asks(_finish(p), "FCC couldn't see the printer when RCOI-5's spool changed")
    assert card["unresolved_usage"] == {"4": 84.28} and [r["sid"] for r in card["spools"]] == [243, 231]
    assert [s["sid"] for s in card["unresolved_sets"]["4"]] == [42, 229, 300]
