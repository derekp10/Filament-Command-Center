"""Print-queue + label-flag routes (L316 step 8).

Moved verbatim from app.py: /api/print_queue/pending (raw requests.get to
Spoolman with the inline URL-encoded extra filter — deliberately bypasses
spoolman_api; tests patch 'requests.get' directly), mark_printed and
set_flag (full-extra read-modify-write Spoolman surfaces; their behavioral
asymmetries — int-coercion, missing-id handling, HTTP-200 error bodies —
are pinned by tests/test_l316_charact_queue_flags.py, do not normalize),
and the Group 23.3 /api/filament/<fid>/flag_spool_labels bulk-flag endpoint
(deliberate PARTIAL extra write relying on _merge_extras_with_existing
sibling preservation).

Python 3.9 runtime (the container image) — keep syntax 3.9-safe.
"""
from flask import request, jsonify  # type: ignore
import html
import re
import requests  # type: ignore

import state  # type: ignore
import config_loader  # type: ignore
import spoolman_api  # type: ignore

from app_core import app

def _needs_label(item):
    """True when a spool's or filament's `needs_label_print` extra is set. Spoolman
    stores extras as JSON text ("true"); None (never set) and "false" (verified, e.g.
    by scanning its label) are not in the backlog."""
    v = ((item or {}).get('extra') or {}).get('needs_label_print')
    return str(v).strip().strip('"').lower() == 'true'


def backlog_count(spools, spools_error=None, filaments_read=None):
    """The 🏷️ Backlog button's count for the dashboard heartbeat (Group 52.1a).
    `spools` is the heartbeat's own non-archived spool list (the records
    /api/print_queue/pending reads), or None when that read failed. Reads the
    filament list once and counts the records whose `needs_label_print` is set,
    with the same `_needs_label` test the backlog list uses (works on raw and
    parsed extras alike: "true" or True). `filaments_read` (Group 57.2): the
    tick's shared spoolman_api.FilamentListRead, which the low_stock section
    counts from too; without one it reads the list itself.

    Answers {'read_ok': True, 'count', 'spools', 'filaments'}, or
    {'read_ok': False, 'read_error'} when either list couldn't be read, so the
    page keeps the count it shows instead of a false number."""
    if spools is None:
        return {'read_ok': False, 'read_error': f"couldn't read Spoolman's spools ({spools_error})"}
    if filaments_read is not None:
        filaments, err = filaments_read.get(), filaments_read.error
    else:
        filaments, err = spoolman_api.read_filament_list()
    if filaments is None:
        return {'read_ok': False, 'read_error': f"couldn't read Spoolman's filaments ({err})"}
    n_spools = sum(1 for s in spools if isinstance(s, dict) and _needs_label(s))
    n_filaments = sum(1 for f in filaments if isinstance(f, dict) and _needs_label(f))
    return {'read_ok': True, 'count': n_spools + n_filaments,
            'spools': n_spools, 'filaments': n_filaments}


@app.route('/api/print_queue/pending', methods=['GET'])
def api_print_queue_pending():
    filter_type = request.args.get('filter', 'all')
    sort_type = request.args.get('sort', 'created_newest')
    
    sm_url, _ = config_loader.get_api_urls()
    items = []
    
    try:
        # Spoolman's list endpoints IGNORE an `extra=` query filter (they return every
        # record: 2026-10-19, dev's backlog listed 414 items, 53 of which needed a
        # label, so a scanned label never left it). Filter here instead.
        # Group 52.1a: a list that couldn't be read is an error, not a shorter
        # backlog. It used to be skipped silently, so a blip on the spool read
        # answered the filaments alone, and the open backlog showed that as the
        # whole list (and its count on the 🏷️ button).
        # Fetch Spools
        if filter_type in ['all', 'spool']:
            r_spools = requests.get(f"{sm_url}/api/v1/spool", timeout=2)
            if not r_spools.ok:
                return jsonify({"success": False,
                                "msg": f"Spoolman didn't answer the spool list (HTTP {r_spools.status_code})"})
            for s in r_spools.json():
                if not _needs_label(s):
                    continue
                s['type'] = 'spool'
                if 'vendor' in s.get('filament', {}): s['brand'] = s['filament']['vendor'].get('name', 'Unknown')
                items.append(s)

        # Fetch Filaments
        if filter_type in ['all', 'filament']:
            r_fils = requests.get(f"{sm_url}/api/v1/filament", timeout=2)
            if not r_fils.ok:
                return jsonify({"success": False,
                                "msg": f"Spoolman didn't answer the filament list (HTTP {r_fils.status_code})"})
            for f in r_fils.json():
                if not _needs_label(f):
                    continue
                f['type'] = 'filament'
                if 'vendor' in f: f['brand'] = f['vendor'].get('name', 'Unknown')
                items.append(f)
        
        # Sorting
        if sort_type == 'created_newest':
            items.sort(key=lambda x: x.get('registered', ''), reverse=True)
        elif sort_type == 'created_oldest':
            items.sort(key=lambda x: x.get('registered', ''))
        elif sort_type == 'id_desc':
            items.sort(key=lambda x: x.get('id', 0), reverse=True)
        elif sort_type == 'id_asc':
            items.sort(key=lambda x: x.get('id', 0))
        elif sort_type == 'brand_asc':
            items.sort(key=lambda x: (x.get('brand', '').lower(), x.get('id', 0)))
            
        return jsonify({"success": True, "items": items})
    except Exception as e:
        state.logger.error(f"Error fetching pending print queue: {e}")
        return jsonify({"success": False, "msg": str(e)})

