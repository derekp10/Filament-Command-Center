---
paths:
  - "inventory-hub/logic.py"
---
# What a move, an eject and Undo write

The engine in logic.py: each branch's write, what it refuses, and how Undo puts it back.

## Writes: Delete location

| `routes_locations.py` | `/api/locations` DELETE cascade (Group 41.3) |

Refused first, writing nothing: a location that still contains other locations (any type, by `parent_id`; "LR still contains … — move or delete them first"), a Printer with heads (the 2026-09-29 hotfix), an id with no locations.json row, and the Unassigned / Unknown lists. A non-toolhead delete reads STRICTLY, never touches a spool loaded on a head (`skipped_loaded`), clears a deployed spool's trail only when it names exactly this row (`trails_cleared`), unassigns the rest with `container_slot` / `physical_source` / `physical_source_slot` cleared (only spools filed on the row itself, never the matcher's prefix hits, for every type), and keeps the row on ANY failed write (502 + ERROR lines). The toolhead cascade (`logic.perform_toolhead_delete_cascade`: a spool on the head goes to Unassigned with its trail cleared, one only deployed to it keeps its place and loses the trail, and each refusal goes into its `errors` with `LAST_SPOOLMAN_ERROR`) reads strictly too and keeps the row when it reports errors (its locations.json edits are never saved).

Both branch on the save's result, and a 502/500 names what had already landed (`_not_deleted`: "Already unassigned: #58."). A locations file FCC couldn't read refuses the delete first, 502, nothing read or written (the review of Group 67, A4).

## Writes: Return, from the Quick-Swap grid

| `routes_bindings.py` | `/api/quickswap/return` (Group 40.6) |

`perform_smart_move` with `auto_deploy=False`, Group 39.2's `confirmed_toolheads` and `stale_confirm_refusal`; boxes are read strictly (a blip answers `return_failed`). `dry_run: true` writes nothing and answers `return_plan` (box, the exact slot or `null`, `source`, `note`, `occupancy`, plus `options` / `recommended` when a choice is needed). Without `slot`: the recorded slot while free, else the only free slot feeding the head when no single-slot box is attached to it (Derek's answer 6: "one tap when the answer is obvious"; `source: feed_slot`), is one tap; anything else answers `return_choose_slot` (200, nothing written: the return-mode picker, one box, D5's recommendation). With `slot` (+ `box`; a number, or `"none"`): checked against a strict read through the one slot rule; a gone or claimed slot answers `return_slot_taken` (409, fresh `options`); a multi-slot box's slot goes to the engine as `picked_slot` (never an Overwrite), `"none"` as `unslotted=True` (step 3 picks no slot). `expected_spool` that isn't the head's resident answers `return_spool_mismatch` (409).

A recorded single-slot box keeps slot 1, or no slot with a WARNING. Every new action carries the 29.B3 keys; the log and toast say "LR-MDB-1 slot 2" or "(no slot)", never `SLOT:null`. The DEPLOYED card's ↩️ is this Return (`window.returnDeployedSpool`, `expected_spool`); for a stale trail (its `deployed_to` isn't a head) it calls `doAssign(<the spool's own box>, id, null, null, {autoDeploy: false, pickedSlot})`, the slot kept only while free, never an Overwrite (Group 40 review, R1: it used to name the VIEW's id and an explicit slot, which in a Room view unseated slot N of every box).

**Review fixes (R2–R5):** `return_choose_slot` also carries `error` / `msg` / `stale_page`, so a page loaded before 40.6 toasts "…reload the page (Ctrl+F5) to choose a slot"; a recorded single-slot box goes through the engine's own single-slot pick (`target_slot=None`: slot 1 only while free, a WARNING when the confirm's slot was taken meanwhile); a Dryer Box with no slot count (blank Max Spools) keeps the pre-40.6 rule (its recorded slot while free, else no slot), is never offered in the chooser, and as a head's only feed answers `return_no_binding` with "set its Max Spools"; with `expected_spool` naming one of a doubled head's two spools, Return acts on that spool and the other stays (note + WARNING), and without it `return_ambiguous` stands.

## Writes: Eject All

| `routes_scan.py` | `/api/manage_contents` `clear_location` (Eject All, Group 41.1/41.2) |

