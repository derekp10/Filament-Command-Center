"""Inventory wizard / vendor / CRUD / search routes (L316 step 5).

Moved verbatim from app.py: vendor CRUD (+ `_format_vendor_edit_log`),
filament/spool read proxies, the Spoolman extra-field schema cluster
(FIELD_ORDER / `_enrich_field_order` / external fields + restore_field_order
+ add_choice), the wizard create/edit endpoints, the generic
/api/spool/update partial-update (auto-archive surfacing), external-parser
search dispatch, and global inventory search. `_log_manual_weight_change`
is the shared before→after log for BOTH manual weight funnels
(api_spool_update + api_edit_spool_wizard — CLAUDE.md Group 24.F).
Group 40.7: the wizard's Location (edit and create) is a move through the
engine (`_wizard_move`, `_place_created`), and /api/spool/update's location
path is checked by `_direct_location_write`.

Preserved quirks (do not 'fix' in a move — see the carve plan):
- api_filaments deliberately returns raw double-encoded extras (no
  parse_inbound_data) — the wizard JS compensates.
- spoolman_api.LAST_SPOOLMAN_ERROR is read as a module attribute immediately
  after a None-returning update (order-sensitive error channel).
- The mid-module `import external_parsers` keeps its pre-carve position at
  the top of the search section.

Python 3.9 runtime (the container image) — keep syntax 3.9-safe.
"""
import contextlib
import copy
import html
import json
import math
import time

from flask import request, jsonify  # type: ignore
import requests  # type: ignore

import state  # type: ignore
import config_loader  # type: ignore
import spoolman_api  # type: ignore
# Group 42 review: single-slot box release on a direct edit. Group 40.7: the
# wizard's Location goes through the move engine.
import logic  # type: ignore
import locations_db  # type: ignore  # Group 40.7: Printer-row / one-spool checks before a create
import attr_migration  # type: ignore  # Group 36: hidden filament-attribute choices
import stock_report  # type: ignore  # Group 49.2: the Low-stock list + the low-stock warning
import archive_takeoff  # type: ignore  # Group 63.2: a spool a weigh archived in place, taken off
import weigh_stamps  # type: ignore  # Group 64, Decision 1: when FCC weighed a spool

from app_core import app

# --- INVENTORY WIZARD ---
_VENDOR_LIST_UNREAD = "Couldn't read the manufacturer list from Spoolman. Try again in a moment."


def _vendor_list_answer():
    """Group 66.1: the vendor list, or a 502 with words when FCC couldn't read it, never
    `success: true` with []: after a Spoolman blip Edit Filament read the empty list as
    "no such vendor", marked the filament's own vendor "+ NEW", and its Save created a
    second vendor of that name. Spoolman's address (in `why`) stays in hub.log."""
    vendors, why = spoolman_api.read_vendor_list()
    if vendors is None:
        state.logger.warning(f"Vendor list read failed: {why}")
        return jsonify({"success": False, "msg": _VENDOR_LIST_UNREAD}), 502
    return jsonify({"success": True, "vendors": vendors})


@app.route('/api/external/vendors', methods=['GET'])
def api_external_vendors():
    """Proxy route to fetch Spoolman vendors for the Wizard dropdowns (Group 66.1: a list
    FCC couldn't read answers 502, and the wizard keeps the list it had)."""
    return _vendor_list_answer()

@app.route('/api/vendors', methods=['GET'])
def api_vendors():
    """Returns a list of all vendors in Spoolman (Group 66.1: 502 when FCC couldn't read
    it, never an empty list)."""
    try:
        return _vendor_list_answer()
    except Exception as e:
        return jsonify({"success": False, "msg": str(e)}), 500


@app.route('/api/create_filament', methods=['POST'])
def api_create_filament():
    """Create a new filament in Spoolman. Body: {"data": {...filament fields...}}.

    Used by the Edit Filament modal's "Add" mode (when openAddFilamentForm is
    called with no existing filament). Returns {success, filament|msg}.
    Mirrors api_update_filament's shape so the frontend can share response
    handling.
    """
    payload = request.json or {}
    data = payload.get('data') or {}
    if not isinstance(data, dict) or not data:
        return jsonify({"success": False, "msg": "No fields to create with."}), 400
    if not data.get('material'):
        return jsonify({"success": False, "msg": "Material is required."}), 400
    try:
        created = spoolman_api.create_filament(data)
        if isinstance(created, dict) and created.get('id') is not None:
            state.add_log_entry(
                f"➕ Filament #{created['id']} created ({_esc_log(data.get('material', ''))}: "
                f"{_esc_log(data.get('name', ''))})",
                "SUCCESS", "00ff00",
            )
            return jsonify({"success": True, "filament": created})
        # 28.B4 — surface the Spoolman rejection (matches api_create_vendor and the
        # CLAUDE.md error-surfacing convention) instead of a fixed generic message the
        # user can't act on. Group 67.5: in words (no Spoolman address), the raw text in
        # hub.log.
        err = spoolman_api.LAST_SPOOLMAN_ERROR
        state.logger.warning(f"Filament create refused: {err or '(no reason given)'}")
        if _create_may_have_landed(created, err):
            # The review of Group 67 (B1): its answer was lost, so it may be in Spoolman.
            # Told "Couldn't create", a person created it again, and there were two.
            return jsonify({"success": False, "may_have_saved": True,
                            "msg": "FCC couldn't tell whether the filament was created: "
                                   + _lost_create_words(err, "filament")
                                   + " Search for it before creating it again."}), 502
        return jsonify({"success": False, "msg": "Couldn't create the filament: " + (
            _sentence(spoolman_api.refusal_words(err)) if err
            else "Spoolman didn't create it, and gave no reason.")}), 500
    except Exception as e:
        state.logger.error(f"Failed to create filament: {e}")
        return jsonify({"success": False,
                        "msg": f"Couldn't create the filament: {_sentence(spoolman_api.refusal_words(str(e)))}"}), 500


@app.route('/api/vendors', methods=['POST'])
def api_create_vendor():
    """Create a vendor in Spoolman.

    Two accepted body shapes for back-compat with the Edit Filament inline
    "+ Create vendor" affordance, which still sends `{name: "..."}`:
      - `{"name": "..."}` — legacy short form, name-only create
      - `{"data": {...vendor fields and/or extra...}}` — full-form payload
        from the Vendor Edit modal's create mode (Group 6.2 cleanup).

    Returns {success, vendor}. Activity log records the create.
    """
    payload = request.json or {}
    # Resolve the data dict from either shape.
    if isinstance(payload.get('data'), dict):
        data = dict(payload['data'])
    else:
        data = {"name": str(payload.get('name') or '').strip()}
    name = str(data.get('name') or '').strip()
    if not name:
        return jsonify({"success": False, "msg": "Vendor name required."}), 400
    data['name'] = name
    # Group 66.1: one manufacturer per name (spoolman_api.vendor_name_key: trimmed, inner
    # spaces made one, any case). Spoolman takes a second vendor of a name in use, and
    # FCC never checked: Derek's data holds three such pairs (Sunlu #4 / #35, Prusament
    # #9 / #34, Jessie Premium #38 / #39). A list FCC can't read refuses too: never a
    # create on a guess. Nothing is written either way.
    vendors, why = spoolman_api.read_vendor_list()
    esc_name = html.escape(name, quote=False)
    if vendors is None:
        state.logger.warning(f"Vendor create '{name}': the vendor list read failed: {why}")
        state.add_log_entry(f'⚠️ Didn\'t create manufacturer "{esc_name}": FCC couldn\'t read the '
                            f'manufacturer list to check the name is free.', "WARNING", "ffaa00")
        return jsonify({"success": False, "msg": "Couldn't check whether that name is free, so nothing "
                        "was created. Try again in a moment."}), 502
    existing = spoolman_api.vendor_named(name, vendors)
    if existing:
        ex_name = str(existing.get('name') or '')
        state.add_log_entry(f'⚠️ Didn\'t create manufacturer "{esc_name}": #{existing.get("id")} '
                            f'"{html.escape(ex_name, quote=False)}" already has that name.', "WARNING", "ffaa00")
        return jsonify({"success": False,
                        "msg": f'A manufacturer named "{ex_name}" already exists (#{existing.get("id")}), '
                               f'so nothing was created.',
                        "existing": {"id": existing.get('id'), "name": ex_name}}), 409
    try:
        created = spoolman_api.create_vendor(data)
        if isinstance(created, dict) and created.get('id') is not None:
            state.add_log_entry(f"➕ Vendor '{esc_name}' created", "SUCCESS", "00ff00")
            return jsonify({"success": True, "vendor": created})
        # Surface Spoolman's rejection when create_vendor returned None. Group 67.5: in
        # words (no Spoolman address), the raw text in hub.log.
        err = spoolman_api.LAST_SPOOLMAN_ERROR
        state.logger.warning(f"Vendor create '{name}' refused: {err or '(no reason given)'}")
        if _create_may_have_landed(created, err):
            # The review of Group 67 (B1): its answer was lost, so it may be in Spoolman. A
            # second try is safe: the name check above finds it then (409, `existing`).
            return jsonify({"success": False, "may_have_saved": True,
                            "msg": f'FCC couldn\'t tell whether manufacturer "{name}" was created: '
                                   + _lost_create_words(err, "manufacturer")
                                   + " Try again in a minute: if it was created, FCC finds it then "
                                     "instead of making a second."}), 502
        return jsonify({"success": False, "msg": f'Couldn\'t create manufacturer "{name}": ' + (
            _sentence(spoolman_api.refusal_words(err)) if err
            else "Spoolman didn't create it, and gave no reason.")}), 500
    except Exception as e:
        state.logger.error(f"Failed to create vendor '{name}': {e}")
        return jsonify({"success": False, "msg": f'Couldn\'t create manufacturer "{name}": '
                        f"{_sentence(spoolman_api.refusal_words(str(e)))}"}), 500


def _sentence(words):
    """`words` ending as a sentence, for an answer that says more after them (Group 67.5)."""
    words = str(words or '').strip()
    return words if words.endswith(('.', '!', '?')) else words + '.'


def _create_may_have_landed(created, err):
    """The review of Group 67 (B1): a create that gave no record may have made one all the
    same: Spoolman answered yes with no record in its answer, or its answer was lost
    (spoolman_api.write_may_have_landed: a read timeout, a dropped connection, an answer
    that isn't JSON). A refusal Spoolman answered, and one that never reached it, made
    nothing."""
    if created is not None:
        return True
    return bool(err) and spoolman_api.write_may_have_landed(err)


def _lost_create_words(err, what):
    """Why FCC can't tell whether a create landed, as a sentence."""
    return (_sentence(spoolman_api.refusal_words(err)) if err
            else f"Spoolman answered, but with no {what} in its answer.")


def _spools_maybe_created_words(fid, made_filament, n_ok, lost, refusals):
    """The review of Group 67 (B1): a wizard create's words when FCC couldn't tell whether
    some of its new spools were created (their answers were lost): how many it made for
    sure, how many it can't place, how many Spoolman refused, and to search before adding
    more, so none is made twice. `lost` and `refusals` hold each failed create's
    LAST_SPOOLMAN_ERROR."""
    k, m = len(lost), len(refusals)
    asked = n_ok + k + m
    lost_why = _lost_create_words(lost[-1], "spool")
    refused_why = (_sentence(spoolman_api.refusal_words(refusals[-1])) if m and refusals[-1]
                   else "Spoolman didn't create it, and gave no reason.")
    if n_ok:
        refused = (f" {'One' if m == 1 else m} {'was' if m == 1 else 'were'} not created: {refused_why}"
                   if m else "")
        return (f"{n_ok} of the {asked} new spools {'was' if n_ok == 1 else 'were'} created, and FCC "
                f"couldn't tell whether {'one more was' if k == 1 else f'{k} more were'}: {lost_why}"
                f"{refused} Search for filament #{fid}'s spools before adding more, so none is made twice.")
    if m:
        which = f"{k} of the {asked} new spools {'was' if k == 1 else 'were'}"
        refused = (f" The other {'one was' if m == 1 else f'{m} were'} not created: {refused_why}")
    else:
        which = "the new spool was" if k == 1 else f"the {k} new spools were"
        refused = ""
    if made_filament:
        return (f"Filament #{fid} is saved, but FCC couldn't tell whether {which} created: {lost_why}"
                f"{refused} Search for #{fid}'s spools before adding more, and choose #{fid} under "
                f"Existing Filament to add them, so nothing is made twice.")
    return (f"FCC couldn't tell whether {which} created: {lost_why}{refused} Search for filament "
            f"#{fid}'s spools before adding more, so none is made twice.")


def _esc_log(v):
    """A value for an Activity Log line, which draws as HTML (Group 66.1: a vendor's name,
    notes or website went in unescaped). Falsy stays falsy, for the "(empty)" fallback."""
    if v is None or v == '':
        return ''
    return state.esc(v)


def _unwrapped(v):
    """An extra as the text it holds: Spoolman's and the page's wire form is JSON (one
    layer is read; a number or a yes/no stays as written)."""
    if isinstance(v, str):
        try:
            held = json.loads(v)
        except ValueError:
            return v
        if isinstance(held, str):
            return held
    return v


def _same_value(old, new):
    """Whether two values that aren't blank say the same: 123.0 and 123, a stored 1.5 and a
    box's "1.50", a CR LF and a LF."""
    if isinstance(old, str) and isinstance(new, str):
        return old.replace('\r\n', '\n') == new.replace('\r\n', '\n')
    if isinstance(new, str):   # a number field's box
        try:
            new = json.loads(new)
        except ValueError:
            return False
    return old == new


def _format_vendor_edit_log(vid, before, data, uncleared=()):
    """Build a per-field before→after activity log line for a vendor edit.
    Mirrors `_format_filament_edit_log` so the Vendor Edit modal save path
    leaves the same kind of audit trail (user can see what value the field
    actually changed from/to, not just which keys were dirty). `uncleared`:
    the extras sent as cleared that Spoolman still holds ("(not cleared)").

    Only a field whose value changed is named: the window sends every box at every
    Save. A blank is blank in any form, and a clear is said only for a key that held
    something. An empty `before` means it couldn't be read: each field then says only
    what it was set to, as the filament's line does."""
    parts = []
    unread = not before
    before = before or {}
    before_extra = before.get('extra') or {}

    def _shown(v, blank):
        return '(empty)' if blank else _esc_log(v)

    for key, value in (data or {}).items():
        if key == 'extra':
            for ek, ev in (value or {}).items():
                old = before_extra.get(ek)
                was_blank = spoolman_api._extra_is_blank(old)
                if spoolman_api._is_delete_sentinel(ev):
                    # 23.4 — blank-to-clear, not a literal sentinel write.
                    cleared = '(not cleared)' if ek in uncleared else '(cleared)'
                    if unread:
                        parts.append(f"extra.{ek} → {cleared}")
                    elif not was_blank:
                        parts.append(f"extra.{ek}: {_shown(old, was_blank)} → {cleared}")
                    continue
                now_blank = spoolman_api._extra_is_blank(ev)
                if unread:
                    parts.append(f"extra.{ek} → {_shown(ev, now_blank)}")
                elif not (was_blank and now_blank) and (
                        was_blank or now_blank or not _same_value(_unwrapped(old), _unwrapped(ev))):
                    parts.append(f"extra.{ek}: {_shown(old, was_blank)} → {_shown(ev, now_blank)}")
            continue
        old = before.get(key)
        was_blank, now_blank = old is None or old == '', value is None or value == ''
        if unread:
            parts.append(f"{key} → {_shown(value, now_blank)}")
        elif not (was_blank and now_blank) and (was_blank or now_blank or not _same_value(old, value)):
            parts.append(f"{key}: {_shown(old, was_blank)} → {_shown(value, now_blank)}")
    if not parts:
        return f"✏️ Vendor #{vid} saved" + (" (before not read)" if unread else ", nothing changed")
    if unread:
        return f"✏️ Vendor #{vid} edited (before not read) — " + " · ".join(parts)
    return f"✏️ Vendor #{vid} edited — " + " · ".join(parts)


