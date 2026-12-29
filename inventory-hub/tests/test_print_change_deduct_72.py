"""Group 72: a finished print whose every spool change was answered at the change is charged
with no card, each spool its own share (Derek, 2026-12-27: "Charge it at once, no card").

Whole prints on a made-up INDX over Spoolman's HTTP stand-in: the real monitor's ticks, the
real note and answer of each change, FCC's real weigh stamps and the real charge, card and
ledger. Only the file's figures are given (one test walks a real made-up file), and the
clock, so what came first is what each test says it was.

The old spool's own rule is Derek's too (2026-12-27: "Leave #42 alone, no card"): weighed in
FCC after it came off, the scale counted its share, and one line says so. Whatever doesn't
line up opens the card, which says why FCC still asks.
"""
from __future__ import annotations

import html
import json
import os
import random
import re
import sys
import time
from unittest.mock import patch

import pytest
import requests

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
import weigh_stamps  # noqa: E402

from deduct_wire_harness import _start, _stop  # noqa: E402
from spoolman_extra_fake import SpoolmanHTTPFake  # noqa: E402

INDX = "🦝 Core One INDX"
FILE = "/usb/BRACKET.BGC"
JOB = 1142
HEADS = [(f"RCOI-{n}", n - 1) for n in range(1, 9)]
NAMES = {42: "White", 229: "Snow White", 300: "Red", 243: "Black", 231: "Gray"}
WHITE, SNOW = "#42 Acme PETG (White)", "#229 Acme PETG (Snow White)"
# The fields of a spool FCC writes when it archives one a charge emptied.
SPOOL_FIELDS = [{"key": k, "field_type": "text", "name": k} for k in (
    "container_slot", "physical_source", "physical_source_slot", "fcc_pre_archive_location",
    "fcc_pre_box_location", "fcc_pre_audit_location")]

# What the file says the print used per tool, and what it had used at each swap.
USAGE = {4: 84.28, 6: 75.32, 7: 21.9}
AT = {0.42: {4: 30.08, 6: 31.6, 7: 9.2}, 0.70: {4: 58.0, 6: 52.7, 7: 15.3}}


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(cancel_review_store, "_STORE_PATH", str(tmp_path / "pending.json"))
    monkeypatch.setattr(cancel_fetch_store, "_STORE_PATH", str(tmp_path / "fetches.json"))
    monkeypatch.setattr(print_deduct_ledger, "_LEDGER_PATH", str(tmp_path / "ledger.json"))
    monkeypatch.setattr(print_tracker_store, "_STORE_PATH", str(tmp_path / "latch.json"))
    monkeypatch.setattr(weigh_stamps, "_STORE_PATH", str(tmp_path / "stamps.json"))
    monkeypatch.setattr(spoolman_api, "LAST_SPOOLMAN_ERROR", None)
    monkeypatch.setattr(print_monitor, "_CANCEL_DEDUCT_RUN_ASYNC", False)
    monkeypatch.setattr(print_monitor, "_FETCH_CLAIMS", set(), raising=False)
    monkeypatch.setattr(print_monitor, "_fcc_owns_completion_deduct", lambda *a: True)
    monkeypatch.setattr(prusalink_api, "print_file_downloads_on", lambda: True)
    monkeypatch.setattr(print_deduct.config_loader, "load_config", lambda: {})
    with print_monitor._PRINT_TRACKER_LOCK:
        print_monitor._PRINT_TRACKER.clear()
    yield
    with print_monitor._PRINT_TRACKER_LOCK:
        print_monitor._PRINT_TRACKER.clear()


class Print:
    """Job 1142 on the INDX: #42 on RCOI-5 (T4, 37.8 g left), #243 on RCOI-7, #231 on RCOI-8;
    #229 and #300 wait on a cart. `at("13:06")` sets the clock."""

    def __init__(self, monkeypatch):
        self.sm = SpoolmanHTTPFake(fields={"spool": SPOOL_FIELDS})
        for sid, loc, used in ((42, "RCOI-5", 962.2), (243, "RCOI-7", 100.0), (231, "RCOI-8", 100.0),
                               (229, "CR-CT-2-R1", 10.0), (300, "CR-CT-2-R1", 5.0)):
            self.sm.add("spool", sid, location=loc, used_weight=used, initial_weight=1000.0, archived=False,
                        filament={"id": 900 + sid, "name": NAMES[sid], "material": "PETG", "weight": 1000.0,
                                  "color_hex": "ffffff", "vendor": {"id": 1, "name": "Acme"}, "extra": {}})
        self.state, self.progress, self.job = "PRINTING", 0.10, JOB
        self.log, self.stock = [], []
        self.usage, self.figures = dict(USAGE), {p: dict(c) for p, c in AT.items()}
        self.no_file = False            # the printer keeps its file to itself
        self.job_read = True            # the printer answers a read of its job
        self.downloads = 0
        self.during = None              # called once inside the download
        self.now = time.time()
        # Every way FCC asks for the time: a card's "read at" words came from the PC's own clock,
        # and a test's outcome hung on the time of day it ran at.
        localtime, strftime = time.localtime, time.strftime
        monkeypatch.setattr(time, "time", lambda: self.now)
        monkeypatch.setattr(time, "localtime", lambda t=None: localtime(self.now if t is None else t))
        monkeypatch.setattr(time, "strftime", lambda how, t=None: strftime(how, localtime(self.now) if t is None else t))
        monkeypatch.setattr(state, "add_log_entry",
                            lambda msg, category="INFO", color_hex=None, meta=None:
                            self.log.append((category, msg, color_hex)))
        monkeypatch.setattr(print_deduct.stock_report, "check_after_deduct", self.stock.append)
        self.at("13:00")

    def at(self, clock):
        """Set the clock to today's HH:MM[:SS]."""
        today, hms = time.localtime(self.now), [int(x) for x in clock.split(":")]
        self.now = time.mktime((today.tm_year, today.tm_mon, today.tm_mday, hms[0], hms[1],
                                hms[2] if len(hms) > 2 else 0, 0, 0, -1))
        return self

    def __enter__(self):
        active = [(loc, {"position": pos, "printer_name": INDX}) for loc, pos in HEADS]
        self._ctx = [
            patch.object(print_deduct.locations_db, "get_active_printer_map",
                         return_value={loc: {"printer_name": INDX, "position": pos} for loc, pos in HEADS}),
            patch.object(print_deduct, "_resolve_active_locs_for_printer", return_value=active),
            patch.object(spoolman_api.config_loader, "get_api_urls", return_value=("http://sm", "http://fb")),
            patch.object(spoolman_api.requests, "get", side_effect=self.sm.get),
            patch.object(spoolman_api.requests, "patch", side_effect=self.sm.patch),
            patch.object(prusalink_api, "fetch_printer_credentials",
                         return_value={"ip_address": "1.2.3.4", "api_key": "k"}),
            patch.object(prusalink_api, "get_printer_state", side_effect=lambda *a: self._probe()),
            patch.object(prusalink_api, "get_printer_job", side_effect=lambda *a: {
                "filename": FILE, "job_id": self.job, "progress": self.progress} if self.job_read else None),
            patch.object(print_deduct, "_compute_cancel_usage", side_effect=self._walk),
        ]
        _start(self._ctx)
        return self

    def __exit__(self, *exc):
        _stop(self._ctx)

    def _probe(self):
        """What the printer answers; None while FCC can't reach it."""
        return self.state and {"state": self.state, "is_active": self.state in ("PRINTING", "PAUSING", "RESUMING")}

    def _walk(self, _printer, _file, job_id, _fraction, *a, **k):
        self.downloads += 1
        act, self.during = self.during, None
        if act:
            act()
        if self.no_file:
            return None, {"status": "error", "reason": "download_failed", "job_id": str(job_id)}
        if k.get("cums_out") is not None:
            k["cums_out"].update({p: dict(c) for p, c in self.figures.items() if p in (k.get("swap_points") or [])})
        return dict(self.usage), None

    # -- what happens -------------------------------------------------------
    def tick(self, printer_state=None, progress=None):
        self.state = printer_state or self.state
        self.progress = self.progress if progress is None else progress
        print_monitor._track_print_edge(INDX, self._probe(), "http://fb")
        return self

    def spool(self, sid):
        return self.sm.records["spool"][int(sid)]

    def put(self, sid, loc):
        self.spool(sid)["location"] = loc

    def load(self, sid, pos=4):
        """The engine's own order: the head's spool comes off, the write lands, FCC notes it."""
        head = f"RCOI-{pos + 1}"
        off = [dict(spoolman_api.get_spool(s)) for s, r in self.sm.records["spool"].items() if r["location"] == head]
        for r in off:
            self.put(r["id"], "CR-CT-2-R1")
        self.put(sid, head)
        change = print_monitor.note_head_change(INDX, head, pos, spoolman_api.get_spool(sid), off)
        return change if change and change.get("asks", True) else None      # what the page asks about

    def answer(self, change, answer="came_off"):
        out = print_monitor.answer_head_change(INDX, change["job_id"], change["key"], answer)
        assert out["ok"], out
        return out

    def swap(self, sid, pos=4, answer="came_off"):
        return self.answer(self.load(sid, pos), answer)

    def weigh(self, sid, left, how="Quick-Weigh"):
        """A weighing saved in FCC now: the scale says `left` grams."""
        self.spool(sid)["used_weight"] = 1000.0 - left
        weigh_stamps.note(sid, how, scale=True, left=left)

    def used(self, sid):
        return round(self.spool(sid)["used_weight"], 2)

    # -- what FCC did -------------------------------------------------------
    @property
    def card(self):
        return cancel_review_store.get_pending(INDX, str(JOB))

    @property
    def rest(self):
        """The uncharged-grams card."""
        return cancel_review_store.get_pending(INDX, f"{JOB}#shortfall")

    @property
    def ledger(self):
        return print_deduct_ledger._load().get(print_deduct_ledger._key(INDX, str(JOB)))

    def said(self, words):
        return [m for _c, m, _hex in self.log if words in m]

    def charged(self):
        """The charges in the Activity Log, each less its head and what the spool has left."""
        return [m.split(": auto-deducted ", 1)[1].split(" [")[0] for m in self.said("auto-deducted")]


@pytest.fixture
def p(monkeypatch):
    with Print(monkeypatch) as rig:
        yield rig


@pytest.fixture
def ran_out(p):
    """#42 ran out at 42%, at 13:06; the printer waits at its prompt."""
    p.at("13:00").tick("PRINTING", 0.10)
    p.at("13:06").tick("ATTENTION", 0.42)
    p.at("13:08")
    return p


@pytest.fixture
def swapped(ran_out):
    """... #229 went on at 13:08, #42 came off there, and the print goes on."""
    ran_out.swap(229)
    ran_out.at("13:09").tick("PRINTING", 0.42)
    return ran_out


def _finish(p, clock="15:00"):
    p.at(clock).tick("PRINTING", 0.99)
    p.tick("FINISHED", 1.0)
    return p


# =========================================================================== #
# The charge with no card                                                     #
# =========================================================================== #

def _held(p, sid, line, grams, why):
    """Spool `sid`'s grams alone wait, filled in on the uncharged-grams card, whose words and log
    line say why; the print's other spools are charged."""
    assert p.card is None and p.rest["unresolved_usage"] == {str(line): grams}, p.card or p.rest
    cause = p.rest["shortfall_causes"][str(line)]
    assert (cause["sid"], cause["known_order"], cause["words"]) == (sid, False, why), cause
    assert p.rest["shortfall_prefill"] == {str(line): grams}
    (said,) = p.said("FCC charged nothing to it yet")
    assert _shown(said) == (f"⚠️ {INDX}: {_named(why)} ('{FILE}'). FCC charged nothing to it yet: the grams wait on its "
                            "🛑 Review card, filled in. Check them before you Apply, or this print may be counted twice.")


def test_a_print_with_no_change_is_charged_as_it_was(p):
    _finish(p.tick("PRINTING", 0.10))
    assert (p.used(42), p.used(243), p.used(231)) == (1000.0, 175.32, 121.9)
    assert p.charged() == [f"37.8g from {WHITE} (Complete)", "75.3g from #243 Acme PETG (Black) (Complete)",
                           "21.9g from #231 Acme PETG (Gray) (Complete)"]
    # #42's record ran out: what it couldn't take waits on the uncharged-grams card, as before.
    assert p.card is None and p.rest["unresolved_usage"] == {"4": 46.48}


def test_an_answered_run_out_is_charged_to_both_spools_with_no_card(swapped):
    p = _finish(swapped)
    assert p.card is None and p.rest is None, (p.card, p.rest)
    assert (p.used(42), p.used(229), p.used(243), p.used(231)) == (992.28, 64.2, 175.32, 121.9)
    assert p.said("RCOI-5: auto-deducted") == [
        f"✔️ {INDX} RCOI-5: auto-deducted 30.1g from {WHITE} (Complete; up to ~42%, where you said it came off) "
        "[37.8g at start ➔ 7.7g remaining]",
        f"✔️ {INDX} RCOI-5: auto-deducted 54.2g from {SNOW} (Complete; from ~42% to the end) "
        "[990.0g at start ➔ 935.8g remaining]"]
    assert p.said("✅") == [f"✅ Completed-print deduct on {INDX} [RCOI-5, RCOI-7, RCOI-8]: 181.5g across "
                           f"4 spool(s) ('{FILE}')."]
    assert p.ledger["grams"] == 181.5 and "shortfall" not in p.ledger and "counted" not in p.ledger
    assert p.downloads == 1
    # The low-stock check gets all four spools.
    assert [d["sid"] for d in p.stock[0]] == [42, 229, 243, 231]


def test_the_printers_path_remnant_goes_to_the_spool_that_ran_out(swapped, monkeypatch):
    monkeypatch.setattr(print_deduct.config_loader, "load_config", lambda: {"path_filament_g": {INDX: 2.0}})
    p = _finish(swapped)
    assert (p.used(42), p.used(229)) == (994.28, 64.2)
    assert p.card is None and p.rest is None and p.ledger["grams"] == 183.5


def test_a_spool_taken_off_at_a_plain_pause_leaves_no_remnant(p, monkeypatch):
    monkeypatch.setattr(print_deduct.config_loader, "load_config", lambda: {"path_filament_g": {INDX: 2.0}})
    p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
    p.swap(229)
    p.at("13:10").tick("PRINTING", 0.42)
    _finish(p)
    assert (p.used(42), p.used(229), p.card, p.rest) == (992.28, 64.2, None, None)


@pytest.mark.parametrize("path_g", [0, 2.0])
def test_two_heads_changed_at_one_run_out_ask_which_spool_ran_out(ran_out, monkeypatch, path_g):
    """The printer stopped because #42 ran out, and #243 was changed for #300 while it waited. FCC
    has both down as run out: with a path value set, #243 was charged a remnant it never left."""
    monkeypatch.setattr(print_deduct.config_loader, "load_config", lambda: {"path_filament_g": {INDX: path_g}})
    ran_out.swap(229)
    ran_out.swap(300, pos=6)
    ran_out.at("13:09").tick("PRINTING", 0.42)
    p = _finish(ran_out)
    if path_g:
        _asks(p, "the spools on RCOI-5 and RCOI-7 changed at one run-out, and FCC can't tell which one ran out")
    else:
        assert (p.used(42), p.used(229), p.used(243), p.used(300)) == (992.28, 64.2, 131.6, 48.72)
        assert p.card is None and p.rest is None


def test_a_wrong_record_charges_the_whole_head_to_the_spool_that_was_on_it(ran_out):
    ran_out.swap(229, answer="out_of_date")
    ran_out.at("13:09").tick("PRINTING", 0.42)
    p = _finish(ran_out)
    assert (p.used(42), p.used(229), p.card, p.rest) == (962.2, 94.28, None, None)
    assert p.charged()[0] == f"84.3g from {SNOW} (Complete)"


def test_a_run_out_whose_resume_look_got_no_job_is_split_where_it_ran_out(p):
    """A pause at 42% with nothing changed, then a run-out at 70%; as the print goes on, the
    printer's job read fails once. #229 is scanned after that, and #42 is charged up to 70%."""
    p.spool(42)["used_weight"] = 0.0
    p.at("13:00").tick("PRINTING", 0.10)
    p.at("13:06").tick("PAUSED", 0.42)
    p.at("13:07").tick("PRINTING", 0.42)
    p.at("13:40").tick("ATTENTION", 0.70)
    p.job_read = False
    p.at("13:45").tick("PRINTING")
    p.job_read = True
    p.at("13:46").tick("PRINTING", 0.71)
    p.swap(229)
    _finish(p)
    assert (p.used(42), p.used(229), p.card, p.rest) == (58.0, 36.28, None, None)


def test_a_wrong_scan_put_right_changes_nothing(ran_out):
    """#229 was scanned onto RCOI-5 by mistake while the print ran on, nobody answered, and #42
    was scanned back: the print never stopped in between, so #42 is charged all of it."""
    _record_had(ran_out, 42, 0.0)
    ran_out.at("13:09").tick("PRINTING", 0.42)
    ran_out.at("13:20").load(229)
    ran_out.at("13:21").tick("PRINTING", 0.50)
    ran_out.load(42)
    p = _finish(ran_out)
    assert (p.used(42), p.used(229), p.card, p.rest) == (84.28, 10.0, None, None)


@pytest.mark.parametrize("second", ["at the stop", "as it prints on"])
def test_a_scan_that_takes_the_place_of_the_one_before_brings_its_own_weight(ran_out, second):
    """#229 was scanned by mistake and #300 after it, neither answered: the one swap FCC kept of the two said
    that #300 had used what #229 had."""
    p = ran_out
    p.load(229)
    if second == "as it prints on":
        p.at("13:09").tick("PRINTING", 0.42)
        p.at("13:12").tick("PRINTING", 0.50).at("13:13")
    p.load(300)
    p.at("13:32").tick("PRINTING", 0.50)
    ev, = print_monitor._PRINT_TRACKER[INDX]["swap_log"]
    assert (ev["from_sid"], ev["to_sid"], ev["to_used"]) == (42, 300, 5.0)
    assert ev["to_used_at"] == p.at("13:08" if second == "at the stop" else "13:13").now


def test_two_heads_changed_and_both_answered(ran_out):
    ran_out.swap(229)
    ran_out.swap(300, pos=6)
    ran_out.at("13:09").tick("PRINTING", 0.42)
    p = _finish(ran_out)
    assert p.card is None and p.rest is None
    assert (p.used(42), p.used(229), p.used(243), p.used(300)) == (992.28, 64.2, 131.6, 48.72)
    assert p.ledger["grams"] == 181.5


