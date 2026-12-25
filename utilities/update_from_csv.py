"""Write a spool CSV's edits back to Spoolman: the comment, the used weight and the extra fields.

The round trip: export_to_csv.py, edit its CSV, then this. The export writes a snapshot beside its
CSV (the CSV's name with .as-exported.json: each spool as it was exported), and each cell meets
three values here: the sheet's, the spool's as exported, and the spool's as Spoolman has it now
(Group 68's review, C1: compared with Spoolman alone, a cell the sheet left as it was wrote the
exported value back over a change made since, so a spool weighed or charged after the export got
its old used weight back):
  - a cell that still holds what was exported is no edit: Spoolman's value stays, whatever it is
    now (the run ends by counting those that changed in Spoolman since the export);
  - an edited cell is written while Spoolman still holds what was exported;
  - a cell edited in the sheet and changed in Spoolman since the export is listed, and not
    written: export again and redo that edit.
One PATCH per spool, carrying only the fields written (Spoolman merges a spool's `extra` key by key
since 0.22, so the others stay). Without its snapshot this script reads and writes nothing:
--exported names it when the CSV was saved under another name.

A sheet and its snapshot carry the same export token, the sheet in its last column, "Export (keep
as is)" (Group 68's check of the review fixes, J2: a snapshot of another export, named with
--exported, read the sheet's older values as edits, and wrote a print's charge back over). A sheet
without that column, a snapshot of another export, or one of another Spoolman than this run writes,
writes nothing; a row pasted in from another export is listed, not written. A row is written only
to the spool the export held under its SpoolID (J3: a SpoolID Spoolman had given to a new spool
after a delete, or one typed over, sent the row's edits to another spool): not when Spoolman's
spool of that number was registered at another time than the export's, when two rows have one
SpoolID, when the row's own Filament_id or registered cell isn't that spool's, or when its Export
cell names another spool. Each row's Export cell holds the token and that row's own spool number
("fcc-1a2b3c4d5e6f#57"), so a SpoolID typed over is seen whatever columns the sheet kept, two
spools made in one minute included (the end check of Group 68, A3: a sheet trimmed to the columns
being edited had no Filament_id or registered cell to check); a cell that names no spool writes
nothing for its row.

Excel 2013 saves many cells in its own look even when nothing in them was typed (J6): true as
TRUE, 1000.0 as 1000, 0042 as 42, a long number as 6.92257E+12, 2026-02-11 04:07:24 as 2/11/2026
4:07, a comment of 3-4 as 4-Mar. excel_renderings() reads those looks as the value exported; a look
it doesn't know reads as an edit, which the dry run lists first. Excel does the same to what you
type there: a comment typed as a bare number or date is saved in Excel's look, so give it a word
too, or set it in FCC.

What it writes (Group 68.1):
  - `comment` (a blank cell clears it);
  - `used_weight`;
  - `Extra: <key>` columns, each in its wire form by its type in Spoolman's field list
    (GET /api/v1/field/spool, read once): a text field as a JSON string, a number as a number.
    A blank cell leaves the field as it is: clear an extra field in FCC or in Spoolman.
What it never writes, only lists when the sheet changes it:
  - `location`, `archived`, and FCC's slot and trail fields (container_slot, physical_source,
    physical_source_slot, fcc_pre_*): a move or an archive goes through FCC, which keeps slots,
    trails and single-slot boxes right;
  - the other spool fields (remaining_weight, initial_weight, spool_weight, price, lot_nr,
    external_id);
  - an `Extra:` column Spoolman has no field for, and a cell it can't read for its field's type.
The other columns (the filament's and vendor's, the times) are the export's, and are ignored.

Dev's Spoolman by default (DEV_SPOOLMAN_URL, else the repo-root config.json, else dev's address);
--spoolman names another. Prod is refused before any request. A dry run unless --apply: it says
what it would write, and writes nothing.

    python utilities/update_from_csv.py <the edited CSV> [--apply] [--exported SNAPSHOT]
                                        [--spoolman URL]
"""
import argparse
import csv
import io
import json
import math
import os
import re
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import urlsplit

import requests

import project_config

READ_TIMEOUT = 30    # seconds: the spool list and the field list
WRITE_TIMEOUT = 15   # seconds: each spool's PATCH

