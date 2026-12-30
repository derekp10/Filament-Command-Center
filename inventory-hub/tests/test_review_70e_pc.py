"""The agent review of Group 70e (2026-12-25), the PC's half: the label helper's set-up, its icon and its
print loop (label_helper/). Each case was red on dev `095612c3`, but for the ones that say what must stay.

The real scripts run under Windows PowerShell, unseen, in a folder that stands for a person's own: the
harness, and why nothing here can touch this PC's own helper, its Start menu or its label printer, is
tests/test_label_tray_70e.py's. A helper started by hand names no folder in its command line, so a test's
carries the test's own folder as a last word; the set-up, under a test, leaves every other one alone. FCC's
half of the review is tests/test_review_70e_fcc.py.

Hermetic; skipped where there is no Windows PowerShell.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from ctypes import wintypes

import pytest

import label_helper_files
import label_jobs
from test_label_helper_70b import HARNESS, HELPER, _printer, _writes
from test_label_tray_70e import (PC, POWERSHELL, SOURCE, _described, _opens, _row, _said, _tell, _until, alone, alone_url,  # noqa: F401
                                 fcc, place)

pytestmark = pytest.mark.skipif(not POWERSHELL, reason="Windows PowerShell isn't on this machine")

BY_HAND = "Start-Sleep -Seconds 150\r\n"           # a helper from before Group 70e, as far as the set-up can tell
OLD_SETTINGS = {"send": "commands", "printer": "Brother PT-P710BT", "ask_every_seconds": 7}      # as its README had them filled in
PROGRAM = ("fcc-label-helper.ps1", "fcc-label-tray.cs", "fcc-label-setup.ps1", "FCC label helper.cmd")

if os.name == "nt":
    K = ctypes.WinDLL("kernel32", use_last_error=True)
    K.CreateMutexW.restype = K.CreateFileW.restype = wintypes.HANDLE
    K.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    K.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                              wintypes.HANDLE)
    K.CreateEventW.restype = wintypes.HANDLE
    K.CreateEventW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
    K.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    K.ReleaseMutex.argtypes = K.CloseHandle.argtypes = (wintypes.HANDLE,)


class held:
    """A file another program is reading (a backup, an antivirus): others may read it, nobody may change it."""

    def __init__(self, path, share=1):
        self.h = K.CreateFileW(str(path), 0x80000000, share, None, 3, 0, None)
        assert self.h and self.h != wintypes.HANDLE(-1).value, ctypes.get_last_error()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.let_go()

    def let_go(self):
        if self.h:
            K.CloseHandle(self.h)
            self.h = None


def _signal(root, send="commands", usb="", printer=""):
    return "Local\\FccLabelHelper-" + hashlib.sha1(f"{send}|{usb}|{printer}|{root}".lower().encode("utf-8")).hexdigest()


def _is_free(name):
    """Whether nobody holds the turn (or the helper's name) `name` stands for."""
    h = K.CreateMutexW(None, False, name)
    try:
        got = K.WaitForSingleObject(h, 0) in (0, 0x80)
        if got:
            K.ReleaseMutex(h)
        return got
    finally:
        K.CloseHandle(h)


def _shorter(path, **waits):
    """The script's own waits, shortened (its variables: `$name = 90`)."""
    text = open(path, "rb").read().decode("utf-8")
    for name, value in waits.items():
        text = re.sub(rf"(?m)^\${name} = \d+", f"${name} = {value}", text)
    open(path, "wb").write(text.encode("utf-8"))


def _by_hand(place, name="by hand", *, inside=False, script=BY_HAND, **settings):
    """A helper a person put in a folder of its own and started; `inside`: from that folder, naming none."""
    folder = place.root / name
    folder.mkdir()
    (folder / "fcc-label-helper.ps1").write_text(script, encoding="ascii")
    (folder / "fcc-label-helper.json").write_text(json.dumps(settings), encoding="utf-8")
    file = ["fcc-label-helper.ps1", str(place.root)] if inside else [str(folder / "fcc-label-helper.ps1")]
    p = subprocess.Popen([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", *file], env=place.env, cwd=str(folder))
    place.by_hand.append(p)
    p.folder = folder
    return p


@pytest.fixture
def pc(place, fcc):  # noqa: F811
    """This PC and its FCC: `pc.set_up(printer)` is the pasted line's own script."""
    place.by_hand = []
    place.fcc = fcc
    place.set_up = lambda printer, *answers: place.script(fcc.served / "fcc-label-setup.ps1", "-Fcc", fcc.url, "-Printer", printer["id"],
                                                          answers=answers)
    yield place
    for p in place.by_hand:
        p.kill()


def _ended(p):
    try:
        return p.wait(5) is not None
    except subprocess.TimeoutExpired:
        return False


def _name_of(pid):
    return next(p for p in label_jobs.printers(with_tokens=True) if p["id"] == pid)


def _installed(pc, name="Computer room"):  # noqa: F811
    printer, _ = label_jobs.add_printer(name)
    code, said = pc.set_up(printer)
    assert code == 0, said
    _until(lambda: _row()["seen_at"])
    return printer


def _newer(pc):  # noqa: F811
    """FCC has newer files, each of them."""
    for n in PROGRAM:
        with open(pc.fcc.served / n, "ab") as f:
            f.write({"cs": b"// newer\r\n", "cmd": b"rem newer\r\n"}.get(n.rsplit(".", 1)[1], b"# newer\r\n"))


def _files(pc):  # noqa: F811
    return {n: (pc.folder / n).read_bytes() for n in PROGRAM + ("fcc-label-helper.version",)}


# --- an update that meets trouble ------------------------------------------------------------------------

def test_an_update_never_leaves_a_pc_without_its_helper(pc):  # noqa: F811
    """A backup read one of the files as the update came: it had ended the helper by then, left half its files
    new, and said so in a box Windows never showed, which held up every later set-up until the next log-in."""
    _installed(pc)
    _shorter(pc.fcc.served / "fcc-label-setup.ps1", swapS=3)
    _newer(pc)
    was, runs = _files(pc), pc.running()
    with held(pc.folder / "fcc-label-tray.cs"):
        code, _ = pc.script(pc.folder / "fcc-label-setup.ps1", "-Update")
    assert code == 1 and pc.running() == runs, "the helper that ran runs on"
    assert _files(pc) == was, "all of its files as they were"
    assert pc.asked()[-1] == (
        "FCC label helper\nThe helper wasn't updated: another program is using fcc-label-tray.cs, so Windows didn't let the set-up "
        "replace it. The one you had runs on. Choose Update it again in a few minutes.\nOK")
    assert not [n for n in os.listdir(pc.folder) if n.endswith((".new", ".old"))]

    # It goes in once the other program has let go, which the set-up waits for.
    lock = held(pc.folder / "fcc-label-tray.cs")
    threading.Timer(6, lock.let_go).start()
    _shorter(pc.fcc.served / "fcc-label-setup.ps1", swapS=30)
    code, _ = pc.script(pc.folder / "fcc-label-setup.ps1", "-Update")
    assert code == 0 and len(pc.running()) == 1 and pc.running().keys() != runs.keys()
    assert all(b"newer" in _files(pc)[n][-12:] for n in PROGRAM)
    assert (pc.folder / "fcc-label-helper.version").read_text() == label_helper_files.version()
    assert sorted(os.listdir(pc.folder)) == sorted(PROGRAM + ("FCC label helper.ico", "fcc-label-helper.json", "fcc-label-helper.version",
                                                             "helper.log"))


def test_an_update_whose_newer_half_fails_is_told_and_holds_nothing_up(pc):  # noqa: F811
    """The newer set-up runs as a second one, whose windows Windows hid: whatever it has to say, the first one
    says, and its turn is over before the person has read it."""
    _installed(pc)
    (pc.fcc.served / "fcc-label-setup.ps1").write_text("param([switch]$Over)\r\nexit 9\r\n", encoding="ascii")
    setup = pc.folder / "fcc-label-setup.ps1"
    setup.write_bytes(re.sub(rb"(\[void\]\[Question\]::Alone\(\$title, \$words, @\('OK'\), 0, 0\))", rb"\1; Start-Sleep -Seconds 12",
                             setup.read_bytes()))
    turn = _signal(pc.root, "set-up")
    p = subprocess.Popen([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(setup), "-Update"], env=pc.env)
    pc.by_hand.append(p)
    _until(lambda: pc.asked(), 40)
    assert pc.asked() == ["FCC label helper\nThe update stopped part-way, and nothing says why. If the label icon isn't by the clock, open "
                          "the Start menu, type FCC label helper and press Enter.\nOK"]
    assert p.poll() is None and _is_free(turn), "a box that only says how it went keeps no other set-up out"
    assert len(pc.running()) == 1


def test_a_helper_slow_to_start_isnt_said_to_have_failed(pc):  # noqa: F811
    _shorter(pc.fcc.served / "fcc-label-setup.ps1", startS=4)
    helper = pc.fcc.served / "fcc-label-helper.ps1"
    helper.write_bytes(helper.read_bytes().replace(b"if ($Tray) { Enter-OnlyHelper }", b"Start-Sleep -Seconds 14\r\nif ($Tray) { Enter-OnlyHelper }"))
    printer, _ = label_jobs.add_printer("Computer room")
    code, said = pc.set_up(printer)
    assert code == 1 and "didn't start" not in said
    assert said.strip().splitlines()[-1] == (
        "The helper is set up and starting. It hasn't answered yet, but its label icon should show by the clock soon. If it doesn't, open "
        "the Start menu, type FCC label helper and press Enter.")
    _until(lambda: _row()["seen_at"], 40)


# --- the helper a PC has already ---------------------------------------------------------------------------

def test_a_helper_for_another_fcc_is_never_left_beside_the_new_one(pc):  # noqa: F811
    """Its settings name the printer in Windows, as its README had them: the set-up knew a helper only when its
    settings matched to the letter, said Done, and left two on one label printer."""
    printer, _ = label_jobs.add_printer("Computer room")
    old = _by_hand(pc, fcc_url="http://127.0.0.1:9", token="x" * 24, **OLD_SETTINGS)
    _until(lambda: len(pc.running()) == 1)
    code, said = pc.set_up(printer)
    assert code == 1 and said.strip().splitlines()[-1] == "Nothing was changed." and old.poll() is None
    assert pc.asked() == [
        f"Switch this PC to this FCC?\nThe label helper on this PC prints labels for the FCC at http://127.0.0.1:9. One helper prints for "
        f"one FCC, so from now on it would print for the FCC at {pc.fcc.url} instead. If it is printing now, wait until it's done.\n"
        f"Switch it / Leave it as it is"]
    assert _row()["token"] == printer["token"] and not pc.folder.exists()
    code, said = pc.set_up(printer, "Switch it")
    assert code == 0 and _ended(old), said
    assert [str(pc.folder).lower() in line.lower() for line in pc.running().values()] == [True], "one helper, the new one"
    assert {k: pc.settings()[k] for k in OLD_SETTINGS} == OLD_SETTINGS, "what a person set for this PC's printer stays"


@pytest.mark.parametrize("which", ["this FCC by another name", "started inside its folder", "its settings can't be read"])
def test_an_older_helper_is_found_and_ended(pc, which):  # noqa: F811
    printer, _ = label_jobs.add_printer("Computer room")
    url = pc.fcc.url.replace("127.0.0.1", "localhost") if which == "this FCC by another name" else pc.fcc.url
    old = _by_hand(pc, inside=which == "started inside its folder", fcc_url=url, token=printer["token"], **OLD_SETTINGS)
    if which == "its settings can't be read":
        (old.folder / "fcc-label-helper.json").write_text('{"fcc_url": ', encoding="utf-8")
    time.sleep(1.5)
    if which != "this FCC by another name":            # FCC's own answer to its token says that one is this printer's: nothing to ask
        code, said = pc.set_up(printer)
        assert code == 1 and "Nothing was changed." in said and old.poll() is None and not pc.folder.exists()
        title, words, answers = pc.asked()[0].split("\n")
        assert (title, answers) == ("End the label helper that runs?", "End it / Leave it as it is")
        assert words.startswith({"started inside its folder": "A label helper is running in a PowerShell window on this PC, with no icon by the clock, ",
                                 "its settings can't be read": f"The label helper in {old.folder} runs, "}[which])
        assert words.endswith("If it is printing now, wait until it's done.")
    asked = len(pc.asked())
    code, said = pc.set_up(printer, "End it")
    assert code == 0 and _ended(old), said
    assert len(pc.asked()) == asked + (which != "this FCC by another name")
    assert len(pc.running()) == 1
    if which == "this FCC by another name":
        assert {k: pc.settings()[k] for k in OLD_SETTINGS} == OLD_SETTINGS


def test_a_helper_started_with_run_with_powershell_is_found_too(pc):  # noqa: F811
    """Explorer's right-click on the script: Windows' own command line for it has no -File."""
    printer, _ = label_jobs.add_printer("Computer room")
    folder = pc.root.parent / "by hand"           # an apostrophe in its path breaks that verb of Windows' own
    folder.mkdir()
    (folder / "fcc-label-helper.ps1").write_text(BY_HAND, encoding="ascii")
    (folder / "fcc-label-helper.json").write_text(json.dumps({"fcc_url": pc.fcc.url, "token": printer["token"], **OLD_SETTINGS}), encoding="utf-8")
    old = subprocess.Popen([POWERSHELL, "-Command", "if((Get-ExecutionPolicy ) -ne 'AllSigned') { Set-ExecutionPolicy -Scope Process Bypass }; "
                            f"& '{folder / 'fcc-label-helper.ps1'}' # {pc.root}"], env=pc.env)
    pc.by_hand.append(old)
    time.sleep(1.5)
    code, said = pc.set_up(printer)
    assert code == 0 and pc.asked() == [] and _ended(old), said
    assert f"Ended the helper in {folder}. You can delete that folder." in said
    assert {k: pc.settings()[k] for k in OLD_SETTINGS} == OLD_SETTINGS


def test_a_helper_it_cant_find_is_named_before_a_second_one_starts(pc):  # noqa: F811
    """One typed into an open PowerShell window has nothing of it in that window's command line, and Windows keeps
    the command line of one in an administrator's window to itself. The new helper waited 20 seconds for it and
    asked, in a box, whether to end it, which nothing could."""
    printer, _ = label_jobs.add_printer("Computer room")
    h = K.CreateMutexW(None, True, _signal(pc.root))
    try:
        code, said = pc.set_up(printer)
    finally:
        K.ReleaseMutex(h), K.CloseHandle(h)
    assert code == 1 and said.strip().splitlines()[-1] == (
        "The helper is set up, but another one still runs in a PowerShell window, and the set-up can't find it. Close that window (its title "
        "is FCC label helper), then open the Start menu, type FCC label helper and press Enter.")
    assert pc.asked() == [] and pc.running() == {} and pc.settings()["token"] == _row()["token"]


def test_an_update_that_goes_back_waits_for_the_files_it_puts_back(pc):  # noqa: F811
    """One file is held, so the others go back, and a scanner is reading one of those: it stayed the newer one, and
    a helper of two halves has nothing to say when it can't start."""
    _installed(pc)
    before = _files(pc)
    _newer(pc)
    _shorter(pc.fcc.served / "fcc-label-setup.ps1", swapS=4)
    first, last = pc.folder / PROGRAM[0], pc.folder / PROGRAM[-1]
    scans = []

    def scan():                                   # the first file, from its newer one's arrival until past the going back
        _until(lambda: first.read_bytes() != before[PROGRAM[0]], 60)
        with held(first):
            scans.append(time.monotonic())
            time.sleep(6)

    t = threading.Thread(target=scan, daemon=True)
    with held(last):
        t.start()
        code, _ = pc.script(pc.folder / "fcc-label-setup.ps1", "-Update")
    t.join(30)
    assert code == 1 and scans and _files(pc) == before
    assert len(pc.running()) == 1


def _as_before(pc):  # noqa: F811
    """The installed helper as the one of 2026-12-24 left it: three files, and a Start menu entry that starts conhost."""
    entry = pc.root / "Start menu" / "FCC label helper.lnk"
    (pc.folder / "FCC label helper.cmd").unlink()
    _make_link(pc, entry, pc.folder)
    setup = pc.folder / "fcc-label-setup.ps1"
    text = setup.read_bytes()
    assert text.count(b", 'FCC label helper.cmd')") == 1
    setup.write_bytes(text.replace(b", 'FCC label helper.cmd')", b")"))
    assert _opens(pc, entry).lower().endswith(r"\system32\conhost.exe")
    return entry


def test_an_older_helpers_start_menu_entry_is_mended_by_its_first_update(pc):  # noqa: F811
    """Windows gave the entry's name to every conhost on the PC. The older set-up knows nothing of the fourth file:
    the newer one, which it fetches and runs, brings it and the entry that opens it."""
    _installed(pc)
    entry = _as_before(pc)
    code, _ = pc.script(pc.folder / "fcc-label-setup.ps1", "-Update")
    assert code == 0 and len(pc.running()) == 1
    assert _opens(pc, entry) == str(pc.folder / "FCC label helper.cmd") and all(n in os.listdir(pc.folder) for n in PROGRAM)


def test_a_set_up_kept_from_a_file_leaves_an_entry_that_opens(pc):  # noqa: F811
    """Its older files stay for now, and the fourth isn't among them: an entry that opened it would open nothing."""
    printer = _installed(pc)
    entry = _as_before(pc)
    _shorter(pc.fcc.served / "fcc-label-setup.ps1", swapS=1)
    with held(pc.folder / "fcc-label-setup.ps1"):
        code, said = pc.set_up(printer)
    assert code == 0 and "Another program is using fcc-label-setup.ps1, so the helper's older files stay for now" in said
    assert "FCC label helper.cmd" not in os.listdir(pc.folder) and _opens(pc, entry).lower().endswith(r"\system32\conhost.exe")
    code, said = pc.set_up(printer)
    assert code == 0 and _opens(pc, entry) == str(pc.folder / "FCC label helper.cmd"), said


def test_settings_windows_wont_let_it_write_leave_no_token_behind(pc):  # noqa: F811
    """Another program holds the settings: they stay the old ones, whole, and the new ones aren't left beside them
    in a file nothing takes away."""
    printer = _installed(pc)
    before = pc.settings()
    _shorter(pc.fcc.served / "fcc-label-setup.ps1", swapS=1)
    with held(pc.folder / "fcc-label-helper.json"):
        code, said = pc.set_up(printer)
    assert code == 1 and "FCC gave this PC the label printer, but Windows didn't let the set-up write the helper's settings" in said
    assert "Run this again in a few minutes." in said and pc.settings() == before
    assert not [n for n in os.listdir(pc.folder) if n.endswith((".new", ".old"))]
    code, said = pc.set_up(printer)
    assert code == 0 and pc.settings()["token"] == _row()["token"], said


def test_a_helper_whose_settings_were_damaged_while_it_ran_is_replaced(pc):  # noqa: F811
    """The set-up said Done while that very process ran on, with a token FCC no longer took."""
    printer = _installed(pc)
    ran = pc.running()
    (pc.folder / "fcc-label-helper.json").write_text("{", encoding="utf-8")
    code, said = pc.set_up(printer)
    assert code == 0 and pc.asked() == [], "its own folder's helper: nothing to ask"
    assert len(pc.running()) == 1 and pc.running().keys() != ran.keys()

    def said_since():      # by the helper that runs now: the one before may ask once more, and be refused, as it goes
        log = pc.log()
        return log[max(i for i, l in enumerate(log) if l.startswith("Started. ")) + 1:]

    _until(said_since)
    assert not [l for l in said_since() if "doesn't know this helper" in l]


def test_the_helper_that_starts_at_log_in_counts_too(pc):  # noqa: F811
    """It isn't running just now, and prints for another FCC. The set-up wrote its own shortcut over the one that
    started it, and said nothing: from the next log-in on, that FCC's labels waited."""
    printer, _ = label_jobs.add_printer("Computer room")
    old = pc.root / "by hand"
    old.mkdir()
    (old / "fcc-label-helper.json").write_text(json.dumps({"fcc_url": "http://127.0.0.1:9", "token": "x" * 24, **OLD_SETTINGS}), encoding="utf-8")
    (pc.root / "Startup").mkdir()
    link = pc.root / "Startup" / "FCC label helper.lnk"
    _make_link(pc, link, old)
    before = link.read_bytes()
    code, said = pc.set_up(printer)
    assert code == 1 and "Nothing was changed." in said and link.read_bytes() == before
    assert pc.asked()[0].startswith("Switch this PC to this FCC?\nThe label helper on this PC prints labels for the FCC at http://127.0.0.1:9.")
    code, said = pc.set_up(printer, "Switch it")
    assert code == 0 and f"The helper in {old} no longer starts when you log in. You can delete that folder." in said
    assert os.listdir(pc.root / "Startup") == ["FCC label helper.lnk"] and link.read_bytes() != before


def _make_link(pc, path, folder):  # noqa: F811
    """A shortcut as the older helper's start-at-login.ps1 made it: to the .cmd in `folder`."""
    script = ("$c = Get-Content -Raw -LiteralPath $env:FCC_TEST_CS; Add-Type -TypeDefinition $c -ReferencedAssemblies System.Windows.Forms, "
              "System.Drawing; [FccTray]::Link($env:FCC_TEST_LINK, $env:FCC_TEST_FOLDER, $false)")
    r = subprocess.run([POWERSHELL, "-NoProfile", "-Command", script], capture_output=True, text=True, timeout=60, env={
        **pc.env, "FCC_TEST_CS": os.path.join(SOURCE, "fcc-label-tray.cs"), "FCC_TEST_LINK": str(path), "FCC_TEST_FOLDER": str(folder)})
    assert r.returncode == 0 and path.exists(), r.stderr


def test_another_label_printers_older_helper_is_asked_about_by_name(pc):  # noqa: F811
    """Older settings don't say which label printer they are for, so nothing was asked, and its helper was ended.
    FCC says whose the token is; and once it is gone, FCC knows no PC prints for that printer."""
    office, _ = label_jobs.add_printer("Office")
    shed, _ = label_jobs.add_printer("Shed")
    old = _by_hand(pc, fcc_url=pc.fcc.url, token=office["token"], **OLD_SETTINGS)
    (old.folder / "get.ps1").write_text("# FCC's own folder of the helper's files", encoding="ascii")
    _until(lambda: len(pc.running()) == 1)
    code, said = pc.set_up(shed)
    assert code == 1 and old.poll() is None and "Nothing was changed." in said
    assert pc.asked() == ["Set this PC up for another label printer?\nThe label helper on this PC prints for the Office printer in FCC. "
                          "From now on it would print for the one you picked in FCC instead. If it is printing now, wait until it's done.\n"
                          "Set it up / Leave it as it is"]
    row = _name_of(office["id"])
    assert row["token"] == office["token"] and row["seen_at"] is None, "asked whose it is, FCC doesn't take the set-up for its helper"
    code, said = pc.set_up(shed, "Set it up")
    assert code == 0 and _ended(old), said
    row = _name_of(office["id"])
    assert (row["pc"], row["waits"]) == ("", "removed") and row["token"] != office["token"]
    assert pc.settings()["label_printer"] == shed["id"]
    assert f"Ended the helper in {old.folder}." in said and "You can delete that folder" not in said, "never FCC's own copy of the files"


def test_a_helper_this_fcc_refuses_is_no_question(pc):  # noqa: F811
    """Its label printer is set up on another PC now, so "The label helper on this PC prints for the Office
    printer in FCC" was false. It goes, and that printer stays with the PC that has it."""
    office, _ = label_jobs.add_printer("Office")
    shed, _ = label_jobs.add_printer("Shed")
    old = _by_hand(pc, fcc_url=pc.fcc.url, token=office["token"], label_printer=office["id"], label_printer_name="Office", **OLD_SETTINGS)
    label_jobs.claim(office["id"], "OTHER-PC")
    _until(lambda: len(pc.running()) == 1)
    code, said = pc.set_up(shed)
    assert code == 0 and pc.asked() == [] and _ended(old), said
    assert _name_of(office["id"])["pc"] == "OTHER-PC" and pc.settings()["label_printer"] == shed["id"]


def test_two_label_printers_helpers_leave_each_other_alone(pc):  # noqa: F811
    """What must stay: a copy by hand that names another USB device, its log-in start included."""
    printer, _ = label_jobs.add_printer("Computer room")
    first = _by_hand(pc, "first", fcc_url=pc.fcc.url, token=printer["token"], send="commands", usb_device="A1")
    other = _by_hand(pc, "another printer", fcc_url="http://127.0.0.1:9", token="x" * 24, send="commands", usb_device="B2")
    (pc.root / "Startup").mkdir()
    _make_link(pc, pc.root / "Startup" / "FCC label helper.lnk", other.folder)
    _until(lambda: len(pc.running()) == 2)
    code, said = pc.set_up(printer)
    assert code == 0 and pc.asked() == [], said
    assert _ended(first) and other.poll() is None
    assert sorted(os.listdir(pc.root / "Startup")) == ["FCC label helper (another printer).lnk", "FCC label helper.lnk"], \
        "the other one still starts at log-in, by a shortcut of its own"


def test_a_set_up_cut_short_while_it_waits_leaves_a_helper_for_the_next_log_in(pc):  # noqa: F811
    """It waits for the older helper's print to end, and the power goes, or the person closes its window. The
    new helper, its settings and its start at log-in are there by then (they came after the older one's end)."""
    printer, _ = label_jobs.add_printer("Computer room")
    old = _by_hand(pc, fcc_url=pc.fcc.url, token=printer["token"], **OLD_SETTINGS)
    (pc.root / "Startup").mkdir()
    link = pc.root / "Startup" / "FCC label helper.lnk"
    _make_link(pc, link, old.folder)
    _until(lambda: len(pc.running()) == 1)
    name = f"Local\\FccLabelHelper-pid-{old.pid}"       # stands for its icon: it hears the Quit, and prints on
    asked, busy = K.CreateEventW(None, False, False, name + "-quit"), K.CreateEventW(None, True, True, name + "-busy")
    p = subprocess.Popen([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(pc.fcc.served / "fcc-label-setup.ps1"),
                          "-Fcc", pc.fcc.url, "-Printer", printer["id"]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         encoding="utf-8", errors="replace", env=pc.env, cwd=str(pc.root))
    late = threading.Timer(90, p.kill)
    late.start()
    try:
        waits = next((l for l in p.stdout if "printing" in l), "")
        assert waits.strip() == "The helper that runs now is printing: this goes on once it is done."
        assert str(pc.folder).encode("utf-16-le") in link.read_bytes(), "at the next log-in the new one starts"
        assert pc.settings()["token"] == _row()["token"] and set(PROGRAM) <= set(os.listdir(pc.folder))
        assert old.poll() is None
    finally:
        old.kill()
        rest = p.stdout.read()
        late.cancel()
        K.CloseHandle(asked), K.CloseHandle(busy)
    assert p.wait(30) == 0 and "Done: its window is open" in rest, rest
    assert os.listdir(pc.root / "Startup") == [link.name] and len(pc.running()) == 1


def test_a_helper_started_again_while_a_set_up_ends_it_is_asked_again(pc):  # noqa: F811
    """A person's second start takes the set-up's Quit back. It was asked once, and ended by force 20 seconds
    later, whatever it had begun by then."""
    printer, _ = label_jobs.add_printer("Computer room")
    old = _by_hand(pc, fcc_url=pc.fcc.url, token=printer["token"], **OLD_SETTINGS)
    _until(lambda: len(pc.running()) == 1)
    asked = K.CreateEventW(None, False, False, f"Local\\FccLabelHelper-pid-{old.pid}-quit")
    done = []
    t = threading.Thread(target=lambda: done.append(pc.set_up(printer)), daemon=True)
    t.start()
    try:
        assert K.WaitForSingleObject(asked, 60000) == 0
        assert K.WaitForSingleObject(asked, 8000) == 0, "asked again"
    finally:
        old.kill()
        t.join(120)
        K.CloseHandle(asked)
    assert done[0][0] == 0, done


# --- a set-up that can't go on, or finds another -------------------------------------------------------------

def test_a_second_set_up_says_the_first_one_is_open(pc):  # noqa: F811
    """The Remove question was open behind another window: the pasted line printed nothing at all."""
    label_jobs.add_printer("Computer room")
    h = K.CreateMutexW(None, True, _signal(pc.root, "set-up"))
    try:
        _, said = pc.ps("-Command", f"[Console]::OutputEncoding = [Text.Encoding]::UTF8; irm {pc.fcc.url}/label-helper/computer-room | iex")
    finally:
        K.CloseHandle(h)
    assert said.strip() == ("Another set-up of the label helper is open on this PC. Answer its question first, then run this again. Nothing "
                            "was changed.")
    assert not pc.folder.exists()


def test_a_claim_whose_answer_is_lost_is_asked_again(pc, monkeypatch):  # noqa: F811
    """FCC had taken the claim, and the running helper's token no longer worked: "nothing was changed"."""
    printer = _installed(pc)
    real, calls = label_jobs.claim, []

    def lost(*a, times=1):
        got = real(*a)
        calls.append(a)
        if len(calls) <= lost.times:
            raise RuntimeError("its answer never got there")
        return got

    lost.times = 1
    monkeypatch.setattr(label_jobs, "claim", lost)
    code, said = pc.set_up(printer)
    assert code == 0 and len(calls) == 2, said
    assert pc.settings()["token"] == _row()["token"]
    lost.times = 99
    code, said = pc.set_up(printer)
    assert code == 1 and said.strip().splitlines()[-1] == (
        f"FCC didn't answer at {pc.fcc.url}, so the set-up can't tell whether FCC gave this PC the label printer. Run this again once FCC "
        f"answers.")


def test_the_line_works_in_32_bit_powershell_too(pc):  # noqa: F811
    """The Start menu lists Windows PowerShell (x86) beside the right one: the printer was claimed, the helper
    that ran was ended, and then Windows couldn't find what starts the new one."""
    x86 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), r"SysWOW64\WindowsPowerShell\v1.0\powershell.exe")
    if not os.path.exists(x86):
        pytest.skip("no 32-bit Windows PowerShell here")
    printer, _ = label_jobs.add_printer("Computer room")
    ran = {}
    for how in (["-Command", f"[Console]::OutputEncoding = [Text.Encoding]::UTF8; irm {pc.fcc.url}/label-helper/computer-room | iex"],
                ["-ExecutionPolicy", "Bypass", "-File", str(pc.fcc.served / "fcc-label-setup.ps1"), "-Fcc", pc.fcc.url, "-Printer", printer["id"]]):
        r = subprocess.run([x86, "-NoProfile", *how], capture_output=True, text=True, encoding="utf-8", errors="replace", env=pc.env,
                           cwd=str(pc.root), timeout=150)
        assert "Done: its window is open" in r.stdout, r.stdout + r.stderr
        _until(lambda: _row()["seen_at"])
        assert len(pc.running()) == 1 and pc.running().keys() != ran.keys()
        ran = pc.running()


def test_remove_says_what_is_lost_by_what_fcc_says(pc):  # noqa: F811
    """On a PC the label printer left, it said that labels would wait until a PC was set up again."""
    printer = _installed(pc)
    setup = pc.folder / "fcc-label-setup.ps1"
    label_jobs.claim(printer["id"], "DEN-PC", True)
    code, _ = pc.script(setup, "-Remove")
    assert code == 0 and pc.asked() == [
        "Remove the label helper from this PC?\nThe Computer room printer is set up on DEN-PC now, so this helper no longer prints for it. "
        "Taking it off this PC loses nothing.\nRemove it / Keep it"]
    now = pc.settings()
    (pc.folder / "fcc-label-helper.json").write_text(json.dumps({**now, "fcc_url": "http://127.0.0.1:9"}), encoding="utf-8")
    (pc.folder / "fcc-label-helper.json.new").write_text("half written, as a power cut leaves it", encoding="ascii")
    code, _ = pc.script(setup, "-Remove", answers=["Remove it"])
    assert code == 0 and not pc.folder.exists(), "it comes off with FCC away too, and whole"
    assert pc.asked()[1:] == [
        "Remove the label helper from this PC?\nFCC isn't answering now, so the set-up can't tell whether it still sends this PC labels. If it "
        "does, labels you print for the Computer room printer wait in FCC until a PC is set up for it again, from FCC's Settings, Label "
        "Printers.\nRemove it / Keep it",
        "The label helper is off this PC\nYou can set it up again from FCC's Settings, Label Printers. FCC didn't answer, so its Settings may "
        "still show this PC: press Set up its PC\u2026 there when you need it.\nOK"]


# --- the helper as it starts, runs and stops ---------------------------------------------------------------------

def _start(place, folder=None, *more):  # noqa: F811
    return subprocess.Popen([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str((folder or place.folder) / "fcc-label-helper.ps1"),
                             "-Tray", *more], env=place.env)


@pytest.mark.parametrize("state", ["cut short", "zeros"])
def test_a_helper_that_cant_read_its_settings_says_so(alone, state):  # noqa: F811
    """A power cut, or a comma missing: no box, no icon, no line in the log its README sends a person to."""
    file = alone.folder / "fcc-label-helper.json"
    file.write_bytes(file.read_bytes()[:40] if state == "cut short" else b"\0" * 180)
    assert _start(alone).wait(40) == 2
    title, words, _ = alone.asked()[0].split("\n")
    assert title == "The label helper can't start" and words.startswith(f"Its settings can't be read ({file}): ")
    assert words.endswith("Put that file right, or set this PC up again from FCC's Settings, Label Printers.")
    assert [l for l in alone.log() if l.startswith("! ") and "Its settings can't be read" in l]


def test_a_check_by_hand_changes_nothing_in_fcc(alone):  # noqa: F811
    """Before the helper is ever started: the check looks, and isn't the helper that runs."""
    r = subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(alone.folder / "fcc-label-helper.ps1"), "-Check"],
                       env=alone.env, capture_output=True, encoding="utf-8", errors="replace", timeout=90)
    assert r.returncode == 0 and "FCC knows this helper as the label printer 'Computer room'" in r.stdout, r.stdout + r.stderr
    assert [(path, body.get("look")) for path, body in alone.heard] == [("/api/label_jobs/hello", True)]