def test_the_figures_come_from_the_prints_own_file(swapped, monkeypatch):
    """The real download and walk of a made-up file, in place of given figures."""
    _stop([swapped._ctx.pop()])          # _compute_cancel_usage runs for real
    turn = "T4\nG1 E1\nT6\nG1 E1\nT7\nG1 E1\n"
    text = ("M83\n" + turn * 60 + "; filament used [mm] = 0, 0, 0, 0, 60, 0, 60, 60\n"
            "; filament used [g] = 0, 0, 0, 0, 60.0, 0, 75.32, 21.9\n")

    def _fetch(_ip, _key, _file, fraction, extra_fractions=None):
        return dict({"gcode": text, "fraction": fraction},
                    **({"fractions": list(extra_fractions)} if extra_fractions else {}))
    monkeypatch.setattr(prusalink_api, "fetch_cancel_gcode", _fetch)
    p = _finish(swapped)
    first = round(prusalink_api.measure_filament_usage(text, [0.42])["partials"][0][4], 2)
    assert 20 < first < 30
    assert p.used(42) == pytest.approx(962.2 + first, abs=0.02)
    assert p.used(229) == pytest.approx(10.0 + 60.0 - first, abs=0.02)
    assert p.card is None and p.rest is None and p.ledger["grams"] == pytest.approx(157.22, abs=0.02)


def test_the_answer_rides_a_restart_and_the_download_queue(swapped):
    """FCC restarts after the answer, and the printer's screen then holds the file: the queued
    charge still knows every answer."""
    saved = json.loads(json.dumps(print_tracker_store.load()))
    print_monitor._PRINT_TRACKER.clear()
    print_monitor._PRINT_TRACKER.update(saved)
    swapped.no_file = True
    p = _finish(swapped)
    assert p.used(42) == 962.2 and p.card is None and p.ledger is None
    (queued,) = cancel_fetch_store.list_pending()
    assert [ev["asked"] for ev in queued["swap_log"]] == ["came_off"]
    p.no_file = False
    out = print_deduct.deduct_completed_print(
        INDX, queued["filename"], queued["job_id"], **{k: queued.get(k) for k in ("start_spools", "swap_log",
                                                                                 "end_heads")})
    assert out["status"] == "deducted"
    assert (p.used(42), p.used(229), p.card, p.rest) == (992.28, 64.2, None, None)


def test_a_print_is_charged_once_however_often_its_end_is_seen(swapped):
    p = _finish(swapped)
    before = {s: p.used(s) for s in (42, 229, 243, 231)}
    out = print_deduct.deduct_completed_print(INDX, FILE, JOB, start_spools={"4": 42}, swap_log=[
        dict(position=4, progress=0.42, from_sid=42, to_sid=229, asked="came_off")])
    assert out["reason"] == "already deducted"
    assert before == {s: p.used(s) for s in (42, 229, 243, 231)}


# =========================================================================== #
# The old spool, weighed                                                      #
# =========================================================================== #

def test_the_old_spool_weighed_after_it_came_off_is_left_alone(swapped):
    swapped.at("13:21").weigh(42, 6.0)
    p = _finish(swapped)
    assert (p.used(42), p.used(229)) == (994.0, 64.2)
    assert p.card is None and p.rest is None, (p.card, p.rest)
    assert [(c, m) for c, m, _h in p.log if "⚖️" in m] == [
        ("WARNING", f"⚖️ {INDX} RCOI-5: {WHITE} wasn't charged. It left RCOI-5 at a swap (at 13:06) and was weighed "
                    "on Quick-Weigh at 13:21, after its share of this print ended, so the scale already counted its "
                    "30.1 g.")]
    assert p.ledger["grams"] == 151.42 and p.ledger["counted"] == 30.08 and "shortfall" not in p.ledger
    assert p.said("✅") == [f"✅ Completed-print deduct on {INDX} [RCOI-5, RCOI-7, RCOI-8]: 151.4g across "
                           f"3 spool(s) ('{FILE}')."]


def test_weighed_at_the_pause_before_the_new_one_was_scanned_counts_too(ran_out):
    """The print stood still from 13:06: a scale reading at 13:07 has the whole share."""
    ran_out.at("13:07").weigh(42, 6.0)
    ran_out.at("13:08").swap(229)
    ran_out.at("13:09").tick("PRINTING", 0.42)
    p = _finish(ran_out)
    assert (p.used(42), p.used(229), p.card, p.rest) == (994.0, 64.2, None, None)


def test_only_the_old_spool_to_charge_and_it_was_weighed(swapped):
    """A one-colour print whose new spool printed nothing worth charging: still settled."""
    swapped.usage, swapped.figures = {4: 30.08}, {0.42: {4: 30.08}}
    swapped.at("13:21").weigh(42, 6.0)
    p = _finish(swapped)
    assert (p.used(42), p.used(229), p.card, p.rest) == (994.0, 10.0, None, None)
    assert p.ledger["grams"] == 0 and p.ledger["counted"] == 30.08
    assert not p.said("✅")


def test_zeroed_through_the_real_weigh_route(swapped):
    """What a run-out ends with at Derek's: the old spool saved at 0 g, which archives it."""
    r = app_module.app.test_client().post("/api/spool/update", json={
        "id": 42, "updates": {"used_weight": 1000.0}, "source": "Quick-Weigh"})
    assert r.get_json()["status"] == "success", r.get_json()
    assert swapped.spool(42)["archived"] is True
    p = _finish(swapped)
    assert (p.used(42), p.used(229), p.card, p.rest) == (1000.0, 64.2, None, None)
    assert len(p.said("wasn't charged. It left RCOI-5")) == 1


def test_another_prints_charge_since_is_no_weighing(swapped):
    """#42 went on to print elsewhere, and FCC charged it: its share here is still owed."""
    swapped.at("13:30").spool(42)["used_weight"] = 966.2
    weigh_stamps.note_charge(42, 4.0)
    p = _finish(swapped)
    assert (p.used(42), p.used(229), p.card) == (996.28, 64.2, None)


# =========================================================================== #
# A weight that changed while the spool was on the head                       #
# =========================================================================== #

def test_the_new_spool_weighed_while_it_was_on_the_head(swapped):
    """#229 went on at 42%. While the print ran on it was weighed, with no scan: the scale counted a
    part of its share, and FCC doesn't know how much."""
    swapped.at("13:41").weigh(229, 962.0)
    _asks(_finish(swapped), "#229 was weighed on Quick-Weigh at 13:41, while FCC had it on RCOI-5")


def test_the_new_spool_weighed_at_a_later_stop_owes_only_what_it_printed_after(swapped):
    """Weighed at the stop at 70% and put straight back: the scale counted its 27.92 g up to there."""
    swapped.at("13:40").tick("PAUSED", 0.70)
    swapped.at("13:41").weigh(229, 962.0)
    p = _finish(swapped.at("13:43").tick("PRINTING", 0.70))
    assert p.card is None and p.rest is None and p.ledger["grams"] == 153.58
    assert (p.used(42), p.used(229)) == (992.28, 64.28)
    assert p.said("weren't charged") == [
        f"⚖️ {INDX} RCOI-5: 27.9 g of {SNOW} weren't charged. It was weighed on Quick-Weigh at 13:41, during the "
        "print, so the scale already counted them."]


def test_the_new_spool_weighed_before_the_print_went_on_is_no_doubt(ran_out):
    ran_out.swap(229)
    ran_out.at("13:08:30").weigh(229, 988.0)
    ran_out.at("13:09").tick("PRINTING", 0.42)
    p = _finish(ran_out)
    assert (p.used(42), p.used(229), p.card, p.rest) == (992.28, 66.2, None, None)


def test_the_old_spools_weight_typed_elsewhere_before_the_new_one_was_scanned(p):
    """At a pause from the menu FCC reads no heads, so #42's weight, typed on Spoolman's own page
    before #229 is scanned, shows only against what it had used when the print began."""
    p.tick("PRINTING", 0.10)
    p.at("13:06").tick("PAUSED", 0.42)
    p.at("13:07").spool(42)["used_weight"] = 992.28
    p.at("13:08").swap(229)
    p.at("13:09").tick("PRINTING", 0.42)
    _asks(_finish(p), "#42 changed weight while it was on RCOI-5, and FCC can't tell whether that counted this "
                      "print")


def test_the_new_spools_weight_typed_elsewhere_while_it_printed(swapped):
    swapped.at("14:00").spool(229)["used_weight"] = 40.0
    _asks(_finish(swapped), "#229 changed weight while it was on RCOI-5, and FCC can't tell whether that counted "
                            "this print")


def test_the_new_spool_weighed_at_the_pause_and_its_weight_typed_elsewhere_later(ran_out):
    """Its weight starts from the scale's word at the pause, so the change after that shows."""
    ran_out.swap(229)
    ran_out.at("13:08:30").weigh(229, 970.0)
    ran_out.at("13:09").tick("PRINTING", 0.42)
    ran_out.at("13:41").spool(229)["used_weight"] = 57.92
    _asks(_finish(ran_out), "#229 changed weight while it was on RCOI-5, and FCC can't tell whether that counted "
                            "this print")


def test_another_prints_charge_while_it_was_on_the_head_is_no_doubt(p):
    p.tick("PRINTING", 0.10)
    p.at("13:02").spool(42)["used_weight"] = 966.2
    weigh_stamps.note_charge(42, 4.0)
    p.at("13:06").tick("PAUSED", 0.42)
    p.at("13:08").swap(229)
    p.at("13:09").tick("PRINTING", 0.42)
    p.at("13:20").spool(229)["used_weight"] = 13.0
    weigh_stamps.note_charge(229, 3.0)
    _finish(p)
    assert (p.used(42), p.used(229), p.card, p.rest) == (996.28, 67.2, None, None)


@pytest.fixture
def weighed_first(p):
    """#229 was on RCOI-5 all along, and FCC had #42 there. At a pause it is weighed, then scanned to
    put the record right: the scale has counted the 30.08 g it had printed."""
    p.tick("PRINTING", 0.10)
    p.at("13:06").tick("PAUSED", 0.42)
    p.at("13:07").weigh(229, 959.92)
    p.change = p.at("13:08").load(229)
    p.told = p.answer(p.change, "out_of_date")["msg"]
    p.at("13:09").tick("PRINTING", 0.42)
    return p


def test_a_wrong_record_about_a_spool_weighed_at_that_stop_charges_only_the_rest(weighed_first):
    p = _finish(weighed_first)
    assert p.told == ("RCOI-5: #229 was on it all along in job 1142 (FCC had #42). It was weighed at 13:07, and the "
                      "scale counted what it had printed by then: FCC charges #229 the rest.")
    assert (p.used(42), p.used(229), p.card, p.rest) == (962.2, 94.28, None, None)
    assert p.said("⚖️") == [
        f"⚖️ {INDX} RCOI-5: 30.1 g of {SNOW} weren't charged. It was weighed on Quick-Weigh at 13:07, during the "
        "print, so the scale already counted them."]
    assert len(p.said("with the same spool on every head")) == 1 and not p.said("told about")


def test_a_wrong_record_about_a_spool_weighed_earlier_in_the_print_asks(p):
    p.tick("PRINTING", 0.10)
    p.at("13:02").tick("PAUSED", 0.20)
    p.at("13:03").weigh(229, 975.0)
    p.at("13:04").tick("PRINTING", 0.20)
    p.at("13:06").tick("PAUSED", 0.42)
    told = p.at("13:08").swap(229, answer="out_of_date")["msg"]
    assert told.endswith(" It was weighed at 13:03, while it was on RCOI-5, so the print's review asks how much of "
                         "this print that counted."), told
    p.at("13:09").tick("PRINTING", 0.42)
    card = _asks(_finish(p), "#229 was weighed on Quick-Weigh at 13:03, while it was on RCOI-5")
    assert [(r["sid"], r["grams"]) for r in card["spools"] if r["position"] == 4] == [(229, 84.28)]


def test_a_cancelled_print_is_filled_in_with_what_that_weighing_didnt_count(weighed_first):
    weighed_first.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p = weighed_first.at("13:40").tick("PRINTING", 0.70)
    p.tick("STOPPED", 0.70)
    (row,) = [r for r in p.card["spools"] if r["position"] == 4]
    assert (row["sid"], row["grams"], row["prefill"], row["weighed"]["known_order"]) == (229, 58.0, 27.92, True)
    assert row["weighed"]["again"] and row["weighed"]["words"] == (
        "#229 was weighed on Quick-Weigh at 13:07, during this print: the scale already counted the 30.08 g it had "
        "printed by then, so only the 27.92 g it printed after that is filled in"), "it never left its toolhead"


def test_undo_takes_the_weighed_spools_answer_back_too(weighed_first):
    p = weighed_first
    assert print_monitor.take_back_head_change(INDX, JOB, p.change["key"]) == "taken_back"
    entry = print_monitor._PRINT_TRACKER[INDX]
    assert not entry.get("swap_log") and entry["start_spools"]["4"] == 42
    assert entry["start_used"]["4"]["sid"] == 42 and entry["start_used"]["4"]["used"] == 962.2


# ... and weighed only after the answer: what the scale had counted was charged again, with no card.

@pytest.fixture
def told_first(p):
    """#229 was on RCOI-5 all along, and FCC had #42 there: put right at the pause, at 13:07."""
    p.tick("PRINTING", 0.10)
    p.at("13:06").tick("PAUSED", 0.42)
    p.change = p.at("13:07").load(229)
    p.answer(p.change, "out_of_date")
    return p


@pytest.mark.parametrize("fcc", ["stays up", "restarts"])
def test_one_weighed_at_that_stop_after_the_answer_is_charged_only_the_rest(told_first, fcc):
    p = told_first
    p.at("13:08").weigh(229, 959.92)
    if fcc == "restarts":
        _down(p, "13:09", "PRINTING", 0.42)
    else:
        p.at("13:09").tick("PRINTING", 0.42)
    _finish(p)
    assert (p.used(42), p.used(229), p.card, p.rest) == (962.2, 94.28, None, None)
    assert p.said("⚖️") == [
        f"⚖️ {INDX} RCOI-5: 30.1 g of {SNOW} weren't charged. It was weighed on Quick-Weigh at 13:08, during the "
        "print, so the scale already counted them."]


@pytest.mark.parametrize("weighed", ["13:07:30", "13:08"], ids=["before it is undone", "after"])
def test_a_wrong_label_undone_meanwhile_leaves_that_weighing_known(told_first, weighed):
    """#300's label is read onto RCOI-5 by mistake at 13:07:20, and undone at 13:07:40."""
    p = told_first
    wrong = p.at("13:07:20").load(300)
    if weighed < "13:07:40":
        p.at(weighed).weigh(229, 959.92)
    p.at("13:07:40").put(300, "CR-CT-2-R1")
    p.put(229, "RCOI-5")
    assert print_monitor.take_back_head_change(INDX, JOB, wrong["key"]) == "dropped"
    if weighed > "13:07:40":
        p.at(weighed).weigh(229, 959.92)
    p.at("13:09").tick("PRINTING", 0.42)
    _finish(p)
    assert (p.used(42), p.used(229), p.card, p.rest) == (962.2, 94.28, None, None), p.card


def test_that_weighing_is_no_other_spools(told_first):
    """#243 took #229's place on Spoolman's own page, at the next stop. A label read after that, and undone, says nothing of #229."""
    p = told_first.at("13:09").tick("PRINTING", 0.42)
    p.at("13:40").tick("PAUSED", 0.70)
    p.put(229, "CR-CT-2-R1")
    p.put(243, "RCOI-5")
    p.at("13:42").tick("PRINTING", 0.70).at("13:43")
    wrong = p.load(300)
    assert wrong["from_sid"] == 243 and print_monitor.take_back_head_change(INDX, JOB, wrong["key"]) == "dropped"
    known = print_monitor._PRINT_TRACKER[INDX]["answered_heads"]["4"]
    assert known["sid"] == 243 and "if_weighed" not in known


@pytest.mark.parametrize("printer", ["stands", "prints"])
def test_one_weighed_later_in_the_print(told_first, printer):
    """At a stop FCC saw, the scale counted what it had printed by then; else it asks."""
    p = told_first.at("13:09").tick("PRINTING", 0.42)
    p.at("13:40").tick("PAUSED" if printer == "stands" else "PRINTING", 0.70)
    p.at("13:41").weigh(229, 932.0)
    p.at("13:42").tick("PRINTING", 0.70)
    _finish(p)
    if printer == "prints":
        _asks(p, "#229 was weighed on Quick-Weigh at 13:41, while it was on RCOI-5", counted=30.08, by="13:06")
        return
    assert (p.card, p.rest, p.used(229), p.ledger["grams"]) == (None, None, 94.28, 123.5)
    assert p.said("weren't charged") == [
        f"⚖️ {INDX} RCOI-5: 58.0 g of {SNOW} weren't charged. It was weighed on Quick-Weigh at 13:41, during the "
        "print, so the scale already counted them."]


def test_one_weighed_right_before_fcc_went_down_till_the_print_had_ended(told_first):
    """FCC never looked between the weighing and its own restart, and took the print as one with no
    change: all 84.28 g were charged on top of a scale that had 30.08 g of them."""
    p = told_first
    p.at("13:08").weigh(229, 959.92)
    _down(p, "15:00", "FINISHED", 1.0)
    _asks(p, "#229 was weighed on Quick-Weigh at 13:08, while it was on RCOI-5", counted=30.08, by="13:06")


def test_a_print_cancelled_at_the_stop_it_was_put_right_and_weighed_at(told_first):
    told_first.at("13:08").weigh(229, 959.92)
    told_first.usage = {4: 30.08, 6: 40.0, 7: 10.0}
    p = told_first.at("13:20").tick("STOPPED", 0.42)
    row = _row(p, 229)
    assert (row["grams"], row["prefill"], row["weighed"]["known_order"]) == (30.08, 0.0, True), row
    assert row["weighed"]["words"] == (
        "#229 was weighed on Quick-Weigh at 13:08, during this print: the scale already counted the 30.08 g it had "
        "printed by then, so only the 0.00 g it printed after that is filled in")


def test_one_put_right_and_weighed_that_ran_out_later(told_first):
    p = told_first
    p.at("13:08").weigh(229, 959.92)
    p.at("13:09").tick("PRINTING", 0.42).at("13:40").tick("ATTENTION", 0.70)
    p.at("13:41").swap(300)
    p.at("13:42").tick("PRINTING", 0.70)
    before = p.used(300)
    _finish(p)
    assert (p.used(42), p.used(229), round(p.used(300) - before, 2), p.card) == (962.2, 68.0, 26.28, None)


@pytest.mark.parametrize("end", ["finished", "cancelled"])
@pytest.mark.parametrize("scanned", ["at the stop", "as it prints on"])
def test_one_put_right_and_weighed_that_came_off_at_that_stop(told_first, scanned, end):
    """#300 is scanned before the print goes on or right after, at the same percent. A card's row
    said nothing of the weighing then: 30.08 g the scale had, to be charged again (random print 7150)."""
    p = told_first
    p.at("13:08").weigh(229, 959.92)
    if scanned == "as it prints on":
        p.at("13:09").tick("PRINTING", 0.42)
    before = p.used(300)
    p.at("13:10").swap(300)
    p.at("13:11").tick("PRINTING", 0.42)
    if end == "finished":
        _finish(p)
        assert (p.used(229), round(p.used(300) - before, 2), p.card, p.rest) == (40.08, 54.2, None, None)
        return
    p.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p.at("13:40").tick("PRINTING", 0.70).tick("STOPPED", 0.70)
    row = _row(p, 229)
    assert (row["grams"], row["prefill"], (row.get("weighed") or {}).get("known_order")) == (30.08, 0.0, True), row
    assert row["weighed"]["words"] == (
        "#229 left RCOI-5 at a swap (at 13:06) and was weighed on Quick-Weigh at 13:08, after its share of this print "
        "ended, so the scale already counted its 30.08 g")


