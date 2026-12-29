"""Group 72: a spool changed on a toolhead while its printer prints, as FCC keeps it on
the running print (print_monitor's latch).

Right after such a move FCC asks whether the old spool came off there or FCC's record was
wrong (Derek, 2026-12-27). These tests drive the real monitor tick by tick on a made-up
two-head XL and hold what a change and its answer record, that the resume capture never
records an answered change again, that an answer racing the monitor's own reads and saves
is kept, what Undo puts back, and the words FCC says.
"""
from __future__ import annotations

import copy
import json
import os
import re
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import print_deduct  # noqa: E402
import print_monitor  # noqa: E402
import print_tracker_store  # noqa: E402
import prusalink_api  # noqa: E402
import spoolman_api  # noqa: E402

from spool_swap_harness import reset  # noqa: E402,F401  (autouse: stores, an empty latch)

FB = "http://fb"
HEAD = {0: "XL-1", 1: "XL-2"}


def _record(sid, used=100.0, left=900.0, color="ffffff", name="White"):
    """A spool as Spoolman answers it."""
    return {"id": sid, "used_weight": used, "remaining_weight": left, "extra": {},
            "filament": {"name": name, "material": "PETG", "color_hex": color, "vendor": {"name": "Acme"}}}


class Rig:
    """The XL as FCC meets it: what its heads hold in Spoolman, what PrusaLink says, and
    FCC's own monitor and move hook run against them."""

    def __init__(self, monkeypatch):
        self.heads = {0: 42, 1: 57}
        self.used = {42: 962.0, 57: 10.0, 229: 325.0, 300: 5.0}
        self.state = "PRINTING"
        self.progress = 0.40
        self.job = 1142
        self.log = []
        self.broke = []             # a note that broke, which FCC only says in hub.log
        self.during_read = None     # called once inside the monitor's next heads read
        self.read_first = True      # ... after the read took the heads (False: before)
        self.reads = 0
        self.blip = False           # Spoolman doesn't answer the monitor's heads read
        self.downloads = True
        self.spool_reads = []
        self.ahead = 0.0            # minutes a test lets go by
        clock = time.time
        monkeypatch.setattr(time, "time", lambda: clock() + 60 * self.ahead)
        monkeypatch.setattr(print_deduct, "_snapshot_active_spools", lambda *a, **k: self._read())
        monkeypatch.setattr(print_deduct, "_capture_print_heads", lambda *a, **k: self._capture())
        monkeypatch.setattr(prusalink_api, "get_printer_state", lambda fb, name: self._probe())
        monkeypatch.setattr(prusalink_api, "get_printer_job", lambda fb, name: self._job())
        monkeypatch.setattr(prusalink_api, "print_file_downloads_on", lambda: self.downloads)
        monkeypatch.setattr(spoolman_api, "get_spool", self._get_spool)
        monkeypatch.setattr(app_module.state.logger, "warning",
                            lambda m, *a: self.broke.append(m) if "couldn't note" in m else None)
        monkeypatch.setattr(print_monitor, "_fcc_owns_completion_deduct", lambda: True)
        monkeypatch.setattr(app_module.state, "add_log_entry",
                            lambda msg, category="INFO", color_hex=None, meta=None:
                            self.log.append((category, msg)))

    # -- what FCC reads -----------------------------------------------------
    def _probe(self):
        if self.state is None:
            return None
        return {"state": self.state, "is_active": self.state in ("PRINTING", "PAUSING", "RESUMING")}

    def _job(self):
        if self.state is None or self.job is None:
            return None
        return {"job_id": self.job, "filename": "/usb/BRACKET.BGC", "progress": self.progress}

    def _get_spool(self, sid):
        self.spool_reads.append(int(sid))
        return _record(int(sid), used=self.used.get(int(sid), 0.0))

    def _during(self, take):
        self.reads += 1
        act, self.during_read = self.during_read, None
        if act is not None and not self.read_first:
            act()
        out = take()
        if act is not None and self.read_first:
            act()
        return out

    def _read(self):
        return self._during(lambda: {} if self.blip else dict(self.heads))

    def _capture(self):
        return self._during(lambda: [
            {"toolhead": HEAD[p], "position": p, "sid": s, "sids": [] if s is None else [s],
             "used": {} if s is None else {str(s): self.used.get(s, 0.0)}}
            for p, s in sorted(self.heads.items())])

    # -- what happens -------------------------------------------------------
    def tick(self, state=None, progress=None):
        if state is not None:
            self.state = state
        if progress is not None:
            self.progress = progress
        print_monitor._track_print_edge("XL", self._probe(), FB)

    def load(self, pos, sid):
        """The engine's own order: the resident comes off, the write lands, FCC notes it."""
        off = self.heads.get(pos)
        residents = [] if off is None else [_record(off, used=self.used.get(off, 0.0))]
        self.heads[pos] = sid
        change = print_monitor.note_head_change(
            "XL", HEAD[pos], pos, _record(sid, used=self.used.get(sid, 0.0)), residents)
        return change if change and change.get("asks", True) else None      # what the page asks about

    def answer(self, change, answer):
        return print_monitor.answer_head_change("XL", change["job_id"], change["key"], answer,
                                                toolhead=change["toolhead"])

    # -- what FCC has -------------------------------------------------------
    @property
    def latch(self):
        return print_monitor._PRINT_TRACKER["XL"]

    @property
    def swaps(self):
        return [(e["position"], e["from_sid"], e["to_sid"], round(e["progress"], 4), e.get("asked"))
                for e in self.latch.get("swap_log") or []]

    @property
    def open(self):
        return [(c["position"], c["from_sid"], c["to_sid"]) for c in self.latch.get("pending_changes") or []]

    def said(self, words):
        return [m for _c, m in self.log if words in m]


@pytest.fixture
def rig(monkeypatch):
    return Rig(monkeypatch)


@pytest.fixture
def printing(rig):
    """Job 1142 printing at 40%, #42 on XL-1 and #57 on XL-2."""
    rig.tick("PRINTING", 0.40)
    return rig


@pytest.fixture
def run_out(printing):
    """... and #42 ran out at 42%: the printer waits at its prompt."""
    printing.tick("ATTENTION", 0.42)
    return printing


# =========================================================================== #
# What a change is, and where it is cut                                       #
# =========================================================================== #

def test_a_plain_print_is_kept_exactly_as_before(rig):
    """No change: the latch holds the start and nothing of this group's."""
    rig.tick("PRINTING", 0.10)
    rig.tick("PRINTING", 0.90)
    assert rig.latch["start_spools"] == {"0": 42, "1": 57}
    assert "swap_log" not in rig.latch
    assert not [k for k in print_monitor._CHANGE_KEYS if k in rig.latch]


def test_a_change_at_a_run_out_is_noted_with_its_cut(run_out):
    change = run_out.load(0, 229)
    assert (change["from_sid"], change["to_sid"], change["toolhead"]) == (42, 229, "XL-1")
    assert (change["job_id"], change["progress"], change["runout"]) == (1142, 0.42, True)
    assert change["printing"] is False and change["where"] == "pause" and not change["lost"]
    assert run_out.open == [(0, 42, 229)]
    # Nothing about the print itself changes until it is answered.
    assert run_out.latch["start_spools"] == {"0": 42, "1": 57} and "swap_log" not in run_out.latch
    # ... and a restart finds it.
    saved = print_tracker_store.load()["XL"]["pending_changes"]
    assert [c["key"] for c in saved] == [change["key"]]


def test_a_pause_from_the_menu_is_no_run_out(printing):
    printing.tick("PAUSED", 0.42)
    change = printing.load(0, 229)
    assert (change["progress"], change["runout"], change["where"]) == (0.42, False, "pause")


def test_a_change_names_both_spools(run_out):
    spools = run_out.load(0, 229)["spools"]
    assert spools["42"]["name"] == "Acme PETG (White)" and spools["42"]["color"] == "ffffff"
    assert spools["229"]["name"] == "Acme PETG (White)" and spools["229"]["grams"] == 900.0
    assert run_out.spool_reads == []        # both records came with the move


def test_a_change_while_printing_with_no_pause_seen_is_cut_now(printing):
    printing.tick("PRINTING", 0.55)
    change = printing.load(0, 229)
    assert change["printing"] is True and change["where"] == "printing"
    assert (change["progress"], change["runout"]) == (0.55, False)


def test_a_spool_scanned_after_the_resume_is_cut_at_the_pause(run_out):
    """The usual run-out: the print goes on first, and the spool is scanned after. A spool
    can't come off a moving head, so it came off at the pause."""
    run_out.tick("PRINTING", 0.47)
    change = run_out.load(0, 229)
    assert change["printing"] is True and change["where"] == "last_pause"
    assert (change["progress"], change["runout"], change["reached"]) == (0.42, True, 0.47)
    run_out.answer(change, "came_off")
    event = run_out.latch["swap_log"][0]
    pause = run_out.latch["last_pause"]
    assert (event["at"], event["back_at"]) == (pause["at"], pause["back_at"])
    assert event["at"] < event["back_at"]


def test_a_pause_that_already_has_its_change_is_not_cut_at_again(run_out):
    first = run_out.load(0, 229)
    run_out.answer(first, "came_off")
    run_out.tick("PRINTING", 0.60)
    second = run_out.load(0, 300)
    assert (second["from_sid"], second["progress"], second["where"]) == (229, 0.60, "printing")
    # Another head had no change at that pause, so a change of it is cut there.
    assert run_out.load(1, 88)["progress"] == 0.42


def test_a_pause_whose_resume_look_had_no_job_is_still_the_last_one(printing):
    """A pause from the menu at 41% with nothing changed, a run-out at 80%, and the job read
    fails once as the print goes on. #42 came off at 80%, never at 41%."""
    printing.tick("PAUSED", 0.41)
    printing.tick("PRINTING", 0.41)
    printing.tick("PRINTING", 0.79)
    printing.tick("ATTENTION", 0.80)
    job, printing.job = printing.job, None
    printing.tick("PRINTING")
    printing.job = job
    printing.tick("PRINTING", 0.81)
    change = printing.load(0, 229)
    assert (change["where"], change["progress"], change["runout"]) == ("last_pause", 0.80, True)


