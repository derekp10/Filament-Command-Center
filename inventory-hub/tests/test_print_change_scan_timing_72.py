"""Group 72: when a label scanned as the print runs was meant for.

It may come late, for the stop the print went on from; early, for the one it comes to; or be a slip,
put right at once. FCC took a label read a minute before the second color change for a slip put
right: the spool in between was charged nothing and the other one all of it, with no card. A label
read early for another toolhead split that one at the stop before.

Found by the last outside look at Group 72 (2026-12-28).
"""
from __future__ import annotations

import pytest

import print_deduct
import print_monitor
from test_print_change_deduct_72 import (  # noqa: F401  (the fixtures)
    INDX, JOB, SNOW, WHITE, _blind, _finish, _isolated, _shown, p)

# What RCOI-5's file figures give each spool of two stops, at 42% and at 70%.
UP_TO_42, FROM_42_TO_70, FROM_70 = 30.08, 27.92, 26.28


@pytest.fixture
def two_pauses(p):
    """The print stops at 42% (13:06 to 13:09) and at 70% (13:40 to 13:45)."""
    def go(at_42=None, after_42=None, before_70=None, at_70=None, after_70=None):
        p.at("13:00").tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
        for clock, act, then in (("13:07", at_42, ("13:09", "PRINTING", 0.42)), ("13:10", after_42, None),
                                 ("13:39", before_70, ("13:40", "PAUSED", 0.70)), ("13:42", at_70, ("13:45", "PRINTING", 0.70)),
                                 ("13:46", after_70, None)):
            p.at(clock)
            if clock == "13:39":
                p.tick("PRINTING", 0.69)
            if act:
                act()
            if then:
                p.at(then[0]).tick(*then[1:])
        return _finish(p)
    p.spool(42)["used_weight"] = 0.0
    p.figures[0.69] = {4: 57.0, 6: 52.0, 7: 15.0}
    p.go = go
    return p


def _left_open(p, sid, told, pos=4):
    """`sid`'s label is scanned, and the question closed, or answered "Not sure"."""
    def act():
        change = p.load(sid, pos)
        if told:
            p.answer(change, told)
    return act


def _rows(p):
    rows = p.card["spools"]
    assert len({r["sid"] for r in rows}) == len(rows), rows
    return {r["sid"]: r["grams"] for r in rows}


TOLD = pytest.mark.parametrize("told", [None, "not_sure"], ids=["closed", "not sure"])


# =========================================================================== #
# The same toolhead: there and back, and a third spool                         #
# =========================================================================== #

@TOLD
@pytest.mark.parametrize("first", ["at_42", "after_42"])
@pytest.mark.parametrize("second", ["before_70", "at_70"])
def test_the_first_spool_read_again_for_the_next_change_leaves_the_one_between_its_grams(two_pauses, first, second, told):
    """#42, #229 from 42% on, #42 again from 70% on: #42's label is read a minute before that stop, or at it."""
    p = two_pauses
    p.go(**{first: _left_open(p, 229, told), second: _left_open(p, 42, told)})
    assert (p.used(42), p.used(229)) == (0.0, 10.0)             # nothing before a person says so
    assert _rows(p) == {42: round(UP_TO_42 + FROM_70, 2), 229: FROM_42_TO_70, 243: 75.32, 231: 21.9}


@TOLD
def test_a_third_spool_read_early_is_asked_about_from_the_one_it_follows(two_pauses, told):
    """The question named #42, which had come off long before, and never #229."""
    p, asked = two_pauses, []

    def third():
        asked.append(p.load(300))
        p.answer(asked[0])
    p.go(at_42=_left_open(p, 229, told), before_70=third)
    assert [(c["from_sid"], c["to_sid"], c["where"], c["since"]) for c in asked] == [(229, 300, "printing", 0.42)]
    assert p.card["asks_because"] == "a change on RCOI-5 has no answer"
    assert _rows(p) == {42: UP_TO_42, 229: 26.92, 300: 27.28, 243: 75.32, 231: 21.9}        # at 69%, as answered