def test_a_change_put_right_whose_spool_is_weighed_after(p):
    """#300 went on at 13:03, FCC was told: then that it was #229 since then."""
    p.tick("PRINTING", 0.10).at("13:02").tick("PAUSED", 0.20)
    p.figures[0.20] = {4: 14.32, 6: 20.0, 7: 5.0}
    p.at("13:03").swap(300)
    p.at("13:04").tick("PRINTING", 0.20).at("13:06").tick("PAUSED", 0.42)
    p.at("13:07").swap(229, answer="out_of_date")
    p.at("13:08").weigh(229, 959.92)
    was = p.at("13:09").tick("PRINTING", 0.42).used(300)
    _finish(p)
    assert (round(p.used(42) - 962.2, 2), p.used(229), p.used(300), p.card) == (14.32, 94.28, was, None)


def _card_words(p):
    """All a card and its line say of the heads it can't split."""
    said = [_shown(m) for m in p.said(" review")]
    return " | ".join([*(p.card.get("unresolved_notes") or {}).values(), *said])


@pytest.mark.parametrize("end", ["finished", "cancelled"])
def test_a_file_with_no_figures_never_makes_that_weighing_a_change(told_first, end):
    """"RCOI-5's spool was swapped during the print (#229 to #229 at ~42%). Pick the spool it used,
    or weigh both": it was on it all along."""
    p, all_of_it = told_first, 84.28 if end == "finished" else 58.0
    p.at("13:08").weigh(229, 959.92)
    p.at("13:09").tick("PRINTING", 0.42)
    p.figures = {}
    if end == "finished":
        _asks(_finish(p), "#229 was weighed on Quick-Weigh at 13:08, while FCC had it on RCOI-5")
        assert p.card["changed_positions"] == []
    else:
        p.usage = {4: 58.0, 6: 52.7, 7: 15.3}
        p.at("13:40").tick("PRINTING", 0.70).tick("STOPPED", 0.70)
    row = _row(p, 229)
    assert (row["grams"], row["prefill"], row["weighed"]["during"]) == (all_of_it, all_of_it, True), row
    assert row["weighed"]["words"] == "#229 was weighed on Quick-Weigh at 13:08, while FCC had it on RCOI-5"
    assert "swapped" not in _card_words(p) and not p.card.get("unresolved_usage"), p.card


def test_nor_beside_a_change_there_was(p):
    p.tick("PRINTING", 0.10).at("13:02").tick("PAUSED", 0.20)
    p.at("13:03").swap(300)
    p.at("13:04").tick("PRINTING", 0.20).at("13:06").tick("PAUSED", 0.42)
    p.at("13:07").swap(229, answer="out_of_date")
    p.at("13:08").weigh(229, 959.92)
    p.at("13:09").tick("PRINTING", 0.42)
    p.figures = {}
    _asks(_finish(p), "the print's file gave no figures for where the spools changed")
    words = _card_words(p)
    assert "RCOI-5's spool was swapped during the print (#42 to #229 at ~20%), but FCC couldn't split its grams at " \
           "the swap: split the 84.28 g between them, or put it all on one." in words, words
    assert "#229 to #229" not in words


def test_nor_with_another_spool_on_the_head_at_the_end(told_first):
    p = told_first
    p.at("13:08").weigh(229, 959.92)
    p.at("13:09").tick("PRINTING", 0.42)
    p.put(229, "CR-CT-2-R1")
    p.put(300, "RCOI-5")
    _asks(_finish(p), "#300 was on RCOI-5 when the print ended, and you had named #229")
    words = _card_words(p)
    assert "FCC saw #229 when the print started and #300 when the print ended, but not when it changed: split the " \
           "84.28 g between them, or put it all on one." in words, words
    assert "swapped" not in words and p.card["changed_positions"] == [4]


@pytest.mark.parametrize("then", ["PAUSED", "PRINTING"])
def test_undo_after_that_weighing_takes_the_answer_back(told_first, then):
    p = told_first
    p.at("13:08").weigh(229, 959.92)
    p.at("13:09").tick(then, 0.42)
    assert print_monitor.head_change_answer(INDX, JOB, p.change["key"])["whole"] is True
    assert print_monitor.take_back_head_change(INDX, JOB, p.change["key"]) == "taken_back"
    entry = print_monitor._PRINT_TRACKER[INDX]
    assert not entry.get("swap_log") and entry["start_spools"]["4"] == 42
    p.at("13:10").tick("PRINTING", 0.42)
    again = [ev for ev in entry.get("swap_log") or [] if ev["from_sid"] == ev["to_sid"]]
    assert not again, "put down again once the answer was gone"


# =========================================================================== #
# A spool that came back to its head                                          #
# =========================================================================== #

@pytest.fixture
def back_on(p):
    """#42, a full spool here, came off at 42% for #229; the print stops again at 70%, at
    13:40, for a test to put it back on at 13:42."""
    p.spool(42)["used_weight"] = 0.0
    p.at("13:00").tick("PRINTING", 0.10)
    p.at("13:06").tick("PAUSED", 0.42)
    p.at("13:08").swap(229)
    p.at("13:09").tick("PRINTING", 0.42)
    p.at("13:40").tick("PAUSED", 0.70)
    return p.at("13:42")


def test_a_spool_that_came_back_is_charged_both_its_stretches_in_one_line(back_on):
    back_on.swap(42)
    back_on.at("13:43").tick("PRINTING", 0.70)
    p = _finish(back_on)
    # 30.08 g up to 42%, 26.28 g from 70% on; #229 the 27.92 g between.
    assert p.card is None and (p.used(229), p.used(42)) == (37.92, 56.36)
    assert p.charged()[:2] == [f"56.4g from {WHITE} (Complete; up to ~42% and from ~70% to the end)",
                               f"27.9g from {SNOW} (Complete; ~42% to ~70%, where you said it came off)"]


def test_one_weighed_before_it_went_back_on_owes_only_what_it_printed_after(back_on):
    back_on.at("13:21").weigh(42, 60.0)
    back_on.at("13:42").swap(42)
    back_on.at("13:43").tick("PRINTING", 0.70)
    p = _finish(back_on)
    assert p.card is None and p.used(42) == round(940.0 + 26.28, 2)
    assert p.said("⚖️") == [
        f"⚖️ {INDX} RCOI-5: 30.1 g of {WHITE} weren't charged. It left RCOI-5 at a swap (at 13:06) and was weighed "
        "on Quick-Weigh at 13:21, before it went back on, so the scale already counted them."]
    assert p.ledger["counted"] == 30.08


def test_a_print_fcc_never_saw_go_on_went_on_after_the_scan_at_its_stop(back_on):
    """Weighed at the stop and scanned back there; the print ends before FCC looks again. A card
    opened for a weighing "after it went back on", which it wasn't."""
    back_on.weigh(42, 60.0)
    back_on.at("13:45").swap(42)
    p = back_on.at("13:46").tick("FINISHED", 1.0)
    assert p.card is None and (p.used(42), p.used(229)) == (round(940.0 + 26.28, 2), 37.92)
    assert p.ledger["counted"] == 30.08


@pytest.mark.parametrize("end", ["finished", "cancelled"])
def test_a_wrong_scan_at_a_later_stop_never_hides_that_it_was_weighed(back_on, end):
    """#42 was weighed at 13:21, off its head. At the stop at 70% its label is scanned by mistake,
    then #229's again: its share still ended at 13:06. A cancelled print's card said nothing."""
    back_on.at("13:21").weigh(42, 969.92)
    back_on.at("13:41").swap(42)
    back_on.at("13:42").swap(229)
    back_on.at("13:43").tick("PRINTING", 0.70)
    if end == "finished":
        p = _finish(back_on)
        assert p.card is None and (p.used(42), p.used(229)) == (30.08, 64.2)
        return
    back_on.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p = back_on.tick("STOPPED", 0.70)
    assert "weighed" not in _row(p, 229)
    row = _row(p, 42)
    assert (row["grams"], row["prefill"], row["weighed"]["known_order"]) == (30.08, 0.0, True), row
    assert row["weighed"]["words"] == (
        "#42 left RCOI-5 at a swap (at 13:06) and was weighed on Quick-Weigh at 13:21, after its share of this print "
        "ended, so the scale already counted its 30.08 g")


def test_one_that_came_off_twice_at_one_percent_left_at_the_first(swapped):
    """#42, weighed as #229 prints, goes back on at a stop at the same 42%, and off again for #300."""
    p = swapped
    p.at("13:10").weigh(42, 7.72)
    p.at("13:11").tick("PAUSED", 0.42)
    p.at("13:12").swap(42)
    p.at("13:13").swap(300)
    p.at("13:14").tick("PRINTING", 0.42)
    p.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p.at("13:40").tick("PRINTING", 0.70).tick("STOPPED", 0.70)
    row = _row(p, 42)
    assert (row["grams"], row["prefill"], (row.get("weighed") or {}).get("known_order")) == (30.08, 0.0, True), row
    assert row["weighed"]["words"].startswith("#42 left RCOI-5 at a swap (at 13:06) and was weighed on Quick-Weigh at 13:10")


# --------------------------------------------------------------------------- #
# ... or went to another one                                                  #
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("weighed", ["on the way", "later", "never"])
@pytest.mark.parametrize("first", ["the head it went to", "the head it left"])
def test_a_spool_moved_to_another_head_is_never_said_to_have_left(ran_out, first, weighed):
    """#42 ran out on RCOI-5, #243 came over from RCOI-7 for it, and #300 went on there. With
    RCOI-5 scanned first, #243's row said it had left at a swap, weighed "after its share of this
    print ended": 0 g filled in, over the 54.2 g it printed on RCOI-5. Weighed later, with RCOI-7
    scanned first, its row had no mark at all."""
    p = ran_out
    for sid, pos in ((243, 4), (300, 6)) if first == "the head it went to" else ((300, 6), (243, 4)):
        p.swap(sid, pos=pos)
    if weighed == "on the way":
        p.at("13:08:20").weigh(243, 868.4)
    p.at("13:09").tick("PRINTING", 0.42)
    if weighed == "later":
        p.at("13:30").weigh(243, 860.0)
    _finish(p)
    row, mark = _row(p, 243), _row(p, 243).get("weighed")
    # 31.6 g on RCOI-7 up to 42%, and 54.2 g on RCOI-5 from there.
    assert row["grams"] == 85.8 and set(p.card["swap_left_at"]) == {"42"}
    if weighed == "never":
        assert mark is None
    elif weighed == "on the way":
        assert (row["prefill"], mark["known_order"]) == (54.2, True), row
        assert mark["words"] == (
            "#243 left its head at a swap (at 13:06) and was weighed on Quick-Weigh at 13:08, before it went on "
            "another (at 13:09): the scale already counted its 31.60 g before that swap, so only the 54.20 g it "
            "printed after that is filled in")
    else:
        assert (row["prefill"], mark["known_order"]) == (54.2, False), row
        assert mark["words"] == (
            "#243 was weighed on Quick-Weigh at 13:30, after it went back on its head: the scale counted the 31.60 g "
            "it had printed by 13:06, and FCC can't tell how much of the other 54.20 g, which are filled in")


@pytest.mark.parametrize("weighed", ["before it went there", "back on its own"])
@pytest.mark.parametrize("end", ["finished", "cancelled"])
def test_one_lent_to_another_head_warns_on_its_own_heads_row(swapped, end, weighed):
    """#243 went from RCOI-7 to RCOI-5 at 70% and back at 85%. A spool on two heads isn't split, so
    RCOI-7's row has all its grams, which it filled in with no word of a weighing before that
    (random prints), and with 0 g, "after its share of this print ended", for one after it."""
    p = swapped
    p.figures[0.85] = {4: 70.0, 6: 64.0, 7: 18.6}
    if weighed == "before it went there":
        p.at("13:20").weigh(243, 850.0)
    p.at("13:40").tick("PAUSED", 0.70).at("13:41").swap(243)
    p.at("13:42").tick("PRINTING", 0.70).at("13:50").tick("PAUSED", 0.85).at("13:51").swap(300)
    p.load(243, 6)          # FCC has it down there all along, so nothing is asked
    p.at("13:52").tick("PRINTING", 0.85)
    if weighed == "back on its own":
        p.at("13:55").weigh(243, 850.0)
    if end == "finished":
        _finish(p)
    else:
        p.usage = {4: 72.0, 6: 66.0, 7: 19.0}
        p.at("14:00").tick("PRINTING", 0.88).tick("STOPPED", 0.88)
    row, at = _row(p, 243), "13:20" if weighed == "before it went there" else "13:55"
    assert row["weighed"]["words"] == f"#243 was weighed on Quick-Weigh at {at}, during this print", row
    assert not row["weighed"]["known_order"] and row["prefill"] == row["grams"] == p.usage[6], row


@pytest.mark.parametrize("end", ["finished", "cancelled"])
def test_one_moved_to_another_head_whose_first_stands_empty_has_left_that_one(swapped, end):
    """#229 printed on RCOI-5, went to RCOI-7 at the stop at 70% (RCOI-5 stayed empty), and came off
    there at 85%. Weighed after that, its row had no mark: FCC took it for still on RCOI-5."""
    p = swapped
    p.figures[0.85] = {4: 58.0, 6: 64.0, 7: 18.6}
    p.at("13:40").tick("PAUSED", 0.70).at("13:41").swap(229, pos=6)
    p.at("13:42").tick("PRINTING", 0.70).at("13:50").tick("PAUSED", 0.85)
    p.at("13:51").swap(300, pos=6)
    p.at("13:52").weigh(229, 950.78)
    p.at("13:53").tick("PRINTING", 0.85)
    p.usage = {4: 58.0, 6: 75.32, 7: 21.9} if end == "finished" else {4: 58.0, 6: 68.0, 7: 20.0}
    if end == "finished":
        _finish(p)
    else:
        p.at("13:58").tick("PRINTING", 0.90).tick("STOPPED", 0.90)
    assert p.card["swap_left_at"].keys() == {"42", "243", "229"}, p.card["swap_left_at"]
    row = _row(p, 229)
    assert (row["prefill"], (row.get("weighed") or {}).get("known_order")) == (0.0, True), row
    assert " at a swap (at 13:50) and was weighed on Quick-Weigh at 13:52, after its share" in row["weighed"]["words"]


# =========================================================================== #
# What still asks, and why                                                    #
# =========================================================================== #

def _named(words):
    """`words` as a line shows them, the swatches aside: each spool by its number and name."""
    return re.sub(r"#(\d+)", lambda m: f"#{m[1]} Acme PETG ({NAMES[int(m[1])]})", words)


def _shown(line):
    return html.unescape(re.sub(r"<[^>]+>", "", line))


def _record_had(p, sid, used):
    """Spool `sid`'s record had `used` grams used at every read of it since the print began."""
    p.spool(sid)["used_weight"] = used
    with print_monitor._PRINT_TRACKER_LOCK:
        entry = print_monitor._PRINT_TRACKER[INDX]
        for had in entry["start_used"].values():
            if str(had["sid"]) == str(sid):
                had["used"] = used
        for ev in entry.get("swap_log") or []:
            for side in [s for s in ("from", "to") if str(ev[f"{s}_sid"]) == str(sid)]:
                ev[f"{side}_used"] = used
            if str(ev["from_sid"]) == str(sid) and ev.get("on_used") is not None:
                ev["on_used"] = used


def _asks(p, why, shown=None, counted=0.0, by=None):
    """Nothing was charged, and the card and its line say why FCC still asks. `counted`: the grams
    of the marked spool the scale surely has, printed `by` then, left out of its box."""
    assert p.card is not None and p.card["asks_because"] == why, p.card
    assert p.ledger is None and not p.said("auto-deducted")
    (line,) = p.said("still asks")
    assert _shown(line).endswith(" You answered at a change during this print, but FCC still asks: "
                                 f"{shown or _named(why)}."), line
    # A spool whose weight is the reason has its row marked too, what the scale may not have filled
    # in: the card said "Just Confirm" over a row that would count it twice.
    marked = {r["sid"]: r["weighed"] for r in p.card["spools"]
              if (r.get("weighed") or {}).get("during") or (r.get("weighed") or {}).get("unseen")}
    assert set(marked) == ({int(re.match(r"#(\d+)", why)[1])} if "weigh" in why else set()), marked
    for r in (r for r in p.card["spools"] if r["sid"] in marked):
        rest = round(r["grams"] - counted, 2)
        assert r["prefill"] == rest and not r["weighed"]["known_order"], r
        if r["weighed"].get("during"):
            assert r["weighed"]["words"] == why + (
                f": the scale counted the {counted:.2f} g it had printed by {by}, and FCC can't tell how much of the "
                f"other {rest:.2f} g, which are filled in" if counted else ""), r
    return p.card


def test_a_change_with_no_answer_opens_the_card_as_it_did(ran_out):
    ran_out.load(229)
    ran_out.at("13:09").tick("PRINTING", 0.42)
    p = _finish(ran_out)
    assert p.card["kind"] == "spool_changed" and "asks_because" not in p.card
    assert p.used(42) == 962.2 and not p.said("You answered")
    assert [(r["sid"], r["grams"]) for r in p.card["spools"] if r["position"] == 4] == [(42, 30.08), (229, 54.2)]


def test_a_change_with_no_answer_is_never_forgotten_by_the_next(ran_out):
    """#229, scanned after the resume with no answer, ran out at 70% and was zeroed, which took it
    off RCOI-5; #300 went on. FCC asks about #229 and is told it came off there. The first
    change still has no answer: the card opens with all three, and nothing is charged."""
    ran_out.at("13:09").tick("PRINTING", 0.42)
    ran_out.answer(ran_out.load(229), "not_sure")
    ran_out.at("13:40").tick("ATTENTION", 0.70)
    ran_out.at("13:42").weigh(229, 0.0)
    ran_out.put(229, "")
    change = ran_out.at("13:44").load(300)
    assert (change["from_sid"], change["to_sid"]) == (229, 300)
    ran_out.answer(change)
    ran_out.at("13:45").tick("PRINTING", 0.70)
    card = _asks(_finish(ran_out), "a change on RCOI-5 has no answer")
    assert [r["sid"] for r in card["spools"] if r["position"] == 4] == [42, 229, 300]


@pytest.mark.parametrize("answer", ["not_sure", None])
def test_the_first_spool_back_on_never_hides_the_one_between(ran_out, answer):
    """#229 went on after the resume and nobody said what that meant; the print stopped again at
    70% and #42 is back. By the head's end spool nothing changed, and #42 was charged #229's
    part with no card."""
    change = ran_out.at("13:09").tick("PRINTING", 0.42).load(229)
    if answer:
        ran_out.answer(change, answer)
    ran_out.at("13:40").tick("PAUSED", 0.70)
    ran_out.at("13:42").load(42)
    ran_out.at("13:43").tick("PRINTING", 0.70)
    p = _finish(ran_out)
    assert p.card is not None and p.card["kind"] == "spool_changed"
    assert p.ledger is None and not p.said("auto-deducted")
    assert {42, 229} <= {r["sid"] for r in p.card["spools"] if r["position"] == 4} | {
        s["sid"] for s in p.card.get("held_sets", {}).get("4", [])}