# FCC's own spool fields: a move, an eject, an audit or Undo writes them. Kept equal to
# spoolman_api.SYSTEM_MANAGED_EXTRAS by tests/test_by_hand_scripts_68_1.py.
FCC_OWN_EXTRAS = frozenset({
    "container_slot", "physical_source", "physical_source_slot",
    "fcc_pre_archive_location", "fcc_pre_audit_location", "fcc_pre_box_location",
})
# Spool fields this script lists when the sheet changes them, and never writes.
LISTED_ONLY = ("remaining_weight", "initial_weight", "spool_weight", "price", "lot_nr", "external_id")
TO_FCC = ("location", "archived")


class CellError(ValueError):
    """A cell this script can't read for its field's type."""


def _read_list(url, what):
    """One GET answering a list, or None with what went wrong printed."""
    try:
        r = requests.get(url, timeout=READ_TIMEOUT)
    except requests.RequestException as e:
        print(f"❌ Couldn't reach Spoolman for {what}: {e}")
        return None
    if r.status_code != 200:
        print(f"❌ Spoolman answered HTTP {r.status_code} to {what}: {r.text[:200]}")
        return None
    try:
        data = r.json()
    except ValueError:
        print(f"❌ Spoolman's answer to {what} couldn't be read.")
        return None
    if not isinstance(data, list):
        print(f"❌ Spoolman's answer to {what} isn't a list.")
        return None
    return data


def read_snapshot(path):
    """The spools as export_to_csv.py exported them, by id, and the export's details: ({id: record},
    {"words": where and when, "token": the export's token, "spoolman": the Spoolman it read}), or
    (None, why) for a snapshot that isn't there or can't be read."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return None, f"{path} isn't there"
    except (OSError, ValueError) as e:
        return None, f"{path} couldn't be read ({e})"
    spools = data.get("spools") if isinstance(data, dict) else None
    if not isinstance(spools, dict):
        return None, f"{path} isn't an export snapshot"
    out = {}
    for key, rec in spools.items():
        try:
            sid = int(key)
        except (TypeError, ValueError):
            continue
        if isinstance(rec, dict):
            out[sid] = rec
    def text(key):
        val = data.get(key)
        return val.strip() if isinstance(val, str) and val.strip() else None

    return out, {"words": "exported from %s at %s" % (text("spoolman") or "?",
                                                      text("exported_at") or "?"),
                 "token": text("token"), "spoolman": text("spoolman")}


def read_sheet(path):
    """The sheet's rows and its column names, or (None, None) with why printed. The export writes
    UTF-8 with no byte-order mark, and Excel 2013 keeps that encoding while nothing typed in the
    sheet is outside plain English; it does save many cells in its own look (excel_renderings: Group
    68's check of the review fixes, J6, where these words said it saved the sheet back byte for
    byte). A letter typed there with an accent is saved in Windows' own code page, which no reading
    puts right beside the UTF-8 around it (Group 68's review, C2: it stopped with a traceback). A
    mark would be worse: Excel 2013 then saves every emoji and arrow as "?", silently."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        print(f"❌ Couldn't read the sheet: {e}. If it is open in Excel, close it there first. "
              f"Nothing was read or written.")
        return None, None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        line = raw[:e.start].count(b"\n") + 1
        print(f"❌ The sheet isn't UTF-8 text: line {line} holds a byte that isn't "
              f"({raw[e.start:e.end].hex()}). Excel 2013 saves a CSV in Windows' own code page, so a "
              f"letter or symbol typed there that isn't plain English (é, ü, —) can't be read back "
              f"beside the export's own. Type that edit in plain letters, or make it in FCC or in "
              f"Spoolman. Nothing was read or written.")
        return None, None
    reader = csv.DictReader(io.StringIO(text, newline=""))
    rows = list(reader)
    return rows, list(reader.fieldnames or ())


def _stored(raw):
    """An extra field's value as Spoolman stores it (JSON text), read."""
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return raw


def _number(text, kind):
    try:
        val = float(text)
    except ValueError:
        raise CellError(f"isn't a number: {text!r}")
    if not math.isfinite(val):
        raise CellError(f"isn't a number: {text!r}")
    if kind == "integer":
        if not val.is_integer():
            raise CellError(f"isn't a whole number: {text!r}")
        return int(val)
    return val


