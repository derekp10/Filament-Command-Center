"""Group 68.2: utilities/backup_database.py backs up the Spoolman that was asked, and says which.

It takes `dev` or `prod` as a required word, proves which share folder is dev's by the refresh's
marker (both rules, before any request), sends ONE backup request with a timeout, copies only the
file Spoolman named (never the newest .db it finds), names the copy by Spoolman and by the backup's
own time without writing over a file, checks it read-only and sets it beside what that Spoolman
holds now.

Offline: temp folders stand in for the TrueNAS share (through the refresh's FCC_REFRESH_*_DB
variables, which the script reads too), and every request is recorded and answered here, never
sent.

Group 68's review (half 1, A3 to A7): a copy cut off part-way is never left under its name; a
console that can't show an emoji never fails a good copy; a backup Spoolman says it made just now
must be a file made just now; a copy in a network folder is checked by a URI SQLite takes; and a
copy folder on prod's share is refused before any request.

The check of the review's fixes (J7, Z2): a run cut short while the copy is checked or named leaves
no .part; and the copy's newest spool is set beside the spool of that id in the live Spoolman, by
its registered time, because Spoolman on SQLite gives a deleted highest id to the next spool made:
a highest id that went down is a spool deleted since, never a reason to doubt the copy.
"""
import importlib.util
import io
import json
import os
import sqlite3
import sys
import time
import types
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import pytest

HUB = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REPO = os.path.dirname(HUB)
UTILITIES = os.path.join(REPO, "utilities")
MARKER = "FCC_DEV_SPOOLMAN.marker"
MAGIC = "FCC_DEV_SPOOLMAN marker v1"
DEV = "http://192.168.1.29:7913"
PROD = "http://192.168.1.29:7912"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Answer:
    def __init__(self, data, status=200):
        self._data = data
        self.status_code = status
        self.text = data if isinstance(data, str) else json.dumps(data)

    def json(self):
        if isinstance(self._data, str):
            raise ValueError("not JSON")
        return self._data


_FIRST = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _when(i):
    """When spool #i was registered, unless a test says otherwise."""
    return _FIRST + timedelta(seconds=i)


def _live(ids, registered=None):
    """The live spool list, each spool's registered time as Spoolman's API answers it."""
    registered = registered or {}
    return [{"id": i, "registered": registered.get(i, _when(i)).strftime("%Y-%m-%dT%H:%M:%SZ")}
            for i in ids]


def _database(path, ids, registered=None):
    """A spool table as Spoolman's: its registered time kept as text, naive UTC, microseconds
    written ('2026-03-25 21:42:41.000000', read from a real backup)."""
    registered = registered or {}
    conn = sqlite3.connect(str(path))
    conn.execute("CREATE TABLE spool (id INTEGER NOT NULL, registered DATETIME NOT NULL, "
                 "PRIMARY KEY (id))")
    conn.executemany("INSERT INTO spool (id, registered) VALUES (?, ?)",
                     [(i, registered.get(i, _when(i)).strftime("%Y-%m-%d %H:%M:%S.000000"))
                      for i in ids])
    conn.commit()
    conn.close()


