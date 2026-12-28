import html
import logging
import re
import sys
import threading
import time
from logging.handlers import RotatingFileHandler

# --- GLOBAL STATE ---
UNDO_STACK = []
RECENT_LOGS = []
# Each Activity Log entry's `ts` (Group 62.7d): epoch milliseconds, strictly
# increasing across entries, so the 📡 pill can count the lines newer than the
# last one seen. Its 'HH:MM:SS' text compared as text, so after midnight a line
# earlier than the last-seen time never raised the pill. Re-entrant: add_log_entry
# holds it across a line's stamp and its insert (the review of Group 62).
_LAST_LOG_TS = 0
_LOG_TS_LOCK = threading.RLock()
ACKNOWLEDGED_FILABRIDGE_ERRORS = set()

# --- PERSISTENT STATE ---
# Stores the active Buffer and Queue for cross-window persistence
GLOBAL_BUFFER = []
GLOBAL_QUEUE = []

# --- AUDIT STATE ---
# Stores the current audit session
AUDIT_SESSION = {
    "active": False,
    # Names this audit (Group 58). Unique across restarts: logic.new_audit_id,
    # set when the audit starts in api_identify_scan.
    "audit_id": None,
    "location_id": None,
    "expected_items": [], # Spool IDs whose own location is exactly this place
    "scanned_items": [],  # Every spool ID scanned, on the list or not
    "rogue_items": [],    # Extras: scanned here, filed elsewhere ("Extra" on screen)
    "trail_items": [],    # Scanned here, loaded on a head from this very place
    # str(spool id) -> the row /api/audit_session draws, stored at the scan,
    # so a poll reads no Spoolman and a blip can't blank a tile.
    "rows": {},
    "start_note": "",     # What this audit doesn't check (the places inside it)
    # The label side of a found spool (Group 58.2).
    "last_found": None,   # The spool ID "Needs a label" acts on
    "found_by": {},       # str(spool id) -> logic.AUDIT_FOUND_BY_LABEL / AUDIT_FOUND_NO_LABEL
    # str(spool id) -> the label status a mark in this audit replaced (False or
    # None): what "undo that" puts back, and nothing else can.
    "label_flagged": {},
    # Idle-timeout watchdog. Updated on every audit-mode scan and on
    # audit start. logic.check_audit_idle_timeout() ends the session when
    # stale, so a closed tab or a crashed browser can't leave the panel
    # auto-opening on every later dashboard load. (The session lives in
    # this process only: a restart ends it, and leaves no trace of it.)
    "last_activity_ts": 0.0,
}

# How the last audit ended (Group 58): None, or {id, why, location}, `why` being
# done, cancel or idle. Written by logic._end_audit and kept past reset_audit and
# past the next audit's start: a heartbeat's `audit_end` is how a page that
# believed an audit was running learns why it no longer is. None after a restart
# is itself the answer: a page still believing in an audit lost it to the restart.
AUDIT_LAST_END = None

# Audit auto-cancel threshold. 30 minutes is long enough that someone
# can pause mid-audit to physically chase a spool down without losing
# the session, but short enough that an abandoned audit doesn't haunt
# the dashboard indefinitely.
AUDIT_IDLE_TIMEOUT_SECONDS = 30 * 60

# --- BULK MOVE STATE (L298 Phase 2) ---
# The scan-driven "move everything from A to B" session. Mirrors AUDIT_SESSION
# deliberately (same in-place-mutation discipline, same lazy idle watchdog) so
# the two scan modes behave identically from the user's side.
#
# `stage` is the state machine the deck QR shapeshifts against:
#   idle           - no session (active=False)
#   awaiting_source- armed; the next location scan captures the SOURCE
#   awaiting_dest  - source captured; the next location scan captures the DEST
#   preview        - both captured + a dry-run tally computed; waits for an
#                    EXPLICIT commit (CMD:DONE / button). Scanning a dest never
#                    auto-commits — a bulk move is too destructive to fire on a
#                    stray scan.
BULK_MOVE_SESSION = {
    "active": False,
    "stage": "idle",
    "source_id": None,
    "dest_id": None,
    # Dry-run tally rendered by the preview panel: {movable:[], skipped:[], blocked:str|None}
    "preview": None,
    "last_activity_ts": 0.0,
}

