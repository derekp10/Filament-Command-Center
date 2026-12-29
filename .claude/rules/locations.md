---
paths:
  - "inventory-hub/locations_db.py"
  - "inventory-hub/routes_locations.py"
  - "inventory-hub/type_badges.py"
  - "inventory-hub/static/js/modules/inv_type_colors.js"
---
# Locations: their IDs, Types and badges, the locations file, deleting one

What a location may be called, what its Type means and how it looks, and a locations file FCC couldn't read. The keys of the location editor's boxes are in keys-scanner-and-help.md.

## A location's ID

`window.fccPlaceRow(id)` (inv_core.js) finds a place's row as the server does, whatever the id's case. A NEW LocationID (the editor's, a new toolhead's in Settings) is refused, in words, when it holds ' " < >, `:SLOT:` or `CMD:` (its labels couldn't be read back), or is Unknown or Unassigned, FCC's own lists (`locations_db.id_refusal`; a place that has such an ID keeps it); the editor tidies a new ID's spaces, Settings only those at its ends. It may hold a "/", so a location's route takes `<path:loc_id>`.

**The editor's Auto parent says what Save will do:** an ID left as it was keeps its parent, whatever its ID's first part says (the server's rule, `routes_locations.py`), and the line under the box says that parent (`_syncParentBreadcrumb`; Group 73: it named the one the ID would give).

## A location's Type

**A row's Type is read by one rule, once (Group 71.4):** `locations_db.canonical_type` runs as the locations file is loaded and as a location is saved (spacing and case aside, a Type FCC knows, `KNOWN_TYPES`, is that Type; any other stays the person's own), so a reader may compare a Type exactly and need not tidy it (some 65 older ones still do, which changes nothing); a new source of rows goes through it (`tests/test_type_rule_71.py`). A toolhead its printer doesn't list says so at each Save of it (`register_toolhead_on_printer`; `join=False` adds none).

## A Type's badge, and the colors a person picks

