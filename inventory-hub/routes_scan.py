"""Scan pipeline + Prusament cluster routes (L316 step 6).

Moved verbatim from app.py: the /api/identify_scan dispatcher (every barcode
flows through it — spool/filament label-confirm, location, assignment,
CMD:AUDIT activation + active-session delegation, Prusament URLs),
/api/buffer/clear, /api/manage_contents, /api/update_filament + the shared
`_format_filament_edit_log` formatter, and the Prusament scan cluster
(_pm_norm/_pm_num/_pm_first_pos, _PM_TEMP_LABELS/_PM_WEIGHT_TOL,
_compute_prusament_spool_weight_diff, _handle_prusament_url_scan) together
with /api/spool/prusament_apply_weights — the L200 confirm-apply endpoint
that forward-references the _pm_* helpers by design.

Preserved semantics (do not 'fix' in a move — see the carve plan):
- state.GLOBAL_BUFFER is READ via getattr and REASSIGNED as an attribute of
  the state module (never from-imported) — the frontend buffer replica
  depends on the reassignment being visible module-wide.
- spoolman_api.LAST_SPOOLMAN_ERROR reads stay adjacent to the failing write.
- Both label-confirm branches mutate the fetched extra dict and send the
  FULL dict back, relying on update_spool/update_filament's read-merge-write
  sibling preservation.
- logic._active_print_info_for_location is a deliberate private-name
  cross-module call (formalizing it is a follow-up, not part of the move).

Python 3.9 runtime (the container image) — keep syntax 3.9-safe.
"""
from flask import request, jsonify  # type: ignore
import datetime
import decimal
import html
import re
import threading
import time

import state  # type: ignore
import config_loader  # type: ignore
import locations_db  # type: ignore
import spoolman_api  # type: ignore
import logic  # type: ignore
import external_parsers  # type: ignore
import weigh_stamps  # type: ignore
import labels_csv  # type: ignore  # Group 69.6a: what a label says (label_words)

from app_core import app

@app.route('/api/spool/prusament_apply_weights', methods=['POST'])
def api_prusament_apply_weights():
    """L200 confirm-apply for a Prusament-scan spool-weight correction.

    Re-validates against the LIVE spool (the screen's figures can be minutes old, and a
    print's charge can land in between) so a correction can NEVER:
      - resurrect an archived spool, or
      - drive remaining to <= 0 and trip update_spool's auto-archive-on-empty
        (which would silently unassign a loaded spool + clear its slot bindings).
    Writes the spool's total (`initial_weight`) and empty weight (`spool_weight`) as
    sent, and its used weight only to keep its grams left (below). High-stakes ->
    update_spool_or_raise.

    Group 66.10, call 1 (Derek's rule (c), 2026-12-05): a total correction keeps either
    the spool's used grams (`keep: "used"`: the total alone is written, the default for a
    request without `keep`) or its grams left (`keep: "left"`: the used weight moves with
    the total, in the same write, and FCC notes the move as its own,
    weigh_stamps.note_own_change, so a print that ended before it isn't held as
    weighed); each refuses what it can't make (_pm_keep_math). `expected`
    ({initial_weight, spool_weight, used_weight}: the total, empty weight and used grams
    the screen showed, as _compute_prusament_spool_weight_diff worked them out) refuses a
    correction whose spool changed since (status "changed", nothing written): the choice
    was made against what the screen showed. The used grams count only for a total's
    correction (Group 66.10 review, B2: a scale reading saved in the same Edit Spool Save
    moved them, and keeping the used grams then shifted that reading by the whole
    correction), and so does a weighing FCC made after the screen worked its keeps out
    (`expected.weighed_at`: the weighing the keep was chosen against, null for none;
    _pm_weighed_since_shown). The spool is read through get_spool_answer, whose 404 is no spool
    (get_spool handed back the body as one), and a write whose answer was lost is read
    back before it is called failed (_pm_weights_not_written).
    """
    try:
        data = request.json or {}
        sid = data.get('spool_id') or data.get('id')
        req = data.get('updates') or {}
        keep = 'left' if data.get('keep') == 'left' else 'used'
        expected = data.get('expected') if isinstance(data.get('expected'), dict) else None
        if not sid:
            return jsonify({"status": "error", "msg": "Missing spool_id"})

        # Group 64.2 (1): the spool's write lock from the live read to the write, as a
        # print's charge holds it (its `initial_weight` is the charge's clamp).
        with spoolman_api.spool_lock(sid):
            live, answered = spoolman_api.get_spool_answer(sid)
            if not _pm_spool_record(live, sid):
                return jsonify({"status": "error", "msg": _pm_unread_words(sid, live, answered,
                                                                            "its weights weren't changed")})
            if live.get('archived'):
                return jsonify({
                    "status": "blocked",
                    "msg": f"Spool #{sid} is archived, so its weights weren't changed "
                           f"(that would bring it back into stock).",
                })

            fil = live.get('filament') if isinstance(live.get('filament'), dict) else {}
            live_used = _pm_num(live.get('used_weight')) or 0.0
            total_now = _pm_eff_total(live, fil)
            tare_now = _pm_eff_tare(live, fil)
            new_initial = _pm_num(req.get('initial_weight'))
            writes_total = new_initial is not None and new_initial > 0
            moved = _pm_moved_since_shown(sid, expected, total_now, tare_now,
                                          used_now=live_used if writes_total else None)
            if not moved and writes_total:
                moved = _pm_weighed_since_shown(sid, expected, live)
            if moved:
                state.add_log_entry(f"⚠️ {html.escape(moved, quote=False)}", "WARNING", "ffaa00")
                return jsonify({"status": "changed", "msg": moved, "logged": True})

            updates = {}
            new_tare = _pm_num(req.get('spool_weight'))
            pick = None
            if writes_total:
                # Never let a correction zero out and auto-archive a still-loaded spool:
                # each keep refuses what would leave nothing (or, keeping the grams
                # left, what can't hold them), against the LIVE spool.
                pick = _pm_keep_math(live_used, total_now, new_initial)[keep]
                if pick['blocked']:
                    return jsonify({"status": "blocked", "msg": f"{pick['blocked']} Nothing was changed."})
                updates['initial_weight'] = new_initial
                if keep == 'left':
                    updates['used_weight'] = pick['used']
            if new_tare is not None and new_tare > 0:
                updates['spool_weight'] = new_tare
            if not updates:
                return jsonify({"status": "noop", "msg": "Nothing to update"})

            sent_at = time.time()
            try:
                spoolman_api.update_spool_or_raise(sid, updates)
            except spoolman_api.SpoolmanRejection as e:
                refused = _pm_weights_not_written(sid, updates, e.message)
                if refused is not None:
                    return jsonify(refused)
            if 'used_weight' in updates:
                weigh_stamps.note_own_change(sid, updates['used_weight'] - live_used, at=sent_at)

        state.add_log_entry(
            f"📦 Updated spool #{sid}'s weights from its Prusament page "
            f"({_pm_weights_summary(updates, total_now, tare_now, keep, pick)})",
            "SUCCESS", "00ff00",
        )
        # `logged` (Group 66.10, the check of the review's fixes, E9): this answer has an
        # Activity Log line of its own, so a window gone before it came doesn't log it again.
        out = {"status": "success", "updates": updates, "logged": True}
        if pick is not None:
            out.update({"keep": keep, "used": pick['used'], "left": pick['left']})
        return jsonify(out)
    except Exception as e:
        state.logger.error(f"Prusament weight apply error: {e}")
        return jsonify({"status": "error", "msg": str(e)})


@app.route('/api/spool/prusament_weights', methods=['GET'])
def api_prusament_weights():
    """Group 66.10, call 1: Prusament's spool weights for Edit Spool's list of Prusament's
    values, read-only. `id` is the spool; `net` and `tare` the page's total and empty
    spool weight as FCC's reader gave them (`net_default` 1 when the reader made the
    total up: it is then left out, as the scan leaves it). Answers
    `{success, offer}`, offer being _compute_prusament_spool_weight_diff's answer for the
    spool as Spoolman has it now (None when nothing differs, or the spool is archived);
    404 / 502 with words when FCC can't read the spool, never an empty offer. With no
    offer, `why` says why (Group 66.10 review, B4: Edit Spool's list said the spool's
    weights matched Prusament's when they were never compared): "archived", "no_figures"
    (the page gave no total FCC uses and no empty weight) or "same"."""
    sid = (request.args.get('id') or '').strip()
    try:
        int(sid)
    except ValueError:
        return jsonify({"success": False, "msg": "Which spool? The request named none."}), 400
    live, answered = spoolman_api.get_spool_answer(sid)
    if not _pm_spool_record(live, sid):
        gone = answered and isinstance(live, dict)
        return (jsonify({"success": False, "msg": _pm_unread_words(sid, live, answered,
                                                                    "its weights can't be compared")}),
                404 if gone else 502)
    obj = {"weight": request.args.get('net'), "spool_weight": request.args.get('tare'),
           "weight_is_default": request.args.get('net_default') in ('1', 'true')}
    fil = live.get('filament') if isinstance(live.get('filament'), dict) else {}
    offer = _compute_prusament_spool_weight_diff(live, fil, obj)
    out = {"success": True, "offer": offer}
    if offer is None:
        net = None if obj["weight_is_default"] else _pm_num(obj["weight"])
        tare = _pm_num(obj["spool_weight"])
        out["why"] = ("archived" if live.get('archived')
                      else "no_figures" if not ((net or 0) > 0 or (tare or 0) > 0)
                      else "same")
    return jsonify(out)


def _pm_spool_record(rec, sid):
    """True when `rec` is Spool `sid`'s own record: a dict whose id is the spool's
    (routes_inventory._is_spool_record's rule). Spoolman's 404 and 5xx bodies are dicts
    with no id."""
    if not isinstance(rec, dict) or isinstance(rec.get('id'), bool):
        return False
    try:
        return int(rec.get('id')) == int(sid)
    except (TypeError, ValueError):
        return False


def _pm_unread_words(sid, rec, answered, so):
    """Why a read of Spool `sid` gave no spool, in words: Spoolman's 404 (a dict with no
    id), else a read FCC couldn't use."""
    if answered and isinstance(rec, dict):
        return f"There is no Spool #{sid} in Spoolman."
    return f"Couldn't read Spool #{sid} from Spoolman, so {so}. Try again in a moment."


def _pm_sentence(words):
    words = str(words or '').strip()
    return words if words.endswith(('.', '!', '?')) else words + '.'


def _pm_weights_not_written(sid, updates, err):
    """The answer for a weight write update_spool_or_raise reported failed, or None when
    it landed all the same: a write whose answer was lost (a read timeout) is read back
    first (spoolman_api.write_may_have_landed's rule; update_spool's own re-read when it
    made one), as /api/spool/update reads one back (Group 54 review R5-2)."""
    landed = False
    if spoolman_api.write_may_have_landed(err):
        lost = spoolman_api.take_unanswered(sid)
        if lost is not None:
            back = lost.get('record')
        else:
            back, _answered = spoolman_api.get_spool_answer(sid)
        landed = _pm_landed(back, sid, updates)
    if landed is True:
        return None
    words = _pm_sentence(spoolman_api.refusal_words(err))
    if landed is None:
        # Group 66.10 review (A3): no failure line for a write that may have landed.
        state.add_log_entry(f"⚠️ Spool #{sid}: FCC couldn't tell whether its weights from its Prusament page "
                            f"were changed: {html.escape(str(err), quote=False)}", "WARNING", "ffaa00")
        return {"status": "error", "may_have_saved": True, "logged": True,
                "msg": f"FCC couldn't tell whether Spool #{sid}'s weights changed: {words} "
                       f"Check its weights before changing them again."}
    state.add_log_entry(f"❌ Prusament weight apply failed for spool #{sid}: {html.escape(str(err), quote=False)}",
                        "ERROR", "ff4444")
    return {"status": "error", "logged": True, "msg": f"Spool #{sid}'s weights weren't changed: {words}"}


def _pm_landed(rec, sid, updates):
    """Whether Spool `sid`'s record `rec`, read back after a weight write whose answer was
    lost, holds what `updates` sent: each weight the route writes (the total, the used
    weight, the empty weight) within landed_as_sent's 0.05 g, a weight the record holds
    none of reading as not written (Group 66.10 review, A3: landed_as_sent reads no empty
    weight, so a correction of the empty weight alone was always "couldn't tell", and it
    reads a total sent to a spool with none of its own as unknown). None when FCC can't
    tell (no record read, or nothing it can compare)."""
    if not _pm_spool_record(rec, sid):
        return None
    checked = False
    for key in ('initial_weight', 'used_weight', 'spool_weight'):
        if key not in updates:
            continue
        want, held = _pm_num(updates.get(key)), _pm_num(rec.get(key))
        if want is None:
            return None
        if held is None or abs(held - want) > spoolman_api._LANDED_EPS_G:
            return False
        checked = True
    return True if checked else None


def _pm_weights_summary(updates, total_was, tare_was, keep, pick):
    """The Activity Log's words for a landed weight correction."""
    g = _pm_grams
    parts = []
    if 'initial_weight' in updates:
        kept = (f"kept its {g(pick['left'])} g left ({g(pick['used'])} g used)" if keep == 'left'
                else f"kept its {g(pick['used'])} g used ({g(pick['left'])} g left)")
        was = f"{g(total_was)} → " if total_was is not None else ""
        parts.append(f"total {was}{g(updates['initial_weight'])} g, {kept}")
    if 'spool_weight' in updates:
        was = f"{g(tare_was)} → " if tare_was is not None else ""
        parts.append(f"empty spool {was}{g(updates['spool_weight'])} g")
    return "; ".join(parts)


def _format_filament_edit_log(fid, before, requested, uncleared=()):
    """Build a Filament-edit activity-log line that shows actual before→after
    values per field — both native and extras — so the user has a real
    audit trail rather than just a list of keys.

    `before` is the pre-patch full filament dict (from get_filament).
    `requested` is the partial-update payload the wizard/edit form sent —
    the authoritative source for the "new value" since Spoolman's PATCH
    response doesn't always echo every field. `uncleared` names the extras
    sent as cleared that Spoolman still holds (update_filament's
    `fcc_uncleared_extras`): those say "(not cleared)", never "(cleared)".

    Always emits an `old → new` entry for each requested field even when
    they appear equal — the user explicitly asked for these to be visible
    so a no-op PATCH still tells the story (rather than collapsing into
    a bare key list with no values, which the user reported as unhelpful).

    `before` None means it couldn't be read (Group 67.1): each field then says only
    what it was set to, and the line says "(before not read)", never "∅ → new"."""
    parts = []
    unread = before is None

    def _short(v):
        """A value as the line shows it, cut to 60 characters, then escaped (Group 67.4:
        a typed name or note; the Activity Log draws its lines as HTML)."""
        if v is None or v == "":
            return "∅"
        if isinstance(v, list):
            return state.esc("[" + ", ".join(str(x) for x in v) + "]")
        s = str(v)
        return state.esc(s if len(s) <= 60 else s[:57] + "…")

    before_extra = (before.get('extra') if isinstance(before, dict) else {}) or {}

    for key in sorted(requested.keys()):
        if key == 'extra':
            ex_req = requested.get('extra') or {}
            for ek in sorted(ex_req.keys()):
                old = before_extra.get(ek)
                new = ex_req.get(ek)
                if spoolman_api._is_delete_sentinel(new):
                    # 23.4 — render a blank-to-clear as a real deletion rather
                    # than leaking the internal delete-sentinel token.
                    cleared = '(not cleared)' if ek in uncleared else '(cleared)'
                    parts.append(f"extra.{ek} → {cleared}" if unread
                                 else f"extra.{ek}: {_short(old)} → {cleared}")
                elif unread:
                    parts.append(f"extra.{ek} → {_short(new)}")
                elif old == new:
                    parts.append(f"extra.{ek}: {_short(old)} (unchanged)")
                else:
                    parts.append(f"extra.{ek}: {_short(old)} → {_short(new)}")
            continue
        old = before.get(key) if isinstance(before, dict) else None
        new = requested.get(key)
        if unread:
            parts.append(f"{key} → {_short(new)}")
        elif old == new:
            parts.append(f"{key}: {_short(old)} (unchanged)")
        else:
            parts.append(f"{key}: {_short(old)} → {_short(new)}")

    if not parts:
        return f"✏️ Filament #{fid} edited (no fields)"
    if unread:
        return f"✏️ Filament #{fid} edited (before not read) — " + " · ".join(parts)
    return f"✏️ Filament #{fid} edited — " + " · ".join(parts)


