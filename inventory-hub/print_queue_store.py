"""The label print queue, kept by FCC (Group 70's review: r2-1, r2-4, r2-5).

Until then the queue was each browser's own copy (localStorage) plus a list in FCC's
memory that every page replaced whole at each change, and a page's first poll after a
load put its saved copy back whenever FCC's list was empty. So:
  - a label another browser had sent came back from a stale saved copy, and was
    written and printed again;
  - an FCC restart emptied every open page's queue, and the page's next change made
    that for good;
  - two windows wrote over each other's changes.

FCC now keeps the queue in data/print_queue.json, across restarts. A page sends each
change (add, remove, clear) and FCC merges it into the queue; a page from before the
review still sends its whole list (`replace`), which FCC takes as it always did. A
send takes the labels it wrote, and the ones Spoolman says are gone, off the queue
itself (labels_csv.api_print_batch_csv with `from_queue`), so a page that gave up
waiting sees them go at its next poll, and a send pressed again writes only what is
still queued.

Each change counts one revision, said as "<boot>:<n>" (this process's own token, so a
restart never reuses a number), which a page compares to drop an answer older than one
it has (`rev`). An item is {id, type, display}; one label is one key, "<type>:<id>"
(the page's _queueKey: 57 and "57" are one label; a type left out is a spool). An item
may also say how many of its label to print, `copies` (Group 70b.6: Derek, 2026-12-16,
"I printed 1, 2, or 3 of the same label at any one time to use in different
locations"): a whole number from 2 to MAX_COPIES, kept only when more than one, so a
label printed once is kept as it always was. A card's 🖨️ pressed again for a label the
queue holds adds one (add_copies; Derek, 2026-12-17: "pressing multiple times could queue
up multiple"), and the queue window's − and + step it down or up by one (add_copies, Group
70b.7: a step works on what FCC holds, so a − pressed while a print job takes the label's
copies off one by one as they print lowers what is left to print; never below 1, ❌ takes
the label off). An older page sets the count outright (set_copies).

Group 70c: a queued location is an entry with a label set (label_sets.py): its `mode`
('label' for 🖨️ Print Location Label, 'set' for 🖨️ Print its label set; none for an entry
an older page queued, which prints its own label and its slots at its `copies`, as before)
and `counts`, the count the person gave each label of it ({member key: 0 to MAX_COPIES}).
What a location's labels are is read from the locations file by label_sets, never kept
here; this store only keeps an entry's mode and counts, and changes them under its lock
(change_location). In a print job each label of an entry is a part, {type: 'part', id:
'<entry>|<member>'}, an item this store cleans for label_jobs (_clean with part=True) and
never holds in the queue itself.

A file FCC can't read is never read as an empty queue and written over (weigh_stamps'
rule): the queue reads as empty while it stays unreadable, said once in the Activity
Log, and the first change sets the file aside (renamed .unreadable-<time>) and starts
a new one. A write that fails is one WARNING in hub.log: the queue still works until
FCC restarts.

FCC_DATA_DIR (Group 45.9, set only by a host test run) puts the file in that run's own
folder; dev's container and prod never set it, and keep this module's data/. The file
is read once, at import.

Python 3.9 runtime (the container image): keep syntax 3.9-safe.
"""
from __future__ import annotations

import json
import os
import secrets
import threading
import time

import atomic_store
import state  # type: ignore

# Overridable by tests (monkeypatch this attribute, then call load()).
_STORE_PATH = (os.path.join(os.environ["FCC_DATA_DIR"], "print_queue.json")
               if os.environ.get("FCC_DATA_DIR")
               else os.path.join(os.path.dirname(__file__), "data", "print_queue.json"))
_LOCK = threading.RLock()
_BOOT = secrets.token_hex(4)     # this process's own token, for the revision
_REV = 0
_KEPT = False                    # a store file was there at the load, or written since
_UNREADABLE = None               # why the file couldn't be read, while it can't
_SAID = set()                    # (path, why) said in the Activity Log, once per process

