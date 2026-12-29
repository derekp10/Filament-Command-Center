"""Group 72: a label scanned onto the wrong toolhead at a run-out, the question about it answered,
and all of it put right at that stop. Nothing printed in between, so the card and the charge are what
they would have been without the mistake. And a spool FCC was told right about at a stop and weighed
there, whose replacement is scanned only once the print has gone on.

Found by the last outside look at Group 72 (2026-12-28).
"""
from __future__ import annotations

import pytest

import print_deduct
import print_monitor
from test_print_change_deduct_72 import (  # noqa: F401  (the fixtures)
    AT, INDX, _finish, _isolated, p, ran_out)


@pytest.fixture(params=[0, 2.0], ids=["", "with a path remnant"])
def path_g(request, monkeypatch):
    monkeypatch.setattr(print_deduct.config_loader, "load_config", lambda: {"path_filament_g": {INDX: request.param}})
    return request.param


def _put_right(p, wrong, order, told):
    """`wrong`'s label is read on RCOI-7 (#243's) instead of RCOI-5, and the question answered. Then the
    right label on RCOI-5, #229's, and #243's back on RCOI-7, `told` about that one."""
    p.swap(wrong, pos=6)
    if wrong != 229:
        p.load(wrong, pos=7)            # back on its own toolhead: FCC never had another there
    for pos in order:
        change = p.load(229 if pos == 4 else 243, pos)
        if pos == 4 or told:
            p.answer(change, "came_off" if pos == 4 else told)


def _undo(p, change, back):
    """Undo Last Move of `change`'s scan: `back` is on RCOI-5 again."""
    p.put(change["to_sid"], "CR-CT-2-R1")
    p.put(back, "RCOI-5")
    return print_monitor.take_back_head_change(INDX, change["job_id"], change["key"])


@pytest.mark.parametrize("stops", [1, 2])
@pytest.mark.parametrize("looks", [1, 2], ids=["undone at once", "read by FCC first"])
@pytest.mark.parametrize("end", ["FINISHED", "STOPPED"])
def test_a_label_read_just_before_a_stop_and_undone_at_it_changed_nothing(p, stops, looks, end):
    """The heads read at the stop have #229, and the resume's have #42: that was recorded as a change, and a print whose
    spools never changed got a card with empty boxes."""
    p.spool(42)["used_weight"] = 0.0
    p.at("13:00").tick("PRINTING", 0.10)
    if stops == 2:
        p.at("13:06").tick("PAUSED", 0.42).at("13:09").tick("PRINTING", 0.42)
    at = 0.70 if stops == 2 else 0.42
    p.figures[0.69] = {4: 57.0, 6: 52.0, 7: 15.0}
    p.at("13:39").tick("PRINTING", at - 0.01).at("13:39:30")
    change = p.load(229)
    p.at("13:39:40").tick("PRINTING", at - 0.01).at("13:40").tick("ATTENTION", at)
    if looks == 2:
        p.at("13:40:10").tick("ATTENTION", at)
    assert _undo(p.at("13:41"), change, 42) == "dropped"
    p.at("13:41:10").tick("ATTENTION", at).at("13:45").tick("PRINTING", at)
    if end == "FINISHED":
        _finish(p)
        assert (p.used(42), p.used(229), p.card, p.rest) == (84.28, 10.0, None, None), p.card
    else:
        p.usage = {4: 67.0, 6: 60.0, 7: 17.0}
        p.at("13:55").tick("STOPPED", 0.80)
        assert [(r["sid"], r["grams"]) for r in p.card["spools"]] == [(42, 67.0), (243, 60.0), (231, 17.0)], p.card


def test_undone_long_after_it_was_read_the_review_still_asks(p):
    """#229 goes on at 42% and its label is read at 13:20. Undone at the run-out at 70%, FCC can't know that it printed nothing."""
    p.spool(42)["used_weight"] = 0.0
    p.at("13:00").tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42).at("13:09").tick("PRINTING", 0.42)
    change = p.at("13:20").tick("PRINTING", 0.50).load(229)
    p.at("13:39").tick("PRINTING", 0.69).at("13:40").tick("ATTENTION", 0.70)
    _undo(p.at("13:41"), change, 42)
    p.at("13:41:10").tick("ATTENTION", 0.70).at("13:45").tick("PRINTING", 0.70)
    _finish(p)
    assert p.used(42) == 0.0 and p.card["unresolved_usage"] == {"4": 84.28}


def _rows(p, card=None):
    rows = (card or p.card)["spools"]
    assert len({r["sid"] for r in rows}) == len(rows), rows         # a spool has one row, or an Apply loses the other's grams
    return {r["sid"]: (r["toolhead"], r["grams"]) for r in rows}


ORDERS = pytest.mark.parametrize("order", [(4, 6), (6, 4)], ids=["its own head first", "the wrong head first"])
WRONG = pytest.mark.parametrize("wrong", [229, 231], ids=["the new spool", "another head's spool"])


@WRONG
@ORDERS
def test_a_label_on_the_wrong_head_put_right_opens_no_card(ran_out, path_g, wrong, order):
    """Both heads had changed at one run-out, so FCC asked which spool ran out. #243 stayed on RCOI-7."""
    _put_right(ran_out, wrong, order, "came_off")
    p = _finish(ran_out.at("13:09").tick("PRINTING", 0.42))
    assert p.card is None and p.rest is None, p.card
    assert [p.used(s) for s in (42, 229, 243, 231)] == [round(992.28 + path_g, 2), 64.2, 175.32, 121.9]


