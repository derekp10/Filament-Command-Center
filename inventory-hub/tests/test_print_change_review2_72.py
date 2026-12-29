"""Group 72's first review, its last pass: rules of its fixes' own code that no other test held,
each broken on purpose with every other test of the group green, and the last thing it found."""
from __future__ import annotations

import json

import pytest

import print_monitor

from spool_swap_harness import reset  # noqa: F401  (autouse: stores, an empty latch)
from test_print_change_latch_72 import FB, _edges, _lose, _take_back, printing, rig, run_out  # noqa: F401
from test_print_change_review_72 import _while_it_asks_the_printer


# =========================================================================== #
# A stop, and what it leaves for the next one                                 #
# =========================================================================== #

def test_a_second_run_out_is_said_though_the_first_ones_resume_wasnt_read(run_out):
    """The heads read failed as the print went on from 42%, so that run-out's marks stayed."""
    run_out.blip = True
    run_out.tick("PRINTING", 0.43)
    run_out.blip = False
    run_out.log.clear()
    run_out.tick("ATTENTION", 0.80)
    assert run_out.said("parked at ATTENTION during job 1142 at ~80.0%")


def test_a_busy_stop_after_such_a_run_out_is_none(run_out):
    """FCC saw this stop only as BUSY, and nothing says it was one that ran out."""
    run_out.blip = True
    run_out.tick("PRINTING", 0.43)
    run_out.blip = False
    run_out.tick("PRINTING", 0.60)
    run_out.tick("BUSY")
    change = run_out.load(0, 229)
    assert (change["where"], change["progress"], change["runout"]) == ("pause", 0.60, False)
    run_out.tick("PRINTING", 0.61)
    change = run_out.load(1, 88)
    assert (change["where"], change["progress"], change["runout"]) == ("last_pause", 0.60, False)


@pytest.mark.parametrize("now_at,placed", [(0.42, True), (0.43, True), (0.50, False)])
def test_a_restart_over_a_pause_from_the_menu_places_what_the_resume_finds(printing, now_at, placed):
    """Such a pause has no frozen figure: printing on from that very point, or a look's worth
    past it, the spool found on the head was changed there."""
    printing.tick("PAUSED", 0.42)
    printing.heads[0] = 229                         # changed on Spoolman's own page
    saved = json.loads(json.dumps(print_monitor._PRINT_TRACKER["XL"]))
    saved["seen_at"] -= 600
    saved["paused_at"] -= 600
    print_monitor._PRINT_TRACKER.clear()
    printing.state, printing.progress = "PRINTING", now_at
    print_monitor._recover_one_print_latch("XL", saved, FB)
    printing.tick("PRINTING", now_at)
    assert printing.swaps == ([(0, 42, 229, now_at, None)] if placed else [])


# =========================================================================== #
# A move while another is on its way                                          #
# =========================================================================== #

def test_a_spool_put_back_meanwhile_leaves_no_question(run_out, monkeypatch):
    """#42 is on the head again before FCC has the printer's answer about #229's move."""
    _while_it_asks_the_printer(run_out, monkeypatch, lambda: run_out.load(0, 42))
    assert run_out.load(0, 229) is None
    assert run_out.open == [] and run_out.swaps == []


def test_a_print_that_began_busy_has_not_stopped(rig):
    """Heating and levelling show BUSY: the first look at the print is no stop it went on from."""
    rig.tick("BUSY")
    rig.tick("PRINTING", 0.01)
    rig.tick("PRINTING", 0.40)
    change = rig.load(0, 229)
    assert (change["where"], change["progress"]) == ("printing", 0.40)


def test_a_change_answered_at_one_stop_never_moves_to_a_later_one(run_out):
    """FCC lost sight of the print at 42% and saw it next at a stop at 80%, never printing in
    between: #42 came off where the answer said."""
    run_out.answer(run_out.load(0, 229), "came_off")
    _lose(run_out)
    run_out.tick("ATTENTION", 0.80)
    run_out.tick("PRINTING", 0.80)
    assert run_out.swaps == [(0, 42, 229, 0.42, "came_off")]


def test_the_resume_names_a_change_nobody_could_be_asked_about(printing):
    """#300 went on in Spoolman's own page, so #229's move asked nothing: the line about the
    resume never says that no change was recorded."""
    printing.heads[0] = 300
    printing.tick("ATTENTION", 0.42)
    assert printing.load(0, 229) is None
    printing.tick("PRINTING", 0.43)
    (line,) = printing.said("resumed job 1142")
    assert "with a spool changed (T0: #300 → #229)" in line


def test_a_print_first_met_at_its_park_has_a_start_time_too(rig):
    """A spool weighed after that, while FCC still had it on the head, may have been off it."""
    rig.job = None
    rig.tick("IDLE")
    rig.job = 1142
    rig.tick("ATTENTION", 0.42)
    rig.answer(rig.load(0, 229), "came_off")
    assert rig.latch["swap_log"][0]["print_at"] == rig.latch["start_at"]