@pytest.mark.parametrize("seen", ["printing again", "not looked at since"])
def test_a_stop_fcc_saw_only_as_busy_is_the_last_one(printing, seen):
    """The prompt came and went between two looks, and FCC saw the printer BUSY with the new
    filament: a stop all the same, and later than the pause before it."""
    printing.tick("PAUSED", 0.41)
    printing.tick("PRINTING", 0.41)
    printing.tick("PRINTING", 0.79)
    printing.tick("BUSY")
    printing.state = "PRINTING"
    if seen == "printing again":
        printing.tick("PRINTING", 0.80)
    change = printing.load(0, 229)
    assert (change["progress"], change["runout"]) == (0.79, False)
    assert change["where"] == ("last_pause" if seen == "printing again" else "pause")


def test_an_older_run_outs_marks_never_make_a_pause_a_run_out(run_out):
    """The heads read failed as the print went on from the run-out, so its marks stayed on the
    latch: a pause from the menu later was a run-out too, and its spool was charged the path."""
    run_out.blip = True
    run_out.tick("PRINTING", 0.43)
    run_out.blip = False
    run_out.tick("PAUSED", 0.60)
    change = run_out.load(1, 88)
    assert (change["progress"], change["runout"]) == (0.60, False)
    run_out.tick("PRINTING", 0.60)
    run_out.log.clear()
    run_out.tick("ATTENTION", 0.80)
    assert run_out.said("parked at ATTENTION during job 1142 at ~80.0%")


def test_the_page_hears_from_where_fcc_would_have_it_wrong(run_out):
    """None: since the start. After an answered swap, since that; and a spool that was on before
    it was on all along, since the swap never happened."""
    first = run_out.load(0, 229)
    assert first["since"] is None
    run_out.answer(first, "came_off")
    run_out.tick("PRINTING", 0.50)
    run_out.tick("PAUSED", 0.70)
    second = run_out.load(0, 300)
    assert second["since"] == 0.42
    # What the question said is what the answer records.
    short = run_out.answer(second, "out_of_date")["short"]
    assert short == "XL-1: #300 has been on it since ~42% of job 1142 (FCC had #229)."
    run_out.tick("PRINTING", 0.70)
    run_out.tick("PAUSED", 0.90)
    back = run_out.load(0, 42)
    assert back["since"] is None
    assert run_out.answer(back, "out_of_date")["short"] == "XL-1: #42 was on it all along in job 1142 (FCC had #300)."
    assert run_out.swaps == [] and run_out.latch["start_spools"] == {"0": 42, "1": 57}


def test_a_swap_the_resume_recorded_of_a_change_is_no_change_before_it(run_out):
    """Scanned at the pause, and answered after the print went on."""
    run_out.during_read = None
    change = run_out.load(0, 229)
    run_out.tick("PRINTING", 0.47)
    assert len(run_out.swaps) == 1 and change["since"] is None
    late = run_out.load(0, 300)
    assert late["since"] is None and late["from_sid"] == 42


def test_a_second_change_at_a_run_out_is_no_second_run_out(run_out):
    """#229 went on and off again at the prompt: the filament in the path was #42's alone."""
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.answer(run_out.load(0, 300), "came_off")
    assert [(e["from_sid"], e["runout"]) for e in run_out.latch["swap_log"]] == [(42, True), (229, False)]


def test_a_change_the_resume_records_as_it_is_noted_keeps_its_pause(run_out, monkeypatch):
    """The resume's look lands while FCC asks the printer about this very move, and records the
    swap itself: the change is still cut at that pause, run-out and all."""
    real, asked = prusalink_api.get_printer_state, []

    def probe(fb, name):
        if not asked:
            asked.append(name)
            run_out.tick("PRINTING", 0.47)
        return real(fb, name)
    monkeypatch.setattr(prusalink_api, "get_printer_state", probe)
    change = run_out.load(0, 229)
    assert (change["where"], change["progress"], change["runout"]) == ("last_pause", 0.42, True)


def test_two_pauses_at_one_percent_are_two_pauses(run_out):
    """The printer's percent can stand still between them: which stop a swap was made at is a
    matter of when, never of where."""
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.tick("PRINTING", 0.42)
    run_out.tick("PAUSED", 0.42)
    run_out.tick("PRINTING", 0.42)
    run_out.tick("PRINTING", 0.60)
    change = run_out.load(0, 300)
    assert (change["from_sid"], change["where"], change["progress"]) == (229, "last_pause", 0.42)


def test_a_change_scanned_before_the_monitor_looked_is_cut_where_the_print_stood(printing):
    """FCC's last look said 40%; the printer stopped at 42%, which FCC reads moments later."""
    printing.state = "ATTENTION"
    one, other = printing.load(0, 229), printing.load(1, 88)
    printing.answer(one, "came_off")
    assert printing.swaps == [(0, 42, 229, 0.40, "came_off")]
    printing.tick("ATTENTION", 0.42)
    printing.tick("PRINTING", 0.43)
    assert (0, 42, 229, 0.42, "came_off") in printing.swaps
    printing.answer(other, "came_off")
    assert (1, 57, 88, 0.42, "came_off") in printing.swaps
    (line,) = printing.said("resumed job 1142")
    assert "no change was recorded" not in line


def test_a_move_seconds_after_the_printer_stopped_is_at_a_pause(printing):
    """The monitor hasn't looked since: the move's own probe says the printer waits."""
    printing.state = "ATTENTION"
    change = printing.load(0, 229)
    assert (change["printing"], change["where"], change["runout"]) == (False, "pause", True)


def test_a_printer_busy_at_its_prompt_is_still_at_that_pause(run_out):
    """A filament loaded at the prompt shows BUSY until the print goes on."""
    run_out.tick("BUSY")
    change = run_out.load(0, 229)
    assert (change["printing"], change["where"], change["progress"], change["runout"]) == (False, "pause", 0.42, True)


def test_an_eject_then_a_load_asks_about_the_spool_fcc_had(run_out):
    """The head is empty at the load: its spool came off in a move of its own. FCC names it
    from the print's record, and its weight from the read at the park."""
    run_out.heads[0] = None
    change = run_out.load(0, 229)
    assert (change["from_sid"], change["to_sid"]) == (42, 229)
    assert change["spools"]["42"]["name"] == "Acme PETG (White)" and run_out.spool_reads == [42]
    run_out.answer(change, "came_off")
    assert run_out.latch["swap_log"][0]["from_used"] == 962.0


def test_an_eject_at_a_pause_from_the_menu_leaves_no_weight_to_compare(printing):
    """No read at such a pause, and the head was empty at the load: FCC has no figure for
    the old spool from when it came off, and says so by leaving it out."""
    printing.tick("PAUSED", 0.42)
    printing.heads[0] = None
    printing.answer(printing.load(0, 229), "came_off")
    assert "from_used" not in printing.latch["swap_log"][0]


def test_the_weight_a_spool_came_off_with(printing):
    printing.tick("PAUSED", 0.42)
    printing.answer(printing.load(0, 229), "came_off")
    assert printing.latch["swap_log"][0]["from_used"] == 962.0


@pytest.mark.parametrize("why", ["idle", "ended on the latch", "ended since the last look",
                                 "no start read", "empty at the start", "the same spool"])
def test_nothing_is_noted(rig, why):
    if why == "idle":
        rig.job = None
        rig.tick("IDLE")
    else:
        if why == "no start read":
            rig.heads = {}
        if why == "empty at the start":
            rig.heads[0] = None
        rig.tick("PRINTING", 0.40)
    if why == "ended on the latch":
        print_monitor._PRINT_TRACKER["XL"]["state"] = "FINISHED"
    if why == "ended since the last look":
        rig.state = "FINISHED"
    rig.heads.setdefault(0, None)
    assert rig.load(0, 42 if why == "the same spool" else 229) is None
    assert not (print_monitor._PRINT_TRACKER.get("XL") or {}).get("pending_changes")
    assert rig.log == [] and rig.broke == []        # a note that broke answers None too


def test_a_printer_fcc_does_not_watch_notes_nothing(rig):
    assert rig.load(0, 229) is None
    assert "XL" not in print_monitor._PRINT_TRACKER


@pytest.mark.parametrize("said", [None, "not_sure"])
@pytest.mark.parametrize("went_on", [False, True])
def test_the_right_spool_scanned_over_a_wrong_one_is_one_change(run_out, went_on, said):
    """#229 was the wrong spool; #300 is scanned over it, at the prompt or once the print has gone
    on. Nothing was printed with #229, so FCC asks once more, about #42 and #300 at that stop, and
    its record holds nothing of #229."""
    first = run_out.load(0, 229)
    if said:
        run_out.answer(first, said)
    if went_on:
        run_out.tick("PRINTING", 0.47)
        assert run_out.swaps == [(0, 42, 229, 0.42, None)]      # the resume recorded it itself
    run_out.log.clear()
    change = run_out.load(0, 300)
    assert (change["from_sid"], change["to_sid"], change["progress"], change["runout"]) == (42, 300, 0.42, True)
    assert change["printing"] is went_on and set(change["spools"]) == {"42", "300"} and run_out.log == []
    assert run_out.open == [(0, 42, 300)]
    assert run_out.swaps == ([(0, 42, 300, 0.42, None)] if went_on else [])
    assert run_out.answer(first, "came_off")["why"] == "stale"
    out = run_out.answer(change, "came_off")
    assert out["msg"] == ("XL-1: #42 came off at ~42% of job 1142, and #300 prints from there. "
                          "FCC splits XL-1's grams there when the print ends.")
    (event,) = run_out.latch["swap_log"]
    assert run_out.swaps == [(0, 42, 300, 0.42, "came_off")]
    assert (event["runout"], event["from_used"]) == (True, 962.0)


