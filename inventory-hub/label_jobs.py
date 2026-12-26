"""Label printers and their print jobs (Group 70b.3).

FCC draws each label itself (label_render, Group 70b.2), and a helper prints it: a
small program on the PC or device a label printer is plugged into, which asks FCC for
its printer's jobs every few seconds, prints them and says how it went (70b.4). FCC
runs on the NAS and a label printer hangs off a PC's USB, so FCC never reaches a
printer itself.

Printers (D4; Derek, 2026-12-15: "allow multiple different pc's to use different
tokens so they can have one printer attached to one, and another to another"): FCC
keeps a list of label printers, one per helper, each with a name a person gave it
("Computer room") and a token FCC made for it. A helper sends its token with every
request and gets only its own printer's jobs; a token FCC doesn't know (another FCC's,
or one made again since) gets nothing, and the helper says so. FCC has no login, so a
token keeps nothing else safe: it sends each job to the helper it was meant for. The
list is kept in data/label_printers.json, never in config.json, so a settings export
never carries a token. When a helper last asked is kept in memory only (it asks every
few seconds).

Jobs: the print queue's 🖨️ Print makes a job of the labels the page showed that FCC's
queue still holds and that no open job holds yet, every label size in one job (Derek's
D5, 2026-12-18: a print of spool and location labels then starts with one blank lead-in
of tape, not one per size; through Windows' driver the helper prints each size as a
Windows job of its own), for the printer the page's browser picked. A job
is waiting, then taken by its printer's helper, then printed or failed, as the helper
says. Its labels stay in the print queue until the helper says they printed (Group
70.1's rule: only what printed leaves it); a failed job's stay there for the next try.
A job taken and not reported within TAKEN_TIMEOUT_S becomes unsure: FCC can't tell
whether it printed, and never sends it again by itself; a person says it printed,
prints it again, or cancels it. A helper that is still printing a job says how far it
has got (`progress`: after each label, or every minute while Windows prints it), and
each word restarts that clock, so a long job is never unsure while its helper prints
it (at about 7 seconds a label, a job of 200 takes some 25 minutes). Each take counts
an attempt, and a report names its attempt, so a late report of an earlier try changes
nothing.

A job Windows holds (Derek, 2026-12-17: "canceling a print that came from windows might be
a bad idea ... letting them know theres a pending print and let them decide"): a helper
printing through Windows' driver never cancels a job by itself. When Windows holds one (its
printer off, out of tape or paused, another job ahead of it, or no reason given), the
helper's word says why (`held`), the page's job list shows it with a Cancel button, and the
Activity Log says it once. A person's Cancel there (`cancel_asked`) reaches the helper as
FCC's answer to its next word: it cancels the job in Windows' print queue and reports how
it ended, which FCC takes (it printed before the Cancel reached it; it didn't print, and is
cancelled; or FCC can't tell). A person can also cancel it in Windows' print queue.

One copy at a time (Group 70b.7; Derek, 2026-12-18: "if 3 were queued and somebody
realizes after the fact that maybe they clicked the print button too many times ... You
should probably send them individually and clear them individually. That way we can cancel
mid-print on the first one if they only really needed the first one"). A helper that sends
the printer's own commands and says it can (`helper` 2 or more) is handed each picture of a
job on its own (label_raster's opening, bodies and closing page), and says after each
which pictures are out (cut: label_raster's docstring says when) and which is printing.
FCC keeps the try's plan ([key, copies, parts] in picture order) and, at each word: takes
off the print queue each copy whose every picture is out, once (the job's file saved first,
so a disk that refuses never takes a copy off twice); leaves out the copies the queue's
count no longer wants (a person's − on the queue window, or ❌), those not under way; and
answers what it still wants printed (`todo`), nothing once a person cancelled the job, so
the helper stops once the printer has printed the labels it already has (the one printing
and the one sent after it) and closes the job with a short blank page. A person's Cancel on such a job keeps the labels it doesn't print in the print queue,
or takes them off it. A job printed through Windows' driver, or by an older helper, is
still cleared as a whole: Windows sends a whole job to the printer, so it can't be stopped
part-way; its Cancel cancels it in Windows' print queue, where labels already sent may
print all the same. A label's copies are what the queue holds when the printer takes the
job, the job's own at most.

A print marks no label printed in Spoolman (D3): a scan of the new label still does.

A store FCC can't read is never read as empty and written over (print_queue_store's
rule): it reads as empty while it stays unreadable, said once in the Activity Log, and
the next change sets the file aside (renamed .unreadable-<time>). A write that fails is
one WARNING in hub.log. FCC_DATA_DIR (Group 45.9, set only by a host test run) puts
both files in that run's own folder. They are read once, at import.

Python 3.11 runtime (dev's image since Group 70b, and prod's stock python:3.11-slim).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import secrets
import threading
import time

import atomic_store
import label_sets  # type: ignore
import print_queue_store
import state  # type: ignore


def _data_path(name):
    if os.environ.get("FCC_DATA_DIR"):
        return os.path.join(os.environ["FCC_DATA_DIR"], name)
    return os.path.join(os.path.dirname(__file__), "data", name)


# Overridable by tests (monkeypatch these attributes, then call load()).
_PRINTERS_PATH = _data_path("label_printers.json")
_JOBS_PATH = _data_path("label_jobs.json")
_LOCK = threading.RLock()
_PRINTERS = []          # [{id, name, token, made_at, token_at}]
_JOBS = []              # [{id, printer, printer_name, kind, look, labels, state, attempt, made_at, taken_at,
                        #   heard_at, progress, done_at, words}]
_UNREADABLE = {}        # path -> why, while that file can't be read
_BUSY = {}              # path -> {key, clean, why, next}: a file the disk refused for now, read again at its next use
RETRY_BUSY_S = 2        # how often a file the disk refused is tried again
_SAID = set()           # (path, why) said in the Activity Log, once per process
_SEEN = {}              # printer id -> when its helper last asked (time.time())
_GAVE_BACK = {}         # job id -> the words its last give_back said, so an ask that fails alike says nothing
_HELPER_SAYS = {}       # printer id -> what its helper last said of its printer ('' when ready)
_HELD_SAID = {}         # job id -> (attempt, held words) the Activity Log last said, so a word alike says nothing
_SENDING = {}           # queue key -> how many 📄 Sends are writing that label now (reserve_for_send)

TAKEN_TIMEOUT_S = 600   # a job taken and not heard of in this long becomes unsure
CANCEL_ASKED_WORDS = "You cancelled it: its helper cancels it in Windows' print queue."
CANCEL_DRIVER_WORDS = ("You cancelled it: its helper cancels it in Windows' print queue. Windows has probably "
                       "sent its labels to the printer already, so they may all print: FCC then asks you "
                       "whether it printed.")
OLDER_HELPER_HEARS = " Its helper hears this within a minute."
CANCEL_COMMANDS_WORDS = ("You cancelled it: it stops once the printer has printed the labels it already has. The "
                         "labels it doesn't print stay in the print queue.")
CANCEL_TAKE_OFF_WORDS = ("You cancelled it: it stops once the printer has printed the labels it already has. You "
                         "took the labels it doesn't print off the print queue.")
INSIDE_WORDS = ("Its last label may be inside the printer, uncut: open the cover and take it out. It stays in "
                "the print queue in case it was spoiled.")
INSIDE_TAKEN_WORDS = ("Its last label may be inside the printer, uncut: open the cover and take it out. You took it "
                      "off the print queue with its place's other labels, so queue it again if it was spoiled.")
QUEUE_UNREAD_TAKE_WORDS = ("⚠️ FCC can't read its print queue file, so its label printers take no print job until it "
                           "can: each job waits. The server log (hub.log) says why.")
QUEUE_UNREAD_AGAIN_WORDS = ("FCC can't read its print queue file now, so it can't tell which of the job's labels are "
                            "still in it. Try again once it can: the server log (hub.log) says why.")
HELPER_PROTOCOL = 2     # a helper that says `helper` 2 or more prints a job one copy at a time (Group 70b.7)
SKIP_WHYS = ("lowered", "removed", "changed")   # why copies were left out (_skip_reason)
MAX_SPLIT_SETS = 50     # the sets one job names as split across jobs, at most
WAYS = ("commands", "driver", "")
CLOSES = ("", "ok", "error", "off", "silent")
STOPS = ("cancel", "fcc", "error")
MAX_PARTS = 1000        # pictures one copy of a label prints at most (a place's own label and its slots')
UNSAID = object()       # a word that leaves `printing` out (a helper from before Group 70b.7)
_PAGES_SAID = set()     # job ids whose helper said pictures FCC couldn't read: said once in hub.log
KEEP_FINISHED = 50      # finished jobs kept for the page's list
MAX_PRINTERS = 20
MAX_NAME = 40
MAX_PC = 64             # a PC's name, as its helper says it
KEEP_RETIRED = 10       # a printer's earlier tokens, by fingerprint
HEARD_LATELY_S = 60     # a helper asks every few seconds: one heard this lately has its printer
RUNNING_S = 30          # one heard this lately is said to be running (the page's HELPER_QUIET_S)
RETIRED_WHYS = ("moved", "new_token", "removed")   # set up again (here or on another PC), New token…, the helper taken off its PC
# Why no helper has asked yet with a printer's present token (`waits`, kept with it): just added, a set-up
# took it, New token…, its helper taken off its PC. Nothing once one has asked, and for a printer in a
# list from before Group 70e's review, whose helper may have printed for months.
WAITS = ("added", "set_up", "new_token", "removed")
_HELPER_FILES = {}      # printer id -> which of FCC's helper files its helper last said it is ('' for one put there by hand)
MAX_WORDS = 500
MAX_LABELS_PER_JOB = 200
MAX_PICTURES = 100000   # more pictures than a job can print (a place's slots, every copy): a bound for what a helper says
MAX_KEYS = 2000
STATES = ("waiting", "taken", "printed", "failed", "cancelled", "unsure")
OPEN_STATES = ("waiting", "taken", "unsure")
# The label sizes: spool and filament (swatch) labels are 48.5 mm; location labels
# (a slot's too) are 60.4 mm. One job holds one size.
_KIND_OF_TYPE = {"spool": "spool", "filament": "spool", "location": "location",
                 "part": "location"}   # a part of a location's set prints on a location's tape (Group 70c)
KINDS = ("spool", "location")
JOB_KINDS = KINDS + ("mixed",)   # a job of both sizes is "mixed" (Derek's D5, 2026-12-18)
LOOKS = ("r", "copy")    # label_render's looks: the job prints in the one its preview showed


def _now():
    return time.time()


class StoreBusy(Exception):
    """The disk refused a store's file for now (a backup holding it, say): FCC reads it
    again at its next use, and never reads it as an empty list meanwhile."""


class StoreUnreadable(Exception):
    """A store's file is there and can't be read (not JSON, not the store's shape, or
    the disk refusing it)."""


class Refused(Exception):
    """A request FCC turns down, with words a person can act on and a short code."""

    def __init__(self, code, words, status=400):
        super().__init__(words)
        self.code = code
        self.words = words
        self.status = status


# --- reading and writing the two files ----------------------------------------

def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _clean_printer(raw):
    if not isinstance(raw, dict):
        return None
    pid, name, token = raw.get("id"), raw.get("name"), raw.get("token")
    if not (isinstance(pid, str) and pid and isinstance(name, str) and name.strip()
            and isinstance(token, str) and len(token) >= 16):
        return None
    out = {"id": pid, "name": " ".join(name.split())[:MAX_NAME], "token": token,
           "made_at": _num(raw.get("made_at")), "token_at": _num(raw.get("token_at"))}
    # Group 70e: the PC its helper runs on, and its earlier tokens (their fingerprints), so a helper
    # that still sends one hears why FCC refuses it.
    if _clean_pc(raw.get("pc")):
        out["pc"] = _clean_pc(raw.get("pc"))
    if raw.get("waits") in WAITS:
        out["waits"] = raw["waits"]
    if raw.get("by_hand") is True:
        out["by_hand"] = True
    old = [{"mark": o["mark"], "why": o["why"], "pc": _clean_pc(o.get("pc"))}
           for o in (raw.get("old") if isinstance(raw.get("old"), list) else [])
           if isinstance(o, dict) and isinstance(o.get("mark"), str) and o.get("why") in RETIRED_WHYS]
    if old:
        out["old"] = old[-KEEP_RETIRED:]
    return out


def _clean_pc(pc):
    """A PC's name as a helper says it, on one line; '' for none."""
    return " ".join(pc.split())[:MAX_PC] if isinstance(pc, str) else ""


def _mark(token):
    """A token's fingerprint: what FCC keeps of one it no longer takes."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _retire(printer, why):
    """Keep the fingerprint of a printer's token as it is replaced (under _LOCK)."""
    old = [o for o in printer.get("old", []) if o["mark"] != _mark(printer["token"])]
    old.append({"mark": _mark(printer["token"]), "why": why, "pc": printer.get("pc", "")})
    printer["old"] = old[-KEEP_RETIRED:]


def _kind_of(item):
    return _KIND_OF_TYPE.get(item.get("type") or "spool", "spool")


def _job_kind(labels):
    """A job's label size: 'spool' (spool and filament labels), 'location', or 'mixed'
    when it holds both (Derek's D5, 2026-12-18: every size prints in one job)."""
    kinds = {_kind_of(i) for i in labels}
    return kinds.pop() if len(kinds) == 1 else "mixed"


def _key(item):
    """The label's one key, "<type>:<id>", as print_queue_store and the page make it."""
    return f"{item.get('type') or 'spool'}:{item.get('id')}"


def _clean_job(raw):
    if not isinstance(raw, dict):
        return None
    jid, pid, st = raw.get("id"), raw.get("printer"), raw.get("state")
    if not (isinstance(jid, str) and jid and isinstance(pid, str) and pid and st in STATES):
        return None
    labels, seen = [], set()
    for item in raw.get("labels") or []:
        clean = print_queue_store._clean(item, part=True)
        if clean is None or _key(clean) in seen:
            continue
        seen.add(_key(clean))
        labels.append(clean)
    if not labels:
        return None
    attempt = raw.get("attempt")
    if not isinstance(attempt, int) or isinstance(attempt, bool) or attempt < 0:
        attempt = 0
    kind = raw.get("kind")
    look = raw.get("look")
    # The try's record (Group 70b.7): kept across a restart, so a late word or report of the
    # try still finds what it cleared.
    plan = _clean_plan(raw.get("plan"))
    n = _pictures(plan)
    keys = {k for k, _c, _p in plan}
    way, helper, close, why = raw.get("way"), raw.get("helper"), raw.get("close"), raw.get("skip_why")
    return {
        "id": jid, "printer": pid,
        "printer_name": str(raw.get("printer_name") or "")[:MAX_NAME],
        "kind": kind if kind in JOB_KINDS else _job_kind(labels),
        "look": look if look in LOOKS else "r",
        "labels": labels, "state": st, "attempt": attempt,
        "made_at": _num(raw.get("made_at")), "taken_at": _num(raw.get("taken_at")),
        "heard_at": _num(raw.get("heard_at")), "progress": _clean_progress(raw.get("progress")),
        "done_at": _num(raw.get("done_at")),
        "words": str(raw.get("words") or "")[:MAX_WORDS],
        "held": _clean_words(raw.get("held")), "held_since": _num(raw.get("held_since")),
        "cancel_asked": _num(raw.get("cancel_asked")),
        "way": way if isinstance(way, str) and way in WAYS else "",
        "helper": _helper_version(helper),
        "plan": plan,
        "out": _clean_indexes(raw.get("out"), n),
        "flight": _clean_index(raw.get("flight"), n),
        "sent_next": _clean_index(raw.get("sent_next"), n),
        "sent": _clean_indexes(raw.get("sent"), n) if isinstance(raw.get("sent"), list) else None,
        "skipped": _clean_indexes(raw.get("skipped"), n),
        "cleared": _clean_copy_list(raw.get("cleared"), plan),
        "taken_off": _clean_copy_list(raw.get("taken_off"), plan),
        "skip_why": ({k: v for k, v in why.items() if k in keys and v in SKIP_WHYS}
                     if isinstance(why, dict) else {}),
        "split_sets": [e for e in (raw.get("split_sets") or []) if isinstance(e, str) and e.startswith("location:")
                       ][:MAX_SPLIT_SETS] if isinstance(raw.get("split_sets"), list) else [],
        "close": close if isinstance(close, str) and close in CLOSES else "",
        "cancel_take_off": raw.get("cancel_take_off") is True,
        "cancel_held": raw.get("cancel_held") is True,
    }


