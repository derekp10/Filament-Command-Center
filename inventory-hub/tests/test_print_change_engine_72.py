"""Group 72: the move engine reports a spool it changed on a toolhead in the middle of a print,
and Undo Last Move takes back what was told about it.

The REAL engine (tests/move_engine_harness.py) and the REAL monitor's ticks run together on a
made-up XL whose LR-MDB-1 slot 1 feeds XL-1: a scan of that slot loads the head through the
auto-deploy chain, whose answer and undo record have to carry the change out to the person's
own move ([[mocked engine hides chain bugs]]).
"""
from __future__ import annotations

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import logic  # noqa: E402
import print_deduct  # noqa: E402
import print_monitor  # noqa: E402
import prusalink_api  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402

from move_engine_harness import FakeSpoolman, LocationsStore, run_move  # noqa: E402
from spool_swap_harness import reset  # noqa: E402,F401  (autouse: stores, an empty latch)

REAL_CAPTURE = print_deduct._capture_print_heads      # before the fixture stands in for it
HEADS = (1, 2, 3)
PRINTER_MAP = {f"XL-{n}": {"printer_name": "XL", "position": n - 1} for n in HEADS}
ROWS = [
    {"LocationID": "LR", "Type": "Room", "Max Spools": "0"},
    {"LocationID": "XL", "Type": "Printer", "Max Spools": "0", "parent_id": "LR",
     "toolheads": [{"location_id": f"XL-{n}", "position": n - 1} for n in HEADS]},
    *[{"LocationID": f"XL-{n}", "Type": "Tool Head", "Max Spools": "1", "parent_id": "XL"} for n in HEADS],
    {"LocationID": "LR-MDB-1", "Type": "Dryer Box", "Max Spools": "4", "parent_id": "LR",
     "extra": {"slot_targets": {"1": "XL-1", "2": "XL-2"}}},
    {"LocationID": "CR-CT-2-R1", "Type": "Cart Row", "Max Spools": "0", "parent_id": "LR"},
]


def _spool(loc, used, **extra):
    return {"location": loc, "used_weight": used, "remaining_weight": 1000.0 - used, "extra": extra,
            "filament": {"name": "White", "material": "PETG", "color_hex": "ffffff", "vendor": {"name": "Acme"}}}


def _spools():
    """#42 runs on XL-1 out of LR-MDB-1 slot 1, #57 on XL-2; #229 and #300 wait on a cart."""
    return {42: _spool("XL-1", 962.0, physical_source="LR-MDB-1", physical_source_slot="1"),
            57: _spool("XL-2", 10.0),
            229: _spool("CR-CT-2-R1", 325.0), 300: _spool("CR-CT-2-R1", 5.0)}


class Shop:
    def __init__(self, monkeypatch, printer_map=PRINTER_MAP):
        self.sm = FakeSpoolman(_spools())
        self.store = LocationsStore(ROWS)
        self.map = printer_map
        self.state, self.progress = "PRINTING", 0.40
        monkeypatch.setattr(print_deduct, "_capture_print_heads", REAL_CAPTURE)
        monkeypatch.setattr(prusalink_api, "get_printer_job", lambda fb, name: {
            "job_id": 1142, "filename": "/usb/BRACKET.BGC", "progress": self.progress})
        monkeypatch.setattr(prusalink_api, "print_file_downloads_on", lambda: True)
        monkeypatch.setattr(print_monitor, "_fcc_owns_completion_deduct", lambda: True)
        monkeypatch.setattr(spoolman_api, "read_spool_list",
                            lambda allow_archived=False: (self.sm.all_spools_strict(allow_archived), None))

    def _probe(self, _url, _name):
        return {"state": self.state, "is_active": self.state in ("PRINTING", "PAUSING", "RESUMING")}

    def run(self, fn):
        return run_move(self.sm, probe=self._probe, store=self.store, printer_map=self.map, call=fn)

    def tick(self, printer_state=None, progress=None):
        if printer_state is not None:
            self.state = printer_state
        if progress is not None:
            self.progress = progress
        self.run(lambda: print_monitor._track_print_edge("XL", self._probe("", "XL"), "http://fb"))

    def move(self, target, sid, slot=None, **kw):
        return self.run(lambda: logic.perform_smart_move(target, [sid], target_slot=slot, origin="test", **kw))

    def answer(self, change, answer):
        return self.run(lambda: print_monitor.answer_head_change(
            change["printer"], change["job_id"], change["key"], answer))

    def ask_undo(self):
        return self.run(lambda: logic.undo_confirm_answer(logic.peek_undo()))

    def undo(self):
        return self.run(logic.perform_undo)

    def eject(self, sid):
        return self.run(lambda: logic.perform_smart_eject(sid, confirm_active_print=True))

    @property
    def latch(self):
        return print_monitor._PRINT_TRACKER["XL"]

    @property
    def swaps(self):
        return [(e["from_sid"], e["to_sid"], round(e["progress"], 4), e.get("asked"))
                for e in self.latch.get("swap_log") or []]


