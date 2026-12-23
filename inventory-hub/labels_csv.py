"""Label/text helpers + the label-CSV endpoint (L316 step 3).

Moved from app.py: the pure label helpers (clean_string, hex_to_rgb,
get_smart_type, get_color_name, get_best_hex, sanitize_label_text,
flatten_json), the atomic CSV writer _write_label_csv, and the print
queue's route /api/print_batch_csv. Group 70.3 removed February 2026's
browser-print route /api/print_label (a stub since 2026-02-09) and the
unused /api/print_location_label (no caller since the location window
queues its label): git keeps both (see 70-labels-print-queue.md). The CSVs
these write are P-touch database sources — row dicts and column headers are
a silent contract with the .lbx templates (pinned by
tests/test_l316_charact_label_*.py + tests/test_label_csv_export.py).

Python 3.9 runtime (the container image) — keep syntax 3.9-safe.
"""
from flask import request, jsonify  # type: ignore
import requests  # type: ignore
import csv
import os
import re
import tempfile
import threading

import state  # type: ignore
import config_loader  # type: ignore
import locations_db  # type: ignore
import spoolman_api  # type: ignore
import print_queue_store  # type: ignore
import label_jobs  # type: ignore
import label_sets  # type: ignore

from app_core import app

def clean_string(s):
    if isinstance(s, str): return s.strip('"').strip("'")
    return s

def hex_to_rgb(hex_str):
    # 28.A1 — strip the leading '#' BEFORE the length guard so a '#'-prefixed
    # short hex (e.g. '#AABBC') is rejected instead of parsing the blue channel
    # from a single digit. len() must measure the actual hex payload.
    if not hex_str: return "", "", ""
    clean_hex = hex_str.lstrip('#')
    if len(clean_hex) < 6: return "", "", ""
    try:
        return int(clean_hex[0:2], 16), int(clean_hex[2:4], 16), int(clean_hex[4:6], 16)
    except ValueError:
        return "", "", ""

def get_smart_type(material, extra_data):
    material = clean_string(material) or ""
    # Group 66.6: the shared reading (an old "Silk, Matte" is Silk and Matte, and a
    # stray non-text item no longer raises a TypeError out of the label export).
    attrs_list = spoolman_api._parse_filament_attrs_value(extra_data.get('filament_attributes', '[]'))
    clean_attrs = [clean_string(a) for a in attrs_list if a]
    # 28.A2 — join only the non-empty parts so an empty material doesn't leave a
    # trailing space ('Matte ') in the label CSV Type column.
    parts = clean_attrs + ([material] if material else [])
    return ' '.join(parts)

# A filament name "Family (Maker's name)": one pair of brackets, at its end.
_NAME_BRACKETS = re.compile(r'^\s*(?P<family>[^()]*?[^()\s])\s*\(\s*(?P<maker>[^()]*?)\s*\)\s*$')
_NAME_WORDS = re.compile(r'[^\W\d_]+')


def _tag_key(text):
    return ' '.join(str(text).lower().split())


def _colour_from_name(name, extra):
    """What a label prints for the colour of a filament with no Original Color.

    Derek names filaments "Family (Maker's name)", the colour family first so
    Spoolman's lists sort and filter by it, and puts some of a filament's tags in the
    brackets too, since Spoolman can't filter or sort on a tag (2026-12-16: "Including
    the tags was a way to get the color and some of the tags into the list of
    colors"). On a label that made the colour long, so small ("the color can be a bit
    on the small side"). Two rules, each true of any name (his pick (a), over taking
    the brackets always: "I don't want to get too crazy here with the names and trying
    to figure it out, when it only works for this instance, and could break others"):

    - a piece of the brackets, between commas, that is one of the filament's own tags
      is left out, since the type line prints the tags ("Blue (Gradient Blue-Purple,
      Transparent, High Speed)" with those two tags is "Blue (Gradient Blue-Purple)"),
      and brackets with nothing left print the colour before them ("Blue (Matte)" with
      the tag Matte is "Blue");
    - brackets that repeat a word of the colour before them and add words of their own
      are the colour alone ("Black (Galaxy Black)" is "Galaxy Black", while "Galaxy
      Black (Black)" adds nothing and stays whole).

    Any other name prints as it is ("White (Marble Cement Gray)"): its Original Color
    is what says a shorter colour for its label."""
    m = _NAME_BRACKETS.match(name)
    if not m:
        return name
    family, maker = m.group('family'), m.group('maker')
    raw = extra.get('filament_attributes', '[]') if isinstance(extra, dict) else '[]'
    tags = set(_tag_key(clean_string(t)) for t in spoolman_api._parse_filament_attrs_value(raw) if t)
    pieces = [p.strip() for p in maker.split(',') if p.strip()]
    kept = [p for p in pieces if _tag_key(p) not in tags]
    if not kept:
        return family
    left = ', '.join(kept)
    family_words = set(w.lower() for w in _NAME_WORDS.findall(family))
    left_words = set(w.lower() for w in _NAME_WORDS.findall(left))
    if family_words & left_words and left_words - family_words:
        return left
    if len(kept) == len(pieces):
        return name
    return '%s (%s)' % (family, left)


def get_color_name(item_data):
    """The colour a label prints: the filament's Original Color, else its name, read by
    _colour_from_name (Group 70b, 2026-12-16)."""
    extra = item_data.get('extra', {})
    if 'original_color' in extra:
        val = clean_string(extra['original_color'])
        if val: return val
    # 28.A3 — quote-strip the name fallback too (symmetry with the
    # original_color path); a JSON-quoted filament name would otherwise print
    # with literal quotes on the label.
    name = clean_string(item_data.get('name', 'Unknown'))
    if name is None:
        # A filament Spoolman holds with no name (and no Original Color): no colour words,
        # never the word "None" on its label (the review of Group 70b, older than it).
        return ''
    return _colour_from_name(name, extra) if isinstance(name, str) else name

def get_best_hex(item_data):
    extra = item_data.get('extra', {})
    multi_hex = item_data.get('multi_color_hexes') or extra.get('multi_color_hexes')
    if multi_hex:
        # 28.A4 — return the first NON-EMPTY comma-segment; an empty leading
        # segment (',445566') must not abandon multi_color_hexes entirely.
        for seg in multi_hex.split(','):
            seg = seg.strip()
            if seg: return seg
    return item_data.get('color_hex', '')

