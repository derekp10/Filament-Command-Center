"""When FCC itself last weighed each spool, and what FCC itself charged to it
(Group 64, Decision 1; Derek, 2026-11-20).

FCC charges a print by adding its grams to the spool's used weight as Spoolman has
it at the charge. A spool weighed after the print ended already counts the print's
filament, so charging it then counts the print twice; on the INDX the download
before the charge takes 20 to 33 minutes, and a print whose file waits behind the
printer's screen can wait for hours. The print-end read keeps each head spool's used
weight (print_deduct._capture_print_heads' `used`); when that weight has changed by
the charge, this store says whether FCC weighed the spool after the print ended, and
when and on which screen. Derek's rule: "0 Should be the default if we can tell the
order of things, and a value if we aren't sure but both should be heavily noted in
the UI". Only FCC's own weighings are stamped (the weigh screens' saves through
/api/spool/update, Edit Spool's weight fields); a weight typed in Spoolman's own
page has no stamp, so FCC can't tell its order.

It also keeps each charge FCC lands (Group 64 review, S1). A print charged after
another print's end read (the earlier print's file waited behind the printer's
screen, its download ran long, or its card was applied meanwhile) changed the
spool's used weight by FCC's own hand, which is no weighing: print_deduct takes
those grams off the change before it holds a print.

And each other change FCC makes to a spool's used weight that is no weighing (Group
66.10): a Prusament total corrected keeping the spool's grams left moves its used weight
by the total's change, which can be down, so note_own_change takes either sign. It is
kept apart from the charges (its entry's third item, "own"; Group 66.10 review, A6):
charged_after counts both, as Decision 1 needs, and the words name each.

A stamp says what kind of save made it (Group 66.10 review, A1): `scale` is True for a
scale reading of the grams left (a Gross or Net reading whose empty weight wasn't
skipped), False for a figure typed in (Set Used, a reading saved with its empty weight
skipped), absent when the save didn't say (a stamp from before); `left` is the grams left
the save left on the record (left_of); `read` is what the scale read, kept only when it is
more than `left`: the spool's total capped the reading, so its record could only say it was
full (the check of the review's fixes, its round 3). A Prusament total correction starts on
keeping the grams left only for a scale reading whose grams left still stand, less what FCC
charged since, and that its total didn't cap (routes_scan._pm_keep_basis). Decision 1 reads
every stamp as before.

{"weighed": {sid: {"at": epoch seconds, "how": the screen's words, "scale"?: bool,
 "left"?: grams, "read"?: grams}}, "charged": {sid: [[epoch seconds, grams] or [epoch
 seconds, grams, "own"], ...]}}: the latest weighing per spool and every charge or own change. A charge
older than _KEEP_S is dropped at each write, unless it came after its spool's last weighing;
a weighing is kept for good (Group 66.10: FCC's last weighing of a spool says its grams left
came from a scale, however long ago, so a Prusament total correction keeps them by default,
and it needs every charge since to tell they still stand: the check of the review's fixes
found a reading read as "moved" once a print charged after it was 14 days old). The file as
this module first wrote it ({sid: stamp}, before it kept charges) is read as weighings.

A store FCC can't read (not JSON, not an object, the disk refusing it) is never read as
empty and written over (Group 66.10 review, A4, archive_takeoff's rule): a reader takes
it as no stamps and no charges (FCC then can't tell, fills in a print's grams, and a
Prusament keep starts on the used grams), said once per reason per process in the
Activity Log; a write sets the file aside first (renamed .unreadable-<time>, a number
after it when that name is taken, one ERROR line) and starts a new record. A write that fails is one WARNING in hub.log and never
fails the weighing or the charge.

FCC_DATA_DIR (Group 45.9, set only by a host test run) puts the file in that run's
own folder; dev's container and prod never set it, and keep this module's data/."""
from __future__ import annotations

import html
import json
import math
import os
import threading
import time

import atomic_store
import state  # type: ignore