@app.route('/api/vendors/<int:vid>', methods=['PATCH'])
def api_update_vendor(vid):
    """Edit a vendor in Spoolman. Body: {"data": {...vendor fields and/or extra...}}.

    Backs the Manufacturer/Vendor Edit modal V1 (Group 6 — Edit Modal new
    panels). Uses update_vendor_or_raise on the high-stakes user-driven
    save path so silent failure can't strand the user without a signal.
    Surfaces the actual Spoolman rejection body in the response so the
    modal can toast it at 7s duration per the activity-log + toast contract.

    Vendor has no system-managed extras today (SYSTEM_MANAGED_EXTRAS is
    spool-only), so compute_dirty_extras isn't needed here — but the
    `extra` payload is still merged with the existing record inside
    update_vendor() so partial PATCHes preserve sibling extras.
    """
    payload = request.json or {}
    data = payload.get('data') or {}
    if not isinstance(data, dict) or not data:
        return jsonify({"success": False, "msg": "No fields to update."}), 400
    before = spoolman_api.get_vendor(vid) or {}
    # Group 66.1: a rename to a name another manufacturer has is refused, nothing written
    # (the duplicate check of a create). Only a change of name is checked: an edit of
    # the weight or notes reads no list, and a rename that only changes its own name's
    # case or spacing is no other vendor's name. A `before` FCC couldn't read counts as a
    # change, so the list is read.
    if 'name' in data and spoolman_api.vendor_name_key(data.get('name')) != spoolman_api.vendor_name_key(before.get('name')):
        new_name = str(data.get('name') or '').strip()
        vendors, why = spoolman_api.read_vendor_list()
        if vendors is None:
            state.logger.warning(f"Vendor #{vid} rename to '{new_name}': the vendor list read failed: {why}")
            # Review round 1 of Group 66 (R1-05): one Activity Log line, as the create's.
            state.add_log_entry(f'⚠️ Didn\'t rename manufacturer #{vid} to "{html.escape(new_name, quote=False)}": '
                                'FCC couldn\'t read the manufacturer list to check the name is free.',
                                "WARNING", "ffaa00")
            return jsonify({"success": False, "msg": "Couldn't check whether that name is free, so nothing "
                            "was saved. Try again in a moment."}), 502
        # Review round 1 of Group 66 (R1-02): a `before` FCC couldn't read made any save that
        # sends the name (the vendor window always does) a rename; the list just read holds
        # this manufacturer's own name, and its own name is no other's.
        own = next((v for v in vendors if str(v.get('id')) == str(vid)), None)
        if not before.get('name') and own and \
                spoolman_api.vendor_name_key(own.get('name')) == spoolman_api.vendor_name_key(new_name):
            existing = None
        else:
            existing = spoolman_api.vendor_named(new_name, vendors, but_not=vid)
        if existing:
            ex_name = str(existing.get('name') or '')
            state.add_log_entry(f'⚠️ Didn\'t rename manufacturer #{vid} to "{html.escape(new_name, quote=False)}": '
                                f'#{existing.get("id")} already has that name.', "WARNING", "ffaa00")
            return jsonify({"success": False,
                            "msg": f'A manufacturer named "{ex_name}" already exists (#{existing.get("id")}), '
                                   f'so nothing was saved.',
                            "existing": {"id": existing.get('id'), "name": ex_name}}), 409
    try:
        updated = spoolman_api.update_vendor_or_raise(vid, data)
        uncleared = (updated.get('fcc_uncleared_extras') or ()) if isinstance(updated, dict) else ()
        state.add_log_entry(
            _format_vendor_edit_log(vid, before, data, uncleared=uncleared),
            "SUCCESS", "00ff00",
        )
        out = {"success": True, "vendor": updated}
        # 2026-10-21: a field the edit cleared that Spoolman still holds.
        if isinstance(updated, dict) and updated.get('fcc_uncleared_note'):
            out["warning"] = updated['fcc_uncleared_note']
        return jsonify(out)
    except spoolman_api.SpoolmanRejection as e:
        err = str(e) or "Spoolman rejected the vendor edit."
        if str(e) and spoolman_api.write_may_have_landed(str(e)):
            # The review of Group 67 (B4): its answer was lost and reading it back didn't
            # settle it (update_vendor's own read-back, C6), so it may yet land: never
            # "rejected". Saving again sends the same changes.
            words = (f"FCC couldn't tell whether manufacturer #{vid}'s changes saved: "
                     f"{_sentence(spoolman_api.refusal_words(err))} Save again to send them again.")
            state.add_log_entry(f"⚠️ {html.escape(words, quote=False)}", "WARNING", "ffaa00")
            return jsonify({"success": False, "may_have_saved": True, "msg": words}), 502
        if str(e) and not err.startswith("HTTP "):
            # The review of Group 67 (B4): never sent (FCC's own refusal, or Spoolman
            # unreachable): in words, with no Spoolman address; the raw text in hub.log.
            state.logger.warning(f"Vendor #{vid} edit not sent: {err}")
            words = f"Manufacturer #{vid} wasn't saved: {spoolman_api.refusal_words(err)}"
            state.add_log_entry(f"❌ {html.escape(words, quote=False)}", "ERROR", "ff4444")
            return jsonify({"success": False, "msg": words}), 400
        state.add_log_entry(
            f"❌ Vendor #{vid} edit rejected — {html.escape(err, quote=False)}",
            "ERROR", "ff4444",
        )
        return jsonify({"success": False, "msg": err}), 400
    except Exception as e:
        state.logger.error(f"Failed to update vendor #{vid}: {e}")
        return jsonify({"success": False, "msg": str(e)}), 500

@app.route('/api/materials', methods=['GET'])
def api_materials():
    """Returns a list of all unique materials in Spoolman."""
    try:
        return jsonify({"success": True, "materials": spoolman_api.get_materials()})
    except Exception as e:
        return jsonify({"success": False, "msg": str(e)}), 500

@app.route('/api/filaments', methods=['GET'])
def api_filaments():
    """Proxy route to fetch Spoolman filaments, preventing CORS on port mismatch."""
    sm_url, _ = config_loader.get_api_urls()
    try:
        r = requests.get(f"{sm_url}/api/v1/filament", timeout=5)
        if r.ok:
            return jsonify({"success": True, "filaments": r.json()})
    except Exception as e:
        state.logger.error(f"API Error fetching filaments: {e}")
    return jsonify({"success": False, "filaments": []})

def _record_or_why(kind, rid):
    """Group 67.1: record `rid` of `kind` ('spool' / 'filament') from Spoolman, as
    (record, None, 200), or (None, words, status): Spoolman's 404 is "There is no
    spool #57 in Spoolman." (404); a read that reached no record (a 5xx, an auth
    proxy's 401, a body FCC can't read, no answer) is "Couldn't read spool #57 from
    Spoolman. Try again in a moment." (502), never "not found". hub.log has the read
    helper's own line saying what came back."""
    spoolman_api.forget_read_outcomes()
    read = spoolman_api.get_spool if kind == 'spool' else spoolman_api.get_filament
    rec = read(rid)
    if rec:
        return rec, None, 200
    if spoolman_api.couldnt_read(kind, rid):
        return None, f"Couldn't read {kind} #{rid} from Spoolman. Try again in a moment.", 502
    return None, f"There is no {kind} #{rid} in Spoolman.", 404


@app.route('/api/filaments/<int:filament_id>', methods=['GET'])
def api_get_filament(filament_id):
    """Fetches a specific filament to read its details: {success, data}, or
    {success: false, msg} in words (404 for no such filament, 502 for a read that
    reached none; Group 67.1)."""
    try:
        data, why, status = _record_or_why('filament', filament_id)
        if data:
            return jsonify({"success": True, "data": data})
        return jsonify({"success": False, "msg": why}), status
    except Exception as e:
        return jsonify({"success": False, "msg": str(e)}), 500

@app.route('/api/spools/<int:spool_id>', methods=['GET'])
def api_get_spool(spool_id):
    """Fetches a specific spool to read its complete filament mapping: {success,
    data}, or {success: false, msg} in words (404 / 502; Group 67.1)."""
    try:
        spool, why, status = _record_or_why('spool', spool_id)
        if spool:
            return jsonify({"success": True, "data": spool})
        return jsonify({"success": False, "msg": why}), status
    except Exception as e:
        return jsonify({"success": False, "msg": str(e)}), 500

# Canonical presentation order for wizard / details-modal extras.
# Spoolman's /api/v1/field/{entity} response has no `order` key, so the wizard's
# existing sort step (inv_wizard.js — `.sort((a,b) => (a.order||0) - (b.order||0))`)
# was a no-op. Group 10.6 fix: enrich each field dict with an `order` index here.
# Unknown keys sort to the end (FIELD_ORDER_UNKNOWN).
FIELD_ORDER_UNKNOWN = 9999
FIELD_ORDER = {
    "filament": [
        "filament_attributes",
        "shore_hardness",
        "slicer_profile",
        "product_url",
        "purchase_url",
        "sheet_link",
        "price_total",
        "original_color",
        "nozzle_temp_max",
        "bed_temp_max",
        "drying_temp",
        "drying_time",
        "flush_multiplier",
        "multi_color_direction",
        "needs_label_print",
        "sample_printed",
    ],
    "spool": [
        "spool_type",
        "spool_temp",
        "container_slot",
        "physical_source",
        "physical_source_slot",
        "product_url",
        "purchase_url",
        # Prusament-import spool-instance metadata (read-mostly; surfaced
        # via external_parsers on label scan).
        "original_color",
        "nozzle_temp_max",
        "bed_temp_max",
        "prusament_manufacturing_date",
        "prusament_length_m",
        "is_refill",
        "needs_label_print",
        "fcc_pre_archive_location",
    ],
}


def _enrich_field_order(entity_type, fields):
    """Stamp each field dict with `order` per FIELD_ORDER; unknown keys go to the end."""
    order_list = FIELD_ORDER.get(entity_type, [])
    for f in fields or []:
        key = f.get("key")
        f["order"] = order_list.index(key) if key in order_list else FIELD_ORDER_UNKNOWN
    return fields


def _hide_suppressed_attr_choices(fields):
    """Strip FCC-hidden choices from the filament_attributes field definition.

    Hiding a choice deliberately does NOT touch Spoolman's schema (that would
    mean the destructive DELETE + recreate migration), so the raw proxy payload
    still carries it. Every consumer of this endpoint treats `choices` as "what
    the user may pick", which is exactly what the hidden list overrides.
    """
    for f in fields or []:
        if f.get("key") == "filament_attributes":
            f["choices"] = attr_migration.visible_choices(f.get("choices") or [])
    return fields


@app.route('/api/external/fields', methods=['GET'])
def api_external_fields():
    """Proxy route to fetch Spoolman custom Extra fields configuration (e.g. Filament Attributes, Spool Types).

    Group 36 — hidden filament-attribute choices are stripped here. This proxy
    is the SINGLE source every tag picker reads (the wizard's
    `_knownFilamentAttributes`, the Edit Filament modal's chip picker, and
    `splitMaterialAndAttributes`'s auto-assign), so filtering only in
    `/api/filament_attributes/report` left a "removed" tag still offered
    everywhere it actually gets applied — and re-applying it produced a tag the
    Choices Manager could no longer see or strip.
    """
    sm_url, _ = config_loader.get_api_urls()
    out = {"filament": [], "spool": []}
    try:
        rf = requests.get(f"{sm_url}/api/v1/field/filament", timeout=5)
        if rf.ok: out["filament"] = _hide_suppressed_attr_choices(_enrich_field_order("filament", rf.json()))

        rs = requests.get(f"{sm_url}/api/v1/field/spool", timeout=5)
        if rs.ok: out["spool"] = _enrich_field_order("spool", rs.json())

        return jsonify({"success": True, "fields": out})
    except Exception as e:
        state.logger.error(f"API Error fetching extra fields config: {e}")
    return jsonify({"success": False, "fields": out})

@app.route('/api/spoolman/restore_field_order', methods=['POST'])
def api_spoolman_restore_field_order():
    """L318 — write FIELD_ORDER's canonical index back to each Spoolman
    field's `order` property so Spoolman's own UI renders extras in
    the same order FCC's wizard / details modal do.

    Spoolman's `POST /api/v1/field/{entity}/{key}` is an upsert: the
    POST body must carry the full ExtraFieldParameters payload (name,
    field_type, choices, etc.) — sending only `order` would clobber
    the other properties to their defaults. We GET the current field
    def, splice in the canonical order index, and POST it back, ALWAYS
    echoing every property the GET returned so nothing else changes.

    Idempotent: re-running just writes the same order values; no
    side effects on the actual filament / spool data.

    Query param `dry_run` (default: false) — when `true`/`1`/`yes`,
    the endpoint reports what WOULD change without writing back to
    Spoolman. The UI uses this to preview before committing. The
    `changes` list per entity carries `{key, from_order, to_order}`
    so the user sees exactly which fields move and by how much.
    Derek 2026-05-28: previously tried setting field order once and
    "it got overwritten" — the dry-run preview lets the user verify
    the plan before pressing Apply.
    """
    sm_url, _ = config_loader.get_api_urls()
    dry_run = (request.args.get('dry_run') or '').strip().lower() in ('1', 'true', 'yes', 'on')
    summary = {
        "filament": {"updated": 0, "would_update": 0, "skipped": 0,
                     "changes": [], "errors": []},
        "spool":    {"updated": 0, "would_update": 0, "skipped": 0,
                     "changes": [], "errors": []},
    }

    for entity_type in ("filament", "spool"):
        order_list = FIELD_ORDER.get(entity_type, [])
        try:
            r = requests.get(f"{sm_url}/api/v1/field/{entity_type}", timeout=10)
            if not r.ok:
                summary[entity_type]["errors"].append(f"GET failed: {r.status_code}")
                continue
            fields = r.json() or []
        except Exception as e:
            summary[entity_type]["errors"].append(f"GET error: {e}")
            continue

        for fld in fields:
            key = fld.get("key")
            if not key or key not in order_list:
                summary[entity_type]["skipped"] += 1
                continue
            new_order = order_list.index(key)
            current_order = int(fld.get("order") or 0)
            if current_order == new_order:
                # Already in the right slot — skip the round-trip.
                summary[entity_type]["skipped"] += 1
                continue
            summary[entity_type]["changes"].append({
                "key": key,
                "name": fld.get("name", key),
                "from_order": current_order,
                "to_order": new_order,
            })
            if dry_run:
                summary[entity_type]["would_update"] += 1
                continue
            # Build the upsert payload — preserve every other ExtraFieldParameters
            # property the GET returned. Spoolman POST clobbers omitted fields
            # to schema defaults (e.g. choices→null), so we MUST echo them back.
            # Covers the full schema: name, field_type (required), unit,
            # default_value, choices, multi_choice (nullable).
            payload = {
                "name": fld.get("name", key),
                "field_type": fld.get("field_type", "text"),
                "order": new_order,
            }
            for prop in ("unit", "default_value", "choices", "multi_choice"):
                if prop in fld and fld[prop] is not None:
                    payload[prop] = fld[prop]
            try:
                w = requests.post(
                    f"{sm_url}/api/v1/field/{entity_type}/{key}",
                    json=payload, timeout=10,
                )
                if not w.ok:
                    summary[entity_type]["errors"].append(
                        f"{key}: HTTP {w.status_code} {(w.text or '')[:140]}"
                    )
                    continue
                summary[entity_type]["updated"] += 1
            except Exception as e:
                summary[entity_type]["errors"].append(f"{key}: {e}")

    total_updated = sum(s["updated"] for s in summary.values())
    total_would = sum(s["would_update"] for s in summary.values())
    total_errors = sum(len(s["errors"]) for s in summary.values())
    if dry_run:
        state.add_log_entry(
            f"🔢 Field-order dry-run — {total_would} field(s) would move, {total_errors} error(s)",
            "INFO", "00d4ff",
        )
    elif total_updated or total_errors:
        state.add_log_entry(
            f"🔢 Restored Spoolman field order — {total_updated} updated, {total_errors} error(s)",
            "INFO", "00d4ff",
        )
    return jsonify({
        "success": total_errors == 0,
        "dry_run": dry_run,
        "summary": summary,
    })


@app.route('/api/external/fields/add_choice', methods=['POST'])
def api_external_fields_add_choice():
    """Appends a new choice to a multi-choice field in Spoolman and updates the schema."""
    data = request.json
    entity_type = data.get('entity_type')
    key = data.get('key')
    new_choice = data.get('new_choice')
    
    if not all([entity_type, key, new_choice]):
         # 28.B6 — a missing required field is a client validation error → 400.
         return jsonify({"success": False, "msg": "Missing required fields."}), 400
         
    res = spoolman_api.update_extra_field_choices(entity_type, key, [new_choice])
    choice = str(new_choice).strip()
    if (isinstance(res, dict) and res.get('success') and entity_type == 'filament'
            and key == 'filament_attributes' and choice in attr_migration.load_hidden_choices()):
        # Group 66.10 review (C3): a tag the Choices Manager hid, added back to a filament
        # (the wizard's typed chip, a Prusament tag row, Make it a tag), is shown again,
        # as /api/filament_attributes/add_choice does: Spoolman's list already holds it,
        # so the add alone changed nothing and the filament carried a tag no picker offered.
        res = dict(res)
        res['hidden_choices'] = attr_migration.unhide_choice(choice)
        res['unhidden'] = True
        # The check of the review's fixes: in words the route knows (a typed chip posts at
        # Enter, before any Save, and can be removed again).
        state.add_log_entry(f"🏷️ Filament Attributes: un-hid choice '{html.escape(choice, quote=False)}' "
                            f"(added again from a tag picker)", "INFO", "00ccff")
    return jsonify(res)

# --- Group 40.7: the wizard's Location goes through the move engine ------------------
# Derek, 2026-10-19 (answer 7): a Location change in the Add / Edit Spool wizard
# behaves like Force Location. Save writes the other edits first, then MOVES the
# spool through the engine (Smart Load, the active-print and "already fed"
# questions, the Printer-row refusal), so this last direct location writer can no
# longer stack a second spool on a toolhead, file one on a printer row, or leave the
# old slot and trail behind.

def _loc_key(value):
    """A spool location in the one form the wizard and /api/spool/update compare:
    quotes and blanks stripped, upper-cased, and "UNASSIGNED" read as '' (the
    Unassigned list). The engine upper-cases its target the same way."""
    s = str(value if value is not None else '').strip().strip('"').strip().upper()
    return '' if s == 'UNASSIGNED' else s


def _is_question(result):
    return isinstance(result, dict) and result.get('status') == 'requires_confirm'


def _move_why(result, sid, stale=None, can_ask=True):
    """Why a wizard move did not land, worded for "…was not moved to X: <why>"."""
    if stale:
        why = str(stale)
    elif result is True:
        return ''
    elif result is False or result is None:
        return ("FCC couldn't unassign it (Spoolman didn't answer or refused the write; "
                "see the Activity Log)")
    elif _is_question(result):
        body = str(result.get('body') or result.get('msg') or 'a printer is busy').strip()
        if body.endswith('Continue?'):
            body = body[:-len('Continue?')].strip()
        why = f"FCC has to ask first — {body}"
        if not can_ask:
            # A page from before 40.7 sends none of the door contract and can't
            # show the question, so saving again would only ask again.
            why = why.rstrip('.') + ". Reload the page (Ctrl+F5) and save again to answer it."
    else:
        why = logic.smart_move_failure(result, sid) or 'the move did not land'
    for lead in ('Not moved: ', 'Not loaded: '):
        if why.startswith(lead):
            why = why[len(lead):]
    if why.startswith('This '):
        why = 'this ' + why[len('This '):]
    return why


def _not_moved_msg(sid, new_loc, why, saved_other):
    """ "Saved your other changes, but #57 was not moved to LR-MDB-1: …" — the
    answer's `msg`, true even for a page from before 40.7 (it shows `msg`)."""
    lead = "Saved your other changes, but " if saved_other else ""
    text = f"{lead}#{sid} was not moved to {new_loc or 'Unassigned'}: {why}"
    return text if text.endswith(('.', '?', '!')) else text + '.'


