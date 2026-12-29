"""Group 72's second review: the names on the review card and in the charge's lines that no
test missed when they were taken out on purpose. The rig and helpers are
test_print_change_deduct_72.py's and test_card_spool_names_72.py's.
"""
from __future__ import annotations

import pytest

import print_deduct
import state
from test_card_spool_names_72 import confirm, line, name, unread  # noqa: F401
from test_print_change_deduct_72 import (  # noqa: F401
    INDX, JOB, _finish, _isolated, _shown, p, ran_out, swapped)


@pytest.mark.parametrize("part", [
    {"spools": [{"sid": 42}]},
    {"unresolved_sets": {"4": [{"sid": 42}]}},
    {"unresolved_notes": {"4": "RCOI-5 had #42 when the print started"}},
    {"row_notes": {"229": "RCOI-5 had #42 before"}},
    {"shortfall_causes": {"4": {"why": "ran_out", "sids": [42]}}},
    {"heads_at_end": [{"sid": None, "sids": [42]}]},
    {"heads_at_end": [{"sid": 300, "archived_sids": [42]}]},
    {"asks_because": "#42 printed on RCOI-5 and RCOI-7"},
], ids=lambda part: next(iter(part)))
def test_a_card_names_a_spool_only_one_of_its_parts_speaks_of(p, part):
    card = dict(part)
    assert print_deduct._name_spools_on(card)["42"] == name("White")
    assert card["spool_names"]["42"] == name("White")


def test_a_card_keeps_the_names_it_has(p):
    """A card changed while Spoolman is down: it asks about none it knows."""
    p.sm.list_reads_fail = True
    card = {"spools": [{"sid": 42}], "spool_names": {"42": name("White")}}
    p.sm.gets.clear()
    print_deduct._name_spools_on(card)
    assert card["spool_names"] == {"42": name("White")} and p.sm.gets == []


def test_a_name_fcc_cant_work_out_costs_no_card(p, monkeypatch):
    """The spools are charged by then: a raise here took the uncharged grams' card with it."""
    monkeypatch.setattr(print_deduct, "_name_of", lambda spool: 1 / 0)
    _finish(p.tick("PRINTING", 0.10))
    assert p.used(42) == 1000.0 and p.ledger["shortfall"] == 46.48
    assert p.rest["unresolved_usage"] == {"4": 46.48} and "spool_names" not in p.rest
    assert "(#42's record hit 0 g on RCOI-5)" in line(p, "wasn't deducted")


def test_the_card_of_a_one_head_print_says_why_and_names_its_spools(swapped):
    """Every head the print used is held, so its card is the one with no rows."""
    p = swapped
    p.usage, p.figures = {4: 84.28}, {0.42: {4: 30.08}}
    p.put(229, "CR-CT-2-R1")
    p.put(300, "RCOI-5")
    _finish(p)
    assert p.card["kind"] == "no_spool"
    assert p.card["asks_because"] == "#300 was on RCOI-5 when the print ended, and you had named #229"
    said = line(p, "still asks")
    assert "swapped during the print (#42 Acme PETG (White) to #229 Acme PETG (Snow White) at ~42%)" in said
    assert said.endswith("but FCC still asks: #300 Acme PETG (Red) was on RCOI-5 when the print ended, and you "
                         "had named #229 Acme PETG (Snow White).")


def test_a_card_made_with_no_read_of_the_heads_names_its_spools(swapped):
    p = swapped.at("15:00").tick("PRINTING", 0.99)
    p.sm.list_reads_fail = True
    p.during = lambda: setattr(p.sm, "list_reads_fail", False)
    p.tick("FINISHED", 1.0)
    assert p.card["spool_names"]["42"] == name("White") and p.card["spool_names"]["229"] == name("Snow White")


def test_the_row_of_a_spool_fcc_couldnt_read_has_its_name_and_color(unread):
    (row,) = unread.rest["spools"]
    assert (row["display"], row["color"]) == ("#42 Acme PETG (White)", "ffffff")


def test_a_refused_writes_line_and_row_name_the_spool_in_its_color(swapped):
    p = swapped
    p.spool(42)["filament"]["color_hex"] = "ff0000"
    p.sm.script("PATCH", "/api/v1/spool/42", (500, {"message": "nope"}))
    _finish(p)
    ((said, color),) = [(m, c) for _cat, m, c in p.log if "failed to auto-deduct" in m]
    assert "failed to auto-deduct from #42 Acme PETG (White): " in said and color == "ff0000"
    (row,) = p.rest["spools"]
    assert (row["display"], row["color"]) == ("#42 Acme PETG (White)", "ff0000")


def test_a_color_is_a_color_to_its_last_character():
    drawn = state.name_spools("#42", {"42": {"name": "Silk", "color": 'ff0000;"><b>'}})
    assert "<b>" not in drawn and "background-color:#888888;" in drawn