def test_a_change_while_it_printed_with_no_answer_is_split_by_hand(p):
    """No stop was near, so #42 can't have come off there: FCC's record was wrong, or it missed
    a stop. The card names both, says when, and fills nothing in."""
    p.tick("PRINTING", 0.10)
    p.at("13:12").tick("PRINTING", 0.42)
    p.load(229)
    p.at("13:40").tick("PAUSED", 0.70)
    p.at("13:41").tick("PRINTING", 0.70)
    _finish(p)
    assert p.card["unresolved_usage"] == {"4": 84.28} and p.ledger is None
    assert not [r for r in p.card["spools"] if r["position"] == 4]
    assert p.card["unresolved_notes"]["4"] == (
        "RCOI-5's spool was swapped during the print (#42 to #229 while it printed), so FCC can't tell where: "
        "split the 84.28 g between them, or put it all on one.")


def test_one_answered_and_one_not(ran_out):
    ran_out.swap(229)
    ran_out.load(300, pos=6)
    ran_out.at("13:09").tick("PRINTING", 0.42)
    card = _asks(_finish(ran_out), "a change on RCOI-7 has no answer")
    assert [(r["sid"], r["grams"]) for r in card["spools"]] == [
        (42, 30.08), (229, 54.2), (243, 31.6), (300, 43.72), (231, 21.9)]


def test_another_spool_on_the_head_at_the_end(swapped):
    swapped.put(229, "CR-CT-2-R1")        # moved on Spoolman's own page: FCC wasn't told
    swapped.put(300, "RCOI-5")
    _asks(_finish(swapped), "#300 was on RCOI-5 when the print ended, and you had named #229")


def test_no_spool_on_the_head_at_the_end(swapped):
    swapped.put(229, "CR-CT-2-R1")
    _asks(_finish(swapped), "no spool was on RCOI-5 when the print ended, and you had named #229")


def test_a_spool_fcc_cant_read(swapped):
    del swapped.sm.records["spool"][42]
    why = "FCC couldn't read #42 from Spoolman"
    _asks(_finish(swapped), why, shown=why)


def test_the_file_gives_no_figure_for_the_swap(swapped):
    swapped.figures = {}
    _asks(_finish(swapped), "the print's file gave no figures for where the spools changed")


def test_the_old_spool_weighed_on_spoolmans_own_page(swapped):
    swapped.at("13:21").spool(42)["used_weight"] = 994.0
    _asks(_finish(swapped), "#42 changed weight after it came off RCOI-5, and FCC can't tell whether that counted "
                            "this print")


def test_weighed_while_fcc_still_had_it_on_an_idle_head(p):
    """No pause: RCOI-5 stood idle while the INDX printed on, #42 came off it, was weighed at
    13:10, and #229 was scanned at 13:12. The scale counted its share, so FCC must not."""
    p.tick("PRINTING", 0.10)
    p.at("13:10").weigh(42, 6.0)
    p.at("13:12").tick("PRINTING", 0.42)
    p.swap(229)
    _asks(_finish(p), "#42 was weighed on Quick-Weigh at 13:10, while FCC still had it on RCOI-5")


def test_weighed_before_the_print_began_is_no_doubt(p):
    p.at("12:30").weigh(42, 37.8)
    p.at("13:00").tick("PRINTING", 0.10)
    p.at("13:12").tick("PRINTING", 0.42)
    p.swap(229)
    _finish(p)
    assert (p.used(42), p.used(229), p.card) == (992.28, 64.2, None)


def test_weighed_after_it_went_back_on(back_on):
    back_on.swap(42)
    back_on.at("13:43").tick("PRINTING", 0.70)
    back_on.at("14:00").weigh(42, 5.0)
    back_on.at("14:10").tick("PAUSED", 0.80)
    back_on.figures[0.80] = {4: 70.0, 6: 60.0, 7: 17.0}
    back_on.swap(300)
    back_on.at("14:12").tick("PRINTING", 0.80)
    _asks(_finish(back_on), "#42 was weighed on Quick-Weigh at 14:00, after it went back on RCOI-5", counted=30.08,
          by="13:06")


def test_a_spool_that_printed_on_two_heads(ran_out):
    ran_out.swap(229)
    ran_out.at("13:09").tick("PRINTING", 0.42)
    ran_out.at("13:40").tick("PAUSED", 0.70)
    ran_out.put(42, "CR-CT-2-R1")
    ran_out.swap(42, pos=6)              # off RCOI-5 at 42%, onto RCOI-7 at 70%
    ran_out.at("13:42").tick("PRINTING", 0.70)
    _asks(_finish(ran_out), "#42 printed on RCOI-5 and RCOI-7")


@pytest.mark.parametrize("end", ["finished", "cancelled"])
def test_a_change_fcc_couldnt_see(p, end):
    p.tick("PRINTING", 0.10)
    p.at("13:05").tick("PRINTING", 0.30)
    p.state = None
    for clock in ("13:06", "13:07", "13:08"):
        p.at(clock).tick()
    change = p.load(229)
    assert change["lost"], change
    p.answer(change)
    p.at("13:30").tick("PRINTING", 0.42)
    if end == "finished":
        card = _asks(_finish(p), "FCC couldn't see the printer when RCOI-5's spool changed")
    else:
        p.at("14:00").tick("PRINTING", 0.70)
        p.tick("STOPPED", 0.70)
        card = p.card
        assert not p.said("auto-deducted") and [r["sid"] for r in card["spools"]] == [243, 231]
    assert card["unresolved_usage"] == {"4": 84.28}
    assert card["unresolved_notes"]["4"] == (
        "RCOI-5's spool was swapped during the print (#42 to #229 while FCC couldn't see the printer), so FCC can't "
        "tell where: split the 84.28 g between them, or put it all on one.")


def test_a_cancelled_print_always_gets_its_card_filled_in(swapped):
    swapped.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p = swapped.at("13:40").tick("PRINTING", 0.70)
    p.tick("STOPPED", 0.70)
    assert not p.said("auto-deducted") and p.ledger is None
    assert [(r["sid"], r["grams"]) for r in p.card["spools"]] == [
        (42, 30.08), (229, 27.92), (243, 52.7), (231, 15.3)]


def _cancelled_with_its_spool_weighed(swapped):
    """#229 is weighed at 13:20 while it feeds RCOI-5, and the print is cancelled at 70%."""
    swapped.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    swapped.at("13:20").weigh(229, 970.0)
    swapped.at("13:40").tick("PRINTING", 0.70)
    return swapped.tick("STOPPED", 0.70)


def _row(p, sid):
    (row,) = [r for r in p.card["spools"] if r["sid"] == sid]
    return row


def _confirm(p, **updates):
    r = app_module.app.test_client().post("/api/cancel_deduct/confirm", json={
        "printer_name": INDX, "job_id": str(JOB), "updates": {k.strip("_"): g for k, g in updates.items()},
        **({"rev": p.card["rev"]} if p.card.get("rev") else {})})
    return r.get_json()


def test_a_cancelled_prints_card_says_a_spool_was_weighed_while_it_printed(swapped):
    """The scale counted a part of its 27.92 g, and the card said nothing."""
    row = _row(_cancelled_with_its_spool_weighed(swapped), 229)
    assert (row["grams"], row["prefill"]) == (27.92, 27.92)
    assert row["weighed"]["words"] == "#229 was weighed on Quick-Weigh at 13:20, while FCC had it on RCOI-5"
    assert row["weighed"]["during"] and not row["weighed"]["known_order"]
    assert "weighed" not in _row(swapped, 42)


@pytest.mark.parametrize("weighed", [[42], [42, 243]])
def test_an_apply_says_when_the_scale_had_a_spools_grams(ran_out, weighed):
    """#42 came off at 42% and was weighed while the print went on, and so was #243. The Apply's line
    said "weighed after the print ended"."""
    p = ran_out
    p.swap(229)
    if 243 in weighed:
        p.swap(300, pos=6)
    p.at("13:09").tick("PRINTING", 0.42)
    for sid in weighed:
        p.at("13:20").weigh(sid, 840.0)
    p.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p.at("13:40").tick("PRINTING", 0.70).tick("STOPPED", 0.70)
    boxes = {str(r["sid"]): r.get("prefill", r["grams"]) for r in p.card["spools"]}
    assert [boxes[str(sid)] for sid in weighed] == [0.0] * len(weighed), boxes
    left = {r["sid"]: r["grams"] for r in p.card["spools"] if r["sid"] in weighed}
    answer = _confirm(p, **boxes)
    assert [(x["sid"], x["grams"], x["known_order"], x.get("left")) for x in answer["left_weighed"]] == [
        (sid, g, True, True) for sid, g in left.items()]
    (line,) = p.said("uncharged on")
    who, them = (("#42 Acme PETG (White)", "it had printed when it was") if len(weighed) == 1 else
                 ("#42 Acme PETG (White) and #243 Acme PETG (Black)", "they had printed when they were"))
    assert _shown(line) == (f"✔️ {INDX}: left {sum(left.values()):.2f}g of '{FILE}' uncharged on {who} (job {JOB}): "
                            f"the scale counted what {them} weighed.")


def test_a_card_worked_out_again_later_reads_the_spool_as_it_is_then(swapped):
    """Two older prints charge #42, one before the card is made and one after: no change FCC can't
    place, then or now."""
    def charged_by_another_print(clock, grams):
        swapped.at(clock).spool(42)["used_weight"] += grams
        weigh_stamps.note_charge(42, grams)
    charged_by_another_print("13:20", 4.0)
    swapped.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p = swapped.at("13:40").tick("PRINTING", 0.70)
    swaps = [dict(ev) for ev in print_monitor._PRINT_TRACKER[INDX]["swap_log"]]
    p.tick("STOPPED", 0.70)
    charged_by_another_print("16:00", 5.0)
    rows = [dict(r) for r in p.card["spools"]]
    assert len(rows) == 4 and not any(r.get("weighed") for r in rows)
    print_deduct._mark_rows_again(dict(p.card, swap_log=swaps), rows, p.card["heads_at_end"], swaps)
    assert not any(r.get("weighed") for r in rows), rows


@pytest.mark.parametrize("cancelled_at", [None, 0.95, 0.85])
def test_one_weighed_off_its_head_is_known_though_the_head_before_got_its_next_spool_later(p, cancelled_at):
    """#243 went from RCOI-7, which the file doesn't use, onto RCOI-5 at 42%, came off there at 70%,
    was weighed, and went back on at 85%. Only then did #300 go on RCOI-7, a change that says #243
    came off there: a card's row for #243 had no mark, its box filled in with all its grams."""
    p.usage = {4: 84.28, 7: 21.9}
    p.figures = {0.42: {4: 30.08, 7: 9.2}, 0.70: {4: 58.0, 7: 15.3}, 0.85: {4: 72.0, 7: 17.0}}
    p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
    p.at("13:07").swap(243)
    p.at("13:09").tick("PRINTING", 0.42)
    p.at("13:40").tick("PAUSED", 0.70)
    p.at("13:41").swap(229)
    p.at("13:42").weigh(243, 800.0)
    p.at("13:43").tick("PRINTING", 0.70)
    p.at("14:00").tick("PAUSED", 0.85)
    p.at("14:01").swap(243)
    p.at("14:02").swap(300, pos=6)
    if cancelled_at is None:
        p.at("14:03").tick("PRINTING", 0.85)
        _finish(p)
        assert (p.used(42), p.used(229), p.used(243), p.used(300)) == (992.28, 24.0, 212.28, 5.0)
        assert p.card is None and p.rest is None
        return
    p.usage = {0.95: {4: 80.0, 7: 20.0}, 0.85: {4: 72.0, 7: 17.0}}[cancelled_at]
    if cancelled_at == 0.95:
        p.at("14:03").tick("PRINTING", 0.85)
    p.at("14:20").tick("STOPPED", cancelled_at)
    row = _row(p, 243)
    assert row["weighed"]["known_order"] and "during" not in row["weighed"], row
    assert (row["grams"], row["prefill"]) == {0.95: (35.92, 8.0), 0.85: (27.92, 0.0)}[cancelled_at]
    assert row["weighed"]["words"] == (
        "#243 left its head at a swap (at 13:40) and was weighed on Quick-Weigh at 13:42, " + (
            "before it went back on (at 14:03): the scale already counted its 27.92 g before that swap, so only the "
            "8.00 g it printed after going back on is filled in" if cancelled_at == 0.95 else
            "after its share of this print ended, so the scale already counted its 27.92 g"))


@pytest.mark.parametrize("end,weighed", [("finished", "13:42"), ("finished", "13:50"), ("cancelled", "13:42")])
@pytest.mark.parametrize("answer,grams,counted,on", [
    ("came_off", 74.2, 20.0, "after it went back on its head"),
    ("out_of_date", 104.28, 50.08, "while it was on its head")])
def test_one_weighed_on_its_head_as_the_head_before_gets_its_next_spool_hasnt_left(
        p, end, weighed, answer, grams, counted, on):
    """#243 went from RCOI-7 onto RCOI-5 at 42%, and RCOI-7 got #300 only at 70%: a change that says #243
    came off there. Weighed at that stop or after it, on RCOI-5 all the while, "#243 left its head at a
    swap" said its row, 0 g filled in for all it printed after."""
    p.usage = {4: 84.28, 6: 30.0, 7: 21.9}
    p.figures = {0.42: {4: 30.08, 6: 20.0, 7: 9.2}, 0.70: {4: 58.0, 6: 20.0, 7: 15.3}}
    p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
    p.at("13:07").swap(243, answer=answer)
    p.at("13:09").tick("PRINTING", 0.42)
    p.at("13:40").tick("PAUSED", 0.70)
    p.at("13:41").swap(300, pos=6)
    if weighed == "13:42":
        p.at("13:42").weigh(243, 800.0)
    p.at("13:43").tick("PRINTING", 0.70)
    if weighed == "13:50":
        p.at("13:50").weigh(243, 800.0)
    if end == "finished":
        _finish(p)
    else:
        p.usage = {4: 80.0, 6: 28.0, 7: 20.0}
        p.at("14:20").tick("PRINTING", 0.95).tick("STOPPED", 0.95)
    assert "243" not in (p.card.get("swap_left_at") or {}), p.card["swap_left_at"]
    if end == "cancelled":
        assert {"4", "6"} & set(p.card["unresolved_sets"])      # it printed on two: the card asks for the grams
        return
    row = _row(p, 243)
    if weighed == "13:42":      # at the stop at 70%, which FCC saw
        assert (row["grams"], row["prefill"], row["weighed"]["known_order"]) == (grams, 26.28, True), row
        return
    assert (row["grams"], row["prefill"], row["weighed"]["known_order"]) == (grams, 54.2, False), row
    assert row["weighed"]["words"] == (
        f"#243 was weighed on Quick-Weigh at 13:50, {on}: the scale counted the {counted:.2f} g it had printed by "
        "13:40, and FCC can't tell how much of the other 54.20 g, which are filled in")


@pytest.mark.parametrize("asks", [False, True])
def test_two_stops_at_one_percent_keep_their_order(p, asks):
    """FCC had the labels of RCOI-5 and RCOI-7 mixed up, put right at a stop at 42%. The print stopped
    again before the next percent, and #42 went from RCOI-7 onto RCOI-5, over the scale. What that
    weighing puts down for the first stop landed after the second one's changes: with a card open for
    #231, "#42 left RCOI-5 at a swap (at 13:06) ... so the scale already counted its 54.20 g", 0 g
    filled in for all it printed after."""
    p.figures = {0.42: {4: 30.08, 6: 0.0, 7: 9.2}}
    p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
    p.at("13:06:20").swap(243, answer="out_of_date")
    p.at("13:06:30").swap(42, pos=6, answer="out_of_date")
    p.at("13:07").tick("PRINTING", 0.42).at("13:08").tick("PAUSED", 0.42)
    p.at("13:09").swap(42)
    p.at("13:10").weigh(42, 90.0)
    p.tick("PAUSED", 0.42)
    p.at("13:11").swap(300, pos=6)
    p.at("13:12").tick("PRINTING", 0.42)
    log = print_monitor._PRINT_TRACKER[INDX]["swap_log"]
    assert [(ev["seq"], ev["from_sid"], ev["to_sid"]) for ev in log] == [(0, 42, 42), (1, 243, 42), (2, 42, 300)], log
    if not asks:
        assert (_finish(p).card, p.used(243), p.used(42), p.used(300)) == (None, 130.08, 964.2, 80.32)
        return
    p.at("13:20").tick("PRINTING", 0.50).weigh(231, 800.0)
    p = _finish(p)
    assert p.card["asks_because"] == "#231 was weighed on Quick-Weigh at 13:20, while FCC had it on RCOI-8", p.card
    row = _row(p, 42)
    assert (row["grams"], row["prefill"], row["weighed"]["known_order"]) == (54.2, 54.2, True), row
    assert row["weighed"]["words"] == (
        "#42 left its head at a swap (at 13:06) and was weighed on Quick-Weigh at 13:10, before it went on another "
        "(at 13:12): the scale already counted its 0.00 g before that swap, so only the 54.20 g it printed after "
        "that is filled in")


def test_no_mark_claims_to_know_against_the_rows_own_stretches(back_on):
    """Handed a time #42 left for good though it went back on: weighed after both, its row says
    FCC can't tell, never "after its share of this print ended" with 0 g filled in."""
    p = back_on
    p.swap(42)
    p.at("13:43").tick("PRINTING", 0.70).at("13:50").weigh(42, 5.0)
    (stop, _again) = log = print_monitor._PRINT_TRACKER[INDX]["swap_log"]
    row = {"sid": 42, "toolhead": "RCOI-5", "position": 4, "grams": 56.36, "current_used": 995.0, "segments": [
        {"from": None, "to": 0.42, "grams": 30.08}, {"from": 0.70, "to": None, "grams": 26.28}]}
    for left_at in ({}, {"42": stop["at"]}):
        (marked,) = print_deduct._mark_weighed_rows([dict(row)], [], None, left_at, swap_log=log)
        assert not marked["weighed"]["known_order"] and marked["prefill"] == 26.28, (left_at, marked)


