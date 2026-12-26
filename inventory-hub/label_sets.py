"""A queued location's label set (Group 70c).

Derek, 2026-12-19: "you can't directly print slots for a box, or if you need more than one
print of the slots/location, you have to also print another whole set for just on item. A
queued item should probably contain indications for its sub prints in the print queue, so
the user can modify the amout of each before sendign the "Batch location print" to the
printer. Same for locations with multiple sub locations."

A queued location (print_queue_store's location item) is one entry of 🛒 Queue: the
location's own label, the labels inside it (its slots, and every location whose parent it
is, theirs too: every level down) and the locations it sits in (the chain above it). Each
label in it has its own count, 0 to MAX_COPIES. Its members are read from the locations
file whenever the entry is drawn, printed or sent (Derek: "Yeah, a queued set follows the
location information."): a location added under it joins it, one deleted or a slot taken
away leaves it, and a count the person changed stays with its label (the entry's `counts`).

What each label starts at, by the entry's `mode`:
  'label'  🖨️ Print Location Label: the location's own label at 1, every other at 0.
  'set'    🖨️ Print its label set: each label at its location's own choice (Edit
           Location's "📍 In a label set": extra.label_set, and a box's slots
           extra.label_set_slots, 'print' or 'leave'), else its kind's (⚙️ Settings, 📍
           Location Label Sets: config's label_set_leave_out, the kinds left out, and
           label_set_leave_out_slots); the chain above at 0. A set that would print nothing
           starts the location's own label at 1 (Derek's (b): "The goal, I assume here would
           be to print one label?").
  ''       an entry an older page queued: its own label and its slots at its `copies`,
           every other at 0, what a queued location printed before this group.

In a print job each label of an entry is a part: {type: 'part', id: '<entry>|<member>',
copies}, keyed "part:<entry>|<member>", where <entry> is the entry's LocationID with '%'
and '|' escaped (so the split at the first '|' is exact for any ID) and <member> is
"location:<LocationID>" or "slot:<LocationID>:<n>".

The parent of a location is its parent_id when that names a row of the file, as the
Location Manager's tree reads it (inv_core.js's buildLocationTree); a row whose parent_id
names no row sits at the top.

Python 3.9 runtime (the container image): keep syntax 3.9-safe.
"""
from __future__ import annotations

import re
import threading

import config_loader  # type: ignore
import locations_db  # type: ignore
import print_queue_store  # type: ignore
import state  # type: ignore

LEAVE_SETTING = "label_set_leave_out"            # config: [kind, ...] left out of a set
LEAVE_SLOTS_SETTING = "label_set_leave_out_slots"  # config: True when slots are left out
OWN = "label_set"                                  # a row's extra: 'print' | 'leave'
OWN_SLOTS = "label_set_slots"                      # a row's extra, for its slots
CHOICES = ("print", "leave")
MODES = print_queue_store.LOCATION_MODES
SLOTS_KIND = "Slots"                               # the kinds list's name for slots
NO_TYPE = "(no type)"                              # the kinds list's name for a row with no Type
MAX = print_queue_store.MAX_COPIES
MAX_MEMBERS = 3000                                 # a set never holds more labels than this


class Unread(Exception):
    """The locations file couldn't be read: `words` says so, for a person."""

    def __init__(self, words):
        Exception.__init__(self, words)
        self.words = words


UNREAD_WORDS = "FCC couldn't read the locations file, so it can't tell which labels a location has. Try again in a moment."


# --- keys --------------------------------------------------------------------------

def _uc(v):
    return str(v if v is not None else "").strip().upper()


