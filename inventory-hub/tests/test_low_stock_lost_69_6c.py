"""Group 69.6c: Low stock stops counting a spool at ❓ Unknown, and says so.

Derek, 2026-12-09, call 3, option (b): "So I think Stop counting say so, is
probably the right call here." A spool an audit parked at Unknown is one nobody
can find: it won't print, and its grams kept a filament off the Low list. His
example: #57 (Galaxy Black, 600 g) parked at Unknown, and his only other Galaxy
Black spool has 100 g left; Low stock counted 700 g, over the 250 g line, so
Galaxy Black wasn't on the Low list.

One rule, `stock_report.in_stock` (a spool at Unknown, its own location, in any
case, is no stock), decides the list, the title bar's ⚠️ count and the low-stock
warning together. A filament's row says how many of its spools are at Unknown and
their grams ("+ 1 lost at ❓ Unknown (600 g)", `lost`), and the warning says the
same, so he can look for them before buying more.

The warning's one trap: a charge never moves a spool to Unknown, so a spool a
charge finds there was there before it, no stock either side. A 🛑 Review Apply's
pick can be such a spool, and one the charge empties leaves Unknown (the archive
edge blanks its place), so the Apply says `was_lost` beside `was_archived`.

Real code: build_report and the heartbeat against test_low_stock_glance_57's
HTTP fake, the print deduct, the review Apply and the weigh-out against
test_low_stock_warning's. Hermetic: runs under --offline. New symbols are looked
up inside the tests, so the file imports on the base and each test fails there
for its own reason.
"""
from __future__ import annotations

import copy
import random

import pytest

import app as app_module
import cancel_review_store
import spoolman_api
import stock_report
from test_low_stock_glance_57 import (THRESHOLD, HttpSpoolman, _filament, _pulse, _report, _spool)
from test_low_stock_warning import (_deduct, _galaxy, _rec, _stock_warnings, client, env)  # noqa: F401 (fixtures)

GALAXY = _filament(57, "Galaxy Black")


def _derek(*more):
    """Derek's example: #57 (600 g) at Unknown, #58 (100 g) on a shelf."""
    return HttpSpoolman(spools=[_spool(57, GALAXY, remaining=600.0, location="UNKNOWN"),
                                _spool(58, GALAXY, remaining=100.0, location="SHELF-1"), *more],
                        filaments=[GALAXY])


# --- the rule ------------------------------------------------------------------------

def test_a_spool_at_unknown_is_no_stock():
    at_shelf = _spool(1, GALAXY, remaining=600.0, location="SHELF-1")
    assert stock_report.in_stock(at_shelf) is True
    assert stock_report.lost(at_shelf) is False
    for where in ("UNKNOWN", "unknown", " Unknown ", '"UNKNOWN"'):
        gone = _spool(2, GALAXY, remaining=600.0, location=where)
        assert stock_report.lost(gone) is True, where
        assert stock_report.in_stock(gone) is False, where
    assert stock_report.stock_of([at_shelf, _spool(2, GALAXY, remaining=600.0, location="UNKNOWN")]) == (600.0, 1, 0)
    # A place whose name only holds the word is a place.
    assert stock_report.in_stock(_spool(3, GALAXY, remaining=600.0, location="UNKNOWN-BIN")) is True


def test_lost_words_say_the_grams_or_that_they_are_unknown():
    words = stock_report.lost_words
    assert words(0, 0.0, 0) == ""
    assert words(1, 600.0, 0) == "+ 1 lost at ❓ Unknown (600 g)"
    assert words(2, 912.5, 0) == "+ 2 lost at ❓ Unknown (913 g)"      # half up, as the row's grams
    assert words(2, 599.99999999, 0) == "+ 2 lost at ❓ Unknown (600 g)"
    assert words(2, 600.0, 1) == "+ 2 lost at ❓ Unknown (≥ 600 g)"    # one of unknown weight
    assert words(1, 0.0, 1) == "+ 1 lost at ❓ Unknown (weight unknown)"
    assert words(2, 0.0, 2) == "+ 2 lost at ❓ Unknown (weights unknown)"


# --- the list and the title bar's count ---------------------------------------------------

def test_a_lost_spool_no_longer_keeps_its_filament_off_low():
    """Derek's example: Galaxy Black is Low with the 100 g he can find, and its row
    says the 600 g at Unknown."""
    report = _report(_derek())
    assert [(r["filament_id"], r["grams"], r["spools"], r["spools_total"]) for r in report["low"]] == \
        [(57, 100.0, 1, 2)], report
    assert report["low"][0]["lost"] == {"spools": 1, "grams": 600.0, "unknown": 0,
                                        "words": "+ 1 lost at ❓ Unknown (600 g)"}
    assert report["out"] == [] and report["excluded"] == []