@pytest.mark.parametrize("went_on", [False, True])
def test_fcc_had_it_wrong_after_a_wrong_scan_starts_with_the_right_spool(run_out, went_on):
    run_out.load(0, 229)
    if went_on:
        run_out.tick("PRINTING", 0.47)
    run_out.answer(run_out.load(0, 300), "out_of_date")
    assert run_out.swaps == [] and run_out.latch["start_spools"]["0"] == 300


def test_a_wrong_scan_put_right_while_it_prints_is_cut_where_the_print_is_now(printing):
    """No stop was near either scan, so "here" is where the question is asked."""
    printing.tick("PRINTING", 0.47)
    printing.load(0, 229)
    printing.tick("PRINTING", 0.55)
    change = printing.load(0, 300)
    assert (change["from_sid"], change["where"], change["progress"], change["reached"]) == (42, "printing", 0.55, 0.55)


def test_a_later_change_closes_the_older_question_of_that_head_only(run_out):
    first = run_out.load(0, 229)
    other = run_out.load(1, 88)
    run_out.tick("PRINTING", 0.47)      # the resume records both changes itself
    second = run_out.load(0, 300)
    assert (second["from_sid"], second["to_sid"]) == (42, 300)
    late = run_out.answer(first, "came_off")
    assert (late["ok"], late["why"]) == (False, "stale")
    assert run_out.answer(other, "came_off")["ok"] is True
    assert (1, 57, 88, 0.42, "came_off") in run_out.swaps


def test_a_spool_put_back_closes_the_question(run_out):
    change = run_out.load(0, 229)
    assert run_out.load(0, 42) is None
    assert run_out.open == [] and run_out.answer(change, "came_off")["why"] == "stale"
    assert run_out.swaps == []


@pytest.mark.parametrize("scanned", ["at the prompt", "after the resume"])
def test_a_wrong_scan_put_right_while_it_prints_leaves_nothing(run_out, scanned):
    """A spool can't change on a moving head: with no stop since the wrong scan, #42 never
    came off, whatever the resume made of the record in between. One line says what FCC took it for."""
    if scanned == "at the prompt":
        run_out.answer(run_out.load(0, 229), "not_sure")
        run_out.tick("PRINTING", 0.43)
        assert run_out.swaps == [(0, 42, 229, 0.42, None)]
    else:
        run_out.tick("PRINTING", 0.43)
        run_out.load(0, 229)
    run_out.tick("PRINTING", 0.60)
    run_out.log.clear()
    assert run_out.load(0, 42) is None
    assert run_out.open == [] and run_out.swaps == [] and len(run_out.log) == 1
    assert _words(run_out.log[0][1]) == ("🔁 XL-1: #42 Acme PETG (White) is back on it during job 1142, so FCC takes the "
                                         "scan of #229 Acme PETG (White) as a slip and asks nothing about it.")
    run_out.tick("PAUSED", 0.70)
    run_out.tick("PRINTING", 0.70)
    assert run_out.swaps == [] and run_out.latch["start_spools"]["0"] == 42


@pytest.mark.parametrize("since", ["a stop", "one the monitor hasn't seen", "a stretch out of sight"])
def test_a_spool_put_back_after_another_stop_is_a_change_of_its_own(run_out, since):
    """#229 went on at 42% and nobody answered; the print stopped again and #42 is back. #229
    may have printed in between: the review was promised, and FCC asks about #229 now."""
    run_out.answer(run_out.load(0, 229), "not_sure")
    run_out.tick("PRINTING", 0.43)
    if since == "a stop":
        run_out.tick("ATTENTION", 0.80)
    elif since == "one the monitor hasn't seen":
        run_out.tick("PRINTING", 0.80)
        run_out.state = "PAUSED"
    else:
        state = _lose(run_out)
        run_out.tick(state, 0.80)
    change = run_out.load(0, 42)
    assert (change["from_sid"], change["to_sid"]) == (229, 42)
    assert run_out.swaps == [(0, 42, 229, 0.42, None)]


def test_an_unanswered_change_never_leaves_an_old_name_behind(run_out):
    """#229, scanned after the resume with no answer, ran out at 80% and was zeroed, so FCC took
    it off its head; then #300 goes on. The head is empty, and FCC asks about #229, never
    about #42, which came off at 42%."""
    run_out.tick("PRINTING", 0.43)
    run_out.load(0, 229)
    run_out.tick("PRINTING", 0.60)
    run_out.tick("ATTENTION", 0.80)
    run_out.heads[0] = None
    run_out.log.clear()
    change = run_out.load(0, 300)
    assert (change["from_sid"], change["to_sid"], change["progress"]) == (229, 300, 0.80)
    white = "Acme PETG (White)"
    assert [_words(m) for _c, m in run_out.log] == [
        f"🔁 XL-1 changed again during job 1142 (#229 {white} → #300 {white}), and its earlier change "
        f"(#42 {white} → #229 {white}) has no answer, so its review asks when the print ends, if the print used it."]
    # ... and no split is promised for a head whose review asks.
    assert run_out.answer(change, "came_off")["msg"] == (
        "XL-1: #229 came off at ~80% of job 1142, and #300 prints from there. An earlier "
        "change on XL-1 has no answer, so the print's review asks how to split its grams.")
    run_out.tick("PRINTING", 0.80)
    assert run_out.swaps == [(0, 42, 229, 0.42, None), (0, 229, 300, 0.80, "came_off")]


@pytest.mark.parametrize("head", ["still holds it", "emptied at the prompt"])
def test_a_spool_fcc_never_saw_go_on_is_left_to_the_review(printing, head):
    """#300 went on in Spoolman's own page while the print ran. FCC had #42 down, so it can't
    ask about #300: the change is kept with no answer, and one line says why."""
    printing.heads[0] = 300
    printing.tick("ATTENTION", 0.42)
    if head != "still holds it":
        printing.heads[0] = None
    printing.log.clear()
    assert printing.load(0, 229) is None and printing.open == []
    assert printing.swaps == [(0, 300, 229, 0.42, None)]
    white = "Acme PETG (White)"
    assert [_words(m) for _c, m in printing.log] == [
        f"🔁 XL-1 changed during job 1142 (#300 {white} → #229 {white}). FCC had #42 {white} down for it and "
        f"didn't see #300 {white} go on, so its review asks when the print ends, if the print used it."]
    # The next change is asked about as any other, and the resume finds nothing to add.
    change = printing.load(0, 88)
    assert (change["from_sid"], change["to_sid"]) == (229, 88)
    printing.answer(change, "came_off")
    printing.tick("PRINTING", 0.43)
    assert printing.swaps == [(0, 300, 229, 0.42, None), (0, 229, 88, 0.42, "came_off")]


def test_the_prints_own_spool_on_a_head_with_two_is_asked_about(run_out):
    """XL-1 held #42 and #57 by FCC's record, and #229 took both off: #42 is the one FCC has
    down for the print, so there is something to ask."""
    change = print_monitor.note_head_change("XL", "XL-1", 0, _record(229), [_record(57), _record(42)])
    assert (change["from_sid"], change["to_sid"]) == (42, 229) and run_out.log[1:] == []


# =========================================================================== #
# The answers                                                                 #
# =========================================================================== #

def test_came_off_at_the_pause_is_one_swap_and_the_resume_adds_none(run_out):
    change = run_out.load(0, 229)
    out = run_out.answer(change, "came_off")
    assert out["ok"] is True and out["recorded"] == "came_off"
    assert run_out.swaps == [(0, 42, 229, 0.42, "came_off")]
    event = run_out.latch["swap_log"][0]
    assert event["runout"] is True and event["at"] == run_out.latch["paused_at"]
    assert "back_at" not in event       # the printer still waits
    run_out.log.clear()
    run_out.tick("PRINTING", 0.43)
    assert run_out.swaps == [(0, 42, 229, 0.42, "came_off")]
    assert run_out.latch["swap_log"][0]["back_at"] >= event["at"]
    assert run_out.open == []
    # The resume's line doesn't deny the change FCC was told about.
    assert run_out.said("resumed job 1142") and not run_out.said("no change was recorded")


def test_came_off_after_the_resume_is_the_swap_the_resume_recorded(run_out):
    change = run_out.load(0, 229)
    run_out.tick("PRINTING", 0.47)
    # Cut where the printer stopped, as the move noted it (the resume's own sample had moved on).
    assert run_out.swaps == [(0, 42, 229, 0.42, None)]
    back_at = run_out.latch["swap_log"][0]["back_at"]
    run_out.answer(change, "came_off")
    assert run_out.swaps == [(0, 42, 229, 0.42, "came_off")]
    assert run_out.latch["swap_log"][0]["back_at"] == back_at


def test_fcc_had_it_wrong_replaces_the_start_and_the_resume_adds_nothing(run_out):
    change = run_out.load(0, 229)
    assert run_out.answer(change, "out_of_date")["recorded"] == "out_of_date"
    assert run_out.latch["start_spools"] == {"0": 229, "1": 57} and run_out.swaps == []
    run_out.tick("PRINTING", 0.43)
    assert run_out.latch["start_spools"] == {"0": 229, "1": 57} and run_out.swaps == []


def test_fcc_had_it_wrong_takes_back_the_swap_the_resume_recorded(run_out):
    change = run_out.load(0, 229)
    run_out.tick("PRINTING", 0.47)
    run_out.answer(change, "out_of_date")
    assert run_out.latch["start_spools"]["0"] == 229 and run_out.swaps == []


def test_fcc_had_it_wrong_goes_back_to_the_last_change_only(run_out):
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.tick("PRINTING", 0.50)
    run_out.answer(run_out.load(0, 300), "out_of_date")
    assert run_out.latch["start_spools"]["0"] == 42
    assert run_out.swaps == [(0, 42, 300, 0.42, "came_off")]


def test_a_change_that_turns_out_to_be_none_leaves_no_swap(run_out):
    """#229 went on at the pause and FCC was told so; then #42 is put back: "FCC had it
    wrong, #42 was on it all along" leaves the print with #42 alone."""
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.answer(run_out.load(0, 42), "out_of_date")
    assert run_out.latch["start_spools"]["0"] == 42 and run_out.swaps == []


