"""A spool weighed in the middle of a print, on a toolhead whose spool never changed (found
2026-12-28 by Group 72's second review; older). The scale had counted what it printed by then,
and FCC charged the whole print on top, with no word; a cancelled print's card filled the same
grams in with none.

Weighed at a stop FCC saw, only what it printed after is charged, or filled in on a card. At any
other moment FCC can't tell: that spool's grams alone wait on a card, and the others are charged.

Whole prints on test_print_change_deduct_72's made-up INDX: #42 on RCOI-5 (T4, 84.28 g), #243 on
RCOI-7 (T6, 75.32 g: 31.6 by 42%, 52.7 by 70%), #231 on RCOI-8 (T7, 21.9 g)."""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import print_deduct  # noqa: E402
import print_monitor  # noqa: E402

from test_print_change_deduct_72 import (  # noqa: E402,F401
    FILE, INDX, JOB, _blind, _down, _finish, _held, _isolated, _named, _row, _shown, p)

BLACK = "#243 Acme PETG (Black)"


def _counted(p, grams, at="13:12"):
    """The one line that says the scale had `grams` of #243 already."""
    assert [_shown(line) for line in p.said("weren't charged")] == [
        f"⚖️ {INDX} RCOI-7: {grams:.1f} g of {BLACK} weren't charged. It was weighed on Quick-Weigh at {at}, during "
        "the print, so the scale already counted them."], p.log


@pytest.fixture
def printing(p):
    """#42's record has room for all it prints, so only #243 is in question."""
    p.spool(42)["used_weight"] = 100.0
    return p.at("13:00").tick("PRINTING", 0.0).at("13:02").tick("PRINTING", 0.10)


@pytest.fixture
def weighed(printing, request):
    """#243 taken off at the stop at 42%, weighed (847.3 g left) and put straight back."""
    printing.at("13:06").tick(getattr(request, "param", "PAUSED"), 0.42)
    printing.at("13:12").weigh(243, 847.3)
    return printing.at("13:14").tick("PRINTING", 0.42)


# --------------------------------------------------------------------------- #
# At a stop FCC saw                                                           #
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("weighed", ["PAUSED", "ATTENTION"], indirect=True)
def test_it_is_charged_only_what_it_printed_after(weighed):
    p = _finish(weighed)
    # 1000 - 847.3 g used by the scale's word, and the 43.72 g from 42% on.
    assert (p.used(243), p.card, p.rest) == (196.42, None, None)
    assert (p.used(42), p.used(231), p.ledger["grams"]) == (184.28, 121.9, 149.9)
    _counted(p, 31.6)
    assert not p.said("review")


def test_one_taken_off_in_fcc_weighed_and_scanned_back(printing):
    """FCC has it down there all along, so it asks nothing."""
    p = printing.at("13:06").tick("PAUSED", 0.42)
    p.put(243, "CR-CT-2-R1")
    p.at("13:12").weigh(243, 847.3)
    assert p.at("13:13").load(243, pos=6) is None
    _finish(p.at("13:14").tick("PRINTING", 0.42))
    assert (p.used(243), p.card, p.rest) == (196.42, None, None)
    _counted(p, 31.6)


def test_weighed_at_two_stops_the_last_one_counts(weighed):
    p = weighed.at("13:40").tick("PAUSED", 0.70)
    p.at("13:41").weigh(243, 826.2)
    _finish(p.at("13:43").tick("PRINTING", 0.70))
    assert (p.used(243), p.card, p.rest) == (196.42, None, None)
    _counted(p, 52.7, at="13:41")


def test_two_spools_weighed_at_two_stops(weighed):
    p = weighed.at("13:40").tick("PAUSED", 0.70)
    p.at("13:41").weigh(42, 842.0)
    _finish(p.at("13:43").tick("PRINTING", 0.70))
    assert (p.used(243), p.used(42), p.used(231)) == (196.42, 184.28, 121.9) and not (p.card or p.rest)
    assert len(p.said("weren't charged")) == 2 and p.ledger["grams"] == 91.9


def test_fcc_restarts_while_it_prints_on(weighed):
    _down(weighed, "13:30", "PRINTING", 0.6)
    _finish(weighed.at("13:31").tick("PRINTING", 0.61))
    assert (weighed.used(243), weighed.card, weighed.rest) == (196.42, None, None)
    _counted(weighed, 31.6)


def test_one_zeroed_at_that_stop_leaves_the_rest_to_pick(printing):
    """It was empty, and something fed RCOI-7 after it: FCC has no word of what."""
    p = printing.at("13:06").tick("PAUSED", 0.42)
    p.at("13:12").weigh(243, 0.0)
    _finish(p.at("13:14").tick("PRINTING", 0.42))
    assert (p.used(243), p.used(42), p.used(231), p.card) == (1000.0, 184.28, 121.9, None)
    assert p.rest["unresolved_usage"] == {"6": 43.72} and p.rest["shortfall_causes"]["6"]["why"] == "ran_out"
    _counted(p, 31.6)


def test_the_file_comes_later_from_the_queue(weighed):
    """What was weighed when is settled as the print ends, and waits with its file."""
    weighed.no_file = True
    p = _finish(weighed)
    assert p.ledger is None and p.used(243) == 152.7
    p.no_file = False
    p.at("15:10").tick("IDLE", 0.0)
    print_monitor._process_pending_cancel_fetches({INDX: {"state": "IDLE"}}, "http://fb")
    assert (p.used(243), p.card, p.rest) == (196.42, None, None)


@pytest.mark.parametrize("went_down", ["as it stood", "later"])
def test_fcc_was_down_as_the_print_ended(printing, went_down):
    p = printing.at("13:06").tick("PAUSED", 0.42)
    p.at("13:12").weigh(243, 847.3)
    p.tick("PAUSED" if went_down == "as it stood" else "PRINTING", 0.42)
    _down(p, "15:00", "FINISHED", 1.0)
    assert (p.used(243), p.card, p.rest) == (196.42, None, None)
    _counted(p, 31.6)


@pytest.mark.parametrize("end", ["STOPPED", "IDLE"])
def test_a_print_that_ended_at_that_stop(printing, end):
    """The scale has it all: 0 g filled in."""
    p = printing.at("13:06").tick("PAUSED", 0.42)
    p.at("13:12").weigh(243, 847.3)
    p.usage = {4: 30.08, 6: 31.6, 7: 9.2}
    p.at("13:20").tick(end, 0.0 if end == "IDLE" else 0.42)
    row = _row(p, 243)
    assert (row["grams"], row["prefill"], row["weighed"]["known_order"]) == (31.6, 0.0, True), row
    assert not [r for r in p.card["spools"] if r["sid"] != 243 and r.get("weighed")]


@pytest.mark.parametrize("end", ["STOPPED", "IDLE"])
def test_a_print_that_ended_later(weighed, end):
    p = weighed
    p.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p.at("13:40").tick("PRINTING", 0.70).tick(end, 0.0 if end == "IDLE" else 0.70)
    row = _row(p, 243)
    assert (row["grams"], row["prefill"], row["weighed"]["known_order"]) == (52.7, 21.1, True), row
    assert "31.60 g" in row["weighed"]["words"] and "13:12" in row["weighed"]["words"], row
    # No spool was changed during this print, and nothing says one was.
    assert not p.said("changed") and not p.card.get("unresolved_sets") and not p.card.get("unresolved_notes")


def test_the_next_print_began_from_that_stop(printing):
    """Cancelled at the printer and the next one started before FCC looked again."""
    p = printing.at("13:06").tick("PAUSED", 0.42)
    p.at("13:12").weigh(243, 847.3)
    p.usage = {4: 30.08, 6: 31.6, 7: 9.2}
    p.job = JOB + 1
    p.at("13:20").tick("PRINTING", 0.0)
    row = _row(p, 243)
    assert (row["grams"], row["prefill"], row["weighed"]["known_order"]) == (31.6, 0.0, True), row


def test_one_ejected_since_leaves_an_empty_toolhead(weighed):
    """Only RCOI-7's grams wait, with no word that somebody named #243."""
    weighed.at("14:50").put(243, "CR-CT-2-R1")
    p = _finish(weighed)
    assert (p.used(42), p.used(231), p.used(243), p.card) == (184.28, 121.9, 152.7, None)
    assert p.rest["unresolved_usage"] == {"6": 75.32} and p.rest["shortfall_causes"]["6"]["why"] == "no_spool"
    assert not p.said("named")


