"""A review card applied in several steps: every gram of the print is charged, said or still asked about, once.

An Apply can leave a card waiting: a spool was weighed since, a write failed, a spool had too little left. What each step
charges, what it says in the Activity Log and what is still on a card add up to what the cards held before it. Grams that
went missing between two steps were said nowhere, and some were said twice (2026-12-28).
"""
from __future__ import annotations

import copy
import os
import random
import re
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import print_deduct  # noqa: E402
import weigh_stamps  # noqa: E402

from test_print_change_deduct_72 import INDX, JOB, _isolated, p  # noqa: E402,F401
from test_weighed_mid_print import _apply, _box, _end, _post, _shown, _waiting, printing  # noqa: E402,F401

MAIN, REST = str(JOB), f"{JOB}#shortfall"
LEFT, UNCHARGED = r": left (\d+\.\d+)g of ", r": (\d+\.\d+)g of .* wasn't charged to any spool"
STAYS = r"(\d+\.\d+)g of (?:the print|'.*') stay uncharged\.$"


def _said(p, words):
    """The grams the Activity Log's lines of this kind name, in order."""
    return [float(m.group(1)) for _c, line, _h in p.log for m in [re.search(words, _shown(line))] if m]


def _unread(monkeypatch, *sids, after=0):
    """Spoolman doesn't answer for these spools at an Apply (`after` so many reads), until the next call."""
    real, reads = getattr(print_deduct._spool_read, "real", print_deduct._spool_read), []

    def read(sid):
        if int(sid) in sids:
            reads.append(sid)
        return None if int(sid) in sids and len(reads) > after else real(sid)
    read.real, read.sids = real, sids
    monkeypatch.setattr(print_deduct, "_spool_read", read)


def _failing(monkeypatch, *sids):
    """Spoolman refuses the writes of these spools, until the next call."""
    real = getattr(print_deduct.spoolman_api.update_spool, "real", print_deduct.spoolman_api.update_spool)

    def write(sid, data, *a, **k):
        return False if int(sid) in sids else real(sid, data, *a, **k)
    write.real = real
    monkeypatch.setattr(print_deduct.spoolman_api, "update_spool", write)


def test_grams_taken_off_a_row_are_said_beside_the_card_for_the_rest(printing, monkeypatch):
    """#229's write failed, and the person clears its row: the new card for #42's 25.08 g hid that."""
    p = _waiting(printing, monkeypatch, "a write failed", 229, 243)
    out = _post(p.at("15:12"), typed={229: 0})
    assert (p.used(229), p.used(243), p.card) == (10.0, 175.32, None), out
    assert p.rest["unresolved_usage"] == {"4": 25.08} and _said(p, UNCHARGED) == [54.2]


def _uncharged_line(p):
    (line,) = [_shown(line) for _c, line, _h in p.log if "wasn't charged to any spool" in line]
    return line


@pytest.mark.parametrize("typed, words", [
    ({243: 0}, "75.32g of '/usb/BRACKET.BGC' wasn't charged to any spool: 75.32 g on T6 · RCOI-7 left off "
               "#243 Acme PETG (Black)'s row — weigh it to true up."),
    ({243: 0, 231: 0}, "97.22g of '/usb/BRACKET.BGC' wasn't charged to any spool: 75.32 g on T6 · RCOI-7 left off "
                       "#243 Acme PETG (Black)'s row; and 21.9 g more on T7 · RCOI-8 left off #231 Acme PETG (Gray)'s row "
                       "— weigh them to true up."),
    ({243: 0, 231: 30.0}, "67.22g of '/usb/BRACKET.BGC' wasn't charged to any spool: 75.32 g on T6 · RCOI-7 left off "
                          "#243 Acme PETG (Black)'s row; but 8.1 g more than the card showed were typed for "
                          "#231 Acme PETG (Gray)'s row on T7 · RCOI-8 — weigh them to true up."),
])
def test_a_row_cleared_at_a_second_apply_is_named(printing, monkeypatch, typed, words):
    """The line said "weigh the spools to true up" and named neither the toolhead nor the spool, though FCC knew both."""
    p = printing
    _end(p.at("14:50"), "STOPPED")
    _failing(monkeypatch, 243, 231)
    assert _post(p.at("15:10"))["errors"]
    _failing(monkeypatch)
    p.log.clear()
    _post(p.at("15:12"), typed=typed)
    assert p.card is None and _uncharged_line(p).endswith(words), _uncharged_line(p)


def test_what_a_spool_couldnt_take_at_a_write_that_failed_is_asked_about(printing, monkeypatch):
    printing.spool(229)["used_weight"] = 990.0
    p = _waiting(printing, monkeypatch, "a write failed", 229)
    assert [r["grams"] for r in p.card["spools"]] == [10.0]
    out = _post(p.at("15:12"))
    assert (p.used(229), p.card) == (1000.0, None), out
    assert p.rest["unresolved_usage"] == {"4": 69.28} and _said(p, UNCHARGED) == []       # #42's 25.08 g, and 44.2 g


@pytest.mark.parametrize("how", ["discarded", "applied", "typed down beside it"])
def test_what_a_write_that_fails_twice_leaves_is_carried_once(printing, monkeypatch, how):
    """#229 has 10 g left and its write fails. Its 54.2 g are typed in full again, and it fails again."""
    printing.spool(229)["used_weight"] = 990.0
    p = _waiting(printing, monkeypatch, "a write failed", 229, *([243] if "down" in how else []))
    _failing(monkeypatch, 229)
    assert _post(p.at("15:12"), typed={229: 54.2, 243: 65.32})["errors"]
    _failing(monkeypatch)
    if how == "discarded":
        app_module.app.test_client().post("/api/cancel_deduct/dismiss", json={"printer_name": INDX, "job_id": MAIN})
    else:
        _post(p.at("15:14"))
    assert (p.card, p.rest["unresolved_usage"]) == (None, {"4": 69.28})
    assert _said(p, UNCHARGED) == ([10.0] if "down" in how else [])


def test_a_rest_that_is_charged_in_full_is_carried_no_more(printing, monkeypatch):
    """#42's 25.08 g are typed for #229 and charged; #243 still waits. Discarded, the card asked for them again."""
    p = _waiting(printing, monkeypatch, "a write failed", 229, 243)
    _failing(monkeypatch, 243)
    assert _post(p.at("15:12"), typed={229: 79.28})["errors"] and p.used(229) == 89.28
    app_module.app.test_client().post("/api/cancel_deduct/dismiss", json={"printer_name": INDX, "job_id": MAIN})
    assert (p.card, p.rest) == (None, None)


def _finished_with_no_spool_on(p, *heads):
    """The print ends with these toolheads empty: their grams are on the uncharged-grams card."""
    p.at("14:50")
    for sid, loc in ((42, "RCOI-5"), (243, "RCOI-7")):
        if loc in heads:
            p.put(sid, "CR-CT-2-R1")
    _end(p, "FINISHED").log.clear()
    return p


def test_and_on_an_uncharged_grams_card_too(printing, monkeypatch):
    p = _finished_with_no_spool_on(printing, "RCOI-5")
    p.spool(229)["used_weight"] = 980.0
    _failing(monkeypatch, 229)
    assert _post(p.at("15:10"), {"4": {229: 84.28}})["errors"]
    _failing(monkeypatch)
    out = _post(p.at("15:12"))
    assert p.used(229) == 1000.0 and p.rest["unresolved_usage"] == {"4": 64.28}, out


