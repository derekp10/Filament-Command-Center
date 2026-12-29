"""Group 70e.2: FCC hands out the label helper (label_helper_files.py, routes_label_jobs.py), and
keeps which PC a label printer's helper runs on (label_jobs.claim, heard, goodbye).

Derek, 2026-12-24: "I think the whole process for another user probably needs a pass so it's easy
to set up if they want to." Settings shows one line to paste into PowerShell; it fetches a text
from FCC, which holds no token and says what it does before it does it, because "a lot of malware
happens this way". The PowerShell itself runs in tests/test_label_tray_70e.py.

On the real routes, no Spoolman, no browser: offline.
"""
from __future__ import annotations

import base64
import os
import re
import sys
from urllib.parse import unquote

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import label_helper_files  # noqa: E402
import label_jobs  # noqa: E402
import print_queue_store  # noqa: E402
import state  # noqa: E402

FCC = "http://fcc.example:8000"


@pytest.fixture
def client():
    return app_module.app.test_client()


@pytest.fixture
def logs(monkeypatch):
    lines = []
    monkeypatch.setattr(state, "add_log_entry", lambda msg, *a, **k: lines.append(msg))
    return lines


def _add(client, name="Computer room"):
    return client.post("/api/label_printers", json={"name": name}).get_json()["printer"]


def _get(client, path, base=FCC, **headers):
    return client.get(path, base_url=base, headers=headers)


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _printer(client, pid):
    return next(p for p in client.get("/api/label_printers").get_json()["printers"] if p["id"] == pid)


def _claim(client, pid, pc, **more):
    return client.post(f"/api/label_printers/{pid}/claim", json={"pc": pc, **more})


def _hello(client, token, **body):
    return client.post("/api/label_jobs/hello", json=body, headers=_bearer(token))


# --- the text a line runs ---------------------------------------------------------------------

def test_the_line_fetches_a_text_with_this_fccs_address_and_no_token(client):
    p = _add(client)
    row = _printer(client, p["id"])
    assert row["set_up"] == "/label-helper/computer-room"
    r = _get(client, row["set_up"])
    text = r.get_data(as_text=True)
    assert r.status_code == 200 and r.headers["Content-Type"].startswith("text/plain")
    assert "no-store" in r.headers["Cache-Control"]
    assert "{{" not in text, "every blank is filled in"
    assert f"-Fcc '{FCC}' -Printer '{p['id']}'" in text
    assert f"'{FCC}/api/label_helper/files'" in text
    assert p["token"] not in text
    assert "It needs no administrator, installs no driver and changes nothing else." in text
    assert "takes the place of the label helper this PC has, if any" in text
    # What it installs, to read first: each address it names answers that file.
    named = re.findall(rf"{re.escape(FCC)}(/api/label_helper/files/\S+)", text)
    files = [unquote(os.path.basename(n)) for n in named]
    assert sorted(files) == sorted(label_helper_files.FILES), "each file it installs, and no other"
    for n, name in zip(named, files):
        assert _get(client, n).get_data(as_text=True) == label_helper_files.as_text(name)


@pytest.mark.parametrize("base,forwarded,want", [
    ("http://192.168.1.20:8000", "", "http://192.168.1.20:8000"),
    ("http://localhost:8000", "", "http://localhost:8000"),
    ("http://my_nas:8000", "", "http://my_nas:8000"),
    ("http://[fe80::1]:8000", "", "http://[fe80::1]:8000"),
    ("http://fcc.home", "https", "https://fcc.home"),         # behind a proxy that speaks https
    ("http://fcc.home", "gopher", "http://fcc.home"),
])
def test_the_address_is_the_one_the_page_was_asked_by(client, base, forwarded, want):
    p = _add(client)
    headers = {"X-Forwarded-Proto": forwarded} if forwarded else {}
    text = _get(client, "/label-helper/computer-room", base=base, **headers).get_data(as_text=True)
    assert f"-Fcc '{want}' -Printer '{p['id']}'" in text


@pytest.mark.parametrize("host", ["a'; calc; '", "x$(calc)", 'x"y', "x`y", "a b", "{{PRINTER}}", ""])
def test_a_host_that_isnt_plainly_an_address_never_reaches_the_script(host):
    assert label_helper_files.fcc_address("http", host) is None
    assert label_helper_files.fcc_address("ftp", "fcc.home") is None


