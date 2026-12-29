"""Group 72's review (2026-12-28), the rules of a mid-print change that no other test held:
each was broken there on purpose with every other test green, or was one of its findings (red
on 9e4fec66). On test_print_change_latch_72.py's rig: the real monitor tick by tick on the
made-up two-head XL.
"""
from __future__ import annotations

import json

import pytest

import print_deduct
import print_monitor
import print_tracker_store
import prusalink_api
import spoolman_api
import weigh_stamps

from spool_swap_harness import reset  # noqa: F401  (autouse: stores, an empty latch)
from test_core1_return_ejectall_js import NODE, NODE_SKIP_REASON
from test_print_change_engine_72 import Shop, _own_state  # noqa: F401
from test_print_change_latch_72 import (  # noqa: F401
    _edges, _lose, _record, _take_back, _words, printing, rig, run_out)
from test_print_change_question_72_js import _ask


# =========================================================================== #
# Where a change is cut                                                       #
# =========================================================================== #

def test_a_scan_after_a_pause_from_the_menu_is_cut_at_that_pause(printing):
    """Such a pause has no frozen figure of its own: the last look before the resume is it."""
    printing.tick("PAUSED", 0.42)
    printing.tick("PRINTING", 0.47)
    change = printing.load(0, 229)
    assert (change["where"], change["progress"], change["runout"]) == ("last_pause", 0.42, False)


def test_a_resume_from_the_park_fcc_lost_the_printer_at_is_still_that_pause(run_out):
    """Out of sight at the prompt, and seen again printing on from that very point: the print
    never moved unseen, so FCC still knows where the spool came off."""
    _lose(run_out)
    run_out.tick("PRINTING", 0.42)
    change = run_out.load(0, 229)
    assert (change["where"], change["progress"], change["lost"]) == ("last_pause", 0.42, None)


def test_a_change_at_a_busy_printer_ends_the_old_spools_share_when_it_stopped(printing):
    """A filament change from the pause menu shows BUSY: still that pause, from when it began."""
    printing.tick("PAUSED", 0.42)
    stopped = printing.latch["paused_at"]
    printing.tick("BUSY")
    printing.answer(printing.load(0, 229), "came_off")
    assert printing.latch["swap_log"][0]["at"] == stopped


def test_a_print_first_met_at_its_park_keeps_what_fcc_did_not_see(rig):
    """FCC met the print at its prompt, so a weighing there may lie before it looked: the
    swap says since when it can't tell, scanned at the prompt or after the resume."""
    rig.job = None
    rig.tick("IDLE")
    _lose(rig)
    rig.job = 1142
    rig.tick("ATTENTION", 0.42)
    since = rig.latch["unseen_from"]
    rig.answer(rig.load(1, 88), "came_off")
    rig.tick("PRINTING", 0.47)
    change = rig.load(0, 229)
    assert change["where"] == "last_pause"
    rig.answer(change, "came_off")
    assert [(e["position"], e["unseen_from"]) for e in rig.latch["swap_log"]] == [(1, since), (0, since)]


@pytest.mark.parametrize("state,runout", [("ATTENTION", True), ("PAUSED", False)])
def test_a_printer_that_stopped_since_the_last_look_ran_out_or_was_paused(printing, state, runout):
    printing.state = state
    change = printing.load(0, 229)
    assert (change["where"], change["runout"]) == ("pause", runout)


def test_a_second_run_out_scanned_after_the_resume_is_cut_at_its_own_pause(run_out):
    """The head's change at the first pause doesn't use up the second."""
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.tick("PRINTING", 0.50)
    run_out.tick("ATTENTION", 0.70)
    run_out.tick("PRINTING", 0.75)
    change = run_out.load(0, 300)
    assert (change["from_sid"], change["where"], change["progress"]) == (229, "last_pause", 0.70)


def test_the_print_is_never_said_to_be_before_its_last_pause(run_out):
    """The prompt's frozen figure can read past the first look after the resume."""
    run_out.tick("PRINTING", 0.41)
    change = run_out.load(0, 229)
    assert (change["progress"], change["reached"]) == (0.42, 0.42)


def test_a_look_or_two_missed_while_it_prints_hides_nothing(printing):
    _lose(printing, looks=2)
    printing.tick("PRINTING", 0.50)
    change = printing.load(0, 229)
    assert (change["where"], change["progress"], change["lost"]) == ("printing", 0.50, None)


