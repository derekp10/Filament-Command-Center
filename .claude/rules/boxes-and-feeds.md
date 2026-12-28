---
paths:
  - "inventory-hub/routes_bindings.py"
  - "inventory-hub/static/js/modules/inv_loc_mgr.js"
  - "inventory-hub/static/js/modules/inv_quickswap.js"
---
# Dryer boxes and what their slots feed

Which toolhead a box's slot feeds, the Feeds section, single-spool dryers, the Quick-Swap grid.

## Where a feed is kept

**Storage**: per-slot, on each Dryer Box record in `inventory-hub/locations.json` under `extra.slot_targets` — a dict keyed by slot number (string), values are Toolhead / MMU Slot / No MMU Direct Load LocationIDs, or absent = unassigned (staging/drying).

Example:
```json
{ "LocationID": "PM-DB-XL-L", "Type": "Dryer Box", "Max Spools": "4",
  "extra": { "slot_targets": { "1": "XL-1", "2": "XL-2", "3": "XL-3" } } }
```

Slot 4 is absent → staging only. Split boxes (one box per printer side) are first-class; the model has no `default_printer` concept.

## Read feeds through the one reader

**Read bindings through the one guarded reader**, `locations_db.bindings_from_row(row)`: a non-dict row or `extra` degrades to `{}`, and every falsy or blank target means unbound (a stringified `false` once made auto-deploy target a location named "FALSE"). A writer that must write `extra` back guards it with `isinstance(extra, dict)` and replaces a non-dict one. A source canary in `tests/test_slot_targets_reader_migration.py` fails on the unguarded `(row.get('extra') or {}).get('slot_targets')` pattern in `logic.py`, `routes_bindings.py`, `locations_db.py` and `placement.py` (2026-10-13; `placement.py` since Group 40.1).

## The Feeds section, and saving it

**Editing UI**: Location Manager → open a Dryer Box → "🔗 Slot → Toolhead Feeds" collapsible section. Each slot's box is a searchable list of the toolheads by printer, which keeps the row the arrows light in sight; Enter takes the lit row, else the toolhead whose whole ID was typed, else the first match, and leaves a box nobody typed in as it was (Group 71's review: it took "— None", and the next Save cleared the slot's feed); however the list closes, the box says the toolhead its slot has, the one a Save sends (`tests/test_place_window_text_71.py`). Leaving the box (a Tab, or a press elsewhere, 💾 Save's too) takes the row the arrows lit, or what was typed when it is a toolhead's whole ID or matches one alone, else keeps the slot's (2026-12-27: "xl-5" typed, then Save, saved the old one and said Saved); Escape keeps it always, and a label scanned there goes to the scan path.

**The section shows, and saves, only feeds FCC read (2026-12-27, `_feedsRead`).** It is emptied as another box's window opens; until that box's feeds and the printers' toolheads are read, both afresh, it says what couldn't be read, with ↻ Try again, and Save and the slot order are off (a failed read drew every slot "— None" and a late one left the last box's feeds, and Save wrote those). A feed to a toolhead that is gone (`locations_db.NO_SUCH_FEED`) is shown by its ID and kept, with a warning; only a new one is refused, so it holds up no other slot of its box. Every slot that feeds something is drawn, one past the page's own count of slots too (its Max Spools changed elsewhere): a Save clears each slot it doesn't send. A box has one Save out at a time, and opened again meanwhile it reads its feeds once that is answered; the answer is said under the button only while the section it was pressed in is up, its toasts name the box, and the server answers from what it saved (`locations_db.fed_slots`), never from a second read.

Pinned by `tests/test_feeds_read_page.py` and `tests/test_feeds_read_routes.py`. Its Save PUTs the bindings, then the slot order (Group 38.6a). A refused slot order, or one that got no answer, keeps the cached order and says why under what the bindings save said (`#feeds-status`) and in a 7 s toast; the server writes each refusal as one escaped WARNING Activity Log line in words (`locations_db.set_dryer_box_slot_order`; a locations file FCC couldn't read is never "no such location"), and the Feeds save's own toasts are 7 s. With no answer the slot order and the feeds each say FCC can't tell whether they were saved, and to save again (a Save sends the whole order and every slot's feed), never "wasn't saved" (the review of Group 67, B5); the page's log lines escape the place id (B3: the Activity Log draws them as HTML), as the slot picker's do (Group 67.3: a refused slot order was silent, and looked applied until a reload). Pinned by `tests/test_slot_order_words_67_3.py` and `tests/test_slot_order_page_67_3_js.py`.

## Single-spool boxes (a PolyDryer)

**Single-slot boxes (a PolyDryer; Group 20.2, made spool-keyed by Group 42).** A Dryer Box with `Max Spools` `1` ("0" also counts; a blank isn't managed) is lifecycle-driven: its slot `1` binding records the head ITS OWN spool is loaded on, not a feed. It attaches when that spool deploys from it, follows the spool head to head (Derek's Q-A; only from the head it is attached to, never taking it off another head: `attach_single_slot_box_to_toolhead(..., steal=False)`), and lets go only when that spool leaves the head by any path, keyed on the leaving spool's trail through `locations_db.detach_single_slot_box`: eject, Return, any move and force-unassign (`logic._release_single_slot_box`), a wizard or `/api/spool/update` location edit (`logic.release_box_after_direct_write`), and the archive edge of a print to 0 g (`spoolman_api._release_box_on_archive`, also after a PATCH that landed but timed out). Undo re-attaches only the box the undone move released (the record's `released` / `ejection_released`). Ejecting a different spool from the head no longer unbinds it.

