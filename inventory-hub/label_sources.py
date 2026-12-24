"""The words of the labels FCC draws, read as the label CSVs read them (Group 70b).

A queued label ({type, id}: print_queue_store's item) becomes its label CSV rows, made by
labels_csv's own row functions, then its pictures (label_render): a spool, one spool label;
a filament, one swatch label; a location, its location label and, for a box of more than one
slot, one label per slot (the slots CSV's rows). So a label FCC draws says what P-touch's would
say for the same record.

One read of Spoolman's spools, one of its filaments and one of the locations file per call,
however many labels it draws. A record that isn't there any more is `gone` (the label CSV's
word for it); a read that fails raises `Unread`, in words, and draws nothing.

The look spool and filament labels print in is the ⚙️ Behavior setting "Label layout"
(`label_look`): Standard (layout R) or P-touch style, the copy of the P-touch templates (Group 70b,
D2 (c); named New look and Today's templates until Derek, 2026-12-24: "someone new might not
understand").
"""
import base64

import config_loader  # type: ignore
import label_render  # type: ignore
import label_sets  # type: ignore
import labels_csv  # type: ignore
import locations_db  # type: ignore
import spoolman_api  # type: ignore
import state  # type: ignore

LOOK_SETTING = "label_look"
LOOK_CHOICES = ["Standard", "P-touch style"]
DEFAULT_LOOK = "Standard"
_LOOK_OF = {"Standard": "r", "P-touch style": "copy"}
MAX_PREVIEW = 200        # labels one preview draws


class Unread(Exception):
    """A read FCC needs to draw these labels failed. `words` says which, for a person."""

    def __init__(self, words):
        Exception.__init__(self, words)
        self.words = words


def look():
    """The look spool and filament labels print in: 'r' (Standard) or 'copy' (P-touch style),
    from the Label layout setting; Standard for one that isn't set or isn't one of its
    choices."""
    try:
        value = (config_loader.load_config() or {}).get(LOOK_SETTING, DEFAULT_LOOK)
    except Exception:
        value = DEFAULT_LOOK
    return _LOOK_OF.get(value, "r")


def key_of(item):
    return f"{item.get('type') or 'spool'}:{item.get('id')}"


def parse_key(key):
    """A queue key ("spool:57", "filament:12", "location:SHELF-1"), or one label of a place
    ("part:SHELF-1|slot:BOX-1:2", as its window asks for each it shows), as a queue item, or
    None for one that isn't."""
    if not isinstance(key, str) or ":" not in key:
        return None
    kind, _, rid = key.partition(":")
    if kind in ("spool", "filament"):
        if not rid.isdigit() or not rid.isascii():
            return None
        rid = int(rid)
    elif kind == "part":
        if label_sets.split_part(rid) is None:
            return None
    elif kind != "location" or not rid.strip():
        return None
    return {"type": kind, "id": rid, "display": ""}


def _number(rid):
    """A spool's or a swatch's id as Spoolman's number: 57 and "57" are one label (the
    queue keeps a text id as a number since the review of Group 70b; a job made before
    then, or an older page's whole list, can still hold one as text)."""
    if isinstance(rid, str) and rid.strip().isascii() and rid.strip().isdigit():
        return int(rid.strip())
    return rid