def test_the_title_bar_count_follows_the_list(client):
    """The heartbeat's count, from its own non-archived list, is the list's."""
    body = _pulse(client, _derek(), "low_stock")
    assert body["low_stock"] == {"read_ok": True, "count": 1, "low": 1, "out": 0, "threshold_g": THRESHOLD}, body


def test_a_filament_whose_spools_are_all_lost_is_out_and_says_so():
    sm = HttpSpoolman(spools=[_spool(57, GALAXY, remaining=600.0, location="UNKNOWN"),
                              _spool(59, GALAXY, remaining=0.0, archived=True)], filaments=[GALAXY])
    report = _report(sm)
    assert report["low"] == []
    assert [(r["filament_id"], r["spools"], r["spools_total"], r.get("no_spools")) for r in report["out"]] == \
        [(57, 0, 2, None)], report
    assert report["out"][0]["lost"]["words"] == "+ 1 lost at ❓ Unknown (600 g)"


def test_only_a_lost_spool_that_would_be_stock_is_said():
    """A lost spool of unknown weight no longer keeps its filament off Low (it is no
    stock), and is said as such; one at 0 g, or archived there, is no news."""
    fil = _filament(60, "Mystery", weight=None)
    sm = HttpSpoolman(spools=[
        _spool(1, fil, remaining=100.0, location="SHELF-1"),
        _spool(2, fil, location="UNKNOWN"),                                   # no weight anywhere
        _spool(3, fil, remaining=0.0, location="UNKNOWN"),                    # lost, and empty
        _spool(4, fil, remaining=400.0, location="UNKNOWN", archived=True),   # archived there
    ], filaments=[fil])
    report = _report(sm)
    assert [(r["filament_id"], r["grams"], r["spools"], r["spools_total"]) for r in report["low"]] == \
        [(60, 100.0, 1, 4)], report
    assert report["low"][0]["lost"] == {"spools": 1, "grams": 0.0, "unknown": 1,
                                        "words": "+ 1 lost at ❓ Unknown (weight unknown)"}


def test_an_excluded_row_says_its_lost_spools_too():
    fil = _filament(61, "Gone Green", excluded="Discontinued")
    sm = HttpSpoolman(spools=[_spool(1, fil, remaining=300.0, location="UNKNOWN"),
                              _spool(2, fil, remaining=50.0, location="SHELF-1")], filaments=[fil])
    [row] = _report(sm)["excluded"]
    assert (row["grams"], row["spools"], row["stock_unknown"]) == (50.0, 1, False)
    assert row["lost"]["words"] == "+ 1 lost at ❓ Unknown (300 g)"


def test_a_row_with_no_lost_spool_has_no_lost_key():
    report = _report(HttpSpoolman())
    rows = report["low"] + report["out"] + report["excluded"]
    assert rows and all("lost" not in r for r in rows), rows


@pytest.mark.parametrize("seed", [6, 9, 69])
def test_the_count_matches_the_list_with_lost_spools(seed):
    """Random inventories with spools at Unknown of every kind: the count from the
    heartbeat's non-archived list is the list's Low and Out."""
    rng = random.Random(seed)
    kinds = [
        dict(remaining=500.0, location="UNKNOWN"), dict(remaining=40.0, location="unknown"),
        dict(location="UNKNOWN"), dict(remaining=0.0, location="UNKNOWN"),
        dict(remaining=300.0, archived=True, location="UNKNOWN"),
        dict(remaining=40.0), dict(remaining=180.0), dict(remaining=900.0), dict(remaining=0.0), dict(),
        dict(remaining=500.0, archived=True),
    ]
    filaments, spools, sid = [], [], 5000
    for fid in range(1, 151):
        excluded = rng.choice([None] * 4 + ["Discontinued"])
        fil = _filament(fid, f"Random {fid}", excluded=excluded, weight=rng.choice([1000.0, None]))
        filaments.append(fil)
        for _ in range(rng.choice([0, 1, 1, 2, 3, 4])):
            sid += 1
            spools.append(_spool(sid, fil, **rng.choice(kinds)))
    sm = HttpSpoolman(spools=spools, filaments=filaments)
    report = _report(sm)
    in_stock_list = spoolman_api.parse_inbound_data([s for s in copy.deepcopy(spools) if not s.get("archived")])
    fils = spoolman_api.parse_inbound_data(copy.deepcopy(filaments))
    assert stock_report.low_out_count(in_stock_list, fils, THRESHOLD) == (len(report["low"]), len(report["out"]))
    assert any("lost" in r for r in report["low"]) and any("lost" in r for r in report["out"]), \
        "the inventory should put lost spools on both lists"