def _whole(v):
    """`v` when it is a whole number of 0 or more (never a bool), else None."""
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def _clean_progress(raw):
    """How far a helper said a job has got: {printed, of}, `of` the labels its pictures
    print (a place's slot labels and every copy counted) or None when the helper didn't
    say; None for anything else."""
    if not isinstance(raw, dict):
        return None
    printed, of = _whole(raw.get("printed")), _whole(raw.get("of"))
    if printed is None or printed > MAX_PICTURES:
        return None
    if of is not None and (of == 0 or of > MAX_PICTURES):
        of = None
    if of is not None and printed > of:
        printed = of
    return {"printed": printed, "of": of}


def _read_list(path, key):
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        # The disk refusing the file for now (the review of Group 70b: one lock as FCC
        # started read as an empty list for the whole run) is no unreadable file.
        raise StoreBusy(str(e)) from e
    try:
        data = json.loads(text)
    except ValueError as e:
        raise StoreUnreadable(str(e)) from e
    items = data.get(key) if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise StoreUnreadable(f"it doesn't hold a list of {key}")
    return items


def _say_once(path, why, words):
    if (path, why) in _SAID:
        return
    _SAID.add((path, why))
    try:
        state.add_log_entry(words, "WARNING", "ffaa00")
    except Exception:
        pass


def _what(key):
    return "list of label printers" if key == "printers" else "label print jobs"


def _busy_words(key, why):
    return (f"FCC couldn't open its {_what(key)} just now (the disk refused it: {why}), so it can't do "
            f"that yet. It reads the file again at the next try: try again in a moment.")


def _load_one(path, key, clean):
    try:
        raw = _read_list(path, key)
    except StoreBusy as e:
        why = str(e)
        _BUSY[path] = {"key": key, "clean": clean, "why": why, "next": _now() + RETRY_BUSY_S}
        _say_once(path, "busy:" + why,
                  f"⚠️ FCC couldn't open its {_what(key)} ({state.esc(os.path.basename(path))}: {state.esc(why)}), "
                  f"so it reads the file again at its next use, and changes nothing in it until it can. "
                  f"Nothing is lost.")
        return []
    except StoreUnreadable as e:
        _BUSY.pop(path, None)
        why = str(e)
        _UNREADABLE[path] = why
        fname = os.path.basename(path)
        if key == "printers":
            words = (f"⚠️ FCC couldn't read its list of label printers ({state.esc(fname)}: "
                     f"{state.esc(why)}), so no helper can take print jobs. Add a label printer again "
                     f"in Settings: that sets the file aside and starts a new list.")
        else:
            words = (f"⚠️ FCC couldn't read its label print jobs ({state.esc(fname)}: {state.esc(why)}), "
                     f"so it shows none. Their labels are still in the print queue; the next job sets "
                     f"that file aside and starts a new list.")
        _say_once(path, why, words)
        return []
    _UNREADABLE.pop(path, None)
    _BUSY.pop(path, None)
    out, ids = [], set()
    for r in raw:
        c = clean(r)
        if c is None or c["id"] in ids:
            continue
        ids.add(c["id"])
        out.append(c)
    return out


def load():
    """Read both stores (at import, and for tests after they move the paths)."""
    global _PRINTERS, _JOBS
    with _LOCK:
        _BUSY.clear()
        _PRINTERS = _load_one(_PRINTERS_PATH, "printers", _clean_printer)
        _JOBS = _load_one(_JOBS_PATH, "jobs", _clean_job)


def _ready(*keys):
    """Under _LOCK, before a store is used: a file the disk refused at the load is read
    again (every RETRY_BUSY_S at most), and while it still can't be read, Refused (503
    store_unread) in words, so nothing is answered as empty, no helper is told its token is
    unknown, and nothing is written over the file (the review of Group 70b)."""
    global _PRINTERS, _JOBS
    for path, b in list(_BUSY.items()):
        if b["key"] not in keys:
            continue
        if _now() >= b["next"]:
            items = _load_one(path, b["key"], b["clean"])
            if path not in _BUSY:
                if b["key"] == "printers":
                    _PRINTERS = items
                else:
                    _JOBS = items
                state.logger.info(f"Labels: FCC read its {_what(b['key'])} ({path}) now.")
                continue
            b = _BUSY[path]
        raise Refused("store_unread", _busy_words(b["key"], b["why"]), 503)


def _aside_name(path):
    base = f"{path}.unreadable-{int(time.time())}"
    aside, n = base, 1
    while os.path.exists(aside):
        n += 1
        aside = f"{base}-{n}"
    return aside


def _save(path, key, items):
    """Write one store; never raises. Answers False when the disk refused (one
    WARNING in hub.log), True when it is written."""
    try:
        why = _UNREADABLE.get(path)
        if why is not None and os.path.exists(path):
            aside = _aside_name(path)
            os.replace(path, aside)
            what = "list of label printers" if key == "printers" else "label print jobs"
            try:
                state.add_log_entry(
                    f"❌ FCC couldn't read its {what} ({state.esc(why)}): it is kept as "
                    f"{state.esc(os.path.basename(aside))}, and a new list was started.", "ERROR", "ff4444")
            except Exception:
                pass
        _UNREADABLE.pop(path, None)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({key: items}, f, indent=1)
        atomic_store.replace_with_retry(tmp, path)
        return True
    except Exception as e:
        try:
            state.logger.warning(f"Label printing: couldn't save {path}: {e}")
        except Exception:
            pass
        return False


def _save_printers():
    return _save(_PRINTERS_PATH, "printers", _PRINTERS)


def _save_jobs():
    """Write the jobs, keeping every open job and the newest KEEP_FINISHED others."""
    global _JOBS
    done = [j for j in _JOBS if j["state"] not in OPEN_STATES]
    if len(done) > KEEP_FINISHED:
        done.sort(key=lambda j: j["done_at"] or j["made_at"] or 0)
        drop = {j["id"] for j in done[:len(done) - KEEP_FINISHED]}
        _JOBS = [j for j in _JOBS if j["id"] not in drop]
    return _save(_JOBS_PATH, "jobs", _JOBS)


# --- words -------------------------------------------------------------------

def _label_word(item):
    """A label's name, with its copies when more than one ("#57 ×2", Group 70b.6)."""
    kind = item.get("type") or "spool"
    if kind == "spool":
        word = f"#{item.get('id')}"
    elif kind == "filament":
        word = f"filament #{item.get('id')}"
    elif kind == print_queue_store.PART:
        # A label of a location's set (Group 70c): "SHELF-1", "BOX-1 slot 3".
        got = label_sets.split_part(str(item.get("id")))
        word = label_sets.member_word(got[1]) if got else str(item.get("id"))
    else:
        word = str(item.get("id"))
    n = print_queue_store.copies_of(item)
    return f"{word} ×{n}" if n > 1 else word


def _names(labels, most=3):
    """The labels by name, three at most, then a count: "#57, #58 and SHELF-1",
    "#57, #58, #59 and 4 more". Raw text: escape it where a log line uses it."""
    words = [_label_word(i) for i in labels]
    if len(words) > most:
        return ", ".join(words[:most]) + f" and {len(words) - most} more"
    if len(words) > 1:
        return ", ".join(words[:-1]) + " and " + words[-1]
    return words[0] if words else ""


def _join(words):
    """"a", "a and b", "a, b and c". Raw text."""
    words = list(words)
    return ", ".join(words[:-1]) + " and " + words[-1] if len(words) > 1 else (words[0] if words else "")


def _copies_of(key, copies, n):
    """`n` copies of a label queued `copies` times, as the page names them: "#57" for a label
    queued once, "1 copy of #57", "#57 ×2". Raw text."""
    name = _key_name(key)
    if (copies or 0) <= 1:
        return name
    return f"1 copy of {name}" if n == 1 else f"{name} ×{n}"


def _count(n):
    return "1 label" if n == 1 else f"{n} labels"


def the_printer(name):
    """A label printer as a sentence to a person names it: "the Computer room printer", "the Office
    printer", "Derek's printer" (inv_label_print.js's thePrinter, the same rule). A log line says
    label printer “Computer room”."""
    n = str(name or "").strip()
    if not n:
        return "a label printer"
    the = "" if re.search(r"^(?:the|my|our|your)\b|['’]s\b", n, re.I) else "the "
    return the + n + ("" if re.search(r"\bprinter\b", n, re.I) else " printer")


def _capital(words):
    return words[:1].upper() + words[1:]


def _count_labels(labels):
    """How many labels these queued labels print, their copies counted (Group 70b.6)."""
    return _count(sum(print_queue_store.copies_of(i) for i in labels))


def _clean_words(words):
    if not isinstance(words, str):
        return ""
    return " ".join(words.split())[:MAX_WORDS]


def _sentence(words):
    """Words that end a sentence, with a capital first, for a log line."""
    w = words[:1].upper() + words[1:]
    return w if w[-1:] in (".", "!", "?") else w + "."


def _log(msg, level="INFO", color="00ccff"):
    try:
        state.add_log_entry(msg, level, color)
    except Exception:
        pass


# --- printers ----------------------------------------------------------------

def _new_token():
    return secrets.token_urlsafe(24)


def _clean_name(name):
    if not isinstance(name, str) or not " ".join(name.split()):
        raise Refused("bad_name", "Give the printer a name, such as the room it is in.")
    name = " ".join(name.split())
    if len(name) > MAX_NAME:
        raise Refused("bad_name", f"A printer's name can be {MAX_NAME} characters at most.")
    return name


def _name_free(name, but=None):
    for p in _PRINTERS:
        if p["id"] != but and p["name"].casefold() == name.casefold():
            raise Refused("name_taken", f"A label printer named “{p['name']}” is in the list already.", 409)


def _printer(pid):
    for p in _PRINTERS:
        if p["id"] == pid:
            return p
    return None


def _printer_or_refuse(pid, advice=""):
    """The label printer `pid` names, or Refused (404 no_printer) in words: `advice` says
    what the door that asked can do instead (the review of Group 70b: every door said to
    pick another printer in Settings, under This Browser, where no printer is chosen)."""
    p = _printer(pid) if isinstance(pid, str) else None
    if p is None:
        raise Refused("no_printer", "That label printer isn't in FCC's list any more" + (f": {advice}" if advice else "."), 404)
    return p


def printers(with_tokens=False):
    """The label printers, in the order they were added: {id, name, made_at, token_at, seen_at,
    helper_says, pc, files, waits, by_hand} (token_at: when it got its present token; seen_at:
    when its helper last asked, since FCC started, None if it hasn't; helper_says: why its helper
    last said the printer isn't ready, '' when it is; pc: the PC its helper runs on, '' while no
    helper has said one (Group 70e); files: which of FCC's helper files that helper is, None
    while it hasn't asked, '' for one put there by hand; waits: why no helper has asked with its
    present token yet (WAITS), '' once one has; by_hand: that helper is a copy put there by hand),
    and each token when asked for (Settings shows it with a copy button)."""
    with _LOCK:
        _ready("printers")
        out = []
        for p in _PRINTERS:
            d = {"id": p["id"], "name": p["name"], "made_at": p["made_at"], "token_at": p.get("token_at"),
                 "seen_at": _SEEN.get(p["id"]), "helper_says": _HELPER_SAYS.get(p["id"], ""),
                 "pc": p.get("pc", ""), "files": _HELPER_FILES.get(p["id"]), "waits": p.get("waits", ""),
                 "by_hand": bool(p.get("by_hand"))}
            if with_tokens:
                d["token"] = p["token"]
            out.append(d)
        return out


def printer_for_token(token):
    """The printer whose token this is, or None. Every token is compared, in constant
    time, so a wrong one tells nothing by how long it took."""
    if not isinstance(token, str) or not token:
        return None
    given = token.encode("utf-8")
    with _LOCK:
        _ready("printers")
        hit = None
        for p in _PRINTERS:
            if secrets.compare_digest(p["token"].encode("utf-8"), given):
                hit = p
        return dict(hit) if hit else None


def refused_token(token):
    """What became of a token FCC no longer takes, for the helper that still sends it: {why, name,
    pc} (`pc`: where its printer's helper runs now), or None for one FCC never gave (Group 70e)."""
    if not isinstance(token, str) or not token:
        return None
    mark = _mark(token)
    with _LOCK:
        _ready("printers")
        for p in _PRINTERS:
            for o in p.get("old", []):
                if secrets.compare_digest(o["mark"], mark):
                    return {"why": o["why"], "name": p["name"], "pc": p.get("pc", ""), "was": o.get("pc", "")}
    return None


def claim(pid, pc, sure=False):
    """A PC sets its label helper up for this printer (Group 70e.2): the printer gets a new token,
    its helper's, and FCC keeps the PC's name. A helper that ran for it before, here or on
    another PC, is refused from now on, and hears where the printer is set up now. Refused with
    nothing changed: `printing` while its helper prints a job (a new token would lose how it
    went), and `elsewhere`, until the set-up asked its person or found the printer's helper on
    its own PC (`sure`), when it is set up on another PC, or a helper that doesn't say which PC
    it is on (one from before Group 70e) asked a moment ago. Answers (printer with its token,
    saved)."""
    with _LOCK:
        _ready("printers", "jobs")
        p = _printer_or_refuse(pid, "add it in FCC's Settings, Label Printers, and set this PC up from there")
        pc = _clean_pc(pc)
        if not pc:
            raise Refused("no_pc", "The set-up didn't say which PC it runs on, so nothing was changed.")
        before = p.get("pc", "")
        _sweep()
        job = next((j for j in _JOBS if j["printer"] == p["id"] and j["state"] == "taken"), None)
        if job is not None:
            raise Refused("printing", _printing_words(p, job), 409)
        seen = _SEEN.get(p["id"])
        quiet = _now() - seen if seen is not None else None
        if before and before != pc and not sure:
            now = ", and its helper is running there now" if quiet is not None and quiet <= RUNNING_S else ""
            raise Refused("elsewhere", f"{_capital(the_printer(p['name']))} is set up on {before}{now}. If you set it up "
                                       f"here, the helper on {before} no longer prints for it.", 409)
        if not before and quiet is not None and quiet < HEARD_LATELY_S and not sure:
            raise Refused("elsewhere", f"{_capital(the_printer(p['name']))} has a helper already, an older one that doesn't "
                                       f"say which PC it is on. If you set it up here, that helper no longer prints for it.", 409)
        _give_token(p, "moved", "set_up")
        p["pc"] = pc
        saved = _save_printers()
        moved = f" The helper on {state.esc(before)} no longer prints for it." if before and before != pc else ""
        _log(f"🖨️ The label helper was set up on {state.esc(pc)} for the label printer “{state.esc(p['name'])}”.{moved}")
        return dict(p), saved


def _printing_words(printer, job):
    """Why a set-up can't take a printer whose helper has a job, and what ends that (under _LOCK;
    Group 70e's review: a PC that lost power part-way read as "printing now" for ten minutes)."""
    the, what = the_printer(printer["name"]), _names(job["labels"])
    if job.get("held"):
        return (f"Windows is holding a print for {the} ({what}), so nothing was changed. Cancel it in FCC's print queue "
                f"window, then set this PC up.")
    quiet = _now() - (job.get("heard_at") or job.get("taken_at") or _now())
    if quiet < HEARD_LATELY_S:
        return f"{_capital(the)} is printing now ({what}), so nothing was changed. Set this PC up once it's done."
    mins = lambda s: "1 minute" if s <= 60 else f"{math.ceil(s / 60)} minutes"      # noqa: E731
    return (f"The helper of {the} took {what} to print and hasn't said a word for {mins(quiet)}, so nothing was changed. If "
            f"its PC is off, set this PC up in {mins(max(1, TAKEN_TIMEOUT_S - quiet))}: FCC lets go of the print then.")