def test_a_printer_that_doesnt_answer_the_move_is_as_fcc_last_saw_it(printing):
    printing.state = None
    change = printing.load(0, 229)
    assert (change["printing"], change["where"], change["lost"]) == (True, "printing", None)


def test_out_of_sight_the_figure_is_where_fcc_last_saw_the_print(run_out):
    """... never the pause before that, which FCC saw the print go on from."""
    run_out.tick("PRINTING", 0.50)
    _lose(run_out)
    run_out.state = None
    change = run_out.load(0, 229)
    assert (change["where"], change["progress"], change["lost"]["progress"]) == ("printing", 0.50, 0.50)


def test_a_change_while_it_prints_keeps_its_own_moment(printing):
    """The new spool's share begins at the move, however late the answer comes."""
    change = printing.load(0, 229)
    printing.latch["pending_changes"][0]["back_at"] = moved_at = 1000.0
    printing.answer(change, "came_off")
    assert printing.latch["swap_log"][0]["back_at"] == moved_at


def test_an_answer_after_a_resume_fcc_couldnt_read_says_when_the_print_went_on(run_out):
    change = run_out.load(0, 229)
    run_out.blip = True
    run_out.tick("PRINTING", 0.43)
    assert run_out.swaps == []
    run_out.answer(change, "came_off")
    assert run_out.latch["swap_log"][0]["back_at"] == run_out.latch["last_pause"]["back_at"]


# =========================================================================== #
# What the old spool came off with                                            #
# =========================================================================== #

@pytest.mark.parametrize("scanned", ["at the prompt", "after the resume"])
def test_the_weight_a_spool_came_off_with_is_the_parks(run_out, scanned):
    """#42 went on the scale at the prompt: what the move reads of it is no longer what it came
    off with. FCC read it when the printer stopped, and says when."""
    read_at = run_out.latch["park_heads"]["at_s"]
    if scanned == "after the resume":
        run_out.tick("PRINTING", 0.47)
    run_out.used[42] = 990.0
    run_out.answer(run_out.load(0, 229), "came_off")
    (event,) = run_out.latch["swap_log"]
    assert (event["from_used"], event["from_used_at"]) == (962.0, read_at)


@pytest.mark.parametrize("since,weighed", [(-60, False), (1, True)])
def test_the_tile_says_when_the_old_spool_was_weighed_since_it_came_off(run_out, since, weighed):
    """Its grams are "before this print" only while nobody weighed it at the pause."""
    stopped = run_out.latch["paused_at"]
    weigh_stamps.note(229, "Weigh", at=stopped + 1)
    weigh_stamps.note(42, "Weigh", at=stopped + since)
    assert run_out.load(0, 229)["weighed"] is weighed


@pytest.mark.parametrize("before, weighed", [(60, False), (-60, True)])
def test_the_tile_says_when_the_old_spool_was_weighed_during_the_print(run_out, before, weighed):
    """At an earlier stop, say: its grams aren't what it had before this print either."""
    weigh_stamps.note(42, "Weigh", at=run_out.latch["start_at"] - before)
    run_out.latch["paused_at"] += 3600
    change = run_out.load(0, 229)
    assert (change["weighed"], change["weighed_in_print"]) == (False, weighed)


# =========================================================================== #
# What the resume finds and says                                              #
# =========================================================================== #

def test_a_move_during_the_resumes_read_hides_no_other_heads_change(run_out):
    run_out.heads[1] = 88                   # changed where FCC wasn't told
    run_out.during_read = lambda: run_out.load(0, 229)
    run_out.tick("PRINTING", 0.43)
    assert run_out.swaps == [(1, 57, 88, 0.43, None)] and run_out.open == [(0, 42, 229)]


def test_a_move_during_the_resumes_read_is_not_denied(run_out):
    """The read may hold either spool of XL-1, so FCC can't say that nothing changed."""
    run_out.during_read = lambda: run_out.load(0, 229)
    run_out.tick("PRINTING", 0.43)
    assert not run_out.said("no change was recorded")


def test_a_later_resume_says_nothing_of_a_change_told_before(run_out):
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.tick("PRINTING", 0.43)
    run_out.tick("PAUSED", 0.60)
    run_out.log.clear()
    run_out.tick("PRINTING", 0.61)
    (line,) = run_out.said("resumed job 1142")
    assert "told about" not in line and "same spool on every head" in line