@app.route('/api/update_filament', methods=['POST'])
def api_update_filament():
    """Direct filament-level edit hook for the Edit Filament button on the
    Filament Details modal. Accepts {id, data} where `data` is any subset of
    Spoolman filament fields (name, material, vendor_id, spool_weight,
    density, color_hex, settings_extruder_temp, settings_bed_temp, comment,
    extra, archived, etc.). Returns {success, filament|msg}.

    Deliberately thinner than /api/edit_spool_wizard — no spool coupling,
    no cross-inherit logic — since this endpoint's sole caller is the
    filament-only edit flow.

    Group 54.1: a malformed request is refused with HTTP 400 and its own words,
    before anything is read, as its siblings /api/create_filament and
    PATCH /api/vendors/<id> already do: a body that isn't a JSON object, a
    missing id, a missing `data` (named, with the old {id, field, value} shape
    named when the body looks like it, and one WARNING in hub.log naming the
    keys that came: that shape's generic 200 hid the attribute purge's restore
    no-op for months), and a `data` that isn't an object. `{id, data: {}}` keeps
    its 200 "No fields to update."
    """
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        state.logger.warning(
            f"/api/update_filament refused a request that isn't a JSON object ({type(payload).__name__})")
        return jsonify({"success": False,
                        "msg": "The request isn't a JSON object, so nothing was updated."}), 400
    fid = payload.get('id')
    if not fid:
        return jsonify({"success": False, "msg": "Missing filament id."}), 400
    if 'data' not in payload:
        keys = ", ".join(sorted(str(k) for k in payload))
        msg = 'Nothing was updated: the request has no "data" field. Send {id, data: {field: value}}.'
        if 'field' in payload or 'value' in payload:
            msg += " (It looks like the old {id, field, value} shape.)"
        state.logger.warning(
            f"/api/update_filament #{fid} refused: no \"data\" field; the request carried {keys}")
        return jsonify({"success": False, "msg": msg}), 400
    data = payload.get('data')
    if not isinstance(data, dict):
        state.logger.warning(
            f"/api/update_filament #{fid} refused: \"data\" is a {type(data).__name__}, not an object")
        return jsonify({"success": False,
                        "msg": '"data" must be an object of field: value, so nothing was updated.'}), 400
    if not data:
        return jsonify({"success": False, "msg": "No fields to update."})
    # Snapshot the existing record BEFORE the update so the activity-log
    # entry can show concrete before→after values per field. Older code
    # only logged which keys changed, leaving the user with no audit
    # trail of what the value actually went from/to.
    # Group 67.1: None when it couldn't be read (the line then says "(before not
    # read)", never a made-up "∅ → new"); get_filament gives the record or None.
    before = spoolman_api.get_filament(fid)
    try:
        updated = spoolman_api.update_filament(fid, data)
    except Exception as e:
        # 29.C2 — an unexpected exception is a server-side failure, so answer
        # HTTP 500 (not a bare 200) while still surfacing the exception text so
        # the modal can toast a real reason.
        state.logger.error(f"Failed to update filament #{fid}: {e}")
        return jsonify({"success": False, "msg": str(e)}), 500

    if not updated:
        # Surface the stashed Spoolman error body so the UI can tell the user
        # WHY the update was rejected (invalid field, bad vendor_id, etc.)
        # instead of showing an opaque "rejected" message.
        err = spoolman_api.LAST_SPOOLMAN_ERROR or "No response body"
        if spoolman_api.LAST_SPOOLMAN_ERROR and spoolman_api.write_may_have_landed(err):
            # The review of Group 67 (B4): its answer was lost and reading it back didn't
            # settle it (update_filament's own read-back, C6), so it may yet land: never
            # "rejected". Saving again sends the same changes.
            why = str(spoolman_api.refusal_words(err) or '').strip()
            why = why if why.endswith(('.', '!', '?')) else why + '.'
            words = f"FCC couldn't tell whether filament #{fid}'s changes saved: {why} Save again to send them again."
            state.add_log_entry(f"⚠️ {state.esc(words)}", "WARNING", "ffaa00")
            return jsonify({"success": False, "may_have_saved": True, "msg": words})
        if spoolman_api.LAST_SPOOLMAN_ERROR and not err.startswith("HTTP "):
            # The review of Group 67 (B4): FCC's own refusal before sending, or a write that
            # never reached Spoolman: nothing was written, Spoolman refused nothing, and the
            # raw text carried Spoolman's address. An answered refusal keeps its old words.
            state.logger.warning(f"/api/update_filament #{fid} not sent: {err}")
            return jsonify({"success": False,
                            "msg": f"Filament #{fid} wasn't updated: {spoolman_api.refusal_words(err)}"})
        return jsonify({"success": False, "msg": f"Spoolman rejected update: {err}"})

    # 27.8 — the write COMMITTED. Format+log the audit line in its OWN guarded
    # block, OUTSIDE the success-determining try: a formatter/logger crash must
    # NOT invert a committed write into success:false (which made the user retry
    # and double-write). Log the log-failure and still report success.
    uncleared = (updated.get('fcc_uncleared_extras') or ()) if isinstance(updated, dict) else ()
    try:
        state.add_log_entry(
            _format_filament_edit_log(fid, before, data, uncleared=uncleared),
            "SUCCESS", "00ff00",
        )
    except Exception as e:
        state.logger.error(
            f"Filament #{fid} updated OK but activity-log write failed: {e}")
    out = {"success": True, "filament": updated}
    # 2026-10-21: an extra the edit cleared that Spoolman still holds (the
    # modal toasts `warning` at 7 s; update_filament logged it already).
    if isinstance(updated, dict) and updated.get('fcc_uncleared_note'):
        out["warning"] = updated['fcc_uncleared_note']
    return jsonify(out)

def _no_home_unassign_msg(spool_id):
    """Group 39.6 — the unassign prompt names the spool and where it is: "#88 is
    loose in CR with no saved home. Unassign it?" for a Room, "… is loaded on
    XL-3 and has no saved home …" for a toolhead, "… is on PM-DB-1 with no saved
    home …" otherwise (under Group 41 Q1's option B, a cart, shelf or drawer
    too). It replaced "Spool is already in a room. Confirm true unassign to
    nowhere?", which a toolhead spool got as well."""
    spool = spoolman_api.get_spool(spool_id)
    loc = ''
    if isinstance(spool, dict) and spool.get('id') is not None:
        loc = str(spool.get('location') or '').strip().upper()
    if not loc:
        return f"#{spool_id} has no saved home. Unassign it?"
    rows = {str(r.get('LocationID', '')).strip().upper(): r
            for r in (locations_db.load_locations_list() or []) if isinstance(r, dict)}
    row_type = str((rows.get(loc) or {}).get('Type', '')).strip()
    if row_type == 'Room':
        return f"#{spool_id} is loose in {loc} with no saved home. Unassign it?"
    if loc in locations_db.get_active_printer_map() or row_type in locations_db.TOOLHEAD_TYPES:
        return f"#{spool_id} is loaded on {loc} and has no saved home. Unassign it?"
    return f"#{spool_id} is on {loc} with no saved home. Unassign it?"


@app.route('/api/manage_contents', methods=['POST'])
def api_manage_contents():
    data = request.json
    action = data.get('action')
    # `or ''`: a JSON null location used to 500 on None.strip().
    loc_id = str(data.get('location') or '').strip().upper()
    spool_input = data.get('spool_id')
    slot_arg = data.get('slot')
    # Caller opts into the active-print-confirmed branch by passing this
    # flag alongside the main payload. Added 2026-04-23 so ejects, force-
    # unassigns, and clear-location ops all inherit the same safety net.
    confirm_active_print = bool(data.get('confirm_active_print', False))

    # 28.C1 — reject an unrecognized action with an accurate message. Without
    # this an unknown action fell through to the 'Spool not found' guard below
    # (misleading — nothing was looked up) and the terminal bare return was
    # unreachable.
    if action not in ('clear_location', 'add', 'remove', 'force_unassign'):
        return jsonify({"success": False, "msg": f"Unknown action: {action}"})

    # A blank location is not a place to put a spool (found by Group 40's door
    # review, 2026-10-14). A CMD:SLOT:<n> scan with the Location Manager closed
    # sent `add` with location "" (closing the manager blanks #manage-loc-id), and
    # the engine's generic branch wrote the buffered spool to Unassigned with that
    # slot number while the toast said "Assigned". Unassigning goes through
    # force_unassign. Refused before any read, like clear_location below.
    if action == 'add' and not loc_id:
        state.add_log_entry(
            "⚠️ Not moved: no location was given (a slot scan needs a box open in the "
            "Location Manager)", "WARNING", "ffaa00")
        return jsonify({"success": False, "status": "error",
                        "msg": "No location given, so nothing was moved. Open a box in the "
                               "Location Manager first, then scan its slot."})

    if action == 'clear_location':
        # A blank location is not the Unassigned pile (2026-09-13). The location
        # matcher treats "" == "" as a direct hit for every spool with no
        # location, so clear_location("") ejected all of them, and each one still
        # carrying a physical_source trail was "returned" into that box. A
        # CMD:EJECTALL scan with the Location Manager closed sent exactly that
        # (closing the manager blanks #manage-loc-id). Refuse before any read.
        if not loc_id:
            state.add_log_entry(
                "⚠️ Eject All refused: no location was given, so nothing was ejected",
                "WARNING", "ffaa00")
            return jsonify({
                "success": False,
                "msg": "No location given. Open a location in the Location Manager, then use Eject All.",
            })
        # Group 41.1 / 41.9 — the views where Eject All is off (a room, a printer
        # that isn't itself a head, a row FCC only knows from its spools, the
        # Unassigned and Unknown lists), decided from locations.json and the
        # printer map alone so the browser can ask first (check_only) and never
        # show "Nuke all unslotted in …?" only to refuse.
        rows = locations_db.load_locations_list() or []
        row = next((r for r in rows if isinstance(r, dict)
                    and str(r.get('LocationID', '')).strip().upper() == loc_id), None)
        printer_map = locations_db.get_active_printer_map()
        reason = logic.eject_all_block_reason(loc_id, row, printer_map)
        if reason:
            what = logic._EJECT_ALL_REFUSED.get(reason, reason)
            state.add_log_entry(f"⚠️ Eject All refused on {loc_id} ({what}): nothing was moved",
                                "WARNING", "ffaa00")
            return jsonify({"success": False, "blocked_reason": reason,
                            "msg": logic.eject_all_block_message(reason, loc_id, rows,
                                                                 _bulk_moves_enabled())})
        if data.get('check_only'):
            return jsonify({"success": True, "check_only": True})
        # Group 41.2 — read strictly. The fail-open reader answered [] on a
        # Spoolman timeout, so Eject All "cleared" a location it never read.
        try:
            contents = spoolman_api.get_spools_at_location_detailed_strict(loc_id)
        except Exception as e:
            state.add_log_entry(
                f"❌ Eject All on {loc_id}: couldn't read it from Spoolman ({state.esc(e)}), so nothing was ejected",
                "ERROR", "ff4444")
            return jsonify({"success": False,
                            "msg": f"Couldn't read {loc_id} from Spoolman, so nothing was ejected. Try again."})
        # Pre-flight: if the box being cleared is itself a toolhead that's
        # actively printing, bail. Individual per-spool checks are bypassed
        # (we don't want per-spool prompts during a bulk clear).
        if not confirm_active_print:
            ap = logic._active_print_info_for_location(loc_id)
            if ap:
                return jsonify({
                    "success": False,
                    "require_confirm": True,
                    "confirm_type": "active_print",
                    "active_print": ap,
                    "msg": f"{ap['printer_name']} is {ap['state']} — clearing this location will disrupt the print.",
                })
        rows_by_id = {str(r.get('LocationID', '')).strip().upper(): r
                      for r in rows if isinstance(r, dict)}
        confirmed = set()
        for x in (data.get('confirmed_unassign_ids') or []):
            try:
                confirmed.add(int(x))
            except (TypeError, ValueError):
                pass
        ejected, needs_unassign, failed = [], [], []
        skipped_slotted, skipped_loaded = [], []
        for spool in contents:
            # [ALEX FIX] Protect "Ghost" items from being ejected when a box is cleared
            if spool.get('is_ghost'):
                continue
            sid = spool['id']
            own = str(spool.get('location') or '').strip().strip('"').upper()
            # 41.1 — never sweep a spool loaded on a head from any other view
            # (a prefix collision, a future Type edit): only the head's own view
            # ejects its resident, behind the print probe above.
            if own != loc_id and logic._is_single_occupancy(own, printer_map, rows_by_id):
                skipped_loaded.append(sid)
                continue
            slot_val = spool.get('slot', '')
            # Group 42.2 x 41.2 (Claude's call 19): a single-slot box's spool is
            # now stored in slot 1, but it is that box's only place, not a slot
            # chosen among others, so Eject All keeps ejecting it, as before.
            if (slot_val and slot_val != 'None'
                    and not locations_db._is_single_slot_dryer_box(rows_by_id.get(own))):
                # 27.6 — a spool in a real slot is deliberately NOT auto-ejected
                # by a bulk clear; it is reported, not swept.
                skipped_slotted.append(sid)
                continue
            # 41.2 — branch on what the eject really did (it used to be counted
            # as ejected whatever it answered).
            res = logic.perform_smart_eject(sid, confirmed_unassign=(int(sid) in confirmed),
                                            confirm_active_print=True)
            if res is True:
                ejected.append(sid)
            elif res == "REQUIRE_CONFIRM":
                needs_unassign.append(sid)
            else:
                failed.append({"id": sid, "err": logic._eject_refusal_reason(res)})
        parts = []
        if ejected:
            parts.append(f"ejected {len(ejected)}")
        if needs_unassign:
            parts.append(f"{len(needs_unassign)} need a decision")
        if failed:
            shown = "; ".join(f"#{f['id']}: {f['err']}" for f in failed[:3])
            parts.append(f"{len(failed)} failed ({shown}{' …' if len(failed) > 3 else ''})")
        if skipped_slotted:
            parts.append(f"{len(skipped_slotted)} in a slot left in place")
        if skipped_loaded:
            parts.append(f"{len(skipped_loaded)} loaded on a head left in place")
        summary = ", ".join(parts) or "nothing to eject"
        clean = not failed and not needs_unassign
        quiet = clean and not skipped_slotted and not skipped_loaded
        state.add_log_entry(f"{'⏏️' if quiet else '⚠️'} Eject All on {loc_id}: {summary}",
                            "SUCCESS" if quiet else "WARNING", "00ff00" if quiet else "ffaa00")
        answer = {"success": clean, "ejected": ejected, "needs_unassign": needs_unassign,
                  "failed": failed, "skipped_slotted": skipped_slotted,
                  "skipped_loaded": skipped_loaded, "msg": f"Eject All on {loc_id}: {summary}."}
        if needs_unassign:
            # Derek's Q1 (2026-09-18): one prompt for the whole batch.
            answer["unassign_msg"] = (
                _no_home_unassign_msg(needs_unassign[0]) if len(needs_unassign) == 1 else
                f"{len(needs_unassign)} spools on {loc_id} have no saved home "
                f"({', '.join('#' + str(s) for s in needs_unassign)}). Unassign them?")
        return jsonify(answer)

    spool_id = None
    if action == 'add':
        if spool_input:
            resolution = logic.resolve_scan(str(spool_input))
            if resolution and resolution['type'] == 'spool':
                spool_id = resolution['id']
            elif resolution and resolution['type'] == 'error':
                 return jsonify({"success": False, "msg": resolution['msg']})
    elif action in ['remove', 'force_unassign']:
        if str(spool_input).isdigit(): spool_id = int(spool_input)

    if not spool_id: return jsonify({"success": False, "msg": "Spool not found"})

    if action == 'remove':
        is_confirmed = data.get('confirmed', False)
        # Group 42.5a: the eject fills this with where the spool went and which
        # single-slot box let go, so the toast can say it ("I had to dig").
        report = {}
        result = logic.perform_smart_eject(
            spool_id,
            confirmed_unassign=is_confirmed,
            confirm_active_print=confirm_active_print,
            report=report,
        )
        if isinstance(result, dict) and result.get('status') == 'requires_confirm':
            # Group 39.6 — one prompt, not two in a row: if the spool would also
            # need the unassign confirm (no saved home), ask both now. The engine's
            # answer is unchanged; _eject_destination is the code it runs.
            unassign_too = False
            spool = None if is_confirmed else spoolman_api.get_spool(spool_id)
            if isinstance(spool, dict) and spool.get('id') is not None:
                dest = logic._eject_destination(spool, locations_db.get_active_printer_map())
                unassign_too = dest['needs_unassign_confirm']
            ap = result.get('active_print') or {}
            if unassign_too:
                where = str(ap.get('toolhead') or spool.get('location') or '').strip().upper()
                return jsonify({
                    "success": False,
                    "require_confirm": True,
                    "confirm_types": ["active_print", "unassign"],
                    "confirm_type": "active_print",
                    "active_print": result.get('active_print'),
                    "msg": (f"#{spool_id} is loaded on {where} and has no saved home. Ejecting it leaves "
                            f"it Unassigned, and FCC stops charging this print to it. Continue?"),
                })
            return jsonify({
                "success": False,
                "require_confirm": True,
                "confirm_types": ["active_print"],
                "confirm_type": result.get('confirm_type'),
                "active_print": result.get('active_print'),
                "msg": result.get('msg', 'Confirmation required.'),
            })
        if result == "REQUIRE_CONFIRM":
            return jsonify({"success": False, "require_confirm": True, "confirm_types": ["unassign"],
                            "msg": _no_home_unassign_msg(spool_id)})
        elif result is True:
            return jsonify({"success": True, "spool_id": spool_id, **report})
        else:
            return jsonify({"success": False, "msg": "DB Update Failed"})
    elif action == 'force_unassign':
        result = logic.perform_force_unassign(spool_id, confirm_active_print=confirm_active_print)
        if isinstance(result, dict) and result.get('status') == 'requires_confirm':
            return jsonify({
                "success": False,
                "require_confirm": True,
                "confirm_type": result.get('confirm_type'),
                "active_print": result.get('active_print'),
                "msg": result.get('msg', 'Confirmation required.'),
            })
        if result:
            return jsonify({"success": True})
        return jsonify({"success": False, "msg": "DB Update Failed"})
    elif action == 'add':
        origin = data.get('origin', '')
        # Group 39.1: a move confirms by head (`confirmed_toolheads`); the
        # boolean above stays for remove / force_unassign / clear_location.
        result = logic.perform_smart_move(
            loc_id, [spool_id],
            target_slot=slot_arg, origin=origin,
            # Group 40.0c: "Just store it" sends auto_deploy false, and the heads
            # whose "already running another spool" warning the user saw.
            auto_deploy=logic.auto_deploy_requested(data),
            confirm_active_print=logic.confirmed_heads(data),
            confirmed_fed_heads=logic.confirmed_fed_heads_from(data),
            # Group 40.0e: the slot an earlier answer picked, kept only while free.
            picked_slot=data.get('picked_slot'),
            # Group 40.3: the feed the question named; a re-pointed slot asks again.
            expected_feed=logic.expected_feed_from(data),
            # Group 40.3 review: heads the page saw printing still count when the
            # move's own probe can't reach their printer.
            seen_printing=logic.seen_printing_from(data),
            # Swap option C: the grid's Swap files the slot's old spool back where
            # it sat before and puts it in the scan buffer (`to_buffer`).
            swap_out=logic.swap_requested(data),
            # Group 40.5: Force Location's Printer picker names where a spool put
            # on a head came from ("No box" = '').
            record_source=logic.record_source_from(data),
            # Group 51.6 / 51.7: what the screen showed on the head the user
            # picked, and in the slot they chose Swap / Overwrite for.
            expected_residents=logic.expected_residents_from(data),
            expected_occupant=logic.expected_occupant_from(data),
        )
        stale = logic.stale_fed_refusal(data, result) or logic.stale_confirm_refusal(data, result)
        if stale:
            return jsonify({"status": "error", "msg": stale, "stale_page": True})
        return jsonify(result)
    # 28.C1 — the action set is validated at the top, so control never reaches
    # here; a defensive JSON error keeps Flask from returning None if it ever did.
    return jsonify({"success": False, "msg": f"Unknown action: {action}"})