It never auto-deploys, is never a stranger's 13.6 home, and Return's fallback never sends a stranger into it. Its spool is in slot `1` (`locations_db.effective_slot`: a blank slot reads as "1" for the box's sole occupant only); a second spool put in while another claims slot 1 (its own spool, deployed) goes in unslotted, and `/api/quickswap` refuses a slot two spools claim (`quickswap_ambiguous_slot`) and, given the card's `expected_spool`, a slot holding another spool now (`quickswap_spool_mismatch`, Group 51.5). A spool entering it from a non-head place records `fcc_pre_box_location` ("Pre-Box Location (system)"), so ejecting it out of the box puts it back there. Since Swap option C the same note also records where a spool sat before a multi-slot box's slot (`logic._note_after_move`: "LR-MDB-2:1>CR-CT-2-R1" is that slot, then the plain place behind it; onto a head from a plain place, that place; a deploy, a Return to its own slot, head to head and a re-scan keep it), and a PolyDryer's spool whose noted slot is taken goes to that plain place, not into the box with no slot.

The toolhead's Quick-Swap grid labels it "🔗 attached — follows #50", or a stale attachment with Unbind (read strictly, so a Spoolman blip says "couldn't read" instead; the Unbind PUT names the head it showed as `expected_target` and is refused with `binding_moved` if the box has moved since). **For a new single-spool dryer, use Type `Dryer Box` with `Max Spools` `1`**; nothing keys on the `PM` prefix.

## Quick-Swap

**Quick-Swap**: Location Manager → open a toolhead (Tool Head / MMU Slot / No MMU Direct Load) → "⚡ Quick-Swap Slots" grid aggregates every (box, slot) feeding that toolhead. Each drawing has its number: an older answer never draws over a newer one, nor a heartbeat's under the keyboard, and a heartbeat that couldn't read the spools leaves its tiles as they are, while words give way to the slots, each "couldn't read". As the window turns to another place the section goes (`window.clearQuickSwapSection`), "Bind a Slot" with it. Its 🔗 Link a slot… opens "Bind a Slot", which links or unlinks a slot at one press, unasked, so its list never moves by itself: it is read once, as it opens, and a link or an unlink that was saved shows on its row where it stands (a late one in the list open by then). Enter and Shift+Del act on the lit slot only while it is in sight, else they show it, and a double press, by mouse or key, does what one does. Tap or keyboard-nav + Enter to swap. `Q` focuses the grid; arrow keys move; Enter triggers confirm overlay (inline div, never nested Swal).

## More toolheads later

**Indxx forward-compat**: the model scales to an arbitrary number of toolheads by simply adding entries to `config.json:printer_map`. No schema change required for the planned Core One+ → indxx upgrade (8–10 toolheads).

## The old feeder_map

**Legacy**: the old `config.json:feeder_map` key was retired in M7. A back-compat migration in `startup_migrations.py` (called from `app.py` at import) imports a surviving install's entries into `slot_targets` on boot, but is **skipped while any Dryer Box carries a `slot_targets` key** (even `{}`; `locations_db.dryer_bindings_are_authoritative`, Group 46.4). Before that, a box whose slots were all cleared in Feeds (saved as `{}`) was silently re-bound from the stale seed on the next restart. It is a live predicate, not a latch: re-typing the only keyed box away from Dryer Box, or deleting it, re-arms the import. Harmless while dev's and prod's `feeder_map` are empty; deleting the import is the durable fix (Derek's call). Same shape as the `printer_map` seed retirement (hotfix 2026-09-29).
