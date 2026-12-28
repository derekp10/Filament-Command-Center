"""Hotfix 2026-11-11, scope B: the split at a recorded swap, and a head's spools as
a set on the 🛑 Review card.

Derek's rule (D1): a change of spool DURING a print always asks; it is never
guessed or auto-applied. Scope A held such a head for one pick. Scope B:

  - a cancel (or an ambiguous end) whose head ran out, or was swapped at a pause,
    and that FCC recorded (the swap log), is split at the swap: each spool is
    pre-filled with its own segment's grams, the run-out spool taking the
    printer's path remnant as a completion's does. The grams at each swap come
    from the cancel's OWN download and walk (`_compute_cancel_usage`'s
    `swap_points` / `cums_out`), as a completion's do now: `_compute_swap_split`
    downloads nothing, so a completion downloads its file once (D5; it used to
    download it twice, ~40 minutes on the INDX);
  - the split is refused, and the head held, when the walk's figures go backwards
    or past the cancel, or when the spool the print-end read names isn't the one
    the last swap loaded;
  - a head FCC can't split, and a head whose spool changed with no swap recorded
    (FCC saw one spool at the start and another at the end), is a SET: every spool
    it had, each with its own grams box and nothing pre-filled, and a note saying
    what FCC saw. The confirm takes one pick per spool for that head (picks are
    keyed per (position, spool)), and the grams of a set nobody places count as
    the job's shortfall, as unpicked grams always have.

Over the real edge, review and confirm code on the wire harness of
test_print_end_heads_hotfix.py; only the download (or, where the walk is not
the point, the compute) is stubbed.

HEAD proof: run on the branch before scope B (6a9b3ef = main 626a10e + scopes A
and C), every test here fails; the failure lines are in each test's comment.
"""
from __future__ import annotations

import os
import re
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import cancel_fetch_store  # noqa: E402
import cancel_review_store  # noqa: E402
import print_deduct  # noqa: E402
import print_deduct_ledger  # noqa: E402
import print_monitor  # noqa: E402
import print_tracker_store  # noqa: E402
import prusalink_api  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402
from test_print_end_heads_hotfix import (  # noqa: E402
    FILE, INDX, JOB, USAGE, Indx, _job, _offered, _rec, _rows, _spool, _tick)

PATH_G = 2.0          # the INDX's sensor-to-nozzle remnant, charged to a run-out spool


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(cancel_review_store, "_STORE_PATH", str(tmp_path / "pending.json"))
    monkeypatch.setattr(cancel_fetch_store, "_STORE_PATH", str(tmp_path / "fetches.json"))
    monkeypatch.setattr(print_deduct_ledger, "_LEDGER_PATH", str(tmp_path / "ledger.json"))
    monkeypatch.setattr(print_tracker_store, "_STORE_PATH", str(tmp_path / "latch.json"))
    monkeypatch.setattr(spoolman_api, "LAST_SPOOLMAN_ERROR", None)
    monkeypatch.setattr(print_monitor, "_CANCEL_DEDUCT_RUN_ASYNC", False)
    monkeypatch.setattr(print_monitor, "_FETCH_CLAIMS", set(), raising=False)
    monkeypatch.setattr(print_deduct.stock_report, "check_after_deduct", lambda *a, **k: None)
    monkeypatch.setattr(print_deduct.config_loader, "load_config", lambda: {})
    with print_monitor._PRINT_TRACKER_LOCK:
        print_monitor._PRINT_TRACKER.clear()
    yield
    with print_monitor._PRINT_TRACKER_LOCK:
        print_monitor._PRINT_TRACKER.clear()


@pytest.fixture
def logs(monkeypatch):
    calls = []
    monkeypatch.setattr(state, "add_log_entry", lambda msg, *a, **k: calls.append(msg))
    return calls


@pytest.fixture
def path_g(monkeypatch):
    monkeypatch.setattr(print_deduct.config_loader, "load_config",
                        lambda: {"path_filament_g": {INDX: PATH_G}})


def _measured(usage, cums, seen=None, during=None):
    """A stand-in for the download and walk that also measures the swap points it
    is asked for, as the real one does in the same pass: `cums` is
    {swap point: {tool: grams}}."""
    def _run(*a, **k):
        if seen is not None:
            seen.append(dict(k))
        if during:
            during()
        out = k.get("cums_out")
        if out is not None:
            out.update({p: dict(c) for p, c in cums.items() if p in (k.get("swap_points") or [])})
        return dict(usage), None
    return patch.object(print_deduct, "_compute_cancel_usage", side_effect=_run)