def test_a_printers_name_stands_only_in_a_comment_on_one_line(client):
    p = _add(client, "Ann's $(calc) `x` {{FCC}}")
    r = _get(client, _printer(client, p["id"])["set_up"])
    lines = r.get_data(as_text=True).split("\r\n")
    holding = [l for l in lines if "calc" in l]
    assert holding == ["# For the label printer: Ann's $(calc) `x` {{FCC}}"], holding


def test_a_printer_that_isnt_there_answers_a_text_that_says_so(client):
    """PowerShell shows an HTTP error as a wall of red: the words come as a script that says them."""
    r = _get(client, "/label-helper/garage")
    assert r.status_code == 200
    assert r.get_data(as_text=True) == (
        "Write-Host 'FCC has no such label printer any more: open its Settings, Label Printers, and copy the line "
        "shown there.' -ForegroundColor Yellow\r\n")
    assert _get(client, "/label-helper/garage/file").status_code == 404


def test_words_in_such_a_text_never_end_its_quotes():
    """PowerShell takes the curly quotes for the plain one."""
    said = label_helper_files.say_script("It's \u2018here\u2019\n'; calc; '")
    assert said == "Write-Host 'It''s ''here'' ''; calc; ''' -ForegroundColor Yellow\r\n"


def test_names_that_read_alike_go_by_their_id(client):
    a, b, c, d = (_add(client, n) for n in ("Den", "Den!", "Gar\u00e9 du Nord", "\u6771\u4eac"))
    paths = {p["id"]: p["set_up"] for p in client.get("/api/label_printers").get_json()["printers"]}
    assert paths == {a["id"]: f"/label-helper/{a['id']}", b["id"]: f"/label-helper/{b['id']}",
                     c["id"]: "/label-helper/gare-du-nord", d["id"]: f"/label-helper/{d['id']}"}
    for pid, path in paths.items():
        assert f"-Printer '{pid}'" in _get(client, path).get_data(as_text=True)
    assert "no such label printer" in _get(client, "/label-helper/den").get_data(as_text=True), "it can't tell which"


def test_the_same_as_a_file(client):
    _add(client)
    r = _get(client, "/label-helper/computer-room/file")
    assert r.headers["Content-Disposition"] == 'attachment; filename="Set up FCC label printing.cmd"'
    text = r.get_data(as_text=True)
    assert text.count("\n") == text.count("\r\n"), "cmd.exe wants Windows' line ends"
    assert f"\"irm '{FCC}/label-helper/computer-room' | iex\"" in text
    assert text.endswith("pause\r\n"), "its words stay to be read"


# --- the files it installs ---------------------------------------------------------------------

def test_the_files_handed_out_are_the_helper_and_never_its_settings(client, monkeypatch, tmp_path):
    names = [n for n in os.listdir(label_helper_files.FOLDER)]
    for n in label_helper_files.FILES + (label_helper_files.GET,):
        assert n in names, n
        (tmp_path / n).write_bytes(open(os.path.join(label_helper_files.FOLDER, n), "rb").read().replace(b"\r\n", b"\n"))
    (tmp_path / "fcc-label-helper.json").write_text('{"token": "secret-token-of-the-test"}', encoding="utf-8")
    monkeypatch.setattr(label_helper_files, "FOLDER", str(tmp_path))
    got = client.get("/api/label_helper/files").get_json()
    assert [f["name"] for f in got["files"]] == list(label_helper_files.FILES)
    for f in got["files"]:
        body = base64.b64decode(f["body"])
        assert body.count(b"\n") == body.count(b"\r\n") > 0, "Windows' line ends, whatever git gave this copy"
        assert b"secret-token-of-the-test" not in body
    for n in ("fcc-label-helper.json", "get.ps1", "..%2Fconfig.json", "helper.log"):
        r = client.get(f"/api/label_helper/files/{n}")
        assert r.status_code == 404 and b"secret-token-of-the-test" not in r.data, n


def test_the_version_follows_the_files_and_not_their_line_ends(monkeypatch, tmp_path):
    for n in label_helper_files.FILES:
        (tmp_path / n).write_bytes(b"one\r\ntwo\r\n")
    monkeypatch.setattr(label_helper_files, "FOLDER", str(tmp_path))
    first = label_helper_files.version()
    assert re.fullmatch(r"[0-9a-f]{12}", first)
    (tmp_path / label_helper_files.FILES[0]).write_bytes(b"one\ntwo\n")
    os.utime(tmp_path / label_helper_files.FILES[0], (1, 1))
    assert label_helper_files.version() == first
    (tmp_path / label_helper_files.FILES[1]).write_bytes(b"one\r\nthree\r\n")
    assert label_helper_files.version() != first


