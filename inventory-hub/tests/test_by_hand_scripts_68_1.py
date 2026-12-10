"""Group 68.1: no old script writes by accident.

The by-hand scripts that stay (utilities/export_to_csv.py, update_from_csv.py, dump_spoolman.py and
audit_duplicates.py) send nothing when imported, use dev's Spoolman unless told otherwise, refuse
prod before any request (however it was named: DEV_SPOOLMAN_URL, the repo-root config.json or an
argument; a reader takes prod only with --prod), and the one that writes does a dry run unless
--apply. update_from_csv.py writes only the comment, the used weight and the extra fields its sheet
changed, each extra in its wire form by its field's type, and never the location, the archived flag
or FCC's own slot and trail fields; only with its sheet's own snapshot, to the spool its export held
under each SpoolID, and never a cell Excel only saved in its own look (Group 68's check of the
review fixes, J2, J3 and J6).

And a source canary: every script outside inventory-hub/ (utilities/, setup-and-rebuild/, the repo
root, ptouch-data-pullers/, docs/ and any folder added later) that sends a write to a server, or
names prod Spoolman's port or prod FCC's address, reaches the one prod guard
(inventory-hub/prod_guard.py, directly or through utilities/project_config.py), unless it is allowed
below with its reason. What the canary can't see: an address built from pieces (a host in one
variable, ":8000" in another) doesn't name prod to it, though such a script's writes still need the
guard; a write sent through a module other than requests or urllib (http.client, httpx, a subprocess
running curl); a Session or a urllib Request made somewhere the script can't be read for it (a
helper's return value, a parameter, another module) and written through there; a verb chosen into a
variable and fetched by name (`getattr(requests, verb)`); requests or urllib reached through
importlib or __import__; a requests request prepared with a write method any way but
`requests.Request(...)` (`PreparedRequest().prepare(method=...)`); a Session, an opener or a urllib
Request kept in a container (a list, a dict) and used from there; a module, a call or a class of
requests or urllib reached by anything but an import or a plain assignment (a parameter, a return
value, a container); a Session subclass or a requests Request subclass the script makes; a star
import (`from requests import *`, `from urllib.request import *`); `urlretrieve` given a body (a
POST); a urllib Request given its data or its method by `setattr`; and a call of the guard that
doesn't guard the request (one run on another address). `sends_a_write` lists the forms it sees
(Group 68's review, C4: its list said "any import form" and missed urlopen with a body, a Session
called straight off its making, an aliased or self-held Session and a Request given its method after
it was made; the check of the review fixes, J4: it still missed a write verb handed to a helper,
kept in a name or put in partial(), a Session's send(), an opener's open() with a body, a Session
bound by := or a tuple, one kept on self and used through another name, and a Request's get_method
set to say POST; the end check of Group 68, A5: a Session, an opener or a Request kept in a
container or a second name, a Session class kept in a name, a Session subclass, a star import,
`urlretrieve` with a body and `setattr` were neither seen nor listed here, while its list still said
"any import form" and "kept in a name"; the check of the end check's fixes, M3: a Session bound in a
class body, requests, urllib.request, urlopen, build_opener or a Request class kept in a name, a
urllib Request subclass that sets its method and getattr on a Session's making were neither seen nor
listed, and a second name for a Session, an opener or a Request and a Session class kept in a name,
listed, are seen now).
No script in the repo uses any of them.

Offline: each script is loaded by its path, every request is recorded and answered here, never sent.
"""
import ast
import copy
import csv
import importlib.util
import json
import os
import re
import subprocess
import sys
import types
from urllib.parse import urlsplit

import pytest

HUB = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REPO = os.path.dirname(HUB)
UTILITIES = os.path.join(REPO, "utilities")
KEPT = ("export_to_csv", "update_from_csv", "dump_spoolman", "audit_duplicates")
PROD = "http://192.168.1.29:7912"
EXPORT_COLUMN = "Export (keep as is)"   # project_config.EXPORT_COLUMN, pinned below


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Answer:
    def __init__(self, data, status=200):
        self._data = data
        self.status_code = status
        self.text = json.dumps(data)

    def json(self):
        return copy.deepcopy(self._data)


@pytest.fixture
def scripts(monkeypatch, tmp_path):
    """utilities/ loaded by path: project_config reading a made-up repo config.json (none until
    `config` writes one), DEV_SPOOLMAN_URL unset, and every request recorded and answered from
    `answers` (by the URL's path), never sent."""
    monkeypatch.delenv("DEV_SPOOLMAN_URL", raising=False)
    pc = _load("project_config", os.path.join(UTILITIES, "project_config.py"))
    monkeypatch.setitem(sys.modules, "project_config", pc)
    config = tmp_path / "config.json"
    monkeypatch.setattr(pc, "REPO_CONFIG", str(config))
    sent = []
    answers = {}

    import requests
    import urllib.request

    def recorder(method):
        def call(url, *args, **kwargs):
            sent.append(types.SimpleNamespace(method=method, url=url, kwargs=kwargs))
            path = urlsplit(url).path
            if method == "GET":
                return _Answer(answers.get(path, []))
            return _Answer({"id": 0})
        return call

    for verb in ("get", "post", "patch", "put", "delete"):
        monkeypatch.setattr(requests, verb, recorder(verb.upper()))

    def tripwire(*args, **kwargs):
        raise AssertionError("a request went past the recording stand-ins")

    monkeypatch.setattr(requests.Session, "request", tripwire)
    monkeypatch.setattr(urllib.request, "urlopen", tripwire)

    def write_config(obj):
        config.write_text(json.dumps(obj), encoding="utf-8")

    def load(name):
        return _load("by_hand_" + name, os.path.join(UTILITIES, name + ".py"))

    return types.SimpleNamespace(load=load, sent=sent, answers=answers, config=write_config,
                                 pc=pc, tmp=tmp_path)


def _sheet(tmp_path, rows, name="edited.csv"):
    headers = []
    for row in rows:
        for k in row:
            if k not in headers:
                headers.append(k)
    path = tmp_path / name
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)
    return str(path)


def _rows(sheet):
    """A sheet's column names and rows."""
    with open(sheet, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames), list(reader)