TYPES = ("spool", "filament", "location")
PART = "part"                    # a label of a queued location's set, in a print job (Group 70c)
LOCATION_MODES = ("label", "set")
MAX_ITEMS = 2000                 # a malformed or runaway page can't grow it past this
MAX_COPIES = 10                  # copies of one label in one print (Group 70b.6)
MAX_DISPLAY = 300
MAX_ID = 120
MAX_PART_ID = 3 * MAX_ID + 20    # '<entry>|<member>': two ids, escaped, and a slot's number
MAX_COUNTS = 3000                # labels one entry keeps a count of


class StoreUnreadable(Exception):
    """The queue's file is there and can't be read (not JSON, not the queue's shape,
    or the disk refusing it)."""


def copies_of(item):
    """How many of a queued label to print: its `copies`, a whole number from 1 to
    MAX_COPIES (more is MAX_COPIES); anything else, or none, is 1. A bool is no number."""
    raw = item.get("copies", 1) if isinstance(item, dict) else 1
    if isinstance(raw, bool):
        return 1
    if isinstance(raw, float) and raw.is_integer():
        raw = int(raw)
    if isinstance(raw, int):
        return max(1, min(MAX_COPIES, raw))
    return 1


def _clean_counts(raw):
    """An entry's counts as FCC keeps them: {member key: whole number 0 to MAX_COPIES}."""
    if not isinstance(raw, dict):
        return {}
    out = {}
    for k, v in raw.items():
        if not isinstance(k, str) or not k or len(k) > MAX_PART_ID or isinstance(v, bool):
            continue
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        if isinstance(v, int) and 0 <= v <= MAX_COPIES:
            out[k] = v
            if len(out) >= MAX_COUNTS:
                break
    return out


def _clean(item, part=False):
    """A queue item as FCC keeps it: {id, type, display}, and `copies` when more than
    one, or None for one that isn't a label (no id, an id that is neither a number nor
    a short text, a type FCC doesn't print). A bool is no id (True == 1 in Python). A
    location also keeps its `mode` and `counts` (Group 70c); with `part` (a print job's
    labels) a part of a location's set is a label too."""
    if not isinstance(item, dict):
        return None
    kind = item.get("type") or "spool"
    if kind == PART and part:
        rid = item.get("id")
        if not isinstance(rid, str) or "|" not in rid or not rid.strip() or len(rid) > MAX_PART_ID:
            return None
        display = item.get("display")
        clean = {"id": rid, "type": PART, "display": ("" if display is None else str(display))[:MAX_DISPLAY]}
        n = copies_of(item)
        if n > 1:
            clean["copies"] = n
        return clean
    if kind not in TYPES:
        return None
    rid = item.get("id")
    if isinstance(rid, bool) or rid is None:
        return None
    if isinstance(rid, float) and rid.is_integer():
        rid = int(rid)
    if isinstance(rid, str) and kind != "location" and rid.strip().isascii() and rid.strip().isdigit():
        # A spool's or a swatch's id that came as text ("57": the spool window's Edit
        # passes its id as the window's text) is kept as Spoolman's number, so every
        # reader finds the one label, the helper's drawing included (the review of Group
        # 70b: a job looked "57" up among numbers, found nothing, and took the label off
        # the queue as no longer in Spoolman).
        rid = int(rid.strip())
    if isinstance(rid, int):
        if rid < 0:
            return None
    elif isinstance(rid, str):
        if not rid.strip() or len(rid) > MAX_ID:
            return None
    else:
        return None
    display = item.get("display")
    display = "" if display is None else str(display)
    clean = {"id": rid, "type": kind, "display": display[:MAX_DISPLAY]}
    n = copies_of(item)
    if n > 1:
        clean["copies"] = n
    if kind == "location":
        if item.get("mode") in LOCATION_MODES:
            clean["mode"] = item["mode"]
        counts = _clean_counts(item.get("counts"))
        if counts:
            clean["counts"] = counts
        if item.get("settle") is True:
            # A print job took labels off it while the locations file couldn't be read
            # (label_sets.take_parts): the next read settles it (label_sets.settle_marked).
            clean["settle"] = True
    return clean


