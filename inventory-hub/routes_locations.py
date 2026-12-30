"""Locations + record-lifecycle routes (L316 step 4).

Moved verbatim from app.py: the /api/locations GET synthesizer (virtual
rooms, transitive occupancy rollup, nested tree payload), location save and
delete (incl. the toolhead-delete cascade route layer), the destructive
spool/filament deletes, filament merge, undo, get_contents, and the
spool/filament details reads. Route contracts pinned by
tests/test_l316_charact_record_deletes.py.

Preserved quirks (do not 'fix' in a move — see the carve plan):
- api_get_locations' bare except-pass around the Spoolman occupancy probe
  (Spoolman down -> counts read zero, page still renders). Since the Group 52
  review (reads-1) the answer says so in its X-FCC-Spool-Read header, and the
  page keeps the counts it showed instead of drawing those zeros.
- api_delete_location relies on logic.perform_toolhead_delete_cascade
  MUTATING the passed-in list in place before the single save.
- api_merge_filament calls Spoolman via the module-level requests import
  directly (tests patch 'app.requests.get', which mutates the shared requests
  module — keep the bare-module call style). api_get_locations reads the spool
  list through spoolman_api.SpoolListRead since Group 52.1a (one read per
  heartbeat); that resolves the same shared requests module, so a patched
  'app.requests.get' still answers it.

Python 3.9 runtime (the container image) — keep syntax 3.9-safe.
"""
from flask import request, jsonify  # type: ignore
import html
import json
import threading
import time
import requests  # type: ignore

import state  # type: ignore
import config_loader  # type: ignore
import label_sets  # type: ignore
import locations_db  # type: ignore
import spoolman_api  # type: ignore
import logic  # type: ignore
import stock_report  # type: ignore  # Group 66.9: the merge question's filament rows
import type_badges  # type: ignore

from app_core import app

# reads-1: the /api/locations response header that says whether its counts
# were read ('ok') or Spoolman didn't answer ('failed').
SPOOL_READ_HEADER = 'X-FCC-Spool-Read'

# --- EXISTING ROUTES ---

@app.route('/api/locations', methods=['GET'])
def api_get_locations():
    return build_locations_response()


def build_locations_response(spools=None):
    """The /api/locations answer. `spools` is a spoolman_api.SpoolListRead the
    caller shares with its other readers (Group 52.1a: the dashboard heartbeat
    reads the spool list once for all its sections); None reads it here.
    Spoolman is read only after locations.json loads, so a corrupt file answers
    its 500 without touching Spoolman."""
    locations_db.forget_read_failure()
    try:
        local_rows = locations_db.load_locations_list()
    except locations_db.LocationsCorruptError as e:
        # Surface the corruption directly instead of falling back to an
        # empty list — silent fallback masks the failure as a UI-wide
        # "Names/Types/Grouping all gone" symptom.
        return jsonify({
            "error": "locations_corrupt",
            "path": str(e.path),
            "line": e.decode_error.lineno,
            "col": e.decode_error.colno,
            "msg": e.decode_error.msg,
        }), 500
    # Group 67.6: a file the disk refused came back as no rows, the symptom above
    # by another road (the table drew only Spoolman's own locations). Answered as
    # the corrupt file is: the page keeps the table it has. hub.log has the error.
    if locations_db.last_read_failed():
        return jsonify({"error": "locations_unread",
                        "msg": "Couldn't read the locations file."}), 500
    # And a hand-edited row with no LocationID is skipped, by the one rule every
    # reader keys rows by (usable_rows names it in hub.log): it raised here, an
    # HTML 500 for every load of the dashboard.
    local_rows = locations_db.usable_rows(local_rows)
    local_map = {str(row['LocationID']).upper(): row for row in local_rows}
    
    # 1. Fetch native Spoolman Locations
    sm_locations = spoolman_api.get_all_locations()
    for sm_loc in sm_locations:
        if not sm_loc or not isinstance(sm_loc, str): continue
        loc_name = sm_loc.strip()
        loc_id_upper = loc_name.upper()
        if loc_id_upper == "UNASSIGNED": continue # Prevent duplicate from legacy strings
        if loc_id_upper and loc_id_upper not in local_map:
            # Create a virtual entry for Spoolman native locations
            local_map[loc_id_upper] = {
                "LocationID": loc_name,
                "Name": loc_name,
                "Type": "Spoolman Native",
                "Max Spools": 0,
                # L271 Phase 2.5: carry parent_id like every other row so the
                # frontend tree reads it uniformly. Derived from the prefix
                # (uppercased); None for a dash-free native name. A Spoolman
                # name can be mixed-case, so the tree grouping in inv_core.js
                # compares parent_id vs LocationID case-insensitively.
                "parent_id": locations_db.location_prefix(loc_name),
                "_synth_native": True,  # hotfix 2026-09-29 — see the final loop
            }
            
    csv_rows = list(local_map.values())
    occupancy_map: dict[str, int] = {}
    # L271 Phase 3.5 (review fix #2): per-spool (id, loc, ghost) so the ancestor
    # rollup can count DISTINCT physical spools — a deployed spool sits in
    # occupancy_map twice (toolhead loc + ghost home-box) and, now that a printer
    # nests under its home box's room, both rolled into the same room and
    # double-counted its Total. Dedup by spool id fixes that.
    spool_entries: list = []  # (sid, loc_or_'', ghost_or_'')
    unassigned_count: int = 0
    unknown_count: int = 0  # 18.1 — spools sitting at the virtual UNKNOWN bucket

    spools_read_ok = False  # hotfix 2026-09-29 — gates the stale-native hide below
    # Group 52.1a: through the shared reader (one whole-list read per heartbeat).
    # It parses extras (parse_inbound_data), which the loop below reads the same
    # way: `physical_source` loses its JSON quotes either way.
    reader = spools if spools is not None else spoolman_api.SpoolListRead()
    try:
        listed = reader.get()
        if listed is not None:
            for s in listed:
                if not isinstance(s, dict): continue
                loc = str(s.get('location', '')).upper().strip()
                if loc == 'UNASSIGNED': loc = "" # Coerce to true blank
                extra = s.get('extra')
                if not isinstance(extra, dict): extra = {}

                if loc == 'UNKNOWN':
                    unknown_count += 1
                    # Don't add UNKNOWN to occupancy_map — it's a virtual
                    # bucket with no on-disk row to attach to.
                elif loc:
                    if loc not in occupancy_map:
                        occupancy_map[loc] = 1
                    else:
                        occupancy_map[loc] += 1
                else:
                    unassigned_count += 1 # type: ignore # pyre-ignore
                
                # [ALEX FIX] Ghost Occupancy Count
                # Ensure deployed items still count towards their home box's total
                p_source = str(extra.get('physical_source', '')).upper().strip().replace('"', '')
                if locations_db.is_lost_trail(p_source):
                    p_source = ''   # Group 69.4: Unknown is no trail
                if p_source and p_source != loc:
                    occupancy_map[p_source] = occupancy_map.get(p_source, 0) + 1

                # L271 Phase 3.5 (review fix #2): record this spool for the
                # distinct-count ancestor rollup. loc is '' for unassigned and
                # 'UNKNOWN' for the lost bucket — neither rolls into a room.
                spool_entries.append((
                    s.get('id'),
                    loc if (loc and loc != 'UNKNOWN') else '',
                    p_source,
                ))
            spools_read_ok = True

    except: pass

    # [ALEX FIX] Support Room logic correctly by adding grouped floating data
    csv_rows = list(local_map.values())

    # 1. First Pass: TRANSITIVE subtree occupancy (L271 Phase 3.5).
    # parent_id now stores each row's IMMEDIATE parent, so a single-level rollup
    # would drop a spool sitting in a cart-ROW from its room's total (the row
    # rolls into the cart, not the room). For each spool, add its id to every
    # ancestor of BOTH its location and its ghost home-box, then a parent's
    # Total is the count of DISTINCT spool ids in its subtree. Deduping by id is
    # essential: a deployed spool appears at its toolhead loc AND its ghost
    # home-box, which (with the printer nested under the home-box's room) both
    # resolve into the same room — summing would double-count it (review fix #2).
    # `ancestors_of` stops at the PM/PJ/TST pseudo-prefixes so they never
    # aggregate into a room. Leaf display + the "floating" figure still use
    # occupancy_map (loc + ghost at the exact row) so a box keeps showing its
    # deployed ghosts.
    parent_map = locations_db.build_parent_map(csv_rows)

    # Immediate-child counts so a row can be classified parent-vs-leaf for the
    # occupancy display (a real parent shows a subtree Total; a leaf shows
    # curr/max). Pseudo-prefix parents never count as real parents.
    children_count = locations_db.child_row_counts(parent_map)

    subtree_ids: dict[str, set] = {}   # ancestor -> set of distinct spool ids
    ancestor_hit: set[str] = set()     # non-row prefixes that need a Virtual Room
    for sid, loc, ghost in spool_entries:
        touched: set[str] = set()
        for base in (loc, ghost):
            if not base:
                continue
            ancs = list(locations_db.ancestors_of(base, parent_map))
            touched.add(base)
            touched.update(ancs)
            for anc in ancs:
                ancestor_hit.add(anc)
            if not ancs:
                # Top-level / unparented occupancy — its own "room" candidate
                # (mirrors the pre-3.5 seed of a virtual room for a dash-free
                # orphan). A pseudo-prefixed base (PM/PJ/TST box) yields no
                # ancestors and is itself a real row, so synthesis skips it.
                ancestor_hit.add(base)
        for t in touched:
            subtree_ids.setdefault(t, set()).add(sid)
    # subtree_occ = distinct spool count per row; direct/floating stays the
    # loc+ghost count at the exact row (occupancy_map).
    subtree_occ = {k: len(v) for k, v in subtree_ids.items()}
    direct_occ = occupancy_map

    # 2. Inject Virtual Rooms for occupancy-only prefixes.
    #
    # L271 Phase 3: printers are now first-class on-disk Type:"Printer" rows
    # (written by locations_db.migrate_printers_to_rows_if_needed at startup),
    # so this no longer synthesizes them — the printer-prefix seed and the
    # is_printer / printer_name detection were RETIRED. It now only conjures a
    # Virtual Room for a prefix that has spool occupancy today but no on-disk
    # parent row of its own. Any parent that already has a real on-disk row —
    # the first-class Printer rows included — is skipped by the existing-row
    # check below, so they flow through from disk untouched. `ancestor_hit` is
    # the set of prefixes that received rollup (plus dash-free orphan spool
    # locations) — the Phase 3.5 transitive equivalent of the old
    # room_occupancy.keys() candidate set.
    for parent in set(ancestor_hit):
        # Skip a parent that already has a real on-disk row. A blank-Type
        # placeholder (legacy/manual state that would otherwise strand the row
        # in "Unassigned" rendering) is promoted in place instead.
        existing = local_map.get(parent)
        existing_type_blank = bool(existing) and not str(existing.get('Type', '')).strip()
        if existing and not existing_type_blank:
            continue

        synthetic_row = {
            "LocationID": parent,
            "Name": f"{parent} (Room)",
            "Type": "Virtual Room",
            "Max Spools": 0,
            "OccupancyRaw": 0,
            # L271 Phase 2.5: expose parent_id so the frontend tree reads it
            # uniformly. `parent` is a dash-free top-level prefix → null.
            "parent_id": None,
        }

        if existing_type_blank:
            # Replace the broken blank-Type row in-place rather than appending
            # a duplicate (would trip duplicate-LocationID guards downstream).
            # It is still a real row: not marked Synthesized.
            for i, r in enumerate(csv_rows):
                if str(r.get('LocationID', '')).upper() == parent:
                    csv_rows[i] = {**r, **synthetic_row}
                    break
        else:
            # Synthesized: no locations.json row behind it, so nothing to edit
            # or delete (Group 41 review: the frontend hid ✏️ / 🗑️ by Type,
            # which real rows share).
            csv_rows.append({**synthetic_row, "Synthesized": True})

    final_list = []
    # [ALEX FIX] Inject Virtual Unassigned Row
    final_list.append({
        "LocationID": "Unassigned",
        "Name": "Workbench / Unsorted",
        "Type": "Virtual",
        "Occupancy": f"{unassigned_count} items",
        "Max Spools": 0,
        "parent_id": None,  # L271 Phase 2.5 — virtual top-level row
        "Synthesized": True,
    })

    for row in csv_rows:
        lid = str(row.get('LocationID', '')).upper()
        if lid == "UNASSIGNED": continue # Skip if somehow in CSV
        # 18.1 — Skip any on-disk UNKNOWN row too. Derek experimented with
        # creating one manually before this feature landed; an on-disk
        # row with "Spoolman Native" Type would shadow the virtual yellow-
        # band row injected at the bottom. The virtual injection is the
        # single source of truth now. Stale on-disk rows can be deleted
        # via the Location Manager UI without breaking anything.
        if lid == "UNKNOWN": continue
        
        max_s = row.get('Max Spools', '')
        try:
            max_val = int(max_s) if max_s else 0
        except (ValueError, TypeError):
            max_val = 0
            
        direct_cnt = direct_occ.get(lid, 0)
        sub = subtree_occ.get(lid, direct_cnt)

        # L271 Phase 3.5: a row that is a PARENT in the tree (has child rows, or
        # is a synthesized Virtual Room) shows its TRANSITIVE subtree total +
        # the count floating directly at it; a leaf shows curr/max. This
        # replaces the old `"-" not in lid` dash-free gate, so nested parents
        # (carts, printers) now show a real subtree total instead of looking
        # empty when collapsed, and a room's total includes everything beneath
        # it (incl. a nested printer's toolhead spools).
        is_parent = bool(children_count.get(lid)) or str(row.get('Type', '')).strip() == 'Virtual Room'
        if is_parent:
            row['OccupancyRaw'] = sub
            if direct_cnt > 0:
                row['Occupancy'] = f"{sub} Total ({direct_cnt} floating)"
            else:
                row['Occupancy'] = f"{sub} Total"
        else:
            row['OccupancyRaw'] = direct_cnt
            if max_val > 0: row['Occupancy'] = f"{direct_cnt}/{max_val}"
            else: row['Occupancy'] = f"{direct_cnt} items"

        # Hotfix 2026-09-29: Spoolman keeps listing a location that only its
        # ARCHIVED spools still reference (its own Locations page hides it), so a
        # location removed in Spoolman lingered here forever — and its Delete
        # "succeeded" without removing anything. Hide a synthesized native row
        # once no live spool (or deployed ghost) sits at it and nothing nests
        # under it — but only when the spool list was actually read: a failed
        # read leaves every count at 0 and would hide live locations too.
        synth_native = row.pop('_synth_native', False)
        if synth_native and spools_read_ok and direct_cnt == 0 and not is_parent:
            continue
        if synth_native:
            row['Synthesized'] = True   # a Spoolman location with no FCC row
        final_list.append(row)

    # 18.1 — virtual UNKNOWN bucket, pinned to the BOTTOM of the list
    # (Derek's pick: bottom over top because spools land here when they're
    # physically misplaced; finding them is the goal, so they shouldn't
    # crowd the top of the manager). Distinct from Unassigned (which is
    # "deliberately on the workbench, awaiting a destination"); Unknown
    # is "we don't know where it actually is — it's not at the location
    # its tag claims." Riff on Unassigned visual treatment but yellow
    # to flag as a caution state. The frontend renders the badge.
    final_list.append({
        "LocationID": "UNKNOWN",
        "Name": "❓ Unknown (Physically Lost)",
        "Type": "Unknown",
        "Occupancy": f"{unknown_count} items",
        "Max Spools": 0,
        "parent_id": None,  # L271 Phase 2.5 — virtual top-level row
        "Synthesized": True,
    })
    # FilaBridge Phase-2: per-printer credentials (ip + api_key) live on the
    # Printer rows but must NEVER reach the browser — locations.json has no
    # secret-sentinel machinery the way config.json does. Strip them from this
    # GET. The printer-map Settings editor reads creds through its own masked
    # endpoint instead.
    for _row in final_list:
        if isinstance(_row, dict):
            _row.pop(locations_db.PRINTER_CREDS_KEY, None)
    # Group 71.5: the color a person picked for the row's Type (⚙️ Settings), on the row its
    # badge is drawn from. None for a Type left at its default.
    type_badges.add_colors(final_list)
    resp = jsonify(final_list)
    # reads-1 (Group 52 review): whether the counts above were read. The answer
    # stays the bare list every caller iterates, so the outcome rides a header:
    # 'failed' means the spool list couldn't be read and every count is 0 for
    # that reason alone. The page then keeps the counts it showed and says
    # Spoolman didn't answer. (The heartbeat says the same in `spool_read`.)
    resp.headers[SPOOL_READ_HEADER] = 'ok' if spools_read_ok else 'failed'
    return resp

