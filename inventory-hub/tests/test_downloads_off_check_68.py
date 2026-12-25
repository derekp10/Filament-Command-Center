"""Group 68's check of its review fixes, H1 and H2: with print-file downloads off (dev's
FCC_PRINT_FILE_DOWNLOADS=off), no line before the 🔕 line promises a 🛑 card, and the 🔕 line
says where FCC found the end; at a restart, what FCC already holds for the print is said
instead of a 🔕 line that would deny it.

H1: a printer FCC lost sight of that comes back idle or ready wrote "📡 XL is back …: the print
FCC last saw at ~40% ended while FCC couldn't see it; 🛑 Review will ask about it.", and the 🔕
line right under it said no review was opened (a71a3371 gated every other such line, not this
one, which `_note_contact` writes before the edge).

H2: restart recovery with downloads off. A completion FCC had queued before the restart, at a
finished screen, and a cancel it had queued, at an idle screen, were said as ends FCC found at
the restart ("finished while FCC was restarting … nothing was charged"), the queued record not
named; at a stopped screen a ledger entry or a waiting review was said as "nothing was charged
and no review was opened here". And a printer silent since the restart whose end a live tick
found later was said as ending "while FCC was restarting", right after its "back" line said it
ended while FCC couldn't see it.

Driven through the real monitor tick and the real restart recovery, every store in tmp_path;
only the edges' own work is recorded where downloads are on (that half is unchanged, and pinned
here so it stays so). RED on d8f91436: every downloads-off case.
"""
from __future__ import annotations

import os
import sys
import time

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import cancel_fetch_store  # noqa: E402
import cancel_review_store  # noqa: E402
import print_deduct  # noqa: E402
import print_deduct_ledger  # noqa: E402
import print_monitor  # noqa: E402
import print_tracker_store  # noqa: E402
import prusalink_api  # noqa: E402
import state  # noqa: E402

PM = {"XL-1": {"printer_name": "XL", "position": 0}}
SWITCH = "FCC_PRINT_FILE_DOWNLOADS"
JOB = {"job_id": 7, "filename": "x.gcode", "progress": 0.4}
LATCH = {"state": "PRINTING", "job_id": 7, "filename": "x.gcode", "progress": 0.4}
WAITS = ("FCC had already queued it, and print-file downloads are off on this FCC, so it waits in "
         "the download queue until they are on again.")


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(cancel_review_store, "_STORE_PATH", str(tmp_path / "pending.json"))
    monkeypatch.setattr(cancel_fetch_store, "_STORE_PATH", str(tmp_path / "fetches.json"))
    monkeypatch.setattr(print_deduct_ledger, "_LEDGER_PATH", str(tmp_path / "ledger.json"))
    monkeypatch.setattr(print_tracker_store, "_STORE_PATH", str(tmp_path / "latch.json"))
    monkeypatch.setattr(print_monitor, "_CANCEL_DEDUCT_RUN_ASYNC", False)
    monkeypatch.setattr(print_monitor, "_FETCH_CLAIMS", set(), raising=False)
    monkeypatch.setattr(print_monitor, "_fcc_owns_completion_deduct", lambda: True)
    monkeypatch.setattr(print_deduct, "_snapshot_active_spools", lambda *a, **k: {})
    monkeypatch.setattr(print_monitor.locations_db, "get_active_printer_map", lambda: dict(PM))
    monkeypatch.setattr(print_monitor.config_loader, "get_api_urls", lambda: ("http://sm", "http://fb"))
    monkeypatch.delenv(SWITCH, raising=False)
    print_monitor._PRINT_TRACKER.clear()
    print_monitor._CONTACT.clear()
    prusalink_api._LAST_PROBE_FAILURE.clear()
    yield
    print_monitor._PRINT_TRACKER.clear()
    print_monitor._CONTACT.clear()
    prusalink_api._LAST_PROBE_FAILURE.clear()


@pytest.fixture
def logs(monkeypatch):
    calls = []
    monkeypatch.setattr(state, "add_log_entry", lambda msg, *a, **k: calls.append(str(msg)))
    return calls


@pytest.fixture
def clock(monkeypatch):
    now = {"t": 1_000_000.0}
    monkeypatch.setattr(print_monitor.time, "time", lambda: now["t"])
    return now


@pytest.fixture
def off(monkeypatch):
    monkeypatch.setenv(SWITCH, "off")


