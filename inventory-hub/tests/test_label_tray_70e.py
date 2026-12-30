"""Group 70e: the label helper as an icon by the clock, and its set-up, run for real under Windows
PowerShell 5.1 (label_helper/: fcc-label-helper.ps1 -Tray, fcc-label-tray.cs, fcc-label-setup.ps1).

Derek, 2026-12-24: "Yah, a TSR, and making sure I can find and start it again if I do need to kill
it for whatever reason. I think the whole process for another user probably needs a pass so it's
easy to set up if they want to."

Nothing here shows on the screen of the person using this PC, touches their Start menu, what starts
at log-in, their list of apps, a helper that really runs here, or a label printer plugged in:
FCC_LABEL_HELPER_UNSEEN=1 keeps the icon and the window out of view and the USB printer out of
reach, and FCC_LABEL_HELPER_ROOT is a folder that stands for this person's own. FCC is the real
routes in this process, on 127.0.0.1 (an address on the network would have Windows' firewall ask the
person at the PC).

Hermetic; skipped where there is no Windows PowerShell.
"""
from __future__ import annotations

import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import label_helper_files  # noqa: E402
import label_jobs  # noqa: E402
from own_desktop import APPS  # noqa: E402

SOURCE = label_helper_files.FOLDER
POWERSHELL = shutil.which("powershell") or shutil.which("powershell.exe")
PC = os.environ.get("COMPUTERNAME", "")


def _a_persons_folder(parent):
    """A folder that stands for a person's own: named for them, in any letters, and for this test alone
    (the set-up files its entry in Windows' list of apps under that name, and runs go side by side)."""
    folder = parent / f"J\u00fcrgen O'Brien \u6771\u4eac {uuid.uuid4().hex[:6]}"
    folder.mkdir()
    return folder


def read(name):
    return open(os.path.join(SOURCE, name), encoding="utf-8", newline="").read()


# --- the files themselves (no Windows needed) -------------------------------------------------------

@pytest.mark.parametrize("name", ["fcc-label-helper.ps1", "fcc-label-tray.cs", "fcc-label-setup.ps1", "get.ps1",
                                  "FCC label helper.cmd"])
def test_each_file_is_plain_ascii(name):
    """Windows PowerShell and its compiler read a file with no byte order mark in the PC's own code
    page: anything but ASCII could read as something else there."""
    data = open(os.path.join(SOURCE, name), "rb").read()
    assert not data.startswith(b"\xef\xbb\xbf")
    odd = sorted({c for c in data.decode("utf-8") if ord(c) > 127})
    assert not odd, f"{name}: {odd}"


def _colours():
    """Look's colours, by name, as fcc-label-tray.cs writes them."""
    look = re.search(r"public static class Look \{(.*?)\n\}\n", read("fcc-label-tray.cs").replace("\r\n", "\n"), re.S).group(1)
    return {n: tuple(int(v, 16) for v in (r, g, b))
            for n, r, g, b in re.findall(r"(\w+) = Color\.FromArgb\(0x(\w\w), 0x(\w\w), 0x(\w\w)\)", look)}