def test_undo_of_a_change_fcc_kept_leaves_the_resume_nothing_to_find(run_out):
    """Two scans while FCC couldn't see the printer, both undone: the head's read at the park
    names #42 again, so the resume finds no change."""
    _lose(run_out)
    first, second = run_out.load(0, 229), run_out.load(0, 300)
    run_out.heads[0] = 229
    assert _take_back(second) == "dropped"
    run_out.heads[0] = 42
    assert _take_back(first) == "dropped"
    run_out.tick("ATTENTION", 0.42)
    run_out.tick("PRINTING", 0.42)
    assert run_out.swaps == []


@pytest.mark.parametrize("seen", ["went on since the last look", "went on, and FCC saw it"])
def test_a_stop_between_two_scans_makes_two_changes(run_out, seen):
    """#229 went on at 42% and nobody answered. The print stopped at 80% and went on, and #300
    is scanned: #229 printed in between, so it is #229 that came off, there."""
    run_out.load(0, 229)
    run_out.tick("PRINTING", 0.43)
    run_out.tick("PAUSED", 0.80)
    if seen == "went on since the last look":
        run_out.state = "PRINTING"
    else:
        run_out.tick("PRINTING", 0.81)
    change = run_out.load(0, 300)
    assert (change["from_sid"], change["progress"]) == (229, 0.80)
    assert run_out.swaps == [(0, 42, 229, 0.42, None)]


def test_a_change_scanned_before_the_monitors_look_uses_up_that_stop(printing):
    """#229 went on while FCC's last look still said printing. Hours after the resume #300 goes
    on: it didn't come off at that stop too."""
    printing.state = "ATTENTION"
    printing.answer(printing.load(0, 229), "came_off")
    printing.tick("ATTENTION", 0.42)
    printing.tick("PRINTING", 0.43)
    printing.tick("PRINTING", 0.60)
    change = printing.load(0, 300)
    assert (change["from_sid"], change["where"], change["progress"]) == (229, "printing", 0.60)


def test_undo_of_a_kept_change_under_a_later_one_leaves_it_to_the_review(run_out):
    """Its move is undone while the later one's stands: the head's record keeps both, or the
    print would have #300 come off after a spool that never went on."""
    _lose(run_out)
    first, second = run_out.load(0, 229), run_out.load(0, 300)
    run_out.answer(second, "came_off")
    assert _take_back(first) == "dropped"
    assert [s[1:3] for s in run_out.swaps] == [(42, 229), (229, 300)]


def test_a_head_never_has_two_open_questions(run_out):
    """#300 over an unanswered #229 is one change, answered; #88 then waits for its own answer.
    Taking the answer back opens no second question beside it."""
    run_out.load(0, 229)
    answered = run_out.load(0, 300)
    run_out.answer(answered, "came_off")
    waits = run_out.load(0, 88)
    assert _take_back(answered) == "taken_back"
    assert [c["key"] for c in run_out.latch["pending_changes"]] == [waits["key"]]


def test_every_spool_the_prints_record_names_is_one_it_still_charges(run_out):
    """#229 went on and came off again in the print: weighed now, its line says the print isn't
    charged yet. So for a spool FCC only saw come off."""
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.answer(run_out.load(0, 88), "came_off")
    assert print_monitor.running_print_for(229)["job_id"] == "1142"
    run_out.heads[1] = 300                          # on Spoolman's own page
    assert run_out.load(1, 61) is None
    assert print_monitor.running_print_for(300)["job_id"] == "1142"
    assert print_monitor.running_print_for(999) is None


# =========================================================================== #
# A head that was emptied first                                               #
# =========================================================================== #

def test_a_wrong_spool_ejected_and_the_right_one_loaded_is_one_change(run_out):
    """The prompt's read of the heads names #42; the spool that came off is the wrong scan's."""
    run_out.load(0, 229)
    run_out.heads[0] = None
    change = run_out.load(0, 300)
    assert (change["from_sid"], change["to_sid"]) == (42, 300)
    assert run_out.swaps == [] and run_out.open == [(0, 42, 300)]


def test_an_answered_spool_ejected_at_that_prompt_is_the_one_asked_about(run_out):
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.heads[0] = None
    change = run_out.load(0, 300)
    assert (change["from_sid"], change["to_sid"]) == (229, 300)


@pytest.mark.parametrize("read", ["nothing on it", "the new spool already"])
def test_a_spool_ejected_before_the_prompts_read_is_still_the_one_asked_about(printing, read):
    """#42 ran out and came off its head seconds after the printer stopped. FCC's look at the
    heads, up to ten seconds later, finds it empty, or finds #229 as its move is being made."""
    printing.heads[0] = None if read == "nothing on it" else 229
    printing.tick("ATTENTION", 0.42)
    printing.heads[0] = None
    change = printing.load(0, 229)
    assert (change["from_sid"], change["to_sid"]) == (42, 229)
    assert printing.swaps == []


