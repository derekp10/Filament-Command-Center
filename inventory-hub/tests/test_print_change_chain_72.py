"""Group 72, the whole way: a run-out's slot scan, the answer, the end of the print and its
charge, through FCC's own routes, move engine, monitor, weigh stamps, charge and undo, over
Spoolman's HTTP stand-in. The parts have files of their own (test_print_change_engine_72.py,
_latch_72, _deduct_72); what only the whole way says is that each hands the next what it needs.

Job 1142 on the INDX runs #42 out on RCOI-5 at 42%, fed by LR-MDB-1's slot 1; #229 is in the
scan buffer.
"""
from __future__ import annotations

import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import locations_db  # noqa: E402
import print_monitor  # noqa: E402
import state  # noqa: E402

from move_engine_harness import LocationsStore  # noqa: E402
from test_print_change_deduct_72 import (  # noqa: E402,F401
    HEADS, INDX, SNOW, WHITE, _isolated, p)

ROWS = [
    {"LocationID": "LR", "Type": "Room", "Max Spools": "0"},
    {"LocationID": "RCOI", "Type": "Printer", "Max Spools": "0", "parent_id": "LR", "printer_name": INDX,
     "toolheads": [{"location_id": loc, "position": pos} for loc, pos in HEADS]},
    *[{"LocationID": loc, "Type": "Tool Head", "Max Spools": "1", "parent_id": "RCOI"} for loc, _pos in HEADS],
    {"LocationID": "LR-MDB-1", "Type": "Dryer Box", "Max Spools": "4", "parent_id": "LR",
     "extra": {"slot_targets": {"1": "RCOI-5"}}},
    {"LocationID": "CR-CT-2-R1", "Type": "Cart Row", "Max Spools": "0", "parent_id": "LR"},
]


class Desk:
    """What a person does at the page, by the routes it calls."""

    def __init__(self, p):
        self.p, self.web = p, app_module.app.test_client()

    def post(self, path, **body):
        r = self.web.post(path, json=body)
        assert r.status_code == 200, (path, r.status_code, r.get_json())
        return r.get_json()

    def scan(self, sid, **more):
        """#`sid` in the buffer, and the box's slot 1 label scanned."""
        state.GLOBAL_BUFFER = [{"id": sid}]
        return self.post("/api/identify_scan", text="LOC:LR-MDB-1:SLOT:1", source="barcode", **more)

    def answer(self, scanned, answer):
        (change,) = scanned["smart_move"]["print_changes"]
        return self.post("/api/print_change", printer=change["printer"], job_id=change["job_id"], key=change["key"],
                         answer=answer)

    def finish(self, clock="15:00"):
        self.p.at(clock).tick("PRINTING", 0.99)
        self.p.tick("FINISHED", 1.0)
        return self.p


@pytest.fixture
def desk(p, monkeypatch):
    store = LocationsStore(ROWS)
    monkeypatch.setattr(locations_db, "load_locations_list", store.load)
    monkeypatch.setattr(locations_db, "save_locations_list", store.save)
    monkeypatch.setattr(state, "GLOBAL_BUFFER", [])
    monkeypatch.setattr(state, "UNDO_STACK", [])
    p.spool(42)["extra"] = {"physical_source": '"LR-MDB-1"', "physical_source_slot": '"1"'}
    p.at("13:00").tick("PRINTING", 0.10)
    p.at("13:06").tick("ATTENTION", 0.42)
    p.at("13:08")
    return Desk(p)


def at(p):
    """Where the run-out's two spools are."""
    return p.spool(42)["location"], p.spool(229)["location"]


