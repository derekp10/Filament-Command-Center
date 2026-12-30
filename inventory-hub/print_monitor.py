"""Print-edge detection + cancel-monitor daemon (L316 step 11).

Moved verbatim from app.py: the module-global print latch (_PRINT_TRACKER +
_PRINT_TRACKER_LOCK) and state frozensets, the _CANCEL_DEDUCT_RUN_ASYNC
test seam, _fcc_owns_completion_deduct, the cancel/completion/ambiguous
edge handlers + dispatchers, _track_print_edge, the adaptive
_cancel_monitor_tick / _cancel_monitor_loop daemon, the deferred-fetch
retry queue, restart recovery, and the boot credential seed (since Group 56.5 a
check that only names Printer rows with no PrusaLink IP). Since the hotfix of
2026-11-11 (scope C) the live edge queues its print before the download, each
queued retry runs on a thread of its own, and a thread computing a print claims
it (_FETCH_CLAIMS): see the comment above _FETCH_CLAIMS.

Wiring notes:
- Calls INTO print_deduct are module-qualified (print_deduct.deduct_completed_print
  etc.) so tests that patch symbols on print_deduct intercept them; this was
  the only text change in the move (bare names -> module-qualified).
- NOTHING here starts at import time: the daemon spawn + creds check remain
  under app.py's __main__ block (the whole unit suite depends on importing
  the app family without spawning the daemon).
- Tests patch/assign the mutable globals ON THIS MODULE (repointed from
  `app` in the same commit); app.py re-exports keep read paths working.

Python 3.9 runtime (the container image) — keep syntax 3.9-safe.
"""
import copy
import os
import time
import threading
import uuid

import state  # type: ignore
import config_loader  # type: ignore
import locations_db  # type: ignore
import prusalink_api  # type: ignore
import print_deduct_ledger  # type: ignore
import cancel_review_store  # type: ignore
import cancel_fetch_store  # type: ignore
import print_tracker_store  # type: ignore
import archive_takeoff  # type: ignore  # Group 63.2: retried on this loop
import spoolman_api  # type: ignore
import weigh_stamps  # type: ignore

import print_deduct  # type: ignore



# ---------------------------------------------------------------------------
# Print-end detection — a daemon of its own (_cancel_monitor_loop) polls every
# printer's PrusaLink state, 10 s while one is busy and 30 s when all are idle
# (FilaBridge absorption design §9.3; it rode the dashboard pulse until 2026-06).
#
# While a print is IN PROGRESS the tracker latches its filename / job_id /
# monotonic progress (PrusaLink tears the job block down the instant the
# print STOPS, so it must be captured beforehand), its start-spool snapshot and
# the swaps its resumes record. On an end edge it reads the heads first, before
# any download (the print-end read, hotfix 2026-11-11), then on a thread of its
# own: a →STOPPED/ERROR cancel opens the 🛑 review (preview and confirm,
# print_deduct._create_pending_cancel_review); a →FINISHED completion is charged
# from the slicer's footer (print_deduct.deduct_completed_print), only while
# `fcc_owns_completion_deduct` is on (FilaBridge was decommissioned 2026-06-13);
# an in-progress print that reaches IDLE with no end FCC saw, or that a new job
# replaces, opens the ambiguous review. Nothing here calls the one-shot cancel
# deduct, print_deduct.deduct_cancelled_print (kept for a future auto mode; it
# takes the print-end read too, Group 64.3 (8)). The persistent
# print_deduct_ledger keeps each deduct exactly-once across ticks and restarts.
# ---------------------------------------------------------------------------

# {printer_name: {"state": str, "job_id", "filename", "progress", "start_spools",
#                  "snapshot_job", "swap_log", "pause_progress", "saw_attention",
#                  "park_heads", "park_read", "paused_at", "stop_progress"}}: the latch (each key is
# described where it is set). Group 64.3 (4) dropped "file_meta", which nothing read. A spool changed during
# the print keeps its question and its answer there too (Group 72, _CHANGE_KEYS below).
_PRINT_TRACKER = {}
_PRINT_TRACKER_LOCK = threading.Lock()

# A print is "running" (so we latch the job) in any of these states — a pause is
# still running. Mirrors the frontend Phase-0 _PRINT_INPROGRESS_STATES.
_INPROGRESS_PRINT_STATES = frozenset({"PRINTING", "PAUSING", "RESUMING", "PAUSED"})
# 22.3(b): a mid-print PAUSE/ATTENTION condition that a resume (→PRINTING) follows.
# An M600 / "Color Change" / filament runout parks the printer at ATTENTION (on
# /api/v1/status); a user pause shows PAUSED; RESUMING is the brief resume
# transient. When the SAME (already-snapshotted) job re-enters PRINTING from one
# of these, the loaded spool MAY have been swapped — that's the swap-event hook
# that captures the ordered swap_log for per-segment apportionment. A resume from
# any of these is a safe over-trigger (a no-op when the mapping didn't change).
_PAUSED_CONDITION_STATES = frozenset({"PAUSED", "PAUSING", "RESUMING", "ATTENTION"})
# Group 65 fix review 3 (WX2 / WX3): the states a print waiting at a park can show. A
# filament loaded at the printer's prompt shows BUSY (or PAUSED) until the resume.
_PARK_STATES = _PAUSED_CONDITION_STATES | frozenset({"BUSY"})
# Group 65 fix review 4 (WY3): the reads of the heads a park of a print FCC has no start
# snapshot for (one it first met at the park) gets before it gives up, one per tick.
_PARK_READ_TRIES = 5
# Group 65 fix review 5 (RZ4 / WZ1): when the latch file was last saved before this
# process's restart recovery (_recover_print_tracker_on_start), else None.
_LATCH_SAVED_AT = None
# Terminal states that, reached FROM an in-progress state, mean a CANCEL/abort.
# Cancel terminal states (reached FROM in-progress = a CANCEL/abort). This set
# ALSO doubles as the "file still download-locked, don't fetch yet" gate in
# _process_pending_cancel_fetches — do NOT add FINISHED here (it would break the
# retry queue); completions use the separate set below.
_CANCEL_TERMINAL_STATES = frozenset({"STOPPED", "ERROR"})

# Phase-2 cutover: COMPLETION terminal state. Kept SEPARATE from the cancel set
# (above) precisely because that one is reused as a lock gate. A FINISHED edge
# fires FCC's own completion deduct ONLY when the fcc_owns_completion_deduct flag
# is on — otherwise FilaBridge still owns completions and firing here would
# double-deduct. (Default off → this code ships DARK; flip it the same moment the
# FilaBridge container is stopped.)
_COMPLETE_TERMINAL_STATES = frozenset({"FINISHED"})

# Idle / ready states reached FROM an in-progress state WITHOUT our ever sampling
# the terminal STOPPED or FINISHED. This is the AMBIGUOUS edge (2026-06-13): a
# fast cancel→restart that slipped the poll, or a PRINTING→offline→IDLE printer
# power-cycle. We can't tell a cancel from a completion, so we NEVER auto-deduct
# — but we must NOT silently drop it either; it routes to the cancel-REVIEW
# pipeline flagged "couldn't confirm" with the retained progress as the hint.
# Deliberately an ALLOW-LIST (not "everything non-terminal") so a mid-print
# ATTENTION/BUSY (filament runout / heating) can NEVER masquerade as an
# end-of-print idle and fire a spurious review. The real fleet reports v1 "IDLE"
# / "READY"; "OPERATIONAL" covers legacy /api/printer firmware idle text.
_IDLE_READY_STATES = frozenset({"IDLE", "READY", "OPERATIONAL"})

# Tests flip this to False so the deduct runs synchronously + deterministically
# instead of on a daemon thread.
_CANCEL_DEDUCT_RUN_ASYNC = True


def _fcc_owns_completion_deduct():
    """The Phase-2 cutover flag (default False → FilaBridge owns completions, this
    code stays dark). Only consulted on an actual in-progress→FINISHED edge.

    27.4 — the value is PARSED, not bool()-coerced: a hand-edited config with the
    JSON string "false" must read as False. A naive bool() made any non-empty
    string (incl. "false") truthy, silently ENABLING the completion deduct — a
    safety flag that inverts on a string is dangerous. Accepts real bools,
    numerics, and the common string forms; anything unrecognized defaults safe."""
    try:
        raw = config_loader.load_config().get("fcc_owns_completion_deduct", False)
    except Exception:
        return False
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return raw != 0
    if isinstance(raw, str):
        return raw.strip().lower() in ("true", "1", "yes", "on")
    return False


# ---------------------------------------------------------------------------
# Hotfix 2026-11-11, scope C: a download never blocks the watcher, and a restart
# mid-download loses nothing. PrusaLink serves a print file at ~15 KB/s, so an
# INDX file takes 20 minutes (prod job 1141).
#   - The live edge claims its print and writes its fetch record BEFORE it reads
#     the heads (a Spoolman GET per head) and before the download
#     (print_deduct._hold_fetch_in_flight); the heads read joins the record as
#     soon as it is taken (_hold_end_heads), and the record is dropped once the
#     compute reaches an outcome (_settle_fetch). The latch is reset at the edge,
#     so before this a restart or an update during the download lost the print;
#     now the queue finishes it, with the heads read when it ended. A record
#     already there keeps its first read, and the edge computes with that one.
#   - The deferred-fetch loop only decides which records are due; each due retry
#     runs on a daemon thread of its own (_start_fetch_retry), so the tick returns
#     at once and every printer keeps being watched while one file trickles in
#     (Derek: "waiting on one download shouldn't stop prints from other printers
#     being processed when they complete in FCC").
#   - The claim: whichever thread of this process is computing a print holds its
#     (printer, job_id). The loop skips a claimed print and starts no download on
#     a printer that already has one in flight. The live edge always proceeds,
#     except for a print another thread is computing right now (restart recovery
#     firing an edge again), which it leaves to that thread. After a restart the
#     set is empty, so a record left on disk is retried by the queue's own state
#     gate (IDLE/READY).
# ---------------------------------------------------------------------------
_FETCH_CLAIMS = set()
_FETCH_CLAIMS_LOCK = threading.Lock()


def _fetch_key(printer, job_id):
    """A print's claim key: (printer, job_id) as the fetch queue keys its records."""
    return (str(printer).strip(), str(job_id).strip())


def _claim_fetch(printer, job_id):
    """Claim a print for this thread: its key, or None when another thread of this
    process holds it."""
    key = _fetch_key(printer, job_id)
    with _FETCH_CLAIMS_LOCK:
        if key in _FETCH_CLAIMS:
            return None
        _FETCH_CLAIMS.add(key)
    return key


def _release_fetch(key):
    """Release a claim (None: none was taken). Callers reach it from a `finally`."""
    if key is None:
        return
    with _FETCH_CLAIMS_LOCK:
        _FETCH_CLAIMS.discard(key)


def _fetch_claimed(printer, job_id):
    with _FETCH_CLAIMS_LOCK:
        return _fetch_key(printer, job_id) in _FETCH_CLAIMS


def _printer_fetching(printer):
    """Whether a thread of this process is computing any print of `printer`. Its
    download is the slow part, and Buddy's HTTP pool is tiny: one at a time."""
    name = str(printer).strip()
    with _FETCH_CLAIMS_LOCK:
        return any(key[0] == name for key in _FETCH_CLAIMS)


def _claim_edge(printer_name, job_id):
    """The live edge's claim on its print: (proceed, key to release). A print with
    no job id is neither claimed nor queued (the queue drops a record without
    one), so it proceeds as it always did. A print another thread of this process
    is computing right now is left to that thread (proceed False, one hub.log
    line): restart recovery can fire an edge again for a print whose record a
    retry already holds, and two computes of one completion could both charge it."""
    if print_deduct_ledger._is_blank_job(job_id):
        return True, None
    key = _claim_fetch(printer_name, job_id)
    if key is None:
        try:
            state.logger.info(f"🔁 {printer_name}: job {job_id} is already being computed by "
                              f"another thread; this edge leaves it to that one.")
        except Exception:
            pass
        return False, None
    return True, key


def _hold_edge_fetch(printer_name, filename, job_id, progress, kind, ambiguous=False,
                     start_spools=None, swap_log=None, end_heads=None, lost_contact=None):
    """Write the print's fetch record before the edge's heads read and its
    download (print_deduct._hold_fetch_in_flight); the edge calls it again with the
    heads read (_hold_end_heads). Returns the record as stored, or None for a print
    with no job id, or when the write failed: the compute then runs as it did
    before the hotfix (a restart during it would lose the print), and hub.log says
    so. Never raises."""
    if print_deduct_ledger._is_blank_job(job_id):
        return None
    try:
        return print_deduct._hold_fetch_in_flight(
            printer_name, filename, job_id, progress, kind=kind, ambiguous=ambiguous,
            start_spools=start_spools, swap_log=swap_log, end_heads=end_heads,
            **({"lost_contact": lost_contact} if lost_contact else {}))
    except Exception as e:
        try:
            state.logger.warning(f"🔁 {printer_name}: couldn't queue job {job_id} before its "
                                 f"download ({e}); a restart during it would lose the print.")
        except Exception:
            pass
        return None


def _hold_end_heads(rec, printer_name, filename, job_id, progress, kind, ambiguous,
                    start_spools, swap_log, end_heads):
    """After the edge's heads read: add it to the print's record (written before
    the read, so a restart during it loses nothing) and return what the edge
    computes with, (rec, start_spools, swap_log, end_heads): the record's reads
    where it has them, else the edge's own.

    A record that already holds a heads read was written by an edge of a process
    before this one: restart recovery fires the edge again when the reset latch
    wasn't saved (print_tracker_store.save swallows its own errors). That read was
    taken when the print ended, and this edge's after the restart, when the next
    print's spool may be on the head. The first read wins, as on a re-queue, so
    the compute never names a spool loaded while FCC was down; hub.log says which
    read it used. A stored read FCC can't use (no spool on any head, written by a
    process from before the review fix) counts as none: this edge's usable read
    replaces it (print_deduct._hold_fetch_in_flight)."""
    if end_heads is not None:
        rec = _hold_edge_fetch(printer_name, filename, job_id, progress, kind,
                               ambiguous=ambiguous, start_spools=start_spools,
                               swap_log=swap_log, end_heads=end_heads) or rec
    if not isinstance(rec, dict):
        return rec, start_spools, swap_log, end_heads
    first = rec.get("end_heads")
    if print_deduct._usable_heads(first) is None:
        first = None
    if first and first != end_heads:
        try:
            state.logger.info(
                f"🔁 {printer_name}: job {job_id} was queued by an earlier edge; computing it "
                f"with that edge's heads read ({first.get('source')}, {first.get('at')}), "
                f"not this one's.")
        except Exception:
            pass
    return (rec, rec.get("start_spools") or start_spools, rec.get("swap_log") or swap_log,
            first or end_heads)


def _charged_before(rec, printer_name, job_id, filename):
    """Whether the print's record says a deduct of it may already have charged its
    spools: a completion this process gave up on, or one stamped `charging_since`
    that never recorded the job (FCC stopped mid-charge, and restart recovery fired
    its edge again). Such a print is settled as the queue settles it and never
    computed again. A record the ledger or a review already holds is left to the
    compute's own guard, which answers "skipped"."""
    if rec is None or print_deduct_ledger._is_blank_job(job_id):
        return False
    if (str(printer_name), str(job_id)) in _ABANDONED_COMPLETIONS:
        try:
            cancel_fetch_store.pop_pending(printer_name, job_id)   # the queue retries the drop
        except Exception:
            pass
        return True
    if not (rec.get("kind") == "complete" and rec.get("charging_since")):
        return False
    if (print_deduct_ledger.was_deducted(printer_name, job_id)
            or cancel_review_store.has_pending(printer_name, job_id)):
        return False
    _settle_stamped(printer_name, job_id, filename)
    return True


def _settle_fetch(printer, job_id, result):
    """Drop a print's fetch record once its compute reached an outcome: a review
    stashed, the ledger written, a charged completion, or nothing to charge. A
    download that still can't be read ("awaiting_fetch") keeps it queued. A print
    with no job id is left alone (the queue can't hold one; its records would share
    one key). Best-effort: a record left behind is dropped by the next tick, where
    the ledger or a review holds the job."""
    status = result.get("status") if isinstance(result, dict) else None
    if status == "awaiting_fetch" or print_deduct_ledger._is_blank_job(job_id):
        return
    try:
        cancel_fetch_store.pop_pending(printer, job_id)
    except Exception as e:
        try:
            state.logger.debug(f"fetch record for {printer} job {job_id} not dropped yet: {e}")
        except Exception:
            pass


def _try_again(printer, job_id):
    """The end of a live edge's failure line while its print is still queued: the
    queue computes it again once the printer is idle. Said, so nobody weighs the
    spool and then has the print charged on top. '' when nothing is queued for it,
    when the ledger or a review already holds the job (the queue then only drops
    its record: nothing is computed again), or when its record says a charge may
    have begun (that one is given up, not retried). The edge's own raise counts as
    the first of the queue's quick tries (Group 64.2 (3)), and the queue's raises
    after it say nothing (_note_compute_raise speaks at the first), so this line is
    the one that says how the queue keeps trying and carries the "↻ Try again now"
    button (Group 64 review, S5: it never appeared on this path)."""
    try:
        if print_deduct_ledger._is_blank_job(job_id):
            return ""
        if (print_deduct_ledger.was_deducted(printer, job_id)
                or cancel_review_store.has_pending(printer, job_id)):
            return ""
        rec = cancel_fetch_store.get_pending(printer, job_id)
        if not isinstance(rec, dict) or rec.get("charging_since"):
            return ""
        return (f" — {print_deduct._fetch_schedule_words(_CANCEL_FETCH_MAX_AGE_S // 3600, who='FCC')}"
                f"{print_deduct._fetch_retry_button(printer, job_id)}")
    except Exception:
        return ""


def _note_compute_raise(printer, job_id, filename, error, say=True):
    """Count a raise of a queued print's compute on its record (`raises`; Group
    64.2 (3)), where it used to be retried on every idle tick for 72 hours with only
    a debug line. After print_deduct._FETCH_FAST_TRIES raises the record waits
    longer each time (`next_try_at`, print_deduct._fetch_next_try_at), never given
    up before the 72-hour window (Derek, 2026-11-20). The first raise is said in one
    WARNING line with a "Try again now" button (`say`; a live edge's raise says it
    in its own ERROR line). A print with no record (no job id, or already settled)
    counts nothing. Returns the new count, or 0. Never raises."""
    try:
        if print_deduct_ledger._is_blank_job(job_id):
            return 0
        counted = []
        now = time.time()

        def _bump(rec):
            if not isinstance(rec, dict) or not rec:
                return None
            try:
                count = int(rec.get("raises", 0) or 0) + 1
            except (TypeError, ValueError):
                count = 1
            counted.append(count)
            kept = dict(rec, raises=count, last_error=err, last_failure="raise")
            due = print_deduct._fetch_next_try_at(count, now)
            if due is None:
                kept.pop("next_try_at", None)
            else:
                kept["next_try_at"] = due
            return kept

        # The exception's type too: a KeyError's own text is just the key.
        err = f"{type(error).__name__}: {error}" if str(error) else type(error).__name__
        cancel_fetch_store.update_pending(printer, job_id, _bump)
        count = counted[0] if counted else 0
        if count == 1 and say:
            state.add_log_entry(
                f"⚠️ {printer}: FCC couldn't work out the deduct of job "
                f"{print_deduct._esc(job_id)} ('{print_deduct._esc(filename)}'): "
                f"{print_deduct._esc(err)}. "
                f"{print_deduct._fetch_schedule_words(_CANCEL_FETCH_MAX_AGE_S // 3600)}"
                f"{print_deduct._fetch_retry_button(printer, job_id)}", "WARNING", "ffaa00",
                meta={"type": "fetch_retry", "printer_name": printer, "job_id": str(job_id)})
        return count
    except Exception as e:
        try:
            state.logger.debug(f"couldn't count a failed compute for {printer} job {job_id}: {e}")
        except Exception:
            pass
        return 0


def _capture_end_heads(printer_name, job_id, fb_url, heads_when=None):
    """The print-end read (hotfix 2026-11-11, prod job 1141): the spool on each of
    the printer's heads, read on the edge-action thread when FCC sees the print
    end, before any download, with the deduct's own pick
    (print_deduct._capture_print_heads). The review or the deduct then names the
    spools that were on the heads when the print ended, however long the download
    takes (job 1141's 20 minutes, during which #229 was loaded on RCOI-5).

    Returns {heads, source, at}: `source` is where the edge was seen ("print_end",
    or the caller's `heads_when`: "restart" for an edge first seen by restart
    recovery, "job_change" when the next job replaced it). None when the read
    fails, and when it found no spool on any head (review fix): that is a Spoolman
    blip's signature (get_spools_at_location answers [] when it can't read), the
    rule print_deduct._usable_heads applies, so it is never stored on the print's
    record, where as the first read it would beat a later usable one. One hub.log
    line says what was read and how long it took; it never raises and writes no
    Activity Log line."""
    source = heads_when or "print_end"
    at = time.strftime("%Y-%m-%d %H:%M:%S")
    started = time.time()
    try:
        heads = print_deduct._capture_print_heads(printer_name, fb_url)
    except Exception:
        heads = None
    found = bool(heads) and any(print_deduct._head_sids(h) for h in heads)
    try:
        if found:
            seen = ", ".join(
                f"{h.get('toolhead')} "
                + (f"#{h['sid']}" if h.get('sid') is not None
                   else (" + ".join(f"#{s}" for s in h.get('sids') or []) or "empty"))
                for h in heads)
        elif heads:
            seen = "no spool on any head (a Spoolman blip?), so the read isn't used"
        else:
            seen = "couldn't read them"
        when = "at the park of" if source == "park" else "at the end of"
        state.logger.info(f"🔎 {printer_name}: heads {when} job {job_id} ({source}, "
                          f"read in {time.time() - started:.1f}s): {seen}")
    except Exception:
        pass
    if not found:
        return None
    # `at_s` (Group 64, Decision 1): the read's moment in epoch seconds, against which
    # a spool weighed after the print ended is told apart (weigh_stamps).
    return {"heads": heads, "source": source, "at": at, "at_s": started}


def _downloads_on():
    """prusalink_api.print_file_downloads_on, never raising (on when FCC can't tell).
    Group 68's review (C6, X1): a line that promises a charge, a split or a 🛑 card
    is written only while it is true, so with downloads off the 🔕 line stands alone."""
    try:
        return prusalink_api.print_file_downloads_on()
    except Exception:
        return True


def _asks_about():
    """The prints FCC charges, or asks about in 🛑 Review: "all", "cancelled" (a finished one is
    left alone: "Take finished prints off their spools" is off, as on a new install), or None while it
    reads no print file. A mid-print change's words promise no more (Group 72)."""
    if not _downloads_on():
        return None
    return "all" if _fcc_owns_completion_deduct() else "cancelled"


def _downloads_off(printer_name, job_id, filename, ended, unsure=False, heads_when=None,
                   lost_contact=None):
    """Group 68.6: True when this FCC downloads no print file (dev's
    FCC_PRINT_FILE_DOWNLOADS=off: prusalink_api.print_file_downloads_on). The three
    dispatchers then run no edge: nothing is recorded (no fetch record, no heads
    read, no review card, no ledger entry), and the end is said in one Activity Log
    line, so a print end on such a FCC is never silent. `ended` says how it ended
    ("was cancelled", "finished", "ended"), `unsure` that FCC couldn't tell which;
    the dispatcher's own `heads_when` and `lost_contact` say where FCC found the end
    (across a restart, at a job change, after losing sight of the printer), which
    the line says too, since it stands for the lines that would otherwise come first
    (Group 68's review, X1). The print latch has moved on already: _track_print_edge
    updates it before any dispatch, and the monitor's tick saves it. Never raises."""
    if _downloads_on():
        return False
    try:
        lc = lost_contact if isinstance(lost_contact, dict) else {}
        restarted = heads_when == "restart"
        if lc.get("why") == "restart" and not restarted:
            # The end check of Group 68 (B1): a latch restored across a restart whose end a
            # live tick finds: what FCC already holds for that print is said, as at restart
            # recovery's own doors (a printer silent at the restart reached none of them, and
            # this line said "nothing was charged" over a ledger entry or a waiting review).
            held = _held_for_restart(printer_name, job_id)
            if held:
                try:
                    pct = max(0.0, min(1.0, float(lc.get("progress") or 0.0))) * 100
                except (TypeError, ValueError):
                    pct = 0.0
                back = str(lc.get('back_state') or '').upper()
                if heads_when == "job_change":
                    # The check of the end check's fixes (N4): another print replaced the held
                    # one, said as restart recovery's own doors say it (the printer "printing
                    # now" read as if the held print were printing again).
                    now_words = (" and a different job is printing now" if back in _INPROGRESS_PRINT_STATES
                                 else f", and the printer is at {print_deduct._esc(back)} with another print now")
                else:
                    now_words = f", and the printer is {_state_said(back)} now"
                state.add_log_entry(
                    f"⚠️ {print_deduct._esc(printer_name)}: a print ('{print_deduct._esc(filename)}', "
                    f"~{pct:.0f}%) was in progress when FCC restarted{now_words}. {held}",
                    "WARNING", "ffaa00")
                return True
        job = ("A print" if print_deduct_ledger._is_blank_job(job_id)
               else f"Job {print_deduct._esc(job_id)}")
        file_words = f" ('{print_deduct._esc(filename)}')" if filename else ""
        # Group 68's check (H2): only restart recovery's own dispatch found the end across
        # the restart. A printer silent since the restart whose end a live tick finds after
        # that ended while FCC couldn't see it, as its "back" line says. The end check (B2):
        # only one silent at the restart (its latch's `silent`); one that answered there (at a
        # prompt, or busy, with no job FCC could read) FCC saw at every tick since, and its
        # print ended after FCC restarted.
        unseen = bool(lc) and not restarted and (lc.get("why") != "restart" or bool(lc.get("silent")))
        if heads_when == "job_change":
            where = (" (FCC saw the printer's job change after it restarted)"
                     if restarted or lc.get("why") == "restart"
                     else " (FCC saw the printer's job change after losing sight of it)" if unseen
                     else " (FCC saw the printer's job change)")
        elif restarted:
            where = " while FCC was restarting"
        elif unseen:
            where = " while FCC couldn't see the printer"
        elif lc.get("why") == "restart":
            where = " after FCC restarted"
        else:
            where = ""
        tail = ", and FCC couldn't tell whether it finished or was cancelled" if unsure else ""
        state.add_log_entry(
            f"🔕 {print_deduct._esc(printer_name)}: {job}{file_words} {ended}{where}{tail}. Print-file "
            f"downloads are off on this FCC, so nothing was charged and no review was opened here.",
            "INFO", "6cb2eb")
    except Exception:
        pass
    return True


def _edge_kwargs(start_spools=None, swap_log=None, heads_when=None, **more):
    """The edge's optional keyword arguments that carry something: a handler (or a
    test's strict stand-in) from before them sees exactly the call it always did."""
    found = {"start_spools": start_spools, "swap_log": swap_log, "heads_when": heads_when}
    found.update(more)
    return {k: v for k, v in found.items() if v is not None}