def _wizard_move(sid, new_loc, data, placement=None, current_loc='', origin='wizard_edit', keep_archived=False):
    """Group 40.7 — apply one wizard Location, one spool per call: Unassigned
    through perform_force_unassign (Force Location's own path), anything else
    through perform_smart_move. Returns (moved, result, stale): `result` is the
    engine's answer untouched (perform_force_unassign answers True, False or a
    requires_confirm dict); `stale` is the message the move doors answer instead
    of a question this request can't ask (logic.stale_fed_refusal, then
    logic.stale_confirm_refusal, in that order), else None.

    `placement`: the slot fields (`slot`, `picked_slot`, `expected_feed`,
    `auto_deploy`, and the picker's `record_source` / `swap`, Groups 40.5 and
    Swap option C): the edit request itself, or one `placements` entry of a
    create. `data`: the door contract (`confirmed_toolheads`,
    `confirmed_fed_heads`, `seen_printing`). `current_loc`: where the spool is,
    so an unassign's confirm covers only the head the user was asked about.
    `keep_archived`: the edit archived the spool (its Archived box is ticked), so
    a head refuses it instead of un-archiving it to load it (Derek, 2026-10-20)."""
    p = placement if isinstance(placement, dict) else {}
    if not new_loc:
        # Force-unassign keeps its boolean confirm (39.1): covered only when the
        # request confirmed the head the spool sits on, so a bare legacy flag or
        # another head's confirm is asked again.
        here = _loc_key(current_loc)
        result = logic.perform_force_unassign(
            sid, confirm_active_print=bool(here) and here in logic.confirmed_heads(data))
    else:
        result = logic.perform_smart_move(
            new_loc, [sid], origin=origin,
            target_slot=p.get('slot'),
            picked_slot=p.get('picked_slot'),
            auto_deploy=logic.auto_deploy_requested(p),
            confirm_active_print=logic.confirmed_heads(data),
            confirmed_fed_heads=logic.confirmed_fed_heads_from(data),
            expected_feed=logic.expected_feed_from(p),
            seen_printing=logic.seen_printing_from(data),
            # Group 40.5: the Printer picker's "came from" answer for a head
            # ('' = No box); absent, the engine's silent 13.6 rule.
            record_source=logic.record_source_from(p),
            # Swap option C: the slot picker's Swap of a slot's stored spool.
            swap_out=logic.swap_requested(p),
            # Group 51.6 / 51.7: what the picker showed on the head, and in the
            # slot chosen for Swap / Overwrite (a held choice can be old by Save).
            expected_residents=logic.expected_residents_from(p),
            expected_occupant=logic.expected_occupant_from(p),
            keep_archived=keep_archived,
        )
    stale = None
    if isinstance(result, dict):
        stale = logic.stale_fed_refusal(data, result) or logic.stale_confirm_refusal(data, result)
    if not new_loc:
        return result is True, result, stale
    moved = (isinstance(result, dict) and result.get('status') == 'success'
             and not logic.smart_move_failure(result, sid))
    return moved, result, stale


def _is_multi_slot_box(row):
    """A multi-slot Dryer Box row (Max Spools above 1): the box picker's rows."""
    if not isinstance(row, dict) or row.get('Type') != locations_db.DRYER_BOX_TYPE:
        return False
    try:
        return int(str(row.get('Max Spools', '0')).strip() or '0') > 1
    except (TypeError, ValueError):
        return False


def _reslot_asked(data, spool, loc):
    """Group 40.7 — the request asks for a slot (`slot` / `picked_slot`) of the
    multi-slot Dryer Box the spool already sits in, other than its own: a spool
    floating in LR-MDB-1 given a slot of it. That is a move too, though the
    Location doesn't change."""
    asked = data.get('slot')
    if asked in (None, ''):
        asked = data.get('picked_slot')
    asked = logic._norm_slot(asked)
    own = logic._norm_slot(((spool or {}).get('extra') or {}).get('container_slot'))
    if not asked or asked == own:
        return False
    row = next((r for r in (locations_db.load_locations_list() or []) if isinstance(r, dict)
                and str(r.get('LocationID', '')).strip().upper() == loc), None)
    return _is_multi_slot_box(row)


def _landed_at(sid, target, result):
    """Where a placed spool landed, as (words, location_now): the toast's short
    arrows ("LR-MDB-1 slot 2 → XL-2", "CR-CT-2-R1", "Unassigned") and the
    LocationID it is filed on now ('' = Unassigned; the head, for a move whose
    chain loaded one). Read back from Spoolman, because the engine's answer
    doesn't name a slot it picked; a failed read names the target (and the head
    the answer says it loaded).

    Group 40.7 review (wizard-resave-unloads-head): the wizard puts
    `location_now` in its Location field after a move, so a second Save in the
    same session compares the head with the head and moves nothing. It used to
    keep the box, and the second Save stored the spool back in it (its own
    slot, which feeds the head it was leaving), unloading the head unasked."""
    head = str((result or {}).get('auto_deployed_to') or '').strip().upper() if isinstance(result, dict) else ''

    def _clean(value):
        return str(value if value is not None else '').strip().strip('"').strip()

    rec = spoolman_api.get_spool(sid)
    if not isinstance(rec, dict) or rec.get('id') is None:
        return (f"{target} → {head}" if head else (target or 'Unassigned')), (head or target or '')
    extra = rec.get('extra') if isinstance(rec.get('extra'), dict) else {}
    loc = _clean(rec.get('location')).upper()
    if head and loc == head:
        box = _clean(extra.get('physical_source')).upper() or target
        slot = _clean(extra.get('physical_source_slot'))
        return f"{box}{' slot ' + slot if slot else ''} → {head}", loc
    if not loc:
        return 'Unassigned', ''
    slot = _clean(extra.get('container_slot'))
    return f"{loc}{' slot ' + slot if slot else ''}", loc


def _landed_where(sid, target, result):
    """_landed_at's words alone: "LR-MDB-1 slot 2 → XL-2", "CR-CT-2-R1", "Unassigned"."""
    return _landed_at(sid, target, result)[0]


def _pick_refused(data, new_loc, result, sid):
    """Group 40.7 review (wizard-refused-pick-resent): True when a move was
    refused over the picker's own choice, which the page holds and would send
    again on every Save, only to be refused again: the slot it picked was taken
    meanwhile (`picked_slot_taken`), the head's "came from" slot can't be
    recorded (`record_source`), the slot it named is still claimed by a
    spool deployed from it (`slot_claimed`, the engine's ghost guard,
    logic._ghost_claim_refusal; Group 51.3: it used to be told by its words),
    or what the picker showed has changed since (`residents_changed`: another
    spool on the head; `occupant_changed`: another spool in the Swap /
    Overwrite slot; Group 51.6 / 51.7). The page then drops the pick, so its
    next Save opens the picker again. A refusal about anything else (Spoolman
    rejecting the write, a read that failed) keeps the pick: saving again may
    work."""
    if not isinstance(result, dict):
        return False
    return result.get('blocked_reason') in ('picked_slot_taken', 'record_source', 'slot_claimed',
                                            'residents_changed', 'occupant_changed')


def _deploy_skipped_note(sid, target, result):
    """The warning for a spool placed in a bound slot but not loaded onto its head."""
    if not isinstance(result, dict):
        return ''
    why = (result.get('auto_deploy_skipped') or {}).get(str(sid))
    if not why:
        return ''
    note = f"#{sid} is in {target} but was NOT deployed to {result.get('auto_deploy_target') or 'its toolhead'}: {why}"
    return note if note.endswith(('.', '?', '!')) else note + '.'


_PLACEMENT_KEYS = ('location', 'slot', 'picked_slot', 'expected_feed', 'auto_deploy',
                   # Group 40.5 / Swap option C: the picker's answers ride along.
                   'record_source', 'swap',
                   # Group 51.6 / 51.7: what the picker showed.
                   'expected_residents', 'expected_occupant')


def _create_wants(data, spool_data, spool_iter):
    """Group 40.7 — where each new spool goes ({location, slot, picked_slot,
    expected_feed, auto_deploy}), index-aligned with the spools to create; None
    leaves that spool Unassigned. A 40.7 page sends `placements`: a spool with no
    entry stays Unassigned, which is how the browser's per-spool picker loop for a
    multi-slot box works (Claude's call 29: the chosen slot first, the loop for
    the rest). A request without the key (a page from before 40.7) places every
    spool where `spool_data` says (or its own spool override, which wins as it
    always did), through the engine, except onto a toolhead (_create_guards)."""
    out = []
    raw = data.get('placements')
    if isinstance(raw, list):
        for i in range(len(spool_iter)):
            entry = raw[i] if i < len(raw) else None
            if isinstance(entry, str):
                entry = {'location': entry}
            loc = _loc_key(entry.get('location')) if isinstance(entry, dict) else ''
            out.append(dict({k: entry[k] for k in _PLACEMENT_KEYS if k in entry}, location=loc) if loc else None)
        return out
    for override in spool_iter:
        src = override if isinstance(override, dict) and 'location' in override else spool_data
        loc = _loc_key(src.get('location'))
        out.append({'location': loc} if loc else None)
    return out


def _no_slot(want):
    return not logic._norm_slot(want.get('slot')) and not logic._norm_slot(want.get('picked_slot'))


def _create_guards(data, wants):
    """Group 40.7 review — two belts on a create's placements, applied once
    _create_refusal has passed them (so its refusals are unchanged). Returns the
    wants, a new dict for each one changed:
      - a placement into a multi-slot Dryer Box that names no slot (`slot` /
        `picked_slot`) is a store, `auto_deploy: false`
        (wizard-slotless-create-loads-empty-head): the engine would take the
        lowest free slot that "loads no busy toolhead", and a slot bound to an
        EMPTY head qualifies, so the chain loaded a sealed new spool onto that
        head with no question and no slot shown. A 40.7 page opens the slot
        picker before it sends a box, so only an older page or another caller
        sends one without a slot;
      - a request without `placements` (a page from before 40.7) never puts a
        new spool on a toolhead (wizard-stale-page-create-onto-head): that
        page's reset left the last edited spool's head in its hidden Location,
        so it could send XL-1 while showing Unassigned, and the engine's Smart
        Load would unload XL-1's spool (unasked while idle) for the sealed one.
        It is created Unassigned (`stale_page_head`; _place_created says to
        reload in `warning`)."""
    if not any(wants):
        return wants
    loc_list = locations_db.load_locations_list() or []
    printer_map = locations_db.get_active_printer_map() or {}
    rows = {str(r.get('LocationID', '')).strip().upper(): r for r in loc_list if isinstance(r, dict)}
    stale_page = not isinstance((data or {}).get('placements'), list)
    out = []
    for want in wants:
        if want:
            loc = want['location']
            if stale_page and logic._holds_one_spool(loc, printer_map, rows):
                want = dict(want, stale_page_head=True)
            elif _is_multi_slot_box(rows.get(loc)) and _no_slot(want):
                want = dict(want, auto_deploy=False)
        out.append(want)
    return out


def _create_refusal(wants):
    """Group 40.7 — why a wizard create is refused before anything is created, as
    (blocked_reason, why), or None: a Printer row that isn't itself a toolhead
    (40.0a's rule and wording), or more than one new spool onto a place that holds
    one (the engine's one-spool rule; 42.3a refuses the same in a move)."""
    counts = {}
    for want in wants:
        if want:
            counts[want['location']] = counts.get(want['location'], 0) + 1
    if not counts:
        return None
    loc_list = locations_db.load_locations_list() or []
    printer_map = locations_db.get_active_printer_map() or {}
    rows = {str(r.get('LocationID', '')).strip().upper(): r for r in loc_list if isinstance(r, dict)}
    for loc, n in counts.items():
        row = rows.get(loc)
        if locations_db.is_printer_row_not_head(loc, row, printer_map):
            return 'printer_row', logic.printer_row_refusal(loc, row, loc_list)
        if n > 1 and logic._holds_one_spool(loc, printer_map, rows):
            return 'single_occupancy', (f"{loc} holds one spool, so FCC can't create {n} spools there — "
                                        f"create one there and put the rest on a shelf or in a box.")
    return None


def _created_archived(data, index):
    """Whether the create asked for spool `index` archived: its own override's
    `archived`, else the shared spool_data's."""
    shared = data.get('spool_data') if isinstance(data.get('spool_data'), dict) else {}
    overrides = data.get('spool_overrides')
    own = overrides[index] if isinstance(overrides, list) and 0 <= index < len(overrides) else None
    value = own.get('archived', shared.get('archived')) if isinstance(own, dict) else shared.get('archived')
    return str(value).strip().lower() == 'true'


def _place_created(created, wants, data):
    """Group 40.7 — place each new spool through the engine, one call each.
    A placement that is refused or asks a question never undoes the creation:
    that spool stays Unassigned and is named in `unplaced`. Returns the answer's
    placement fields (see api_create_inventory_wizard)."""
    placed, unplaced, results, tried, to_buffer, notes = {}, [], {}, {}, [], []
    can_ask = 'confirmed_toolheads' in data
    skipped = False
    for index, sid in created:
        want = wants[index] if index < len(wants) else None
        if not want:
            unplaced.append(sid)
            continue
        loc = want['location']
        if want.get('stale_page_head'):
            # _create_guards: a page from before 40.7 never loads a toolhead.
            skipped = True
            unplaced.append(sid)
            note = (f"#{sid} was created but is Unassigned, not on {loc}: this page is out of date, so "
                    f"FCC won't load {loc} from it. Reload the page (Ctrl+F5), then scan #{sid} onto {loc}.")
            state.add_log_entry(f"⚠️ {note}", "WARNING", "ffaa00")
            notes.append(note)
            continue
        # 2026-10-20 review (engine-2): a new spool created archived (the form's
        # Archived box, or its own override) stays archived: a head refuses it and
        # a box slot stores it.
        keep = _created_archived(data, index)
        try:
            moved, result, stale = _wizard_move(sid, loc, data,
                                                placement=dict(want, auto_deploy=False) if keep else want,
                                                origin='wizard_create', keep_archived=keep)
        except Exception as e:   # the spool exists: report it, never fail the create
            state.add_log_entry(f"❌ New spool #{sid} was not placed in {loc}: {state.esc(e)}", "ERROR", "ff4444")
            moved, result, stale = False, {"status": "error", "msg": f"the move crashed ({e})"}, None
        results[str(sid)] = result
        tried[str(sid)] = {k: want[k] for k in _PLACEMENT_KEYS if want.get(k) is not None}
        if isinstance(result, dict):
            to_buffer.extend(i for i in (result.get('to_buffer') or []) if isinstance(i, dict))
        if moved:
            placed[str(sid)] = _landed_where(sid, loc, result)
            note = _deploy_skipped_note(sid, loc, result)
            if note:
                notes.append(note)
            continue
        unplaced.append(sid)
        why = _move_why(result, sid, stale=stale, can_ask=can_ask)
        note = f"#{sid} was created but not placed in {loc}, so it is Unassigned: {why}"
        notes.append(note if note.endswith(('.', '?', '!')) else note + '.')
    out = {"placed": placed, "unplaced": unplaced, "location_results": results,
           "placement_requests": tried, "placements_ok": len(placed) == len(results) and not skipped}
    if to_buffer:
        out["to_buffer"] = to_buffer
    if notes:
        # A page from before 40.7 toasts `warning` for 7 s; a 40.7 page reads
        # location_results instead.
        out["warning"] = " ".join(notes)
    return out