# Same 30-minute rationale as the audit watchdog: long enough to walk away and
# physically gather spools, short enough that an abandoned session can't leave a
# stale source armed for the next person's dest scan.
BULK_MOVE_IDLE_TIMEOUT_SECONDS = 30 * 60

# --- LOGGING SETUP ---
logger = logging.getLogger("InventoryHub")
logger.setLevel(logging.INFO)

# Console Output
c_handler = logging.StreamHandler(sys.stdout)
c_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
logger.addHandler(c_handler)

# File Output. delay=True (Group 45.9): the file is opened at the first log line,
# not at import, so importing this module (every host test run, every script)
# creates no hub.log in whatever the working directory is.
# 20 files of 5 MB, 100 MB (Group 65.4; Derek, 2026-11-03: "I didn't realize how
# handy those logs are, and I'm beginning to wonder if we shouldn't keep them
# longer"). It kept 6 of 1 MB, and from 2026-02-16 to 02-19 one repeated line
# filled four of them and pushed out everything logged before. At today's rate
# (~66 KB a month) 100 MB never fills; a burst like February's takes ~38 days.
# encoding (Group 68.9): on a Windows host Python opens a file in the system's code page
# (cp1252), which can't hold an emoji, so the first log line with one was lost and left a
# 0-byte hub.log. The container's python:3.9-slim runs with a UTF-8 locale: the same bytes.
f_handler = RotatingFileHandler('hub.log', maxBytes=5_000_000, backupCount=19, delay=True,
                                encoding='utf-8')
f_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
logger.addHandler(f_handler)

def _next_log_ts():
    """Now in epoch milliseconds, one past the last entry's when two come in the
    same millisecond (or the clock steps back): strictly increasing."""
    global _LAST_LOG_TS
    with _LOG_TS_LOCK:
        _LAST_LOG_TS = max(int(time.time() * 1000), _LAST_LOG_TS + 1)
        return _LAST_LOG_TS


def esc(text):
    """Outside text for an Activity Log line (Group 67.4, C10: FCC's one escaper).
    add_log_entry's message is drawn into the dashboard's Activity Log as HTML, so a
    filament named "Silk <Gold>", a place id holding '&' or a Spoolman refusal with a
    '<' in it drew wrong or lost its words. Every module's own helper calls this
    (print_deduct._esc, logic._audit_esc, routes_inventory._esc_log, routes_config_attrs._esc,
    print_file_watch._esc), and tests/test_activity_log_escaped.py holds every log line
    in every backend module to it. Quotes stay: a line is element text, never an
    attribute (a value in an attribute is html.escape(..., quote=True)'s job)."""
    return html.escape(str(text), quote=False)


def _swatch_background(color_hex):
    """The CSS background of a spool's round swatch: its one color, or a conic gradient of
    its colors (Spoolman's comma list)."""
    colors = [c.strip() for c in color_hex.split(',') if c.strip()]
    if not colors:
        colors = ["888888"]

    if len(colors) > 1:
        # Generate a conic-gradient for multi-color
        slice_size = 100.0 / len(colors)
        gradient_parts = []
        for i, c in enumerate(colors):
            start = i * slice_size
            end = (i + 1) * slice_size
            hex_val = c if c.startswith('#') else f'#{c}'

            # Format start to 0% instead of 0.00% to match Pytest asserting "0%"
            start_str = "0%" if i == 0 else f"{start:.2f}%"
            end_str = f"{end:.2f}%"

            # Strip trailing .00 for exact Pytest matches if needed (e.g. 50.0% instead of 50.00%)
            if start_str.endswith(".00%"): start_str = start_str.replace(".00%", ".0%")
            if end_str.endswith(".00%"): end_str = end_str.replace(".00%", ".0%")

            gradient_parts.append(f"{hex_val} {start_str} {end_str}")

        return f"background: conic-gradient({', '.join(gradient_parts)});"
    # Single color fallback
    single_hex = colors[0] if colors[0].startswith('#') else f'#{colors[0]}'
    return f"background-color:{single_hex};"


