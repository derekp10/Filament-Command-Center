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
import cancel_review_store  # noqa: E402
import print_deduct  # noqa: E402

from test_print_change_deduct_72 import INDX, JOB, _isolated, p  # noqa: E402,F401
from test_weighed_mid_print import _apply, _end, _post, _shown, _waiting, printing  # noqa: E402,F401

MAIN, REST = str(JOB), f"{JOB}#shortfall"
LEFT, UNCHARGED = r": left (\d+\.\d+)g of ", r": (\d+\.\d+)g of .* wasn't charged to any spool"


def _said(p, words):
    """The grams the Activity Log's lines of this kind name, in order."""
    return [float(m.group(1)) for _c, line, _h in p.log for m in [re.search(words, _shown(line))] if m]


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


# -- any order of steps ------------------------------------------------------
SPOOLS = (42, 229, 243, 231, 300)


def _figure(row):
    return row["grams"] + (row.get("taken_off") or {}).get("grams", 0)


def _lines(card):
    return (card.get("usage_map") if card.get("kind") == "no_spool" else card.get("unresolved_usage")) or {}


def _carried(card):
    return sum(w["grams"] for w in (card.get("left_by_head") or {}).values())


def _to_settle(cards, least):
    """(what the prints of these cards still miss, what the cards hold). A row typed higher that waits shows grams
    that are also still nobody's: it counts at the `least` it showed ({(card, spool): grams}, kept up here)."""
    missing = held = 0.0
    seen = dict(least)
    least.clear()
    for card in cards:
        rest, ask = sum(_lines(card).values()) + _carried(card), card.get("requested_total")
        missing += (rest + sum(map(_figure, card["spools"])) if ask is None else
                    ask - (card.get("applied_g") or 0) - (card.get("weighed_left_g") or 0))
        for row in card["spools"]:
            key = card["job_id"], row["sid"]
            least[key] = min(_figure(row), seen.get(key, _figure(row)))
            rest += least[key]
        held += rest
    return missing, held


def _step(p, r, card, last):
    """One Apply as the page posts it, its grams typed up, down or left as they are: (what was charged, the grams typed
    above the card's figures, those typed below on a first Apply, whose ask is what is typed)."""
    first, over, under = card.get("requested_total") is None, 0.0, 0.0
    rows, picks = [], []
    for row in card["spools"]:
        fill = row.get("prefill", row["grams"])
        g = round(r.choice([fill, fill, fill, fill, _figure(row), 0.3 * _figure(row), 0, _figure(row) + 25.08]), 2)
        to = r.choice(SPOOLS) if r.random() < 0.1 and g <= _figure(row) else row["sid"]
        rows.append({"row": row["sid"], "sid": to, "grams": g})
        over += max(0.0, g - _figure(row))
        if first and not (row.get("weighed") and not g):
            under += max(0.0, _figure(row) - g)
    for pos, line in _lines(card).items():
        if last or r.random() < 0.85:
            g = round(line * r.choice([1, 1, 1, 0.4]), 2)
            picks.append({"row": None, "sid": r.choice(SPOOLS), "position": int(pos), "grams": g})
            if first and card.get("kind") != "no_spool":
                under += line - g
    body = {"printer_name": INDX, "job_id": card["job_id"], "rev": card.get("rev", 0), "set_totals": _lines(card),
            "set_ack": {str(c["position"]): c["grams"] for c in picks}}
    charges = [c for c in rows + picks if c["grams"]]
    if charges:
        body["charges"] = charges
    elif card.get("kind") == "shortfall":
        body.update(charges=[], settle_held=True)
    else:
        body["updates"] = {}
    out = app_module.app.test_client().post("/api/cancel_deduct/confirm", json=body).get_json()
    return sum(a["grams"] for a in out.get("applied") or []), over, under


@pytest.mark.parametrize("seed", range(80))
def test_every_step_accounts_for_every_gram(p, monkeypatch, seed):
    r = random.Random(seed)
    for sid in SPOOLS:
        if r.random() < 0.5:
            p.spool(sid)["used_weight"] = 1000.0 - r.choice([4.0, 18.5, 42.0])
    p.at("13:00").tick("PRINTING", 0.0).at("13:02").tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42).at("13:08")
    if r.random() < 0.7:
        p.swap(229, answer=r.choice(["came_off", "not_sure"]))
    if r.random() < 0.4:
        p.weigh(r.choice(SPOOLS), 300.0)
    p.at("13:14").tick("PRINTING", 0.42).at("14:50")
    for sid in r.sample(SPOOLS, 2):
        p.put(sid, "CR-CT-2-R1")
    _end(p, r.choice(["FINISHED", "STOPPED"]))
    cards = lambda: [c for c in (p.card, p.rest) if c]  # noqa: E731
    least, spare = {}, 0.0      # `spare`: grams typed above all its card held, more than its print misses
    for n in range(12):
        if not cards():
            break
        p.at(f"15:{10 + 2 * n}").log.clear()
        if n < 9:
            if r.random() < 0.3:
                p.weigh(r.choice(SPOOLS), r.choice([0.0, 30.0, 500.0]))
            _failing(monkeypatch, *(r.sample(SPOOLS, 2) if r.random() < 0.4 else []))
        else:
            _failing(monkeypatch)
        before = copy.deepcopy(cards())
        card = r.choice(before)
        charged, over, under = _step(p, r, card, n > 8)
        spare += max(0.0, over - _carried(card))
        was, (missing, held) = _to_settle(before, least)[0], _to_settle(cards(), least)
        now = charged + sum(_said(p, LEFT) + _said(p, UNCHARGED)) + missing
        # A row weighed after the print, left at 0 g beside its own spool's pick that waits, is said by nothing.
        mute = sum(_figure(x) for x in card["spools"] if (x.get("weighed") or {}).get("known_order"))
        seen = (n, card, cards(), [_shown(m) for _c, m, _h in p.log])
        assert was - under - mute - 0.1 <= now <= was + spare + 0.1, seen
        assert held <= missing + spare + 0.1, seen