def _give_token(printer, why, waits):
    """A new token for a printer (under _LOCK): its present one is refused from now on, for `why`
    (RETIRED_WHYS), and what its helper said is forgotten until one asks with the new one."""
    _retire(printer, why)
    printer["token"] = _new_token()
    printer["token_at"] = _now()
    printer["waits"] = waits
    if waits != "new_token":
        printer.pop("by_hand", None)
    for said in (_SEEN, _HELPER_SAYS, _HELPER_FILES):
        said.pop(printer["id"], None)


def heard(printer, said=None):
    """A helper asked with its printer's token (Group 70e). `said` is the body of the two asks
    that say which helper it is (next and hello): the PC it runs on, kept with its printer when it
    is new, and which of FCC's helper files it is (none: a copy put there by hand). Its words about
    a job say neither, and change neither."""
    with _LOCK:
        p = _printer(printer["id"])
        if p is None:
            return
        was = dict(p)
        p.pop("waits", None)
        if said is not None:
            pc, files = _clean_pc(said.get("pc")), _clean_pc(said.get("files"))
            _HELPER_FILES[p["id"]] = files
            if pc:                       # one from before Group 70e says neither: what FCC knows stays
                p["pc"] = pc
                if files:
                    p.pop("by_hand", None)
                else:
                    p["by_hand"] = True
        if p != was:
            _save_printers()


def goodbye(printer, pc=None):
    """A helper is taken off its PC (Group 70e.2): FCC forgets it, so Settings shows how to set a PC
    up again, and its token is refused from now on. A job it still had is one FCC is unsure of (it
    was ended part-way, or its PC lost power before). Answers whether FCC could save that."""
    with _LOCK:
        _ready("printers", "jobs")
        p = _printer(printer["id"])
        if p is None:
            return True
        where = _clean_pc(pc) or p.get("pc", "")
        _give_token(p, "removed", "removed")
        p.pop("pc", None)
        left = [j for j in _JOBS if j["printer"] == p["id"] and j["state"] == "taken"]
        for j in left:
            j.update(state="unsure", words="Its helper was taken off its PC while it had the job, so FCC can't hear "
                                           "whether it printed.")
        if left:
            _save_jobs()
        saved = _save_printers()
        _log(f"🖨️ The label helper was removed{f' from {state.esc(where)}' if where else ''}: labels for the label printer "
             f"“{state.esc(p['name'])}” wait until a PC is set up for it, from Settings.", "WARNING", "ffaa00")
        return saved


def names_of(job):
    """A job's labels by name, for its helper's own window ("#57, #58 and SHELF-1", "#57 and 4
    more"). Raw text."""
    return _names(job["labels"])


def add_printer(name):
    """Add a label printer with a new token. Answers (printer with its token, saved)."""
    name = _clean_name(name)
    with _LOCK:
        _ready("printers")
        _name_free(name)
        if len(_PRINTERS) >= MAX_PRINTERS:
            raise Refused("too_many", f"FCC keeps {MAX_PRINTERS} label printers at most.")
        ids = {p["id"] for p in _PRINTERS}
        pid = "lp-" + secrets.token_hex(4)
        while pid in ids:
            pid = "lp-" + secrets.token_hex(4)
        now = _now()
        printer = {"id": pid, "name": name, "token": _new_token(), "made_at": now, "token_at": now, "waits": "added"}
        _PRINTERS.append(printer)
        saved = _save_printers()
        _log(f"🖨️ Label printer “{state.esc(name)}” added. Settings, Label Printers says how to set up the PC it is "
             f"plugged into.")
        return dict(printer), saved


def rename_printer(pid, name):
    """Rename a printer; its open jobs go on to it under the new name. Answers
    (printer, saved)."""
    name = _clean_name(name)
    with _LOCK:
        _ready("printers")
        p = _printer_or_refuse(pid)
        _name_free(name, but=p["id"])
        old = p["name"]
        if old == name:
            return dict(p), True
        p["name"] = name
        for j in _JOBS:
            if j["printer"] == p["id"] and j["state"] in OPEN_STATES:
                j["printer_name"] = name
        saved = _save_printers()
        _save_jobs()
        _log(f"🖨️ Label printer “{state.esc(old)}” is now “{state.esc(name)}”.")
        return dict(p), saved


def new_token(pid):
    """Make a printer's token again: its helper's old copy is refused from now on.
    Answers (printer with its token, saved)."""
    with _LOCK:
        _ready("printers")
        p = _printer_or_refuse(pid)
        _give_token(p, "new_token", "new_token")
        saved = _save_printers()
        _log(f"🖨️ Label printer “{state.esc(p['name'])}” has a new token: its helper needs it, from "
             f"Settings, before it can print again.", "WARNING", "ffaa00")
        return dict(p), saved


def remove_printer(pid):
    """Take a printer off the list. Its waiting jobs are cancelled (their labels stay
    in the print queue); a job it had taken becomes unsure, since FCC can no longer
    hear whether it printed. Answers {name, cancelled, unsure, saved}."""
    global _PRINTERS
    with _LOCK:
        _ready("printers", "jobs")
        p = _printer_or_refuse(pid)
        _PRINTERS = [x for x in _PRINTERS if x["id"] != p["id"]]
        _SEEN.pop(p["id"], None)
        now = _now()
        cancelled = unsure = 0
        for j in _JOBS:
            if j["printer"] != p["id"]:
                continue
            if j["state"] == "waiting":
                j.update(state="cancelled", done_at=now,
                         words="Its label printer was taken off FCC's list before it printed.")
                cancelled += 1
            elif j["state"] == "taken":
                j.update(state="unsure", words="Its label printer was taken off FCC's list while it had "
                                               "the job, so FCC can't hear whether it printed.")
                unsure += 1
        saved = _save_printers()
        if cancelled or unsure:
            _save_jobs()
        more = []
        if cancelled:
            more.append(f"{cancelled} waiting job{'s' if cancelled != 1 else ''} cancelled")
        if unsure:
            more.append(f"{unsure} job{'s' if unsure != 1 else ''} it had taken now unsure")
        tail = (": " + " and ".join(more) + " (their labels are still in the print queue)") if more else ""
        _log(f"🖨️ Label printer “{state.esc(p['name'])}” taken off the list{tail}.")
        return {"name": p["name"], "cancelled": cancelled, "unsure": unsure, "saved": saved}


# --- jobs --------------------------------------------------------------------

def _job(jid):
    for j in _JOBS:
        if j["id"] == jid:
            return j
    return None


def _job_or_refuse(jid):
    j = _job(jid) if isinstance(jid, str) else None
    if j is None:
        raise Refused("no_job", "FCC has no such print job (it may have been cleared from the list).", 404)
    return j


def public(job):
    """A job as the page and the helper read it. `kind` is its labels' size as they stand
    now: 'spool', 'location', or 'mixed' for both (Derek's D5, 2026-12-18). `progress`
    ({printed, of}, or None) is how far its helper last said it had got, while it prints it. `held` is why its helper
    last said Windows is holding it ('' when it isn't), since `held_since`; `cancel_asked`
    is when a person cancelled it (its helper cancels it in Windows' print queue, or stops
    it once its printer has printed the labels it has). Group 70b.7: `way` ('commands', 'driver', or '' for
    a job taken before it), `follows` (its helper prints it one copy at a time), `can_cancel`
    (what the job list's Cancel may do now), `done_copies` (per label of the try: its copies
    printed, left out, taken off and staying in the print queue, and among those staying the
    ones its printer has already, `finishing`), `in_flight` (the picture its helper was handed
    last, else the one printing: {key, copy, part, parts, index, nth}), `close` (how the blank page a
    stopped job ends with went), `cancel_take_off` (the person's cancel took the labels it
    doesn't print off the print queue) and `helper` (the version its helper said when it took
    the job, 0 for none: a new helper's job reads `follows` false only while FCC draws its
    labels, so the page never tells the person to update that helper)."""
    out = {k: job.get(k) for k in ("id", "printer", "printer_name", "kind", "look", "state", "attempt",
                                   "made_at", "taken_at", "heard_at", "done_at", "words",
                                   "held_since", "cancel_asked")}
    out["held"] = job.get("held") or ""
    out["progress"] = dict(job["progress"]) if job.get("progress") else None
    out["labels"] = [dict(i) for i in job["labels"]]
    # Its size as its labels stand now: a label left out since it was made counts no more.
    out["kind"] = _job_kind(job["labels"])
    live = job["state"] != "waiting"           # a waiting job's record is its last try's
    out["way"] = job.get("way") or ""
    out["follows"] = live and _follows(job)
    out["can_cancel"] = _can_cancel(job)
    out["done_copies"] = _done_copies(job) if live and job.get("plan") else []
    out["in_flight"] = _in_flight(job) if out["follows"] and job["state"] in ("taken", "unsure") else None
    out["close"] = (job.get("close") or "") if live else ""
    out["cancel_take_off"] = live and bool(job.get("cancel_take_off"))
    out["helper"] = (job.get("helper") or 0) if live else 0
    return out


def _busy_keys(but=None):
    """The labels some open job holds: key -> job. The entry of a part an open job holds is
    that job's too (Group 70c): a location's set is printed by one job at a time."""
    busy = {}
    for j in _JOBS:
        if j["id"] != but and j["state"] in OPEN_STATES:
            for item in j["labels"]:
                busy[_key(item)] = j
                entry = label_sets.entry_of(_key(item))
                if entry:
                    busy[entry] = j
    return busy


# --- one copy at a time (Group 70b.7) ------------------------------------------

def _helper_version(v):
    """A helper's version as it said it (`helper`), 0 for none or anything else."""
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 1000 else 0


def _clean_plan(raw):
    """A try's plan: [[key, copies, parts], ...] in the order its pictures print (a label's
    copy 1 to `copies`, each copy its `parts` pictures: one for a spool or a swatch, a place's
    own label and its slots' for a place), or [] for anything FCC can't read: a job without a
    plan is cleared and stopped as a whole, as before Group 70b.7."""
    if not isinstance(raw, list) or not raw:
        return []
    plan, seen, total = [], set(), 0
    for row in raw:
        if not (isinstance(row, (list, tuple)) and len(row) == 3):
            return []
        key, copies, parts = row
        if not isinstance(key, str) or ":" not in key or key in seen:
            return []
        if isinstance(copies, bool) or not isinstance(copies, int) \
                or not 1 <= copies <= print_queue_store.MAX_COPIES:
            return []
        if isinstance(parts, bool) or not isinstance(parts, int) or not 1 <= parts <= MAX_PARTS:
            return []
        seen.add(key)
        total += copies * parts
        plan.append([key, copies, parts])
    return plan if total <= MAX_PICTURES else []


def _pictures(plan):
    """How many pictures a plan prints."""
    return sum(c * p for _k, c, p in plan or [])


def _copies(plan):
    """Each copy of a try in picture order: (key, copy, its first picture, its parts)."""
    rows, at = [], 0
    for key, copies, parts in plan or []:
        for c in range(1, copies + 1):
            rows.append((key, c, at, parts))
            at += parts
    return rows


def _picture(plan, i):
    """Picture i of a plan as (key, copy, part, parts), or None."""
    at = 0
    for key, copies, parts in plan or []:
        span = copies * parts
        if 0 <= i < at + span:
            off = i - at
            return key, off // parts + 1, off % parts, parts
        at += span
    return None


def _clean_indexes(raw, n):
    """Picture indexes of a try: whole numbers under `n`, each once, in order."""
    if not isinstance(raw, list):
        return []
    return sorted({i for i in raw if isinstance(i, int) and not isinstance(i, bool) and 0 <= i < n})


def _clean_index(raw, n):
    return raw if isinstance(raw, int) and not isinstance(raw, bool) and 0 <= raw < n else None


def _clean_copy_list(raw, plan):
    """[[key, copy], ...]: copies of this plan, each once."""
    most = {k: c for k, c, _p in plan}
    out, seen = [], set()
    for row in raw if isinstance(raw, list) else []:
        if not (isinstance(row, (list, tuple)) and len(row) == 2):
            continue
        key, c = row
        if isinstance(key, str) and key in most and isinstance(c, int) and not isinstance(c, bool) \
                and 1 <= c <= most[key] and (key, c) not in seen:
            seen.add((key, c))
            out.append([key, c])
    return out


def _fresh_try():
    """The record each take starts a try with. `sent` is None until its helper's report says
    which pictures it sent the printer whole (the review of Group 70b.7)."""
    return {"plan": [], "out": [], "flight": None, "sent_next": None, "sent": None, "skipped": [], "cleared": [],
            "taken_off": [], "skip_why": {}, "close": "", "cancel_take_off": False, "cancel_held": False}


def _follows(job):
    """A job taken the printer's own way by a helper that prints it one copy at a time
    (`helper` 2 or more), with the plan FCC drew for it: each copy leaves the print queue as
    it prints, copies the queue no longer wants are left out, and a person can stop it
    part-way."""
    return (job.get("way") == "commands" and (job.get("helper") or 0) >= HELPER_PROTOCOL
            and bool(job.get("plan")))


def _with_copies(item, n):
    new = {k: v for k, v in item.items() if k != "copies"}
    if n > 1:
        new["copies"] = n
    return new


def _item_of(key, n=1):
    """The queue item of the label `key` names, `n` copies of it (take_printed's form)."""
    kind, _, rid = str(key).partition(":")
    return _with_copies({"type": kind or "spool", "id": rid}, n)


def _key_name(key):
    """A label's name as the words say it: "#57", "filament #12", "SHELF-1". Raw text."""
    return _label_word(_item_of(key))


class _Counts(dict):
    """_queue_counts' answer: a dict, and `parts_read` False while the locations file can't be
    read (a set's parts are left out of it then, and _queued_n keeps a job's own)."""
    parts_read = True


def _queue_counts():
    """{key: copies} of every label the print queue holds now: each spool's and swatch's, each
    location entry's own copies (a job made before Group 70c holds a place that way), and
    since Group 70c each label of a location's set, its count (0 included)."""
    counts = _Counts()
    items = print_queue_store.snapshot()[0]
    for item in items:
        key = print_queue_store.key_of(item)
        if key is not None:
            counts[key] = print_queue_store.copies_of(item)
    try:
        counts.update(label_sets.queue_part_counts(items))
    except label_sets.Unread:
        counts.parts_read = False
    return counts


def _queued_n(counts, key, fallback):
    """How many copies of `key` the print queue wants (counts from _queue_counts): a part of a
    set answers `fallback` while the locations file couldn't be read (a job keeps its own)."""
    if not getattr(counts, "parts_read", True) and label_sets.entry_of(key):
        return fallback
    return counts.get(key, 0)


def _still_queued(item, counts):
    """Whether a job's label is still the print queue's to print (counts from _queue_counts):
    its key queued and no 📄 Send writing it; a part of a set, while its entry is queued, no
    📄 Send writes the entry, and its count is above 0 (Group 70c)."""
    k = _key(item)
    entry = label_sets.entry_of(k)
    if entry:
        return entry in counts and entry not in _SENDING and _queued_n(counts, k, 1) > 0
    return k in counts and k not in _SENDING


def _take_counts(counts):
    """Take {key: copies} off the print queue as printed. Answers (gone, left) as
    take_printed does. A part of a location's set lowers its label's count in the set
    (label_sets.take_parts), and a set with nothing left to print leaves the queue."""
    parts = {k: n for k, n in counts.items() if n > 0 and label_sets.entry_of(k)}
    items = [_item_of(k, n) for k, n in counts.items() if n > 0 and k not in parts]
    gone, left = print_queue_store.take_printed(items) if items else ([], {})
    if parts:
        more_gone, more_left = label_sets.take_parts(parts)
        gone = list(gone) + list(more_gone)
        left = dict(left)
        left.update(more_left)
    return gone, left