def key_of(item):
    """The label's one key, "<type>:<id>", as the page's _queueKey makes it; None for
    an item that isn't a label."""
    clean = _clean(item)
    return None if clean is None else f"{clean['type']}:{clean['id']}"


def _say(why, level, color, words):
    if (_STORE_PATH, why) in _SAID:
        return
    _SAID.add((_STORE_PATH, why))
    try:
        state.add_log_entry(words, level, color)
    except Exception:
        pass


def _read():
    """The queue on disk: (items, existed). Raises StoreUnreadable for a file that is
    there and can't be read."""
    if not os.path.exists(_STORE_PATH):
        return [], False
    try:
        with open(_STORE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise StoreUnreadable(str(e)) from e
    items = data.get("queue") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise StoreUnreadable("it doesn't hold a queue")
    kept, seen = [], set()
    for raw in items:
        clean = _clean(raw)
        if clean is None:
            continue
        key = f"{clean['type']}:{clean['id']}"
        if key in seen:
            continue
        seen.add(key)
        kept.append(clean)
    return kept[:MAX_ITEMS], True


def load():
    """Read the queue from its file into state.GLOBAL_QUEUE (at import, and for tests
    after they move _STORE_PATH)."""
    global _KEPT, _UNREADABLE
    with _LOCK:
        try:
            items, existed = _read()
            _UNREADABLE = None
        except StoreUnreadable as e:
            items, existed = [], True
            _UNREADABLE = str(e)
            _say(_UNREADABLE, "WARNING", "ffaa00",
                 f"⚠️ FCC couldn't read its print queue ({state.esc(os.path.basename(_STORE_PATH))}: "
                 f"{state.esc(_UNREADABLE)}), so the queue reads as empty. The labels in it are still "
                 f"in the 🏷️ Label Backlog; the next label queued sets that file aside and starts a "
                 f"new queue.")
        state.GLOBAL_QUEUE = items
        _KEPT = existed


def _aside_name():
    base = f"{_STORE_PATH}.unreadable-{int(time.time())}"
    aside, n = base, 1
    while os.path.exists(aside):
        n += 1
        aside = f"{base}-{n}"
    return aside


def _save():
    """Write the queue; never raises (one WARNING in hub.log when the disk refuses)."""
    global _KEPT, _UNREADABLE
    try:
        if _UNREADABLE is not None and os.path.exists(_STORE_PATH):
            aside = _aside_name()
            os.replace(_STORE_PATH, aside)
            try:
                state.add_log_entry(
                    f"❌ FCC couldn't read its print queue ({state.esc(_UNREADABLE)}): it is kept as "
                    f"{state.esc(os.path.basename(aside))}, and a new queue was started.", "ERROR", "ff4444")
            except Exception:
                pass
            _UNREADABLE = None
        os.makedirs(os.path.dirname(_STORE_PATH) or ".", exist_ok=True)
        tmp = _STORE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"queue": list(state.GLOBAL_QUEUE)}, f, indent=1)
        atomic_store.replace_with_retry(tmp, _STORE_PATH)
        _KEPT = True
    except Exception as e:
        try:
            state.logger.warning(f"Print queue: couldn't save {_STORE_PATH}: {e}")
        except Exception:
            pass


def _changed():
    global _REV
    _REV += 1
    _save()


def rev():
    """This queue's revision, "<boot>:<n>"."""
    return f"{_BOOT}:{_REV}"


def kept():
    """True once FCC keeps a queue file (it was there at the load, or was written
    since): a page then drops the copy it saved before FCC kept the queue."""
    return bool(_KEPT)


def readable():
    """False while FCC couldn't read the queue's file at its load and nothing has been saved
    since (the queue reads as empty then, so a print job must not read it as "every label
    was taken off"): Group 70b.7."""
    return _UNREADABLE is None


def snapshot():
    """(items, rev) as one read."""
    with _LOCK:
        return [dict(i) if isinstance(i, dict) else i for i in state.GLOBAL_QUEUE], rev()