@app.route('/api/bulk_move', methods=['POST'])
def api_bulk_move():
    """L298 Bulk Moves — move EVERY movable spool from `source` to `dest` in ONE
    logic.perform_smart_move call (ONE undo record), applying the pre-flights +
    skip rules the single-move path lacks.

    Body: {source, dest}. On success returns an HONEST per-spool tally:
    {success, source, dest, moved, moved_ids, skipped:[{id,reason}],
    failed:[{id,err}], unverified?}. A blocking guard returns {success:False,
    msg} (unknown/self/descendant dest · single-occupancy dest · capacity
    overflow). Nothing here asks about a print: a bulk move never moves a spool
    loaded on a head (the plan skips them), single-occupancy dests are rejected
    up front, and auto_deploy is off, so it never chain-deploys onto one either
    (Group 41.7 removed the source-print confirm, which could never fire).

    Thin HTTP shell over logic.plan_bulk_move + logic.execute_bulk_move — the
    SAME core the CMD:BULKMOVE scan session uses (L298 Phase 2), so the two
    entries can never drift apart. The move ENGINE is logic.perform_smart_move;
    nothing here hand-rolls a spool write (CLAUDE.md "Spool / Filament write
    surfaces"; the 2026-04-26/27 outage class).
    """
    # Feature gate (2026-10-13). The same rule as /api/bulk_move_session: a direct
    # POST must not run a bulk move on an install where the feature is off. This
    # door was open until Group 47's skeptic found it. There is nothing to cancel
    # here, so no carve-out.
    if not _bulk_moves_enabled():
        return jsonify({"success": False, "msg": _BULK_MOVES_OFF_MSG}), 403
    data = request.json or {}
    source = str(data.get('source', '') or '').strip().upper()
    dest = str(data.get('dest', '') or '').strip().upper()

    if not source or not dest:
        return jsonify({"success": False, "msg": "Both source and dest are required."})

    # Group 41.7: a stale page's confirm_active_print is ignored; a bulk move
    # has no print confirm (it never moves a loaded spool).
    plan = logic.plan_bulk_move(source, dest)

    if not plan.get('ok'):
        # Capacity is the one block that reports the batch context it refused.
        if plan.get('blocked_reason') == 'capacity':
            return jsonify({"success": False, "moved": 0, "source": source, "dest": dest,
                            "skipped": plan.get('skipped') or [], "msg": plan.get('msg')})
        return jsonify({"success": False, "msg": plan.get('msg')})
    if not plan.get('movable_ids'):
        return jsonify({"success": True, "source": source, "dest": dest,
                        "moved": 0, "moved_ids": [], "skipped": plan.get('skipped') or [],
                        "failed": [], "msg": plan.get('msg')})

    return jsonify(logic.execute_bulk_move(plan))


def _bulk_moves_enabled():
    """Is the Bulk Moves feature turned on for THIS install?

    Reads `fcc.bulkMove.enabled` from the active config.json, which is per-install
    and git-ignored — so dev can run it ON while prod stays dark off the schema
    default of False. Fails CLOSED: an unreadable config means off, because the
    feature is destructive and multi-spool, and a missing key on prod is exactly
    the state that must stay dark.
    """
    try:
        cfg = config_loader.load_config() or {}
    except Exception:
        return False
    return bool(cfg.get('fcc.bulkMove.enabled', False))


_BULK_MOVES_OFF_MSG = "Bulk Moves is turned off. Enable it in ⚙️ Settings → Behavior."


def _bulk_moves_off_scan_answer():
    """The scan path's refusal while Bulk Moves is off: an error the scanner UI
    toasts, plus an Activity Log line (CLAUDE.md: every scan outcome does both).
    Names CMD:CANCEL when a session is still armed, because that is the one scan
    an armed session still answers."""
    msg = _BULK_MOVES_OFF_MSG
    if state.BULK_MOVE_SESSION.get('active'):
        msg += " Scan CMD:CANCEL to clear the bulk move that is still armed."
    state.add_log_entry(f"⚠️ {msg}", "WARNING", "ffaa00")
    return jsonify({"type": "error", "msg": msg})


@app.route('/api/bulk_move_session', methods=['POST'])
def api_bulk_move_session_action():
    """L298 Phase 2 — mouse/keyboard control of the scan-driven bulk-move
    session (the scanner drives the same session via CMD: codes).

    Body: {action, source?, dest?} where action is:
      start   — arm a session; optional `source` pre-seeds it (the Location-
                Manager "Move all →" button) and jumps to awaiting_dest.
      set_dest— set/re-target the destination and recompute the preview.
      commit  — execute (re-plans against live state first; never trusts the
                stored preview).
      cancel  — clear the session; nothing moved.
    """
    # Feature gate (2026-10-08). Bulk Moves ships OFF so prod stays dark until
    # Derek has given it a hands-on pass; dev runs it ON via its own
    # config.json. Enforced HERE and not only in the UI, so a stale tab, a
    # queued scan or a direct POST can't drive a bulk move on an install where
    # the feature is off. 'cancel' is always allowed: if the flag is turned off
    # while a session is armed, the user must still be able to clear it.
    data = request.json or {}
    action = str(data.get('action', '') or '').strip().lower()
    if not _bulk_moves_enabled() and action != 'cancel':
        return jsonify({"success": False, "msg": _BULK_MOVES_OFF_MSG}), 403

    if action == 'start':
        # Mutual exclusion with audit (see logic.can_start_bulk_move).
        ok, why = logic.can_start_bulk_move()
        if not ok:
            return jsonify({"success": False, "msg": why,
                            "session": logic.bulk_move_session_snapshot()})
        # Already-armed guard — the scan interceptor's 27.5-style no-op had no
        # HTTP equivalent, so a second "Move all →" click (another tab, another
        # person, or a stray double-click) silently re-armed a DIFFERENT source
        # under a user who still believed the first one was staged. Refuse and
        # let the caller confirm an explicit replace.
        if state.BULK_MOVE_SESSION.get('active') and not data.get('replace'):
            armed = state.BULK_MOVE_SESSION.get('source_id') or 'a location'
            return jsonify({
                "success": False, "already_active": True,
                "msg": f"A bulk move from {armed} is already armed. Replace it?",
                "session": logic.bulk_move_session_snapshot()})
        sess = logic.start_bulk_move_session(data.get('source'))
        return jsonify({"success": True, "session": logic.bulk_move_session_snapshot(sess)})

    if action == 'cancel':
        # Shared primitive: refuses (rather than lying "nothing moved") when a
        # commit already holds _BULK_MOVE_COMMIT_LOCK — the cancel cannot stop
        # the in-flight perform_smart_move, so it must not claim to.
        ok, msg = logic.cancel_bulk_move_session()
        return jsonify({"success": ok, "msg": msg,
                        "commit_in_flight": not ok,
                        "session": logic.bulk_move_session_snapshot()})

    if not state.BULK_MOVE_SESSION.get('active'):
        return jsonify({"success": False, "msg": "No bulk move session is active."})

    state.BULK_MOVE_SESSION['last_activity_ts'] = time.time()

    if action == 'set_dest':
        # Shared setter: refuses a re-target while a commit holds the lock, so a
        # late destination change can't redirect a batch mid-flight.
        ok, plan, msg = logic.set_bulk_move_dest(data.get('dest'))
        if not ok:
            return jsonify({"success": False, "msg": msg,
                            "session": logic.bulk_move_session_snapshot()})
        return jsonify({"success": bool(plan.get('ok')), "msg": plan.get('msg'),
                        "session": logic.bulk_move_session_snapshot()})

    if action == 'commit':
        result = logic.commit_bulk_move_session()
        result["session"] = logic.bulk_move_session_snapshot()
        return jsonify(result)

    return jsonify({"success": False, "msg": f"Unknown action: {action}"})


def _pm_norm(v):
    """Normalize a stored temp/URL value (a native number, or a possibly
    JSON-wrapped extra string) to a comparable trimmed string; '' if blank."""
    if v is None:
        return ''
    return str(v).strip().strip('"').strip()


_PM_TEMP_LABELS = {
    'settings_extruder_temp': 'Nozzle (min)',
    'nozzle_temp_max': 'Nozzle (max)',
    'settings_bed_temp': 'Bed (min)',
    'bed_temp_max': 'Bed (max)',
}

# L200 — grams of float noise to ignore when deciding a weight field "differs".
_PM_WEIGHT_TOL = 1.0


def _pm_num(v):
    """Coerce a weight-ish value (number or numeric string) to float, or
    None when blank / unparseable. Mirrors _pm_norm's tolerance for the
    JSON-wrapped/native ambiguity but yields a number for arithmetic."""
    if v is None or v == '':
        return None
    try:
        return float(str(v).strip().strip('"').strip())
    except (TypeError, ValueError):
        return None


def _pm_first_pos(*vals):
    """First strictly-positive numeric among vals, else None. Mirrors the
    frontend resolveEmptySpoolWeight chain, which treats null/''/0/<=0 as UNSET
    — important because Spoolman stores an un-set tare/initial as 0.0 (not null)
    on most spools, so a None-only guard would treat 0 as a real value."""
    for v in vals:
        n = _pm_num(v)
        if n is not None and n > 0:
            return n
    return None


def _pm_eff_total(spool, fil):
    """A spool's total as the Prusament correction shows it: its own, else its
    filament's net (0 and blank unset, _pm_first_pos)."""
    return _pm_first_pos((spool or {}).get('initial_weight'), (fil or {}).get('weight'))


def _pm_eff_tare(spool, fil):
    """A spool's empty weight as the Prusament correction shows it: its own, else its
    filament's, else its brand's (resolveEmptySpoolWeight's chain)."""
    fil = fil or {}
    return _pm_first_pos((spool or {}).get('spool_weight'), fil.get('spool_weight'),
                         (fil.get('vendor') or {}).get('empty_spool_weight'))


def _pm_from(own, filament, vendor=None):
    """Where a weight the correction shows comes from (Group 66.10, call 1): "spool" (the
    spool's own), "filament", "vendor", or None (none at all), by _pm_first_pos's rule (0
    and blank unset). Edit Spool's list ticks a figure the spool only inherits (Prusament's
    fills its own blank one) and leaves one of its own unticked."""
    for name, v in (("spool", own), ("filament", filament), ("vendor", vendor)):
        n = _pm_num(v)
        if n is not None and n > 0:
            return name
    return None


def _pm_tenth(v):
    """Grams to 0.1 g, halves up, from the figure as written (repr), so 100.35 is 100.4
    (Group 66.10, the check of the review's fixes, E6): the keeps' figures, their reasons and
    the Activity Log round once, by this, and the page shows the figures as they come (it
    showed a keep's 299.65 as 299.7 beside its reason's 299.6). A figure decimal can't round
    (not finite, or past its precision) rounds as round() does (the check's round 2, F2: it
    raised, and a Prusament scan of such a record answered an error)."""
    x = float(v)
    try:
        return float(decimal.Decimal(repr(x)).quantize(decimal.Decimal('0.1'),
                                                       rounding=decimal.ROUND_HALF_UP))
    except decimal.InvalidOperation:
        return round(x, 1)


def _pm_grams(v):
    """Grams for a person: to 0.1 g (_pm_tenth), no trailing zeros ("765", "764.6")."""
    try:
        return f"{_pm_tenth(v):g}"
    except (TypeError, ValueError, decimal.InvalidOperation):
        return "?"