def _busy(job, handed=True):
    """The pictures its printer has and hasn't finished: the one printing (printed, not yet
    cut), with `handed` the one its helper was handed to print next, and every one its
    helper's report said it sent the printer whole (the review of Group 70b.7: the one handed
    next is written as soon as the printer is ready, so two are under way after the first
    word)."""
    busy = {job.get("flight")}
    if handed:
        busy.add(job.get("sent_next"))
    if isinstance(job.get("sent"), list):
        busy.update(job["sent"])
    busy.discard(None)
    return busy


def _rows(job, handed=True):
    """Each copy of the try, in picture order: {key, copy, first, parts, done, started,
    finishing, skipped, cleared, taken}. `done`: every picture of it is out. `started`: not
    done, and a picture of it is out or under way (_busy). `finishing`: started, so it prints
    whatever a stop does: a stop finishes the copy it is on, a place's copy (its own label and
    its slots' labels) with every picture of it (_todo; the check of the review of Group
    70b.7: a stop cut a place's copy part-way, and the words said none of it printed). `skipped`:
    neither, and FCC told its helper to leave every picture of it out. `cleared`: it left the
    print queue as printed. `taken`: a person took it off the queue at a cancel."""
    out, skipped = set(job.get("out") or []), set(job.get("skipped") or [])
    busy = _busy(job, handed)
    cleared = {tuple(c) for c in job.get("cleared") or []}
    taken = {tuple(c) for c in job.get("taken_off") or []}
    rows = []
    for key, c, first, parts in _copies(job.get("plan")):
        span = range(first, first + parts)
        n_out = sum(1 for i in span if i in out)
        done = n_out == parts
        started = not done and (n_out > 0 or any(i in busy for i in span))
        rows.append({"key": key, "copy": c, "first": first, "parts": parts, "done": done,
                     "started": started,
                     "finishing": started,
                     "skipped": not done and not started and all(i in skipped for i in span),
                     "cleared": (key, c) in cleared, "taken": (key, c) in taken})
    return rows


def _remaining(job):
    """The pictures of the try neither out nor left out, in order."""
    out, skipped = set(job.get("out") or []), set(job.get("skipped") or [])
    return [i for i in range(_pictures(job.get("plan"))) if i not in out and i not in skipped]


def _todo(job):
    """What FCC still wants its helper to print, in order. Once a person cancelled it, only
    the rest of the copies under way: a place's copy started finishes with its slots'
    labels (the check of the review of Group 70b.7), and a label's copy is one picture, so
    for spools and filaments that is nothing."""
    flight = job.get("flight")
    if job.get("cancel_asked"):
        under_way = _under_way(job)
        return [i for i in _remaining(job) if i != flight and i in under_way]
    return [i for i in _remaining(job) if i != flight]


def _under_way(job):
    """Every picture of the copies started (_rows' `started`): what a stop still prints."""
    pictures = set()
    for r in _rows(job):
        if r["started"]:
            pictures.update(range(r["first"], r["first"] + r["parts"]))
    return pictures


def _stoppable(job):
    """The pictures a cancel now would stop: not out, not left out, and of no copy under way
    (the one printing, the one its helper was handed to print next, which it has, and the
    rest of a place's copy either is in: _under_way)."""
    under_way = _under_way(job)
    return [i for i in _remaining(job) if i not in under_way]


def _uncertain(job):
    """The pictures that may have come out without FCC hearing they did, in picture order:
    every one its helper's report said it sent the printer whole that isn't out (the one
    printed and not yet cut, and the one written after it: the review of Group 70b.7), or,
    when its helper never said (it went silent), the one printing and the one it was handed
    to print next."""
    out, skipped = set(job.get("out") or []), set(job.get("skipped") or [])
    if isinstance(job.get("sent"), list):
        maybe = set(job["sent"]) | ({job["flight"]} if job.get("flight") is not None else set())
        return sorted(i for i in maybe if i not in out)
    return sorted({i for i in (job.get("flight"), job.get("sent_next"))
                   if i is not None and i not in out and i not in skipped})


def _copies_hit(job, pictures):
    """The copies (key, copy) the pictures `pictures` belong to, in print order."""
    want = set(pictures)
    return [(key, c) for key, c, first, parts in _copies(job.get("plan"))
            if want & set(range(first, first + parts))]


def _warn_pages(job, what):
    if job["id"] in _PAGES_SAID:
        return
    _PAGES_SAID.add(job["id"])
    try:
        state.logger.warning(f"Label printing: the helper of job {job['id']} said {what} FCC couldn't read; "
                             f"FCC went by what it knew already.")
    except Exception:
        pass


def _read_pages(job, raw):
    """The pictures a helper says are out (`pages`): a list of whole numbers, or one whole
    number; None is none. Anything else is unread (None), said once in hub.log: the word
    still counts."""
    if raw is None:
        return []
    if isinstance(raw, int) and not isinstance(raw, bool):
        raw = [raw]
    if not isinstance(raw, list) or len(raw) > MAX_PICTURES \
            or not all(isinstance(i, int) and not isinstance(i, bool) for i in raw):
        _warn_pages(job, "which pictures are out in a way")
        return None
    return raw


def _read_printing(job, raw):
    """The picture a helper says it is printing: (said, index or None). A word without it
    (an older helper's) says nothing, and so does a value FCC can't read (once in hub.log)."""
    if raw is UNSAID:
        return False, None
    if raw is None:
        return True, None
    if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
        return True, raw
    _warn_pages(job, "which picture is printing in a way")
    return False, None


def _read_sent(job, raw):
    """The pictures a helper's report says it sent the printer whole (`sent`): a list of
    whole numbers, or one; None when it says nothing (a helper from before the review of
    Group 70b.7) or names them in a way FCC can't read (once in hub.log)."""
    if raw is UNSAID or raw is None:
        return None
    if isinstance(raw, int) and not isinstance(raw, bool):
        raw = [raw]
    if not isinstance(raw, list) or len(raw) > MAX_PICTURES \
            or not all(isinstance(i, int) and not isinstance(i, bool) for i in raw):
        _warn_pages(job, "which pictures it sent in a way")
        return None
    return raw


def _note_out(job, pages, printing, sent=UNSAID):
    """Step 1 of a helper's word: the pictures it says are out join `out` (every word names
    every one so far), and the one it says is printing is the flight (a late word naming an
    earlier one leaves it as it is). A report also says which pictures it sent the printer
    whole (`sent`). A copy its helper printed, or sent, after FCC said to leave it out (FCC's
    answer never reached it) is under way after all, every picture of it: done wins."""
    n = _pictures(job.get("plan"))
    pages = _read_pages(job, pages)
    said, now = _read_printing(job, printing)
    wrote = _read_sent(job, sent)
    if wrote is not None:
        job["sent"] = sorted(set(job.get("sent") or []) | {i for i in wrote if 0 <= i < n})
    out = set(job.get("out") or [])
    if pages:
        out.update(i for i in pages if 0 <= i < n)
    flight = job.get("flight")
    if said:
        if now is None:
            flight = None
        elif now < n and now not in out and (flight is None or flight in out or now >= flight):
            flight = now
    if flight is not None and flight in out:
        flight = None
    touched = set(out) | ({flight} if flight is not None else set()) | set(job.get("sent") or [])
    skipped = set(job.get("skipped") or [])
    if skipped & touched:
        for _key, _c, first, parts in _copies(job.get("plan")):
            span = set(range(first, first + parts))
            if span & touched:
                skipped -= span
    job["out"], job["flight"], job["skipped"] = sorted(out), flight, sorted(skipped)


UNSAVED_WORDS = ("FCC couldn't save its label print jobs just now (the disk refused the file), so nothing "
                 "changed. Try again in a moment.")


def _clear_out(job, strict=False):
    """Step 2: each copy whose every picture is out leaves the print queue as printed, once.
    The job's file is saved first, holding it as cleared, and only then does the queue lose
    it: a save the disk refuses keeps both as they were (the next word, which names every
    picture out again, clears it then), so a copy never leaves the queue twice. A copy a
    person took off at a cancel that printed all the same is cleared without leaving the
    queue again. With `strict` (a report, which ends the job, and It printed: no word comes
    after them), a save the disk refuses is Refused (503 store_busy), so the helper sends its
    report again and the person presses again, never a job ended with a printed copy still
    in the queue (the review of Group 70b.7). Answers (gone, left, cleared): gone and left
    as take_printed answers them, cleared the copies cleared now as (key, copy)."""
    rows = _rows(job)
    newly = [r for r in rows if r["done"] and not r["cleared"]]
    # Group 70c (Derek's answer 5): a location's set leaves the print queue only once all of
    # it this try holds has printed, been left out or been taken off. A stop inside it keeps
    # the whole set queued as it was, so its labels printed before the stop are held here,
    # never cleared one by one (one a person took off at a cancel clears as before).
    unfinished = {label_sets.entry_of(r["key"]) for r in rows
                  if label_sets.entry_of(r["key"]) and not (r["done"] or r["skipped"] or r["taken"])}
    newly = [r for r in newly if r["taken"] or label_sets.entry_of(r["key"]) not in unfinished]
    if not newly:
        return [], {}, []
    before = ([list(c) for c in job["cleared"]], [list(c) for c in job["taken_off"]])
    job["cleared"] = job["cleared"] + [[r["key"], r["copy"]] for r in newly]
    moved = {(r["key"], r["copy"]) for r in newly if r["taken"]}
    if moved:
        job["taken_off"] = [c for c in job["taken_off"] if tuple(c) not in moved]
    if not _save_jobs():
        job["cleared"], job["taken_off"] = before
        if strict:
            raise Refused("store_busy", UNSAVED_WORDS, 503)
        return [], {}, []
    take = {}
    for r in newly:
        if not r["taken"]:
            take[r["key"]] = take.get(r["key"], 0) + 1
    gone, left = _take_counts(take)
    return gone, left, [(r["key"], r["copy"]) for r in newly]


def _follow_queue(job, before=None):
    """Step 3: the copies of a label not under way yet are left out (`skipped`) once the
    print queue no longer wants them: the queue's count, less the copies under way and any
    printed copy not taken off it yet, is how many more it wants. A copy left out stays out
    (a count raised again waits for the next print). Not once a person cancelled the job,
    nor while FCC couldn't read its print queue (it reads as empty then). The first time a
    label's copies are left out says why: lowered (the queue still held it) or removed,
    read from `before`, the queue's counts before this word took its printed copies off
    (the review of Group 70b.7: a count lowered to the copies under way read as removed
    once the printed one had left), else from the queue now. Answers True when it left a
    copy out."""
    if job.get("cancel_asked") or not print_queue_store.readable():
        return False
    counts = _queue_counts()
    held = before if isinstance(before, dict) else counts
    by_key = {}
    for r in _rows(job):
        by_key.setdefault(r["key"], []).append(r)
    skipped = set(job["skipped"])
    changed = False
    for key, rows in by_key.items():
        q = _queued_n(counts, key, len(rows))
        pending = sum(1 for r in rows if r["started"])
        uncleared = sum(1 for r in rows if r["done"] and not r["cleared"] and not r["taken"])
        want = max(0, q - pending - uncleared)
        fresh = [r for r in rows if not (r["done"] or r["started"] or r["skipped"] or r["taken"])]
        for r in fresh[want:]:
            skipped.update(range(r["first"], r["first"] + r["parts"]))
            job["skip_why"].setdefault(key, _skip_reason(key, held))
            changed = True
    if changed:
        job["skipped"] = sorted(skipped)
    return changed


def _skip_reason(key, held):
    """Why copies of `key` were left out, `held` the queue's counts they were judged by:
    'lowered' (the queue still held it), 'changed' (a label of a set still queued, which left
    the set when the locations file changed: the review of the 70 series, it read as taken
    off) or 'removed' (taken off the queue)."""
    if key in held:
        return "lowered"
    entry = label_sets.entry_of(key)
    return "changed" if entry and entry in held else "removed"


def _take_off_rest(job, handed=True):
    """A person cancelled a printing job and took the labels it doesn't print off the print
    queue: each copy of the try neither printed, under way (with `handed`, the one its helper
    was handed next counts as under way: it has it), left out nor taken off already is left
    out and leaves the queue. The job's file is saved first. Every copy in the try of a
    location's set any of those copies belong to comes off with them (Group 70c.2: its labels
    come off, those that printed included), so none clears again: each label's count comes
    down by its copies in the try, and the set leaves the queue once nothing of it is left. A
    label of it raised after the job was made stays for the next print, as a plain label's
    copy does (the review of the 70 series: it left with the set, unsaid). Answers ({key:
    copies taken off}, gone)."""
    rows = _rows(job, handed)
    fresh = [r for r in rows if not (r["done"] or r["started"] or r["skipped"] or r["taken"] or r["cleared"])]
    if not fresh:
        return {}, []
    entries = {label_sets.entry_of(r["key"]) for r in fresh} - {None}
    before = (list(job["skipped"]), [list(c) for c in job["taken_off"]])
    skipped = set(job["skipped"])
    taken = [list(c) for c in job["taken_off"]]
    take, take_q = {}, {}
    for r in fresh:
        skipped.update(range(r["first"], r["first"] + r["parts"]))
        taken.append([r["key"], r["copy"]])
        take[r["key"]] = take.get(r["key"], 0) + 1
        take_q[r["key"]] = take_q.get(r["key"], 0) + 1
    fresh_ids = {(r["key"], r["copy"]) for r in fresh}
    for r in rows:
        if label_sets.entry_of(r["key"]) in entries and not (r["cleared"] or r["taken"]) \
                and (r["key"], r["copy"]) not in fresh_ids:
            taken.append([r["key"], r["copy"]])
            if not r["skipped"]:
                # A copy left out came off the queue's count already, when it was lowered.
                take_q[r["key"]] = take_q.get(r["key"], 0) + 1
    job["skipped"], job["taken_off"] = sorted(skipped), taken
    if not _save_jobs():
        job["skipped"], job["taken_off"] = before
        return {}, []
    gone, _left = _take_counts(take_q)
    return take, gone


def _take_rest(job):
    """A whole try printed (its helper said so, or a person did): its copies leave the print
    queue, less those that left it already copy by copy, those left out and those a person
    took off. A job without a plan (taken before Group 70b.7) takes off its labels as it holds
    them. Answers (gone, left) as take_printed does."""
    if not job.get("plan"):
        take = {}
        for i in job["labels"]:
            take[_key(i)] = take.get(_key(i), 0) + print_queue_store.copies_of(i)
        return _take_counts(take)
    take = {}
    for r in _rows(job):
        if r["cleared"] or r["skipped"] or r["taken"]:
            continue
        take[r["key"]] = take.get(r["key"], 0) + 1
        job["cleared"].append([r["key"], r["copy"]])
    return _take_counts(take)


def _done_copies(job):
    """Per label of the try, in the order it prints: {key, copies, printed, left_out,
    taken_off, stays, finishing, why}, in copies (a place's copy counted once): printed, left
    out by FCC as the queue's count went down, taken off the queue by a person at a cancel,
    and the rest, which stay in the print queue (printing now, to print, or cut short).
    `finishing` (among `stays`): the copies under way, which print whatever a stop does (the
    review of Group 70b.7: after the first word there are two, the one printed and not yet cut
    and the one written after it; and a place's copy started prints with its slots' labels),
    so a stop now leaves `stays - finishing` unprinted. `why` is why copies were left out: 'lowered' (its count went down) or
    'removed' (it was taken off the queue), '' when none were."""
    rows = _rows(job)
    whys = job.get("skip_why") or {}
    tally = []
    for key, copies, _parts in job.get("plan") or []:
        mine = [r for r in rows if r["key"] == key]
        printed = sum(1 for r in mine if r["done"] or r["cleared"])
        taken = sum(1 for r in mine if r["taken"] and not (r["done"] or r["cleared"]))
        left_out = sum(1 for r in mine if r["skipped"] and not r["taken"])
        stays = max(0, copies - printed - left_out - taken)
        finishing = min(stays, sum(1 for r in mine if r["finishing"] and not (r["taken"] or r["cleared"])))
        tally.append({"key": key, "copies": copies, "printed": printed, "left_out": left_out,
                      "taken_off": taken, "stays": stays, "finishing": finishing,
                      "why": (whys.get(key) or "lowered") if left_out else ""})
    return tally