@app.route('/api/create_inventory_wizard', methods=['POST'])
def api_create_inventory_wizard():
    """Monolithic endpoint to handle creating Filaments and Spools in one shot.

    Group 40.7: every spool is created Unassigned and then placed through the move
    engine, one call each (Derek's answer 7: the wizard behaves like Force
    Location). Refused before ANYTHING is created (the filament included), with
    `blocked_reason`: a Printer row that isn't itself a toolhead (`printer_row`),
    and more than one new spool onto a place that holds one (`single_occupancy`).
    Request: `placements` (optional), index-aligned with the spools to create,
    each {location, slot | picked_slot, expected_feed, auto_deploy} or null (that
    spool stays Unassigned: the browser's per-spool picker loop places it); the
    door contract (`confirmed_toolheads`, `confirmed_fed_heads`, `seen_printing`)
    at the top level. Without `placements` every spool goes where `spool_data`
    says. Group 40.7 review (_create_guards): a placement into a multi-slot box
    that names no slot is stored, never loaded onto the head its slot feeds; and
    a request without `placements` never puts a spool on a toolhead (it stays
    Unassigned, and `warning` says to reload the page).
    Answer (when anything was to be placed, or `placements` was sent):
    `placed` {id: where it landed}, `unplaced` [ids left Unassigned],
    `location_results` {id: the engine's answer, for every placement tried},
    `placement_requests` {id: the entry tried}, `placements_ok`, `to_buffer` (a
    same-slot swap's old spool) and `warning` (what wasn't placed, for a page
    from before 40.7). `success` stays true whenever spools were created: an
    older page would otherwise let the user Create again and duplicate them."""
    data = request.json
    filament_id = data.get('filament_id')
    filament_data = data.get('filament_data')
    spool_data = data.get('spool_data')
    quantity = int(data.get('quantity', 1))
    # Optional per-spool override list. When present, drives the spool count
    # (one created per entry) and merges onto spool_data per index. Used by
    # the per-spool Prusament scan flow in Step 3 of the wizard so each box's
    # actual weight / manufacture date / product URL lands on the right spool.
    spool_overrides = data.get('spool_overrides')

    created_spool_ids = []

    try:
        # Group 40.7: where each new spool goes, decided before anything is created
        # (the filament included), so a refused place leaves nothing behind.
        wants = []
        spool_iter = []
        if spool_data:
            if spool_overrides and isinstance(spool_overrides, list):
                spool_iter = spool_overrides
            else:
                spool_iter = [None] * quantity
            wants = _create_wants(data, spool_data, spool_iter)
            refused = _create_refusal(wants)
            if refused:
                reason, why = refused
                msg = f"{why.rstrip('.')}. Nothing was created."
                state.add_log_entry(f"⚠️ Not created: {msg}", "WARNING", "ffaa00")
                return jsonify({"success": False, "blocked_reason": reason, "msg": msg,
                                "created_spools": []})
            # Group 40.7 review: a slotless box placement stores; an older page
            # never loads a toolhead.
            wants = _create_guards(data, wants)

        # Step 1: Resolve Filament
        made_filament = False      # Group 67.5: this request made it (the answer's words)
        if not filament_id and filament_data:
            # New filaments auto-flag for label print so they show up in the
            # Backlog immediately. The user's first physical scan of the new
            # FIL:NN label flips it to False (positive verification).
            extra = filament_data.get('extra', {})
            if 'needs_label_print' not in extra:
                extra['needs_label_print'] = True
            filament_data['extra'] = extra

            # Create a brand new filament
            new_fil = spoolman_api.create_filament(filament_data)
            if new_fil and 'id' in new_fil:
                filament_id = new_fil['id']
                made_filament = True
            else:
                # Group 67.5: in words (no Spoolman address), the raw text in hub.log. It
                # said "Failed to create new Filament in Spoolman.", whatever the reason.
                err = spoolman_api.LAST_SPOOLMAN_ERROR
                state.logger.warning(f"Wizard create: the new filament was refused: {err or '(no reason given)'}")
                if _create_may_have_landed(new_fil, err):
                    # The review of Group 67 (B1): its answer was lost, so it may be in
                    # Spoolman, and Create pressed again would make it twice.
                    words = ("FCC couldn't tell whether the filament was created: "
                             + _lost_create_words(err, "filament")
                             + " Search for it before creating it again: if it is there, choose it under "
                               "Existing Filament to add its spools.")
                    state.add_log_entry("⚠️ Wizard: " + html.escape(words, quote=False), "WARNING", "ffaa00")
                    return jsonify({"success": False, "may_have_saved": True, "msg": words})
                return jsonify({"success": False, "msg": "Couldn't create the filament: " + (
                    _sentence(spoolman_api.refusal_words(err)) if err
                    else "Spoolman didn't create it, and gave no reason.")})
        
        if not filament_id:
            return jsonify({"success": False, "msg": "Missing Filament ID or valid Filament Data."})

        # Step 2: Create Spool(s)
        if spool_data:
            spool_data['filament_id'] = filament_id

            # New spools auto-flag for label print (same rationale as new
            # filaments above). Set on spool_data so per-spool overrides
            # inherit unless they explicitly override `needs_label_print`.
            sp_extra = spool_data.get('extra')
            if sp_extra is None:
                sp_extra = {}
                spool_data['extra'] = sp_extra
            if 'needs_label_print' not in sp_extra:
                sp_extra['needs_label_print'] = True

            # Group 10.3: explicit default-to-Unassigned. The wizard already
            # sends `location: ''` when the user leaves the combobox blank, but
            # if a future caller drops the field entirely or sends None,
            # fall through to '' so spoolman_api.create_spool's UNASSIGNED-coerce
            # path receives a string rather than letting Spoolman invent state.
            if spool_data.get('location') is None:
                spool_data['location'] = ''

            # Per-spool override list takes precedence over `quantity` when present
            # (`spool_iter`, decided above). Each entry shallow-merges onto
            # spool_data, with `extra` deep-merged so per-spool fields (e.g.
            # prusament_manufacturing_date) don't clobber wizard-wide extras (e.g.
            # needs_label_print).
            created = []   # (index into spool_iter, new spool id), for the placements
            refusals = []  # Group 67.5: each failed create's LAST_SPOOLMAN_ERROR, in order
            lost = []      # the review of Group 67 (B1): each create whose answer was lost, likewise
            for index, override in enumerate(spool_iter):
                payload = dict(spool_data)
                if override:
                    base_extra = dict(payload.get('extra') or {})
                    override_extra = override.get('extra') or {}
                    payload.update({k: v for k, v in override.items() if k != 'extra'})
                    if base_extra or override_extra:
                        base_extra.update(override_extra)
                        payload['extra'] = base_extra
                # Group 40.7: created Unassigned, then placed through the engine below.
                payload['location'] = ''
                new_spool = spoolman_api.create_spool(payload)
                if new_spool and 'id' in new_spool:
                    created_spool_ids.append(new_spool['id'])
                    created.append((index, new_spool['id']))
                else:
                    # Group 67.5: with its reason (it logged only that one failed). The
                    # review of Group 67 (B1): one whose answer was lost may have made it.
                    err = spoolman_api.LAST_SPOOLMAN_ERROR
                    (lost if _create_may_have_landed(new_spool, err) else refusals).append(err)
                    state.logger.error(f"Wizard create: new spool {index + 1} of {len(spool_iter)} for "
                                       f"filament #{filament_id} wasn't created: {err or '(no reason given)'}")

            # Group 67.5: why the last refused spool create was refused, in words.
            why = (_sentence(spoolman_api.refusal_words(refusals[-1])) if refusals and refusals[-1]
                   else "Spoolman didn't create it, and gave no reason.")
            # Surface failure when spool creation was requested but produced
            # zero results — otherwise the wizard reports "Success!" and the
            # user only notices the missing spools much later. Group 67.5: in
            # words; a filament this request made is named, so it isn't made twice
            # (Create, pressed again, makes another).
            if lost:
                # The review of Group 67 (B1): a spool whose answer was lost may be in
                # Spoolman, so it is never told as one that wasn't made (Create, pressed
                # again, made it twice).
                create_warning = _spools_maybe_created_words(
                    filament_id, made_filament, len(created_spool_ids), lost, refusals)
                state.add_log_entry("⚠️ Wizard: " + html.escape(create_warning, quote=False),
                                    "WARNING", "ffaa00")
                if not created_spool_ids:
                    return jsonify({"success": False, "may_have_saved": True, "filament_id": filament_id,
                                    "created_spools": [], "filament_made": made_filament,
                                    "msg": create_warning})
            elif len(created_spool_ids) == 0:
                # The review of Group 67 (B1): `filament_made`, so the page keeps Create off
                # (pressed again, it made the filament twice).
                return jsonify({
                    "success": False,
                    "filament_id": filament_id,
                    "created_spools": [],
                    "filament_made": made_filament,
                    "msg": (f"Filament #{filament_id} is saved, but no spool was created: {why} Choose "
                            f"#{filament_id} under Existing Filament to add its spools, so the filament "
                            f"isn't made twice." if made_filament else f"No spool was created: {why}"),
                })
            elif refusals:
                # Group 67.5: some were made and some weren't; it answered success alone.
                asked = len(created_spool_ids) + len(refusals)
                create_warning = f"Only {len(created_spool_ids)} of the {asked} new spools were created: {why}"
                state.add_log_entry(
                    f"⚠️ Wizard: only {len(created_spool_ids)} of the {asked} new spools of filament "
                    f"#{filament_id} were created: {html.escape(why, quote=False)}", "WARNING", "ffaa00")

        out = {
            "success": True,
            "filament_id": filament_id,
            "created_spools": created_spool_ids
        }
        if spool_data and (refusals or lost):
            out["create_warning"] = create_warning
        if spool_data and (isinstance(data.get('placements'), list) or any(wants)):
            out.update(_place_created(created, wants, data))
        return jsonify(out)

    except Exception as e:
        state.logger.error(f"Wizard Creation Error: {e}")
        return jsonify({"success": False, "msg": str(e)})


_WEIGH_MODES = ("gross", "net", "additive", "set_used")


def _weigh_from(data):
    """Group 65.3: what a weigh screen did with a save, from the request's top-level
    `weigh` ({source, mode, reading, tare, tare_skipped}), else None: absent, not an
    object, an unknown mode, or a reading or empty-spool weight that isn't a finite
    number of at least 0 is ignored as a whole, and the save and its line are as
    before. `source` is "quick_weigh" or "weigh_out" ('' for anything else)."""
    w = data.get('weigh') if isinstance(data, dict) else None
    if not isinstance(w, dict):
        return None
    mode = str(w.get('mode') or '').strip().lower()
    if mode not in _WEIGH_MODES:
        return None
    figures = {}
    for key in ("reading", "tare"):
        v = w.get(key)
        if v is None:
            figures[key] = None
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
            return None
        figures[key] = float(v)
    source = str(w.get('source') or '')
    return {"source": source if source in ("quick_weigh", "weigh_out") else "", "mode": mode,
            "reading": figures["reading"], "tare": figures["tare"], "tare_skipped": w.get('tare_skipped') is True}


def _weighed_g(weigh):
    """Group 65.3: the filament a weighing measured, before any cap: the reading less
    the empty spool for Gross, the reading for Net. None for a hand edit (Additive, Set
    Used, a skipped empty weight) or a figure the request didn't carry."""
    if not weigh or weigh.get('tare_skipped') or weigh.get('reading') is None:
        return None
    if weigh['mode'] == 'net':
        return weigh['reading']
    if weigh['mode'] == 'gross' and weigh.get('tare') is not None:
        return weigh['reading'] - weigh['tare']
    return None


def _log_manual_weight_change(spool_id, pre, post, weigh=None):
    """24.F — write a before➔after Activity-Log breakdown for a MANUAL weight
    adjustment (mirrors the auto-deduct wording at _apply_usage_to_printer).

    Shared by every manual weight funnel — the generic /api/spool/update and
    the wizard edit-spool save — so "all manual weight adjustments display a
    breakdown" holds consistently. Best-effort: a log failure never breaks the
    caller's response. A `pre` (the pre-update snapshot) that isn't the spool's
    own record (a get_spool blip) gives no made-up 0.0g "before" values: the line
    says "(before not read)" (Group 67.1; it used to skip the line, so a save
    after a blip left no line at all). Callers gate on a weight field actually being dirty
    so non-weight edits never reach here. The L200 Prusament correction has its
    own dedicated log and does NOT route through this.

    Group 65.3 (Derek, 2026-11-03: weigh-in drift, step 1): a weigh screen's save
    says what it did (`weigh`, _weigh_from). A Gross or Net reading is a weighing:
    "⚖️ Weighed — Spool #57: 655.0 g left (scale 875 g − empty spool 220 g). FCC
    expected 654.7 g: 0.3 g heavier. (used 345.3g ➔ 345.0g)", Net's sum "(empty spool
    taken off by hand)", a capped reading said, and "FCC expected" only from the
    spool's own record (_is_spool_record; get_spool hands back Spoolman's 404 or 5xx
    body as a dict), or, when a print FCC hasn't charged yet used the spool, that
    print named instead of a comparison (print_deduct.uncharged_print_for). Additive,
    Set Used and a skipped empty weight are "✏️ Weight edited by hand". No `weigh`:
    today's line, byte for byte. A `pre` that isn't the spool's own record gives no
    expectation and no made-up "before" figures (the old line read them as 0.0g).

    Group 49.2b: it also hands the write to stock_report's low-stock check (one
    WARNING when the spool's filament just went under `low_stock_g`, or out of
    stock), which runs off the request thread and can't fail the caller.
    """
    try:
        def _wf(d, k):
            v = (d or {}).get(k)
            return float(v) if isinstance(v, (int, float)) else 0.0
        own = _is_spool_record(pre, spool_id)
        old_rem, new_rem = _wf(pre, 'remaining_weight'), _wf(post, 'remaining_weight')
        old_used, new_used = _wf(pre, 'used_weight'), _wf(post, 'used_weight')
        old_init, new_init = _wf(pre, 'initial_weight'), _wf(post, 'initial_weight')
        total_note = (f"  [total {old_init:.1f}g ➔ {new_init:.1f}g]"
                      if own and abs(old_init - new_init) >= 0.05 else "")
        color = (spoolman_api.format_spool_display(post) or {}).get('color', '888888')
        used_note = (f"(used {old_used:.1f}g ➔ {new_used:.1f}g)" if own
                     else f"(used {new_used:.1f}g; before not read)")
        measured = _weighed_g(weigh)
        if measured is not None:
            line = f"⚖️ Weighed — Spool #{spool_id}: {measured:.1f} g left " + (
                f"(scale {weigh['reading']:g} g − empty spool {weigh['tare']:g} g)." if weigh['mode'] == 'gross'
                else "(empty spool taken off by hand).")
            recorded = stock_report.remaining_g(post)
            cap = spoolman_api.effective_initial_weight(post)
            if recorded is not None and measured > recorded + 0.05:
                line += (f" That's more than its {cap:g} g total, so FCC recorded {recorded:.1f} g."
                         if cap is not None else f" FCC recorded {recorded:.1f} g.")
            elif recorded is not None and measured < recorded - 0.05:
                line += f" The scale read less than the empty spool, so FCC recorded {recorded:.1f} g."
            expected = stock_report.remaining_g(pre) if own else None
            if expected is not None:
                # Imported here: app.py imports print_deduct after this module, and an
                # import at the top would load it (and register its routes) first.
                import print_deduct  # type: ignore
                import print_monitor  # type: ignore
                # ... or, since Group 72, a print still running that FCC has it down for.
                unpaid = print_deduct.uncharged_print_for(spool_id) or print_monitor.running_print_for(spool_id)
                job = (f"job {html.escape(str((unpaid or {}).get('job_id')), quote=False)} on "
                       f"{html.escape(str((unpaid or {}).get('printer_name')), quote=False)}")
                if unpaid and unpaid.get("sure", True):
                    line += f" FCC expected {expected:.1f} g, but {job}, which used this spool, isn't charged yet."
                else:
                    diff = measured - expected
                    line += (f" FCC expected {expected:.1f} g: "
                             + ("the same." if abs(diff) < 0.05
                                else f"{abs(diff):.1f} g {'heavier' if diff > 0 else 'lighter'}."))
                    if unpaid:
                        # Group 65 review (RW1): a print that may have used it, beside the
                        # comparison (FCC can't say it did).
                        line += f" {job[0].upper()}{job[1:]}, which may have used this spool, isn't charged yet."
            state.add_log_entry(f"{line} {used_note}{total_note}", "INFO", color)
            return
        title = "✏️ Weight edited by hand" if weigh else "✏️ Weight updated"
        if own:
            state.add_log_entry(
                f"{title} — Spool #{spool_id}: "
                f"[{old_rem:.1f}g ➔ {new_rem:.1f}g remaining] "
                f"{used_note}{total_note}",
                "INFO", color)
        else:
            state.add_log_entry(f"{title} — Spool #{spool_id}: {new_rem:.1f}g remaining {used_note}",
                                "INFO", color)
    except Exception as _log_e:
        state.logger.warning(f"24.F weight-log skipped for spool {spool_id}: {_log_e}")
    # Group 49.2b: one Activity Log warning when this write took the spool's
    # filament under the low-stock line (or out of stock). The write has landed;
    # the check runs on its own thread and never raises into the caller.
    try:
        stock_report.check_after_weight_change(spool_id, pre, post)
    except Exception as _stock_e:
        state.logger.debug(f"49.2b low-stock check skipped for spool {spool_id}: {_stock_e}")


def _take_archived_off(sid, original, written, dirty, moving=True, report=None):
    """Group 40.7 review (wizard-archive-before-asked-move) — an edit that
    archived the spool (it weighed it out to empty, or ticked Archived) AND
    changes its Location. The edit's first write names where the spool still is,
    so update_spool's archive edge archived it IN PLACE: on its head, with its
    trail, its single-slot box still attached. The engine's move came after, and
    a move it asked about (the head is printing) or refused left it there,
    archived ON the head and hidden from FCC's views, and a later weight fix
    unarchived it on that head next to whatever was loaded since.

    So before the move, this writes the archive edge's own outcome: location ''
    and the trail cleared (`_TRAIL_KEYS`, as _direct_location_write blanks them)
    and the spool's own single-slot box released, unasked even mid-print, as the
    archive edge has always taken a used-up spool off its head. `archived: True`
    rides along (belt and braces since Group 51.1, when a write without a weight
    stopped counting as a refill). No
    `fcc_pre_archive_location` note: the user asked for the spool elsewhere, so a
    later refill must not put it back here. The move then starts from Unassigned
    (it asks about nothing it leaves) and stores the spool, never loading the
    head a slot feeds (api_edit_spool_wizard); when it doesn't land, the spool
    is archived and Unassigned, which is where an archive without a move leaves it.

    `original` / `written` / `dirty`: the spool before the edit, the edit's first
    write's answer and what that write sent. Whether it archived the spool is
    the answer's `archived` (Spoolman answers the whole record), else a re-read,
    and only when the write touched a weight or Archived. Returns the LocationID
    it was taken off, or None (nothing archived here, already Unassigned, or the
    write failed: then the move runs from where it is, as before).

    Group 63 review: a Save that archives with no move (`moving=False`) notes the
    head it takes the spool off, as the archive edge does (K16: a tick on a head
    noted nothing, so its refill never asked); a weigh to empty whose archive edge
    took the spool off already writes nothing more (K30: this write cleared the
    head note the edge had just written whenever the record held an older note).
    A take-off write that fails is written down for archive_takeoff's retries
    (C2: the spool is archived on its head, hidden), and `report['stuck_at']`
    names the place it is still at."""
    was = _loc_key((original or {}).get('location'))
    if not was or (original or {}).get('archived'):
        return None
    if not any(k in (dirty or {}) for k in ('used_weight', 'initial_weight', 'archived')):
        return None
    if isinstance(written, dict) and 'archived' in written:
        archived_now = bool(written.get('archived'))
    else:
        rec = spoolman_api.get_spool(sid)
        archived_now = bool(isinstance(rec, dict) and rec.get('id') is not None and rec.get('archived'))
    if not archived_now:
        return None
    if not moving:
        # A Save that archives without a move: taken off only a head (a one-spool
        # place), where an archived spool is invisible (2026-10-20 review,
        # engine-1); anywhere else it stays filed where it is, archived.
        # Group 63 review, round 2: a locations.json FCC can't read (corrupt, or
        # refused by the disk) can't say whether `was` is a head: the spool stays
        # where it is and the Save says so (report['unread']), never raising after
        # the spool's own write landed. Round 3: only while it is still filed
        # there. A weigh to empty's archive edge takes it off any place itself, and
        # the Save said it "stays hidden" at a place it had just left.
        blanked = isinstance(written, dict) and 'location' in written and not _loc_key(written.get('location'))
        try:
            locations_db.forget_read_failure()
            listed = locations_db.load_locations_list() or []
            unread = locations_db.last_read_failed() is True
        except locations_db.LocationsCorruptError:
            listed, unread = [], True
        if unread:
            if isinstance(report, dict) and not blanked:
                report['unread'] = was
            return None
        rows = {str(r.get('LocationID', '')).strip().upper(): r for r in listed if isinstance(r, dict)}
        if not logic._holds_one_spool(was, locations_db.get_active_printer_map(listed) or {}, rows):
            return None
        if blanked:
            # The archive edge took it off already (a weigh to empty): it noted the
            # head and let the box go. Nothing more to write (K30).
            return was
    pre_extra = original.get('extra') if isinstance(original.get('extra'), dict) else {}
    extra = {k: '' for k in _TRAIL_KEYS if str(pre_extra.get(k) or '').strip().strip('"')}
    # Group 63.1: an archive's notes, by the one rule (spoolman_api._archive_note_extras).
    # Moving, no place is noted (the user asked for the spool somewhere else), so an
    # older note is cleared; with no move, the head it leaves is noted, as the archive
    # edge notes it (K16). The before-the-box note is used up either way (63.4).
    extra.update(spoolman_api._archive_note_extras(pre_extra, '' if moving else was))
    payload = dict({'location': '', 'archived': True}, **({'extra': extra} if extra else {}))
    res = spoolman_api.update_spool(sid, payload)
    if not res:
        err = spoolman_api.LAST_SPOOLMAN_ERROR or "Spoolman rejected the update"
        esc_was = html.escape(was, quote=False)
        state.add_log_entry(f"❌ #{sid} was archived but is still filed on {esc_was}: FCC couldn't take it "
                            f"off ({html.escape(str(err), quote=False)})", "ERROR", "ff4444")
        # C2: written down, so archive_takeoff's retries, its listed line and the
        # hook before a move onto the head cover it, as for a weigh's (63.2).
        recorded = True
        try:
            archive_takeoff.note_stuck(sid, was, err)
        except Exception as e:
            recorded = False
            state.add_log_entry(f"❌ #{sid} couldn't be written down to be taken off {esc_was} later "
                                f"({html.escape(str(e), quote=False)}): set its Location to Unassigned to "
                                f"finish it", "ERROR", "ff4444")
        if isinstance(report, dict):
            report['stuck_at'] = was
            if not recorded:
                # Review round 2: nothing retries it, so the Save never says "keeps trying".
                report['stuck_unrecorded'] = True
        return None
    logic.release_box_after_direct_write(sid, original, res)
    state.add_log_entry(f"📦 #{sid} is archived ({_archived_why(written)}), so it was taken off {was}"
                        f"{' before its move' if moving else ''}", "INFO", "00ccff")
    return was