def _run_out_at_19(p):
    """Job 1141 as it could have gone: #42 ran out on RCOI-5 at 19%, Derek loaded
    #229 at the pause, and FCC recorded the swap when the print resumed."""
    _tick("PRINTING", _job(0.10))
    _tick("ATTENTION", _job(0.19))
    p.load_229()
    _tick("PRINTING", _job(0.19))
    _tick("PRINTING", _job(0.42))


def _gcode(cycles=60):
    """A made-up INDX file: three of its eight tools take turns all through it, a
    millimetre each per turn, so each has used about the same share of its own
    filament at any point; the footer gives each `cycles` millimetres."""
    turn = "T4\nG1 E1\nT6\nG1 E1\nT7\nG1 E1\n"
    return ("M83\n" + turn * cycles
            + "; filament used [mm] = 0, 0, 0, 0, %d, 0, %d, %d\n" % (cycles, cycles, cycles)
            + "; filament used [g] = 0, 0, 0, 0, 84.28, 0, 75.32, 21.9\n")


def _set(rec, pos=4):
    return [(e["sid"], e["when"]) for e in (rec.get("unresolved_sets") or {}).get(str(pos), [])]


def _confirm(body):
    return app_module.app.test_client().post(
        "/api/cancel_deduct/confirm", json=dict({"printer_name": INDX, "job_id": str(JOB)}, **body)).get_json()


# --------------------------------------------------------------------------- #
# The cancel's split at a recorded swap                                        #
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("end_state", ["STOPPED", "IDLE"])
def test_job_1141_with_a_run_out_recorded_at_19_percent_is_split_at_the_swap(logs, path_g, end_state):
    # On 6a9b3ef: AssertionError: At index 0 diff: (243, 'RCOI-7', 75.32) != (42, 'RCOI-5', 32.0)
    # (RCOI-5 was held for one pick; nothing was split).
    seen = []
    with Indx() as p, _measured(USAGE, {0.19: {4: 30.0, 6: 25.0, 7: 7.0}}, seen):
        _run_out_at_19(p)
        _tick(end_state)
    rec = _rec()
    assert rec is not None, logs
    assert _rows(rec) == [(42, "RCOI-5", 32.0), (229, "RCOI-5", 54.28),
                          (243, "RCOI-7", 75.32), (231, "RCOI-8", 21.9)]
    # The swap's point was measured in the cancel's own walk, not in a second download.
    assert seen[-1].get("swap_points") == [0.19], seen
    by = {r["sid"]: r for r in rec["spools"]}
    # #42 printed up to the swap (30 g) and lost the path remnant to the run-out;
    # #229 printed from the swap to the cancel.
    assert by[42]["segments"] == [{"from": None, "to": 0.19, "runout": True, "grams": by[42]["grams"]}]
    assert by[229]["segments"] == [{"from": 0.19, "to": 0.42, "runout": False, "grams": by[229]["grams"]}]
    assert by[42]["runout"] is True and by[229]["runout"] is False
    assert by[42]["auto_split"] is True and by[229]["auto_split"] is True
    assert not rec.get("unresolved_usage") and not rec.get("unresolved_sets"), rec
    assert rec["total_grams"] == pytest.approx(183.5)
    assert rec["ambiguous"] is (end_state == "IDLE")
    assert p.sm.patches == []


def test_the_swap_points_are_measured_in_the_cancels_own_download_and_walk():
    # On 6a9b3ef: TypeError: _compute_cancel_usage() got an unexpected keyword argument 'swap_points'
    text = _gcode()
    pm = {f"RCOI-{i + 1}": {"printer_name": INDX, "position": i} for i in range(8)}
    cums = {}
    with patch.object(prusalink_api, "_download_file_bytes", return_value=text.encode()) as dl, \
            patch.object(prusalink_api, "_walk_extrusion", wraps=prusalink_api._walk_extrusion) as walk, \
            patch.object(print_deduct.locations_db, "get_active_printer_map", return_value=pm):
        usage, terminal = print_deduct._compute_cancel_usage(
            INDX, FILE, JOB, 0.42, "1.2.3.4", "k", swap_points=[0.19], cums_out=cums)
    assert terminal is None
    assert dl.call_count == 1 and walk.call_count == 1
    expected = prusalink_api.measure_filament_usage(text, [0.42, 0.19])["partials"]
    assert usage == expected[0]
    assert cums == {0.19: expected[1]}
    assert 0 < cums[0.19][4] < usage[4]