def label_words(filament, swatch=False):
    """What a spool's or a filament's printed label says, from the columns the label
    CSV writes for it: its Brand, Color and Type, emoji spelled as the label prints
    them ("Prusament · Galaxy Black · Silk PLA"). Group 69.6a (Derek, 2026-12-09:
    "Possibly even list what the new label should say. so user can confirm if a new
    label is present"): a scan that clears a "needs a new label" flag names it.
    `filament` is the filament record; a spool's nests it.

    `swatch`: a filament's swatch prints its Hex and R/G/B too (the swatch CSV's
    columns), and a colour corrected in Edit Filament changes only those, so a FIL:
    read of the old swatch matched the words (Group 69's review, C1): "…, Hex
    72071C (R114 G7 B28)", as get_best_hex and hex_to_rgb give them to the CSV."""
    fil = filament if isinstance(filament, dict) else {}
    vendor = fil.get('vendor') if isinstance(fil.get('vendor'), dict) else {}
    extra = fil.get('extra') if isinstance(fil.get('extra'), dict) else {}
    brand = sanitize_label_text(vendor.get('name', 'Unknown') if vendor else 'Unknown')
    color = sanitize_label_text(get_color_name(dict(fil, extra=extra)))
    kind = sanitize_label_text(get_smart_type(fil.get('material', 'Unknown'), extra))
    words = " · ".join(str(p).strip() for p in (brand, color, kind) if str(p or '').strip())
    if swatch:
        hex_val = str(get_best_hex(dict(fil, extra=extra)) or '').strip()
        r, g, b = hex_to_rgb(hex_val)
        if hex_val and r != "":
            words += f", Hex {hex_val} (R{r} G{g} B{b})"
    return words


def spool_label_row(raw_data, item_id):
    """The spool label CSV's row for one spool record (`raw_data`, Spoolman's spool with
    its filament nested). Group 70b.2: FCC's own drawn labels read the same row
    (label_render), so a label FCC draws says what P-touch's would. Raises on a record
    it can't make a row of, as the send's own code did."""
    row_data = {}
    fil_data = raw_data.get('filament', {})
    vendor_data = fil_data.get('vendor', {})
    fil_extra = fil_data.get('extra', {})

    row_data['ID'] = item_id
    row_data['Brand'] = sanitize_label_text(vendor_data.get('name', 'Unknown') if vendor_data else 'Unknown')
    row_data['Color'] = sanitize_label_text(get_color_name(fil_data))
    raw_material = fil_data.get('material', 'Unknown')
    row_data['Type'] = sanitize_label_text(get_smart_type(raw_material, fil_extra))
    hex_val = get_best_hex(fil_data)
    row_data['Hex'] = hex_val
    r, g, b = hex_to_rgb(hex_val)
    row_data['Red'] = r; row_data['Green'] = g; row_data['Blue'] = b
    # Group 70.1: Spoolman answers a spool whose weight it can't work out
    # with "remaining_weight": null, which made every spool label of the
    # send fail (None has no :.0f). Its label leaves the column blank.
    left = raw_data.get('remaining_weight', 0)
    row_data['Weight'] = (f"{left:.0f}g" if isinstance(left, (int, float))
                          and not isinstance(left, bool) else "")
    row_data['QR_Code'] = f"ID:{item_id}"

    flat_data = flatten_json(raw_data)
    for k, v in flat_data.items():
        if k not in row_data: row_data[k] = v
    return row_data


def filament_label_row(raw_data, item_id):
    """The swatch label CSV's row for one filament record (Group 70b.2: label_render
    reads it too). Raises on a record it can't make a row of."""
    row_data = {}
    fil_data = raw_data
    vendor_data = raw_data.get('vendor', {})
    fil_extra = raw_data.get('extra', {})

    row_data['ID'] = item_id
    # 28.A9 — sanitize Brand/Color/Type in swatch mode too (spool and
    # location modes already do); without this, emoji reach the
    # P-touch swatch CSV unsanitized.
    row_data['Brand'] = sanitize_label_text(vendor_data.get('name', 'Unknown') if vendor_data else 'Unknown')
    row_data['Color'] = sanitize_label_text(get_color_name(fil_data))
    raw_material = fil_data.get('material', 'Unknown')
    row_data['Type'] = sanitize_label_text(get_smart_type(raw_material, fil_extra))
    hex_val = get_best_hex(fil_data)
    row_data['Hex'] = hex_val
    r, g, b = hex_to_rgb(hex_val)
    row_data['Red'] = r; row_data['Green'] = g; row_data['Blue'] = b

    # 28.A10 — a deliberate 0°C bed/extruder temp is a real value:
    # test `is not None`, not falsiness, so it prints '0°C' not blank.
    t_noz = fil_data.get('settings_extruder_temp')
    row_data['Temp_Nozzle'] = f"{t_noz}°C" if t_noz is not None else ""
    t_bed = fil_data.get('settings_bed_temp')
    row_data['Temp_Bed'] = f"{t_bed}°C" if t_bed is not None else ""
    dens = fil_data.get('density')
    row_data['Density'] = f"{dens} g/cm³" if dens else ""
    row_data['QR_Code'] = f"FIL:{item_id}"

    flat_data = flatten_json(raw_data)
    for k, v in flat_data.items():
        if k not in row_data: row_data[k] = v
    return row_data


def location_label_name(item_id, loc_data, ask_spoolman=True):
    """The name a location label prints: its locations.json row's Name, else the name of
    Spoolman's location of that id, else the id itself (the location CSV's rule; Group
    70b.2: label_render's callers read it too). `ask_spoolman=False` (FCC's own drawing,
    which reads each source once per call: the review of Group 70b) names a place the file
    doesn't hold by its id, with no read."""
    if loc_data:
        return loc_data.get('Name', 'Unknown')
    if not ask_spoolman:
        return str(item_id)
    sm_url, _ = config_loader.get_api_urls()
    try:
        resp = requests.get(f"{sm_url}/api/v1/location/{item_id}", timeout=2)
        if resp.ok:
            s_data = resp.json()
            return s_data.get('name', str(item_id))
        return str(item_id)
    except:
        return str(item_id)


def location_label_rows(location_id, name, loc_data):
    """A location label's CSV row, and its slot labels' rows when its locations.json row
    (`loc_data`) holds more than one spool: (row, [slot rows]). Group 70b.2: label_render's
    callers read them too."""
    row_data = {}
    row_data['LocationID'] = location_id
    row_data['Name'] = name
    # [ALEX FIX] Enforce LOC: prefix for Location QR Codes
    row_data['QR_Code'] = f"LOC:{location_id}"

    # --- CLEAN NAME & SLOT GENERATION ---
    clean_name = sanitize_label_text(name)
    row_data['Cleaned_Name'] = clean_name

    max_spools = 0
    if loc_data:
        for k, v in loc_data.items():
            if k.strip().lower() == 'max spools':
                try: max_spools = int(v)
                except: max_spools = 0
                break

    # [ALEX FIX] Removed the DUPLICATE "Slot Generation" block that was here.
    # [ALEX FIX] Added "Slot" column logic.
    slots = []
    if max_spools > 1:
        for i in range(1, max_spools + 1):
            slots.append({
                "LocationID": location_id,
                "Slot": f"Slot {i}", # <--- NEW FIELD
                "Name": f"{name} Slot {i}",
                "Cleaned_Name": f"{clean_name} Slot {i}",
                "QR_Code": f"LOC:{location_id}:SLOT:{i}"
            })
    return row_data, slots