def _in_flight(job):
    """The picture its printer is on now: the one its helper was handed to print next, else
    the one printing and not yet cut. {key, copy, part, parts, index, nth}, or None. `nth`
    is that copy's place among the try's copies that print (1 for the first; the copies left
    out or taken off aren't counted), so every copy before it has printed (the review of
    Group 70b.7: "1 printed, printing the 2nd" while the first is still being cut)."""
    out, skipped = set(job.get("out") or []), set(job.get("skipped") or [])
    for i in (job.get("sent_next"), job.get("flight")):
        if i is not None and i not in out and i not in skipped:
            at = _picture(job.get("plan"), i)
            if at is not None:
                key, c, part, parts = at
                nth = 0
                for r in _rows(job):
                    if not (r["skipped"] or r["taken"]):
                        nth += 1
                    if r["key"] == key and r["copy"] == c:
                        break
                return {"key": key, "copy": c, "part": part, "parts": parts, "index": i, "nth": max(1, nth)}
    return None


def _can_cancel(job):
    """What the job list's Cancel may do now: a waiting job; a job Windows holds; a job
    printing through Windows; a job printing one copy at a time with something left to stop
    once its printer has printed the labels it has (_stoppable). Not once a person cancelled
    it."""
    if job.get("cancel_asked"):
        return False
    if job["state"] == "waiting":
        return True
    if job["state"] != "taken":
        return False
    if job.get("held"):
        return True
    way = job.get("way") or ""
    if way == "driver":
        return True
    if way == "commands" and (job.get("helper") or 0) >= HELPER_PROTOCOL:
        return bool(job.get("plan")) and bool(_stoppable(job))
    return False


def _cancel_words(job):
    """The job's words while a person's cancel is on its way to its helper."""
    way = job.get("way") or ""
    if job.get("cancel_held") or not way:
        return CANCEL_ASKED_WORDS
    if way == "commands":
        return CANCEL_TAKE_OFF_WORDS if job.get("cancel_take_off") else CANCEL_COMMANDS_WORDS
    words = CANCEL_DRIVER_WORDS
    if (job.get("helper") or 0) < HELPER_PROTOCOL:
        words += OLDER_HELPER_HEARS
    return words


def _whose(key, printed, n, copies=1):
    """Copies of a label as the words name them: "#57's other 2" and "#57's other copy" once
    some of it printed, else "2 copies of #57", "1 copy of #57" (a label queued more than once:
    the check of the review of Group 70b.7, "you took #57 off" while #57 ×2 stayed) or "#57".
    Raw text."""
    name = _key_name(key)
    if printed:
        return f"{name}'s other copy" if n == 1 else f"{name}'s other {n}"
    if n == 1:
        return f"1 copy of {name}" if (copies or 1) > 1 else name
    return f"{n} copies of {name}"


def _why_left(job, key):
    why = (job.get("skip_why") or {}).get(key)
    if why == "removed":
        return "you took it off the print queue while it printed"
    if why == "changed":
        return "its place changed in the locations file while it printed, and no longer has this label"
    return "you lowered its count while it printed"


def _stays_names(tally):
    """The labels whose copies stay in the print queue, with their copies: "#57 ×2". Raw."""
    return _names([_item_of(t["key"], t["stays"]) for t in tally if t["stays"]])


def _not_printed(job, tally, stays=True):
    """The pieces of a sentence for what didn't print: what stays in the print queue, what a
    person took off it, what FCC left out and why. Raw text."""
    parts = []
    staying = [t for t in tally if t["stays"]]
    if stays and staying:
        parts.append(f"{_stays_names(tally)} {'stays' if len(staying) == 1 else 'stay'} in the print queue")
    if stays:
        parts.extend(_held_set_words(job))
    for t in tally:
        if t["taken_off"]:
            parts.append(f"you took {_whose(t['key'], t['printed'], t['taken_off'], t['copies'])} off the print "
                         f"queue")
    for t in tally:
        if t["left_out"]:
            n = t["left_out"]
            parts.append(f"{_whose(t['key'], t['printed'], n, t['copies'])} {'was' if n == 1 else 'were'} left out "
                         f"({_why_left(job, t['key'])})")
    return parts


def _tally_counts(tally):
    """(copies printed, copies in the try)."""
    return sum(t["printed"] for t in tally), sum(t["copies"] for t in tally)


def _printed_items(tally):
    return [_item_of(t["key"], t["printed"]) for t in tally if t["printed"]]


def _left_out_log(job, tally):
    """The log's sentences for copies FCC left out, and those a person took off. Escaped."""
    said = ""
    for t in tally:
        n = t["left_out"]
        if n:
            why = (job.get("skip_why") or {}).get(t["key"])
            how = ("it was taken off the print queue" if why == "removed"
                   else "its place changed in the locations file" if why == "changed"
                   else "its count was lowered")
            said += (f" {n} {'more ' if t['printed'] else ''}{'copy' if n == 1 else 'copies'} of "
                     f"{state.esc(_key_name(t['key']))} {'was' if n == 1 else 'were'} left out: "
                     f"{how} while it printed.")
        if t["taken_off"]:
            k = t["taken_off"]
            said += (f" You took {k} {'copy' if k == 1 else 'copies'} of {state.esc(_key_name(t['key']))} off "
                     f"the print queue.")
    return said


def _queue_left(job):
    """{key: copies} the print queue holds now of this try's labels (copies raised while it
    printed, for a job that printed every copy it still wanted)."""
    if not print_queue_store.readable():
        return {}
    counts = _queue_counts()
    return {k: counts[k] for k, _c, _p in job.get("plan") or [] if counts.get(k)}


def _inside_words(job):
    """INSIDE_WORDS, or for a label a person took off the print queue with its label set at
    a cancel (Group 70c.2), words that don't say it stays (the review of the 70 series)."""
    f = job.get("flight")
    if f is not None:
        for r in _rows(job, False):
            if r["first"] <= f < r["first"] + r["parts"]:
                return INSIDE_TAKEN_WORDS if r["taken"] else INSIDE_WORDS
    return INSIDE_WORDS


def _end_follows(job, printed, words, stopped, now, removed):
    """How a job its helper printed one copy at a time ended, once its report's pictures are
    applied: printed when every copy FCC still wanted came out; else cancelled (a person's
    cancel), failed (the printer, or its helper, stopped) or unsure (its helper can't tell).
    A copy that didn't print stays in the print queue, unless a person took it off at a
    cancel. Answers (job, keys taken off the queue)."""
    asked = job.get("cancel_asked")
    if asked and job.get("cancel_take_off"):
        removed = removed + _take_off_rest(job, handed=False)[1]
    stopped = stopped if isinstance(stopped, str) and stopped in STOPS else None
    left = _remaining(job)
    why = _clean_words(words)
    tally = _done_copies(job)
    done, total = _tally_counts(tally)
    pname = state.esc(job["printer_name"])
    names = state.esc(_names(job["labels"]))
    count = _count_labels(job["labels"])
    took_any = any(t["taken_off"] for t in tally)
    if not left and not (asked and took_any):
        parts = _not_printed(job, tally, stays=False)
        said = (f"Printed {done} of its {total} labels: " + "; ".join(parts) + "." if parts
                else "Printed before your Cancel reached its helper." if asked else "")
        job.update(state="printed", done_at=now, words=said, held="", held_since=None)
        _save_jobs()
        _log(f"🖨️ Label printer “{pname}” printed {_count(done)}: {state.esc(_names(_printed_items(tally)))}"
             f"{' (before your Cancel reached its helper)' if asked and not parts else ''}."
             f"{_left_out_log(job, tally)}{_left_words(_queue_left(job))}", "SUCCESS", "00ff00")
        return public(job), removed
    if asked or stopped == "cancel":
        # A label printed and not yet out (its helper names it as printing) when the blank
        # page that ends a stopped job didn't finish (the printer stopped before that page,
        # or during it, or its helper lost the printer): it may be inside, and the printer's
        # own words say why (the review of Group 70b.7: they were dropped, and a cancel the
        # printer cut short read as a clean one).
        close = job.get("close") or ""
        inside = close != "ok" and job.get("flight") is not None
        # FCC counts the labels that came out (cut); the helper's words, added when the closing
        # page went wrong, count the ones the printer printed: "came out" keeps the two apart
        # (the check of the review of Group 70b.7: they read as two counts of one thing).
        noisy = bool(why) and close in ("error", "off", "silent")
        verb = "came out" if inside or noisy else "printed"
        head = (f"Cancelled after {done} of its {total} labels {verb}" if done
                else f"Cancelled before its label {verb}" if total == 1
                else f"Cancelled before any of its {total} labels {verb}")
        parts = _not_printed(job, tally)
        said = head + (": " + "; ".join(parts) if parts else "") + "."
        if why and (close in ("error", "off", "silent") or inside):
            said += " " + _sentence(why)
        if inside:
            said += " " + _inside_words(job)
        job.update(state="cancelled", done_at=now, words=said, held="", held_since=None)
        _save_jobs()
        _log(f"🖨️ Print job for label printer “{pname}” ({count}: {names}): {state.esc(said)}")
        return public(job), removed
    unsure = _uncertain(job)
    # A helper that said which pictures it sent, none of them unconfirmed, sent the printer
    # nothing that may have printed unseen: nothing to ask (the check of the review of Group
    # 70b.7: a job its helper couldn't start asked whether it printed).
    nothing_unseen = printed is None and isinstance(job.get("sent"), list) and not unsure
    if stopped in ("error", "fcc") or printed is False or nothing_unseen:
        why = why or "Its helper didn't say why."
        if why[-1] not in ".!?":
            why += "."
        who = "the printer" if stopped == "error" else "its helper"
        verb = "came out" if job.get("flight") is not None else "printed"
        said = f"{done} of its {total} labels {verb} before {who} stopped: {why}" if done else _sentence(why)
        parts = _not_printed(job, tally)
        if parts:
            said += " " + _sentence("; ".join(parts))
        if job.get("flight") is not None:
            said += " " + _inside_words(job)
        job.update(state="failed", done_at=now, words=said, held="", held_since=None)
        _save_jobs()
        what = "stopped part-way through" if done else "couldn't print"
        _log(f"⚠️ Label printer “{pname}” {what} {count} ({names}): {state.esc(said)}",
             "WARNING", "ffaa00")
        return public(job), removed
    if printed is True and not why:
        why = "its helper said they printed, but didn't say every label came out"
    why = (why or "its helper couldn't tell whether it printed").rstrip(".")
    if unsure:
        n = len(_copies_hit(job, unsure))
        if done:
            said = (f"{done} of its {total} labels printed; FCC can't tell whether "
                    f"{'the next one' if n == 1 else f'the next {n}'} came out ({why}).")
        else:
            said = (f"FCC can't tell whether {'its first label' if n == 1 else f'its first {n} labels'} "
                    f"came out ({why}).")
        if [i for i in left if i not in set(unsure)]:
            said += " The others weren't sent and stay in the print queue."
    else:
        said = (f"{done} of its {total} labels printed; FCC can't tell how the rest went ({why})."
                if done else f"FCC can't tell whether its labels printed ({why}).")
    job.update(state="unsure", words=said, held="", held_since=None)
    _save_jobs()
    _log(f"⚠️ Label printer “{pname}” may have printed more of {count} ({names}): {state.esc(said)} FCC "
         f"won't send them again by itself: in the print queue, say whether it printed.", "WARNING", "ffaa00")
    return public(job), removed


def _sweep_words(job, mins):
    """A taken job's words once its helper has said nothing for TAKEN_TIMEOUT_S."""
    way = job.get("way") or ""
    if job.get("cancel_asked"):
        if job.get("cancel_held") or not way:
            return (f"You cancelled it while Windows was holding it, and its helper hasn't said within {mins} "
                    f"minutes whether it did: Windows' print queue may still hold it, so check there.")
        if way == "commands":
            if _follows(job):
                which = _unsure_which(job, _tally_counts(_done_copies(job))[0])
                if which:
                    return (f"You cancelled it while it printed, and its helper hasn't said within {mins} minutes "
                            f"how far it got, so FCC can't tell whether {which} came out: say whether "
                            f"{'it' if which in ('the next one', 'its first label') else 'they'} did.")
            return (f"You cancelled it while it printed, and its helper hasn't said within {mins} minutes how "
                    f"far it got: say whether its labels printed.")
        return (f"You cancelled it while Windows printed it, and its helper hasn't said within {mins} minutes "
                f"whether it cancelled it there: check Windows' print queue, then say whether its labels "
                f"printed.")
    if _follows(job):
        # Named as It printed takes them (_uncertain: the one printing and the one handed
        # next; the check of the review of Group 70b.7: the words named none, and It printed
        # took two).
        done, total = _tally_counts(_done_copies(job))
        which = _unsure_which(job, done)
        if done:
            return (f"{done} of its {total} labels printed; its helper hasn't said within {mins} minutes how "
                    f"the rest went" + (f", so FCC can't tell whether {which} came out." if which else "."))
        if which:
            return (f"Its helper took it and hasn't said within {mins} minutes how it went, so FCC can't "
                    f"tell whether {which} came out.")
    return f"Its helper took it and hasn't said within {mins} minutes whether it printed."


def _unsure_which(job, done):
    """The labels FCC can't confirm (_uncertain), counted in copies as It printed counts
    them: "the next one", "the next 2", "its first label", "its first 2 labels"; '' for
    none."""
    n = len(_copies_hit(job, _uncertain(job)))
    if not n:
        return ""
    if done:
        return "the next one" if n == 1 else f"the next {n}"
    return "its first label" if n == 1 else f"its first {n} labels"


def _say_late(job, newly):
    """A word or report its helper sent before a person answered for the job (It printed,
    Cancel, Print again), and that FCC heard only after, still counted copies that came out:
    they left the print queue, said in one Activity Log line, so the queue's count never
    changes unsaid. `newly` is _clear_out's (key, copy) list."""
    if not newly:
        return
    counts = {}
    for key, _c in newly:
        counts[key] = counts.get(key, 0) + 1
    one = len(newly) == 1
    _log(f"🖨️ Label printer “{state.esc(job['printer_name'])}” printed "
         f"{state.esc(_names([_item_of(k, n) for k, n in counts.items()]))} after all (its helper's word came "
         f"after you answered for the job), so {'it' if one else 'they'} left the print queue.")


def set_plan(printer, jid, attempt, plan):
    """FCC drew the pictures of the job this printer's helper just took: `plan` is [[key,
    copies, parts], ...] in the order they print. FCC keeps it with the job, so a job its
    helper prints one copy at a time is cleared copy by copy, and one printed as a whole is
    still shown copy by copy. A plan FCC can't use leaves the job without one, printed and
    cleared as a whole. Answers the job, or None when that try no longer has it (given back
    or cancelled meanwhile)."""
    with _LOCK:
        _ready("jobs")
        job = _job(jid) if isinstance(jid, str) else None
        if job is None or job["printer"] != printer["id"] or job["state"] != "taken" \
                or isinstance(attempt, bool) or job["attempt"] != attempt:
            return None
        clean = _clean_plan(plan)
        job.update(plan=clean, out=[], flight=None, sent_next=0 if clean else None, skipped=[],
                   cleared=[], taken_off=[], skip_why={})
        _save_jobs()
        return public(job)