Refuses first, from locations.json + the printer map only (`logic.eject_all_block_reason`): a Room (or a "Virtual Room / Zone", or a dash-less row with no Type, which the UI shows as "(Room)"), a Printer row that is not itself a head (incl. one with no heads yet), an id with no locations.json row, and the Unassigned / Unknown lists; WARNING log, `blocked_reason`, no read or write. `check_only: true` answers that check alone (the browser asks before "Nuke all?"). A run reads STRICTLY (an unreadable location ejects nothing, ERROR log), never sweeps a spool loaded on a head from another view (`skipped_loaded`), skips slotted spools (`skipped_slotted`), and branches on each `perform_smart_eject` answer: `ejected` / `needs_unassign` (one batch prompt; the Yes sends `confirmed_unassign_ids`) / `failed`. `success` only when nothing failed or waits; one summary log line.

## Writes: a move, the spool already in the slot

| `logic.py` | `_perform_smart_move_impl` — unseat existing slot occupant |

Read-merge-write reference impl; logs failure. The slot is read STRICTLY, and a failed read or a rejected unseat records a `failures` entry for the incoming spool and writes nothing for it, so two spools never claim one slot (Group 41.6). A ghost listed in the slot (a spool deployed FROM it) is never "unseated": clearing its own `container_slot` never freed the slot. Only a spool filed AT the target is unseated: a Room's read lists its boxes' spools by prefix, and a slot move onto a Room unseated slot N of every box in it (Group 40 review, R1). A head named with a slot skips the block (Smart Load already emptied it), and the auto-slot pick reads the box strictly too (Group 41 review). A slotless single spool into a single-slot box takes slot "1" (Group 42.2).