def test_a_held_spools_line_names_it(swapped):
    swapped.during = lambda: swapped.at("15:20").weigh(229, 930.0)
    _finish(swapped)
    assert line(swapped, "was weighed on Quick-Weigh").startswith(
        f"⚠️ {INDX}: #229 Acme PETG (Snow White) on RCOI-5 was weighed on Quick-Weigh at 15:20, after this print "
        "ended (at 15:00), so the scale already counted its 54.20 g")


def test_the_charges_lines_have_the_spools_color_and_never_its_names_markup(swapped):
    p = swapped
    for sid, color in ((42, "ff0000"), (229, "00ff00")):
        p.spool(sid)["filament"].update(name='Snow <b>"White"</b> & co', color_hex=color)
    p.at("13:21").weigh(42, 6.0)                 # so #42's line is the one that says it wasn't charged
    _finish(p)
    said = {c: m for _cat, m, c in p.log if "wasn't charged. It left" in m or "auto-deducted 54.2g" in m}
    assert set(said) == {"ff0000", "00ff00"}, p.log
    for m in said.values():
        assert "<" not in m and '&lt;' in m and "&amp; Co" in m, m


# --------------------------------------------------------------------------- #
# The lines of a card's Apply                                                 #
# --------------------------------------------------------------------------- #

def test_an_apply_of_a_record_that_ran_short(ran_out):
    """A change nobody answered, confirmed as filled in: #42's record had 20 g for its 30.08."""
    p = ran_out
    p.spool(42)["used_weight"] = 980.0
    p.spool(42)["filament"].update(name='Snow <b>"White"</b> & co', color_hex="ff0000")
    p.load(229)
    p.at("13:09").tick("PRINTING", 0.42)
    _finish(p)
    p.log.clear()
    assert confirm(JOB, rev=0, updates={r["sid"]: r["grams"] for r in p.card["spools"]})["status"] == "confirmed"
    ((said, color),) = [(m, c) for _cat, m, c in p.log if "cancel-deduct 20.00g from" in m]
    assert color == "ff0000" and "<" not in said and "&lt;B&gt;" in said, said
    assert "(#42 Acme PETG (Snow <B>\"White\"</B> & Co)'s record hit 0 g on RCOI-5)" in line(p, "to the spool(s) picked")


def test_the_spools_an_apply_never_read_are_named_from_the_card(swapped):
    p = swapped
    p.put(229, "CR-CT-2-R1")
    p.put(300, "RCOI-5")
    _finish(p)
    done = confirm(JOB, rev=0, set_ack={"4": 20.0}, charges=[
        {"row": 243, "sid": 243, "grams": 75.32}, {"row": 231, "sid": 231, "grams": 21.9},
        {"position": 4, "sid": 42, "grams": 20.0}])
    assert done["status"] == "confirmed", done
    assert ("RCOI-5, which had #42 Acme PETG (White), #229 Acme PETG (Snow White) and #300 Acme PETG (Red) — weigh"
            in line(p, "wasn't charged to any spool"))


def test_a_weighed_spool_an_apply_leaves_alone_is_named(swapped):
    """The uncharged-grams card, applied with the 0 g it filled in."""
    p = swapped
    p.during = lambda: p.at("15:20").weigh(229, 930.0)
    _finish(p)
    assert confirm(f"{JOB}#shortfall", rev=0, settle_held=True)["settled_held"] is True
    assert "left 54.20g of '/usb/BRACKET.BGC' uncharged on #229 Acme PETG (Snow White) (" in line(p, "uncharged on")


def test_a_weighed_row_an_apply_leaves_alone_is_named(swapped):
    """A cancelled print, #42 weighed after it came off: its row waits at 0 g."""
    p = swapped
    p.at("13:21").weigh(42, 7.7)
    p.at("14:00").tick("PRINTING", 0.70).tick("STOPPED", 0.70)
    done = confirm(JOB, rev=p.card.get("rev", 0), updates={
        r["sid"]: r["grams"] for r in p.card["spools"] if r["sid"] != 42})
    assert done["status"] == "confirmed", done
    assert "uncharged on #42 Acme PETG (White) (" in line(p, "uncharged on")


def test_a_card_kept_for_a_weighed_spool_names_it(swapped):
    """RCOI-7 was empty at the end, and the spool picked for it had 10 g."""
    p = swapped
    p.put(243, "CR-CT-2-R1")
    p.spool(300)["used_weight"] = 990.0
    p.during = lambda: p.at("15:20").weigh(229, 930.0)
    _finish(p)
    done = confirm(f"{JOB}#shortfall", rev=0, charges=[{"position": 6, "sid": 300, "grams": 75.32}])
    assert done.get("kept"), done
    assert "54.20g on #229 Acme PETG (Snow White), weighed after the print ended" in line(p, "still have no spool")


def test_a_spool_weighed_since_its_write_failed_is_named(swapped):
    p = swapped
    p.sm.script("PATCH", "/api/v1/spool/42", (500, {"message": "nope"}))
    _finish(p)
    p.spool(42)["used_weight"] = 970.0
    assert confirm(f"{JOB}#shortfall", rev=0, updates={"42": 30.08})["errors"]
    assert "Spool #42 Acme PETG (White)'s weight changed since the earlier attempt" in line(p, "since the earlier attempt")