def _queue_item(kind, item_id):
    """Group 67.1: the record a label-status write starts from, as (record, None), or
    (None, words): Spoolman's 404 is "There is no spool #57 in Spoolman."; a read
    that reached no record (a 5xx, an auth proxy's 401, a body FCC can't read, no
    answer) changes nothing and says so. hub.log has the read helper's own line."""
    spoolman_api.forget_read_outcomes()
    read = spoolman_api.get_spool if kind == 'spool' else spoolman_api.get_filament
    rec = read(item_id)
    if rec:
        return rec, None
    if spoolman_api.couldnt_read(kind, item_id):
        return None, (f"Couldn't read {kind} #{item_id} from Spoolman, so nothing was changed. "
                      "Try again in a moment.")
    return None, f"There is no {kind} #{item_id} in Spoolman."


@app.route('/api/print_queue/mark_printed', methods=['POST'])
def api_print_queue_mark_printed():
    # 28.C6 — parse leniently so malformed JSON / wrong content-type return this
    # endpoint's JSON {success:false,msg} contract instead of a framework
    # 400/415 (the api_quickswap idiom).
    data = request.get_json(silent=True) or {}
    item_id = data.get('id')
    item_type = data.get('type')

    # 28.C7 — id=0 is a real (if out-of-range) id, not "missing"; only None /
    # '' / absent count as missing (Spoolman ids start at 1, so 0 will simply
    # fail the lookup below).
    if item_id in (None, '') or not item_type:
        return jsonify({"success": False, "msg": "Missing ID or Type"})
        
    # Strictly reject legacy IDs (they usually start with strings or have weird formats). Make sure it's int convertible.
    # 27.3 — also catch TypeError: a JSON-array/object id (e.g. [123]) raises
    # TypeError from int(), which a ValueError-only guard let escape as an
    # unhandled 500. Non-scalar ids now return the same JSON error contract.
    try:
        item_id = int(item_id)
    except (ValueError, TypeError):
        return jsonify({"success": False, "msg": "Legacy IDs cannot be manually marked printed. Please scan."})
        
    try:
        # Group 67.1: a read that gives no record says which it was, and a refused
        # write is said in words (refusal_words); hub.log keeps Spoolman's full text.
        if item_type == 'spool':
            spool_data, why = _queue_item('spool', item_id)
            if spool_data is None:
                return jsonify({"success": False, "msg": why})
            extra = spool_data.get('extra', {})
            extra['needs_label_print'] = False
            res = spoolman_api.update_spool(item_id, {'extra': extra})
            if res:
                return jsonify({"success": True})
            err = spoolman_api.LAST_SPOOLMAN_ERROR or "Spoolman rejected the update"
            state.logger.error(f"mark_printed: spool {item_id} update failed: {err}")
            return jsonify({"success": False, "msg": spoolman_api.refusal_words(err)})
        elif item_type == 'filament':
            fil_data, why = _queue_item('filament', item_id)
            if fil_data is None:
                return jsonify({"success": False, "msg": why})
            extra = fil_data.get('extra', {})
            extra['needs_label_print'] = False
            res = spoolman_api.update_filament(item_id, {'extra': extra})
            if res:
                return jsonify({"success": True})
            err = spoolman_api.LAST_SPOOLMAN_ERROR or "Spoolman rejected the update"
            state.logger.error(f"mark_printed: filament {item_id} update failed: {err}")
            return jsonify({"success": False, "msg": spoolman_api.refusal_words(err)})

        return jsonify({"success": False, "msg": "Item not found or update failed"})
    except Exception as e:
        state.logger.error(f"Error marking {item_type} #{item_id} printed: {e}")
        return jsonify({"success": False, "msg": str(e)})