def _archived_on_head(rec):
    """Review round 3: the toolhead an archived spool sits ON (63.2's spool FCC
    couldn't take off, or one moved there while archived), by the engine's
    one-spool rule (locations_db.head_holds_one_spool), as its record writes it;
    else ''. A locations.json FCC can't read answers '': the refill edge then
    decides, with 42.3c's warning."""
    if not isinstance(rec, dict) or not rec.get('archived'):
        return ''
    where = str(rec.get('location') or '').strip().strip('"').strip()
    if not _loc_key(where):
        return ''
    printer_map, rows = spoolman_api._places()
    if rows is None:
        return ''
    return where if locations_db.head_holds_one_spool(where, printer_map, rows) else ''


def _archived_why(rec):
    """Why a Save left a spool archived, in the note's words: "used up" when its
    record has no filament left, else the user's own tick."""
    left = logic._filament_left_g(rec) if isinstance(rec, dict) else None
    return "Archived is ticked" if left is not None and left >= logic.UNARCHIVE_ON_LOAD_MIN_G else "used up"


def _archived_off_note(sid, was, rec=None):
    return f"#{sid} is archived ({_archived_why(rec)}), so it was taken off {was}: it is Unassigned."


def _takeoff_words(spool_id, report):
    """What an Edit Spool Save says about a take-off it couldn't make (Group 63
    review): written down for archive_takeoff's retries ("keeps trying"), not
    written down (nothing retries it: the person finishes it), or a place FCC
    couldn't check (its list of places unreadable)."""
    words = []
    stuck_at = (report or {}).get('stuck_at')
    if stuck_at and (report or {}).get('stuck_unrecorded'):
        words.append(f"#{spool_id} is archived but still at {stuck_at}: FCC couldn't take it off there, "
                     f"and couldn't note it to try again: set its Location to Unassigned to finish it.")
    elif stuck_at:
        words.append(f"#{spool_id} is archived but still at {stuck_at}: FCC couldn't take it off there, "
                     f"and keeps trying.")
    unread_at = (report or {}).get('unread')
    if unread_at:
        words.append(f"#{spool_id} is archived at {unread_at}, and FCC couldn't read its list of places to "
                     f"check whether that is a toolhead: if it is, set its Location to Unassigned, or it stays "
                     f"hidden there.")
    return words


def _edit_wrote_place(original, written, new_location):
    """Group 63 review (K01 / K02): where an Edit Spool Save's own write left the
    spool, when it moved it and no Location move was asked: {location_now,
    location_where}, else {}. update_spool's edges move a spool themselves (a
    refill takes it off the head it was archived on, or sends it back to its
    note's place; an archive takes it off its place). The wizard's Location field
    showed where it was before, and its next Save sends the field: a move back
    onto the head, unloading the spool loaded there since."""
    if new_location is not None or not isinstance(written, dict) or 'location' not in written:
        return {}
    now = str(written.get('location') or '').strip().strip('"')
    if _loc_key(now) == _loc_key((original or {}).get('location')):
        return {}
    return {"location_now": now, "location_where": now or 'Unassigned'}


# What an Edit Spool Save's line doesn't name: each has a line of its own (the weights:
# _log_manual_weight_change; Archived: update_spool's; the Location: the move's).
_SPOOL_LOGGED_ELSEWHERE = ('used_weight', 'initial_weight', 'archived', 'location')
_SPOOL_FIELD_WORDS = {'spool_weight': 'Empty spool weight', 'price': 'Price', 'comment': 'Comment',
                      'lot_nr': 'Lot number', 'first_used': 'First used', 'last_used': 'Last used'}


def _spool_value_words(key, v, extra, exact=False):
    """A spool field's value as its edit line shows it: on one line, cut to 60 characters
    (not escaped: the line is, at the log call). `exact`: a number unrounded."""
    if extra:
        v = _unwrapped(v)
        if (spoolman_api._FCC_EXTRA_FIELD_TYPES['spool'].get(key) == 'boolean'
                and str(v).lower() in ('true', 'false')):
            v = str(v).lower() == 'true'
    if isinstance(v, bool):
        return 'Yes' if v else 'No'
    if isinstance(v, (int, float)):
        text = str(v).removesuffix('.0') if exact else f"{v:.2f}".rstrip('0').rstrip('.')
        return f"{text} g" if key == 'spool_weight' and not extra else text
    s = " ".join(str(v).split()) or "(blank)"   # only spaces
    return s if len(s) <= 60 else s[:57] + "…"


def _spool_edit_changes(before, asked, uncleared=()):
    """"Label: old → new" for each field an Edit Spool Save changed. `before`: the spool
    as read before the write; `asked`: the changes the Save sent. A field Spoolman leaves
    out of a record is blank, and so is an unticked box it never held: no change."""
    before_extra = before.get('extra') if isinstance(before.get('extra'), dict) else {}
    rows = [(k, v, False) for k, v in asked.items()
            if k != 'extra' and k not in _SPOOL_LOGGED_ELSEWHERE]
    rows += [(k, v, True) for k, v in (asked.get('extra') or {}).items()
             if k not in spoolman_api.SYSTEM_MANAGED_EXTRAS]
    parts = []
    for key, new, extra in rows:
        old = before_extra.get(key) if extra else before.get(key)
        blank = spoolman_api._extra_is_blank if extra else (lambda v: v is None or v == '')
        was_blank = blank(old)
        clear = spoolman_api._is_delete_sentinel(new) if extra else new is None
        if extra:
            label = spoolman_api._FCC_EXTRA_FIELD_LABELS['spool'].get(key) or key.replace('_', ' ').capitalize()
        else:
            label = _SPOOL_FIELD_WORDS.get(key) or key.replace('_', ' ').capitalize()
        old_words = '(empty)' if was_blank else _spool_value_words(key, old, extra)
        if clear or blank(new):
            if was_blank:
                continue
            new_words = '(not cleared)' if extra and key in uncleared else '(cleared)'
        else:
            new_words = _spool_value_words(key, new, extra)
            if was_blank:
                if extra and new_words == 'No' and (
                        isinstance(new, bool) or spoolman_api._FCC_EXTRA_FIELD_TYPES['spool'].get(key) == 'boolean'):
                    continue
            elif _same_value(_unwrapped(old) if extra else old, _unwrapped(new) if extra else new):
                continue
        if old_words == new_words and not was_blank:
            # Alike only as shown (rounded, cut, a line break): in full, else just that it changed.
            old_words, new_words = (_spool_value_words(key, v, extra, exact=True) for v in (old, new))
        parts.append(f"{label}: changed" if old_words == new_words else f"{label}: {old_words} → {new_words}")
    return parts


def _log_spool_edit(spool_id, before, after, asked):
    """One Activity Log line naming the spool and what the Save changed, none when only
    what has a line of its own did. Never fails the Save: its write has landed (27.8)."""
    try:
        uncleared = (after.get('fcc_uncleared_extras') or ()) if isinstance(after, dict) else ()
        parts = _spool_edit_changes(before, asked, uncleared)
        if not parts:
            return
        # Named from `before`: a write's answer keeps its extras as JSON text.
        ref = spoolman_api.spool_ref(before)
        state.add_log_entry(
            f"✏️ {state.esc(ref.get('display') or f'#{spool_id}')} edited — {state.esc(' · '.join(parts))}",
            "INFO", ref.get('color') or None)
    except Exception as e:
        state.logger.warning(f"Edit Spool log line for #{spool_id} skipped: {e}")


def _log_spool_unsure(spool_id, before, why):
    """An Edit Spool write whose answer was lost: said once, since the next Save finds no
    change to name. `why`: in words (refusal_words), never the raw error."""
    try:
        ref = spoolman_api.spool_ref(before)
        state.add_log_entry(
            f"⚠️ {state.esc(ref.get('display') or f'#{spool_id}')}: FCC couldn't tell whether its changes "
            f"saved: {state.esc(why)}", "WARNING", ref.get('color') or None)
    except Exception as e:
        state.logger.warning(f"Edit Spool warning line for #{spool_id} skipped: {e}")


def _is_spool_record(rec, spool_id):
    """True when `rec` is Spool `spool_id`'s own record (Group 53 review, r3-3): a
    dict whose id is the spool's, the id sent as a number or as text. get_spool
    hands back Spoolman's body whatever the status, so a 404's or a 5xx's JSON
    body is a truthy dict with no id. Read as the spool, Edit Spool diffed the form
    against it, every field came out dirty and was written, and a Location in the
    form was a move whose first write named where the body said the spool was:
    '' (Unassigned)."""
    if not isinstance(rec, dict) or isinstance(rec.get('id'), bool):
        return False
    try:
        return int(rec.get('id')) == int(spool_id)
    except (TypeError, ValueError):
        return False


def _pre_edit_read_refusal(spool_id, first):
    """Why Edit Spool's pre-edit read gave no spool, in words a person reads
    (Group 53 review, r3-3). Never LAST_SPOOLMAN_ERROR: get_spool doesn't set it,
    so it held an earlier write's refusal (since Group 53.2 a refused filament
    create's too), shown as the reason this edit failed.

    get_spool answers None when Spoolman didn't answer or sent no JSON, and
    Spoolman's own body otherwise, whatever the status: a 404's {"message": "No
    spool with ID 57 found."} and a 500's {"message": "database is locked"}
    alike. Only that second kind is asked again, through get_spool_answer, which
    says whether Spoolman answered "no such spool" (a dict with no id). A read
    with no answer isn't repeated: the edit has already waited for it.

    Group 67.1: get_spool now answers the record or None, so a 404 comes back as
    None too; the read's own outcome (spoolman_api.read_outcome) says it was
    Spoolman's 404. A stand-in that hands back an error body is still asked again."""
    if first is None and spoolman_api.read_outcome('spool', spool_id) == 'gone':
        return f"There is no Spool {spool_id} in Spoolman."
    if isinstance(first, dict):
        rec, answered = spoolman_api.get_spool_answer(spool_id)
        if answered and isinstance(rec, dict) and rec.get('id') is None:
            return f"There is no Spool {spool_id} in Spoolman."
    return (f"Couldn't read Spool {spool_id} from Spoolman before the edit, so nothing was saved. "
            f"Try again in a moment.")