def _on_cancel_edge(printer_name, filename, job_id, progress, fb_url,
                    start_spools=None, swap_log=None, heads_when=None, park_heads=None,
                    lost_contact=None, began=None):
    """Action taken when a cancel edge is detected. SLICE 5: compute the partial
    and stash it for preview-and-confirm (§9.7) — Derek reviews/nudges before it
    writes (automating the manual Connect-reading he does today). The detector
    reaches this only through _dispatch_cancel_edge, so the threading contract
    (off the heartbeat thread) is unchanged from slice 2a.

    Hotfix 2026-11-11: the heads are read first (_capture_end_heads), before the
    download, and the review is checked against the print's start snapshot and
    recorded swaps (`start_spools`, `swap_log`). Scope C: the print is claimed for
    this thread and its fetch record written before the heads read and the
    download, so a restart in either loses nothing and no tick downloads it a
    second time; the record is dropped once the review is stashed. A review that
    fails stays queued. A record already there keeps its first heads read, and the
    review is computed with that one (_hold_end_heads). Group 64.3 (4): a cancel with no
    printing since an ATTENTION park (from the printer's prompt) takes the read made when
    it first parked (`park_heads`), never one made after a spool was changed at the prompt.
    `began` (_began_with) rides the heads read, as a completion's does."""
    # INSTANT ACK (2026-06-13): log the moment the STOPPED edge fires, BEFORE the
    # slow async gcode download+decode. On a slow XL .bgcode download the review
    # line is 30-60s out; without this the user faces silence and thinks nothing
    # happened. INFO (no toast spam) — the actual review line below raises the
    # "🛑 Review" affordance.
    try:
        pct = max(0.0, min(1.0, float(progress or 0.0))) * 100
        state.add_log_entry(
            f"🛑 Cancel detected on {printer_name} (~{pct:.0f}%)"
            f"{print_deduct._lost_contact_words(lost_contact)} — computing the partial…",
            "INFO")
    except Exception:
        pass
    proceed, key = _claim_edge(printer_name, job_id)
    if not proceed:
        return
    try:
        try:
            rec = _hold_edge_fetch(printer_name, filename, job_id, progress, "cancel",
                                   start_spools=start_spools, swap_log=swap_log,
                                   lost_contact=lost_contact)
            if _charged_before(rec, printer_name, job_id, filename):
                return
            try:
                end_heads = park_heads or _capture_end_heads(printer_name, job_id, fb_url,
                                                             heads_when=heads_when)
            except Exception:
                end_heads = None
            if began:
                end_heads = dict(end_heads or {}, began=began)
            rec, start_spools, swap_log, end_heads = _hold_end_heads(
                rec, printer_name, filename, job_id, progress, "cancel", False,
                start_spools, swap_log, end_heads)
            result = print_deduct._create_pending_cancel_review(
                printer_name, filename, job_id, progress, fb_url=fb_url,
                **_edge_kwargs(start_spools, swap_log, end_heads=end_heads,
                               lost_contact=lost_contact))
            _settle_fetch(printer_name, job_id, result)
        except Exception as e:
            # Its record stays queued: the raise counts as its first try (64.2 (3)).
            _note_compute_raise(printer_name, job_id, filename, e, say=False)
            try:
                state.add_log_entry(
                    f"❌ Cancelled-print review failed for {printer_name} "
                    f"('{print_deduct._esc(filename)}'): {print_deduct._esc(e)}"
                    f"{_try_again(printer_name, job_id)}", "ERROR", "ff4444")
            except Exception:
                pass
    finally:
        _release_fetch(key)


def _dispatch_cancel_edge(printer_name, filename, job_id, progress, fb_url,
                          start_spools=None, swap_log=None, heads_when=None, park_heads=None,
                          lost_contact=None, began=None):
    """Run the cancel-edge action OFF the heartbeat thread, so a slow gcode
    download never stalls the pulse. Synchronous when _CANCEL_DEDUCT_RUN_ASYNC
    is False (tests). Nothing runs while print-file downloads are off (Group 68.6,
    _downloads_off), which says so."""
    if _downloads_off(printer_name, job_id, filename, "was cancelled", heads_when=heads_when,
                      lost_contact=lost_contact):
        return
    extra = _edge_kwargs(start_spools, swap_log, heads_when, park_heads=park_heads,
                         lost_contact=lost_contact, began=began)
    if _CANCEL_DEDUCT_RUN_ASYNC:
        threading.Thread(
            target=_on_cancel_edge,
            args=(printer_name, filename, job_id, progress, fb_url),
            daemon=True, **({"kwargs": extra} if extra else {})).start()
    else:
        _on_cancel_edge(printer_name, filename, job_id, progress, fb_url, **extra)


def _on_completion_edge(printer_name, filename, job_id, fb_url, start_spools=None,
                        swap_log=None, heads_when=None, lost_contact=None, began=None):
    """Action on a →FINISHED edge (Phase-2, flag-gated): compute + AUTO-APPLY the
    completion deduct from the slicer footer. No preview/confirm — the grams are
    exact for a completion. `start_spools` (22.3) is the print-start snapshot and
    `swap_log` (22.3(b)) the ordered mid-print swap history, both for spool-swap
    detection. Reaches here only through _dispatch_completion_edge so the
    off-heartbeat threading contract matches the cancel path. The heads are read
    first, before the download (hotfix 2026-11-11), and the deduct charges the
    spools that were on them when the print finished.

    Scope C: the print is claimed and its fetch record written before the heads
    read and the download, as for a cancel, and the deduct stamps that record
    `charging_since` right before its first spool write (`before_charge`), exactly
    as the queue's retry stamps it: if FCC stops mid-charge, neither the next tick
    nor a restart's recovery charges it again. A raise once the charging began
    gives the job up; any other leaves it queued. A record already there keeps its
    first heads read, and the deduct charges with that one (_hold_end_heads).

    `lost_contact` (Group 65 fix review 3, RX2): a finish FCC saw only after it lost
    sight of the print. Its heads are read when FCC saw the printer again, and a
    spool FCC weighed while it couldn't see the print is held for the review (the
    deduct's Decision 1), never charged on top of that weighing. It rides the
    print's fetch record, so a retry holds it too.

    `began` (Group 72, _began_with) rides the heads read, which the record keeps, and goes on
    without it when that read failed."""
    proceed, key = _claim_edge(printer_name, job_id)
    if not proceed:
        return
    rec = None
    try:
        try:
            rec = _hold_edge_fetch(printer_name, filename, job_id, 1.0, "complete",
                                   start_spools=start_spools, swap_log=swap_log, lost_contact=lost_contact)
            if _charged_before(rec, printer_name, job_id, filename):
                return
            try:
                end_heads = _capture_end_heads(printer_name, job_id, fb_url, heads_when=heads_when)
            except Exception:
                end_heads = None
            if began:
                end_heads = dict(end_heads or {}, began=began)
            rec, start_spools, swap_log, end_heads = _hold_end_heads(
                rec, printer_name, filename, job_id, 1.0, "complete", False,
                start_spools, swap_log, end_heads)
            if not lost_contact and isinstance(rec, dict) and isinstance(rec.get("lost_contact"), dict):
                # Group 65 fix review 4 (WY2 / WY5): a record queued before (a finish FCC saw
                # only after it lost sight of the print, then a restart) keeps its facts.
                lost_contact = rec["lost_contact"]
            more = _edge_kwargs(end_heads=end_heads, lost_contact=lost_contact)
            if rec is not None:
                more["before_charge"] = lambda rec=rec: _stamp_charging(rec)
            result = print_deduct.deduct_completed_print(
                printer_name, filename, job_id, fb_url=fb_url,
                start_spools=start_spools, swap_log=swap_log, **more)
            _settle_fetch(printer_name, job_id, result)
        except print_deduct.CompletionMayHaveCharged as e:
            # The spools may already be charged: the job is given up, as the queue
            # gives one up (never charged again), and this line says why.
            so_far = ""
            if rec is not None:
                so_far = _abandon_completion(printer_name, job_id, filename, str(e), say=False)
            try:
                state.add_log_entry(
                    f"❌ Completed-print deduct failed for {printer_name} "
                    f"('{print_deduct._esc(filename)}'): {print_deduct._esc(e)}{so_far and '.'}{so_far}",
                    "ERROR", "ff4444")
            except Exception:
                pass
        except Exception as e:
            # Its record stays queued: the raise counts as its first try (64.2 (3)).
            _note_compute_raise(printer_name, job_id, filename, e, say=False)
            try:
                state.add_log_entry(
                    f"❌ Completed-print deduct failed for {printer_name} "
                    f"('{print_deduct._esc(filename)}'): {print_deduct._esc(e)}"
                    f"{_try_again(printer_name, job_id)}", "ERROR", "ff4444")
            except Exception:
                pass
    finally:
        _release_fetch(key)


def _dispatch_completion_edge(printer_name, filename, job_id, fb_url, start_spools=None,
                              swap_log=None, heads_when=None, lost_contact=None, began=None):
    """Run the completion-edge action OFF the heartbeat thread (mirrors
    _dispatch_cancel_edge). Synchronous when _CANCEL_DEDUCT_RUN_ASYNC is False
    (tests). Nothing runs while print-file downloads are off (Group 68.6)."""
    if _downloads_off(printer_name, job_id, filename, "finished", heads_when=heads_when,
                      lost_contact=lost_contact):
        return
    kwargs = {"start_spools": start_spools, "swap_log": swap_log}
    kwargs.update(_edge_kwargs(heads_when=heads_when, lost_contact=lost_contact, began=began))
    if _CANCEL_DEDUCT_RUN_ASYNC:
        threading.Thread(
            target=_on_completion_edge,
            args=(printer_name, filename, job_id, fb_url),
            kwargs=kwargs,
            daemon=True).start()
    else:
        _on_completion_edge(printer_name, filename, job_id, fb_url, **kwargs)


def _queued_completion(printer_name, job_id, filename=None):
    """Group 65 fix review 4 (AY1, and fix review 3's known gap): True when FCC queued
    this print as finished (it saw it finish; its completion's record waits in the
    fetch queue, no charge begun), so the queue records its deduct and nothing else
    reviews it. Never for a print with no job id (every one shares one key: an earlier
    id-less print's queued completion swallowed the next one's end), and only for the
    same file when `filename` is given. Never raises."""
    if print_deduct_ledger._is_blank_job(job_id):
        return False
    try:
        rec = cancel_fetch_store.get_pending(printer_name, job_id)
    except Exception:
        return False
    if not (isinstance(rec, dict) and rec.get("kind") == "complete" and not rec.get("charging_since")):
        return False
    return filename is None or str(rec.get("filename")) == str(filename)


def _on_ambiguous_edge(printer_name, filename, job_id, progress, fb_url,
                       progress_unknown=False, unmeasured_reason="replaced",
                       start_spools=None, swap_log=None, heads_when=None, park_heads=None,
                       lost_contact=None, began=None):
    """Action when a latched in-progress job reaches IDLE/READY WITHOUT our ever
    sampling the terminal STOPPED or FINISHED (2026-06-13): a fast cancel→restart
    that slipped the poll, or a PRINTING→offline→IDLE printer power-cycle. We
    can't tell a cancel from a completion, so route it to the cancel-REVIEW
    pipeline flagged ambiguous (compute the partial at the RETAINED progress as
    the confidence hint) — NEVER auto-deduct (that's FilaBridge's cancel
    over-deduct bug). Reaches here only through _dispatch_ambiguous_edge so the
    off-heartbeat threading contract matches the cancel/completion paths.

    progress_unknown=True (the back-to-back job change): we never sampled a real
    progress for this job, so its usage is unmeasurable — _create_pending_cancel_
    review short-circuits to a non-destructive "weigh the spool" review rather than
    computing a misleading 0g at 0%. `unmeasured_reason` says why for that review:
    "replaced" (the job change, the default) or "unsampled" (the print reached IDLE,
    or FCC restarted, before any progress was read; Group 56 review, round 2).

    Hotfix 2026-11-11: as the cancel edge, the heads are read first, before the
    download, and checked against `start_spools` / `swap_log` (not for a
    progress_unknown end: its card has no usage to charge). Scope C: as the cancel
    edge, the print is claimed and queued before its heads read and its download,
    and a record already there keeps its first heads read (not a progress_unknown
    end, which reads and downloads nothing). Group 64.3 (4): an end with no printing
    since an ATTENTION park (a hard reset out of the prompt) takes the park's read.
    `began` (_began_with) rides the heads read, as a completion's does."""
    # Group 65 fix review 3 (WX4): a completion FCC saw finish and queued (it stopped
    # before its reset latch was saved, and the next print was found after the restart)
    # stays the queue's, charged from the heads read at its end: a review stashed over it
    # dropped the queued completion, and an Apply as drawn charged part of the print.
    if _queued_completion(printer_name, job_id, filename):
        try:
            # Fix review 4 (AY3 / WY4): worded for every door (an idle screen has no next print).
            state.add_log_entry(
                f"ℹ️ {print_deduct._esc(printer_name)}: FCC had already queued '{print_deduct._esc(filename)}' "
                f"as finished, so it records its deduct once the printer is idle.", "INFO")
        except Exception:
            pass
        return
    # Instant ack (the ambiguous analogue of the cancel instant-ack), so the user
    # isn't met with silence during the async download.
    try:
        if progress_unknown:
            how = "ended" if unmeasured_reason == "unsampled" else "was replaced"
            state.add_log_entry(
                f"❓ Print on {printer_name} ('{print_deduct._esc(filename)}') {how} before its "
                f"progress could be measured{print_deduct._lost_contact_words(lost_contact)} — "
                f"surfacing a review (couldn't measure usage)…", "INFO")
        else:
            pct = max(0.0, min(1.0, float(progress or 0.0))) * 100
            back = str((lost_contact or {}).get('back_state') or '').upper()
            if back in _INPROGRESS_PRINT_STATES or back == 'ATTENTION' or heads_when == "job_change":
                # Group 65 fix review 2 (WA6): another print replaced it. Fix review 3 (WX5):
                # a job change FCC saw with no lost contact too, never "reached idle".
                said = (f"❓ {print_deduct._esc(printer_name)} moved on to another print, so FCC can't tell how "
                        f"'{print_deduct._esc(filename)}' ended (~{pct:.0f}%)")
            elif back in _COMPLETE_TERMINAL_STATES:
                # Group 65 fix review (WT2): a finished screen FCC can't tie to the print.
                said = (f"❓ {print_deduct._esc(printer_name)} is on its finished screen, which FCC can't tie to "
                        f"the print it last saw ('{print_deduct._esc(filename)}', ~{pct:.0f}%)")
            else:
                said = (f"❓ Print on {print_deduct._esc(printer_name)} reached idle without a clear cancel/finish "
                        f"signal (~{pct:.0f}% reached)")
            state.add_log_entry(
                f"{said}{print_deduct._lost_contact_words(lost_contact)} — "
                f"computing a review (couldn't confirm completed vs cancelled)…", "INFO")
    except Exception:
        pass
    proceed, key = (True, None) if progress_unknown else _claim_edge(printer_name, job_id)
    if not proceed:
        return
    try:
        end_heads = None
        try:
            if not progress_unknown:
                rec = _hold_edge_fetch(printer_name, filename, job_id, progress, "cancel",
                                       ambiguous=True, start_spools=start_spools,
                                       swap_log=swap_log, lost_contact=lost_contact)
                if _charged_before(rec, printer_name, job_id, filename):
                    return
                try:
                    end_heads = park_heads or _capture_end_heads(printer_name, job_id, fb_url,
                                                                 heads_when=heads_when)
                except Exception:
                    end_heads = None
                if began:
                    end_heads = dict(end_heads or {}, began=began)
                rec, start_spools, swap_log, end_heads = _hold_end_heads(
                    rec, printer_name, filename, job_id, progress, "cancel", True,
                    start_spools, swap_log, end_heads)
            result = print_deduct._create_pending_cancel_review(
                printer_name, filename, job_id, progress, fb_url=fb_url, ambiguous=True,
                progress_unknown=progress_unknown, unmeasured_reason=unmeasured_reason,
                **_edge_kwargs(start_spools, swap_log, end_heads=end_heads,
                               lost_contact=lost_contact,
                               # Group 65 fix review 4 (AY2): a job change's review says so,
                               # whatever its end read gave.
                               replaced=True if heads_when == "job_change" else None))
            if not progress_unknown:
                _settle_fetch(printer_name, job_id, result)
        except Exception as e:
            if not progress_unknown:
                # Its record stays queued: the raise counts as its first try (64.2 (3)).
                _note_compute_raise(printer_name, job_id, filename, e, say=False)
            try:
                state.add_log_entry(
                    f"❌ Ambiguous-print review failed for {printer_name} "
                    f"('{print_deduct._esc(filename)}'): {print_deduct._esc(e)}"
                    f"{'' if progress_unknown else _try_again(printer_name, job_id)}",
                    "ERROR", "ff4444")
            except Exception:
                pass
    finally:
        _release_fetch(key)


def _dispatch_ambiguous_edge(printer_name, filename, job_id, progress, fb_url,
                             progress_unknown=False, unmeasured_reason="replaced",
                             start_spools=None, swap_log=None, heads_when=None, park_heads=None,
                             lost_contact=None, began=None):
    """Run the ambiguous-edge action OFF the heartbeat thread (mirrors
    _dispatch_cancel_edge). Synchronous when _CANCEL_DEDUCT_RUN_ASYNC is False
    (tests). Nothing runs while print-file downloads are off (Group 68.6)."""
    if _downloads_off(printer_name, job_id, filename, "ended", unsure=True, heads_when=heads_when,
                      lost_contact=lost_contact):
        return
    kwargs = {"progress_unknown": progress_unknown, "unmeasured_reason": unmeasured_reason}
    kwargs.update(_edge_kwargs(start_spools, swap_log, heads_when, park_heads=park_heads,
                               lost_contact=lost_contact, began=began))
    if _CANCEL_DEDUCT_RUN_ASYNC:
        threading.Thread(
            target=_on_ambiguous_edge,
            args=(printer_name, filename, job_id, progress, fb_url),
            kwargs=kwargs,
            daemon=True).start()
    else:
        _on_ambiguous_edge(printer_name, filename, job_id, progress, fb_url, **kwargs)