@pytest.mark.parametrize("sid, used", [(42, {42: 84.28, 229: 10.0}), (300, {42: 30.08, 229: 10.0, 300: 59.2})])
def test_told_that_the_one_between_was_never_on_it_there_is_no_card(two_pauses, sid, used):
    """"FCC had it wrong": on it all along, or since the stop #229 was scanned at. That answers for #229's scan too."""
    p = two_pauses
    p.go(at_42=_left_open(p, 229, None), before_70=lambda: p.answer(p.load(sid), "out_of_date"))
    assert p.card is None and p.rest is None, p.card
    assert {s: p.used(s) for s in used} == used


def test_told_that_the_spool_has_been_on_it_since_an_earlier_stop_answers_for_that_stop(two_pauses):
    """#229 went on at 42%, unanswered, and #300's label was read there by mistake at 70%, unanswered too."""
    p = two_pauses
    p.go(at_42=lambda: p.load(229), at_70=lambda: p.load(300),
         after_70=lambda: p.at("13:59").answer(p.load(229), "out_of_date"))
    assert p.card is None and p.rest is None, p.card
    assert (p.used(42), p.used(229), p.used(300)) == (30.08, 64.2, 5.0)


def test_since_a_scan_with_no_stop_near_it_is_a_place_too(p):
    """#229's label was read at 42% as it printed: only an answer could say what that meant."""
    p.at("13:00").tick("PRINTING", 0.10).at("13:20").tick("PRINTING", 0.42).load(229)
    p.at("13:40").tick("PAUSED", 0.70).at("13:41")
    assert "#300 has been on it since ~42% of job 1142" in p.answer(p.load(300), "out_of_date")["msg"]
    p.at("13:45").tick("PRINTING", 0.70)
    _finish(p)
    assert p.card is None and p.rest is None, p.card
    assert (p.used(42), p.used(229), p.used(300)) == (992.28, 10.0, 59.2)


# =========================================================================== #
# A slip                                                                       #
# =========================================================================== #

@pytest.mark.parametrize("scanned, on, back, slip", [
    ("13:08", "13:09", "13:13", True), ("13:08", "13:09", "13:15", False),      # at the prompt, and the print goes on
    ("13:08", "13:25", "13:29", True), ("13:08", "13:25", "13:31", False),      # ... a while later
    ("13:30", "13:09", "13:34", True), ("13:30", "13:09", "13:36", False),      # as it prints on
])
def test_a_scan_put_right_within_five_minutes_is_a_slip(p, scanned, on, back, slip):
    """Of the scan, or of the print going on with that spool."""
    p.spool(42)["used_weight"] = 0.0
    p.at("13:00").tick("PRINTING", 0.10).at("13:06").tick("ATTENTION", 0.42)
    for clock, sid in ((scanned, 229), (back, 42)):
        if clock > on and p.state != "PRINTING":
            p.at(on).tick("PRINTING", 0.42)
        change = p.at(clock).load(sid)
    line = f"RCOI-5: {WHITE} is back on it during job 1142, so FCC takes the scan of {SNOW} as a slip and asks nothing about it."
    assert (change is None, any(line in _shown(m) for _c, m, _hex in p.log)) == (slip, slip), p.log
    assert bool(p.said("its earlier change")) is not slip
    _finish(p)
    assert (p.card is None, p.used(42)) == (slip, 84.28 if slip else 0.0)


@pytest.mark.parametrize("back, told, used", [
    ("13:09", "slip", 84.28), ("14:30", "out_of_date", 84.28), ("14:30", None, 0.0), ("14:30", "not_sure", 0.0)])