def test_an_fcc_that_cant_read_the_files_says_so_and_stops_nothing(client, monkeypatch, tmp_path):
    p = _add(client)
    monkeypatch.setattr(label_helper_files, "FOLDER", str(tmp_path / "gone"))
    r = client.get("/api/label_helper/files")
    assert r.status_code == 503 and r.get_json()["msg"].startswith("This FCC couldn't read the label helper's files")
    assert "couldn''t read the label helper''s files" in _get(client, "/label-helper/computer-room").get_data(as_text=True)
    assert _hello(client, p["token"]).get_json()["helper_files"] == ""      # a helper prints all the same


# --- whose label printer it is ------------------------------------------------------------------

def test_a_set_up_takes_the_printer_for_its_pc(client, logs):
    p = _add(client)
    assert _printer(client, p["id"])["pc"] == "" and _printer(client, p["id"])["files"] is None
    r = _claim(client, p["id"], " WORKSHOP-PC ")
    got = r.get_json()
    assert r.status_code == 200 and got["printer"]["token"] != p["token"]
    assert sorted(got["printer"]) == ["id", "name", "token"], "never the marks FCC keeps of its earlier tokens"
    assert logs[-1] == "🖨️ The label helper was set up on WORKSHOP-PC for the label printer “Computer room”."
    assert _hello(client, p["token"], pc="WORKSHOP-PC").status_code == 403
    r = _hello(client, got["printer"]["token"], pc="WORKSHOP-PC", files="abc", printer_says="")
    assert r.get_json()["printer"] == {"id": p["id"], "name": "Computer room"}
    assert r.get_json()["helper_files"] == label_helper_files.version()
    row = _printer(client, p["id"])
    assert (row["pc"], row["files"]) == ("WORKSHOP-PC", "abc") and row["seen_at"]
    assert "old" not in row


def test_a_printer_set_up_elsewhere_is_taken_only_once_a_person_said_so(client, logs, monkeypatch):
    now = {"t": 1800000000.0}
    monkeypatch.setattr(label_jobs, "_now", lambda: now["t"])
    p = _add(client)
    first = _claim(client, p["id"], "DEN-PC").get_json()["printer"]
    r = _claim(client, p["id"], "WORKSHOP-PC")
    assert r.status_code == 409 and r.get_json()["error"] == "elsewhere"
    assert r.get_json()["msg"] == ("The Computer room printer is set up on DEN-PC. If you set it up here, the helper on "
                                   "DEN-PC no longer prints for it.")
    _hello(client, first["token"], pc="DEN-PC")
    now["t"] += 20
    assert "is set up on DEN-PC, and its helper is running there now." in _claim(client, p["id"], "WORKSHOP-PC").get_json()["msg"]
    assert _printer(client, p["id"])["token"] == first["token"], "nothing changed"
    # On the PC it is set up on already, nothing is asked.
    again = _claim(client, p["id"], "DEN-PC").get_json()["printer"]
    r = _claim(client, p["id"], "WORKSHOP-PC", sure=True)
    assert r.status_code == 200
    assert logs[-1] == ("🖨️ The label helper was set up on WORKSHOP-PC for the label printer “Computer room”. The helper on "
                        "DEN-PC no longer prints for it.")
    # The helper left on DEN-PC hears where its printer went, and an older copy there the same.
    for token in (again["token"], first["token"]):
        r = _hello(client, token, pc="DEN-PC")
        assert r.status_code == 403 and r.get_json()["error"] == "bad_token"
        assert r.get_json()["msg"] == "The Computer room printer is set up on WORKSHOP-PC now, so this helper no longer prints for it."
    assert _hello(client, first["token"], pc="WORKSHOP-PC").get_json()["msg"] == (
        "The Computer room printer was set up again on this PC, so this older helper no longer prints for it.")


@pytest.mark.parametrize("sure", [False, True])
def test_a_set_up_waits_for_a_print_to_end(client, sure, monkeypatch, tmp_path):
    """A new token while its helper prints would lose how the job went."""
    monkeypatch.setattr(print_queue_store, "_STORE_PATH", str(tmp_path / "q.json"))
    monkeypatch.setattr(state, "GLOBAL_QUEUE", [])
    print_queue_store.add([{"id": 57, "type": "spool", "display": "#57"}])
    p = _add(client)
    label_jobs.make_jobs(p["id"], ["spool:57"])
    assert label_jobs.take_next(p, {"commands": True, "helper": 2})
    r = _claim(client, p["id"], "WORKSHOP-PC", sure=sure)
    assert r.status_code == 409 and r.get_json()["error"] == "printing"
    assert r.get_json()["msg"] == ("The Computer room printer is printing now (#57), so nothing was changed. Set this PC up "
                                   "once it's done.")
    assert _printer(client, p["id"])["token"] == p["token"]