def _ratio(a, b):
    def light(c):
        parts = [v / 255 for v in c]
        r, g, bl = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in parts]
        return 0.2126 * r + 0.7152 * g + 0.0722 * bl
    hi, lo = sorted((light(a), light(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_every_text_colour_of_its_window_and_menu_is_readable():
    """WCAG AA, 4.5:1 (the standing order of 2026-10-19), on each surface the text stands on."""
    c = _colours()
    assert {"Back", "Panel", "List", "Text", "Soft", "Time", "Title", "Good", "Warn", "Now", "Go", "Plain", "Lit"} <= set(c)
    on = [(t, s) for t in ("Text", "Soft", "Title", "Good", "Warn", "Now") for s in ("Back", "Panel", "List", "Lit")]
    on += [("Time", "List"), ("Text", "Go"), ("Text", "Plain")]
    low = {f"{t} on {s}": round(_ratio(c[t], c[s]), 2) for t, s in on if _ratio(c[t], c[s]) < 4.5}
    assert not low


# --- the helper's own words for its icon, by its own functions ----------------------------------------

WORDS_PS = r"""
param([string]$Helper)
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @'
using System.Collections.Generic;
public static class FccTray {
  public static List<string> Said = new List<string>();
  public static void Stand(string m, string h, string d) { Said.Add("stand|" + m + "|" + h + "|" + d); }
  public static void Say(string w, bool warn) { Said.Add((warn ? "warn|" : "say|") + w); }
  public static void Printer(string n) { Said.Add("printer|" + n); }
  public static void Update(bool on) { Said.Add("update|" + on); }
  public static void Busy(bool on) { Said.Add("busy|" + on); }
}
'@
$ast = [System.Management.Automation.Language.Parser]::ParseFile($Helper, [ref]$null, [ref]$null)
$wanted = 'Set-Stand', 'Get-PrinterWords', 'Get-NotReady', 'Get-Ready', 'Read-FccWord', 'Start-Showing', 'Stop-Showing', 'Set-FccHeard', 'Add-Self', 'Get-SignalName'
foreach ($f in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)) {
  if ($wanted -contains $f.Name) { . ([scriptblock]::Create($f.Extent.Text)) }
}
$Tray = $true; $fcc = 'http://fcc.example:8000'; $files = 'aaa'; $stood = ''; $notThere = 'no Brother label printer is on and plugged into this PC by USB'
$fccQuietS = 0.3; $fccQuietSince = $null; $fccAway = $false; $stoodBefore = ''; $newerSaid = $false; $fccPrinter = ''; $jobNames = ''
$out = [ordered]@{}
function Take([string]$name) { $out[$name] = @([FccTray]::Said); [FccTray]::Said.Clear() }

$s = Get-NotReady $notThere; Set-Stand $s[0] $s[1] $s[2] $s[3]; Set-Stand $s[0] $s[1] $s[2] $s[3]; Take 'off, twice'
$s = Get-Ready 'Computer room' 'on'; Set-Stand $s[0] $s[1] $s[2] $s[3]; Take 'on'
Start-Showing ([pscustomobject]@{ names = '#57 and #58'; labels = @(1, 2) }); Take 'a job starts'
Stop-Showing @{ printed = $true; pages = @(0, 1); count = 2 } 2; Take 'it printed'
$s = Get-Ready 'Computer room' 'on'; Set-Stand $s[0] $s[1] $s[2] $s[3]; Take 'ready again'
Start-Showing ([pscustomobject]@{ names = '#57'; labels = @(1) })
Stop-Showing @{ printed = $null; pages = @(); printing = 0; stopped = 'error'; words = 'the printer reported a problem' } 1; Take 'it can''t tell'
Stop-Showing @{ printed = $false; words = 'it is out of tape' } 3; Take 'it did not print'
Stop-Showing @{ printed = $null; pages = @(0); printing = 1; stopped = 'cancel'; close = 'silent' } 3; Take 'stopped from FCC'
Stop-Showing @{ printed = $true; pages = @(0); count = 3 } 3; Take 'fewer than it was sent'
$s = Get-NotReady 'the cover is open'; Set-Stand $s[0] $s[1] $s[2] $s[3]; Take 'needs a look'
$s = Get-NotReady '2 print job(s) are waiting in its Windows queue'; Set-Stand $s[0] $s[1] $s[2] $s[3]; Take 'Windows prints'
Set-FccHeard $false; Take 'FCC silent a moment'
Start-Sleep -Milliseconds 400; Set-FccHeard $false; Set-FccHeard $false; Take 'FCC silent'
Set-FccHeard $true; Set-FccHeard $true; $s = Get-NotReady '2 print job(s) are waiting in its Windows queue'; Set-Stand $s[0] $s[1] $s[2] $s[3]; Take 'FCC back'
Read-FccWord ([pscustomobject]@{ printer = [pscustomobject]@{ name = 'Computer room' }; helper_files = 'aaa' }); Take 'the same files'
$b = [pscustomobject]@{ printer = [pscustomobject]@{ name = 'Computer room' }; helper_files = 'bbb' }; Read-FccWord $b; Read-FccWord $b; Take 'newer files'
Set-FccHeard $false; Start-Sleep -Milliseconds 400; Set-FccHeard $false; Set-FccHeard $true; Read-FccWord $b; Take 'newer files, FCC silent, FCC back'
$files = ''; Read-FccWord $b; Take 'put there by hand'
$out['names'] = @('Computer room', 'Office label printer', "Ann's", 'the big one', '', 'Printer 2' | ForEach-Object { Get-PrinterWords $_ })
$files = 'aaa'; $out['self'] = (Add-Self @{ printer_says = '' })
$out | ConvertTo-Json -Depth 5 -Compress
"""


@pytest.fixture(scope="module")
def words(tmp_path_factory):
    if not POWERSHELL:
        pytest.skip("Windows PowerShell isn't on this machine")
    d = tmp_path_factory.mktemp("words")
    (d / "words.ps1").write_text(WORDS_PS, encoding="ascii")
    r = subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(d / "words.ps1"),
                        "-Helper", os.path.join(SOURCE, "fcc-label-helper.ps1")], capture_output=True, text=True, timeout=90)
    assert not r.stderr.strip(), r.stderr
    return json.loads(r.stdout)


OFF = "stand|off|The label printer is off|Turn it on, and check its USB cable. Labels wait in FCC until it's on."


@pytest.mark.parametrize("name,want", [
    ("off, twice", [OFF, "say|The label printer is off. Labels wait in FCC until it's on.", OFF]),       # one line, not one a round
    ("on", ["stand|ready|Ready|The Computer room label printer is on. No labels are waiting.", "say|The label printer is on. Ready."]),
    ("a job starts", ["busy|True", "stand|print|Printing|Label 1 of 2: #57 and #58"]),
    ("it printed", ["busy|False", "say|Printed 2 labels: #57 and #58."]),
    ("ready again", ["stand|ready|Ready|The Computer room label printer is on. No labels are waiting."]),   # said already
    ("it can't tell", ["busy|True", "stand|print|Printing|Label 1 of 1: #57", "busy|False",
                       "warn|Can't tell whether it all printed: #57, so FCC asks you (the printer reported a problem). The last one may "
                       "still be inside the printer, uncut: open its cover and take it out."]),
    ("it did not print", ["busy|False", "warn|Didn't print 3 labels. They stay in FCC's print queue (it is out of tape)."]),
    ("stopped from FCC", ["busy|False", "warn|Stopped from FCC after 1 of 3 labels. The last one may still be inside the printer, "
                                        "uncut: open its cover and take it out."]),
    ("fewer than it was sent", ["busy|False", "say|Printed 1 of 3 labels: the others were taken off FCC's print queue."]),
    ("needs a look", ["stand|look|The label printer needs a look|The cover is open.",
                      "warn|The label printer needs a look: The cover is open."]),
    ("Windows prints", ["stand|off|Windows is printing on it|The labels wait until Windows has finished. If nothing prints, look at the "
                        "printer's own print queue in Windows.",
                        "say|Windows is printing on the label printer, so the labels wait."]),
    ("FCC silent a moment", []),                                   # an update of FCC restarts it in less
    ("FCC silent", ["stand|look|FCC isn't answering|The helper keeps trying at http://fcc.example:8000. Labels wait there until it answers.",
                    "warn|FCC isn't answering at http://fcc.example:8000. Trying again.", "update|False"]),
    ("FCC back", ["say|FCC is answering again.",
                  "stand|off|Windows is printing on it|The labels wait until Windows has finished. If nothing prints, look at the "
                  "printer's own print queue in Windows."]),
    ("the same files", ["printer|Computer room", "update|False"]),
    ("newer files", ["printer|Computer room", "update|True", "say|FCC has a newer label helper: right-click the icon, then Update it.",
                     "printer|Computer room", "update|True"]),
    ("newer files, FCC silent, FCC back", [                        # no offer FCC can't keep, and its line isn't said again
        "stand|look|FCC isn't answering|The helper keeps trying at http://fcc.example:8000. Labels wait there until it answers.",
        "warn|FCC isn't answering at http://fcc.example:8000. Trying again.", "update|False",
        "say|FCC is answering again.", "printer|Computer room", "update|True"]),
    ("put there by hand", ["printer|Computer room", "update|False"]),
    ("names", ["The Computer room label printer", "The Office label printer", "Ann's label printer", "the big one label printer",
               "The label printer", "The Printer 2"]),
])
def test_what_its_icon_and_window_are_told(words, name, want):
    got = words[name]
    assert ([got] if isinstance(got, str) else got) == want


def test_each_ask_says_its_pc_and_which_files_it_is(words):
    assert words["self"] == {"printer_says": "", "pc": PC, "files": "aaa"}


# --- the icon, its menu, its window and its questions, by the real code ---------------------------------

TRAY_PS = r"""
param([string]$Source, [string]$Folder)
$ErrorActionPreference = 'Stop'
Add-Type -Path (Join-Path $Source 'fcc-label-tray.cs') -ReferencedAssemblies System.Windows.Forms, System.Drawing
$out = [ordered]@{}
$ast = [System.Management.Automation.Language.Parser]::ParseFile((Join-Path $Source 'fcc-label-helper.ps1'), [ref]$null, [ref]$null)
$f = $ast.Find({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Get-SignalName' }, $true)
. ([scriptblock]::Create($f.Extent.Text))
$out.signals = @(foreach ($c in @('commands', '', ''), @('driver', '', 'Brother PT-P710BT'), @('commands', 'A1B2C3', 'x|y')) {
  $send, $usbDevice, $printerName = $c
  , @((Get-SignalName), [FccTray]::SignalFor($send.ToUpper(), $usbDevice.ToLower(), $printerName)) })
$out.oldFile = @([FccTray]::SignalFor('', '', 'P'), [FccTray]::SignalFor('driver', '', 'P'))
$log = Join-Path $Folder 'helper.log'
[IO.File]::WriteAllText($log, "2026-01-02 09:02:00  Printed 1 label: #108.`r`n2026-01-02 09:02:01  . Job a1 printed.`r`nnot a line of it`r`n2026-01-02 09:03:00  ! The label printer needs a look: The cover is open.`r`n")
$signal = [FccTray]::SignalFor('commands', '', '')
[FccTray]::Start($Folder, 'http://fcc.example:8000', $signal, $false)
$out.before = [FccTray]::Describe()
[FccTray]::Printer('Computer room & den'); [FccTray]::Stand('ready', 'Ready', 'It is on.'); [FccTray]::Say('Started.', $false); [FccTray]::Note('Job b2: 1 label(s), try 1')
$out.shown = [FccTray]::ShowOther($signal, 5000); $out.ready = [FccTray]::Describe()
[FccTray]::Update($true); [FccTray]::Stand('print', 'Printing', 'Label 1 of 2: #57 and #58'); $out.printing = [FccTray]::Describe()
[FccTray]::CloseWindow(); $out.closed = ([FccTray]::Describe() -split "`n") -match '^window='
$out.busy = @([FccTray]::OtherIsBusy($PID)); [FccTray]::Busy($true); $out.busy += [FccTray]::OtherIsBusy($PID)
[FccTray]::SetStart($true); $out.start = @([FccTray]::StartsAtLogIn(), [FccTray]::StartUpLink)
[Question]::Script('Keep it running'); [FccTray]::AskQuit()
[FccTray]::Busy($false); $out.busy += [FccTray]::OtherIsBusy($PID)
$key = 'HKCU:\Software\FCC label helper tests\' + (Split-Path -Leaf $env:FCC_LABEL_HELPER_ROOT) + '\Startup'
[void](New-Item -Path $key -Force); [void](New-ItemProperty -Path $key -Name 'FCC label helper.lnk' -PropertyType Binary -Value ([byte[]](3, 0, 0, 0)))
$out.switchedOff = @([FccTray]::StartsAtLogIn()); [FccTray]::SetStart($true); $out.switchedOff += [FccTray]::StartsAtLogIn()
Remove-Item -Path (Split-Path -Parent $key) -Recurse -Force
[FccTray]::SetStart($false); [Question]::Script('Keep it running'); [FccTray]::AskQuit(); $out.start += [FccTray]::StartsAtLogIn()
$out.quitting = @([FccTray]::Quitting)
[void][FccTray]::QuitOther($PID); $out.quitting += [FccTray]::Wait(5000); $out.stopping = [FccTray]::Describe()
$out.asked = @([Question]::Asked)
# An error on its own thread, twice (a script has no runspace there), and what it shows after it.
$pump = [FccTray].GetField('pump', [Reflection.BindingFlags]'NonPublic, Static').GetValue($null)
[void]$pump.BeginInvoke([Action]{ 1 }); [void]$pump.BeginInvoke([Action]{ 1 })
$out.trouble = @([FccTray]::Describe(); [IO.File]::ReadAllLines($log) | Where-Object { $_ -like '*met an error*' })
[FccTray]::SaveIcon((Join-Path $Folder 'FCC label helper.ico'))
[FccTray]::Link((Join-Path $Folder 'bare.lnk'), $Folder, $true)
Copy-Item -LiteralPath (Join-Path $Source 'FCC label helper.cmd') -Destination $Folder
[FccTray]::Link((Join-Path $Folder 'menu.lnk'), $Folder, $true); [FccTray]::Link((Join-Path $Folder 'login.lnk'), $Folder, $false)
# Read back by Windows' own shell: the script host's reader (WScript.Shell) loses letters outside the PC's code page.
$shown = (New-Object -ComObject Shell.Application).NameSpace($Folder)
$out.links = @(foreach ($n in 'menu.lnk', 'login.lnk', 'bare.lnk') { $i = $shown.ParseName($n); $l = $i.GetLink; $ico = ''; [void]$l.GetIconLocation([ref]$ico)
  , @($l.Path, $l.Arguments, $l.WorkingDirectory, $ico, $l.ShowCommand, [string]$i.ExtendedProperty('System.AppUserModel.ID')) })
[FccTray]::Stop(); $out.gone = [FccTray]::ShowOther('Local\nobody', 200)
[IO.File]::WriteAllText((Join-Path $Folder 'out.json'), ($out | ConvertTo-Json -Depth 5 -Compress))
"""


@pytest.fixture(scope="module")
def tray(tmp_path_factory):
    if not POWERSHELL:
        pytest.skip("Windows PowerShell isn't on this machine")
    root = _a_persons_folder(tmp_path_factory.mktemp("tray"))
    folder = root / "FCC label helper"
    folder.mkdir()
    (folder / "fcc-label-helper.version").write_text("aaa")
    (root / "tray.ps1").write_text(TRAY_PS, encoding="ascii")
    r = subprocess.run([POWERSHELL, "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(root / "tray.ps1"),
                        "-Source", SOURCE, "-Folder", str(folder)], capture_output=True, text=True, timeout=90, encoding="utf-8",
                       errors="replace", env={**os.environ, "FCC_LABEL_HELPER_UNSEEN": "1", "FCC_LABEL_HELPER_ROOT": str(root)})
    assert r.returncode == 0 and not r.stderr.strip(), r.stderr
    got = json.loads((folder / "out.json").read_text(encoding="utf-8"))
    got["folder"], got["root"] = folder, root
    return got


def _said(text):
    """Describe()'s words: {name: value}, a name said more than once a list."""
    out = {}
    for line in text.strip().split("\n"):
        k, _, v = line.partition("=")
        out.setdefault(k, []).append(v)
    return {k: v if k in ("menu", "line") else v[0] for k, v in out.items()}


def test_one_helper_goes_by_one_name_on_this_pc(tray):
    """The helper, its set-up and a second start reach each other by it, and a run in a console, which
    builds no icon, takes the same name."""
    assert [a == b for a, b in tray["signals"]] == [True] * 3
    assert len({a for a, _ in tray["signals"]}) == 3
    assert tray["oldFile"][0] == tray["oldFile"][1], "settings from before `send` print through the driver"


def test_its_window_says_how_it_stands_and_what_it_has_been_doing(tray):
    first, now = _said(tray["before"]), _said(tray["ready"])
    assert first["window"] == "closed" and "head" not in first, "it starts as its icon alone"
    assert tray["shown"] is True and now["window"] == "open"
    assert (now["mood"], now["head"], now["detail"], now["update"]) == ("ready", "Ready", "It is on.", "no")
    lines = [re.sub(r"^\d+:\d\d\s?\S*\s+", "", l) for l in now["line"]]
    assert lines[1:] == ["Printed 1 label: #108.", "The label printer needs a look: The cover is open.", "Today", "Started."]
    assert now["foot"] == ("Closing this window doesn't stop it: it stays as the label icon by the clock. After Quit, start it again "
                           "from the Start menu: type FCC label helper.")
    log = (tray["folder"] / "helper.log").read_text(encoding="utf-8")
    assert re.search(r"\d\d  \. Job b2: 1 label\(s\), try 1\n", log), "the log keeps its fuller words, the window doesn't"
    assert tray["closed"] == "window=closed" or tray["closed"] == ["window=closed"]


def test_its_menu_leads_with_the_printer_and_how_it_stands(tray):
    ready, printing = _said(tray["ready"]), _said(tray["printing"])
    assert ready["menu"] == ["Computer room & den label printer", "Ready. No labels to print.", "Open FCC", "What it has been doing\u2026",
                             "Start when I log in", "Remove it from this PC\u2026", "Quit\u2026"]
    assert printing["menu"][1:3] == ["Printing: label 1 of 2", "Update it: FCC has a newer one"]
    assert printing["tip"] == "FCC label helper (update ready): Printing" and printing["update"] == "yes"


def test_quit_says_how_to_start_it_again_and_waits_for_a_print(tray):
    printing, idle = tray["asked"]
    again = "Labels you print wait in FCC until it runs again. To start it again, open the Start menu and type FCC label helper"
    assert printing == (f"Quit the label helper?\nIt is printing now. {again}, or log in again.\nQuit when it's done / Quit now / "
                        f"Keep it running")
    assert idle == f"Quit the label helper?\n{again}.\nQuit / Keep it running"
    assert tray["quitting"] == [False, True], "Keep it running kept it, and the set-up's own ask ends it"
    assert _said(tray["stopping"])["tip"] == "FCC label helper: Stopping"
    assert tray["busy"] == [False, True, False], "the set-up can tell that it prints"


def test_starting_at_log_in_is_a_shortcut_in_the_startup_folder(tray):
    assert tray["start"] == [True, str(tray["root"] / "Startup" / "FCC label helper.lnk"), False]
    assert tray["switchedOff"] == [False, True], "off in Windows' own Settings is off here, and on again here is on there"
    login = tray["links"][1]
    script = str(tray["folder"] / "fcc-label-helper.ps1")
    assert login[0].lower().endswith(r"\system32\conhost.exe")
    assert login[1].endswith(f'-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{script}" -Tray'), "its icon alone"
    assert login[2] == str(tray["folder"]) and login[3].startswith(str(tray["folder"] / "FCC label helper.ico")) and login[4] == 7


def test_its_start_menu_entry_lends_its_name_to_no_other_program(tray):
    """Windows gives the name and the icon of a Start menu entry to every program like the one it starts. The entry
    started conhost, so Task Manager called each conhost on the PC "FCC label helper": 26 of them on Derek's, Docker's
    and his editor's among them, where one was the helper's (2026-12-29)."""
    menu, _, bare = tray["links"]
    assert menu[0] == str(tray["folder"] / "FCC label helper.cmd") and menu[1] == "", "a file of the helper's own"
    assert menu[2] == str(tray["folder"]) and menu[3].startswith(str(tray["folder"] / "FCC label helper.ico")) and menu[4] == 7
    assert f'string AppId = "{menu[5]}"' in read("fcc-label-tray.cs") and menu[5], "the app the helper itself says it is"
    # With no .cmd beside it (another program kept the set-up from putting it there), the entry opens the helper all the same.
    assert bare[0].lower().endswith(r"\system32\conhost.exe")
    assert bare[1].endswith(f'-File "{tray["folder"] / "fcc-label-helper.ps1"}" -Tray -Show')
    # Windows' own two programs, by their full paths: by its name, one of the same name beside the file would start.
    start = [w for w in read("FCC label helper.cmd").splitlines() if w.startswith("start ")]
    assert len(start) == 1 and start[0].split('"')[3::2][:2] == [r"%SystemRoot%\System32\conhost.exe",
                                                                r"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"], start


def test_an_error_in_its_window_goes_to_its_log_once_and_it_runs_on(tray):
    """Windows' own box for one would come back at every tick of its timer."""
    still, *said = tray["trouble"]
    assert _said(still)["window"] in ("open", "closed"), "it answers after it"
    assert len(said) == 1 and "  . Its icon or window met an error and went on: " in said[0], said


def test_its_icon_file_holds_every_size_windows_shows(tray):
    from PIL import Image
    ico = Image.open(tray["folder"] / "FCC label helper.ico")
    assert sorted(ico.info["sizes"]) == [(n, n) for n in (16, 20, 24, 32, 48, 64, 256)]


# --- its icon when FCC has a newer helper (Derek, 2026-12-29: "the user isn't aware of an update, unless they
#     right click or open the window") ----------------------------------------------------------------------

NEWER_PS = r"""
param([string]$Source, [string]$Folder)
$ErrorActionPreference = 'Stop'
Add-Type -Path (Join-Path $Source 'fcc-label-tray.cs') -ReferencedAssemblies System.Windows.Forms, System.Drawing
[FccTray]::Start($Folder, 'http://fcc.example:8000', [FccTray]::SignalFor('commands', '', ''), $false)
$out = [ordered]@{}; $icon = [FccTray].GetField('icon', [Reflection.BindingFlags]'NonPublic, Static').GetValue($null)
function Save-Picture($b, [string]$name) { $b.Save((Join-Path $Folder "$name.png"), [System.Drawing.Imaging.ImageFormat]::Png); $b.Dispose() }
function Look([string]$name) { $out[$name] = [FccTray]::Describe(); Save-Picture ($icon.Icon.ToBitmap()) "icon $name" }
foreach ($newer in $false, $true, $false) { foreach ($s in @('ready', 'Ready'), @('off', 'The label printer is off'), @('print', 'Printing'), @('look', 'The label printer needs a look')) {
  [FccTray]::Update($newer); [FccTray]::Stand($s[0], $s[1], ''); Look "$($s[0]) $newer" } }
[FccTray]::Update($true); [FccTray]::Stand('off', 'The label printer is off', ''); [void][FccTray]::QuitOther($PID); [void][FccTray]::Wait(5000); Look 'stopping'
[FccTray]::Stand('print', 'Printing', ''); Look 'stopping once it printed'
foreach ($px in 16, 20, 24, 32, $icon.Icon.Width | Select-Object -Unique) { foreach ($m in 'ready', 'off', 'print', 'look') { foreach ($newer in $false, $true) {
  Save-Picture ([FccTray]::Tag($px, $m, $newer)) "$px $m $newer" } } }
[FccTray]::Stop()
[IO.File]::WriteAllText((Join-Path $Folder 'newer.json'), ($out | ConvertTo-Json -Compress))
"""


@pytest.fixture(scope="module", params=["set up", "by hand"])
def newer(request, tmp_path_factory):
    """What the icon says in each mood, with and without a newer helper in FCC: {"off True": {"mark": ..., "tip": ...}}."""
    if not POWERSHELL:
        pytest.skip("Windows PowerShell isn't on this machine")
    root = _a_persons_folder(tmp_path_factory.mktemp("newer"))
    folder = root / "FCC label helper"
    folder.mkdir()
    if request.param == "set up":
        (folder / "fcc-label-helper.version").write_text("aaa")
    (root / "newer.ps1").write_text(NEWER_PS, encoding="ascii")
    r = subprocess.run([POWERSHELL, "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(root / "newer.ps1"),
                        "-Source", SOURCE, "-Folder", str(folder)], capture_output=True, text=True, timeout=90, encoding="utf-8",
                       errors="replace", env={**os.environ, "FCC_LABEL_HELPER_UNSEEN": "1", "FCC_LABEL_HELPER_ROOT": str(root)})
    assert r.returncode == 0 and not r.stderr.strip(), r.stderr
    said = json.loads((folder / "newer.json").read_text(encoding="utf-8"))
    return {"how": request.param, "folder": folder, "said": {k: _said(v) for k, v in said.items()}}


def _picture(newer, *name):
    from PIL import Image
    return Image.open(newer["folder"] / (" ".join(map(str, name)) + ".png")).convert("RGBA")


def test_its_icon_says_when_fcc_has_a_newer_helper(newer):
    """A mark on the icon and words in its hover text: until 2026-12-29 only its menu and its window said so. What it
    does now and what it needs from a person keep their own marks, and come first."""
    ours = newer["how"] == "set up"            # a copy put there by hand is one FCC can't replace: it never says so
    now = newer["said"]
    assert {k: v["mark"] for k, v in now.items()} == {
        "ready False": "", "off False": "", "print False": "print", "look False": "look",
        "ready True": "newer" if ours else "", "off True": "newer" if ours else "", "print True": "print", "look True": "look",
        "stopping": "", "stopping once it printed": "print"}
    said = " (update ready)" if ours else ""
    assert now["off True"]["tip"] == f"FCC label helper{said}: The label printer is off"
    assert now["look True"]["tip"] == f"FCC label helper{said}: The label printer needs a look", "its longest words, whole"
    assert now["off False"]["tip"] == "FCC label helper: The label printer is off"
    assert now["stopping"]["tip"] == now["stopping once it printed"]["tip"] == "FCC label helper: Stopping", "for that update, most likely"
    assert [any(m.startswith("Update it") for m in now[k]["menu"]) for k in ("off True", "off False")] == [ours, False]


def test_the_icon_itself_has_the_mark_of_a_newer_helper(newer):
    """The icon by the clock itself, not what the helper says of it: a kept picture of a mood once drawn plain would never
    get its arrow, with every word right. Windows keeps a see-through pixel's colors times how much of it shows."""
    def pixels(im):
        b = im.tobytes()
        return [b[i:i + 4] for i in range(0, len(b), 4)]

    for name, now in newer["said"].items():
        shown = _picture(newer, "icon", name)
        drawn = _picture(newer, shown.width, now["mood"], now["mark"] == "newer")
        other = [(s, d) for s, d in zip(pixels(shown), pixels(drawn)) if s[3] != d[3] or max(abs(s[i] - d[i] * d[3] / 255) for i in range(3)) > 1]
        assert not other, (name, len(other), other[:2])


def test_the_mark_of_a_newer_helper_can_be_seen_at_every_size(newer):
    for px in (16, 20, 24, 32):
        for mood in ("print", "look"):
            assert _picture(newer, px, mood, True).tobytes() == _picture(newer, px, mood, False).tobytes(), "those two marks stand alone"
        for mood in ("ready", "off"):
            plain, marked = _picture(newer, px, mood, False), _picture(newer, px, mood, True)
            green = [c for _, c in sorted(((n, c) for n, c in marked.getcolors(px * px) if c[3] == 255 and c[1] > c[0] + 60 and c[1] > c[2] + 60),
                                          reverse=True)]
            assert green and not [c for _, c in plain.getcolors(px * px) if c[3] and c[1] > c[0] + 60 and c[1] > c[2] + 60]
            of_it = sum(n for n, c in marked.getcolors(px * px) if c == green[0])
            assert of_it >= px * px * 0.08, (px, mood, of_it)
            # All around it, there or a pixel further out, is something it stands out from (3:1, the bar for a picture): on a
            # light taskbar the green alone is 1.65:1, on the yellow tag 1.18:1.
            at = {(x, y): marked.getpixel((x, y)) for x in range(px) for y in range(px)}
            arrow = {p for p, c in at.items() if c == green[0]}
            for bar in ((243, 243, 243), (32, 32, 32)):
                far = {p: _ratio(green[0][:3], [round(v * c[3] / 255 + b * (1 - c[3] / 255)) for v, b in zip(c, bar)]) for p, c in at.items()}
                by = {(x + a, y + b) for x, y in arrow for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))} - arrow
                low = {p: best for p in by if p in at and (best := max(far.get((p[0] + a, p[1] + b), 1) for a in (-1, 0, 1) for b in (-1, 0, 1))) < 3}
                assert not low, (px, mood, bar, low)


