"""The 🛑 print review card's Apply and Discard words. The same card serves a cancelled
print, an end FCC couldn't place, a finished print with a spool swap and uncharged grams, so
no line may call it a cancel ("cancel-deduct" was said of a finished print's charge).

Whole prints and the real Apply / Discard routes, the harnesses of test_print_change_deduct_72,
test_weighed_mid_print, test_review_balance and test_card_spool_names_72.
"""
from __future__ import annotations

import ast
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import print_deduct  # noqa: E402

from test_card_spool_names_72 import confirm, unread  # noqa: E402,F401
from test_print_change_deduct_72 import (  # noqa: E402,F401
    INDX, JOB, _finish, _isolated, _shown, p, ran_out, swapped)
from test_review_balance import _failing  # noqa: E402
from test_weighed_mid_print import _end, _post, _waiting, printing  # noqa: E402,F401


def _lines(p):
    return [_shown(m) for _c, m, _h in p.log]


def _no_cancel_deduct(p):
    assert not [line for line in _lines(p) if "cancel-deduct" in line.lower()], _lines(p)


def _successes(p):
    """{sid: grams} of the Apply's success lines, read from the lines themselves."""
    found = {}
    for line in _lines(p):
        m = re.search(r": charged (\d+\.\d+)g from #(\d+) .*\(confirmed in 🛑 Review\) \[", line)
        if m:
            found[int(m.group(2))] = float(m.group(1))
    return found


def _used(p, sids):
    return {sid: p.used(sid) for sid in sids}


def _took(p, before):
    """{sid: grams} the Spoolman stand-in got since `before`."""
    return {sid: round(p.used(sid) - was, 2) for sid, was in before.items() if round(p.used(sid) - was, 2)}


SPOOLS = (42, 229, 231, 243)


# --------------------------------------------------------------------------- #
# A charge, whatever the card was                                             #
# --------------------------------------------------------------------------- #

def test_a_finished_prints_swap_card_says_charged(ran_out):
    p = ran_out
    p.spool(42)["used_weight"] = 980.0
    p.load(229)
    p.at("13:09").tick("PRINTING", 0.42)
    _finish(p)
    assert p.card["kind"] == "spool_changed", p.card
    before = _used(p, SPOOLS)
    p.log.clear()
    done = confirm(JOB, rev=0, updates={r["sid"]: r["grams"] for r in p.card["spools"]})
    assert done["status"] == "confirmed", done
    assert _successes(p) == _took(p, before) != {}, _lines(p)
    _no_cancel_deduct(p)


def test_a_cancelled_prints_card_says_charged(printing):
    p = printing
    _end(p.at("13:06").tick("PRINTING", 0.42), "STOPPED")
    assert p.card is not None
    before = _used(p, SPOOLS)
    p.log.clear()
    done = _post(p.at("15:10"))
    assert done["status"] == "confirmed", done
    assert _successes(p) == _took(p, before) != {}, _lines(p)
    _no_cancel_deduct(p)


def test_an_uncharged_grams_card_says_charged(unread):
    p = unread
    before = _used(p, SPOOLS)
    done = confirm(f"{JOB}#shortfall", rev=0, updates={"42": 30.08})
    assert done["status"] == "confirmed", done
    assert _successes(p) == _took(p, before) == {42: 30.08}, _lines(p)
    _no_cancel_deduct(p)


# --------------------------------------------------------------------------- #
# A write that failed, a card that waits, an attempt that had landed          #
# --------------------------------------------------------------------------- #

def test_a_failed_write_and_the_card_that_waits(printing, monkeypatch):
    p = printing
    _end(p.at("13:06").tick("PRINTING", 0.42), "STOPPED")
    _failing(monkeypatch, 243)
    p.log.clear()
    assert _post(p.at("15:10"))["errors"]
    failed = [line for line in _lines(p) if line.startswith("❌ ")]
    assert len(failed) == 1 and re.match(
        rf"❌ {re.escape(INDX)} RCOI-7: couldn't charge #243 Acme PETG \(Black\): ", failed[0]), _lines(p)
    waits = [line for line in _lines(p) if "still need" in line]
    assert waits == [f"🛑 1 spool(s) still need a review on {INDX} (a deduct failed) — Review to retry."], waits
    _no_cancel_deduct(p)

    # The write had landed after all: the retry charges nothing, and says so.
    _failing(monkeypatch)
    (row,) = p.card["spools"]
    p.spool(243)["used_weight"] = row["attempt_used_after"]
    took = row["attempt_used_after"] - row["attempt_used_before"]
    p.log.clear()
    assert _post(p.at("15:11"))["status"] == "confirmed"
    assert p.used(243) == round(row["attempt_used_after"], 2)
    assert [line for line in _lines(p) if "earlier attempt" in line] == [
        f"✔️ {INDX} RCOI-7: {took:.2f}g from #243 Acme PETG (Black) was already charged by the earlier attempt "
        f"(it is at {row['attempt_used_after']:.1f}g used) — not charged again."], _lines(p)
    _no_cancel_deduct(p)


# --------------------------------------------------------------------------- #
# Discard                                                                     #
# --------------------------------------------------------------------------- #

def _discard():
    r = app_module.app.test_client().post(
        "/api/cancel_deduct/dismiss", json={"printer_name": INDX, "job_id": str(JOB)})
    assert r.get_json()["status"] == "dismissed", r.get_json()


def test_discarding_a_card_nothing_was_charged_from(printing):
    p = printing
    _end(p.at("13:06").tick("PRINTING", 0.42), "STOPPED")
    p.log.clear()
    _discard()
    assert _lines(p) == [f"🚫 Dismissed the print review for {INDX} (job {JOB}) — no weight deducted."]


def test_discarding_a_card_an_earlier_apply_charged_from(printing, monkeypatch):
    p = _waiting(printing, monkeypatch, "a write failed", 229)
    _discard()
    first = _lines(p)[0]
    assert first.startswith(f"🚫 Dismissed the print review for {INDX} (job {JOB}): nothing more was deducted. "
                            "An earlier Apply had charged 102.22g"), first
    _no_cancel_deduct(p)


# --------------------------------------------------------------------------- #
# The source                                                                  #
# --------------------------------------------------------------------------- #

def test_no_string_fcc_logs_from_print_deduct_says_cancel_deduct():
    """Comments and docstrings may keep it as the mechanism's name; no other string may."""
    with open(print_deduct.__file__, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and n.body and isinstance(n.body[0], ast.Expr)}
    said = [(n.lineno, n.value) for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs
            and "cancel-deduct" in n.value.lower()]
    assert said == []