def test_a_scan_as_it_prints_with_no_stop_yet_may_have_been_the_right_one(p, back, told, used):
    """No spool goes on a moving toolhead, but #229 may have been on it all along, and #42's label be read for a stop
    that comes: put right late, FCC asks once more."""
    p.spool(42)["used_weight"] = 0.0
    p.at("13:00").tick("PRINTING", 0.10).at("13:05").load(229)
    change = p.at(back).tick("PRINTING", 0.80 if back > "14" else 0.15).load(42)
    assert (change is None) == (told == "slip")
    if change:
        assert (change["from_sid"], change["to_sid"], change["since"]) == (229, 42, None)       # "on it all along"
        if told:
            p.answer(change, told)
    _finish(p)
    asks = told in (None, "not_sure")
    assert (p.used(42), p.used(229), p.rest) == (used, 10.0, None)
    assert (p.card["unresolved_usage"] if asks else p.card) == ({"4": 84.28} if asks else None)


@pytest.mark.parametrize("told", [None, "out_of_date"])
def test_the_right_label_read_late_and_then_the_wrong_one_for_the_next_stop(two_pauses, told):
    """#300 goes on at 42%, where #229's label is read by mistake and answered. #300's own is read at 13:30, its question
    closed, and #229's again just before the stop at 70%, where it goes on. Taken for a slip, #300's 27.92 g went to
    #229 with no card."""
    p = two_pauses

    def again():
        change = p.load(229)
        assert (change["from_sid"], change["to_sid"], change["since"]) == (300, 229, 0.42)
        if told:
            p.answer(change, told)
    p.go(at_42=lambda: p.swap(229), after_42=lambda: p.at("13:30").tick("PRINTING", 0.60).load(300), before_70=again)
    if told:
        assert p.card is None and p.rest is None, p.card        # "#229 has been on it since ~42%"
        assert (p.used(42), p.used(229), p.used(300)) == (30.08, 64.2, 5.0)
    else:
        assert p.card["unresolved_usage"] == {"4": 84.28} and (p.used(229), p.used(300)) == (10.0, 5.0), p.card


@pytest.mark.parametrize("back, slip", [("13:33", True), ("14:20", False)])
def test_a_scan_after_a_stretch_fcc_missed_may_have_been_its_stops(p, back, slip):
    """FCC couldn't see the printer from 13:01 to 13:29, and #229 may have gone on at a stop then."""
    p.spool(42)["used_weight"] = 0.0
    p.at("13:00").tick("PRINTING", 0.10)
    for clock in ("13:01", "13:02", "13:28"):
        p.at(clock).tick(None)
        p.state = None
        print_monitor._track_print_edge(INDX, None, "http://fb")
    p.at("13:29").tick("PRINTING", 0.40).at("13:30").load(229)
    change = p.at(back).load(42)
    assert (change is None) is slip
    _finish(p)
    assert (p.card is None) is slip


# =========================================================================== #
# Another toolhead's stop: which one a label is for                            #
# =========================================================================== #

@TOLD
@pytest.mark.parametrize("scanned, cut", [("13:10", 0.42), ("13:30", 0.42), ("13:39", 0.70)],
                         ids=["just after the stop at 42%", "long after it", "just before the one at 70%"])
def test_a_label_nobody_answered_for_is_its_nearest_stops(two_pauses, scanned, cut, told):
    """#229 went on RCOI-5 at 42%, answered. #300's label is read for RCOI-7 as the print runs, and the
    print stops once more, at 70%: the card fills in RCOI-7 split where the label was for."""
    p = two_pauses
    act = _left_open(p, 300, told, 6)
    p.go(at_42=lambda: p.swap(229), **{
        "13:10": {"after_42": act}, "13:39": {"before_70": act},
        "13:30": {"after_42": lambda: (p.at("13:30").tick("PRINTING", 0.60), act())}}[scanned])
    at_cut = {0.42: 31.6, 0.70: 52.7}[cut]
    assert _rows(p) == {42: UP_TO_42, 229: 54.2, 243: at_cut, 300: round(75.32 - at_cut, 2), 231: 21.9}


