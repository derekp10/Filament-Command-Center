import requests # type: ignore
import state # type: ignore
import config_loader # type: ignore
import locations_db # type: ignore  # L271 Phase 2: single hierarchy resolver
import attr_migration # type: ignore  # Group 36: shared force_reset safety layer
import contextlib
import datetime
import html
import json
import math
import re
import threading
import time

def parse_inbound_data(data):
    """Recursively intercepts data incoming from Spoolman and deserializes JSON strings safely."""
    if isinstance(data, list):
        for item in data:
            parse_inbound_data(item)
    elif isinstance(data, dict):
        if 'extra' in data and isinstance(data['extra'], dict):
            for key, value in data['extra'].items():
                if isinstance(value, str):
                    try:
                        parsed = json.loads(value)
                        data['extra'][key] = parsed
                    except ValueError:
                        pass
        if 'filament' in data and isinstance(data['filament'], dict):
            parse_inbound_data(data['filament'])
    return data

# Spoolman extras that are TEXT-typed in the field config and therefore
# require their wire value to be a JSON-encoded string (e.g. `"225"`,
# not `225`). When the Python value happens to look like a valid number
# (`"225"`, `"330"`, etc.) the generic `json.loads(...)` round-trip in
# sanitize_outbound_data would parse it as an int and Spoolman would
# reject with "Value is not a string." Listing the key here forces the
# correct wrap regardless of what the value looks like.
#
# 2026-04-27: expanded — was previously missing nozzle_temp_max,
# bed_temp_max, prusament_length_m, prusament_manufacturing_date, and
# the filament price/drying/flush keys. Symptom: any update_spool /
# update_filament that re-sent existing extras for a record carrying
# one of these fields silently 400'd, leaving slot assignments stuck,
# label-confirmed notifications missing, force-moves no-ops.
JSON_STRING_FIELDS = [
    "spool_type", "container_slot", "physical_source", "physical_source_slot",
    "original_color", "spool_temp", "product_url", "purchase_url",
    # Text-type extras that store numeric-looking strings:
    "nozzle_temp_max", "bed_temp_max", "prusament_length_m",
    "price_total", "drying_temp", "drying_time", "flush_multiplier",
    # Text-type extras that store free-form strings (defensive):
    "prusament_manufacturing_date", "sheet_link", "slicer_profile",
    # Vendor extras (Group 6 — Edit Modal new panels):
    "website",
    # Group 42.6: a location id is text even when it looks like a number. Group 58:
    # so is an audit's note, which an older FCC wrote as a bare location id. Group
    # 63.3: and the archive's note, or a place named "12" or "TRUE" went out as a
    # number or a boolean, and Spoolman refused the whole archive.
    "fcc_pre_box_location", "fcc_pre_audit_location", "fcc_pre_archive_location",
    # Excluded from Low and Out (stock_report.py): a note such as "123" or "true"
    # must stay text.
    "fcc_stock_excluded", "fcc_stock_excluded_note", "fcc_stock_excluded_at",
]

# Captures the last Spoolman non-ok response body so callers like
# api_update_filament can surface the actual rejection reason to the UI
# instead of returning a generic "rejected" message. Reset on each successful
# call. Kept module-global rather than threaded through every return signature
# so existing callers (which check `if result:`) keep working unchanged.
#
# Populated by BOTH update_filament AND update_spool (the symmetry was
# fixed 2026-04-27 — previously only update_filament set this, leaving
# silent-fail callers on the spool side blind to WHY Spoolman rejected
# their PATCH. Confirmed root cause of the multi-hour 2026-04-27 outage
# diagnosis lag).
LAST_SPOOLMAN_ERROR = None

# LAST_SPOOLMAN_ERROR's shape for a refused request: "HTTP 500: <Spoolman's body>".
_HTTP_REFUSAL_RE = re.compile(r"HTTP (\d{3}):\s*(.*)\Z", re.S)
# The words a person reads are kept short: the full text stays in the log line.
_REFUSAL_WORDS_MAX = 200
# Spoolman's refusal of a save that carries an extra field it doesn't know (0.27.1, read on
# dev on 2026-12-07: {"message":"Unknown extra field <key>."}; the repo's fake puts "Invalid
# extra field: " in front). Group 67's D1: such a refusal names the field.
_UNKNOWN_FIELD_RE = re.compile(r"\bUnknown extra field:?\s+(\S+?)\.?\s*\Z")
# requests' own words for a Spoolman it couldn't reach, or that took too long (str(e)).
_NO_ANSWER_MARKS = ("Read timed out", "ReadTimeout")
# What a write says when the read it merges against failed (update_spool, update_filament,
# update_vendor; Group 36): a developer's sentence, so a person reads refusal_words' instead.
PREMERGE_READ_REFUSAL = ("could not read the record's existing extras before a partial "
                         "update; refusing to PATCH because that would wipe the other "
                         "extra fields")
_PREMERGE_READ_WORDS = "FCC couldn't read it from Spoolman just before writing, so nothing was written."
# requests' own words for a refused read (HTTPError, raise_for_status), with Spoolman's URL in
# them: "503 Server Error: Service Unavailable for url: http://<host>:<port>/api/v1/spool".
_HTTP_ERROR_RE = re.compile(r"\b(\d{3}) (?:Client|Server) Error: .*? for url: [^\s)]+")
_UNREACHED_MARKS = ("Max retries exceeded", "Failed to establish a new connection", "Connection refused",
                    "NameResolutionError")
# urllib3's "Connection aborted" is raised once the connection is up (Spoolman closed or
# reset it before answering), so Spoolman WAS reached (Group 54 review R6-2: it read
# "FCC couldn't reach Spoolman.", inside "Couldn't tell whether … saved").
_DROPPED_MARKS = ("Connection aborted",)
# Group 54 review R5-3: Spoolman's answer came but FCC couldn't read it: requests' words
# for one that stopped part-way (ChunkedEncodingError, urllib3 2's "Response ended
# prematurely" among them, R6-8), and json's for one that isn't JSON (a 200 with a proxy's
# page), whose message always ends in where it stopped reading.
_CUT_OFF_MARKS = ("Connection broken", "IncompleteRead", "Response ended prematurely")
_NOT_JSON_RE = re.compile(r": line \d+ column \d+ \(char \d+\)")
# Group 67.5 (C9): requests' words for an address FCC can't use at all (Settings holds a
# host or port that isn't one, or no http:// in front: InvalidURL, MissingSchema,
# InvalidSchema, urllib3's LocationParseError), and for a secure connection that failed
# (a certificate FCC couldn't check). Each names Spoolman's address, which no person reads.
_BAD_ADDRESS_MARKS = ("Invalid URL", "InvalidURL", "No connection adapters were found",
                      "Failed to parse:", "MissingSchema", "InvalidSchema")
_BAD_ADDRESS_WORDS = ("Spoolman's address in Settings isn't one FCC can use: check Spoolman host / IP "
                      "and Spoolman port under 🔌 Connection.")
_SECURE_MARKS = ("SSLError", "CERTIFICATE_VERIFY_FAILED", "[SSL")
# What is left of an address in words refusal_words doesn't know (C9): urllib3's pool
# ("HTTPConnectionPool(host='…', port=7913)"), a URL, an IPv4 address with or without
# its port. Each becomes "Spoolman's address"; the log line keeps the full text.
_ADDRESS_RES = (
    re.compile(r"HTTPS?ConnectionPool\(host='[^']*', port=\d+\)"),
    re.compile(r"\b(?:https?|wss?)://[^\s'\"<>)]+", re.I),
    re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b"),
)


def _without_address(text):
    """`text` with every address in it read as "Spoolman's address" (Group 67.5, C9)."""
    for pattern in _ADDRESS_RES:
        text = pattern.sub("Spoolman's address", text)
    return text


# Group 54 review R5-2: LAST_SPOOLMAN_ERROR's shape for a refusal Spoolman answered.
_ANSWERED_REFUSAL_RE = re.compile(r"HTTP \d{3}:")
# requests' MaxRetryError: its adapter retries nothing (Retry(0, read=False)), so this is
# raised only while connecting (refused, timed out, a name that doesn't resolve) and the
# request never left FCC (review R6-1). A read error comes out as itself instead.
_NEVER_SENT_MARK = "Max retries exceeded"


def write_may_have_landed(err):
    """Whether a write reported failed (its LAST_SPOOLMAN_ERROR) may have landed all the
    same: its answer never came, or came broken (a read timeout, a dropped or cut-off
    connection, a 200 whose body isn't JSON: the writes' timeouts are READ timeouts).
    Not a refusal Spoolman answered ("HTTP nnn: …"), FCC's own before sending
    (PREMERGE_READ_REFUSAL), nor one that never connected ("Max retries exceeded":
    Spoolman down; Group 54 review R6-1): those wrote nothing. One rule for every
    write's read-back (/api/spool/update's, Group 54 review R5-2; the manufacturer
    merge's, Group 66.9 review round 2)."""
    s = str(err or '')
    return not (_ANSWERED_REFUSAL_RE.match(s) or PREMERGE_READ_REFUSAL in s
                or _NEVER_SENT_MARK in s)


def refusal_words(text):
    """LAST_SPOOLMAN_ERROR (or a caller's own words) as a person reads it (Group 58, Derek's
    look of 2026-11-04: the audit report's 🛑 tile showed `HTTP 500: {"message": "database is
    locked"}`, braces and quotes included). Spoolman answers a refusal in JSON: {"message"}
    for its own errors, FastAPI's {"detail"} for a request it can't take (a string, or a
    list of {"msg"}). So:
      'HTTP 500: {"message": "database is locked"}' -> "Spoolman refused it: database is locked"
      a body with no words of its own (an HTML error page, an empty one) -> "Spoolman refused
      it (HTTP 502)."
      requests' timeout -> "Spoolman didn't answer in time."; no connection -> "FCC
      couldn't reach Spoolman."; a connection Spoolman dropped before answering ->
      "Spoolman dropped the connection before answering." (Group 54 review R6-2)
      an answer cut off part-way -> "Spoolman's answer was cut off."; one that isn't
      JSON -> "Spoolman's answer couldn't be read." (Group 54 review R5-3).
    FCC's own words come back as they are, but for two (review 3, R3S-2): a write that
    couldn't read what it merges against (PREMERGE_READ_REFUSAL) -> "FCC couldn't read it from
    Spoolman just before writing, so nothing was written.", and requests' words for a refused
    read inside FCC's sentence ("couldn't read PM-DB-9 from Spoolman (503 Server Error: Service
    Unavailable for url: http://…)") -> "… (it answered HTTP 503)", Spoolman's address gone.
    Group 67.5 (C9): no address ever reaches a person. A secure connection that failed ->
    "FCC couldn't make a secure connection to Spoolman."; an address FCC can't use at all
    (requests' InvalidURL, MissingSchema, InvalidSchema) -> where to put it right in
    Settings; and in any other text, and in what Spoolman itself said, an address reads
    "Spoolman's address".
    Group 67's D1 (Derek, 2026-12-07): a save refused for an extra field Spoolman doesn't
    know names the field: "Spoolman refused it: FCC's field “Pre-Box Location (system)”
    isn't set up in Spoolman. Restart FCC: …" (by its label, _FCC_EXTRA_FIELD_LABELS), "…
    Run FCC's update again: …" for a field only the update's setup script adds (the review
    of D1: no restart sets one up; _unknown_field_words), or "Spoolman refused it: it has
    no field named “old_notes”." for a key that isn't FCC's.
    Only for what a person reads: the log line a failed write leaves keeps the full text."""
    s = str(text or '').strip()
    if PREMERGE_READ_REFUSAL in s:
        return _PREMERGE_READ_WORDS
    m = _HTTP_REFUSAL_RE.match(s)
    if m:
        said = _without_address(_refusal_said(m.group(2).strip()))
        unknown = _unknown_field_in(said)
        if unknown:
            return _unknown_field_words(unknown)
        return f"Spoolman refused it: {said}" if said else f"Spoolman refused it (HTTP {m.group(1)})."
    if any(mark in s for mark in _NO_ANSWER_MARKS):
        return "Spoolman didn't answer in time."
    if any(mark in s for mark in _SECURE_MARKS):
        return "FCC couldn't make a secure connection to Spoolman."
    if any(mark in s for mark in _BAD_ADDRESS_MARKS):
        return _BAD_ADDRESS_WORDS
    if any(mark in s for mark in _UNREACHED_MARKS):
        return "FCC couldn't reach Spoolman."
    if any(mark in s for mark in _DROPPED_MARKS):
        return "Spoolman dropped the connection before answering."
    if any(mark in s for mark in _CUT_OFF_MARKS):
        return "Spoolman's answer was cut off."
    if _NOT_JSON_RE.search(s):
        return "Spoolman's answer couldn't be read."
    return _without_address(_HTTP_ERROR_RE.sub(lambda h: f"it answered HTTP {h.group(1)}", s))


def _refusal_said(body):
    """The words in a refusal's body: its JSON's message or detail, plain text as it is,
    nothing for an HTML page. LAST_SPOOLMAN_ERROR keeps 400 characters, so a long JSON body
    can arrive cut: its message is read where it shows."""
    def short(words):
        words = " ".join(str(words).split())
        return words if len(words) <= _REFUSAL_WORDS_MAX else words[:_REFUSAL_WORDS_MAX - 1].rstrip() + "…"
    try:
        data = json.loads(body)
    except (ValueError, TypeError):
        data = None
    if isinstance(data, dict):
        for key in ('message', 'detail', 'error', 'msg'):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return short(value)
            if isinstance(value, list):
                msgs = [str(d.get('msg')).strip() for d in value if isinstance(d, dict) and d.get('msg')]
                if msgs:
                    return short("; ".join(msgs))
        return ''
    if isinstance(data, str):
        return short(data) if data.strip() else ''
    if data is not None or not body:
        return ''
    if body.startswith(('{', '[')):
        cut = re.search(r'"(?:message|detail|msg)"\s*:\s*"((?:[^"\\]|\\.)*)', body)
        return short(cut.group(1).replace('\\"', '"')) if cut and cut.group(1).strip() else ''
    if '<' in body:
        return ''
    return short(body)


# Group 67's D1 (2): a save Spoolman refused for a field it doesn't know is said in the
# Activity Log at most once every 10 minutes per field (a move of 20 spools is one line).
_UNKNOWN_FIELD_SAY_EVERY_S = 600.0
_UNKNOWN_FIELD_SAID = {}          # (entity, field key) -> time.monotonic() of its last line
_UNKNOWN_FIELD_LOCK = threading.Lock()
# The records a field is on, named where a label is shared (needs_label_print, product_url
# and purchase_url are spool fields and filament fields alike).
_ENTITY_WORDS = {"spool": "spools", "filament": "filaments", "vendor": "manufacturers"}


def _fcc_field_label(key, entity=None):
    """FCC's label for one of its extra fields: `entity`'s, or with no entity whichever
    entity's has the key; None for a key that isn't FCC's (on that entity)."""
    if entity is not None:
        return _FCC_EXTRA_FIELD_LABELS.get(entity, {}).get(key)
    for labels in _FCC_EXTRA_FIELD_LABELS.values():
        if key in labels:
            return labels[key]
    return None


def _field_name(entity, label):
    """A field as FCC's lines name it: its label, with the records that carry it when
    another kind of record has a field of the same label (the review of D1: the start's
    list read "Needs Label Print, Needs Label Print")."""
    shared = sum(1 for labels in _FCC_EXTRA_FIELD_LABELS.values() if label in labels.values()) > 1
    return f"{label} on {_ENTITY_WORDS.get(entity, entity)}" if shared else label


def _fcc_adds_field(key, entity=None):
    """True for one of FCC's fields its start sets up itself (the REQUIRED_*_EXTRAS), False
    for one only the update's setup script adds (setup_fields.py), None for a key that
    isn't FCC's (on that entity). With no entity, whichever entity has the key: no key is
    FCC's to add on one entity and the setup script's alone on another
    (tests/test_fields_said_67_d1.py)."""
    own = {(e, k) for e, required in (("filament", REQUIRED_FILAMENT_EXTRAS), ("spool", REQUIRED_SPOOL_EXTRAS),
                                     ("vendor", REQUIRED_VENDOR_EXTRAS)) for k, _n, _t in required}
    entities = [entity] if entity is not None else list(_FCC_EXTRA_FIELD_TYPES)
    kinds = [(e, key) in own for e in entities if key in _FCC_EXTRA_FIELD_TYPES.get(e, {})]
    return any(kinds) if kinds else None


def _unknown_field_words(key):
    """refusal_words' words for a save Spoolman refused for a field it doesn't know: what
    puts it right. A restart, for a field FCC sets up itself; the update, for one only its
    setup script adds (the review of D1: "Restart FCC" for every one of FCC's fields sent a
    person to restart FCC, maybe mid-print, for a field no restart sets up)."""
    label = _fcc_field_label(key)
    if not label:
        return f"Spoolman refused it: it has no field named \u201c{key}\u201d."
    if _fcc_adds_field(key):
        return (f"Spoolman refused it: FCC's field \u201c{label}\u201d isn't set up in Spoolman. Restart "
                f"FCC: when it starts it sets up what it can, and the Activity Log says what's still missing.")
    return (f"Spoolman refused it: FCC's field \u201c{label}\u201d isn't set up in Spoolman. Run FCC's update "
            f"again: its setup script sets it up, and the Activity Log says what's still missing when FCC "
            f"starts.")


def _unknown_field_in(said):
    """The field a refusal's words name as one Spoolman doesn't know, its quotes taken
    off, or None."""
    m = _UNKNOWN_FIELD_RE.search(said or '')
    key = m.group(1).strip("'\"\u2018\u2019\u201c\u201d") if m else ''
    return key or None


def _unknown_field_key(err):
    """The field a refusal (LAST_SPOOLMAN_ERROR's shape) names as one Spoolman doesn't
    know, or None."""
    m = _HTTP_REFUSAL_RE.match(str(err or '').strip())
    return _unknown_field_in(_refusal_said(m.group(2).strip())) if m else None


def _say_unknown_field(err, entity=None):
    """Group 67's D1 (Derek, 2026-12-07: a field that isn't set up "probably should be a
    bigger issue and be brought to the attention both in the activity log, and in the
    server logs"): a save Spoolman refused for a field it doesn't know is ONE red Activity
    Log line (add_log_entry copies it to hub.log at ERROR), written by the write helper
    itself (update_spool, update_filament, update_vendor and the three creates), so every
    door says it; at most once every 10 minutes per field, since the Activity Log keeps its
    last 50 lines and the start's line can be gone by then. It also cuts short a pause of
    FCC's re-check of its fields (recheck_fields), when one is waiting for Spoolman.
    The review of D1: `err` is the refusal as the write helper worded it for
    LAST_SPOOLMAN_ERROR, handed over itself (read back from that module global, another
    thread's write could have replaced it in between), and `entity` the kind of record the
    helper writes, which names a field whose label another kind of record's field shares
    ("“Needs Label Print” on spools"), keeps each one's 10 minutes apart, and says what puts
    it right: a restart for a field FCC sets up itself, the update for one only its setup
    script adds (a restart sets up no such field). Never raises."""
    try:
        key = _unknown_field_key(err)
        if not key:
            return
        _FIELD_RECHECK_WAKE.set()
        now = time.monotonic()
        with _UNKNOWN_FIELD_LOCK:
            last = _UNKNOWN_FIELD_SAID.get((entity, key))
            if last is not None and now - last < _UNKNOWN_FIELD_SAY_EVERY_S:
                return
            _UNKNOWN_FIELD_SAID[(entity, key)] = now
        label = _fcc_field_label(key, entity)
        if label:
            where = f" on {_ENTITY_WORDS.get(entity, entity)}" if entity and _field_name(entity, label) != label else ""
            if _fcc_adds_field(key, entity):
                todo = "Restart FCC: when it starts it sets up what it can, and says here what's still missing."
            else:
                todo = ("Run FCC's update again: its setup script sets it up, and FCC says here what's still "
                        "missing when it starts.")
            msg = (f"🛑 Spoolman refused a save: FCC's field \u201c{state.esc(label)}\u201d{where} isn't set up in "
                   f"Spoolman, so every save that uses it fails. {todo} The server log (hub.log) has Spoolman's "
                   f"answer.")
        else:
            msg = (f"🛑 Spoolman refused a save: it has no field named \u201c{state.esc(key)}\u201d, so every save "
                   f"that uses that field fails. The server log (hub.log) has Spoolman's answer.")
        state.add_log_entry(msg, "ERROR", "ff4444")
    except Exception as e:  # never stops the write's own answer
        state.logger.warning(f"Couldn't say which field Spoolman refused: {e}")


class SpoolmanRejection(Exception):
    """Raised by update_spool_or_raise / update_filament_or_raise when
    Spoolman returns a non-2xx response. Carries the message that was
    captured in LAST_SPOOLMAN_ERROR so callers can surface it to the
    user without an extra global-read.

    Use these variants on paths that genuinely should never silent-fail:
    slot assignment, label-confirm scans, force-move, weigh-out. Plain
    update_spool / update_filament remain available for legitimate
    fire-and-forget callers (e.g. an opportunistic auto-archive that
    can retry on the next poll).
    """

    def __init__(self, message=None):
        # Avoid PEP 604 union syntax (str | None) so this stays
        # Python 3.9-compatible — the production Docker image runs 3.9-slim.
        self.message = message or LAST_SPOOLMAN_ERROR or "Spoolman rejected the request"
        super().__init__(self.message)

def is_record_of(rec, rid):
    """`rec` is record `rid`'s own (Group 67.1, C1): a dict whose `id` is `rid`,
    compared as numbers ("0057" is 57, as Spoolman reads its own path), never a bool
    (True == 1 in Python) and never a fraction. Spoolman's 404 and 5xx bodies are
    dicts with no id, and so is an auth proxy's 401."""
    if not isinstance(rec, dict):
        return False
    got = rec.get('id')
    if got is None or isinstance(got, bool):
        return False
    if isinstance(got, float) and not got.is_integer():
        return False
    try:
        return int(got) == int(str(rid).strip())
    except (TypeError, ValueError):
        return False


def _read_record(kind, rid):
    """One read of Spoolman's `kind` record `rid` ('spool' or 'filament'), behind
    get_spool / get_filament and their *_answer forms (Group 67.1). Answers
    (rec, answered, what):
      (record, True, None)   record `rid`'s own (is_record_of).
      (gone, True, what)     Spoolman's 404: "answered, no such record". `gone` is a
                             dict with no id (Spoolman's {"message": …}), never
                             empty. Only a 404 says that (C2).
      (None, True, what)     answered, unreadable: a 5xx whatever its body, any other
                             4xx (an auth proxy's 401, a 422), a body that isn't
                             JSON, a 2xx that isn't record `rid`'s own.
      (None, False, what)    no answer (no connection, a timeout).
    `what` says what came back, for the helpers' one hub.log line (_log_read): the
    status and the start of the body (_log_body), or, when Spoolman didn't answer,
    the address asked and the exception's class and text (requests' words name the
    address for a timeout or a refused connection, but not for a dropped one)."""
    rec, answered, what = _read_record_once(kind, rid)
    if is_record_of(rec, rid):
        outcome = 'record'
    elif answered:
        outcome = 'gone' if isinstance(rec, dict) else 'unread'
    else:
        outcome = 'none'
    _note_read(kind, rid, outcome)
    return rec, answered, what


def _note_read(kind, rid, outcome):
    """Notes how this thread's read of `kind` `rid` went, for read_outcome. Kinds:
    'spool' and 'filament' (_read_record), and 'legacy' (Group 67.6: the legacy-id
    lookups, keyed by the legacy id, 'gone' when Spoolman answered and nothing
    holds that id)."""
    _READ_OUTCOMES.last = {**(getattr(_READ_OUTCOMES, 'last', None) or {}), kind: (_id_key(rid), outcome)}


def _id_key(rid):
    try:
        return int(str(rid).strip())
    except (TypeError, ValueError):
        return str(rid)


# Group 67.1: how this thread's last read of each kind went, for a door that called
# plain get_spool / get_filament and got None (read_outcome). Per thread, one entry
# per kind: a Flask request is one thread, and a door asks right after its own read.
_READ_OUTCOMES = threading.local()


def read_outcome(kind, rid):
    """How this thread's last read of `kind` ('spool' / 'filament') `rid` went, for a
    door that got None from get_spool / get_filament and must say why (Group 67.1):
      'record'  it was the record,
      'gone'    Spoolman's 404: there is no such record,
      'unread'  Spoolman answered something that isn't the record (a 5xx, another
                4xx, a body that isn't JSON or isn't that record's),
      'none'    Spoolman didn't answer,
      None      this thread's last read of that kind was of another record, or
                there was none (a test's stand-in for get_spool reads nothing).
    The doors read the plain helpers so the tests that stand in for them keep
    working; a door treats None as Spoolman's 404, its old words."""
    last = (getattr(_READ_OUTCOMES, 'last', None) or {}).get(kind)
    if not last or last[0] != _id_key(rid):
        return None
    return last[1]


def couldnt_read(kind, rid):
    """True when this thread's last read of `kind` `rid` reached Spoolman's answer but
    not the record, or no answer at all: the door says "couldn't read", never "not
    found" (Group 67.1). False for Spoolman's 404, a record, or a read not made here."""
    return read_outcome(kind, rid) in ('unread', 'none')


def forget_read_outcomes():
    """Clear this thread's read outcomes: a door calls it before its own read, so an
    outcome left by an earlier read of the same record on this thread (a Flask
    worker thread serves many requests) is never read as this one's."""
    _READ_OUTCOMES.last = {}


def _read_record_once(kind, rid):
    sm_url, _ = config_loader.get_api_urls()
    url = f"{sm_url}/api/v1/{kind}/{rid}"
    try:
        resp = requests.get(url, timeout=3)
    except Exception as e:
        return None, False, f"no answer from {url} (" + " ".join(f"{type(e).__name__}: {e}".split()) + ")"
    status = getattr(resp, 'status_code', None)
    # A test's stand-in may carry no status: read as a 2xx. requests' own answers
    # always carry one.
    numeric = isinstance(status, int) and not isinstance(status, bool)
    if numeric and status >= 500:
        return None, True, f"HTTP {status}: {_log_body(resp)}"
    try:
        body = parse_inbound_data(resp.json())
    except Exception:
        return None, True, f"HTTP {status}, not JSON: {_log_body(resp)}"
    if numeric and status == 404:
        gone = {k: v for k, v in body.items() if k != 'id'} if isinstance(body, dict) else {}
        return (gone or {"message": f"No {kind} with ID {rid} found."}), True, f"HTTP 404: {_log_body(resp)}"
    if numeric and not 200 <= status < 300:
        return None, True, f"HTTP {status}: {_log_body(resp)}"
    if is_record_of(body, rid):
        return body, True, None
    return None, True, f"HTTP {status}, not {kind} {rid}'s record: {_log_body(resp)}"


# Group 67.1 (C2): a read helper's hub.log line about one record is written at most
# once a minute. The buffer refresh reads its spools every 5 s, and the spool and
# filament windows read theirs at every sync pulse, so a deleted record left on
# screen would otherwise write a line each time. Cleared between tests (conftest).
_READ_LINE_EVERY_S = 60.0
_READ_LINES = {}                    # (kind, id) -> time.monotonic() of its last line
_READ_LINES_LOCK = threading.Lock()


@contextlib.contextmanager
def guessing():
    """Reads made inside it are guesses (review of Group 67.1, F4): resolve_scan's
    bare number is tried as a spool, then as a filament, so Spoolman's 404 is the
    expected answer to a wrong guess, and a scan of a filament's number wrote two
    hub.log WARNINGs about records nobody asked for. Inside it a 404's line is INFO,
    and it leaves the once-a-minute limiter alone, so a later read of that record by a
    door still says what came back. Any other answer that isn't the record keeps its
    WARNING: a 5xx, another 4xx, a body that isn't JSON, no answer."""
    was = getattr(_READ_OUTCOMES, 'guessing', False)
    _READ_OUTCOMES.guessing = True
    try:
        yield
    finally:
        _READ_OUTCOMES.guessing = was


def _log_read(kind, rid, what):
    """The read helpers' one hub.log WARNING line for a read of `kind` `rid` that gave
    no record, saying what came back: at most once a minute per record (C2). Inside
    guessing(), Spoolman's 404 is an INFO line instead, outside the limiter."""
    if getattr(_READ_OUTCOMES, 'guessing', False) and read_outcome(kind, rid) == 'gone':
        state.logger.info(f"Read of {kind} {rid} from Spoolman gave no {kind} (a guess): {what}")
        return
    try:
        key = (kind, int(str(rid).strip()))
    except (TypeError, ValueError):
        key = (kind, str(rid))
    now = time.monotonic()
    with _READ_LINES_LOCK:
        last = _READ_LINES.get(key)
        if last is not None and now - last < _READ_LINE_EVERY_S:
            return
        if len(_READ_LINES) >= 1000:
            for old in [k for k, t in _READ_LINES.items() if now - t >= _READ_LINE_EVERY_S]:
                del _READ_LINES[old]
        _READ_LINES[key] = now
    state.logger.warning(f"Read of {kind} {rid} from Spoolman gave no {kind}: {what}")