def test_one_that_had_left_its_first_head_empty_isnt_said_to_have_been_on_it(p):
    """#243 went from RCOI-7 onto RCOI-5 at 42% and came off at 70%; it was on a cart when it was
    weighed, and RCOI-7 got #300 only at 85%: "while FCC still had it on its head", said the row."""
    p.usage = {4: 84.28, 6: 30.0, 7: 21.9}
    p.figures = {0.42: {4: 30.08, 6: 20.0, 7: 9.2}, 0.70: {4: 58.0, 6: 20.0, 7: 15.3}, 0.85: {4: 72.0, 6: 20.0, 7: 17.0}}
    p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
    p.at("13:07").swap(243)
    p.at("13:09").tick("PRINTING", 0.42)
    p.at("13:40").tick("PAUSED", 0.70)
    p.at("13:41").swap(229)
    p.at("13:42").weigh(243, 800.0)
    p.at("13:43").tick("PRINTING", 0.70)
    p.at("14:00").tick("PAUSED", 0.85)
    p.at("14:01").swap(300, pos=6)
    p.at("14:03").tick("PRINTING", 0.85)
    assert _finish(p).card["asks_because"] == "#243 printed on RCOI-5 and RCOI-7"
    row = _row(p, 243)
    assert (row["grams"], row["prefill"], row["weighed"]["words"]) == (47.92, 20.0, (
        "#243 was weighed on Quick-Weigh at 13:42, during this print: the scale counted the 27.92 g it had printed by "
        "13:40, and FCC can't tell how much of the other 20.00 g, which are filled in"))


def test_one_on_another_head_at_the_end_weighed_after_it_is_known(ran_out):
    """#42 and #243 trade heads at 42%, and the INDX keeps its file till 15:10. #42, weighed at
    15:05, had a row for its first head, and FCC looked for a weighing only on the head of that name."""
    p = ran_out
    p.swap(243)
    p.at("13:09").swap(42, pos=6)
    p.at("13:10").tick("PRINTING", 0.42)
    p.no_file = True
    _finish(p)
    p.at("15:05").weigh(42, 900.0)
    p.no_file = False
    p.at("15:10").tick("IDLE", 0.0)
    print_monitor._process_pending_cancel_fetches({INDX: {"state": "IDLE"}}, "http://fb")
    row = _row(p, 42)
    assert (row["toolhead"], row["grams"], row["prefill"], row["weighed"]["words"]) == ("RCOI-5", 73.8, 0.0, (
        "#42 on RCOI-7 was weighed on Quick-Weigh at 15:05, after this print ended (at 15:00), so the scale already "
        "counted its 73.80 g"))


@pytest.mark.parametrize("stops", [1, 2])
def test_a_weight_typed_for_a_spool_no_look_was_taken_of_as_it_came_off(p, stops):
    """#42 was taken off RCOI-5 before #229 was scanned, or a second stop at the same percent took
    #243 off RCOI-5, where it had just gone from RCOI-7: FCC didn't see what it had used then. Its
    weight, typed on Spoolman's own page, still isn't what it had as the print began."""
    p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
    sid = 42 if stops == 1 else 243
    if stops == 1:
        p.at("13:07").put(42, "CR-CT-2-R1")
        p.at("13:08").swap(229)
    else:
        p.at("13:07").swap(243)
        p.at("13:08").swap(300, pos=6)
        p.at("13:09").tick("PRINTING", 0.42)
        p.at("13:10").tick("PAUSED", 0.42)
        p.at("13:11").swap(229)
    p.at("13:12").tick("PRINTING", 0.42)
    p.at("13:20").spool(sid)["used_weight"] += 30.08
    _asks(_finish(p), f"#{sid} changed weight since this print began, and FCC can't tell whether that counted this print")


def test_a_card_worked_out_again_after_its_spool_was_refilled_says_its_weight_changed(swapped):
    """0 g used now is what the record says, not no answer: the day the card was made had stood in."""
    swapped.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p = swapped.at("13:40").tick("PRINTING", 0.70)
    swaps = [dict(ev) for ev in print_monitor._PRINT_TRACKER[INDX]["swap_log"]]
    p.tick("STOPPED", 0.70)
    p.spool(42)["used_weight"] = 0.0
    rows = [dict(r) for r in p.card["spools"]]
    print_deduct._mark_rows_again(dict(p.card, swap_log=swaps), rows, p.card["heads_at_end"], swaps)
    assert [(r["sid"], r["weighed"]["words"]) for r in rows if r.get("weighed")] == [
        (42, "#42 changed weight after it came off RCOI-5, and FCC can't tell whether that counted this print")]


def test_the_persons_figure_for_such_a_spool_stands(swapped):
    p = _cancelled_with_its_spool_weighed(swapped)
    out = _confirm(p, _42=30.08, _229=12.5, _243=52.7, _231=15.3)
    assert out["status"] == "confirmed" and not out.get("held"), out
    assert (p.used(42), p.used(229), p.card) == (992.28, 42.5, None)


def test_such_a_spool_left_at_0_is_said_as_changed_during_the_print(swapped):
    p = _cancelled_with_its_spool_weighed(swapped)
    out = _confirm(p, _42=30.08, _243=52.7, _231=15.3)
    assert [(e["sid"], e["grams"], e["during"], e["known_order"]) for e in out["left_weighed"]] == [
        (229, 27.92, True, False)]
    (said,) = p.said("uncharged on")
    assert _shown(said) == (f"✔️ {INDX}: left 27.92g of '{FILE}' uncharged on {SNOW} (job {JOB}): its weight "
                            "changed during the print, and FCC couldn't tell how much of it the scale counted: "
                            "left as set on the card.")


def test_a_print_cancelled_at_the_stop_its_spool_went_back_on_at(back_on):
    """#42 came off at 42%, was weighed at the stop at 70% and put back on, and the print was
    cancelled there: the scale has counted all it printed, and its row was filled in with it."""
    back_on.at("13:41").weigh(42, 969.92)
    back_on.at("13:42").swap(42)
    back_on.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p = back_on.at("13:50").tick("STOPPED", 0.70)
    row = _row(p, 42)
    assert (row["grams"], row["prefill"], row["weighed"]["known_order"]) == (30.08, 0.0, True), row
    assert row["weighed"]["words"] == (
        "#42 left RCOI-5 at a swap (at 13:06) and was weighed on Quick-Weigh at 13:41, before it went back on (at "
        "13:42): the scale already counted its 30.08 g before that swap, so only the 0.00 g it printed after going "
        "back on is filled in")


def test_one_weighed_after_it_went_back_on_at_the_stop_the_print_was_cancelled_at(back_on):
    """It printed nothing since, so the scale has all of it all the same."""
    back_on.at("13:42").swap(42)
    back_on.at("13:44").weigh(42, 969.92)
    back_on.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p = back_on.at("13:50").tick("STOPPED", 0.70)
    row = _row(p, 42)
    assert (row["grams"], row["prefill"], row["weighed"]["known_order"], row["weighed"]["back"]) == (30.08, 0.0, True, False)
    assert row["weighed"]["words"] == (
        "#42 left RCOI-5 at a swap (at 13:06) and was weighed on Quick-Weigh at 13:44, after its share of this print "
        "ended, so the scale already counted its 30.08 g")


@pytest.mark.parametrize("how", ["lost", "restart"])
def test_a_print_that_went_on_and_ended_unseen_never_reads_as_one_that_stood(back_on, how):
    """#42 went back on at the stop at 70%, the print went on and ended out of FCC's sight, and #42
    was weighed after that: the scale has all of it. The card said it was weighed "before the print
    could go on", and filled in the 26.28 g again as certain."""
    p = back_on
    p.at("13:42").swap(42)
    if how == "restart":
        _down(p, "15:40", "FINISHED", 1.0, lambda: p.at("15:20").weigh(42, 943.64))
    else:
        _blind(p, *(f"{h}:{m:02}" for h in (14, 15) for m in range(0, 20, 2)))
        p.at("15:20").weigh(42, 943.64)
        p.at("15:40").tick("FINISHED", 1.0)
    row = _row(p, 42)
    assert (row["grams"], row["prefill"], row["weighed"]["known_order"]) == (56.36, 26.28, False), row
    assert row["weighed"]["words"] == (
        "#42 was weighed on Quick-Weigh at 15:20, after it went back on RCOI-5: the scale counted the 30.08 g it "
        "had printed by 13:06, and FCC can't tell how much of the other 26.28 g, which are filled in"
        if how == "restart" else
        "#42 on RCOI-5 was weighed on Quick-Weigh at 15:20, after FCC last saw the print (at 13:40) and before it saw "
        "the printer again (at 15:40): the scale counted the 30.08 g FCC saw printed by then, and FCC can't tell "
        "whether it counted the other 26.28 g, which are filled in")


def test_a_card_kept_for_a_refused_write_no_longer_says_fcc_still_asks(ran_out):
    """One change had no answer. The person confirms the card, and one spool's write is refused:
    what is left to try again is nothing that change could settle."""
    ran_out.swap(229)
    ran_out.load(300, pos=6)
    ran_out.at("13:09").tick("PRINTING", 0.42)
    p = _finish(ran_out)
    assert p.card["asks_because"] == "a change on RCOI-7 has no answer"
    p.sm.script("PATCH", "/api/v1/spool/231", (500, {"message": "nope"}))
    out = _confirm(p, _42=30.08, _229=54.2, _243=31.6, _300=43.72, _231=21.9)
    assert out["errors"] and [r["sid"] for r in p.card["spools"]] == [231], out
    assert "asks_because" not in p.card


def test_a_bug_in_the_plan_asks_and_never_charges(swapped, monkeypatch):
    monkeypatch.setattr(print_deduct, "_answers_dont_fit", lambda *a: 1 / 0)
    p = _finish(swapped)
    assert p.card["kind"] == "spool_changed" and p.ledger is None and not p.said("auto-deducted")


# =========================================================================== #
# What FCC couldn't see                                                       #
# =========================================================================== #

def _blind(p, *clocks):
    """The INDX doesn't answer FCC's looks at these times."""
    p.state = None
    for clock in clocks:
        p.at(clock).tick()


def _down(p, back, printer_state, progress, meanwhile=None):
    """FCC is down till `back`, and finds the INDX in that state."""
    saved, at = json.loads(json.dumps(print_monitor._PRINT_TRACKER[INDX])), p.now
    print_monitor._PRINT_TRACKER.clear()
    if meanwhile:
        meanwhile()
    p.at(back)
    p.state, p.progress = printer_state, progress
    with patch.object(print_monitor, "_LATCH_SAVED_AT", at):
        print_monitor._recover_one_print_latch(INDX, saved, "http://fb")
    return p.tick()


def _stops_again_unseen(p, how, stop="PAUSED"):
    """The print goes on from 42% and stops again at 70%, at 13:40, and FCC sees neither."""
    if how == "restart":
        return _down(p, "13:40", stop, 0.70)
    _blind(p, *(f"13:{n}" for n in range(10, 10 + how)))
    return p.at("13:40").tick(stop, 0.70)


@pytest.mark.parametrize("stop", ["PAUSED", "ATTENTION"])
def test_a_stop_whose_first_look_read_no_job_is_one_stop(p, stop):
    """The percent of the stop before stood for this one's until a look read the job, so one the
    INDX didn't answer in between made two of it, and a wrong scan put right a change of its own."""
    p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
    p.at("13:09").tick("PRINTING", 0.42)
    p.at("13:39:50").tick("PRINTING", 0.70)
    p.job_read = False
    p.at("13:40").tick(stop, 0.70)
    p.at("13:41").load(300)
    p.job_read = True
    _blind(p, "13:41:10")
    p.at("13:41:20").tick(stop, 0.70)
    p.at("13:41:30").swap(229)
    p.at("13:43").tick("PRINTING", 0.70)
    _finish(p)
    assert p.card is None and (p.used(42), p.used(300), p.used(229)) == (1000.0, 5.0, 36.28), p.card


@pytest.mark.parametrize("stop", ["PAUSED", "ATTENTION"])
def test_a_change_noted_before_fcc_could_read_the_job_takes_the_stops_own_percent(p, stop):
    """The last figure FCC had was from 42%, and #42 came off at 70%."""
    p.tick("PRINTING", 0.42)
    p.job_read = False
    p.at("13:39:50").tick("PRINTING", 0.70).at("13:40").tick(stop, 0.70)
    p.at("13:41").swap(229)
    p.job_read = True
    p.at("13:41:20").tick(stop, 0.70)
    p.at("13:43").tick("PRINTING", 0.70)
    _finish(p)
    assert p.card is None and (p.used(42), p.used(229)) == (1000.0, 36.28), (p.card, p.used(42), p.used(229))


@pytest.mark.parametrize("how", [1, 4, "restart"])
@pytest.mark.parametrize("first,second", [("PAUSED", "PAUSED"), ("PAUSED", "ATTENTION"), ("ATTENTION", "ATTENTION")])
def test_two_stops_fcc_didnt_see_the_print_between_are_two(p, how, first, second):
    """#42 was weighed at the stop at 42% and put back, and it came off at the one at 70%. FCC took
    the two for one, so the scale had counted all of it, and 27.92 g went to no spool."""
    p.spool(42)["used_weight"] = 0.0
    p.tick("PRINTING", 0.10).at("13:06").tick(first, 0.42)
    p.at("13:08").weigh(42, 930.0)
    _stops_again_unseen(p.at("13:09").tick(), how, second)
    p.at("13:42").swap(229)
    p.at("13:43").tick("PRINTING", 0.70)
    _asks(_finish(p), "#42 was weighed on Quick-Weigh at 13:08, while FCC still had it on RCOI-5")


@pytest.mark.parametrize("how", [1, 4, "restart"])
def test_changes_at_two_such_stops_are_each_cut_at_their_own(p, how):
    p.spool(42)["used_weight"] = 0.0
    p.tick("PRINTING", 0.10).at("13:06").tick("ATTENTION", 0.42)
    p.at("13:07").weigh(229, 990.0)
    p.at("13:08").swap(229)
    _stops_again_unseen(p.at("13:09").tick(), how)
    p.at("13:42").swap(300)
    p.at("13:43").tick("PRINTING", 0.70)
    _finish(p)
    assert (p.used(42), p.used(229), p.used(300), p.card, p.rest) == (30.08, 37.92, 31.28, None, None)


@pytest.mark.parametrize("how", [1, 4, "restart"])
def test_a_change_waiting_since_the_stop_before_is_no_wrong_scan(p, how):
    """Nobody answered for #229 at 42%; at 70% #300 went on over it. One question stood for both,
    and #300 was charged what #229 had printed."""
    p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
    p.at("13:08").load(229)
    _stops_again_unseen(p.at("13:09").tick(), how)
    p.at("13:42").swap(300)
    p.at("13:43").tick("PRINTING", 0.70)
    _asks(_finish(p), "a change on RCOI-5 has no answer")


def _scan_before_fcc_looks(p, missed=False):
    """#42 runs out at 42%, and #229 is scanned onto its toolhead before FCC's next look, ten seconds
    after the last: the spools FCC reads at the prompt have #229 already."""
    p.at("13:00").tick("PRINTING", 0.10)
    p.at("13:06").tick("PRINTING", 0.42)
    p.state = "ATTENTION"
    change = p.at("13:06:05").load(229)
    if missed:
        p.state = None
        p.at("13:06:10").tick()
    p.at("13:06:20").tick("ATTENTION")
    p.at("13:06:30")
    return change


@pytest.mark.parametrize("how", ["put back", "put back, a look missed", "undone"])
def test_a_wrong_scan_put_right_at_the_prompt_leaves_nothing_to_ask(p, how):
    """The whole print waited on a card, with nothing filled in for a toolhead that kept its spool."""
    change = _scan_before_fcc_looks(p, missed="missed" in how)
    if how.startswith("put back"):
        assert p.load(42) is None
    else:
        p.put(229, "CR-CT-2-R1")
        p.put(42, "RCOI-5")
        assert print_monitor.take_back_head_change(INDX, change["job_id"], change["key"]) == "dropped"
    _finish(p.at("13:07").tick("PRINTING", 0.42))
    assert p.card is None and p.charged()[0] == f"37.8g from {WHITE} (Complete)"


@pytest.mark.parametrize("scanned", ["at the stop", "as it printed on", "while FCC couldn't see the printer",
                                     "at a stop before, FCC not seeing it go on"])
def test_a_cancel_at_the_prompt_after_a_spool_scanned_before_fccs_read_there(p, scanned):
    """Put on where the print stands, #229 printed nothing. Put on before that, it may have: FCC asks."""
    if scanned == "at the stop":
        _scan_before_fcc_looks(p)
    else:
        p.at("12:59").tick("PRINTING", 0.10)
        p.at("13:00").tick("PAUSED" if "stop" in scanned else "PRINTING", 0.20)
        if "see" in scanned:
            p.state = None
            for clock in ("13:00:10", "13:00:20", "13:00:30"):
                p.at(clock).tick()
            p.load(229)
        else:
            p.at("13:00:05").load(229)
            p.at("13:00:10").tick("PRINTING", 0.21)
            p.at("13:05:55").tick("PRINTING", 0.42)
        p.at("13:01" if "stop" in scanned else "13:06").tick("ATTENTION", 0.42)
    p.at("13:08").tick("STOPPED")
    rows, asks = [(r["sid"], r["grams"]) for r in p.card["spools"] if r["position"] == 4], p.card.get("unresolved_usage")
    assert (rows, asks) == (([(42, 84.28)], None) if scanned == "at the stop" else ([], {"4": 84.28}))


@pytest.mark.parametrize("printed_after", [False, True], ids=["cancelled there", "cancelled later"])
@pytest.mark.parametrize("then", ["scanned back", "another spool, no answer", "another spool, came off here"])
def test_a_spool_taken_off_before_fccs_read_there_fed_the_print_all_the_same(p, then, printed_after):
    """#42 is Returned in the seconds before FCC's look at the prompt, or its label read on another toolhead: the
    look finds RCOI-5 empty. Cancelled there, the card asked who had printed its grams."""
    p.at("13:00").tick("PRINTING", 0.10)
    p.at("13:06").tick("PRINTING", 0.42)
    p.state = "ATTENTION"
    p.at("13:06:05").put(42, "CR-CT-2-R1")
    p.at("13:06:10").tick("ATTENTION")
    change = p.at("13:07").load(42 if then == "scanned back" else 229)
    assert (change is None) is (then == "scanned back")
    if "came off" in then:
        p.answer(change, "came_off")
    p.usage = AT[0.42]
    if printed_after:
        p.at("13:07:30").tick("PRINTING", 0.42).at("13:30").tick("PRINTING", 0.70)
        p.usage = {4: 58.0, 6: 52.7, 7: 15.3}
    p.at("13:40").tick("STOPPED")
    rows = [(r["sid"], r["grams"]) for r in p.card["spools"] if r["position"] == 4]
    want = [(42, 58.0 if printed_after else 30.08)] if then == "scanned back" else [(42, 30.08)] + [(229, 27.92)] * printed_after
    assert (p.card.get("unresolved_usage"), [r for r in rows if r[1]]) == (None, want), p.card


@pytest.mark.parametrize("beside", [False, True], ids=["nothing else", "another toolhead changed there"])
def test_a_toolhead_emptied_before_the_read_with_nothing_put_on_since_is_asked_about(p, beside):
    """FCC keeps no word of a spool that only comes off, and it may have done so on Spoolman's own page, long
    before the stop: who printed those grams stays a question."""
    p.at("13:00").tick("PRINTING", 0.10)
    p.at("13:06").tick("PRINTING", 0.42)
    p.state = "ATTENTION"
    p.at("13:06:05").put(42, "CR-CT-2-R1")
    p.at("13:06:10").tick("ATTENTION")
    if beside:
        p.swap(229, 6)
    p.usage = AT[0.42]
    p.at("13:08").tick("STOPPED")
    assert p.card["unresolved_usage"] == {"4": 30.08}
    assert [r["grams"] for r in p.card["spools"] if r["position"] == 4] == [], p.card


