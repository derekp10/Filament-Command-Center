# Group 70c: 🏷️ Location Label Sets

**Branch name (when started):** `feature/group-70c-location-label-sets`
**Estimated effort:** LARGE (~16–26 h, 3–4 sessions): 70c.1 ~12–18 h (the print queue's store, the print window, 📄 Send's CSVs, the print jobs, the page), 70c.2 ~3–5 h. One review round and a full dev run come on top.
**Risk:** **MEDIUM.** It changes what a queued location prints and how the print queue counts it. No Spoolman write. The hazards:
- a location printing slot labels the person set to 0, or leaving out ones they asked for;
- 📄 Send to P-Touch writing a set other than the one the queue holds;
- a page from before the change reading or writing the queue;
- a Stop taking printed labels off the queue that Derek wants kept, or keeping ones he doesn't.

> **Status: TODO, filed 2026-12-19** at Group 70b's test print. Derek: *"Yes, merge and then work on the two changes as the next set."*
> **Place in the recommended order:** next after 70b (before 71).
> **Starts:** with Derek's answers to the questions below, one at a time, with pictures.

## What Derek asked (2026-12-19)

- **The sets** (70c.1): *"My issue is more with the fact that you can't directly print slots for a box, or if you need more than one print of the slots/location, you have to also print another whole set for just on item. A queued item should probably contain indications for its sub prints in the print queue, so the user can modify the amout of each before sendign the "Batch location print" to the printer. Same for locations with multiple sub locations. (Carts and rows, shelves and sections, etc.)"*
- **The stop** (70c.2): *"Cancel function is probably fine as is, but if the lcoation is complex and has a lot of sub locations, that could become a pretty long wait and a waste if the entry job was canceled because of a noticed mistake in the lable that requires all labels to be reprinted. So a hard stop might be better in these cases, but keeping all items in the cancel in the queue. (If the cancel happens on a location, in a mixed set, everything printer before the location cancel is probably good, but anything at the location label or after would probably need to stay in the queue.)"*

## Today (Group 70b, on `dev` `601f8142`)

- A queued location is one line of the print queue (`print_queue_store`: `{id, type: "location", display, copies}`) and one copy. Its pictures (`label_sources`, from `labels_csv.location_label_rows`) are its own label, then one label per slot when its locations.json row's Max Spools is above 1 ("<name> Slot <n>", QR `LOC:<id>:SLOT:<n>`). ×2 prints the whole set twice.
- Its sub-locations (the rows whose `parent_id` is it: a cart's rows, a shelf's sections) print only when each is queued on its own.
- 🖨️ Print labels… ticks a location as a whole (its tick covers its slot labels); 📄 Send writes the location's CSV row and its slot rows once for each copy.
- A Stop (`label_jobs._stoppable`, `_under_way`) lets the location's copy under way finish, every slot label, and a copy leaves the queue only once all its pictures are out: the queue counts whole copies.

## Members

- **70c.1, a location's sub-labels with their own counts.** Queuing a location lists its own label, its slot labels and its sub-locations' labels, each with its own − ×N + (0 leaves it out), in 🛒 Queue and in 🖨️ Print labels…. A print, and 📄 Send, print what the counts say, in one batch.
- **70c.2, a Stop inside a location's set stops at once.** The printer finishes only the labels it already has (the one printing and at most one more). Labels finished before the location leave the queue as printed; the location's labels, those that printed included, and everything after them stay in the queue (or come off, with Stop: take them off).

## Questions for Derek (ask cold, one at a time, with pictures)

1. **Which sub-labels come with a location, and how deep.** Its slots (from Max Spools) and the locations whose parent it is; their own slots and sub-locations too (a shelf's sections' slots)?
2. **Their counts when a location is queued.** Every sub-label at 1 (today's set, plus the sub-locations), or the sub-locations at 0 until raised (queuing a room would otherwise print every shelf in it)?
3. **How a set shows in the queue.** Nested under its location (folded, or open), or as lines of their own grouped by it?
4. **What a Stop keeps.** The location's whole set as it was queued, or only what didn't print?
5. **A slot's label alone.** Queued from a box's window (each slot), or only through its location's set?

## Files to touch (expected)

`print_queue_store.py` (a location's parts and their counts), `label_sources.py` (a location's pictures by its counts), `labels_csv.py` (📄 Send's rows by the counts), `label_jobs.py` (a job's plan, and its Stop), `routes_state_pulse.py` (the queue's routes), `routes_label_jobs.py`, `static/js/modules/inv_queue.js` (🛒 Queue), `static/js/modules/inv_label_print.js` (🖨️ Print labels…), `static/js/modules/help_texts.js`, CLAUDE.md, and their tests.

## Done when

- A box's slot label prints alone, and three copies of one slot print without the rest of its set, from the queue.
- A cart queued with its rows prints the labels its counts say, in one print.
- A Stop inside a location's set stops at once and leaves the set in the queue, as Derek chose.
- 📄 Send writes the same labels a print would.
- A test print with Derek at the printer.

## Risks

- An older page (from before this group) still sends the queue's old shapes: the server keeps reading them.
- A location's slots and sub-locations change while it waits in the queue (Max Spools lowered, a row deleted): the queue says what it can no longer print, never prints a slot that isn't there.
