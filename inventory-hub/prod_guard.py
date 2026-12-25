"""prod_guard.py: the one test of whether an address or a path is prod's (Group 68.4, 2026-12-08).

The by-hand scripts (through utilities/project_config.py), the dev tools
(setup-and-rebuild/reset_dev.py, setup-and-rebuild/refresh_dev_from_prod.py) and the test
harness (inventory-hub/tests/conftest.py) ask here before they send a request or write a file,
so prod has one definition. Each keeps its own names, as thin wrappers of these. FCC itself
imports it (config_loader): dev's FCC (FCC_DEV set) refuses prod's Spoolman.

It sits in inventory-hub/ so the container has it (prod's image too; prod's FCC never sets
FCC_DEV). Stdlib only, no Python 3.10+ syntax (the container runs 3.9), and it imports nothing of
FCC's. FCC's modules import it by name; a script outside inventory-hub/ loads it by path, never by
putting a folder on sys.path:

    spec = importlib.util.spec_from_file_location("prod_guard", <repo>/inventory-hub/prod_guard.py)

What counts as prod:
  - Prod Spoolman: port 7912 on ANY host name (an alias such as truenas.lan, or the port spelled
    '07912'), any address a caller adds (`also`), and an address it can't read (its port, or a
    '%' escape in its host or port, which Python's urllib decodes before it connects).
  - Prod FCC: port 8000 on any spelling of prod's host (192.168.1.29, TRUENAS, truenas.local, in
    any case, with a trailing dot, as an IPv4-mapped IPv6 address such as [::ffff:192.168.1.29],
    or a number the system reads as that address, such as 3232235805), any address a caller adds,
    and an address it can't read, as for Spoolman. Dev's FCC is on port 8000 too (localhost), so the
    port alone can't tell them apart: the test harness also refuses an FCC that isn't this PC
    (names_this_pc).
  - Prod's share: App_Data\\Spoolman and App_Data\\InventoryHub on any host name, in any spelling
    Windows reads as them (forward slashes, the \\\\?\\UNC\\ and other device prefixes, '..',
    trailing dots and spaces, case; on Windows a local path's mapped drive, junction or symlink),
    and any folder a caller adds (`also`). A device path it can't read counts as prod's.

None of these touches the network: an address is read from its parts, never resolved, and a
network path is never opened.
"""
from __future__ import annotations

import ipaddress
import ntpath
import os
import re
import socket
import urllib.parse

# --- prod's addresses and folders ----------------------------------------------------------------
PROD_HOSTS = frozenset({"192.168.1.29", "truenas", "truenas.local"})
PROD_SPOOLMAN_PORT = 7912
PROD_FCC_PORT = 8000
PROD_SPOOLMAN_URL = "http://192.168.1.29:7912"
PROD_FCC_URL = "http://192.168.1.29:8000"
# Dev Spoolman's address when nothing else names it (the by-hand scripts and the dev tools).
DEV_SPOOLMAN_DEFAULT = "http://192.168.1.29:7913"

# Prod's share folders: never written, on any host name.
PROD_SHARE_FOLDERS = (r"\\TRUENAS\App_Data\Spoolman", r"\\TRUENAS\App_Data\InventoryHub",
                      r"\\192.168.1.29\App_Data\Spoolman", r"\\192.168.1.29\App_Data\InventoryHub")
PROD_SHARE = "app_data"
PROD_SHARE_SUBFOLDERS = frozenset({"spoolman", "inventoryhub"})

# The two Spoolman database folders on the share. Dev's holds the marker below, prod's never does.
PROD_SPOOLMAN_DB_FOLDER = r"\\TRUENAS\App_Data\Spoolman\SPOOLMAN_DIR_DATA"
DEV_SPOOLMAN_DB_FOLDER = r"\\TRUENAS\App_Data\Spoolman_Dev"
# Dev's marker: a small text file beside dev Spoolman's database (Spoolman ignores unknown files),
# written once by refresh_dev_from_prod.py's `init-marker`. It is the proof that a folder is dev's.
MARKER_NAME = "FCC_DEV_SPOOLMAN.marker"
MARKER_MAGIC = "FCC_DEV_SPOOLMAN marker v1"      # its first line