def printing_info(key):
    """The open print job holding the label `key` names, as the queue's copies answers say
    it: {printing, way, follows, state, helper}. `printing`: how many copies of it that job
    will still print. A waiting job prints what the queue holds when its printer takes it,
    its own copies at most; a job that follows the queue prints the copies under way and as
    many of the rest as the queue still wants (none more once cancelled); any other job
    prints every copy it took; a job FCC is unsure of prints nothing by itself (the review of
    Group 70b.7: it read as printing the copies under way, which wait for a person's
    answer). `helper`: the version its printer's helper said when it took the job (0 for
    none), so the page never tells a new helper's person to update it while FCC draws its
    labels. {printing: 0, way: '', follows: False, state: None, helper: 0} when no open job
    holds it."""
    key = str(key)
    with _LOCK:
        for j in _JOBS:
            if j["state"] not in OPEN_STATES:
                continue
            item = next((i for i in j["labels"] if _key(i) == key), None)
            if item is not None:
                return _printing_in(j, key, item)
            # A location's set (Group 70c): the job prints its labels as parts, and says
            # how many of them it will still print.
            parts = [i for i in j["labels"] if label_sets.entry_of(_key(i)) == key]
            if parts:
                counts = _queue_counts() if print_queue_store.readable() else None
                infos = [_printing_in(j, _key(i), i, counts) for i in parts]
                return dict(infos[0], printing=sum(x["printing"] for x in infos))
    return {"printing": 0, "way": "", "follows": False, "state": None, "helper": 0}


def _printing_in(j, key, item, counts=None):
    """printing_info's answer for the open job `j`, which holds `item` (key `key`); `counts`
    the queue's counts when the caller read them already."""
    with _LOCK:
        if counts is None and print_queue_store.readable():
            counts = _queue_counts()
        mine = print_queue_store.copies_of(item)
        if j["state"] == "waiting":
            if counts is not None:
                mine = min(mine, _queued_n(counts, key, mine))
            return {"printing": mine, "way": "", "follows": False, "state": "waiting", "helper": 0}
        way = j.get("way") or ""
        helper = j.get("helper") or 0
        if j["state"] == "unsure":
            return {"printing": 0, "way": way, "follows": _follows(j), "state": "unsure", "helper": helper}
        if not j.get("plan"):
            return {"printing": mine, "way": way, "follows": False, "state": j["state"], "helper": helper}
        rows = [r for r in _rows(j) if r["key"] == key]
        if _follows(j):
            pending = sum(1 for r in rows if r["started"])
            n = pending
            if j["state"] == "taken" and not j.get("cancel_asked"):
                fresh = [r for r in rows if not (r["done"] or r["started"] or r["skipped"] or r["taken"])]
                want = len(fresh)
                if counts is not None:
                    uncleared = sum(1 for r in rows if r["done"] and not r["cleared"] and not r["taken"])
                    want = max(0, _queued_n(counts, key, pending + uncleared + len(fresh))
                               - pending - uncleared)
                n += min(len(fresh), want)
            return {"printing": n, "way": way, "follows": True, "state": j["state"], "helper": helper}
        n = sum(1 for r in rows if not (r["cleared"] or r["skipped"] or r["taken"]))
        return {"printing": n, "way": way, "follows": False, "state": j["state"], "helper": helper}


# --- jobs, as each step changes them ---------------------------------------------

def _sweep():
    """A job its helper took, and hasn't said anything of for TAKEN_TIMEOUT_S (no report,
    and no word of how far it has got), becomes unsure, said once in the Activity Log, in
    words for the way it prints. One a person cancelled while Windows held it says that
    Windows' print queue may still hold it. One a person cancelled and took the labels it
    doesn't print off the print queue takes those off, except the ones under way. Called
    under _LOCK by every read and change."""
    now = _now()
    changed = []
    mins = TAKEN_TIMEOUT_S // 60
    for j in _JOBS:
        last = j.get("heard_at") or j["taken_at"]
        if j["state"] == "taken" and last is not None and now - last > TAKEN_TIMEOUT_S:
            j.update(state="unsure", held="", held_since=None, words=_sweep_words(j, mins))
            changed.append(j)
    if not changed:
        return
    for j in changed:
        if _follows(j) and j.get("cancel_asked") and j.get("cancel_take_off"):
            _take_off_rest(j)
    _save_jobs()
    for j in changed:
        way = j.get("way") or ""
        labels = f"{_count_labels(j['labels'])} ({state.esc(_names(j['labels']))})"
        pname = state.esc(j["printer_name"])
        if j.get("cancel_asked"):
            if j.get("cancel_held") or not way:
                _log(f"⚠️ You cancelled {labels} that Windows was holding for label printer “{pname}”, and its "
                     f"helper hasn't said within {mins} minutes whether it cancelled them. Windows' print queue "
                     f"may still hold them: check there, then say in the print queue whether they printed.",
                     "WARNING", "ffaa00")
            elif way == "commands":
                _log(f"⚠️ You cancelled {labels} while label printer “{pname}” printed them, and its helper "
                     f"hasn't said within {mins} minutes how far it got: say in the print queue whether they "
                     f"printed.", "WARNING", "ffaa00")
            else:
                _log(f"⚠️ You cancelled {labels} while Windows printed them for label printer “{pname}”, and its "
                     f"helper hasn't said within {mins} minutes whether it cancelled them there: check Windows' "
                     f"print queue, then say in the print queue whether they printed.", "WARNING", "ffaa00")
            continue
        _log(f"⚠️ Label printer “{pname}” took {labels} and hasn't said within {mins} minutes whether they "
             f"printed. FCC won't send them again by itself: in the print queue, say whether they printed.",
             "WARNING", "ffaa00")


def jobs(most_finished=20):
    """Every open job and the newest finished ones, newest first."""
    with _LOCK:
        _ready("jobs")
        _sweep()
        open_ = [j for j in _JOBS if j["state"] in OPEN_STATES]
        done = [j for j in _JOBS if j["state"] not in OPEN_STATES]
        done.sort(key=lambda j: j["done_at"] or j["made_at"] or 0, reverse=True)
        open_.sort(key=lambda j: j["made_at"] or 0, reverse=True)
        return [public(j) for j in open_ + done[:most_finished]]


def make_jobs(printer_id, keys, look="r", shown=None):
    """Make print jobs of the queued labels these keys name, for one printer: one job of
    them all, every label size together, in the order the keys came (Derek's D5,
    2026-12-18: a print of spool and location labels then starts with one blank lead-in
    of tape, not one per size; through Windows' driver the helper prints each size as a
    Windows job of its own), MAX_LABELS_PER_JOB labels a job at most, copies counted.
    Each prints in `look` (the look its preview showed: label_render's 'r' or 'copy'; a
    place's labels print in today's templates whatever the look). A key FCC's queue
    doesn't hold, or that an open job holds already, is left out and named; so is a queued
    set that prints nothing (every label at ×0: it stays in the queue) or whose place left the
    locations file (it leaves the queue). `shown` (optional, the print window's): what it
    showed of each key, a set's {member: count} of its labels above 0, any other label its
    copies; a key whose labels moved in the queue since refuses the whole print, 409
    `changed`, so nothing the window didn't show prints (the review of the 70 series). Answers
    (jobs, not_queued, in_job, {empty, gone}: the set keys left out so)."""
    if look not in LOOKS:
        raise Refused("bad_look", "FCC has no such label layout.")
    if not isinstance(keys, list) or not keys:
        raise Refused("no_labels", "Nothing to print: the request named no labels.")
    if len(keys) > MAX_KEYS:
        raise Refused("too_many_labels", f"FCC prints {MAX_KEYS} labels at most in one go.")
    with _LOCK:
        _ready("printers", "jobs")
        _sweep()
        p = _printer_or_refuse(printer_id, "choose another printer in this window.")
        queued = {}
        for item in print_queue_store.snapshot()[0]:
            clean = print_queue_store._clean(item)
            if clean is not None:
                queued[_key(clean)] = clean
        busy = _busy_keys()
        units, not_queued, in_job, empty, gone_sets, seen = [], [], [], [], [], set()
        sets = None
        for k in keys:
            if isinstance(k, bool) or not isinstance(k, (str, int)):
                continue
            k = str(k)
            if k in seen:
                continue
            seen.add(k)
            if k not in queued:
                not_queued.append(k)
            elif k in busy:
                in_job.append(k)
            elif queued[k]["type"] == "location" and label_sets.mode_of(queued[k]):
                # Group 70c: a queued location prints its set, each label at its count (one
                # from an older page, with no mode, prints its own label and its slots'
                # labels at its copies, as before: a count changed on it waits while a job
                # holds it so, holds_whole).
                if sets is None:
                    try:
                        sets = label_sets.read()
                    except label_sets.Unread as e:
                        raise Refused("locations_unread", e.words, 503)
                parts = label_sets.part_items(queued[k], *sets)
                if parts:
                    units.append(parts)
                elif label_sets.place_gone(queued[k], sets[0]):
                    gone_sets.append(k)
                else:
                    empty.append(k)
            else:
                units.append([queued[k]])
        moved = _moved_since_shown(shown, [str(k) for k in keys if not isinstance(k, bool)
                                           and isinstance(k, (str, int))], queued, busy, sets)
        if moved:
            raise Refused("changed", f"The print queue changed while this window was up ({_join([_key_name(k) for k in moved])}), "
                                     f"so nothing was printed. The window shows the labels now: look at them again, "
                                     f"then press Print.", 409)
        if gone_sets:
            # A set whose place left the locations file prints nothing, ever: it leaves the
            # queue, as a label whose record is gone does (drop_gone; the review of the 70
            # series: it stayed, said as at ×0).
            print_queue_store.remove(gone_sets)
            _log(f"🖨️ {state.esc(_set_names(gone_sets))} {'is' if len(gone_sets) == 1 else 'are'} no longer in "
                 f"the locations file, so {'its' if len(gone_sets) == 1 else 'their'} labels left the print queue.", "WARNING", "ffaa00")
        if not units and (empty or gone_sets) and not not_queued and not in_job:
            raise Refused("nothing_to_print", "Nothing to print: " + set_skip_words(empty, gone_sets, refused=True),
                          409)
        made = []
        now = _now()
        ids = {j["id"] for j in _JOBS}
        while units:
            # A job prints MAX_LABELS_PER_JOB labels at most, each label's copies counted
            # (Group 70b.6), whatever their sizes (Derek's D5, 2026-12-18). A location's set
            # stays in one job when it fits one (Group 70c: a stop inside it keeps it whole);
            # one bigger than a job fills what is left of this job, the rest going on.
            chunk, total = [], 0
            while units:
                unit = units[0]
                size = sum(print_queue_store.copies_of(i) for i in unit)
                if total + size <= MAX_LABELS_PER_JOB:
                    chunk.extend(unit)
                    total += size
                    units.pop(0)
                    continue
                if chunk and size <= MAX_LABELS_PER_JOB:
                    break
                head, used = [], 0
                for i in unit:
                    n = print_queue_store.copies_of(i)
                    if used + n > MAX_LABELS_PER_JOB - total:
                        break
                    head.append(i)
                    used += n
                if not head:
                    break
                chunk.extend(head)
                total += used
                units[0] = unit[len(head):]
                break
            jid = "lj-" + secrets.token_hex(5)
            while jid in ids:
                jid = "lj-" + secrets.token_hex(5)
            ids.add(jid)
            job = {"id": jid, "printer": p["id"], "printer_name": p["name"], "kind": _job_kind(chunk),
                   "look": look, "labels": [dict(i) for i in chunk], "state": "waiting", "attempt": 0,
                   "made_at": now, "taken_at": None, "heard_at": None, "progress": None,
                   "done_at": None, "words": "", "held": "", "held_since": None, "cancel_asked": None,
                   "way": "", "helper": 0, **_fresh_try()}
            _JOBS.append(job)
            made.append(job)
        # A set bigger than a job is split across jobs: each of them names it, so a stop in
        # one never says the set stays as it was (the review of the 70 series).
        holders = {}
        for job in made:
            for i in job["labels"]:
                entry = label_sets.entry_of(_key(i))
                if entry:
                    holders.setdefault(entry, set()).add(job["id"])
        for job in made:
            split = sorted(e for e, jids in holders.items() if len(jids) > 1 and job["id"] in jids)
            if split:
                job["split_sets"] = split[:MAX_SPLIT_SETS]
        if made:
            _save_jobs()
            for job in made:
                _log(f"🖨️ {_count_labels(job['labels'])} sent to the label printer “{state.esc(p['name'])}”: "
                     f"{state.esc(_names(job['labels']))}.")
        return [public(j) for j in made], not_queued, in_job, {"empty": empty, "gone": gone_sets}


def _shown_counts(want):
    """A set's labels as the print window showed them: {member: count above 0}."""
    out = {}
    for m, n in (want.items() if isinstance(want, dict) else []):
        if isinstance(m, str) and isinstance(n, int) and not isinstance(n, bool) and n > 0:
            out[m] = n
    return out


def _moved_since_shown(shown, keys, queued, busy, sets):
    """The keys whose labels moved in the print queue since the print window showed them
    (make_jobs' `shown`): a set whose labels above 0 differ, any other label whose copies
    differ. A key the window sent nothing for isn't checked (an older page). `sets` is
    label_sets.read()'s answer when make_jobs read it already."""
    if not isinstance(shown, dict) or not shown:
        return []
    moved, seen = [], set()
    for k in keys:
        if k in seen or k not in shown or k not in queued or k in busy:
            continue
        seen.add(k)
        want, item = shown[k], queued[k]
        if item["type"] == "location" and label_sets.mode_of(item):
            if sets is None:
                try:
                    sets = label_sets.read()
                except label_sets.Unread as e:
                    raise Refused("locations_unread", e.words, 503)
            now = {m["key"]: n for m, n in label_sets.parts(item, *sets)}
            if not isinstance(want, dict) or _shown_counts(want) != now:
                moved.append(k)
        elif isinstance(want, int) and not isinstance(want, bool):
            if print_queue_store.copies_of(item) != want:
                moved.append(k)
    return moved


def _set_names(keys):
    return _join([str(k).partition(":")[2] for k in keys])


def set_skip_words(empty, gone, refused=False):
    """What a print leaves out of the queued sets it was asked for (make_jobs): those that
    print nothing (every label at ×0: they stay in the print queue) and those whose place
    left the locations file (they left it). Raw text; '' for none. `refused`: the words of a
    print that made no job, after "Nothing to print: "."""
    out = []
    if empty:
        names = _set_names(empty)
        if refused:
            out.append(f"every label of {names} is at ×0. Raise one in 🛒 Queue to print it.")
        elif len(empty) == 1:
            out.append(f"{names} prints nothing (every label of it is at ×0), so it stays in the print queue.")
        else:
            out.append(f"{names} print nothing (every label of theirs is at ×0), so they stay in the print "
                       f"queue.")
    if gone:
        names = _set_names(gone)
        out.append(f"{names} {'is' if len(gone) == 1 else 'are'} no longer in your locations file, so "
                   f"{'its' if len(gone) == 1 else 'their'} labels left the print queue.")
    return " ".join(out)


