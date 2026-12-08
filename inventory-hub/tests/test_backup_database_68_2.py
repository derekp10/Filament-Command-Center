"""Group 68.2: utilities/backup_database.py backs up the Spoolman that was asked, and says which.

It takes `dev` or `prod` as a required word, proves which share folder is dev's by the refresh's
marker (both rules, before any request), sends ONE backup request with a timeout, copies only the
file Spoolman named (never the newest .db it finds), names the copy by Spoolman and by the backup's
own time without writing over a file, checks it read-only and sets it beside what that Spoolman
holds now.

Offline: temp folders stand in for the TrueNAS share (through the refresh's FCC_REFRESH_*_DB
variables, which the script reads too), and every request is recorded and answered here, never
sent.
"""
import importlib.util
import json
import os
import sqlite3
import sys
import time
import types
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


def _database(path, ids):
    conn = sqlite3.connect(str(path))
    conn.execute("CREATE TABLE spool (id INTEGER PRIMARY KEY)")
    conn.executemany("INSERT INTO spool (id) VALUES (?)", [(i,) for i in ids])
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
                                  spools=[{"id": i} for i in (1, 2, 3)])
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

    def made(word, name="spoolman.db", ids=(1, 2, 3), when=None):
        path = share[word] / "backups" / name
        _database(path, ids)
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
    when = time.mktime((2026, 12, 8, 1, 2, 3, 0, 0, -1))
    backup.made("dev", when=when)
    assert backup.run("dev") == 0
    dest = backup.out / "spoolman-dev-2026-12-08_01-02-03.db"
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
    backup.spools = [{"id": i} for i in (1, 2, 3, 4)]
    assert backup.run("dev") == 0
    out = capsys.readouterr().out
    assert "The copy holds 3 spools (highest id 3); dev's Spoolman holds 4 now (highest id 4)" in out
    assert "✅ Saved dev's Spoolman backup" in out
    assert ("GET", DEV + "/api/v1/spool", {"params": {"allow_archived": "true"}, "timeout": 30}) in backup.sent


def test_a_copy_whose_highest_id_is_above_the_live_ones_is_warned_never_a_success(backup, capsys):
    backup.made("dev", ids=(1, 2, 3, 900))
    backup.spools = [{"id": i} for i in (1, 2, 3)]
    assert backup.run("dev") == 1
    out = capsys.readouterr().out
    assert "highest spool id is above dev's live one" in out and "✅" not in out


def test_a_file_spoolman_named_that_isnt_there_copies_nothing(backup, capsys):
    backup.post = _Answer({"path": "/data/backups/spoolman.db.9", "created": True})
    backup.made("dev")
    assert backup.run("dev") == 1
    assert "holds no such file" in capsys.readouterr().out
    assert not backup.out.exists() or os.listdir(str(backup.out)) == []