@app.route('/api/edit_spool_wizard', methods=['POST'])
def api_edit_spool_wizard():
    """Endpoint to handle natively editing Filaments and Spools from the Wizard Edit UI.

    Group 40.7 (Derek, 2026-10-19, answer 7): a changed Location is a MOVE, as in
    Force Location. Every other edit is saved first (the spool, then the
    filament); the location then goes through the engine: Unassigned through
    perform_force_unassign, anything else through perform_smart_move (Smart Load,
    the active-print and "already fed" questions, the Printer-row refusal). A
    refused or asked move leaves the other edits saved. The request's extra
    fields, read only when the location changes (the move doors' contract):
      slot           an explicit slot (the picker's Swap / Overwrite)
      picked_slot    a free slot the picker chose, kept only while still free
      expected_feed  what that slot fed when the user chose it ('' = no toolhead)
      auto_deploy    false: store it there, never load the head the slot feeds
      confirmed_toolheads / confirmed_fed_heads / seen_printing   as at the doors
    A slot (`slot` / `picked_slot`) other than the spool's own in the box it is
    already in is a move too (a floating spool into a slot of its own box).
    Answer, when the location changes: `spool_saved` (every other edit is saved,
    also when there was none), `location_moved`, `location_result` (the engine's
    answer, untouched), `location_where` (where it landed, once moved),
    `location_now` (the LocationID it is filed on once moved, '' = Unassigned:
    the page's Location field shows it, so a second Save moves nothing; Group
    40.7 review) and `to_buffer` (a same-slot swap's old spool). `success` is
    true only when the move landed too; otherwise `msg` says what was saved and
    why it didn't move, in words a page from before 40.7 can show ("Saved your
    other changes, but #57 was not moved to LR-MDB-1: …"), `stale_page` marks a
    question such a page can't answer (logic.stale_fed_refusal, then
    stale_confirm_refusal), and `pick_refused` a refusal over the picker's own
    choice (_pick_refused: the page drops it and picks again).
    Group 40.7 review: an edit that archives the spool and changes its Location
    takes it off where it is first (_take_archived_off), so a move that is asked
    about or refused never leaves an archived spool on a head; the move then
    stores it (`auto_deploy: false`) and it stays archived (Group 51.1: a move's
    write is no refill, so it no longer needs archiving again where it lands)."""
    data = request.json
    spool_id = data.get('spool_id')
    filament_id = data.get('filament_id')
    filament_data = data.get('filament_data')
    spool_data = data.get('spool_data')
    # Group 64 fix review (FP2 / FP3): a used weight the page worked out as an addition,
    # and the used weight it was added to.
    additive = _additive_base(data)
    # Group 64 full review (PI2): whether that used weight is a scale reading.
    reading = _used_from_a_reading(data)

    if not spool_id:
        return jsonify({"success": False, "msg": "Missing Spool ID for edit session."})

    # Group 40.7: where the spool moves to ('' = Unassigned), when the edit moves it.
    new_location = None
    original_spool = None
    spool_res = None
    fil_res = None
    # Group 40.7 review: where an archived spool was taken off before its move.
    archived_off = None
    # Group 63 review (C2): where a take-off that failed left it ({'stuck_at': place}).
    takeoff_report = {}
    # Review round 3: the toolhead an archived spool sat on that the Save's first
    # write took it off, before its move.
    off_head = ''
    try:
        # 28.B5 — track whether the spool half actually persisted so a later
        # filament rejection reports partial success accurately (the spool write
        # commits BEFORE the filament write; a filament failure must not be
        # reported as if nothing landed).
        spool_committed = False
        fil_committed = False
        # Update Spool First
        if spool_data:
            # Prevent 500 errors by only passing actual changes to Spoolman
            spoolman_api.forget_read_outcomes()   # Group 67.1: _pre_edit_read_refusal asks why
            original_spool = spoolman_api.get_spool(spool_id)
            if _is_spool_record(original_spool, spool_id):
                dirty_spool_data = {}
                for k, v in spool_data.items():
                    if k == 'location':
                        # Group 40.7: a changed Location is a move, made through the
                        # engine below once the other edits are saved, never a
                        # direct write. One form (case, quotes, "UNASSIGNED"), so
                        # the same place typed differently moves nothing.
                        if _loc_key(v) != _loc_key(original_spool.get('location')):
                            new_location = _loc_key(v)
                        elif _loc_key(v) and _reslot_asked(data, original_spool, _loc_key(v)):
                            new_location = _loc_key(v)
                        continue
                    if k == 'used_weight' and _within_box_rounding(original_spool.get(k), v):
                        # Group 64 review (S2): Total Used shows the used weight to
                        # 0.1 g, so a page that sends the box as it drew it (any page
                        # before this release) rewrote 100.37 as 100.4 on a comment
                        # save, and stamped a weighing nobody made. Within half a
                        # step, the box wasn't changed: nothing is written.
                        continue
                    if k == 'spool_weight':
                        if v != original_spool.get('spool_weight'):
                            dirty_spool_data['spool_weight'] = v
                    elif k == 'extra':
                        # Diff extra fields via the shared helper. Strips
                        # system-managed keys (container_slot,
                        # physical_source, physical_source_slot) before the
                        # diff so the wizard CANNOT clobber a slotted
                        # spool's toolhead assignment regardless of what
                        # the JS sends — Item 4 fix in Feature-Buglist.
                        original_extra = original_spool.get('extra', {})
                        dirty_extra, stripped = spoolman_api.compute_dirty_extras(
                            original_extra, v,
                            system_managed=spoolman_api.SYSTEM_MANAGED_EXTRAS,
                        )
                        if stripped:
                            state.logger.warning(
                                f"edit_spool_wizard refused to write system-managed extras "
                                f"on spool {spool_id}: {stripped}. Use perform_smart_move / "
                                f"perform_smart_eject for these keys."
                            )
                        if dirty_extra:
                            dirty_spool_data['extra'] = dirty_extra
                    elif k in original_spool and original_spool[k] != v:
                        dirty_spool_data[k] = v
                    elif k not in original_spool:
                         dirty_spool_data[k] = v

                archived_at_place = bool(original_spool.get('archived')
                                         and _loc_key(original_spool.get('location')))
                if new_location is not None and archived_at_place:
                    # Group 63 review, round 2: a spool archived AT a place (63.2's
                    # stuck spool on its head) is never named where it is in this
                    # write: named, a refill or untick there brought it back in stock
                    # ON its head beside the spool loaded since. Left out, the refill
                    # edge's own rule decides (a head or a taken one-spool place: taken
                    # off first; anywhere else it stays), and it never restores a
                    # note's place for a spool filed somewhere.
                    # Review round 3: archived ON a toolhead, it comes off the head in
                    # this write (Unassigned, its trail blank, as the refill edge takes
                    # it off), so that edge asks nothing (its Activity Log line said
                    # "FCC asks where it goes", and nothing asked: the move decides),
                    # and a spool the Save leaves archived isn't left hidden on the
                    # head by a move that is asked about or refused. Round 4: whatever
                    # else the Save changes, nothing included (a Save that changed only
                    # the Location wrote nothing, so the spool stayed hidden on the
                    # head, a print question named it, and a single-slot box another
                    # spool runs from was let go), and an older pre-archive note is
                    # written '' (the moving rule, _take_archived_off's: the person
                    # asked for the spool elsewhere, so a later refill restores no
                    # older place).
                    off_head = _archived_on_head(original_spool)
                    if off_head:
                        spoolman_api._take_off_on_refill(dirty_spool_data, original_spool)
                        pre_extra = original_spool.get('extra') if isinstance(original_spool.get('extra'), dict) else {}
                        extra = spoolman_api._extra_of(dirty_spool_data)
                        for key, value in spoolman_api._archive_note_extras(pre_extra, '').items():
                            extra.setdefault(key, value)
                elif new_location is not None and dirty_spool_data:
                    # update_spool's archive and unarchive edges move a spool
                    # themselves when a write names no location (to Unassigned, or
                    # back where it was archived from), and they have always left a
                    # location the caller named alone. The move is the engine's, so
                    # this write names where the spool is now.
                    dirty_spool_data['location'] = original_spool.get('location') or ''
                spool_data = dirty_spool_data
                state.logger.info(f"DIRTY SPOOL DATA (Spool #{spool_id}): {dirty_spool_data}")
                moved = _addition_base_moved(spool_id, original_spool, additive, dirty_spool_data)
                if moved:
                    return jsonify({"success": False, "details_changed": True, "msg": moved, "error": moved})
            else:
                # 27.1 — a Spoolman blip on the pre-fetch (get_spool -> None)
                # must NOT degrade into a raw full-overwrite PATCH: without the
                # original we can't run the dirty-diff OR the SYSTEM_MANAGED
                # strip, so forwarding the raw payload would ship container_slot
                # / physical_source verbatim and reopen the Item-4 slot-clobber
                # window (the April-outage class the write-surface conventions
                # exist to prevent). Fail closed and surface the error.
                # Group 53 review (r3-3): in words of its own, never
                # LAST_SPOOLMAN_ERROR, which get_spool doesn't set (it showed an
                # earlier write's refusal as this edit's reason).
                err = _pre_edit_read_refusal(spool_id, original_spool)
                state.logger.warning(
                    f"edit_spool_wizard: pre-edit get_spool({spool_id}) gave no spool "
                    f"({str(original_spool)[:200]}); refusing to write a raw-payload PATCH. {err}")
                return jsonify({
                    "success": False,
                    "msg": f"Failed to update Spool {spool_id}: {err}",
                    "error": err,
                })

            if spool_data:
                # Group 64.2 (1): a weight write waits for a print's charge of it.
                stamp_at = time.time()
                stamped = False
                asked = copy.deepcopy(spool_data)   # update_spool changes what it is handed
                with _weight_lock(spool_id, spool_data):
                    spool_res = spoolman_api.update_spool(spool_id, spool_data)
                    if spool_res and _edit_save_weighed(spool_data, data, additive, reading):
                        # Group 64 fix review (FS3): inside the lock, so a print's charge
                        # waiting on this write finds the stamp with the new weight (it
                        # read the weight and no stamp, and held the print as one FCC
                        # can't place). An addition is no weighing (FP3), nor a figure
                        # typed in the box or a scan's digits left there (PI2).
                        weigh_stamps.note(spool_id, "Edit Spool", at=stamp_at,
                                          scale=_reading_is_scale(data),
                                          left=_edit_stamp_left(spool_res, filament_data),
                                          read=_reading_read(data))
                        stamped = True
                if not spool_res:
                    raw_err = spoolman_api.LAST_SPOOLMAN_ERROR
                    err = raw_err or "Spoolman rejected the update"
                    # Group 63 review (C4): a write whose answer was lost may have
                    # landed. update_spool read an archive or an un-archive back
                    # itself (Group 63.5); landed, it is this Save's answer, with
                    # the refill question and the 42.3c warning it carries.
                    lost = spoolman_api.take_unanswered(spool_id)
                    unsure = False
                    if (lost is not None and lost.get('landed')
                            and _is_spool_record(lost.get('record'), spool_id)):
                        state.logger.warning(f"Spool #{spool_id}: the edit's answer was lost ({err}), "
                                             f"but a read-back shows it landed")
                        spool_res = dict(lost['record'])
                        if lost.get('warning'):
                            spool_res['fcc_warning'] = lost['warning']
                        if isinstance(lost.get('refill_ask'), dict):
                            spool_res['fcc_refill_ask'] = lost['refill_ask']
                    elif lost is None and off_head and _write_may_have_landed(err):
                        # Review round 4: round 3's take-off of a spool archived on a
                        # head (location '' and its trail blank, maybe nothing else)
                        # is no archive or un-archive, so update_spool read nothing
                        # back: it is read here, as /api/spool/update reads a write
                        # nobody read. Landed, the Save goes on as saved (the box let
                        # go, the move from Unassigned); it said "Nothing was saved"
                        # while the spool had come off its head, and its single-slot
                        # box stayed attached there for good.
                        back, _answered = spoolman_api.get_spool_answer(spool_id)
                        landed = spoolman_api.landed_as_sent(back, spool_data) if isinstance(back, dict) else None
                        if landed and _is_spool_record(back, spool_id):
                            state.logger.warning(f"Spool #{spool_id}: the edit's answer was lost ({err}), "
                                                 f"but a read-back shows it landed")
                            spool_res = dict(back)
                        elif landed is None:
                            # Can't tell: written down, so archive_takeoff takes it off
                            # the head if it is still archived there, and forgets it
                            # quietly if it came off (K26's rule for a lost weigh).
                            unsure = True
                            try:
                                archive_takeoff.note_stuck(spool_id, off_head, err, quiet=True)
                            except Exception as e:
                                state.logger.warning(f"63.2: #{spool_id}'s lost take-off couldn't be "
                                                     f"written down: {e}")
                if not spool_res:
                    failed = {
                        "success": False,
                        "msg": f"Failed to update Spool {spool_id}: {err}",
                        "error": err,
                    }
                    # The check of the review's fixes ([7]): a write whose answer was lost and
                    # that nothing read back may have landed, and the page's next Save then
                    # sends its weight boxes as they stand (a figure put back after it matched
                    # the page's baseline and was left out, while this write may have written
                    # the other one). Not for a refusal Spoolman answered, nor one a read-back
                    # found unwritten.
                    if unsure or (lost is not None and lost.get('landed') is None) or (
                            lost is None and not off_head and _write_may_have_landed(err)):
                        failed["may_have_saved"] = True
                        # The check's round 2 (F1): said so, in words, as the filament half's
                        # lost answer is, never "Failed to update" with requests' own text
                        # (Spoolman's address in it) for a write that may well have landed.
                        # Saving again is safe: the page sends what this Save carried as its
                        # boxes stand (_wizWeightsUnsure), and an addition whose base moved is
                        # refused (_addition_base_moved). With no error recorded, nothing says
                        # Spoolman refused it: the filament half's words for that.
                        said = (spoolman_api.refusal_words(err) if raw_err
                                else "Spoolman's answer couldn't be read.").rstrip()
                        if not said.endswith(('.', '!', '?')):
                            said += '.'
                        _log_spool_unsure(spool_id, original_spool, said)
                        failed["msg"] = (f"FCC couldn't tell whether Spool #{spool_id}'s changes saved: {said} "
                                         f"Save again to send them again.")
                    if new_location is not None:
                        failed.update(spool_saved=False, location_moved=False)
                        if unsure:
                            said = spoolman_api.refusal_words(err).rstrip()
                            if not said.endswith(('.', '!', '?')):
                                said += '.'
                            failed["may_have_saved"] = True
                            failed["msg"] = (f"Couldn't tell whether Spool #{spool_id} saved: {said} It may be off "
                                             f"{off_head} already, and was not moved to "
                                             f"{new_location or 'Unassigned'}: check where FCC shows it, then save "
                                             f"again.")
                        elif failed.get("may_have_saved"):
                            # The filament half's words (Group 66.9 review round 4, R4S2).
                            failed["msg"] += (f" #{spool_id} was not moved to {new_location or 'Unassigned'}: "
                                              f"that Save moves it too.")
                        else:
                            failed["msg"] += f" Nothing was saved, and #{spool_id} was not moved."
                    return jsonify(failed)
                spool_committed = True
                # Group 42 review: a write that changed the spool's location off a
                # head releases its own single-slot box. Since 40.7 a Location edit
                # is the engine's move (below), which releases the box itself, and
                # this write names where the spool already is, so only the archive
                # edge's own move off a head can reach here (it released already,
                # and a second release finds nothing to do).
                logic.release_box_after_direct_write(spool_id, original_spool, spool_res)
                # 24.F — the wizard edit-spool save is ALSO a manual weight surface.
                # Log the before➔after breakdown when a weight field was dirty
                # (`spool_data` is the dirty diff at this point; `original_spool` is
                # the pre snapshot — None when get_spool blipped, handled by helper).
                if any(k in spool_data for k in ("used_weight", "initial_weight")):
                    _log_manual_weight_change(spool_id, original_spool, spool_res)
                _log_spool_edit(spool_id, original_spool, spool_res, asked)
                if not stamped and _edit_save_weighed(spool_data, data, additive, reading):
                    # Group 64, Decision 1: when FCC weighed it, for a print charged later
                    # (here a write whose lost answer a read-back showed had landed; one
                    # that answered was stamped inside the lock, above).
                    weigh_stamps.note(spool_id, "Edit Spool", at=stamp_at, scale=_reading_is_scale(data),
                                      left=_edit_stamp_left(spool_res, filament_data),
                                      read=_reading_read(data))
                if new_location is not None:
                    # Group 40.7 review: an archived spool leaves where it is
                    # before its move, even if a filament rejection stops below.
                    archived_off = _take_archived_off(spool_id, original_spool, spool_res, spool_data,
                                                      report=takeoff_report)
                    if (off_head and not archived_off and isinstance(spool_res, dict)
                            and spool_res.get('archived')
                            and not _loc_key(spool_res.get('location'))):
                        # Review round 3: still archived (no refill), it was taken off
                        # its head by the first write; the rest of the Save reads it
                        # as one taken off before its move.
                        archived_off = off_head
                        state.add_log_entry(f"📦 #{spool_id} is archived, so it was taken off "
                                            f"{html.escape(off_head, quote=False)} before its move",
                                            "INFO", "00ccff")
                else:
                    # 2026-10-20 review (engine-1): a Save that archives a spool on a
                    # head (a tick, or a weight to 0) never leaves it archived ON the
                    # head, as the archive edge never left a used-up one there.
                    archived_off = _take_archived_off(spool_id, original_spool, spool_res, spool_data,
                                                      moving=False, report=takeoff_report)

        # Whether the Save leaves the spool archived: its write's answer (Spoolman
        # answers the whole record), else the record before it. In the wizard the
        # form's Archived box decides (Derek, 2026-10-20; 2026-10-20 review,
        # engine-2): a head refuses an archived spool ("untick Archived to load it")
        # and a box slot stores it, never loading its head. The page sets its box
        # from the answer's `archived_now` (engine-1: a box still ticked after the
        # spool came back into stock re-archived it ON the head at the next Save).
        if isinstance(spool_res, dict) and 'archived' in spool_res:
            archived_now = bool(spool_res.get('archived'))
        else:
            archived_now = bool((original_spool or {}).get('archived'))
        keep_archived = archived_now or archived_off is not None

        # Unassigned was asked, and taking an archived spool off made it so.
        unassigned_by_archive = archived_off is not None and new_location == ''

        # Update Filament Second (if applicable)
        if filament_id and filament_data:
            fil_res = spoolman_api.update_filament(filament_id, filament_data)
            if not fil_res:
                raw_err = spoolman_api.LAST_SPOOLMAN_ERROR
                err = raw_err or "Spoolman rejected the update"
                state.logger.warning(f"Failed to cleanly update Filament {filament_id} during spool edit: {err}")
                # 28.B5 — if the spool half already committed, say so (partial
                # persist reported honestly, not as a total failure). Retry is
                # benign: the spool diff comes up empty on the second pass.
                # Group 66.9 review round 2 (R2X-1): an answer lost may have landed,
                # so the page sends its Vendor box's manufacturer at the next Save.
                # Round 3 (R3S3 / R3W9): said in words a person reads (refusal_words:
                # requests' text, with Spoolman's address, reached the status line), and
                # a write whose answer was lost says it may have saved, never "rejected"
                # (told so, a person put the manufacturer back, and the Save that did
                # left it out as unchanged).
                may_have_saved = spoolman_api.write_may_have_landed(err)
                said = (spoolman_api.refusal_words(err) if raw_err
                        else "Spoolman's answer couldn't be read.").strip()
                if not said.endswith(('.', '!', '?')):
                    said += '.'
                lead = "Spool saved, but " if spool_committed else ""
                if may_have_saved:
                    msg = (f"{lead}FCC couldn't tell whether filament #{filament_id}'s changes saved: {said} "
                           f"Save again to send them again.")
                else:
                    msg = (f"{lead}{'f' if spool_committed else 'F'}ilament #{filament_id}'s changes weren't "
                           f"saved: {said}")
                failed = {
                    "success": False,
                    "msg": msg,
                    "error": err,
                    "spool_saved": spool_committed,
                    "filament_may_have_saved": may_have_saved,
                }
                if spool_committed:
                    # Group 63 review (C4): the spool's write landed, so what it did
                    # is answered as on a success: the Archived box, where it is now,
                    # and a refill's question (its note is used up, so nobody would
                    # ever ask again).
                    failed["archived_now"] = archived_now
                    failed.update(_edit_wrote_place(original_spool, spool_res, new_location))
                    if (new_location is None and isinstance(spool_res, dict)
                            and isinstance(spool_res.get('fcc_refill_ask'), dict)):
                        failed["refill_ask"] = spool_res['fcc_refill_ask']
                    if new_location is None and archived_off:
                        # Review round 2: the Save's own take-off moved it (a tick on a
                        # head): where it is now, never location_moved (the page's
                        # failure path reads location_now only without it).
                        failed.update(location_now='', location_where='Unassigned')
                        failed["msg"] += f" {_archived_off_note(spool_id, archived_off, spool_res)}"
                    # With a Location change too (review round 3): the move never
                    # runs on this path, so a take-off that failed before it left the
                    # spool where the words say.
                    for words in _takeoff_words(spool_id, takeoff_report):
                        failed["msg"] += f" {words}"
                if unassigned_by_archive:
                    failed["location_moved"] = True
                    failed["msg"] += f" {_archived_off_note(spool_id, archived_off)}"
                elif new_location is not None:
                    # Group 40.7: the move comes last, so nothing moved; saving
                    # again moves it (the spool's diff is empty by then). After words
                    # that say the filament's changes may have saved, no "either" (Group
                    # 66.9 review round 4, R4S2: it read as "weren't saved either").
                    failed["location_moved"] = False
                    failed["msg"] += ((f" #{spool_id} was not moved to {new_location or 'Unassigned'}: "
                                       f"that Save moves it too.") if may_have_saved else
                                      (f" #{spool_id} was not moved to {new_location or 'Unassigned'} "
                                       f"either: save again to move it."))
                    if archived_off:
                        failed["msg"] += f" {_archived_off_note(spool_id, archived_off)}"
                return jsonify(failed)
            fil_committed = True

        out = {"success": True, "spool_id": spool_id}
        if original_spool is not None:
            out["archived_now"] = archived_now
        warnings = []
        # Group 42.3c: see /api/spool/update. Review round 3: a refill that took the
        # spool off a one-spool place another spool holds says it is Unassigned
        # ("scan it to where you put it"), which a move that lands makes untrue: it
        # is said only when no move was asked, or the move didn't land.
        refill_warning = (spool_res.get('fcc_warning')
                          if spool_data and isinstance(spool_res, dict) else None)
        # 2026-10-21: a field the Save cleared that Spoolman still holds (its
        # write logged it; the page toasts `warning` at 7 s).
        for written in (spool_res if spool_data else None, fil_res if fil_committed else None):
            if isinstance(written, dict) and written.get('fcc_uncleared_note'):
                warnings.append(written['fcc_uncleared_note'])
        if new_location is not None:
            # Group 40.7: the Location, last, through the engine.
            if unassigned_by_archive:
                # Group 40.7 review: _take_archived_off made it Unassigned already.
                moved, result, stale = True, True, None
            else:
                try:
                    # An archived spool is stored, never loaded onto the head a
                    # box slot feeds (that would leave it archived on a head).
                    moved, result, stale = _wizard_move(
                        spool_id, new_location, data,
                        placement=dict(data, auto_deploy=False) if keep_archived else data,
                        # Where the first write left it (a refill may have taken it
                        # off its head: review round 2), else where it was.
                        current_loc='' if archived_off else (
                            spool_res.get('location') if isinstance(spool_res, dict) and 'location' in spool_res
                            else (original_spool or {}).get('location')),
                        keep_archived=keep_archived)
                except Exception as e:   # the other edits are saved: say so
                    state.add_log_entry(f"❌ Wizard edit: #{spool_id} was not moved to "
                                        f"{new_location or 'Unassigned'}: {state.esc(e)}", "ERROR", "ff4444")
                    moved, result, stale = False, {"status": "error", "msg": f"the move crashed ({e})"}, None
            out.update(spool_saved=True, location_moved=moved, location_result=result)
            if isinstance(result, dict) and result.get('to_buffer'):
                out["to_buffer"] = result['to_buffer']
            if moved:
                if new_location:
                    out["location_where"], out["location_now"] = _landed_at(spool_id, new_location, result)
                else:
                    out["location_where"], out["location_now"] = 'Unassigned', ''
                note = _deploy_skipped_note(spool_id, new_location, result)
                if note:
                    warnings.append(note)
            else:
                out["success"] = False
                why = _move_why(result, spool_id, stale=stale, can_ask='confirmed_toolheads' in data)
                out["msg"] = _not_moved_msg(spool_id, new_location, why,
                                            saved_other=spool_committed or fil_committed)
                if stale:
                    out["stale_page"] = True
                if _pick_refused(data, new_location, result, spool_id):
                    out["pick_refused"] = True
                if archived_off:
                    note = _archived_off_note(spool_id, archived_off, spool_res)
                    out["msg"] += f" {note}"
                    if _is_question(result) and not stale:
                        # A 40.7 page shows the question, not `msg`.
                        warnings.append(note)
        elif archived_off:
            # The belt above: no move was asked, the Save archived it on a head.
            out.update(location_moved=True, location_where='Unassigned', location_now='')
            warnings.append(_archived_off_note(spool_id, archived_off, spool_res))
        elif spool_data:
            # Group 63 review (K01 / K02): the Save's own write moved the spool (a
            # refill took it off its head, or put it back where its note says; an
            # archive took it off its place): the page shows where it is now, so its
            # next Save, which sends the Location field, moves nothing.
            out.update(_edit_wrote_place(original_spool, spool_res, new_location))
        if not (new_location is not None and out.get('location_moved')):
            if refill_warning:
                warnings.insert(0, refill_warning)
            warnings.extend(_takeoff_words(spool_id, takeoff_report))
        if warnings:
            out["warning"] = " ".join(warnings)
        # Group 63.1: a Save that weighed the spool back into stock (or unticked
        # Archived) after it left a toolhead moved it nowhere; the wizard asks where
        # it goes ({place, room, held_by}). A Save that names a Location asks
        # nothing: the move decides where it goes (one archived on a head is taken
        # off it by the first write, review round 3, so its refill asks nothing).
        if (spool_data and new_location is None and isinstance(spool_res, dict)
                and isinstance(spool_res.get('fcc_refill_ask'), dict)):
            out["refill_ask"] = spool_res['fcc_refill_ask']
        return jsonify(out)

    except Exception as e:
        state.logger.error(f"Wizard Edit Error: {e}")
        return jsonify({"success": False, "msg": str(e)})