def keys():
    with _LOCK:
        return {f"{i.get('type') or 'spool'}:{i.get('id')}" for i in state.GLOBAL_QUEUE if isinstance(i, dict)}


def add(items):
    """Add each label not queued yet, at the end, in order. Answers (added, already,
    refused): the keys added, the keys queued already, and how many items weren't
    labels (or didn't fit under MAX_ITEMS)."""
    added, already, refused = [], [], 0
    with _LOCK:
        have = keys()
        queue = list(state.GLOBAL_QUEUE)
        for raw in items if isinstance(items, list) else []:
            clean = _clean(raw)
            if clean is None:
                refused += 1
                continue
            key = f"{clean['type']}:{clean['id']}"
            if key in have:
                already.append(key)
                continue
            if len(queue) >= MAX_ITEMS:
                refused += 1
                continue
            # A page names how a location joins (its mode); the counts are the queue's own
            # (Group 70c: label_sets.step), never a page's.
            clean.pop("counts", None)
            have.add(key)
            queue.append(clean)
            added.append(key)
        if added:
            state.GLOBAL_QUEUE = queue
            _changed()
    return added, already, refused


def remove(remove_keys):
    """Take the labels with these keys off the queue. Answers the keys taken off."""
    wanted = {str(k) for k in remove_keys if isinstance(k, (str, int)) and not isinstance(k, bool)}
    with _LOCK:
        queue, gone = [], []
        for item in state.GLOBAL_QUEUE:
            key = f"{item.get('type') or 'spool'}:{item.get('id')}" if isinstance(item, dict) else None
            if key in wanted:
                gone.append(key)
            else:
                queue.append(item)
        if gone:
            state.GLOBAL_QUEUE = queue
            _changed()
    return gone


def remove_if(test):
    """Take off the queue every label `test(item)` holds true for (a send taking off
    what it wrote, whatever form its ids are kept in). Answers their keys."""
    with _LOCK:
        queue, gone = [], []
        for item in state.GLOBAL_QUEUE:
            hit = False
            if isinstance(item, dict):
                try:
                    hit = bool(test(item))
                except Exception:
                    hit = False
            if hit:
                gone.append(f"{item.get('type') or 'spool'}:{item.get('id')}")
            else:
                queue.append(item)
        if gone:
            state.GLOBAL_QUEUE = queue
            _changed()
    return gone


def take_printed(items):
    """A print job printed these labels (items as the job held them, each with the
    copies it printed): take off the queue what it printed, never more. A label whose
    copies were raised while the job held it keeps the rest (the review of Group 70b: a
    card's 🖨️ pressed again while its job printed said "it prints 2 copies now", and the
    job's report took the whole label off the queue, the added copy with it). Answers
    (gone, left): the keys taken off, and {key: copies still queued} for the rest. One
    revision for the whole change."""
    printed = {}
    for raw in items if isinstance(items, list) else []:
        clean = _clean(raw)
        if clean is not None:
            key = f"{clean['type']}:{clean['id']}"
            printed[key] = printed.get(key, 0) + copies_of(clean)
    gone, left = [], {}
    with _LOCK:
        queue, changed = [], False
        for item in state.GLOBAL_QUEUE:
            clean = _clean(item)
            key = None if clean is None else f"{clean['type']}:{clean['id']}"
            if key not in printed:
                queue.append(item)
                continue
            changed = True
            rest = copies_of(item) - printed.pop(key)
            if rest <= 0:
                gone.append(key)
                continue
            new = {k: v for k, v in item.items() if k != "copies"}
            if rest > 1:
                new["copies"] = rest
            queue.append(new)
            left[key] = rest
        if changed:
            state.GLOBAL_QUEUE = queue
            _changed()
    return gone, left


def set_copies(key, n):
    """Set how many of the label `key` names print, a whole number from 1 to MAX_COPIES
    (Group 70b.6). Answers the copies it holds now, or None when the queue doesn't hold
    that label. A change counts a revision; setting what it holds already changes
    nothing."""
    n = copies_of({"copies": n})
    with _LOCK:
        queue = list(state.GLOBAL_QUEUE)
        for at, item in enumerate(queue):
            if not isinstance(item, dict) or f"{item.get('type') or 'spool'}:{item.get('id')}" != str(key):
                continue
            if copies_of(item) != n:
                new = {k: v for k, v in item.items() if k != "copies"}
                if n > 1:
                    new["copies"] = n
                queue[at] = new
                state.GLOBAL_QUEUE = queue
                _changed()
            return n
    return None