def sanitize_label_text(text):
    if not isinstance(text, str): return str(text)
    # 🛠️ EMOJI TRANSLATION MAP — keys are the BARE base code points. Each is
    # matched in both its emoji-presentation form (base + U+FE0F VS16) and its
    # bare form, so (28.A5): a bare ⚠ (U+26A0) is mapped, and an emoji-
    # presentation ⚡️ (U+26A1 U+FE0F) is replaced WITHOUT leaving a stray
    # invisible VS16 in the P-touch CSV. VS16 on unmapped emoji is untouched.
    replacements = {
        "🦝": "Raccoon",
        "⚡": "Bolt",
        "🔥": "Fire",
        "📦": "Box",
        "⚠": "Warn",
    }
    vs16 = "️"  # U+FE0F variation selector (emoji-presentation form)
    for char, name in replacements.items():
        text = text.replace(char + vs16, name)  # emoji-presentation form first
        text = text.replace(char, name)         # bare form
    return text


def flatten_json(y):
    """Flatten a nested dict/list into single-level column→value pairs for the
    label CSV extras spillover.

    28.A6 / 28.A7 — no silent data loss:
      - a bare scalar input gets a 'value' key (not an empty-string header);
      - a NESTED empty dict/list is preserved as an empty-string column instead
        of vanishing (a top-level empty container still yields {} — no key);
      - a mangled-key COLLISION (a literal 'a_b' key vs a nested {'a':{'b'}})
        is disambiguated with a '__N' suffix so neither value is overwritten.
    """
    out = {}

    def _put(key, value):
        # 28.A7 — never silently overwrite a colliding mangled key.
        if key not in out:
            out[key] = value
            return
        n = 2
        while f"{key}__{n}" in out:
            n += 1
        out[f"{key}__{n}"] = value

    def flatten(x, name=''):
        if type(x) is dict:
            if not x:
                # 28.A7 — a nested empty dict would otherwise emit no column;
                # keep it (a top-level empty container has no key → skip).
                if name:
                    _put(name[:-1], '')
                return
            for a in x:
                flatten(x[a], name + a + '_')
        elif type(x) is list:
            if not x:
                if name:
                    _put(name[:-1], '')
                return
            i = 0
            for a in x:
                flatten(a, name + str(i) + '_')
                i += 1
        else:
            # 28.A6 — a bare scalar (name='') gets a 'value' header, not ''.
            _put(name[:-1] if name else 'value', x)

    flatten(y)
    return out