@pytest.fixture
def edges(monkeypatch):
    """The three edges' own work, recorded by name (with downloads on they run; off, none may)."""
    seen = []
    for name in ("_on_cancel_edge", "_on_completion_edge", "_on_ambiguous_edge"):
        monkeypatch.setattr(print_monitor, name, lambda *a, _n=name, **k: seen.append((_n, k)))
    # A park's heads read (downloads on) reads Spoolman: not this check's.
    monkeypatch.setattr(print_deduct, "_capture_print_heads", lambda *a, **k: None)
    return seen


def _tick(monkeypatch, ans, job=None):
    def probe(fb, name):
        prusalink_api._note_probe_failure(name, None if ans else "timeout")
        return ans
    monkeypatch.setattr(prusalink_api, "get_printer_state", probe)
    monkeypatch.setattr(prusalink_api, "get_printer_job", lambda fb, name: job)
    print_monitor._cancel_monitor_tick()


def _lost_then_back(monkeypatch, clock, back, park=False):
    _tick(monkeypatch, {"state": "PRINTING"}, JOB)
    if park:
        clock["t"] += 10
        _tick(monkeypatch, {"state": "ATTENTION"}, dict(JOB, progress=0.4))
    for _ in range(3):
        clock["t"] += 10
        _tick(monkeypatch, None)
    clock["t"] += 600
    _tick(monkeypatch, {"state": back}, None)


def _silent_restart_then_back(monkeypatch, clock, back):
    print_tracker_store.save({"XL": dict(LATCH, seen_at=clock["t"] - 100)})

    def silent(fb, name):
        prusalink_api._note_probe_failure(name, "timeout")
        return None
    monkeypatch.setattr(prusalink_api, "get_printer_state", silent)
    print_monitor._recover_print_tracker_on_start()
    clock["t"] += 600
    _tick(monkeypatch, {"state": back}, None)


def _before_the_quiet_line(logs):
    quiet = [i for i, m in enumerate(logs) if m.startswith("🔕")]
    assert len(quiet) == 1, logs
    return logs[:quiet[0]], logs[quiet[0]]


# --------------------------------------------------------------------------- #
# H1: the "back" line after lost contact                                       #
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("back", ["IDLE", "READY"])
@pytest.mark.parametrize("how", ["printing", "park", "silent restart"])
def test_a_printer_back_idle_with_downloads_off_promises_no_review(monkeypatch, logs, clock, off, back, how):
    if how == "silent restart":
        _silent_restart_then_back(monkeypatch, clock, back)
    else:
        _lost_then_back(monkeypatch, clock, back, park=(how == "park"))
    before, quiet = _before_the_quiet_line(logs)
    assert [m for m in before if "🛑" in m] == [], before
    said = [m for m in before if m.startswith("📡 XL is back after ")]
    assert len(said) == 1 and said[0].endswith(
        f" min ({back}): the print FCC last saw at ~40% ended while FCC couldn't see it."), before
    assert "no review was opened here" in quiet
    assert cancel_review_store.list_pending() == []


@pytest.mark.parametrize("back", ["IDLE", "READY"])
def test_a_printer_silent_since_the_restart_ended_while_fcc_couldnt_see_it(monkeypatch, logs, clock, off, back):
    """H2 (d): its "back" line and its 🔕 line say the same of where the end was."""
    _silent_restart_then_back(monkeypatch, clock, back)
    _before, quiet = _before_the_quiet_line(logs)
    assert quiet == ("🔕 XL: Job 7 ('x.gcode') ended while FCC couldn't see the printer, and FCC couldn't "
                     "tell whether it finished or was cancelled. Print-file downloads are off on this FCC, "
                     "so nothing was charged and no review was opened here.")


@pytest.mark.parametrize("back", ["IDLE", "READY"])
@pytest.mark.parametrize("how", ["printing", "park", "silent restart"])
def test_with_downloads_on_the_back_line_keeps_its_promise_and_the_review_opens(
        monkeypatch, logs, clock, edges, back, how):
    """The other half, unchanged: the ambiguous edge runs once, as the line promises."""
    if how == "silent restart":
        _silent_restart_then_back(monkeypatch, clock, back)
    else:
        _lost_then_back(monkeypatch, clock, back, park=(how == "park"))
    assert any(m.endswith("ended while FCC couldn't see it; 🛑 Review will ask about it.") for m in logs), logs
    assert not any(m.startswith("🔕") for m in logs)
    assert [n for n, _k in edges] == ["_on_ambiguous_edge"]
    assert edges[0][1].get("lost_contact"), edges


# --------------------------------------------------------------------------- #
# H2: restart recovery, with what FCC already holds                            #
# --------------------------------------------------------------------------- #

