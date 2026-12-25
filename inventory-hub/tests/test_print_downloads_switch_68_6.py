"""Group 68.6: dev's FCC downloads no print file, and says so at every print end.

Dev's FCC watches the same printers as prod's, and it downloaded every print file
too: two downloads of one INDX file at once slowed prod's (job 1142, 2026-11-13).
Derek's Call 2, (a) (2026-12-08): a dev-only switch that stops the downloads,
"but not if it hampers us from catching or fixing bugs", and never silently.

The switch is FCC_PRINT_FILE_DOWNLOADS, set to off only in dev's docker-compose.yml
(prod never reads that file; unset means on). While it is off:
  - the three end dispatchers (cancel, completion, ambiguous) run no edge, so
    nothing is recorded: no download, no heads read, no fetch record, no review
    card, no ledger entry; each end says so in one escaped Activity Log line, live,
    at a job change and at a restart;
  - the download queue downloads nothing, and a record already queued stays
    queued with its 72-hour window (given up only once downloads are on again);
  - "↻ Try again now" says it can't, and leaves the record as it is;
  - `prusalink_api._download_file_bytes` sends no request (the backstop);
  - FCC's start says it in one hub.log WARNING, with how many prints wait.
The print latch moves on as before. With the switch unset, every print-end suite
passes unchanged (they set nothing).

RED on 540f1c7b (the branch's base): the reader, the backstop, the gates, the
start line and the compose setting don't exist there, so every case here fails
but the "downloads on" halves, which pass there by design.
"""
from __future__ import annotations

import ast
import os
import pathlib
import sys
import time
from unittest.mock import patch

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

HUB = pathlib.Path(__file__).resolve().parent.parent
INDX = "🦝 Core One INDX"
FILE = "/usb/<b>cube</b>.bgcode"            # escaped in every line that names it
JOB = 1142
SWITCH = "FCC_PRINT_FILE_DOWNLOADS"


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(cancel_review_store, "_STORE_PATH", str(tmp_path / "pending.json"))
    monkeypatch.setattr(cancel_fetch_store, "_STORE_PATH", str(tmp_path / "fetches.json"))
    monkeypatch.setattr(print_deduct_ledger, "_LEDGER_PATH", str(tmp_path / "ledger.json"))
    monkeypatch.setattr(print_tracker_store, "_STORE_PATH", str(tmp_path / "latch.json"))
    monkeypatch.setattr(print_monitor, "_CANCEL_DEDUCT_RUN_ASYNC", False)
    monkeypatch.setattr(print_monitor, "_FETCH_CLAIMS", set(), raising=False)
    monkeypatch.setattr(print_monitor, "_fcc_owns_completion_deduct", lambda: True)
    # The print-start snapshot reads Spoolman on a PRINTING tick; not this group's.
    monkeypatch.setattr(print_deduct, "_snapshot_active_spools", lambda *a, **k: {})
    monkeypatch.setattr(print_deduct.stock_report, "check_after_deduct", lambda *a, **k: None)
    monkeypatch.setattr(print_monitor.config_loader, "get_api_urls", lambda: ("http://sm", "http://fb"))
    monkeypatch.delenv(SWITCH, raising=False)
    with print_monitor._PRINT_TRACKER_LOCK:
        print_monitor._PRINT_TRACKER.clear()
    yield
    with print_monitor._PRINT_TRACKER_LOCK:
        print_monitor._PRINT_TRACKER.clear()


@pytest.fixture
def logs(monkeypatch):
    calls = []
    monkeypatch.setattr(state, "add_log_entry", lambda msg, *a, **k: calls.append(str(msg)))
    return calls


@pytest.fixture
def off(monkeypatch):
    monkeypatch.setenv(SWITCH, "off")