def test_a_card_that_settles_says_what_an_earlier_apply_left(printing):
    """RCOI-5's line is charged; then 40 g of RCOI-7's are typed for #243, which waits as weighed after the print. Left at
    0 g, the card settles."""
    p = _finished_with_no_spool_on(printing, "RCOI-5", "RCOI-7")
    p.at("15:05").weigh(243, 824.68)
    assert _post(p.at("15:10"), {"4": {229: 84.28}})["kept"]
    assert _post(p.at("15:12"), {"6": {243: 40.0}})["held"]
    out = _apply(p.at("15:14"))
    assert out["settled_held"] and p.rest is None and p.used(243) == 175.32, out
    assert (_said(p, LEFT), _said(p, UNCHARGED)) == ([40.0], [35.32])


def test_grams_of_a_line_picked_a_second_time_are_said_once(printing):
    """#42 took 5 g of RCOI-5's line. The rest is picked for #300, weighed after the print, and left at 0 g."""
    p = _finished_with_no_spool_on(printing, "RCOI-5", "RCOI-7")
    p.at("15:05").weigh(300, 990.0)
    p.spool(42)["used_weight"] = 995.0
    print_deduct.weigh_stamps.note_charge(42, 895.0)                # another print's, so its Apply asks nothing
    assert _post(p.at("15:10"), {"4": {42: 84.28}})["kept"]
    assert _post(p.at("15:12"), {"4": {300: 79.28}})["held"]
    p.log.clear()
    out = app_module.app.test_client().post("/api/cancel_deduct/confirm", json={
        "printer_name": INDX, "job_id": REST, "rev": p.rest["rev"], "set_totals": p.rest["unresolved_usage"], "settle_held": True,
        "charges": [{"row": None, "sid": 229, "position": 6, "grams": 75.32}]}).get_json()
    assert p.rest is None and p.used(229) == 85.32, out
    assert (_said(p, LEFT), _said(p, UNCHARGED)) == ([79.28], [])


def test_grams_of_a_row_sent_to_another_spool_are_said_once(printing, monkeypatch):
    p = _end(printing, "STOPPED")
    _failing(monkeypatch, 243)
    assert _post(p.at("15:10"))["errors"]
    _failing(monkeypatch)
    p.at("15:11").weigh(300, 990.0)
    sent = {"printer_name": INDX, "job_id": MAIN, "rev": p.card.get("rev", 0),
            "charges": [{"row": 243, "sid": 300, "position": 6, "grams": 75.32}]}
    assert app_module.app.test_client().post("/api/cancel_deduct/confirm", json=sent).get_json()["held"]
    p.log.clear()
    out = _apply(p.at("15:14"))
    assert (p.card, p.rest, p.used(300)) == (None, None, 10.0), out
    assert (_said(p, LEFT), _said(p, UNCHARGED)) == ([75.32], [])


# -- grams typed on a row that waits -----------------------------------------
WAITS = pytest.mark.parametrize("why", ["held", "a write failed"])


def _again(p, monkeypatch, why, sid, clock, typed):
    """`typed` for a row (or {spool: grams}), at an Apply that leaves it waiting: weighed once more, or its write fails."""
    if why == "held":
        p.at(clock.replace(":1", ":0", 1) if clock == "15:10" else clock).weigh(sid, 1000.0 - p.used(sid) - 1.0)
    else:
        _failing(monkeypatch, sid)
    assert _post(p.at(clock), typed=typed if isinstance(typed, dict) else {sid: typed})["errors"]
    _failing(monkeypatch)
    p.log.clear()
    return p


def _first(p, monkeypatch, why, typed):
    """The first Apply of a cancelled print's card, with `typed` for #229, which waits. #42 had 5 g of its 30.08 left."""
    p.spool(42)["used_weight"] = 995.0
    p.at("13:06").tick("PAUSED", 0.42).at("13:08").swap(229)
    _end(p.at("13:14").tick("PRINTING", 0.42), "STOPPED")
    return _again(p, monkeypatch, why, 229, "15:10", typed)


@WAITS
@pytest.mark.parametrize("first, then, rest, said", [
    (44.2, 44.2, 25.08, []), (44.2, 54.2, 25.08, []), (44.2, 79.28, None, []), (44.2, 40.0, 25.08, [4.2]),
    (64.2, 64.2, 25.08, []), (64.2, 54.2, 25.08, []), (64.2, 40.0, 25.08, [14.2])])
def test_a_figure_typed_back_is_no_other_spools_grams(printing, monkeypatch, why, first, then, rest, said):
    """The card had 54.2 g for #229. Typed lower on the first Apply and back on the next, 10 g of #42's 25.08 g were on no
    card any more, and in no line."""
    p = _first(printing, monkeypatch, why, first)
    had = p.used(229)
    out = _post(p.at("15:14"), typed={229: then})
    assert (p.used(229), p.card) == (round(had + then, 2), None), out
    assert (p.rest or {}).get("unresolved_usage") == (rest and {"4": rest}), out
    assert _said(p, LEFT) + _said(p, UNCHARGED) == said


@WAITS
@pytest.mark.parametrize("then, rest, said", [(54.2, 25.08, []), (44.2, 25.08, [10.0]), (79.28, None, []), (30.0, 25.08, [24.2])])
def test_and_one_typed_lower_later(printing, monkeypatch, why, then, rest, said):
    """The line said that 10 g weren't charged to any spool, too."""
    p = _again(_waiting(printing, monkeypatch, why, 229), monkeypatch, why, 229, "15:12", 44.2)
    had = p.used(229)
    out = _post(p.at("15:14"), typed={229: then})
    assert (p.used(229), p.card) == (round(had + then, 2), None), out
    assert (p.rest or {}).get("unresolved_usage") == (rest and {"4": rest}), out
    assert _said(p, LEFT) + _said(p, UNCHARGED) == said


def _two_dry(p):
    """Two toolheads changed at one stop: #42 had 5 g left on RCOI-5 and #231 4 g on RCOI-8, for the parts they printed."""
    p.spool(42)["used_weight"] = 995.0
    p.spool(231)["used_weight"] = 996.0
    p.at("13:06").tick("PAUSED", 0.42).at("13:08").swap(229)
    p.swap(300, pos=7)
    return _end(p.at("13:14").tick("PRINTING", 0.42), "STOPPED")


def test_grams_typed_for_a_spool_that_fails_twice_are_its_own_toolheads(printing, monkeypatch):
    """RCOI-8's rest is typed for #300, which waits once more and is charged as the card shows it. The new card asked for
    5.2 g of RCOI-8, all charged, and for too little of RCOI-5."""
    p = _two_dry(printing)
    had = p.used(300)
    _failing(monkeypatch, 300)
    assert _post(p.at("15:10"))["errors"]
    own, rest = p.card["spools"][0]["grams"], p.card["left_by_head"]["7"]["grams"]
    assert _post(p.at("15:12"), typed={300: round(own + rest, 2)})["errors"]
    _failing(monkeypatch)
    out = _post(p.at("15:14"))
    assert p.used(300) == round(had + own + rest, 2) and p.rest["unresolved_usage"] == {"4": 25.08}, out


