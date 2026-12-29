"""The label helper, as FCC hands it out (Group 70e.2; Derek, 2026-12-24: "I think the whole process
for another user probably needs a pass so it's easy to set up if they want to. Right now it only
works because you took care of it, and it's not really covered as part of the install (and changed
depending on where it's installed too.)").

The helper's files live in label_helper/, inside inventory-hub/, so every install of FCC holds
them. Settings, Label Printers shows one line to paste into PowerShell on the PC a label printer is
plugged into; the line fetches set_up_script(), a short text a person can read first, which fetches
files() and runs the set-up (label_helper/fcc-label-setup.ps1). FCC's own address and the printer
are filled in, so the line is right wherever FCC is installed. The same as a file to download:
set_up_cmd().

- Only the files in FILES are ever handed out: label_helper/ may also hold a settings file with a
  printer's token (a copy run by hand, git-ignored), which never is. Each can be read as text
  first (as_text), since a line a web page asks a person to paste is how much malware arrives
  (Derek: "if people aren't ok with that (a lot of malware happens this way.), the file mentiod is
  below available").
- The text holds no token: the set-up asks FCC for one as it installs (label_jobs.claim), so
  reading the text changes nothing.
- version() is a short name for the files' contents. A helper the set-up put on a PC says its own
  (`files` in its asks), and FCC answers its (`helper_files`), so the helper's icon can offer the
  newer one. Nothing updates by itself.

No routes (routes_label_jobs.py has them), and nothing here is read at import.

Python 3.11 runtime (dev's image since Group 70b, and prod's stock python:3.11-slim).
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
import threading
import unicodedata

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "label_helper")
FILES = ("fcc-label-helper.ps1", "fcc-label-tray.cs", "fcc-label-setup.ps1", "FCC label helper.cmd")
GET = "get.ps1"             # the text the pasted line fetches, with {{FCC}}, {{PRINTER}} and {{NAME}} to fill in
CMD_NAME = "Set up FCC label printing.cmd"
_URL = re.compile(r"^https?://[A-Za-z0-9._\-]+(?::[0-9]{1,5})?$|^https?://\[[0-9A-Fa-f:.]+\](?::[0-9]{1,5})?$")

_LOCK = threading.Lock()
_KEPT = {"at": None, "version": "", "files": ()}


class Missing(Exception):
    """This FCC doesn't hold the helper's files, or can't read them; `words` says so to a person."""

    def __init__(self, words):
        super().__init__(words)
        self.words = words


def _read(name):
    try:
        with open(os.path.join(FOLDER, name), "rb") as f:
            data = f.read()
    except OSError as e:
        raise Missing(f"This FCC couldn't read the label helper's files ({name}: {e.strerror or e}).") from e
    # Windows' own line ends, whatever git gave this copy of FCC: cmd.exe needs them.
    return data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


def files():
    """The helper's files as they go to a PC: [(name, bytes)]. Raises Missing."""
    return _now()["files"]


def version():
    """A short name for what files() holds, '' when FCC can't read them: a helper's own word is
    compared with it, so it never raises."""
    try:
        return _now()["version"]
    except Missing:
        return ""


def _now():
    """The files and their version, read again when one of them changed."""
    with _LOCK:
        try:
            at = tuple((os.stat(os.path.join(FOLDER, n)).st_mtime_ns, os.stat(os.path.join(FOLDER, n)).st_size)
                       for n in FILES)
        except OSError as e:
            raise Missing(f"This FCC couldn't read the label helper's files ({e.strerror or e}).") from e
        if at != _KEPT["at"]:
            got = tuple((n, _read(n)) for n in FILES)
            h = hashlib.sha256()
            for n, data in got:
                h.update(n.encode("utf-8") + b"\0" + str(len(data)).encode("ascii") + b"\0" + data)
            _KEPT.update(at=at, files=got, version=h.hexdigest()[:12])
        return dict(_KEPT)


def as_json():
    """files() for the set-up: {version, files: [{name, body (base64)}]}."""
    now = _now()
    return {"version": now["version"],
            "files": [{"name": n, "body": base64.b64encode(data).decode("ascii")} for n, data in now["files"]]}


def as_text(name):
    """One of FILES as text, for a person to read before they run the set-up; None for any other
    name."""
    return _read(name).decode("utf-8") if name in FILES else None


def slug(name):
    """A label printer's name as an address can hold it: "Computer room" is "computer-room"; ''
    when nothing of it can."""
    plain = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40].strip("-")


def address(printer, printers):
    """The last part of a label printer's set-up address: its name when that says which printer it
    is, else its id."""
    s = slug(printer["name"])
    alike = sum(1 for p in printers if slug(p["name"]) == s)
    return s if s and alike == 1 and not any(p["id"] == s for p in printers) else printer["id"]


def find(which, printers):
    """The label printer an address names (address()'s other half), or None."""
    for p in printers:
        if p["id"] == which:
            return p
    hits = [p for p in printers if slug(p["name"]) == which]
    return hits[0] if which and len(hits) == 1 else None


def fcc_address(scheme, host):
    """FCC's address as the PC asking reached it, or None for one that isn't plainly an address (it
    is put in a script). Without a port a browser leaves out, which some proxies name."""
    host = host.removesuffix({"http": ":80", "https": ":443"}.get(scheme, " "))
    url = f"{scheme}://{host}"
    return url if scheme in ("http", "https") and _URL.match(url) else None


def _fill(text, **words):
    for k, v in words.items():
        text = text.replace("{{" + k + "}}", v)
    return text


def set_up_script(printer, fcc, path):
    """The text the pasted line runs, for this label printer of the FCC at `fcc` (fcc_address's),
    fetched from `path` there. The printer's name stands only in a comment, on one line."""
    text = _read(GET).decode("utf-8")
    return _fill(text, FCC=fcc, PRINTER=printer["id"], NAME=" ".join(str(printer["name"]).split()), WHERE=path)


def say_script(words):
    """A text for the pasted line that only says something (a printer no longer there, say):
    PowerShell would show an HTTP error as a wall of red."""
    safe = "".join("''" if c in "'\u2018\u2019\u201a\u201b" else c for c in " ".join(words.split()))
    return f"Write-Host '{safe}' -ForegroundColor Yellow\r\n"


def set_up_cmd(url):
    """The same as a file to double-click: it runs the line `url` is fetched by, and waits so its
    words can be read. `url` is FCC's own (fcc_address and address), so it holds nothing cmd.exe or
    PowerShell reads as its own."""
    return ("@echo off\r\n"
            "title FCC label helper: set-up\r\n"
            "rem Fetches FCC's label helper from your own FCC and sets it up on this PC, as you: no\r\n"
            f"rem administrator. What it runs, to read first: {url}\r\n"
            "\"%SystemRoot%\\System32\\WindowsPowerShell\\v1.0\\powershell.exe\" -NoProfile -ExecutionPolicy Bypass "
            f"-Command \"irm '{url}' | iex\"\r\n"
            "echo.\r\n"
            "pause\r\n")