def test_a_stand_in_download_that_measures_no_swap_points_leaves_them_unmeasured():
    """A download that hands back no figure per swap point (an older stand-in, or a
    file FCC can't walk) measures nothing for them: the review then holds the head."""
    # On 6a9b3ef: TypeError: _compute_cancel_usage() got an unexpected keyword argument 'swap_points'
    text = _gcode()
    cums = {}
    with patch.object(prusalink_api, "fetch_cancel_gcode",
                      side_effect=lambda ip, key, fn, f, **k: {"gcode": text, "fraction": f}), \
            patch.object(print_deduct.locations_db, "get_active_printer_map", return_value={}):
        usage, terminal = print_deduct._compute_cancel_usage(
            INDX, FILE, JOB, 0.42, "1.2.3.4", "k", swap_points=[0.19], cums_out=cums)
    assert terminal is None and usage and cums == {}


def test_a_completion_split_downloads_the_print_once(logs):
    """D5: the completion's split at the swap comes from the download its footer was
    read from. It used to download the file a second time for the split (another
    20 minutes on the INDX)."""
    # On 6a9b3ef: AssertionError: assert 2 == 1 (the split downloaded the file again)
    text = _gcode()
    with Indx() as p, patch.object(prusalink_api, "_download_file_bytes", return_value=text.encode()) as dl:
        _run_out_at_19(p)
        _tick("PRINTING", _job(0.9))
        _tick("FINISHED")
    assert dl.call_count == 1
    rec = _rec()
    assert rec["kind"] == "spool_changed" and rec["auto_split"] is True, rec
    cum = prusalink_api.measure_filament_usage(text, [0.19])["partials"][0][4]
    by = {r["sid"]: r for r in rec["spools"]}
    assert by[42]["grams"] == pytest.approx(round(cum, 2))
    assert by[229]["grams"] == pytest.approx(round(84.28 - cum, 2))
    assert by[229]["segments"] == [{"from": 0.19, "to": None, "runout": False, "grams": by[229]["grams"]}]
    assert by[243]["grams"] == pytest.approx(75.32) and by[231]["grams"] == pytest.approx(21.9)
    assert p.sm.patches == []


def test_the_split_itself_downloads_nothing_and_refuses_figures_it_cant_trust():
    # On 6a9b3ef: TypeError: _compute_swap_split() got an unexpected keyword argument 'end'
    # (its signature was (ip, key, filename, ...): it downloaded the file again).
    def _no_download(*a, **k):
        raise AssertionError("the split asked PrusaLink for the file")
    one = {"seq": 0, "position": 4, "progress": 0.19, "from_sid": 42, "to_sid": 229, "runout": True}
    two = {"seq": 1, "position": 4, "progress": 0.30, "from_sid": 229, "to_sid": 300, "runout": False}
    with patch.object(prusalink_api, "_download_file_bytes", side_effect=_no_download), \
            patch.object(prusalink_api, "fetch_cancel_gcode", side_effect=_no_download):
        split = print_deduct._compute_swap_split({4: 84.28}, [one, two], {"4": 42},
                                                 {0.19: {4: 30.0}, 0.3: {4: 50.0}}, end=0.42)
        assert [(r["sid"], r["grams"], r["from"], r["to"]) for r in split[4]] == [
            (42, 30.0, None, 0.19), (229, 20.0, 0.19, 0.3), (300, 34.28, 0.3, 0.42)]
        # A figure that goes backwards, or past what the print used, is no split.
        assert print_deduct._compute_swap_split({4: 84.28}, [one, two], {"4": 42},
                                                {0.19: {4: 30.0}, 0.3: {4: 20.0}}, end=0.42) is None
        assert print_deduct._compute_swap_split({4: 84.28}, [one], {"4": 42},
                                                {0.19: {4: 90.0}}, end=0.42) is None
        # A swap the walk didn't measure is no split either.
        assert print_deduct._compute_swap_split({4: 84.28}, [one], {"4": 42}, {}, end=0.42) is None


def test_a_cancel_split_is_refused_when_the_print_end_read_isnt_the_last_swaps_spool(logs, path_g):
    """#300 turned up on RCOI-5 after the recorded swap, with no swap recorded: FCC
    can't vouch for the split, so the head is a set of every spool it had."""
    # On 6a9b3ef: AssertionError: assert [] == [(42, 'start'), (229, 'during'), (300, 'end')]
    with Indx() as p, _measured(USAGE, {0.19: {4: 30.0}}):
        _run_out_at_19(p)
        p.at["RCOI-5"] = [300]
        p.sm.spools[300] = _spool(10.0, "RCOI-5")
        _tick("STOPPED")
    rec = _rec()
    assert _set(rec) == [(42, "start"), (229, "during"), (300, "end")]
    assert rec["unresolved_usage"] == {"4": 84.28}
    assert all(r["sid"] not in (42, 229, 300) for r in rec["spools"])
    assert rec["unresolved_notes"]["4"] == (
        "RCOI-5's spool was swapped during the print (#42 to #229 at ~19%), but #300 was on it "
        "when the print ended: split the 84.28 g among them, or put it all on one.")