_TRAIL_KEYS = ('container_slot', 'physical_source', 'physical_source_slot', logic.PRE_BOX_KEY)


def _direct_location_write(sid, pre, updates):
    """Group 40.7 — the location part of a /api/spool/update, which writes straight
    to Spoolman (no browser page sends it a location today: the weigh screens send
    weights only, and a location is a move, which the doors make). Returns
    (refusal or None, updates to write).

    A toolhead, or a Printer row that isn't one, is refused with NOTHING written:
    a head takes a spool through a move (Smart Load unloads the spool there first,
    and a print is asked about), so a direct write could stack two. Any other
    change of location blanks the slot and trail of the place the spool LEFT
    (`container_slot`, `physical_source`, `physical_source_slot`, and a
    `fcc_pre_box_location` note; Derek, 2026-10-15: a forced location shouldn't
    still flag the spool as coming from its old slot). A change INTO UNKNOWN also
    blanks an old `fcc_pre_audit_location` (Group 58 review), as the move engine's
    generic branch does, so a note at Unknown is only ever an audit's. Written as
    '', never omitted, because the extras merge keeps an omitted key; a key the
    caller sent itself is written as sent."""
    if not isinstance(pre, dict) or pre.get('id') is None:
        msg = f"Couldn't read #{sid} from Spoolman to check where it is, so nothing was written. Try again."
        state.add_log_entry(f"⚠️ {msg}", "WARNING", "ffaa00")
        return {"status": "error", "msg": msg}, updates
    new_loc = _loc_key(updates.get('location'))
    if new_loc == _loc_key(pre.get('location')):
        return None, updates
    loc_list = locations_db.load_locations_list() or []
    printer_map = locations_db.get_active_printer_map() or {}
    rows = {str(r.get('LocationID', '')).strip().upper(): r for r in loc_list if isinstance(r, dict)}
    row = rows.get(new_loc)
    if locations_db.is_printer_row_not_head(new_loc, row, printer_map):
        msg = f"{logic.printer_row_refusal(new_loc, row, loc_list).rstrip('.')}. Nothing was written."
        state.add_log_entry(f"⚠️ #{sid} not moved: {msg}", "WARNING", "ffaa00")
        return {"status": "error", "blocked_reason": "printer_row", "msg": msg}, updates
    if logic._holds_one_spool(new_loc, printer_map, rows):
        msg = (f"{new_loc} is a toolhead: a spool goes onto one through a move, which unloads the spool "
               f"there first and asks when it is printing. Nothing was written — scan #{sid} onto "
               f"{new_loc}, or use Force Location.")
        state.add_log_entry(f"⚠️ #{sid} not moved: {msg}", "WARNING", "ffaa00")
        return {"status": "error", "blocked_reason": "toolhead", "msg": msg}, updates
    pre_extra = pre.get('extra') if isinstance(pre.get('extra'), dict) else {}
    blank = _TRAIL_KEYS + ('fcc_pre_audit_location',) if new_loc == 'UNKNOWN' else _TRAIL_KEYS
    left = [k for k in blank if str(pre_extra.get(k) or '').strip().strip('"')]
    if not left:
        return None, updates
    out = dict(updates)
    extra = dict(updates['extra']) if isinstance(updates.get('extra'), dict) else {}
    for k in left:
        extra.setdefault(k, '')
    out['extra'] = extra
    return None, out


def _write_may_have_landed(err):
    """Whether a write update_spool reported failed may have landed all the same:
    spoolman_api.write_may_have_landed's one rule (its answer never came, or came
    broken; not a refusal Spoolman answered, FCC's own before sending, nor one that
    never connected), shared with the manufacturer merge's read-backs (Group 66.9
    review round 2)."""
    return spoolman_api.write_may_have_landed(err)


_BASED_ON_EPS_G = 0.05   # grams: Spoolman keeps weights as floats


def _grams(value):
    """A figure the page sent, as grams, or None (a bool, text, NaN)."""
    if isinstance(value, bool):
        return None
    try:
        g = float(value)
    except (TypeError, ValueError):
        return None
    return None if g != g else g


def _details_changed(pre, based_on, updates=None):
    """Group 63.6: what changed since a weigh screen worked its preview out, or None.
    `based_on` is what the page sent beside its updates: {mode, capacity, used},
    the spool's net capacity and used weight as the page had them. What a mode's
    reading depends on: Net and Gross the capacity (the used weight is the capacity
    less what is left), Additive the used weight (it adds to it); Set Used nothing.
    Group 63 review (K08): in Additive and Set Used the capacity too, when the save
    leaves the spool empty by the page's own figures (it sends `archived: true`, or
    a used weight at the capacity it read): the page's empty verdict, and its cap
    of the used weight at that capacity, are worked out from it, so a total raised
    since archived a spool with grams on its record, and the save's take-off took
    it off its place.
    Returns ('capacity' | 'used', the page's figure, Spoolman's figure), or None
    when nothing the mode depends on changed, or it can't be compared (no check)."""
    if not isinstance(based_on, dict):
        return None
    mode = str(based_on.get('mode') or '').strip().lower()
    capacity = ('capacity', spoolman_api.effective_initial_weight(pre))
    if mode in ('net', 'gross'):
        checks = [capacity]
    elif mode == 'additive':
        checks = [('used', pre.get('used_weight'))]
    elif mode == 'set_used':
        checks = []
    else:
        return None
    if mode in ('additive', 'set_used'):
        ups = updates if isinstance(updates, dict) else {}
        cap_was, used_sent = _grams(based_on.get('capacity')), _grams(ups.get('used_weight'))
        if ups.get('archived') is True or (cap_was is not None and cap_was > 0 and used_sent is not None
                                            and used_sent >= cap_was - _BASED_ON_EPS_G):
            checks.append(capacity)
    for key, now in checks:
        was_g = _grams(based_on.get(key))
        if was_g is None:
            continue
        try:
            now_g = float(now if now is not None else 0)
        except (TypeError, ValueError):
            continue
        if abs(was_g - now_g) > _BASED_ON_EPS_G:
            return key, was_g, now_g
    return None


def _stamp_weighing(spool_id, data, updates, at, res=None):
    """Group 64, Decision 1: note that FCC weighed `spool_id` (a save of its used or
    remaining weight), on which screen, at `at`, so a print whose charge comes after it
    (a 20-minute download, a file locked behind the printer's screen) can tell the
    scale already counted the print. Not for the Quick-Weigh's Additive mode
    (`based_on.mode`): grams typed for a print are no reading of the scale (Group 64
    fix review, FP3). True when it noted one.

    Group 66.10 review (A1, E10): the stamp says whether the save was a scale reading
    of the spool's grams left (Group 65.3's rule, _weighed_g: a Gross or Net reading
    whose empty weight wasn't skipped; Set Used and a skipped empty weight are figures
    typed in; None when the save says nothing of its reading, `weigh` absent) and the
    grams left it left on the record (`res`, the record Spoolman answered,
    weigh_stamps.left_of), which a Prusament total correction's keep reads, and what the
    scale read (_weighed_g), which the stamp keeps only when the spool's total capped it
    (the check of Group 66.10's review fixes, its round 3: a reading over the total stamped
    the capped grams left as the scale's, and the keep started on them). The screen
    comes from `based_on.screen`, else `weigh.source` (the weigh-out list's save of a
    spool whose details it couldn't read sends no based_on), else "a weigh screen"."""
    if not (isinstance(updates, dict) and any(k in updates for k in ("used_weight", "remaining_weight"))):
        return False
    based = data.get('based_on') if isinstance(data, dict) and isinstance(data.get('based_on'), dict) else {}
    weigh = _weigh_from(data)
    if 'additive' in (str(based.get('mode') or '').lower(), (weigh or {}).get('mode')):
        return False
    screen = str(based.get('screen') or '').lower()
    how = ({"list": "the weigh-out list", "quick": "the Quick-Weigh"}.get(screen)
           or {"weigh_out": "the weigh-out list", "quick_weigh": "the Quick-Weigh"}.get((weigh or {}).get('source') or '')
           or "a weigh screen")
    scale = None if weigh is None else (_weighed_g(weigh) is not None)
    weigh_stamps.note(spool_id, how, at=at, scale=scale, left=weigh_stamps.left_of(res),
                      read=None if weigh is None else _weighed_g(weigh))
    return True


def _additive_base(data):
    """Group 64 fix review (FP2 / FP3): the used weight an Edit Spool addition ("+ Add
    Printed Wt", or Weigh from Scale's Additive mode) was made on top of, as the page
    sends it (`used_based_on: {mode: "additive", used}`), else None."""
    based = data.get('used_based_on') if isinstance(data, dict) else None
    if not isinstance(based, dict) or str(based.get('mode') or '').lower() != 'additive':
        return None
    try:
        g = float(based.get('used'))
    except (TypeError, ValueError, OverflowError):
        return None
    return g if math.isfinite(g) else None


def _used_from_a_reading(data):
    """Group 64 full review (PI2): whether Edit Spool's Total Used is a scale reading,
    as the page says (`used_based_on: {mode: "reading"}`: the box still shows what Weigh
    from Scale's Gross, Net or Set Used, or the Scale box, put there). Only then is the
    save stamped as FCC's weighing (Decision 1). A figure typed in the box is no reading
    FCC can place, and a spool label scanned into it left its digits there (ID:57 read
    57): stamped, the print that ended before the save was held at 0 g as weighed. A
    change FCC can't place keeps the print's grams on its card, loudly noted."""
    based = data.get('used_based_on') if isinstance(data, dict) else None
    return isinstance(based, dict) and str(based.get('mode') or '').lower() == 'reading'


def _edit_save_weighed(spool_data, data, additive, reading):
    """Whether Edit Spool's Save is FCC's weighing of the spool (Decision 1's stamp): it
    writes a used weight that is a reading (_used_from_a_reading), or, for a spool with no
    net known, the total a reading set with Total Used left as it was (the page's
    `used_based_on.derived`: what is on the spool becomes its total; the check of Group
    66.10's review fixes found such a reading never stamped, so a later Prusament keep
    recorded the spool as full). An addition is no weighing."""
    if additive is not None or not reading:
        return False
    if "used_weight" in spool_data:
        return True
    based = data.get('used_based_on') if isinstance(data, dict) else None
    return "initial_weight" in spool_data and isinstance(based, dict) and based.get('derived') is True


def _edit_stamp_left(spool_res, filament_data):
    """The grams left Edit Spool's reading leaves on the spool (weigh_stamps.left_of),
    with the filament's net this same Save writes: its filament write comes after the
    spool's, so the spool's answer holds the net from before it, and a net typed before the
    reading is the reading's capacity (the check of Group 66.10's review fixes: such a
    reading counted for nothing, or read as moved)."""
    if isinstance(filament_data, dict) and 'weight' in filament_data:
        return weigh_stamps.left_of(spool_res, net=filament_data.get('weight'))
    return weigh_stamps.left_of(spool_res)


def _reading_is_scale(data):
    """Group 66.10 review (A1): whether Edit Spool's reading is a scale reading of the
    spool's grams left, as the page says (`used_based_on.scale`: True for Weigh from
    Scale's Gross or Net with its empty weight given, False for its Set Used or a reading
    whose empty weight was skipped), None from a page that doesn't say. A Prusament total
    correction starts on keeping the grams left only after a scale reading."""
    based = data.get('used_based_on') if isinstance(data, dict) else None
    if not isinstance(based, dict) or 'scale' not in based:
        return None
    return based.get('scale') is True


def _reading_read(data):
    """What Edit Spool's scale reading read, as the page says (`used_based_on.read`: sent
    only for a Gross or Net reading over the spool's total, which the window saves as full),
    else None. The stamp keeps it, so a Prusament total correction doesn't start on the
    capped grams left as if the scale had read them (the check of Group 66.10's review fixes,
    its round 3). A figure that isn't a number of 0 g or more is none."""
    based = data.get('used_based_on') if isinstance(data, dict) else None
    if not isinstance(based, dict) or based.get('scale') is not True:
        return None
    value = based.get('read')
    if value is None or isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def _addition_base_moved(spool_id, original, base, dirty):
    """Group 64 fix review (FP2): the refusal's words when Edit Spool writes a used
    weight it worked out as an addition on top of `base`, and the spool's used weight
    isn't `base` any more (a print's charge landed while the form was open, as the
    weigh screens' 63.6 rule refuses): the sum would write over that change. None
    otherwise. One WARNING line when it refuses."""
    if base is None or 'used_weight' not in (dirty or {}):
        return None
    try:
        now = float((original or {}).get('used_weight') or 0)
    except (TypeError, ValueError):
        return None
    if abs(now - base) <= 0.01:
        return None
    msg = (f"Spool #{spool_id}'s used weight changed since Edit Spool opened ({base:g} g then, {now:g} g now: "
           f"a print may have been charged), so nothing was saved. Open Edit Spool again, and add the print "
           f"again if it wasn't that one.")
    state.add_log_entry(f"⚖️ {msg}", "WARNING", "ffaa00")
    return msg


def _within_box_rounding(stored, sent):
    """Group 64 review (S2): whether Edit Spool's Total Used value `sent` is the
    stored used weight as the box shows it (fmtGramsPrecise: to 0.1 g), so within
    half a step of it."""
    try:
        return stored is not None and abs(float(sent) - float(stored)) <= 0.05 + 1e-9
    except (TypeError, ValueError):
        return False


def _weight_lock(spool_id, updates):
    """Group 64.2 (1): the spool's write lock (spoolman_api.spool_lock, which a
    print's charge holds from its read to its write) when `updates` writes a weight
    the deduct reads, else nothing to hold."""
    if isinstance(updates, dict) and any(
            k in updates for k in ("used_weight", "initial_weight", "remaining_weight")):
        return spoolman_api.spool_lock(spool_id)
    return contextlib.nullcontext()