def test_a_change_kept_on_one_head_leaves_the_other_heads_answer_alone(run_out):
    run_out.answer(run_out.load(1, 88), "came_off")
    run_out.heads[0] = 300                          # on Spoolman's own page
    assert run_out.load(0, 229) is None
    run_out.tick("PRINTING", 0.43)
    assert sorted(run_out.swaps, key=lambda s: s[0]) == [(0, 300, 229, 0.42, None), (1, 57, 88, 0.42, "came_off")]


# =========================================================================== #
# A head that FCC's record can't follow                                       #
# =========================================================================== #

def test_a_spool_fcc_never_saw_go_on_over_an_open_change_leaves_both_to_the_review(run_out):
    """#229's scan waits for its answer, and #300 went on after it on Spoolman's own page: #88's
    move can't say what came off, so it asks nothing and keeps both."""
    run_out.load(0, 229)
    run_out.heads[0] = 300
    run_out.log.clear()
    assert run_out.load(0, 88) is None and run_out.open == []
    assert run_out.swaps == [(0, 42, 229, 0.42, None), (0, 300, 88, 0.42, None)]
    ((_category, line),) = run_out.log
    assert "didn't see" in line and "go on, so its review asks when the print ends, if the print used it." in line


def test_no_question_is_asked_whose_answer_fcc_would_refuse(run_out):
    """The resume found #300 on the head, not #229 of the open change: FCC's record no longer has
    #42 there, so it can't take an answer about it."""
    run_out.load(0, 229)
    run_out.heads[0] = 300
    run_out.tick("PRINTING", 0.43)
    run_out.heads[0] = 229
    assert run_out.load(0, 88) is None and run_out.open == []


# =========================================================================== #
# The words                                                                   #
# =========================================================================== #

def test_not_sure_about_a_scan_put_right_is_said_as_well(run_out):
    """#300 over a #229 nobody was sure about is a new question: its answer has its own line."""
    run_out.answer(run_out.load(0, 229), "not_sure")
    change = run_out.load(0, 300)
    run_out.log.clear()
    run_out.answer(change, "not_sure")
    assert len(run_out.said("XL-1 changed during job 1142")) == 1


@pytest.mark.parametrize("downloads", [True, False])
@pytest.mark.parametrize("answer", ["came_off", "out_of_date"])
@pytest.mark.parametrize("before", ["answered", "not answered"])
def test_an_answer_says_what_becomes_of_a_head_that_changed_before(run_out, before, answer, downloads):
    """The review asks only when the earlier change has no answer, and only while there is one. "FCC had it
    wrong: #300 has been on it since ~42%" is one for that change too: #42 came off there."""
    earlier = run_out.load(0, 229)
    if before == "answered":
        run_out.answer(earlier, "came_off")
    run_out.tick("PRINTING", 0.50)
    run_out.tick("PAUSED", 0.80)
    run_out.downloads = downloads
    msg = run_out.answer(run_out.load(0, 300), answer)["msg"]
    hole = "An earlier change on XL-1 has no answer, so the print's review asks how to split its grams."
    told = before == "answered" or answer == "out_of_date"
    assert (hole in msg) == (downloads and not told)
    promise = "FCC splits XL-1's grams there" if answer == "came_off" else "FCC charges #300 for that part."
    assert (promise in msg) == (downloads and told)


# =========================================================================== #
# Two heads                                                                   #
# =========================================================================== #

def test_fcc_had_it_wrong_on_one_head_keeps_the_other_heads_swaps(run_out):
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.answer(run_out.load(1, 88), "came_off")
    run_out.tick("PRINTING", 0.50)
    run_out.tick("PAUSED", 0.70)
    run_out.answer(run_out.load(0, 300), "out_of_date")
    assert sorted(s[:3] for s in run_out.swaps) == [(0, 42, 300), (1, 57, 88)]


def test_a_later_change_on_one_head_leaves_the_others_question_open(run_out):
    run_out.load(0, 229)
    other = run_out.load(1, 88)
    run_out.tick("PRINTING", 0.50)
    run_out.tick("PAUSED", 0.80)
    assert run_out.load(0, 300)["from_sid"] == 229
    assert run_out.answer(other, "came_off")["ok"] is True
    assert (1, 57, 88, 0.42, "came_off") in run_out.swaps


def test_another_heads_unanswered_change_is_no_hole_in_this_one(run_out):
    run_out.load(1, 88)
    run_out.tick("PRINTING", 0.50)
    run_out.tick("PAUSED", 0.80)
    msg = run_out.answer(run_out.load(0, 229), "came_off")["msg"]
    assert "FCC splits XL-1's grams there when the print ends." in msg