def test_a_cancel_split_whose_figures_overshoot_the_cancel_is_held_as_a_set(logs):
    # On 6a9b3ef: AssertionError: assert [] == [(42, 'start'), (229, 'during')]
    with Indx() as p, _measured(USAGE, {0.19: {4: 90.0}}):
        _run_out_at_19(p)
        _tick("STOPPED")
    rec = _rec()
    assert _set(rec) == [(42, "start"), (229, "during")]
    assert rec["unresolved_notes"]["4"] == (
        "RCOI-5's spool was swapped during the print (#42 to #229 at ~19%), but FCC couldn't "
        "split its grams at the swap: split the 84.28 g between them, or put it all on one.")


def test_a_queued_cancel_is_split_from_its_retrys_own_download(logs):
    """Locked behind the cancel screen, the print is retried later; the retry's one
    download measures the swap, and the swap log rides the queued record."""
    # On 6a9b3ef: AssertionError: At index 0 diff: (243, 'RCOI-7', 75.32) != (42, 'RCOI-5', 30.0)
    with Indx() as p:
        with patch.object(print_deduct, "_compute_cancel_usage",
                          return_value=(None, {"status": "error", "reason": "download_failed"})):
            _run_out_at_19(p)
            _tick("STOPPED")
        assert cancel_fetch_store.get_pending(INDX, str(JOB))["swap_log"], "the swap rides the record"
        with _measured(USAGE, {0.19: {4: 30.0}}):
            print_monitor._process_pending_cancel_fetches({INDX: {"state": "IDLE"}}, "http://fb")
    rec = _rec()
    assert _rows(rec)[:2] == [(42, "RCOI-5", 30.0), (229, "RCOI-5", 54.28)]
    assert not rec.get("unresolved_usage")


def test_split_rows_never_name_a_spool_spoolman_no_longer_has():
    # On 6a9b3ef: AssertionError: assert [{'auto_split': True, ... 'sid': 42 ...}] is None
    # (Spoolman's 404 body was read as the spool).
    with patch.object(spoolman_api, "get_spool", return_value={"message": "Item not found"}):
        assert print_deduct._split_to_review_rows(
            {4: [{"sid": 42, "grams": 30.0, "segment": 0, "runout": True, "from": None, "to": 0.19}]}) is None


# --------------------------------------------------------------------------- #
# A change FCC saw no time for: the set                                        #
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("end_state", ["STOPPED", "IDLE"])
def test_a_change_with_no_swap_recorded_is_a_set_with_nothing_pre_filled(logs, end_state):
    # On 6a9b3ef: AssertionError: assert [] == [(42, 'start'), (229, 'end')]
    with Indx() as p, _measured(USAGE, {}):
        _tick("PRINTING", _job(0.42))
        p.load_229()                            # before FCC saw the end, no pause
        _tick(end_state)
    rec = _rec()
    assert _set(rec) == [(42, "start"), (229, "end")]
    assert _rows(rec) == [(243, "RCOI-7", 75.32), (231, "RCOI-8", 21.9)]
    assert rec["unresolved_usage"] == {"4": 84.28}
    assert rec["unresolved_notes"]["4"] == (
        "FCC saw #42 when the print started and #229 when the print ended, but not when it "
        "changed: split the 84.28 g between them, or put it all on one.")
    # Each spool of the set as Spoolman has it, for the card.
    first = rec["unresolved_sets"]["4"][0]
    assert first["display"] == "#42 Test PLA" and first["remaining"] == pytest.approx(300.0)
    assert (42, "start") in _offered(rec, 4)
    assert p.sm.patches == []


def test_a_completion_whose_head_changed_with_no_swap_is_a_set_on_its_card(logs):
    # On 6a9b3ef: AssertionError: assert [] == [(42, 'start'), (229, 'end')]
    with Indx() as p, _measured({4: 50.0, 6: 20.0}, {}):
        _tick("PRINTING", _job(0.5))
        p.load_229()
        _tick("FINISHED")
    rec = _rec()
    assert rec["kind"] == "spool_changed"
    assert _set(rec) == [(42, "start"), (229, "end")]
    assert rec["unresolved_notes"]["4"].startswith("FCC saw #42 when the print started and #229 when "
                                                   "the print ended, but not when it changed: split the 50 g")


# --------------------------------------------------------------------------- #
# The confirm: one pick per spool of a set                                     #
# --------------------------------------------------------------------------- #