def test_settings_another_program_holds_are_waited_for(alone):  # noqa: F811
    with held(alone.folder / "fcc-label-helper.json", share=0) as lock:
        p = _start(alone)
        threading.Timer(5, lock.let_go).start()
        _until(lambda: alone.heard, 30)
    assert p.poll() is None and alone.asked() == []


def test_whatever_stops_it_before_its_icon_shows_is_said(alone):  # noqa: F811
    """Its console is hidden, so an error nobody expected ended it without a word."""
    helper = alone.folder / "fcc-label-helper.ps1"
    helper.write_bytes(helper.read_bytes().replace(b"if ($Tray) { Enter-OnlyHelper }", b"if ($Tray) { Enter-OnlyHelper }\r\n[Newer]::Hello()"))
    assert _start(alone).wait(40) == 5
    title, words, _ = alone.asked()[0].split("\n")
    assert title == "The label helper can't start" and "[Newer]" in words
    assert words.endswith("Set this PC up again from FCC's Settings, Label Printers. helper.log, in its folder, has this too.")
    assert [l for l in alone.log() if l.startswith("! ") and "[Newer]" in l]


@pytest.mark.parametrize("send", ["commands", "driver"])
def test_a_helper_while_windows_print_service_is_down(alone, send):  # noqa: F811
    """The person's own settings name the printer beside its own commands, which need no print service: it couldn't
    start, and said to set the PC up again. One that prints through Windows waits for it, then says what is wrong."""
    helper = alone.folder / "fcc-label-helper.ps1"
    _shorter(helper, spoolerS=1)
    opens = b"New-Object System.Printing.LocalPrintServer"
    assert opens in helper.read_bytes()
    helper.write_bytes(helper.read_bytes().replace(opens, b"$(throw (New-Object Exception 'The RPC server is unavailable.'))"))
    file = alone.folder / "fcc-label-helper.json"
    file.write_text(json.dumps({**json.loads(file.read_text(encoding="utf-8")), "send": send, "printer": "Label printer"}), encoding="utf-8")
    p = _start(alone)
    try:
        if send == "commands":
            _until(lambda: alone.heard or p.poll() is not None, 40)
            assert p.poll() is None and alone.asked() == []
        else:
            assert p.wait(60) == 2 and alone.asked() == [
                "The label helper can't start\nWindows' print service (Print Spooler) isn't answering, and this helper prints through it. "
                "Restart this PC, then start the helper again.\nOK"]
    finally:
        p.kill()