@pytest.mark.parametrize("why", ["a line left", "every toolhead empty"])
def test_a_line_typed_lower_for_a_spool_that_waits_and_then_in_full(printing, monkeypatch, why):
    p = printing
    p.spool(42)["used_weight"] = 995.0
    print_deduct.weigh_stamps.note_charge(42, 895.0)                # another print's, so its Apply asks nothing
    p.at("14:50").put(243, "CR-CT-2-R1")
    picks = {"6": {243: 65.32}}
    if why != "a line left":
        p.put(42, "CR-CT-2-R1")
        p.put(231, "CR-CT-2-R1")
        picks.update({"4": {42: 84.28}, "7": {231: 21.9}})
    _end(p, "STOPPED")
    _failing(monkeypatch, 243)
    assert _post(p.at("15:10"), picks)["errors"]
    _failing(monkeypatch)
    p.log.clear()
    out = _post(p.at("15:12"), typed={243: 75.32})
    assert (p.used(243), p.card) == (175.32, None) and p.rest["unresolved_usage"] == {"4": 79.28}, out
    assert _said(p, UNCHARGED) == []


def test_a_row_typed_higher_and_left_at_0_g_has_the_rest_too(printing, monkeypatch):
    """The person said that #229 printed #42's 25.08 g as well. It was weighed after the print: the scale has them all."""
    p = _again(_waiting(printing, monkeypatch, "held", 229), monkeypatch, "held", 229, "15:12", 79.28)
    out = _apply(p.at("15:14"))
    assert (p.card, p.rest, _said(p, LEFT), _said(p, UNCHARGED)) == (None, None, [79.28], []), out


@pytest.mark.parametrize("typed, rest", [(54.2, 35.08), (20.0, 25.08)])
def test_a_write_that_landed_late_took_what_it_was_for(printing, monkeypatch, typed, rest):
    """#229's 44.2 g were written after all. The 54.2 g typed then are 10 g more that nobody was charged; of 20 g, none are
    left off its row."""
    p = _first(printing, monkeypatch, "a write failed", 44.2)
    p.spool(229)["used_weight"] = 54.2
    out = _post(p.at("15:14"), typed={229: typed})
    assert (p.used(229), p.card, _said(p, UNCHARGED)) == (54.2, None, []) and p.rest["unresolved_usage"] == {"4": rest}, out


def test_a_line_typed_higher_has_the_rest_of_another(printing, monkeypatch):
    p = printing
    p.at("14:50").put(243, "CR-CT-2-R1")
    p.spool(42)["used_weight"] = 940.0
    _end(p, "STOPPED")
    _failing(monkeypatch, 231)
    assert _post(p.at("15:10"))["errors"] and p.card["left_by_head"]["4"]["grams"] == 24.28
    _failing(monkeypatch)
    out = _post(p.at("15:12"), {"6": {243: 99.6}})
    assert (p.used(243), p.used(231), p.card, p.rest) == (199.6, 121.9, None, None), out


@pytest.mark.parametrize("typed", [75.32, 100.0])
@pytest.mark.parametrize("later", [False, True], ids=["the first Apply", "a later one"])
def test_what_a_spool_picked_for_two_toolheads_couldnt_take_stays_on_each(printing, later, typed):
    """#300 has 60 g: RCOI-5's 84.28 g are typed first, so 24.28 g of them are left, and all that is typed for RCOI-7, which
    used 75.32 g."""
    p = _finished_with_no_spool_on(printing, "RCOI-5", "RCOI-7")
    p.spool(300)["used_weight"] = 940.0
    if later:
        p.spool(42)["used_weight"] = 1000.0
        print_deduct.weigh_stamps.note_charge(42, 900.0)            # another print's, so its Apply asks nothing
        assert _post(p.at("15:08"), {"4": {42: 84.28}})["kept"] and p.rest["unresolved_usage"] == {"4": 84.28, "6": 75.32}
    out = _post(p.at("15:10"), {"4": {300: 84.28}, "6": {300: typed}})
    assert p.rest["unresolved_usage"] == {"4": 24.28, "6": typed} and out["shortfall_g"] == round(24.28 + typed, 2), out
    causes = p.rest["shortfall_causes"]
    assert [(line, causes[line]["sid"], causes[line]["toolhead"]) for line in sorted(causes)] == [
        ("4", 300, "RCOI-5"), ("6", 300, "RCOI-7")]


def _uncharged_card_that_waits(p, monkeypatch):
    """RCOI-5's 84.28 g are picked for #229, which has 20 g left, and its write fails: a row of 20 g, and a line of 64.28 g."""
    p = _finished_with_no_spool_on(p, "RCOI-5")
    p.spool(229)["used_weight"] = 980.0
    _failing(monkeypatch, 229)
    assert _post(p.at("15:10"), {"4": {229: 84.28}})["errors"] and p.rest["unresolved_usage"] == {"4": 64.28}
    return p


def test_a_toolheads_line_typed_on_its_row_is_asked_once_when_the_write_fails(printing, monkeypatch):
    p = _uncharged_card_that_waits(printing, monkeypatch)
    out = _post(p.at("15:12"), typed={229: 84.28})
    assert out["errors"] and p.rest["unresolved_usage"] == {"4": 64.28}
    assert p.rest["shortfall_causes"]["4"]["why"] == "too_little"       # its record didn't hit 0 g: it has 20 g


def test_a_toolheads_line_typed_on_its_row_is_charged_with_it(printing, monkeypatch):
    """#229's record was corrected meanwhile, and has room for all of it."""
    p = _uncharged_card_that_waits(printing, monkeypatch)
    _failing(monkeypatch)
    p.spool(229)["used_weight"] = 500.0
    for clock in ("15:12", "15:14"):        # the first says that its weight changed since that write
        out = _post(p.at(clock), typed={229: 84.28})
    assert (p.used(229), p.rest) == (584.28, None), out


# -- a toolhead's grams on two spools, and a spool the scale has a part of ---
def _two_on_one(p):
    """A cancelled print's card: #42's 30.08 g and #229's 54.2 g on RCOI-5. RCOI-7's spool had 4 g left for its 75.32."""
    p.spool(243)["used_weight"] = 996.0
    p.at("13:06").tick("PAUSED", 0.42).at("13:08").swap(229)
    return _end(p.at("13:14").tick("PRINTING", 0.42), "STOPPED")


@WAITS
def test_grams_typed_for_the_other_spool_of_a_toolhead_are_that_toolheads(printing, monkeypatch, why):
    """#42 is charged 20 g while #229 waits, and its other 10.08 g are typed for #229 then. They came off what the new card
    asks for RCOI-7."""
    p = _again(_two_on_one(printing), monkeypatch, why, 229, "15:10", {42: 20.0})
    had = p.used(229)
    out = _post(p.at("15:14"), typed={229: 64.28})
    assert (p.used(229), p.card) == (round(had + 64.28, 2), None) and p.rest["unresolved_usage"] == {"6": 71.32}, out
    assert _said(p, LEFT) + _said(p, UNCHARGED) == []


@pytest.mark.parametrize("typed", [{42: 20.0, 229: 64.28}, {42: 40.08, 229: 44.2}])
def test_and_when_both_waited(printing, monkeypatch, typed):
    p = _two_on_one(printing)
    _failing(monkeypatch, 42, 229)
    assert _post(p.at("15:10"))["errors"]
    _failing(monkeypatch)
    p.log.clear()
    had = {sid: p.used(sid) for sid in typed}
    p.spool(42)["used_weight"] = had[42]
    out = _post(p.at("15:12"), typed=typed)
    assert p.rest["unresolved_usage"] == {"6": 71.32} and _said(p, UNCHARGED) == [], out