def test_not_sure_records_nothing_and_the_resume_still_sees_the_change(run_out):
    change = run_out.load(0, 229)
    assert run_out.answer(change, "not_sure")["recorded"] == "not_sure"
    assert run_out.latch["start_spools"]["0"] == 42 and "swap_log" not in run_out.latch
    run_out.tick("PRINTING", 0.42)
    assert run_out.swaps == [(0, 42, 229, 0.42, None)]      # today's own record, no answer


def test_two_heads_changed_at_one_pause_are_two_swaps_in_order(run_out):
    a, b = run_out.load(0, 229), run_out.load(1, 88)
    run_out.answer(b, "came_off")
    run_out.answer(a, "came_off")
    run_out.tick("PRINTING", 0.43)
    assert sorted(run_out.swaps) == [(0, 42, 229, 0.42, "came_off"), (1, 57, 88, 0.42, "came_off")]
    assert [e["seq"] for e in run_out.latch["swap_log"]] == [0, 1]


@pytest.mark.parametrize("scanned, cut", [("at a pause that turns into a prompt", 0.42),
                                          ("before FCC looked at the prompt", 0.42),
                                          ("after an earlier pause, as it printed on", 0.41)])
def test_a_spool_scanned_before_the_prompts_read_is_found_at_its_resume(printing, scanned, cut):
    """The read at the prompt has the new spool already, and compared with that the resume saw no change:
    the review asked how to split what FCC could split itself."""
    if scanned == "before FCC looked at the prompt":
        printing.state, printing.progress = "ATTENTION", 0.42
    else:
        printing.tick("PAUSED", cut)
        if cut == 0.41:
            printing.tick("PRINTING", 0.41)
    printing.log.clear()
    printing.load(0, 229)
    printing.tick("ATTENTION", 0.42)
    printing.tick("PRINTING", 0.42)
    (ev,) = printing.latch["swap_log"]
    assert (ev["from_sid"], ev["to_sid"], ev["progress"]) == (42, 229, cut) and "unplaced" not in ev
    assert not printing.said("no change was recorded")
    for _ in range(2):          # a control: recorded once, whatever the prompts after it read
        printing.tick("ATTENTION", 0.70)
        printing.tick("PRINTING", 0.70)
    assert printing.latch["swap_log"] == [ev]


@pytest.fixture
def scanned_early(printing):
    """#42 runs out, and #229 is scanned onto its head before FCC looks: the read FCC makes at the
    prompt has #229 already. `read(answer)` makes it, after an answer or with none."""
    printing.state, printing.progress = "ATTENTION", 0.42
    change = printing.load(0, 229)

    def read(answer=None):
        if answer:
            assert printing.answer(change, answer)["ok"]
        printing.tick("ATTENTION", 0.42)
        assert printing.latch["park_heads"]["heads"][0]["sid"] == 229
        return change
    printing.read = read
    return printing


@pytest.mark.parametrize("how", ["put back", "put back after not sure", "undone", "undone after not sure",
                                 "undone after came off", "undone after out of date"])
def test_a_wrong_scan_the_prompts_read_has_is_no_change_once_put_right(scanned_early, monkeypatch, how):
    """Compared with that read, #42 looked like a spool put on in #229's place: the whole print waited on a
    card, to split a toolhead whose spool never changed."""
    rig, answer = scanned_early, how.partition(" after ")[2].replace(" ", "_") or None
    change = rig.read(answer)
    if how.startswith("undone"):
        rig.heads[0] = 42                       # the undo's own write
        assert _take_back(change)
    else:
        assert rig.load(0, 42) is None
    if how == "put back":                       # ... nor at a cancel there: #42 printed all of it
        with monkeypatch.context() as m:
            fired, latch = _edges(m), copy.deepcopy(rig.latch)
            rig.tick("STOPPED", 0.42)
            assert (fired["park_heads"]["heads"][0]["sid"], fired.get("swap_log")) == (42, None)
            print_monitor._PRINT_TRACKER["XL"] = latch
    rig.log.clear()
    rig.tick("PRINTING", 0.42)
    assert (rig.swaps, rig.open, rig.latch["start_spools"]["0"]) == ([], [], 42)
    assert rig.said("no change was recorded")


def test_a_spool_moved_to_another_head_and_back_around_the_prompts_read(printing):
    printing.state, printing.progress = "ATTENTION", 0.42
    printing.heads[1] = None
    printing.load(0, 57)
    printing.tick("ATTENTION", 0.42)
    printing.load(1, 57)
    printing.load(0, 42)
    printing.tick("PRINTING", 0.42)
    assert (printing.swaps, printing.open) == ([], [])


@pytest.mark.parametrize("ejected", [False, True])
@pytest.mark.parametrize("answer", ["came_off", "out_of_date"])
def test_the_right_spool_after_a_wrong_one_the_prompts_read_has(scanned_early, ejected, answer):
    """The resume recorded #229 → #300, and an answer given after it was refused: #42 to #300 is one change."""
    scanned_early.read()
    if ejected:                                 # #42 back, then off again: that head is empty as #300 comes
        scanned_early.load(0, 42)
        scanned_early.heads[0] = None
    change = scanned_early.load(0, 300)
    assert (change["from_sid"], change["to_sid"]) == (42, 300)
    scanned_early.tick("PRINTING", 0.42)
    assert scanned_early.swaps == [(0, 42, 300, 0.42, None)] and scanned_early.open == [(0, 42, 300)]
    assert scanned_early.answer(change, answer)["ok"]
    assert scanned_early.swaps == ([(0, 42, 300, 0.42, answer)] if answer == "came_off" else [])


def test_the_move_that_closes_a_label_read_as_it_prints_is_no_stop_of_that_one(printing):
    """#300 went on by Spoolman's own page, so the next move is no slip put right, a minute after #229's label though it is."""
    printing.load(0, 229)
    printing.ahead += 1
    printing.heads[0] = 300
    printing.load(0, 88)
    printing.tick("PRINTING", 0.42)
    assert printing.swaps == [(0, 42, 229, 0.40, None), (0, 300, 88, 0.40, None)] and not printing.open
    assert [ev["unplaced"] for ev in printing.latch["swap_log"]] == ["printing", "printing"]


def test_a_spool_no_move_of_fccs_put_there_is_taken_from_the_prompts_read(printing):
    """Changed on Spoolman's page while it printed: only that read knows what fed the print then."""
    printing.heads[0] = 300
    printing.tick("ATTENTION", 0.42)
    printing.heads[0] = 229
    printing.tick("PRINTING", 0.42)
    assert printing.swaps == [(0, 300, 229, 0.42, None)]


def test_a_spool_scanned_as_it_printed_is_a_change_at_a_later_prompts_resume(printing):
    """That read has it on, and it had printed by then: FCC's line said no spool changed."""
    printing.load(0, 229)
    printing.tick("PRINTING", 0.41)
    printing.ahead += 60
    printing.tick("ATTENTION", 0.80)
    printing.log.clear()
    printing.tick("PRINTING", 0.80)
    assert printing.swaps == [(0, 42, 229, 0.40, None)] and printing.open == [(0, 42, 229)]
    assert printing.said("with a spool changed (T0: #42 → #229). FCC can't tell where in the print it came off, so its "
                         "review asks when the print ends, if the print used it and nobody answers first."), printing.log


def test_the_resumes_line_names_the_change_it_found_though_another_head_changed_later(printing):
    """That one is told already, and comes after it in the print."""
    printing.load(0, 229)
    printing.tick("PRINTING", 0.41)
    printing.ahead += 60
    printing.tick("ATTENTION", 0.80)
    printing.answer(printing.load(1, 300), "came_off")
    printing.log.clear()
    printing.tick("PRINTING", 0.80)
    assert printing.swaps == [(0, 42, 229, 0.40, None), (1, 57, 300, 0.80, "came_off")]
    assert printing.said("with a spool changed (T0: #42 → #229). FCC can't tell"), printing.log


def test_an_empty_head_loaded_at_the_prompt_before_its_read_keeps_that_spool(rig, monkeypatch):
    """FCC has no spool down for it, so it can't say another one fed it."""
    rig.heads[0] = None
    rig.tick("PRINTING", 0.40)
    fired = _edges(monkeypatch)
    rig.state = "ATTENTION"
    rig.load(0, 229)
    rig.tick("ATTENTION", 0.42)
    rig.tick("STOPPED", 0.42)
    assert fired["park_heads"]["heads"][0]["sid"] == 229


def test_a_head_that_began_empty_is_taken_from_the_prompts_read(rig):
    """FCC's record of it holds no spool, whatever it put there since."""
    rig.heads[0] = None
    rig.tick("PRINTING", 0.10)
    rig.tick("PAUSED", 0.20)
    rig.load(0, 229)
    rig.tick("PRINTING", 0.20)
    rig.tick("ATTENTION", 0.42)
    rig.load(0, 300)
    rig.tick("PRINTING", 0.42)
    assert rig.swaps == [(0, 229, 300, 0.42, None)]


def test_a_change_found_at_a_later_resume_takes_its_own_place_in_the_print(run_out):
    """The resume couldn't read the heads, so the next one found the change, at 61%. It was
    noted at 42%, so it stands there, before the other head's swap, answered or not: the order
    says which spool left, and which came back on."""
    change = run_out.load(0, 229)
    run_out.blip = True
    run_out.tick("PRINTING", 0.43)
    run_out.blip = False
    run_out.tick("PAUSED", 0.60)
    run_out.heads[1] = 88
    run_out.tick("PRINTING", 0.61)
    assert run_out.swaps == [(0, 42, 229, 0.42, None), (1, 57, 88, 0.61, None)]
    run_out.answer(change, "came_off")
    assert run_out.swaps == [(0, 42, 229, 0.42, "came_off"), (1, 57, 88, 0.61, None)]
    assert [e["seq"] for e in run_out.latch["swap_log"]] == [0, 1]