def get_spool(sid):
    """Spool `sid`'s own record (parsed), or None for anything else (Group 67.1, C1):
    Spoolman's 404 or 5xx body, any other 4xx, a body that isn't JSON or isn't that
    spool's, or no answer. It handed back Spoolman's body whatever the status, so the
    callers that test only the answer's truth (about 25) read a 404's {"message": "No
    spool with ID 57 found."} or a 500's {"message": "database is locked"} as a spool:
    the move engine's step 4 asked nothing about a spool leaving a printing head, and
    a deleted spool's scan joined the buffer as "#? [No Filament Data]". A caller
    that must tell "no such spool" from "couldn't read" uses get_spool_answer. A read
    that gave no spool leaves one hub.log line (_log_read)."""
    rec, _answered, what = _read_record('spool', sid)
    if what:
        _log_read('spool', sid, what)
    return rec if is_record_of(rec, sid) else None


def get_spool_answer(sid):
    """`get_spool`, saying what happened (Group 57 review, round 2; Group 67.1 made it
    get_filament_answer's twin, C2):
      (record, True)  spool `sid`'s own record.
      (gone, True)    Spoolman's 404: a dict with no id, "answered, no such spool".
      (None, True)    answered, unreadable: a 5xx whatever its body (Group 58 review:
                      its JSON error body read as a deleted spool, and Undo dropped
                      the spool for good), any other 4xx (an auth proxy's 401 is no
                      deleted spool), a body that isn't JSON, a 2xx that isn't that
                      spool's record.
      (None, False)   no answer (no connection, a timeout). The dashboard's buffer
                      refresh stops reading one spool at a time only on this kind:
                      one broken record must not stop the refresh of the rest.
    A caller tests the record with is_record_of (or its id), and a 404 as a dict with
    no id. A read that gave no spool leaves one hub.log WARNING line saying what came
    back, at most once a minute per spool (_log_read); a caller logs nothing more
    about the read."""
    rec, answered, what = _read_record('spool', sid)
    if what:
        _log_read('spool', sid, what)
    return rec, answered


def get_filament_answer(fid):
    """`get_filament`, saying what happened (Group 53 review): get_spool_answer's
    contract, so the two read alike.
      (record, True)  filament `fid`'s own record.
      (gone, True)    Spoolman's 404: a dict with no id, "answered, no such filament".
      (None, True)    answered, unreadable: a 5xx whatever its body, any other 4xx
                      (Group 67.1, C2), a body that isn't JSON, a 2xx that isn't
                      that filament's record.
      (None, False)   it didn't answer (no connection, a timeout).
    The record is the filament only when it is a dict whose `id` is `fid`: the caller
    checks. get_filament used to hand back Spoolman's body whatever the status, so a
    404's {"message": "No filament with ID 99 found."} and a 500's {"message":
    "database is locked"} read as truthy filaments (Merge Filament went on past a
    missing source, bulk_set counted a deleted filament "unchanged", and the
    Prusament scan read every temp as blank and filled them all).

    Every answer that isn't filament `fid`'s record (a 404 included) leaves one
    hub.log WARNING line saying what came back (Group 53 review, rd-1), at most once
    a minute per filament (Group 67.1): the status and the start of the body
    (_log_body), or, when Spoolman didn't answer, the address asked and the
    exception's class and text. Only this helper sees those: its callers logged
    "couldn't read filament 9: None". A caller logs nothing more about the read."""
    rec, answered, what = _read_record('filament', fid)
    if what:
        _log_read('filament', fid, what)
    return rec, answered


# How much of an answer's body a read's hub.log line keeps (Group 53 review, rd-1).
_READ_LOG_BODY_MAX = 200


def _log_body(resp):
    """The start of `resp`'s body for a hub.log line: on one line, its first
    _READ_LOG_BODY_MAX characters ("…" after a cut), "(empty body)" for none.
    Never raises: the read it describes has already given up."""
    try:
        text = " ".join(str(getattr(resp, 'text', '') or '').split())
    except Exception as e:  # a body requests couldn't decode
        return f"(a body FCC couldn't decode: {type(e).__name__})"
    if not text:
        return "(empty body)"
    return text if len(text) <= _READ_LOG_BODY_MAX else text[:_READ_LOG_BODY_MAX] + "…"


def get_all_spools(allow_archived=True):
    """Return every spool (optionally including archived) as parsed dicts.
    Backs the Prusament-scan matcher, which finds a spool by its stored
    extra.product_url. Best-effort: returns [] on any failure."""
    sm_url, _ = config_loader.get_api_urls()
    q = "?allow_archived=true" if allow_archived else ""
    try:
        r = requests.get(f"{sm_url}/api/v1/spool{q}", timeout=5)
        if not r.ok:
            return []
        return parse_inbound_data(r.json())
    except Exception as e:
        state.logger.error(f"get_all_spools failed: {e}")
        return []

def get_all_spools_strict(allow_archived=False):
    """Like get_all_spools (default: the non-archived list, as every location
    reader uses) but RAISES on a Spoolman transport/HTTP failure instead of
    answering [] — for a reader that must not draw "nothing here" when it simply
    couldn't ask. Group 40.1: the slot picker's placement model reads the spool
    list once through this and says "couldn't read Spoolman" rather than show
    every slot empty."""
    sm_url, _ = config_loader.get_api_urls()
    q = "?allow_archived=true" if allow_archived else ""
    resp = requests.get(f"{sm_url}/api/v1/spool{q}", timeout=5)
    resp.raise_for_status()  # raise on 4xx/5xx so the caller can fail closed
    return parse_inbound_data(resp.json())


def _read_list(path, timeout, parse=True):
    """GET one of Spoolman's list endpoints and SAY whether it worked:
    (records, None) with the parsed list, or (None, why) when Spoolman didn't
    answer, answered an error, or answered something that isn't a list.
    `parse=False` hands the records on raw (Group 66.1: the vendor list, whose
    every other read is raw, the page stripping a text extra's quotes itself)."""
    try:
        sm_url, _ = config_loader.get_api_urls()
        r = requests.get(f"{sm_url}{path}", timeout=timeout)
    except Exception as e:
        state.logger.warning(f"Spoolman read {path} failed: {e}")
        return None, f"Spoolman didn't answer ({e})"
    if not getattr(r, 'ok', False):
        return None, f"Spoolman answered HTTP {getattr(r, 'status_code', '?')}"
    try:
        records = r.json()
        if not isinstance(records, list):
            return None, "Spoolman's answer wasn't a list"
        return (parse_inbound_data(records) if parse else records), None
    except Exception as e:
        return None, f"Spoolman's answer couldn't be read ({e})"


def read_spool_list(allow_archived=False):
    """The spool list (default: the non-archived one every location reader uses)
    as (spools, None), or (None, why) when it couldn't be read (Group 52.1).
    get_all_spools answers [] for both, so a slow Spoolman painted an empty box;
    a display reader that must tell "couldn't read" from "empty" uses this.
    Checks `.ok` rather than raise_for_status, like the readers it replaces."""
    return _read_list("/api/v1/spool" + ("?allow_archived=true" if allow_archived else ""), 5)


def read_filament_list():
    """Every filament as (filaments, None), or (None, why) (Group 52.1a: the
    dashboard heartbeat counts the label backlog's flagged filaments)."""
    return _read_list("/api/v1/filament", 3)


def read_vendor_list():
    """Every vendor (manufacturer), raw, as (vendors, None), or (None, why) when FCC
    couldn't read the list (Group 66.1). get_vendors answers [] for both, so after a
    Spoolman blip Edit Filament marked a filament's own vendor "+ NEW" and its Save made a
    second vendor of that name; and a list FCC can't read is never "no vendors" (Merge
    Filament's 53.2 rule): every entry must be a vendor record, a dict whose `id` is an
    int (not a bool), or the whole read counts as unread."""
    vendors, why = _read_list("/api/v1/vendor", 5, parse=False)
    if vendors is None:
        return None, why
    for v in vendors:
        vid = v.get('id') if isinstance(v, dict) else None
        if not isinstance(vid, int) or isinstance(vid, bool):
            return None, "Spoolman's answer couldn't be read (an entry that isn't a vendor)"
    return vendors, None


def vendor_name_key(name):
    """A vendor's name as the duplicate check compares it (Group 66.1): trimmed, inner
    runs of spaces made one, any case. "Sunlu", " SUNLU " and "sunlu" are one name, and so
    are "Jessie Premium" and "Jessie  Premium"; "Sun-lu" is another (66.9's possible-
    duplicates list reads looser). The page's own check reads the same way."""
    return ' '.join(str(name or '').split()).lower()


def vendor_named(name, vendors, but_not=None):
    """The vendor already holding `name` (vendor_name_key), other than `but_not` (an id):
    the lowest id when several do; None when the name is free."""
    key = vendor_name_key(name)
    if not key:
        return None
    hits = [v for v in (vendors or []) if isinstance(v, dict)
            and vendor_name_key(v.get('name')) == key
            and (but_not is None or str(v.get('id')) != str(but_not))]
    if not hits:
        return None
    return min(hits, key=lambda v: v.get('id') if isinstance(v.get('id'), int) else float('inf'))


def vendor_dup_key(name):
    """A vendor's name as Group 66.9's possible-duplicates list compares it: lower
    case, with every space and punctuation mark dropped, so "Sun-lu", "SUNLU" and
    "sun lu" are one name. Looser than vendor_name_key (66.1's one name per vendor),
    which keeps a name's punctuation."""
    return re.sub(r'[\W_]+', '', str(name or '').lower())


def _edit_distance(a, b):
    """Levenshtein distance of two strings (a plain loop: names are short)."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


# The shortest name the look-alike rule reads as "contained", and as "a letter or
# two apart" (Group 66.9). Below them it paired different makers.
LOOK_ALIKE_MIN_CONTAINED = 4
LOOK_ALIKE_MIN_SPELLING = 5


def vendor_names_look_alike(key_a, key_b):
    """Two different vendor_dup_key keys that look alike (Group 66.9; Derek,
    2026-11-24: "one contains the other, or a letter or two apart"): the shorter is
    inside the longer and has at least 4 characters ("jessie" / "jessiepremium",
    "bambu" / "bambulab"), or the two are at most 2 letters apart and the shorter has
    at least 5 ("overture" / "overtrue"). Read without those floors, the words paired
    11 different makers among SpoolmanDB's 87 brands (3DO / LDO, CC3D / CR3D, "Matter3D
    Inc" / R3D); with them, none, and no two of Derek's names (checked on dev,
    2026-11-26)."""
    a, b = str(key_a or ''), str(key_b or '')
    if not a or not b or a == b:
        return False
    short, long_ = sorted((a, b), key=len)
    if len(short) >= LOOK_ALIKE_MIN_CONTAINED and short in long_:
        return True
    return len(short) >= LOOK_ALIKE_MIN_SPELLING and _edit_distance(a, b) <= 2


class SpoolListRead:
    """The spool list for ONE request, read at most once, on first use, and
    shared by the readers in that request (Group 52.1a: the dashboard
    heartbeat's locations, manage, printer_status and label_backlog sections
    used to read the whole list once each).

    Never kept past the request, by design: FCC has no cross-request cache, so a
    read right after a move always sees the move ("I scanned it and it didn't
    show up" is the bug a cache would cause). Display readers only: the move
    engine's strict reads never come from here.

    `get()` answers the parsed list, or None when the read failed; `error` then
    says why. `reads` counts the HTTP reads (0 or 1)."""

    def __init__(self, allow_archived=False):
        self.allow_archived = allow_archived
        self.reads = 0
        self.error = None
        self._spools = None

    def get(self):
        if not self.reads:
            self.reads = 1
            self._spools, self.error = read_spool_list(self.allow_archived)
        return self._spools


# Group 64.2 (1): one weight write of a spool at a time, in this process. A print's
# charge reads the spool's used weight and writes used + grams, an absolute value;
# a weigh screen's save, Edit Spool's weight fields and Prusament's apply-weights
# write weights too. Without a shared lock a save landing between a charge's read
# and its write was overwritten by the charge (the scale's reading lost); with it,
# the second writer waits for the first: a save after a charge writes the scale's
# reading over it, and a charge after a save reads it (the completion deduct's own
# check under the lock then holds the charge, Group 64 review S4: the spool changed
# weight after the print ended). Edit Spool takes it around its write only: the read
# its form was drawn from is the page's own, made when it opened, which no lock here
# can hold, so the page sends Total Used only when the person changed it (Group 64
# review, S3: a form opened before a charge and saved after it wrote the old used
# weight back). Spoolman has no compare-and-set, so a write from Spoolman's own
# page, or another FCC process, can't take this lock. Re-entrant; never held across
# two spools.
_SPOOL_WRITE_LOCKS = {}
_SPOOL_WRITE_LOCKS_GUARD = threading.Lock()


def spool_lock(sid):
    """The lock FCC's weight writes of spool `sid` hold (Group 64.2 (1)): from its
    read to its write, the print deduct's charge (print_deduct._spool_lock),
    /api/spool/update's weight saves and /api/spool/prusament_apply_weights; around
    its write only, Edit Spool's weight fields (its read is the page's own)."""
    key = str(sid)
    with _SPOOL_WRITE_LOCKS_GUARD:
        lock = _SPOOL_WRITE_LOCKS.get(key)
        if lock is None:
            lock = _SPOOL_WRITE_LOCKS[key] = threading.RLock()
    return lock


# Group 64.3 (1): one spool-list read shared by a print-end step's location reads.
_ONE_LIST_READ = threading.local()


class _OneListRead:
    """The non-archived spool list for ONE print-end step on one thread (a
    one_spool_list_read block), read on first use: every location read inside the
    block (get_spools_at_location_detailed, so get_spools_at_location and
    select_deduct_targets too) is answered from it. `why` says why the read
    failed (it is None while the read worked, or none was needed); `reads` counts
    the HTTP reads (0 or 1); `record(sid)` is a spool's record from the read."""

    def __init__(self):
        self.reads = 0
        self.why = None
        self._spools = None
        self._by_id = None

    def spools(self):
        if not self.reads:
            self.reads = 1
            self._spools, self.why = read_spool_list(False)
        return self._spools

    def record(self, sid):
        if self._spools is None:
            return None
        if self._by_id is None:
            self._by_id = {}
            for s in self._spools:
                try:
                    self._by_id[int(s.get('id'))] = s
                except (TypeError, ValueError, AttributeError):
                    continue
        try:
            return self._by_id.get(int(sid))
        except (TypeError, ValueError):
            return None


@contextlib.contextmanager
def one_spool_list_read():
    """A block in which the location readers share ONE read of the spool list
    (Group 64.3 (1)). A print-end step that looks at every head of a printer used to
    read the whole list once per head (each get_spools_at_location is a whole-list
    GET: about 8 on the INDX, and up to three such reads at an edge). A read that
    fails answers every location empty, as it always did, and the block's `why`
    says so, so the caller can tell "couldn't read" from "empty" (Group 52's honest
    read). Per thread (each edge and retry runs on its own); a block inside another
    shares the outer one's read. Never kept past the block: FCC has no cross-step
    cache. A test that stands in for get_spools_at_location never reaches it."""
    outer = getattr(_ONE_LIST_READ, "ctx", None)
    if outer is not None:
        yield outer
        return
    ctx = _OneListRead()
    _ONE_LIST_READ.ctx = ctx
    try:
        yield ctx
    finally:
        _ONE_LIST_READ.ctx = None


class FilamentListRead:
    """The filament list for ONE request, read at most once, on first use: the
    filament half of SpoolListRead (Group 57.2: the heartbeat's label_backlog
    and low_stock sections both count from it). Same rules: never kept past the
    request, display readers only. `get()` answers the parsed list, or None when
    the read failed (`error` says why); `reads` counts the HTTP reads (0 or 1)."""

    def __init__(self):
        self.reads = 0
        self.error = None
        self._filaments = None

    def get(self):
        if not self.reads:
            self.reads = 1
            self._filaments, self.error = read_filament_list()
        return self._filaments


def get_all_locations():
    """Fetches all locations from Spoolman."""
    sm_url, _ = config_loader.get_api_urls()
    try: 
        resp = requests.get(f"{sm_url}/api/v1/location", timeout=3)
        if resp.ok:
            return resp.json()
        return []
    except: 
        return []

def get_filament(fid):
    """Filament `fid`'s own record (parsed), or None for anything else (Group 67.1,
    C1): get_spool's rule for a filament. It handed back Spoolman's body whatever the
    status, so a deleted filament's label-CSV row read "Unknown … 0g" with Spoolman's
    message in a column, and the weight backfill answered a 500 with "no inheritable
    weight". A caller that must tell "no such filament" from "couldn't read" uses
    get_filament_answer. A read that gave no filament leaves one hub.log line."""
    rec, _answered, what = _read_record('filament', fid)
    if what:
        _log_read('filament', fid, what)
    return rec if is_record_of(rec, fid) else None

def sanitize_outbound_data(data):
    """Ensures extra fields are properly formatted as JSON strings for Spoolman."""
    if 'extra' not in data or not data['extra']: return data
    clean_extra = {}
    for key, value in data['extra'].items(): # type: ignore
        if value is None: continue 
        if isinstance(value, bool):
            clean_extra[key] = "true" if value else "false"
        elif isinstance(value, (int, float, list, dict)):
            clean_extra[key] = json.dumps(value)
        elif isinstance(value, str):
            val_str = value.strip()
            if key in JSON_STRING_FIELDS:
                # Text-type extras MUST arrive as JSON-encoded strings on the
                # wire, "true" and "false" too: checked BEFORE the boolean
                # shortcut below, which sent a text note of "true" (read back
                # parsed and re-sent by a full-extras edit) as a JSON boolean,
                # and Spoolman refused the whole PATCH (2026-10-21 review).
                # Idempotent: if val_str already parses as a JSON string (e.g.
                # JS pre-wrapped it as `"225"`), keep that form so we don't
                # double-wrap and leak literal quote chars on read-back.
                # Otherwise wrap the raw value once via json.dumps.
                try:
                    decoded = json.loads(val_str)
                    if isinstance(decoded, str):
                        clean_extra[key] = val_str  # already canonical
                    else:
                        clean_extra[key] = json.dumps(val_str)
                except ValueError:
                    clean_extra[key] = json.dumps(val_str)
            elif val_str.lower() == 'true':
                clean_extra[key] = "true"
            elif val_str.lower() == 'false':
                clean_extra[key] = "false"
            else:
                # [ALEX FIX] Spoolman strictly requires that *all* custom Extra fields, even plain strings, 
                # be sent as valid JSON strings. This means they must include the literal double-quotes.
                # A value of `Basic` will fail, but `"Basic"` will pass.
                try:
                    # If it's already a valid JSON object/array/number/quoted-string, leave it
                    json.loads(val_str)
                    clean_extra[key] = val_str
                except ValueError:
                    # If it's a naked string, wrap it in double quotes via json.dumps
                    clean_extra[key] = json.dumps(val_str)
        else:
            clean_extra[key] = json.dumps(str(value))
    data['extra'] = clean_extra
    return data

def effective_initial_weight(spool):
    """A spool record's net capacity in grams, or None when it is unknown.

    Its own `initial_weight`, else its filament's net `weight` — how Spoolman
    computes `remaining_weight`, and the same fallback `_auto_archive_on_empty`
    and `_auto_unarchive_on_refill` apply (31.2). Only None falls through: an
    own `initial_weight` of 0 is a real 0, as it is for the cap in update_spool.
    The print deduct clamps against this (Group 43.1).
    """
    if not isinstance(spool, dict):
        return None
    raw = spool.get('initial_weight')
    if raw is None:
        raw = (spool.get('filament') or {}).get('weight')
    if raw is None:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


UNKNOWN_PLACE = 'UNKNOWN'   # the audit's lost list (Group 58): never a home, never noted


def _has_text(value):
    """True when an extra holds something ('' / '""' / None are nothing)."""
    return bool(str(value if value is not None else '').strip().strip('"').strip())


def _archive_note_extras(existing_extra, place):
    """The notes an archive writes as it takes a spool off `place` (Group 63.1,
    one rule for every path that archives: the archive edge, the wizard's take-off,
    63.2's take-off of a spool left archived on its place):
      - `fcc_pre_archive_location`: the place it left, a toolhead included (a
        refill after a toolhead asks where the spool goes and offers it, Derek
        2026-11-18), never Unknown (Group 58's rule: the lost list is no home).
        With no place to note, an older note is written '' so it can't outlive
        this archive (#108's "PJ-CT-1" on dev); a spool with no note gets no key.
      - `fcc_pre_box_location` (63.4): used up. The archive is a move to Unassigned,
        and 42.6's rule uses that note up on any move elsewhere (the weigh page's
        force-unassign used to, with a redundant WARNING line).
    `existing_extra` is the record's extras as get_spool parses them."""
    ex = existing_extra if isinstance(existing_extra, dict) else {}
    out = {}
    note = str(place if place is not None else '').strip().strip('"').strip()
    if note.upper() == UNKNOWN_PLACE:
        note = ''
    if note:
        out['fcc_pre_archive_location'] = note
    elif _has_text(ex.get('fcc_pre_archive_location')):
        out['fcc_pre_archive_location'] = ''
    if _has_text(ex.get('fcc_pre_box_location')):
        out['fcc_pre_box_location'] = ''
    return out


def _auto_archive_on_empty(data, existing_initial, existing_used, existing_location=None,
                           existing_filament_weight=None, existing_extra=None, pre_archived=False):
    """Mutates `data` in-place to add {archived: True, location: ''} when the
    post-update state would leave remaining_weight at 0 (or below).

    Called from update_spool only, so any write that empties a spool (the
    weigh screens, a wizard edit, a print deduct)
    archives and unassigns it, per the user's 2026-04-22 answer of "Auto" on the
    archive-on-zero backlog item.

    `existing_filament_weight` (31.2) is the parent filament's net weight. A
    spool with no `initial_weight` of its own INHERITS its net capacity from its
    filament — this is exactly how Spoolman computes `remaining_weight`. Without
    this fallback, emptying an inherit-weight spool via the wizard / quick-weigh
    never auto-archived (the effective initial resolved to None → early return).
    The archive decision stays a save-time server-side consequence (never a
    live-UI toggle) so weight-fiddling in the editor can't lock a spool
    archived; the symmetric `_auto_unarchive_on_refill` is the recovery net.

    When `existing_location` is non-empty, plants it on
    `extra.fcc_pre_archive_location` as a breadcrumb so a later refill
    (see `_auto_unarchive_on_refill`) can restore the spool to where it
    came from instead of stranding it at UNASSIGNED.

    The caller's explicit intent always wins: if the payload already sets
    `archived` or `location`, we leave those keys alone.

    Group 54.6: a `remaining_weight` write is a weight write too, read exactly
    as `_auto_unarchive_on_refill` reads it: without `used_weight` beside it
    (Spoolman refuses the pair; the used weight decides), the weight left is the
    one sent, whatever `initial_weight` the write also carries. The weigh-out
    row's fallback (no spool details) sends it, and weighing a spool to 0 g that
    way used to leave it in stock, or archived by the page's own second call
    with no pre-archive note. A weight left that isn't a number (NaN included)
    changes nothing.

    Returns True when it read the spool as empty (whatever the caller had set
    itself), else False: update_spool words its Activity Log line from it
    (Group 54 review R1-2).

    Group 63.1: the notes go through `_archive_note_extras` (`existing_extra`, the
    record's extras): the place it left, never Unknown, an older note cleared when
    there is none, and the before-the-box note used up. A spool archived already
    and Unassigned (`pre_archived`: weighed to nothing again) keeps its note: it
    left no place now.
    """
    if not any(k in data for k in ('used_weight', 'initial_weight', 'remaining_weight')):
        return False  # nothing weight-related in this update
    if 'remaining_weight' in data and 'used_weight' not in data:
        try:
            remaining = float(data['remaining_weight'])
        except (TypeError, ValueError):
            return False
    else:
        new_used = data.get('used_weight', existing_used)
        new_initial = data.get('initial_weight', existing_initial)
        # 31.2 — fall back to the parent filament's net weight when the spool has no
        # initial_weight of its own (inherit-weight spool). Matches Spoolman's own
        # remaining_weight math and lets the wizard/quick-weigh auto-archive fire.
        if new_initial is None:
            new_initial = existing_filament_weight
        if new_used is None or new_initial is None:
            return False
        try:
            remaining = float(new_initial) - float(new_used)
        except (TypeError, ValueError):
            return False
    if remaining != remaining or remaining > 0:
        return False  # NaN reads as no weight at all; anything above 0 g isn't empty
    # Only inject the auto-settings if the caller didn't provide them.
    if 'archived' not in data:
        data['archived'] = True
    if 'location' not in data:
        # Plant a breadcrumb of the pre-archive location so a later refill
        # can restore it, or ask where it goes after a toolhead (Group 63.1).
        # The caller's own note wins; a spool archived already and Unassigned
        # left no place now, so its note stays as it is.
        if _has_text(existing_location) or not pre_archived:
            notes = _archive_note_extras(existing_extra, existing_location)
            if notes:
                extra = data.get('extra')
                if not isinstance(extra, dict):
                    extra = {}
                    data['extra'] = extra
                for key, value in notes.items():
                    extra.setdefault(key, value)
        data['location'] = ''
        # 13.6 Part B — symmetrically clear the slot binding so the box's
        # slot view drops this spool when FilaBridge unmaps it. Previously
        # auto-archive moved location → '' but left container_slot and the
        # ghost source fields intact, so the dryer-box card kept rendering
        # the spool in its old slot. The unarchive path (refill) already
        # uses fcc_pre_archive_location to restore the location; it doesn't
        # need container_slot to come back, so dropping it here is safe.
        extra = data.get('extra')
        if not isinstance(extra, dict):
            extra = {}
            data['extra'] = extra
        extra['container_slot'] = ''
        extra['physical_source'] = ''
        extra['physical_source_slot'] = ''
    return True


def _refill_remaining(data, existing):
    """The weight a write leaves, as the refill edge reads it, or None when it
    can't be read: a `remaining_weight` without `used_weight` beside it is the
    weight left (Spoolman refuses the pair; the used weight decides; Group 51
    review, engine-5); otherwise the new (or kept) initial weight, else the
    filament's net weight (31.2), less the new (or kept) used weight. A NaN is no
    reading (Group 63: it used to read as weight left, as the archive edge's
    twin never did)."""
    if 'remaining_weight' in data and 'used_weight' not in data:
        try:
            left = float(data['remaining_weight'])
        except (TypeError, ValueError):
            return None
        return None if left != left else left
    new_used = data.get('used_weight', existing.get('used_weight'))
    new_initial = data.get('initial_weight', existing.get('initial_weight'))
    if new_initial is None:
        new_initial = (existing.get('filament') or {}).get('weight')
    if new_used is None or new_initial is None:
        return None
    try:
        left = float(new_initial) - float(new_used)
    except (TypeError, ValueError):
        return None
    return None if left != left else left


def _note_of(existing):
    """The spool's pre-archive note as text, '' for none. An old "UNKNOWN" note
    reads as none (Group 63.1, Claude's call 2: Unknown is never a home)."""
    raw = ((existing or {}).get('extra') or {}).get('fcc_pre_archive_location')
    note = str(raw if raw is not None else '').strip().strip('"').strip()
    return '' if note.upper() == UNKNOWN_PLACE else note


def _extra_of(data):
    """`data`'s extras as a dict it holds (made when it has none)."""
    extra = data.get('extra')
    if not isinstance(extra, dict):
        extra = {}
        data['extra'] = extra
    return extra


def _use_note_up(data, existing):
    """Group 63.1 (Claude's call 3): a spool that leaves the archive uses its note
    up, wherever it goes, so no stale note sends it anywhere later. Written ''
    (the extras merge keeps a key left out) only when the record holds one, and
    never over a note the caller sent itself."""
    if _has_text(((existing or {}).get('extra') or {}).get('fcc_pre_archive_location')):
        _extra_of(data).setdefault('fcc_pre_archive_location', '')


def _take_off_on_refill(data, existing):
    """A refilled spool taken off the place it was archived at: Unassigned, its
    slot and trail blank, its before-the-box note used up, as an archive takes a
    spool off (`_archive_note_extras`). A key the caller sent is kept."""
    data['location'] = ''
    extra = _extra_of(data)
    for key in ('container_slot', 'physical_source', 'physical_source_slot'):
        extra.setdefault(key, '')
    if _has_text(((existing or {}).get('extra') or {}).get('fcc_pre_box_location')):
        extra.setdefault('fcc_pre_box_location', '')


def _places():
    """(the active printer map, locations.json's rows by upper-cased LocationID),
    or (None, None) when locations.json can't be read: a corrupt file raises, and
    one the disk refused answers [] with locations_db.last_read_failed() (Group 63
    review, K35: read as no rows, the head was no head)."""
    try:
        locations_db.forget_read_failure()
        listed = locations_db.load_locations_list() or []
        if locations_db.last_read_failed() is True:
            raise OSError("locations.json couldn't be read")
        printer_map = locations_db.get_active_printer_map() or {}
        rows = {str(r.get('LocationID', '')).strip().upper(): r for r in listed if isinstance(r, dict)}
        return printer_map, rows
    except Exception as e:
        state.logger.warning(f"63.1: couldn't read the locations: {e}")
        return None, None


def _held_by(lid, sid):
    """The spools other than `sid` filed exactly at `lid` now, from one strict read
    (an archived spool isn't listed), or None when Spoolman can't be read."""
    try:
        return [r.get('id') for r in (get_spools_at_location_detailed_strict(lid) or [])
                if not r.get('is_ghost') and str(r.get('id')) != str(sid)
                and _place_text(r.get('location')).upper() == lid]
    except Exception as e:
        state.logger.warning(f"63.1: couldn't read {lid} for #{sid}: {e}")
        return None


