"""State/persistence routes + dashboard pulse + audit watchdog (L316 step 11).

Moved verbatim from app.py: /api/audit_session, the persistence routes
(/api/state/buffer, /api/state/queue, /api/spools/refresh, /api/log_event),
_check_audit_idle_timeout + /api/logs (the watchdog trio moves together —
audit_session and the logs heartbeat both drive the idle check), the pulse
section helpers (_pulse_section_logs keeps its api_get_logs_route()
call-through — the watchdog side effect is load-bearing), and the L206
/api/dashboard_pulse aggregator + _pulse_section_printer_status.

Wiring notes:
- _pulse_section_locations calls routes_locations.build_locations_response()
  (module-qualified), the body of /api/locations, handing it the tick's
  shared spool list (Group 52.1a).
- _pulse_section_label_backlog counts through routes_print_queue.backlog_count.
- _pulse_section_low_stock counts through stock_report.glance (Group 57.2),
  from the same spool list and the same filament list as label_backlog.
- state.GLOBAL_BUFFER / GLOBAL_QUEUE are read AND whole-replaced as
  attributes of the state module (never from-imported).
- No dependency on print_monitor (verified by scan) — the pulse
  printer-status section probes printers via prusalink_api directly.

Python 3.9 runtime (the container image) — keep syntax 3.9-safe.
"""
from flask import request, jsonify  # type: ignore
import requests  # type: ignore
import time

import state  # type: ignore
import config_loader  # type: ignore
import locations_db  # type: ignore
import spoolman_api  # type: ignore
import logic  # type: ignore
import prusalink_api  # type: ignore

import routes_locations  # type: ignore
import routes_print_queue  # type: ignore
import stock_report  # type: ignore
import label_sets  # type: ignore
import print_queue_store  # type: ignore
import label_jobs  # type: ignore

from app_core import app