def _pm_keep_math(used, total, new_total):
    """Group 66.10, call 1 (Derek's rule (c), 2026-12-05): what a corrected total does
    to a spool, keeping its used grams or its grams left (the two can't both stay):
      used: {used, left: new_total - used, blocked}
      left: {used: new_total - left, left: total - used, blocked}
    `blocked` says, in words, why a keep can't be made: it would leave nothing (the
    spool would be archived and taken off its place), the record has no total (so
    nothing is known to be left) or nothing left, or the new total is under what is
    left. `used` is the spool's used weight, `total` its total as shown (None when it
    has none).

    Group 66.10 review: a record used past its total has no grams left to keep, and says
    so without a negative figure (left and used None: E7 / F4); a new total under a gram
    below the grams left keeps what it can, and says what that is (A5). Each figure is
    tenths (_pm_tenth), the kept one first and the other its new total's rest, so the two
    add up to the new total and keeping the grams left writes the figure shown (E6)."""
    g = _pm_grams
    t = _pm_tenth
    keep_used = {"used": t(used), "left": t(new_total - t(used)), "blocked": None}
    if new_total <= used + _PM_WEIGHT_TOL:
        keep_used["blocked"] = (f"Keeping its {g(used)} g used would leave nothing on a "
                                f"{g(new_total)} g spool.")
    if total is None:
        keep_left = {"used": None, "left": None,
                     "blocked": "It has no total on record, so FCC can't tell how much is left on it."}
    else:
        left = total - used
        if left <= 0:
            keep_left = {"used": None, "left": None,
                         "blocked": f"Its record shows {g(used)} g used against a {g(total)} g total, "
                                    f"so nothing is left to keep."}
        else:
            kept = t(min(left, new_total))
            keep_left = {"used": t(max(new_total - kept, 0.0)), "left": kept, "blocked": None}
            if left <= _PM_WEIGHT_TOL:
                keep_left["blocked"] = f"Its record has only {g(left)} g left on it, too little to keep."
                keep_left["left"] = t(left)
            elif new_total < left - _PM_WEIGHT_TOL:
                keep_left["blocked"] = (f"Prusament's total of {g(new_total)} g is less than the "
                                        f"{g(left)} g left on its record.")
                keep_left["left"] = t(left)
    return {"used": keep_used, "left": keep_left}


def _pm_blocked_fix(used, total, new_total):
    """Group 66.10's picture walk (Derek, 2026-12-06, picture 5: "How were we to know that it
    was off ... It means the user has to back out of the change, re-weigh it, then come back
    again to fix it."): what about the spool's record keeps both keeps from Prusament's total,
    as a clause a page puts in its own sentence with its own way to put it right (Edit Spool's
    list: a weighing there and SAVE CHANGES, after which the list reads the weights again):
      {total: Prusament's total, why: the clause, empty: the record has nothing left on it}
    """
    g = _pm_grams
    if total is None:
        return {"total": new_total, "empty": False,
                "why": "this spool has no total on record, so FCC can't tell how much is left on it"}
    left = total - used
    if left < -_PM_WEIGHT_TOL:
        return {"total": new_total, "empty": False,
                "why": f"this spool's record shows {g(used)} g used against a {g(total)} g total, "
                       f"which can't be right"}
    if left <= _PM_WEIGHT_TOL:
        return {"total": new_total, "empty": True,
                "why": f"this spool's record shows nothing left on it ({g(used)} g used of its "
                       f"{g(total)} g total)"}
    return {"total": new_total, "empty": False,
            "why": f"this spool's record shows {g(used)} g used and {g(left)} g left, which can't "
                   f"both be right on a {g(new_total)} g spool"}


def _pm_keep_choices(sid, used, total, new_total, record=None):
    """_pm_keep_math plus the choice made for the person: the grams left when a scale gave
    them (_pm_keep_basis: "scale", FCC worked its used grams out from the old total), else
    the used grams (what its prints were charged; after a reading its total capped,
    "capped", the record's grams left aren't the scale's); the other when that one can't be
    made.
    None when neither can. `basis` and `weighed` (the stamp, None for "none") say why, for
    the words (window.fccPrusaKeepWords). `record` is the spool as Spoolman has it."""
    math = _pm_keep_math(used, total, new_total)
    basis, weighed = _pm_keep_basis(sid, record)
    if basis == "scale" and not math["left"]["blocked"]:
        default = "left"
    elif not math["used"]["blocked"]:
        default = "used"
    elif not math["left"]["blocked"]:
        default = "left"
    else:
        return None
    return dict(math, default=default, weighed=weighed, basis=basis)


_PM_BORN_GRACE_S = 60.0    # FCC's clock against Spoolman's, for a spool weighed as it was made


def _pm_keep_basis(sid, record):
    """(basis, stamp): what FCC's last weighing of spool `sid` (weigh_stamps.last) says of
    its grams left as `record` (Spoolman's answer) holds them (Group 66.10 review, A1 / A2):
      "scale": a scale reading whose grams left still stand: the record's are the
               reading's less what FCC charged since (weigh_stamps.charges_after; a
               Prusament keep-left moves the total and the used grams together);
      "typed": FCC's last weighing was a figure typed in (Set Used, a reading saved with
               its empty weight skipped);
      "moved": a scale reading, but the grams left changed since in a way FCC can't place
               (Spoolman's own page, Edit Spool's boxes, a total corrected keeping the
               used grams);
      "capped": a scale reading whose grams left still stand, but the scale read more
               than the spool's total (the stamp's `read`), so its record could only say
               it was full (the check of the review's fixes, its round 3);
      "none":  no weighing, one older than the spool itself (a deleted spool's, its id
               given to the next spool by Spoolman on SQLite), one from before stamps said
               what they were, or no record to check (the stamp is then None)."""
    stamp = weigh_stamps.last(sid) if sid is not None else None
    if not stamp or not isinstance(record, dict):
        return "none", None
    born = _pm_registered_at(record.get('registered'))
    if born is not None and stamp["at"] < born - _PM_BORN_GRACE_S:
        return "none", None
    if stamp.get("scale") is False:
        return "typed", stamp
    if stamp.get("scale") is not True or stamp.get("left") is None:
        return "none", None
    now_left = weigh_stamps.left_of(record)
    expect = stamp["left"] - weigh_stamps.charges_after(sid, stamp["at"])
    if now_left is None or abs(now_left - expect) > _PM_WEIGHT_TOL:
        return "moved", stamp
    read = stamp.get("read")
    if read is not None and read > stamp["left"] + _PM_WEIGHT_TOL:
        return "capped", stamp
    return "scale", stamp


def _pm_registered_at(value):
    """Spoolman's `registered` (ISO 8601, "Z" or an offset, or none: UTC) as epoch
    seconds, else None. Python 3.9's fromisoformat takes no "Z" and only 3 or 6 digits
    of a second."""
    text = str(value or '').strip()
    if not text:
        return None
    if text[-1] in 'Zz':
        text = text[:-1] + '+00:00'
    m = re.match(r'^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})(\.\d+)?(.*)$', text)
    if not m:
        return None
    frac = (m.group(2) + '000000')[:7] if m.group(2) else ''
    try:
        when = datetime.datetime.fromisoformat(m.group(1) + frac + m.group(3))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.timezone.utc)
    return when.timestamp()


def _pm_moved_since_shown(sid, expected, total_now, tare_now, used_now=None):
    """Words when the spool's total or empty weight is no longer what the screen showed
    when the person chose (`expected`, as _compute_prusament_spool_weight_diff worked
    them out), else None. A value the screen showed as none (None) is compared too. Its
    used grams are compared when `used_now` is given (a total's correction: the keep was
    chosen against them; Group 66.10 review, B2) and the screen sent them."""
    if not isinstance(expected, dict):
        return None
    checks = [('initial_weight', 'total', total_now), ('spool_weight', 'empty spool weight', tare_now)]
    if used_now is not None:
        checks.append(('used_weight', 'used weight', used_now))
    for key, label, now in checks:
        if key not in expected:
            continue
        shown = _pm_num(expected.get(key))
        if shown is None and now is None:
            continue
        if shown is None or now is None or abs(shown - now) > _PM_WEIGHT_TOL:
            was = f"{_pm_grams(shown)} g" if shown is not None else "none"
            is_ = f"{_pm_grams(now)} g" if now is not None else "none"
            return (f"Spool #{sid}'s {label} is {is_} now, not the {was} shown when you chose, "
                    f"so nothing was changed. Look at it again and choose.")
    return None


def _pm_weighed_since_shown(sid, expected, live):
    """Words when FCC weighed spool `sid` after the screen worked its keeps out, else None
    (Group 66.10, the check of the review's fixes, B2): the screen sends the weighing its
    keep was chosen against (`expected.weighed_at`, the time of the keep's `weighed`, null for
    none), and a newer one changes which grams a person would keep (a scale reading within a
    gram of the record slipped past the used-grams check, and keeping the used grams then
    moved it by the whole correction). A screen that doesn't send it isn't checked."""
    if not isinstance(expected, dict) or 'weighed_at' not in expected:
        return None
    _basis, stamp = _pm_keep_basis(sid, live)
    now_at = stamp.get('at') if isinstance(stamp, dict) else None
    shown = _pm_num(expected.get('weighed_at'))
    if now_at is None and shown is None:
        return None
    if now_at is not None and shown is not None and abs(now_at - shown) <= 0.001:
        return None
    if now_at is None:
        return (f"FCC's record of Spool #{sid}'s weighing changed after you chose how to keep its grams, "
                f"so nothing was changed. Look at it again and choose.")
    return (f"Spool #{sid} was weighed on {stamp.get('how') or 'a weigh screen'} after you chose how to keep "
            f"its grams, so nothing was changed. Look at it again and choose.")


def _compute_prusament_spool_weight_diff(matched, fil, obj):
    """Build the proposed SPOOL weight-field updates from a Prusament scan (L200).

    Model (confirmed with Derek 2026-06-05; the keeps, Group 66.10 call 1, 2026-12-05):
      - `used_weight` is what the spool's prints were charged (FCC's print deduct
        writes it; it is tare-independent). A total's correction keeps it, or keeps
        the grams left instead (`keep`, _pm_keep_choices): then the apply moves the
        used weight with the total.
      - `initial_weight` ← scanned net (manufacturer truth) when it differs
        from the spool's *effective* initial (own value, else filament.weight).
      - `spool_weight` (tare) ← scanned tare when it differs from the
        *effective* tare (own value, else filament.spool_weight, else the
        vendor's empty_spool_weight — the same resolveEmptySpoolWeight chain
        the frontend uses, with 0 treated as unset).
      - Spoolman derives remaining = initial - used, so correcting the total
        keeping the used grams recomputes remaining "as if the correct weight had
        been used from the start"; keeping the grams left moves the used grams.

    Safety gates (added after the 2026-06-05 adversarial review):
      - Returns None for an ARCHIVED matched spool — a weight correction must
        not silently un-archive + relocate a retired spool.
      - Ignores the parser's hardcoded 1000g default (weight_is_default) so a
        page-format drift can't propose a bogus total on a non-1kg spool.
      - Offers a total only while one of its keeps can be made: neither would
        leave nothing (that trips update_spool's auto-archive-on-empty and
        unassigns a loaded spool), and the grams left fit the new total
        (_pm_keep_math); with neither, `blocked` gives both reasons.

    Returns a dict the matched-overlay renders + sends back on confirm (the
    APPLY re-validates against the live spool — see api_prusament_apply_weights),
    or None when nothing meaningful changes. NEVER applies the write itself.
    """
    matched = matched or {}
    fil = fil or {}
    fil_vendor = fil.get('vendor') or {}

    # Never silently resurrect an archived spool via a weight correction —
    # mirrors the temp-conflict path's archived gate.
    if matched.get('archived'):
        return None

    scanned_net = _pm_num(obj.get('weight'))
    # The Prusament parser falls back to a hardcoded 1000g when the page blob
    # omits the net weight; that default is indistinguishable from a real 1kg
    # reading, so refuse to offer it as a total correction.
    if obj.get('weight_is_default'):
        scanned_net = None
    scanned_tare = _pm_num(obj.get('spool_weight'))

    cur_used = _pm_num(matched.get('used_weight')) or 0.0
    # Effective current values: treat 0/blank as UNSET and fall through
    # spool -> filament -> vendor, exactly like resolveEmptySpoolWeight.
    eff_initial = _pm_eff_total(matched, fil)
    eff_tare = _pm_first_pos(
        matched.get('spool_weight'),
        fil.get('spool_weight'),
        fil_vendor.get('empty_spool_weight'),
    )

    updates = {}
    rows = []
    blocked = None
    blocked_fix = None
    keep = None

    # initial_weight (net / total). Refuse any correction that would leave
    # remaining <= ~0 — Spoolman's auto-archive-on-empty would then silently
    # archive the spool, clear its location, and wipe its slot bindings.
    # Group 66.10, call 1: the correction keeps the used grams or the grams left
    # (`keep`, _pm_keep_choices), and is offered while either can be made; the old
    # refusal stands only when neither can.
    if scanned_net and scanned_net > 0:
        if eff_initial is None or abs(scanned_net - eff_initial) > _PM_WEIGHT_TOL:
            keep = _pm_keep_choices(matched.get('id'), cur_used, eff_initial, scanned_net, record=matched)
            if keep is None:
                # Both keeps refused: each one's reason, in the words its own choice gives
                # (Edit Spool's list and the dashboard show this line).
                math = _pm_keep_math(cur_used, eff_initial, scanned_net)
                blocked = (f"Prusament's total, {_pm_grams(scanned_net)} g, isn't offered: neither way "
                           f"of changing it works. {math['used']['blocked']} {math['left']['blocked']}")
                blocked_fix = _pm_blocked_fix(cur_used, eff_initial, scanned_net)
            else:
                updates['initial_weight'] = scanned_net
                rows.append({"key": "initial_weight", "label": "Total (net)",
                             "current": eff_initial, "scanned": scanned_net,
                             "from": _pm_from(matched.get('initial_weight'), fil.get('weight'))})

    # spool_weight (empty / tare)
    if scanned_tare and scanned_tare > 0:
        if eff_tare is None or abs(scanned_tare - eff_tare) > _PM_WEIGHT_TOL:
            updates['spool_weight'] = scanned_tare
            rows.append({"key": "spool_weight", "label": "Empty spool (tare)",
                         "current": eff_tare, "scanned": scanned_tare,
                         "from": _pm_from(matched.get('spool_weight'), fil.get('spool_weight'),
                                          fil_vendor.get('empty_spool_weight'))})

    if not updates and not blocked:
        return None

    new_initial = updates.get('initial_weight', eff_initial)
    remaining = None
    if new_initial is not None:
        remaining = {
            "current": (eff_initial - cur_used) if eff_initial is not None else None,
            "new": new_initial - cur_used,
        }

    out = {
        "updates": updates,   # never includes used_weight: `keep` says what the apply does
        "rows": rows,
        "used": cur_used,
        "remaining": remaining,
        "blocked": blocked,
    }
    if keep is not None:
        out["keep"] = keep
    if blocked_fix is not None:
        out["blocked_fix"] = blocked_fix
    return out


def _prusament_needles(spool_id, spool_hash):
    """What finds a Prusament spool's own link in a stored product_url (Group 66.3:
    shared by the dashboard scan and Edit Spool's link check).

    The unique spool hash appears either in the PATH form (/spool/<id>/<hash>) the
    physical QR encodes, or in the QUERY form (?spoolId=<hash>) some imports store.
    Match EITHER: the hash is unique per physical spool, so this resolves the exact
    spool whatever the stored URL shape, and never matches a sibling (a sibling
    carries a different hash). Lower-cased: _pm_norm doesn't fold case and stored
    hashes are lowercase hex. A hash-less link (rare, degenerate) can only be matched
    at product-id granularity (the legacy behaviour; it may name the wrong duplicate)."""
    if spool_hash:
        h = str(spool_hash).lower()
        return (f"/spool/{spool_id}/{h}", f"spoolid={h}")
    return (f"/spool/{spool_id}/".lower(),)