@app.route('/api/locations', methods=['POST'])
def api_save_location():
    data = request.json
    old_id = data.get('old_id')
    new_entry = data.get('new_data')
    # Group 46.5 — refuse a blank LocationID. One used to be accepted, and the
    # row could never be repaired: `if old_id:` is falsy for it, so renaming it
    # appended a second row and left the blank one behind (and the next rename
    # collided with that copy: "already exists"). Existing blank rows are left
    # alone — prod has a hand-made one — and are removed through the explicit
    # DELETE ?blank_id=1 path below, not a migration.
    if not isinstance(new_entry, dict) or not str(new_entry.get('LocationID') or '').strip():
        return jsonify({"success": False,
                        "error": "A location needs a Location ID: type one, then save."}), 400
    # A new ID is held to what its label can carry (Group 71.2), its spaces tidied: "BOX 3 "
    # was another place than its own label's "BOX 3". The ID a place has already is its own,
    # but for spaces at its ends.
    _new_id = str(new_entry['LocationID']).strip()
    if _new_id != str(old_id or '').strip():
        _new_id = " ".join(_new_id.split())
        _why = locations_db.id_refusal(_new_id)
        if _why:
            return jsonify({"success": False, "error": _why}), 400
    new_entry['LocationID'] = _new_id
    # Group 71.4: a Type typed another way ('dryer box') is saved as the one it is.
    if 'Type' in new_entry:
        new_entry['Type'] = locations_db.canonical_type(new_entry['Type'])
    # Group 38 follow-up — serialize the whole load→mutate→save cycle. Split into
    # a private helper purely so the long body keeps its indentation and the diff
    # stays reviewable; the route and its endpoint name are unchanged, so
    # test_route_table_pin.py is unaffected. No Spoolman I/O inside, so the lock
    # is held only for the file operations.
    with locations_db.locations_write_lock():
        return _api_save_location_locked(old_id, new_entry)


def _api_save_location_locked(old_id, new_entry):
    """Body of `api_save_location`. Caller MUST hold locations_write_lock()."""
    current_list = locations_db.load_locations_list()
    old_row = None
    if old_id:
        # Group 67.6: a hand-edited row with no LocationID (or one that isn't a
        # dict) raised here, so no location could be saved; it stays in the file.
        old_row = next((r for r in current_list
                        if isinstance(r, dict) and r.get('LocationID') == old_id), None)
        current_list = [row for row in current_list
                        if not (isinstance(row, dict) and row.get('LocationID') == old_id)]

    # L271 Phase 5 (review #7): reject a create/rename onto an id that already
    # exists — current_list has the row's own (old) id removed, so any remaining
    # match is a genuine duplicate (the hard invariant test_no_duplicate_LocationIDs
    # guards). Editable #edit-id + the new Parent selector make rename reachable.
    if isinstance(new_entry, dict):
        _new_lid_dup = str(new_entry.get('LocationID', '')).strip().upper()
        if _new_lid_dup and any(str(r.get('LocationID', '')).strip().upper() == _new_lid_dup
                                for r in current_list if isinstance(r, dict)):
            return jsonify({"success": False,
                            "error": f"There is already a place with the ID {new_entry.get('LocationID')}."}), 400

    # Hotfix 2026-09-29: a printer's toolheads are grouped under it by LocationID
    # prefix and spools sit at a toolhead's id, so changing either id here left
    # heads and spools pointing at nothing (and the next Settings save split the
    # printer in two). Until a real rename cascade exists, refuse — the display
    # Name, which is what the printer status shows, stays freely editable.
    if isinstance(new_entry, dict) and old_row is not None:
        _old_u = str(old_row.get('LocationID', '')).strip().upper()
        _new_u = str(new_entry.get('LocationID', '')).strip().upper()
        if _old_u != _new_u:
            if (str(old_row.get('Type', '')).strip().lower() == 'printer'
                    and any(isinstance(t, dict) for t in (old_row.get('toolheads') or []))):
                return jsonify({"success": False,
                                "error": f"Printer {_old_u}'s ID can't be changed here — its toolheads are "
                                         f"keyed by it. Change its Name instead (that's what the printer "
                                         f"status shows)."}), 400
            _owner = locations_db.printer_owning_toolhead(current_list, _old_u)
            if _owner:
                return jsonify({"success": False,
                                "error": f"{_old_u} is a toolhead of printer {_owner}, so its ID can't be "
                                         f"changed here. Change its Name instead, or remove it in Settings → "
                                         f"Toolheads and add the new ID."}), 400
        # Re-typing a printer that owns other toolheads drops them all from the
        # printer map — and the new-Type row would then slip past the Printer
        # delete guard. Same rule as that guard: remove the heads first.
        _new_type = str(new_entry.get('Type') or old_row.get('Type') or '').strip().lower()
        if str(old_row.get('Type', '')).strip().lower() == 'printer' and _new_type != 'printer':
            _heads = [str(t.get('location_id', '')).strip().upper()
                      for t in (old_row.get('toolheads') or []) if isinstance(t, dict)]
            if any(h and h != _old_u for h in _heads):
                return jsonify({"success": False,
                                "error": f"Printer {_old_u} still has toolheads — remove them in ⚙️ Settings → "
                                         f"Toolheads before changing its Type."}), 400

    # Hotfix 2026-09-29: a Printer is found by its display Name (creds, the status
    # widget, deducts), so trim it and refuse one another Printer row carries.
    if isinstance(new_entry, dict):
        if isinstance(new_entry.get('Name'), str):
            new_entry['Name'] = new_entry['Name'].strip()
        _eff_type = new_entry.get('Type') or (old_row or {}).get('Type') or ''
        if str(_eff_type).strip().lower() == 'printer':
            _pname = str(new_entry.get('Name', '')).strip()
            _probe = dict(new_entry, Type='Printer')
            _shared = locations_db.shared_printer_names(current_list + [_probe], {_pname}) if _pname else {}
            if _shared:
                _mine = str(new_entry.get('LocationID', '')).strip()
                _others = [i for i in _shared.get(_pname, []) if i != _mine] or _shared.get(_pname, [])
                return jsonify({"success": False,
                                "error": f"Printer name '{_pname}' is already used by "
                                         f"{', '.join(_others)} — give each printer its own name."}), 400

    # L271 Phase 5: when the Edit modal sends an EXPLICIT parent_id (the new
    # Parent selector), validate it before persisting — it must reference an
    # existing row and must not create a cycle (self, or a descendant of this
    # row). An empty/None explicit value means "top level" and is allowed. The
    # auto-derive path (parent_id absent) is already safe and is untouched.
    # current_list already has the row's own (old) id filtered out above.
    if isinstance(new_entry, dict) and 'parent_id' in new_entry:
        _pid = new_entry.get('parent_id')
        _pid_norm = None if _pid in (None, '') else str(_pid).strip().upper()
        if _pid_norm is not None:
            _new_lid = str(new_entry.get('LocationID', '')).strip().upper()
            _existing = {str(r.get('LocationID', '')).strip().upper()
                         for r in current_list if isinstance(r, dict)}
            if _pid_norm == _new_lid:
                return jsonify({"success": False, "error": "A location can't be its own parent."}), 400
            # A valid parent is an on-disk row OR a known pseudo-room prefix
            # (PM/PJ/TST → virtual rooms with no real row), matching the
            # dangling-FK contract in test_locations_json_integrity.
            if _pid_norm not in _existing and _pid_norm not in locations_db.PSEUDO_ROOM_PREFIXES:
                return jsonify({"success": False, "error": f"Parent '{_pid}' is not an existing location."}), 400
            # strict=True so a DANGLING dashed parent_id elsewhere can't prefix-
            # derive a phantom ancestor and spuriously reject a valid move (review #5).
            _pmap = locations_db.build_parent_map(current_list + [new_entry])
            if locations_db.is_descendant(_pid_norm, _new_lid, parent_map=_pmap, strict=True):
                return jsonify({"success": False,
                                "error": "That place is inside this one, so it can't be its parent."}), 400
        # Canonicalize the stored value (review #6): None for top-level, else the
        # upper-cased id — consistent with how every other write path stores it.
        new_entry['parent_id'] = _pid_norm

    if old_id:
        state.add_log_entry(f"📝 Updated: {new_entry['LocationID']}")
    else:
        state.add_log_entry(f"✨ Created: {new_entry['LocationID']}")
    # L271 Phase 3.5 (review fix #4): stamp parent_id at write time, but PRESERVE
    # the existing parent_id on an IN-PLACE edit (same LocationID). The edit
    # modal only sends LocationID/Name/Type/Max Spools — never parent_id — so a
    # naive recompute would un-nest a Printer (immediate_parent_for('XL') → None,
    # there's no dashed ancestor) and silently revert an operator-set parent_id
    # on every field edit. Only CREATE or RENAME (re)derives the immediate parent
    # from the new LocationID; a Printer's room is then (re)resolved by the
    # startup migration. Respect an explicitly-supplied parent_id.
    if isinstance(new_entry, dict) and 'parent_id' not in new_entry:
        same_id = (old_row is not None
                   and str(old_row.get('LocationID', '')) == str(new_entry.get('LocationID', ''))
                   and 'parent_id' in old_row)
        if same_id:
            new_entry['parent_id'] = old_row.get('parent_id')
        else:
            new_entry['parent_id'] = locations_db.immediate_parent_for(
                new_entry.get('LocationID'), current_list)
    # Group 70c (Derek, 2026-12-19, L1): Edit Location's 📍 Label default, sent as `label_set`
    # (this location's own label) and `label_set_slots` (its slots' labels): '' uses its
    # kind's default, 'print' or 'leave' overrides it here. Kept in the row's extra.
    _own_sets = {}
    if isinstance(new_entry, dict):
        for _k in (label_sets.OWN, label_sets.OWN_SLOTS):
            if _k in new_entry:
                _v = new_entry.pop(_k)
                _v = '' if _v is None else _v
                if _v not in ('',) + label_sets.CHOICES:
                    return jsonify({"success": False,
                                    "error": "A location's label default is its kind's default, Print by "
                                             "default or Leave out by default."}), 400
                _own_sets[_k] = _v
    # Carry forward every field the edit modal doesn't own. The modal posts only
    # LocationID/Name/Type/Max Spools (+ parent_id, handled above) and this POST
    # replaces the whole row, so anything else on the old row was silently
    # DROPPED — printer_creds (redacted out of GET /api/locations, FilaBridge
    # Phase-2), and until the 2026-09-29 hotfix also a Printer's toolheads[]
    # (renaming the printer made its heads vanish) and a Dryer Box's
    # extra.slot_targets (renaming the box wiped its feeds). A key the caller
    # does send still wins, so an explicit creds object replaces the stored one.
    if isinstance(new_entry, dict) and old_row is not None:
        _sent_extra = 'extra' in new_entry
        for _k, _v in old_row.items():
            if _k in ('LocationID', 'parent_id') or _k in new_entry:
                continue
            new_entry[_k] = _v
        # Carried slot bindings must still fit the row: a box re-typed away from
        # Dryer Box keeps no feeds (every binding reader filters on the Type, so
        # they'd be invisible yet still block toolhead removals), and a box
        # shrunk to fewer slots drops the bindings of the slots it lost (they'd
        # otherwise surface as phantom Quick-Swap slots).
        _ex = new_entry.get('extra')
        if not _sent_extra and isinstance(_ex, dict) and 'slot_targets' in _ex:
            _ex = dict(_ex)
            if str(new_entry.get('Type', '')).strip() != locations_db.DRYER_BOX_TYPE:
                _ex.pop('slot_targets', None)
                _ex.pop('slot_order', None)
            elif isinstance(_ex.get('slot_targets'), dict):
                try:
                    _max_slots = int(str(new_entry.get('Max Spools', '')).strip())
                except (TypeError, ValueError):
                    _max_slots = None
                if _max_slots is not None:
                    _ex['slot_targets'] = {k: v for k, v in _ex['slot_targets'].items()
                                           if not (str(k).strip().isdigit() and int(str(k).strip()) > _max_slots)}
            new_entry['extra'] = _ex
    if _own_sets:
        _ex = new_entry.get('extra')
        _had = isinstance(_ex, dict)
        _ex = dict(_ex) if _had else {}
        for _k, _v in _own_sets.items():
            if _v:
                _ex[_k] = _v
            else:
                _ex.pop(_k, None)
        # Every editor save sends its choice, '' to follow its kind: a row with no extra of
        # its own gets none from that (an empty one was written onto every location saved).
        if _had or _ex:
            new_entry['extra'] = _ex
    # Hotfix 2026-09-29: a toolhead that is new here, or newly a toolhead under
    # this Printer (re-typed / re-parented), joins that printer's toolheads[]
    # when its tool number is unambiguous, so the printer status, bindings and
    # deducts see it; otherwise the user is told to add it in Settings. A plain
    # edit of an existing row never re-registers it (that would undo a removal
    # made in Settings), but says so while no printer lists it (a head whose Type
    # was typed by hand: Group 71's review). The Settings-editor half lives in
    # PUT /api/printer_map.
    _registered_on, _reg_warning = None, None
    if isinstance(new_entry, dict):
        _joins = (old_row is None
                  or str(old_row.get('Type', '')).strip() != str(new_entry.get('Type', '')).strip()
                  or str(old_row.get('parent_id') or '').strip().upper()
                  != str(new_entry.get('parent_id') or '').strip().upper())
        _registered_on, _reg_warning = locations_db.register_toolhead_on_printer(current_list, new_entry, join=_joins)
    if _registered_on:
        state.add_log_entry(f"🧩 {new_entry.get('LocationID')} added to printer {_registered_on}'s toolheads")
    current_list.append(new_entry)
    current_list.sort(key=lambda x: str(x.get('LocationID', '')))
    if not locations_db.save_locations_list(current_list):
        state.add_log_entry(f"❌ Location save FAILED: {new_entry.get('LocationID')}", "ERROR", "ff4444")
        return jsonify({"success": False, "error": "FCC couldn't write its list of places, so nothing was saved. Try again in a moment."}), 500
    if _reg_warning:
        return jsonify({"success": True, "warning": _reg_warning})
    return jsonify({"success": True})

def _is_blank_id_row(row):
    return isinstance(row, dict) and not str(row.get('LocationID') or '').strip()