@pytest.mark.parametrize("answer", ["came_off", "out_of_date", "not_sure"])
def test_the_same_answer_twice_is_one_answer(run_out, answer):
    change = run_out.load(0, 229)
    run_out.log.clear()
    first = run_out.answer(change, answer)
    start, swaps = dict(run_out.latch["start_spools"]), run_out.swaps
    again = run_out.answer(change, answer)
    assert first["ok"] and again["ok"] and again["recorded"] == answer
    assert (dict(run_out.latch["start_spools"]), run_out.swaps) == (start, swaps)
    assert len(run_out.log) == 1


def test_a_second_different_answer_is_refused(run_out):
    change = run_out.load(0, 229)
    run_out.answer(change, "came_off")
    out = run_out.answer(change, "out_of_date")
    assert (out["ok"], out["why"]) == (False, "answered")
    assert run_out.latch["start_spools"]["0"] == 42
    assert run_out.swaps == [(0, 42, 229, 0.42, "came_off")]


@pytest.mark.parametrize("later", ["PAUSED", "ATTENTION"])
def test_a_spool_scanned_after_one_pause_is_never_cut_at_the_next(run_out, later):
    """Resumed first, scanned after, not answered; the print stops again with nothing changed.
    That resume finds #229, and the card splits the head where the change was noted."""
    run_out.tick("PRINTING", 0.45)
    run_out.answer(run_out.load(0, 229), "not_sure")
    run_out.tick("PRINTING", 0.60)
    run_out.tick(later, 0.80)
    run_out.log.clear()
    run_out.tick("PRINTING", 0.81)
    assert run_out.swaps in ([(0, 42, 229, 0.42, None)], [])
    if later == "PAUSED":
        assert run_out.swaps and run_out.latch["swap_log"][0]["runout"] is True
        assert "a spool changed (T0: #42 → #229)" in run_out.said("resumed job 1142")[0]


def test_a_change_while_it_printed_that_nobody_explains_has_no_place(printing):
    """No stop was near, so either FCC's record was wrong or a stop was missed: a later resume
    finds the change, and only an answer could say where to split."""
    printing.tick("PRINTING", 0.55)
    change = printing.load(0, 229)
    printing.ahead += 60
    printing.tick("PAUSED", 0.70)
    printing.tick("PRINTING", 0.70)
    assert printing.swaps == [(0, 42, 229, 0.55, None)]
    assert printing.latch["swap_log"][0]["unplaced"] == "printing"
    printing.answer(change, "came_off")
    assert printing.swaps == [(0, 42, 229, 0.55, "came_off")]
    assert "unplaced" not in printing.latch["swap_log"][0]


def test_since_a_change_fcc_missed_a_part_of_answers_for_nothing_before(run_out):
    """FCC never saw #57 go on: taking #300's swap away leaves #229's, which this answer isn't about."""
    cut = {"position": 0, "at": 1.0, "back_at": 2.0}
    run_out.latch["swap_log"] = [dict(cut, seq=0, progress=0.10, from_sid=42, to_sid=229),
                                 dict(cut, seq=1, progress=0.20, from_sid=57, to_sid=300)]
    run_out.heads[0] = 300
    msg = run_out.answer(run_out.load(0, 57), "out_of_date")["msg"]
    assert "An earlier change on XL-1 has no answer, so the print's review asks" in msg
    assert run_out.swaps == [(0, 42, 229, 0.10, None)]


def test_not_sure_can_still_be_answered(run_out):
    change = run_out.load(0, 229)
    run_out.answer(change, "not_sure")
    assert run_out.answer(change, "came_off")["ok"] is True
    assert run_out.swaps == [(0, 42, 229, 0.42, "came_off")]


@pytest.mark.parametrize("how", ["finished", "the next job"])
def test_an_answer_after_the_print_ended_records_nothing(run_out, monkeypatch, how):
    monkeypatch.setattr(print_monitor, "_dispatch_completion_edge", lambda *a, **k: None)
    monkeypatch.setattr(print_monitor, "_dispatch_ambiguous_edge", lambda *a, **k: None)
    change = run_out.load(0, 229)
    run_out.tick("PRINTING", 0.47)
    if how == "finished":
        run_out.tick("FINISHED", 1.0)
    else:
        run_out.job = 1143
        run_out.tick("PRINTING", 0.01)
    before = json.dumps(print_monitor._PRINT_TRACKER["XL"], sort_keys=True)
    out = run_out.answer(change, "came_off")
    assert (out["ok"], out["why"]) == (False, "ended")
    assert "Job 1142 ended before your answer reached FCC" in out["msg"] and "XL-1" in out["msg"]
    assert json.dumps(print_monitor._PRINT_TRACKER["XL"], sort_keys=True) == before


def test_a_new_job_fcc_first_sees_paused_has_none_of_the_last_ones_moves(run_out, monkeypatch):
    monkeypatch.setattr(print_monitor, "_dispatch_ambiguous_edge", lambda *a, **k: None)
    run_out.load(0, 229)
    assert run_out.latch["stop_moves"] == {"0": ["229"]}
    run_out.job = 1143
    run_out.tick("PAUSED", 0.01)
    assert run_out.latch["job_id"] == 1143 and "stop_moves" not in run_out.latch


def test_a_new_job_starts_with_none_of_it(run_out, monkeypatch):
    monkeypatch.setattr(print_monitor, "_dispatch_ambiguous_edge", lambda *a, **k: None)
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.load(1, 88)
    run_out.tick("PRINTING", 0.47)
    run_out.job = 1143
    run_out.tick("PRINTING", 0.01)
    assert not [k for k in print_monitor._CHANGE_KEYS if k in run_out.latch]
    assert run_out.latch["start_spools"] == {"0": 229, "1": 88}


# =========================================================================== #
# A cancel or a finish carries the answers                                    #
# =========================================================================== #

def _edges(monkeypatch):
    fired = {}
    for kind in ("cancel", "completion", "ambiguous"):
        monkeypatch.setattr(print_monitor, f"_dispatch_{kind}_edge",
                            lambda *a, _k=kind, **kw: fired.update(kind=_k, args=a, **kw))
    return fired


def test_a_finish_carries_the_answered_swap(run_out, monkeypatch):
    fired = _edges(monkeypatch)
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.tick("PRINTING", 0.80)
    run_out.tick("FINISHED", 1.0)
    assert fired["kind"] == "completion"
    assert [(e["from_sid"], e["to_sid"], e["asked"]) for e in fired["swap_log"]] == [(42, 229, "came_off")]


def test_a_cancel_at_the_prompt_after_two_changes_is_the_first_spools(run_out, monkeypatch):
    """#229 with no answer, then #300, then a cancel at the same prompt: the print ran on #42
    alone, as the read made when the printer stopped says."""
    fired = _edges(monkeypatch)
    run_out.load(0, 229)
    run_out.load(0, 300)
    run_out.tick("STOPPED")
    assert not fired.get("swap_log")
    assert next(h for h in fired["park_heads"]["heads"] if h["position"] == 0)["sid"] == 42


def test_a_cancel_at_a_later_prompt_names_what_fcc_kept(run_out, monkeypatch):
    """#229 went on at 42% with no answer and printed to 80%; #300 went on there, and the print is
    cancelled at that prompt: the record goes on to #229, which the read made there names too."""
    fired = _edges(monkeypatch)
    run_out.load(0, 229)
    run_out.tick("PRINTING", 0.60)
    run_out.tick("ATTENTION", 0.80)
    run_out.load(0, 300)
    run_out.tick("STOPPED")
    assert [(e["from_sid"], e["to_sid"], e.get("asked")) for e in fired["swap_log"]] == [(42, 229, None)]
    assert next(h for h in fired["park_heads"]["heads"] if h["position"] == 0)["sid"] == 229


@pytest.mark.parametrize("answer,on_the_head", [("came_off", 229), ("out_of_date", 229), ("not_sure", 42)])
def test_a_cancel_at_the_prompt_names_the_spool_the_answer_named(run_out, monkeypatch, answer, on_the_head):
    """No printing since the park: the end takes the read made there, with what FCC was
    told since. Not sure: the read stands, and the print never ran on the new spool."""
    fired = _edges(monkeypatch)
    run_out.answer(run_out.load(0, 229), answer)
    run_out.tick("STOPPED")
    assert fired["kind"] == "cancel"
    head = next(h for h in fired["park_heads"]["heads"] if h["position"] == 0)
    assert (head["sid"], head["sids"]) == (on_the_head, [on_the_head])
    assert head["used"] == {str(on_the_head): run_out.used[on_the_head]}
    assert next(h for h in fired["park_heads"]["heads"] if h["position"] == 1)["sid"] == 57


# =========================================================================== #
# Races                                                                       #
# =========================================================================== #

def test_an_answer_while_the_resume_reads_the_heads(run_out):
    """The PRINTING tick took the park's read off the latch and reads the heads; the answer
    lands meanwhile. One swap, never two."""
    change = run_out.load(0, 229)
    run_out.during_read = lambda: run_out.answer(change, "came_off")
    run_out.tick("PRINTING", 0.43)
    assert run_out.swaps == [(0, 42, 229, 0.42, "came_off")]
    assert run_out.latch["swap_log"][0]["back_at"]


def test_a_move_answered_while_the_resume_reads_the_heads(run_out):
    """The read began before the move, so it still names #42: that is no swap back."""
    def move_and_answer():
        run_out.answer(run_out.load(0, 229), "came_off")
    run_out.during_read = move_and_answer
    run_out.tick("PRINTING", 0.43)
    assert run_out.swaps == [(0, 42, 229, 0.42, "came_off")]


def test_a_move_noted_while_the_resume_reads_the_heads_waits_for_its_answer(run_out):
    """The read shows the very spool the question is about: that is its swap, at this pause (left
    out, the next pause's resume recorded it there), and it still waits for its answer."""
    changes = []
    run_out.read_first = False              # the read sees the new spool
    run_out.during_read = lambda: changes.append(run_out.load(0, 229))
    run_out.tick("PRINTING", 0.43)
    assert run_out.swaps == [(0, 42, 229, 0.42, None)] and run_out.open == [(0, 42, 229)]
    run_out.answer(changes[0], "came_off")
    assert run_out.swaps == [(0, 42, 229, 0.42, "came_off")]