def _track_print_edge(printer_name, state_info, fb_url):
    """Latch the active job while printing; fire the cancelled-print partial
    deduct on the →STOPPED/ERROR edge. Called once per printer per heartbeat
    from fetch_for_printer (best-effort — the caller wraps it so a failure never
    breaks the Printer Status widget). See the section header for the full
    rationale.

    `state_info is None` (offline/unreachable) is NOT treated as an edge — we
    leave any existing latch intact so a real STOPPED reached across a transient
    offline blip still deducts with the pre-blip latch.
    """
    if state_info is None:
        # Group 65.1 (1): a latched print's failed probe is stamped on the latch (the
        # first one's time, and a count). The stamps ride the latch file, so an end FCC
        # sees only after it lost sight of the print can say so, across a restart too.
        with _CONTACT_LOCK:
            said_lost = bool((_CONTACT.get(printer_name) or {}).get("said"))
        with _PRINT_TRACKER_LOCK:
            entry = _PRINT_TRACKER.get(printer_name)
            if entry is not None and entry.get('filename'):
                entry['misses'] = int(entry.get('misses') or 0) + 1
                entry.setdefault('lost_at', time.time())
                if said_lost and entry.get('lost_why') == 'restart':
                    # The check of the end check's fixes (N1): a latch stamped across a restart
                    # the printer answered at, which FCC has lost sight of since (its 📡 "Lost
                    # contact" line, _note_contact, said this tick or before): an end found
                    # after that ended while FCC couldn't see the printer, as the 📡 back line
                    # says, never "after FCC restarted" under it.
                    entry['lost_silent'] = True
            elif entry is not None:
                # Group 65 fix review 4 (WY6): with no print latched, when FCC lost sight of the
                # printer, so a print FCC first meets at a park knows when FCC last saw the
                # printer (_met_at_park). No lost-contact stamps (they are a print's). A good
                # tick drops it (_end_lost_stretch).
                entry.setdefault('unseen_since', time.time())
        return
    cur = str(state_info.get('state', '')).upper()
    if not cur:
        # An empty state string can't happen from _probe_printer_state (it
        # returns None or a non-empty state), so this only guards a malformed
        # dict. Treat it like offline: don't update the latch, so a real
        # terminal state on the next poll still detects the edge.
        return

    if cur in _INPROGRESS_PRINT_STATES:
        # Latch the live job — the network call stays OUTSIDE the lock so a slow
        # printer doesn't serialize the other printers' tracker updates.
        job = None
        try:
            job = prusalink_api.get_printer_job(fb_url, printer_name)
        except Exception:
            job = None
        job_changed = None
        prev_job = None  # outgoing job's latched details, for the ambiguous review
        need_snapshot = False  # 22.3: flag a once-per-job start-spool snapshot
        snap_jid = None
        need_swap_snapshot = False  # 22.3(b): flag a resume-edge mid-print swap capture
        park_was = moves_was = None  # Group 64.3 (4): the park's read, spent at a PRINTING tick
        paused_was = None  # Group 64 full review: when the print stopped for this pause
        unseen_was = None  # Group 65 fix review 4 (WY6): FCC's last sight before a park it met
        met_was = None     # Group 65 fix review 4 (WY3): a print FCC first met at its park
        unread_park_job = None  # ... resumed with no read of its heads at that park
        late_was = None    # fix review 5 (WZ2): ... whose read landed only on a retry (when)
        swap_jid = None
        swap_progress = None
        swap_runout = False
        looked_at = time.time()
        resumed = False  # Group 72: this look saw it print on after a pause FCC can place
        went_on_from, hidden = None, False      # Group 72: the stop it prints on from, below
        with _PRINT_TRACKER_LOCK:
            entry = _PRINT_TRACKER.setdefault(printer_name, {})
            _put_down_weighed(entry)
            prev_state = entry.get('state')  # 22.3(b): pre-overwrite, for resume detection
            entry['state'] = cur
            reached_was = float(entry.get('progress') or 0.0)  # before this look's own sample
            if cur == 'PRINTING':
                # Group 64.3 (4): printing again, the park's read is spent: a resume
                # checks for a swap against it (below), and the next park reads afresh.
                park_was = entry.pop('park_heads', None)
                moves_was = entry.pop('stop_moves', None)       # Group 72: that stop's too
                entry.pop('park_read', None)
                entry.pop('park_reads', None)
                # Group 65 fix review 4 (WY6 / WY3): a park FCC met the print at is spent too.
                unseen_was = entry.pop('unseen_from', None)
                met_was = entry.pop('met_at_park', None)
                late_was = entry.pop('start_late', None)     # fix review 5 (WZ2 / AZ2)
                paused_was = entry.pop('paused_at', None)
                if prev_state in _PARK_STATES and entry.get('snapshot_job'):
                    # Group 72: it prints on from a stop, one FCC saw only as BUSY too, so a spool
                    # scanned from now on came off there. Noted before the job is read for sure: a
                    # look whose job read failed left the stop BEFORE this one as the last, and a
                    # spool that ran out at 80% was cut at a pause at 41%.
                    went_on_from = _pause_resumed_from(
                        max(reached_was, float(entry.get('pause_progress') or 0.0)), paused_was, looked_at,
                        paused_was is not None and entry.get('saw_attention'),
                        park_was if isinstance(park_was, dict)
                        and str(park_was.get('job_id')) == str(entry.get('job_id')) else None, unseen_was)
                    hidden = _down_at_this_stop(entry)
                    if not hidden:
                        entry['last_pause'] = went_on_from
                        entry.pop('unseen_run', None)
                        if int(entry.get('misses') or 0) < _LOST_AFTER_MISSES:
                            _keep_weighed_stop(entry, went_on_from)
                _note_back_printing(entry, looked_at, went_on_from, _last_stood(entry, job, looked_at))
            unseen_start = _began_unseen(entry, looked_at)      # Group 72, for a print found now
            if job:
                # Reject blank/zero ids (None/''/'0'/0) — same "blank job" set
                # print_deduct_ledger keys on, so the tracker and the ledger
                # agree on what can't be deduped restart-safely.
                new_jid = job.get('job_id')
                new_jid = new_jid if new_jid not in (None, '', '0', 0) else None
                old_jid = entry.get('job_id')
                # A different (valid) job_id while still in-progress means a NEW
                # print started without us sampling the previous one's terminal
                # state (cancel→reslice→restart faster than the poll, a missed
                # STOPPED, or a Connect auto-queue where the previous job COMPLETED
                # and the next one auto-started inside a single tick). Reset the
                # stale latch so the new job does NOT inherit the old progress
                # high-water (which would over-state its %, then over-deduct on its
                # own cancel) — but FIRST capture the outgoing job so we can route
                # it to the AMBIGUOUS REVIEW (the same "couldn't confirm cancel vs
                # complete" path the live active→IDLE edge uses). This used to be
                # logged INFO-only, which silently dropped a completed-then-requeued
                # job's deduct — the one true silent-loss path (2026-06-13). It
                # NEVER auto-deducts, and a reslice cancelled before extrusion folds
                # to no_usage in the compute (no review line), so this doesn't spam
                # reviews for normal cancel→reslice churn.
                if new_jid is not None and old_jid not in (None, '') and str(new_jid) != str(old_jid):
                    job_changed = (old_jid, new_jid)
                    if entry.get('filename'):
                        prev_job = {
                            'filename': entry.get('filename'),
                            'job_id': old_jid,
                            # Group 64.2 (10): at least a park's frozen progress and
                            # its last recorded swap's point, as at a live edge.
                            'progress': print_deduct._reached_at_least(
                                entry.get('progress', 0.0),
                                print_deduct._validated_swap_log(entry, old_jid),
                                entry.get('pause_progress')),
                            # `progress` is set (5854-ish) only from a REAL job sample,
                            # so its presence tells us whether we ever measured this
                            # job's progress. Absent ⇒ replaced before any sample ⇒
                            # its usage is unmeasurable (route to a progress_unknown
                            # review, not a misleading 0g — the 1053 silent-loss bug).
                            'progress_sampled': 'progress' in entry,
                            # Hotfix 2026-11-11: the outgoing job's own start snapshot
                            # and swap log (pure reads, before they are popped below),
                            # so its review checks the heads against them.
                            'start_spools': print_deduct._validated_start_spools(entry, old_jid),
                            'swap_log': _swaps_at_end(entry, old_jid),
                            'began': _began_with(entry),
                            # Group 65.1 (1): FCC lost sight of it before the next job.
                            'lost_contact': _lost_contact_from(entry, cur),
                        }
                    entry.pop('progress', None)
                    entry.pop('filename', None)
                    # 22.3: drop the previous job's start-spool snapshot so the new
                    # job re-captures its OWN start mapping (the snapshot_job!=jid
                    # guard below would catch it anyway, but pop defensively so a
                    # replacement job can never inherit the old start spools).
                    entry.pop('start_spools', None)
                    entry.pop('snapshot_job', None)
                    entry.pop('start_at', None)
                    entry.pop('start_used', None)
                    entry.pop('still_at', None)
                    # 22.3(b): and its mid-print swap history — a replacement job must
                    # never inherit the old job's swap_log (it's keyed to snapshot_job).
                    entry.pop('swap_log', None)
                    # 22.3(b): and the pending runout-progress markers, so a replacement
                    # job can't inherit the prior job's frozen pause position / flag.
                    entry.pop('pause_progress', None)
                    entry.pop('saw_attention', None)
                    entry.pop('park_heads', None)
                    entry.pop('park_read', None)
                    entry.pop('paused_at', None)
                    # Group 65 fix review 4 (WY3 / WY6): a park FCC met the old job at is its own.
                    entry.pop('park_reads', None)
                    entry.pop('unseen_from', None)
                    entry.pop('met_at_park', None)
                    entry.pop('start_late', None)
                    for _k in _CHANGE_KEYS:             # Group 72: its changes and answers
                        entry.pop(_k, None)
                    unseen_was = met_was = late_was = None
                if job.get('filename'):
                    if not entry.get('filename'):
                        entry.pop('unseen_since', None)
                        entry.pop('start_unseen', None)
                        if unseen_start is not None:
                            entry['start_unseen'] = unseen_start
                    entry['filename'] = job['filename']
                if new_jid is not None:
                    entry['job_id'] = new_jid
                prog = job.get('progress')
                if isinstance(prog, (int, float)):
                    entry['progress'] = max(float(entry.get('progress', 0.0)), float(prog))
                    if entry['progress'] < _FIRST_SHARE:
                        entry['still_at'] = looked_at
                # 22.3: flag a once-per-job start-spool snapshot — ONLY on a true
                # PRINTING tick (a job first SEEN mid-pause/runout must not capture the
                # post-swap mapping as 'start'). The snapshot_job!=jid clause makes it
                # fire exactly once per job; the Spoolman read happens AFTER the lock.
                if (cur == 'PRINTING' and new_jid is not None
                        and entry.get('snapshot_job') != str(new_jid)):
                    need_snapshot = True
                    snap_jid = new_jid
                    if met_was:
                        # Group 65 fix review 4 (WY3): a print FCC first met at its park whose
                        # heads it couldn't read there: the start it takes now is after the
                        # prompt, so it says which charge may be wrong.
                        unread_park_job = new_jid
                # 22.3(b): a resume INTO printing from a pause/ATTENTION condition on
                # the SAME, already-snapshotted job → a mid-print spool swap MAY have
                # happened (M600 / Color-Change / runout, with an FCC eject/load at the
                # pause). Flag an off-lock snapshot to diff the mapping. Mutually
                # exclusive with the START snapshot above (that fires when snapshot_job
                # != jid; this requires ==), so it can't fire on the job's first
                # PRINTING tick nor after a job change (which popped snapshot_job).
                elif (cur == 'PRINTING' and new_jid is not None
                        and (prev_state in _PAUSED_CONDITION_STATES
                             # Group 65 fix review 3 (WX6): a filament loaded at the
                             # prompt shows BUSY before the resume; still that pause.
                             or (prev_state == 'BUSY' and (park_was is not None or paused_was is not None
                                                           or entry.get('saw_attention'))))
                        and entry.get('snapshot_job') == str(new_jid)):
                    need_swap_snapshot = True
                    swap_jid = new_jid
                    # The progress high-water at the resume ≈ where this segment ended
                    # (the print resumes from the pause point). Recorded as a COARSE HINT
                    # only — it can read slightly high (a PAUSED pause re-samples progress;
                    # an ATTENTION/M600 park doesn't) so the deferred per-segment math will
                    # take the authoritative cut from the gcode `;COLOR_CHANGE` byte
                    # boundary (parse_color_change_segments), not this %.
                    # 22.3(b) runout accuracy: PREFER the frozen pause progress (sampled
                    # during the ATTENTION park below — the M73 percent where the print
                    # stopped, which stays current because the print-time clock stops at
                    # an M600 or runout park) over the pre-runout PRINTING high-water,
                    # which lags by up to one poll (measured ~3 g off, 2026-07-02).
                    # `saw_attention` ⇒ this pause was a RUNOUT, so the split charges the
                    # run-out spool the path remnant.
                    swap_runout = bool(entry.get('saw_attention'))
                    if (int(entry.get('misses') or 0) >= _LOST_AFTER_MISSES
                            # Group 72: FCC was down at this stop, and the print is well past it.
                            or (hidden and float(entry.get('progress', 0.0))
                                > went_on_from['progress'] + _RESUME_SLACK)):
                        # Group 65 fix review (WT6): FCC sees the resume only after it lost
                        # sight of the print, and the progress just read is where the print
                        # got to since, not where the spool was changed: a run-out park FCC
                        # saw is cut at its frozen progress; with no such point no swap is
                        # recorded (FCC can't place it), and the end's Decision 1 holds the
                        # head as a set to split by hand.
                        park = entry.get('pause_progress')
                        if (swap_runout and park is not None
                                and float(entry.get('progress', 0.0)) <= float(park) + _RESUME_SLACK):
                            swap_progress = float(park)
                        else:
                            # Group 65 fix review 2 (WA5 / WA3): FCC sees the print again past
                            # the park, so it can't tell where (or how many times) a spool
                            # changed: no swap, the pause markers cleared, and the end's
                            # Decision 1 holds the head as a set.
                            need_swap_snapshot = False
                            swap_jid = None
                            entry.pop('pause_progress', None)
                            entry.pop('saw_attention', None)
                    else:
                        swap_progress = max(float(entry.get('progress', 0.0)),
                                            float(entry.get('pause_progress', 0.0)))
                    if need_swap_snapshot:
                        # Group 72: FCC can place this stop, so a spool scanned later came off there.
                        resumed = True
                        entry['last_pause'] = went_on_from
                        entry.pop('unseen_run', None)
                        _keep_weighed_stop(entry, went_on_from)
            if cur in _PAUSED_CONDITION_STATES and entry.get('filename'):
                # An ATTENTION park is noted below, in the branch that handles it.
                _note_stop(entry, (job or {}).get('progress'), looked_at)
            # Group 65.1 (1): FCC sees the print: any lost contact is over (a job change
            # took the outgoing job's facts above, before they went), once a job read
            # names the latched print (Group 65 review, OR6: a tick whose job read failed
            # ended the stretch, and a job change found a tick later had no lost contact
            # to say).
            if _confirms_latch(entry, job):
                # Group 72: with the job changed, what FCC missed was the last print's.
                _end_lost_stretch(entry, job, reached=reached_was, placed=resumed or bool(job_changed))
        # 22.3 (off-lock, like get_printer_job): capture the start-spool snapshot for
        # mid-print swap detection. Taken whatever `fcc_owns_completion_deduct` says
        # (Group 64.3 (2)): since the hotfix of 2026-11-11 the cancel and ambiguous
        # reviews read it too, to check the heads read when the print ended, and a
        # cancel FCC always owns; without it a cancel couldn't see a spool changed
        # during the print on an install that leaves completions to another tool.
        # _snapshot_active_spools is best-effort ({} on failure), so a blip leaves
        # start_spools unset and the completion degrades to today's auto-apply.
        if need_snapshot:
            read_began = time.time()
            with spoolman_api.one_spool_list_read() as spool_list:
                snap = print_deduct._snapshot_active_spools(printer_name, fb_url)
            with _PRINT_TRACKER_LOCK:
                e = _PRINT_TRACKER.get(printer_name)
                # Store only if (a) the read returned something — an empty {} means a
                # transient Spoolman blip (or a genuinely empty fleet), so DON'T flag
                # snapshot_job, leaving the once-per-job guard open to retry on the
                # next PRINTING tick rather than permanently disabling detection for
                # this job; and (b) the SAME job is still latched (a fast job change
                # during the off-lock read would otherwise mis-key the snapshot).
                if snap and e is not None and str(e.get('job_id')) == str(snap_jid):
                    e['start_spools'] = {str(k): v for k, v in snap.items()}
                    e['snapshot_job'] = str(snap_jid)
                    e['start_at'] = e.get('start_unseen') or time.time()         # Group 72
                    e['start_used'] = _start_used(
                        {p: (s, (spool_list.record(s) or {}).get('used_weight')) for p, s in snap.items()
                         if s is not None}, read_began)
            if unread_park_job is not None and str(unread_park_job) == str(snap_jid):
                # Group 65 fix review 4 (WY3): FCC met this print at its park and couldn't
                # read its heads there, so the start it takes is after the prompt: said once.
                try:
                    took = ", ".join(f"T{print_deduct._esc(p)} #{print_deduct._esc(s)}"
                                     for p, s in sorted((snap or {}).items(), key=lambda kv: str(kv[0]))
                                     if s is not None)
                    # Group 68's review (C6): the charging advice only while FCC charges.
                    advice = (" If a spool was changed at that prompt, the one it replaced is charged "
                              "nothing for this print: weigh it to true it up." if _downloads_on() else "")
                    state.add_log_entry(
                        f"⚠️ {print_deduct._esc(printer_name)}: FCC couldn't read which spools were on the heads "
                        f"while job {print_deduct._esc(snap_jid)} was parked, so it takes the spools on them now"
                        f"{f' ({took})' if took else ''} as the print's start.{advice}",
                        "WARNING", "ffaa00")
                except Exception:
                    pass
        # 22.3(b) (off-lock, like the start snapshot): a resume from a pause/ATTENTION
        # MAY mean the loaded spool was swapped. Snapshot the live mapping and diff it
        # against the mapping in effect for the segment just printed (start_spools +
        # any prior swaps) — each clean 1→1 sid change appends an ordered swap_log
        # event. Best-effort: an empty/failed snapshot just skips (retries next resume).
        # Taken whatever the flag says, as the start snapshot (64.3 (2)), with the same
        # same-job re-check. The read is off the lock, and since Group 72 this daemon isn't
        # the swap log's only writer: a move notes a change, and a person answers it, on a
        # request's own thread. So a head FCC changed since this read began is left to its
        # own question (the read may hold either of its spools: a move answered meanwhile
        # was read as a swap back) unless the read shows the spool that question is about;
        # a change it finds that still waits for its answer keeps the cut it was noted with;
        # and the park's read is taken with what FCC was told since (an answered change was
        # recorded a second time against it), but not for a spool scanned on before that read
        # with no answer yet: compared with that, this found no change.
        if need_swap_snapshot:
            read_began = time.time()
            with spoolman_api.one_spool_list_read() as spool_list:    # its records name the spools below
                snap = print_deduct._snapshot_active_spools(printer_name, fb_url)
            changed_line = None
            if snap:
                with _PRINT_TRACKER_LOCK:
                    e = _PRINT_TRACKER.get(printer_name)
                    if e is not None and str(e.get('job_id')) == str(swap_jid):
                        # Group 64.3 (4): against what fed the segment when it
                        # parked, where FCC read it (the park's read, this job's,
                        # taken off the latch at this resume's tick).
                        _park = _park_as_answered(e, park_was, moves_was)
                        _park_map = (print_deduct._park_mapping(_park)
                                     if isinstance(_park, dict)
                                     and str(_park.get('job_id')) == str(swap_jid) else None)
                        _read = {str(print_deduct._norm_pos(_p)): str(_s) for _p, _s in snap.items()}
                        _open = {str(c.get('position')): str(c.get('to_sid')) for c in e.get('pending_changes') or []}
                        _park_map = {_p: _s for _p, _s in (_park_map or {}).items() if _open.get(_p) != str(_s)}
                        _moved = {_p for _p in _changed_since(e, read_began) if _open.get(_p, '') != _read.get(_p)}
                        _added = print_deduct._record_swap_events(
                            e, {_p: _s for _p, _s in snap.items()
                                if str(print_deduct._norm_pos(_p)) not in _moved},
                            swap_progress, runout=swap_runout, before=_park_map,
                            at=paused_was,
                            # Group 65 fix review 4 (WY6): a park FCC met the print at.
                            **({"unseen_from": unseen_was} if unseen_was is not None else {}))
                        # Say what the diff actually found. A zero here is the
                        # interesting case: FCC looked and the Spoolman mapping
                        # was unchanged, which is what a purely physical roll
                        # swap — or a printer-side SpoolJoin that re-routes to
                        # another slot without any FCC eject/load — looks like.
                        # Previously the count was discarded and nothing was
                        # logged either way.
                        # Group 64.3 (4): in a person's words, true however the
                        # print then ends (a completion, a cancel's card, a review):
                        # never "the full footer will be billed", never raw dicts.
                        _at = f"~{(swap_progress or 0.0) * 100:.1f}%"
                        _new = _cut_as_noted(e, _added)
                        # Group 72: the changes noted at this pause already: those FCC was told
                        # about, and those that went unanswered (_keep_unanswered).
                        _noted = [ev for ev in (e.get('swap_log') or [])
                                  if ev.get('key') and float(ev.get('back_at') or 0) >= looked_at]
                        _new = [ev for ev in _noted if not ev.get('asked')] + _new
                        # One that went straight back on is no change (_record_answer).
                        _told = [ev for ev in _noted if ev.get('asked')
                                 and str(ev.get('from_sid')) != str(ev.get('to_sid'))]
                        if _new or _told:
                            _evs = _new or _told
                            _open = all(_can_still_settle(e, ev) for ev in _new)
                            _d = ", ".join(
                                f"T{ev.get('position')}: #{ev.get('from_sid')} → #{ev.get('to_sid')}"
                                for ev in _evs)
                            # Group 68's review (C6): no split promised while downloads are off.
                            _then = (". FCC records the change; print-file downloads are off on this "
                                     "FCC, so it charges nothing for this print." if not _downloads_on() else
                                     # Group 72: a change it can't place is never split.
                                     ". FCC can't tell where in the print it came off"
                                     f"{_so_its_review_asks(still_open=_open)}."
                                     if any(ev.get('unplaced') for ev in _new) else
                                     # ... and one nobody answered for is only filled in on the card.
                                     f": FCC splits its grams at the change{_so_its_review_asks(', and', _open)}.")
                            changed_line = (
                                f"🔁 {printer_name}: resumed job {swap_jid} at {_at}"
                                f"{', after a run-out,' if swap_runout else ''} with "
                                + (f"a spool changed ({_d}){_then}" if _new else
                                   f"the change FCC was told about ({_d})."),
                                {ev.get(_k) for ev in _evs for _k in ('from_sid', 'to_sid')})
                        elif _moved:
                            state.logger.info(
                                f"🔁 {printer_name}: resumed job {swap_jid} at {_at} while FCC changed "
                                f"T{', T'.join(sorted(_moved))}; that change's own question settles it.")
                        elif late_was is not None:
                            # Group 65 fix review 5 (WZ2 / AZ2): FCC met this print at its park and
                            # read its heads there only on a retry, so the spools it read may be
                            # ones changed at the prompt: no change found proves nothing.
                            _heads = ", ".join(
                                f"T{print_deduct._esc(_p)} #{print_deduct._esc(_s)}"
                                for _p, _s in sorted(snap.items(), key=lambda kv: str(kv[0]).zfill(4))
                                if _s is not None)
                            try:
                                _late = max(0, int(round(float(late_was) - float(paused_was))))
                                _after = f" {_late} s"
                            except (TypeError, ValueError):
                                _after = ""
                            _then = ("so if a spool was changed at that prompt before then, the one it "
                                     "replaced is charged nothing for this print: weigh it to true it up."
                                     if _downloads_on() else
                                     "so a spool changed at that prompt before then wasn't seen.")
                            state.add_log_entry(
                                f"⚠️ {print_deduct._esc(printer_name)}: resumed job {print_deduct._esc(swap_jid)} "
                                f"at {_at}. FCC read its heads{f' ({_heads})' if _heads else ''} only{_after} after "
                                f"it first saw the print parked, {_then}",
                                "WARNING", "ffaa00")
                        else:
                            _heads = ", ".join(
                                f"T{_p} #{_s}" if _s is not None else f"T{_p} no spool"
                                for _p, _s in sorted(snap.items(), key=lambda kv: str(kv[0]).zfill(4)))
                            state.add_log_entry(
                                f"🔁 {printer_name}: resumed job {swap_jid} at {_at} with the "
                                f"same spool on every head ({_heads}), so no change was "
                                f"recorded.", "INFO", "6cb2eb")
                        # Consume the pause markers so a SUBSEQUENT pause/swap in the
                        # same job starts from a clean slate (next runout re-samples).
                        e.pop('pause_progress', None)
                        e.pop('saw_attention', None)
            if changed_line:
                _say_changed(changed_line[0], changed_line[1], spool_list)
        if prev_job:
            # Surface the outgoing job as an ambiguous review (off-heartbeat,
            # idempotent via the (printer, job_id) ledger + review store) instead of
            # silently dropping it. Never auto-deducts. When we never measured the
            # outgoing job's progress (replaced before any sample), flag it
            # progress_unknown so the review is a non-destructive "weigh the spool"
            # prompt instead of a misleading 0g computed at 0% (the 1053 bug).
            progress_unknown = not prev_job.get('progress_sampled', False)
            if _downloads_on():     # else the 🔕 line says it (Group 68's review, X1)
                try:
                    changed = (f"print job changed ({print_deduct._esc(job_changed[0])}→"
                               f"{print_deduct._esc(job_changed[1])})")
                    if _queued_completion(printer_name, prev_job['job_id'], prev_job['filename']):
                        # Group 65 fix review 4 (fix review 3's known gap): FCC queued the outgoing
                        # print as finished, so nothing reviews it: the queue's line says so.
                        state.add_log_entry(f"ℹ️ {print_deduct._esc(printer_name)}: {changed}.", "INFO")
                    else:
                        detail = ("without measuring its progress — surfacing a review to weigh"
                                  if progress_unknown else
                                  "without a sampled end state — reviewing the previous job "
                                  "(couldn't confirm completed vs cancelled)")
                        state.add_log_entry(f"❓ {print_deduct._esc(printer_name)}: {changed} {detail}.", "INFO")
                except Exception:
                    pass
            _dispatch_ambiguous_edge(printer_name, prev_job['filename'],
                                     prev_job['job_id'], prev_job['progress'], fb_url,
                                     progress_unknown=progress_unknown,
                                     **_edge_kwargs(prev_job.get('start_spools'),
                                                    prev_job.get('swap_log'), "job_change",
                                                    lost_contact=prev_job.get('lost_contact'),
                                                    began=prev_job.get('began')))
        elif job_changed:
            # job_changed but nothing was latched to review (the previous job_id had
            # no PRINTING sample → no filename). Preserve the original INFO log.
            try:
                state.add_log_entry(
                    f"ℹ️ {printer_name}: print job changed ({job_changed[0]}→{job_changed[1]}) "
                    f"without a sampled end state; previous job not auto-deducted.", "INFO")
            except Exception:
                pass
        return

    # Non-in-progress state: detect a CANCEL, a (Phase-2) COMPLETION, or an
    # AMBIGUOUS-idle edge against the latched prev state.
    fire = None
    cancel_without_latch = False
    park_read_job = None         # Group 64.3 (4): the job whose first park's heads to read
    # 22.3(b) runout accuracy: an ATTENTION park (filament runout / M600) FREEZES the job
    # where it stopped, and /api/v1/job reports that frozen progress (the M73 percent: the
    # print-time clock stops at the park, so it stays current; an MMU error's ATTENTION
    # doesn't stop it, and after 5 minutes the printer reports its position in the file
    # instead, which FCC doesn't tell apart yet: Feature-Buglist.md's 🟠 on the printer's
    # progress, 2026-12-05 check). The in-progress block is SKIPPED for ATTENTION (it's
    # not an in-progress state), so sample the frozen progress HERE (network OUTSIDE the
    # lock) — the resume-edge swap event then cuts at the TRUE runout point instead of
    # the stale pre-runout PRINTING high-water (the ~3 g lag measured 2026-07-02).
    pause_progress = None
    pause_job = None
    # Group 65 fix review 3 (WX2): a latched print FCC lost sight of at a park that shows
    # BUSY now (a filament loaded at the prompt) reads its job too, so the stretch ends and
    # the park's read is kept when the job is still at that park.
    busy_at_park = False
    if cur == 'BUSY':
        _l = _latched(printer_name)
        busy_at_park = bool(_l and int(_l.get('misses') or 0) >= _LOST_AFTER_MISSES
                            and (_l.get('saw_attention') or isinstance(_l.get('park_heads'), dict)))
    if cur == 'ATTENTION' or busy_at_park:
        try:
            _pj = prusalink_api.get_printer_job(fb_url, printer_name)
            pause_job = _pj
            if cur == 'ATTENTION' and _pj and isinstance(_pj.get('progress'), (int, float)):
                pause_progress = float(_pj['progress'])
        except Exception:
            pause_progress = None
    # Group 65 review (RW7): an end FCC sees only after it lost sight of the latched print
    # may be another print's (FCC can't see a job change while it can't see the printer):
    # which job this end is is read off the lock, before the edge is decided.
    # A stopped screen isn't read: PrusaLink names no job after a stop, and a cancel opens a
    # review either way (Group 65 fix review, WT2: every cancel seen after lost contact
    # went to the ambiguous review).
    end_job = None
    if cur in _COMPLETE_TERMINAL_STATES:
        latch = _latched(printer_name)
        if latch and _lost_contact_from(latch, cur):
            try:
                end_job = prusalink_api.get_printer_job(fb_url, printer_name) or {}
            except Exception:
                end_job = {}
    # Group 65 fix review 4 (WY1 / WY7): a print FCC first meets at a park, with nothing
    # latched, is latched there (below), so its park's read takes its start.
    first_met = _first_met_at_park(printer_name, cur, pause_job)
    other_end = None
    park_change = None
    with _PRINT_TRACKER_LOCK:
        entry = _PRINT_TRACKER.get(printer_name)
        if entry:
            _put_down_weighed(entry)
        prev = entry.get('state') if entry else None
        # `prev_active` = the printer was mid-something (a job in flight), NOT
        # already idle/ready and NOT a clean terminal we already handled. This is
        # BROADER than _INPROGRESS_PRINT_STATES (the LATCH set) on purpose: a
        # filament runout / M600 parks the printer at ATTENTION, and a hard reset
        # / power-cycle can surface BUSY on the way back up — neither is
        # "in-progress" for latching, but a print that ENDS from them (ATTENTION→
        # IDLE on a hard reset, ATTENTION→STOPPED on a cancel-from-the-prompt) is
        # still a real edge that today would be silently dropped (2026-06-13,
        # Derek's live Core One at ATTENTION 91%). A resolved cancel/complete
        # resets the latch (clearing `filename`), and prev is guarded against
        # idle/terminal here, so neither a bare idle→idle nor a second terminal
        # tick can re-fire — and the latch branch only ever sets `filename` during
        # a real printing state, so pre-print heating (IDLE→BUSY→IDLE) never has a
        # filename to fire on.
        prev_active = (prev is not None
                       and prev not in _IDLE_READY_STATES
                       and prev not in _CANCEL_TERMINAL_STATES
                       and prev not in _COMPLETE_TERMINAL_STATES)
        # Cancel = active → STOPPED/ERROR (always owned by FCC).
        is_cancel_edge = prev_active and cur in _CANCEL_TERMINAL_STATES
        # Completion = active → FINISHED, but ONLY when the cutover flag is on
        # (else FilaBridge still owns completions → firing here double-deducts).
        # `_COMPLETE_TERMINAL_STATES` is deliberately SEPARATE from the cancel set
        # (which doubles as the fetch lock-gate). Short-circuit AND so the config
        # read happens only on an actual active→FINISHED transition.
        is_complete_edge = (prev_active and cur in _COMPLETE_TERMINAL_STATES
                            and _fcc_owns_completion_deduct())
        # Ambiguous = active → IDLE/READY WITHOUT our ever sampling the terminal
        # STOPPED or FINISHED (2026-06-13): a fast cancel→restart that slipped the
        # poll, a PRINTING→offline→IDLE power-cycle, or a hard reset out of the
        # ATTENTION filament-prompt (prev=ATTENTION/BUSY → IDLE). We can't tell
        # cancel from completion, so route it to the REVIEW pipeline flagged
        # "couldn't confirm" — NEVER auto-deduct. Fires regardless of the cutover
        # flag (it's a safe review, not a write; the proven prod signature
        # `{state:IDLE, job_id:693, progress:0.26}` was captured pre-cutover, and
        # visibility beats a silent drop). A clean completion FCC actually
        # observed (PRINTING→FINISHED→…) is NOT ambiguous (prev=FINISHED is a
        # handled terminal → prev_active False), so this can't spam reviews for
        # normal prints; only a genuinely-missed terminal triggers it.
        is_ambiguous_edge = prev_active and cur in _IDLE_READY_STATES
        if is_cancel_edge:
            edge_kind = 'cancel'
        elif is_complete_edge:
            edge_kind = 'complete'
        elif is_ambiguous_edge:
            edge_kind = 'ambiguous'
        else:
            edge_kind = None
        if (edge_kind == 'complete' and end_job is not None and entry
                and entry.get('filename') and not _confirms_latch(entry, end_job)):
            # Group 65 review (RW7): not the latched print's end, or FCC can't tell which
            # print this is: the latched print ended unseen, so it goes to the ❓ review
            # (never charged as this end), and the end is said below.
            other_end = end_job
            edge_kind = 'ambiguous'
        if edge_kind and entry and entry.get('filename'):
            fire = {
                'kind': edge_kind,
                'filename': entry.get('filename'),
                'job_id': entry.get('job_id', ''),
                # Group 64.2 (10): at least the frozen progress of a park it was in
                # and its last recorded swap's point (the print reached both; the
                # job samples' high-water can lag them by a poll).
                'progress': print_deduct._reached_at_least(
                    entry.get('progress', 0.0), entry.get('swap_log'),
                    entry.get('pause_progress')),
                # Whether we ever sampled a REAL progress for this job (entry sets
                # 'progress' only from a job sample). Absent ⇒ a latched-but-unsampled
                # job (e.g. caught at ATTENTION before any PRINTING tick) → route the
                # ambiguous edge to a non-destructive progress_unknown review instead
                # of computing a misleading 0% partial (22.4(6); mirrors the
                # job-changed path's progress_sampled check).
                'progress_sampled': 'progress' in entry,
                # 22.3: the print-start spool snapshot rides the fire dict to the
                # completion handler (the latch is reset right below, so the entry's
                # copy is gone). _validated_start_spools re-checks snapshot_job==job_id.
                'start_spools': entry.get('start_spools'),
                'snapshot_job': entry.get('snapshot_job'),
                'began': _began_with(entry),        # Group 72
                # 22.3(b): the ordered mid-print swap history rides along too (same
                # snapshot_job guard via _validated_swap_log).
                'swap_log': _swaps_at_end(entry, entry.get('job_id', '')),
                # Group 64.3 (4): an end with no printing since the printer first parked
                # at ATTENTION (a cancel from its prompt, after a filament loaded there
                # with the printer BUSY too, or a reset out of it) names the spools read
                # when it parked, this job's, never ones loaded at the prompt. A PRINTING
                # tick spends the read, so its being here says the print never resumed.
                # Group 72: with what FCC was told at the prompt since.
                'park_heads': (_park_as_answered(entry, entry.get('park_heads'))
                               if isinstance(entry.get('park_heads'), dict)
                               and str(entry['park_heads'].get('job_id')) == str(entry.get('job_id', ''))
                               else None),
                # Group 65.1 (1): an end FCC saw only after it lost sight of the print.
                'lost_contact': _lost_contact_from(entry, cur),
                # Group 65 fix review 6 (WU1): its park read landed only on a retry.
                'start_late': entry.get('start_late'),
            }
            # Reset the latch to the terminal state so the edge can't re-fire.
            _PRINT_TRACKER[printer_name] = {'state': cur}
        else:
            if is_cancel_edge:
                cancel_without_latch = True
            if first_met is not None and not (entry or {}).get('filename'):
                # Group 65 fix review 4 (WY1 / WY7): latched at its park; the park block
                # below reads its heads, and the read stands for its start (WX1).
                entry = _PRINT_TRACKER[printer_name] = _met_at_park(entry, first_met, pause_progress)
            if entry is not None:
                entry['state'] = cur
                # Group 65.1 (1): FCC sees the printer: its print is seen, any lost
                # contact over (an end after it would have fired above), once a job read
                # names the latched print (an ATTENTION park's own; Group 65 review, OR6).
                lost = int(entry.get('misses') or 0) >= _LOST_AFTER_MISSES
                ours = _confirms_latch(entry, pause_job)
                # Group 65 fix review (WT3): a park whose job read names another print, or
                # one FCC can't tie to the latched print after lost contact, is no park of
                # the latched print: its frozen progress, its line and its read stay off it.
                park_ok = not _names_other_job(entry, pause_job) and (ours or not lost)
                if cur == 'ATTENTION' and entry.get('filename') and _names_other_job(entry, pause_job):
                    # Group 65 fix review 2 (WA1): another print is parked here: a job change, as
                    # the in-progress branch takes one. The latched print opens its ❓ review
                    # (its own progress, and what FCC lost sight of), and the new print is
                    # latched, so its own end is its own.
                    park_change = {
                        'from': entry.get('job_id'), 'to': pause_job.get('job_id'),
                        'filename': entry.get('filename'), 'job_id': entry.get('job_id'),
                        'progress': print_deduct._reached_at_least(
                            entry.get('progress', 0.0), print_deduct._validated_swap_log(entry, entry.get('job_id')),
                            entry.get('pause_progress')),
                        'progress_sampled': 'progress' in entry,
                        'start_spools': print_deduct._validated_start_spools(entry, entry.get('job_id')),
                        'swap_log': _swaps_at_end(entry, entry.get('job_id')),
                        'began': _began_with(entry),
                        'lost_contact': _lost_contact_from(entry, cur),
                    }
                    entry = _PRINT_TRACKER[printer_name] = _met_at_park(entry, pause_job, None)
                    if pause_progress is not None:
                        # Group 65 fix review 3 (WX7): the park's frozen progress is a real
                        # sample of the new print, so an end from this prompt is measured there.
                        entry['progress'] = float(pause_progress)
                    park_ok = True
                parked = cur == 'ATTENTION' and bool(entry.get('filename')) and park_ok
                if parked:
                    _note_stop(entry, pause_progress, time.time())
                if not entry.get('filename') or ours:
                    # Group 65 fix review 5 (WZ1 / AZ1): a park tick whose job read named no print
                    # (it failed) can't say which print the printer is at: its bound stays.
                    _end_lost_stretch(entry, pause_job,
                                      keep_bound=cur in _PARK_STATES and not pause_job)
                # 22.3(b): during an ATTENTION runout park of a latched job, record the
                # frozen pause progress + that an ATTENTION was seen (so a swap on the
                # resume is treated as a RUNOUT). Keep the MAX across re-polls.
                if parked:
                    # Log the FIRST park only — this re-polls every 10s. Without
                    # this line, "the printer parked and we looked" and "the
                    # printer never left PRINTING" are indistinguishable after
                    # the fact in every log and every file, which is why the
                    # 2026-10-08 spool-join incident couldn't be diagnosed from
                    # prod's record. A multi-slot SpoolJoin runout may never
                    # park at all; this is how we find out.
                    if not entry.get('saw_attention'):
                        state.add_log_entry(
                            f"⏸️ {printer_name}: parked at ATTENTION during job "
                            f"{entry.get('job_id')} at ~{(pause_progress or 0.0) * 100:.1f}% "
                            f"— will check for a spool swap on resume.",
                            "INFO", "6cb2eb")
                    entry['saw_attention'] = True
                    if not entry.get('park_read'):
                        # Group 64.3 (4): one read of the heads per park (off the lock, below).
                        entry['park_read'] = True
                        park_read_job = entry.get('job_id')
                    if pause_progress is not None:
                        entry['pause_progress'] = max(
                            float(entry.get('pause_progress', 0.0)), pause_progress)
            else:
                _PRINT_TRACKER[printer_name] = {'state': cur}

    if park_read_job is not None:
        # Group 64.3 (4), off the tracker lock as the start snapshot is: the spools on
        # the heads when the print first parked, before anyone changes one at the
        # printer's prompt. An end with no printing since takes it as its end read; a
        # resume checks for a swap against it. A read that finds nothing keeps nothing.
        try:
            park = _capture_end_heads(printer_name, park_read_job, fb_url, heads_when="park")
        except Exception:
            park = None
        if park:
            park = dict(park, job_id=str(park_read_job), progress=pause_progress)
            with _PRINT_TRACKER_LOCK:
                e = _PRINT_TRACKER.get(printer_name)
                if (e is not None and e.get('state') == 'ATTENTION' and e.get('filename')
                        and str(e.get('job_id')) == str(park_read_job)):
                    e['park_heads'] = park
                    if e.get('snapshot_job') != str(park_read_job):
                        # Group 65 fix review 3 (WX1): a print FCC first met at this park (another
                        # print found here after it lost sight of the printer) has no start
                        # snapshot. Its spools read here, before any is changed at the prompt,
                        # stand in for one, as a print first seen printing is snapshotted at
                        # first sight: the resume then checks for a swap against them, and a
                        # spool loaded at the prompt is no longer charged the whole print.
                        first = print_deduct._park_mapping(park)
                        if first and any(v is not None for v in first.values()):
                            e['start_spools'] = dict(first)
                            e['snapshot_job'] = str(park_read_job)
                            e['start_at'] = e.get('start_unseen') or time.time()         # Group 72
                            e['start_used'] = _start_used(
                                {h.get('position'): (h.get('sid'), (h.get('used') or {}).get(str(h.get('sid'))))
                                 for h in park['heads'] if h.get('sid') is not None}, park.get('at_s'))
                            if int(e.get('park_reads') or 0) > 0:
                                # Group 65 fix review 5 (WZ2 / AZ2): a read that landed only on
                                # a retry may come after a spool was changed at the prompt: the
                                # resume says so when it finds no change (when it read them).
                                e['start_late'] = time.time()
                                # Fix review 6 (WU1): and a card built from it (a cancel or reset
                                # at that prompt) says when it was read, never "when the printer
                                # paused".
                                park['source'] = 'park_late'
        if not park:
            # Group 65 fix review 4 (WY3): a read that kept nothing (a Spoolman blip), of a
            # print FCC has no start snapshot for (one it first met at this park): read again
            # at the next tick at the prompt, so its start isn't taken after the prompt. Five
            # reads a park at most: a Spoolman that stays down mustn't hold up the watcher.
            with _PRINT_TRACKER_LOCK:
                e = _PRINT_TRACKER.get(printer_name)
                if (e is not None and e.get('filename') and str(e.get('job_id')) == str(park_read_job)
                        and e.get('snapshot_job') != str(park_read_job)):
                    tries = int(e.get('park_reads') or 0) + 1
                    e['park_reads'] = tries
                    if tries < _PARK_READ_TRIES:
                        e.pop('park_read', None)
    if cancel_without_latch:
        state.add_log_entry(
            f"🛑 Cancel detected on {printer_name}, but no active job was latched "
            f"(print too short to sample between heartbeats) — no partial deduct.",
            "INFO")
    if park_change is not None:
        if _downloads_on():     # else the 🔕 line says it (Group 68's review, X1)
            try:
                # Group 65 fix review 3 (AX4): "after losing sight of the printer" only when it did.
                # Fix review 4 (WY8): after a restart, said as one (FCC itself was down).
                lc = park_change.get('lost_contact') or {}
                found = ("" if not lc else " FCC found after it restarted" if lc.get('why') == 'restart'
                         else " FCC found after losing sight of the printer")
                changed = (f"print job changed ({print_deduct._esc(park_change['from'])}→"
                           f"{print_deduct._esc(park_change['to'])}) at a park{found}")
                if _queued_completion(printer_name, park_change['job_id'], park_change['filename']):
                    # Fix review 4 (fix review 3's known gap): FCC queued the outgoing print as
                    # finished, so nothing reviews it: the queue's line says so.
                    state.add_log_entry(f"ℹ️ {print_deduct._esc(printer_name)}: {changed}.", "INFO")
                else:
                    state.add_log_entry(
                        f"❓ {print_deduct._esc(printer_name)}: {changed} — "
                        f"reviewing the previous job (couldn't confirm completed vs cancelled).", "INFO")
            except Exception:
                pass
        _dispatch_ambiguous_edge(printer_name, park_change['filename'], park_change['job_id'],
                                 park_change['progress'], fb_url,
                                 progress_unknown=not park_change.get('progress_sampled', False),
                                 **_edge_kwargs(park_change.get('start_spools'), park_change.get('swap_log'),
                                                "job_change", lost_contact=park_change.get('lost_contact'),
                                                began=park_change.get('began')))
    if fire and other_end is not None:
        _say_other_end(printer_name, fire, other_end, cur)
    if fire:
        if fire['kind'] == 'complete':
            # Group 65 fix review 3 (RX2): a finish FCC saw only after it lost sight of the
            # print reads its heads when FCC saw the printer again, and holds a spool FCC
            # weighed while it couldn't see the print.
            lost = fire.get('lost_contact')
            _dispatch_completion_edge(
                printer_name, fire['filename'], fire['job_id'], fb_url,
                start_spools=print_deduct._validated_start_spools(fire, fire['job_id']),
                swap_log=print_deduct._validated_swap_log(fire, fire['job_id']),
                **_edge_kwargs(began=fire.get('began')),
                **({"lost_contact": lost, "heads_when": "back"} if lost else {}))
        else:
            # Hotfix 2026-11-11: the cancel and ambiguous reviews check the heads
            # read when the print ended against its start snapshot and swap log.
            snapshot = _edge_kwargs(print_deduct._validated_start_spools(fire, fire['job_id']),
                                    print_deduct._validated_swap_log(fire, fire['job_id']),
                                    began=fire.get('began'))
            if fire.get('park_heads') and not fire.get('lost_contact'):
                # Group 65 review (OR5): across a stretch FCC couldn't see the printer, it
                # can't tell whether the print resumed from the park (with that spool or
                # another), so the heads are read when FCC saw the printer again, and
                # Decision 1 compares them with the start snapshot.
                snapshot["park_heads"] = fire['park_heads']
                if fire.get('start_late') is not None and _downloads_on():
                    # Group 65 fix review 6 (WU1): the park's read landed only on a retry, maybe
                    # after a spool was changed at the prompt: said, as a resume says it. Not
                    # while downloads are off (Group 68's review, C6): no card is opened.
                    try:
                        _heads = ", ".join(
                            f"T{print_deduct._esc(h.get('position'))} #{print_deduct._esc(h.get('sid'))}"
                            for h in (fire['park_heads'].get('heads') or [])
                            if isinstance(h, dict) and h.get('sid') is not None)
                        state.add_log_entry(
                            f"⚠️ {print_deduct._esc(printer_name)}: FCC read job "
                            f"{print_deduct._esc(fire['job_id'])}'s heads at its park"
                            f"{f' ({_heads})' if _heads else ''} only after it first saw the print parked, "
                            f"so if a spool was changed at that prompt before then, its 🛑 card names the new "
                            f"spool for the part the old one printed: pick the spool that printed it.",
                            "WARNING", "ffaa00")
                    except Exception:
                        pass
            if fire.get('lost_contact'):
                # Group 65.1 (1): the heads are read when FCC saw the printer again.
                snapshot["lost_contact"] = fire['lost_contact']
                snapshot["heads_when"] = "back"
            if fire['kind'] == 'ambiguous':
                _dispatch_ambiguous_edge(
                    printer_name, fire['filename'], fire['job_id'], fire['progress'],
                    fb_url, progress_unknown=not fire.get('progress_sampled', False),
                    unmeasured_reason="unsampled", **snapshot)
            else:
                _dispatch_cancel_edge(printer_name, fire['filename'], fire['job_id'],
                                      fire['progress'], fb_url, **snapshot)