def test_it_asks_often_enough_to_be_said_to_be_running(tmp_path):
    """FCC says that a helper it hasn't heard for half a minute may not be running: with 45 seconds between two asks,
    a helper that ran read so for part of every round."""
    (tmp_path / "every.ps1").write_text(r"""param([string]$Helper)
$ast = [System.Management.Automation.Language.Parser]::ParseFile($Helper, [ref]$null, [ref]$null)
$line = @($ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.AssignmentStatementAst] -and $n.Left.Extent.Text -eq '$every' }, $true))[0].Extent.Text
$got = foreach ($s in 1, 5, 45, $null) { $cfg = [pscustomobject]@{ ask_every_seconds = $s }; . ([scriptblock]::Create($line)); $every }
$got -join ' '
""", encoding="ascii")
    r = subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(tmp_path / "every.ps1"), "-Helper", HELPER],
                       capture_output=True, text=True, timeout=60)
    assert r.stdout.split() == ["2", "5", "20", "5"], r.stdout + r.stderr


def test_two_starts_at_once_leave_one_helper_and_ask_nothing(alone):  # noqa: F811
    """The first has its name before it can answer: the second said it may be stuck."""
    both = [_start(alone), _start(alone, None, "-Show")]
    _until(lambda: any(p.poll() is not None for p in both), 40)
    _until(lambda: alone.heard)
    assert sorted(str(p.poll()) for p in both) == ["0", "None"] and alone.asked() == []
    assert _described(alone)["window"] == "open", "whichever runs shows the window that was asked for"