# --- addresses -----------------------------------------------------------------------------------
_NUMERIC_HOST = re.compile(r"^(0x[0-9a-f]+|[0-9]+)(\.(0x[0-9a-f]+|[0-9]+)){0,3}$")
# http: or https: and the run of slashes and backslashes after it (WHATWG skips any such run).
_HTTP_SCHEME_RUN = re.compile(r"^(https?):[\\/]*", re.I)
# A scheme with its '//': the address names its host after it.
_SCHEME_AND_HOST = re.compile(r"^[a-z][a-z0-9+.-]*://", re.I)


def _norm_host(host):
    """A host name in one comparable spelling: lower case, no trailing dot, an IPv4-mapped IPv6
    address as its IPv4 address, any IP address in its standard form, and a number the system
    reads as an IPv4 address (3232235805, 0xC0A8011D, 192.168.1.035) as that address."""
    h = (host or "").strip().rstrip(".").lower()
    if h.startswith("[") and h.endswith("]"):
        h = h[1:-1]
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        ip = None
        if _NUMERIC_HOST.match(h):
            try:
                ip = ipaddress.IPv4Address(socket.inet_aton(h))
            except (OSError, ValueError):
                ip = None
    if ip is None:
        return h
    mapped = getattr(ip, "ipv4_mapped", None)
    return str(mapped if mapped is not None else ip)


# What a browser's URL parser drops from anywhere in an address, and from its ends (WHATWG).
_TAB_OR_NEWLINE = re.compile(r"[\t\r\n]")
_C0_OR_SPACE = "".join(chr(c) for c in range(0x21))


def _split(url):
    """addr()'s reading of `url`: urlsplit's parts, after what a browser drops, urllib's unwrap
    ('<...>' and 'URL:' around an address) and the slash rules addr() describes."""
    text = _TAB_OR_NEWLINE.sub("", str(url)).strip().strip(_C0_OR_SPACE)
    if text[:1] == "<" and text[-1:] == ">":
        text = text[1:-1].strip().strip(_C0_OR_SPACE)
    if text[:4].upper() == "URL:":
        text = text[4:].strip().strip(_C0_OR_SPACE)
    text = _HTTP_SCHEME_RUN.sub(lambda m: m.group(1) + "://", text, count=1)
    text = text.replace("\\", "/")
    if not _SCHEME_AND_HOST.match(text):
        text = "http://" + text.lstrip("/")
    return urllib.parse.urlsplit(text)


def _escaped_host(parts):
    """True when the host or port holds a '%' escape (what follows the last '@' of the netloc)."""
    return "%" in parts.netloc.rpartition("@")[2]


def unreadable_why(url):
    """Why addr(url) is None, in words; None when the address can be read."""
    parts = _split(url)
    if _escaped_host(parts):
        return "its host or port holds a %-escape, which Python's urllib decodes"
    try:
        parts.port
    except ValueError:
        return "its port can't be read"
    return None