def test_a_figure_put_right_on_a_toolhead_with_two_spools_leaves_nothing(printing, monkeypatch):
    """RCOI-5's 84.28 g are typed as 101.14 for #229, whose write fails. Put right, all of them are charged, and the log
    said that 16.86 g weren't."""
    p = printing
    p.at("13:06").tick("PAUSED", 0.42).at("13:08").swap(229, answer="not_sure")
    p.at("13:14").tick("PRINTING", 0.42).at("14:50").put(229, "CR-CT-2-R1")
    _end(p, "FINISHED")
    _failing(monkeypatch, 229)
    assert _post(p.at("15:10"), {"4": {229: 101.14}})["errors"]
    _failing(monkeypatch)
    p.log.clear()
    out = _post(p.at("15:12"), typed={229: 84.28})
    assert (p.used(229), p.card, p.rest, _said(p, UNCHARGED)) == (94.28, None, None, []), out


def test_what_the_picks_of_a_toolhead_leave_is_in_the_ask(printing, monkeypatch):
    """Of RCOI-5's 84.28 g (the print's 181.5) 40 are typed for #42 and 34.28 for #229, whose write fails. The other 10 are
    in the ask already: typed for #229 at last, they are asked for no second time."""
    p = printing
    p.at("13:06").tick("PAUSED", 0.42).at("13:08").swap(229, answer="not_sure")
    p.at("13:14").tick("PRINTING", 0.42).at("14:50").put(229, "CR-CT-2-R1")
    _end(p, "FINISHED")
    _failing(monkeypatch, 229)
    assert _post(p.at("15:10"), {"4": {42: 40.0, 229: 34.28}})["errors"]
    assert (p.card["requested_total"], p.card["unplaced"], p.card["typed_off"]) == (181.5, {"4": 10.0}, {})
    _failing(monkeypatch)
    out = _post(p.at("15:12"), typed={229: 44.28})
    assert (p.used(42), p.used(229), p.card, p.rest, _said(p, UNCHARGED)) == (140.0, 54.28, None, None, []), out


@pytest.mark.parametrize("to, typed", [(231, 12.7), (300, 12.7), (231, 8.0)])
def test_what_the_scale_had_of_a_row_is_said_when_the_rest_is_charged(printing, to, typed):
    """#231 was weighed at a pause: its card fills in the 12.7 g it printed after that. The log had the charge alone, with no
    word of the other 9.2. (Typed lower than the card shows, the rest of those is the person's own figure.)"""
    p = printing
    p.at("13:06").tick("PAUSED", 0.42).at("13:08").weigh(231, 800.0)
    _end(p.at("13:14").tick("PRINTING", 0.42), "STOPPED").log.clear()
    had = p.used(to)
    out = app_module.app.test_client().post("/api/cancel_deduct/confirm", json={
        "printer_name": INDX, "job_id": MAIN, "rev": p.card.get("rev", 0), "charges": [
            {"row": r["sid"], "sid": r["sid"], "grams": r["grams"]} for r in p.card["spools"] if r["sid"] != 231]
        + [{"row": 231, "sid": to, "grams": typed}]}).get_json()
    assert (p.used(to), p.card, p.rest) == (round(had + typed, 2), None, None), out
    assert (_said(p, LEFT), _said(p, UNCHARGED), out["left_in_shortfall_g"], out["shortfall_g"]) == ([9.2], [], 9.2, 9.2)
    assert "uncharged on #231 Acme PETG (Gray)" in _shown(p.log[-1][1])
    assert _shown(p.log[-1][1]).endswith("the scale counted what it had printed when it was weighed.")


def test_and_at_once_when_that_row_waits_on_another_spool(printing, monkeypatch):
    """Sent to #300, whose write fails: the 9.2 g are #231's, said then, and nothing about #300's own weight."""
    p = printing
    p.at("13:06").tick("PAUSED", 0.42).at("13:08").weigh(231, 800.0)
    _end(p.at("13:14").tick("PRINTING", 0.42), "STOPPED").log.clear()
    _failing(monkeypatch, 300)
    out = app_module.app.test_client().post("/api/cancel_deduct/confirm", json={
        "printer_name": INDX, "job_id": MAIN, "rev": p.card.get("rev", 0), "charges": [
            {"row": r["sid"], "sid": 300 if r["sid"] == 231 else r["sid"], "grams": r["prefill"] if r["sid"] == 231 else r["grams"]}
            for r in p.card["spools"]]}).get_json()
    assert out["errors"] and _said(p, LEFT) == [9.2], out
    assert any("uncharged on #231 Acme PETG (Gray)" in _shown(line) for _c, line, _h in p.log)
    assert [(r["sid"], r["own_g"], r.get("taken_off")) for r in p.card["spools"]] == [(300, 12.7, None)]
    _failing(monkeypatch)
    p.log.clear()
    had, out = p.used(300), _post(p.at("15:12"))
    assert (p.used(300), p.card, p.rest) == (round(had + 12.7, 2), None, None), out
    assert (_said(p, LEFT), _said(p, UNCHARGED)) == ([], [])


# -- what a card that waits shows --------------------------------------------
@WAITS
def test_a_row_that_waits_shows_what_its_spool_has_now(printing, monkeypatch, why):
    """#243 is weighed again at 870 g, or 20 g are typed for it and its write fails. The card drawn again still said that it had
    900 g, and that Apply would leave it 824.7."""
    p = _end(printing.at("13:06").tick("PRINTING", 0.42), "STOPPED")
    assert [(r["remaining_before"], r["remaining_after"]) for r in p.card["spools"] if r["sid"] == 243] == [(900.0, 824.7)]
    if why == "held":
        p.at("15:05").weigh(243, 870.0)
    else:
        _failing(monkeypatch, 243)
    assert _post(p.at("15:10"), typed={243: 20.0})["errors"]
    has = 870.0 if why == "held" else 900.0
    assert [(r["remaining_before"], r["remaining_after"]) for r in p.card["spools"]] == [(has, has - 20.0)]


@WAITS
def test_a_row_that_waits_for_a_spool_of_unknown_size(printing, monkeypatch, why):
    p = printing
    p.spool(243).update(initial_weight=None, filament=dict(p.spool(243)["filament"], weight=None))
    _end(p.at("13:06").tick("PRINTING", 0.42), "STOPPED")
    if why == "held":
        p.at("15:05").spool(243)["used_weight"] = 130.0
        weigh_stamps.note(243, "Quick-Weigh", scale=True, left=None)
    else:
        _failing(monkeypatch, 243)
    assert _post(p.at("15:10"), typed={243: 20.0})["errors"]
    assert [(r["remaining_before"], r["remaining_after"], r["grams"]) for r in p.card["spools"]] == [(None, None, 20.0)]


# -- what a Discard leaves ---------------------------------------------------
def _discard(p, job=MAIN):
    return app_module.app.test_client().post("/api/cancel_deduct/dismiss", json={
        "printer_name": INDX, "job_id": job}).get_json()


def test_a_spool_that_has_filament_left_isnt_said_to_have_hit_0_g(printing, monkeypatch):
    """#229 had 10 g for its 54.2 g and its write failed. Discarded, the new card said that its record hit 0 g."""
    printing.spool(229)["used_weight"] = 990.0
    p = _waiting(printing, monkeypatch, "a write failed", 229)
    _discard(p.at("15:12"))
    cause = p.rest["shortfall_causes"]["4"]
    assert p.rest["unresolved_usage"] == {"4": 69.28} and (cause["why"], cause["sid"], cause.get("sids")) == ("ran_out", 42, None)


def test_and_with_no_other_spool_on_that_toolhead(printing, monkeypatch):
    p = printing
    p.spool(243)["used_weight"] = 990.0
    _end(p.at("13:06").tick("PRINTING", 0.42), "STOPPED")
    _failing(monkeypatch, 243)
    assert _post(p.at("15:10"))["errors"]
    p.log.clear()
    _discard(p.at("15:12"))
    assert p.rest["unresolved_usage"] == {"6": 65.32} and p.rest["shortfall_causes"]["6"]["why"] == "too_little"
    assert "'s record had too little left on RCOI-7) — pick another" in _shown(p.log[-1][1])


