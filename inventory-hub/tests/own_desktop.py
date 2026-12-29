"""Runs a program on a Windows desktop of its own: no window that it, or a program it starts, opens shows on the screen
or takes the keyboard from the person at the PC. (The label helper's tests start the real helper, whose hidden console
took the focus for some seconds each time.) Its output and its exit code are the program's; when this one ends, or is
ended, everything started from it ends with it.

    python tests/own_desktop.py -m pytest tests/test_label_tray_70e.py -p no:cacheprovider -q --offline

Arguments that begin with a dash are Python's own; else the first one names the program. Off Windows it just runs it."""
import ctypes
import os
import subprocess
import sys

NAME = "FCC tests"
THERE = "FCC_ON_OWN_DESKTOP"        # set for what runs there: conftest.py then has nothing to say
# The test files that start the real helper, or its set-up.
NEEDED_BY = ("test_label_helper_70b.py", "test_label_printers_settings_70e.py", "test_label_tray_70e.py",
             "test_review_70e_pc.py")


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

    class Limits(ctypes.Structure):     # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", w.DWORD),
                    ("least", ctypes.c_size_t), ("most", ctypes.c_size_t), ("active", w.DWORD), ("affinity", ctypes.c_size_t),
                    ("priority", w.DWORD), ("scheduling", w.DWORD), ("io", ctypes.c_uint64 * 6),
                    ("memory", ctypes.c_size_t * 4)]

    def ok(got):
        if not got:
            raise ctypes.WinError(ctypes.get_last_error())
        return got

    user.CreateDesktopW.restype = kernel.CreateJobObjectW.restype = kernel.GetStdHandle.restype = w.HANDLE
    desktop = ok(user.CreateDesktopW(NAME, None, None, 0, 0x10000000, None))            # GENERIC_ALL
    job = ok(kernel.CreateJobObjectW(None, None))
    limits = Limits(flags=0x2000)       # ends with its last handle, this process's
    ok(kernel.SetInformationJobObject(w.HANDLE(job), 9, ctypes.byref(limits), ctypes.sizeof(limits)))
    start, started = Startup(cb=ctypes.sizeof(Startup), desktop=f"WinSta0\\{NAME}", flags=0x100), Started()     # USESTDHANDLES
    for n, which in (("stdin", -10), ("stdout", -11), ("stderr", -12)):
        h = kernel.GetStdHandle(which)
        if h:
            kernel.SetHandleInformation(w.HANDLE(h), 1, 1)      # inherited
        setattr(start, n, h)
    line = ctypes.create_unicode_buffer(subprocess.list2cmdline(args))
    ok(kernel.CreateProcessW(None, line, None, None, True, 0x4, None, None, ctypes.byref(start), ctypes.byref(started)))    # suspended
    ok(kernel.AssignProcessToJobObject(w.HANDLE(job), w.HANDLE(started.process)))
    kernel.ResumeThread(w.HANDLE(started.thread))
    code = w.DWORD()
    while kernel.WaitForSingleObject(w.HANDLE(started.process), 500) == 0x102:      # still running; Ctrl+C gets through
        pass
    ok(kernel.GetExitCodeProcess(w.HANDLE(started.process), ctypes.byref(code)))
    user.CloseDesktop(w.HANDLE(desktop))
    return code.value


if __name__ == "__main__":
    rest = sys.argv[1:]
    sys.exit(run([sys.executable, *rest] if rest[:1] and rest[0].startswith("-") else rest))
