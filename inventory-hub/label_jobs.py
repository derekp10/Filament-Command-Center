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
queue still holds and that no open job holds yet, one job per label size (spool and
filament labels; location labels), for the printer the page's browser picked. A job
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

A print marks no label printed in Spoolman (D3): a scan of the new label still does.

A store FCC can't read is never read as empty and written over (print_queue_store's
rule): it reads as empty while it stays unreadable, said once in the Activity Log, and
the next change sets the file aside (renamed .unreadable-<time>). A write that fails is
one WARNING in hub.log. FCC_DATA_DIR (Group 45.9, set only by a host test run) puts
both files in that run's own folder. They are read once, at import.

Python 3.11 runtime (dev's image since Group 70b, and prod's stock python:3.11-slim).
"""
from __future__ import annotations

import json
import os
import secrets
import threading
import time

import atomic_store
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
KEEP_FINISHED = 50      # finished jobs kept for the page's list
MAX_PRINTERS = 20
MAX_NAME = 40
MAX_WORDS = 500
MAX_LABELS_PER_JOB = 200
MAX_PICTURES = 100000   # more pictures than a job can print (a place's slots, every copy): a bound for what a helper says
MAX_KEYS = 2000
STATES = ("waiting", "taken", "printed", "failed", "cancelled", "unsure")
OPEN_STATES = ("waiting", "taken", "unsure")
# The label sizes: spool and filament (swatch) labels are 48.5 mm; location labels
# (a slot's too) are 60.4 mm. One job holds one size.
_KIND_OF_TYPE = {"spool": "spool", "filament": "spool", "location": "location"}
KINDS = ("spool", "location")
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
    return {"id": pid, "name": " ".join(name.split())[:MAX_NAME], "token": token,
            "made_at": _num(raw.get("made_at")), "token_at": _num(raw.get("token_at"))}


def _kind_of(item):
    return _KIND_OF_TYPE.get(item.get("type") or "spool", "spool")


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
        clean = print_queue_store._clean(item)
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
    return {
        "id": jid, "printer": pid,
        "printer_name": str(raw.get("printer_name") or "")[:MAX_NAME],
        "kind": kind if kind in KINDS else _kind_of(labels[0]),
        "look": look if look in LOOKS else "r",
        "labels": labels, "state": st, "attempt": attempt,
        "made_at": _num(raw.get("made_at")), "taken_at": _num(raw.get("taken_at")),
        "heard_at": _num(raw.get("heard_at")), "progress": _clean_progress(raw.get("progress")),
        "done_at": _num(raw.get("done_at")),
        "words": str(raw.get("words") or "")[:MAX_WORDS],
        "held": _clean_words(raw.get("held")), "held_since": _num(raw.get("held_since")),
        "cancel_asked": _num(raw.get("cancel_asked")),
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


def _count(n):
    return "1 label" if n == 1 else f"{n} labels"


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
    """The label printers, in the order they were added: {id, name, made_at, seen_at,
    helper_says} (seen_at: when its helper last asked, since FCC started, None if it
    hasn't; helper_says: why its helper last said the printer isn't ready, '' when it
    is), and each token when asked for (Settings shows it with a copy button)."""
    with _LOCK:
        _ready("printers")
        out = []
        for p in _PRINTERS:
            d = {"id": p["id"], "name": p["name"], "made_at": p["made_at"], "seen_at": _SEEN.get(p["id"]),
                 "helper_says": _HELPER_SAYS.get(p["id"], "")}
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
        printer = {"id": pid, "name": name, "token": _new_token(), "made_at": now, "token_at": now}
        _PRINTERS.append(printer)
        saved = _save_printers()
        _log(f"🖨️ Label printer “{state.esc(name)}” added. Its helper needs its token, from Settings.")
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
        p["token"] = _new_token()
        p["token_at"] = _now()
        _SEEN.pop(p["id"], None)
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
    """A job as the page and the helper read it. `progress` ({printed, of}, or None) is
    how far its helper last said it had got, while it prints it. `held` is why its helper
    last said Windows is holding it ('' when it isn't), since `held_since`; `cancel_asked`
    is when a person cancelled it while Windows held it (its helper cancels it there)."""
    out = {k: job.get(k) for k in ("id", "printer", "printer_name", "kind", "look", "state", "attempt",
                                   "made_at", "taken_at", "heard_at", "done_at", "words",
                                   "held_since", "cancel_asked")}
    out["held"] = job.get("held") or ""
    out["progress"] = dict(job["progress"]) if job.get("progress") else None
    out["labels"] = [dict(i) for i in job["labels"]]
    return out


def _busy_keys(but=None):
    """The labels some open job holds: key -> job."""
    busy = {}
    for j in _JOBS:
        if j["id"] != but and j["state"] in OPEN_STATES:
            for item in j["labels"]:
                busy[_key(item)] = j
    return busy


def _sweep():
    """A job its helper took, and hasn't said anything of for TAKEN_TIMEOUT_S (no report,
    and no word of how far it has got), becomes unsure, said once in the Activity Log. One
    a person cancelled while Windows held it says that Windows' print queue may still hold
    it. Called under _LOCK by every read and change."""
    now = _now()
    changed = []
    for j in _JOBS:
        last = j.get("heard_at") or j["taken_at"]
        if j["state"] == "taken" and last is not None and now - last > TAKEN_TIMEOUT_S:
            mins = TAKEN_TIMEOUT_S // 60
            words = (f"You cancelled it while Windows was holding it, and its helper hasn't said within {mins} "
                     f"minutes whether it did: Windows' print queue may still hold it, so check there."
                     if j.get("cancel_asked") else
                     f"Its helper took it and hasn't said within {mins} minutes whether it printed.")
            j.update(state="unsure", held="", held_since=None, words=words)
            changed.append(j)
    if changed:
        _save_jobs()
        for j in changed:
            if j.get("cancel_asked"):
                _log(f"⚠️ You cancelled {_count_labels(j['labels'])} ({state.esc(_names(j['labels']))}) that "
                     f"Windows was holding for label printer “{state.esc(j['printer_name'])}”, and its helper "
                     f"hasn't said within {TAKEN_TIMEOUT_S // 60} minutes whether it cancelled them. Windows' "
                     f"print queue may still hold them: check there, then say in the print queue whether they "
                     f"printed.", "WARNING", "ffaa00")
                continue
            _log(f"⚠️ Label printer “{state.esc(j['printer_name'])}” took {_count_labels(j['labels'])} "
                 f"({state.esc(_names(j['labels']))}) and hasn't said within {TAKEN_TIMEOUT_S // 60} minutes "
                 f"whether they printed. FCC won't send them again by itself: in the print queue, say "
                 f"whether they printed.", "WARNING", "ffaa00")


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


def make_jobs(printer_id, keys, look="r"):
    """Make print jobs of the queued labels these keys name, for one printer: one job
    per label size, in the order the keys came, each to print in `look` (the look its
    preview showed: label_render's 'r' or 'copy'). A key FCC's queue doesn't hold, or
    that an open job holds already, is left out and named. Answers (jobs, not_queued,
    in_job)."""
    if look not in LOOKS:
        raise Refused("bad_look", "FCC has no such label look.")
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
        wanted, not_queued, in_job, seen = [], [], [], set()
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
            else:
                wanted.append(queued[k])
        groups = {}
        for item in wanted:
            groups.setdefault(_kind_of(item), []).append(item)
        made = []
        now = _now()
        ids = {j["id"] for j in _JOBS}
        for kind in KINDS:
            labels = list(groups.get(kind) or [])
            while labels:
                # A job prints MAX_LABELS_PER_JOB labels at most, each label's copies
                # counted (Group 70b.6).
                chunk, total = [], 0
                while labels and (not chunk or total + print_queue_store.copies_of(labels[0]) <= MAX_LABELS_PER_JOB):
                    total += print_queue_store.copies_of(labels[0])
                    chunk.append(labels.pop(0))
                jid = "lj-" + secrets.token_hex(5)
                while jid in ids:
                    jid = "lj-" + secrets.token_hex(5)
                ids.add(jid)
                job = {"id": jid, "printer": p["id"], "printer_name": p["name"], "kind": kind,
                       "look": look, "labels": [dict(i) for i in chunk], "state": "waiting", "attempt": 0,
                       "made_at": now, "taken_at": None, "heard_at": None, "progress": None,
                       "done_at": None, "words": "", "held": "", "held_since": None, "cancel_asked": None}
                _JOBS.append(job)
                made.append(job)
        if made:
            _save_jobs()
            for job in made:
                _log(f"🖨️ {_count_labels(job['labels'])} sent to the label printer “{state.esc(p['name'])}”: "
                     f"{state.esc(_names(job['labels']))}.")
        return [public(j) for j in made], not_queued, in_job


def take_next(printer):
    """The helper of this printer asks for work: the oldest waiting job for it, now
    taken (its attempt counted), or None. A label taken off the print queue since the
    job was made (sent to P-touch, or removed) is left out of it; a job left with no
    label is cancelled, and the next one is taken."""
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
            job = min(waiting, key=lambda j: j["made_at"] or 0)
            queued = print_queue_store.keys()
            # A label a 📄 Send is writing now is the send's (it takes it off the queue
            # once its file is written), as a label sent before the take always was.
            kept = [i for i in job["labels"] if _key(i) in queued and _key(i) not in _SENDING]
            if not kept:
                job.update(state="cancelled", done_at=now,
                           words="None of its labels were in the print queue any more when its printer "
                                 "asked for it.")
                _save_jobs()
                continue
            job["labels"] = kept
            job.update(state="taken", attempt=job["attempt"] + 1, taken_at=now, heard_at=None,
                       progress=None, words="", held="", held_since=None, cancel_asked=None)
            _save_jobs()
            return public(job)


def hello(printer, says=""):
    """The helper of this printer says it is there, without taking a job: `says` is why
    its printer isn't ready ("it is off or unplugged"), '' when it is. Answers how many
    jobs wait for it."""
    with _LOCK:
        _ready("jobs")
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
        print_queue_store.remove([_key(i) for i in out])
        whys = sorted({why for _k, why in gone})
        if not job["labels"]:
            job.update(state="cancelled", done_at=_now(),
                       words="None of its labels' records are there any more: " + "; ".join(whys) + ".")
        _save_jobs()
        _log(f"🗑️ {_count(len(out))} taken off the print queue, as {'its record is' if len(out) == 1 else 'their records are'} "
             f"no longer there: {state.esc(_names(out))} ({state.esc('; '.join(whys))}).", "WARNING", "ffaa00")
        return public(job)


def progress(printer, jid, attempt, printed, of=None, held=None):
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
    queue and reports how it ended."""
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
        if job["state"] not in ("taken", "unsure"):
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
            words = CANCEL_ASKED_WORDS if job.get("cancel_asked") else ""
        else:
            words = job["words"]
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
        return public(job)


def report(printer, jid, attempt, printed, words=""):
    """The helper says how its job went. Printed: its labels leave the print queue
    (those still in it). Failed: they stay, with the helper's words. None (Group 70b.5:
    the helper can't tell, as when the printer took the job and never said it printed):
    unsure at once, as a job taken and never reported becomes, and its labels stay in the
    print queue until a person says. A report of another printer's job, of an earlier
    try, or of a job no longer taken changes nothing. Answers (job, keys taken off the
    queue)."""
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
        if job["state"] == "waiting" and attempt > 0 and printed is True:
            # A person pressed Print again on the job FCC was unsure of, and its helper's
            # report of that same try comes now (its PC asleep past TAKEN_TIMEOUT_S, say):
            # they did print, so they aren't printed again (the review of Group 70b: the
            # report was refused, and the helper's next ask printed them a second time).
            removed, left = print_queue_store.take_printed(job["labels"])
            job.update(state="printed", done_at=now, held="", held_since=None,
                       words="Its helper said it printed after you asked to print it again, so it wasn't "
                             "printed again.")
            _save_jobs()
            _log(f"🖨️ Label printer “{pname}” printed {_count_labels(job['labels'])}: "
                 f"{state.esc(_names(job['labels']))}. Its helper said so after you pressed Print again, so they "
                 f"aren't printed again.{_left_words(left)}", "SUCCESS", "00ff00")
            return public(job), removed
        if job["state"] not in ("taken", "unsure"):
            raise Refused("not_taken", f"That job is {job['state']} already, so FCC changed nothing.", 409)
        asked = job.get("cancel_asked")
        if printed is True:
            removed, left = print_queue_store.take_printed(job["labels"])
            job.update(state="printed", done_at=now, words="Printed before your Cancel reached its helper." if asked else "",
                       held="", held_since=None)
            _save_jobs()
            _log(f"🖨️ Label printer “{pname}” printed {_count_labels(job['labels'])}: "
                 f"{state.esc(_names(job['labels']))}{' (before your Cancel reached its helper)' if asked else ''}."
                 f"{_left_words(left)}", "SUCCESS", "00ff00")
            return public(job), removed
        if printed is False and asked:
            job.update(state="cancelled", done_at=now, held="", held_since=None,
                       words="Cancelled while Windows was holding it: it didn't print.")
            _save_jobs()
            _log(f"🖨️ Print job for “{pname}” cancelled ({_count_labels(job['labels'])}: "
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


def cancel(jid):
    """A person cancels a job that is waiting, or one FCC is unsure of (they say it
    didn't print), or one its helper says Windows is holding: that one stays taken, with
    `cancel_asked`, until its helper's next word hears it, cancels it in Windows' print
    queue and reports how it ended. Its labels stay in the print queue."""
    with _LOCK:
        _ready("jobs")
        _sweep()
        job = _job_or_refuse(jid)
        if job["state"] == "taken" and job.get("held"):
            if not job.get("cancel_asked"):
                job.update(cancel_asked=_now(), words=CANCEL_ASKED_WORDS)
                _save_jobs()
                _log(f"🖨️ You cancelled the print job for “{state.esc(job['printer_name'])}” "
                     f"({_count_labels(job['labels'])}: {state.esc(_names(job['labels']))}), which Windows was "
                     f"holding: its helper cancels it in Windows' print queue, and they stay in the print queue.")
            return public(job)
        if job["state"] not in ("waiting", "unsure"):
            raise Refused("not_cancellable", _cant_words(job, "cancelled"), 409)
        was = job["state"]
        job.update(state="cancelled", done_at=_now(), held="", held_since=None,
                   words="Cancelled before it printed." if was == "waiting" else "Cancelled: you said it didn't print.")
        _save_jobs()
        _log(f"🖨️ Print job for “{state.esc(job['printer_name'])}” cancelled ({_count_labels(job['labels'])}: "
             f"{state.esc(_names(job['labels']))}); they are still in the print queue.")
        return public(job)


def mark_printed(jid):
    """A person says a job FCC is unsure of did print: its labels leave the print queue.
    Answers (job, keys taken off the queue)."""
    with _LOCK:
        _ready("jobs")
        _sweep()
        job = _job_or_refuse(jid)
        if job["state"] != "unsure":
            raise Refused("not_unsure", _cant_words(job, "marked printed"), 409)
        removed, left = print_queue_store.take_printed(job["labels"])
        job.update(state="printed", done_at=_now(), words="You said it printed.", held="", held_since=None)
        _save_jobs()
        _log(f"🖨️ You said label printer “{state.esc(job['printer_name'])}” printed "
             f"{_count_labels(job['labels'])}: {state.esc(_names(job['labels']))}.{_left_words(left)}",
             "SUCCESS", "00ff00")
        return public(job), removed


def again(jid):
    """A person prints a job again (one that failed, was cancelled, or FCC is unsure
    of): it waits for its printer once more, with only the labels the print queue still
    holds and no other open job holds."""
    with _LOCK:
        _ready("printers", "jobs")
        _sweep()
        job = _job_or_refuse(jid)
        if job["state"] not in ("failed", "cancelled", "unsure"):
            raise Refused("not_again", _cant_words(job, "printed again"), 409)
        _printer_or_refuse(job["printer"], "its labels are still in the print queue: print them from "
                                           "🖨️ Print labels… on another printer.")
        queued = print_queue_store.keys()
        busy = _busy_keys(but=job["id"])
        kept = [i for i in job["labels"] if _key(i) in queued and _key(i) not in busy and _key(i) not in _SENDING]
        if not kept:
            raise Refused("nothing_left", "None of its labels are in the print queue now, or another print "
                          "job has them, so there is nothing to print again.", 409)
        job.update(labels=kept, state="waiting", made_at=_now(), taken_at=None, heard_at=None,
                   progress=None, done_at=None, words="", held="", held_since=None, cancel_asked=None)
        _save_jobs()
        _log(f"🖨️ Printing {_count_labels(kept)} again on “{state.esc(job['printer_name'])}”: "
             f"{state.esc(_names(kept))}.")
        return public(job)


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
    """How many copies of the label `key` names an open job holds (waiting, with its
    printer, or one FCC is unsure of), 0 for none: the queue's answer to a copy added
    then, so the page can say the job prints those and the rest wait."""
    with _LOCK:
        for j in _JOBS:
            if j["state"] in OPEN_STATES:
                for item in j["labels"]:
                    if _key(item) == str(key):
                        return print_queue_store.copies_of(item)
    return 0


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
        held = {_key(i) for j in _JOBS if j["state"] in ("taken", "unsure") for i in j["labels"]}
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