def test_a_set_takes_a_pick_per_spool_and_what_nobody_places_is_the_jobs_shortfall(logs):
    # On 6a9b3ef: AssertionError: assert 'error' == 'confirmed' ("tool 4 was picked twice")
    with Indx() as p, _measured(USAGE, {}):
        _tick("PRINTING", _job(0.42))
        p.load_229()
        _tick("STOPPED")
        body = _confirm({"charges": [
            {"row": 243, "sid": 243, "grams": 75.32}, {"row": 231, "sid": 231, "grams": 21.9},
            {"position": 4, "sid": 42, "grams": 30.0}, {"position": 4, "sid": 229, "grams": 50.0}],
            "set_ack": {"4": 80.0}})       # the set's question was seen (Group 64.2 (2))
        assert body["status"] == "confirmed", body
        assert p.sm.used(42) == pytest.approx(730.0) and p.sm.used(229) == pytest.approx(60.0)
        assert p.sm.used(243) == pytest.approx(775.32) and p.sm.used(231) == pytest.approx(721.9)
    # 84.28 g were RCOI-5's; 80 g were placed.
    assert body["shortfall_g"] == pytest.approx(4.28), body
    assert print_deduct_ledger.was_deducted(INDX, JOB)


def test_one_spool_picked_twice_for_one_head_is_refused(logs):
    # On 6a9b3ef: AssertionError: assert 'spool #42 was picked twice for tool 4' in 'tool 4 was picked twice'
    with Indx() as p, _measured(USAGE, {}):
        _tick("PRINTING", _job(0.42))
        p.load_229()
        _tick("STOPPED")
        body = _confirm({"charges": [{"position": 4, "sid": 42, "grams": 30.0},
                                     {"position": 4, "sid": 42, "grams": 5.0}]})
        assert p.sm.patches == []
    assert body["status"] == "error" and "spool #42 was picked twice for tool 4" in body["msg"], body
    assert _rec() is not None


def test_a_no_spool_card_s_set_takes_a_pick_per_spool(logs):
    """A completion whose only used head changed with no swap recorded: a no_spool
    card whose line is a set; one pick per spool charges both."""
    # On 6a9b3ef: AssertionError: assert [] == [(42, 'start'), (229, 'end')]
    with Indx() as p, _measured({4: 50.0}, {}):
        _tick("PRINTING", _job(0.5))
        p.load_229()
        _tick("FINISHED")
        rec = _rec()
        assert rec["kind"] == "no_spool"
        assert _set(rec) == [(42, "start"), (229, "end")]
        body = _confirm({"charges": [{"position": 4, "sid": 42, "grams": 20.0},
                                     {"position": 4, "sid": 229, "grams": 30.0}]})
        assert body["status"] == "confirmed", body
        assert p.sm.used(42) == pytest.approx(720.0) and p.sm.used(229) == pytest.approx(40.0)
    assert body["shortfall_g"] == pytest.approx(0.0)


# --------------------------------------------------------------------------- #
# Group 64 full review (SP1): a swap that took off a spool FCC didn't see go on #
# --------------------------------------------------------------------------- #
# A swap recorded against the park read (64.3 (4)) takes off the spool that read
# named. When that spool was moved onto the head while it printed (no pause, so no
# swap recorded then), the swap's `from_sid` isn't the spool FCC saw before it, and
# the split gave the start spool the run-out spool's stretch (and its "ran out"),
# and the spool that ran out no row. Now the head is a set of every spool it had.
# Each test here is red on 89faa0b unless it says otherwise.

CUMS_42 = {0.42: {4: 30.0, 6: 26.8, 7: 7.8}}


def _moved_on_then_ran_out(p, end="STOPPED"):
    """#42 on RCOI-5 at the start; #300 moved onto it at 35% while it printed; #300
    runs out at 42% (the park read names it); #229 loaded at the prompt."""
    p.sm.spools[300] = _spool(5.0, "SHELF-1")
    _tick("PRINTING", _job(0.30))
    p.at["RCOI-5"] = [300]
    p.sm.spools[300]["location"] = "RCOI-5"
    p.sm.spools[42]["location"] = "CR-CT-2-R1"
    _tick("PRINTING", _job(0.35))
    _tick("ATTENTION", _job(0.42))
    p.at["RCOI-5"] = [229]
    p.sm.spools[229]["location"] = "RCOI-5"
    p.sm.spools[300]["location"] = "SHELF-1"
    _tick("PRINTING", _job(0.42))
    log = [(e["position"], e["from_sid"], e["to_sid"]) for e in print_monitor._PRINT_TRACKER[INDX]["swap_log"]]
    _tick("PRINTING", _job(0.60))
    _tick(end)
    return log


SP1_NOTE = ("RCOI-5's spool was swapped during the print (#300 to #229 at ~42%), but #42 was on it when "
            "the print started, and FCC didn't see when #300 took over: split the 84.28 g among them, or "
            "put it all on one.")