@pytest.fixture
def backup(monkeypatch, tmp_path):
    """The script loaded by path over two temp 'share' folders: dev's (marked) and prod's (not),
    each with a backups/ folder; the copy folder; and requests recorded and answered from `post`
    and `spools`."""
    monkeypatch.delenv("DEV_SPOOLMAN_URL", raising=False)
    pc = _load("project_config", os.path.join(UTILITIES, "project_config.py"))
    monkeypatch.setitem(sys.modules, "project_config", pc)
    monkeypatch.setattr(pc, "REPO_CONFIG", str(tmp_path / "no-config.json"))
    share = {}
    for word in ("dev", "prod"):
        folder = tmp_path / ("share-" + word)
        (folder / "backups").mkdir(parents=True)
        share[word] = folder
    (share["dev"] / MARKER).write_text(MAGIC + "\nmade by the refresh\n", encoding="utf-8")
    monkeypatch.setenv("FCC_REFRESH_DEV_SPOOLMAN_DB", str(share["dev"] / "spoolman.db"))
    monkeypatch.setenv("FCC_REFRESH_PROD_SPOOLMAN_DB", str(share["prod"] / "spoolman.db"))
    out = tmp_path / "copies"

    state = types.SimpleNamespace(sent=[], post=_Answer({"path": "/home/app/.local/share/spoolman/backups/spoolman.db",
                                                         "created": True}),
                                  spools=_live((1, 2, 3)))
    import requests

    def post(url, *args, **kwargs):
        state.sent.append(("POST", url, kwargs))
        if isinstance(state.post, Exception):
            raise state.post
        return state.post

    def get(url, *args, **kwargs):
        state.sent.append(("GET", url, kwargs))
        return _Answer(state.spools)

    def tripwire(*args, **kwargs):
        raise AssertionError("a request went past the recording stand-ins")

    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(requests, "get", get)
    for verb in ("patch", "put", "delete"):
        monkeypatch.setattr(requests, verb, tripwire)
    monkeypatch.setattr(requests.Session, "request", tripwire)

    mod = _load("backup_database_under_test", os.path.join(UTILITIES, "backup_database.py"))
    state.mod, state.share, state.out = mod, share, out

    def run(*words):
        return mod.main(list(words) + ["--out", str(out)])

    def made(word, name="spoolman.db", ids=(1, 2, 3), when=None, registered=None):
        path = share[word] / "backups" / name
        _database(path, ids, registered)
        if when is not None:
            os.utime(path, (when, when))
        return path

    state.run, state.made = run, made
    return state


def test_no_word_is_a_usage_error(backup):
    with pytest.raises(SystemExit) as stopped:
        backup.mod.main([])
    assert stopped.value.code == 2 and backup.sent == []


@pytest.mark.parametrize("word", ("dev", "prod"))
def test_dev_needs_its_marker_and_prod_needs_none_whichever_is_asked(backup, capsys, word):
    os.remove(str(backup.share["dev"] / MARKER))
    assert backup.run(word) == 2
    assert "dev's folder doesn't hold dev's marker" in capsys.readouterr().out
    (backup.share["dev"] / MARKER).write_text(MAGIC + "\n", encoding="utf-8")
    (backup.share["prod"] / MARKER).write_text(MAGIC + "\n", encoding="utf-8")
    assert backup.run(word) == 2
    out = capsys.readouterr().out
    assert "prod's folder" in out and "holds dev's marker" in out, out
    assert backup.sent == []
    assert not backup.out.exists()


def test_a_marker_whose_first_line_isnt_devs_is_no_marker(backup, capsys):
    (backup.share["dev"] / MARKER).write_text("something else\n" + MAGIC, encoding="utf-8")
    assert backup.run("dev") == 2
    assert "isn't dev's marker" in capsys.readouterr().out and backup.sent == []


def test_dev_never_asks_prods_spoolman(backup, monkeypatch, capsys):
    monkeypatch.setenv("DEV_SPOOLMAN_URL", "http://truenas.lan:07912")
    with pytest.raises(SystemExit) as stopped:
        backup.run("dev")
    assert stopped.value.code == 2 and backup.sent == []
    assert "REFUSED" in capsys.readouterr().out


@pytest.mark.parametrize("word, url", (("dev", DEV), ("prod", PROD)))
def test_one_backup_request_to_the_asked_spoolman_with_its_timeout(backup, word, url):
    backup.made(word)
    assert backup.run(word) == 0
    posts = [s for s in backup.sent if s[0] == "POST"]
    assert posts == [("POST", url + "/api/v1/backup", {"timeout": 30})]
    assert all(s[1].startswith(url) for s in backup.sent)
    assert all(s[2].get("timeout") for s in backup.sent)