def sheet_value(cell, field):
    """A sheet cell read for its field's type (None for a blank cell). The export wrote each value
    as Spoolman stores it (a text field as "abc", quotes and all); a person may type abc."""
    text = (cell or "").strip()
    if text == "":
        return None
    kind = field.get("field_type")
    multi = bool(field.get("multi_choice"))
    if kind in ("text", "datetime") or (kind == "choice" and not multi):
        if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
            try:
                val = json.loads(text)
            except ValueError:
                val = None
            if isinstance(val, str):
                return val
        return text
    if kind in ("integer", "float"):
        return _number(text, kind)
    if kind == "boolean":
        if text.lower() in ("true", "false"):
            return text.lower() == "true"
        raise CellError(f"isn't true or false: {text!r}")
    if kind == "choice":  # several choices
        if text.startswith("["):
            try:
                val = json.loads(text)
            except ValueError:
                raise CellError(f"isn't a list: {text!r}")
            if not isinstance(val, list) or not all(isinstance(v, str) for v in val):
                raise CellError(f"isn't a list of choices: {text!r}")
            return val
        return [part.strip() for part in text.split(",") if part.strip()]
    if kind in ("integer_range", "float_range"):
        try:
            val = json.loads(text)
        except ValueError:
            raise CellError(f"isn't a range such as [1, 2]: {text!r}")
        if not (isinstance(val, list) and len(val) == 2
                and all(v is None or (isinstance(v, (int, float)) and not isinstance(v, bool))
                        for v in val)):
            raise CellError(f"isn't a range such as [1, 2]: {text!r}")
        return val
    raise CellError(f"has a field type this script doesn't know: {kind!r}")


def _same(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 1e-9
    return a == b


def _same_grams(a, b):
    return abs(a - b) <= 0.05


def _text(val):
    return "" if val is None else str(val).strip()


def _float_or_none(text):
    text = _text(text)
    if text == "":
        return None
    val = float(text)
    if not math.isfinite(val):
        raise ValueError(text)
    return val


def _archived(text):
    text = _text(text).lower()
    if text in ("true", "1", "yes"):
        return True
    if text in ("false", "0", "no", ""):
        return False
    raise CellError(f"isn't true or false: {text!r}")


# --- Excel's own look of a cell (Group 68's check of the review fixes, J6) -------------------------

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_PLAIN_NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")
_SCI_NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)[eE][+-]?\d+$")
_DATE_TIME = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2}) (\d{1,2}):(\d{2})(?::(\d{2}))?$")
_ISO_DATE = re.compile(r"^(\d{4})([-/])(\d{1,2})\2(\d{1,2})$")
_US_DATE = re.compile(r"^(\d{1,2})[-/](\d{1,2})[-/](\d{4}|\d{1,2})$")
_MONTH_DAY = re.compile(r"^(\d{1,2})[-/](\d{1,2})$")
_MONTH_YEAR = re.compile(r"^(\d{1,2})[-/](\d{4})$")
_NAMED_MONTH_DAY = re.compile(r"^([A-Za-z]{3}) (\d{1,2})$")
_TIME = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$")


def _sci(value, places, trim):
    """A number in Excel's scientific look with `places` decimals (6.92257E+12), its trailing zeros
    dropped with `trim` (8.821E+13)."""
    sign = "-" if value < 0 else ""
    value = abs(value)
    exp = value.adjusted() if value else 0
    step = Decimal(1).scaleb(-places)
    mant = value.scaleb(-exp).quantize(step, rounding=ROUND_HALF_UP)
    if mant >= 10:
        mant = (mant / 10).quantize(step, rounding=ROUND_HALF_UP)
        exp += 1
    text = format(mant, "f")
    if trim and "." in text:
        text = text.rstrip("0").rstrip(".")
    return f"{sign}{text}E{'+' if exp >= 0 else '-'}{abs(exp):02d}"


def _excel_general(value):
    """Excel's General look for a number: a whole number of up to 11 digits as it is, a longer one
    as 6.92257E+12, a decimal in 11 characters at most with its trailing zeros dropped; None under
    0.0001, a look this script doesn't model."""
    sign = "-" if value < 0 else ""
    value = abs(value)
    if value == 0:
        return "0"
    if value == value.to_integral_value():
        digits = str(int(value))
        return sign + (digits if len(digits) <= 11 else _sci(value, 5, True))
    if value < Decimal("0.0001"):
        return None
    places = 11 - (len(str(int(value))) if value >= 1 else 1) - 1
    if places <= 0:
        whole = value.quantize(Decimal(1), rounding=ROUND_HALF_UP)
        return _excel_general(-whole if sign else whole)
    shown = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return sign + format(shown, "f").rstrip("0").rstrip(".")