@pytest.mark.parametrize("left", ["of a toolhead's spools", "off a row", "a line"])
def test_a_discard_says_all_that_stays_uncharged(printing, monkeypatch, left):
    """What an earlier Apply left is on no line of the card any more, and the log said nothing of it."""
    p = printing
    if left == "of a toolhead's spools":                # 10 of RCOI-5's 84.28 g, and #229's 34.28, whose write failed
        p.at("13:06").tick("PAUSED", 0.42).at("13:08").swap(229, answer="not_sure")
        p.at("13:14").tick("PRINTING", 0.42).at("14:50").put(229, "CR-CT-2-R1")
        _end(p, "FINISHED")
        _failing(monkeypatch, 229)
        assert _post(p.at("15:10"), {"4": {42: 40.0, 229: 34.28}})["errors"]
        charged, uncharged = 137.22, 44.28
    elif left == "off a row":                           # #231's 21.9 g at the second Apply, and #243's 75.32
        _end(p.at("13:06").tick("PRINTING", 0.42), "STOPPED")
        _failing(monkeypatch, 243, 231)
        assert _post(p.at("15:10"))["errors"]
        _failing(monkeypatch, 243)
        assert _post(p.at("15:12"), typed={231: 0})["errors"]
        charged, uncharged = 84.28, 97.22
    else:                                               # every toolhead empty at the end: RCOI-8's 21.9 g, #243's 75.32
        p.at("14:50")
        for sid in (42, 243, 231):
            p.put(sid, "CR-CT-2-R1")
        _end(p, "STOPPED")
        _failing(monkeypatch, 243)
        assert _post(p.at("15:10"), {"4": {42: 84.28}, "6": {243: 75.32}})["errors"]
        charged, uncharged = 84.28, 97.22
    _failing(monkeypatch)
    p.log.clear()
    _discard(p.at("15:14"))
    assert (p.card, p.rest, len(p.log)) == (None, None, 1)
    assert _shown(p.log[0][1]).endswith(f"An earlier Apply had charged {charged:.2f}g; {uncharged:.2f}g of the print stay uncharged.")


@pytest.mark.parametrize("card", ["the print's", "uncharged grams", "a line of those"])
def test_a_discard_names_what_waits_whatever_was_typed_over_beside_it(printing, monkeypatch, card):
    """#243's 75.32 g wait on the card, and more than the card showed was charged beside them: it said that 0.00 g stay
    uncharged, or 37.22 g."""
    p = printing.at("14:50")
    if card == "the print's":
        _end(p, "STOPPED")
        _failing(monkeypatch, 243, 231)
        assert _post(p.at("15:10"))["errors"]
        typed = {231: 60.0}                             # for its 21.9 g
    else:
        for sid in (42, 243):
            p.put(sid, "CR-CT-2-R1")
        _end(p, "FINISHED")
        _failing(monkeypatch, 229, 243)
        picks = {"4": {229: 84.28}, "6": {243: 75.32}}
        assert _post(p.at("15:10"), {k: v for k, v in picks.items() if k == "6" or card == "uncharged grams"})["errors"]
        typed = {229: 170.0}                            # for RCOI-5's 84.28 g
    _failing(monkeypatch, 243)
    lines, typed = ({"4": typed}, None) if card == "a line of those" else (None, typed)
    assert _post(p.at("15:12"), lines, typed=typed)["errors"]
    (left,), job = (p.card or p.rest)["spools"], (p.card or p.rest)["job_id"]
    assert (left["sid"], left["grams"]) == (243, 75.32)
    p.log.clear()
    _discard(p.at("15:14"), job)
    assert _said(p, STAYS) == [75.32], _shown(p.log[-1][1])


@pytest.mark.parametrize("then, said", [("discarded", STAYS), ("left at 0 g", LEFT)])
def test_a_discard_says_all_that_the_card_shows_of_a_weighed_spool(printing, monkeypatch, then, said):
    """#243's line shows its 75.32 g, as it was weighed while it printed. 20 were typed for it, and FCC couldn't read it. The
    Discard said that 20 g stay uncharged, and an Apply that left it at 0 g said 75.32."""
    p = printing
    p.at("13:06").tick("PRINTING", 0.42).at("13:30").weigh(243, 850.0)
    _end(p.at("13:31").tick("PRINTING", 0.45), "STOPPED")
    _unread(monkeypatch, 243)
    assert _post(p.at("15:06"), typed={243: 20.0})["errors"]
    (row,) = p.card["spools"]
    assert (row["grams"], _own(row), _box(row)) == (75.32, 20.0, 20.0), row
    _unread(monkeypatch)
    p.log.clear()
    _discard(p.at("15:08")) if then == "discarded" else _post(p.at("15:08"), typed={243: 0})
    assert (p.card, _said(p, said)) == (None, [75.32]), [_shown(m) for _c, m, _h in p.log]


@pytest.mark.parametrize("then", ["discarded", "left at 0 g"])
@pytest.mark.parametrize("first", [20.0, None], ids=["typed lower first", "as filled in first"])
def test_and_what_was_left_off_the_other_spool_of_that_toolhead(printing, monkeypatch, first, then):
    """RCOI-5's 84.28 g are #42's 30.08 and #229's 54.2, #229 weighed as it printed. #42's were typed 10 at a second Apply. With
    #229 typed lower at the first, the 20.08 g left off #42 went for grams of #229's: they were said nowhere."""
    p = printing
    p.at("13:06").tick("PAUSED", 0.42).at("13:08").swap(229)
    p.at("13:14").tick("PRINTING", 0.42).at("13:30").weigh(229, 950.0)
    _end(p.at("13:31").tick("PRINTING", 0.45), "STOPPED")
    _failing(monkeypatch, 42)
    _unread(monkeypatch, 229)
    assert len(_post(p.at("15:06"), typed={229: first} if first else None)["errors"]) == 2
    _failing(monkeypatch)
    assert _post(p.at("15:08"), typed={42: 10.0})["errors"]
    _unread(monkeypatch)
    p.log.clear()
    _discard(p.at("15:10")) if then == "discarded" else _post(p.at("15:10"), typed={229: 0})
    said = [_shown(m) for _c, m, _h in p.log]
    assert (p.card, p.rest) == (None, None), said
    assert _said(p, STAYS) == [74.28] if then == "discarded" else (_said(p, LEFT), _said(p, UNCHARGED)) == ([54.2], [20.08]), said


def _weighed_beside(p):
    """#42 came off RCOI-5 at 42% and was weighed: its row is filled in with 0 g. RCOI-8 is empty at the end."""
    p.at("13:06").tick("PAUSED", 0.42).at("13:08").put(42, "CR-CT-2-R1")
    p.put(229, "RCOI-5")
    p.at("13:10").weigh(42, 800.0)
    p.at("13:14").tick("PRINTING", 0.42).at("14:50").put(231, "CR-CT-2-R1")
    _end(p, "STOPPED").log.clear()
    assert [(r["sid"], r.get("prefill")) for r in p.card["spools"]][0] == (42, 0.0) and set(p.card["unresolved_usage"]) == {"7"}
    return p