# A spool named in the middle of a line (name_spools): its number, and the swatch before it,
# which hub.log's copy of the line leaves out.
_LOG_SPOOL = re.compile(r'<span class="fcc-log-spool"[^>]*><span class="fcc-log-swatch"[^>]*></span>(#\d+)</span>')
_SPOOL_NUMBER = re.compile(r'(?<![&\w])#(\d+)\b')      # &#39; is a character, not a spool
_COLOR_LIST = re.compile(r'#?[0-9A-Fa-f]{3,8}(\s*,\s*#?[0-9A-Fa-f]{3,8})*')


def name_spools(text, spools, escaped=False):
    """An Activity Log line about more than one spool: `text` (plain words, escaped here
    unless `escaped` says they are HTML already), each "#42" that `spools` knows ({"42":
    {"name", "color"}}, spoolman_api.spool_ref's) drawn as the spool's swatch, its number and
    its name (Derek, 2026-12-27: "we really should include the name and the swatch color as
    well instead of just only referencing the spool id"). A line about one spool passes its
    color to add_log_entry instead, which draws the swatch in front. The page's twin is
    window.fccNameSpools."""
    def drawn(m):
        spool = (spools or {}).get(m.group(1))
        if not spool:
            return m.group(0)
        color = str(spool.get('color') or '')
        color = color if _COLOR_LIST.fullmatch(color) else '888888'
        name = esc(spool.get('name') or '')
        return (f'<span class="fcc-log-spool" style="white-space:nowrap"><span class="fcc-log-swatch" style="'
                f'display:inline-block;width:1em;height:1em;border-radius:50%;{_swatch_background(color)}'
                f'margin-right:4px;border:1px solid #fff;vertical-align:-0.15em;"></span>#{m.group(1)}</span>'
                f'{" " + name if name else ""}')
    return _SPOOL_NUMBER.sub(drawn, text if escaped else esc(text))


def add_log_entry(msg, category="INFO", color_hex=None, meta=None):
    """Adds a log entry to the in-memory list and the system log."""
    timestamp = time.strftime("%H:%M:%S")
    
    # Visual Swatch for the UI log
    if color_hex:
        bg_style = _swatch_background(color_hex)
        swatch = f'<span style="display:inline-block;width:24px;height:24px;border-radius:50%;{bg_style}margin-right:10px;border:2px solid #fff;vertical-align:middle;"></span>'
        ui_msg = swatch + f'<span style="vertical-align:middle;">{msg}</span>'
    else:
        ui_msg = msg

    entry = {"time": timestamp, "msg": ui_msg, "type": category}
    if meta:
        entry["meta"] = meta

    # The stamp and the line's place in the list are taken together (the review of
    # Group 62): stamped under the lock and put in the list after it, a line held between
    # the two, while another thread stamped and put its own in, landed on top with the
    # older stamp, and the page's pill then counted a line already read as new.
    with _LOG_TS_LOCK:
        entry["ts"] = _next_log_ts()
        RECENT_LOGS.insert(0, entry)
        if len(RECENT_LOGS) > 50: RECENT_LOGS.pop()
    
    # Standard Python Logging
    msg = _LOG_SPOOL.sub(r'\1', msg) if isinstance(msg, str) else msg
    if category == "ERROR":
        logger.error(msg)
    elif category == "WARNING":
        logger.warning(msg)
    else:
        logger.info(msg)

def reset_audit():
    """Clears the current audit state."""
    global AUDIT_SESSION
    AUDIT_SESSION.update({
        "active": False,
        "audit_id": None,
        "location_id": None,
        "expected_items": [],
        "scanned_items": [],
        "rogue_items": [],
        "trail_items": [],
        "rows": {},
        "start_note": "",
        "last_found": None,
        "found_by": {},
        "label_flagged": {},
        "last_activity_ts": 0.0,
    })


def reset_bulk_move():
    """Clears the current bulk-move session (L298 Phase 2).

    Mutates IN PLACE (never rebinds) so every module holding a reference to
    state.BULK_MOVE_SESSION observes the clear — the same discipline
    reset_audit() follows. Do NOT whole-replace this dict.
    """
    global BULK_MOVE_SESSION
    BULK_MOVE_SESSION.update({
        "active": False,
        "stage": "idle",
        "source_id": None,
        "dest_id": None,
        "preview": None,
        "last_activity_ts": 0.0,
    })