def _hold(kind):
    if kind in ("cancel", "complete"):
        cancel_fetch_store.add_pending({"printer_name": "XL", "job_id": "7", "filename": "x.gcode",
                                        "kind": kind, "progress": 0.4, "first_seen": time.time()})
    elif kind == "ledger":
        print_deduct_ledger.record_deduct("XL", 7, grams=50.0)
    elif kind == "review":
        cancel_review_store.add_pending({"printer_name": "XL", "job_id": "7", "filename": "x.gcode",
                                         "kind": "partial", "total_grams": 20.0})


def _restart(monkeypatch, now, job=None):
    print_tracker_store.save({"XL": dict(LATCH)})
    monkeypatch.setattr(prusalink_api, "get_printer_state", lambda fb, name: {"state": now})
    monkeypatch.setattr(prusalink_api, "get_printer_job", lambda fb, name: job)
    print_monitor._recover_print_tracker_on_start()


def _queued():
    return [r.get("kind") for r in cancel_fetch_store.list_pending()]


SCREEN = {"FINISHED": "on its finished screen", "IDLE": "idle", "READY": "ready",
          "STOPPED": "on its stopped screen", "ERROR": "showing an error"}


@pytest.mark.parametrize("now, kind, held_words", [
    ("FINISHED", "complete", WAITS),
    ("IDLE", "cancel", WAITS),
    ("READY", "cancel", WAITS),
    ("STOPPED", "cancel", WAITS),
    ("STOPPED", "complete", WAITS),
    ("ERROR", "cancel", WAITS),
    ("STOPPED", "ledger", "FCC had already recorded its deduct."),
    ("ERROR", "ledger", "FCC had already recorded its deduct."),
    ("STOPPED", "review", "Its review is waiting in 🛑 Review."),
])
def test_what_fcc_holds_at_a_restart_is_said_with_downloads_off(monkeypatch, logs, off, edges, now, kind, held_words):
    _hold(kind)
    job = dict(JOB, progress=1.0) if now == "FINISHED" else None
    _restart(monkeypatch, now, job)
    finished = "on its finished screen." if now == "FINISHED" else f"{SCREEN[now]} now."
    assert logs == [f"⚠️ XL: a print ('x.gcode', ~40%) was in progress when FCC restarted, and the printer "
                    f"is {finished} {held_words}"]
    assert edges == []
    assert _queued() == ([kind] if kind in ("cancel", "complete") else [])


@pytest.mark.parametrize("now, words", [
    ("STOPPED", "was cancelled while FCC was restarting"),
    ("ERROR", "was cancelled while FCC was restarting"),
])
def test_a_stopped_print_fcc_holds_nothing_for_is_said_as_found_at_the_restart(monkeypatch, logs, off, edges, now, words):
    _restart(monkeypatch, now)
    assert logs == [f"🔕 XL: Job 7 ('x.gcode') {words}. Print-file downloads are off on this FCC, so "
                    f"nothing was charged and no review was opened here."]
    assert edges == []


# --------------------------------------------------------------------------- #
# The end check of Group 68 (B1, B2): the end a live tick finds after a restart #
# --------------------------------------------------------------------------- #

def _silent_at_the_restart(monkeypatch, clock):
    print_tracker_store.save({"XL": dict(LATCH, seen_at=clock["t"] - 100)})

    def silent(fb, name):
        prusalink_api._note_probe_failure(name, "timeout")
        return None
    monkeypatch.setattr(prusalink_api, "get_printer_state", silent)
    print_monitor._recover_print_tracker_on_start()


@pytest.mark.parametrize("back", ["STOPPED", "IDLE", "FINISHED"])
@pytest.mark.parametrize("kind, held_words", [
    ("ledger", "FCC had already recorded its deduct."),
    ("review", "Its review is waiting in 🛑 Review."),
    ("cancel", WAITS),
    ("complete", WAITS),
])
def test_what_fcc_holds_is_said_when_a_printer_silent_at_the_restart_answers(
        monkeypatch, logs, clock, off, back, kind, held_words):
    """B1: the printer didn't answer at the restart, so recovery restored the latch and
    asked nothing, and the live tick that found the end wrote the 🔕 line ("nothing was
    charged and no review was opened here") over a ledger entry or a waiting review, and
    left a queued record unnamed. What FCC holds is said, as at the restart's own doors."""
    _hold(kind)
    _silent_at_the_restart(monkeypatch, clock)
    clock["t"] += 600
    _tick(monkeypatch, {"state": back}, dict(JOB, progress=1.0) if back == "FINISHED" else None)
    assert not any(m.startswith("🔕") for m in logs), logs
    assert logs[-1] == (f"⚠️ XL: a print ('x.gcode', ~40%) was in progress when FCC restarted, and the printer "
                        f"is {SCREEN[back]} now. {held_words}"), logs
    assert _queued() == ([kind] if kind in ("cancel", "complete") else [])
    assert len(cancel_review_store.list_pending()) == (1 if kind == "review" else 0)