def test_a_swap_from_a_spool_fcc_didnt_see_go_on_is_a_set_on_a_cancels_card(logs, path_g):
    # On 89faa0b: #42 a row of 32.0 g marked "ran out", #229 54.28 g, #300 nothing.
    with Indx() as p, _measured(USAGE, CUMS_42):
        log = _moved_on_then_ran_out(p)
    assert log == [(4, 300, 229)], log
    rec = _rec()
    assert all(r["position"] != 4 for r in rec["spools"]), _rows(rec)
    assert _set(rec) == [(42, "start"), (300, "during"), (229, "during")]
    assert rec["unresolved_usage"]["4"] == pytest.approx(84.28)
    assert rec["unresolved_notes"]["4"] == SP1_NOTE


def test_a_swap_from_a_spool_fcc_didnt_see_go_on_is_a_set_on_a_completions_card(logs, path_g):
    # On 89faa0b: the completion auto-split, #42 32.0 g and #229 54.28 g.
    with Indx() as p, _measured({4: 84.28, 6: 75.32, 7: 21.9}, CUMS_42):
        log = _moved_on_then_ran_out(p, end="FINISHED")
    assert log == [(4, 300, 229)], log
    rec = _rec()
    assert rec["kind"] == "spool_changed" and rec["auto_split"] is False, rec.get("kind")
    assert all(r["position"] != 4 for r in rec["spools"]), _rows(rec)
    assert _set(rec) == [(42, "start"), (300, "during"), (229, "during")]
    assert rec["unresolved_notes"]["4"] == SP1_NOTE


def test_a_second_park_after_a_move_while_printing_is_a_set_naming_where_the_chain_broke(logs, path_g):
    """#42 runs out at 20% (#229 loaded: a clean swap); #300 is moved onto RCOI-5 at
    40% while it prints and runs out at 60% (#500 loaded). On 89faa0b #229 got 20-60%
    and #300 nothing."""
    with Indx() as p, _measured(USAGE, {0.2: {4: 20.0, 6: 15.0, 7: 4.0}, 0.6: {4: 60.0, 6: 45.0, 7: 13.0}}):
        p.sm.spools[300] = _spool(5.0, "SHELF-1")
        _tick("PRINTING", _job(0.10))
        _tick("ATTENTION", _job(0.20))
        p.at["RCOI-5"] = [229]
        p.sm.spools[229]["location"] = "RCOI-5"
        p.sm.spools[42]["location"] = "SHELF-1"
        _tick("PRINTING", _job(0.20))
        _tick("PRINTING", _job(0.40))
        p.at["RCOI-5"] = [300]
        p.sm.spools[300]["location"] = "RCOI-5"
        p.sm.spools[229]["location"] = "SHELF-1"
        _tick("PRINTING", _job(0.45))
        _tick("ATTENTION", _job(0.60))
        p.at["RCOI-5"] = [500]
        p.sm.spools[500] = _spool(1.0, "RCOI-5")
        p.sm.spools[300]["location"] = "SHELF-1"
        _tick("PRINTING", _job(0.60))
        _tick("PRINTING", _job(0.70))
        _tick("STOPPED")
    rec = _rec()
    assert all(r["position"] != 4 for r in rec["spools"]), _rows(rec)
    assert _set(rec) == [(42, "start"), (229, "during"), (300, "during"), (500, "during")]
    assert rec["unresolved_notes"]["4"] == (
        "RCOI-5's spool was swapped during the print (#42 to #229 at ~20%, then #300 to #500 at ~60%), "
        "but #229 went on at ~20%, and FCC didn't see when #300 took over: split the 84.28 g among them, "
        "or put it all on one.")


def test_an_unmeasured_swap_from_a_spool_fcc_didnt_see_go_on_offers_it_in_the_set(logs):
    # On 89faa0b: the set was #42 and #229, and the note named #300 alone.
    from test_print_end_heads_hotfix import _compute
    with Indx() as p, _compute(USAGE):
        _moved_on_then_ran_out(p)
    rec = _rec()
    assert _set(rec) == [(42, "start"), (300, "during"), (229, "during")]
    assert rec["unresolved_notes"]["4"] == SP1_NOTE


def test_a_completion_with_no_print_end_read_gets_the_full_footer_row_to_split_by_hand(logs, path_g):
    """No usable print-end read: the head isn't auto-split onto #42; it gets the older
    manual review's row (the whole head's grams on the spool there now), to split by
    hand. On 89faa0b: auto_split, #42 32.0 g and #229 54.28 g."""
    swap = [{"seq": 0, "position": 4, "progress": 0.42, "from_sid": 300, "to_sid": 229, "runout": True}]
    with Indx() as p:
        p.load_229()
        print_deduct._route_completion_to_review(
            INDX, FILE, JOB, dict(USAGE), "http://fb", {4}, swap_log=swap,
            start_spools={"4": 42}, swap_cums=dict(CUMS_42))
    rec = _rec()
    assert rec["auto_split"] is False, rec
    assert [(r["sid"], r["grams"]) for r in rec["spools"] if r["position"] == 4] == [(229, 84.28)]