def test_started_again_while_it_stops_it_runs_on(alone):  # noqa: F811
    """The second start reached the first, left, and a moment later the first was gone too."""
    class Slow(list):
        def append(self, x):
            super().append(x)
            time.sleep(8)                   # FCC takes its time: the helper can't stop before it answers
    alone.heard = Slow()
    first = _start(alone)
    _until(lambda: alone.heard)
    _tell(alone, "-quit", pid=first.pid)
    second = _start(alone, None, "-Show")
    assert second.wait(40) == 0 and alone.asked() == []
    time.sleep(10)
    assert first.poll() is None, "a person who starts it wants it to run"
    assert [l for l in alone.log() if not l.startswith(". ")][-1] != "Stopped."


def test_end_it_and_start_again_ends_the_one_in_a_powershell_window(alone):  # noqa: F811
    """The question names that very helper, and the answer couldn't find it: "Restart the PC", while it ran."""
    alone.by_hand = []
    _shorter(alone.folder / "fcc-label-helper.ps1", otherS=3)
    hold = ("$n = 'Local\\FccLabelHelper-'; $sha = [Security.Cryptography.SHA1]::Create(); "
            "$id = ('commands||' + '|' + $env:FCC_LABEL_HELPER_ROOT).ToLowerInvariant(); "
            "$n += -join ($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($id)) | ForEach-Object { $_.ToString('x2') }); "
            "$m = New-Object Threading.Mutex($true, $n); Set-Content -Path (Join-Path $PSScriptRoot 'held.txt') -Value $PID; "
            "Start-Sleep -Seconds 150\r\n")
    old = _by_hand(alone, inside=True, script=hold, fcc_url=alone_url(alone), token="t", send="commands")
    another = _by_hand(alone, "another printer", fcc_url=alone_url(alone), token="t", send="commands", usb_device="B2")
    try:
        _until(lambda: (old.folder / "held.txt").exists())
        alone.env["FCC_LABEL_HELPER_ANSWERS"] = "End it and start again"
        assert _start(alone, None, "-Show").wait(60) == 3
        _until(lambda: alone.heard, 40)
        assert _ended(old) and another.poll() is None
        assert len(alone.asked()) == 1, "nothing more to say"
    finally:
        for p in alone.by_hand:
            p.kill()