@pytest.mark.parametrize("to", [229, 42, 300])
@pytest.mark.parametrize("then", ["applied", "discarded"])
def test_a_weighed_row_at_0_g_hides_no_line_when_its_spool_takes_another_row(printing, monkeypatch, then, to):
    """#229's 54.2 g were #42's after all. #42's own 30.08 g, which the scale has, counted as asked for, so the line
    about RCOI-8's 21.9 g was never written."""
    p = _weighed_beside(printing)
    _failing(monkeypatch, *([243] if then == "discarded" else []))
    out = app_module.app.test_client().post("/api/cancel_deduct/confirm", json={
        "printer_name": INDX, "job_id": MAIN, "rev": p.card.get("rev", 0), "set_ack": {},
        "charges": [{"row": 229, "sid": to, "grams": 54.2}, {"row": 243, "sid": 243, "grams": 75.32}]}).get_json()
    assert _said(p, LEFT) == [30.08], out
    if then == "applied":
        assert _said(p, UNCHARGED) == [21.9]
    else:
        _discard(p.at("15:14"))
        assert _said(p, STAYS) == [97.22]


def test_a_discard_of_a_review_that_charged_nothing_is_the_end_of_it(printing, monkeypatch):
    """#231 had 4 g left of the grams typed for it, and no write worked. The Discard opened a card for the rest of them:
    "FCC charged what it could for this print"."""
    p = printing
    p.spool(231)["used_weight"] = 996.0
    _end(p.at("13:06").tick("PRINTING", 0.42), "STOPPED")
    _failing(monkeypatch, *SPOOLS)
    assert _post(p.at("15:10"))["errors"] and p.card["left_by_head"]["7"]["grams"] > 1
    _discard(p.at("15:12"))
    assert (p.card, p.rest) == (None, None)
    assert _shown(p.log[-1][1]).endswith("no weight deducted."), p.log[-2:]


@pytest.mark.parametrize("why, grams, fill, typed, own, left, uncharged", [
    ("not read", 20.0, None, None, 20.0, [], []),               # a first Apply asks for what is typed, no more
    ("changed since a write that failed", 20.0, 20.0, None, 75.32, [55.32], []),        # held: that is its fill-in now
    # Only the box has the typed figure: the card speaks of the 75.32 g it holds, which the scale has, or a write that may
    # have landed.
    ("weighed, and then not read", 75.32, 0.0, 20.0, 75.32, [55.32], []),
    ("a write that failed, and then not read", 75.32, None, 20.0, 75.32, [], [55.32]),
])
def test_a_figure_typed_for_a_spool_that_waits_is_still_in_its_box(printing, monkeypatch, why, grams, fill, typed, own,
                                                                   left, uncharged):
    """20 g were typed for #243, and FCC charged nothing for now. Its box showed the card's 75.32 g again, and the next
    Apply charged those."""
    p = printing
    _end(p.at("13:06").tick("PRINTING", 0.42), "STOPPED")
    if "write that failed" in why:
        _failing(monkeypatch, 243)
    elif why.startswith("weighed"):
        p.at("15:05").weigh(243, 800.0)
    if why != "not read":
        assert _post(p.at("15:10"))["errors"]
        _failing(monkeypatch)
    if why.startswith("changed"):
        p.at("15:11").spool(243)["used_weight"] = 130.0
    else:
        _unread(monkeypatch, 243)
    had = p.used(243)
    for clock in ("15:12", "15:13"):        # a second time as the card draws it
        assert _post(p.at(clock), typed={243: 20.0} if clock == "15:12" else None)["errors"] and p.used(243) == had
        (row,) = p.card["spools"]
        assert (_box(row), row["grams"], row.get("prefill"), row.get("typed_g"), _own(row)) == (
            20.0, grams, fill, typed, own), row
        assert row["remaining_after"] == row["remaining_before"] - 20.0
        assert (row.get("attempt_used_after") == 175.32) == why.startswith("a write")
        _unread(monkeypatch, 243)
    _unread(monkeypatch)
    p.log.clear()
    _post(p.at("15:14"))
    # What is left of a row whose weight changed after the print ended is left there on purpose, and said so.
    assert (p.used(243), p.card, _said(p, UNCHARGED), _said(p, LEFT)) == (had + 20.0, None, uncharged, left)


def test_a_spool_not_read_as_it_is_written_to_keeps_the_grams_of_its_last_try(printing, monkeypatch):
    """The same, with the spools sent as picks: read once, and then not. The write that may have landed was for 20 g."""
    p = printing
    _end(p.at("13:06").tick("PRINTING", 0.42), "STOPPED")
    _failing(monkeypatch, 243)
    assert _post(p.at("15:10"))["errors"] and _post(p.at("15:11"), typed={243: 20.0})["errors"]
    _failing(monkeypatch)
    _unread(monkeypatch, 243, after=1)
    assert app_module.app.test_client().post("/api/cancel_deduct/confirm", json={
        "printer_name": INDX, "job_id": MAIN, "rev": p.card.get("rev", 0), "set_ack": {},
        "charges": [{"row": 243, "sid": 243, "grams": 30.0}]}).get_json()["errors"]
    (row,) = p.card["spools"]
    assert (_box(row), row["grams"], row["attempt_used_after"], p.used(243)) == (30.0, 20.0, 120.0, 100.0), row


@pytest.mark.parametrize("other", ["its write fails once more", "it is charged"])
def test_a_box_emptied_after_a_figure_was_typed_in_it_stays_empty(printing, monkeypatch, other):
    """#243 was weighed, 20 g were typed for it all the same, and FCC couldn't read it. Left at 0 g at the next Apply,
    beside #229's grams, its row waits at that."""
    p = printing
    p.at("13:06").tick("PRINTING", 0.42).at("14:50")
    for sid in (42, 243):
        p.put(sid, "CR-CT-2-R1")
    _end(p, "FINISHED")
    p.at("15:05").weigh(243, 800.0)
    _failing(monkeypatch, 229)
    assert _post(p.at("15:10"), {"4": {229: 84.28}, "6": {243: 75.32}})["errors"]
    _unread(monkeypatch, 243)
    for clock, typed in (("15:12", 20.0), ("15:14", 0)):
        _post(p.at(clock), typed={243: typed})
        assert {r["sid"]: _box(r) for r in p.rest["spools"]}[243] == typed, p.rest["spools"]
        _unread(monkeypatch)
        _failing(monkeypatch, *([229] if other == "its write fails once more" else []))
    assert (p.used(229), p.used(243)) == (10.0 if other == "its write fails once more" else 94.28, 200.0)


def test_a_figure_typed_leaves_the_box_as_fcc_fills_it_in_anew(printing, monkeypatch):
    """#243 was weighed, 20 g were typed all the same, and FCC couldn't read it. Weighed once more, it waits at 0 g."""
    p = printing
    _end(p.at("13:06").tick("PRINTING", 0.42), "STOPPED")
    p.at("15:05").weigh(243, 800.0)
    assert _post(p.at("15:10"))["errors"]
    _unread(monkeypatch, 243)
    assert _post(p.at("15:12"), typed={243: 20.0})["errors"] and _box(p.card["spools"][0]) == 20.0
    _unread(monkeypatch)
    p.at("15:13").weigh(243, 790.0)
    assert _post(p.at("15:14"))["errors"] and p.used(243) == 210.0
    assert _box(p.card["spools"][0]) == 0.0, p.card["spools"]