def test_two_spools_on_it_at_the_end(weighed):
    """#300 has RCOI-7 for its location too by then: that toolhead's grams alone wait, as in any print.
    The whole print's card opened, and said "you had named #243"."""
    weighed.at("13:40").put(300, "RCOI-7")
    p = _finish(weighed)
    assert (p.card, p.used(42), p.used(231), p.used(243)) == (None, 184.28, 121.9, 152.7)
    assert p.rest["unresolved_usage"] == {"6": 75.32} and not any("named" in line for line in p.said("RCOI-7"))


def test_one_ejected_before_a_cancel(weighed):
    weighed.at("13:39").put(243, "CR-CT-2-R1")
    weighed.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p = weighed.at("13:40").tick("PRINTING", 0.70).tick("STOPPED", 0.70)
    assert [r["sid"] for r in p.card["spools"]] == [42, 231] and p.card["unresolved_usage"] == {"6": 52.7}
    assert p.card["unresolved_notes"] == {
        "6": "No spool was loaded on RCOI-7 when the print ended; #243 was on it when the print started."}


def test_a_change_asked_about_later_stands_beside_it(weighed):
    """#243 ran out at 70%: the scale had its first 31.6 g, and it owes the 21.1 g after them."""
    p = weighed.at("13:40").tick("ATTENTION", 0.70)
    p.at("13:42").swap(300, pos=6)
    _finish(p.at("13:43").tick("PRINTING", 0.70))
    assert (p.used(243), p.used(300), p.card, p.rest) == (173.8, 27.62, None, None)
    _counted(p, 31.6)


def test_a_record_put_right_at_that_stop_after_all(weighed):
    """Scanned after the print went on: "FCC had it wrong, #300 was on it all along". #243, weighed
    at that stop, printed nothing here."""
    p = weighed
    change = p.at("13:20").load(300, pos=6)
    assert (change["where"], change["progress"]) == ("last_pause", 0.42)
    p.answer(change, "out_of_date")
    _finish(p)
    assert (p.used(243), p.used(300), p.card, p.rest) == (152.7, 80.32, None, None)
    assert not p.said("weren't charged")


# --------------------------------------------------------------------------- #
# At any other moment                                                         #
# --------------------------------------------------------------------------- #

def _why(what, at="13:20"):
    return (f"#243 was weighed on Quick-Weigh at {at}, while FCC had it on RCOI-7, and FCC can't tell how much of this "
            "print's 75.32 g the scale counted" if what == "weighed" else
            "#243 changed weight while it was on RCOI-7, and FCC can't tell whether that counted this print's 75.32 g")


@pytest.mark.parametrize("what", ["weighed", "typed"])
def test_weighed_while_it_printed_only_its_grams_wait(printing, what):
    p = printing.at("13:20").tick("PRINTING", 0.42)
    if what == "weighed":
        p.weigh(243, 847.3)
    else:
        p.spool(243)["used_weight"] = 152.7       # on Spoolman's own page
    _finish(p)
    _held(p, 243, 6, 75.32, _why(what))
    assert (p.used(42), p.used(231), p.used(243)) == (184.28, 121.9, 152.7) and p.ledger["grams"] == 106.18


@pytest.mark.parametrize("what", ["weighed", "typed"])
def test_a_cancelled_print_warns_on_that_row(printing, what):
    p = printing.at("13:20").tick("PRINTING", 0.42)
    if what == "weighed":
        p.weigh(243, 847.3)
    else:
        p.spool(243)["used_weight"] = 152.7
    p.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p.at("13:40").tick("PRINTING", 0.70).tick("STOPPED", 0.70)
    row = _row(p, 243)
    assert (row["prefill"], row["weighed"]["known_order"], row["weighed"]["during"]) == (52.7, False, True), row
    assert row["weighed"]["words"].startswith("#243 was weighed on Quick-Weigh at 13:20, while FCC had it on RCOI-7"
                                              if what == "weighed" else "#243 changed weight while it was on RCOI-7")
    assert not [r for r in p.card["spools"] if r["sid"] != 243 and r.get("weighed")]


def test_its_warning_stays_when_the_percentage_is_put_right(printing):
    p = printing.at("13:20").tick("PRINTING", 0.42)
    p.spool(243)["used_weight"] = 152.7
    p.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p.at("13:40").tick("PRINTING", 0.70).tick("IDLE", 0.0)
    rec = dict(p.card)
    before = _row(p, 243)["weighed"]
    print_monitor.print_deduct._mark_rows_again(rec, rec["spools"], rec.get("heads") or [], rec.get("swap_log"), 0.70)
    assert [r["weighed"] for r in rec["spools"] if r["sid"] == 243] == [before]


@pytest.mark.parametrize("end", ["finished", "cancelled"])
@pytest.mark.parametrize("scanned", ["never yet", "before", "before, and another by mistake"])
def test_one_weighed_and_scanned_on_a_toolhead_that_began_empty(p, scanned, end):
    """FCC had nothing on RCOI-7 as the print began: nobody had scanned #243. Taken off at a stop, weighed,
    and scanned on after that, the weighing read as one from before it went on, and the whole print was
    charged on top of the scale."""
    p.spool(42)["used_weight"] = 100.0
    p.put(243, "CR-CT-2-R1")
    p.at("13:00").tick("PRINTING", 0.0).at("13:02").tick("PRINTING", 0.05)
    if scanned != "never yet":
        p.at("13:03").load(243, pos=6)
    p.at("13:06").tick("PAUSED", 0.42)
    p.put(243, "CR-CT-2-R1")
    if scanned.endswith("mistake"):
        p.at("13:08").load(300, pos=6)
        p.put(300, "CR-CT-2-R1")
    p.at("13:12").weigh(243, 847.3)
    assert p.at("13:13").load(243, pos=6) is None
    p.at("13:14").tick("PRINTING", 0.42)
    if end == "finished":
        _finish(p)
        _held(p, 243, 6, 75.32, "#243 was weighed on Quick-Weigh at 13:12, during this print, and FCC can't tell how "
              "much of this print's 75.32 g the scale counted")
        assert (p.used(42), p.used(231), p.used(243)) == (184.28, 121.9, 152.7)
        return
    p.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p.at("13:40").tick("PRINTING", 0.70).tick("STOPPED", 0.70)
    row = _row(p, 243)
    assert (row["prefill"], row["weighed"]["known_order"]) == (52.7, False), row


def _asked(p, why):
    """The whole print waits on its card, and nothing says that somebody answered a question."""
    assert (p.card["kind"], p.card["asks_because"], p.card["asks_unanswered"]) == ("spool_changed", why, True), p.card
    assert p.card["changed_positions"] == [] and p.ledger is None and p.rest is None
    (said,) = p.said("still asks") + p.said("FCC asks because")
    assert _shown(said) == (
        f"⚖️ {INDX}: a spool's weight changed mid-print ('{FILE}'), so nothing is charged yet; review the grams: "
        f"181.50g across 3 spool(s). FCC asks because {_named(why)}.")


def test_a_change_fcc_has_no_swap_for_gives_no_reason(printing):
    """#300 went on as it printed, and nobody answered: that is all the reason its card needs. "FCC asks
    because a change on RCOI-7 has no answer" said it a second time."""
    p = printing.at("13:20").tick("PRINTING", 0.42)
    p.load(300, pos=6)
    _finish(p.at("13:40").tick("PRINTING", 0.70))
    assert not print_monitor.print_deduct._swaps_by_position(p.card.get("swap_log"))
    assert (p.card["kind"], p.card.get("asks_because"), p.card.get("asks_unanswered")) == ("spool_changed", None, None)
    assert not p.said("FCC asks because") and not p.said("still asks")


def test_a_file_with_no_figures(weighed):
    """FCC can't work out what it had printed by that stop."""
    weighed.figures = {}
    _asked(_finish(weighed), "#243 was weighed on Quick-Weigh at 13:12, while FCC had it on RCOI-7")
    row = _row(weighed, 243)
    assert (row["prefill"], row["weighed"]["known_order"]) == (75.32, False), row


def test_a_weight_typed_on_spoolmans_page_after_that_stop(weighed):
    p = weighed.at("13:30")
    p.spool(243)["used_weight"] = 170.0
    _asked(_finish(p), "#243 changed weight while it was on RCOI-7, and FCC can't tell whether that counted this print")
    row = _row(p, 243)
    assert (row["prefill"], row["weighed"]["known_order"]) == (43.72, False), row
    assert row["weighed"]["words"].endswith(
        "the scale counted the 31.60 g it had printed by 13:06, and FCC can't tell how much of the other 43.72 g, "
        "which are filled in")