@pytest.fixture
def touched(monkeypatch):
    """Every way a print end reaches the printer or the records: each call is noted,
    and none may happen while the switch is off."""
    seen = []

    def _note(what):
        def _call(*a, **k):
            seen.append(what)
            raise AssertionError(f"{what} ran while print-file downloads are off")
        return _call

    monkeypatch.setattr(prusalink_api, "_download_file_bytes", _note("download"))
    monkeypatch.setattr(prusalink_api, "fetch_cancel_gcode", _note("fetch_cancel_gcode"))
    monkeypatch.setattr(print_deduct, "_capture_print_heads", _note("heads read"))
    monkeypatch.setattr(print_deduct, "_create_pending_cancel_review", _note("review"))
    monkeypatch.setattr(print_deduct, "deduct_completed_print", _note("completion deduct"))
    monkeypatch.setattr(print_deduct, "_compute_cancel_usage", _note("compute"))
    return seen


def _job(job_id=JOB, filename=FILE, progress=0.42):
    return {"filename": filename, "job_id": job_id, "progress": progress}


def _tick(st, job=None):
    with patch.object(print_monitor.prusalink_api, "get_printer_job", return_value=job):
        print_monitor._track_print_edge(INDX, {"state": st}, "http://fb")


def _quiet_lines(logs):
    return [m for m in logs if m.startswith("🔕")]


def _quiet(words, job=JOB):
    """The 🔕 line of job `job` ('/usb/<b>cube</b>.bgcode', escaped), `words` saying how it ended."""
    return (f"🔕 {INDX}: Job {job} ('/usb/&lt;b&gt;cube&lt;/b&gt;.bgcode') {words}. Print-file "
            f"downloads are off on this FCC, so nothing was charged and no review was opened here.")


def _nothing_recorded():
    assert cancel_review_store.list_pending() == []
    assert cancel_fetch_store.list_pending() == []
    assert print_deduct_ledger.was_deducted(INDX, JOB) is False
    assert not os.path.exists(print_deduct_ledger._LEDGER_PATH)


# --------------------------------------------------------------------------- #
# The reader                                                                   #
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("value", ["off", "OFF", " Off ", "0", "false", "False", "no", "NO\n"])
def test_each_spelling_of_off_turns_downloads_off(monkeypatch, value):
    monkeypatch.setenv(SWITCH, value)
    assert prusalink_api.print_file_downloads_on() is False


@pytest.mark.parametrize("value", ['"off"', "'OFF'", '" no "', "'0'"])
def test_a_quoted_off_turns_downloads_off(monkeypatch, value):
    """Group 68's review, C5: Compose's list form keeps quotes as part of the value
    (`- FCC_PRINT_FILE_DOWNLOADS="off"` sets the six characters "off" with its quotes), so a
    quoted edit of dev's line read as on and dev downloaded again, silently. One pair of matching
    quotes around the word is dropped. RED on ecfdb201."""
    monkeypatch.setenv(SWITCH, value)
    assert prusalink_api.print_file_downloads_on() is False


@pytest.mark.parametrize("value", [None, "", "on", "1", "true", "yes", "of", "nope", "disabled",
                                   '"off', "\"off'"])
