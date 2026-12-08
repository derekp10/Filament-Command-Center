"""List every filament to a CSV: one row per filament, every field it has.

export_to_csv.py lists spools, so a filament with no spool on record never shows up there; this
lists the filaments themselves (Derek, 2026-12-08: kept for that). Each row holds the filament's
own fields, its vendor's (Vendor_<key>) and its extra fields as Spoolman stores them
(Extra: <key>).

Reads only. Dev's Spoolman by default (DEV_SPOOLMAN_URL, else the repo-root config.json, else dev's
address); --spoolman names another; prod only with --prod (Group 68.1: it read prod at import).
The CSV goes to --out, else config.json's export_directory, else the current folder.

    python utilities/dump_spoolman.py [--out FOLDER] [--spoolman URL | --prod]
"""
import argparse
import csv
import json
import os
from datetime import datetime

import requests

import project_config

TIMEOUT = 30   # seconds; one read of every filament


def fetch_all_filaments(spoolman_url):
    """Every filament Spoolman has, or None when it can't be read."""
    try:
        r = requests.get(f"{spoolman_url}/api/v1/filament", timeout=TIMEOUT)
    except requests.RequestException as e:
        print(f"❌ Couldn't reach Spoolman: {e}")
        return None
    if r.status_code != 200:
        print(f"❌ Spoolman answered HTTP {r.status_code} to the filament list: {r.text[:200]}")
        return None
    try:
        filaments = r.json()
    except ValueError:
        print("❌ Spoolman's filament list couldn't be read.")
        return None
    if not isinstance(filaments, list):
        print("❌ Spoolman's filament list isn't a list.")
        return None
    return filaments


def _cell(val):
    """A field's value as one cell: a list or an object as its JSON text."""
    if isinstance(val, (list, dict)):
        return json.dumps(val, ensure_ascii=False)
    return val


def flatten_filament(fil):
    row = {}
    for key, val in fil.items():
        if key == "vendor":
            for vkey, vval in (val or {}).items():
                if vkey == "extra":
                    for ek, ev in (vval or {}).items():
                        row[f"Vendor_Extra: {ek}"] = ev
                else:
                    row[f"Vendor_{vkey}"] = _cell(vval)
        elif key == "extra":
            for ek, ev in (val or {}).items():
                row[f"Extra: {ek}"] = ev
        else:
            row[key] = _cell(val)
    return row


def header_sort(k):
    """id, name, material, the filament's other fields, Vendor_, Extra:, Vendor_Extra:."""
    first = {"id": "000", "name": "001", "material": "002"}
    if k in first:
        return first[k]
    if k.startswith("Vendor_Extra:"):
        return "900" + k
    if k.startswith("Extra:"):
        return "800" + k
    if k.startswith("Vendor_"):
        return "600" + k
    return "100" + k


def main(argv=None):
    project_config.safe_console()
    ap = argparse.ArgumentParser(description="List every filament to a CSV (reads only).")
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

    filaments = fetch_all_filaments(spoolman_url)
    if filaments is None:
        return 1
    rows = [flatten_filament(f) for f in filaments if isinstance(f, dict)]
    keys = set()
    for row in rows:
        keys.update(row.keys())
    headers = sorted(keys, key=header_sort)

    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M")
    full_path = os.path.join(out_dir, f"Spoolman_Filaments_{stamp}.csv")
    try:
        with open(full_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=headers)
            writer.writeheader()
            writer.writerows(rows)
    except OSError as e:
        print(f"❌ Couldn't write the CSV: {e}")
        return 1
    print(f"✅ {len(rows)} filaments listed in {os.path.abspath(full_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