@pytest.mark.parametrize("answer", ("refused", "no path", "no answer"))
def test_a_failed_request_copies_nothing_though_an_older_backup_sits_there(backup, capsys, answer):
    backup.made("dev", name="spoolman.db.3", when=time.time() - 86400)   # yesterday's, by Spoolman
    import requests
    backup.post = {"refused": _Answer("database is locked", status=500),
                   "no path": _Answer({"created": True}),
                   "no answer": requests.ConnectionError("refused")}[answer]
    assert backup.run("dev") == 1
    assert not backup.out.exists() or os.listdir(str(backup.out)) == []
    assert "Nothing was copied" in capsys.readouterr().out


def test_a_backup_spoolman_handed_back_is_said(backup, capsys):
    backup.made("prod", when=time.mktime((2026, 12, 7, 23, 58, 0, 0, 0, -1)))
    backup.post = _Answer({"path": "/data/backups/spoolman.db", "created": False})
    assert backup.run("prod") == 0
    out = capsys.readouterr().out
    assert "Spoolman handed back its backup from 2026-12-07 23:58:00" in out


def test_the_copy_is_named_by_spoolman_and_backup_time_and_never_written_over(backup, capsys):
    when = int(time.time()) - 60       # made a minute ago (Spoolman says it made it: created true)
    backup.made("dev", when=when)
    assert backup.run("dev") == 0
    dest = backup.out / time.strftime("spoolman-dev-%Y-%m-%d_%H-%M-%S.db", time.localtime(when))
    assert dest.is_file()
    before = dest.stat().st_mtime_ns
    _database(backup.share["dev"] / "backups" / "spoolman.db.new", (7,))
    os.replace(str(backup.share["dev"] / "backups" / "spoolman.db.new"),
               str(backup.share["dev"] / "backups" / "spoolman.db"))
    os.utime(str(backup.share["dev"] / "backups" / "spoolman.db"), (when, when))
    assert backup.run("dev") == 0
    assert "already saved as" in capsys.readouterr().out
    assert dest.stat().st_mtime_ns == before
    conn = sqlite3.connect(str(dest))
    assert [r[0] for r in conn.execute("SELECT id FROM spool ORDER BY id")] == [1, 2, 3]
    conn.close()


def test_the_copy_is_checked_and_set_beside_the_live_spoolman(backup, capsys):
    backup.made("dev", ids=(1, 2, 3))
    backup.spools = _live((1, 2, 3, 4))
    assert backup.run("dev") == 0
    out = capsys.readouterr().out
    assert "The copy holds 3 spools (highest id 3); dev's Spoolman holds 4 now (highest id 4)" in out
    assert ("Its newest spool, #3, is the same spool in dev's Spoolman now (registered 2026-01-01 "
            "00:00:03 UTC).") in out, out
    assert "✅ Saved dev's Spoolman backup" in out
    assert ("GET", DEV + "/api/v1/spool", {"params": {"allow_archived": "true"}, "timeout": 30}) in backup.sent


@pytest.mark.parametrize("created", (True, False))
@pytest.mark.parametrize("ids", ((1, 2, 3, 4, 5), (1, 2, 3, 900)))
def test_a_good_copy_after_its_newest_spool_was_deleted_is_a_success(backup, capsys, created, ids):
    """The check of Group 68's review fixes (Z2): dev's Spoolman gives a deleted highest id to the
    next spool made, so its highest id goes DOWN when its newest spool (a test's throwaway) is
    deleted. A backup made just before that delete, or handed back within Spoolman's 5 minutes,
    still holds it, and the script said to check that a good copy of dev's own database was dev's,
    with exit status 1. RED on d8f91436: exit status 1."""
    backup.post = _Answer({"path": "/data/backups/spoolman.db", "created": created})
    backup.made("dev", ids=ids)
    backup.spools = _live(ids[:-1])
    assert backup.run("dev") == 0
    out = capsys.readouterr().out
    newest = ids[-1]
    assert (f"Its newest spool, #{newest}, isn't in dev's Spoolman now: it was deleted since the "
            f"backup (Spoolman gives a deleted highest id to the next spool made, so the highest id "
            f"can go down).") in out, out
    assert "✅ Saved dev's Spoolman backup" in out and "check that this copy" not in out