def test_a_printer_taken_off_the_list_cant_be_set_up(client):
    r = _claim(client, "lp-gone", "WORKSHOP-PC")
    assert r.status_code == 404
    assert r.get_json()["msg"] == ("That label printer isn't in FCC's list any more: add it in FCC's Settings, Label Printers, "
                                   "and set this PC up from there")


@pytest.mark.parametrize("body", [{}, {"pc": "  "}, {"pc": 7}])
def test_a_claim_that_names_no_pc_changes_nothing(client, body):
    """Only the set-up claims, and it always says where it runs: a stray request never takes a
    working helper's token away."""
    p = _add(client)
    r = client.post(f"/api/label_printers/{p['id']}/claim", json=body)
    assert r.status_code == 400 and r.get_json()["error"] == "no_pc"
    assert client.post(f"/api/label_printers/{p['id']}/claim", data='{"pc": "DEN-PC"}', content_type="text/plain").status_code == 400
    assert _printer(client, p["id"])["token"] == p["token"]


def test_a_new_token_and_a_token_fcc_never_gave_say_what_to_do(client):
    p = _add(client)
    client.post(f"/api/label_printers/{p['id']}/new_token")
    assert _hello(client, p["token"]).get_json()["msg"] == (
        "The Computer room printer has a new token in FCC, so this helper's old one no longer works. Set this PC up again "
        "from FCC's Settings, Label Printers.")
    assert _hello(client, "never-given").get_json()["msg"] == (
        "FCC doesn't know this helper's token: its label printer was taken off FCC's list, or the helper is another FCC's. "
        "Set this PC up again from FCC's Settings, Label Printers.")


def test_a_helper_taken_off_its_pc_leaves_the_printer_to_be_set_up_again(client, logs):
    p = _add(client)
    token = _claim(client, p["id"], "WORKSHOP-PC").get_json()["printer"]["token"]
    _hello(client, token, pc="WORKSHOP-PC", files="abc")
    r = client.post("/api/label_jobs/goodbye", json={"pc": "WORKSHOP-PC"}, headers=_bearer(token))
    assert r.status_code == 200
    assert logs[-1] == ("🖨️ The label helper was removed from WORKSHOP-PC: labels for the label printer “Computer room” wait until "
                        "a PC is set up for it, from Settings.")
    row = _printer(client, p["id"])
    assert (row["pc"], row["seen_at"], row["files"]) == ("", None, None)
    assert _hello(client, token).get_json()["msg"] == (
        "The Computer room printer's helper was removed, so FCC gives this one no labels. Set a PC up again from FCC's "
        "Settings, Label Printers.")
    assert client.post("/api/label_jobs/goodbye", json={}).status_code == 401


def test_where_a_helper_runs_is_kept_across_a_restart_and_its_old_tokens_only_as_marks(client):
    p = _add(client)
    token = _claim(client, p["id"], "DEN-PC").get_json()["printer"]["token"]
    for _ in range(label_jobs.KEEP_RETIRED + 3):
        _claim(client, p["id"], "DEN-PC")
    held = open(label_jobs._PRINTERS_PATH, encoding="utf-8").read()
    assert p["token"] not in held and token not in held
    label_jobs.load()
    row = _printer(client, p["id"])
    assert row["pc"] == "DEN-PC" and row["seen_at"] is None
    assert len(label_jobs._PRINTERS[0]["old"]) == label_jobs.KEEP_RETIRED
    # An older helper says neither its PC nor its files: what FCC knows stays.
    _hello(client, row["token"])
    assert (_printer(client, p["id"])["pc"], _printer(client, p["id"])["files"]) == ("DEN-PC", "")


def test_a_pc_names_itself_and_a_log_line_holds_no_markup(client, logs):
    p = _add(client, "<b>Den</b>")
    _claim(client, p["id"], "<img src=x>")
    assert logs[-1] == ("🖨️ The label helper was set up on &lt;img src=x&gt; for the label printer “&lt;b&gt;Den&lt;/b&gt;”.")
    token = _printer(client, p["id"])["token"]
    _hello(client, token, pc="X" * 500)
    assert _printer(client, p["id"])["pc"] == "X" * label_jobs.MAX_PC
    _hello(client, token, pc=["not", "text"], files={"a": 1})
    assert _printer(client, p["id"])["pc"] == "X" * label_jobs.MAX_PC
