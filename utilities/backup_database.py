"""Back up one Spoolman's database to the repo config's backup folder, and say which (Group 68.2).

    python utilities/backup_database.py dev|prod [--out FOLDER]

The word is required: `dev` backs up dev's Spoolman (DEV_SPOOLMAN_URL, else the repo-root
config.json, else dev's address; never prod's), `prod` prod's (prod_guard's address). Each has its
own folder on the TrueNAS share, where its database and its backups/ folder sit:
  dev:  \\\\TRUENAS\\App_Data\\Spoolman_Dev\\                       (or the folder of FCC_REFRESH_DEV_SPOOLMAN_DB)
  prod: \\\\TRUENAS\\App_Data\\Spoolman\\SPOOLMAN_DIR_DATA\\        (or the folder of FCC_REFRESH_PROD_SPOOLMAN_DB)
(the same overrides the refresh reads). Dev is a copy of prod, so the spools can't tell them apart:
dev's folder holds the refresh's marker (FCC_DEV_SPOOLMAN.marker, whose first line is
"FCC_DEV_SPOOLMAN marker v1") and prod's holds none. Both words check both rules before anything is
asked of Spoolman, as the refresh's swap does.

Then ONE request: Spoolman's POST /api/v1/backup (30 s). Each POST rotates that Spoolman's backups
(it keeps spoolman.db and .1 to .5 in backups/, and makes one more at midnight), so a run asks once.
Within 5 minutes of its last one, or with its database unchanged, Spoolman hands back its newest
backup instead of making one, and says so (created: false); the script says so too. A request that
fails, or an answer with no file named, copies nothing: it never falls back to whatever .db is
newest in the folder.

The copy is backups/<the file Spoolman named> -> <backup folder>/spoolman-<dev|prod>-<the backup
file's own time>.db, never over a file already there (the folder is config.json's
backup_directory, or --out). It is checked read-only (its spool count and highest spool id), and
set beside what that Spoolman holds now: a copy whose highest id is above the live one's is
warned about, never called a success. The marker is the proof of which Spoolman; the counts are a
sanity check.

Mind that a backup Spoolman made before a deploy can be up to 5 minutes old, and that Spoolman's
own copies age out in about a week (six, one a night): a copy here lasts.
"""
import argparse
import os
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import requests

import project_config

TIMEOUT = 30   # seconds, for the backup request and for the live spool read
prod_guard = project_config.prod_guard


def log(msg, kind="INFO"):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] [{kind}] {msg}")


def _folder(env_name, default):
    """A Spoolman's data folder: the folder of the database the refresh's variable names, else the
    share's."""
    db = (os.environ.get(env_name) or "").strip()
    return os.path.dirname(db) if db else default


def folders():
    return {"dev": _folder("FCC_REFRESH_DEV_SPOOLMAN_DB", prod_guard.DEV_SPOOLMAN_DB_FOLDER),
            "prod": _folder("FCC_REFRESH_PROD_SPOOLMAN_DB", prod_guard.PROD_SPOOLMAN_DB_FOLDER)}


def read_marker(folder):
    """(True, None) when `folder` holds dev's marker; (False, why) when it doesn't."""
    path = os.path.join(folder, prod_guard.MARKER_NAME)
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            first = fh.read(4096)
    except FileNotFoundError:
        return False, f"there is no {path}"
    except OSError as e:
        return False, f"couldn't read {path} ({e})"
    if not first.startswith(prod_guard.MARKER_MAGIC):
        return False, f"{path} isn't dev's marker (its first line isn't {prod_guard.MARKER_MAGIC!r})"
    return True, None


def folder_refusal(dirs):
    """Why the two folders don't prove which Spoolman is which (dev's marked, prod's not), or None.
    Both words check both rules."""
    if prod_guard.is_prod_share_path(dirs["dev"]):
        return f"dev's folder ({dirs['dev']}) is on prod's share"
    dev_ok, dev_why = read_marker(dirs["dev"])
    if not dev_ok:
        return f"dev's folder doesn't hold dev's marker: {dev_why}"
    prod_marked, _ = read_marker(dirs["prod"])
    if prod_marked:
        return (f"prod's folder ({dirs['prod']}) holds dev's marker, so FCC can't tell the two "
                f"apart")
    return None


def spoolman_for(word):
    """The asked Spoolman's address. Dev's never names prod (exit 2)."""
    if word == "prod":
        return prod_guard.PROD_SPOOLMAN_URL
    url = project_config.dev_spoolman_url()
    why = project_config.prod_spoolman_refusal(url)
    if why:
        print(f"REFUSED: dev's Spoolman address, {url}, names prod Spoolman ({why}). "
              f"Nothing was sent.")
        sys.exit(2)
    return url