@pytest.mark.parametrize("at_restart, then, words", [
    ("ATTENTION", "IDLE", "ended after FCC restarted, and FCC couldn't tell whether it finished or was cancelled"),
    ("ATTENTION", "STOPPED", "was cancelled after FCC restarted"),
    ("BUSY", "IDLE", "ended after FCC restarted, and FCC couldn't tell whether it finished or was cancelled"),
])
def test_a_printer_that_answered_at_the_restart_ended_after_it_never_while_fcc_couldnt_see_it(
        monkeypatch, logs, clock, off, at_restart, then, words):
    """B2: at the restart the printer answered (at a prompt, or busy) with no job FCC could
    read, so recovery kept the latch, stamped as found across the restart. FCC saw the
    printer at every tick after and wrote no lost-contact line, yet the 🔕 line said the
    print ended "while FCC couldn't see the printer"."""
    print_tracker_store.save({"XL": dict(LATCH, seen_at=clock["t"] - 100)})
    monkeypatch.setattr(prusalink_api, "get_printer_state", lambda fb, name: {"state": at_restart})
    monkeypatch.setattr(prusalink_api, "get_printer_job", lambda fb, name: None)
    print_monitor._recover_print_tracker_on_start()
    clock["t"] += 10
    _tick(monkeypatch, {"state": at_restart}, None)
    clock["t"] += 10
    _tick(monkeypatch, {"state": then}, None)
    assert not any("📡" in m for m in logs), logs
    _before, quiet = _before_the_quiet_line(logs)
    assert quiet == (f"🔕 XL: Job 7 ('x.gcode') {words}. Print-file downloads are off on this FCC, so "
                     f"nothing was charged and no review was opened here.")


# --------------------------------------------------------------------------- #
# The check of the end check's fixes (N1, N2, N4)                              #
# --------------------------------------------------------------------------- #

def _answered_at_a_prompt(monkeypatch):
    monkeypatch.setattr(prusalink_api, "get_printer_state", lambda fb, name: {"state": "ATTENTION"})
    monkeypatch.setattr(prusalink_api, "get_printer_job", lambda fb, name: None)
    print_monitor._recover_print_tracker_on_start()


def _new_process():
    print_monitor._PRINT_TRACKER.clear()
    print_monitor._CONTACT.clear()
    prusalink_api._LAST_PROBE_FAILURE.clear()


@pytest.mark.parametrize("then, words", [
    ("IDLE", "ended while FCC couldn't see the printer, and FCC couldn't tell whether it finished or was "
             "cancelled"),
    ("STOPPED", "was cancelled while FCC couldn't see the printer"),
])
def test_a_printer_that_answered_at_the_restart_then_went_silent_ended_while_fcc_couldnt_see_it(
        monkeypatch, logs, clock, off, edges, then, words):
    """N1: B2's printer answered at the restart (at a prompt, with no job FCC could read), so
    its latch wasn't marked silent; FCC then lost sight of it, said in its 📡 "Lost contact"
    line, and the end it found after read "after FCC restarted" right under the 📡 back line's
    "ended while FCC couldn't see it". Such a latch, once FCC has said it lost sight of the
    printer, reads as one FCC couldn't see."""
    print_tracker_store.save({"XL": dict(LATCH, seen_at=clock["t"] - 100)})
    _answered_at_a_prompt(monkeypatch)
    clock["t"] += 10
    _tick(monkeypatch, {"state": "ATTENTION"}, None)
    for _ in range(4):
        clock["t"] += 10
        _tick(monkeypatch, None)
    clock["t"] += 600
    _tick(monkeypatch, {"state": then}, None)
    before, quiet = _before_the_quiet_line(logs)
    assert any(m.startswith("📡 Lost contact with XL") for m in before), logs
    assert quiet == (f"🔕 XL: Job 7 ('x.gcode') {words}. Print-file downloads are off on this FCC, so "
                     f"nothing was charged and no review was opened here.")