@pytest.fixture(autouse=True)
def _own_state():
    prior = (state.RECENT_LOGS, state.UNDO_STACK, state.GLOBAL_BUFFER)
    state.RECENT_LOGS, state.UNDO_STACK, state.GLOBAL_BUFFER = [], [], []
    yield
    state.RECENT_LOGS, state.UNDO_STACK, state.GLOBAL_BUFFER = prior


@pytest.fixture
def idle(monkeypatch):
    shop = Shop(monkeypatch)
    shop.state = "IDLE"
    return shop


@pytest.fixture
def run_out(monkeypatch):
    """Job 1142 printed to 42% and ran out: the XL waits at its prompt."""
    shop = Shop(monkeypatch)
    shop.tick("PRINTING", 0.40)
    shop.tick("ATTENTION", 0.42)
    return shop


# =========================================================================== #
# The report                                                                  #
# =========================================================================== #

def test_a_move_with_no_print_answers_exactly_as_before(idle):
    out = idle.move("LR-MDB-1", 229, slot="1")
    assert out["status"] == "success" and out["auto_deployed_to"] == "XL-1"
    assert "print_changes" not in out and "print_changes" not in state.UNDO_STACK[-1]


def test_a_slot_scan_at_a_run_out_reports_the_change_through_the_chain(run_out):
    out = run_out.move("LR-MDB-1", 229, slot="1")
    assert out["auto_deployed_to"] == "XL-1" and [i["id"] for i in out["to_buffer"]] == [42]
    (change,) = out["print_changes"]
    assert (change["printer"], change["toolhead"], change["from_sid"], change["to_sid"]) == ("XL", "XL-1", 42, 229)
    assert (change["job_id"], change["progress"], change["runout"], change["printing"]) == (1142, 0.42, True, False)
    # The old spool's weight as Smart Load read it, to tell a weighing since from the print's charge.
    (noted,) = run_out.latch["pending_changes"]
    assert noted["key"] == change["key"] and noted["from_used"] == 962.0 and noted["to_used"] == 325.0


def test_a_load_straight_onto_a_printing_head_reports_it_after_its_yes(run_out):
    run_out.tick("PRINTING", 0.55)
    asked = run_out.move("XL-1", 229)
    assert asked["status"] == "requires_confirm" and "print_changes" not in asked
    assert "pending_changes" not in run_out.latch
    out = run_out.move("XL-1", 229, confirm_active_print=["XL-1"])
    (change,) = out["print_changes"]
    assert change["printing"] is True and (change["from_sid"], change["to_sid"]) == (42, 229)


def test_an_eject_at_the_pause_and_the_load_after_it_is_one_change(run_out):
    assert run_out.eject(42) is True
    assert "pending_changes" not in run_out.latch       # a spool taken off asks nothing
    run_out.latch.pop("park_heads", None)               # ... of a pause with no read of the heads
    out = run_out.move("XL-1", 229)
    (change,) = out["print_changes"]
    assert (change["from_sid"], change["to_sid"]) == (42, 229)
    assert run_out.latch["pending_changes"][0]["from_used"] is None


@pytest.mark.parametrize("why", ["the write is refused", "the old spool can't come off", "a spool taken off",
                                 "a store beside the head"])
def test_a_move_that_changes_no_head_reports_nothing(run_out, why):
    if why == "the write is refused":
        run_out.sm.reject_ids = {229}
        out = run_out.move("XL-1", 229)
        assert out["failures"]
    elif why == "the old spool can't come off":
        run_out.sm.reject_ids = {42}
        out = run_out.move("XL-1", 229)
        assert out["status"] == "error"
    elif why == "a spool taken off":
        out = run_out.move("CR-CT-2-R1", 42)
    else:
        out = run_out.move("LR-MDB-1", 229, slot="3")
    assert "print_changes" not in out and not run_out.latch.get("pending_changes")