def _refill_ask(sid, place, rows):
    """What the page asks with after a refill that left a toolhead (Group 63.1;
    Derek, 2026-11-18: "ask on a spool correction that adds weight back, to either
    place it back where it was (Possibly a toolhead) or just assign to the room for
    now, or possibly scann/select a new location"): the head it left, as its note
    or record names it; the room that head stands in by the location tree ('' for
    none); and the spools on it now ([] when it is free, None when unread)."""
    lid = str(place).strip().upper()
    return {'place': str(place).strip(),
            'room': locations_db.known_room_of(lid, list((rows or {}).values())),
            'held_by': _held_by(lid, sid)}


def _back_in_stock_warning(sid, remaining, why):
    """Group 42.3c's words for a refilled spool that couldn't go where it was (its
    grams left out when there is no reading: an untick). Under 1 g it says "less than
    1 g", and at 0 g or below "0 g": rounded to a whole number, a refill to 0.3 g read
    "back in stock (0 g)" of a spool FCC had just put back for having filament left,
    and an untick 0.3 g over its total "(-0 g)" (2026-12-05 check, older; the load
    refusal's under-1 g words, logic.py, had the same rounding)."""
    if not isinstance(remaining, (int, float)) or isinstance(remaining, bool) or remaining != remaining:
        grams = ""
    elif remaining <= 0:
        grams = " (0 g)"
    elif remaining < 1:
        grams = " (less than 1 g)"
    else:
        grams = f" ({remaining:.0f} g)"
    return (f"#{sid} is back in stock{grams}, but {why}, so it is Unassigned — "
            f"scan it to where you put it.")


def _box_runs_another(box, head, sid):
    """Whether another spool runs on `head` from single-slot box `box` now (a spool
    deployed from the box that is on that head), from one strict read of the box;
    True when the box can't be read, so its attachment is kept (Group 63 review,
    K24: a spool taken off a head after the next spool from the same PolyDryer was
    loaded there let the box go, and the Quick-Swap grid lost it). A stale
    attachment shows with Unbind; a lost one shows nothing."""
    box, head = str(box).strip().upper(), str(head).strip().upper()
    try:
        items = get_spools_at_location_detailed_strict(box) or []
    except Exception as e:
        state.logger.warning(f"kept {box} attached to {head} for #{sid}: couldn't read the box ({e})")
        return True
    others = [it.get('id') for it in items
              if isinstance(it, dict) and it.get('is_ghost') and str(it.get('id')) != str(sid)
              and _place_text(it.get('deployed_to')).upper() == head]
    if others:
        state.logger.info(f"kept {box} attached to {head}: #{others[0]} runs on it from there")
    return bool(others)


def _refill_place_taken(existing, lid, rows):
    """Why a refilled spool can't stay at `lid`, the place it is archived at (Group
    63.2's protection), or None when it can stay: a place that holds one spool (a
    single-slot dryer box, a Max Spools 1 row) that another spool is in or claims
    now, or a multi-slot box whose slot it held another spool claims now (the one
    slot rule, locations_db.box_slot_claims). A place FCC can't read counts as
    taken. Anywhere else (a shelf, a cart, a room, a box it holds no slot of) it
    stays. A toolhead is asked about before this (`_refill_outcome`)."""
    row = rows.get(lid)
    sid = existing.get('id')
    one = locations_db.holds_one_spool_place(row)
    slot = locations_db.norm_slot((existing.get('extra') or {}).get('container_slot'))
    multi = (bool(slot) and isinstance(row, dict)
             and str(row.get('Type', '')).strip() == locations_db.DRYER_BOX_TYPE)
    if not (one or multi):
        return None
    try:
        # Filed there, or deployed from there: either holds the place (42.2).
        items = [it for it in (get_spools_at_location_detailed_strict(lid) or [])
                 if _place_text(it.get('location')).upper() == lid]
    except Exception as e:
        state.logger.warning(f"63.2: couldn't read {lid} for #{sid}: {e}")
        return f"FCC couldn't read {lid} from Spoolman"
    if one:
        others = [it.get('id') for it in items if str(it.get('id')) != str(sid)]
        return (f"{lid} now holds " + ", ".join(f"#{h}" for h in others)) if others else None
    claims, _own, _ghost = locations_db.box_slot_claims(row, lid, items, [sid])
    holders = claims.get(slot) or []
    return (f"{lid} slot {slot} now holds " + ", ".join(f"#{h}" for h in holders)) if holders else None


def _refill_outcome(data, existing):
    """Mutates `data` in place to set archived=False when:
      - the existing spool is currently archived, AND
      - the post-update remaining_weight is > 0,
    and decides where it goes. Returns (warning or None, ask or None).

    Symmetric counterpart to `_auto_archive_on_empty`. If the user mistakenly
    weighs a spool down to 0 (auto-archiving it) and then corrects the weight
    via Quick-Weigh / weigh-out / wizard, the spool comes back into stock
    automatically: the user shouldn't have to bounce into Spoolman to recover
    from a typo.

    Where it goes (Group 63.1; Derek, 2026-11-18: "I think if we ask on a spool
    correction that adds weight back ... would probably be the best option
    instead of just auto assigning", then "only after a tool head"):
      - The caller names a place (`location` in data: the move engine loading it
        onto a head): there, as always.
      - It is archived AT a place (moved there while archived, or archived in
        place: 63.2's spool FCC couldn't take off, or a tick in the wizard): on a
        toolhead (the engine's one-spool rule, locations_db.head_holds_one_spool)
        it is taken off the head and the page asks where it goes (`ask`), since a
        spool being weighed is in the person's hand; at a one-spool place or a
        box slot another spool holds now (63.2's protection) it is taken off with
        42.3c's warning; anywhere else it stays where it is (Claude's call 1:
        a spool moved while archived is not dragged back to an older place).
      - It is Unassigned, where an archive leaves it: a note naming a toolhead
        moves it nowhere and the page asks (`ask`: the head, its room, who is on
        it now); a note naming any other place sends it back there, unless that
        place holds one spool and another spool is there now, or is gone
        (`_unarchive_destination`, 42.3c's warning); no note, or an old "UNKNOWN"
        one (Claude's call 2), leaves it Unassigned.
    Whatever the outcome, the note is used up (Claude's call 3), an untick of a
    spool still at 0 g included; Unassigned, that one moves nowhere, and archived
    AT a place it is judged as a refill there is (Group 63 review, C1). A place
    FCC can't read the locations for counts as taken (K18).

    The caller's explicit intent always wins: if the payload already sets
    `archived` or `location`, we leave those keys alone. A payload that sets
    `archived: True` keeps the spool archived, so it gets no location restore
    either (a deduct charging an archived spool is not a refill; Group 43 review).

    Group 51.1: only a WEIGHT write is a refill. A write that carries neither
    `used_weight` nor `initial_weight` (a move's location and trail, the `ID:`
    label-verify scan's flag, a label-queue flag) used to read the record's own
    weight, so it un-archived a spool archived by hand with weight left, and an
    extra-only write also sent it back to its pre-archive place. Now such a spool
    stays archived wherever the write put it (Derek's 43.2 rule: an archived spool
    stays archived). An explicit `archived: False` is the caller un-archiving it.
    A `remaining_weight` write is a weight write too (Group 51 review, engine-5):
    the weigh-out row's fallback sends the weight left, and Spoolman works out
    `used_weight` from it.
    """
    if not existing or not existing.get('archived') or data.get('archived') is True:
        return None, None
    weighed = any(k in data for k in ('used_weight', 'initial_weight', 'remaining_weight'))
    untick = data.get('archived') is False
    if not weighed and not untick:
        return None, None
    remaining = _refill_remaining(data, existing)
    empty = remaining is None or remaining <= 0
    if empty and not untick:
        # Still empty, or no reading: the archive stays.
        return None, None
    if 'archived' not in data:
        data['archived'] = False
    _use_note_up(data, existing)
    if 'location' in data:
        return None, None
    sid = existing.get('id')
    where = _place_text(existing.get('location'))
    note = _note_of(existing)
    if empty and not where:
        # An untick of a spool still at 0 g takes it out of the archive where it
        # is: Unassigned, its note used up (Claude's call 3).
        return None, None
    if not where and not note:
        return None, None
    printer_map, rows = _places()
    if where:
        # Archived AT a place. Group 63 review: an untick at 0 g gets the same
        # protection as a refill (C1: 63.2's stuck spool is always at 0 g, and an
        # untick put it back in stock on its head, beside the spool loaded there
        # since), and a place FCC can't tell (locations.json unreadable) counts as
        # taken (K18: it came back in stock on its head, its trail kept).
        if rows is None:
            _take_off_on_refill(data, existing)
            return _back_in_stock_warning(sid, remaining, "FCC couldn't check where it was"), None
        lid = where.upper()
        if locations_db.head_holds_one_spool(lid, printer_map, rows):
            _take_off_on_refill(data, existing)
            return None, _refill_ask(sid, where, rows)
        why = _refill_place_taken(existing, lid, rows)
        if why is None:
            return None, None
        _take_off_on_refill(data, existing)
        return _back_in_stock_warning(sid, remaining, why), None
    if rows is None:
        # Group 63 review, round 2 (K35 on the note path, the common one): FCC can't
        # tell what the noted place is (locations.json corrupt, or refused by the
        # disk), so it stays Unassigned with 42.3c's warning, never a guess: read as
        # "a place with no row", a head with a spool on it got this one too.
        return _back_in_stock_warning(sid, remaining, "FCC couldn't check where it was"), None
    if locations_db.head_holds_one_spool(note.upper(), printer_map, rows):
        return None, _refill_ask(sid, note, rows)
    dest, warning = _unarchive_destination(existing, note, remaining)
    data['location'] = dest
    return warning, None


def _auto_unarchive_on_refill(data, existing):
    """`_refill_outcome`, answering its warning alone (what its callers before
    Group 63 read)."""
    return _refill_outcome(data, existing)[0]


def _unarchive_destination(existing, prev_loc, remaining):
    """Group 42.3c — where an auto-unarchived spool goes: back to where it was
    archived from, unless that place holds one spool and another spool is there
    now. A print that used a spool up archived it off its toolhead; if a
    different spool was loaded there since, a later weight correction put the
    old spool back on top of it (I5-9: two spools on one head).

    Derek, 2026-10-13 (option A): then it goes to Unassigned, with a 7-second
    warning naming the spool on the head, as an ejected spool with no saved home
    does. Claude's call 22: a place FCC can't read, or that no longer exists,
    counts as taken; a remembered Printer label counts only spools filed on the
    printer itself. A place with no locations.json row is gone only if no live
    spool is filed there either (Group 42 review): a Spoolman-native location FCC
    shows from its spools was restored before 42.3c and still is.

    Group 63.2: a place that isn't a head and holds one spool (a single-slot
    dryer box such as a PolyDryer, a row whose Max Spools is 1) is checked too: a
    spool filed there, or deployed from there (it is in the box all the same),
    sends the refilled spool to Unassigned with the warning. A shelf, cart, room
    or multi-slot box is restored with no read. Since Group 63.1 the refill edge
    asks after a toolhead before it gets here; the head branch serves a Printer
    row's note and a direct caller.
    Returns (location, warning or None)."""
    loc = str(prev_loc).strip().strip('"')
    lid = loc.upper()
    sid = existing.get('id')
    # One reader with the refill edge (_places): a file the disk refused reads as
    # unreadable, not as "no rows" (Group 63 review, round 2: read as no rows, a
    # head with another spool on it was "a Spoolman-native place in use").
    printer_map, rows = _places()
    if rows is None:
        why = "FCC couldn't check where it was"
    elif lid not in printer_map and lid not in rows:
        try:
            in_use = any(not r.get('is_ghost') for r in (get_spools_at_location_detailed_strict(lid) or []))
        except Exception as e:
            state.logger.warning(f"42.3c: couldn't read {lid} for #{sid}: {e}")
            in_use = None
        if in_use:
            return loc, None
        why = f"FCC couldn't read {lid} from Spoolman" if in_use is None else f"{lid} no longer exists"
    elif lid in printer_map or locations_db.is_head_or_printer_type(str(rows[lid].get('Type', '')).strip()):
        try:
            holders = [r.get('id') for r in (get_spools_at_location_detailed_strict(lid) or [])
                       if not r.get('is_ghost') and str(r.get('id')) != str(sid)
                       and str(r.get('location') or '').strip().strip('"').upper() == lid]
        except Exception as e:
            state.logger.warning(f"42.3c: couldn't read {lid} for #{sid}: {e}")
            holders = None
        if holders == []:
            return loc, None
        why = (f"FCC couldn't read {lid} from Spoolman" if holders is None
               else f"{lid} now holds " + ", ".join(f"#{h}" for h in holders))
    elif locations_db.holds_one_spool_place(rows[lid]):
        try:
            holders = [r.get('id') for r in (get_spools_at_location_detailed_strict(lid) or [])
                       if str(r.get('id')) != str(sid)
                       and str(r.get('location') or '').strip().strip('"').upper() == lid]
        except Exception as e:
            state.logger.warning(f"63.2: couldn't read {lid} for #{sid}: {e}")
            holders = None
        if holders == []:
            return loc, None
        why = (f"FCC couldn't read {lid} from Spoolman" if holders is None
               else f"{lid} now holds " + ", ".join(f"#{h}" for h in holders))
    else:
        return loc, None
    return '', _back_in_stock_warning(sid, remaining, why)


def _release_box_on_archive(sid, data, existing, pre_archived):
    """Group 42.1b — a spool printed (or weighed) to empty is archived and taken
    off its head by _auto_archive_on_empty. Derek's rule says a single-slot box
    lets go when its own spool leaves the head "by any path", so this edge
    releases the spool's own box (the trail it carried on the head). A later
    force_unassign (the weigh-out's second call) then finds nothing to release.

    Only on the archive edge, or on the refill edge when it takes a spool off the
    head it was archived on (Group 63.1: a spool being weighed is in the person's
    hand), only when THIS update cleared the location (so a box is never released
    while its spool is still on the head), and best-effort: it never changes the
    write's result or LAST_SPOOLMAN_ERROR."""
    try:
        if data.get('location') != '':
            return
        archive_edge = bool(data.get('archived')) and not pre_archived
        refill_off = bool(pre_archived) and data.get('archived') is False
        if not (archive_edge or refill_off):
            return
        head = str((existing or {}).get('location') or '').strip().strip('"').upper()
        if not head or head not in locations_db.get_active_printer_map():
            return
        box = str(((existing or {}).get('extra') or {}).get('physical_source') or '').strip().strip('"').upper()
        if not box or box == head:
            return
        # Group 63 review (K24): a spool weighed back into stock off a head it was
        # archived on lets its box go only while no other spool runs on that head
        # from that box (the next spool from the same PolyDryer, loaded since).
        if refill_off and _box_runs_another(box, head, sid):
            return
        if locations_db.detach_single_slot_box(box, head):
            why = "was archived empty" if archive_edge else "was weighed back into stock off it"
            state.add_log_entry(f"🔓 {box} detached from {head} — its spool #{sid} {state.esc(why)}", "INFO")
    except Exception as e:
        state.logger.warning(f"42.1b archive-edge box release skipped for #{sid}: {e}")


def _place_text(loc):
    """A spool's location as text, '' for none (Unassigned)."""
    return str(loc or '').strip().strip('"')


def _archive_line(sid, data, existing, after, emptied):
    """The Activity Log line for a landed write that archived spool `sid`, worded
    from what the write did (Group 54 review R1-2). The archive edge's own archive
    (`emptied`: it read the spool as empty) keeps its words, "📦 Auto-archived Spool
    #N (remaining weight hit 0)"; any other archive (the wizard's Archived box, a
    page's own `archived: true` on a spool FCC couldn't read) is "📦 Archived Spool
    #N". Then where the spool is: "moved to UNASSIGNED" only when the write blanked
    the location of a spool that had one, "moved to <place>" for a place the write
    named, else where it is now ("still at <place>", "still Unassigned"), from
    `after` (the record Spoolman answered, or a re-read) or FCC's own read; nothing
    when neither says. The place is escaped: the Activity Log is HTML, and a
    Spoolman location is free text.

    With no read of the spool before the write (review R4-3), FCC can't know
    whether the spool was archived already, or already where the write puts it (a
    print charge on a spool archived by hand sends `archived: true` and its own
    place), so the line is a state, never an archive or a move: "📦 Spool #N is
    archived — at <place>" ("— Unassigned"), from `after`, else the place the write
    named, else no place, and "(FCC couldn't read it before this write)"."""
    read = isinstance(existing, dict) and existing.get('id') is not None
    if not read:
        if isinstance(after, dict) and after.get('id') is not None:
            now = _place_text(after.get('location'))
        elif 'location' in data:
            now = _place_text(data.get('location'))
        else:
            now = None
        where = ('' if now is None
                 else f" — at {html.escape(now, quote=False)}" if now else " — Unassigned")
        return f"📦 Spool #{sid} is archived{where} (FCC couldn't read it before this write)"
    head = (f"📦 Auto-archived Spool #{sid} (remaining weight hit 0)" if emptied
            else f"📦 Archived Spool #{sid}")
    was = _place_text(existing.get('location'))
    if 'location' in data:
        now = _place_text(data.get('location'))
        if not now:
            return f"{head} — {'still Unassigned' if was == '' else 'moved to UNASSIGNED'}"
        verb = 'still at' if was is not None and was.upper() == now.upper() else 'moved to'
        return f"{head} — {verb} {html.escape(now, quote=False)}"
    now = _place_text(after.get('location')) if isinstance(after, dict) and after.get('id') is not None else was
    if now is None:
        return head
    return f"{head} — still at {html.escape(now, quote=False)}" if now else f"{head} — still Unassigned"


def _unarchive_line(sid, data, existing, ask=None):
    """The Activity Log line for a landed write that took spool `sid` out of the
    archive (Group 54 review R1-2: written once the write lands, never before).
    Group 63.1: a refill after a toolhead (`ask`) says it is Unassigned for now and
    that FCC asks where it goes; one the refill took off the place it was archived
    at says so. Places are escaped (the log is HTML)."""
    # A weight write refilled it; otherwise the caller un-archived it
    # itself (the move engine loading it onto a head, an untick).
    weighed = any(k in data for k in ('used_weight', 'initial_weight', 'remaining_weight'))
    head = (f"📤 {'Auto-unarchived' if weighed else 'Un-archived'} Spool #{sid} "
            f"({'weight refilled' if weighed else 'back in stock'}) — ")
    was = _place_text((existing or {}).get('location'))
    if isinstance(ask, dict) and ask.get('place'):
        return (f"{head}Unassigned for now: it came off {html.escape(str(ask['place']), quote=False)}, "
                f"and FCC asks where it goes")
    if data.get('location') == '' and was:
        return f"{head}taken off {html.escape(was, quote=False)}, now Unassigned"
    # Where it is now: the place this write names, else where it already
    # was (an untick names none; 2026-10-20 review, engine-4).
    restored_to = (data['location'] if 'location' in data
                   else (existing.get('location') or '')) or 'UNASSIGNED'
    return (f"{head}{'restored to' if weighed else 'now at'} "
            f"{html.escape(str(restored_to), quote=False)}")


def _log_archive_change(sid, data, existing, after, pre_archived, emptied, unarchive_warning,
                        refill_ask=None):
    """Write the Activity Log line(s) of a LANDED write that archived spool `sid`,
    or took it out of the archive (with the 42.3c warning when it couldn't go back
    where it was, and Group 63.1's words when FCC asks where it goes). Group 54
    review R1-2: these used to be written before the PATCH, so a write Spoolman
    refused, or FCC refused itself, read as done. Best-effort: a log failure never
    changes the write's result."""
    try:
        if data.get('archived') and not pre_archived:
            state.add_log_entry(_archive_line(sid, data, existing, after, emptied), "INFO", "00ccff")
        if pre_archived and data.get('archived') is False:
            state.add_log_entry(_unarchive_line(sid, data, existing, refill_ask), "INFO", "00ccff")
    except Exception as e:
        state.logger.warning(f"Archive log line for #{sid} skipped: {e}")
    if unarchive_warning:
        # Every surface logs it; the weight screens also toast it at 7 s
        # (/api/spool/update and the wizard pass `fcc_warning` on).
        try:
            state.add_log_entry(f"⚠️ {unarchive_warning}", "WARNING", "ffaa00")
        except Exception:
            pass


def update_spool(sid, data, archive_on_empty=True):
    """Returns the updated spool dict on success, or None on failure.

    The last Spoolman error message is stashed in module-global
    LAST_SPOOLMAN_ERROR so callers can surface the actual rejection
    reason to the UI. Use update_spool_or_raise for paths that must
    never silent-fail (slot assignment, label-confirm, force-move).

    `archive_on_empty` (Group 54.7; Derek, 2026-11-07: the weigh screens'
    "Auto-Archive 0g" switch off means off): False skips the archive edge
    (`_auto_archive_on_empty`) entirely, so a weight write that leaves nothing
    is written as it is: no `archived` added, no location blank, no pre-archive
    note, no trail blanks, so no "Auto-archived" line and no box release (a
    caller's own `archived` / `location` still go as sent). The refill edge
    still runs, so a refill still un-archives a spool, and an archived spool
    weighed to 0 g stays archived where it is. /api/spool/update passes it only
    for a request whose `auto_archive` is JSON false.

    The archive edge runs only on a record FCC read (one with an id; review R1-1,
    2026-11-09). With none (no answer, Spoolman's 404 body, or a 5xx's JSON error
    body, which get_spool hands back as a dict with no id), FCC doesn't know where
    the spool is, and the edge would blank its location and trail blind: no note,
    and nothing could release its single-slot box afterwards (the edge saw no head,
    and a later force-unassign found the trail blank). So an unread spool goes out
    as the caller sent it: the weigh-out fallback's own `archived: true` archives
    it where it is, and the page's force-unassign then takes it off its head and
    releases the box. That covers a write with the weight left (Group 54.6) and a
    used plus initial weight alike. A record read with no capacity still runs it.

    The "📦 … archived" and "📤 … un-archived" Activity Log lines are written only
    once the write has landed (review R1-2, 2026-11-09): after Spoolman's OK, or,
    for a PATCH whose answer never came, once a re-read shows the change landed
    (`_after_unanswered_write`). They used to be written before the PATCH, so a
    write Spoolman refused, or FCC refused itself, read as done, and the archive
    line said "remaining weight hit 0 — moved to UNASSIGNED" for every
    `archived: true`; `_archive_line` now words it from what the write did.
    """
    global LAST_SPOOLMAN_ERROR
    sm_url, _ = config_loader.get_api_urls()
    existing, pre_archived = {}, False   # read by the except branch's archive-edge check
    emptied, unarchive_warning, patch_sent = False, None, False   # likewise (review R1-2)
    refill_ask = None   # Group 63.1: after a toolhead, the page asks where it goes
    clears = {}   # how the extras this write clears are written (_plan_extra_clears)
    # Group 63.5: a lost answer's verdict is this write's, never an earlier one's.
    _unanswered_slot().pop(str(sid), None)
    # Group 67.1: and so is what its read found (archived_before_write).
    _before_write_slot().pop(str(sid), None)
    try:
        # [ALEX FIX] Intercept "UNASSIGNED" and coerce into empty string for Spoolman API
        if 'location' in data and isinstance(data['location'], str):
            if data['location'].strip().upper() == 'UNASSIGNED':
                data['location'] = ''

        # Fetch the existing spool once — used for the used_weight cap AND the
        # auto-archive-on-empty check below. Cheaper than two round-trips.
        existing = get_spool(sid) or {}
        # A record FCC read has an id (review R1-1, above).
        read_ok = isinstance(existing, dict) and existing.get('id') is not None
        # Group 67.1: whether the spool was archived before this write, for a caller
        # whose own read of it failed (archived_before_write).
        _before_write_slot()[str(sid)] = bool(existing.get('archived', False)) if read_ok else None

        # [ALEX FIX] Ensure used_weight never crashes SQLAlchemy due to constraint by artificially capping to initial_weight
        if 'used_weight' in data:
            current_initial = data.get('initial_weight', existing.get('initial_weight'))
            if current_initial is not None and data['used_weight'] > current_initial:
                state.logger.warning(f"Capping used_weight {data['used_weight']} to initial_weight {current_initial} for Spool {sid}")
                data['used_weight'] = current_initial

        # Auto-archive + unassign when remaining weight hits 0, unless the caller
        # switched the edge off (Group 54.7) or FCC couldn't read the spool (R1-1).
        pre_archived = existing.get('archived', False)
        if archive_on_empty and read_ok:
            emptied = _auto_archive_on_empty(
                data,
                existing.get('initial_weight'),
                existing.get('used_weight'),
                existing_location=existing.get('location'),
                existing_filament_weight=(existing.get('filament') or {}).get('weight'),
                existing_extra=existing.get('extra'),
                pre_archived=bool(pre_archived),
            )

        # Group 63.1 (Claude's call 4): every archive writes its note. The edge
        # wrote it when it took the spool off its place; an archive that leaves the
        # spool where it is, or names its place (a tick in the wizard, a page's own
        # `archived: true`), notes nowhere, so an older note can't outlive it: a
        # later refill would have sent the spool to that older place.
        if read_ok and data.get('archived') is True and not pre_archived:
            extra = data.get('extra') if isinstance(data.get('extra'), dict) else {}
            if ('fcc_pre_archive_location' not in extra
                    and _has_text((existing.get('extra') or {}).get('fcc_pre_archive_location'))):
                _extra_of(data)['fcc_pre_archive_location'] = ''

        # Symmetric auto-unarchive: weight went from 0 back to >0 on an archived
        # spool. Restores the pre-archive location when the breadcrumb is present
        # (Group 42.3c: unless a one-spool place there holds another spool now;
        # the warning then says so), or, after a toolhead, asks (Group 63.1:
        # `refill_ask`, for the page). Its line, like the archive's, is written
        # once the write lands (review R1-2).
        unarchive_warning, refill_ask = _refill_outcome(data, existing)

        # Merge extras with the existing record so a PATCH that replaces `extra`
        # (a Spoolman that does) can't wipe siblings. Use the RAW (still-wrapped)
        # form via _get_raw_extras + pre-sanitize the caller's extras, so the
        # merged dict is fully wire-form. Skipping the late sanitize on
        # the merged dict avoids double-wrapping already-wrapped values.
        data = _without_null_extra(data)
        if isinstance(data.get('extra'), dict):
            existing_extras = _get_raw_extras('spool', sid)
            if existing_extras is None:
                # The pre-merge read FAILED. Merging against `{}` would produce
                # the caller's PARTIAL dict, and Spoolman replaces the whole
                # `extra` sub-document on PATCH — so the write would wipe every
                # sibling. Refuse loudly instead; a failed write is recoverable,
                # a silent wipe is not. (Group 36.)
                LAST_SPOOLMAN_ERROR = PREMERGE_READ_REFUSAL
                state.logger.error(
                    f"update_spool({sid}): {LAST_SPOOLMAN_ERROR}"
                )
                return None
            caller_sanitized = sanitize_outbound_data({'extra': data['extra']}).get('extra', {})
            clears = _plan_extra_clears('spool', existing_extras, caller_sanitized)
            data = dict(data)  # don't mutate caller
            data['extra'] = _merge_extras_with_existing(existing_extras, caller_sanitized, clears)
            clean_data = data
        else:
            clean_data = sanitize_outbound_data(data)
        # A bare requests.patch has NO default timeout — it blocks the worker
        # thread until the OS gives up, which on an unreachable/wedged Spoolman
        # is effectively forever. This is the single highest-traffic write in the
        # app (every move, deduct, weigh-out, and each spool of a bulk move), so a
        # hang here starves request threads — the L28 frontend-lockup class.
        # 15s, deliberately LONGER than the 2-5s used elsewhere in this module.
        # `timeout` is a READ timeout, so a Spoolman that ACCEPTS and APPLIES the
        # PATCH but answers slowly raises ReadTimeout — which this function
        # cannot distinguish from a rejection, since both return None.
        #
        # That matters because at least one caller treats a reported failure as
        # RETRYABLE and is NOT idempotent: the cancel-deduct confirm re-queues
        # the spool as a fresh pending review, and the retry re-reads the CURRENT
        # used_weight (already including the write that silently landed) and adds
        # the review's grams on top — deducting twice for one cancelled print.
        # 15s matches the floor tests/test_filament_attributes_bulk_api.py
        # already adopted for the same reason ("the dev container + Spoolman can
        # blow a tight read timeout even though the request itself is fine").
        # Still bounded, so a wedged Spoolman cannot pin the worker forever —
        # which was the original defect this fix exists for.
        patch_sent = True
        r = requests.patch(f"{sm_url}/api/v1/spool/{sid}", json=clean_data, timeout=15)
        if r.ok:
            LAST_SPOOLMAN_ERROR = None
            out = r.json()
            # The write landed: now its archive / un-archive line (review R1-2).
            _log_archive_change(sid, data, existing, out, pre_archived, emptied, unarchive_warning,
                                refill_ask)
            _release_box_on_archive(sid, data, existing, pre_archived)
            _note_uncleared_extras('spool', sid, clears, out)
            if unarchive_warning and isinstance(out, dict):
                # Logged above; the weight screens also toast it at 7 s
                # (/api/spool/update and the wizard pass `fcc_warning` on).
                out['fcc_warning'] = unarchive_warning
            if refill_ask and isinstance(out, dict):
                # Group 63.1: the page that made the write asks where it goes
                # (/api/spool/update and the wizard pass `refill_ask` on).
                out['fcc_refill_ask'] = refill_ask
            return out
        err_body = r.text
        state.logger.error(f"Failed to update spool {sid}: {r.status_code} - {err_body}")
        refused = f"HTTP {r.status_code}: {err_body[:400]}"
        LAST_SPOOLMAN_ERROR = refused
        _say_unknown_field(refused, "spool")
    except Exception as e:
        state.logger.error(f"API Error updating spool {sid}: {e}")
        LAST_SPOOLMAN_ERROR = str(e)[:400]
        if patch_sent:   # an error before the PATCH wrote nothing
            _after_unanswered_write(sid, data, existing, pre_archived, emptied, unarchive_warning,
                                    refill_ask)
    return None