def addr(url):
    """(host, port) of a URL from its parts: the host in _norm_host's spelling, the port as a number
    ('07912' is 7912; the scheme's default when none is written: 80 for http, 443 for https). An
    address written without a scheme ('192.168.1.29:7912') is read as http. None when the port
    can't be read, or when the host or port holds a '%' escape (unreadable_why says which).
    Addresses are compared this way, never as strings.

    A backslash is read as a slash, as requests (urllib3) and a browser read it in an http(s)
    address: it ends the host. Group 68's review (A2): urlsplit alone read
    'http://192.168.1.29:7912\\@127.0.0.1:7913' as 127.0.0.1:7913, where requests sends it to
    192.168.1.29:7912 (and with '/..' after it, as a clean request).

    After http: or https:, any run of slashes and backslashes, none included, is read as '//', as a
    browser reads it ('http:\\192.168.1.29:7912', 'http:///192.168.1.29:7912'), and an address
    with no scheme gets 'http://' from what it begins with, never from a '//' further on (the check
    of Group 68's review fixes, H3: with every backslash made a slash first, one backslash or three
    after the scheme held no '//', and read as host 'http' or '' on port 80; and a scheme-less
    address with a backslash at its end read as host '', no port). One that begins with slashes
    or backslashes ('//192.168.1.29:7912') names its host after them.

    A tab, CR or LF anywhere in it is dropped first, as a browser (WHATWG) and urlsplit drop it, and
    then what a browser strips from its ends (the end check of Group 68, A2: read after the slash
    rewrite, 'http:<tab>//192.168.1.29:7912' kept a second '//' behind the scheme's, and read as
    host '' on port 80; 'ht<tab>tp://...' as host 'http').

    A '%' escape in the host or port makes an address it can't read: Python's urllib.request
    decodes the host before it connects, so 'http://192.168.1.29%3A7912' goes to 192.168.1.29:7912,
    which urlsplit reads as host '192.168.1.29%3a7912' on port 80 (the check of the end check's
    fixes, M1: the dev refresh's http() uses urllib, and its `fixtures --apply` PATCHed prod's
    spool #123). requests and a browser don't decode it (a browser refuses the address), so no
    address a person means holds one; a '%' in the login part never reaches the host. urllib also
    unwraps '<http://...>' and 'URL:http://...', so the guard reads the address inside them."""
    parts = _split(url)
    if _escaped_host(parts):
        return None
    try:
        port = parts.port
    except ValueError:
        return None
    if port is None:
        port = {"http": 80, "https": 443}.get(parts.scheme.lower())
    return _norm_host(parts.hostname or ""), port


def _addrs(urls):
    out = {addr(u) for u in urls if u}
    out.discard(None)
    return out


def prod_spoolman_addrs(also=()):
    """Prod Spoolman's known addresses, in addr()'s spelling: each of prod's hosts on port 7912, and
    each address in `also` (a caller's override)."""
    return {(h, PROD_SPOOLMAN_PORT) for h in PROD_HOSTS} | _addrs(also)


def prod_spoolman_ports(also=()):
    """The ports that name prod Spoolman on any host name: 7912, and the port of each address in
    `also`."""
    return {PROD_SPOOLMAN_PORT} | {port for _, port in prod_spoolman_addrs(also) if port is not None}


def names_prod_spoolman(url, also=()):
    """Why `url` names prod Spoolman, or None: its port is 7912 (or the port of an address in
    `also`), on any host name; it is one of prod Spoolman's addresses (or in `also`); or it can't be
    read (unreadable_why)."""
    a = addr(url)
    if a is None:
        return unreadable_why(url)
    if a[1] in prod_spoolman_ports(also):
        return "port %s is prod Spoolman's, on any host name" % a[1]
    if a in prod_spoolman_addrs(also):
        return "it is prod Spoolman's address"
    return None


def names_prod_fcc(url, also=()):
    """Why `url` names prod FCC, or None: port 8000 on any spelling of prod's host, an address in
    `also`, or an address it can't read (unreadable_why)."""
    a = addr(url)
    if a is None:
        return unreadable_why(url)
    if a[1] == PROD_FCC_PORT and a[0] in PROD_HOSTS:
        return "it is prod FCC's address (port %d on prod's host)" % PROD_FCC_PORT
    if a in _addrs(also):
        return "it is prod FCC's address"
    return None


def names_this_pc(url):
    """True when `url`'s host is this PC: localhost, or a loopback address (127.0.0.1, ::1, and
    the rest of 127.0.0.0/8). False for anything else, a port that can't be read included."""
    a = addr(url)
    if a is None:
        return False
    host = a[0]
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


# --- paths ---------------------------------------------------------------------------------------
# Moved as they were from refresh_dev_from_prod.py (2026-11-13, its round 2), which keeps its old
# names (_canon, _kind, _spellings, is_prod_path) as wrappers of these.
_DEVICE_PREFIXES = ("\\\\?\\", "\\\\.\\", "\\??\\")        # \\?\  \\.\  \??\
_MUP_PREFIX = "globalroot\\device\\mup\\"                   # \\?\GLOBALROOT\Device\Mup\host\share


