"""Export every spool to a CSV: one row per spool, with its filament's and vendor's fields.

Reads only. Dev's Spoolman by default (DEV_SPOOLMAN_URL, else the repo-root config.json, else dev's
address); --spoolman names another; prod only with --prod (Group 68.1: nothing else aims it at
prod). Archived spools are left out unless --archived. The CSV goes to --out, else config.json's
export_directory, else the current folder.

    python utilities/export_to_csv.py [--archived] [--out FOLDER] [--spoolman URL | --prod]

Its CSV is what update_from_csv.py reads back after an edit, with the snapshot written beside it
(the CSV's name with .as-exported.json: each spool as exported, less its filament but for the
filament's id), by which the update tells a person's edits from changes made in Spoolman since
(Group 68's review, C1). Keep the two together. Every row's last column, "Export (keep as is)",
holds the export's token and that row's own spool number ("fcc-1a2b3c4d5e6f#57"), and the snapshot
holds the token: the update writes a sheet only with its own export's snapshot (Group 68's check of
the review fixes, J2), and a row only to the spool its cell names, so a SpoolID typed over is seen
whatever columns the sheet kept (the end check of Group 68, A3). An export never writes over
another: a second one in the same minute takes the name with _2.
"""
import argparse
import csv
import json
import os
import secrets
from datetime import datetime

import requests

import project_config

TIMEOUT = 30   # seconds; one read of every spool


def fetch_all_spools(spoolman_url, archived=False):
    """Every spool Spoolman has (archived ones only when asked), or None when it can't be read."""
    params = {"allow_archived": "true"} if archived else None
    try:
        r = requests.get(f"{spoolman_url}/api/v1/spool", params=params, timeout=TIMEOUT)
    except requests.RequestException as e:
        print(f"❌ Couldn't reach Spoolman: {e}")
        return None
    if r.status_code != 200:
        print(f"❌ Spoolman answered HTTP {r.status_code} to the spool list: {r.text[:200]}")
        return None
    try:
        spools = r.json()
    except ValueError:
        print("❌ Spoolman's spool list couldn't be read.")
        return None
    if not isinstance(spools, list):
        print("❌ Spoolman's spool list isn't a list.")
        return None
    return spools


def as_exported(spools, spoolman_url, when, token):
    """The snapshot of an export: each spool as exported, less its filament (its id kept as
    filament_id), by id (as text), with the Spoolman it came from, when, and the export's token,
    which every row of its CSV holds too, with its own spool number (project_config.EXPORT_COLUMN:
    "fcc-1a2b3c4d5e6f#57"). The update reads the token
    to know a sheet's own snapshot, and filament_id and registered to know a row's spool (Group 68's
    check of the review fixes, J2 / J3)."""
    def record(spool):
        rec = {k: v for k, v in spool.items() if k != "filament"}
        fil = spool.get("filament")
        if isinstance(fil, dict) and fil.get("id") is not None:
            rec["filament_id"] = fil["id"]
        return rec

    return {"format": 2, "token": token, "spoolman": spoolman_url, "exported_at": when,
            "spools": {str(s["id"]): record(s)
                       for s in spools if isinstance(s, dict) and s.get("id") is not None}}


def _remove_quietly(path):
    try:
        os.remove(path)
    except OSError:
        pass


def flatten_spool(spool):
    """One CSV row from a spool: its own fields, then Extra: <key>, Filament_<key>,
    Filament_Extra: <key> and Vendor_<key>."""
    row = {}

    # 1. The spool's own fields
    for key, val in spool.items():
        if key == "id":
            row["SpoolID"] = val  # "ID" first in a CSV makes Excel read it as a SYLK file
        elif key in ("extra", "filament"):
            continue
        elif isinstance(val, (str, int, float, bool, type(None))):
            row[key] = val

    # Remaining, worked out from the filament's net weight (a convenience column)
    fil = spool.get("filament", {}) or {}
    total_w = fil.get("weight", 0) or 0
    used_w = spool.get("used_weight", 0) or 0
    row["calculated_remaining_weight"] = max(0, total_w - used_w)

    # 2. The spool's extra fields, as Spoolman stores them (JSON text)
    for k, v in (spool.get("extra", {}) or {}).items():
        row[f"Extra: {k}"] = v

    # 3. The filament's fields
    for key, val in fil.items():
        if key in ("vendor", "extra"):
            continue
        elif isinstance(val, (str, int, float, bool, type(None))):
            row[f"Filament_{key}"] = val

    # 4. The filament's extra fields
    for k, v in (fil.get("extra", {}) or {}).items():
        row[f"Filament_Extra: {k}"] = v

    # 5. The vendor's fields
    for key, val in (fil.get("vendor", {}) or {}).items():
        if key == "extra":
            continue
        elif isinstance(val, (str, int, float, bool, type(None))):
            row[f"Vendor_{key}"] = val

    # 6. Times without their T and fractions
    for col in ["registered", "first_used", "last_used", "Filament_registered", "Vendor_registered"]:
        if col in row and isinstance(row[col], str):
            row[col] = row[col][:19].replace("T", " ")

    return row