_LANDED_EPS_G = 0.05   # grams: Spoolman keeps weights as floats


def _sent_place_key(value):
    """A location in the one form a landed check compares: quotes and blanks
    stripped, upper-cased, "UNASSIGNED" read as '' (the Unassigned list)."""
    s = _place_text(value).upper()
    return '' if s == 'UNASSIGNED' else s


def landed_as_sent(rec, sent):
    """Whether spool record `rec`, read back after a write whose answer was lost,
    holds what `sent` asked (the write update_spool sent, as its edges left it: the
    used-weight cap, the archive's `archived` and `location`): True when every
    weight it sent, its `archived` and its location match; False when any doesn't
    (a read-back of a spool that is gone, with no id, is False too); None when FCC
    can't tell (a value the record doesn't hold, or a write naming none of them).

    Group 63.5: the one verdict on a lost answer, moved here from routes_inventory
    (Group 54 review R5-2), so update_spool's own re-read and /api/spool/update's
    answer can't judge the same write two ways."""
    if not isinstance(rec, dict) or rec.get('id') is None:
        return False
    unknown, checked = False, False
    for key in ('used_weight', 'initial_weight', 'remaining_weight'):
        if key not in sent or (key == 'remaining_weight' and 'used_weight' in sent):
            continue   # with both, Spoolman takes the used weight
        try:
            want, held = float(sent[key]), float(rec.get(key))
        except (TypeError, ValueError):
            unknown = True
            continue
        if key == 'remaining_weight':
            # Spoolman stores a weight left as used = max(initial - left, 0), so one
            # above the spool's capacity reads back as the capacity (review R6-6).
            try:
                want = min(want, float(rec.get('initial_weight')))
            except (TypeError, ValueError):
                pass
        if abs(held - want) > _LANDED_EPS_G:
            return False
        checked = True
    if 'archived' in sent:
        if bool(rec.get('archived')) != bool(sent['archived']):
            return False
        checked = True
    if 'location' in sent:
        if _sent_place_key(rec.get('location')) != _sent_place_key(sent.get('location')):
            return False
        checked = True
    return None if (unknown or not checked) else True


# Group 63.5: what update_spool's own re-read after a lost answer found, per thread
# and spool id, for the caller that made the write (/api/spool/update) to take once
# (`take_unanswered`), so it reads nothing more and answers from the same verdict
# the Activity Log line came from, with the 42.3c warning and the refill question.
_UNANSWERED = threading.local()


def _unanswered_slot():
    slot = getattr(_UNANSWERED, 'by_sid', None)
    if slot is None:
        slot = _UNANSWERED.by_sid = {}
    return slot


def _before_write_slot():
    slot = getattr(_UNANSWERED, 'archived_before', None)
    if slot is None:
        slot = _UNANSWERED.archived_before = {}
    return slot


def archived_before_write(sid):
    """Whether spool `sid` was archived just before this thread's last update_spool
    of it, from update_spool's own read: True / False, or None when that read gave
    no spool (or this thread hasn't written it). Group 67.1: /api/spool/update's
    `auto_archived` for a save whose own read of the spool failed, taken once,
    right after the write it is about: update_spool clears it as each write
    starts, so a later write of the same spool (the save's own take-off) puts its
    own read there."""
    return _before_write_slot().pop(str(sid), None)


def take_unanswered(sid):
    """update_spool's re-read of spool `sid` after this thread's last write to it
    lost its answer, taken once: {'record', 'answered', 'landed', 'warning',
    'refill_ask'} (`record` and `answered` as get_spool_answer gives them,
    `landed` landed_as_sent's verdict; the warning and the question only when an
    un-archive landed), or None when update_spool read nothing back (a write that
    neither archives nor un-archives a spool). update_spool clears it for the spool
    as each write starts, so it is always this thread's last write's."""
    return _unanswered_slot().pop(str(sid), None)


def _after_unanswered_write(sid, data, existing, pre_archived, emptied=False, unarchive_warning=None,
                            refill_ask=None):
    """A PATCH whose answer never came may still have landed: update_spool's
    `timeout` is a READ timeout (a print deduct that empties a spool, a weigh-out
    to 0). When the write would archive the spool, or take it out of the archive,
    read it again (one read: get_spool_answer, judged by landed_as_sent), keep the
    verdict for the caller (`take_unanswered`, Group 63.5: /api/spool/update used
    to read it a second time and judge it its own way, so the two could disagree,
    and its answer lost the 42.3c warning), and if the change landed:
      - write its Activity Log line(s), as for an answered write (Group 54 review
        R1-2: never before the write lands, so one that never landed reads as
        nothing, and one that did still says so);
      - for an archive that blanked the location, or a refill that took a spool off
        the head it was archived on, release the spool's own single-slot box
        (Group 42 review: the deduct re-reads and counts such a charge as landed,
        and nothing could release the box afterwards: the spool is off the head and
        its trail is cleared).
    Never changes the result or LAST_SPOOLMAN_ERROR (get_spool_answer leaves it
    alone)."""
    try:
        if not isinstance(data, dict) or not isinstance(existing, dict):
            return
        archiving = bool(data.get('archived')) and not pre_archived
        unarchiving = bool(pre_archived) and data.get('archived') is False
        if not (archiving or unarchiving):
            return
        rec, answered = get_spool_answer(sid)
        landed = landed_as_sent(rec, data) if isinstance(rec, dict) else None
        _unanswered_slot()[str(sid)] = {
            'record': rec, 'answered': answered, 'landed': landed,
            'warning': unarchive_warning if (landed and unarchiving) else None,
            'refill_ask': refill_ask if (landed and unarchiving) else None,
            # Group 63 review, round 2: the PATCH took the spool off its place itself
            # (the archive edge ran), so landed or not it is never left archived
            # there, and /api/spool/update writes nothing down for archive_takeoff.
            'blanked': 'location' in data and not _place_text(data.get('location')),
        }
        if not landed:
            return   # unreadable, gone, or not what the write put there: it didn't land
        if archiving:
            _log_archive_change(sid, data, existing, rec, pre_archived, emptied, None)
        else:
            _log_archive_change(sid, data, existing, rec, pre_archived, emptied, unarchive_warning,
                                refill_ask)
        _release_box_on_archive(sid, data, existing, pre_archived)
    except Exception as e:
        state.logger.warning(f"Re-read of #{sid} after an unanswered write skipped: {e}")


def update_spool_or_raise(sid, data):
    """Same as update_spool but raises SpoolmanRejection on failure.

    Use on paths that genuinely should never silent-fail. Caller is
    responsible for the try/except + user-facing error surface."""
    result = update_spool(sid, data)
    if result is None:
        raise SpoolmanRejection(LAST_SPOOLMAN_ERROR)
    return result

def create_spool(data):
    """Creates a new spool via POST to Spoolman. Sets LAST_SPOOLMAN_ERROR on a
    refusal and clears it on success, as the other writers do (Group 53.2: it
    never did, so a caller read an earlier write's refusal as this one's)."""
    global LAST_SPOOLMAN_ERROR
    sm_url, _ = config_loader.get_api_urls()
    try:
        if 'location' in data and isinstance(data['location'], str):
            if data['location'].strip().upper() == 'UNASSIGNED':
                data['location'] = ''
                
        # [ALEX FIX] Ensure used_weight never crashes SQLAlchemy due to constraint on creation
        if 'used_weight' in data and 'initial_weight' in data:
            if data['used_weight'] > data['initial_weight']:
                state.logger.warning(f"Capping used_weight {data['used_weight']} to initial_weight {data['initial_weight']} during creation.")
                data['used_weight'] = data['initial_weight']
        
        clean_data = sanitize_outbound_data(data)
        r = requests.post(f"{sm_url}/api/v1/spool", json=clean_data, timeout=5)
        if r.ok:
            LAST_SPOOLMAN_ERROR = None
            return r.json()
        state.logger.error(f"Failed to create spool: {r.status_code} - {r.text}")
        refused = f"HTTP {r.status_code}: {r.text[:400]}"
        LAST_SPOOLMAN_ERROR = refused
        _say_unknown_field(refused, "spool")
    except Exception as e:
        state.logger.error(f"API Error creating spool: {e}")
        LAST_SPOOLMAN_ERROR = str(e)[:400]
    return None

# Group 52.2: the pre-merge extras read gets a second try after a short pause.
# Module constants so a test can set the pause to 0.
_RAW_EXTRAS_ATTEMPTS = 2
_RAW_EXTRAS_RETRY_DELAY_S = 0.5


def _get_raw_extras(entity, eid):
    """Fetch existing extras WITHOUT parse_inbound_data unwrapping.
    Spoolman stores text-type extras as JSON-encoded strings — `"225"`
    over the wire decodes to the 5-char Python string `"225"` (with
    quote chars). When we merge those with caller-provided extras and
    PATCH back, the wrapped form must be preserved so Spoolman's
    text-type validator accepts them. Calling get_filament() runs
    parse_inbound_data which strips the outer quotes; the round-trip
    then sends `225` (parses as int) and Spoolman 400s.

    Returns `{}` for a record that genuinely has no extras, and **None** when
    the read FAILED. Group 36 — those two used to be the same value, which made
    a read blip indistinguishable from an empty record: the merge then produced
    just the caller's partial dict, and because Spoolman's PATCH replaces the
    whole `extra` sub-document, the write silently wiped every sibling. That is
    the 2026-05-19 wipe class re-entering through the back door, and it is not
    hypothetical — the read is a bare 3s request against the same NAS Spoolman
    whose timeouts caused the losses this module now retries around.

    Group 52.2: TWO attempts, `_RAW_EXTRAS_RETRY_DELAY_S` apart, because a
    single Spoolman blip used to refuse the write (update_spool, update_filament
    and update_vendor all refuse on None). Only "no answer" is retried: a
    transport error or timeout, a 5xx, or a body that isn't JSON. A 4xx is an
    answer (a deleted record stays deleted), so it refuses at once. After two
    failures the answer is None and the write is refused exactly as before, up
    to ~3.5 s later than it used to be.

    Deliberately calls `requests.get` DIRECTLY (resolved from THIS module)
    rather than routing through `http_retry`: `http_retry` resolves `requests`
    from its OWN module namespace, while the tests patch the seam as
    `spoolman_api.requests`. Routing through the helper would silently escape
    that seam on the app's hottest write path, which is exactly the "patch a
    collaborator on its defining module" rule in CLAUDE.md. The retry loop lives
    here for that reason."""
    try:
        sm_url, _ = config_loader.get_api_urls()
    except Exception:
        return None
    for attempt in range(_RAW_EXTRAS_ATTEMPTS):
        if attempt:
            time.sleep(_RAW_EXTRAS_RETRY_DELAY_S)
        try:
            r = requests.get(f"{sm_url}/api/v1/{entity}/{eid}", timeout=3)
        except Exception:
            continue                      # no answer: try again
        if r.ok:
            try:
                return (r.json() or {}).get('extra') or {}
            except Exception:
                continue                  # a garbled answer: try again
        status = getattr(r, 'status_code', None)
        if isinstance(status, int) and 400 <= status < 500:
            return None                   # an answer; asking again won't change it
    return None


# Keys that are owned by perform_smart_move / perform_smart_eject /
# perform_force_unassign — i.e. mutated as a side-effect of physical
# location changes. The wizard, quick-edit, and any future "edit
# spool fields" surface MUST NOT write these directly: doing so
# silently re-deploys or unseats spools and is the root of Item 4
# in Feature-Buglist (editing a slotted spool's filament data via
# the wizard wiped its toolhead assignment).
SYSTEM_MANAGED_EXTRAS = frozenset({
    "container_slot",
    "physical_source",
    "physical_source_slot",
    # Owned by _auto_archive_on_empty / _auto_unarchive_on_refill.
    "fcc_pre_archive_location",
    # 18.2 Part A — set when an audit parks a spool it didn't find at
    # UNKNOWN: <PLACE>:<slot>@<YYYY-MM-DD>, where FCC last had it, the slot
    # possibly empty (Group 58; an older note is the bare place). A note for
    # a person, shown by audit_lost_from: nothing reads it back to send a
    # spool home, no "recovery scan" exists. Never user-editable (would lose
    # the note).
    "fcc_pre_audit_location",
    # Group 42.6 — where a spool sat before it went into a single-slot box
    # (a PolyDryer), so ejecting it out of the box puts it back there.
    # Written and cleared only by the move engine and the eject.
    "fcc_pre_box_location",
})


def compute_dirty_extras(existing_extras, requested_extras, *, system_managed=frozenset()):
    """Returns the subset of requested_extras whose values differ from existing.

    Stripped from the input before diffing:
      - any key in `system_managed` (regardless of value).
    Returns a (dirty_dict, stripped_keys_list) tuple so callers can log
    which system-managed keys the upstream surface tried to send.

    Comparison is string-based (str(a) != str(b)) so wire-form values
    that arrive as JSON-encoded strings compare equal to their parsed
    Python forms — sidesteps the parse_inbound_data unwrapping wrinkle
    callers used to have to remember.

    Used by api_edit_spool_wizard (Item 4 fix). Future write surfaces
    (vendor edit modal, manufacturer edit modal, etc.) should also
    funnel through this helper so the system-managed allow-list is
    enforced uniformly.
    """
    existing = existing_extras or {}
    requested = requested_extras or {}
    stripped = []
    dirty = {}
    for k, v in requested.items():
        if k in system_managed:
            stripped.append(k)
            continue
        if _is_delete_sentinel(v):
            # 23.4 — a delete-sentinel for a key that's already absent/blank is
            # a no-op (the merge leaves an empty key as it is). Don't let it
            # manufacture a dirty set — and a spurious no-change PATCH — on an
            # otherwise unchanged save (the wizard re-emits a sentinel for every
            # blank shown extra on edit, many of which were never set). Blank
            # in any form, raw or parsed (2026-10-21): absent (a clear on
            # Spoolman 0.26+ drops the key), or a stored '""', '[]' or
            # '[null, null]' (an older Spoolman's clear, or FCC's own '' writes).
            if not _extra_is_blank(existing.get(k)):
                dirty[k] = v
            continue
        if str(v) != str(existing.get(k)):
            dirty[k] = v
    return dirty, stripped


# 23.4 — Delete-sentinel for clearing an extra. Because `_merge_extras_with_existing`
# starts from the FULL existing extras and only overlays keys the caller SENT, an
# OMITTED key means "keep" — so a blanked field could never be deleted (the
# omit-means-keep guard that protects siblings also blocked deletions). A caller
# that wants to CLEAR a key sends this sentinel as the value; the merge turns it
# into the write that clears that field (below), and the sentinel itself never
# reaches Spoolman. Omitting a key still means "keep" (siblings safe), and so
# does None (sanitize_outbound_data drops it); only an explicit sentinel clears.
# MUST stay in sync with the frontend constant `window.FCC_DELETE_EXTRA`
# (inv_core.js).
DELETE_EXTRA_SENTINEL = "__FCC_DELETE_EXTRA__"


def _is_delete_sentinel(v):
    """True when a requested extra value is the explicit delete sentinel.
    Strips surrounding quotes/whitespace so it matches whether or not
    sanitize_outbound_data has JSON-wrapped the value (JSON_STRING_FIELDS keys
    arrive wrapped as '"__FCC_DELETE_EXTRA__"')."""
    if v is None:
        return False
    return str(v).strip().strip('"').strip() == DELETE_EXTRA_SENTINEL


# --- How a clear is written (2026-10-21) ------------------------------------
#
# The merge used to POP a sentinel'd key, so the PATCH left it out. That cleared
# it only where Spoolman REPLACES `extra` on a PATCH: a filament's and a vendor's,
# up to Spoolman 0.25. A spool's `extra` has merged key by key since 0.22 (so a
# spool extra never cleared), and since 0.26 every entity merges: a key the PATCH
# leaves out is KEPT, and only a JSON null drops one (0.26 takes null for every
# field type; before it, a null was a 422 for the whole PATCH). Dev and prod run
# 0.27.0, where emptying a Product Link, a max temperature or a vendor's website
# kept the old value. So a clear is now a WRITE of the value that clears the field:
#   - on a Spoolman known to take it (0.26 or newer, from GET /api/v1/info): JSON
#     null, for every field type. The row is dropped, so the key is gone from
#     every read, as Spoolman's own form clears a field.
#   - else (an older Spoolman, or its version can't be read) the type's own empty
#     value where every version has one: text or datetime '""' (a JSON empty
#     string; FCC reads it back as blank), an integer or float range
#     '[null, null]', a multi-choice '[]', a single choice whose choices include
#     ""; else (an integer, float, boolean or single choice, or a type only
#     guessed from a string value) the key is left out, which clears it where the
#     PATCH replaces `extra`. A null is never sent to an older Spoolman (a 422 for
#     the whole PATCH), and no value the field's type refuses is ever sent: one
#     bad key gets the whole PATCH refused.
# Whatever Spoolman still holds after the write is said in the Activity Log and
# on the answer (_note_uncleared_extras). The type comes from Spoolman's field
# list (GET /api/v1/field/<entity>, read only when a write clears a key that holds
# a value, kept _FIELD_SCHEMA_TTL_S), else FCC's own registry below, else the
# stored value's shape (a string reads as text, guessed).

_TEXT_CLEAR = '""'
# A plan entry: leave the key out of the PATCH, because no value this Spoolman
# takes would clear it. Never sent; the merge drops the key.
_LEAVE_OUT = object()
# Spoolman takes a JSON null for an extra (and drops the row) from this version.
_NULL_CLEARS_FROM = (0, 26, 0)
_FIELD_SCHEMA_TTL_S = 60.0
_SPOOLMAN_VERSION_TTL_S = 600.0
_FIELD_SCHEMA_CACHE = {}        # (Spoolman url, entity) -> (monotonic time, {key: field definition})
_SPOOLMAN_VERSION_CACHE = {}    # Spoolman url -> (monotonic time, version tuple)

# FCC's own extra fields and their types: what setup-and-rebuild/setup_fields.py
# registers (app startup self-heals the REQUIRED_*_EXTRAS below). Read for a
# clear only when Spoolman's field list can't be read; tests/test_extras_clear_027.py
# keeps it in step with setup_fields.py.
_FCC_EXTRA_FIELD_TYPES = {
    'spool': {
        'physical_source': 'text', 'physical_source_slot': 'text', 'container_slot': 'text',
        'fcc_pre_archive_location': 'text', 'fcc_pre_audit_location': 'text',
        'fcc_pre_box_location': 'text', 'needs_label_print': 'boolean', 'is_refill': 'boolean',
        'spool_temp': 'text', 'product_url': 'text', 'purchase_url': 'text', 'spool_type': 'choice',
        'prusament_manufacturing_date': 'text', 'prusament_length_m': 'text',
    },
    'filament': {
        'filament_attributes': 'choice', 'shore_hardness': 'choice', 'slicer_profile': 'choice',
        'needs_label_print': 'boolean', 'sample_printed': 'boolean', 'product_url': 'text',
        'purchase_url': 'text', 'sheet_link': 'text', 'price_total': 'text',
        'original_color': 'text', 'drying_temp': 'text', 'drying_time': 'text',
        'flush_multiplier': 'text', 'nozzle_temp_max': 'text', 'bed_temp_max': 'text',
        'multi_color_direction': 'text',
        # The Low stock list's Excluded mark (stock_report.py, 2026-10-20).
        'fcc_stock_excluded': 'text', 'fcc_stock_excluded_note': 'text', 'fcc_stock_excluded_at': 'text',
    },
    'vendor': {'website': 'text'},
}
_FCC_MULTI_CHOICE_EXTRAS = frozenset({('filament', 'filament_attributes')})
# Group 67's D1: each of FCC's fields by the label setup_fields.py and FCC's start give it,
# so a save refused for one and FCC's start name it as Spoolman's own pages do.
# tests/test_fields_said_67_d1.py keeps it in step with setup_fields.py and the
# REQUIRED_*_EXTRAS below, key for key with _FCC_EXTRA_FIELD_TYPES.
_FCC_EXTRA_FIELD_LABELS = {
    'spool': {
        'physical_source': 'Physical Source', 'physical_source_slot': 'Physical Source Slot',
        'container_slot': 'Container / MMU Slot', 'fcc_pre_archive_location': 'Pre-Archive Location (system)',
        'fcc_pre_audit_location': 'Pre-Audit Location (system)',
        'fcc_pre_box_location': 'Pre-Box Location (system)', 'needs_label_print': 'Needs Label Print',
        'is_refill': 'Is Refill', 'spool_temp': 'Temp Resistance', 'product_url': 'Product Page Link',
        'purchase_url': 'Purchase Link', 'spool_type': 'Spool Type',
        'prusament_manufacturing_date': 'Manufacturing Date', 'prusament_length_m': 'Length (m)',
    },
    'filament': {
        'filament_attributes': 'Filament Attributes', 'shore_hardness': 'Shore Hardness',
        'slicer_profile': 'Slicer Profile', 'needs_label_print': 'Needs Label Print',
        'sample_printed': 'Sample Printed', 'product_url': 'Product Page Link', 'purchase_url': 'Purchase Link',
        'sheet_link': 'Sheet Row Link', 'price_total': 'Price (w/ Tax)', 'original_color': 'Original Color',
        'drying_temp': 'Drying Temp', 'drying_time': 'Drying Time', 'flush_multiplier': 'Flush Multiplier',
        'nozzle_temp_max': 'Nozzle Temp Max', 'bed_temp_max': 'Bed Temp Max',
        'multi_color_direction': 'Multi-Color Direction', 'fcc_stock_excluded': 'Excluded From Low Stock',
        'fcc_stock_excluded_note': 'Excluded From Low Stock: Note',
        'fcc_stock_excluded_at': 'Excluded From Low Stock: Since',
    },
    'vendor': {'website': 'Vendor Website'},
}


def _extra_is_blank(value):
    """True when an extra holds no value, read in Spoolman's raw wire form or in
    FCC's parsed form: absent (None), an empty or blank string ('""' raw), an empty
    list ('[]') or an open range ('[null, null]'). False, 0 and every other value
    are values."""
    if value is None:
        return True
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return True
        try:
            value = json.loads(text)
        except ValueError:
            return False              # a parsed string with something in it
        if value is None:
            return True
        if isinstance(value, str):
            return not value.strip()
    if isinstance(value, list):
        return all(item is None for item in value)
    return False


def _without_null_extra(data):
    """`data` without an `"extra": null`, which Spoolman 0.27 answers with a 500
    (its merge iterates the map). None never meant "clear every extra" in FCC."""
    if isinstance(data, dict) and 'extra' in data and data['extra'] is None:
        return {k: v for k, v in data.items() if k != 'extra'}
    return data


def _spoolman_version():
    """Spoolman's version as a tuple of three ints, e.g. (0, 27, 0), from
    GET /api/v1/info, kept _SPOOLMAN_VERSION_TTL_S; None when it can't be read."""
    try:
        sm_url, _ = config_loader.get_api_urls()
    except Exception:
        return None
    now = time.monotonic()
    hit = _SPOOLMAN_VERSION_CACHE.get(sm_url)
    if hit and now - hit[0] < _SPOOLMAN_VERSION_TTL_S:
        return hit[1]
    try:
        r = requests.get(f"{sm_url}/api/v1/info", timeout=3)
        body = r.json() if getattr(r, 'ok', False) else None
    except Exception as e:
        state.logger.warning(f"Spoolman version read failed: {e}")
        return None
    nums = re.findall(r'\d+', str(body.get('version') or '')) if isinstance(body, dict) else []
    if len(nums) < 2:
        return None
    version = tuple(int(n) for n in (nums + ['0'])[:3])
    _SPOOLMAN_VERSION_CACHE[sm_url] = (now, version)
    return version


def _spoolman_takes_null():
    """True when Spoolman is known to take a JSON null for an extra (0.26 or
    newer); False when it is older or its version can't be read."""
    version = _spoolman_version()
    return version is not None and version >= _NULL_CLEARS_FROM


def _extra_field_schema(entity):
    """{key: field definition} for one entity's extra fields, as Spoolman lists
    them (GET /api/v1/field/<entity>), kept _FIELD_SCHEMA_TTL_S; None when the
    list can't be read (a failed read isn't kept)."""
    try:
        sm_url, _ = config_loader.get_api_urls()
    except Exception:
        return None
    now = time.monotonic()
    hit = _FIELD_SCHEMA_CACHE.get((sm_url, entity))
    if hit and now - hit[0] < _FIELD_SCHEMA_TTL_S:
        return hit[1]
    try:
        r = requests.get(f"{sm_url}/api/v1/field/{entity}", timeout=3)
        rows = r.json() if getattr(r, 'ok', False) else None
    except Exception as e:
        state.logger.warning(f"Spoolman {entity} field list read failed: {e}")
        return None
    if not isinstance(rows, list):
        return None
    schema = {str(f['key']): f for f in rows if isinstance(f, dict) and f.get('key')}
    _FIELD_SCHEMA_CACHE[(sm_url, entity)] = (now, schema)
    return schema


def _field_def_from_value(raw_value):
    """A field definition read from a stored value's shape, for a key whose type
    neither Spoolman nor FCC's registry could say: a string reads as text, marked
    `type_guessed` (it may as well be a single choice, which refuses '""')."""
    try:
        data = json.loads(raw_value) if isinstance(raw_value, str) else raw_value
    except ValueError:
        data = raw_value
    if isinstance(data, bool):
        return {'field_type': 'boolean'}
    if isinstance(data, (int, float)):
        return {'field_type': 'float'}            # integer or float: neither has an empty value
    if isinstance(data, list):
        if all(isinstance(item, str) for item in data):
            return {'field_type': 'choice', 'multi_choice': True}
        return {'field_type': 'float_range'}
    return {'field_type': 'text', 'type_guessed': True}


def _clear_field_def(entity, key, raw_value, schema):
    """The field definition a clear of `key` goes by: Spoolman's (`schema`), else
    FCC's own registry, else the stored value's shape. None when Spoolman's list
    was read and has no such field: there is nothing it would keep."""
    if schema is not None:
        field = schema.get(key)
        return field if isinstance(field, dict) else None
    ftype = _FCC_EXTRA_FIELD_TYPES.get(entity, {}).get(key)
    if ftype:
        return {'field_type': ftype, 'multi_choice': (entity, key) in _FCC_MULTI_CHOICE_EXTRAS}
    return _field_def_from_value(raw_value)


def _clear_value(field, null_ok):
    """The wire value that clears an extra of this field definition (None is a
    JSON null), or _LEAVE_OUT when no value this Spoolman takes would clear it."""
    if null_ok:
        return None                   # 0.26+: valid for every type; the row is dropped
    field = field or {}
    if field.get('type_guessed'):
        # Only a string value said "text": a single choice refuses '""', and
        # with it the whole PATCH.
        return _LEAVE_OUT
    ftype = str(field.get('field_type') or 'text')
    if ftype in ('text', 'datetime'):
        return _TEXT_CLEAR
    if ftype in ('integer_range', 'float_range'):
        return '[null, null]'
    if ftype == 'choice':
        if field.get('multi_choice'):
            return '[]'
        if '' in (field.get('choices') or ()):
            return _TEXT_CLEAR
    return _LEAVE_OUT


def _plan_extra_clears(entity, existing_extras, requested_extras):
    """How each extra the caller clears is written: {key: wire value, or
    _LEAVE_OUT}. Only keys sent as the delete sentinel that hold a value now: a
    clear of an absent or already-blank key changes nothing and reads nothing. A
    system-managed key is never cleared this way (_merge_extras_with_existing)."""
    existing = existing_extras or {}
    keys = [k for k, v in (requested_extras or {}).items()
            if _is_delete_sentinel(v) and k not in SYSTEM_MANAGED_EXTRAS
            and not _extra_is_blank(existing.get(k))]
    if not keys:
        return {}
    schema = _extra_field_schema(entity)
    plan, null_ok = {}, None
    for key in keys:
        field = _clear_field_def(entity, key, existing.get(key), schema)
        if field is None:
            plan[key] = _LEAVE_OUT
            continue
        if null_ok is None:
            null_ok = _spoolman_takes_null()      # kept _SPOOLMAN_VERSION_TTL_S
        plan[key] = _clear_value(field, null_ok)
    return plan