@pytest.mark.parametrize("how", ["weighed in FCC", "weighed in FCC, as it was", "on Spoolman's own page"])
def test_a_spool_that_changed_since_a_write_that_failed_is_said_alike(printing, monkeypatch, how):
    """The card said that the scale had counted the print, 0 g filled in, and the log that FCC can't tell: "Apply again to
    charge it". Where FCC can't, the card named the scale alone, and its own earlier try may have landed. Weighed to the very
    figure FCC had, the spool was charged the print on top of the scale, with no word."""
    p = printing
    _end(p.at("13:06").tick("PRINTING", 0.42), "STOPPED")
    _failing(monkeypatch, 243)
    assert _post(p.at("15:10"))["errors"]
    _failing(monkeypatch)
    p.at("15:11")
    if how.startswith("weighed in FCC"):
        p.weigh(243, 900.0 if how.endswith("as it was") else 820.0)
    else:
        p.spool(243)["used_weight"] = 130.0
    p.log.clear()
    out = _post(p.at("15:12"))
    (row,), (held,), (error,) = p.card["spools"], out["held"], out["errors"]
    words = row["weighed"]["words"]
    assert words == held["words"] and error["error"] == f"{words}. Nothing was charged to it: check its line and Apply again."
    assert words.endswith("so the scale already counted its 75.32 g" if how.startswith("weighed in FCC") else
                          "FCC can't tell whether the scale counted this print's 75.32 g, or whether its own earlier try "
                          "already charged them")
    line, waits = [_shown(m) for _c, m, _h in p.log]
    assert "earlier attempt" not in line and words.split(" on RCOI-7 ")[1] in line and "Nothing was charged to it" in line
    assert "still need a cancel-deduct review" in waits


def test_a_weight_that_changed_since_the_first_try_is_asked_about_once(printing, monkeypatch):
    """"Apply again to charge it", said the card, and the next Apply asked about the same change once more."""
    p = printing
    _end(p.at("13:06").tick("PRINTING", 0.42), "STOPPED")
    _failing(monkeypatch, 243)
    assert _post(p.at("15:10"))["errors"]
    _failing(monkeypatch)
    p.at("15:11").spool(243)["used_weight"] = 130.0
    out = _post(p.at("15:12"))
    assert [h["sid"] for h in out["held"]] == [243] and p.used(243) == 130.0
    (row,) = p.card["spools"]
    assert "changed weight after this print ended" in row["weighed"]["words"] and row["prefill"] == 75.32
    assert _post(p.at("15:14"))["errors"] == [] and (p.used(243), p.card) == (205.32, None)


def test_a_small_rest_is_said_at_a_discard(printing, monkeypatch):
    """Under 1 g opens no card. (With the 75.32 g of #243, whose write failed.)"""
    p = printing
    p.spool(42)["used_weight"] = 916.32
    _end(p.at("13:06").tick("PRINTING", 0.42), "STOPPED")
    _failing(monkeypatch, 243)
    assert _post(p.at("15:10"))["errors"] and p.card["left_by_head"]["4"]["grams"] == 0.6
    p.log.clear()
    _discard(p.at("15:12"))
    assert p.rest is None
    assert _shown(p.log[-1][1]).endswith("An earlier Apply had charged 105.58g; 75.92g of the print stay uncharged.")


# -- any order of steps ------------------------------------------------------
SPOOLS = (42, 229, 243, 231, 300)


def _lines(card):
    return (card.get("usage_map") if card.get("kind") == "no_spool" else card.get("unresolved_usage")) or {}


def _carried(card):
    return {line: w["grams"] for line, w in (card.get("left_by_head") or {}).items()}


def _own(row):
    """What the card's ask has for a row."""
    return row.get("own_g", row["grams"])


def _by_toolhead(cards, rows=True):
    """{toolhead's line: the grams these cards hold for it}; without `rows`, only what no spool has yet."""
    out = {}
    for card in cards:
        for line, g in [*_lines(card).items(), *_carried(card).items(),
                        *((str(row["position"]), _own(row)) for row in card["spools"] if rows)]:
            out[line] = out.get(line, 0.0) + g
    return out


def _missing(card):
    """What the print of this card still misses. Once an Apply fixed the card's ask, every gram of that is somewhere on it."""
    kept = sum(_lines(card).values()) + sum(_carried(card).values()) + sum(map(_own, card["spools"]))
    if card.get("requested_total") is None:
        return kept
    rows = lambda key: sum(e["grams"] for e in card.get(key) or [])  # noqa: E731
    told = (rows("rows_short") + sum((card.get("unplaced") or {}).values())
            - rows("rows_over") - sum((card.get("overplaced") or {}).values()))
    missing = card["requested_total"] - (card.get("applied_g") or 0) - (card.get("weighed_left_g") or 0)
    assert abs(missing - kept - told) < 0.1, (missing, kept, told, card)
    return missing


def _shown_above(card):
    """What this card's rows marked weighed show above its ask, as less was typed for them at its first Apply: a Discard says
    that they stay uncharged too."""
    off, out = dict(card.get("typed_off") or {}), 0.0
    for row in card["spools"]:
        if row.get("weighed"):
            line = str(row["position"])
            g = max(0.0, min(row["grams"] - _own(row), off.get(line, 0.0)))
            off[line], out = off.get(line, 0.0) - g, out + g
    return out


def _asks_more(p, card):
    """(the least, the most) that a later Apply added to what this card asks for: on a card that settled, no more than
    what its first Apply was typed below its figures, and no less than what it was typed above them."""
    now = next((c for c in (p.card, p.rest) if c and c["job_id"] == card["job_id"]), None)
    if now:
        return (now["requested_total"] - card["requested_total"],) * 2
    off = (card.get("typed_off") or {}).values()
    return sum(g for g in off if g < 0), sum(g for g in off if g > 0)


def _step(p, r, card, last, how):
    """One Apply as the page posts it, its grams typed up, down or left as they are: (what was charged, the least and the
    most that the typing changed of the card's ask, the grams typed above all that the card had for them)."""
    first, nudged, over = card.get("requested_total") is None, 0.0, 0.0
    rest, rows, picks = _carried(card), [], []
    for row in card["spools"]:
        own, fill = _own(row), _box(row)
        more = own + (25.08 if how == "too much" else rest.get(str(row["position"]), 0.0))
        g = fill if first and how == "as shown" else round(
            r.choice([fill, fill, fill, own, more, 0.3 * own, 0.6 * own, 0]), 2)
        to = r.choice(SPOOLS) if r.random() < 0.1 else row["sid"]
        rows.append({"row": row["sid"], "sid": to, "grams": g})
        over += max(0.0, g - own)
        if g or not row.get("weighed"):
            nudged += min(g - fill, 0.0) + max(g - own, 0.0)        # between the two, the scale counted it: it is said
    for pos, line in _lines(card).items():
        if last or r.random() < 0.85:
            g = line if first and how == "as shown" else round(line * r.choice([1, 1, 1, 0.4]), 2)
            picks.append({"row": None, "sid": r.choice(SPOOLS), "position": int(pos), "grams": g})
            if card.get("kind") != "no_spool" and pos not in (card.get("unresolved_sets") or {}):
                nudged += g - line
    body = {"printer_name": INDX, "job_id": card["job_id"], "rev": card.get("rev", 0), "set_totals": _lines(card),
            "set_ack": {str(c["position"]): c["grams"] for c in picks}}
    charges = [c for c in rows + picks if c["grams"]]
    if any(c["row"] != c["sid"] for c in rows + picks):         # a line picked, or a row's spool changed
        body["charges"] = charges
    elif not charges and card.get("kind") == "shortfall":
        body.update(charges=[], settle_held=True)
    else:
        body["updates"] = {str(c["row"]): c["grams"] for c in charges}
    out = app_module.app.test_client().post("/api/cancel_deduct/confirm", json=body).get_json()
    if out.get("msg"):
        return 0.0, 0.0, 0.0, 0.0       # refused: the card is as it was
    waits = {r["sid"]: r for c in (p.card, p.rest) if c and c["job_id"] == card["job_id"] for r in c["spools"]}
    for c in rows:
        typed = [o["grams"] for o in rows + picks if o["sid"] == c["sid"]]
        if c["row"] == c["sid"] in waits and typed == [c["grams"]] and (
                not c["grams"] or c["sid"] in print_deduct._spool_read.sids):
            assert _box(waits[c["sid"]]) == c["grams"], (c, waits[c["sid"]])        # a box keeps what the person left in it
    return (sum(a["grams"] for a in out["applied"]), *((nudged, nudged) if first else _asks_more(p, card)),
            0.0 if first else max(0.0, over - sum(rest.values())))