def test_the_resume_names_the_change_it_found_not_the_one_it_was_told(run_out):
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.load(1, 88)                     # its question still waits
    run_out.log.clear()
    run_out.tick("PRINTING", 0.43)
    (line,) = run_out.said("resumed job 1142")
    assert "a spool changed (T1: #57 → #88)" in line and "T0" not in line


@pytest.mark.parametrize("read", [True, False])
def test_the_resumes_line_has_its_own_dot_only_with_no_spool_drawn(run_out, monkeypatch, read):
    """Each spool brings its swatch; with no list read the numbers stand alone, and the line has
    the dot it always had."""
    colors = []
    monkeypatch.setattr(print_monitor.state, "add_log_entry",
                        lambda msg, category="INFO", color_hex=None, meta=None: colors.append((msg, color_hex)))
    monkeypatch.setattr(spoolman_api, "read_spool_list",
                        lambda archived=False: ([_record(42), _record(229)], None) if read else (None, "HTTP 500"))

    def heads(*a, **k):
        with spoolman_api.one_spool_list_read() as spools:
            spools.spools()
        return {0: 229, 1: 57}
    monkeypatch.setattr(print_deduct, "_snapshot_active_spools", heads)
    run_out.tick("PRINTING", 0.43)
    ((line, color),) = [(m, c) for m, c in colors if "resumed job 1142" in m]
    assert (line.count("fcc-log-swatch"), color) == ((2, None) if read else (0, "6cb2eb"))


# =========================================================================== #
# The record an answer leaves                                                 #
# =========================================================================== #

def test_a_second_change_the_resume_recorded_is_answered_as_one_swap(run_out):
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.tick("PRINTING", 0.50)
    run_out.tick("ATTENTION", 0.60)
    second = run_out.load(0, 300)
    run_out.tick("PRINTING", 0.64)
    assert run_out.answer(second, "came_off")["ok"] is True
    assert run_out.swaps == [(0, 42, 229, 0.42, "came_off"), (0, 229, 300, 0.60, "came_off")]


def test_fcc_had_it_wrong_changes_only_the_heads_last_swap(run_out):
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.tick("PRINTING", 0.50)
    run_out.tick("ATTENTION", 0.60)
    run_out.answer(run_out.load(0, 300), "came_off")
    run_out.answer(run_out.load(0, 301), "out_of_date")
    assert run_out.swaps == [(0, 42, 229, 0.42, "came_off"), (0, 229, 301, 0.60, "came_off")]


@pytest.mark.parametrize("answer", ["came_off", "out_of_date"])
def test_an_answer_about_a_spool_the_resume_didnt_find_there_is_refused(run_out, answer):
    """#300 went on in Spoolman's own page after the scan, and the resume recorded it: the
    question's #229 is no longer what the print has."""
    change = run_out.load(0, 229)
    run_out.heads[0] = 300
    run_out.tick("PRINTING", 0.43)
    out = run_out.answer(change, answer)
    assert (out["ok"], out["why"]) == (False, "stale")
    assert run_out.swaps == [(0, 42, 300, 0.43, None)] and run_out.latch["start_spools"]["0"] == 42


def test_a_change_the_record_moved_past_while_fcc_asked_the_printer_is_not_asked(run_out, monkeypatch):
    swap = {"seq": 0, "position": 0, "progress": 0.42, "from_sid": 42, "to_sid": 300, "runout": True}
    _while_it_asks_the_printer(run_out, monkeypatch, lambda: run_out.latch.update(swap_log=[swap]))
    assert run_out.load(0, 229) is None and run_out.open == []


def test_not_sure_about_one_head_says_nothing_of_another(run_out):
    one, other = run_out.load(0, 229), run_out.load(1, 88)
    run_out.answer(one, "not_sure")
    run_out.log.clear()
    run_out.answer(other, "not_sure")
    assert len(run_out.said("XL-2 changed during job 1142")) == 1


def test_what_an_edge_or_a_save_holds_never_changes_under_it(run_out):
    """The start and the swaps are replaced, never changed in place."""
    run_out.answer(run_out.load(1, 88), "came_off")
    start, swaps = run_out.latch["start_spools"], run_out.latch["swap_log"]
    kept = json.dumps([start, swaps])
    run_out.answer(run_out.load(0, 229), "out_of_date")
    run_out.tick("PRINTING", 0.43)
    assert json.dumps([start, swaps]) == kept and run_out.latch["start_spools"]["0"] == 229