def test_a_copy_in_a_folder_with_brackets_finds_its_settings(alone):  # noqa: F811
    folder = alone.root / "label helper [office]"
    shutil.copytree(alone.folder, folder)
    p = _start(alone, folder)
    _until(lambda: alone.heard)
    assert p.poll() is None and alone.asked() == []


# --- its icon and its window ------------------------------------------------------------------------------------------

LOOK = r"""
param([string]$Source, [string]$A, [string]$B, [string]$C)
$ErrorActionPreference = 'Stop'
Add-Type -Path (Join-Path $Source 'fcc-label-tray.cs') -ReferencedAssemblies System.Windows.Forms, System.Drawing
$out = [ordered]@{}
$startup = Split-Path -Parent ([FccTray]::StartUpLink)
function Get-Starts { $f = (New-Object -ComObject Shell.Application).NameSpace($startup); if (-not $f) { return @() }
  @($f.Items() | Sort-Object Name | ForEach-Object { '{0} > {1}' -f (Split-Path -Leaf $_.Path), (Split-Path -Leaf $_.GetLink.WorkingDirectory) }) }
[FccTray]::StartAtLogIn($A, $true); $out.first = @(Get-Starts)
$signal = [FccTray]::SignalFor('commands', 'B2', '')
[FccTray]::Start($B, 'http://fcc.example:8000', $signal, $true)
[void][FccTray]::ShowOther($signal, 5000)
$out.second = ([FccTray]::Describe() -split "`n") -match '^start='
[FccTray]::SetStart($true); $out.both = @(Get-Starts); [FccTray]::SetStart($false); $out.off = @(Get-Starts)
[FccTray]::SetStart($true); [FccTray]::StartAtLogIn($C, $true); $out.namesakes = @([FccTray]::StartUpFolders())
[FccTray]::SetStart($false); $out.one_left = @([FccTray]::StartUpFolders()); $out.still_on = [FccTray]::StartsAtLogIn($C)
[FccTray]::StartAtLogIn($C, $true); $out.again = @([FccTray]::StartUpFolders()); [FccTray]::StartAtLogIn($C, $false); $out.neither = @(Get-Starts)
[FccTray]::Say('Printed 1 label: #108.', $false); $out.today = @(([FccTray]::Describe() -split "`n") -match '^line=')
$lines = [FccTray].GetField('lines', [Reflection.BindingFlags]'NonPublic, Static').GetValue($null)
foreach ($l in $lines) { $l.At = $l.At.AddDays(-1) }
$drawn = [HelperWindow].GetField('day', [Reflection.BindingFlags]'NonPublic, Instance')
$window = [FccTray].GetField('window', [Reflection.BindingFlags]'NonPublic, Static').GetValue($null)
if ($drawn) { $drawn.SetValue($window, $drawn.GetValue($window).AddDays(-1)) }      # as it was drawn yesterday
[FccTray]::CloseWindow(); [void][FccTray]::ShowOther($signal, 5000)
$out.tomorrow = @(([FccTray]::Describe() -split "`n") -match '^line=')
[FccTray]::Busy($true); [FccTray]::Stand('print', 'Printing', 'Label 2 of 12: #108 and #57')
[Question]::Script("Quit when it's done"); [FccTray]::AskQuit()
$out.stopping = ([FccTray]::Describe() -split "`n") -match '^detail='
[FccTray]::Stop()
[IO.File]::WriteAllText((Join-Path $B 'out.json'), ($out | ConvertTo-Json -Depth 5 -Compress))
"""