def test_a_spool_scanned_again_onto_its_own_head_asks_nothing(run_out):
    """... and an open question about that head stays open."""
    first = run_out.move("LR-MDB-1", 229, slot="1")["print_changes"][0]
    again = run_out.move("XL-1", 229)
    assert "print_changes" not in again
    assert [c["key"] for c in run_out.latch["pending_changes"]] == [first["key"]]
    assert run_out.answer(first, "came_off")["ok"] is True


@pytest.mark.parametrize("answer", [None, "came_off", "out_of_date"])
def test_a_slot_scanned_again_for_the_spool_on_its_head_asks_nothing(run_out, answer):
    """The slot's own label read twice: the chain takes #229 to the box and back onto XL-1. It never
    changed for the print, and Undo of that scan forgets nothing."""
    first = run_out.move("LR-MDB-1", 229, slot="1")["print_changes"][0]
    if answer:
        run_out.answer(first, answer)
    before = json.dumps(run_out.latch, default=str)
    again = run_out.move("LR-MDB-1", 229, slot="1")
    assert again["auto_deployed_to"] == "XL-1" and "print_changes" not in again
    assert "forgets" not in run_out.ask_undo()["msg"] and "forgot" not in run_out.undo()["msg"]
    kept = json.loads(json.dumps(run_out.latch, default=str))
    assert {k: v for k, v in kept.items() if k != "head_changed"} == {
        k: v for k, v in json.loads(before).items() if k != "head_changed"}
    assert run_out.answer(first, answer or "came_off")["ok"] is True


def test_the_right_spool_scanned_over_a_wrong_one_and_undone(run_out):
    """#229 is the wrong spool, #300 the right one, both scanned into the slot: one question, from
    #42 to #300. Undo takes #300 off, and the first change waits for its answer as it did."""
    first = run_out.move("LR-MDB-1", 229, slot="1")["print_changes"][0]
    second = run_out.move("LR-MDB-1", 300, slot="1")["print_changes"][0]
    assert (second["from_sid"], second["to_sid"]) == (42, 300)
    assert run_out.answer(first, "came_off")["why"] == "stale"
    run_out.answer(second, "came_off")
    assert run_out.swaps == [(42, 300, 0.42, "came_off")]
    assert run_out.ask_undo()["msg"] == (
        "Undo: put #300 back in CR-CT-2-R1 and #229 back on XL-1? FCC also forgets what you told it about XL-1 "
        "for job 1142.")
    # #300 can't go back yet, and #229 waits behind it: so does what FCC was told.
    run_out.sm.reject_ids = {300}
    assert "forgot" not in run_out.undo()["msg"] and run_out.swaps == [(42, 300, 0.42, "came_off")]
    run_out.sm.reject_ids = set()
    assert run_out.undo()["msg"].endswith("FCC forgot what you told it about XL-1 for job 1142.")
    assert run_out.sm.direct_at("XL-1") == [229] and run_out.swaps == []
    assert run_out.answer(first, "came_off")["ok"] is True
    assert run_out.swaps == [(42, 229, 0.42, "came_off")]


def test_the_old_spool_back_on_is_enough_to_undo_a_second_scan(run_out):
    """#300's own way back is refused for good, #229 is on XL-1 again: the answer about #300 goes."""
    run_out.move("LR-MDB-1", 229, slot="1")
    second = run_out.move("LR-MDB-1", 300, slot="1")["print_changes"][0]
    run_out.answer(second, "came_off")
    words, waits = run_out.run(lambda: logic._undo_take_back_changes(state.UNDO_STACK[-1], [229], []))
    assert words == ["FCC forgot what you told it about XL-1 for job 1142."] and waits == []


def test_a_head_that_held_two_is_a_change_though_its_spool_was_there(run_out):
    """#229 was put on XL-1 beside #42 on Spoolman's own page. Scanned there again, it takes #42 off:
    a change, though #229 itself went nowhere."""
    run_out.sm.spools[229]["location"] = "XL-1"
    out = run_out.move("XL-1", 229)
    (change,) = out["print_changes"]
    assert (change["from_sid"], change["to_sid"]) == (42, 229)


def test_a_head_that_shares_its_position_asks_nothing(monkeypatch):
    """An MMU's aliases: FCC keeps one spool a position, so it can't name the one replaced."""
    shop = Shop(monkeypatch, printer_map=dict(PRINTER_MAP, **{"XL-3": {"printer_name": "XL", "position": 0}}))
    shop.tick("PRINTING", 0.40)
    shop.tick("ATTENTION", 0.42)
    out = shop.move("XL-1", 229)
    assert out["status"] == "success" and "print_changes" not in out