A slot the engine picked (Group 40.0e, step 3, or a replay's `picked_slot`) never unseats anyone: if another spool took it during the printer probe, the incoming spool is refused with nothing written (a single-slot box takes it unslotted instead), and a pick that feeds the head the spool is leaving stores it there without loading it back. Slots are compared in one form (`logic._norm_slot`). A replayed `picked_slot` the box no longer has (its Max Spools lowered) is refused the same way ("LR-MDB-1 has no slot 9 any more"), and when the move asked no printer the race refusal says "meanwhile", not "while FCC was checking the printer" (Group 40.3). With no chain to swap it out (a store, an unbound slot, or a slot bound to something that isn't a head), a slot whose own spool is deployed refuses another spool, with nothing written ("LR-MDB-1 slot 1 still holds #5, loaded on XL-1"; `blocked_reason: slot_claimed` when it refused every spool, as at the question path's same refusal, Group 51.3); a load refuses only a claimant on another head, never a stale trail (a spool on no head).

**Swap option C (Derek, 2026-10-15):** with `swap_out` (a door's `swap: true`, read by `logic.swap_requested`: the Location Manager grid's Swap and the slot picker's), a stored occupant is not left in the box with no slot: `_swap_out_write` files it where `_swap_out_place` says (the free slot or single-slot box it sat in before, never bumping a spool and never the slot it leaves; else the plain place behind it; else Unassigned), it joins the END of the scan buffer (`to_buffer` entries carry `filed_to`), and the undo record's `displaced` puts it back. A swap-out that can't be read or written refuses the incoming spool, as a failed unseat does. Overwrite (no `swap`) is unchanged. The grid words its choice from the slot's spool, as the picker does (Group 40 review): a DEPLOYED card on the slot's own head offers one "Swap it out" (it comes off into the buffer either way), one on another head offers nothing (the engine refuses it), a stale record "Put it in slot N", and a stored spool's Swap says it may end Unassigned (no record from before Swap option C).

## Writes: a move onto a toolhead

| `logic.py` | `_perform_smart_move_impl` — toolhead branch |

Activity log on failure with Spoolman body.

**An archived spool is never left archived on a head (Group 51 review, engine-1; Derek's rule, 2026-10-20):** every reader of a head lists only spools in stock, so step 4 reads each moving spool's record on every head move (a `True` confirm included). Spools are archived because they hit 0 g, rarely by hand, so one whose record still has at least `logic.UNARCHIVE_ON_LOAD_MIN_G` (1 g; `logic._filament_left_g`: Spoolman's `remaining_weight`, else the effective capacity minus used) is un-archived by the head write itself, in whichever branch writes the head (the PRINTER one, and the GENERIC one for a Tool Head row no printer's `toolheads[]` lists; `_move_write(..., unarchive=True)`: `archived: False` in the same PATCH, its `fcc_pre_archive_location` note used up, a WARNING line "#57 was archived with 300 g left on its record: FCC un-archived it to load it onto XL-1", and `unarchived: [{id, left_g, head}]` in the answer, the chain's included; `window.noteUnarchived`, called by `takeIntoBuffer` and the Quick-Swap tap, toasts it at 7 s).

One at 0 g or with no known weight is refused with nothing written (`blocked_reason: archived`, "… no filament left on its record (0 g) … weigh it back into stock first"), and so is any archived spool with `keep_archived` ("untick Archived to load it"; the chained deploy gets it too). In the wizard the form's Archived box decides (2026-10-20 review): a Save that leaves the spool archived (ticked, or weighed to empty) moves with `keep_archived` and as a store, a new spool created archived likewise (`_created_archived`), a Save that archives a spool on a head with no move takes it off the head first (`_take_archived_off(..., moving=False)`), and every edit answer carries `archived_now`, from which the page sets its Archived box (a box left ticked after a refill re-archived the spool ON its head at the next Save). Into a bound slot the box write stores it and the chain loads it or says why not in `auto_deploy_skipped`. Undo puts the spool back but leaves it in stock.

The trail comes from `_ghost_trail_from`: a toolhead, or `UNKNOWN` (Group 58: it is the lost list, not a home), is NEVER written as `physical_source`, and the 13.6 reverse-binding never claims an occupied slot (2026-09-12). All three branches write through `_move_write`: a write that reports failure is re-read and counts as landed when the spool sits at the target with the slot and trail it set (`update_spool`'s timeout is a READ timeout; Group 41 review), WARNING log. A move's write carries no weight, so it never un-archives a spool archived by hand (Group 51.1), except a load onto a head (step 4's rule above). After any landed write off a head, the spool's own single-slot box is released (42.1); head to head, a single-slot box trail is kept and the box attaches to the new head (42.6).

Several spools onto a single-occupancy target are refused before any read (`blocked_reason: single_occupancy`, 42.3a), and so is any spool onto a Printer row that is not itself a head, XL, RCOI or one with no toolheads yet (`blocked_reason: printer_row`, `logic.printer_row_refusal` names its heads, Group 40.0a; Bulk Move refuses it the same way, item H). The 13.6 reverse-binding records a feed slot as a source-less spool's home only when exactly ONE free multi-slot slot feeds the head (`logic._free_feed_slots`: strict reads, the one slot rule; an unreadable box records nothing) and answers it as `recorded_source`, which the scan toast names (Group 40.0d).

`record_source` (Group 40.5, the Printer picker's answer): `''` records nothing, `{box, slot}` exactly that slot (validated strictly at step 4: a multi-slot box's slot feeding this head that no other spool holds, else `blocked_reason: record_source` with nothing written; re-checked at the write, which records nothing if the slot was taken meanwhile); a spool arriving from somewhere keeps its trail and the answer says `record_source_ignored` and names the trail kept (`record_source_kept`), which both toasts show ("its home stays PM-DB-2"). `_ghost_trail_from` gives a spool with no `container_slot` the slot `''`, never None (2026-10-21).

## Writes: a move into a dryer box

| `logic.py` | `_perform_smart_move_impl` — dryer branch |

Activity log on failure. Clears the trail by writing `""` — a `pop()`ed key is KEPT by the extras merge, so pop never cleared it.

## Writes: a move anywhere else

| `logic.py` | `_perform_smart_move_impl` — generic branch |

Activity log on failure. Same `""` rule as the dryer branch. A hand move into `UNKNOWN` blanks `fcc_pre_audit_location` (Group 58), so a note at Unknown is only ever an audit's.

## Writes: a load takes the toolhead's old spool off

| `logic.py` | `_perform_smart_move_impl` — Smart Load resident unload (via `perform_smart_eject`) |

Only a spool whose OWN record is on the head; forwards `confirm_active_print` + `homeless_destination` (the printer's Room, else Unassigned). Only `is True` counts — anything else refuses the whole move (`status: error` + `failures`, ERROR log). Callers must read `failures`, not just `status` (`logic.smart_move_failure`). The resident list is read STRICTLY before the confirm (Group 39.7): an unreadable list refuses the move before any write. The moving spools' own records are read there too (39.4), so a spool leaving a printing head is asked about (role `source`); an unreadable one fails closed.

**The same-slot swap (Group 40.2; Derek, 2026-10-15):** the auto-deploy chain passes `swap_slot=(box, slot)`, and a resident whose trail is exactly that slot goes to the scan buffer (`to_buffer=True`), not "home" into the slot the new spool now holds: appended to the END of `state.GLOBAL_BUFFER` and answered as `to_buffer` (buffer entries + `off_head`, and `filed_to`: Swap option C files it back where it sat before that slot), which every browser move door adds with ONE buffer save through `window.takeIntoBuffer` (`test_door_to_buffer_canary.py`).

## Writes: Eject, back to where it came from

| `logic.py` | `perform_smart_eject` — return-home |

Activity log on failure. A toolhead-valued saved source is treated as stale, and so is `UNKNOWN` (Group 58, for trails already written). The spool's OWN single-slot box is released only AFTER the write lands (Group 42.1; it used to unbind every single-slot box on the head). One Activity Log sentence says where it went and which box let go, and `report` (42.5a) carries the same for the eject toast. Out of a single-slot box, a spool with a `fcc_pre_box_location` note goes back there (its slot while free) with no unassign prompt (42.6). Where the spool goes is decided by `_eject_destination` (pure, Group 39.6), which the eject route also runs to ask "printing" + "no saved home" in one prompt.

`to_buffer=True` (Group 40.2, Smart Load's same-slot swap only) skips all of that: with `swapped_from` (the slot it is swapped out of) it is filed by `_swap_out_place` (Swap option C, "one rule" with the grid's Swap: where it sat before that slot, else Unassigned), every trail key cleared, `report["buffer"]` + `report["filed"]`, a "into the scan buffer" sentence naming where FCC filed it; the caller buffers it. Going back into the box it was deployed from (a single-slot box, or its multi-slot slot), the note rides along; back to its noted place out of a single-slot box, the note becomes the plain place behind it when that place is a box, and is used up when it is the plain place itself (Group 40 review, engine-1). The plain place behind '>' is used only while it still is one (`logic._is_plain_place`: a row that isn't a head, printer, room or dryer box): a deleted cart or a hand-edited note falls back to Claude's call 21 here and to Unassigned in a Swap (engine-2).

## Writes: Eject, with nowhere saved

| `logic.py` | `perform_smart_eject` — relocate |

Activity log on failure. `homeless_destination` (caller-decided, e.g. Smart Load) skips the protected-unassign prompt. A spool with no saved home goes to Unassigned after that prompt, never up to its Room (Group 41.8, Derek's Q1); a Room-valued trail is still a saved home. ⚠️ Every refusal it returns is truthy — test `is True`.

## Writes: Force unassign

| `logic.py` | `perform_force_unassign` |

Activity log on failure. Releases the spool's own single-slot box when it leaves a head (42.1) and uses up its `fcc_pre_box_location` note (42.6). Not after a weigh to empty any more (Groups 63.2 / 63.4: the save takes the spool off itself); Force Location to Unassigned and every other person's unassign still run it.

## Writes: Undo Last Move

| `logic.py` | `perform_undo` — move + Smart-Load-ejection restore |

Restores `location` + `SYSTEM_MANAGED_EXTRAS` via read-merge-write; ERROR log per rejection. An ejected resident goes back onto a single-occupancy head only if the strict read shows it empty; otherwise ERROR + `success: False`.

**Undo Last Move (Group 41.4):** `/api/undo` answers first with the question naming the move (`logic.describe_undo`), the record's number (`_push_undo` numbers every record) and any printing head it would change (D6; the Yes carries `confirmed_toolheads`), writing nothing. The heads it names are where each spool is NOW (read from Spoolman, so an auto-deploy's head is included; an unreadable spool asks nothing) plus the heads it puts spools back on. The Yes must quote `undo_id` (process-unique: `<boot token>-<n>`; a different record on top, or no id, is refused); refused while a bulk move is armed or an audit runs, and a body-less POST (a page older than 41.4) is answered with a WARNING to reload. Only restores that land are reported and logged ("↩️ Undo: #57 is back in LR-MDB-1 slot 2 (it had been moved to XL-2)"); any failure answers `success: False` with an ERROR "Undo partly failed" line.

The page gives it 120 s (`window.fetchT`, Group 58: a large park's Undo is FCC's slowest request), and no answer to the Yes says it may not have finished, with a log line, before a second press can ask about what it hasn't reached. No answer to the first press, which only asks and writes nothing, says "FCC didn't answer, so nothing was undone. Try again in a moment." (7 s, a log line; Group 58 re-review). A move records only the spools whose writes landed, and nothing at all when none did. A moved spool goes back onto a single-occupancy head only if a strict read shows it free (42.3b, I5-10); undoing a PolyDryer deploy releases the box, and undoing a move off the head re-attaches it. A spool the move swapped into the scan buffer (the record's `buffered`, Group 40.2) leaves `state.GLOBAL_BUFFER` once its restore lands; the answer's `unbuffered` lets the page drop it on screen without a save. A stored spool a Swap took out (the record's `displaced`, Swap option C) goes back into its slot after the other restores, only while a strict read shows no other spool claims it; the question names it too.

**What it couldn't put back waits (Group 69.2):** every spool with a snapshot is read right before its restore (`logic._undo_read`) and written through `_move_write` (a write that reported failure and landed counts, with no retry); a legacy record with no snapshot still restores its location alone. A spool Spoolman answers 404 for is dropped and named ("#57 is no longer in Spoolman.", in the question and the answer's `dropped`; with nothing else left the question offers to clear the record), never blocking Undo for good.

Since Group 69's review a record keeps each spool's `registered` time and whether it was archived (`idents`, `logic._undo_ident`, from the read the move already made; a retry copy keeps its spools'): a number a newer spool has now is dropped the same way ("#300 is no longer in Spoolman (its number is a newer spool's now)."; A1: dev's and prod's Spoolman give a deleted highest id to the next spool made, and Undo moved that spool, its slot claim overwritten), and a spool archived since the move is left where it is and named ("#42 was archived after the move, so Undo leaves it where it is.", in the question, and in the answer's `left_alone` for the 7 s toast; A2: it was written back onto its head still archived, where every reader lists spools in stock, its archive note wiped). A record with no `idents` is read as before.

Since the check of the review's fixes (U1 to U3): a spool the move's own load un-archived (the head write's, or the chain's) is recorded as in stock after the move, so one archived again since (run empty on that head) is left alone too; a spool archived now that is due back onto a head is never written there, whenever it was archived: Undo leaves it where it is and says so ("#5 is archived, so Undo leaves it where it is instead of putting it back on XL-1.", in the question and in `left_alone`; with nothing else left, "Undo: #5 is archived and can't go back on XL-1, so nothing from this move can go back. Clear it from Undo?"), while one archived before the move still goes back to a place that isn't a head; and the question names the spools its Yes puts back (`restore`), which the page sends with the Yes: a Yes whose record would now put back a spool its question didn't offer (one weighed back into stock under "Clear it from Undo?") is asked again, nothing written, with an INFO line (a Yes with no `restore`, an older page's, is unchecked).

On dev's real Spoolman, `tests/test_undo_real_69_2.py` (integration) moves throwaway spools and undoes them: one goes back, one archived after its move stays, and one whose number Spoolman gave to the next spool made is left alone. Its answer, the page's 7 s toast, says each reason in words, two that read alike once (`logic._undo_why_words`: a place that couldn't be read without requests' words after it, a write's error as `refusal_words` says it; A5: requests' text put Spoolman's address in the toast), and its ERROR line keeps the full text.

A spool that can't be read, a one-spool head or slot that can't be read, a write that failed and isn't proved landed, and a spool whose head or slot is held by a spool of this record that is itself waiting (Smart Load's resident behind its incoming spool, a Swap's taken-out spool behind the spool in its slot: "XL-2 holds #57, which has to go back first") go back on the stack in a copy of the record holding only them (each group filtered to them, the same id, in the record's own place, under a move that landed meanwhile), and the words say to press again (`retry`; one helper words it for both kinds of record, `logic._undo_failed_words`). A head or slot any other spool holds is final, as before, so it buries no older record.

**An outage costs two reads (Group 69.3):** after `logic.UNDO_UNANSWERED_CUTOFF` (2) spool reads in a row with no answer, the rest of that request's spools count as unreadable without a read (any answer, a 5xx too, starts the count again; one count per thread, started afresh by the question and by the Yes), so a 30-spool Undo in an outage answers in seconds, not most of the page's 120 s. Pinned by `tests/test_audit_undo_58.py`, `tests/test_undo_last_move_41_4.py`, `tests/test_swap_option_c.py` and `tests/test_audit_file_extras_58.py`.