# --- the warning --------------------------------------------------------------------------

def test_a_print_warns_on_the_stock_it_can_find_and_names_the_lost(env):
    """300 g on the head and 600 g at Unknown: the print takes it to 220 g, which is
    Low. Before, the lost 600 g kept it at 820 g, and nothing was said."""
    fake = _galaxy(env, (1, 300, "XL-1"), (2, 600, "UNKNOWN"))
    res = _deduct(env, {0: 80})
    assert res["status"] == "deducted" and fake.remaining(1) == 220
    assert [m for m, _ in _stock_warnings(env["logs"])] == [
        "⚠️ Prusament PLA Galaxy Black is running low: 220 g left in 1 spool · + 1 lost at ❓ Unknown (600 g)"]


def test_the_last_spool_it_can_find_emptying_says_out_and_names_the_lost(env):
    fake = _galaxy(env, (1, 60, "XL-1"), (2, 600, "UNKNOWN"))
    _deduct(env, {0: 60})
    assert fake.spools[1]["archived"] is True
    assert [m for m, _ in _stock_warnings(env["logs"])] == [
        "⚠️ Prusament PLA Galaxy Black is out: #1 was its last spool in stock · + 1 lost at ❓ Unknown (600 g)"]


def test_weighing_a_lost_spool_is_no_stock_news(env, client):
    """A spool at Unknown weighed down (300 g -> 220 g) was no stock before or after:
    nothing is said. Before, it read as the filament running low."""
    fake = _galaxy(env, (1, 300, "UNKNOWN"))
    r = client.post("/api/spool/update", json={"id": 1, "updates": {"used_weight": 780}})
    assert r.get_json()["status"] == "success" and fake.remaining(1) == 220
    assert fake.spools[1]["location"] == "UNKNOWN"
    assert _stock_warnings(env["logs"]) == [], env["logs"]


def _with_location(rec, where):
    rec = dict(rec)
    rec["location"] = where
    return rec


def test_a_charge_of_a_spool_found_at_unknown_moves_no_stock(env):
    """A charge never moves a spool to Unknown, so one there after it was there
    before it: with no `was_lost` (the automatic deduct, a retry of a landed
    write), its record tells. Read as stock before the charge, it 'left' stock
    and the filament 'ran low' at 200 g."""
    spools = [_with_location(_rec(1, 10, 570.0), "UNKNOWN"), _rec(2, 10, 200.0)]
    for detail in ({"sid": 1, "grams": 30.0, "remaining": 570.0, "was_archived": False},
                   {"sid": 1, "grams": 30.0, "remaining": 570.0}):
        assert stock_report._crossing(stock_report._changes_from_details([detail]), spools, 250.0) is None, detail


def test_a_charge_that_says_it_was_lost_moves_no_stock(env):
    """Emptied by the charge, the spool left Unknown (archived, its place blank): only
    the charge's `was_lost` says it was no stock before it."""
    spools = [_rec(1, 10, 0.0, archived=True)]
    lost = stock_report._changes_from_details([{"sid": 1, "grams": 30.0, "remaining": 0.0,
                                                "was_archived": False, "was_lost": True}])
    assert stock_report._crossing(lost, spools, 250.0) is None
    found = stock_report._crossing(stock_report._changes_from_details(
        [{"sid": 1, "grams": 30.0, "remaining": 0.0, "was_archived": False, "was_lost": False}]), spools, 250.0)
    assert found[0] == "⚠️ Prusament PLA Galaxy Black is out: #1 was its last spool in stock"


def _deduct_at_end(env, usage, end_sid, used_at_end, printer="XL", job="J-9"):
    """A FINISHED print charged to the spool the print-end read named (the 2026-11-11
    hotfix: wherever that spool is now), through the real engine below the fetch."""
    import time
    import print_deduct
    mp = env["monkeypatch"]
    fake = env["fake"]
    pm = {"XL-1": {"printer_name": printer, "position": 0}}
    mp.setattr(print_deduct.locations_db, "get_active_printer_map", lambda: pm)
    mp.setattr(print_deduct, "_resolve_active_locs_for_printer", lambda m, p, fb: list(pm.items()))
    mp.setattr(print_deduct, "_compute_cancel_usage",
               lambda *a, **k: ({int(p): float(g) for p, g in usage.items()}, None))
    mp.setattr(print_deduct.spoolman_api, "get_spools_at_location", fake.at)
    end_heads = {"heads": [{"toolhead": "XL-1", "position": 0, "sid": end_sid, "sids": [end_sid],
                            "used": {str(end_sid): used_at_end}}],
                 "source": "print_end", "at": time.strftime("%Y-%m-%d %H:%M:%S"), "at_s": time.time() - 120}
    return print_deduct.deduct_completed_print(printer, "part.gcode", job, fb_url="http://fb",
                                               ip_address="1.2.3.4", api_key="k", end_heads=end_heads)