def ask_for_backup(url):
    """One POST /api/v1/backup: (file name, created) or (None, why)."""
    try:
        r = requests.post(f"{url}/api/v1/backup", timeout=TIMEOUT)
    except requests.RequestException as e:
        return None, f"Spoolman didn't answer the backup request: {e}"
    if r.status_code != 200:
        return None, f"Spoolman answered HTTP {r.status_code} to the backup request: {r.text[:200]}"
    try:
        data = r.json()
    except ValueError:
        return None, "Spoolman's answer to the backup request couldn't be read"
    path = data.get("path") if isinstance(data, dict) else None
    if not isinstance(path, str) or not path.strip():
        return None, "Spoolman's answer named no backup file"
    # The path is inside Spoolman's container; its name is what sits in the share's backups/.
    return path.replace("\\", "/").rstrip("/").split("/")[-1], data.get("created")


def check_copy(path):
    """The copy's spool count and highest spool id, read read-only, or None with why."""
    try:
        conn = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        try:
            count, highest = conn.execute("SELECT count(*), max(id) FROM spool").fetchone()
        finally:
            conn.close()
    except sqlite3.Error as e:
        return None, f"the copy couldn't be read as Spoolman's database: {e}"
    return (count, highest or 0), None


def live_spools(url):
    """What the asked Spoolman holds now: (count, highest id) or None with why."""
    try:
        r = requests.get(f"{url}/api/v1/spool", params={"allow_archived": "true"}, timeout=TIMEOUT)
        spools = r.json() if r.status_code == 200 else None
    except (requests.RequestException, ValueError) as e:
        return None, f"couldn't read its spools: {e}"
    if not isinstance(spools, list):
        return None, f"couldn't read its spools (HTTP {r.status_code})"
    ids = [s.get("id") for s in spools if isinstance(s, dict) and isinstance(s.get("id"), int)]
    return (len(spools), max(ids) if ids else 0), None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Back up dev's or prod's Spoolman database.")
    ap.add_argument("which", choices=("dev", "prod"), help="the Spoolman to back up")
    ap.add_argument("--out", help="the folder for the copy (default: config.json's backup_directory)")
    args = ap.parse_args(argv)
    word = args.which

    out_dir = args.out or project_config.repo_config().get("backup_directory")
    if not out_dir:
        print("REFUSED: config.json names no backup_directory; give --out. Nothing was sent.")
        return 2
    dirs = folders()
    why = folder_refusal(dirs)
    if why:
        print(f"REFUSED: {why}. Nothing was sent.")
        return 2
    url = spoolman_for(word)
    log(f"Backing up {word}'s Spoolman ({url}); its folder is {dirs[word]}")

    name, created = ask_for_backup(url)
    if name is None:
        log(f"{created}. Nothing was copied.", "ERROR")
        return 1
    source = os.path.join(dirs[word], "backups", name)
    if not os.path.isfile(source):
        log(f"Spoolman named {name}, but {os.path.dirname(source)} holds no such file. "
            f"Nothing was copied.", "ERROR")
        return 1
    made = datetime.fromtimestamp(os.path.getmtime(source))
    if created is False:
        log(f"Spoolman handed back its backup from {made:%Y-%m-%d %H:%M:%S} (it makes at most one "
            f"every 5 minutes, and none while its database is unchanged).")

    os.makedirs(out_dir, exist_ok=True)
    dest = os.path.join(out_dir, f"spoolman-{word}-{made:%Y-%m-%d_%H-%M-%S}.db")
    try:
        with open(source, "rb") as src, open(dest, "xb") as dst:
            shutil.copyfileobj(src, dst)
        log(f"Copied to {dest}")
    except FileExistsError:
        log(f"This backup is already saved as {dest}; nothing was copied over it.")
    except OSError as e:
        log(f"The copy failed: {e}", "ERROR")
        return 1

    held, why = check_copy(dest)
    if held is None:
        log(why, "ERROR")
        return 1
    live, live_why = live_spools(url)
    copy_words = f"The copy holds {held[0]} spools (highest id {held[1]})"
    if live is None:
        log(f"{copy_words}; {word}'s Spoolman {live_why}.", "WARN")
        return 1
    log(f"{copy_words}; {word}'s Spoolman holds {live[0]} now (highest id {live[1]}).")
    if held[1] > live[1]:
        log(f"⚠️ The copy's highest spool id is above {word}'s live one: check that this copy is "
            f"{word}'s before relying on it.", "WARN")
        return 1
    log(f"✅ Saved {word}'s Spoolman backup as {dest}", "SUCCESS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