**A Type's badge is `window.typeBadgeLook(type, picked)` (inv_core.js) wherever one is drawn, through `typeBadgeHtml` (Group 71.5; Derek, 2026-12-26):** a toolhead wears a dark shade of its printer's purple (in the printer's own they "kind of like read as printers"), and a Type a person made up is grey, whatever words are in it. `picked` is the row's `TypeColor`, a color picked in ⚙️ Settings' 🎨 Location badge colors (`inv_type_colors.js`, `type_badges.py`), saved as the browser's color box closes, for every browser; its words' color and its edge are worked out from it, 4.5:1 at least. Of the starting colors only the purples changed (his pick: "I like the way it is right now"). The card's rows are changed in place and nothing in them moves as a color is saved, because the press on another row's button is what closes the open color box: a list drawn again between that press and its release loses the click.

So a row says how its save went in two words with room kept for them ("Saved.", "Not saved.", "No answer."; the toast says why), and the notice of a list FCC couldn't read is under the rows; a save with no answer is looked up before it is called anything. The page never hears the keys typed in the browser's color box but the release of the Enter that closes it: for 700 ms after one, an Enter or a Space presses no button of the card, or a double Enter (or a scanner's CR LF) opened the box again and the next scan went into it (`tests/test_type_badge_71.py`, `tests/test_type_badge_colors_page_71.py`).

| `type_badges.py` |

Group 71.5: the colors a person picked for their locations' badges, config.json's `type_badge_colors`, `{Type: '#rrggbb'}`, the picked ones only (the defaults are the page's: `window.typeBadgeLook`, inv_core.js). `kind_of` (every toolhead Type is one kind, a room and a virtual room another; Unassigned, Unknown and a location only Spoolman has have none to pick, `OWN_LISTS`), `kinds()` (what Settings lists; `Unread` in words), `set_color` (worked out from the very config it is written onto: `config_loader._write_merged_config` takes a function of it, called under the write's own lock. Since this group's review that writer reads a config.json it can't read again for about a second, then refuses while the disk won't give it, and mends only one that is no JSON object from its backup: one refused read, a backup program holding the file, used to count as broken, and the save went onto the backup, without the change made last; `tests/test_config_save.py`), `add_colors` (a row's `TypeColor`, on the rows of `/api/locations` and the heartbeat's). No routes.

Pinned by `tests/test_type_badge_colors_71.py`.

## A locations file FCC couldn't read

**A locations file FCC couldn't read is never "no locations" (Group 67.6).** `locations_db.load_locations_list()` still answers `[]` for a file the disk refused, with `locations_db.last_read_failed()` (Group 63's contract), and for one whose JSON root isn't a list (the review of Group 67, A2: a hand edit that wrapped the list in an object read as "no locations", and a save of that `[]` plus one row replaced the file; an ERROR hub.log line says what it holds), and raises for one that isn't JSON; most readers still take the `[]` (the label CSV, the location tree: Group 70's). A reader that must tell them apart calls `locations_db.load_locations_checked()`: `(rows, None)` or `(None, why)`, the thread's last failure forgotten first.

Its rows, and `/api/locations`', are `locations_db.usable_rows(rows)`: dicts whose `LocationID` is text (a hand-edited row with none, or a number, raised out of every reader that upper-cases it: an HTML 500 for every move); the rows it skips are named in one hub.log WARNING at most every 10 minutes ("locations.json: 2 row(s) have no LocationID FCC can read (row 2, 3), so FCC skips them. Fix them in the file by hand.").

Its readers: the move engine, before anything else is read (`blocked_reason: locations_unread`, "Couldn't read the locations file, so nothing was moved. Try again in a moment.", with an escaped WARNING Activity Log line), the slot-label scan ("…, so nothing was moved. Scan it again in a moment."), resolve_scan's location fallback ("Couldn't read the locations file, so FCC couldn't check that scan. Scan it again in a moment."), and `/api/locations` (500 `{error: "locations_unread", msg}`, never `[]`), and since the review of Group 67 (A4) Delete location (502, "Couldn't read the locations file, so SHELF-1 wasn't deleted. Try again in a moment.", an escaped WARNING line; it said "SHELF-1 isn't a saved location", and a corrupt file was an HTML 500) and the slot picker (`placement.build_placement_options`: 502 `{error: "locations_unread", msg}`, never "isn't in the location list"), which read with `load_locations_list` and its failure flag, never `usable_rows` (the delete saves the list it read).

So do the dryer boxes' feeds and the toolheads (2026-12-27, `routes_bindings._locations_unread`: 502 `locations_unread` in words, a save's an escaped ERROR line too): `/api/dryer_box/<id>/bindings`, `/bindings/<slot>` and `/slot_order`, `/api/printer_map`, `/api/dryer_boxes/slots`, `/api/machine/<name>/toolhead_slots`; `/api/quickswap` and its `/return` put the words in `error`, which their page shows. A page reads such a route through `window.fccRead(url, so)`, `{ body, why }`, `why` in words, and the toolheads through `window.fccPrinterMap(fresh)`, which never keeps a failed read as "no printers". `save_locations_list` refuses, writing nothing (a CRITICAL hub.log line, `False`), while the thread's last read failed or the file on disk can't be read (`_unreadable_prior`), so a save never replaces locations FCC never read.

## Writes: Delete location

| `routes_locations.py` | `/api/locations` DELETE cascade (Group 41.3) |

Refused first, writing nothing: a location that still contains other locations (any type, by `parent_id`; "LR still contains … — move or delete them first"), a Printer with heads (the 2026-09-29 hotfix), an id with no locations.json row, and the Unassigned / Unknown lists. A non-toolhead delete reads STRICTLY, never touches a spool loaded on a head (`skipped_loaded`), clears a deployed spool's trail only when it names exactly this row (`trails_cleared`), unassigns the rest with `container_slot` / `physical_source` / `physical_source_slot` cleared (only spools filed on the row itself, never the matcher's prefix hits, for every type), and keeps the row on ANY failed write (502 + ERROR lines). The toolhead cascade (`logic.perform_toolhead_delete_cascade`: a spool on the head goes to Unassigned with its trail cleared, one only deployed to it keeps its place and loses the trail, and each refusal goes into its `errors` with `LAST_SPOOLMAN_ERROR`) reads strictly too and keeps the row when it reports errors (its locations.json edits are never saved).

Both branch on the save's result, and a 502/500 names what had already landed (`_not_deleted`: "Already unassigned: #58."). A locations file FCC couldn't read refuses the delete first, 502, nothing read or written (the review of Group 67, A4).