# --- PRINT ROUTES ---
def _write_label_csv(path, fieldnames, rows, *, overwrite, write_header):
    """Write label rows to `path` as a CSV.

    OVERWRITE goes through a per-call temp file + ``os.replace`` so the target
    is never left torn — a crash or a held handle can't produce a half-written
    label file (the destructive path is the one that truncates, so it's the one
    worth making atomic). APPEND adds rows at the end in place.

    Either path raises ``PermissionError`` when the target is held open by
    another process — Brother P-touch keeps the CSV open when its label
    template links it as a database source, and Excel does the same. We let
    that propagate so the caller surfaces it (Activity Log + a long toast)
    instead of swallowing it; the temp file is cleaned up on failure so locked
    re-export attempts don't accumulate stray ``.tmp`` files. On a lock we tag
    the raised PermissionError with ``fcc_locked_name`` (the offending file's
    basename) so the caller names the RIGHT file — the main labels CSV and the
    slots CSV can be held independently.
    """
    def _rm_quiet(p):
        try:
            if os.path.exists(p):
                os.remove(p)
        except OSError:
            pass

    try:
        if overwrite:
            folder = os.path.dirname(path) or "."
            fd, tmp = tempfile.mkstemp(prefix=".labels_", suffix=".csv.tmp", dir=folder)
            # os.fdopen takes ownership of fd; if it raises (it won't with these
            # static args, but be leak-proof), close the raw fd ourselves. Once
            # the `with` owns it, never double-close (the fd number could be
            # reused) — later failures only clean the temp file.
            try:
                f = os.fdopen(fd, "w", newline="", encoding="utf-8")
            except BaseException:
                os.close(fd)
                _rm_quiet(tmp)
                raise
            try:
                with f:
                    writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
                    if write_header:
                        writer.writeheader()
                    writer.writerows(rows)
                    f.flush()
                    os.fsync(f.fileno())  # durability parity with the house atomic-write helpers
                # Atomic swap on the same filesystem. Raises PermissionError if
                # `path` is locked (P-touch / Excel holds the handle).
                os.replace(tmp, path)
            except BaseException:
                _rm_quiet(tmp)
                raise
        else:
            with open(path, "a", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
                if write_header:
                    writer.writeheader()
                writer.writerows(rows)
    except PermissionError as e:
        # Tag which file was actually locked so the caller's message points the
        # user at the right one (not always the main labels CSV).
        if not getattr(e, "fcc_locked_name", None):
            e.fcc_locked_name = os.path.basename(path)
        raise


@app.route('/api/print_batch_csv', methods=['POST'])
def api_print_batch_csv():
    """Writes one kind of queued label (spools, filaments' swatches or locations) into
    its label CSV, a P-touch template's database.

    Group 70.1 / 70.2: a kind is written only when every label of it was read, and
    the answer says exactly which labels leave the print queue:
      written  the ids (as sent) whose rows are now in the file;
      gone     [{id, why}]: labels whose spool or filament isn't in Spoolman any more
               (Spoolman's 404), or whose id isn't one: they leave the queue too;
      unread   [{id, why}]: the label FCC couldn't read (no answer, or an answer that
               isn't its record), after which reading stops and nothing of the kind is
               written, so the kind stays queued. Writing the rest would let the next
               send, with Overwrite on, replace them before they were printed;
      files    [{name, written}]: each file the send wrote, or was held from.
    With Overwrite off every existing file the kind adds to is checked before any is
    written, so a file P-touch holds writes nothing of the kind (a resend after a
    lock used to add the same rows twice to the file written the first time). The
    CSVs' columns, their order, every row's values and its QR text are the P-touch
    templates' contract and are unchanged (tests/test_l316_charact_label_*.py,
    tests/test_label_csv_export.py, tests/test_label_batch_70.py).

    Group 70's review: a kind's files are written all or none (a file that fails puts
    back each written before it, so a resend never adds a label twice); a file that
    holds nothing, or one Excel saved with a BOM, keeps its header; two sends of one
    kind take turns; and a send from today's page (`from_queue`) writes only labels
    still in FCC's print queue (print_queue_store), takes off it the ones it wrote or
    found gone, and names the rest under `not_queued`.

    The review of Group 70b: a label a label job's helper is printing now, or one FCC
    is unsure of, is that job's, and a send from today's page leaves it out and names
    it under `in_print_job` (it stays in the queue until the job says it printed);
    the labels the send writes are its own until it ends (label_jobs.reserve_for_send),
    so a helper taking a job meanwhile leaves them out, as it does a label sent before
    it took the job."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    reserved = []
    with _send_lock(data.get('mode', 'spool')):
        try:
            return _print_batch(data, reserved)
        finally:
            if reserved:
                try:
                    label_jobs.release_send(reserved)
                except Exception as e:
                    state.logger.warning(f"Label CSV: couldn't let go of the labels it was writing: {e}")


def _print_batch(data, reserved=None):
    """The send itself, under its kind's lock (api_print_batch_csv). The queue keys it
    holds for itself go into `reserved`, which its caller lets go of."""
    ids = data.get('ids', [])
    mode = data.get('mode', 'spool')
    clear_old = data.get('clear_old', False)
    overwrite = bool(clear_old)
    # Group 70's review (r2-3): today's page sends `from_queue`, and the send writes
    # only the labels still in FCC's print queue, and takes off it the ones it wrote or
    # found gone. A send whose page gave up waiting still takes its labels off, so a
    # resend (which waits for it on the kind's lock) finds them gone and never writes
    # them twice. An older page's send, and a test's, is written as it always was.
    from_queue = data.get('from_queue') is True

    if not ids: return jsonify({"success": False, "msg": "Empty Queue"})

    cfg = config_loader.load_config()

    # --- 1. DETERMINE FILENAME ---
    if mode == 'spool': filename = "labels_spool.csv"
    elif mode == 'location': filename = "labels_locations.csv"
    else: filename = "labels_swatch.csv"
    noun = _KIND_NOUN.get(mode, 'swatch')

    csv_path = cfg.get("print_settings", {}).get("csv_path", filename)

    # 🛠️ AUTO-CREATE FOLDER FIX
    if "/" in csv_path or "\\" in csv_path:
        folder = os.path.dirname(csv_path)
        try:
            os.makedirs(folder, exist_ok=True)
        except Exception as e:
            state.logger.warning(f"Could not create folder {folder}: {e}")
        csv_path = os.path.join(folder, filename)

    # Every label the send asked for, folded by what it names (57 and "57" are one),
    # in the queue's order; each keeps the ids as they were sent, for the page.
    order, sent_as = [], {}
    for raw in (ids if isinstance(ids, list) else [ids]):
        if mode == 'location':
            key = ('loc', str(raw))
        else:
            n = _label_number(raw)
            key = ('id', n) if n is not None else ('bad', str(raw))
        if key not in sent_as:
            order.append(key)
            sent_as[key] = []
        if not any(raw == r and type(raw) is type(r) for r in sent_as[key]):
            sent_as[key].append(raw)

    gone, unread = [], []
    files = []
    not_queued = []     # folded keys of labels that had left FCC's queue (from_queue)
    in_print_job = []   # folded keys of labels a label job is printing now (from_queue)
    held_how = {}       # folded key -> how its job clears it: 'copy', 'whole' or 'ask' (_in_job_words)
    empty_sets = []     # LocationIDs of queued sets whose every label is at ×0 (Group 70c)

    def _answer(success, msg, **more):
        written = list(more.pop('written', []))
        if from_queue:
            _take_off_queue(mode, {_fold(mode, rid) for rid in written}
                            | {_fold(mode, rid) for rids, _why in gone for rid in rids})
            if not_queued:
                msg = (str(msg or '') + " " + _left_words(mode, not_queued)).strip()
            if in_print_job:
                msg = (str(msg or '') + " " + _in_job_words(mode, in_print_job, held_how)).strip()
            if empty_sets:
                n = len(empty_sets)
                msg = (str(msg or '') + " " + (f"{_join(empty_sets)}'s label set prints nothing (every label of "
                                                f"it is at ×0), so it stays in the print queue." if n == 1 else
                                                f"The label sets of {_join(empty_sets)} print nothing (every label "
                                                f"of them is at ×0), so they stay in the print queue.")).strip()
        body = {"success": success, "msg": msg, "file": filename,
                "count": more.pop('count', 0), "written": written,
                "gone": [{"id": rid, "why": why} for rids, why in gone for rid in rids],
                "unread": [{"id": rid, "why": why} for rids, why in unread for rid in rids],
                "files": files}
        if from_queue:
            body["not_queued"] = [rid for key in not_queued for rid in sent_as[key]]
            body["in_print_job"] = [rid for key in in_print_job for rid in sent_as[key]]
        body.update(more)
        return jsonify(body)

    # Group 70b.6: a label queued for several copies is written that many times, so
    # P-touch prints that many (each copy its row; a place's slot rows with it). An older
    # page's send writes one of each, as it always did.
    copies = {}
    if from_queue:
        queued = _queued_now(mode)
        copies = _queued_copies(mode)
        not_queued.extend(key for key in order if key not in queued)
        order = [key for key in order if key in queued]
        qkeys = {key: f"{_queue_type(mode)}:{key[1]}" for key in order if key[0] != 'bad'}
        try:
            mine, theirs = label_jobs.reserve_for_send(list(qkeys.values()))
        except label_jobs.Refused as e:
            return _answer(False, e.words)
        if reserved is not None:
            reserved.extend(mine)
        theirs = set(theirs)
        in_print_job.extend(key for key in order if qkeys.get(key) in theirs)
        for key in in_print_job:
            info = label_jobs.printing_info(qkeys[key])
            held_how[key] = ('ask' if info.get('state') == 'unsure'
                             else 'copy' if info.get('follows') else 'whole')
        order = [key for key in order if qkeys.get(key) not in theirs]
        if not order:
            return _answer(True, "")

    try:
        items_to_print = []
        slots_to_print = []
        written_ids = []

        # --- 2. DEFINE HEADERS ---
        if mode == 'spool':
            core_headers = ['ID', 'Brand', 'Color', 'Type', 'Hex', 'Red', 'Green', 'Blue', 'Weight', 'QR_Code']
        elif mode == 'location':
            # [ALEX FIX] Added 'Slot' to headers
            core_headers = ['LocationID', 'Name', 'Cleaned_Name', 'QR_Code']
        else:
            core_headers = ['ID', 'Brand', 'Color', 'Type', 'Hex', 'Red', 'Green', 'Blue', 'Temp_Nozzle', 'Temp_Bed', 'Density', 'QR_Code']

        # --- 3. PRE-LOAD DATA (Optimization) ---
        loc_lookup = {}
        if mode == 'location':
            # Group 70.1: a locations file FCC couldn't read writes no location labels
            # (they stay queued), never labels named by their ids as if it held no rows
            # (67.6's rule). Read with load_locations_list itself, not
            # load_locations_checked, whose usable_rows would drop a row keyed
            # 'locationid' (28.A8 below matches the key in any case).
            locations_db.forget_read_failure()
            try:
                loc_list = locations_db.load_locations_list()
                why_unread = "the locations file couldn't be read" if locations_db.last_read_failed() else None
            except Exception as e:
                loc_list, why_unread = [], "the locations file couldn't be read"
                state.logger.error(f"Label CSV: couldn't read locations.json: {e}")
            if why_unread:
                unread.append(([rid for key in order for rid in sent_as[key]], why_unread))
                msg = ("Couldn't read the locations file, so no location labels were written. "
                       "They stay in the queue: send again in a moment.")
                state.add_log_entry(f"⚠️ Label CSV ({state.esc(filename)}): {state.esc(msg)}", "WARNING", "ffaa00")
                return _answer(False, msg)
            # 28.A8 — case-insensitive LocationID key access. One row stored with
            # a differently-cased key (e.g. 'locationid') must NOT KeyError and
            # fail the whole batch — matches the tolerant 'Max Spools' matching
            # below.
            for row in loc_list:
                if not isinstance(row, dict):
                    continue
                rid = None
                for k, v in row.items():
                    if str(k).strip().lower() == 'locationid':
                        rid = str(v)
                        break
                if rid is not None:
                    loc_lookup[rid] = row

        # --- 4. BUILD ROWS ---
        set_tree = None     # (label_sets.Tree, its setting), once a queued set needs it
        for key in order:
            kind, item_id = key
            raw_ids = sent_as[key]

            if kind == 'bad':
                gone.append((raw_ids, f"it isn't a {_KIND_ENTITY.get(mode, 'filament')} number"))
                continue

            row_data = {}

            # === SPOOL MODE ===
            if mode == 'spool':
                raw_data, answered = spoolman_api.get_spool_answer(item_id)
                if not spoolman_api.is_record_of(raw_data, item_id):
                    if answered and isinstance(raw_data, dict):
                        gone.append((raw_ids, "it is no longer in Spoolman"))
                        continue
                    unread.append((raw_ids, "it didn't answer" if not answered else "it answered with an error"))
                    break
                try:
                    row_data = spool_label_row(raw_data, item_id)
                except Exception as e:
                    state.logger.error(f"Label CSV: couldn't make spool {item_id}'s label row: {e}")
                    unread.append((raw_ids, "its record couldn't be made into a label"))
                    break

            # === LOCATION MODE (HYBRID LOOKUP) ===
            elif mode == 'location':
                entry = print_queue_store.location(f"location:{item_id}") if from_queue else None
                if entry is not None and label_sets.mode_of(entry):
                    # Group 70c: a location queued as a set writes each of its labels at its
                    # count (its own label, its slots', the locations in it and theirs), as a
                    # print job prints them.
                    if set_tree is None:
                        set_tree = (label_sets.Tree(loc_list), label_sets.setting(cfg))
                    printing = label_sets.parts(entry, *set_tree)
                    if not printing:
                        if label_sets.place_gone(entry, set_tree[0]):
                            # Its place left the locations file: it leaves the queue, as a label
                            # whose record is gone does (the review: said as at ×0, for good).
                            gone.append((raw_ids, GONE_PLACE))
                        else:
                            empty_sets.append(str(item_id))
                        continue
                    for m, n in printing:
                        m_loc = loc_lookup.get(str(m["id"]))
                        m_row, m_slots = location_label_rows(str(m["id"]), location_label_name(m["id"], m_loc), m_loc)
                        if m["kind"] == "location":
                            items_to_print.extend([m_row] * n)
                        elif isinstance(m.get("slot"), int) and 1 <= m["slot"] <= len(m_slots):
                            slots_to_print.extend([m_slots[m["slot"] - 1]] * n)
                    written_ids.extend(raw_ids)
                    continue
                # 1. Try Local CSV, 2. Spoolman's location of that id, 3. the id itself
                loc_data = loc_lookup.get(str(item_id))
                name = location_label_name(item_id, loc_data)
                location_id = raw_ids[0]
                row_data, slot_rows = location_label_rows(location_id, name, loc_data)
                n = copies.get(key, 1)
                slots_to_print.extend(slot_rows * n)

                items_to_print.extend([row_data] * n)
                written_ids.extend(raw_ids)
                continue

            # === FILAMENT MODE ===
            else:
                raw_data, answered = spoolman_api.get_filament_answer(item_id)
                if not spoolman_api.is_record_of(raw_data, item_id):
                    if answered and isinstance(raw_data, dict):
                        gone.append((raw_ids, "it is no longer in Spoolman"))
                        continue
                    unread.append((raw_ids, "it didn't answer" if not answered else "it answered with an error"))
                    break
                try:
                    row_data = filament_label_row(raw_data, item_id)
                except Exception as e:
                    state.logger.error(f"Label CSV: couldn't make filament {item_id}'s label row: {e}")
                    unread.append((raw_ids, "its record couldn't be made into a label"))
                    break

            # Append Spool/Filament rows, one per copy
            items_to_print.extend([row_data] * copies.get(key, 1))
            written_ids.extend(raw_ids)

        gone_words = _gone_words(mode, gone)
        if gone_words:
            state.add_log_entry(f"🏷️ Label CSV ({state.esc(filename)}): {state.esc(gone_words)}", "WARNING", "ffaa00")

        if unread:
            (raw_ids, how), = unread
            what = raw_ids[0] if mode == 'location' else _label_number(raw_ids[0])
            if how == "its record couldn't be made into a label":
                msg = (f"Couldn't make {_KIND_ENTITY.get(mode, 'filament')} #{what}'s label from its record, so no "
                       f"{noun} labels were written. They stay in the queue: take #{what} off the queue "
                       f"to send the rest.")
            else:
                msg = (f"Couldn't read {_KIND_ENTITY.get(mode, 'filament')} #{what} from Spoolman ({how}), so no "
                       f"{noun} labels were written. They stay in the queue: send again in a moment, or take "
                       f"#{what} off the queue to send the rest.")
            state.add_log_entry(f"⚠️ Label CSV ({state.esc(filename)}): {state.esc(msg)}", "WARNING", "ffaa00")
            if gone_words:
                msg += " " + gone_words
            return _answer(False, msg)

        if not items_to_print and not slots_to_print:
            if empty_sets and not gone:
                return _answer(True, "No location labels were written.")
            # Every label of the send is gone: nothing is left to write, and they leave
            # the queue.
            return _answer(True, f"{gone_words} No {noun} labels were written.")

        # --- SMART HEADER LOGIC ---
        # `folder` is computed unconditionally (it used to only be set when
        # csv_path contained a separator), so the slots-CSV path below can't
        # NameError on a bare-filename csv_path. os.path.dirname("") -> "".
        folder = os.path.dirname(csv_path)
        file_exists = os.path.exists(csv_path)
        overwrite = bool(clear_old)
        # Group 70's review (r1-1): with Overwrite off, a file that holds nothing (one
        # emptied by hand) is written as a new one, its header first: rows added under
        # no header made P-touch read the first label as the field names.
        main_blank = (not overwrite) and file_exists and not _holds_text(csv_path)

        target_headers = []

        if not overwrite and file_exists and not main_blank:
            target_headers = _read_header(csv_path)

        if not target_headers:
            target_headers = list(core_headers)
            all_keys = set()
            for item in items_to_print: all_keys.update(item.keys())
            extra_headers = sorted([k for k in all_keys if k not in core_headers])
            target_headers.extend(extra_headers)

        slots_path = os.path.join(folder, "slots_to_print.csv")
        # Each file: (path, name, headers, rows, write its header, replace it).
        # A location send with only slot labels (Group 70c: a box's slot labels alone) writes no
        # row of the labels file, so a lock on that file no longer stops the slots file (the
        # review of the 70 series); with Overwrite it is emptied below, best effort, as the
        # slots file is.
        writes = []
        if items_to_print:
            writes.append((csv_path, filename, target_headers, items_to_print,
                           overwrite or not file_exists or main_blank, overwrite or main_blank))
        if slots_to_print:
            slots_exists = os.path.exists(slots_path)
            slots_blank = (not overwrite) and slots_exists and not _holds_text(slots_path)
            writes.append((slots_path, "slots_to_print.csv", _SLOT_HEADERS, slots_to_print,
                           overwrite or not slots_exists or slots_blank, overwrite or slots_blank))

        # Group 70.2: an append (Overwrite off) adds to files that are already there. A
        # file another program holds refuses it, and a send that had written the first
        # file left it holding the rows the resend adds again. So every existing file
        # the kind adds to is opened for appending, writing nothing, before any of them
        # is written. A file that isn't there yet isn't touched: opening it would make
        # it empty, and its header would then never be written. (Overwrite can't be
        # checked first: its temp file and os.replace fail only at the replace.) A file
        # that fails at its write all the same is undone below (_write_kind).
        if not overwrite:
            for path, name, _headers, _rows, _header, replace in writes:
                if os.path.exists(path) and not replace:
                    try:
                        with open(path, 'a', newline='', encoding='utf-8'):
                            pass
                    except PermissionError as e:
                        e.fcc_locked_name = name
                        e.fcc_failed_name = name
                        raise

        # Overwrite goes through an atomic temp+replace (never a torn file);
        # append adds in place. A held handle (P-touch / Excel) raises
        # PermissionError from either, surfaced in the handlers below. A kind's files
        # are written all or none (Group 70's review, r1-2): one that fails puts back
        # each written before it.
        for name in _write_kind(writes):
            files.append({"name": name, "written": True})

        # Group 70.2: with Overwrite on, "each file holds only this batch" (the Print
        # Queue's help): a location send none of whose places has slots used to leave
        # the last send's slot labels in slots_to_print.csv, ready to be printed again.
        # It is emptied to its header row. Only a file that is there, and best-effort:
        # a slots file another program holds is said, and the location labels were
        # written all the same.
        slots_note = ""
        if (mode == 'location' and overwrite and not slots_to_print
                and _holds_label_rows(slots_path)):
            try:
                _write_label_csv(slots_path, _SLOT_HEADERS, [], overwrite=True, write_header=True)
                files.append({"name": "slots_to_print.csv", "written": True, "emptied": True})
                slots_note = " slots_to_print.csv was emptied, as none of these places has slots."
            except (PermissionError, OSError) as e:
                state.logger.warning(f"Label CSV: couldn't empty slots_to_print.csv: {e}")
                files.append({"name": "slots_to_print.csv", "written": False, "emptied": False})
                slots_note = (" slots_to_print.csv is open in another program, so it still holds an "
                              "earlier send's slot labels.")

        main_note = ""
        if mode == 'location' and overwrite and not items_to_print and _holds_label_rows(csv_path):
            try:
                _write_label_csv(csv_path, target_headers, [], overwrite=True, write_header=True)
                files.append({"name": filename, "written": True, "emptied": True})
                main_note = f" {filename} was emptied, as this send has only slot labels."
            except (PermissionError, OSError) as e:
                state.logger.warning(f"Label CSV: couldn't empty {filename}: {e}")
                files.append({"name": filename, "written": False, "emptied": False})
                main_note = (f" {filename} is open in another program, so it still holds an earlier send's "
                             f"{noun} labels.")

        # 28.A12 — pluralize ('1 spool label', not '1 spool labels').
        n_items = len(items_to_print)
        wrote = 'Wrote' if overwrite else 'Added'
        if n_items or not slots_to_print:
            msg = (f"{wrote} {_count(n_items, noun + ' label')} to {filename}"
                   + (f", and {_count(len(slots_to_print), 'slot label')} to slots_to_print.csv" if slots_to_print
                      else ""))
        else:
            msg = f"{wrote} {_count(len(slots_to_print), 'slot label')} to slots_to_print.csv"
        msg += "." + main_note + slots_note + (" " + gone_words if gone_words else "")

        # Activity Log on success too (CLAUDE.md: every outcome logs) so the
        # user can confirm an export landed even if the toast was missed.
        action_word = "Overwritten" if clear_old else "Appended"
        try:
            _slots_note = f" + {len(slots_to_print)} slot label(s)" if slots_to_print else ""
            state.add_log_entry(
                f"🏷️ Label CSV ({state.esc(filename)}): {action_word.lower()} {len(items_to_print)} label(s){_slots_note}",
                "INFO", "0dcaf0")
        except Exception:
            pass

        return _answer(True, msg, count=n_items, written=written_ids)

    except PermissionError as e:
        # The CSV is held open by another process — almost always Brother
        # P-touch (its label template links the CSV as a database source), but
        # any program that opens it works too. Surface it loudly: it used to
        # fail with a short toast and no Activity Log line, so a blind-scanning
        # user never knew the export hadn't landed. Name the file actually held
        # open (the main labels CSV and slots_to_print.csv can lock independently).
        locked_name = getattr(e, "fcc_locked_name", None) or filename
        kept = list(getattr(e, "fcc_not_restored", None) or [])
        files.append({"name": locked_name, "written": False})
        files.extend({"name": n, "written": True} for n in kept)
        lock_msg = (f"{locked_name} is locked: P-touch or another program has it open, so no {noun} "
                    f"labels were written. Close it there, then send again.")
        if kept:
            lock_msg = (f"{locked_name} is locked: P-touch or another program has it open. "
                        + _kept_words(kept, noun, overwrite, locked_name))
        try:
            state.add_log_entry(f"❌ Label CSV export blocked: {state.esc(lock_msg)}", "ERROR", "ff4444")
        except Exception:
            pass
        gone_words = _gone_words(mode, gone)
        if gone_words:
            lock_msg += " " + gone_words
        return _answer(False, lock_msg, locked=True)
    except Exception as e:
        # Group 70's review (r1-3): the file that failed is named (a place's slots file
        # can fail after its labels file was written), never the labels file for both.
        failed_name = getattr(e, "fcc_failed_name", None) or filename
        kept = list(getattr(e, "fcc_not_restored", None) or [])
        files.append({"name": failed_name, "written": False})
        files.extend({"name": n, "written": True} for n in kept)
        state.logger.error(f"Batch CSV Error ({failed_name}): {e}")
        try:
            state.add_log_entry(f"❌ Label CSV export failed ({state.esc(failed_name)}): {state.esc(e)}", "ERROR", "ff4444")
        except Exception:
            pass
        msg = f"Couldn't write {failed_name}: {e}."
        if kept:
            msg += " " + _kept_words(kept, noun, overwrite, failed_name)
        else:
            msg += f" No {noun} labels were written, and they stay in the queue."
        return _answer(False, msg)

def _holds_label_rows(path):
    """True when the label CSV at `path` holds a row past its header, or can't be
    read to tell (Group 70.2: only a slots file with labels in it is emptied)."""
    if not os.path.exists(path):
        return False
    try:
        with open(path, 'r', newline='', encoding='utf-8') as f:
            reader = csv.reader(f)
            next(reader, None)
            return any(any(cell.strip() for cell in row) for row in reader)
    except Exception:
        return True


def _holds_text(path):
    """True when the file holds anything but blanks (a BOM, spaces and line ends are
    blanks), or can't be read to tell (Group 70's review, r1-1)."""
    try:
        with open(path, 'rb') as f:
            raw = f.read()
    except OSError:
        return True
    if raw.startswith(b'\xef\xbb\xbf'):
        raw = raw[3:]
    return bool(raw.strip())


def _read_header(path):
    """The label file's own header: its first row that isn't blank, read as Excel
    saves it too (Group 70's review, r1-1: a BOM before the first name made it
    "\\ufeffID", and every row added under it went out with its ID blank). [] when it
    can't be read."""
    try:
        with open(path, 'r', newline='', encoding='utf-8-sig') as f:
            for row in csv.reader(f):
                if any(cell.strip() for cell in row):
                    return row
    except Exception:
        pass
    return []