def test_a_blip_after_a_restart_the_printer_answered_at_is_no_lost_sight(monkeypatch, logs, clock, off, edges):
    """N1's guard: one failed probe is no lost stretch (no 📡 line), so the end still reads
    as found after FCC restarted."""
    print_tracker_store.save({"XL": dict(LATCH, seen_at=clock["t"] - 100)})
    _answered_at_a_prompt(monkeypatch)
    clock["t"] += 10
    _tick(monkeypatch, {"state": "ATTENTION"}, None)
    clock["t"] += 10
    _tick(monkeypatch, None)
    clock["t"] += 10
    _tick(monkeypatch, {"state": "STOPPED"}, None)
    assert not any("📡" in m for m in logs), logs
    _before, quiet = _before_the_quiet_line(logs)
    assert quiet.startswith("🔕 XL: Job 7 ('x.gcode') was cancelled after FCC restarted."), quiet


@pytest.mark.parametrize("then, words", [
    ("IDLE", "ended after FCC restarted, and FCC couldn't tell whether it finished or was cancelled"),
    ("STOPPED", "was cancelled after FCC restarted"),
])
def test_a_second_restart_the_printer_answered_at_ends_what_the_first_one_marked(
        monkeypatch, logs, clock, off, edges, then, words):
    """N2: silent at a first restart (its latch marked so, and saved), the printer answered
    at a second restart (at a prompt, with no job FCC could read) and FCC saw it at every tick
    after, yet its end read "while FCC couldn't see the printer": the second restore kept the
    first one's mark."""
    print_tracker_store.save({"XL": dict(LATCH, seen_at=clock["t"] - 100)})

    def silent(fb, name):
        prusalink_api._note_probe_failure(name, "timeout")
        return None
    monkeypatch.setattr(prusalink_api, "get_printer_state", silent)
    print_monitor._recover_print_tracker_on_start()
    clock["t"] += 10
    _tick(monkeypatch, None)
    assert print_tracker_store.load()["XL"].get("lost_silent") is True
    _new_process()
    clock["t"] += 600
    _answered_at_a_prompt(monkeypatch)
    clock["t"] += 10
    _tick(monkeypatch, {"state": "ATTENTION"}, None)
    clock["t"] += 10
    _tick(monkeypatch, {"state": then}, None)
    _before, quiet = _before_the_quiet_line(logs)
    assert quiet == (f"🔕 XL: Job 7 ('x.gcode') {words}. Print-file downloads are off on this FCC, so "
                     f"nothing was charged and no review was opened here.")


@pytest.mark.parametrize("back, now_words", [
    ("PRINTING", " and a different job is printing now"),
    ("ATTENTION", ", and the printer is at ATTENTION with another print now"),
])
@pytest.mark.parametrize("kind, held_words", [
    ("ledger", "FCC had already recorded its deduct."),
    ("review", "Its review is waiting in 🛑 Review."),
    ("cancel", WAITS),
])
def test_a_job_change_after_a_silent_restart_says_another_print_replaced_the_held_one(
        monkeypatch, logs, clock, off, edges, back, now_words, kind, held_words):
    """N4: silent at the restart over a print FCC holds, the printer answered later on another
    job, and B1's line said the held print "was in progress when FCC restarted, and the
    printer is printing now", as if that print were printing again, with its deduct already
    recorded. A job change is said as restart recovery's own doors say it."""
    _hold(kind)
    _silent_at_the_restart(monkeypatch, clock)
    clock["t"] += 600
    _tick(monkeypatch, {"state": back}, {"job_id": 8, "filename": "y.gcode", "progress": 0.1})
    assert [m for m in logs if m.startswith("⚠️")] == [
        f"⚠️ XL: a print ('x.gcode', ~40%) was in progress when FCC restarted{now_words}. {held_words}"], logs
    assert not any(m.startswith("🔕") for m in logs), logs
    assert edges == []


@pytest.mark.parametrize("now, kind, first, edge", [
    ("FINISHED", "complete", "✅ XL: FCC saw 'x.gcode' finish before it restarted and had queued its deduct",
     "_on_completion_edge"),
    ("IDLE", "cancel", "❓ A print ('x.gcode', ~40%) was in progress on XL when FCC restarted",
     "_on_ambiguous_edge"),
    ("STOPPED", "ledger", "🛑 Recovering a cancel missed during an FCC restart on XL", "_on_cancel_edge"),
    ("STOPPED", "review", "🛑 Recovering a cancel missed during an FCC restart on XL", "_on_cancel_edge"),
])
def test_with_downloads_on_a_restart_dispatches_as_before(monkeypatch, logs, edges, now, kind, first, edge):
    """The downloads-on half, unchanged by the fix: prod's own paths."""
    _hold(kind)
    job = dict(JOB, progress=1.0) if now == "FINISHED" else None
    _restart(monkeypatch, now, job)
    assert logs and logs[0].startswith(first), logs
    assert [n for n, _k in edges] == [edge]