def test_another_spool_weighed_while_it_printed(weighed):
    """#243's stop is known, #231's isn't."""
    p = weighed.at("13:30")
    p.weigh(231, 800.0)
    _asked(_finish(p), "#231 was weighed on Quick-Weigh at 13:30, while FCC had it on RCOI-8")
    assert (_row(p, 243)["prefill"], _row(p, 231)["prefill"]) == (43.72, 21.9)
    assert _row(p, 243)["weighed"]["known_order"] and not _row(p, 231)["weighed"]["known_order"]


def test_beside_a_change_nobody_was_sure_of(weighed):
    """That change is the card's reason. Nobody answered it, and the card doesn't say so."""
    p = weighed.at("13:40").tick("PAUSED", 0.70)
    p.at("13:41").swap(229, answer="not_sure")
    _finish(p.at("13:43").tick("PRINTING", 0.70))
    assert "asks_because" not in p.card and "asks_unanswered" not in p.card and not p.said("You answered")
    row = _row(p, 243)
    assert (row["prefill"], row["weighed"]["known_order"]) == (43.72, True), row


def test_weighed_after_fcc_lost_sight_of_the_printer_at_that_stop(printing):
    """It may have gone on from there, and stopped again, before it was weighed."""
    p = printing.at("13:06").tick("PAUSED", 0.42)
    _blind(p, "13:07", "13:07:10", "13:07:20", "13:07:30")
    p.at("13:20").weigh(243, 847.3)
    p.at("13:30").tick("PRINTING", 0.70)
    _finish(p)
    _held(p, 243, 6, 75.32, _why("weighed"))


@pytest.mark.parametrize("seen_again", ["ATTENTION", "PAUSED", "PRINTING"])
def test_weighed_while_fcc_couldnt_reach_the_printer_from_the_start(p, seen_again):
    """At a prompt, FCC took the print to have begun only as it went on from there, after the weighing."""
    p.spool(42)["used_weight"] = 100.0
    p.at("13:00").tick("PRINTING", 0.0).at("13:00:10").tick("PRINTING", 0.0)
    _blind(p, "13:00:20", "13:00:30", "13:00:40", "13:00:50", "13:19:50")
    p.at("13:20").weigh(243, 868.4)
    p.at("13:40").tick(seen_again, 0.70).at("13:40:10").tick(seen_again, 0.70)
    _finish(p.at("13:41").tick("PRINTING", 0.70))
    _held(p, 243, 6, 75.32, _why("weighed"))


def _worked_out_at(p, typed):
    """The card worked out again at a typed percentage, or "whole": what FCC answered."""
    out = app_module.app.test_client().post("/api/cancel_deduct/recompute", json={
        "printer_name": INDX, "job_id": str(JOB), "rev": p.card.get("rev", 0),
        **({"whole": True} if typed == "whole" else {"percent": typed})}).get_json()
    return out["status"], out.get("msg")


@pytest.mark.parametrize("stops", ["changed, then weighed", "weighed at both", "weighed, then changed"])
def test_two_stops_at_one_percentage_leave_a_card_that_can_be_worked_out_again(printing, stops):
    """The print went to idle at the second of them: "FCC can't work out T6 again: its spools' shares don't
    say which one was printing at the end", whatever was typed."""
    p, total = printing, {4: 84.0, 6: 75.0, 7: 22.0}

    def walk(_printer, _file, _job, fraction, *a, **k):
        k["cums_out"].update({x: {t: round(g * x, 4) for t, g in total.items()} for x in k["swap_points"]})
        k["figures_out"].update(footer={str(t): g for t, g in total.items()}, by_pct={
            str(t): [round(g * x / 100.0, 4) for x in range(101)] for t, g in total.items()})
        return {t: round(g * fraction, 4) for t, g in total.items()}, None

    print_deduct._compute_cancel_usage.side_effect = walk
    p.at("13:06").tick("PAUSED", 0.42).at("13:08")
    if stops.startswith("changed"):
        p.swap(300, pos=6)
    else:
        p.weigh(243, 868.5)
    p.at("13:09").tick("PRINTING", 0.42).at("13:10").tick("PAUSED", 0.42).at("13:12")
    if stops.endswith("changed"):
        p.swap(300, pos=6)
    else:
        p.weigh(300 if stops.startswith("changed") else 243, 868.4)
    p.at("13:20").tick("IDLE", 0.0)
    for typed, whole in ((60, 45.0), (80, 60.0), (43, 32.25), ("whole", 75.0)):
        assert _worked_out_at(p, typed) == ("recomputed", None)
        rows = {r["sid"]: (r["grams"], r.get("prefill", r["grams"])) for r in p.card["spools"] if r["position"] == 6}
        since = round(whole - 31.5, 2)              # what T6 printed after both stops
        assert rows == ({243: (whole, since)} if stops == "weighed at both" else
                        {243: (31.5, 0.0 if stops.startswith("weighed") else 31.5), 300: (since, since)}), typed


# --------------------------------------------------------------------------- #
# Nothing to ask                                                              #
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("when", ["at the stop", "while it printed"])
@pytest.mark.parametrize("change", ["none", "elsewhere"])
def test_spoolman_is_silent_as_the_print_ends(printing, monkeypatch, when, change):
    """The end's own read of the toolheads fails, a later one lands. The print's card opened with #243's
    grams filled in and no word that the scale had a part of them."""
    p = printing.at("13:06").tick("PAUSED", 0.42)
    if when == "at the stop":
        p.at("13:12").weigh(243, 847.3)
    if change == "elsewhere":
        p.at("13:13").swap(229)
    p.at("13:14").tick("PRINTING", 0.42)
    if when == "while it printed":
        p.at("13:20").tick("PRINTING", 0.50).weigh(243, 847.3)
    p.at("15:00").tick("PRINTING", 0.99)
    real, reads = print_deduct._capture_print_heads, []

    def late(*a, **k):
        reads.append(1)
        return real(*a, **k) if len(reads) > 1 else None

    monkeypatch.setattr(print_deduct, "_capture_print_heads", late)
    p.at("15:10").tick("FINISHED", 1.0)
    assert p.used(243) == 152.7
    if change == "none":
        _held(p, 243, 6, 75.32, _why("weighed", at="13:12" if when == "at the stop" else "13:20"))
        assert (p.used(42), p.used(231)) == (184.28, 121.9)
    else:
        assert p.card["asks_because"] == "FCC read no spool on the toolheads when the print ended", p.card
        assert (_row(p, 243)["grams"], _row(p, 243)["prefill"], _row(p, 243)["weighed"]["known_order"]) == (
            (75.32, 43.72, True) if when == "at the stop" else (75.32, 75.32, False))


@pytest.mark.parametrize("end", ["FINISHED", "STOPPED", "IDLE"])
@pytest.mark.parametrize("when", ["at the stop", "while it printed"])
@pytest.mark.parametrize("fails", range(1, 8))
def test_spoolmans_list_cant_be_read_for_a_moment_as_the_print_ends(printing, monkeypatch, fails, when, end):
    """However many of the end's reads of the list fail before one lands, #243 is charged what it printed
    since that stop, or asked about: never the whole print on top of the scale, nor filled in with no word.
    (With three it was, on a finished print; with two, on the card of one gone to idle.)"""
    p = printing.at("13:06").tick("PAUSED", 0.42)
    if when == "at the stop":
        p.at("13:12").weigh(243, 847.3)
    p.at("13:14").tick("PRINTING", 0.42)
    if when == "while it printed":
        p.at("13:20").weigh(243, 847.3)
    if end != "FINISHED":
        p.usage = {4: 70.0, 6: 52.7, 7: 18.0}
    p.at("14:59").tick("PRINTING", 0.99 if end == "FINISHED" else 0.70)
    real, reads = p.sm.get, []

    def get(url, *a, **k):
        if str(url).rstrip("/").endswith("/spool"):
            reads.append(url)
            if len(reads) <= fails:
                raise print_deduct.requests.exceptions.ConnectionError("no answer")
        return real(url, *a, **k)

    monkeypatch.setattr(print_deduct.spoolman_api.requests, "get", get)
    p.at("15:00").tick(end, {"FINISHED": 1.0, "STOPPED": 0.70, "IDLE": 0.0}[end])
    card = p.card or p.rest or {}
    rows = [r for r in card.get("spools") or [] if r["sid"] == 243]
    line = (card["usage_map"] if card.get("kind") == "no_spool" else card.get("unresolved_usage") or {}).get("6")
    if not rows and line is None:
        assert (when, end, p.used(243)) == ("at the stop", "FINISHED", 196.42), p.log
        return
    assert p.used(243) == 152.7, p.log
    for r in rows:
        since = {"FINISHED": 43.72, "STOPPED": 21.1, "IDLE": 21.1}[end]
        assert r["weighed"]["known_order"] is False or r["prefill"] == since, r