@pytest.mark.parametrize("again", ["out_of_date", "came_off"])
def test_a_spool_weighed_on_its_way_to_another_toolhead_is_filled_in_for_what_it_printed_there(p, again):
    """#42 and #243 change places at one stop. A wrong label read on RCOI-5 is put right after RCOI-7's change
    ("#42 was on it all along", or "#229 came off here"), and #42 is weighed: the card had it gone from both, and
    filled in 0 g."""
    p.spool(42)["used_weight"] = 100.0
    p.at("13:00").tick("PRINTING", 0.10)
    p.at("13:06").tick("ATTENTION", 0.42)
    p.at("13:08").swap(229, 4)
    p.swap(42, 6)
    p.swap(42, 4, again)
    change = p.load(243, 4)
    p.at("13:08:30").weigh(42, 900.0 - 30.08)
    p.at("13:09").tick()
    p.answer(change)
    p.at("13:12").tick("PRINTING", 0.42)
    assert p.load(42, 6) is None        # on the toolhead it is on by the answers
    row = next(r for r in _finish(p).card["spools"] if r["sid"] == 42)
    assert (row["grams"], row["prefill"]) == (73.8, 43.72), row
    assert "already counted its 30.08 g before that swap" in row["weighed"]["words"]


@pytest.mark.parametrize("stop", ["at the first stop", "at a later one"])
@pytest.mark.parametrize("weighed", [None, 300, 243])
def test_had_it_wrong_means_all_along_whatever_was_weighed_meanwhile(p, stop, weighed):
    """#300's label is read on RCOI-7 by mistake, "on it all along" with it, then #243's. Weighed before that is
    answered, #300 left a mark of its own there, and FCC had #243 on it since ~42% only: 31.6 g nobody was charged.
    A mark of #243's own, from a stop before, is no change either: "since ~20%", the question said."""
    p.spool(42)["used_weight"], p.spool(243)["used_weight"] = 100.0, 300.0
    p.figures[0.20] = {4: 14.3, 6: 10.0, 7: 4.4}
    p.at("13:00").tick("PRINTING", 0.10)
    if stop == "at a later one":            # #243 has a weighing's mark of its own from before
        p.at("13:02").tick("ATTENTION", 0.20)
        p.swap(300, 6, "out_of_date")
        p.at("13:02:20").swap(243, 6, "out_of_date")
        p.at("13:02:40").weigh(243, 690.0)
        p.at("13:03").tick().tick("PRINTING", 0.20)
    p.at("13:06").tick("ATTENTION", 0.42)
    p.at("13:08").swap(300, 6, "out_of_date" if stop == "at the first stop" else "came_off")
    change = p.at("13:08:20").load(243, 6)
    assert change["since"] is None
    if weighed:
        p.at("13:09").weigh(weighed, 995.0 if weighed == 300 else 700.0 - 31.6)
    p.at("13:10").tick()
    assert p.answer(change, "out_of_date")["short"] == "RCOI-7: #243 was on it all along in job 1142 (FCC had #300)."
    p.at("13:12").tick("PRINTING", 0.42)
    _finish(p)
    assert (p.used(243), p.used(300), p.card, p.rest) == (375.32, 5.0, None, None)


def test_a_look_or_two_missed_at_one_stop_leave_it_one(ran_out):
    """The figure is the stop's own, so #42, zeroed there, had come off before that."""
    ran_out.weigh(42, 0.0)
    _blind(ran_out, "13:09", "13:10", "13:11", "13:12")
    ran_out.at("13:13").tick("ATTENTION")
    ran_out.swap(229)
    ran_out.at("13:14").tick("PRINTING", 0.42)
    p = _finish(ran_out)
    assert (p.used(42), p.used(229), p.card, p.rest) == (1000.0, 64.2, None, None)


@pytest.mark.parametrize("end", ["finished", "cancelled"])
@pytest.mark.parametrize("weighed", ["at that stop", "at one FCC never saw", "before it lost sight"])
def test_weighed_before_fcc_saw_the_print_go_on(p, weighed, end):
    """#229 went on at 42%, and the INDX didn't answer from 13:09 to 14:30. The look that found it printing
    again was taken as when it went on, so a weighing in between had none of #229's 54.2 g, and all of them
    were charged on top of the scale, with no card."""
    clock, left = {"before it lost sight": ("13:08:30", 990.0), "at that stop": ("13:12:30", 990.0),
                   "at one FCC never saw": ("14:05", 990.0 - 27.92)}[weighed]
    p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
    p.at("13:08").swap(229)
    if weighed == "before it lost sight":
        p.at(clock).weigh(229, left)
        p.at("13:08:40").tick()
    _blind(p, "13:09", "13:10", "13:11", "13:12")
    if weighed != "before it lost sight":
        p.at(clock).weigh(229, left)
    _blind(p, "14:10")
    used = p.used(229)
    p.at("14:30").tick("PRINTING", 0.80)
    if end == "finished":
        _finish(p)
        if weighed == "before it lost sight":       # FCC saw it stand after that: the scale has none of it
            assert (p.card, p.used(42), p.used(229)) == (None, 992.28, 64.2)
            return
        _asks(p, f"#229 was weighed on Quick-Weigh at {clock[:5]}, while FCC had it on RCOI-5")
        assert p.used(229) == used
    else:
        p.usage = {4: 70.0, 6: 60.0, 7: 18.0}
        p.at("14:40").tick("STOPPED", 0.80)
        row = _row(p, 229)
        if weighed == "before it lost sight":
            assert not row.get("weighed"), row
            return
        assert (row["weighed"]["known_order"], row["weighed"]["during"]) == (False, True), row


@pytest.mark.parametrize("weighed,back,at", [
    (None, "14:30", 0.80), ("13:09:15", "13:09:50", 0.80), ("13:20", "13:40", 0.42), ("13:20", "13:40", None)])
def test_a_silence_as_the_print_went_on_asks_nothing_by_itself(p, weighed, back, at):
    """The change was answered and its place in the print is known: no card, nor for a weighing in a gap of a
    few looks, too short for #229 to have printed, come off and been weighed, nor while the print still says
    what it did at the stop. (No figure read: FCC can't tell, and asks.)"""
    p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
    p.at("13:08").swap(229)
    p.tick()
    _blind(p, "13:09", "13:09:10", "13:09:12")
    if weighed:
        p.at(weighed).weigh(229, 990.0)
    _blind(p, "13:09:20" if back == "13:09:50" else "13:30")
    p.job_read = at is not None
    p.at(back).tick("PRINTING", at)
    p.job_read = True
    _finish(p)
    if at is None:
        _asks(p, f"#229 was weighed on Quick-Weigh at {weighed}, while FCC had it on RCOI-5")
        return
    assert (p.card, p.used(42), p.used(229)) == (None, 992.28, 64.2), p.card


def test_undo_keeps_when_fcc_last_saw_the_print_stand(p):
    """#229 went on at 42%, then #300 over it, and the print went on in a silence #229 was weighed in. #300's
    change is taken back after that: #229's stands as the resume left it, with when FCC last saw it stand."""
    p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
    p.at("13:08").swap(229)
    change = p.at("13:08:20").load(300)
    p.answer(change)
    p.at("13:08:30").tick()
    _blind(p, "13:09", "13:10", "13:11", "13:12")
    p.at("13:30").weigh(229, 962.08)
    p.at("14:30").tick("PRINTING", 0.80)
    assert print_monitor.take_back_head_change(INDX, JOB, change["key"]) == "taken_back"
    p.put(300, "CR-CT-2-R1")
    p.put(229, "RCOI-5")
    _asks(_finish(p), "#229 was weighed on Quick-Weigh at 13:30, while FCC had it on RCOI-5")


def test_two_changes_with_a_silence_between_say_when_fcc_last_saw_the_printer(p):
    """It said FCC first saw the print at 14:30, at its second stop. It had seen it from the start."""
    p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
    p.at("13:08").swap(229)
    p.tick()
    _blind(p, "13:09", "13:10", "13:11", "13:12")
    p.at("13:30").weigh(229, 980.0)
    p.at("14:30").tick("PAUSED", 0.70)
    p.at("14:31").swap(300)
    p.at("14:32").tick("PRINTING", 0.70)
    _asks(_finish(p), "#229 was weighed on Quick-Weigh at 13:30, while FCC still had it on RCOI-5")
    assert _row(p, 229)["weighed"]["words"] == (
        "#229 on RCOI-5 was weighed on Quick-Weigh at 13:30, after FCC last saw the printer (at 13:08) and before "
        "it saw this print stopped (at 14:30), so FCC can't tell whether the scale counted this print's 27.92 g")


@pytest.mark.parametrize("fails", [1, 2])
@pytest.mark.parametrize("end", ["STOPPED", "IDLE", "FINISHED"])
def test_a_card_keeps_the_answered_split_when_the_reads_of_the_toolheads_failed(swapped, monkeypatch, fails, end):
    """The read as the print ended failed, and the one after the file came did too. FCC then read each
    toolhead by itself, and gave #229 all of RCOI-5's grams, with no word of #42."""
    p, real, calls = swapped, print_deduct._capture_print_heads, []

    def read(*a, **k):
        calls.append(1)
        return None if len(calls) <= fails else real(*a, **k)
    monkeypatch.setattr(print_deduct, "_capture_print_heads", read)
    if end != "FINISHED":
        p.usage = {4: 70.0, 6: 60.0, 7: 18.0}
    p.at("14:59").tick("PRINTING", 0.85)
    p.at("15:00").tick(end, 1.0 if end == "FINISHED" else 0.85)
    rows = {r["sid"]: r["grams"] for r in p.card["spools"]}
    assert rows == ({42: 30.08, 229: 54.2, 243: 75.32, 231: 21.9} if end == "FINISHED"
                    else {42: 30.08, 229: 39.92, 243: 60.0, 231: 18.0}), p.card


def _heads_unread(monkeypatch, times):
    """The next `times` reads of all the toolheads fail."""
    real, left = print_deduct._capture_print_heads, [times]

    def read(*a, **k):
        left[0] -= 1
        return None if left[0] >= 0 else real(*a, **k)
    monkeypatch.setattr(print_deduct, "_capture_print_heads", read)


def test_two_spools_on_one_toolhead_are_never_both_filled_in(swapped, monkeypatch):
    """The read as the print finished failed. FCC read each toolhead by itself then, and #231 and #300, both
    down for RCOI-8, each got all of its 21.9 g: 203.4 g on the card of a print that used 181.5."""
    p = swapped
    p.at("14:00").put(300, "RCOI-8")
    _heads_unread(monkeypatch, 1)
    _finish(p)
    assert {r["sid"]: r["grams"] for r in p.card["spools"]} == {42: 30.08, 229: 54.2, 243: 75.32}
    assert p.card["unresolved_usage"] == {"7": 21.9} and p.card["total_grams"] == 181.5
    assert p.card["unresolved_notes"]["7"].startswith("RCOI-8 had two spools when FCC logged the print (#231 and #300)")


def test_a_change_fcc_cant_place_is_never_filled_in_whole(p, monkeypatch):
    """... and #229, scanned while it printed with no stop near, got all of RCOI-5's grams, with no word of #42."""
    p.tick("PRINTING", 0.10).at("13:12").tick("PRINTING", 0.42)
    p.load(229)
    _heads_unread(monkeypatch, 1)
    _finish(p)
    assert {r["sid"]: r["grams"] for r in p.card["spools"]} == {243: 75.32, 231: 21.9}
    assert p.card["unresolved_usage"] == {"4": 84.28}
    assert [s["sid"] for s in p.card["unresolved_sets"]["4"]] == [42, 229]


@pytest.mark.parametrize("answer", ["came_off", None])
def test_spools_that_traded_toolheads_keep_both_their_stretches(p, monkeypatch, answer):
    p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42).at("13:08")
    for sid, pos in ((243, 4), (42, 6)):
        change = p.load(sid, pos)
        if answer:
            p.answer(change, answer)
    p.at("13:14").tick("PRINTING", 0.42)
    _heads_unread(monkeypatch, 1)
    _finish(p)
    assert {r["sid"]: r["grams"] for r in p.card["spools"]} == {42: 73.8, 243: 85.8, 231: 21.9}


@pytest.mark.parametrize("end", ["STOPPED", "FINISHED"])
@pytest.mark.parametrize("silent", ["the list", "every read"])
def test_a_card_made_while_spoolman_is_silent_goes_by_the_prints_own_record(swapped, monkeypatch, silent, end):
    """No read of the toolheads worked, and the card knew nothing of the change: one line of 84.28 g for
    RCOI-5, that took one spool."""
    p, get = swapped, spoolman_api.requests.get
    p.at("14:59").tick("PRINTING", 0.99).at("15:00")

    def down(url, *a, **k):
        if silent == "every read" or str(url).rstrip("/").endswith("/spool"):
            raise spoolman_api.requests.exceptions.ConnectionError("Spoolman doesn't answer")
        return get(url, *a, **k)
    with patch.object(spoolman_api.requests, "get", side_effect=down):
        p.tick(end, 1.0 if end == "FINISHED" else 0.99)
    card = p.card
    if silent == "the list":
        assert {r["sid"]: r["grams"] for r in card["spools"]} == {42: 30.08, 229: 54.2, 243: 75.32, 231: 21.9}
        return
    assert card["usage_map"] == {"4": 84.28, "6": 75.32, "7": 21.9} and not card["spools"]
    assert [s["sid"] for s in card["unresolved_sets"]["4"]] == [42, 229]
    assert card["unresolved_notes"]["4"].startswith(
        "RCOI-5's spool was swapped during the print (#42 to #229 at ~42%)"), card["unresolved_notes"]
    assert card["unresolved_notes"]["6"] == (
        "#243 was on RCOI-7 during the print, but FCC couldn't read it from Spoolman. Pick the spool it used.")


def test_a_figure_that_moves_while_fcc_looks_on_is_one_stop(p):
    """After five minutes at some prompts the printer tells its place in the file instead."""
    p.tick("PRINTING", 0.10).at("13:06").tick("ATTENTION", 0.42)
    p.at("13:08").weigh(42, 0.0)
    p.tick().at("13:10").tick().at("13:12").tick("ATTENTION", 0.45)
    p.swap(229)
    p.at("13:14").tick("PRINTING", 0.45)
    p.figures[0.45] = {4: 32.0, 6: 33.0, 7: 9.9}
    _finish(p)
    assert (p.used(42), p.used(229), p.card, p.rest) == (1000.0, 62.28, None, None)


@pytest.mark.parametrize("before", ["idle", "another print"])
@pytest.mark.parametrize("how", ["lost", "restart"])
@pytest.mark.parametrize("sight,at", [("PRINTING", 0.30), ("ATTENTION", 0.42)])
def test_a_print_fcc_first_saw_after_it_began_asks(p, monkeypatch, before, how, sight, at):
    """It began at 13:05, and #42 was weighed at a stop at 20%; FCC first sees it at 13:30. #42 was
    charged all of it up to 42%, on top. (One changed before that look was charged nothing.)"""
    monkeypatch.setattr(print_monitor, "_dispatch_ambiguous_edge", lambda *a, **k: None)
    p.spool(42)["used_weight"] = 0.0
    p.job = JOB - 1
    p.tick(*(("IDLE", 0.0) if before == "idle" else ("PRINTING", 0.50)))

    def meanwhile():
        p.job = JOB
        p.at("13:20").weigh(42, 990.0)
    if how == "restart":
        _down(p, "13:30", sight, at, meanwhile)
    else:
        _blind(p, "13:02", "13:03", "13:04", "13:05")
        meanwhile()
        p.at("13:30").tick(sight, at)
    p.at("13:36").tick("ATTENTION", 0.42)
    p.at("13:38").swap(229)
    p.at("13:39").tick("PRINTING", 0.42)
    p = _finish(p)
    assert p.card["asks_because"] == "FCC couldn't see the printer when this print started"
    assert p.used(42) == 10.0 and p.used(229) == 10.0


def test_a_spool_that_printed_on_a_head_thats_empty_at_the_end_too(ran_out):
    """RCOI-7 was done, so its #243 went onto RCOI-5 where #42 ran out."""
    ran_out.swap(243)
    _record_had(ran_out, 243, 0.0)
    ran_out.at("13:09").tick("PRINTING", 0.42)
    _asks(_finish(ran_out), "#243 printed on RCOI-7 and RCOI-5")


@pytest.mark.parametrize("end", ["finished", "cancelled"])
def test_a_spool_weighed_on_a_head_that_never_changed_asks_too(swapped, end):
    """#243 was weighed on RCOI-7 while the print ran on. RCOI-5's change was answered, so no card
    opened, and it was charged all its grams on top."""
    p = swapped.at("13:40").tick("PRINTING", 0.70)
    p.at("13:41").weigh(243, 850.0)
    p.at("13:43").tick("PRINTING", 0.70)
    why = "#243 was weighed on Quick-Weigh at 13:41, while FCC had it on RCOI-7"
    if end == "finished":
        _asks(_finish(p), why)
    else:
        p.usage = {4: 58.0, 6: 52.7, 7: 15.3}
        p.at("14:00").tick("STOPPED", 0.70)
        (row,) = [r for r in p.card["spools"] if r["sid"] == 243]
        assert row["weighed"]["during"] and row["weighed"]["words"] == why and row["prefill"] == row["grams"]


@pytest.mark.parametrize("typed", ["before it came off", "after"])
@pytest.mark.parametrize("was", ["told_first", "back_on"])
def test_a_weight_typed_after_that_weighing_leaves_the_rest_in_doubt(request, was, typed):
    """Weighed in FCC on the way, then its weight typed on Spoolman's own page around the stop it
    came off at. The card asked about it, over a row that said only the rest was still to charge."""
    p = request.getfixturevalue(was)
    if was == "told_first":         # "FCC had it wrong", and weighed at that stop
        sid, stop, rest = 229, 0.70, 27.92
        p.at("13:08").weigh(229, 959.92)
        p.at("13:09").tick("PRINTING", 0.42)
    else:                           # weighed off its head, and put back on at 70%
        sid, stop, rest = 42, 0.85, 14.0
        p.at("13:41").weigh(42, 969.92)
        p.at("13:42").swap(42)
        p.at("13:43").tick("PRINTING", 0.70)
        p.figures[0.85] = {4: 72.0, 6: 60.0, 7: 17.0}
    p.at("14:00").tick("PAUSED", stop)
    if typed == "before it came off":
        p.at("14:01").spool(sid)["used_weight"] += rest
    p.at("14:02").swap(300)
    if typed == "after":
        p.at("14:03").spool(sid)["used_weight"] += rest
    p.at("14:05").tick("PRINTING", stop)
    when = "while it was on" if typed == "before it came off" else "after it came off"
    _asks(_finish(p), f"#{sid} changed weight {when} RCOI-5, and FCC can't tell whether that counted this print",
          counted=30.08, by="13:06")