# =========================================================================== #
# What is no print of this change                                             #
# =========================================================================== #

@pytest.mark.parametrize("state", ["STOPPED", "IDLE", "FINISHED"])
def test_a_print_that_ended_since_the_last_look_is_asked_nothing(printing, state):
    printing.state = state
    assert printing.load(0, 229) is None and printing.open == []


def test_a_new_print_takes_nothing_from_the_last_ones_pause(run_out, monkeypatch):
    """Each of this group's keys is named here: a list read from the code would miss the one
    the code forgot."""
    monkeypatch.setattr(print_monitor, "_dispatch_ambiguous_edge", lambda *a, **k: None)
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.load(1, 88)
    run_out.tick("PRINTING", 0.47)
    kept = ("pending_changes", "print_answers", "head_changed", "answered_heads", "last_pause", "unseen_run")
    run_out.latch["unseen_run"] = {"progress": 0.47}
    assert not [k for k in kept if k not in run_out.latch]
    run_out.job = 1143
    run_out.tick("PRINTING", 0.01)
    assert not [k for k in kept if k in run_out.latch]


# =========================================================================== #
# The move's own read takes a moment                                          #
# =========================================================================== #

def _while_it_asks_the_printer(rig, monkeypatch, act, then="ATTENTION"):
    """`act` runs once, while the next move waits for the printer's answer (`then`)."""
    todo = [act]

    def probe(fb, name):
        if todo:
            todo.pop()()
        return {"state": then}
    monkeypatch.setattr(prusalink_api, "get_printer_state", probe)


def test_a_head_that_held_no_spool_at_the_start_is_not_even_looked_into(rig, monkeypatch):
    rig.heads[0] = None
    rig.tick("PRINTING", 0.40)
    looks = []
    monkeypatch.setattr(prusalink_api, "get_printer_state", lambda *a: looks.append(a) or {"state": "PRINTING"})
    assert rig.load(0, 229) is None and looks == [] and rig.spool_reads == []


def test_a_change_the_resume_recorded_while_fcc_asked_the_printer_is_still_asked(run_out, monkeypatch):
    """The resume's own look found #229 on the head first: one swap, and its question stands."""
    def resumed():
        run_out.tick("PRINTING", 0.43)
        assert run_out.swaps == [(0, 42, 229, 0.43, None)]
    _while_it_asks_the_printer(run_out, monkeypatch, resumed, then="PRINTING")
    change = run_out.load(0, 229)
    assert run_out.open == [(0, 42, 229)]
    run_out.answer(change, "came_off")
    (swap,) = run_out.swaps
    assert swap[:3] == (0, 42, 229) and swap[4] == "came_off"


def test_a_second_move_onto_the_head_meanwhile_leaves_no_question_about_the_first(run_out, monkeypatch):
    _while_it_asks_the_printer(run_out, monkeypatch, lambda: run_out.load(0, 300))
    assert run_out.load(0, 229) is None and run_out.open == []


@pytest.mark.parametrize("meanwhile", ["it ended", "the next print"])
def test_a_print_that_goes_meanwhile_is_asked_nothing(run_out, monkeypatch, meanwhile):
    def gone():
        latch = print_monitor._PRINT_TRACKER["XL"]
        if meanwhile == "it ended":
            print_monitor._PRINT_TRACKER["XL"] = {"state": "FINISHED"}
        else:
            latch.update(job_id=1143, snapshot_job="1143")
    _while_it_asks_the_printer(run_out, monkeypatch, gone)
    assert run_out.load(0, 229) is None and run_out.open == []


# =========================================================================== #
# Kept over a restart                                                         #
# =========================================================================== #

def _on_disk():
    return print_tracker_store.load()["XL"]


def test_the_latch_file_is_written_from_a_copy(run_out, monkeypatch):
    """A move or an answer writes the latch on its own thread while the file is written."""
    given = []
    monkeypatch.setattr(print_tracker_store, "save", given.append)
    run_out.load(0, 229)
    assert given[-1]["XL"] == run_out.latch and given[-1]["XL"] is not run_out.latch


def test_a_question_a_move_closed_is_closed_after_a_restart_too(run_out):
    run_out.load(0, 229)
    run_out.load(0, 42)                     # put back: nothing to ask
    assert _on_disk()["pending_changes"] == []