def test_a_note_that_breaks_never_fails_the_move(run_out, monkeypatch):
    monkeypatch.setattr(print_monitor, "note_head_change", lambda *a: 1 / 0)
    out = run_out.move("LR-MDB-1", 229, slot="1")
    assert out["status"] == "success" and out["auto_deployed_to"] == "XL-1" and "print_changes" not in out
    assert run_out.sm.direct_at("XL-1") == [229]


def test_one_probe_of_the_printer_serves_the_move_and_its_note(run_out, monkeypatch):
    probes = []
    real = run_out._probe
    monkeypatch.setattr(run_out, "_probe", lambda url, name: probes.append(name) or real(url, name))
    run_out.move("LR-MDB-1", 229, slot="1")
    assert probes == ["XL"]


# =========================================================================== #
# Undo                                                                        #
# =========================================================================== #

def test_undo_of_the_scan_drops_the_change_nobody_answered(run_out):
    run_out.move("LR-MDB-1", 229, slot="1")
    assert len(state.UNDO_STACK) == 1
    question = run_out.ask_undo()["msg"]
    assert question == "Undo: put #229 back in CR-CT-2-R1 and #42 back on XL-1?"
    out = run_out.undo()
    assert out["success"] is True and "FCC forgot" not in out["msg"]
    assert run_out.sm.direct_at("XL-1") == [42] and not run_out.latch["pending_changes"]


@pytest.mark.parametrize("answer", ["came_off", "out_of_date"])
def test_undo_takes_back_the_answer_and_says_so_first(run_out, answer):
    change = run_out.move("LR-MDB-1", 229, slot="1")["print_changes"][0]
    assert run_out.answer(change, answer)["ok"] is True
    assert run_out.ask_undo()["msg"] == (
        "Undo: put #229 back in CR-CT-2-R1 and #42 back on XL-1? FCC also forgets what you told it about XL-1 "
        "for job 1142.")
    out = run_out.undo()
    assert out["success"] is True
    assert out["msg"].endswith("#42 is back on XL-1. FCC forgot what you told it about XL-1 for job 1142.")
    assert run_out.swaps == [] and run_out.latch["start_spools"]["0"] == 42
    # ... and the print goes on with the spool it had: the resume finds nothing changed.
    run_out.tick("PRINTING", 0.43)
    assert run_out.swaps == []


def test_undo_says_first_when_it_cant_take_all_of_it_back(run_out):
    """The answered change is no longer the head's last: the print went on with the next one, which
    has no answer. Undo of that one says nothing, and the first's own Undo doesn't promise what
    FCC can't do."""
    first = run_out.move("XL-1", 300)["print_changes"][0]
    run_out.answer(first, "came_off")
    run_out.move("XL-1", 229)
    run_out.tick("PRINTING", 0.47)          # the resume records #300 -> #229 itself
    run_out.tick("PAUSED", 0.60)
    assert "forgets" not in run_out.ask_undo()["msg"]
    run_out.undo()
    cant = ("XL-1 changed again during job 1142, so FCC can't take back all you told it about it: the print's "
            "review asks.")
    assert run_out.ask_undo()["msg"] == f"Undo: put #300 back in CR-CT-2-R1 and #42 back on XL-1? {cant}"
    assert run_out.undo()["msg"].endswith(f"#42 is back on XL-1. {cant}")
    assert [s[3] for s in run_out.swaps] == [None, None]


def test_undo_names_only_the_answers_about_spools_that_go_back(run_out):
    """A spool archived since stays where it is, and so does what FCC was told about it."""
    change = run_out.move("LR-MDB-1", 229, slot="1")["print_changes"][0]
    run_out.answer(change, "came_off")
    record = state.UNDO_STACK[-1]
    says = lambda going: run_out.run(lambda: logic._undo_forgets_words(record, going))     # noqa: E731
    assert says([57]) == [] and says([42]) == says(["229"]) == [
        "FCC also forgets what you told it about XL-1 for job 1142."]


def test_undo_after_the_print_ended_says_nothing_about_it(run_out):
    change = run_out.move("LR-MDB-1", 229, slot="1")["print_changes"][0]
    run_out.answer(change, "came_off")
    with app_module._PRINT_TRACKER_LOCK:
        print_monitor._PRINT_TRACKER["XL"] = {"state": "FINISHED"}
    run_out.state = "FINISHED"
    assert "forgets" not in run_out.ask_undo()["msg"]
    assert "forgot" not in run_out.undo()["msg"]


