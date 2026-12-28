"""Group 72: the review card and the charge's lines name each spool, its swatch with it
(Derek, 2026-12-27: "we really should include the name and the swatch color as well instead
of just only referencing the spool id").

The server keeps the names on the card as it is made (`spool_names`), read once from the
spool list, so the badge's poll of the cards never reads Spoolman; a spool FCC can't read
stays a number. The page's half is test_card_spool_names_72_js.py. Whole prints, as in
test_print_change_deduct_72.py, and the cards' real Apply.
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import cancel_review_store  # noqa: E402
import print_deduct  # noqa: E402

from test_print_change_deduct_72 import (  # noqa: E402,F401
    INDX, JOB, _finish, _isolated, _shown, p, ran_out, swapped)


def name(words, color="ffffff"):
    return {"name": f"Acme PETG ({words})", "color": color, "color_direction": "longitudinal"}


def confirm(job, **body):
    r = app_module.app.test_client().post(
        "/api/cancel_deduct/confirm", json=dict(body, printer_name=INDX, job_id=str(job)))
    return r.get_json()


def line(p, words):
    (said,) = p.said(words)
    return _shown(said)


# --------------------------------------------------------------------------- #
# The card                                                                    #
# --------------------------------------------------------------------------- #

def test_a_card_keeps_the_name_and_colors_of_every_spool_it_speaks_of(swapped):
    p = swapped
    p.put(229, "CR-CT-2-R1")
    p.put(300, "RCOI-5")
    p.spool(243)["filament"]["multi_color_hexes"] = "000000,ff0000"
    p.spool(243)["filament"]["multi_color_direction"] = "coaxial"
    _finish(p)
    assert p.card["spool_names"] == {
        "42": name("White"), "229": name("Snow White"), "300": name("Red"), "231": name("Gray"),
        "243": dict(name("Black", "000000,ff0000"), color_direction="coaxial")}
    said = line(p, "still asks")
    assert "swapped during the print (#42 Acme PETG (White) to #229 Acme PETG (Snow White) at ~42%)" in said
    assert p.said("still asks")[0].count('class="fcc-log-swatch"') == 4


def test_an_archived_spool_is_named_too(swapped):
    p = swapped
    p.spool(42)["archived"] = True        # emptied and archived by hand since; not on the list
    p.spool(42)["used_weight"] = 1000.0
    p.sm.gets.clear()
    _finish(p)
    assert p.card["spool_names"]["42"] == name("White")


def test_a_spool_fcc_cant_read_keeps_its_number(swapped):
    p = swapped
    del p.sm.records["spool"][42]
    _finish(p)
    assert "42" not in p.card["spool_names"] and p.card["spool_names"]["229"] == name("Snow White")
    assert "(#42 to #229 Acme PETG (Snow White) at ~42%)" in line(p, "still asks")


def test_a_list_fcc_cant_read_costs_only_the_names(swapped):
    p = swapped
    p.during = lambda: setattr(p.sm, "list_reads_fail", True)     # after the print-end read
    p.figures = {}
    _finish(p)
    assert p.card is not None and "spool_names" not in p.card
    assert "(#42 to #229 at ~42%)" in line(p, "still asks")


def test_an_older_card_and_its_lines_read_as_they_did(p):
    """A card from before this release names no spool."""
    card = {"printer_name": INDX, "job_id": str(JOB), "filename": "f.bgcode", "progress": 1.0,
            "kind": "shortfall", "shortfall_of": "1", "rev": 0, "total_grams": 5.0, "spools": [],
            "unresolved_usage": {"4": 5.0}, "heads_at_end": [], "created": "x",
            "shortfall_causes": {"4": {"why": "weighed", "sid": 42, "toolhead": "RCOI-5", "known_order": True}}}
    cancel_review_store.add_pending(card)
    assert confirm(JOB, rev=0, settle_held=True)["settled_held"] is True
    assert line(p, "uncharged on") == (f"✔️ {INDX}: left 5.00g of 'f.bgcode' uncharged on #42 (job 1): weighed "
                                       "after the print ended, the scale counted it.")


# --------------------------------------------------------------------------- #
# The lines                                                                   #
# --------------------------------------------------------------------------- #

def test_the_uncharged_grams_line_names_its_spools(p):
    _finish(p.tick("PRINTING", 0.10))        # #42 has 37.8 g for a head that used 84.28
    assert p.rest["spool_names"]["42"] == name("White")
    assert "(#42 Acme PETG (White)'s record hit 0 g on RCOI-5)" in line(p, "wasn't deducted")


def test_a_spool_loaded_during_the_download_is_named(p):
    p.tick("PRINTING", 0.10)
    p.during = lambda: (p.put(243, "CR-CT-2-R1"), p.put(300, "RCOI-7"))
    _finish(p)
    assert line(p, "now holds") == (f"ℹ️ {INDX}: RCOI-7 now holds #300 Acme PETG (Red); FCC charged #243 Acme "
                                    "PETG (Black), which was on it when the print ended.")


def test_an_apply_names_what_it_charged_and_what_it_left(swapped):
    """The picks: the head's own spool short, and one the card never named, by its number."""
    p = swapped
    p.put(229, "CR-CT-2-R1")
    p.put(300, "RCOI-5")
    p.sm.add("spool", 77, location="", used_weight=990.0, initial_weight=1000.0, archived=False,
             filament=dict(p.spool(42)["filament"], id=977, name="Blue", color_hex="0000ff"))
    _finish(p)
    p.log.clear()
    done = confirm(JOB, set_ack={"4": 60.0}, charges=[
        {"row": 243, "sid": 243, "grams": 75.32}, {"row": 231, "sid": 231, "grams": 21.9},
        {"position": 4, "sid": 42, "grams": 20.0}, {"position": 4, "sid": 77, "grams": 40.0}])
    assert done["status"] == "confirmed", done
    assert line(p, "from #42") == (f"✔️ {INDX} RCOI-5: cancel-deduct 20.00g from #42 Acme PETG (White) (confirmed) "
                                   "[➔ 17.8g remaining]")
    assert line(p, "had only") == (f"⚠️ {INDX} RCOI-5: #77 Acme PETG (Blue) had only 10.0g left, so 30.00g of this "
                                   "print weren't charged to it — weigh the spools to true up.")
    left = line(p, "wasn't charged to any spool")
    assert "picked #42 Acme PETG (White) and #77 Acme PETG (Blue) (FCC saw #42 Acme PETG (White), " in left, left
    # The card for what #77 couldn't take names it too.
    assert p.rest["spool_names"]["77"] == name("Blue", "0000ff")


