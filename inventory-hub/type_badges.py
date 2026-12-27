"""The color of each location Type's badge (Group 71.5).

Derek, 2026-12-26: "maybe these colors should be customizable in settings, maybe?" and "I'm
thinking we should go ahead and just incorporate the color thing in settings in this round too".

config.json's `type_badge_colors` holds the colors a person picked in ⚙️ Settings' 🎨 Location
badge colors, {Type: '#rrggbb'}, and nothing for a Type left at its default: the defaults are the
page's own (window.typeBadgeLook, inv_core.js), which also works out a picked color's words and
edge. Every toolhead Type wears one color, and so do a room and a virtual room (`kind_of`).
Unassigned, Unknown and a location only Spoolman has are no kind of the person's and keep their
looks.

A picked color reaches the page on the rows of /api/locations (`add_colors`: a row's
`TypeColor`), so every browser draws it with the row, with no request of its own.

A value in the file that isn't one of ours (edited by hand) is read as no pick. No routes: they
are in routes_config_attrs.py (/api/type_badges).
"""
import re
import threading

import config_loader  # type: ignore
import locations_db  # type: ignore
import state  # type: ignore

SETTING = "type_badge_colors"
ROW_KEY = "TypeColor"           # on a row of /api/locations, only when its Type has a picked color
HEADS = "Tool Head"             # the one entry every toolhead Type shares

# The list's order: a printer beside its toolheads, whose shades go together; a person's own
# Types after these, by name.
ORDER = (locations_db.PRINTER_ROW_TYPE, HEADS, locations_db.DRYER_BOX_TYPE, locations_db.ROOM_TYPE,
         locations_db.WALL_TYPE, locations_db.ROW_TYPE, locations_db.SECTION_TYPE, "Shelf", "Cart",
         "Storage", "Sliding Drawer")
OWN_LISTS = frozenset({"Virtual", "Unknown", "Spoolman Native"})   # Unassigned's, Unknown's, and a location's only Spoolman has

UNREAD_WORDS = "FCC couldn't read the locations file, so it can't list your kinds of location. Try again in a moment."

_COLOR = re.compile(r"#[0-9a-f]{6}")
_LOCK = threading.Lock()


class Unread(Exception):
    """The locations file couldn't be read: `words` says so, for a person."""

    def __init__(self, words=UNREAD_WORDS):
        Exception.__init__(self, words)
        self.words = words


def kind_of(value):
    """The Type whose color a location of Type `value` wears, or '' when it has none to pick (no
    Type, or one of OWN_LISTS)."""
    kind = locations_db.canonical_type(value) if isinstance(value, str) else ""
    if kind in locations_db.TOOLHEAD_TYPES:
        return HEADS
    if kind == locations_db.VIRTUAL_ROOM_TYPE:
        return locations_db.ROOM_TYPE
    return "" if kind in OWN_LISTS else kind


def color_of(value):
    """'#rrggbb' in lower case, or None when `value` is no such color."""
    text = value.strip().lower() if isinstance(value, str) else ""
    return text if _COLOR.fullmatch(text) else None


def colors(cfg=None):
    """{kind: '#rrggbb'}: the picked ones. A person's own Type keeps the case it was picked in;
    `find` looks one up without case, as the location editor's Type list tells Types apart."""
    if cfg is None:
        try:
            cfg = config_loader.load_config() or {}
        except Exception:
            cfg = {}        # the defaults, never a location list that doesn't answer
    raw = cfg.get(SETTING)
    picked = {}
    for name, value in (raw.items() if isinstance(raw, dict) else ()):
        kind, color = kind_of(name), color_of(value)
        if kind and color and find(picked, kind) is None:
            picked[kind] = color
    return picked


def find(picked, kind):
    """The key of `picked` that is `kind`, case aside, or None."""
    low = kind.lower()
    return next((k for k in picked if k.lower() == low), None)


def add_colors(rows, picked=None):
    """Puts each row's picked color on it (ROW_KEY), and nothing on a row whose Type has none."""
    picked = colors() if picked is None else picked
    by_low = {k.lower(): c for k, c in picked.items()}
    for row in rows:
        if not isinstance(row, dict):
            continue
        row.pop(ROW_KEY, None)      # never one that came from the file
        color = by_low.get(kind_of(row.get("Type")).lower()) if by_low else None
        if color:
            row[ROW_KEY] = color
    return rows


def kinds():
    """What Settings lists: the kinds of the person's locations, and any with a picked color,
    each {kind, types, count, color}: `types` the Types its locations have (as the badges read),
    `color` the picked one or None. Raises Unread while the locations file can't be read."""
    rows, why = locations_db.load_locations_checked()
    if why is not None:
        state.logger.error(f"Badge colors: couldn't read locations.json: {why}")
        raise Unread()
    picked = colors()
    found = {}      # kind in lower case -> {kind, types, count}
    for row in rows:
        kind = kind_of(row.get("Type"))
        if not kind:
            continue
        one = found.setdefault(kind.lower(), {"kind": kind, "types": [], "count": 0})
        one["count"] += 1
        type_ = locations_db.canonical_type(row.get("Type"))
        if type_ not in one["types"]:
            one["types"].append(type_)
    for kind in picked:
        found.setdefault(kind.lower(), {"kind": kind, "types": [kind], "count": 0})
    place = {k.lower(): i for i, k in enumerate(ORDER)}
    listed = sorted(found.items(), key=lambda kv: (place.get(kv[0], len(ORDER)), kv[0]))
    by_low = {k.lower(): c for k, c in picked.items()}
    return [dict(one, types=sorted(one["types"], key=lambda t: (t != one["kind"], t)), color=by_low.get(low))
            for low, one in listed]


def set_color(kind, color):
    """Gives `kind` a color, or with None its default back. Written straight into config.json
    through config_loader's merged write, never touching another key. Answers (ok, error).
    ValueError for a kind with no color to pick or a value that is no color."""
    key = kind_of(kind)
    if not key:
        raise ValueError("kind")
    value = None if color is None else color_of(color)
    if color is not None and value is None:
        raise ValueError("color")
    # One change at a time: each reads the colors, changes one and writes them all back.
    with _LOCK:
        # From the file itself, or, when it can't be read, the last good copy the write below
        # mends it from: load_config may answer with FCC's defaults, and writing the colors back
        # from those would lose every other one.
        cfg = config_loader.load_config_raw()
        if cfg is None:
            cfg = config_loader._try_load_backup()
        if cfg is None:
            return False, "config.json couldn't be read, and there is no good copy of it"
        picked = colors(cfg)
        old = find(picked, key)
        if value is None and old is None:
            return True, None
        if old is not None and picked[old] == value:
            return True, None
        if old is not None:
            del picked[old]
        if value is not None:
            picked[key] = value
        return config_loader._write_merged_config({SETTING: picked})


def kind_words(kind):
    """How a sentence names a kind: "toolheads", else its Type."""
    key = kind_of(kind)
    return "toolheads" if key == HEADS else key