@app.route('/api/print_queue/set_flag', methods=['POST'])
def api_print_queue_set_flag():
    # 28.C3–C7 — harmonized with mark_printed (they are mirror endpoints):
    #   C6 lenient parse (JSON error contract, not framework 400/415),
    #   C3 missing-id/type guard, C7 id=0 is a real id (not "missing"),
    #   C4 int-coerce + reject legacy ids, C5 every fall-through carries a msg.
    data = request.get_json(silent=True) or {}
    item_id = data.get('id')
    item_type = data.get('type')
    # Group 69.6a: the Activity Log's 🏷️ Flag it again (after a label read cleared a
    # flag) asks for words and a log line; a queue add (window.addToQueue) doesn't.
    say = data.get('say') is True
    # The check of Group 69's review fixes, L7: Flag again names its record by its
    # `registered` time too, as Spoolman gives a deleted highest id to the next record
    # made. A page that sends none (a queue add, an older page) is unchecked.
    asked_registered = data.get('registered') if isinstance(data.get('registered'), str) else None

    if item_id in (None, '') or not item_type:
        return jsonify({"success": False, "msg": "Missing ID or Type"})

    try:
        item_id = int(item_id)
    except (ValueError, TypeError):
        return jsonify({"success": False, "msg": "Legacy IDs cannot be flagged. Please scan."})

    def _flagged_again(noun, archived=False):
        if not say:
            return jsonify({"success": True})
        if archived:
            # Group 69's review (C3): the Backlog lists spools in stock only.
            msg = (f"{noun} #{item_id} needs a new label again, but it is archived, so the 🏷️ Label Backlog "
                   f"doesn't list it: it shows there once the spool is back in stock.")
        else:
            msg = f"{noun} #{item_id} needs a new label again, so it is back in the 🏷️ Label Backlog."
        state.add_log_entry(f"🏷️ {msg}", "INFO", "00ccff")
        return jsonify({"success": True, "msg": msg})

    def _flagged_already(noun, archived=False):
        """Group 70.4 (f): a label whose flag is up already writes nothing (the audit's
        rule, logic._audit_mark_label): a queue add re-wrote every Backlog row's flag,
        a read and a write each. A Flag again says so in words, with no log line."""
        if not say:
            return jsonify({"success": True, "already": True})
        if archived:
            msg = (f"{noun} #{item_id} is flagged for a new label already, but it is archived, so the "
                   f"🏷️ Label Backlog doesn't list it: it shows there once the spool is back in stock.")
        else:
            msg = f"{noun} #{item_id} is flagged for a new label already, so it is in the 🏷️ Label Backlog."
        return jsonify({"success": True, "already": True, "msg": msg})

    def _newer_record(noun, kind, rec):
        """A Flag again whose line named an older record of this number: nothing is
        written (L7). None when the times agree, or either side has none."""
        have = rec.get('registered') if isinstance(rec, dict) else None
        if not (asked_registered and asked_registered.strip()) or not isinstance(have, str) or not have.strip():
            return None
        if have.strip() == asked_registered.strip():
            return None
        state.logger.info(f"set_flag: {kind} {item_id} is registered {have}, not {asked_registered}: nothing flagged")
        return jsonify({"success": False, "newer": True,
                        "msg": (f"{noun} #{item_id} is a newer {kind} now: the one that line named is no longer "
                                f"in Spoolman, so nothing was flagged.")})

    def _unsure(noun, kind, err, read_back):
        """A flag write whose answer was lost (Group 69's review, C6): read it back. Landed
        is a success; one FCC can't read back is said as such, never "Couldn't flag" (a
        second press changes nothing if it landed). None: it wrote nothing. `err` is
        LAST_SPOOLMAN_ERROR as the write left it: with none at all, FCC can't tell either,
        and no reason is made up for it."""
        if not spoolman_api.write_may_have_landed(err):
            return None
        rec, _answered = read_back()
        if isinstance(rec, dict) and rec.get('id') is not None:
            if spoolman_api.label_flag(rec.get('extra')) is True:
                state.logger.warning(f"set_flag: {kind} {item_id}'s write landed, though its answer was lost: "
                                     f"{err or 'no error text'}")
                return _flagged_again(noun, archived=bool(rec.get('archived')))
            return None
        state.logger.warning(f"set_flag: FCC couldn't tell whether {kind} {item_id}'s write landed: "
                             f"{err or 'no error text'}")
        why = f" ({spoolman_api.refusal_words(err).rstrip('.')})" if err else ""
        if say:
            msg = (f"FCC couldn't tell whether {noun} #{item_id} was flagged for a new label again{why}. "
                   f"Press it again: if it was flagged, that changes nothing.")
        else:
            # A queue add (window.addToQueue) has queued its label already, so a second
            # press of 🖨️ sends nothing (the check of the review's fixes, L1).
            what = f"#{item_id}" if kind == 'spool' else f"filament #{item_id}"
            msg = (f"FCC couldn't tell whether {noun} #{item_id} was flagged for a new label{why}. "
                   f"Its label is in the print queue: if {what} isn't in the 🏷️ Label Backlog in a moment, "
                   f"take its label out of the queue and add it again.")
        return jsonify({"success": False, "unsure": True, "msg": msg})

    try:
        # Group 67.1: as mark_printed (its mirror).
        if item_type == 'spool':
            sd, why = _queue_item('spool', item_id)
            if sd is None:
                return jsonify({"success": False, "msg": why})
            newer = _newer_record("Spool", "spool", sd)
            if newer is not None:
                return newer
            if spoolman_api.label_flag(sd.get('extra')) is True:
                return _flagged_already("Spool", archived=bool(sd.get('archived')))
            ex = sd.get('extra', {})
            ex['needs_label_print'] = True
            if spoolman_api.update_spool(item_id, {'extra': ex}):
                return _flagged_again("Spool", archived=bool(sd.get('archived')))
            raw_err = spoolman_api.LAST_SPOOLMAN_ERROR
            err = raw_err or "Spoolman rejected the update"
            state.logger.error(f"set_flag: spool {item_id} update failed: {err}")
            said = _unsure("Spool", "spool", raw_err, lambda: spoolman_api.get_spool_answer(item_id))
            if said is not None:
                return said
            return jsonify({"success": False, "msg": spoolman_api.refusal_words(err)})
        elif item_type == 'filament':
            fd, why = _queue_item('filament', item_id)
            if fd is None:
                return jsonify({"success": False, "msg": why})
            newer = _newer_record("Filament", "filament", fd)
            if newer is not None:
                return newer
            if spoolman_api.label_flag(fd.get('extra')) is True:
                return _flagged_already("Filament")
            ex = fd.get('extra', {})
            ex['needs_label_print'] = True
            if spoolman_api.update_filament(item_id, {'extra': ex}):
                return _flagged_again("Filament")
            raw_err = spoolman_api.LAST_SPOOLMAN_ERROR
            err = raw_err or "Spoolman rejected the update"
            state.logger.error(f"set_flag: filament {item_id} update failed: {err}")
            said = _unsure("Filament", "filament", raw_err, lambda: spoolman_api.get_filament_answer(item_id))
            if said is not None:
                return said
            return jsonify({"success": False, "msg": spoolman_api.refusal_words(err)})
        return jsonify({"success": False, "msg": f"Unknown type: {item_type}"})
    except Exception as e:
        state.logger.error(f"Error setting needs_label_print: {e}")
        return jsonify({"success": False, "msg": str(e)})