@TOLD
@pytest.mark.parametrize("seen", [True, False], ids=["FCC saw the stop", "seconds before FCC looks"])
@pytest.mark.parametrize("end", ["FINISHED", "STOPPED"])
def test_a_label_read_early_and_changed_again_at_the_stop_it_was_for(two_pauses, told, seen, end):
    """#229's label is read by mistake just before the stop at 70%, and #300's there: #42 printed up to 70%, and #229 nothing.
    The card had #42 off at 42%, and filled in 27.92 g for #229."""
    p = two_pauses
    p.at("13:00").tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42).at("13:09").tick("PRINTING", 0.42)
    p.at("13:39:30").tick("PRINTING", 0.69).at("13:39:40")
    _left_open(p, 229, told)()
    p.at("13:40")
    if seen:
        p.tick("PAUSED", 0.70)
    else:
        p.state = "PAUSED"
    p.at("13:40:05")
    _left_open(p, 300, told)()
    p.tick("PAUSED", 0.70).at("13:45").tick("PRINTING", 0.70)
    if end == "FINISHED":
        _finish(p)
        rows = {42: 58.0, 229: 0.0, 300: FROM_70}
    else:
        p.usage = {4: 67.0, 6: 60.0, 7: 17.0}
        p.at("13:55").tick("STOPPED", 0.80)
        rows = {42: 58.0, 229: 0.0, 300: 9.0}
    got = _rows(p)
    assert {s: got.get(s, 0.0) for s in rows} == rows, p.card


@pytest.mark.parametrize("sid", [42, 243])
def test_the_spool_that_left_at_the_later_stop_was_on_its_head_till_then(two_pauses, sid):
    """Weighed at 13:20: on RCOI-5 #42 had come off at 42%, and the scale counted what it printed. #243 was
    still on RCOI-7, whose label was read just before the stop at 70%."""
    p = two_pauses
    p.go(at_42=lambda: p.swap(229), after_42=lambda: p.at("13:20").weigh(sid, 860.0), before_70=lambda: p.load(300, 6))
    row = next(r for r in p.card["spools"] if r["sid"] == sid)
    assert (row["grams"], row["prefill"]) == {42: (30.08, 0.0), 243: (52.7, 52.7)}[sid]
    assert ("while FCC still had it on RCOI-7" in row["weighed"]["words"]) == (sid == 243), row


def test_a_label_read_early_stays_that_stops_when_its_head_changes_again(two_pauses):
    """#300 for RCOI-7, read just before the stop at 70%, and #229 over it at one at 80%, neither answered."""
    p = two_pauses
    p.figures[0.80] = {4: 67.0, 6: 60.0, 7: 17.0}

    def at_80():
        p.at("13:55").tick("PAUSED", 0.80).at("13:56").load(229, 6)
        p.at("13:58").tick("PRINTING", 0.80)
    p.go(at_42=lambda: None, before_70=lambda: p.load(300, 6), after_70=at_80)
    assert _rows(p) == {42: 84.28, 243: 52.7, 300: 7.3, 229: 15.32, 231: 21.9}


@TOLD
@pytest.mark.parametrize("path_g", [0, 2.0])
def test_a_label_read_early_for_the_first_stop_is_that_stops(p, told, path_g, monkeypatch):
    """With no stop before it: the card asked with empty boxes, as for a record put right. It ran out there,
    so what was left in the printer's path is #42's."""
    monkeypatch.setattr(print_deduct.config_loader, "load_config", lambda: {"path_filament_g": {INDX: path_g}})
    p.at("13:00").tick("PRINTING", 0.10).at("13:04")
    _left_open(p, 229, told)()
    p.at("13:06").tick("ATTENTION", 0.42).at("13:09").tick("PRINTING", 0.42)
    _finish(p)
    assert _rows(p) == {42: UP_TO_42 + path_g, 229: 54.2, 243: 75.32, 231: 21.9}