def test_an_answer_while_the_park_read_is_on_its_way(printing, monkeypatch):
    """The first tick at the prompt reads the heads; a quick scan and answer land before
    the read is kept. The read names #42; the end still names what FCC was told."""
    fired = _edges(monkeypatch)
    printing.state = "ATTENTION"

    def scan():
        printing.answer(printing.load(0, 229), "came_off")
    printing.during_read = scan
    printing.tick("ATTENTION", 0.42)
    printing.tick("STOPPED")
    assert next(h for h in fired["park_heads"]["heads"] if h["position"] == 0)["sid"] == 229


def test_a_later_park_is_read_afresh(run_out, monkeypatch):
    """An answer at one park says nothing about the next one's read."""
    fired = _edges(monkeypatch)
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.tick("PRINTING", 0.60)
    run_out.heads[0] = 300                  # changed where FCC wasn't told
    run_out.tick("ATTENTION", 0.62)
    run_out.tick("STOPPED")
    assert next(h for h in fired["park_heads"]["heads"] if h["position"] == 0)["sid"] == 300


def test_an_answer_is_never_written_over_by_the_ticks_older_copy(run_out, monkeypatch):
    """The tick copies the latch, then writes the copy: an answer saved between the two was
    lost to a restart in the next seconds."""
    change = run_out.load(0, 229)
    monkeypatch.setattr(print_monitor.locations_db, "get_active_printer_map",
                        lambda: {"XL-1": {"printer_name": "XL", "position": 0}})
    monkeypatch.setattr(print_monitor.config_loader, "get_api_urls", lambda: ("http://sm", FB))
    monkeypatch.setattr(print_monitor, "_process_pending_cancel_fetches", lambda *a, **k: None)
    real, held, go = print_tracker_store.save, threading.Event(), threading.Event()
    answered = threading.Thread(target=lambda: run_out.answer(change, "came_off"))

    def slow(tracker):
        if not held.is_set():
            held.set()
            answered.start()
            go.wait(0.5)                    # the answer has its chance to be saved first
        real(tracker)
    monkeypatch.setattr(print_tracker_store, "save", slow)
    print_monitor._cancel_monitor_tick()
    go.set()
    answered.join(5)
    assert [e["asked"] for e in print_tracker_store.load()["XL"]["swap_log"]] == ["came_off"]


def test_nothing_is_saved_over_a_latch_file_a_restart_still_reads(run_out, monkeypatch):
    """Recovery brings the printers back one by one; a save half way would drop the rest."""
    change = run_out.load(0, 229)
    kept = dict(print_tracker_store.load(), MK4={"state": "PRINTING", "job_id": 7, "filename": "x.gcode"})
    print_tracker_store.save(kept)
    seen = []

    def recover(name, entry, fb_url):
        if name == "XL":
            run_out.answer(change, "came_off")
            seen.append(set(print_tracker_store.load()))
        return True
    monkeypatch.setattr(print_monitor, "_recover_one_print_latch", recover)
    monkeypatch.setattr(print_monitor.config_loader, "get_api_urls", lambda: ("http://sm", FB))
    print_monitor._recover_print_tracker_on_start()
    assert seen == [{"XL", "MK4"}]
    print_monitor._save_latch()
    assert print_tracker_store.load()["XL"]["swap_log"]


def test_an_open_change_and_an_answer_survive_a_restart(run_out):
    run_out.answer(run_out.load(0, 229), "came_off")
    other = run_out.load(1, 88)
    saved = json.loads(json.dumps(print_tracker_store.load()["XL"]))
    print_monitor._PRINT_TRACKER.clear()
    run_out.state = "PAUSED"
    assert print_monitor._recover_one_print_latch("XL", saved, FB) is True
    assert run_out.swaps == [(0, 42, 229, 0.42, "came_off")] and run_out.open == [(1, 57, 88)]
    assert run_out.answer(other, "out_of_date")["ok"] is True
    assert run_out.latch["start_spools"]["1"] == 88


# =========================================================================== #
# A printer FCC lost sight of                                                 #
# =========================================================================== #

def _lose(rig, looks=3):
    state, rig.state = rig.state, None
    for _ in range(looks):
        rig.tick()
    return state


def test_a_change_while_fcc_cannot_see_the_printer_has_no_place(run_out):
    _lose(run_out)
    change = run_out.load(0, 229)
    assert change["lost"]["progress"] == 0.42 and change["lost"]["seen_at"]
    # The page says when FCC last saw it.
    assert re.fullmatch(r"\d\d:\d\d", change["lost"]["seen"]) and change["lost"]["back"] is None
    out = run_out.answer(change, "came_off")
    assert out["short"] == "XL-1: #42 came off during job 1142, and #229 is on it now."
    assert run_out.latch["swap_log"][0]["unplaced"] == "unseen"
    assert "can't tell where" in out["msg"]


def test_a_change_after_a_stretch_fcc_did_not_see_has_no_place(printing):
    _lose(printing)
    printing.tick("PRINTING", 0.70)
    change = printing.load(0, 229)
    assert change["lost"]["progress"] == 0.40 and change["where"] == "printing"
    assert all(re.fullmatch(r"\d\d:\d\d", change["lost"][k]) for k in ("seen", "back"))
    printing.answer(change, "came_off")
    assert printing.latch["swap_log"][0]["unplaced"] == "unseen"


def test_a_pause_fcc_saw_after_that_stretch_is_a_place_again(printing):
    _lose(printing)
    printing.tick("PRINTING", 0.70)
    printing.tick("PAUSED", 0.71)
    change = printing.load(0, 229)
    assert not change["lost"] and change["progress"] == 0.71
    printing.tick("PRINTING", 0.75)
    assert not printing.load(1, 88)["lost"]


def test_a_printer_that_doesnt_answer_the_scan_may_have_stopped_since(run_out):
    """It printed on from 42%, and stopped again a moment before the scan: its looks and the
    move's own probe get no answer. The spool was cut at the pause it had left long ago."""
    run_out.tick("PRINTING", 0.43)
    run_out.tick("PRINTING", 0.87)
    run_out.state = None
    change = run_out.load(0, 229)
    assert change["lost"]["progress"] == 0.87 and change["where"] == "printing"
    run_out.answer(change, "came_off")
    assert run_out.latch["swap_log"][0]["unplaced"] == "unseen"


def test_one_missed_look_is_no_lost_contact(run_out):
    _lose(run_out, looks=2)
    change = run_out.load(0, 229)
    assert not change["lost"] and (change["progress"], change["where"]) == (0.42, "pause")


@pytest.mark.parametrize("now_at,where,lost", [(0.43, "last_pause", False), (0.80, "printing", True)])
def test_a_restart_over_a_stop_places_only_a_print_that_just_went_on(run_out, now_at, where, lost):
    """FCC was down for ten minutes while the print waited at 42%. Printing on from there, it
    went on from that stop; at 80% it may have stopped again since, and FCC never saw it."""
    saved = json.loads(json.dumps(print_monitor._PRINT_TRACKER["XL"]))
    saved["seen_at"] -= 600
    saved["paused_at"] -= 600
    print_monitor._PRINT_TRACKER.clear()
    run_out.state, run_out.progress = "PRINTING", now_at
    print_monitor._recover_one_print_latch("XL", saved, FB)
    run_out.tick("PRINTING", now_at)
    change = run_out.load(0, 229)
    assert (change["where"], bool(change["lost"])) == (where, lost)
    if not lost:
        assert change["progress"] == 0.42


def test_a_print_begun_out_of_sight_is_not_the_one_fcc_lost(printing, monkeypatch):
    """FCC lost sight of job 1142 and saw 1143 next: what it missed was the last print's."""
    monkeypatch.setattr(print_monitor, "_dispatch_ambiguous_edge", lambda *a, **k: None)
    _lose(printing)
    printing.job = 1143
    printing.tick("PRINTING", 0.01)
    printing.tick("PRINTING", 0.10)
    change = printing.load(0, 229)
    assert (change["job_id"], change["progress"], change["lost"]) == (1143, 0.10, None)


def test_a_printer_that_answers_the_move_again_is_back_in_sight(printing):
    """The monitor's looks failed, and the move's own probe got through: FCC can see it now."""
    state = _lose(printing)
    printing.state = state
    lost = printing.load(0, 229)["lost"]
    assert re.fullmatch(r"\d\d:\d\d", lost["back"]) and lost["progress"] == 0.40


@pytest.mark.parametrize("down_for,where,lost", [(30, "last_pause", False), (600, "printing", True)])
def test_a_long_restart_hides_a_pause(run_out, down_for, where, lost):
    """FCC was down while the print ran on: a pause it never saw may lie there. An update's
    restart is too short to hide one."""
    run_out.tick("PRINTING", 0.47)
    saved = json.loads(json.dumps(print_monitor._PRINT_TRACKER["XL"]))
    saved["seen_at"] -= down_for
    print_monitor._PRINT_TRACKER.clear()
    print_monitor._recover_one_print_latch("XL", saved, FB)
    run_out.tick("PRINTING", 0.80)
    change = run_out.load(0, 229)
    assert (change["where"], bool(change["lost"])) == (where, lost)


# =========================================================================== #
# Undo                                                                        #
# =========================================================================== #

def _take_back(change):
    return print_monitor.take_back_head_change("XL", change["job_id"], change["key"])


def test_undo_forgets_an_open_change(run_out):
    change = run_out.load(0, 229)
    assert _take_back(change) == "dropped"
    assert run_out.open == [] and run_out.answer(change, "came_off")["why"] == "stale"


@pytest.mark.parametrize("answer", ["came_off", "out_of_date"])
def test_undo_at_the_pause_puts_the_record_back(run_out, answer):
    change = run_out.load(0, 229)
    run_out.answer(change, answer)
    run_out.heads[0] = 42                   # the undo's own write
    assert _take_back(change) == "taken_back"
    assert run_out.latch["start_spools"] == {"0": 42, "1": 57} and run_out.swaps == []
    run_out.tick("PRINTING", 0.43)
    assert run_out.swaps == []
    assert not print_tracker_store.load()["XL"].get("swap_log")


