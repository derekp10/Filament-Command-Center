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
    """The spools as export_to_csv.py exported them, by id, and where and when: ({id: record},
    words), or (None, why) for a snapshot that isn't there or can't be read."""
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
    return out, "exported from %s at %s" % (data.get("spoolman") or "?", data.get("exported_at") or "?")


def read_sheet(path):
    """The sheet's rows, or None with why printed. The export writes UTF-8 with no byte-order mark,
    which Excel 2013 saves back byte for byte while nothing in it is typed outside plain English;
    a letter typed there with an accent is saved in Windows' own code page, which no reading puts
    right beside the UTF-8 around it (Group 68's review, C2: it stopped with a traceback). A mark
    would be worse: Excel 2013 then saves every emoji and arrow as "?", silently."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        print(f"❌ Couldn't read the sheet: {e}. If it is open in Excel, close it there first. "
              f"Nothing was read or written.")
        return None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        line = raw[:e.start].count(b"\n") + 1
        print(f"❌ The sheet isn't UTF-8 text: line {line} holds a byte that isn't "
              f"({raw[e.start:e.end].hex()}). Excel 2013 saves a CSV in Windows' own code page, so a "
              f"letter or symbol typed there that isn't plain English (é, ü, —) can't be read back "
              f"beside the export's own. Type that edit in plain letters, or make it in FCC or in "
              f"Spoolman. Nothing was read or written.")
        return None
    return list(csv.DictReader(io.StringIO(text, newline="")))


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
        except CellError as e:
            listed.append(f"{name} {e}: not written")
            continue
        if new != was:
            listed.append(f"{name} {was!r} → {new!r}: not written; change it in FCC")

    for name in LISTED_ONLY:
        if name not in columns:
            continue
        cell, was = _text(row[columns[name]]), exported.get(name)
        if cell == "":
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
        if text == _text(raw_was):            # as exported, letter for letter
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
    exported, source = read_snapshot(args.exported or project_config.snapshot_path(args.csv_path))
    if exported is None:
        print(f"❌ No export snapshot for this sheet: {source}. export_to_csv.py writes one beside its "
              f"CSV, and this script needs it to tell your edits from changes made in Spoolman since "
              f"the export (without it, a spool weighed or charged since would get its old weight "
              f"back). Name it with --exported, or export again and redo the edits. Nothing was "
              f"read or written.")
        return 1
    rows = read_sheet(args.csv_path)
    if rows is None:
        return 1
    print(f"Sheet: {os.path.abspath(args.csv_path)} ({len(rows)} rows), {source}")
    print("Writing the changes." if args.apply else "Dry run: nothing is written (--apply writes).")

    field_list = _read_list(f"{spoolman_url}/api/v1/field/spool", "its spool fields")
    if field_list is None:
        return 1
    fields = {f.get("key"): f for f in field_list if isinstance(f, dict) and f.get("key")}
    spool_list = _read_list(f"{spoolman_url}/api/v1/spool?allow_archived=true", "its spool list")
    if spool_list is None:
        return 1
    spools = {s.get("id"): s for s in spool_list if isinstance(s, dict)}

    changed = written = failed = no_id = kept = clashes = 0
    for row in rows:
        raw_id = _text(row.get("SpoolID") or row.get("id"))
        try:
            sid = int(raw_id)
        except ValueError:
            no_id += 1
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