def _a_date(year, month, day):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def excel_renderings(text):
    """`text`, and what Excel 2013 (US English) saves in its place when a sheet holding it is opened
    and saved as CSV with nothing typed in that cell (Group 68's check of the review fixes, J6: an
    untouched export came back with 25 columns rewritten, and a comment of 3-4 as 4-Mar, or of 0042
    as 42, was then written to Spoolman as the person's edit). Excel reads a cell as true / false,
    a number or a date where it can: true as TRUE, 0042 as 42, 1000.0 as 1000, 6922572262188 as
    6.92257E+12, 1e3 as 1.00E+03, 2026-02-11 04:07:24 as 2/11/2026 4:07 (or 4:08, from 30 seconds),
    2026-02-11 as 2/11/2026, 3-4 as 4-Mar, 03/04/26 as 3/4/2026, 04:07 as 4:07, and (the end check of
    Group 68, A4, measured on this PC's Excel 2013) 2026/02/11 as 2/11/2026, 1/2/3 as 1/2/2003, 12-2025
    as Dec-25 and Mar 4 as 4-Mar. Any other look Excel gives a cell (a percentage, money, a fraction,
    a month's name written out in full, a day before its month's name, a formula) reads as an edit,
    which the dry run lists before anything is written."""
    text = (text or "").strip()
    out = {text}
    low = text.lower()
    if low in ("true", "false"):
        out.add(low.upper())
        return out
    if _PLAIN_NUMBER.match(text):
        shown = _excel_general(Decimal(text))
        if shown is not None:
            out.add(shown)
        return out
    if _SCI_NUMBER.match(text):
        out.add(_sci(Decimal(text), 2, False))
        return out
    m = _DATE_TIME.match(text)
    if m:
        year, month, day, hour, minute = (int(g) for g in m.groups()[:5])
        second = int(m.group(6) or 0)
        if _a_date(year, month, day) and hour < 24 and minute < 60 and second < 60:
            when = datetime(year, month, day, hour, minute, second)
            for t in (when, when + timedelta(seconds=30)):
                out.add(f"{t.month}/{t.day}/{t.year} {t.hour}:{t.minute:02d}")
        return out
    m = _ISO_DATE.match(text)
    if m:
        year, month, day = int(m.group(1)), int(m.group(3)), int(m.group(4))
        if _a_date(year, month, day):
            out.add(f"{month}/{day}/{year}")
        return out
    m = _US_DATE.match(text)
    if m:
        month, day, y = int(m.group(1)), int(m.group(2)), m.group(3)
        year = int(y) if len(y) == 4 else (2000 + int(y) if int(y) < 30 else 1900 + int(y))
        if _a_date(year, month, day):
            out.add(f"{month}/{day}/{year}")
        return out
    m = _MONTH_DAY.match(text)
    if m:
        month, day = int(m.group(1)), int(m.group(2))
        if _a_date(2000, month, day):   # Excel gives it this year; 2000 lets 2-29 through
            out.add(f"{day}-{_MONTHS[month - 1]}")
        return out
    m = _MONTH_YEAR.match(text)
    if m:
        month, year = int(m.group(1)), int(m.group(2))
        if 1 <= month <= 12 and 1900 <= year <= 9999:
            out.add(f"{_MONTHS[month - 1]}-{year % 100:02d}")
        return out
    m = _NAMED_MONTH_DAY.match(text)
    if m:
        name, day = m.group(1).capitalize(), int(m.group(2))
        if name in _MONTHS and _a_date(2000, _MONTHS.index(name) + 1, day):
            out.add(f"{day}-{name}")
        return out
    m = _TIME.match(text)
    if m:
        hour, minute, second = int(m.group(1)), int(m.group(2)), m.group(3)
        if hour < 24 and minute < 60 and (second is None or int(second) < 60):
            out.add(f"{hour}:{minute:02d}" + (f":{int(second):02d}" if second is not None else ""))
    return out


# --- which spool a row is, and which export (Group 68's check of the review fixes, J2 / J3) -------