def _random_print(p, r):
    """A print with some spools nearly empty, a change at a stop or none, and two toolheads empty at its end."""
    for sid in SPOOLS:
        if r.random() < 0.5:
            p.spool(sid)["used_weight"] = 1000.0 - r.choice([4.0, 18.5, 42.0])
    p.at("13:00").tick("PRINTING", 0.0).at("13:02").tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42).at("13:08")
    if r.random() < 0.7:
        p.swap(229, answer=r.choice(["came_off", "not_sure"]))


def _ended(p, r):
    p.at("13:14").tick("PRINTING", 0.42).at("14:50")
    for sid in r.sample(SPOOLS, 2):
        p.put(sid, "CR-CT-2-R1")
    _end(p, r.choice(["FINISHED", "STOPPED"]))


@pytest.mark.parametrize("seed", range(120))
def test_every_step_accounts_for_every_gram(p, monkeypatch, seed):
    """And with each card's first Apply as the card shows it, the whole review comes to what its first card asked for."""
    r = random.Random(seed)
    _random_print(p, r)
    if r.random() < 0.4:
        p.weigh(r.choice(SPOOLS), 300.0)
    _ended(p, r)
    cards = lambda: [c for c in (p.card, p.rest) if c]  # noqa: E731
    how, whole, found, spare = r.choice(["as shown", "as shown", "", "", "too much"]), sum(map(_missing, cards())), 0.0, 0.0
    for n in range(12):
        if not cards():
            break
        p.at(f"15:{10 + 2 * n}").log.clear()
        if n < 9:
            if r.random() < 0.3:
                p.weigh(r.choice(SPOOLS), r.choice([0.0, 30.0, 500.0]))
            _failing(monkeypatch, *(r.sample(SPOOLS, 2) if r.random() < 0.4 else []))
            _unread(monkeypatch, *(r.sample(SPOOLS, 2) if r.random() < 0.3 else []))
        else:
            _failing(monkeypatch)
            _unread(monkeypatch)
        before = copy.deepcopy(cards())
        card = r.choice(before)
        if n and r.random() < 0.12:
            _discard(p, card["job_id"])
            # One that nothing was charged from is dropped as it stands: "no weight deducted".
            fresh = card["job_id"] == MAIN and not card.get("applied_g")
            stays = _said(p, STAYS)
            assert 0.0 not in stays, p.log[-3:]
            above = 0.0 if fresh else _shown_above(card)
            charged, least, most, over = _missing(card) if fresh else sum(stays), above, above, 0.0
        else:
            charged, least, most, over = _step(p, r, card, n > 8, how)
        done = charged + sum(_said(p, LEFT) + _said(p, UNCHARGED))
        found, spare = found + done, spare + over
        more = done + sum(map(_missing, cards())) - sum(map(_missing, before))
        assert least - 0.15 < more < most + spare + 0.15, (n, card, cards(), [_shown(m) for _c, m, _h in p.log])
        if how == "as shown" and card.get("requested_total") is None:
            had = _by_toolhead(before)
            assert all(g < had.get(line, 0.0) + 0.1 for line, g in _by_toolhead(cards(), rows=False).items()), (n, card, cards())
    if how == "as shown":
        assert -0.3 < found + sum(map(_missing, cards())) - whole < spare + 0.3


@pytest.mark.parametrize("seed", range(80))
def test_what_is_typed_while_writes_fail_comes_to_nothing(p, monkeypatch, tmp_path, seed):
    """A card whose spools' writes fail, with any figure typed meanwhile, comes out like one applied at once with what is
    typed at last: what each spool is charged, and what is still asked about. (At last each toolhead has the grams that the
    card first showed for it, on its spools as they were or shared out anew.)"""
    r = random.Random(seed)
    _random_print(p, r)
    _ended(p, r)
    first = p.card or p.rest
    if first is None:
        return
    # What the card asks for first: its rows, and each line on a spool of its own.
    asked = {row["sid"]: row["grams"] for row in first["spools"]}
    free = r.sample([sid for sid in SPOOLS if sid not in asked], 5 - len(asked))
    picks = dict(zip(free, _lines(first)))
    if len(picks) < len(_lines(first)):
        return
    asked.update({sid: _lines(first)[pos] for sid, pos in picks.items()})
    heads, wrong = {**{row["sid"]: str(row["position"]) for row in first["spools"]}, **picks}, {}
    for line in dict.fromkeys(heads.values()):
        one, *more = [sid for sid in asked if heads[sid] == line]
        if more and r.random() < 0.6:
            moved = round(0.4 * asked[one], 2)
            asked[one], asked[more[0]] = round(asked[one] - moved, 2), round(asked[more[0]] + moved, 2)
        wrong[line] = r.choice([(1, 0.3, 0.8), (1, 1.2, 1.5)])
    # A spool with too little left has its last figure typed throughout: what it can't take is asked about as typed.
    plenty = {sid for sid, g in asked.items() if 1000.0 - p.used(sid) > 1.6 * g}
    files, spools = {f: f.read_bytes() for f in tmp_path.glob("*.json")}, copy.deepcopy(p.sm.records)

    def play(steps):
        for f in tmp_path.glob("*.json"):
            f.unlink()
        for f, was in files.items():
            f.write_bytes(was)
        p.sm.records.clear()
        p.sm.records.update(copy.deepcopy(spools))
        p.log.clear()
        card, here = first, {**{row["sid"]: row["sid"] for row in first["spools"]}, **dict.fromkeys(picks)}
        for n in range(steps + 4):
            fails = [sid for sid in here if n < steps and r.random() < 0.6]
            _failing(monkeypatch, *fails)
            typed = {sid: round(r.choice(wrong[heads[sid]]) * g, 2) if sid in plenty.intersection(fails) else g
                     for sid, g in asked.items()}
            out = app_module.app.test_client().post("/api/cancel_deduct/confirm", json={
                "printer_name": INDX, "job_id": card["job_id"], "rev": card.get("rev", 0), "set_totals": _lines(first),
                "set_ack": {pos: typed[sid] for sid, pos in picks.items()},
                "charges": [{"row": row, "sid": sid, "position": int(picks.get(sid, 0)), "grams": typed[sid]}
                            for sid, row in here.items()]}).get_json()
            card = p.card or p.rest
            here = {row["sid"]: row["sid"] for row in (card or {}).get("spools") or []}
            if not here:
                break
        rest = card or {}
        return ({sid: p.used(sid) for sid in SPOOLS}, here, rest.get("unresolved_usage"),
                {line: c["sid"] for line, c in (rest.get("shortfall_causes") or {}).items()}, _said(p, LEFT), _said(p, UNCHARGED)), out

    late, out = play(r.randint(1, 3))
    assert late == play(0)[0], out