def _note_uncleared_extras(entity, eid, clears, out):
    """After a write that cleared extras: say which ones Spoolman still holds (its
    PATCH answer is the whole record). A WARNING in the Activity Log, and on the
    answer as `fcc_uncleared_extras` (the keys) and `fcc_uncleared_note` (the
    sentence the doors pass on as their `warning`). Never raises."""
    try:
        if not clears or not isinstance(out, dict):
            return
        extra = out.get('extra') if isinstance(out.get('extra'), dict) else {}
        kept = sorted(k for k in clears if not _extra_is_blank(extra.get(k)))
        if not kept:
            return
        label = {'spool': 'Spool', 'filament': 'Filament', 'vendor': 'Manufacturer'}.get(entity, str(entity))
        # Each field by the name Spoolman shows (the field list the plan read is
        # still kept), else by its key.
        schema = _extra_field_schema(entity) or {}
        names = [str((schema.get(k) or {}).get('name') or k) for k in kept]
        what = f"{', '.join(names)} {'was' if len(kept) == 1 else 'were'} not cleared"
        if any(clears[k] is _LEAVE_OUT for k in kept):
            version = _spoolman_version()
            if version is None:
                why = ("FCC couldn't read Spoolman's version to pick how to clear that kind of field: "
                       "try again in a moment")
            else:
                why = (f"Spoolman {'.'.join(str(n) for n in version)} can't clear that kind of field; "
                       f"0.26 or newer can")
        else:
            why = "Spoolman kept the old value"
        note = f"{label} #{eid}: {what} ({why})."
        state.add_log_entry(f"⚠️ {html.escape(note, quote=False)}", "WARNING", "ffaa00")
        out['fcc_uncleared_extras'] = kept
        out['fcc_uncleared_note'] = note
    except Exception as e:
        state.logger.warning(f"uncleared-extras check for {entity} #{eid} skipped: {e}")


def _merge_extras_with_existing(existing_extras, requested_extras, clears=None):
    """Overlay the caller's extras on the record's existing ones, so a partial
    update keeps every sibling whether Spoolman merges a PATCH's `extra` key by
    key (0.26 and newer) or replaces it (a filament's and a vendor's up to 0.25,
    where `{extra: {nozzle_temp_max: '"225"'}}` alone wiped product_url,
    purchase_url, original_color, ...). Requested values win on conflict;
    existing-only keys ride along untouched.

    A requested value equal to DELETE_EXTRA_SENTINEL CLEARS that key: `clears`
    (from _plan_extra_clears) says with which value, and a key it maps to
    _LEAVE_OUT is dropped from the PATCH instead. Without a plan (a direct
    caller), a key that holds a value is cleared as a text extra ('""'). A key
    with nothing in it now is left as it is, and a system-managed key is never
    cleared this way. The sentinel itself is never forwarded to Spoolman.

    Existing extras must be the RAW Spoolman form (still-wrapped JSON-encoded
    strings) — see `_get_raw_extras`; the caller's are sanitized first
    (sanitize_outbound_data), so the merged dict goes out as it is."""
    merged = dict(existing_extras or {})
    for k, v in (requested_extras or {}).items():
        if not _is_delete_sentinel(v):
            merged[k] = v
            continue
        if k in SYSTEM_MANAGED_EXTRAS:
            # 23.4 defense-in-depth: the clear-sentinel must NEVER unseat a
            # slotted spool. container_slot / physical_source(_slot) and the
            # auto-archive/audit breadcrumbs are owned solely by
            # perform_smart_move / perform_smart_eject; any user-edit surface
            # forwarding the sentinel for one is a bug. Keep the existing
            # value (compute_dirty_extras also strips these, this is the
            # primitive-level backstop for direct callers).
            state.logger.warning(
                f"Ignored delete-sentinel on system-managed extra '{k}' (slot-binding protection)"
            )
            continue
        if clears is not None:
            if k not in clears:
                continue              # nothing in it now: keep it as it is
            value = clears[k]
        elif _extra_is_blank(merged.get(k)):
            continue
        else:
            value = _TEXT_CLEAR
        if value is _LEAVE_OUT:
            merged.pop(k, None)
        else:
            merged[k] = value
    return merged


# Group 67.3 (C6): a filament or vendor write waits as long as a spool write does. It is
# a READ timeout: the request has gone out, and Spoolman may be waiting on its database
# (up to 60 s on SQLite). At 2 s a slow Spoolman showed a failure for a write that
# landed; a write whose answer is lost all the same is read back once (_read_back_lost).
_ENTITY_WRITE_TIMEOUT_S = 15
_READ_BACK_TIMEOUT_S = 3

_CALLER_READS_BACK = threading.local()


@contextlib.contextmanager
def caller_reads_back():
    """update_filament / update_vendor made inside it don't read a lost answer back
    themselves (Group 67.3): for a caller that reads its own writes back, in an order
    of its own (the manufacturer merge, Group 66.9, whose reads around its delete are
    placed with care). The write fails as it always did, and the caller decides."""
    was = getattr(_CALLER_READS_BACK, 'on', False)
    _CALLER_READS_BACK.on = True
    try:
        yield
    finally:
        _CALLER_READS_BACK.on = was


def _same_as_sent(key, want, held):
    """One field of a write against its read-back: True / False, or None when FCC can't
    compare them (a list, an object, a value of another kind)."""
    if want is None:
        return held is None or held == ''
    if isinstance(want, bool):
        return held is want if isinstance(held, bool) else None
    if isinstance(want, (int, float)):
        if held is None:
            return False
        if isinstance(held, bool) or not isinstance(held, (int, float)):
            return None
        return math.isclose(float(want), float(held), rel_tol=1e-9, abs_tol=1e-6)
    if isinstance(want, str):
        if held is None:
            return want == ''
        if not isinstance(held, str):
            return None
        if 'hex' in key:   # color_hex, multi_color_hexes: a hex's case says nothing
            return want.lower() == held.lower()
        return want == held
    return None


def _same_extra(want, held):
    """An extra as sent (its wire form, JSON text) against its read-back: compared as the
    JSON it holds, so '["a", "b"]' and '["a","b"]' are one value."""
    if held is None:
        return False
    if not isinstance(want, str) or not isinstance(held, str):
        return None
    try:
        return json.loads(want) == json.loads(held)
    except ValueError:
        return want == held


def _landed_as_sent_record(eid, rec, sent, clears):
    """Whether record `rec`, read back raw (extras in their wire form) after a write
    whose answer was lost, holds what `sent` (the PATCH body as it went out) asked:
    True when every field it sent reads back as sent; False when one doesn't (or the
    answer isn't record `eid`'s own); None when FCC can't tell: a field it can't
    compare, or an extra being cleared that Spoolman still holds (a write that landed
    can leave one, as `_note_uncleared_extras` says). Group 67.3 (C6). `vendor_id`
    reads back as the record's `vendor.id`; a number matches within a millionth; text
    exactly (a hex in any case); an extra as the JSON it holds; a clear reads back
    blank or gone."""
    if not is_record_of(rec, eid):
        return False
    unknown = checked = False
    for key, want in (sent or {}).items():
        if key == 'extra':
            continue
        if key == 'vendor_id':
            vendor = rec.get('vendor')
            held = rec['vendor_id'] if 'vendor_id' in rec else (
                vendor.get('id') if isinstance(vendor, dict) else None)
        else:
            held = rec.get(key)
        same = _same_as_sent(key, want, held)
        if same is False:
            return False
        if same is None:
            unknown = True
        else:
            checked = True
    sent_extra = (sent or {}).get('extra')
    if isinstance(sent_extra, dict):
        held_extra = rec.get('extra') if isinstance(rec.get('extra'), dict) else {}
        for key, want in sent_extra.items():
            held = held_extra.get(key)
            if key in (clears or {}) or want is None:
                if _extra_is_blank(held):
                    checked = True
                else:
                    unknown = True   # cleared, or the write never landed: FCC can't tell
                continue
            same = _same_extra(want, held)
            if same is False:
                return False
            if same is None:
                unknown = True
            else:
                checked = True
    if unknown or not checked:
        return None
    return True


def _read_back_lost(entity, eid, sent, clears):
    """After a write of `entity` `eid` whose answer was lost (write_may_have_landed), one
    raw read of the record (Group 67.3, C6): the record (parsed, as a write answers it)
    when it holds every field `sent` asked, else None, and the write stays failed. Only
    a write Spoolman may have taken is read back: never a refusal it answered, FCC's own,
    or one that never connected. One hub.log WARNING either way. Never raises."""
    err = LAST_SPOOLMAN_ERROR
    if getattr(_CALLER_READS_BACK, 'on', False) or not write_may_have_landed(err):
        return None
    sm_url, _ = config_loader.get_api_urls()
    url = f"{sm_url}/api/v1/{entity}/{eid}"
    label = {'filament': 'Filament', 'vendor': 'Manufacturer'}.get(entity, str(entity))
    try:
        r = requests.get(url, timeout=_READ_BACK_TIMEOUT_S)
        rec = r.json() if getattr(r, 'ok', False) else None
    except Exception as e:
        state.logger.warning(
            f"{label} {eid}: the answer to its write was lost ({err}), and reading it back failed "
            f"too ({type(e).__name__}: {e}), so FCC can't tell whether it saved.")
        return None
    verdict = _landed_as_sent_record(eid, rec, sent, clears) if isinstance(rec, dict) else None
    if verdict:
        state.logger.warning(
            f"{label} {eid}: the answer to its write was lost ({err}), but reading it back shows "
            f"it saved as sent, so it counts as saved.")
        return rec   # raw, as a write's own answer is
    why = ("it doesn't hold what was sent" if verdict is False
           else "FCC couldn't compare what it holds with what was sent")
    state.logger.warning(
        f"{label} {eid}: the answer to its write was lost ({err}), and reading it back {why}: "
        f"left as failed (it may still land).")
    return None


def update_filament(fid, data):
    """Returns the updated filament dict on success, or None on failure.
    The last Spoolman error message is stashed in module-global
    LAST_SPOOLMAN_ERROR for callers that want to surface the actual
    rejection reason to the UI (see api_update_filament).

    When `data['extra']` is a partial dict, we fetch the existing record and
    merge so a Spoolman that REPLACES `extra` on PATCH (up to 0.25) doesn't
    silently nuke unrelated extras. Without this, every partial PATCH was
    wiping fields the user cared about (the bug behind the spools-252/253 +
    filament 157 incident where product_url / purchase_url / original_color all
    disappeared after a single 'Use Scanned' click). An extra sent as the
    delete sentinel is cleared (_plan_extra_clears); one Spoolman still holds
    afterwards is named on the answer (`fcc_uncleared_note`)."""
    global LAST_SPOOLMAN_ERROR
    sm_url, _ = config_loader.get_api_urls()

    data = _without_null_extra(data)
    clears = {}
    if isinstance(data.get('extra'), dict):
        # Sanitize ONLY the caller's extras up-front (canonical wire form).
        # Then merge against the RAW existing extras which are already in
        # wire form. Skip the late sanitize on the merged dict — running
        # it twice on already-wrapped values would double-wrap and the
        # literal quote chars would leak (the original product_url bug).
        existing_extras = _get_raw_extras('filament', fid)
        if existing_extras is None:
            # The pre-merge read FAILED. Merging against `{}` would produce
            # the caller's PARTIAL dict, and Spoolman replaces the whole
            # `extra` sub-document on PATCH — so the write would wipe every
            # sibling. Refuse loudly instead; a failed write is recoverable,
            # a silent wipe is not. (Group 36.)
            LAST_SPOOLMAN_ERROR = PREMERGE_READ_REFUSAL
            state.logger.error(
                f"update_filament({fid}): {LAST_SPOOLMAN_ERROR}"
            )
            return None
        caller_sanitized = sanitize_outbound_data({'extra': data['extra']}).get('extra', {})
        clears = _plan_extra_clears('filament', existing_extras, caller_sanitized)
        data = dict(data)  # don't mutate caller's payload
        data['extra'] = _merge_extras_with_existing(existing_extras, caller_sanitized, clears)
        sanitized = data
    else:
        sanitized = sanitize_outbound_data(data)
    try:
        r = requests.patch(f"{sm_url}/api/v1/filament/{fid}", json=sanitized,
                           timeout=_ENTITY_WRITE_TIMEOUT_S)
        if r.ok:
            LAST_SPOOLMAN_ERROR = None
            out = r.json()
            _note_uncleared_extras('filament', fid, clears, out)
            return out
        err_body = r.text
        state.logger.error(f"Failed to update filament {fid}: {r.status_code} - {err_body}")
        refused = f"HTTP {r.status_code}: {err_body[:400]}"
        LAST_SPOOLMAN_ERROR = refused
        _say_unknown_field(refused, "filament")
    except Exception as e:
        state.logger.error(f"API Error updating filament {fid}: {e}")
        LAST_SPOOLMAN_ERROR = str(e)[:400]
        # Group 67.3 (C6): a lost answer may hide a write that landed: read it back once.
        landed = _read_back_lost('filament', fid, sanitized, clears)
        if landed is not None:
            LAST_SPOOLMAN_ERROR = None
            return landed
    return None


def update_filament_or_raise(fid, data):
    """Same as update_filament but raises SpoolmanRejection on failure.

    Use on paths that genuinely should never silent-fail (filament
    label-confirm, manual edit save). Caller handles the try/except
    + user-facing error surface."""
    result = update_filament(fid, data)
    if result is None:
        raise SpoolmanRejection(LAST_SPOOLMAN_ERROR)
    return result


def create_filament(data):
    """Creates a new filament via POST to Spoolman. Sets LAST_SPOOLMAN_ERROR on
    a refusal and clears it on success (Group 53.2): /api/create_filament
    answers a refusal with it (28.B4), and it used to hold an earlier write's."""
    global LAST_SPOOLMAN_ERROR
    sm_url, _ = config_loader.get_api_urls()
    sanitized = sanitize_outbound_data(data)
    try:
        r = requests.post(f"{sm_url}/api/v1/filament", json=sanitized, timeout=5)
        if r.ok:
            LAST_SPOOLMAN_ERROR = None
            return r.json()
        state.logger.error(f"Failed to create filament: {r.status_code} - {r.text}")
        refused = f"HTTP {r.status_code}: {r.text[:400]}"
        LAST_SPOOLMAN_ERROR = refused
        _say_unknown_field(refused, "filament")
    except Exception as e:
        state.logger.error(f"API Error creating filament: {e}")
        LAST_SPOOLMAN_ERROR = str(e)[:400]
    return None


def delete_spool(sid):
    """Hard-delete a spool from Spoolman. Returns True on success, False on
    failure. Populates LAST_SPOOLMAN_ERROR with the rejection body on failure
    so callers can surface the actual reason to the UI."""
    global LAST_SPOOLMAN_ERROR
    sm_url, _ = config_loader.get_api_urls()
    try:
        r = requests.delete(f"{sm_url}/api/v1/spool/{sid}", timeout=10)
        if r.ok:
            LAST_SPOOLMAN_ERROR = None
            return True
        state.logger.error(f"Failed to delete spool {sid}: {r.status_code} - {r.text}")
        LAST_SPOOLMAN_ERROR = f"HTTP {r.status_code}: {r.text[:400]}"
    except Exception as e:
        state.logger.error(f"API Error deleting spool {sid}: {e}")
        LAST_SPOOLMAN_ERROR = str(e)[:400]
    return False


def delete_filament(fid):
    """Hard-delete a filament from Spoolman. Spoolman will refuse to delete
    a filament that still has child spools (HTTP 409 typical) — callers that
    want cascade behavior must delete the child spools first. Populates
    LAST_SPOOLMAN_ERROR on failure."""
    global LAST_SPOOLMAN_ERROR
    sm_url, _ = config_loader.get_api_urls()
    try:
        r = requests.delete(f"{sm_url}/api/v1/filament/{fid}", timeout=10)
        if r.ok:
            LAST_SPOOLMAN_ERROR = None
            return True
        state.logger.error(f"Failed to delete filament {fid}: {r.status_code} - {r.text}")
        LAST_SPOOLMAN_ERROR = f"HTTP {r.status_code}: {r.text[:400]}"
    except Exception as e:
        state.logger.error(f"API Error deleting filament {fid}: {e}")
        LAST_SPOOLMAN_ERROR = str(e)[:400]
    return False


def _as_sentence(words):
    """`words` ending as a sentence, for an answer that says more after them."""
    words = str(words or '').strip()
    return words if words.endswith(('.', '!', '?')) else words + '.'


def _spool_record_ids(entry):
    """(spool id, its filament id) for a list entry that is a spool record: a dict
    whose `id` is an int, not a bool (True is an int), with a `filament` object
    whose `id` is one. None for anything else."""
    def _int_id(v):
        return isinstance(v, int) and not isinstance(v, bool)
    fil = entry.get('filament') if isinstance(entry, dict) else None
    if isinstance(entry, dict) and _int_id(entry.get('id')) and isinstance(fil, dict) and _int_id(fil.get('id')):
        return entry['id'], fil['id']
    return None


SPOOL_LIST_UNREAD_WORDS = "Spoolman's answer couldn't be read."


def read_filament_spools(fid, allow_archived=False, log=True):
    """Group 67.2 (C3): every spool Spoolman lists under filament `fid` (archived
    ones too with `allow_archived`), as (spools, None), or (None, why) when FCC
    couldn't read the list. A list FCC couldn't read is never "no spools": read as
    one, Delete this filament went straight on to delete the filament, the
    filament window said "No spools found", the label flag flagged nothing and
    answered success, and the Prusament scan offered to overwrite the temps of a
    filament in use.

    One rule for every per-filament spool list, Merge Filament's (Group 53.2):
    by `filament.id`, never the deprecated `filament_id` alias (Spoolman answers
    every spool to a query name it doesn't know), and every entry a spool record
    of that filament (a dict whose `id` is an int, with a `filament` object whose
    `id` is `fid`). Without `allow_archived` an archived spool listed anyway is
    left out.

    `why` is a dict:
      kind:    'none' (no answer), 'refused' (an HTTP error), 'unread' (a body
               that isn't JSON, JSON that isn't a list, an entry that isn't a
               spool record), 'foreign' (a spool of another filament) or
               'bad_id' (`fid` isn't a number; nothing was asked);
      status:  the HTTP status, or None;
      words:   a sentence a person can read (refusal_words: no address, no JSON);
      retry:   whether trying again may help: False for a 4xx, a foreign spool
               and a bad id;
      detail:  what came back, for hub.log (the address asked when there was no
               answer);
      foreign: [(spool id, its filament id), ...] for 'foreign'.
    With `log` (the default) one hub.log WARNING says what came back; a caller
    that writes its own line (Merge, whose line names the merge) passes False."""
    def _unread(kind, detail, words, status=None, retry=True, foreign=None):
        if log:
            state.logger.warning(f"Couldn't read the spools of filament {fid} from Spoolman: {detail}")
        return None, {'kind': kind, 'status': status, 'words': words, 'retry': retry,
                      'detail': detail, 'foreign': list(foreign or [])}

    try:
        want = int(str(fid).strip())
    except (TypeError, ValueError):
        return _unread('bad_id', f"{fid!r} isn't a filament number", "That isn't a filament number.",
                       retry=False)
    sm_url, _ = config_loader.get_api_urls()
    url = f"{sm_url}/api/v1/spool?filament.id={want}" + ("&allow_archived=true" if allow_archived else "")
    try:
        r = requests.get(url, timeout=5)
    except Exception as e:
        return _unread('none', f"no answer from {url}: {e}", _as_sentence(refusal_words(str(e))))
    status = getattr(r, 'status_code', None)
    if not r.ok:
        detail = f"HTTP {status}: {(r.text or '')[:400]}"
        return _unread('refused', detail, _as_sentence(refusal_words(detail)), status=status,
                       retry=isinstance(status, int) and status >= 500)
    try:
        listed = r.json()
    except ValueError as e:
        # What came back, not only where parsing stopped (Group 53 review, rd-1).
        return _unread('unread', f"its answer isn't JSON ({e}): HTTP {status}: {(r.text or '')[:400]}",
                       SPOOL_LIST_UNREAD_WORDS, status=status)
    if not isinstance(listed, list):
        return _unread('unread', f"its answer isn't a list of spools: {str(listed)[:200]}",
                       SPOOL_LIST_UNREAD_WORDS, status=status)
    foreign = []
    for entry in listed:
        ids = _spool_record_ids(entry)
        if ids is None:
            return _unread('unread', f"its answer holds an entry that isn't a spool record: {str(entry)[:200]}",
                           SPOOL_LIST_UNREAD_WORDS, status=status)
        if ids[1] != want:
            foreign.append(ids)
    if foreign:
        (sid, other), more = foreign[0], len(foreign) - 1
        others = (f" (and {more} more spool{'' if more == 1 else 's'} of "
                  f"{'another filament' if more == 1 else 'other filaments'})") if more else ""
        return _unread(
            'foreign',
            "its answer holds other filaments' spools: "
            + ", ".join(f"#{s} (filament {f})" for s, f in foreign[:20]) + (" …" if len(foreign) > 20 else ""),
            f"Spoolman listed spool #{sid} under filament #{want}, but it belongs to filament #{other}{others}.",
            status=status, retry=False, foreign=foreign)
    if not allow_archived:
        listed = [s for s in listed if not s.get('archived')]
    return listed, None


def get_vendors():
    """Fetches the list of all vendors from Spoolman."""
    sm_url, _ = config_loader.get_api_urls()
    try:
        r = requests.get(f"{sm_url}/api/v1/vendor", timeout=5)
        if r.ok:
            return r.json()
    except Exception as e:
        state.logger.error(f"API Error fetching vendors: {e}")
    return []

def get_materials() -> list[str]:
    """Fetches a unique list of all materials across all filaments from Spoolman."""
    sm_url, _ = config_loader.get_api_urls()
    materials = set()
    try:
        r = requests.get(f"{sm_url}/api/v1/filament", timeout=5)
        if r.ok:
            for fil in r.json():
                mat = fil.get("material")
                if mat:
                    materials.add(mat)
    except Exception as e:
        state.logger.error(f"API Error fetching materials: {e}")
    return sorted(list(materials))

def create_vendor(data):
    """Creates a brand new vendor via POST to Spoolman.

    Populates LAST_SPOOLMAN_ERROR on rejection so callers (e.g. the wizard's
    create-from-modal flow added in Group 6.2 cleanup) can surface the actual
    rejection body to the user instead of an opaque "rejected" message."""
    global LAST_SPOOLMAN_ERROR
    sm_url, _ = config_loader.get_api_urls()
    sanitized = sanitize_outbound_data(data)
    try:
        r = requests.post(f"{sm_url}/api/v1/vendor", json=sanitized, timeout=5)
        if r.ok:
            LAST_SPOOLMAN_ERROR = None
            return r.json()
        err_body = r.text
        state.logger.error(f"Failed to create vendor: {r.status_code} - {err_body}")
        refused = f"HTTP {r.status_code}: {err_body[:400]}"
        LAST_SPOOLMAN_ERROR = refused
        _say_unknown_field(refused, "vendor")
    except Exception as e:
        state.logger.error(f"API Error creating vendor: {e}")
        LAST_SPOOLMAN_ERROR = str(e)[:400]
    return None


def get_vendor(vid):
    """Returns the vendor dict for `vid`, or None on miss/error."""
    sm_url, _ = config_loader.get_api_urls()
    try:
        r = requests.get(f"{sm_url}/api/v1/vendor/{vid}", timeout=5)
        if r.ok:
            return r.json()
    except Exception as e:
        state.logger.error(f"API Error fetching vendor {vid}: {e}")
    return None


def update_vendor(vid, data):
    """Returns the updated vendor dict on success, or None on failure.
    Mirrors update_filament: stashes Spoolman's rejection body in
    LAST_SPOOLMAN_ERROR so callers can surface it to the UI, merges
    partial `extra` payloads against the existing record so a Spoolman that
    REPLACES `extra` on PATCH (up to 0.25) doesn't wipe sibling extras, and
    clears an extra sent as the delete sentinel (_plan_extra_clears).

    Backs the Manufacturer/Vendor Edit modal V1 (Group 6 — Edit Modal new
    panels). Vendor has no system-managed extras today (SYSTEM_MANAGED_EXTRAS
    is spool-only), but the merge guarantee still matters because we'll
    eventually add vendor-level extras beyond `website` and partial PATCHes
    must not silently drop them."""
    global LAST_SPOOLMAN_ERROR
    sm_url, _ = config_loader.get_api_urls()

    data = _without_null_extra(data)
    clears = {}
    if isinstance(data.get('extra'), dict):
        existing_extras = _get_raw_extras('vendor', vid)
        if existing_extras is None:
            # The pre-merge read FAILED. Merging against `{}` would produce
            # the caller's PARTIAL dict, and Spoolman replaces the whole
            # `extra` sub-document on PATCH — so the write would wipe every
            # sibling. Refuse loudly instead; a failed write is recoverable,
            # a silent wipe is not. (Group 36.)
            LAST_SPOOLMAN_ERROR = PREMERGE_READ_REFUSAL
            state.logger.error(
                f"update_vendor({vid}): {LAST_SPOOLMAN_ERROR}"
            )
            return None
        caller_sanitized = sanitize_outbound_data({'extra': data['extra']}).get('extra', {})
        clears = _plan_extra_clears('vendor', existing_extras, caller_sanitized)
        data = dict(data)  # don't mutate caller's payload
        data['extra'] = _merge_extras_with_existing(existing_extras, caller_sanitized, clears)
        sanitized = data
    else:
        sanitized = sanitize_outbound_data(data)
    try:
        r = requests.patch(f"{sm_url}/api/v1/vendor/{vid}", json=sanitized,
                           timeout=_ENTITY_WRITE_TIMEOUT_S)
        if r.ok:
            LAST_SPOOLMAN_ERROR = None
            out = r.json()
            _note_uncleared_extras('vendor', vid, clears, out)
            return out
        err_body = r.text
        state.logger.error(f"Failed to update vendor {vid}: {r.status_code} - {err_body}")
        refused = f"HTTP {r.status_code}: {err_body[:400]}"
        LAST_SPOOLMAN_ERROR = refused
        _say_unknown_field(refused, "vendor")
    except Exception as e:
        state.logger.error(f"API Error updating vendor {vid}: {e}")
        LAST_SPOOLMAN_ERROR = str(e)[:400]
        # Group 67.3 (C6): a lost answer may hide a write that landed: read it back once.
        landed = _read_back_lost('vendor', vid, sanitized, clears)
        if landed is not None:
            LAST_SPOOLMAN_ERROR = None
            return landed
    return None


def update_vendor_or_raise(vid, data):
    """Same as update_vendor but raises SpoolmanRejection on failure.

    Use on the Vendor Edit modal save path — silent failure there leaves
    the user with no signal that their edit was rejected."""
    result = update_vendor(vid, data)
    if result is None:
        raise SpoolmanRejection(LAST_SPOOLMAN_ERROR)
    return result


def get_vendor_answer(vid):
    """`get_vendor`, saying what happened (Group 66.9): get_filament_answer's
    contract for a vendor (manufacturer), so the two read alike.
      (record, True)  Spoolman answered with JSON. A 404's body is a dict with no
                      id: "answered, no such vendor".
      (None, True)    a 5xx, whatever its body, or a body that isn't JSON.
      (None, False)   it didn't answer (no connection, a timeout).
    The record is the vendor only when it is a dict whose `id` is `vid` (an int,
    not a bool): the caller checks. The record is RAW, as read_vendor_list and
    get_vendor hand it back, so a text extra stays in its wire form for a write
    that copies it (sanitize_outbound_data keeps a value already in that form).
    get_vendor answers None for a 404 and for a blip alike.

    Every answer that isn't vendor `vid`'s record leaves ONE hub.log WARNING line
    saying what came back, as get_filament_answer's do; a caller logs nothing more
    about the read."""
    sm_url, _ = config_loader.get_api_urls()
    url = f"{sm_url}/api/v1/vendor/{vid}"
    try:
        resp = requests.get(url, timeout=3)
    except Exception as e:
        _log_no_vendor(vid, f"no answer from {url} (" + " ".join(f"{type(e).__name__}: {e}".split()) + ")")
        return None, False
    status = getattr(resp, 'status_code', None)
    if isinstance(status, int) and status >= 500:
        _log_no_vendor(vid, f"HTTP {status}: {_log_body(resp)}")
        return None, True
    try:
        rec = resp.json()
    except Exception:
        _log_no_vendor(vid, f"HTTP {status}, not JSON: {_log_body(resp)}")
        return None, True
    if not is_vendor_record(rec, vid):
        _log_no_vendor(vid, f"HTTP {status}: {_log_body(resp)}")
    return rec, True


def is_vendor_record(rec, vid):
    """`rec` is vendor `vid`'s own record: a dict whose `id` is `vid`, an int and
    not a bool (True == 1 in Python)."""
    rid = rec.get('id') if isinstance(rec, dict) else None
    return isinstance(rid, int) and not isinstance(rid, bool) and rid == vid


def _log_no_vendor(vid, what):
    """get_vendor_answer's one hub.log line for a read that gave no vendor."""
    state.logger.warning(f"Read of vendor {vid} from Spoolman gave no vendor: {what}")