def test_a_run_out_answered_at_the_scan_is_charged_with_no_card(desk):
    p = desk.p
    scanned = desk.scan(229)
    assert scanned["action"] == "assignment_done" and scanned["auto_deployed_to"] == "RCOI-5"
    assert [i["id"] for i in scanned["to_buffer"]] == [42] and at(p) == ("", "RCOI-5")
    said = desk.answer(scanned, "came_off")
    assert said["recorded"] == "came_off" and said["short"].startswith("RCOI-5: #42 came off at ~42% of job 1142")
    p.at("13:09").tick("PRINTING", 0.42)
    desk.finish()
    assert (p.used(42), p.used(229)) == (992.28, 64.2)
    assert p.card is None and p.rest is None and p.ledger["grams"] == 181.5
    assert p.charged()[:2] == [f"30.1g from {WHITE} (Complete; up to ~42%, where you said it came off)",
                               f"54.2g from {SNOW} (Complete; from ~42% to the end)"]


def test_the_old_spool_zeroed_at_the_weigh_screen_is_left_alone(desk):
    """How a run-out ends: scanned, answered, and the empty spool weighed out (which archives it)."""
    p = desk.p
    desk.answer(desk.scan(229), "came_off")
    p.at("13:09").tick("PRINTING", 0.42)
    p.at("13:12")
    saved = desk.post("/api/spool/update", id=42, updates={"used_weight": 1000.0},
                      weigh={"source": "quick_weigh", "mode": "net", "reading": 0, "tare": None, "tare_skipped": False})
    assert saved["status"] == "success" and p.spool(42)["archived"] is True
    desk.finish()
    assert (p.used(42), p.used(229), p.card, p.rest) == (1000.0, 64.2, None, None)
    (line,) = p.said("wasn't charged. It left RCOI-5")
    assert "was weighed on the Quick-Weigh at 13:12" in line and "30.1 g" in line


def test_a_wrong_record_charges_the_whole_head_to_the_spool_on_it(desk):
    p = desk.p
    assert desk.answer(desk.scan(229), "out_of_date")["recorded"] == "out_of_date"
    p.at("13:09").tick("PRINTING", 0.42)
    desk.finish()
    assert (p.used(42), p.used(229), p.card, p.rest) == (962.2, 94.28, None, None)


def test_a_scan_with_no_answer_opens_the_card(desk):
    p = desk.p
    desk.scan(229)
    p.at("13:09").tick("PRINTING", 0.42)
    desk.finish()
    assert (p.used(42), p.used(229)) == (962.2, 10.0) and p.ledger is None
    assert [(r["sid"], r["grams"]) for r in p.card["spools"][:2]] == [(42, 30.08), (229, 54.2)]
    assert p.card["spool_names"]["42"]["name"] == "Acme PETG (White)" and "asks_because" not in p.card


def test_an_undone_scan_and_its_answer_leave_the_print_as_it_was(desk):
    p = desk.p
    desk.answer(desk.scan(229), "came_off")
    asked = desk.post("/api/undo")
    assert asked["requires_confirm"] and "FCC also forgets what you told it about RCOI-5" in asked["msg"], asked
    done = desk.post("/api/undo", confirm=True, undo_id=asked["undo_id"], restore=asked["restore"])
    assert done["success"], done
    assert at(p) == ("RCOI-5", "CR-CT-2-R1")
    p.at("13:09").tick("PRINTING", 0.42)
    p.figures = {}
    p.spool(42)["used_weight"] = 900.0            # a full enough spool: what it prints fits
    print_monitor._PRINT_TRACKER[INDX]["start_used"]["4"]["used"] = 900.0
    desk.finish()
    assert (p.used(42), p.used(229), p.card, p.rest) == (984.28, 10.0, None, None)


def _wrong_label(desk, sid, read, told=None):
    """`sid`'s label is read onto RCOI-5 by mistake, at the stop or as the print runs on from it; it is undone at 13:12."""
    p = desk.p
    if read == "as it prints":
        p.at("13:09").tick("PRINTING", 0.42).at("13:11")
        moved = desk.scan(sid, confirmed_toolheads=["RCOI-5"])
    else:
        moved = desk.scan(sid)
        if told:
            desk.answer(moved, told)
        p.at("13:09").tick("PRINTING", 0.42)
    p.at("13:12")
    return moved