def _spools_linked_to(spools, needles):
    """The spools, in list order, whose stored product_url holds one of `needles`."""
    out = []
    for s in spools or []:
        if not isinstance(s, dict):
            continue
        extra = s.get('extra') if isinstance(s.get('extra'), dict) else {}
        pu = _pm_norm(extra.get('product_url'))
        if pu and any(n in pu.lower() for n in needles):
            out.append(s)
    return out


_PRUSAMENT_SPOOL_URL = re.compile(r'prusament\.com/spool/(\d+)(?:/([0-9a-z]+))?', re.IGNORECASE)


@app.route('/api/prusament/linked_spools', methods=['GET'])
def api_prusament_linked_spools():
    """Group 66.3 (Derek's (B)): which spools a Prusament spool's QR is already linked
    to, for Edit Spool's link box, read-only. ?url=<the QR's link>.

    Answers {success, spool_id, spool_hash, spools: [{id, display, archived}]}, by the
    dashboard scan's own rule (_prusament_needles), archived spools included. A link
    that isn't a Prusament spool's answers 400; a spool list FCC couldn't read answers
    502 with words, never an empty list (CLAUDE.md: a read says "couldn't read", never
    "none")."""
    url = str(request.args.get('url') or '').strip()
    m = _PRUSAMENT_SPOOL_URL.search(url)
    if not m:
        return jsonify({"success": False, "msg": "That isn't a Prusament spool's link."}), 400
    spool_id, spool_hash = m.group(1), m.group(2)
    spools, why = spoolman_api.read_spool_list(allow_archived=True)
    if spools is None:
        return jsonify({"success": False, "msg": "FCC couldn't read the spool list from Spoolman, so it couldn't "
                        "check which spool has this QR. Try again in a moment.", "error": why}), 502
    out = []
    for s in _spools_linked_to(spools, _prusament_needles(spool_id, spool_hash)):
        try:
            text = spoolman_api.format_spool_display(s).get('text') or f"#{s.get('id')}"
        except Exception:
            text = f"#{s.get('id')}"
        out.append({"id": s.get('id'), "display": text, "archived": bool(s.get('archived'))})
    return jsonify({"success": True, "spool_id": spool_id, "spool_hash": spool_hash, "spools": out})


def _handle_prusament_url_scan(res):
    """Prusament spool-QR scan (feature/scan-match-pipeline).

    Fetch the spool page via the Prusament parser, then:
      - MATCH an existing spool by its stored extra.product_url (the URL saved
        at import time) -> backfill the PARENT FILAMENT's *blank* temps
        (nozzle/bed min+max) silently. For temps that are present but DIFFER
        from the scan, surface an update suggestion ONLY when the filament has
        no unarchived spools (else quiet-log — don't interrupt active use).
        Also fills blank per-spool Prusament metadata. -> type 'prusament_matched'.
      - NO MATCH -> hand the parsed object back so the UI can pre-fill the Add
        wizard (Stage 3). -> type 'prusament_new'.

    Filament writes go through update_filament_or_raise with a PARTIAL extra —
    update_filament merges against the live record, so siblings survive.
    """
    spool_id = res.get('spool_id')
    spool_hash = res.get('spool_hash')
    url = res.get('url', '')

    # Match FIRST — deciding a match needs only the scanned id/hash vs. stored
    # product_urls, NOT the (slow) prusament.com page fetch. So a no-match
    # "onboard" responds fast (just a Spoolman spool list); the page fetch is
    # deferred to the matched/backfill path and the Add wizard (Stage 3).
    #
    # Match on the spool-UNIQUE hash so a scan resolves to the EXACT physical
    # spool, not the first owned duplicate of the same product (two spools can
    # share a product <id> — e.g. dev #196/#197, both 17705 — and the old
    # product-id-only needle corrected whichever came first). When the scanned
    # URL carried a hash but NO owned spool (incl. archived) matches it we do
    # NOT fall back to a product-id match — that would silently operate on a
    # different physical spool. Instead we onboard (Derek 2026-06-05): an
    # unowned exact spool is a brand-new spool. Only a hash-less scan (rare /
    # degenerate) falls back to product-id granularity. Compared lower-cased
    # because _pm_norm doesn't fold case and stored hashes are lowercase hex.
    # Group 66.3: the needle rule and the match are shared with Edit Spool's link
    # check (/api/prusament/linked_spools), so both read one rule.
    # Group 67.2: a spool list FCC couldn't read is no "not in inventory yet": read
    # as one, scanning the QR of a spool already owned opened the Add wizard to
    # onboard it a second time.
    spools, why = spoolman_api.read_spool_list(allow_archived=True)
    if spools is None:
        msg = ("FCC couldn't read the spool list from Spoolman, so it couldn't tell whether this "
               "Prusament spool is in inventory. Scan it again in a moment.")
        state.add_log_entry(f"⚠️ {html.escape(msg, quote=False)}", "WARNING", "ffaa00")
        state.logger.warning(f"Prusament scan: the spool list couldn't be read: {why}")
        return jsonify({"type": "error", "msg": msg})
    linked = _spools_linked_to(spools, _prusament_needles(spool_id, spool_hash))
    matched = linked[0] if linked else None

    if not matched:
        state.add_log_entry(
            "🆕 Scanned a Prusament spool that isn't in inventory yet — ready to onboard",
            "INFO", "00ccff",
        )
        return jsonify({
            "type": "prusament_new",
            "spool_id": spool_id,
            # Carry the unique hash so onboarding can record the EXACT spool.
            "spool_hash": spool_hash,
            "url": url,
        })

    # Matched — NOW fetch the spool page for its temps.
    parsed = external_parsers.search_external('prusament', url) or []
    if not parsed:
        state.add_log_entry(
            f"⚠️ Matched spool #{matched.get('id')} but couldn't read its Prusament "
            f"page — check the connection",
            "WARNING", "ffaa00",
        )
        # Group 67.5: words the page shows (it had no branch for this answer, so the scan
        # said nothing at all).
        return jsonify({"type": "prusament_url", "status": "fetch_failed", "spool_id": spool_id,
                        "msg": "Couldn't read that spool's Prusament page, so nothing was changed. "
                               "Check the connection and scan it again."})
    obj = parsed[0]
    obj_extra = obj.get('extra') or {}

    sid = matched.get('id')
    fid = (matched.get('filament') or {}).get('id')
    # Re-fetch the filament fresh — the spool's embedded copy can be stale, so it
    # is never used instead. Only the filament itself counts (Group 53 review,
    # r3-5): get_filament handed back a 5xx's JSON body as the filament, every
    # temp read as blank, and the write a moment later overwrote all four set
    # temps, skipping the differing-temps suggestion. Anything else writes
    # nothing, the spool's metadata included, and answers the error the page
    # toasts for 7 s. hub.log has get_filament_answer's line saying what came
    # back (rd-1); the Activity Log line says what the scan did.
    fil, _answered = spoolman_api.get_filament_answer(fid)
    if not (isinstance(fil, dict) and fil.get('id') == fid):
        msg = (f"Couldn't read filament #{fid} from Spoolman, so its temps weren't changed. "
               f"Scan it again in a moment.")
        state.add_log_entry(html.escape(f"⚠️ Prusament scan of spool #{sid}: {msg}", quote=False),
                            "WARNING", "ffaa00")
        return jsonify({
            "type": "prusament_matched", "status": "error",
            "spool_id": sid, "filament_id": fid, "msg": msg,
        })
    fil_extra = fil.get('extra') or {}

    # field -> (current on filament, scanned from parser, is_native_field)
    temp_fields = {
        'settings_extruder_temp': (fil.get('settings_extruder_temp'), obj.get('settings_extruder_temp'), True),
        'settings_bed_temp':      (fil.get('settings_bed_temp'),      obj.get('settings_bed_temp'),      True),
        'nozzle_temp_max':        (fil_extra.get('nozzle_temp_max'),  obj_extra.get('nozzle_temp_max'),  False),
        'bed_temp_max':           (fil_extra.get('bed_temp_max'),     obj_extra.get('bed_temp_max'),     False),
    }
    native_fill, extra_fill, conflicts = {}, {}, []
    for field, (cur, scanned, is_native) in temp_fields.items():
        sc = _pm_norm(scanned)
        if not sc:
            continue  # parser had nothing for this field
        if not _pm_norm(cur):
            (native_fill if is_native else extra_fill)[field] = scanned
        elif _pm_norm(cur) != sc:
            conflicts.append({
                "field": field, "label": _PM_TEMP_LABELS.get(field, field),
                "current": _pm_norm(cur), "scanned": sc, "native": is_native,
            })

    # --- Write the blank-fills (partial extra; update_filament merges) ---
    filled = []
    data = dict(native_fill)
    if extra_fill:
        dirty, _stripped = spoolman_api.compute_dirty_extras(
            fil_extra, extra_fill, system_managed=spoolman_api.SYSTEM_MANAGED_EXTRAS,
        )
        if dirty:
            data['extra'] = dirty
    if data:
        try:
            spoolman_api.update_filament_or_raise(fid, data)
            filled = list(native_fill.keys()) + list((data.get('extra') or {}).keys())
            state.add_log_entry(
                f"🌡️ Backfilled {', '.join(filled)} on filament #{fid} from Prusament scan",
                "SUCCESS", "00ff00",
            )
        except spoolman_api.SpoolmanRejection as e:
            # Group 67.5: the answer in words (no Spoolman address); the line keeps the
            # full text, escaped (the Activity Log draws as HTML).
            state.add_log_entry(
                f"❌ Prusament temp backfill failed for filament #{fid}: {html.escape(str(e), quote=False)}",
                "ERROR", "ff4444",
            )
            return jsonify({
                "type": "prusament_matched", "status": "error",
                "spool_id": sid, "filament_id": fid,
                "msg": (f"Couldn't fill filament #{fid}'s temps from Prusament's page: "
                        f"{spoolman_api.refusal_words(str(e))}"),
            })

    # --- Best-effort refresh of blank per-spool Prusament metadata ---
    pm_fill = {}
    spool_extra = matched.get('extra') or {}
    for k in ('prusament_manufacturing_date', 'prusament_length_m'):
        if _pm_norm(obj_extra.get(k)) and not _pm_norm(spool_extra.get(k)):
            pm_fill[k] = obj_extra.get(k)
    # 23.6 — persist/normalize the scanned URL onto the matched spool's
    # product_url ("save the url to the product link section"). The matcher
    # already required the stored product_url to contain the scanned id/hash,
    # so this UPGRADES a non-canonical shape (query form ?spoolId=<hash>,
    # casing) to the canonical /spool/<id>/<hash> path form. Idempotent: once
    # stored == canonical the differ-guard skips, so no per-scan churn. Gated
    # on a hash (canonical needs it); the matched URL is always a spool-instance
    # URL (it matched the needle), so this never clobbers a deliberately-set
    # product-PAGE link.
    if spool_hash:
        canonical_purl = f"https://prusament.com/spool/{spool_id}/{spool_hash.lower()}"
        # 29.N4 — compare trailing-slash-tolerant. The physical QR encodes the
        # URL WITH a trailing slash (.../<hash>/), which differs from the
        # canonical (no slash) under a bare _pm_norm and fired ONE spurious
        # upgrade write on the first scan of such a spool. rstrip('/') makes an
        # otherwise-canonical stored URL a true no-op (query-form / casing
        # differences still upgrade).
        stored_purl = _pm_norm(spool_extra.get('product_url')).rstrip('/')
        if stored_purl != _pm_norm(canonical_purl):
            pm_fill['product_url'] = canonical_purl
    if pm_fill:
        if spoolman_api.update_spool(sid, {'extra': pm_fill}):
            if 'product_url' in pm_fill:
                state.add_log_entry(
                    f"🔗 Saved the scanned Prusament link to spool #{sid}'s product URL",
                    "INFO", "00ccff",
                )
        else:
            err = spoolman_api.LAST_SPOOLMAN_ERROR or "unknown error"
            state.add_log_entry(
                f"⚠️ Couldn't refresh Prusament metadata on spool #{sid}: {state.esc(err)}",
                "WARNING", "ffaa00",
            )

    # --- Differ-suggest gate: only prompt when no unarchived spools remain ---
    suggest = []
    if conflicts:
        # Group 67.2: a list FCC couldn't read is no "no spool in use": read as one,
        # the scan offered to overwrite the temps of a filament in use. It offers
        # nothing then, and says why.
        siblings, why = spoolman_api.read_filament_spools(fid)
        active = [s for s in (siblings or []) if not s.get('archived')]
        if why:
            state.add_log_entry(
                f"ℹ️ Prusament scan: filament #{fid} has differing temps available, but FCC couldn't "
                f"list its spools ({html.escape(why['words'].rstrip('.'), quote=False)}) — not prompting",
                "INFO", "00ccff",
            )
        elif active:
            state.add_log_entry(
                f"ℹ️ Prusament scan: filament #{fid} has differing temps available, but "
                f"{len(active)} active spool(s) are in use — not prompting",
                "INFO", "00ccff",
            )
        else:
            suggest = conflicts

    # --- L200: propose SPOOL weight-field corrections (confirm-gated) ---
    # Computed only; never auto-applied. The matched overlay shows the
    # before→after (total / tare / recomputed remaining) and the user clicks
    # to commit. A total's correction keeps the used grams (the print history
    # untouched) or, the person's choice, the grams left (Group 66.10: the apply
    # then moves the used weight with the total).
    spool_weight = _compute_prusament_spool_weight_diff(matched, fil, obj)

    return jsonify({
        "type": "prusament_matched",
        "status": "ok",
        "spool_id": sid,
        "filament_id": fid,
        "filament_name": fil.get('name', 'Unknown'),
        "filled": filled,
        "conflicts": suggest,  # frontend (2c) shows the suggest-overlay when non-empty
        "spool_weight": spool_weight,  # L200: weight diff or None
    })


# Group 58: what a scan the audit took answers. The page only redraws its panel. It
# used to be cmd 'clear', which raised "Clear entire Buffer?" behind the audit
# panel whenever a spool was buffered, and that hidden prompt ate every later scan;
# a page guard would still miss the moments after a reload, before its first
# heartbeat says an audit runs.
_AUDIT_SCAN_ANSWER = {"type": "command", "cmd": "audit_scan"}


def _audit_done_answer(ask):
    """Done found spools to park (logic.plan_audit_done). A page that can show the
    question says so on every scan (`audit_ask: true`) and gets it; a page loaded
    before there was one would drop it with no sign, so it hears "reload" and
    nothing moves, as for a page older than Groups 39 and 40's questions."""
    if (request.json or {}).get('audit_ask') is True:
        return jsonify({"type": "audit_done_question",
                         **{key: value for key, value in ask.items() if key != 'status'}})
    msg = "This page is out of date, so Done did nothing. Reload the page (Ctrl+F5) and press Done again."
    state.add_log_entry(f"⚠️ {msg}", "WARNING", "ffaa00")
    return jsonify({"type": "error", "stale_page": True, "msg": msg})


@app.route('/api/audit/park', methods=['POST'])
def api_audit_park():
    """The Yes to Done's question: {audit_id, ids, file_ids, file_where, today}, the
    spools it showed to park, the Extras it showed to file here (Group 58, Derek's
    C3; a page from before that sends none and files none) with where it showed each
    ({id: where}: one that moved since stays where it went), and the page's own date
    (the note's day). Answers logic.park_audit_missing's dict."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    return jsonify(logic.park_audit_missing(data.get('audit_id'), data.get('ids'), today=data.get('today'),
                                            file_ids=data.get('file_ids'), file_where=data.get('file_where')))


@app.route('/api/audit/report', methods=['GET'])
def api_audit_report():
    """An ended audit's report as data, for the report window (Group 58; Derek,
    2026-11-03): ?id=<audit id>, from the 📝 Read the report button on the report's
    Activity Log line (its data-audit-report). Answers logic.audit_report's dict:
    {success: true, report} for one of the last 10 audits, else {success: false, msg}.
    Reads nothing from Spoolman."""
    return jsonify(logic.audit_report(request.args.get('id')))


@app.route('/api/audit/found', methods=['POST'])
def api_audit_found():
    """A tile's press: {audit_id, id, found}. Found with no label read, or back off
    the found list: a person's press, never a scan. Answers logic.audit_mark_found's
    dict."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    return jsonify(logic.audit_mark_found(data.get('audit_id'), data.get('id'), data.get('found')))