@pytest.mark.parametrize("stop, left", [("ATTENTION", 2.0), ("PAUSED", 0.0)])
def test_answered_at_the_stop_a_label_was_read_early_for(p, stop, left, monkeypatch):
    """#229's label is read a minute before #42 runs out, and the question answered at the prompt: #42 is charged up to
    the stop, with what was left in the printer's path. A plain pause leaves nothing there."""
    monkeypatch.setattr(print_deduct.config_loader, "load_config", lambda: {"path_filament_g": {INDX: 2.0}})
    p.spool(42)["used_weight"] = 0.0
    p.at("13:00").tick("PRINTING", 0.10).at("13:05")
    change = p.load(229)
    p.at("13:06").tick(stop, 0.42).at("13:07").answer(change)
    p.at("13:09").tick("PRINTING", 0.42)
    _finish(p)
    assert p.card is None and (p.used(42), p.used(229)) == (UP_TO_42 + left, 64.2), p.card


def test_two_run_outs_within_a_percent_each_leave_the_printers_path_to_their_spool(p, monkeypatch):
    """#42 runs out at 42%. Half an hour later that slow print is still at 42% as #300's label is read, and
    #229 runs out a minute after that, at 43%."""
    monkeypatch.setattr(print_deduct.config_loader, "load_config", lambda: {"path_filament_g": {INDX: 2.0}})
    p.spool(42)["used_weight"] = 0.0
    p.figures[0.43] = {4: 31.08, 6: 32.6, 7: 9.5}
    p.at("13:00").tick("PRINTING", 0.10).at("13:06").tick("ATTENTION", 0.42).at("13:07").swap(229)
    p.at("13:09").tick("PRINTING", 0.42).at("13:39")
    change = p.load(300)
    p.at("13:40").tick("ATTENTION", 0.43).at("13:41").answer(change)
    p.at("13:43").tick("PRINTING", 0.43)
    _finish(p)
    assert p.card is None and (p.used(42), p.used(229), p.used(300)) == (32.08, 13.0, 58.2), p.card


def test_a_label_read_long_before_the_first_stop_has_no_place(p):
    p.at("13:00").tick("PRINTING", 0.10).at("13:01").load(229)
    p.at("13:20").tick("ATTENTION", 0.42).at("13:25").tick("PRINTING", 0.42)
    _finish(p)
    assert p.card["unresolved_usage"] == {"4": 84.28}


# =========================================================================== #
# A spool with an open question, at a later prompt                              #
# =========================================================================== #

@TOLD
@pytest.mark.parametrize("meanwhile", [(), (300,), (229, 300)], ids=["left alone", "off and on", "another label by mistake"])
@pytest.mark.parametrize("scanned", ["13:07", "13:10"], ids=["at the pause", "after it"])
def test_cancelled_at_a_later_prompt_the_card_asks_about_both_spools(p, scanned, meanwhile, told):
    """#300 went on RCOI-5 at 42% and its question is open. RCOI-7 runs out at 70%, and #300 is moved off
    RCOI-5 and back there before FCC reads the heads: the card gave #42 the whole 58 g, with not a word of #300."""
    p.at("13:00").tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
    for clock in ("13:07", "13:09", "13:10"):
        p.at(clock)
        if clock == "13:09":
            p.tick("PRINTING", 0.42)
        elif clock == scanned:
            _left_open(p, 300, told)()
    p.at("13:40:50").tick("PRINTING", 0.70)
    p.at("13:41").state = "ATTENTION"
    if meanwhile:
        p.put(300, "CR-CT-2-R1")
    for sid in meanwhile:
        p.load(sid)
    p.tick("ATTENTION", 0.70)
    p.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p.at("13:50").tick("STOPPED", 0.70)
    if scanned == "13:07" or len(meanwhile) == 2:       # recorded by the resume, or by the next scan: its split is filled in
        assert _rows(p) == {42: UP_TO_42, 300: FROM_42_TO_70, 243: 52.7, 231: 15.3}
    else:
        assert p.card["unresolved_usage"] == {"4": 58.0}, p.card["spools"]
        assert {s["sid"] for s in p.card["unresolved_sets"]["4"]} == {42, 300}