# ---------------------------------------------------------------------------
# Group 72: a spool changed on a toolhead while its printer prints. FCC asks right after
# the move what the change means for the print (Derek, 2026-12-27: "so the deduct can run
# with no review afterwards"), and keeps the answer on the latch:
#   came_off     the old spool came off there: a swap event, as a resume records one,
#                marked `asked`;
#   out_of_date  FCC's record was wrong: the new spool replaces the old one in the start
#                snapshot, or in the head's last swap;
#   not_sure     nothing: the print's review asks, as it did before.
# So an answer rides everywhere swap_log and start_spools go: the end edge, the fetch queue,
# a restart, a card. A head may change again while its last change still waits for an answer:
#   - a wrong scan put right (no stop since, and within _AT_ONCE_S): the spool in between never
#     printed. The new change stands for both (`instead_of`): one question, from the spool the
#     print had to the one on the head now;
#   - after a stop, or later than that (the next stop's label may be read before FCC sees it
#     stand), the older one is a swap event too, with no mark (_keep_unanswered), so the review
#     asks and FCC's record of the head goes on. Without it the next question named a spool
#     that had come off long before, and a head that got its first spool back was charged to it
#     whole.
# The latch's own keys for it (_CHANGE_KEYS) go with the print:
#   pending_changes  the changes with no answer yet (`said` once somebody said not sure),
#                    at most one a head;
#   print_answers    {key: the head's record before and after its answer}, for Undo;
#   head_changed     {position: when FCC last moved a spool onto it, or took back an answer
#                    about it}: a heads read begun before that may hold either spool;
#   stop_moves       {position: the spools FCC itself moved onto it since the print stopped, or
#                    took off again then, as an Undo of a move it was told about}: one the
#                    park's read names has fed none of the print. A look that finds it printing, or
#                    stopped after a silence it may have printed in, drops them;
#   answered_heads   {position: the spool an answer or a kept change put on it, and when (and for
#                    an "out_of_date" one `if_weighed`, its swap should it be weighed later)}: the
#                    park's read stays as it was read, and each use of it applies these;
#   last_pause       the pause the print last resumed from: a spool can't come off a moving
#                    head, so one scanned after the resume came off there;
#   unseen_run       FCC lost sight of the print since that pause: no cut to place.
#   weighed_stops    the stops FCC weighed one of the print's spools at ({progress, at, back_at}): the
#                    scale counted what it had printed by then, which the end puts down (_swaps_at_end);
#   loaded           {position: {sid: {used, at}}}: each spool FCC put on a head that had none as the
#                    print began, and what it had used then, the first time: a weight typed since shows.
# `start_at`, when the print began as far as FCC can tell (its start snapshot's time, or
# `start_unseen`, when FCC last saw the printer before a print it first saw some time after it
# began: its card always asks), stands beside it on every print: a spool weighed after that,
# while FCC had it on a head, may have been off it by then. And
# `start_used`, {position: {sid, used, at}}: what each head's spool had used then, so a weight
# changed while it was on the head shows (a change's own `to_used` says it for the new one). And
# `still_at`, FCC's last look at it before it had printed its first share (_FIRST_SHARE): a spool
# weighed before that, or whose reading was typed in while the printer heated, counted nothing of it.
# Requests write these on threads of their own, so swap_log, start_spools and
# pending_changes are replaced, never changed in place (a save or an edge may hold the old
# one), and every change is under _PRINT_TRACKER_LOCK.
# ---------------------------------------------------------------------------
_ENDED_STATES = _CANCEL_TERMINAL_STATES | _COMPLETE_TERMINAL_STATES | _IDLE_READY_STATES
_CHANGE_KEYS = ('pending_changes', 'print_answers', 'head_changed', 'stop_moves', 'answered_heads', 'last_pause',
                'unseen_run', 'weighed_stops', 'loaded')
_CHANGE_ANSWERS = ('came_off', 'out_of_date', 'not_sure')
# What of a change is its scan's own: the rest is the stop it was made at.
_SCAN_KEYS = ('key', 'to_sid', 'spools', 'to_used', 'noted_at', 'said', 'instead_of')
# A restart that kept FCC from looking for longer than this hid what the print did meanwhile.
_UNSEEN_GAP_S = 120
# How far a print is once it has printed something: a printer's figure goes by whole percents.
_FIRST_SHARE = 0.01
# Within this, a scan is part of what happened just before it, or comes after: a wrong one is put
# right, a spool scanned after the print went on came off at the stop it went on from, and a label
# read as it prints is for the stop it comes to.
_AT_ONCE_S = 300
_LATCH_SAVE_LOCK = threading.Lock()
_LATCH_RECOVERING = False      # a restart still reads the latch file (_recover_print_tracker_on_start)


def _save_latch():
    """Write the latch file from the latch as it is now. The tick and an answer both save;
    the copy and its write are under one lock, so an older copy never lands over a newer one
    (an answer saved between the tick's copy and its write was lost to a restart). Not while
    a restart still brings the printers back one by one: the file holds the rest."""
    with _LATCH_SAVE_LOCK:
        if _LATCH_RECOVERING:
            return
        with _PRINT_TRACKER_LOCK:
            snapshot = copy.deepcopy(_PRINT_TRACKER)
        print_tracker_store.save(snapshot)


def _running_print(entry, job_id=None):
    """(job id, start spools) of the print a latch entry holds while it runs, else None: no
    print, one that ended, none FCC has a start snapshot of, or another than `job_id`."""
    if not entry or not entry.get('filename') or entry.get('job_id') in (None, '', '0', 0):
        return None
    if str(entry.get('state') or '').upper() in _ENDED_STATES:
        return None
    if job_id is not None and str(entry.get('job_id')) != str(job_id):
        return None
    start = print_deduct._validated_start_spools(entry, entry.get('job_id'))
    return (entry['job_id'], start) if isinstance(start, dict) and start else None


def _head_events(events, pos):
    return print_deduct._swaps_by_position(events).get(pos) or []


def _start_used(spools, at):
    """`start_used` from {position: (its spool, what it had used)}, read at `at`."""
    return {str(print_deduct._norm_pos(p)): {'sid': sid, 'used': float(used), 'at': at}
            for p, (sid, used) in spools.items() if used is not None and at is not None}


def _began_with(entry):
    """For the end of a print: when it began, as far as a weighing is concerned (`still_at`), and
    what each head's spool had used then ({at, used: `start_used`, `loaded`}), so a weight that
    changed on a head since is found; and `over`, now: a weighing from here on came after the
    print, whether FCC can read its heads or not. None for one FCC has no start of."""
    if entry.get('start_at') is None:
        return None
    at = entry['start_at'] if 'start_unseen' in entry else entry.get('still_at', entry['start_at'])
    return {'at': at, 'used': dict(entry.get('start_used') or {}), 'loaded': dict(entry.get('loaded') or {}),
            'over': time.time()}


def _weighed_at(stop, sid):
    """FCC's weighing of `sid` while the print stood at `stop`, or None."""
    stamp = weigh_stamps.weighed_after(sid, stop['at'])
    return stamp if stamp and (stop.get('back_at') is None
                               or float(stamp['at']) <= float(stop['back_at'])) else None


def _keep_weighed_stop(entry, stop):
    """The print goes on from `stop` (_pause_resumed_from): kept when FCC weighed one of its
    spools there."""
    sids = {str(s) for s in (entry.get('start_spools') or {}).values()}
    sids.update(str(ev.get(k)) for ev in (entry.get('swap_log') or []) + (entry.get('pending_changes') or [])
                for k in ('from_sid', 'to_sid'))
    if any(_weighed_at(stop, sid) for sid in sids if sid.isdigit()):
        entry['weighed_stops'] = [s for s in entry.get('weighed_stops') or [] if s['at'] != stop['at']] + [
            {k: stop[k] for k in ('progress', 'at', 'back_at')}]


def _swaps_at_end(entry, job_id, down=False):
    """The print's swaps for its end (print_deduct._validated_swap_log), and with them each spool
    FCC weighed at a stop it stayed on its head through, put down as off there and straight back
    on: the scale counted what it had printed by then, so only the rest is charged, or filled in
    on a card. It was charged the whole print on top. Put down here and not as it happens: which
    spool a head had is only settled by the last answer about it. A spool weighed at any other
    moment, FCC can't place (print_deduct._weighed_midway). `down`: FCC was down since its last
    look. Never raises."""
    log = print_deduct._validated_swap_log(entry, job_id)
    try:
        stops = list(entry.get('weighed_stops') or [])
        if entry.get('paused_at') is not None:
            # It stood when FCC last saw it. FCC can't tell what it did since it lost sight of it.
            lost = down or int(entry.get('misses') or 0) >= _LOST_AFTER_MISSES
            stops.append({'at': float(entry['paused_at']), 'back_at': entry.get('seen_at') if lost else None,
                          'progress': max(float(entry.get('progress') or 0.0),
                                          float(entry.get('pause_progress') or 0.0))})
        more = _weighed_on_their_heads(log or [], print_deduct._validated_start_spools(entry, job_id), stops)
        return _in_print_order((log or []) + more) if more else log
    except Exception as e:
        state.logger.warning(f"🔁 couldn't look for spools weighed at a stop of job {job_id} ({e}); its end goes on "
                             f"without them.")
        return log


def _weighed_on_their_heads(log, start_spools, stops):
    """The swaps _swaps_at_end adds to `log`: one for each spool FCC weighed at one of `stops`, on
    a head it was on before that stop and still is after it. `noticed`: nobody was asked."""
    swaps, start, more = print_deduct._swaps_by_position(log), print_deduct._start_map(start_spools), []
    for pos in sorted(set(start) | set(swaps), key=print_deduct._pos_order):
        events = swaps.get(pos) or []
        for on, off in zip([None] + events, events + [None]):
            sid = on.get('to_sid') if on else start.get(pos)
            if (sid is None or off is not None and (off.get('at') is None or str(off.get('from_sid')) != str(sid))
                    or print_deduct._loose(sid, pos, on, off, log, start_spools)):
                continue        # FCC can't say it was on that head all along
            went_on = print_deduct._went_on_at(on)
            for stop in stops:
                stamp = _weighed_at(stop, sid)
                if (stamp and (went_on is None or went_on <= stop['at'])
                        and (off is None or float(off['at']) > stop['at'])):
                    more.append({'seq': len(log) + len(more), 'position': pos, 'progress': stop['progress'],
                                 'from_sid': sid, 'to_sid': sid, 'runout': False, 'at': stop['at'],
                                 'back_at': stamp['at'] if stop.get('back_at') is None else stop['back_at'],
                                 # From here on it had used what the scale said (print_deduct._cant_place).
                                 'to_used_at': stop['at'], 'for_weighing': True, 'noticed': True,
                                 'asked': 'came_off', 'asked_at': stamp['at'],
                                 'key': f"weighed-{sid}-{stop['at']:.0f}"})
    return more


def _used_when_on(entry, change):
    """What the spool a change took off had used when it went on that head, and when FCC read
    it: at the change before it there, else at the print's start; {} when FCC has neither."""
    captured = _captured_change(entry, change)
    before = [ev for ev in _head_events(entry.get('swap_log'), change['position']) if ev is not captured]
    if before:
        sid, used, at = (before[-1].get(k) for k in ('to_sid', 'to_used', 'to_used_at'))
    else:
        first = (entry.get('start_used') or {}).get(str(change['position'])) or {}
        sid, used, at = (first.get(k) for k in ('sid', 'used', 'at'))
    return {'on_used': used, 'on_used_at': at} if str(sid) == str(change['from_sid']) and used is not None else {}


def _fed_by(entry, pos):
    """The spool FCC has down for this print on that head now."""
    return print_deduct._start_mapping(entry.get('start_spools'), entry.get('swap_log')).get(pos)


def _open_change(entry, pos):
    """The change of that head that still waits for its answer, or None."""
    return next((c for c in entry.get('pending_changes') or [] if c.get('position') == pos), None)


def _touch_head(entry, pos, now, sid=None):
    """FCC changed what is on a head (`sid`: the spool it moved there, or an Undo took off again), or took
    back what it was told about it: a read of the heads that began before now can't be trusted there. An answer
    touches none: a move on its way while another page answered the question before it was
    dropped, never asked about."""
    entry['head_changed'] = dict(entry.get('head_changed') or {}, **{str(pos): now})
    if sid is not None:
        moves = entry.get('stop_moves') or {}
        entry['stop_moves'] = dict(moves, **{str(pos): sorted({*(moves.get(str(pos)) or ()), str(sid)})})


def _changed_since(entry, when):
    """The positions (as words) FCC changed at or after `when`."""
    return {p for p, at in (entry.get('head_changed') or {}).items() if float(at) >= when}


def _park_as_answered(entry, park, moves=None):
    """The park's read of the heads with what FCC knows better. An answer at the prompt names the
    spool on that head now. And a spool FCC itself moved on at that very stop (`moves`: the
    `stop_moves` a resume took off the latch) is in a read made after it, though it has printed
    nothing, and a read made between finds the head empty: there FCC's record says what fed the
    print, unless it holds no spool for that head. (A wrong scan put right after the read was
    recorded as a change, and the print got a card.)"""
    answered, moves = entry.get('answered_heads') or {}, moves or entry.get('stop_moves') or {}
    if not (answered or moves) or not isinstance(park, dict) or not isinstance(park.get('heads'), list):
        return park
    record, heads = print_deduct._start_mapping(entry.get('start_spools'), entry.get('swap_log')), []
    # With its question still open, a spool has fed the print since the stop it went on at, for all FCC knows.
    record.update({c['position']: c['to_sid'] for c in entry.get('pending_changes') or []
                   if c.get('back_at') is not None})
    for head in park['heads']:
        if isinstance(head, dict):
            pos = print_deduct._norm_pos(head.get('position'))
            told, fed, moved = answered.get(str(pos)), record.get(pos), moves.get(str(pos))
            if told and (park.get('at_s') is None or float(told['at']) >= float(park['at_s'])):
                head = dict(head, sid=told['sid'], sids=[told['sid']],
                            used={} if told.get('used') is None else {str(told['sid']): told['used']})
            elif fed is not None and moved and all(str(s) in moved for s in print_deduct._head_sids(head)):
                head = dict(head, sid=fed, sids=[fed], used={})
        heads.append(head)
    return dict(park, heads=heads)


def _last_stood(entry, job, now):
    """When FCC last saw the print that it finds printing on now (`job`, this look's read), if the
    printer hasn't answered since for more than a few looks, else None. It may have gone on any time
    since then, and stopped again, so a spool weighed in between may have printed before that. Not
    when it still says what it did at the stop: it has only just gone on."""
    seen = entry.get('seen_at')
    if not entry.get('misses') or seen is None or now - float(seen) <= _UNSEEN_GAP_S:
        return None
    stop = max(float(entry.get('progress') or 0.0), float(entry.get('pause_progress') or 0.0))
    reached = job.get('progress') if _confirms_latch(entry, job) else None
    return None if reached is not None and float(reached) <= stop + _RESUME_SLACK else float(seen)


def _pause_resumed_from(progress, at, back_at, runout, park, unseen_from):
    """`last_pause`: where and when the print stopped, when it went on, whether it ran out,
    and what the spools read at that park had used."""
    pause = {'progress': float(progress), 'at': at if at is not None else back_at, 'back_at': back_at,
             'runout': bool(runout)}
    used = {}
    for head in (park or {}).get('heads') or []:
        used.update((head.get('used') or {}) if isinstance(head, dict) else {})
    if used:
        pause.update(used=used, used_at=park.get('at_s'))
    if unseen_from is not None:
        pause['unseen_from'] = unseen_from
    return pause


def _note_stop(entry, progress, now):
    """FCC sees the print stand, the printer saying `progress` (None: it didn't). `paused_at` is
    when it stopped, its first such look (Group 64 full review, OR2 / SP2): a swap at this pause
    ends the share of the spool it takes off, and a spool weighed at the printer's prompt was
    weighed after its share ended. A PRINTING look spends it.
    A stop's figure never moves (`stop_progress`), so a higher one after looks the printer didn't
    answer, or with FCC down, is another stop: the print went on and stopped again unseen, some
    time since FCC last looked (`unseen_from`). FCC took the two for one, and a spool weighed at
    the first and put back read as weighed after it came off at the second."""
    stood, seen = entry.get('stop_progress'), entry.get('seen_at')
    unseen = seen is not None and now - float(seen) > _UNSEEN_GAP_S
    if (stood is not None and progress is not None and float(progress) > float(stood) + 1e-6
            and (entry.get('misses') or unseen) and entry.pop('paused_at', None) is not None):
        _note_back_printing(entry, seen if seen is not None else now)
        for k in ('park_heads', 'park_read', 'park_reads', 'stop_moves'):
            entry.pop(k, None)              # the first stop's: the heads are read afresh
        if seen is not None:
            entry['unseen_from'] = float(seen)
    if 'paused_at' not in entry:
        # What a resume left is an older stop's: its figure, till a look reads this one's, and a
        # run-out's marks (its job or heads read failed), which made this one a run-out too.
        for k in ('stop_progress', 'saw_attention', 'pause_progress') + (('stop_moves',) if unseen else ()):
            entry.pop(k, None)
        entry['paused_at'] = now
    if progress is not None:
        if 'stop_progress' not in entry and not entry.get('misses') and not _down_at_this_stop(entry):
            # The first look to read this stop's figure: what was noted at it before took an older one.
            _while_it_stands(entry, lambda c: dict(c, progress=max(float(c['progress']), float(progress))))
        entry['stop_progress'] = float(progress)


def _began_unseen(entry, now):
    """When FCC last saw the printer, if that was more than a few looks ago, else None: a print
    it finds there now may have begun, and stopped, any time since (`start_unseen`)."""
    since = next((entry[k] for k in ('seen_at', 'lost_at', 'unseen_since') if entry.get(k) is not None), None)
    return float(since) if since is not None and now - float(since) > _UNSEEN_GAP_S else None


def _down_at_this_stop(entry):
    """FCC was down while the print stood where the latch has it, and hasn't seen it stand
    since: it may have gone on and stopped again, so this may not be its last stop."""
    gap = entry.get('unseen_run')
    return bool(gap) and float(entry.get('seen_at') or 0) < float(gap['back_at'])


def _note_unseen_run(entry, reached=None):
    """FCC couldn't see the print for a while (where and when it last did): a spool may have
    been changed at a pause it didn't see."""
    entry['unseen_run'] = {'progress': float((entry.get('progress') if reached is None else reached) or 0.0),
                           'seen_at': entry.get('seen_at'), 'back_at': time.time()}
    entry.pop('last_pause', None)


def _while_it_stands(entry, update):
    """Puts `update(change)` in the place of each change noted since the print last stopped, wherever
    the latch has one: answered or not, held back by an answer (`if_weighed`), or kept for an Undo."""
    def told(x):
        if isinstance(x, list):
            return [told(v) for v in x]
        if not isinstance(x, dict):
            return x
        x = {k: told(v) for k, v in x.items()}
        return update(x) if x.get('key') and 'progress' in x and x.get('back_at') is None else x
    for k in ('swap_log', 'pending_changes', 'answered_heads', 'print_answers'):
        if entry.get(k):
            entry[k] = told(entry[k])


def _note_back_printing(entry, now, stop=None, stood=None):
    """The print goes on (from `stop`, a _pause_resumed_from, when FCC saw one): the changes
    noted while it stood get the moment it did, answered or not, and `stood_at`, when FCC last saw
    it stand, if it can't tell when it did (`stood`, _last_stood). One noted before the monitor had
    looked at that stop was cut at its last look, and takes the stop's own figure."""
    def went_on(change):
        early = stop is not None and float(change['at']) < float(stop['at'])
        return dict(change, back_at=now, **({'progress': max(float(change['progress']), stop['progress'])}
                                            if early else {}),
                    **({} if stood is None else {'stood_at': max(stood, float(change['at']))}))
    _while_it_stands(entry, went_on)