def _delete_blank_id_rows():
    """Group 46.5 — remove every row whose LocationID is blank or whitespace.

    The explicit repair path for a row saved before the save guard existed
    (dev's "TestCart" repro, prod's hand-made "Unknown Location"); `?id=` can't
    name such a row. `/api/locations` shows two blank rows as one, so one delete
    removes them all. Deliberately NO Spoolman cascade: a blank location is how
    Spoolman spells "unassigned", so the generic cascade's
    get_spools_at_location('') could reach every unassigned spool.
    """
    with locations_db.locations_write_lock():
        current = locations_db.load_locations_list()
        blank = [r for r in current if _is_blank_id_row(r)]
        if not blank:
            return jsonify({"success": False, "msg": "No location has a blank LocationID."}), 404
        if not locations_db.save_locations_list([r for r in current if not _is_blank_id_row(r)]):
            state.add_log_entry("❌ Deleting the location row(s) with a blank LocationID FAILED — "
                                "locations.json was not written", "ERROR", "ff4444")
            words = "FCC couldn't write its list of places, so nothing was deleted. Try again in a moment."
            return jsonify({"success": False, "msg": words, "error": words}), 500
    names = ", ".join(repr(str(r.get('Name') or '')) for r in blank)
    state.add_log_entry(f"🗑️ Deleted {len(blank)} location row(s) with a blank LocationID ({names})", "WARNING")
    return jsonify({"success": True, "deleted": len(blank)})


def _not_deleted(target, why, unassigned=(), trails_cleared=(), undeployed=()):
    """A delete that stopped keeps its row, but the spool writes before the stop
    landed. Say which, so a kept box isn't silently missing a spool that still
    sits in it (Group 41 review)."""
    ids = lambda sids: ", ".join(f"#{s}" for s in sids)  # noqa: E731
    msg = f"{target} was NOT deleted: {why}"
    if unassigned:
        msg += f" Already unassigned: {ids(unassigned)}."
    if undeployed:
        msg += f" Already un-deployed: {ids(undeployed)}."
    if trails_cleared:
        msg += f" Box link already cleared: {ids(trails_cleared)}."
    return msg


@app.route('/api/locations', methods=['DELETE'])
def api_delete_location():
    target = request.args.get('id', '').strip()
    # Group 46.5 — the blank-LocationID row is deleted only when asked for by
    # name (?blank_id=1), never because an id went missing.
    if request.args.get('blank_id', '').strip().lower() in ('1', 'true', 'yes'):
        if target:
            return jsonify({"success": False, "msg": "Send either id or blank_id, not both."}), 400
        return _delete_blank_id_rows()
    # 28.B1 — a missing/blank id is a client validation error: answer 400 with a
    # message rather than a bare 200 {"success": false}.
    if not target: return jsonify({"success": False, "msg": "No location id provided."}), 400
    confirm_active = request.args.get('confirm_active_print', '').strip().lower() in ('1', 'true', 'yes')

    # The review of Group 67 (A4): a locations file FCC couldn't read (the disk refused
    # it, its root isn't a list, or it isn't valid JSON, which raised an HTML 500) is no
    # "isn't a saved location": the delete is refused below, nothing read or written.
    locations_db.forget_read_failure()
    try:
        current = locations_db.load_locations_list()
        unread = "its read failed (hub.log's line before this says why)" if locations_db.last_read_failed() else None
    except Exception as e:
        current, unread = [], " ".join(f"{type(e).__name__}: {e}".split())
    _t_u = target.upper()
    # Group 41.3 / 41.9 — the two built-in lists are not locations.
    if _t_u in ('UNASSIGNED', 'UNKNOWN'):
        name = "Unassigned" if _t_u == 'UNASSIGNED' else "Unknown (Physically Lost)"
        msg = f"{name} is a built-in list, not a location, so it can't be deleted."
        return jsonify({"success": False, "msg": msg, "error": msg}), 400
    if unread:
        state.logger.warning(f"Delete of {target} refused: FCC couldn't read locations.json: {unread}")
        msg = f"Couldn't read the locations file, so {target} wasn't deleted. Try again in a moment."
        state.add_log_entry(f"⚠️ Delete refused: {state.esc(msg)}", "WARNING", "ffaa00")
        return jsonify({"success": False, "msg": msg, "error": msg}), 502
    _guard_row = next(
        (r for r in current if isinstance(r, dict) and str(r.get('LocationID', '')).strip().upper() == _t_u),
        None)  # an API caller's lowercase id must not slip past the guards
    if _guard_row is None:
        # Group 41.3 — a "(Room)" or Spoolman-native row has nothing on disk to
        # delete; the old path still unassigned every spool its prefix matched.
        msg = (f"{target} isn't a saved location (FCC only knows it from its spools), so there's "
               f"nothing to delete. Move its spools elsewhere and it disappears.")
        state.add_log_entry(f"⚠️ Delete refused: {msg}", "WARNING", "ffaa00")
        return jsonify({"success": False, "msg": msg, "error": msg}), 409
    # Work on the row's own spelling from here on.
    target = str(_guard_row.get('LocationID', '')).strip()
    target_row = _guard_row
    is_toolhead = str(target_row.get('Type', '')).strip() in locations_db.TOOLHEAD_TYPES

    # Hotfix 2026-09-29: deleting a printer that still owns toolheads took the
    # generic path below, whose location match includes child ids — it set every
    # loaded spool on every head to Unassigned (no active-print check) and left
    # the head rows orphaned. Deleting it was also the only way to rename it
    # before the edit fix. Refuse until its heads are gone; a dual-role printer
    # that is only its own toolhead (the old Core One) keeps the existing path.
    if str(_guard_row.get('Type', '')).strip().lower() == 'printer':
        _heads = [str(h.get('location_id', '')).strip().upper()
                  for h in (_guard_row.get('toolheads') or []) if isinstance(h, dict)]
        _other_heads = [h for h in _heads if h and h != _t_u]
        if _other_heads:
            _msg = (f"Printer {target} still has {len(_other_heads)} toolhead(s) "
                    f"({', '.join(_other_heads[:4])}{'…' if len(_other_heads) > 4 else ''}). "
                    f"Remove them in ⚙️ Settings → Toolheads first. To rename the printer, "
                    f"edit its Name instead of deleting it.")
            return jsonify({"success": False, "msg": _msg, "error": _msg}), 409

    # Group 41.3 (Derek's Q4 C, and his 2026-10-13 answer for every type): a
    # location that still contains other locations is not deleted; move or
    # delete them first. Deleting a Room used to empty every box and drawer in it
    # while their rows stayed. Nothing is read or written.
    children = sorted(
        str(r.get('LocationID', '')).strip() for r in current
        if isinstance(r, dict) and str(r.get('parent_id') or '').strip().upper() == _t_u
        and str(r.get('LocationID', '')).strip().upper() != _t_u)
    if children:
        shown = (logic._and_list(children) if len(children) <= 6
                 else ", ".join(children[:5]) + f" and {len(children) - 5} more")
        msg = f"{target} still contains {shown} — move or delete them first."
        state.add_log_entry(f"⚠️ Delete refused: {msg}", "WARNING", "ffaa00")
        return jsonify({"success": False, "msg": msg, "error": msg, "children": children}), 409

    if is_toolhead:
        # Group 20.3: a toolhead delete needs the FULL cascade — direct spools →
        # UNASSIGNED, ghost spools un-deployed (NOT yanked from their box),
        # filabridge unmapped, dryer-box slot_targets feeding it dropped, and the
        # toolhead pruned from its Printer row's toolheads[]. The cascade mutates
        # `current` for the locations.json-side cleanup; we then remove the row +
        # save ONCE. An active print on the toolhead blocks with requires_confirm.
        #
        # Group 38 follow-up — this branch holds the write lock across the
        # cascade's Spoolman calls, DELIBERATELY. The cascade's locations.json
        # edits (slot_targets cleared, toolheads[] pruned) live in `current`, so
        # they can't be re-read afterwards the way the non-toolhead branch below
        # does. A location delete is rare and user-initiated, and interleaving a
        # binding save with a half-applied delete cascade would be wrong anyway.
        # Re-read inside the lock so the cascade starts from a snapshot nobody
        # could have mutated between the pre-flight read and here.
        with locations_db.locations_write_lock():
            current = locations_db.load_locations_list()
            result = logic.perform_toolhead_delete_cascade(target, current, confirm_active_print=confirm_active)
            if isinstance(result, dict) and result.get("status") == "requires_confirm":
                return jsonify({"success": False, **result}), 409
            if result["errors"]:
                # Group 41.3 — keep the row. The cascade's locations.json edits
                # live only in `current` and are not saved, so nothing
                # half-applies on disk; a retry finds only what's still there.
                msg = _not_deleted(target, f"{'; '.join(result['errors'])}. Fix that and delete it again.",
                                   unassigned=result["unassigned"], undeployed=result["undeployed"])
                state.add_log_entry(f"❌ {msg}", "ERROR", "ff4444")
                return jsonify({"success": False, "msg": msg, "error": msg, "cascade": result}), 502
            new_list = [row for row in current if str(row.get('LocationID', '')).strip() != target]
            saved = locations_db.save_locations_list(new_list)
        if not saved:
            msg = _not_deleted(target, "locations.json could not be saved.",
                               unassigned=result["unassigned"], undeployed=result["undeployed"])
            state.add_log_entry(f"❌ {msg}", "ERROR", "ff4444")
            return jsonify({"success": False, "msg": msg, "error": msg, "cascade": result}), 500
        bits = []
        if result["unassigned"]:
            bits.append(f"{len(result['unassigned'])} spool(s) → UNASSIGNED")
        if result["undeployed"]:
            bits.append(f"{len(result['undeployed'])} un-deployed")
        if result["slot_bindings_cleared"]:
            bits.append(f"{len(result['slot_bindings_cleared'])} slot binding(s) cleared")
        if result["toolhead_pruned_from"]:
            bits.append(f"pruned from {', '.join(str(p) for p in result['toolhead_pruned_from'])}")
        detail = "; ".join(bits) if bits else "nothing referenced it"
        state.add_log_entry(f"🗑️ Deleted toolhead {state.esc(target)} — {detail}", "WARNING")
        return jsonify({"success": True, "cascade": result, "msg": f"Deleted toolhead {target}: {detail}."})

    # Non-toolhead delete (box, cart, shelf, an emptied Room). Group 41.3:
    #   - read STRICTLY: a Spoolman blip used to read as "empty", and the row
    #     was deleted with its spools still filed on it;
    #   - a spool loaded on a head is never touched (Group 37's invariant: a
    #     delete must never reach a live toolhead), and is reported;
    #   - a deployed spool whose trail names exactly this row keeps its place
    #     and loses only that trail (the toolhead cascade does the same);
    #   - the rest are unassigned WITH their box links cleared (it used to be a
    #     location-only PATCH that left container_slot / physical_source);
    #   - only the spools filed on the row itself, never the prefix hits the
    #     matcher adds for a dash-less id: Derek's Q4 C for an emptied Room, and
    #     the Group 41 review for every other type (a "Virtual Room / Zone" or an
    #     untyped parent was swept by prefix). A dashed id has no prefix hits;
    #   - any write that fails keeps the row, logged at ERROR, and the answer
    #     names what had already landed.
    try:
        contents = spoolman_api.get_spools_at_location_detailed_strict(target)
    except Exception as e:
        msg = f"Couldn't read {target} from Spoolman, so it was NOT deleted ({e}). Try again."
        state.add_log_entry(f"❌ {state.esc(msg)}", "ERROR", "ff4444")
        return jsonify({"success": False, "msg": msg, "error": msg}), 502
    printer_map = locations_db.get_active_printer_map()
    rows_by_id = {str(r.get('LocationID', '')).strip().upper(): r for r in current if isinstance(r, dict)}
    unassigned, trails_cleared, skipped_loaded, errors = [], [], [], []
    for item in contents:
        sid = item.get('id')
        if item.get('is_ghost'):
            trail = str(item.get('location') or '').strip().strip('"').upper()
            if trail != _t_u:
                continue  # its trail names a surviving location under this prefix
            payload = {"extra": {"physical_source": "", "physical_source_slot": ""}}
            done, bucket = "box link cleared", trails_cleared
        else:
            own = str(item.get('location') or '').strip().strip('"').upper()
            if own != _t_u and logic._is_single_occupancy(own, printer_map, rows_by_id):
                skipped_loaded.append(sid)
                continue
            if own != _t_u:
                continue  # a prefix hit: filed on another location, not this row
            payload = {"location": "", "extra": {"container_slot": "", "physical_source": "",
                                                 "physical_source_slot": ""}}
            done, bucket = "unassigned", unassigned
        if spoolman_api.update_spool(sid, payload):
            bucket.append(sid)
        else:
            err = spoolman_api.LAST_SPOOLMAN_ERROR or "unknown error"
            errors.append(f"#{sid} ({err})")
            state.add_log_entry(f"❌ Deleting {state.esc(target)}: Spool #{sid} not {done}: {state.esc(err)}", "ERROR", "ff4444")
    if errors:
        msg = _not_deleted(target, f"{', '.join(errors)} could not be updated. Fix that and delete it again.",
                           unassigned=unassigned, trails_cleared=trails_cleared)
        state.add_log_entry(f"❌ {msg}", "ERROR", "ff4444")
        return jsonify({"success": False, "msg": msg, "error": msg, "unassigned": unassigned,
                        "trails_cleared": trails_cleared, "skipped_loaded": skipped_loaded}), 502

    # Group 38 follow-up — the Spoolman cascade above is N NAS round-trips, so it
    # runs OUTSIDE the lock; only the file cycle is serialized. Re-read here
    # rather than reusing `current`, which was read BEFORE that cascade: writing
    # the stale snapshot would revert anything persisted while the cascade ran.
    # That is a latent bug independent of the locking work — the longer the
    # cascade, the wider the window.
    with locations_db.locations_write_lock():
        current = locations_db.load_locations_list()
        new_list = [row for row in current if str(row.get('LocationID', '')).strip() != target]
        saved = locations_db.save_locations_list(new_list)
    if not saved:
        msg = _not_deleted(target, "locations.json could not be saved.",
                           unassigned=unassigned, trails_cleared=trails_cleared)
        state.add_log_entry(f"❌ {msg}", "ERROR", "ff4444")
        return jsonify({"success": False, "msg": msg, "error": msg, "unassigned": unassigned,
                        "trails_cleared": trails_cleared, "skipped_loaded": skipped_loaded}), 500
    bits = []
    if unassigned:
        bits.append(f"{len(unassigned)} spool(s) → Unassigned")
    if trails_cleared:
        bits.append(f"{len(trails_cleared)} box link(s) cleared")
    if skipped_loaded:
        bits.append(f"{len(skipped_loaded)} loaded on a head left in place")
    detail = "; ".join(bits) if bits else "it held no spools"
    state.add_log_entry(f"🗑️ Deleted: {state.esc(target)} — {detail}", "WARNING")
    return jsonify({"success": True, "unassigned": unassigned, "trails_cleared": trails_cleared,
                    "skipped_loaded": skipped_loaded, "msg": f"Deleted {target}: {detail}."})