_SHEET_TIMES = (
    ("%Y-%m-%d %H:%M:%S", "second"), ("%Y-%m-%d %H:%M", "minute"), ("%Y-%m-%d", "day"),
    ("%m/%d/%Y %H:%M:%S", "second"), ("%m/%d/%Y %H:%M", "minute"), ("%m/%d/%Y", "day"),
    ("%m/%d/%Y %I:%M:%S %p", "second"), ("%m/%d/%Y %I:%M %p", "minute"), ("%m/%d/%y %H:%M", "minute"),
    ("%d/%m/%Y %H:%M:%S", "second"), ("%d/%m/%Y %H:%M", "minute"), ("%d/%m/%Y", "day"),
    ("%d/%m/%y %H:%M", "minute"), ("%d.%m.%Y %H:%M:%S", "second"), ("%d.%m.%Y %H:%M", "minute"),
    ("%d.%m.%Y", "day"),
)


def _shown(raw):
    """A Spoolman time as the export writes it in the sheet: 2026-02-11 04:07:24."""
    return _text(raw)[:19].replace("T", " ")


def _instant(raw):
    """A Spoolman time read, in UTC to the second, or None."""
    try:
        when = datetime.fromisoformat(_text(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is not None:
        when = when.astimezone(timezone.utc).replace(tzinfo=None)
    return when.replace(microsecond=0)


def same_time(cell, raw):
    """Whether a sheet's time cell shows Spoolman's time `raw`: True, False, or None for a cell this
    script can't read as a time. The cell is read in the export's own look, in Excel's, and in a few
    other countries' (to the minute, or the day, where the cell shows no more)."""
    shown = _shown(raw)
    try:
        when = datetime.strptime(shown, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    cell = _text(cell)
    if cell in excel_renderings(shown):
        return True
    read = False
    for fmt, grain in _SHEET_TIMES:
        try:
            seen = datetime.strptime(cell, fmt)
        except ValueError:
            continue
        read = True
        if grain == "second" and seen == when:
            return True
        if grain == "minute" and seen in (when.replace(second=0),
                                          (when + timedelta(seconds=30)).replace(second=0)):
            return True
        if grain == "day" and seen.date() == when.date():
            return True
    return False if read else None


def _cell(row, name):
    """A row's cell under the column `name`, in any case, stripped ("" when it has none)."""
    for key, val in row.items():
        if key and key.strip().lower() == name.lower():
            return _text(val)
    return ""


def _row_id(row):
    """A row's SpoolID as a number, or None."""
    try:
        return int(_text(row.get("SpoolID") or row.get("id")))
    except ValueError:
        return None


def _export_cell(val):
    """An Export cell's two parts: the export's token and the spool number its row was exported
    with ("fcc-1a2b3c4d5e6f#57" -> ("fcc-1a2b3c4d5e6f", "57"); a cell with no '#' names none)."""
    token, _hash, sid = _text(val).partition("#")
    return token.strip(), sid.strip()


def same_spoolman(a, b):
    """Whether two addresses name one Spoolman: scheme, host and port compared without case, a
    default port and a trailing slash read as left out."""
    def key(url):
        parts = urlsplit(url.strip())
        scheme = parts.scheme.lower()
        port = parts.port or {"http": 80, "https": 443}.get(scheme)
        return scheme, (parts.hostname or "").lower(), port, parts.path.rstrip("/")

    if not a or not b:
        return False
    try:
        return key(a) == key(b)
    except ValueError:
        return a.strip().rstrip("/") == b.strip().rstrip("/")


def sheet_refusal(rows, headers, meta, snap_path, spoolman_url):
    """Why a sheet may not be written with this snapshot to this Spoolman, or None (Group 68's check
    of the review fixes, J2): it has no Export column, its rows hold another export's token, or the
    snapshot read another Spoolman."""
    column = project_config.EXPORT_COLUMN
    if column not in (headers or ()):
        return (f"The sheet has no “{column}” column, which ties it to the export it came from. "
                f"Export again, and keep that column as it is while you edit.")
    tokens = sorted({_export_cell(row.get(column))[0] for row in rows} - {""})
    if rows and meta["token"] not in tokens:
        return (f"This sheet and {snap_path} come from different exports (the sheet's "
                f"{', '.join(tokens) or 'Export cells are empty'}, the snapshot's {meta['token']}), "
                f"so the snapshot can't tell your edits from changes made in Spoolman since. Name "
                f"this sheet's own snapshot with --exported, or export again and redo the edits.")
    if not same_spoolman(meta["spoolman"], spoolman_url):
        return (f"This sheet was exported from {meta['spoolman'] or 'a Spoolman its snapshot does not name'}, "
                f"and this run would write {spoolman_url}: a snapshot tells your edits from changes "
                f"made since only in the Spoolman it was read from. Export from {spoolman_url} and "
                f"redo the edits.")
    return None


def not_this_spool(row, spool, exported):
    """Why a row may not be written to the spool Spoolman has under its SpoolID now, or None (Group
    68's check of the review fixes, J3: rows were matched by their SpoolID cell alone, so a number
    Spoolman had given to a new spool after a delete, or a SpoolID typed over, sent a row's edits to
    another spool). Spoolman's spool must be the export's (registered at the same time), and the
    row's own Filament_id and registered cells must be that spool's."""
    sid = spool.get("id")
    was, now = exported.get("registered"), spool.get("registered")
    if _text(was) and _text(now):
        a, b = _instant(was), _instant(now)
        if a is not None and b is not None:
            moved = a != b
        else:
            moved = _text(was) != _text(now)
        if moved:
            return (f"Spoolman's #{sid} was registered {_shown(now)}, and the export's #{sid} "
                    f"{_shown(was)}, so the number now names another spool")
    cell, fid = _cell(row, "Filament_id"), exported.get("filament_id")
    if cell and fid is not None:
        try:
            differs = float(cell) != float(fid)
        except (TypeError, ValueError):
            differs = cell != _text(fid)
        if differs:
            return (f"this row's Filament_id is {cell}, and the export's #{sid} was on filament "
                    f"#{fid}, so the row may be another spool's, its SpoolID typed over (this script "
                    f"never changes a spool's filament)")
    cell = _cell(row, "registered")
    if cell and _text(was) and same_time(cell, was) is False:
        return (f"this row's registered is {cell}, and the export's #{sid} was registered "
                f"{_shown(was)}, so the row may be another spool's, its SpoolID typed over")
    return None


def _meet(new, was, now, same):
    """How a sheet's cell meets its spool as exported (`was`) and as Spoolman has it now (`now`):
    "as exported" (no edit, and no change since), "kept" (no edit; Spoolman changed it since, and
    its value stays), "write", "already" (edited to what Spoolman holds now) or "both" (edited, and
    changed in Spoolman since the export: not written)."""
    if same(new, was):
        return "as exported" if same(now, was) else "kept"
    if same(now, was):
        return "write"
    if same(new, now):
        return "already"
    return "both"


def _both_words(name, new, was, now):
    return (f"{name} {new}: not written: it changed in Spoolman since the export ({was} → {now}); "
            f"export again and redo this edit")


def plan_row(row, spool, fields, exported):
    """What a row would write to its spool and what it lists: (payload, said, listed, kept,
    clashes). `exported` is the spool as the snapshot holds it; `kept` counts the cells Spoolman
    changed since the export that the sheet left as exported (their values stay), `clashes` the
    cells changed in both (listed, not written)."""
    payload, said, listed = {}, [], []
    kept = clashes = 0
    columns = {k.strip().lower(): k for k in row if k and not k.startswith("Extra:")}

    if "comment" in columns:
        new = _text(row[columns["comment"]])
        was, now = _text(exported.get("comment")), _text(spool.get("comment"))
        if new in excel_renderings(was):
            new = was   # what was exported, in Excel's look: no edit (J6)
        how = _meet(new, was, now, lambda a, b: a == b)
        if how == "write":
            payload["comment"] = new
            said.append(f"comment {now!r} → {new!r}")
        elif how == "both":
            clashes += 1
            listed.append(_both_words("comment", repr(new), repr(was), repr(now)))
        elif how == "kept":
            kept += 1

    if "used_weight" in columns:
        cell = row[columns["used_weight"]]
        try:
            new = _float_or_none(cell)
        except ValueError:
            listed.append(f"used_weight {cell!r} isn't a number: not written")
            new = None
        else:
            if new is None and exported.get("used_weight") is not None:
                listed.append("used_weight emptied in the sheet: not written")
        if new is not None:
            was = float(exported.get("used_weight") or 0)
            now = float(spool.get("used_weight") or 0)
            how = _meet(new, was, now, _same_grams)
            if how == "write":
                payload["used_weight"] = new
                said.append(f"used_weight {now:g} → {new:g}")
            elif how == "both":
                clashes += 1
                listed.append(_both_words("used_weight", f"{new:g}", f"{was:g}", f"{now:g}"))
            elif how == "kept":
                kept += 1

    for name in TO_FCC:
        if name not in columns:
            continue
        cell = row[columns[name]]
        try:
            if name == "archived":
                new, was = _archived(cell), bool(exported.get("archived"))
            else:
                new, was = _text(cell), _text(exported.get(name))
                if new in excel_renderings(was):
                    new = was
        except CellError as e:
            listed.append(f"{name} {e}: not written")
            continue
        if new != was:
            listed.append(f"{name} {was!r} → {new!r}: not written; change it in FCC")

    for name in LISTED_ONLY:
        if name not in columns:
            continue
        cell, was = _text(row[columns[name]]), exported.get(name)
        if cell == "" or cell in excel_renderings(_text(was)):
            continue
        try:
            differs = abs(float(cell) - float(was)) > 0.05 if was is not None else True
        except (TypeError, ValueError):
            differs = cell != _text(was)
        if differs:
            listed.append(f"{name} {_text(was)!r} → {cell!r}: not written by this script")

    exported_extra = exported.get("extra") or {}
    stored_extra = spool.get("extra") or {}
    extra = {}
    for col, cell in row.items():
        if not col or not col.startswith("Extra:"):
            continue
        key = col[len("Extra:"):].strip()
        if not key:
            continue
        text = (cell or "").strip()
        raw_was = exported_extra.get(key)
        field = fields.get(key)
        was, now = _stored(raw_was), _stored(stored_extra.get(key))
        if text in excel_renderings(_text(raw_was)):   # as exported, as it was or in Excel's look
            if field is not None and key not in FCC_OWN_EXTRAS and not _same(now, was):
                kept += 1
            continue
        if text == "":
            listed.append(f"Extra: {key} emptied in the sheet: not cleared (a blank cell clears "
                          f"nothing: clear it in FCC or in Spoolman)")
            continue
        if key in FCC_OWN_EXTRAS:
            if text != _text(was):
                listed.append(f"Extra: {key} → {text!r}: FCC's own field, not written; "
                              f"move the spool in FCC")
            continue
        if field is None:
            listed.append(f"Extra: {key}: Spoolman has no spool field of that name; not written")
            continue
        try:
            new = sheet_value(text, field)
        except CellError as e:
            listed.append(f"Extra: {key} {e}: not written")
            continue
        how = _meet(new, was, now, _same)
        if how == "write":
            extra[key] = json.dumps(new, ensure_ascii=False)
            said.append(f"Extra: {key} {now!r} → {new!r}")
        elif how == "both":
            clashes += 1
            listed.append(_both_words(f"Extra: {key}", repr(new), repr(was), repr(now)))
        elif how == "kept":
            kept += 1
    if extra:
        payload["extra"] = extra
    return payload, said, listed, kept, clashes


def main(argv=None):
    project_config.safe_console()
    ap = argparse.ArgumentParser(description="Write a spool CSV's edits back to Spoolman "
                                             "(a dry run unless --apply).")
    ap.add_argument("csv_path", help="the edited CSV (export_to_csv.py's, with a SpoolID column)")
    ap.add_argument("--apply", action="store_true", help="write the changes (without it, a dry run)")
    ap.add_argument("--exported", help="the snapshot export_to_csv.py wrote beside the CSV (default: "
                                       "the CSV's own name with .as-exported.json)")
    ap.add_argument("--spoolman", help="the Spoolman to write (default: dev's; never prod)")
    args = ap.parse_args(argv)

    spoolman_url = project_config.choose_spoolman(args.spoolman, writes=True)
    if not os.path.isfile(args.csv_path):
        print(f"❌ No such file: {args.csv_path}")
        return 1
    snap_path = args.exported or project_config.snapshot_path(args.csv_path)
    exported, meta = read_snapshot(snap_path)
    if exported is None:
        print(f"❌ No export snapshot for this sheet: {meta}. export_to_csv.py writes one beside its "
              f"CSV, and this script needs it to tell your edits from changes made in Spoolman since "
              f"the export (without it, a spool weighed or charged since would get its old weight "
              f"back). Name it with --exported, or export again and redo the edits. Nothing was "
              f"read or written.")
        return 1
    if not meta["token"]:
        print(f"❌ {snap_path} has no export token, so this script can't tell whether it belongs to "
              f"this sheet. Export again and redo the edits. Nothing was read or written.")
        return 1
    rows, headers = read_sheet(args.csv_path)
    if rows is None:
        return 1
    refusal = sheet_refusal(rows, headers, meta, snap_path, spoolman_url)
    if refusal:
        print(f"❌ {refusal} Nothing was read or written.")
        return 1
    print(f"Sheet: {os.path.abspath(args.csv_path)} ({len(rows)} rows), {meta['words']}")
    print("Writing the changes." if args.apply else "Dry run: nothing is written (--apply writes).")

    field_list = _read_list(f"{spoolman_url}/api/v1/field/spool", "its spool fields")
    if field_list is None:
        return 1
    fields = {f.get("key"): f for f in field_list if isinstance(f, dict) and f.get("key")}
    spool_list = _read_list(f"{spoolman_url}/api/v1/spool?allow_archived=true", "its spool list")
    if spool_list is None:
        return 1
    spools = {s.get("id"): s for s in spool_list if isinstance(s, dict)}

    times = {}
    for row in rows:
        sid = _row_id(row)
        if sid is not None:
            times[sid] = times.get(sid, 0) + 1
    said_twice = set()
    token, column = meta["token"], project_config.EXPORT_COLUMN
    changed = written = failed = no_id = kept = clashes = refused = 0
    for row in rows:
        sid = _row_id(row)
        if sid is None:
            no_id += 1
            continue
        if times[sid] > 1:
            refused += 1
            if sid not in said_twice:
                said_twice.add(sid)
                print(f"#{sid}: {times[sid]} rows of the sheet have this SpoolID, so none of them is "
                      f"written: one of their SpoolIDs may have been typed over")
            continue
        row_cell = _text(row.get(column))
        row_token, named = _export_cell(row_cell)
        if row_token != token:
            refused += 1
            print(f"#{sid}: this row came from another export (its “{column}” cell holds "
                  f"{row_cell or 'nothing'}, this export's {token}), so the snapshot doesn't hold "
                  f"its values as exported; not written")
            continue
        spool = spools.get(sid)
        if spool is None:
            print(f"#{sid}: Spoolman has no spool #{sid}; skipped")
            continue
        as_exported = exported.get(sid)
        if as_exported is None:
            print(f"#{sid}: not in the export's snapshot, so this script can't tell your edits from "
                  f"changes made in Spoolman since; not written")
            continue
        why = not_this_spool(row, spool, as_exported)
        if why:
            refused += 1
            print(f"#{sid}: {why}; not written")
            continue
        if named != str(sid):
            # The end check of Group 68 (A3): with the Filament_id and registered columns trimmed
            # away, or two spools made in one minute, the checks above can't see a SpoolID typed over.
            refused += 1
            if named:
                print(f"#{sid}: this row's “{column}” cell says it is #{named}'s row, so its SpoolID "
                      f"may have been typed over; not written")
            else:
                print(f"#{sid}: this row's “{column}” cell names no spool (it holds {row_cell}), so "
                      f"this script can't tell whether its SpoolID was typed over; not written. "
                      f"Export again, and keep that column as it is while you edit.")
            continue
        payload, said, listed, row_kept, row_clashes = plan_row(row, spool, fields, as_exported)
        kept += row_kept
        clashes += row_clashes
        for line in listed:
            print(f"#{sid}: {line}")
        if not payload:
            continue
        changed += 1
        print(f"#{sid}: " + "; ".join(said))
        if not args.apply:
            continue
        try:
            r = requests.patch(f"{spoolman_url}/api/v1/spool/{sid}", json=payload,
                               timeout=WRITE_TIMEOUT)
        except requests.RequestException as e:
            failed += 1
            print(f"   ❌ no answer: {e} (it may have saved: check #{sid} before writing it again)")
            continue
        if r.status_code == 200:
            written += 1
        else:
            failed += 1
            print(f"   ❌ Spoolman answered HTTP {r.status_code}: {r.text[:200]}")

    if no_id:
        print(f"{no_id} row(s) have no SpoolID this script can read; skipped.")
    if refused:
        print(f"{refused} row(s) not written: they may not be the spool their SpoolID names, or came "
              f"from another export (the lines above say which).")
    if kept:
        print(f"{kept} cell(s) changed in Spoolman since the export and not in the sheet: left as "
              f"Spoolman has them.")
    if clashes:
        print(f"{clashes} cell(s) changed in the sheet and in Spoolman since the export: not written "
              f"(listed above). Export again and redo those edits.")
    if args.apply:
        print(f"Wrote {written} of {changed} changed spool(s) to {spoolman_url}"
              + (f"; {failed} failed." if failed else "."))
        return 1 if failed else 0
    print(f"Dry run: {changed} spool(s) would change in {spoolman_url}. Nothing was written; "
          f"run again with --apply to write them.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