@app.route('/api/audit/needs_label', methods=['POST'])
def api_audit_needs_label():
    """A found tile's own 🏷️ (Group 58; Derek, 2026-11-03): {audit_id, id}. Marks that
    spool as needing a label, as the strip's "Needs a label" marks the last found, and
    leaves the last found alone. Answers logic.audit_mark_needs_label's dict; a second
    press takes the mark back through /api/audit/needs_label_undo."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    return jsonify(logic.audit_mark_needs_label(data.get('audit_id'), data.get('id')))


@app.route('/api/audit/needs_label_undo', methods=['POST'])
def api_audit_needs_label_undo():
    """The Last found strip's "undo that", and a found tile's 🏷️ pressed again:
    {audit_id, id}. Answers logic.audit_undo_need_label's dict."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    return jsonify(logic.audit_undo_need_label(data.get('audit_id'), data.get('id')))


def _is_label_read(source, text):
    """A real read of a spool's printed label: an ID: label, at a scanner's speed. A
    typed id, an SPL: label, a bare number, a search card and the legacy picker all
    find a spool, and none of them has read a label."""
    return source == 'barcode' and text.strip().upper().startswith('ID:')


# The page's sources for a spool picked on screen, with no label read: the audit panel's
# 🔎 Find a spool (inv_audit_find.js) and a search card's click (ui_builder.js). Neither
# is 'barcode', so neither is ever a label read (_is_label_read).
AUDIT_FIND_SOURCE = 'audit_find'
SEARCH_CARD_SOURCE = 'search'
# The legacy picker's pick when the scan that opened it was a scanner's read of an old
# label (the ambiguous answer's `old_label`, inv_cmd.js): no label read either, but the
# audit says the spool was found by its old label (Group 69.6b; Claude's check, 2026-12-10).
OLD_LABEL_PICK_SOURCE = 'old_label'


def _is_old_label_read(source, text):
    """A scanner's read of a spool's OLD label: a link to a row of Derek's old
    spreadsheet (logic.sheet_link_row), the only old label there is (Group 69.6b: FCC
    prints no LEG: QR, and a typed LEG: is FCC's own shortcut, read as typing). It is
    no FCC label read, so it confirms nothing; the audit says how the spool was found.
    When the link's row has several spools it opens the legacy picker, and the pick comes
    back as `ID:<n>` with source OLD_LABEL_PICK_SOURCE: the same read, its spool picked from
    the list (Claude's check of the group, 2026-12-10: it read "no label read")."""
    if source == OLD_LABEL_PICK_SOURCE:
        return str(text or '').strip().upper().startswith('ID:')
    return source == 'barcode' and logic.sheet_link_row(text) is not None


def _audit_find_how(source, text):
    """How a spool scan the audit takes found its spool, for the find's Activity Log
    line and `heard` (logic._audit_found_words): None for a real read of its label
    (_is_label_read), "with Find a spool" for a pick in the panel's 🔎 Find a spool
    (source 'audit_find', inv_audit_find.js), "with a search" for a search card's click
    (source 'search', the search panel's), and '' for any other find, which read no
    label either (a typed id, an SPL: label, a bare number, the legacy picker's pick, which
    reads "by its old label" when an old label's read opened the picker).
    Group 58, Derek, 2026-11-03: a find with no label read logged "Found #110 (5 left)",
    the words of a label read; and the two picks on screen shared one source, so a
    search card's click during an audit with the panel hidden read "with Find a spool"."""
    if _is_label_read(source, str(text or '')):
        return None
    if _is_old_label_read(source, text):
        return logic.AUDIT_OLD_LABEL_HOW        # Group 69.6b: "Found #57 by its old label"
    if source == AUDIT_FIND_SOURCE:
        return "with Find a spool"
    if source == SEARCH_CARD_SOURCE:
        return "with a search"
    return ""


REFLAG_BUTTON = ('<button type="button" class="btn btn-sm btn-outline-warning ms-2 py-0 px-1 fcc-reflag-btn" '
                 'data-reflag-type="{kind}" data-reflag-id="{iid}"{registered}>🏷️ {words}</button>')


def _reflag_words(kind, iid):
    """The button's words name what it flags ("Flag #57 again", "Flag filament #12
    again"; Group 69's review, C4): a new Activity Log line moves every line down one,
    and with one button's words for every line a click aimed at #57's flagged #58."""
    return f"Flag #{int(iid)} again" if kind == 'spool' else f"Flag filament #{int(iid)} again"


def _reflag_button(kind, iid, registered=None):
    """The line's 🏷️ Flag … again button. It names its record by its `registered` time
    too (the check of Group 69's review fixes, L7): Spoolman gives a deleted highest id
    to the next record made, so an old line's button for #300 flagged the newer #300,
    and set_flag refuses a record of that number registered at another time. A record
    with no time on it (a test's stand-in) carries none, and is unchecked."""
    reg = ''
    if isinstance(registered, str) and registered.strip():
        reg = f' data-reflag-registered="{html.escape(registered.strip(), quote=True)}"'
    return REFLAG_BUTTON.format(kind=kind, iid=int(iid), words=_reflag_words(kind, iid), registered=reg)


def _label_cleared_words(kind, iid, record):
    """(Activity Log line, toast words) for a label read that cleared a "needs a new
    label" flag. Group 69.6a (Derek, 2026-12-09): a scan still confirms the label,
    as the Label Backlog's own workflow needs (a new label reads ID:57, as the old one
    did), but it says so, names what a new label reads, so a person can tell whether
    the one they scanned is it, and offers Flag it again: the line's button, which
    posts /api/print_queue/set_flag with `say` (inv_backlog.js). The words name the
    label from Spoolman's own fields, so the log line escapes them."""
    fil = (record.get('filament') if kind == 'spool' else record) if isinstance(record, dict) else None
    reads = labels_csv.label_words(fil, swatch=(kind == 'filament'))
    noun = "Spool" if kind == 'spool' else "Filament"
    what = "label" if kind == 'spool' else "label and sample"
    said = (f"Confirmed {noun} #{iid}'s {what}, so its “needs a new label” flag is cleared. "
            f"A new label reads “{reads}”.")
    button = _reflag_words(kind, iid)
    registered = record.get('registered') if isinstance(record, dict) else None
    log = (f"🏷️ {state.esc(said)} If the one you scanned doesn't, press {button}."
           + " " + _reflag_button(kind, iid, registered))
    toast = f"{said} If the one you scanned doesn't, press 🏷️ {button} on its Activity Log line."
    return log, toast


def _label_unsure_parts(kind, iid, err, flagged, archived=False, registered=None):
    """(sentence, the line's tail, the toast's tail or None) for a label read whose
    write's answer was lost and that FCC couldn't read back (Group 69's review, C2): it
    may have confirmed the label, and cleared a "needs a new label" flag with it,
    unseen. A flagged one offers its Flag again button, and its toast says so; one with
    no status had no reprint to lose, so its line is all. The sentence holds Spoolman's
    words, never its address, and is escaped where it is logged; the tails are FCC's own
    words (the line's holds its button's HTML). An archived spool's words promise no
    list: the Label Backlog lists spools in stock only (the check of the review's fixes,
    L5, C3's class)."""
    noun = "Spool" if kind == 'spool' else "Filament"
    # No error text at all (a stand-in's None): no reason is made up for it.
    why = f" ({spoolman_api.refusal_words(err).rstrip('.')})" if err else ""
    said = f"FCC couldn't tell whether {noun} #{iid}'s label was confirmed{why}."
    if not flagged:
        return said, "Scan it again to confirm it.", None
    button = _reflag_words(kind, iid)
    keep = "" if archived else " to keep it in the Label Backlog"
    tail = (f"If it was, its “needs a new label” flag is cleared: press {button}{keep} "
            f"if the label you scanned is the old one.")
    return (said, f"{tail} {_reflag_button(kind, iid, registered)}",
            tail.replace(f'press {button}', f'press 🏷️ {button} on its Activity Log line'))


# The toast an unsure label confirm left on this thread (Group 69's review): its scan's
# answer takes it from here, so the toast names the error that write saw, never
# LAST_SPOOLMAN_ERROR read again later (another request's write can replace it).
_LABEL_UNSURE = threading.local()


def _take_label_unsure_toast():
    """The toast words the last unsure label confirm on this thread left, once."""
    toast = getattr(_LABEL_UNSURE, 'toast', None)
    _LABEL_UNSURE.toast = None
    return toast


def _label_write_unsure(kind, iid, err, flagged, read_back, archived=False, registered=None):
    """After a label confirm's write reported failure: 'landed' (a read-back shows the
    label confirmed: its answer was lost), 'unsure' (its answer was lost and FCC can't
    tell yet; said here, with Flag again for a flagged one) or None (it wrote nothing:
    a refusal Spoolman answered, FCC's own, or one never sent). Group 69's review, C2: a
    lost answer read as a refusal, though the flag was cleared unseen. The check of its
    fixes, L2: a read-back that still shows the old status can't say the write failed
    either, as Spoolman can hold a write on its database past FCC's timeout while it
    answers reads; read as a failure, it landed later with no line and no button.
    `read_back` reads the record ((record, answered))."""
    _LABEL_UNSURE.toast = None
    if not spoolman_api.write_may_have_landed(err):
        return None
    rec, _answered = read_back()
    if isinstance(rec, dict) and rec.get('id') is not None:
        if spoolman_api.label_flag(rec.get('extra')) is False:
            state.logger.warning(f"{kind} #{iid}: its label confirm landed, though its answer was lost: {err or 'no error text'}")
            return 'landed'
        state.logger.warning(f"{kind} #{iid}: its label confirm's answer was lost, and a read-back still shows "
                             f"its old status, so it may land yet: {err or 'no error text'}")
    else:
        state.logger.warning(f"{kind} #{iid}: FCC couldn't tell whether its label confirm landed: {err or 'no error text'}")
    said, line_tail, toast_tail = _label_unsure_parts(kind, iid, err, flagged, archived, registered)
    state.add_log_entry(f"⚠️ {state.esc(said)} {line_tail}", "WARNING", "ffaa00")
    _LABEL_UNSURE.toast = f"{said} {toast_tail}" if toast_tail else None
    return 'unsure'


def _verify_spool_label(sid, data, source, text, quiet=False):
    """A real label read confirms the label: 'verified', 'cleared' (Group 69.6a: it
    was flagged for a new label, which this read cleared, said in a WARNING line
    with Flag #57 again), 'failed' (Spoolman said no, with an ERROR line), 'unsure'
    (Group 69's review, C2: its answer was lost and FCC couldn't read it back, said
    in a WARNING line), 'already' (it was confirmed before this read), or None when
    this wasn't a label read. A write whose answer was lost and that landed counts.
    `quiet` logs only a flip: an audit walks a shelf, and the log keeps 50 lines.
    `data` is the spool's record."""
    if not _is_label_read(source, text):
        return None
    extra = data.get('extra', {})
    flagged = spoolman_api.label_flag(extra) is True
    raw_flag = extra.get('needs_label_print')
    # Tri-state: True = needs print, False = positively verified,
    # null/missing = unknown (legacy record predating the feature,
    # or a record created via a path that didn't auto-flag).
    # A valid scan should verify both True AND null states — only
    # an explicit False is treated as "already verified" and
    # short-circuits the flag flip.
    already_verified = (
        raw_flag is False or raw_flag == 'false' or raw_flag == 'False'
    )
    if already_verified:
        # L128 follow-up (2026-05-15): toast-only ack felt
        # noisier than the log line it replaced, so revert
        # to writing to the Activity Log. The log is bounded
        # at 50 entries server-side and the user can pause
        # it via the click-to-pause indicator — both better
        # mitigations for blind-scan volume than a 1.5s
        # toast for every scan.
        if not quiet:
            state.add_log_entry(f"ℹ️ Spool #{sid} already verified", "INFO", "00ccff")
        return 'already'
    extra['needs_label_print'] = False
    landed = bool(spoolman_api.update_spool(sid, {'extra': extra}))
    raw_err = spoolman_api.LAST_SPOOLMAN_ERROR
    err = raw_err or "unknown error"
    if not landed:
        lost = _label_write_unsure('spool', sid, raw_err, flagged, lambda: spoolman_api.get_spool_answer(sid),
                                   archived=bool(data.get('archived')), registered=data.get('registered'))
        if lost == 'unsure':
            return 'unsure'
        landed = lost == 'landed'
    if landed:
        if flagged:
            state.add_log_entry(_label_cleared_words('spool', sid, data)[0], "WARNING", "ffaa00")
            return 'cleared'
        state.add_log_entry(f"✔️ Spool #{sid} Label Verified", "SUCCESS", "00ff00")
        return 'verified'
    # Surface the actual Spoolman rejection body so the
    # user can see WHY (Phase B fix). Without this, the
    # 2026-04-27 outage stayed undiagnosed for hours.
    state.add_log_entry(
        f"❌ Failed to verify Spool #{sid} label: {html.escape(str(err), quote=False)}", "ERROR", "ff4444"
    )
    return 'failed'


def _audit_old_label_note(sid, source, text):
    """Group 69.6b (Derek's call 2, (c): "Say it, write nothing"): a spool the audit took
    by a scanner's read of its old label is noted so (`found_by`), so the panel says
    "found by its old label" where it said "no label read". Nothing is written. A real
    label read of the same spool, before or after, wins (_audit_label_check)."""
    if not _is_old_label_read(source, text):
        return
    found_by = state.AUDIT_SESSION.setdefault('found_by', {})
    if found_by.get(str(sid)) != logic.AUDIT_FOUND_BY_LABEL:
        found_by[str(sid)] = logic.AUDIT_FOUND_BY_OLD_LABEL


def _audit_label_check(sid, source, text):
    """A spool scan the audit took (Group 58.2). A real label read confirms only a
    MISSING status, Derek's rule (b): a flag stays up and the panel says so, so a walk
    along a shelf can't clear its reprint reminders, and a confirmed label writes
    nothing. A spool marked in this audit is skipped, so a double read of its label
    can't clear the mark.

    The spool stays found whatever happens here: the answer is a sentence for the
    scanner when the check couldn't be done, else None."""
    if not _is_label_read(source, text):
        return None
    session = state.AUDIT_SESSION
    session.setdefault('found_by', {})[str(sid)] = logic.AUDIT_FOUND_BY_LABEL
    if str(sid) in (session.get('label_flagged') or {}):
        return None
    try:
        data, _answered = spoolman_api.get_spool_answer(sid)
        if not isinstance(data, dict) or data.get('id') is None:   # a 404's body is a truthy dict
            msg = f"Found #{sid}, but FCC couldn't read its label status."
            state.add_log_entry(f"❌ {msg}", "ERROR", "ff4444")
            return msg
        status = spoolman_api.label_flag(data.get('extra'))
        logic.audit_label_status(sid, status)
        if status is True:
            return None
        verdict = _verify_spool_label(sid, data, source, text, quiet=True)
        if verdict == 'failed':
            return f"Found #{sid}, but its label couldn't be confirmed: the Activity Log says why."
        if verdict == 'unsure':
            return f"Found #{sid}, but FCC couldn't tell whether its label was confirmed: the Activity Log says why."
        logic.audit_label_status(sid, False)
        return None
    except Exception as e:
        state.logger.error(f"Audit label check for spool {sid} failed: {e}")
        msg = f"Found #{sid}, but its label check failed."
        state.add_log_entry(f"❌ {msg}", "ERROR", "ff4444")
        return msg