@app.route('/api/spool/<int:sid>', methods=['DELETE'])
def api_delete_spool(sid):
    """Hard-delete a spool from Spoolman. Triggered from the buried Delete
    action in the spool details modal (see inv_details.js). The frontend
    is responsible for the double-confirm UX (type-the-id pattern); this
    endpoint trusts the request and just executes the delete."""
    # 28.B3 — existence guard: a nonexistent (or unreadable) spool fails closed
    # with 404 instead of blindly attempting the delete and surfacing a Spoolman
    # rejection as a 502. Fail-closed also avoids a blind delete on a transient
    # get_spool blip.
    # Group 67.1: only Spoolman's 404 is "no such spool"; a read that reached no spool
    # (a 5xx, an auth proxy's 401, a body FCC can't read, no answer) deletes nothing
    # and says so (502), never "not found".
    spoolman_api.forget_read_outcomes()
    snapshot = spoolman_api.get_spool(sid)
    if snapshot is None:
        if spoolman_api.couldnt_read('spool', sid):
            msg = f"Couldn't read spool #{sid}, so nothing was deleted."
            state.add_log_entry(f"⚠️ Delete Spool #{sid}: {msg}", "WARNING", "ff8800")
            return jsonify({"success": False, "error": msg}), 502
        state.add_log_entry(f"⚠️ Delete Spool #{sid}: not found in Spoolman", "WARNING", "ff8800")
        return jsonify({"success": False, "error": f"There is no spool #{sid} in Spoolman."}), 404
    label = f"#{sid}"
    fil = snapshot.get('filament') or {}
    if fil.get('name'):
        label = f"#{sid} ({fil.get('name')})"
    if not spoolman_api.delete_spool(sid):
        err = spoolman_api.LAST_SPOOLMAN_ERROR or "Spoolman rejected the delete"
        state.add_log_entry(f"❌ Failed to delete Spool {state.esc(label)}: {html.escape(str(err), quote=False)}",
                            "ERROR", "ff4444")
        return jsonify({"success": False, "error": err}), 502
    state.add_log_entry(f"🗑️ Deleted Spool {state.esc(label)}", "WARNING", "ff8800")
    return jsonify({"success": True, "deleted_spool_id": sid})


@app.route('/api/filament/<int:fid>', methods=['DELETE'])
def api_delete_filament(fid):
    """Cascade-delete a filament: removes every child spool first, then
    deletes the filament itself. Returns a per-spool error list so the
    frontend can surface partial failures.

    Spoolman refuses to delete a filament that still has child spools, so
    cascade is the only correct path from the UI side. Triggered from the
    buried Delete action in the filament details modal — the frontend
    enforces the double-confirm and the "type CONFIRM" cascade prompt.

    Group 67.2: nothing is deleted until FCC has read both the filament (only
    Spoolman's 404 is "there is no filament #12"; any other answer that isn't
    the filament is "couldn't read") and its spools, archived ones included,
    through the one strict per-filament read (spoolman_api.read_filament_spools).
    A list FCC couldn't read used to be "no spools", and the delete went straight
    on to the filament. Archived spools are deleted with the others (C4): the
    page's warning has always counted them, and left in place they kept the
    filament from being deleted, the delete half done."""
    spoolman_api.forget_read_outcomes()
    snapshot = spoolman_api.get_filament(fid)
    if not snapshot:
        if spoolman_api.couldnt_read('filament', fid):
            msg = f"Couldn't read filament #{fid} from Spoolman, so nothing was deleted. Try again in a moment."
            state.add_log_entry(f"⚠️ {html.escape(msg, quote=False)}", "WARNING", "ffaa00")
            return jsonify({"success": False, "error": msg}), 502
        return jsonify({"success": False, "error": f"There is no filament #{fid} in Spoolman."}), 404
    fil_label = f"#{fid}"
    if snapshot.get('name'):
        fil_label = f"#{fid} ({snapshot.get('name')})"
    # The Activity Log is HTML: the name is Spoolman's free text.
    fil_html = html.escape(fil_label, quote=False)

    children, why = spoolman_api.read_filament_spools(fid, allow_archived=True)
    if why:
        msg = (f"Couldn't list filament #{fid}'s spools: {why['words']} Nothing was deleted"
               + ("; try again in a moment." if why['retry'] else "."))
        state.add_log_entry(f"⚠️ Filament {fil_html} wasn't deleted: {html.escape(msg, quote=False)}",
                            "WARNING", "ffaa00")
        return jsonify({"success": False, "error": msg}), 502

    deleted_spool_ids = []
    deleted_archived = 0
    spool_errors = []
    for s in children:
        sid = s.get('id')
        if sid is None:
            continue
        if spoolman_api.delete_spool(sid):
            deleted_spool_ids.append(sid)
            deleted_archived += 1 if s.get('archived') else 0
        else:
            err = spoolman_api.LAST_SPOOLMAN_ERROR or "Spoolman rejected the delete"
            state.add_log_entry(f"❌ Cascade delete: failed to delete Spool #{sid} (parent Filament {fil_html}): "
                                f"{html.escape(str(err), quote=False)}",
                                "ERROR", "ff4444")
            spool_errors.append({"spool_id": sid, "error": err})
            # 28.B2 — stop on the FIRST child failure ('abort' should abort):
            # the filament delete will be aborted anyway, so continuing to delete
            # the remaining children is needlessly destructive. Leaves a coherent
            # partial state (only children before the failure are gone).
            break

    if spool_errors:
        # Don't try to delete the filament if any child spool failed —
        # Spoolman will reject it anyway, and partial state is recoverable.
        return jsonify({
            "success": False,
            "error": (f"Couldn't delete spool #{spool_errors[0]['spool_id']}, so the filament stays."
                      + (f" Deleted already: {', '.join(f'#{s}' for s in deleted_spool_ids)}." if deleted_spool_ids else "")),
            "deleted_spool_ids": deleted_spool_ids,
            "spool_errors": spool_errors,
        }), 502

    if not spoolman_api.delete_filament(fid):
        err = spoolman_api.LAST_SPOOLMAN_ERROR or "Spoolman rejected the delete"
        state.add_log_entry(f"❌ Failed to delete Filament {fil_html}: {html.escape(str(err), quote=False)}",
                            "ERROR", "ff4444")
        return jsonify({
            "success": False,
            "error": err,
            "deleted_spool_ids": deleted_spool_ids,
        }), 502

    if deleted_spool_ids:
        archived_words = f", {deleted_archived} of them archived" if deleted_archived else ""
        state.add_log_entry(
            f"🗑️ Deleted Filament {fil_html} (cascade: {len(deleted_spool_ids)} child spool(s){archived_words})",
            "WARNING", "ff8800",
        )
    else:
        state.add_log_entry(f"🗑️ Deleted Filament {fil_html}", "WARNING", "ff8800")
    return jsonify({
        "success": True,
        "deleted_filament_id": fid,
        "deleted_spool_ids": deleted_spool_ids,
    })


def _sentence(words):
    """`words` ending as a sentence, for an answer that says more after them."""
    words = str(words or '').strip()
    return words if words.endswith(('.', '!', '?')) else words + '.'


def _int_id(value):
    """An id as Spoolman sends one: an int, and not a bool (True is an int)."""
    return isinstance(value, int) and not isinstance(value, bool)


_MERGE_RETRY = " Nothing was merged; try again in a moment."
_MERGE_LIST_UNREAD = "Could not list source spools: Spoolman's answer couldn't be read." + _MERGE_RETRY


def _merge_filament(fid, role):
    """One end of a merge, read through get_filament_answer (Group 53 review,
    D3b): (the filament, None), or (None, the route's answer). get_filament
    handed back Spoolman's body whatever the status, so a deleted filament's 404
    body, and a 500's error body, read as found and the merge went on. A read
    that gives no filament has its hub.log line from get_filament_answer, which
    alone sees what came back (rd-1: this logged "couldn't read filament 9:
    None")."""
    rec, answered = spoolman_api.get_filament_answer(fid)
    if isinstance(rec, dict) and rec.get('id') == fid:
        return rec, None
    if answered and isinstance(rec, dict) and rec.get('id') is None:
        # Spoolman's own "no such filament" ({"message": "No filament with ID …"}).
        return None, (jsonify({"success": False, "error": f"{role} filament #{fid} not found."}), 404)
    return None, (jsonify({
        "success": False,
        "error": f"Couldn't read filament #{fid} from Spoolman, so nothing was merged. Try again in a moment.",
    }), 502)


def _merge_list_refusal(why):
    """Merge Filament's answer for a spool list FCC couldn't read
    (spoolman_api.read_filament_spools's `why`; Group 53.2 and its review, D1 /
    D2): Spoolman's refusal in its words, "try again in a moment" only where
    trying again may help (no answer, a 5xx, an answer it couldn't read); a
    spool of another filament named (Spoolman answers every spool to a query
    parameter it doesn't know, which the merge would all have re-parented)."""
    if why['kind'] == 'foreign':
        return f"{why['words']} Nothing was merged."
    if why['kind'] == 'unread':
        return _MERGE_LIST_UNREAD
    return f"Could not list source spools: {why['words']}" + (_MERGE_RETRY if why['retry'] else " Nothing was merged.")


@app.route('/api/filament/<int:src_fid>/merge_into/<int:dst_fid>', methods=['POST'])
def api_merge_filament(src_fid, dst_fid):
    """Merge `src_fid` into `dst_fid`: re-parent every spool from source to
    target, then delete the now-orphan source filament. Used by the
    "Merge into another filament…" action on the Filament Details modal
    to clean up duplicates that pre-date the tier-1 product-id matcher
    (Group 11.2). Atomic-ish: if any spool re-parent fails, we abort
    before deleting the source so partial state stays recoverable. A spool
    list FCC can't read refuses the merge before anything is written, and so
    does a filament Spoolman has no record of or couldn't send, and a list
    holding another filament's spool (Group 53 review). Every answer is in
    words (refusal_words). hub.log keeps what came back (rd-1): for a
    filament read that gave no filament, get_filament_answer's one WARNING line
    (the status and the body's first 200 characters, or the address asked and
    the exception); for the spool list, an ERROR line with the status and the
    body's first 400 characters, the address asked and requests' words when it
    didn't answer, or the JSON it couldn't use. A refused write's Activity Log line
    keeps Spoolman's refusal as LAST_SPOOLMAN_ERROR holds it (400 characters).
    """
    if src_fid == dst_fid:
        return jsonify({
            "success": False,
            "error": "Source and target filaments must differ.",
        }), 400

    src, refused = _merge_filament(src_fid, "Source")
    if refused:
        return refused
    dst, refused = _merge_filament(dst_fid, "Target")
    if refused:
        return refused

    src_label = f"#{src_fid}" + (f" ({src.get('name')})" if src.get('name') else "")
    dst_label = f"#{dst_fid}" + (f" ({dst.get('name')})" if dst.get('name') else "")
    # The Activity Log is HTML: the names are Spoolman's free text (Group 53 review, D2).
    merge_line = f"Merge {html.escape(src_label, quote=False)} → {html.escape(dst_label, quote=False)}"

    # Include archived — they're owned by the source filament too and have to
    # follow it to the target so we can safely delete the source. By
    # `filament.id`, as stock_report reads it: Spoolman deprecated the
    # `filament_id` alias (Group 53 review, D1).
    # Group 67.2: through the one strict per-filament read Merge's own rules
    # became (spoolman_api.read_filament_spools). Group 53.2: a refused or
    # unreadable list is not "no spools". Read as one, the merge went straight on
    # to delete the source filament, and only Spoolman's refusal to delete a
    # filament that still has spools kept them. hub.log keeps what came back,
    # with the address asked when Spoolman didn't answer (requests' words lack it
    # for a connection Spoolman dropped); the answer says it in words.
    children, why = spoolman_api.read_filament_spools(src_fid, allow_archived=True, log=False)
    if why:
        state.logger.error(f"Merge: failed to enumerate spools for filament {src_fid}: {why['detail']}")
        return jsonify({"success": False, "error": _merge_list_refusal(why)}), 502

    reparented_spool_ids = []
    spool_errors = []
    for s in children:
        sid = s.get('id')
        try:
            spoolman_api.update_spool_or_raise(sid, {"filament_id": dst_fid})
            reparented_spool_ids.append(sid)
        except spoolman_api.SpoolmanRejection as e:
            err = str(e) or "Spoolman rejected the re-parent"
            state.add_log_entry(
                f"❌ {merge_line}: failed to re-parent Spool #{sid}: {html.escape(err, quote=False)}",
                "ERROR", "ff4444",
            )
            spool_errors.append({"spool_id": sid, "error": spoolman_api.refusal_words(err)})

    if spool_errors:
        # Abort — leave source intact so the user can retry / inspect.
        return jsonify({
            "success": False,
            "error": "Some spools could not be re-parented; source filament left in place.",
            "reparented_spool_ids": reparented_spool_ids,
            "spool_errors": spool_errors,
        }), 502

    if not spoolman_api.delete_filament(src_fid):
        err = spoolman_api.LAST_SPOOLMAN_ERROR or "Spoolman rejected the delete"
        state.add_log_entry(
            f"❌ {merge_line}: spools re-parented but source delete failed: {html.escape(err, quote=False)}",
            "ERROR", "ff4444",
        )
        return jsonify({
            "success": False,
            "error": ("Its spools were moved, but this filament couldn't be deleted: "
                      f"{_sentence(spoolman_api.refusal_words(err))}"),
            "reparented_spool_ids": reparented_spool_ids,
        }), 502

    n = len(reparented_spool_ids)
    state.add_log_entry(
        f"🔗 Merged Filament {html.escape(src_label, quote=False)} → {html.escape(dst_label, quote=False)} "
        f"({n} spool{'' if n == 1 else 's'} re-parented; source deleted)",
        "INFO", "00ccff",
    )
    return jsonify({
        "success": True,
        "source_filament_id": src_fid,
        "target_filament_id": dst_fid,
        "reparented_spool_ids": reparented_spool_ids,
    })


# --- Group 66.9: Merge manufacturer ---------------------------------------------
#
# Derek's D1 pick (c), 2026-11-24: a button that moves every filament of one
# manufacturer (Spoolman's vendor) onto another and deletes the emptied one,
# modelled on Merge Filament above. Its one difference matters: Spoolman refuses to
# delete a filament that still has spools, but it DELETES a vendor that still has
# filaments and clears their vendor (0.27.1's API text and model, and a dev probe on
# 2026-11-26). So nothing but FCC's own strict re-list stands between a failed move
# and filaments left with no manufacturer: the merge deletes only after a read shows
# the merged manufacturer holds none.

# One merge at a time (two tabs, or a double press), as the audit's end takes its
# lock: a second one is refused, never queued. A dry run reads only and never takes it.
_VENDOR_MERGE_LOCK = threading.Lock()

# Deletes whose answer was lost (review round 6, R6S1): Spoolman may apply such a DELETE
# up to about a minute after FCC gave up on it (its database waits up to 60 s for a busy
# lock; FCC waits 10 s). While one may still land: no answer says that manufacturer is
# there for sure (`source_kept` / `target_kept`, which make the page forget a merge it
# couldn't account for), a merge INTO it is refused (its filaments would lose their
# manufacturer when the DELETE lands), and a "gone" for it names the merge it belongs to
# (`merged_into`, for a page that doesn't remember the press). {vid: (kept id, when)}.
_LOST_DELETE_TTL_S = 75
_LOST_VENDOR_DELETES = {}


def _note_lost_delete(vid, into):
    _LOST_VENDOR_DELETES[int(vid)] = (int(into), time.monotonic())


def _lost_delete(vid):
    """The kept one's id of a merge whose DELETE of `vid` may still land, else None."""
    try:
        key = int(vid)
    except (TypeError, ValueError):
        return None
    rec = _LOST_VENDOR_DELETES.get(key)
    if rec is None:
        return None
    if time.monotonic() - rec[1] > _LOST_DELETE_TTL_S:
        _LOST_VENDOR_DELETES.pop(key, None)
        return None
    return rec[0]