@app.route('/api/audit_session', methods=['GET'])
def api_audit_session():
    """L154 / 18.2 Part B — current audit session snapshot for the visual
    audit panel. Returns the location being audited plus its expected, Extra
    (`rogue`) and loaded-from-here (`trail`) spools, each row with the spool's
    display label, color, remaining weight, slot and where FCC has it (`where`),
    so the frontend can render a grid of tiles without per-id lookups. An Extra
    an earlier audit lost also carries `lost_from`, and its `where` says so.

    Group 58: the rows are the ones the session stored at each scan, so a 2 s
    poll reads no Spoolman and a blip can't blank a tile. Only a row with no
    stored data is read (`_enrich`). `note` is the start note: what this audit
    doesn't check.

    Group 58.2: each row says `label_status` (True, False or None), `label_read`
    (it was found by a real read of its label), `old_label` (Group 69.6b: by a
    scanner's read of its old label, a link to the old sheet) and `flagged_here` (it was marked
    as needing a label in this audit, so it can be undone). `last_found` is the
    row of the spool "Needs a label" acts on, or None.

    Cheap when no audit is active: {active: False, audit_end}, with no read.
    `audit_end` is the heartbeat's: this poll sees an end first, and the page
    says why from it (_syncAuditSignal).

    Runs the idle-timeout watchdog first so even a direct poll heals a
    stale session — the dashboard's heartbeat hits /api/logs every 5s,
    but in case anything skips that path the same check here closes
    the loop."""
    _check_audit_idle_timeout()
    sess = state.AUDIT_SESSION
    if not sess.get('active'):
        return jsonify({"active": False, "audit_end": state.AUDIT_LAST_END})

    expected = list(sess.get('expected_items') or [])
    scanned = set(sess.get('scanned_items') or [])
    rogue = list(sess.get('rogue_items') or [])
    trail = list(sess.get('trail_items') or [])
    stored = sess.get('rows') or {}
    found_by = sess.get('found_by') or {}
    flagged = sess.get('label_flagged') or {}

    def _enrich(sid):
        try:
            sp = spoolman_api.get_spool(sid) or {}
        except Exception:
            sp = {}
        if sp.get('id') is None:     # Spoolman's 404 body is a truthy dict
            sp = {}
        info = spoolman_api.format_spool_display(sp) if sp else {}
        fil = (sp.get('filament') or {})
        slot = (sp.get('extra') or {}).get('container_slot') or ''
        return {
            "id": int(sid),
            "display": info.get('text') or f"#{sid}",
            "color": fil.get('color_hex') or info.get('color') or '',
            "color_direction": fil.get('multi_color_direction') or 'longitudinal',
            "multi_color_hexes": fil.get('multi_color_hexes') or '',
            "remaining_weight": sp.get('remaining_weight'),
            "slot": slot,
            "where": logic.audit_where(sp.get('location'), slot) if sp else '',
            "label_status": spoolman_api.label_flag(sp.get('extra')),
        }

    def _row(sid):
        row = dict(stored.get(str(sid)) or _enrich(sid))
        row['label_read'] = found_by.get(str(sid)) == logic.AUDIT_FOUND_BY_LABEL
        # Group 69.6b: found by a scanner's read of its old label (a link to the old sheet).
        row['old_label'] = found_by.get(str(sid)) == logic.AUDIT_FOUND_BY_OLD_LABEL
        row['flagged_here'] = str(sid) in flagged
        return row

    expected_rows = []
    for sid in expected:
        row = _row(sid)
        row['found'] = (sid in scanned)
        expected_rows.append(row)
    rogue_rows = [{**_row(sid), 'found': True, 'rogue': True} for sid in rogue]
    trail_rows = [{**_row(sid), 'found': True, 'trail': True} for sid in trail]
    last_found = next((r for r in expected_rows + rogue_rows + trail_rows
                       if r.get('found') and r.get('id') == sess.get('last_found')), None)

    return jsonify({
        "active": True,
        "audit_id": sess.get('audit_id'),
        "location_id": sess.get('location_id'),
        "note": sess.get('start_note') or '',
        # Same contract as the bulk-move snapshot (L298 Phase 3): tell the user
        # the session expires, DERIVED from the constant so the UI text can't
        # drift from the watchdog that enforces it. An audit that silently
        # vanishes mid-shelf reads as a broken app, not as a timeout.
        "idle_timeout_min": int(state.AUDIT_IDLE_TIMEOUT_SECONDS // 60),
        "expected": expected_rows,
        "rogue": rogue_rows,
        "trail": trail_rows,
        "last_found": last_found,
        "stats": {
            "total_expected": len(expected),
            "found": sum(1 for r in expected_rows if r['found']),
            "missing": sum(1 for r in expected_rows if not r['found']),
            "rogue": len(rogue),
            "trail": len(trail),
        },
    })


# --- PERSISTENCE ROUTES ---
@app.route('/api/state/buffer', methods=['GET', 'POST'])
def api_state_buffer():
    if request.method == 'POST':
        # 29.C1 — validate the payload is a list before persisting (mirrors
        # /api/spools/refresh). Without this, a malformed client write stored
        # ANY JSON type verbatim into GLOBAL_BUFFER and poisoned the buffer
        # served to every dashboard until the next good write.
        buf = (request.json or {}).get('buffer', [])
        if not isinstance(buf, list):
            return jsonify({"error": "buffer must be a list"}), 400
        state.GLOBAL_BUFFER = buf
        return jsonify({"success": True})
    return jsonify(state.GLOBAL_BUFFER)

@app.route('/api/state/queue', methods=['GET', 'POST'])
def api_state_queue():
    # Group 70's review: FCC keeps the queue (print_queue_store, data/print_queue.json),
    # across restarts. GET still answers the bare list, and says its revision and
    # whether FCC keeps a queue file in two headers, which the page reads. The whole-
    # list POST is a page from before the review's, taken as it always was; today's
    # page sends each change to the three routes below.
    if request.method == 'POST':
        # 29.C1 — same list-validation guard as the buffer above.
        q = (request.json or {}).get('queue', [])
        if not isinstance(q, list):
            return jsonify({"error": "queue must be a list"}), 400
        print_queue_store.replace(q)
        return jsonify({"success": True})
    items, rev = print_queue_store.snapshot()
    resp = jsonify(items)
    resp.headers['X-FCC-Queue-Rev'] = rev
    resp.headers['X-FCC-Queue-Kept'] = 'yes' if print_queue_store.kept() else 'no'
    return resp


def _set_views(items):
    """(views, unread words): label_sets.views of the queue's location entries (Group 70c),
    or ({}, words) while the locations file can't be read."""
    views = label_sets.views(items)
    if isinstance(views.get("unread"), str):
        return {}, views["unread"]
    return views, None


def _printing_whole(key):
    """A count change refused while an open print job holds the place as one label (a job
    made before the review of the 70 series): the change would turn it into a set that job
    can't follow, and copies would be lost from the queue."""
    lid = key.partition(':')[2]
    items, rev = print_queue_store.snapshot()
    return jsonify({"success": False, "error": "printing_whole", "queue": items, "rev": rev,
                    "msg": f"A print job is printing {lid}'s labels now: change its counts once it is done."}), 409


def _whole_in_job(key):
    """Whether `key` is a location queued with no mode that an open print job holds as one
    label (label_jobs.holds_whole)."""
    entry = print_queue_store.location(key)
    return entry is not None and not label_sets.mode_of(entry) and label_jobs.holds_whole(key)


def _queue_answer(**more):
    label_sets.settle_marked()
    items, rev = print_queue_store.snapshot()
    body = {"success": True, "queue": items, "rev": rev}
    # What each location set prints (Group 70c), so the queue window draws a change at once.
    body["sets"], unread = _set_views(items)
    if unread:
        body["sets_unread"] = unread
    body.update(more)
    return jsonify(body)


@app.route('/api/state/queue/sets', methods=['GET'])
def api_state_queue_sets():
    """What each location the print queue holds prints (Group 70c): {sets: {LocationID:
    view}}, a view being label_sets.view's {mode, members, prints, summary, gone}, each member
    with its count. 503 in words while the locations file can't be read."""
    label_sets.settle_marked()
    items, rev = print_queue_store.snapshot()
    views, unread = _set_views(items)
    if unread:
        return jsonify({"success": False, "error": "locations_unread", "msg": unread, "rev": rev}), 503
    return jsonify({"success": True, "sets": views, "rev": rev})


def _set_press_refusal(item):
    """Why a location's 🖨️ press can't be taken, or None (Group 70c)."""
    lid = item.get('id')
    if item.get('mode') not in label_sets.MODES:
        return "A location's print button says mode 'label' or 'set'."
    if not isinstance(lid, str) or not lid.strip() or len(lid) > print_queue_store.MAX_ID:
        return "Name the location to print."
    return None


def _queue_body():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else None


@app.route('/api/state/queue/add', methods=['POST'])
def api_state_queue_add():
    """Add labels to the print queue: {items: [{id, type, display}]}. Each label not
    queued yet joins the end; one queued already stays where it is. Answers the queue
    as it is now, its revision, and the keys added and already there."""
    body = _queue_body()
    items = body.get('items') if body is not None else None
    if not isinstance(items, list):
        return jsonify({"success": False, "error": "items must be a list"}), 400
    # Group 70c: a location's 🖨️ says which button it was (`mode`: 'label' for Print Location
    # Label, 'set' for Print its label set). A location queued already then counts the press
    # (label_sets.press): its own label one more, or its set's labels at ×0 raised.
    presses = [i for i in items if isinstance(i, dict) and (i.get('type') or 'spool') == 'location'
               and i.get('mode') is not None]
    plain = [i for i in items if not any(i is p for p in presses)]
    for p in presses:
        why = _set_press_refusal(p)
        if why:
            return jsonify({"success": False, "error": "bad_mode", "msg": why}), 400
    # Group 70d.3: a place's window adds its plan whole ({..., mode: 'set', counts: {member:
    # n}}), before the rest of the request: a plan refused adds nothing else.
    plans = [p for p in presses if 'counts' in p]
    presses = [p for p in presses if 'counts' not in p]
    planned = []
    for p in plans:
        if p.get('mode') != 'set':
            return jsonify({"success": False, "error": "bad_mode", "msg": "A place's plan says mode 'set'."}), 400
        lid = p['id']
        try:
            what, prints = label_sets.plan(lid, str(p.get('display') or ''), p.get('counts'))
        except label_sets.Unread as e:
            return jsonify({"success": False, "error": "locations_unread", "msg": e.words}), 503
        except ValueError:
            return jsonify({"success": False, "error": "bad_counts",
                            "msg": f"Each count is a whole number from 0 to {print_queue_store.MAX_COPIES}."}), 400
        refusal = _plan_refusal(lid, what)
        if refusal:
            return refusal
        planned.append({"key": f"location:{lid}", "what": what, "prints": prints})
    added, already, refused = print_queue_store.add(plain) if plain else ([], [], 0)
    for pl in planned:
        if pl["what"] == "added":
            added.append(pl["key"])
        else:
            refused += 1
    pressed = []
    for p in presses:
        key = f"location:{p['id']}"
        if _whole_in_job(key):
            return _printing_whole(key)
        try:
            got = label_sets.press(p['id'], str(p.get('display') or ''), p['mode'])
        except label_sets.Unread as e:
            return jsonify({"success": False, "error": "locations_unread", "msg": e.words,
                            "added": added, "pressed": pressed}), 503
        if got["what"] is None:
            refused += 1
            continue
        if got["what"] == "gone":
            # A place the locations file doesn't hold has no labels to draw (the review of the
            # 70 series: it was said as added, and printed nothing).
            items_, rev_ = print_queue_store.snapshot()
            return jsonify({"success": False, "error": "gone", "queue": items_, "rev": rev_,
                            "msg": f"{p['id']} isn't in your locations file, so FCC has no labels to draw for it. "
                                   f"Add it in the Location Manager first."}), 404
        (added if got["what"] == "added" else already).append(key)
        pressed.append({"key": key, "what": got["what"], "prints": got["prints"], "added": got["added"]})
    return _queue_answer(added=added, already=already, refused=refused, pressed=pressed, planned=planned)


def _plan_refusal(lid, what):
    """A place's plan that wasn't added, in words (Group 70d.3), or None: one queued
    meanwhile from another window (409), one the file no longer holds (404), one that prints
    nothing (400). A full queue (what None) is counted as refused, as any add is."""
    if what == 'queued':
        return jsonify({"success": False, "error": "queued_meanwhile",
                        "msg": f"{lid} is in the print queue already (added from another window), so nothing was "
                               f"added. Open it from 🛒 Queue to change its labels."}), 409
    if what == 'gone':
        return jsonify({"success": False, "error": "gone",
                        "msg": f"{lid} isn't in the locations file any more, so nothing was added."}), 404
    if what == 'nothing':
        return jsonify({"success": False, "error": "nothing",
                        "msg": f"Every one of {lid}'s labels is at ×0, so nothing was added."}), 400
    return None


@app.route('/api/state/queue/counts', methods=['POST'])
def api_state_queue_counts():
    """A place's window sets the counts of a queued place's labels (Group 70d.2: Only its own
    label, Leave these out, Back to the defaults; its − and + step one label, the copies
    route's `member`): {key: "location:SHELF-1", counts: {member: n}}, each n a whole number
    from 0 to MAX_COPIES, the rest of its labels left as they are. Answers the queue, its sets,
    `prints` (how many labels the place prints now), `what` ('changed' or 'same') and `changed`:
    each label whose count moved, {member: {count, printing, printing_way, printing_follows,
    printing_state, printing_helper}}, the copies answers' word of the open print job holding it
    (the review of 70d.1: a label set to ×0 while Windows printed it printed all the same,
    unsaid). 404 not_queued for a place the queue doesn't hold, 404 `gone` for one it holds that
    left the locations file."""
    body = _queue_body()
    key = body.get('key') if body is not None else None
    wanted = body.get('counts') if body is not None else None
    lid = key.partition(':')[2] if isinstance(key, str) and key.startswith('location:') else ''
    if not lid.strip() or len(lid) > print_queue_store.MAX_ID:
        return jsonify({"success": False, "error": "bad_key", "msg": "Name the place: location:SHELF-1."}), 400
    if not isinstance(wanted, dict) or not wanted:
        return jsonify({"success": False, "error": "bad_counts",
                        "msg": "Say which labels to set: {member: count}."}), 400
    if _whole_in_job(f"location:{lid}"):
        return _printing_whole(f"location:{lid}")
    try:
        what, prints, changed = label_sets.set_counts(lid, wanted)
    except label_sets.Unread as e:
        return jsonify({"success": False, "error": "locations_unread", "msg": e.words}), 503
    except ValueError:
        return jsonify({"success": False, "error": "bad_counts",
                        "msg": f"Each count is a whole number from 0 to {print_queue_store.MAX_COPIES}."}), 400
    if what is None or what == 'gone':
        return _no_such_label(lid, what)
    return _queue_answer(key=key, what=what, prints=prints, changed={
        m: dict(_printing_of(label_sets.part_key(lid, m)), count=n) for m, n in changed.items()})


def _no_such_label(lid, what=None, member=None):
    """A count change on a place that can't take it, 404 with the queue: one the print queue
    doesn't hold, one it holds that the locations file no longer does (`what` 'gone'), or a
    label the place no longer has."""
    items, rev = print_queue_store.snapshot()
    if what == 'gone':
        error, msg = "gone", f"{lid} isn't in the locations file any more, so none of its labels print."
    elif member is not None:
        error, msg = "not_queued", f"{label_sets.member_word(member)} isn't one of {lid}'s labels any more."
    else:
        error, msg = "not_queued", f"{lid} isn't in the print queue any more."
    return jsonify({"success": False, "error": error, "msg": msg, "queue": items, "rev": rev}), 404


@app.route('/api/state/queue/remove', methods=['POST'])
def api_state_queue_remove():
    """Take labels off the print queue: {keys: ["spool:57", "location:SHELF-1"]}."""
    body = _queue_body()
    keys = body.get('keys') if body is not None else None
    if not isinstance(keys, list):
        return jsonify({"success": False, "error": "keys must be a list"}), 400
    return _queue_answer(removed=print_queue_store.remove(keys))


@app.route('/api/state/queue/clear', methods=['POST'])
def api_state_queue_clear():
    """Empty the print queue (its 🗑️ Clear Queue)."""
    return _queue_answer(cleared=print_queue_store.clear())


@app.route('/api/state/queue/copies', methods=['POST'])
def api_state_queue_copies():
    """How many of one queued label print (Group 70b.6; Derek, 2026-12-16: "I printed 1,
    2, or 3 of the same label at any one time to use in different locations"): {key,
    add: 1} adds one to what FCC holds, at most print_queue_store.MAX_COPIES (a card's 🖨️
    pressed again, Derek 2026-12-17: "pressing multiple times could queue up multiple"), so
    two browsers' presses both count; its answer says `at_most` when FCC held that many
    already, and nothing changed. Group 70b.7: `add` steps by -(MAX_COPIES - 1) to
    MAX_COPIES, never 0 (the queue window's − and + send -1 and 1), never below 1 (the answer
    says `at_least` when a step down stopped there: ❌ takes a label off), and works on what
    FCC holds, so a − pressed while a print job takes the label's copies off one by one as
    they print lowers what is left to print. {key, copies: 2} sets the count outright, an
    older page's way, refused (409 `stale_page`) while a print job its printer has taken, or
    one FCC is unsure of, holds the label: such a page's count may be from before copies left
    the queue. Answers the queue as it is now; a label the queue no longer holds is a 404 in
    words, with the queue. `printing` says how many copies of it an open print job will still
    print, `printing_way` how that job prints ('commands', 'driver', or '' while it waits),
    `printing_follows` whether it leaves out copies the queue's count no longer wants,
    `printing_state` the job's state (None for none: 'unsure' prints nothing until a person
    answers it) and `printing_helper` the version of the helper that took it (0 for none),
    the review of Group 70b.7."""
    body = _queue_body()
    key = body.get('key') if body is not None else None
    n = body.get('copies') if body is not None else None
    more = body.get('add') if body is not None else None
    most = print_queue_store.MAX_COPIES
    if not isinstance(key, str) or not key.strip():
        return jsonify({"success": False, "error": "bad_key", "msg": "Name the queued label to change."}), 400
    member = body.get('member')
    entry = print_queue_store.location(key) if key.startswith('location:') else None
    if member is not None or (entry is not None and label_sets.mode_of(entry)):
        return _set_step(key, entry, member, more, n)
    if more is not None:
        if n is not None:
            return jsonify({"success": False, "error": "bad_copies",
                            "msg": "Send copies (how many print) or add (how many more), not both."}), 400
        if isinstance(more, bool) or not isinstance(more, int) or not -(most - 1) <= more <= most or more == 0:
            return jsonify({"success": False, "error": "bad_copies",
                            "msg": f"Add is a whole number from -{most - 1} to {most}, never 0."}), 400
        got = print_queue_store.add_copies(key, more)
        if got is None:
            items, rev = print_queue_store.snapshot()
            return jsonify({"success": False, "error": "not_queued",
                            "msg": "That label isn't in the print queue any more.", "queue": items, "rev": rev}), 404
        before, held = got
        return _queue_answer(copies=held, at_most=more > 0 and before >= most, at_least=more < 0 and before + more < 1,
                             **_printing_of(key))
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= most:
        return jsonify({"success": False, "error": "bad_copies",
                        "msg": f"Copies is a whole number from 1 to {most}."}), 400
    if label_jobs.printing_info(key)["state"] in ("taken", "unsure"):
        items, rev = print_queue_store.snapshot()
        return jsonify({"success": False, "error": "stale_page",
                        "msg": "This page is older than FCC: reload it (Ctrl+F5) to change a label's copies "
                               "while it prints.", "queue": items, "rev": rev}), 409
    held = print_queue_store.set_copies(key, n)
    if held is None:
        items, rev = print_queue_store.snapshot()
        return jsonify({"success": False, "error": "not_queued",
                        "msg": "That label isn't in the print queue any more.", "queue": items, "rev": rev}), 404
    return _queue_answer(copies=held, **_printing_of(key))


def _set_step(key, entry, member, more, n):
    """The copies route's step for a location's set (Group 70c): {key, member, add} moves one
    of its labels by `add`, within 0 and MAX_COPIES ({key, add} with no member, its own
    label). Answers the queue with `member`, its `count` now, `at_most` and `at_least` (a
    step down stopped at 0)."""
    most = print_queue_store.MAX_COPIES
    if n is not None:
        if member is None:
            items, rev = print_queue_store.snapshot()
            return jsonify({"success": False, "error": "stale_page",
                            "msg": "This page is older than FCC: reload it (Ctrl+F5) to change how many of a "
                                   "location's labels print.", "queue": items, "rev": rev}), 409
        return jsonify({"success": False, "error": "bad_copies",
                        "msg": "Send add (how many more) for one of a location's labels."}), 400
    if isinstance(more, bool) or not isinstance(more, int) or not -most <= more <= most or more == 0:
        return jsonify({"success": False, "error": "bad_copies",
                        "msg": f"Add is a whole number from -{most} to {most}, never 0."}), 400
    lid = key.partition(':')[2]
    if _whole_in_job(key):
        return _printing_whole(key)
    if member is None:
        member = label_sets.loc_member(lid)
    if not isinstance(member, str) or label_sets.parse_member(member) is None:
        return jsonify({"success": False, "error": "bad_member",
                        "msg": "Name the label to change: location:SHELF-1 or slot:BOX-1:2."}), 400
    if entry is None:
        items, rev = print_queue_store.snapshot()
        return jsonify({"success": False, "error": "not_queued",
                        "msg": "That location isn't in the print queue any more.", "queue": items, "rev": rev}), 404
    try:
        got = label_sets.step(lid, member, more)
    except label_sets.Unread as e:
        return jsonify({"success": False, "error": "locations_unread", "msg": e.words}), 503
    if got is None:
        try:
            gone = label_sets.read()[0].row(lid) is None
        except label_sets.Unread:
            gone = False
        return _no_such_label(lid, 'gone' if gone else None, member)
    before, now = got
    return _queue_answer(member=member, count=now, at_most=more > 0 and before >= most,
                         at_least=more < 0 and before + more < 0,
                         **_printing_of(label_sets.part_key(lid, member)))


def _printing_of(key):
    """The copies answers' word of the open print job holding the label (Group 70b.7)."""
    info = label_jobs.printing_info(key)
    return {"printing": info["printing"], "printing_way": info["way"], "printing_follows": info["follows"],
            "printing_state": info["state"], "printing_helper": info["helper"]}

@app.route('/api/spools/refresh', methods=['POST'])
def api_spools_refresh():
    spools = request.json.get('spools', [])
    if not isinstance(spools, list):
        return jsonify({"error": "spools must be a list"}), 400
    if len(spools) == 0:
        return jsonify({})
    return jsonify(logic.get_live_spools_data(spools))

@app.route('/api/log_event', methods=['POST'])
def api_log_event():
    msg = request.json.get('msg', '')
    level = request.json.get('level', 'INFO')
    if msg: state.add_log_entry(msg, level)
    return jsonify({"success": True})

def _check_audit_idle_timeout():
    """The audit's idle watchdog, on every /api/logs poll (5 to 30 s from the
    dashboard heartbeat) and every /api/audit_session poll. It lives in logic
    (logic.check_audit_idle_timeout), since the scan gate needs it too."""
    logic.check_audit_idle_timeout()


def _check_bulk_move_idle_timeout():
    """Auto-cancel a bulk-move session that's gone stale (L298 Phase 2).

    Same rationale + shape as _check_audit_idle_timeout: a closed tab or a
    server restart can leave BULK_MOVE_SESSION.active=True with a SOURCE
    already armed — and a stale armed source is worse than a stale audit,
    because the next person's location scan would land as its destination.
    Lazily checked on every /api/logs poll (~5s heartbeat) and on the session
    poll itself; there is no background thread.
    """
    if not state.BULK_MOVE_SESSION.get('active'):
        return
    # Never wipe a session a commit is actively working on. The watchdog rides
    # the ~5s /api/logs heartbeat, so a long O(N) commit can cross the idle
    # deadline mid-flight; resetting there would log "auto-cancelled — no spools
    # moved" over a move that IS moving spools — the same lie the Phase-3 cancel
    # guard exists to prevent. The commit clears the session itself when it ends.
    if logic._BULK_MOVE_COMMIT_LOCK.locked():
        return
    last = float(state.BULK_MOVE_SESSION.get('last_activity_ts') or 0.0)
    if last <= 0:
        # No timestamp (a session predating this watchdog / hand-built in a
        # test). Plant `now` so the timer starts NOW rather than insta-cancelling.
        state.BULK_MOVE_SESSION['last_activity_ts'] = time.time()
        return
    if (time.time() - last) > state.BULK_MOVE_IDLE_TIMEOUT_SECONDS:
        src = state.BULK_MOVE_SESSION.get('source_id') or ''
        state.add_log_entry(
            f"🕒 Bulk move auto-cancelled after "
            f"{state.BULK_MOVE_IDLE_TIMEOUT_SECONDS // 60} min of inactivity"
            + (f" (was {src})" if src else "")
            + " — no spools moved.",
            "WARNING", "ffaa00",
        )
        state.reset_bulk_move()


@app.route('/api/bulk_move_session', methods=['GET'])
def api_bulk_move_session():
    """Poll the active bulk-move session for the deck-QR state + preview panel.

    Returns {active:False, stage:'idle'} when nothing is running (the frontend
    uses that to shapeshift the deck QR back to idle and close the panel).
    Runs the idle watchdog first so a direct poll also self-heals.
    """
    _check_bulk_move_idle_timeout()
    return jsonify(logic.bulk_move_session_snapshot())


@app.route('/api/logs', methods=['GET'])
def api_get_logs_route():
    # Cheap pre-flight: clear any abandoned audit session before the
    # frontend sees audit_active=True and auto-opens the panel.
    _check_audit_idle_timeout()
    _check_bulk_move_idle_timeout()
    sm_ok = False
    try:
        # Group 68's review (A1): on dev, with a config naming prod's Spoolman, get_api_urls
        # refuses (config_loader.DevRefusesProdSpoolman). This route serves the Activity Log,
        # where the refusal says why (and the heartbeat's logs section calls it), so it answers
        # with Spoolman down: it used to answer an HTML 500, and the line was never shown.
        sm_url, _ = config_loader.get_api_urls()
        sm_ok = requests.get(f"{sm_url}/api/v1/health", timeout=3).ok
    except Exception:
        pass

    return jsonify({
        "logs": state.RECENT_LOGS,
        "undo_available": len(state.UNDO_STACK) > 0,
        "audit_active": state.AUDIT_SESSION.get('active', False),
        # Group 58: which audit runs (None when none does): a hidden panel has no
        # poll, and this keeps the id a page stamps its scans with current.
        "audit_id": state.AUDIT_SESSION.get('audit_id'),
        # The place being audited ('' until one is scanned), and how the last
        # audit ended ({id, why, location}, None since a restart), so a page
        # still believing in an audit can say why it is gone.
        "audit_location": state.AUDIT_SESSION.get('location_id') or '',
        "audit_end": state.AUDIT_LAST_END,
        "bulk_move_active": state.BULK_MOVE_SESSION.get('active', False),
        # The STAGE rides along so a reloaded page / second tab can paint the
        # deck tile correctly. Without it the tile fell back to 'idle' for an
        # ACTIVE session, and the deck button (which cancels while active) then
        # read as "arm a bulk move" but silently CANCELLED the armed one.
        "bulk_move_stage": state.BULK_MOVE_SESSION.get('stage', 'idle'),
        "status": {"spoolman": sm_ok}
    })


# ---------------------------------------------------------------------------
# L206 — Aggregated dashboard heartbeat
#
# startSmartSync used to fan out to ~6 separate endpoints every 5s
# (logs, locations, get_contents for an open manage modal, spools/refresh,
# printer_map + N x toolhead_slots + M x get_contents for printer status).
# At peak ~15 requests per heartbeat — the load that pushed L28 over the
# socket-buffer edge on 2026-05-18.
#
# This endpoint replaces that fan-out with a single bulk call. Callers
# specify which sections they need via `?include=logs,locations,...`,
# the backend assembles them in parallel via a ThreadPoolExecutor, and
# the frontend dispatches each section to its existing renderer. Net
# effect: ~12 requests/5s -> 1 request/5s, same data, lower overhead.
# ---------------------------------------------------------------------------

# Group 52.1a — ONE spool-list read per heartbeat. Every section that needs the
# spool list (locations, manage, printer_status, label_backlog) gets the same
# spoolman_api.SpoolListRead as `spools=`: it reads Spoolman on the first
# section's first use and every later section reuses that list. A busy tick
# used to read the whole list three times in the pulse, plus twice more for the
# label backlog's own /api/print_queue/pending poll. It lives for this one
# request only (no cross-request cache: a read right after a move must see it).
# Group 57.2: the filament list likewise, read once (spoolman_api.
# FilamentListRead) for the two sections that count from it, label_backlog
# and low_stock (the ⚠️ Low stock button's count).
_VALID_PULSE_SECTIONS = frozenset({
    'logs', 'status', 'locations', 'buffer', 'manage', 'printer_status',
    'label_backlog', 'low_stock',
})


def _pulse_section_logs():
    """Invoke the /api/logs handler and unwrap its JSON. Preserves the
    audit-idle-watchdog side effect because the bulk endpoint REPLACES the
    legacy heartbeat that used to drive it - losing it would silently break
    audit cancellation."""
    resp = api_get_logs_route()
    return resp.get_json()


def _pulse_section_locations(spools=None):
    """Build the /api/locations answer from the tick's shared spool list and
    unwrap. Handles the 500 locations-corrupt path by returning {'error': ...}
    so the caller can decide how to surface it; the bulk endpoint as a whole
    still returns 200 since other sections may have valid data."""
    rv = routes_locations.build_locations_response(spools=spools)
    if isinstance(rv, tuple):
        resp, status = rv[0], rv[1]
        return {'error': resp.get_json(), 'status': status}
    return rv.get_json()


def _pulse_section_manage(loc_id, spools=None):
    """Mirror of /api/get_contents for the open Location Manager view, from the
    tick's shared spool list.

    Group 52.1b — it tells "couldn't read" from "empty". A read that worked
    answers {'id', 'contents': [...], 'read_ok': True} (an empty box is
    `contents: []`); one that didn't answers {'id', 'read_ok': False,
    'read_error'} with NO `contents`, so the page keeps the cards it shows and
    says Spoolman didn't answer (a page from before 52 just skips the render).
    It used to answer `contents: []`, which painted a slow Spoolman as an empty
    box."""
    reader = spools if spools is not None else spoolman_api.SpoolListRead()
    listed = reader.get()
    if listed is None:
        return {'id': loc_id, 'read_ok': False,
                'read_error': f"couldn't read Spoolman ({reader.error})"}
    contents = spoolman_api.bucket_spools_by_location([loc_id], spools=listed)
    return {
        'id': loc_id,
        'contents': contents.get(str(loc_id).strip().upper(), []),
        'read_ok': True,
    }


def _pulse_spool_read(reader):
    """What the tick's one spool-list read came to (Group 52 review, reads-1),
    carried beside the sections as `spool_read`: {'ok': True, 'error': None},
    or {'ok': False, 'error': why} when Spoolman didn't answer.

    The locations and printer_status sections keep their usual shape either
    way: a failed read counts every box 0/N and leaves every head empty, which
    a page that doesn't read this key draws as before. A page that reads it
    keeps the counts and tiles it drew and says Spoolman didn't answer. It is a
    sibling key, never one inside printer_status, because the widget and
    _notePrinterStatesForFastPoll read every printer_status key as a printer's
    name. Call it only after a section has read (`reader.reads`): get() then
    answers the list it already has and reads nothing."""
    ok = reader.get() is not None
    return {'ok': ok,
            'error': None if ok else (reader.error or "Spoolman's spool list couldn't be read")}


def _pulse_section_label_backlog(spools=None, filaments=None):
    """The 🏷️ Backlog button's count (Group 52.1a), from the tick's shared spool
    list plus one filament read: the page used to poll
    /api/print_queue/pending on every tick for it, two more whole-list reads.
    Counted by routes_print_queue.backlog_count, the same flag filter the
    backlog list uses (in FCC: Spoolman ignores an `extra=` filter).
    `filaments`: the tick's shared FilamentListRead (57.2)."""
    reader = spools if spools is not None else spoolman_api.SpoolListRead()
    return routes_print_queue.backlog_count(reader.get(), reader.error, filaments_read=filaments)


def _pulse_section_low_stock(spools=None, filaments=None):
    """The ⚠️ Low stock button's count (Group 57.2): how many filaments are on
    the list's Low and Out tabs, by its own rule (stock_report.glance), from the
    tick's shared spool list and filament list, so it reads nothing of its own
    when label_backlog is in the tick too. The list itself (/api/stock_report)
    is still read only when it opens. A read that failed answers read_ok:
    false, and the page keeps the count it shows."""
    reader = spools if spools is not None else spoolman_api.SpoolListRead()
    return stock_report.glance(reader.get(), reader.error, filaments_read=filaments)


def _pulse_section_printer_status(spools=None):
    """Server-side aggregator for the Printer Status widget. Replaces
    the client-side fan-out of printer_map + N x toolhead_slots +
    M x get_contents fetches with one server-side call. Toolhead
    occupancy for ALL toolheads is resolved in a single Spoolman fetch
    via `bucket_spools_by_location`; the per-printer work (bindings +
    PrusaLink state probe) then runs in its own thread (capped at 8) so
    a slow/offline printer doesn't serially block the rest.

    Occupancy keys off the toolhead LOCATION (the spool's own
    `location` / `physical_source`), NOT dryer-box `slot_targets`, so a
    dryer-box-less / direct-fed printer (Derek's Core One) shows the
    spool actually loaded on each toolhead. `unbound` is a pure binding
    hint (no dryer box feeds this toolhead) used only for the widget's
    "🔗 no bound slot" affordance — it never gates contents. (FilaBridge
    auto-deduct is likewise toolhead-driven, not box-mediated, so a
    direct-fed spool's weight still ticks after a print.)

    L56: each printer's payload also carries a `state` dict pulled
    directly from PrusaLink (`prusalink_api.get_printer_state`), which
    has no binding dependency. `state` is None when the printer is
    offline or unreachable so the widget can show an offline indicator.
    """
    from concurrent.futures import ThreadPoolExecutor

    cfg = config_loader.load_config()
    # Group 50.1: one read of the rows serves the map and each printer's id.
    loc_rows = locations_db.load_locations_list()
    printer_map = locations_db.get_active_printer_map(loc_rows)  # L271 P4 step 2: Printer-row toolheads[] (dual-read)
    _, fb_url = config_loader.get_api_urls()
    grouped = {}
    for loc_id, info in printer_map.items():
        name = info.get('printer_name', 'Unknown')
        grouped.setdefault(name, []).append({
            'location_id': str(loc_id).upper(),
            'position': info.get('position', 0),
        })
    for entries in grouped.values():
        entries.sort(key=lambda e: (e['position'], e['location_id']))

    if not grouped:
        return {}

    # Box-bounding fix: a toolhead's `item` (the spool physically loaded on
    # it) must reflect ACTUAL occupancy at the toolhead location, NOT whether
    # a dryer box happens to feed it. Previously the contents lookup was gated
    # behind `is_bound` (a pure dryer-box slot_targets flag), so a directly-fed
    # toolhead with no bound box — e.g. Core One run dryer-box-less — showed
    # empty even with a spool loaded. We now bucket every printer_map toolhead's
    # occupancy in ONE Spoolman fetch (instead of one per bound toolhead, which
    # was both wrong AND an N-fetch fan-out) and keep `unbound` as a binding-only
    # display hint. Occupancy matches get_spools_at_location_detailed exactly
    # (direct location + physical_source ghost).
    all_tids = [str(loc_id).upper() for loc_id in printer_map.keys()]
    if spools is None:
        # The read bucket_spools_by_location would make itself, kept for the
        # stored spools below (Group 50.4).
        tick_list = spoolman_api.get_all_spools(allow_archived=False)
    else:
        # Group 52.1a: the tick's shared list. A failed read buckets nothing,
        # every head empty, as the fail-open read did before; answering
        # {'error'} instead would send the widget to its per-toolhead fan-out
        # (one more whole-list read per head) just when Spoolman is slow. The
        # pulse says the read failed in its sibling `spool_read` key (reads-1),
        # so the widget keeps the tiles it drew instead of drawing these empties.
        tick_list = spools.get() or []
    spools_by_tid = spoolman_api.bucket_spools_by_location(all_tids, spools=tick_list)

    def stored_for(feeds, box_items):
        """Group 50.4 ("stored, not loaded"): the spools stored in a box slot
        that feeds this head and not loaded on it, as a mid-print "Just store
        it" leaves one (Derek, 2026-10-30: every such spool, a slot prepped on
        purpose included). Only a multi-slot box's own slot: a single-slot box's
        slot-1 binding follows its spool onto the head (Group 42), and a
        Printer Pool slot feeds no one head (not listed here). A spool counts
        only while its own record files it in that very slot (a deployed
        spool's trail there is a ghost, and an archived one waits for no load)."""
        out = []
        for b in feeds:
            box = str(b.get('box', '')).strip().upper()
            slot = logic._norm_slot(b.get('slot'))
            if not box or not slot:
                continue
            for it in box_items.get(box, []):
                if it.get('is_ghost') or it.get('archived'):
                    continue
                if str(it.get('location') or '').strip().upper() != box or logic._norm_slot(it.get('slot')) != slot:
                    continue
                out.append({'id': it.get('id'), 'display': it.get('display'), 'box': str(b.get('box', '')).strip(),
                            'slot': slot})
        return out

    def fetch_for_printer(item):
        name, entries = item
        bindings_result = locations_db.get_bindings_for_machine(name, printer_map)
        bindings = bindings_result.get('toolheads', {})
        # Group 50.4: the multi-slot box slots feeding each head, and their
        # boxes' spools from the same list (one pass, no read of its own).
        feeds = {tid: [b for b in (bindings.get(tid) or []) if not b.get('single_slot')] for tid in bindings}
        feed_boxes = sorted({str(b.get('box', '')).strip().upper() for lst in feeds.values() for b in lst} - {''})
        box_items = (spoolman_api.bucket_spools_by_location(feed_boxes, spools=tick_list) if feed_boxes else {})
        toolheads = []
        for entry in entries:
            tid = entry['location_id']
            is_bound = bool(bindings.get(tid, []))
            contents = spools_by_tid.get(tid, [])
            # Group 42.4: the tile shows the one LOADED spool, a spool whose own
            # location is this head, never a ghost (a trail naming the head) while
            # a loaded one exists. A head holding two loaded spools (Derek: "If
            # looking at the toolhead, I should only ever see one in there") says
            # so instead of hiding the second.
            direct = [c for c in contents if not c.get('is_ghost')]
            item_data = (direct or contents)[0] if contents else None
            th_out = {
                'id': tid,
                'position': entry['position'],
                'item': item_data,
                'unbound': not is_bound,
                'loaded_count': len(direct),
            }
            if len(direct) > 1:
                th_out['loaded_ids'] = [c.get('id') for c in direct]
            waiting = stored_for(feeds.get(tid, []), box_items)
            if waiting:
                th_out['waiting'] = waiting
            toolheads.append(th_out)
        toolheads.sort(key=lambda t: (t['position'], t['id']))
        # Direct PrusaLink probe — runs regardless of dryer-box bindings,
        # so the widget ticks for dryer-box-less printers (L56). NOTE: cancel
        # DETECTION no longer rides this probe — it runs in the dashboard-
        # independent _cancel_monitor daemon (so an unattended print with FCC
        # unfocused/closed is still caught). This probe is widget-display only.
        try:
            state_info = prusalink_api.get_printer_state(fb_url, name)
        except Exception:
            state_info = None
        # Group 50.1: the printer's own id (its Printer row's LocationID), for
        # the folded strip's "By ID" setting. The row that lists the printer's
        # first head decides, so two rows sharing a Name still give one id;
        # '' when no row lists it (the strip then shows the name).
        printer_id = locations_db.printer_owning_toolhead(loc_rows, entries[0]['location_id']) if entries else None
        payload = {'toolheads': toolheads, 'state': state_info, 'id': printer_id or ''}
        if state_info is None:
            # Group 65.1 (3): why the monitor can't reach it, while it has lost contact
            # ("prusalink": on the network, PrusaLink not answering; "none": no answer
            # at all), inside this printer's own payload, never a key of printer_status
            # (the widget reads each of those as a printer). Imported here: app.py
            # imports print_monitor after this module.
            try:
                import print_monitor  # type: ignore
                reach = print_monitor.reach_of(name)
            except Exception:
                reach = None
            if reach:
                payload['reach'] = reach
        return name, payload

    out = {}
    max_workers = max(1, min(8, len(grouped)))
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        for name, payload in ex.map(fetch_for_printer, grouped.items()):
            out[name] = payload
    return out


@app.route('/api/dashboard_pulse', methods=['GET', 'POST'])
def api_dashboard_pulse():
    """Aggregated heartbeat - see L206 docstring block above.

    Query params:
      include   comma-separated section names. Valid: logs, status,
                locations, buffer, manage, printer_status, label_backlog,
                low_stock. Unknown names are silently ignored (forward-compat).
      manage_id required when 'manage' is in include - the LocationID
                whose contents to fetch.

    Group 52.1a: the sections that need Spoolman's spool list share ONE read
    (`tick_spools`, read lazily by the first section that asks), so a tick
    costs one whole-list read however many of them are on screen.
    Group 57.2: label_backlog and low_stock share one filament-list read
    (`tick_filaments`) the same way.
    Body (POST): {"refresh_spool_ids": [123, 124, ...]} - if present
                and non-empty, the response includes a "spools_refresh"
                section keyed by spool id, in /api/spools/refresh's shape,
                answered from the tick's own spool-list read (Group 57.5;
                read before the printer probes, and an outage stops at the
                first spool Spoolman doesn't answer: logic.get_live_spools_data),
                or with one GET per spool when no section read the list.

    Returns: {section_name: payload, ...}. Sections that error
    individually return {"error": "..."} in their slot; the response
    as a whole stays 200 so a partial failure doesn't blank the
    dashboard. When a section read the spool list, `spool_read`
    ({ok, error}) says whether that one read worked (reads-1): on a
    failed read the locations counts and the printer_status heads are
    zero / empty because nothing was read, not because nothing is there.
    """
    raw_include = (request.args.get('include') or '').strip()
    requested = set(s.strip().lower() for s in raw_include.split(',') if s.strip())
    include = requested & _VALID_PULSE_SECTIONS
    manage_id = (request.args.get('manage_id') or '').strip().upper()

    refresh_spool_ids = []
    if request.method == 'POST' and request.is_json:
        body = request.get_json(silent=True) or {}
        refresh_spool_ids = body.get('refresh_spool_ids') or []
        if not isinstance(refresh_spool_ids, list):
            refresh_spool_ids = []

    out = {}
    # One spool-list read for this tick, shared by every section below that
    # needs it (52.1a). Nothing is read until a section asks.
    tick_spools = spoolman_api.SpoolListRead()
    tick_filaments = spoolman_api.FilamentListRead()

    # logs and status share the underlying Spoolman+FilaBridge health
    # check, so we invoke the handler at most once per request.
    if 'logs' in include or 'status' in include:
        logs_error = None
        try:
            logs_payload = _pulse_section_logs()
        except Exception as e:
            logs_error = str(e)
            logs_payload = {'error': logs_error}
        if 'logs' in include:
            out['logs'] = logs_payload
        if 'status' in include:
            # 27.9 — the derived status section must honor the endpoint's
            # per-section isolation contract: when the shared logs health
            # check DIES, carry {'error': ...} in the status slot (so the
            # nav-bar dot gets a signal) instead of silently omitting it.
            if logs_error is not None:
                out['status'] = {'error': logs_error}
            elif isinstance(logs_payload, dict) and 'status' in logs_payload:
                out['status'] = {
                    'spoolman': logs_payload['status'].get('spoolman', False),
                    'audit_active': logs_payload.get('audit_active', False),
                    # Group 58: as the bulk-move signal below, or a tab with a
                    # paused Activity Log can't say why its audit is gone.
                    'audit_id': logs_payload.get('audit_id'),
                    'audit_location': logs_payload.get('audit_location', ''),
                    'audit_end': logs_payload.get('audit_end'),
                    'undo_available': logs_payload.get('undo_available', False),
                    # L298 Phase 3 — the bulk-move signal rides the DERIVED status
                    # section too, so a caller that asks for 'status' without 'logs'
                    # still hears it. When this was written a paused Activity Log
                    # asked for 'status' instead of 'logs'; since 2026-08-05 a pause
                    # freezes only the drawing and the page always asks for 'logs'
                    # (inv_core.js _dashboardPulseTick), so no page asks for
                    # 'status' alone today (Group 67.7).
                    'bulk_move_active': logs_payload.get('bulk_move_active', False),
                    'bulk_move_stage': logs_payload.get('bulk_move_stage', 'idle'),
                }

    if 'locations' in include:
        try:
            out['locations'] = _pulse_section_locations(spools=tick_spools)
        except Exception as e:
            out['locations'] = {'error': str(e)}

    if 'buffer' in include:
        out['buffer'] = state.GLOBAL_BUFFER

    if 'manage' in include and manage_id:
        try:
            out['manage'] = _pulse_section_manage(manage_id, spools=tick_spools)
        except Exception as e:
            out['manage'] = {'error': str(e), 'id': manage_id}

    if 'printer_status' in include:
        try:
            out['printer_status'] = _pulse_section_printer_status(spools=tick_spools)
        except Exception as e:
            out['printer_status'] = {'error': str(e)}

    if 'label_backlog' in include:
        try:
            out['label_backlog'] = _pulse_section_label_backlog(spools=tick_spools, filaments=tick_filaments)
        except Exception as e:
            out['label_backlog'] = {'error': str(e), 'read_ok': False}

    if 'low_stock' in include:
        try:
            out['low_stock'] = _pulse_section_low_stock(spools=tick_spools, filaments=tick_filaments)
        except Exception as e:
            out['low_stock'] = {'error': str(e), 'read_ok': False}

    if refresh_spool_ids:
        try:
            # 57.5: from the list a section above already read (one GET only
            # for an id it lacks); a tick that read no list keeps one GET per id
            # rather than start a whole-list read for the buffer alone.
            if tick_spools.reads:
                out['spools_refresh'] = logic.get_live_spools_data(refresh_spool_ids, spools=tick_spools)
            else:
                out['spools_refresh'] = logic.get_live_spools_data(refresh_spool_ids)
        except Exception as e:
            out['spools_refresh'] = {'error': str(e)}

    # reads-1: say what the shared read came to, once, for every section that
    # used it. A tick whose sections read nothing carries no `spool_read`.
    if tick_spools.reads:
        out['spool_read'] = _pulse_spool_read(tick_spools)

    return jsonify(out)