def test_anything_else_unset_included_leaves_them_on(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(SWITCH, raising=False)
    else:
        monkeypatch.setenv(SWITCH, value)
    assert prusalink_api.print_file_downloads_on() is True


# --------------------------------------------------------------------------- #
# The backstop                                                                 #
# --------------------------------------------------------------------------- #

class _Answer:
    ok = True
    status_code = 200
    content = b"G1 X1 E1\n"


def test_the_backstop_sends_no_request_while_off(monkeypatch, off, capsys):
    asked = []
    monkeypatch.setattr(prusalink_api.requests, "get",
                        lambda *a, **k: asked.append(a) or (_ for _ in ()).throw(AssertionError("sent")))
    assert prusalink_api._download_file_bytes("192.0.2.7", "k", "/usb/x.bgcode") is None
    assert prusalink_api.fetch_cancel_gcode("192.0.2.7", "k", "/usb/x.bgcode", 0.5) is None
    assert asked == []
    out = capsys.readouterr().out
    assert out.count("print-file downloads are off on this FCC") == 2


def test_the_backstop_is_the_switchs_doing_with_it_on_the_file_downloads(monkeypatch):
    asked = []
    monkeypatch.setattr(prusalink_api.requests, "get", lambda url, **k: asked.append(url) or _Answer())
    assert prusalink_api._download_file_bytes("192.0.2.7", "k", "/usb/x.bgcode") == b"G1 X1 E1\n"
    assert asked == ["http://192.0.2.7/usb/x.bgcode"]


# --------------------------------------------------------------------------- #
# A print end, live                                                            #
# --------------------------------------------------------------------------- #

ENDS = [
    ("STOPPED", "was cancelled"),
    ("ERROR", "was cancelled"),
    ("FINISHED", "finished"),
    ("IDLE", "ended, and FCC couldn't tell whether it finished or was cancelled"),
]


@pytest.mark.parametrize("end, words", ENDS)
def test_a_print_end_with_downloads_off_records_nothing_and_says_so(logs, off, touched, end, words):
    _tick("PRINTING", _job())
    _tick(end)
    assert touched == []
    _nothing_recorded()
    said = _quiet_lines(logs)
    assert said == [
        f"🔕 {INDX}: Job {JOB} ('/usb/&lt;b&gt;cube&lt;/b&gt;.bgcode') {words}. Print-file downloads "
        f"are off on this FCC, so nothing was charged and no review was opened here."]
    assert not any("<b>" in m for m in logs)
    # The latch moves on as it always has: the end was seen.
    with print_monitor._PRINT_TRACKER_LOCK:
        assert print_monitor._PRINT_TRACKER[INDX]["state"] == end


def test_a_print_with_no_job_id_is_said_as_a_print(logs, off, touched):
    _tick("PRINTING", _job(job_id=None, filename="/usb/plain.gcode"))
    _tick("STOPPED")
    assert touched == []
    said = _quiet_lines(logs)
    assert len(said) == 1 and said[0].startswith(f"🔕 {INDX}: A print ('/usb/plain.gcode') was cancelled.")


def test_a_job_change_with_downloads_off_records_nothing_and_says_so(logs, off, touched):
    _tick("PRINTING", _job(progress=0.42))
    _tick("PRINTING", _job(job_id=1143, filename="/usb/next.bgcode", progress=0.01))
    assert touched == []
    _nothing_recorded()
    # Group 68's review, X1: the end's only line, saying FCC found it at a job change.
    assert logs == [_quiet("ended (FCC saw the printer's job change), and FCC couldn't tell whether "
                           "it finished or was cancelled")]


def test_a_park_job_change_says_its_end_once_with_downloads_off(logs, off, monkeypatch):
    """Group 68's review, X1: a job change found at a park wrote "❓ … reviewing the previous job"
    before the 🔕 line said no review was opened. (The new print's park read runs, as the latch
    always does: here it reads nothing.) RED on ecfdb201."""
    monkeypatch.setattr(print_deduct, "_capture_print_heads", lambda *a, **k: None)
    _tick("PRINTING", _job(progress=0.42))
    _tick("ATTENTION", _job(job_id=1143, filename="/usb/next.bgcode", progress=0.2))
    _nothing_recorded()
    # The new print's own park line ("⏸️ … will check for a spool swap on resume") stays: it does.
    assert [m for m in logs if not m.startswith("⏸️")] == [
        _quiet("ended (FCC saw the printer's job change), and FCC couldn't tell whether it finished "
               "or was cancelled")]


@pytest.mark.parametrize("end", ["STOPPED", "FINISHED", "IDLE"])
def test_downloads_on_the_end_runs_as_before(logs, monkeypatch, end):
    """The other half: unset, each end reaches its edge (here stand-ins that only note
    it), and no 🔕 line is written."""
    ran = []
    for name in ("_on_cancel_edge", "_on_completion_edge", "_on_ambiguous_edge"):
        monkeypatch.setattr(print_monitor, name, lambda *a, _n=name, **k: ran.append(_n))
    _tick("PRINTING", _job())
    _tick(end)
    assert ran == [{"STOPPED": "_on_cancel_edge", "FINISHED": "_on_completion_edge",
                    "IDLE": "_on_ambiguous_edge"}[end]]
    assert _quiet_lines(logs) == []


# --------------------------------------------------------------------------- #
# A restart                                                                    #
# --------------------------------------------------------------------------- #

def _latched():
    return {"state": "PRINTING", "job_id": JOB, "filename": FILE, "progress": 0.42,
            "progress_sampled": True}


UNSURE = ", and FCC couldn't tell whether it finished or was cancelled"


@pytest.mark.parametrize("now, job, words", [
    ("STOPPED", _job(), "was cancelled while FCC was restarting"),
    ("FINISHED", _job(), "finished while FCC was restarting"),
    ("IDLE", _job(), "ended while FCC was restarting" + UNSURE),
    ("PRINTING", _job(job_id=1150, filename="/usb/next.bgcode"), "ended while FCC was restarting" + UNSURE),
    ("FINISHED", {}, "ended while FCC was restarting" + UNSURE),
])
def test_a_print_end_found_at_a_restart_with_downloads_off_records_nothing(logs, off, touched, now, job, words):
    """Group 68's review, X1: restart recovery wrote its own line first ("🛑 Recovering a cancel
    missed…", "✅ Recovering a completion missed…", "❓ … surfacing a review", "📡 … goes to 🛑
    Review instead of being charged"), each promising a charge or a card, and the 🔕 line under it
    then said none was made. The 🔕 line is now the end's only line, and says FCC found it across
    a restart. RED on ecfdb201."""
    with patch.object(print_tracker_store, "load", return_value={INDX: _latched()}), \
            patch.object(print_monitor.prusalink_api, "get_printer_state", return_value={"state": now}), \
            patch.object(print_monitor.prusalink_api, "get_printer_job", return_value=job):
        print_monitor._recover_print_tracker_on_start()
    assert touched == []
    _nothing_recorded()
    assert logs == [_quiet(words)]


def test_another_prints_finish_found_at_a_restart_is_said_with_no_promise(logs, off, touched):
    with patch.object(print_tracker_store, "load", return_value={INDX: _latched()}), \
            patch.object(print_monitor.prusalink_api, "get_printer_state", return_value={"state": "FINISHED"}), \
            patch.object(print_monitor.prusalink_api, "get_printer_job",
                         return_value=_job(job_id=1150, filename="/usb/next.bgcode", progress=1.0)):
        print_monitor._recover_print_tracker_on_start()
    assert touched == []
    assert logs == [
        f"📡 {INDX}: the print that finished while FCC was restarting is job 1150 ('/usb/next.bgcode'), "
        f"not '/usb/&lt;b&gt;cube&lt;/b&gt;.bgcode' (job {JOB}), the one FCC last saw.",
        _quiet("ended while FCC was restarting" + UNSURE)]


def test_an_end_fcc_couldnt_see_is_said_with_no_promise(logs, off):
    """`_say_other_end`, whose words with downloads on promise a 🛑 Review and advise weighing."""
    print_monitor._say_other_end(INDX, {"filename": FILE, "job_id": JOB},
                                 {"job_id": 1150, "filename": "/usb/next.bgcode"}, "FINISHED")
    print_monitor._say_other_end(INDX, {"filename": FILE, "job_id": JOB}, {}, "FINISHED",
                                 restart=True, held=True)
    print_monitor._say_other_end(INDX, {"filename": FILE, "job_id": JOB}, {}, "STOPPED")
    assert logs == [
        f"📡 {INDX}: the print that finished while FCC couldn't see the printer is job 1150 "
        f"('/usb/next.bgcode'), not '/usb/&lt;b&gt;cube&lt;/b&gt;.bgcode' (job {JOB}), the one FCC last saw.",
        f"📡 {INDX}: another print finished while FCC was restarting, and FCC couldn't read which."]


WAITS = ("FCC had already queued it, and print-file downloads are off on this FCC, so it waits in "
         "the download queue until they are on again.")


@pytest.mark.parametrize("kind, charging, words", [
    ("cancel", False, WAITS),
    ("complete", False, WAITS),
    ("complete", True, "A deduct of it had begun charging its spools before the restart; print-file "
                       "downloads are off on this FCC, so FCC says what became of it once they are on again."),
])
def test_what_a_restart_finds_queued_waits_for_downloads_with_them_off(off, kind, charging, words):
    """Group 68's review, X1: "… so it opens its review once the printer is idle" (or "records its
    deduct"), while the queue downloads nothing until downloads are on again. RED on ecfdb201."""
    rec = {"printer_name": INDX, "job_id": str(JOB), "filename": FILE, "progress": 0.4,
           "kind": kind, "first_seen": time.time()}
    if charging:
        rec["charging_since"] = time.time()
    cancel_fetch_store.add_pending(rec)
    assert print_monitor._held_for_restart(INDX, JOB) == words


# --------------------------------------------------------------------------- #
# The download queue, and Try again now                                       #
# --------------------------------------------------------------------------- #

def _queue(first_seen):
    cancel_fetch_store.add_pending({
        "printer_name": INDX, "job_id": str(JOB), "filename": FILE, "progress": 0.42,
        "kind": "cancel", "first_seen": first_seen})
    return cancel_fetch_store.list_pending()


@pytest.mark.parametrize("hours", [1, 80])
def test_the_queue_downloads_nothing_while_off_and_keeps_its_records(logs, off, touched, monkeypatch, hours):
    gave_up = []
    monkeypatch.setattr(print_monitor, "_give_up_fetch", lambda rec: gave_up.append(rec))
    before = _queue(time.time() - hours * 3600)
    print_monitor._process_pending_cancel_fetches({INDX: {"state": "IDLE"}}, "http://fb")
    assert touched == [] and gave_up == []
    assert cancel_fetch_store.list_pending() == before
    assert logs == []


def test_a_record_past_its_window_is_given_up_once_downloads_are_on_again(logs, monkeypatch):
    """It kept its window: queued 80 hours ago, the first pass with downloads on gives
    it up (its 'weigh the spool' warning), as it would have been without the switch."""
    gave_up = []
    monkeypatch.setattr(print_monitor, "_give_up_fetch", lambda rec: gave_up.append(rec["job_id"]))
    _queue(time.time() - 80 * 3600)
    print_monitor._process_pending_cancel_fetches({INDX: {"state": "IDLE"}}, "http://fb")
    assert gave_up == [str(JOB)]


def test_try_again_now_says_it_cant_while_off_and_leaves_the_record(logs, off):
    before = _queue(time.time() - 3600)
    ok, msg = print_deduct.retry_fetch_now(INDX, JOB)
    assert ok is False
    assert msg == (f"Print-file downloads are off on this FCC (its FCC_PRINT_FILE_DOWNLOADS "
                   f"setting), so job {JOB} on {INDX} can't be tried again here.")
    assert cancel_fetch_store.list_pending() == before
    assert logs == []


def test_try_again_now_works_as_before_with_downloads_on(logs):
    _queue(time.time() - 3600)
    ok, _msg = print_deduct.retry_fetch_now(INDX, JOB)
    assert ok is True


# --------------------------------------------------------------------------- #
# FCC's start, and dev's compose file                                         #
# --------------------------------------------------------------------------- #

@pytest.fixture
def hub_warnings(monkeypatch):
    lines = []
    monkeypatch.setattr(state.logger, "warning", lambda msg, *a, **k: lines.append(str(msg)))
    return lines


def test_the_start_says_downloads_are_off_in_hub_log(off, hub_warnings, logs):
    print_monitor._note_print_file_downloads_off()
    assert hub_warnings == [
        "Print-file downloads are off (FCC_PRINT_FILE_DOWNLOADS): this FCC charges no print."]
    assert logs == []


@pytest.mark.parametrize("count, tail", [
    (1, " 1 print waits in its download queue until they are on again."),
    (2, " 2 prints wait in its download queue until they are on again."),
])
def test_the_start_counts_the_prints_waiting_in_the_queue(off, hub_warnings, count, tail):
    for n in range(count):
        cancel_fetch_store.add_pending({"printer_name": INDX, "job_id": str(JOB + n), "filename": FILE,
                                        "progress": 0.4, "kind": "cancel", "first_seen": time.time()})
    print_monitor._note_print_file_downloads_off()
    assert hub_warnings == [
        "Print-file downloads are off (FCC_PRINT_FILE_DOWNLOADS): this FCC charges no print." + tail]


def test_the_start_says_nothing_with_downloads_on(hub_warnings, logs):
    print_monitor._note_print_file_downloads_off()
    assert hub_warnings == [] and logs == []


@pytest.mark.parametrize("value", ["of", "disabled", "Off.", "n", '"of"'])
def test_the_start_says_a_value_it_reads_as_neither(monkeypatch, hub_warnings, logs, value):
    """Group 68's review, C5: a value set but read as neither off nor on leaves downloads on, as prod
    has them; FCC's start now says so in hub.log, naming the value, where it said nothing and the
    first print end charged on dev. RED on ecfdb201."""
    monkeypatch.setenv(SWITCH, value)
    print_monitor._note_print_file_downloads_off()
    assert hub_warnings == [
        f"FCC_PRINT_FILE_DOWNLOADS is {value!r}, which FCC reads as neither off (off, 0, false or no) "
        f"nor on (on, 1, true or yes), so print-file downloads are on: this FCC charges prints as "
        f"prod does."]
    assert logs == []


@pytest.mark.parametrize("value", ["on", "1", "TRUE", " yes ", "", "'on'"])
def test_the_start_says_nothing_for_a_value_it_reads_as_on(monkeypatch, hub_warnings, logs, value):
    monkeypatch.setenv(SWITCH, value)
    print_monitor._note_print_file_downloads_off()
    assert hub_warnings == [] and logs == []


def test_app_runs_the_start_line_in_the_serving_process():
    """app.py's __main__ calls it once, inside the serving process's `if` (the cancel
    monitor's process), in a `try` of its own, before the monitor starts."""
    tree = ast.parse((HUB / "app.py").read_text(encoding="utf-8"))
    mains = [n for n in tree.body if isinstance(n, ast.If) and ast.unparse(n.test) == "__name__ == '__main__'"]
    serving = [n for n in ast.walk(mains[0]) if isinstance(n, ast.If) and "WERKZEUG_RUN_MAIN" in ast.unparse(n.test)]
    found = {}
    for top in serving[0].body:
        for n in ast.walk(top):
            if isinstance(n, ast.Call) and ast.unparse(n.func).startswith("print_monitor."):
                found.setdefault(ast.unparse(n.func), []).append((n.lineno, isinstance(top, ast.Try)))
    assert found.get("print_monitor._note_print_file_downloads_off") and \
        len(found["print_monitor._note_print_file_downloads_off"]) == 1
    line, in_try = found["print_monitor._note_print_file_downloads_off"][0]
    assert in_try, "a raise there must never stop FCC's start"
    assert line < found["print_monitor._start_cancel_monitor"][0][0]


def test_devs_compose_file_turns_downloads_off():
    """Dev's docker-compose.yml (which prod never uses) sets the switch to off, under
    the name the reader reads, in the FCC service's environment."""
    lines = [ln.strip() for ln in (HUB / "docker-compose.yml").read_text(encoding="utf-8").splitlines()]
    env = lines.index("environment:")
    entries = [ln for ln in lines[env + 1:] if ln.startswith("- ")]
    assert f"- {SWITCH}=off" in entries
    with patch.dict(os.environ, {SWITCH: "off"}):
        assert prusalink_api.print_file_downloads_on() is False