class _Reads:
    """One call's reads, each made once, when first needed."""

    def __init__(self):
        self._spools = None
        self._filaments = None
        self._locations = None

    def _by_id(self, reader, what):
        rows, why = reader()
        if rows is None:
            # In words a person can read (the review of Group 70b: requests' own text
            # carried Spoolman's address, and a connect timeout's held an object's memory
            # address that changed at every ask, so give_back's "said once" never held
            # and a waiting job wrote the same warning at every ask). The full text goes
            # to hub.log.
            state.logger.warning(f"Labels: couldn't read the {what} from Spoolman: {why}")
            said = spoolman_api.refusal_words(why) or "Spoolman didn't answer."
            if said[-1] not in ".!?":
                said += "."
            raise Unread(f"FCC couldn't read the {what} from Spoolman, so it drew no labels: {said} "
                         f"Try again in a moment.")
        return {r["id"]: r for r in rows if isinstance(r, dict) and isinstance(r.get("id"), int)
                and not isinstance(r.get("id"), bool)}

    def spool(self, sid):
        sid = _number(sid)
        if self._spools is None:
            self._spools = self._by_id(lambda: spoolman_api.read_spool_list(allow_archived=True), "spools")
        return self._spools.get(sid)

    def filament(self, fid):
        fid = _number(fid)
        if self._filaments is None:
            self._filaments = self._by_id(spoolman_api.read_filament_list, "filaments")
        return self._filaments.get(fid)

    def location(self, lid):
        """(its locations.json row or None, whether the file holds rows at all)."""
        if self._locations is None:
            locations_db.forget_read_failure()
            try:
                rows = locations_db.load_locations_list()
                failed = locations_db.last_read_failed()
            except Exception as e:
                state.logger.error(f"Labels: couldn't read locations.json: {e}")
                rows, failed = [], True
            if failed:
                raise Unread("FCC couldn't read the locations file, so it drew no labels. "
                             "Try again in a moment.")
            lookup = {}
            for row in rows:
                if not isinstance(row, dict):
                    continue
                for k, v in row.items():          # the CSV's rule: the key in any case
                    if str(k).strip().lower() == "locationid":
                        lookup[str(v)] = row
                        break
            self._locations = lookup
        return self._locations.get(str(lid))


def rows_for(item, reads):
    """[(kind, CSV row)] for one queued label, or None when its record is gone."""
    kind = item.get("type") or "spool"
    rid = item.get("id")
    if kind == "spool":
        rec = reads.spool(rid)
        return None if rec is None else [("spool", labels_csv.spool_label_row(rec, rid))]
    if kind == "filament":
        rec = reads.filament(rid)
        return None if rec is None else [("filament", labels_csv.filament_label_row(rec, rid))]
    if kind == "part":
        # One label of a location's set (Group 70c): the location's own label, or one of its
        # slots' labels, as the label CSVs write it.
        got = label_sets.split_part(str(rid))
        member = label_sets.parse_member(got[1]) if got else None
        if member is None:
            return None
        lid = member[1]
        loc = reads.location(lid)
        name = labels_csv.location_label_name(lid, loc, ask_spoolman=False)
        row, slots = labels_csv.location_label_rows(str(lid), name, loc)
        if member[0] == "location":
            return [("location", row)]
        n = member[2]
        return [("slot", slots[n - 1])] if loc is not None and 1 <= n <= len(slots) else None
    loc = reads.location(rid)
    name = labels_csv.location_label_name(rid, loc, ask_spoolman=False)
    row, slots = labels_csv.location_label_rows(str(rid), name, loc)
    return [("location", row)] + [("slot", s) for s in slots]


def _draw_one(kind, row, look_):
    try:
        return label_render.draw(kind, row, look_)
    except label_render.DoesNotFit:
        label = label_render.draw(kind, row, "copy")
        label.cramped = "its words don't fit the Standard layout, so it is drawn in the P-touch style"
        return label


def draw(items, look_=None):
    """Draw queued labels: (drawn, gone). `drawn` is [(item, [Label])] in the items' order,
    `gone` [(key, why)] for a record that isn't there any more. Raises Unread when a read
    failed, label_render.Unavailable when labels can't be drawn here."""
    look_ = look_ or look()
    reads = _Reads()
    drawn, gone = [], []
    for item in items:
        rows = rows_for(item, reads)
        if rows is None:
            gone.append((key_of(item), "no longer in the locations file" if item.get("type") == "part"
                         else "no longer in Spoolman"))
            continue
        drawn.append((item, [_draw_one(kind, row, look_) for kind, row in rows]))
    return drawn, gone


def png_data_url(data):
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def describe(label, picture):
    """A label as the page or a helper reads it: its words about itself, and `picture` (the
    PNG bytes the caller chose: the print area, or the preview) as base64."""
    out = label.describe()
    out["png"] = base64.b64encode(picture).decode("ascii")
    return out