# --- the helper and its set-up, whole ------------------------------------------------------------------

class Place:
    """A folder that stands for a person's own on this PC, and what runs from it."""

    def __init__(self, root):
        self.root, self.folder = root, root / "FCC label helper"
        self.env = {**os.environ, "FCC_LABEL_HELPER_UNSEEN": "1", "FCC_LABEL_HELPER_ROOT": str(root)}

    def ps(self, *args, answers=(), timeout=120):
        r = subprocess.run([POWERSHELL, "-NoProfile", *args], capture_output=True, text=True, timeout=timeout, encoding="utf-8",
                           errors="replace", env={**self.env, "FCC_LABEL_HELPER_ANSWERS": "|".join(answers)}, cwd=str(self.root))
        assert not r.stderr.strip(), r.stderr
        return r.returncode, r.stdout

    def script(self, path, *args, answers=()):
        return self.ps("-ExecutionPolicy", "Bypass", "-File", str(path), *args, answers=answers)

    def running(self):
        """{process id: its command line} of every helper running from this folder."""
        _, out = self.ps("-Command", "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | Where-Object { $_.CommandLine -like "
                         "'*fcc-label-helper.ps1*' } | ForEach-Object { \"$($_.ProcessId) $($_.CommandLine)\" }")
        found = [l.split(" ", 1) for l in out.splitlines() if str(self.root).lower() in l.lower()]
        return {int(pid): words for pid, words in found}

    def settings(self):
        return json.loads((self.folder / "fcc-label-helper.json").read_text(encoding="utf-8"))

    def log(self):
        return [l[21:] for l in (self.folder / "helper.log").read_text(encoding="utf-8").splitlines()]

    def asked(self):
        f = self.root / "asked.txt"
        return f.read_text(encoding="utf-8").strip().split("\n\n") if f.exists() else []

    def apps(self):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{APPS}\{self.root.name}") as k:
                return {n: v for n, v, _ in (winreg.EnumValue(k, i) for i in range(winreg.QueryInfoKey(k)[1]))}
        except OSError:
            return None

    def close(self):
        import winreg
        for pid in self.running():
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
        for key in (rf"{APPS}\{self.root.name}", APPS):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)       # refused while it still holds another run's
            except OSError:
                pass