def test_one_weighed_before_it_printed_beside_an_answered_change(p):
    """The print had begun, and #243 had printed nothing: nothing to ask, though #42 came off later."""
    p.spool(42)["used_weight"] = 100.0
    p.at("13:00").tick("PRINTING", 0.0)
    p.at("13:01").weigh(243, 900.0)
    p.at("13:03").tick("PRINTING", 0.0).at("13:04").tick("PRINTING", 0.10).at("13:06").tick("ATTENTION", 0.42)
    p.at("13:08").swap(229)
    _finish(p.at("13:09").tick("PRINTING", 0.42))
    assert (p.card, p.rest, p.used(243), p.used(42), p.used(229)) == (None, None, 175.32, 130.08, 64.2)


@pytest.mark.parametrize("when", ["before the print", "as the printer heated"])
def test_a_reading_typed_in_before_it_printed_anything(p, when):
    """Weighed, loaded, the print started, and only then typed in: the scale counted none of it."""
    p.spool(42)["used_weight"] = 100.0
    if when == "before the print":
        p.at("12:55").weigh(243, 900.0)
    p.at("13:00").tick("PRINTING", 0.0)
    if when == "as the printer heated":
        p.at("13:03").weigh(243, 900.0)
    p.at("13:05").tick("PRINTING", 0.0).at("13:06").tick("PRINTING", 0.01)
    _finish(p)
    assert (p.used(243), p.card, p.rest) == (175.32, None, None) and not p.said("⚖️")


def test_one_weighed_after_the_print_is_the_older_rules(printing):
    """The scale counted it all: 0 g, as before."""
    printing.no_file = True
    p = _finish(printing)
    p.at("15:05").weigh(243, 824.68)
    p.no_file = False
    p.at("15:10").tick("IDLE", 0.0)
    print_monitor._process_pending_cancel_fetches({INDX: {"state": "IDLE"}}, "http://fb")
    assert p.used(243) == 175.32 and p.rest["shortfall_prefill"] == {"6": 0.0}


@pytest.mark.parametrize("end", ["FINISHED", "STOPPED"])
def test_one_weighed_again_after_the_print_with_the_same_reading(p, end):
    """#231 had printed its 9.2 g when it was weighed, and is weighed once more before the file comes.
    Its record didn't change, so FCC took no notice, and charged them on top of the scale."""
    p.spool(42)["used_weight"] = 100.0
    p.usage = {4: 84.28, 6: 75.32, 7: 9.2} if end == "FINISHED" else {4: 58.0, 6: 52.7, 7: 9.2}
    p.at("13:00").tick("PRINTING", 0.0).at("13:19").tick("PRINTING", 0.42)
    p.at("13:20").weigh(231, 890.8)
    p.no_file = True
    p.at("14:00").tick("PRINTING", 0.70)
    p.at("15:00").tick(end, 1.0 if end == "FINISHED" else 0.70)
    p.at("15:05").weigh(231, 890.8)
    p.no_file = False
    p.at("15:10").tick("IDLE", 0.0)
    print_monitor._process_pending_cancel_fetches({INDX: {"state": "IDLE"}}, "http://fb")
    words = ("#231 on RCOI-8 was weighed on Quick-Weigh at 15:05, after this print ended (at 15:00), so the scale "
             "already counted its 9.20 g")
    if end == "FINISHED":
        assert (p.used(231), p.used(42), p.card) == (109.2, 184.28, None)
        assert p.rest["shortfall_prefill"] == {"7": 0.0} and p.rest["shortfall_causes"]["7"]["words"] == words
        return
    row = _row(p, 231)
    assert (row["prefill"], row["weighed"]["known_order"], row["weighed"]["words"]) == (0.0, True, words), row
    assert not [r for r in p.card["spools"] if r["sid"] != 231 and r.get("weighed")]


def test_another_prints_charge_meanwhile_is_no_weighing(printing):
    p = printing.at("13:20").tick("PRINTING", 0.42)
    p.spool(243)["used_weight"] += 20.0
    print_monitor.weigh_stamps.note_charge(243, 20.0)
    _finish(p)
    assert (p.used(243), p.card, p.rest) == (195.32, None, None)


def _apply(p, grams=None):
    """Apply the card that asks as it stands: its rows as filled in, #243 picked for RCOI-7's line
    (`grams` typed there, or on #243's own row), and what FCC answered. As the page does, a row at 0 g is left
    out, and a card with nothing else is settled."""
    card = p.card or p.rest
    lines = (card["usage_map"] if card.get("kind") == "no_spool" else card.get("unresolved_usage")) or {}
    typed = lambda sid, g: grams if sid == 243 and grams is not None else g  # noqa: E731
    charges = [{"row": r["sid"], "sid": r["sid"], "position": r["position"],
                "grams": typed(r["sid"], r.get("prefill", r["grams"]))} for r in card["spools"]]
    charges += [{"row": None, "sid": sid, "position": int(pos), "grams": typed(sid, lines[pos])}
                for pos, sid in (("4", 42), ("6", 243), ("7", 231)) if pos in lines]
    charges = [c for c in charges if c["grams"] > 0]
    sent = ({"charges": charges, "set_totals": lines} if charges else
            {"charges": [], "settle_held": True} if card.get("kind") == "shortfall" else {"updates": {}})
    return app_module.app.test_client().post("/api/cancel_deduct/confirm", json={
        "printer_name": INDX, "job_id": card["job_id"], "rev": card.get("rev", 0), **sent}).get_json()


def _ask(p, monkeypatch, why, end):
    """The print goes on to its end, and the card asks which spool RCOI-7 used."""
    if why == "Spoolman was silent":
        monkeypatch.setattr(print_deduct.spoolman_api, "get_all_spools_strict", lambda *a, **k: None, raising=False)
    if why == "taken off, the print going on":
        p.at("14:20").put(243, "CR-CT-2-R1")
    elif why == "two spools on it":
        p.put(300, "RCOI-7")
    elif why == "changed, with nobody asked":
        p.put(243, "CR-CT-2-R1")
        p.put(300, "RCOI-7")
    if end == "STOPPED":
        p.usage = {4: 70.0, 6: 52.7, 7: 18.0}
    p.at("14:59").tick("PRINTING", 0.99 if end == "FINISHED" else 0.85)
    p.at("15:00").tick(end, 1.0 if end == "FINISHED" else 0.85)


@pytest.mark.parametrize("end", ["FINISHED", "STOPPED"])
@pytest.mark.parametrize("why", ["taken off, the print going on", "two spools on it", "changed, with nobody asked"])
def test_one_picked_by_hand_is_held_once(printing, monkeypatch, why, end):
    """The card names no spool for RCOI-7, and the person picks #243, which FCC weighed while the
    print went on: it was charged the whole line on top of the scale, with no word."""
    p = printing.at("13:20").tick("PRINTING", 0.42)
    p.weigh(243, 847.3)
    _ask(p, monkeypatch, why, end)
    line = 75.32 if end == "FINISHED" else 52.7
    p.at("15:10")
    out = _apply(p)
    assert p.used(243) == 152.7, out
    words = (f"#243 was weighed on Quick-Weigh at 13:20, during this print, and FCC can't tell how much of this "
             f"print's {line:.2f} g the scale counted")
    assert [h["words"] for h in out["held"]] == [words]
    (row,) = [r for r in (p.card or p.rest)["spools"] if r["sid"] == 243]
    assert (row["prefill"], row["weighed"]["words"], row["weighed"]["known_order"]) == (line, words, False)
    assert row["weighed"]["during"] is True
    p.at("15:12")
    out = _apply(p, 20.0)                   # said once: the figure typed after that is the person's
    assert p.used(243) == 172.7 and not out.get("held"), out