@app.route('/api/spool/update', methods=['POST'])
def api_spool_update():
    """Generic endpoint to partially update a spool from frontend modules.

    Also surfaces two post-update flags so the frontend can respond to
    user-visible state transitions:
      - `auto_archived`: True when this call is the one that archived the
        spool (weight-0 auto-archive logic in spoolman_api.update_spool).
      - `needs_empty_weight_prompt`: True when the spool was just archived
        AND its parent filament has no empty_spool_weight recorded. Triggers
        the Archive Empty-Weight modal on the frontend.

    Group 40.7: a `location` that changes is checked first (_direct_location_write):
    a toolhead or a Printer row is refused with nothing written (`blocked_reason`
    "toolhead" / "printer_row"), and any other new place blanks the slot and trail
    the spool left behind.

    Group 54 review R4-1: the answer also carries `location_now`, where the spool
    is once the write landed ('' for Unassigned).

    Group 54.7 (Derek, 2026-11-07: "Auto-Archive 0g" off means off): an optional
    top-level `auto_archive` beside `id` and `updates`, the weigh screen's switch.
    Only JSON false turns update_spool's archive-on-empty edge off
    (`archive_on_empty=False`): a spool weighed to 0 g then stays in stock where it
    is, and `auto_archived` is false. Absent, true or anything else keeps the rule
    as it was. The keyword is passed only for false, so a two-argument stand-in for
    update_spool still serves every other request.
    """
    try:
        data = request.json
        spool_id = data.get('id')
        updates = data.get('updates')
        archive_on_empty = data.get('auto_archive') is not False

        if not spool_id or not updates:
            return jsonify({"status": "error", "msg": "Missing id or updates"})
        # Group 67.1: what the page asked, before update_spool adds its own keys.
        asked_archived = isinstance(updates, dict) and updates.get('archived') is True

        # Group 64.2 (1): a weight save holds the spool's write lock from its read to
        # its write, as a print's charge does, so neither lands inside the other.
        with _weight_lock(spool_id, updates):
            pre = spoolman_api.get_spool(spool_id) or {}
            pre_archived = bool(pre.get('archived', False))

            # Group 63.6: a weigh screen sends what its preview was worked out from
            # (`based_on`); when what its mode depends on changed since (a print
            # charged the spool, its total was corrected), the save writes nothing and
            # answers the fresh figures, so a reading of 0 g can't be saved as the old
            # total's used weight (it archived a spool with grams on its record; R5-4).
            # Only against the spool's own record: a read that failed is no check, as
            # is a request without `based_on` (a page from before 63.6).
            based_on = data.get('based_on')
            changed = (_details_changed(pre, based_on, updates)
                       if _is_spool_record(pre, spool_id) else None)
            if changed:
                what, was_g, now_g = changed
                words = ("its total" if what == 'capacity' else "its used weight")
                # Group 63 review (C3): what to do next, for the screen that sent it
                # (`based_on.screen`): the weigh-out list redraws the row's preview,
                # the Quick-Weigh has closed and is opened again.
                screen = str((based_on or {}).get('screen') or '').strip().lower()
                then = ("Open its Quick-Weigh again to weigh it." if screen == 'quick'
                        else "Its preview was redrawn; press Enter in its box again to save.")
                state.add_log_entry(
                    f"⚖️ Spool #{spool_id}'s reading wasn't saved: {words} changed since it was read "
                    f"({was_g:g} g, now {now_g:g} g). {then}",
                    "WARNING", "ffaa00")
                return jsonify({
                    "status": "details_changed", "changed": what,
                    "msg": (f"#{spool_id}'s weight changed since this was read: check its preview "
                            f"and press Enter in its box again"),
                    "fresh": {"initial": spoolman_api.effective_initial_weight(pre) or 0,
                              "used": float(pre.get('used_weight') or 0),
                              "archived": bool(pre.get('archived'))},
                })

            if isinstance(updates, dict) and 'location' in updates:
                refusal, updates = _direct_location_write(spool_id, pre, updates)
                if refusal:
                    return jsonify(refusal)

            stamp_at = time.time()
            if archive_on_empty:
                res = spoolman_api.update_spool(spool_id, updates)
            else:
                res = spoolman_api.update_spool(spool_id, updates, archive_on_empty=False)
            # Group 67.1: what update_spool's own read found, taken now: the
            # take-off below writes the spool again, and its read (the spool
            # archived by then) would stand for "before this save" (review of 67.1).
            was_before_write = spoolman_api.archived_before_write(spool_id)
            # Group 64 fix review (FS3): stamped inside the lock, so a print's charge
            # waiting on this save finds the stamp with the new weight.
            stamped = bool(res) and _stamp_weighing(spool_id, data, updates, stamp_at, res)
        if not res:
            # Group 54 review R4-2: `msg` is the weigh screens' 7 s toast, so it is
            # put in words (refusal_words: no Spoolman address, no JSON, nothing
            # that runs off a phone's screen); `error` keeps the raw text, which the
            # page's Activity Log line carries after the words.
            # No error text: update_spool had an OK answer with no record in it.
            err = spoolman_api.LAST_SPOOLMAN_ERROR or "Spoolman's answer couldn't be read."
            words = spoolman_api.refusal_words(err)
            # Group 54 review R5-2: a write whose answer was lost may have landed,
            # so it is read back once before it is called failed, as the print
            # deduct does (print_deduct._write_landed). Landed as sent, it is
            # answered as saved, the normal way below: the weigh page's unassign
            # after an archive then runs, and nobody saves it again (the
            # Quick-Weigh's Additive mode added the grams a second time). A
            # read-back that fails can't tell, and the answer says so.
            if isinstance(updates, dict) and _write_may_have_landed(err):
                # Group 63.5: one read, one verdict. update_spool re-read an archive or
                # an un-archive itself (its Activity Log line came from that read):
                # take its verdict, the 42.3c warning and the refill question with it.
                # Any other write was read by nobody yet, so it is read here.
                lost = spoolman_api.take_unanswered(spool_id)
                if lost is not None:
                    back, landed = lost.get('record'), lost.get('landed')
                else:
                    back, _answered = spoolman_api.get_spool_answer(spool_id)
                    landed = spoolman_api.landed_as_sent(back, updates) if isinstance(back, dict) else None
                if landed is None:
                    # Review R6-3 / R6-8: a weigh to empty is safe to save again in
                    # every mode (the weight is capped at empty) and the re-save
                    # finishes it (its success runs the page's unassign, which takes
                    # the spool off its place); any other is checked first (the
                    # Quick-Weigh's Additive mode would add the grams twice).
                    # Group 63 review (K26): a weigh to empty may have archived the
                    # spool where it stands (FCC couldn't read it first, so no
                    # archive edge ran), and the person may close the list instead
                    # of saving again: it is written down, so the retries, the list
                    # and the hook before a move onto its place cover it. Where it
                    # is was read before the save, if at all ('' when not: the try
                    # takes it off wherever it is archived), and a spool found in
                    # stock or Unassigned is forgotten with no line (`quiet`).
                    # Review round 2: not when update_spool's own PATCH blanked the
                    # location (its archive edge ran): landed or not, the spool was
                    # never left archived at its place.
                    blanked = lost is not None and bool(lost.get('blanked'))
                    if (archive_on_empty and updates.get('archived') is True and not blanked
                            and any(k in updates for k in ("used_weight", "initial_weight", "remaining_weight"))):
                        guess = (str(pre.get('location') or '').strip().strip('"')
                                 if _is_spool_record(pre, spool_id) else '')
                        try:
                            archive_takeoff.note_stuck(spool_id, guess, err, quiet=True)
                        except Exception as e:
                            state.logger.warning(f"63.2: #{spool_id}'s lost save couldn't be written down: {e}")
                    said = words.rstrip()
                    if not said.endswith(('.', '!', '?')):
                        said += '.'
                    then = ("It was weighed empty, so saving the same reading again is safe and finishes it."
                            if updates.get('archived') else
                            "Check the weight FCC shows for it before saving again.")
                    return jsonify({"status": "error", "may_have_saved": True,
                                    "msg": f"Couldn't tell whether Spool #{spool_id} saved: {said} {then}",
                                    "error": err})
                if landed:
                    state.logger.warning(f"Spool #{spool_id}: the save's answer was lost ({err}), "
                                         f"but a read-back shows it landed")
                    res = dict(back)
                    if lost is not None and lost.get('warning'):
                        res['fcc_warning'] = lost['warning']
                    if lost is not None and isinstance(lost.get('refill_ask'), dict):
                        res['fcc_refill_ask'] = lost['refill_ask']
            if not res:
                return jsonify({"status": "error",
                                "msg": f"Couldn't save Spool #{spool_id}: {words}",
                                "error": err})
        # Group 42 review: a location change off a head releases the spool's own
        # single-slot box, as a move would (the engine never ran).
        logic.release_box_after_direct_write(spool_id, pre, res)

        # Group 63.2: a weigh to empty that left the spool archived at its place
        # (FCC couldn't read it just before the save, so the archive edge couldn't
        # run, and the page's own `archived: true` archived it where it stands) is
        # taken off here, in the same request, from the record Spoolman just
        # answered: a closed tab can't leave it there, and the page posts no second
        # request (63.4). Not with the Auto-Archive switch off (Group 54.7: an
        # archived spool weighed to 0 g then stays where it is). A take-off that
        # fails is written down for the retry and named in `still_at`.
        # Only when the page asked to archive (`archived: true`, its own reading of
        # empty with the switch on): a spool archived by hand on a cart and weighed
        # with grams left while FCC couldn't read it first stays where it is
        # (Derek's 43.2 rule).
        still_at = None
        still_at_unrecorded = False
        weighed = any(k in updates for k in ("used_weight", "initial_weight", "remaining_weight"))
        place_now = str(res.get('location') or '').strip()
        if (archive_on_empty and weighed and updates.get('archived') is True
                and res.get('archived') and place_now):
            # The save's own take-off skips the box check only for a spool FCC read
            # in stock just before it: it was the head's only spool until then. One
            # archived there already (63.2's stuck spool), or one FCC couldn't read,
            # may share its box with the spool loaded since (review round 2, K24).
            landed, why = archive_takeoff.take_off(
                spool_id, res, same_request=_is_spool_record(pre, spool_id) and not pre_archived)
            if landed:
                state.add_log_entry(f"📦 Took archived Spool #{spool_id} off "
                                    f"{html.escape(place_now, quote=False)}: it is Unassigned now",
                                    "INFO", "00ccff")
                res = dict(res, location='')
            else:
                still_at = place_now
                words = spoolman_api.refusal_words(why or '')
                esc_place = html.escape(place_now, quote=False)
                try:
                    archive_takeoff.note_stuck(spool_id, place_now, why)
                except Exception as e:
                    # Group 63 review (C5): the reading landed, so the save still
                    # answers as saved; only the retry is missing, and this says so
                    # (round 2: on the page too, never "keeps trying").
                    still_at_unrecorded = True
                    state.add_log_entry(
                        f"❌ Spool #{spool_id} is archived but still at {esc_place}: FCC couldn't take it off "
                        f"there ({html.escape(words.rstrip('.'), quote=False)}), and couldn't write it down to "
                        f"try again ({html.escape(str(e), quote=False)}). Weigh it to 0 g again to take it off.",
                        "ERROR", "ff4444")
                else:
                    state.add_log_entry(
                        f"⚠️ Spool #{spool_id} is archived but still at {esc_place}: "
                        f"FCC couldn't take it off there ({html.escape(words.rstrip('.'), quote=False)}). "
                        f"FCC will keep trying, and lists it here if that doesn't work.", "WARNING", "ffaa00")

        # 24.F — Manual weight adjustments leave a before➔after breakdown in the
        # Activity Log. Fire ONLY when a weight field was actually requested so
        # location/extra-only edits don't spam the log. `pre` is the pre-update
        # snapshot fetched above; `res` is the live post-update spool dict (Spoolman
        # may have clamped used_weight ≤ initial, so post values come from `res`).
        # Shared with the wizard edit-spool save via _log_manual_weight_change.
        if any(k in updates for k in ("used_weight", "initial_weight", "remaining_weight")):
            # Group 65.3: what the weigh screen did, when it says (`weigh`).
            _log_manual_weight_change(spool_id, pre, res, weigh=_weigh_from(data))
        if not stamped:
            # A write whose lost answer a read-back showed had landed (one that
            # answered was stamped inside the lock, above).
            _stamp_weighing(spool_id, data, updates, stamp_at, res)

        post_archived = bool(res.get('archived', False))
        if _is_spool_record(pre, spool_id):
            auto_archived = (not pre_archived) and post_archived
        else:
            # Group 67.1: with no "before" (this route's read reached no spool), a
            # blank `pre` read as "not archived before" called a spool archived long
            # ago archived by this save. update_spool's own read says what it was;
            # with none either, the request's own `archived: true` (the weigh-out
            # fallback's) is this save archiving it.
            was = was_before_write
            auto_archived = post_archived and (not was if was is not None else asked_archived)
        needs_prompt = False
        filament_id = None
        if auto_archived:
            fil = res.get('filament') or {}
            filament_id = fil.get('id')
            fil_weight = fil.get('spool_weight')
            vendor_weight = (fil.get('vendor') or {}).get('empty_spool_weight')
            # A filament is "missing empty spool weight" when both its own value
            # and its vendor's fallback are null/0 — matches the frontend
            # resolveEmptySpoolWeight chain so we don't prompt pointlessly.
            def _missing(v):
                return v is None or (isinstance(v, (int, float)) and v <= 0)
            needs_prompt = _missing(fil_weight) and _missing(vendor_weight)

        out = {
            "status": "success",
            "auto_archived": auto_archived,
            "needs_empty_weight_prompt": needs_prompt,
            "filament_id": filament_id,
            # Group 54 review R4-1: where the spool is once the write landed ('' for
            # Unassigned). A weigh screen that archived it reads it: '' means the
            # archive edge already took it off its place; a place means it didn't
            # (FCC couldn't read the spool, review R1-1), so the page's own
            # force-unassign is what takes it off, and a failure of that is said.
            "location_now": str(res.get('location') or '').strip(),
        }
        if still_at:
            # Group 63.2: the take-off above failed; FCC tries again (archive_takeoff),
            # unless it couldn't write the spool down (still_at_unrecorded: the page
            # then says to weigh it to 0 g again).
            out["still_at"] = still_at
            if still_at_unrecorded:
                out["still_at_unrecorded"] = True
        # Group 42.3c: an auto-unarchived spool whose old one-spool place holds
        # another spool now went to Unassigned; the weigh screen toasts this at 7 s.
        if res.get('fcc_warning'):
            out["warning"] = res['fcc_warning']
        # Group 63.1: a refill after a toolhead moved the spool nowhere; the weigh
        # screen asks where it goes ({place, room, held_by}).
        if isinstance(res.get('fcc_refill_ask'), dict):
            out["refill_ask"] = res['fcc_refill_ask']
        return jsonify(out)
    except Exception as e:
        state.logger.error(f"Spool Update Error: {e}")
        return jsonify({"status": "error", "msg": str(e)})


@app.route('/api/spool/archive_takeoff', methods=['POST'])
def api_spool_archive_takeoff():
    """Group 63.2: the "Take it off" button on the Activity Log line that lists a
    spool a weigh archived at its place and FCC couldn't take off there
    (archive_takeoff). One try now, by the retry's own rules: a strict re-read
    first, and a spool weighed back into stock, moved, already taken off or deleted
    since is left alone. Body {id, place}: `place`, the place the line names (review
    round 3; absent from an older page). Answers {success, msg}: success when
    nothing is left to take off; `msg` is in words for the page's toast."""
    data = request.get_json(silent=True)
    sid = data.get('id') if isinstance(data, dict) else None
    listed_at = data.get('place') if isinstance(data, dict) else None
    if not isinstance(listed_at, str):
        listed_at = None
    if isinstance(sid, bool):
        sid = None
    try:
        sid = int(sid)
    except (TypeError, ValueError):
        return jsonify({"success": False, "msg": "No spool was named."}), 400
    try:
        ok, msg = archive_takeoff.take_off_now(sid, listed_at)
    except Exception as e:
        # Review round 2: an answer in words, never an error page the button can't
        # read (it toasted "wasn't taken off" for a take-off that had landed).
        state.add_log_entry(f"❌ Take it off for #{sid} stopped part-way: {html.escape(str(e), quote=False)}. "
                            f"The Activity Log above says whether it came off.", "ERROR", "ff4444")
        return jsonify({"success": False,
                        "msg": f"FCC stopped part-way taking #{sid} off ({e}): see the Activity Log for "
                               f"whether it came off."})
    return jsonify({"success": bool(ok), "msg": msg})


import external_parsers # Added for plugin architecture


@app.route('/api/external/search', methods=['GET'])
def api_external_search():
    """
    Extensible handler for pulling template parameters from external databases.
    Powered by `external_parsers.py` Plugins.
    """
    source = request.args.get('source', 'spoolman')
    query = request.args.get('q', '').strip()
    
    try:
        results = external_parsers.search_external(source, query)
        return jsonify({"success": True, "source": source, "results": results})
    except ValueError as e:
        state.logger.warning(f"External API Router Error: {e}")
        return jsonify({"success": False, "msg": str(e)})
    except Exception as e:
        state.logger.error(f"External Search Handler Error: {e}")
        return jsonify({"success": False, "msg": f"An error occurred pulling data: {e}"})

@app.route('/api/search', methods=['GET'])
def api_search_inventory():
    """
    Search endpoint for finding spools based on fuzzy queries, attributes, and colors.
    Used by the new global Offcanvas search component.
    """
    query = request.args.get('q', '')
    material = request.args.get('material', '')
    vendor = request.args.get('vendor', '')
    color_hex = request.args.get('hex', '')
    
    only_in_stock = request.args.get('in_stock', 'false').lower() == 'true'
    empty = request.args.get('empty', 'false').lower() == 'true'
    min_weight = request.args.get('min_weight', '')
    max_weight = request.args.get('max_weight', '')
    target_type = request.args.get('type', 'spool')
    # Deployment status filter: '' | 'any' = no filter, 'deployed' = toolhead/ghost only,
    # 'undeployed' = not on a toolhead. Filaments ignore this.
    deployed_state = request.args.get('deployed', '').strip().lower()
    # Sort axis. Currently filament-only: 'spools_desc' / 'spools_asc'.
    # Empty / unknown tokens fall through to the default sort path.
    sort = request.args.get('sort', '').strip().lower()
    # Group 58 (the audit's 🔎 Find a spool): a search that couldn't be made
    # answers success: false, never an empty list (spoolman_api.SearchUnreadable).
    # Passed only when asked, so the search panel's call is the one it was.
    strict = {'strict': True} if request.args.get('strict', '').strip().lower() in ('1', 'true') else {}

    try:
        results = spoolman_api.search_inventory(
            query=query,
            material=material,
            vendor=vendor,
            color_hex=color_hex,
            only_in_stock=only_in_stock,
            empty=empty,
            target_type=target_type,
            min_weight=min_weight,
            max_weight=max_weight,
            deployed_state=deployed_state,
            sort=sort,
            **strict,
        )
        return jsonify({"success": True, "results": results})
    except Exception as e:
        state.logger.error(f"API Search Error: {e}")
        return jsonify({"success": False, "msg": str(e)})


@app.route('/api/stock_report', methods=['GET'])
def api_stock_report():
    """Group 49.2a: the ⚠️ Low-stock list behind the search panel's button.

    Per filament, across its in-stock spools: `low` (under the `low_stock_g`
    setting, fewest grams first), `out` (none in stock, a filament with no spool
    on record included) and `excluded` (left off both from the list, with
    why: never low or out). Two strict Spoolman reads (spools, filaments), made only when the
    panel opens. A read that fails answers an error (502), NEVER an empty or
    "all out" list: an empty list must mean nothing is low."""
    try:
        return jsonify(stock_report.build_report())
    except stock_report.StockReadError as e:
        state.logger.warning(f"Low-stock list: Spoolman didn't answer: {e}")
        return jsonify({
            "success": False, "error": "spoolman_unreachable",
            "msg": "Spoolman didn't answer, so FCC can't tell what is low right now. Try again in a moment.",
        }), 502
    except Exception as e:
        state.logger.error(f"Low-stock list failed: {e}")
        return jsonify({"success": False, "error": "report_failed",
                        "msg": "FCC couldn't build the list. Try again in a moment."}), 500


@app.route('/api/filament/<int:fid>/stock_exclusion', methods=['POST', 'DELETE'])
def api_filament_stock_exclusion(fid):
    """Excluded from Low and Out (Derek, 2026-10-20 / 21), from the ⚠️ Low stock list.

    POST {reason, note, today}: marks the filament (reason: discontinued |
    one_off | didnt_like | other; the note is optional, up to 500 characters, and
    needed for other; `today` is the page's own date, used for a new mark when
    it is a real date near the server's). Marking it again changes the reason
    and note and keeps the day.
    DELETE: tracks it again (the three extras cleared). Both read the filament
    strictly first and write once, read-merge (stock_report.exclude_filament /
    include_again); the Activity Log says what happened.

    Answers {success, filament_id, display, excluded, was[, changed], msg};
    on a refusal or a failure {success: false, error, msg} with 400 (a bad
    reason or note), 404 (no such filament) or 502 (Spoolman didn't answer, or
    didn't save it: its own error in `msg`)."""
    try:
        if request.method == 'DELETE':
            res = stock_report.include_again(fid)
            res["msg"] = (f"{res['display']} is included again." if res.get("changed")
                          else f"{res['display']} wasn't excluded.")
        else:
            body = request.get_json(silent=True)
            body = body if isinstance(body, dict) else {}
            res = stock_report.exclude_filament(fid, body.get('reason'), body.get('note'), body.get('today'))
            res["msg"] = f"Excluded {res['display']} from Low and Out ({res['excluded']['reason']})."
    except stock_report.ExclusionError as e:
        return jsonify({"success": False, "error": e.error, "msg": e.msg}), e.status
    except Exception as e:
        state.logger.error(f"Low stock exclusion, filament {fid}: {e}")
        return jsonify({"success": False, "error": "failed",
                        "msg": "FCC couldn't change it. Try again in a moment."}), 500
    res["success"] = True
    return jsonify(res)

# ... (Imports same as before) ...