def _kept_flags(src_vid, dst_vid, target=True):
    """`source_kept` (and with `target`, `target_kept`) for an answer made inside the lock
    after those ends were read: each left out for a manufacturer whose DELETE may still
    land (R6S1)."""
    out = {}
    if _lost_delete(src_vid) is None:
        out["source_kept"] = True
    if target and _lost_delete(dst_vid) is None:
        out["target_kept"] = True
    return out


def _and_words(items):
    """"A", "A and B", "A, B and C" (review round 6, R6S4: a carry of several fields read as a
    run-on list)."""
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]

# What the kept manufacturer takes from the merged one where its own is blank.
_VENDOR_CARRY_FIELDS = ("external_id", "comment", "empty_spool_weight")
_VENDOR_FIELD_WORDS = {"external_id": "External ID", "comment": "notes",
                       "empty_spool_weight": "empty spool weight"}


def _vendor_label(v, vid=None):
    """A manufacturer in words a person reads: "Sunlu #35". Its name is Spoolman's
    free text: escape it before it goes into HTML."""
    v = v if isinstance(v, dict) else {}
    name = " ".join(str(v.get("name") or "").split())
    vid = v.get("id", vid)
    return f"{name} #{vid}" if name else f"Manufacturer #{vid}"


def _ids_words(ids, most=5):
    """#162, "#162 and #164", "#162, #164 and #170", past `most` "… and 3 more"."""
    ids = [f"#{i}" for i in ids]
    if len(ids) > most:
        return ", ".join(ids[:most]) + f" and {len(ids) - most} more"
    if len(ids) <= 1:
        return "".join(ids)
    return ", ".join(ids[:-1]) + " and " + ids[-1]


def _n_filaments(n):
    return f"{n} filament{'' if n == 1 else 's'}"


def _unwire(value):
    """A text extra as a person reads it: Spoolman's '"https://x"' is https://x."""
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except ValueError:
            return value
        return decoded if isinstance(decoded, str) else value
    return value


def _grams_words(value):
    try:
        g = float(value)
    except (TypeError, ValueError):
        return str(value)
    return f"{g:g} g"


def _vendor_field_name(field):
    """A manufacturer field's name in words: External ID, notes, website."""
    if field.startswith("extra."):
        return field[len("extra."):]
    return _VENDOR_FIELD_WORDS.get(field, field)


def _vendor_value_words(field, value):
    """A manufacturer field's value in words: 167 g, “Sunlu”."""
    if field == "empty_spool_weight":
        return _grams_words(value)
    return f"“{' '.join(str(_unwire(value)).split())}”"


def _vendor_field_words(field, value):
    """A carried or kept field in words: External ID “Sunlu”, empty spool weight 167 g."""
    return f"{_vendor_field_name(field)} {_vendor_value_words(field, value)}"


def _vendor_weight(v):
    """A manufacturer's empty spool weight, or None for none: FCC's empty-weight
    cascade reads a weight that isn't above 0 as none."""
    w = (v or {}).get("empty_spool_weight")
    if isinstance(w, bool) or not isinstance(w, (int, float)):
        return None
    return w if w > 0 else None


def _vendor_row(v, count):
    """A manufacturer as the merge window and question draw it."""
    return {
        "id": v.get("id"),
        "name": v.get("name") or "",
        "filaments": int(count or 0),
        "empty_spool_weight": _vendor_weight(v),
        "external_id": v.get("external_id") or "",
        "registered": v.get("registered") or "",
    }


def _plan_filament(f):
    """A filament the merge moves, as the question lists it: a row of the Low stock
    list (Derek's pick at the 66.9 walk, 2026-11-30: one row per filament with its
    colour, not a line of names). `display` is that list's words less the brand,
    which every filament of the list shares (the merged manufacturer's: the title
    names it); `name` and `material` are the record's own, as before."""
    _brand, material, colour = stock_report.filament_names(f)
    hexes, direction = stock_report.filament_colours(f)
    return {"id": f["id"], "name": f.get("name") or "", "material": f.get("material") or "",
            "display": f"{material} - {colour}", "color": hexes, "color_direction": direction,
            "attributes": spoolman_api.filament_attribute_list(f)}


def _keep_order(row):
    """Which manufacturer a merge keeps by default (Derek, 2026-11-24): the one with
    more filaments, then the one with an empty weight, then the older (registered,
    then the lower id). Sorts the one to keep first."""
    rid = row.get("id")
    return (-int(row.get("filaments") or 0),
            0 if row.get("empty_spool_weight") else 1,
            str(row.get("registered") or "~"),
            rid if _int_id(rid) else 0)


def _merge_vendor_end(vid, also=None):
    """One end of a manufacturer merge, read through get_vendor_answer: (the vendor,
    None), or (None, (answer, status)). A read that gives no vendor has its hub.log
    line from get_vendor_answer. `also`: keys every refusal carries (`source_kept`)."""
    also = also or {}
    rec, answered = spoolman_api.get_vendor_answer(vid)
    if spoolman_api.is_vendor_record(rec, vid):
        return rec, None
    if answered and isinstance(rec, dict) and rec.get("id") is None:
        # Spoolman's own "no such vendor" ({"message": "No vendor with ID 35 found."}).
        # Never "so nothing was merged" (review round 1, P1): read after a merge whose
        # answer was lost, it is the merge that finished. A DELETE FCC lost the answer to
        # names that merge (R6S1).
        gone = {"success": False, "gone": vid, "nothing_written": True,
                "msg": f"Manufacturer #{vid} isn't in Spoolman any more: it was merged or deleted already."}
        into = _lost_delete(vid)
        if into is not None:
            gone["merged_into"] = into
        return None, (jsonify(dict(gone, **also)), 404)
    return None, (jsonify(dict({
        "success": False,
        "nothing_written": True,
        "msg": f"Couldn't read manufacturer #{vid} from Spoolman, so nothing was merged. Try again in a moment.",
    }, **also)), 502)


def _vendor_filaments(vid, label):
    """Every filament Spoolman files under manufacturer `vid`, as (filaments, None),
    or (None, (detail for hub.log, the answer's words, the bare reason)) when the
    merge must not go on. Merge Filament's rules (spoolman_api.read_filament_spools): a refusal in
    Spoolman's words, "try again" only for a 5xx; an answer FCC can't read; and an
    entry that isn't one of this manufacturer's filaments, because Spoolman answers
    EVERY filament to a query parameter it doesn't know (on dev, ?vendor.id= is
    honoured and ?nonsense_param= answers all 191). The words are for a read before
    anything was written ("Nothing was merged"); the reason alone is for one after
    (the merge's re-list). The records are raw, as Spoolman sent them."""
    sm_url, _ = config_loader.get_api_urls()
    url = f"{sm_url}/api/v1/filament?vendor.id={vid}"
    lead = f"Couldn't list {label}'s filaments: "
    unread_reason = "Spoolman's answer couldn't be read."
    try:
        r = requests.get(url, timeout=5)
    except Exception as e:
        # Spoolman's words, never requests' (they name its address): hub.log keeps them.
        reason = _sentence(spoolman_api.refusal_words(str(e)))
        return None, (f"no answer from {url}: {e}", lead + reason + _MERGE_RETRY, reason)
    if not r.ok:
        status = r.status_code
        detail = f"HTTP {status}: {(r.text or '')[:400]}"
        reason = _sentence(spoolman_api.refusal_words(detail))
        retry = _MERGE_RETRY if isinstance(status, int) and status >= 500 else " Nothing was merged."
        return None, (detail, lead + reason + retry, reason)
    try:
        listed = r.json()
    except ValueError as e:
        return None, (f"its answer isn't JSON ({e}): HTTP {r.status_code}: {(r.text or '')[:400]}",
                      lead + unread_reason + _MERGE_RETRY, unread_reason)
    if not isinstance(listed, list):
        return None, (f"its answer isn't a list of filaments: {str(listed)[:200]}",
                      lead + unread_reason + _MERGE_RETRY, unread_reason)
    foreign = []
    for f in listed:
        if not (isinstance(f, dict) and _int_id(f.get("id"))):
            return None, (f"its answer holds an entry that isn't a filament record: {str(f)[:200]}",
                          lead + unread_reason + _MERGE_RETRY, unread_reason)
        ven = f.get("vendor")
        owner = ven.get("id") if isinstance(ven, dict) and _int_id(ven.get("id")) else None
        if owner != vid:
            foreign.append((f["id"], owner))
    if foreign:
        (fid, owner), more = foreign[0], len(foreign) - 1
        whose = f"it belongs to manufacturer #{owner}" if owner is not None else "it has no manufacturer"
        others = (f" (and {more} more that aren't its own either)") if more else ""
        reason = f"Spoolman listed filament #{fid} under {label}, but {whose}{others}."
        return None, (
            "its answer holds filaments of other manufacturers: "
            + ", ".join(f"#{x} (manufacturer {o})" for x, o in foreign[:20])
            + (" …" if len(foreign) > 20 else ""),
            reason + " Nothing was merged.", reason)
    return listed, None


def _vendor_value_blank(field, value):
    """A manufacturer field counts as blank for the carry: nothing, blank text, or an
    empty weight that isn't above 0."""
    if value is None:
        return True
    if field == "empty_spool_weight":
        if isinstance(value, bool):
            return True
        try:
            return float(value) <= 0
        except (TypeError, ValueError):
            return True
    if isinstance(value, str):
        return not value.strip()
    return False


def _vendor_values_differ(field, a, b):
    if field == "empty_spool_weight":
        try:
            return abs(float(a) - float(b)) > 1e-9
        except (TypeError, ValueError):
            return True
    return " ".join(str(_unwire(a)).split()) != " ".join(str(_unwire(b)).split())


def _vendor_carry(src, dst):
    """What the kept manufacturer (`dst`) takes from the merged one (`src`): each field
    the kept one has blank and the merged one doesn't (its External ID, notes, empty
    spool weight, and each extra: its website). Never the name. A field both hold,
    differently, stays the kept one's and is named in `kept_own` ({field: {kept,
    other}}), so the question and the log say so. (carry, kept_own); extras stay in
    Spoolman's wire form, which update_vendor keeps.

    The External ID matters (the grounding, 2026-11-26): Spoolman's own import from
    its external database finds a manufacturer by External ID, and its older page
    makes a new one when none has it, which is how Sunlu #35 and Prusament #34 came
    to exist; carried, the kept one is the one found next time."""
    carry, kept_own = {}, {}
    for field in _VENDOR_CARRY_FIELDS:
        sv, dv = src.get(field), dst.get(field)
        if _vendor_value_blank(field, sv):
            continue
        if _vendor_value_blank(field, dv):
            carry[field] = sv
        elif _vendor_values_differ(field, sv, dv):
            kept_own[field] = {"kept": dv, "other": sv}
    sx = src.get("extra") if isinstance(src.get("extra"), dict) else {}
    dx = dst.get("extra") if isinstance(dst.get("extra"), dict) else {}
    extra = {}
    for key in sorted(sx):
        sv, dv = sx.get(key), dx.get(key)
        if spoolman_api._extra_is_blank(sv):
            continue
        if spoolman_api._extra_is_blank(dv):
            extra[key] = sv
        elif _vendor_values_differ(key, sv, dv):
            kept_own[f"extra.{key}"] = {"kept": dv, "other": sv}
    if extra:
        carry["extra"] = extra
    return carry, kept_own


def _carry_landed(rec, carry):
    """Does the kept manufacturer's record (`rec`, raw) hold every value the carry sent?
    Read back after a carry that reported a failure (its PATCH waits 15 s, so a write can
    land and still say it didn't). A field the record holds blank never counts as
    landed, an extra too (review round 2, S7: a website holding the text "None" read
    as landed on a record with none, as str(None) is "None")."""
    for field, sent in carry.items():
        if field == "extra":
            have = rec.get("extra") if isinstance(rec.get("extra"), dict) else {}
            if any(spoolman_api._extra_is_blank(have.get(k)) or _vendor_values_differ(k, v, have.get(k))
                   for k, v in (sent or {}).items()):
                return False
        elif _vendor_value_blank(field, rec.get(field)) or _vendor_values_differ(field, sent, rec.get(field)):
            return False
    return True


def _carry_words(carry):
    """Each carried field in words, extras included."""
    out = [_vendor_field_words(f, v) for f, v in carry.items() if f != "extra"]
    out += [_vendor_field_words(f"extra.{k}", v) for k, v in (carry.get("extra") or {}).items()]
    return out


def _kept_own_words(kept_own, src_label, dst_label):
    """One sentence per field both held, differently: "Sunlu #35's notes “old” isn't
    kept: Sunlu #4 has its own (“new”).". The fields are carried with the field first
    (the question names them as it does the carry)."""
    return [f"{src_label}'s {_vendor_field_words(f, v['other'])} isn't kept: {dst_label} has its own "
            f"({_vendor_value_words(f, v['kept'])})."
            for f, v in kept_own.items()]


def _brand_changes(src, dst):
    """A merge changes what the moved filaments' labels print as Brand when the two
    names aren't the same text (a label prints the name as written)."""
    return " ".join(str(src.get("name") or "").split()) != " ".join(str(dst.get("name") or "").split())


def _own_weight_blank(fil):
    w = (fil or {}).get("spool_weight")
    if isinstance(w, bool) or not isinstance(w, (int, float)):
        return True
    return w <= 0


def _sample_printed(extra):
    """A filament's swatch was printed, read as the filament window's badge reads it."""
    v = extra.get("sample_printed") if isinstance(extra, dict) else None
    return str(v).strip().strip('"').strip().lower() in ("true", "1")


def _vendor_merge_reads(src_vid, dst_vid, target_filaments=False, in_lock=False):
    """Everything a manufacturer merge reads before it writes, shared by the dry run
    and the merge: both ends (strict), the merged one's filaments (strict, each
    checked), the kept one's when `target_filaments` (the plan's counts), and the
    carry. (reads, None) or (None, answer). `in_lock` (the merge): a refusal made after
    the merged one was read says so (`source_kept`): no earlier merge of it was running,
    and it was there, so none can delete it now, unless FCC lost the answer to a DELETE of
    it less than a minute ago (review round 6, R6S1: `_kept_flags` leaves the key out then;
    review round 4, R4P1: the page kept
    such a merge as one it couldn't account for, and called a manufacturer deleted
    another way later "the merge into X finished")."""
    src, refused = _merge_vendor_end(src_vid)
    if refused:
        return None, refused
    kept = _kept_flags(src_vid, dst_vid, target=False) if in_lock else {}
    dst, refused = _merge_vendor_end(dst_vid, kept)
    if refused:
        return None, refused
    # Both ends read inside the lock: the kept one was there with no merge of it running
    # either, so the page forgets an earlier press of it it couldn't account for too
    # (review round 5, R5P4: only the merged one's were forgotten, and a ⇄'d press of the
    # kept one later read as "the merge into X finished").
    kept = _kept_flags(src_vid, dst_vid) if in_lock else kept
    src_label, dst_label = _vendor_label(src), _vendor_label(dst)
    fils, unread = _vendor_filaments(src_vid, src_label)
    if unread:
        detail, words, _reason = unread
        state.logger.error(f"Manufacturer merge: couldn't list vendor {src_vid}'s filaments: {detail}")
        return None, (jsonify(dict({"success": False, "nothing_written": True, "msg": words}, **kept)), 502)
    dst_fils = None
    if target_filaments:
        dst_fils, unread = _vendor_filaments(dst_vid, dst_label)
        if unread:
            detail, words, _reason = unread
            state.logger.error(f"Manufacturer merge: couldn't list vendor {dst_vid}'s filaments: {detail}")
            return None, (jsonify(dict({"success": False, "nothing_written": True, "msg": words}, **kept)), 502)
    carry, kept_own = _vendor_carry(src, dst)
    return {
        "src": src, "dst": dst, "src_label": src_label, "dst_label": dst_label,
        "filaments": fils, "dst_filaments": dst_fils,
        "carry": carry, "kept_own": kept_own, "label_change": _brand_changes(src, dst),
    }, None