def take_next(printer, flags=None):
    """The helper of this printer asks for work: the oldest waiting job for it, now
    taken (its attempt counted), or None. A label taken off the print queue since the
    job was made (sent to P-touch, or removed) is left out of it; a job left with no
    label is cancelled, and the next one is taken. `flags` is what the helper's ask said
    (Group 70b.7): `commands` (it sends the printer's own commands) and `helper` (its
    version: 2 or more prints a job one copy at a time). A label's copies are what the print
    queue holds when the printer takes the job, the job's own at most: one lowered since the
    job was made prints fewer, and one raised waits for the next print (not while FCC can't
    read its print queue, which reads as empty then). Each take starts the try's record
    afresh."""
    flags = flags if isinstance(flags, dict) else {}
    way = "commands" if flags.get("commands") is True else "driver"
    helper = _helper_version(flags.get("helper"))
    with _LOCK:
        _ready("jobs")
        now = _now()
        _SEEN[printer["id"]] = now
        _HELPER_SAYS[printer["id"]] = ""
        _sweep()
        while True:
            waiting = [j for j in _JOBS if j["printer"] == printer["id"] and j["state"] == "waiting"]
            if not waiting:
                return None
            if not print_queue_store.readable():
                # The queue reads as empty while FCC can't read its file: every job would read
                # as having none of its labels left (the review of Group 70b.7). Each waits.
                _say_once("print_queue", "unreadable", QUEUE_UNREAD_TAKE_WORDS)
                return None
            job = min(waiting, key=lambda j: j["made_at"] or 0)
            counts = _queue_counts()
            # A label a 📄 Send is writing now is the send's (it takes it off the queue
            # once its file is written), as a label sent before the take always was. A part of
            # a location's set is the queue's while its entry is and its count is above 0.
            kept = [i for i in job["labels"] if _still_queued(i, counts)]
            if not kept:
                job.update(state="cancelled", done_at=now,
                           words="None of its labels were in the print queue any more when its printer "
                                 "asked for it.")
                _save_jobs()
                continue
            if print_queue_store.readable():
                kept = [_with_copies(i, min(print_queue_store.copies_of(i),
                                            _queued_n(counts, _key(i), print_queue_store.copies_of(i)) or 1))
                        for i in kept]
            if way == "driver" and _job_kind(kept) == "mixed":
                kept = _one_size_for_the_driver(job, kept)
            job["labels"] = kept
            job.update(state="taken", attempt=job["attempt"] + 1, taken_at=now, heard_at=None,
                       progress=None, words="", held="", held_since=None, cancel_asked=None,
                       way=way, helper=helper, **_fresh_try())
            _save_jobs()
            return public(job)


def _one_size_for_the_driver(job, labels):
    """A helper printing through Windows' driver prints each label size as a Windows job of
    its own, and when a later size failed after an earlier one printed, FCC could only be
    told the whole job printed or didn't (the review of the 70 series). So such a helper takes
    one size at a time: the labels of the first label's size stay in this job, and the rest
    wait as a print job of their own, next in line, its labels in the order they came. A
    helper sending the printer's own commands keeps every size in one job (Derek's D5,
    2026-12-18: one blank lead-in for them all), which through the driver saved no tape.
    Answers this job's labels. The caller saves the jobs."""
    first = _kind_of(labels[0])
    mine = [i for i in labels if _kind_of(i) == first]
    rest = [i for i in labels if _kind_of(i) != first]
    ids = {j["id"] for j in _JOBS}
    jid = "lj-" + secrets.token_hex(5)
    while jid in ids:
        jid = "lj-" + secrets.token_hex(5)
    new = {"id": jid, "printer": job["printer"], "printer_name": job["printer_name"], "kind": _job_kind(rest),
           "look": job["look"], "labels": [dict(i) for i in rest], "state": "waiting", "attempt": 0,
           "made_at": job["made_at"], "taken_at": None, "heard_at": None, "progress": None,
           "done_at": None, "words": "", "held": "", "held_since": None, "cancel_asked": None,
           "way": "", "helper": 0, **_fresh_try()}
    _JOBS.insert(_JOBS.index(job) + 1, new)
    job["kind"] = _job_kind(mine)
    _log(f"🖨️ Label printer “{state.esc(job['printer_name'])}” prints through Windows, so FCC sends it one label "
         f"size at a time: {_count_labels(rest)} ({state.esc(_names(rest))}) wait as a print job of their own, "
         f"next in line.")
    return mine


def hello(printer, says="", look=False):
    """The helper of this printer says it is there, without taking a job: `says` is why
    its printer isn't ready ("it is off or unplugged"), '' when it is. Answers how many
    jobs wait for it. `look`: only that, for one that isn't the helper."""
    with _LOCK:
        _ready("jobs")
        if not look:
            _SEEN[printer["id"]] = _now()
            _HELPER_SAYS[printer["id"]] = _clean_words(says)
        _sweep()
        return sum(1 for j in _JOBS if j["printer"] == printer["id"] and j["state"] == "waiting")


def give_back(printer, jid, attempt, why):
    """FCC couldn't hand this printer its job's pictures (Spoolman or the locations file
    didn't answer, or labels can't be drawn here): the job it just took waits again, with
    `why`, for the helper's next ask. Said in the Activity Log when `why` changes, never
    at every ask. A job no longer taken by this try is left as it is. Answers the job."""
    with _LOCK:
        _ready("jobs")
        job = _job(jid) if isinstance(jid, str) else None
        if job is None or job["printer"] != printer["id"] or job["state"] != "taken" \
                or job["attempt"] != attempt:
            return public(job) if job is not None else None
        why = _clean_words(why) or "FCC couldn't draw its labels."
        said = _GAVE_BACK.get(job["id"]) == why
        _GAVE_BACK[job["id"]] = why
        job.update(state="waiting", taken_at=None, heard_at=None, progress=None, words=why,
                   held="", held_since=None, cancel_asked=None)
        _save_jobs()
        if not said:
            _log(f"⚠️ FCC couldn't hand the label printer “{state.esc(job['printer_name'])}” "
                 f"{_count_labels(job['labels'])} ({state.esc(_names(job['labels']))}): {state.esc(why)} "
                 f"It tries again when the printer next asks.", "WARNING", "ffaa00")
        return public(job)


def drop_gone(printer, jid, gone):
    """Labels whose spool, filament or place is no longer there, found while drawing this
    printer's taken job: each leaves the job and the print queue (as 📄 Send takes them
    off), said in one Activity Log line. `gone` is [(key, why)]. A job left with no label
    is cancelled. Answers the job."""
    with _LOCK:
        _ready("jobs")
        job = _job(jid) if isinstance(jid, str) else None
        if job is None or job["printer"] != printer["id"] or not gone:
            return public(job) if job is not None else None
        keys = {k for k, _why in gone}
        out = [i for i in job["labels"] if _key(i) in keys]
        if not out:
            return public(job)
        job["labels"] = [i for i in job["labels"] if _key(i) not in keys]
        # A label of a location's set isn't a queue item of its own: the set follows the
        # locations file, so one whose location is gone has left the set already.
        print_queue_store.remove([_key(i) for i in out if not label_sets.entry_of(_key(i))])
        whys = sorted({why for _k, why in gone})
        if not job["labels"]:
            job.update(state="cancelled", done_at=_now(),
                       words="None of its labels' records are there any more: " + "; ".join(whys) + ".")
        _save_jobs()
        _log(f"🗑️ {_count(len(out))} taken off the print queue, as {'its record is' if len(out) == 1 else 'their records are'} "
             f"no longer there: {state.esc(_names(out))} ({state.esc('; '.join(whys))}).", "WARNING", "ffaa00")
        return public(job)


def progress(printer, jid, attempt, printed, of=None, held=None, pages=None, printing=UNSAID,
             want_todo=False):
    """The helper of this printer says how far a job it is printing has got: `printed`
    labels so far, of `of` (the pictures it prints: a place's slot labels and every copy
    counted; None when it can't say). Each word restarts the job's TAKEN_TIMEOUT_S clock,
    so a long job is never unsure while its helper prints it, and the page's job list
    shows how far it has got. `held` is why Windows is holding the job ('' or None when it
    isn't): the job list shows it with a Cancel button, and the Activity Log says it once
    a try (again only when the words change). A job FCC turned unsure meanwhile (its
    helper said nothing for TAKEN_TIMEOUT_S) is printing after all: it is taken again,
    said in the Activity Log. A word about another printer's job, an earlier try, or a job
    no longer taken (a person said it printed, printed it again or cancelled it) is
    refused, and its helper sends no more of it. Answers the job: its `cancel_asked` set
    tells the helper a person cancelled it, so the helper cancels it in Windows' print
    queue and reports how it ended.

    Group 70b.7: the helper of a job it prints one copy at a time also says which pictures
    are out (`pages`, every one so far) and which it is printing (`printing`). Each copy
    whose every picture is out leaves the print queue then, once; the copies the queue's
    count no longer wants are left out; and with `want_todo` the answer is (job, todo):
    the pictures FCC still wants printed, in order, none once a person cancelled it, or
    None for a job that isn't printed that way. A word refused because a person answered for
    the job meanwhile still counts its pictures out first."""
    with _LOCK:
        _ready("jobs")
        now = _now()
        _SEEN[printer["id"]] = now
        job = _job(jid) if isinstance(jid, str) else None
        if job is None or job["printer"] != printer["id"]:
            raise Refused("no_job", "FCC has no such job for this printer.", 404)
        if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt != job["attempt"]:
            raise Refused("old_attempt", "That is an earlier try of this job, so FCC changed nothing: "
                          "the helper sends no more of it.", 409)
        follows = _follows(job)
        if job["state"] not in ("taken", "unsure"):
            if follows:
                _note_out(job, pages, printing)
                _say_late(job, _clear_out(job)[2])
                _save_jobs()
            raise Refused("not_taken", f"That job is {job['state']} already, so FCC changed nothing: "
                          f"the helper sends no more of it.", 409)
        got = _clean_progress({"printed": printed, "of": of})
        if got is None:
            raise Refused("bad_progress", "A helper says how far a job has got as printed: a whole number "
                          "of labels, and of: how many it prints.", 400)
        why = _clean_words(held)
        revived = job["state"] == "unsure"
        since = (job.get("held_since") or now) if why else None
        if revived:
            words = _cancel_words(job) if job.get("cancel_asked") else ""
        else:
            words = job["words"]
        todo = None
        if follows:
            _note_out(job, pages, printing)
            before = _queue_counts() if print_queue_store.readable() else None
            _clear_out(job)
            job["sent_next"] = None             # its helper has said where it is
            _follow_queue(job, before)
            todo = _todo(job)
            job["sent_next"] = todo[0] if todo else None
        job.update(state="taken", heard_at=now, progress=got, held=why, held_since=since, words=words)
        _save_jobs()
        if revived:
            of_words = f" of {got['of']}" if got["of"] else ""
            _log(f"🖨️ Label printer “{state.esc(job['printer_name'])}” is printing {_count_labels(job['labels'])} "
                 f"({state.esc(_names(job['labels']))}) after all: {got['printed']}{of_words} printed so far.")
        if why and not job.get("cancel_asked") and _HELD_SAID.get(job["id"]) != (job["attempt"], why):
            _HELD_SAID[job["id"]] = (job["attempt"], why)
            _log(f"⏸️ Windows is holding {_count_labels(job['labels'])} ({state.esc(_names(job['labels']))}) "
                 f"for label printer “{state.esc(job['printer_name'])}”: {state.esc(_sentence(why))} They print "
                 f"once it is ready, or press Cancel on the job in the print queue window to cancel them.",
                 "WARNING", "ffaa00")
        return (public(job), todo) if want_todo else public(job)


def report(printer, jid, attempt, printed, words="", pages=None, printing=UNSAID, stopped=None, close=None,
           sent=UNSAID):
    """The helper says how its job went. Printed: its labels leave the print queue
    (those still in it). Failed: they stay, with the helper's words. None (Group 70b.5:
    the helper can't tell, as when the printer took the job and never said it printed):
    unsure at once, as a job taken and never reported becomes, and its labels stay in the
    print queue until a person says. A report of another printer's job, of an earlier
    try, or of a job no longer taken changes nothing. Answers (job, keys taken off the
    queue).

    Group 70b.7: the helper of a job it printed one copy at a time also says which pictures
    came out (`pages`), which it was printing when it stopped (`printing`), why it stopped
    short of what FCC still wanted (`stopped`: cancel, fcc or error) and how the blank page it
    ends a stopped job with went (`close`: ok, error, off or silent), and (the review of Group
    70b.7) which pictures it sent the printer whole (`sent`), so FCC knows which may have come
    out unheard. Each copy that came out leaves the print queue, and the job ends from what
    its pictures did (_end_follows). A whole try printed takes off the queue only the copies
    that hadn't left it already. A job file the disk refuses as a copy leaves the queue is
    Refused (503 store_busy): the helper keeps its report and sends it again."""
    with _LOCK:
        _ready("jobs")
        _SEEN[printer["id"]] = _now()
        job = _job(jid) if isinstance(jid, str) else None
        if job is None or job["printer"] != printer["id"]:
            raise Refused("no_job", "FCC has no such job for this printer.", 404)
        if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt != job["attempt"]:
            raise Refused("old_attempt", "That report is for an earlier try of this job, so FCC "
                          "changed nothing.", 409)
        now = _now()
        pname = state.esc(job["printer_name"])
        follows = _follows(job)
        removed, newly = [], []
        if follows:
            # A save the disk refuses leaves the job as it was, in memory too, so the next save
            # of any job writes nothing of it (the check of the review of Group 70b.7): the
            # helper sends its report again.
            was = (list(job.get("out") or []), job.get("flight"), list(job.get("skipped") or []),
                   list(job["sent"]) if isinstance(job.get("sent"), list) else job.get("sent"))
            _note_out(job, pages, printing, sent)
            try:
                gone, _left, newly = _clear_out(job, strict=True)
            except Refused:
                job["out"], job["flight"], job["skipped"], job["sent"] = was
                raise
            removed = list(gone)
            if isinstance(close, str) and close in CLOSES and close:
                job["close"] = close
        if job["state"] == "waiting" and attempt > 0 and follows:
            # A person pressed Print again on the job, and its helper's report of that same
            # try comes now: what came out has left the print queue above, and when every
            # copy it still wanted came out, it isn't printed again.
            if not _remaining(job):
                job.update(state="printed", done_at=now, held="", held_since=None,
                           words="Its helper said it printed after you asked to print it again, so it wasn't "
                                 "printed again.")
                _save_jobs()
                _log(f"🖨️ Label printer “{pname}” printed {_count_labels(job['labels'])}: "
                     f"{state.esc(_names(job['labels']))}. Its helper said so after you pressed Send the job "
                     f"again, so they aren't printed again.", "SUCCESS", "00ff00")
                return public(job), removed
        elif job["state"] == "waiting" and attempt > 0 and printed is True:
            # A person pressed Print again on the job FCC was unsure of, and its helper's
            # report of that same try comes now (its PC asleep past TAKEN_TIMEOUT_S, say):
            # they did print, so they aren't printed again (the review of Group 70b: the
            # report was refused, and the helper's next ask printed them a second time).
            removed, left = _take_rest(job)
            job.update(state="printed", done_at=now, held="", held_since=None,
                       words="Its helper said it printed after you asked to print it again, so it wasn't "
                             "printed again.")
            _save_jobs()
            _log(f"🖨️ Label printer “{pname}” printed {_count_labels(job['labels'])}: "
                 f"{state.esc(_names(job['labels']))}. Its helper said so after you pressed Send the job again, "
                 f"so they aren't printed again.{_left_words(left)}", "SUCCESS", "00ff00")
            return public(job), removed
        if job["state"] not in ("taken", "unsure"):
            if follows:
                _say_late(job, newly)
                _save_jobs()
            raise Refused("not_taken", f"That job is {job['state']} already, so FCC changed nothing.", 409)
        if follows:
            return _end_follows(job, printed, words, stopped, now, removed)
        asked = job.get("cancel_asked")
        if printed is True:
            removed, left = _take_rest(job)
            job.update(state="printed", done_at=now, words="Printed before your Cancel reached its helper." if asked else "",
                       held="", held_since=None)
            _save_jobs()
            _log(f"🖨️ Label printer “{pname}” printed {_count_labels(job['labels'])}: "
                 f"{state.esc(_names(job['labels']))}{' (before your Cancel reached its helper)' if asked else ''}."
                 f"{_left_words(left)}", "SUCCESS", "00ff00")
            return public(job), removed
        if printed is False and asked:
            held_then = job.get("cancel_held") or not job.get("way")
            job.update(state="cancelled", done_at=now, held="", held_since=None,
                       words="Cancelled while Windows was holding it: it didn't print." if held_then
                       else "Cancelled before Windows printed it.")
            _save_jobs()
            _log(f"🖨️ Print job for label printer “{pname}” cancelled ({_count_labels(job['labels'])}: "
                 f"{state.esc(_names(job['labels']))}): its helper cancelled it in Windows' print queue before it "
                 f"printed, and they are still in the print queue.")
            return public(job), []
        if printed is None:
            why = _clean_words(words) or "Its helper couldn't tell whether they printed."
            if why[-1] not in ".!?":
                why += "."
            job.update(state="unsure", words=why, held="", held_since=None)
            _save_jobs()
            _log(f"⚠️ Label printer “{pname}” may have printed {_count_labels(job['labels'])} "
                 f"({state.esc(_names(job['labels']))}): {state.esc(why)} FCC won't send them again by "
                 f"itself: in the print queue, say whether they printed.", "WARNING", "ffaa00")
            return public(job), []
        why = _clean_words(words) or "Its helper didn't say why."
        if why[-1] not in ".!?":
            why += "."              # the helper's words end a sentence in the log line
        job.update(state="failed", done_at=now, words=why, held="", held_since=None)
        _save_jobs()
        _log(f"⚠️ Label printer “{pname}” couldn't print {_count_labels(job['labels'])} "
             f"({state.esc(_names(job['labels']))}): {state.esc(why)} They are still in the print queue.",
             "WARNING", "ffaa00")
        return public(job), []


