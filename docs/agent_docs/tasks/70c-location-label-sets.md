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
> **Started 2026-12-19** on its branch, with Derek's answers below (picture rounds 1 to 4 of the queue window). The questions still open are under "Still to ask".
> **Built 2026-12-19, waiting for Derek's picture walk** (Claude alone, no agents): the server `37377783`; the queue window, ❌ asking first and the preview route `52e1eb9a`; Settings' kinds, Edit Location's own choice and the location window's Print its label set `5d9f19e4`; then Claude's own review against the checklist. Still to come: the rest of the picture walk ("The picture walk" below), a full dev run, a test print with Derek, and his word to merge.
> **DONE 2026-12-20: merged to `dev` `d16ab476`** on Derek's word (*"if 70c is what we got for now, we should probably merg that, and treat the re-design as its own branch?"*), after the whole offline suite, a full dev run and the queue's dev browser tests. Its test print waits in PENDING DEREK; the redesign is Group 70d.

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

## Derek's answers (2026-12-19)

1. **Which labels a set holds: every level down.** A location's own label, its slots (a Dryer Box whose Max Spools is above 1) and every location under it, with their slots and the locations under them, rooms included. Derek: *"Every level down I suppose. A Room print is rare, but should be kept just incase someone presets up a room and then needs to label afterwords."*
2. **What each label starts at: "Both".** A setting in Settings for each kind of location, Print (×1) or Leave out (×0), a Dryer Box's slots being a line of their own; and a location's own choice, in its editor, over its kind's. Derek's walls are why: *"as for the WL (N,S,E,W,Etc) those wall items are ment to be shelvs in function, and can have one or more shelves, but the WL (Wall) designation is for which wall in the room they are so WLN is the north wall, in the computer room. A wall may start out with 1 row, but then have more added to it depending (Because they are effectivly a shelf that I've built specifically for holding spools.) So I think that is the one distinction that needs addressing. Oh, and for the walls shelves, I only print the section labels on these, so while it might be handy for some, printing the row level label might not make too much sense. SO I'm thinking that we need a bit more customization in how some of these labels print for locations."* His setup then: Wall Shelf and Row left out, Section printed. The counts apply to a set's own location too: a Wall Shelf queued alone starts at ×0, its sections at ×1 (round 4's picture, "12 labels: 12 sections (the wall and its 3 rows at ×0)").
3. **How a set shows in 🛒 Queue (picture rounds 1 to 4).**
   - One line, folded (option B of round 1), with a summary line under its name that opens and folds it ("▸ 12 labels: …", option (b) of round 4: *"Yeah, lets go with b for now."*). Open, its labels are nested under it, each level's └ under its parent's 📍 (round 2: *"if we align the carrage return symble more to the left, we could get some more space that way. (Carrage return under the one above it's pin symble)"*).
   - The list scrolls inside the window (*"first and formost, we need to add the ability to scroll the print queue"*), and the window isn't widened (*"we run into space issues on smaller devices where when viewed in portrate, we have a hard limit on width"*).
   - A name reads as its ID with its name on a line under it on a desktop (T), and as "ID — name", wrapped, on a phone or a small window (W): *"desktop T, on moble/small form factor, w. I like the formatting of T on desktop, it looks cleaner, with wrap looking best on small screens, without wasting space."*
   - Every row's buttons are on a line of their own under its words, so the words take the box's whole width; − ×N + keeps the number between its buttons, and ✕ is at the far right, after them, as today; a row with no ✕ (a label inside a set) keeps its room, so the counts line up. Round 4: *"lets keep the incremental buttons on the left and right side of the counter, like it was before. Your right, it does help explain what that "x0" number is about I don't like how far the remove button gets shoved to the left in some shorts, so maybe we move that back to where it was before. ... I'm seeing a lot of white space and weirdness with cramping in the desktop shot, where if the buttons were on there own row, that might be better, and then the text lines can take up the width of the box."*