@pytest.mark.parametrize("answer", ["came_off", "out_of_date"])
def test_undo_never_deletes_a_swap_the_resume_recorded(run_out, answer):
    change = run_out.load(0, 229)
    run_out.tick("PRINTING", 0.47)
    run_out.answer(change, answer)
    run_out.heads[0] = 42
    assert _take_back(change) == "taken_back"
    assert run_out.latch["start_spools"]["0"] == 42
    assert run_out.swaps == [(0, 42, 229, 0.42, None)]      # and the review asks, as before


def test_undo_twice_goes_back_one_answer_at_a_time(run_out):
    first = run_out.load(0, 229)
    run_out.answer(first, "came_off")
    second = run_out.load(0, 300)
    run_out.answer(second, "came_off")
    assert [s[1:3] for s in run_out.swaps] == [(42, 229), (229, 300)]
    assert _take_back(second) == "taken_back"
    assert [s[1:3] for s in run_out.swaps] == [(42, 229)]
    assert _take_back(first) == "taken_back"
    assert run_out.swaps == []


def test_undo_after_fccs_own_look_at_the_stop(printing):
    """Both answered before FCC looked: the figure that look puts on their swaps is no change by anybody."""
    printing.state, printing.progress = "ATTENTION", 0.42
    first = printing.load(0, 229)
    printing.answer(first, "came_off")
    second = printing.load(0, 300)
    printing.answer(second, "came_off")
    printing.tick("ATTENTION", 0.42)
    printing.heads[0] = 229
    assert _take_back(second) == "taken_back" and printing.swaps == [(0, 42, 229, 0.42, "came_off")]
    printing.heads[0] = 42
    assert _take_back(first) == "taken_back" and printing.swaps == []


@pytest.mark.parametrize("answer", [None, "not_sure", "came_off", "out_of_date"])
@pytest.mark.parametrize("went_on", ["no", "before the second", "after it"])
def test_undo_back_to_the_change_a_second_one_stood_for(run_out, went_on, answer):
    """#229, then #300 over it, one change. Undo takes #300 off again: the first change waits as it
    did, its question can be answered, and the second Undo leaves nothing at the prompt."""
    first = run_out.load(0, 229)
    if went_on == "before the second":
        run_out.tick("PRINTING", 0.43)
    second = run_out.load(0, 300)
    if went_on == "after it":
        run_out.tick("PRINTING", 0.43)
    if answer:
        assert run_out.answer(second, answer)["ok"] is True
    run_out.heads[0] = 229
    assert _take_back(second) == ("taken_back" if answer in ("came_off", "out_of_date") else "dropped")
    recorded = [] if went_on == "no" else [(0, 42, 229, 0.42, None)]
    assert (run_out.open, run_out.swaps) == ([(0, 42, 229)], recorded)
    (again,) = run_out.latch["pending_changes"]
    assert run_out.latch["start_spools"]["0"] == 42
    assert (again["key"], set(again["spools"]), again["to_used"]) == (first["key"], {"42", "229"}, 325.0)
    back = json.loads(json.dumps(run_out.latch, default=str))      # as the latch file holds it
    assert run_out.answer(first, "came_off")["ok"] is True
    assert run_out.swaps == [(0, 42, 229, 0.42, "came_off")]
    print_monitor._PRINT_TRACKER["XL"] = back
    run_out.heads[0] = 42
    assert _take_back(first) == "dropped" and run_out.open == [] and run_out.swaps == recorded


def test_undo_of_a_change_a_later_stop_kept_leaves_it_to_the_review(run_out):
    """The print went on with #229 after a change nobody answered, and #300 went on at the next
    stop. Undoing both puts #42 back, and what #229 printed still has no answer."""
    first = run_out.load(0, 229)
    run_out.tick("PRINTING", 0.60)
    run_out.tick("PAUSED", 0.80)
    second = run_out.load(0, 300)
    run_out.heads[0] = 229
    assert _take_back(second) == "dropped"
    run_out.heads[0] = 42
    assert _take_back(first) == "dropped"
    assert run_out.open == [] and run_out.swaps == [(0, 42, 229, 0.42, None)]


def test_undo_of_two_changes_made_while_fcc_cannot_see_the_printer(run_out):
    """FCC can't tell whether the print stood still between the two scans, so it keeps the first
    with no answer. Both moves undone, #42 never came off and nothing of either is left."""
    _lose(run_out)
    first, second = run_out.load(0, 229), run_out.load(0, 300)
    assert (second["from_sid"], run_out.swaps) == (229, [(0, 42, 229, 0.42, None)])
    run_out.heads[0] = 229
    assert _take_back(second) == "dropped"
    run_out.heads[0] = 42
    assert _take_back(first) == "dropped"
    assert run_out.swaps == [] and run_out.open == []


def test_undo_of_an_answer_the_print_has_gone_past_asks_at_the_review(run_out):
    """The head changed again since, so the record can't simply go back: the swap stays and
    loses its mark, and the print's review asks."""
    first = run_out.load(0, 229)
    run_out.answer(first, "came_off")
    run_out.answer(run_out.load(0, 300), "came_off")
    assert _take_back(first) == "review"
    assert [s[1:3] + (s[4],) for s in run_out.swaps] == [(42, 229, None), (229, 300, "came_off")]


def test_undo_while_the_resume_reads_the_heads(run_out):
    """The read began before the undo and still names #229: that is no swap."""
    change = run_out.load(0, 229)
    run_out.answer(change, "came_off")

    def undo():
        run_out.heads[0] = 42
        _take_back(change)
    run_out.during_read = undo
    run_out.tick("PRINTING", 0.43)
    assert run_out.swaps == []


def test_undo_after_the_print_ended_touches_nothing(run_out, monkeypatch):
    _edges(monkeypatch)
    change = run_out.load(0, 229)
    run_out.answer(change, "came_off")
    run_out.tick("PRINTING", 0.9)
    run_out.tick("FINISHED", 1.0)
    assert _take_back(change) is None and run_out.latch == {"state": "FINISHED"}


def test_what_undo_would_forget(run_out):
    change = run_out.load(0, 229)
    told = lambda: print_monitor.head_change_answer("XL", 1142, change["key"])      # noqa: E731
    assert told() is None                   # nothing was said yet
    run_out.answer(change, "not_sure")
    assert told() is None
    run_out.answer(change, "came_off")
    assert told() == {"answer": "came_off", "toolhead": "XL-1", "job_id": 1142, "whole": True}
    assert print_monitor.head_change_answer("XL", 1143, change["key"]) is None
    run_out.answer(run_out.load(0, 300), "came_off")
    assert told()["whole"] is False         # the head's record has moved on: not all of it goes back


# =========================================================================== #
# A spool of a print still running isn't charged yet                          #
# =========================================================================== #

def test_a_spool_of_a_running_print_is_not_charged_yet(run_out, monkeypatch):
    asked = print_monitor.running_print_for
    want = {"job_id": "1142", "printer_name": "XL", "sure": False}
    assert asked(42) == want and asked("42") == want and asked(229) is None     # the empty one is often weighed first
    run_out.heads[0] = None                 # ... which takes it off its head
    assert asked(42) == want
    change = run_out.load(0, 229)
    assert asked(42) == want and asked(229) == want
    run_out.answer(change, "not_sure")
    assert asked(42) == want
    run_out.answer(change, "came_off")
    assert asked(42) == want and asked(300) is None
    _edges(monkeypatch)
    run_out.tick("PRINTING", 0.9)
    run_out.tick("FINISHED", 1.0)
    assert asked(42) is None                # the queue's to say now


def test_a_spool_that_never_fed_the_print_is_no_such_spool(run_out):
    run_out.answer(run_out.load(0, 229), "out_of_date")
    assert print_monitor.running_print_for(42) is None


# =========================================================================== #
# The words                                                                   #
# =========================================================================== #

def test_the_words_after_each_answer(run_out):
    change = run_out.load(0, 229)
    not_sure = run_out.answer(change, "not_sure")
    assert not_sure["msg"] == ("XL-1 changed during job 1142 (#42 → #229). Not answered, so its review asks "
                               "when the print ends, if the print used XL-1.")
    came_off = run_out.answer(change, "came_off")
    assert came_off["msg"] == ("XL-1: #42 came off at ~42% of job 1142, and #229 prints from there. "
                               "FCC splits XL-1's grams there when the print ends.")
    assert set(came_off["spools"]) == {"42", "229"}
    other = run_out.answer(run_out.load(1, 88), "out_of_date")
    assert other["msg"] == ("XL-2: #88 was on it all along in job 1142 (FCC had #57). "
                            "FCC charges #88 for XL-2.")
    # ... and the toast's, which say what was answered and stop there.
    assert [a["short"] for a in (not_sure, came_off, other)] == [
        "XL-1: left for the review of job 1142.",
        "XL-1: #42 came off at ~42% of job 1142, and #229 prints from there.",
        "XL-2: #88 was on it all along in job 1142 (FCC had #57)."]


def test_the_words_for_a_record_wrong_since_the_last_change(run_out):
    run_out.answer(run_out.load(0, 229), "came_off")
    msg = run_out.answer(run_out.load(0, 300), "out_of_date")["msg"]
    assert msg == ("XL-1: #300 has been on it since ~42% of job 1142 (FCC had #229). "
                   "FCC charges #300 for that part.")


def test_each_answer_is_one_log_line_with_both_spools_named(run_out):
    change = run_out.load(0, 229)
    run_out.log.clear()
    run_out.answer(change, "came_off")
    assert len(run_out.log) == 1
    category, line = run_out.log[0]
    assert category == "INFO" and line.count("fcc-log-swatch") == 2
    assert _words(line) == (
        "🔁 XL-1: #42 Acme PETG (White) came off at ~42% of job 1142, and #229 Acme PETG (White) prints "
        "from there. FCC splits XL-1's grams there when the print ends.")