def strip_device_prefix(p):
    r"""Win32's device spellings of an ordinary path, read as that path: \\?\UNC\host\share\x,
    \\.\UNC\host\share\x, \??\UNC\host\share\x and \\?\GLOBALROOT\Device\Mup\host\share\x are all
    \\host\share\x, and \\?\C:\x is C:\x. Any other device path comes back as it is: nothing here
    can say where it points, so the guards refuse it. Takes back slashes only."""
    for _ in range(8):
        low = p.lower()
        pre = next((d for d in _DEVICE_PREFIXES if low.startswith(d)), None)
        if pre is None:
            return p
        rest, rest_low = p[len(pre):], low[len(pre):]
        if rest_low.startswith("unc\\"):
            p = "\\\\" + rest[4:]
        elif rest_low.startswith(_MUP_PREFIX):
            p = "\\\\" + rest[len(_MUP_PREFIX):]
        elif len(rest) >= 2 and rest[1] == ":" and rest[0].isalpha():
            p = rest
        else:
            return p
    return p


def _strip_part(part):
    """Windows drops trailing dots and spaces from a path's parts: 'Spoolman. ' names 'Spoolman'."""
    return part.rstrip(". ")


def canon(path):
    r"""A path in one comparable spelling, by Windows rules on any OS (the share is SMB): forward
    slashes read as back slashes, the device prefixes read (strip_device_prefix), made absolute by
    ntpath.abspath (on Windows GetFullPathNameW, which resolves '..' and touches no disk or
    server), trailing dots and spaces taken off every part (the host and share too), case folded.
    A device path it can't read keeps its prefix, so kind() says 'device'."""
    p = strip_device_prefix(str(path).replace("/", "\\"))
    if p.lower().startswith(_DEVICE_PREFIXES):
        return p.casefold()
    if p.startswith("\\\\"):
        p = "\\\\" + p.lstrip("\\")
    try:
        p = ntpath.abspath(p)
    except (OSError, ValueError):
        p = ntpath.normpath(p)
    p = strip_device_prefix(p)
    drive, rest = ntpath.splitdrive(p)
    unc = drive.startswith("\\\\")
    if unc:
        drive = "\\\\" + "\\".join(_strip_part(b) for b in drive[2:].split("\\"))
    parts = [x for x in (_strip_part(x) for x in rest.split("\\")) if x and x != "."]
    out = drive + "".join("\\" + x for x in parts) if unc else drive + "\\" + "\\".join(parts)
    return out.casefold()


def kind(n):
    """'device', 'unc' (a network path) or 'local' (this PC), for a canon() spelling."""
    if n.startswith(_DEVICE_PREFIXES):
        return "device"
    return "unc" if n.startswith("\\\\") else "local"


def spellings(path):
    r"""Every canonical spelling of a path that can be worked out without asking a server: the
    path as written, and on Windows, for a path on this PC, os.path.realpath's (a mapped drive's
    \\host\share spelling, a junction's or a symlink's target). A UNC path is never resolved here,
    so the guards never touch the network (and unit tests stay off it)."""
    n = canon(path)
    out = [n]
    if os.name == "nt" and kind(n) == "local":
        try:
            real = canon(os.path.realpath(str(path)))
        except (OSError, ValueError):
            real = None
        if real and real != n:
            out.append(real)
    return out


def is_under(path_n, folder_n):
    """True when canon() spelling `path_n` is `folder_n` or inside it (never a sibling that only
    shares a prefix: Spoolman_Dev isn't inside Spoolman)."""
    folder_n = folder_n.rstrip("\\")
    return path_n == folder_n or path_n.startswith(folder_n + "\\")


def is_prod_share_path(path, also=()):
    """True for any path on prod's share folders, in any spelling canon() reads: App_Data\\Spoolman
    and App_Data\\InventoryHub on any host name, and the folders in `also` (a caller's overrides).
    Also True for a device path it can't read (it might be)."""
    folders = [n for f in tuple(PROD_SHARE_FOLDERS) + tuple(also) if f for n in spellings(f)]
    for n in spellings(path):
        k = kind(n)
        if k == "device":
            return True
        if any(is_under(n, f) for f in folders):
            return True
        if k == "unc":
            parts = n[2:].split("\\")
            if len(parts) >= 3 and parts[1] == PROD_SHARE and parts[2] in PROD_SHARE_SUBFOLDERS:
                return True
    return False