def test_an_automatic_charge_that_empties_a_lost_spool_says_nothing_is_out(env):
    """Group 69's review, B1: #1 printed on XL-1 and was lost at Unknown before its
    charge (60 g; no other stock), so the list already said Out. The charge empties
    it, the archive edge blanks its place, and the automatic deduct said nothing of
    where it was: "is out: #1 was its last spool in stock"."""
    fake = _galaxy(env, (1, 60, "UNKNOWN"), (2, 0, "", True))
    res = _deduct_at_end(env, {0: 60}, 1, 940.0)
    assert res["status"] == "deducted" and fake.spools[1]["archived"] is True, res
    assert res["details"][0]["was_lost"] is True and res["details"][0]["was_archived"] is False, res
    assert _stock_warnings(env["logs"]) == []


def test_an_automatic_charge_of_a_lost_spool_never_says_running_low_again(env):
    """#2 has 248 g on a shelf, so the list already said Low; #1 (5 g) is at Unknown."""
    _galaxy(env, (1, 5, "UNKNOWN"), (2, 248, "SHELF-A"))
    res = _deduct_at_end(env, {0: 5}, 1, 995.0)
    assert res["status"] == "deducted", res
    assert _stock_warnings(env["logs"]) == []


def test_an_automatic_charge_that_empties_a_spool_in_stock_still_says_out(env):
    """The control: the same charge of a spool on its head is the news it always was."""
    _galaxy(env, (1, 60, "XL-1"), (2, 0, "", True))
    res = _deduct_at_end(env, {0: 60}, 1, 940.0)
    assert res["details"][0]["was_lost"] is False, res
    assert [m for m, _a in _stock_warnings(env["logs"])] == [
        "⚠️ Prusament PLA Galaxy Black is out: #1 was its last spool in stock"]


def _review(job, rows):
    cancel_review_store.add_pending({
        "printer_name": "XL", "job_id": job, "filename": "part.gcode", "progress": 0.5,
        "total_grams": sum(g for _sid, _th, g in rows), "ambiguous": False, "created": "2026-12-10 00:00:00",
        "spools": [{"sid": sid, "toolhead": th, "position": i, "grams": g} for i, (sid, th, g) in enumerate(rows)]})


def _apply(job, charges):
    return app_module.app.test_client().post(
        "/api/cancel_deduct/confirm", json={"printer_name": "XL", "job_id": job, "charges": charges}).get_json()


def test_a_review_apply_that_empties_a_lost_pick_is_no_news(env):
    """The real Apply: #1 at Unknown with 30 g, its filament's only spool, picked and
    charged its 30 g. The archive edge takes it off Unknown, and the Apply's charge
    says it was lost, so its filament didn't run out here: it had no stock before.
    Before, "is out: #1 was its last spool in stock"."""
    fake = _galaxy(env, (1, 30, "UNKNOWN"))
    _review("J-69L1", [(1, "XL-1", 30)])
    body = _apply("J-69L1", [{"row": 1, "sid": 1, "grams": 30}])
    assert body["status"] == "confirmed", body
    assert fake.spools[1]["archived"] is True and fake.remaining(1) == 0
    assert fake.spools[1]["location"] == ""
    assert [(a.get("was_archived"), a.get("was_lost")) for a in body["applied"]] == [(False, True)], body["applied"]
    assert _stock_warnings(env["logs"]) == [], env["logs"]


def test_a_review_apply_of_a_spool_in_stock_says_it_wasnt_lost(env):
    fake = _galaxy(env, (1, 160, "XL-1"), (2, 140, "SHELF-A"))
    _review("J-69L2", [(1, "XL-1", 80)])
    body = _apply("J-69L2", [{"row": 1, "sid": 1, "grams": 80}])
    assert body["status"] == "confirmed" and fake.remaining(1) == 80
    assert [a.get("was_lost") for a in body["applied"]] == [False], body["applied"]
    assert [m for m, _ in _stock_warnings(env["logs"])] == [
        "⚠️ Prusament PLA Galaxy Black is running low: 220 g left in 2 spools"]