# =========================================================================== #
# "It came off at that pause", told once the print has stopped again            #
# =========================================================================== #

UNSURE = ("The print has stopped again since FCC asked, so it can't tell at which stop: the print's review asks how to split "
          "RCOI-7's grams.")


@pytest.mark.parametrize("told", ["at_70", "after_70"])
@pytest.mark.parametrize("scanned", ["13:30", "13:39"])
def test_told_after_another_stop_fcc_asks_at_which_one(two_pauses, scanned, told):
    """The label was read for the stop at 70%, and the question, about the one at 42%, was still on the
    screen when the spool was changed there: a yes said 42%, and #243 was charged 21 g too little."""
    p, asked = two_pauses, []

    def scan():
        p.at(scanned)
        asked.append(p.load(300, 6))

    def tell():
        assert UNSURE in p.answer(asked[0])["msg"]
    p.go(at_42=lambda: p.swap(229), **{"after_42" if scanned == "13:30" else "before_70": scan, told: tell})
    assert (asked[0]["where"], asked[0]["progress"]) == ("last_pause", 0.42)
    assert p.card["asks_because"] == "FCC can't tell at which stop RCOI-7's spool changed"
    assert "(#243 to #300 at one of its stops), so FCC can't tell where: split" in p.card["unresolved_notes"]["6"]
    assert p.card["unresolved_usage"] == {"6": 75.32} and (p.used(243), p.used(300)) == (100.0, 5.0)


@pytest.mark.parametrize("told", ["13:43", "13:47"], ids=["out of sight", "back in sight"])
@pytest.mark.parametrize("scanned, asks", [("13:10", False), ("13:30", True)])
def test_told_after_a_stretch_fcc_missed_it_may_have_stopped_there(two_pauses, scanned, asks, told):
    """The stop at 70%, which the label was read for, came while the printer didn't answer FCC. A yes given after it
    said 42%, and #42 was charged 28 g too little, with no card. A label read just after the first stop is that one's."""
    p = two_pauses
    p.at("13:00").tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42).at("13:09").tick("PRINTING", 0.42)
    change = p.at(scanned).load(229)
    assert (change["where"], change["progress"]) == ("last_pause", 0.42)
    _blind(p, "13:40", "13:41", "13:42")
    if told == "13:47":
        p.at("13:46").tick("PRINTING", 0.70)
    said = p.at(told).answer(change)["msg"]
    assert ("FCC lost sight of the print since it asked, so it can't tell at which stop: the print's review asks how to split "
            "RCOI-5's grams." in said) is asks, said
    p.at("13:48").tick("PRINTING", 0.70)
    _finish(p)
    if asks:
        assert p.card["asks_because"] == "FCC can't tell at which stop RCOI-5's spool changed"
        assert p.card["unresolved_usage"] == {"4": 84.28} and (p.used(42), p.used(229)) == (0.0, 10.0)
    else:
        assert p.card is None and p.rest is None and (p.used(42), p.used(229)) == (30.08, 64.2), p.card


@pytest.mark.parametrize("scanned, told", [("after_42", "after_70"), ("after_42", "at_70"), ("before_70", None)])
def test_told_in_time_or_of_a_scan_just_after_the_stop_it_is_that_one(two_pauses, scanned, told):
    p, asked = two_pauses, []

    def scan():
        asked.append(p.load(300, 6))
        if not told:
            p.answer(asked[0])
    p.go(at_42=lambda: p.swap(229), **{scanned: scan, **({told: lambda: p.answer(asked[0])} if told else {})})
    assert p.card is None and p.rest is None, p.card
    assert (p.used(243), p.used(300)) == (131.6, 48.72)