@pytest.fixture(scope="module")
def look(tmp_path_factory):
    from test_label_tray_70e import _a_persons_folder
    root = _a_persons_folder(tmp_path_factory.mktemp("look"))
    a, b, c = root / "printer one", root / "printer two", root / "elsewhere" / "printer two"
    a.mkdir(), b.mkdir(), c.mkdir(parents=True)
    (root / "look.ps1").write_text(LOOK, encoding="ascii")
    r = subprocess.run([POWERSHELL, "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(root / "look.ps1"), "-Source", SOURCE,
                        "-A", str(a), "-B", str(b), "-C", str(c)], capture_output=True, text=True, timeout=90, encoding="utf-8", errors="replace",
                       env={**os.environ, "FCC_LABEL_HELPER_UNSEEN": "1", "FCC_LABEL_HELPER_ROOT": str(root)})
    assert r.returncode == 0 and not r.stderr.strip(), r.stderr
    return {**json.loads((b / "out.json").read_text(encoding="utf-8")), "folders": [str(f) for f in (a, b, c)]}


def test_each_copys_start_at_log_in_is_its_own(look):
    """Two label printers on one PC have a copy each, as the README says: one shortcut stood for both, so one
    helper started at log-in while both windows showed it on."""
    assert look["first"] == ["FCC label helper (printer one).lnk > printer one"]
    assert look["second"] in ("start=off", ["start=off"])
    assert look["both"] == ["FCC label helper (printer one).lnk > printer one", "FCC label helper (printer two).lnk > printer two"]
    assert look["off"] == look["first"], "off there leaves the other one's alone"