def _weight_note(reads):
    """What the merge does to the empty weight FCC reads for a filament with none of
    its own (the cascade: spool, filament, manufacturer), or None for nothing: the
    moved filaments with no weight of their own read the kept manufacturer's from now
    on, and when the kept one takes the merged one's weight, its own filaments with
    none of their own read it too. A Gross weighing subtracts it."""
    src, dst = reads["src"], reads["dst"]
    carried_w = reads["carry"].get("empty_spool_weight")
    from_g = _vendor_weight(src)
    to_g = _vendor_weight(dst) if _vendor_weight(dst) is not None else (
        carried_w if _vendor_weight({"empty_spool_weight": carried_w}) is not None else None)
    moved = [f["id"] for f in reads["filaments"] if _own_weight_blank(f)]
    kept = [f["id"] for f in (reads["dst_filaments"] or []) if _own_weight_blank(f)] if carried_w is not None else []
    moved_changes = bool(moved) and from_g != to_g
    if not moved_changes and not kept:
        return None
    return {"moved_without_own": moved if moved_changes else [], "from_g": from_g, "to_g": to_g,
            "kept_without_own": kept}


def _flag_merged_labels(moved, src_label, dst_label):
    """A merge whose two names differ changes what the moved filaments' labels print
    as Brand (Group 23.3's rule for a filament whose manufacturer was changed: its
    spools' labels go on the 🏷️ Backlog with no question, and a swatch already printed
    is out of date too; Derek's default (a), offered 2026-11-26). So each in-stock spool
    of a moved filament, and each moved filament whose swatch label was printed (its
    label confirmed, or a sample printed), is marked as needing a label; one already
    marked is left alone. `moved` holds the moved filaments' records as the merge
    listed them. It never fails the merge and logs its own outcome: one INFO line
    counting what it marked, one WARNING naming each write refused or the spool list
    it couldn't read. Answers {spools, filaments, errors}."""
    out = {"spools": [], "filaments": [], "errors": []}
    if not moved:
        return out
    moved_ids = {f.get("id") for f in moved}
    failed = []
    spools, why = spoolman_api.read_spool_list()
    if spools is None:
        failed.append(f"the spool list couldn't be read ({why})")
        out["errors"].append({"error": f"FCC couldn't read the spool list: {spoolman_api.refusal_words(why or '')}"})
    else:
        for s in spools:
            if not isinstance(s, dict) or s.get("archived"):
                continue
            if (s.get("filament") or {}).get("id") not in moved_ids:
                continue
            if spoolman_api.label_flag(s.get("extra")) is True:
                continue
            sid = s.get("id")
            if spoolman_api.update_spool(sid, {"extra": {"needs_label_print": True}}):
                out["spools"].append(sid)
            else:
                err = spoolman_api.LAST_SPOOLMAN_ERROR or "Spoolman refused it"
                failed.append(f"spool #{sid} ({err})")
                out["errors"].append({"spool_id": sid, "error": spoolman_api.refusal_words(err)})
    for f in moved:
        extra = f.get("extra") if isinstance(f.get("extra"), dict) else {}
        flag = spoolman_api.label_flag(extra)
        if flag is True or not (flag is False or _sample_printed(extra)):
            continue
        fid = f.get("id")
        if spoolman_api.update_filament(fid, {"extra": {"needs_label_print": True}}):
            out["filaments"].append(fid)
        else:
            err = spoolman_api.LAST_SPOOLMAN_ERROR or "Spoolman refused it"
            failed.append(f"filament #{fid} ({err})")
            out["errors"].append({"filament_id": fid, "error": spoolman_api.refusal_words(err)})
    if out["spools"] or out["filaments"]:
        ns, nf = len(out["spools"]), len(out["filaments"])
        parts = ([f"{ns} spool label{'' if ns == 1 else 's'}"] if ns else []) + \
                ([f"{nf} filament swatch label{'' if nf == 1 else 's'}"] if nf else [])
        state.add_log_entry(
            f"🏷️ {' and '.join(parts)} marked as needing a reprint: their Brand changed from "
            f"{html.escape(src_label, quote=False)} to {html.escape(dst_label, quote=False)} (manufacturer merge)",
            "INFO", "ffaa00")
    if failed:
        # "Confirm": a write that reported a failure may have landed with its answer lost
        # (review round 1, S4); the Backlog shows which labels are marked.
        state.add_log_entry(
            f"⚠️ Manufacturer merge {html.escape(src_label, quote=False)} → {html.escape(dst_label, quote=False)}: "
            f"FCC couldn't confirm that every label whose Brand changed is marked for a reprint: "
            f"{html.escape('; '.join(failed), quote=False)}",
            "WARNING", "ffaa00")
    return out


def _merge_group(kind, members, vid):
    """A set of possible duplicates: its ids, the one kept by default first."""
    ordered = sorted(members, key=_keep_order)
    return {"kind": kind, "ids": [m["id"] for m in ordered], "keep": ordered[0]["id"],
            "mine": any(m["id"] == vid for m in members)}


@app.route('/api/vendors/<int:vid>/merge_options', methods=['GET'])
def api_vendor_merge_options(vid):
    """Group 66.9: what the Merge manufacturers window draws for the manufacturer open
    in the editor (`vid`). Read only: one strict read of the vendors and one of the
    filaments (for their counts). Either one FCC couldn't read answers 502 in words,
    never an empty list, so a Spoolman blip never reads as "no duplicates".
      vendor   `vid`'s row; twins: the other manufacturers sharing its name (the
               editor's note under the name), the one kept by default first;
      groups   every set of possible duplicates in the data, {kind, ids (the one
               kept by default first), keep, mine}: `same_name`, equal once case,
               spaces and punctuation are dropped (spoolman_api.vendor_dup_key), then
               `look_alike` (spoolman_api.vendor_names_look_alike), the ones holding
               `vid` first;
      vendors  every manufacturer, by name, then id.
    A row: {id, name, filaments, empty_spool_weight, external_id, registered}."""
    vendors, why = spoolman_api.read_vendor_list()
    if vendors is None:
        state.logger.warning(f"Merge manufacturer: couldn't read the vendor list: {why}")
        return jsonify({
            "success": False,
            "msg": "Couldn't read the manufacturers from Spoolman, so the list can't be shown. Try again in a moment.",
        }), 502
    fils, why = spoolman_api.read_filament_list()
    counts, bad = {}, None
    if fils is None:
        bad = why or "no answer"
    else:
        for f in fils:
            ven = f.get("vendor") if isinstance(f, dict) else None
            if not (isinstance(f, dict) and _int_id(f.get("id"))) or not (
                    ven is None or (isinstance(ven, dict) and _int_id(ven.get("id")))):
                bad = f"an entry that isn't a filament record: {str(f)[:200]}"
                break
            if isinstance(ven, dict):
                counts[ven["id"]] = counts.get(ven["id"], 0) + 1
    if bad is not None:
        state.logger.warning(f"Merge manufacturer: couldn't count the filaments: {bad}")
        words = (_sentence(spoolman_api.refusal_words(bad)) if fils is None
                 else "Spoolman's answer couldn't be read.")
        return jsonify({
            "success": False,
            "msg": f"Couldn't count the manufacturers' filaments: {words} Try again in a moment.",
        }), 502
    rows = {v["id"]: _vendor_row(v, counts.get(v["id"], 0)) for v in vendors}
    if vid not in rows:
        return jsonify({
            "success": False,
            "gone": vid,
            "msg": f"Manufacturer #{vid} isn't in Spoolman any more (merged or deleted?).",
        }), 404
    by_key = {}
    for row in rows.values():
        key = spoolman_api.vendor_dup_key(row["name"])
        if key:
            by_key.setdefault(key, []).append(row)
    groups = [_merge_group("same_name", members, vid) for members in by_key.values() if len(members) > 1]
    keys = sorted(by_key)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if not spoolman_api.vendor_names_look_alike(a, b):
                continue
            # Only pairs across the two names (review round 1, S7 / P2): a twin of the
            # one kept under its own name is its same_name group's pair already, and was
            # listed twice, once as "similar".
            group = _merge_group("look_alike", by_key[a] + by_key[b], vid)
            keep_key = spoolman_api.vendor_dup_key(rows[group["keep"]]["name"])
            ids = [group["keep"]] + [m for m in group["ids"][1:]
                                     if spoolman_api.vendor_dup_key(rows[m]["name"]) != keep_key]
            if len(ids) > 1:
                group["ids"] = ids
                group["mine"] = vid in ids
                groups.append(group)
    groups.sort(key=lambda g: (not g["mine"], g["kind"] != "same_name",
                               str(rows[g["keep"]]["name"]).lower(), g["keep"]))
    own_key = spoolman_api.vendor_dup_key(rows[vid]["name"])
    twins = sorted((r for r in by_key.get(own_key, []) if r["id"] != vid), key=_keep_order) if own_key else []
    listing = sorted(rows.values(), key=lambda r: (str(r["name"]).lower(), r["id"]))
    return jsonify({"success": True, "vendor": rows[vid], "twins": twins, "groups": groups, "vendors": listing})