def test_a_weight_typed_on_a_head_that_never_changed_asks_too(swapped):
    """#243 was put on a scale at a pause, and what it had left typed on Spoolman's own page."""
    p = swapped.at("13:40").tick("PAUSED", 0.70)
    p.at("13:41").spool(243)["used_weight"] = 152.7
    p.at("13:43").tick("PRINTING", 0.70)
    _asks(_finish(p), "#243 changed weight while it was on RCOI-7, and FCC can't tell whether that counted this print")


def test_an_older_prints_charge_on_a_head_that_never_changed_is_no_doubt(swapped):
    """The last print's file took 20 minutes to read, so its charge came during this one."""
    swapped.at("13:20").spool(243)["used_weight"] += 12.5
    weigh_stamps.note_charge(243, 12.5)
    p = _finish(swapped)
    assert (p.used(243), p.used(42), p.used(229), p.card, p.rest) == (187.82, 992.28, 64.2, None, None)


# A print whose only answer was "FCC had it wrong" has no swap, and was charged as one nobody
# was asked about: no weighing during it was looked for.

@pytest.mark.parametrize("how", ["at once", "from the queue"])
@pytest.mark.parametrize("sid,what", [
    (229, "typed"), (243, "typed"), (243, "weighed")])
def test_a_print_whose_record_was_put_right_asks_about_a_spool_weighed_later(told_first, sid, what, how):
    p = told_first.at("13:09").tick("PRINTING", 0.42)
    p.at("13:40").tick("PRINTING", 0.70)
    p.at("13:41")
    if what == "weighed":
        p.weigh(sid, 847.3)
    else:
        p.spool(sid)["used_weight"] += 52.7
    p.at("13:43").tick("PRINTING", 0.70)
    p.no_file = how == "from the queue"
    _finish(p)
    if p.no_file:
        assert p.card is None and p.ledger is None
        p.no_file = False
        p.at("15:10").tick("IDLE", 0.0)
        print_monitor._process_pending_cancel_fetches({INDX: {"state": "IDLE"}}, "http://fb")
    head, line, grams = {229: ("RCOI-5", 4, 84.28), 243: ("RCOI-7", 6, 75.32)}[sid]
    _held(p, sid, line, grams, f"#{sid} was weighed on Quick-Weigh at 13:41, while FCC had it on {head}, and FCC can't "
          f"tell how much of this print's {grams:.2f} g the scale counted" if what == "weighed" else
          f"#{sid} changed weight while it was on {head}, and FCC can't tell whether that counted this print's "
          f"{grams:.2f} g")
    # The other heads are charged, and nothing says a spool was changed during this print.
    assert (p.used(231), p.used(243) if sid == 229 else p.used(229)) == (121.9, 175.32 if sid == 229 else 94.28)
    assert not p.said("mid-print") and not p.said("still asks")


@pytest.mark.parametrize("weighed", [True, False])
@pytest.mark.parametrize("how", ["at once", "from the queue"])
def test_that_holds_when_spoolman_was_down_as_the_print_ended(told_first, monkeypatch, how, weighed):
    """The heads couldn't be read then, and what FCC had kept of the print's start went with them:
    #243, weighed on RCOI-7 at 13:41, was charged all its grams on top, with no card."""
    p = told_first.at("13:09").tick("PRINTING", 0.42)
    p.at("13:40").tick("PRINTING", 0.70)
    if weighed:
        p.at("13:41").weigh(243, 847.3)
    p.at("13:43").tick("PRINTING", 0.70)
    p.no_file = how == "from the queue"
    with monkeypatch.context() as down:
        down.setattr(print_monitor, "_capture_end_heads", lambda *a, **k: None)
        _finish(p)
    if p.no_file:
        assert p.card is None and p.ledger is None
        p.no_file = False
        p.at("15:10").tick("IDLE", 0.0)
        print_monitor._process_pending_cancel_fetches({INDX: {"state": "IDLE"}}, "http://fb")
    if not weighed:
        assert (p.used(42), p.used(229), p.used(243), p.card) == (962.2, 94.28, 175.32, None)
        return
    _held(p, 243, 6, 75.32, "#243 was weighed on Quick-Weigh at 13:41, while FCC had it on RCOI-7, and FCC can't tell "
          "how much of this print's 75.32 g the scale counted")
    assert (p.used(229), p.used(231)) == (94.28, 121.9)


def test_one_head_whose_file_has_two_tools_says_nothing_of_a_swap_to_the_same_spool(monkeypatch):
    """Weighed at the stop it was put right at, #229 can't be split there on a printer with one
    toolhead and a file with several tools: the card said "swapped (#229 to #229 at ~42%) …
    weigh both", and had no row for it."""
    monkeypatch.setattr(sys.modules[__name__], "HEADS", [("RCOI-5", 4)])
    with Print(monkeypatch) as p:
        p.usage = {4: 84.28, 6: 21.9}
        p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
        p.at("13:07").swap(229, answer="out_of_date")
        p.at("13:08").weigh(229, 959.92)
        p.at("13:09").tick("PRINTING", 0.42)
        card = _asks(_finish(p), "#229 was weighed on Quick-Weigh at 13:08, while FCC had it on RCOI-5")
        assert [(r["sid"], r["grams"]) for r in card["spools"]] == [(229, 84.28)]
        assert "#229 to #229" not in json.dumps(card["unresolved_notes"]) and "4" not in card["unresolved_usage"]


def test_a_record_put_right_while_fcc_couldnt_see_the_printer_says_nothing_of_one_either(p):
    """#229 was weighed at 13:03, on RCOI-5, where FCC had #42; the INDX was out of reach when
    FCC was told."""
    p.figures[0.20] = {4: 14.0, 6: 15.0, 7: 4.0}
    p.tick("PRINTING", 0.10).at("13:03").weigh(229, 980.0)
    p.at("13:04").tick("PRINTING", 0.20)
    _blind(p, "13:05", "13:06", "13:07")
    p.at("13:08").swap(229, answer="out_of_date")
    p.at("13:09").tick("PRINTING", 0.42)
    card = _finish(p).card
    assert card["asks_because"] == "FCC couldn't see the printer when RCOI-5's spool changed"
    assert [(r["sid"], r["grams"]) for r in card["spools"]] == [(229, 84.28), (243, 75.32), (231, 21.9)]
    (row,) = [r for r in card["spools"] if r["sid"] == 229]
    assert row["weighed"]["words"] == "#229 was weighed on Quick-Weigh at 13:03, while FCC had it on RCOI-5"
    assert not card.get("unresolved_usage") and not card.get("unresolved_notes")


@pytest.mark.parametrize("answer,end", [("came_off", "finished"), ("came_off", "cancelled"), ("out_of_date", "finished")])
def test_one_loaded_on_an_empty_head_mid_print_isnt_said_to_have_been_on_it(p, answer, end):
    """RCOI-7 was empty as the print began. #300 was weighed on its cart, then loaded there at the
    run-out: FCC never saw when, and said it was weighed "while FCC had it on RCOI-7"."""
    p.put(243, "CR-CT-2-R1")
    p.at("13:00").tick("PRINTING", 0.10)
    p.at("13:03").weigh(300, 900.0)
    p.at("13:06").tick("ATTENTION", 0.42)
    p.at("13:08").swap(229, answer=answer)
    p.at("13:09").load(300, pos=6)
    p.at("13:10").tick("PRINTING", 0.42)
    why = "#300 was weighed on Quick-Weigh at 13:03, during this print"
    if end == "finished" and answer == "came_off":
        _asks(_finish(p), why)
    elif end == "finished":     # no head changed: its grams alone wait
        _held(_finish(p), 300, 6, 75.32, f"{why}, and FCC can't tell how much of this print's 75.32 g the scale counted")
        assert (p.used(229), p.used(231)) == (94.28, 121.9)
    else:
        p.usage = {4: 58.0, 6: 52.7, 7: 15.3}
        p.at("13:40").tick("STOPPED", 0.70)
        assert _row(p, 300)["weighed"]["words"] == why


@pytest.mark.parametrize("missed", [0, 1])
def test_a_print_fcc_saw_begin_is_no_such_print(p, missed):
    p.at("12:59").tick("IDLE", 0.0)
    _blind(p, *["12:59:10"] * missed)
    p.at("12:59:20").tick("PRINTING", 0.0)
    p.at("13:06").tick("ATTENTION", 0.42)
    p.at("13:08").swap(229)
    p.at("13:09").tick("PRINTING", 0.42)
    _finish(p)
    assert (p.used(42), p.used(229), p.card, p.rest) == (992.28, 64.2, None, None)


@pytest.mark.parametrize("start", ["off all night, one idle look", "the last print's end still up", "busy for ten minutes",
                                   "FCC restarted while it was idle"])
def test_an_ordinary_start_asks_nothing(p, start):
    p.spool(42)["used_weight"] = 0.0
    p.job = JOB - 1
    p.at("08:00").tick("PRINTING", 0.50).tick("FINISHED", 1.0)
    had = p.used(42)
    if start == "off all night, one idle look":
        _blind(p, *(f"{h}:{m:02}" for h in (9, 10, 11) for m in range(0, 60, 10)))
        p.at("12:59:40").tick("IDLE", 0.0)
    elif start == "FCC restarted while it was idle":
        _down(p.at("12:00").tick("IDLE", 0.0), "12:59:40", "IDLE", 0.0)
    elif start == "busy for ten minutes":
        for n in range(20):
            p.at(f"12:{50 + n // 2}:{n % 2 * 30:02}").tick("BUSY", 0.0)
    else:
        p.at("12:59:40").tick()
    p.job = JOB
    p.at("13:00").tick("PRINTING", 0.0).at("13:06").tick("ATTENTION", 0.42)
    p.at("13:08").swap(229)
    p.at("13:09").tick("PRINTING", 0.42)
    _finish(p)
    assert p.card is None and (p.used(42), p.used(229)) == (round(had + 30.08, 2), 64.2)


# =========================================================================== #
# What isn't charged after all                                                #
# =========================================================================== #

def test_the_new_spool_weighed_after_the_print_ended_holds_only_its_own_share(swapped):
    """Decision 1 (Derek, 2026-11-20), as on any head: #229 is weighed while the file
    downloads, and only its 54.2 g wait, filled in with 0 g."""
    swapped.during = lambda: swapped.at("15:20").weigh(229, 930.0)
    p = _finish(swapped)
    assert (p.used(42), p.used(229), p.used(243)) == (992.28, 70.0, 175.32)
    assert p.card is None and p.rest["unresolved_usage"] == {"4": 54.2}
    assert p.rest["shortfall_prefill"] == {"4": 0.0}
    assert p.ledger["grams"] == 127.3 and p.ledger["shortfall"] == 54.2
    assert len(p.said("was weighed on Quick-Weigh at 15:20")) == 1


@pytest.mark.parametrize("end", ["FINISHED", "STOPPED"])
@pytest.mark.parametrize("who", ["the new spool", "one on a toolhead that never changed"])
def test_one_weighed_in_the_print_and_again_after_it_with_the_same_reading(p, who, end):
    """Its toolhead had printed its last gram when it was weighed, and it is weighed once more
    before the file comes. Its record didn't change, so FCC took no notice, and charged those
    grams on top of the scale."""
    sid, truth, grams = (300, 26.1, "21.10") if who == "the new spool" else (243, 152.7, "52.70")
    p.spool(42)["used_weight"] = 100.0
    p.usage = {4: 84.28, 6: 52.7, 7: 21.9} if end == "FINISHED" else {4: 70.0, 6: 52.7, 7: 18.0}
    p.at("13:00").tick("PRINTING", 0.0).tick("PRINTING", 0.10)
    p.at("13:06").tick("PAUSED", 0.42).at("13:08")
    p.swap(300, pos=6) if sid == 300 else p.swap(229)
    p.at("13:09").tick("PRINTING", 0.42)
    p.at("14:09").tick("PRINTING", 0.80)
    p.at("14:10").weigh(sid, 1000.0 - truth)
    p.no_file = True
    p.at("14:20").tick("PRINTING", 0.85)
    p.at("15:00").tick(end, 1.0 if end == "FINISHED" else 0.85)
    p.at("15:05").weigh(sid, 1000.0 - truth)
    p.no_file = False
    p.at("15:30").tick("IDLE", 0.0)
    print_monitor._process_pending_cancel_fetches({INDX: {"state": "IDLE"}}, "http://fb")
    words = (f"#{sid} on RCOI-7 was weighed on Quick-Weigh at 15:05, after this print ended (at 15:00), so the "
             f"scale already counted its {grams} g")
    if end == "FINISHED":
        assert (p.used(sid), p.card) == (truth, None)
        assert p.rest["shortfall_prefill"] == {"6": 0.0} and p.rest["shortfall_causes"]["6"]["words"] == words
        return
    row = _row(p, sid)
    assert (row["prefill"], row["weighed"]["known_order"], row["weighed"]["words"]) == (0.0, True, words), row


def test_an_apply_sees_one_weighed_again_meanwhile_with_the_same_reading(swapped):
    """Weighed while it printed, #243's row fills its grams in and says FCC can't tell what the
    scale had of them. Weighed again before the Apply it reads the same, so the scale has them all,
    and the Apply charged them on top."""
    p = swapped
    p.usage = {4: 70.0, 6: 52.7, 7: 18.0}
    p.at("14:09").tick("PRINTING", 0.80)
    p.at("14:10").weigh(243, 847.3)
    p.at("15:00").tick("PRINTING", 0.85).tick("STOPPED", 0.85)
    assert (_row(p, 243)["prefill"], _row(p, 243)["weighed"]["known_order"]) == (52.7, False)
    p.at("15:05").weigh(243, 847.3)
    boxes = {f"_{r['sid']}": r["grams"] for r in p.card["spools"]}
    out = _confirm(p, **boxes)
    assert p.used(243) == 152.7, out
    row = _row(p, 243)
    assert (row["prefill"], row["weighed"]["known_order"]) == (0.0, True) and "at 15:05" in row["weighed"]["words"]
    _confirm(p, _243=12.0)                  # a figure typed over that is the person's own
    assert p.used(243) == 164.7 and p.card is None


def test_two_spools_held_on_one_head_ask_about_the_one_fcc_cant_place(swapped, monkeypatch):
    """#42's weight changes on Spoolman's own page between the plan and its charge, and #229
    was weighed after the end: the card's line fills in the grams it can't tell about."""
    swapped.during = lambda: swapped.at("15:20").weigh(229, 930.0)
    real, seen = print_deduct._spool_read, []

    def _read(sid):
        seen.append(str(sid))
        if str(sid) == "42" and seen.count("42") == 2:
            swapped.spool(42)["used_weight"] = 994.0
        return real(sid)
    monkeypatch.setattr(print_deduct, "_spool_read", _read)
    p = _finish(swapped)
    assert (p.used(42), p.used(229)) == (994.0, 70.0)
    assert p.rest["unresolved_usage"] == {"4": 84.28} and p.rest["shortfall_prefill"] == {"4": 30.08}
    cause = p.rest["shortfall_causes"]["4"]
    assert cause["sid"] == 42 and cause["words"].endswith(
        "FCC can't tell whether the scale counted this print's 30.08 g; 54.20 g of the line are #229's, held too")


@pytest.fixture
def short(swapped):
    """#42's record had 20 g left, 10.08 g less than it printed."""
    _record_had(swapped, 42, 980.0)
    return swapped


@pytest.fixture
def short_as_it_printed(p):
    """... changed as the print went on, at 42%: no stop says that nothing else had fed RCOI-5."""
    p.tick("PRINTING", 0.10).at("13:06").tick("PRINTING", 0.42)
    p.swap(229)
    _record_had(p, 42, 980.0)
    return p


TOO_LITTLE = (f"⚠️ {INDX} RCOI-5: {WHITE} had only 20.0g left, so 10.08g of this print weren't charged to any spool. "
              "If there is filament left on it, weigh it.")


@pytest.mark.parametrize("weighed", [True, False])
def test_a_held_spools_line_counts_only_its_own_share(short_as_it_printed, weighed):
    """... and #229's weight changed while the file downloaded: two things on one head. The line
    said #229 had printed 64.28 g, and filled that in for a weight typed on Spoolman's page."""
    p = short_as_it_printed
    p.during = lambda: (p.at("15:20").weigh(229, 930.0) if weighed else
                        p.at("15:20").spool(229).update(used_weight=70.0))
    _finish(p)
    assert (p.used(42), p.used(229)) == (1000.0, 70.0)
    assert p.rest["unresolved_usage"] == {"4": 54.2} and p.rest["total_grams"] == 54.2
    assert p.rest["shortfall_prefill"] == {"4": 0.0 if weighed else 54.2}
    words = p.rest["shortfall_causes"]["4"]["words"]
    assert words.endswith("54.20 g; 10.08 g more went to no spool, as #42's record hit 0 g"), words
    (line,) = p.said("15:00")
    assert _named("10.08 g more went to no spool, as #42's record hit 0 g") in _shown(line), line
    assert p.ledger["grams"] == round(20.0 + 75.32 + 21.9, 2) and p.ledger["shortfall"] == 64.28


def test_a_spool_whose_record_had_less_left_than_it_printed(short):
    """Derek, 2026-12-29: "I think 1 is fine. If it's wrong, and theres still something left, a re-weigh
    would fix it". It fed RCOI-5 till that stop, so no other spool owes the rest: one line, no card."""
    p = _finish(short)
    assert (p.used(42), p.used(229), p.used(243)) == (1000.0, 64.2, 175.32)
    assert (p.card, p.rest, p.said("weren't charged")) == (None, None, [TOO_LITTLE])
    assert (p.ledger["grams"], p.ledger["short"]) == (171.42, 10.08) and "shortfall" not in p.ledger
    assert not p.said("wasn't deducted")


def test_its_card_opens_still_when_it_came_off_as_the_print_went_on(short_as_it_printed):
    """The printer may have gone on from a spool joined to it before that, and nobody would hear of it."""
    p = _finish(short_as_it_printed)
    assert (p.used(42), p.used(229), p.said("weren't charged")) == (1000.0, 64.2, [])
    assert p.rest["unresolved_usage"] == {"4": 10.08} and "short" not in p.ledger
    assert p.rest["shortfall_causes"]["4"]["why"] == "ran_out" and p.rest["shortfall_causes"]["4"]["sid"] == 42


def test_nor_when_it_was_scanned_after_the_print_had_gone_on(ran_out):
    """Resumed first, scanned after: it came off at that stop."""
    p = ran_out
    p.at("13:09").tick("PRINTING", 0.42)
    p.at("13:10").swap(229)
    _record_had(p, 42, 980.0)
    _finish(p)
    assert (p.used(42), p.used(229), p.card, p.rest) == (1000.0, 64.2, None, None)
    assert p.said("weren't charged") == [TOO_LITTLE]