def test_a_swap_chain_that_follows_on_still_splits():
    """The check itself (new; errors on 89faa0b, which has no such check): a chain where
    each swap takes off the spool before it is no break, one that doesn't is."""
    log = [{"seq": 0, "position": 4, "from_sid": 42, "to_sid": 229},
           {"seq": 1, "position": 4, "from_sid": 229, "to_sid": 300}]
    assert print_deduct._chain_break(42, log) is None
    assert print_deduct._chain_break(None, log) is None
    assert print_deduct._chain_break(7, log) == (0, 7)
    log[1]["from_sid"] = 500
    assert print_deduct._chain_break(42, log) == (1, 229)
    assert print_deduct._split_start_check(42, log) == "start_differs"



def test_a_spool_weighed_while_off_its_head_then_put_back_is_filled_in_only_after(logs):
    """Group 64 full review (FX5), red on c1ee3e0 (#42 filled in with both its stretches,
    64.28 g, no mark: 40 g of them charged on top of the scale). #42 runs RCOI-5 to 50%;
    at a pause it comes off and is weighed on the Quick-Weigh (the scale counts its
    40 g); #229 runs to 70%; at a second pause #42 goes back on, and the print is
    cancelled at 90%. Only #42's stretch after it went back on is filled in, and its
    row says why."""
    import time as _t
    import weigh_stamps
    with Indx() as p, _measured(USAGE, {0.5: {4: 40.0, 6: 30.0, 7: 9.0}, 0.7: {4: 60.0, 6: 45.0, 7: 13.0}}):
        _tick("PRINTING", _job(0.10))
        _tick("ATTENTION", _job(0.50))
        p.load_229()
        p.sm.spools[42]["used_weight"] = 740.0            # weighed off the head: the scale counts its 40 g
        _tick("PRINTING", _job(0.50))
        _tick("ATTENTION", _job(0.70))
        p.at["RCOI-5"] = [42]
        p.sm.spools[42]["location"] = "RCOI-5"
        p.sm.spools[229]["location"] = "SHELF-1"
        _tick("PRINTING", _job(0.70))
        log = print_monitor._PRINT_TRACKER[INDX]["swap_log"]
        assert [(e["from_sid"], e["to_sid"]) for e in log] == [(42, 229), (229, 42)], log
        assert all(e.get("back_at") is not None for e in log), log      # CS1: each keeps its resume
        now = _t.time()
        log[0]["at"], log[1]["at"] = now - 200, now - 100   # when the printer stopped for each
        log[1]["back_at"] = now - 60                         # and when it resumed with #42 back on
        weigh_stamps.note(42, "the Quick-Weigh", at=now - 150)
        _tick("PRINTING", _job(0.90))
        _tick("STOPPED")
    rec = _rec()
    row = next(r for r in rec["spools"] if r["sid"] == 42)
    assert [(s["from"], s["to"], s["grams"]) for s in row["segments"]] == [(None, 0.5, 40.0), (0.7, 0.9, 24.28)], row
    assert row["grams"] == pytest.approx(64.28) and row["prefill"] == pytest.approx(24.28), row
    words = row["weighed"]["words"]
    assert words.startswith("#42 left RCOI-5 at a swap"), words
    assert "before it went back on" in words and "already counted its 40.00 g before that swap" in words, words
    assert "only the 24.28 g it printed after going back on is filled in" in words, words
    assert row["weighed"]["known_order"] is True and row["weighed"]["back"] is True, row["weighed"]
    assert "weighed" not in next(r for r in rec["spools"] if r["sid"] == 229)