def add_copies(key, more=1):
    """Step the copies of the label `key` names by `more`, from -(MAX_COPIES - 1) to
    MAX_COPIES, never 0: a card's 🖨️ pressed again for a label the queue holds adds one
    (Group 70b.6; Derek, 2026-12-17: "pressing multiple times could queue up multiple ... (As
    in changes the count)"), and the queue window's − and + step it by one (Group 70b.7). It
    works on what FCC holds, never on what a page last saw, so two browsers' presses both
    count, and a − pressed while a print job takes copies off one by one lowers what is left
    to print. It stays within 1 and MAX_COPIES (❌ takes a label off the queue). Answers
    (before, now), the copies held before and after, or None when the queue doesn't hold that
    label. A change counts a revision; a step that changes nothing changes nothing."""
    more = int(more)
    with _LOCK:
        queue = list(state.GLOBAL_QUEUE)
        for at, item in enumerate(queue):
            if not isinstance(item, dict) or f"{item.get('type') or 'spool'}:{item.get('id')}" != str(key):
                continue
            before = copies_of(item)
            now = max(1, min(before + more, MAX_COPIES))
            if now != before:
                new = {k: v for k, v in item.items() if k != "copies"}
                if now > 1:
                    new["copies"] = now
                queue[at] = new
                state.GLOBAL_QUEUE = queue
                _changed()
            return before, now
    return None


def location(key):
    """The queued location entry `key` names, as a copy, or None (Group 70c)."""
    with _LOCK:
        for item in state.GLOBAL_QUEUE:
            if isinstance(item, dict) and (item.get("type") or "spool") == "location" \
                    and f"location:{item.get('id')}" == str(key):
                return dict(item)
    return None


def change_location(key, change):
    """Change the queued location entry `key` names under the queue's lock (Group 70c):
    `change(entry or None)` answers (new entry or None, what). A new entry joins the end
    of the queue (none past MAX_ITEMS: what is then None); None for an entry there takes it
    off; one that changed replaces it in place. One revision when anything changed. A raise
    in `change` changes nothing. Answers (what, the entry as kept now or None)."""
    with _LOCK:
        queue, what, entry = apply_location_change(state.GLOBAL_QUEUE, key, change)
        if queue is not None:
            state.GLOBAL_QUEUE = queue
            _changed()
        return what, entry


def apply_location_change(queue, key, change):
    """change_location's work on a queue list, FCC's or a test's own (conftest.own_the_queue
    runs it on a browser test's queue): answers (the new list, or None when nothing changed;
    what; the entry as kept now or None)."""
    queue = list(queue)
    at = next((i for i, item in enumerate(queue)
               if isinstance(item, dict) and (item.get("type") or "spool") == "location"
               and f"location:{item.get('id')}" == str(key)), None)
    before = _clean(queue[at]) if at is not None else None
    new, what = change(dict(before) if before is not None else None)
    clean = _clean(new) if new is not None else None
    if new is not None and (clean is None or clean["type"] != "location"):
        return None, None, before
    if clean is not None and before is None:
        if len(queue) >= MAX_ITEMS:
            return None, None, None
        queue.append(clean)
    elif clean is None and before is not None:
        del queue[at]
    elif clean is not None and clean != before:
        queue[at] = clean
    else:
        return None, what, before
    return queue, what, clean


def clear():
    """Empty the queue. Answers how many labels it held."""
    with _LOCK:
        n = len(state.GLOBAL_QUEUE)
        state.GLOBAL_QUEUE = []
        _changed()
    return n


def replace(items):
    """A page from before the review sends its whole list: FCC takes it, as it did."""
    with _LOCK:
        state.GLOBAL_QUEUE = list(items)
        _changed()


load()