@pytest.mark.parametrize("latch,restarting,why", [
    (None, True, "starting"), (None, False, "ended"), ({"state": "FINISHED"}, True, "ended")])
def test_only_a_print_a_restart_hasnt_read_back_is_still_starting(run_out, monkeypatch, latch, restarting, why):
    change = run_out.load(0, 229)
    print_monitor._PRINT_TRACKER.clear()
    if latch:
        print_monitor._PRINT_TRACKER["XL"] = latch
    monkeypatch.setattr(print_monitor, "_LATCH_RECOVERING", restarting)
    assert run_out.answer(change, "came_off")["why"] == why


def test_a_second_run_out_of_the_print_is_one_too(run_out):
    """The path's remnant is #42's at the first and #229's at the second: only a second change at
    the same prompt has none."""
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.tick("PRINTING", 0.50)
    run_out.tick("ATTENTION", 0.80)
    run_out.answer(run_out.load(0, 300), "came_off")
    assert [(e["from_sid"], e["runout"]) for e in run_out.latch["swap_log"]] == [(42, True), (229, True)]


def test_a_run_out_at_the_percent_of_an_earlier_pause_is_one(printing):
    """The printer's percent can stand still between two stops: #42 was swapped at the first, and
    #229 ran out at the second."""
    printing.tick("PAUSED", 0.42)
    printing.answer(printing.load(0, 229), "came_off")
    printing.tick("PRINTING", 0.42)
    printing.tick("ATTENTION", 0.42)
    printing.answer(printing.load(0, 300), "came_off")
    assert [(e["from_sid"], e["runout"]) for e in printing.latch["swap_log"]] == [(42, False), (229, True)]


def test_a_change_made_out_of_sight_keeps_since_when(run_out):
    """#42 came off some time after FCC's last look: weighed since then, the scale may have
    counted its share already."""
    _lose(run_out)
    last_look = run_out.latch["seen_at"]
    run_out.answer(run_out.load(0, 229), "came_off")
    assert run_out.latch["swap_log"][0]["unseen_from"] == last_look


def test_a_change_made_out_of_sight_at_a_park_fcc_met_late_keeps_the_older_look(run_out):
    """FCC met the print at its prompt, a minute after its last look at the printer, and lost
    sight of it there: #42 may have come off any time in that minute too."""
    run_out.latch["unseen_from"] = before = run_out.latch["seen_at"] - 60
    _lose(run_out)
    run_out.answer(run_out.load(0, 229), "came_off")
    assert run_out.latch["swap_log"][0]["unseen_from"] == before


def test_a_cancel_at_the_prompt_has_the_new_spools_weight_from_a_kept_change(run_out, monkeypatch):
    """The end compares it with what #229 has used by then, to see whether it was weighed since."""
    fired = _edges(monkeypatch)
    run_out.heads[0] = 300                          # on Spoolman's own page
    assert run_out.load(0, 229) is None
    run_out.tick("STOPPED")
    head = next(h for h in fired["park_heads"]["heads"] if h["position"] == 0)
    assert (head["sid"], head["used"]) == (229, {"229": run_out.used[229]})


def test_the_prompts_figure_outlives_a_look_that_cant_read_the_job(run_out):
    """FCC looks at the prompt again every ten seconds: one line, and the first figure stands."""
    run_out.job = None
    run_out.tick("ATTENTION")
    assert len(run_out.said("parked at ATTENTION")) == 1
    assert run_out.latch["pause_progress"] == 0.42


# =========================================================================== #
# An answer that crosses a move or a resume                                    #
# =========================================================================== #

@pytest.mark.parametrize("answer", ["came_off", "out_of_date"])
def test_an_answer_while_the_next_move_asks_the_printer_keeps_that_moves_question(run_out, monkeypatch, answer):
    """The PC answers about #229 while the phone's move of #300 onto the same head waits for the
    printer: that move was noted nowhere, and nobody was asked about it."""
    first = run_out.load(0, 229)
    _while_it_asks_the_printer(run_out, monkeypatch, lambda: run_out.answer(first, answer))
    second = run_out.load(0, 300)
    assert second is not None and (second["from_sid"], second["to_sid"]) == (229, 300)
    assert run_out.open == [(0, 229, 300)]


def test_a_spool_put_on_in_spoolman_is_found_by_a_resume_an_answer_crosses(run_out):
    """#300 went on in Spoolman's own page after #229's scan, whose answer lands inside the
    resume's read of the heads."""
    change = run_out.load(0, 229)
    run_out.heads[0] = 300
    run_out.during_read = lambda: run_out.answer(change, "came_off")
    run_out.tick("PRINTING", 0.43)
    assert [s[1:3] for s in run_out.swaps] == [(42, 229), (229, 300)]