def header_sort(k):
    """SpoolID, external_id, the spool's fields, Filament_, Vendor_, Extra:, Filament_Extra:, then
    the export's token."""
    if k == "SpoolID":
        return "000"
    if k == project_config.EXPORT_COLUMN:
        return "999"
    if k == "external_id":
        return "001"
    if k.startswith("Extra:"):
        return "800" + k
    if k.startswith("Filament_Extra:"):
        return "900" + k
    if k.startswith("Filament_"):
        return "500" + k
    if k.startswith("Vendor_"):
        return "600" + k
    return "100" + k


def free_names(out_dir, now):
    """A CSV's name and its snapshot's that no export holds yet: the minute's own, else _2, _3 and
    on (Group 68's check of the review fixes, J2: a second export in the same minute wrote over the
    first's CSV, and the edits made in it were lost). (None, None) past 99."""
    stamp = now.strftime('%Y-%m-%d_%H-%M')
    for n in range(1, 100):
        path = os.path.join(out_dir, f"Spoolman_Full_Firehose_{stamp}" + (f"_{n}" if n > 1 else "")
                            + ".csv")
        snap = project_config.snapshot_path(path)
        if not os.path.exists(path) and not os.path.exists(snap):
            return path, snap
    return None, None


def main(argv=None):
    project_config.safe_console()
    ap = argparse.ArgumentParser(description="Export every spool to a CSV (reads only).")
    ap.add_argument("--archived", action="store_true", help="include archived spools")
    ap.add_argument("--out", help="the folder for the CSV (default: config.json's "
                                  "export_directory, else the current folder)")
    who = ap.add_mutually_exclusive_group()
    who.add_argument("--spoolman", help="the Spoolman to read (default: dev's)")
    who.add_argument("--prod", action="store_true", help="read prod's Spoolman")
    args = ap.parse_args(argv)

    spoolman_url = project_config.choose_spoolman(args.spoolman, prod=args.prod)
    out_dir = args.out or project_config.repo_config().get("export_directory") or "."
    if not os.path.isdir(out_dir):
        try:
            os.makedirs(out_dir)
        except OSError as e:
            print(f"❌ Couldn't make the folder {out_dir}: {e}")
            return 1

    spools = fetch_all_spools(spoolman_url, archived=args.archived)
    if spools is None:
        return 1
    print(f"📦 {len(spools)} spools" + (" (archived ones included)" if args.archived
                                         else " (archived ones left out: --archived adds them)"))

    token = "fcc-" + secrets.token_hex(6)   # letters first, so Excel never reads it as a number
    rows = [flatten_spool(s) for s in spools]
    for row in rows:
        # The row's own spool number too, so a SpoolID typed over in the sheet is seen (the end
        # check of Group 68, A3).
        row[project_config.EXPORT_COLUMN] = f"{token}#{row.get('SpoolID', '')}"
    keys = {"SpoolID", project_config.EXPORT_COLUMN}
    for row in rows:
        keys.update(row.keys())
    headers = sorted(keys, key=header_sort)

    now = datetime.now()
    full_path, snap_path = free_names(out_dir, now)
    if full_path is None:
        print(f"❌ {out_dir} holds 99 exports from this minute already. Nothing was exported.")
        return 1
    try:
        with open(snap_path, "x", encoding="utf-8") as f:
            json.dump(as_exported(spools, spoolman_url, now.isoformat(timespec="seconds"), token), f,
                      ensure_ascii=False, indent=1)
    except FileExistsError:
        print(f"❌ Another export wrote {snap_path} just now. Nothing was exported: export again.")
        return 1
    except (OSError, TypeError, ValueError) as e:
        _remove_quietly(snap_path)
        print(f"❌ Couldn't write the export's snapshot, {snap_path}: {e}. Nothing was exported.")
        return 1
    try:
        with open(full_path, "x", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=headers)
            writer.writeheader()
            writer.writerows(rows)
    except OSError as e:   # FileExistsError too: this export's snapshot goes, the other's CSV stays
        _remove_quietly(snap_path)
        print(f"❌ Couldn't write the CSV: {e}")
        return 1
    print(f"✅ Exported to {os.path.abspath(full_path)}")
    print(f"   with its snapshot, {os.path.abspath(snap_path)}: keep the two together "
          f"(update_from_csv.py reads it to tell your edits from changes made in Spoolman since).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