def test_two_copies_in_folders_of_one_name_have_a_start_each(look):
    """"Copy this folder ... one copy for each label printer": each is then called label_helper, somewhere else."""
    a, b, c = look["folders"]
    assert sorted(look["namesakes"]) == sorted([a, b, c])
    assert sorted(look["one_left"]) == sorted([a, c]) and look["still_on"] is True
    assert sorted(look["again"]) == sorted([a, c]), "on again is on, not twice"
    assert look["neither"] == look["first"]


def test_a_later_day_gets_its_own_heading(look):
    at = lambda lines: [re.sub(r"^line=\d+:\d\d\s?\S*\s+", "", l) for l in lines]      # noqa: E731
    assert at(look["today"]) == ["Printed 1 label: #108."]
    assert at(look["tomorrow"]) == ["line=Yesterday", "Printed 1 label: #108."]


def test_quit_when_its_done_says_what_is_waited_for(look):
    """At the 2nd of 12 labels it said it would stop after that label, and ten more came out."""
    assert look["stopping"] in ("detail=It stops once the labels it is printing are done.",
                                ["detail=It stops once the labels it is printing are done."])


# --- the label printer ---------------------------------------------------------------------------------------------------

def _harness(tmp_path, text, rows):
    (tmp_path / "harness.ps1").write_text(text, encoding="utf-8-sig")
    (tmp_path / "scenarios.json").write_text(json.dumps(rows), encoding="utf-8")
    p = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(tmp_path / "harness.ps1"),
                        "-Helper", HELPER, "-Scenarios", str(tmp_path / "scenarios.json")], capture_output=True, timeout=300)
    got = [json.loads(l) for l in p.stdout.decode("utf-8", "replace").splitlines() if l.strip().startswith("{")]
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")
    return {g["name"]: g for g in got}


def test_a_helper_fcc_refuses_leaves_the_label_printer_alone(tmp_path):
    """The helper that took its place may print on that printer: the refused one went on initializing it, every
    5 seconds, before it asked FCC anything."""
    text = HARNESS.replace("  if ($path -like '*/next') {", "  if ($path -like '*/next' -or $path -like '*/hello') {")
    assert text != HARNESS
    refuse = {"refuse": "bad_token", "msg": "The Computer room printer is set up on DEN-PC now, so this helper no longer prints for it."}
    row = _printer("refused", "round", [], [], rounds=5, fcc_next=[
        refuse, refuse, {"down": True}, refuse, {"raw": '{"success":true,"waiting":0}'}, {"raw": '{"success":true,"job":null}'}])
    got = _harness(tmp_path, text, [row])["refused"]
    # An FCC that doesn't answer meanwhile (it restarts) settles nothing: the refusal stands until FCC takes its token.
    assert [r.get("error") for r in got["rounds"]] == [refuse["msg"]] * 2 + ["FCC didn't answer at http://fcc.test (no answer)", refuse["msg"], None]
    order = [re.sub(r"^write 105 .*", "write", e) for e in got["log"] if e.startswith(("write", "fcc"))]
    assert order == ["write", "fcc next"] + ["fcc hello"] * 4 + ["write", "fcc next"]
    assert len(_writes(got)) == 2