_STORE_PATH = (os.path.join(os.environ["FCC_DATA_DIR"], "weigh_stamps.json")
               if os.environ.get("FCC_DATA_DIR")
               else os.path.join(os.path.dirname(__file__), "data", "weigh_stamps.json"))
_LOCK = threading.RLock()
_KEEP_S = 14 * 24 * 3600     # a queued print's charge waits 72 h at most
_OWN = "own"                 # an own change's kind, its entry's third item (a charge has none)
# (store path, reason) a reader has said it couldn't read, once per process.
_UNREADABLE_SAID = set()


class StoreUnreadable(Exception):
    """The store's file is there but can't be read: not JSON, not an object, or the disk
    refusing it. Never read as "no weighings" and written over (Group 66.10 review, A4)."""


def _num(v):
    """A finite number, else None (a bool is no number)."""
    if v is None or isinstance(v, bool):
        return None
    try:
        n = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return n if math.isfinite(n) else None


def _load():
    """The stored dict; {} when nothing has been written yet (no file). Raises
    StoreUnreadable for a file that can't be read."""
    try:
        with open(_STORE_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:   # ValueError: json's decode errors, a bad encoding
        raise StoreUnreadable(str(e) or type(e).__name__) from e
    if not isinstance(data, dict):
        raise StoreUnreadable("it holds no record of weighings")
    return data


def _read():
    """The stored dict for a reader. A store FCC can't read reads as no stamps and no
    charges, said once per reason per process (the print deduct reads it at every
    charge)."""
    try:
        return _load()
    except StoreUnreadable as e:
        why = str(e)
        if (_STORE_PATH, why) not in _UNREADABLE_SAID:
            _UNREADABLE_SAID.add((_STORE_PATH, why))
            try:
                state.add_log_entry(
                    f"⚠️ FCC couldn't read its record of weighings "
                    f"({html.escape(os.path.basename(_STORE_PATH), quote=False)}: {html.escape(why, quote=False)}), "
                    f"so it can't tell when a spool was weighed until it can.", "WARNING", "ffaa00")
            except Exception:
                pass
        return {}


def _load_for_write():
    """The stored dict, to change and save. A file that can't be read is set aside first
    (renamed, never written over: its weighings are a person's to put back) and a new
    record started, said in one ERROR line. Raises StoreUnreadable when it can't even be
    set aside (nothing is written then)."""
    try:
        return _load()
    except StoreUnreadable as e:
        aside = _aside_name()
        try:
            os.replace(_STORE_PATH, aside)
        except OSError as e2:
            raise StoreUnreadable(f"{e}; it couldn't be set aside either ({e2})") from e2
        try:
            state.add_log_entry(
                f"❌ FCC couldn't read its record of weighings ({html.escape(str(e), quote=False)}): it is "
                f"kept as {html.escape(os.path.basename(aside), quote=False)}, and a new record was started. "
                f"Spools weighed before now read as not weighed on FCC.", "ERROR", "ff4444")
        except Exception:
            pass
        return {}


def _aside_name():
    """A name for a store set aside that no file has: two set aside in one second (a disk
    refusing reads while a print end notes a charge per head) kept only the second."""
    base = f"{_STORE_PATH}.unreadable-{int(time.time())}"
    aside, n = base, 1
    while os.path.exists(aside):
        n += 1
        aside = f"{base}-{n}"
    return aside


def _save(data):
    os.makedirs(os.path.dirname(_STORE_PATH), exist_ok=True)
    tmp = _STORE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    atomic_store.replace_with_retry(tmp, _STORE_PATH)


def _split(data):
    """(weighings, charges) of the stored dict. The flat form this module first
    wrote ({sid: stamp}, before it kept charges) is all weighings."""
    if not isinstance(data, dict):
        return {}, {}
    if "weighed" in data or "charged" in data:
        w, c = data.get("weighed"), data.get("charged")
        return (w if isinstance(w, dict) else {}), (c if isinstance(c, dict) else {})
    return data, {}


def _at(stamp):
    try:
        return float(stamp.get("at") or 0) if isinstance(stamp, dict) else 0.0
    except (TypeError, ValueError):
        return 0.0


def _entries_of(entries):
    """[(at, grams, kind)] of one spool's stored charges and own changes, each read
    safely: kind is _OWN for an own change, None for a charge."""
    out = []
    for e in entries if isinstance(entries, list) else []:
        try:
            at, grams = float(e[0]), float(e[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        kind = _OWN if (isinstance(e, (list, tuple)) and len(e) > 2 and e[2] == _OWN) else None
        out.append((at, grams, kind))
    return out


def _stored(at, grams, kind):
    return [at, grams] if kind is None else [at, grams, kind]


def _write(weighed, charged, now):
    """Save the store, dropping each charge older than _KEEP_S unless it came after its
    spool's last weighing. Every weighing stays (Group 66.10): there is one per spool, and
    its age is no reason to forget it; and a Prusament keep reads it less every charge since
    (routes_scan._pm_keep_basis), so those charges stay as long as it does."""
    cutoff = now - _KEEP_S
    kept = {}
    for sid, entries in charged.items():
        stamp = weighed.get(sid)
        floor = min(cutoff, _at(stamp)) if isinstance(stamp, dict) else cutoff
        left = [_stored(at, g, k) for at, g, k in _entries_of(entries) if at >= floor]
        if left:
            kept[sid] = left
    _save({"weighed": dict(weighed), "charged": kept})


_NET_AS_HELD = object()


def left_of(rec, net=_NET_AS_HELD):
    """The grams left on spool record `rec` (Spoolman's answer) by the Prusament
    correction's rule (routes_scan._pm_eff_total): its own total, else its filament's net,
    0 and blank unset, less its used weight. None for no record or no total. `net` stands
    for the filament's net when given (None: it has none): Edit Spool's Save writes the
    filament after the spool, so the spool's answer holds the net from before it."""
    if not isinstance(rec, dict):
        return None
    fil = rec.get('filament') if isinstance(rec.get('filament'), dict) else {}
    fil_net = fil.get('weight') if net is _NET_AS_HELD else net
    total = None
    for v in (rec.get('initial_weight'), fil_net):
        n = _num(v)
        if n is not None and n > 0:
            total = n
            break
    if total is None:
        return None
    return round(total - (_num(rec.get('used_weight')) or 0.0), 4)


# A reading over the grams left by more than this is one the spool's total capped: more than
# the 0.1 g a weight box rounds to.
_CAPPED_BY_G = 0.05


def note(sid, how, at=None, scale=None, left=None, read=None):
    """Stamp spool `sid` as weighed now (or at `at`, epoch seconds) on screen `how`;
    `scale` says whether the save was a scale reading of its grams left (None: it didn't
    say), `left` the grams left the save left on its record, `read` what the scale read
    before the spool's total capped it (kept only when it is more than `left`). Never
    raises: a store FCC can't write is one WARNING line."""
    try:
        sid = str(int(sid))
    except (TypeError, ValueError):
        return
    stamp = {"at": float(time.time() if at is None else at), "how": str(how or "a weigh screen")}
    if scale is not None:
        stamp["scale"] = bool(scale)
    grams = _num(left)
    if grams is not None:
        stamp["left"] = round(grams, 4)
        seen = _num(read)
        if seen is not None and seen > grams + _CAPPED_BY_G:
            stamp["read"] = round(seen, 4)
    try:
        with _LOCK:
            weighed, charged = _split(_load_for_write())
            weighed = dict(weighed)
            weighed[sid] = stamp
            _write(weighed, charged, stamp["at"])
    except Exception as e:
        try:
            state.logger.warning(f"⚖️ couldn't note that spool #{sid} was weighed ({e}).")
        except Exception:
            pass


def note_charge(sid, grams, at=None):
    """Note that FCC charged `grams` to spool `sid` (Group 64 review, S1), at `at`
    (epoch seconds: the moment before the write was sent, so a print-end read made
    while it was on its way is never told the charge came after it), else now. A
    charge of nothing notes nothing. Never raises: a store FCC can't write is one
    WARNING line (a print ended before the charge is then held as one FCC can't
    place, its own grams filled in)."""
    try:
        sid = str(int(sid))
        grams = float(grams)
    except (TypeError, ValueError):
        return
    if not grams > 0:
        return
    _note_change(sid, grams, at, f"FCC's charge of {grams:.2f} g to spool #{sid}", None)


def note_own_change(sid, grams, at=None):
    """Note that FCC itself moved spool `sid`'s used weight by `grams` (either sign) in a
    write that is no weighing, at `at` (epoch seconds, the moment before the write was
    sent), else now (Group 66.10: a Prusament total corrected keeping the grams left).
    charged_after counts it with the charges, so a print that ended before it isn't held
    as weighed; it is kept apart from them (charges_after, split_after). No change notes
    nothing. Never raises."""
    try:
        sid = str(int(sid))
        grams = float(grams)
    except (TypeError, ValueError):
        return
    if not abs(grams) > 1e-6:
        return
    _note_change(sid, grams, at, f"FCC's change of {grams:+.2f} g to spool #{sid}'s used weight", _OWN)


def _note_change(sid, grams, at, what, kind):
    when = float(time.time() if at is None else at)
    try:
        with _LOCK:
            weighed, charged = _split(_load_for_write())
            charged = dict(charged)
            charged[sid] = ([_stored(a, g, k) for a, g, k in _entries_of(charged.get(sid))]
                            + [_stored(when, round(grams, 4), kind)])
            _write(weighed, charged, when)
    except Exception as e:
        try:
            state.logger.warning(f"⚖️ couldn't note {what} ({e}).")
        except Exception:
            pass


def _after(sid, since):
    """[(at, grams, kind)] of `sid`'s entries after `since`, or None for a bad id or time."""
    try:
        key = str(int(sid))
        since = float(since)
    except (TypeError, ValueError):
        return None
    with _LOCK:
        _weighed, charged = _split(_read())
    return [e for e in _entries_of(charged.get(key)) if e[0] > since]


def charged_after(sid, since):
    """The grams FCC charged to `sid` after `since` (epoch seconds; Group 64 review,
    S1), its own changes of the used weight included (Group 66.10): 0.0 for none, or no
    `since`."""
    entries = _after(sid, since)
    return round(sum(g for _at, g, _k in entries or []), 4)


def split_after(sid, since):
    """(charged, moved): the grams FCC charged to `sid` after `since`, and its own changes
    of the used weight after it, either sign (Group 66.10 review, A6)."""
    entries = _after(sid, since) or []
    return (round(sum(g for _at, g, k in entries if k is None), 4),
            round(sum(g for _at, g, k in entries if k == _OWN), 4))


def charges_after(sid, since):
    """The grams FCC charged to `sid` after `since`, its own changes left out: what took
    grams off the spool, as a scale reading's grams left go down (Group 66.10 review, A1)."""
    return split_after(sid, since)[0]


def last(sid):
    """{"at", "how", "scale", "left"} of FCC's last weighing of `sid`, or None. `scale`
    is None and `left` None for a stamp that didn't say (one from before). "read" is there
    only for a reading its spool's total capped (note)."""
    try:
        key = str(int(sid))
    except (TypeError, ValueError):
        return None
    with _LOCK:
        got = _split(_read())[0].get(key)
    if not isinstance(got, dict):
        return None
    try:
        out = {"at": float(got.get("at")), "how": str(got.get("how") or "a weigh screen")}
    except (TypeError, ValueError):
        return None
    scale = got.get("scale")
    out["scale"] = scale if isinstance(scale, bool) else None
    out["left"] = _num(got.get("left"))
    read = _num(got.get("read"))
    if read is not None:
        out["read"] = read
    return out


def weighed_after(sid, since):
    """FCC's last weighing of `sid` when it came after `since` (epoch seconds),
    else None (none, an older one, or no `since`)."""
    stamp = last(sid)
    try:
        return stamp if stamp is not None and since is not None and stamp["at"] > float(since) else None
    except (TypeError, ValueError):
        return None
