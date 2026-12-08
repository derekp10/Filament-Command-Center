"""Group 68's review, C6: with print-file downloads off (dev's FCC_PRINT_FILE_DOWNLOADS=off), the
print watch's lines about a resume or a park promised what an FCC that downloads no print file
never does: "FCC splits its grams at the change", "weigh it to true it up", "its 🛑 card names the
new spool … pick the spool that printed it", and the 🔕 line at the print's end then said nothing
was charged and no review was opened. The swap is still recorded on the latch (dev's FCC watches
the printers as prod's does, so a bug there still shows); only the promise goes.

Offline, over the fetch-off-watcher rig (the real edges; only the download is stubbed). Each case
is red on ecfdb201 (the promise was written).
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

import print_deduct
import print_monitor
from test_fetch_off_watcher_hotfix import _isolated, logs, Rig, _tick, _job, XL  # noqa: F401
from test_print_watch_65_fr4 import _rigged

SWITCH = "FCC_PRINT_FILE_DOWNLOADS"
PROMISES = ("splits its grams", "true it up", "🛑 card", "🛑 Review", "pick the spool")


@pytest.fixture(autouse=True)
def _off(monkeypatch):
    monkeypatch.setenv(SWITCH, "off")


def _no_promise(logs):
    bad = [m for m in logs if any(p in m for p in PROMISES)]
    assert bad == [], bad


def _flaky(rig):
    reads = {"n": 0}

    def _read(*a, **k):
        reads["n"] += 1
        return None if reads["n"] == 1 else rig._capture(*a, **k)
    return _read


def test_a_resume_with_a_spool_changed_says_fcc_records_it_and_charges_nothing(logs):
    rig = Rig()
    snap, dl = _rigged(rig)
    with rig, snap, dl:
        _tick(XL, "IDLE", None)
        for _ in range(3):
            print_monitor._track_print_edge(XL, None, "http://fb")      # FCC loses sight of the idle XL
        _tick(XL, "ATTENTION", _job(0.20, job_id=8, filename="y.gcode"))
        rig.on["XL-1"] = 200
        _tick(XL, "PRINTING", _job(0.21, job_id=8, filename="y.gcode"))
        e = dict(print_monitor._PRINT_TRACKER[XL])
        _tick(XL, "STOPPED", None)
    assert [(ev["from_sid"], ev["to_sid"]) for ev in e.get("swap_log") or []] == [(100, 200)], e
    said = [m for m in logs if m.startswith("🔁 XL: resumed job 8")]
    assert len(said) == 1 and said[0].endswith(
        "with a spool changed (T0: #100 → #200). FCC records the change; print-file downloads are off "
        "on this FCC, so it charges nothing for this print."), logs
    _no_promise(logs)
    assert len([m for m in logs if m.startswith("🔕 XL: Job 8")]) == 1, logs


def test_a_print_met_at_its_park_resuming_with_no_read_gives_no_charging_advice(logs):
    rig = Rig()
    snap, dl = _rigged(rig)
    with rig, snap, dl, patch.object(print_deduct, "_capture_print_heads", return_value=None):
        _tick(XL, "IDLE", None)
        for _ in range(8):
            _tick(XL, "ATTENTION", _job(0.20, job_id=8, filename="y.gcode"))
        rig.on["XL-1"] = 200
        _tick(XL, "PRINTING", _job(0.21, job_id=8, filename="y.gcode"))
    said = [m for m in logs if "couldn't read which spools were on the heads while job 8 was parked" in m]
    assert len(said) == 1 and said[0].endswith("so it takes the spools on them now (T0 #200) as the print's start."), logs
    _no_promise(logs)


def test_a_park_read_landing_only_on_a_retry_gives_no_charging_advice_at_the_resume(logs):
    rig = Rig()
    snap, dl = _rigged(rig)
    with rig, snap, dl, patch.object(print_deduct, "_capture_print_heads", side_effect=_flaky(rig)):
        _tick(XL, "IDLE", None)
        _tick(XL, "ATTENTION", _job(0.20, job_id=8, filename="y.gcode"))    # the read hits a blip
        rig.on["XL-1"] = 200                                              # a Quick-Swap at the prompt
        _tick(XL, "ATTENTION", _job(0.20, job_id=8, filename="y.gcode"))    # the retry reads #200
        _tick(XL, "PRINTING", _job(0.21, job_id=8, filename="y.gcode"))
    said = [m for m in logs if "after it first saw the print parked" in m]
    assert len(said) == 1 and "T0 #200" in said[0], logs
    assert said[0].endswith("so a spool changed at that prompt before then wasn't seen."), said
    _no_promise(logs)


@pytest.mark.parametrize("end", ["STOPPED", "IDLE"])
def test_an_end_at_a_park_whose_read_came_late_promises_no_card(logs, end):
    rig = Rig()
    snap, dl = _rigged(rig)
    with rig, snap, dl, patch.object(print_deduct, "_capture_print_heads", side_effect=_flaky(rig)):
        _tick(XL, "IDLE", None)
        _tick(XL, "ATTENTION", _job(0.45, job_id=8, filename="y.gcode"))
        rig.on["XL-1"] = 200
        _tick(XL, "ATTENTION", _job(0.45, job_id=8, filename="y.gcode"))
        _tick(XL, end, None)
    _no_promise(logs)
    assert len([m for m in logs if m.startswith("🔕 XL: Job 8")]) == 1, logs