@pytest.mark.parametrize("told", ["before_70", "at_70", "after_70"])
def test_it_came_off_here_is_taken_at_its_word_whenever_it_is_told(two_pauses, told):
    """Nothing was recorded that it could be mixed up with: RCOI-5's change at 42% is another one."""
    p, asked = two_pauses, []

    def scan():
        asked.append(p.load(300))
        if told == "before_70":
            p.answer(asked[0])
    p.go(at_42=lambda: p.swap(229), before_70=scan,
         **({told: lambda: p.answer(asked[0])} if told != "before_70" else {}))
    assert asked[0]["where"] == "printing" and p.card is None and p.rest is None, p.card
    at = 57.0 if told == "before_70" else 58.0          # as the print stood then, or at the stop the label was for
    assert (p.used(42), p.used(229), p.used(300)) == (30.08, round(10 + at - 30.08, 2), round(5 + 84.28 - at, 2))


# =========================================================================== #
# What an answer promises                                                     #
# =========================================================================== #

def _out_of_sight(p):
    """FCC doesn't see RCOI-5's first change: the printer doesn't answer from 13:20 to 13:29."""
    p.at("13:00").tick("PRINTING", 0.10)
    _blind(p, "13:01", "13:02", "13:28")
    return p.at("13:29").tick("PRINTING", 0.42).at("13:30")


def _at_an_unsure_stop(p):
    """RCOI-5's label is read long after the stop at 42%, and the question answered at the one at 60%."""
    p.at("13:00").tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42).at("13:09").tick("PRINTING", 0.42)
    return p.at("13:20")


def _begun_out_of_sight(p):
    """FCC first sees the print at 10%, five minutes after its last look before."""
    p.job = JOB - 1
    p.tick("IDLE", 0.0)
    _blind(p, "13:01", "13:02", "13:03")
    p.job = JOB
    return p.at("13:05").tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42).at("13:07")


def test_fcc_had_it_wrong_leaves_it_open_at_which_stop(p):
    """#300 took #42's place, not #229, at 42% or at 60%: FCC said that the review asks, and then split the toolhead at 42%."""
    p.spool(42)["used_weight"] = 0.0
    p.figures[0.60] = {4: 48.0, 6: 43.0, 7: 13.0}
    first = _at_an_unsure_stop(p).load(229)
    p.answer(first and p.at("13:30").tick("PAUSED", 0.60).at("13:31") and first)
    p.at("13:35").tick("PRINTING", 0.60).at("13:40").tick("PAUSED", 0.70).at("13:41")
    msg = p.answer(p.load(300), "out_of_date")["msg"]
    p.at("13:45").tick("PRINTING", 0.70)
    assert _finish(p).card["asks_because"] == "FCC can't tell at which stop RCOI-5's spool changed"
    assert msg.endswith(" FCC can't tell where an earlier change on RCOI-5 was, so the print's review asks how to split its grams.")


def test_a_second_label_undone_leaves_the_first_ones_place(p):
    """#229's label is read at 50% and #300's at 53%. Undone, the open change was said to be at 53%."""
    p.figures.update({0.50: {4: 40.0, 6: 36.0, 7: 11.0}, 0.53: {4: 42.4, 6: 38.0, 7: 11.6}})
    p.at("13:00").tick("PRINTING", 0.10).at("13:20").tick("PRINTING", 0.50)
    first = p.load(229)
    p.at("13:23").tick("PRINTING", 0.53)
    second = p.load(300)
    assert (first["progress"], second["progress"], second["from_sid"]) == (0.50, 0.53, 42)
    p.put(229, "RCOI-5")
    assert print_monitor.take_back_head_change(INDX, JOB, second["key"]) == "dropped"
    (open_,) = print_monitor._PRINT_TRACKER[INDX]["pending_changes"]
    assert (open_["to_sid"], open_["progress"], open_["at"]) == (229, 0.50, open_["noted_at"])