@pytest.mark.parametrize("why", ["taken off, the print going on", "two spools on it", "changed, with nobody asked"])
@pytest.mark.parametrize("weighed", ["never", "before the print began", "charged by another print"])
def test_one_picked_by_hand_that_wasnt_weighed_meanwhile_is_charged(p, monkeypatch, why, weighed):
    p.spool(42)["used_weight"] = 100.0
    if weighed == "before the print began":
        p.at("12:50").weigh(243, 900.0)
    p.at("13:00").tick("PRINTING", 0.0).at("13:02").tick("PRINTING", 0.10)
    _ask(p, monkeypatch, why, "FINISHED")
    if weighed == "charged by another print":
        p.at("15:05").spool(243)["used_weight"] += 7.0
        print_deduct.weigh_stamps.note_charge(243, 7.0)
    had = p.used(243)
    out = _apply(p.at("15:10"))
    assert p.used(243) == round(had + 75.32, 2) and not out.get("held"), out


def _rest_of_a_run_out(p, answer="came_off"):
    """#42's record had 5 g and it printed 30.08, so 25.08 g went to no spool. #229 went on there, weighed on its
    way. Then the card that asks for those grams: after a change made as it printed, or at a stop, with no answer."""
    p.spool(42)["used_weight"] = 995.0
    p.at("13:00").tick("PRINTING", 0.0).at("13:02").tick("PRINTING", 0.10)
    p.at("13:06").tick("PRINTING" if answer == "came_off" else "PAUSED", 0.42)
    p.at("13:10").weigh(229, 990.0)
    p.answer(p.at("13:12").load(229), answer)
    p.during = lambda: p.at("15:01")            # the download takes its time, so the charge comes after the end's read
    _finish(p.at("13:14").tick("PRINTING", 0.42))
    if p.card:
        _apply(p.at("15:05"))
    assert (p.used(229), p.rest["unresolved_usage"]) == (64.2, {"4": 25.08})
    return p.at("15:10")


def _pick(p, sid, *lines):
    """Pick `sid` for these lines of the uncharged-grams card, as they are."""
    left = p.rest["unresolved_usage"]
    return app_module.app.test_client().post("/api/cancel_deduct/confirm", json={
        "printer_name": INDX, "job_id": p.rest["job_id"], "rev": p.rest["rev"], "set_totals": left,
        "charges": [{"row": None, "sid": sid, "position": int(pos), "grams": left[pos]} for pos in lines]}).get_json()


def _box(row):
    """What the page draws in a row's box."""
    return next(row[k] for k in ("typed_g", "prefill", "grams") if row.get(k) is not None)


def _post(p, lines=None, typed=None):
    """Apply the card that asks as the page does: its rows as filled in, or `typed` {sid: grams} (0 isn't sent), and `lines`
    {line: {sid: grams}} picked by hand. With no line picked the page sends `updates`, no `charges`."""
    card = p.card or p.rest
    left = (card["usage_map"] if card.get("kind") == "no_spool" else card.get("unresolved_usage")) or {}
    charges = [{"row": r["sid"], "sid": r["sid"], "position": r["position"],
                "grams": (typed or {}).get(r["sid"], _box(r))} for r in card["spools"]]
    charges += [{"row": None, "sid": sid, "position": int(pos), "grams": g}
                for pos, who in (lines or {}).items() for sid, g in who.items()]
    charges = [c for c in charges if c["grams"]]
    return app_module.app.test_client().post("/api/cancel_deduct/confirm", json={
        "printer_name": INDX, "job_id": card["job_id"], "rev": card.get("rev", 0), "set_totals": left,
        "set_ack": {pos: sum(who.values()) for pos, who in (lines or {}).items()},
        **({"charges": charges} if lines or not charges and card.get("kind") == "shortfall"
           else {"updates": {str(c["sid"]): c["grams"] for c in charges}})}).get_json()


def _end(p, end):
    p.at("14:59").tick("PRINTING", 0.99)
    return p.at("15:00").tick(end, 1.0 if end == "FINISHED" else 0.99)


@pytest.mark.parametrize("end", ["FINISHED", "STOPPED"])
@pytest.mark.parametrize("weighed", ["on its way there", "at a later stop"])
def test_one_weighed_before_an_answered_change_put_it_on_is_picked_with_no_question(printing, weighed, end):
    """RCOI-5 is empty at the end, so its spools are picked by hand. FCC was told that #42 came off at 42%, so
    the scale had none of this print when #229 was weighed on its way there."""
    p = printing.at("13:06").tick("PAUSED", 0.42)
    if weighed == "on its way there":
        p.at("13:10").weigh(229, 990.0)
    p.at("13:12").swap(229)
    p.at("13:14").tick("PRINTING", 0.42)
    if weighed == "at a later stop":
        p.at("14:00").tick("PAUSED", 0.70).at("14:05").weigh(229, 962.08)
        p.at("14:08").tick("PRINTING", 0.70)
    p.at("14:50").put(229, "CR-CT-2-R1")
    had = p.used(229)
    out = _post(_end(p, end).at("15:10"), {"4": {42: 30.08, 229: 54.2}})
    assert p.used(42) == 130.08, out
    if weighed == "on its way there":
        assert (p.used(229), out.get("held")) == (64.2, None), out
        return
    assert p.used(229) == had, out
    assert [h["words"] for h in out["held"]] == [
        "#229 was weighed on Quick-Weigh at 14:05, during this print, and FCC can't tell how much of this print's "
        "54.20 g the scale counted"]


@pytest.mark.parametrize("answer", ["came_off", "not_sure"])
def test_the_rest_of_a_run_out_asks_about_one_weighed_on_its_way(p, answer):
    """Those grams were printed before #42 came off. If #229 printed them, it had been on there a while, and
    the scale has them: they were charged on top, as FCC knew when #229 went on."""
    p = _rest_of_a_run_out(p, answer)
    out = _pick(p, 229, "4")
    assert p.used(229) == 64.2, out
    assert [h["words"] for h in out["held"]] == [
        "#229 was weighed on Quick-Weigh at 13:10, during this print, and FCC can't tell how much of this print's "
        "25.08 g the scale counted"]
    out = _apply(p.at("15:12"))
    assert (p.used(229), p.rest) == (89.28, None), out


def test_and_where_it_is_picked_for_another_toolhead_too(p):
    """RCOI-7 is empty at the end, and the person says #229 printed there as well: when, FCC doesn't know."""
    p.spool(42)["used_weight"] = 995.0
    p.at("13:00").tick("PRINTING", 0.0).at("13:02").tick("PRINTING", 0.10).at("13:06").tick("PRINTING", 0.42)
    p.at("13:10").weigh(229, 990.0)
    p.at("13:12").swap(229)
    p.at("13:14").tick("PRINTING", 0.42)
    p.put(243, "CR-CT-2-R1")
    p.during = lambda: p.at("15:01")
    _finish(p)
    assert (p.used(229), p.rest["unresolved_usage"]) == (64.2, {"4": 25.08, "6": 75.32})
    out = _pick(p.at("15:10"), 229, "4", "6")
    assert p.used(229) == 64.2, out
    assert ["this print's 100.40 g" in h["words"] for h in out["held"]] == [True], out


@pytest.mark.parametrize("end", ["FINISHED", "STOPPED"])
@pytest.mark.parametrize("weighed,left,gone", [(42, 869.92, 243), (243, 868.4, 42)])
def test_one_that_moved_is_asked_about_on_the_toolhead_it_left_too(printing, weighed, left, gone, end):
    """#42 and #243 change places at 42%, one of them weighed on its way. The one on the weighed one's old
    toolhead is taken off before the end, so that line is picked by hand: the mark on the weighed one's own
    row, on the other toolhead, says nothing of that line, and its grams were charged on top."""
    p = printing.at("13:06").tick("PAUSED", 0.42)
    p.at("13:07").weigh(weighed, left)
    p.at("13:08").swap(243, 4)
    p.at("13:09").swap(42, 6)
    p.at("13:14").tick("PRINTING", 0.42)
    p.at("14:50").put(gone, "CR-CT-2-R1")
    had = p.used(weighed)
    line, picks = {42: ("4", {42: 30.08, 243: 54.2}), 243: ("6", {243: 31.6, 42: 43.72})}[weighed]
    own = {42: 43.72, 243: 54.2}[weighed]
    out = _post(_end(p, end).at("15:10"), {line: picks})
    assert p.used(weighed) == had, out
    assert [h["words"] for h in out["held"]] == [
        f"#{weighed} was weighed on Quick-Weigh at 13:07, during this print, and FCC can't tell how much of this "
        f"print's {own + picks[weighed]:.2f} g the scale counted"]
    out = _post(p.at("15:12"), typed={weighed: own})
    assert p.used(weighed) == round(had + own, 2) and not out.get("held"), out


