"""FCC-native print-usage deduct engine (L316 step 10).

Moved verbatim from app.py: _resolve_active_locs_for_printer (MMU M0/M1
alias ordering — every deduct resolver depends on it), the deduct core
(_apply_usage_to_printer, _record_applied_deduct, snapshot/swap helpers,
_compute_cancel_usage, deduct_cancelled_print, deduct_completed_print,
review routing/stash/enqueue/create), the /api/cancel_deduct/* routes,
/api/smart_move, and the three adjacent read
endpoints (multi-spool filaments, spools_by_filament, backfill weights).

Contracts preserved verbatim (see the carve plan + CLAUDE.md):
- exactly-once via print_deduct_ledger; cancel_review_store.pop is the
  atomic claim; spoolman_api.LAST_SPOOLMAN_ERROR read stays adjacent to the
  failing write (attribute access, never from-imported).
- Activity-log message text is load-bearing (tests assert on it).
- Vestigial fb_url/filabridge params carried verbatim (separate cleanup item).

The cancel-monitor daemon (print_monitor.py) calls INTO this module
module-qualified; this module never imports print_monitor (one-way edge).
Tests patch these symbols ON THIS MODULE (repointed from `app` in the same
commit) so intra-module calls see the patches.

Python 3.9 runtime (the container image) — keep syntax 3.9-safe.
"""
from flask import request, jsonify  # type: ignore
import copy
import functools
import html
import math
import re
import requests  # type: ignore
import time

import state  # type: ignore
import config_loader  # type: ignore
import locations_db  # type: ignore
import spoolman_api  # type: ignore
import logic  # type: ignore
import prusalink_api  # type: ignore
import print_file_watch  # type: ignore
import print_deduct_ledger  # type: ignore
import cancel_review_store  # type: ignore
import cancel_fetch_store  # type: ignore
import stock_report  # type: ignore  # Group 49.2b: the low-stock warning after a deduct
import weigh_stamps  # type: ignore  # Group 64, Decision 1: when FCC weighed a spool

from app_core import app


def _sharing_one_list_read(fn):
    """Run `fn` with every head it reads sharing ONE read of the spool list
    (Group 64.3 (1), spoolman_api.one_spool_list_read): each of its
    get_spools_at_location / select_deduct_targets calls was a whole-list GET of its
    own, about 8 for an INDX step. A block inside another shares the outer read."""
    @functools.wraps(fn)
    def run(*args, **kwargs):
        with spoolman_api.one_spool_list_read():
            return fn(*args, **kwargs)
    return run


def _esc(text):
    """Free text for an Activity Log line: a print's filename, an exception. The
    log's lines land in the page's innerHTML (CLAUDE.md "Activity Log messages are
    HTML"), so a filename with `<` or `&` drew wrong (Group 56.4). Escaped where
    each line is built; what the ledger and review records store stays raw. Since
    Group 67.4 it is state.esc, FCC's one escaper."""
    return state.esc(text)


class CompletionMayHaveCharged(Exception):
    """A completion deduct raised once its spool writes had begun (a write itself,
    or the ledger write after them): the spools may already be charged, so the
    caller must never run it again blind. The deferred-fetch loop used to retry
    any raise on the next IDLE tick and charge the footer again (Group 56 review).
    Raised `from` the original error, whose text it carries."""


def _resolve_active_locs_for_printer(printer_map, printer_name, filabridge_url):
    """Return [(loc_id, p_info)] for `printer_name`, ordered so the
    physically-active location for each position comes first.

    Background: printer_map can have two entries sharing the same position
    — e.g. CORE1-M0 (direct feed) and CORE1-M1 (MMU-routed). Only one is
    active per print. We query PrusaLink /api/v1/info.mmu to decide:
      - mmu=True  → M1-suffix aliases are preferred (MMU routed)
      - mmu=False → M0-suffix aliases are preferred (direct feed)
      - unknown   → printer_map insertion order is used (fallback)

    Downstream code iterates this ordering and deducts from the first
    location per position that actually has a spool assigned.
    """
    import prusalink_api  # local import keeps this helper usable at import time
    candidates = [
        (loc_id, p_info) for loc_id, p_info in printer_map.items()
        if p_info.get('printer_name') == printer_name
    ]
    if not candidates:
        return []

    positions_seen = {}
    for _, p_info in candidates:
        positions_seen[p_info.get('position', 0)] = positions_seen.get(p_info.get('position', 0), 0) + 1
    if not any(count > 1 for count in positions_seen.values()):
        return candidates  # no aliases — nothing to re-order

    mmu = None
    try:
        mmu = prusalink_api.get_printer_mmu_flag(filabridge_url, printer_name)
    except Exception:
        mmu = None
    if mmu is None:
        return candidates  # can't tell which is active — keep insertion order

    def _sort_key(item):
        loc_id = str(item[0]).upper()
        # Preferred alias sorts first (0), non-preferred second (1).
        if mmu:
            return (0 if loc_id.endswith('-M1') else 1, loc_id)
        return (0 if loc_id.endswith('-M0') else 1, loc_id)

    return sorted(candidates, key=_sort_key)


# --- REPLACED: Multi-Spool Logic instead of Multi-Color ---
@app.route('/api/get_multi_spool_filaments', methods=['GET'])
def api_get_multi_spool_filaments():
    # Group 70.4 (b): the spool list is read strictly. One FCC couldn't read answered
    # [] and the page said "No Multi-Spool Filaments Found", the words of a good read
    # that found none; it now answers 502 {read_ok: false, error} and the page says
    # it couldn't look. A good read still answers the bare list.
    all_spools, why = spoolman_api.read_spool_list()
    if all_spools is None:
        state.logger.warning(f"Multi-Spool: couldn't read the spool list from Spoolman: {why}")
        return jsonify({"read_ok": False, "error": why}), 502
    try:
        
        # 2. Group by Filament ID
        fil_counts = {}
        fil_spools = {}
        fil_names = {}
        fil_vendors = {}
        
        if isinstance(all_spools, list):
            for s in all_spools:
                # 27.7 — per-spool guard: one malformed entry (missing 'id',
                # or filament/vendor present-but-null) previously raised inside
                # this loop, tripped the blanket except below, and poisoned the
                # WHOLE response to [] — hiding every valid candidate. Skip the
                # bad record (logged) and keep aggregating the rest.
                try:
                    if not isinstance(s, dict) or s.get('archived'): continue # Skip archived
                    fil = s.get('filament') or {}
                    fid = fil.get('id')
                    if not fid: continue

                    if fid not in fil_counts:
                        fil_counts[fid] = 0
                        fil_spools[fid] = []
                        fil_names[fid] = fil.get('name', '')
                        fil_vendors[fid] = (fil.get('vendor') or {}).get('name', '')

                    fil_counts[fid] += 1
                    fil_spools[fid].append(s['id'])
                except Exception as _spool_err:
                    state.logger.error(
                        f"Multi-Spool: skipping malformed spool entry: {_spool_err}")
                    continue
            
        # 3. Filter for > 1
        candidates = []
        for fid, count in fil_counts.items():
            if count > 1:
                # 29.C3 — build the display conditionally instead of
                # f"{v} - {n}".strip(" -"). The old strip ate legitimate
                # leading/trailing hyphens in a vendor/name (e.g. a name
                # "-EOL-" rendered as "EOL"); only the " - " separator should
                # be conditional, never the content.
                vendor = str(fil_vendors.get(fid, '') or '').strip()
                name = str(fil_names.get(fid, '') or '').strip()
                display_name = f"{vendor} - {name}" if (vendor and name) else (vendor or name)
                candidates.append({
                    "id": fid,
                    "display": display_name,
                    "count": count,
                    "spool_ids": fil_spools.get(fid, [])
                })
        
        return jsonify(candidates)
    except Exception as e:
        state.logger.error(f"Multi-Spool Error: {e}")
        return jsonify({"read_ok": False, "error": f"FCC couldn't sort the spool list ({e})"}), 500

# --- NEW ROUTE: Fetch Active Spools for a specific Filament ---
@app.route('/api/spools_by_filament', methods=['GET'])
def api_get_spools_by_filament():
    """Every spool of filament `id` (archived ones too with `allow_archived=true`),
    as a bare list. Group 67.2: a list FCC couldn't read answers 502
    {read_ok: false, error: <words>}, never [] (the filament window said "No
    spools found" with a count of 0, and Delete this filament… lost its "will also
    delete N spools" line), through the one strict per-filament read
    (spoolman_api.read_filament_spools: by `filament.id`, every entry a spool of
    this filament)."""
    fid = str(request.args.get('id') or '').strip()
    allow_archived = request.args.get('allow_archived', 'false').lower() == 'true'
    if not fid:
        return jsonify({"read_ok": False, "error": "No filament was named."}), 400
    spools, why = spoolman_api.read_filament_spools(fid, allow_archived=allow_archived)
    if why:
        if why['kind'] == 'bad_id':
            return jsonify({"read_ok": False, "error": why['words'], "why": why['words']}), 400
        # `why`, the reason alone, for a page that says whose spools itself.
        return jsonify({"read_ok": False, "why": why['words'],
                        "error": f"Couldn't read filament #{fid}'s spools: {why['words']}"}), 502
    return jsonify(spools)


@app.route('/api/backfill_spool_weights/<int:fid>', methods=['POST'])
def api_backfill_spool_weights(fid):
    """Backfill spool_weight on historical spools that saved as 0 before the
    inheritance chain landed. Resolves the inheritable empty-spool weight from
    the filament (then its vendor), then PATCHes every spool under this
    filament whose own spool_weight is null or <= 0. Archived spools are
    included so old empty-weight references stay accurate.
    """
    try:
        # Group 67.1: only Spoolman's 404 is "not found"; a read that reached no
        # filament says so, before anything else is read or written.
        spoolman_api.forget_read_outcomes()
        fil = spoolman_api.get_filament(fid)
        if not fil:
            if spoolman_api.couldnt_read('filament', fid):
                return jsonify({"success": False,
                                "msg": f"Couldn't read filament #{fid} from Spoolman, so no spool was changed. "
                                       "Try again in a moment."}), 502
            return jsonify({"success": False, "msg": f"Filament #{fid} not found."}), 404

        def _positive(v):
            try: return v is not None and float(v) > 0
            except (TypeError, ValueError): return False

        fil_wt = fil.get('spool_weight')
        vendor_wt = (fil.get('vendor') or {}).get('empty_spool_weight')

        if _positive(fil_wt):
            target = float(fil_wt); source = 'filament'
        elif _positive(vendor_wt):
            target = float(vendor_wt); source = 'vendor'
        else:
            return jsonify({
                "success": False,
                "msg": "No inheritable empty-spool weight on this filament or its vendor — set one on the filament or the vendor first."
            }), 400

        # Group 67.2: the one strict per-filament read (by `filament.id`, never the
        # deprecated `filament_id` alias, which Spoolman answers with every spool once
        # it stops knowing it; every entry a spool of this filament), so this writes
        # to no other filament's spool and a list FCC couldn't read writes nothing.
        spools, why = spoolman_api.read_filament_spools(fid, allow_archived=True)
        if why:
            return jsonify({"success": False,
                            "msg": (f"Couldn't list filament #{fid}'s spools: {why['words']} No spool was "
                                    + ("changed; try again in a moment." if why['retry'] else "changed."))}), 502

        updated_ids = []
        skipped = 0
        errors = []
        for sp in spools:
            sid = sp.get('id')
            # 29.N2 — a malformed spool entry with no 'id' (only reachable with
            # malformed Spoolman data) would otherwise PATCH /spool/None. Skip
            # it (logged) rather than issue a nonsense write.
            if not sid:
                state.logger.warning(
                    f"backfill_spool_weights: skipping spool entry with no id: {sp}")
                continue
            sp_wt = sp.get('spool_weight')
            if _positive(sp_wt):
                skipped += 1
                continue
            res = spoolman_api.update_spool(sid, {'spool_weight': target})
            if res:
                updated_ids.append(sid)
            else:
                errors.append(sid)

        return jsonify({
            "success": True,
            "filament_id": fid,
            "target_weight": target,
            "source": source,
            "updated": len(updated_ids),
            "updated_ids": updated_ids,
            "skipped": skipped,
            "errors": errors,
        })
    except Exception as e:
        state.logger.error(f"api_backfill_spool_weights({fid}) failed: {e}")
        return jsonify({"success": False, "msg": str(e)}), 500


@app.route('/api/smart_move', methods=['POST'])
def api_smart_move():
    payload = request.json or {}
    result = logic.perform_smart_move(
        payload.get('location'),
        payload.get('spools'),
        target_slot=payload.get('slot'),
        origin=payload.get('origin', ''),
        # Group 40.0c: "Just store it" sends auto_deploy false.
        auto_deploy=logic.auto_deploy_requested(payload),
        # Group 39.1: the heads whose warning the user saw.
        confirm_active_print=logic.confirmed_heads(payload),
        # Group 40.0c: the heads whose "already running another spool" warning
        # the user saw.
        confirmed_fed_heads=logic.confirmed_fed_heads_from(payload),
        # Group 40.0e: the slot an earlier answer picked (its target_slot), kept
        # only while it is still free.
        picked_slot=payload.get('picked_slot'),
        # Group 40.3: the feed the question named; a re-pointed slot asks again.
        expected_feed=logic.expected_feed_from(payload),
        # Group 40.3 review: heads the page saw printing still count when the
        # move's own probe can't reach their printer.
        seen_printing=logic.seen_printing_from(payload),
        # Swap option C: the slot picker's Swap files the slot's old spool back
        # where it sat before and puts it in the scan buffer (`to_buffer`).
        swap_out=logic.swap_requested(payload),
        # Group 40.5: the Printer picker names where a spool put on a head came
        # from ("No box" = ''); absent, the engine's silent 13.6 rule.
        record_source=logic.record_source_from(payload),
        # Group 51.6 / 51.7: what the picker showed on the head picked, and in
        # the slot chosen for Swap / Overwrite.
        expected_residents=logic.expected_residents_from(payload),
        expected_occupant=logic.expected_occupant_from(payload),
    )
    stale = logic.stale_fed_refusal(payload, result) or logic.stale_confirm_refusal(payload, result)
    if stale:
        return jsonify({"status": "error", "msg": stale, "stale_page": True})
    return jsonify(result)


_WRITE_EPS = 0.005   # grams: two used_weight readings this close are the same value


def _spool_read(sid):
    """get_spool, with Spoolman's 404 body read as missing: get_spool returns the
    parsed body whatever the status, and a missing id answers a truthy
    {"message": ...}. None when the spool can't be read."""
    spool = spoolman_api.get_spool(sid)
    return spool if isinstance(spool, dict) and spool.get('id') is not None else None


# Group 72 (Derek, 2026-12-27: "we really should include the name and the swatch color as well
# instead of just only referencing the spool id"): the charge's log lines and the review card
# name each spool they speak of.
_SPOOL_NO = re.compile(r"(?<!\w)#(\d+)\b")


def _name_of(spool):
    """{"42": {name, color, color_direction}} for one spool's record; {} with no name to say."""
    ref = spoolman_api.spool_ref(spool)
    return {str(ref["id"]): {k: ref[k] for k in ("name", "color", "color_direction")}} if ref.get("name") else {}


def _spool_names(sids):
    """_name_of for each of `sids` FCC can read; one it can't stays a number. One read of the
    spool list (a step's own, inside a block that shares it), and one more for a spool that
    isn't on it, an archived one. Never raises."""
    out = {}
    try:
        wanted = sorted({str(s) for s in sids if str(s).isdigit()})
        if wanted:
            with spoolman_api.one_spool_list_read() as read:
                if read.spools() is not None:
                    for sid in wanted:
                        out.update(_name_of(read.record(sid) or _spool_read(sid)))
    except Exception as e:
        state.logger.debug(f"the spools' names skipped: {e}")
    return out


def charged_midway(rec):
    """What a completion given up in the middle of its charge had charged, for its line (Group 72):
    " #42 … was charged 30.1g; #229 … and #243 … weren't charged: weigh the ones this print used.".
    By FCC's own record of its charges since this one began, which no weighing or other print is in,
    and which is there while Spoolman isn't (a power cut); else by what the spool's used weight moved
    since `rec` (its queue record) read it, for a charge FCC was stopped before noting. A spool weighed
    since the print was done with it isn't named: the scale counted it. '' when FCC can't tell. Never
    raises."""
    try:
        began, end = float(rec["charging_since"]) - 0.001, rec.get('end_heads') or {}
        was = {str(ev['from_sid']): (ev.get('from_used'), ev.get('from_used_at'), ev.get('at'))
               for ev in rec.get('swap_log') or []}
        for head in end.get('heads') or []:
            for sid, used in (head.get('used') or {}).items():
                was[str(sid)] = (used, _end_epoch(end), _end_epoch(end))
        took, left, names, unsure = [], [], {}, False
        for sid, (used, at, done) in sorted(was.items(), key=lambda kv: int(kv[0])):
            if weigh_stamps.weighed_after(sid, done):
                continue
            grams, spool = weigh_stamps.charges_after(sid, began), _spool_read(sid)
            if spool:
                names.update(_name_of(spool))
            if grams <= 0.05 and spool and used is not None:
                grams = float(spool.get('used_weight') or 0) - float(used) - weigh_stamps.charged_after(sid, at)
            elif grams <= 0.05:
                unsure = True
            took.append(f"#{sid} was charged {grams:.1f}g") if grams > 0.05 else left.append(f"#{sid}")
        if not took and not left:
            return ""
        verb = f"{'was' if len(left) == 1 else 'were'}n't charged{', as far as FCC can tell' if unsure else ''}"
        rest = f"{_and_list(left)} {verb}: weigh the ones this print used" if left else "weigh them to be sure"
        return " " + _named("; ".join(took + [rest]), names) + "."
    except Exception:
        return ""


def _name_spools_on(record):
    """Keep on a card the names of the spools its rows, lines, heads and words speak of
    (`spool_names`, _spool_names'; the page draws them, cancel_review.js's `named`): read as
    the card is made or changed, never at each read of the list. Returns them."""
    found, have = set(), dict(record.get("spool_names") or {})

    def look(x, key=None):
        if isinstance(x, dict):
            for k, v in x.items():
                look(v, k)
        elif isinstance(x, (list, tuple)):
            for v in x:
                look(v, key)
        elif key in ("sid", "sids", "archived_sids"):
            found.add(str(x))
        elif isinstance(x, str) and key != "display":
            found.update(_SPOOL_NO.findall(x))
    for part in ("spools", "unresolved_sets", "unresolved_notes", "row_notes", "shortfall_causes",
                 "heads_at_end", "asks_because"):
        look(record.get(part))
    have.update(_spool_names(found - set(have)))
    if have:
        record["spool_names"] = have
    return have


def _named(words, names):
    """An Activity Log line's `words`, their outside text escaped already, each "#42" that
    `names` knows drawn as the spool's swatch, number and name. A print's file name stays out
    of `words`: it can hold a "#42" of its own."""
    return state.name_spools(words, names or {}, escaped=True)


# One charge of a spool at a time (hotfix 2026-11-11, review): a deduct reads the
# spool's used weight and writes used + grams, an absolute value, so two charges of
# one spool on two threads that both read the same weight lose one of them. Since
# scope C each queued print is computed on a thread of its own, and a review's Apply
# runs on a request thread. Held around one spool's read, compute and write, never
# across spools, so no thread ever holds two of these. Since Group 64.2 (1) it is
# spoolman_api.spool_lock, which FCC's own weight saves take too (the weigh
# screens, Edit Spool, Prusament's apply-weights), so a save never lands between a
# charge's read and its write.


def _spool_lock(sid):
    """The lock a deduct of spool `sid` holds from its read to its write."""
    return spoolman_api.spool_lock(sid)


def _write_landed(sid, new_used):
    """Group 43.6 — whether a used_weight write that REPORTED failure landed
    anyway. update_spool's timeout is a read timeout, so a Spoolman that
    committed the PATCH but answered slowly reads as a rejection. Re-read: True
    when the spool now sits at `new_used`."""
    check = _spool_read(sid)
    try:
        return check is not None and abs(float(check.get('used_weight', 0) or 0) - new_used) <= _WRITE_EPS
    except (TypeError, ValueError):
        return False


def _deduct_payload(spool, new_used):
    """The used_weight write for a deduct. An archived spool is sent
    `archived: True`: update_spool's auto-unarchive treats any write that leaves
    remaining > 0 as a refill, and a charge is not one (its explicit key wins).
    It is also sent its own location (Group 43.2: "it stays archived and doesn't
    move"): a charge that empties a spool archived by hand, still in its box slot,
    would otherwise run the auto-archive's unassign and clear its slot."""
    payload = {"used_weight": new_used}
    if spool.get('archived'):
        payload["archived"] = True
        payload["location"] = spool.get('location') or ""
    return payload


def _charge_spool(printer_name, toolhead, position, sid, share, failed_out=None):
    """Charge spool `sid` its share of a print, on `toolhead`: the one place an automatic
    charge writes a spool's used weight (_apply_usage_to_printer's plain heads, and each
    spool of a head split at its answered swaps, Group 72). Its read, compute and write hold
    the spool's lock. `share(used weight just read, sid)` says, under that lock, (the grams
    to charge, the line's words for them, the info Decision 1 holds the spool with or None).
    Returns (detail, held): what it charged, for the ledger, a card and the low-stock check,
    or None (a spool FCC can't read, nothing to charge, a write that failed: that is said
    here, and `failed_out` gets the attempt); and that info, naming the head."""
    head = str(toolhead).upper()
    with _spool_lock(sid):
        spool_data = _spool_read(sid)
        if not spool_data:
            return None, None
        used = float(spool_data.get('used_weight', 0) or 0)
        grams, label, held = share(used, sid)
        if not grams > 0:
            return None, None
        ref = spoolman_api.spool_ref(spool_data)
        color = ref.get('color') or '888888'
        if held is not None:
            return None, dict(held, toolhead=head)
        # Derek (2026-12-27): a line that names a spool says its name beside its number, its
        # swatch in front.
        who = _esc(ref.get('display') or f"#{sid}")
        # 43.1 — clamp against the EFFECTIVE capacity: the spool's own
        # initial_weight, else its filament's net weight (how Spoolman
        # computes remaining_weight). This read `initial_weight or 0`, so an
        # inherit-weight spool recorded 0 g applied while update_spool —
        # which caps only an OWN initial_weight — charged it in full: a
        # wrong ledger today, a double-deduct once a shortfall is
        # recoverable (43.2). The write is clamped to the same capacity,
        # so the spool absorbs exactly what the ledger records.
        capacity = spoolman_api.effective_initial_weight(spool_data)
        if capacity is None:
            # Neither the spool nor its filament has a weight: the
            # remaining is unknown. Charge as before and record it all.
            remaining = new_remaining = None
            actual_g = float(grams)
        else:
            remaining = max(0.0, capacity - used)
            actual_g = min(float(grams), remaining)
            new_remaining = max(0.0, remaining - actual_g)
        new_used = used + actual_g
        sent_at = time.time()
        ok = bool(spoolman_api.update_spool(sid, _deduct_payload(spool_data, new_used)))
        if not ok:
            err = spoolman_api.LAST_SPOOLMAN_ERROR or "unknown error"
            # 43.6 — a reported failure may have landed. Counting it as
            # failed stashed a no_spool review whose picker then offered
            # this very spool: a second charge.
            if _write_landed(sid, new_used):
                ok = True
                state.add_log_entry(
                    f"⚠️ {printer_name} {head}: Spoolman reported an error for {who} ({_esc(err)}), but the "
                    f"write landed — counted once.", "WARNING", color)
        if ok:
            weigh_stamps.note_charge(sid, actual_g, at=sent_at)
            # Record the ACTUALLY-absorbed grams so the ledger and the
            # callers' shortfall math reflect reality — else an
            # over-capacity deduct reads as fully applied and the gap is
            # silently lost (the clamp the partial-confirm loop also guards).
            if capacity is None:
                tail = (f"[no known capacity — neither the spool nor its filament has a "
                        f"weight; {new_used:.1f}g used so far]")
            else:
                tail = f"[{remaining:.1f}g at start ➔ {new_remaining:.1f}g remaining]"
            # 43.5 — name the printer and toolhead: with several printers
            # and heads, "Auto-deducted 7.4g from Spool #96" didn't say where.
            state.add_log_entry(
                f"✔️ {printer_name} {head}: auto-deducted {actual_g:.1f}g from {who} ({_esc(label)}) {tail}",
                "SUCCESS", color)
            return {"sid": sid, "grams": actual_g, "remaining": new_remaining,
                    "toolhead": head, "position": position,
                    # Group 69's review (B1): the spool as read under its
                    # lock, before this charge. Since the 2026-11-11 hotfix a
                    # completion charges the print-end spool wherever it is
                    # now: archived by hand, or at ❓ Unknown, it was no
                    # stock, and one the charge empties leaves Unknown.
                    "was_archived": bool(spool_data.get('archived')),
                    "was_lost": stock_report.lost(spool_data)}, None
        state.add_log_entry(
            f"❌ {printer_name} {head}: failed to auto-deduct from {who}: {_esc(err)}", "ERROR", color)
        if failed_out is not None:
            # 43.2 — the attempt, for the uncharged-grams card: a write
            # that reported failure may still have landed (the re-read
            # just above couldn't confirm either way), so the card
            # carries it as a 43.6-stamped row and its Apply checks
            # before charging, never a plain pick that charges twice.
            failed_out.append({
                "sid": sid, "toolhead": head, "position": position,
                "grams": round(actual_g, 2),
                "attempt_used_before": round(used, 2), "attempt_used_after": round(new_used, 2),
                # Group 51 review (engine-4): whether the spool was
                # stock before the attempt (the write archives it at 0 g).
                "attempt_was_archived": bool(spool_data.get('archived')),
                # Group 64 fix review (FS4): when the write was sent, so a
                # later Apply that finds it landed notes it as FCC's own
                # charge from then (weigh_stamps.note_charge).
                "attempt_sent_at": sent_at,
                "remaining_before": None if remaining is None else round(remaining, 1),
                "remaining_after": None if new_remaining is None else round(new_remaining, 1),
                "display": ref.get('display') or f"#{sid}", "color": color,
            })
        return None, None


@_sharing_one_list_read
def _apply_usage_to_printer(printer_name, usage_map, fb_url, strategy_label="",
                            active_locs=None, failed_out=None, heads=None, watch=None,
                            held_out=None, splits=None, counted_out=None, short_out=None):
    """Deduct per-toolhead grams from the spools currently mapped to
    `printer_name`'s toolheads. `usage_map` is {toolhead_position: grams}.

    The single canonical deduct loop, shared by the FilaBridge error-recovery
    aggressive parse (full-print estimate) and the cancelled-print PARTIAL
    deduct (prefix-parsed grams). MMU-alias positions (e.g. CORE1-M0 vs
    CORE1-M1 — same position in printer_map) are deduped via
    `processed_positions` so one usage slice isn't applied twice. Within a single
    toolhead, `spoolman_api.select_deduct_targets` drops a stale physical_source
    GHOST in favour of the directly-loaded spool so a leftover ghost trail can't
    double-charge the position (22.4(1)); a genuinely-ambiguous toolhead (2+
    distinct loaded spools, physically impossible at one-spool-per-head) is WARNed
    and SKIPPED — never silently over-deducted — so its grams surface as a
    shortfall the caller can true up (vs the interactive preview, which keeps both
    rows so the reviewer can pick). Writes ONLY `{used_weight}` per the CLAUDE.md
    write-surface contract — never bundles initial_weight/location/extra, so a
    partial deduct can't wipe siblings or silently archive a loaded spool. Surfaces
    LAST_SPOOLMAN_ERROR on rejection.

    `active_locs` may be passed pre-resolved (by a caller that already resolved it,
    e.g. the no_spool confirm) so an MMU printer's info.mmu ordering probe runs ONCE
    instead of per call (22.4(5)); None re-resolves it here.

    Returns (spools_updated, details, known_positions) where details is a list of
    {sid, grams, remaining, toolhead, position} for each successful deduct and
    known_positions is the set of this printer's real toolhead positions — surfaced
    so the caller's shortfall (requested-but-not-applied) excludes orphan tool
    indices, which already got their own WARNING here, instead of double-warning
    them (22.4(3)). `failed_out` (a list), when given, receives each write that
    reported failure and couldn't be confirmed by a re-read, with the attempt's
    used weight before and after (43.2's card turns them into 43.6-stamped rows).

    `heads` (hotfix 2026-11-11) is the print-end read (_capture_print_heads):
    given, each head is charged the spool that was on it when the print ended and
    no head is read again (a spool loaded during the download is never charged).
    Without it, the heads are read now, as before. Either way each spool is read
    through _spool_read (review fix): get_spool hands back Spoolman's body whatever
    the status, so a 5xx's {"message": ...} read as a spool with nothing used, and
    the write set the spool's used weight to this print's grams. A spool FCC can't
    read is charged nothing; its grams go to the caller's shortfall card or
    no_spool review. Each spool's read, compute and write hold _spool_lock(sid).

    `watch` and `held_out` (Group 64 review, S4): the print-end read's used weights
    ({"used": {sid: grams}, "end_at": epoch}, _end_watch) and a dict that receives
    {position: info} for each head this loop leaves uncharged because its spool's
    used weight, read under the lock, isn't the print-end read's plus FCC's own
    charges since (_changed_since_check): a save that landed after the caller's
    Decision 1 check and before this read. Each charge that lands is noted
    (weigh_stamps.note_charge, S1), so a later print's check can tell it from a
    weighing.

    `splits` (Group 72): {position: its parts}, a finished print's heads whose spool
    changed and whose every change was answered at the change (_answered_plan): each of the
    head's spools is charged its own share (_charge_part) in place of the head's whole
    grams to one spool. `counted_out` (a dict) receives {position: grams} a weighing made
    after a spool came off had already counted, charged to nothing and asked of nobody, and
    `short_out` those such a spool used beyond what its record had left (_short_of).
    """
    captured = None
    mmu_shared_at = {}
    if heads is not None:
        captured = {}
        active_locs = []
        for head in heads:
            pos = _norm_pos(head.get('position'))
            if pos not in captured:
                captured[pos] = _head_sids(head)
                active_locs.append((str(head.get('toolhead') or '').upper(), {'position': pos}))
                if head.get('mmu_shared'):
                    mmu_shared_at[pos] = list(head['mmu_shared'])     # Group 64 full review (WD3)
    elif active_locs is None:
        printer_map = locations_db.get_active_printer_map()  # L271 P4 step 2
        active_locs = _resolve_active_locs_for_printer(printer_map, printer_name, fb_url)
    spools_updated = 0
    details = []
    processed_positions = set()
    mmu_ids = None
    for loc_id, p_info in active_locs:
        toolhead_idx = p_info.get('position', 0)
        if toolhead_idx in processed_positions:
            continue
        if toolhead_idx not in usage_map:
            continue
        if toolhead_idx in (splits or {}):
            processed_positions.add(toolhead_idx)
            waits = []
            for part in splits[toolhead_idx]:
                detail, late, counted, short = _charge_part(printer_name, part, strategy_label, watch, failed_out)
                if late is not None:
                    waits.append(late)
                for grams, out in ((counted, counted_out), (short, short_out)):
                    if grams > 0 and out is not None:
                        out[toolhead_idx] = round(out.get(toolhead_idx, 0.0) + grams, 2)
                if detail is not None:
                    spools_updated += 1
                    details.append(detail)
            if waits and held_out is not None:
                # One line a head, for its held spools' shares alone (`line_g`): what another of
                # its spools couldn't take is none of theirs. Of two held, the one FCC can't
                # place asks, and only its grams are filled in.
                asks = next((w for w in waits if not w.get("stamp")), waits[0])
                held_out[toolhead_idx] = dict(asks, line_g=round(sum(w["grams"] for w in waits), 2),
                                              others=[(w["sid"], w["grams"]) for w in waits if w is not asks])
            continue
        weight_used = usage_map[toolhead_idx]
        if captured is not None:
            loc_spools = list(captured.get(toolhead_idx) or [])
        else:
            loc_spools = spoolman_api.get_spools_at_location(loc_id)
        if not loc_spools:
            continue  # try the next alias for this position
        processed_positions.add(toolhead_idx)
        if captured is None:
            # Group 64.6: MMU slots sharing this Position, each holding a
            # spool: FCC can't tell which slot printed, so it charges none of them.
            if mmu_ids is None:
                mmu_ids = _mmu_slot_ids()
            if str(loc_id).upper() in mmu_ids:
                holders = _mmu_slot_holders(active_locs, toolhead_idx, mmu_ids)
                if len(holders) > 1:
                    state.add_log_entry(
                        f"⚠️ {printer_name}: MMU slots {_and_list(h for h, _s in holders)} share Position "
                        f"{toolhead_idx} (T{toolhead_idx}) and each holds a spool, so FCC can't tell which "
                        f"slot printed; {weight_used:.2f}g not deducted. Give each MMU slot its own Position "
                        f"in Settings (slot 1 = Position 0), and weigh the spool to true up.", "WARNING", "ffaa00")
                    continue
        # >1 spool at one toolhead = a stale GHOST + the current load (or two
        # mis-assignments). Resolve to the directly-loaded spool; only fetch the
        # detailed/ghost info in this rare case so the single-spool common path is
        # untouched. 2+ distinct LOADED spools is unresolvable — warn + skip rather
        # than guess (which over-deducts or hits the wrong spool); the grams then
        # show up as a shortfall. (The print-end read already kept the direct
        # spool over a ghost, so two spools there are two loaded spools.)
        if len(loc_spools) > 1:
            if captured is not None:
                ambiguous = True
            else:
                loc_spools, ambiguous = spoolman_api.select_deduct_targets(loc_id)
            if ambiguous and mmu_shared_at.get(toolhead_idx):
                # Group 64 full review (WD3): the print-end read names every sharing
                # slot's spool on the first slot's head; the generic line blamed that
                # slot for holding them all, beside a card saying the slots share one.
                state.add_log_entry(
                    f"⚠️ {printer_name}: MMU slots {_and_list(mmu_shared_at[toolhead_idx])} share Position "
                    f"{toolhead_idx} (T{toolhead_idx}) and each held a spool when the print ended, so FCC can't "
                    f"tell which slot printed; {weight_used:.2f}g not deducted: pick the spool it used on the "
                    f"🛑 Review card, or weigh it to true up. Give each MMU slot its own Position in Settings "
                    f"(slot 1 = Position 0) so FCC can tell next time.", "WARNING", "ffaa00")
                continue
            if ambiguous:
                state.add_log_entry(
                    f"⚠️ {printer_name}: toolhead {str(loc_id).upper()} has "
                    f"{len(loc_spools)} spools assigned (sids {sorted(loc_spools)}) — "
                    f"can't tell which is loaded; {weight_used:.2f}g not deducted, "
                    f"weigh the spool to true up.", "WARNING", "ffaa00")
                continue
        def share(used, spool_id):
            # Group 64 review (S4): Decision 1 again, under the lock. A save that landed
            # after deduct_completed_print's check and before this read holds the head as
            # that check would have.
            late = _changed_since_check(watch, spool_id, used) if held_out is not None else None
            return weight_used, strategy_label or "Auto-deduct", late
        for sid in loc_spools:
            detail, late = _charge_spool(printer_name, loc_id, toolhead_idx, sid, share, failed_out)
            if late is not None:
                held_out[toolhead_idx] = late
            elif detail is not None:
                spools_updated += 1
                details.append(detail)
    # Surface gcode tool indices that don't correspond to ANY of this printer's
    # toolhead positions (a cross-machine gcode, or a tool↔position mismatch) —
    # those grams can't be deducted, so make the loss visible instead of
    # silently dropping it. (A position that exists but has no spool loaded is
    # benign and not flagged here.)
    known_positions = {p_info.get('position', 0) for _, p_info in active_locs}
    orphaned = {t: g for t, g in usage_map.items()
                if t not in known_positions and g > 0}
    if orphaned:
        lost = round(sum(orphaned.values()), 2)
        state.add_log_entry(
            f"⚠️ {printer_name}: {lost:.2f}g on tool index(es) {sorted(orphaned)} "
            f"map to no toolhead position on this printer — not deducted "
            f"(weigh the spool if this looks wrong).", "WARNING", "ffaa00")
    return spools_updated, details, known_positions


def _toolheads_charged(details):
    """`[RCOI-2, RCOI-4]`: the heads a deduct charged, in the order it charged
    them, for the summary log lines (43.5). '' when no detail names a head."""
    heads = []
    for d in details or []:
        th = d.get('toolhead')
        if th and th not in heads:
            heads.append(th)
    return f" [{', '.join(heads)}]" if heads else ""


def _record_applied_deduct(printer_name, job_id, *, filename, scale, details,
                           usage_map, known_positions=None, confirmed=False,
                           fb_url=None, active_locs=None, failed=None, read_heads=False,
                           heads=None, heads_source=None, heads_read_at=None, held=None,
                           lost_contact=None, seen_by_head=None, counted=None, short=None, on_since=None):
    """Single source of truth for the tail of an auto-applied deduct: record the
    ACTUALLY-applied grams in the exactly-once ledger, then surface any shortfall
    (requested-but-not-applied grams) as a 2dp WARNING so it's never silently lost.
    Returns (applied, shortfall), both rounded to 2dp.

    Erases the drift the auto-apply sites had grown (22.4(2)/(4)):
      • the ledger records APPLIED (sum of `details`), not the requested estimate —
        deduct_cancelled_print used to record sum(usage_map) (the full requested),
        over-stating it and, via the single (printer,job_id) key, blocking an
        unbound position's later recovery; the completed/cancel-review paths already
        recorded applied, so this just aligns the three;
      • the shortfall WARN is 2dp here, matching the `shortfall_g` API field (the
        inline sites logged 1dp).
    `known_positions` (22.4(3)) restricts `requested` to tool indices on a real
    toolhead so an orphan index doesn't double-fire (its own orphan WARNING already
    fired inside _apply_usage_to_printer). None means "all indices are known".

    Group 43.2 — the shortfall is recorded on the ledger entry too, so the record
    alone explains a discrepancy, and a shortfall of at least
    `shortfall_review_min_g` stashes a "<job>#shortfall" review card BEFORE the
    ledger write. A crash between the two leaves the card, which the deduct entry
    points then read as "already deducted" (_shortfall_card_exists), never as a
    job to charge again. `failed` (the apply loop's failed_out) are writes that
    reported failure and couldn't be confirmed by a re-read: the card carries them
    as 43.6-stamped rows, so its Apply checks whether each one landed before
    charging anything. `read_heads` (Group 56.5: the deduct paths pass it) lets
    the card name every head at print end, read now through `active_locs` when
    given; without it the card is built from the deduct's own details. `heads`
    (hotfix 2026-11-11) is the card's heads from the print-end read, so nothing is
    read: the card names the heads as they were when the print ended, and says
    where they were read (`heads_source`, `heads_read_at`). An id-less
    job gets no card (its key couldn't be told apart from the next id-less one),
    only the WARNING.

    `held` (Group 64, Decision 1; _weighed_since_end's {position: info}): heads whose
    spool changed weight after the print ended and that the apply left uncharged.
    Their grams always open the card (whatever `shortfall_review_min_g` says: a
    held head is a question, not a rounding), each line filled in with 0 g when
    FCC weighed the spool after the end, else with the print's grams, and each held
    head gets its own loud WARNING line.

    `lost_contact` (Group 65 fix review 4, RY1): a finish FCC saw only after it lost
    sight of the print. The card keeps it, so a pick there of a spool FCC weighed while
    it couldn't see the print is held at its Apply, as a cancel's card holds one.

    `counted` (Group 72): grams no spool was charged because the scale had counted them
    already (a spool weighed after it came off its head), kept on the ledger entry. `short`:
    those a spool that came off used beyond its record, said and kept there too (_short_of).

    NOT for the api_cancel_deduct_confirm per-sid loop — that deducts user-chosen
    grams (no requested/usage_map concept), so a shortfall is meaningless there."""
    applied = round(sum(d['grams'] for d in details), 2)
    if known_positions is None:
        requested = round(sum(usage_map.values()), 2)
    else:
        requested = round(sum(g for t, g in usage_map.items()
                              if t in known_positions), 2)
    shortfall = round(max(0.0, requested - applied), 2)
    card = None
    if shortfall > 0.05 and (held or shortfall >= _shortfall_review_min_g()) \
            and not print_deduct_ledger._is_blank_job(job_id):
        uncharged = _uncharged_by_position(usage_map, details, known_positions)
        if uncharged:
            try:
                card = _stash_shortfall_review(
                    printer_name, job_id, filename=filename, scale=scale, uncharged=uncharged,
                    details=details, failed=failed, fb_url=fb_url, active_locs=active_locs,
                    read_heads=read_heads,
                    **_given(heads=heads, heads_source=heads_source, heads_read_at=heads_read_at,
                             held=held or None, lost_contact=lost_contact or None,
                             seen_by_head=seen_by_head or None, on_since=on_since))
            except Exception as e:
                # The spools are already charged: the ledger write below must still
                # happen, or the job is deducted again on the next retry.
                state.add_log_entry(
                    f"❌ {printer_name}: couldn't open a review card for {shortfall:.2f}g of "
                    f"'{_esc(filename)}' that no spool took ({_esc(e)}) — weigh the spools to true up.",
                    "ERROR", "ff4444")
    extra = {"confirmed": True} if confirmed else {}
    if shortfall > 0.05:
        extra["shortfall"] = shortfall
    if counted:
        extra["counted"] = counted
    if short:
        extra["short"] = short
    print_deduct_ledger.record_deduct(printer_name, job_id, filename=filename,
                                      scale=scale, grams=applied, **extra)
    if card is not None:
        held_lines = {str(_norm_pos(p)) for p in (held or {})}
        lines_now, names = card.get("unresolved_usage") or {}, card.get("spool_names")
        for pos, info in sorted((held or {}).items(), key=lambda kv: str(kv[0])):
            # Decision 1: each held head says it loudly, with what FCC filled in.
            grams = float(lines_now.get(str(_norm_pos(pos))) or 0)
            # In the card's own words.
            cause = (card.get("shortfall_causes") or {}).get(str(_norm_pos(pos))) or {}
            words = cause.get("words") or _weighed_words(info, grams)
            if cause.get("known_order", bool(info.get("stamp"))):
                tail = ("FCC charged nothing to it and put 0 g on its 🛑 Review card: type the "
                        "grams there only if that weighing came before the print.")
            else:
                tail = ("FCC charged nothing to it yet: the grams wait on its 🛑 Review card, "
                        "filled in. Check them before you Apply, or this print may be counted twice.")
            state.add_log_entry(
                f"⚠️ {printer_name}: {_named(words, names)} ('{_esc(filename)}'). {tail}",
                "WARNING", "ffaa00",
                meta={"type": "cancel_deduct_pending", "printer_name": printer_name,
                      "job_id": card["job_id"]})
        open_line, rows = any(line not in held_lines for line in lines_now), card.get("spools") or []
        if open_line or rows:
            # Group 64 full review (WD5): the grams of the lines this line names; a held
            # head's grams are said by its own line above, which says not to charge them.
            held_g = sum(float(lines_now.get(line) or 0) + float(c.get("to_none_g") or 0) for line, c in
                         ((line, (card.get("shortfall_causes") or {}).get(line) or {}) for line in held_lines))
            other_g = round(max(0.0, shortfall - held_g), 2)
            # Rows alone name their own spools: nothing to pick, only to try again.
            do = "pick the spool that took it" if open_line else f"Apply {'it' if len(rows) == 1 else 'them'} again"
            state.add_log_entry(
                f"⚠️ {printer_name}: {other_g:.2f}g of '{_esc(filename)}' wasn't deducted "
                f"({_named(_shortfall_reasons(card, skip=held_lines), names)}) — {do} in 🛑 Review, or Discard.",
                "WARNING", "ffaa00",
                meta={"type": "cancel_deduct_pending", "printer_name": printer_name,
                      "job_id": card["job_id"]})
    elif shortfall > 0.05:
        state.add_log_entry(
            f"⚠️ {printer_name}: {shortfall:.2f}g of '{_esc(filename)}' wasn't deducted "
            f"(no bound spool, a failed write, or a near-empty spool) — weigh that "
            f"spool to true up.", "WARNING", "ffaa00")
    # Group 49.2b: one Activity Log warning per filament this print took under
    # the low-stock line (or out of stock). Only after the ledger write, so a
    # crash here can never re-run the deduct; off-thread and wrapped, so it can
    # never raise into, delay or change the deduct.
    try:
        stock_report.check_after_deduct(details)
    except Exception as e:
        state.logger.debug(f"49.2b low-stock check skipped for {printer_name} job {job_id}: {e}")
    return applied, shortfall


def _shortfall_review_min_g():
    """Group 43.2 — the smallest uncharged remainder that opens a review card
    (config `shortfall_review_min_g`, default 1.0 g). A 0.06 g card trains you to
    Discard without reading, which is how jobs 1105/1106 got dismissed; the log
    line's 0.05 g floor still applies underneath."""
    try:
        cfg = config_loader.load_config() or {}
        v = float(cfg.get('shortfall_review_min_g', 1.0))
    except Exception:
        return 1.0
    return v if math.isfinite(v) and v >= 0 else 1.0


def _shortfall_key(job_id):
    """Group 43.2 — the review and ledger key of a job's shortfall card. Both
    stores key on f"{printer}::{job_id}" and never parse the id, so the job's own
    ledger entry (written moments later) can't block the card, and the real-id
    poppers can never touch it."""
    return f"{job_id}#shortfall"


def _shortfall_card_exists(printer_name, job_id, filename, scale):
    """Group 43.2 — True when this job's uncharged-grams card exists (pending or
    settled) although the job itself has no ledger entry. The card is stashed
    after the job's spool writes and just before its ledger write, so this means a
    crash came between the two, and running the deduct again (a deferred-fetch
    retry, a restart's recovery) would charge every spool twice. Record the
    missing entry instead and report the job as done."""
    if print_deduct_ledger._is_blank_job(job_id):
        return False
    key = _shortfall_key(job_id)
    if not (print_deduct_ledger.was_deducted(printer_name, key)
            or cancel_review_store.has_pending(printer_name, key)):
        return False
    print_deduct_ledger.record_deduct(printer_name, job_id, filename=filename, scale=scale,
                                      recovered=True)
    state.add_log_entry(
        f"⚠️ {printer_name}: '{_esc(filename)}' was already deducted — its uncharged-grams card "
        f"exists but the job's ledger entry was missing (a restart mid-deduct?), so nothing "
        f"was charged again.", "WARNING", "ffaa00")
    return True


def _uncharged_by_position(usage_map, details, known_positions=None):
    """Group 43.2 — {position(str): grams} a deduct didn't charge, per head: what
    the print asked of the head minus what its spool took. None when a detail
    names no head position (it can't be attributed to a head), so no card is built
    from a guess."""
    took = {}
    for d in details or []:
        if d.get('position') is None:
            return None
        p = _norm_pos(d['position'])
        took[p] = took.get(p, 0.0) + float(d.get('grams') or 0)
    known = None if known_positions is None else {_norm_pos(p) for p in known_positions}
    out = {}
    for pos, grams in (usage_map or {}).items():
        try:
            g = float(grams)
        except (TypeError, ValueError):
            continue
        p = _norm_pos(pos)
        if g <= 0 or (known is not None and p not in known):
            continue
        left = round(g - took.get(p, 0.0), 2)
        if left > 0.05:
            out[str(p)] = left
    return out


@_sharing_one_list_read
def _stash_shortfall_review(printer_name, job_id, *, filename, scale, uncharged, details=(),
                            failed=(), fb_url=None, active_locs=None, heads=None,
                            read_heads=False, heads_source=None, heads_read_at=None, held=None,
                            picked=False, lost_contact=None, seen_by_head=None, on_since=None):
    """Group 43.2 — stash a review card for grams a deduct couldn't charge (a
    spool's record ran out, a head had no spool or two, a write failed), so they
    can still be placed: job 1104's 27.12 g went to no spool after #99's record
    hit 0 g and the printer carried on from the spool joined to it. Keyed
    "<job>#shortfall", with a revision (`rev`) that every Apply must quote.

    Each head's line names the spool that was on it when FCC logged the print,
    taken from the deduct's own details, because the auto-archive has already
    moved a run-out spool off its head; the other heads at that moment are there
    for the picker (the joined spool among them). `heads` is that snapshot when
    the caller has it, else it's read now when `read_heads` says so (Group 56.5:
    an explicit flag; it was keyed on `fb_url` being passed). A write
    that reported failure (`failed`) may have landed, so it rides as a 43.6-stamped
    row whose Apply checks before charging, and its grams come off its line.
    A head entry from the print-end read (hotfix 2026-11-11) carries `sids`, the
    spools it held then: a line's cause is read from them, with no read of the
    heads now, and `heads_source` / `heads_read_at` say where they were read.
    `held` (Group 64, Decision 1): heads the deduct left uncharged because their
    spool changed weight after the print ended. Each one's line has the cause
    "weighed" (its spool pre-picked, the words in `words`) and a filled-in figure in
    `shortfall_prefill`: 0 g when FCC weighed the spool after the end (the scale
    counted the print already), else the print's grams.
    `picked` (the card Apply's path): `details` are spools picked on a card, so a
    spool the card doesn't list yet is offered as picked there, never as the spool
    on the head (64.2 (7)).
    `lost_contact` (Group 65 fix review 4, RY1): kept on the card when the print's end
    was seen only after FCC lost sight of it, so its Apply holds a pick of a spool FCC
    weighed meanwhile (_held_unseen).
    `on_since` (_on_since): kept for its Apply, as every card with a line to pick on keeps it.
    Returns the record, or None when the card exists, was settled, or would be
    empty."""
    key = _shortfall_key(job_id)
    if print_deduct_ledger.was_deducted(printer_name, key) or \
            cancel_review_store.has_pending(printer_name, key):
        return None
    lines = dict(uncharged)
    if heads is None:
        heads = (_heads_snapshot(printer_name, fb_url, active_locs=active_locs)
                 if read_heads else [])
    heads = [dict(h) for h in heads or []]
    by_line = {}
    for h in heads:
        by_line.setdefault(str(_norm_pos(h.get('position'))), h)

    def _mark(line, toolhead, sid, archived):
        # Round 2 (R3): the entry that already names this spool on this head (a
        # card from the print-end read offers every spool the head had), so a
        # split's run-out spool never takes over the head's own entry: that hid
        # the spool on the head when the print ended from the card's picker.
        same = next((h for h in heads if sid is not None and str(h.get('sid')) == str(sid)
                     and str(_norm_pos(h.get('position'))) == line), None)
        if same is not None:
            same["archived"] = bool(archived)
            return
        own = by_line.get(line)
        if own is not None and sid is not None and isinstance(own.get('sids'), list) \
                and any(str(s) == str(sid) for s in own['sids']):
            # 64.2 (8): a spool the head's entry names among several gets its own
            # "ran out, archived" mark (`archived_sids`), never the whole entry's.
            if archived:
                marks = own.setdefault("archived_sids", [])
                if not any(str(m) == str(sid) for m in marks):
                    marks.append(sid)
            return
        # 64.2 (7): the head's own entry is never written over (an older card, the
        # automatic path, a #id pick that ran short all overwrote it, and the spool
        # on the head when the print ended went from the picker): the spool is
        # offered beside it, as charged from the head (`when` "end") or as picked on
        # a card ("picked"), whose words the picker reads.
        entry = {"toolhead": toolhead, "position": _norm_pos(line), "sid": sid,
                 "archived": bool(archived), "when": "picked" if picked else "end"}
        heads.append(entry)
        if own is None:
            by_line[line] = entry

    rows, unconfirmed = [], {}
    for f in failed or []:
        line = str(_norm_pos(f.get('position')))
        row = {k: f.get(k) for k in ("sid", "toolhead", "position", "grams", "attempt_used_before",
                                     "attempt_used_after", "attempt_was_archived", "attempt_sent_at",
                                     "remaining_before", "remaining_after", "display", "color")}
        row["ambiguous"] = False
        # Group 72: a split head's spool FCC couldn't read was never written to.
        row["unread" if f.get("unread") else "unconfirmed_write"] = True
        rows.append(row)
        if not f.get("unread") and not f.get("short"):      # `short`: said already, as below
            unconfirmed[line] = f
        if line in lines:
            left = round(lines[line] - float(f.get('grams') or 0), 2)
            if left > 0.05:
                lines[line] = left
            else:
                del lines[line]
        _mark(line, f.get('toolhead'), f.get('sid'), False)
    charged, more = {}, {}

    def _emptied(d):
        # `short`: a line has said what its record couldn't take (_short_of), so this card doesn't ask about it.
        return d.get('remaining') is not None and float(d.get('remaining') or 0) <= 0.0 and not d.get('short')
    # Group 72: the emptied ones first. Of a head's several spools the one whose record hit
    # 0 g couldn't take its share; the first charged named another as the cause.
    for d in sorted(details or [], key=lambda d: not _emptied(d)):
        line = str(_norm_pos(d.get('position')))
        if line in charged:
            more.setdefault(line, []).append(d)
        else:
            charged[line] = d
    causes = {}
    held_by_line = {str(_norm_pos(p)): info for p, info in (held or {}).items()}
    prefill = {}
    for line in lines:
        info = held_by_line.get(line)
        if info is not None:
            stamp = info.get("stamp") or {}
            more_words = ""
            if info.get("line_g") is not None:
                # Group 72: a head split at its answered swaps.
                rest = round(float(lines[line] or 0) - info["line_g"], 2)
                lines[line] = min(float(lines[line] or 0), info["line_g"])
                dry = _and_list(f"#{d.get('sid')}'s" for d in
                                ([charged[line]] if line in charged else []) + more.get(line, []) if _emptied(d))
                more_words = "".join(f"; {g:.2f} g of the line are #{s}'s, held too" for s, g in info["others"])
                if rest > 0.05:
                    more_words += (f"; {rest:.2f} g more went to no spool"
                                   + (f", as {dry} record hit 0 g" if dry else ""))
            own_g = float(info["grams"] if info.get("line_g") is not None else lines[line] or 0)
            causes[line] = {"why": "weighed", "sid": info.get("sid"), "toolhead": info.get("toolhead"),
                            "archived": False, "then": info.get("then"), "now": info.get("now"),
                            "ours": info.get("ours"),
                            "ended": info.get("ended"), "weighed_at": stamp.get("at") or info.get("stamp_at"),
                            "weighed_on": stamp.get("how"), "known_order": bool(stamp),
                            "words": _weighed_words(info, own_g) + more_words}
            if info.get("midway"):
                causes[line]["during"] = True       # weighed while it printed (_weighed_midway)
            if more_words and rest > 0.05:
                causes[line]["to_none_g"] = rest
            prefill[line] = 0.0 if stamp else round(own_g, 2)
            if info.get("unseen_stretch"):
                # Group 65 fix review 3 (RX2 / RX4): weighed while FCC couldn't see the print:
                # what FCC saw printed by then is counted, only the rest filled in.
                grams = round(float(lines[line] or 0), 2)
                seen_g = info.get("seen_g")
                mark, fill = _unseen_mark(info, grams, None if seen_g is None else min(float(seen_g), grams))
                causes[line].update(words=mark["words"], known_order=mark["known_order"],
                                    **{k: True for k in ("unseen", "seen") if mark.get(k)})
                prefill[line] = fill
            _mark(line, info.get("toolhead"), info.get("sid"), False)
            continue
        d = charged.get(line)
        if d is not None and not _emptied(d) and line in unconfirmed:
            d = None        # what is left is the failed write's own (below)
        if d is not None:
            # The head's spool took what its record had left: the record hit 0 g,
            # and the auto-archive took the spool off the head. (FCC can't tell a
            # real runout from a record that was off: the card says "record".)
            emptied = _emptied(d)
            causes[line] = {"why": "ran_out" if emptied else "too_little" if picked else "not_charged",
                            "sid": d.get('sid'), "toolhead": d.get('toolhead'), "archived": bool(emptied)}
            _mark(line, d.get('toolhead'), d.get('sid'), emptied)
            # Round 2 (R3): the head's other spools that were emptied too (a head
            # split at its swaps, where more than one couldn't take its stretch).
            others = [x for x in more.get(line, []) if _emptied(x) or picked and not emptied]
            if others and (emptied or picked):
                causes[line]["sids"] = [d.get('sid')] + [x.get('sid') for x in others]
                for x in others:
                    _mark(line, x.get('toolhead'), x.get('sid'), emptied)
            continue
        f = unconfirmed.get(line)
        if f is not None:
            # What a head's unconfirmed write couldn't have covered: its record
            # would have hit 0 g. No pre-pick (the row above checks the write).
            causes[line] = {"why": "ran_out", "sid": f.get('sid'), "toolhead": f.get('toolhead'),
                            "archived": True}
            continue
        head = by_line.get(line)
        sid = head.get('sid') if head else None
        cause = {"why": "not_charged", "sid": sid,
                 "toolhead": head.get('toolhead') if head else None, "archived": False}
        if head and sid is None and head.get('toolhead'):
            at_end = head.get('sids') if isinstance(head.get('sids'), list) else None
            if at_end is not None:
                # The print-end read: what the head held when the print ended.
                n = len(at_end)
            else:
                try:
                    n = len(spoolman_api.get_spools_at_location(head['toolhead']) or [])
                except Exception:
                    n = None
            if n == 0:
                cause["why"] = "no_spool"
            elif n and n > 1:
                # The apply loop skipped a head holding two spools: offer both.
                cause["why"] = "two_spools"
                if at_end is not None:
                    # Its entry already names both, which the card's picker offers.
                    cause["sids"] = [int(s) for s in at_end]
                    if head.get('mmu_shared'):
                        cause["mmu_shared"] = list(head['mmu_shared'])     # Group 64.6
                else:
                    try:
                        loaded, _amb = spoolman_api.select_deduct_targets(head['toolhead'])
                    except Exception:
                        loaded = []
                    cause["sids"] = [int(s) for s in loaded or []]
                    for s in cause["sids"]:
                        heads.append({"toolhead": head['toolhead'], "position": _norm_pos(line),
                                      "sid": s, "archived": False})
        causes[line] = cause
    for d in details or []:
        if d.get('short'):      # its record hit 0 g all the same
            _mark(str(_norm_pos(d.get('position'))), d.get('toolhead'), d.get('sid'), True)
    if not lines and not rows:
        return None
    heads.sort(key=lambda h: (0, h['position']) if isinstance(h.get('position'), int)
               else (1, str(h.get('position'))))
    record = {
        "printer_name": printer_name,
        "job_id": key,
        "shortfall_of": str(job_id),
        "filename": filename,
        "progress": float(scale or 0.0),
        "total_grams": round(sum(lines.values()) + sum(float(r.get('grams') or 0) for r in rows), 2),
        "spools": rows,
        "ambiguous": False,
        "kind": "shortfall",
        "rev": 0,
        "unresolved_usage": lines,
        "heads_at_end": heads,
        "shortfall_causes": causes,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    if prefill:
        record["shortfall_prefill"] = prefill
    if lost_contact:
        record["lost_contact"] = lost_contact     # Group 65 fix review 4 (RY1)
    if seen_by_head:
        record["seen_by_head"] = seen_by_head     # Group 65 fix review 5 (RZ1)
    if on_since:
        record["on_since"] = on_since
    if heads_source:
        _say_where_heads_were_read(record, heads_source, heads_read_at)
    _name_spools_on(record)
    cancel_review_store.add_pending(record)
    return record


def _shortfall_reasons(card, skip=()):
    """Group 43.2 — the causes on a shortfall card, for its log line:
    "#99's record hit 0 g on RCOI-1; no spool on RCOI-2". `skip`: lines whose cause
    a line of their own says (Decision 1's held heads)."""
    parts = [f"FCC couldn't read #{r.get('sid')} from Spoolman" if r.get("unread") else
             f"Spoolman didn't confirm #{r.get('sid')}'s write on {r.get('toolhead')}"
             for r in card.get("spools") or [] if r.get("unconfirmed_write") or r.get("unread")]
    for line, c in sorted((card.get("shortfall_causes") or {}).items(),
                          key=lambda kv: (0, int(kv[0])) if str(kv[0]).isdigit() else (1, str(kv[0]))):
        if str(line) in {str(x) for x in skip}:
            continue
        head = c.get("toolhead") or f"T{line}"
        sid = c.get("sid")
        if c.get("why") == "weighed":
            parts.append(f"#{sid} on {head} changed weight after the print ended")
        elif c.get("why") in ("ran_out", "too_little"):
            # Round 2 (R3): every spool of the head whose record hit 0 g.
            ids = c.get("sids") if isinstance(c.get("sids"), list) and len(c.get("sids")) > 1 else None
            did = f"{'hit 0 g' if c.get('why') == 'ran_out' else 'had too little left'} on {head}"
            parts.append(f"the records of {_and_list(f'#{s}' for s in ids)} {did}" if ids
                         else f"#{sid}'s record {did}")
        elif c.get("why") == "no_spool":
            parts.append(f"no spool on {head}")
        elif c.get("why") == "two_spools" and c.get("mmu_shared"):
            parts.append(f"MMU slots {_and_list(c['mmu_shared'])} share one Position")
        elif c.get("why") == "two_spools":
            ids = c.get("sids") or []
            both = ", ".join(f"#{s}" for s in ids)
            # Round 2 (R3): counted, as a head can hold more than two.
            parts.append(f"{head} had {_count_spools(len(ids)) if len(ids) > 2 else 'two spools'}"
                         f"{f' ({both})' if both else ''}")
        else:
            parts.append(f"#{sid} on {head} wasn't charged" if sid is not None else f"{head} wasn't charged")
    return "; ".join(parts) or "no spool took it"


@_sharing_one_list_read
def _snapshot_active_spools(printer_name, fb_url, active_locs=None):
    """Resolve {toolhead_position: the single loaded sid, or None} for `printer_name`,
    using the SAME per-position alias-fallthrough + ghost-vs-current pick as
    _apply_usage_to_printer — so a print-START snapshot and a completion snapshot
    compare apples-to-apples (22.3 mid-print spool-swap detection). A position is
    None when it's EMPTY or AMBIGUOUS (2+ distinct loaded spools), so ONLY a clean
    1→1 sid change between two snapshots ever flags a swap.

    Best-effort: any failure (Spoolman blip, no printer_map) returns {}, so the
    caller degrades to today's auto-apply rather than crashing the deduct. Per-
    position cost mirrors the apply loop (one get_spools_at_location per position;
    select_deduct_targets only on the rare >1 case) — bounded, once per job at start
    and once at completion; bucket_spools_by_location could collapse it to one fetch
    later if it shows in a perf trace."""
    snap = {}
    try:
        if active_locs is None:
            printer_map = locations_db.get_active_printer_map()
            active_locs = _resolve_active_locs_for_printer(printer_map, printer_name, fb_url)
        processed = set()
        for loc_id, p_info in active_locs:
            pos = p_info.get('position', 0)
            if pos in processed:
                continue
            sids = spoolman_api.get_spools_at_location(loc_id)
            if not sids:
                continue  # try the next alias for this position (mirror the apply loop)
            processed.add(pos)
            if len(sids) > 1:
                sids, _amb = spoolman_api.select_deduct_targets(loc_id)
            snap[pos] = sids[0] if len(sids) == 1 else None
    except Exception:
        return {}
    return snap


@_sharing_one_list_read
def _heads_snapshot(printer_name, fb_url, active_locs=None):
    """Group 43.3 — every head of `printer_name` with the spool on it now:
    [{toolhead, position, sid}], `sid` None when the head is empty or ambiguous.

    The same alias fallthrough and ghost-vs-current pick as _snapshot_active_spools,
    but it keeps EMPTY heads too and names each head, because the review card's
    picker needs both: a `no_spool` review records it at print end, and the
    candidates endpoint serves it live. Best-effort: [] on any failure."""
    heads = []
    try:
        if active_locs is None:
            printer_map = locations_db.get_active_printer_map()
            active_locs = _resolve_active_locs_for_printer(printer_map, printer_name, fb_url)
        by_pos = {}
        for loc_id, p_info in active_locs:
            pos = p_info.get('position', 0)
            if pos in by_pos and by_pos[pos]['sid'] is not None:
                continue
            sids = spoolman_api.get_spools_at_location(loc_id)
            if len(sids) > 1:
                sids, _amb = spoolman_api.select_deduct_targets(loc_id)
            sid = sids[0] if len(sids) == 1 else None
            if pos not in by_pos or sid is not None:
                by_pos[pos] = {"toolhead": str(loc_id).upper(), "position": pos, "sid": sid}
        heads = [by_pos[p] for p in sorted(by_pos, key=lambda p: (0, p) if isinstance(p, int) else (1, str(p)))]
    except Exception:
        return []
    return heads


# ---------------------------------------------------------------------------
# The print-end read (hotfix 2026-11-11, prod job 1141).
#
# A print's grams go to the spools that were on its heads while it printed. FCC
# reads the heads once, when it sees the print end and before it downloads
# anything (print_monitor._capture_end_heads), with the deduct's own pick, and
# every review card and the completion's auto-apply use that read: a spool loaded
# during the 20-minute download (job 1141: #229 on RCOI-5) is never charged or
# pre-filled. Derek's rule (D1): a change AFTER the end is charged to the
# print-end spool and said; a change DURING the print (a recorded swap, or the
# start snapshot advanced by the swaps naming another spool than the print-end
# read) always asks. Without a read and a start snapshot every function runs as
# before.
# ---------------------------------------------------------------------------

# Where FCC read the heads a card names, in the words a person reads. One map: the
# notes are built from it here, and the card's picker reads the same words off the
# record (`heads_words`), so the two can't drift. A card from before the hotfix
# carries none; the page then says this map's `late` words, today's.
_HEADS_WORDS = {
    "print_end": "when the print ended",
    "restart": "when FCC restarted after the print",
    "job_change": "when the next print started",
    "late": "when FCC logged the print",
    # Group 64.3 (4): an end straight from an ATTENTION park (a cancel from the
    # printer's prompt) names the spools read when it first parked.
    "park": "when the printer paused",
    # Group 65 fix review 6 (WU1): a park read that landed only on a retry, a while after
    # FCC first saw the print parked: maybe after a spool was changed at its prompt.
    "park_late": "when FCC first read its heads at the park, a while after the printer paused",
    "start": "when the print started",
    # Group 65.1 (1): an end FCC saw only after it lost contact with the printer names
    # the spools read when it saw the printer again, never "when the print ended".
    "back": "when FCC saw the printer again",
    "during": "during the print",
    # Group 65 review (OR1): a card with no print-end read, whose Decision 1 moment is
    # the last time FCC saw the print (an end it saw only after losing contact).
    "seen": "when FCC last saw the print",
}


def _heads_words(source):
    """The words a card built from a read of the heads says: where its heads were
    read (`end`), and what its start-snapshot and swap-log offers are."""
    return {"end": _HEADS_WORDS.get(source) or _HEADS_WORDS["late"],
            "start": _HEADS_WORDS["start"], "during": _HEADS_WORDS["during"]}


def _given(**kwargs):
    """The keyword arguments that carry something. A new one is passed only then,
    so a caller (or a test's strict stand-in) that predates it sees no change."""
    return {k: v for k, v in kwargs.items() if v is not None}


def _on_since(began, swap_log=None, start_spools=None):
    """From when on a spool may have printed on a head of this print, for its card to keep: the Apply asks
    whether one picked by hand was weighed since (_held_midway). {"any": when the print began}, and
    {"<position>:<sid>": when it went on} where FCC knows better: an answered change put it there, and it
    wasn't on that head before (no word on a head the print's start doesn't name). `used` is {sid: [what it
    had used, when FCC read that]}, FCC's first read of each spool of the print; `over`, when FCC had seen the
    print end. None when FCC kept nothing of the print's start (`began`, print_monitor._began_with)."""
    try:
        out = {"any": float(began["at"]), **({"over": float(began["over"])} if began.get("over") is not None else {})}
    except (TypeError, ValueError, KeyError):
        return None
    try:
        reads = [(h.get("sid"), h) for h in (began.get("used") or {}).values()]
        reads += [(sid, h) for on_head in (began.get("loaded") or {}).values() for sid, h in on_head.items()]
        reads += [(ev.get("to_sid"), {"used": ev.get("to_used"), "at": ev.get("to_used_at")}) for ev in swap_log or []]
        reads = [(float(h["at"]), str(sid), float(h["used"])) for sid, h in reads
                 if None not in (sid, h.get("used"), h.get("at"))]
        out["used"] = {sid: [round(g, 2), at] for at, sid, g in sorted(reads, reverse=True)}
        for pos, events in _swaps_by_position(swap_log).items():
            first = _start_map(start_spools).get(pos)
            if first is None:
                continue
            been = {str(first)}
            for ev in events:
                been.add(str(ev.get("from_sid")))
                sid, at = str(ev.get("to_sid")), _went_on_at(ev)
                if sid not in been and at is not None and ev.get("asked") == "came_off" and not ev.get("unplaced"):
                    out[f"{pos}:{sid}"] = at
                been.add(sid)
    except (TypeError, ValueError, AttributeError, KeyError):
        return {k: out[k] for k in ("any", "over") if k in out}     # a swap log FCC can't read says nothing of when
    return out


def _picked_by_hand(rec, charges):
    """{str(sid): [position]}: the lines of the card this Apply names a spool for that the card itself didn't
    name it on: one with no spool, or another spool's row. Never raises: the card is off the store by now."""
    rows = {str(r.get("sid")): r.get("position") for r in rec.get("spools") or [] if isinstance(r, dict)}
    causes = rec.get("shortfall_causes") if isinstance(rec.get("shortfall_causes"), dict) else {}
    out = {}
    for c in charges if isinstance(charges, list) else []:
        if not isinstance(c, dict) or str(c.get("row")) == str(c.get("sid")):
            continue
        try:
            pos = _norm_pos(c.get("position") if c.get("row") is None else rows.get(str(c.get("row"))))
        except (TypeError, ValueError, OverflowError):
            continue                        # no toolhead: the picks' own check refuses it
        cause = causes.get(str(pos)) or {}
        # The spool a line's own cause names was judged as it was charged.
        judged = [] if cause.get("why") == "two_spools" else [cause.get("sid"), *(cause.get("sids") or [])]
        if str(c.get("sid")) not in {str(sid) for sid in judged}:
            out.setdefault(str(c.get("sid")), []).append(pos)
    return out


def _how_long(seconds):
    """'40 s', '12 min', '2 h 38 min', '3 days 4 h': a gap in words (Group 65.1)."""
    s = max(0, int(round(seconds)))
    if s < 60:
        return f"{s} s"
    m = s // 60
    if m < 60:
        return f"{m} min"
    h, m = divmod(m, 60)
    if h < 48:
        return f"{h} h {m} min" if m else f"{h} h"
    d, h = divmod(h, 24)
    return f"{d} days {h} h" if h else f"{d} days"


def _ambiguous_lead(printer_name, pct, source=None, lost_contact=None, replaced=False):
    """The ❓ review's opening words (Group 65 fix review 3, WX5): a print another print
    replaced (a job change, or what the printer showed when FCC saw it again) is said as
    that, never as one that "reached idle". `replaced` (fix review 4, AY2): the edge was a
    job change, whatever its end read gave (a read that failed has no source)."""
    back = str((lost_contact or {}).get("back_state") or "").upper()
    if replaced or source == "job_change" or back in ("PRINTING", "PAUSING", "RESUMING", "PAUSED", "ATTENTION"):
        return ("❓ {p} moved on to another print (~{pct:.0f}% of this one, couldn't confirm cancel vs "
                "complete)").format(p=printer_name, pct=pct)
    return ("❓ Print on {p} reached idle (~{pct:.0f}%, couldn't confirm cancel vs "
            "complete)").format(p=printer_name, pct=pct)


def _lost_contact_words(lost_contact):
    """Group 65.1 (1): what a review's Activity Log line adds for an end FCC saw only
    after it lost sight of the print (`lost_contact`, which the print monitor builds:
    {progress, seen_at, lost_at, back_at, back_state, why}): " — FCC lost contact at
    ~30% and saw it again 2 h 38 min later", or, for one restart recovery opened, " —
    FCC last saw it at ~30%, before FCC restarted". '' for none. A duration, never a
    clock time: dev's container runs on UTC, prod's on Pacific time."""
    if not isinstance(lost_contact, dict):
        return ""
    try:
        pct = max(0.0, min(1.0, float(lost_contact.get('progress') or 0.0))) * 100
    except (TypeError, ValueError):
        return ""
    if lost_contact.get('why') == 'restart':
        return f" — FCC last saw it at ~{pct:.0f}%, before FCC restarted"
    lost, back = lost_contact.get('lost_at'), lost_contact.get('back_at')
    gap = (f" {_how_long(back - lost)} later"
           if isinstance(lost, (int, float)) and isinstance(back, (int, float)) and back >= lost else "")
    return f" — FCC lost contact at ~{pct:.0f}% and saw it again{gap}"


def _lost_contact_sentence(lost_contact):
    """The same, as a sentence of its own: "FCC lost contact at ~30% and saw it again
    2 h 38 min later." ('' for none)."""
    words = _lost_contact_words(lost_contact)
    return (words[3:4].upper() + words[4:] + ".") if words else ""


def _say_where_heads_were_read(record, source, read_at):
    """Put on a review record where its heads were read, and the words for it."""
    record["heads_source"] = source
    record["heads_words"] = _heads_words(source)
    if read_at:
        record["heads_read_at"] = read_at


def _mmu_slot_ids():
    """Group 64.6: the LocationIDs (upper case) whose Type is "MMU Slot"; an empty
    set when the locations can't be read (then no MMU guard applies)."""
    try:
        return {str(r.get('LocationID', '')).strip().upper()
                for r in locations_db.load_locations_list() or []
                if isinstance(r, dict) and str(r.get('Type', '')).strip() == locations_db.MMU_SLOT_TYPE}
    except Exception:
        return set()


def _mmu_slot_holders(active_locs, pos, mmu_ids):
    """Group 64.6 (Derek, 2026-11-20: each MMU slot gets its own toolhead number):
    [(slot id, its spools)] for each MMU slot at toolhead position `pos` holding a
    spool now (the directly loaded one over a stale trail). Two or more mean the
    printer's MMU slots share one toolhead number, so FCC can't tell which slot's
    spool printed: the caller asks instead of charging the first slot's."""
    out = []
    for loc_id, p_info in active_locs or []:
        if p_info.get('position', 0) != pos or str(loc_id).upper() not in mmu_ids:
            continue
        sids, _amb = spoolman_api.select_deduct_targets(loc_id)
        if sids:
            out.append((str(loc_id).upper(), list(sids)))
    return out


def _shared_mmu_head(loc_id, pos, holders):
    """The head entry for MMU slots sharing one toolhead number, each holding a
    spool: every spool they hold, no one spool named, the slots in `mmu_shared`."""
    sids = []
    for _slot, ss in holders:
        for s in ss:
            if s not in sids:
                sids.append(s)
    return {"toolhead": str(loc_id).upper(), "position": pos, "sid": None, "sids": sids,
            "mmu_shared": [slot for slot, _ss in holders]}


def _mmu_shared_note(holders):
    """Group 64 full review (SP4): the card's note for MMU slots sharing one toolhead
    number, each holding a spool now (no print-end read to name them), in the words
    the print-end card uses (_explain_unresolved_lines)."""
    slots = _and_list(slot for slot, _ss in holders)
    sids = []
    for _slot, ss in holders:
        sids.extend(s for s in ss if s not in sids)
    return (f"MMU slots {slots} share one Position and each holds a spool ({_and_list(f'#{s}' for s in sids)}), "
            f"so FCC can't tell which slot printed. Pick the spool it used; giving each MMU slot its own "
            f"Position in Settings (slot 1 = Position 0, slot 2 = Position 1, …) lets FCC tell next time.")


def _note_mmu_lines(record, mmu, uncharged):
    """Group 64 full review (SP4) / fix review 2 (CS2 / CX5): on a card built with no
    print-end read, each MMU position of `mmu` ({position: holders}) left without a row
    is a line saying the slots share one Position, its picker offering each slot's
    spool, and the log line's tail says so. Returns the tail (`uncharged` unchanged
    when there is nothing to say)."""
    if not mmu or not record.get("unresolved_usage"):
        return uncharged
    record["heads_at_end"] = _with_mmu_heads(record.get("heads_at_end") or [], mmu)
    notes = {str(p): _mmu_shared_note(h) for p, h in mmu.items() if str(p) in record["unresolved_usage"]}
    if not notes:
        return uncharged
    record["unresolved_notes"] = dict(record.get("unresolved_notes") or {}, **notes)
    _name_spools_on(record)
    return _uncharged_tail(
        record["unresolved_usage"],
        {str(p): f"whose MMU slots {_and_list(s for s, _ss in h)} share one Position"
         for p, h in mmu.items() if str(p) in notes},
        record["heads_at_end"])


def _with_mmu_heads(heads, mmu):
    """A card's heads with each MMU position of `mmu` ({position: holders}) as one
    entry naming every spool its slots hold (_shared_mmu_head), so the picker offers
    each slot's spool, not only the first slot's (Group 64 full review, SP4)."""
    out = [h for h in heads or [] if _norm_pos(h.get('position')) not in {_norm_pos(p) for p in mmu}]
    for pos, holders in mmu.items():
        out.append(_shared_mmu_head(holders[0][0], pos, holders))
    return sorted(out, key=lambda h: _pos_order(h.get('position')))


def _capture_print_heads(printer_name, fb_url):
    """The spool on each of `printer_name`'s heads now, picked exactly as the
    deduct picks (_apply_usage_to_printer): the printer's aliases in
    _resolve_active_locs_for_printer's order (one info.mmu probe on an MMU
    printer), the first alias holding any spool decides its position and an empty
    one falls through to the next, and a head holding more than one spool keeps
    the directly-loaded spool over a stale physical_source ghost
    (select_deduct_targets). Returns [{toolhead, position, sid, sids}] sorted by
    position, every position of the printer, an empty one named by its first
    alias: `sid` is the head's one spool, None when it is empty (`sids` []) or holds
    two (`sids` [a, b]). Reads only. None on any failure.

    Group 64.3 (1): every head is read from ONE read of the spool list
    (spoolman_api.one_spool_list_read), where each head was a whole-list GET of
    its own, and a list FCC couldn't read is no read (None, one hub.log line), never
    every head empty. Each head entry also keeps `used`, {sid: used_weight} of its
    spools as the read had them, for Decision 1's check of a spool weighed between
    the print's end and its charge (a stand-in for the per-location read gives no
    records, and no `used`).

    Group 64.6: an MMU's slots that share one toolhead number and each hold a spool
    are one head holding all of those spools (`mmu_shared` names the slots), which
    every caller asks about (two spools on a head), never the first slot's spool
    charged: FCC can't tell which slot printed. Each slot with its own number is a
    head of its own, as a toolchanger's are."""
    try:
        with spoolman_api.one_spool_list_read() as read:
            printer_map = locations_db.get_active_printer_map()
            active_locs = _resolve_active_locs_for_printer(printer_map, printer_name, fb_url)
            mmu_ids = _mmu_slot_ids()
            by_pos, decided = {}, set()
            for loc_id, p_info in active_locs:
                pos = p_info.get('position', 0)
                if pos in decided:
                    continue
                sids = spoolman_api.get_spools_at_location(loc_id)
                if pos not in by_pos:
                    by_pos[pos] = {"toolhead": str(loc_id).upper(), "position": pos, "sid": None, "sids": []}
                if not sids:
                    continue  # the next alias for this position may hold it
                decided.add(pos)
                if len(sids) > 1:
                    sids, _amb = spoolman_api.select_deduct_targets(loc_id)
                sids = list(sids or [])
                by_pos[pos] = {"toolhead": str(loc_id).upper(), "position": pos,
                               "sid": sids[0] if len(sids) == 1 else None, "sids": sids}
                if str(loc_id).upper() in mmu_ids:
                    holders = _mmu_slot_holders(active_locs, pos, mmu_ids)
                    if len(holders) > 1:
                        by_pos[pos] = _shared_mmu_head(loc_id, pos, holders)
            if read.why:
                state.logger.warning(f"🔎 {printer_name}: couldn't read the spool list for its heads "
                                     f"({read.why}); this read of the heads isn't used.")
                return None
            for head in by_pos.values():
                used = {}
                for sid in head["sids"]:
                    rec = read.record(sid)
                    if isinstance(rec, dict) and rec.get('used_weight') is not None:
                        try:
                            used[str(sid)] = float(rec['used_weight'])
                        except (TypeError, ValueError):
                            continue
                if used:
                    head["used"] = used
        return [by_pos[p] for p in sorted(by_pos, key=lambda p: (0, p) if isinstance(p, int) else (1, str(p)))]
    except Exception:
        return None


def _head_sids(head):
    """The spools a head entry names: a print-end read's `sids`, else its `sid`."""
    if not isinstance(head, dict):
        return []
    sids = head.get('sids')
    if isinstance(sids, list):
        return [s for s in sids if s is not None]
    return [] if head.get('sid') is None else [head['sid']]


def _usable_heads(end_heads):
    """(heads, source, read_at) for a print-end read FCC can use, else None: a dict
    whose `heads` list names a spool on at least one head. A read that found no
    spool on ANY head is a Spoolman blip's signature (get_spools_at_location
    answers [] when it can't read), not a printer whose every head is empty, so it
    counts as no read. Positions come back as ints, each entry with its `sids`."""
    if not isinstance(end_heads, dict) or not isinstance(end_heads.get('heads'), list):
        return None
    heads = []
    for h in end_heads['heads']:
        if not isinstance(h, dict) or not h.get('toolhead'):
            continue
        sids = _head_sids(h)
        entry = {"toolhead": str(h['toolhead']).upper(), "position": _norm_pos(h.get('position')),
                 "sid": sids[0] if len(sids) == 1 else None, "sids": sids}
        if isinstance(h.get('used'), dict):
            entry["used"] = dict(h['used'])   # each spool's used weight at the read (64.3 (1))
        if isinstance(h.get('mmu_shared'), list) and h['mmu_shared']:
            entry["mmu_shared"] = list(h['mmu_shared'])   # MMU slots sharing its number (64.6)
        heads.append(entry)
    if not any(h['sids'] for h in heads):
        return None
    return heads, str(end_heads.get('source') or 'print_end'), end_heads.get('at')


def uncharged_print_for(spool_id):
    """Group 65.3 (Claude's call 12): a print FCC hasn't charged yet that used this
    spool, as {"job_id", "printer_name", "sure"}, else None. "sure" True: an open 🛑
    review charges it (one of its rows names it; a shortfall card answers its print's
    job). "sure" False: it may have printed grams no spool took yet (a review's line
    offers it at that line's head, a set's member included), or a queued print's
    print-end read or recorded swaps name it (FCC hasn't read which heads that print
    used; Group 72: the spool that came off is often weighed while its file downloads). Never a
    spool only on a head the card neither charges nor asks about (Group 65 review, RW1
    / WD1: every head of the print-end read named the print, and a spool it never used
    lost its comparison). A spool weighed while its print's file still downloads (20 to
    33 minutes on the INDX) would otherwise read as drift: the weigh line says so
    instead of comparing when sure, beside the comparison when not (Group 64's
    Decision 1 handles the charge). Reads only FCC's own two files. Best-effort: None
    on any failure."""
    try:
        want = str(spool_id)
        maybe = None
        for rec in cancel_review_store.list_pending():
            if not isinstance(rec, dict):
                continue
            job = {"job_id": str(rec.get('job_id') or '').split('#')[0],
                   "printer_name": rec.get('printer_name') or ''}
            if want in {str(r.get('sid')) for r in (rec.get('spools') or []) if isinstance(r, dict)}:
                return dict(job, sure=True)
            key = "usage_map" if rec.get('kind') == "no_spool" else "unresolved_usage"
            lines = {str(_norm_pos(k)) for k, v in (rec.get(key) or {}).items() if _positive(v)}
            offered = {str(s) for h in rec.get('heads_at_end') or []
                       if isinstance(h, dict) and str(_norm_pos(h.get('position'))) in lines for s in _head_sids(h)}
            for line, members in (rec.get('unresolved_sets') or {}).items():
                if str(_norm_pos(line)) in lines:
                    offered |= {str(m.get('sid')) for m in members or [] if isinstance(m, dict)}
            if want in offered and maybe is None:
                maybe = dict(job, sure=False)
        for rec in cancel_fetch_store.list_pending():
            usable = _usable_heads((rec or {}).get('end_heads'))
            names = {str(s) for h in (usable[0] if usable else []) for s in h['sids']}
            for events in _swaps_by_position((rec or {}).get('swap_log')).values():
                names |= {str(ev.get(k)) for ev in events for k in ('from_sid', 'to_sid')}
            if want in names and maybe is None:
                maybe = {"job_id": str(rec.get('job_id') or ''), "printer_name": rec.get('printer_name') or '',
                         "sure": False}
        return maybe
    except Exception:
        return None


def _positive(value):
    try:
        return float(value) > 0
    except (TypeError, ValueError):
        return False


def _late_heads(printer_name, fb_url, start_spools, swap_log):
    """(heads, "late", when) read now, for the review of a print with no usable print-end read: only to check
    them against its start snapshot and swaps, so that a head that changed is held and never filled in whole
    for the spool on it now. None with neither to check against, or when Spoolman doesn't answer."""
    late = _capture_print_heads(printer_name, fb_url) if start_spools or swap_log else None
    return _usable_heads({"heads": late, "source": "late",
                          "at": time.strftime("%Y-%m-%d %H:%M:%S")}) if late else None


def _heads_on_record(printer_name, fb_url, start_spools, swap_log):
    """(heads, "during", None) by the print's own record (the start's spools, then each swap's), for the review
    of a print whose spools changed when Spoolman answered no read of the heads at all: its card said nothing
    of the change, and took one spool for all of that head's grams (Group 72). None with no swap recorded:
    such a card finds the heads' spools at its Apply."""
    if not _swaps_by_position(swap_log):
        return None
    try:
        on, heads = _start_mapping(start_spools, swap_log), {}
        active = _resolve_active_locs_for_printer(locations_db.get_active_printer_map(), printer_name, fb_url)
        for loc_id, info in active:
            pos = _norm_pos(info.get('position', 0))
            heads.setdefault(pos, {"toolhead": str(loc_id).upper(), "position": pos, "sid": on.get(pos)})
        return _usable_heads({"heads": list(heads.values()), "source": "during"})
    except Exception as e:
        state.logger.warning(f"🔎 {printer_name}: couldn't list its heads for the review ({e}).")
        return None


def _heads_as_locs(heads):
    """A print-end read as active_locs [(toolhead, {position})], for the code that
    names a row's head from them."""
    return [(h['toolhead'], {'position': h['position']}) for h in heads]


def _swap_seq(ev):
    try:
        return int(ev.get('seq'))
    except (TypeError, ValueError):
        return 0


def _swap_point(ev):
    """Where a recorded swap cuts the print: its progress, 0..1, rounded so a
    figure measured at it is found again after a JSON round trip. None when the
    event has no usable progress."""
    try:
        return round(max(0.0, min(1.0, float(ev.get('progress') or 0.0))), 6)
    except (TypeError, ValueError, AttributeError):
        return None


def _swap_points(swap_log):
    """Scope B (hotfix 2026-11-11): the cut of every swap the swap log recorded,
    once each and in order: what the print's one download measures for the split
    at the swaps (_compute_cancel_usage's `swap_points`). [] when there is none."""
    events = swap_log if isinstance(swap_log, list) else []
    return sorted({p for p in (_swap_point(ev) for ev in events if isinstance(ev, dict)) if p is not None})


def _reached_at_least(progress, swap_log=None, pause_progress=None):
    """How far a print got, at least (Group 64.2 (10)): its latched `progress`, and
    no less than the frozen progress of a park it was in (`pause_progress`, sampled
    at ATTENTION) or the point of its last recorded swap: the print reached both.
    The latch's progress is the high-water of the job samples, which can lag them
    by a poll (an ATTENTION park freezes the job past the last PRINTING sample), so
    a cancel during the pause was computed short of the park, and a swap recorded
    past it was refused as a split (its figure ran past the cancel's partial) and
    held as a set to split by hand."""
    try:
        reached = float(progress or 0.0)
    except (TypeError, ValueError):
        reached = 0.0
    try:
        if pause_progress is not None:
            reached = max(reached, float(pause_progress))
    except (TypeError, ValueError):
        pass
    points = _swap_points(swap_log)
    if points:
        reached = max(reached, points[-1])
    return max(0.0, min(1.0, reached))


def _swaps_by_position(swap_log):
    """{position: [its recorded swaps, in order]} (22.3(b)'s `seq`). A swap log
    that isn't a list (a damaged queue record) has none."""
    out = {}
    events = [ev for ev in swap_log if isinstance(ev, dict)] if isinstance(swap_log, list) else []
    for ev in sorted(events, key=_swap_seq):
        out.setdefault(_norm_pos(ev.get('position')), []).append(ev)
    return out


def _start_map(start_spools):
    return ({_norm_pos(k): v for k, v in start_spools.items()}
            if isinstance(start_spools, dict) else {})


def _start_mapping(start_spools, swap_log):
    """{position: sid} each head was feeding by FCC's own record: the start
    snapshot advanced by each recorded swap's `to_sid`, as _record_swap_events
    reconstructs it."""
    mapping = _start_map(start_spools)
    for pos, events in _swaps_by_position(swap_log).items():
        mapping[pos] = events[-1].get('to_sid')
    return mapping


def _used_positions(usage_map):
    used = set()
    for p, g in (usage_map or {}).items():
        try:
            if float(g) > 0:
                used.add(_norm_pos(p))
        except (TypeError, ValueError):
            continue
    return used


def _same_spool(ev):
    """Whether a recorded swap is from a spool to itself (Group 72, print_monitor._record_answer):
    it never left its head, and a weighing there cuts the stretch it printed."""
    return isinstance(ev, dict) and str(ev.get('from_sid')) == str(ev.get('to_sid'))


def _swaps_that_split(printer_name, usage_map, heads, start_spools, swap_log, swap_cums):
    """`swap_log` less its swaps from a spool to itself on each head FCC can't split at them (no
    figures there, one with no place in the print, one head's file with several tools, the print-end
    read says otherwise): they are no change, so such a head is told as it is without them, its
    weighing by _row_doubt. With no print-end read (`heads` None) that check is left out."""
    if not any(_same_spool(ev) for ev in swap_log or []):
        return swap_log
    by_pos, no_split = {_norm_pos(h.get('position')): h for h in heads or []}, set()
    single, first = _printer_is_single_position(printer_name), _start_map(start_spools)
    for pos, evs in _swaps_by_position(swap_log).items():
        if any(_same_spool(ev) for ev in evs) and (
                heads is not None and _split_end_check(by_pos.get(pos), evs)
                or _split_start_check(first.get(pos), evs) or _unplaced(evs)
                or not (_compute_swap_split(usage_map, evs, start_spools, swap_cums, single_position=single)
                        or {}).get(pos)):
            no_split.add(pos)
    return [ev for ev in swap_log if not (_same_spool(ev) and _norm_pos(ev.get('position')) in no_split)]


def _unplaced(events):
    """Whether one of a head's recorded swaps has no place in the print (Group 72), so the
    head's grams can't be split at it: "unseen", FCC couldn't see the printer, and its
    `progress` is only where FCC last saw the print; "printing", the record changed while the
    print ran, and nobody said whether a spool came off then; "stops", it came off at a stop, and
    FCC can't tell at which."""
    return any(ev.get('unplaced') for ev in events or [])


def _held_heads(heads, start_spools, swap_log, usage_map):
    """{position: info} for each head the print used that FCC can't vouch for, so
    its grams are held for a pick instead of pre-filled (Derek's rule: a change
    during the print always asks): a swap recorded there (`swapped`); two spools
    on it at the end (`two_spools`, never two rows of the head's whole grams); or
    the start snapshot advanced by the recorded swaps naming one spool and the
    print-end read another (`changed`; an empty or two-spool side is no change, as
    _is_sid_swap says). Each info: {why, toolhead, sids, start, events}."""
    by_pos = {_norm_pos(h.get('position')): h for h in heads}
    swaps = _swaps_by_position(swap_log)
    running = _start_mapping(start_spools, swap_log)
    start = _start_map(start_spools)
    held = {}
    for pos in _used_positions(usage_map):
        head = by_pos.get(pos) or {}
        sids = _head_sids(head)
        info = {"toolhead": head.get('toolhead') or f"T{pos}", "sids": sids, "start": start.get(pos)}
        if head.get('mmu_shared'):
            info["mmu_shared"] = list(head['mmu_shared'])      # Group 64.6
        if swaps.get(pos):
            held[pos] = dict(info, why="swapped", events=swaps[pos])
            if _split_start_check(start.get(pos), swaps[pos]):
                # Group 64 full review (SP1): a swap that took off a spool FCC didn't see
                # go on is no split; the head is a set of every spool it had.
                held[pos]["split"] = "start_differs"
            elif _unplaced(swaps[pos]):
                held[pos]["split"] = "unplaced"
        elif len(sids) > 1:
            held[pos] = dict(info, why="two_spools")
        elif len(sids) == 1 and _is_sid_swap(running.get(pos), sids[0]):
            held[pos] = dict(info, why="changed")
    return held


def _card_heads(heads, start_spools, swap_log, usage_map):
    """A card's heads_at_end from a print-end read: its entries first (what the
    card calls the heads at the end), then, for each head the print used, every
    other spool FCC's own record names there: the start snapshot's (`when:
    start`) and each recorded swap's (`during`), once per (position, spool).
    The offers are extra: if they can't be worked out, the card keeps the read."""
    out = [dict(h) for h in heads]
    try:
        seen = {(_norm_pos(h.get('position')), str(s)) for h in heads for s in _head_sids(h)}
        name = {_norm_pos(h.get('position')): h.get('toolhead') for h in heads}
        used = _used_positions(usage_map)
        offers = []

        def _offer(pos, sid, when):
            if sid is None or pos not in used or (pos, str(sid)) in seen:
                return
            seen.add((pos, str(sid)))
            offers.append({"toolhead": name.get(pos) or f"T{pos}", "position": pos, "sid": sid, "when": when})
        for pos, sid in _start_map(start_spools).items():
            _offer(pos, sid, "start")
        for pos, events in _swaps_by_position(swap_log).items():
            for ev in events:
                _offer(pos, ev.get('from_sid'), "during")
                _offer(pos, ev.get('to_sid'), "during")
        return out + offers
    except Exception as e:
        state.logger.debug(f"review offers skipped: {e}")
        return out


# ---------------------------------------------------------------------------
# Scope B (hotfix 2026-11-11): the split at a recorded swap, and a head's spools
# as a set on the card. A head whose spool was swapped during the print, and that
# FCC recorded (the swap log), is split at the swaps on a cancel or an ambiguous
# end too, as a completion's always was: each spool pre-filled with its own
# segment's grams, for the person to confirm. A swapped head FCC can't split, and
# a head whose spool changed with no swap recorded, is a set: every spool it had,
# each with its own grams box and nothing pre-filled. A change during the print
# always asks (Derek's rule D1); the set only makes the asking fit the case.
# ---------------------------------------------------------------------------

def _pos_order(pos):
    """A sort key for head positions: numbers in order, anything else after them."""
    p = _norm_pos(pos)
    return (0, p) if isinstance(p, int) else (1, str(p))


def _g_words(grams):
    """Grams as a note says them: 84.28 → '84.28', 50.0 → '50'."""
    try:
        return ("%.2f" % float(grams)).rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return str(grams)


def _and_list(items):
    """a; a and b; a, b and c (round 2, R3: a head can have any number of spools)."""
    items = [str(i) for i in items]
    if len(items) < 2:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _count_spools(n):
    """'two spools', as the words for two always were; '3 spools' for more."""
    return "two spools" if n == 2 else f"{n} spools"


def _split_held_swaps(printer_name, usage_map, heads, held, start_spools, swap_cums, end):
    """The cancel's split at its recorded swaps. For each held head whose spool was
    swapped during the print (`held` from _held_heads, `why` "swapped"),
    {position: the split's segments (_compute_swap_split)} when FCC can split it:
    the grams at each swap measured in the cancel's own download and walk
    (`swap_cums`), each segment's spool the start spool then each swap's `to_sid`,
    the last segment ending at the cancel (`end`), and a run-out segment taking
    the printer's path remnant, as a completion's does. A head it can't split
    stays held, its `split` saying why: the print-end read names another spool
    than the last swap loaded ("end_differs"), no spool ("end_empty") or two
    ("end_two"); else the walk gave no figures for its swaps, or figures that go
    backwards or past the cancel ("unmeasured"). A head whose swaps don't follow on
    from the spool FCC saw before each ("start_differs", put on `held` by _held_heads)
    is never split (Group 64 full review, SP1), nor one with a swap FCC can't place
    ("unplaced", Group 72)."""
    out = {}
    swapped = {p: i for p, i in held.items() if i.get('why') == 'swapped'}
    if not swapped:
        return out
    by_pos = {_norm_pos(h.get('position')): h for h in heads}
    single = _printer_is_single_position(printer_name)
    path_g = _path_filament_g(printer_name)
    for pos, info in swapped.items():
        events = info.get('events') or []
        if info.get('split') in ('start_differs', 'unplaced'):
            continue
        refused = _split_end_check(by_pos.get(pos), events)
        if refused:
            info['split'] = refused
        else:
            try:
                segs = _compute_swap_split(usage_map, events, start_spools, swap_cums or {},
                                           path_filament_g=path_g, single_position=single, end=end)
            except Exception as e:
                state.logger.debug(f"split at the swaps skipped for {printer_name} T{pos}: {e}")
                segs = None
            if segs and segs.get(pos):
                out[pos] = segs[pos]
            else:
                info['split'] = 'unmeasured'
    return out


def _split_end_check(head, events):
    """Why the print-end read refuses a head's split at its recorded swaps, or None
    (Group 64.2 (9): one rule for a cancel's split, _split_held_swaps, and a
    completion's, _route_completion_to_review). "end_differs": the read names
    another spool than the last swap loaded, one FCC never saw loaded during the
    print, so part of the last segment may be that spool's; "end_empty": no spool;
    "end_two": two or more. A refused head is held as a set of every spool it had,
    nothing pre-filled (a change during the print always asks)."""
    sids = _head_sids(head)
    last = events[-1].get('to_sid') if events else None
    if not sids:
        return 'end_empty'
    if len(sids) > 1:
        return 'end_two'
    if str(sids[0]) != str(last):
        return 'end_differs'
    return None


def _chain_break(start, events):
    """(k, before) for the first recorded swap at a head whose `from_sid` isn't the
    spool FCC saw feeding the head before it (`before`: the start snapshot's spool for
    the first swap, the swap before's `to_sid` after that), else None. A swap recorded
    against the park read (64.3 (4)) takes off the spool that read named, which can be
    one moved onto the head while it printed: a change FCC saw but can't place (Group
    64 full review, SP1). With no start spool, the first swap's `from_sid` is the
    start, as the split takes it. `events` in the order they were recorded."""
    try:
        evs = [e for e in events or [] if isinstance(e, dict)]
        if not evs:
            return None
        before = start if start is not None else evs[0].get('from_sid')
        for k, ev in enumerate(evs):
            if str(ev.get('from_sid')) != str(before):
                return k, before
            before = ev.get('to_sid')
    except Exception:
        return None
    return None


def _split_start_check(start, events):
    """"start_differs" when a head's recorded swaps don't follow on from the spool FCC
    saw before each (_chain_break), else None. A split there pre-filled the spool before
    the break with the stretch the spool taken off ran, and gave the spool taken off
    nothing (Group 64 full review, SP1). The head is held as a set of every spool it had
    (_set_spools), nothing pre-filled: a change during the print always asks."""
    return 'start_differs' if _chain_break(start, events) is not None else None


def _accept_splits(printer_name, job_id, split, rows, held, heads):
    """The review rows of each split _split_held_swaps made, one per spool with its
    segments (_split_to_review_rows); each split taken leaves `held`. A split stays
    a held set when one of its spools has another row on this card ("shared", the
    spools in `shared`: the confirm charges a spool through its one row, so a second
    row of it would be charged once), or Spoolman can't read one of its spools
    ("unmeasured")."""
    if not split:
        return []
    split = _where_they_printed(split, rows)
    seen = {}
    for r in rows or []:
        seen[str(r.get('sid'))] = seen.get(str(r.get('sid')), 0) + 1
    for segs in split.values():
        for sid in {str(s.get('sid')) for s in segs}:
            seen[sid] = seen.get(sid, 0) + 1
    locs = _heads_as_locs(heads)
    out = []
    for pos in sorted(split, key=_pos_order):
        segs = split[pos]
        built = None
        shared = []
        for s in segs:
            if seen.get(str(s.get('sid')), 0) > 1 and s.get('sid') not in shared:
                shared.append(s.get('sid'))
        if not shared:
            built = _split_to_review_rows({pos: segs}, locs)
        if not built:
            held[pos]['split'] = 'shared' if shared else 'unmeasured'
            if shared:
                held[pos]['shared'] = shared
            continue
        held.pop(pos, None)
        out.extend(built)
        state.logger.info(
            f"✂️ {printer_name}: job {job_id} T{pos} split at its recorded swaps: "
            + ", ".join(f"#{r['sid']} {float(r['grams']):.2f}g" for r in built))
    return out


def _idle_on(segs, sid):
    """Whether `sid` printed nothing in a head's split: a label read onto the wrong head, answered
    and put right at that stop."""
    return sum(float(s.get('grams') or 0) for s in segs or [] if str(s.get('sid')) == str(sid)) <= _WRITE_EPS


def _where_they_printed(split, rows=()):
    """`split` with each spool on the heads it printed on. Two heads seemed to share a spool that
    was on one of them for 0 g, or its row named that one. A spool that printed nowhere stays on
    one head, the one it was left on; one with a row in `rows` needs no other."""
    plain, on = {str(r.get('sid')) for r in rows or []}, {}
    for pos in sorted(split, key=_pos_order):
        for sid in dict.fromkeys(str(s.get('sid')) for s in split[pos]):
            on.setdefault(sid, []).append(pos)
    off = set()
    for sid, heads in on.items():
        idle = [pos for pos in heads if _idle_on(split[pos], sid)]
        if idle == heads and sid not in plain:
            idle.remove(next((pos for pos in heads if str(split[pos][-1].get('sid')) == sid), heads[0]))
        off.update((pos, sid) for pos in idle)
    return {pos: [s for s in segs if (pos, str(s.get('sid'))) not in off] for pos, segs in split.items()}


def _splits_sharing_a_row(split, rows):
    """{position: [spools]} for each head of `split` (_compute_swap_split's) one of
    whose spools also has a row in `rows`: one spool feeding two heads, the second
    head's grams a plain row. The confirm charges a spool through its one row (the
    page sends {spool: grams}), so the card can't carry both (_accept_splits' rule,
    for a completion's split; review fix, hotfix 2026-11-11). One that printed nothing
    on the split head shares nothing (_one_row_each)."""
    plain = {str(r.get('sid')) for r in rows or []}
    out = {}
    for pos, segs in (split or {}).items():
        shared = []
        for s in segs or []:
            sid = s.get('sid')
            if str(sid) in plain and sid not in shared and not _idle_on(segs, sid):
                shared.append(sid)
        if shared:
            out[pos] = shared
    return out


def _one_row_each(split_rows, rows):
    """A completion's split rows and plain ones: a spool with a plain row printed nothing on the
    split head (_splits_sharing_a_row), so that row is its only one."""
    plain = {str(r.get('sid')) for r in rows or []}
    return [r for r in split_rows or [] if str(r.get('sid')) not in plain] + list(rows or [])


# ---------------------------------------------------------------------------
# Group 72: a finished print whose every change was answered at the change. FCC asks right
# after the move whether the old spool came off there (print_monitor.note_head_change), so a
# recorded swap can carry the answer: `asked`, where the spool came off (`progress`), when
# (`at`), and what it had used by then (`from_used`, read at `from_used_at`). When every
# changed head's swaps do, and nothing FCC saw speaks against them, each spool is charged its
# own share at once and no card opens (Derek, 2026-12-27: "Charge it at once, no card"). A
# spool FCC weighed after it came off is left alone, since the scale counted its share, and
# one line says so (his call too). One weighed after the print ended is Decision 1's, as on
# any head. Whatever doesn't line up is the card's, which says why FCC still asks.
# ---------------------------------------------------------------------------

def _answered_plan(printer_name, usage_map, swap_cums, heads, start_spools, swap_log, changed, source=None,
                   watch=None, unseen=None, began=None):
    """How to charge a finished print's `changed` heads with no card: ({position: parts},
    None), or (None, why FCC still asks, in a person's words, no full stop). Reads only.

    A part is one spool's share of one head: {sid, toolhead, position, ref
    (spoolman_api.spool_ref), stretches, now (_part_now's verdict)}, and a stretch {from, to
    (its cuts, None for the print's start and end), runout, grams, on_at (when the spool went
    on, None for the start), on_used, on_used_at (what it had used then, as FCC first read it),
    left_at (when it came off, None for the one on the head at the end), used, used_at (what
    it had used by then), again (it went straight back on), as_it_printed (it went on or came
    off with no stop: only the person says where), print_at, unseen_from}. `source` is where
    the heads were read (_heads_words), `watch` that read's used weights (_end_watch),
    `unseen` a stretch FCC couldn't see the print in (_unseen_stretch), `began` what FCC kept
    of the print's start (_whole_print)."""
    by_pos = {_norm_pos(h.get('position')): h for h in heads or []}
    if not by_pos:
        return None, "FCC read no spool on the toolheads when the print ended"
    swaps, start = _swaps_by_position(swap_log), _start_map(start_spools)
    order = sorted({_norm_pos(p) for p in changed}, key=_pos_order)
    for pos in order:
        why = _answers_dont_fit(by_pos.get(pos), pos, start.get(pos), swaps.get(pos) or [],
                                _heads_words(source)["end"])
        if why:
            return None, why
    path_g = _path_filament_g(printer_name)
    split = _compute_swap_split(usage_map, [ev for pos in order for ev in swaps[pos]], start_spools,
                                swap_cums or {}, path_filament_g=path_g,
                                single_position=_printer_is_single_position(printer_name))
    if not split or any(pos not in split for pos in order):
        weighed = all(_same_spool(ev) for pos in order for ev in swaps[pos]) and _changed_midway(
            _unchanged_heads(usage_map, heads, start_spools), swap_log, began, (watch or {}).get("end_at"),
            start_spools)
        return None, weighed or "the print's file gave no figures for where the spools changed"
    plan = {}
    # Every head a spool printed on. The heads that didn't change count too: a spool that fed
    # two heads is the card's, as it was (_splits_sharing_a_row).
    printed_on = {}
    ran_out = {}        # when the printer stopped -> the heads whose spool ran out then, as recorded
    unchanged = _unchanged_heads(usage_map, heads, start_spools, order)
    for _pos, th, sid in unchanged:
        printed_on.setdefault(str(sid), []).append(th)
    why = _changed_midway(unchanged, swap_log, began, (watch or {}).get("end_at"), start_spools)
    if why:
        return None, why
    for pos in order:
        th, evs, parts = by_pos[pos]['toolhead'], swaps[pos], {}
        for k, seg in enumerate(split[pos]):
            # A run-out's path remnant alone is no print: the head was idle in that stretch.
            if seg['grams'] - (path_g if seg['runout'] else 0.0) <= _WRITE_EPS:
                continue
            sid, on, off = seg['sid'], evs[k - 1] if k else None, evs[k] if k < len(evs) else None
            if seg['runout'] and path_g:
                ran_out.setdefault(round(float(off['at'])), []).append(th)
            part = parts.setdefault(str(sid), {"sid": sid, "toolhead": th, "position": pos, "stretches": []})
            part["stretches"].append(_stretch(seg, on, off, _loose(sid, pos, on, off, swap_log, start_spools)))
        for part in parts.values():
            printed_on.setdefault(str(part['sid']), []).append(th)
        plan[pos] = list(parts.values())
    for ths in ran_out.values():
        if len(ths) > 1:        # each was given the path's remnant, and one spool ran out
            return None, (f"the spools on {_and_list(ths)} changed at one run-out, and FCC can't tell which "
                          f"one ran out")
    for part in (part for parts in plan.values() for part in parts):
        sid = part['sid']
        on = printed_on[str(sid)]
        if len(on) > 1:
            return None, f"#{sid} printed on {_and_list(on)}"
        spool = _spool_read(sid)
        if not spool:
            return None, f"FCC couldn't read #{sid} from Spoolman"
        part["ref"] = spoolman_api.spool_ref(spool)
        part["now"] = _part_now(part, float(spool.get('used_weight', 0) or 0), watch)
        held = part["now"]["held"]
        if held is not None and held.get("left"):
            return None, held["why"]
        if part["now"]["charged"] and _unseen_weighing(sid, unseen):
            return None, f"#{sid} was weighed while FCC couldn't see the print"
    return plan, None


def _stretch(seg, on, off, loose=False):
    """One of _answered_plan's stretches, from its split segment and the swaps it runs between:
    `on` put its spool on the head (None at the print's start), `off` took it off (None at the
    print's end). A swap recorded with no moment gives none. `loose` (_loose): FCC can't say it
    was on the head all along."""
    left_at = (off or {}).get('at')
    return {**{key: seg.get(key) for key in ('from', 'to', 'runout', 'grams')},
            "on_at": _went_on_at(on), "left_at": None if left_at is None else float(left_at),
            "on_used": off.get('on_used') if off else (on or {}).get('to_used'),
            "on_used_at": off.get('on_used_at') if off else (on or {}).get('to_used_at'),
            **{key: (off or {}).get(was) for key, was in (
                ("used", 'from_used'), ("used_at", 'from_used_at'), ("print_at", 'print_at'),
                ("unseen_from", 'unseen_from'))},
            "as_it_printed": any((ev or {}).get('as_it_printed') for ev in (on, off)),
            "again": _same_spool(off), "loose": loose}


def _loose(sid, pos, on, off, swap_log, start_spools):
    """Whether FCC can't say `sid` was on head `pos` from the swap `on` (None: the print's start) to
    `off` (None: its end): FCC saw no spool there as the print began, so it went on later, or it
    went on another head meanwhile, this one left empty, whose own swap came only later."""
    start = _start_map(start_spools)
    if on is None and start and start.get(pos) is None:
        return True
    first, last = -1 if on is None else _swap_seq(on), float("inf") if off is None else _swap_seq(off)
    return any(first < _swap_seq(ev) < last and str(ev.get('to_sid')) == str(sid) and not _same_spool(ev)
               for p, evs in _swaps_by_position(swap_log).items() if p != pos for ev in evs)


def _unchanged_heads(usage_map, heads, start_spools, changed=()):
    """[(position, toolhead, sid)] for each spool on a head the print used that isn't one of
    `changed`. A head that is empty at the end printed from the spool it began with."""
    by_pos, start, out = {_norm_pos(h.get('position')): h for h in heads or []}, _start_map(start_spools), []
    for pos in sorted(_used_positions(usage_map) - set(changed), key=_pos_order):
        head = by_pos.get(pos) or {}
        out += [(pos, head.get('toolhead') or f"T{pos}", sid)
                for sid in _head_sids(head) or [s for s in [start.get(pos)] if s is not None]]
    return out


def _changed_midway(unchanged, swap_log, began, end_at, start_spools=None):
    """Why FCC still asks about a print with an answered change, for its heads that never changed
    (_weighed_midway). None when it needn't."""
    return next((info["why"] for info in _weighed_midway(unchanged, swap_log, began, end_at, start_spools).values()),
                None)


def _noticed_on_it_still(swap_log, heads):
    """The swaps, less the ones FCC put down itself for a weighing (print_monitor._swaps_at_end)
    whose spool isn't alone on that head at the end, or FCC couldn't read what was (`heads` None):
    ejected since, its grams are the empty head's, and two spools' wait for a pick, as in any print."""
    on, gone = {_norm_pos(h.get('position')): {str(s) for s in _head_sids(h)} for h in heads or []}, set()
    for pos, events in _swaps_by_position(swap_log).items():
        for ev in reversed(events):
            if not ev.get('noticed') or on.get(pos) == {str(ev.get('to_sid'))}:
                break
            gone.add(_swap_seq(ev))
    return [ev for ev in swap_log if _swap_seq(ev) not in gone] if gone else swap_log


def _weighed_midway(unchanged, swap_log, began, end_at, start_spools=None):
    """{position: info} for each head that never changed (_unchanged_heads) whose spool FCC weighed,
    or whose weight changed, while it printed: FCC can't tell how much of its grams the scale
    counted. `info` is Decision 1's, marked `midway`. (One weighed at a stop FCC saw is no such
    head: the print's end put a swap from it to itself there, print_monitor._swaps_at_end.) With
    no print-end read, one weighed after the print too, which is no doubt (_weighed_once_over)."""
    out = {}
    for pos, th, sid in unchanged:
        info = _weighed_once_over(sid, th, (began or {}).get("over")) if end_at is None else None
        if info is not None:
            out.setdefault(pos, info)
            continue
        stretch = _whole_print(swap_log, began, pos, sid, start_spools)
        used = (_spool_read(sid) or {}).get('used_weight') if stretch["on_used"] is not None else None
        if used is None:            # nothing to compare: a weighing FCC made itself still says so
            stretch["on_used"] = None
        info = _cant_place(sid, th, stretch, float(used or 0), end_at)
        if info is not None:
            out.setdefault(pos, dict(info, toolhead=th, midway=True))
    return out


def _weighed_once_over(sid, toolhead, over, source=None):
    """Decision 1's info for a spool FCC weighed after it saw its print end (`over`), of a print whose
    toolheads it couldn't read then: the scale has all of it. Else None."""
    stamp = weigh_stamps.weighed_after(sid, over) if over is not None else None
    return {"sid": sid, "toolhead": toolhead, "then": None, "now": None, "ours": 0.0, "stamp": stamp,
            "ended": None, "source": source} if stamp else None


def _whole_print(swap_log, began=None, pos=None, sid=None, start_spools=None):
    """The stretch (_stretch) of a spool whose head never changed, in a print with an answered
    change: from when the print began, as `began` says (print_monitor._began_with), which has what
    the spool had used then too, else its changes (`print_at`)."""
    began = began if isinstance(began, dict) else {}
    had = (began.get('used') or {}).get(str(pos)) or {}
    had = had if str(had.get('sid')) == str(sid) else {}
    # One FCC put on a head it had empty as the print began. It may have printed there all along,
    # with nobody's scan, so a weighing before that is a doubt too.
    had = had or ((began.get('loaded') or {}).get(str(pos)) or {}).get(str(sid)) or {}
    at = ([began['at']] if began.get('at') is not None else
          [ev.get('print_at') for ev in swap_log or [] if isinstance(ev, dict)])
    return dict(_stretch({}, None, None, _loose(sid, pos, None, None, swap_log, start_spools)),
                print_at=min((float(t) for t in at if t is not None), default=None),
                on_used=had.get('used'), on_used_at=had.get('at'))


def _row_stretches(row, swap_log, began=None, start_spools=None):
    """(toolhead, stretches): a card row's, for one of a head split at its swaps, or of one that
    never changed: the spool on it at the end, on another one meanwhile or not. Each stretch
    (_stretch) with its `head`."""
    sid, stretches, events, runs = str(row.get('sid')), [], [], []
    here = _norm_pos(row.get('position'))
    # On whichever head: one moved to another at a stop has one row for both. `runs`: from the swap
    # that put it on a head to that head's next one, as the split's segments run.
    for pos, evs in _swaps_by_position(swap_log).items():
        evs = sorted(evs, key=lambda ev: _swap_point(ev) or 0.0)
        events += [ev for ev in evs if sid in (str(ev.get('from_sid')), str(ev.get('to_sid')))]
        runs += [(on, off, pos) for on, off in zip([None] + evs, evs + [None])
                 if (on is None or str(on.get('to_sid')) == sid) and (off is None or str(off.get('from_sid')) == sid)]
    on_this = [ev for ev in events if _norm_pos(ev.get('position')) == here]
    toolhead = len(on_this) == len(events) and row.get('toolhead') or "its head"
    for seg in sorted(row.get('segments') or [], key=lambda s: (s.get('from') is not None, s.get('from') or 0.0)):
        # The run it is, else the one still going at its end (the print's, or where it was cancelled).
        run = next((r for ends in (True, False) for r in runs
                    if (_swap_point(r[0]) if r[0] else None) == seg.get('from') and bool(r[1]) == ends
                    and (not ends or _swap_point(r[1]) == seg.get('to'))), (None, None, here))
        runs = [r for r in runs if r is not run]
        stretches.append(dict(_stretch(seg, run[0], run[1], _loose(sid, run[2], *run[:2], swap_log, start_spools)),
                              head=run[2]))
    if not stretches and all(_same_spool(ev) for ev in on_this):
        stretches = [_whole_print(swap_log, began, here, sid, start_spools)]
    return toolhead, stretches


def _row_counted(row, stretches):
    """What the scale surely has of a card row's `stretches`: {counted: their grams, by: when the
    last of them ended, last: that one}, those its spool was weighed after."""
    had = [t for t in stretches if t["left_at"] is not None and weigh_stamps.weighed_after(row.get('sid'), t["left_at"])]
    return {"counted": round(sum(float(t["grams"] or 0) for t in had), 2),
            "by": max((t["left_at"] for t in had), default=None),
            "last": max(had, key=lambda t: t["left_at"], default=None)}


def _row_doubt(row, swap_log, end_at, began=None, start_spools=None):
    """Why the scale may have counted a part of a card row's grams (_row_stretches): _cant_place's
    info about the first of its stretches it can't place, with what the scale surely has
    (_row_counted), else None. What FCC never saw is no doubt here: only a weighing, or a weight
    that changed."""
    toolhead, stretches = _row_stretches(row, swap_log, began, start_spools)
    # As it is now: a card worked out again days later has a row with the weight of its first day.
    now = (_spool_read(row.get('sid')) or {}).get('used_weight')
    used = float((row.get('current_used') if now is None else now) or 0)
    for k, s in enumerate(stretches):
        info = _cant_place(row.get('sid'), toolhead, s, used, end_at, stretches[k + 1:])
        if info is not None and not info.get("blind"):
            return dict(info, **_row_counted(row, stretches))
    return None


def _row_mark(row, swap_log, start_spools=None):
    """(mark, prefill) for a card row with nothing in doubt (_row_doubt) that no other mark found,
    or None: the scale has the grams of its stretches that ended before its weighing, and only
    the rest is filled in. The others go by the last swap that took it off, which may be that of
    a head it had left before, empty since."""
    toolhead, stretches = _row_stretches(row, swap_log, None, start_spools)
    had, grams = _row_counted(row, stretches), round(float(row.get('grams') or 0), 2)
    last, rest = had["last"], round(grams - had["counted"], 2)
    if had["counted"] <= _WRITE_EPS:
        return None
    then = next((t for t in stretches if t["on_at"] is not None and t["on_at"] >= last["left_at"]), {})
    if rest > _WRITE_EPS and not then:
        return None
    stamp = weigh_stamps.weighed_after(row.get('sid'), last["left_at"])
    how = "again" if last["again"] else "back" if last["head"] == then.get("head") else "moved"
    info = {"sid": row.get('sid'), "toolhead": toolhead, "stamp": stamp, "left": last["left_at"],
            "ended": last["left_at"], "back": then.get("on_at"), "how": how}
    back = rest > _WRITE_EPS or how == "again"
    return {"words": _back_weighed_words(info, grams, rest) if back else _left_weighed_words(info, grams),
            "known_order": True, "left": True, "stamp_at": stamp.get("at"),
            **({"back": True} if back else {}), **({"again": True} if how == "again" else {})}, max(rest, 0.0)


def _answers_dont_fit(head, pos, start, events, when):
    """Why a changed head's answers don't settle its split, in a person's words, or None."""
    th = (head or {}).get('toolhead') or f"T{pos}"
    if not events or any(ev.get('asked') != 'came_off' for ev in events):
        return f"a change on {th} has no answer"
    unplaced = {ev.get('unplaced') for ev in events} - {None}
    if unplaced:
        return (f"FCC couldn't see the printer when {th}'s spool changed" if "unseen" in unplaced else
                f"FCC can't tell at which stop {th}'s spool changed")
    if any(ev.get('print_unseen') for ev in events):
        return "FCC couldn't see the printer when this print started"
    points = [_swap_point(ev) for ev in events]
    if None in points or points != sorted(points) or any(ev.get('at') is None for ev in events):
        return f"FCC can't tell where the spool came off {th}"
    if _split_start_check(start, events):
        return f"FCC missed a change on {th}"
    if _split_end_check(head, events):
        on_it = _head_sids(head)
        what = (f"{_and_list(f'#{s}' for s in on_it)} {'were' if len(on_it) > 1 else 'was'}" if on_it
                else "no spool was")
        return f"{what} on {th} {when}, and you had named #{events[-1].get('to_sid')}"
    return None


def _part_now(part, used, watch=None):
    """What to charge of one spool's share of a split head, its used weight reading `used`:
    {charged (its stretches), counted (those the scale counted: FCC weighed the spool after it
    came off, that `stamp` on each), held (an info as Decision 1's, or None)}. Held, all of
    it waits: a spool that changed weight after the print ended (`watch`, the print-end
    read's check, as on any head), or, marked `left` with its `why`, one that changed while it
    was on the head, or after it came off, in a way FCC can't place."""
    sid, th, stretches = part["sid"], part["toolhead"], part["stretches"]
    charged, counted = [], []

    def held(info):
        return {"charged": [], "counted": [], "held": info}
    if stretches[-1]["left_at"] is None:
        info = _changed_since_check(watch, sid, used)
        if info is not None:
            return held(info)
    for k, s in enumerate(stretches):
        info = _cant_place(sid, th, s, used, (watch or {}).get("end_at"), stretches[k + 1:])
        if info is not None:
            return held(info)
        stamp = weigh_stamps.weighed_after(sid, s["left_at"])
        if stamp:
            counted.append(dict(s, stamp=stamp))
        else:
            charged.append(s)
    return {"charged": charged, "counted": counted, "held": None}


def _left_info(sid, stretch, used, why, **more):
    return dict({"sid": sid, "then": None, "now": round(used, 2), "ours": 0.0, "stamp": None,
                 "ended": stretch["left_at"], "left": True, "why": why}, **more)


def _weighed_on(sid, stamp):
    return f"#{sid} was weighed on {stamp.get('how')} at {_clock(stamp.get('at'))}"


def _cant_place(sid, toolhead, stretch, used, end_at, later=()):
    """Why FCC can't tell whether the scale counted a stretch: Decision 1's info (marked
    `left`, its `why` in words), or None: FCC weighed the spool after it came off, so the scale
    counted all of it, or the spool has used what it had when it went on the head, and when it
    came off, plus FCC's own charges. `later` are the spool's stretches after this one: weighed
    during one of them, the scale counted a part of that one too. A weighing since the print
    ended (`end_at`) came after the stretch still on the head then."""
    since, off = stretch["on_at"], stretch["left_at"] is not None
    stamp = weigh_stamps.weighed_after(sid, stretch["left_at"])
    if stamp:
        at = float(stamp["at"])
        if any(s["on_at"] is not None and at > s["on_at"] and (
                at < s["left_at"] if s["left_at"] is not None else end_at is None or at <= end_at) for s in later):
            when = "while it was" if stretch["again"] else "after it went back"
            return _left_info(sid, stretch, used, f"{_weighed_on(sid, stamp)}, {when} on {toolhead}",
                              stamp_at=stamp["at"])
        return None
    if since is None:       # on it since the print began, as far back as FCC knows
        since = min((t for t in (stretch["print_at"], stretch["unseen_from"]) if t is not None), default=None)
    during = weigh_stamps.weighed_after(sid, since) if since is not None else None
    if during and (off or end_at is None or float(during["at"]) <= end_at):
        # On a scale while FCC had it on a head: off before FCC was told, or weighed and put
        # back. The scale counted what it had printed by then, all of the stretch or a part.
        had = "it was" if stretch["again"] else "FCC still had it" if off else "FCC had it"
        when = "during this print" if stretch["loose"] else f"while {had} on {toolhead}"
        return _left_info(sid, stretch, used, f"{_weighed_on(sid, during)}, {when}", stamp_at=during["at"])
    blind = off and (stretch["used"] is None or stretch["used_at"] is None)
    looks = [(stretch["used"], stretch["used_at"], f"after it came off {toolhead}")] if off else []
    then, at, stamp = stretch["on_used"], stretch["on_used_at"], weigh_stamps.weighed_after(sid, stretch["on_used_at"])
    if stamp:
        # Weighed between that look and the print going on again: it starts from the scale's word.
        left = weigh_stamps.left_of(_spool_read(sid)) if stamp.get("left") is not None else None
        then, at = None if left is None else used + left - float(stamp["left"]), stamp["at"]
    looks.append((then, at, f"while it was on {toolhead}" if not blind else "since this print began"
                  if stretch["on_at"] is None else f"since it went on {toolhead}"))
    for then, at, when in looks:
        moved = None if then is None or at is None else _weighed_info(sid, float(then), used, float(at))
        if moved is not None:
            return _left_info(sid, stretch, used,
                              f"#{sid} changed weight {when}, and FCC can't tell whether that counted this print",
                              **{k: moved[k] for k in ("then", "ours", "charged", "moved")})
    if blind:
        return _left_info(sid, stretch, used, f"FCC didn't see what #{sid} had used when it came off {toolhead}",
                          blind=True)
    return None


def _charge_part(printer_name, part, label, watch=None, failed_out=None):
    """Charge one spool its share of a head split at its answered swaps. Returns (detail,
    held, counted, short): _charge_spool's two, the grams the scale had counted already and
    those its record had too little for (_short_of), both charged to nothing (one line each says
    so). A spool FCC can't read any more gets a row of its own on the uncharged-grams card
    (`failed_out`), as its head's line would name another."""
    now, detail, held, tried = part["now"], None, None, []
    if now["charged"] or now["held"] is not None:
        seen = {}

        def share(used, _sid):
            seen.update(_part_now(part, used, watch))
            stretches = part["stretches"] if seen["held"] is not None else seen["charged"]
            return (_stretch_grams(stretches), f"{label or 'Auto-deduct'}; {_stretch_words(stretches)}",
                    seen["held"])
        detail, held = _charge_spool(printer_name, part["toolhead"], part["position"], part["sid"], share, tried)
        if failed_out is not None:
            failed_out.extend(tried)
        if seen:
            now = seen
        elif now["held"] is not None:
            held = dict(now["held"], toolhead=part["toolhead"])
        elif failed_out is not None:
            failed_out.append({"sid": part["sid"], "toolhead": part["toolhead"], "position": part["position"],
                               "grams": _stretch_grams(now["charged"]), "unread": True,
                               "display": part["ref"].get("display") or f"#{part['sid']}",
                               "color": part["ref"].get("color") or "888888"})
    if held is not None:
        held["grams"] = _stretch_grams(part["stretches"])
    counted = _stretch_grams(now["counted"])
    if counted > 0:
        _say_counted(printer_name, part, now, counted)
    took = detail or next(iter(tried), None)
    short = _short_of(printer_name, part, now["charged"], took["grams"]) if took else 0.0
    if short:
        took["short"] = short
    return detail, held, counted, short


def _short_of(printer_name, part, stretches, took):
    """The grams of a spool's share its record had too little left for, said in one line, where
    no other spool can owe them (Derek, 2026-12-29: no card for those): it went on and came off at
    stops of the print each time, so it fed its head between them. Else 0, and the card asks: once
    a spool is empty, the printer may go on from one joined to it, with no stop."""
    short = round(_stretch_grams(stretches) - took, 2)
    if short <= 0.05 or any(s["left_at"] is None or s["as_it_printed"] for s in stretches):
        return 0.0
    who = _esc(part["ref"].get("display") or f"#{part['sid']}")
    state.add_log_entry(
        f"⚠️ {_esc(printer_name)} {_esc(part['toolhead'])}: {who} had only {took:.1f}g left, so {short:.2f}g of this "
        f"print weren't charged to any spool. If there is filament left on it, weigh it.",
        "WARNING", part["ref"].get("color") or "888888")
    return short


def _stretch_grams(stretches):
    return round(sum(s["grams"] for s in stretches), 2)


def _say_counted(printer_name, part, now, counted):
    """The line about a spool FCC didn't charge, or not all of its share: it was weighed after
    it came off, so the scale already counted that (Derek, 2026-12-27: "Leave #42 alone, no
    card")."""
    last, th = now["counted"][-1], _esc(part["toolhead"])
    who = _esc(part["ref"].get("display") or f"#{part['sid']}")
    weighed = f"weighed on {_esc(last['stamp'].get('how'))} at {_clock(last['stamp'].get('at'))}"
    left = f"It left {th} at a swap (at {_clock(last['left_at'])}) and was {weighed}"
    if last["again"]:           # FCC had the record wrong: it never left
        words = (f"{counted:.1f} g of {who} weren't charged. It was {weighed}, during the print, so the scale "
                 f"already counted them.")
    elif now["charged"]:
        words = (f"{counted:.1f} g of {who} weren't charged. {left}, before it went back on, so the scale "
                 f"already counted them.")
    else:
        words = (f"{who} wasn't charged. {left}, after its share of this print ended, so the scale already "
                 f"counted its {counted:.1f} g.")
    state.add_log_entry(f"⚖️ {_esc(printer_name)} {th}: {words}", "WARNING", part["ref"].get("color") or "888888")


def _stretch_words(stretches):
    """Where in the print a spool's share ran, for its line: "up to ~42%, where you said it
    came off", "from ~42% to the end", "up to ~20% and from ~60% to the end"."""
    said = []
    for s in stretches:
        if s["from"] is None:
            said.append(f"up to ~{_pct(s['to'])}%")
        elif s["to"] is None:
            said.append(f"from ~{_pct(s['from'])}% to the end")
        else:
            said.append(f"~{_pct(s['from'])}% to ~{_pct(s['to'])}%")
    came_off = bool(stretches) and stretches[-1]["to"] is not None
    return _and_list(said) + (", where you said it came off" if came_off else "")


def _set_spools(info, head):
    """[(sid, when)]: the spools a held head had during the print, in the order FCC
    saw them (the start spool, each recorded swap's, the spool it took off and the one
    it put on, then the print-end read's; `when` start / during / end). Only a head whose spool changed during the print
    (`why` swapped or changed) is a set; [] for any other."""
    if (info or {}).get('why') not in ('swapped', 'changed'):
        return []
    order = []

    def _add(sid, when):
        if sid is not None and all(str(s) != str(sid) for s, _ in order):
            order.append((sid, when))
    events = info.get('events') or []
    first = info.get('start')
    if first is None and events:
        first = events[0].get('from_sid')
    _add(first, 'start')
    for ev in events:
        # Group 64 full review (SP1): a swap that took off a spool FCC didn't see go on
        # (recorded against the park read) names it, and the set offers it.
        _add(ev.get('from_sid'), 'during')
        _add(ev.get('to_sid'), 'during')
    for sid in _head_sids(head):
        _add(sid, 'end')
    return order if len(order) > 1 else []


def _spool_brief(sid):
    """{display, color, remaining} of a spool as Spoolman has it now, for a set's
    line on the card; {} when it can't be read (the card then says its #)."""
    try:
        spool = _spool_read(sid)
        if not spool:
            return {}
        disp = spoolman_api.format_spool_display(spool)
        capacity = spoolman_api.effective_initial_weight(spool)
        used = float(spool.get('used_weight', 0) or 0)
        return {"display": disp.get('text', f"#{sid}"), "color": disp.get('color', '888888'),
                "remaining": None if capacity is None else round(max(0.0, capacity - used), 1)}
    except Exception:
        return {}


def _held_sets(unresolved, heads, held):
    """For each held line whose spool changed during the print (_set_spools), the
    spools it had, as the card's set shows them: {position(str): [{sid, when,
    display, color, remaining}]}, each read from Spoolman now for its name and what
    it has left. The card gives each its own grams box and pre-fills none; its
    Apply charges each by position and spool. Never raises: a line it can't build
    a set for stays one held line."""
    out = {}
    try:
        by_pos = {_norm_pos(h.get('position')): h for h in heads}
        for line in unresolved or {}:
            pos = _norm_pos(line)
            spools = _set_spools(held.get(pos), by_pos.get(pos))
            if spools:
                out[str(line)] = [dict({"sid": sid, "when": when}, **_spool_brief(sid))
                                  for sid, when in spools]
    except Exception as e:
        state.logger.debug(f"review sets skipped: {e}")
        return {}
    return out


def _pct(progress):
    try:
        return f"{max(0.0, min(1.0, float(progress or 0.0))) * 100:.0f}"
    except (TypeError, ValueError):
        return "?"


def _explain_unresolved(unresolved, heads, held, start_spools, unread, words):
    """For each head left for a pick on a card built from the print-end read: the
    note the card shows under its line ({position(str): text}) and the words the
    review's Activity Log line gives it ({position(str): phrase}; a head that was
    simply empty has none and reads "had no spool loaded", as before). Plain text:
    the page escapes the notes, _uncharged_tail the log's head names. The notes
    never cost the review: if they can't be worked out, each line says FCC isn't
    sure which spool printed there."""
    try:
        return _explain_unresolved_lines(unresolved, heads, held, start_spools, unread, words)
    except Exception as e:
        state.logger.debug(f"review notes skipped: {e}")
        return ({str(line): "FCC isn't sure which spool printed on this head. Pick the spool it used."
                 for line in unresolved or {}}, {})


def _explain_unresolved_lines(unresolved, heads, held, start_spools, unread, words):
    by_pos = {_norm_pos(h.get('position')): h for h in heads}
    start = _start_map(start_spools)
    notes, phrases = {}, {}
    for line in unresolved or {}:
        pos = _norm_pos(line)
        head = by_pos.get(pos)
        info = held.get(pos) or {}
        th = (head or {}).get('toolhead') or f"T{line}"
        sids = _head_sids(head)
        why = info.get('why')
        # Scope B: a head whose spool changed during the print is a set on the card
        # (_held_sets), each of its spools with its own grams box.
        spools = _set_spools(info, head)
        tail = (f": split the {_g_words(unresolved[line])} g "
                f"{'between' if len(spools) == 2 else 'among'} them, or put it all on one.")
        if why == "swapped":
            events = [ev for ev in info['events'] if not _same_spool(ev)] or info['events']
            steps = ", then ".join(
                f"#{ev.get('from_sid')} to #{ev.get('to_sid')} "
                + {"unseen": "while FCC couldn't see the printer", "printing": "while it printed",
                   "stops": "at one of its stops"}.get(ev.get('unplaced'), f"at ~{_pct(ev.get('progress'))}%")
                for ev in events)
            phrases[line] = f"whose spool was swapped during the print ({steps})"
            split = info.get('split')
            brk = _chain_break(info.get('start'), events) if split == "start_differs" else None
            if brk is not None:
                # Group 64 full review (SP1).
                k, before = brk
                seen = (f"#{before} was on it {words['start']}" if k == 0 else
                        f"#{before} went on at ~{_pct(events[k - 1].get('progress'))}%")
                why_not = f", but {seen}, and FCC didn't see when #{events[k].get('from_sid')} took over"
            elif split == "unplaced":
                why_not = ", so FCC can't tell where"
            elif split == "end_differs":
                why_not = f", but #{sids[0]} was on it {words['end']}"
            elif split == "end_empty":
                why_not = f", but no spool was on it {words['end']}"
            elif split == "end_two":
                # Round 2 (R3): counted, as a head can hold more than two.
                why_not = (f", and it had {_count_spools(len(sids))} {words['end']} "
                           f"({_and_list(f'#{s}' for s in sids)})")
            elif split == "shared":
                also = _and_list(f"#{s}" for s in info.get('shared') or [])
                why_not = f", and {also} also printed on another head, so FCC didn't split it there"
            else:
                # Round 2 (R3): "at the swaps" when FCC recorded more than one.
                why_not = f", but FCC couldn't split its grams at the swap{'s' if len(events) > 1 else ''}"
            if spools:
                notes[line] = f"{th}'s spool was swapped during the print ({steps}){why_not}{tail}"
            else:
                weigh = "both" if len(events) == 1 else "them"
                notes[line] = (f"{th}'s spool was swapped during the print ({steps}). Pick the spool it "
                               f"used, or weigh {weigh}.")
        elif why == "changed":
            phrases[line] = f"which had #{info['start']} {words['start']} and #{sids[0]} {words['end']}"
            notes[line] = (f"FCC saw #{info['start']} {words['start']} and #{sids[0]} {words['end']}, "
                           f"but not when it changed{tail}")
        elif why == "two_spools" and info.get('mmu_shared'):
            # Group 64.6: MMU slots sharing one Position, each holding a spool.
            slots = _and_list(info['mmu_shared'])
            both = _and_list(f"#{s}" for s in sids)
            notes[line] = (f"MMU slots {slots} share one Position and each held a spool {words['end']} "
                           f"({both}), so FCC can't tell which slot printed. Pick the spool it used; giving "
                           f"each MMU slot its own Position in Settings (slot 1 = Position 0, slot 2 = "
                           f"Position 1, …) lets FCC tell next time.")
            phrases[line] = f"whose MMU slots {slots} share one Position ({both})"
        elif why == "two_spools":
            # Round 2 (R3): FCC's record can put more than two spools on a head.
            both = _and_list(f"#{s}" for s in sids)
            many = _count_spools(len(sids))
            notes[line] = (f"{th} had {many} {words['end']} ({both}), so FCC can't tell which one printed. "
                           f"Pick the spool it used.")
            phrases[line] = f"which had {many} {words['end']} ({both})"
        elif head is None:
            notes[line] = f"This printer has no head for T{line}, so FCC can't tell which spool it used."
        elif pos in (unread or ()) and len(sids) == 1:
            notes[line] = (f"#{sids[0]} was on {th} {words['end']}, but FCC couldn't read it from Spoolman. "
                           f"Pick the spool it used.")
            phrases[line] = f"whose spool #{sids[0]} FCC couldn't read"
        else:
            before = start.get(pos)
            notes[line] = (f"No spool was loaded on {th} {words['end']}"
                           + (f"; #{before} was on it {words['start']}." if before is not None else "."))
    return notes, phrases


def _uncharged_tail(unresolved, phrases=None, heads=None, names=None):
    """The review's Activity Log words for its heads with no row ('' when none), each spool
    `names` knows named (_named)."""
    if not unresolved:
        return ""
    if not phrases:
        return (" — " + ", ".join(f"{g:.2f}g on T{p}" for p, g in unresolved.items())
                + " had no spool loaded (pick it in the review)")
    name = {str(_norm_pos(h.get('position'))): h.get('toolhead') for h in heads or []}
    plain = [p for p in unresolved if p not in phrases]
    parts = [", ".join(f"{float(unresolved[p]):.2f}g on T{p}" for p in plain) + " had no spool loaded"] if plain else []
    for p in unresolved:
        if p in phrases:
            parts.append(f"{float(unresolved[p]):.2f}g on T{p} {_esc(name.get(p) or '')}, {_named(phrases[p], names)}")
    return " — " + "; ".join(parts) + " (pick it in the review)"


@_sharing_one_list_read
def _changed_since_end(printer_name, fb_url, heads):
    """D1: the heads whose spool changed after the print-end read, [(head,
    sid now)] for each head that held one spool then and holds another now. One
    read of the heads, right before the apply or the stash; best-effort: a read
    that fails, or finds no spool on any head, says nothing changed. Never raises:
    it only says, and never changes what is charged."""
    try:
        now = _capture_print_heads(printer_name, fb_url)
        if not now or not any(_head_sids(h) for h in now):
            return []
        sid_now = {_norm_pos(h.get('position')): h.get('sid') for h in now}
        out = []
        for head in heads:
            cur = sid_now.get(_norm_pos(head.get('position')))
            if _is_sid_swap(head.get('sid'), cur):
                out.append((head, cur))
        return out
    except Exception as e:
        state.logger.debug(f"read of the heads after the end skipped for {printer_name}: {e}")
        return []


def _end_epoch(end_heads):
    """The print-end read's moment in epoch seconds (`at_s`, Group 64), else its `at`
    words read back in this machine's time, else None (then no order can be told)."""
    if not isinstance(end_heads, dict):
        return None
    try:
        if end_heads.get('at_s') is not None:
            return float(end_heads['at_s'])
    except (TypeError, ValueError):
        pass
    try:
        return time.mktime(time.strptime(str(end_heads.get('at')), "%Y-%m-%d %H:%M:%S"))
    except (TypeError, ValueError, OverflowError):
        return None


def _clock(t):
    """A moment as the log's words: "14:05", or "Nov 19 14:05" on another day."""
    try:
        at = time.localtime(float(t))
    except (TypeError, ValueError, OverflowError):
        return "?"
    same_day = time.strftime("%Y-%m-%d", at) == time.strftime("%Y-%m-%d", time.localtime())
    return time.strftime("%H:%M" if same_day else "%b %d %H:%M", at)


def _weighed_info(sid, then, now, end_at, source=None, same_too=False):
    """Decision 1's verdict on one head spool: None when its used weight `now` is
    the print-end read's `then` plus FCC's own charges since (Group 64 review, S1:
    another print's charge, landed after this print's end read, is no weighing;
    weigh_stamps.charged_after), else {sid, then, now, ours, charged, moved, stamp, ended,
    source}, `ours` being those charges' grams (FCC's own moves of the used weight
    included: a Prusament total corrected keeping the grams left, Group 66.10), `charged`
    and `moved` the two apart for the words (Group 66.10 review, A6), and `source` where
    the heads were read (print_end, park, restart, …), which the words name (Group 64
    full review, WD2). `same_too`: one FCC weighed since then counts though its weight is
    the same: its record had the print already (weighed after its last gram, and again later)."""
    ours, stamp = weigh_stamps.charged_after(sid, end_at), weigh_stamps.weighed_after(sid, end_at)
    if not (same_too and stamp) and (abs(now - then) <= _WRITE_EPS or abs(now - then - ours) <= _WRITE_EPS):
        return None
    charged, moved = weigh_stamps.split_after(sid, end_at)
    return {"sid": sid, "then": round(then, 2), "now": round(now, 2), "ours": round(ours, 2),
            "charged": round(charged, 2), "moved": round(moved, 2),
            "stamp": stamp, "ended": end_at, "source": source}


def _by_stop(swap_log):
    """The recorded swaps stop by stop ([[event]], in `seq` order): those cut at one point of the
    print (one with no progress stands alone). A spool moved to another head at a stop may have
    that head's swap before its own old one's, so which spools are on the heads is known once a
    stop's swaps are all read (Group 72)."""
    stops = []
    for ev in sorted((e for e in swap_log or [] if isinstance(e, dict)), key=lambda e: int(e.get('seq') or 0)):
        if stops and ev.get('progress') is not None and _swap_point(stops[-1][0]) == _swap_point(ev):
            stops[-1].append(ev)
        else:
            stops.append([ev])
    return stops


def _off_and_on(swap_log):
    """(off, on) for each stop of the print (_by_stop): {str(sid): the swap that took it off its head}
    and {str(sid): the swap that put it on one}, as the heads are once the stop's swaps are all read.

    `off`: the first swap, for a spool that came off twice, as it printed nothing FCC counts between.
    Not one only put on that head there and taken off again (the wrong label scanned; Group 72): it
    printed nothing, so when it left its head before still stands. None for a swap that comes late: a
    head left empty as its spool went to another one gets its own swap only when the next spool goes
    on, and where that spool is by then the swap doesn't say. Its row's own stretches do (_row_doubt,
    _row_mark). `on`: the last each head got, as the split has it, and of two heads that got one spool,
    the later. (A spool moved to another head, its label then read on the old one by mistake and put
    right, was on neither: its card said the scale had counted what it printed after that.)"""
    went, fed = {}, {}          # the head each spool was put on last, and the spool each head got last
    for stop in _by_stop(swap_log):
        off, on, came = {}, {}, set()
        for ev in stop:
            pos, sid, new = _norm_pos(ev.get('position')), str(ev.get('from_sid')), str(ev.get('to_sid'))
            if ev.get('from_sid') is not None and ev.get('at') is not None and (sid, pos) not in came \
                    and not off.get(sid):
                # One FCC read on that head after another spool went on it is no late one.
                off[sid] = None if went.get(sid, pos) != pos and fed.get(pos, sid) == sid else ev
            came.add((new, pos))
            on[pos] = ev
        there = {str(ev.get('to_sid')): ev for ev in sorted(on.values(), key=_swap_seq)}
        went.update({sid: _norm_pos(ev.get('position')) for sid, ev in there.items()})
        fed.update({pos: str(ev.get('to_sid')) for pos, ev in on.items()})
        yield off, there


def _swap_left_at(swap_log):
    """Group 64 full review (OR2 / SP2): {str(sid): when its share ended} for each spool
    that left its head at a recorded swap and didn't come back to a head later in the
    print, nor went on another at that stop: the swap's `at` (when the printer stopped for
    it). An event recorded before swaps had a moment gives nothing."""
    out = {}
    try:
        for off, on in _off_and_on(swap_log):
            out.update({sid: float(ev['at']) if ev else None for sid, ev in off.items()})
            for sid in on:
                out.pop(sid, None)      # on a head: its share goes on
    except (TypeError, ValueError):
        return {}
    return {sid: at for sid, at in out.items() if at is not None}


def _swap_left_unseen(swap_log):
    """Group 65 fix review 4 (WY6): {str(sid): (from, at)} for each spool _swap_left_at
    names whose swap is at a park FCC first saw only when it got there (a print FCC met
    at its park, after it lost sight of the printer or restarted): `at` is when FCC saw
    the park, not when the print parked, and `from` (the event's `unseen_from`) when FCC
    last saw the printer before. A weighing of the spool between the two may be at the
    prompt (the scale counted its share) or before the print (it didn't): FCC can't
    tell."""
    out = {}
    try:
        for off, on in _off_and_on(swap_log):
            for sid, ev in off.items():
                if ev and ev.get('unseen_from') is not None:
                    out[sid] = (float(ev['unseen_from']), float(ev['at']))
                else:
                    out.pop(sid, None)
            for sid in on:
                out.pop(sid, None)      # on a head: its share goes on
    except (TypeError, ValueError):
        return {}
    return out


def _went_on_at(ev):
    """When the print went on, at the earliest, with the spool the swap `ev` put on (None: the
    print's start, or a swap recorded with no moment). One FCC found printing again after a while
    without a look at it may have gone on since the last that saw it stand (`stood_at`), and one it
    never saw go on from that stop did after the scan that noted the swap there (Group 72), if at
    all; an event from before any had a moment gives when the printer stopped (Group 64 fix
    review 2, CS1)."""
    return next((float(ev[k]) for k in ('stood_at', 'back_at', 'to_used_at', 'at')
                 if ev.get(k) is not None), None) if ev else None


def _swap_back_spans(swap_log):
    """Group 64 full review (FX5): {str(sid): [(left_at, back_at, back_cut, how)]} for each
    time a spool left its head at a recorded swap and went back on at a later one:
    when the printer stopped for the swap that took it off, when the print resumed
    with it back on (_went_on_at), and where in the print the swap that put it
    back cuts (_swap_point). `how` (Group 72): "back"; "moved", on another head than it
    left; "again", both are one swap, from the spool to itself (_record_answer), so it
    never left. A swap with no moment (recorded before swaps had one) gives none."""
    out, left_since = {}, {}
    try:
        for off, on in _off_and_on(swap_log):
            left_since.update({sid: (float(ev['at']), _norm_pos(ev.get('position'))) if ev else (None, None)
                               for sid, ev in off.items()})
            for back, ev in on.items():
                pos, on_again = _norm_pos(ev.get('position')), _went_on_at(ev)
                left_at, left = left_since.pop(back, (None, None))
                if left_at is not None and on_again is not None and _swap_point(ev) is not None:
                    how = "again" if str(ev.get('from_sid')) == back else "back" if left == pos else "moved"
                    out.setdefault(back, []).append((left_at, on_again, _swap_point(ev), how))
    except (TypeError, ValueError):
        return {}
    return out


def _back_weighed_words(info, grams, after):
    """Decision 1's words for a spool weighed on FCC while it was off its head between
    two swaps of the same print (Group 64 full review, FX5), on the way to another head, or
    that never left it (`how`, _swap_back_spans)."""
    stamp = info.get('stamp') or {}
    if info.get('how') == "again":
        return (f"#{info.get('sid')} was weighed on {stamp.get('how')} at {_clock(stamp.get('at'))}, during this print: "
                f"the scale already counted the {grams - after:.2f} g it had printed by then, so only the "
                f"{after:.2f} g it printed after that is filled in")
    moved = info.get('how') == "moved"
    return (f"#{info.get('sid')} left {(not moved and info.get('toolhead')) or 'its head'} at a swap (at "
            f"{_clock(info.get('left'))}) and was weighed on {stamp.get('how')} at {_clock(stamp.get('at'))}, before "
            f"it went {'on another' if moved else 'back on'} (at {_clock(info.get('back'))}): the scale already "
            f"counted its {grams - after:.2f} g before that swap, so only the {after:.2f} g it printed after "
            f"{'that' if moved else 'going back on'} is filled in")


def _left_weighed_words(info, grams):
    """Decision 1's words for a spool that left its head at a swap and was weighed on
    FCC after that (Group 64 full review, OR2 / SP2)."""
    stamp = info.get('stamp') or {}
    return (f"#{info.get('sid')} left {info.get('toolhead') or 'its head'} at a swap (at {_clock(info.get('ended'))}) "
            f"and was weighed on {stamp.get('how')} at {_clock(stamp.get('at'))}, after its share of this print "
            f"ended, so the scale already counted its {grams:.2f} g")


def _card_end_at(rec):
    """A card's print-end moment in epoch seconds (`end_at_s`), else its
    `heads_read_at` words read back (a card from before the full review), else None."""
    try:
        if rec.get("end_at_s") is not None:
            return float(rec["end_at_s"])
    except (TypeError, ValueError):
        pass
    return _end_epoch({"at": rec.get("heads_read_at")}) if rec.get("heads_read_at") else None


def _card_end_used(rec, sid):
    """The used weight the print-end read kept for spool `sid` on a card (its
    heads_at_end entries' `used`, 64.3 (1)), else None."""
    for h in rec.get("heads_at_end") or []:
        used = h.get("used") if isinstance(h, dict) else None
        if isinstance(used, dict) and str(sid) in used:
            try:
                return float(used[str(sid)])
            except (TypeError, ValueError):
                return None
    return None


def _seen_mark(rec, row):
    """The Decision 1 mark the card showed for a row's spool: the row's `weighed`, or
    its shortfall line's cause when that line was a weighed one; None when the card
    showed none."""
    mark = row.get("weighed")
    if isinstance(mark, dict):
        return mark
    cause = (rec.get("shortfall_causes") or {}).get(str(_norm_pos(row.get("position"))))
    if isinstance(cause, dict) and cause.get("why") == "weighed" and str(cause.get("sid")) == str(row.get("sid")):
        return dict(cause, stamp_at=cause.get("weighed_at"))
    return None


def _card_head_of(rec, sid):
    """The toolhead a card's heads name spool `sid` on (the print-end read's entries
    come before its offers), else None (Group 64 full review, FX6: a pick on an
    uncharged-grams line was named on the line's head, "#300 on XL-1", for a spool
    that was on XL-2)."""
    for h in rec.get("heads_at_end") or []:
        if not isinstance(h, dict):
            continue
        sids = h.get("sids") if isinstance(h.get("sids"), list) else [h.get("sid")]
        if any(s is not None and str(s) == str(sid) for s in sids):
            return h.get("toolhead")
    return None


def _hold_head(rec, row, sid):
    """The head a hold's words name for spool `sid` on `row`: the row's own toolhead
    when it names the spool's head (a row one spool's two heads merged into names them
    both, "XL-4, XL-5"), else the head the card's heads name the spool on (a pick on
    another head's line, Group 64 full review FX6), else the row's."""
    own = _card_head_of(rec, sid)
    th = row.get("toolhead")
    if not own or own in [t.strip() for t in str(th or '').split(',')]:
        return th or own
    return own


def _shown_change(mark, info):
    """Whether a card's mark showed the change `info` (_weighed_info) finds in a spool's weight, FCC's own
    charges since then apart."""
    try:
        if mark is None or mark.get("then") is None:
            return False
        if "ours" in mark:
            was = float(mark["now"]) - float(mark["then"]) - float(mark.get("ours") or 0)
            seen = info["now"] - info["then"] - info["ours"]
        else:
            # Group 64 full review (FX4): a mark from before the full review keeps
            # no `ours`; it showed the change up to its `now`, FCC's charges in it.
            was = float(mark["now"]) - float(mark["then"])
            seen = info["now"] - info["then"]
    except (TypeError, ValueError, KeyError):
        return False
    return abs(seen - was) <= 0.02


def _held_midway(rec, row, sid, used_now, mark, end_at, pos):
    """Decision 1 at the Apply for the line of head `pos`, when the person picked the spool for it and it
    didn't name it (_picked_by_hand: a head empty at the end, with two spools on it, or changed with nobody
    asked; Spoolman silent as the print ended), or, for the spool's own row, on a card with no end of its own
    to go by or where it was held so before. FCC weighed the spool after that print began, or its weight
    changed since some other way: the scale has a part of its grams, and they were charged on top with no
    word. Held unsure, the grams filled in, unless the card showed that (`mark`); at 0 g when it was weighed
    after a card with no end was made. One weighed before an answered change put it on that head (_on_since)
    has none of the print in it, and is charged; not so for the grams another spool of that head couldn't
    take, which were printed before that change."""
    on = rec.get("on_since") if isinstance(rec.get("on_since"), dict) else {}
    if "any" not in on:
        return None
    cause = (rec.get("shortfall_causes") or {}).get(str(pos)) or {}
    whole = cause.get("why") in (None, "no_spool", "two_spools")        # every spool's of that head
    stamp = weigh_stamps.weighed_after(sid, on.get(f"{pos}:{sid}", on["any"]) if whole else on["any"])
    info = {"sid": sid, "toolhead": _hold_head(rec, row, sid), "then": None, "now": round(used_now, 2), "ours": 0.0}
    try:
        if not stamp:
            had = (on.get("used") or {}).get(str(sid))
            moved = (_weighed_info(sid, float(had[0]), used_now, float(had[1]))
                     if had and not weigh_stamps.weighed_after(sid, had[1]) else None)
            if moved is None or _shown_change(mark, moved) or (
                    mark is not None and mark.get("during") and mark.get("then") is None):
                return None
            return dict(info, midway=True, **{k: moved[k] for k in ("then", "now", "ours")},
                        why=f"#{sid} changed weight since this print began, and FCC can't tell whether that "
                            "counted this print")
        if end_at is not None and float(stamp["at"]) > end_at or (
                mark is not None and mark.get("stamp_at") is not None
                and float(stamp["at"]) <= float(mark["stamp_at"]) + 0.001):
            return None
    except (TypeError, ValueError, KeyError, IndexError):
        pass
    made = _end_epoch({"at": rec.get("created")}) if end_at is None else None
    if made is not None and float(stamp["at"]) > made:
        return dict(info, stamp=stamp, ended=None, source=rec.get("heads_source"))
    when = "during this print" if end_at is not None else "since this print began"
    return dict(info, midway=True, why=f"{_weighed_on(sid, stamp)}, {when}", stamp_at=stamp["at"])


def _held_at_apply(rec, row, sid, used_now, shown=None, picked=()):
    """Decision 1 at a card's Apply, under the spool's lock (Group 64 full review: RW1 /
    OR1 / SP3 / PR1, and OR2 / SP2 for a spool that left its head at a swap): the info
    to hold row `row` with when spool `sid` changed after its print ended (or, having
    left its head at a swap, was weighed on FCC after that) and the card didn't show
    that change; else None. A change the card marked (_seen_mark) is one the person saw,
    so their figure stands until the spool changes again. A card waits for its person,
    and a spool weighed meanwhile was charged the card's grams on top of the scale.
    `shown`: the spool's mark on the card's rows as they were before the picks rebuilt
    them (Group 64 full review, FX1: a redirect, or any pick, sends the rows as picks,
    which carry no mark, and a change the card showed was held again). `picked`: the lines
    the person named this spool for, which said nothing of its weighing (_held_midway)."""
    end_at = _card_end_at(rec)
    then = _card_end_used(rec, sid)
    own = _seen_mark(rec, row)
    mark = own or (shown if isinstance(shown, dict) else None)

    def once_over():
        # No print-end read, and FCC saw the print end all the same (_on_since).
        if rec.get("end_at_s") is not None:
            return None
        info = _weighed_once_over(sid, _hold_head(rec, row, sid), (rec.get("on_since") or {}).get("over"))
        try:
            if info is None or mark is not None and mark.get("stamp_at") is not None and (
                    info["stamp"]["at"] <= float(mark["stamp_at"]) + 0.001):
                return None
        except (TypeError, ValueError):
            pass
        return dict(info, now=round(used_now, 2))

    def midway():
        here = _norm_pos(row.get("position"))
        marked = here if own else _norm_pos((mark or {}).get("position"))
        again = marked == here and (mark or {}).get("during")
        for pos in [*(picked or ()), *([here] if end_at is None or again else [])]:
            # What the scale has is said of the mark's own line; that FCC can't tell, of the spool.
            seen = mark if mark is not None and (marked == pos or mark.get("known_order") is False) else None
            info = _held_midway(rec, row, sid, used_now, seen, end_at, pos)
            if info is not None:
                return info
        return None
    if then is not None and end_at is not None:
        info = _weighed_info(sid, then, used_now, end_at, rec.get("heads_source"), same_too=True)
        if info is None:
            return _held_unseen(rec, row, sid, used_now, mark) or once_over() or midway()
        if _shown_change(mark, info):
            return None
        return dict(info, toolhead=_hold_head(rec, row, sid))
    left = (rec.get("swap_left_at") or {}).get(str(sid))
    if left is None:
        return once_over() or _held_by_stamp(rec, row, sid, used_now, end_at, mark) or midway()
    stamp = weigh_stamps.weighed_after(sid, left)
    if not stamp:
        # Group 65 fix review 5 (RZ3): weighed before FCC saw a park it first met the print at.
        return _held_left_unseen(rec, row, sid, used_now, mark) or midway()
    try:
        if mark is not None and mark.get("stamp_at") is not None and stamp["at"] <= float(mark["stamp_at"]) + 0.001:
            return None
    except (TypeError, ValueError):
        pass
    return {"sid": sid, "toolhead": _hold_head(rec, row, sid), "then": None,
            "now": round(used_now, 2), "ours": 0.0, "stamp": stamp, "ended": float(left), "left": True}


def _held_left_unseen(rec, row, sid, used_now, mark):
    """Group 65 fix review 5 (RZ3): Decision 1 at the Apply for a spool that left its head at
    a swap at a park FCC first saw only when it got there (the card's `swap_left_unseen`,
    _swap_left_unseen), weighed after FCC last saw the printer and before it saw that park:
    held unsure, its grams filled in, as the builder marks such a row, unless the card
    showed that weighing. A set's spool has no row to mark, so only its Apply holds it."""
    # The card's own spans, else worked out from its swap log (a card built before they were kept).
    spans = rec.get("swap_left_unseen") or _swap_left_unseen(rec.get("swap_log")) or {}
    span = spans.get(str(sid)) if isinstance(spans, dict) else None
    try:
        frm, at = float(span[0]), float(span[1])
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    stamp = weigh_stamps.weighed_after(sid, frm)
    try:
        if not stamp or float(stamp["at"]) > at:
            return None
        if mark is not None and mark.get("stamp_at") is not None and float(stamp["at"]) <= float(mark["stamp_at"]) + 0.001:
            return None
    except (TypeError, ValueError, KeyError):
        return None
    return {"sid": sid, "toolhead": _hold_head(rec, row, sid), "then": None, "now": round(used_now, 2),
            "ours": 0.0, "stamp": stamp, "ended": frm, "back": at, "unsure": True,
            "source": rec.get("heads_source"), "unseen_stretch": True, "first_seen": True}


def _rec_seen_g(rec, row, sid):
    """Group 65 fix review 5 (RZ1): RX4's seen share at an Apply on a card that keeps no
    figures (a completion's uncharged-grams or no-spool card, seen after lost contact), from
    its `seen_by_head`: for each head, each spool FCC's record had there before it last saw
    the print and the walk's grams of that spool's own stretches up to then (fix review 6,
    RU1: a spool put on at a swap counts from that swap). 0.0 for a spool FCC saw nowhere on
    that head; None when the card kept none (the figures' share is worked out instead). A
    card from fix review 5 keeps one spool a head ({sid, grams})."""
    seen = rec.get("seen_by_head")
    if not isinstance(seen, dict):
        return None
    h = seen.get(str(_norm_pos(row.get("position"))))
    if not isinstance(h, dict):
        return 0.0
    if "sid" in h:
        g = h.get("grams") if h.get("sid") is not None and str(h.get("sid")) == str(sid) else None
    else:
        g = h.get(str(sid))
    if g is None:
        return 0.0
    try:
        return round(max(0.0, min(float(g), float(row.get("grams") or 0))), 2)
    except (TypeError, ValueError):
        return None


def _seen_by_head(start_spools, swap_log, seen, cums):
    """{str(pos): {str(sid): grams}}: for each head, each spool FCC's record had there
    before it last saw the print (progress `seen`), and the walk's grams of that spool's own
    stretches up to then: the start snapshot's spool from the start, a spool a recorded swap
    put on from that swap, a spool that went back on summed (Group 65 fix review 5, RZ1; fix
    review 6, RU1: the head's grams from the start credited the spool on it at `seen` with
    the stretches before its swap). `cums`: the download's {point: {pos: grams}} at every
    swap and at `seen`. {} when FCC can't say; a head whose figures are missing is left out."""
    if seen is None or not isinstance(cums, dict):
        return {}
    try:
        seen_pt = _swap_point({"progress": float(seen)})
        at_seen = cums.get(seen_pt)
        if seen_pt is None or not isinstance(at_seen, dict):
            return {}
        start = _start_map(start_spools)
        events = _swaps_by_position([ev for ev in swap_log or [] if isinstance(ev, dict)
                                     and _swap_point(ev) is not None and _swap_point(ev) <= seen_pt + 1e-9])
        out = {}
        for pos in set(start) | set(events):
            spans, sid, frm = [], start.get(pos), 0.0
            for ev in events.get(pos) or []:
                pt = _swap_point(ev)
                spans.append((sid, frm, pt))
                sid, frm = ev.get('to_sid'), pt
            spans.append((sid, frm, seen_pt))
            per = {}
            for s_id, a, b in spans:
                if s_id is None:
                    continue
                g_b = _cum_at(at_seen if b == seen_pt else cums.get(b), pos)
                g_a = 0.0 if a <= 1e-9 else _cum_at(cums.get(a), pos)
                if g_b is None or g_a is None:
                    per = None
                    break
                per[str(s_id)] = round(per.get(str(s_id), 0.0) + max(0.0, float(g_b) - float(g_a)), 4)
            if per:
                out[str(_norm_pos(pos))] = per
        return out
    except (TypeError, ValueError):
        return {}


def _held_by_stamp(rec, row, sid, used_now, end_at, mark):
    """Decision 1 at the Apply for a spool the card kept no print-end weight for (Group
    65 review, OR1): a card with no print-end read (a "couldn't measure" card worked
    out from its file), or a spool the read didn't name. Only a weighing FCC itself
    made after the card's end moment can be seen: it counted the spool's share, so the
    row is held at 0 g. Any other change can't be told without the weight then. On a
    card whose end moment is the last time FCC saw the print (`end_at_source` "seen",
    an end it saw only after losing contact), a weighing before FCC saw the printer
    again (`end_back_at_s`) can't be placed against the print, so it is held unsure,
    the print's grams filled in (Group 65 fix review, RC5: such a spool weighed before
    it printed was held at 0 g as already counted)."""
    if end_at is None:
        return _held_unseen(rec, row, sid, used_now, mark)
    stamp = weigh_stamps.weighed_after(sid, end_at)
    if not stamp:
        return _held_unseen(rec, row, sid, used_now, mark)
    try:
        if (mark is not None and mark.get("stamp_at") is not None
                and stamp["at"] <= float(mark["stamp_at"]) + 0.001):
            return None
    except (TypeError, ValueError):
        pass
    back = rec.get("end_back_at_s")
    try:
        unsure = back is not None and float(stamp["at"]) <= float(back)
    except (TypeError, ValueError):
        unsure = False
    out = {"sid": sid, "toolhead": _hold_head(rec, row, sid), "then": None, "now": round(used_now, 2),
           "ours": 0.0, "stamp": stamp, "ended": float(end_at), "back": back, "unsure": unsure,
           "source": rec.get("heads_source") or rec.get("end_at_source")}
    if unsure and _seen_progress(rec.get("lost_contact")) is not None:
        # Group 65 fix review 3 (RX4): the end moment is when FCC last saw the print, so what it
        # saw printed by then came before the weighing. Fix review 4 (RY2): only for the spool
        # FCC saw on the head then. Fix review 5 (RZ1): a card with no figures keeps its own.
        own = _rec_seen_g(rec, row, sid)
        out.update(unseen_stretch=True,
                   seen_g=own if own is not None else _seen_share_on_head(
                       row, sid, rec.get("progress"), _seen_progress(rec.get("lost_contact")),
                       rec.get("figures"), rec.get("start_spools"), rec.get("swap_log")))
    return out


def _unsure_weighed_words(info, grams, seen_g=None):
    """Decision 1's words for a spool FCC weighed while it couldn't see the print, after
    it last saw it and before it saw the printer again (Group 65 fix review, RC5). With
    `seen_g` (Group 65 fix review 3, RX4), the grams FCC saw printed before it lost sight
    of the print, which the scale counted: only the rest is FCC's to wonder about."""
    stamp = info.get('stamp') or {}
    if info.get('first_seen'):
        # Group 65 fix review 4 (WY6): a print FCC first saw at its park, or (Group 72) one that
        # went on and stopped again unseen: it saw only the printer before, or an older stop.
        lead = (f"#{info.get('sid')} on {info.get('toolhead') or 'its head'} was weighed on {stamp.get('how')} at "
                f"{_clock(stamp.get('at'))}, after FCC last saw the printer (at {_clock(info.get('ended'))}) and "
                f"before it saw this print stopped (at {_clock(info.get('back'))})")
        return f"{lead}, so FCC can't tell whether the scale counted this print's {grams:.2f} g"
    lead = (f"#{info.get('sid')} on {info.get('toolhead') or 'its head'} was weighed on {stamp.get('how')} at "
            f"{_clock(stamp.get('at'))}, after FCC last saw the print (at {_clock(info.get('ended'))}) and before "
            f"it saw the printer again (at {_clock(info.get('back'))})")
    if seen_g is not None and seen_g > 0.005:
        return (f"{lead}: the scale counted the {seen_g:.2f} g FCC saw printed by then, and FCC can't tell "
                f"whether it counted the other {max(0.0, grams - seen_g):.2f} g, which are filled in")
    return f"{lead}, so FCC can't tell whether the scale counted this print's {grams:.2f} g"


def _seen_weighed_words(info, grams):
    """Decision 1's words for a spool FCC weighed after it last saw the print, every gram
    on its row printed before that (Group 65 fix review 3, RX4): the scale counted them."""
    stamp = info.get('stamp') or {}
    return (f"#{info.get('sid')} on {info.get('toolhead') or 'its head'} was weighed on {stamp.get('how')} at "
            f"{_clock(stamp.get('at'))}, after FCC last saw the print (at {_clock(info.get('ended'))}), so the "
            f"scale already counted the {grams:.2f} g it printed by then")


def _seen_share_g(row, card_point, seen, figures, walked_at=None):
    """Group 65 fix review 3 (RX4): the grams of `row` printed by the progress FCC last
    saw (`seen`, 0..1). A weighing after FCC last saw the print counted them. The whole
    row when the card ends at or before that progress (a card worked out at it); else,
    from the card's figures, each stretch's share up to it (the walk's grams at `seen`
    less those where the stretch began). `walked_at(pos, x)`: the walk's grams instead
    (a completion's, measured at its swaps and that progress). None when FCC can't work
    it out (no progress, or no figure for a stretch that crosses it): the row is then
    held as before."""
    try:
        grams = float(row.get('grams') or 0)
        seen = float(seen)
        card_point = float(card_point)
    except (TypeError, ValueError):
        return None
    if card_point <= seen + 1e-6:
        return round(grams, 2)
    pos = str(_norm_pos(row.get('position')))

    def walked(x):
        if x <= 1e-9:
            return 0.0
        if walked_at is not None:
            return walked_at(pos, x)
        return _grams_at_basis(figures or {}, max(0.0, min(100.0, x * 100.0))).get(pos)
    segs = row.get('segments') if isinstance(row.get('segments'), list) else None
    try:
        if segs:
            total = 0.0
            for s in segs:
                if not isinstance(s, dict) or s.get('grams') is None:
                    return None
                start = 0.0 if s.get('from') is None else float(s['from'])
                end = card_point if s.get('to') is None else float(s['to'])
                if end <= seen + 1e-6:
                    total += float(s['grams'])
                elif start < seen - 1e-6:
                    a, b = walked(seen), walked(start)
                    if a is None or b is None:
                        return None
                    total += max(0.0, a - b)
            return round(min(total, grams), 2)
        g = walked(seen)
    except (TypeError, ValueError):
        return None
    return None if g is None else round(min(max(0.0, float(g)), grams), 2)


def _seen_on_head(sid, row, seen, start_spools, swap_log):
    """Group 65 fix review 4 (RY2): whether spool `sid` is the one FCC's record had on
    `row`'s head when it last saw the print (progress `seen`): the start snapshot
    advanced by each swap recorded by then. A split row's own stretches say what it
    printed when (_seen_share_g), so a split row always counts."""
    segs = row.get('segments')
    if isinstance(segs, list) and segs:
        return True
    try:
        seen = float(seen)
    except (TypeError, ValueError):
        return False
    # A swap FCC couldn't see (Group 72) came after the last sight of the print it names.
    log = [ev for ev in swap_log or [] if isinstance(ev, dict) and _swap_point(ev) is not None
           and _swap_point(ev) <= seen + (-1e-6 if ev.get('unplaced') else 1e-6)]
    on = _start_mapping(start_spools, log).get(_norm_pos(row.get('position')))
    return on is not None and str(on) == str(sid)


def _seen_share_on_head(row, sid, card_point, seen, figures, start_spools, swap_log, walked_at=None):
    """RX4's seen share (_seen_share_g) only for a spool FCC saw on the row's head when it
    last saw the print (Group 65 fix review 4, RY2: a set's spool loaded while FCC
    couldn't see the print was said to have printed what FCC saw the start spool print,
    0 g filled in under words saying FCC knew the order). Any other spool printed none
    of it: 0.0, so a weighing of it while FCC couldn't see the print is held unsure, its
    grams filled in. None when FCC last saw no progress."""
    if seen is None:
        return None
    if not _seen_on_head(sid, row, seen, start_spools, swap_log):
        return 0.0
    return _seen_share_g(row, card_point, seen, figures, walked_at=walked_at)


def _seen_progress(lost_contact):
    """The progress FCC last saw a print at, from its lost_contact facts, else None."""
    lc = lost_contact if isinstance(lost_contact, dict) else {}
    try:
        return float(lc["progress"]) if lc.get("progress") is not None else None
    except (TypeError, ValueError):
        return None


def _cum_at(cum, pos):
    """A head's grams in one of the download's cumulative figures ({tool: grams}),
    matched on the position's one form, else None."""
    for k, v in (cum or {}).items():
        if _norm_pos(k) == _norm_pos(pos):
            try:
                return float(v)
            except (TypeError, ValueError):
                return None
    return None


def _weighed_unseen(heads, usage_map, unseen, seen_cum):
    """Group 65 fix review 3 (RX2): {position: info} for a finish FCC saw only after it
    lost sight of the print: each used head whose one spool FCC weighed while it couldn't
    see the print (_unseen_weighing), as Decision 1's holds are shaped, with what FCC saw
    printed before that (`seen_cum`, the download's grams at the progress FCC last saw;
    None when it gave none: the whole print is then filled in). A head holding two spools
    is the 22.3 check's or the no-spool card's. Never raises."""
    out = {}
    try:
        for h in heads or []:
            if not isinstance(h, dict) or len(_head_sids(h)) != 1:
                continue
            pos = _norm_pos(h.get('position'))
            used = next((g for p, g in (usage_map or {}).items() if _norm_pos(p) == pos), 0) or 0
            if float(used) <= 0:
                continue
            sid = _head_sids(h)[0]
            stamp = _unseen_weighing(sid, unseen)
            if not stamp:
                continue
            out[pos] = {"sid": sid, "toolhead": h.get('toolhead'), "then": None, "now": None, "ours": 0.0,
                        "stamp": stamp, "ended": unseen[0], "back": unseen[1], "unsure": True,
                        "unseen_stretch": True, "seen_g": _cum_at(seen_cum, pos), "source": "back"}
    except Exception as e:
        state.logger.debug(f"unseen weighing check skipped: {e}")
        return {}
    return out


def _unseen_mark(info, grams, seen_g):
    """Group 65 fix review 3 (RX4): a row's Decision 1 mark and its box's figure for a
    spool FCC weighed while it couldn't see the print. What FCC saw printed before it
    lost sight of the print came before the weighing: known, 0 g. Only the rest is
    unsure, and only that is filled in."""
    stamp = info.get("stamp") or {}
    if seen_g is not None and grams - seen_g <= 0.005:
        return ({"words": _seen_weighed_words(info, grams), "known_order": True, "seen": True,
                 "stamp_at": stamp.get("at")}, 0.0)
    rest = round(grams - (seen_g or 0.0), 2)
    mark = {"words": _unsure_weighed_words(info, grams, seen_g), "known_order": False, "unseen": True,
            "stamp_at": stamp.get("at")}
    if seen_g is not None and seen_g > 0.005:
        mark["seen_g"] = round(seen_g, 2)
    return mark, rest


def _held_mark(late, grams):
    """The row's new Decision 1 mark and its grams box's figure after a hold at Apply."""
    unsure = bool(late.get("unsure"))
    stamp = late.get("stamp") or {}
    if unsure and late.get("unseen_stretch"):
        # Group 65 fix review 3 (RX4): a weighing while FCC couldn't see the print counted
        # what FCC saw printed by then.
        seen_g = late.get("seen_g")
        if seen_g is not None:
            seen_g = min(float(seen_g), float(grams or 0))
        mark, fill = _unseen_mark(late, round(float(grams or 0), 2), seen_g)
        mark.update({"then": late.get("then"), "now": late.get("now"), "ours": late.get("ours"), "left": False})
        return {"weighed": mark, "prefill": fill}
    if late.get("midway"):
        return {"weighed": {"words": _weighed_words(late, grams), "known_order": False, "during": True,
                            "stamp_at": late.get("stamp_at"),
                            **({k: late.get(k) for k in ("then", "now", "ours")} if late.get("then") is not None
                               else {})}, "prefill": round(float(grams or 0), 2)}
    words = (_unsure_weighed_words(late, grams) if unsure
             else _left_weighed_words(late, grams) if late.get("left") else _weighed_words(late, grams))
    known = bool(stamp) and not unsure
    return {"weighed": {"words": words, "known_order": known, "then": late.get("then"),
                        "now": late.get("now"), "ours": late.get("ours"), "stamp_at": stamp.get("at"),
                        "left": bool(late.get("left")), "unseen": unsure},
            "prefill": 0.0 if known else round(float(grams or 0), 2)}


def _end_watch(heads, end_heads):
    """The print-end read's used weights for the apply's own check (Group 64 review,
    S4): {"used": {sid: grams}, "end_at": epoch}, or None (no print-end read, no
    moment, or no used weight kept)."""
    end_at = _end_epoch(end_heads) if heads is not None else None
    if end_at is None:
        return None
    used = {}
    for h in heads or []:
        if isinstance(h, dict) and isinstance(h.get('used'), dict):
            for k, v in h['used'].items():
                used[str(k)] = v
    return {"used": used, "end_at": end_at, "source": (end_heads or {}).get('source')} if used else None


def _changed_since_check(watch, sid, used):
    """Group 64 review (S4): _weighed_info for spool `sid` as the apply reads it
    under its lock (`used`), against the print-end read (`watch`, _end_watch). None
    when there is nothing to compare, or nothing changed and FCC didn't weigh it since."""
    if not watch:
        return None
    then = (watch.get("used") or {}).get(str(sid))
    if then is None or watch.get("end_at") is None:
        return None
    try:
        return _weighed_info(sid, float(then), float(used), watch["end_at"], watch.get("source"), same_too=True)
    except (TypeError, ValueError):
        return None


def _weighed_since_end(heads, end_at, source=None):
    """Decision 1 (Group 64; Derek, 2026-11-20): {position: info} for each head
    spool whose used weight changed between the print-end read (which kept it,
    `used`, 64.3 (1)) and now: FCC charges a print on top of the used weight as
    Spoolman has it at the charge, so a spool weighed after the print ended would
    count the print twice. FCC's own charges since the end read are no weighing:
    they come off the change (_weighed_info; Group 64 review, S1). info is
    {sid, toolhead, then, now, ours, stamp, ended}:
    `stamp` is FCC's own weighing of the spool after the print ended
    (weigh_stamps.weighed_after: then its grams default to 0, the scale having
    counted them, its weight changed or not), or None when FCC can't tell the change's order (a weight typed
    in Spoolman's own page, an edit FCC didn't stamp: the grams default to the
    print's). One read of the spool list, a spool archived since read on its own;
    a head whose end read kept no used weight, or a list FCC can't read, is not
    checked (charged as before). Never raises."""
    out = {}
    if end_at is None:
        return out          # no print-end moment (a read after the download): nothing to compare
    try:
        checked = [h for h in heads or [] if isinstance(h, dict) and isinstance(h.get('used'), dict)
                   and h.get('sid') is not None and str(h.get('sid')) in h['used']]
        if not checked:
            return out
        with spoolman_api.one_spool_list_read() as read:
            if read.spools() is None:
                return out
            for h in checked:
                sid = h['sid']
                rec = read.record(sid)
                if not isinstance(rec, dict):
                    rec = spoolman_api.get_spool(sid)     # archived since: not in the list
                if not (isinstance(rec, dict) and str(rec.get('id')) == str(sid)) \
                        or rec.get('used_weight') is None:
                    continue
                try:
                    then = float(h['used'][str(sid)])
                    now = float(rec['used_weight'])
                except (TypeError, ValueError):
                    continue
                info = _weighed_info(sid, then, now, end_at, source, same_too=True)
                if info is not None:
                    out[_norm_pos(h.get('position'))] = dict(info, toolhead=h.get('toolhead'))
    except Exception as e:
        state.logger.debug(f"Decision 1's check of the heads skipped: {e}")
        return {}
    return out


def _after_words(source):
    """Decision 1's "after ..." for the moment the heads were read (Group 64 full
    review, WD2): "after this print ended" for a print-end read, else the card's own
    words for where they were read ("after the printer paused" for a park read, which
    a cancel from the printer's prompt takes: the print ended later, and a weighing
    during the pause was said to be after it)."""
    if source in (None, "print_end"):
        return "after this print ended"
    when = _HEADS_WORDS.get(source) or _HEADS_WORDS["late"]
    return "after " + when[len("when "):] if when.startswith("when ") else f"after FCC read the heads {when}"


def _weighed_words(info, grams):
    """What a held spool's line and log line say (Decision 1), the person's words."""
    sid, head = info.get('sid'), info.get('toolhead') or "its head"
    if info.get('midway'):
        why = info['why']
        return (f"{why}'s {grams:.2f} g" if why.endswith("counted this print") else
                f"{why}, and FCC can't tell how much of this print's {grams:.2f} g the scale counted")
    ended = f" (at {_clock(info['ended'])})" if info.get('ended') else ""
    # Group 72: a spool that came off its head at an answered swap, and changed after that.
    after = "after it came off" if info.get('left') else _after_words(info.get('source'))
    stamp = info.get('stamp')
    if stamp:
        return (f"#{sid} on {head} was weighed on {stamp.get('how')} at {_clock(stamp.get('at'))}, "
                f"{after}{ended}, so the scale already counted its {grams:.2f} g")
    if info.get('then') is None:
        return (f"#{sid} on {head} may have changed weight {after}{ended}, and FCC can't tell whether the scale "
                f"counted this print's {grams:.2f} g")
    by_fcc = _fcc_changes_words(info)
    return (f"#{sid} on {head} changed weight {after}{ended} ({info.get('then'):.2f} g "
            f"used then, {info.get('now'):.2f} g now{by_fcc}), and FCC can't tell whether the scale "
            f"counted this print's {grams:.2f} g")


def _fcc_changes_words(info):
    """", 12.40 g of it charged by FCC since" and / or ", FCC itself moved its used weight
    65.00 g up since" for a held spool's line: FCC's charges and its own moves of the used
    weight since the print's end read, each named for what it is (Group 66.10 review, A6:
    a Prusament total corrected keeping the grams left read as a charge, and a move down
    wasn't said). An info from before kept them together in `ours`, read as charges."""
    def num(key):
        try:
            return float(info.get(key) or 0)
        except (TypeError, ValueError):
            return 0.0
    if 'charged' in info or 'moved' in info:
        charged, moved = num('charged'), num('moved')
    else:
        charged, moved = num('ours'), 0.0
    parts = []
    if charged > _WRITE_EPS:
        parts.append(f"{charged:.2f} g of it charged by FCC since")
    if abs(moved) > _WRITE_EPS:
        parts.append(f"FCC itself moved its used weight {abs(moved):.2f} g {'up' if moved > 0 else 'down'} since")
    return (", " + ", and ".join(parts)) if parts else ""


def _unseen_stretch(lost_contact):
    """(start, back): the stretch FCC couldn't see a print in, from a card's lost_contact
    (the last time FCC saw it, else its first failed probe, to when FCC saw the printer
    again), else None (Group 65 fix review 2, AV3 / RE3)."""
    lc = lost_contact if isinstance(lost_contact, dict) else {}
    try:
        start = lc.get('seen_at') if lc.get('seen_at') is not None else lc.get('lost_at')
        back = lc.get('back_at')
        if start is None or back is None or float(back) <= float(start):
            return None
        return float(start), float(back)
    except (TypeError, ValueError):
        return None


def _unseen_weighing(sid, stretch):
    """FCC's own last weighing of spool `sid` when it falls inside an unseen stretch, else
    None: FCC can't tell whether it came before or after the print used the spool."""
    if not stretch:
        return None
    stamp = weigh_stamps.weighed_after(sid, stretch[0])
    try:
        return stamp if stamp and float(stamp["at"]) <= stretch[1] else None
    except (TypeError, ValueError, KeyError):
        return None


def _held_unseen(rec, row, sid, used_now, mark):
    """Decision 1 at the Apply for a spool FCC weighed while it couldn't see the print, on a
    card seen only after lost contact (Group 65 fix review 2, AV3 / RE3: the 'back' read
    already held the weighing, so nothing changed after it, and the print was charged on
    top): held unsure, unless the card showed that weighing."""
    stretch = _unseen_stretch(rec.get("lost_contact"))
    stamp = _unseen_weighing(sid, stretch)
    if not stamp:
        return None
    try:
        if (mark is not None and mark.get("stamp_at") is not None
                and float(stamp["at"]) <= float(mark["stamp_at"]) + 0.001):
            return None
    except (TypeError, ValueError):
        pass
    return {"sid": sid, "toolhead": _hold_head(rec, row, sid), "then": None, "now": round(used_now, 2),
            "ours": 0.0, "stamp": stamp, "ended": stretch[0], "back": stretch[1], "unsure": True,
            "source": rec.get("heads_source"), "unseen_stretch": True,
            # Group 65 fix review 3 (RX4): what FCC saw printed before it lost sight of the print.
            # Fix review 4 (RY2): only for the spool FCC saw on the head then. Fix review 5 (RZ1):
            # a card with no figures keeps its own (seen_by_head).
            "seen_g": _rec_seen_g(rec, row, sid) if _rec_seen_g(rec, row, sid) is not None
            else _seen_share_on_head(row, sid, rec.get("progress"), _seen_progress(rec.get("lost_contact")),
                                     rec.get("figures"), rec.get("start_spools"), rec.get("swap_log"))}


def _mark_weighed_rows(rows, heads, end_at, left_at=None, source=None, back_spans=None, unseen=None,
                       seen_share=None, left_unseen=None, swap_log=None, began=None, start_spools=None):
    """Decision 1 on a review card (Group 64): each row whose spool changed weight
    since the print-end read (_weighed_since_end) carries `weighed` (the words, and
    whether FCC knows the weighing came after the print) and `prefill`, what its
    grams box is filled in with: 0 g when FCC weighed it after the end (the scale
    counted the print), else the row's grams. The row's own `grams` stay the print's,
    so the card's total and its shortfall still count them. Returns the rows.
    `seen_share`: row -> the grams of it FCC saw printed before it lost sight of the
    print (_seen_share_g), for a card seen only after lost contact (`unseen`).
    `swap_log`: the card's, for a split row whose spool changed weight in a way none of
    these can place (Group 72, _row_doubt): its grams stay filled in, with the warning.
    `began`: what FCC kept of the print's start, for the same on a head that never changed.
    `start_spools`: the spools on the heads then, for its words."""
    weighed = _weighed_since_end(heads, end_at, source) if rows else {}
    # By spool, not by head: a row may name the head its spool was on first (Group 72).
    weighed = {str(info.get('sid')): info for info in weighed.values()}
    for r in rows or []:
        info = weighed.get(str(r.get('sid')))
        if not info:
            continue
        grams = round(float(r.get('grams') or 0), 2)
        r["weighed"] = {"words": _weighed_words(info, grams), "known_order": bool(info.get("stamp")),
                        "then": info.get("then"), "now": info.get("now"), "ours": info.get("ours"),
                        "stamp_at": (info.get("stamp") or {}).get("at")}
        r["prefill"] = 0.0 if info.get("stamp") else grams
    # A card with no print-end read: FCC saw the print end all the same.
    for r in rows or []:
        over = (began or {}).get("over") if end_at is None else None
        info = _weighed_once_over(r.get('sid'), r.get('toolhead'), over)
        if info is not None:
            r["weighed"] = {"words": _weighed_words(info, round(float(r.get('grams') or 0), 2)), "known_order": True,
                            "stamp_at": info["stamp"].get("at")}
            r["prefill"] = 0.0
    # Group 64 full review (OR2 / SP2): a row whose spool left its head at a swap
    # (`left_at`, _swap_left_at) and was weighed on FCC after that: the scale counted
    # its share. A change with no stamp can't be told (no read of it was kept then).
    for r in rows or []:
        at = (left_at or {}).get(str(r.get('sid')))
        if r.get("weighed") or at is None:
            continue
        stamp = weigh_stamps.weighed_after(r.get('sid'), at)
        # Never against the row's own stretches (Group 72): a claim to know fills in 0 g.
        if not stamp or swap_log and _row_doubt(r, swap_log, end_at, began, start_spools):
            continue
        grams = round(float(r.get('grams') or 0), 2)
        info = {"sid": r.get('sid'), "toolhead": r.get('toolhead'), "stamp": stamp, "ended": at}
        r["weighed"] = {"words": _left_weighed_words(info, grams), "known_order": True, "left": True,
                        "stamp_at": stamp.get("at")}
        r["prefill"] = 0.0
    # Group 65 fix review 4 (WY6): a row whose spool left its head at a swap at a park FCC
    # first saw only when it got there (`left_unseen`, _swap_left_unseen), weighed on FCC
    # after FCC last saw the printer and before it saw that park: at the prompt (its share
    # counted) or before the print (not), FCC can't tell. Held unsure, its grams filled in;
    # a weighing after FCC saw the park is the left mark's above.
    for r in rows or []:
        span = (left_unseen or {}).get(str(r.get('sid')))
        if r.get("weighed") or not span:
            continue
        stamp = weigh_stamps.weighed_after(r.get('sid'), span[0])
        try:
            if not stamp or float(stamp.get("at")) > span[1]:
                continue
        except (TypeError, ValueError):
            continue
        grams = round(float(r.get('grams') or 0), 2)
        info = {"sid": r.get('sid'), "toolhead": r.get('toolhead'), "stamp": stamp, "ended": span[0],
                "back": span[1], "first_seen": True}
        r["weighed"], r["prefill"] = _unseen_mark(info, grams, None)
    # Group 64 full review (FX5): a row whose spool left its head at a swap, was
    # weighed on FCC while it was off, and went back on later in the print (`back_spans`,
    # _swap_back_spans): the scale counted every stretch before it left, so only the
    # stretches after it went back on are filled in. Its row had no mark, and the
    # stretch before was charged on top of the scale.
    for r in rows or []:
        spans = (back_spans or {}).get(str(r.get('sid')))
        if r.get("weighed") or not spans:
            continue
        segs = r.get('segments') if isinstance(r.get('segments'), list) else []
        if not segs or any(not isinstance(s, dict) or s.get('grams') is None for s in segs):
            continue
        for left_t, back_t, cut, how in reversed(spans):
            stamp = weigh_stamps.weighed_after(r.get('sid'), left_t)
            if not stamp:
                continue
            after = round(sum(float(s['grams']) for s in segs
                              if s.get('from') is not None and float(s['from']) >= cut - 1e-6), 2)
            # Weighed after it went back on: the scale has it all if it printed nothing since (a
            # print cancelled at that stop; Group 72), else FCC can't tell how much.
            # Its weight changed again since then, in a way FCC can't place: as much (_row_doubt).
            late = float(stamp.get("at") or 0) > back_t
            if after > _WRITE_EPS and (late or swap_log and _row_doubt(r, swap_log, end_at, began, start_spools)):
                continue
            grams = round(float(r.get('grams') or 0), 2)
            info = {"sid": r.get('sid'), "toolhead": r.get('toolhead'), "stamp": stamp, "left": left_t,
                    "ended": left_t, "back": back_t, "how": how}
            # `back` (Group 64 fix review 2, CX4): the page words this mark as its own
            # kind; what it fills in is the stretch the scale didn't count, never 0 g.
            gone = late and how != "again"
            r["weighed"] = {"words": _left_weighed_words(info, grams) if gone
                            else _back_weighed_words(info, grams, after), "known_order": True, "left": True,
                            "back": not gone, "stamp_at": stamp.get("at"),
                            **({"again": True} if how == "again" else {})}
            r["prefill"] = after
            break
    # Group 65 fix review 2 (AV3 / RE3): a row whose spool FCC weighed while it couldn't see
    # the print (`unseen`, _unseen_stretch), said as such. Group 65 fix review 3: last, so a
    # mark FCC can place by a recorded swap (left at a swap, or off its head between two)
    # stands (AX1 / RX1: the swap came before the weighing, so its share was counted), and
    # what FCC saw printed before it lost sight of the print is counted too, 0 g, only the
    # rest filled in as a weighing FCC can't place (RX4).
    for r in rows or []:
        if r.get("weighed"):
            continue
        stamp = _unseen_weighing(r.get('sid'), unseen)
        if not stamp:
            continue
        grams = round(float(r.get('grams') or 0), 2)
        info = {"sid": r.get('sid'), "toolhead": r.get('toolhead'), "stamp": stamp, "ended": unseen[0],
                "back": unseen[1]}
        seen_g = seen_share(r) if callable(seen_share) else None
        r["weighed"], r["prefill"] = _unseen_mark(info, grams, seen_g)
    for r in rows or []:
        if r.get("weighed") or not (swap_log or began):
            continue
        info = _row_doubt(r, swap_log, end_at, began, start_spools)
        mark = None if info else _row_mark(r, swap_log, start_spools)
        if mark:
            r["weighed"], r["prefill"] = mark
        elif info:
            rest = round(float(r.get('grams') or 0) - info["counted"], 2)
            before = (f": the scale counted the {info['counted']:.2f} g it had printed by {_clock(info['by'])}, and FCC "
                      f"can't tell how much of the other {rest:.2f} g, which are filled in" if info["counted"] else "")
            r["weighed"] = {"words": info["why"] + before, "known_order": False, "during": True,
                            "stamp_at": info.get("stamp_at")}
            r["prefill"] = rest
    return rows


@_sharing_one_list_read
def _row_notes_after_end(printer_name, fb_url, heads, rows, words):
    """D1 on a card: {sid: note} for each row whose head holds another spool now
    than the one the print-end read named. The row keeps the print-end spool."""
    sids = {str(r.get('sid')) for r in rows or []}
    notes = {}
    for head, now in _changed_since_end(printer_name, fb_url, heads):
        if str(head.get('sid')) in sids:
            notes.setdefault(str(head['sid']), []).append(
                f"#{now} is on {head.get('toolhead')} now; #{head['sid']} was on it {words['end']}.")
    return {k: " ".join(v) for k, v in notes.items()}


def _merge_notes(*maps):
    out = {}
    for m in maps:
        for k, v in (m or {}).items():
            out[k] = f"{out[k]} {v}" if k in out else v
    return out


def _say_changed_since_end(printer_name, changes, details, words):
    """D1 on a completion: one Activity Log line per head whose spool changed after
    the print-end read, once the print's grams went to the spool that was on it
    then. Never raises: the spools are already charged."""
    try:
        took = [(head, now) for head, now in changes
                if any(str(d.get('sid')) == str(head.get('sid'))
                       and _norm_pos(d.get('position')) == _norm_pos(head.get('position'))
                       for d in details or [])]
        names = _spool_names([s for head, now in took for s in (now, head.get('sid'))])
        for head, now in took:
            holds, was = (_named(f"#{s}", names) for s in (now, head.get('sid')))
            state.add_log_entry(
                f"ℹ️ {_esc(printer_name)}: {_esc(head.get('toolhead'))} now holds {holds}; "
                f"FCC charged {was}, which was on it {words['end']}.", "INFO")
    except Exception as e:
        try:
            state.logger.debug(f"D1 line skipped for {printer_name}: {e}")
        except Exception:
            pass


def _validated_start_spools(src, job_id):
    """Return src's `start_spools` snapshot ONLY if it belongs to `job_id`, else None.
    `src` is the tracker entry (restart) or the fire dict (live edge). Both job_id
    sides are str-coerced — get_printer_job can hand back an int job_id while
    `snapshot_job` is stored as a string, so a bare == would silently invalidate a
    good snapshot (int 9 != '9'). Guards a stale snapshot from a previous job."""
    if not src:
        return None
    if str(src.get('snapshot_job')) != str(job_id):
        return None
    return src.get('start_spools')


def _validated_swap_log(src, job_id):
    """22.3(b): return src's `swap_log` (ordered mid-print swap events) ONLY if its
    snapshot belongs to `job_id`. swap_log is captured under the same `snapshot_job`
    as start_spools and popped alongside it on a job change, so it shares the guard —
    a stale log from a previous job is never carried into a completion deduct."""
    if not src:
        return None
    if str(src.get('snapshot_job')) != str(job_id):
        return None
    return src.get('swap_log')


def _is_sid_swap(before, after):
    """True iff `before`→`after` is a confident, clean 1→1 spool change at one toolhead
    position: both sides present (a None = an EMPTY or ambiguous toolhead, never a
    confident swap) AND different. Compared as STRINGS so (a) a JSON int↔str round-trip
    can't make the same sid read as changed, and (b) a non-numeric sid can never raise —
    the bare `int(a) != int(b)` this replaces could throw a ValueError that the callers'
    best-effort `except` swallowed into a SILENT full-footer auto-apply (the exact
    mis-attribution the swap guard exists to prevent). Single source of truth for "did the
    spool at this position change", shared by the capture (_record_swap_events) and the
    completion-time detector (deduct_completed_print) so the two can't drift."""
    return before is not None and after is not None and str(before) != str(after)


def _park_mapping(park_heads):
    """Group 64.3 (4): {position(str): the one spool on it, or None} from a park read
    (`park_heads['heads']`), for the resume's swap check; None when it holds none."""
    heads = (park_heads or {}).get("heads") if isinstance(park_heads, dict) else None
    if not isinstance(heads, list) or not heads:
        return None
    out = {}
    for h in heads:
        if not isinstance(h, dict) or h.get("position") is None:
            continue
        sids = _head_sids(h)
        pos = str(_norm_pos(h.get("position")))
        out[pos] = sids[0] if len(sids) == 1 and pos not in out else None
    return out or None


def _record_swap_events(entry, end_snap, progress, runout=False, before=None, at=None, unseen_from=None):
    """22.3(b): append ordered mid-print spool-swap events to entry['swap_log'] by
    diffing a resume-time snapshot (`end_snap` = {position: loaded sid or None}) against
    the mapping in effect for the segment just printed — start_spools advanced by the
    destination (`to_sid`) of any prior swap at each position. Only a clean 1→1 sid
    change flags: None on EITHER side (an empty or ambiguous toolhead) is not a
    confident swap, mirroring the completion-time guard. Mutates `entry` in place; the
    caller holds the tracker lock. Returns the count of new events appended.

    Each event is {seq, position, progress, from_sid, to_sid}. `progress` is the
    boundary % at the pause (the segment that just ended reached it); `seq` is the
    append order so a downstream apportionment can align segment k → the spool loaded
    after the k-th resume. Detection only fires when the spool MAPPING changes — i.e.
    an FCC eject/load at the pause updates Spoolman `location`; a purely physical roll
    swap with no FCC action is invisible (documented limitation, same as 22.3(c)).

    `before` (Group 64.3 (4)): the mapping read when the printer first parked at
    ATTENTION (_park_mapping), the spools that were feeding the segment when it
    stopped; it stands for the start mapping advanced by the swaps, position by
    position, where it names one.

    `at` (Group 64 full review, OR2 / SP2): when the printer stopped printing for this
    pause (print_monitor's `paused_at`), kept on each event as `at`: the end of the
    share of the spool the swap took off, so a weighing of it after that moment is one
    the scale counted its share in (Decision 1, _swap_left_at). `back_at` (Group 64 fix
    review 2, CS1): when the print resumed, the event's own recording moment, which
    ends the time the spool it put on was off a head (_swap_back_spans).

    `unseen_from` (Group 65 fix review 4, WY6): for a park FCC first saw only when it got
    there (a print FCC met at its park), when FCC last saw the printer before; kept on
    each event, so a weighing of the spool a swap took off between then and `at` is one
    FCC can't place (_swap_left_unseen)."""
    start = entry.get('start_spools') or {}
    log = list(entry.get('swap_log') or [])
    # Reconstruct what the just-printed segment was feeding from: the start mapping,
    # advanced by each prior swap's destination at that position.
    running = {str(k): v for k, v in start.items()}
    for ev in log:
        running[str(ev.get('position'))] = ev.get('to_sid')
    for pos, sid in (before or {}).items():
        if sid is not None:
            running[str(pos)] = sid
    added = 0
    for pos, to_sid in end_snap.items():
        from_sid = running.get(str(pos))
        if not _is_sid_swap(from_sid, to_sid):
            continue  # empty/ambiguous on either side, or unchanged — not a swap
        log.append({
            "seq": len(log),
            "position": pos,
            "progress": float(progress or 0.0),
            "from_sid": from_sid,
            "to_sid": to_sid,
            # 22.3(b): True when this pause was an ATTENTION runout (sensor tripped) vs
            # a deliberate manual/PAUSED early swap — the split charges the run-out
            # spool the sensor→nozzle `path_filament_g` remnant only on a runout.
            "runout": bool(runout),
        })
        if at is not None:
            log[-1]["at"] = float(at)
            if unseen_from is not None:
                log[-1]["unseen_from"] = float(unseen_from)     # Group 65 fix review 4 (WY6)
        # Group 64 fix review 2 (CS1): when the print resumed (this runs at the resume),
        # the end of the time the spool this swap put on was off a head: a weighing at
        # the pause's prompt, before it went back on, is a weighing made while it was off.
        log[-1]["back_at"] = time.time()
        added += 1
    if added:
        entry['swap_log'] = log
    return added


def _log_cancel_uncomputable(printer_name, filename, reached_fraction, content, reason=None,
                             cut_fraction=None):
    """Operator-facing log for a cancel whose partial we couldn't compute,
    distinguishing the reasons so a cancel never goes SILENTLY
    un-deducted. Returns the status string the caller should surface.
      content is None      → download failed / binary .bgcode  → 'error' (WARNING)
      reason "unreadable_moves" → the footer lists filament but the walk read no
                                  extrusion at all (Group 56.2)  → 'no_usage' (WARNING)
      reason "empty_footer" → the footer lists no filament (a profile with no
                              density?)                           → 'no_usage' (WARNING)
      footer present        → genuine zero-extrusion cancel      → 'no_usage' (INFO)
      footer absent         → unrecognized gcode (non-Prusa?)    → 'no_usage' (WARNING)
    """
    pct = max(0.0, min(1.0, float(reached_fraction))) * 100
    if not content:
        state.add_log_entry(
            f"🛑 Cancelled print on {printer_name} ('{_esc(filename)}', ~{pct:.0f}%) — "
            f"couldn't fetch/parse the gcode (binary .bgcode or printer "
            f"unreachable); no partial deduct. Weigh the spool to true it up.",
            "WARNING", "ffaa00")
        return "error"
    if reason == "unreadable_moves":
        state.add_log_entry(
            f"🛑 Cancelled print on {printer_name} ('{_esc(filename)}', ~{pct:.0f}%) — "
            f"FCC couldn't read this file's moves (its footer lists filament, but the walk "
            f"found no extrusion at all), so there's no partial deduct. Weigh the spool.",
            "WARNING", "ffaa00")
        return "no_usage"
    if reason == "empty_footer":
        state.add_log_entry(
            f"🛑 Cancelled print on {printer_name} ('{_esc(filename)}', ~{pct:.0f}%) — "
            f"its filament footer lists no filament (a filament profile with no density?), "
            f"so there's no partial deduct. Weigh the spool.",
            "WARNING", "ffaa00")
        return "no_usage"
    has_footer = ('filament used [g]' in content and 'filament used [mm]' in content)
    if (has_footer and reason in (None, "nothing_reached") and cut_fraction is not None
            and prusalink_api._mmu_rule(content) and prusalink_api.pushed_before(content, cut_fraction)):
        # Group 64 review (W1): an MMU print's count leaves out its first load, as the
        # slicer's does (64.6), and that load can run into a purge line that printed.
        # Only when E moved before the cut (`cut_fraction`, the decoded file's): a
        # cancel during preheat keeps "before any extrusion" (fix review, FW1).
        state.add_log_entry(
            f"🛑 Cancelled print on {printer_name} ('{_esc(filename)}', ~{pct:.0f}%) — "
            f"no partial usage to deduct: it was cancelled within the MMU's first load, "
            f"which the slicer counts as no filament used (a purge line may have printed).",
            "INFO")
    elif has_footer and reason in (None, "nothing_reached"):
        state.add_log_entry(
            f"🛑 Cancelled print on {printer_name} ('{_esc(filename)}', ~{pct:.0f}%) — "
            f"no partial usage to deduct (cancelled before any extrusion).",
            "INFO")
    else:
        state.add_log_entry(
            f"🛑 Cancelled print on {printer_name} ('{_esc(filename)}', ~{pct:.0f}%) — "
            f"gcode has no recognized per-tool 'filament used' footer "
            f"(non-Prusa slicer?); can't compute the partial. Weigh the spool.",
            "WARNING", "ffaa00")
    return "no_usage"


def _percent_cuts(prepared):
    """Group 65.1 (1b): every whole percent 0..100 placed in the downloaded file as the
    printer's own progress is (the download's `remap`: through a .bgcode's M73 markers),
    for the review's figures. [] when the download gave no `remap` (a stand-in from
    before, a failed decode): that review keeps no figures."""
    remap = prepared.get("remap") if isinstance(prepared, dict) else None
    if not callable(remap):
        return []
    try:
        return [float(remap(p / 100.0)) for p in range(101)]
    except Exception:
        return []


def _keep_figures(printer_name, measured, by_pct, out):
    """Group 65.1 (1b): a review's figures, from the same walk as its partial:
    {"footer": {position: grams}, "by_pct": {position: [101 grams, 0% to 100%]}}, each
    percent's grams the partial's own rule (each tool's share of its whole-file walk
    reached, times its footer, never past it), keyed by position after the single-head
    fold the usage takes (_fold_sole_tool's rule: one footer tool on a one-position
    printer folds onto that position). Only footer tools with grams; nothing when
    there are none."""
    footer = {t: float(g) for t, g in (measured.get("footer") or {}).items() if (g or 0) > 0}
    if not footer:
        return
    rows = {t: [round(float((p or {}).get(t, 0.0) or 0.0), 4) for p in by_pct] for t in footer}
    sole = _sole_position(printer_name, list(footer)) if len(footer) == 1 else None
    if sole is not None:
        (tool,) = footer
        footer, rows = {sole: footer[tool]}, {sole: rows[tool]}
    out["footer"] = {str(_norm_pos(k)): round(v, 4) for k, v in footer.items()}
    out["by_pct"] = {str(_norm_pos(k)): v for k, v in rows.items()}


def _compute_cancel_usage(printer_name, filename, job_id, reached_fraction,
                          ip_address, api_key, use_footer=False, ambiguous=False,
                          swap_points=None, cums_out=None, figures_out=None):
    """Download + parse a print → (usage_map, terminal).
    On success: (usage_map, None). On a can't-compute outcome: (None, status
    dict). Shared by the cancel paths (auto-apply deduct_cancelled_print + preview
    _create_pending_cancel_review) AND the Phase-2 completion path
    (deduct_completed_print).

    use_footer=False (cancel/partial): one pass over the body (Group 56.2,
    prusalink_api.measure_filament_usage) gives each tool's share of its own
    whole-file extrusion reached by the cancel point, times the footer's grams,
    never more than the footer; a head whose whole-file walk drifts more than 2%
    from the footer gets one WARNING (_warn_parse_gap). use_footer=True (COMPLETED
    print): parse the full per-tool footer (the exact slicer estimate = what
    FilaBridge billed). Both yield {tool_index: grams} in the same space, so the
    single-tool fold + downstream resolution are identical.

    `no_usage` carries a `reason` (56.3): "no_footer" / "empty_footer" (the file's
    filament footer is missing or lists nothing) and, for a cancel, "nothing_reached"
    (the walk reads the file; nothing was extruded before the cut) or
    "unreadable_moves" (the footer lists filament but the walk found no extrusion at
    all). A completion's caller turns any of them into a review, and so does the
    cancel-review path for an `ambiguous` end (it may have been a completion), for
    every reason but "nothing_reached"; that path then logs the review's own line,
    so the cancel's "weigh the spool" line is skipped here.

    fetch_cancel_gcode transparently decodes binary G-code (.bgcode — Derek's
    whole fleet) and places the printer's progress (an M73 percent) in the decoded
    text through the file's M73 markers, so the prefix-parse runs correctly on
    real prints. The decoded text also carries the footer, so use_footer reads it
    from the same download.

    `swap_points` (hotfix 2026-11-11, scope B): the progress of each swap the
    print's swap log recorded (_swap_points), passed only when there are any.
    They are cut from the same download, remapped as the cancel's own progress
    is, and a cancel walks them in the same pass as its partial; `cums_out` (a
    dict) receives {swap point: {tool: grams used up to it}}, the figures the
    split at the swaps needs (_compute_swap_split), so nothing downloads the file
    again (it took another 20 minutes on the INDX). It is left empty when the
    usage couldn't be computed, or the file (or a stand-in for the download) gave
    no figure for every point: the review then holds those heads."""
    extra = {"extra_fractions": list(swap_points)} if swap_points else {}
    prepared = prusalink_api.fetch_cancel_gcode(
        ip_address, api_key, filename, reached_fraction, **extra)
    if isinstance(prepared, dict) and not prepared.get("gcode") and prepared.get("decode_error"):
        # Group 64.4: the file downloaded, and FCC couldn't read it. Retryable, but
        # not for 72 hours: the queue counts these on the print's record and gives
        # the print up after a few (_enqueue_cancel_fetch's `decode_error`).
        return None, {"status": "error", "reason": "undecodable", "job_id": job_id,
                      "decode_error": str(prepared.get("decode_error"))}
    if not prepared or not prepared.get("gcode"):
        # Download failed. The dominant cause is NOT a permanent error: PrusaLink
        # 404s the raw-file download while the file is the SELECTED/active print
        # — i.e. while the printer sits in STOPPED with the cancel-summary screen
        # up, which is EXACTLY when we fire (confirmed live 2026-06-11; §9.10).
        # The file un-locks once the print is cleared (→ IDLE). So this is
        # RETRYABLE: return without a terminal "weigh the spool" log and let the
        # caller stash a deferred-fetch retry (the monitor re-attempts each tick
        # once the printer leaves STOPPED). (Was an immediate terminal error.)
        return None, {"status": "error", "reason": "download_failed", "job_id": job_id}
    content = prepared["gcode"]
    # Group 65.2 (b): every file FCC reads is scanned for slicer tags FCC doesn't know
    # and tag words with no ';', before the walk's own warnings, so a cause comes
    # first. It only logs and never raises (print_file_watch.scan_tags); this try is a
    # second guard, so nothing in it can stop a charge.
    try:
        print_file_watch.scan_tags(printer_name, filename, content)
    except Exception:
        pass
    # The swap points' remapped cuts, when the download gave one for each.
    at = prepared.get("fractions") if swap_points else None
    at = list(at) if isinstance(at, (list, tuple)) and len(at) == len(swap_points or ()) else []
    cums = []
    measured = None
    walked = None
    if use_footer:
        # Completion: the full per-tool slicer footer (exact, = FilaBridge).
        usage_map = prusalink_api.parse_footer_usage(content)
        if at:
            # The split's figures at the swaps, from the same download (scope B).
            walked = prusalink_api.measure_filament_usage(content, at)
            cums = list(walked["partials"]) if walked else []
    else:
        # Cancel: one pass gives the partial (scaled to the footer, clamped to it),
        # the figures at the swaps (scope B) and the whole-file walk the 2% check
        # compares (Group 56.2). Group 65.1 (1b): for a review that may need another
        # basis (`figures_out`), every whole percent too, in the same walk.
        pcts = _percent_cuts(prepared) if figures_out is not None else []
        measured = prusalink_api.measure_filament_usage(content, [prepared["fraction"]] + at + pcts)
        usage_map = measured["partials"][0] if measured else {}
        cums = list(measured["partials"][1:1 + len(at)]) if measured else []
        by_pct = list(measured["partials"][1 + len(at):]) if (measured and pcts) else []
    if not usage_map:
        if use_footer or measured is None:
            # "Lists no filament" only when the [g] footer is there and reads all
            # zeros; a [g] footer with no [mm] one (the walk needs both) couldn't be
            # read, whatever it lists.
            reason = ("empty_footer" if prusalink_api.footer_usage_present(content)
                      and not prusalink_api.parse_footer_usage(content) else "no_footer")
        elif not measured.get("whole"):
            reason = "unreadable_moves"
            if figures_out is not None:
                # Group 65.1 (1c): the footer alone (no percent can be placed in moves
                # FCC can't read), for Charge the whole print.
                try:
                    footer = {t: float(g) for t, g in (measured.get("footer") or {}).items() if (g or 0) > 0}
                    sole = _sole_position(printer_name, list(footer)) if len(footer) == 1 else None
                    if sole is not None:
                        footer = {sole: next(iter(footer.values()))}
                    if footer:
                        figures_out["footer"] = {str(_norm_pos(k)): round(v, 4) for k, v in footer.items()}
                except Exception:
                    pass
        else:
            reason = "nothing_reached"
        terminal = {"status": "no_usage", "job_id": job_id, "reason": reason}
        if not use_footer:
            if reason == "unreadable_moves":
                # Every footer tool is one the walk can't see (Group 56.2). Nothing is
                # charged from this file; a one-head printer's line names its head.
                _warn_parse_gap(printer_name, filename, measured, charged=False,
                                sole_position=_sole_position(printer_name,
                                                             measured.get("footer") or {}))
            if not (ambiguous and reason != "nothing_reached"):
                # Cancel-specific "weigh the spool" log.
                _log_cancel_uncomputable(printer_name, filename, reached_fraction, content,
                                         reason=reason, cut_fraction=prepared.get("fraction"))
        return None, terminal

    # Single-toolhead printer + single-material print (Derek's Core One: one
    # head, one spool): the slicer's tool INDEX can differ from the printer's
    # toolhead POSITION (an MMU-profile file marks slot 1 even when one head
    # exists), so re-key that lone tool onto the sole position — otherwise it
    # orphans to a non-existent position and goes un-deducted. Guarded to a
    # SINGLE footer tool so a real multi-material MMU print (several spools
    # swapped through one head) is NOT summed onto one spool (over-deduct); that
    # genuinely-ambiguous case falls through to the orphan warning instead.
    # Multi-head printers (XL / future INDX toolchanger) keep their per-tool map
    # untouched — there the tool index IS the toolhead position (1:1).
    # Group 64.1: the figures at the swaps are folded with the usage, onto the same
    # position and read by the same tool (_fold_sole_tool), so a split charges the
    # grams where the usage says they are, once.
    figures = ({point: dict(cum) for point, cum in zip(swap_points, cums)}
               if swap_points and len(cums) == len(swap_points) else None)
    usage_map, figures, sole = _fold_sole_tool(printer_name, usage_map, figures)

    if measured:
        _warn_parse_gap(printer_name, filename, measured, sole_position=sole)
        if figures_out is not None and by_pct:
            try:
                _keep_figures(printer_name, measured, by_pct, figures_out)
            except Exception as e:
                state.logger.warning(f"65.1 (1b): no figures for {filename!r} on {printer_name}: {e}")
    elif use_footer:
        _warn_completion_gap(printer_name, filename, content, walked, sole)
    if cums_out is not None and figures:
        cums_out.update(figures)
    return usage_map, None


def _warn_completion_gap(printer_name, filename, content, walked, sole_position):
    """Group 65.2 (a) (Derek, 2026-11-03: "I'd like to try to prevent changes in how the
    systems perform from sneaking up on us like this in the future"): a finished print's
    file is walked as a cancel's is and compared head by head with the slicer's footer,
    by _warn_parse_gap's rule (2% and 0.1 g), in ONE line per print naming every head
    over it. The charge stays the footer's: on a completion the footer is the slicer's
    own count, and every gap seen so far was FCC misreading the file (job 1135, read with
    the walker from before the ;EXCLUDE_E hotfix, would have been charged 14.34 g instead
    of 5.89 g), which a cancel of the same file would be charged by. The swap walk's
    figures are used when the print had swaps (`walked`), else one walk with no cut. Its
    own try: a walk that raises never stops the charge."""
    try:
        if walked is None:
            walked = prusalink_api.measure_filament_usage(content, [])
        if walked:
            _warn_parse_gap(printer_name, filename, walked, sole_position=sole_position, completion=True)
    except Exception as e:
        state.logger.warning(f"65.2: the completion walk of {filename!r} on {printer_name} failed: {e}")


# Group 56.2 — how far a cancel's whole-file G-code walk may drift from the
# slicer's footer, per head, before FCC says so. Since Group 64.5 / 64.6 the walk is
# the slicer's own count (its high-water rule, the ;EXCLUDE_E and ;FLUSH tags, one E
# axis, an MMU print's parking rule): every capture here lands within 0.005 mm per
# tool (the raccoon and flexi-fox INDX prints, the Core One MMU3 fixture, a
# three-filament MMU3 slice, absolute-E slices). A head past 2% is a file FCC reads
# differently from the slicer (a new tag, a firmware command it doesn't know).
_PARSE_GAP_PCT = 2.0
# ... and by at least this many grams. Group 56 review, round 2, set it for a start
# G-code the walk then counted and the slicer didn't, which 64.6 now counts as the
# slicer does, so no capture needs it today (the check compares the walk's mm with
# the footer's mm: the grams' rounding cancels out). It stays as a margin: a gap
# under 0.1 g is too small to weigh a spool over, so the WARNING keeps quiet for it.
_PARSE_GAP_MIN_G = 0.1


def _sole_position(printer_name, tools):
    """The one head a single-head printer's lone footer tool folds onto (as
    _compute_cancel_usage's fold does), else None. Best-effort: None on any
    failure to read the printer map."""
    try:
        if len(tools) != 1:
            return None
        positions = {info.get('position', 0) for info in locations_db.get_active_printer_map().values()
                     if info.get('printer_name') == printer_name}
        return next(iter(positions)) if len(positions) == 1 else None
    except Exception:
        return None


def _grams_at(cum, key):
    """The grams a per-tool or per-position dict holds for `key` (an int or a
    string, compared as one form), 0.0 when it holds none. Never another key's."""
    want = _norm_pos(key)
    for k, v in (cum or {}).items():
        if _norm_pos(k) == want:
            try:
                return float(v or 0.0)
            except (TypeError, ValueError):
                return 0.0
    return 0.0


def _fold_sole_tool(printer_name, usage_map, swap_cums=None):
    """Put a one-position printer's sole-tool usage on its position (Group 64.1).

    An MMU-profile file can mark tool 1 on a printer with one head, so its usage
    is {1: g}, and the figures at its swaps, measured in the same walk, are keyed
    by tool 1 too. Re-keyed together here, the usage {P: g} and each swap's figure
    {P: that tool's own figure} (absent = 0, never another tool's), every later
    step reads one key: the split at the swaps used to charge the grams at P while
    _uncharged_usage left the same grams on a T1 line, so an Apply recorded a false
    shortfall and a spool picked on that line was charged them twice.

    Unchanged when the printer has several positions or its map can't be read
    (_sole_position fails closed), and when the usage names no tool or several (a
    multi-material print through one head is never summed onto one spool).
    Returns (usage_map, swap_cums, the position folded onto or None)."""
    tools = [t for t, g in (usage_map or {}).items() if (g or 0) > 0]
    if len(tools) != 1:
        return usage_map, swap_cums, None
    sole = _sole_position(printer_name, tools)
    if sole is None:
        return usage_map, swap_cums, None
    tool = tools[0]
    usage = {sole: usage_map[tool]}
    if swap_cums:
        swap_cums = {point: {sole: _grams_at(cum, tool)} for point, cum in swap_cums.items()}
    return usage, swap_cums, sole


def _warn_parse_gap(printer_name, filename, measured, sole_position=None, charged=True,
                    completion=False):
    """Group 56.2 — one WARNING per charged head whose whole-file walk and slicer
    footer differ by more than _PARSE_GAP_PCT (and by at least _PARSE_GAP_MIN_G),
    and per footer tool the walk sees no extrusion of at all (it would never be
    charged). It never blocks or changes the
    charge: the cancel's partial is already scaled to the footer and clamped to it
    (prusalink_api.measure_filament_usage), so the line only says FCC may be
    misreading the file, the shape of the arcs bug that charged INDX cancels ~7%
    short. `sole_position` is the head a single-head printer's lone tool was folded
    onto, so the line names that head. `charged=False` (the walk read no extrusion
    at all, so nothing is charged from this file) words the line for that.
    `completion=True` (Group 65.2 (a), _warn_completion_gap): every footer head is
    checked, and the heads over the rule share ONE line, since what's wrong is the
    file, not a charge.
    Best-effort: never raises into the deduct."""
    try:
        whole = measured.get("whole") or {}
        footer = measured.get("footer") or {}
        if completion:
            tools = {t for t, g in footer.items() if (g or 0) > 0}
        else:
            tools = set((measured.get("partials") or [{}])[0])
            # A footer tool the walk sees nothing of is never charged, whatever the
            # cut: say so even when this cancel came before that tool printed (an
            # untouched head still walks to its own total over the whole file).
            tools |= {t for t, g in footer.items() if (g or 0) > 0 and float(whole.get(t) or 0) <= 0}
        tools = sorted(tools)
        try:
            pm = locations_db.get_active_printer_map() or {}
        except Exception:
            pm = {}
        heads_at = {}
        for loc_id, info in pm.items():
            if info.get('printer_name') == printer_name:
                heads_at.setdefault(info.get('position', 0), []).append(str(loc_id).upper())
        over = []
        over_tools = []
        for tool in tools:
            want = float(footer.get(tool) or 0)
            if want <= 0:
                continue
            got = float(whole.get(tool) or 0)
            gap = (got - want) / want * 100
            if abs(gap) <= _PARSE_GAP_PCT or abs(got - want) < _PARSE_GAP_MIN_G:
                continue
            pos = sole_position if sole_position is not None else tool
            over.append(("/".join(sorted(heads_at.get(pos, []))) or f"T{tool}", got, want, gap))
            over_tools.append(tool)
        if completion:
            if not over:
                return
            # "7.50g against the slicer's 3.23g for RCOI-1 (+132.2%) and 4.63g against
            # 1.90g for RCOI-2 (+143.7%)": the first head says whose figure it is.
            whose = "the slicer's "
            figures = _and_list(
                f"{got:.2f}g against {whose if i == 0 else ''}{want:.2f}g for {_esc(head)} ({gap:+.1f}%)"
                for i, (head, got, want, gap) in enumerate(over))
            unseen = [head for head, got, _w, _g in over if got <= 0]
            fates = []
            if len(unseen) < len(over):
                fates.append("would be charged wrong")
            if unseen:
                fates.append(f"would charge {_esc(_and_list(unseen))} nothing")
            scaled = [(tool, head) for (head, got, _w, _g), tool in zip(over, over_tools) if got > 0]
            state.add_log_entry(
                f"⚠️ {_esc(printer_name)}: FCC's G-code walk of '{_esc(filename)}'"
                f"{_compensation_words(measured, scaled)} came to {figures}. This "
                f"finished print was charged the slicer's figures, so its charge stands, but FCC reads "
                f"this file differently from the slicer: a cancelled print like it "
                f"{' and '.join(fates)}.", "WARNING", "ffaa00")
            return
        for (head, got, want, gap), tool in zip(over, over_tools):
            then = ("The cancel charge is scaled to the slicer's figure, but a gap over "
                    f"{_PARSE_GAP_PCT:.0f}% means FCC may be misreading this file."
                    if charged else "Nothing was charged from this file: FCC can't read its moves.")
            state.add_log_entry(
                f"⚠️ {_esc(printer_name)} {_esc(head)}: FCC's G-code walk of '{_esc(filename)}'"
                f"{_compensation_words(measured, [(tool, head)] if got > 0 else [])} came to "
                f"{got:.2f}g for this head against the slicer's {want:.2f}g ({gap:+.1f}%). {then}",
                "WARNING", "ffaa00")
    except Exception as e:
        state.logger.debug(f"56.2 parse-gap check skipped for {printer_name}: {e}")


def _compensation_words(measured, heads):
    """", times the file's Used filament compensation (0.95)," when the slicer scaled the
    footer of any of `heads` (``[(tool, head name)]``: the figures the line gives that
    the walk found something for, since 0.00g is scaled by nothing) by its Used
    filament compensation (2026-12-04: Prusa's printer profiles since their 2.5.14
    bundle), which scales the walk's figure the line gives too
    (prusalink_api.measure_filament_usage's `compensation`), else ''. Heads whose
    factors differ are named with theirs ("0.95 for XL-1 and 1 for XL-2"): PrusaSlicer
    writes one number, but the reader takes a list tool by tool."""
    comp = (measured or {}).get("compensation") or {}
    factors = [comp.get(tool, 1.0) for tool, _head in heads]
    if all(f == 1.0 for f in factors):
        return ""
    if len(set(factors)) == 1:
        return f", times the file's Used filament compensation ({factors[0]:g}),"
    each = _and_list(f"{f:g} for {_esc(head)}" for f, (_tool, head) in zip(factors, heads))
    return f", times the file's Used filament compensation ({each}),"


def deduct_cancelled_print(printer_name, filename, job_id, reached_fraction,
                           fb_url=None, ip_address=None, api_key=None, start_spools=None,
                           swap_log=None, end_heads=None):
    """Compute + AUTO-APPLY the PARTIAL filament deduct for a CANCELLED print
    (FilaBridge absorption design §9). Exactly-once via the (printer, job_id)
    ledger; NEVER deducts the full estimate (that's the ~10x over-charge a
    cancel must avoid). Returns a status dict:

      status='skipped'   already deducted (ledger hit) — no-op
      status='no_usage'  cancelled before extrusion / no metadata — recorded, 0g
      status='deducted'  partial grams applied; carries spools_updated + details
      status='error'     credentials / gcode download failed (NOT recorded, so a
                         later retry can still deduct)

    NOTE: the live cancel-EDGE no longer calls this — slice 5 routes cancels
    through _create_pending_cancel_review (preview-and-confirm, §9.7). This
    remains the canonical "compute-and-apply-in-one-shot" primitive (a future
    opt-in auto-mode / recompute action can call it) and shares its compute half
    with the preview path via _compute_cancel_usage.

    The heads (Group 64.3 (8), before anything calls it: the job-1141 bug, where a
    read made after the 20-minute download named a spool loaded meanwhile): with a
    usable print-end read (`end_heads`, {heads, source, at}) it charges those
    heads, never a read after its download, as the completion does. A head FCC
    can't vouch for there (a swap recorded or a change seen during the print, from
    `start_spools` / `swap_log`, or two spools at the end; _held_heads) sends the
    whole print to the review instead, built from this same download and its
    figures at the swaps: a one-shot can't ask. Without a usable read it reads the
    heads after the download, as before.
    """
    if fb_url is None:
        _, fb_url = config_loader.get_api_urls()

    if print_deduct_ledger.was_deducted(printer_name, job_id):
        return {"status": "skipped", "reason": "already deducted", "job_id": job_id}
    if _shortfall_card_exists(printer_name, job_id, filename, reached_fraction):
        return {"status": "skipped", "reason": "already deducted", "job_id": job_id}
    if not print_deduct_ledger._is_blank_job(job_id) and \
            cancel_review_store.has_pending(printer_name, job_id):
        # A review already holds this job: never charge it behind the card.
        return {"status": "skipped", "reason": "already pending", "job_id": job_id}

    if not (ip_address and api_key):
        creds = prusalink_api.fetch_printer_credentials(fb_url, printer_name)
        if not creds:
            return {"status": "error", "reason": "no credentials", "job_id": job_id}
        ip_address, api_key = creds.get('ip_address'), creds.get('api_key')

    reached_fraction = _reached_at_least(reached_fraction, swap_log)
    points = _swap_points(swap_log)
    swap_cums = {}
    usage_map, terminal = _compute_cancel_usage(
        printer_name, filename, job_id, reached_fraction, ip_address, api_key,
        **({"swap_points": points, "cums_out": swap_cums} if points else {}))
    if terminal is not None:
        if terminal["status"] == "no_usage":
            print_deduct_ledger.record_deduct(printer_name, job_id, filename=filename,
                                              scale=reached_fraction, grams=0)
        elif terminal["status"] == "error":
            # This one-shot auto-apply primitive has no retry loop, so surface the
            # download failure (the live preview path defers/retries instead).
            _log_cancel_uncomputable(printer_name, filename, reached_fraction, None)
        return terminal

    mapping = _usable_heads(end_heads)
    heads = source = read_at = None
    if mapping is not None:
        heads, source, read_at = mapping
        if _held_heads(heads, start_spools, swap_log, usage_map):
            # A head FCC can't vouch for: the review asks about it, its rows and lines
            # from the print-end read; nothing is charged here.
            return _stash_cancel_review_from_heads(
                printer_name, filename, job_id, reached_fraction, fb_url, False, usage_map,
                mapping, start_spools, swap_log, swap_cums=swap_cums, end_at=_end_epoch(end_heads))
    pct = max(0.0, min(1.0, float(reached_fraction))) * 100
    changes = _changed_since_end(printer_name, fb_url, heads) if heads is not None else []
    failed = []
    spools_updated, details, known = _apply_usage_to_printer(
        printer_name, usage_map, fb_url, strategy_label="Cancel", failed_out=failed,
        **_given(heads=heads))
    if spools_updated == 0 and not failed and heads is not None:
        # Nothing charged from the print-end read (every used head empty, or naming
        # a spool FCC can't read now): the card from the same read says which.
        return _stash_cancel_review_from_heads(
            printer_name, filename, job_id, reached_fraction, fb_url, False, usage_map,
            mapping, start_spools, swap_log, swap_cums=swap_cums, end_at=_end_epoch(end_heads))
    if spools_updated == 0 and not failed:
        # Usage WAS computed but no spool is bound to the toolhead — don't burn a
        # terminal grams=0 ledger entry (it permanently blocks recovery). Stash a
        # RECOVERABLE no_spool review carrying the usage_map, mirroring the completed
        # path's guard, so binding the toolhead later recovers it. (This one-shot
        # primitive isn't on the live edge today — the cancel edge routes through
        # _create_pending_cancel_review — but keep the three apply sites uniform.)
        # A write that reported failure goes on to the uncharged-grams card below
        # instead (43.2): it may have landed, and a no_spool Apply would charge
        # whatever is on the head again.
        return _stash_unresolved_review(printer_name, filename, job_id, reached_fraction,
                                        usage_map=usage_map, no_spool=True)
    total = round(sum(d["grams"] for d in details), 1)
    state.add_log_entry(
        f"🛑 Cancelled-print partial deduct on {printer_name}{_toolheads_charged(details)}: {total:.1f}g across "
        f"{spools_updated} spool(s) at ~{pct:.0f}% progress ('{_esc(filename)}').",
        "WARNING")
    card = {}
    if heads is not None:
        # As the completion: say which spool changed since the print ended (it was
        # charged nothing), and an uncharged-grams card's heads are the end read's.
        _say_changed_since_end(printer_name, changes, details, _heads_words(source))
        card = _given(heads=_card_heads(heads, start_spools, swap_log, usage_map),
                      heads_source=source, heads_read_at=read_at)
    # Record the APPLIED grams (was sum(usage_map) = the full requested — the drift
    # the completed/cancel-review paths didn't have; 22.4(2)) + surface any shortfall
    # over known positions (22.4(3)).
    _record_applied_deduct(
        printer_name, job_id, filename=filename, scale=reached_fraction,
        details=details, usage_map=usage_map, known_positions=known, fb_url=fb_url,
        failed=failed, read_heads=True, **card)
    return {"status": "deducted", "spools_updated": spools_updated,
            "details": details, "usage_map": usage_map, "job_id": job_id}


def deduct_completed_print(printer_name, filename, job_id, fb_url=None,
                           ip_address=None, api_key=None, start_spools=None,
                           swap_log=None, before_charge=None, end_heads=None, lost_contact=None):
    """Compute + AUTO-APPLY the full per-tool deduct for a COMPLETED (FINISHED)
    print — FCC's Phase-2 takeover of FilaBridge's completion deduct. Uses the
    slicer FOOTER (the full per-tool estimate, exact = what FilaBridge billed;
    neither side handles M486), NOT the cancel prefix-parse. Exactly-once via the
    (printer, job_id) ledger. Auto-applies SILENTLY with a ✅ log line — NO
    preview/confirm, because a completion's grams are exact (the cancel review
    exists to nudge the M486/partial over-estimate, which doesn't apply here).

    `start_spools` (22.3): the {position: sid} snapshot captured at print-START. If a
    USED toolhead's mapped spool CHANGED between start and completion (a mid-print
    runout/M600 replace), the full footer would dump the whole tool's usage on the
    REPLACEMENT spool and record 0g on the run-out spool — both wrong. In that case
    we route the completion to the cancel-REVIEW pipeline (for a manual split)
    instead of auto-applying. None (the deferred-fetch retry, a restart that lost
    the snapshot, a capture failure) → skip detection → today's auto-apply (safe).

    `swap_log` (22.3(b)): the ordered list of mid-print swap events captured at each
    resume (see _record_swap_events). It catches a swap the coarse start-vs-end diff
    MISSES — most importantly A→B→A (a spool ran out, was replaced, then the original
    re-loaded, so start==end) — and carries the per-segment history a future
    apportionment will split on. Today a non-empty swap_log at a USED position routes
    the completion to the same manual-split review (safe degrade); the validated
    automatic per-segment split lands once Derek's real M600 data confirms the math.

    On a download lock/blip returns 'awaiting_fetch' and queues a deferred fetch
    (kind='complete'): a Connect-STARTED finished print locks the file behind the
    finish screen, exactly like a cancel's cancel-screen lock — the monitor
    retries once the printer leaves FINISHED. Same status-dict shape as
    deduct_cancelled_print. Gated by the fcc_owns_completion_deduct flag at the
    EDGE (this primitive itself is unconditional, so the deferred-fetch retry can
    still finish a completion enqueued while the flag was on).

    `before_charge` (Group 56 review, round 4): called right before the first
    spool write, after every early return; the deferred-fetch loop stamps its
    queue entry with it, so no later tick or process charges the job again. A
    raise from it propagates before anything is charged. A raise once the spool
    writes have begun comes out as CompletionMayHaveCharged.

    `end_heads` (hotfix 2026-11-11): the print-end read, {heads, source, at},
    taken when FCC saw the print finish, before the download. Given, it is the
    22.3 check's end side, the spools the auto-apply charges and the heads of any
    card this opens, so a spool loaded during the download is never charged. A
    head whose spool changed after the end is charged the print-end spool, and one
    Activity Log line says so (Derek's rule D1); a head that changed during the
    print is held for a pick on the review, never pre-filled. It rides a queued
    fetch, so a retry uses it too.

    `lost_contact` (Group 65 fix review 3, RX2): a finish FCC saw only after it lost
    sight of the print (its heads read when FCC saw the printer again, which comes
    after any weighing meanwhile). A head whose spool FCC weighed while it couldn't
    see the print is held as Decision 1 holds a spool weighed after the end, never
    charged on top of that weighing: what FCC saw printed before it lost sight of
    the print came before the weighing (0 g), and only the rest is filled in as a
    weighing FCC can't place (RX4), from the same download (the progress it last
    saw is measured beside the swaps).

    A print whose every changed head was answered at the change (Group 72) opens no review:
    each of its spools is charged its own share (_answered_plan)."""
    if fb_url is None:
        _, fb_url = config_loader.get_api_urls()
    unseen = _unseen_stretch(lost_contact)
    seen = _seen_progress(lost_contact) if unseen else None
    seen_point = _swap_point({"progress": seen}) if seen is not None else None
    lost_kw = _given(lost_contact=lost_contact)
    if print_deduct_ledger.was_deducted(printer_name, job_id):
        return {"status": "skipped", "reason": "already deducted", "job_id": job_id}
    if not print_deduct_ledger._is_blank_job(job_id) and \
            cancel_review_store.has_pending(printer_name, job_id):
        # A review already holds this job (a "couldn't measure" card, 56.3, or a
        # no_spool / spool_changed one): a completion fired again (a restart's
        # recovery) must not charge it behind the card, whose Discard would then
        # overwrite the ledger entry with 0 g (Group 56 review, round 2). Say so:
        # the card may have been opened for less than the whole print (an
        # ambiguous end at 40% that then finished).
        held = cancel_review_store.get_pending(printer_name, job_id) or {}
        state.add_log_entry(
            f"⚠️ {printer_name} finished '{_esc(filename)}', but a 🛑 review already holds this "
            f"job ({_esc(held.get('kind') or 'partial')}, ~{float(held.get('progress') or 0) * 100:.0f}%), "
            f"so FCC charged nothing more: settle it there, and weigh the spool if the card "
            f"covers less than the whole print.", "WARNING", "ffaa00",
            meta={"type": "cancel_deduct_pending", "printer_name": printer_name,
                  "job_id": str(job_id)})
        return {"status": "skipped", "reason": "already pending", "job_id": job_id}
    if _shortfall_card_exists(printer_name, job_id, filename, 1.0):
        return {"status": "skipped", "reason": "already deducted", "job_id": job_id}
    if not (ip_address and api_key):
        creds = prusalink_api.fetch_printer_credentials(fb_url, printer_name)
        if not creds:
            _enqueue_cancel_fetch(printer_name, filename, job_id, 1.0, kind="complete",
                                  start_spools=start_spools, swap_log=swap_log,
                                  **_given(end_heads=end_heads), **lost_kw)
            return {"status": "awaiting_fetch", "reason": "no credentials", "job_id": job_id}
        ip_address, api_key = creds.get('ip_address'), creds.get('api_key')

    # Scope B (hotfix 2026-11-11, D5): the recorded swaps are measured in this
    # download, so the split at them never downloads the file again.
    points = _swap_points(swap_log)
    if seen_point is not None and seen_point not in points:
        # Group 65 fix review 3 (RX2 / RX4): what FCC saw printed before it lost sight of
        # the print, from the same download.
        points = sorted(points + [seen_point])
    swap_cums = {}
    usage_map, terminal = _compute_cancel_usage(
        printer_name, filename, job_id, 1.0, ip_address, api_key, use_footer=True,
        **({"swap_points": points, "cums_out": swap_cums} if points else {}))
    if terminal is not None:
        if terminal["status"] == "no_usage":
            # Group 56.3: a completion whose footer FCC can't read (another
            # slicer's file, a damaged one) or that lists no filament asks instead
            # of recording 0 g: a ledger entry would close the job for good with
            # nothing charged. The "couldn't measure" review writes no ledger
            # entry; Discard (or weighing the spool) settles it.
            reason = terminal.get("reason") or "no_footer"
            if print_deduct_ledger._is_blank_job(job_id):
                # No job id to hold a review on (43.2's rule for id-less jobs:
                # every one would share one key, and the ledger can't record it
                # either), so say it, every time.
                state.add_log_entry(
                    f"❓ {printer_name}: couldn't measure how much '{_esc(filename)}' used "
                    f"({_UNMEASURED_WHY.get(reason, reason)}), and the printer gave no job id to "
                    f"hold a review on — weigh the spool to true it up.", "WARNING", "ffaa00")
                return {"status": "no_usage", "reason": reason, "job_id": job_id}
            return _stash_unresolved_review(
                printer_name, filename, job_id, 1.0, usage_map=None,
                progress_unknown=True, reason=reason)
        elif terminal["status"] == "error":
            # Download failed — the Connect finish-screen LOCK (the completion
            # analogue of the cancel-screen lock §9.10). Defer; the monitor
            # retries once the printer leaves FINISHED (→ IDLE, file unlocked).
            # Carry start_spools + swap_log so the retry still detects a mid-print
            # spool swap (the live latch is gone by then; 22.3 deferred-completion fix),
            # and the print-end read, so the retry charges the spools it named. A file
            # that downloaded and couldn't be read is counted (Group 64.4).
            _enqueue_cancel_fetch(printer_name, filename, job_id, 1.0, kind="complete",
                                  start_spools=start_spools, swap_log=swap_log,
                                  **_given(end_heads=end_heads,
                                           decode_error=terminal.get("decode_error")), **lost_kw)
            return {"status": "awaiting_fetch", "reason": terminal.get("reason"),
                    "job_id": job_id}
        return terminal

    # Group 65 fix review 5 (RZ1): what FCC saw each head print before it lost sight of the
    # print, for the cards this opens (they keep no figures of their own).
    seen_by_head = (_seen_by_head(start_spools, swap_log, seen, swap_cums)
                    if unseen and seen_point is not None else {})
    mapping = _usable_heads(end_heads)
    heads = source = read_at = watch = None
    if mapping is not None:
        # The print-end read: the heads as they were when the print finished. It is
        # the end side of the swap check and what the apply charges, so nothing
        # reads the heads after the download to decide that.
        heads, source, read_at = mapping
        active_locs = _heads_as_locs(heads)
        watch = _end_watch(heads, end_heads)
    else:
        # Resolve the printer's active toolheads ONCE and share it with both the swap
        # detection read and the apply, so an MMU printer's info.mmu ordering probe runs
        # once (22.4(5) pattern).
        printer_map = locations_db.get_active_printer_map()
        active_locs = _resolve_active_locs_for_printer(printer_map, printer_name, fb_url)
    all_swaps, swap_log = swap_log, _noticed_on_it_still(swap_log, heads)
    # 22.3: mid-print spool-swap guard. If a USED toolhead's mapped spool changed
    # during the print, the full footer would mis-attribute the whole tool's usage to
    # the replacement — route to a manual-split review instead of auto-applying. Two
    # detectors, unioned: (22.3c) a coarse start-vs-END snapshot diff, and (22.3b) the
    # ordered swap_log captured at each resume. swap_log catches a swap the 2-point
    # diff misses — notably A→B→A (ran out, replaced, original re-loaded → start==end).
    # Best-effort: any detection error falls through to auto-apply (NEVER block/drop a
    # completion on a detection bug).
    changed = set()
    if start_spools or swap_log:
        try:
            used_positions = {p for p, g in usage_map.items() if g > 0}
            if start_spools:
                if heads is not None:
                    end_snap = {h['position']: h['sid'] for h in heads if h['sids']}
                else:
                    end_snap = _snapshot_active_spools(printer_name, fb_url, active_locs=active_locs)
                for pos in used_positions:
                    # Only a clean 1→1 sid change flags. None on EITHER side (empty/
                    # ambiguous/orphan at start or end) is NOT a confident swap signal —
                    # the no_spool/shortfall/ambiguous-skip machinery covers those. Shared
                    # _is_sid_swap predicate (string-compare; no int() so a non-numeric sid
                    # can't ValueError into a silently-swallowed auto-apply).
                    if _is_sid_swap(start_spools.get(str(pos)), end_snap.get(pos)):
                        changed.add(pos)
            if swap_log:
                # A captured resume swap at a USED position — already validated 1→1 at
                # capture time (_record_swap_events), so no re-snapshot needed.
                for ev in swap_log:
                    if ev.get('position') in used_positions:
                        changed.add(ev.get('position'))
        except Exception:
            changed = set()  # detection is best-effort; fall through to auto-apply
    plan = asks = None
    midway = {}
    began = end_heads.get("began") if isinstance(end_heads, dict) else None
    if changed:
        # Group 72: every change answered at the change, and nothing that speaks against the
        # answers: each spool is charged its own share below, with no card. A bug in working
        # that out asks on the card; it never charges.
        try:
            plan, asks = _answered_plan(printer_name, usage_map, swap_cums, heads, start_spools, swap_log,
                                        changed, source=source, watch=watch, unseen=unseen, began=began)
        except Exception as e:
            state.logger.warning(f"🔁 {printer_name}: couldn't work out job {job_id}'s answered split ({e}); "
                                 f"its review asks.")
        if plan is None:
            # A change nobody answered is all the reason its card needs, one with no swap down too.
            asks = asks if _answered(swap_log) or swap_log and all(_same_spool(ev) for ev in swap_log) else None
        else:
            state.logger.info(f"✂️ {printer_name}: job {job_id} is split where its spools changed, with no review: "
                              + "; ".join(f"T{pos} " + ", ".join(
                                  f"#{part['sid']} {_stretch_grams(part['stretches']):.2f}g" for part in parts)
                                  for pos, parts in plan.items()))
    elif began:
        # No head changed: a spool weighed while it printed is held below, as one weighed since the
        # end is, and the others are charged. With no print-end read, the spools on the heads now,
        # which it would charge; those the print began with when this read fails too. (An empty
        # head's grams, or two spools', go on the card anyway.)
        try:
            on_now = heads if heads is not None else _capture_print_heads(printer_name, fb_url)
            alone = {_norm_pos(h.get('position')) for h in on_now or [] if len(_head_sids(h)) == 1}
            midway = _weighed_midway([on for on in _unchanged_heads(usage_map, on_now, start_spools)
                                      if on_now is None or on[0] in alone],
                                     swap_log, began, _end_epoch(end_heads), start_spools)
        except Exception as e:
            state.logger.warning(f"🔁 {printer_name}: couldn't check job {job_id}'s spools for a weighing "
                                 f"during it ({e}); charged as any print.")
    if plan is None and changed:
        if heads is None:
            # As a cancelled print's review (_create_pending_cancel_review).
            heads, source, read_at = (_late_heads(printer_name, fb_url, start_spools, swap_log)
                                      or _heads_on_record(printer_name, fb_url, start_spools, swap_log)
                                      or (None, None, None))
            swap_log = _noticed_on_it_still(all_swaps, heads)
        # Outside the best-effort try (Group 56 review, round 4): a review that
        # can't be written raised into it and fell through to the full-footer
        # auto-apply, the very mis-attribution 22.3 routes away from. Now it
        # raises before any charge (the deferred loop retries; the edge logs it).
        return _route_completion_to_review(
            printer_name, filename, job_id, usage_map, fb_url, sorted(changed),
            active_locs=active_locs, swap_log=swap_log, start_spools=start_spools,
            **_given(heads=heads, heads_source=source, heads_read_at=read_at,
                     swap_cums=swap_cums or None,
                     end_at=_end_epoch(end_heads) if mapping is not None else None,
                     lost_contact=lost_contact, seen_by_head=seen_by_head or None,
                     asks_because=asks, began=began))

    # D1: one read of the heads right before the apply, to say which spool changed
    # since the print ended. It never changes what is charged.
    changes = _changed_since_end(printer_name, fb_url, heads) if heads is not None else []
    # Decision 1 (Group 64; Derek, 2026-11-20): a head spool whose used weight
    # changed since the print ended is not charged now (the scale may have counted
    # this print already): its grams wait on the uncharged-grams card, filled in
    # with 0 g when FCC weighed it after the end, else with the print's grams, and
    # loudly noted. The print's other heads charge as usual.
    weighed = _weighed_since_end(heads, _end_epoch(end_heads), source) if heads is not None else {}
    if unseen and heads is not None:
        # Group 65 fix review 3 (RX2): the heads were read when FCC saw the printer again,
        # after any weighing while it couldn't see the print, so that weighing is no change
        # since the read: held here, as Decision 1 holds a spool weighed after the end.
        for pos, info in _weighed_unseen(heads, usage_map, unseen, swap_cums.get(seen_point)).items():
            weighed.setdefault(pos, info)
    for pos, info in midway.items():
        weighed.setdefault(pos, info)
    if weighed:
        # Only a head this print used has grams to hold. A split head's spools are each
        # checked as they are charged (_part_now).
        used = _used_positions(usage_map)
        weighed = {p: info for p, info in weighed.items() if p in used and p not in (plan or {})}
    charge_now = ({p: g for p, g in usage_map.items() if _norm_pos(p) not in weighed}
                  if weighed else usage_map)
    if before_charge is not None:
        # The deferred-fetch loop's persistent claim (Group 56 review, round 4):
        # stamps its queue entry right before the first spool write. If the stamp
        # can't be written, this raises before anything is charged.
        before_charge()
    failed = []
    late = {}
    counted, short = {}, {}
    try:
        spools_updated, details, known = _apply_usage_to_printer(
            printer_name, charge_now, fb_url, strategy_label="Complete", active_locs=active_locs,
            failed_out=failed, **_given(heads=heads, watch=watch,
                                        held_out=late if watch is not None or plan else None,
                                        splits=plan, counted_out=counted if plan else None,
                                        short_out=short if plan else None))
    except Exception as e:
        raise CompletionMayHaveCharged(
            f"{e} (raised while charging the spools: some may already be charged)") from e
    if late:
        # Group 64 review (S4): a head the apply's own check held, as the one above.
        weighed = {**weighed, **late}
    began = end_heads.get("began") if isinstance(end_heads, dict) else None
    card = _given(on_since=_on_since(began, swap_log, start_spools))
    if heads is not None:
        _say_changed_since_end(printer_name, changes, details, _heads_words(source))
        card.update(_given(heads=_card_heads(heads, start_spools, swap_log, usage_map),
                           heads_source=source, heads_read_at=read_at))
    if spools_updated == 0 and not failed and heads is not None and not weighed and not counted:
        # Nothing charged from the print-end read: every used head was empty, held
        # two spools, or names a spool FCC can't read now. The card says which.
        by_pos = {h['position']: h for h in heads}
        unresolved = _uncharged_usage(usage_map, ())
        unread = {_norm_pos(p) for p in unresolved if len(_head_sids(by_pos.get(_norm_pos(p)))) == 1}
        held = _held_heads(heads, start_spools, swap_log, usage_map)
        notes, phrases = _explain_unresolved(unresolved, heads, held, start_spools, unread,
                                             _heads_words(source))
        sets = _held_sets(unresolved, heads, held)
        return _stash_unresolved_review(printer_name, filename, job_id, 1.0, usage_map=usage_map,
                                        no_spool=True, notes=notes, phrases=phrases,
                                        **dict(card, **_given(sets=sets or None,
                                                              swap_left_at=_swap_left_at(swap_log) or None,
                                                              end_at_s=_end_epoch(end_heads),
                                                              lost_contact=lost_contact,
                                                              # Fix review 5 (RZ1 / RZ3).
                                                              seen_by_head=seen_by_head or None,
                                                              swap_left_unseen=_swap_left_unseen(swap_log) or None)))
    if spools_updated == 0 and not failed and not weighed and not counted:
        # Footer had usage but NO spool is bound at the active toolhead(s). Don't
        # burn a terminal grams=0 ledger entry (it permanently blocks recovery —
        # the 2026-06-13 silent-loss bug); stash a RECOVERABLE review carrying the
        # footer usage_map so the confirm path re-resolves + applies once a spool is
        # bound. apply wrote nothing when spools_updated==0, so there's nothing to
        # undo. A write that reported failure goes on to the uncharged-grams card
        # below instead (43.2): it may have landed, and a no_spool Apply would
        # charge whatever is on the head again.
        return _stash_unresolved_review(printer_name, filename, job_id, 1.0,
                                        usage_map=usage_map, no_spool=True, **lost_kw,
                                        # Group 65 fix review 6 (RU2): what FCC saw each head print.
                                        **_given(seen_by_head=seen_by_head or None), **card)
    # Record what was ACTUALLY deducted, not the full footer estimate: on a
    # multi-tool print where one toolhead has a spool and another doesn't,
    # _apply_usage_to_printer deducts only the bound one(s), so sum(usage_map) would
    # over-state the ledger and (single (printer,job_id) key) the unbound position's
    # grams can't be held pending alongside this recorded deduct. _record_applied_deduct
    # records the applied grams + surfaces any shortfall over KNOWN positions (an
    # orphan tool index already warned inside the apply loop, so it's excluded here
    # to avoid a double-warn — 22.4(2)/(3)).
    asked_g = usage_map
    if plan:
        # A split head asks its spools for their shares (a run-out's path remnant is in one,
        # never in the footer), less what the scale had counted and what was said of a short record.
        asked_g = {p: g for p, g in usage_map.items() if _norm_pos(p) not in plan}
        asked_g.update({pos: round(sum(_stretch_grams(part["stretches"]) for part in parts)
                                   - counted.get(pos, 0.0) - short.get(pos, 0.0), 2) for pos, parts in plan.items()})
    try:
        applied = round(sum(d["grams"] for d in details), 2)
        if spools_updated or not (weighed or counted):
            state.add_log_entry(
                f"✅ Completed-print deduct on {printer_name}{_toolheads_charged(details)}: {applied:.1f}g across "
                f"{spools_updated} spool(s) ('{_esc(filename)}').", "SUCCESS")
        _record_applied_deduct(
            printer_name, job_id, filename=filename, scale=1.0, details=details,
            usage_map=asked_g,
            # Decision 1: `known` is every real head of the printer (a held one too),
            # so a held head's grams are counted, and go on the card.
            known_positions=known,
            fb_url=fb_url, active_locs=active_locs,
            failed=failed, read_heads=True, **dict(card, **_given(held=weighed or None, lost_contact=lost_contact,
                                                                  seen_by_head=seen_by_head or None,
                                                                  counted=round(sum(counted.values()), 2) or None,
                                                                  short=round(sum(short.values()), 2) or None)))
    except Exception as e:
        raise CompletionMayHaveCharged(
            f"{e} (raised after the spools were charged, before the job was recorded)") from e
    return {"status": "deducted", "spools_updated": spools_updated,
            "details": details, "usage_map": usage_map, "job_id": job_id}


def _norm_pos(pos):
    """Toolhead positions arrive as ints (footer/usage_map) and as strings
    (swap_log / start_spools, which round-trip through JSON). Compare on one
    form so a position is never counted as two."""
    try:
        return int(pos)
    except (TypeError, ValueError):
        return pos


def _printer_is_single_position(printer_name):
    """True when `printer_name` has exactly ONE toolhead position — the only
    case where a sole per-tool entry may be folded onto the position being
    asked about (see `_tool_grams`). Same derivation `_compute_cancel_usage`
    uses. Fails CLOSED (False) if the map can't be read: not folding costs a
    degrade to the manual review, folding wrongly writes a wrong weight."""
    try:
        pm = locations_db.get_active_printer_map()
        positions = {info.get('position', 0) for info in pm.values()
                     if info.get('printer_name') == printer_name}
        return len(positions) == 1
    except Exception:
        return False


def _tool_grams(cum, pos, allow_fold=True):
    """Grams at toolhead position `pos` from a per-tool prefix-parse/footer dict.

    A single-extruder print folds onto one tool, so on a ONE-POSITION printer a
    sole entry IS this position (an MMU-profile file can mark slot 1 even when
    one head exists). `allow_fold=False` turns that off, and multi-head callers
    MUST pass it: on a printer with several positions a sole entry means "tool N
    was the only one used", NOT "this grams figure belongs to whichever position
    you asked about" — folding there charges every position the one used tool's
    full grams. Mirrors the `len(positions) == 1` guard `_compute_cancel_usage`
    already applies to the same fold.

    Group 64.1: nothing in the app calls this any more. The split reads each
    figure by the one tool a one-position printer's usage names (_grams_at), the
    usage and its figures folded onto the position together (_fold_sole_tool):
    "any sole entry" read another tool's figure as this one's. Kept for its tests,
    which pin the rule it describes.
    """
    if not cum:
        return 0.0
    if pos in cum:
        return float(cum[pos])
    if str(pos) in cum:
        return float(cum[str(pos)])
    if allow_fold and len(cum) == 1:
        return float(next(iter(cum.values())))
    return 0.0


def _compute_swap_split(usage_map, swap_log, start_spools, swap_cums, path_filament_g=0.0,
                        single_position=False, end=None):
    """22.3(b): the per-segment spool→grams split for a print whose toolhead spool
    changed mid-print (a run-out, or a deliberate early swap) and that FCC recorded
    (the swap log). Returns ``{position: [{sid, grams, segment, runout, from, to}, …]}``
    — one row per spool that fed the position, each charged only ITS segment's
    grams, `from` and `to` its segment's cuts (None for the print's start and end) —
    or ``None`` on any failure, so the caller asks instead (a completion's
    full-footer manual review, a cancel's set to split by hand).

    Per position: segment 0's spool = ``start_spools[pos]`` (the original / run-out;
    else the first swap's ``from_sid``); segment k's spool = the k-th swap's
    ``to_sid``. Segment grams = the difference of the cumulative grams at the swaps;
    the LAST segment = the position's total − the last cumulative, so the per-spool
    grams sum EXACTLY to it (no E-walk drift). The total is `usage_map`'s: a
    completion's footer, or a cancel's partial, whose last segment ends at the
    cancel (`end`, its progress; None for a completion, whose print ran to the end).
    On a segment whose ending swap is a RUNOUT (``ev['runout']``), ``path_filament_g``
    (the sensor→nozzle remnant that leaves the spool but never deposits — pulled at
    the swap) is added to that run-out spool, unless it is back on the head by the time
    the print goes on from that stop.

    `swap_cums` ({swap point: {tool: grams}}, _swap_point's keys) are the
    cumulative grams at each swap, measured in the same download and walk as the
    print's usage (_compute_cancel_usage's `cums_out`; hotfix 2026-11-11, D5): this
    function downloads nothing. A swap with no figure there is no split.

    `single_position` (a printer with one head; Group 64.1): the head stands for the
    ONE tool its usage names, and the total and every swap's figure are read by
    that tool (a figure it lacks is 0 g, never another tool's). The usage arrives
    folded onto the position (_fold_sole_tool), its figures with it, so the split
    charges the grams under the key the uncharged lines read. A usage naming
    several tools (a multi-material print through one head), or swaps recorded at
    several positions, can't be split: None, so the head asks. Before, any sole
    entry was folded onto the position asked about, so a figure of another tool
    could stand for this one's (the swap before T0 first printed, whose figure was
    T1's)."""
    if not swap_log or not swap_cums:
        return None
    by_pos = {}
    for ev in swap_log:
        if not isinstance(ev, dict):
            return None
        by_pos.setdefault(_norm_pos(ev.get('position', 0)), []).append(ev)

    start_spools = start_spools or {}
    sole_tool = None
    if single_position:
        tools = [t for t, g in (usage_map or {}).items() if (g or 0) > 0]
        if len(tools) != 1 or len(by_pos) != 1:
            return None
        sole_tool = tools[0]
    result = {}
    for pos, evs in by_pos.items():
        points = [_swap_point(ev) for ev in evs]
        if None in points:
            return None
        order = sorted(range(len(evs)), key=lambda i: points[i])
        evs, points = [evs[i] for i in order], [points[i] for i in order]
        key = pos if sole_tool is None else sole_tool
        total = _grams_at(usage_map, key)
        if total <= 0:
            return None  # no grams for a swapped position → don't guess
        seg_grams, prev = [], 0.0
        for point in points:
            cum = swap_cums.get(point)
            if cum is None:
                return None  # the walk didn't measure this swap
            c = _grams_at(cum, key)
            # Cumulative must be monotonic and within the total; a bad remap/parse
            # that regresses or overshoots means we can't trust the split. Since
            # Group 56.2 each cumulative is the share of the tool's own walk reached,
            # times its footer, and never past it, so against a completion's footer
            # it can't overshoot; against a cancel's partial, a swap recorded past
            # the cancel can. A swap captured late now splits as given instead of
            # falling back because the raw walk ran over its footer (the review
            # still shows both spools' grams before anything is charged).
            if c < prev - 0.01 or c > total + 0.01:
                return None
            seg_grams.append(max(0.0, c - prev))
            prev = c
        seg_grams.append(max(0.0, total - prev))  # tail segment ties to the total
        first = start_spools.get(str(pos))
        if first is None:
            first = start_spools.get(pos)
        if first is None:
            first = evs[0].get('from_sid')
        seg_spools = [first] + [ev.get('to_sid') for ev in evs]
        if any(sid is None for sid in seg_spools):
            return None  # a segment FCC can't name a spool for: never drop its grams
        cuts = [None] + points + [None if end is None else _swap_point({'progress': end})]
        # A spool that goes on from the stop it came off at (a wrong scan, put right) didn't run out there.
        goes_on = dict(zip(points, seg_spools[1:]))
        rows = []
        for k, (sid, grams) in enumerate(zip(seg_spools, seg_grams)):
            is_runout = bool(k < len(evs) and evs[k].get('runout') and str(goes_on[points[k]]) != str(sid))
            extra = path_filament_g if (is_runout and path_filament_g) else 0.0
            rows.append({'sid': sid, 'grams': round(grams + extra, 2), 'segment': k,
                         'runout': is_runout, 'from': cuts[k], 'to': cuts[k + 1]})
        result[pos] = rows
    return result or None


def _path_filament_g(printer_name):
    """Per-printer sensor->nozzle filament (grams) charged to a RUN-OUT spool: the
    remnant that leaves the spool but never deposits on the part (the user pulls it
    at the swap). Read from config `path_filament_g` — a {printer_name: grams} map
    (with an optional 'default'), or a scalar applied to all printers. 0.0 when
    unset, so the split is deposited-only (a couple grams light on the run-out
    spool, which usually gets run to empty anyway). Core One ~2 g, XL ~4 g."""
    try:
        cfg = config_loader.load_config() or {}
    except Exception:
        return 0.0
    pf = cfg.get('path_filament_g')
    if isinstance(pf, dict):
        v = pf.get(printer_name, pf.get('default', 0))
    elif isinstance(pf, (int, float)):
        v = pf
    else:
        v = 0
    try:
        return max(0.0, float(v))
    except (TypeError, ValueError):
        return 0.0


def _split_to_review_rows(split, active_locs=None):
    """Turn a :func:`_compute_swap_split` result (``{position: [{sid, grams, segment,
    runout}, …]}``) into cancel-review ``spools`` rows — one row per spool, charged its
    OWN segment's grams, with the current used/remaining snapshot for display. Archived
    run-out spools resolve by sid. Same-sid segments (an A→B→A re-load) are SUMMED so
    there is exactly one row per spool (the confirm loop keys by sid, so two same-sid
    rows would silently collapse to one deduct). Returns ``None`` if any spool can't be
    read, so the caller falls back to the full-footer manual review.

    Remaining is against the effective capacity (43.1: own initial_weight, else the
    filament's), None when unknown. `active_locs` names each row's head for the
    confirm's log line (43.5) when its position is one of the printer's.

    Each row carries its `segments` (hotfix 2026-11-11, scope B): [{from, to,
    runout, grams}] for each stretch of the print its spool fed, which the card shows
    beside it ("start → 19%, ran out"), and `n`, its number, where two of a head's start
    at one cut (two stops at the same percentage), for _final_stretch to tell them apart.
    Spools are read through _spool_read, so
    one Spoolman no longer has (its 404 body) is no row: the split is refused."""
    head_of = {}
    for loc_id, p_info in (active_locs or []):
        head_of.setdefault(_norm_pos(p_info.get('position', 0)), str(loc_id).upper())
    by_sid = {}
    for pos, seg_rows in split.items():
        starts = [r.get('from') for r in seg_rows]
        for r in seg_rows:
            sid = r['sid']
            agg = by_sid.setdefault(sid, {'grams': 0.0, 'position': pos, 'runout': False, 'segments': []})
            agg['grams'] += float(r.get('grams', 0) or 0)
            agg['runout'] = agg['runout'] or bool(r.get('runout'))
            if 'from' in r or 'to' in r:
                # `grams` (Group 64 full review, FX5): the stretch's own grams, so a spool
                # weighed while it was off its head is filled in only after it came back.
                agg['segments'].append({'from': r.get('from'), 'to': r.get('to'),
                                        'runout': bool(r.get('runout')),
                                        'grams': round(float(r.get('grams', 0) or 0), 2),
                                        **({'n': r.get('segment')} if starts.count(r.get('from')) > 1 else {})})
    rows = []
    for sid, agg in by_sid.items():
        spool = _spool_read(sid)
        if not spool:
            return None
        used = float(spool.get('used_weight', 0) or 0)
        capacity = spoolman_api.effective_initial_weight(spool)
        grams = round(agg['grams'], 2)
        remaining_before = None if capacity is None else max(0.0, capacity - used)
        remaining_after = None if remaining_before is None else max(0.0, remaining_before - grams)
        disp = spoolman_api.format_spool_display(spool)
        row = {
            'sid': sid,
            'toolhead': head_of.get(_norm_pos(agg['position']), ''),
            'position': agg['position'],
            'grams': grams,
            'current_used': round(used, 2),
            'initial_weight': None if capacity is None else round(capacity, 2),
            'remaining_before': None if remaining_before is None else round(remaining_before, 1),
            'remaining_after': None if remaining_after is None else round(remaining_after, 1),
            'display': disp.get('text', "#%s" % sid),
            'color': disp.get('color', '888888'),
            'ambiguous': False,
            'runout': agg['runout'],
            'auto_split': True,
        }
        if agg['segments']:
            row['segments'] = agg['segments']
        rows.append(row)
    rows.sort(key=lambda r: r['sid'])
    return rows or None


def _uncharged_usage(usage_map, charged_positions):
    """Group 43.4 — {position(str): grams} for every head the print used that no
    review row charges: a head emptied mid-print, the everyday case once a
    confirmed move can take a spool off a printing head (Group 39.4). Shared by
    the cancel review and the spool_changed completion review, so neither drops
    a head's grams silently."""
    charged_pos = {_norm_pos(p) for p in charged_positions}
    return {str(p): round(float(g), 2) for p, g in (usage_map or {}).items()
            if (g or 0) > 0 and _norm_pos(p) not in charged_pos}


def _carry_uncharged(record, unresolved, printer_name, fb_url, active_locs=None, heads=None,
                     source=None, read_at=None, notes=None, phrases=None, sets=None):
    """Put `unresolved` on a review record, with the heads at the end for the
    card's picker, and return the log-line tail that names it ('' when none).
    Confirm reports whatever nobody picks as the job's shortfall.

    `heads` (hotfix 2026-11-11): the card's heads from the print-end read. They go
    on the record whatever is unresolved, with where they were read (`source`,
    `read_at`), and nothing is read now; `notes` are the held lines' notes and
    `phrases` their words in the log line (_explain_unresolved); `sets` (scope B,
    _held_sets) the lines shown as a set of spools, as `unresolved_sets`."""
    if heads is not None:
        record["heads_at_end"] = heads
        _say_where_heads_were_read(record, source, read_at)
        if unresolved:
            record["unresolved_usage"] = unresolved
            kept = {k: v for k, v in (notes or {}).items() if k in unresolved}
            if kept:
                record["unresolved_notes"] = kept
            in_sets = {k: v for k, v in (sets or {}).items() if k in unresolved}
            if in_sets:
                record["unresolved_sets"] = in_sets
        return _uncharged_tail(unresolved, phrases, heads, _name_spools_on(record))
    if unresolved:
        record["unresolved_usage"] = unresolved
        record["heads_at_end"] = _heads_snapshot(printer_name, fb_url, active_locs=active_locs)
    _name_spools_on(record)
    return _uncharged_tail(unresolved)


def _answered(swap_log):
    """Whether a person answered at one of these swaps. One FCC put down itself, for a spool
    weighed at a stop, was asked of nobody (print_monitor._swaps_at_end)."""
    return any(ev.get('asked') and not ev.get('noticed') for ev in swap_log or [] if isinstance(ev, dict))


def _still_asks(because, names=None, unanswered=None):
    """The end of a review's line for a print with an answered change (Group 72), or for one
    nobody was asked about (`unanswered`), whose spool was weighed while it printed."""
    if not because:
        return ""
    lead = "FCC asks because" if unanswered else "You answered at a change during this print, but FCC still asks:"
    return f" {lead} {_named(_esc(because), names)}."


def _changed_heads_words(changed_positions, rows, heads=None):
    """The heads a spool changed on, for the spool_changed line: each as the card's rows
    name it (its toolhead; else the head the card's heads give it), else T<n>, the
    slicer's tool as the card's lines say it with no name, escaped: "XL-1",
    "XL-1 and XL-3". Group 65's picture walk (Derek, 2026-11-24): the card's rows said
    HEAD-1 and its banner "toolhead position(s) 0"; this line said "position(s) [0]"."""
    names = []
    for pos in sorted(changed_positions or []):
        def _named(x):
            return isinstance(x, dict) and str(x.get('position')) == str(pos) and x.get('toolhead')
        name = (next((r['toolhead'] for r in rows or [] if _named(r)), None)
                or next((h['toolhead'] for h in heads or [] if _named(h)), None)
                or f"T{pos}")
        if name not in names:
            names.append(name)
    names = [_esc(n) for n in names]
    if len(names) > 1:
        return ", ".join(names[:-1]) + " and " + names[-1]
    return names[0] if names else ""


def _route_completion_to_review(printer_name, filename, job_id, usage_map, fb_url,
                               changed_positions, active_locs=None, swap_log=None,
                               start_spools=None, heads=None, heads_source=None,
                               heads_read_at=None, swap_cums=None, end_at=None, lost_contact=None,
                               seen_by_head=None, asks_because=None, began=None):
    """22.3 minimum-viable: a COMPLETED print where a used toolhead's mapped spool
    CHANGED mid-print is NOT auto-applied (the full footer would dump the whole
    tool's usage on the replacement spool, zeroing the run-out spool). Stash a
    'spool_changed' review carrying the completion-time preview rows so the user
    splits the grams manually — reusing the cancel-review confirm pipeline verbatim
    (api_cancel_deduct_confirm routes any kind with `spools` rows through the per-sid
    partial loop). Writes NO ledger (confirm/dismiss owns that), so exactly-once
    holds via the review store + ledger guards.

    `swap_log` (22.3(b)) is persisted on the review record for two reasons: it's the
    per-segment history a validated automatic apportionment will split on, and it lets
    the review surface "this spool ran during segment k" context. It does NOT change
    today's behavior (the user still splits manually) — it's carried, not yet consumed
    for the math.

    `heads` (hotfix 2026-11-11) is the print-end read. Given, a head whose spool
    changed during the print (or that held two at the end) and that the split
    doesn't cover is HELD: no row, its grams on a line that offers every spool it
    had, with a note (Derek's rule: a change during the print always asks; the
    rows used to pre-fill the spool on the head after the download with the whole
    head's grams). The other heads' rows are the print-end spools, a split head
    whose print-end read disagrees with the recorded swaps keeps its split with a
    note, and a row whose head holds another spool now says so.

    `swap_cums` (hotfix 2026-11-11, D5): the cumulative grams at each recorded
    swap, measured in the download the footer was read from (_compute_cancel_usage's
    `cums_out`). The split is computed from them; the file is never downloaded
    again for it (that took another 20 minutes on the INDX). Without them a swapped
    head is asked about: the manual review, or with the print-end read a set of
    every spool it had, nothing pre-filled.

    `asks_because` (Group 72): a print with an answered change whose review opens all the
    same says why, on the card and in its line (_answered_plan's words). `began`: what FCC
    kept of its start (_whole_print). One whose record was put right may have had no spool
    changed at all, only one weighed: its `changed_positions` are empty, and nothing says
    a spool changed."""
    if print_deduct_ledger.was_deducted(printer_name, job_id):
        # Already settled — clear any stale pending so "ledger ⟹ no pending" holds.
        cancel_review_store.pop_pending(printer_name, job_id)
        return {"status": "skipped", "reason": "already processed", "job_id": job_id}
    if cancel_review_store.has_pending(printer_name, job_id):
        return {"status": "skipped", "reason": "already pending", "job_id": job_id}
    # Group 64.1: a one-position printer's sole-tool usage and its swaps' figures on
    # the position, together (a no-op when _compute_cancel_usage already folded
    # them), so the split and the uncharged lines read one key and no gram is on
    # a row and a line at once.
    usage_map, swap_cums, _ = _fold_sole_tool(printer_name, usage_map, swap_cums)
    splits = _swaps_that_split(printer_name, usage_map, heads, start_spools, swap_log, swap_cums)
    # 22.3(b) AUTO-SPLIT: when the print's download measured its swaps, charge EACH
    # spool that fed the toolhead only its OWN segment's grams (run-out spool
    # 0->swap, replacement swap->end) so both are shown + settled together. Degrades
    # to the full-footer manual review when there's no swap_log (coarse start-vs-end
    # diff only) or the walk couldn't measure the swaps. The confirm loop applies
    # every `spools` row by sid, so there's no confirm-side change either way.
    split_rows = None
    split = None
    if splits:
        single_pos = _printer_is_single_position(printer_name)
        if single_pos:
            # One head: the slicer's tool INDEX legitimately differs from the
            # printer's POSITION (an MMU-profile file marks slot 1 on a one-head
            # machine), so positions can't be matched against usage_map here —
            # that is exactly what the fold is for. Take the swaps as given.
            live_swaps = list(splits)
        else:
            # Several heads: index IS position, so a swap on a head the footer
            # charges nothing for printed nothing. Drop it — left in, it becomes
            # a segment that the fold would hand another tool's grams.
            used_positions = {_norm_pos(p) for p, grams in (usage_map or {}).items()
                              if (grams or 0) > 0}
            live_swaps = [ev for ev in splits
                          if _norm_pos(ev.get('position', 0)) in used_positions]
        if live_swaps:
            split = _compute_swap_split(
                usage_map, live_swaps, start_spools, swap_cums or {},
                path_filament_g=_path_filament_g(printer_name),
                single_position=single_pos)
            if split:
                # Group 64 full review (SP1): a head whose swaps don't follow on from the
                # spool FCC saw before each is no split. With the print-end read it is held
                # as a set (_held_heads says why); without, it gets the full-footer row to
                # split by hand, as a swap the walk didn't measure does.
                chain = _swaps_by_position(live_swaps)
                first = _start_map(start_spools)
                split = {p: segs for p, segs in split.items()
                         if not _split_start_check(first.get(_norm_pos(p)), chain.get(_norm_pos(p)) or [])
                         and not _unplaced(chain.get(_norm_pos(p)))} or None
            if split:
                split = _where_they_printed(split)
                split_rows = _split_to_review_rows(split, active_locs)
    # Every position a row charges (the split's own, and whatever the resolver
    # finds), so a used head with no spool rides along as unresolved (43.4).
    charged = set()
    # Group 64 fix review 2 (CS2 / CX5): with no print-end read, MMU slots sharing one
    # Position give no row (SP4); their line says so here too, as on a cancel's card.
    mmu = {}
    held = {}
    unread = set()
    row_notes = {}
    if heads is not None:
        # The print-end read: the split covers its swapped heads; a head that
        # changed during the print, or held two spools, and that the split doesn't
        # cover is held for a pick; the rest are the print-end spools' rows.
        words = _heads_words(heads_source)
        covered = {_norm_pos(p) for p in (split or {})} if split_rows else set()
        all_held = _held_heads(heads, start_spools, splits, usage_map)
        held = {p: info for p, info in all_held.items() if p not in covered}
        # Group 64.2 (9): one rule with the cancel's split (_split_held_swaps): a split
        # head whose print-end read names another spool than its last recorded swap
        # loaded (or no spool, or two) is held as a set, nothing pre-filled. The read
        # names a spool FCC never saw loaded, so part of the last segment may be that
        # spool's; the split used to stand with a note under its last row.
        if covered:
            by_pos = {_norm_pos(h.get('position')): h for h in heads}
            swaps = _swaps_by_position(swap_log)
            refused = {p: why for p, why in
                       ((p, _split_end_check(by_pos.get(p), swaps.get(p) or [])) for p in covered)
                       if why}
            if refused:
                for p, why in refused.items():
                    covered.discard(p)
                    held[p] = dict(all_held.get(p) or {"toolhead": f"T{p}", "sids": [], "start": None,
                                                       "why": "swapped", "events": swaps.get(p) or []},
                                   split=why)
                split = {p: segs for p, segs in split.items() if _norm_pos(p) in covered} or None
                split_rows = _split_to_review_rows(split, active_locs) if split else None
                if split and not split_rows:
                    # A spool of the rest of the split can't be read now: every swapped
                    # head the split covered is asked about instead.
                    for p in covered:
                        held[p] = dict(all_held.get(p) or {}, split="unmeasured")
                    covered, split = set(), None
        rest_usage = {p: g for p, g in (usage_map or {}).items()
                      if _norm_pos(p) not in covered and _norm_pos(p) not in held and (g or 0) > 0}
        rest_rows = _resolve_usage_to_spools(
            printer_name, rest_usage, fb_url, active_locs=active_locs,
            charged_out=charged, heads=heads, unread_out=unread) if rest_usage else []
        # Review fix (hotfix 2026-11-11): a split one of whose spools also has a
        # plain row (one spool feeding two heads) is refused, as the cancel's is
        # (_accept_splits): the confirm keys rows by spool, so one of the two rows'
        # grams was lost and a false uncharged-grams card opened. The head is a set
        # of its spools to split by hand (a change during the print always asks).
        shared = _splits_sharing_a_row(split, rest_rows) if split_rows else {}
        if shared:
            for pos, sids in shared.items():
                p = _norm_pos(pos)
                covered.discard(p)
                held[p] = dict(all_held.get(p) or {"toolhead": f"T{p}", "sids": [], "start": None,
                                                   "why": "swapped", "events": []},
                               split="shared", shared=sids)
            split = {p: segs for p, segs in split.items() if _norm_pos(p) in covered} or None
            split_rows = _split_to_review_rows(split, active_locs) if split else None
            if split and not split_rows:
                # A spool of the rest of the split can't be read now: every swapped
                # head the split covered is asked about instead.
                for p in covered:
                    held[p] = dict(all_held.get(p) or {}, split="unmeasured")
                covered, split = set(), None
        charged.update(covered)
        rows = _one_row_each(split_rows, rest_rows)
    elif split_rows:
        # The split only covers the positions that were SWAPPED. Every other
        # position still printed and still has to be charged — short-circuiting
        # the full-footer resolve here dropped them silently (an 8-head print
        # with one swap billed one head and lost the other seven).
        covered = {_norm_pos(p) for p in (split or {})}
        while True:
            rest_usage = {p: g for p, g in (usage_map or {}).items()
                          if _norm_pos(p) not in covered and (g or 0) > 0}
            rest_rows = _resolve_usage_to_spools(
                printer_name, rest_usage, fb_url, active_locs=active_locs,
                charged_out=charged, mmu_out=mmu) if rest_usage else []
            # Review fix: a split head one of whose spools also has a plain row gets
            # the plain rows instead (the review's rows from before the split), so
            # every spool has one row; its grams are then split by hand.
            shared = _splits_sharing_a_row(
                {p: segs for p, segs in split.items() if _norm_pos(p) in covered}, rest_rows)
            if not shared:
                break
            covered -= {_norm_pos(p) for p in shared}
        if covered != {_norm_pos(p) for p in split}:
            split = {p: segs for p, segs in split.items() if _norm_pos(p) in covered} or None
            split_rows = _split_to_review_rows(split, active_locs) if split else None
            if split and not split_rows:
                # A spool of the rest of the split can't be read now: every head
                # gets the plain rows, as when the split can't be built at all.
                covered, split = set(), None
                rest_rows = _resolve_usage_to_spools(
                    printer_name, usage_map, fb_url, active_locs=active_locs, charged_out=charged,
                    mmu_out=mmu)
        charged.update(covered)
        rows = _one_row_each(split_rows, rest_rows)
    else:
        rows = _resolve_usage_to_spools(
            printer_name, usage_map, fb_url, active_locs=active_locs, charged_out=charged, mmu_out=mmu)
    # 22.3(b): True when the rows charge each swapped head's spools their own
    # segments (taken after the review fix above, which can refuse a split).
    auto_split = bool(split_rows)
    unresolved = _uncharged_usage(usage_map, charged)
    card = {}
    if heads is not None:
        notes, phrases = _explain_unresolved(unresolved, heads, held, start_spools, unread, words)
        card = {"heads": _card_heads(heads, start_spools, swap_log, usage_map),
                "source": heads_source, "read_at": heads_read_at, "notes": notes, "phrases": phrases,
                # Scope B: a head whose spool changed during the print, which the
                # split doesn't cover, is a set of every spool it had.
                "sets": _held_sets(unresolved, heads, held)}
    unanswered = bool(asks_because) and not _answered(swap_log) or None
    if not rows:
        # The replacement isn't bound right now — still recoverable via no_spool.
        # (Shouldn't usually reach here: a flagged position has a bound end spool.)
        if heads is not None:
            # Every used head was held: a card to pick on, never a re-read at Apply.
            return _stash_unresolved_review(
                printer_name, filename, job_id, 1.0, usage_map=usage_map, no_spool=True,
                heads=card["heads"], heads_source=heads_source, notes=card["notes"],
                phrases=card["phrases"],
                **_given(heads_read_at=heads_read_at, sets=card["sets"] or None,
                         swap_left_at=_swap_left_at(swap_log) or None, end_at_s=end_at,
                         # Group 65 fix review 4 (RY1): a finish seen only after lost contact,
                         # and (fix review 5, RZ1 / RZ3) what its Apply holds by.
                         lost_contact=lost_contact, seen_by_head=seen_by_head or None,
                         swap_left_unseen=_swap_left_unseen(swap_log) or None,
                         asks_because=asks_because, asks_unanswered=unanswered,
                         on_since=_on_since(began, swap_log, start_spools)))
        return _stash_unresolved_review(printer_name, filename, job_id, 1.0,
                                        usage_map=usage_map, no_spool=True,
                                        **_given(notes={str(p): _mmu_shared_note(h) for p, h in mmu.items()} or None,
                                                 mmu_shared=mmu or None, asks_because=asks_because,
                                                 asks_unanswered=unanswered,
                                                 on_since=_on_since(began, swap_log, start_spools)))
    left_at = _swap_left_at(swap_log)
    # Decision 1 (Group 64): as a cancel's card. Group 65 fix review 3 (RX2): a finish
    # FCC saw only after lost contact holds a spool it weighed while it couldn't see the
    # print, what it saw printed before that counted (the download's figures at the
    # progress it last saw, beside its swaps'). With no print-end read too: what was
    # weighed during the print shows without one.
    seen = _seen_progress(lost_contact)
    cums = swap_cums or {}
    _mark_weighed_rows(rows, heads, end_at, left_at, heads_source, _swap_back_spans(swap_log),
                       unseen=_unseen_stretch(lost_contact),
                       # Fix review 4 (RY2): the share only for the spool FCC saw on the head.
                       seen_share=lambda r: _seen_share_on_head(
                           r, r.get('sid'), 1.0, seen, None, start_spools, swap_log,
                           walked_at=lambda pos, x: _cum_at(cums.get(_swap_point({"progress": x})), pos)),
                       left_unseen=_swap_left_unseen(swap_log), swap_log=swap_log, began=began,
                       start_spools=start_spools)
    total = round(sum(r['grams'] for r in rows) + sum(unresolved.values()), 2)
    # Group 72: not a head whose only swaps are from a spool to itself, and that has it still.
    swaps = _swaps_by_position(swap_log)
    changed_positions = [p for p in changed_positions if not swaps.get(_norm_pos(p))
                         or any(not _same_spool(ev) for ev in swaps[_norm_pos(p)])
                         or (held.get(_norm_pos(p)) or {}).get("why") == "changed"]
    record = {
        "printer_name": printer_name,
        "job_id": str(job_id),
        "filename": filename,
        "progress": 1.0,
        "total_grams": total,
        "spools": rows,
        "ambiguous": False,
        "kind": "spool_changed",
        # 22.3(b): True when the per-segment grams were AUTO-computed (each row's
        # `grams` is that spool's OWN segment, pre-filled for one-tap confirm);
        # False = the legacy full-footer-on-current-spool manual split.
        "auto_split": auto_split,
        "changed_positions": sorted(changed_positions),
        # The ordered mid-print swap history (empty when only the coarse start-vs-end
        # diff fired) — the per-segment source + the review's context.
        "swap_log": list(swap_log) if swap_log else [],
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    # Group 64 full review: what the Apply checks Decision 1 against again.
    if left_at:
        record["swap_left_at"] = left_at
    if _swap_left_unseen(swap_log):
        record["swap_left_unseen"] = _swap_left_unseen(swap_log)     # Group 65 fix review 5 (RZ3)
    if end_at is not None and heads is not None:
        record["end_at_s"] = end_at
    if lost_contact:
        record["lost_contact"] = lost_contact      # Group 65 fix review 3 (RX2)
        if seen_by_head:
            record["seen_by_head"] = seen_by_head  # Group 65 fix review 5 (RZ1)
    record.update(_given(on_since=_on_since(began, swap_log, start_spools)))
    if asks_because:
        record.update(_given(asks_because=asks_because, asks_unanswered=unanswered))
    if heads is not None:
        # D1: one read of the heads right before the stash; a row whose head holds
        # another spool now keeps its print-end spool and says so.
        row_notes = _merge_notes(row_notes, _row_notes_after_end(printer_name, fb_url, heads, rows, words))
        if row_notes:
            record["row_notes"] = row_notes
        uncharged = _carry_uncharged(record, unresolved, printer_name, fb_url, heads=card["heads"],
                                     source=heads_source, read_at=heads_read_at,
                                     notes=card["notes"], phrases=card["phrases"], sets=card["sets"])
    else:
        uncharged = _note_mmu_lines(record, mmu, _carry_uncharged(record, unresolved, printer_name, fb_url,
                                                                  active_locs=active_locs))
    cancel_review_store.add_pending(record)
    # Then claim the deferred-fetch slot too, so a queued kind='complete' retry (a
    # prior finish-screen lock) can't later auto-apply the full footer behind this
    # review. After the review is written (Group 56 review, round 4: popping first
    # lost the entry when the review write then failed), and best-effort: the
    # loop drops a leftover entry once it sees the review.
    try:
        cancel_fetch_store.pop_pending(printer_name, job_id)
    except Exception:
        pass
    how = "auto-split proposed" if auto_split else "full footer NOT auto-applied"
    on = _changed_heads_words(changed_positions, rows, record.get('heads_at_end'))
    lead = (f"🔁 {printer_name}: spool changed mid-print ('{_esc(filename)}'){' on ' + on if on else ''} — {how}; "
            f"review the split" if changed_positions else
            f"⚖️ {printer_name}: a spool's weight changed mid-print ('{_esc(filename)}'), so nothing is charged yet; "
            f"review the grams")
    state.add_log_entry(
        f"{lead}: {total:.2f}g across {len(rows)} spool(s){uncharged}."
        f"{_still_asks(asks_because, record.get('spool_names'), unanswered)}",
        "WARNING", rows[0]['color'],
        meta={"type": "cancel_deduct_pending",
              "printer_name": printer_name, "job_id": str(job_id)})
    return {"status": "pending_spool_changed", "spools": len(rows),
            "job_id": str(job_id), "auto_split": auto_split}


def _preview_row(sid, spool, toolhead, pos, grams, ambiguous):
    """One review row: the spool, the head and the grams, with its used and
    remaining as Spoolman has them now (for display)."""
    used = float(spool.get('used_weight', 0) or 0)
    # 43.1 — the same effective capacity the apply loop clamps against
    # (own initial_weight, else the filament's). `initial_weight or 0`
    # showed "0 g left" for every inherit-weight spool. None = unknown.
    capacity = spoolman_api.effective_initial_weight(spool)
    if capacity is None:
        remaining_before = remaining_after = None
    else:
        remaining_before = max(0.0, capacity - used)
        remaining_after = max(0.0, remaining_before - grams)
    disp = spoolman_api.format_spool_display(spool)
    return {
        'sid': sid,
        'toolhead': str(toolhead).upper(),
        'position': pos,
        'grams': round(float(grams), 2),
        'current_used': round(used, 2),
        'initial_weight': None if capacity is None else round(capacity, 2),
        'remaining_before': None if remaining_before is None else round(remaining_before, 1),
        'remaining_after': None if remaining_after is None else round(remaining_after, 1),
        'display': disp.get('text', f"#{sid}"),
        'color': disp.get('color', '888888'),
        'ambiguous': bool(ambiguous),
    }


@_sharing_one_list_read
def _resolve_usage_to_spools(printer_name, usage_map, fb_url, active_locs=None, charged_out=None,
                             heads=None, unread_out=None, mmu_out=None):
    """Read-only resolution of {toolhead_position: grams} → the per-spool rows a
    deduct WOULD touch — the cancel-review PREVIEW (no write). Mirrors
    _apply_usage_to_printer's MMU-alias/dedup AND ghost-vs-current resolution
    (`select_deduct_targets`), minus the write, so the preview is faithful to what
    a confirm will deduct. The one deliberate divergence: where the autonomous
    apply SKIPS a genuinely-ambiguous toolhead (2+ distinct loaded spools), this
    interactive preview KEEPS both rows flagged `ambiguous` so the reviewer can see
    the bad assignment and choose. Each row carries a snapshot of the spool's
    current used/remaining for display; the actual write (confirm) re-reads current
    used and applies additively, so a weigh-out between preview and confirm can't be
    clobbered. `active_locs` may be passed pre-resolved to share an MMU probe with a
    paired _apply_usage_to_printer call (22.4(5)); None re-resolves it here.
    `charged_out` (a set), when given, receives every position that produced a
    row: the merge below keeps only one position per spool, and Group 43.4 needs
    the heads that got none.

    `heads` (hotfix 2026-11-11) is the print-end read: given, each head's row is
    the spool it held when the print ended (the read already applied the alias
    fallthrough and the direct-over-ghost pick), and no head is read now. Its
    spool is read through _spool_read: one Spoolman no longer has (or can't
    answer for) gets no row, like an empty head, and its position goes into
    `unread_out` (a set) so the card can say why.

    `mmu_out` (Group 64 full review, SP4): with no print-end read, MMU slots sharing
    one toolhead number and each holding a spool give no row (the first slot's spool
    used to take the head's whole grams), as the apply's own check charges none; the
    position goes into `mmu_out` ({position: holders}) for the card's note.
    """
    rows = []
    if heads is not None:
        grams_at = {_norm_pos(p): g for p, g in (usage_map or {}).items()}
        processed_positions = set()
        for head in heads:
            pos = _norm_pos(head.get('position'))
            if pos in processed_positions or pos not in grams_at:
                continue
            processed_positions.add(pos)
            grams = grams_at[pos]
            if grams <= 0:
                continue
            loc_spools = _head_sids(head)
            for sid in loc_spools:
                spool = _spool_read(sid)
                if spool is None:
                    if unread_out is not None:
                        unread_out.add(pos)
                    continue
                rows.append(_preview_row(sid, spool, head.get('toolhead'), pos, grams, len(loc_spools) > 1))
    else:
        if active_locs is None:
            printer_map = locations_db.get_active_printer_map()
            active_locs = _resolve_active_locs_for_printer(printer_map, printer_name, fb_url)
        processed_positions = set()
        mmu_ids = None
        for loc_id, p_info in active_locs:
            pos = p_info.get('position', 0)
            if pos in processed_positions:
                continue
            if pos not in usage_map:
                continue
            grams = usage_map[pos]
            if grams <= 0:
                continue
            loc_spools = spoolman_api.get_spools_at_location(loc_id)
            if not loc_spools:
                continue  # try the next alias for this position
            processed_positions.add(pos)
            if mmu_ids is None:
                mmu_ids = _mmu_slot_ids()
            if str(loc_id).upper() in mmu_ids:
                holders = _mmu_slot_holders(active_locs, pos, mmu_ids)
                if len(holders) > 1:
                    if mmu_out is not None:
                        mmu_out[pos] = holders
                    continue
            # Mirror the apply loop's ghost-vs-current resolution (22.4(1)); only the
            # rare >1 case fetches the detailed/ghost info, so the single-spool path is
            # unchanged. Preview keeps an ambiguous toolhead's rows (flagged) rather
            # than skipping, so the reviewer can resolve it.
            ambiguous = False
            if len(loc_spools) > 1:
                loc_spools, ambiguous = spoolman_api.select_deduct_targets(loc_id)
            for sid in loc_spools:
                spool = spoolman_api.get_spool(sid)
                if not spool:
                    continue
                rows.append(_preview_row(sid, spool, loc_id, pos, grams, ambiguous))

    # Merge rows that resolve to the SAME spool. One physical spool can feed more
    # than one toolhead position (a shared-spool config, or the dev XL-4/XL-5=
    # #230 case), producing two rows for one sid. The confirm path keys updates
    # by sid (frontend `updates[sid]` + backend `rec_rows={sid:row}`), so two
    # same-sid rows would COLLAPSE to a single deduct — a silent under-deduct
    # (found 2026-06-12: job 690 previewed 1.65g but only ~0.8g applied). Sum the
    # grams here so there's exactly one row per spool: the spool loses filament
    # once, totalled across every position it fed.
    if charged_out is not None:
        charged_out.update(r['position'] for r in rows)
    merged = {}
    for r in rows:
        m = merged.get(r['sid'])
        if m is None:
            merged[r['sid']] = r
        else:
            m['grams'] = round(m['grams'] + r['grams'], 2)
            if m['remaining_before'] is not None:
                m['remaining_after'] = round(max(0.0, m['remaining_before'] - m['grams']), 1)
            if str(r['toolhead']) not in str(m['toolhead']).split(', '):
                m['toolhead'] = f"{m['toolhead']}, {r['toolhead']}"
            # Same-sid rows can't differ in `ambiguous` by construction (a 2+-distinct
            # case yields different sids that never merge), but OR defensively so the
            # flag can't be silently dropped if the row schema grows.
            m['ambiguous'] = bool(m.get('ambiguous')) or bool(r.get('ambiguous'))
    return list(merged.values())


# Why a progress_unknown review couldn't measure its print: the log line's words.
# The review card (cancel_review.js) words the same keys for its banner.
_UNMEASURED_WHY = {
    "replaced": "replaced before a progress reading",
    "unsampled": "it ended before FCC read its progress",
    "no_footer": "its file's filament footer couldn't be read",
    "empty_footer": "its file's filament footer lists no filament",
    "unreadable_moves": "FCC couldn't read its file's moves",
    "no_download": "FCC couldn't download or read its file",
    # Group 64.2 (3): the queue gave the print up at the end of its 72-hour window
    # after its compute kept raising (print_monitor._give_up_fetch).
    "compute_failed": "FCC's deduct of it kept failing",
}


def _stash_unresolved_review(printer_name, filename, job_id, reached_fraction,
                             usage_map=None, *, no_spool=False,
                             progress_unknown=False, ambiguous=False, reason=None,
                             heads=None, heads_source=None, heads_read_at=None,
                             notes=None, phrases=None, sets=None, swap_left_at=None, end_at_s=None,
                             mmu_shared=None, lost_contact=None, figures=None,
                             start_spools=None, swap_log=None, end_at_source=None, end_back_at_s=None,
                             path_g=None, seen_by_head=None, swap_left_unseen=None, asks_because=None,
                             asks_unanswered=None, on_since=None):
    """Stash a persistent, RECOVERABLE review for a print whose usage couldn't be
    finalized — INSTEAD of writing a destructive terminal grams=0 ledger entry that
    would permanently block recovery (the 2026-06-13 silent-loss bug). Two kinds:

      no_spool         — usage WAS computed (real grams in `usage_map`) but NO spool
                         is bound to the toolhead, so there's nowhere to deduct. The
                         confirm endpoint RE-RESOLVES `usage_map` to whatever spool is
                         bound at apply time, so binding the toolhead later recovers it.
      progress_unknown — the print's usage is genuinely UNMEASURABLE (`usage_map` is
                         None). Surfaced non-destructively ("weigh the spool and
                         adjust it directly, or Discard"). `reason` says why, one of
                         _UNMEASURED_WHY's keys, and rides on the record as
                         `unmeasured_reason` for the card: "replaced" (the default: a
                         back-to-back job change replaced it before we ever sampled a
                         real progress), "unsampled" (it ended before FCC read its
                         progress), "no_footer" / "empty_footer" / "unreadable_moves"
                         (a completion, or an ambiguous end, whose filament footer is
                         missing or lists nothing, or whose moves the walk can't read,
                         Group 56.3) or "no_download" (a completion whose file FCC
                         couldn't download, or decode, for _CANCEL_FETCH_MAX_AGE_S).

    `heads` (hotfix 2026-11-11, no_spool only): the card's heads from the
    print-end read, which go on it instead of a read now, with where they were
    read; `notes` say under each line why FCC charged no spool there (a change
    during the print, two spools, a spool it can't read, an empty head) and
    `phrases` the same in the log line; `sets` (scope B, _held_sets) are the lines
    whose spool changed during the print, shown as a set of every spool they had.
    Its Apply then needs a pick per line (api_cancel_deduct_confirm refuses one
    without; a set's line takes one per spool): it never re-reads the heads.
    `mmu_shared` (Group 64 full review, SP4; no print-end read): {position: holders}
    for MMU slots sharing one toolhead number, each holding a spool: the card's heads
    name each slot's spool there, and `notes` (no_spool only) say why under its line.
    `swap_left_at` and `end_at_s` (Group 64 full review, FX2): what its Apply checks
    Decision 1 against, as a card with rows keeps them (_swap_left_at, the print-end
    read's moment): a set's spool that left its head at a swap and was weighed on FCC
    after that is held at the Apply, not charged its share on top. A "couldn't
    measure" card keeps `end_at_s` too (Group 65 review, OR1), with `end_at_source`
    "seen" when it is the last time FCC saw the print, for its Apply once its file
    gives it figures. `start_spools` and `swap_log` (Group 65 review, RW4 / CM2): what
    a card with figures judges a head it hadn't judged by when it is worked out again.
    `asks_because` (Group 72): _route_completion_to_review's.

    Writes NO ledger entry — the review stays recoverable until confirm/dismiss.
    Idempotent: no-ops if a review is already pending or the job was already settled.
    Returns a status dict."""
    if print_deduct_ledger.was_deducted(printer_name, job_id):
        return {"status": "skipped", "reason": "already processed", "job_id": job_id}
    if cancel_review_store.has_pending(printer_name, job_id):
        return {"status": "skipped", "reason": "already pending", "job_id": job_id}

    usage_map = usage_map or {}
    total = round(sum(usage_map.values()), 2) if usage_map else 0.0
    # Binary on purpose: this helper ONLY stashes UNRESOLVED reviews. A neither-flag
    # call must NOT produce kind='partial' — that record (empty spools, no usage_map)
    # would route into the confirm partial loop and 0g-burn the ledger. Default the
    # (caller-error) neither case to the non-destructive progress_unknown kind.
    kind = "no_spool" if no_spool else "progress_unknown"

    if no_spool and heads is not None:
        lines = {str(k): round(float(v), 2) for k, v in usage_map.items() if (v or 0) > 0}
        said = _spool_names(s for words in (phrases or {}).values() for s in _SPOOL_NO.findall(str(words)))
        msg = (f"⚠️ {printer_name}: print used ~{total:.2f}g ('{_esc(filename)}') but no spool "
               f"was charged{_uncharged_tail(lines, phrases, heads, said)}.")
    elif no_spool and mmu_shared:
        # Group 64 fix review 2 (CS2 / CX5): a spool is bound; the slots share a Position.
        # Fix review 3 (TS4): each Position's slots on their own ("MMU-1 and MMU-2 share
        # one Position, and MMU-3 and MMU-4 another"), never all four run together.
        groups = [_and_list(s for s, _ss in h) for h in mmu_shared.values()]
        lead = f"MMU slots {groups[0]} share one Position" + "".join(f", and {g} another" for g in groups[1:])
        # Fix review 4 (US4): the card's other lines (a head that had no spool) are said
        # too, and every line asked for.
        shared = {str(_norm_pos(p)) for p in mmu_shared}
        others = [f"T{_norm_pos(p)}'s" for p, g in sorted((usage_map or {}).items(), key=lambda kv: str(kv[0]))
                  if str(_norm_pos(p)) not in shared and (g or 0) > 0]
        rest = (f"; {_and_list(others)} head{'s' if len(others) > 1 else ''} had no spool"
                if others else "")
        many = len(groups) + len(others) > 1
        msg = (f"⚠️ {printer_name}: print used ~{total:.2f}g ('{_esc(filename)}') but no spool was "
               f"charged: {lead}, each slot holding a spool, so FCC can't tell which slot printed{rest} — "
               f"pick the spool {'each line' if many else 'it'} used in 🛑 Review, or Discard.")
    elif no_spool:
        msg = (f"⚠️ {printer_name}: print used ~{total:.2f}g ('{_esc(filename)}') but it "
               f"couldn't be deducted (no spool bound to the toolhead, or the write was "
               f"rejected) — Review to apply once it's bound, or Discard.")
    else:  # progress_unknown
        if reason not in _UNMEASURED_WHY:
            reason = "replaced"
        msg = (f"❓ {printer_name}: couldn't measure how much '{_esc(filename)}' used "
               f"({_UNMEASURED_WHY[reason]}) — Review to weigh the spool, or Discard.")

    record = {
        "printer_name": printer_name,
        "job_id": str(job_id),
        "filename": filename,
        "progress": float(reached_fraction or 0.0),
        "total_grams": total,
        "spools": [],
        "ambiguous": bool(ambiguous),
        "kind": kind,
        # usage_map drives the confirm RE-RESOLVE for a no_spool review. JSON
        # stringifies int keys on save, so store them as strings explicitly and let
        # the confirm path coerce back to int (the resolve keys on int positions).
        "usage_map": ({str(k): v for k, v in usage_map.items()}
                      if (no_spool and usage_map) else None),
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    if not no_spool:
        record["unmeasured_reason"] = reason
    if no_spool and heads is not None:
        # The print-end read: the heads as they were when the print ended, read no more.
        record["heads_at_end"] = heads
        _say_where_heads_were_read(record, heads_source, heads_read_at)
        kept = {k: v for k, v in (notes or {}).items() if k in (record["usage_map"] or {})}
        if kept:
            record["unresolved_notes"] = kept
        in_sets = {k: v for k, v in (sets or {}).items() if k in (record["usage_map"] or {})}
        if in_sets:
            record["unresolved_sets"] = in_sets
        if swap_left_at:
            record["swap_left_at"] = swap_left_at
        if swap_left_unseen:
            record["swap_left_unseen"] = swap_left_unseen     # Group 65 fix review 5 (RZ3)
        if end_at_s is not None:
            record["end_at_s"] = end_at_s
    elif no_spool:
        # 43.3 — the heads at PRINT END: what the card's picker can name as "the
        # spool that was there", so Apply never silently charges a spool loaded
        # afterwards (and a print sliced for T0 but run on T1 shows T1's spool).
        _, fb_url = config_loader.get_api_urls()
        record["heads_at_end"] = _heads_snapshot(printer_name, fb_url)
        if mmu_shared:
            record["heads_at_end"] = _with_mmu_heads(record["heads_at_end"], mmu_shared)
        kept = {k: v for k, v in (notes or {}).items() if k in (record["usage_map"] or {})}
        if kept:
            record["unresolved_notes"] = kept
    if figures:
        record["figures"] = figures               # Group 65.1 (1b)
        # Group 65 review (RW4 / CM2): what the rescale judges a newly used head by.
        if start_spools is not None:
            record["start_spools"] = start_spools
        if swap_log is not None:
            record["swap_log"] = swap_log
    if figures and path_g is not None:
        record["path_g"] = path_g                 # Group 65 fix review (RC2)
    if not no_spool and end_at_s is not None:
        # Group 65 review (OR1): a "couldn't measure" card's Decision 1 moment, for its
        # Apply once its file gives it figures (_held_by_stamp).
        record["end_at_s"] = end_at_s
        if end_at_source:
            record["end_at_source"] = end_at_source
        if end_back_at_s is not None:
            record["end_back_at_s"] = end_back_at_s
    if lost_contact:
        # Group 65.1 (1): FCC lost sight of the print before it ended; the card says so.
        record["lost_contact"] = lost_contact
        msg = f"{msg} {_lost_contact_sentence(lost_contact)}".rstrip()
        if seen_by_head:
            record["seen_by_head"] = seen_by_head     # Group 65 fix review 5 (RZ1)
    record.update(_given(on_since=on_since))
    if asks_because:
        record.update(_given(asks_because=asks_because, asks_unanswered=asks_unanswered))
    msg += _still_asks(asks_because, _name_spools_on(record), asks_unanswered)
    cancel_review_store.add_pending(record)
    state.add_log_entry(msg, "WARNING", "ffaa00",
                        meta={"type": "cancel_deduct_pending",
                              "printer_name": printer_name, "job_id": str(job_id)})
    return {"status": "pending_unresolved", "kind": kind, "total_grams": total,
            "job_id": str(job_id)}


# Scope C (hotfix 2026-11-11): a fetch record's status while the edge that wrote it
# is still downloading. The live edge writes its print's record before the first
# download (_hold_fetch_in_flight), so a restart or an update during an INDX's
# 20-minute download no longer loses the print; the record turns "awaiting_fetch"
# the first time a download really fails, which is when its nudge is logged.
FETCH_IN_FLIGHT = "in_flight"


def _hold_fetch_in_flight(printer_name, filename, job_id, reached_fraction, kind="cancel",
                          ambiguous=False, start_spools=None, swap_log=None, end_heads=None,
                          lost_contact=None):
    """Scope C (hotfix 2026-11-11): write the print's fetch record before the
    live edge's download, so the print outlives FCC. PrusaLink serves a file at
    ~15 KB/s (job 1141's took 20 minutes); the latch was reset at the edge, and
    until this record the print lived only in the edge thread's memory until its
    review was stashed, so a restart or an update in that window lost it: no
    review, no ledger entry, no warning. After a restart the queue retries it
    (_process_pending_cancel_fetches, once the printer is idle or ready) with the
    heads read when the print ended.

    The record is the one _enqueue_cancel_fetch writes, with `last_status`
    FETCH_IN_FLIGHT and `attempts` 0, and no nudge: the "clear the screen" line is
    logged the first time a download really fails. A record already there (a
    restart's recovery firing the edge again for a print a process before it
    queued) is kept as it is, given only the reads it lacks (the first print-end
    read wins). The live edge calls this before it reads the heads, so a restart
    during that read loses nothing either, and again with the read
    (print_monitor._hold_end_heads), which computes with the record's first read.
    Returns the record as stored. The caller drops it once the compute reaches an
    outcome (print_monitor._settle_fetch)."""
    held = []

    def _hold(rec):
        if isinstance(rec, dict) and rec:
            kept = dict(rec)
            changed = False
            for key, value in (("end_heads", end_heads), ("start_spools", start_spools),
                               ("swap_log", swap_log), ("lost_contact", lost_contact)):
                have = kept.get(key)
                if key == "end_heads" and _usable_heads(have) is None and _usable_heads(value) is not None:
                    # Review fix: a stored read FCC can't use (no spool on any
                    # head) is no first read; a usable one takes its place.
                    have = None
                if value and not have:
                    kept[key] = value
                    changed = True
            held.append(kept)
            return kept if changed else None
        fresh = {
            "printer_name": printer_name, "job_id": str(job_id), "filename": filename,
            "progress": float(reached_fraction), "first_seen": time.time(),
            "kind": kind, "ambiguous": bool(ambiguous), "start_spools": start_spools,
            "swap_log": swap_log, "attempts": 0, "last_status": FETCH_IN_FLIGHT,
        }
        if end_heads:
            fresh["end_heads"] = end_heads
        if lost_contact:
            fresh["lost_contact"] = lost_contact     # Group 65.1 (1)
        held.append(fresh)
        return fresh

    cancel_fetch_store.update_pending(printer_name, job_id, _hold)
    return held[0] if held else None


# Group 64.4 / 64.2 (3), as Derek revised it on 2026-11-20 ("I'd rather do that than
# just stop because something isn't working"): a print whose file downloads and
# can't be read (`decode_failures` on its record), or whose compute raises
# (`raises`), is never given up before the 72-hour window. Its first
# _FETCH_FAST_TRIES tries come at the queue's normal pace (each idle tick); after
# that it waits _FETCH_SLOW_FIRST_S, doubling each time to at most _FETCH_SLOW_MAX_S
# (`next_try_at`), so an 11 MB file isn't pulled off the printer's USB stick every
# 30 seconds for 72 hours, and the printer's other queued prints go ahead between
# tries (one download per printer at a time). A plain failed download (the file
# locked behind the printer's screen) keeps the 30-second pace for the whole window,
# so clearing the screen gets it at the next tick. The warning line's "Try again
# now" button (retry_fetch_now) ends a wait at once.
_FETCH_FAST_TRIES = 3
_FETCH_SLOW_FIRST_S = 300
_FETCH_SLOW_MAX_S = 3600


def _fetch_next_try_at(count, now):
    """When the queue may try a record again after its `count`-th failure of one kind
    (a file that couldn't be read, or a compute that raised): None (the next idle
    tick) for the first _FETCH_FAST_TRIES, then _FETCH_SLOW_FIRST_S later, doubling
    each time, never more than _FETCH_SLOW_MAX_S."""
    if count < _FETCH_FAST_TRIES:
        return None
    wait = _FETCH_SLOW_FIRST_S * (2 ** min(count - _FETCH_FAST_TRIES, 16))
    return now + min(_FETCH_SLOW_MAX_S, wait)


def _fetch_retry_button(printer_name, job_id):
    """The "↻ Try again now" button a fetch's warning line carries (Group 64.4,
    Derek: a way to recover once the cause is fixed): one delegated click in
    cancel_review.js posts /api/cancel_deduct/retry_fetch with the print it names."""
    return (' <button type="button" class="btn btn-sm btn-outline-warning ms-2 py-0 px-1 '
            'fcc-fetch-retry-btn" '
            f'data-fetch-printer="{html.escape(str(printer_name), quote=True)}" '
            f'data-fetch-job="{html.escape(str(job_id), quote=True)}">↻ Try again now</button>')


def _fetch_schedule_words(hours=72, who="It"):
    """How the queue keeps trying, in the warning lines' words, said after the first
    failure (so the quick tries left are one fewer than _FETCH_FAST_TRIES). `hours`
    is print_monitor._CANCEL_FETCH_MAX_AGE_S's (print_monitor passes it; this module
    never imports print_monitor, the import runs one way); `who` starts the
    sentence."""
    more = _FETCH_FAST_TRIES - 1
    times = "once more" if more == 1 else ("twice more" if more == 2 else f"{more} more times")
    # Group 64 full review (WD4): the bound the back-off keeps is the longest wait
    # between tries; "at most once an hour" said the other bound, while the first
    # waits are 5, 10, 20 and 40 minutes.
    first = f"{_FETCH_SLOW_FIRST_S // 60} minutes"
    most = "an hour" if _FETCH_SLOW_MAX_S == 3600 else f"{_FETCH_SLOW_MAX_S // 60} minutes"
    return (f"{who} tries again when the printer is idle, {times} right away, "
            f"then less often, waiting longer each time ({first} at first, up to {most} between tries), "
            f"for up to {int(hours)} hours.")


def _enqueue_cancel_fetch(printer_name, filename, job_id, reached_fraction, kind="cancel",
                          ambiguous=False, start_spools=None, swap_log=None, end_heads=None,
                          decode_error=None, lost_contact=None):
    """Queue a print whose gcode couldn't be fetched yet (the selected-file
    download LOCK, §9.10) for the monitor to retry. `kind` is 'cancel' (default)
    or 'complete' — a COMPLETED Connect-started print locks behind the FINISH
    screen the same way a cancel locks behind the cancel screen; the kind is
    stashed on the record so _process_pending_cancel_fetches routes the retry to
    the right handler (cancel→review, complete→auto-apply). `ambiguous` (carried
    on the record, only meaningful for kind='cancel') means the edge couldn't
    confirm cancel vs completion, so the retried review stays flagged.
    `start_spools` (22.3, kind='complete' only) is the print-start spool snapshot —
    persisted on the record so the deferred completion retry still gets mid-print
    spool-swap detection (the live latch is gone by retry time). `swap_log` (22.3(b),
    kind='complete') is the ordered mid-print swap history, persisted the same way so a
    deferred completion still detects an A→B→A swap the start-vs-end diff would miss.
    Since the hotfix of 2026-11-11 a cancel (ambiguous included) carries both too,
    for its review's check, and every kind carries `end_heads`, the print-end read,
    so a retry hours later (or after a restart) charges or names the spools that
    were on the heads when the print ended. A re-queue keeps the FIRST read: a
    later one may come after a spool was changed.
    Idempotent:
    re-queuing the same job bumps `attempts`, PRESERVES `first_seen` (so the
    max-age give-up window is measured from the FIRST sighting), and does NOT
    re-nudge. The nudge logs exactly ONCE, the first time a download really fails:
    on first queue, or (scope C, hotfix 2026-11-11) on the first failure of the
    record the live edge wrote before its download (_hold_fetch_in_flight, status
    "in_flight", which logs nothing). The read and the write are one locked store
    step (cancel_fetch_store.update_pending), so two writers of one record never
    lose a bump. Returns True if newly queued (nudged), False if it was already
    queued.

    `decode_error` (Group 64.4): the file downloaded and FCC couldn't read it
    (_compute_cancel_usage's "undecodable"). The record counts it in
    `decode_failures` and, after _FETCH_FAST_TRIES of them, waits longer each time
    (`next_try_at`, _fetch_next_try_at) for the rest of the 72-hour window; the
    first is said in one WARNING line, with a "Try again now" button, instead of the
    "clear the screen" nudge, since the file wasn't locked. A plain failed download
    (`last_failure` "download") ends any such wait: a locked file keeps the
    queue's normal pace."""
    nudge = []
    decodes = []

    def _queue(rec):
        if not isinstance(rec, dict) or not rec:
            nudge.append(True)
            fresh = {
                "printer_name": printer_name, "job_id": str(job_id), "filename": filename,
                "progress": float(reached_fraction), "first_seen": time.time(),
                "kind": kind, "ambiguous": bool(ambiguous), "start_spools": start_spools,
                "swap_log": swap_log,
                "attempts": 1, "last_status": "awaiting_fetch",
            }
            if end_heads:
                fresh["end_heads"] = end_heads
            if lost_contact:
                fresh["lost_contact"] = lost_contact     # Group 65.1 (1)
            if decode_error:
                fresh["decode_failures"] = 1
                fresh["last_error"] = str(decode_error)
                decodes.append(1)
            fresh["last_failure"] = "decode" if decode_error else "download"
            return fresh
        if rec.get("last_status") == FETCH_IN_FLIGHT:
            nudge.append(True)          # the first download of it that really failed
        rec.update({"printer_name": printer_name, "job_id": str(job_id),
                    "filename": filename, "progress": float(reached_fraction),
                    "kind": kind, "ambiguous": bool(ambiguous),
                    # Preserve an already-captured snapshot/log if this re-queue lacks one.
                    "start_spools": start_spools or rec.get("start_spools"),
                    "swap_log": swap_log or rec.get("swap_log"),
                    "attempts": int(rec.get("attempts", 0) or 0) + 1,
                    "last_status": "awaiting_fetch"})
        first_read = rec.get("end_heads") or end_heads
        if _usable_heads(rec.get("end_heads")) is None and _usable_heads(end_heads) is not None:
            first_read = end_heads      # a stored read FCC can't use is no first read
        if first_read:
            rec["end_heads"] = first_read
        if lost_contact and not rec.get("lost_contact"):
            rec["lost_contact"] = lost_contact     # Group 65.1 (1): the first one kept
        if decode_error:
            try:
                count = int(rec.get("decode_failures", 0) or 0) + 1
            except (TypeError, ValueError):
                count = 1
            rec["decode_failures"] = count
            rec["last_error"] = str(decode_error)
            rec["last_failure"] = "decode"
            due = _fetch_next_try_at(count, time.time())
            if due is None:
                rec.pop("next_try_at", None)
            else:
                rec["next_try_at"] = due
            decodes.append(count)
        else:
            # A plain failed download (a locked file): the queue's normal pace.
            rec["last_failure"] = "download"
            rec.pop("next_try_at", None)
        return rec

    cancel_fetch_store.update_pending(printer_name, job_id, _queue)
    if decodes:
        # The file downloaded and couldn't be read: no "clear the screen" nudge (the
        # file wasn't locked); its first failure is said once, with the button.
        if decodes[0] == 1:
            state.add_log_entry(
                f"⚠️ {printer_name}: FCC downloaded the file of job {_esc(job_id)} "
                f"('{_esc(filename)}') but couldn't read it ({_esc(decode_error)}). "
                f"{_fetch_schedule_words()}{_fetch_retry_button(printer_name, job_id)}",
                "WARNING", "ffaa00",
                meta={"type": "fetch_retry", "printer_name": printer_name, "job_id": str(job_id)})
        return bool(nudge)
    if not nudge:
        return False
    pct = max(0.0, min(1.0, float(reached_fraction))) * 100
    if ambiguous:
        # The ambiguous edge fires at IDLE (file already unlocked), so this path
        # is only a transient blip — use neutral wording (NOT "clear the screen").
        state.add_log_entry(
            f"❓ Print on {printer_name} (~{pct:.0f}%, '{_esc(filename)}') ended without a "
            f"clear cancel/finish signal and its gcode isn't readable yet — I'll "
            f"retry and surface a review when it's readable.",
            "WARNING", "ffaa00",
            meta={"type": "cancel_deduct_awaiting",
                  "printer_name": printer_name, "job_id": str(job_id)})
    elif kind == "complete":
        state.add_log_entry(
            f"✅ Completed print on {printer_name} ('{_esc(filename)}') detected — the "
            f"printer is still showing the finish screen, so the gcode is locked. "
            f"Clear it on the printer and I'll record the deduct automatically.",
            "INFO",
            meta={"type": "complete_deduct_awaiting",
                  "printer_name": printer_name, "job_id": str(job_id)})
    else:
        state.add_log_entry(
            f"🛑 Cancelled print on {printer_name} (~{pct:.0f}%, '{_esc(filename)}') detected — "
            f"the printer is still showing the cancel screen, so the gcode is locked. "
            f"Clear it on the printer and I'll record the partial deduct automatically.",
            "WARNING", "ffaa00",
            meta={"type": "cancel_deduct_awaiting",
                  "printer_name": printer_name, "job_id": str(job_id)})
    return True


def retry_fetch_now(printer_name, job_id):
    """The warning line's "↻ Try again now" (Group 64.4; Derek, 2026-11-20: a way to
    recover once he has fixed what kept the file from being read or the deduct from
    working). Ends the record's wait and gives it _FETCH_FAST_TRIES quick tries
    again: the queue tries it at the next tick the printer is idle. Writes nothing
    to Spoolman. Returns (ok, msg) in words for the toast."""
    printer_name = str(printer_name or "").strip()
    job_id = str(job_id or "").strip()
    if not printer_name or print_deduct_ledger._is_blank_job(job_id):
        return False, "That line names no print FCC can look up."
    if print_deduct_ledger.was_deducted(printer_name, job_id) or \
            cancel_review_store.has_pending(printer_name, job_id):
        return False, (f"Job {job_id} on {printer_name} is settled already: its deduct is "
                       f"recorded, or its review is waiting in 🛑 Review.")
    if not prusalink_api.print_file_downloads_on():
        # Group 68.6: the queue downloads nothing while they are off, so nothing would
        # try it "as soon as the printer is idle". The record is left as it is.
        return False, (f"Print-file downloads are off on this FCC (its FCC_PRINT_FILE_DOWNLOADS "
                       f"setting), so job {job_id} on {printer_name} can't be tried again here.")
    found = []

    def _reset(rec):
        if not isinstance(rec, dict) or not rec:
            return None
        kept = dict(rec)
        kept.pop("next_try_at", None)
        kept["decode_failures"] = 0
        kept["raises"] = 0
        found.append(kept)
        return kept

    cancel_fetch_store.update_pending(printer_name, job_id, _reset)
    if not found:
        return False, (f"Nothing is waiting for job {job_id} on {printer_name} any more: "
                       f"FCC has finished with it.")
    state.add_log_entry(
        f"🔁 {printer_name}: job {_esc(job_id)} ('{_esc(found[0].get('filename'))}') will be "
        f"tried again as soon as the printer is idle (Try again now).", "INFO")
    return True, f"FCC tries job {job_id} on {printer_name} again as soon as the printer is idle."


@app.route('/api/cancel_deduct/retry_fetch', methods=['POST'])
def api_cancel_deduct_retry_fetch():
    """POST {printer_name, job_id}: the warning line's "↻ Try again now"
    (retry_fetch_now). Answers {success, msg}."""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        data = {}
    try:
        ok, msg = retry_fetch_now(data.get("printer_name"), data.get("job_id"))
    except Exception as e:
        state.logger.warning(f"retry_fetch failed for {data!r}: {e}")
        return jsonify({"success": False,
                        "msg": "FCC couldn't reach its queue just now. Try again in a moment."}), 500
    return jsonify({"success": bool(ok), "msg": msg})


def _create_pending_cancel_review(printer_name, filename, job_id, reached_fraction,
                                  fb_url=None, ambiguous=False, progress_unknown=False,
                                  unmeasured_reason=None, end_heads=None, start_spools=None,
                                  swap_log=None, lost_contact=None, replaced=False):
    """Compute the cancelled-print partial and STASH it for review instead of
    auto-writing (FilaBridge absorption design §9.7). Idempotent against the
    ledger (already confirmed/dismissed) and the pending store (already queued).
    On success raises a 'cancel_deduct_pending' activity-log line (with meta) so
    the dashboard shows a "🛑 Review" button. Returns a status dict.

    ambiguous=True (2026-06-13): the print reached idle WITHOUT an observed
    terminal state, so we couldn't confirm cancel vs completion. The compute is
    identical (the partial at `reached_fraction`, the retained progress = the
    confidence hint), but the record is flagged and the log/overlay reword to
    "couldn't confirm". Still NEVER auto-deducts — it's a review either way. An
    ambiguous end FCC can't measure (its footer missing or empty, or moves the walk
    can't read) may have been a completion, so it opens the "couldn't measure"
    review instead of a 0 g ledger entry (Group 56.3's rule for completions).

    progress_unknown=True: `unmeasured_reason` says why ("replaced" by the next job,
    the default; "unsampled" when the print ended before FCC ever read its
    progress), for the review's log line and card.

    The heads (hotfix 2026-11-11, prod job 1141): `end_heads` is the print-end
    read, {heads, source, at}, taken when FCC saw the print end, before the
    download; `start_spools` and `swap_log` are the print-start snapshot and the
    swaps recorded at each resume. The review's rows are the spools the print-end
    read names, never a read after the download (job 1141's card named #229,
    loaded on RCOI-5 during its 20-minute download). A head FCC can't vouch for
    is held for a pick with every spool it had offered, never pre-filled: one
    whose spool changed during the print (a recorded swap, or the start snapshot
    advanced by the swaps against the print-end read), one with two spools on it,
    one whose spool FCC can't read now. With no usable print-end read but a start
    snapshot, the heads are read after the download only to check them against
    it (`late`); with neither, this is the code from before. All three ride a
    queued fetch.

    Scope B (hotfix 2026-11-11): a head whose spool was swapped during the print,
    and that FCC recorded, is split at the swaps, its figures measured in this one
    download and walk (`swap_points`); a head it can't split, and one whose spool
    changed with no swap recorded, is a set of every spool it had, nothing
    pre-filled (_stash_cancel_review_from_heads)."""
    if fb_url is None:
        _, fb_url = config_loader.get_api_urls()
    fetch_kw = _given(end_heads=end_heads, start_spools=start_spools, swap_log=swap_log,
                      lost_contact=lost_contact)
    began = end_heads.get("began") if isinstance(end_heads, dict) else None
    on_since = _given(on_since=_on_since(began, swap_log, start_spools))
    # Group 65.1 (1): an end FCC saw only after it lost sight of the print; every
    # review this opens keeps it, and its card and log line say so.
    seen = _given(lost_contact=lost_contact or None)
    # Group 65 review (OR1): a "couldn't measure" card's Decision 1 moment.
    unmeasured_end = _unmeasured_end(end_heads, lost_contact)

    if print_deduct_ledger.was_deducted(printer_name, job_id):
        # Already confirmed/dismissed. Clear any stale pending so the invariant
        # "ledger ⟹ no pending" holds even after an odd crash sequence.
        cancel_review_store.pop_pending(printer_name, job_id)
        return {"status": "skipped", "reason": "already processed", "job_id": job_id}
    if cancel_review_store.has_pending(printer_name, job_id):
        return {"status": "skipped", "reason": "already pending", "job_id": job_id}

    if progress_unknown:
        # We never sampled a real progress for this job (a back-to-back job change
        # replaced it before the monitor measured it). Prefix-parsing at 0% would
        # fold to a misleading no_usage 0g and permanently lose it; the footer would
        # massively over-deduct. So don't compute or download — stash a
        # non-destructive "couldn't measure usage — weigh the spool" review.
        out = _stash_unresolved_review(printer_name, filename, job_id,
                                       reached_fraction, usage_map=None,
                                       progress_unknown=True, ambiguous=ambiguous,
                                       reason=unmeasured_reason, **seen, **unmeasured_end,
                                       **on_since)
        if unmeasured_reason == "unsampled" and ambiguous:
            # Group 65.1 (1c): the print ended (or FCC restarted) before FCC read its
            # progress, and the printer is idle: its file is read once for the card's
            # figures, so the card can charge the whole print or a percentage typed.
            _figures_for_unmeasured(printer_name, filename, job_id, fb_url)
        return out

    # Group 64.2 (10): the print reached its last recorded swap, so the partial is
    # computed at least that far (a fetch record queued before the live edge did
    # this, and every other caller, get it here too).
    reached_fraction = _reached_at_least(reached_fraction, swap_log)

    creds = prusalink_api.fetch_printer_credentials(fb_url, printer_name)
    if not creds:
        # No creds right now (FilaBridge blip / printer briefly unreachable) —
        # retryable, so queue a deferred fetch rather than telling Derek to weigh.
        _enqueue_cancel_fetch(printer_name, filename, job_id, reached_fraction,
                              ambiguous=ambiguous, **fetch_kw)
        return {"status": "awaiting_fetch", "reason": "no credentials", "job_id": job_id}

    # Scope B (hotfix 2026-11-11): the recorded swaps are measured in this one
    # download and walk, for the split at them.
    points = _swap_points(swap_log)
    swap_cums = {}
    # Group 65.1 (1b): an end that may have gone further than FCC saw (an ambiguous end,
    # a cancel seen after lost contact, a restart's review) keeps the figures for every
    # whole percent, from this one download (a second takes ~20 minutes on the INDX).
    figs = {} if (ambiguous or lost_contact) else None
    usage_map, terminal = _compute_cancel_usage(
        printer_name, filename, job_id, reached_fraction,
        creds.get('ip_address'), creds.get('api_key'), ambiguous=ambiguous,
        **({"swap_points": points, "cums_out": swap_cums} if points else {}),
        **({"figures_out": figs} if figs is not None else {}))
    kept = _given(lost_contact=lost_contact or None, figures=figs or None)
    if terminal is not None:
        if terminal["status"] == "no_usage":
            if ambiguous and terminal.get("reason") != "nothing_reached":
                # It may have been a completion FCC can't measure (56.3): ask, don't
                # close the job at 0 g. (A true cancel keeps the 0 g entry and the
                # "weigh the spool" line _compute_cancel_usage logged.)
                reason = terminal.get("reason")
                if print_deduct_ledger._is_blank_job(job_id):
                    # No job id to hold a review on (every one would share one key,
                    # and the next id-less end would vanish behind it): say it, as an
                    # id-less completion does.
                    state.add_log_entry(
                        f"❓ {printer_name}: couldn't measure how much '{_esc(filename)}' used "
                        f"({_UNMEASURED_WHY.get(reason, reason)}), and the printer gave no job id "
                        f"to hold a review on — weigh the spool to true it up.", "WARNING", "ffaa00")
                    return terminal
                return _stash_unresolved_review(
                    printer_name, filename, job_id, reached_fraction, usage_map=None,
                    progress_unknown=True, ambiguous=True, reason=reason, **kept, **unmeasured_end,
                    **on_since)
            print_deduct_ledger.record_deduct(printer_name, job_id, filename=filename,
                                              scale=reached_fraction, grams=0)
        elif terminal["status"] == "error":
            # Download failed — almost always the selected-file LOCK (§9.10): the
            # file un-locks once Derek clears the cancel screen (→ IDLE). Queue a
            # deferred fetch; the monitor retries each tick once the printer
            # leaves STOPPED, then computes + pops the 🛑 Review automatically.
            # (For the ambiguous edge the file is already unlocked at IDLE, so
            # this is just a transient-blip safety net — but carry the flag so a
            # retried review stays flagged "couldn't confirm".) A file that
            # downloaded and couldn't be read is counted (Group 64.4).
            _enqueue_cancel_fetch(printer_name, filename, job_id, reached_fraction,
                                  ambiguous=ambiguous, **fetch_kw,
                                  **_given(decode_error=terminal.get("decode_error")))
            return {"status": "awaiting_fetch", "reason": terminal.get("reason"),
                    "job_id": job_id}
        return terminal

    charged, mmu, rows = set(), {}, None
    # No usable print-end read (it failed, found no spool on any head, or the
    # fetch was queued before this release): read the heads now, only to check
    # them against the start snapshot, so a head that changed is held.
    mapping = _usable_heads(end_heads) or _late_heads(printer_name, fb_url, start_spools, swap_log)
    if mapping is None:
        rows = _resolve_usage_to_spools(printer_name, usage_map, fb_url, charged_out=charged, mmu_out=mmu)
        # Group 72: these rows know nothing of a change during the print: one that was answered
        # gave its new spool the whole head's grams.
        mapping = ((_late_heads(printer_name, fb_url, start_spools, swap_log) if rows else None)
                   or _heads_on_record(printer_name, fb_url, start_spools, swap_log))
    if mapping is not None:
        return _stash_cancel_review_from_heads(
            printer_name, filename, job_id, reached_fraction, fb_url, ambiguous, usage_map,
            mapping, start_spools, swap_log, swap_cums=swap_cums,
            # Decision 1: only a print-end read says how much each spool had used then.
            end_at=_end_epoch(end_heads) if mapping[1] not in ("late", "during") else None, **kept,
            **_given(began=end_heads.get("began") if isinstance(end_heads, dict) else None),
            # Group 65 fix review 4 (AY2): a job change's review is said as one, whatever its read.
            **_given(replaced=True if replaced else None))

    # Group 64 full review (SP4): MMU slots sharing one Position, each holding a spool,
    # gave no row; the line says why, and its picker offers each slot's spool.
    mmu_notes = {str(p): _mmu_shared_note(h) for p, h in mmu.items()}
    pct = max(0.0, min(1.0, float(reached_fraction))) * 100
    lead = _ambiguous_lead(printer_name, pct, (end_heads or {}).get("source"), lost_contact,
                           replaced=replaced) if ambiguous else \
           "🛑 Cancelled print on {p} (~{pct:.0f}%)".format(p=printer_name, pct=pct)
    if not rows:
        # The print extruded filament but NO spool is bound to the active
        # toolhead(s) — nothing to deduct from RIGHT NOW. Don't burn a terminal
        # grams=0 ledger entry (that permanently blocks recovery — the 2026-06-13
        # silent-loss bug); stash a RECOVERABLE review carrying the computed
        # usage_map so the confirm path can re-resolve + apply once Derek binds the
        # toolhead.
        return _stash_unresolved_review(printer_name, filename, job_id,
                                        reached_fraction, usage_map=usage_map,
                                        no_spool=True, ambiguous=ambiguous,
                                        **_given(notes=mmu_notes or None, mmu_shared=mmu or None),
                                        **on_since, **kept)
    # No read of the heads at its end: what was weighed while it printed shows without one, as on a
    # finished print's card.
    _mark_weighed_rows(rows, None, None, swap_log=swap_log, began=began, start_spools=start_spools)

    # Re-check after the (slow) gcode download+parse — if the job was processed
    # in the meantime, don't stash a stale pending.
    if print_deduct_ledger.was_deducted(printer_name, job_id):
        return {"status": "skipped", "reason": "already processed", "job_id": job_id}

    # Group 43.4 (was 22.5): every head the print used keeps its grams on the
    # review. A head that resolved to no spool (emptied mid-print, e.g. by a
    # confirmed move off it, Group 39.4) used to be dropped from the rows and the
    # total with no warning at all. It rides along as `unresolved_usage` for the
    # card's picker; confirm reports whatever nobody picks as the job's shortfall.
    unresolved = _uncharged_usage(usage_map, charged)
    total = round(sum(r['grams'] for r in rows) + sum(unresolved.values()), 2)
    record = {
        "printer_name": printer_name,
        "job_id": str(job_id),
        "filename": filename,
        "progress": float(reached_fraction),
        "total_grams": total,
        "spools": rows,
        "ambiguous": bool(ambiguous),
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    uncharged = _note_mmu_lines(record, mmu,
                                _carry_uncharged(record, unresolved, printer_name, fb_url))
    if lost_contact:
        record["lost_contact"] = lost_contact     # Group 65.1 (1)
        lead += _lost_contact_words(lost_contact)
    if figs:
        record["figures"] = figs                  # Group 65.1 (1b)
    record.update(on_since)
    cancel_review_store.add_pending(record)
    state.add_log_entry(
        f"{lead} — review {'computed' if ambiguous else 'partial'} "
        f"deduct: {total:.2f}g across {len(rows)} spool(s) ('{_esc(filename)}'){uncharged}.",
        "WARNING", rows[0]['color'],
        meta={"type": "cancel_deduct_pending",
              "printer_name": printer_name, "job_id": str(job_id)})
    return {"status": "pending", "spools": len(rows), "total_grams": total,
            "job_id": str(job_id)}


def _unmeasured_end(end_heads, lost_contact):
    """{end_at_s[, end_at_source]} for a "couldn't measure" card (Group 65 review, OR1):
    the last time FCC saw the print when it ended unseen ("seen": a weighing FCC made
    after that came after the print's share), else the print-end read's moment, else
    now (the edge itself: FCC saw the printer idle, the print over)."""
    lc = lost_contact if isinstance(lost_contact, dict) else {}
    for key in ("seen_at", "lost_at"):
        try:
            if lc.get(key) is not None:
                out = {"end_at_s": float(lc[key]), "end_at_source": "seen"}
                if lc.get("back_at") is not None:
                    # Group 65 fix review (RC5): a weighing before FCC saw the printer again
                    # can't be placed against the print.
                    out["end_back_at_s"] = float(lc["back_at"])
                return out
        except (TypeError, ValueError):
            continue
    at = _end_epoch(end_heads) if end_heads else None
    return {"end_at_s": at if at is not None else time.time()}


def _figures_for_unmeasured(printer_name, filename, job_id, fb_url):
    """Group 65.1 (1c): one download of an unsampled end's file, for its "couldn't
    measure" card's figures (the end's own thread, off the watcher; the card was stashed
    first, so a restart during the download loses nothing). Added to the card only while
    it is still exactly the card read with no figures (cancel_review_store.replace_if:
    one applied, discarded or changed meanwhile is left alone, and a Discard in that
    window acts on the card it finds; Group 65 review, OR2). A download that fails, or a
    file with no footer, leaves the card as it was ("weigh the spool"). Its line says
    what the card can now work out (Group 65 review, RW5: a percentage only when FCC
    can read the file's moves). Never raises."""
    try:
        if fb_url is None:
            _, fb_url = config_loader.get_api_urls()
        creds = prusalink_api.fetch_printer_credentials(fb_url, printer_name)
        if not creds:
            return
        figs = {}
        _compute_cancel_usage(printer_name, filename, job_id, 1.0, creds.get('ip_address'),
                              creds.get('api_key'), ambiguous=True, figures_out=figs)
        if not figs.get("footer"):
            return
        rec = cancel_review_store.get_pending(printer_name, job_id)
        if rec is None or rec.get("kind") != "progress_unknown" or rec.get("figures"):
            return
        fresh = dict(rec, figures=figs, rev=int(rec.get("rev") or 0) + 1)
        if not cancel_review_store.replace_if(printer_name, job_id, rec, fresh):
            return
        can = ("Charge the whole print, or the percentage it got to, can now be worked out on its card."
               if figs.get("by_pct") else
               "Charge the whole print can now be worked out on its card (FCC can't read this file's moves, "
               "so not a percentage).")
        state.add_log_entry(
            f"📝 {_esc(printer_name)}: read '{_esc(filename)}' for its review: {can}", "INFO", "6cb2eb",
            meta={"type": "cancel_deduct_pending", "printer_name": printer_name, "job_id": str(job_id)})
    except Exception as e:
        try:
            state.logger.warning(f"65.1 (1c): no figures for {printer_name} job {job_id}: {e}")
        except Exception:
            pass


def _stash_cancel_review_from_heads(printer_name, filename, job_id, reached_fraction, fb_url,
                                    ambiguous, usage_map, mapping, start_spools, swap_log,
                                    swap_cums=None, end_at=None, lost_contact=None, figures=None,
                                    replaced=False, began=None):
    """The cancel (or ambiguous) review from a read of the heads: the print-end
    read, or after a failed one the `late` read the start snapshot is checked
    against. Rows are the spools it names; each head FCC can't vouch for is a held
    line offering every spool it had, with a note; a row whose head holds another
    spool now (read once more, right before the stash) says so under it.

    Scope B (hotfix 2026-11-11): a head whose spool was swapped during the print,
    and that FCC recorded, is split at the swaps (`swap_cums`, measured in the
    cancel's own download and walk): one row per spool, pre-filled with its own
    segment's grams, for the person to confirm (Derek's rule D1: a change during
    the print always asks). A swapped head FCC can't split, and one whose spool
    changed with no swap recorded, is a set: every spool it had, each with its own
    grams box and nothing pre-filled (`unresolved_sets`).

    `began` (print_monitor._began_with): what FCC kept of the print's start, so a row whose
    spool was weighed, or changed weight, while it printed says so, on a head that never
    changed too. The card keeps it, for a percentage typed later (_mark_rows_again)."""
    heads, source, read_at = mapping
    words = _heads_words(source)
    # Group 64.1: as the completion's review (a no-op after _compute_cancel_usage's
    # own fold), so a split head's grams are never also an uncharged line.
    usage_map, swap_cums, _ = _fold_sole_tool(printer_name, usage_map, swap_cums)
    held = _held_heads(heads, start_spools, _swaps_that_split(printer_name, usage_map, heads, start_spools,
                                                              swap_log, swap_cums), usage_map)
    split = _split_held_swaps(printer_name, usage_map, heads, held, start_spools, swap_cums,
                              reached_fraction)
    rest = {p: g for p, g in usage_map.items() if _norm_pos(p) not in held}
    charged, unread = set(), set()
    rows = _resolve_usage_to_spools(printer_name, rest, fb_url, charged_out=charged,
                                    heads=heads, unread_out=unread) if rest else []
    split_rows = _accept_splits(printer_name, job_id, split, rows, held, heads)
    if split_rows:
        charged.update(_norm_pos(r.get('position')) for r in split_rows)
        rows = sorted(split_rows + rows, key=lambda r: _pos_order(r.get('position')))
    unresolved = _uncharged_usage(usage_map, charged)
    card_heads = _card_heads(heads, start_spools, swap_log, usage_map)
    notes, phrases = _explain_unresolved(unresolved, heads, held, start_spools, unread, words)
    sets = _held_sets(unresolved, heads, held)
    if not rows:
        # No head left a row (every used head is held, empty, or names a spool FCC
        # can't read): a card to pick on, whose Apply never re-reads the heads.
        return _stash_unresolved_review(printer_name, filename, job_id, reached_fraction,
                                        usage_map=usage_map, no_spool=True, ambiguous=ambiguous,
                                        heads=card_heads, heads_source=source, notes=notes,
                                        phrases=phrases, **_given(heads_read_at=read_at, sets=sets or None,
                                                                  swap_left_at=_swap_left_at(swap_log) or None,
                                                                  end_at_s=end_at, lost_contact=lost_contact,
                                                                  figures=figures,
                                                                  # Group 65 fix review 5 (RZ3).
                                                                  swap_left_unseen=_swap_left_unseen(swap_log) or None,
                                                                  on_since=_on_since(began, swap_log, start_spools)),
                                        **_rework_facts(figures, start_spools, swap_log, printer_name))
    # Re-check after the (slow) gcode download+parse — if the job was processed
    # in the meantime, don't stash a stale pending.
    if print_deduct_ledger.was_deducted(printer_name, job_id):
        return {"status": "skipped", "reason": "already processed", "job_id": job_id}
    # Decision 1 (Group 64): a row whose spool changed weight after the print ended
    # says so loudly, its grams filled in with 0 g when FCC weighed it after the end.
    left_at = _swap_left_at(swap_log)
    _mark_weighed_rows(rows, heads, end_at, left_at, source, _swap_back_spans(swap_log),
                       unseen=_unseen_stretch(lost_contact),
                       # Group 65 fix review 4 (RY2): the share only for the spool FCC saw on the head.
                       seen_share=lambda r: _seen_share_on_head(r, r.get('sid'), reached_fraction,
                                                                _seen_progress(lost_contact), figures,
                                                                start_spools, swap_log),
                       left_unseen=_swap_left_unseen(swap_log), swap_log=swap_log, began=began,
                       start_spools=start_spools)
    total = round(sum(r['grams'] for r in rows) + sum(unresolved.values()), 2)
    record = {
        "printer_name": printer_name,
        "job_id": str(job_id),
        "filename": filename,
        "progress": float(reached_fraction),
        "total_grams": total,
        "spools": rows,
        "ambiguous": bool(ambiguous),
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    # Group 64 full review: what the Apply checks Decision 1 against again.
    if left_at:
        record["swap_left_at"] = left_at
    if _swap_left_unseen(swap_log):
        record["swap_left_unseen"] = _swap_left_unseen(swap_log)     # Group 65 fix review 5 (RZ3)
    if end_at is not None:
        record["end_at_s"] = end_at
    if began:
        record["began"] = began
        record.update(_given(on_since=_on_since(began, swap_log, start_spools)))
    if source not in ("late", "during"):
        # D1: the late read IS a read now (and no read worked for the print's own record);
        # any other is checked once more here.
        row_notes = _row_notes_after_end(printer_name, fb_url, heads, rows, words)
        if row_notes:
            record["row_notes"] = row_notes
    if source == "park_late":
        # Group 65 fix review 6 (WU1): FCC read the heads at the park only on a retry, maybe
        # after a spool was changed at its prompt: each row says its spool may not be the one
        # that printed this (it was pre-picked as read, and said nowhere).
        late_notes = {str(r['sid']): (f"FCC read {r.get('toolhead') or 'its head'} only after the print had "
                                      f"parked a while: if a spool was changed at that prompt before then, "
                                      f"#{r['sid']} isn't the one that printed this. Pick the spool that did.")
                      for r in rows if r.get('sid') is not None}
        if late_notes:
            record["row_notes"] = _merge_notes(record.get("row_notes"), late_notes)
    uncharged = _carry_uncharged(record, unresolved, printer_name, fb_url, heads=card_heads,
                                 source=source, read_at=read_at, notes=notes, phrases=phrases,
                                 sets=sets)
    if lost_contact:
        record["lost_contact"] = lost_contact     # Group 65.1 (1)
    if figures:
        record["figures"] = figures               # Group 65.1 (1b)
        record.update(_rework_facts(figures, start_spools, swap_log, printer_name))
    cancel_review_store.add_pending(record)
    pct = max(0.0, min(1.0, float(reached_fraction))) * 100
    lead = _ambiguous_lead(printer_name, pct, source, lost_contact, replaced=replaced) if ambiguous else \
           "🛑 Cancelled print on {p} (~{pct:.0f}%)".format(p=printer_name, pct=pct)
    lead += _lost_contact_words(lost_contact)
    state.add_log_entry(
        f"{lead} — review {'computed' if ambiguous else 'partial'} "
        f"deduct: {total:.2f}g across {len(rows)} spool(s) ('{_esc(filename)}'){uncharged}.",
        "WARNING", rows[0]['color'],
        meta={"type": "cancel_deduct_pending",
              "printer_name": printer_name, "job_id": str(job_id)})
    return {"status": "pending", "spools": len(rows), "total_grams": total,
            "job_id": str(job_id)}


@app.route('/api/cancel_deduct/pending', methods=['GET'])
def api_cancel_deduct_pending():
    """All pending cancelled-print partial-deduct reviews awaiting confirm/
    dismiss. Drives the preview overlay (§9.7) and survives log scroll-off /
    restart. A card with figures says whether it can be worked out again
    (`rework_refused`: the recompute's refusal in words, or None; Group 65 review,
    PI5), so it offers its controls only when the recompute takes them."""
    out = []
    for rec in cancel_review_store.list_pending():
        if isinstance(rec, dict) and rec.get("figures"):
            rec = dict(rec, rework_refused=_rework_refusal(rec))
        out.append(rec)
    return jsonify({"pending": out})


@app.route('/api/cancel_deduct/candidates', methods=['GET'])
def api_cancel_deduct_candidates():
    """Group 43.3 — the review card's spool picker: each of `printer_name`'s heads
    with the spool on it NOW (`sid` null when empty), plus its display, remaining
    and archived flag. "Any spool" is a #id the card looks up itself."""
    printer = (request.args.get('printer_name') or '').strip()
    if not printer:
        return jsonify({"status": "error", "msg": "missing printer_name"}), 400
    _, fb_url = config_loader.get_api_urls()
    heads = []
    for head in _heads_snapshot(printer, fb_url):
        entry = dict(head)
        spool = spoolman_api.get_spool(head['sid']) if head.get('sid') is not None else None
        if spool:
            disp = spoolman_api.format_spool_display(spool)
            capacity = spoolman_api.effective_initial_weight(spool)
            used = float(spool.get('used_weight', 0) or 0)
            entry.update(display=disp.get('text', f"#{head['sid']}"), color=disp.get('color', '888888'),
                         remaining=None if capacity is None else round(max(0.0, capacity - used), 1),
                         archived=bool(spool.get('archived')))
        heads.append(entry)
    return jsonify({"heads": heads})


def _rows_from_charges(rec, kind, charges):
    """Group 43.3 — turn the review card's explicit picks into review rows, or say
    why not. Returns (rows, None) or (None, reason).

    `no_spool`: [{position, sid, grams}]; `position` must be a tool the print used.
    Otherwise: [{row, sid, grams}]; `row` is the sid of one of the review's rows
    (the spool on that head when the print ended) and `sid` keeps it or redirects
    it to another spool. A kept row carries its 43.6 attempt baseline over, so a
    retry stays idempotent. Every picked spool is re-read and must exist. An
    archived pick is charged like any other (Derek, 2026-10-13, Group 43.2): the
    confirm loop clamps it to what it still has on record and `_deduct_payload`
    keeps it archived and where it is. Two picks of the same spool merge into one
    row.

    A row with a 43.6 attempt baseline (an earlier write that reported failure)
    may have been charged already. It moves to another spool only once a re-read
    shows that write never landed, and it never merges with another pick: the
    retry's landed check covers exactly the grams that attempt wrote.

    A pick by position on a line the card shows as a set of spools
    (`unresolved_sets`; hotfix 2026-11-11, scope B) is keyed per (position,
    spool): the set takes one pick per spool, each its own row, and the same spool
    picked twice for that head is refused. Any other line takes one pick, as
    before."""
    if not isinstance(charges, list) or not charges:
        return None, "no spool was picked"
    usage = {str(k): v for k, v in (rec.get("usage_map") or {}).items()}
    # 43.4 — a partial review's heads that resolved to no spool.
    unresolved = {str(k): v for k, v in (rec.get("unresolved_usage") or {}).items()}
    by_row = {str(r.get("sid")): r for r in (rec.get("spools") or []) if isinstance(r, dict)}
    heads = {str(h.get("position")): h.get("toolhead") for h in (rec.get("heads_at_end") or [])
             if isinstance(h, dict) and h.get("toolhead")}
    sets = rec.get("unresolved_sets") if isinstance(rec.get("unresolved_sets"), dict) else {}
    rows, seen = {}, set()
    for pick in charges:
        if not isinstance(pick, dict):
            return None, "a pick is malformed"
        try:
            sid, grams = int(pick.get("sid")), float(pick.get("grams"))
        except (TypeError, ValueError, OverflowError):
            return None, "a pick names no spool, or no grams"
        if sid <= 0 or not math.isfinite(grams) or grams <= 0:
            return None, "a pick names no spool, or no grams"
        if kind == "no_spool":
            line = str(pick.get("position"))
            if line not in usage:
                return None, f"this print didn't use tool {line}"
            original = {}
            seen_key = ("tool", line, sid) if line in sets else ("tool", line)
        elif pick.get("row") is None and pick.get("position") is not None:
            line = str(pick.get("position"))
            if line not in unresolved:
                return None, f"tool {line} has no uncharged grams on this review"
            original = {}
            seen_key = ("tool", line, sid) if line in sets else ("tool", line)
        else:
            line = str(pick.get("row"))
            if line not in by_row:
                return None, f"spool #{line} isn't a row of this review"
            original = by_row[line]
            seen_key = ("row", line)
        if seen_key in seen:
            if len(seen_key) == 3:
                return None, f"spool #{sid} was picked twice for tool {line}"
            return None, f"{seen_key[0]} {line} was picked twice"
        seen.add(seen_key)
        kept = bool(original) and str(sid) == line
        stamped = bool(original) and original.get("attempt_used_before") is not None
        if stamped and not kept:
            first = _spool_read(int(line))
            try:
                landed_unknown = first is None or abs(
                    float(first.get('used_weight', 0) or 0) - float(original["attempt_used_before"])) > _WRITE_EPS
            except (TypeError, ValueError):
                landed_unknown = True
            if landed_unknown:
                return None, (f"spool #{line} has an earlier write that may already have charged it, so "
                              f"its grams can't move to another spool — Apply that row unchanged (FCC "
                              f"checks whether the write landed), or weigh spool #{line} first")
        spool = _spool_read(sid)
        if spool is None:
            return None, f"spool #{sid} wasn't found in Spoolman"
        if sid in rows:
            if (kept and stamped) or rows[sid].get("attempt_used_before") is not None:
                return None, (f"spool #{sid} has an earlier write that may already have charged it, so "
                              f"another row can't be added to it — Apply it unchanged first")
            rows[sid]["grams"] = round(rows[sid]["grams"] + grams, 2)
            continue
        disp = spoolman_api.format_spool_display(spool)
        capacity = spoolman_api.effective_initial_weight(spool)
        used = float(spool.get('used_weight', 0) or 0)
        before = None if capacity is None else round(max(0.0, capacity - used), 1)
        # 43.5 — the head this print's grams came from, never the picked spool's
        # own location (a shelf or a box).
        if original:
            head = str(original.get("toolhead") or "")
        else:
            head = str(heads.get(line) or f"T{line}")
        row = {"sid": sid,
               "toolhead": head,
               "position": original.get("position") if original else pick.get("position"),
               "grams": round(grams, 2),
               "display": disp.get('text', f"#{sid}"), "color": disp.get('color', '888888'),
               "remaining_before": before,
               "remaining_after": None if before is None else round(max(0.0, before - grams), 1)}
        if kept and stamped:
            for key in ("attempt_used_before", "attempt_used_after", "attempt_was_archived", "attempt_sent_at"):
                if key in original:
                    row[key] = original[key]
        rows[sid] = row
    return list(rows.values()), None


def _set_grams_left(rec, charges):
    """Scope B (hotfix 2026-11-11): for each line of `rec` shown as a set of spools
    (`unresolved_sets`) that the picks name, its grams the picks didn't place. A set
    line nobody picks for stays uncharged as a whole, as any line does."""
    sets = rec.get("unresolved_sets") if isinstance(rec.get("unresolved_sets"), dict) else {}
    un = rec.get("unresolved_usage") if isinstance(rec.get("unresolved_usage"), dict) else {}
    placed = {}
    for c in charges or []:
        if isinstance(c, dict) and c.get("row") is None and c.get("position") is not None:
            line = str(c.get("position"))
            if line in sets:
                try:
                    placed[line] = placed.get(line, 0.0) + float(c.get("grams") or 0)
                except (TypeError, ValueError):
                    continue
    left = 0.0
    for line, g in placed.items():
        try:
            left += max(0.0, float(un.get(line) or 0) - g)
        except (TypeError, ValueError):
            continue
    return round(left, 2)


# ---------------------------------------------------------------------------
# Round 2, R2 (hotfix 2026-11-12, Derek's picture check): the line an Apply logs
# for the grams its review leaves uncharged names each head and the spools FCC
# saw there. Derek: "it's lost, except for probably a note about xx grams not
# being deducted from Spool X or spool Y that were on the same toolhead during
# the print." The card is closed once applied, so this line is what is left.
# ---------------------------------------------------------------------------

def _lines_left_unplaced(rec, kind, charges):
    """What this Apply's picks leave on lines that are no longer on the review once
    it commits, as the ledger counts it: ({line(str): grams not placed},
    {line(str): [the spools picked for it, in order]}, for the lines typed short or over).

    The lines the ledger counts this way: every line of a no_spool card (its whole
    usage is the Apply's ask, so a line's grams no pick placed are its shortfall);
    a set's grams its boxes didn't place, on any card; and, on a review whose ask
    an earlier Apply fixed (`requested_total` on the record: a retry after a failed
    write, a card kept with grams left), every line a pick names. Where the ask is
    fixed (a no_spool card, or such a review) the ledger's shortfall is a total, so
    grams typed beyond one line make up for another's (round 2's review; _count_apply
    has them). A plain line picked on any other card is charged what its pick
    says (the person's nudge, as a row's is), and a line nobody picked stays in
    `unresolved_usage` and is read there. For the log line only: the ledger's
    figures come from _set_grams_left and requested_total."""
    placed, picked = {}, {}
    for c in charges or []:
        if isinstance(c, dict) and c.get("row") is None and c.get("position") is not None:
            try:
                g = float(c.get("grams") or 0)
            except (TypeError, ValueError):
                continue
            line = str(c.get("position"))
            placed[line] = placed.get(line, 0.0) + g
            try:
                sid = int(c.get("sid"))
            except (TypeError, ValueError, OverflowError):
                continue
            if all(str(s) != str(sid) for s in picked.get(line, [])):
                picked.setdefault(line, []).append(sid)
    fixed = kind == "no_spool" or rec.get("requested_total") is not None
    if kind == "no_spool":
        lines = rec.get("usage_map") if isinstance(rec.get("usage_map"), dict) else {}
    else:
        sets = rec.get("unresolved_sets") if isinstance(rec.get("unresolved_sets"), dict) else {}
        un = rec.get("unresolved_usage") if isinstance(rec.get("unresolved_usage"), dict) else {}
        lines = {k: v for k, v in un.items() if str(k) in placed and (fixed or str(k) in sets)}
    under, over = {}, set()
    for line, g in lines.items():
        try:
            d = float(g) - placed.get(str(line), 0.0)
        except (TypeError, ValueError):
            continue
        if d > 0.005:
            under[str(line)] = round(d, 2)
        elif d < -0.005 and fixed:
            over.add(str(line))
    return under, {k: v for k, v in picked.items() if k in under or k in over}


def _row_own(row):
    """The grams of a card's row that the card's ask counts (`own_g`). A row that waits shows in its box (`typed_g`, or a
    held one's `grams`) what was typed last, which counts once its spool is charged."""
    for key in ("own_g", "grams"):
        try:
            return float(row[key])
        except (KeyError, TypeError, ValueError):
            continue
    return 0.0


def _typed_sources(rec, charges, updates):
    """What an Apply types: ([{sid: the spool that takes it (None: the row is left out), row: the card's row (None: a
    line), line, typed, own: its grams in the ask}], for each row in the card's order, then for each line picked;
    {toolhead's line: grams `off`}). A row marked weighed that is left out isn't here (_left_rows).

    A card's first Apply asks for what is typed, and for what the card itself left out of a box, as the scale counted it
    (`prefill`): that is left on purpose, and said. What else is typed below the card's figures for a toolhead (above
    them: less than 0) is its `off`, kept on the card (`typed_off`): a later Apply that types it back asks for it again.
    On a no_spool card, and once the ask is fixed (`requested_total`), a line has the card's grams, no more."""
    kind = rec.get("kind", "partial")
    first = kind != "no_spool" and rec.get("requested_total") is None
    free = _add_grams(rec.get("usage_map" if kind == "no_spool" else "unresolved_usage"))
    sets = rec.get("unresolved_sets") if isinstance(rec.get("unresolved_sets"), dict) else {}
    posts = ([c for c in charges if isinstance(c, dict)] if isinstance(charges, list)
             else [{"row": s, "sid": s, "grams": g} for s, g in (updates or {}).items()])
    out, off, by_row, picks = [], _add_grams(rec.get("typed_off")), {}, []

    def _add(sid, row, line, typed, own, left_out=0.0):
        if first:
            asked = max(typed, min(own, typed + left_out))
            off[line], own = off.get(line, 0.0) + own - asked, asked
        out.append({"sid": sid, "row": row, "line": line, "typed": typed, "own": own})

    for c in posts:
        try:
            sid, typed = int(c.get("sid")), float(c.get("grams"))
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(typed) and typed > 0:
            if kind != "no_spool" and c.get("row") is not None:
                by_row[str(c["row"])] = (sid, typed)
            else:
                picks.append((sid, typed, str(c.get("position"))))
    for row in rec.get("spools") or []:
        if isinstance(row, dict) and row.get("sid") is not None:
            sid, typed = by_row.get(str(row["sid"]), (None, 0.0))
            if sid is not None or not row.get("weighed"):
                own, fill = _row_own(row), row.get("prefill")
                _add(sid, row, str(_norm_pos(row.get("position"))), typed, own, 0.0 if fill is None else own - float(fill))
    for sid, typed, line in picks:
        own = min(typed, free.get(line, 0.0))
        free[line] = free.get(line, 0.0) - own
        _add(sid, None, line, typed, own)
    for line in {line for _sid, _typed, line in picks if first and line not in sets}:
        off[line] += free[line]         # what a set's picks leave of its line is in the ask (_set_grams_left)
    return out, off


def _row_entry(row, grams):
    """{sid, line, toolhead, grams}: grams typed below, or above, a card's row, for the log line (_row_parts)."""
    return {"sid": row.get("sid"), "toolhead": row.get("toolhead"), "grams": round(grams, 2),
            "line": None if row.get("position") is None else str(_norm_pos(row.get("position")))}


def _join_row_grams(*lists):
    """Row entries ({sid, line, toolhead, grams}) joined across `lists`, a spool's
    grams on one line added up, in the order each was first named."""
    out = []
    for lst in lists:
        for e in lst if isinstance(lst, list) else []:
            if not isinstance(e, dict):
                continue
            have = next((o for o in out if str(o.get("sid")) == str(e.get("sid"))
                         and o.get("line") == e.get("line")), None)
            try:
                g = float(e.get("grams") or 0)
            except (TypeError, ValueError):
                continue
            if have is None:
                out.append(dict(e, grams=round(g, 2)))
            else:
                have["grams"] = round(float(have["grams"]) + g, 2)
    return out


def _add_grams(*maps):
    """{line(str): grams} summed across `maps` (each a dict, or None)."""
    out = {}
    for m in maps:
        for k, v in (m if isinstance(m, dict) else {}).items():
            try:
                out[str(k)] = round(out.get(str(k), 0.0) + float(v), 2)
            except (TypeError, ValueError):
                continue
    return out


def _merge_picked(*maps):
    """{line(str): [spools]} joined across `maps` (each a dict, or None): each spool
    once per line, in the order it was first picked."""
    out = {}
    for m in maps:
        for k, sids in (m if isinstance(m, dict) else {}).items():
            have = out.setdefault(str(k), [])
            for s in sids if isinstance(sids, list) else []:
                if s is not None and all(str(x) != str(s) for x in have):
                    have.append(s)
    return {k: v for k, v in out.items() if v}


def _uncharged_lines(rec):
    """({line: grams no spool took}, {line: grams typed beyond it}) as the log line
    reads the record: what the Apply(s) left unplaced and the heads nobody picked,
    netted per line against what was typed beyond it (round 2's review)."""
    under = _add_grams(rec.get("unplaced"), rec.get("unresolved_usage"))
    over = _add_grams(rec.get("overplaced"))
    for line in set(under) | set(over):
        d = round(under.pop(line, 0.0) - over.pop(line, 0.0), 2)
        if d > 0:
            under[line] = d
        elif d < 0:
            over[line] = -d
    return under, over


def _line_spool_ids(rec, line):
    """The spools FCC's own record names on a review line's head, in the order it
    saw them: a set's spools; else the start snapshot's and each recorded swap's
    (the card's `when` offers), then the ones the read at the end found there.
    From the record alone: no Spoolman read."""
    out = []

    def _add(sid):
        if sid is not None and all(str(s) != str(sid) for s in out):
            out.append(sid)
    sets = rec.get("unresolved_sets") if isinstance(rec.get("unresolved_sets"), dict) else {}
    entries = sets.get(str(line))
    for e in entries if isinstance(entries, list) else []:
        if isinstance(e, dict):
            _add(e.get("sid"))
    if out:
        return out
    pos = _norm_pos(line)
    heads = [h for h in rec.get("heads_at_end") or []
             if isinstance(h, dict) and _norm_pos(h.get("position")) == pos]
    for when in ("start", "during"):
        for h in heads:
            if h.get("when") == when:
                _add(h.get("sid"))
    for h in heads:
        if not h.get("when"):
            for s in _head_sids(h):
                _add(s)
    return out


def _line_toolhead(rec, line):
    """A review line's toolhead, "RCOI-5", or None where the card has no name for it."""
    pos = _norm_pos(line)
    heads = [h for h in rec.get("heads_at_end") or []
             if isinstance(h, dict) and _norm_pos(h.get("position")) == pos and h.get("toolhead")]
    head = next((h for h in heads if not h.get("when")), None) or (heads[0] if heads else None)
    return (head or {}).get("toolhead") or ((rec.get("shortfall_causes") or {}).get(str(line)) or {}).get("toolhead")


def _line_where(rec, line):
    """A review line's head as the card names it: "T4 · RCOI-5", or "T4"."""
    th = _line_toolhead(rec, line)
    return f"T{line} · {th}" if th else f"T{line}"


def _spool_list_words(sids):
    """#42; #42 and #229; #42, #229 and #300, escaped for an Activity Log line (_named names
    them)."""
    return _and_list(f"#{_esc(s)}" for s in sids)


def _uncharged_parts(rec):
    """([part words], [spools named], grams listed) for the lines an Apply leaves
    uncharged, in head order: "84.28 g on T4 · RCOI-5, which had #42 and #229";
    a line the person picked a spool for that FCC's record doesn't name there says
    that spool first (round 2's review): "34.28 g on T4 · RCOI-5, picked #300 (FCC
    saw #42 there)"."""
    lines, _over = _uncharged_lines(rec)
    picks = rec.get("unplaced_picked") if isinstance(rec.get("unplaced_picked"), dict) else {}
    parts, named, listed = [], [], 0.0
    for line in sorted(lines, key=_pos_order):
        g = lines[line]
        if g <= 0.05:
            continue
        saw = _line_spool_ids(rec, line)
        picked = [s for s in picks.get(line) or [] if s is not None]
        where = _esc(_line_where(rec, line))
        if any(all(str(s) != str(x) for x in saw) for s in picked):
            seen = f"FCC saw {_spool_list_words(saw)} there" if saw else "FCC saw no spool there"
            parts.append(f"{_g_words(g)} g on {where}, picked {_spool_list_words(picked)} ({seen})")
            sids = picked + [s for s in saw if all(str(s) != str(p) for p in picked)]
        elif saw:
            parts.append(f"{_g_words(g)} g on {where}, which had {_spool_list_words(saw)}")
            sids = saw
        else:
            parts.append(f"{_g_words(g)} g on {where}, where FCC saw no spool")
            sids = []
        named.extend(str(s) for s in sids if str(s) not in named)
        listed += g
    return parts, named, round(listed, 2)


def _row_where(rec, entry):
    """Where a row entry's head is, as the line names a head: "T6 · RCOI-7"."""
    if entry.get("line") is not None:
        return _esc(_line_where(rec, entry["line"]))
    return _esc(entry.get("toolhead") or "its head")


def _row_parts(rec):
    """Group 64.2 (5): ([short words], [over words], [spools named], grams short,
    grams over) for the card rows an Apply with a fixed ask charged less or more
    than the card showed (`rows_short` / `rows_over`, _count_apply): "25.32 g
    more on T6 · RCOI-7 left off #243's row", "24.68 g more than the card showed
    were typed for #243's row on T6 · RCOI-7"."""
    shorts, overs, named = [], [], []
    short_g = over_g = 0.0
    for key, words, out in (("rows_short", "{g} g more on {where} left off #{sid}'s row", shorts),
                            ("rows_over", "{g} g more than the card showed were typed for #{sid}'s row "
                                          "on {where}", overs)):
        for e in rec.get(key) if isinstance(rec.get(key), list) else []:
            try:
                g = float(e.get("grams") or 0)
            except (TypeError, ValueError, AttributeError):
                continue
            if g <= 0.05:
                continue
            out.append(words.format(g=_g_words(g), where=_row_where(rec, e), sid=_esc(e.get("sid"))))
            if str(e.get("sid")) not in named:
                named.append(str(e.get("sid")))
            if key == "rows_short":
                short_g += g
            else:
                over_g += g
    return shorts, overs, named, round(short_g, 2), round(over_g, 2)


def _overplaced_parts(rec):
    """([part words], [spools named], grams) for the lines whose picks were typed
    beyond what FCC worked out where the ledger's ask is a total (a no_spool card,
    or a review whose ask an earlier Apply fixed), which make up for grams other
    lines left (round 2's review): "5.72 g more than FCC worked out were typed for
    T4 · RCOI-5 (#300)"."""
    _under, lines = _uncharged_lines(rec)
    picks = rec.get("unplaced_picked") if isinstance(rec.get("unplaced_picked"), dict) else {}
    parts, named, total = [], [], 0.0
    for line in sorted(lines, key=_pos_order):
        g = lines[line]
        if g <= 0.05:
            continue
        picked = [s for s in picks.get(line) or [] if s is not None]
        who = f" ({_spool_list_words(picked)})" if picked else ""
        where = _esc(_line_where(rec, line))
        parts.append(f"{_g_words(g)} g more than FCC worked out were typed for {where}{who}" if not parts
                     else f"{_g_words(g)} g more for {where}{who}")
        named.extend(str(s) for s in picked if str(s) not in named)
        total += g
    return parts, named, round(total, 2)


def _say_uncharged(printer, rec, shortfall, residue_card=None, clamped=0.0):
    """The Apply's one WARNING line for the grams its review leaves uncharged once
    it commits (after the ledger write). Per head, the grams left on it and every
    spool FCC's record names there; grams a picked spool couldn't take are logged
    on their own line per spool, so they are counted here but not named again,
    and grams that went on a card of their own (`residue_card`) are that card's
    line's. With no head to name, the line reads as before. Never raises: the
    spools are already charged.

    The line agrees with the ledger (round 2's review): it leads with the
    shortfall the ledger records, less what a card of its own holds, never more,
    and says nothing when that is 0. Grams typed beyond one line that make up for
    another's are said ("but ... were typed for ..."). "Said above" counts only
    the grams a picked spool couldn't take, as the Apply loop logged them
    (`clamped`, with an earlier Apply's on a retry); anything else no spool took is
    said without a reason ("more that went to no spool"). Group 64.2 (5): grams a
    card row was charged less or more than the card showed, on an Apply whose ask
    was fixed (a retry, a kept card), are named with the row's spool and head
    (`_row_parts`); "no spool" is left only for grams nothing on record explains."""
    file = _esc(rec.get('filename'))
    try:
        on_card = float(residue_card.get("total_grams") or 0) if residue_card else 0.0
        total = round(float(shortfall or 0) - on_card, 2)
    except (TypeError, ValueError, AttributeError):
        return
    if total <= 0.05:
        return
    plain = (f"⚠️ {_esc(printer)}: {total:.2f}g of '{file}' wasn't charged to any spool — "
             f"weigh the spools to true up.")
    try:
        parts, named, listed = _uncharged_parts(rec)
        overs, over_named, over_g = _overplaced_parts(rec)
        row_short, row_over, row_named, row_short_g, row_over_g = _row_parts(rec)
        said = round(max(0.0, float(clamped or 0) - on_card), 2)
    except Exception as e:
        state.logger.debug(f"uncharged heads unnamed for {printer}: {e}")
        parts, row_short = [], []
    if not parts:       # the first row left off leads the line then
        parts, row_short = [w.replace(" g more on ", " g on ", 1) for w in row_short[:1]], row_short[1:]
    if not parts:
        state.add_log_entry(plain, "WARNING", "ffaa00")
        return
    clauses = []
    if said > 0.05:
        clauses.append(f"and {_g_words(said)} g the picked spools couldn't take (said above)")
    clauses.extend(f"and {w}" for w in row_short)
    overs = overs + row_over
    rest = round(total - listed - (said if said > 0.05 else 0.0) - row_short_g + over_g + row_over_g, 2)
    if rest > 0.05:
        clauses.append(f"and {_g_words(rest)} g more that went to no spool")
    elif rest < -0.05:
        overs = overs + [f"{_g_words(-rest)} g more than the card asked were typed for other spools"]
    if overs:
        clauses.append("but " + ", and ".join(overs))
    named.extend(s for s in over_named + row_named if s not in named)
    who = "the spools" if not named else ("it" if len(named) == 1 and not clauses else "them")
    state.add_log_entry(
        f"⚠️ {_esc(printer)}: {total:.2f}g of '{file}' wasn't charged to any spool: "
        f"{_named('; '.join(parts + clauses), rec.get('spool_names'))} — weigh {who} to true up.",
        "WARNING", "ffaa00")


def _cents(grams):
    """Grams as whole cents, rounded as the page's Math.round rounds them; None for a
    figure no card holds (not a number, not finite, or past a billion grams), never a
    raise: the Apply has already taken its card off the store (Group 64 fix review,
    FS1: 1e307 overflowed, NaN raised, and the card was lost with a 500)."""
    try:
        g = float(grams)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(g) or abs(g) > 1e9:
        return None
    return int(math.floor(g * 100 + 0.5))


def _set_check_refusal(rec, kind, charges, data):
    """Group 64.2 (2): the server's own check of a card's sets (a head held as a set
    of the spools it had, `unresolved_sets`), which only the page made before: a
    card from another tab, or from a page loaded before the check, posted a set's
    grams placed short or over with no question asked. A set line whose picks don't
    add up to its grams (to 0.05 g) goes ahead only when the post says the person
    saw the question (`set_ack`: {line: grams placed}, today's page's second press);
    a post with no `set_ack` key at all is a page from before it, told to reload.
    Plain rows keep taking an over-allocation, as before. Returns (msg, stale_page)
    or None."""
    sets = rec.get("unresolved_sets") or {}
    if not isinstance(sets, dict) or not sets:
        return None
    lines = (rec.get("usage_map") if kind == "no_spool" else rec.get("unresolved_usage")) or {}
    acks = data.get("set_ack")
    heads = {str(_norm_pos(h.get('position'))): h.get('toolhead')
             for h in rec.get("heads_at_end") or [] if isinstance(h, dict) and h.get('toolhead')}
    changed = []
    for line in sets:
        try:
            total = float(lines.get(str(line)) or 0)
        except (TypeError, ValueError):
            continue
        placed = 0.0
        for c in charges or []:
            if isinstance(c, dict) and c.get("row") is None and str(c.get("position")) == str(line):
                try:
                    placed += float(c.get("grams") or 0)
                except (TypeError, ValueError, OverflowError):
                    pass
        # Group 64 review (Y1): whole cents, as the page rounds the card's figure and
        # its boxes (Math.round): 9.95 against 10 was 0.0500000000000007 here, and a
        # set the page passed was refused as a page out of date.
        placed_c, total_c = _cents(placed), _cents(total)
        if placed_c is None:
            return (f"The grams typed for {heads.get(str(line)) or f'T{line}'} aren't a figure FCC can "
                    f"use: check them and Apply again.", False)
        if total_c is not None and abs(placed_c - total_c) <= 5:
            continue
        if not isinstance(acks, dict):
            return ("This page is out of date, so it can't check the grams of a head with several "
                    "spools: reload it (Ctrl+F5), then Apply again.", True)
        seen_c = _cents(acks.get(str(line)))
        if seen_c is None or abs(seen_c - placed_c) > 5:
            changed.append(heads.get(str(line)) or f"T{line}")
    if changed:
        return (f"The grams typed for {_and_list(changed)} changed since FCC asked about them: "
                f"check them and Apply again.", False)
    return None


def _carried_rest(rec):
    """What earlier Applies of a card that waits left, as their spools couldn't take it: ({toolhead's line: grams},
    {line: [(spool, toolhead)]})."""
    was = rec.get("left_by_head") or {}
    return ({line: float(w.get("grams") or 0) for line, w in was.items()},
            {line: [tuple(s) for s in w.get("spools") or []] for line, w in was.items()})


def _count_apply(rec, sources, off, took, tried, leave, ask):
    """What an Apply made of the grams its card holds, counted once its spools were written to: `took` {sid: grams
    charged}, `tried` {sid: grams of a write that failed}; any other spool of `sources` waits (`sources`, `off`:
    _typed_sources). `rec`: the card with this Apply's picks as its rows. `leave`: its rows marked weighed that this
    Apply leaves at 0 g.

    Every gram of the ask is in one place: charged; on a row that waits; on a line nobody picked (`lines`); one its spool
    couldn't take (`rest`, by toolhead, with its `spools`); left off a line (`unplaced`); or left off its row, on purpose
    (`left`: the scale has it) or not (`short`). A spool is charged a row's own grams first. Those typed above them are
    what was left off this toolhead's rows and lines before, then what its spools couldn't take or nobody picked, then
    what another toolhead's spools couldn't (an uncharged-grams card has that on its lines, not in `rest`), as far as each
    goes; what the card had none of is `over`, or asked about too where the spool couldn't take it, as on a first Apply.
    The last three count once a spool is charged: typed for one that waits, they went to nobody."""
    rest, spools = _carried_rest(rec)
    lines, unplaced = _add_grams(rec.get("unresolved_usage")), _add_grams(rec.get("unplaced"))
    rows = {r.get("sid"): r for r in rec.get("spools") or [] if isinstance(r, dict)}
    short, off = _join_row_grams(rec.get("rows_short")), dict(off)
    left, over, waits, doubts, above, lacks, by_spool = [], [], {}, {}, [], {}, {}

    def _take(grams, froms):
        """Takes `grams` from `froms` [({line: grams}, line)], as far as they go: what is left."""
        nonlocal ask
        for f, of in froms:
            g = min(grams, f.get(of, 0.0))
            if g > 0:
                f[of], grams = f[of] - g, grams - g
                ask += g if f is off else 0.0
        return grams

    def _left_off(line):
        return [(unplaced, line), *((e, "grams") for e in short if e.get("line") == line), (off, line)]

    def _not_taken(line):
        return [(rest, line), (lines, line), *((rest, other) for other in rest if other != line)]

    def _lack(mine, grams, part):
        """`grams` that a spool couldn't take now, on the toolheads they were typed for (`part`: a source's share of
        them): it took the first one's first."""
        lacking = 0.0
        for s in reversed(mine):
            g = grams - lacking if s is mine[0] else min(grams - lacking, part(s))
            line, row = s["line"], rows.get(s["sid"]) or {}
            if g <= 0.05 or line == "None":
                continue
            lacking += g
            lacks[line] = lacks.get(line, 0.0) + g
            if all(sid != s["sid"] for sid, _ in spools.setdefault(line, [])):
                spools[line].append((s["sid"], row.get("toolhead") if str(_norm_pos(row.get("position"))) == line
                                     else _line_toolhead(rec, line) or f"T{line}"))
        return lacking

    for s in sources:
        by_spool.setdefault(s["sid"], []).append(s)
    for sid, mine in by_spool.items():
        # An earlier write that landed after all took what it was for, whatever is typed now.
        mine[0]["typed"] += max(0.0, took.get(sid, 0.0) - sum(s["typed"] for s in mine))
    # What is typed lower first: another row of that toolhead can have it.
    for s in sorted(sources, key=lambda s: s["typed"] > s["own"]):
        sid, line, row, more = s["sid"], s["line"], s["row"] or {}, s["typed"] - s["own"]
        mark, s["up"] = row.get("taken_off") or row.get("weighed"), 0.0
        if more > 0:
            s["up"] = _take(more, _left_off(line))
            s["own"] = s["typed"] - s["up"]
            continue
        back = min(-more, max(0.0, -off.get(line, 0.0)))
        if back > 0:
            off[line], ask, s["own"] = off[line] + back, ask - back, s["own"] - back
        low = s["own"] - s["typed"]
        if low > 0.005 and (sid is None or sid in took or mark and row.get("sid") != sid):
            s["own"] = s["typed"]
            if mark:
                left.append(_left_entry(row, low, mark))
            else:
                short.append(_row_entry(row, low))
        elif low > 0.005:
            doubts[sid] = mark or doubts.get(sid)
    for sid, mine in by_spool.items():
        own, high, done, lack = sum(s["own"] for s in mine), sum(s["up"] for s in mine), took.get(sid, tried.get(sid)), 0.0
        if done is not None:
            within = sum(s["typed"] for s in mine) - high
            lack = _lack(mine, within - done, lambda s: s["typed"] - s["up"])
            above.append((sid, mine, high, min(high, max(0.0, done - within))))
        if sid is not None and sid not in took:
            doubt = doubts.get(sid)
            waits[sid] = {"own_g": round(max(0.0, own - lack), 2),
                          **({"taken_off": {k: bool(doubt.get(k)) for k in _MARK_KINDS}} if doubt else {})}
    for sid, mine, high, taken in above:
        has = sum({(id(f), of): f.get(of, 0.0) for s in mine for f, of in _not_taken(s["line"])}.values())
        for s in mine if sid in took else ():
            g = min(s["up"], taken)
            taken, has, high = taken - g, has - g, high - g
            g = _take(g, _not_taken(s["line"]))
            if g > 0.005:
                over.append(dict(s, grams=round(g, 2)))
        ask += _lack(mine, high - taken - max(0.0, has - taken), lambda s: s["up"])
    # Such a row's own first: what was typed off it at the first Apply, not what was left off another spool since.
    left = _left_rows(leave, lambda g, line: _take(g, [(off, line), *_left_off(line), *_not_taken(line)])) + left
    rest = {line: g for line, g in _add_grams(rest, lacks).items() if g > 0.05}
    return {"ask": round(ask, 2), "rest": rest, "spools": {line: spools.get(line) or [] for line in rest},
            "lines": {line: round(g, 2) for line, g in lines.items() if g > 0.05},
            "unplaced": {line: round(g, 2) for line, g in unplaced.items() if g > 0.005},
            "off": {line: round(g, 2) for line, g in off.items() if abs(g) > 0.005},
            "short": [e for e in _join_row_grams(short) if e["grams"] > 0.005], "over": over, "left": left, "waits": waits}


def _drained_now(drained):
    """The spools that couldn't take a line's grams ({line: [(spool, toolhead)]}; every one: round 2, R3) as a deduct's
    details, with what their records have left now. One whose write failed, or that was weighed since, has filament,
    and the card said that its record hit 0 g."""
    out = []
    for line, spools in drained.items():
        for sid, toolhead in spools:
            spool = _spool_read(sid) or {}
            capacity = spoolman_api.effective_initial_weight(spool)
            out.append({"sid": sid, "position": line, "toolhead": toolhead, "grams": 0.0, "remaining": (
                None if capacity is None else round(max(0.0, capacity - float(spool.get("used_weight") or 0)), 1))})
    return out


def _open_rest_card(printer, job_id, rec, left, drained):
    """43.2: what the spools picked on a review couldn't take (`left`, `drained`: _carried_rest's), on an
    uncharged-grams card of its own once that review is settled, so it can be picked again. Stashed before the
    ledger write, like the deducts. The card; None for less than such a card's least, or when FCC couldn't
    write it, which is said."""
    if not left or sum(left.values()) < max(0.05, _shortfall_review_min_g()):
        return None
    try:
        return _stash_shortfall_review(
            printer, job_id, filename=rec.get('filename'), scale=rec.get('progress'),
            uncharged=left, details=_drained_now(drained), heads=rec.get("heads_at_end") or [], picked=True,
            **_given(heads_source=rec.get("heads_source"),
                     heads_read_at=rec.get("heads_read_at"),
                     # Group 65 fix review 4 (RY1): the card's lost contact, kept,
                     # and (fix review 5, RZ1) what FCC saw each head print by then.
                     lost_contact=rec.get("lost_contact") or None,
                     seen_by_head=rec.get("seen_by_head") or None,
                     on_since=rec.get("on_since") or None))
    except Exception as e:
        state.add_log_entry(
            f"❌ {printer}: couldn't open a review card for the grams the picked spools "
            f"couldn't take ({_esc(e)}) — weigh the spools to true up.", "ERROR", "ff4444")
        return None


def _say_rest_card(printer, rec, card):
    """The Activity Log line of _open_rest_card's card."""
    state.add_log_entry(
        f"⚠️ {printer}: {card['total_grams']:.2f}g of '{_esc(rec.get('filename'))}' couldn't "
        f"be charged to the spool(s) picked "
        f"({_named(_shortfall_reasons(card), card.get('spool_names'))}) — pick another "
        f"in 🛑 Review, or Discard.", "WARNING", "ffaa00",
        meta={"type": "cancel_deduct_pending", "printer_name": printer, "job_id": card["job_id"]})


def _note_drained(card, drained):
    """Group 43.2 — a spool an Apply just emptied is no longer the pick for its
    line: the line's cause becomes "its record hit 0 g" (archived, so the card
    doesn't pre-pick it again) and its head entry reads archived. Round 2 (R3): a
    line where several spools were emptied (a head split at its swaps) names them
    all (`sids`)."""
    causes, gone = dict(card.get("shortfall_causes") or {}), set()
    for line in drained:
        spools = _drained_now({line: drained[line]})
        empty = [d for d in spools if d["remaining"] is not None and d["remaining"] <= 0]
        gone.update(d["sid"] for d in empty)
        named = empty or spools
        toolhead = next((d["toolhead"] for d in reversed(named) if d["toolhead"]), None)
        causes[line] = {"why": "ran_out" if empty else "too_little", "sid": named[-1]["sid"], "archived": bool(empty),
                        "toolhead": toolhead or (causes.get(line) or {}).get("toolhead")}
        if len(named) > 1:
            causes[line]["sids"] = [d["sid"] for d in named]
    card["shortfall_causes"] = causes
    card["heads_at_end"] = [dict(h, archived=True) if h.get("sid") in gone else h
                            for h in card.get("heads_at_end") or []]



# ---------------------------------------------------------------------------
# Group 65.1 (1b) (Derek, 2026-11-09: "the 30% last seen is the real issue, we should
# have a charge the whole print, or a way to change the percentage (in case the user
# actually did see the percentage before interruption (either power, or
# reset/otherwise))"): a card with figures is worked out again at another basis.
# ---------------------------------------------------------------------------

def _grams_at_basis(figures, percent=None):
    """{position: grams} from a card's figures: the footer for the whole print, else
    each head's figure at `percent` (0..100), a decimal read between its two
    whole-percent neighbours."""
    if percent is None:
        return {str(k): round(float(v or 0.0), 4) for k, v in (figures.get("footer") or {}).items()}
    lo = int(percent // 1)
    frac = float(percent) - lo
    out = {}
    for k, vals in (figures.get("by_pct") or {}).items():
        vals = list(vals or [])
        if len(vals) != 101:
            continue
        a = float(vals[min(lo, 100)] or 0.0)
        b = float(vals[min(lo + 1, 100)] or 0.0)
        out[str(k)] = round(a + (b - a) * frac, 4)
    return out


class _RescaleRefused(Exception):
    """A basis the card can't take, in words for the person."""


def _set_row_grams(row, grams):
    """A row's grams at a new basis: what it leaves after, and its box's figure when
    that showed the old grams (a hold FCC can't place); a 0 g a weighing filled in
    stays (Decision 1)."""
    old = float(row.get("grams") or 0.0)
    row["grams"] = round(grams, 2)
    before = row.get("remaining_before")
    if isinstance(before, (int, float)):
        row["remaining_after"] = round(max(0.0, float(before) - row["grams"]), 1)
    if isinstance(row.get("prefill"), (int, float)) and abs(float(row["prefill"]) - old) < 0.005:
        row["prefill"] = row["grams"]


def _new_row_for(sid, pos, toolhead, grams):
    """A row for the spool the print-end read found on a head that used nothing at the
    old basis, as the split's rows are made (_split_to_review_rows); None when the
    spool can't be read (the head then gets a line to pick on)."""
    spool = _spool_read(sid)
    if not spool:
        return None
    used = float(spool.get('used_weight', 0) or 0)
    capacity = spoolman_api.effective_initial_weight(spool)
    before = None if capacity is None else max(0.0, capacity - used)
    disp = spoolman_api.format_spool_display(spool)
    return {"sid": sid, "toolhead": toolhead or "", "position": _norm_pos(pos), "grams": round(grams, 2),
            "current_used": round(used, 2), "initial_weight": None if capacity is None else round(capacity, 2),
            "remaining_before": None if before is None else round(before, 1),
            "remaining_after": None if before is None else round(max(0.0, before - grams), 1),
            "display": disp.get('text', "#%s" % sid), "color": disp.get('color', '888888'),
            "ambiguous": False, "at_new_basis": True}


def _final_stretch(segs, end_point):
    """A split head's last stretch, (row, segment), or None when its shares don't name
    one (Group 65 review, CM1): the stretch ending at the card's own end (`to` None for
    a completion's split, else the cut at the card's progress, the `end` the builder's
    _split_held_swaps gave a cancel's or an ambiguous end's split) that starts last; of
    two that start at one cut, the later in the split's own count (`n`)."""
    def _ends_here(seg):
        to = seg.get("to")
        if to is None:
            return True
        try:
            return end_point is not None and abs(float(to) - end_point) < 1e-6
        except (TypeError, ValueError):
            return False

    def _start(item):
        start, n = item[1].get("from"), item[1].get("n")
        try:
            return -1.0 if start is None else float(start), n if isinstance(n, int) else -1
        except (TypeError, ValueError):
            return -2.0, -1
    ends = sorted((item for item in segs if _ends_here(item[1])), key=_start)
    if not ends or (len(ends) > 1 and _start(ends[-1]) == _start(ends[-2])):
        return None
    return ends[-1]


def _seg_path_g(seg, rec):
    """The run-out remnant a split's stretch carries on top of its walked grams
    (_compute_swap_split adds the printer's setting to a stretch a run-out swap
    ended), left out of the walk's grams before a head's last stretch (Group 65
    review, CM1: counted, the last spool lost it, and a basis just past the swap was
    refused). The setting the card was built with (`path_g`), never the setting now
    (Group 65 fix review, RC2: changed meanwhile, the difference went on the last
    spool); a card from before kept none, and takes the setting now."""
    if not seg.get("runout"):
        return 0.0
    try:
        return float(rec["path_g"]) if rec.get("path_g") is not None else _path_filament_g(rec.get("printer_name"))
    except (TypeError, ValueError):
        return _path_filament_g(rec.get("printer_name"))


def _rework_facts(figures, start_spools, swap_log, printer_name=None):
    """What a card with figures keeps so its rescale can judge a head it hadn't judged
    by the builder's own rule (Group 65 review, RW4 / CM2): the start snapshot and the
    swap log as the builder had them, and the printer's run-out remnant setting then
    (`path_g`: what the builder added to a run-out stretch; Group 65 fix review, RC2).
    No snapshot, or an empty one (a Spoolman blip at the print's start), keeps none
    (Group 65 fix review, AD2: stored as {}, it judged every head unchanged, and a spool
    loaded for the next job was pre-filled again). {} for a card with no figures."""
    if not figures:
        return {}
    out = {"swap_log": [e for e in swap_log if isinstance(e, dict)] if isinstance(swap_log, list) else []}
    if isinstance(start_spools, dict) and any(v is not None for v in start_spools.values()):
        out["start_spools"] = {str(k): v for k, v in start_spools.items()}
    if printer_name is not None:
        out["path_g"] = _path_filament_g(printer_name)
    return out


_SPLIT_THE = re.compile(r"split the [0-9]+(?:\.[0-9]+)? g")


def _reword_line_note(rec, key, old, new):
    """A held line's note names its grams ("split the 37.93 g between them"): at a new
    basis it names the new ones (Group 65 review, CM3)."""
    notes = rec.get("unresolved_notes")
    if not isinstance(notes, dict) or abs(float(old) - float(new)) < 0.005:
        return
    note = notes.get(str(key))
    if isinstance(note, str):
        notes[str(key)] = _SPLIT_THE.sub(f"split the {_g_words(new)} g", note, count=1)


def _added_line_notes(added, lines, heads, held, start_spools, unread, words, no_spool, facts):
    """{line: note} for the lines a rescale gave the heads newly used at its basis
    (Group 65 review, RW4 / CM2): the builder's own (_explain_unresolved) for a head it
    holds (its spool changed, was swapped, or it holds two), an empty head, or a spool
    FCC couldn't read; on a no-spool card, a head's one spool named; on a card that
    kept no start snapshot, that FCC can't vouch for a spool there."""
    notes = {}
    by_pos = {_norm_pos(h.get("position")): h for h in heads}
    for line in added:
        pos = _norm_pos(line)
        head = by_pos.get(pos)
        th = (head or {}).get("toolhead") or f"T{line}"
        sids = _head_sids(head)
        if not facts:
            if heads:
                notes[line] = ((f"#{sids[0]} was on {th} {words['end']}, but " if len(sids) == 1 else "")
                               + f"FCC has no record of the spool {th} had when the print started, so it can't "
                                 f"vouch for one there: pick the spool it used.")
            continue
        if pos not in held and pos not in unread and len(sids) == 1 and no_spool:
            notes[line] = f"#{sids[0]} was on {th} {words['end']}: pick it if that's the spool it used."
            continue
        got, _phrases = _explain_unresolved({line: lines[line]}, heads, held, start_spools, unread, words)
        if got.get(line):
            notes[line] = got[line]
    return notes


def _note_added_lines(rec, added, lines, heads, held, start_spools, swap_log, unread, words, no_spool, facts):
    """Notes, sets and offers for the lines a rescale gave the heads newly used at its
    basis (Group 65 review, RW4 / CM2), as the builder makes them for its own lines:
    a held head is a set of every spool it had, and the start snapshot's and the swaps'
    spools are offered in its picker."""
    notes = _added_line_notes(added, lines, heads, held, start_spools, unread, words, no_spool, facts)
    if notes:
        rec["unresolved_notes"] = dict(rec.get("unresolved_notes") or {}, **{str(k): v for k, v in notes.items()})
    if not facts:
        return
    new_lines = {str(p): lines[p] for p in added}
    sets = _held_sets(new_lines, heads, held)
    if sets:
        rec["unresolved_sets"] = dict(rec.get("unresolved_sets") or {}, **sets)
    have = set()
    for h in rec.get("heads_at_end") or []:
        if isinstance(h, dict):
            for s in ([h.get("sid")] if "when" in h else _head_sids(h)):
                have.add((str(_norm_pos(h.get("position"))), str(s)))
    offers = [h for h in _card_heads(heads, start_spools, swap_log, new_lines)
              if "when" in h and (str(_norm_pos(h.get("position"))), str(h.get("sid"))) not in have]
    if offers:
        rec["heads_at_end"] = list(rec.get("heads_at_end") or []) + offers


def _mark_rows_again(rec, rows, heads, swap_log, point=None):
    """Every row's Decision 1 mark worked out again, as the builder works it out, at the
    row's new grams (Group 65 review, CM3 / OR7): its words name them, its box follows
    them, and a row the rescale added says a weighing before Confirm. A back mark (a
    spool weighed while off its head between two swaps) on a card that kept no swap log
    can't be worked out again, and is kept as it was. A list Spoolman doesn't answer
    leaves a row unmarked; its Apply still holds it (_held_at_apply). `point`: where the
    card now ends (0..1), for the share of a row FCC saw printed before it lost sight of
    the print (Group 65 fix review 3, RX4)."""
    has_log = isinstance(rec.get("swap_log"), list)
    redo = []
    for r in rows:
        mark = r.get("weighed")
        if isinstance(mark, dict) and mark.get("back") and not has_log:
            continue
        r.pop("weighed", None)
        r.pop("prefill", None)
        redo.append(r)
    if redo:
        seen = _seen_progress(rec.get("lost_contact"))
        figures = rec.get("figures")
        _mark_weighed_rows(redo, heads, _card_end_at(rec), rec.get("swap_left_at"), rec.get("heads_source"),
                           _swap_back_spans(swap_log), unseen=_unseen_stretch(rec.get("lost_contact")),
                           # Group 65 fix review 4 (RY2): the share only for the spool FCC saw on the head.
                           seen_share=lambda r: _seen_share_on_head(r, r.get('sid'), point, seen, figures,
                                                                    rec.get("start_spools"), swap_log),
                           left_unseen=_swap_left_unseen(swap_log), swap_log=swap_log, began=rec.get("began"),
                           start_spools=rec.get("start_spools"))


def _rescale_review(rec, grams_at, to_point=None):
    """The card at a new basis: each head's grams from `grams_at` ({position: grams}),
    `to_point` where the print now ends (_swap_point's form; None for the whole print).
    The card's own rows and lines are kept, with the spools they name, and nothing is
    read from the heads now (the job-1141 rule). One row on a head takes the new figure.
    A head split at its swaps keeps its earlier stretches, and only its last stretch
    moves, the one ending at the card's own end (_final_stretch), from the walk's grams
    at the last swap, its run-out remnants left out (a basis before that stretch began
    is refused). A held line, set or MMU line takes its new total, and a note naming
    its grams names the new ones (Group 65 review, CM1 / CM3).

    A head with grams at the new basis and nothing on the card before is judged by the
    builder's own rule, from the start snapshot and swap log the card keeps
    (_rework_facts; Derek's D1, a change during the print always asks; Group 65 review,
    RW4 / CM2): a head whose spool changed, was swapped or holds two is a held line,
    its set and note made as the builder makes them and the spools it had offered; else
    the one spool the print-end read found there is a row (on a no-spool card, a line
    naming it). A card that kept no start snapshot gives such a head a line, never a row.

    Every row's Decision 1 mark is worked out again at its new grams (_mark_rows_again).
    Returns the new record (a copy)."""
    rec = copy.deepcopy(rec)
    no_spool = rec.get("kind") == "no_spool"
    rows = [r for r in rec.get("spools") or [] if isinstance(r, dict)]
    line_key = "usage_map" if no_spool else "unresolved_usage"
    lines = dict(rec.get(line_key) or {})
    by_pos = {}
    for r in rows:
        by_pos.setdefault(str(_norm_pos(r.get("position"))), []).append(r)
    positions = set(by_pos) | {str(_norm_pos(k)) for k in lines} | {str(_norm_pos(k)) for k in grams_at}
    heads = [h for h in rec.get("heads_at_end") or [] if isinstance(h, dict) and "when" not in h]
    facts = bool(isinstance(rec.get("start_spools"), dict) and rec["start_spools"]
                 and isinstance(rec.get("swap_log"), list))
    start_spools = rec.get("start_spools") if facts else {}
    # Group 65 fix review 2 (RE4): the swap log the card kept, snapshot or not (it works out
    # the rows' marks; only a usable snapshot judges a newly used head).
    swap_log = rec.get("swap_log") if isinstance(rec.get("swap_log"), list) else []
    words = _heads_words(rec.get("heads_source"))
    end_point = _swap_point({"progress": rec.get("progress")})
    held, unread, added = {}, set(), []
    for pos in sorted(positions, key=_pos_order):
        grams = max(0.0, float(grams_at.get(pos, 0.0) or 0.0))
        at = by_pos.get(pos, [])
        keys = [k for k in lines if str(_norm_pos(k)) == pos]
        if at:
            segs = [(r, s) for r in at for s in (r.get("segments") or []) if isinstance(s, dict)]
            if len(at) == 1 and not segs:
                _set_row_grams(at[0], grams)
                continue
            final = _final_stretch(segs, end_point)
            if final is None:
                raise _RescaleRefused(f"FCC can't work out T{pos} again: its spools' shares don't say which "
                                      f"one was printing at the end.")
            row, seg = final
            earlier = sum(float(s.get("grams") or 0.0) - _seg_path_g(s, rec)
                          for _r, s in segs if s is not seg)
            last = round(grams - earlier, 2)
            if last < -0.005:
                own = _swaps_by_position(swap_log).get(_norm_pos(pos)) or []
                what = "weighed" if own and all(_same_spool(ev) for ev in own) else "changed"
                raise _RescaleRefused(f"T{pos}'s spool was {what} later in the print than that, so it got "
                                      f"further: type a higher percentage.")
            seg["grams"] = max(0.0, last)
            seg["to"] = to_point
            _set_row_grams(row, sum(float(s.get("grams") or 0.0) for s in row.get("segments") or []))
            continue
        if keys:
            old = lines[keys[0]]
            lines[keys[0]] = round(grams, 2)
            _reword_line_note(rec, keys[0], old or 0.0, lines[keys[0]])
            continue
        if grams <= 0:
            continue
        head = next((h for h in heads if str(_norm_pos(h.get("position"))) == pos), None)
        sids = _head_sids(head) if head else []
        judged = _held_heads(heads, start_spools, [ev for ev in swap_log or [] if not _same_spool(ev)],
                             {pos: grams}) if facts else {}
        if facts and not judged and len(sids) == 1 and not no_spool:
            new = _new_row_for(sids[0], pos, head.get("toolhead"), grams)
            if new:
                rows.append(new)
                continue
            unread.add(_norm_pos(pos))
        held.update(judged)
        lines[pos] = round(grams, 2)
        added.append(pos)
    if added:
        _note_added_lines(rec, added, lines, heads, held, start_spools, swap_log, unread, words, no_spool, facts)
    rows.sort(key=lambda r: _pos_order(r.get("position")))
    _mark_rows_again(rec, rows, heads, swap_log, point=1.0 if to_point is None else to_point)
    rec["spools"] = rows
    rec[line_key] = lines
    rec["total_grams"] = round(sum(float(r.get("grams") or 0.0) for r in rows)
                               + sum(float(v or 0.0) for v in lines.values()), 2)
    return rec


def _rework_refusal(rec):
    """Why a card can't be worked out again, in words for the person, else None (Group
    65.1 (1b); Group 65 review, RW6 / PI5). It can't when it kept no figures (an
    uncharged-grams card never has them), or when an earlier Apply kept it (its ask is
    fixed), the words saying what that Apply did: charged part of it, made a write
    that may still have landed, or held or settled a spool. Group 65 fix review (RC1 /
    AD1 / RC4): a card an Apply only held came back worked out again with the rows that
    Apply had settled or left at 0 g, pre-filled, and a set's held picks refused in
    words that didn't fit, so every kept card is refused."""
    figures = rec.get("figures")
    if rec.get("kind") == "shortfall" or not isinstance(figures, dict) or not figures.get("footer"):
        return ("FCC kept no figures for this print, so it can't be worked out again: nudge each spool's grams "
                "instead.")
    if rec.get("requested_total") is None:
        return None
    try:
        charged = float(rec.get("applied_g") or 0.0)
    except (TypeError, ValueError):
        charged = 0.0
    if charged > 0.005:
        return (f"{charged:.2f}g of this print is already charged, so it can't be worked out again: charge the "
                f"rest as shown, or Discard and weigh the spools.")
    if any(isinstance(r, dict) and r.get("attempt_used_before") is not None for r in rec.get("spools") or []):
        return ("An earlier Apply's write may still have landed, so this card can't be worked out again: Apply "
                "it as shown (FCC checks that write first), or Discard and weigh the spools.")
    rows = [r for r in rec.get("spools") or [] if isinstance(r, dict)]
    # Group 65 fix review 3 (RX3): by what the Apply that kept the card did (`kept_why`); a
    # card kept before it was recorded is judged by its marks, as before.
    why = rec.get("kept_why")
    held = (bool({"held", "left"} & set(why)) if isinstance(why, list)
            else any(isinstance(r.get("weighed"), dict) for r in rows))
    if held or float(rec.get("weighed_left_g") or 0) > 0.005:
        return ("An earlier Apply on this card held or left uncharged a spool weighed since the print, so it "
                "can't be worked out again: Apply it as shown, or Discard and weigh the spools.")
    # Group 65 fix review 2 (RE2): kept with nothing held, settled or charged (Spoolman didn't
    # answer, or a spool changed since a write that failed).
    return ("An earlier Apply couldn't charge part of this card, so it can't be worked out again: Apply it as "
            "shown (FCC reads its spools again first), or Discard and weigh the spools.")


def _seen_words(seen):
    """What FCC saw of a print worked out again (Group 65 review, CM6): "FCC last saw
    ~30%", or "FCC never read its progress" for an end it never sampled."""
    if seen is None:
        return "FCC never read its progress"
    try:
        return f"FCC last saw ~{max(0.0, min(1.0, float(seen))) * 100:.0f}%"
    except (TypeError, ValueError):
        return "FCC never read its progress"


@app.route('/api/cancel_deduct/recompute', methods=['POST'])
def api_cancel_deduct_recompute():
    """Group 65.1 (1b): work a card out again at another basis. Body {printer_name,
    job_id, rev, percent (0..100) | whole: true}. Writes only FCC's pending-review file,
    never Spoolman. The card is read, rescaled from the figures its one download kept
    (_rescale_review), its `progress` the new basis (the ledger's scale at its Apply),
    `seen_progress` what FCC saw (None for an end it never sampled), `basis` "whole" or
    the percent, `rev` one up (an Apply from a view drawn before is refused, FX7's
    rule), and swapped in only while the store still holds the card read
    (cancel_review_store.replace_if; Group 65 review, OR2: it used to be claimed by a
    pop, and a Discard or an Apply in that window was told it was already handled while
    the card came back). One Activity Log line. A stale `rev`, a card _rework_refusal
    refuses, a percentage on a card whose moves FCC can't read, and a basis before a
    head's last swap are refused, the card left as it was."""
    data = request.json or {}
    printer = data.get('printer_name')
    job_id = data.get('job_id')
    if not printer or job_id is None:
        return jsonify({"status": "error", "msg": "missing printer_name/job_id"}), 400
    whole = data.get('whole') is True
    percent = None
    if not whole:
        try:
            percent = float(data.get('percent'))
        except (TypeError, ValueError):
            percent = None
        if percent is None or not math.isfinite(percent) or percent < 0 or percent > 100:
            return jsonify({"status": "error", "msg": "Type how far the print got, from 0 to 100 %."}), 400
    rec = cancel_review_store.get_pending(printer, job_id)
    if rec is None:
        return jsonify({"status": "already_handled"})
    stale = {"status": "error", "stale": True,
             "msg": "This card changed since it was drawn: it's drawn again as it is now."}
    if str(data.get('rev')) != str(rec.get('rev', 0)):
        return jsonify(stale)
    why = _rework_refusal(rec)
    if why:
        return jsonify({"status": "error", "msg": why})
    figures = rec["figures"]
    if not whole and not (figures.get("by_pct") or {}):
        return jsonify({"status": "error",
                        "msg": "FCC can't read this file's moves, so it can only charge the whole print."})
    base = rec
    if rec.get("kind") == "progress_unknown":
        # Group 65.1 (1c): a "couldn't measure" card becomes a card to pick on, each
        # head's line unpicked (FCC never read the heads for such an end).
        base = dict(rec, kind="no_spool", usage_map={}, spools=[], unmeasured_was=rec.get("unmeasured_reason"))
        base.pop("unmeasured_reason", None)
    # Group 65 fix review (AD3 / RC3): the card's progress and its last stretch's end in
    # one form, or a percentage typed with three decimals was never found again.
    point = None if whole else _swap_point({"progress": percent / 100.0})
    try:
        fresh = _rescale_review(base, _grams_at_basis(figures, None if whole else percent), to_point=point)
    except _RescaleRefused as e:
        return jsonify({"status": "error", "msg": str(e)})
    unsampled = "unsampled" in (rec.get("unmeasured_reason"), rec.get("unmeasured_was"))
    seen = None if unsampled else rec.get("seen_progress", rec.get("progress"))
    fresh["seen_progress"] = seen
    fresh["progress"] = 1.0 if whole else point
    fresh["basis"] = "whole" if whole else round(percent, 2)
    fresh["rev"] = int(rec.get("rev") or 0) + 1
    _name_spools_on(fresh)
    if not cancel_review_store.replace_if(printer, job_id, rec, fresh):
        if cancel_review_store.get_pending(printer, job_id) is None:
            return jsonify({"status": "already_handled"})
        return jsonify(stale)
    try:
        how = "for the whole print" if whole else f"at {percent:g}%"
        state.add_log_entry(
            f"📝 {_esc(printer)}: job {_esc(job_id)}'s review worked out again {how} ({_seen_words(seen)}): "
            f"{fresh['total_grams']:.2f}g ('{_esc(rec.get('filename'))}').", "INFO", "6cb2eb",
            meta={"type": "cancel_deduct_pending", "printer_name": printer, "job_id": str(job_id)})
    except Exception:
        pass
    return jsonify({"status": "recomputed", "record": fresh})

@app.route('/api/cancel_deduct/confirm', methods=['POST'])
def api_cancel_deduct_confirm():
    """Apply a reviewed (optionally nudged) cancel partial-deduct. Body:
    {printer_name, job_id, updates: {sid: grams}}. Pops the pending record
    atomically (the CLAIM — a double-submit gets 'already_handled'), then
    deducts each spool ADDITIVELY against its CURRENT used_weight (re-read now,
    so a weigh-out between preview and confirm isn't clobbered) sending ONLY
    {used_weight} (archive-on-empty discipline)."""
    data = request.json or {}
    printer = data.get('printer_name')
    job_id = data.get('job_id')
    updates = data.get('updates') or {}
    if not printer or job_id is None:
        return jsonify({"status": "error", "msg": "missing printer_name/job_id"}), 400

    rec = cancel_review_store.pop_pending(printer, job_id)
    if rec is None:
        return jsonify({"status": "already_handled"})
    # Group 64 fix review 5 (VS4): the card as it came off the store, for a refusal that
    # puts it back (what this Apply would have changed on it, its rows_short, isn't).
    popped = rec
    # Group 64 review (O4): a cancel's or an ambiguous end's rows marked weighed
    # (Decision 1), before the picks replace the rows.
    weighed_rows = [r for r in rec.get("spools") or []
                    if isinstance(r, dict) and r.get("weighed") and rec.get("kind") != "shortfall"]
    # Group 64 full review (FX1): each spool's mark as the card showed it, before the
    # picks rebuild the rows without their marks, for the Apply's Decision 1 check.
    shown_marks = {str(r.get("sid")): dict(r["weighed"], position=r.get("position"))
                   for r in rec.get("spools") or [] if isinstance(r, dict) and isinstance(r.get("weighed"), dict)}
    by_hand = _picked_by_hand(rec, data.get("charges"))

    kind = rec.get("kind", "partial")
    if kind == "shortfall" and str(data.get("rev")) != str(rec.get("rev", 0)):
        # 43.2 — a card changes when an Apply leaves grams on it (or a write
        # fails). An Apply from a view opened before that (another tab or device,
        # a retried request) would charge the card's old grams a second time.
        cancel_review_store.add_pending(rec)
        return jsonify({"status": "error", "stale": True,
                        "msg": "This card changed since you opened it — reopen the review."})
    if kind != "shortfall" and rec.get("rev") is not None and str(data.get("rev")) != str(rec.get("rev")):
        # Group 64 full review (FX7): a card an Apply kept with a spool held has a
        # revision too. An Apply from a view drawn before the hold (another window)
        # charged what that view showed: the held row's old grams on top of the
        # weighing. A page from before the revision sends none, and is told to reload.
        cancel_review_store.add_pending(rec)
        if data.get("rev") is None:
            return jsonify({"status": "error", "stale_page": True,
                            "msg": "This card changed since this page drew it (another window applied "
                                   "part of it). Reload the page (Ctrl+F5) to see it as it is now."})
        return jsonify({"status": "error", "stale": True,
                        "msg": "This card changed since it was drawn (another window applied part of "
                               "it). It's drawn again as it is now: check it, then Apply."})
    # What this job asked for, so the grams no spool took are reported (a tool
    # left unpicked, or a clamp). A retry re-stashed by an earlier Apply carries
    # it, with the grams that Apply already charged; otherwise this Apply sets it.
    requested_total = rec.get("requested_total")
    # Group 64 fix review 3 (TS1 / TP1) and 4 (US2 / US5): what that ask counts, as
    # "<line>:<spool>" for each row the Apply that set it posted (the row's own spool, whichever
    # it was sent to: a weighed row of that spool left at 0 g is another) and "<line>:*" for each
    # line it held (any spool picked for that line later is in it). A weighed row left at
    # its 0 g (never posted) is not in it, so its grams are never taken off the shortfall
    # the uncharged line says: they hid an unpicked head's grams, said nowhere. Keyed by
    # spool alone, a weighed row whose spool was picked for another head's line counted,
    # and a line picked after the ask was set didn't. None: everything (a no_spool card's
    # whole usage, or a record from before these were kept).
    requested_keys = rec.get("requested_keys") if requested_total is not None else None
    # 43.3 — explicit picks from the card's spool picker. They become this
    # review's rows and run through the same clamped, idempotent per-spool loop
    # below. Without `charges` the old behaviour stands (a cached page, the
    # no_spool re-check against whatever is on the head now).
    charges = data.get('charges')
    set_left = 0.0
    held_beside = []
    if kind == "no_spool" and charges is None:
        # A no_spool Apply names the spool each head used (`charges`): today's page
        # always sends its picks on such a card. The old Apply without them re-read
        # the heads and charged whatever was loaded NOW, the spool loaded after the
        # print (prod job 1141's mistake); the hotfix refused it on a card built from
        # the print-end read, and Group 64.3 (5) retires it for every card: a request
        # without picks is a page from before the 43.3 picker, told to reload. The
        # card is kept (the pop was the claim).
        cancel_review_store.add_pending(rec)
        return jsonify({"status": "error", "stale_page": True,
                        "msg": "Pick the spool each head used on the card, then Apply. If the "
                               "card shows no spool picker, this page is out of date: reload "
                               "it (Ctrl+F5) first."})
    if kind == "shortfall" and not charges and data.get("settle_held") is True:
        # Decision 1 (Group 64; Derek, 2026-11-20): every line on the card is a spool
        # that changed weight after its print ended, and the person left each at the
        # 0 g FCC filled in (or typed 0): nothing is charged, and the card settles as a
        # Discard would. Any other line still needs its pick (refused below).
        causes = rec.get("shortfall_causes") or {}
        lines = [str(l) for l in (rec.get("unresolved_usage") or {})]
        # Group 64 full review (FX6): a pick an earlier Apply held stays on the card as
        # a row marked weighed (never a failed write's retry row, which 43.6 judges);
        # left at the 0 g filled in, it settles as such a line does. The page refused
        # it ("Pick the spool that took these grams"), and the only ways out were a
        # Discard or grams charged on top of the weighing.
        rows = [r for r in rec.get("spools") or [] if isinstance(r, dict)]
        rows_held = all(isinstance(r.get("weighed"), dict) and r.get("attempt_used_before") is None
                        for r in rows)
        if (lines or rows) and rows_held and all(
                (causes.get(l) or {}).get("why") == "weighed" for l in lines):
            print_deduct_ledger.record_deduct(
                printer, job_id, filename=rec.get('filename'), scale=rec.get('progress'),
                grams=round(float(rec.get('applied_g') or 0), 2), dismissed=True)
            left = _weighed_lines_left(rec, rec.get("unresolved_usage") or {}) + _left_rows(rows)
            _say_left_weighed(printer, rec.get('filename'), rec.get('shortfall_of'), left, rec.get('spool_names'))
            if requested_total is not None:
                # What earlier Applies of this card left to no spool, too.
                _say_uncharged(printer, dict(rec, unresolved_usage={}), float(requested_total)
                               - float(rec.get("applied_g") or 0) - float(rec.get("weighed_left_g") or 0)
                               - _left_in_ask(left, requested_keys), clamped=rec.get("clamped_g"))
            return jsonify({"status": "confirmed", "applied": [], "settled_held": True,
                            "shortfall_g": round(float(rec.get('total_grams') or 0), 2),
                            "left_weighed": left,
                            "settled_unsure": any(not l["known_order"] for l in left)})
        cancel_review_store.add_pending(rec)    # the pop was the claim: keep the card
        return jsonify({"status": "error",
                        "msg": "Pick the spool that took each other line's grams, or Discard the review."})
    if kind == "shortfall" and charges is None and not rec.get("spools"):
        # 43.2 — a shortfall card names no spool of its own, so an Apply has to
        # pick one (a retry row left by a failed write is the exception). Without
        # this the loop below would charge nothing and close the card: the grams
        # lost a second time.
        cancel_review_store.add_pending(rec)
        return jsonify({"status": "error",
                        "msg": "Pick the spool that took these grams, or Discard the review."})
    if charges is not None and kind != "progress_unknown":
        # A monitor retry could have settled this job between the pop and now:
        # the no_spool path's own re-check, which the conversion below skips.
        if print_deduct_ledger.was_deducted(printer, job_id):
            return jsonify({"status": "already_handled"})
        try:
            picked, why = _rows_from_charges(rec, kind, charges)
        except Exception as e:
            # The pop was the claim: an unexpected raise must not lose the review.
            cancel_review_store.add_pending(rec)
            state.add_log_entry(
                f"❌ {printer}: review Apply failed (job {job_id}): {_esc(e)} — review kept for retry.",
                "ERROR", "ff4444")
            return jsonify({"status": "error", "msg": str(e)}), 500
        if why:
            cancel_review_store.add_pending(rec)   # the pop was the claim: keep the review
            state.add_log_entry(f"⚠️ {printer}: review Apply refused — "
                                f"{_named(_esc(why), rec.get('spool_names'))}.", "WARNING", "ffaa00")
            return jsonify({"status": "error", "msg": why})
        try:
            set_refusal = _set_check_refusal(rec, kind, charges, data)
        except Exception as e:
            # The pop was the claim: an unexpected raise must not lose the review
            # (Group 64 fix review, FS1).
            cancel_review_store.add_pending(rec)
            state.add_log_entry(
                f"❌ {printer}: review Apply failed (job {job_id}): {_esc(e)} — review kept for retry.",
                "ERROR", "ff4444")
            return jsonify({"status": "error", "msg": "FCC couldn't check the grams typed: check them "
                                                       "and Apply again."}), 500
        if set_refusal:
            cancel_review_store.add_pending(rec)   # the pop was the claim: keep the review
            msg, stale = set_refusal
            state.add_log_entry(f"⚠️ {printer}: review Apply refused — {_esc(msg)}", "WARNING", "ffaa00")
            return jsonify(dict({"status": "error", "msg": msg}, **({"stale_page": True} if stale else {})))
        if requested_total is None and kind == "no_spool":
            try:
                requested_total = round(sum(float(v) for v in (rec.get("usage_map") or {}).values()), 2)
            except (TypeError, ValueError):
                requested_total = None
        elif kind != "no_spool":
            # Scope B: what a set's picks didn't place of its head's grams is the
            # job's shortfall, as an unpicked line's grams are (a no_spool card's
            # ask, its whole usage, already counts it).
            set_left = _set_grams_left(rec, charges)
        # Round 2 (R2): what these picks leave unplaced on lines that leave the
        # review now, kept on it so the line that names them still can after a
        # failed write's retry (_say_uncharged). Round 2's review: as the ledger
        # counts it, with the spools picked (_count_apply has what was typed beyond a line).
        left_lines, picked_for = _lines_left_unplaced(rec, kind, charges)
        if kind == "shortfall":
            # Group 64 fix review 2 (CS3 / CX1): a pick an earlier Apply held stays on the
            # card as a row marked weighed. One no pick of this Apply names (left at its
            # 0 g) is settled with the card's other weighed lines when the page sent
            # settle_held, and kept on the card otherwise; the picks replacing the rows
            # used to drop it, and its grams were said as no spool's.
            named = {str(c.get("row")) for c in charges if isinstance(c, dict) and c.get("row") is not None}
            held_beside = [r for r in rec.get("spools") or []
                           if isinstance(r, dict) and isinstance(r.get("weighed"), dict)
                           and r.get("attempt_used_before") is None and str(r.get("sid")) not in named]
        rec = dict(rec)
        if left_lines:
            rec["unplaced"] = _add_grams(rec.get("unplaced"), left_lines)
        if picked_for:
            rec["unplaced_picked"] = _merge_picked(rec.get("unplaced_picked"), picked_for)
        # The user's picks are this review's rows from now on. A shortfall card
        # stays one, so a failed write's retry still reads as one (43.2).
        rec["kind"] = "shortfall" if kind == "shortfall" else "partial"
        rec["spools"] = picked
        rec.pop("usage_map", None)
        # 43.4 — a picked uncharged head is a row now; the rest stay uncharged (a
        # retry still offers them, and the job's shortfall counts them).
        picked_tools = {str(c.get("position")) for c in charges
                        if isinstance(c, dict) and c.get("row") is None and c.get("position") is not None}
        if rec.get("unresolved_usage"):
            rec["unresolved_usage"] = {k: v for k, v in rec["unresolved_usage"].items()
                                       if str(k) not in picked_tools}
        updates = {str(r["sid"]): r["grams"] for r in picked}
        kind = "partial"
    if rec.get("kind") == "shortfall" and charges is None:
        # Group 64 fix review 3 (TS3): an Apply that posts `updates` (a retry of a
        # failed write) leaves the card's held rows it doesn't post where they are: the
        # same rule as beside picks (CS3 / CX1), settled or kept, never dropped.
        posted = set()
        for k, v in updates.items():
            try:
                if math.isfinite(float(v)) and float(v) > 0:
                    posted.add(str(int(k)))
            except (TypeError, ValueError, OverflowError):
                continue
        held_beside = [r for r in rec.get("spools") or []
                       if isinstance(r, dict) and isinstance(r.get("weighed"), dict)
                       and r.get("attempt_used_before") is None and str(r.get("sid")) not in posted]
    if kind == "progress_unknown":
        # No measured usage + no preview spools — nothing to auto-apply. Don't let
        # the partial loop below 0g-"confirm" it (that would re-lose it). Re-stash
        # and tell the user to weigh + adjust the spool directly, or Discard.
        cancel_review_store.add_pending(rec)
        return jsonify({"status": "manual_only",
                        "msg": "Usage couldn't be measured — weigh the spool and "
                               "adjust it directly, or Discard this review."})

    # Only spools that were in the reviewed preview may be deducted — a stray /
    # crafted update for an out-of-scope sid must never touch a different spool.
    rec_rows = {r["sid"]: r for r in rec.get("spools", [])}

    def _grams_of(sid_raw, grams_raw):
        try:
            sid_, g_ = int(sid_raw), float(grams_raw)
        except (TypeError, ValueError, OverflowError):
            return None, None
        return (sid_, g_) if math.isfinite(g_) and g_ > 0 else (None, None)

    # 43.2 — what this Apply asks of each row's spool, so the grams a spool
    # couldn't take (its clamp) are told apart from grams nobody asked for.
    asked = {}
    for sid_raw, grams_raw in updates.items():
        s_, g_ = _grams_of(sid_raw, grams_raw)
        if s_ is not None and s_ in rec_rows:
            asked[s_] = asked.get(s_, 0.0) + g_

    sources, off = _typed_sources(popped, data.get('charges'), updates)
    if requested_total is None:
        # What this Apply asks of the card's rows and picks, plus 43.4's heads nobody picked a spool for.
        uncharged = 0.0
        for v in (rec.get("unresolved_usage") or {}).values():
            try:
                uncharged += float(v)
            except (TypeError, ValueError):
                continue
        requested_total = round(sum(s["own"] for s in sources) + uncharged + set_left, 2)
        requested_keys = sorted({f"{s['line']}:{(s['row'] or s)['sid']}" for s in sources}
                                | {f"{_norm_pos(l)}:*" for l in (rec.get("unresolved_usage") or {})})
    prior_g = float(rec.get("applied_g") or 0)

    applied, errors = [], []
    failed_sids = set()
    # 43.6 — {sid: (used_before, used_after)} for a write that REPORTED failure
    # (stamped on the retry row), or None to drop a stale attempt. update_spool's
    # timeout is a READ timeout, so a Spoolman that applied the PATCH but answered
    # slowly reads as a rejection; the retry used to re-read the CURRENT
    # used_weight (already including that write) and add the grams again.
    attempts = {}
    # Group 64 full review: {sid: its new Decision 1 mark} for a row held at this Apply.
    held_rows = {}
    has_left = {}           # {sid: the grams on its record now}, for a row that waits
    names = dict(rec.get("spool_names") or {})      # the card's, and each spool picked by its number
    eps = _WRITE_EPS

    def _hold(sid, where, mark):
        """This spool's row waits with its new `mark` (_held_mark): nothing is charged to it."""
        held_rows[sid] = mark
        failed_sids.add(sid)
        words = mark["weighed"]["words"]
        errors.append({"sid": sid, "error": f"{words}. Nothing was charged to it: check its line and Apply again."})
        state.add_log_entry(
            f"⚠️ {where}: {_named(words, names)} ('{_esc(rec.get('filename'))}'). Nothing was "
            f"charged to it: its card waits with the line marked.", "WARNING", "ffaa00",
            meta={"type": "cancel_deduct_pending", "printer_name": printer, "job_id": str(job_id)})

    for sid_raw, grams_raw in updates.items():
        sid, grams = _grams_of(sid_raw, grams_raw)
        if sid is None:
            continue
        if sid not in rec_rows:
            errors.append({"sid": sid, "error": "not in this review"})
            failed_sids.add(sid)
            continue
        with _spool_lock(sid):
            spool = _spool_read(sid)
            if spool is None:
                errors.append({"sid": sid, "error": "spool not found"})
                failed_sids.add(sid)
                continue
            # Re-read CURRENT used (a weigh-out between preview and confirm isn't
            # clobbered) and clamp grams to the spool's real remaining so the deduct
            # never exceeds capacity and the reported figures match what Spoolman
            # actually stores (update_spool silently caps used_weight ≤ initial).
            used = float(spool.get('used_weight', 0) or 0)
            # 43.1 — clamp against the effective capacity (own initial_weight, else
            # the filament's). `initial_weight or 0` clamped an inherit-weight
            # spool's grams to nothing, so its confirmed review charged 0 g and still
            # burned the ledger. An unknown capacity isn't clamped (the apply loop's
            # rule).
            capacity = spoolman_api.effective_initial_weight(spool)
            if capacity is not None:
                has_left[sid] = round(max(0.0, capacity - used), 1)
            # 43.5 — name the printer and the head the reviewed row was charged for.
            th = str(rec_rows[sid].get('toolhead') or '').upper()
            where = f"{printer} {th}" if th else str(printer)
            info = spoolman_api.format_spool_display(spool)
            who, color = _esc(info.get('text') or f"#{sid}"), info.get('color') or '888888'
            names.update(_name_of(spool))
            if rec_rows[sid].get('attempt_used_before') is None:
                # Group 64 full review (RW1 / OR1 / SP3 / PR1, OR2 / SP2): Decision 1
                # again, under the lock. A spool that changed after its print ended,
                # in a way the card didn't show, is charged nothing: the card waits,
                # its line marked, for the person to look again (a 43.6 retry row is
                # judged by its attempt, below).
                late = _held_at_apply(rec, rec_rows[sid], sid, used, shown=shown_marks.get(str(sid)),
                                      picked=by_hand.get(str(sid)))
                if late is not None:
                    _hold(sid, where, _held_mark(late, grams))
                    continue
            # 43.6 — a retry of a write that reported failure: judge it by the attempt
            # recorded on the review row, not by the spool's current weight alone.
            before = rec_rows[sid].get('attempt_used_before')
            after = rec_rows[sid].get('attempt_used_after')
            if before is not None and after is not None:
                if abs(used - float(after)) <= eps:
                    # Exactly the weight the attempt would have left it at: the
                    # earlier write landed, so charging again would count it twice.
                    # Only an exact match counts. Past it is ambiguous (the write
                    # landed and something else charged it too, or it never landed
                    # and a later print charged more): the "changed" branch below.
                    done_g = round(float(after) - float(before), 2)
                    remaining = None if capacity is None else max(0.0, capacity - used)
                    state.add_log_entry(
                        f"✔️ {where}: cancel-deduct {done_g:.2f}g on {who} was already applied "
                        f"by the earlier attempt (it is at {used:.1f}g used) — not charged again.",
                        "SUCCESS", color)
                    # Group 51 review (engine-4): stock or not BEFORE the attempt. The
                    # landed attempt archived a spool it emptied, so the record read
                    # now says archived, and its filament's "is out" was never said.
                    was = rec_rows[sid].get('attempt_was_archived')
                    # Group 64 fix review (FS4): the landed attempt is FCC's own charge,
                    # noted from when it was sent (never on a guess: only here, where
                    # it is proven), so a print ended before it isn't held over it.
                    if rec_rows[sid].get('attempt_sent_at') is not None:
                        weigh_stamps.note_charge(sid, done_g, at=rec_rows[sid]['attempt_sent_at'])
                    applied.append({"sid": sid, "grams": done_g,
                                    "remaining": None if remaining is None else round(remaining, 1),
                                    "was_archived": bool(spool.get('archived') if was is None else was)})
                    continue
                if abs(used - float(before)) > eps or weigh_stamps.weighed_after(
                        sid, rec_rows[sid].get('attempt_sent_at')):     # to the very same figure: the scale has the print
                    attempts[sid] = None   # the next Apply is a deliberate, fresh charge
                    # ... so its row shows the change now, as a hold's does: that Apply asked about it once more.
                    late = _held_at_apply(rec, rec_rows[sid], sid, used, shown=shown_marks.get(str(sid)),
                                          picked=by_hand.get(str(sid)))
                    if late is not None:
                        mark = _held_mark(late, grams)
                        if not mark["weighed"]["known_order"]:
                            mark["weighed"]["words"] += ", or whether its own earlier try already charged them"
                        _hold(sid, where, mark)
                        continue
                    msg = (f"Spool #{sid}'s weight changed since the earlier attempt (it was weighed, or "
                           f"another print charged it), so FCC can't tell whether this print's grams were "
                           f"already taken. Nothing was charged. If you weighed it after this print, "
                           f"Discard; otherwise Apply again to charge it.")
                    errors.append({"sid": sid, "error": msg})
                    failed_sids.add(sid)
                    state.add_log_entry(f"⚠️ {where}: {_named(msg, names)}", "WARNING", "ffaa00")
                    continue
                # Unchanged since the attempt, so it never landed: charge it now.
            if capacity is not None:
                avail = max(0.0, capacity - used)
                if grams > avail + eps:
                    # The spool can't absorb it all. Say so here, naming the spool;
                    # the job's shortfall below reports the total.
                    state.add_log_entry(
                        f"⚠️ {where}: {who} had only {avail:.1f}g left, so {grams - avail:.2f}g of "
                        f"this print weren't charged to it — weigh the spools to true up.",
                        "WARNING", color)
                grams = min(grams, avail)
            if grams <= 0:
                # Spool already empty — nothing to deduct, but it's not a failure.
                applied.append({"sid": sid, "grams": 0.0, "remaining": 0.0,
                                "was_archived": bool(spool.get('archived'))})
                continue
            new_used = used + grams
            sent_at = time.time()
            ok = bool(spoolman_api.update_spool(sid, _deduct_payload(spool, new_used)))
            if not ok:
                err = spoolman_api.LAST_SPOOLMAN_ERROR or "unknown error"
                # 43.6 — a reported failure may have landed (a timeout after commit):
                # re-read before calling it failed.
                check = _spool_read(sid)
                try:
                    now = float(check.get('used_weight', 0) or 0) if check else None
                except (TypeError, ValueError):
                    now = None
                if now is not None and abs(now - new_used) <= eps:
                    ok = True
                    state.add_log_entry(
                        f"⚠️ {where}: Spoolman reported an error for {who} ({_esc(err)}), but the "
                        f"write landed — counted once.", "WARNING", color)
                else:
                    # Group 64 fix review 4 (UP1): the page shows `words`, never Spoolman's raw
                    # answer (its JSON, or requests' text with Spoolman's address).
                    errors.append({"sid": sid, "error": err, "words": spoolman_api.refusal_words(err)})
                    failed_sids.add(sid)
                    # Stamped even when the re-read shows the old weight: the retry
                    # then also catches a weigh-out made before it ("changed" below).
                    attempts[sid] = (used, new_used, bool(spool.get('archived')), sent_at)
                    state.add_log_entry(
                        f"❌ {where}: cancel-deduct failed for {who}: {_esc(err)}", "ERROR", color)
                    continue
            # Group 64 review (S1): noted, so a print ended before it isn't held as weighed.
            weigh_stamps.note_charge(sid, grams, at=sent_at)
            remaining = None if capacity is None else max(0.0, capacity - new_used)
            tail = "[no known capacity]" if remaining is None else f"[➔ {remaining:.1f}g remaining]"
            state.add_log_entry(
                f"✔️ {where}: cancel-deduct {grams:.2f}g from {who} (confirmed) {tail}",
                "SUCCESS", color)
            applied.append({"sid": sid, "grams": round(grams, 2),
                            "remaining": None if remaining is None else round(remaining, 1),
                            # Group 49.2b: a spool archived by hand (43.2) was no stock
                            # before this charge, so it can't be what ran a filament out.
                            "was_archived": bool(spool.get('archived')),
                            # Group 69.6c: nor was a pick at ❓ Unknown (a charge that
                            # empties it takes it off Unknown, so only this says so).
                            "was_lost": stock_report.lost(spool)})
    if names:
        rec["spool_names"] = names

    # Group 64.2 (5): what this Apply made of the card's grams, which is kept on the record for the log line that settles
    # it (a retry carries it). A row marked weighed that it doesn't post is left at its 0 g; an uncharged-grams card keeps
    # such a row (`held_beside`), but not beside another line's pick of the same spool that waits.
    tried = {s: a[1] - a[0] for s, a in attempts.items() if a is not None}
    took, posted = {}, _charged_row_sids(charges, asked)
    for a in applied:
        took[a["sid"]] = took.get(a["sid"], 0.0) + a["grams"]
    counted = _count_apply(
        rec, sources, off, took, tried,
        [r for r in held_beside if r.get("sid") in failed_sids] if rec.get("kind") == "shortfall"
        else [r for r in weighed_rows if str(r.get("sid")) not in posted], requested_total)
    requested_total = counted["ask"]
    rec = dict(rec, unresolved_usage=counted["lines"], unplaced=counted["unplaced"], typed_off=counted["off"],
               rows_short=counted["short"],
               rows_over=_join_row_grams(rec.get("rows_over"), [
                   _row_entry(o["row"], o["grams"]) for o in counted["over"] if o["row"] is not None]),
               overplaced=_add_grams(rec.get("overplaced"), *(
                   {o["line"]: o["grams"]} for o in counted["over"] if o["row"] is None)))

    if errors:
        # Re-queue ONLY the spools that DIDN'T apply, so a retry can't double-
        # deduct the ones that did. Don't burn the ledger — the job isn't fully
        # done — so the edge stays blocked (has_pending) but a retry is possible.
        leftover = {r["sid"]: r for r in rec.get("spools", []) if r["sid"] in failed_sids}
        if not applied and not leftover:
            # Nothing was charged and no row of this review failed: every update
            # named a spool outside it (a stale card). Keep the review as it was,
            # or it is gone with no ledger entry and no log line. As it was popped
            # (VS4): the rows this refused post left out are no rows left short.
            cancel_review_store.add_pending(popped)
            why = "; ".join(f"#{e_['sid']}: {e_['error']}" for e_ in errors)
            state.add_log_entry(f"⚠️ {printer}: review Apply refused — {_esc(why)}. Review kept.",
                                "WARNING", "ffaa00")
            return jsonify({"status": "error", "applied": [], "errors": errors,
                            "msg": "Nothing was charged — this card is out of date. Reopen the review."})
        stale = [e_["sid"] for e_ in errors if e_["error"] == "not in this review"]
        if stale:
            state.add_log_entry(
                f"⚠️ {printer}: review Apply ignored {', '.join('#' + str(s) for s in stale)} — not on "
                f"this review any more (a card left open since an earlier Apply?).", "WARNING", "ffaa00")
        if leftover:
            retry_rows = []
            for sid_, row in leftover.items():
                row = {k: v for k, v in row.items() if k != "typed_g"}
                if sid_ in attempts:
                    row.pop('attempt_used_before', None)
                    row.pop('attempt_used_after', None)
                    row.pop('attempt_was_archived', None)
                    row.pop('attempt_sent_at', None)
                    if attempts[sid_] is not None:
                        # 43.6 — the attempt the retry judges by, and the grams it
                        # was for (so the card shows what was really confirmed).
                        before_, after_, was_, at_ = attempts[sid_]
                        row['attempt_used_before'] = round(before_, 2)
                        row['attempt_used_after'] = round(after_, 2)
                        row['attempt_was_archived'] = was_
                        row['attempt_sent_at'] = at_
                        row['grams'] = round(after_ - before_, 2)
                        # Group 64 fix review 2 (CP4): the person chose to charge this
                        # row (its write was sent), so it is no hold any more: its mark
                        # and its 0 g would redraw it as one, and an Apply as drawn
                        # would leave the grams the person decided to charge.
                        row.pop('weighed', None)
                        row.pop('prefill', None)
                if sid_ in held_rows:
                    row.update(held_rows[sid_])
                    # Group 64 fix review 5 (VS1): at the grams this Apply asked of it (a
                    # box nudged from the card's figure), which the ask counts: left at 0 g
                    # later, the card's figure came off the shortfall and hid other grams.
                    if sid_ in asked:
                        row['grams'] = round(asked[sid_], 2)
                elif sid_ in asked and attempts.get(sid_) is None:
                    # Nothing was sent (FCC couldn't read it, or its weight changed since the last try):
                    # its box keeps what was typed (`typed_g`). At the card's figure, the next Apply charged
                    # that. The card speaks of the grams that its mark names, that a write which may have
                    # landed was for, or that it asks for.
                    typed = round(asked[sid_], 2)
                    if row.get("attempt_used_before") is not None:
                        row["grams"] = round(row["attempt_used_after"] - row["attempt_used_before"], 2)
                    elif not row.get("weighed"):
                        row["grams"] = counted["waits"][sid_]["own_g"]
                    if typed != row.get("prefill", row["grams"]):
                        row["typed_g"] = typed
                row.pop("taken_off", None)
                row.update(counted["waits"].get(sid_) or {})
                if sid_ in has_left:
                    row["remaining_before"] = has_left[sid_]
                if row.get("remaining_before") is not None:
                    row["remaining_after"] = round(max(0.0, row["remaining_before"] - float(
                        row.get("typed_g") or row.get("grams") or 0)), 1)
                retry_rows.append(row)
            # Group 64 fix review 3 (TS3 / TS5) and 4 (US1 / US3 / US6): a weighed row this
            # Apply left at its 0 g was dropped with the retry card and never named. On a
            # cancel's card it is settled here, named once as left uncharged as the Apply's
            # success does (kept on the retry card, it sat outside the fixed ask, so
            # charging it at the retry hid a line no spool took, and a view drawn before the
            # Apply, which no revision guarded, charged its old figure on top). An
            # uncharged-grams card's held pick stays a row of the retry card, at the 0 g the
            # person left it at (its line's grams are in the ask; the card's revision moves).
            on_card = {str(r.get("sid")) for r in retry_rows}
            for r in held_beside:
                if str(r.get("sid")) not in on_card:
                    retry_rows.append(dict(r, prefill=0.0, typed_g=None))
            left_now = counted["left"]
            retry_rec = dict(rec)
            retry_rec["spools"] = retry_rows
            # Group 65 fix review 3 (RX3): what this Apply did that kept the card, for the
            # words that say why it can't be worked out again (a mark the card was built
            # with is no hold: a card Spoolman didn't answer for was said to hold a spool).
            retry_rec["kept_why"] = sorted(set(rec.get("kept_why") or [])
                                           | ({"held"} if held_rows else set())
                                           | ({"left"} if left_now else set())
                                           | ({"failed"} if failed_sids else set()))
            # The retry reports the job's shortfall when it finally commits.
            retry_rec["requested_total"] = requested_total
            if requested_keys is not None:
                retry_rec["requested_keys"] = requested_keys
            else:
                retry_rec.pop("requested_keys", None)
            _keep_in_ask(retry_rec, rows=leftover.values())
            if left_now:
                _say_left_weighed(printer, rec.get('filename'), rec.get('shortfall_of') or job_id, left_now, names)
                # What of them the ask counts is carried, for the retry's uncharged line;
                # they are no row "left off" when it commits.
                retry_rec["weighed_left_g"] = round(float(rec.get("weighed_left_g") or 0)
                                                    + _left_in_ask(left_now, requested_keys), 2)
            retry_rec["applied_g"] = round(prior_g + sum(a['grams'] for a in applied), 2)
            if applied:
                for key in ("asks_because", "asks_unanswered"):     # Group 72: it was asked, and answered
                    retry_rec.pop(key, None)
            if rec.get("kind") == "shortfall":
                # 43.2 — what the rows that did apply couldn't take stays on the
                # card as lines, beside the rows still to retry; the card's total
                # and revision follow (it changed).
                # (a write that failed was for what its spool had left: the rest of its row too).
                left = _add_grams(counted["lines"], counted["rest"])
                retry_rec["unresolved_usage"] = left
                _keep_in_ask(retry_rec, lines=left)
                # Fix review 5 (VS2): a weighed line this Apply left unposted (its box at 0)
                # stays at 0, as a held row does (US6).
                retry_rec["shortfall_prefill"] = _weighed_lines_at_0(rec, left)
                _note_drained(retry_rec, counted["spools"])
                retry_rec["total_grams"] = round(
                    sum(float(r.get('grams') or 0) for r in retry_rows) + sum(left.values()), 2)
                retry_rec["rev"] = int(rec.get("rev") or 0) + 1
            else:
                # What picked spools couldn't take waits by toolhead, for the card of its own that the last Apply, or
                # a Discard, opens. (On a shortfall card it stays on the card as lines instead.)
                retry_rec["left_by_head"] = {line: {"grams": g, "spools": counted["spools"][line]}
                                             for line, g in counted["rest"].items()}
                if held_rows:
                    # Group 64 full review (FX7): a hold changed the card (its line now
                    # marked, 0 g filled in), so a view drawn before this Apply is refused
                    # (the check above), as a shortfall card's is. A failed write's retry
                    # row needs none: 43.6 judges it by its attempt.
                    retry_rec["rev"] = int(rec.get("rev") or 0) + 1
            cancel_review_store.add_pending(retry_rec)
            # Re-emit the Review affordance so the retry is discoverable even if
            # the original cancel log line has scrolled off.
            held_only = all(s in held_rows for s in leftover)
            midway = any(m["weighed"].get("during") for m in held_rows.values())
            when = "since the print began" if midway else "after the print ended"
            state.add_log_entry(
                f"🛑 {len(leftover)} spool(s) still need a cancel-deduct review on "
                f"{printer} ({f'weighed or changed {when}' if held_only else 'a deduct failed'})"
                f" — Review to {'check them' if held_only else 'retry'}.",
                "WARNING", "ffaa00",
                meta={"type": "cancel_deduct_pending",
                      "printer_name": printer, "job_id": str(job_id)})
            status = "confirmed" if applied else "error"
            _low_stock_after_review(applied, printer, job_id)
            answer = {"status": status, "applied": applied, "errors": errors}
            if held_rows:
                answer["held"] = [{"sid": s, "words": m["weighed"]["words"],
                                   "known_order": m["weighed"]["known_order"]} for s, m in held_rows.items()]
            if left_now:
                answer["left_weighed"] = left_now
                answer["settled_unsure"] = any(not l["known_order"] for l in left_now)
            return jsonify(answer)
        # Every row of this review applied; the only errors name spools outside it
        # (a stale card). The job is done, so commit it below (Group 39 review,
        # deduct-and-tests-16): returning here dropped the review with no ledger
        # entry and no shortfall report, and 43.4's uncharged heads with it.

    # Full success — commit the ledger (exactly-once across restart/retry), with
    # the grams every Apply of this job charged.
    applied_total = round(prior_g + sum(a['grams'] for a in applied), 2)
    charged_now = round(sum(a['grams'] for a in applied), 2)
    residue_card = None
    settled = []
    if rec.get("kind") == "shortfall":
        # 43.2 — what a shortfall card's picks couldn't take stays on the card
        # (Derek: an archived run-out spool is charged what it has, 0 g for #99,
        # and you pick again or discard). Below the threshold it closes, and the
        # residue is reported like any other shortfall. The card keeps its ask and
        # the grams every Apply charged, for the ledger entry it ends with.
        left, drained = _add_grams(counted["lines"], counted["rest"]), counted["spools"]
        settled = _settle_with_picks(rec, left, drained, data)
        if settled:
            # Group 64 review (O3): every line this Apply left is a spool weighed after
            # its print ended, left at the 0 g its card filled in (the page sent
            # settle_held beside its picks): those grams settle here, as a Discard of
            # them would, instead of a kept card telling the person to pick a spool
            # for grams the scale already counted.
            left = {}
        held_kept = []
        if held_beside:
            if data.get("settle_held") is True and not left and not drained:
                # CS3 / CX1: settled with the lines, named as left uncharged.
                settled = list(settled or []) + _left_rows(held_beside)
            else:
                held_kept = held_beside
        if held_kept or (left and sum(left.values()) >= max(0.05, _shortfall_review_min_g())):
            # CX1: a held row no pick named stays a row of the kept card, whatever the
            # threshold says (a held head is a question, never a rounding).
            kept = dict(rec)
            # Group 64 fix review 4 (US6): at the 0 g the person left each at (a mark FCC
            # can't place fills in the print's grams; redrawn so, an Apply as drawn charged
            # them on top).
            held_kept = [dict(r, prefill=0.0, typed_g=None) for r in held_kept]
            # Fix review 5 (VS2): and a weighed line it left unposted (its box at 0).
            kept["shortfall_prefill"] = _weighed_lines_at_0(rec, left)
            kept.update(spools=held_kept, unresolved_usage=left,
                        total_grams=round(sum(left.values()) + sum(float(r.get('grams') or 0) for r in held_kept), 2),
                        rev=int(rec.get("rev") or 0) + 1, applied_g=applied_total)
            if requested_total is not None:
                kept["requested_total"] = requested_total
                if requested_keys is not None:
                    kept["requested_keys"] = requested_keys
                else:
                    kept.pop("requested_keys", None)
            _keep_in_ask(kept, lines=left)
            _note_drained(kept, drained)
            if counted["left"]:
                _say_left_weighed(printer, rec.get('filename'), rec.get('shortfall_of') or job_id, counted["left"], names)
                kept["weighed_left_g"] = round(float(rec.get("weighed_left_g") or 0)
                                               + _left_in_ask(counted["left"], requested_keys), 2)
            cancel_review_store.add_pending(kept)
            # Group 64 fix review (FS2): the card's weighed lines are no grams with no
            # spool: they wait at what the card filled in, and saying "pick another"
            # for them sent the person to charge grams the scale had counted.
            kept_weighed = _weighed_lines_left(kept, left) + [
                _left_entry(r, r.get("grams"), r.get("weighed") or {}) for r in held_kept]
            state.add_log_entry(
                f"⚠️ {printer}: charged {charged_now:.2f}g of the uncharged grams from "
                f"'{_esc(rec.get('filename'))}'; "
                f"{_named(_kept_card_words(kept['total_grams'], kept_weighed), names)}.",
                "WARNING", "ffaa00",
                meta={"type": "cancel_deduct_pending", "printer_name": printer, "job_id": str(job_id)})
            _low_stock_after_review(applied, printer, job_id)
            return jsonify({"status": "confirmed", "applied": applied, "errors": errors,
                            "shortfall_g": kept['total_grams'], "kept": True, "rev": kept["rev"],
                            "kept_weighed": kept_weighed})
    elif not print_deduct_ledger._is_blank_job(job_id):
        # 43.2 — on any other review, grams the spools couldn't take (an empty or
        # near-empty pick, archived or not) go to a new uncharged-grams card, so
        # they can be picked again. Heads nobody picked stay as their card said:
        # logged as uncharged. Stashed before the ledger write, like the deducts.
        residue_card = _open_rest_card(printer, job_id, rec, counted["rest"], counted["spools"])
    shortfall = None
    if requested_total is not None:
        # What the job asked that no spool took: a tool left unpicked, or a clamp
        # (a spool with less left than its grams). 43.3 and the review fixes.
        shortfall = round(max(0.0, requested_total - applied_total), 2)
    extra = {"shortfall": shortfall} if shortfall is not None and shortfall > 0.05 else {}
    print_deduct_ledger.record_deduct(
        printer, job_id, filename=rec.get('filename'), scale=rec.get('progress'),
        grams=applied_total, confirmed=True, **extra)
    if rec.get("basis") is not None:
        # Group 65.1 (1b): the card was worked out again; its Apply says at what (the
        # ledger's scale above is that basis).
        try:
            how = ("the whole print" if rec.get("basis") == "whole"
                   else f"{float(rec.get('basis')):g}% of the print")
            state.add_log_entry(
                f"📝 {_esc(printer)}: job {_esc(job_id)} charged {applied_total:.2f}g for {how}, as its review "
                f"was worked out again ({_seen_words(rec.get('seen_progress'))}).", "INFO", "6cb2eb")
        except Exception:
            pass
    _low_stock_after_review(applied, printer, job_id)
    resp = {"status": "confirmed", "applied": applied, "errors": errors}
    # Group 64 review (O3 / O4): the weighed lines and rows this Apply left
    # uncharged, said once each, and handed to the page for its toast.
    left_weighed = list(settled or []) + counted["left"]
    # Group 64 fix review 3 (TS1 / TP1) and 4 (US2 / US5): what of them the shortfall
    # counts (_left_in_ask: a line or row whose grams the ask holds), plus what earlier
    # Applies of this card named as left uncharged (`weighed_left_g`, carried).
    left_in_shortfall = round(float(rec.get("weighed_left_g") or 0)
                              + _left_in_ask(left_weighed, requested_keys), 2)
    if left_weighed:
        _say_left_weighed(printer, rec.get('filename'), rec.get('shortfall_of') or job_id, left_weighed, names)
        resp["left_weighed"] = left_weighed
        resp["settled_unsure"] = any(not l["known_order"] for l in left_weighed)
        if settled:
            resp["settled_held"] = True
    if left_weighed or left_in_shortfall > 0.005:
        # The page takes these off the shortfall it says "couldn't be applied" for
        # (an earlier Apply's too: they were said as left uncharged then; 0 when the
        # ask never counted the ones named now).
        resp["left_in_shortfall_g"] = left_in_shortfall
    if shortfall is not None:
        resp["shortfall_g"] = shortfall
        if residue_card is not None:
            resp["shortfall_card"] = residue_card["job_id"]
            # Group 64 fix review 3 (TP8): the new card's own grams, for the page's words.
            resp["shortfall_card_g"] = residue_card["total_grams"]
            _say_rest_card(printer, rec, residue_card)
        # Round 2 (R2): the grams no spool took, per head with the spools FCC saw
        # there (Derek: "a note about xx grams not being deducted from Spool X or
        # spool Y"); the heads nobody placed are said even beside a new card.
        say_rec, say_short = rec, shortfall
        if settled:
            # The settled lines' grams are said by their own line, above.
            gone = {str(l["line"]) for l in settled}
            say_rec = dict(rec, unresolved_usage={k: v for k, v in (rec.get("unresolved_usage") or {}).items()
                                                  if str(k) not in gone})
        if left_weighed or left_in_shortfall > 0.005:
            # Group 64 fix review 2 (CS4): every weighed line and row this Apply left is
            # said by _say_left_weighed's line, above, as uncharged on purpose; counted
            # here too, they were said a second time as grams no spool took. Fix review 3
            # (TS1 / TP1): only what the shortfall counts comes off it.
            say_short = round(max(0.0, shortfall - left_in_shortfall), 2)
        # (`clamped_g`: the grams picked spools couldn't take on a card from before 2026-12-28, not by toolhead.)
        _say_uncharged(printer, say_rec, say_short, residue_card,
                       clamped=round(float(rec.get("clamped_g") or 0) + sum(counted["rest"].values()), 2))
    return jsonify(resp)


def _weighed_lines_at_0(rec, lines):
    """Group 64 fix review 5 (VS2): an uncharged-grams card's figures once an Apply keeps
    it: each weighed line (Decision 1's cause) among `lines` that the Apply left unposted
    (the person's box at 0 g: a weighed line's spool is always picked, so only a 0 leaves
    it unposted; still in `rec`'s unresolved_usage, which the picks reduced) is filled in
    at 0 from now on. Redrawn at the print's grams, an unsure line's Apply as drawn charged
    them on top of a change the person had judged at 0 g. The rest as the card had them."""
    out = dict(rec.get("shortfall_prefill") or {})
    causes = rec.get("shortfall_causes") or {}
    unposted = {str(k) for k in (rec.get("unresolved_usage") or {})}
    for line in lines or {}:
        if str(line) in unposted and (causes.get(str(line)) or {}).get("why") == "weighed":
            out[str(line)] = 0.0
    return out


def _left_in_ask(left, keys):
    """Group 64 fix review 4 (US2 / US5): the grams of `left` (weighed lines and rows an
    Apply left uncharged, {line, sid, grams}) that an ask counts: its `keys`
    ("<line>:<spool>" for a row it posted, "<line>:*" for a line it held); every one when
    the ask kept no keys (a no_spool card's whole usage, or a record from before)."""
    total = 0.0
    for l in left or []:
        line, sid = str(l.get("line")), str(l.get("sid"))
        if keys is None or f"{line}:{sid}" in keys or f"{line}:*" in keys:
            try:
                total += float(l.get("grams") or 0)
            except (TypeError, ValueError):
                continue
    return round(total, 2)


def _weighed_lines_left(rec, lines):
    """[{line, sid, grams, known_order}] for a shortfall card's weighed lines among
    `lines` ({line: grams}), from its causes (Decision 1)."""
    causes = rec.get("shortfall_causes") or {}
    out = []
    for line, grams in sorted((lines or {}).items(), key=lambda kv: str(kv[0])):
        cause = causes.get(str(line)) or {}
        if cause.get("why") != "weighed":
            continue
        try:
            g = round(float(grams or 0), 2)
        except (TypeError, ValueError):
            g = 0.0
        entry = {"line": str(line), "sid": cause.get("sid"), "grams": g,
                 "known_order": bool(cause.get("known_order"))}
        # Group 65 fix review 3 (RX2): a weighing while FCC couldn't see the print, said as one.
        entry.update({k: True for k in ("unseen", "seen", "during") if cause.get(k)})
        out.append(entry)
    return out


def _kept_card_words(total, kept_weighed):
    """Group 64 fix review (FS2): what a kept uncharged-grams card still holds, its
    weighed lines (Decision 1's, from _weighed_lines_left) apart from the grams no
    spool took: "2.00g still have no spool — pick another in 🛑 Review, or Discard;
    12.40g on #200, weighed after the print ended, stay on the card: Apply again to
    leave them uncharged, or Discard"."""
    weighed_g = round(sum(float(l.get("grams") or 0) for l in kept_weighed or []), 2)
    other_g = round(float(total or 0) - weighed_g, 2)
    parts = []
    if other_g > 0.05 or not kept_weighed:
        parts.append(f"{other_g:.2f}g still have no spool — pick another in 🛑 Review, or Discard")
    if kept_weighed:
        # Group 65 fix review 4 (RY3): each kind in its own words, as _say_left_weighed says
        # them: a weighing FCC can place after the print or after it last saw the print, a
        # change it can't place, a weighing while it couldn't see the print. One kind keeps
        # Group 64's words.
        def _kind(line):
            if line.get("known_order"):
                return "seen" if line.get("seen") else "known"
            return next((k for k in ("unseen", "during") if line.get(k)), "unsure")
        kinds = (("known", "weighed after the print ended"),
                 ("seen", "weighed after FCC last saw the print"),
                 ("unsure", "whose weight changed after the print ended"),
                 ("during", "whose weight changed during the print"),
                 ("unseen", "weighed while FCC couldn't see the print"))
        clauses = []
        for kind, said in kinds:
            group = [l for l in kept_weighed if _kind(l) == kind]
            if group:
                grams = round(sum(float(l.get("grams") or 0) for l in group), 2)
                who = _and_list(f"#{l.get('sid')}" for l in group)
                clauses.append(f"{grams:.2f}g on {who}, {said}")
        if all(l.get("known_order") for l in kept_weighed):
            tail = "Apply again to leave them uncharged, or Discard"
        else:
            tail = "check them, then Apply again or Discard"
        parts.append(f"{', and '.join(clauses)}, stay on the card: {tail}")
    return "; ".join(parts)


def _settle_with_picks(rec, left, drained, data):
    """Group 64 review (O3): the weighed lines an Apply with picks leaves, to settle,
    when its page sent `settle_held` (every line it left without a pick is a weighed
    line at 0 g) and every line left is one (no spool's clamp left grams on a picked
    line). [] otherwise: the card is kept as before."""
    if data.get("settle_held") is not True or not left or drained:
        return []
    out = _weighed_lines_left(rec, left)
    return out if len(out) == len(left) else []


def _charged_row_sids(charges, asked):
    """Group 65 fix review 3 (RX6): the card's own rows an Apply charged, as str sids: the
    row each pick names (a redirect keeps its row), else the rows its updates posted."""
    if isinstance(charges, list):
        out = set()
        for c in charges:
            if not isinstance(c, dict) or c.get("row") is None:
                continue
            try:
                if math.isfinite(float(c.get("grams") or 0)) and float(c.get("grams") or 0) > 0:
                    out.add(str(int(c["row"])))
            except (TypeError, ValueError, OverflowError):
                continue
        return out
    return {str(s) for s in asked or {}}


# What FCC knows of a weighing: a mark has these, and what is left uncharged for one is said by them.
_MARK_KINDS = ("known_order", "unseen", "seen", "during", "left")


def _left_entry(row, grams, mark):
    """{line, sid, grams, known_order, …}: grams left uncharged on purpose on a card's row, by the row's weighed
    `mark` (Decision 1)."""
    return {"line": str(_norm_pos(row.get("position"))), "sid": row.get("sid"), "grams": round(float(grams or 0), 2),
            "known_order": bool(mark.get("known_order")), **{k: True for k in _MARK_KINDS[1:] if mark.get(k)}}


def _left_rows(rows, take_rest=None):
    """Group 64 review (O4): [_left_entry] for a card's rows marked weighed that an Apply leaves at the 0 g filled in,
    or emptied. The scale has all that such a row shows: its own, and what was typed off it at the first Apply, or above it
    while it waited, as far as other spools left that (`take_rest`, _count_apply's). Grams typed down on it before are said
    by the mark it had then."""
    out = []
    for r in rows or []:
        own, shown = _row_own(r), float(r.get("grams") or 0)
        if take_rest and shown > own:
            own += shown - own - take_rest(shown - own, str(_norm_pos(r.get("position"))))
        part = min(shown, own) if r.get("taken_off") else own
        out.append(_left_entry(r, part, r.get("weighed") or {}))
        if own - part > 0.005:
            out.append(_left_entry(r, own - part, r["taken_off"]))
    return out


def _keep_in_ask(card, lines=(), rows=()):
    """What waits on a card is still in its ask (`requested_keys`): a line a spool couldn't take all of, for any
    spool picked for it now, and a row an Apply sent to another spool. Their grams left on purpose later were
    said a second time, as charged to no spool."""
    if card.get("requested_keys") is not None:
        card["requested_keys"] = sorted({*card["requested_keys"], *(f"{_norm_pos(l)}:*" for l in lines),
                                         *(f"{_norm_pos(r.get('position'))}:{r.get('sid')}" for r in rows)})


def _say_left_weighed(printer, filename, job_ref, left, names=None):
    """Decision 1: one Activity Log line for the weighed spools whose grams an Apply
    left uncharged (Group 64 review, O3 / O4), worded by what FCC knows: weighed on
    FCC after the print ended, or a change FCC couldn't place in time (left as the
    person set it). Never raises."""
    try:
        known = [l for l in left or [] if l.get("known_order") and not (l.get("seen") or l.get("left"))]
        off = [l for l in left or [] if l.get("left")]
        seen = [l for l in left or [] if l.get("known_order") and l.get("seen")]
        unseen = [l for l in left or [] if not l.get("known_order") and l.get("unseen")]
        during = [l for l in left or [] if l.get("during")]
        unsure = [l for l in left or [] if not (l.get("known_order") or l.get("unseen") or l.get("during"))]
        # FCC's own words, never outside text (`why` in this file is outside text,
        # escaped: test_deduct_accuracy_56's canary). Group 65 fix review 2 (RE1): a spool
        # weighed while FCC couldn't see the print is said as that; fix review 3 (RX4), one
        # weighed after FCC last saw the print, every gram left printed before that.
        for group, words in (
                (known, "weighed after the print ended, the scale counted it"),
                (off, "the scale counted what " + ("they had printed when they were weighed" if len(off) > 1
                                                   else "it had printed when it was weighed")),
                (seen, "weighed after FCC last saw the print, the scale counted what it printed by then"),
                (unseen, "weighed while FCC couldn't see the print, so FCC couldn't tell whether the "
                         "scale counted it: left as set on the card"),
                (during, "its weight changed during the print, and FCC couldn't tell how much of it the "
                         "scale counted: left as set on the card"),
                (unsure, "its weight changed after the print ended, and FCC couldn't tell whether the "
                         "scale counted it: left as set on the card")):
            if not group:
                continue
            grams = round(sum(float(l.get("grams") or 0) for l in group), 2)
            who = _named(_and_list(dict.fromkeys(f"#{l.get('sid')}" for l in group)), names)
            state.add_log_entry(
                f"✔️ {printer}: left {grams:.2f}g of '{_esc(filename)}' uncharged on {who} "
                f"(job {_esc(job_ref)}): {words}.", "INFO")
    except Exception as e:
        state.logger.debug(f"left-weighed line skipped for {printer}: {e}")


def _low_stock_after_review(applied, printer, job_id):
    """Group 49.2b: a 🛑 Review Apply's charges that took a filament under the
    low-stock line (or out) log the same one warning as an automatic deduct
    (_record_applied_deduct). Called after the charges landed (and, on a full
    Apply, after the ledger write); stock_report runs it off-thread and wrapped,
    so it never raises into, delays or changes the Apply."""
    try:
        stock_report.check_after_deduct(applied)
    except Exception as e:
        state.logger.debug(f"49.2b low-stock check skipped for {printer} job {job_id} (review): {e}")


@app.route('/api/cancel_deduct/dismiss', methods=['POST'])
def api_cancel_deduct_dismiss():
    """Dismiss a pending cancel review without deducting. Body:
    {printer_name, job_id}. Records the ledger (so it can't re-surface) and pops
    the pending record. A card an earlier Apply kept says what that charged
    (`charged_before_g`), and what its spools couldn't take gets its own card
    (_open_rest_card), as from its last Apply."""
    data = request.json or {}
    printer = data.get('printer_name')
    job_id = data.get('job_id')
    if not printer or job_id is None:
        return jsonify({"status": "error", "msg": "missing printer_name/job_id"}), 400
    rec = cancel_review_store.pop_pending(printer, job_id)
    if rec is None:
        return jsonify({"status": "already_handled"})
    # A retried or kept card may already have charged part of the job (43.2):
    # the entry records that, not 0.
    before, card = round(float(rec.get('applied_g') or 0), 2), None
    if before > 0 and rec.get("kind") != "shortfall" and not print_deduct_ledger._is_blank_job(job_id):
        card = _open_rest_card(printer, job_id, rec, *_carried_rest(rec))
    # All that was asked for and charged to nobody, but for the new card's grams and those left on purpose: an earlier Apply
    # may have left some that are on no line of the card any more. What was typed above the card's figures makes up for none.
    # A row marked weighed counts as if an Apply left it at 0 g: with all the grams it shows, whatever was typed for it.
    over = sum(e["grams"] for e in _join_row_grams(rec.get("rows_over"))) + sum(_add_grams(rec.get("overplaced")).values())
    ask = _count_apply(rec, [], _add_grams(rec.get("typed_off")), {}, {}, [
        r for r in rec.get("spools") or [] if isinstance(r, dict) and r.get("weighed")],
        float(rec.get("requested_total") or 0))["ask"]
    stays = round(ask - (before - over) - float(rec.get("weighed_left_g") or 0) - (card["total_grams"] if card else 0.0), 2)
    print_deduct_ledger.record_deduct(
        printer, job_id, filename=rec.get('filename'), scale=rec.get('progress'),
        grams=before, dismissed=True, **_given(shortfall=card and card["total_grams"]))
    if rec.get("kind") == "shortfall":
        state.add_log_entry(
            f"🚫 Dismissed the uncharged-grams review for {printer} (job {rec.get('shortfall_of')}): "
            f"{float(rec.get('total_grams') or 0) if rec.get('requested_total') is None else max(0.0, stays):.2f}g "
            f"of '{_esc(rec.get('filename'))}' stay uncharged.",
            "INFO")
    else:
        state.add_log_entry(
            f"🚫 Dismissed cancel-deduct review for {printer} (job {job_id}) — "
            f"no weight deducted." if before <= 0 else
            f"🚫 Dismissed cancel-deduct review for {printer} (job {job_id}): nothing more was deducted. An "
            f"earlier Apply had charged {before:.2f}g{f'; {stays:.2f}g of the print stay uncharged' if stays > 0.05 else ''}.",
            "INFO")
        if card:
            _say_rest_card(printer, rec, card)
    return jsonify({"status": "dismissed", **_given(
        charged_before_g=before if before > 0 and rec.get("kind") != "shortfall" else None,
        shortfall_card=card and card["job_id"], shortfall_card_g=card and card["total_grams"])})