def test_a_spool_made_since_under_the_copys_newest_id_is_said_and_no_failure(backup, capsys):
    """Z2: #5 was deleted after the backup and its id given to the next spool made, so the live #5
    was registered later than the copy's, which a backup of this Spoolman can show. RED on d8f91436
    (the words): it said nothing of the newest spool."""
    backup.made("dev", ids=(1, 2, 3, 4, 5))
    backup.spools = _live((1, 2, 3, 4, 5),
                          registered={5: datetime(2026, 3, 1, 12, tzinfo=timezone.utc)})
    assert backup.run("dev") == 0
    out = capsys.readouterr().out
    assert ("#5 in dev's Spoolman now was registered 2026-03-01 12:00:00 UTC, after the copy's #5 "
            "(2026-01-01 00:00:05 UTC): #5 was deleted since the backup and its id given to a spool "
            "made later.") in out, out
    assert "✅ Saved dev's Spoolman backup" in out


def test_a_live_spool_registered_before_the_copys_at_its_newest_id_is_warned_never_a_success(
        backup, capsys):
    """Z2: the one thing warned about is what no backup of this Spoolman can hold, a live spool
    registered before the copy's spool of the same id. RED on d8f91436: both highest ids are 3, so
    it was called a success."""
    backup.made("dev", ids=(1, 2, 3), registered={3: datetime(2026, 2, 1, tzinfo=timezone.utc)})
    backup.spools = _live((1, 2, 3), registered={3: datetime(2026, 1, 15, tzinfo=timezone.utc)})
    assert backup.run("dev") == 1
    out = capsys.readouterr().out
    assert ("#3 in dev's Spoolman now was registered 2026-01-15 00:00:00 UTC, before the copy's #3 "
            "(2026-02-01 00:00:00 UTC), which no backup of dev's Spoolman can hold: check that this "
            "copy is dev's before relying on it.") in out, out
    assert "✅" not in out


def test_a_registered_time_that_cant_be_read_is_said_and_no_failure(backup, capsys):
    """Z2: with no time to set beside the copy's, the script says so; the marker is still the proof
    of which Spoolman. RED on d8f91436 (the words)."""
    backup.made("dev", ids=(1, 2, 3))
    backup.spools = [{"id": 1}, {"id": 2}, {"id": 3, "registered": "soon"}]
    assert backup.run("dev") == 0
    out = capsys.readouterr().out
    assert ("Couldn't set its newest spool, #3, beside dev's Spoolman's: the registered time "
            "Spoolman answered couldn't be read.") in out, out
    assert "✅ Saved dev's Spoolman backup" in out


def test_both_forms_of_a_registered_time_read_as_one(backup):
    """Z2: Spoolman keeps '2026-03-25 21:42:41.000000' (naive UTC) and answers '…T21:42:41Z'."""
    at = backup.mod.registered_at
    assert at("2026-03-25 21:42:41.000000") == at("2026-03-25T21:42:41Z") is not None
    assert at("2026-03-25T23:42:41+02:00") == at("2026-03-25 21:42:41")
    assert at("2026-03-25T21:42:41.900000Z") == at("2026-03-25 21:42:41")
    assert at("") is None and at(None) is None and at("soon") is None and at(5) is None


def test_a_file_spoolman_named_that_isnt_there_copies_nothing(backup, capsys):
    backup.post = _Answer({"path": "/data/backups/spoolman.db.9", "created": True})
    backup.made("dev")
    assert backup.run("dev") == 1
    assert "holds no such file" in capsys.readouterr().out
    assert not backup.out.exists() or os.listdir(str(backup.out)) == []


# --- Group 68's review (half 1) ----------------------------------------------------------------------