@pytest.mark.parametrize("why", ["held", "a write that failed"])
def test_the_rest_of_a_run_out_gets_its_card_when_another_spool_waited(printing, monkeypatch, why):
    """#42's record had 5 g of its 30.08. The Apply that charged them kept the card for #243, and the next one
    knew nothing of the 25.08 g left: no card asked for them, and the log called them, and what the person
    took off #243's row, grams no spool was charged."""
    p = printing.at("13:06").tick("PAUSED", 0.42)
    p.spool(42)["used_weight"] = 995.0
    if why == "held":
        p.at("13:20").weigh(243, 868.4)
    p.at("13:22").tick("PRINTING", 0.42).at("14:50").put(243, "CR-CT-2-R1")
    p.usage = {4: 30.08, 6: 75.32, 7: 21.9}
    _end(p, "STOPPED")
    had, real = p.used(243), print_deduct.spoolman_api.update_spool
    if why != "held":
        monkeypatch.setattr(print_deduct.spoolman_api, "update_spool",
                            lambda sid, data, *a, **k: False if int(sid) == 243 else real(sid, data, *a, **k))
    out = _post(p.at("15:10"), {"6": {243: 75.32}})
    assert (p.used(42), p.used(243), p.used(231), p.rest) == (1000.0, had, 121.9, None), out
    monkeypatch.setattr(print_deduct.spoolman_api, "update_spool", real)
    n = len(p.log)
    out = _post(p.at("15:12"), typed={243: 43.72} if why == "held" else None)
    assert p.used(243) == 175.32 and p.card is None, out
    assert p.rest["unresolved_usage"] == {"4": 25.08} and out["shortfall_card_g"] == 25.08, out
    said = [_shown(m) for _c, m, _h in p.log[n:]]
    assert not [m for m in said if "wasn't charged to any spool" in m], said
    assert [m for m in said if "uncharged on" in m] == ([
        f"✔️ {INDX}: left 31.60g of '{FILE}' uncharged on {BLACK} (job {JOB}): its weight changed during the print, "
        "and FCC couldn't tell how much of it the scale counted: left as set on the card."] if why == "held" else [])


def _waiting(p, monkeypatch, why, *sids):
    """A cancelled print's card after its first Apply: #42's record had 5 g of its 30.08 g and is charged those,
    and the rows of `sids` wait, held or with a write that failed."""
    p.spool(42)["used_weight"] = 995.0
    p.at("13:06").tick("PAUSED", 0.42)
    p.at("13:08").swap(229)
    _end(p.at("13:14").tick("PRINTING", 0.42), "STOPPED")
    real = print_deduct.spoolman_api.update_spool
    for sid in sids if why == "held" else ():
        p.at("15:05").weigh(sid, 1000.0 - p.used(sid))
    if why != "held":
        monkeypatch.setattr(print_deduct.spoolman_api, "update_spool", lambda sid, data, *a, **k: (
            False if int(sid) in sids else real(sid, data, *a, **k)))
    out = _post(p.at("15:10"))
    monkeypatch.setattr(print_deduct.spoolman_api, "update_spool", real)
    assert [r["sid"] for r in p.card["spools"]] == list(sids) and (p.used(42), p.rest) == (1000.0, None), out
    p.log.clear()
    return p


WAITED = pytest.mark.parametrize("why", ["held", "a write failed"])


@WAITED
@pytest.mark.parametrize("typed, rest", [({229: 54.2}, 25.08), ({229: 79.28}, None), ({229: 64.2}, 15.08),
                                         ({229: 90.0}, None), ({229: 40.0}, 25.08)])
def test_the_rest_of_a_run_out_typed_for_the_spool_that_waited(printing, monkeypatch, why, typed, rest):
    """FCC said that 25.08 g of #42's share didn't fit, so the person types them for #229, whose row waited: the
    whole print was charged, and a new card asked for those grams once more."""
    p = _waiting(printing, monkeypatch, why, 229)
    out = _post(p.at("15:12"), typed=typed)
    assert p.used(229) == 10.0 + typed[229] and p.card is None, out
    assert (p.rest or {}).get("unresolved_usage") == (rest and {"4": rest}), (p.rest, out)
    assert out.get("shortfall_card_g") == rest, out
    if rest is None:
        assert not [m for _c, m, _h in p.log if "couldn't be charged" in m or "wasn't charged" in m], p.log


@WAITED
@pytest.mark.parametrize("typed, rest", [({229: 79.28, 243: 50.24}, None), ({229: 54.2, 243: 100.4}, None),
                                         ({229: 79.28, 243: 100.4}, None), ({229: 54.2, 243: 75.32}, 25.08)])
def test_and_beside_another_row_typed_otherwise(printing, monkeypatch, why, typed, rest):
    p = _waiting(printing, monkeypatch, why, 229, 243)
    out = _post(p.at("15:12"), typed=typed)
    assert (p.used(229), p.used(243)) == (10.0 + typed[229], round(100.0 + typed[243], 2)) and p.card is None, out
    assert (p.rest or {}).get("unresolved_usage") == (rest and {"4": rest}), (p.rest, out)


def test_a_waiting_row_typed_higher_and_held_again_keeps_the_rest(printing, monkeypatch):
    """Until that spool is charged, those grams went to nobody."""
    p = _waiting(printing, monkeypatch, "held", 229)
    p.at("15:11").weigh(229, 980.0)
    out = _post(p.at("15:12"), typed={229: 79.28})
    assert out["held"] and p.used(229) == 20.0, out
    assert p.card["left_by_head"] == {"4": {"grams": 25.08, "spools": [[42, "RCOI-5"]]}}
    out = _post(p.at("15:14"), typed={229: 79.28})
    assert (p.used(229), p.card, p.rest) == (99.28, None, None), out


@WAITED
def test_a_waiting_card_that_is_discarded_still_asks_about_the_rest(printing, monkeypatch, why):
    """Discard is how a person settles a spool the scale has: the log said "no weight deducted", though the first
    Apply had charged 102.22 g, and nothing asked about the 25.08 g #42 couldn't take."""
    p = _waiting(printing, monkeypatch, why, 229)
    out = app_module.app.test_client().post("/api/cancel_deduct/dismiss", json={
        "printer_name": INDX, "job_id": str(JOB)}).get_json()
    assert out == {"status": "dismissed", "charged_before_g": 102.22,
                   "shortfall_card": f"{JOB}#shortfall", "shortfall_card_g": 25.08}
    assert p.card is None and p.used(229) == 10.0 and p.rest["unresolved_usage"] == {"4": 25.08}
    assert (p.ledger["grams"], p.ledger["dismissed"], p.ledger["shortfall"]) == (102.22, True, 25.08)
    first, second = [_shown(m) for _c, m, _h in p.log]
    assert first == (f"🚫 Dismissed cancel-deduct review for {INDX} (job {JOB}): nothing more was deducted. An earlier "
                     "Apply had charged 102.22g; 54.20g of the print stay uncharged.")
    assert second == (f"⚠️ {INDX}: 25.08g of '{FILE}' couldn't be charged to the spool(s) picked (#42 Acme PETG "
                      "(White)'s record hit 0 g on RCOI-5) — pick another in 🛑 Review, or Discard.")


def test_a_card_nobody_applied_is_discarded_as_before(printing):
    _end(printing.at("13:06").tick("PRINTING", 0.42), "STOPPED")
    out = app_module.app.test_client().post("/api/cancel_deduct/dismiss", json={
        "printer_name": INDX, "job_id": str(JOB)}).get_json()
    assert out == {"status": "dismissed"} and printing.rest is None
    assert [m for _c, m, _h in printing.log][-1] == (
        f"🚫 Dismissed cancel-deduct review for {INDX} (job {JOB}) — no weight deducted.")


@pytest.mark.parametrize("end", ["FINISHED", "STOPPED"])
@pytest.mark.parametrize("then", ["left alone", "typed again"])
def test_one_whose_weight_was_typed_on_spoolmans_page_is_held_once_too(printing, end, then):
    """FCC has no weighing of it to go by, only what it had used as the print began."""
    p = printing.at("13:06").tick("PAUSED", 0.42)
    p.at("13:12").spool(243)["used_weight"] = 131.6
    p.at("13:14").tick("PRINTING", 0.42).at("14:50").put(243, "CR-CT-2-R1")
    words = ("#243 changed weight since this print began, and FCC can't tell whether that counted this print's "
             "75.32 g")
    out = _post(_end(p, end).at("15:10"), {"6": {243: 75.32}})
    assert (p.used(243), [h["words"] for h in out["held"]]) == (131.6, [words]), out
    if then == "typed again":
        p.at("15:20").spool(243)["used_weight"] = 175.32
        out = _post(p.at("15:22"))
        assert (p.used(243), [h["words"] for h in out["held"]]) == (175.32, [words]), out
        return
    out = _post(p.at("15:12"), typed={243: 43.72})
    assert p.used(243) == 175.32 and not out.get("held") and not (p.card or p.rest), out