@app.route('/api/vendors/<int:src_vid>/merge_into/<int:dst_vid>', methods=['POST'])
def api_merge_vendor(src_vid, dst_vid):
    """Group 66.9: merge manufacturer `src_vid` into `dst_vid`: move every filament of
    the one merged onto the one kept, then delete the one merged.

    `{"dry_run": true}` reads and writes nothing: the plan the question shows, with
    the manufacturer kept by default (`default_keep`: more filaments, then an empty
    weight, then the older); the page asks again with the ids swapped when that isn't
    `dst_vid`. The merge itself must ask for itself, `{"merge": true}`, one at a time
    (a second answers 409); any other request writes nothing and answers 400 (review
    round 1, S5: a dry run sent as a form, which Flask reads as no JSON, merged).

    Every step reads before it writes, so a press after any partial failure carries
    on where the last stopped:
      1. both ends, read strictly (404: not in Spoolman; 502: couldn't read), and the
         merged one's filaments, by ?vendor.id=, every entry checked (_vendor_filaments);
      2. the kept one takes each field it has blank and the merged one doesn't
         (_vendor_carry: External ID, notes, empty spool weight, website), in ONE
         update_vendor_or_raise, before anything moves: a refusal moves nothing, and a
         failure is read back before it is called one (its PATCH waits 15 s);
      3. each filament read once more right before its write (one filed under another
         manufacturer meanwhile is left where it is; one FCC can't read isn't written)
         and moved with update_filament_or_raise({"vendor_id": dst}), one Activity Log
         line each;
      4. a write whose answer was lost (update_filament's 15 s READ timeout; a refusal
         Spoolman answered wrote nothing) read back, and counted when it landed, BEFORE
         the re-list (review round 2, S3);
      5. the merged one listed again, strictly, the last read before the delete: one
         still on it, or one put on it meanwhile, keeps it (502, nothing deleted); a lost
         answer FCC can't place is said as such, never as moved elsewhere;
      6. the merged one deleted, only once it holds no filament; a delete reported
         failed is read back before it is called failed;
      7. when the names differ, the moved filaments' labels are marked for a reprint
         (_flag_merged_labels): what they print as Brand changed. After the delete
         (review round 1, S1: between the re-list and the delete it widened the gap below
         to the whole pass), and on every return that stops before it.
    A filament put on the merged manufacturer between step 5's read and the delete (one
    request) would lose its manufacturer, as Spoolman clears it: a person in Spoolman's
    own page, or in another FCC window that sends a manufacturer it didn't change, could
    do it. Edit Filament and Edit Spool send a filament's manufacturer only when the
    person changed it.

    Every answer is in words under `msg` (the vendor routes' key), Spoolman's through
    refusal_words; the Activity Log lines escape names and Spoolman's text."""
    if src_vid == dst_vid:
        return jsonify({"success": False, "nothing_written": True,
                        "msg": "A manufacturer can't be merged into itself."}), 400
    body = request.get_json(silent=True)
    if not (isinstance(body, dict) and (body.get("dry_run") is True or body.get("merge") is True)):
        return jsonify({
            "success": False,
            "nothing_written": True,
            "msg": ("FCC can't tell whether to merge or only to plan, so nothing was merged "
                    "(send {\"merge\": true} to merge, or {\"dry_run\": true} for the plan, as JSON)."),
        }), 400
    if body.get("dry_run") is True:
        reads, refused = _vendor_merge_reads(src_vid, dst_vid, target_filaments=True)
        if refused:
            return refused
        src_row = _vendor_row(reads["src"], len(reads["filaments"]))
        dst_row = _vendor_row(reads["dst"], len(reads["dst_filaments"]))
        keep = min((src_row, dst_row), key=_keep_order)
        return jsonify({
            "success": True,
            "dry_run": True,
            "default_keep": keep["id"],
            "plan": {
                "source": src_row,
                "target": dst_row,
                "filaments": [_plan_filament(f) for f in reads["filaments"]],
                "carry": reads["carry"],
                "carry_words": _carry_words(reads["carry"]),
                "kept_own": reads["kept_own"],
                "kept_own_words": _kept_own_words(reads["kept_own"], reads["src_label"], reads["dst_label"]),
                "label_change": reads["label_change"],
                "weight_note": _weight_note(reads),
            },
        })

    if not _VENDOR_MERGE_LOCK.acquire(False):
        return jsonify({
            "success": False,
            "busy": True,
            "msg": "Another manufacturer merge is running. Try again once it has finished.",
        }), 409
    try:
        if _lost_delete(dst_vid) is not None:
            return jsonify({
                "success": False,
                "nothing_written": True,
                "msg": (f"FCC asked Spoolman to delete manufacturer #{dst_vid} a moment ago and can't tell yet "
                        "whether it will, so nothing was merged into it: try again in a minute."),
            }), 409
        reads, refused = _vendor_merge_reads(src_vid, dst_vid, in_lock=True)
        if refused:
            return refused
        # The manufacturers the question showed (review round 6, R6S3: Spoolman on SQLite
        # gives a deleted highest id to the next manufacturer made, so a press after one
        # was deleted could merge a newcomer under its number). A page from before sends
        # none: no check.
        expected = body.get("expected")
        if isinstance(expected, dict):
            for end, rec, vid in (("source", reads["src"], src_vid), ("target", reads["dst"], dst_vid)):
                want = expected.get(end)
                if (isinstance(want, dict) and "registered" in want
                        and str(want.get("registered") or "") != str(rec.get("registered") or "")):
                    state.logger.warning(
                        f"Manufacturer merge {src_vid} -> {dst_vid}: #{vid} isn't the manufacturer the question showed "
                        f"(registered {rec.get('registered')!r}, shown {want.get('registered')!r}): nothing merged")
                    return jsonify({
                        "success": False,
                        "nothing_written": True,
                        "changed": vid,
                        "msg": (f"Manufacturer #{vid} isn't the one this question was about any more (another "
                                "manufacturer has its number now), so nothing was merged: check the plan again."),
                    }), 409
        src_label, dst_label = reads["src_label"], reads["dst_label"]
        src_html, dst_html = html.escape(src_label, quote=False), html.escape(dst_label, quote=False)
        listed = reads["filaments"]
        names = {f["id"]: f.get("name") or "" for f in listed}
        vendor_after = reads["dst"]

        def _moved_line(fid):
            state.add_log_entry(
                f"🔗 Filament #{fid} ({html.escape(names.get(fid, ''), quote=False)}) moved from "
                f"{src_html} to {dst_html} (manufacturer merge)",
                "INFO", "00ccff")

        # 2. The carry, before anything moves.
        carried = []
        if reads["carry"]:
            carry_words = _carry_words(reads["carry"])
            fields = _and_words(carry_words)
            fields_html = html.escape(fields, quote=False)
            was = "was" if len(carry_words) == 1 else "were"
            try:
                # Group 67.3: this route reads its own lost answers back, in its own order.
                with spoolman_api.caller_reads_back():
                    out = spoolman_api.update_vendor_or_raise(dst_vid, dict(reads["carry"]))
            except spoolman_api.SpoolmanRejection as e:
                err = str(e) or "Spoolman refused it"
                # Its PATCH waits 15 s for the answer (2 s before Group 67.3), so a write can
                # land and still report a failure (review round 1, S4): read the kept one back
                # before calling it one.
                rec, _answered = spoolman_api.get_vendor_answer(dst_vid)
                if spoolman_api.is_vendor_record(rec, dst_vid) and _carry_landed(rec, reads["carry"]):
                    state.logger.warning(
                        f"Manufacturer merge: copying onto vendor {dst_vid} reported a failure ({err}), but it landed")
                    out = rec
                elif not spoolman_api.write_may_have_landed(err):
                    # Refused by Spoolman, FCC's own refusal before sending, or never sent: it
                    # wrote nothing, whatever the read-back says (review round 6, R6S2: a
                    # read-back that failed turned it into "couldn't tell").
                    state.add_log_entry(
                        f"❌ Manufacturer merge {src_html} → {dst_html}: couldn't copy {fields_html} onto "
                        f"{dst_html}: {html.escape(err, quote=False)}",
                        "ERROR", "ff4444")
                    refusal = dict({
                        "success": False,
                        "msg": (f"Couldn't copy {src_label}'s {fields} onto {dst_label}: "
                                f"{_sentence(spoolman_api.refusal_words(err))} Nothing was moved; try again in a moment."),
                    }, **_kept_flags(src_vid, dst_vid))
                    if spoolman_api.is_vendor_record(rec, dst_vid):
                        refusal["vendor"] = rec
                    return jsonify(refusal), 502
                else:
                    # No answer FCC could read back, or a lost answer whose read-back doesn't show
                    # the carry yet: its PATCH may still be waiting in Spoolman (review round 5,
                    # R5S2: logged "couldn't copy", and the record from before it given to every
                    # window as current). No record goes out (`carry_unsure`: the page holds an
                    # editor on the kept one instead of reading it).
                    said = spoolman_api.refusal_words(err)
                    if spoolman_api.is_vendor_record(rec, dst_vid):
                        said = said.rstrip(". ") + ", and it may still land."
                    state.add_log_entry(
                        f"⚠️ Manufacturer merge {src_html} → {dst_html}: FCC couldn't tell whether {fields_html} "
                        f"{was} copied onto {dst_html}: {html.escape(err, quote=False)}",
                        "WARNING", "ffaa00")
                    return jsonify(dict({
                        "success": False,
                        "carry_unsure": True,
                        "msg": (f"FCC couldn't tell whether {src_label}'s {fields} {was} copied onto {dst_label}: "
                                f"{_sentence(said)} Nothing was moved; try again in a moment."),
                    }, **_kept_flags(src_vid, dst_vid))), 502
            if isinstance(out, dict):
                vendor_after = out
            carried = sorted(f for f in reads["carry"] if f != "extra") + \
                sorted(f"extra.{k}" for k in (reads["carry"].get("extra") or {}))
            state.add_log_entry(
                f"🔗 {dst_html} took {src_html}'s {fields_html} (manufacturer merge; its own {was} blank)",
                "INFO", "00ccff")

        # 3. Move each filament, after one last look at it (review round 1, S6: the list
        # was read before the loop, and a filament filed elsewhere meanwhile was moved
        # onto the kept one anyway). Spoolman has no compare-and-set: a look one request
        # before the write is the closest FCC gets.
        moved, left_meanwhile, unknown = [], [], []
        # A filament FCC tried and couldn't move, by why: never written (its last look
        # couldn't be read), refused (a refusal Spoolman answered, or one that never left
        # FCC: nothing was written), or lost (its answer never came: it may have landed).
        unwritten, refused, lost = {}, {}, {}
        for f in listed:
            fid = f["id"]
            rec, answered = spoolman_api.get_filament_answer(fid)
            if isinstance(rec, dict) and rec.get("id") == fid:
                ven = rec.get("vendor")
                if not (isinstance(ven, dict) and ven.get("id") == src_vid):
                    left_meanwhile.append(fid)
                    continue
            elif answered and isinstance(rec, dict) and rec.get("id") is None:
                left_meanwhile.append(fid)            # deleted meanwhile
                continue
            else:
                # Unread: nothing is written; the re-list says whether it is still there.
                unwritten[fid] = "FCC couldn't read it from Spoolman just before moving it"
                continue
            try:
                with spoolman_api.caller_reads_back():   # Group 67.3: read back below, in order
                    spoolman_api.update_filament_or_raise(fid, {"vendor_id": dst_vid})
            except spoolman_api.SpoolmanRejection as e:
                err = str(e) or "Spoolman refused it"
                (lost if spoolman_api.write_may_have_landed(err) else refused)[fid] = err
                continue
            moved.append(fid)
            _moved_line(fid)

        # 4. A move whose answer was lost (update_filament waits 15 s for it, so a write can
        # land and still report a failure) is read back now, BEFORE the re-list (review
        # round 2, S3: read back after it, each read widened the gap before the delete
        # that nothing guards): one on the kept one landed; one elsewhere, or deleted,
        # left meanwhile; one still on the merged one, or one FCC can't read back, is
        # decided by the re-list (review round 2, S2: decided before it, a landed move is
        # marked for its labels even when the re-list can't be read, and no later press
        # lists a filament that moved). A refusal FCC knows wrote nothing isn't read back.
        pending = {}
        for fid, err in sorted(lost.items()):
            rec, answered = spoolman_api.get_filament_answer(fid)
            if isinstance(rec, dict) and rec.get("id") == fid:
                ven = rec.get("vendor")
                owner = ven.get("id") if isinstance(ven, dict) else None
                if owner == dst_vid:
                    state.logger.warning(
                        f"Manufacturer merge: moving filament {fid} to vendor {dst_vid} reported a failure ({err}), "
                        f"but it landed")
                    moved.append(fid)
                    _moved_line(fid)
                elif owner == src_vid:
                    pending[fid] = err
                else:
                    left_meanwhile.append(fid)
            elif answered and isinstance(rec, dict) and rec.get("id") is None:
                left_meanwhile.append(fid)            # deleted meanwhile
            else:
                pending[fid] = err

        # Labels whose Brand changed, marked once, after the delete when it happens
        # (review round 1, S1) and on every return that stops before it (S2). Never one
        # the re-list finds on the merged one (its Brand hasn't changed), except a lost
        # answer that may land yet (`late`, marked in case: review round 3).
        labels = {"flagged": None, "skip": set(), "also": set()}

        def mark_labels():
            ids = (set(moved) | set(unknown) | labels["also"]) - labels["skip"]
            if reads["label_change"] and ids and labels["flagged"] is None:
                try:
                    labels["flagged"] = _flag_merged_labels(
                        [f for f in listed if f["id"] in ids], src_label, dst_label)
                except Exception as e:     # never undoes a merge that landed
                    state.logger.error(f"Manufacturer merge: marking the labels failed: {e}")
                    labels["flagged"] = {"spools": [], "filaments": [], "errors": [{"error": "FCC couldn't mark them"}]}
            return labels["flagged"]

        def meanwhile_words(ids):
            return (f" {_ids_words(ids)} left {src_label} meanwhile, so FCC didn't move "
                    f"{'it' if len(ids) == 1 else 'them'}." if ids else "")

        def lost_words(ids):
            """'the answer to its move was lost' (review round 3, R3S6: "their move's
            answer was lost" of several)."""
            return "the answer to its move was lost" if len(ids) == 1 else "the answers to their moves were lost"

        def unknown_words(ids):
            return (f" FCC couldn't tell where {_ids_words(ids)} went: {lost_words(ids)}, and "
                    f"{'it is' if len(ids) == 1 else 'they are'} no longer on {src_label}." if ids else "")

        def lead(tail, none):
            """The moves in words, then what went wrong: "Moved 3 of 4 filaments onto
            Sunlu #4, but …", or `none` for a manufacturer that held none (review round 2,
            S4: "All of Prusament #34's filaments are on Prusament #9 now" of one that held
            none, and of one whose filament went elsewhere)."""
            if listed:
                return f"Moved {len(moved)} of {_n_filaments(len(listed))} onto {dst_label}, but {tail}"
            return none

        # 5. List the merged one again, strictly: the delete's guard, and the last read
        # before it, so the gap the docstring names stays one request.
        left, unread = _vendor_filaments(src_vid, src_label)
        if unread:
            detail, _words, reason = unread
            state.logger.error(f"Manufacturer merge: couldn't list vendor {src_vid}'s filaments again: {detail}")
            # A lost answer read back on the merged one, or not read back at all, may have
            # landed: its labels are marked all the same (S2), as an `unknown` is.
            unknown = sorted(pending)
            gone_by = sorted(set(left_meanwhile))
            notes = []
            if unwritten:
                notes.append(f"FCC didn't move {_ids_words(sorted(unwritten))}: it couldn't read "
                             f"{'it' if len(unwritten) == 1 else 'them'} from Spoolman first.")
            if refused:
                notes.append("Couldn't move " + "; ".join(f"#{k} ({v})" for k, v in sorted(refused.items())) + ".")
            if unknown:
                notes.append(f"FCC couldn't tell whether {_ids_words(unknown)} moved: {lost_words(unknown)}.")
            said = lead(f"couldn't check that {src_label} holds none now, so it was kept",
                        f"Couldn't check that {src_label} still holds no filaments, so it was kept")
            state.add_log_entry(
                f"⚠️ Manufacturer merge {src_html} → {dst_html}: "
                + html.escape(f"{said}." + "".join(" " + n for n in notes) + meanwhile_words(gone_by), quote=False),
                "WARNING", "ffaa00")
            return jsonify(dict({
                "success": False,
                "moved_filament_ids": moved,
                "left_meanwhile": gone_by,
                "unknown": unknown,
                "labels_flagged": mark_labels(),
                "vendor": vendor_after,
                "msg": f"{said}: {reason}{meanwhile_words(gone_by)} Press Merge again to finish.",
            }, **_kept_flags(src_vid, dst_vid))), 502
        left_ids = {f["id"] for f in left}
        # A lost answer the read-back found on the merged one, which the re-list lists
        # still, may yet land (Spoolman waits up to 60 s on its database while reads go
        # on): its labels are marked in case, as when the re-list can't be read (review
        # round 3, R3S2: a press after it lands lists it nowhere, so nothing marked them).
        late = set(pending) & left_ids
        labels["skip"] = left_ids - late
        labels["also"] = late
        tried = dict(unwritten)
        tried.update(refused)
        tried.update(pending)
        filament_errors = []
        for fid, err in sorted(tried.items()):
            if fid in late:
                # Its answer was lost and it is on the merged one still: it may move yet
                # (review round 4, R4S1: logged "couldn't move", and the label line beside
                # it claimed a Brand change no line explained).
                state.add_log_entry(
                    f"⚠️ Manufacturer merge {src_html} → {dst_html}: "
                    + html.escape(f"FCC couldn't tell whether #{fid} moved: the answer to its move was lost, and "
                                  f"{src_label} still holds it now, so it may move yet.", quote=False),
                    "WARNING", "ffaa00")
                filament_errors.append({"filament_id": fid, "error": spoolman_api.refusal_words(err)})
            elif fid in left_ids:
                state.add_log_entry(
                    f"❌ Manufacturer merge {src_html} → {dst_html}: couldn't move Filament #{fid}: "
                    f"{html.escape(err, quote=False)}",
                    "ERROR", "ff4444")
                filament_errors.append({"filament_id": fid, "error": spoolman_api.refusal_words(err)})
            elif fid in pending:
                unknown.append(fid)          # its answer was lost, and it is off the merged one now
            else:
                left_meanwhile.append(fid)   # nothing FCC wrote landed: it left meanwhile
        still = sorted(left_ids)
        # The re-list decides (review round 2, S6: a filament put back meanwhile read as
        # both "still holds #162" and "#162 left … meanwhile").
        left_meanwhile = sorted(set(left_meanwhile) - left_ids)
        mw_words, unk_words = meanwhile_words(left_meanwhile), unknown_words(unknown)
        if unknown:
            state.add_log_entry(
                f"⚠️ Manufacturer merge {src_html} → {dst_html}:{html.escape(unk_words, quote=False)}",
                "WARNING", "ffaa00")
        if still:
            refused_words = "".join(f" #{e['filament_id']}: {_sentence(e['error'])}" for e in filament_errors
                                    if e["filament_id"] not in late)
            # One FCC moved that is back on the merged one counts as still there, never
            # also as moved (review round 3, R3S5: "Moved 4 of 4" beside "still holds #160").
            put_back = sorted(set(moved) & left_ids)
            moved_now = [fid for fid in moved if fid not in left_ids]
            back_words = (f" {_ids_words(put_back)} {'was' if len(put_back) == 1 else 'were'} put back on "
                          f"{src_label} meanwhile." if put_back else "")
            # Its labels speak through their own lines (round 2's rule for the unread
            # line; review round 4, R4S1: "its labels are marked" of none marked).
            late_words = (f" {_ids_words(sorted(late))} may move yet ({lost_words(late)})." if late else "")
            state.add_log_entry(
                f"⚠️ Manufacturer merge {src_html} → {dst_html}: "
                + html.escape(f"{src_label} still holds {_ids_words(still)}, so it was kept.{back_words}{late_words}"
                              f"{mw_words}", quote=False),
                "WARNING", "ffaa00")
            moves = f"Moved {len(moved_now)} of {_n_filaments(len(listed))} onto {dst_label}. " if listed else ""
            return jsonify(dict({
                "success": False,
                "moved_filament_ids": moved_now,
                "filament_errors": filament_errors,
                "still_on_source": still,
                "left_meanwhile": left_meanwhile,
                "unknown": unknown,
                "labels_flagged": mark_labels(),
                "vendor": vendor_after,
                "msg": (f"{moves}{src_label} still holds {_ids_words(still)}, so it was kept.{back_words}{refused_words}"
                        f"{late_words}{mw_words}{unk_words} Press Merge again to finish."),
            }, **_kept_flags(src_vid, dst_vid))), 502

        # 6. Delete the merged one, now that it holds no filament.
        if not spoolman_api.delete_vendor(src_vid):
            err = spoolman_api.LAST_SPOOLMAN_ERROR or "Spoolman refused it"
            why = _sentence(spoolman_api.refusal_words(err))
            rec, answered = spoolman_api.get_vendor_answer(src_vid)
            # Spoolman's 404 to the DELETE itself: it is gone, whatever the read-back says
            # (review round 6, R6S2).
            delete_404 = str(err).startswith("HTTP 404")
            if delete_404 or (answered and isinstance(rec, dict) and rec.get("id") is None):
                state.logger.warning(
                    f"Manufacturer merge: deleting vendor {src_vid} reported a failure ({err}), but it is gone")
            elif not spoolman_api.write_may_have_landed(err):
                # Only a refusal Spoolman answered (or one never sent) leaves it for sure,
                # whatever the read-back says (review round 6, R6S2): a lost answer's DELETE
                # may still be waiting in Spoolman's database while reads go on (review round
                # 5, R5S1 / R5P5: answered source_kept, the page forgot the press, and when
                # the delete landed no window heard the merge).
                said = lead(f"{src_label} couldn't be deleted", f"{src_label} held no filaments, but couldn't be deleted")
                state.add_log_entry(
                    f"❌ Manufacturer merge {src_html} → {dst_html}: "
                    + html.escape(f"{said}: {_sentence(err)}{mw_words}", quote=False),
                    "ERROR", "ff4444")
                return jsonify(dict({
                    "success": False,
                    "moved_filament_ids": moved,
                    "left_meanwhile": left_meanwhile,
                    "unknown": unknown,
                    "labels_flagged": mark_labels(),
                    "vendor": vendor_after,
                    "msg": f"{said}: {why}{mw_words}{unk_words} Press Merge again to finish.",
                }, **_kept_flags(src_vid, dst_vid))), 502
            else:
                # Its DELETE may still land (R6S1): remembered for about a minute.
                _note_lost_delete(src_vid, dst_vid)
                said = lead(f"FCC couldn't tell whether {src_label} was deleted",
                            f"{src_label} held no filaments, but FCC couldn't tell whether it was deleted")
                state.add_log_entry(
                    f"⚠️ Manufacturer merge {src_html} → {dst_html}: "
                    + html.escape(f"{said}: {_sentence(err)}{mw_words}", quote=False),
                    "WARNING", "ffaa00")
                return jsonify(dict({
                    "success": False,
                    "may_have_deleted": True,
                    "moved_filament_ids": moved,
                    "left_meanwhile": left_meanwhile,
                    "unknown": unknown,
                    "labels_flagged": mark_labels(),
                    "vendor": vendor_after,
                    "msg": (f"{said}: {why}{mw_words}{unk_words} Press Merge again: it finishes the merge, "
                            f"or says {src_label} is gone."),
                }, **_kept_flags(src_vid, dst_vid))), 502

        # 7. The labels, now that the merged one is gone.
        labels_flagged = mark_labels()
        n = len(moved)
        # "it held no filaments" only when it held none: one it held whose move FCC
        # couldn't confirm, or that left meanwhile, is said below.
        moved_part = f"{_n_filaments(n)} moved" if (n or listed) else "it held no filaments"
        words = f"Merged {src_label} into {dst_label}: {moved_part}, {src_label} deleted."
        if reads["kept_own"]:
            words += " " + " ".join(_kept_own_words(reads["kept_own"], src_label, dst_label))
        words += mw_words + unk_words
        state.add_log_entry(f"🔗 {html.escape(words, quote=False)}", "INFO", "00ccff")
        return jsonify({
            "success": True,
            "source_vendor_id": src_vid,
            "target_vendor_id": dst_vid,
            "vendor": vendor_after,
            "moved_filament_ids": moved,
            "left_meanwhile": left_meanwhile,
            "unknown": unknown,
            "carried": carried,
            "kept_own": reads["kept_own"],
            "label_change": reads["label_change"],
            "labels_flagged": labels_flagged,
            "msg": words,
        })
    finally:
        _VENDOR_MERGE_LOCK.release()