@app.route('/api/identify_scan', methods=['POST'])
def api_identify_scan():
    text = request.json.get('text', '')
    source = request.json.get('source', '')
    res = logic.resolve_scan(text)

    # Group 58: BEFORE anything below refreshes the timestamp, so a scan after 30
    # idle minutes finds no session instead of reviving the one nobody was at.
    logic.check_audit_idle_timeout()

    # Group 58: a page says which audit it believed in as the scan was read
    # (`audit_seen`). Gone, the scan was meant for that audit: with nothing here it
    # would fall through to the normal paths, and a slot label would load the
    # buffered spool. A page from before the release sends nothing: no check.
    if logic.audit_seen_gone(request.json.get('audit_seen')):
        _msg = f"The audit has ended, so {text} did nothing. Scan it again if you meant it."
        state.add_log_entry(f"⚠️ {html.escape(_msg, quote=False)}", "WARNING", "ffaa00")
        return jsonify({"type": "audit_gone", "msg": _msg})

    # Group 58: above both session gates, because resolve_scan reads any text holding
    # CMD:CANCEL as cancel. Outside a session a closed dialog's QR is as harmless as
    # ever; in one it would end the session (logic.is_closed_dialogs_cancel).
    if (res and res.get('type') == 'command' and res.get('cmd') == 'cancel'
            and (state.AUDIT_SESSION.get('active') or state.BULK_MOVE_SESSION.get('active'))
            and logic.is_closed_dialogs_cancel(text)):
        _msg = "That cancel QR belongs to a dialog that has closed — ignored"
        state.add_log_entry(f"⚠️ {_msg}", "WARNING", "ffaa00")
        return jsonify({"type": "error", "msg": _msg})

    if res and res.get('type') == 'command' and res.get('cmd') == 'audit':
        if state.AUDIT_SESSION.get('active'):
            # 27.5 — re-scanning CMD:AUDIT mid-audit must NOT silently
            # reset_audit() and wipe in-progress scanned/expected/rogue state.
            # No-op: refresh the idle watchdog and tell the user an audit is
            # already running (they end it explicitly via CMD:CANCEL/CMD:DONE).
            state.AUDIT_SESSION['last_activity_ts'] = time.time()
            state.add_log_entry(
                "🕵️‍♀️ Audit already in progress — scan a Location to continue, "
                "or CMD:CANCEL to end.", "INFO", "ff00ff")
            return jsonify(_AUDIT_SCAN_ANSWER)
        # L298 Phase 2 — audit and bulk move are mutually exclusive scan modes
        # (they share CMD:DONE / CMD:CANCEL, and this audit gate runs FIRST, so
        # an audit started over an armed bulk move would leave the bulk session
        # unreachable — and on audit end it would silently swallow the next
        # location scan as its DESTINATION). Refuse instead.
        if state.BULK_MOVE_SESSION.get('active'):
            _msg = ("A bulk move is armed — commit or cancel it before "
                    "starting an audit.")
            state.add_log_entry(f"⚠️ {_msg}", "WARNING", "ffaa00")
            return jsonify({"type": "error", "msg": _msg})
        state.reset_audit()
        state.AUDIT_SESSION['active'] = True
        state.AUDIT_SESSION['audit_id'] = logic.new_audit_id()
        state.AUDIT_SESSION['last_activity_ts'] = time.time()
        state.add_log_entry("🕵️‍♀️ <b>AUDIT MODE STARTED</b>", "INFO", "ff00ff")
        # Set the expiry expectation here too, so the log and the panel agree
        # (mirrors the bulk-move arm lines, L298 Phase 3).
        state.add_log_entry(
            f"Scan a Location label to begin checking. (Clears itself after "
            f"{state.AUDIT_IDLE_TIMEOUT_SECONDS // 60} min idle.)", "INFO")
        return jsonify(_AUDIT_SCAN_ANSWER)

    if state.AUDIT_SESSION.get('active'):
        # Refresh the watchdog timestamp on every audit-mode scan so the
        # idle-timeout in logic.check_audit_idle_timeout() only fires after a
        # real abandonment. Updating BEFORE process_audit_scan so an
        # explicit CMD:DONE/CMD:CANCEL still ends the session cleanly.
        state.AUDIT_SESSION['last_activity_ts'] = time.time()
        # Group 58: a legacy label several spools share skips the audit: its
        # picker opens over the panel, and its pick comes back here as ID:<n>.
        if not (res and res.get('type') == 'ambiguous'):
            audit_res = logic.process_audit_scan(res, how=_audit_find_how(source, text))
            # 28.C2 — propagate an audit-scan error to the scanner UI (the frontend
            # toasts res.type=='error') instead of leaving the failure in the
            # Activity Log only.
            if isinstance(audit_res, dict) and audit_res.get('status') == 'error':
                return jsonify({
                    "type": "error",
                    "msg": audit_res.get('msg') or "Scan not allowed during audit.",
                })
            if isinstance(audit_res, dict) and audit_res.get('status') == 'ask':
                return _audit_done_answer(audit_res)
            answer = dict(_AUDIT_SCAN_ANSWER)
            if isinstance(audit_res, dict) and audit_res.get('audit_ended'):
                answer['audit_ended'] = audit_res['audit_ended']
            # A Done that ended the audit with no question carries its report as
            # data, for the window that opens where the panel was (Derek, 2026-11-03).
            if isinstance(audit_res, dict) and audit_res.get('report'):
                answer['report'] = audit_res['report']
            if isinstance(audit_res, dict) and audit_res.get('said'):
                answer['said'] = audit_res['said']
                if audit_res.get('said_type'):
                    answer['said_type'] = audit_res['said_type']
            # What a location or spool scan did, in a sentence: a hidden panel can't
            # show it, and every scan outcome is owed a toast.
            if isinstance(audit_res, dict) and audit_res.get('heard'):
                answer['heard'] = audit_res['heard']
            # Group 58.2: the gate used to answer before the label check, so an ID:
            # scan in an audit confirmed nothing. `warning` is the page's 7 s toast.
            if res and res.get('type') == 'spool':
                trouble = _audit_label_check(res.get('id'), source, text)
                if trouble:
                    answer['warning'] = trouble
                _audit_old_label_note(res.get('id'), source, text)
            return jsonify(answer)

    # Group 58.2: "Needs a label" means the last spool an audit found, so with no
    # audit running it means nothing. Above the bulk gates, which would call it a
    # scan out of place.
    if res and res.get('type') == 'command' and res.get('cmd') == 'needlabel':
        _msg = "No audit is running, so nothing was marked: \"Needs a label\" works during an audit."
        state.add_log_entry(f"⚠️ {html.escape(_msg, quote=False)}", "WARNING", "ffaa00")
        return jsonify({"type": "error", "msg": _msg})
    # Group 58 (Derek, 2026-11-03, A1): a tile's QR (CMD:FOUND:<audit id>:<spool id>)
    # names a spool on its audit's list, so with no audit running it marks nothing.
    # Here for the same reason as the line above.
    if res and res.get('type') == 'command' and res.get('cmd') == 'found':
        _msg = "No audit is running, so nothing was marked: a tile's QR works only during its audit."
        state.add_log_entry(f"⚠️ {html.escape(_msg, quote=False)}", "WARNING", "ffaa00")
        return jsonify({"type": "error", "msg": _msg})

    # --- L298 Phase 2: CMD:BULKMOVE start interceptor ----------------------
    # Mirrors the audit pattern: the START command is handled BEFORE the
    # active-session gate; CMD:DONE / CMD:CANCEL fall THROUGH the gate into
    # process_bulk_move_scan. Re-scanning CMD:BULKMOVE mid-session must NOT
    # reset an already-captured source (the audit 27.5 guard, cloned).
    if res and res.get('type') == 'command' and res.get('cmd') == 'bulkmove':
        # Feature gate (2026-10-13): never arm a session, or refresh a stale
        # one's idle watchdog, on an install where Bulk Moves is off.
        if not _bulk_moves_enabled():
            return _bulk_moves_off_scan_answer()
        if state.BULK_MOVE_SESSION.get('active'):
            state.BULK_MOVE_SESSION['last_activity_ts'] = time.time()
            state.add_log_entry(
                "🔀 Bulk move already in progress — scan a location, "
                "CMD:DONE to commit, or CMD:CANCEL to bail.", "INFO", "00d4ff")
            return jsonify({"type": "command", "cmd": "clear"})
        _ok, _why = logic.can_start_bulk_move()
        if not _ok:
            state.add_log_entry(f"⚠️ {_why}", "WARNING", "ffaa00")
            return jsonify({"type": "error", "msg": _why})
        logic.start_bulk_move_session()
        return jsonify({"type": "command", "cmd": "clear"})

    if state.BULK_MOVE_SESSION.get('active'):
        # Feature gate (2026-10-13): with the flag off, an armed session (left
        # from before the flag was turned off) answers ONLY CMD:CANCEL, so it
        # can always be cleared. A location scan used to set its destination
        # and a scanned CMD:DONE (the deck's COMMIT QR) used to commit it.
        if not _bulk_moves_enabled() and not (
                res and res.get('type') == 'command' and res.get('cmd') == 'cancel'):
            return _bulk_moves_off_scan_answer()
        # Refresh the watchdog BEFORE delegating so an explicit CMD:DONE /
        # CMD:CANCEL can't race the idle timeout (same reasoning as audit).
        state.BULK_MOVE_SESSION['last_activity_ts'] = time.time()
        bulk_res = logic.process_bulk_move_scan(res)
        if isinstance(bulk_res, dict) and bulk_res.get('status') == 'error':
            return jsonify({
                "type": "error",
                "msg": bulk_res.get('msg') or "Scan not allowed during a bulk move.",
            })
        if isinstance(bulk_res, dict) and bulk_res.get('status') == 'warning':
            # Group 41.5: a commit that couldn't be verified with Spoolman.
            return jsonify({"type": "command", "cmd": "clear", "warning": bulk_res.get('msg')})
        return jsonify({"type": "command", "cmd": "clear"})

    if not res: return jsonify({"type": "unknown"})

    # Item 3.6 — multiple spools share this legacy id. Surface the
    # candidate list to the UI so the user can disambiguate rather than
    # silently auto-picking. The picker either re-submits with an
    # explicit `ID:NNN` (continues normal flow) or queues a new label
    # for the chosen spool (helps unwind the ambiguity over time).
    if res['type'] == 'ambiguous':
        state.add_log_entry(
            f"⚠️ Legacy ID {html.escape(str(res.get('legacy_id', '?')), quote=False)} matches "
            f"{len(res.get('candidates') or [])} spools — pick one to continue",
            "WARNING", "ffaa00",
        )
        return jsonify({
            "type": "ambiguous",
            "legacy_id": res.get('legacy_id'),
            "candidates": res.get('candidates') or [],
            # A scanner's read of an old label (Group 69.6b): the page sends the pick as
            # one (OLD_LABEL_PICK_SOURCE), so an audit says how the spool was found.
            "old_label": _is_old_label_read(source, text),
        })

    if res['type'] == 'location':
        lid = res['id']
        # Read strictly (Group 42 review): a Spoolman blip answered "0 items", and
        # eject mode then called a loaded toolhead empty and pointed at an Unbind.
        # A failed read says so (`contents_error`) instead of looking empty.
        try:
            items = spoolman_api.get_spools_at_location_detailed_strict(lid)
        except Exception as e:
            why = f"couldn't read {lid} from Spoolman ({e})"
            state.add_log_entry(f"⚠️ 🔎 {lid}: {state.esc(why)}", "WARNING", "ffaa00")
            return jsonify({"type": "location", "id": lid, "display": f"LOC: {lid}",
                            "contents": [], "contents_error": why})
        state.add_log_entry(f"🔎 {lid}: {len(items)} item(s)")
        return jsonify({"type": "location", "id": lid, "display": f"LOC: {lid}", "contents": items})
        
    if res['type'] == 'spool':
        sid = res['id']
        # Group 67.1: why a read gave no spool is asked right after it (read_outcome).
        spoolman_api.forget_read_outcomes()
        data = spoolman_api.get_spool(sid)
        label_already_verified = False  # response flag — see L128 at _verify_spool_label
        if data:
            # Before the check, which writes the record's own extra over.
            was_flagged = spoolman_api.label_flag(data.get('extra')) is True
            verdict = _verify_spool_label(sid, data, source, text)
            label_already_verified = verdict == 'already'

            info = spoolman_api.format_spool_display(data)
            
            # Ensure ghost and slot location logic is provided directly in buffer payloads
            sloc = str(data.get('location', '')).strip()
            extra = data.get('extra', {})
            is_ghost = False
            p_source = str(extra.get('physical_source', '')).strip().replace('"', '')
            if locations_db.is_lost_trail(p_source):
                p_source = ''   # Group 69.4: Unknown is no trail, so no "at UNKNOWN" card
            if p_source and sloc.upper() != p_source.upper():
                is_ghost = True
            ghost_slot = str(extra.get('physical_source_slot', '')).strip('"')
            
            final_slot = info.get('slot', '')
            if is_ghost and ghost_slot:
                final_slot = ghost_slot

            answer = {
                "type": "spool",
                "id": int(sid),
                "display": info['text'],
                "color": info['color'],
                "color_direction": info.get("color_direction", "longitudinal"),
                "remaining_weight": data.get("remaining_weight"),
                "details": info.get("details", {}),
                "archived": data.get("archived", False),
                "location": p_source if is_ghost else sloc,
                "is_ghost": is_ghost,
                "slot": final_slot,
                "deployed_to": sloc if is_ghost else None,
                "label_already_verified": label_already_verified
            }
            # Group 69.6a: a label read cleared its "needs a new label" flag; the page
            # toasts these words for 7 s (its Activity Log line has Flag it again).
            if verdict == 'cleared':
                answer['label_cleared'] = _label_cleared_words('spool', sid, data)[1]
            elif verdict == 'unsure' and was_flagged:
                # Group 69's review, C2: it may have cleared the flag; the same toast says
                # so, naming the error its write saw (_take_label_unsure_toast).
                answer['label_cleared'] = _take_label_unsure_toast()
            # Group 58, section 8: a lost spool has turned up. It joins the buffer
            # as any scanned spool does, so the next scan says where it goes; the
            # page toasts `lost_msg` for 7 s. (In an audit it is an Extra.)
            lost = spoolman_api.audit_lost_from(sloc, extra)
            archived_now = str(data.get('archived')).strip().lower() == 'true'
            if lost:
                answer['lost_from'] = lost
                answer['lost_msg'] = spoolman_api.audit_turned_up_msg(int(sid), lost, archived=archived_now)
                state.add_log_entry(f"❓ {html.escape(answer['lost_msg'], quote=False)}", "WARNING", "ffaa00")
            elif archived_now and locations_db.names_unknown(sloc):
                # The check of Group 69's review fixes (W1): one put at Unknown by hand
                # has no audit's note, and written off from the Unknown list it was
                # filed by the next place label still archived at 0 g, unsaid.
                answer['lost_msg'] = spoolman_api.audit_turned_up_msg(int(sid), None, archived=True)
                state.add_log_entry(f"❓ {html.escape(answer['lost_msg'], quote=False)}", "WARNING", "ffaa00")
            return jsonify(answer)

        # Group 67.1: a read that reached no spool (a 5xx, an auth proxy's 401, a body
        # FCC can't read, no answer) is no deleted spool: it says so, and the scan did
        # nothing (no label written, no buffer card). Only Spoolman's 404 is "not found".
        if spoolman_api.couldnt_read('spool', sid):
            msg = (f"Couldn't read spool #{sid} from Spoolman, so the scan did nothing. "
                   "Scan it again in a moment.")
            state.add_log_entry(f"❌ {html.escape(msg, quote=False)}", "WARNING", "ffaa00")
            return jsonify({"type": "error", "msg": msg})

        # 27.10 — unknown/deleted spool id (get_spool -> None): the branch above
        # was skipped, so return a renderable scan-failure payload (the frontend
        # toasts res.type=='error') + a WARNING log, instead of falling through
        # to the bare resolver dict {'type':'spool','id':N} the UI can't render.
        state.add_log_entry(
            f"❌ Spool #{sid} not found (deleted or unknown id) — scan dropped",
            "WARNING", "ffaa00")
        return jsonify({"type": "error", "msg": f"Spool #{sid} not found"})

    if res['type'] == 'filament':
        fid = res['id']
        spoolman_api.forget_read_outcomes()
        data = spoolman_api.get_filament(fid)
        label_already_verified = False  # response flag — see L128 (spool branch)
        label_cleared = None            # Group 69.6a: the toast's words, when a read cleared a flag
        if data:
            if source == 'barcode' and text.strip().upper().startswith('FIL:'):
                extra = data.get('extra', {})
                raw_flag = extra.get('needs_label_print')
                flagged = spoolman_api.label_flag(extra) is True   # Group 69.6a
                # Tri-state semantics — see spool branch above for rationale.
                already_verified = (
                    raw_flag is False or raw_flag == 'false' or raw_flag == 'False'
                )
                if not already_verified:
                    extra['needs_label_print'] = False
                    # L17 — a physical FIL: label exists on a swatch, so
                    # the sample must have been printed too. Confirm both
                    # in a pair so users don't have to maintain
                    # sample_printed separately. The Activity Log line
                    # already advertised "Label & Sample Verified"; the
                    # code now matches the message.
                    extra['sample_printed'] = True
                    landed = bool(spoolman_api.update_filament(fid, {'extra': extra}))
                    raw_err = spoolman_api.LAST_SPOOLMAN_ERROR
                    err = raw_err or "unknown error"
                    lost = None
                    if not landed:
                        # Group 69's review, C2: update_filament reads a lost answer back
                        # (67.3); one it couldn't settle may have cleared the flag.
                        lost = _label_write_unsure('filament', fid, raw_err, flagged,
                                                   lambda: spoolman_api.get_filament_answer(fid),
                                                   registered=data.get('registered'))
                        landed = lost == 'landed'
                    if lost == 'unsure':
                        if flagged:
                            label_cleared = _take_label_unsure_toast()
                    elif landed:
                        if flagged:
                            # Group 69.6a: FIL: follows ID: (Derek, 2026-12-09).
                            _log, label_cleared = _label_cleared_words('filament', fid, data)
                            state.add_log_entry(_log, "WARNING", "ffaa00")
                        else:
                            state.add_log_entry(f"✔️ Filament #{fid} Label & Sample Verified", "SUCCESS", "00ff00")
                    else:
                        # Surface Spoolman rejection body — Item 6 regression
                        # for FIL:126 silent-fail. The error its own write saw (the check
                        # of Group 69's review fixes, L4): read again after the read-back,
                        # LAST_SPOOLMAN_ERROR could name another request's.
                        state.add_log_entry(
                            f"❌ Failed to verify Filament #{fid} label: {state.esc(err)}", "ERROR", "ff4444"
                        )
                else:
                    # L128 follow-up (2026-05-15): see spool branch — reverted
                    # to Activity Log entry. Response flag still emitted in case
                    # any future surface needs the signal, but the toast on the
                    # frontend has been removed.
                    state.add_log_entry(f"ℹ️ Filament #{fid} already verified", "INFO", "00ccff")
                    label_already_verified = True

            name = data.get('name', 'Unknown Filament')
            answer = {"type": "filament", "id": int(fid), "display": name, "label_already_verified": label_already_verified}
            if label_cleared:
                answer['label_cleared'] = label_cleared
            return jsonify(answer)

        # Group 67.1: as the spool branch, a read that reached no filament is said so.
        if spoolman_api.couldnt_read('filament', fid):
            msg = (f"Couldn't read filament #{fid} from Spoolman, so the scan did nothing. "
                   "Scan it again in a moment.")
            state.add_log_entry(f"❌ {html.escape(msg, quote=False)}", "WARNING", "ffaa00")
            return jsonify({"type": "error", "msg": msg})

        # 27.10 — unknown/deleted filament id (get_filament -> None): same
        # renderable scan-failure contract as the spool branch, instead of
        # falling through to the bare {'type':'filament','id':N} resolver dict
        # (which the UI would try to open as a real filament).
        state.add_log_entry(
            f"❌ Filament #{fid} not found (deleted or unknown id) — scan dropped",
            "WARNING", "ffaa00")
        return jsonify({"type": "error", "msg": f"Filament #{fid} not found"})

    if res['type'] == 'prusament_url':
        return _handle_prusament_url_scan(res)

    # --- SLOT ASSIGNMENT (Phase 1) ---
    # LOC:X:SLOT:Y scans mean "drop the buffered spool into slot Y of location X".
    # perform_smart_move already handles auto-eject, container_slot, physical_source,
    # and the Filabridge map_toolhead notification when the target is a printer.
    if res.get('type') == 'assignment':
        target = str(res.get('location', '')).strip().upper()
        slot = str(res.get('slot', '')).strip()
        # Group 67.6 (C12): read as resolve_scan reads it. A file FCC couldn't read
        # answered an HTML 500 (one that isn't valid JSON) or "invalid target" for
        # a place that exists (one the disk refused: it read as no locations), and
        # a hand-edited row with no LocationID raised out of the map below.
        loc_list, loc_unread = locations_db.load_locations_checked()
        if loc_list is None:
            state.logger.warning(f"Slot scan {target}:SLOT:{slot}: couldn't read the "
                                 f"locations file: {loc_unread}")
            state.add_log_entry(
                f"⚠️ Slot scan <b>{html.escape(target, quote=False)}</b> slot "
                f"{html.escape(slot, quote=False)} did nothing: FCC couldn't read the "
                f"locations file.", "WARNING", "ffaa00")
            return jsonify({"type": "error", "msg": logic.LOCATIONS_UNREAD_SLOT_SCAN})
        loc_info_map = {row['LocationID'].upper(): row for row in loc_list}
        tgt_info = loc_info_map.get(target)

        # Validate target exists and is a container type.
        # L271 Phase 3: "Printer" is a valid slot target — a dual-role printer
        # like the Core One IS its own single deploy slot (Type:"Printer",
        # Max Spools "1"). Without this, LOC:CORE1:SLOT:1 scans would 400.
        # Group 53 review (rb-6): the Types are locations_db's, read as the scan
        # runs (a copy kept here refused a head Type added to TOOLHEAD_TYPES). The
        # row's Type is compared as the row holds it, untrimmed, as the move engine
        # compares it (logic._holds_one_spool, its dryer branch): a padded Type is
        # refused here rather than reaching an engine that would misread it, e.g.
        # file a spool on a padded head row as a plain place without unloading the
        # one on it. One trimmed Type read for every door is a follow-up.
        container_types = locations_db.TOOLHEAD_TYPES | {locations_db.DRYER_BOX_TYPE,
                                                         locations_db.PRINTER_ROW_TYPE}
        tgt_type = tgt_info.get('Type') if tgt_info else None
        if not tgt_info or tgt_type not in container_types:
            found_type = tgt_info.get('Type') if tgt_info else 'missing'
            state.add_log_entry(
                f"❌ Slot scan target <b>{state.esc(target)}</b> invalid (type={state.esc(found_type)}) — scan dropped",
                "ERROR", "ff0000"
            )
            return jsonify({
                "type": "assignment",
                "action": "assignment_bad_target",
                "location": target, "slot": slot,
                "found_type": found_type,
            }), 400

        # Validate slot is within Max Spools range.
        try:
            max_slots = int(str(tgt_info.get('Max Spools', '0')).strip() or '0')
        except ValueError:
            max_slots = 0
        try:
            slot_num = int(slot)
        except ValueError:
            slot_num = 0
        if max_slots > 0 and (slot_num < 1 or slot_num > max_slots):
            state.add_log_entry(
                f"❌ Slot <b>{state.esc(slot)}</b> out of range for {state.esc(target)} (has {max_slots} slots) — scan dropped",
                "ERROR", "ff0000"
            )
            return jsonify({
                "type": "assignment",
                "action": "assignment_bad_slot",
                "location": target, "slot": slot,
                "max_slots": max_slots,
            }), 400

        # Pull the first spool off the buffer.
        # Note: if the buffer is empty, the frontend treats the scan as a
        # "pickup" request (read slot contents and put them in the buffer).
        # That path emits its own log entry on success, so we don't add one
        # here — otherwise every pickup would generate a misleading warning.
        buffer = getattr(state, 'GLOBAL_BUFFER', []) or []
        # Group 46 review — a caller that NAMED the spool (the Quick-Swap deposit
        # confirm, `spool_id`) gets exactly that spool. GLOBAL_BUFFER is only the
        # replica the client persists asynchronously, so its first entry can be a
        # different spool by the time the user presses Yes. A scan names no spool
        # and keeps the buffer's first.
        named = request.json.get('spool_id')
        if named not in (None, ''):
            try:
                named_id = int(str(named).replace('ID:', '').strip())
            except (TypeError, ValueError):
                named_id = 0
            if named_id <= 0:
                state.add_log_entry(
                    f"❌ Load into <b>{state.esc(target)}:SLOT:{slot}</b> refused — bad spool id {named!r}",
                    "ERROR", "ff4444")
                return jsonify({
                    "type": "assignment",
                    "action": "assignment_failed",
                    "location": target, "slot": slot,
                    "msg": f"bad spool id {named!r}",
                }), 400
            first_spool = {"id": named_id}
        else:
            first_spool = next((item for item in buffer if isinstance(item, dict) and item.get('id')), None)
        if not first_spool:
            return jsonify({
                "type": "assignment",
                "action": "assignment_no_buffer",
                "location": target, "slot": slot,
            }), 200

        spool_id = int(first_spool['id'])
        # Group 51 review (engine-3): a screen that showed this slot EMPTY (the
        # Quick-Swap DEPOSIT tile) says so (`shown_empty: true`): a multi-slot
        # box's slot then goes as `picked_slot`, filled only while it is still
        # free, never unseating a spool filed there since the tile was drawn. A
        # blind scan of a slot's label sends nothing: an explicit slot, as
        # always. A single-slot box keeps its own slot-1 rule either way. The
        # Type as the check above read it, as the row holds it (untrimmed): a
        # padded box was refused there and never gets here.
        shown_empty = ((request.json or {}).get('shown_empty') is True
                       and tgt_type == locations_db.DRYER_BOX_TYPE and max_slots > 1)
        slot_kw = {'picked_slot': slot} if shown_empty else {'target_slot': slot}
        # Slot-QR scans pass the caller's confirm through: the heads whose
        # warning the user saw (Group 39.1). Frontend slot-QR paths pre-probe
        # too, but the backend check is the authoritative safety net — if the
        # printer went active between the probe and the scan, we still bail.
        move_result = logic.perform_smart_move(
            target, [spool_id], **slot_kw, origin='slot_qr_scan',
            # Group 40.0c: "Just store it" replays the scan with auto_deploy
            # false, and "Load it instead" with the head in confirmed_fed_heads.
            auto_deploy=logic.auto_deploy_requested(request.json),
            confirm_active_print=logic.confirmed_heads(request.json),
            confirmed_fed_heads=logic.confirmed_fed_heads_from(request.json),
            # Group 40.3: the feed the question named (a replay, or a deposit tile
            # that showed it); a blind scan sends none, so it never asks this.
            expected_feed=logic.expected_feed_from(request.json),
            # Group 40.3 review: a deposit that saw the printer printing leaves the
            # question to this move, so a probe failing open still asks.
            seen_printing=logic.seen_printing_from(request.json),
        )
        # If perform_smart_move bailed on an active-print check, surface the
        # confirmation prompt to the client. Frontend slot-QR path (scan
        # handler) renders this as a modal and retries on confirm, sending
        # back the heads in `active_prints`.
        stale = (logic.stale_fed_refusal(request.json, move_result)
                 or logic.stale_confirm_refusal(request.json, move_result))
        if stale:
            return jsonify({
                "type": "assignment",
                "action": "assignment_failed",
                "location": target, "slot": slot,
                "spool": spool_id,
                "msg": stale,
                "stale_page": True,
            }), 200
        if isinstance(move_result, dict) and move_result.get('status') == 'requires_confirm':
            state.add_log_entry(
                f"⚠️ Spool #{spool_id} → <b>{state.esc(target)}:SLOT:{slot}</b> waits for a confirm: "
                f"{move_result.get('msg')}", "WARNING", "ffaa00")
            # Every key of the engine's question (Group 40.3): a fixed list here
            # silently dropped what a replay needs (`feed`, `slot_picked`,
            # `target`, `can_load`, `feed_changed`) on Derek's own door. The
            # door's own keys (where the scan pointed, the spool it named) win.
            answer = {k: v for k, v in move_result.items() if k != 'status'}
            answer.update({
                "type": "assignment",
                "action": "assignment_requires_confirm",
                "location": target, "slot": slot,
                "active_prints": move_result.get('active_prints') or [],
                # Group 40.0c: the head that runs a spool from elsewhere, and
                # whether "Just store it" is an answer.
                "fed_heads": move_result.get('fed_heads') or [],
                "can_store": bool(move_result.get('can_store')),
                "spools": move_result.get('spools') or [spool_id],
                "moved": spool_id,
            })
            return jsonify(answer), 200
        # 2026-09-12: a rejected write used to fall through to the success path
        # below, which logged "✅", dropped the spool from the buffer and
        # answered assignment_done although the spool never moved.
        move_failed = logic.smart_move_failure(move_result, spool_id)
        if move_failed:
            # A slot shown empty and filled meanwhile (engine-3) is a race, not an
            # error: the engine already wrote its WARNING line.
            if not (isinstance(move_result, dict) and move_result.get('blocked_reason') == 'picked_slot_taken'):
                state.add_log_entry(
                    f"❌ Spool #{spool_id} was NOT loaded into <b>{state.esc(target)}:SLOT:{slot}</b> — {move_failed}",
                    "ERROR", "ff4444"
                )
            return jsonify({
                "type": "assignment",
                "action": "assignment_failed",
                "location": target, "slot": slot,
                "spool": spool_id,
                "msg": move_failed,
                "smart_move": move_result,
            }), 200
        # perform_smart_move now handles auto-deploy internally when the
        # target slot is bound to a toolhead. Pick up the deployed-to
        # hint from its response so we can surface it in the toast, and the
        # reason when the spool stayed in the box instead.
        auto_deployed_to = (move_result or {}).get('auto_deployed_to')
        not_deployed = ((move_result or {}).get('auto_deploy_skipped') or {}).get(str(spool_id))

        # Remove the spool from the backend's buffer replica: the replica as it
        # is NOW, after the move. A same-slot swap (Group 40; Derek, 2026-10-15)
        # put the slot's old spool at its end, and the snapshot taken before the
        # move would drop it again.
        to_buffer = [i for i in ((move_result or {}).get('to_buffer') or []) if isinstance(i, dict)]
        state.GLOBAL_BUFFER = [
            item for item in (getattr(state, 'GLOBAL_BUFFER', []) or [])
            if not (isinstance(item, dict) and int(item.get('id') or 0) == spool_id)
        ]
        # "Still in buffer" counts the spools the user buffered, not the one the
        # swap just handed back (its own toast says so).
        swapped = {str(i.get('id')) for i in to_buffer}
        remaining = len([item for item in state.GLOBAL_BUFFER
                         if not (isinstance(item, dict) and str(item.get('id')) in swapped)])
        action = 'assignment_partial' if remaining > 0 else 'assignment_done'

        suffix = f" ({remaining} still in buffer)" if remaining else ""
        if auto_deployed_to:
            log_msg = (
                f"✅ Spool #{spool_id} → <b>{state.esc(target)}:SLOT:{slot}</b> "
                f"→ <b>{auto_deployed_to}</b>{suffix}"
            )
        else:
            log_msg = f"✅ Spool #{spool_id} → <b>{state.esc(target)}:SLOT:{slot}</b>{suffix}"
        state.add_log_entry(log_msg, "SUCCESS", "00ff00")
        return jsonify({
            "type": "assignment",
            "action": action,
            "location": target, "slot": slot,
            "moved": spool_id,
            "auto_deployed_to": auto_deployed_to,
            # Why the spool stayed in the box instead of deploying, when it did.
            "not_deployed": not_deployed,
            "not_deployed_target": (move_result or {}).get('auto_deploy_target') if not_deployed else None,
            "remaining_buffer": remaining,
            # Group 40, the same-slot swap: the slot's old spool, now in the scan
            # buffer (Unassigned); the page adds it to its own buffer.
            "to_buffer": to_buffer,
            "smart_move": move_result,
        }), 200

    return jsonify(res)


@app.route('/api/buffer/clear', methods=['POST'])
def api_buffer_clear():
    """Wipe the backend's buffer replica. Used by tests + frontend reset."""
    state.GLOBAL_BUFFER = []
    return jsonify({"success": True, "buffer": []})

