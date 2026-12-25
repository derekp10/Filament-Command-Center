"""The label helper starting when a person logs in, and how it stops doing so (Derek, 2026-12-24:
"Yes to auto start ... but also a way and a reminder to decommission that later on if the
configuration/loadout of the label printer changes").

Windows PowerShell runs label-helper/start-at-login.ps1 from a copy of the folder (its name holds
spaces, as "FCC label helper" does), with a throwaway Startup folder (-StartupFolder), so nothing
here ever touches the PC's own. Where a helper has to run, a stand-in script of the same name
does: it writes that it started and waits. The last test runs the real helper against a server on
this PC that refuses its token, with a USB device that isn't there, so no printer is reached.
Hermetic; skipped where there is no Windows PowerShell.
"""
from __future__ import annotations

import http.server
import json
import os
import shutil
import subprocess
import threading
import time

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SOURCE = os.path.join(ROOT, "label-helper")
POWERSHELL = shutil.which("powershell") or shutil.which("powershell.exe")
pytestmark = pytest.mark.skipif(not POWERSHELL, reason="Windows PowerShell isn't on this machine")

FILES = ["FCC label helper.cmd", "Start when I log in.cmd", "Stop starting when I log in.cmd", "start-at-login.ps1"]
STAND_IN = """Set-Content -Path (Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) 'started.txt') -Value $PID
Start-Sleep -Seconds 60
"""
TOKEN = "secret-token-of-the-test"


class Folder:
    def __init__(self, tmp_path):
        self.dir = tmp_path / "FCC label helper"
        self.startup = tmp_path / "Start up"
        self.dir.mkdir()
        self.startup.mkdir()
        for f in FILES:
            shutil.copy(os.path.join(SOURCE, f), self.dir / f)
        (self.dir / "fcc-label-helper.ps1").write_text(STAND_IN, encoding="ascii")
        self.link = self.startup / "FCC label helper.lnk"

    def settings(self, **more):
        body = {"fcc_url": "http://fcc.example:8000", "token": TOKEN, "send": "commands", **more}
        (self.dir / "fcc-label-helper.json").write_text(json.dumps(body), encoding="utf-8")

    def run(self, *args):
        r = subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(self.dir / "start-at-login.ps1"),
                            "-StartupFolder", str(self.startup), *args], capture_output=True, text=True, timeout=60)
        assert not r.stderr.strip(), r.stderr
        assert TOKEN not in r.stdout
        return r.returncode, r.stdout

    def shortcut(self):
        ps = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK); "
              "ConvertTo-Json @($s.TargetPath, $s.WorkingDirectory, $s.WindowStyle, $s.Description)")
        r = subprocess.run([POWERSHELL, "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60,
                           env={**os.environ, "LNK": str(self.link)})
        return json.loads(r.stdout)

    def started(self):
        end = time.monotonic() + 30
        while time.monotonic() < end:
            f = self.dir / "started.txt"
            if f.exists() and f.read_text().strip():
                return int(f.read_text().strip())
            time.sleep(0.2)
        raise AssertionError("the starter didn't start the helper in 30 s")


@pytest.fixture
def folder(tmp_path):
    f = Folder(tmp_path)
    yield f
    f.run("-Remove")            # nothing a test started is left running


def test_a_helper_with_no_settings_is_not_set_to_start(folder):
    code, said = folder.run("-NoStart")
    assert code == 2 and "Set the helper up first" in said
    assert not folder.link.exists()


def test_it_is_set_to_start_from_its_own_folder_minimized_and_says_how_to_turn_it_off(folder):
    folder.settings()
    for _ in range(2):          # a second press changes nothing
        code, said = folder.run("-NoStart")
        assert code == 0 and "starts when you log in to this PC from now on" in said
        assert "If the label printer moves to another PC, is replaced or goes, turn this off here" in said
        assert sorted(os.listdir(folder.startup)) == ["FCC label helper.lnk"]
    target, where, window, words = folder.shortcut()
    assert (target, where) == (str(folder.dir / "FCC label helper.cmd"), str(folder.dir))
    assert window == 7, "the shortcut opens its window minimized"
    assert "To turn it off: Windows Settings, Apps, Startup." in words
    code, said = folder.run("-Status")
    assert code == 0 and said.split("\n")[:3] == ["It starts when you log in.", "It isn't running now.",
                                                  "It prints for FCC at http://fcc.example:8000."]


def test_turning_it_off_takes_only_its_own_shortcut_and_says_what_is_next(folder):
    folder.settings()
    folder.run("-NoStart")
    (folder.startup / "Something else.lnk").write_bytes(b"x")
    code, said = folder.run("-Remove")
    assert code == 0 and "The label helper no longer starts when you log in." in said
    assert "Set the helper up there" in said and str(folder.dir) in said
    assert os.listdir(folder.startup) == ["Something else.lnk"]
    code, said = folder.run("-Remove")
    assert code == 0 and "wasn't set to start when you log in" in said
    assert "It doesn't start when you log in." in folder.run("-Status")[1]


def test_it_starts_now_once_and_turning_it_off_stops_it(folder):
    folder.settings()
    code, said = folder.run()
    assert code == 0 and "It is starting now." in said
    pid = folder.started()
    assert "It is running now." in folder.run("-Status")[1]
    assert "It is running already." in folder.run()[1]
    code, said = folder.run("-Remove")
    assert "It was running, and is stopped." in said
    left = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
    assert "powershell" not in left.lower(), left


def test_a_helper_fcc_no_longer_knows_says_where_to_turn_it_off(tmp_path):
    """Its printer taken off FCC's list, or given a new token: FCC's own words, then the reminder."""
    asked = []

    class Refuses(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            asked.append(self.path)
            body = json.dumps({"success": False, "error": "bad_token", "msg": "FCC doesn't know this helper's token."}).encode()
            self.send_response(403)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Refuses)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    cfg = tmp_path / "settings.json"
    cfg.write_text(json.dumps({"fcc_url": f"http://127.0.0.1:{server.server_port}", "token": TOKEN, "send": "commands",
                               "usb_device": "no-such-device-of-the-test", "ask_every_seconds": 2}), encoding="utf-8")
    p = subprocess.Popen([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(SOURCE, "fcc-label-helper.ps1"),
                          "-Settings", str(cfg)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    timer = threading.Timer(60, p.kill)
    timer.start()
    said = []
    try:
        for line in p.stdout:
            said.append(line.strip())
            if "doesn't know this helper's token" in line:
                break
    finally:
        timer.cancel()
        p.kill()
        server.shutdown()
    assert said and said[-1].endswith("FCC doesn't know this helper's token. If this PC doesn't print FCC's labels any more, turn this "
                                      "helper off: Windows Settings, Apps, Startup, FCC label helper."), said
    assert asked and TOKEN not in " ".join(said)
