"""Runs a program on a Windows desktop of its own: no window that it, or a program it starts, opens shows on the screen
or takes the keyboard from the person at the PC. (The label helper's tests start the real helper, whose hidden console
took the focus for some seconds each time.) Its output and its exit code are the program's; when this one ends, or is
ended, everything started from it ends with it.

    python tests/own_desktop.py -m pytest tests/test_label_tray_70e.py -p no:cacheprovider -q --offline

Arguments that begin with a dash are Python's own; else the first one names the program. Off Windows it just runs it.

A test run that starts the helper calls `end_with_this()` as well (conftest.py), so its helpers end with it however it was
started. One cut off in the middle never gets to its tests' own clean-up, and left them open ("several FCC Print helpers
sitting in taskmanager", Derek, 2026-12-29)."""
import ctypes
import os
import subprocess
import sys

NAME = "FCC tests"
THERE = "FCC_ON_OWN_DESKTOP"        # set for what runs there: conftest.py then has nothing to say
# The test files that start the real helper, or its set-up.
NEEDED_BY = ("test_label_helper_70b.py", "test_label_printers_settings_70e.py", "test_label_tray_70e.py",
             "test_review_70e_pc.py")
APPS = r"Software\FCC label helper tests"       # where the set-up, under a test, files its entry in Windows' list of apps


def _ok(got):
    if not got:
        raise ctypes.WinError(ctypes.get_last_error())
    return got


def _job(kernel):
    """A Windows job: what is put in it, and all that starts from there, ends with this process, whose handle is its only one."""
    from ctypes import wintypes as w

    class Limits(ctypes.Structure):     # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", w.DWORD),
                    ("least", ctypes.c_size_t), ("most", ctypes.c_size_t), ("active", w.DWORD), ("affinity", ctypes.c_size_t),
                    ("priority", w.DWORD), ("scheduling", w.DWORD), ("io", ctypes.c_uint64 * 6),
                    ("memory", ctypes.c_size_t * 4)]

    kernel.CreateJobObjectW.restype = w.HANDLE
    job = w.HANDLE(_ok(kernel.CreateJobObjectW(None, None)))
    limits = Limits(flags=0x2000)       # ends with its last handle
    _ok(kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)))
    return job


def end_with_this():
    """What this process starts from now on ends with it, however it ends: at its own end, killed, or out of memory."""
    if sys.platform == "win32":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        _ok(kernel.AssignProcessToJobObject(_job(kernel), ctypes.c_void_p(kernel.GetCurrentProcess())))


def forget_cut_off_runs():
    """Takes away the entries of runs cut off in the middle, their helper's folder gone since. (The set-up files one once its
    folder is there, and takes it away before the folder goes: one of a test that runs right now has its folder.)"""
    if sys.platform != "win32":
        return
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPS, 0, winreg.KEY_ALL_ACCESS) as entries:
            for name in [winreg.EnumKey(entries, i) for i in range(winreg.QueryInfoKey(entries)[0])]:
                with winreg.OpenKey(entries, name) as one:
                    folder = winreg.QueryValueEx(one, "InstallLocation")[0]
                if not os.path.isdir(folder):
                    winreg.DeleteKey(entries, name)
    except OSError:
        pass            # there are none, or another run changes them right now


def run(args):
    """Run `args` on that desktop and wait for it: its exit code."""
    if sys.platform != "win32":
        return subprocess.run(args).returncode
    os.environ[THERE] = "1"
    from ctypes import wintypes as w
    user, kernel = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)

    class Startup(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR)] + [
            (n, w.DWORD) for n in ("x", "y", "width", "height", "columns", "rows", "fill", "flags")] + [
            ("show", w.WORD), ("reserved_size", w.WORD), ("reserved_bytes", ctypes.c_void_p),
            ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE)]

    class Started(ctypes.Structure):
        _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("process_id", w.DWORD), ("thread_id", w.DWORD)]

    user.CreateDesktopW.restype = kernel.GetStdHandle.restype = w.HANDLE
    desktop = _ok(user.CreateDesktopW(NAME, None, None, 0, 0x10000000, None))           # GENERIC_ALL
    job = _job(kernel)
    start, started = Startup(cb=ctypes.sizeof(Startup), desktop=f"WinSta0\\{NAME}", flags=0x100), Started()     # USESTDHANDLES
    for n, which in (("stdin", -10), ("stdout", -11), ("stderr", -12)):
        h = kernel.GetStdHandle(which)
        if h:
            kernel.SetHandleInformation(w.HANDLE(h), 1, 1)      # inherited
        setattr(start, n, h)
    line = ctypes.create_unicode_buffer(subprocess.list2cmdline(args))
    _ok(kernel.CreateProcessW(None, line, None, None, True, 0x4, None, None, ctypes.byref(start), ctypes.byref(started)))    # suspended
    _ok(kernel.AssignProcessToJobObject(job, w.HANDLE(started.process)))
    kernel.ResumeThread(w.HANDLE(started.thread))
    code = w.DWORD()
    while kernel.WaitForSingleObject(w.HANDLE(started.process), 500) == 0x102:      # still running; Ctrl+C gets through
        pass
    _ok(kernel.GetExitCodeProcess(w.HANDLE(started.process), ctypes.byref(code)))
    user.CloseDesktop(w.HANDLE(desktop))
    return code.value


if __name__ == "__main__":
    rest = sys.argv[1:]
    sys.exit(run([sys.executable, *rest] if rest[:1] and rest[0].startswith("-") else rest))