DOUBT = ("its weight changed during the print, and FCC couldn't tell how much of it the scale counted: left as set on "
         "the card.")


def _typed_down(p, end, then, monkeypatch):
    """#243, weighed during the print, is picked for a toolhead that was empty at the end, and waits. The person
    types the 43.72 g it printed since: it waits again, weighed once more or with a write that failed."""
    p.at("13:06").tick("PAUSED", 0.42)
    p.at("13:12").weigh(243, 868.4)
    p.at("13:14").tick("PRINTING", 0.42).at("14:50").put(243, "CR-CT-2-R1")
    assert _post(_end(p, end).at("15:10"), {"6": {243: 75.32}})["held"]
    real = print_deduct.spoolman_api.update_spool
    if then == "weighed again":
        p.at("15:11").weigh(243, 824.68)
    else:
        monkeypatch.setattr(print_deduct.spoolman_api, "update_spool", lambda *a, **k: False)
    out = _post(p.at("15:12"), typed={243: 43.72})
    monkeypatch.setattr(print_deduct.spoolman_api, "update_spool", real)
    assert [r["grams"] for r in (p.card or p.rest)["spools"]] == [43.72] and not out["applied"], out
    p.log.clear()
    return p


def _left(p):
    """What the Activity Log says was left uncharged, and that nothing "wasn't charged to any spool"."""
    lines = [_shown(m) for _c, m, _h in p.log]
    assert not [m for m in lines if "wasn't charged" in m or "couldn't be charged" in m], lines
    return [m.split("left ")[1].split(" of ")[0] + ": " + m.split(f"(job {JOB}): ")[1] for m in lines if ": left " in m]


@pytest.mark.parametrize("end", ["FINISHED", "STOPPED"])
@pytest.mark.parametrize("then", ["weighed again", "a write failed"])
def test_grams_taken_off_a_row_that_waits_again_were_left_on_purpose(printing, monkeypatch, then, end):
    """The log ended with "31.60g wasn't charged to any spool, weigh the spools to true up"."""
    p = _typed_down(printing, end, then, monkeypatch)
    out = _apply(p.at("15:14"))
    assert (p.used(243), p.card, p.rest) == (175.32, None, None), out
    assert _left(p) == ([] if then == "a write failed" else
                        ["43.72g: weighed after the print ended, the scale counted it."]) + ["31.60g: " + DOUBT]
    assert sum(l["grams"] for l in out["left_weighed"]) == (31.6 if then == "a write failed" else 75.32), out


@pytest.mark.parametrize("end", ["FINISHED", "STOPPED"])
@pytest.mark.parametrize("typed, left", [(75.32, []), (60.0, ["15.32g"]), (20.0, ["55.32g"]), (80.0, [])])
def test_and_typed_otherwise_after_that(printing, monkeypatch, typed, left, end):
    p = _typed_down(printing, end, "weighed again", monkeypatch)
    out = _post(p.at("15:14"), typed={243: typed})
    assert (p.used(243), p.card, p.rest) == (round(175.32 + typed, 2), None, None), out
    assert [m.split(":")[0] for m in _left(p)] == left


@pytest.mark.parametrize("typed, rest", [(75.32, {"4": 25.08}), (100.4, None), (90.0, {"4": 10.4})])
def test_grams_typed_back_are_no_grams_of_another_spool(printing, monkeypatch, typed, rest):
    """The card also holds 25.08 g of #42's share, which grams typed above a row's own figure are taken for."""
    p = printing
    p.at("13:06").tick("PAUSED", 0.42)
    p.spool(42)["used_weight"] = 995.0
    p.at("13:08").swap(229)
    p.at("13:12").weigh(243, 868.4)
    p.at("13:14").tick("PRINTING", 0.42).at("14:50").put(243, "CR-CT-2-R1")
    assert _post(_end(p, "STOPPED").at("15:10"), {"6": {243: 75.32}})["held"]
    p.at("15:11").weigh(243, 824.68)
    assert _post(p.at("15:12"), typed={243: 43.72})["held"]
    out = _post(p.at("15:14"), typed={243: typed})
    assert (p.used(243), p.card) == (round(175.32 + typed, 2), None), out
    assert (p.rest or {}).get("unresolved_usage") == rest, out


@pytest.mark.parametrize("beside", ["a spool with too little left", "a write that failed"])
def test_a_held_row_that_stays_on_its_card_was_left_off_nothing(p, monkeypatch, beside):
    """#243 was weighed after the print, so its row waits at 0 g while other spools are picked for RCOI-5's line;
    then its grams are charged after all. The line about the last 0.5 g had them as left off its row."""
    p.spool(42)["used_weight"] = 995.0
    p.spool(229)["used_weight"] = 980.0 if "too little" in beside else 10.0
    p.at("13:00").tick("PRINTING", 0.0).at("13:02").tick("PRINTING", 0.10).at("14:50")
    p.put(243, "CR-CT-2-R1")
    p.put(42, "CR-CT-2-R1")
    _end(p, "FINISHED").at("15:05").weigh(243, 900.0)
    assert _post(p.at("15:10"), {"4": {42: 84.28}, "6": {243: 75.32}})["held"]
    if beside == "a write that failed":
        real = print_deduct.spoolman_api.update_spool
        monkeypatch.setattr(print_deduct.spoolman_api, "update_spool", lambda *a, **k: False)
        assert _post(p.at("15:12"), {"4": {229: 78.78}})["errors"]
        monkeypatch.setattr(print_deduct.spoolman_api, "update_spool", real)
        lines = {}
    else:
        assert _post(p.at("15:12"), {"4": {229: 79.28}})["kept"]
        lines = {"4": {300: 58.78}}
    p.log.clear()
    out = _post(p.at("15:14"), lines, typed={243: 75.32})
    assert (p.used(243), p.card, p.rest) == (175.32, None, None), out
    (line,) = [_shown(m) for _c, m, _h in p.log if "wasn't charged" in m]
    assert "left off" not in line and line.startswith(f"⚠️ {INDX}: 0.50g of '{FILE}' wasn't charged"), line


@pytest.mark.parametrize("weighed", [True, False])
def test_a_card_that_waited_for_weeks(p, weighed):
    """What another print charged #243 in the meantime is no weighing, and FCC keeps such a charge as long as it has a
    weighing of the spool, else 14 days: after that it can't tell, and asks."""
    p.spool(42)["used_weight"] = 100.0
    if weighed:
        p.at("12:50").weigh(243, 900.0)
    p.at("13:00").tick("PRINTING", 0.0).at("13:02").tick("PRINTING", 0.10).at("14:50").put(243, "CR-CT-2-R1")
    _end(p, "FINISHED")
    for sid, days in ((243, 1), (231, 15)):         # each write drops the charges that are too old
        p.now += days * 86400
        p.spool(sid)["used_weight"] += 7.0
        print_deduct.weigh_stamps.note_charge(sid, 7.0)
    out = _post(p, {"6": {243: 75.32}})
    assert (p.used(243), bool(out.get("held"))) == ((182.32, False) if weighed else (107.0, True)), out
    if not weighed:
        assert not _post(p).get("held") and p.used(243) == 182.32


def test_a_pick_fcc_cant_read_keeps_the_card(printing, monkeypatch):
    p = printing
    _ask(p, monkeypatch, "taken off, the print going on", "FINISHED")
    card = p.card or p.rest
    app_module.app.test_client().post("/api/cancel_deduct/confirm", content_type="application/json", data=(
        '{"printer_name": "%s", "job_id": "%s", "rev": %s, "set_totals": {"6": 75.32}, "charges": '
        '[{"row": null, "sid": 243, "position": Infinity, "grams": 75.32}]}' % (INDX, card["job_id"], card.get("rev", 0))
        ).encode("utf-8"))
    assert (p.card or p.rest) == card and p.used(243) == 100.0