def test_weighed_after_a_change_fcc_didnt_see_the_answer_says_what_the_review_asks(p):
    """The change it answers for is no "earlier" one."""
    change = _out_of_sight(p).load(229)
    p.at("13:31").weigh(229, 900.0)
    assert p.at("13:32").answer(change, "out_of_date")["msg"].endswith(
        " It was weighed at 13:31, while it was on RCOI-5, so the print's review asks how much of this print that counted.")


def _while_out_of_sight(p):
    """The printer doesn't answer from 13:01 to 13:03, and #229's label is read at 13:04."""
    _blind(p, "13:01", "13:02", "13:03")
    p.at("13:04").load(229)
    p.at("13:06").tick("PAUSED", 0.42)


def _left_for_the_review(p):
    p.at("13:06").tick("PAUSED", 0.42).at("13:08")
    p.answer(p.load(229), "not_sure")


def _two_labels(p):
    """#229's label is read a minute early, and #300's at the stop: only that question is still open."""
    p.at("13:05").load(229)
    p.at("13:06").tick("PAUSED", 0.42).at("13:08").load(300)


def _at_the_stop_before(p):
    """#229's label is read long after the stop at 42%, and the print stops at 60% with its question open."""
    p.at("13:06").tick("PAUSED", 0.42).at("13:09").tick("PRINTING", 0.42)
    p.at("13:20").load(229)
    p.at("13:30").tick("PAUSED", 0.60)


@pytest.mark.parametrize("before, can", [(_while_out_of_sight, False), (_left_for_the_review, False), (_two_labels, False),
                                         (_at_the_stop_before, False), (lambda p: _begun_out_of_sight(p).load(229), False),
                                         (lambda p: (p.at("13:06").tick("PAUSED", 0.42), p.load(229)), True)],
                         ids=["not seen", "Not sure", "an earlier change has no answer", "at which stop",
                              "the print's start", "still open"])
def test_the_resume_says_so_only_where_an_answer_can_still_settle_it(p, before, can):
    """It said that the review asks "if nobody answers first" where the question was gone, or the review asks anyway."""
    p.at("13:00").tick("PRINTING", 0.10)
    before(p)
    p.log.clear()
    p.at("13:35").tick("PRINTING", 0.60)
    (line,) = p.said("resumed job")
    assert line.endswith(" its review asks when the print ends, if the print used it"
                         + (" and nobody answers first." if can else ".")), line


@pytest.mark.parametrize("answer", ["came_off", "out_of_date"])
@pytest.mark.parametrize("before,why", [
    (_out_of_sight, "FCC can't tell where an earlier change on RCOI-5 was"),
    (_at_an_unsure_stop, "FCC can't tell where an earlier change on RCOI-5 was"),
    (_begun_out_of_sight, "FCC couldn't see the printer when this print started"),
], ids=["not seen", "at which stop", "the print's start"])
def test_an_answer_promises_no_split_where_the_review_will_ask(p, before, why, answer):
    """It said "FCC splits RCOI-5's grams there when the print ends", and the print's end opened a card."""
    p.spool(42)["used_weight"] = 0.0
    p.figures[0.60] = {4: 48.0, 6: 43.0, 7: 13.0}
    first = before(p).load(229)
    if before is _at_an_unsure_stop:
        p.at("13:30").tick("PAUSED", 0.60).at("13:31")
    p.answer(first)
    p.at("13:35").tick("PRINTING", 0.60).at("13:40").tick("PAUSED", 0.70).at("13:41")
    msg = p.answer(p.load(300), answer)["msg"]
    p.at("13:45").tick("PRINTING", 0.70)
    asks = "the print's review asks how to split its grams."
    if _finish(p).card and p.card.get("asks_because"):
        assert msg.endswith(f" {why}, so {asks}"), msg
    else:
        assert asks not in msg and p.used(300) > 10.0, msg