@pytest.mark.parametrize("read", ["as it prints", "at the stop"])
@pytest.mark.parametrize("then, rows", [(None, (30.08, 54.2)), (42, (56.36, 27.92))])
def test_a_slip_that_is_undone_opens_the_change_it_closed(desk, then, rows, read):
    """#229 goes on at the run-out, its question closed. #42's label is read onto RCOI-5 by mistake (a scan put
    right, for FCC), and that is undone once the print has gone on. FCC had forgotten #229's change: with #42 on
    again from the stop at 70%, it was charged what #229 printed too, with no card."""
    p = desk.p
    desk.scan(229)
    p.at("13:08:30")
    assert "print_changes" not in _wrong_label(desk, 42, read)["smart_move"] and p.said("as a slip")
    asked = desk.post("/api/undo")
    assert asked["requires_confirm"] and "FCC also forgets" not in asked["msg"], asked
    done = desk.post("/api/undo", confirm=True, undo_id=asked["undo_id"], restore=asked["restore"],
                     confirmed_toolheads=["RCOI-5"])
    assert done["success"] and "RCOI-5's change in job 1142 is open again, so its review asks when the print ends, if " \
        "the print used it." in done["msg"], done
    assert at(p)[1] == "RCOI-5"
    p.at("13:40").tick("PAUSED", 0.70)
    if then:
        p.at("13:42")
        desk.answer(desk.scan(then), "came_off")
    p.at("13:45").tick("PRINTING", 0.70)
    desk.finish()
    assert (p.used(42), p.used(229), p.ledger) == (962.2, 10.0, None)
    assert tuple(r["grams"] for sid in (42, 229) for r in p.card["spools"] if r["sid"] == sid) == rows, p.card["spools"]


def _undo(desk):
    asked = desk.post("/api/undo")
    done = desk.post("/api/undo", confirm=True, undo_id=asked["undo_id"], restore=asked["restore"],
                     confirmed_toolheads=["RCOI-5"])
    assert done["success"], done
    return done["msg"]


def test_undo_of_a_slip_never_speaks_of_what_fcc_was_told(desk):
    """#229's label is read at the run-out by mistake, and #42's again: nobody was asked. #300's is read at the next stop
    by mistake too, and all is undone as the print runs on: "FCC can't take back all you told it about it"."""
    p = desk.p
    desk.scan(229)
    p.at("13:08:30")
    desk.scan(42)
    p.at("13:09").tick("PRINTING", 0.42).at("13:40").tick("PAUSED", 0.70).at("13:41")
    desk.scan(300)
    p.at("13:45").tick("PRINTING", 0.70).at("13:46")
    said = [_undo(desk), _undo(desk)]
    assert "you told it" not in " ".join(said), said
    assert said[1].endswith("RCOI-5 changed again during job 1142: the print's review asks."), said
    desk.finish()
    assert p.card is not None and (p.used(42), p.used(300)) == (962.2, 5.0)


def test_a_slip_undone_at_the_next_stop_leaves_the_weighing_before_it_known(desk):
    """#300 was on RCOI-5 all along, and FCC was told. #229's label is read there by mistake and #300's again, and both
    are undone at the next stop. #300 was weighed as it printed in between: FCC took that for a weighing at that stop, and
    charged the rest with no card."""
    p = desk.p
    desk.answer(desk.scan(300), "out_of_date")
    for clock, sid in (("13:08:20", 229), ("13:08:40", 300)):
        p.at(clock)
        desk.scan(sid)
    p.at("13:09").tick("PRINTING", 0.42).at("13:30").tick("PRINTING", 0.60)
    p.weigh(300, 900.0)
    p.at("13:40").tick("PAUSED", 0.70).at("13:41")
    _undo(desk)
    _undo(desk)
    p.at("13:45").tick("PRINTING", 0.70)
    desk.finish()
    (row,) = [r for r in p.card["spools"] if r["position"] == 4]
    assert (row["sid"], row["grams"], row["prefill"], p.used(300)) == (300, 84.28, 54.2, 100.0), row
    assert "the scale counted the 30.08 g it had printed by 13:0" in row["weighed"]["words"], row


