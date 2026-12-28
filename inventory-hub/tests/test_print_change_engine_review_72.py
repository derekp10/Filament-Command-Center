"""Group 72's review (2026-12-28), what the move engine and Undo do with a mid-print change that
no other test held: each was broken there on purpose with every other test green. On
test_print_change_engine_72.py's shop: the real engine and the real monitor together.
"""
from __future__ import annotations

import pytest

import logic
import print_deduct
import print_monitor
import spoolman_api
import state

from spool_swap_harness import reset  # noqa: F401  (autouse: stores, an empty latch)
from test_print_change_engine_72 import PRINTER_MAP, Shop, _own_state, run_out  # noqa: F401


# =========================================================================== #
# The report                                                                  #
# =========================================================================== #

def test_another_printers_head_at_the_same_position_changes_nothing(monkeypatch):
    """Every one-head printer's head is position 0, as XL-1 is: that is no alias of it."""
    shop = Shop(monkeypatch, printer_map=dict(PRINTER_MAP, **{"MK4-1": {"printer_name": "MK4", "position": 0}}))
    shop.tick("PRINTING", 0.40)
    shop.tick("ATTENTION", 0.42)
    (change,) = shop.move("XL-1", 229)["print_changes"]
    assert (change["from_sid"], change["to_sid"]) == (42, 229)


def test_a_toolhead_mapped_with_no_position_is_its_printers_first(monkeypatch):
    shop = Shop(monkeypatch, printer_map=dict(PRINTER_MAP, **{"XL-1": {"printer_name": "XL"}}))
    shop.tick("PRINTING", 0.40)
    shop.tick("ATTENTION", 0.42)
    (change,) = shop.move("XL-1", 229)["print_changes"]
    assert (change["from_sid"], change["to_sid"]) == (42, 229)


def test_a_scan_that_takes_a_second_spool_off_its_own_head_is_a_change(run_out):
    """#229 was put on XL-1 in Spoolman's own page, beside #42. Scanned there, it doesn't move,
    and FCC takes #42 off: that is the change."""
    run_out.sm.spools[229]["location"] = "XL-1"
    (change,) = run_out.move("XL-1", 229)["print_changes"]
    assert (change["from_sid"], change["to_sid"]) == (42, 229)
    assert run_out.sm.direct_at("XL-1") == [229]


# =========================================================================== #
# Undo                                                                        #
# =========================================================================== #

def test_undo_takes_the_answer_back_with_the_old_spool_alone(run_out):
    """#229 is gone from Spoolman since: #42 going back on XL-1 is enough."""
    change = run_out.move("XL-1", 229)["print_changes"][0]
    run_out.answer(change, "came_off")
    run_out.sm.error_answers[229] = (404, {"message": "No spool with ID 229 found."})
    run_out.sm.spools[229]["location"] = ""
    assert "FCC also forgets what you told it about XL-1 for job 1142." in run_out.ask_undo()["msg"]
    out = run_out.undo()
    assert run_out.sm.direct_at("XL-1") == [42]
    assert run_out.swaps == [] and "FCC forgot what you told it about XL-1" in out["msg"]


def test_undo_says_nothing_of_an_answer_it_leaves(run_out):
    """Neither of the change's spools goes back (#42 was archived since, #229 is gone): its
    question promises nothing about the print, and the answer stays."""
    change = run_out.move("XL-1", 229)["print_changes"][0]
    run_out.answer(change, "came_off")
    record = state.UNDO_STACK[-1]
    assert run_out.run(lambda: logic._undo_forgets_words(record, [57])) == []
    assert run_out.run(lambda: logic._undo_take_back_changes(record, [57], set())) == ([], [])
    assert run_out.swaps == [(42, 229, 0.42, "came_off")]


@pytest.mark.parametrize("sid", [42, 229])
def test_either_of_its_spools_going_back_takes_the_answer_back(run_out, sid):
    """The other one was archived since, or is gone, and stays where it is."""
    change = run_out.move("XL-1", 229)["print_changes"][0]
    run_out.answer(change, "came_off")
    record = state.UNDO_STACK[-1]
    assert run_out.run(lambda: logic._undo_forgets_words(record, [sid])) == [
        "FCC also forgets what you told it about XL-1 for job 1142."]
    assert run_out.run(lambda: logic._undo_take_back_changes(record, [sid], set())) == (
        ["FCC forgot what you told it about XL-1 for job 1142."], [])