def delete_vendor(vid):
    """Hard-delete a vendor (manufacturer) from Spoolman: Group 66.9's merge.
    Returns True on success, False on failure, with LAST_SPOOLMAN_ERROR set to
    the rejection (cleared on success), as delete_filament does.

    ⚠️ Nothing refuses it: Spoolman (0.27.1: its API text, its model, and a dev
    probe on 2026-11-26) deletes a vendor that still has filaments and CLEARS
    their vendor, answering 200, where a filament that still has spools is
    refused. A caller deletes only after a strict read shows the vendor holds no
    filament."""
    global LAST_SPOOLMAN_ERROR
    sm_url, _ = config_loader.get_api_urls()
    try:
        r = requests.delete(f"{sm_url}/api/v1/vendor/{vid}", timeout=10)
        if r.ok:
            LAST_SPOOLMAN_ERROR = None
            return True
        state.logger.error(f"Failed to delete vendor {vid}: {r.status_code} - {r.text}")
        LAST_SPOOLMAN_ERROR = f"HTTP {r.status_code}: {r.text[:400]}"
    except Exception as e:
        state.logger.error(f"API Error deleting vendor {vid}: {e}")
        LAST_SPOOLMAN_ERROR = str(e)[:400]
    return False

# Group 67.3: what this thread's last ensure_extra_field call said beyond its True or
# False, for a caller that names the field to a person (ensure_required_extras).
_FIELD_NOTES = threading.local()


def last_field_note():
    """What this thread's last ensure_extra_field call said beyond its answer (Group
    67.3): {'why': words} with a False whose field isn't registered (Spoolman refused
    the register, or it never reached Spoolman, after a read showed the field missing;
    in refusal_words' words); {'why': words, 'unsure': True} with a False FCC can't
    place (the review of Group 67, B2: the field list couldn't be read and the register
    didn't settle it, or the register's answer was lost, so the field may well be
    there); {'label_kept': Spoolman's own label, 'why': words} with a True whose label
    rename Spoolman refused or didn't answer (the field is registered, and saves work;
    only its label in Spoolman is out of date); {'added': True} with a True when FCC set
    the field up after a read showed it missing (Group 67's D1); {} for the rest. None
    when no call has set it since forget_field_note(), as for a test's stand-in."""
    return getattr(_FIELD_NOTES, 'last', None)


def forget_field_note():
    _FIELD_NOTES.last = None


# Group 68.11: the properties of a Spoolman extra field's definition, as its field
# list answers them and its field POST takes them.
_FIELD_PROPERTIES = ("name", "field_type", "order", "unit", "default_value", "choices", "multi_choice")


def _default_within(raw, choices):
    """A choice field's default value (Spoolman's JSON text: '"A"', or '["A", "B"]' for a
    multi-choice field) kept to `choices`: as it was when all of it is one of them, the part that
    is when some is, None when none is. Group 68's review (B1): Spoolman checks a POST's default
    against the choices the POST sends, before it stores anything ("Default value is not valid",
    HTTP 400), and a rebuild's POST comes after the field's DELETE, so a default naming the choice
    the rebuild removes left the field missing and every filament's tags gone (the boot clean-up,
    PURGE and Sweep Unused). A default FCC can't read is left as it was."""
    if not isinstance(raw, str):
        return raw
    try:
        value = json.loads(raw)
    except ValueError:
        return raw
    allowed = set(choices or [])
    if isinstance(value, list):
        kept = [v for v in value if v in allowed]
        if len(kept) == len(value):
            return raw
        return json.dumps(kept) if kept else None
    if isinstance(value, str):
        return raw if value in allowed else None
    return raw


def field_post_payload(existing, **change):
    """Group 68.11: the body of a POST of an extra field, from Spoolman's own
    definition of it (`existing`, an entry of its field list) plus the change
    (`name=`, `field_type=`, `choices=`, `multi_choice=`; a None is no change).

    Spoolman's field POST replaces the whole definition (0.27.1): a property left
    out is reset. An omitted `order` becomes 0, so the field moves to the end of
    Spoolman's list and Settings' Restore Spoolman Field Order is undone; a unit or
    a default value left out is gone. So every property Spoolman gave is echoed
    when present and not None, and the change is laid over it. A choice field keeps
    its `choices` (Spoolman refuses a POST that drops one) and its `multi_choice`,
    true unless Spoolman said false: a null must never bring a multi-choice field
    back single, which would make every record holding two choices invalid. Any
    other type sends neither. A default value goes only while the type stays as
    Spoolman gave it (an old type's default may be no value of the new type), and a
    choice field's default keeps only the choices the POST sends (_default_within).
    `existing` that isn't a dict is no definition: the change alone goes. Builds a
    body; sends nothing. Every field POST of FCC's goes through it, but Restore
    Spoolman Field Order's, which sets `order` itself."""
    base = existing if isinstance(existing, dict) else {}
    out = {}
    for prop in _FIELD_PROPERTIES:
        value = base.get(prop)
        if value is not None:
            out[prop] = list(value) if isinstance(value, list) else value
    for prop, value in change.items():
        if value is not None:
            out[prop] = list(value) if isinstance(value, list) else value
    field_type = out.get("field_type")
    if field_type == "choice":
        if change.get("multi_choice") is None:
            out["multi_choice"] = base.get("multi_choice") is not False
        if change.get("default_value") is None and out.get("default_value") is not None \
                and out.get("choices") is not None:
            kept = _default_within(out["default_value"], out["choices"])
            if kept is None:
                out.pop("default_value")
            else:
                out["default_value"] = kept
    else:
        out.pop("choices", None)
        out.pop("multi_choice", None)
    if change.get("default_value") is None and base.get("field_type") not in (None, field_type):
        out.pop("default_value", None)
    return out


def ensure_extra_field(entity_type, key, name, field_type="text", choices=None, multi=False):
    """Idempotent register-if-missing for a Spoolman extra field schema.

    Spoolman validates extra-field keys at write time and rejects unknown
    keys with HTTP 400 ("Unknown extra field..."). This helper checks the
    current schema, POSTs the field definition only if it's missing, and
    returns True on success/already-exists. Safe to call repeatedly.

    Used by ensure_required_extras() at app startup to make sure the
    Edit Filament modal's max-temp / direction extras are always
    available, even on Spoolman instances that pre-date setup_fields.py
    being updated.

    Group 67.3: last_field_note() says why a False is one, and names a label
    Spoolman kept for a True. A label rename that raised (no answer) is such a
    True: the field is there. It used to fall through to the except below and
    answer False, as if the field weren't registered. The review of Group 67 (B2):
    a False is "not registered" only when a read showed the field missing; with the
    list unread, or the register's answer lost, the note says FCC can't tell.

    Group 68's review: a list Spoolman answered with an HTTP error is a list FCC couldn't read
    (B4): nothing is sent, as for no answer. It used to POST a bare {name, field_type}, and
    Spoolman's POST replaces a field's whole definition, so a field that was there lost its order,
    unit and default value. Dev's refusal of prod's Spoolman (DevRefusesProdSpoolman) is no answer
    either (A10): FCC can't tell.
    """
    _FIELD_NOTES.last = {}
    listed = False      # True once a read of the field list showed the field missing
    payload = None
    try:
        sm_url, _ = config_loader.get_api_urls()
        r = requests.get(f"{sm_url}/api/v1/field/{entity_type}", timeout=5)
        if not r.ok:
            why = refusal_words(f"HTTP {r.status_code}: {(r.text or '')[:400]}")
            state.logger.warning(
                f"Couldn't read Spoolman's {entity_type} field list to check {key} ({why}), "
                f"so FCC sent nothing for it.")
            _FIELD_NOTES.last = {'why': why, 'unsure': True}
            return False
        if r.ok:
            existing = r.json()
            # The check of Group 68's review fixes (G2): only a list of field records says
            # whether the field is there. An empty object or an empty string iterated as an
            # empty list, so the field read as missing and a bare register went out, which
            # resets a field that is there (B4's harm); any other such body put a Python
            # error in the line a person reads.
            if not (isinstance(existing, list)
                    and all(isinstance(f, dict) and isinstance(f.get('key'), str) for f in existing)):
                why = "Spoolman's answer couldn't be read."
                state.logger.warning(
                    f"Couldn't read Spoolman's {entity_type} field list to check {key} (it answered "
                    f"{(r.text or '')[:200]!r}, not a list of fields), so FCC sent nothing for it.")
                _FIELD_NOTES.last = {'why': why, 'unsure': True}
                return False
            existing_field = next((f for f in existing if f.get('key') == key), None)
            if existing_field:
                # Field exists. Update the label in-place if it drifted from
                # the canonical `name` we register here — Spoolman lets us
                # re-POST the same endpoint with new metadata to update.
                # Reuses the field's actual type / choices so we don't lose
                # data on a label-only refresh (Session C rename of
                # "Prusament Manufacturing Date" → "Manufacturing Date").
                if existing_field.get('name') != name:
                    # Group 68.11: everything else as Spoolman has it (its order, unit,
                    # default value, choices), or the POST resets it.
                    update_payload = field_post_payload(
                        existing_field, name=name,
                        field_type=existing_field.get('field_type') or field_type)
                    try:
                        upd = requests.post(f"{sm_url}/api/v1/field/{entity_type}/{key}",
                                            json=update_payload, timeout=5)
                    except Exception as e:
                        state.logger.warning(
                            f"Could not update Spoolman extra field {entity_type}/{key} label: {e}")
                        _FIELD_NOTES.last = {'label_kept': existing_field.get('name'),
                                             'why': refusal_words(str(e))}
                        return True
                    if upd.ok:
                        state.logger.info(
                            f"Spoolman extra field {entity_type}/{key} label updated: "
                            f"{existing_field.get('name')!r} → {name!r}"
                        )
                    else:
                        state.logger.warning(
                            f"Could not update Spoolman extra field {entity_type}/{key} label: "
                            f"HTTP {upd.status_code} — {upd.text[:200]}"
                        )
                        _FIELD_NOTES.last = {
                            'label_kept': existing_field.get('name'),
                            'why': refusal_words(f"HTTP {upd.status_code}: {(upd.text or '')[:400]}")}
                return True
            listed = True
        payload = {"name": name, "field_type": field_type}
        if field_type == "choice":
            payload["multi_choice"] = bool(multi)
            if choices:
                payload["choices"] = sorted({c for c in choices if str(c).strip()})
        post_r = requests.post(f"{sm_url}/api/v1/field/{entity_type}/{key}", json=payload, timeout=5)
        if post_r.status_code in (200, 201):
            state.logger.info(f"Spoolman extra field registered: {entity_type}/{key}")
            if listed:
                # Group 67's D1: FCC set it up. Only after a read that showed it missing:
                # Spoolman's POST of a field adds it or updates it, so with the list
                # unread it may have been there all along.
                _FIELD_NOTES.last = {'added': True}
            return True
        # 400 "already exists" is also fine — race with a parallel install.
        if post_r.status_code == 400 and "already exists" in (post_r.text or ""):
            return True
        why = refusal_words(f"HTTP {post_r.status_code}: {(post_r.text or '')[:400]}")
        if listed:
            # Refused after a read that showed the field missing: it isn't set up, and
            # every save that carries it fails. Group 67's D1: an ERROR line with what
            # FCC sent and all Spoolman said, for whoever puts it right.
            state.logger.error(
                f"FCC's field {entity_type}/{key} ({name}) isn't set up in Spoolman: Spoolman refused to add "
                f"it. FCC sent POST /api/v1/field/{entity_type}/{key} {json.dumps(payload)}; Spoolman "
                f"answered HTTP {post_r.status_code}: {(post_r.text or '')[:2000]}")
            _FIELD_NOTES.last = {'why': why}
        else:
            # With the list unread (an error answered there too), FCC can't tell (B2).
            state.logger.warning(
                f"Could not register Spoolman extra field {entity_type}/{key}: "
                f"HTTP {post_r.status_code} — {post_r.text[:200]}"
            )
            _FIELD_NOTES.last = {'why': why, 'unsure': True}
    except Exception as e:
        # The review of Group 67 (B2): a field list FCC couldn't read, or a register whose
        # answer was lost (it may have landed), leaves FCC unable to tell whether the
        # field is there, and it most likely is: a field stays registered once it is.
        # Only a register that never reached Spoolman, after a read that showed the
        # field missing, leaves it unregistered for certain.
        why = refusal_words(str(e))
        sure = listed and not write_may_have_landed(str(e))
        if sure:
            state.logger.error(
                f"FCC's field {entity_type}/{key} ({name}) isn't set up in Spoolman: FCC's request to add it "
                f"never reached Spoolman ({e}). FCC sent POST /api/v1/field/{entity_type}/{key} "
                f"{json.dumps(payload)}.")
        else:
            state.logger.warning(f"ensure_extra_field({entity_type}/{key}) failed: {e}")
        _FIELD_NOTES.last = {'why': why} if sure else {'why': why, 'unsure': True}
    return False


# Filament extras the Edit Filament / Add Filament modal writes. Kept here
# (rather than in setup_fields.py only) so app startup can self-heal a
# Spoolman that's missing them — otherwise users hit "Unknown extra field"
# errors until they remember to re-run setup_fields.py against prod.
REQUIRED_FILAMENT_EXTRAS = [
    ("nozzle_temp_max", "Nozzle Temp Max", "text"),
    ("bed_temp_max", "Bed Temp Max", "text"),
    # Excluded from Low and Out (Derek, 2026-10-20; stock_report.py): the reason (its
    # label), a note, and the day it was marked. Written by the ⚠️ Low stock
    # list's 🔕; Spoolman rejects a write carrying an unregistered extra.
    ("fcc_stock_excluded", "Excluded From Low Stock", "text"),
    ("fcc_stock_excluded_note", "Excluded From Low Stock: Note", "text"),
    ("fcc_stock_excluded_at", "Excluded From Low Stock: Since", "text"),
]

# Spool extras the per-spool Prusament scan flow writes when a row is scanned.
# Spoolman validates extra-field keys at write time; without these registered,
# spool creation fails 400 with "Unknown extra field..." and the wizard
# silently logs the failure (parent endpoint still returns success because
# filament creation succeeded). Self-heal at startup mirrors the filament
# pattern above.
REQUIRED_SPOOL_EXTRAS = [
    # Group 10.1 Session C: labels are intentionally generic. The KEY still
    # carries the historical `prusament_` prefix (Spoolman key-rename would
    # require a value-preserving migration) but the LABEL is what the user
    # sees in the wizard / details modals. Generic labels mean future
    # external parsers (Bambu, Hatchbox, etc.) can populate the same field
    # without the UI being misleading.
    ("prusament_manufacturing_date", "Manufacturing Date", "text"),
    ("prusament_length_m", "Length (m)", "text"),
    # 18.2 Part A — note planted when an audit parks an unscanned spool at
    # UNKNOWN: where FCC last had it. Nothing reads it to route a spool home.
    # Must be in REQUIRED_SPOOL_EXTRAS so app startup self-heals against
    # a Spoolman that's missing it; without this, the park's PATCH 400s
    # ("Unknown extra field fcc_pre_audit_location") and missing spools stay
    # where they were (each one a red Activity Log line).
    ("fcc_pre_audit_location", "Pre-Audit Location (system)", "text"),
    # Group 42.6 — every Undo and Smart Load snapshot writes the
    # SYSTEM_MANAGED_EXTRAS, and Spoolman rejects a whole PATCH carrying an
    # unregistered extra, so startup must register this before the first move.
    ("fcc_pre_box_location", "Pre-Box Location (system)", "text"),
    # Group 67's D1 (2026-12-07): the rest of SYSTEM_MANAGED_EXTRAS, for the same reason.
    # They were the update's setup script's alone (setup_fields.py still sets them up,
    # container_slot's type migration included), so with that script failed every move
    # was refused. tests/test_fields_said_67_d1.py keeps SYSTEM_MANAGED_EXTRAS inside
    # this list.
    ("fcc_pre_archive_location", "Pre-Archive Location (system)", "text"),
    ("container_slot", "Container / MMU Slot", "text"),
    ("physical_source", "Physical Source", "text"),
    ("physical_source_slot", "Physical Source Slot", "text"),
]

# Vendor extras the Manufacturer/Vendor Edit modal V1 writes (Group 6.2).
# First vendor-extras registration in the codebase. Kept here so app startup
# self-heals a Spoolman that's missing them — otherwise the modal save 400s
# until the user re-runs setup_fields.py against prod.
REQUIRED_VENDOR_EXTRAS = [
    ("website", "Vendor Website", "text"),
]


def ensure_required_extras():
    """Set up FCC's fields in Spoolman at FCC's start (app.py's __main__), and say how it
    went. A failure doesn't block the app.

    Group 67.3 read each field's answer. Group 67's D1, revised at Derek's word
    (2026-12-07: a field that isn't set up "probably should be a bigger issue and be
    brought to the attention both in the activity log, and in the server logs"): it sets
    up each field of the REQUIRED_*_EXTRAS lists that is missing (every
    SYSTEM_MANAGED_EXTRAS key among them), checks that each of FCC's other fields, which
    only the update's setup script (setup_fields.py) adds, is there, and says what it
    found in the Activity Log, a line for each kind, the red one written last so it sits
    on top (_say_fields):
      * a field that isn't set up: a red (ERROR) line, and an ERROR server-log line for
        each field (what FCC sent and all Spoolman said, or what the setup script adds),
        since Spoolman refuses every save that carries it;
      * a field FCC set up itself: an INFO line (only after a read showed it missing:
        Spoolman's POST of a field is an upsert);
      * a label Spoolman kept: a WARNING line (saves still work);
      * a field FCC couldn't check (Spoolman wasn't answering yet: TrueNAS can start FCC
        first): an INFO line, and the field waits for start_field_recheck, which checks
        it again once Spoolman answers. Never red: a field stays set up once it is (the
        review of Group 67, B2). When Spoolman doesn't answer a first read of its spool
        fields, every field waits so, and nothing more is tried. The fields it found not
        set up wait too, for the re-check's last pass to look at again (the review of D1).
    A normal start writes nothing. A stand-in for ensure_extra_field that answers None
    leaves no note and counts as neither. Returns nothing (the write-site canary's
    RETURNS_NOTHING)."""
    found = _fields_found()
    items = _fields_to_check()
    spool_fields = _read_field_keys("spool")
    if spool_fields[0] is None:
        # Spoolman isn't answering: nothing is tried, and every field waits for the
        # re-check (a try of each would hold FCC's start up to 5 s apiece).
        why = str(spool_fields[1] or "").strip().rstrip(".")
        found["unsure"] = [(_field_name(item[1], item[3]), why) for item in items]
        found["pending"] = list(items)
    else:
        _check_fcc_fields(items, found, lists={"spool": spool_fields})
    _FIELD_RECHECK["unchecked"] = list(found["pending"])
    _FIELD_RECHECK["missing"] = list(found["missing_items"])
    _say_fields(found, _FIELDS_AT_START)


# How FCC's lines about its fields begin, at its start and at the re-check.
_FIELDS_AT_START = "When FCC started, "
_FIELDS_ON_RECHECK = "When FCC checked again once Spoolman answered, "
# The reason given for a field only the update's setup script adds (_named_by_reason
# words it): FCC checks that the field is there, and never posts it (setup_fields.py
# sets up a choice field with its choices, and container_slot's type).
_SCRIPT_ADDS = "\x00the update's setup script"
# What the red line says puts it right, as the save's line does: a restart for a field FCC
# sets up itself, FCC's update for one only its setup script adds (the update runs that
# script, then restarts FCC; a restart alone sets up no such field: the check of the review
# of D1, where the line said "Restarting FCC tries again" over Spool Type, and nothing at
# all when only such fields were missing).
_FIELDS_RED_TAIL = "Restarting FCC tries again; the server log (hub.log) has the details."
_FIELDS_SCRIPT_TAIL = "Running FCC's update again sets {it} up; the server log (hub.log) has the details."
_FIELDS_BOTH_TAIL = ("Running FCC's update again sets up the ones FCC can't add, and FCC tries the others again "
                     "when it starts; the server log (hub.log) has the details.")


def _fields_found():
    """What a check of FCC's fields found (_check_fcc_fields fills it, _say_fields says
    it): names set up, (name, why) FCC couldn't check, (name, Spoolman's label, why) kept,
    (name, why) not set up, the items still to check (pending) and the items not set up
    (missing_items)."""
    return {"added": [], "unsure": [], "labels_kept": [], "missing": [], "pending": [], "missing_items": []}


def _fields_to_check():
    """Every one of FCC's fields, as (kind, entity, key, label, type): kind "add" for the
    REQUIRED_*_EXTRAS, which FCC sets up itself (filament, spool, vendor, each in its
    list's order), then "check" for the rest of _FCC_EXTRA_FIELD_TYPES, which only the
    update's setup script adds."""
    items = []
    for entity, required in (("filament", REQUIRED_FILAMENT_EXTRAS), ("spool", REQUIRED_SPOOL_EXTRAS),
                             ("vendor", REQUIRED_VENDOR_EXTRAS)):
        items.extend(("add", entity, key, name, ftype) for key, name, ftype in required)
    own = {(item[1], item[2]) for item in items}
    for entity, keys in _FCC_EXTRA_FIELD_TYPES.items():
        for key, ftype in keys.items():
            if (entity, key) not in own:
                items.append(("check", entity, key, _FCC_EXTRA_FIELD_LABELS.get(entity, {}).get(key, key), ftype))
    return items


def _read_field_keys(entity, quiet=False):
    """The keys of Spoolman's `entity` fields: (keys, None), or (None, why), in
    refusal_words' words, when FCC couldn't read the list (one hub.log WARNING unless
    `quiet`). Group 68's review (A10): dev's refusal of prod's Spoolman (get_api_urls raises
    DevRefusesProdSpoolman) is such a failure, so the field re-check waits instead of stopping
    for good."""
    try:
        sm_url, _ = config_loader.get_api_urls()
        r = requests.get(f"{sm_url}/api/v1/field/{entity}", timeout=5)
        if r.ok:
            fields = r.json()
            if isinstance(fields, list):
                return {f.get("key") for f in fields if isinstance(f, dict)}, None
            why = "Spoolman's answer couldn't be read."
        else:
            why = refusal_words(f"HTTP {r.status_code}: {(r.text or '')[:400]}")
    except Exception as e:
        why = refusal_words(str(e))
    if not quiet:
        state.logger.warning(f"Couldn't read Spoolman's {entity} field list: {why}")
    return None, why


def _check_fcc_fields(items, found, lists=None):
    """Check each of `items` (_fields_to_check's shape) in Spoolman: set up an "add" field
    that is missing (ensure_extra_field, its answer read), and look for a "check" field in
    its entity's field list (read once per entity, or given in `lists` as
    {entity: (keys, why)}). What it finds goes into `found` (_fields_found), each field
    named as _field_name names it, the items FCC couldn't check into its "pending", for the
    re-check, and those not set up into its "missing_items", for the re-check's last pass;
    a field that isn't set up is an ERROR server-log line here or in ensure_extra_field.
    Returns nothing (the write-site canary's RETURNS_NOTHING): its caller says `found`."""
    lists = {} if lists is None else lists
    pending = found["pending"]
    for item in items:
        kind, entity, key, label, ftype = item
        name = _field_name(entity, label)
        if kind == "add":
            forget_field_note()
            ok = ensure_extra_field(entity, key, label, ftype)
            note = last_field_note() or {}
            why = str(note.get("why") or "").strip().rstrip(".")
            if ok is False:
                if note.get("unsure"):
                    found["unsure"].append((name, why))
                    pending.append(item)
                else:
                    found["missing"].append((name, why))
                    found["missing_items"].append(item)
            elif ok:
                if note.get("added"):
                    found["added"].append(name)
                if note.get("label_kept") is not None:
                    found["labels_kept"].append((name, str(note.get("label_kept")), why))
            continue
        if entity not in lists:
            lists[entity] = _read_field_keys(entity)
        keys, unread = lists[entity]
        if keys is None:
            found["unsure"].append((name, str(unread or "").strip().rstrip(".")))
            pending.append(item)
        elif key not in keys:
            found["missing"].append((name, _SCRIPT_ADDS))
            found["missing_items"].append(item)
            state.logger.error(
                f"FCC's field {entity}/{key} ({label}) isn't in Spoolman, and FCC doesn't add it itself: "
                f"setup-and-rebuild/setup_fields.py does, at every update (a {ftype} field"
                f"{', with its choices' if ftype == 'choice' else ''}). Spoolman refuses every save that "
                f"carries it until it is there.")


def _named_by_reason(pairs):
    """Fields that failed for the same reason share it: "Pre-Box Location (system),
    Excluded From Low Stock (Spoolman didn't answer in time)". Escaped: a field's own
    label is FCC's, the reason is Spoolman's words."""
    groups = {}
    for name, why in pairs:
        groups.setdefault(why, []).append(name)
    named = []
    for why, names in groups.items():
        if why == _SCRIPT_ADDS:
            why = f"FCC can't add {'it' if len(names) == 1 else 'them'}: the update's setup script does"
        named.append(", ".join(state.esc(n) for n in names) + (f" ({state.esc(why)})" if why else ""))
    return "; ".join(named)


def _say_fields(found, when):
    """What a check of FCC's fields found, in the Activity Log (Group 67's D1): a line for
    each kind, written in an order that leaves the red one on top (the log shows its newest
    line first): the fields FCC couldn't check (INFO; their names when there are three at
    most, else their reasons), those it set up (INFO), the labels Spoolman kept (WARNING),
    and the fields that aren't set up (ERROR, ending with what puts them right: a restart,
    or FCC's update for a field only its setup script adds). Its outside text is escaped
    (Spoolman's words, its own label for a field); FCC's labels are its own. Returns
    whether it said anything."""
    esc = state.esc
    said = False
    unsure, added = found["unsure"], found["added"]
    labels_kept, missing = found["labels_kept"], found["missing"]
    if unsure:
        n = len(unsure)
        if n <= 3:
            what = f": {_named_by_reason(unsure)}"
        else:
            whys = list(dict.fromkeys(w for _n, w in unsure if w))
            what = f" ({'; '.join(esc(w) for w in whys)})" if whys else ""
        state.add_log_entry(
            f"ℹ️ {when}it couldn't check whether {n} of its fields {'is' if n == 1 else 'are'} set up in "
            f"Spoolman{what}. It checks again once Spoolman answers, and says here what it finds.", "INFO")
        said = True
    if added:
        state.add_log_entry(
            f"ℹ️ {when}it set up {len(added)} of its fields that Spoolman didn't have: "
            f"{', '.join(esc(n) for n in added)}.", "INFO")
        said = True
    if labels_kept:
        listed = "; ".join(f"{esc(n)} (it reads \u201c{esc(old)}\u201d there" + (f"; {esc(w)}" if w else "") + ")"
                           for n, old, w in labels_kept)
        state.add_log_entry(
            f"⚠️ {when}Spoolman kept the old label for {len(labels_kept)} of FCC's fields: {listed}. Saves still "
            f"work: only Spoolman's own label is out of date.", "WARNING", "ffaa00")
        said = True
    if missing:
        n = len(missing)
        scripts = sum(1 for _n, w in missing if w == _SCRIPT_ADDS)
        if not scripts:
            tail = _FIELDS_RED_TAIL
        elif scripts == n:
            tail = _FIELDS_SCRIPT_TAIL.format(it="it" if n == 1 else "them")
        else:
            tail = _FIELDS_BOTH_TAIL
        state.add_log_entry(
            f"🛑 {when}{n} of its fields {'wasn' if n == 1 else 'weren'}'t set up in Spoolman, so every save "
            f"that uses {'it' if n == 1 else 'one of them'} fails: {_named_by_reason(missing)}. {tail}",
            "ERROR", "ff4444")
        said = True
    return said


# Group 67's D1 (3): the fields FCC couldn't check at its start, checked again once
# Spoolman answers, on a thread of their own (start_field_recheck, from app.py's __main__
# in the serving process only: nothing starts it at import), and the fields the start
# found not set up, which the re-check's last pass looks at again (the review of D1).
_FIELD_RECHECK = {"started": False, "unchecked": [], "missing": []}
_FIELD_RECHECK_LOCK = threading.Lock()
# Set by a save Spoolman refused for a field it doesn't know (_say_unknown_field):
# Spoolman is answering, so the re-check need not wait out its pause.
_FIELD_RECHECK_WAKE = threading.Event()
# Its pauses before each pass, in seconds; the last repeats until every field is checked.
_FIELD_RECHECK_WAITS_S = (15, 30, 60, 120, 300)


def fields_unchecked():
    """The fields FCC hasn't been able to check yet (_fields_to_check's shape), a copy."""
    return list(_FIELD_RECHECK.get("unchecked") or [])


def start_field_recheck():
    """Start the re-check of the fields FCC couldn't check at its start, on a daemon thread
    named "fcc-field-recheck": once per process, and only with a field to check
    (_FIELD_RECHECK["started"] says whether it did), handing it the fields the start found
    not set up too, for its last pass. Called from app.py's __main__, in the serving
    process only. Returns nothing: the re-check says its own outcome."""
    with _FIELD_RECHECK_LOCK:
        items = list(_FIELD_RECHECK.get("unchecked") or [])
        if _FIELD_RECHECK.get("started") or not items:
            return
        _FIELD_RECHECK["started"] = True
        missing = list(_FIELD_RECHECK.get("missing") or [])
    threading.Thread(target=recheck_fields, args=(items, missing), name="fcc-field-recheck", daemon=True).start()