# Group 70.4 (f): the most labels one bulk add may flag in one request.
_SET_FLAGS_MAX = 500


def _flag_id(raw):
    """A label's id as the bulk flag takes it: a whole number, or ASCII digits; None for
    anything else (a bool, a legacy id, a fraction). Only 0-9 (the review of Group 70,
    r1-5): str.isdigit() took '²', which int() then refused, an HTML 500, and read
    '٥٧' as spool 57."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw >= 0 else None
    if isinstance(raw, float):
        return int(raw) if raw.is_integer() and raw >= 0 else None
    if isinstance(raw, str) and re.fullmatch(r'[0-9]+', raw.strip()):
        return int(raw.strip())
    return None


def _flag_write(kind, num):
    """One label's flag raised for the bulk route (Group 70.4 f): (True, None) once it
    landed, else (False, {msg, unsure?}). The flag alone, as
    /api/filament/<fid>/flag_spool_labels writes it: update_spool and update_filament
    merge it into the record's extras. A write whose answer was lost is read back
    (set_flag's rule, Group 69's review, C6): landed counts; one FCC can't settle is
    said as such, never as a refusal."""
    noun = "Spool" if kind == 'spool' else "Filament"
    if kind == 'spool':
        ok = spoolman_api.update_spool(num, {'extra': {'needs_label_print': True}})
    else:
        ok = spoolman_api.update_filament(num, {'extra': {'needs_label_print': True}})
    if ok:
        return True, None
    err = spoolman_api.LAST_SPOOLMAN_ERROR
    state.logger.error(f"set_flags: {kind} {num} update failed: {err or 'no error text'}")
    if spoolman_api.write_may_have_landed(err):
        if kind == 'spool':
            rec, _answered = spoolman_api.get_spool_answer(num)
        else:
            rec, _answered = spoolman_api.get_filament_answer(num)
        if spoolman_api.is_record_of(rec, num) and spoolman_api.label_flag(rec.get('extra')) is True:
            state.logger.warning(f"set_flags: {kind} {num}'s write landed, though its answer was lost")
            return True, None
        why = f" ({spoolman_api.refusal_words(err).rstrip('.')})" if err else ""
        return False, {"msg": f"FCC couldn't tell whether {noun.lower()} #{num} was flagged for a new label{why}.",
                       "unsure": True}
    words = spoolman_api.refusal_words(err or "Spoolman rejected the update").rstrip('.')
    return False, {"msg": f"{noun} #{num} wasn't flagged for a new label: {words}."}


@app.route('/api/print_queue/set_flags', methods=['POST'])
def api_print_queue_set_flags():
    """Group 70.4 (f): flag several labels as needing a new label in ONE request, for
    the doors that queue many at once (the Backlog's Queue Selected, the filament
    window's Queue All, Find Multi-Spool's add, the wizard's Queue all:
    window.addManyToQueue). Each label was a /api/print_queue/set_flag of its own, a
    read and a write each (about three Spoolman requests a label), and the Backlog's
    rows are flagged already. Here the spools are read in one list read (archived ones
    included; a spool it doesn't list is read on its own, as each filament is), a label
    flagged already writes nothing (set_flag's rule), and each other is written by
    _flag_write.

    Body {items: [{id, type}]}: spool or filament ids, at most 500. Answers {success,
    flagged, already, failed: [{id, type, msg, unsure?}]}: success when nothing
    failed; else `msg`, what wasn't flagged in words (three at most, then a count),
    and one WARNING Activity Log line naming each (a single add writes none: its toast
    is its only trace). A malformed body is a 400, nothing read."""
    data = request.get_json(silent=True)
    items = data.get('items') if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        return jsonify({"success": False, "msg": "Nothing to flag: send {items: [{id, type}]}."}), 400
    if len(items) > _SET_FLAGS_MAX:
        return jsonify({"success": False,
                        "msg": f"Too many labels at once: flag at most {_SET_FLAGS_MAX} in one request."}), 400
    wanted = []
    for it in items:
        kind = it.get('type') if isinstance(it, dict) else None
        num = _flag_id(it.get('id')) if isinstance(it, dict) else None
        if kind not in ('spool', 'filament') or num is None:
            return jsonify({"success": False,
                            "msg": "Each label needs a spool or filament id and its type, so nothing was flagged."}), 400
        if (kind, num) not in wanted:
            wanted.append((kind, num))

    listed = {}
    if any(kind == 'spool' for kind, _num in wanted):
        spools, why = spoolman_api.read_spool_list(allow_archived=True)
        if spools is None:
            state.logger.warning(f"set_flags: couldn't read the spool list, so each spool is read on its own: {why}")
        else:
            for rec in spools:
                rid = rec.get('id') if isinstance(rec, dict) else None
                if isinstance(rid, int) and not isinstance(rid, bool):
                    listed[rid] = rec

    flagged, already, failed = [], [], []
    for kind, num in wanted:
        rec = listed.get(num) if kind == 'spool' else None
        if rec is None:
            rec, why = _queue_item(kind, num)
            if rec is None:
                failed.append({"id": num, "type": kind, "msg": why})
                continue
        if spoolman_api.label_flag(rec.get('extra')) is True:
            already.append({"id": num, "type": kind})
            continue
        landed, said = _flag_write(kind, num)
        if landed:
            flagged.append({"id": num, "type": kind})
        else:
            failed.append(dict({"id": num, "type": kind}, **said))

    answer = {"success": not failed, "flagged": flagged, "already": already, "failed": failed}
    if failed:
        tail = " Their labels are in the print queue all the same."
        shown = " ".join(f["msg"] for f in failed[:3])
        more = len(failed) - 3
        if more > 0:
            shown += (f" And {more} more label{'s' if more != 1 else ''} weren't flagged: "
                      f"the Activity Log names each.")
        answer["msg"] = shown + tail
        state.add_log_entry(
            "🏷️ " + state.esc(" ".join(f["msg"] for f in failed) + tail), "WARNING", "ffaa00")
    return jsonify(answer)


@app.route('/api/filament/<fid>/flag_spool_labels', methods=['POST'])
def api_flag_spool_labels(fid):
    """23.3 follow-up — a filament edit changed a SPOOL-label-visible field
    (Brand / Type / Color-name), so the printed labels on that filament's
    physical spools are now stale. Light touch (no prompt, per Derek): raise
    needs_label_print on the filament's UNARCHIVED spools so the 🏷️ Backlog lists
    them as needing a reprint (the spool window shows no label status; only the
    filament window has a badge). Hex/RGB are NOT printed on the spool label, so
    the caller only invokes this for non-hex changes. Best-effort + per-spool
    error surfacing."""
    try:
        try:
            fid_int = int(fid)
        except (TypeError, ValueError):
            return jsonify({"success": False, "msg": "Invalid filament id"})
        # Group 67.2: a list FCC couldn't read is no "no spools": read as one, this
        # flagged nothing and answered success, and the reprint reminders were lost
        # unseen. The page shows the words (7 s), and the Activity Log keeps them.
        spools, why = spoolman_api.read_filament_spools(fid_int)
        if why:
            msg = (f"Filament #{fid_int} was saved, but FCC couldn't list its spools to mark their "
                   f"labels for a reprint: {why['words']}")
            state.add_log_entry(f"⚠️ {html.escape(msg, quote=False)}", "WARNING", "ffaa00")
            return jsonify({"success": False, "msg": msg, "flagged": [], "errors": []})
        flagged, errors = [], []
        for s in spools:
            if s.get('archived'):
                continue
            sid = s.get('id')
            # Partial extra — _merge_extras_with_existing preserves siblings.
            if spoolman_api.update_spool(sid, {'extra': {'needs_label_print': True}}):
                flagged.append(sid)
            else:
                err = spoolman_api.LAST_SPOOLMAN_ERROR or 'unknown'
                # The review of Group 67 (A5): in words (refusal_words, no Spoolman
                # address), and whether the mark may have landed all the same (its answer
                # was lost): the page said "Spoolman refused the change" of every one.
                words = str(spoolman_api.refusal_words(err) if spoolman_api.LAST_SPOOLMAN_ERROR
                            else "Spoolman gave no reason.").strip()
                errors.append({'id': sid, 'error': err,
                               'words': words if words.endswith(('.', '!', '?')) else words + '.',
                               'may_have_saved': bool(spoolman_api.LAST_SPOOLMAN_ERROR)
                               and spoolman_api.write_may_have_landed(err)})
                state.logger.warning(f"flag_spool_labels: spool {sid} update failed: {err}")
        if flagged:
            state.add_log_entry(
                f"🏷️ Flagged {len(flagged)} spool label(s) of filament #{fid_int} as out-of-date after a label-field edit",
                "INFO", "ffaa00",
            )
        return jsonify({"success": True, "flagged": flagged, "errors": errors})
    except Exception as e:
        state.logger.error(f"flag_spool_labels error for filament {fid}: {e}")
        return jsonify({"success": False, "msg": str(e)})