def test_a_toolhead_the_prints_start_doesnt_name_gives_no_moment():
    """Its first spool may have been any, the one put back on later too."""
    log = [{"seq": 0, "position": 4, "progress": 0.42, "from_sid": 42, "to_sid": 229, "at": 100.0, "back_at": 160.0,
            "asked": "came_off", "key": "k"}]
    began = {"at": 50.0, "used": {}, "loaded": {}}
    assert print_deduct._on_since(began, log, {"4": 42})["4:229"] == 160.0
    for start in (None, {}, {"6": 243}):
        assert "4:229" not in print_deduct._on_since(began, log, start), start


def _silent(p, monkeypatch):
    """Spoolman's list can't be read from now on; set the answer's [0] to False for it to answer again."""
    silent, real = [True], p.sm.get

    def get(url, *a, **k):
        if silent[0] and str(url).rstrip("/").endswith("/spool"):
            raise print_deduct.requests.exceptions.ConnectionError("no answer")
        return real(url, *a, **k)

    monkeypatch.setattr(print_deduct.spoolman_api.requests, "get", get)
    return silent


@pytest.mark.parametrize("silent_for", ["the end's read", "every read"])
@pytest.mark.parametrize("answered", [True, False])
def test_a_card_with_a_change_made_while_spoolman_was_silent(printing, monkeypatch, answered, silent_for):
    """It goes by a late read or the print's own record, and knows what the scale had of #243 all the same."""
    p = printing.at("13:06").tick("PAUSED", 0.42)
    p.at("13:12").weigh(243, 847.3)
    change = p.load(229)
    if answered:
        p.answer(change)
    p.at("13:14").tick("PRINTING", 0.42)
    silent = _silent(p, monkeypatch)
    if silent_for == "the end's read":
        def spoken():
            silent[0] = False
        p.during = spoken           # it answers again by the time the print's file has come
    _finish(p)
    silent[0] = False
    rows = {r["sid"]: (r["grams"], r.get("prefill")) for r in p.card["spools"]}
    assert rows == {42: (30.08, None), 229: (54.2, None), 243: (75.32, 43.72), 231: (21.9, None)}, p.card
    out = _apply(p.at("15:10"))
    assert (p.used(42), p.used(229), p.used(243), p.used(231)) == (130.08, 64.2, 196.42, 121.9), out
    assert p.card is None and p.rest is None and not out.get("held")


@pytest.mark.parametrize("end", ["STOPPED", "IDLE"])
@pytest.mark.parametrize("weighed", ["13:20", "15:05"])
def test_one_picked_on_a_card_made_while_spoolman_was_silent(printing, monkeypatch, weighed, end):
    """FCC read no toolhead at the print's end, so the card knows none of its spools: #243, weighed since the
    print began, or since the card was made, is held once all the same."""
    p = printing
    if weighed == "13:20":
        p.at("13:20").weigh(243, 847.3)
    p.usage = {4: 70.0, 6: 52.7, 7: 18.0}
    p.at("14:59").tick("PRINTING", 0.70)
    silent = _silent(p, monkeypatch)
    p.at("15:00").tick(end, 0.70 if end == "STOPPED" else 0.0)
    assert p.card["kind"] == "no_spool" and not p.card["spools"], p.card
    silent[0] = False
    if weighed == "15:05":
        p.at("15:05").weigh(243, 847.3)
    out = _apply(p.at("15:10"))
    assert (p.used(42), p.used(243), p.used(231)) == (170.0, 152.7, 118.0), out
    (words,) = [h["words"] for h in out["held"]]
    (row,) = p.card["spools"]
    assert (row["sid"], row["grams"], row["weighed"]["words"]) == (243, 52.7, words)
    if weighed == "15:05":                  # the card was there already, so the print was over
        assert (row["prefill"], row["weighed"]["known_order"]) == (0.0, True)
        assert words == ("#243 on RCOI-7 was weighed on Quick-Weigh at 15:05, after this print ended, so the scale "
                         "already counted its 52.70 g")
        return
    assert (row["prefill"], row["weighed"]["known_order"]) == (52.7, False)
    assert words == ("#243 was weighed on Quick-Weigh at 13:20, since this print began, and FCC can't tell how much "
                     "of this print's 52.70 g the scale counted")
    out = _apply(p.at("15:12"), 20.0)
    assert p.used(243) == 172.7 and p.card is None, out


@pytest.mark.parametrize("weighed", ["after the end", "during the print"])
@pytest.mark.parametrize("head", ["on it still", "taken off"])
@pytest.mark.parametrize("end", ["FINISHED", "STOPPED"])
def test_one_weighed_after_an_end_whose_toolheads_were_read_late(printing, monkeypatch, end, head, weighed):
    """FCC saw the print end at 15:00, couldn't read its toolheads, and had its file at 15:30. #243, weighed at
    15:10, was said to be weighed during the print, and all of its grams were filled in."""
    p, line = printing.at("14:00"), 75.32 if end == "FINISHED" else 52.7
    if weighed == "during the print":
        p.weigh(243, 847.3)
    if head == "taken off":
        p.put(243, "CR-CT-2-R1")
    p.no_file = True
    if end == "STOPPED":
        p.usage = {4: 70.0, 6: 52.7, 7: 18.0}
    p.at("14:59").tick("PRINTING", 0.99 if end == "FINISHED" else 0.70)
    silent = _silent(p, monkeypatch)
    p.at("15:00").tick(end, 1.0 if end == "FINISHED" else 0.70)
    silent[0] = False
    if weighed == "after the end":
        p.at("15:10").weigh(243, 847.3)
    p.no_file = False
    p.at("15:30").tick("IDLE", 0.0)
    print_monitor._process_pending_cancel_fetches({INDX: {"state": "IDLE"}}, "http://fb")
    if head == "taken off":
        assert _apply(p.at("15:40"))["held"] and p.used(243) == 152.7
    card = p.card or p.rest
    said = {r["sid"]: (r["prefill"], r["weighed"]["words"]) for r in card["spools"] if r.get("weighed")} or {
        243: (card["shortfall_prefill"]["6"], card["shortfall_causes"]["6"]["words"])}
    if weighed == "during the print":
        assert said[243][0] == line and said[243][1].startswith("#243 was weighed on Quick-Weigh at 14:00, "), said
        assert "after this print ended" not in str(card)
        return
    assert said == {243: (0.0, "#243 on RCOI-7 was weighed on Quick-Weigh at 15:10, after this print ended, so the "
                               f"scale already counted its {line:.2f} g")}
    out = _apply(p.at("15:42"), 0.0)
    assert p.used(243) == 152.7 and p.card is None and p.rest is None and not out.get("held"), out


@pytest.mark.parametrize("weighed", ["at a stop", None])
def test_one_weighed_again_before_the_next_apply_is_held_by_that_weighing(printing, monkeypatch, weighed):
    """A card made while Spoolman was silent has no end of its own to go by. #243, on a row of its own since the
    first Apply held it (or picked again after a write that failed), was charged as drawn on top of a weighing
    made since."""
    p = printing
    if weighed:
        p.at("13:20").weigh(243, 847.3)
    p.usage = {4: 70.0, 6: 52.7, 7: 18.0}
    p.at("14:59").tick("PRINTING", 0.70)
    silent = _silent(p, monkeypatch)
    p.at("15:00").tick("STOPPED", 0.70)
    silent[0] = False
    if not weighed:
        p.at("15:05").weigh(243, 847.3)
    assert _apply(p.at("15:10"))["held"]
    p.at("15:20").weigh(243, 800.0)
    out = _apply(p.at("15:22"), 52.7)
    assert p.used(243) == 200.0, out
    assert [h["words"] for h in out["held"]] == [
        "#243 on RCOI-7 was weighed on Quick-Weigh at 15:20, after this print ended, so the scale already counted "
        "its 52.70 g"]
    assert [r["prefill"] for r in p.card["spools"]] == [0.0]
    _apply(p.at("15:24"), 5.0)                      # said once: the figure typed after that is the person's
    assert p.used(243) == 205.0 and p.card is None


def test_the_held_grams_are_charged_once_from_their_card(printing):
    p = printing.at("13:20").tick("PRINTING", 0.42)
    p.weigh(243, 847.3)
    _finish(p)

    def apply():
        return app_module.app.test_client().post("/api/cancel_deduct/confirm", json={
            "printer_name": INDX, "job_id": f"{JOB}#shortfall", "rev": 0,
            "charges": [{"position": 6, "sid": 243, "grams": 43.72}]}).get_json()

    out = apply()
    assert out["status"] == "confirmed" and not out.get("kept"), out
    assert p.used(243) == 196.42 and p.rest is None
    assert apply()["status"] == "already_handled" and p.used(243) == 196.42