def recheck_fields(items, missing=None, waits=None, wait=None):
    """Check `items` again (Group 67's D1 (3): a field FCC couldn't check at its start is no
    alarm; FCC checks it on its own once Spoolman answers). Each pass waits its pause
    (`waits`, else _FIELD_RECHECK_WAITS_S with its last pause repeated; a refused save cuts
    a pause short through _FIELD_RECHECK_WAKE), tries nothing while Spoolman doesn't answer
    a read of its spool fields, then checks each field still unchecked as the start does,
    and says what that pass found (_say_fields: a field it set up, a label kept, a field
    that isn't set up in red). A field whose answer was lost again waits for the next pass.
    The pass that leaves nothing unchecked also looks again at the fields found not set up
    before (`missing`: the start's, then any earlier pass's), so its last line says where
    every field stands: the red line for what still isn't set up, else "✅ … every one of
    its fields was set up" (the review of D1: it looked only at the fields the start
    couldn't check, so its ✅ could sit on top of the start's red line while that field was
    still missing, and a ✅ came only when no pass had said anything). Given `waits`, it
    stops after the last of them (tests). Never raises."""
    pending = list(items or [])
    if not pending:
        return
    stale = list(missing or [])     # found not set up before: looked at again once nothing waits
    wait = wait or _FIELD_RECHECK_WAKE.wait
    turn = 0
    try:
        while pending:
            if waits is None:
                pause = _FIELD_RECHECK_WAITS_S[min(turn, len(_FIELD_RECHECK_WAITS_S) - 1)]
            elif turn < len(waits):
                pause = waits[turn]
            else:
                return
            turn += 1
            wait(pause)
            _FIELD_RECHECK_WAKE.clear()
            spool_fields = _read_field_keys("spool", quiet=True)
            if spool_fields[0] is None:
                continue                    # Spoolman isn't answering yet: nothing tried
            found = _fields_found()
            lists = {"spool": spool_fields}
            _check_fcc_fields(pending, found, lists=lists)
            if not found["pending"] and stale:
                _check_fcc_fields(stale, found, lists=lists)
                stale = []
            pending = found["pending"]
            if pending:
                stale.extend(found["missing_items"])    # said now, and looked at again at the end
            _FIELD_RECHECK["unchecked"] = list(pending)
            _FIELD_RECHECK["missing"] = list(stale) if pending else list(found["missing_items"])
            found["unsure"] = []            # checked again at the next pass, and said then
            _say_fields(found, _FIELDS_ON_RECHECK)
            if not pending and not found["missing"]:
                state.add_log_entry(f"✅ {_FIELDS_ON_RECHECK}every one of its fields was set up in Spoolman.", "INFO")
    except Exception as e:
        state.logger.error(f"FCC's re-check of its Spoolman fields stopped: {e}")


# --- CHOICE CLEANUP (auto-run at app startup, idempotent) -------------------
#
# Derek 2026-05-19: "Can this just run on its own first run and clean things
# up? I don't like running things on prod myself, cause finding it and
# running it is kind of a pain."
#
# The DELETE list is the confirmed-safe deletions Derek audited 2026-04-28.
# The FLAG list is "kept if any filament uses it on this DB; auto-promoted
# to DELETE if usage is zero" — the safety net that means we can't
# accidentally strip data Derek still relies on.
#
# Idempotent on subsequent boots: when none of the DELETE / FLAG choices are
# in the current field definition, this is a single GET + early return.

FILAMENT_ATTRIBUTES_DELETE_CHOICES = frozenset({
    "Carbon-Fiber",            # dupe of "Carbon Fiber"
    "Tran",                    # truncated
    "Transparent; High-Speed", # semicolon-bogus
    "Wood",                    # superseded by "Wood Filled"
    "F",                       # typo
})
# L58 follow-up (Derek 2026-05-20): FLAG_CHOICES is intentionally empty.
# Previous design auto-deleted any flagged choice with zero usage on every
# boot — a footgun for legitimate-but-rare values like "For Infill" /
# "Matte Pro": re-adding the choice without tagging at least one filament
# before next restart would silently re-strip it. Schema-level removal
# is now an explicit user action via the Config / Admin → Filament
# Attributes manager (L58 UI). Keep the empty frozenset so callers don't
# have to special-case absence.
FILAMENT_ATTRIBUTES_FLAG_CHOICES: frozenset = frozenset()


def _parse_filament_attrs_value(raw):
    """filament_attributes is stored as a JSON-encoded string list, e.g.
    '["+", "Silk"]'. Tolerant of both wire-form and raw list inputs.

    Group 54.3: a string that isn't JSON ('Silk, Matte', an old record's) or a
    JSON string ('"Silk, Matte"', what a text-type field leaves behind) is a
    comma list, read by `_split_attr_text`. It used to come back as ONE
    pseudo-tag: the attribute report counted Silk and Matte 0, sweep_unused
    offered to delete them, and a bulk edit or a purge's restore wrote
    ["Silk, Matte"] back, which Spoolman refuses as not a choice. A list (JSON
    or parsed) is the multi-choice shape and comes back as it is, its items
    never split: an item with a comma could only be a real choice. A JSON
    string holding a JSON list (a list once written through a text field) is
    that list. None, '' and other types read as no tag.

    Group 66.6: one reading, the page's too. window.fccFilamentAttrs
    (inv_core.js) mirrors this rule exactly, pinned by
    tests/test_filament_attrs_one_reading_66_6.py. So a list keeps only its
    text items (`_attr_items`: Spoolman takes only text in a multi-choice
    list, so a number, null, true / false, list or object item can only be an
    old record's, and reads as no tag), a JSON number is one tag, its text as
    written ('7', '1e5'), and JSON true / false / null or an object is none.
    Python's str() of None, True or 1e5 ('None', 'True', '100000.0') has no
    JavaScript twin, and they were never tags."""
    if raw is None or raw == "":
        return []
    if isinstance(raw, list):
        return _attr_items(raw)
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except (ValueError, TypeError):
            return _split_attr_text(raw)
        if isinstance(parsed, list):
            return _attr_items(parsed)
        if isinstance(parsed, str):
            try:
                inner = json.loads(parsed)
            except (ValueError, TypeError):
                inner = None
            if isinstance(inner, list):
                return _attr_items(inner)
            return _split_attr_text(parsed)
        if isinstance(parsed, (int, float)) and not isinstance(parsed, bool):
            return _split_attr_text(raw)   # a JSON number, as written: '7' -> ['7']
        return []                          # JSON true / false / null, or an object
    return []


def _attr_items(items):
    """Group 66.6: a list's text items, each as it is (never split, trimmed or
    deduplicated, as before). Anything else in the list is no tag."""
    return [x for x in items if isinstance(x, str)]


def _split_attr_text(text):
    """Group 54.3: a comma list of attributes as tags: split on commas, each
    piece trimmed, blanks dropped, a repeat dropped (the first is kept)."""
    out = []
    for piece in str(text).split(','):
        tag = piece.strip()
        if tag and tag not in out:
            out.append(tag)
    return out


def ensure_filament_attributes_cleaned():
    """Auto-trim dead/duplicate entries from the filament_attributes
    choice list. Safe to call on every boot — idempotent when nothing
    needs cleaning, and defensive against transient Spoolman issues
    (skips silently if filaments can't be listed).

    Failures NEVER block startup; they log at WARNING level.
    """
    sm_url, _ = config_loader.get_api_urls()
    try:
        r = requests.get(f"{sm_url}/api/v1/field/filament", timeout=10)
        if not r.ok:
            return
        field = next(
            (f for f in (r.json() or []) if f.get("key") == "filament_attributes"),
            None,
        )
        if field is None:
            return  # field doesn't exist yet; nothing to clean

        existing = set(field.get("choices") or [])
        # Targets that are actually present in the current field.
        possible_deletes = FILAMENT_ATTRIBUTES_DELETE_CHOICES & existing
        possible_flags = FILAMENT_ATTRIBUTES_FLAG_CHOICES & existing
        if not possible_deletes and not possible_flags:
            return  # nothing to do; common path after first successful run

        # List filaments to compute usage. If Spoolman returns an empty
        # list while we KNOW the choice field exists, treat that as a
        # transient state (rather than evidence that nothing uses any of
        # the flagged choices) and skip — the next boot retries.
        f_resp = requests.get(f"{sm_url}/api/v1/filament", timeout=20)
        if not f_resp.ok:
            return
        filaments = f_resp.json() or []
        if not filaments:
            state.logger.info(
                "ensure_filament_attributes_cleaned: Spoolman returned 0 filaments; "
                "skipping cleanup to avoid false 'unused' calls. Will retry next boot."
            )
            return

        usage = {}  # choice -> [(fid, name)]
        # FULL extras dict (raw wire form) per filament. Original snapshot
        # only captured filament_attributes value and the restore PATCH
        # sent {extra: {filament_attributes: ...}} — which made Spoolman
        # replace the whole extras dict, silently wiping product_url,
        # nozzle_temp_max, original_color, etc. on every "restored"
        # filament. Bug surfaced on Derek's 2026-05-19 prod boot
        # ("112 filaments restored" — they lost siblings). See
        # test_sweep_preserves_sibling_extras.
        extras_snapshot = {}  # fid -> {full extras dict}
        name_by_fid = {}
        for f in filaments:
            fid = f.get("id")
            if fid is None:
                continue
            name_by_fid[fid] = f.get("name") or "?"
            extras = f.get("extra") or {}
            if extras:
                extras_snapshot[fid] = dict(extras)
            attrs = _parse_filament_attrs_value(extras.get("filament_attributes"))
            if not attrs:
                continue
            for a in attrs:
                usage.setdefault(a, []).append((fid, name_by_fid[fid]))

        # Auto-promote unused FLAG_CHOICES into the effective-delete set.
        promoted = {c for c in possible_flags if not usage.get(c)}
        kept_flagged = {c: usage[c] for c in possible_flags if usage.get(c)}
        effective_delete = possible_deletes | promoted
        if not effective_delete:
            # Every flagged target turned out to be in use; nothing to remove.
            return

        new_choices = sorted(existing - effective_delete)
        # Group 36 — last-choice guard. Spoolman's ExtraFieldParameters requires
        # `choices` to be a non-empty array (or null); [] matches neither, so the
        # recreate POST would be rejected AFTER the DELETE had already landed —
        # field missing, restore loop never reached, every filament permanently
        # loses its attributes. Refuse before touching the schema.
        if not new_choices:
            state.logger.error(
                "filament_attributes cleanup: refusing to run — removing "
                f"{sorted(effective_delete)} would leave the choice list EMPTY, "
                "which Spoolman cannot store. The field would be left missing."
            )
            return

        # Group 36 — restore only the records that actually carry the key. The
        # DELETE drops rows for `filament_attributes` alone, so a filament
        # without it loses nothing and needs no write; skipping those removes
        # dozens of pointless chances to fail. The payload is POST-filter, i.e.
        # exactly what the PATCH will send, so it doubles as recovery data.
        payloads = {}
        for fid, extras_in in extras_snapshot.items():
            if 'filament_attributes' not in extras_in:
                continue
            extras_out = dict(extras_in)
            attrs = _parse_filament_attrs_value(extras_out['filament_attributes'])
            extras_out['filament_attributes'] = json.dumps(
                [a for a in attrs if a not in effective_delete]
            )
            payloads[fid] = extras_out

        # The safety net hits DISK before anything destructive happens. This
        # runs at BOOT, so a crash or a container restart mid-restore used to be
        # unbounded, untraced loss with no id ever written anywhere.
        snap_path = attr_migration.write_recovery_snapshot(
            f"ensure_filament_attributes_cleaned({sorted(effective_delete)})",
            payloads,
        )

        # Per-choice usage diagnostic. The "removed ['Wood'] (180 restored)"
        # line re-firing on EVERY prod boot (Derek 2026-06-02 — "I thought we
        # disabled/fixed this") means one of the to-delete choices is back in
        # the field's `choices` at every boot. There are two distinct causes,
        # and the only way to tell them apart is a prod boot log:
        #   (a) Spoolman didn't actually drop the choice — the DELETE+recreate
        #       didn't persist (prod Spoolman on :7912 may be a different build
        #       than dev's :7913 and treat choices as append-only even across a
        #       field recreate). Signature: usage == 0 yet choice survives the
        #       recreate (see post-verify below).
        #   (b) Filaments still reference the choice, so Spoolman re-seeds it
        #       into `choices` on the next filament write. Signature: usage > 0.
        usage_diag = {
            c: [fid for (fid, _n) in usage.get(c, [])] for c in sorted(effective_delete)
        }
        # Pre-flight log so the operator sees what's about to change
        # before the schema rebuild fires. State logger goes to hub.log
        # AND the Activity Log via the WARNING/INFO add_log_entry below.
        state.logger.info(
            f"filament_attributes cleanup: "
            f"will delete {sorted(effective_delete)} "
            f"(promoted from flag: {sorted(promoted)}; "
            f"kept-because-in-use: {sorted(kept_flagged.keys())}); "
            f"current usage per target: "
            + "; ".join(f"{c}={len(ids)}{('→'+str(ids[:10])) if ids else ''}"
                        for c, ids in usage_diag.items())
        )

        # DELETE the field, then POST it back with the cleaned choice list.
        d_resp = requests.delete(
            f"{sm_url}/api/v1/field/filament/filament_attributes", timeout=15
        )
        if not d_resp.ok and d_resp.status_code != 404:
            # A returned status is a real answer: the field is intact and
            # nothing was lost, so drop the snapshot. Leaving it would make the
            # boot re-surface cry "unresolved data loss" on every subsequent
            # start, forever — and in DEV the reloader re-runs this on every
            # .py save, leaking another file each time. A false alarm here
            # degrades exactly the signal this work exists to create.
            # (An EXCEPTION is different — the outcome is unknown, so the outer
            # `except requests.RequestException` correctly KEEPS the snapshot.)
            attr_migration.clear_recovery_snapshot(snap_path)
            state.logger.warning(
                f"filament_attributes cleanup DELETE failed "
                f"({d_resp.status_code}): {d_resp.text[:300]}"
            )
            return

        c_resp = requests.post(
            f"{sm_url}/api/v1/field/filament/filament_attributes",
            # Group 68.11: the field as it was before the DELETE (its order, unit and
            # default value too), with the cleaned choices; `multi_choice` true unless
            # Spoolman said false (field_post_payload).
            json=field_post_payload(field, name=field.get("name") or "Filament Attributes",
                                    field_type=field.get("field_type") or "choice",
                                    choices=new_choices),
            timeout=15,
        )
        if not c_resp.ok:
            state.logger.error(
                f"filament_attributes cleanup POST failed "
                f"({c_resp.status_code}): {c_resp.text[:300]} — "
                "field is now MISSING from Spoolman. Re-run setup_fields.py "
                f"to restore. Restore data: {snap_path}"
            )
            return

        # Restore each filament's FULL extras dict (with deleted choices
        # filtered out of filament_attributes). Sending the whole dict
        # back preserves siblings — partial PATCH on `extra` makes
        # Spoolman replace the whole sub-document.
        #
        # Group 36 — this used to be a bare loop with no retry, a 10s timeout,
        # a narrow `except requests.RequestException`, and a failure COUNT that
        # named nobody. Of the three force_reset sites it was the worst for
        # recoverability, and it is the one that runs unattended at boot. It now
        # shares the same retrying, verifying restore as the two endpoints.
        restored, restore_failures, recovered = attr_migration.restore_extras(
            sm_url, payloads)
        failed = len(restore_failures)
        lost_ids = attr_migration.report_restore_failures(
            f"ensure_filament_attributes_cleaned({sorted(effective_delete)})",
            restore_failures, payloads,
        )
        if not restore_failures:
            attr_migration.clear_recovery_snapshot(snap_path)

        # Post-cleanup verification: re-fetch the field and confirm the
        # targets are ACTUALLY gone from the choices. If they survived the
        # DELETE+recreate, the "removed" claim is a lie (root cause (a) above)
        # — say so honestly instead of printing a misleading success line on
        # every boot. This is what turns the next prod boot into a definitive
        # diagnosis of why the cleanup keeps re-firing.
        survived = set()
        try:
            v = requests.get(f"{sm_url}/api/v1/field/filament", timeout=10)
            if v.ok:
                vfield = next(
                    (f for f in (v.json() or []) if f.get("key") == "filament_attributes"),
                    None,
                )
                if vfield is not None:
                    survived = effective_delete & set(vfield.get("choices") or [])
        except requests.RequestException:
            survived = set()  # couldn't verify; fall through to the success path

        # Group 36 — the casualty suffix is built ONCE and appended to BOTH
        # branches below. `survived` (Spoolman kept the choice) and `failed` (a
        # record was not restored) are independent, and the survived branch is
        # the one prod actually takes — so attaching the loss line only to the
        # else-branch meant a real, unrecoverable loss showed up as a yellow
        # "couldn't remove the choice" warning with no ids. That is the same
        # under-reporting that let months of silent drain go unnoticed.
        loss_suffix = (
            f"; ⚠️ LOST filament_attributes on filament(s) {lost_ids} — "
            f"recovery payload in hub.log and {snap_path}" if failed else ""
        )
        if survived:
            # Removal did NOT persist. Don't claim success — log a clear,
            # actionable diagnostic. `usage_diag` (above) tells us whether any
            # filament still references the survivors: zero-usage survivors
            # mean this Spoolman build won't drop the choice even via recreate
            # (needs a Spoolman upgrade or DB-level surgery); non-zero means
            # the values must be cleaned first (the restore PATCHes ran, so a
            # surviving non-zero count would itself be suspicious).
            still_used = {c: len(usage_diag.get(c, [])) for c in sorted(survived)}
            state.logger.warning(
                "filament_attributes cleanup: DELETE+recreate did NOT remove "
                f"{sorted(survived)} — they are STILL in the field's choices after "
                f"recreate (pre-cleanup usage: {still_used}). This Spoolman build "
                "likely treats choices as append-only across a field recreate; the "
                "choice cannot be dropped via the API and needs a Spoolman upgrade "
                "or a DB-level edit. Suppressing the misleading 'cleaned' log."
            )
            state.add_log_entry(
                "⚠️ Filament Attributes cleanup could not remove "
                f"{sorted(survived)} — Spoolman kept the choice after recreate "
                "(see hub.log; needs a Spoolman-side fix)"
                + loss_suffix + ".",
                "ERROR" if failed else "WARNING",
                "ff4444" if failed else "ffaa00",
            )
        else:
            # User-visible summary in the Activity Log (the hub.log line above
            # is for debugging; this one shows on the dashboard).
            #
            # Group 36 — a failed restore is DATA LOSS, not a footnote. This
            # used to read "N filaments restored, 1 failed" at INFO/blue, which
            # is how months of silent drain went unnoticed. Name the casualties
            # and raise the level so the dashboard shows it in red.
            state.add_log_entry(
                f"🧹 Filament Attributes cleaned: removed {sorted(effective_delete)} "
                f"({restored}/{len(payloads)} filaments restored"
                + (f", {recovered} confirmed by re-read" if recovered else "")
                + loss_suffix
                + ")",
                "INFO" if not failed else "ERROR",
                "00ccff" if not failed else "ff4444",
            )
    except requests.RequestException as e:
        state.logger.warning(f"ensure_filament_attributes_cleaned: network error: {e}")
    except Exception as e:
        state.logger.warning(f"ensure_filament_attributes_cleaned: unexpected error: {e}")


def _choices_named(new_choices):
    """"“Silk”" or "“Silk” and “Matte”", and the verb that goes with them."""
    named = [f"\u201c{c}\u201d" for c in new_choices] or ["\u201c\u201d"]
    words = named[0] if len(named) == 1 else ", ".join(named[:-1]) + " and " + named[-1]
    return words, ("wasn't" if len(named) == 1 else "weren't")


def _choice_refused(new_choices, field, raw, words=None):
    """A refused choice add (Group 67.5): its answer in words, and one WARNING Activity
    Log line naming the choice and the field, with the raw text (escaped: the log is
    HTML). The page fires several of these and drops the answers, so the line is the
    only trace a refusal leaves."""
    named, verb = _choices_named(new_choices)
    if words is None:
        words = f"{named} {verb} added to {field}: {refusal_words(raw)}"
    state.add_log_entry(f"⚠️ {state.esc(named)} {verb} added to Spoolman's {state.esc(field)} list: "
                        f"{state.esc(raw)}",
                        "WARNING", "ffaa00")
    return {"success": False, "msg": words}


def _answer_text(resp, limit=400):
    """An answer's body as text, at most `limit` characters ('' for none)."""
    text = getattr(resp, 'text', '')
    return text[:limit] if isinstance(text, str) else ''


def update_extra_field_choices(entity_type, key, new_choices):
    """Pulls existing field config, appends new choices, and POSTs it back to Spoolman.

    Answers {"success": True, "msg": "Choices updated"}, or {"success": False, "msg":
    <words>} (Group 67.5: in refusal_words' words, never an address, and each refusal
    leaves one WARNING Activity Log line naming the choice and the field: the page's
    tag pickers fire these and drop the answers, so a refusal left no trace at all)."""
    sm_url, _ = config_loader.get_api_urls()
    field = _FCC_EXTRA_FIELD_LABELS.get(entity_type, {}).get(key, key)      # Spoolman's own name, once it is read
    try:
        r = requests.get(f"{sm_url}/api/v1/field/{entity_type}", timeout=5)
        if r.ok:
            fields = r.json()
            target = next((f for f in fields if f['key'] == key), None)
            if target and 'choices' in target:
                field = target.get('name') or field
                updated_choices = list(set(target['choices'] + new_choices))
                updated_choices.sort()

                # The POST replaces the whole definition: everything else goes as
                # Spoolman has it (Group 68.11: its order, unit and default value too).
                payload = field_post_payload(target, choices=updated_choices)

                post_r = requests.post(f"{sm_url}/api/v1/field/{entity_type}/{key}", json=payload, timeout=5)
                if post_r.ok:
                    return {"success": True, "msg": "Choices updated"}
                return _choice_refused(new_choices, field,
                                       f"HTTP {post_r.status_code}: {_answer_text(post_r)}")
            return _choice_refused(new_choices, field, f"Spoolman's {entity_type} fields have no {key} that "
                                   f"takes choices", f"Spoolman has no {field} field that takes choices, "
                                   f"so no choice was added.")
        # Group 53.2: a refused field-list read used to fall through to None,
        # which neither add_choice route can read (one answered 500, one `null`).
        return _choice_refused(new_choices, field, f"the field list answered HTTP {r.status_code}: "
                               f"{_answer_text(r)}",
                               f"Spoolman's field list answered HTTP {r.status_code}, so no choice was added.")
    except Exception as e:
        state.logger.error(f"API Error updating field choices: {e}")
        return _choice_refused(new_choices, field, str(e))

def label_flag(extra):
    """A record's label status from its extras (Group 58.5): True (a label needs
    printing), False (its label is confirmed), None (no status on record: the key
    is absent, null or blank, or holds something that isn't a yes or a no).

    The absent case is real and common: Spoolman leaves a record's unset extra
    out of `extra`, it never answers false for it, and spools imported before the
    field existed have never had one. Reading that as False drew a green "label
    confirmed" tick on a spool nobody had checked.

    Works on raw and parsed extras alike: Spoolman's "true" / "false", a boolean,
    1 / 0, or a value still in its JSON quotes."""
    value = extra.get('needs_label_print') if isinstance(extra, dict) else None
    if value is None:
        return None
    text = str(value).strip().strip('"').strip().lower()
    if text in ('true', '1'):
        return True
    if text in ('false', '0'):
        return False
    return None


def _is_note_day(text):
    """True for a real date written YYYY-MM-DD, on every Python this runs on (3.11
    and newer read more shapes than that)."""
    try:
        return datetime.date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def audit_lost_from(location, extra):
    """Which audit lost a spool (Group 58, Derek's note: if one is found, it should
    be apparent that it was filed away because FCC didn't know where it went):
    {place, slot, on} for a spool at UNKNOWN with an audit's note, else None. A
    spool anywhere else is lost by nobody, whatever old note it carries.

    An audit writes <PLACE>:<slot>@<YYYY-MM-DD>, the slot possibly empty: read from
    the right, so a LocationID can hold a ':' or an '@'. A note with no real date
    after its last '@' is an older FCC's, which wrote the bare place: its whole text
    is the place, and `slot` and `on` are ''."""
    if str(location or '').strip().upper() != 'UNKNOWN' or not isinstance(extra, dict):
        return None
    note = str(extra.get('fcc_pre_audit_location') or '').strip().strip('"').strip()
    if not note:
        return None
    before, at, day = note.rpartition('@')
    if not at or not before or not _is_note_day(day):
        return {"place": note, "slot": "", "on": ""}
    place, colon, slot = before.rpartition(':')
    if not colon or not place:
        return {"place": before, "slot": "", "on": day}
    return {"place": place, "slot": slot, "on": day}


def audit_lost_words(lost):
    """"the audit of LR-MDB-1 slot 2 on 2026-11-01", from audit_lost_from's answer."""
    where = f"{lost['place']} slot {lost['slot']}" if lost.get('slot') else lost['place']
    return f"the audit of {where}" + (f" on {lost['on']}" if lost.get('on') else "")


def audit_turned_up_msg(sid, lost, archived=False):
    """What a scan of a lost spool says, outside an audit. One archived since (written
    off from the Unknown list, Group 69.1) is told to be weighed first: a move never
    un-archives a spool, so a place's label would file it there still archived at 0 g,
    out of that place's list and out of stock (the review of Group 69, D1)."""
    if archived and not lost:
        # The check of the review's fixes (W1): a spool put at Unknown by hand carries
        # no audit's note, and the Unknown list writes it off all the same.
        return (f"#{sid} turned up. It was archived at ❓ Unknown. "
                "Weigh it first to bring it back, then scan where it goes.")
    if archived:
        return (f"#{sid} turned up. It was marked lost by {audit_lost_words(lost)}, then archived. "
                "Weigh it first to bring it back, then scan where it goes.")
    return f"#{sid} turned up. It was marked lost by {audit_lost_words(lost)}. Scan where it goes."


def format_spool_display(spool_data):
    """Creates the text and color for the UI."""
    try:
        sid = spool_data.get('id', '?')
        # Legacy ID Check
        ext_id = str(spool_data.get('external_id', '')).replace('"', '').strip()
        if not ext_id or ext_id.lower() == 'none':
            fil_data = spool_data.get('filament', {})
            ext_id = str(fil_data.get('external_id', '')).replace('"', '').strip()
            if ext_id.lower() == 'none': ext_id = ""

        rem = int(spool_data.get('remaining_weight', 0) or 0)
        fil = spool_data.get('filament')
        extra = spool_data.get('extra', {})
        slot = extra.get('container_slot', '')
        if slot: slot = slot.strip('"')

        if not fil:
            return {"text": f"#{sid} [No Filament Data]", "color": "888888", "slot": slot}

        vendor_obj = fil.get('vendor')
        brand = vendor_obj.get('name', 'Generic') if vendor_obj else 'Generic'
        brand = str(brand).strip()
        
        mat = fil.get('material', 'PLA')
        mat = str(mat).strip().upper()
        
        fil_extra = fil.get('extra') or {}

        # Group 66.6: the shared reading, so an old "Silk, Matte" shows its tags.
        clean_attrs = filament_attribute_list(fil)
        smart_mat = f"{' '.join(clean_attrs)} {mat}".strip() if clean_attrs else mat
        
        col_name = fil_extra.get('original_color')
        if not col_name: col_name = fil.get('name', 'Unknown')
        if col_name: col_name = str(col_name).strip().title()

        parts = [f"#{sid}"]
        if ext_id: parts.append(f"[Legacy: {ext_id}]")
        parts.append(brand)
        parts.append(mat)
        parts.append(f"({col_name})")

        display_text = " ".join(parts)
        
        # [ALEX FIX] Generate a clean, non-redundant string for the new rich UI cards
        display_short = f"{brand} {mat} ({col_name})"
        
        # Color Logic
        multi_hex = fil.get('multi_color_hexes')
        if multi_hex:
            final_color = multi_hex 
        else:
            final_color = fil.get('color_hex', 'ffffff')
            
        direction = fil.get('multi_color_direction') or fil_extra.get('multi_color_direction') or 'longitudinal'

        return {
            "text": display_text, 
            "text_short": display_short,
            "color": final_color, 
            "color_direction": direction,
            "slot": slot,
            "details": {
                "id": sid,
                "external_id": ext_id,   # its old label's number, '' for none (Group 71.1)
                "brand": brand,
                "material": smart_mat,
                "color_name": col_name,
                "weight": rem,
                "temp": f"{fil.get('settings_extruder_temp', '')}°C" if fil.get('settings_extruder_temp') else "",
                # True, False or None (no status on record), so a card's "label
                # confirmed" tick means a label someone confirmed (label_flag).
                "needs_label_print": label_flag(extra),
                # {place, slot, on} for a spool an audit lost, else None.
                "lost_from": audit_lost_from(spool_data.get('location'), extra),
            }
        }

    except Exception as e:
        state.logger.error(f"Format Error: {e}")
        return {"text": f"#{spool_data.get('id', '?')} Error", "text_short": "Error", "color": "ff0000", "slot": ""}

def spool_ref(spool):
    """What a question, a toast or a line needs to name a spool (Group 72): {id, name
    ("Creality PETG (White)"), display (the whole text, its number and old label's too),
    color, color_direction, grams (left)}. {} when there is no record to name it from."""
    if not isinstance(spool, dict) or spool.get('id') is None:
        return {}
    info = format_spool_display(spool) or {}
    # `details` comes only with a whole answer: a record with no filament has no name.
    return {'id': spool['id'], 'name': (info.get('text_short') or '') if info.get('details') else '',
            'display': info.get('text') or f"#{spool['id']}", 'color': info.get('color') or '',
            'color_direction': info.get('color_direction') or 'longitudinal',
            'grams': spool.get('remaining_weight')}