def _nat(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


def enc(lid):
    return str(lid).replace("%", "%25").replace("|", "%7C")


def dec(text):
    return str(text).replace("%7C", "|").replace("%7c", "|").replace("%25", "%")


def entry_key(lid):
    return f"location:{lid}"


def loc_member(lid):
    return f"location:{lid}"


def slot_member(lid, n):
    return f"slot:{lid}:{n}"


def parse_member(member):
    """("location", id) or ("slot", id, n) for a member key, else None."""
    if not isinstance(member, str):
        return None
    kind, _, rest = member.partition(":")
    if kind == "location" and rest.strip():
        return ("location", rest)
    if kind == "slot":
        lid, _, n = rest.rpartition(":")
        if lid.strip() and n.isascii() and n.isdigit() and int(n) >= 1:
            return ("slot", lid, int(n))
    return None


def part_id(lid, member):
    return f"{enc(lid)}|{member}"


def part_key(lid, member):
    return "part:" + part_id(lid, member)


def split_part(pid):
    """(entry LocationID, member key) of a part's id, or None."""
    if not isinstance(pid, str) or "|" not in pid:
        return None
    head, _, member = pid.partition("|")
    if not head or parse_member(member) is None:
        return None
    return dec(head), member


def split_part_key(key):
    if not isinstance(key, str) or not key.startswith("part:"):
        return None
    return split_part(key[len("part:"):])


def entry_of(key):
    """The queue key of the entry a part key belongs to ("location:SHELF-1"), else None."""
    got = split_part_key(key)
    return entry_key(got[0]) if got else None


def member_word(member):
    """A member's name for the words: "SHELF-1", "BOX-1 slot 3". Raw text."""
    got = parse_member(member)
    if got is None:
        return str(member)
    return got[1] if got[0] == "location" else f"{got[1]} slot {got[2]}"


# --- the locations file ------------------------------------------------------------

def _lid(row):
    for k, v in row.items():
        if str(k).strip().lower() == "locationid":
            return "" if v is None else str(v)
    return ""


def slots_of(row):
    """How many slot labels a location prints: its Max Spools when above 1 (the label CSV's
    rule, labels_csv.location_label_rows), else 0."""
    for k, v in (row or {}).items():
        if str(k).strip().lower() == "max spools":
            try:
                n = int(v)
            except (TypeError, ValueError):
                return 0
            return n if n > 1 else 0
    return 0


class Tree:
    """The locations file as a tree: by_id (upper-cased LocationID -> row), parent, kids."""

    def __init__(self, rows):
        self.by = {}
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            lid = _lid(row)
            if lid.strip():
                self.by.setdefault(_uc(lid), row)
        self.parent, self.kids = {}, {}
        for u, row in self.by.items():
            p = _uc(row.get("parent_id"))
            if p and p != u and p in self.by:
                self.parent[u] = p
                self.kids.setdefault(p, []).append(u)
        for p in self.kids:
            self.kids[p].sort(key=lambda u: _nat(_lid(self.by[u])))

    def row(self, lid):
        return self.by.get(_uc(lid))

    def up(self, lid):
        """The locations `lid` sits in, the top one first."""
        out, seen, u = [], {_uc(lid)}, self.parent.get(_uc(lid))
        while u and u not in seen:
            out.append(u)
            seen.add(u)
            u = self.parent.get(u)
        return list(reversed(out))

    def down(self, lid):
        """[(upper-cased id, depth)] of every location under `lid`, depth first, in order."""
        out, seen = [], {_uc(lid)}
        stack = [(c, 1) for c in reversed(self.kids.get(_uc(lid), []))]
        while stack:
            u, d = stack.pop()
            if u in seen:
                continue
            seen.add(u)
            out.append((u, d))
            stack.extend((c, d + 1) for c in reversed(self.kids.get(u, [])) if c not in seen)
        return out


def read():
    """(Tree, setting) from the locations file and config. Raises Unread when the file can't
    be read (never reads it as holding no locations)."""
    locations_db.forget_read_failure()
    try:
        rows = locations_db.load_locations_list()
        failed = locations_db.last_read_failed()
    except Exception as e:
        state.logger.error(f"Location labels: couldn't read locations.json: {e}")
        rows, failed = [], True
    if failed:
        raise Unread(UNREAD_WORDS)
    return Tree(rows), setting()


def setting(cfg=None):
    """(kinds left out, whether slots are left out), from config."""
    if cfg is None:
        try:
            cfg = config_loader.load_config() or {}
        except Exception:
            cfg = {}
    raw = cfg.get(LEAVE_SETTING)
    # Group 71.4: a kind is a Type, so one kept in another spelling is read as the rows' are.
    leave = frozenset(filter(None, (locations_db.canonical_type(k) for k in raw if isinstance(k, str)))
                      ) if isinstance(raw, list) else frozenset()
    return leave, cfg.get(LEAVE_SLOTS_SETTING) is True


def own_choice(row, slots=False):
    """A location's own choice for its label (or its slots'): 'print', 'leave' or None."""
    extra = row.get("extra") if isinstance(row, dict) else None
    v = extra.get(OWN_SLOTS if slots else OWN) if isinstance(extra, dict) else None
    return v if v in CHOICES else None


# --- members and counts --------------------------------------------------------------

def _name(row, lid):
    """The name a location label prints: labels_csv.location_label_name's rule for a row the
    file holds (its Name, else 'Unknown'), repeated here so this module never imports
    labels_csv (which imports label_jobs, which imports this)."""
    return row.get("Name", "Unknown") if row else str(lid)


def _loc(row, rel, depth):
    lid = _lid(row)
    return {"key": loc_member(lid), "kind": "location", "id": lid, "slot": None, "name": _name(row, lid),
            "type": str(row.get("Type") or "").strip(), "rel": rel, "depth": depth}


def _slots(row, rel, depth):
    lid = _lid(row)
    name = _name(row, lid)
    return [{"key": slot_member(lid, i), "kind": "slot", "id": lid, "slot": i, "name": f"{name} Slot {i}",
             "type": SLOTS_KIND, "rel": rel, "depth": depth} for i in range(1, slots_of(row) + 1)]


def members(tree, lid):
    """Every label an entry of `lid` holds, in the order they print: the locations it sits
    in (the top one first), the location, then the locations inside it, depth first, each
    location followed by its slots. [{key, kind, id, slot, name, type, rel, depth}], `rel`
    'up', 'self' (the location and its own slots) or 'down'; [] when the file holds no row
    of `lid`."""
    row = tree.row(lid)
    if row is None:
        return []
    out = []
    ups = tree.up(lid)
    for depth, u in enumerate(ups):
        out.append(_loc(tree.by[u], "up", depth))
    base = len(ups)
    out.append(_loc(row, "self", base))
    out.extend(_slots(row, "self", base + 1))
    for u, d in tree.down(lid):
        if len(out) >= MAX_MEMBERS:
            break
        out.append(_loc(tree.by[u], "down", base + d))
        out.extend(_slots(tree.by[u], "down", base + d + 1))
    return out[:MAX_MEMBERS]


def _kind_count(tree, m, leave, leave_slots):
    row = tree.row(m["id"])
    choice = own_choice(row, slots=m["kind"] == "slot")
    if choice:
        return 1 if choice == "print" else 0
    if m["kind"] == "slot":
        return 0 if leave_slots else 1
    # A row with no Type is the kinds list's "(no type)", so that line's setting reaches it.
    return 0 if (m["type"] or NO_TYPE) in leave else 1


def mode_of(entry):
    m = entry.get("mode") if isinstance(entry, dict) else None
    return m if m in MODES else ""


def place_gone(entry, tree):
    """Whether a queued set's place has left the locations file (deleted, or its LocationID
    changed): a set follows the file (Derek's answer 7), so it has no label to print."""
    return bool(mode_of(entry)) and tree.row(entry.get("id")) is None


def defaults(entry, tree, ms, setting_=None):
    """What each member starts at under the entry's mode: {member key: count}."""
    mode = mode_of(entry)
    out = {}
    if mode == "label":
        for m in ms:
            out[m["key"]] = 1 if m["rel"] == "self" and m["kind"] == "location" else 0
    elif mode == "set":
        leave, leave_slots = setting_ if setting_ is not None else setting()
        for m in ms:
            out[m["key"]] = 0 if m["rel"] == "up" else _kind_count(tree, m, leave, leave_slots)
        if ms and not any(out.values()):
            own = next((m for m in ms if m["rel"] == "self" and m["kind"] == "location"), None)
            if own is not None:
                out[own["key"]] = 1
    else:
        n = print_queue_store.copies_of(entry)
        for m in ms:
            out[m["key"]] = n if m["rel"] == "self" else 0
    return out


def overrides(entry):
    raw = entry.get("counts") if isinstance(entry, dict) else None
    return raw if isinstance(raw, dict) else {}


def counts(entry, tree, ms, setting_=None):
    """Each member's count now: the person's own count, else what it starts at."""
    base = defaults(entry, tree, ms, setting_)
    over = overrides(entry)
    return {m["key"]: (over[m["key"]] if m["key"] in over else base[m["key"]]) for m in ms}


def own_member(ms):
    return next((m for m in ms if m["rel"] == "self" and m["kind"] == "location"), None)


def _with_mode(item, tree, ms, setting_):
    """An entry with a mode. One from an older page (no mode: its own label and its slots'
    labels at its copies) becomes a 'label' entry counting the same labels, so a count changed
    on it prints as counted (a print job prints an entry with no mode the old way)."""
    if mode_of(item):
        return item
    old = counts(item, tree, ms, setting_)
    new = {k: v for k, v in item.items() if k not in ("copies", "counts")}
    new["mode"] = "label"
    new["counts"] = _changed_counts(new, old, defaults(new, tree, ms, setting_))
    return new


def parts(entry, tree, setting_=None):
    """[(member, count)] of the labels an entry prints (count above 0), in print order."""
    ms = members(tree, entry.get("id"))
    c = counts(entry, tree, ms, setting_)
    return [(m, c[m["key"]]) for m in ms if c[m["key"]] > 0]


def part_items(entry, tree, setting_=None):
    """The entry's labels as print-job items: {type: 'part', id, display, copies}."""
    out = []
    for m, n in parts(entry, tree, setting_):
        item = {"type": "part", "id": part_id(entry.get("id"), m["key"]), "display": m["name"]}
        if n > 1:
            item["copies"] = n
        out.append(item)
    return out


def queue_part_counts(items=None, tree_setting=None):
    """{part key: count} of every label of the print queue's sets now, 0 included (a label
    lowered to 0 is still the set's, so a job reads it as lowered, never as taken off).
    Raises Unread when the locations file can't be read."""
    if items is None:
        items = print_queue_store.snapshot()[0]
    entries = [i for i in items if isinstance(i, dict) and (i.get("type") or "spool") == "location"
               and mode_of(i)]
    if not entries:
        return {}
    tree, sett = tree_setting if tree_setting is not None else read()
    out = {}
    for e in entries:
        ms = members(tree, e.get("id"))
        c = counts(e, tree, ms, sett)
        for m in ms:
            out[part_key(e.get("id"), m["key"])] = c[m["key"]]
    return out


# --- the words ------------------------------------------------------------------------

def _plural(word, n):
    if n == 1:
        return word
    if word.endswith("Shelf"):
        return word[:-1] + "ves"
    if re.search(r"[^aeiou]y$", word, re.I):
        return word[:-1] + "ies"
    if re.search(r"(s|x|ch|sh|z)$", word):
        return word + "es"
    return word + "s"


def kind_words(kind, slots=False):
    """A kind's locations in words, as the page's ⚙️ Settings list says them: "Dryer Boxes",
    "Slots", "Locations with no type"."""
    if slots:
        return "Slots"
    kind = str(kind or "").strip()
    return "Locations with no type" if kind in ("", NO_TYPE) else _plural(kind, 2)


def _kind_word(m):
    return "Slot" if m["kind"] == "slot" else (m["type"] or "Location")


def _join(words):
    words = list(words)
    return ", ".join(words[:-1]) + " and " + words[-1] if len(words) > 1 else (words[0] if words else "")


def _counted(groups, most=3):
    """[(word, n)] -> ["12 Sections", "4 Slots", "2 more kinds"]."""
    words = [f"{n} {_plural(w, n)}" for w, n in groups[:most]]
    if len(groups) > most:
        rest = len(groups) - most
        words.append(f"{rest} more kind{'s' if rest != 1 else ''}")
    return words


def summary(ms, c):
    """A set in a line: "12 labels: 12 Sections; its own label and 3 Rows at ×0". The labels
    of the locations it sits in are named only when counted. Raw text."""
    if not ms:
        return "Not in your locations any more, so nothing of it prints."
    total = sum(c.get(m["key"], 0) for m in ms)
    own = own_member(ms)
    own_n = c.get(own["key"], 0) if own else 0
    printing, zero = {}, {}
    for m in ms:
        if m is own:
            continue
        n = c.get(m["key"], 0)
        w = _kind_word(m)
        if n > 0:
            printing[w] = printing.get(w, 0) + n
        elif m["rel"] != "up":
            zero[w] = zero.get(w, 0) + 1
    words = []
    if own_n:
        words.append("its own label" if own_n == 1 else f"its own label ×{own_n}")
    words += _counted(list(printing.items()))
    if not total:
        return "Nothing to print yet: every label is at ×0"
    text = f"{total} label{'s' if total != 1 else ''}: {_join(words)}"
    left = (["its own label"] if own and not own_n else []) + _counted(list(zero.items()))
    if left:
        text += f"; {_join(left)} at ×0"
    return text


def view(entry, tree, setting_, elsewhere):
    """What the queue window draws of an entry: {mode, members, prints, summary, gone}.
    Each member carries its count, `changed` (the person set it) and `also`: [{id, count}]
    of the other entries that count it."""
    lid = entry.get("id")
    ms = members(tree, lid)
    if not ms:
        return {"mode": mode_of(entry), "members": [], "prints": 0, "gone": True, "summary": summary([], {})}
    c = counts(entry, tree, ms, setting_)
    over = overrides(entry)
    # Group 70d: each label's default, its kind's (or its own location's override), whatever
    # the entry's mode: a place's window folds a label left out by default and puts the
    # defaults back with Back to the defaults.
    kind_base = defaults({"id": lid, "type": "location", "mode": "set"}, tree, ms, setting_)
    out = []
    for m in ms:
        also = [{"id": oid, "count": n} for oid, n in elsewhere.get(_uc(m["key"]), []) if _uc(oid) != _uc(lid)]
        out.append(dict(m, count=c[m["key"]], default=kind_base[m["key"]], changed=m["key"] in over, also=also))
    return {"mode": mode_of(entry), "members": out, "prints": sum(c.values()), "gone": False,
            "summary": summary(ms, c)}


def views(items):
    """{entry id: view} for every location entry of the queue, or {"unread": words} when the
    locations file can't be read."""
    entries = [i for i in items if isinstance(i, dict) and (i.get("type") or "spool") == "location"]
    if not entries:
        return {}
    try:
        tree, sett = read()
    except Unread as e:
        return {"unread": e.words}
    elsewhere = _counted_by(entries, tree, sett)
    return {str(e.get("id")): view(e, tree, sett, elsewhere) for e in entries}


def _counted_by(entries, tree, sett):
    """{member key, upper case: [(entry id, count)]}: which queued places print each label."""
    out = {}
    for e in entries:
        ms = members(tree, e.get("id"))
        c = counts(e, tree, ms, sett)
        for m in ms:
            if c[m["key"]] > 0:
                out.setdefault(_uc(m["key"]), []).append((str(e.get("id")), c[m["key"]]))
    return out


# --- changes ------------------------------------------------------------------------

def _changed_counts(entry, wanted, base):
    """The entry's counts after `wanted` ({member: count}): only counts that differ from what
    the member starts at are kept, so a label the person put back to its start follows the
    kinds again."""
    over = dict(overrides(entry))
    for k, n in wanted.items():
        if base.get(k) == n:
            over.pop(k, None)
        else:
            over[k] = n
    return over


def press_change(lid, display, mode, tree_setting):
    """What a location's 🖨️ press does to its entry: (change, result), `change` being
    print_queue_store.change_location's (or apply_location_change's) and `result` the dict it
    fills with how many labels it raised (`added`). `tree_setting` is read()'s answer, or None
    when the file couldn't be read. Mode 'label' (🖨️ Print Location Label) or 'set' (🖨️ Print
    its label set): a location not queued joins the queue in that mode; one queued already,
    'label' adds one to its own label, 'set' raises each label of its set at ×0 to what the
    set starts it at and leaves the rest as they are. `change` raises Unread when a queued
    entry's counts can't be worked out."""
    if mode not in MODES:
        raise ValueError("mode")
    result = {}

    def change(item):
        if item is None:
            # A place the locations file doesn't hold has no set to print (the review of the
            # 70 series: it was added, said as added, and printed nothing).
            if tree_setting is not None and tree_setting[0].row(lid) is None:
                return None, "gone"
            return {"id": lid, "type": "location", "display": display, "mode": mode}, "added"
        if tree_setting is None:
            if mode == "label" and mode_of(item) != "set":
                over = overrides(item)
                if mode_of(item) == "":
                    now = print_queue_store.copies_of(item)
                    if now >= MAX:
                        return item, "at_most"
                    return dict(item, copies=now + 1), "more"
                own = loc_member(lid)
                now = over.get(own, 1)
                if now >= MAX:
                    return item, "at_most"
                return dict(item, counts=dict(over, **{own: now + 1})), "more"
            raise Unread(UNREAD_WORDS)
        tree, sett = tree_setting
        ms = members(tree, lid)
        if not ms:
            return item, "already"
        now = counts(item, tree, ms, sett)
        if mode == "label":
            own = own_member(ms)
            n = now[own["key"]]
            if n >= MAX:
                return item, "at_most"
            item = _with_mode(item, tree, ms, sett)
            base = defaults(item, tree, ms, sett)
            return dict(item, counts=_changed_counts(item, {own["key"]: n + 1}, base)), "more"
        new_item = dict(item, mode="set")
        new_item.pop("copies", None)
        base = defaults(new_item, tree, ms, sett)
        wanted, raised = {}, 0
        for m in ms:
            k = m["key"]
            if now[k] > 0 or m["rel"] == "up":
                wanted[k] = now[k]
            else:
                wanted[k] = base[k]
                raised += 1 if base[k] > 0 else 0
        new_item["counts"] = _changed_counts(dict(new_item, counts={}), wanted, base)
        result["added"] = raised
        return new_item, ("filled" if raised else "already")

    return change, result


def preview(lid):
    """What a location's labels are before it is queued, for its own window opened as a plan
    (Group 70d.2): {id, kind, inside, prints, summary, own, own_slots, kind_choice, slots,
    slots_choice}. `inside` is how many labels sit under it (its slots, and the locations
    inside it with theirs), `prints` how many its set starts at (its own label included),
    `own` / `own_slots` its own choices ('' to follow its kind), `kind_choice` /
    `slots_choice` its kind's ('print' or 'leave'). None when the file holds no row of it;
    raises Unread when the file can't be read."""
    tree, sett = read()
    ms = members(tree, lid)
    if not ms:
        return None
    row = tree.row(lid)
    entry = {"id": _lid(row), "type": "location", "mode": "set"}
    c = counts(entry, tree, ms, sett)
    leave, leave_slots = sett
    kind = str(row.get("Type") or "").strip() or NO_TYPE
    inside = sum(1 for m in ms if m["rel"] == "down" or (m["rel"] == "self" and m["kind"] == "slot"))
    return {"id": _lid(row), "kind": kind, "inside": inside, "prints": sum(c.values()), "summary": summary(ms, c),
            "own": own_choice(row) or "", "own_slots": own_choice(row, slots=True) or "",
            "kind_choice": "leave" if kind in leave else "print", "slots": slots_of(row),
            "slots_choice": "leave" if leave_slots else "print",
            # Group 70d: every label, at its default, for a place's window opened as a plan, each
            # with the queued places that print it too (`also`).
            "members": view(entry, tree, sett, _counted_by(
                [i for i in print_queue_store.snapshot()[0]
                 if isinstance(i, dict) and (i.get("type") or "spool") == "location"], tree, sett))["members"]}


def press_answer(what, entry, lid, tree_setting, result):
    """press's answer: {what, prints, added, entry}; `prints` how many labels the entry
    prints now (None when the file couldn't be read)."""
    prints = None
    if tree_setting is not None and entry is not None:
        tree, sett = tree_setting
        ms = members(tree, lid)
        prints = sum(counts(entry, tree, ms, sett).values()) if ms else 0
    return {"what": what, "prints": prints, "added": result.get("added", 0), "entry": entry}


def press(lid, display, mode):
    """A location's 🖨️ pressed (press_change). Answers {what, prints, added, entry}: `what`
    'added', 'more' (its own label +1), 'at_most' (its own label at MAX_COPIES already),
    'filled' (a set's labels raised: `added` of them), 'already' (nothing to raise), None (a
    full queue). Raises Unread when a queued entry's counts can't be worked out."""
    try:
        tree_setting = read()
    except Unread:
        tree_setting = None
    change, result = press_change(lid, display, mode, tree_setting)
    what, entry = print_queue_store.change_location(entry_key(lid), change)
    return press_answer(what, entry, lid, tree_setting, result)


def step_change(lid, member, more, tree, sett):
    """What the queue window's − or + on one label of an entry does: (change, got), `got`
    filled with (before, now) as `v`; None when the set has no such label. The count moves
    by `more`, within 0 and MAX_COPIES."""
    ms = members(tree, lid)
    m = next((x for x in ms if _uc(x["key"]) == _uc(member)), None)
    if m is None:
        return None
    got = {}

    def change(item):
        if item is None:
            return None, None
        now = counts(item, tree, ms, sett)
        before = now[m["key"]]
        after = max(0, min(MAX, before + int(more)))
        got["v"] = (before, after)
        if after == before:
            return item, "same"
        item = _with_mode(item, tree, ms, sett)
        base = defaults(item, tree, ms, sett)
        return dict(item, counts=_changed_counts(item, {m["key"]: after}, base)), "stepped"

    return change, got


def step(lid, member, more):
    """The queue window's − or + on one label of an entry (step_change). Answers (before,
    now), or None when the queue holds no entry of `lid` or the entry has no such label.
    Raises Unread when the file can't be read."""
    tree, sett = read()
    built = step_change(lid, member, more, tree, sett)
    if built is None:
        return None
    change, got = built
    what, _entry = print_queue_store.change_location(entry_key(lid), change)
    if what is None:
        return None
    return got.get("v")


def _wanted_counts(ms, wanted):
    """The counts a place's window asks for ({member: n}), on the place's labels only: a
    label the locations file no longer holds is left out (the file changed since the window
    read it). Raises ValueError for a count that isn't a whole number from 0 to MAX, or a
    `wanted` that isn't a dict."""
    if not isinstance(wanted, dict):
        raise ValueError("counts")
    keys = {_uc(m["key"]): m["key"] for m in ms}
    out = {}
    for k, n in wanted.items():
        if isinstance(n, bool) or not isinstance(n, int) or n < 0 or n > MAX:
            raise ValueError("count")
        mk = keys.get(_uc(k))
        if mk is not None:
            out[mk] = n
    return out


def plan_change(lid, display, wanted, tree, sett):
    """What a place's window's Add (or Print now) does to the queue (Group 70d.3), the pure
    half conftest's stand-in queue runs too: (change, got). A place not queued joins it at
    the window's counts, a 'set' entry keeping only the counts that differ from each label's
    default; one queued meanwhile, from another window, stays as it is ('queued'); a plan
    that prints nothing adds nothing ('nothing'); a place the file no longer holds, 'gone'.
    `got["prints"]`: how many labels the new entry prints. Raises ValueError (_wanted_counts)."""
    ms = members(tree, lid)
    want = _wanted_counts(ms, wanted)
    got = {}

    def change(item):
        if item is not None:
            return item, "queued"
        if not ms:
            return None, "gone"
        new = {"id": _lid(tree.row(lid)), "type": "location", "display": display, "mode": "set", "counts": {}}
        base = defaults(new, tree, ms, sett)
        new["counts"] = _changed_counts(new, dict(base, **want), base)
        got["prints"] = sum(counts(new, tree, ms, sett).values())
        if not got["prints"]:
            return None, "nothing"
        return new, "added"

    return change, got


def plan(lid, display, wanted):
    """plan_change on FCC's queue: (what, prints), `what` 'added', 'queued', 'nothing',
    'gone', or None (a full queue). Raises Unread, ValueError."""
    tree, sett = read()
    change, got = plan_change(lid, display, wanted, tree, sett)
    what, _entry = print_queue_store.change_location(entry_key(lid), change)
    return what, got.get("prints")


def counts_change(lid, wanted, tree, sett):
    """What a place's window does to a place in the queue (Group 70d.2: Only its own label,
    Leave these out, Back to the defaults), the pure half conftest's stand-in queue runs too:
    (change, got), the labels `wanted` names set to its counts and the rest left as they are;
    `got["prints"]`, and `got["changed"]`: {member: its count now} of the labels whose count
    moved. A place not queued: what None; one queued that the locations file no longer holds:
    'gone' (the review of 70d.1: it read as not queued). Raises ValueError."""
    ms = members(tree, lid)
    want = _wanted_counts(ms, wanted)
    got = {}

    def change(item):
        if item is None:
            return item, None
        if not ms:
            return item, "gone"
        item = _with_mode(item, tree, ms, sett)
        base = defaults(item, tree, ms, sett)
        before = counts(item, tree, ms, sett)
        new = dict(item, counts=_changed_counts(item, dict(before, **want), base))
        after = counts(new, tree, ms, sett)
        got["prints"] = sum(after.values())
        got["changed"] = {k: n for k, n in after.items() if n != before[k]}
        return new, ("changed" if new != item else "same")

    return change, got


def set_counts(lid, wanted):
    """counts_change on FCC's queue: (what, prints, changed), `what` 'changed', 'same', 'gone'
    (queued, and no longer in the locations file), or None when the queue holds no entry of
    `lid`; `changed` {member: its count now} of the labels whose count moved. Raises Unread,
    ValueError."""
    tree, sett = read()
    change, got = counts_change(lid, wanted, tree, sett)
    what, _entry = print_queue_store.change_location(entry_key(lid), change)
    return what, got.get("prints"), got.get("changed") or {}


def take_parts(printed):
    """A print job printed these parts ({part key: copies}): each label's count goes down by
    what printed, never below 0, and an entry with nothing left to print leaves the queue.
    Answers (gone entry keys, {part key: count left}). With the locations file unreadable a
    label the person never changed is taken as starting at what printed."""
    by_entry = {}
    for k, n in (printed or {}).items():
        got = split_part_key(k)
        if got and isinstance(n, int) and n > 0:
            by_entry.setdefault(got[0], {})[got[1]] = by_entry.setdefault(got[0], {}).get(got[1], 0) + n
    if not by_entry:
        return [], {}
    try:
        tree, sett = read()
    except Unread:
        tree = sett = None
    gone, left = [], {}
    for lid, done in by_entry.items():
        key = entry_key(lid)

        def change(item, lid=lid, done=done):
            if item is None:
                return None, None
            if tree is not None:
                ms = members(tree, lid)
                now = counts(item, tree, ms, sett)
                base = defaults(item, tree, ms, sett)
            else:
                ms, base = [], {}
                over = overrides(item)
                now = {k: over.get(k, n) for k, n in done.items()}
            wanted = {}
            for member, n in done.items():
                k = next((m["key"] for m in ms if _uc(m["key"]) == _uc(member)), member)
                wanted[k] = max(0, now.get(k, 0) - n)
            if tree is not None:
                after = dict(now, **wanted)
                if not any(after.values()):
                    return None, "gone"
                for k, n in wanted.items():
                    if n:
                        left[part_key(lid, k)] = n
                return dict(item, counts=_changed_counts(item, wanted, base)), "taken"
            for k, n in wanted.items():
                if n:
                    left[part_key(lid, k)] = n
            # Marked, so the next read of the file settles it (settle_marked): one with nothing
            # left to print then leaves the queue (the review of the 70 series: it stayed with
            # every label at ×0, though all of it printed).
            return dict(item, counts=dict(overrides(item), **wanted), settle=True), "taken"

        what, _e = print_queue_store.change_location(key, change)
        if what == "gone":
            gone.append(key)
    return gone, left


def settle_marked():
    """Sets a print job took labels off while the locations file couldn't be read
    (take_parts marks them): once it reads, one with nothing left to print leaves the queue,
    as take_parts would have taken it off, and the rest lose the mark. A set the person left
    at ×0 carries no mark, and stays (Group 70c). Answers the entry keys that left; nothing
    while the file still can't be read."""
    marked = [i for i in print_queue_store.snapshot()[0] if isinstance(i, dict)
              and (i.get("type") or "spool") == "location" and i.get("settle") is True]
    if not marked:
        return []
    try:
        tree, sett = read()
    except Unread:
        return []
    gone = []
    for e in marked:
        lid = e.get("id")

        def change(item, lid=lid):
            if item is None or item.get("settle") is not True:
                return item, "same"
            ms = members(tree, lid)
            if not any(counts(item, tree, ms, sett).values()):
                return None, "gone"
            kept = dict(item)
            kept.pop("settle", None)
            return kept, "kept"

        what, _e = print_queue_store.change_location(entry_key(lid), change)
        if what == "gone":
            gone.append(entry_key(lid))
    if gone:
        names = _join([k.partition(":")[2] for k in gone])
        try:
            state.add_log_entry(f"🏷️ {state.esc(names)}: printed while FCC couldn't read the locations file, with "
                                f"nothing left to print, so {'it' if len(gone) == 1 else 'they'} left the print "
                                f"queue.", "INFO", "0dcaf0")
        except Exception:
            pass
    return gone


# --- the kinds list (⚙️ Settings, 📍 Location Label Sets) --------------------------

def kinds_tree(tree, setting_=None):
    """The kinds of the person's locations as a small tree (Derek's (a2), 2026-12-19): each
    kind under the kind most of its locations sit inside (never itself), a kind none of them
    sit inside at the top; the biggest branch first, kinds under one kind in alphabetical
    order; Slots under the kind holding most slots. [{kind, depth, count, inside: [[kind,
    n, parents], ...], alone, ids, choice}]: `n` of this kind sit inside `parents` locations
    of that kind; `choice` 'print' or 'leave'."""
    leave, leave_slots = setting_ if setting_ is not None else setting()
    kinds = {}
    for u, row in tree.by.items():
        k = str(row.get("Type") or "").strip() or NO_TYPE
        info = kinds.setdefault(k, {"count": 0, "inside": {}, "alone": 0, "ids": []})
        info["count"] += 1
        info["ids"].append(_lid(row))
        p = tree.parent.get(u)
        if p:
            pk = str(tree.by[p].get("Type") or "").strip() or NO_TYPE
            info["inside"][pk] = info["inside"].get(pk, 0) + 1
            info.setdefault("parents", {}).setdefault(pk, set()).add(p)
        else:
            info["alone"] += 1
    slot_boxes = {}
    for u, row in tree.by.items():
        n = slots_of(row)
        if n:
            k = str(row.get("Type") or "").strip() or NO_TYPE
            slot_boxes.setdefault(k, []).append((_lid(row), n))
    parent_of = {}
    for k, info in kinds.items():
        others = [(n, pk) for pk, n in info["inside"].items() if pk != k]
        best = max(others) if others else (0, None)
        parent_of[k] = best[1] if best[0] > info["alone"] else None
    # Two kinds that each mostly sit inside the other (Carts in Rows, Rows in Carts) would
    # hang under each other and under no top: the one of them with more locations goes to
    # the top (then the alphabetically first).
    for k in sorted(parent_of):
        path, u = [], k
        while u is not None and u not in path:
            path.append(u)
            u = parent_of.get(u)
        if u is not None:
            loop = path[path.index(u):]
            top = max(loop, key=lambda x: (kinds[x]["count"], [-ord(ch) for ch in x.lower()]))
            parent_of[top] = None
    if slot_boxes:
        holder = max(slot_boxes, key=lambda k: (sum(n for _b, n in slot_boxes[k]), k))
        parent_of[SLOTS_KIND] = holder
    children = {}
    for k, p in parent_of.items():
        children.setdefault(p, []).append(k)

    def size(k, seen=()):
        return 1 + sum(size(c, seen + (k,)) for c in children.get(k, []) if c not in seen)

    order = []

    def walk(k, d, seen):
        order.append((k, d))
        for c in sorted(children.get(k, []), key=lambda c: c.lower()):
            if c not in seen:
                walk(c, d + 1, seen | {c})

    for top in sorted(children.get(None, []), key=lambda k: (-size(k), k.lower())):
        walk(top, 0, {top})
    out = []
    for k, d in order:
        if k == SLOTS_KIND:
            boxes = sorted((b for blist in slot_boxes.values() for b in blist), key=lambda t: _nat(t[0]))
            out.append({"kind": SLOTS_KIND, "slots": True, "depth": d, "count": sum(n for _b, n in boxes),
                        "boxes": [[b, n] for b, n in boxes],
                        "box_kinds": sorted(slot_boxes), "choice": "leave" if leave_slots else "print"})
            continue
        info = kinds[k]
        out.append({"kind": k, "slots": False, "depth": d, "count": info["count"],
                    "inside": sorted(([pk, n, len(info["parents"][pk])] for pk, n in info["inside"].items()),
                                     key=lambda t: -t[1]),
                    "alone": info["alone"], "ids": sorted(info["ids"], key=_nat),
                    "choice": "leave" if k in leave else "print"})
    return out


MAX_KINDS = 200
_KIND_LOCK = threading.Lock()
MAX_KIND_LEN = 80


def set_kind(kind, choice, slots=False):
    """⚙️ Settings: the kind `kind` (or, with `slots`, every location's slots) starts at Print
    or Leave out in a set. Written straight into config.json through config_loader's merged
    write (the settings schema holds no list), never touching another key. Answers (ok,
    error, setting now)."""
    if choice not in CHOICES:
        raise ValueError("choice")
    # One change at a time: each reads the list, changes one kind and writes the whole list,
    # so two kinds changed at once lost one (the review of the 70 series).
    with _KIND_LOCK:
        return _set_kind(kind, choice, slots)


def _set_kind(kind, choice, slots):
    cfg = config_loader.load_config() or {}
    leave, _leave_slots = setting(cfg)
    if slots:
        changes = {LEAVE_SLOTS_SETTING: choice == "leave"}
    else:
        kind = str(kind or "").strip()
        if not kind or len(kind) > MAX_KIND_LEN:
            raise ValueError("kind")
        kinds = set(leave)
        if choice == "leave":
            kinds.add(kind)
        else:
            kinds.discard(kind)
        if len(kinds) > MAX_KINDS:
            raise ValueError("kinds")
        changes = {LEAVE_SETTING: sorted(kinds)}
    ok, err = config_loader._write_merged_config(changes)
    return ok, err, setting()