@pytest.fixture
def place(tmp_path):
    if not POWERSHELL:
        pytest.skip("Windows PowerShell isn't on this machine")
    p = Place(_a_persons_folder(tmp_path))
    yield p
    p.close()


@pytest.fixture
def fcc(monkeypatch, tmp_path_factory):
    """FCC's real routes on 127.0.0.1, handing out a copy of the helper's files a test may change."""
    from werkzeug.serving import make_server
    served = tmp_path_factory.mktemp("served")
    for n in label_helper_files.FILES + (label_helper_files.GET,):
        shutil.copy(os.path.join(SOURCE, n), served / n)
    monkeypatch.setattr(label_helper_files, "FOLDER", str(served))
    srv = make_server("127.0.0.1", 0, app_module.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    srv.url, srv.served = f"http://127.0.0.1:{srv.server_port}", served
    yield srv
    srv.shutdown()


def _until(what, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        got = what()
        if got:
            return got
        time.sleep(0.2)
    raise AssertionError("it didn't happen in time")


def _row():
    return label_jobs.printers(with_tokens=True)[0]


def test_the_line_sets_a_pc_up_updates_it_and_takes_it_off_again(place, fcc):
    """The whole of it, as a person does it: the line Settings shows, pasted into PowerShell under this
    PC's own rules for scripts; pasted a second time; the icon's Update it; its Remove it from this PC."""
    printer, _ = label_jobs.add_printer("Computer room")
    line = f"[Console]::OutputEncoding = [Text.Encoding]::UTF8; irm {fcc.url}/label-helper/computer-room | iex"
    code, said = place.ps("-Command", line)
    assert code == 0
    assert [l.strip() for l in said.strip().splitlines()] == [
        "FCC label helper",
        f"Setting this PC up for the Computer room printer, for the FCC at {fcc.url}.",
        f"The helper is in {place.folder}.",
        "It is in the Start menu as FCC label helper, and it starts when you log in.",
        "Starting it now.",
        "Done: its window is open, and its label icon is by the clock. If you don't see the icon, press the ^ there and drag it "
        "beside the clock."]
    assert sorted(os.listdir(place.folder)) == ["FCC label helper.cmd", "FCC label helper.ico", "fcc-label-helper.json", "fcc-label-helper.ps1",
                                                "fcc-label-helper.version", "fcc-label-setup.ps1", "fcc-label-tray.cs", "helper.log"]
    assert place.settings() == {"fcc_url": fcc.url, "token": _row()["token"], "label_printer": printer["id"],
                                "label_printer_name": "Computer room", "send": "commands"}
    for where in ("Start menu", "Startup"):
        assert os.listdir(place.root / where) == ["FCC label helper.lnk"]
    apps = place.apps()
    assert apps["DisplayName"] == "FCC label helper" and apps["DisplayVersion"] == label_helper_files.version()
    assert apps["UninstallString"].endswith(rf'-File "{place.folder}\fcc-label-setup.ps1" -Remove')
    assert not [f for f in os.listdir(place.root) if "set-up" in f], "nothing is left of the fetched copy here"
    _until(lambda: _row()["seen_at"])
    assert (_row()["pc"], _row()["files"]) == (PC, label_helper_files.version())
    first = place.running()
    assert len(first) == 1

    # Pasted again, it takes its own place: one helper, a new token, nothing asked.
    code, said = place.ps("-Command", line)
    assert code == 0 and "Done: its window is open" in said and "Ended the helper" not in said
    second = place.running()
    assert len(second) == 1 and second.keys() != first.keys()
    assert place.settings()["token"] == _row()["token"]
    assert place.asked() == []

    # FCC has a newer helper, and the icon's menu puts it in place: its settings stay as they are.
    before = place.settings()
    with open(fcc.served / "fcc-label-tray.cs", "ab") as f:
        f.write(b"// newer\r\n")
    _until(lambda: "FCC has a newer label helper: right-click the icon, then Update it." in place.log())
    assert _described(place)["mark"] == "newer", "its icon says so by itself"
    os.remove(place.folder / "described.txt")
    os.remove(place.root / "Startup" / "FCC label helper.lnk")            # a person took Start when I log in off
    code, _ = place.script(place.folder / "fcc-label-setup.ps1", "-Update")
    assert code == 0 and place.settings() == before
    assert (place.folder / "fcc-label-tray.cs").read_text().endswith("// newer\n")
    assert os.listdir(place.root / "Startup") == [], "an update leaves that choice alone"
    third = place.running()
    assert len(third) == 1 and third.keys() != second.keys()
    log = place.log()
    assert log.index("Updated: FCC's newer label helper is in its place.") > log.index("Stopped.")
    _until(lambda: _row()["files"] == label_helper_files.version())
    assert _described(place)["mark"] == "", "the newer one is in its place"
    os.remove(place.folder / "described.txt")

    # Remove it from this PC asks first, opening on Keep it.
    code, _ = place.script(place.folder / "fcc-label-setup.ps1", "-Remove")
    assert code == 0 and place.running().keys() == third.keys(), "Keep it kept it"
    # Confirmed, as Windows' list of installed apps runs it.
    hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)
    subprocess.Popen(apps["UninstallString"], env={**place.env, "FCC_LABEL_HELPER_ANSWERS": "Remove it"}, startupinfo=hidden,
                     creationflags=subprocess.CREATE_NEW_CONSOLE)
    _until(lambda: not place.folder.exists() and len(place.asked()) == 3)
    assert place.running() == {}
    assert not place.folder.exists() and os.listdir(place.root / "Start menu") == [] and place.apps() is None
    assert (_row()["pc"], _row()["seen_at"]) == ("", None), "FCC knows it is gone"
    question = ("Remove the label helper from this PC?\nLabels you print for the Computer room printer then wait in FCC until a PC is "
                "set up for it again, from FCC's Settings, Label Printers.\nRemove it / Keep it")
    assert place.asked() == [question, question, "The label helper is off this PC\nYou can set it up again from FCC's Settings, "
                                                 "Label Printers.\nOK"]


def test_nothing_changes_until_a_person_says_so(place, fcc):
    """The label printer is set up on another PC, or this PC prints for another FCC or another label
    printer: the set-up asks, opening on the answer that leaves everything as it is."""
    here, _ = label_jobs.add_printer("Computer room")
    den, _ = label_jobs.claim(here["id"], "DEN-PC")
    set_up = fcc.served / "fcc-label-setup.ps1"
    args = ("-Fcc", fcc.url, "-Printer", here["id"])
    code, said = place.script(set_up, *args)
    assert code == 1 and said.strip().splitlines()[-1] == "Nothing was changed."
    assert place.asked() == ["Set it up on this PC?\nThe Computer room printer is set up on DEN-PC. If you set it up here, the helper on "
                             "DEN-PC no longer prints for it.\nSet it up here / Leave it as it is"]
    assert _row()["token"] == den["token"] and not place.folder.exists()

    place.folder.mkdir()
    file = place.folder / "fcc-label-helper.json"
    file.write_text(json.dumps({"fcc_url": "http://other.example:8000/", "token": "t", "send": "commands"}), encoding="utf-8")
    code, said = place.script(set_up, *args, answers=["Leave it as it is"])
    assert code == 1 and "Nothing was changed." in said
    assert place.asked()[-1] == (
        f"Switch this PC to this FCC?\nThe label helper on this PC prints labels for the FCC at http://other.example:8000. One helper prints "
        f"for one FCC, so from now on it would print for the FCC at {fcc.url} instead. If it is printing now, wait until it's done.\n"
        f"Switch it / Leave it as it is")
    office, _ = label_jobs.add_printer("Office")
    file.write_text(json.dumps({"fcc_url": fcc.url, "token": office["token"], "send": "commands", "label_printer": office["id"],
                                "label_printer_name": "Office"}), encoding="utf-8")
    code, said = place.script(set_up, *args, answers=["Leave it as it is"])
    assert code == 1 and place.asked()[-1].startswith("Set this PC up for another label printer?\nThe label helper on this PC prints for the "
                                                      "Office printer in FCC.")
    assert json.loads(file.read_text(encoding="utf-8"))["token"] == office["token"] and _row()["token"] == den["token"]
    assert os.listdir(place.folder) == ["fcc-label-helper.json"] and place.running() == {}


def test_a_set_up_that_cant_go_on_says_why_and_changes_nothing(place, fcc, monkeypatch):
    printer, _ = label_jobs.add_printer("Computer room")
    set_up = fcc.served / "fcc-label-setup.ps1"
    monkeypatch.setattr(label_jobs, "claim", lambda *a: (_ for _ in ()).throw(
        label_jobs.Refused("printing", "The Computer room printer is printing now (#57), so nothing was changed. Set this PC up once "
                                       "it's done.", 409)))
    code, said = place.script(set_up, "-Fcc", fcc.url, "-Printer", printer["id"])
    assert code == 1 and said.strip().splitlines()[-1].endswith("Set this PC up once it's done.")
    gone = "http://127.0.0.1:9"
    code, said = place.script(set_up, "-Fcc", gone, "-Printer", printer["id"])
    assert code == 1 and f"FCC didn't answer at {gone}" in said and "so nothing was changed." in said
    code, said = place.script(set_up)
    assert code == 1 and "Copy the line from FCC's Settings, Label Printers." in said
    # A folder someone copied by hand is never emptied or replaced by the set-up in it.
    for what in ("-Remove", "-Update"):
        code, _ = place.script(set_up, what)
        assert code == 1 and place.asked()[-1] == (
            f"FCC label helper\nThe files in {fcc.served} were copied there (a manual set-up), so this can't change them. Nothing was "
            f"changed.\nOK")
    assert sorted(os.listdir(fcc.served)) == sorted(label_helper_files.FILES + (label_helper_files.GET,))
    assert not place.folder.exists() and place.apps() is None


def test_an_older_helper_put_there_by_hand_gives_way(place, fcc):
    """Derek's own, before Group 70e: a folder of its own, a PowerShell window, no icon. It is ended,
    what was set in its file by hand is kept, and the person hears which folder can go."""
    printer, _ = label_jobs.add_printer("Computer room")
    old = place.root / "by hand"
    old.mkdir()
    (old / "fcc-label-helper.ps1").write_text("Start-Sleep -Seconds 120\r\n", encoding="ascii")
    (old / "fcc-label-helper.json").write_text(json.dumps({
        "fcc_url": fcc.url + "/", "token": printer["token"], "send": "commands", "usb_device": "A1",
        "ask_every_seconds": 7}), encoding="utf-8")
    other = place.root / "another printer"            # a second label printer's helper on this PC: left alone
    other.mkdir()
    shutil.copy(old / "fcc-label-helper.ps1", other / "fcc-label-helper.ps1")
    (other / "fcc-label-helper.json").write_text(json.dumps({"fcc_url": fcc.url, "token": "x", "send": "commands", "usb_device": "B2"}),
                                                 encoding="utf-8")
    ps = [subprocess.Popen([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(d / "fcc-label-helper.ps1")],
                           env=place.env) for d in (old, other)]
    _until(lambda: len(place.running()) == 2)
    code, said = place.script(fcc.served / "fcc-label-setup.ps1", "-Fcc", fcc.url, "-Printer", printer["id"])
    assert code == 0, said
    assert "Ended the helper in " in said and r"\by hand. You can delete that folder." in said
    assert ps[0].wait(5) is not None and ps[1].poll() is None
    got = place.settings()
    assert {k: got[k] for k in ("send", "usb_device", "ask_every_seconds")} == {
        "send": "commands", "usb_device": "A1", "ask_every_seconds": 7}
    assert got["token"] == _row()["token"] != printer["token"]
    assert (place.folder / "fcc-label-helper.version").read_text() == "copied", "run from a copied folder: FCC's files are the newer ones"
    code, _ = place.script(place.folder / "fcc-label-setup.ps1", "-Remove", answers=["Remove it"])
    assert code == 0 and not place.folder.exists()
    assert ps[1].poll() is None and list(place.running()) == [ps[1].pid], "only its own helper is ended"


# --- the helper alone, against an FCC that answers what a test says --------------------------------------

@pytest.fixture
def alone(place):
    """A helper in a folder of its own, with no set-up, and the FCC it asks: `alone.answer` is
    (status, body) for its asks, `alone.heard` what it said."""
    class Answer(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            place.heard.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            status, body = place.answer
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    place.heard, place.answer = [], (200, {"success": True, "printer": {"id": "lp-1", "name": "Computer room"}, "waiting": 0,
                                           "helper_files": "bbb"})
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    place.folder.mkdir()
    for n in ("fcc-label-helper.ps1", "fcc-label-tray.cs", "fcc-label-setup.ps1"):
        shutil.copy(os.path.join(SOURCE, n), place.folder / n)
    (place.folder / "fcc-label-helper.json").write_text(json.dumps({
        "fcc_url": f"http://127.0.0.1:{srv.server_port}", "token": "t" * 24, "send": "commands", "ask_every_seconds": 2}), encoding="utf-8")
    place.start = lambda *more: subprocess.Popen(
        [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(place.folder / "fcc-label-helper.ps1"), "-Tray", *more],
        env=place.env)
    yield place
    srv.shutdown()


def _tell(place, name, answer="", pid=None):
    """Sets one of the running helper's events, and waits for its answer when one is named. `pid`: the
    set-up's own way to one helper, by its process."""
    if pid is not None:
        code, out = place.ps("-Command", f"[void][Threading.EventWaitHandle]::OpenExisting('Local\\FccLabelHelper-pid-{pid}{name}').Set()")
        assert code == 0, out
        return
    script = (f"$n = 'Local\\FccLabelHelper-'; $id = ('commands||' + '|' + $env:FCC_LABEL_HELPER_ROOT).ToLowerInvariant(); "
              f"$sha = [Security.Cryptography.SHA1]::Create(); "
              f"$n += -join ($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($id)) | ForEach-Object {{ $_.ToString('x2') }}); "
              + (f"$d = New-Object Threading.EventWaitHandle($false, 'AutoReset', ($n + '{answer}')); " if answer else "")
              + f"[void][Threading.EventWaitHandle]::OpenExisting($n + '{name}').Set()" + (f"; $d.WaitOne(8000)" if answer else ""))
    code, out = place.ps("-Command", script)
    assert code == 0 and (not answer or "True" in out)


def _described(place):
    _tell(place, "-describe", "-described")
    return _said((place.folder / "described.txt").read_text(encoding="utf-8"))


def test_started_twice_it_shows_the_one_that_runs_and_quit_ends_it(alone):
    first = alone.start()
    _until(lambda: len(alone.heard) > 1)
    # FCC first, whether it takes its token; then its printer.
    assert alone.heard[:2] == [("/api/label_jobs/hello", {"printer_says": "", "pc": PC}), ("/api/label_jobs/hello", {
        "printer_says": "no Brother label printer is on and plugged into this PC by USB", "pc": PC})], "no USB printer is ever reached here"
    assert alone.start("-Show").wait(30) == 0, "the second leaves"
    now = _described(alone)
    assert now["window"] == "open" and (now["mood"], now["head"]) == ("off", "The label printer is off")
    # A copy put there by hand: no Remove or Update of its own, and the way to start it is its folder's.
    assert not [m for m in now["menu"] if m.startswith(("Remove", "Update"))]
    assert now["foot"].endswith("After Quit, start it again with FCC label helper.cmd, in its folder.")
    _tell(alone, "-quit", pid=first.pid)
    assert first.wait(20) == 0
    assert [l for l in alone.log() if not l.startswith(". ")] == [
        f"Started. It prints labels for FCC at {alone_url(alone)}.", "The label printer is off. Labels wait in FCC until it's on.", "Stopped."]
    # Killed, its name is free again: a new one starts.
    second = alone.start()
    _until(lambda: len(alone.log()) > 5)
    second.kill()
    second.wait(10)
    before = len(alone.heard)
    third = alone.start()
    _until(lambda: len(alone.heard) > before)
    assert third.poll() is None


def alone_url(place):
    return json.loads((place.folder / "fcc-label-helper.json").read_text(encoding="utf-8"))["fcc_url"]


def test_its_start_menu_entry_starts_it_with_its_window(place, fcc):
    """Quit, or ended in Task Manager, it is started again from there: "making sure I can find and start it again"."""
    label_jobs.add_printer("Computer room")
    code, said = place.ps("-Command", f"irm {fcc.url}/label-helper/computer-room | iex")
    assert code == 0, said
    for pid in place.running():
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
    _until(lambda: not place.running())
    entry = place.root / "Start menu" / "FCC label helper.lnk"
    assert _opens(place, entry) == str(place.folder / "FCC label helper.cmd")
    place.ps("-Command", "Start-Process -FilePath ([Environment]::GetEnvironmentVariable('FCC_LABEL_HELPER_ROOT') + '\\Start menu\\FCC label helper.lnk')")
    (words,) = _until(place.running).values()
    assert words.endswith(f'-File "{place.folder}\\fcc-label-helper.ps1" -Tray -Show')
    _until(lambda: sum(l.startswith("Started. ") for l in place.log()) == 2)
    assert _described(place)["window"] == "open"


def _opens(place, link):
    """What a shortcut opens, read by Windows' own shell."""
    code, out = place.ps("-Command", "[Console]::OutputEncoding = [Text.Encoding]::UTF8; $f = $env:FCC_LABEL_HELPER_ROOT + '\\" + link.parent.name
                         + "'; (New-Object -ComObject Shell.Application).NameSpace($f).ParseName('" + link.name + "').GetLink.Path")
    assert code == 0
    return out.strip()


def test_a_helper_fcc_no_longer_takes_says_what_to_do(alone):
    words = "The Computer room printer is set up on DEN-PC now, so this helper no longer prints for it."
    alone.answer = (403, {"success": False, "error": "bad_token", "msg": words})
    alone.start("-Show")
    _until(lambda: len(alone.heard) > 1)
    now = _described(alone)
    assert (now["mood"], now["head"]) == ("look", "FCC doesn't know this helper")
    assert now["detail"] == (f"{words} If this PC doesn't print FCC's labels any more, take off Start when I log in, quit it, and delete its "
                             f"folder ({alone.folder}).")
    assert "FCC doesn't know this helper any more, so it prints nothing." in [re.sub(r"^\S+ \S+\s+", "", l) for l in now["line"]]
    assert alone.log().count("! FCC doesn't know this helper any more, so it prints nothing.") == 1, "said once, not at every ask"


def test_it_offers_no_update_once_fcc_doesnt_know_it(alone):
    """The label printer was set up on another PC, or taken off FCC: updated, this helper would be turned away again, so
    its icon and its menu speak of the "!" alone."""
    (alone.folder / "fcc-label-helper.version").write_text("aaa")            # as the set-up leaves it: one FCC can replace
    alone.start()
    _until(lambda: len(alone.heard) > 1)
    now = _described(alone)
    assert (now["mark"], now["tip"]) == ("newer", "FCC label helper (update ready): The label printer is off")
    assert [m for m in now["menu"] if m.startswith("Update it")]
    alone.answer = (403, {"success": False, "error": "bad_token", "msg": "The Computer room printer is set up on DEN-PC now."})
    heard = len(alone.heard)
    _until(lambda: len(alone.heard) > heard + 1)
    (alone.folder / "described.txt").unlink()
    now = _described(alone)
    assert (now["mark"], now["tip"]) == ("look", "FCC label helper: FCC doesn't know this helper")
    assert not [m for m in now["menu"] if m.startswith("Update it")]


def test_a_stuck_helper_can_be_ended_and_started_again(alone):
    """Derek: "making sure I can find and start it again if I do need to kill it for whatever reason". A
    second start gets no answer from the one that runs, says so, and with a person's yes it is ended
    and started again. Another label printer's helper on this PC is left alone."""
    hold = ("$n = 'Local\\FccLabelHelper-'; $sha = [Security.Cryptography.SHA1]::Create(); "
            "$id = ('commands||' + '|' + $env:FCC_LABEL_HELPER_ROOT).ToLowerInvariant(); "
            "$n += -join ($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($id)) | ForEach-Object { $_.ToString('x2') }); "
            "$m = New-Object Threading.Mutex($true, $n); Set-Content -Path (Join-Path $PSScriptRoot 'held.txt') -Value $PID; "
            "Start-Sleep -Seconds 120\r\n")
    ps = []
    for name, more in (("stuck", {}), ("another printer", {"usb_device": "B2"})):
        d = alone.root / name
        d.mkdir()
        (d / "fcc-label-helper.ps1").write_text(hold if name == "stuck" else "Start-Sleep -Seconds 120\r\n", encoding="ascii")
        (d / "fcc-label-helper.json").write_text(json.dumps({"fcc_url": alone_url(alone), "token": "t", "send": "commands", **more}),
                                                 encoding="utf-8")
        ps.append(subprocess.Popen([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(d / "fcc-label-helper.ps1")],
                                   env=alone.env))
    _until(lambda: (alone.root / "stuck" / "held.txt").exists())
    assert alone.start("-Show").wait(40) == 3, "left as it is without a yes"
    assert ps[0].poll() is None and not alone.heard
    alone.env["FCC_LABEL_HELPER_ANSWERS"] = "End it and start again"
    assert alone.start("-Show").wait(40) == 3
    _until(lambda: alone.heard, 30)
    assert ps[0].wait(5) is not None and ps[1].poll() is None
    assert alone.asked()[0].startswith("The label helper is already running\nThe one that is running didn't answer: it may be stuck, or "
                                       "it may run in a PowerShell window, with no icon by the clock. ")
    assert _described(alone)["head"] == "The label printer is off"


def test_a_helper_with_no_settings_says_where_they_come_from(alone):
    os.remove(alone.folder / "fcc-label-helper.json")
    assert alone.start().wait(30) == 2
    assert alone.asked() == ["The label helper can't start\nIt has no settings yet. Set it up from FCC: open Settings, then Label Printers, "
                             "on this PC.\nOK"]