def _file_bytes(path):
    """The file's bytes before a write, to put back if a later file of the kind fails;
    None when it isn't there. A file another program holds raises PermissionError."""
    if not os.path.exists(path):
        return None
    with open(path, 'rb') as f:
        return f.read()


def _put_back(path, before):
    """Put a label file back as it was before this send (None: it wasn't there).
    False when it couldn't be."""
    try:
        if before is None:
            if os.path.exists(path):
                os.remove(path)
            return True
        folder = os.path.dirname(path) or "."
        fd, tmp = tempfile.mkstemp(prefix=".labels_", suffix=".csv.tmp", dir=folder)
        try:
            f = os.fdopen(fd, "wb")
        except BaseException:
            os.close(fd)
            raise
        try:
            with f:
                f.write(before)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except BaseException:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        return True
    except Exception as e:
        state.logger.warning(f"Label CSV: couldn't put {path} back as it was: {e}")
        return False


def _write_kind(writes):
    """Write one kind's files (its labels CSV, and for places with slots the slots
    file): all of them, or none (Group 70's review, r1-2). When one fails, each file
    written before it is put back as it was, so the kind stays queued with nothing of
    it in any file, and a resend adds nothing twice (a place's row went into
    labels_locations.csv, the slots file refused, and the resend added the row
    again). Answers the names written. Raises the failure, tagged with the file it was
    writing (`fcc_failed_name`; a PermissionError's `fcc_locked_name` too) and the
    files it couldn't put back (`fcc_not_restored`), which hold this send's rows."""
    done = []
    for path, name, headers, rows, header, replace in writes:
        try:
            before = _file_bytes(path)
            _write_label_csv(path, headers, rows, overwrite=replace, write_header=header)
        except Exception as e:
            try:
                e.fcc_failed_name = name
                if isinstance(e, PermissionError) and not getattr(e, "fcc_locked_name", None):
                    e.fcc_locked_name = name
                e.fcc_not_restored = [n for p, n, b in reversed(done) if not _put_back(p, b)]
            except AttributeError:
                pass
            raise
        done.append((path, name, before))
    return [n for _p, n, _b in done]