@app.route('/api/undo', methods=['POST'])
def api_undo():
    """Group 41.4 — Undo Last Move always asks first (Derek, 2026-10-13).

    No `confirm` in the body: answer the question naming the move it would
    reverse, plus the record's number, and write nothing. A printing head the
    undo would change is called out (D6), and its Yes carries the heads it saw
    as `confirmed_toolheads`. The Yes must quote `undo_id`; a different record
    on top (another move landed meanwhile; the stack is shared by every tab) is
    refused. Refused outright while a bulk move is armed or an audit runs
    (Claude's call 9, and the Group 41 review for the audit: either panel would
    hide the prompt, and the scans it then swallowed were lost)."""
    data = request.get_json(silent=True)
    if data is None:
        # A page loaded before Group 41.4 POSTs no body and ignores the answer,
        # so the question would make Undo do nothing, silently. Its next log
        # refresh shows this line (Group 41 review).
        msg = ("Undo Last Move was pressed in a page that is out of date, so nothing was undone. "
               "Reload the page (Ctrl+F5) and press it again.")
        state.add_log_entry(f"⚠️ {msg}", "WARNING", "ffaa00")
        return jsonify({"success": False, "stale_page": True, "msg": msg})
    if not isinstance(data, dict):
        data = {}
    if (state.BULK_MOVE_SESSION or {}).get('active'):
        msg = "Undo Last Move is off while a bulk move is armed. Commit or cancel the bulk move first."
        state.add_log_entry(f"⚠️ {msg}", "WARNING", "ffaa00")
        return jsonify({"success": False, "msg": msg})
    if (state.AUDIT_SESSION or {}).get('active'):
        msg = "Undo Last Move is off while an audit is running. Finish or cancel the audit first."
        state.add_log_entry(f"⚠️ {msg}", "WARNING", "ffaa00")
        return jsonify({"success": False, "msg": msg})
    if data.get('confirm') and data.get('undo_id') in (None, ''):
        msg = "That Yes didn't say which move it answers, so nothing was undone. Press Undo Last Move again."
        state.add_log_entry(f"⚠️ Undo refused: {msg}", "WARNING", "ffaa00")
        return jsonify({"success": False, "stale": True, "msg": msg})
    rec = logic.peek_undo()
    if rec is None:
        return jsonify(logic.perform_undo())
    if not data.get('confirm'):
        return jsonify(logic.undo_confirm_answer(rec))
    if str(data.get('undo_id')) != str(rec.get('id')):
        return jsonify(logic.perform_undo(expected_id=data.get('undo_id')))
    # A head that started printing after the question still asks; a spool that
    # can't be read now refuses (an answer with no requires_confirm).
    ask = logic.undo_confirm_answer(rec, confirmed_heads=logic.confirmed_heads(data))
    if ask.get("active_prints") or not ask.get("requires_confirm"):
        return jsonify(ask)
    # Group 69's check of the review fixes (U3): the Yes writes only what its question
    # offered. A spool the question left alone (archived after the move) that would go
    # back now (weighed back meanwhile) is asked about again, nothing written. A page
    # from before sends no `restore`: no check.
    offered = data.get('restore')
    if isinstance(offered, list):
        more = [sid for sid in ask.get("restore") or [] if sid not in {str(x) for x in offered}]
        if more:
            state.add_log_entry(f"ℹ️ Undo asked again: {', '.join('#' + str(s) for s in more)} would go back "
                                f"too, which its question didn't offer.", "INFO", "00ccff")
            return jsonify(ask)
    return jsonify(logic.perform_undo(expected_id=rec.get('id')))

@app.route('/api/get_contents', methods=['GET'])
def api_get_contents_route():
    # Group 52.1c: `ids` (repeatable: ?ids=A&ids=B) reads several locations from
    # ONE spool-list read, for the Quick-Swap grid's feeding boxes.
    if 'ids' in request.args:
        return jsonify(contents_batch(request.args.getlist('ids')))
    loc = request.args.get('id', '').strip().upper()
    # Group 41.9: a blank id is no location, not "every spool with no location"
    # (the matcher reads '' that way). Every caller expects a list.
    if not loc:
        return jsonify([])
    # strict=1 (the delete prompt, Group 41 review): a Spoolman blip is an error,
    # not an empty list that reads as "It holds no spools."
    if request.args.get('strict', '').strip().lower() in ('1', 'true', 'yes'):
        try:
            return jsonify(spoolman_api.get_spools_at_location_detailed_strict(loc))
        except Exception as e:
            return jsonify({"error": f"Couldn't read {loc} from Spoolman ({e})."}), 502
    return jsonify(spoolman_api.get_spools_at_location_detailed(loc))


def contents_batch(ids, spools=None):
    """What /api/get_contents?ids=… answers (Group 52.1c): every location's
    contents from ONE spool-list read, each list byte-identical to
    /api/get_contents?id=<that id> (both match through
    spoolman_api._build_location_match).

      {"read_ok": True, "read_error": None, "contents": {"<id as sent>": [...]}}
      {"read_ok": False, "read_error": "...", "contents": {}}   (200, like the
          slot picker's read_ok: false)

    The read is strict for every id at once: a Spoolman blip never answers an
    empty box, so a single-slot box (whose Unbind used to trust an empty read)
    stays strict inside the batch. Blank ids are skipped. `spools` is a
    spoolman_api.SpoolListRead to share; None reads here."""
    wanted = []
    for raw in ids or []:
        lid = str(raw or '').strip()
        if lid and lid not in wanted:
            wanted.append(lid)
    reader = spools if spools is not None else spoolman_api.SpoolListRead()
    listed = reader.get() if wanted else []
    if listed is None:
        state.logger.warning(f"get_contents ids={wanted}: {reader.error}")
        return {"read_ok": False, "read_error": f"couldn't read Spoolman ({reader.error})", "contents": {}}
    buckets = spoolman_api.bucket_spools_by_location(wanted, spools=listed)
    return {"read_ok": True, "read_error": None,
            "contents": {lid: buckets.get(lid.upper(), []) for lid in wanted}}


@app.route('/api/unknown/archive', methods=['POST'])
def api_unknown_archive():
    """Group 69.1: write off lost spools from the Unknown list as used up (the window's
    📦 Archive; Derek, 2026-12-09: "Set them to 0g"). Body {ids: [spool ids]}, the
    spools the window showed ticked. Refused before anything is read with no ids (400),
    and while a bulk move is armed or an audit runs (/api/undo's words): either one is
    working on places this would change under it. The work, and every check of each
    spool right before its write, is logic.archive_lost_spools."""
    data = request.get_json(silent=True)
    ids = data.get('ids') if isinstance(data, dict) else None
    if not isinstance(ids, list) or not ids:
        return jsonify({"success": False, "msg": logic.UNKNOWN_ARCHIVE_NONE_MSG}), 400
    if (state.BULK_MOVE_SESSION or {}).get('active'):
        msg = "Archiving lost spools is off while a bulk move is armed. Commit or cancel the bulk move first."
        state.add_log_entry(f"⚠️ {msg}", "WARNING", "ffaa00")
        return jsonify({"success": False, "msg": msg})
    if (state.AUDIT_SESSION or {}).get('active'):
        msg = "Archiving lost spools is off while an audit is running. Finish or cancel the audit first."
        state.add_log_entry(f"⚠️ {msg}", "WARNING", "ffaa00")
        return jsonify({"success": False, "msg": msg})
    return jsonify(logic.archive_lost_spools(ids))


@app.route('/api/loose_spools', methods=['GET'])
def api_loose_spools():
    """Every loose spool, for the Loose spools list (Group 58.4). Read-only: one
    spool-list read, no write, opened on demand, never on the heartbeat.

    A spool is loose when its own `location` is exactly a place
    locations_db.loose_place_ids names, or a place with no locations.json row (FCC
    can't say what that is, so it is shown rather than hidden). Exact, never through
    spoolman_api's matcher, whose prefix match would pull a room's rows in, and
    whose trail match would count a spool that runs on a head. Unassigned and
    UNKNOWN are lists of their own and stay out, and so does a head with no row of
    its own (Settings can make one): a loaded spool is as exact as a spool gets.

      {"read_ok": True, "read_error": None, "count": 54,
       "places": [{"id", "name", "type", "listed", "spools": [{"id", "display", "color",
                                                      "color_direction", "remaining_weight"}]}]}
      {"read_ok": False, "read_error": "...", "count": 0, "places": []}   (200, like
          /api/get_contents?ids=, so a blip is never an empty list; "unread": "places" when it
          is FCC's own list of places that couldn't be read)

    `type` is the row's Type, '' for one that has none, or a place with no row (`listed`
    False). Places and their spools
    come sorted by id."""
    failed = {"read_ok": False, "count": 0, "places": []}
    try:
        rows = locations_db.load_locations_list()
    except locations_db.LocationsCorruptError as e:
        state.logger.warning(f"loose_spools: {e}")
        return jsonify({**failed, "unread": "places", "read_error": f"FCC couldn't read its list of places ({e})"})
    spools, why = spoolman_api.read_spool_list()
    if spools is None:
        state.logger.warning(f"loose_spools: {why}")
        return jsonify({**failed, "read_error": f"couldn't read Spoolman ({why})"})

    by_id = {}
    for row in rows:
        lid = str(row.get('LocationID', '')).strip().upper() if isinstance(row, dict) else ''
        if lid:
            by_id.setdefault(lid, row)
    heads = locations_db.get_active_printer_map(rows)
    loose = locations_db.loose_place_ids(rows, heads)

    places = {}
    count = 0
    for s in spools:
        if not isinstance(s, dict) or s.get('archived'):
            continue
        loc = str(s.get('location') or '').strip()
        lid = loc.upper()
        if not lid or lid in ('UNASSIGNED', 'UNKNOWN') or lid in heads:
            continue
        row = by_id.get(lid)
        if row is not None and lid not in loose:
            continue
        place = places.get(lid)
        if place is None:
            place_id = str(row.get('LocationID')).strip() if row is not None else loc
            place = places[lid] = {
                "id": place_id,
                "name": str(row.get('Name') or place_id) if row is not None else loc,
                "type": str(row.get('Type') or '').strip() if row is not None else '',
                "listed": row is not None,
                "spools": [],
            }
        info = spoolman_api.format_spool_display(s)
        place["spools"].append({
            "id": s.get('id'),
            "display": info.get('text'),
            "color": info.get('color'),
            "color_direction": info.get('color_direction', 'longitudinal'),
            "remaining_weight": s.get('remaining_weight'),
        })
        count += 1
    ordered = [places[k] for k in sorted(places)]
    for place in ordered:
        place["spools"].sort(key=lambda sp: str(sp.get('id')).zfill(12))
    return jsonify({"read_ok": True, "read_error": None, "count": count, "places": ordered})


def _details_id(raw):
    """A details route's `id`, as a number, or None (Group 67.1: a raw id never goes
    into words, and Spoolman's 422 for one that isn't a number is no "couldn't read")."""
    try:
        n = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _details_answer(kind, raw):
    """The record, or {error: <words>} with 404 (Spoolman has no such record, or the
    id isn't a number) or 502 (a read that reached no record). The pages test `d.id`,
    so they read the error answer as no record, and show `error` (Group 67.1)."""
    rid = _details_id(raw)
    if rid is None:
        return None, (jsonify({"error": f"There is no {kind} with that number in Spoolman."}), 404)
    spoolman_api.forget_read_outcomes()
    read = spoolman_api.get_spool if kind == 'spool' else spoolman_api.get_filament
    rec = read(rid)
    if isinstance(rec, dict):
        return rec, None
    if spoolman_api.couldnt_read(kind, rid):
        return None, (jsonify({"error": f"Couldn't read {kind} #{rid} from Spoolman. Try again in a moment."}), 502)
    return None, (jsonify({"error": f"There is no {kind} #{rid} in Spoolman."}), 404)


@app.route('/api/spool_details', methods=['GET'])
def api_spool_details():
    sid = request.args.get('id')
    if not sid: return jsonify({})
    rec, refusal = _details_answer('spool', sid)
    if refusal:
        return refusal
    # Group 58, section 8: the spool window says which audit lost it.
    lost = spoolman_api.audit_lost_from(rec.get('location'), rec.get('extra'))
    if lost:
        rec['lost_from'] = lost
    return jsonify(rec)

@app.route('/api/filament_details', methods=['GET'])
def api_filament_details():
    fid = request.args.get('id')
    if not fid: return jsonify({})
    rec, refusal = _details_answer('filament', fid)
    return refusal or jsonify(rec)