@pytest.mark.parametrize("ends_on_it", [False, True])
def test_a_spool_that_went_back_on_and_ran_short(swapped, ends_on_it):
    """#42 again from 70% on, and off for #300 at 85%, or on RCOI-5 to the end, where the printer may have
    gone on from a spool joined to it."""
    p = swapped
    if ends_on_it:
        p.at("13:40").tick("ATTENTION", 0.70)
        p.at("13:42").swap(42)
        p.at("13:43").tick("PRINTING", 0.70)
    else:
        _again_from_70_to_85(p)
    _record_had(p, 42, 980.0)
    _finish(p)
    used = 30.08 + (26.28 if ends_on_it else 12.0)
    assert (p.used(42), p.used(229), p.card) == (1000.0, 37.92, None)
    if ends_on_it:
        assert p.rest["unresolved_usage"] == {"4": round(used - 20, 2)} and p.said("weren't charged") == []
    else:
        assert p.rest is None and p.said("weren't charged") == [TOO_LITTLE.replace("10.08g", f"{used - 20:.2f}g")]
        assert p.ledger["short"] == round(used - 20, 2)


def _again_from_70_to_85(p):
    """#42 went back on RCOI-5 at 70%, and off for #300 at 85%, both at a stop."""
    p.figures[0.85] = {4: 70.0, 6: 60.0, 7: 18.0}
    p.at("13:40").tick("ATTENTION", 0.70)
    p.at("13:42").swap(42)
    p.at("13:43").tick("PRINTING", 0.70)
    p.at("14:10").tick("ATTENTION", 0.85)
    p.at("14:12").swap(300)
    p.at("14:13").tick("PRINTING", 0.85)
    return p


def test_one_that_came_off_as_it_printed_once_still_asks(p):
    """The first time as the print went on, the second at a stop: which of the two it had too little for, FCC can't say."""
    p.tick("PRINTING", 0.10).at("13:06").tick("PRINTING", 0.42)
    p.swap(229)
    _again_from_70_to_85(p)
    _record_had(p, 42, 980.0)
    _finish(p)
    assert (p.used(42), p.used(229), p.used(300), p.card) == (1000.0, 37.92, 19.28, None)
    assert p.rest["unresolved_usage"] == {"4": 22.08} and p.said("weren't charged") == []


def test_one_put_on_as_it_printed_still_asks(short_as_it_printed):
    """#229 went on as the print went on, where nothing says #42 (or a spool joined to it) had stopped, and ran out
    at a stop at 70%: #42 may owe what its record was short of."""
    p = short_as_it_printed
    _record_had(p, 229, 988.0)
    p.at("13:07").tick("PRINTING", 0.43).at("13:40").tick("ATTENTION", 0.70).at("13:42").swap(300)
    _finish(p.at("13:43").tick("PRINTING", 0.70))
    assert (p.used(42), p.used(229), p.used(300), p.card) == (1000.0, 1000.0, 31.28, None)
    assert p.rest["unresolved_usage"] == {"4": 26.0} and p.said("weren't charged") == []
    assert p.rest["shortfall_causes"]["4"]["sids"] == [42, 229]


def test_what_the_scale_had_of_it_is_no_part_of_what_its_record_was_short_of(swapped):
    """Weighed while it was off, 5 g left: its 30.08 g till then are the scale's, and it had 5 g for the 12 after."""
    swapped.at("13:20").weigh(42, 5.0)
    p = _finish(_again_from_70_to_85(swapped))
    assert (p.used(42), p.card, p.rest) == (1000.0, None, None)
    assert p.said("so 7.00g of this print weren't charged") and (p.ledger["counted"], p.ledger["short"]) == (30.08, 7.0)


@pytest.mark.parametrize("seed", range(60))
def test_every_gram_of_an_answered_print_is_charged_said_or_asked_about_once(p, seed):
    """One to three changes of RCOI-5 at stops or as it printed, some spools weighed after they came off, and
    records with anything from nothing to plenty left."""
    rng = random.Random(seed)
    p.figures = {0.25: {4: 21.0, 6: 18.0, 7: 5.0}, 0.50: {4: 40.5, 6: 37.0, 7: 11.0}, 0.75: {4: 63.0, 6: 56.0, 7: 16.0}}
    left = {42: rng.choice([0.0, 3.0, 18.5, 60.0, 500.0]), 229: rng.choice([4.0, 11.5, 300.0]), 300: rng.choice([2.0, 15.0, 400.0])}
    for sid, had in left.items():
        p.spool(sid)["used_weight"] = 1000.0 - had
    p.at("13:00").tick("PRINTING", 0.0).at("13:01").tick("PRINTING", 0.10)
    on, runs, weighed = 42, [[42, None, None]], {}            # [spool, from, how it came off]; what the scale had: runs before
    for n, at in enumerate(sorted(rng.sample([0.25, 0.50, 0.75], rng.randint(1, 3)))):
        how = rng.choice(["ATTENTION", "PAUSED", "PRINTING"])
        p.at(f"13:{10 + 12 * n:02d}").tick(how, at)
        new = rng.choice([s for s in (42, 229, 300) if s != on])
        p.at(f"13:{11 + 12 * n:02d}").swap(new)
        p.at(f"13:{12 + 12 * n:02d}").tick("PRINTING", at)
        runs[-1][2] = (at, how)
        runs.append([new, at, None])
        if rng.random() < 0.3 and on not in weighed:
            p.at(f"13:{14 + 12 * n:02d}").weigh(on, left[on] if left[on] > 9 else 9.0)
            weighed[on] = len(runs)
        on = new
    _finish(p)
    led, card = p.ledger, p.rest
    assert p.card is None and led, (runs, p.log[-3:])
    asked = sum(sum(card["unresolved_usage"].values()) for card in [card] if card)
    parts = [led["grams"], led.get("counted", 0), led.get("short", 0), led.get("shortfall", 0)]
    assert round(sum(parts), 2) == 181.5 and (asked == led.get("shortfall") if card else led.get("shortfall", 0) < 1.0), (runs, led)
    lines = [_shown(m) for m in p.said("weren't charged to any spool")]
    said = sum(float(m.split("so ")[1].split("g of this")[0]) for m in lines)
    assert round(said, 2) == led.get("short", 0), (runs, lines)
    # A card only where a spool that ran short fed RCOI-5 to the end, or went on or came off as the print went on,
    # and no line about one of those. What the scale counted of it is no doubt.
    in_doubt = {run[0] for n, run in enumerate(runs) if n >= weighed.get(run[0], 0) and (
        run[2] is None or "PRINTING" in (run[2][1], runs[n - 1][2][1] if n else ""))}
    assert not {int(re.search(r"RCOI-5: #(\d+)", m)[1]) for m in lines} & in_doubt, (runs, lines)
    if card:
        cause = card["shortfall_causes"]["4"]
        assert {str(s) for s in cause.get("sids") or [cause["sid"]]} <= {str(s) for s in in_doubt}, (runs, cause)


def test_a_hundredth_too_few_is_no_word_at_all(swapped):
    _record_had(swapped, 42, 969.96)            # 30.04 g for its 30.08
    p = _finish(swapped)
    assert (p.used(42), p.card, p.rest, p.said("weren't charged")) == (1000.0, None, None, [])
    assert "short" not in p.ledger and "shortfall" not in p.ledger


def test_its_card_opens_still_when_fcc_had_the_spool_after_it_wrong(p):
    """#229's label, read as it printed, was the wrong one: #300 is on RCOI-5 since then. So #42 came off
    as the print went on, whichever spool came after it."""
    p.tick("PRINTING", 0.10).at("13:06").tick("PRINTING", 0.42)
    p.load(229)
    p.at("13:40").tick("PAUSED", 0.70)
    p.at("13:41").swap(300, answer="out_of_date")
    p.at("13:42").tick("PRINTING", 0.70)
    _record_had(p, 42, 980.0)
    _finish(p)
    assert (p.used(42), p.used(229), p.used(300), p.card) == (1000.0, 10.0, 59.2, None)
    assert p.rest["unresolved_usage"] == {"4": 10.08} and p.said("weren't charged") == []


def test_the_other_spool_ran_short_too(short):
    """#229's record had 40 g for its 54.2, and it was on RCOI-5 at the end: the card asks about those 14.2 g,
    names it alone, and offers #42 as run out."""
    _record_had(short, 229, 960.0)
    p = _finish(short)
    cause = p.rest["shortfall_causes"]["4"]
    assert p.rest["unresolved_usage"] == {"4": 14.2} and (cause["why"], cause["sid"]) == ("ran_out", 229)
    assert "sids" not in cause and p.said("weren't charged") == [TOO_LITTLE]
    assert {h["sid"]: h["archived"] for h in p.rest["heads_at_end"] if h["position"] == 4} == {42: True, 229: True}
    (line,) = p.said("wasn't deducted")
    assert _shown(line).startswith(f"⚠️ {INDX}: 14.20g of '{FILE}' wasn't deducted ({SNOW}'s record hit 0 g on RCOI-5) —")


def test_the_other_spools_question_says_nothing_of_it(short):
    """#229 was weighed after the print: its card asks about its own grams alone."""
    short.during = lambda: short.at("15:20").weigh(229, 930.0)
    p = _finish(short)
    assert p.rest["unresolved_usage"] == {"4": 54.2} and p.rest["shortfall_prefill"] == {"4": 0.0}
    assert p.rest["shortfall_causes"]["4"]["words"].endswith("54.20 g") and p.said("weren't charged") == [TOO_LITTLE]
    assert (p.ledger["shortfall"], p.ledger["short"]) == (54.2, 10.08)


def test_a_write_spoolman_refuses_waits_on_the_card(swapped):
    swapped.sm.script("PATCH", "/api/v1/spool/42", (500, {"message": "nope"}))
    p = _finish(swapped)
    assert (p.used(42), p.used(229)) == (962.2, 64.2)
    (row,) = p.rest["spools"]
    assert (row["sid"], row["grams"], row["unconfirmed_write"]) == (42, 30.08, True)
    assert p.rest["unresolved_usage"] == {}
    assert p.said("❌")[0].startswith(f"❌ {INDX} RCOI-5: failed to auto-deduct from {WHITE}: ")
    (line,) = p.said("wasn't deducted")       # its row names its spool: nothing to pick
    assert _shown(line).endswith(f"Spoolman didn't confirm {WHITE}'s write on RCOI-5) — Apply it again in "
                                 "🛑 Review, or Discard."), line


def test_two_writes_refused_beside_a_line_with_no_spool_say_what_to_do(swapped):
    p = swapped
    p.sm.script("PATCH", "/api/v1/spool/42", (500, {"message": "nope"}))
    p.sm.script("PATCH", "/api/v1/spool/231", (500, {"message": "nope"}))
    _finish(p)
    assert len(p.rest["spools"]) == 2
    assert _shown(p.said("wasn't deducted")[0]).endswith(" — Apply them again in 🛑 Review, or Discard.")


def test_a_line_with_no_spool_is_still_a_pick(short_as_it_printed):
    short_as_it_printed.sm.script("PATCH", "/api/v1/spool/231", (500, {"message": "nope"}))
    p = _finish(short_as_it_printed)
    assert len(p.rest["spools"]) == 1 and p.rest["unresolved_usage"]
    assert p.said("wasn't deducted")[0].endswith(" — pick the spool that took it in 🛑 Review, or Discard.")


def test_a_spool_fcc_cant_read_at_the_charge_gets_its_own_row(swapped, monkeypatch):
    """Read for the plan, gone a moment later: never charged to the head's other spool."""
    real, seen = print_deduct._spool_read, []

    def _read(sid):
        seen.append(str(sid))
        return None if str(sid) == "42" and seen.count("42") > 1 else real(sid)
    monkeypatch.setattr(print_deduct, "_spool_read", _read)
    p = _finish(swapped)
    assert (p.used(42), p.used(229)) == (962.2, 64.2)
    (row,) = p.rest["spools"]
    assert (row["sid"], row["grams"], row["unread"], "unconfirmed_write" in row) == (42, 30.08, True, False)
    (line,) = p.said("wasn't deducted")
    assert "FCC couldn't read #42 Acme PETG (White) from Spoolman" in _shown(line), line


class _Killed(BaseException):
    """FCC's process, stopped."""


@pytest.mark.parametrize("how", ["a bug", "FCC stopped"])
def test_a_charge_cut_off_midway_is_never_retried_and_says_what_it_charged(swapped, monkeypatch, how):
    """#42 had its share when the charge broke off. The line named no spool, so a person couldn't
    tell which to weigh, and no card had opened."""
    monkeypatch.setattr(print_monitor, "_ABANDONED_COMPLETIONS", set())
    p, real = swapped, print_deduct._charge_part

    def _breaks(printer, part, *a):
        if part["sid"] == 229:
            raise RuntimeError("boom (test)") if how == "a bug" else _Killed()
        return real(printer, part, *a)
    monkeypatch.setattr(print_deduct, "_charge_part", _breaks)
    p.at("15:00").tick("PRINTING", 0.99)
    if how == "a bug":
        p.tick("FINISHED", 1.0)
    else:
        with pytest.raises(_Killed):
            p.tick("FINISHED", 1.0)
        monkeypatch.setattr(print_deduct, "_charge_part", real)
        print_monitor._process_pending_cancel_fetches({INDX: {"state": "IDLE"}}, "http://fb")
    assert (p.used(42), p.used(229), p.used(243), p.used(231)) == (992.28, 10.0, 100.0, 100.0)
    (line,) = [m for c, m, _hex in p.log if c == "ERROR"]
    assert _shown(line).endswith(
        f"charg{'ed' if how == 'a bug' else 'ing the spools (FCC restarted, or a write failed'}). {WHITE} was "
        f"charged 30.1g; {SNOW}, #231 Acme PETG (Gray) and #243 Acme PETG (Black) weren't charged: weigh the "
        "ones this print used."), line


OTHERS = f"{SNOW}, #231 Acme PETG (Gray) and #243 Acme PETG (Black) weren't charged"


@pytest.mark.parametrize("what, words", [
    ("weighed since it came off", f" {OTHERS}: weigh the ones this print used."),
    ("weighed since the print ended", f" {WHITE} was charged 30.1g; #231 Acme PETG (Gray) and #243 Acme PETG (Black) "
                                      "weren't charged: weigh the ones this print used."),
    ("another print's charge", f" {WHITE}, {OTHERS}: weigh the ones this print used."),
    ("a write nobody noted", f" {WHITE} was charged 30.1g; {OTHERS}: weigh the ones this print used."),
    ("Spoolman still starting", " #42 was charged 30.1g; #229, #231 and #243 weren't charged, as far as FCC can tell: "
                                "weigh the ones this print used."),
])
def test_a_cut_off_charges_line_tells_a_charge_from_anything_else(swapped, monkeypatch, what, words):
    """A weighing read as a charge of its grams, another print's 10 g kept #42 off the list to weigh, and
    with Spoolman still starting after a power cut the line named no spool at all."""
    monkeypatch.setattr(print_monitor, "_ABANDONED_COMPLETIONS", set())
    p, real, note = swapped, print_deduct._charge_part, weigh_stamps.note_charge
    p.at("13:30")
    if what == "weighed since it came off":
        p.weigh(42, 7.7)
    elif what == "another print's charge":
        p.spool(42)["used_weight"] += 10
        weigh_stamps.note_charge(42, 10)

    def _breaks(printer, part, *a):
        if part["sid"] == (42 if what == "another print's charge" else 229):
            raise _Killed()
        return real(printer, part, *a)
    monkeypatch.setattr(print_deduct, "_charge_part", _breaks)
    if what == "a write nobody noted":
        monkeypatch.setattr(weigh_stamps, "note_charge", lambda *a, **k: None)
    p.at("15:00").tick("PRINTING", 0.99)
    with pytest.raises(_Killed):
        p.tick("FINISHED", 1.0)
    monkeypatch.setattr(weigh_stamps, "note_charge", note)
    if what == "weighed since the print ended":
        p.at("15:10").weigh(229, 900.0)
    down = requests.exceptions.ConnectionError("refused")
    with patch.object(spoolman_api.requests, "get", side_effect=down if what == "Spoolman still starting" else p.sm.get):
        print_monitor._process_pending_cancel_fetches({INDX: {"state": "IDLE"}}, "http://fb")
    (line,) = [m for c, m, _hex in p.log if c == "ERROR"]
    assert _shown(line).endswith(f"(FCC restarted, or a write failed).{words}"), _shown(line)


def test_a_spool_whose_figure_fcc_never_read_is_judged_by_its_own_record(p):
    """FCC couldn't read #42 as it came off a toolhead this print never used, so only its record of its own
    charges says whether that charge had got to it."""
    rec = {"charging_since": p.now, "swap_log": [{"from_sid": 42, "at": p.now - 60}]}
    assert _shown(print_deduct.charged_midway(rec)) == (
        f" {WHITE} wasn't charged, as far as FCC can tell: weigh the ones this print used.")
    p.at("13:01")
    weigh_stamps.note_charge(42, 30.08)
    assert _shown(print_deduct.charged_midway(rec)) == f" {WHITE} was charged 30.1g; weigh them to be sure."


# =========================================================================== #
# Beside the change                                                           #
# =========================================================================== #

@pytest.fixture
def unused_head_weighed(p):
    """#300 sits on RCOI-1, which this print never used, and is weighed during the download."""
    p.put(300, "RCOI-1")
    p.usage = {6: 75.32, 7: 21.9}
    p.during = lambda: p.at("15:20").weigh(300, 900.0)
    return p


def test_an_unused_heads_weighed_spool_is_not_on_the_uncharged_grams_card(unused_head_weighed):
    """#231's record had 10 g left, so a card opens for its other 11.9 g: a second line held
    #300 for 0.00 g and warned of counting the print twice."""
    p = unused_head_weighed
    p.spool(231)["used_weight"] = 990.0
    _finish(p.tick("PRINTING", 0.10))
    assert p.rest["unresolved_usage"] == {"7": 11.9} and not p.said("#300")


def test_an_unused_heads_weighed_spool_never_hides_the_no_spool_card(unused_head_weighed):
    p = unused_head_weighed
    p.put(243, "CR-CT-2-R1")
    p.put(231, "CR-CT-2-R1")
    _finish(p.tick("PRINTING", 0.10))
    assert p.rest is None and p.ledger is None
    assert p.card["kind"] == "no_spool" and p.card["usage_map"] == {"6": 75.32, "7": 21.9}


def test_the_start_of_the_print_is_kept_for_the_change(p):
    p.at("13:00").tick("PRINTING", 0.10)
    began = p.now
    p.at("13:06").tick("ATTENTION", 0.42)
    p.swap(229)
    (ev,) = print_monitor._PRINT_TRACKER[INDX]["swap_log"]
    assert print_monitor._PRINT_TRACKER[INDX]["start_at"] == began == ev["print_at"]
    p.at("15:59").tick("PRINTING", 0.99)
    p.job = 1143
    p.at("16:00").tick("PRINTING", 0.01)
    assert print_monitor._PRINT_TRACKER[INDX]["start_at"] == p.now


def test_a_queued_print_says_its_old_spool_isnt_charged_yet(swapped):
    swapped.no_file = True
    p = _finish(swapped)
    assert p.card is None and p.ledger is None
    owed = print_deduct.uncharged_print_for(42)
    assert str(owed["job_id"]) == str(JOB), owed
    assert print_deduct.uncharged_print_for(300) is None
