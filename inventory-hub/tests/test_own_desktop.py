"""tests/own_desktop.py: a program run on a Windows desktop of its own, so that what it opens never shows on the screen
nor takes the keyboard; and what such a program starts, which ends with it."""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

import own_desktop

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows desktops")
TESTS = Path(__file__).parent
LAUNCHER = str(TESTS / "own_desktop.py")

DESKTOP = '''
import ctypes
u = ctypes.WinDLL("user32"); u.GetThreadDesktop.restype = ctypes.c_void_p
def desktop():
    name = ctypes.create_unicode_buffer(200)
    u.GetUserObjectInformationW(ctypes.c_void_p(u.GetThreadDesktop(ctypes.windll.kernel32.GetCurrentThreadId())), 2, name, 400, None)
    return name.value
'''


def _run(code, *more, **how):
    return subprocess.run([sys.executable, LAUNCHER, "-c", DESKTOP + code, *more], capture_output=True, text=True,
                          encoding="utf-8", timeout=60, **how)


def _alive(pid):
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x100000, False, pid)         # SYNCHRONIZE
    if not h:
        return False
    try:
        return k.WaitForSingleObject(h, 0) == 0x102
    finally:
        k.CloseHandle(h)


def _gone(pid):
    end = time.monotonic() + 10
    while _alive(pid) and time.monotonic() < end:
        time.sleep(0.05)
    return not _alive(pid)


def test_a_program_runs_on_a_desktop_of_its_own():
    here = {}
    exec(DESKTOP, here)
    r = _run('import sys; print(desktop(), "|", sys.argv[1:], "|", sys.stdin.read()); sys.exit(7)',
             'two words', 'a "quoted" one', input="typed")
    assert r.returncode == 7, r.stderr
    assert r.stdout.strip() == """FCC tests | ['two words', 'a "quoted" one'] | typed"""
    assert own_desktop.THERE in os.environ or here["desktop"]() != "FCC tests"


def test_what_a_program_started_is_on_it_too_and_ends_with_it():
    r = _run('''
import subprocess, sys
p = subprocess.Popen([sys.executable, "-c", sys.argv[1]], stdout=subprocess.PIPE, text=True)
print(p.pid, p.stdout.readline())''', DESKTOP + "print(desktop(), flush=True); import time; time.sleep(60)")
    assert r.returncode == 0, r.stderr
    pid, name = r.stdout.split(None, 1)
    assert name.strip() == "FCC tests"
    assert _gone(int(pid)), "a program it started outlived it"


def test_the_files_that_need_it_are_named():
    """A test file that starts PowerShell starts the helper or its set-up, or a script of theirs."""
    starts = {p.name for p in TESTS.glob("test_*.py") if "[POWERSHELL" in p.read_text(encoding="utf-8")} - {Path(__file__).name}
    assert starts <= set(own_desktop.NEEDED_BY), starts - set(own_desktop.NEEDED_BY)
    assert all((TESTS / n).is_file() for n in own_desktop.NEEDED_BY)


@pytest.mark.parametrize("there", [False, True])
def test_a_run_that_starts_the_helper_on_the_persons_desktop_says_how_not_to(there):
    env = {k: v for k, v in os.environ.items() if k != own_desktop.THERE}
    if there:
        env[own_desktop.THERE] = "1"
    r = subprocess.run([sys.executable, "-m", "pytest", "tests/test_label_tray_70e.py", "-p", "no:cacheprovider", "-q", "--offline",
                        "-k", "no_test_has_this_name"], cwd=TESTS.parent, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120)
    said = " ".join((r.stdout + r.stderr).split())
    assert ("Run it through tests/own_desktop.py instead" in said) is not there, said[-600:]


def test_ending_the_launcher_ends_the_program():
    p = subprocess.Popen([sys.executable, LAUNCHER, "-c", "import os, time; print(os.getpid(), flush=True); time.sleep(60)"],
                         stdout=subprocess.PIPE, text=True)
    try:
        pid = int(p.stdout.readline())
        assert _alive(pid)
    finally:
        p.kill()
        p.wait()
        p.stdout.close()
    assert _gone(pid)


STARTS_TWO = '''
import os, subprocess, sys
sys.path.insert(0, sys.argv[1])
import own_desktop
own_desktop.end_with_this()
one = "import subprocess, sys, time; print(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']).pid, flush=True); time.sleep(60)"
p = subprocess.Popen([sys.executable, "-c", one], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
print(p.pid, p.stdout.readline(), flush=True)
exec(sys.argv[2])'''


@pytest.mark.parametrize("end,code", [("os._exit(8)", 8), ("sys.exit(3)", 3), ("1 / 0", 1), ("pass", 0)])
def test_what_a_process_starts_ends_with_it_however_it_ends(end, code):
    """And its own exit code stays: a test run's says whether it passed."""
    r = subprocess.run([sys.executable, "-c", STARTS_TWO, str(TESTS), end], capture_output=True, text=True, timeout=60)
    assert r.returncode == code, r.stderr
    first, second = map(int, r.stdout.split())
    assert _gone(first) and _gone(second), "a program it started, or one of that one's, outlived it"


def _listed(name):
    import winreg
    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{own_desktop.APPS}\{name}").Close()
        return True
    except OSError:
        return False


CUT_OFF = '''
import os, subprocess, sys, time
base, ask = sys.argv[1:]
def helpers():
    return subprocess.run(["powershell", "-NoProfile", "-Command", ask], env={**os.environ, "BASE": base},
                          capture_output=True, text=True).stdout.split()
def until(what, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if what():
            return True
    return False
run = subprocess.Popen([sys.executable, "-m", "pytest", "tests/test_review_70e_pc.py", "-k", "damaged_while_it_ran", "--basetemp", base,
                        "-p", "no:cacheprovider", "-q", "--offline"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
opened = until(helpers, 90)
run.kill()
run.wait()
print("opened", opened, "gone", until(lambda: not helpers(), 15))'''


def test_a_run_cut_off_in_the_middle_leaves_no_helper_open(tmp_path):
    """The person's PC was short of memory, so the run ended on the spot: its tests' own clean-up never ran, and the helper their
    set-up had started stayed open, one more each time ("several FCC Print helpers sitting in taskmanager", Derek, 2026-12-29)."""
    if not shutil.which("powershell"):
        pytest.skip("Windows PowerShell isn't on this machine")
    ask = ("Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | Where-Object { $_.CommandLine -and "
           "$_.CommandLine.Contains($env:BASE) -and $_.CommandLine.Contains('fcc-label-helper.ps1') } | ForEach-Object { $_.ProcessId }")
    r = subprocess.run([sys.executable, LAUNCHER, "-c", CUT_OFF, str(tmp_path / "cut off"), ask], cwd=TESTS.parent, capture_output=True,
                       text=True, timeout=240)
    assert r.stdout.strip() == "opened True gone True", r.stdout + r.stderr
    # What it filed in Windows' list of apps goes as well, at the start of a later run: once its folder is gone, never one
    # whose folder is there, which could be a run's that goes on right now.
    place, = (tmp_path / "cut off").glob("*/J*")
    own_desktop.forget_cut_off_runs()
    assert _listed(place.name)
    end = time.monotonic() + 10
    while (tmp_path / "cut off").exists() and time.monotonic() < end:
        shutil.rmtree(tmp_path / "cut off", ignore_errors=True)
    own_desktop.forget_cut_off_runs()
    assert not _listed(place.name)