def _stopped_since(entry, change, state_now):
    """Whether the print has stopped since the stop (or the moment) a change was noted at, as
    far as FCC can tell. If it hasn't, the head holds what it held then: a spool can't come
    off a moving one."""
    if int(entry.get('misses') or 0) >= _LOST_AFTER_MISSES:
        return True
    since = change.get('back_at') if change.get('where') == 'pause' else change.get('noted_at')
    if since is None:
        return False            # it still stands there
    if 'PRINTING' != (state_now or str(entry.get('state') or '').upper()) or entry.get('state') != 'PRINTING':
        return True
    return any(float((entry.get(k) or {}).get('back_at') or 0) > float(since) for k in ('last_pause', 'unseen_run'))


def _may_have_printed(change, now):
    """Whether the spool a change put on its head may have printed: the print has run with it for a
    while. The old spool's label may be read early then, for the next stop, and that is no wrong scan
    put right: forgotten as one, the spool in between was charged nothing, and its grams went to the
    other with no card. One scanned as the print ran, with no stop it could have gone on at, too: it
    may have been on there before FCC was told."""
    since = change.get('back_at') if change['where'] == 'pause' else change['noted_at']
    return since is not None and now - float(since) > _AT_ONCE_S


def _of_that_stop(change):
    """Whether a change is of the stop it was noted about, whatever came since: one noted there, or just
    after the print went on from it."""
    return change['where'] == 'pause' or (change['where'] == 'last_pause' and float(change['noted_at'])
                                          - float(change['back_at']) <= _AT_ONCE_S)


def _stop_since(entry, change, captured=None, here=None):
    """The stop the print came to after a change scanned as it ran ({progress, at, runout, back_at}):
    the one a resume recorded it at (`captured`), the one it stands at (`here`, a _change_cut, when
    the monitor hasn't looked at it yet), or the last it went on from; else None."""
    noted = float(change['noted_at'])
    if _of_that_stop(change):
        return None
    if entry.get('paused_at') is not None:
        here = {'progress': max(float(entry.get(k) or 0.0) for k in ('progress', 'pause_progress')),
                'at': entry['paused_at'], 'runout': bool(entry.get('saw_attention'))}
    return next((stop for stop in (captured, here, entry.get('last_pause'))
                 if stop and stop.get('at') is not None and float(stop['at']) > noted), None)


def _say_changed(text, sids, spool_list):
    """The resume's line about a spool changed at the pause, each spool with its swatch and
    name: from the spool list the resume just read (`spool_list`), a spool that isn't in it
    (one zeroed and archived at the pause) read on its own. No list read, no names: the
    numbers stand alone."""
    spools = {}
    if spool_list.reads and not spool_list.why:
        for sid in sids:
            spools[str(sid)] = spoolman_api.spool_ref(spool_list.record(sid) or spoolman_api.get_spool(sid))
    named = any(ref for ref in spools.values())
    state.add_log_entry(state.name_spools(text, spools), "INFO", None if named else "6cb2eb")


def _at_that_stop(ev, pause):
    """Whether a recorded swap was made at a stop of the print, or since: its old spool came
    off then, or the print went on then with the new one."""
    return max(float(ev.get('at') or 0), float(ev.get('back_at') or 0)) >= float(pause['at'])


def _change_cut(entry, pos, state_now, now, change=None):
    """Where in the print a spool just changed on head `pos` came off, as FCC can tell:
    {where, progress, at (when its share ended), back_at (when the print went on, None while
    it waits), runout, lost, unseen_from}. `where`:
      pause       the printer stands at a pause;
      last_pause  it prints on after one, and nothing was recorded on that head there: a
                  spool can't come off a moving head, so it came off then (the print is
                  often resumed first and the spool scanned after);
      printing    it prints, and FCC saw no such pause: where the print is now.
    `lost`: FCC can't see the printer, or lost sight of it since the last look or pause it can
    place it by, so the figure is only where it last saw the print ({progress, seen_at, back_at}).
    `change` ({position, from_sid, to_sid}) is the one being cut: a resume may just have
    recorded it, and that is no other change at that pause."""
    latched = str(entry.get('state') or '').upper()
    reached = float(entry.get('progress') or 0.0)
    parked = max(reached, float(entry.get('pause_progress') or 0.0))
    out_of_sight = {'progress': parked, 'seen_at': entry.get('seen_at'), 'back_at': now if state_now else None}
    lost = None
    if int(entry.get('misses') or 0) >= _LOST_AFTER_MISSES or _down_at_this_stop(entry):
        lost = out_of_sight
    cut = {'where': 'printing', 'progress': reached, 'at': now, 'back_at': now, 'runout': False}
    if latched in _PARK_STATES:
        # At the latch's own pause; a printer that went on since this last look, too.
        cut.update(where='pause', progress=parked, back_at=None,
                   runout=bool(entry.get('saw_attention')) and entry.get('paused_at') is not None)
        if entry.get('paused_at') is not None:
            cut['at'] = float(entry['paused_at'])
        cut['unseen_from'] = entry.get('unseen_from')
    elif state_now and state_now != 'PRINTING':
        # It stopped since the monitor last looked, seconds ago.
        cut.update(where='pause', back_at=None, runout=state_now == 'ATTENTION')
    elif lost is None:
        pause = entry.get('last_pause')
        if pause:
            mine = _captured_change(entry, change) if change else None
            # A weighing's own mark (a spool to itself) took nothing off the head.
            there = [ev for ev in _head_events(entry.get('swap_log'), pos)
                     if ev is not mine and not print_deduct._same_spool(ev) and _at_that_stop(ev, pause)]
            if not there and not state_now:
                # It doesn't answer: it prints on from that pause, or stands at one FCC hasn't seen.
                lost = out_of_sight
            elif not there:
                cut.update({k: pause.get(k) for k in ('progress', 'at', 'back_at', 'runout', 'unseen_from')},
                           where='last_pause')
        elif entry.get('unseen_run'):
            lost = dict(entry['unseen_run'])
    cut['lost'] = lost
    return cut


def _used_when_off(entry, cut, sid, resident, now):
    """What the spool that came off had used by then, and when FCC read it: at the park (or
    the one the print resumed from), else as the move took it off its head; (None, None)
    when FCC has neither."""
    if cut['where'] == 'last_pause':
        used, at = (entry.get('last_pause') or {}).get('used') or {}, (entry.get('last_pause') or {}).get('used_at')
    else:
        park = entry.get('park_heads') if cut['where'] == 'pause' else None
        used, at = {}, None
        if isinstance(park, dict) and str(park.get('job_id')) == str(entry.get('job_id')):
            at = park.get('at_s')
            for head in park.get('heads') or []:
                used.update((head.get('used') or {}) if isinstance(head, dict) else {})
    if used.get(str(sid)) is not None:
        return float(used[str(sid)]), at
    if resident is not None and resident.get('used_weight') is not None:
        return float(resident['used_weight']), now
    return None, None


def note_head_change(printer_name, toolhead, position, spool, residents=()):
    """FCC just put `spool` on `toolhead` and took `residents` off it (Spoolman's records, read
    just before). When that head's printer is in the middle of a print FCC has another spool
    down for there, the change is noted on the latch and its facts come back, for the
    question the page asks right after the move (window.askPrintChange); else None:
      - no print running, or none FCC has a start snapshot of (a print that ended since the
        monitor last looked is told by the printer's own state, the move's own probe);
      - the head held no spool when the print started (its grams go to the spool on it at
        the end, as they always did), or FCC has this very spool down for it;
      - the move puts back the spool a change still waiting for its answer took off, the print
        hasn't stopped since, and the one in between can't have printed (_may_have_printed): a wrong
        scan put right, and that change is forgotten (any other spool over it is asked about as one
        change, from the spool the print had). Its facts say `asks` False: only for Undo;
      - the spool taken off isn't the one FCC has down: something FCC wasn't told of put it
        there, so FCC can't name what to ask about. One Activity Log line says the review asks.
    Else a change still waiting is kept with no answer, so the review asks (_keep_unanswered).
    Every head counts, used by the print or not: FCC can't tell before the download. The move is
    already made: this never raises into it, and writes nothing to Spoolman."""
    try:
        pos = print_deduct._norm_pos(position)
        to_sid = _sid((spool or {}).get('id'))
        off = {str(_sid(r.get('id'))): r for r in residents or () if isinstance(r, dict) and r.get('id') is not None}
        moved_at = time.time()
        with _PRINT_TRACKER_LOCK:
            entry = _PRINT_TRACKER.get(printer_name)
            run = _running_print(entry)
            if run is None:
                return None
            _touch_head(entry, pos, moved_at, to_sid)
            waiting = _open_change(entry, pos)
            had = waiting['to_sid'] if waiting else _fed_by(entry, pos)
            if had is None and (spool or {}).get('used_weight') is not None:
                first = {str(to_sid): {'used': float(spool['used_weight']), 'at': moved_at}}
                entry['loaded'] = dict(entry.get('loaded') or {}, **{
                    str(pos): {**first, **((entry.get('loaded') or {}).get(str(pos)) or {})}})
            # The spool that came off: the one the move took off; on a head emptied first, the one
            # FCC has down, unless the park's read since names another.
            from_sid = _sid(next(iter(off))) if off and str(had) not in off else had
            if not off and waiting is None and had is not None:
                park = _park_as_answered(entry, entry.get('park_heads'))
                if isinstance(park, dict) and str(park.get('job_id')) == str(run[0]):
                    parked = print_deduct._start_map(print_deduct._park_mapping(park)).get(pos)
                    from_sid = had if parked is None or str(parked) == str(to_sid) else parked
        if had is None or str(had) == str(to_sid):
            return None
        _, fb_url = config_loader.get_api_urls()
        state_now = str((prusalink_api.get_printer_state(fb_url, printer_name) or {}).get('state') or '').upper()
        if state_now in _ENDED_STATES:
            return None
        told = str(from_sid) == str(had)
        resident = off.get(str(from_sid))
        spools = {str(to_sid): spoolman_api.spool_ref(spool), str(from_sid): spoolman_api.spool_ref(
            resident if resident is not None else spoolman_api.get_spool(from_sid))}
        if not told:
            spools[str(had)] = spoolman_api.spool_ref(spoolman_api.get_spool(had))
        with _PRINT_TRACKER_LOCK:
            entry = _PRINT_TRACKER.get(printer_name)
            if (_running_print(entry, run[0]) is None
                    or (entry.get('head_changed') or {}).get(str(pos)) != moved_at):
                return None     # the print ended, or that head changed again, meanwhile
            now, reached = time.time(), float(entry.get('progress') or 0.0)
            here = {'key': uuid.uuid4().hex, 'noted_at': now, 'to_used': (spool or {}).get('used_weight'),
                    'printing': (state_now or str(entry.get('state') or '').upper()) == 'PRINTING'}
            waiting = _open_change(entry, pos)      # an answer meanwhile closed it
            put_right = (waiting is not None and told and _has_old_spool(entry, waiting)
                         and not _stopped_since(entry, waiting, state_now) and not _may_have_printed(waiting, now))
            change = {'position': pos, 'from_sid': from_sid, 'to_sid': to_sid}
            if put_right:
                from_sid = waiting['from_sid']
                asked = str(from_sid) != str(to_sid)
                spools = {str(from_sid): waiting['spools'].get(str(from_sid)) or {}, str(to_sid): spools[str(to_sid)]}
                cut = _change_cut(entry, pos, state_now, now, waiting) if waiting['where'] == 'printing' else {}
                change = dict(waiting, **dict(cut, **here), to_sid=to_sid, spools=spools, said=None,
                              instead_of={k: waiting.get(k) for k in (*_SCAN_KEYS, *cut)})
                change['reached'] = max(reached, change['progress'])
                before = _head_record(entry, pos)
                _stand_for(entry, waiting, change if asked else None)
                if not asked:       # settled as if an answer had said so: its Undo opens it again
                    entry['print_answers'] = dict(entry.get('print_answers') or {}, **{here['key']: {
                        'answer': 'slip', 'position': pos, 'toolhead': change['toolhead'], 'to_sid': to_sid,
                        'before': before, 'after': _head_record(entry, pos), 'change': change}})
            else:
                if waiting is not None:
                    entry['pending_changes'] = [c for c in entry['pending_changes'] if c['key'] != waiting['key']]
                    stands = _change_cut(entry, pos, state_now, now)
                    _keep_unanswered(entry, waiting, stands if stands['where'] == 'pause' else None)
                asked = told and _has_old_spool(entry, change)
                if asked or not told:
                    cut = _change_cut(entry, pos, state_now, now, change)
                    used, used_at = _used_when_off(entry, cut, from_sid, resident, now)
                    change = dict(cut, **change, **here, **_used_when_on(entry, change), job_id=run[0],
                                  toolhead=str(toolhead), spools=spools, print_at=entry.get('start_at'),
                                  print_unseen='start_unseen' in entry or None,
                                  reached=max(reached, cut['progress']), from_used=used, from_used_at=used_at)
                if asked:
                    entry['pending_changes'] = list(entry.get('pending_changes') or []) + [change]
                elif not told:
                    _keep_unanswered(entry, change)
            since = _wrong_since(entry, change)
        _save_latch()
        _say_unanswered(run[0], toolhead, spools, from_sid, to_sid, had if not told else None,
                        waiting if waiting and not put_right else None)
        if put_right and not asked:
            state.add_log_entry("🔁 " + state.name_spools(
                f"{toolhead}: #{to_sid} is back on it during job {run[0]}, so FCC takes the scan of "
                f"#{waiting['to_sid']} as a slip and asks nothing about it.", waiting.get("spools") or {}), "INFO")
        if not asked:
            return {'asks': False, 'printer': printer_name, 'job_id': run[0], 'key': here['key'],
                    'toolhead': change['toolhead']} if put_right else None
        state.logger.info(f"🔁 {printer_name}: {toolhead} changed during job {run[0]}: #{from_sid} → #{to_sid} "
                          f"(cut at ~{change['progress'] * 100:.1f}%, {change['where']}"
                          f"{', FCC lost sight of the print' if change['lost'] else ''}); FCC asks about it.")
        lost = change.get('lost')
        return dict({k: change.get(k) for k in ('key', 'job_id', 'toolhead', 'position', 'from_sid', 'to_sid', 'spools',
                                                'printing', 'where', 'progress', 'reached', 'runout')},
                    printer=printer_name, review=_asks_about(), since=since,
                    lost=lost and dict(lost, **{k: print_deduct._clock(lost[at]) if lost.get(at) is not None else None
                                                for k, at in (('seen', 'seen_at'), ('back', 'back_at'))}),
                    weighed=bool(change['where'] != 'printing' and weigh_stamps.weighed_after(from_sid, change['at'])),
                    weighed_in_print=bool(weigh_stamps.weighed_after(from_sid, change['print_at'])))
    except Exception as e:
        try:
            state.logger.warning(f"🔁 {printer_name}: couldn't note the spool changed on {toolhead} during its "
                                 f"print ({e}); the print's review asks about it.")
        except Exception:
            pass
        return None