def _build_location_match(s, target_loc_upper, check_unassigned=False):
    """Single source of truth for "is spool `s` at (or ghosted to)
    `target_loc_upper`?" plus the display-shaped item dict on a hit.

    Returns the detailed item dict (same shape get_spools_at_location_detailed
    emits) when the spool matches, else None. Extracted so both the
    per-location detailed lookup AND the bulk bucket_spools_by_location share
    the exact match + ghost (physical_source) logic — no drift between the two
    paths. `target_loc_upper` must already be upper-cased.

    L271 Phase 3.5 (review fix): "what spools are physically AT/under this
    location" is a LOCATION-STRING query, deliberately distinct from the nested
    `parent_id` tree (which drives the Location-Manager render, the occupancy
    rollup, and room resolution). The child match is the FLAT first-segment
    (`location_prefix`), NOT a transitive `is_descendant` walk —
    this preserves the exact pre-3.5 query behavior on the now-nested tree:
      • a ROOM query reaches its cart-ROWS (their first segment IS the room) but
        NOT a nested printer's toolheads (first segment is the printer) — so a
        room-level clear/delete can't sweep an actively-printing toolhead spool;
      • a CART query stays DIRECT-only (a row's first segment is the room, not
        the cart) — so deleting a cart doesn't silently cascade to its rows.
    The adversarial review (2026-06-04) flagged the transitive variant for
    enlarging the destructive blast radius and bypassing the active-print guard.
    """
    sloc = (s.get('location') or '').strip()
    extra = s.get('extra', {}) or {}
    match = False
    is_ghost = False
    ghost_slot = None

    # 1. Direct Location Match
    if check_unassigned:
        if not sloc:
            match = True
    elif sloc.upper() == target_loc_upper:
        match = True
    elif locations_db.location_prefix(sloc) == target_loc_upper:
        match = True

    # 2. [ALEX FIX] Physical Source Match (The Ghost Logic)
    # Strip the literal quotes that Spoolman adds to JSON String Fields!
    p_source_raw = str(extra.get('physical_source', '')).strip().replace('"', '')
    if locations_db.is_lost_trail(p_source_raw):
        # Group 69.4: Unknown is no trail. A spool that runs on a head with an
        # old trail of UNKNOWN is no ghost in the Unknown list.
        p_source_raw = ''
    if not match and not check_unassigned:
        p_source = p_source_raw.upper()
        if p_source == target_loc_upper or locations_db.location_prefix(p_source) == target_loc_upper:
            match = True
            is_ghost = True
            # Strip quotes from the slot too!
            ghost_slot = str(extra.get('physical_source_slot', '')).strip('"')

    if not match:
        return None

    info = format_spool_display(s)
    # [ALEX FIX] If Ghost, override the slot so it appears in the grid correctly
    final_slot = info['slot']
    if is_ghost and ghost_slot:
        final_slot = ghost_slot
    return {
        'id': s['id'],
        'display': info['text'],
        'color': info['color'],
        'color_direction': info.get('color_direction', 'longitudinal'),
        'slot': final_slot,
        'location': p_source_raw if is_ghost else sloc,                 # [ALEX FIX] Ensure UI can access exact physical location
        'archived': s.get('archived', False),
        'is_ghost': is_ghost,             # Flag for UI
        'deployed_to': sloc if is_ghost else None, # Where is it really?
        'remaining_weight': s.get('remaining_weight'),
        # 24.K — expose initial_weight so the printer-status bar can scale fill to
        # the spool's OWN capacity instead of a hard-coded 1000g denominator.
        'initial_weight': s.get('initial_weight'),
        # Group 66.10 fold (iii): the bar's whole, by the server's capacity rule (its own
        # total, else its filament's net weight; None when neither is known), never 1000.
        'capacity': effective_initial_weight(s),
        'details': info.get('details', {})
    }


def get_spools_at_location_detailed(loc_name):
    check_unassigned = (str(loc_name).upper() == 'UNASSIGNED')
    target_loc_upper = str(loc_name).upper()
    found = []
    try:
        # allow_archived=False mirrors the historical bare /api/v1/spool fetch
        # this function used inline (Spoolman omits archived spools by default).
        # Inside a one_spool_list_read block (Group 64.3 (1)) the block's one read
        # answers; a failed one answers [] here and says why on the block.
        shared = getattr(_ONE_LIST_READ, "ctx", None)
        spools = shared.spools() if shared is not None else get_all_spools(allow_archived=False)
        for s in spools or []:
            item = _build_location_match(s, target_loc_upper, check_unassigned)
            if item is not None:
                found.append(item)
    except Exception as e:
        state.logger.error(f"get_spools_at_location_detailed failed: {e}")
    return found

def get_spools_at_location(loc_name):
    return [s['id'] for s in get_spools_at_location_detailed(loc_name)]


def select_deduct_targets(loc_name):
    """Pick the spool id(s) to actually deduct from for ONE toolhead query,
    resolving the multi-spool ambiguity that otherwise N×-over-deducts a position
    (Group 22.4(1)). Returns (sids: list[int], ambiguous: bool).

    A toolhead query (get_spools_at_location_detailed) can return more than one
    spool: the CURRENTLY-LOADED spool (is_ghost=False — its `location` IS the
    toolhead) plus any stale `physical_source` GHOST trail (is_ghost=True — a spool
    that passed THROUGH this toolhead but is loaded elsewhere now). The ghost is
    not consuming filament here, so deducting the position's grams from it too is
    the over-deduct bug. Rule:
      • DIRECT wins: if any direct (non-ghost) match exists, return ONLY the
        distinct direct sids and DROP the ghosts.
      • ghost-only: no direct match → return the distinct ghost sids (preserves
        today's behavior; the mid-print-swap case where the loaded spool truly
        LEFT this toolhead is the separate 22.3 attribution gap, not collapsed
        here).
      • 0 matches → ([], False) — benign; the caller skips this position.
    ambiguous=True when 2+ DISTINCT chosen sids remain — genuinely two spools
    claiming one toolhead, physically impossible at one-spool-per-head, so the
    caller flags/handles it rather than silently over-deducting. De-dupes by sid.

    NB this de-conflicts WITHIN one toolhead query only. One physical spool feeding
    TWO toolhead positions (the shared-spool #230 case) is two SEPARATE loc_name
    queries each returning that one sid — handled additively by the per-position
    deduct loop, untouched here.
    """
    items = get_spools_at_location_detailed(loc_name)
    direct, ghost, seen = [], [], set()
    for it in items:
        try:
            sid = int(it['id'])
        except (KeyError, TypeError, ValueError):
            continue
        (ghost if it.get('is_ghost') else direct).append(sid)
    chosen = direct if direct else ghost
    out = []
    for sid in chosen:
        if sid not in seen:
            seen.add(sid)
            out.append(sid)
    return out, len(out) > 1


def bucket_spools_by_location(loc_ids, spools=None):
    """Bucket spools across MANY locations in ONE pass, sharing the exact
    match + display logic of get_spools_at_location_detailed.

    Returns {loc_id_upper: [item_dict, ...]}. Pass a pre-fetched `spools`
    list (parse_inbound_data output, e.g. from get_all_spools) to reuse a
    single HTTP round-trip; otherwise fetches the non-archived spool list
    once. Lets callers needing contents for many locations (the Printer
    Status widget) resolve every toolhead's occupancy in ONE Spoolman call
    instead of one fetch per toolhead.

    A spool matching more than one target (located at one toolhead but
    ghosted to another via physical_source) appears in BOTH buckets — byte
    -for-byte identical to calling get_spools_at_location_detailed per
    location, so this is a drop-in batched replacement with no behavioral
    drift.
    """
    targets = []
    seen = set()
    for l in (loc_ids or []):
        t = str(l).strip().upper()
        if t and t not in seen:
            seen.add(t)
            targets.append(t)
    buckets = {t: [] for t in targets}
    if not targets:
        return buckets
    if spools is None:
        spools = get_all_spools(allow_archived=False)
    for s in spools:
        for t in targets:
            item = _build_location_match(s, t, check_unassigned=(t == 'UNASSIGNED'))
            if item is not None:
                buckets[t].append(item)
    return buckets


def get_spools_at_location_strict(loc_name):
    """Like get_spools_at_location but RAISES on Spoolman transport/HTTP failure
    instead of silently returning [] — for safety-critical callers (the L18
    printer_map removal guard) that must FAIL CLOSED when they cannot verify
    whether a toolhead still holds spools. Matches by direct location AND by
    physical_source (ghost), mirroring get_spools_at_location_detailed."""
    sm_url, _ = config_loader.get_api_urls()
    resp = requests.get(f"{sm_url}/api/v1/spool", timeout=5)
    resp.raise_for_status()  # raise on 4xx/5xx so the caller can fail closed
    target = str(loc_name).strip().upper()
    ids = []
    for s in parse_inbound_data(resp.json()):
        sloc = (s.get('location') or '').strip().upper()
        extra = s.get('extra', {}) or {}
        p_source = str(extra.get('physical_source', '')).strip().replace('"', '').upper()
        if locations_db.is_lost_trail(p_source):
            p_source = ''   # Group 69.4, as _build_location_match
        # L271 Phase 3.5 (review fix): FLAT first-segment child match, matching
        # _build_location_match — a location-string query, not a transitive
        # parent_id walk. Keeps this fail-closed safety guard's scope exactly as
        # pre-3.5 (e.g. a printer key reaches its toolheads; a room does NOT
        # reach a nested printer's toolheads). See _build_location_match.
        if (sloc == target or p_source == target
                or locations_db.location_prefix(sloc) == target
                or locations_db.location_prefix(p_source) == target):
            ids.append(s['id'])
    return ids

def get_spools_at_location_detailed_strict(loc_name):
    """Like get_spools_at_location_detailed but RAISES on Spoolman transport/HTTP
    failure instead of silently returning [] — the fail-closed source resolver for
    the L298 bulk-move wrapper. A transient Spoolman outage must NOT make a source
    look EMPTY: that would turn a bulk move into a silent no-op that "succeeds"
    having moved nothing.

    Marries the raising fetch of get_spools_at_location_strict
    (`resp.raise_for_status()`) with the full match + ghost + display shaping of
    get_spools_at_location_detailed (via `_build_location_match`), so the detailed
    item dicts (id / slot / is_ghost / archived / location) are byte-identical to
    the fail-OPEN reader — only the failure MODE differs. The bare `/api/v1/spool`
    fetch (no `allow_archived=true`) mirrors get_spools_at_location_detailed's
    `allow_archived=False`, so archived spools are omitted here too."""
    sm_url, _ = config_loader.get_api_urls()
    resp = requests.get(f"{sm_url}/api/v1/spool", timeout=5)
    resp.raise_for_status()  # raise on 4xx/5xx so the caller can fail closed
    target_loc_upper = str(loc_name).upper()
    check_unassigned = (target_loc_upper == 'UNASSIGNED')
    found = []
    for s in parse_inbound_data(resp.json()):
        item = _build_location_match(s, target_loc_upper, check_unassigned)
        if item is not None:
            found.append(item)
    return found


def find_spools_by_legacy_id(legacy_id):
    """Return ALL spools attached to the filament with the given legacy
    (Spoolman `external_id`) value. Sorted: non-empty (>10g) first, then
    empty, each group ordered by spool id ascending. Returns [] if no
    filament matches the legacy id or if the lookup fails.

    Used by `find_spool_by_legacy_id` for backward-compatible
    single-id callers, and by `resolve_scan` to detect the ambiguous
    case (same legacy id mapped to multiple spools — Item 3.6).

    Group 67.6: how the lookup went is noted for read_outcome('legacy',
    legacy_id): 'record' (found spools), 'gone' (Spoolman answered, and no
    filament holds the id), 'unread' (an answer FCC couldn't use: an error
    status, or a body that isn't the list), 'none' (no answer). Its [] then
    reads as "couldn't read" where it was read as "not found".
    """
    sm_url, _ = config_loader.get_api_urls()
    legacy_id = str(legacy_id).strip()
    stage = 'none'
    try:
        fil_resp = requests.get(f"{sm_url}/api/v1/filament", timeout=5)
        stage = 'unread'
        if not fil_resp.ok:
            state.logger.warning(f"Legacy Spool Lookup: the filament list answered "
                                 f"HTTP {fil_resp.status_code}: {_log_body(fil_resp)}")
            _note_read('legacy', legacy_id, 'unread')
            return []
        target_filament_id = None
        for fil in parse_inbound_data(fil_resp.json()):
            ext = str(fil.get('external_id', '')).strip().replace('"', '')
            if ext == legacy_id:
                target_filament_id = fil['id']
                break
        if not target_filament_id:
            _note_read('legacy', legacy_id, 'gone')
            return []

        stage = 'none'
        spool_resp = requests.get(f"{sm_url}/api/v1/spool", timeout=5)
        stage = 'unread'
        if not spool_resp.ok:
            state.logger.warning(f"Legacy Spool Lookup: the spool list answered "
                                 f"HTTP {spool_resp.status_code}: {_log_body(spool_resp)}")
            _note_read('legacy', legacy_id, 'unread')
            return []

        non_empty = []
        empty = []
        for spool in parse_inbound_data(spool_resp.json()):
            if spool.get('filament', {}).get('id') == target_filament_id:
                if (spool.get('remaining_weight') or 0) > 10:
                    non_empty.append(spool)
                else:
                    empty.append(spool)
        non_empty.sort(key=lambda s: s.get('id', 0))
        empty.sort(key=lambda s: s.get('id', 0))
        _note_read('legacy', legacy_id, 'record' if (non_empty or empty) else 'gone')
        return non_empty + empty
    except Exception as e:
        state.logger.error(f"Legacy Spool Lookup Error: {e}")
        _note_read('legacy', legacy_id, stage)
        return []


def find_spool_by_legacy_id(legacy_id, strict_mode=False):
    """Finds a spool based on the Filament's legacy ID. Returns the first
    candidate (preferring non-empty spools) — for the multi-candidate
    disambiguation flow, callers should use `find_spools_by_legacy_id`
    directly so they can detect ambiguity.

    `strict_mode` is preserved for backward compatibility but the function
    now returns None whenever no filament matches the legacy id, which is
    the same observable behavior as the strict path."""
    del strict_mode  # API-stable shim; no behavioral difference any more.
    spools = find_spools_by_legacy_id(legacy_id)
    if spools:
        return spools[0]['id']
    return None

def find_filament_by_legacy_id(legacy_id):
    """Finds a filament definition directly by legacy ID. Group 67.6: how the
    lookup went is noted for read_outcome('legacy', legacy_id), as in
    find_spools_by_legacy_id, so its None reads as "couldn't read" where it was
    read as "not found"."""
    sm_url, _ = config_loader.get_api_urls()
    legacy_id = str(legacy_id).strip()
    stage = 'none'
    try:
        resp = requests.get(f"{sm_url}/api/v1/filament", timeout=5)
        stage = 'unread'
        if resp.ok:
            for fil in parse_inbound_data(resp.json()):
                ext = str(fil.get('external_id', '')).strip().replace('"','')
                if ext == legacy_id:
                    _note_read('legacy', legacy_id, 'record')
                    return fil['id']
            _note_read('legacy', legacy_id, 'gone')
            return None
        state.logger.warning(f"Legacy Filament Lookup: the filament list answered "
                             f"HTTP {resp.status_code}: {_log_body(resp)}")
        _note_read('legacy', legacy_id, 'unread')
    except Exception as e:
        state.logger.error(f"Legacy Filament Lookup Error: {e}")
        _note_read('legacy', legacy_id, stage)
    return None

def hex_to_rgb(hex_str):
    """Converts a #RRGGBB hex string to an (R, G, B) tuple. Returns None if invalid."""
    if not hex_str: return None
    h = hex_str.lstrip('#')
    try:
        if len(h) == 6:
            return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))
        if len(h) == 3:
            return tuple(int(h[i]*2, 16) for i in (0, 1, 2))
    except ValueError:
        pass
    return None

def hex_distance(hex1, hex2):
    """Calculates roughly the visual distance between two hex colors."""
    rgb1 = hex_to_rgb(hex1)
    rgb2 = hex_to_rgb(hex2)
    if rgb1 is None or rgb2 is None: return float('inf')
    return sum((rgb1[i] - rgb2[i]) ** 2 for i in range(3)) ** 0.5

def get_best_color_distance(target_hex, compare_hex_csv):
    """
    Given a target_hex, evaluates one or more hex codes separated by commas (multi-color).
    Returns the shortest distance among the options.
    """
    if not compare_hex_csv:
        return float('inf')
        
    distances = []
    for h in compare_hex_csv.split(','):
        h = h.strip()
        if h:
            distances.append(hex_distance(target_hex, h))
            
    if not distances:
        return float('inf')
    return min(distances)


def filament_attribute_list(fil):
    """Group 49.1: a filament's attribute tags ("For Infill", "Silk", "One-off"),
    cleaned the way the cards print them (format_spool_display): each one
    trimmed of spaces and stray quotes, blanks dropped, case kept.

    One parse, the shared _parse_filament_attrs_value, so a change there (Group
    54.3's comma split of a non-JSON "Silk, Matte") reaches search and the
    Low-stock list too. A non-dict filament or extra, or a value the parse can't
    read, gives []: an odd attribute value never breaks a search."""
    if not isinstance(fil, dict):
        return []
    extra = fil.get('extra')
    if not isinstance(extra, dict):
        return []
    try:
        raw = _parse_filament_attrs_value(extra.get('filament_attributes'))
    except Exception:
        return []
    out = []
    for a in raw:
        s = str(a).strip().strip('"').strip("'").strip()
        if s:
            out.append(s)
    return out


class SearchUnreadable(Exception):
    """search_inventory(strict=True) couldn't search: Spoolman didn't answer, or
    the search itself went wrong. Its text says which, for a person."""


SEARCH_ANSWER_UNREAD = "Spoolman's answer couldn't be read."


def _search_failure_words(e):
    """What a strict search that raised says (review of 7e3720f, S-4): Spoolman that
    didn't answer (no connection, a timeout), or an answer FCC couldn't read (a body
    that isn't JSON, a list of the wrong shape, a record the search doesn't know),
    never a Python error behind "didn't answer" when Spoolman did. requests'
    JSONDecodeError is a RequestException, and so an OSError, as well as a
    ValueError: it is tested first. The exception itself is logged by the caller."""
    json_error = getattr(requests.exceptions, 'JSONDecodeError', None)
    if json_error is not None and isinstance(e, json_error):
        return SEARCH_ANSWER_UNREAD
    if isinstance(e, (requests.exceptions.RequestException, OSError)):
        return "Spoolman didn't answer."
    return SEARCH_ANSWER_UNREAD


def search_inventory(query="", material="", vendor="", color_hex="", only_in_stock=False, empty=False, target_type="spool", min_weight="", max_weight="", deployed_state="", sort="", strict=False):
    """
    Searches Spoolman inventory objects (spools or filaments) based on fuzzy attributes and color closeness.
    Returns a sorted list of dictionaries matching the criteria.

    `deployed_state` (spool-only): '' or 'any' = no filter, 'deployed' = only
    spools currently on a toolhead (location ∈ printer_map) OR with a ghost
    physical_source set, 'undeployed' = the inverse. Filaments ignore this.

    `strict` (Group 58, the audit's 🔎 Find a spool): a search that couldn't be
    made raises SearchUnreadable instead of answering [], so a Spoolman that
    didn't answer reads as "Couldn't search", never as "No matches" (Group 52's
    rule); a filament search's spool-count read too. Its words say which failure
    it was (_search_failure_words). Left out, the search panel's [] stands as it
    was.
    """
    sm_url, _ = config_loader.get_api_urls()
    results = []

    # Load printer_map once so deployed_state filtering can check whether a
    # spool's location maps to a toolhead without touching the filesystem
    # per item. Cheap: config_loader caches internally.
    deployed_targets = set()
    if deployed_state and deployed_state.lower() in ('deployed', 'undeployed'):
        try:
            # L271 Phase 4 (step 2): read the printer_map from the first-class
            # Printer rows' toolheads[] (dual-read; falls back to config.json
            # until the rows are folded). Byte-identical key set on a migrated
            # system — this filter only consults pm.keys().
            pm = locations_db.get_active_printer_map()
            deployed_targets = {str(k).strip().upper() for k in pm.keys()}
        except Exception:
            deployed_targets = set()
    
    try:
        # If the user toggles 'In Stock' off (meaning they want to see everything), we must explicitly tell Spoolman API to return archived items
        archived_param = "" if only_in_stock else "?allow_archived=true"
        
        spools_for_count = []
        if target_type == "filament":
            resp = requests.get(f"{sm_url}/api/v1/filament{archived_param}", timeout=10)
            try:
                s_resp = requests.get(f"{sm_url}/api/v1/spool{archived_param}", timeout=10)
                if s_resp.ok:
                    spools_for_count = parse_inbound_data(s_resp.json())
                elif strict:
                    raise SearchUnreadable(f"Spoolman answered HTTP {s_resp.status_code}.")
            except SearchUnreadable:
                raise
            except:
                # The search panel counts 0 spools when this read fails; a strict search
                # (Group 58) says it couldn't search instead, as its docstring promises
                # (review of 7e3720f, S-4).
                if strict:
                    raise
        else:
            resp = requests.get(f"{sm_url}/api/v1/spool{archived_param}", timeout=10)
            
        if not resp.ok:
            state.logger.error(f"Failed to fetch {target_type}s for search: {resp.status_code}")
            if strict:
                raise SearchUnreadable(f"Spoolman answered HTTP {resp.status_code}.")
            return []

        all_items = parse_inbound_data(resp.json())
        
        # Build quick lookup for spool counts if we are answering a filament search
        spool_counts = {}
        if target_type == "filament" and spools_for_count:
            for s in spools_for_count:
                fid = s.get('filament', {}).get('id')
                if fid:
                    spool_counts[fid] = spool_counts.get(fid, 0) + 1
        
        # Tokenize the query for ANY-ORDER matching (e.g. "pla green" == "green pla")
        raw_query = query.strip().lower()
        query_tokens = [t for t in raw_query.split() if t]
        
        mat_lower = material.strip().lower()
        ven_lower = vendor.strip().lower()
        
        for item in all_items:
            # Normalize access whether it's a spool containing a filament, or the filament itself
            if target_type == "filament":
                fil = item
                spool = None
            else:
                spool = item
                fil = spool.get('filament', {})
                
            vid = fil.get('vendor', {}) or {}
            
            # 1. Evaluate explicit dropdown text filters
            if mat_lower and mat_lower not in str(fil.get('material', '')).lower(): continue
            if ven_lower and ven_lower not in str(vid.get('name', '')).lower(): continue
            
            # 2. Evaluate Weight states (Spool Only)
            rem = 0
            if spool:
                rem = spool.get('remaining_weight')
                if rem is None: rem = 0
                if only_in_stock and rem <= 0: continue
                if empty and rem > 0: continue
                if min_weight:
                    try:
                        if rem < float(min_weight): continue
                    except: pass
                if max_weight:
                    try:
                        if rem > float(max_weight): continue
                    except: pass

                # 2b. Deployment filter (spool-only). A spool counts as
                # deployed if its Spoolman location is a known toolhead OR
                # it carries a ghost physical_source hint (meaning it's
                # currently visually on a toolhead elsewhere).
                if deployed_state and deployed_state.lower() in ('deployed', 'undeployed'):
                    sloc_up = str(spool.get('location') or '').strip().upper()
                    extra_map = spool.get('extra') or {}
                    ghost_src = str(extra_map.get('physical_source') or '').strip().replace('"', '').upper()
                    is_deployed = (sloc_up in deployed_targets) or (
                        ghost_src and ghost_src in deployed_targets
                    )
                    if deployed_state.lower() == 'deployed' and not is_deployed:
                        continue
                    if deployed_state.lower() == 'undeployed' and is_deployed:
                        continue
            
            # 3. Fuzzy Keyword Match (Tokenized)
            # Support `color_hexes` for multi-color gradients
            base_color = str(fil.get('multi_color_hexes', ''))
            if not base_color:
                base_color = str(fil.get('color_hex', ''))
                
            color_name = str(fil.get('extra', {}).get('original_color', '')).lower() if fil.get('extra') else ""
            
            if query_tokens:
                # Build a single robust string representing all the item's metadata
                item_id = str(item.get('id', ''))
                # Group 49.1: the filament's attribute tags are searchable text
                # too (spool and filament mode alike), so "infill" finds the For
                # Infill filaments and their spools, and a multi-word tag works
                # through the every-token rule below ("for infill", "matte pla").
                attr_text = " ".join(a.lower() for a in filament_attribute_list(fil))
                matchable = f"{item_id} {str(fil.get('name', '')).lower()} {str(fil.get('material', '')).lower()} {str(vid.get('name', '')).lower()} {color_name} {attr_text}"
                
                # ALL tokens must be present somewhere in the matchable string
                token_match_failed = False
                for token in query_tokens:
                    if token not in matchable:
                        token_match_failed = True
                        break
                
                if token_match_failed:
                    continue
                    
            # 4. Color Matching Algorithm (Gradient Aware)
            c_dist = 0
            if color_hex:
                c_dist = get_best_color_distance(color_hex, base_color)
                # If they explicitly wanted a color and parsing failed or no color exists, light penalty
                if c_dist == float('inf'): c_dist = 999 
                
            # 5. Format display & Inject Context
            # We adapt format_spool_display to handle returning standard data, then extract it for our unified card list
            locDisplay = ""
            is_ghost = False
            final_slot = ""
            
            if spool:
                info = format_spool_display(spool)
                sloc = str(spool.get('location', '')).strip()
                
                extra = spool.get('extra', {})
                p_source = str(extra.get('physical_source', '')).strip().replace('"', '')
                if locations_db.is_lost_trail(p_source):
                    p_source = ''   # Group 69.4: Unknown is no trail, so no "at UNKNOWN" card
                if p_source and p_source.upper() != sloc.upper():
                    is_ghost = True
                    ghost_slot = str(extra.get('physical_source_slot', '')).strip('"')
                
                final_slot = info['slot']
                if is_ghost and locals().get('ghost_slot'): final_slot = ghost_slot
                locDisplay = p_source if is_ghost else sloc
            else:
                # Formatting a raw Filament context
                v_name = str(vid.get('name', 'Generic')).strip()
                m_name = str(fil.get('material', 'PLA')).strip().upper()
                
                # Group 66.6: the shared reading, so an old "Silk, Matte" shows its tags.
                clean_attrs = filament_attribute_list(fil)
                smart_m_name = f"{' '.join(clean_attrs)} {m_name}".strip() if clean_attrs else m_name
                
                c_name = str(color_name).strip().title() if color_name else str(fil.get('name', 'Unknown')).strip().title()
                
                base_text = f"{v_name} {m_name} ({c_name})"
                info = {
                    "text": f"#{fil.get('id', '?')} {base_text}",
                    "text_short": base_text,
                    # Pass the full multi-color hex string through so filament cards
                    # render the same gradient / coextruded visuals as spool cards.
                    # getFilamentStyle() on the frontend handles CSV/JSON lists.
                    "color": base_color if base_color else "888888",
                    "slot": "",
                    "details": {
                        "id": fil.get('id', '?'),
                        "brand": v_name,
                        "material": smart_m_name,
                        "color_name": c_name,
                        "weight": 0,
                        "temp": f"{fil.get('settings_extruder_temp', '')}°C" if fil.get('settings_extruder_temp') else ""
                    }
                }
                
            direction = str(fil.get('multi_color_direction') or fil.get('extra', {}).get('multi_color_direction') or 'longitudinal')
            
            results.append({
                'id': item['id'],
                'display': info['text'],
                'display_short': info.get('text_short', info['text']),
                'color': info['color'],
                'color_direction': direction,
                'slot': final_slot,
                'location': locDisplay,
                'is_ghost': is_ghost,
                'remaining': round(rem) if isinstance(rem, float) else rem,
                'color_dist': c_dist,
                'type': target_type,
                'archived': item.get('archived', False),
                'spools_count': spool_counts.get(item['id'], 0) if target_type == "filament" else None,
                'details': info.get('details', {})
            })
            
        # Explicit sort override (currently filament-only). Apply before
        # falling through to the default heuristics so an explicit sort
        # takes precedence over color/weight-implicit ordering.
        sort_token = (sort or '').strip().lower()
        if target_type == 'filament' and sort_token in ('spools_desc', 'spools_asc'):
            # `spools_count` is always populated for filament searches
            # above; coerce None defensively in case a future code path
            # leaves it unset.
            if sort_token == 'spools_desc':
                results.sort(key=lambda x: (-(x.get('spools_count') or 0), -x['id']))
            else:
                results.sort(key=lambda x: ((x.get('spools_count') or 0), -x['id']))
            return results

        # Sort by color distance (closest first), then by ID (newest first usually)
        # If min_weight is present, we prioritize sorting by ascending weight to surface near-empty spools first
        if color_hex:
            if min_weight:
                results.sort(key=lambda x: (x['color_dist'], x['remaining'], -x['id']))
            else:
                results.sort(key=lambda x: (x['color_dist'], -x['id']))
        else:
            if min_weight:
                results.sort(key=lambda x: (x['remaining'], -x['id']))
            else:
                results.sort(key=lambda x: -x['id'])

        return results

    except SearchUnreadable:
        raise
    except Exception as e:
        state.logger.error(f"Search Spools API Error: {e}")
        if strict:
            raise SearchUnreadable(_search_failure_words(e))
        return []