def test_a_spool_undo_cant_put_back_yet_keeps_the_answer_until_it_can(run_out):
    """#229's own write is refused, so it stays on XL-1 and #42 waits behind it: the print
    keeps what it was told. The retry puts both back, and only then forgets it."""
    change = run_out.move("LR-MDB-1", 229, slot="1")["print_changes"][0]
    run_out.answer(change, "came_off")
    run_out.sm.reject_ids = {229}
    out = run_out.undo()
    assert out["success"] is False and sorted(out["retry"]) == [42, 229] and "forgot" not in out["msg"]
    assert run_out.swaps == [(42, 229, 0.42, "came_off")]
    run_out.sm.reject_ids = set()
    assert "FCC also forgets" in run_out.ask_undo()["msg"]
    assert run_out.undo()["success"] is True
    assert run_out.swaps == []


def test_the_new_spool_off_its_head_is_enough(run_out):
    """#229 went back but #42 couldn't yet: XL-1 is empty, and the print's record names the
    spool it started with again. The retry holds only #42, with nothing left to take back."""
    change = run_out.move("LR-MDB-1", 229, slot="1")["print_changes"][0]
    run_out.answer(change, "came_off")
    run_out.sm.reject_ids = {42}
    out = run_out.undo()
    assert out["success"] is False and out["retry"] == [42] and "FCC forgot what you told it" in out["msg"]
    assert run_out.swaps == [] and state.UNDO_STACK[-1]["print_changes"] == []


def test_undo_of_a_spool_that_came_from_another_head(run_out):
    """#57 moved from XL-2 onto XL-1: one change, and Undo puts both heads right."""
    change = run_out.move("XL-1", 57)["print_changes"][0]
    assert (change["toolhead"], change["from_sid"], change["to_sid"]) == ("XL-1", 42, 57)
    run_out.answer(change, "came_off")
    run_out.undo()
    assert run_out.sm.direct_at("XL-1") == [42] and run_out.sm.direct_at("XL-2") == [57]
    assert run_out.swaps == []


def test_two_changes_are_undone_in_turn(run_out):
    first = run_out.move("LR-MDB-1", 229, slot="1")["print_changes"][0]
    run_out.answer(first, "came_off")
    run_out.tick("PRINTING", 0.60)
    run_out.tick("PAUSED", 0.70)
    second = run_out.move("XL-1", 300)["print_changes"][0]
    assert second["from_sid"] == 229
    run_out.answer(second, "came_off")
    assert run_out.swaps == [(42, 229, 0.42, "came_off"), (229, 300, 0.7, "came_off")]
    run_out.undo()
    assert run_out.swaps == [(42, 229, 0.42, "came_off")]
    run_out.undo()
    assert run_out.swaps == [] and run_out.sm.direct_at("XL-1") == [42]


# =========================================================================== #
# The doors hand it to the page                                               #
# =========================================================================== #

@pytest.mark.parametrize("door", ["slot scan", "quick-swap", "smart_move", "manage_contents", "wizard"])
def test_every_door_passes_the_change_on(run_out, door):
    app_module.app.config["TESTING"] = True
    client = app_module.app.test_client()
    if door == "quick-swap":        # the grid's own slot: #57's spare in slot 2
        run_out.sm.spools[229].update(location="LR-MDB-1", extra={"container_slot": "2"})
    post = {
        "slot scan": lambda: client.post("/api/identify_scan", json={"text": "LOC:LR-MDB-1:SLOT:1", "spool_id": 229}),
        "quick-swap": lambda: client.post("/api/quickswap", json={"toolhead": "XL-2", "box": "LR-MDB-1", "slot": "2"}),
        "smart_move": lambda: client.post("/api/smart_move", json={"location": "XL-1", "spools": [229]}),
        "manage_contents": lambda: client.post("/api/manage_contents", json={
            "action": "add", "location": "XL-1", "spool_id": 229}),
        "wizard": lambda: client.post("/api/edit_spool_wizard", json={
            "spool_id": 229, "spool_data": {"location": "XL-1"}, "filament_data": {}, "filament_id": 7}),
    }[door]
    if door in ("slot scan", "wizard"):
        state.GLOBAL_BUFFER = [{"id": 229}]
    data = run_out.run(post).get_json()
    if door == "manage_contents" or door == "smart_move":
        move = data
    else:
        move = data["location_result" if door == "wizard" else "smart_move"]
    assert [(c["from_sid"], c["to_sid"]) for c in move["print_changes"]] == [
        (57, 229) if door == "quick-swap" else (42, 229)]
