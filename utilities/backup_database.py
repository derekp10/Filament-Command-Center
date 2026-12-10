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
backup_directory, or --out, never on prod's share). It is made under a .part name, checked
read-only (its spool count, and its newest spool: the highest id, with that spool's registered
time) and only then given its name, so a copy cut off part-way is never left under it, and nothing
that ends the run before then (a failure, Ctrl+C) leaves the .part behind. Then its newest spool is
set beside the spool of that id in that Spoolman now. Spoolman on SQLite gives a deleted highest id
to the next spool made, so its highest id can go DOWN: a spool deleted since the backup (a test's
throwaway on dev), or one made since under that id (registered later), is said and is no failure.
Only a live spool registered before the copy's at that id, which no backup of that Spoolman can
hold, is warned about, never called a success. The marker is the proof of which Spoolman; the
counts are a sanity check. When Spoolman says it made the backup just now (created: true), the
file it named must have been made in the last 15 minutes, or the folder isn't the one that
Spoolman backs up into, and nothing is copied.

Mind that a backup Spoolman made before a deploy can be up to 5 minutes old, and that Spoolman's
own copies age out in about a week (six, one a night): a copy here lasts.
"""
import argparse
import os
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

import project_config

TIMEOUT = 30   # seconds, for the backup request and for the live spool read
FRESH_S = 15 * 60   # a backup Spoolman says it made just now was made within this (clocks drift)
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


def _read_only_uri(path):
    """SQLite's read-only URI for `path`. A network path's host goes into the URI's path
    (file:////nas/share/x.db): SQLite refuses a URI with a host ("invalid uri authority"), which is
    how Path.as_uri() writes one (file://nas/share/x.db; Group 68's review, A6). os.path.abspath,
    not Path.resolve, so a mapped drive stays a drive and no server is asked."""
    uri = Path(os.path.abspath(path)).as_uri()
    if uri.startswith("file://") and not uri.startswith("file:///"):
        uri = "file:////" + uri[len("file://"):]
    return uri + "?mode=ro"


def check_copy(path):
    """The copy's spool count, its highest spool id and that spool's registered time as the
    database keeps it, read read-only: ((count, highest, registered), None), or (None, why)."""
    try:
        conn = sqlite3.connect(_read_only_uri(path), uri=True)
        try:
            count, highest = conn.execute("SELECT count(*), max(id) FROM spool").fetchone()
            row = None
            if highest is not None:
                row = conn.execute("SELECT registered FROM spool WHERE id = ?", (highest,)).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as e:
        return None, f"the copy couldn't be read as Spoolman's database: {e}"
    return (count, highest or 0, row[0] if row else None), None


def live_spools(url):
    """What the asked Spoolman holds now: ((count, highest id, {id: registered as answered}), None),
    or (None, why)."""
    try:
        r = requests.get(f"{url}/api/v1/spool", params={"allow_archived": "true"}, timeout=TIMEOUT)
        spools = r.json() if r.status_code == 200 else None
    except (requests.RequestException, ValueError) as e:
        return None, f"couldn't read its spools: {e}"
    if not isinstance(spools, list):
        return None, f"couldn't read its spools (HTTP {r.status_code})"
    registered = {}
    for s in spools:
        sid = s.get("id") if isinstance(s, dict) else None
        if isinstance(sid, int) and not isinstance(sid, bool):
            registered[sid] = s.get("registered")
    return (len(spools), max(registered) if registered else 0, registered), None


def registered_at(text):
    """A spool's registered time, as Spoolman keeps it in its database ('2026-03-25 21:42:41.000000',
    UTC) or answers it ('2026-03-25T21:42:41Z'), to the second in UTC; None when it can't be read."""
    if not isinstance(text, str) or not text.strip():
        return None
    t = text.strip()
    if t[-1] in "Zz":
        t = t[:-1] + "+00:00"
    try:
        when = datetime.fromisoformat(t)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.astimezone(timezone.utc).replace(microsecond=0)


def newest_against_live(held, live_registered, word):
    """How the copy's newest spool stands against the spool of that id in the live Spoolman now:
    (kind, words). The kinds: 'none' (the copy holds no spool), 'same', 'gone' (deleted since the
    backup), 'later' (a spool made since under that id: Spoolman on SQLite gives a deleted highest id
    to the next spool made), 'unread' (a time that can't be read), and 'earlier': a live spool
    registered before the copy's at that id, which no backup of that Spoolman can hold."""
    sid = held[1]
    if not sid:
        return "none", ""
    if sid not in live_registered:
        return "gone", (f"Its newest spool, #{sid}, isn't in {word}'s Spoolman now: it was deleted "
                        f"since the backup (Spoolman gives a deleted highest id to the next spool "
                        f"made, so the highest id can go down).")
    copy_when, live_when = registered_at(held[2]), registered_at(live_registered[sid])
    if copy_when is None or live_when is None:
        where = "in the copy" if copy_when is None else "Spoolman answered"
        return "unread", (f"Couldn't set its newest spool, #{sid}, beside {word}'s Spoolman's: "
                          f"the registered time {where} couldn't be read.")
    shown = f"{live_when:%Y-%m-%d %H:%M:%S} UTC", f"{copy_when:%Y-%m-%d %H:%M:%S} UTC"
    if live_when == copy_when:
        return "same", (f"Its newest spool, #{sid}, is the same spool in {word}'s Spoolman now "
                        f"(registered {shown[1]}).")
    if live_when > copy_when:
        return "later", (f"#{sid} in {word}'s Spoolman now was registered {shown[0]}, after the "
                         f"copy's #{sid} ({shown[1]}): #{sid} was deleted since the backup and its "
                         f"id given to a spool made later.")
    return "earlier", (f"#{sid} in {word}'s Spoolman now was registered {shown[0]}, before the "
                       f"copy's #{sid} ({shown[1]}), which no backup of {word}'s Spoolman can hold")


def _remove_quietly(path):
    try:
        os.remove(path)
    except OSError:
        pass


def main(argv=None):
    project_config.safe_console()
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
    # Group 68's review (A7): nothing writes prod's share folders, a copy of a backup included.
    if prod_guard.is_prod_share_path(out_dir, also=(dirs["prod"],)):
        print(f"REFUSED: the folder for the copy, {out_dir}, is on prod's share, which this script "
              f"never writes. Give --out a folder on this PC. Nothing was sent.")
        return 2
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
    mtime = os.path.getmtime(source)
    made = datetime.fromtimestamp(mtime)
    if created is False:
        log(f"Spoolman handed back its backup from {made:%Y-%m-%d %H:%M:%S} (it makes at most one "
            f"every 5 minutes, and none while its database is unchanged).")
    elif created is True and time.time() - mtime > FRESH_S:
        # Group 68's review (A5): Spoolman made a backup just now, but not this file: the folder
        # isn't the one that Spoolman backs up into (its data moved, or the override names another).
        log(f"Spoolman says it made a backup just now, but {source} was last changed "
            f"{made:%Y-%m-%d %H:%M:%S}, so {dirs[word]} may not be the folder {word}'s Spoolman backs "
            f"up into. Nothing was copied.", "ERROR")
        return 1

    os.makedirs(out_dir, exist_ok=True)
    dest = os.path.join(out_dir, f"spoolman-{word}-{made:%Y-%m-%d_%H-%M-%S}.db")
    if os.path.exists(dest):
        log(f"This backup is already saved as {dest}; nothing was copied over it.")
        held, why = check_copy(dest)
        if held is None:
            log(f"{why}. That file is no copy to keep (an older run was cut off part-way, say): "
                f"delete it, then run this again.", "ERROR")
            return 1
    else:
        # Group 68's review (A3): the copy is made under a .part name and named only once it is
        # whole and checked, so a copy cut off part-way (a network blip, Ctrl+C) is never left under
        # the name a later run reads as "already saved".
        # The check of the review's fixes (J7): whatever ends the run before the copy has its name
        # (a failure, Ctrl+C while the copy is checked over the share or named, an error nobody
        # foresaw) removes the .part; only the copy itself used to.
        part = dest + ".part"
        named = False
        try:
            try:
                with open(source, "rb") as src, open(part, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            except OSError as e:
                log(f"The copy failed: {e}. Nothing was saved.", "ERROR")
                return 1
            held, why = check_copy(part)
            if held is None:
                log(f"{why}. Nothing was saved.", "ERROR")
                return 1
            try:
                os.rename(part, dest)       # never over a file (Windows refuses one; checked above)
            except OSError as e:
                log(f"The copy couldn't be named {dest}: {e}. Nothing was saved.", "ERROR")
                return 1
            named = True
        finally:
            if not named:
                _remove_quietly(part)
        log(f"Copied to {dest}")
    live, live_why = live_spools(url)
    copy_words = f"The copy holds {held[0]} spools (highest id {held[1]})"
    if live is None:
        log(f"{copy_words}; {word}'s Spoolman {live_why}.", "WARN")
        return 1
    log(f"{copy_words}; {word}'s Spoolman holds {live[0]} now (highest id {live[1]}).")
    # The check of the review's fixes (Z2): Spoolman on SQLite gives a deleted highest id to the next
    # spool made, so a copy's highest id above the live one's is a spool deleted since (dev's
    # throwaways, every day), never a sign of another Spoolman. Only a live spool registered before
    # the copy's at its newest id contradicts the copy.
    kind, words = newest_against_live(held, live[2], word)
    if kind == "earlier":
        log(f"⚠️ {words}: check that this copy is {word}'s before relying on it.", "WARN")
        return 1
    if words:
        log(words)
    log(f"✅ Saved {word}'s Spoolman backup as {dest}", "SUCCESS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