def test_what_undo_took_back_is_kept_over_a_restart(run_out):
    change = run_out.load(0, 229)
    run_out.answer(change, "out_of_date")
    assert _on_disk()["start_spools"]["0"] == 229
    _take_back(change)
    assert _on_disk()["start_spools"]["0"] == 42 and not _on_disk().get("print_answers")


# =========================================================================== #
# Undo                                                                        #
# =========================================================================== #

def test_undo_of_a_second_answer_keeps_when_the_print_went_on_after_the_first(run_out):
    run_out.answer(run_out.load(0, 229), "came_off")
    second = run_out.load(0, 300)
    run_out.answer(second, "came_off")
    run_out.tick("PRINTING", 0.43)
    went_on = run_out.latch["swap_log"][0]["back_at"]
    run_out.heads[0] = 229
    assert _take_back(second) == "taken_back"
    (first,) = run_out.latch["swap_log"]
    assert (first["to_sid"], first["back_at"]) == (229, went_on)


def test_undo_of_a_second_answer_leaves_the_parks_heads_at_the_first(run_out, monkeypatch):
    """A cancel at the prompt names the spool the answer still standing put there."""
    fired = _edges(monkeypatch)
    run_out.answer(run_out.load(0, 229), "came_off")
    second = run_out.load(0, 300)
    run_out.answer(second, "came_off")
    run_out.heads[0] = 229
    _take_back(second)
    run_out.tick("STOPPED")
    assert next(h for h in fired["park_heads"]["heads"] if h["position"] == 0)["sid"] == 229


def test_undo_takes_back_that_heads_answer_alone(run_out):
    change, other = run_out.load(0, 229), run_out.load(1, 88)
    run_out.answer(other, "came_off")
    run_out.answer(change, "came_off")
    assert _take_back(change) == "taken_back"
    assert run_out.swaps == [(1, 57, 88, 0.42, "came_off")]
    # ... and its question is gone for good.
    assert run_out.answer(change, "came_off")["why"] == "stale"


def test_undo_drops_that_heads_question_alone(run_out):
    change = run_out.load(0, 229)
    run_out.load(1, 88)
    assert _take_back(change) == "dropped" and run_out.open == [(1, 57, 88)]


def test_undo_is_not_put_off_by_another_heads_answer_since(run_out):
    """Its answer took an earlier place in the print, so this one's swap has another number now."""
    other = run_out.load(1, 88)
    run_out.blip = True
    run_out.tick("PRINTING", 0.50)
    run_out.blip = False
    run_out.tick("ATTENTION", 0.60)
    change = run_out.load(0, 229)
    run_out.answer(change, "came_off")
    run_out.answer(other, "came_off")
    assert [(e["position"], e["seq"]) for e in run_out.latch["swap_log"]] == [(1, 0), (0, 1)]
    assert _take_back(change) == "taken_back"


def test_undo_of_a_record_put_right_twice_leaves_the_second(run_out):
    first = run_out.load(0, 229)
    run_out.answer(first, "out_of_date")
    run_out.answer(run_out.load(0, 300), "out_of_date")
    assert _take_back(first) == "review" and run_out.latch["start_spools"]["0"] == 300