def _kept_words(kept, noun, overwrite, failed):
    """The words for a kind stopped part-way whose earlier files FCC couldn't put back:
    they hold this send's labels now."""
    one = len(kept) == 1
    names = _join(kept)
    words = (f"{names} {'was' if one else 'were'} written before {failed}, and FCC couldn't put "
             f"{'it' if one else 'them'} back as {'it was' if one else 'they were'}, so "
             f"{'it holds' if one else 'they hold'} these {noun} labels now. They stay in the queue: ")
    if overwrite:
        return words + "sending again writes the files again."
    return words + (f"take their rows out of {names} before sending again, or "
                    f"{'it' if one else 'they'} will hold them twice.")


# --- One send of a kind at a time, and FCC's queue (Group 70's review, r2-3) ---
_SEND_LOCKS = {kind: threading.Lock() for kind in ('spool', 'filament', 'location')}


def _queue_type(mode):
    """The queue's label type a send's mode writes (any other mode writes swatches)."""
    return mode if mode in ('spool', 'location') else 'filament'


def _send_lock(mode):
    """The lock of the kind a send writes: two sends of one kind take turns (a page
    that gave up waiting and its resend, or two windows), so the second finds what the
    first wrote off the queue already. Kinds write files of their own, and run side
    by side."""
    return _SEND_LOCKS[_queue_type(mode if isinstance(mode, str) else '')]