def _write_rows(sheet, headers, rows):
    with open(sheet, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


def _snapshot(scripts, sheet, spools, token="fcc-0123456789ab"):
    """The snapshot export_to_csv.py writes beside its CSV, here for a sheet made by hand: `spools`
    as they were exported (Group 68's review, C1), the export's token in it and in the sheet's
    Export column (the check of the review fixes, J2), there with each row's own spool number
    (the end check of Group 68, A3)."""
    headers, rows = _rows(sheet)
    if EXPORT_COLUMN not in headers:
        _write_rows(sheet, headers + [EXPORT_COLUMN],
                    [dict(r, **{EXPORT_COLUMN: f"{token}#{r.get('SpoolID') or ''}"}) for r in rows])
    snap = scripts.load("export_to_csv").as_exported(spools, "http://192.168.1.29:7913",
                                                     "2026-12-08T07:00:00", token)
    with open(scripts.pc.snapshot_path(sheet), "w", encoding="utf-8") as f:
        json.dump(snap, f)
    return sheet


def _export(scripts, spools):
    """export_to_csv.py's own CSV of `spools`, with its snapshot: the CSV's path."""
    scripts.answers["/api/v1/spool"] = spools
    assert scripts.load("export_to_csv").main(["--out", str(scripts.tmp)]) == 0
    sheets = [os.path.join(str(scripts.tmp), f) for f in os.listdir(str(scripts.tmp))
              if f.startswith("Spoolman_Full_Firehose_") and f.endswith(".csv")]
    assert len(sheets) == 1, sheets
    return sheets[0]


def _export_to(scripts, spools, folder):
    """export_to_csv.py's own CSV of `spools` in `folder` (made if missing), with its snapshot: the
    CSV's path."""
    os.makedirs(folder, exist_ok=True)
    before = set(os.listdir(folder))
    scripts.answers["/api/v1/spool"] = spools
    assert scripts.load("export_to_csv").main(["--out", folder]) == 0
    made = [f for f in set(os.listdir(folder)) - before if f.endswith(".csv")]
    assert len(made) == 1, made
    return os.path.join(folder, made[0])


def _edit(sheet, sid, **cells):
    """A person's edit of a sheet: `cells` put in spool `sid`'s row, the rest as they were."""
    with open(sheet, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        headers, rows = reader.fieldnames, list(reader)
    for row in rows:
        if row["SpoolID"] == str(sid):
            row.update(cells)
    with open(sheet, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


# --- each kept script: no request at import, dev by default, prod refused --------------------------

@pytest.mark.parametrize("name", KEPT + ("project_config",))
def test_importing_a_kept_script_sends_nothing(scripts, name):
    scripts.load(name)
    assert scripts.sent == []


def _argv(scripts, name):
    if name == "update_from_csv":
        return [_sheet(scripts.tmp, [{"SpoolID": "5", "comment": "x"}])]
    return ["--out", str(scripts.tmp)]


@pytest.mark.parametrize("name", ("export_to_csv", "dump_spoolman", "update_from_csv"))
@pytest.mark.parametrize("way", ("DEV_SPOOLMAN_URL", "config.json", "--spoolman"))
def test_a_kept_script_aimed_at_prod_exits_2_before_any_request(scripts, monkeypatch, capsys, name, way):
    argv = _argv(scripts, name)
    if way == "DEV_SPOOLMAN_URL":
        monkeypatch.setenv("DEV_SPOOLMAN_URL", "http://truenas.lan:07912")
    elif way == "config.json":
        scripts.config({"server_ip": "TRUENAS", "spoolman_port": 7912})
    else:
        argv += ["--spoolman", PROD]
    mod = scripts.load(name)
    with pytest.raises(SystemExit) as stopped:
        mod.main(argv)
    assert stopped.value.code == 2
    assert scripts.sent == []
    assert "REFUSED" in capsys.readouterr().out


def test_the_writer_has_no_way_to_name_prod(scripts):
    mod = scripts.load("update_from_csv")
    with pytest.raises(SystemExit) as stopped:
        mod.main(_argv(scripts, "update_from_csv") + ["--prod"])
    assert stopped.value.code == 2 and scripts.sent == []


@pytest.mark.parametrize("name, path", (("export_to_csv", "/api/v1/spool"),
                                        ("dump_spoolman", "/api/v1/filament")))
def test_a_reader_reads_dev_by_default_and_prod_only_when_asked(scripts, capsys, name, path):
    mod = scripts.load(name)
    assert mod.main(["--out", str(scripts.tmp)]) == 0
    assert [(s.method, s.url) for s in scripts.sent] == [("GET", "http://192.168.1.29:7913" + path)]
    del scripts.sent[:]
    assert mod.main(["--out", str(scripts.tmp), "--prod"]) == 0
    assert [(s.method, s.url) for s in scripts.sent] == [("GET", PROD + path)]
    assert "(prod, read only)" in capsys.readouterr().out


# --- update_from_csv.py ------------------------------------------------------------------------------

FIELDS = [
    {"key": "product_url", "field_type": "text"},
    {"key": "spool_temp", "field_type": "integer"},
    {"key": "spool_type", "field_type": "choice", "multi_choice": False},
    {"key": "needs_label_print", "field_type": "boolean"},
    {"key": "container_slot", "field_type": "text"},
]


def _spool(**over):
    spool = {"id": 5, "comment": "old note", "used_weight": 100.0, "location": "SHELF-1",
             "archived": False, "initial_weight": 1000.0, "remaining_weight": 900.0,
             "extra": {"product_url": '"https://shop.example/a"', "spool_temp": "40",
                       "container_slot": '"2"', "needs_label_print": "false"},
             "filament": {"id": 9, "name": "Galaxy Black", "material": "PLA", "weight": 1000.0,
                          "vendor": {"id": 3, "name": "Maker"}, "extra": {}}}
    spool.update(over)
    return spool


def _edited_row(**over):
    row = {"SpoolID": "5", "comment": "new note", "used_weight": "120", "location": "SHELF-2",
           "archived": "True", "Extra: product_url": "https://shop.example/b",
           "Extra: container_slot": "3", "Extra: spool_temp": "40"}
    row.update(over)
    return row


def test_without_apply_it_writes_nothing_and_says_what_it_would_write(scripts, capsys):
    scripts.answers["/api/v1/field/spool"] = FIELDS
    scripts.answers["/api/v1/spool"] = [_spool()]
    mod = scripts.load("update_from_csv")
    assert mod.main([_snapshot(scripts, _sheet(scripts.tmp, [_edited_row()]), [_spool()])]) == 0
    assert [s.method for s in scripts.sent] == ["GET", "GET"]
    out = capsys.readouterr().out
    assert "comment 'old note' → 'new note'" in out
    assert "Dry run: 1 spool(s) would change" in out and "Nothing was written" in out


def test_it_writes_only_the_comment_the_used_weight_and_the_changed_extras(scripts, capsys):
    scripts.answers["/api/v1/field/spool"] = FIELDS
    scripts.answers["/api/v1/spool"] = [_spool()]
    mod = scripts.load("update_from_csv")
    sheet = _snapshot(scripts, _sheet(scripts.tmp, [_edited_row()]), [_spool()])
    assert mod.main([sheet, "--apply"]) == 0
    patches = [s for s in scripts.sent if s.method == "PATCH"]
    assert len(patches) == 1 and patches[0].url == "http://192.168.1.29:7913/api/v1/spool/5"
    # No location, no archived and no container_slot (FCC's own); spool_temp is unchanged; the
    # text field the old script's five-key list lacked goes out as a JSON string.
    assert patches[0].kwargs["json"] == {"comment": "new note", "used_weight": 120.0,
                                         "extra": {"product_url": '"https://shop.example/b"'}}
    out = capsys.readouterr().out
    assert "location 'SHELF-1' → 'SHELF-2': not written; change it in FCC" in out
    assert "archived False → True: not written" in out
    assert "Extra: container_slot → '3': FCC's own field, not written" in out
    assert "Wrote 1 of 1 changed spool(s)" in out


def test_an_unedited_export_writes_nothing(scripts, capsys):
    """The round trip: export_to_csv.py's own CSV, read back unedited, changes nothing. (The old
    script read columns the export doesn't write, and would have cleared every comment and location.)"""
    spool = _spool()
    scripts.answers["/api/v1/field/spool"] = FIELDS
    scripts.answers["/api/v1/spool"] = [spool]
    sheet = _export(scripts, [spool])
    mod = scripts.load("update_from_csv")
    del scripts.sent[:]
    assert mod.main([sheet, "--apply"]) == 0
    assert [s.method for s in scripts.sent] == ["GET", "GET"]
    assert "Wrote 0 of 0 changed spool(s)" in capsys.readouterr().out


def test_a_cell_the_sheet_left_as_exported_never_writes_an_older_value_back(scripts, capsys):
    """Group 68's review, C1: compared with Spoolman alone, an unedited cell wrote its exported value
    back over a change made since: #5, weighed after the export (used weight 100 -> 162.5), got its
    old weight back, and its comment and label flag too, beside #6's real edit. Each cell now meets
    the spool as exported (the snapshot export_to_csv.py writes beside its CSV) as well as the spool
    now, and only an edit is written. RED on ecfdb201."""
    scripts.answers["/api/v1/field/spool"] = FIELDS
    sheet = _export(scripts, [_spool(), _spool(id=6, comment="six")])
    flagged = dict(_spool()["extra"], needs_label_print="true")
    scripts.answers["/api/v1/spool"] = [
        _spool(used_weight=162.5, comment="weighed on the shelf", extra=flagged),
        _spool(id=6, comment="six")]
    _edit(sheet, 6, comment="six, relabelled")
    del scripts.sent[:]
    assert scripts.load("update_from_csv").main([sheet, "--apply"]) == 0
    patches = [(s.url, s.kwargs["json"]) for s in scripts.sent if s.method == "PATCH"]
    assert patches == [("http://192.168.1.29:7913/api/v1/spool/6", {"comment": "six, relabelled"})]
    out = capsys.readouterr().out
    assert ("3 cell(s) changed in Spoolman since the export and not in the sheet: left as Spoolman "
            "has them.") in out
    assert "#5:" not in out, out


def test_a_cell_edited_in_the_sheet_and_changed_in_spoolman_is_listed_not_written(scripts, capsys):
    """Group 68's review, C1: an edit is written only while Spoolman still holds what was exported.
    Edited in both, the cell is listed and not written; the row's other edit still goes. RED on
    ecfdb201 (it wrote 120 over the weighing)."""
    scripts.answers["/api/v1/field/spool"] = FIELDS
    sheet = _export(scripts, [_spool()])
    scripts.answers["/api/v1/spool"] = [_spool(used_weight=162.5)]
    _edit(sheet, 5, comment="new note", used_weight="120")
    del scripts.sent[:]
    assert scripts.load("update_from_csv").main([sheet, "--apply"]) == 0
    assert [s.kwargs["json"] for s in scripts.sent if s.method == "PATCH"] == [{"comment": "new note"}]
    out = capsys.readouterr().out
    assert ("#5: used_weight 120: not written: it changed in Spoolman since the export (100 → 162.5); "
            "export again and redo this edit") in out
    assert "1 cell(s) changed in the sheet and in Spoolman since the export: not written" in out


def test_a_sheet_without_its_snapshot_reads_and_writes_nothing(scripts, capsys):
    """Without the snapshot the script can't tell an edit from a change made in Spoolman since the
    export, so it sends nothing, and says where it looked and how to name it. RED on ecfdb201."""
    scripts.answers["/api/v1/field/spool"] = FIELDS
    scripts.answers["/api/v1/spool"] = [_spool()]
    sheet = _sheet(scripts.tmp, [_edited_row()])
    mod = scripts.load("update_from_csv")
    assert mod.main([sheet, "--apply"]) == 1
    assert scripts.sent == []
    out = capsys.readouterr().out
    assert f"No export snapshot for this sheet: {scripts.pc.snapshot_path(sheet)} isn't there" in out
    assert "--exported" in out and "Nothing was read or written." in out


def test_exported_names_the_snapshot_of_a_sheet_saved_under_another_name(scripts, capsys):
    scripts.answers["/api/v1/field/spool"] = FIELDS
    sheet = _export(scripts, [_spool()])
    renamed = os.path.join(str(scripts.tmp), "my edits.csv")
    os.rename(sheet, renamed)
    _edit(renamed, 5, comment="new note")
    del scripts.sent[:]
    mod = scripts.load("update_from_csv")
    assert mod.main([renamed, "--apply"]) == 1 and scripts.sent == []
    assert mod.main([renamed, "--apply", "--exported", scripts.pc.snapshot_path(sheet)]) == 0
    assert [s.kwargs["json"] for s in scripts.sent if s.method == "PATCH"] == [{"comment": "new note"}]


def test_a_row_its_snapshot_doesnt_hold_is_listed_not_written(scripts, capsys):
    """A row added to the sheet by hand (or a spool from another export) has no value as exported to
    tell an edit by. RED on ecfdb201 (it wrote #6's comment)."""
    scripts.answers["/api/v1/field/spool"] = FIELDS
    sheet = _export(scripts, [_spool()])
    with open(sheet, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        headers, rows = reader.fieldnames, list(reader)
    rows.append(dict(rows[0], SpoolID="6", comment="added by hand"))
    with open(sheet, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)
    scripts.answers["/api/v1/spool"] = [_spool(), _spool(id=6)]
    del scripts.sent[:]
    assert scripts.load("update_from_csv").main([sheet, "--apply"]) == 0
    assert [s.method for s in scripts.sent] == ["GET", "GET"]
    assert ("#6: not in the export's snapshot, so this script can't tell your edits from changes "
            "made in Spoolman since; not written") in capsys.readouterr().out


def test_the_export_writes_its_snapshot_beside_its_csv(scripts, capsys):
    scripts.answers["/api/v1/field/spool"] = FIELDS
    sheet = _export(scripts, [_spool(), _spool(id=6, comment="six")])
    with open(scripts.pc.snapshot_path(sheet), encoding="utf-8") as f:
        snap = json.load(f)
    assert snap["spoolman"] == "http://192.168.1.29:7913" and snap["exported_at"]
    assert sorted(snap["spools"]) == ["5", "6"]
    assert snap["spools"]["5"]["used_weight"] == 100.0 and "filament" not in snap["spools"]["5"]
    assert snap["spools"]["5"]["extra"] == _spool()["extra"]
    assert "with its snapshot" in capsys.readouterr().out


def test_a_sheet_excel_saved_in_its_own_code_page_is_said_in_words(scripts, capsys):
    """Group 68's review, C2: Excel 2013 (Derek's) saves a CSV in Windows' own code page, so a letter
    typed there with an accent stopped the update with a UnicodeDecodeError traceback. It says so in
    words now, naming the line, having read and written nothing. (A byte-order mark on the export
    would make it worse: Excel 2013 then saves every emoji and arrow as "?".) RED on ecfdb201."""
    scripts.answers["/api/v1/field/spool"] = FIELDS
    sheet = _export(scripts, [_spool()])
    with open(sheet, "rb") as f:
        raw = f.read()
    with open(sheet, "wb") as f:
        f.write(raw.replace(b"old note", "caf\u00e9 note".encode("cp1252")))
    del scripts.sent[:]
    assert scripts.load("update_from_csv").main([sheet, "--apply"]) == 1
    assert scripts.sent == []
    out = capsys.readouterr().out
    assert "The sheet isn't UTF-8 text: line 2 holds a byte that isn't (e9)" in out, out
    assert "Nothing was read or written." in out and "Traceback" not in out


def test_a_sheet_it_cant_open_is_said_in_words(scripts, monkeypatch, capsys):
    scripts.answers["/api/v1/field/spool"] = FIELDS
    sheet = _export(scripts, [_spool()])
    mod = scripts.load("update_from_csv")
    real_open = open

    def locked(path, *args, **kwargs):
        if os.path.abspath(str(path)) == os.path.abspath(sheet):
            raise PermissionError(13, "The process cannot access the file", sheet)
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr("builtins.open", locked)
    del scripts.sent[:]
    assert mod.main([sheet, "--apply"]) == 1
    assert scripts.sent == []
    out = capsys.readouterr().out
    assert "Couldn't read the sheet" in out and "close it there first" in out


# --- the check of the review fixes: the sheet's own export, the row's own spool, Excel's look --------

def test_the_export_ties_its_csv_to_its_snapshot_and_keeps_each_spools_filament(scripts):
    """The check of the review fixes, J2 / J3: every row's last column holds the export's token, the
    snapshot holds it too, and the snapshot keeps each spool's filament id. RED on d8f91436. Each
    row's cell names its own spool too (the end check of Group 68, A3)."""
    assert scripts.pc.EXPORT_COLUMN == EXPORT_COLUMN
    sheet = _export(scripts, [_spool(), _spool(id=6)])
    headers, rows = _rows(sheet)
    with open(scripts.pc.snapshot_path(sheet), encoding="utf-8") as f:
        snap = json.load(f)
    assert headers[-1] == EXPORT_COLUMN, headers
    assert snap["token"].startswith("fcc-")
    assert [r[EXPORT_COLUMN] for r in rows] == [f"{snap['token']}#{r['SpoolID']}" for r in rows], rows
    assert snap["spools"]["5"]["filament_id"] == 9 and "filament" not in snap["spools"]["5"]


def test_a_sheet_run_with_another_exports_snapshot_writes_nothing(scripts, capsys):
    """The check of the review fixes, J2: --exported named the snapshot of a later export, which held
    a print's charge (#5 at 150 g), so the sheet's 100 g read as an edit and was written back over
    it. A sheet and its snapshot carry one export's token now. RED on d8f91436."""
    scripts.answers["/api/v1/field/spool"] = FIELDS
    first = _export_to(scripts, [_spool()], str(scripts.tmp / "nine"))
    later = _export_to(scripts, [_spool(used_weight=150.0)], str(scripts.tmp / "eleven"))
    _edit(first, 5, comment="new note")
    scripts.answers["/api/v1/spool"] = [_spool(used_weight=150.0)]
    del scripts.sent[:]
    mod = scripts.load("update_from_csv")
    assert mod.main([first, "--apply", "--exported", scripts.pc.snapshot_path(later)]) == 1
    assert scripts.sent == []
    out = capsys.readouterr().out
    assert f"This sheet and {scripts.pc.snapshot_path(later)} come from different exports" in out, out
    assert "Nothing was read or written." in out
    assert mod.main([first, "--apply"]) == 0
    assert [s.kwargs["json"] for s in scripts.sent if s.method == "PATCH"] == [{"comment": "new note"}]


def test_a_row_pasted_from_another_export_is_listed_not_written(scripts, capsys):
    """J2: a row copied in from an older sheet carries that export's values as exported. Read
    against this sheet's snapshot, its older used weight was an edit, written back over the print
    charged since; it is listed now, and the sheet's own rows still go. RED on d8f91436."""
    scripts.answers["/api/v1/field/spool"] = FIELDS
    older = _export_to(scripts, [_spool(), _spool(id=6, comment="six")], str(scripts.tmp / "older"))
    newer = _export_to(scripts, [_spool(used_weight=150.0), _spool(id=6, comment="six")],
                       str(scripts.tmp / "newer"))
    headers, rows = _rows(newer)
    _, old_rows = _rows(older)
    pasted = dict([r for r in old_rows if r["SpoolID"] == "5"][0], comment="pasted note")
    rows = [pasted if r["SpoolID"] == "5" else dict(r, comment="six, relabelled") for r in rows]
    _write_rows(newer, headers, rows)
    scripts.answers["/api/v1/spool"] = [_spool(used_weight=150.0), _spool(id=6, comment="six")]
    del scripts.sent[:]
    assert scripts.load("update_from_csv").main([newer, "--apply"]) == 0
    patches = [(s.url.rsplit("/", 1)[1], s.kwargs["json"]) for s in scripts.sent if s.method == "PATCH"]
    assert patches == [("6", {"comment": "six, relabelled"})]
    out = capsys.readouterr().out
    assert "#5: this row came from another export" in out, out
    assert "1 row(s) not written" in out


def test_a_sheet_without_its_export_column_writes_nothing(scripts, capsys):
    """J2: the column ties a sheet to its export, so a sheet without it is matched to no snapshot.
    RED on d8f91436 (it wrote the comment)."""
    scripts.answers["/api/v1/field/spool"] = FIELDS
    sheet = _export(scripts, [_spool()])
    headers, rows = _rows(sheet)
    if EXPORT_COLUMN in headers:
        headers.remove(EXPORT_COLUMN)
    rows = [dict({k: v for k, v in r.items() if k != EXPORT_COLUMN}, comment="new note") for r in rows]
    _write_rows(sheet, headers, rows)
    del scripts.sent[:]
    assert scripts.load("update_from_csv").main([sheet, "--apply"]) == 1
    assert scripts.sent == []
    out = capsys.readouterr().out
    assert f"The sheet has no “{EXPORT_COLUMN}” column" in out and "Nothing was read or written." in out


def test_a_sheet_exported_from_another_spoolman_writes_nothing(scripts, capsys):
    """J2: a snapshot tells an edit from a change made since only in the Spoolman it was read from.
    RED on d8f91436 (it wrote the export's dev sheet to another Spoolman)."""
    scripts.answers["/api/v1/field/spool"] = FIELDS
    sheet = _export(scripts, [_spool()])
    _edit(sheet, 5, comment="new note")
    del scripts.sent[:]
    mod = scripts.load("update_from_csv")
    assert mod.main([sheet, "--apply", "--spoolman", "http://127.0.0.1:7999"]) == 1
    assert scripts.sent == []
    assert ("This sheet was exported from http://192.168.1.29:7913, and this run would write "
            "http://127.0.0.1:7999") in capsys.readouterr().out
    assert mod.main([sheet, "--apply", "--spoolman", "HTTP://192.168.1.29:7913/"]) == 0
    assert [s.kwargs["json"] for s in scripts.sent if s.method == "PATCH"] == [{"comment": "new note"}]


def test_a_second_export_in_the_same_minute_writes_over_nothing(scripts, monkeypatch):
    """J2: two exports in one minute shared one name, so the second wrote over the first's CSV and
    the edits made in it were lost. RED on d8f91436."""
    import datetime as dt
    mod = scripts.load("export_to_csv")

    class Frozen(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return dt.datetime(2026, 12, 8, 9, 0, 5)

    monkeypatch.setattr(mod, "datetime", Frozen)
    scripts.answers["/api/v1/spool"] = [_spool()]
    assert mod.main(["--out", str(scripts.tmp)]) == 0
    first = os.path.join(str(scripts.tmp), "Spoolman_Full_Firehose_2026-12-08_09-00.csv")
    _edit(first, 5, comment="edited in the first")
    assert mod.main(["--out", str(scripts.tmp)]) == 0
    assert _rows(first)[1][0]["comment"] == "edited in the first"
    assert sorted(f for f in os.listdir(str(scripts.tmp)) if f.startswith("Spoolman_Full_Firehose_")) == [
        "Spoolman_Full_Firehose_2026-12-08_09-00.as-exported.json",
        "Spoolman_Full_Firehose_2026-12-08_09-00.csv",
        "Spoolman_Full_Firehose_2026-12-08_09-00_2.as-exported.json",
        "Spoolman_Full_Firehose_2026-12-08_09-00_2.csv"]


def test_a_spool_number_given_to_another_spool_gets_nothing(scripts, capsys):
    """The check of the review fixes, J3: dev's Spoolman gives a deleted spool's number to the next
    spool made, so the sheet's #230, deleted since, sent its 250 g to the new #230. RED on d8f91436."""
    scripts.answers["/api/v1/field/spool"] = FIELDS
    sheet = _export(scripts, [_spool(id=230, used_weight=0.0, registered="2026-12-01T10:00:00Z")])
    _edit(sheet, 230, used_weight="250")
    scripts.answers["/api/v1/spool"] = [_spool(id=230, used_weight=0.0,
                                               registered="2026-12-08T09:00:00Z")]
    del scripts.sent[:]
    assert scripts.load("update_from_csv").main([sheet, "--apply"]) == 0
    assert [s for s in scripts.sent if s.method == "PATCH"] == []
    assert ("#230: Spoolman's #230 was registered 2026-12-08 09:00:00, and the export's #230 "
            "2026-12-01 10:00:00, so the number now names another spool; not written"
            ) in capsys.readouterr().out


@pytest.mark.parametrize("keep_its_row, same_filament", [(True, True), (False, False), (False, True)],
                         ids=["two-rows-one-id", "another-filament", "registered-another-time"])
def test_a_row_whose_spoolid_was_typed_over_gets_nothing(scripts, capsys, keep_its_row, same_filament):
    """J3: row #5's SpoolID typed as 6 sent #5's comment and used weight to #6 (300 g became 100 g).
    With #6's own row still there, two rows have one SpoolID; without it, the row's Filament_id or
    its registered cell isn't #6's. RED on d8f91436."""
    scripts.answers["/api/v1/field/spool"] = FIELDS
    five = _spool(registered="2026-02-11T04:07:24Z")
    six = _spool(id=6, comment="six", used_weight=300.0, registered="2026-03-01T12:00:00Z")
    if not same_filament:
        six["filament"] = dict(six["filament"], id=14, name="Other")
    sheet = _export(scripts, [five, six])
    headers, rows = _rows(sheet)
    rows = [dict(r, SpoolID="6", comment="a") if r["SpoolID"] == "5" else r for r in rows
            if keep_its_row or r["SpoolID"] != "6"]
    _write_rows(sheet, headers, rows)
    scripts.answers["/api/v1/spool"] = [five, six]
    del scripts.sent[:]
    assert scripts.load("update_from_csv").main([sheet, "--apply"]) == 0
    assert [s for s in scripts.sent if s.method == "PATCH"] == []
    out = capsys.readouterr().out
    if keep_its_row:
        assert "#6: 2 rows of the sheet have this SpoolID, so none of them is written" in out, out
    elif not same_filament:
        assert "#6: this row's Filament_id is 9, and the export's #6 was on filament #14" in out, out
    else:
        assert ("#6: this row's registered is 2026-02-11 04:07:24, and the export's #6 was "
                "registered 2026-03-01 12:00:00") in out, out


@pytest.mark.parametrize("case", ["columns-trimmed", "twins"])
def test_a_typed_over_spoolid_gets_nothing_where_the_other_cells_cant_tell(scripts, capsys, case):
    """The end check of Group 68 (A3): J3's Filament_id and registered checks need those cells. A
    sheet trimmed to the columns being edited has neither, and two spools of one filament made in
    one minute (the wizard makes a batch so) can't be told apart by them once Excel shows registered
    to the minute: row #5's SpoolID typed as 6 then sent #5's comment and its untouched used weight
    to #6 (300 g used became 100 g). Each row's Export cell names its own spool now. RED on
    e4e4d5c9."""
    scripts.answers["/api/v1/field/spool"] = FIELDS
    five = _spool(registered="2026-02-11T04:07:07Z")
    six = _spool(id=6, comment="six", used_weight=300.0, registered="2026-02-11T04:07:24Z")
    if case == "columns-trimmed":
        six["filament"] = dict(six["filament"], id=14, name="Other")
    sheet = _export(scripts, [five, six])
    headers, rows = _rows(sheet)
    if case == "columns-trimmed":
        headers = [h for h in headers if h in ("SpoolID", "comment", "used_weight", EXPORT_COLUMN)]
        rows = [{h: r[h] for h in headers} for r in rows]
    else:
        assert "registered" in headers, headers
        rows = [dict(r, registered="2/11/2026 4:07") for r in rows]
    rows = [dict(r, SpoolID="6", comment="dried 12-09") for r in rows if r["SpoolID"] == "5"]
    _write_rows(sheet, headers, rows)
    scripts.answers["/api/v1/spool"] = [five, six]
    del scripts.sent[:]
    assert scripts.load("update_from_csv").main([sheet, "--apply"]) == 0
    assert [s for s in scripts.sent if s.method == "PATCH"] == []
    out = capsys.readouterr().out
    assert (f"#6: this row's “{EXPORT_COLUMN}” cell says it is #5's row, so its SpoolID may have "
            f"been typed over; not written") in out, out


def test_an_export_cell_that_names_no_spool_writes_nothing_for_its_row(scripts, capsys):
    """A3: a row whose Export cell holds the token alone (an export from before each cell named
    its spool, or a cell trimmed by hand) can't show whether its SpoolID was typed over, so it is
    listed, not written, and says to export again."""
    scripts.answers["/api/v1/field/spool"] = FIELDS
    sheet = _export(scripts, [_spool()])
    headers, rows = _rows(sheet)
    rows = [dict(r, comment="new note", **{EXPORT_COLUMN: r[EXPORT_COLUMN].split("#")[0]}) for r in rows]
    _write_rows(sheet, headers, rows)
    scripts.answers["/api/v1/spool"] = [_spool()]
    del scripts.sent[:]
    assert scripts.load("update_from_csv").main([sheet, "--apply"]) == 0
    assert [s for s in scripts.sent if s.method == "PATCH"] == []
    out = capsys.readouterr().out
    assert f"#5: this row's “{EXPORT_COLUMN}” cell names no spool" in out, out
    assert "Export again" in out, out


def test_a_sheet_excel_saved_with_nothing_typed_writes_and_lists_nothing(scripts, capsys):
    """The check of the review fixes, J6: Excel 2013 saves many cells in its own look even when
    nothing in them was typed (the verifier's real Excel run: FALSE for False, 1000 for 1000.0,
    6.92257E+12 for a long lot number, 2/11/2026 4:07 for a time, 4-Mar for a comment of 3-4, 42 for
    0042). Read as edits, the long numbers were listed as changed, and the two comments were written
    to Spoolman. Its look of the registered cell still shows each row's own spool. RED on d8f91436."""
    scripts.answers["/api/v1/field/spool"] = FIELDS
    spools = [_spool(comment="3-4", lot_nr="6922572262188", external_id="88210012345678",
                     registered="2026-02-11T04:07:24Z"),
              _spool(id=6, comment="0042", registered="2026-02-12T08:30:59Z")]
    sheet = _export(scripts, spools)
    excel = {"3-4": "4-Mar", "0042": "42", "6922572262188": "6.92257E+12",
             "88210012345678": "8.821E+13", "2026-02-11 04:07:24": "2/11/2026 4:07",
             "2026-02-12 08:30:59": "2/12/2026 8:30", "False": "FALSE", "false": "FALSE",
             "True": "TRUE", "true": "TRUE", "1000.0": "1000", "100.0": "100", "900.0": "900"}
    headers, rows = _rows(sheet)
    _write_rows(sheet, headers, [{k: excel.get(v, v) for k, v in r.items()} for r in rows])
    scripts.answers["/api/v1/spool"] = spools
    del scripts.sent[:]
    assert scripts.load("update_from_csv").main([sheet, "--apply"]) == 0
    assert [s for s in scripts.sent if s.method == "PATCH"] == []
    out = capsys.readouterr().out
    assert "not written" not in out and "Wrote 0 of 0" in out, out


def test_a_comment_edited_away_from_a_date_like_one_is_still_written(scripts):
    """J6: Excel's look of the exported comment is no edit; a comment the person changed still is."""
    scripts.answers["/api/v1/field/spool"] = FIELDS
    sheet = _export(scripts, [_spool(comment="3-4")])
    _edit(sheet, 5, comment="dried 3-4 days")
    scripts.answers["/api/v1/spool"] = [_spool(comment="3-4")]
    del scripts.sent[:]
    assert scripts.load("update_from_csv").main([sheet, "--apply"]) == 0
    assert [s.kwargs["json"] for s in scripts.sent if s.method == "PATCH"] == [
        {"comment": "dried 3-4 days"}]


@pytest.mark.parametrize("exported, excel", [
    ("true", "TRUE"), ("False", "FALSE"), ("0042", "42"), ("1000.0", "1000"), ("009639", "9639"),
    ("6922572262188", "6.92257E+12"), ("88210012345678", "8.821E+13"), ("1.50", "1.5"),
    ("3.14159265358979", "3.141592654"), ("1e3", "1.00E+03"),
    ("2026-02-11 04:07:24", "2/11/2026 4:07"), ("2026-02-11 04:07:44", "2/11/2026 4:08"),
    ("2026-02-11", "2/11/2026"), ("3-4", "4-Mar"), ("3/4", "4-Mar"), ("03/04/26", "3/4/2026"),
    ("04:07", "4:07"),
    # The end check of Group 68, A4: four more forms this PC's Excel 2013 rewrote on an untouched
    # save (2026-12-08), each then written to Spoolman as the person's edit.
    ("2026/02/11", "2/11/2026"), ("1/2/3", "1/2/2003"), ("12-2025", "Dec-25"), ("Mar 4", "4-Mar"),
])
def test_excels_look_of_an_exported_value_is_no_edit(scripts, exported, excel):
    assert excel in scripts.load("update_from_csv").excel_renderings(exported)


@pytest.mark.parametrize("exported, typed", [("3-4", "3-5"), ("12.5", "13"), ("0042", "43"),
                                             ("note", "NOTE"), ("2026-02-11", "2/12/2026"),
                                             ("13-4", "4-13"), ("Mar 4", "5-Mar"), ("12-2025", "Nov-25"),
                                             ("13-2025", "Jan-25"), ("Abc 4", "4-Abc"),
                                             ("2026/02/30", "3/2/2026")])
def test_a_value_excel_wouldnt_make_of_the_exported_one_is_an_edit(scripts, exported, typed):
    assert typed not in scripts.load("update_from_csv").excel_renderings(exported)


def test_a_blank_extra_cell_clears_nothing_and_an_unknown_field_is_listed(scripts, capsys):
    scripts.answers["/api/v1/field/spool"] = FIELDS
    scripts.answers["/api/v1/spool"] = [_spool()]
    mod = scripts.load("update_from_csv")
    row = {"SpoolID": "5", "Extra: product_url": "", "Extra: old_notes": "hello",
           "Extra: spool_temp": "warm"}
    assert mod.main([_snapshot(scripts, _sheet(scripts.tmp, [row]), [_spool()]), "--apply"]) == 0
    assert [s.method for s in scripts.sent] == ["GET", "GET"]
    out = capsys.readouterr().out
    assert "Extra: product_url emptied in the sheet: not cleared" in out
    assert "Extra: old_notes: Spoolman has no spool field of that name; not written" in out
    assert "Extra: spool_temp isn't a number: 'warm': not written" in out


def test_a_write_spoolman_refuses_is_said_and_fails_the_run(scripts, monkeypatch, capsys):
    import requests
    scripts.answers["/api/v1/field/spool"] = FIELDS
    scripts.answers["/api/v1/spool"] = [_spool()]
    mod = scripts.load("update_from_csv")
    monkeypatch.setattr(requests, "patch", lambda url, **kw: _Answer({"message": "nope"}, status=400))
    assert mod.main([_snapshot(scripts, _sheet(scripts.tmp, [_edited_row()]), [_spool()]), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "Spoolman answered HTTP 400" in out and "1 failed" in out


@pytest.mark.parametrize("cell, field, want", [
    ('"abc"', {"field_type": "text"}, "abc"),
    ("abc", {"field_type": "text"}, "abc"),
    ('"Cardboard"', {"field_type": "choice", "multi_choice": False}, "Cardboard"),
    ("2", {"field_type": "integer"}, 2),
    ("2.0", {"field_type": "integer"}, 2),
    ("1.5", {"field_type": "float"}, 1.5),
    ("TRUE", {"field_type": "boolean"}, True),
    ("Matte, Silk", {"field_type": "choice", "multi_choice": True}, ["Matte", "Silk"]),
    ('["Matte"]', {"field_type": "choice", "multi_choice": True}, ["Matte"]),
    ("[190, 220]", {"field_type": "integer_range"}, [190, 220]),
    ("", {"field_type": "text"}, None),
])
def test_a_cell_is_read_by_its_fields_type(scripts, cell, field, want):
    assert scripts.load("update_from_csv").sheet_value(cell, field) == want


@pytest.mark.parametrize("cell, field", [("2.5", {"field_type": "integer"}),
                                         ("maybe", {"field_type": "boolean"}),
                                         ("[1]", {"field_type": "float_range"})])
def test_a_cell_its_field_cant_hold_is_refused(scripts, cell, field):
    mod = scripts.load("update_from_csv")
    with pytest.raises(mod.CellError):
        mod.sheet_value(cell, field)


def test_the_writers_list_of_fccs_own_fields_is_spoolman_apis(scripts):
    import spoolman_api
    assert scripts.load("update_from_csv").FCC_OWN_EXTRAS == frozenset(spoolman_api.SYSTEM_MANAGED_EXTRAS)


# --- the readers ------------------------------------------------------------------------------------

def test_the_export_leaves_archived_spools_out_unless_asked(scripts):
    mod = scripts.load("export_to_csv")
    assert mod.main(["--out", str(scripts.tmp)]) == 0
    assert scripts.sent[-1].kwargs.get("params") is None
    assert mod.main(["--out", str(scripts.tmp), "--archived"]) == 0
    assert scripts.sent[-1].kwargs.get("params") == {"allow_archived": "true"}


def test_the_dump_lists_every_field_of_every_filament(scripts):
    scripts.answers["/api/v1/filament"] = [
        {"id": 1, "name": "Galaxy Black", "material": "PLA", "density": 1.24, "weight": 1000.0,
         "multi_color_hexes": None, "color_hex": "1A1A1A",
         "vendor": {"id": 2, "name": "Maker", "extra": {"website": '"https://maker.example"'}},
         "extra": {"nozzle_temp_max": "230", "filament_attributes": '["Matte"]'}},
        {"id": 2, "name": "No spools at all", "material": "PETG", "vendor": None, "extra": {}},
    ]
    mod = scripts.load("dump_spoolman")
    assert mod.main(["--out", str(scripts.tmp)]) == 0
    out = [f for f in os.listdir(str(scripts.tmp)) if f.startswith("Spoolman_Filaments_")]
    with open(os.path.join(str(scripts.tmp), out[0]), encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert [r["id"] for r in rows] == ["1", "2"]
    for col in ("name", "material", "density", "weight", "color_hex", "multi_color_hexes",
                "Vendor_name", "Vendor_Extra: website", "Extra: nozzle_temp_max",
                "Extra: filament_attributes"):
        assert col in rows[0], col
    assert rows[0]["Extra: nozzle_temp_max"] == "230"


def test_every_request_a_kept_script_sends_has_a_timeout(scripts):
    scripts.answers["/api/v1/field/spool"] = FIELDS
    scripts.answers["/api/v1/spool"] = [_spool()]
    scripts.load("export_to_csv").main(["--out", str(scripts.tmp)])
    scripts.load("dump_spoolman").main(["--out", str(scripts.tmp)])
    sheet = _snapshot(scripts, _sheet(scripts.tmp, [_edited_row()]), [_spool()])
    scripts.load("update_from_csv").main([sheet, "--apply"])
    assert {s.method for s in scripts.sent} == {"GET", "PATCH"}
    assert all((s.kwargs.get("timeout") or 0) > 0 for s in scripts.sent), \
        [(s.method, s.url) for s in scripts.sent if not s.kwargs.get("timeout")]


# --- the source canary: every script outside inventory-hub/ reaches the one guard ------------------

# A script here may send a write, or name prod, without reaching prod_guard. Each is a deliberate prod
# action or a demo.
ALLOWED = {
    "setup-and-rebuild/setup_fields.py": "the deploy runs it against prod's Spoolman on purpose",
    "ptouch-data-pullers/auto_generate_labels.py": "it reads prod's Spoolman on purpose (GETs only, "
                                                   "with timeouts) to make prod's labels",
    "docs/readme-demo/seed.py": "it writes only the README demo's own Spoolman (127.0.0.1:7999), "
                                "which it asserts",
}
WRITE_VERBS = {"post", "patch", "put", "delete", "request"}
GUARD_CALLS = {"refuse_prod_spoolman", "choose_spoolman", "prod_spoolman_refusal",
               "names_prod_spoolman", "names_prod_fcc", "is_prod_share_path"}
GUARD_MODULES = {"prod_guard", "project_config"}
PROD_SPOOLMAN_PORT_RE = re.compile(r"(?<![\w.])0*7912(?!\d)")
PROD_FCC_RE = re.compile(r"(?:192\.168\.1\.29|truenas(?:\.local)?)\s*:\s*0*8000(?!\d)", re.I)


def _call_name(func):
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return None


def _base_name(node):
    while isinstance(node, ast.Attribute):
        node = node.value
    return node.id if isinstance(node, ast.Name) else None


def _dotted(node):
    """`a.b.c` as text for a chain of attributes on a name (`s`, `self.s`), else None."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _is_get_or_head(node):
    return isinstance(node, ast.Constant) and str(node.value).upper() in ("GET", "HEAD")


def _bound(node):
    """(target, value) for each name an assignment, an annotated assignment, a `with` or a walrus
    binds, a tuple or list unpacked element by element (`s, n = requests.Session(), 0`)."""
    if isinstance(node, ast.Assign):
        items = [(t, node.value) for t in node.targets]
    elif isinstance(node, (ast.AnnAssign, ast.NamedExpr)):
        items = [(node.target, node.value)]
    elif isinstance(node, ast.withitem) and node.optional_vars is not None:
        items = [(node.optional_vars, node.context_expr)]
    else:
        return []
    out = []
    while items:
        target, value = items.pop()
        if (isinstance(target, (ast.Tuple, ast.List)) and isinstance(value, (ast.Tuple, ast.List))
                and len(target.elts) == len(value.elts)):
            items.extend(zip(target.elts, value.elts))
        else:
            out.append((target, value))
    return out


def sends_a_write(tree):
    """Whether a script sends anything but a read: a requests write verb in these import forms
    (`requests.post`, `import requests as r`, `from requests import post`, `requests.api.post`,
    `getattr(requests, "post")`), called or only named (handed to a helper, kept in a name, put in
    `functools.partial`), `requests.request`, a requests Session's write or its `send()` (the
    Session made by `requests.Session()` or `from requests import Session` under any name, and
    written through the name its making is bound to: a plain name, an attribute assigned as
    `self.s = ...` or a name bound in a class body (either reached through any name: `c.s`, `C.s`),
    a second name it is assigned to (`t = s`), an annotated name, a `with`, a walrus or a tuple, or
    called straight off its making, or handed to `getattr` with a write verb), a `requests.Request`
    given a write method or a body, a urllib Request with a body or a method that isn't GET or HEAD
    (the refresh's way), or given one after it is made (`req.method = "POST"`, `req.data = ...`, a
    `get_method` that doesn't answer GET or HEAD), a urllib Request subclass whose `method` or
    `get_method` doesn't say GET or HEAD, `urlopen` with a body, and an opener's `open()` with a body
    (`build_opener()`), in each import form of urllib.request but a star import, and through a name
    a plain assignment gives a module, a call or a class of either (`R = requests`,
    `ur = urllib.request`, `go = urllib.request.urlopen`, `S = requests.Session`) (Group 68's review,
    C4; the check of the review fixes, J4; the check of the end check's fixes, M3). The module's
    docstring lists the forms it can't see (the end check of Group 68, A5)."""
    req_names, verb_names, session_names, req_request_names = set(), set(), set(), set()
    urllib_names, urlreq_names, urlopen_names, opener_names = {"urllib"}, set(), set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                top = a.name.split(".")[0]
                if top == "requests":
                    req_names.add(a.asname or "requests")
                elif top == "urllib" and a.asname:
                    urllib_names.add(a.asname)
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] == "requests":
                for a in node.names:
                    if a.name in WRITE_VERBS:
                        verb_names.add(a.asname or a.name)
                    elif a.name in ("Session", "session"):
                        session_names.add(a.asname or a.name)
                    elif a.name in ("api", "sessions", "models"):
                        req_names.add(a.asname or a.name)
                    elif a.name == "Request":
                        req_request_names.add(a.asname or a.name)
            elif node.module == "urllib":
                for a in node.names:
                    if a.name == "request":
                        urllib_names.add(a.asname or a.name)
            elif node.module == "urllib.request":
                for a in node.names:
                    if a.name == "Request":
                        urlreq_names.add(a.asname or a.name)
                    elif a.name == "urlopen":
                        urlopen_names.add(a.asname or a.name)
                    elif a.name in ("build_opener", "OpenerDirector"):
                        opener_names.add(a.asname or a.name)
    # M3: a module, a call or a class of either kept in a name by a plain assignment (`R = requests`,
    # `ur = urllib.request`, `go = urllib.request.urlopen`, `S = requests.Session`), followed on.
    kinds = ((req_names, req_names, ("api", "sessions", "models")), (urllib_names, urllib_names, ("request",)),
             (urlreq_names, urllib_names, ("Request",)), (urlopen_names, urllib_names, ("urlopen",)),
             (opener_names, urllib_names, ("build_opener", "OpenerDirector")),
             (session_names, req_names, ("Session", "session")), (req_request_names, req_names, ("Request",)))
    bindings = [(node, target, value) for node in ast.walk(tree) for target, value in _bound(node)]
    while True:
        before = sum(len(names) for names, _, _ in kinds)
        for _, target, value in bindings:
            if not isinstance(target, ast.Name):
                continue
            for names, bases, attrs in kinds:
                if ((isinstance(value, ast.Name) and value.id in names)
                        or (isinstance(value, ast.Attribute) and value.attr in attrs
                            and _base_name(value) in bases)):
                    names.add(target.id)
        if sum(len(names) for names, _, _ in kinds) == before:
            break

    def makes(value, attr, names):
        """Whether `value` calls urllib's or requests' `attr` (Session, Request, build_opener) in an
        import form."""
        if not isinstance(value, ast.Call):
            return False
        func = value.func
        if isinstance(func, ast.Attribute):
            return func.attr in attr and _base_name(func) in (req_names if "Session" in attr
                                                              else urllib_names)
        return isinstance(func, ast.Name) and func.id in names

    sessions, session_attrs, url_requests, openers = set(), set(), set(), set()

    def is_session(node):
        return (_dotted(node) in sessions or makes(node, ("Session", "session"), session_names)
                or (isinstance(node, ast.Attribute) and node.attr in session_attrs))

    def is_opener(node):
        return _dotted(node) in openers or makes(node, ("build_opener", "OpenerDirector"), opener_names)

    # A binding in a class body is an attribute of its class (M3: `class C: s = requests.Session()`
    # is written through `self.s` or `C.s`), and a second name for one is that one (`t = s`).
    class_level = {id(stmt) for c in ast.walk(tree) if isinstance(c, ast.ClassDef) for stmt in c.body}
    while True:
        before = len(sessions) + len(session_attrs) + len(url_requests) + len(openers)
        for node, target, value in bindings:
            held = _dotted(target)
            if held is None:
                continue
            if is_session(value):
                sessions.add(held)
                if isinstance(target, ast.Attribute):
                    session_attrs.add(target.attr)
                elif id(node) in class_level:
                    session_attrs.add(held)
            if makes(value, ("Request",), urlreq_names) or _dotted(value) in url_requests:
                url_requests.add(held)
            if is_opener(value):
                openers.add(held)
        if len(sessions) + len(session_attrs) + len(url_requests) + len(openers) == before:
            break
    # A urllib Request subclass that sets its method (M3: Python's documented way, "Subclasses may
    # indicate a different default method by setting the method attribute in the class itself").
    for node in ast.walk(tree):
        if not (isinstance(node, ast.ClassDef) and any(
                (isinstance(b, ast.Name) and b.id in urlreq_names)
                or (isinstance(b, ast.Attribute) and b.attr == "Request" and _base_name(b) in urllib_names)
                for b in node.bases)):
            continue
        for stmt in node.body:
            if any(isinstance(t, ast.Name) and t.id == "method" and not _is_get_or_head(v)
                   for t, v in _bound(stmt)):
                return True
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and stmt.name == "get_method":
                said = [r.value for r in ast.walk(stmt) if isinstance(r, ast.Return)]
                if not said or not all(v is not None and _is_get_or_head(v) for v in said):
                    return True

    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in WRITE_VERBS and (
                _base_name(node) in req_names or is_session(node.value)):
            return True   # called, or only named: handed to a helper, kept, put in partial()
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in verb_names:
            return True
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                if not (isinstance(t, ast.Attribute) and _dotted(t.value) in url_requests):
                    continue
                if t.attr == "data" or (t.attr == "method" and not _is_get_or_head(node.value)):
                    return True
                if t.attr == "get_method" and not (isinstance(node.value, ast.Lambda)
                                                   and _is_get_or_head(node.value.body)):
                    return True
            continue
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = _call_name(func)
        if isinstance(func, ast.Attribute) and name == "send" and is_session(func.value):
            return True
        if ((isinstance(func, ast.Attribute) and name == "Request" and _base_name(func) in req_names)
                or (isinstance(func, ast.Name) and name in req_request_names)):
            kw = {k.arg: k.value for k in node.keywords}
            method = node.args[0] if node.args else kw.get("method")
            if method is not None and not _is_get_or_head(method):
                return True
            if any(kw.get(k) is not None for k in ("data", "json", "files")):
                return True
        if (isinstance(func, ast.Attribute) and name == "open" and is_opener(func.value)
                and (len(node.args) >= 2 or any(k.arg == "data" for k in node.keywords))):
            return True
        if (isinstance(func, ast.Call) and _call_name(func.func) == "getattr" and len(func.args) >= 2
                and isinstance(func.args[1], ast.Constant) and func.args[1].value in WRITE_VERBS
                and (_base_name(func.args[0]) in req_names or is_session(func.args[0]))):
            return True
        if ((isinstance(func, ast.Attribute) and name == "urlopen" and _base_name(func) in urllib_names)
                or (isinstance(func, ast.Name) and name in urlopen_names)):
            if len(node.args) >= 2 or any(k.arg == "data" for k in node.keywords):
                return True
        if makes(node, ("Request",), urlreq_names):
            kw = {k.arg: k.value for k in node.keywords}
            method = kw.get("method")
            if method is not None and not _is_get_or_head(method):
                return True
            if method is None and (kw.get("data") is not None or len(node.args) >= 2):
                return True
    return False


def reaches_the_guard(tree):
    """Whether a script calls one of the guard's checks on prod_guard or project_config (or a name
    it imported from them)."""
    imported = set()
    modules = set(GUARD_MODULES)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in GUARD_MODULES:
            imported.update(a.asname or a.name for a in node.names if a.name in GUARD_CALLS)
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name in GUARD_MODULES:
                    modules.add(a.asname or a.name)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _call_name(node.func)
        if isinstance(node.func, ast.Attribute) and name in GUARD_CALLS and _base_name(node.func) in modules:
            return True
        if isinstance(node.func, ast.Name) and name in imported:
            return True
    return False


def names_prod(source):
    return bool(PROD_SPOOLMAN_PORT_RE.search(source) or PROD_FCC_RE.search(source))


def _scripts_outside_the_app():
    try:
        out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "*.py"],
                             cwd=REPO, capture_output=True, text=True, timeout=60, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        pytest.skip("git isn't available to list the repo's scripts")
    return sorted(p for p in out.splitlines()
                  if p and not p.startswith("inventory-hub/") and os.path.isfile(os.path.join(REPO, p)))


@pytest.mark.parametrize("source, writes", [
    ("import requests\nrequests.post('http://x', json={})", True),
    ("import requests as r\nr.patch('http://x')", True),
    ("from requests import put as p\np('http://x')", True),
    ("import requests\nrequests.api.delete('http://x')", True),
    ("import requests\nrequests.request('POST', 'http://x')", True),
    ("import requests\ns = requests.Session()\ns.post('http://x')", True),
    ("import requests\nwith requests.Session() as s:\n    s.delete('http://x')", True),
    ("import urllib.request\nurllib.request.Request('http://x', data=b'{}', method=m)", True),
    ("from urllib.request import Request\nRequest('http://x', b'{}')", True),
    # Group 68's review, C4: the forms the canary missed.
    ("import urllib.request\nurllib.request.urlopen('http://x', data=b'{}')", True),
    ("from urllib.request import urlopen as go\ngo('http://x', b'{}')", True),
    ("from urllib import request\nrequest.urlopen('http://x', b'{}')", True),
    ("import urllib.request as ur\nur.Request('http://x', data=b'{}')", True),
    ("from urllib.request import Request\nreq = Request('http://x')\nreq.method = 'POST'", True),
    ("from urllib.request import Request\nreq = Request('http://x')\nreq.data = b'{}'", True),
    ("import requests\nrequests.Session().post('http://x')", True),
    ("from requests import Session as S\ns = S()\ns.put('http://x')", True),
    ("import requests\nclass C:\n    def __init__(self):\n        self.s = requests.Session()\n"
     "    def go(self):\n        self.s.patch('http://x')", True),
    ("import requests\ns: requests.Session = requests.Session()\ns.delete('http://x')", True),
    ("import requests\ngetattr(requests, 'post')('http://x')", True),
    # The check of the review fixes, J4: the forms the canary still missed.
    ("import requests\nretry(requests.post, 'http://x')", True),
    ("import requests\nsend = requests.post\nsend('http://x')", True),
    ("import functools, requests\nfunctools.partial(requests.post, 'http://x')()", True),
    ("from requests import post\nretry(post, 'http://x')", True),
    ("import requests\ns = requests.Session()\ns.send(requests.Request('POST', 'http://x').prepare())",
     True),
    ("import requests\nrequests.Request('PUT', 'http://x')", True),
    ("from requests import Request\nRequest(url='http://x', json={})", True),
    ("import urllib.request\nurllib.request.build_opener().open('http://x', b'{}')", True),
    ("from urllib.request import build_opener\no = build_opener()\no.open('http://x', data=b'{}')", True),
    ("import requests\nif (s := requests.Session()):\n    s.post('http://x')", True),
    ("import requests\ns, n = requests.Session(), 0\ns.post('http://x')", True),
    ("import requests\nclass C:\n    def __init__(self):\n        self.s = requests.Session()\n"
     "c = C()\nc.s.post('http://x')", True),
    ("from urllib.request import Request, urlopen\nreq = Request('http://x')\n"
     "req.get_method = lambda: 'POST'\nurlopen(req)", True),
    # The check of the end check's fixes, M3: forms neither seen nor listed (and two that were
    # listed as unseen: a second name for a Session, a Session class kept in a name).
    ("import requests\nclass Client:\n    session = requests.Session()\n    def go(self):\n"
     "        self.session.post('http://x')", True),
    ("import requests\nclass Client:\n    session = requests.Session()\nClient.session.put('http://x')", True),
    ("import requests\nR = requests\nR.post('http://x')", True),
    ("import urllib.request\nur = urllib.request\nur.urlopen('http://x', b'{}')", True),
    ("import urllib.request\ngo = urllib.request.urlopen\ngo('http://x', data=b'{}')", True),
    ("from urllib.request import Request\nR = Request\nR('http://x', data=b'{}')", True),
    ("import urllib.request\nmake = urllib.request.build_opener\nmake().open('http://x', b'{}')", True),
    ("from urllib.request import Request\nclass Put(Request):\n    method = 'PUT'", True),
    ("import urllib.request\nclass Post(urllib.request.Request):\n    def get_method(self):\n"
     "        return 'POST'", True),
    ("import requests\ngetattr(requests.Session(), 'post')('http://x')", True),
    ("import requests\ns = requests.Session()\nt = s\nt.post('http://x')", True),
    ("import requests\nS = requests.Session\nS().delete('http://x')", True),
    ("from urllib.request import Request\nreq = Request('http://x')\nr2 = req\nr2.data = b'{}'", True),
    ("import urllib.request\no = urllib.request.build_opener()\np = o\np.open('http://x', b'{}')", True),
    ("import urllib.request\nclass Head(urllib.request.Request):\n    method = 'HEAD'", False),
    ("import requests\nR = requests\nR.get('http://x')", False),
    ("import requests\nclass Client:\n    session = requests.Session()\n    def go(self):\n"
     "        self.session.get('http://x')", False),
    ("import urllib.request\ngo = urllib.request.urlopen\ngo('http://x', timeout=5)", False),
    ("import urllib.request\nurllib.request.urlopen('http://x', timeout=5)", False),
    ("from urllib.request import Request\nreq = Request('http://x')\nreq.method = 'GET'", False),
    ("import requests\ngetattr(requests, 'get')('http://x')", False),
    ("import requests\ns = requests.Session()\ns.get('http://x')", False),
    ("import requests\nrequests.get('http://x', timeout=5)", False),
    ("import urllib.request\nurllib.request.Request('http://x', method='GET')", False),
    ("import requests\nfetch = requests.get\nfetch('http://x')", False),
    ("import requests\nrequests.Request('GET', 'http://x').prepare()", False),
    ("import urllib.request\nurllib.request.build_opener().open('http://x', timeout=5)", False),
    ("from urllib.request import Request, urlopen\nreq = Request('http://x')\n"
     "req.get_method = lambda: 'HEAD'\nurlopen(req)", False),
    ("import socket\nc = socket.socket()\nc.send(b'x')", False),
    ("import queue\nq = queue.Queue()\nq.put(1)", False),
])
def test_the_canary_sees_a_write_in_any_import_form(source, writes):
    assert sends_a_write(ast.parse(source)) is writes


@pytest.mark.parametrize("source, reaches", [
    ("import project_config\nproject_config.choose_spoolman(None, writes=True)", True),
    ("import project_config as pc\npc.refuse_prod_spoolman(u)", True),
    ("prod_guard = _load_prod_guard()\nprod_guard.names_prod_spoolman(u)", True),
    ("from project_config import refuse_prod_spoolman\nrefuse_prod_spoolman(u)", True),
    ("def names_prod_spoolman(u):\n    return u.endswith(':7912')\nnames_prod_spoolman(u)", False),
    ("# prod_guard.names_prod_spoolman(u) in a comment\nx = 1", False),
])
def test_the_canary_counts_only_a_call_of_the_one_guard(source, reaches):
    assert reaches_the_guard(ast.parse(source)) is reaches


def test_every_script_that_writes_or_names_prod_reaches_the_one_guard():
    offenders, needless = [], []
    for rel in _scripts_outside_the_app():
        with open(os.path.join(REPO, rel), encoding="utf-8") as f:
            source = f.read()
        try:
            tree = ast.parse(source)
        except SyntaxError as e:
            offenders.append(f"{rel}: doesn't parse ({e})")
            continue
        why = [w for w, hit in (("sends a write", sends_a_write(tree)),
                                ("names prod", names_prod(source))) if hit]
        guarded = reaches_the_guard(tree)
        if rel in ALLOWED:
            if not why or guarded:
                needless.append(rel)
            continue
        if why and not guarded:
            offenders.append(f"{rel}: {' and '.join(why)}, and never asks prod_guard")
    assert not offenders, (
        "A script outside inventory-hub/ can write, or names prod, without the one prod guard. "
        "Take dev's address and refuse prod through utilities/project_config.py's choose_spoolman "
        "(or prod_guard directly), or, for a deliberate prod action, add it to ALLOWED with why:\n  "
        + "\n  ".join(offenders))
    assert not needless, "ALLOWED holds scripts that no longer need it (or are gone): %s" % needless
    assert set(ALLOWED) <= set(_scripts_outside_the_app()), "ALLOWED names a script that is gone"


def _console_scripts():
    """Every script in utilities/ but project_config.py, the library they share: each prints."""
    return sorted(f for f in os.listdir(UTILITIES) if f.endswith(".py") and f != "project_config.py")


def test_the_console_pin_reads_every_kept_script():
    assert {n + ".py" for n in KEPT} | {"backup_database.py"} <= set(_console_scripts()), _console_scripts()


@pytest.mark.parametrize("name", _console_scripts())
def test_every_kept_script_shows_what_the_console_cant_as_a_question_mark(name):
    """Group 68's review (A4): with the output piped on Windows (cp1252), an emoji raised after the
    work was done, and the script ended with exit status 1. Each script's main() starts with
    project_config.safe_console(). RED on ecfdb201 for every one. The check of the review fixes
    (J1): a list of four left audit_duplicates.py out, which prints emoji too; every script in
    utilities/ is read now. RED on d8f91436 for audit_duplicates.py."""
    tree = ast.parse(open(os.path.join(UTILITIES, name), encoding="utf-8").read())
    mains = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main"]
    assert len(mains) == 1, name
    body = mains[0].body
    if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
        body = body[1:]
    assert body and ast.unparse(body[0]) == "project_config.safe_console()", (name, ast.unparse(body[0]))