def test_taking_an_answer_back_never_raises_into_undo(run_out, monkeypatch):
    change = run_out.load(0, 229)
    run_out.answer(change, "came_off")

    def broken(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(print_monitor, "_put_head_record", broken)
    assert _take_back(change) is None


# =========================================================================== #
# The answer's own words                                                      #
# =========================================================================== #

def test_an_answer_names_the_pause_not_where_the_print_is(run_out):
    run_out.tick("PRINTING", 0.47)
    out = run_out.answer(run_out.load(0, 229), "came_off")
    assert out["short"] == "XL-1: #42 came off at ~42% of job 1142, and #229 prints from there."


def test_a_refusal_with_no_toolhead_to_name(run_out):
    out = print_monitor.answer_head_change("XL", 1142, "gone", "came_off")
    assert out["msg"] == "FCC no longer waits for this answer: that toolhead changed again, or its move was undone."
    with pytest.raises(ValueError):
        print_monitor.answer_head_change("XL", 1142, "gone", "maybe")


# =========================================================================== #
# With print files not read there, no review is promised                      #
# =========================================================================== #

def test_no_line_promises_a_review_that_wont_come(run_out):
    run_out.downloads = False
    change = run_out.load(0, 229)
    run_out.log.clear()
    assert run_out.answer(change, "not_sure")["msg"] == "XL-1 changed during job 1142 (#42 → #229). Not answered."
    run_out.tick("PRINTING", 0.50)
    run_out.tick("PAUSED", 0.60)
    run_out.load(0, 300)
    (line,) = run_out.said("changed again during job 1142")
    assert _words(line).endswith("and its earlier change (#42 Acme PETG (White) → #229 Acme PETG (White)) has no answer.")
    print_monitor._PRINT_TRACKER["XL"] = {"state": "FINISHED"}
    assert run_out.answer(change, "came_off")["msg"] == "Job 1142 ended before your answer reached FCC."
    assert print_monitor.taken_back_words("review", "XL-1", 1142) == [
        "XL-1 changed again during job 1142, so FCC can't take back all you told it about it."]


def test_a_change_out_of_sight_promises_no_split_there(run_out):
    run_out.downloads = False
    _lose(run_out)
    msg = run_out.answer(run_out.load(0, 229), "came_off")["msg"]
    assert msg == ("XL-1: #42 came off during job 1142, and #229 is on it now. FCC couldn't see the printer then, "
                   "so it can't tell where.")


# =========================================================================== #
# What the review found                                                      #
# =========================================================================== #

@pytest.mark.parametrize("pause", ["the print's first", "a later one"])
def test_a_resume_whose_job_read_failed_is_still_that_pause(run_out, pause):
    """The printer said it prints on, and its job read got no answer that once: a spool scanned
    next came off at the pause FCC just saw, never at an older one or where the print is now."""
    at, head, old, new = 0.42, 0, 42, 229
    if pause == "a later one":
        run_out.answer(run_out.load(0, 229), "came_off")
        run_out.tick("PRINTING", 0.50)
        run_out.tick("ATTENTION", 0.70)
        at, head, old, new = 0.70, 1, 57, 88
    job, run_out.job = run_out.job, None
    run_out.tick("PRINTING", at + 0.01)
    run_out.job = job
    run_out.tick("PRINTING", at + 0.05)
    change = run_out.load(head, new)
    assert (change["from_sid"], change["where"], change["progress"]) == (old, "last_pause", at)


def test_a_print_begun_out_of_sight_was_seen_since_its_start_read(printing, monkeypatch):
    """FCC lost sight of job 1142 and saw 1143 next: what it missed was the last print's, so a
    change in this one is placed, and 1142's percent is never said of it."""
    monkeypatch.setattr(print_monitor, "_dispatch_ambiguous_edge", lambda *a, **k: None)
    printing.tick("PRINTING", 0.47)
    _lose(printing)
    printing.job = 1143
    printing.tick("PRINTING", 0.01)
    printing.tick("PRINTING", 0.10)
    change = printing.load(0, 229)
    assert (change["job_id"], change["progress"], change["lost"]) == (1143, 0.10, None)


def test_an_answer_before_the_monitor_saw_the_pause_is_not_denied_at_the_resume(printing):
    """Answered seconds after the printer stopped: the print hasn't gone on, and its resume's
    line names the change FCC was told about."""
    printing.state, printing.progress = "ATTENTION", 0.42
    printing.answer(printing.load(0, 229), "came_off")
    assert "back_at" not in printing.latch["swap_log"][0]
    printing.tick("ATTENTION", 0.42)
    printing.tick("PRINTING", 0.43)
    (line,) = printing.said("resumed job 1142")
    assert "the change FCC was told about (T0: #42 → #229)" in line and "no change was recorded" not in line


@pytest.mark.skipif(NODE is None, reason=NODE_SKIP_REASON)
def test_a_print_that_went_on_seconds_ago_is_not_said_to_be_paused(monkeypatch, tmp_path):
    """Resumed on the printer, and the spool scanned before the monitor's next look: the move's
    own probe says it prints, and so does the question."""
    shop = Shop(monkeypatch)
    shop.tick("PRINTING", 0.40)
    shop.tick("ATTENTION", 0.42)
    shop.state = "PRINTING"
    (change,) = shop.move("LR-MDB-1", 229, slot="1", confirm_active_print=True)["print_changes"]
    res = _ask(tmp_path, f"""await ask({{ print_changes: [{json.dumps(change)}] }});
return {{ msg: part(html().pop(), 'fcc-apc-msg') }};""")
    assert res["msg"].startswith("XL is printing (~42% of job 1142), and was last paused at ~42%."), res["msg"]