@pytest.mark.parametrize("weighed_at", [-250, -50], ids=["before_it_left", "after_it_went_back"])
def test_a_spool_weighed_outside_its_time_off_the_head_is_no_weighing_while_off(logs, weighed_at):
    """FX5's other side (passes on c1ee3e0 by design): a weighing before the swap that
    took #42 off is no reading of what it printed before that swap, and one after it
    went back on (its used weight unchanged at the print's end) isn't one made while
    it was off: the row is filled in whole, as a spool weighed at no such moment is.
    Since Group 72 the second says so, and leaves out what it printed before it came off: the
    scale counted those grams, and a part of the others."""
    import time as _t
    import weigh_stamps
    with Indx() as p, _measured(USAGE, {0.5: {4: 40.0, 6: 30.0, 7: 9.0}, 0.7: {4: 60.0, 6: 45.0, 7: 13.0}}):
        _tick("PRINTING", _job(0.10))
        _tick("ATTENTION", _job(0.50))
        p.load_229()
        _tick("PRINTING", _job(0.50))
        _tick("ATTENTION", _job(0.70))
        p.at["RCOI-5"] = [42]
        p.sm.spools[42]["location"] = "RCOI-5"
        p.sm.spools[229]["location"] = "SHELF-1"
        _tick("PRINTING", _job(0.70))
        log = print_monitor._PRINT_TRACKER[INDX]["swap_log"]
        now = _t.time()
        log[0]["at"], log[1]["at"] = now - 200, now - 100
        log[1]["back_at"] = now - 60                         # the resume: #42 back on, printing
        weigh_stamps.note(42, "the Quick-Weigh", at=now + weighed_at)
        _tick("PRINTING", _job(0.90))
        _tick("STOPPED")
    row = next(r for r in _rec()["spools"] if r["sid"] == 42)
    assert row["grams"] == pytest.approx(64.28)
    mark = row.get("weighed")
    if weighed_at == -250:
        assert mark is None and row.get("prefill", row["grams"]) == row["grams"], row
    else:
        assert mark["during"] and not mark["known_order"] and row["prefill"] == pytest.approx(24.28), row
        assert re.fullmatch(r"#42 was weighed on the Quick-Weigh at \d\d:\d\d, after it went back on RCOI-5: the "
                            r"scale counted the 40\.00 g it had printed by \d\d:\d\d, and FCC can't tell how much of "
                            r"the other 24\.28 g, which are filled in", mark["words"]), row


def _moved_off_and_back(p, weigh_when):
    """#42 runs RCOI-5 to 50% and comes off at a park; #229 runs to 70%; at a second
    park #42 goes back on. Real ticks and the clock's own moments (nothing set by
    hand). `weigh_when`: where #42 is weighed on the Quick-Weigh (the scale counts its
    40 g): at the first park's prompt, between the parks, or at the second park's
    prompt, right before it is loaded again."""
    import time as _t
    import weigh_stamps

    def weigh():
        p.sm.spools[42]["used_weight"] = 740.0
        weigh_stamps.note(42, "the Quick-Weigh")
        _t.sleep(0.02)
    _tick("PRINTING", _job(0.10))
    _tick("ATTENTION", _job(0.50))
    _t.sleep(0.02)
    p.load_229()
    if weigh_when == "first_park":
        weigh()
    _t.sleep(0.02)
    _tick("PRINTING", _job(0.50))
    _t.sleep(0.02)
    if weigh_when == "between":
        weigh()
    _tick("ATTENTION", _job(0.70))
    _t.sleep(0.02)
    if weigh_when == "second_park":
        weigh()
    p.at["RCOI-5"] = [42]
    p.sm.spools[42]["location"] = "RCOI-5"
    p.sm.spools[229]["location"] = "SHELF-1"
    _t.sleep(0.02)
    _tick("PRINTING", _job(0.70))
    _tick("PRINTING", _job(0.90))
    _tick("STOPPED")


@pytest.mark.parametrize("weigh_when", ["first_park", "between", "second_park"])
def test_a_spool_weighed_at_any_moment_it_was_off_is_filled_in_only_after_it_went_back(logs, weigh_when):
    """Group 64 fix review 2 (CS1), red on d0d51d7 for "second_park" (#42 filled in with
    64.28 g and no mark, applied to 804.28 g): a swap's `at` is when the printer paused
    for it, so a weighing at that pause's prompt, before #42 went back on, fell after the
    span FX5 checked. The span ends when the print resumed (`back_at`). Applied as filled
    in, #42 ends at 740 + 24.28 g."""
    with Indx() as p, _measured(USAGE, {0.5: {4: 40.0, 6: 30.0, 7: 9.0}, 0.7: {4: 60.0, 6: 45.0, 7: 13.0}}):
        _moved_off_and_back(p, weigh_when)
        rec = _rec()
        row = next(r for r in rec["spools"] if r["sid"] == 42)
        assert row.get("weighed") and row["weighed"].get("back") is True, row
        assert row["prefill"] == pytest.approx(24.28), row
        updates = {str(r["sid"]): (r["prefill"] if r.get("prefill") is not None else r["grams"]) for r in rec["spools"]}
        body = _confirm({"updates": updates, "rev": 0})
        assert body["status"] == "confirmed" and not body.get("held"), body
        assert p.sm.spools[42]["used_weight"] == pytest.approx(764.28)