def _cut_off(error):
    """A copyfileobj stand-in that writes 100 bytes, then raises `error` (a copy cut off part-way)."""
    def cut(src, dst, *args, **kwargs):
        dst.write(src.read(100))
        raise error
    return cut


def test_a_copy_cut_off_part_way_leaves_nothing_under_its_name(backup, monkeypatch, capsys):
    """A3: a copy cut off part-way (a network blip: OSError 64) was left under its final name, so
    every later run said "already saved" and then that it wasn't Spoolman's database. Nothing is
    left now, and the next run copies it. RED on ecfdb201: the cut-off copy stayed, and the next run
    said "already saved"."""
    backup.made("dev")
    real = backup.mod.shutil.copyfileobj
    monkeypatch.setattr(backup.mod.shutil, "copyfileobj",
                        _cut_off(OSError(64, "The specified network name is no longer available")))
    assert backup.run("dev") == 1
    assert os.listdir(str(backup.out)) == []
    monkeypatch.setattr(backup.mod.shutil, "copyfileobj", real)
    capsys.readouterr()
    assert backup.run("dev") == 0
    out = capsys.readouterr().out
    assert "already saved" not in out and "Copied to" in out, out


def test_ctrl_c_during_the_copy_leaves_nothing_behind(backup, monkeypatch):
    """A3: Ctrl+C part-way. RED on ecfdb201: the cut-off copy stayed under its name."""
    backup.made("dev")
    monkeypatch.setattr(backup.mod.shutil, "copyfileobj", _cut_off(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        backup.run("dev")
    assert os.listdir(str(backup.out)) == []


@pytest.mark.parametrize("where", ("check", "rename", "error"))
def test_a_run_cut_short_while_the_copy_is_checked_or_named_leaves_nothing_behind(
        backup, monkeypatch, where):
    """The check of Group 68's review fixes (J7): only the copy itself removed its .part. A Ctrl+C
    while the copy was checked (a slow read over the share) or named, or an error nobody foresaw
    there, left spoolman-dev-….db.part in the folder. RED on d8f91436: the .part stayed."""
    backup.made("dev")
    if where == "rename":
        real = os.rename

        def rename(src, dst, *args, **kwargs):
            if str(src).endswith(".part"):
                raise KeyboardInterrupt()
            return real(src, dst, *args, **kwargs)
        monkeypatch.setattr(os, "rename", rename)
    else:
        error = KeyboardInterrupt() if where == "check" else TypeError("not foreseen")

        def check_copy(path):
            assert str(path).endswith(".part") and os.path.exists(path)
            raise error
        monkeypatch.setattr(backup.mod, "check_copy", check_copy)
    with pytest.raises(TypeError if where == "error" else KeyboardInterrupt):
        backup.run("dev")
    assert os.listdir(str(backup.out)) == []


def test_a_saved_copy_that_isnt_a_database_says_to_delete_it(backup, capsys):
    """A3: a file an older run left under the name, cut off: the words say what to do. RED on
    ecfdb201: only that it couldn't be read."""
    when = int(time.time()) - 60
    backup.made("dev", when=when)
    backup.out.mkdir()
    dest = backup.out / time.strftime("spoolman-dev-%Y-%m-%d_%H-%M-%S.db", time.localtime(when))
    dest.write_bytes(b"SQLite format 3\x00" + b"\x00" * 50)
    assert backup.run("dev") == 1
    out = capsys.readouterr().out
    assert "delete it" in out and str(dest) in out, out


def test_a_console_that_cant_show_emoji_never_fails_a_good_copy(backup, monkeypatch):
    """A4: with the output piped on Windows (cp1252), the "✅ Saved" line raised after the copy was
    saved, so a good backup ended with exit status 1, and a retry by hand rotates Spoolman's
    backups again. RED on ecfdb201: UnicodeEncodeError."""
    raw = io.BytesIO()
    console = io.TextIOWrapper(raw, encoding="cp1252", errors="strict", line_buffering=True)
    monkeypatch.setattr(sys, "stdout", console)
    backup.made("dev")
    assert backup.run("dev") == 0
    console.flush()
    assert b"Saved dev's Spoolman backup" in raw.getvalue()


def test_a_new_backup_whose_file_is_old_copies_nothing(backup, capsys):
    """A5: Spoolman said it made a backup just now (created: true), but the file it named in this
    folder is three weeks old: the folder isn't the one that Spoolman backs up into (its data
    moved, say). RED on ecfdb201: the old file was saved as today's backup, exit status 0."""
    backup.made("dev", when=time.time() - 21 * 86400)
    assert backup.run("dev") == 1
    out = capsys.readouterr().out
    assert "may not be the folder" in out and "Nothing was copied" in out, out
    assert not backup.out.exists() or os.listdir(str(backup.out)) == []


def test_a_copy_in_a_network_folder_is_checked_by_a_uri_sqlite_takes(backup, monkeypatch):
    """A6: SQLite refuses a URI with a host ("invalid uri authority"), which is how Path.as_uri()
    writes a network path (file://nas/...), so the check of a copy saved in a network folder always
    failed. The host goes into the URI's path. SQLite and Path.resolve are stood in for: opening the
    file would ask the network. RED on ecfdb201: file://nas/backups/..."""
    asked = []

    class _Conn:
        def execute(self, sql, params=()):
            row = ("2026-01-01 00:00:03.000000",) if params else (3, 3)
            return types.SimpleNamespace(fetchone=lambda: row)

        def close(self):
            pass

    def connect(database, **kwargs):
        asked.append((database, kwargs.get("uri")))
        return _Conn()

    monkeypatch.setattr(backup.mod.sqlite3, "connect", connect)
    monkeypatch.setattr(backup.mod.Path, "resolve", lambda self, *a, **k: self)
    assert backup.mod.check_copy(r"\\nas\backups\spoolman-dev-x.db") == (
        (3, 3, "2026-01-01 00:00:03.000000"), None)
    assert asked == [("file:////nas/backups/spoolman-dev-x.db?mode=ro", True)], asked


def test_a_local_copys_uri_keeps_its_odd_characters(backup, monkeypatch):
    """A6's control (passes on ecfdb201 too): a space, '#' and '%' in a local path stay escaped."""
    asked = []
    monkeypatch.setattr(backup.mod.sqlite3, "connect",
                        lambda database, **kw: asked.append(database) or (_ for _ in ()).throw(
                            backup.mod.sqlite3.OperationalError("stood in")))
    backup.mod.check_copy(r"D:\copies\a b#c%.db")
    assert asked == ["file:///D:/copies/a%20b%23c%25.db?mode=ro"], asked


class _NoNewFolders:
    """The script's `os`, but os.makedirs refuses: a test that names prod's share never makes a
    folder there, whatever the script does."""

    def __init__(self, made):
        self._made = made

    def __getattr__(self, name):
        return getattr(os, name)

    def makedirs(self, path, *args, **kwargs):
        self._made.append(path)
        raise AssertionError("the backup made a folder at %s" % path)


@pytest.mark.parametrize("where", ("prods_folder", "prods_share"))
def test_a_copy_folder_on_prods_share_is_refused_before_any_request(backup, monkeypatch, capsys, where):
    """A7: --out (or config.json's backup_directory) on prod's share put the copy there; nothing
    writes prod's share folders. RED on ecfdb201 for prods_folder (saved there, exit status 0);
    prods_share was never run on ecfdb201 (it would have asked the share)."""
    made = []
    monkeypatch.setattr(backup.mod, "os", _NoNewFolders(made))
    backup.made("dev")
    out = {"prods_folder": str(backup.share["prod"] / "copies"),
           "prods_share": r"\\TRUENAS\App_Data\Spoolman\SPOOLMAN_DIR_DATA\copies"}[where]
    assert backup.mod.main(["dev", "--out", out]) == 2
    assert "REFUSED" in capsys.readouterr().out
    assert backup.sent == [] and made == []