@pytest.mark.parametrize("told", ["came_off", None])
def test_an_undone_scan_over_an_open_change_leaves_that_one_to_the_review(desk, told):
    """#229 goes on at the run-out, its question closed; #300's label is read at that stop by mistake, and undone
    once the print has gone on. With #42 on again from the stop at 70%, FCC took #229's scan for a slip."""
    p = desk.p
    desk.scan(229)
    p.at("13:08:30")
    _wrong_label(desk, 300, "at the stop", told)
    asked = desk.post("/api/undo")
    done = desk.post("/api/undo", confirm=True, undo_id=asked["undo_id"], restore=asked["restore"],
                     confirmed_toolheads=["RCOI-5"])
    assert done["success"] and at(p)[1] == "RCOI-5", done
    p.at("13:40").tick("PAUSED", 0.70).at("13:42")
    desk.answer(desk.scan(42), "came_off")
    p.at("13:45").tick("PRINTING", 0.70)
    desk.finish()
    assert (p.used(42), p.used(229), p.used(300), p.ledger) == (962.2, 10.0, 5.0, None)
    assert {r["sid"]: r["grams"] for r in p.card["spools"] if r["position"] == 4} == {42: 56.36, 229: 27.92}


@pytest.mark.parametrize("stop", ["PAUSED", "ATTENTION"])
@pytest.mark.parametrize("undone", ["13:08:50", "13:12", "13:41", "13:46"],
                         ids=["at the stop", "once it went on", "at the next stop", "after that one"])
def test_an_undone_answer_gives_the_one_before_its_place_back(desk, undone, stop):
    """#229 goes on at the run-out, answered. #42's label is read there by mistake, and answered that FCC had it wrong.
    Undone once the print had gone on, #229's change came back as one made while it still stood, and the next stop
    took it for its own: #42 was charged up to 70%, with no card. Undone at the next run-out's prompt, where FCC had
    read #42 on RCOI-5, the whole print waited on a card: "#42 to #229 at ~42%, then #42 to #229 at ~70%"."""
    p = desk.p
    desk.answer(desk.scan(229), "came_off")
    p.at("13:08:30")
    desk.answer(desk.scan(42), "out_of_date")
    for clock, printer, reached in (("13:08:50", "ATTENTION", 0.42), ("13:12", "PRINTING", 0.42),
                                    ("13:41", stop, 0.70), ("13:46", "PRINTING", 0.70)):
        p.at(clock).tick(printer, reached)
        if clock == undone:
            _undo(desk)
            assert at(p)[1] == "RCOI-5"
    desk.finish()
    assert (p.used(42), p.used(229), p.card, p.rest) == (992.28, 64.2, None, None), p.card


@pytest.mark.parametrize("then", ["it goes on", "it is cancelled there"])
@pytest.mark.parametrize("told", [None, "came_off", "out_of_date"])
def test_a_wrong_label_undone_at_the_next_run_outs_prompt_leaves_no_trace(desk, told, then):
    """#300's label is read onto RCOI-5 as the print runs, two minutes before RCOI-7 runs out, and undone at that
    prompt. FCC had read #300 on RCOI-5 there: once answered, a card asked how to split its grams."""
    p = desk.p
    p.spool(42)["used_weight"] = 900.0
    print_monitor._PRINT_TRACKER[INDX]["start_used"]["4"]["used"] = 900.0
    p.at("13:09").tick("PRINTING", 0.42).at("13:39").tick("PRINTING", 0.68)
    scanned = desk.scan(300, confirmed_toolheads=["RCOI-5"])
    if told:
        desk.answer(scanned, told)
    p.at("13:40").tick("PRINTING", 0.69).at("13:41").tick("ATTENTION", 0.70).at("13:42")
    _undo(desk)
    p.at("13:45")
    if then == "it goes on":
        p.tick("PRINTING", 0.70)
        desk.finish()
        assert (p.used(42), p.used(300), p.card, p.rest) == (984.28, 5.0, None, None), p.card
    else:
        p.tick("STOPPED", 0.70)
        assert [r["sid"] for r in p.card["spools"] if r["position"] == 4] == [42], p.card
        assert not p.card.get("unresolved_usage"), p.card