@pytest.mark.parametrize("when", ["before the next one is loaded", "after"])
def test_weighing_the_spool_that_ran_out_says_its_print_isnt_charged_yet(run_out, monkeypatch, tmp_path, when):
    """The usual run-out: #42 goes on the scale while the print it fed still runs, so the
    weighing is lighter than FCC expected and it isn't drift."""
    import cancel_fetch_store
    import cancel_review_store
    import routes_inventory
    monkeypatch.setattr(cancel_review_store, "_STORE_PATH", str(tmp_path / "pending.json"))
    monkeypatch.setattr(cancel_fetch_store, "_STORE_PATH", str(tmp_path / "fetches.json"))
    monkeypatch.setattr(routes_inventory.stock_report, "check_after_weight_change", lambda *a, **k: None)
    pre = dict(_record(42, used=962.2, left=37.8), initial_weight=1000)
    post = dict(_record(42, used=992.3, left=7.7), initial_weight=1000)
    weigh = {"source": "quick_weigh", "mode": "net", "reading": 7.7, "tare": None, "tare_skipped": False}

    if when == "after":
        run_out.load(0, 229)
    run_out.log.clear()
    routes_inventory._log_manual_weight_change(42, pre, post, weigh=weigh)
    assert run_out.log[0][1] == (
        "⚖️ Weighed — Spool #42: 7.7 g left (empty spool taken off by hand). FCC expected 37.8 g: 30.1 g lighter. "
        "Job 1142 on XL, which may have used this spool, isn't charged yet. (used 962.2g ➔ 992.3g)")


# =========================================================================== #
# The route the page answers through                                          #
# =========================================================================== #

@pytest.fixture
def post(rig):
    app_module.app.config["TESTING"] = True
    client = app_module.app.test_client()

    def _post(change, answer, **over):
        body = {k: change[k] for k in ("printer", "job_id", "key", "toolhead")}
        return client.post("/api/print_change", json=dict(body, answer=answer, **over))
    return _post


@pytest.mark.parametrize("answer", ["came_off", "out_of_date", "not_sure"])
def test_the_route_records_each_answer_and_names_both_spools(run_out, post, answer):
    change = run_out.load(0, 229)
    out = post(change, answer)
    data = out.get_json()
    assert out.status_code == 200 and data["success"] is True and data["recorded"] == answer
    assert data["short"].startswith("XL-1: ") and post(change, answer).get_json() == data      # sent again: the same
    assert "#42" in data["msg"] and {s["name"] for s in data["spools"].values()} == {"Acme PETG (White)"}
    assert len(run_out.said("XL-1")) == 1


@pytest.mark.parametrize("why,words", [
    ("ended", "Job 1142 ended before your answer reached FCC, so its review asks about XL-1 if the print used it."),
    ("starting", "FCC is still starting and hasn't read job 1142 back yet, so its review asks about XL-1 if the "
                 "print used it."),
    ("answered", "XL-1's change was answered already, on another screen perhaps: that answer stands."),
    ("stale", "FCC no longer waits for this answer: XL-1 changed again, or its move was undone.")])
def test_the_route_says_why_an_answer_was_not_recorded(run_out, post, monkeypatch, why, words):
    change = run_out.load(0, 229)
    if why == "ended":
        print_monitor._PRINT_TRACKER["XL"] = {"state": "FINISHED"}
    elif why == "starting":
        monkeypatch.setattr(print_monitor, "_LATCH_RECOVERING", True)
        print_monitor._PRINT_TRACKER.pop("XL")
    elif why == "answered":
        run_out.answer(change, "out_of_date")
    else:
        run_out.load(0, 300)
    run_out.log.clear()
    out = post(change, "came_off")
    assert out.status_code == 409
    assert out.get_json() == {"success": False, "why": why, "msg": words}
    assert run_out.log == [("WARNING", f"⚠️ {words}")]


@pytest.mark.parametrize("over", [{"answer": "maybe"}, {"answer": None}, {"key": ""}, {"job_id": None}, {"printer": ""}])
def test_the_route_refuses_an_answer_that_names_no_change(run_out, post, over):
    change = run_out.load(0, 229)
    before = json.dumps(run_out.latch, default=str)
    run_out.log.clear()
    out = post(change, **dict({"answer": "came_off"}, **over))
    assert out.status_code == 400 and "nothing was recorded" in out.get_json()["msg"]
    assert json.dumps(run_out.latch, default=str) == before and run_out.log == []


@pytest.mark.parametrize("body", ["not json", "[]", "null"])
def test_the_route_refuses_a_body_it_cant_read(post, body):
    out = app_module.app.test_client().post("/api/print_change", data=body, content_type="application/json")
    assert out.status_code == 400


def test_a_page_cant_put_markup_in_the_log_through_the_route(run_out, post):
    change = run_out.load(0, 229)
    print_monitor._PRINT_TRACKER["XL"] = {"state": "FINISHED"}
    run_out.log.clear()
    post(change, "came_off", toolhead="<img src=x>")
    ((_category, line),) = run_out.log
    assert "<img" not in line and "&lt;img" in line


def _words(line):
    return re.sub(r"<[^>]+>", "", line)


def test_the_resume_names_the_spools_it_finds_changed(run_out, monkeypatch):
    """From the one spool list it reads anyway; #42, zeroed and archived at the prompt, isn't
    in that list and is read on its own."""
    lists = []
    monkeypatch.setattr(spoolman_api, "read_spool_list",
                        lambda archived=False: lists.append(archived) or ([_record(229), _record(57)], None))

    def heads(*a, **k):
        with spoolman_api.one_spool_list_read() as spools:
            spools.spools()
        return {0: 229, 1: 57}
    monkeypatch.setattr(print_deduct, "_snapshot_active_spools", heads)
    run_out.tick("PRINTING", 0.43)
    (line,) = run_out.said("resumed job 1142")
    assert _words(line) == ("🔁 XL: resumed job 1142 at ~43.0%, after a run-out, with a spool changed (T0: #42 Acme "
                            "PETG (White) → #229 Acme PETG (White)): FCC splits its grams at the change, and its review "
                            "asks when the print ends, if the print used it.")
    assert line.count("fcc-log-swatch") == 2 and lists == [False] and run_out.spool_reads == [42]


def test_the_resume_says_that_an_answer_still_settles_an_open_question(run_out):
    """It said only that the review asks, and then the change was answered and the print charged with no review."""
    run_out.load(0, 229)
    run_out.tick("PRINTING", 0.43)
    (line,) = run_out.said("resumed job 1142")
    assert line.endswith("FCC splits its grams at the change, and its review asks when the print ends, if the print used it "
                         "and nobody answers first."), line


def test_the_resume_says_what_it_was_told_already(run_out):
    run_out.answer(run_out.load(0, 229), "came_off")
    run_out.tick("PRINTING", 0.43)
    assert run_out.said("resumed job 1142") == [
        "🔁 XL: resumed job 1142 at ~43.0%, after a run-out, with the change FCC was told about (T0: #42 → #229)."]


def test_a_name_from_spoolman_is_escaped_in_the_line(run_out, monkeypatch):
    record = _record(229, name="Silk <b>Gold</b> & Co")
    change = print_monitor.note_head_change("XL", "XL-1", 0, record, [_record(42)])
    run_out.log.clear()
    run_out.answer(change, "came_off")
    line = run_out.log[0][1]
    assert "<b>" not in line.lower() and "&lt;B&gt;Gold" in line and "&amp; Co" in line


def test_with_downloads_off_no_split_or_charge_is_promised(run_out):
    first = run_out.load(0, 229)
    run_out.downloads = False
    change = run_out.load(1, 88)
    assert (first["review"], change["review"]) == ("all", None)     # no review will ask: the question says so
    assert run_out.answer(change, "not_sure")["short"] == "XL-2: not answered."
    msg = run_out.answer(change, "came_off")["msg"]
    assert "splits" not in msg and "#57 came off at ~42% of job 1142" in msg
    msg = run_out.answer(first, "out_of_date")["msg"]
    assert "FCC charges" not in msg and "#229 was on it all along" in msg


def test_with_finished_prints_left_alone_only_a_cancelled_one_is_promised(run_out, monkeypatch):
    """A new install starts with "Take finished prints off their spools" off: FCC charges no finished
    print and opens no review for one, and every answer promised both."""
    monkeypatch.setattr(print_monitor, "_fcc_owns_completion_deduct", lambda: False)
    change = run_out.load(0, 229)
    assert change["review"] == "cancelled"
    not_sure = run_out.answer(change, "not_sure")
    assert not_sure["short"] == "XL-1: left for the review of job 1142, if it is cancelled."
    assert not_sure["msg"] == ("XL-1 changed during job 1142 (#42 → #229). Not answered, so its review asks if the "
                               "print is cancelled and used XL-1.")
    assert run_out.answer(change, "came_off")["msg"] == (
        "XL-1: #42 came off at ~42% of job 1142, and #229 prints from there. "
        "FCC splits XL-1's grams there if the print is cancelled.")
    assert run_out.answer(run_out.load(1, 88), "out_of_date")["msg"] == (
        "XL-2: #88 was on it all along in job 1142 (FCC had #57). FCC charges #88 for XL-2 if the print is cancelled.")
    run_out.load(0, 300)                                    # nobody answers this one, and the print goes on
    run_out.tick("PRINTING", 0.42)
    run_out.tick("PAUSED", 0.60)
    run_out.log.clear()
    again = run_out.answer(run_out.load(0, 42), "came_off")
    (line,) = run_out.said("has no answer, so its review")
    assert _words(line).endswith("has no answer, so its review asks if the print is cancelled and used it.")
    assert again["msg"].endswith(" An earlier change on XL-1 has no answer, so the print's review, if it is cancelled, "
                                 "asks how to split its grams.")
    assert print_monitor._answer_refused("ended", 1142, "XL-1")["msg"] == (
        "Job 1142 ended before your answer reached FCC, so its review asks about XL-1 if the print was cancelled and "
        "used it.")


def test_a_note_never_raises_into_the_move(run_out, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(print_deduct, "_start_mapping", broken)
    assert run_out.load(0, 229) is None