def test_a_helper_asks_fcc_before_it_first_reaches_for_the_printer(alone):  # noqa: F811
    """Left to start at log-in after another took its place, it looked for the label printer first."""
    alone.answer = (403, {"success": False, "error": "bad_token", "msg": "The Computer room printer was set up again."})
    p = _start(alone)
    try:
        _until(lambda: len(alone.heard) >= 2)
    finally:
        p.kill()
    assert {(path, body["printer_says"]) for path, body in alone.heard} == {("/api/label_jobs/hello", "")}


USB = r"""
param([string]$Helper, [string]$Key, [string]$Out)
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition 'public static class FccUsbPrint { public static string[] Now = new string[0]; public static string[] Paths() { return Now; } }'
$ast = [System.Management.Automation.Language.Parser]::ParseFile($Helper, [ref]$null, [ref]$null)
foreach ($f in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)) {
  if ('Get-UsbFacts', 'Get-LabelPrinters', 'Get-WindowsQueues', 'Get-QueueBusy', 'Get-WaitingJobs', 'Open-UsbPrinter' -contains $f.Name) { . ([scriptblock]::Create($f.Extent.Text)) }
}
$guid = '#{28d78fad-5a12-11d1-ae5b-0000f803a8c2}'
$usbKey = $Key + '\usb'; $printersKey = $Key + '\printers'
function Add-Usb([string]$id, [string]$name, [int]$port) {
  $k = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey(($usbKey -replace '^HKCU:\\', '') + '\##?#' + $id.ToUpper() + $guid + '\#\Device Parameters')
  if ($name) { $k.SetValue('Port Description', $name) }; $k.SetValue('Base Name', 'USB'); $k.SetValue('Port Number', $port); $k.Close()
}
function Add-Printer([string]$name, [string]$port) {
  $k = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey(($printersKey -replace '^HKCU:\\', '') + '\' + $name); $k.SetValue('Port', $port); $k.Close()
}
Add-Usb 'usb#vid_04f9&pid_20af#1' 'BrotherPT-P710BT' 2
Add-Usb 'usb#vid_04f9&pid_2062#2' 'Brother PT-P750W' 5
Add-Usb 'usb#vid_04f9&pid_0061#3' 'BrotherHL-L2350DW series' 1
Add-Printer 'My label printer' 'USB002'; Add-Printer 'Brother laser' 'USB001'; Add-Printer 'PDF' 'PORTPROMPT:'
$jobs = @{ 'My label printer' = 0; 'Brother laser' = 4; 'PDF' = 0 }
$askedFor = New-Object System.Collections.ArrayList
function Open-WindowsQueue([string]$name) {
  [void]$script:askedFor.Add($name)
  $q = [pscustomobject]@{ name = $name; NumberOfJobs = 0 }
  $q | Add-Member -MemberType ScriptMethod -Name Refresh -Value { }
  $q | Add-Member -MemberType ScriptMethod -Name GetPrintJobInfoCollection -Value { for ($i = 0; $i -lt $script:jobs[$this.name]; $i++) { [pscustomobject]@{ IsCompleted = $false; IsPrinted = $false; IsDeleted = $false; IsDeleting = $false } } }
  return $q
}
$queue = $null; $portQueues = @{}; $send = 'commands'; $usbDevice = ''; $notThere = 'not there'
$label = '\\?\usb#vid_04f9&pid_20af#1' + $guid; $second = '\\?\usb#vid_04f9&pid_2062#2' + $guid; $laser = '\\?\usb#vid_04f9&pid_0061#3' + $guid
$got = [ordered]@{}
function Get-Found { try { return @(Get-LabelPrinters | ForEach-Object { ($_ -split '#')[2] }) } catch { return [string]$_ } }
function Get-Why { try { [void](Open-UsbPrinter); return 'opened' } catch { return [string]$_ } }
[FccUsbPrint]::Now = @($label, $laser); $got.beside_a_laser = @(Get-Found)
$got.idle = [string](Get-QueueBusy); $jobs['My label printer'] = 2; $got.windows_prints = [string](Get-QueueBusy); $got.watched = @($askedFor)
[FccUsbPrint]::Now = @($laser); $got.only_the_laser = @(Get-Found); $got.only_the_laser_says = Get-Why; $got.lasers_jobs = [string](Get-QueueBusy)
[FccUsbPrint]::Now = @($label, $second, $laser); $got.two = Get-Why
$usbDevice = 'PID_2062'; $got.named = @(Get-Found); $usbDevice = 'pid_0061'; $got.named_by_hand = @(Get-Found); $usbDevice = ''
[FccUsbPrint]::Now = @('\\?\usb#vid_04f9&pid_20af#9' + $guid, '\\?\usb#vid_04f9&pid_0099#8' + $guid); $got.never_written_down = @(Get-Found)
[IO.File]::WriteAllText($Out, ($got | ConvertTo-Json -Depth 4 -Compress))
"""


def test_only_a_label_printer_is_the_label_printer_and_windows_goes_first(tmp_path):
    """Any Brother printer on USB counted as one: the helper's commands went to a laser while the label printer was
    off. And set up by the line, it never looked whether Windows was printing on the label printer (P-touch Editor
    is FCC's own way without a helper), so its request went out in the middle of that print. Windows wrote down
    what each USB printer is, and which of its own printers it belongs to: nothing is sent to one to learn it."""
    import winreg
    key = rf"Software\FCC label helper tests\usb {os.getpid()}"
    (tmp_path / "usb.ps1").write_text(USB, encoding="ascii")
    env = {k: v for k, v in os.environ.items() if not k.startswith("FCC_LABEL_HELPER")}      # its printers are the test's own
    try:
        r = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(tmp_path / "usb.ps1"),
                            "-Helper", HELPER, "-Key", "HKCU:\\" + key, "-Out", str(tmp_path / "out.json")],
                           capture_output=True, text=True, timeout=60, env=env, encoding="utf-8", errors="replace")
        assert r.returncode == 0 and not r.stderr.strip(), r.stderr
    finally:
        _drop(winreg, key)
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, os.path.dirname(key))
        except OSError:
            pass      # it still holds another run's
    got = json.loads((tmp_path / "out.json").read_text(encoding="utf-8-sig"))
    assert got["beside_a_laser"] == ["1"] or got["beside_a_laser"] == "1"
    assert (got["idle"], got["windows_prints"]) == ("", "2 print job(s) are waiting in its Windows queue")
    assert got["watched"] in (["My label printer"], "My label printer"), "never another printer's queue"
    assert not got["only_the_laser"] and got["only_the_laser_says"] == "not there" and got["lasers_jobs"] == ""
    assert got["two"].startswith("2 Brother label printers are plugged in")
    assert got["named"] in (["2"], "2") and got["named_by_hand"] in (["3"], "3"), "a person said which"
    assert got["never_written_down"] in (["9"], "9"), "the one FCC's labels are made for is known by its number"


def _drop(winreg, key):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_ALL_ACCESS) as k:
        while winreg.QueryInfoKey(k)[0]:
            _drop(winreg, key + "\\" + winreg.EnumKey(k, 0))
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