@pytest.mark.parametrize("read, rows", [(("13:38", "13:39"), {42: 58.0, 229: 26.28}), (("13:28", "13:30"), {42: 30.08, 229: 54.2})],
                         ids=["just before it", "long before it"])
@pytest.mark.parametrize("told", [None, "came_off", "out_of_date"])
def test_a_second_label_undone_at_a_run_outs_prompt_leaves_the_first_to_the_review(desk, told, read, rows):
    """The same, with #229's label read just before #300's, its question closed: that change is open again, and #300, which
    FCC read on RCOI-5 at the prompt, is no part of it."""
    p = desk.p
    p.at("13:09").tick("PRINTING", 0.42).at(read[0]).tick("PRINTING", 0.60)
    desk.scan(229, confirmed_toolheads=["RCOI-5"])
    p.at(read[1]).tick("PRINTING", 0.61)
    scanned = desk.scan(300, confirmed_toolheads=["RCOI-5"])
    if told:
        desk.answer(scanned, told)
    p.at("13:40").tick("PRINTING", 0.69).at("13:41").tick("ATTENTION", 0.70).at("13:42")
    _undo(desk)
    p.at("13:45").tick("PRINTING", 0.70)
    desk.finish()
    assert (p.used(42), p.used(229), p.used(300), p.ledger) == (962.2, 10.0, 5.0, None)
    # Read just before that run-out: cut at it, with the 1.64 g from the sensor to the nozzle.
    assert {r["sid"]: r["grams"] for r in p.card["spools"] if r["position"] == 4} == rows, p.card


@pytest.mark.parametrize("stop", ["PAUSED", "ATTENTION"])
@pytest.mark.parametrize("then", ["it goes on", "it is cancelled there"])
def test_a_slip_undone_at_the_next_stop_opens_its_change_as_it_was(desk, then, stop):
    """#229's label is read onto RCOI-5 as it prints, and #42's right after: a slip. Undone at the next stop, #229 is on RCOI-5
    again and that change is open. #42, which FCC read there as a run-out's prompt began, says nothing: a print cancelled
    there was filled in with #42 alone."""
    p = desk.p
    p.at("13:09").tick("PRINTING", 0.42).at("13:28").tick("PRINTING", 0.60)
    desk.scan(229, confirmed_toolheads=["RCOI-5"])
    p.at("13:30").tick("PRINTING", 0.61)
    assert "print_changes" not in desk.scan(42, confirmed_toolheads=["RCOI-5"])["smart_move"] and p.said("as a slip")
    p.at("13:40").tick("PRINTING", 0.69).at("13:41").tick(stop, 0.70).at("13:42")
    _undo(desk)
    p.at("13:45").tick("PRINTING" if then == "it goes on" else "STOPPED", 0.70)
    if then == "it goes on":
        desk.finish()
    assert (p.used(42), p.used(229), p.ledger) == (962.2, 10.0, None)
    rows = {r["sid"]: r["grams"] for r in p.card["spools"] if r["position"] == 4}
    if then == "it goes on":
        assert rows == {42: 30.08, 229: 54.2}, p.card
    else:
        assert not rows and [s["sid"] for s in p.card["unresolved_sets"]["4"]] == [42, 229], p.card


def test_fcc_restarted_after_the_answer_still_charges_both(desk):
    p = desk.p
    desk.answer(desk.scan(229), "came_off")
    p.at("13:09").tick("PRINTING", 0.42)
    print_monitor._save_latch()                     # each look at the printers ends with one
    with print_monitor._PRINT_TRACKER_LOCK:
        kept = copy.deepcopy(print_monitor._PRINT_TRACKER[INDX]["swap_log"])
        print_monitor._PRINT_TRACKER.clear()
    print_monitor._recover_print_tracker_on_start()
    assert print_monitor._PRINT_TRACKER[INDX]["swap_log"] == kept and kept[0]["asked"] == "came_off"
    desk.finish()
    assert (p.used(42), p.used(229), p.card, p.rest) == (992.28, 64.2, None, None)