# --------------------------------------------------------------------------- #
# A spool FCC couldn't read at the charge                                     #
# --------------------------------------------------------------------------- #

@pytest.fixture
def unread(swapped, monkeypatch):
    """#42 answers for the plan and not at its charge a moment later."""
    p, real, seen = swapped, print_deduct._spool_read, []

    def _read(sid):
        seen.append(str(sid))
        return None if str(sid) == "42" and seen.count("42") == 2 else real(sid)
    monkeypatch.setattr(print_deduct, "_spool_read", _read)
    _finish(p)
    assert (p.used(42), p.used(229), len(p.rest["spools"])) == (962.2, 64.2, 1)
    p.log.clear()
    return p


def test_its_row_is_charged_once_by_the_cards_apply(unread):
    p = unread
    p.at("15:10")
    done = confirm(f"{JOB}#shortfall", rev=0, updates={"42": 30.08})
    assert done["status"] == "confirmed" and p.used(42) == 992.28, done
    assert line(p, "cancel-deduct").startswith(f"✔️ {INDX} RCOI-5: cancel-deduct 30.08g from #42 Acme PETG (White) ")
    assert p.rest is None


def test_its_row_waits_when_the_spool_was_weighed_since(unread):
    """The scale counted what it printed: charged on top, the print would be counted twice."""
    p = unread
    p.at("15:20").weigh(42, 7.7)
    p.at("15:30")
    done = confirm(f"{JOB}#shortfall", rev=0, updates={"42": 30.08})
    assert p.used(42) == 992.3 and done["held"][0]["sid"] == 42, done
    assert "#42 Acme PETG (White) on RCOI-5 was weighed on Quick-Weigh at 15:20" in line(p, "Nothing was charged")
