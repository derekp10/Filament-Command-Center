import os
import json
import csv
import contextlib
import shutil
import tempfile
import threading
import time
import state  # type: ignore

# ---------------------------------------------------------------------------
# Write serialization
# ---------------------------------------------------------------------------
#
# EVERY mutator of locations.json is a whole-file READ-MODIFY-WRITE:
#
#     loc_list = load_locations_list()   →   mutate   →   save_locations_list(loc_list)
#
# There was no lock anywhere in this module, and Flask runs threaded
# (app.py: `app.run(...)`, whose default is threaded=True). Two overlapping
# writers therefore LOSE UPDATES: the second one's save carries a `loc_list`
# snapshot taken before the first one's write, so it silently reverts it — and
# both callers get a success response.
#
# That is not theoretical. It was the Group 38.6a flake: one "Save Feeds" click
# fired the slot_order PUT and the bindings PUT in the same tick, and
# `set_dryer_box_slot_order` copies the ENTIRE `extra` dict (slot_targets
# included), so whichever landed second reverted the other — while the UI
# displayed "✅ Saved". The captured traceback is `assert 'XL-1' == 'XL-2'`.
# Sequencing those two PUTs removed that particular trigger; this lock removes
# the race, which two browser tabs or a pulse-driven write could still hit.
#
# Scope + rules:
#   - READERS ARE NOT LOCKED. `save_locations_list` publishes via `os.replace`,
#     which is atomic, so a reader never observes a torn file. Locking reads
#     would serialize the dashboard pulse for no benefit.
#   - Hold it around the WHOLE load→mutate→save cycle. Locking `load` and
#     `save` individually is useless — the interleave happens BETWEEN them.
#   - ⚠️ Do NOT hold it across network I/O. The Spoolman cascade in a location
#     delete is N NAS round-trips; run that OUTSIDE the lock and then re-read
#     inside it. `api_delete_location` is the worked example.
#   - Re-entrant (RLock) so a locked mutator may call another one.
#   - Boot-time callers (startup_migrations) run at import, before the server
#     accepts a request, so they are deliberately not wrapped. (print_monitor's
#     boot creds check only reads, Group 56.5.)

_WRITE_LOCK = threading.RLock()


@contextlib.contextmanager
def locations_write_lock():
    """Serialize one whole load→mutate→save cycle against locations.json."""
    with _WRITE_LOCK:
        yield

# Runtime state lives under `data/` so a broad .gitignore rule keeps it
# out of source control. See data/README.md for the rationale — in short:
# dev testing kept accidentally committing locations.json and pull on prod
# would clobber live bindings. Moving to a dedicated subtree lets us
# blanket-ignore everything that isn't tracked documentation.
#
# FCC_DATA_DIR (Group 45.9) moves the folder: a host test run (tests/conftest.py)
# points it at a copy made for that run, so importing app from inventory-hub/
# no longer migrates dev's live file. Dev's container and prod never set it, so
# every path below is exactly what it always was there ('data', relative to the
# working directory). Each is read once, here, and stays a module attribute that
# the functions read when called: tests monkeypatch them.
_DATA_DIR = os.environ.get('FCC_DATA_DIR') or 'data'
JSON_FILE = os.path.join(_DATA_DIR, 'locations.json')
# The two legacy sources sit one level above the data folder: the working
# directory itself when FCC_DATA_DIR is unset, beside the override when set.
_LEGACY_JSON_FILE = os.path.join(os.path.dirname(_DATA_DIR), 'locations.json')  # former root-level path, auto-migrated below
CSV_FILE = os.path.join(os.path.dirname(_DATA_DIR), '3D Print Supplies - Locations.csv')

# Location Type constants used for Dryer Box / Toolhead logic.
DRYER_BOX_TYPE = 'Dryer Box'
# Canonical, read-only classifier for the location Types that ARE (or hold) a
# printer's deploy slot. Membership-only (never mutated); a frozenset so a stray
# re-added mutable duplicate can't silently shadow it. Consumed across the
# module's toolhead-classification call sites (printer-promotion migration,
# room inference, slot-bind validation) and the is_toolhead checks in
# app.py / logic.py.
TOOLHEAD_TYPES = frozenset({'Tool Head', 'MMU Slot', 'No MMU Direct Load'})
# The one head Type the print deduct tells apart (Group 64.6): MMU slots sharing one
# toolhead number, each holding a spool, can't be told apart, so the deduct asks.
MMU_SLOT_TYPE = 'MMU Slot'
assert MMU_SLOT_TYPE in TOOLHEAD_TYPES

# A dual-role Printer row (e.g. Core One) IS its own toolhead and is registered
# in printer_map as its own load position (L271 Phase 3). It is therefore a valid
# slot-bind target even though its Type is 'Printer', not a toolhead type — the
# move path already treats 'Printer' targets as toolheads (see logic.py
# is_toolhead). validate_slot_targets accepts it and lets the printer_map
# membership check be the real gate.
PRINTER_ROW_TYPE = 'Printer'

# L271 Phase 5 — shelf hierarchy: Room → Wall Shelf → Row → Section. A Wall Shelf
# groups Rows; a Row groups Sections. Wall Shelf + Row are STRUCTURAL grouping
# rows — they hold NO spools, so they're excluded from the spool-assignment
# pickers (the same way toolheads/virtual rows are). The Section LEAF holds
# spools (it's where a spool actually sits). Created/retyped by
# migrate_shelf_grouping_rows_if_needed.
WALL_TYPE = 'Wall Shelf'
ROW_TYPE = 'Row'
SECTION_TYPE = 'Section'
GROUPING_TYPES = {WALL_TYPE, ROW_TYPE}  # structural; never hold spools
# Recognize a wall grouping row that may still carry the pre-rename Type 'Wall'
# (dev rows created before the Wall Shelf rename) so the migration normalizes
# rather than treating it as a foreign-Type collision.
_WALL_TYPE_ALIASES = {WALL_TYPE, 'Wall'}
# A Section leaf may still be on disk as its pre-rename Type 'Shelf'.
_SECTION_TYPE_ALIASES = {SECTION_TYPE, 'Shelf'}

ROOM_TYPE = 'Room'
VIRTUAL_ROOM_TYPE = 'Virtual Room'

# Group 71.4: every Type FCC tells apart: the location editor's own list (inv_loc_mgr.js's
# _LOC_BUILTIN_TYPES) and the ones /api/locations makes rows with.
KNOWN_TYPES = TOOLHEAD_TYPES | {
    PRINTER_ROW_TYPE, DRYER_BOX_TYPE, ROOM_TYPE, VIRTUAL_ROOM_TYPE, WALL_TYPE, ROW_TYPE, SECTION_TYPE,
    'Shelf', 'Storage', 'Cart', 'Sliding Drawer', 'Virtual', 'Unknown', 'Spoolman Native'}
_KNOWN_TYPE_BY_WORDS = {t.lower(): t for t in KNOWN_TYPES}


def canonical_type(value):
    """The one rule for a location's Type (Group 71.4): one that reads as a Type FCC knows,
    spacing and case aside (' dryer  box '), is that Type; any other is a person's own, as
    typed with its spacing tidied. What isn't text is answered as it is.

    Applied where every row comes from (load_locations_list) and as a location is saved, never
    at the readers: about 140 of them, here and on the page, compare a Type exactly, trimmed or
    without case, each its own way, so a hand-edited Type was a Dryer Box or a toolhead at some
    doors and a plain shelf at the rest (two spools on one head)."""
    if not isinstance(value, str):
        return value
    words = " ".join(value.split())
    return _KNOWN_TYPE_BY_WORDS.get(words.lower(), words)


def is_head_or_printer_type(value):
    """Whether a row's Type is a toolhead's or a printer's (read as this runs, so a head Type
    added to TOOLHEAD_TYPES counts)."""
    return isinstance(value, str) and (value in TOOLHEAD_TYPES or value == PRINTER_ROW_TYPE)


def is_room_type(value):
    return value in (ROOM_TYPE, VIRTUAL_ROOM_TYPE)


# Group 71.2 (Derek, 2026-12-26): what a new location's ID can't have in it. The page draws
# several QR codes with an ID's quotes taken out, so such a code names a place that isn't there.
# A place that has one already keeps its ID (id_refusal is asked about a new one only).
# inv_loc_mgr.js says the same words.
ID_REFUSED_CHARS = "'\"<>"
ID_REFUSED_WORDS = "A Location ID can't have ' \" < or > in it. Use letters, numbers, spaces, - or _."


def id_refusal(new_id):
    """Why a location can't be given `new_id`, in words, or None. Its label couldn't be read
    back ("LOC:BIN:SLOT:3" is slot 3 of BIN, any scan holding CMD: a command), or it is one of
    FCC's own lists, which would stand for it in the list and refuse its delete."""
    up = str(new_id).strip().upper()
    if any(c in up for c in ID_REFUSED_CHARS):
        return ID_REFUSED_WORDS
    if ':SLOT:' in up or 'CMD:' in up:
        return "A Location ID can't have :SLOT: or CMD: in it: FCC's own labels use them."
    if up in ('UNASSIGNED', 'UNKNOWN'):
        return f"{up.capitalize()} is one of FCC's own lists, so a location can't have that ID."
    return None


def _ensure_data_dir():
    """Make sure the parent directory of JSON_FILE exists before any
    read/write. Reads JSON_FILE at call time so tests that monkeypatch it
    to a tmp location create the right directory there. Idempotent."""
    parent = os.path.dirname(JSON_FILE)
    if parent and not os.path.isdir(parent):
        try:
            os.makedirs(parent, exist_ok=True)
        except Exception as e:
            state.logger.error(f"Could not create data directory {parent!r}: {e}")


def _ensure_runtime_migration():
    """One-time move: if prod still has locations.json at the repo root (the
    legacy location) but not under data/, move it. Silent no-op once
    the new path exists. Logged once so the operator can confirm.
    """
    if os.path.exists(JSON_FILE):
        return  # already migrated
    if not os.path.exists(_LEGACY_JSON_FILE):
        return  # nothing to move (fresh install or already-migrated host)
    _ensure_data_dir()
    try:
        shutil.move(_LEGACY_JSON_FILE, JSON_FILE)
        state.logger.info(
            f"📦 Migrated runtime state: {_LEGACY_JSON_FILE} → {JSON_FILE} "
            "(runtime files now live under data/ so git pull can't clobber them)"
        )
    except Exception as e:
        state.logger.error(f"Could not migrate {_LEGACY_JSON_FILE} → {JSON_FILE}: {e}")