def _fold(mode, raw):
    """A label's id folded as the send folds it (57 and "57" are one label)."""
    if mode == 'location':
        return ('loc', str(raw))
    n = _label_number(raw)
    return ('id', n) if n is not None else ('bad', str(raw))


def _queued_copies(mode):
    """How many of each label of this kind FCC's print queue holds now (its copies,
    Group 70b.6), by the label folded."""
    kind = _queue_type(mode)
    items, _rev = print_queue_store.snapshot()
    return {_fold(mode, i.get('id')): print_queue_store.copies_of(i) for i in items
            if isinstance(i, dict) and (i.get('type') or 'spool') == kind}


def _queued_now(mode):
    """The labels of this kind in FCC's print queue now, folded."""
    kind = _queue_type(mode)
    items, _rev = print_queue_store.snapshot()
    return {_fold(mode, i.get('id')) for i in items
            if isinstance(i, dict) and (i.get('type') or 'spool') == kind}


def _take_off_queue(mode, done_keys):
    """Take the labels a send wrote, or found gone, off FCC's print queue, whatever
    form their ids are kept in. Never raises: the files are written."""
    if not done_keys:
        return
    kind = _queue_type(mode)
    try:
        print_queue_store.remove_if(lambda i: (i.get('type') or 'spool') == kind
                                    and _fold(mode, i.get('id')) in done_keys)
    except Exception as e:
        state.logger.warning(f"Label CSV: couldn't take the labels it wrote off the print queue: {e}")