def cancel(jid, take_off=False):
    """A person cancels a job that is waiting, or one FCC is unsure of (they say it
    didn't print), or one its helper says Windows is holding: that one stays taken, with
    `cancel_asked`, until its helper's next word hears it, cancels it in Windows' print
    queue and reports how it ended. Its labels stay in the print queue.

    Group 70b.7: a job printing through Windows can be cancelled the same way (Windows has
    probably sent its labels to the printer already, so they may print: FCC then asks). A job
    printing one copy at a time stops once its printer has printed the labels it already has
    (the one printing and the one its helper was sent after it: _stoppable): its helper's next
    word hears it and closes the job; the labels it doesn't print stay in the print queue, or,
    with `take_off`, leave it now (the copies under way stay: they may print). One printing
    its last label has nothing left to stop. One taken by an older helper that sends the
    printer's own commands can't be stopped part-way."""
    with _LOCK:
        _ready("jobs")
        _sweep()
        job = _job_or_refuse(jid)
        pname = state.esc(job["printer_name"])
        if job["state"] == "taken":
            way = job.get("way") or ""
            if job.get("cancel_asked"):
                return public(job)
            if job.get("held"):
                job.update(cancel_asked=_now(), cancel_held=True, words=CANCEL_ASKED_WORDS)
                _save_jobs()
                _log(f"🖨️ You cancelled the print job for label printer “{pname}” "
                     f"({_count_labels(job['labels'])}: {state.esc(_names(job['labels']))}), which Windows was "
                     f"holding: its helper cancels it in Windows' print queue, and they stay in the print queue.")
                return public(job)
            if way == "commands" and (job.get("helper") or 0) >= HELPER_PROTOCOL:
                if not job.get("plan"):
                    raise Refused("not_yet", "That job is being handed to its printer now: press Cancel again "
                                  "in a moment.", 409)
                if not _stoppable(job):
                    raise Refused("last_label", "That job is printing its last label, so there is nothing left "
                                  "to stop.", 409)
                has = [d for d in _done_copies(job) if d["finishing"]]
                n_has = sum(d["finishing"] for d in has)
                has_words = ("the labels it already has" if not n_has
                             else "the label it already has" if n_has == 1
                             else f"the {n_has} labels it already has")
                if has:
                    has_words += f" ({state.esc(_join([_copies_of(d['key'], d['copies'], d['finishing']) for d in has]))})"
                took = {}
                if take_off:
                    _follow_queue(job)
                    took = _take_off_rest(job)[0]
                job["cancel_take_off"] = bool(take_off)
                job.update(cancel_asked=_now(), cancel_held=False)
                job["words"] = _cancel_words(job)
                _save_jobs()
                of = {d["key"]: d["copies"] for d in _done_copies(job)}
                took_words = (f" You took {state.esc(_join([_copies_of(k, of.get(k, n), n) for k, n in took.items()]))} "
                              f"off the print queue." if took else
                              " You took the labels it doesn't print off the print queue." if take_off else
                              " The labels it doesn't print stay in the print queue.")
                _log(f"🖨️ You cancelled the print job for label printer “{pname}” ({_count_labels(job['labels'])}: "
                     f"{state.esc(_names(job['labels']))}) while it printed: it stops once the printer has printed "
                     f"{has_words}.{took_words}")
                return public(job)
            if way == "driver":
                job.update(cancel_asked=_now(), cancel_held=False)
                job["words"] = _cancel_words(job)
                _save_jobs()
                _log(f"🖨️ You cancelled the print job for label printer “{pname}” ({_count_labels(job['labels'])}: "
                     f"{state.esc(_names(job['labels']))}) while Windows printed it: its helper cancels it in "
                     f"Windows' print queue. Labels Windows sent the printer already may print all the same: "
                     f"FCC then asks you whether they printed.")
                return public(job)
            if way == "commands":
                raise Refused("not_cancellable", "That job is with an older label helper, which can't stop a job "
                              "part-way: update the label helper on the PC the printer is plugged into to stop a "
                              "job while it prints.", 409)
        if job["state"] not in ("waiting", "unsure"):
            raise Refused("not_cancellable", _cant_words(job, "cancelled"), 409)
        was = job["state"]
        words = "Cancelled before it printed." if was == "waiting" else "Cancelled: you said it didn't print."
        if was == "unsure" and _follows(job):
            # A copy whose every picture is out printed, whatever the person says of the ones
            # FCC couldn't confirm: it leaves the print queue first, once (its clear's save may
            # have been refused at a word). A save the disk refuses changes nothing (503).
            _clear_out(job, strict=True)
            if job.get("cancel_take_off"):
                # The copies under way stay: the person says they didn't print, and the take-off
                # was for the labels the stop wouldn't print (the check of the review of Group
                # 70b.7: the one handed next left the queue unsaid, the one printing stayed).
                _take_off_rest(job)
            tally = _done_copies(job)
            done, total = _tally_counts(tally)
            which = _unsure_which(job, done) or "it"
            head = (f"Cancelled after {done} of its {total} labels printed. You said {which} didn't print"
                    if done else f"Cancelled. You said {which} didn't print")
            parts = _not_printed(job, tally)
            words = head + (": " + "; ".join(parts) if parts else "") + "."
        job.update(state="cancelled", done_at=_now(), held="", held_since=None, words=words)
        _save_jobs()
        _log(f"🖨️ Print job for label printer “{pname}” cancelled ({_count_labels(job['labels'])}: "
             f"{state.esc(_names(job['labels']))}); they are still in the print queue."
             if not (was == "unsure" and _follows(job)) else
             f"🖨️ Print job for label printer “{pname}” ({_count_labels(job['labels'])}: {state.esc(_names(job['labels']))}): "
             f"{state.esc(words)}")
        return public(job)


def mark_printed(jid):
    """A person says a job FCC is unsure of did print: its labels leave the print queue.
    Group 70b.7: for a job its helper printed one copy at a time, that is every label FCC
    couldn't confirm (_uncertain: the one printing and the one its helper sent after it, or
    was handed to print next when it never said: its words named them all), each copy
    leaving the print queue once every picture of it is out, and the copies its helper was
    never sent stay. A job file the disk refuses is Refused (503 store_busy), nothing
    changed. Answers (job, keys taken off the queue)."""
    with _LOCK:
        _ready("jobs")
        _sweep()
        job = _job_or_refuse(jid)
        if job["state"] != "unsure":
            raise Refused("not_unsure", _cant_words(job, "marked printed"), 409)
        pname = state.esc(job["printer_name"])
        if _follows(job):
            unsure = _uncertain(job)
            which = _unsure_which(job, _tally_counts(_done_copies(job))[0])
            was = (list(job["out"]), job.get("flight"))
            if unsure:
                job["out"] = sorted(set(job["out"]) | set(unsure))
                if job.get("flight") in unsure:
                    job["flight"] = None
            try:
                removed, _left, newly = _clear_out(job, strict=True)
            except Refused:
                job["out"], job["flight"] = was
                raise
            removed = list(removed)
            if job.get("cancel_take_off"):
                removed += _take_off_rest(job, handed=False)[1]
            tally = _done_copies(job)
            counts = {}
            for key, _c in newly:
                counts[key] = counts.get(key, 0) + 1
            words = (f"You said {which} printed" if which
                     else "You said it printed, and FCC had no label of it left to confirm")
            if counts:
                words += f": {_names([_item_of(k, n) for k, n in counts.items()])} left the print queue"
            words += "."
            staying = _stays_names(tally)
            if staying:
                words += f" The rest weren't sent and stay in the print queue: {staying}."
            for held in _held_set_words(job):
                # A set it printed part of stays whole (Derek's answer 5), the labels just
                # confirmed included (the review of the 70 series: unsaid, they printed again).
                words += f" {_sentence(held)}"
            job.update(state="printed", done_at=_now(), words=words, held="", held_since=None)
            _save_jobs()
            _log(f"🖨️ Label printer “{pname}” ({_count_labels(job['labels'])}: {state.esc(_names(job['labels']))}): "
                 f"{state.esc(words)}", "SUCCESS", "00ff00")
            return public(job), removed
        removed, left = _take_rest(job)
        job.update(state="printed", done_at=_now(), words="You said it printed.", held="", held_since=None)
        _save_jobs()
        _log(f"🖨️ You said label printer “{pname}” printed "
             f"{_count_labels(job['labels'])}: {state.esc(_names(job['labels']))}.{_left_words(left)}",
             "SUCCESS", "00ff00")
        return public(job), removed


def again(jid):
    """A person prints a job again (one that failed, was cancelled, or FCC is unsure
    of): it waits for its printer once more, with only the labels the print queue still
    holds and no other open job holds. Its try's record stays (Group 70b.7): a late word or
    report of that try still finds what it cleared, and the next take starts afresh, its
    copies what the queue holds then."""
    with _LOCK:
        _ready("printers", "jobs")
        _sweep()
        job = _job_or_refuse(jid)
        if job["state"] not in ("failed", "cancelled", "unsure"):
            raise Refused("not_again", _cant_words(job, "printed again"), 409)
        _printer_or_refuse(job["printer"], "its labels are still in the print queue: pick another printer at "
                                           "the top of 🛒 Queue and print them from there.")
        if not print_queue_store.readable():
            raise Refused("queue_unread", QUEUE_UNREAD_AGAIN_WORDS, 503)
        # A copy whose every picture is out printed: it leaves the print queue now, once, and
        # isn't printed again (the check of the review of Group 70b.7: a word whose save the
        # disk refused left it queued). A save the disk refuses changes nothing (503).
        _clear_out(job, strict=True)
        counts = _queue_counts()
        busy = _busy_keys(but=job["id"])
        kept = [i for i in job["labels"] if _still_queued(i, counts) and _key(i) not in busy
                and (label_sets.entry_of(_key(i)) or _key(i)) not in busy]
        if not kept:
            raise Refused("nothing_left", "None of its labels are in the print queue now, or another print "
                          "job has them, so there is nothing to print again.", 409)
        job.update(labels=kept, state="waiting", made_at=_now(), taken_at=None, heard_at=None,
                   progress=None, done_at=None, words="", held="", held_since=None, cancel_asked=None)
        _save_jobs()
        _log(f"🖨️ Printing {_count_labels(kept)} again on label printer “{state.esc(job['printer_name'])}”: "
             f"{state.esc(_names(kept))}.")
        return public(job)


def _held_sets(job):
    """[(entry key, copies)] of the location sets this try printed part of and keeps whole in
    the print queue (Group 70c, Derek's answer 5: a stop inside a set keeps all of it, so its
    labels that came out are held, never cleared), in the order they print."""
    held = {}
    for r in _rows(job):
        entry = label_sets.entry_of(r["key"])
        if entry and r["done"] and not (r["cleared"] or r["taken"]):
            held[entry] = held.get(entry, 0) + 1
    return list(held.items())


def _held_set_words(job):
    """The sentence pieces for the location sets this try printed part of and keeps whole in
    the print queue (Derek's answer 5); a set split across print jobs stays as this job found
    it, each of its jobs taking its own labels off as they print (the review of the 70 series:
    it said "as it was" though an earlier job's labels had left it). Raw text."""
    out = []
    split = set(job.get("split_sets") or [])
    for entry, n in _held_sets(job):
        came = f"the {'1 label' if n == 1 else f'{n} labels'} of it that came out included"
        if entry in split:
            out.append(f"{_key_name(entry)} stays in the print queue as this print job found it, "
                       f"{came} (it was split across print jobs, each taking its own labels off as they print)")
        else:
            out.append(f"{_key_name(entry)} stays in the print queue as it was, {came}")
    return out


def holds_whole(key):
    """Whether an open print job holds the location `key` names as one label: a place queued
    from an older page (no mode) prints that way, its own label and its slots' labels at its
    copies. A count changed on one of its labels turns it into a set (label_sets._with_mode),
    which that job can't follow: its copies were lost from the queue (the review of the 70
    series' red), so such a change waits for the job (routes_state_pulse)."""
    key = str(key)
    with _LOCK:
        return any(j["state"] in OPEN_STATES and any(_key(i) == key for i in j["labels"]) for j in _JOBS)


def _left_words(left):
    """" #57 stays in the print queue for 1 more copy, added while it printed.": the
    labels whose copies were raised while their job held them (take_printed's `left`),
    as the end of a log line. Raw label words, escaped here."""
    if not left:
        return ""
    parts = []
    for key, n in sorted(left.items()):
        kind, _, rid = key.partition(":")
        name = _label_word({"type": kind, "id": rid})
        parts.append(f"{name} ({'1 more copy' if n == 1 else f'{n} more copies'})")
    stays = "stays" if len(parts) == 1 else "stay"
    return (f" {state.esc(', '.join(parts))} {stays} in the print queue: "
            f"{'its copies were' if len(parts) == 1 else 'their copies were'} raised while it printed.")


def printing_copies(key):
    """How many copies of the label `key` names an open job will still print (printing_info's
    `printing`), 0 for none: the queue's answer to a copy added then, so the page can say the
    job prints those and the rest wait."""
    return printing_info(key)["printing"]


def reserve_for_send(keys):
    """📄 Send asks for the labels it means to write (queue keys): a label a job's
    helper has taken, or one FCC is unsure of, is the job's, and is left out (the review
    of Group 70b: a Send while the helper printed wrote it too, and P-touch printed it a
    second time); the rest are the send's until release_send, and a helper's take
    leaves them out meanwhile, as it does a label sent before it took the job. Answers
    (the send's keys, the keys a job holds)."""
    with _LOCK:
        _ready("jobs")
        _sweep()
        held = set()
        for j in _JOBS:
            if j["state"] in ("taken", "unsure"):
                for i in j["labels"]:
                    held.add(_key(i))
                    entry = label_sets.entry_of(_key(i))
                    if entry:
                        held.add(entry)      # a location's set a job prints part of is the job's
        mine, theirs = [], []
        for k in keys:
            k = str(k)
            if k in held:
                theirs.append(k)
            else:
                mine.append(k)
                _SENDING[k] = _SENDING.get(k, 0) + 1
        return mine, theirs


def release_send(keys):
    """A 📄 Send has ended: the labels it held are no longer the send's."""
    with _LOCK:
        for k in keys:
            k = str(k)
            n = _SENDING.get(k, 0) - 1
            if n > 0:
                _SENDING[k] = n
            else:
                _SENDING.pop(k, None)


def _cant_words(job, verb):
    said = {"waiting": "is waiting for its printer", "taken": "is with its printer now",
            "printed": "has printed", "failed": "failed", "cancelled": "was cancelled",
            "unsure": "may have printed"}.get(job["state"], job["state"])
    return f"That job {said}, so it can't be {verb}."


load()