@pytest.mark.parametrize("broken", ["head_change_answer", "take_back_head_change"])
def test_undo_puts_the_spools_back_whatever_the_print_says(run_out, monkeypatch, broken):
    change = run_out.move("XL-1", 229)["print_changes"][0]
    run_out.answer(change, "came_off")
    monkeypatch.setattr(print_monitor, broken, lambda *a: 1 / 0)
    assert run_out.ask_undo()["msg"].startswith("Undo: put #229 back in CR-CT-2-R1 and #42 back on XL-1?")
    assert run_out.undo()["success"] is True and run_out.sm.direct_at("XL-1") == [42]


# =========================================================================== #
# Names                                                                       #
# =========================================================================== #

@pytest.mark.parametrize("color", ['ffffff"><script>hack()</script>', "ffffff;position:fixed", "ff0000,x"])
def test_a_color_that_starts_right_is_still_only_a_color(color):
    line = state.name_spools("#42", {"42": {"name": "White", "color": color}})
    assert "background-color:#888888;" in line and "script" not in line and "position" not in line


def test_a_color_written_with_its_hash_is_drawn():
    assert "background-color:#ff0000;" in state.name_spools("#42", {"42": {"name": "Red", "color": "#ff0000"}})


@pytest.mark.parametrize("filament", [None, {}])
def test_a_record_with_no_filament_has_no_name(filament):
    """What the display says of one ("Error") is no name to put beside its number."""
    assert spoolman_api.spool_ref({"id": 42, "filament": filament})["name"] == ""


def test_a_number_with_letters_after_it_is_no_spools():
    assert state.name_spools("#42mm", {"42": {"name": "White", "color": "ffffff"}}) == "#42mm"


def test_the_direction_a_spools_colors_run_in_is_kept():
    record = {"id": 42, "remaining_weight": 5.0, "extra": {}, "filament": {
        "name": "Rainbow", "material": "PLA", "multi_color_hexes": "ff0000,00ff00", "multi_color_direction": "coaxial",
        "vendor": {"name": "Acme"}}}
    ref = spoolman_api.spool_ref(record)
    assert (ref["color"], ref["color_direction"]) == ("ff0000,00ff00", "coaxial")


# =========================================================================== #
# A weighing while a print still runs                                         #
# =========================================================================== #

def test_a_print_fcc_is_sure_of_is_named_before_one_still_running(run_out, monkeypatch):
    """#42 fed a print that ended and waits for its charge, and came off a running one: the
    weighing's line names the one FCC knows is due."""
    import routes_inventory
    run_out.move("XL-1", 229)
    assert print_monitor.running_print_for(42)["job_id"] == "1142"
    monkeypatch.setattr(print_deduct, "uncharged_print_for",
                        lambda sid: {"job_id": "1100", "printer_name": "XL", "sure": True})
    said = []
    monkeypatch.setattr(state, "add_log_entry", lambda msg, *a, **k: said.append(msg))
    monkeypatch.setattr(routes_inventory.stock_report, "check_after_weight_change", lambda *a, **k: None)
    pre = {"id": 42, "used_weight": 962.0, "remaining_weight": 38.0, "initial_weight": 1000}
    post = {"id": 42, "used_weight": 992.0, "remaining_weight": 8.0, "initial_weight": 1000}
    routes_inventory._log_manual_weight_change(42, pre, post, weigh={
        "source": "quick_weigh", "mode": "net", "reading": 8.0, "tare": None, "tare_skipped": False})
    assert "job 1100" in said[0].lower() and "1142" not in said[0]


def test_a_latch_that_breaks_fails_no_weighing(run_out, monkeypatch):
    run_out.move("XL-1", 229)
    assert print_monitor.running_print_for(42)["printer_name"] == "XL"
    monkeypatch.setattr(print_monitor, "_running_print", lambda *a: 1 / 0)
    assert print_monitor.running_print_for(42) is None