def _sid(value):
    """A spool's number as Spoolman gives it, from a page's words too."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return value


def _captured_change(entry, change):
    """The swap a resume recorded for this very change before it was answered: the head's
    last one, from and to the same spools, that no change was kept as; else None."""
    events = _head_events(entry.get('swap_log'), change['position'])
    last = events[-1] if events else None
    if (last and not last.get('asked') and not last.get('key')
            and str(last.get('from_sid')) == str(change['from_sid'])
            and str(last.get('to_sid')) == str(change['to_sid'])):
        return last
    return None


def _noted_swap(entry, change, captured=None, here=None):
    """The swap event a change is, cut where it was noted and with no answer on it (`captured`:
    the one a resume recorded for it, which this stands for; `here`: _stop_since's). `unplaced`
    says why FCC can't place it: "unseen", FCC couldn't see the printer; "printing", the record
    changed while the print ran and no stop was near, so only an answer could say what that means
    (_record_answer has a third, "stops": FCC can't tell at which one the answer meant)."""
    pos, point = change['position'], round(float(change['progress']), 6)
    others = [ev for ev in _head_events(entry.get('swap_log'), pos) if ev is not captured]
    event = {'seq': len(entry.get('swap_log') or []), 'position': pos, 'progress': change['progress'],
             'from_sid': change['from_sid'], 'to_sid': change['to_sid'],
             'runout': _ran_out(change, point, others),
             'at': change['at'], 'key': change['key'], **_to_used(change)}
    went_on = change if change.get('back_at') is not None else captured or {}
    # None: the print still stands, and its resume adds them.
    event.update({k: went_on[k] for k in ('back_at', 'stood_at') if went_on.get(k) is not None})
    for k in ('on_used', 'on_used_at', 'from_used', 'from_used_at', 'unseen_from', 'print_at', 'print_unseen'):
        if change.get(k) is not None:
            event[k] = change[k]
    lost, stop = change.get('lost'), _stop_since(entry, change, captured, here)
    if lost:
        event['unplaced'] = 'unseen'      # the print's card asks how to split
        if event.get('unseen_from') is None and lost.get('seen_at') is not None:
            event['unseen_from'] = lost['seen_at']      # it came off some time after that
    elif stop is not None and float(stop['at']) - float(change['noted_at']) <= _AT_ONCE_S:
        # A label read a little before the stop it was for: as that stop's resume has it, or will.
        point = round(float(stop['progress']), 6)
        event.update(progress=stop['progress'], at=stop['at'], back_at=stop.get('back_at'),
                     runout=stop.get('runout') if stop is captured else _ran_out(stop, point, others))
    elif change.get('where') == 'printing':
        event['unplaced'] = 'printing'
    return event


def _ran_out(cut, point, others):
    """Whether a swap cut there is its run-out. The filament in the printer's path went with the
    spool that ran out, so a second change of that head at the prompt (`others`) is none."""
    return bool(cut.get('runout')) and not any(
        ev.get('runout') and print_deduct._swap_point(ev) == point for ev in others)


def _keep_unanswered(entry, change, here=None):
    """Keep a change nobody answered as a swap with no mark: the print's review asks, the
    record of the head goes on from its new spool, and the park's read is taken with it. `here`:
    the stop the print stands at now, when the monitor hasn't looked at it yet."""
    captured = _captured_change(entry, change)
    _keep_swaps(entry, [ev for ev in entry.get('swap_log') or [] if ev is not captured]
                + [_noted_swap(entry, change, captured, here)])
    entry['answered_heads'] = dict(entry.get('answered_heads') or {}, **{str(change['position']): {
        'sid': change['to_sid'], 'used': change.get('to_used'), 'at': change['noted_at']}})


def _has_old_spool(entry, change):
    """Whether FCC still has the change's old spool down for that head, or holds the swap itself,
    as a resume recorded it: what an answer about it can be put on."""
    return (_captured_change(entry, change) is not None
            or str(_fed_by(entry, change['position'])) == str(change['from_sid']))


def _to_used(change):
    """What a change's new spool had used when it was scanned, as a swap event keeps it."""
    return {} if change.get('to_used') is None else {'to_used': change['to_used'], 'to_used_at': change['noted_at']}


def _put_on_by(ev, change):
    """The swap `ev` as the one that put `change`'s new spool on, with what that one had used."""
    return dict({k: v for k, v in ev.items() if k not in ('to_used', 'to_used_at')},
                to_sid=change['to_sid'], **_to_used(change))


def _put_right(here, change):
    """A head's swaps once FCC learns that its spool of now, the change's new one, was on it
    since the last of them: that swap put it on, or never happened. A weighing's own mark since
    then is the spool's FCC had there by mistake, and goes with it."""
    while here and print_deduct._same_spool(here[-1]):
        here = here[:-1]
    if not here or str(here[-1].get('from_sid')) == str(change['to_sid']):
        return here[:-1]
    return here[:-1] + [_put_on_by(here[-1], change)]


def _wrong_since(entry, change):
    """From where "FCC had it wrong" would have the change's new spool down for its head: the
    point of the last swap that stays, None for the start of the print."""
    captured = _captured_change(entry, change)
    return _on_since(_put_right([ev for ev in _head_events(entry.get('swap_log'), change['position'])
                                 if ev is not captured], change))


def _on_since(here):
    """The point of the last of a head's swaps that put another spool on it, None when none did."""
    return next((print_deduct._swap_point(ev) for ev in reversed(here) if not print_deduct._same_spool(ev)), None)


def _stand_for(entry, old, new):
    """`new`, from the same spool to another, takes the place of the open change `old`, in the swap
    a resume recorded of it too. None: that head's spool never changed, and nothing is left."""
    captured = _captured_change(entry, old)
    if captured is not None:
        _keep_swaps(entry, [ev for ev in entry['swap_log'] if ev is not captured]
                    + ([_put_on_by(captured, new)] if new else []))
    entry['pending_changes'] = [c for c in entry.get('pending_changes') or [] if c.get('key') != old['key']] + (
        [new] if new else [])


def _cut_as_noted(entry, added):
    """The last `added` swaps are what a resume just found; returns them. One that is a change
    still waiting for its answer takes the cut it was noted with: a spool scanned after one pause
    was recorded at the next pause's resume, and the card split the head there."""
    if not added:
        return []
    log = list(entry.get('swap_log') or [])
    for k in range(len(log) - added, len(log)):
        ev = log[k]
        change = _open_change(entry, print_deduct._norm_pos(ev.get('position')))
        if (change and str(change['from_sid']) == str(ev.get('from_sid'))
                and str(change['to_sid']) == str(ev.get('to_sid'))):
            log[k] = {f: v for f, v in _noted_swap(entry, change, ev).items() if f != 'key'}
    _keep_swaps(entry, log)
    return log[-added:]


def _so_its_review_asks(so=", so", still_open=False):
    """The end of a line about a change FCC can't settle, as far as a review will ask about it
    (`still_open`: an answer can settle it yet)."""
    used = " used it" + (" and nobody answers first" if still_open else "")
    return {"all": f"{so} its review asks when the print ends, if the print{used}",
            "cancelled": f"{so} its review asks if the print is cancelled and{used}"}.get(_asks_about(), "")


def _say_unanswered(job_id, toolhead, spools, from_sid, to_sid, had, waiting):
    """The Activity Log line when a head changes again and FCC's record of the print has a hole
    there: `waiting`, the head's earlier change, got no answer; or FCC had `had` down for it
    and never saw the spool that came off go on."""
    asks = _so_its_review_asks()
    words = f"(#{from_sid} → #{to_sid})"
    if had is not None:
        state.add_log_entry("🔁 " + state.name_spools(
            f"{toolhead} changed during job {job_id} {words}. FCC had #{had} down for it and didn't see "
            f"#{from_sid} go on{asks}.", spools), "INFO")
    elif waiting is not None:
        state.add_log_entry("🔁 " + state.name_spools(
            f"{toolhead} changed again during job {job_id} {words}, and its earlier change "
            f"(#{waiting['from_sid']} → #{waiting['to_sid']}) has no answer{asks}.",
            dict(waiting.get('spools') or {}, **spools)), "INFO")


def _in_print_order(events):
    """The swap log in the order the print reached its swaps, numbered afresh (`seq`): the
    order says which spool left its head for good and which came back to one. Two stops can share
    a percent, and what a weighing puts down for the first may come after a swap of the second."""
    order = sorted(events, key=lambda ev: (print_deduct._swap_point(ev) or 0.0, float(ev.get('at') or 0.0),
                                           print_deduct._swap_seq(ev)))
    return [dict(ev, seq=k) for k, ev in enumerate(order)]


def _keep_swaps(entry, events):
    if events:
        entry['swap_log'] = _in_print_order(events)
    else:
        entry.pop('swap_log', None)


def _set_start(entry, pos, sid):
    start = dict(entry.get('start_spools') or {})
    start[next((k for k in start if print_deduct._norm_pos(k) == pos), str(pos))] = sid
    entry['start_spools'] = start


def _head_record(entry, pos):
    """What the latch has down for one head: its start spool and what that had used, its
    swaps, and the spool an answer put on it since the park's read."""
    return {'start': print_deduct._start_map(entry.get('start_spools')).get(pos),
            'start_used': (entry.get('start_used') or {}).get(str(pos)),
            'events': [dict(ev) for ev in _head_events(entry.get('swap_log'), pos)],
            'answered': (entry.get('answered_heads') or {}).get(str(pos))}


def _same_record(a, b):
    """Whether nobody changed a head's record between the two: what FCC's own looks at a stop put
    right (its figure, when the print went on) is no change."""
    def bare(rec):
        return str(rec.get('start')), [{k: v for k, v in ev.items() if k not in ('seq', 'progress', 'back_at', 'stood_at')}
                                       for ev in rec.get('events') or [] if not ev.get('for_weighing')]
    return bare(a) == bare(b)


def _answered_swap(entry, change, captured, now):
    """The swap event a "came off here" answer records, cut where the change was."""
    return _told_there(_noted_swap(entry, change, captured), now)


def _told_there(ev, now):
    """The swap `ev` with "it came off here" on it, which says where one that was made as the
    print went on was cut. That stays on it: no stop says that its spool had fed the head till then."""
    told = dict(ev, asked='came_off', asked_at=now)
    if told.get('unplaced') == 'printing':
        del told['unplaced']
        told['as_it_printed'] = True
    return told


def _put_down_weighed(entry):
    """At each look: a spool FCC was told had been on its head all along, weighed since that
    answer, gets the swap the answer held back for it (_record_answer)."""
    for pos, had in (entry.get('answered_heads') or {}).items():
        if had.get('if_weighed') and weigh_stamps.weighed_after(had['sid'], had['if_weighed']['asked_at']):
            _keep_swaps(entry, list(entry.get('swap_log') or []) + [had['if_weighed']])
            entry['answered_heads'] = dict(entry['answered_heads'], **{
                pos: {k: v for k, v in had.items() if k != 'if_weighed'}})


def _record_answer(entry, change, answer, now):
    """Put a "came_off" or "out_of_date" answer on the print. Returns {before, after (the
    head's record, for Undo), since (the point an "out_of_date" one's new spool counts from,
    None for the start), weighed (FCC's weighing of that spool since then), unsure (why FCC can't
    tell at which stop its old spool came off: _at_which_stop)}, or None when the record no longer
    names the spool the question was about."""
    pos, to_sid = change['position'], change['to_sid']
    captured = _captured_change(entry, change)
    if not _has_old_spool(entry, change):
        return None
    before, put, weighed, held, unsure = _head_record(entry, pos), [], None, {}, None
    events = [ev for ev in entry.get('swap_log') or [] if ev is not captured]
    if answer == 'came_off':
        event = _answered_swap(entry, change, captured, now)
        unsure = _at_which_stop(entry, change, captured)
        if unsure:
            event['unplaced'] = 'stops'     # "at that pause": the one FCC asked about, or this one
        events.append(event)
    else:
        here = _head_events(events, pos)
        put = _put_right(here, change)
        if put and str(put[-1]['to_sid']) == str(to_sid):
            # "On it since ~42%": the spool before it came off there.
            put[-1] = _told_there(put[-1], now)
        events = [ev for ev in events if not any(ev is h for h in here)] + put
        if all(print_deduct._same_spool(ev) for ev in here):
            _set_start(entry, pos, to_sid)
            entry['start_used'] = dict(entry.get('start_used') or {}, **_start_used(
                {pos: (to_sid, change.get('to_used'))}, change['noted_at']))
        last = put[-1] if put else None
        weighed = weigh_stamps.weighed_after(
            to_sid, (last.get('stood_at') or last.get('back_at') or last.get('at')) if last else entry.get('start_at'))
        # The scale counted what it had printed by a weighing, which the charge must find: it is
        # put down as come off at this stop and gone straight back on, now or once it is weighed.
        again = _answered_swap(entry, dict(
            change, from_sid=to_sid, from_used=change.get('to_used'), from_used_at=change['noted_at'],
            on_used=None, runout=False), None, now)
        if weighed:
            events.append(again)
        else:
            held = {'if_weighed': dict(again, for_weighing=True)}
    _keep_swaps(entry, events)
    entry['answered_heads'] = dict(entry.get('answered_heads') or {}, **{
        str(pos): dict(held, sid=to_sid, used=change.get('to_used'), at=now)})
    return {'before': before, 'after': _head_record(entry, pos), 'weighed': weighed, 'unsure': unsure,
            'since': _on_since(put)}


def _at_which_stop(entry, change, captured):
    """Why "it came off here" leaves open at which stop (the one `change` was noted about, or one since, which
    FCC may have missed), in a person's words; None when it doesn't."""
    if change['where'] != 'last_pause' or _of_that_stop(change):
        return None
    if _stop_since(entry, change, captured) is not None:
        return "The print has stopped again since FCC asked"
    if int(entry.get('misses') or 0) >= _LOST_AFTER_MISSES or entry.get('unseen_run'):      # (a stop seen ends that)
        return "FCC lost sight of the print since it asked"
    return None


def _can_still_settle(entry, ev):
    """Whether an answer can still settle the swap `ev` a resume found, so that the print's review needn't
    ask: its question is open, "it came off here" says where, and nothing else on that head asks."""
    change = _open_change(entry, print_deduct._norm_pos(ev.get('position')))
    return (change is not None and not any(change.get(k) for k in ('said', 'lost', 'print_unseen'))
            and not _at_which_stop(entry, change, _captured_change(entry, change)) and _asks_anyway(entry, change) is None)


def _asks_anyway(entry, change):
    """Why the print's review asks how a head's grams split whatever the answer to `change` says
    (print_deduct._answers_dont_fit's reasons that don't wait for the print's end)."""
    mine, head = _captured_change(entry, change), change['toolhead']
    events = [ev for ev in _head_events(entry.get('swap_log'), change['position']) if ev is not mine]
    if any(not ev.get('asked') for ev in events):
        return f"An earlier change on {head} has no answer"
    if any(ev.get('unplaced') and ev.get('key') != change['key'] for ev in events):
        return f"FCC can't tell where an earlier change on {head} was"
    if any(ev.get('print_unseen') for ev in events):
        return "FCC couldn't see the printer when this print started"
    return None


def _answer_words(change, answer, since=None, anyway=None, weighed=None, unsure=None):
    """What an answer means for the print: (its toast's words, its Activity Log line's, which
    go on to what FCC does with it). A split or a charge is promised only while FCC reads
    print files (Group 68), and none when the print's review asks whatever this answer says
    (`anyway`: _asks_anyway's why). `weighed`, `unsure`: _record_answer's."""
    head, job = change['toolhead'], change['job_id']
    old, new = f"#{change['from_sid']}", f"#{change['to_sid']}"
    charges = _asks_about()
    only = " if the print is cancelled" if charges == "cancelled" else ""
    asks = "the print's review, if it is cancelled, asks" if only else "the print's review asks"
    if answer == 'not_sure':
        then = {"all": f", so its review asks when the print ends, if the print used {head}.",
                "cancelled": f", so its review asks if the print is cancelled and used {head}."}.get(charges, ".")
        return ((f"{head}: left for the review of job {job}{', if it is cancelled' if only else ''}." if charges
                 else f"{head}: not answered."),
                f"{head} changed during job {job} ({old} → {new}). Not answered{then}")
    if answer == 'out_of_date':
        said = (f"{head}: {new} was on it all along in job {job} (FCC had {old})." if since is None else
                f"{head}: {new} has been on it since ~{since * 100:.0f}% of job {job} (FCC had {old}).")
        then = "" if not charges else f" FCC charges {new} for {head if since is None else 'that part'}{only}."
        if charges and anyway:
            then = f" {anyway}, so {asks} how to split its grams."
        elif charges and weighed:
            at = f" It was weighed at {print_deduct._clock(weighed['at'])}"
            then = (f"{at}, and the scale counted what it had printed by then: FCC charges {new} the rest{only}."
                    if float(weighed['at']) > float(change['at']) and not change.get('lost') else
                    f"{at}, while it was on {head}, so {asks} how much of this print that counted.")
    elif change.get('lost') or unsure:
        said = f"{head}: {old} came off during job {job}, and {new} is on it now."
        then = ((f" {unsure}, so it can't tell at which stop" if unsure else
                 " FCC couldn't see the printer then, so it can't tell where")
                + (f": {asks} how to split {head}'s grams." if charges else "."))
    else:
        said = f"{head}: {old} came off at ~{change['progress'] * 100:.0f}% of job {job}, and {new} prints from there."
        then = (" Print-file downloads are off on this FCC, so it charges nothing for this print." if not charges
                else f" {anyway}, so {asks} how to split its grams." if anyway
                else f" FCC splits {head}'s grams there{only or ' when the print ends'}.")
    return said, said + then


def _answer_refused(why, job_id, toolhead):
    """An answer FCC didn't record, and what happens instead."""
    head = toolhead or "that toolhead"
    then = {"all": f", so its review asks about {head} if the print used it.",
            "cancelled": f", so its review asks about {head} if the print {'was' if why == 'ended' else 'is'} "
                         f"cancelled and used it."}.get(_asks_about(), ".")
    if why == 'ended':
        msg = f"Job {job_id} ended before your answer reached FCC{then}"
    elif why == 'starting':
        msg = f"FCC is still starting and hasn't read job {job_id} back yet{then}"
    elif why == 'answered':
        msg = f"{head}'s change was answered already, on another screen perhaps: that answer stands."
    else:
        msg = f"FCC no longer waits for this answer: {head} changed again, or its move was undone."
    return {'ok': False, 'why': why, 'msg': msg}


def answer_head_change(printer_name, job_id, key, answer, toolhead=None):
    """The answer to the question about change `key` of job `job_id`: "came_off", "out_of_date"
    or "not_sure" (see this section's head). Returns {ok, recorded, msg, short, spools}, or
    {ok: False, why, msg}: "ended" (the print is over: nothing is written), "starting" (a
    restart hasn't brought that printer's print back yet), "answered" (it had another answer),
    "stale" (that head changed again, or its move was undone). The same answer twice is one
    answer; "not sure" can still be answered. One Activity Log line."""
    if answer not in _CHANGE_ANSWERS:
        raise ValueError(f"no such answer: {answer!r}")
    key, now = str(key), time.time()
    with _PRINT_TRACKER_LOCK:
        entry = _PRINT_TRACKER.get(printer_name)
        if _running_print(entry, job_id) is None:
            return _answer_refused('starting' if entry is None and _LATCH_RECOVERING else 'ended', job_id, toolhead)
        waiting = entry.get('pending_changes') or []
        change = next((dict(c) for c in waiting if c.get('key') == key), None)
        if change is None:
            done = (entry.get('print_answers') or {}).get(key)
            if done is None:
                return _answer_refused('stale', job_id, toolhead)
            if done.get('answer') != answer:
                return _answer_refused('answered', job_id, done.get('toolhead') or toolhead)
            return {'ok': True, 'recorded': answer, 'msg': done['words'], 'short': done.get('short') or done['words'],
                    'spools': done['spools']}
        if answer == 'not_sure':
            short, msg = _answer_words(change, answer)
            if change.get('said') == answer:
                return {'ok': True, 'recorded': answer, 'msg': msg, 'short': short, 'spools': change['spools']}
            entry['pending_changes'] = [dict(c, said=answer) if c.get('key') == key else c for c in waiting]
        else:
            done = _record_answer(entry, change, answer, now)
            if done is None:
                return _answer_refused('stale', job_id, toolhead)
            short, msg = _answer_words(change, answer, done['since'], _asks_anyway(entry, change),
                                       done['weighed'], done['unsure'])
            entry['pending_changes'] = [c for c in waiting if c.get('key') != key]
            entry['print_answers'] = dict(entry.get('print_answers') or {}, **{key: {
                'answer': answer, 'position': change['position'], 'toolhead': change['toolhead'],
                'to_sid': change['to_sid'], 'before': done['before'], 'after': done['after'], 'words': msg, 'short': short,
                'spools': change['spools'], 'change': change if change.get('instead_of') else None}})
    _save_latch()
    state.add_log_entry("🔁 " + state.name_spools(msg, change['spools']), "INFO")
    return {'ok': True, 'recorded': answer, 'msg': msg, 'short': short, 'spools': change['spools']}


def take_back_head_change(printer_name, job_id, key):
    """Undo Last Move took back the move that made change `key`: "dropped" (it had no
    answer), "taken_back" (the head's record is what it was before the answer; a swap the
    resume had recorded stays, with no answer), "open_again" (the move was taken for a wrong scan
    put right, and the change it closed waits again), or "review" (the record has moved on since,
    so the answered swap loses its mark and the print's review asks; "changed_again" for such a
    scan, which nobody told FCC anything about). A change that stood for
    an earlier one (`instead_of`) leaves that one waiting again. None when that print is over,
    or FCC knows no such change. Never raises: the spools are already put back."""
    try:
        key, now = str(key), time.time()
        with _PRINT_TRACKER_LOCK:
            entry = _PRINT_TRACKER.get(printer_name)
            if _running_print(entry, job_id) is None:
                return None
            waiting = entry.get('pending_changes') or []
            change = next((c for c in waiting if c.get('key') == key), None)
            done = (entry.get('print_answers') or {}).get(key)
            kept = next((ev for ev in entry.get('swap_log') or []
                         if ev.get('key') == key and not ev.get('asked')), None)
            gone = None         # the spool it had put there: nothing says any more that it fed the print
            if change is not None:
                pos, out = change['position'], 'dropped'
                if change.get('instead_of'):
                    _stand_for(entry, change, dict(change, **change['instead_of']))
                    gone = change['to_sid']
                else:
                    entry['pending_changes'] = [c for c in waiting if c is not change]
                    if not _may_have_printed(change, now):
                        _never_left(entry, change, now)
            elif done is None and kept is not None:
                # Closed with no answer by a later move, taken back by now. Once the print has
                # gone on, it stays for the review, as a swap the resume recorded does.
                pos, out = kept['position'], 'dropped'
                if kept.get('back_at') is None and _head_events(entry['swap_log'], pos)[-1] is kept:
                    _keep_swaps(entry, [ev for ev in entry['swap_log'] if ev is not kept])
                    _never_left(entry, kept, now)
            elif done is not None:
                pos = done['position']
                if _same_record(_head_record(entry, pos), done['after']):
                    out, gone = 'open_again' if done['answer'] == 'slip' else 'taken_back', done.get('to_sid')
                    _put_head_record(entry, pos, done['before'])
                    stood = done.get('change')
                    if stood and _open_change(entry, pos) is None:
                        _stand_for(entry, stood, dict(stood, **stood['instead_of']))
                else:
                    out = 'changed_again' if done['answer'] == 'slip' else 'review'
                    _keep_swaps(entry, [{k: v for k, v in ev.items() if k not in ('asked', 'asked_at')}
                                        if ev.get('key') == key else ev for ev in entry.get('swap_log') or []])
                entry['print_answers'] = {k: v for k, v in entry['print_answers'].items() if k != key}
            else:
                return None
            _touch_head(entry, pos, now, gone)
        _save_latch()
        return out
    except Exception as e:
        try:
            state.logger.warning(f"🔁 {printer_name}: couldn't take back the answer about job {job_id}: {e}")
        except Exception:
            pass
        return None


def taken_back_words(outcome, toolhead, job_id):
    """What Undo says about a change it took back (take_back_head_change's outcome), as a
    list of sentences: none when nobody had answered it, or its print is over."""
    if outcome == 'taken_back':
        return [f"FCC forgot what you told it about {toolhead} for job {job_id}."]
    if outcome == 'open_again':
        return [f"{toolhead}'s change in job {job_id} is open again{_so_its_review_asks()}."]
    if outcome in ('review', 'changed_again'):
        told = "" if outcome == 'changed_again' else ", so FCC can't take back all you told it about it"
        return [f"{toolhead} changed again during job {job_id}{told}"
                + {"all": ": the print's review asks.",
                   "cancelled": ": the print's review asks, if it is cancelled."}.get(_asks_about(), ".")]
    return []


def _never_left(entry, change, now):
    """Undo: the old spool of `change` never left its head, whatever a look at a stop since then
    read there; and an answer about that spool still waits for its weighing (`if_weighed`)."""
    pos, heads = str(change['position']), entry.get('answered_heads') or {}
    had = heads.get(pos) or {}
    entry['answered_heads'] = dict(heads, **{pos: dict(
        had if str(had.get('sid')) == str(change['from_sid']) else {},
        sid=change['from_sid'], used=change.get('from_used'), at=now)})


def _put_head_record(entry, pos, rec):
    """A head's record as it was (Undo)."""
    others = [ev for ev in entry.get('swap_log') or [] if print_deduct._norm_pos(ev.get('position')) != pos]
    _keep_swaps(entry, others + [dict(ev) for ev in rec.get('events') or []])
    _set_start(entry, pos, rec.get('start'))
    for key, was in (('answered_heads', rec.get('answered')), ('start_used', rec.get('start_used'))):
        rest = {k: v for k, v in (entry.get(key) or {}).items() if k != str(pos)}
        entry[key] = dict(rest, **{str(pos): was}) if was else rest


def head_change_answer(printer_name, job_id, key):
    """What Undo's question says it forgets: {answer, toolhead, job_id, whole} of an answered
    change of a print still running, else None ("not sure" told FCC nothing). `whole` False:
    the head's record has moved on since, so FCC can't take all of it back."""
    try:
        with _PRINT_TRACKER_LOCK:
            entry = _PRINT_TRACKER.get(printer_name)
            run = _running_print(entry, job_id)
            done = (entry.get('print_answers') or {}).get(str(key)) if run else None
            if not done or done['answer'] == 'slip':
                return None
            return {'answer': done['answer'], 'toolhead': done['toolhead'], 'job_id': run[0],
                    'whole': _same_record(_head_record(entry, done['position']), done['after'])}
    except Exception:
        return None


def running_print_for(spool_id):
    """A print still running that FCC has this spool down for, on a head or taken off it since,
    as print_deduct.uncharged_print_for says it: {job_id, printer_name, sure: False}, else
    None. FCC charges it when the print ends, so a weighing now isn't drift (Group 65.3's
    call 12: the queue and the reviews hold only prints that ended). At a run-out the empty
    spool is often weighed first and the next one loaded after. Best-effort."""
    try:
        want = str(spool_id)
        with _PRINT_TRACKER_LOCK:
            latches = copy.deepcopy(_PRINT_TRACKER)
        for name, entry in latches.items():
            run = _running_print(entry)
            if run is None:
                continue
            down = {str(sid) for sid in run[1].values()}
            for ev in (entry.get('swap_log') or []) + (entry.get('pending_changes') or []):
                down |= {str(ev.get('from_sid')), str(ev.get('to_sid'))}
            if want in down:
                return {'job_id': str(run[0]), 'printer_name': name, 'sure': False}
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Cancelled-print monitor — a dedicated server-side poller, INDEPENDENT of the
# dashboard pulse (Derek 2026-06-11). Detection must NOT depend on a browser
# having the dashboard open or focused: an unattended print is the common case,
# and FCC usually isn't in focus. So _track_print_edge no longer rides
# _pulse_section_printer_status; this daemon probes every printer on a fixed
# ~30s tick regardless of UI state. The frontend pulse still probes state for
# the widget, and its Phase-0 fast-poll burst still snaps the displayed weight
# after a deduct — but it's no longer load-bearing for catching cancels.
# ---------------------------------------------------------------------------

# ADAPTIVE poll cadence (2026-06-13, Derek wants the monitor more responsive).
# Poll FAST while anything is happening on the fleet, back off to the slow rate
# when every printer is idle. The cancel/poll-miss gap (a fast cancel→restart
# that slips a slow tick) closes the most by sampling often WHILE a print runs,
# so we can catch the STOPPED edge before the screen is cleared. Perf is fine:
# each state probe is ~30ms, runs in parallel with a bounded timeout, and the
# costly bgcode download fires only on an EDGE, never per tick — so a 10s tick
# doesn't hammer Buddy's tiny HTTP pool. "Busy" = any printer in-progress OR
# sitting on a terminal screen (STOPPED/ERROR/FINISHED), so the whole
# print→clear lifecycle (incl. waiting out the deferred-fetch lock) stays
# responsive; the fleet idles down to the slow rate only when truly nothing's up.
_CANCEL_MONITOR_FAST_S = 10
_CANCEL_MONITOR_IDLE_S = 30
# How long to keep retrying a deferred fetch before giving up (§9.10). The
# cancelled file stays download-LOCKED until Derek clears the cancel screen on
# the printer; he's usually at the printer, but this buffers a cancel-and-walk-
# away (e.g. over a weekend). Retrying is nearly free — it only hits the network
# once the printer leaves STOPPED — so the window is generous.
_CANCEL_FETCH_MAX_AGE_S = 72 * 3600
# (printer, job_id) of queued completions this process has given up on because a
# deduct of theirs got as far as charging and never recorded the job (Group 56
# review, rounds 3-4): never charged again, and reported once. The persistent
# half is the queue entry's `charging_since` stamp, written right before the
# first spool write (_stamp_charging), which a later process honours too.
# Since scope C (hotfix 2026-11-11) the retries and the live edges that give one up
# are threads of their own, so the check-then-add is under _ABANDON_LOCK.
_ABANDONED_COMPLETIONS = set()
_ABANDON_LOCK = threading.Lock()
_cancel_monitor_started = False
_cancel_monitor_lock = threading.Lock()


def _cancel_monitor_tick():
    """One detection sweep: probe every printer's state + run the latch/edge
    detector, then service the deferred-fetch retry queue (§9.10) using the
    states just probed (each due retry on a thread of its own since scope C of the
    2026-11-11 hotfix, so no download holds the tick up). Per-printer probes fan
    out so a slow/offline printer doesn't block the rest. Best-effort throughout.

    Returns True when the fleet is BUSY (any printer in-progress or on a terminal
    screen) so the loop can poll on the FAST cadence; False when everything is
    idle/offline (back off to the slow cadence). The return is the only signal
    the adaptive loop needs — it never raises."""
    from concurrent.futures import ThreadPoolExecutor
    try:
        printer_map = locations_db.get_active_printer_map()
        _, fb_url = config_loader.get_api_urls()
    except Exception:
        return False
    names = sorted({info.get('printer_name') for info in printer_map.values()
                    if info.get('printer_name')})
    if not names:
        return False

    probed = {}

    def _probe(name):
        try:
            state_info = prusalink_api.get_printer_state(fb_url, name)
        except Exception:
            state_info = None
        probed[name] = state_info  # distinct keys per thread → GIL-safe
        # Group 65.1 (2): lost and back, said once each, before the edge (so a print
        # that ended unseen is named from the latch the edge is about to clear). A
        # printer back mid-print is said after it, from the progress its job read
        # brings up to date.
        back = None
        try:
            back = _note_contact(name, state_info)
        except Exception as e:
            try:
                state.logger.debug(f"contact note failed for {name}: {e}")
            except Exception:
                pass
        try:
            _track_print_edge(name, state_info, fb_url)
        except Exception as e:
            try:
                state.logger.debug(f"cancel-monitor probe failed for {name}: {e}")
            except Exception:
                pass
        if back:
            try:
                _say_back_printing(name, back)
            except Exception:
                pass

    workers = max(1, min(8, len(names)))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(_probe, names))

    # Prune tracker entries for printers no longer in the map so a removed /
    # renamed printer's stale latch can't linger or mis-fire on re-add.
    with _PRINT_TRACKER_LOCK:
        for stale in [p for p in _PRINT_TRACKER if p not in names]:
            _PRINT_TRACKER.pop(stale, None)
    with _CONTACT_LOCK:
        for stale in [p for p in _CONTACT if p not in names]:
            _CONTACT.pop(stale, None)

    # Slice 7: persist the latch snapshot so an in-flight print survives an FCC /
    # host restart (reconciled on monitor start via _recover_print_tracker_on_
    # start). Best-effort — print_tracker_store.save swallows its own errors.
    _save_latch()

    # Retry any cancels whose gcode was download-locked at the edge (§9.10).
    try:
        _process_pending_cancel_fetches(probed, fb_url)
    except Exception as e:
        try:
            state.logger.debug(f"cancel-fetch retry pass failed: {e}")
        except Exception:
            pass

    # Tell the loop whether to stay FAST: any reachable printer that is NOT
    # idle/ready is "busy" — printing, paused, ATTENTION (filament prompt), BUSY,
    # or sitting on a terminal STOPPED/ERROR/FINISHED screen. Poll fast across
    # that whole window so a cancel→restart is sampled in time and the deferred-
    # fetch lock drains soon after the screen clears. Offline (None/'') and
    # idle/ready → back off to the slow cadence.
    busy = False
    for st in probed.values():
        s = str((st or {}).get('state', '')).upper()
        if s and s not in _IDLE_READY_STATES:
            busy = True
            break
    return busy


# ---------------------------------------------------------------------------
# Group 65.1 (2): one line when FCC loses contact with a printer, one when it's back
# (Derek, 2026-11-09: "the biggest problem, is if the network drops mid print, and fcc
# doesn't receive data when everything re-connects"). A failed probe answered None
# without a word, and hub.log held no printer line all day. Three failed monitor probes
# in a row count as lost (30 s at the busy pace, 90 s at the idle one): a WARNING while
# a print is latched, INFO otherwise (switching a printer off is normal). Silent for a
# printer with no PrusaLink IP saved (the boot check names those), for one that hasn't
# answered since FCC started, and for a one- or two-probe blip. Only the monitor's own
# probes count, never the heartbeat's. In memory: a restart starts afresh, and restart
# recovery says once when a latched print's printer is silent.
# {printer: {"misses": n, "since": first failed probe's time, "said": "lost" said,
#            "answered": answered since FCC started, "last": its last state}}
_CONTACT = {}
_CONTACT_LOCK = threading.Lock()
_LOST_AFTER_MISSES = 3
# Group 65.1 (3): while contact stays lost, how often FCC asks again whether the
# printer is on the network (a refused connection, or a ping).
_REACH_EVERY_S = 300
# Group 65 fix review 2 (WA5): a resume FCC sees after lost contact within this much of the
# park's frozen progress is the park's own resume (a poll or two of printing).
_RESUME_SLACK = 0.02


def _reach_verdict(name):
    """Group 65.1 (3): why FCC can't reach a printer. "prusalink" (it is on the network,
    and PrusaLink isn't answering: on 2026-11-09 the printers answered ping while every
    TCP port timed out, and only a reset brought PrusaLink back), "none" (it doesn't
    answer at all: off, or off the network), or None when FCC can't tell (no IP saved,
    or the container may not ping). A refused connection proves the printer is there
    with no ping; otherwise one ICMP echo with a 1 s limit (prusalink_api.icmp_echo).
    Never raises."""
    try:
        why = prusalink_api.last_probe_failure(name)
        if why == "refused":
            return "prusalink"
        if why == "not_prusalink":
            # Group 65 fix review (WT4 / WA4): something answered, but not as PrusaLink (not
            # JSON at all): no ping. PrusaLink answering in a way FCC can't read is pinged.
            return "address"
        if isinstance(why, str) and why.startswith("http "):
            # Group 65 review (RW2): PrusaLink answered, with an error. No ping, and words
            # of their own: a key the printer no longer takes is no stuck PrusaLink, and a
            # restart wouldn't change it.
            return "login" if why in ("http 401", "http 403") else "error"
        creds = prusalink_api.fetch_printer_credentials(None, name) or {}
        echo = prusalink_api.icmp_echo(creds.get("ip_address"), timeout=1.0)
        return None if echo is None else ("prusalink" if echo else "none")
    except Exception:
        return None


def _reach_words(name, verdict, printing):
    """The verdict in words ('' when FCC can't tell): it never says a printer is off
    unless the printer didn't answer a ping, and never that PrusaLink is stuck when it
    answered with an error ("login", "error"; Group 65 review, RW2)."""
    shown = print_deduct._esc(name)
    if verdict == "prusalink":
        return (f"{shown} is on the network, but PrusaLink isn't answering. Restarting the printer brings "
                f"it back" + (", but a restart ends a print: wait until its print is done." if printing else "."))
    if verdict == "none":
        return f"{shown} doesn't answer at all (off, or off the network)."
    if verdict == "address":
        return (f"Something answers at {shown}'s address, but not as PrusaLink: check the address in Settings, "
                f"🔌 Printer Connections.")
    if verdict in ("login", "error"):
        code = print_deduct._esc(str(prusalink_api.last_probe_failure(name) or "").replace("http ", "HTTP "))
        if verdict == "login":
            return (f"{shown}'s PrusaLink answers, but turns FCC's API key away ({code}): check the key in "
                    f"Settings, 🔌 Printer Connections.")
        return f"{shown}'s PrusaLink answers, but with an error ({code})."
    return ""


def reach_of(name):
    """Group 65.1 (3), for the heartbeat: the verdict while FCC has lost contact with
    the printer ("prusalink" or "none"), else None (no contact lost, or FCC can't tell)."""
    with _CONTACT_LOCK:
        rec = _CONTACT.get(name)
        return rec.get("verdict") if rec and rec.get("said") else None


def _how_long(seconds):
    """'40 s', '12 min', '2 h 38 min', '3 days 4 h': a gap in words (print_deduct's,
    which the review's lines use too)."""
    return print_deduct._how_long(seconds)


def _lost_contact_from(entry, cur):
    """Group 65.1 (1): the facts of an end (or a job change) FCC saw only after it lost
    sight of the print, from the latch's stamps (3 failed probes or more since it last
    saw it, 65.1 (2)'s rule), else None: {progress (the latch's, as the edge reaches
    it), seen_at (FCC's last good probe of it), lost_at (the first failed one),
    back_at (now), back_state (what the printer says now), why: "lost"}."""
    if not entry or int(entry.get('misses') or 0) < _LOST_AFTER_MISSES:
        return None
    out = {"progress": print_deduct._reached_at_least(entry.get('progress', 0.0) or 0.0,
                                                     entry.get('swap_log'), entry.get('pause_progress')),
           "seen_at": entry.get('seen_at'), "lost_at": entry.get('lost_at'),
           "back_at": time.time(), "back_state": cur, "why": entry.get('lost_why') or "lost"}
    if entry.get('lost_silent'):
        # The end check of Group 68 (B2): stamped across a restart the printer was silent at
        # (_recover_one_print_latch), as against one it answered at.
        out["silent"] = True
    return out


def _confirms_latch(entry, job):
    """Whether a job read names the latched print (Group 65 review, OR6 / RW7): its job
    id, or with no id on either side its file. A failed read names nothing."""
    if not isinstance(job, dict) or not job:
        return False
    blank = (None, '', '0', 0)
    jid, latched = job.get('job_id'), entry.get('job_id')
    if jid not in blank or latched not in blank:
        return jid not in blank and str(jid) == str(latched)
    return bool(job.get('filename')) and str(job.get('filename')) == str(entry.get('filename'))


def _names_other_job(entry, job):
    """Whether a job read names a print other than the latched one (a real job id that
    isn't the latch's; Group 65 fix review, WT3)."""
    if not isinstance(job, dict):
        return False
    blank = (None, '', '0', 0)
    jid = job.get('job_id')
    return jid not in blank and entry.get('job_id') not in blank and str(jid) != str(entry.get('job_id'))


def _end_lost_stretch(entry, job=None, keep_bound=False, reached=None, placed=False):
    """FCC sees the latched print again: its lost-contact facts go. A park read taken
    before a lost stretch is kept only when the printer is still in that park (the job
    read's frozen progress is the read's own: the print never moved; Group 65 fix
    review, WT5: a 30 s blip at a park dropped it and took none, and a spool loaded at
    the prompt was read as the print's); else it is dropped and the park FCC sees now
    is read afresh (Group 65 review, OR5: across the stretch FCC can't tell whether the
    print resumed, with that spool or another, and parked again). Group 72: a spool may
    have been changed at a pause FCC didn't see in it, so one scanned after it has no cut
    (`unseen_run`, `reached` being where FCC last saw the print) until FCC sees a pause
    again; `placed`: this look saw the print go on from the very park it was lost at."""
    if int(entry.get('misses') or 0) >= _LOST_AFTER_MISSES and entry.get('filename') and not placed:
        _note_unseen_run(entry, reached)
    park = entry.get('park_heads')
    if int(entry.get('misses') or 0) >= _LOST_AFTER_MISSES and isinstance(park, dict):
        try:
            # Group 65 fix review 2 (WA2): at any paused state of that park (the printer can
            # show PAUSED or BUSY once a filament is loaded at the prompt; fix review 3, WX2:
            # BUSY was left out).
            still = (entry.get('state') in _PARK_STATES and isinstance(job, dict)
                     and job.get('progress') is not None and park.get('progress') is not None
                     and abs(float(job['progress']) - float(park['progress'])) < 1e-6)
        except (TypeError, ValueError):
            still = False
        if not still:
            entry.pop('park_heads', None)
            entry.pop('park_read', None)
            entry.pop('park_reads', None)
    entry.pop('misses', None)
    entry.pop('lost_at', None)
    entry.pop('lost_why', None)
    entry.pop('lost_silent', None)
    if entry.get('filename'):
        entry['seen_at'] = time.time()
    elif not keep_bound:
        # Group 65 fix review 4 (WY6): a restart's bound for a print it would meet at a park,
        # and when FCC lost sight of an idle printer, spent once FCC sees the printer with no
        # such print. Fix review 5 (WZ1 / AZ1): `keep_bound`, a park tick whose job read named
        # no print, can't say so: the bound stays for the tick that meets the print.
        entry.pop('unseen_from', None)
        entry.pop('unseen_since', None)


def _met_at_park(entry, job, progress):
    """Group 65 fix review 4 (WY1 / WY7): the latch of a print FCC first meets at a park
    with nothing latched (the printer was idle when FCC lost sight of it, or FCC was down
    when the print started; a restart that found FCC held the print before it): latched
    as a park's job change latches the print it finds (WA1), so the park's read runs and
    takes the spools there as its start (WX1), and the frozen progress is its sample
    (WX7). `met_at_park` marks it until its start is read. `unseen_from` (WY6): when FCC
    last saw the printer before, from the old latch, so a weighing at the prompt before
    FCC saw the park is one FCC can't place."""
    new = {'state': 'ATTENTION', 'job_id': job.get('job_id'), 'filename': job.get('filename'),
           'seen_at': time.time(), 'met_at_park': True}
    if progress is not None:
        new['progress'] = float(progress)
    old = entry or {}
    since = next((old.get(k) for k in ('unseen_from', 'seen_at', 'lost_at', 'unseen_since')
                  if old.get(k) is not None), None)
    try:
        if since is not None:
            new['unseen_from'] = float(since)
            if new['seen_at'] - float(since) > _UNSEEN_GAP_S:
                new['start_unseen'] = float(since)      # Group 72 (_began_unseen)
    except (TypeError, ValueError):
        pass
    return new


def _first_met_at_park(printer_name, cur, job):
    """The job read of a print FCC first meets at a park (Group 65 fix review 4, WY1 /
    WY7), or None: the printer at ATTENTION with nothing latched, the read naming a print
    (a real job id and its file) that FCC holds nothing for (_held_for_restart: no
    ledger entry, review or queued record). Off the tracker lock: the stores are read."""
    if cur != 'ATTENTION' or not isinstance(job, dict) or _latched(printer_name):
        return None
    if job.get('job_id') in (None, '', '0', 0) or not job.get('filename'):
        return None
    try:
        if _held_for_restart(printer_name, job.get('job_id')) is not None:
            return None
    except Exception:
        return None
    return job


def _say_other_end(name, fire, job, cur, restart=False, held=False):
    """Group 65 review (RW7): an end FCC saw after it lost sight of the printer that
    isn't the latched print's, or that FCC can't tie to it, in words. The latched print
    goes to 🛑 Review either way. `restart`: FCC itself was down (Group 65 fix review 2,
    WA7), not the printer out of sight. `held` (fix review 3, WX8): FCC already holds the
    latched print (its line says how), so only the other print is said."""
    shown = print_deduct._esc(name)
    unseen = "while FCC was restarting" if restart else "while FCC couldn't see the printer"
    was = (f"'{print_deduct._esc(fire.get('filename'))}'"
           + (f" (job {print_deduct._esc(fire.get('job_id'))})" if fire.get('job_id') not in (None, '') else ""))
    ended = "finished" if cur in _COMPLETE_TERMINAL_STATES else "stopped"
    jid = (job or {}).get('job_id')
    tail = "" if held else f", and 🛑 Review asks about {was}"
    # Group 68's review (X1): with print-file downloads off nothing is charged or reviewed,
    # so only what FCC saw is said; the latched print's end is the 🔕 line's.
    charging = _downloads_on()
    if jid not in (None, '', '0', 0):
        other = f"job {print_deduct._esc(jid)}" + (f" ('{print_deduct._esc(job.get('filename'))}')"
                                                    if job.get('filename') else "")
        more = (f" FCC never saw {other} print, so it charged nothing for it (weigh its spools to "
                f"true them up){tail}." if charging else "")
        state.add_log_entry(
            f"📡 {shown}: the print that {ended} {unseen} is {other}, not {was}, the "
            f"one FCC last saw.{more}", "WARNING", "ffaa00")
    elif held:
        more = (": FCC never saw it print, so it charged nothing for it (weigh its spools to true them up)"
                if charging else "")
        state.add_log_entry(
            f"📡 {shown}: another print {ended} {unseen}, and FCC couldn't read which{more}.",
            "WARNING", "ffaa00")
    elif charging:
        state.add_log_entry(
            f"📡 {shown}: FCC couldn't read which print {ended} {unseen.replace('FCC', 'it')}, so {was} goes "
            f"to 🛑 Review instead of being charged as {ended}.", "WARNING", "ffaa00")


def _restart_contact(entry, progress, cur):
    """Group 65.1 (1): restart recovery's reviews: FCC last saw the print before it
    restarted (the NAS power cut Derek named), whatever the printer did meanwhile."""
    return {"progress": float(progress or 0.0), "seen_at": entry.get('seen_at'),
            "lost_at": entry.get('lost_at'), "back_at": time.time(), "back_state": cur,
            "why": "restart"}


def _latched(name):
    """A copy of the printer's latch while it holds a print, else None."""
    with _PRINT_TRACKER_LOCK:
        entry = dict(_PRINT_TRACKER.get(name) or {})
    return entry if entry.get('filename') else None


def _latch_pct(latch):
    return max(0.0, min(1.0, float(latch.get('progress') or 0.0))) * 100


def _doing_words(latch):
    """"it was printing 'x.bgcode' (~30%)": the latched print, its file escaped."""
    verb = {"PAUSED": "paused in", "PAUSING": "paused in",
            "ATTENTION": "waiting at a prompt in"}.get(str(latch.get('state') or '').upper(), "printing")
    return f"it was {verb} '{print_deduct._esc(latch.get('filename'))}' (~{_latch_pct(latch):.0f}%)"


_STATE_WORDS = {"IDLE": "idle", "READY": "ready", "OPERATIONAL": "idle", "FINISHED": "on its finished screen",
                "STOPPED": "on its stopped screen", "ERROR": "showing an error", "BUSY": "busy",
                # Group 65 review (WD2): a state with no print latched (a prompt from its menu).
                "ATTENTION": "waiting at a prompt", "PRINTING": "printing", "PAUSED": "paused",
                "PAUSING": "pausing", "RESUMING": "resuming"}


def _state_said(state_word):
    """A printer's state as a log line says it: FCC's own words, else the state itself,
    lower-cased and escaped (Group 65 review, PR2: a state is the printer's text, and the
    Activity Log draws its lines as HTML)."""
    return _STATE_WORDS.get(state_word) or print_deduct._esc(str(state_word or 'idle').lower())


def _note_contact(name, state_info):
    """Keep the printer's contact record and say "lost" once. Returns what to say
    after the edge for a printer back mid-print ({"gap", "state"}), else None (a
    printer back at the end of a print, or idle, is said here, before its edge)."""
    now = time.time()
    with _CONTACT_LOCK:
        rec = _CONTACT.setdefault(name, {"misses": 0, "since": None, "said": False,
                                         "answered": False, "last": None})
        if state_info is None:
            if not rec["answered"] or prusalink_api.last_probe_failure(name) == "no_ip":
                return None
            rec["misses"] += 1
            if rec["since"] is None:
                rec["since"] = now
            if rec["said"]:
                # Group 65.1 (3): still lost; every 5 minutes FCC asks again why.
                if now - float(rec.get("asked_at") or 0) < _REACH_EVERY_S:
                    return None
                rec["asked_at"] = now
                recheck, was = True, rec.get("verdict")
            elif rec["misses"] < _LOST_AFTER_MISSES:
                return None
            else:
                rec["said"] = True
                rec["asked_at"] = now
                recheck, was = False, None
            last = rec["last"]
        else:
            cur = str(state_info.get('state') or '').upper()
            was_said, since = rec["said"], rec["since"]
            rec.update(misses=0, since=None, said=False, answered=True, last=cur, verdict=None, asked_at=None)
            if not was_said:
                return None
    shown = print_deduct._esc(name)
    if state_info is None:
        latch = _latched(name)
        verdict = _reach_verdict(name)             # off the lock: a ping waits up to 1 s
        with _CONTACT_LOCK:
            if name in _CONTACT:
                _CONTACT[name]["verdict"] = verdict
        words = _reach_words(name, verdict, bool(latch))
        if recheck:
            # Said only when it changed, and only for a verdict FCC could reach.
            if verdict and verdict != was:
                state.add_log_entry(f"📡 {words}", "WARNING" if latch else "INFO",
                                    "ffaa00" if latch else "6cb2eb")
            return None
        if latch:
            state.add_log_entry(f"📡 Lost contact with {shown}: {_doing_words(latch)} when FCC last "
                                f"saw it.{' ' + words if words else ''}", "WARNING", "ffaa00")
        else:
            state.add_log_entry(f"📡 Lost contact with {shown} (it was {_state_said(last)})."
                                f"{' ' + words if words else ''}", "INFO", "6cb2eb")
        return None
    gap = _how_long(now - since) if since else None
    if cur in _INPROGRESS_PRINT_STATES or cur == 'ATTENTION':
        return {"gap": gap, "state": cur}
    after = f" after {gap}" if gap else ""
    latch = _latched(name)
    if latch:
        if cur in _IDLE_READY_STATES:
            # Group 68's check (H1): the promise is written only while it is true. With
            # downloads off the edge opens no review, and its 🔕 line says the rest.
            fate = (f"the print FCC last saw at ~{_latch_pct(latch):.0f}% ended while FCC couldn't see it"
                    + ("; 🛑 Review will ask about it." if _downloads_on() else "."))
        else:
            # Group 65 review (WD3 / WD10): a finished or stopped screen may be another
            # print's, and a busy one no end at all: what FCC last saw, and nothing more
            # (the edge that follows says what this end was).
            fate = f"when FCC last saw it, {_doing_words(latch)}."
        state.add_log_entry(f"📡 {shown} is back{after} ({print_deduct._esc(cur)}): {fate}", "INFO", "6cb2eb")
    else:
        state.add_log_entry(f"📡 {shown} is back{after} ({print_deduct._esc(cur)}).", "INFO", "6cb2eb")
    return None


def _say_back_printing(name, back):
    """A printer back mid-print: its state and the progress the edge's job read saw."""
    latch = _latched(name)
    pct = f", ~{_latch_pct(latch):.0f}%" if latch else ""
    after = f" after {back['gap']}" if back.get("gap") else ""
    state.add_log_entry(f"📡 {print_deduct._esc(name)} is back{after} ({print_deduct._esc(back['state'])}{pct}).",
                        "INFO", "6cb2eb")


def _note_silent_at_restart(name, entry):
    """Restart recovery found a latched print's printer silent: say so once, and count
    it as lost, so its first answer is said as "back"."""
    if prusalink_api.last_probe_failure(name) == "no_ip":
        return
    since = None
    for key in ('lost_at', 'seen_at'):
        # Group 65 review (OR4): the gap counts from when FCC lost sight of the print, as
        # the review's own line does, never from FCC's restart.
        try:
            if entry.get(key) is not None:
                since = float(entry[key])
                break
        except (TypeError, ValueError):
            continue
    with _CONTACT_LOCK:
        _CONTACT[name] = {"misses": _LOST_AFTER_MISSES, "since": since if since is not None else time.time(),
                          "said": True, "answered": True, "last": str(entry.get('state') or '').upper()}
    state.add_log_entry(f"📡 {print_deduct._esc(name)} hasn't answered since FCC restarted; "
                        f"{_doing_words(entry)} when FCC last saw it.", "WARNING", "ffaa00")


def _stamp_charging(rec):
    """The deferred-fetch loop's persistent claim on a queued completion (Group 56
    review, round 4): its entry is re-saved with `charging_since` right before the
    deduct's first spool write. A write FCC can't make (a full or read-only disk)
    raises here, before anything is charged; once it lands, every later tick, in
    this process or one after a restart, gives the job up instead of charging it
    again (the round-3 claim was a plain re-save made earlier, so a restart could
    charge a job whose ledger write had failed). Since scope C (hotfix 2026-11-11)
    the live completion edge stamps the record it wrote before its download the
    same way, so a restart mid-charge never charges twice there either."""
    stamped = dict(rec)
    stamped["charging_since"] = time.time()
    cancel_fetch_store.add_pending(stamped)


def _abandon_completion(printer, job_id, filename, why, say=True):
    """Give a queued completion up for good: its deduct may have charged the
    spools without recording the job. Never charged again by this process (the
    guard set, added FIRST: the drop is a write too and may fail on the same
    disk) nor a later one (the entry's `charging_since` stamp); the ERROR line is
    logged once per process. `say=False`: the caller logs a line of its own (the
    live completion edge's "deduct failed" line). Returns what it had charged, in words for
    that line (print_deduct.charged_midway; Group 72: a print whose changes were answered opens
    no card, so nothing else named its spools)."""
    key = (str(printer), str(job_id))
    with _ABANDON_LOCK:
        first = key not in _ABANDONED_COMPLETIONS
        _ABANDONED_COMPLETIONS.add(key)
    try:
        so_far = print_deduct.charged_midway(cancel_fetch_store.get_pending(printer, job_id) or {}) if first else ""
        cancel_fetch_store.pop_pending(printer, job_id)
    except Exception:
        so_far = ""
    if first and say:
        try:
            state.add_log_entry(
                f"❌ Completed-print deduct for {printer} ('{print_deduct._esc(filename)}') "
                f"not retried: {print_deduct._esc(why)}."
                f"{so_far or ' It may have charged the spools already; weigh the spool to true it up.'}",
                "ERROR", "ff4444")
        except Exception:
            pass
    return so_far


def _process_pending_cancel_fetches(states, fb_url):
    """Service the deferred-fetch queue (§9.10): for each cancelled print whose
    gcode couldn't be downloaded at the edge (selected-file LOCK), re-attempt the
    compute ONCE the printer has left STOPPED (the file un-locks → IDLE), then
    stash the 🛑 Review and drop the queue entry. Gives up after
    _CANCEL_FETCH_MAX_AGE_S, never sooner, with a "weigh the spool" warning or the
    "couldn't measure" review (_give_up_fetch); a file that downloaded and couldn't
    be read, or a compute that raised, is tried less often after a few failures
    (Group 64.4 / 64.2 (3), _waiting).

    `states` maps printer_name -> the state dict get_printer_state returned this
    tick (or None when offline). Best-effort per entry; one bad record never
    blocks the rest.

    Scope C (hotfix 2026-11-11): this only decides which records are due. Each due
    record's compute (the download, then the review or the completion deduct)
    runs on a daemon thread of its own (_start_fetch_retry), so the tick returns at
    once and every printer keeps being watched while an INDX file trickles in at
    ~15 KB/s; inline when _CANCEL_DEDUCT_RUN_ASYNC is False (tests). A print a
    thread of this process is computing (claimed: its live edge, or an earlier
    tick's retry) is skipped, and a printer with a download in flight gets no
    second one until it ends. After a restart nothing is claimed, so a record the
    live edge wrote before a download that died with FCC is retried here, by the
    same state gate.

    Group 68.6: while print-file downloads are off, it does nothing: a record
    already queued stays queued, and keeps its 72-hour window for when they are on
    again (FCC's start says in hub.log how many wait: _note_print_file_downloads_off).
    """
    if not prusalink_api.print_file_downloads_on():
        return
    pendings = cancel_fetch_store.list_pending()
    if not pendings:
        return
    now = time.time()
    for rec in pendings:
        try:
            printer = rec.get("printer_name")
            job_id = rec.get("job_id")
            filename = rec.get("filename")
            progress = float(rec.get("progress", 0.0) or 0.0)
            kind = rec.get("kind", "cancel")  # 'cancel' (review) | 'complete' (auto-apply)
            ambiguous = bool(rec.get("ambiguous", False))  # cancel-review "couldn't confirm" flag
            if printer and job_id not in (None, "") and _fetch_claimed(printer, job_id):
                # A thread of this process is computing it right now (its live edge,
                # or an earlier tick's retry): that thread settles the record.
                continue
            if not printer or job_id in (None, ""):
                cancel_fetch_store.pop_pending(printer, job_id)
                if printer and filename:
                    # Its queue line promised a deduct: say why there won't be one
                    # (no job id to hold it on; Group 56 review, round 2).
                    state.add_log_entry(
                        f"⚠️ {printer}: FCC can't hold the deduct for "
                        f"'{print_deduct._esc(filename)}': the printer gave no job id for it "
                        f"— weigh the spool to true it up.", "WARNING", "ffaa00")
                continue

            if (str(printer), str(job_id)) in _ABANDONED_COMPLETIONS:
                # Given up on (below): the drop may not have landed (a full disk
                # can't write the queue either). Never charge it again: only retry
                # the drop.
                cancel_fetch_store.pop_pending(printer, job_id)
                continue

            # Resolved elsewhere (confirmed/dismissed, or a review already
            # stashed) → drop the queue entry. Keeps "ledger/review ⟹ no fetch".
            if (print_deduct_ledger.was_deducted(printer, job_id)
                    or cancel_review_store.has_pending(printer, job_id)):
                cancel_fetch_store.pop_pending(printer, job_id)
                continue

            if kind == "complete" and rec.get("charging_since"):
                # A deduct of this job got as far as charging (this process or one
                # before a restart) and never recorded the job: its spools may
                # already be charged. Never charge it again (Group 56 review, round 4).
                _settle_stamped(printer, job_id, filename)
                continue

            # Give up after the max-age window so a deleted/abandoned file's
            # entry can't linger forever: never sooner, whatever keeps failing
            # (Derek, 2026-11-20: "I'd rather do that than just stop because
            # something isn't working").
            first_seen = float(rec.get("first_seen", now) or now)
            if now - first_seen > _CANCEL_FETCH_MAX_AGE_S:
                _give_up_fetch(rec)
                continue

            # Gate on state: the selected file is reliably download-UNLOCKED only
            # once the printer is genuinely IDLE/READY (the print cleared off the
            # screen). Any other reachable state means it's still busy/locked —
            # PRINTING (new job), the cancel screen (STOPPED/ERROR), the finish
            # screen (FINISHED), an ATTENTION filament-prompt, or a transient BUSY
            # — so wait. Offline (None/'') → wait. (Allow-list, not deny-list, so
            # we never hammer Buddy's tiny HTTP pool retrying a locked file mid-
            # ATTENTION — the live Core One @91% bug, 2026-06-13.)
            st = states.get(printer)
            cur = str((st or {}).get("state", "")).upper() if st else ""
            if cur not in _IDLE_READY_STATES:
                continue

            if kind == "complete":
                # Re-check the flag HERE, not just at the edge: a completion can
                # sit queued behind the finish-screen lock for up to 72h without a
                # ledger record. If the cutover is rolled back in that window (flag
                # OFF + FilaBridge restarted), FilaBridge owns completions again —
                # firing FCC's deduct now would double-bill (the ledger can't span
                # processes). Abandon the queued completion instead.
                if not _fcc_owns_completion_deduct():
                    cancel_fetch_store.pop_pending(printer, job_id)
                    continue

            # Group 64.4 / 64.2 (3): a file that downloaded and couldn't be read, or
            # a compute that raised, more than print_deduct._FETCH_FAST_TRIES times
            # waits longer each time (`next_try_at`), so a stuck 11 MB file isn't
            # pulled off the printer's USB stick every 30 seconds, and the printer's
            # other queued prints go ahead meanwhile. "Try again now" ends the wait.
            if _waiting(rec, now):
                continue

            # Due. One download per printer at a time (scope C): a printer with
            # one in flight (a live edge's, or an earlier tick's retry) waits for
            # a later tick. Then this print is claimed and computed on a thread of
            # its own, so the tick goes on watching every printer meanwhile.
            if _printer_fetching(printer):
                continue
            key = _claim_fetch(printer, job_id)
            if key is None:
                continue
            _start_fetch_retry(rec, fb_url, key)
        except Exception as e:
            # A malformed record (or a store that couldn't be read or written):
            # it stays queued, and one bad record never blocks the rest.
            try:
                state.logger.debug(f"cancel-fetch retry failed for {rec}: {e}")
            except Exception:
                pass


def _waiting(rec, now):
    """Whether a record waits out a slow retry now (Group 64.4 / 64.2 (3)): its
    `next_try_at` (set after print_deduct._FETCH_FAST_TRIES failures of a file that
    couldn't be read, or of a compute that raised) is still ahead. A record with
    none, or one the queue can't read, is due."""
    try:
        due = rec.get("next_try_at")
        return due is not None and float(due) > now
    except (TypeError, ValueError):
        return False


def _give_up_fetch(rec):
    """Give a queued print up for good, at the end of its 72-hour window (the
    window's branch, made one helper by Group 64.4; Derek, 2026-11-20: never sooner).

    A completion FCC owns is never recorded at 0 g without a review (Group 56.3):
    the "couldn't measure" card writes no ledger entry and holds the job (a pending
    review drops any later fetch entry) until Discard. First the crash guard the
    deduct entry points use: a retry that charged the spools and stashed an
    uncharged-grams card, then died before its ledger write, is a deducted job, not
    an unmeasured one. An ambiguous end may have been a completion (Group 56
    review, round 3): its queue line promised a review, so it gets the card too,
    and nothing auto-charges on that path. The card's reason is "compute_failed"
    when its last failure was a compute that raised (`last_failure` "raise"), else
    "no_download" ("FCC couldn't download or read its file"). A true cancel, and a
    completion FCC doesn't own, are recorded at 0 g with one "weigh the spool"
    line, so they can't re-queue."""
    printer = rec.get("printer_name")
    job_id = rec.get("job_id")
    filename = rec.get("filename")
    progress = float(rec.get("progress", 0.0) or 0.0)
    kind = rec.get("kind", "cancel")
    ambiguous = bool(rec.get("ambiguous", False))
    last = rec.get("last_failure")
    reason = "compute_failed" if last == "raise" else "no_download"
    if kind == "complete" and _fcc_owns_completion_deduct():
        if not print_deduct._shortfall_card_exists(printer, job_id, filename, 1.0):
            print_deduct._stash_unresolved_review(
                printer, filename, job_id, 1.0, usage_map=None,
                progress_unknown=True, reason=reason)
        cancel_fetch_store.pop_pending(printer, job_id)
        return
    if kind != "complete" and ambiguous:
        print_deduct._stash_unresolved_review(
            printer, filename, job_id, progress, usage_map=None,
            progress_unknown=True, ambiguous=True, reason=reason)
        cancel_fetch_store.pop_pending(printer, job_id)
        return
    pct = max(0.0, min(1.0, progress)) * 100
    hrs = _CANCEL_FETCH_MAX_AGE_S // 3600
    shown = print_deduct._esc(filename)
    if last == "raise":
        how = " (its deduct kept failing)"
    elif last == "decode":
        how = " (its file downloaded but couldn't be read)"
    else:
        how = ""
    if kind == "complete":
        line = (f"✅ Gave up fetching the completed print's gcode on {printer} "
                f"('{shown}') after {hrs}h{how} — no deduct recorded. "
                f"Weigh the spool to true it up.")
    else:
        line = (f"🛑 Gave up fetching the cancelled print's gcode on {printer} "
                f"('{shown}', ~{pct:.0f}%) after {hrs}h{how} — no partial deduct. "
                f"Weigh the spool to true it up.")
    state.add_log_entry(line, "WARNING", "ffaa00")
    print_deduct_ledger.record_deduct(printer, job_id, filename=filename,
                                      scale=progress, grams=0)
    cancel_fetch_store.pop_pending(printer, job_id)


def _settle_stamped(printer, job_id, filename):
    """A queued completion stamped `charging_since` that never recorded the job: a
    deduct of it got as far as charging (this process, or one before a restart)
    and its spools may already be charged, so it is never charged again (Group 56
    review, round 4). If its uncharged-grams card exists, the charges finished (the
    card is stashed after them): the 43.2 crash guard records the job. Otherwise
    it is given up with one ERROR line. The queue and the live edge both settle a
    stamped record here."""
    if print_deduct._shortfall_card_exists(printer, job_id, filename, 1.0):
        cancel_fetch_store.pop_pending(printer, job_id)
        return
    _abandon_completion(printer, job_id, filename,
                        "a deduct of it was interrupted after it began charging "
                        "the spools (FCC restarted, or a write failed)")


def _start_fetch_retry(rec, fb_url, key):
    """Run a due record's compute (_run_fetch_retry) on a daemon thread of its own,
    holding `key` (scope C, hotfix 2026-11-11): the download takes 20 minutes on
    the INDX, and inside the tick it stopped every printer being watched. Inline
    when _CANCEL_DEDUCT_RUN_ASYNC is False (tests), as before."""
    if not _CANCEL_DEDUCT_RUN_ASYNC:
        _run_fetch_retry(rec, fb_url, key)
        return
    try:
        threading.Thread(target=_run_fetch_retry, args=(rec, fb_url, key),
                         name=f"fcc-fetch-{key[0]}-{key[1]}", daemon=True).start()
    except Exception:
        _release_fetch(key)            # no thread holds it
        raise


def _compute_fetch(rec, fb_url):
    """A queued record's compute: the completion deduct for kind 'complete', else
    the cancel review (an ambiguous end's flagged)."""
    printer = rec.get("printer_name")
    job_id = rec.get("job_id")
    filename = rec.get("filename")
    start_spools = rec.get("start_spools")  # 22.3: carried for the deferred completion swap check
    swap_log = rec.get("swap_log")  # 22.3(b): ordered mid-print swap history
    end_heads = rec.get("end_heads")  # hotfix 2026-11-11: the heads read when the print ended
    if rec.get("kind", "cancel") == "complete":
        # start_spools + swap_log (if captured before the finish-screen lock)
        # ride the fetch record so the deferred completion still detects a
        # mid-print spool swap (22.3/22.3(b)); None when not captured → auto-apply.
        # The deduct stamps the entry right before its first spool write
        # (_stamp_charging): on a disk FCC can't write, the stamp raises and
        # nothing is charged; once it lands, no later tick or process
        # charges this job again (Group 56 review, rounds 3-4).
        # The heads read when the print ended (end_heads) ride along only when
        # the record has them, so a record queued before the hotfix (and a
        # test's strict stand-in) sees exactly the call it always did.
        return print_deduct.deduct_completed_print(
            printer, filename, job_id, fb_url=fb_url,
            start_spools=start_spools, swap_log=swap_log,
            before_charge=lambda rec=rec: _stamp_charging(rec),
            **({"end_heads": end_heads} if end_heads else {}),
            # Group 65 fix review 3 (RX2): a finish FCC saw only after lost contact.
            **({"lost_contact": rec["lost_contact"]} if rec.get("lost_contact") else {}))
    return print_deduct._create_pending_cancel_review(
        printer, filename, job_id, float(rec.get("progress", 0.0) or 0.0), fb_url=fb_url,
        ambiguous=bool(rec.get("ambiguous", False)),
        **{k: v for k, v in (("end_heads", end_heads), ("start_spools", start_spools),
                             ("swap_log", swap_log),
                             ("lost_contact", rec.get("lost_contact"))) if v})


def _not_in_flight(rec):
    """A queued record a live edge left "in_flight" (FCC stopped during its
    download), marked "awaiting_fetch" on disk and in hand before the queue's
    retry computes it. Returns the record to compute with."""
    def _mark(stored):
        if isinstance(stored, dict) and stored.get("last_status") == print_deduct.FETCH_IN_FLIGHT:
            return dict(stored, last_status="awaiting_fetch")
        return None
    cancel_fetch_store.update_pending(rec.get("printer_name"), rec.get("job_id"), _mark)
    return dict(rec, last_status="awaiting_fetch")


def _run_fetch_retry(rec, fb_url, key):
    """Compute one due record and settle it. An outcome (a review stashed, the
    ledger written, a charged completion, nothing to charge) drops the record; a
    download that still can't be read leaves it queued (the re-queue already bumped
    attempts; the max-age window bounds the retries). A raise keeps the meaning it
    had in the tick: CompletionMayHaveCharged gives the job up, anything else
    leaves it queued for the next tick. The claim is released whatever happens."""
    printer = rec.get("printer_name")
    job_id = rec.get("job_id")
    filename = rec.get("filename")
    try:
        try:
            state.logger.info(f"🔁 {printer}: computing the queued {rec.get('kind', 'cancel')} "
                              f"of job {job_id} on its own thread.")
        except Exception:
            pass
        if rec.get("last_status") == print_deduct.FETCH_IN_FLIGHT:
            # A live edge's download that died with FCC (review fix). The queue
            # retries only at IDLE / READY, where the cancel or finish screen is
            # already clear, so a failure here must not log the "clear the screen"
            # nudge _enqueue_cancel_fetch gives an in-flight record's first failure.
            rec = _not_in_flight(rec)
        result = _compute_fetch(rec, fb_url)
        status = result.get("status") if isinstance(result, dict) else None
        if status != "awaiting_fetch":
            # Any terminal outcome (pending review / pending_unresolved / no_usage /
            # skipped) resolves this entry.
            cancel_fetch_store.pop_pending(printer, job_id)
    except print_deduct.CompletionMayHaveCharged as e:
        # The deduct raised once its spool writes had begun (the ledger write
        # failing after them, say): the spools may already be charged, and every
        # later IDLE tick used to charge the footer AGAIN (Group 56 review).
        _abandon_completion(printer, job_id, filename, f"its deduct failed: {e}")
    except Exception as e:
        # Anything else raised before a spool write (a review or queue store
        # that couldn't be written, a malformed record): nothing was charged,
        # so the entry stays queued and the next tick tries again; after
        # print_deduct._FETCH_FAST_TRIES raises, less often (Group 64.2 (3): one
        # that always raised was downloaded again on every idle tick for 72 hours,
        # with only this debug line). The first raise is said once at WARNING.
        try:
            state.logger.debug(f"cancel-fetch retry failed for {rec}: {e}")
        except Exception:
            pass
        _note_compute_raise(printer, job_id, filename, e)
    finally:
        _release_fetch(key)


def _recover_print_tracker_on_start():
    """Slice 7 — power-loss latch persistence. On monitor start, reconcile the
    persisted in-flight latch against each printer's CURRENT state so a cancel
    that happened (or a print that was running) during an FCC / host restart
    isn't silently lost. Resolution table (persisted = was in-progress + a
    latched job):

        now PRINTING, SAME job_id  → it resumed: restore the latch
        now PRINTING, DIFFERENT job → old outcome unknown: warn (manual), latch new
        now STOPPED / ERROR        → cancel/failure: fire the deduct at persisted %
        now FINISHED               → completed: leave to FilaBridge (no deduct)
        now IDLE / READY           → cleared during outage, ambiguous: warn (manual)
        offline (unreachable)      → restore the latch, defer to normal detection
        (no latched job)           → seed the baseline state only

    Idempotent: _dispatch_cancel_edge dedups via the (printer, job_id) ledger +
    review store, so a double restart can't double-deduct."""
    global _LATCH_SAVED_AT, _LATCH_RECOVERING
    # Group 65 fix review 5 (RZ4 / WZ1): when the latch file was last saved, before any
    # save of this process: FCC couldn't see the printers after it (it was down), so a
    # print met at its park after the restart may have begun then.
    try:
        _LATCH_SAVED_AT = os.path.getmtime(print_tracker_store._STORE_PATH)
    except (OSError, TypeError, ValueError, AttributeError):
        _LATCH_SAVED_AT = None
    persisted = print_tracker_store.load()
    if not persisted:
        _LATCH_SAVED_AT = None
        return
    try:
        _, fb_url = config_loader.get_api_urls()
    except Exception:
        fb_url = None
    recovered = 0
    _LATCH_RECOVERING = True        # Group 72: an answer meanwhile saves nothing over the rest
    try:
        for name, entry in list(persisted.items()):
            try:
                if _recover_one_print_latch(name, entry, fb_url):
                    recovered += 1
            except Exception as e:
                try:
                    state.logger.debug(f"print-latch recovery failed for {name}: {e}")
                except Exception:
                    pass
    finally:
        _LATCH_RECOVERING = False
        _LATCH_SAVED_AT = None      # recovery's own: never a later process step's
    if recovered:
        try:
            state.logger.info(
                f"🛑 Reconciled {recovered} persisted print latch(es) after restart.")
        except Exception:
            pass


def _held_for_restart(printer, job_id):
    """Restart recovery found a different job printing (review fix, hotfix
    2026-11-11): what FCC already holds for the print it was latched on, in words
    for its line, or None when it holds nothing (the line then says to weigh the
    spool, as before). Since scope C a live edge queues its print before the
    download, so a print whose end FCC saw before the restart (its reset latch not
    saved) may still be computed by the queue: "weigh the spool" would have the
    print charged on top of the weighing. When it holds nothing, the print goes to
    the ambiguous review (Group 64.3 (6), the hotfix's D8)."""
    try:
        if print_deduct_ledger._is_blank_job(job_id):
            return None
        if print_deduct_ledger.was_deducted(printer, job_id):
            return "FCC had already recorded its deduct."
        if cancel_review_store.has_pending(printer, job_id):
            return "Its review is waiting in 🛑 Review."
        rec = cancel_fetch_store.get_pending(printer, job_id)
        if not isinstance(rec, dict):
            return None
        if not _downloads_on():
            # Group 68's review (X1): the queue downloads nothing while they are off.
            if rec.get("charging_since"):
                return ("A deduct of it had begun charging its spools before the restart; print-file "
                        "downloads are off on this FCC, so FCC says what became of it once they are on again.")
            return ("FCC had already queued it, and print-file downloads are off on this FCC, so it "
                    "waits in the download queue until they are on again.")
        if rec.get("kind") != "complete":
            return "FCC had already queued it, so it opens its review once the printer is idle."
        if rec.get("charging_since"):
            return ("A deduct of it had begun charging its spools before the restart; FCC says "
                    "what became of it once the printer is idle.")
        if not _fcc_owns_completion_deduct():
            return None
        return "FCC had already queued it, so it records its deduct once the printer is idle."
    except Exception:
        return None


def _recover_one_print_latch(name, entry, fb_url):
    """Reconcile one persisted latch (see _recover_print_tracker_on_start for the
    table). Returns True if it acted, False for a no-op (bare entry / completion)."""
    job_id = entry.get('job_id')
    filename = entry.get('filename')
    _put_down_weighed(entry)        # Group 72: weighed after FCC's last look
    # Group 64.2 (10): at least a park's frozen progress and its last recorded swap's
    # point, as at a live edge (the persisted latch keeps both).
    progress = print_deduct._reached_at_least(entry.get('progress', 0.0) or 0.0,
                                              entry.get('swap_log'), entry.get('pause_progress'))
    # Whether a REAL progress was ever sampled for this latched job (the latch sets
    # 'progress' only from a job sample; print_tracker_store round-trips it verbatim).
    # Absent ⇒ unsampled → the ambiguous-idle branch routes to a non-destructive
    # progress_unknown review instead of recovering at a misleading 0% (22.4(6)).
    progress_sampled = 'progress' in entry
    if not (job_id and filename):
        # No latched job (a bare terminal/idle snapshot) — nothing to recover;
        # seed the baseline state so the first edge-detect has a `prev`.
        bare = {'state': str(entry.get('state', '')).upper()}
        # Group 65 fix review 5 (WZ1 / RZ4): what bounds a print FCC may meet at its park
        # next (it began while FCC couldn't see the printer): the bare latch's own, else
        # when the latch file was last saved (FCC was down after that). An idle tick drops it.
        since = next((entry.get(k) for k in ('unseen_from', 'unseen_since') if entry.get(k) is not None),
                     _LATCH_SAVED_AT)
        if since is not None:
            bare['unseen_since'] = since
        with _PRINT_TRACKER_LOCK:
            _PRINT_TRACKER[name] = bare
        return False

    cur_info = prusalink_api.get_printer_state(fb_url, name) if fb_url else None
    cur = str((cur_info or {}).get('state', '')).upper() if cur_info else None
    pct = max(0.0, min(1.0, progress)) * 100

    # Offline on restart → can't resolve; restore the latch and let normal
    # edge-detection handle it when the printer is reachable again (mirrors the
    # in-tick "offline preserves the latch" rule).
    if cur is None:
        restored = dict(entry)
        if fb_url:
            # Group 65 review (WD11): FCC lost sight of the print across its restart and
            # the printer is still silent, so its latch is stamped as lost: the end FCC
            # sees next says FCC last saw the print before it restarted.
            restored['misses'] = max(int(restored.get('misses') or 0), _LOST_AFTER_MISSES)
            restored.setdefault('lost_at', restored.get('seen_at') or time.time())
            restored['lost_why'] = 'restart'
            # The end check of Group 68 (B2): the printer didn't answer, as against the
            # restore below of one that answered at a prompt (stamped 'restart' too).
            restored['lost_silent'] = True
        with _PRINT_TRACKER_LOCK:
            _PRINT_TRACKER[name] = restored
        if fb_url:
            try:
                _note_silent_at_restart(name, entry)   # Group 65.1 (2): the probe ran, and failed
            except Exception:
                pass
        return True

    if cur in _INPROGRESS_PRINT_STATES:
        job = prusalink_api.get_printer_job(fb_url, name) or {}
        cur_jid = job.get('job_id')
        cur_jid = cur_jid if cur_jid not in (None, '', '0', 0) else None
        if cur_jid is not None and str(cur_jid) == str(job_id):
            # Same job still running → it RESUMED. Restore the latch (incl. the
            # progress high-water) so normal detection continues from here. It answered at
            # this restart, so an earlier silent restart's mark goes (the check of the end
            # check's fixes, N2).
            resumed = dict(entry)
            resumed.pop('lost_silent', None)
            if time.time() - float(entry.get('seen_at') or 0) > _UNSEEN_GAP_S:
                _note_unseen_run(resumed)       # Group 72: FCC was down, and saw no pause
            with _PRINT_TRACKER_LOCK:
                _PRINT_TRACKER[name] = resumed
            return True
        # A DIFFERENT job is printing → the old one ended during the outage and
        # we can't tell cancel from completion → the AMBIGUOUS REVIEW, as the live
        # job change routes its outgoing print (Group 64.3 (6); it used to be a
        # WARNING telling Derek to weigh the spool). Its heads are read now, during
        # the next print, and checked against the old print's start snapshot and
        # swap log, so a head changed for the next print is held. Unless FCC already
        # holds the print (its record queued before the restart, its review or its
        # ledger entry): the line then says so. Latch the new job.
        held = _held_for_restart(name, job_id)
        if held:
            state.add_log_entry(
                f"⚠️ {print_deduct._esc(name)}: a print ('{print_deduct._esc(filename)}', ~{pct:.0f}%) was in progress when "
                f"FCC restarted and a different job is printing now. {held}", "WARNING", "ffaa00")
        else:
            if _downloads_on():     # else the 🔕 line says it (Group 68's review, X1)
                state.add_log_entry(
                    f"❓ {print_deduct._esc(name)}: a print ('{print_deduct._esc(filename)}', ~{pct:.0f}%) was in progress when FCC "
                    f"restarted and a different job is printing now — surfacing a review (couldn't "
                    f"confirm completed vs cancelled).", "WARNING", "ffaa00")
            _dispatch_ambiguous_edge(name, filename, job_id, progress, fb_url,
                                     progress_unknown=not progress_sampled,
                                     **_edge_kwargs(print_deduct._validated_start_spools(entry, job_id),
                                                    _swaps_at_end(entry, job_id, down=True),
                                                    "restart",
                                                    lost_contact=_restart_contact(entry, progress, cur),
                                                    began=_began_with(entry)))
        new = {'state': cur, 'job_id': cur_jid, 'filename': job.get('filename'),
               'progress': float(job.get('progress') or 0.0)}
        unseen = _began_unseen(entry, time.time())      # Group 72
        if unseen is not None:
            new['start_unseen'] = unseen
        with _PRINT_TRACKER_LOCK:
            _PRINT_TRACKER[name] = new
        return True

    if cur in _CANCEL_TERMINAL_STATES:
        # Did NOT resume — still STOPPED/ERROR → a real cancel/failure. Fire the
        # deduct from the persisted progress (Derek's "resolve from last pull
        # status if it doesn't resume").
        if not _downloads_on():
            # Group 68's check (H2): with downloads off the dispatch runs no edge, so its 🔕
            # line would say nothing was charged and no review was opened over a charge or
            # a review FCC holds already: what FCC holds is said instead, as at the other
            # doors. (With downloads on the edge's own ledger and review checks decide.)
            held = _held_for_restart(name, job_id)
            if held:
                state.add_log_entry(
                    f"⚠️ {print_deduct._esc(name)}: a print ('{print_deduct._esc(filename)}', ~{pct:.0f}%) was in "
                    f"progress when FCC restarted, and the printer is {_state_said(cur)} now. {held}",
                    "WARNING", "ffaa00")
                with _PRINT_TRACKER_LOCK:
                    _PRINT_TRACKER[name] = {'state': cur}
                return True
        if _downloads_on():         # else the 🔕 line says it (Group 68's review, X1)
            state.add_log_entry(
                f"🛑 Recovering a cancel missed during an FCC restart on {print_deduct._esc(name)} "
                f"('{print_deduct._esc(filename)}', ~{pct:.0f}%) — printer still {print_deduct._esc(cur)}.",
                "WARNING", "ffaa00")
        # Hotfix 2026-11-11: the heads are read now ("restart": FCC was down, so FCC
        # itself moved nothing meanwhile) and checked against the persisted start
        # snapshot and swap log.
        _dispatch_cancel_edge(name, filename, job_id, progress, fb_url,
                              **_edge_kwargs(print_deduct._validated_start_spools(entry, job_id),
                                             _swaps_at_end(entry, job_id, down=True),
                                             "restart",
                                             lost_contact=_restart_contact(entry, progress, cur),
                                             began=_began_with(entry)))
        with _PRINT_TRACKER_LOCK:
            _PRINT_TRACKER[name] = {'state': cur}
        return True

    if cur == "FINISHED":
        if _fcc_owns_completion_deduct():
            # Group 65 fix review (WT1): a finished screen after FCC's restart is the latched
            # print's only when a job read names it (another print may have run and finished
            # while FCC was down): else the latched print opens the ❓ review, as at an idle
            # screen, and the end is said.
            # Group 65 fix review 2 (AV2): what FCC already holds for the print comes first:
            # a completion it queued (it saw the print finish) goes on as that completion
            # whatever the job read says; a ledger entry, a waiting review or a charge begun
            # before the restart is said, and nothing more is dispatched.
            held = _held_for_restart(name, job_id)
            queued = cancel_fetch_store.get_pending(name, job_id) if held else None
            # Group 68's check (H2): with downloads off a queued completion waits in the
            # queue (held's words say so), and nothing is dispatched for it.
            queued_complete = (isinstance(queued, dict) and queued.get("kind") == "complete"
                               and not queued.get("charging_since") and _downloads_on())
            # Group 65 fix review 3 (WX8): the job is read whatever FCC holds, so a finished
            # screen that is another print's is said (FCC never saw that print, and charged
            # nothing for it); what FCC holds still decides what is dispatched (AV2).
            try:
                end_job = prusalink_api.get_printer_job(fb_url, name) or {}
            except Exception:
                end_job = {}
            if held and not queued_complete:
                state.add_log_entry(
                    f"⚠️ {print_deduct._esc(name)}: a print ('{print_deduct._esc(filename)}', ~{pct:.0f}%) was in "
                    f"progress when FCC restarted, and the printer is on its finished screen. {held}",
                    "WARNING", "ffaa00")
                # A held cancel's print can't have finished: the finished screen is another's.
                cancelled = isinstance(queued, dict) and queued.get("kind") != "complete"
                if _names_other_job(entry, end_job) or (cancelled and not _confirms_latch(entry, end_job)):
                    _say_other_end(name, {"filename": filename, "job_id": job_id}, end_job, cur,
                                   restart=True, held=True)
                with _PRINT_TRACKER_LOCK:
                    _PRINT_TRACKER[name] = {'state': cur}
                return True
            if queued_complete:
                if _names_other_job(entry, end_job):
                    _say_other_end(name, {"filename": filename, "job_id": job_id}, end_job, cur,
                                   restart=True, held=True)
                end_job = None
            if end_job is not None and not _confirms_latch(entry, end_job):
                _say_other_end(name, {"filename": filename, "job_id": job_id}, end_job, cur, restart=True)
                _dispatch_ambiguous_edge(name, filename, job_id, progress, fb_url,
                                         progress_unknown=not progress_sampled,
                                         unmeasured_reason="unsampled",
                                         **_edge_kwargs(print_deduct._validated_start_spools(entry, job_id),
                                                        _swaps_at_end(entry, job_id, down=True),
                                                        "restart",
                                                        lost_contact=_restart_contact(entry, progress, cur),
                                                        began=_began_with(entry)))
                with _PRINT_TRACKER_LOCK:
                    _PRINT_TRACKER[name] = {'state': cur}
                return True
            # Phase-2: FCC owns completions → recover the completion deduct missed
            # during the restart. Still FINISHED, and the job read names it: a
            # completion. Idempotent via the (printer, job_id) ledger, so a double
            # restart can't double-deduct.
            if not _downloads_on():
                pass                # the 🔕 line says it (Group 68's review, X1)
            elif queued_complete:
                # Group 65 fix review 4 (WY5): FCC saw this print finish before it restarted
                # (the finished screen may be another print's, said above): its queued deduct
                # goes on, from the spools read when it finished.
                state.add_log_entry(
                    f"✅ {print_deduct._esc(name)}: FCC saw '{print_deduct._esc(filename)}' finish before it "
                    f"restarted and had queued its deduct, so it records it now, from the spools read "
                    f"when it finished.", "INFO")
            else:
                state.add_log_entry(
                    f"✅ Recovering a completion missed during an FCC restart on {print_deduct._esc(name)} "
                    f"('{print_deduct._esc(filename)}') — printer still FINISHED.", "INFO")
            # Group 65 fix review 4 (WY2): FCC had lost sight of the print before it restarted
            # (the persisted latch keeps the stamps), so a spool it weighed meanwhile is held,
            # as the live door holds it (RX2). A queued record keeps its own facts.
            lost = None if queued_complete else _lost_contact_from(entry, cur)
            # 22.3: the persisted entry round-trips start_spools/snapshot_job/swap_log,
            # so a restart AFTER the snapshot was captured still detects a mid-print
            # swap; a restart BEFORE capture has no snapshot → None → auto-apply.
            _dispatch_completion_edge(name, filename, job_id, fb_url,
                                      start_spools=print_deduct._validated_start_spools(entry, job_id),
                                      swap_log=_swaps_at_end(entry, job_id, down=True),
                                      heads_when="restart",
                                      **_edge_kwargs(lost_contact=lost, began=_began_with(entry)))
            with _PRINT_TRACKER_LOCK:
                _PRINT_TRACKER[name] = {'state': cur}
            return True
        # Flag off → FilaBridge still owns completions → no deduct.
        with _PRINT_TRACKER_LOCK:
            _PRINT_TRACKER[name] = {'state': cur}
        return False

    if cur in _IDLE_READY_STATES:
        # in-progress → cleared during the outage. Can't tell a cancelled-then-
        # cleared print from a completed-then-cleared one → route it to the
        # AMBIGUOUS REVIEW (download the now-unlocked file, compute the partial at
        # the persisted progress, surface "couldn't confirm") instead of only
        # telling Derek to weigh. Same machinery + wording as the live ambiguous
        # edge; idempotent via the (printer, job_id) ledger + review store, so a
        # double restart can't double-surface. NEVER auto-deducts.
        # Group 65 fix review 4 (AY3 / WY4): what FCC already holds for the print comes first,
        # as at the other doors (a completion it queued is the queue's: no review is opened).
        # A queued cancel is fired again below: the printer is idle, and the edge computes it
        # with its record's print-end read (the first read wins). With downloads off it waits
        # in the queue, and held's words say so (Group 68's check, H2).
        held = _held_for_restart(name, job_id)
        queued = cancel_fetch_store.get_pending(name, job_id) if held else None
        fires_again = (_downloads_on() and isinstance(queued, dict)
                       and queued.get("kind") != "complete")
        if held and not fires_again:
            state.add_log_entry(
                f"⚠️ {print_deduct._esc(name)}: a print ('{print_deduct._esc(filename)}', ~{pct:.0f}%) was in "
                f"progress when FCC restarted, and the printer is {_state_said(cur)} now. {held}",
                "WARNING", "ffaa00")
            with _PRINT_TRACKER_LOCK:
                _PRINT_TRACKER[name] = {'state': cur}
            return True
        if _downloads_on():         # else the 🔕 line says it (Group 68's review, X1)
            state.add_log_entry(
                f"❓ A print ('{print_deduct._esc(filename)}', ~{pct:.0f}%) was in progress on {print_deduct._esc(name)} when FCC "
                f"restarted and it's now {print_deduct._esc(cur or 'idle')} — surfacing a review (couldn't "
                f"confirm completed vs cancelled).", "WARNING", "ffaa00")
        _dispatch_ambiguous_edge(name, filename, job_id, progress, fb_url,
                                 progress_unknown=not progress_sampled,
                                 unmeasured_reason="unsampled",
                                 **_edge_kwargs(print_deduct._validated_start_spools(entry, job_id),
                                                _swaps_at_end(entry, job_id, down=True),
                                                "restart",
                                                lost_contact=_restart_contact(entry, progress, cur),
                                                began=_began_with(entry)))
        with _PRINT_TRACKER_LOCK:
            _PRINT_TRACKER[name] = {'state': cur}
        return True

    # Any OTHER state (ATTENTION filament-prompt, BUSY, or an unknown transient) =
    # the print is still mid-something, NOT ended. Restore the latch and defer to
    # live edge-detection (mirrors the offline case) — the live monitor fires the
    # cancel/ambiguous/completion edge when it actually reaches a terminal/idle.
    # Group 65 fix review 3 (WX4): what FCC already holds for the print comes first, as at
    # the other doors: its end was handled before the restart (a completion queued, a
    # review waiting, its deduct recorded or begun), so the print at this prompt is
    # another, and the latched one isn't restored over it.
    held = _held_for_restart(name, job_id)
    if held:
        state.add_log_entry(
            f"⚠️ {print_deduct._esc(name)}: a print ('{print_deduct._esc(filename)}', ~{pct:.0f}%) was in progress "
            f"when FCC restarted, and the printer is at {print_deduct._esc(cur)} with another print now. {held}",
            "WARNING", "ffaa00")
        # Group 65 fix review 4 (WY1): the print at this prompt is latched at its park by the
        # first tick (_first_met_at_park), so its park read takes its start; it began after
        # FCC last saw the held print, which bounds a weighing FCC can't place (WY6).
        bare = {'state': cur}
        since = entry.get('seen_at') if entry.get('seen_at') is not None else entry.get('lost_at')
        if since is not None:
            bare['unseen_from'] = since
        with _PRINT_TRACKER_LOCK:
            _PRINT_TRACKER[name] = bare
        return True
    # Group 65 fix review 2 (WA1): stamped as lost across the restart, as a silent
    # printer's is (WD11), so the live edge reads which print a park is, and an end
    # says FCC last saw the print before it restarted. Fix review 3 (WX3 / AX3): unless a
    # job read names the latched print, still at the park FCC read (or at a prompt FCC
    # read no park for): then FCC sees its own print, and its park's read stands.
    restored = dict(entry)
    # The check of the end check's fixes (N2): the printer answered at this restart, so a
    # mark an earlier restart it was silent at left (`lost_silent`, saved with the latch)
    # no longer holds: its end found after this one ended after FCC restarted.
    restored.pop('lost_silent', None)
    try:
        job = prusalink_api.get_printer_job(fb_url, name) or {}
    except Exception:
        job = {}
    park = restored.get('park_heads')
    try:
        at_park = (isinstance(park, dict) and park.get('progress') is not None
                   and job.get('progress') is not None
                   and abs(float(job['progress']) - float(park['progress'])) < 1e-6)
    except (TypeError, ValueError):
        at_park = False
    if _confirms_latch(entry, job) and (at_park or not isinstance(park, dict)):
        with _PRINT_TRACKER_LOCK:
            _PRINT_TRACKER[name] = restored
        return True
    restored['misses'] = max(int(restored.get('misses') or 0), _LOST_AFTER_MISSES)
    restored.setdefault('lost_at', restored.get('seen_at') or time.time())
    restored['lost_why'] = 'restart'
    with _PRINT_TRACKER_LOCK:
        _PRINT_TRACKER[name] = restored
    return True


def _cancel_monitor_loop():
    # Slice 7: reconcile the persisted in-flight latch BEFORE the first tick so a
    # cancel missed during an FCC/host restart is recovered (or surfaced) up front.
    try:
        _recover_print_tracker_on_start()
    except Exception as e:
        try:
            state.logger.warning(f"print-latch recovery pass failed: {e}")
        except Exception:
            pass
    while True:
        busy = False
        try:
            busy = _cancel_monitor_tick()
        except Exception as e:
            try:
                state.logger.warning(f"cancel-monitor tick error: {e}")
            except Exception:
                pass
        # Group 63.2: a spool a weigh archived in place that FCC couldn't take off
        # is tried again from here, FCC's only always-on loop, whatever the printers
        # (the tick returns early with none), on a thread of its own (Group 63
        # review, K29: each try can wait on several Spoolman timeouts, and this
        # loop is the only one that sees a print end). Never raises.
        archive_takeoff.start_retry_pass()
        # Adaptive cadence: fast while the fleet is busy, slow when idle.
        time.sleep(_CANCEL_MONITOR_FAST_S if busy else _CANCEL_MONITOR_IDLE_S)


def _note_print_file_downloads_off():
    """Group 68.6: at FCC's start, one hub.log WARNING when this FCC downloads no
    print file (dev's FCC_PRINT_FILE_DOWNLOADS=off), with how many prints wait in
    its download queue until downloads are on again; and one when the switch is set
    to a value FCC reads as neither off nor on, so downloads are on (Group 68's
    review, C5). Not in the Activity Log: dev's reloader starts FCC again at every
    save. Writes nothing else; never raises."""
    try:
        if prusalink_api.print_file_downloads_on():
            odd = prusalink_api.print_file_downloads_unread()
            if odd is not None:
                state.logger.warning(
                    f"FCC_PRINT_FILE_DOWNLOADS is {odd!r}, which FCC reads as neither off (off, 0, "
                    f"false or no) nor on (on, 1, true or yes), so print-file downloads are on: this "
                    f"FCC charges prints as prod does.")
            return
        waiting = ""
        try:
            count = len(cancel_fetch_store.list_pending() or [])
        except Exception:
            count = 0
        if count:
            waiting = (f" {count} print{'s' if count != 1 else ''} "
                       f"{'wait' if count != 1 else 'waits'} in its download queue until they are on again.")
        state.logger.warning(
            "Print-file downloads are off (FCC_PRINT_FILE_DOWNLOADS): this FCC charges no print."
            + waiting)
    except Exception:
        pass


def _note_printers_missing_credentials():
    """Boot check (Group 56.5; it replaced the FilaBridge Phase-2 creds seed). The
    seed pulled each printer's ip_address + api_key from FilaBridge `GET /printers`
    onto its Type:"Printer" row while FilaBridge still ran; FilaBridge was
    decommissioned on 2026-06-13, so that pull could only fail. A row's PrusaLink
    connection is entered in ⚙️ Settings → 🔌 Printer Connections, and a row
    without an IP stays as it is. This only names, once per boot, the Printer rows
    that have no IP yet: FCC can't read those printers' state or download their
    files (no cancel or completion deduct) until one is entered. No network, no
    write. Best-effort: never blocks startup."""
    try:
        rows = locations_db.load_locations_list()
    except Exception as e:
        state.logger.warning(f"printer-creds check: could not load locations: {e}")
        return
    missing = []
    for r in rows or []:
        if not isinstance(r, dict) or str(r.get('Type', '')).strip().lower() != 'printer':
            continue
        creds = r.get(locations_db.PRINTER_CREDS_KEY)
        if not (isinstance(creds, dict) and str(creds.get('ip_address', '') or '').strip()):
            missing.append(str(r.get('Name') or r.get('LocationID') or '?'))
    if missing:
        state.logger.warning(
            f"🔌 No PrusaLink IP saved for {', '.join(missing)}: FCC can't watch "
            f"{'that printer' if len(missing) == 1 else 'those printers'} (no cancel or "
            f"completion deduct) until one is entered in Settings → Printer Connections.")


def _start_cancel_monitor():
    """Start the cancel-monitor daemon thread once per process. Called from the
    __main__ launch path only (never on a bare import, so tests don't spawn it).
    Idempotent."""
    global _cancel_monitor_started
    with _cancel_monitor_lock:
        if _cancel_monitor_started:
            return
        _cancel_monitor_started = True
    threading.Thread(target=_cancel_monitor_loop, name="cancel-monitor",
                     daemon=True).start()
    try:
        state.logger.info(
            f"🛑 Cancelled-print monitor started (adaptive poll: "
            f"{_CANCEL_MONITOR_FAST_S}s busy / {_CANCEL_MONITOR_IDLE_S}s idle, "
            f"dashboard-independent).")
    except Exception:
        pass