def _left_words(mode, keys):
    """The sentence for labels that had left FCC's queue before this send."""
    entity = _KIND_ENTITY.get(mode, 'filament')
    names = [str(k[1]) if mode == 'location' else (f"#{k[1]}" if k[0] == 'id' else f"“{k[1]}”")
             for k in keys]
    if len(names) == 1:
        return (f"{entity.capitalize()} {names[0]}'s label had left the print queue already (another send "
                f"wrote it, or it was taken off), so it wasn't written again.")
    return (f"The labels of {entity}s {_join(names)} had left the print queue already (another send "
            f"wrote them, or they were taken off), so they weren't written again.")


# How a label a print job holds leaves the print queue, by how its job clears it (the
# review of Group 70b.7: every job was said to clear copy by copy): (one label, several).
_IN_JOB_HOW = {
    'copy': ("each copy leaves the print queue as that print job prints it, and any it doesn't print stay, "
             "to send once it has ended.",
             "each copy leaves the print queue as that print job prints it, and any it doesn't print stay, "
             "to send once it has ended."),
    'whole': ("it leaves the print queue once that print job says it printed.",
              "they leave the print queue once that print job says they printed."),
    'ask': ("it stays in the print queue until you say whether it printed, under Print jobs in the print queue "
            "window.",
            "they stay in the print queue until you say whether they printed, under Print jobs in the print "
            "queue window."),
}
# Where such a label is (one, several): a job FCC is unsure of may be with no printer (the
# check of the review of Group 70b.7).
_IN_JOB_WHERE = {
    'ask': ("is in a print job FCC is unsure of", "are in a print job FCC is unsure of"),
}
_IN_JOB_AT_PRINTER = ("is with a label printer now", "are with a label printer now")


def _in_job_words(mode, keys, how=None):
    """The sentences for labels a label job is printing now (the review of Group 70b): one
    for each way their jobs clear them (`how`: folded key -> 'copy' for a job printed one
    copy at a time, 'ask' for a job FCC is unsure of, else 'whole'; Group 70b.7)."""
    entity = _KIND_ENTITY.get(mode, 'filament')
    how = how or {}
    said = []
    for kind in ('copy', 'whole', 'ask'):
        mine = [k for k in keys if how.get(k, 'whole') == kind]
        if not mine:
            continue
        names = [str(k[1]) if mode == 'location' else f"#{k[1]}" for k in mine]
        one, many = _IN_JOB_HOW[kind]
        is_at, are_at = _IN_JOB_WHERE.get(kind, _IN_JOB_AT_PRINTER)
        if len(names) == 1:
            said.append(f"{entity.capitalize()} {names[0]}'s label {is_at}, so it wasn't written: {one}")
        else:
            said.append(f"The labels of {entity}s {_join(names)} {are_at}, so they weren't written: {many}")
    return " ".join(said)


# Group 70.1: the words a person reads for each kind of label.
_KIND_NOUN = {'spool': 'spool', 'filament': 'swatch', 'location': 'location'}
_KIND_ENTITY = {'spool': 'spool', 'filament': 'filament', 'location': 'location'}
_SLOT_HEADERS = ["LocationID", "Slot", "Name", "Cleaned_Name", "QR_Code"]


def _label_number(raw):
    """A spool's or filament's label id as Spoolman's number, or None for one that
    isn't a positive whole number (Group 70.1): 57, "57" and " 0057 " are 57; "abc",
    True, 0, -3 and 57.5 are none, and are never read."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw > 0 else None
    if isinstance(raw, float):
        return int(raw) if raw.is_integer() and raw > 0 else None
    text = str(raw).strip() if raw is not None else ''
    if re.fullmatch(r'[0-9]+', text):
        n = int(text)
        return n if n > 0 else None
    return None


def _count(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def _join(names):
    names = [str(x) for x in names]
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


GONE_PLACE = "its place left the locations file"   # a queued set's place gone (_gone_words)


def _gone_words(mode, gone):
    """The sentence(s) saying which labels left the queue unwritten, or ''."""
    entity = _KIND_ENTITY.get(mode, 'filament')
    missing = [_label_number(rids[0]) for rids, why in gone if why == "it is no longer in Spoolman"]
    places = [rids[0] for rids, why in gone if why == GONE_PLACE]
    bad = [rids[0] for rids, why in gone if why not in ("it is no longer in Spoolman", GONE_PLACE)]
    words = []
    if places:
        names = _join(places)
        words.append(f"{names} {'is' if len(places) == 1 else 'are'} no longer in your locations file, so "
                     f"{'its label set was' if len(places) == 1 else 'their label sets were'} taken off the queue.")
    if missing:
        names = _join(f"#{n}" for n in missing)
        if len(missing) == 1:
            words.append(f"{entity.capitalize()} {names} is no longer in Spoolman, so its label was taken off the queue.")
        else:
            words.append(f"{entity.capitalize()}s {names} are no longer in Spoolman, so their labels were taken off the queue.")
    if bad:
        names = _join(f"“{b}”" for b in bad)
        if len(bad) == 1:
            words.append(f"{names} isn't a {entity} number, so its label was taken off the queue.")
        else:
            words.append(f"{names} aren't {entity} numbers, so their labels were taken off the queue.")
    return " ".join(words)