@WRONG
@ORDERS
@pytest.mark.parametrize("told", [None, "came_off", "out_of_date"])
def test_a_cancelled_prints_card_is_filled_in_all_the_same(ran_out, path_g, wrong, order, told):
    """The spool scanned by mistake "also printed on another head", 0 g of it, so neither toolhead was split."""
    p = ran_out
    _put_right(p, wrong, order, told)
    p.at("13:09").tick("PRINTING", 0.42)
    p.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p.at("13:40").tick("PRINTING", 0.70).tick("STOPPED", 0.70)
    assert not p.card.get("unresolved_usage"), p.card
    assert _rows(p) == {42: ("RCOI-5", round(30.08 + path_g, 2)), 229: ("RCOI-5", 27.92),
                        243: ("RCOI-7", 52.7), 231: ("RCOI-8", 15.3)}


@WRONG
@pytest.mark.parametrize("told", [None, "came_off"])
def test_cancelled_at_that_prompt(ran_out, path_g, wrong, told):
    p = ran_out
    _put_right(p, wrong, (4, 6), told)
    p.usage = AT[0.42]
    p.at("13:20").tick("STOPPED", 0.42)
    assert not p.card.get("unresolved_usage"), p.card
    # Untold, FCC still has #243 off RCOI-7: the run-out's remnant is in its box too.
    assert _rows(p) == {42: ("RCOI-5", round(30.08 + path_g, 2)), 229: ("RCOI-5", 0.0),
                        243: ("RCOI-7", round(31.6 + (0 if told else path_g), 2)), 231: ("RCOI-8", 9.2)}


@WRONG
@pytest.mark.parametrize("told", [None, "came_off"])
def test_a_card_from_that_prompt_worked_out_further_on(ran_out, path_g, wrong, told):
    """The print may have gone further than FCC saw: what it printed after the prompt is the new spool's on
    RCOI-5 and #243's on RCOI-7."""
    p = ran_out
    _put_right(p, wrong, (4, 6), told)
    p.usage = AT[0.42]
    p.at("13:20").tick("STOPPED", 0.42)
    card = print_deduct._rescale_review(p.card, {"4": 58.0, "6": 52.7, "7": 15.3}, 0.70)
    assert _rows(p, card) == {42: ("RCOI-5", round(30.08 + path_g, 2)), 229: ("RCOI-5", 27.92),
                              243: ("RCOI-7", 52.7), 231: ("RCOI-8", 15.3)}


def test_the_other_way_round(ran_out, path_g):
    """#243 ran out on RCOI-7, and #229's label was read on RCOI-5: its row is RCOI-7's, the head it was left on."""
    p = ran_out
    p.swap(229)
    p.swap(229, pos=6)
    p.swap(42)
    p.usage = AT[0.42]
    p.at("13:20").tick("STOPPED", 0.42)
    assert not p.card.get("unresolved_usage"), p.card
    ran = round(31.6 + path_g, 2)
    assert _rows(p) == {42: ("RCOI-5", 30.08), 229: ("RCOI-7", 0.0), 243: ("RCOI-7", ran), 231: ("RCOI-8", 9.2)}
    card = print_deduct._rescale_review(p.card, {"4": 58.0, "6": 52.7, "7": 15.3}, 0.70)
    assert _rows(p, card) == {42: ("RCOI-5", 58.0), 229: ("RCOI-7", 21.1), 243: ("RCOI-7", ran), 231: ("RCOI-8", 15.3)}


@WRONG
def test_a_finished_prints_card_names_the_head_each_spool_printed_on(ran_out, path_g, wrong):
    """#243's scan back has no answer, so the card asks. #229's row said RCOI-7, where it printed nothing."""
    _put_right(ran_out, wrong, (6, 4), None)
    p = _finish(ran_out.at("13:09").tick("PRINTING", 0.42))
    assert p.card["asks_because"] == "a change on RCOI-7 has no answer"
    assert _rows(p) == {42: ("RCOI-5", round(30.08 + path_g, 2)), 229: ("RCOI-5", 54.2),
                        243: ("RCOI-7", 75.32), 231: ("RCOI-8", 21.9)}


def test_the_spool_that_went_on_after_all_leaves_the_old_ones_remnant(ran_out, path_g):
    """#229 onto RCOI-5, #42 back, then #300, the one that went on: #42 did run out."""
    for sid in (229, 42, 300):
        ran_out.swap(sid)
    p = _finish(ran_out.at("13:09").tick("PRINTING", 0.42))
    assert [p.used(s) for s in (42, 229, 300)] == [round(992.28 + path_g, 2), 10.0, 59.2]
    assert p.card is None and p.rest is None, p.card


@pytest.mark.parametrize("weighed", [False, True])
def test_the_spool_after_one_told_right_at_a_stop_went_on_there(p, weighed):
    """At the pause at 42% FCC is told that #229 had been on RCOI-5 all along, and #229 is weighed. #300 goes on
    there, and is scanned as the print runs on. The mark FCC keeps of the weighing was taken for a change at that
    pause: #229 came off at 50%, and 6.92 g the scale had never counted were charged on top of it."""
    p.figures[0.5] = {4: 37.0, 6: 38.1, 7: 11.2}
    p.at("13:00").tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42).at("13:07")
    p.swap(229, answer="out_of_date")
    if weighed:
        p.at("13:09").weigh(229, 959.92)            # its 990 g, less the 30.08 it had printed
    p.at("13:20").tick("PRINTING", 0.42).at("13:24").tick("PRINTING", 0.50)
    change = p.load(300)
    assert (change["where"], change["progress"]) == ("last_pause", 0.42)
    p.answer(change)
    _finish(p)
    assert (p.used(229), p.used(300), p.used(42)) == (40.08, 59.2, 962.2)
    assert p.card is None and p.rest is None, p.card