def _ensure_json_migration():
    """
    Production-Safe Migration Strategy:
    If locations.json doesn't exist but the old Locations.csv does, we
    convert the CSV to JSON, save it, and rename the CSV to a backup file.
    """
    if os.path.exists(JSON_FILE) or not os.path.exists(CSV_FILE):
        return

    state.logger.info("🔄 Commencing one-time migration from CSV to JSON...")
    
    migrated_locs = []
    try:
        with open(CSV_FILE, 'r', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row.get('LocationID'): 
                    migrated_locs.append(dict(row))
                    
        # Save to JSON
        with open(JSON_FILE, 'w', encoding='utf-8') as f:
            json.dump(migrated_locs, f, indent=4)
            
        # Protect original CSV
        backup_path = CSV_FILE.replace(".csv", "_BACKUP.csv")
        os.rename(CSV_FILE, backup_path)
        
        state.logger.info(f"✅ Migration successful! {len(migrated_locs)} locations migrated. Old CSV renamed to {backup_path}")
    except Exception as e:
        state.logger.error(f"❌ Migration Error: {e}")

_LAST_READ = threading.local()


def last_read_failed():
    """Whether this thread's last load_locations_list() answered [] because the
    file couldn't be read (the disk refusing it, or, since the review of Group 67
    (A2), a root that isn't a list), not because it holds no rows (Group 63
    review, K35: a refill read the [] as "no such head" and put a spool back in
    stock on its head). A caller that must fail safe calls forget_read_failure()
    just before its read and asks right after it; a stand-in for
    load_locations_list never sets it."""
    return bool(getattr(_LAST_READ, 'failed', False))


def forget_read_failure():
    """Clears last_read_failed() before a read whose answer will be checked, so an
    earlier failed read on this thread is never taken for this one's."""
    _LAST_READ.failed = False
    _LAST_READ.why = None


# Group 67.6: a reader that keys rows by id skips a row it can't key, and says so in
# hub.log at most once every 10 minutes (the dashboard's heartbeat reads every few
# seconds).
_BAD_ROWS_EVERY_S = 600.0
_bad_rows_said_at = None


def usable_rows(rows):
    """The rows of a locations list a reader can key by id: dicts whose LocationID
    is text (Group 67.6). A hand-edited row with no LocationID, or one holding a
    number, raised out of every reader that keys rows by `row['LocationID'].upper()`:
    an HTML 500 for every move, and for any scan of a word. The rows it skips are
    named in hub.log by their place in the file, counting from 1, at most once every
    10 minutes. A blank LocationID is text, and stays."""
    global _bad_rows_said_at
    good, bad = [], []
    for n, row in enumerate(rows if isinstance(rows, list) else [], 1):
        if isinstance(row, dict) and isinstance(row.get('LocationID'), str):
            good.append(row)
        else:
            bad.append(n)
    if bad:
        now = time.monotonic()
        if _bad_rows_said_at is None or now - _bad_rows_said_at >= _BAD_ROWS_EVERY_S:
            _bad_rows_said_at = now
            shown = ", ".join(str(n) for n in bad[:10]) + (" …" if len(bad) > 10 else "")
            state.logger.warning(
                f"locations.json: {len(bad)} row(s) have no LocationID FCC can read "
                f"(row {shown}), so FCC skips them. Fix them in the file by hand.")
    return good


def load_locations_checked():
    """(rows, None) or (None, why): locations.json read for a reader that mustn't
    take a file it couldn't read for one holding no locations (Group 67.6): a scan
    of a location's id, the slot-label scan, the move engine. A file that isn't
    valid JSON raises out of load_locations_list (LocationsCorruptError), and one
    the disk refused comes back as [] with last_read_failed(); either answers
    (None, why), `why` for hub.log. The rows are usable_rows'. A stand-in for
    load_locations_list in a test is called as the real one is."""
    forget_read_failure()
    try:
        rows = load_locations_list()
    except Exception as e:
        return None, " ".join(f"{type(e).__name__}: {e}".split())
    if last_read_failed():
        return None, (getattr(_LAST_READ, 'why', None)
                      or "the file couldn't be opened (hub.log's JSON Read Error line says why)")
    return usable_rows(rows), None


def _unreadable_prior():
    """Why a save mustn't replace locations.json, or None (Group 67.6). FCC's last
    read of it on this thread failed (load_locations_list answered [] for a file the
    disk refused, and the list being saved may have been built from that), or the
    file is there but can't be read now. Either way the save could replace rows FCC
    never read: a read-modify-write that adds one row to that [] would leave the file
    holding only that row. A file that isn't there reads as None, and so does one
    that isn't valid JSON: load_locations_list raises for it before any save that
    read it, and a save that read nothing (a repair) may replace it."""
    if last_read_failed():
        return "FCC's read of it just before this save failed"
    try:
        if os.path.exists(JSON_FILE):
            with open(JSON_FILE, 'rb') as f:
                f.read()
    except OSError as e:
        return " ".join(f"it can't be read ({type(e).__name__}: {e})".split())
    return None


def load_locations_list():
    """Loads location configurations from the JSON file.

    Returns [] when the file legitimately doesn't exist, and when it can't be
    read (the disk refusing it, or a root that isn't a list, a hand edit that
    wrapped the list in an object: the review of Group 67, A2), those two with
    last_read_failed() set, so a reader that must fail safe refuses and a save
    built from the [] is refused (_unreadable_prior). On a real
    JSON parse failure (corrupt file from a manual edit gone wrong, etc.)
    we propagate as LocationsCorruptError so the operator sees the
    failure on the very first request — silently returning [] previously
    masked an XL-3 syntax error and surfaced as the entire dashboard
    losing names/types/grouping.
    """
    _ensure_data_dir()
    _ensure_runtime_migration()
    _ensure_json_migration()
    _LAST_READ.failed = False
    _LAST_READ.why = None

    if not os.path.exists(JSON_FILE):
        return []

    try:
        with open(JSON_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        state.logger.critical(
            f"💥 locations.json corrupt at {JSON_FILE}:{e.lineno}:{e.colno} — {e.msg}. "
            "Fix the file (manual edit gone wrong?) before the dashboard can render."
        )
        raise LocationsCorruptError(JSON_FILE, e) from e
    except Exception as e:
        state.logger.error(f"JSON Read Error: {e}")
        _LAST_READ.failed = True
        return []

    # Ensure we always return a list
    if isinstance(data, list):
        # Group 71.4: the one place a row's Type is read by the one Type rule. A save made from
        # these rows writes the Type so.
        for row in data:
            if isinstance(row, dict) and isinstance(row.get('Type'), str):
                row['Type'] = canonical_type(row['Type'])
        return data
    # The review of Group 67 (A2): a root that isn't a list holds rows FCC can't read,
    # so it is a failed read, never "no locations": it read as an empty file, the
    # readers 67.6 guarded took every place for unknown, and a save of that [] plus one
    # new row left the file holding only that row. Still [] (Group 63's contract).
    kind = type(data).__name__
    state.logger.error(f"locations.json at {JSON_FILE} holds a JSON {kind}, not a list of locations: "
                       f"FCC reads it as unreadable and won't save over it. Fix the file.")
    _LAST_READ.failed = True
    _LAST_READ.why = f"it holds a JSON {kind} where a list of locations should be"
    return []


class LocationsCorruptError(RuntimeError):
    """Raised when locations.json fails to parse. Carries the file path
    and the underlying JSONDecodeError so callers can surface a clear
    message to the operator instead of silently rendering an empty UI."""

    def __init__(self, path, decode_error):
        self.path = path
        self.decode_error = decode_error
        super().__init__(
            f"locations.json corrupt at {path} "
            f"(line {decode_error.lineno}, col {decode_error.colno}): {decode_error.msg}"
        )

def _write_locations_atomic(new_list):
    """Inner write helper — performs ONE atomic write attempt. Returns the
    path actually written to (i.e. JSON_FILE on success). Raises on failure.

    Two hardening notes vs. the previous fixed `.tmp` approach (L37):

    (1) Per-call unique temp filename via `tempfile.NamedTemporaryFile`
        instead of `JSON_FILE + ".tmp"`. Flask is multi-threaded; two
        concurrent writers sharing the same `.tmp` would corrupt each
        other's pending content before `os.replace`. A unique temp name
        per call eliminates that race.

    (2) Post-write read-back-and-verify (in `save_locations_list` below):
        after `os.replace`, immediately re-open + `json.loads` the
        target. If parsing fails, the caller logs critical and retries
        once. The previous corruption ("valid content + duplicate tail")
        could occur without raising on write — verify-after-write is the
        tripwire that would catch it.
    """
    _ensure_data_dir()
    parent_dir = os.path.dirname(JSON_FILE) or '.'
    # delete=False so we manage the lifecycle (rename or unlink); mode='w'
    # + encoding='utf-8' matches the prior text-write behaviour.
    tmp = tempfile.NamedTemporaryFile(
        mode='w', encoding='utf-8',
        dir=parent_dir, prefix='locations.', suffix='.tmp',
        delete=False,
    )
    tmp_path = tmp.name
    try:
        try:
            json.dump(new_list, tmp, indent=4)
            tmp.flush()
            os.fsync(tmp.fileno())
        finally:
            tmp.close()
        os.replace(tmp_path, JSON_FILE)
        return JSON_FILE
    except Exception:
        # Clean up the temp file if it survived the attempt (os.replace
        # would have consumed it on success; on failure it may still exist).
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        raise


def _verify_locations_file(expected_list):
    """Re-read JSON_FILE and confirm it parses to a list. Returns
    (ok: bool, detail: str). On parse failure, detail is the underlying
    error message + a short prefix of the on-disk bytes for diagnosis.
    """
    try:
        with open(JSON_FILE, 'r', encoding='utf-8') as f:
            content = f.read()
        parsed = json.loads(content)
        if not isinstance(parsed, list):
            return False, f"parsed value is not a list (got {type(parsed).__name__})"
        return True, "ok"
    except (OSError, json.JSONDecodeError) as e:
        # Capture the first ~4KB so we can see WHERE the file went bad
        # without flooding the log on a multi-megabyte runaway.
        try:
            with open(JSON_FILE, 'rb') as f:
                snippet = f.read(4096).decode('utf-8', errors='replace')
        except OSError:
            snippet = '(could not re-read file)'
        return False, f"{e!r} — file prefix: {snippet!r}"


def _read_prior_locations_raw():
    """Raw on-disk locations list WITHOUT load_locations_list's migration hooks
    — used by the write-time orphan guard to diff an incoming save against the
    current file. Returns [] on any read/parse problem.

    An empty prior makes the guard fall back to "grandfather nothing": every
    NORMAL save (one that doesn't itself introduce a genuine orphan) still
    proceeds untouched, so it's fail-open for the common case. The only save it
    could then block is one whose new_list ITSELF carries a genuine orphan —
    which is exactly the guard's intended target — so a lost prior never blocks
    a legitimate save, it just loses the ability to grandfather a pre-existing
    orphan. (A truly corrupt file is caught earlier by load_locations_list,
    which raises before any save is attempted.)"""
    try:
        if not os.path.exists(JSON_FILE):
            return []
        with open(JSON_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _canonical_parent_id(row):
    """The stored parent_id for a row, canonicalized to None or an uppercased
    id — mirrors how every write path persists it. A row with no `parent_id`
    key resolves via the first-segment fallback (matches resolve_parent) so the
    prior-vs-new diff in _find_new_orphans compares like against like."""
    if not isinstance(row, dict):
        return None
    if 'parent_id' in row:
        pid = row.get('parent_id')
        if pid in (None, ''):
            return None
        s = str(pid).strip()
        return s.upper() if s else None
    return location_prefix(row.get('LocationID'))


def _find_new_orphans(new_list, prior_list):
    """Rows in `new_list` carrying an EXPLICIT parent_id that is a
    NEWLY-INTRODUCED orphan: the parent references no row in new_list, is not a
    PSEUDO_ROOM_PREFIXES member, and is not the row's own first segment — AND
    the row is new or its parent_id changed vs `prior_list`. Returns a list of
    (LocationID, parent_id) tuples (empty = clean).

    The "own first segment is always acceptable" clause is the migration-safety
    keystone: it lets Phase-1A's `XL-1 → parent XL` (and every other boot
    migration mid-state) persist even before the XL row exists, while still
    catching a UI-created deep row whose explicit parent points at a genuinely
    bogus id. Rows with no `parent_id` key (the Auto-derive path) are always
    safe and skipped. The strong per-edit validation lives at the API layer
    (api_save_location → 400); this is the store-level backstop.

    NOTE (Derek 2026-07-08): the one real-world trigger is creating a child
    under a brand-new parent id that hasn't been created yet — that is correctly
    refused here. The check is intentionally lenient elsewhere (an own-prefix
    orphan floats to root harmlessly at render time) so it can never brick the
    boot-migration convergence chain.
    """
    if not isinstance(new_list, list):
        return []
    existing_ids = {
        str(r.get('LocationID', '')).strip().upper()
        for r in new_list
        if isinstance(r, dict) and str(r.get('LocationID', '')).strip()
    }
    prior = {}
    for r in (prior_list or []):
        if not isinstance(r, dict):
            continue
        lid = str(r.get('LocationID', '')).strip().upper()
        if lid:
            prior[lid] = _canonical_parent_id(r)
    orphans = []
    for r in new_list:
        if not isinstance(r, dict) or 'parent_id' not in r:
            continue  # Auto-derive path (no explicit parent_id) is always safe.
        lid = str(r.get('LocationID', '')).strip().upper()
        if not lid:
            continue  # a blank-LocationID row is malformed elsewhere; don't guess.
        pid = r.get('parent_id')
        # Canonicalize via the SAME helper the prior map uses so the diff compares
        # like against like — incl. whitespace-only parent_id → None (a hand-edited
        # '  ' must read as top-level, not as an '' orphan that false-rejects the save).
        pid_norm = _canonical_parent_id(r)
        if pid_norm is None:
            continue  # explicit top-level
        if pid_norm in PSEUDO_ROOM_PREFIXES:
            continue  # virtual room (PM/PJ/TST) — no real row by design
        if pid_norm in existing_ids:
            continue  # references a real row
        if pid_norm == location_prefix(lid):
            continue  # own first segment — legacy flat default, migration-safe
        # A genuine orphan — flag only if newly introduced (new row OR parent changed).
        if lid not in prior or prior.get(lid) != pid_norm:
            orphans.append((r.get('LocationID'), pid))
    return orphans


def save_locations_list(new_list):
    """Saves location configurations to the JSON file via atomic write
    with a verify-after-write tripwire.

    Writes a per-call uniquely-named temp file in the same directory,
    fsyncs, then `os.replace`s onto JSON_FILE (atomic on POSIX and NTFS).
    Immediately re-reads + `json.loads`es the result; on parse failure
    (the "valid content + duplicate tail" symptom seen on dev 2026-04-28),
    logs critical and retries the write ONCE. After the retry, surfaces a
    final critical log if it still fails — the caller already got
    "success" by then, so we don't raise.
    """
    # Returns True when the new list is durably persisted + verified, False on
    # any failure path (refused-empty, atomic-write error, or verify-after-write
    # never recovering). Historically returned None everywhere; callers that
    # ignore the result are unaffected, but a migration can now log honestly
    # instead of claiming success after a silent save failure.
    if not new_list:
        return False

    # Group 67.6: never replace a file FCC couldn't read. load_locations_list
    # answers [] for one the disk refused, so a read-modify-write that adds a row
    # would leave the file holding only that row.
    unread = _unreadable_prior()
    if unread:
        state.logger.critical(
            f"🚫 locations.json save REFUSED — {unread}, so this save could replace "
            f"locations FCC never read. No changes written.")
        return False

    # Group-34 Phase 0 — write-time orphan guard. Refuse to persist a row that
    # was NEWLY given an explicit parent_id pointing at no real row (and not a
    # pseudo-room prefix, and not the row's own first segment). Diffed against
    # the prior on-disk file so pre-existing orphans + every boot-migration
    # mid-state are grandfathered. Fail-OPEN on an internal validation error;
    # only a positively-detected new orphan blocks. See _find_new_orphans.
    try:
        _orphans = _find_new_orphans(new_list, _read_prior_locations_raw())
    except Exception as _orphan_err:
        state.logger.warning(f"parent_id write-validation skipped (internal error): {_orphan_err}")
        _orphans = []
    if _orphans:
        _detail = ", ".join(f"{lid!r}→parent {pid!r}" for lid, pid in _orphans[:10])
        state.logger.critical(
            f"🚫 locations.json save REFUSED — {len(_orphans)} row(s) would be newly "
            f"orphaned (parent_id points at no existing row / pseudo-room / first "
            f"segment): {_detail}. No changes written."
        )
        return False

    try:
        _write_locations_atomic(new_list)
    except Exception as e:
        state.logger.error(f"JSON Write Error (atomic-replace failed): {e}")
        return False

    ok, detail = _verify_locations_file(new_list)
    if ok:
        state.logger.info("💾 Locations JSON updated")
        return True

    # Tripwire — the file replaced cleanly but the on-disk content doesn't
    # parse. Log critical with diagnostics, then retry the write once.
    state.logger.critical(
        f"locations.json verify-after-write FAILED at {JSON_FILE!r}: {detail}. "
        f"Retrying once."
    )
    try:
        _write_locations_atomic(new_list)
    except Exception as e:
        state.logger.critical(
            f"locations.json verify-after-write retry ALSO failed (atomic-replace error): {e}"
        )
        return False

    ok2, detail2 = _verify_locations_file(new_list)
    if ok2:
        state.logger.warning("locations.json verify-after-write recovered on retry.")
        return True
    state.logger.critical(
        f"locations.json verify-after-write retry STILL failed: {detail2}. "
        f"On-disk state may be corrupt — operator inspection required."
    )
    return False


# ---------------------------------------------------------------------------
# Dryer-Box ↔ Toolhead bindings (Phase 2)
# ---------------------------------------------------------------------------

def _find_location(loc_list, loc_id):
    """Case-insensitive lookup — returns (index, row) or (None, None)."""
    if not loc_id:
        return None, None
    needle = loc_id.strip().upper()
    for i, row in enumerate(loc_list):
        # Group 67.6's rule: a row FCC can't key is skipped, never raised on.
        if isinstance(row, dict) and str(row.get('LocationID', '')).strip().upper() == needle:
            return i, row
    return None, None


def bindings_from_row(row):
    """Extract the slot_targets dict from a location row's `extra` (safe).

    THE canonical reader — `logic._slot_targets_for` delegates here rather than
    re-implementing it (they had drifted: this one normalized values, that one
    didn't, and only that one guarded a non-dict `extra`).

    Defensive at BOTH levels, because `locations.json` is not guaranteed to hold
    well-formed rows: it is hand-editable, an agent may edit it on request, and a
    writer bug could emit the wrong shape. `row.get('extra') or {}` alone is not
    enough — if `extra` is a STRING (or any non-dict), `.get` raises
    AttributeError and takes down every caller, including the /api/locations
    synthesizer that renders the whole Location Manager.
    """
    if not isinstance(row, dict):
        return {}
    extra = row.get('extra')
    if not isinstance(extra, dict):
        return {}
    targets = extra.get('slot_targets')
    if isinstance(targets, dict):
        return {str(k): _binding_target(v) for k, v in targets.items()}
    return {}


def _binding_target(value):
    """A slot's bound target, or None for "unbound". EVERY falsy value is unbound
    (None, '', False, 0, an empty list), as the raw `targets.get(slot)` reads this
    helper replaced treated it, and so is a blank string. Stringifying `False`
    to "False" made a hand-edited `{"1": false}` auto-deploy the spool to a
    location named "FALSE" (2026-10-13 review)."""
    if not value:
        return None
    text = str(value)
    return text if text.strip() else None


# Back-compat alias: the helper was private until 2026-08-03, when logic.py
# needed it too. Kept so any straggling internal reference keeps working.
_bindings_from_row = bindings_from_row


def dryer_bindings_are_authoritative(loc_list):
    """True while any Dryer Box row carries a ``slot_targets`` key, even ``{}``.

    While it holds, the per-box bindings (edited in the Feeds section) are the
    source of truth, and the legacy config.json:feeder_map seed doesn't write
    to them (Group 46.4). Clearing every slot of a box saves
    ``slot_targets: {}``; the old per-box truthiness check read that as "never
    migrated" and re-bound the box from the stale seed on the next restart. The
    same retirement as ``printer_rows_are_authoritative`` (hotfix 2026-09-29).
    It is a LIVE predicate, not a latch: re-typing the only keyed box away from
    Dryer Box (the save pops its slot_targets) or deleting it turns it False
    again. Harmless while no install carries a feeder_map (dev's and prod's are
    empty); deleting the import outright is the durable fix, and Derek's call.
    A non-dict row or ``extra`` doesn't count, and never raises.
    """
    for row in (loc_list or []):
        if not isinstance(row, dict) or row.get('Type') != DRYER_BOX_TYPE:
            continue
        extra = row.get('extra')
        if isinstance(extra, dict) and 'slot_targets' in extra:
            return True
    return False


def migrate_feeder_map_if_needed(loc_list, feeder_map):
    """One-time import: seed each Dryer Box's slot_targets from the legacy
    `feeder_map` entry (`PM-DB-1: XL-1` becomes `slot_targets: {"1": "XL-1"}`).

    Skipped while the bindings model is live (`dryer_bindings_are_authoritative`):
    a no-op while any Dryer Box carries slot_targets, so a box whose slots were
    all cleared stays cleared across restarts (Group 46.4). On an install that
    has never had bindings it still imports, which is the upgrade path it exists
    for. Returns (mutated_list, changed_bool).
    """
    if not feeder_map:
        return loc_list, False
    if dryer_bindings_are_authoritative(loc_list):
        return loc_list, False

    changed = False
    for row in loc_list:
        if row.get('Type') != DRYER_BOX_TYPE:
            continue
        loc_id = str(row.get('LocationID', '')).strip()
        if not loc_id or loc_id not in feeder_map:
            continue
        if bindings_from_row(row):
            continue  # already migrated / user-edited; don't clobber
        target = feeder_map[loc_id]
        if not target:
            continue
        # Same malformed-row hazard as bindings_from_row, one line later and
        # with a DIFFERENT exception: `dict("some string")` raises ValueError,
        # not AttributeError, so guarding only the reader above isn't enough.
        # A non-dict extra carries no siblings worth preserving, so drop it.
        _existing_extra = row.get('extra')
        extra = dict(_existing_extra) if isinstance(_existing_extra, dict) else {}
        extra['slot_targets'] = {"1": str(target)}
        row['extra'] = extra
        state.logger.info(
            f"🔄 Migrated feeder_map entry: {loc_id} → slot_targets={{'1': '{target}'}}"
        )
        changed = True
    return loc_list, changed


def location_prefix(loc_id):
    """Return the first '-'-delimited segment of a LocationID, uppercased —
    or None if the id is not a string or has no '-'.

    Group-34 Phase 0: the sanctioned FIRST-SEGMENT helper. This is a pure
    STRING operation on the id itself — deliberately NOT a `parent_id` tree
    walk. It stays load-bearing for ROWLESS ids that have no `parent_id` to
    trust: the flat spool-location matchers (spoolman_api), the /api/locations
    synthesizer's virtual-row parent stamp, the boot-migration idempotency
    guards, `immediate_parent_for`'s Auto fallback, and the room-resolution
    fallback in `_parent_of`. Keeping it FLAT is a locked safety contract — a
    room-level clear must reach cart-rows but NOT a nested printer's live
    toolhead (see `_build_location_match`).

    MUST return None on a no-dash id (the synthesizer stamp depends on it — a
    dash-free Spoolman-native location must not self-parent).
    """
    if not isinstance(loc_id, str):
        return None
    s = loc_id.strip()
    if '-' not in s:
        return None
    return s.split('-', 1)[0].upper()


# Group-34 Phase-5: the historical prefix-deriver name (which conflated
# first-segment string-matching — now location_prefix() — with hierarchy
# derivation, the footgun this cluster removed) is RETIRED. Every caller reads
# location_prefix(); the retirement is pinned by test_prefix_derivation_is_retired
# (which greps every backend module for the retired name + inline prefix shortcuts).


def resolve_parent(row_or_id, loc_list=None):
    """Return the parent LocationID for a row dict or a LocationID string.

    Prefers an explicit `parent_id` on the row when present (Phase-1A and
    later schema). Falls back to location_prefix() for rows
    that haven't been migrated yet — keeps callers safe during the gradual
    consumer-migration phases. `loc_list` is accepted for forward-compat
    (Phase 3 will validate the FK against it) and ignored in Phase 1A.
    """
    if isinstance(row_or_id, dict):
        if 'parent_id' in row_or_id:
            explicit = row_or_id.get('parent_id')
            if explicit is None:
                return None
            s = str(explicit).strip()
            return s.upper() if s else None
        return location_prefix(row_or_id.get('LocationID'))
    return location_prefix(row_or_id)


# Prefixes that are NOT real rooms — the prefix-derivation can produce them, but
# they must never be treated as a room (no virtual room, no room rollup, no eject
# "return to room"). PM = Polymaker portable boxes, PJ = Project carts, TST/TEST
# = system tests. Single source of truth for the exclusion list that was
# previously inlined in app.py / logic.py / inv_core.js.
PSEUDO_ROOM_PREFIXES = frozenset({"TST", "TEST", "PM", "PJ"})


def build_parent_map(loc_list=None):
    """Return {LocationID_upper: parent_id_upper_or_None} for fast repeated
    hierarchy walks (is_descendant / resolve_room) without re-reading disk per
    call. Honors explicit parent_id via resolve_parent (with prefix fallback).
    Callers in per-spool loops should build this ONCE and pass it down.
    """
    if loc_list is None:
        loc_list = load_locations_list()
    pmap = {}
    for r in loc_list:
        if not isinstance(r, dict):
            continue
        lid = str(r.get('LocationID', '')).strip().upper()
        if not lid:
            continue
        pmap[lid] = resolve_parent(r)  # immediate parent (upper) or None
    return pmap


def child_row_counts(parent_map):
    """{parent_id_upper: how many rows name it as their immediate parent}, from a
    build_parent_map answer. The one count behind "has child rows": /api/locations
    shows such a row as a parent ("N Total (K floating)") and the loose list files
    its spools as loose (Group 58.4). A pseudo prefix (PM/PJ/TST) never counts as
    a real parent."""
    counts = {}
    for parent in parent_map.values():
        if parent and parent not in PSEUDO_ROOM_PREFIXES:
            counts[parent] = counts.get(parent, 0) + 1
    return counts


def loose_place_ids(rows, printer_map):
    """The LocationIDs (upper-cased) a spool can be filed at with no more exact
    place to be (Group 58.4; the study's rule, Claude's call for veto): a Room, a
    Virtual Room, a dash-less row with no Type (the shape /api/locations shows as
    "<id> (Room)"), or any row with child rows, so a cart with rows counts and the
    rows don't.

    Never a toolhead type, a Dryer Box (a spool in one has its slot) or a head of a
    printer, a Printer row that is its own head included, even with child rows.
    A cart with no rows isn't loose: it is as exact as that place gets. Type can't
    be the rule: a cart's rows are Type Cart too.

    Pure: `rows` are locations.json's, `printer_map` is get_active_printer_map's.
    A spool counts by its own `location`, exactly: never through spoolman_api's
    matcher, whose prefix match would pull a room's rows in."""
    children = child_row_counts(build_parent_map(rows))
    heads = {str(k).strip().upper() for k in (printer_map or {})}
    loose = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        lid = str(row.get('LocationID', '')).strip().upper()
        if not lid or lid in heads:
            continue
        rtype = str(row.get('Type', '')).strip()
        if rtype in TOOLHEAD_TYPES or rtype == DRYER_BOX_TYPE:
            continue
        if (rtype.lower() in ('room', 'virtual room') or (not rtype and '-' not in lid)
                or children.get(lid)):
            loose.add(lid)
    return loose


def _parent_of(loc_upper, parent_map, strict=False):
    """One hop up the hierarchy for an already-uppercased LocationID. Uses the
    on-disk parent_map when the id is a known row; falls back to prefix
    derivation for an id with no row (a spool sitting at a not-yet-created
    LocationID, or a pseudo-prefix ancestor).

    `strict=True` disables the prefix fallback — an id absent from the map
    terminates the walk (parent=None). Used by the write-time cycle check so a
    DANGLING parent_id value (e.g. a row pointing at a deleted toolhead) can't
    fabricate a phantom ancestor edge via prefix derivation (review #5).
    """
    if loc_upper in parent_map:
        return parent_map[loc_upper]
    if strict:
        return None
    return location_prefix(loc_upper)


def is_descendant(child, ancestor, parent_map=None, loc_list=None, strict=False):
    """True if `child` sits STRICTLY beneath `ancestor` anywhere in the
    parent_id chain (self does NOT count — callers test exact equality
    separately). Both compared upper-cased. Cycle-guarded.

    Phase 3.5: replaces the flat ``resolve_parent(child) == ancestor`` child
    test. On a 2-level tree this reduces to the old single-hop equality (a
    row's only ancestor IS its first-segment parent); on a nested tree it
    walks the full chain so a room query reaches its cart-rows / a printer's
    toolheads.

    `strict=True` (write-time cycle validation) walks only real parent_map
    edges — see `_parent_of`.
    """
    child_u = str(child or '').strip().upper()
    anc_u = str(ancestor or '').strip().upper()
    if not child_u or not anc_u or child_u == anc_u:
        return False
    if parent_map is None:
        parent_map = build_parent_map(loc_list)
    seen = {child_u}
    cur = _parent_of(child_u, parent_map, strict=strict)
    while cur and cur not in seen:
        if cur == anc_u:
            return True
        seen.add(cur)
        cur = _parent_of(cur, parent_map, strict=strict)
    return False


def resolve_room(row_or_id, parent_map=None, loc_list=None):
    """Walk the parent_id chain up to the TOP-LEVEL ancestor (the room) and
    return its LocationID (upper-cased). Returns "" when the input is empty.

    Phase 3.5: with parent_id storing the IMMEDIATE parent, a deeply-nested
    row's room is its topmost ancestor, not its direct parent — e.g.
    ``CR-CT-1-R1`` → CR-CT-1 → CR. A top-level input (a room/printer root)
    returns itself. Cycle-guarded. Pseudo-prefix exclusion (PM/PJ/TST) is the
    CALLER's contract (see get_room_from_location), not applied here.
    """
    if isinstance(row_or_id, dict):
        start = str(row_or_id.get('LocationID', '')).strip().upper()
    else:
        start = str(row_or_id or '').strip().upper()
    if not start:
        return ""
    if parent_map is None:
        parent_map = build_parent_map(loc_list)
    seen = {start}
    top = start
    cur = _parent_of(start, parent_map)
    while cur and cur not in seen:
        top = cur
        seen.add(cur)
        cur = _parent_of(cur, parent_map)
    return top


def ancestors_of(loc_id, parent_map, include_pseudo=False):
    """Yield each ancestor LocationID (immediate-first) by walking the parent_id
    chain upward. Stops BEFORE a pseudo-prefix (PM/PJ/TST) unless include_pseudo
    is True — so a spool in a PM box never rolls up into a "PM room". Cycle
    -guarded. Used by the /api/locations transitive subtree-occupancy rollup.
    """
    cur = str(loc_id or '').strip().upper()
    if not cur:
        return
    seen = {cur}
    nxt = _parent_of(cur, parent_map)
    while nxt and nxt not in seen:
        if not include_pseudo and nxt in PSEUDO_ROOM_PREFIXES:
            return
        yield nxt
        seen.add(nxt)
        nxt = _parent_of(nxt, parent_map)


def migrate_parent_ids_if_needed(loc_list):
    """One-time backfill: every row gets a `parent_id` field derived from
    its LocationID prefix (or None for top-level rows). Idempotent — skips
    rows that already have the key set (including explicit None).

    Phase 1A of the locations schema refactor (see Feature-Buglist.md
    "[CRITICAL DESIGN — blocks Project Color Loadout]"). Adds the field on
    disk; no consumer reads it yet, so a defect here cannot break dashboard
    rendering or any other surface.

    Returns (mutated_list, changed_bool).
    """
    if not isinstance(loc_list, list):
        return loc_list, False

    changed = False
    for row in loc_list:
        if not isinstance(row, dict):
            continue
        if 'parent_id' in row:
            continue  # already migrated; respect operator-set value
        loc_id = row.get('LocationID')
        parent = location_prefix(loc_id)
        row['parent_id'] = parent  # may be None for top-level rows
        state.logger.info(
            f"🔄 Backfilled parent_id: {loc_id} → {parent!r}"
        )
        changed = True
    return loc_list, changed


def _known_printer_prefixes(printer_map):
    """Return the set of uppercase printer LocationID prefixes — i.e. the
    portion of each toolhead LocationID before the first '-'. These are the
    valid suffixes for a `PRINTER:<id>` sentinel slot_target.
    """
    prefixes = set()
    for key in (printer_map or {}).keys():
        ku = str(key).strip().upper()   # strip so a padded key can't yield a "  XL" prefix
        prefixes.add(ku.split('-', 1)[0] if '-' in ku else ku)
    return prefixes


def _resolve_printer_name(printer_id, printer_map):
    """Friendly display name for a printer LocationID, pulled from printer_map.
    An EXACT key match (e.g. 'CORE1') wins over a toolhead-prefix match
    (e.g. 'XL' ← 'XL-1'.printer_name) so a config that carries both a dash-free
    and dashed key for the same prefix resolves deterministically. Logs a
    warning and falls back to '<id> System' when no printer_name is set.
    """
    pid_u = str(printer_id).strip().upper()
    exact = None
    prefix = None
    for loc_id, info in (printer_map or {}).items():
        name = (info or {}).get('printer_name')
        if not name:
            continue
        lu = str(loc_id).strip().upper()
        if lu == pid_u:
            exact = name
            break
        if prefix is None and lu.startswith(pid_u + '-'):
            prefix = name
    chosen = exact or prefix
    if chosen:
        return chosen
    state.logger.warning(
        f"⚠️ No printer_name in printer_map for {printer_id!r}; using fallback '{printer_id} System'"
    )
    return f"{printer_id} System"


def migrate_printers_to_rows_if_needed(loc_list, printer_map):
    """L271 Phase 3: persist each printer in config.json:printer_map as a
    first-class Type:"Printer" row in locations.json, instead of synthesizing
    it at runtime in /api/locations.

    - Printer set = `_known_printer_prefixes(printer_map)`: the first segment of
      each dashed toolhead key PLUS each dash-free key (e.g. {"XL", "CORE1"}).
    - `parent_id` stays None for now — printers render as top-level roots
      exactly as the synthesizer did (Derek 2026-06-03: "first-class Printers
      now, nest under rooms later"). The nest-later phase sets parent_id to the
      room (recorded: XL → LR, CORE1 → CR) once the tree renders true nesting.
    - XL (no on-disk row): append a fresh Printer row, `Max Spools` "0" (it
      aggregates its 5 XL-* toolhead children).
    - CORE1 (dash-free dual-role: one Tool Head row + a duplicate blank-Type
      stub): promote the typed row in place to Type:"Printer" (keeping its
      `Max Spools` "1" — it IS the single deploy slot) and DELETE the blank
      duplicate. Spools stay at "CORE1" (no Spoolman migration). Extensible to
      N toolhead children later (the planned INDX upgrade) with no schema change.
    - Idempotent: a printer that already has a Type:"Printer" row is skipped, so
      the second boot is a no-op (changed=False).

    Returns (mutated_list, changed_bool). Pure locations.json transform — it
    does NOT touch Spoolman spool locations.
    """
    if not isinstance(loc_list, list):
        return loc_list, False

    printers = _known_printer_prefixes(printer_map)
    if not printers:
        return loc_list, False

    changed = False
    for pid in sorted(printers):
        matches = [
            r for r in loc_list
            if isinstance(r, dict) and str(r.get('LocationID', '')).strip().upper() == pid
        ]
        # Idempotency gate: already first-class → nothing to do for this printer.
        if any(str(r.get('Type', '')).strip().lower() == 'printer' for r in matches):
            continue

        toolheads = [r for r in matches if str(r.get('Type', '')).strip() in TOOLHEAD_TYPES]
        blanks = [r for r in matches if not str(r.get('Type', '')).strip()]
        # Collision guard: a typed row that is NEITHER a toolhead NOR a Printer
        # owns this LocationID (e.g. a Room/Cart hand-given a printer-prefix id).
        # Do NOT corrupt it into a Printer and do NOT append a duplicate — skip
        # and let the operator resolve the clash. (Can't happen for the current
        # XL/CORE1 data; this guards hand-edited / imported prod state.)
        collisions = [
            r for r in matches
            if str(r.get('Type', '')).strip() and str(r.get('Type', '')).strip() not in TOOLHEAD_TYPES
        ]
        if collisions:
            state.logger.warning(
                f"⚠️ Skipping Printer promotion for {pid}: LocationID already exists as a "
                f"{collisions[0].get('Type')!r} row — resolve the collision manually."
            )
            continue

        name = _resolve_printer_name(pid, printer_map)
        if toolheads:
            # Promote the first toolhead row in place (CORE1's Tool Head row),
            # preserving its Max Spools so the deploy-slot capacity survives.
            row = toolheads[0]
            row['Type'] = 'Printer'
            row['Name'] = name
            if 'parent_id' not in row:
                row['parent_id'] = None
            changed = True
            state.logger.info(f"🖨️ Promoted {pid} → first-class Printer row ('{name}')")
        else:
            # No on-disk toolhead row (XL): append a fresh Printer row.
            loc_list.append({
                'LocationID': pid,
                'Name': name,
                'Type': 'Printer',
                'Max Spools': '0',
                'parent_id': None,
            })
            changed = True
            state.logger.info(f"🖨️ Created first-class Printer row {pid} ('{name}')")

        # Drop any blank-Type stub rows for this printer LocationID (identity-based
        # so a value-equal kept row can never be removed by accident).
        for b in blanks:
            loc_list[:] = [r for r in loc_list if r is not b]
            changed = True
            state.logger.info(f"🧹 Removed duplicate blank-Type row for {pid}")

    return loc_list, changed


def _pm_position(v):
    """Coerce a toolhead position to an int, mirroring the /api/printer_map GET
    `_posint` coercion so a hand-edited / legacy non-int value can't break the
    stable sort. Falls back to 0."""
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def migrate_printer_map_to_toolheads_if_needed(loc_list, printer_map, prime_only=False):
    """L271 Phase 4 (step 1): fold config.json:printer_map into a `toolheads`
    array on each first-class Type:"Printer" row in locations.json.

    Each printer_map entry ``{loc_id: {printer_name, position}}`` becomes a
    ``{"location_id": loc_id, "position": position}`` dict appended to the
    toolheads[] of the Printer row whose LocationID == that toolhead's PREFIX
    (the first dash-segment, or the whole key for a dash-free dual-role printer
    like CORE1). Grouping by prefix — not by printer_name — keys off the unique
    LocationID, so two printers that happen to share a display name can't cross-
    contaminate. ``printer_name`` is deliberately NOT stored per toolhead: the
    owning Printer row's ``Name`` is the single source of truth, so there's no
    cross-file drift to re-introduce (``build_printer_map_from_rows`` injects it
    back when reconstructing the printer_map dict).

    DUAL-READ: printer_map stays in config.json as the source of truth for one
    release; NO consumer reads toolheads[] yet. This migration is purely additive
    — it only writes the toolheads[] field, never Spoolman or any other field.

    Idempotency + re-sync: a Printer row whose toolheads[] already equals the
    printer_map-derived value is left untouched (changed=False on the second
    boot). If it DIFFERS, the default (re-sync) mode overwrites it — this is the
    EDIT path (the /api/printer_map PUT writes the edited map onto the rows). A
    Printer row that never had a toolheads[] key AND has no printer_map entries is
    left alone (no empty-array churn).

    ``prime_only`` (L271 Phase 4 step 4 — the cutover): when True, an already-
    folded row (one that HAS a ``toolheads`` key) is never overwritten — the fold
    only PRIMES never-folded rows. This is the STARTUP mode: config:printer_map is
    no longer an edit surface (the rows are authoritative for edits), so the boot
    fold must never revert a UI edit from the now-vestigial config seed. The PUT
    keeps the default re-sync mode so an edit actually applies.

    Returns (mutated_list, changed_bool).
    """
    if not isinstance(loc_list, list) or not printer_map:
        return loc_list, False

    # Group printer_map entries by printer PREFIX → [{location_id, position}],
    # each list sorted by (position, location_id) for a stable, deterministic
    # array (so idempotency holds across a JSON round-trip).
    by_prefix = {}
    for loc_id, info in printer_map.items():
        ku = str(loc_id).strip().upper()
        if not ku:
            continue
        prefix = ku.split('-', 1)[0] if '-' in ku else ku
        by_prefix.setdefault(prefix, []).append({
            'location_id': ku,
            'position': _pm_position((info or {}).get('position', 0)),
        })
    for entries in by_prefix.values():
        entries.sort(key=lambda e: (e['position'], e['location_id']))

    changed = False
    for row in loc_list:
        if not isinstance(row, dict):
            continue
        if str(row.get('Type', '')).strip().lower() != 'printer':
            continue
        pid = str(row.get('LocationID', '')).strip().upper()
        desired = by_prefix.get(pid, [])
        current = row.get('toolheads')
        if current == desired:
            continue
        if prime_only and 'toolheads' in row:
            continue  # already folded → rows are authoritative; never revert from (stale) config seed
        if not desired and 'toolheads' not in row:
            continue  # no map entries + never had toolheads → leave untouched
        row['toolheads'] = desired
        changed = True
        state.logger.info(
            f"🧩 Folded printer_map → toolheads[] on Printer {pid!r} "
            f"({len(desired)} toolhead(s))"
        )
    return loc_list, changed


def build_printer_map_from_rows(loc_list=None):
    """L271 Phase 4 (step 2 accessor): reconstruct the config.json:printer_map
    dict shape from the first-class Printer rows' toolheads[] arrays. Returns
    ``{LOCATION_ID_UPPER: {"printer_name": <Printer.Name>, "position": <int>}}``
    — byte-identical to ``config_loader.load_config()['printer_map']`` (which
    also uppercases keys), so a consumer can swap its data source from config to
    this accessor with NO downstream logic change (the Phase-2/3.5 de-risking
    method). ``printer_name`` is taken from the owning Printer row's ``Name``
    (the single source of truth); ``position`` from each toolhead entry.

    Pass loc_list to avoid a reload; defaults to load_locations_list(). No
    consumer reads this yet in step 1 — it lands additively so the step-2
    consumer swaps are one-line data-source changes pinned A/B against config.
    """
    if loc_list is None:
        loc_list = load_locations_list()
    pm = {}
    for row in (loc_list or []):
        if not isinstance(row, dict):
            continue
        if str(row.get('Type', '')).strip().lower() != 'printer':
            continue
        name = str(row.get('Name', ''))
        for th in (row.get('toolheads') or []):
            if not isinstance(th, dict):
                continue
            key = str(th.get('location_id', '')).strip().upper()
            if not key:
                continue
            pm[key] = {'printer_name': name, 'position': _pm_position(th.get('position', 0))}
    return pm


def get_active_printer_map(loc_list=None):
    """L271 Phase 4 consumer entrypoint — the active printer_map for every read
    consumer. Returns ``{LOCATION_ID_UPPER:{printer_name,position}}`` reconstructed
    SOLELY from the first-class Printer rows' toolheads[] (via
    build_printer_map_from_rows).

    Phase 4 step 4 (the cutover, DONE) removed the dual-read config fallback: the
    Printer rows are now the single source of truth. config:printer_map survives
    in config.json only as the one-time startup priming seed (it folds into a
    never-yet-folded row at boot — see migrate_printer_map_to_toolheads_if_needed
    with prime_only) and as a rollback net; nothing READS it here anymore. A
    Printer row with no toolheads[] therefore yields an empty entry, not a config
    read.
    """
    return build_printer_map_from_rows(loc_list)


def printer_row_toolheads(loc_list, loc_id):
    """L271 — the toolhead LocationIDs a Printer row owns (its toolheads[]),
    uppercased, in stored order; [] when `loc_id` is not a Printer row.

    The row, not the spelling of its id, says which heads belong to a printer: a
    toolhead id need not start with "<printer id>-" (a Core One+ row can own
    CORE1-T1/CORE1-T2), and a head can share the printer's own id (CORE1).
    (Moved here from routes_bindings in Group 41.1, beside the classifier.)"""
    want = str(loc_id or '').strip().upper()
    for row in (loc_list or []):
        if not isinstance(row, dict):
            continue
        if str(row.get('Type', '')).strip().lower() != 'printer':
            continue
        if str(row.get('LocationID', '')).strip().upper() != want:
            continue
        return [str(th.get('location_id', '')).strip().upper()
                for th in (row.get('toolheads') or [])
                if isinstance(th, dict) and str(th.get('location_id', '')).strip()]
    return []


def is_printer_row_not_head(loc_id, row, printer_map):
    """Groups 40.0a / 41.1 — True when `row` is a Printer row that is not itself
    one of its printer's toolheads. get_active_printer_map is built only from
    the Printer rows' toolheads[], so "is a head" means exactly "is a
    printer_map key": XL (heads XL-1..XL-5) is not a head; a dual-role row that
    lists itself (the old CORE1) is. A Printer row with no toolheads[] is not a
    head either, so it is classified with the multi-head printers."""
    if not isinstance(row, dict):
        return False
    if str(row.get('Type', '')).strip().lower() != 'printer':
        return False
    keys = {str(k).strip().upper() for k in (printer_map or {})}
    return str(loc_id or '').strip().upper() not in keys


# --- FilaBridge Phase-2 cutover: printer credentials on the Printer row -------
# The whole PrusaLink read path (state/job/MMU probe, cancel-deduct download)
# needs each printer's ip_address + api_key. They used to come from FilaBridge
# `GET /printers` (prusalink_api.fetch_printer_credentials) — the ONE hard
# FilaBridge dependency. They now live on the first-class Type:"Printer" row as
# `printer_creds:{ip_address, api_key}`, so FCC reaches PrusaLink without
# FilaBridge. Stored ON the row (identified by its stable LocationID) but looked
# up by the row's `Name` — the exact contract every consumer + test stub passes
# — so an editor rename (which syncs Name on the SAME row) keeps creds attached
# (no Name-keyed orphan). The Phase-4 toolheads rebuild only sets row['toolheads']
# and the printer_map PUT's Name-sync only sets row['Name'], so this sibling
# field survives both. ⚠️ api_key is a secret: redact `printer_creds` from any
# API that ships rows to the browser (see app.py /api/locations).
PRINTER_CREDS_KEY = 'printer_creds'


def get_printer_credentials(printer_name, loc_list=None):
    """Return ``{'ip_address','api_key'}`` for the Printer row whose ``Name``
    matches ``printer_name``, or ``None`` when there's no usable ip to probe with.

    Mirrors FilaBridge's old ``/printers`` name-match contract so
    ``prusalink_api.fetch_printer_credentials`` can swap its source with zero
    caller change. ``api_key`` may be ``None`` (some PrusaLink installs have no
    key — callers already treat it as optional); only a missing ``ip_address``
    yields ``None``.

    When two Printer rows share the Name (the state a mid-rename left on prod,
    2026-09-29), the one that actually holds an ip wins instead of whichever
    comes first — new shared Names are refused on write, so this only matters
    for data saved before that check existed.
    """
    name = str(printer_name or '')
    if not name:
        return None
    if loc_list is None:
        loc_list = load_locations_list()
    for row in (loc_list or []):
        if not isinstance(row, dict):
            continue
        if str(row.get('Type', '')).strip().lower() != 'printer':
            continue
        if str(row.get('Name', '')) != name:
            continue
        creds = row.get(PRINTER_CREDS_KEY)
        if not isinstance(creds, dict):
            continue
        ip = str(creds.get('ip_address', '') or '').strip()
        if not ip:
            continue
        return {'ip_address': ip, 'api_key': creds.get('api_key')}
    return None


def set_printer_credentials(loc_list, printer_name, ip_address, api_key):
    """Set/clear ``printer_creds`` on the Printer row matching ``Name`` (the
    Settings-editor write path). A blank ip_address REMOVES the creds. Returns
    ``(loc_list, changed)``. Does not persist — the caller saves.
    """
    if not isinstance(loc_list, list):
        return loc_list, False
    name = str(printer_name or '')
    changed = False
    for row in loc_list:
        if not isinstance(row, dict):
            continue
        if str(row.get('Type', '')).strip().lower() != 'printer':
            continue
        if str(row.get('Name', '')) != name:
            continue
        ip = str(ip_address or '').strip()
        if not ip:
            if PRINTER_CREDS_KEY in row:
                row.pop(PRINTER_CREDS_KEY, None)
                changed = True
            return loc_list, changed
        new_creds = {'ip_address': ip, 'api_key': (api_key if api_key else None)}
        if row.get(PRINTER_CREDS_KEY) != new_creds:
            row[PRINTER_CREDS_KEY] = new_creds
            changed = True
        return loc_list, changed
    return loc_list, changed


# --- Hotfix 2026-09-29: printer setup (Core One → Core One+ INDX) ------------
# Derek's INDX setup on prod ended with a creds-less Printer row although he had
# saved the connection more than once. The helpers below back the fixes: the
# Settings editor addresses a connection by the row's LocationID, Names stay
# unique, the boot stops re-seeding printers from the vestigial
# config.json:printer_map, and toolheads stay in step between the Settings
# editor (toolheads[]) and the Location Manager (Tool Head rows).

def _is_printer_row(row):
    return isinstance(row, dict) and str(row.get('Type', '')).strip().lower() == 'printer'


def find_printer_row(loc_list, location_id):
    """The Type:"Printer" row whose LocationID matches (case-insensitive), or None."""
    want = str(location_id or '').strip().upper()
    if not want:
        return None
    for row in (loc_list or []):
        if _is_printer_row(row) and str(row.get('LocationID', '')).strip().upper() == want:
            return row
    return None


def set_printer_credentials_by_id(loc_list, location_id, ip_address, api_key):
    """Set/clear ``printer_creds`` on the Printer row with this LocationID — the
    Settings editor's write path. The id is stable across renames and can't be
    shared the way a display Name can, so the save lands on the row the grid
    shows. Same set/clear semantics as ``set_printer_credentials``. Returns
    ``(loc_list, changed)``; does not persist.
    """
    row = find_printer_row(loc_list, location_id)
    if row is None:
        return loc_list, False
    ip = str(ip_address or '').strip()
    if not ip:
        if PRINTER_CREDS_KEY in row:
            row.pop(PRINTER_CREDS_KEY, None)
            return loc_list, True
        return loc_list, False
    new_creds = {'ip_address': ip, 'api_key': (api_key if api_key else None)}
    if row.get(PRINTER_CREDS_KEY) != new_creds:
        row[PRINTER_CREDS_KEY] = new_creds
        return loc_list, True
    return loc_list, False


def shared_printer_names(loc_list, names=None):
    """``{name: [LocationID, ...]}`` for every display Name that more than one
    Printer row carries, restricted to ``names`` when given. Creds, the status
    widget and the deduct engine all look a printer up by Name, so a shared Name
    makes them resolve an arbitrary one of the rows."""
    wanted = None if names is None else {str(n).strip() for n in names}
    by_name = {}
    for row in (loc_list or []):
        if not _is_printer_row(row):
            continue
        nm = str(row.get('Name', '')).strip()
        if not nm or (wanted is not None and nm not in wanted):
            continue
        by_name.setdefault(nm, []).append(str(row.get('LocationID', '')).strip())
    return {nm: ids for nm, ids in by_name.items() if len(ids) > 1}


def printer_rows_are_authoritative(loc_list):
    """True once any Printer row carries a ``toolheads`` key — the L271 fold has
    run, and the rows (edited through Settings and the Location Manager) are the
    source of truth. From then on the boot must not create printers or prime
    toolheads from the vestigial config.json:printer_map seed: prod still lists
    the deleted CORE1 there, so every restart re-created it creds-less."""
    return any(_is_printer_row(r) and 'toolheads' in r for r in (loc_list or []))


def ensure_toolhead_rows(loc_list, printer_map):
    """Give every toolhead in ``printer_map`` a Location row, so a head added in
    the Settings editor can hold spools (scan, Force Location, deposit) and
    shows in the Location Manager. A new row copies the XL convention ("🦝 XL
    Tool Head 1": printer name + position + 1, Type "Tool Head", one spool,
    Order = tool number, Location = the printer's room) with the legacy columns
    every Tool Head row carries, and is parented to its printer (the LocationID
    prefix, the same grouping the PUT uses). "Label Printed" starts at "No" —
    the head has no QR label yet. An id that already has a row is never touched
    — that includes a dual-role printer's own id, whose Printer row is its
    deploy location. Returns ``(loc_list, created_ids)``; does not persist.
    """
    if not isinstance(loc_list, list) or not printer_map:
        return loc_list, []
    existing = {str(r.get('LocationID', '')).strip().upper()
                for r in loc_list if isinstance(r, dict)}
    printer_ids = {str(r.get('LocationID', '')).strip().upper()
                   for r in loc_list if _is_printer_row(r)}
    room_names = {str(r.get('LocationID', '')).strip().upper(): str(r.get('Name', '') or '')
                  for r in loc_list
                  if isinstance(r, dict) and str(r.get('Type', '')).strip().lower() == 'room'}
    printer_room = {str(r.get('LocationID', '')).strip().upper():
                    room_names.get(str(r.get('parent_id') or '').strip().upper(), '')
                    for r in loc_list if _is_printer_row(r)}
    ordered = sorted(printer_map.items(),
                     key=lambda kv: (_pm_position((kv[1] or {}).get('position', 0)),
                                     str(kv[0]).strip().upper()))
    created = []
    for loc_id, info in ordered:
        key = str(loc_id).strip().upper()
        if not key or key in existing:
            continue
        prefix = key.split('-', 1)[0] if '-' in key else key
        if prefix not in printer_ids:
            continue
        name = str((info or {}).get('printer_name', '') or '').strip()
        pos = _pm_position((info or {}).get('position', 0))
        loc_list.append({
            'LocationID': key,
            'Location': printer_room.get(prefix, ''),
            'Device Identifier': '',
            'Device Type': '',
            'Type': 'Tool Head',
            'Order': str(pos + 1),
            'Row': '',
            'Max Spools': '1',
            'Name': f"{name} Tool Head {pos + 1}" if name else key,
            'Label Printed': 'No',
            'parent_id': prefix,
        })
        existing.add(key)
        created.append(key)
    return loc_list, created


def remove_unused_toolhead_rows(loc_list, removed_ids):
    """Drop the Location row of each toolhead the Settings editor just removed,
    so the Location Manager stays in step. Callers pass only ids the referential
    guard cleared (no spools, no dryer-box binding). A row is kept when it isn't
    a plain toolhead row, when it is a Printer row, or when another row is
    parented under it (a single-slot box, a sub-location). Returns
    ``(loc_list, removed_row_ids)``; does not persist.
    """
    if not isinstance(loc_list, list) or not removed_ids:
        return loc_list, []
    targets = {str(i).strip().upper() for i in removed_ids if str(i).strip()}
    parents = {str(r.get('parent_id') or '').strip().upper()
               for r in loc_list if isinstance(r, dict)}
    dropped = []
    kept = []
    for row in loc_list:
        lid = str(row.get('LocationID', '')).strip().upper() if isinstance(row, dict) else ''
        if (lid in targets
                and str(row.get('Type', '')).strip() in TOOLHEAD_TYPES
                and lid not in parents):
            dropped.append(lid)
            continue
        kept.append(row)
    if dropped:
        loc_list[:] = kept
    return loc_list, dropped


def printer_owning_toolhead(loc_list, toolhead_id):
    """LocationID of the Printer row whose toolheads[] lists ``toolhead_id``
    (case-insensitive), or None."""
    want = str(toolhead_id or '').strip().upper()
    if not want:
        return None
    for row in (loc_list or []):
        if not _is_printer_row(row):
            continue
        for entry in (row.get('toolheads') or []):
            if isinstance(entry, dict) and str(entry.get('location_id', '')).strip().upper() == want:
                return str(row.get('LocationID', '')).strip().upper()
    return None


def register_toolhead_on_printer(loc_list, toolhead_row, join=True):
    """The Location-Manager half of the toolhead sync: a toolhead-type row whose
    parent is a Printer row joins that printer's ``toolheads[]`` — but only when
    its slicer tool number is unambiguous, because a head's ``position`` is the
    tool index the print deduct bills by (a wrong one charges the wrong spool).
    Unambiguous means the id is ``<printer id>-<n>`` (n ≥ 1; the Settings editor
    groups toolheads by that prefix), the printer's existing ``<id>-<m>`` heads
    all sit at position m-1, and position n-1 is free. Anything else is left to
    the Settings editor, with a warning for the user.

    Returns ``(printer_id, warning)``: the printer's LocationID when the head was
    added, else None, plus a user-facing warning when it could not be. A row
    that isn't a toolhead under a Printer, or is already listed, is (None, None).
    Does not persist. `join=False` never adds one: it only says that the printer
    doesn't list it (Group 71's review: a head whose Type was typed by hand).
    """
    if not isinstance(toolhead_row, dict):
        return None, None
    if str(toolhead_row.get('Type', '')).strip() not in TOOLHEAD_TYPES:
        return None, None
    th = str(toolhead_row.get('LocationID', '')).strip().upper()
    printer = find_printer_row(loc_list, toolhead_row.get('parent_id'))
    if not th or printer is None or printer_owning_toolhead(loc_list, th):
        return None, None
    pid = str(printer.get('LocationID', '')).strip().upper()
    heads = list(printer.get('toolheads') or [])
    manual = (f"{th} isn't on printer {pid}'s toolhead list yet, so printer status, "
              f"feeds and print deducts won't see it — add it in ⚙️ Settings → Toolheads "
              f"with its tool number.")
    if not join:
        return None, manual
    suffix = th[len(pid) + 1:] if th.startswith(pid + '-') else ''
    if not suffix.isdigit() or int(suffix) < 1:
        return None, manual + f" (Automatic only for ids like {pid}-1, {pid}-2, …)"
    position = int(suffix) - 1
    used = set()
    for entry in heads:
        if not isinstance(entry, dict):
            continue
        eid = str(entry.get('location_id', '')).strip().upper()
        epos = _pm_position(entry.get('position', 0))
        esuffix = eid[len(pid) + 1:] if eid.startswith(pid + '-') else ''
        if esuffix.isdigit() and epos != int(esuffix) - 1:
            return None, manual
        used.add(epos)
    if position in used:
        return None, manual
    heads.append({'location_id': th, 'position': position})
    printer['toolheads'] = heads
    return pid, None


# Recorded printer→room mapping (L271 plan, Derek 2026-06-03). Used ONLY as a
# fallback when a printer's room can't be auto-derived from a toolhead child's
# Location field — e.g. CORE1 is a dual-role printer with no toolhead children
# and no Location of its own. XL is here too as a belt-and-suspenders, but it
# auto-derives from its XL-* toolheads ("Living Room" → LR).
PRINTER_ROOM_OVERRIDES = {"XL": "LR", "CORE1": "CR"}


def _immediate_parent_from_rows(loc_id, existing_upper):
    """The IMMEDIATE parent of a LocationID = the longest dash-trimmed prefix
    that exists as a real on-disk row. ``CR-CT-1-R1`` → ``CR-CT-1`` (a real
    cart) rather than the flat first-segment ``CR``. Returns None when no
    ancestor prefix is a row (caller falls back to the flat first-segment so a
    PM/PJ/TST box keeps pointing at its virtual-room prefix).
    """
    s = str(loc_id or '').strip().upper()
    if '-' not in s:
        return None
    parts = s.split('-')
    for i in range(len(parts) - 1, 0, -1):
        cand = '-'.join(parts[:i])
        if cand in existing_upper:
            return cand
    return None


def immediate_parent_for(loc_id, loc_list=None):
    """Public: the IMMEDIATE parent_id for a LocationID against the current
    on-disk rows — the longest existing-row prefix, falling back to the flat
    first-segment when no ancestor row exists. Used by api_save_location so a
    freshly created/edited row carries its immediate parent right away (not
    only after the next startup migration). Pass loc_list with the row's own
    (old) id excluded so an edit can't make a row its own parent.
    """
    if loc_list is None:
        loc_list = load_locations_list()
    existing_upper = {
        str(r.get('LocationID', '')).strip().upper()
        for r in loc_list
        if isinstance(r, dict) and str(r.get('LocationID', '')).strip()
    }
    return _immediate_parent_from_rows(loc_id, existing_upper) or location_prefix(loc_id)


def _derive_printer_room(printer_row, loc_list, room_by_name):
    """Best-effort room LocationID for a Printer row. Order:
      1. the printer's own `Location` field matched to a Room row's Name;
      2. a toolhead child's `Location` field (XL-* carry "Living Room" → LR);
      3. the recorded PRINTER_ROOM_OVERRIDES fallback (CORE1 → CR).
    Returns None when nothing resolves (caller leaves parent_id unchanged + warns).
    """
    pid = str(printer_row.get('LocationID', '')).strip().upper()

    own_loc = str(printer_row.get('Location', '')).strip().upper()
    if own_loc and own_loc in room_by_name:
        return room_by_name[own_loc]

    for r in loc_list:
        if not isinstance(r, dict):
            continue
        if str(r.get('Type', '')).strip() not in TOOLHEAD_TYPES:
            continue
        rid = str(r.get('LocationID', '')).strip().upper()
        if not rid.startswith(pid + '-'):
            continue
        loc = str(r.get('Location', '')).strip().upper()
        if loc and loc in room_by_name:
            return room_by_name[loc]

    return PRINTER_ROOM_OVERRIDES.get(pid)


def migrate_immediate_parent_ids_if_needed(loc_list):
    """L271 Phase 3.5: re-derive every row's `parent_id` from the flat
    first-segment (Phase 1A/2.5) to its IMMEDIATE parent, and nest printers
    under their room — so the tree is genuinely multi-level (room→printer→
    toolhead, cart→cart-rows) instead of flat-2-level.

    - Non-printer row → `_immediate_parent_from_rows(lid)` (longest on-disk
      prefix), falling back to the flat first-segment when no ancestor row
      exists (keeps PM/PJ/TST boxes on their virtual-room prefix).
    - Printer row (`Type:"Printer"`) → its room via `_derive_printer_room`.
      A resolved room with no on-disk Room row is rejected (warn, leave as-is).
    - **Idempotent + respects operator overrides:** a row is re-parented ONLY
      when its current `parent_id` still equals its OLD default
      (`location_prefix`, i.e. the flat value the earlier
      migrations wrote) AND the new target differs. A row already at its
      immediate target, or carrying a deliberate value that differs from both,
      is left untouched. So the 2nd boot is a no-op (changed=False), and a hand
      re-parent is never clobbered. A pre-1A row with no `parent_id` key at all
      gets the immediate target outright.

    Returns (mutated_list, changed_bool). Pure locations.json transform.
    """
    if not isinstance(loc_list, list):
        return loc_list, False

    existing_upper = {
        str(r.get('LocationID', '')).strip().upper()
        for r in loc_list
        if isinstance(r, dict) and str(r.get('LocationID', '')).strip()
    }
    room_by_name = {}
    for r in loc_list:
        if isinstance(r, dict) and str(r.get('Type', '')).strip().lower() == 'room':
            nm = str(r.get('Name', '')).strip().upper()
            rid = str(r.get('LocationID', '')).strip().upper()
            if nm and rid:
                room_by_name.setdefault(nm, rid)

    changed = False
    for row in loc_list:
        if not isinstance(row, dict):
            continue
        lid = str(row.get('LocationID', '')).strip()
        if not lid:
            continue

        if str(row.get('Type', '')).strip().lower() == 'printer':
            target = _derive_printer_room(row, loc_list, room_by_name)
            # Review fix #6: leave parent_id unchanged when the room can't be
            # resolved (None) OR resolves to a non-existent row. Without the
            # `target is None` arm, a DASHED printer id carrying the flat default
            # (e.g. an imported 'LR-P1' with parent_id='LR') would fall through
            # and get orphaned to None. dash-free printers (XL/CORE1) are
            # unaffected (their old_default is already None).
            if target is None or target not in existing_upper:
                state.logger.warning(
                    f"⚠️ Printer {lid}: room could not be resolved to an on-disk Room row "
                    f"(target={target!r}); leaving parent_id unchanged."
                )
                continue
        else:
            target = _immediate_parent_from_rows(lid, existing_upper) or location_prefix(lid)

        old_default = location_prefix(lid)  # the flat value Phase 1A/2.5 wrote

        if 'parent_id' not in row:
            # Pre-1A row that never got backfilled — set the immediate target now.
            row['parent_id'] = target
            changed = True
            state.logger.info(f"🪜 parent_id set (immediate): {lid} → {target!r}")
            continue

        cur = row.get('parent_id')
        cur_norm = None if cur in (None, '') else str(cur).strip().upper()

        # Only re-derive rows still carrying the OLD flat default; respect overrides.
        if cur_norm == old_default and cur_norm != target:
            row['parent_id'] = target
            changed = True
            state.logger.info(f"🪜 Re-parented {lid}: {cur_norm!r} → {target!r}")

    return loc_list, changed


# --- L271 Phase 5: shelf grouping (Room → Wall → Row → Shelf) ----------------

_WALL_DIRECTIONS = {'N': 'North', 'S': 'South', 'E': 'East', 'W': 'West'}


def _decode_wall_segment(seg):
    """``WLN`` → ``"Wall North"`` (the shelf-label scheme). Returns None for a
    segment that isn't a WL[NSEW] wall code, so callers can tell wall segments
    apart from rows/sections."""
    s = str(seg or '').strip().upper()
    if len(s) == 3 and s.startswith('WL') and s[2] in _WALL_DIRECTIONS:
        return f"Wall {_WALL_DIRECTIONS[s[2]]}"
    return None


def _is_wall_segment(seg):
    return _decode_wall_segment(seg) is not None


def _is_row_segment(seg):
    """``R1`` / ``R12`` — an ``R`` followed by digits."""
    s = str(seg or '').strip().upper()
    return len(s) >= 2 and s.startswith('R') and s[1:].isdigit()


def _name_before_token(name, token):
    """Friendly name truncated just before the first standalone-word ``token``.
    ``("Computer Room Wall North Row 1 Section 1", "Row")`` → ``"Computer Room
    Wall North"``. Faithfully reuses the operator's own wording and is robust to
    a trailing Section-number typo (the cut happens before it). Returns '' when
    the token isn't present as a whole word."""
    out = []
    for w in str(name or '').split():
        if w.lower() == str(token).lower():
            return ' '.join(out)
        out.append(w)
    return ''


def migrate_shelf_grouping_rows_if_needed(loc_list):
    """L271 Phase 5: build the **Room → Wall Shelf → Row → Section** hierarchy
    from the flat shelf-section rows.

    A section LocationID follows ``ROOM-WALL-ROW-SECTION`` (e.g. ``CR-WLN-R1-SC1``:
    room CR, wall WLN, row R1, section SC1). The Wall Shelf (``CR-WLN``) and Row
    (``CR-WLN-R1``) levels live ONLY in the ID string — no row exists for them —
    so every section lands flat on the room. This migration:
      1. CREATES the missing Wall Shelf + Row grouping rows (``Max Spools`` ``"0"``,
         structural — they hold no spools), with Names derived from each section's
         own friendly Name (typo-robust truncation) + a decoded-segment fallback;
      2. RETYPES each matching section leaf to ``Section`` (it's where a spool
         actually sits) — folding the pre-rename ``Shelf`` leaves and the
         pre-rename ``Wall`` grouping rows onto the canonical Types;
      3. RE-POINTS each section's ``parent_id`` at its Row row,
    so the renderer draws the full Room → Wall Shelf → Row → Section tree. No
    renderer/occupancy change is needed — Phase 3.5 already nests arbitrary depth.

    **Self-contained + order-independent** (sets section ``parent_id`` itself → a
    fixpoint for ``migrate_immediate_parent_ids_if_needed`` too). **Generic** (ids
    + Names from each section's own segments/Name — works on dev R1 + prod R1+R2).
    Only leaf rows matching ``WALL=WL[NSEW]`` + ``ROW=R<n>`` are touched; any other
    Shelf/Section id is left flat (logged). **Idempotent + respects operator
    overrides:** skips creating an existing grouping row, only retypes when the
    Type actually differs, and only re-points a section still on its flat default.
    2nd boot → no-op (changed=False).

    Returns (mutated_list, changed_bool). Pure locations.json transform.
    """
    if not isinstance(loc_list, list):
        return loc_list, False

    existing_upper = {
        str(r.get('LocationID', '')).strip().upper()
        for r in loc_list
        if isinstance(r, dict) and str(r.get('LocationID', '')).strip()
    }
    # Track Type + Name per id (updated as we synthesize/retype) so we never
    # (a) treat a pre-existing NON-grouping row at a Wall/Row id as usable, nor
    # (b) re-point a section under one, and so the Row-name fallback can resolve
    # a Wall's friendly name.
    type_by_id, name_by_id = {}, {}
    for r in loc_list:
        if not isinstance(r, dict):
            continue
        rid = str(r.get('LocationID', '')).strip().upper()
        if rid:
            type_by_id[rid] = str(r.get('Type', '')).strip()
            name_by_id[rid] = str(r.get('Name', '')).strip()
    room_name_by_id = {
        rid: name_by_id[rid] for rid, t in type_by_id.items() if t.lower() == 'room'
    }

    # Section LEAVES = rows whose Type is Section (or the pre-rename alias Shelf).
    sections = [
        r for r in loc_list
        if isinstance(r, dict) and str(r.get('Type', '')).strip() in _SECTION_TYPE_ALIASES
    ]

    def _wall_collision(wid):
        # A real row owns the wall id but it isn't a (legacy/current) Wall Shelf.
        return wid in type_by_id and type_by_id[wid] not in _WALL_TYPE_ALIASES

    def _row_collision(rid):
        return rid in type_by_id and type_by_id[rid] != ROW_TYPE

    def _matches(sh):
        parts = str(sh.get('LocationID', '')).strip().split('-')
        return len(parts) >= 4 and _is_wall_segment(parts[1]) and _is_row_segment(parts[2])

    # Pass 1 — collect the Wall Shelf/Row grouping rows implied by the section ids.
    want_walls = {}   # CR-WLN  -> {'parent','sample','wall_seg','room'}
    want_rows = {}    # CR-WLN-R1 -> {'parent','sample','row_seg'}
    for sh in sections:
        lid = str(sh.get('LocationID', '')).strip()
        parts = lid.split('-')
        if len(parts) < 4:
            continue
        room, wall, row = parts[0].upper(), parts[1], parts[2]
        if not _is_wall_segment(wall) or not _is_row_segment(row):
            state.logger.info(
                f"📐 {lid} doesn't match ROOM-WALL-ROW-SECTION — left flat under {room}."
            )
            continue
        wall_id = f"{room}-{wall}".upper()
        row_id = f"{room}-{wall}-{row}".upper()
        if _wall_collision(wall_id) or _row_collision(row_id):
            state.logger.warning(
                f"⚠️ {lid}: grouping id collides with an existing non-grouping row "
                f"({wall_id if _wall_collision(wall_id) else row_id}) — left flat."
            )
            continue
        want_walls.setdefault(wall_id, {
            'parent': room, 'sample': str(sh.get('Name', '')).strip(),
            'wall_seg': wall, 'room': room,
        })
        want_rows.setdefault(row_id, {
            'parent': wall_id, 'sample': str(sh.get('Name', '')).strip(),
            'row_seg': row,
        })

    changed = False

    # Pass 2a — Wall Shelf rows: create if missing, else normalize a legacy 'Wall'.
    for wall_id, info in sorted(want_walls.items()):
        if wall_id in existing_upper:
            existing_row = next((r for r in loc_list if isinstance(r, dict)
                                 and str(r.get('LocationID', '')).strip().upper() == wall_id), None)
            if existing_row is not None and str(existing_row.get('Type', '')).strip() != WALL_TYPE:
                existing_row['Type'] = WALL_TYPE  # 'Wall' → 'Wall Shelf'
                type_by_id[wall_id] = WALL_TYPE
                changed = True
                state.logger.info(f"🧱 Retyped Wall Shelf grouping row {wall_id}")
            continue
        name = _name_before_token(info['sample'], 'Row')
        if not name:
            rn = room_name_by_id.get(info['room'], info['room'])
            decoded = _decode_wall_segment(info['wall_seg']) or info['wall_seg']
            name = f"{rn} {decoded}".strip()
        loc_list.append({
            'LocationID': wall_id, 'Name': name, 'Type': WALL_TYPE,
            'Max Spools': '0', 'parent_id': info['parent'].upper(),
        })
        existing_upper.add(wall_id)
        type_by_id[wall_id] = WALL_TYPE
        name_by_id[wall_id] = name
        changed = True
        state.logger.info(f"🧱 Created Wall Shelf grouping row {wall_id} ('{name}')")

    # Pass 2b — create missing Row rows (parent = wall).
    for row_id, info in sorted(want_rows.items()):
        if row_id in existing_upper:
            continue
        name = _name_before_token(info['sample'], 'Section')
        if not name:
            wall_name = name_by_id.get(info['parent']) or info['parent']
            n = info['row_seg'].upper().lstrip('R')
            name = f"{wall_name} Row {n}".strip()
        loc_list.append({
            'LocationID': row_id, 'Name': name, 'Type': ROW_TYPE,
            'Max Spools': '0', 'parent_id': info['parent'].upper(),
        })
        existing_upper.add(row_id)
        type_by_id[row_id] = ROW_TYPE
        name_by_id[row_id] = name
        changed = True
        state.logger.info(f"🪜 Created Row grouping row {row_id} ('{name}')")

    # Pass 3 — retype each section leaf to 'Section' and re-point it at its Row.
    # NOTE: the re-point override guard treats "operator set parent_id back to the
    # Room" the same as "never migrated" (both == old_default), so a deliberate
    # flatten is re-nested next boot — benign (resolve_room returns the same Room).
    for sh in sections:
        if not _matches(sh):
            continue
        # Retype the leaf (Shelf → Section) regardless of where it's parented.
        if str(sh.get('Type', '')).strip() != SECTION_TYPE:
            sh['Type'] = SECTION_TYPE
            changed = True
        parts = str(sh.get('LocationID', '')).strip().split('-')
        row_id = f"{parts[0]}-{parts[1]}-{parts[2]}".upper()
        if type_by_id.get(row_id) != ROW_TYPE:
            continue  # never nest under a colliding foreign-Type row
        lid = str(sh.get('LocationID', '')).strip()
        cur = sh.get('parent_id')
        cur_norm = None if cur in (None, '') else str(cur).strip().upper()
        old_default = location_prefix(lid)
        if cur_norm in (None, old_default) and cur_norm != row_id:
            sh['parent_id'] = row_id
            changed = True
            state.logger.info(f"🪜 Nested section {lid}: {cur_norm!r} → {row_id!r}")

    return loc_list, changed


def is_printer_sentinel(target):
    """True if `target` is a `PRINTER:<id>` sentinel slot_target."""
    if not isinstance(target, str):
        return False
    return target.strip().upper().startswith('PRINTER:')


# Said after a slot and what it feeds: a Save FCC refuses, and one that keeps such a feed.
NO_SUCH_FEED = "not a toolhead FCC knows (pick another, or None)"


def validate_slot_targets(slot_targets, loc_list, printer_map):
    """Return a list of (slot, target, reason) tuples for any invalid
    entries. Empty list means the mapping is valid.

    Rules:
      - A non-null/non-empty target must either be a known LocationID whose
        Type is a toolhead type AND is registered in printer_map, OR a
        `PRINTER:<id>` sentinel whose <id> matches a known printer prefix.
    """
    if not isinstance(slot_targets, dict):
        return [("*", slot_targets, "slot_targets must be an object")]

    errors = []
    loc_map = {
        str(r.get('LocationID', '')).strip().upper(): r
        for r in loc_list if isinstance(r, dict)
    }
    printer_prefixes = _known_printer_prefixes(printer_map)
    for slot, target in slot_targets.items():
        if target in (None, '', 'null', 'None'):
            continue  # unassigned — valid

        if is_printer_sentinel(target):
            suffix = str(target).strip().upper().split(':', 1)[1]
            if not suffix:
                errors.append((str(slot), target, "PRINTER: sentinel missing id"))
            elif suffix not in printer_prefixes:
                errors.append((str(slot), target, NO_SUCH_FEED))
            continue

        tgt_norm = str(target).strip().upper()
        row = loc_map.get(tgt_norm)
        if not row:
            errors.append((str(slot), target, NO_SUCH_FEED))
            continue
        # Accept toolhead-typed rows AND dual-role Printer rows (Core One). The
        # printer_map membership check below is the real gate: a non-dual-role
        # Printer PARENT row (e.g. XL, whose load targets are XL-1..XL-5) is
        # absent from printer_map and still gets rejected there with a clearer
        # reason, while CORE1 (registered in printer_map as its own position)
        # passes. Mirrors perform_smart_move's is_toolhead, which already
        # treats 'Printer' as a valid deploy target.
        if row.get('Type') not in TOOLHEAD_TYPES and row.get('Type') != PRINTER_ROW_TYPE:
            errors.append((str(slot), target, f"type '{row.get('Type')}' is not a toolhead"))
            continue
        if tgt_norm not in {k.upper() for k in printer_map.keys()}:
            errors.append((str(slot), target, NO_SUCH_FEED))
    return errors


def dryer_box_feeds(rows, loc_id):
    """The Dryer Box `loc_id` among `rows`: {"slot_targets": what each slot feeds, "slot_order":
    'ltr' or 'rtl'}. None when it isn't there, or isn't a Dryer Box."""
    _, row = _find_location(rows, loc_id)
    if not row or row.get('Type') != DRYER_BOX_TYPE:
        return None
    extra = row.get('extra')
    order = str(extra.get('slot_order') or '').strip().lower() if isinstance(extra, dict) else ''
    return {"slot_targets": bindings_from_row(row), "slot_order": order if order in ('ltr', 'rtl') else 'ltr'}


def get_dryer_box_bindings(loc_id):
    """What each slot of a dryer box feeds: {} when none feeds anything, None when loc_id isn't a
    Dryer Box, or FCC couldn't read the locations file (load_locations_checked tells them apart)."""
    box = dryer_box_feeds(load_locations_list(), loc_id)
    return box and box["slot_targets"]


def get_dryer_box_slot_order(loc_id):
    """The render order of a dryer box's slot grid ('ltr' or 'rtl'); None as get_dryer_box_bindings."""
    box = dryer_box_feeds(load_locations_list(), loc_id)
    return box and box["slot_order"]


def set_dryer_box_slot_order(loc_id, order):
    """Persist a dryer box's slot render order ('ltr' or 'rtl'). Returns
    (ok_bool, msg_or_none). A refusal's msg is a sentence a person reads: the
    Feeds section shows it and the route logs it (Group 67.3: a refused save was
    silent, and looked applied until a reload)."""
    order = str(order or '').strip().lower()
    if order not in ('ltr', 'rtl'):
        if not order:
            return False, "No slot order was sent (it is ltr or rtl), so nothing was saved."
        shown = order if len(order) <= 40 else order[:40] + "…"
        return False, f"'{shown}' isn't a slot order (it is ltr or rtl), so nothing was saved."
    with locations_write_lock():
        forget_read_failure()
        try:
            loc_list = load_locations_list()
        except LocationsCorruptError:
            return False, (f"Couldn't read the locations file (it isn't valid JSON: hub.log says "
                           f"where), so {loc_id}'s slot order wasn't saved.")
        if last_read_failed():
            return False, (f"Couldn't read the locations file, so {loc_id}'s slot order wasn't "
                           f"saved. Try again in a moment.")
        idx, row = _find_location(loc_list, loc_id)
        if idx is None:
            return False, f"There is no location {loc_id} in FCC, so its slot order wasn't saved."
        if row.get('Type') != DRYER_BOX_TYPE:
            kind = str(row.get('Type') or '').strip()
            if kind:
                return False, (f"{loc_id}'s Type is {kind}, not Dryer Box, so it has no slot order "
                               f"to save.")
            return False, f"{loc_id} has no Type, so it isn't a Dryer Box and has no slot order to save."
        extra = dict(row.get('extra') or {})
        extra['slot_order'] = order
        row['extra'] = extra
        loc_list[idx] = row
        # Group 38 follow-up — propagate the save result instead of discarding
        # it. `save_locations_list` returns False on the write-time orphan
        # guard, an atomic-write exception, or a verify-after-write that never
        # recovers. Returning True regardless is exactly how "✅ Saved N
        # binding(s)" came to be shown over an unchanged file.
        if not save_locations_list(loc_list):
            return False, (f"The save failed: FCC couldn't write the locations file, so {loc_id}'s "
                           f"slot order wasn't saved. hub.log says why.")
    return True, None


def _is_single_slot_dryer_box(row):
    """Group 20.2 — True if `row` is a Dryer Box with a Max Spools that parses to
    <= 1: the only boxes 20.2 auto-manages. Multi-slot boxes' slot_targets stay
    user config. A missing/unparseable Max Spools is treated as NOT single-slot
    (fail safe — don't auto-manage a box whose capacity we can't determine)."""
    if not isinstance(row, dict) or str(row.get('Type', '')).strip() != DRYER_BOX_TYPE:
        return False
    raw = str(row.get('Max Spools', '')).strip()
    if not raw:
        return False
    try:
        return int(raw) <= 1
    except (TypeError, ValueError):
        return False


def effective_slot(box_row, slot, occupants=1):
    """Group 42.2 — the slot a spool occupies in `box_row`, for comparing slots.

    A single-slot dryer box has one place, so a spool in it is in slot "1". FCC
    used to store that slot blank (a box-label scan sends no slot), which made a
    toolhead's Quick-Swap grid show an occupied PolyDryer as empty and made
    /api/quickswap answer quickswap_empty_slot. New writes store "1"; this reads
    a legacy blank slot as "1" too, but only while that spool is the box's sole
    occupant (Claude's call 20, g42-q5): a box FCC thinks holds two spools stays
    unsorted rather than one of them becoming "slot 1" at random. `occupants` is
    how many spools the caller sees in the box. Every other slot reads as is.

    One rule for every slot comparison (Bulk Move's feed check, Quick-Swap,
    Return, the eject's slot restore); Group 40 reuses it."""
    s = str(slot if slot is not None else '').strip().strip('"')
    if s in ('None', 'null'):
        s = ''
    if s or occupants != 1 or not _is_single_slot_dryer_box(box_row):
        return s
    return '1'


# --- How many spools a place holds, and who holds a slot (Group 63) ----------
# The move engine's one-spool and slot rules, moved here from logic.py so
# spoolman_api's refill edge (which can't import logic) reads them too; logic's
# old names delegate, so every caller keeps one rule. Pure: rows and reads in,
# answers out, no Spoolman.

def norm_slot(slot):
    """A slot as one comparable string: quotes and blanks stripped, 'None' /
    'null' read as no slot, and a number without leading zeros ('01' -> '1').
    Slots arrive as JSON ints, quoted Spoolman extras and scan text."""
    s = str(slot if slot is not None else '').strip().strip('"').strip()
    if s in ('None', 'null'):
        return ''
    return str(int(s)) if s.isdigit() else s


def is_lost_trail(value):
    """True when a spool's recorded source (`physical_source`) names Unknown, the
    lost list an audit parks spools on (Group 58). Unknown is never a home: a
    spool that leaves it gets no trail (logic._ghost_trail_from), and since Group
    69.4 a trail FCC wrote before that rule reads as no trail wherever a trail
    decides something or is shown: the eject (logic._eject_destination), Return
    (routes_bindings._return_plan / _return_choice), a re-scan onto the spool's
    own head, a place's list of spools (spoolman_api._build_location_match: no
    ghost row in the Unknown list) and the cards' "where it came from" (search,
    the scan buffer, a scan's answer). Any case, with or without JSON quotes or
    spaces round it. Nothing is written for it: the spool's next move replaces it."""
    return names_unknown(value)


def names_unknown(value):
    """True when a place id names Unknown, the lost list: UNKNOWN in any case, with
    or without JSON quotes or spaces round it. The one test behind is_lost_trail (a
    spool's recorded source) and, since Group 69.6c, Low stock's lost rule (a spool's
    own location, stock_report.lost)."""
    return str(value if value is not None else '').replace('"', '').strip().upper() == 'UNKNOWN'


def box_slot_claims(box_row, box_id, in_box, moving_ids):
    """Group 40.0e / 40.1 — who holds which slot of a multi-slot box, from one
    read of it (get_spools_at_location_detailed(_strict) items, or a bucket of
    them): the ONE reading the engine's auto-slot (step 3) and the slot
    picker's ⭐ share, so the two can't drift. Returns (claims, own_slot,
    ghost_slot):
      - `claims` {slot: [ids]}: the slots OTHER spools hold, directly or as the
        slot a deployed spool came from (the one slot rule, 42.2);
      - `own_slot`: the slot a moving spool sits in directly, else `ghost_slot`;
      - `ghost_slot`: the slot a moving spool was deployed from, which it still
        holds physically (putting it back there from its head is an unload)."""
    box = str(box_id or '').strip().strip('"').upper()
    moving = {str(s) for s in (moving_ids or ())}
    items = list(in_box or [])
    others = [item for item in items if str(item.get('id')) not in moving]
    claims = {}
    for item in others:
        s = norm_slot(effective_slot(box_row, item.get('slot', ''), occupants=len(others)))
        if s:
            claims.setdefault(s, []).append(item.get('id'))
    own_slot = next((norm_slot(item.get('slot', '')) for item in items
                     if str(item.get('id')) in moving and not item.get('is_ghost')
                     and str(item.get('location') or '').strip().strip('"').upper() == box), None)
    ghost_slot = next((norm_slot(item.get('slot', '')) for item in items
                       if str(item.get('id')) in moving and item.get('is_ghost')), None)
    return claims, (own_slot or ghost_slot), ghost_slot


def place_capacity(row):
    """How many spools a place holds by its Max Spools: Bulk Move's capacity rule
    (D3), whose 0 for a blank or unreadable value is no cap (a Room, a shelf, a cart)."""
    try:
        return int(str((row or {}).get('Max Spools', '0')).strip() or '0')
    except (TypeError, ValueError):
        return 0


def holds_one_spool_place(row):
    """A place that isn't a head and holds one spool: a single-slot dryer box (the
    20.2 rule, whose "0" counts too) or a row whose Max Spools is 1 (Bulk Move's
    capacity rule). An audit's Done (logic._audit_holds_one) and the refill edge's
    check of a one-spool place (Group 63.2) read it."""
    return _is_single_slot_dryer_box(row) or place_capacity(row) == 1


def head_holds_one_spool(loc_id, printer_map, rows_by_id):
    """The move engine's one-spool rule (step 2 and Smart Load; logic._holds_one_spool):
    a printer_map head, a toolhead-type row, or a Printer row that owns no head but
    itself (the dual-role Core One, or a one-slot printer not yet set up; hotfix
    2026-09-29). A multi-head Printer row (XL, RCOI) is not a deploy slot and holds
    any number of spools: a LOC:XL scan files them on XL itself. `rows_by_id` maps
    an upper-cased LocationID to its row."""
    lid = str(loc_id or '').strip().strip('"').upper()
    if not lid:
        return False
    if lid in (printer_map or {}):
        return True
    row = (rows_by_id or {}).get(lid)
    if not isinstance(row, dict):
        return False
    if row.get('Type') in TOOLHEAD_TYPES:
        return True
    if str(row.get('Type', '')).strip() != 'Printer':
        return False
    own_heads = [str(t.get('location_id', '')).strip().upper()
                 for t in (row.get('toolheads') or []) if isinstance(t, dict)]
    try:
        one_slot = int(str(row.get('Max Spools', '0')).strip() or '0') <= 1
    except (TypeError, ValueError):
        one_slot = True
    return one_slot and not any(h and h != lid for h in own_heads)


def known_room_of(loc_id, loc_list):
    """The Room `loc_id` really sits in according to the location tree, or ''.

    Where Smart Load sends a resident that has no saved home (Derek,
    2026-09-12: "if we have no history and the current location is accurate
    then ... the room it's located in. Otherwise unassigned is fine"), and the
    room a refilled spool that left a toolhead can be put in for now (Group
    63.1). resolve_room returns the TOP-LEVEL ancestor, which for a printer that
    is not nested in a room is the printer itself (XL-1 -> XL), and for an id
    with no row is a prefix guess, so only an actual Type "Room" row counts."""
    lid = str(loc_id or '').strip().upper()
    if not lid:
        return ""
    room = resolve_room(lid, loc_list=loc_list) or ""
    if not room or room == lid or room in PSEUDO_ROOM_PREFIXES:
        return ""
    row = next((r for r in (loc_list or [])
                if isinstance(r, dict) and str(r.get('LocationID', '')).strip().upper() == room), None)
    return room if row and row.get('Type') == 'Room' else ""


def attach_single_slot_box_to_toolhead(box_id, toolhead_id, steal=True):
    """Group 20.2 — bind a SINGLE-SLOT (`Max Spools <= 1`) dryer box's slot '1'
    to `toolhead_id` so the box follows its deployed spool onto the toolhead
    (feeds the Core One "missing box" notification for non-Core-One printers).
    Reuses the slot_targets model (no schema change). No-op unless `box_id` is a
    single-slot Dryer Box; idempotent (no write when already bound there).

    NOTE: this makes a single-slot box's slot binding LIFECYCLE-DRIVEN — it
    mirrors where the box's one spool is deployed (paired with
    detach_single_slot_box, which logic._release_single_slot_box calls when the
    box's own spool leaves the head by any path, Group 42.1). Returns
    (attached, detail).

    `steal=False` (Group 42 review) leaves a box that is bound to ANOTHER head
    where it is: the 42.6 follow and Undo's re-attach must never take a
    PolyDryer off the head its own spool runs on. A deploy keeps steal=True:
    its spool just left that box, so the box goes with it.
    """
    box_up = str(box_id or '').strip().upper()
    th_up = str(toolhead_id or '').strip().upper()
    if not box_up or not th_up:
        return False, "missing box or toolhead"
    with locations_write_lock():
        loc_list = load_locations_list()
        idx, row = _find_location(loc_list, box_up)
        if idx is None or not _is_single_slot_dryer_box(row):
            return False, "not a single-slot dryer box"
        # isinstance guards, not bindings_from_row: this writes the dict back, and
        # `dict("some string")` raised ValueError. A non-dict `extra` (or
        # `slot_targets`) carries nothing worth keeping, so it is replaced — the
        # migrate_feeder_map_if_needed precedent.
        _existing_extra = row.get('extra')
        extra = dict(_existing_extra) if isinstance(_existing_extra, dict) else {}
        _existing_targets = extra.get('slot_targets')
        targets = dict(_existing_targets) if isinstance(_existing_targets, dict) else {}
        _bound_now = str(targets.get('1') or '').strip().upper()
        if _bound_now == th_up:
            return True, "already attached"  # idempotent — skip the write
        if _bound_now and not steal:
            return False, f"attached to {_bound_now}"
        targets['1'] = th_up
        extra['slot_targets'] = targets
        row['extra'] = extra
        loc_list[idx] = row
        if not save_locations_list(loc_list):
            return False, "persist failed"
    return True, f"{box_up} slot 1 -> {th_up}"


def detach_single_slot_box(box_id, toolhead_id):
    """Group 42.1 — release ONE single-slot dryer box from `toolhead_id`: drop
    its slot '1' binding, only while that binding names this head.

    Derek's rule (2026-09-13): a single-slot box stays bound to a head until ITS
    OWN spool leaves that head, by any path; ejecting a different spool from the
    head no longer unbinds it. The caller knows "its own" from the leaving
    spool's trail (`physical_source`), so this is keyed on the box, never on the
    head. It replaces Group 20.2's `detach_single_slot_boxes_from_toolhead`,
    which unbound EVERY single-slot box on the head whichever spool left.

    Keeps the `slot_targets` key (as `{}`): `dryer_bindings_are_authoritative`
    reads its presence (Group 46.4). Returns True when it released the box;
    False when it isn't a single-slot box, isn't bound to that head, or the
    save failed."""
    box_up = str(box_id or '').strip().strip('"').upper()
    th_up = str(toolhead_id or '').strip().strip('"').upper()
    if not box_up or not th_up:
        return False
    with locations_write_lock():
        loc_list = load_locations_list()
        idx, row = _find_location(loc_list, box_up)
        if idx is None or not _is_single_slot_dryer_box(row):
            return False
        # A non-dict `extra` or `slot_targets` holds no binding to drop.
        _existing_extra = row.get('extra')
        if not isinstance(_existing_extra, dict):
            return False
        targets = _existing_extra.get('slot_targets')
        if not isinstance(targets, dict) or str(targets.get('1', '')).strip().upper() != th_up:
            return False
        extra = dict(_existing_extra)
        extra['slot_targets'] = {k: v for k, v in targets.items() if str(k) != '1'}
        row['extra'] = extra
        loc_list[idx] = row
        if not save_locations_list(loc_list):
            return False
    return True


def set_dryer_box_bindings(loc_id, slot_targets, printer_map):
    """Validate + persist per-slot bindings for a dryer box.

    Returns (ok_bool, errors_list, warnings_list). Warnings don't block the
    save — they surface conditions the user should know about:
      - the same toolhead appearing on >1 slot within this box
      - the same toolhead already bound by a different dryer box (conflict)

    On success, errors_list is empty and extra.slot_targets is written.
    """
    # Group 38 follow-up — the whole load→validate→mutate→save cycle runs under
    # the write lock. Split into a private helper purely so the long body keeps
    # its indentation and the diff stays reviewable; the public name and
    # signature are unchanged.
    with locations_write_lock():
        return _set_dryer_box_bindings_locked(loc_id, slot_targets, printer_map)


def _set_dryer_box_bindings_locked(loc_id, slot_targets, printer_map):
    """Body of `set_dryer_box_bindings`. Caller MUST hold locations_write_lock()."""
    forget_read_failure()
    loc_list = load_locations_list()
    if last_read_failed():
        return False, [("*", loc_id, "couldn't read the locations file, so nothing was saved: try again in a moment")], []
    idx, row = _find_location(loc_list, loc_id)
    if idx is None:
        return False, [("*", loc_id, "location not found")], []
    if row.get('Type') != DRYER_BOX_TYPE:
        return False, [("*", loc_id, f"type '{row.get('Type')}' is not a Dryer Box")], []

    # A feed the slot had already stays, whatever became of its toolhead: it is no reason to refuse
    # the box's other slots.
    stored = bindings_from_row(row)
    errors, warnings = [], []
    for slot, target, reason in validate_slot_targets(slot_targets, loc_list, printer_map):
        had = slot != '*' and str(target).strip().upper() == str(stored.get(slot) or '').strip().upper()
        (warnings if had else errors).append((slot, target, reason))
    if errors:
        return False, errors, []

    # Build the cleaned map up front so we can analyse it for warnings.
    clean = {}
    for slot, target in slot_targets.items():
        if target in (None, '', 'null', 'None'):
            continue
        clean[str(slot)] = str(target).strip().upper()

    # 1) Same toolhead appearing on multiple slots within this box.
    reverse = {}
    for slot, target in clean.items():
        reverse.setdefault(target, []).append(slot)
    for target, slots in reverse.items():
        if len(slots) > 1 and not is_printer_sentinel(target):
            warnings.append((
                ",".join(sorted(slots)), target,
                f"multiple slots in this box bind to {target} (possible duplicate)"
            ))

    # 2) Same toolhead already bound by a different dryer box. Printer-pool
    # sentinels are exempt — multiple boxes can legitimately feed the same
    # printer's staging pool without conflicting on any physical toolhead.
    my_id_up = str(loc_id).strip().upper()
    for other in loc_list:
        if not isinstance(other, dict) or other.get('Type') != DRYER_BOX_TYPE:
            continue
        if str(other.get('LocationID', '')).strip().upper() == my_id_up:
            continue
        # The guarded reader: a malformed OTHER box used to 500 this save.
        other_targets = bindings_from_row(other)
        for other_slot, other_target in other_targets.items():
            other_up = str(other_target or '').strip().upper()
            if other_up and other_up in reverse and not is_printer_sentinel(other_up):
                warnings.append((
                    reverse[other_up][0], other_up,
                    f"already bound by {other.get('LocationID') or 'a box with no LocationID'} slot {other_slot}"
                ))

    # isinstance, not `or {}`: `dict("some string")` raised ValueError. A non-dict
    # `extra` carries nothing worth keeping, so the save replaces it.
    _existing_extra = row.get('extra')
    extra = dict(_existing_extra) if isinstance(_existing_extra, dict) else {}
    extra['slot_targets'] = clean
    row['extra'] = extra
    loc_list[idx] = row
    # Group 38 follow-up — propagate the save result. This call used to be bare,
    # so a refused or unverified write still returned success and the UI happily
    # rendered "✅ Saved N binding(s)" over an unchanged file.
    if not save_locations_list(loc_list):
        return False, [("*", loc_id,
                        "save failed — locations.json was not written; see the "
                        "Activity Log / hub.log for the refusal reason")], warnings
    return True, [], warnings


def get_bindings_for_machine(printer_name, printer_map, loc_list=None):
    """Aggregate all (box, slot) → toolhead mappings that feed a given
    printer. Returns a dict shaped for /api/machine/<name>/toolhead_slots:

    {
      "printer_name": "🦝 XL",
      "toolheads": {
        "XL-1": [{"box": "PM-DB-XL-L", "slot": "1"}, ...],
        ...
      },
      "printer_pool": [
        {"box": "PM-DB-XL-L", "slot": "4"},  # PRINTER:XL sentinel slots
        ...
      ]
    }

    Toolheads with zero bindings get an empty list so the frontend can
    render "Link a slot…" placeholders without a separate lookup.

    `printer_pool` is the set of dryer-box slots bound to the
    `PRINTER:<id>` sentinel that affiliates with this printer (i.e. its
    LocationID prefix). Pool slots are staging/drying slots — they don't
    feed a specific toolhead, but Quick-Swap surfaces them so users can
    deposit buffered spools without leaving the toolhead view.
    `loc_list`: the locations, when the caller has read them.
    """
    if loc_list is None:
        loc_list = load_locations_list()
    # Collect every toolhead location ID that belongs to this printer.
    machine_toolhead_ids = [
        loc_id.upper() for loc_id, cfg in (printer_map or {}).items()
        if cfg.get('printer_name') == printer_name
    ]
    toolheads = {th_id: [] for th_id in machine_toolhead_ids}
    # The printer's PRINTER:<id> prefix matches every toolhead's prefix
    # (XL-1 / XL-2 / … all share "XL"). Mirror _known_printer_prefixes.
    machine_prefixes = {
        (th_id.split('-', 1)[0] if '-' in th_id else th_id)
        for th_id in machine_toolhead_ids
    }
    printer_pool = []
    for row in loc_list:
        if not isinstance(row, dict) or row.get('Type') != DRYER_BOX_TYPE:
            continue
        box_id = str(row.get('LocationID', '')).strip()
        # Group 42.5c: a single-slot box's binding is the 20.2 lifecycle (its
        # own spool is on that head), not a feed, so the grid labels it
        # "attached" and offers Unbind when that spool isn't there; 42.2's
        # slot-1 rule maps its lone blank-slot spool.
        single = _is_single_slot_dryer_box(row)
        for slot, target in bindings_from_row(row).items():
            if not target:
                continue
            target_up = target.strip().upper()
            if target_up in toolheads:
                entry = {"box": box_id, "slot": slot}
                if single:
                    entry["single_slot"] = True
                toolheads[target_up].append(entry)
                continue
            if is_printer_sentinel(target_up):
                suffix = target_up.split(':', 1)[1]
                if suffix in machine_prefixes:
                    printer_pool.append({"box": box_id, "slot": slot})
    return {
        "printer_name": printer_name,
        "toolheads": toolheads,
        "printer_pool": printer_pool,
    }