4. **✕ asks first, on a set and on a single label,** opening on Cancel (today a single label's ✕ takes it off at once). Derek: *"Yes x on set asks first, opens cancel. We shoudl also confirm on single labels if we aren't already. (Mostly because if someone hits it on mobile, it's a big pain to get it back in the queue.)"*
5. **What a Stop keeps:** the location's whole set as it was queued, and everything after it in the job, as his own words above say (*"anything at the location label or after would probably need to stay in the queue"*); labels finished before the location leave the queue as printed.
6. **A slot's label alone:** through its box's set, the box and its other slots set to ×0. No button of its own.
7. **A set follows the locations file** (Claude's call, Derek: *"Yeah, a queued set follows the location information."*). A location added under a queued location, or a slot added to its box, joins its set at its kind's count; one deleted, or a slot taken away, leaves it. A count the person changed stays with its label.
8. **The kinds list in Settings: a dropdown per kind,** Print (×1) or Leave out (×0), each kind's line saying how many of the person's locations are of that kind, what they sit inside, and a few of their IDs (picture rounds 1 and 2 of Settings). Derek: *"A, it just reads better and has more info on the line about what it is and how many you have. We should group them in a way or show the link to make sure that the parent and child relationship is apparent, incase some one is like what is a slot?. Perhaps a slot lists Slots (part of Dryerboxes) or something along those lines, I'm open to suggestions. One of the reasons I don't like the check boxes is because of that lack of information, as well as the lack of how many a location uses. I don't want to do a tree hirearchy, but that's what I'm thinking helps here so a user doesn't have to go back and forth between location and here to set it up. Other option is to give locations the ability to set there pintibility status from the location manager?"* Slots read "Slots (part of Dryer Boxes)". The location's own choice in the Location Manager is answer 2's second half.
9. **The kinds list is a small tree of the kinds** (option (a2) of Settings round 2; Derek: *"a2"*): each kind under the kind most of the person's locations of that kind sit inside, a kind none of them sit inside at the top, its line naming any other place they sit ("4 of yours, 3 inside Wall Shelves and 1 inside a Cart"); the biggest branch first, kinds under one kind in alphabetical order; Slots under Dryer Box. A tree of the kinds, never of the locations.
10. **A location's own choice, in Edit Location (option L1 of the editor round):** a "📍 In a label set" part under Max Spools, one dropdown for its label, Follow its kind (saying what the kind is set to: "Rows are left out (×0)"), Print this one (×1) or Leave this one out (×0), and for a Dryer Box with slots a second one for its slots (Follow Slots, Print them, Leave them out). A line says where the kind is set, and "📍 Every kind's setting…" opens the kinds list over the window; the kinds' dropdowns aren't in the window (option L2). The location's own choice always wins over its kind for that location, its slots' choice over Slots for its slots. Derek: *"L1 is probably fine, As long as the setting set above overwrites the kind for that item."*
11. **A location's 🖨️ is two buttons** (the location window's picture round). Both put the same entry in 🛒 Queue: the location, with everything inside it in its set.
    - **🖨️ Print Location Label:** its own label at ×1, everything inside it at ×0, whatever the kinds say: one label is one press, and anything inside it is a + away in 🛒 Queue. A box's slots no longer print with it. The location list's 🖨️ LABEL and the QR under it are this button. Derek: *"Having access to the actual location (print label) and it's underlying items in it (set N) probably is the way to go, instead of just taking the location's label an putting it at x1, and then having the user have to go in and deincrement that one, and put one on the label type they actually want (or multiple), and as long at putting the ting in there brings in the tree at x0, then if they needed to , they could customize out at the print queue which gets printed."*
    - **🖨️ Print its label set (N):** every label at its kind's count, or its location's own choice; N says how many labels that prints. It always goes to 🛒 Queue, even with Print the label at once on, and shows only when something is inside the location.
    - **A set that would print nothing** starts its location's own label at ×1 (option (b); Derek: *"I think the answer here is probably b, The goal, I assume here would be to print one label?"*).
    - A set holds what is inside its location; what the location sits inside shows too (answer 12).
12. **An entry shows what its location sits in.** Opened in 🛒 Queue, a queued location also shows the chain above it (a box's room; a row's wall and room), each at ×0 with its − ×N +. Derek: *"if I was on say a slot, and realized I wanted to print the box (or room, bad example but I'm trying to show the chain here.) That I'd be able to access and put a +1 on say the box, and the room as well. (Or what ever might be above that box in the string of locations/set?)"* Each entry keeps its own counts: a label counted in two entries (a row queued on its own and inside its wall's set) prints both, and each row says where else it is counted ("also ×1 in CR-WLN's entry").

## How it is built (Derek, 2026-12-19)

Built by Claude alone, with no agents: *"I'm not sure we can fit a 11 agent run in this now, and an 11 agent run after the weekly reset, might destroy my availability to continue working this week on FCC (I have the next 3 weeks off.)."* Reviewed by Claude against `docs/agent_docs/review-checklist.md`; any agent check (2 or 3 agents at most) only with Derek's OK and his meters at the time.

## Still to ask (cold, one at a time, with pictures)

- None: the calls below are shown to Derek at the build's picture walk.

## Claude's calls (for Derek's veto, shown at the picture walk)

- **One entry per location.** Pressing either button for a location already in the queue changes that entry: 🖨️ Print Location Label again adds one to its own label (Group 70b.7's press again); 🖨️ Print its label set raises each label at ×0 to its count and leaves the rest as they are, and says what it added.
- **🖨️ Print labels… shows a set as today's window shows a box and its slots:** one tick for the set, its labels that print drawn under it, each with its ×N, and one line naming those at ×0.
- **A set's summary line** counts what prints and names the kinds ("12 labels: 12 Sections; the Wall Shelf and 3 Rows at ×0"), three kinds at most, then "and N more".
- **(Replaced at the picture walk: a place's 🖨️ never prints at once.) With Print the label at once,** 🖨️ Print Location Label prints its label at once only while the queue holds no entry of the location; with one, the press adds a copy of its own label there and says so, because printing the entry would print its whole set unasked. 🖨️ Print its label set always goes to the queue.
- **Settings' kinds list words each group by how many hold it** ("3 inside a Wall Shelf and 1 inside a Cart"): the mock counted the locations inside, and read "3 inside Wall Shelves" for one shelf.
- **Edit Location sends its slots' choice only while the form shows slots** (Max Spools above 1), so lowering Max Spools for a moment loses no choice; and a location that follows its kind is saved with no `extra` of its own (the first build wrote an empty one onto every location saved).
- **A double click on a set's summary line** opens it once (its second click did nothing visible: it folded it again).

## The picture walk (2026-12-19 and 20)

- **Two bugs the pictures found, fixed:** a set's row read "Reading what its label set prints…" for good when its view came while the queue window was fading in (`d79ff560`); and side by side, the location window's two 🖨️ squeezed its title until LR-MDB-1 broke at its hyphen (`dd9e3319`).
- **The two 🖨️ one above the other** (`dd9e3319`): *"Yeah, I think stacking the buttons work."* The phone's header still runs off the screen: Group 60.2's item, which now names the second button.
- **A folded set's row has no − ×N +** (his (b)): *"I think b, with a note to click on the blue bit to modify quantitys and see details? or a remark to click to edit quantities. I can see people thinking that that 0 applys to the group or the items sent to the printer. Adding more to get ore lables of the set, not just the one line."* In its place the row says "Click or tap the blue line to see each label and change its count." (the first words, "Open the blue line…", read oddly: *"the idea of a line opening just sounds weird to me"*), and it is dimmed only when the set prints nothing. Open, its own label's − ×N + is on its row, captioned "Its own label" (`63f80a58`). Then his (c), a small ✏️ Change counts where the note was, opening the set as the blue line does (*"I think it might save some space if we move that note about clicking the blue part out side of each location label?"*; *"Probably C."*).
- **A place's 🖨️ never prints at once,** whatever This Browser's Label print buttons says, and its toast says so (*"Also considering how complex location labels are, maybe not allow those to auto print? If the queue is set to auto print, and one gets added and sent imidiately to the print queue, before the user has a chance to make any changes, or realizes the clicke the wrong button of the two?"*). It replaces Claude's call below, which printed it at once while the place wasn't queued.
- **The print queue window gets a redesign of its own, after 70c merges** (*"I'm ok with a total re-design of the print queue window and how it works, it was simple for the time because it was a simple system, but now it's getting more complicated now that we can actually print from the printer"*; *"if 70c is what we got for now, we should probably merg that, and treat the re-design as its own branch? That way we can revert or drop if needed, and we maintain the working fallback"*). Its own words for a set first: *"I'm already thinking at some point, I'm going to forget what a set is, and wonder what that even means."*
- **Shown at the redesign's picture walk instead:** the print window's one tick per set, Settings' kinds words, and Edit Location's section.
- **A test print of a place's labels, before the next release** (PENDING DEREK): a box's own label and its slot labels on the printer, and a Stop partway through.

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
