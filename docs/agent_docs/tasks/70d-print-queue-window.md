# Group 70d — 🖨️ The Print Queue Window, Redesigned for Printing

> **Status: DONE, merged to `dev` `6b4d26fc` 2026-12-24** on Derek's word (*"Yes go a head"*); filed 2026-12-20 at Group 70c's picture walk.
> **Place in the recommended order:** next after 70c (before 71).
> **Design first:** mockup pictures, then Derek's decisions one at a time, cold, with pictures. Built on its own branch, so Group 70c's window stays the working fallback.

## What Derek asked (2026-12-20)

- *"I feel like a lot of this flow is maybe cumbersome, and complicated to understand without some thought by the user. I feel like this could be a lot cleaner and easier to understand. I'm just at a loss for any good suggestions right now. I like what we have, but I think a lot of it only makes sense because where here developing it based on our goals first, and ease of use and read/understandibility second."*
- *"As for the label sets easier to use. I've looked at it though the pictures, and I'm already thinking at some point, I'm going to forget what a set is, and wonder what that even means. So we may want to work on that now, rather than later. you suggestion already sounds a bit better a set opening a plan, sounds a little better? I guess I'd need to see it, but probably tomorrow. I'm ok with a total re-design of the print queue window and how it works, it was simple for the time because it was a simple system, but now it's getting more complicated now that we can actually print from the printer, and we've got everything going to that small queue window, that was really ment for just dumping stuff into a CSV and p-touch, where quantities and what not could be changed as needed."*
- *"if 70c is what we got for now, we should probably merg that, and treat the re-design as its own branch? That way we can revert or drop if needed, and we maintain the working fallback if the re-design takes longer that expected, Or gets shelved for more time to cook, or ideas to come to mind."*

## The window today (after Groups 70, 70b and 70c)

`#queueModal` (`templates/components/modals_queue.html`; `inv_queue.js`, `inv_label_print.js`, `inv_label_sets.js`), a small window holding, top to bottom:

- This Browser's Label print buttons setting (its copy of ⚙️ Settings' select);
- the list: spools, filaments and places, each with − ×N + and ❌ (❌ asks first); a place folded, its blue summary line and ✏️ Change counts opening it in place, its labels nested with their own − ×N +, "What X sits in", and "also ×1 in X's entry";
- 🖨️ Print labels… (the print window: each label drawn as it prints, the printer, the look, the ticks), and the print jobs under it while the window is up (how far each has got, Cancel and its Stop question, the answers to a job FCC is unsure of);
- Overwrite CSV File and 📄 Send to P-Touch CSV (Batch);
- 🗑️ Clear Queue, and 🧵 Find Multi-Spool Filaments.

The 🏷️ Label Backlog is a window of its own; ⚙️ Settings holds the label printers, the look and 📍 Location Label Sets; the location window holds a place's two 🖨️; Edit Location a place's own choice.

## Directions to draw (Claude, 2026-12-20)

- **No "set" in any words a person reads.** A queued place reads as the place and what is inside it ("SHELF-1 and the 3 places inside it: 12 labels"); its counts open in a small window of its own (its labels as a tree, each − ×N +, a line saying ×0 leaves a label out, Done), from ✏️ Change counts, so the queue stays a plain list.
- **A window sized for printing,** with room for what waits, what is printing, and P-touch's CSV as a quieter export, instead of everything stacked in the small window.
- **One place to see, change and print:** perhaps the print window's drawn labels and the queue become one window.
- Ideas raised at the walk, for later or for these pictures: one 🖨️ in the location window that asks "Just SHELF-1's label, or SHELF-1 and the 12 labels inside it?", in place of two buttons with like names.

## Derek's answers

1. **The layout: B,** one bigger window doing the printing itself, the list beside a preview (2026-12-20, mockups A and B): *"Yeah, I like B. One thing is that we should probably put the printing status on top, so the user doesn't have to scroll on mobile. The buttons on mobile are a bit big in the lower section, we could try shortening the ptouch line to just export so each one doesn't go 2nd line on us. One thing with the how they will print, the location label gets clipped a bit, which reads as some of this won't print if the user things that's an exact example. I think we might want to investigate a preview window of the currently selected item, and possibly what's current printing from the printer maybe? Seeing the lable would definitely help a user decide if its the one they want to print."* So: what is printing at the top, with a small picture of the label printing now; 📄 Export for P-touch's CSV; a preview of the row picked, one whole label at a time, never cut off (a place's labels stepped ‹ 1 of 12 ›); on a phone, the row picked opens its label under it. Pictures: `.captures/g70d-mockups-2026-12-20/` (B2_desk, B2_phone; the first round A and B).

2. **What is printing, and what a Stop stops** (B3, then B4): *"because stop only works on next print, might make sense to have a preview of the one that stop would actually stop. (A current and next?)"*; then *"the drivers don't allow us to cancel one that's pending on the printer. So we see the two that print after the cancel, but we don't see what is getting canceled. Unless mechanically, things are dropping off the list as they print so it's more apparent on what is next to be sent?"* and *"The spacing for the window is a bit oof. I liked the size of the previous image (B2_desk), was thinking that current and next could just be on the right and left side of the text in that smaller version. ... I guess basically more b2 style for both phone and and desk, but more of the info from b3 when it comes to the print stop section."* So (B4): one compact line at the top, Now's picture on the left of its words and Next's on the right (a phone puts the two pictures above the words), the words naming the first label a Stop keeps from printing ("a stop lets these two finish, and CR-WLN-R2-SC2 and the 11 after it don't print"); each row of the list says where it stands (✓ printed, dimmed, its buttons hidden; 🖨️ printing: 4 of 12; ⏳ waiting).
3. **The preview's caption:** the ID, size and count on one line, each kept whole, the name balanced under them (*"The tidery preview caption is good."*).
4. **What a Stop stops, and a printed label printed again** (B5): *"Theres a sizable gap on the check mark on phone though. And If a re-print is needed no visible way to reprint on either phone or desk for something that printed already. ... I'm afraid that replacing the quantity with a check prevents a reprint if needed on something already printed. I do like the check though, and the idea of removeing buttons to clear up space once done is good. And all the status information is excelent. I'd like it for stop to actually show the label it will stop. Maybe we don't need to view current and next? It's nifty, but if space is valuable, it be nice to tell exactly what the stop actually stops."*; then, of B5's two ways, *"II is probably the better option on space (especially on phone)"*. So (B5 (ii)): the top line shows one picture, the label a Stop starts at ("A stop starts here", in a dashed red frame beside Stop…), and its words name the labels that finish anyway ("A stop lets CR-WLN-R1-SC4 and CR-WLN-R2-SC1 finish (the printer has them); CR-WLN-R2-SC2 and the 11 after it don't print."); no picture of the label printing now or the next one. A printed row keeps its ✓ printed, its lines starting under its swatch (no gap on a phone), and swaps its − ×N + and ❌ for one ↻ Print again, which puts that label back in the queue at ×1 (for the next Print: a running job takes nothing more). Pictures: B5ii_desk, B5ii_phone (B5i the other way).
5. **A place's labels: ✏️ Choose labels… opens the place's own window, its labels drawn as they print** (P, then P2 and P3). Of P (a tree of IDs): *"Places/locations attached to it, elements attached to it. Attached is probably better than inside, but boxes have an inside, so yeah. One thing I notice on the images, we might be able to save some space by collapsing some of the note printed items based on the settings. ... with a thing like a shelf, that can have several scetions on each row, it's hard to see everything we might want to print. In this case, sections is the priority, and being able to see all of a rows sections or what not would be a good feature. ... part of me things seeing the labels here, might be useful? ... I do like the section about saying what it's attached to at the bottom, (So if you really wanted to you could possibly add the level above?)"*; of P2: *"Yes, it reads really well. Only showing or bring attention to the label's actually queued, with the option to expand or contract as needed if the goal was just to get something in the queue to customize out later, if it was a quick "Oh, I should print the sction for this locaiton" with out having to go directly to that locaiton in location manager to add the label directly."*; of P3: *"Yeah, this is just even better."* So (P3): "📍 CR-WLN's labels", each label its picture as it prints with − ×N + under it, a parent's labels side by side under its line (a Row's Sections; four to a line on a desktop, two on a phone). It opens on what prints: a row whose labels don't all print says so ("· 1 of 5 print", "· none print") and keeps the rest behind Show the other 4 / Show all 5 (on a phone the button alone), Hide the rest folds them back, and Show every label (16) opens them all (P2: a label at ×0 dimmed in its place). A label its kind leaves out folds into one line ("Its own label isn't printed · ＋ Add it"; on a phone "＋ Its label"). What CR-WLN is part of lists each level above, each with its own ＋ Add it. The words name the kinds, never "inside" or "attached": "CR-WLN (Computer Room Wall North) with its 3 Rows and 12 Sections"; the queue's row "With its Rows and Sections · 12 labels", a box's "With its 4 slots"; a name that starts with its parent's shows only the rest ("Row 1", not "Computer Room Wall North Row 1"). Pictures: P3_desk, P3_phone (P2 the window opened whole).
6. **The location window's 🖨️, the quick clears, and the place's spools** (P4 to P6). Of the two ways (two buttons renamed, or one that asks): *"Or, we could use p3, and just let the use use that interface to select the labes that go to the queue? One button, defaults to the standard print things. The user picks what they want printed from that locations tree?"*; of P4: *"Yeah, sounds right, and we should probably put in the leave these out as part of the flow too. So it's a quick, Oh, I don't need the default set, I jsut need the location label, and one press just gets the location label and drops the slots/sections attached and loaded as part of the default. Or it could be a don't print, and it basically is a quick way to set those items to 0 to clear them. Incase a sub set has a lot of smaller sections?"*; then *"Ok, really dumb though, but what if we also allow printing of the lables of filaments in the location?"* and *"Spools probably more than the filaments."*; of P6: *"Um yes, this is it. I like your addition, thats a nice touch, if were at the location, and it isn't a big deal, its and easy win to print the label for a spool that needs updating. I think spool's should be hidden by default, or collaped rather, as it's not nessessarly a main requirement for a location, just a nice asside."* So: the location window has one 🖨️ Print labels… (70c's two buttons go), opening the place's window (5) as a plan at its kinds' standard: Cancel queues nothing, 🖨️ Add 12 labels to the queue queues it ("Add 12 to the queue" on a phone); a place already in the queue opens as queued, its changes applying at once, and the foot says Done (pressed twice, never a second entry). Only its own label (one press: its own label ×1, every other ×0), Leave these out on each group that prints (its labels ×0), and Back to the standard (12) once the counts differ from it. At the end, 🧵 CR-WLN's spools (41), folded to one line as it opens: every spool filed in the place (its own location, the audit's rule: not one loaded on a printer from here), grouped by where it is filed, each group folded with Print these 6 and Show, each spool's own label at ×0 until added; a spool flagged as needing a new label is marked ("🏷️ needs a new label"), and 🏷️ Print the 1 that needs a new label sits on the folded line (Claude's addition, kept). A spool's label added there joins the queue as an ordinary spool row, never inside the place's entry. The locations list's 🖨️ LABEL QR, a scan, keeps queuing just the place's own label (a scan opens no window). Pictures: P4_desk, P4_phone, P5a_desk, P5b_desk, P6_desk, P6_phone.
7. **A place's spool labels print in its order, not in piles** (Derek's idea, then his word): of printing each section's label then its spools' labels, so each pile goes straight to its place, *"Maybe this is getting a bit too fiddily. I'm ok leaving it out"*; then *"Yeah, keep piles out, queueing them in order works."* So the spool labels a place's window adds join the queue in the window's order (by section), and print in the same section order as the location labels; the piles are filed in `Feature-Buglist.md` as an idea, with what they would take. And: *"On thing about this change to how we queue location labels is it puts print at once on the table for locations again."* (the next question).
8. **Print at once from a place's window: both buttons, the main one following the setting** (P7): *"Both with the default being set to which is currently configured. (Basically as you said it.)"* So the window's foot offers 🖨️ Add 12 labels to the queue and 🖨️ Print 12 labels now; This Browser's Label print buttons picks the main (yellow) one and Enter's default, the other beside it. Print now works as a card's print at once: the labels join the queue, one job of them goes to this browser's label printer, the window closes, the print window's top line follows the job, and a label that doesn't print stays in the queue; with no label printer set up only Add to the queue shows. Only from this window (70c's rule stands elsewhere: a scan of the 🖨️ LABEL QR queues the place's own label). On a phone, Cancel and the other action side by side, the main action full width under them. Pictures: P7_feet_desk, P7_feet_phone.
9. **No "set": a kind's default in Settings, a location's own override in Edit Location** (W, then W2). Of "📍 Standard location labels" / "📍 Its standard labels": *"Perhapes referr to it as default configuration ... I think saying standard location labels is just a bit too vague for what it represents. ... we have a default that's set in two locations, the location itself ... or the settings section directly, so you don't have to click on each individual location to change it's default label printing settings. Its bascically just a setting for which prints by default."*; of W2: *"Ok, location settings are overwrites, over the global system defaults. I think that's probably fine, as long as it reads that way in the documentation and messages used in there locations. Yeah, I think so. As long as it's apparent that if a user wants a perticular pattern set and used over most locaitons, that the settings location lable defaults is the best place to put it, and that one offs, should probably be handled in the locations custom overwrites when they are being created/edited."* So: ⚙️ Settings' section is "📍 Location label defaults" (each kind: Print by default (×1) / Leave out by default (×0), for every location of that kind), its intro saying a pattern for most locations goes here and a one-off goes in that location's Edit Location; Edit Location's section is "📍 Label default" ("Use the Dryer Box default: print (×1)" / Print by default (×1) / Leave out by default (×0), the same for its slots), saying it overrides its kind's default for this location only, and that a change for every location of the kind belongs in Settings; its button "📍 Every kind's default…"; the place's window says "Back to the defaults (12)". Edit Location never changes Settings (Derek read it as writing there: it doesn't, and the words say so). The help and every message in those places read that way. Pictures: W2_settings_desk, W2_edit_desk.

## Decisions to ask (cold, one at a time, with pictures)

1. ~~The window's layout~~ (answered: B, above).
2. ~~The words for a place and its labels~~ (answered: 5, above).
3. ~~Where print jobs show~~ (answered by 2 and 4: one line at the top of the window. Claude's call, shown at the picture walk: a job FCC is unsure of, one Windows holds and one on another printer show on that line too, each with the buttons it has today).
4. ~~P-touch's CSV's place~~ (answered by 1: 📄 Export, in the window's foot).
5. ~~The location window's 🖨️: two buttons, or one that asks~~ (answered: one Print labels…, opening the place's window, 6 above).

Also shown at its picture walk, from 70c's calls not walked: the print window's one tick per place, ⚙️ Settings' kinds words, and Edit Location's 📍 In a label set. Claude's call, drawn there: B keeps a tick on each row (a place's row ticks all its labels), every row ticked as the window opens, its Print button counting the ticked ones, as the print window does today (Derek, Group 70b.6: "checkboxes within the print queue is fine").

## The build (from the answers; Claude, 2026-12-20)

- **70d.1 One print window (answers 1 to 4).** 🛒 Queue opens one window that lists, previews and prints; the 🖨️ Print labels… window folds into it. On top, the printing line (answer 4: the label a Stop starts at, its words naming what finishes; a job FCC is unsure of, one Windows holds and one on another printer on that line, with their buttons today). Then the printer and the look, the list (Spools, Places) beside the preview of the row picked (one whole label at a time, a place's stepped ‹ 1 of 12 ›; on a phone the row picked opens its label under it). Each row has its tick (all ticked as it opens, Print counting the ticked ones), a spool's − ×N + and ❌ (❌ asking first), a place's ✏️ Choose labels… and ❌, and its mark (✓ printed, dimmed, with ↻ Print again; 🖨️ printing: 4 of 12; ⏳ waiting). The foot: 🗑️ Clear, 📄 Export (P-touch's CSV), 🖨️ Print N labels.
- **70d.2 A place's window (answers 5 to 8).** `📍 <ID>'s labels`, a `mountOverlay` over the print window or the location window, as answer 5 to 8 say: each label its picture with − ×N +, a parent's labels side by side under its line, opening on what prints (Show the other N / Show all N / Hide the rest, Show every label (N)), a label its kind leaves out by default folded into its line (＋ Add it), What <ID> is part of, Only its own label, Leave these out, Back to the defaults (N), <ID>'s spools folded at the end (by where each is filed: Print these N, Show; each spool's label ×0 until added; 🏷️ Print the N that need a new label), the kinds named, a name shortened by its parent's. From the queue: live, Done. From the location window: a plan, Cancel / 🖨️ Add N labels to the queue / 🖨️ Print N labels now (the main one following This Browser's Label print buttons; Print now only with a label printer). Spool labels it adds join the queue as spool rows, in its order.
- **70d.3 The location window's one 🖨️ Print labels… (answer 6)**, opening 70d.2 as a plan; a place in the queue opens as queued; the 🖨️ LABEL QR, a scan, keeps queuing the place's own label. The server: the queue's add takes a place's plan whole (its counts), and refuses, in words, a place queued meanwhile from another window.
- **70d.4 The words (answer 9).** ✅ `2cfb83cf` (CLAUDE.md's rows still to do, with 70d.1's). No "set" anywhere a person reads: Settings' 📍 Location label defaults (a pattern for every location of a kind), Edit Location's 📍 Label default (an override for that location only), Back to the defaults (N), every toast and help line, CLAUDE.md.
- **70d.5 Help, keys, scans, contrast and tests.** Help for both windows; the arrows between a window's rows and tiles, Enter on the main button, Escape closing only the window on top; the contrast guard on each new surface; the 70c page tests moved to the new windows; the offline and dev runs; then the picture walk of what was built.

Claude's calls, shown at that walk: a tick on each row; what a scan does while a place's window is up (decided at the build, by the scanner rules); a place queued meanwhile refused in words; spool labels added in the window's order.

## Progress (kept as the build goes; Derek, 2026-12-22: "document as they go")

- **70d.2 server half: done**, `32b38bb2`. `label_sets.view` gives each label its default whatever
  the entry's mode; preview lists every label (`members`); the queue's add takes a place's plan
  whole and refuses one queued meanwhile (409 `queued_meanwhile`), one that prints nothing and one
  gone, adding nothing else of that request; `POST /api/state/queue/counts` sets many labels of a
  queued place at once; conftest's stand-in queue answers both as FCC does
  (`tests/test_place_labels_70d.py`, `tests/test_own_the_queue_70.py`).
- **70d.2 page half: done**, `651b66c0`, its page test `17df3762`. `inv_place_labels.js`
  (`window.openPlaceLabels({id, host, from})`, live from the queue, a plan otherwise),
  `inv_queue.js`'s `queueSend` / `flagQueuedLabels`, `inv_label_print.js`'s `labelPrinterFor` /
  `labelPrintKeys`, the scan hook in processScan, the `place-labels` help;
  `tests/test_place_labels_page_70d.py` (hermetic, the 70c page test's pattern). Its Leave these
  out uses FCC's readable red on dark (#ff6b6b), and its ? reads dark on the yellow head.
- **70d.3: done.** The location window's one 🖨️ Print labels… (`#manage-print-labels`,
  `window.printCurrentLocationLabels` in inv_place_labels.js) opens the place's window over it,
  live when the queue holds the place; 70c's two buttons and `refreshLocationSetButton` are gone,
  the location window's help and the queue's "adds it again" words name the new button. The
  press path for a place (`labelPrintPress` with a mode, the server's press) stays for an older
  page; nothing on today's page calls it.
- **The 70-series review's findings: fixed** (2026-12-22, before 70d.1, which rewrites the same
  files). 26 findings, 25 confirmed, 1 refuted (page-settings-5); results in the git-ignored
  `.captures/g70-review-2026-12-22/results.json`. Every confirmed one has a fix and a test proven
  red on the code before it (`tests/test_review_70_series.py`, `tests/test_review_70_series_page.py`;
  CLAUDE.md's label_jobs, label_sets, labels_csv, routes rows and the label-set bullet say what
  changed). The one red, server-print-6 (a place queued with no mode prints whole, and a member
  change made it a set, so its print took the set off with its copies), is fixed narrowly, the
  reviewers' own offer: the change waits while a job holds the place whole (409 `printing_whole`).
  A root fix (every reader taking such a place as parts) broke 12 tests of 70b.6 / 70b.7's whole
  place copies, and 70d.1's window may settle it. server-print-1 (a Windows-driver helper's job of
  two sizes, one printed and one failed, answered all or nothing) is fixed on FCC's side: such a
  helper takes one size at a time, the commands way keeping D5's one job. page-settings-1 to 3
  went with 70c's set button (70d.3); a place the file doesn't hold is refused in words instead.
  **Claude's calls from the fixes, for the picture walk:** a set whose place left the file leaves
  the queue at Send and Print, in words; Stop: take them off keeps a label raised after the job was
  made; the narrow guard above; the driver's one size at a time.
- **70d.1 read phase** runs from 2026-12-22 20:40 (Derek's meter: session 0%, weekly 5%): 4
  readers by area (queue-list, print-window, print-jobs, frame-and-guards) and a completeness
  critic, mapping every behaviour the rewrite must keep, change or drop. Each writes its notes as
  it goes in the git-ignored `.captures/g70d1-understand-2026-12-22/<area>.md` (workflow run
  `wf_df7cea62-61d`; a relaunch with its script resumes from the agents that finished).
- **70d.1 read phase: done** (5 agents, 1.87M tokens, no errors; 264 behaviours mapped, the
  critic's 16 gaps and 5 verdict flags; `results.json` beside the notes).
- **70d.1 build plan** (Claude, 2026-12-22, from the read phase; each step its own commit):
  1. `inv_label_print.js` exports one namespace, `window.fccLabelJobs` (the jobs poll, the jobs and
     printers, FCC's clock, helperState, the job actions, the Stop question, the batch preview
     read, `_shownOf`), keeps labelPrintNow / labelPrintKeys / labelPrinterFor / labelJobFor /
     Settings' Label Printers / the Label print buttons wiring, and loses its print window
     (`openLabelPrint`, `#fcc-label-print`) and the `#queue-label-jobs` list.
  2. A new view module, `inv_print_queue.js` (loaded after `inv_place_labels.js`), draws the one
     window into `#queueModal` (kept a Bootstrap modal, made wider; `openQueueModal` kept,
     idempotent): the printing line on top (one per open job; the B5 (ii) picture and words for a
     job printed copy by copy, from the same fields as the Stop question; a job that asks, held by
     Windows or unsure, with its answers; a failed or recent job as today's list keeps them), the
     controls (N labels and the tape, Printer, Look, and the card 🖨️ setting), the list (grouped
     Spools, Filaments, Places; a tick each; − ×N + and ❌; a place's ✏️ Choose labels… opening
     `openPlaceLabels` live, its keyboard found again by key on close; ✓ printed rows with
     ↻ Print again), the preview of the row picked (‹ k of N › through a place's labels, from the
     batch preview read; on a phone, under the row), and the foot (🗑️ Clear through
     `settingsDangerConfirm`, 🧵 Find Multi-Spool, Overwrite, 📄 Export, 🖨️ Print N labels).
  3. `inv_queue.js` keeps the data layer, its API unchanged and loading alone; its view (rows, a
     place's set rows, the toggles) goes, and its redraws ask the view through
     `window.fccPrintQueue`. Its place press path (`_pressLocation`) goes (no page sends it; the
     server route stays for an older page): a place's 🖨️ opens the place's window.
  4. `modals_queue.html` rebuilt (`#clearQueueConfirmModal` retired); help rewritten (print-queue,
     label-print merged in, the location window's stale line); the load-order canary, the text
     size floor and the contrast guard taught the new surfaces.
  5. The tests (the critic's list: selector-only, rewrite, untouched), then the picture walk's
     pictures and an agent review.
  **Claude's calls, for the picture walk:** the window stays up under a scan (today's queue
  rule; the Stop question still closes on one); Print no longer closes the window; the card 🖨️
  setting, Overwrite, Find Multi-Spool and the ticks stay (B5ii drew none, no answer dropped
  them); ↻ Print again on a place puts it back as it printed (its labels at the counts its job
  printed), a spool or filament at ×1; a printed row stays while its job is open and, after,
  for the rest of the window's opening (FCC's finished jobs since it opened); a job's own
  "print again" answer reads "Send the job again", so the two never read alike.
- **70d.1's window is built** (`7255c687`, 2026-12-22; its foot and its "at the top" words `c904cd6b`,
  2026-12-23), its tests not migrated yet: the old print window's and set rows' tests are red by
  design until then.
- **Derek, 2026-12-23, on its look:** nothing is laid out around the floating 🔎 ("it can be moved ...
  squishing everything to one side ... just to acomidate a movable button, is not something I want to
  set a president for"); "keep all the new stuff, just don't cram it to the right side"; "I'm ok with
  some drift in design, Just want to look it over first, there might be some elements from the new
  that I'd want to keep."; and, before bed: "I'm not seeing a lot that I'd overwride, but mostly just
  tweak. Don't feel the need to overwrite changes made that differ from the approvied build, as
  iteration on everything usually makes it better." So the built look stands, and nothing in it
  changes before he has seen it. **Open, to go over with him:** six differences between what is built (A) and the
  approved B5 (ii) (B), sent as `compare_desk.png` and `compare_phone.png`
  (`.captures/g70d1-walk-2026-12-23/`): 1 the printing line's words and frame, 2 the tape line's
  length, 3 the headings, 4 "Its helper is running…" shown while all is well, 5 the card 🖨️ setting
  above or below the list on a phone, 6 the words under an open label on a phone. Claude suggested B
  for all six; every new control stays either way. A seventh, Claude's: on a phone a printed row
  keeps an empty gap where its tick was; the approved picture had its colour dot at the row's edge.
- **The tests' migration:** agents, their notes in `.captures/g70d1-migrate-2026-12-22/<batch>/notes.md`
  (a relaunch reads them and goes on), launched the night of 2026-12-23 against what is built: the
  words the six may change are pinned through one constant each (`LOOK_...`), so a tweak is a line.
  Its last agent checks every test retired or weakened. Every migrated file builds its page from one
  shared harness, `tests/print_queue_page_harness.py` (as conftest: only the main chat edits it), so
  no test file imports another's helpers. The harness alone turned about 50 of the red tests green
  (`d52aa458`), so the run is five agents, not eight: print-window, places, jobs-and-small, new-window (the
  window's own tests in `tests/test_print_queue_window_70d1.py`), then check. **Done** 2026-12-23 (run
  `wf_e7cf8d3e-189`, 5 agents, 2.0M tokens, its notes and `results.json` in that folder): the moved tests
  `4676e4b6`. The tests that need the dev container (contrast, text size, in-app help, double-click
  questions, focus trap) moved after it by the main chat, and pass there.
- **The 25 problems the migration found, each confirmed by its check agent: fixed** (`765b47e9`,
  2026-12-23; 36 of the window's 229 tests are red on `4676e4b6`, none on the fix). The worst: a double
  Enter on 🛒 Queue printed the whole queue; a double Enter on the location window's 🖨️ Print labels…
  queued its plan; after a Stop the keyboard went to Print; a print job ending moved the rows under the
  pointer. The commit lists the rest. **What of it shows on screen, for Derek at the look's walk:** a spool
  or swatch no longer in Spoolman says "It's no longer in Spoolman, so it won't print." on its row, dimmed;
  the rows' ❌ is a lighter red (the old one was hard to read on the dark rows); when FCC couldn't draw
  the labels, "The labels couldn't be drawn, so none can be printed yet."; and two more help lines.
- **Three gaps found while the harness was written (2026-12-23), fixed, tests red first; to show
  Derek with the six:** (a) in a place's window a label taken to ×0 vanished from its line and the
  keyboard fell to the main button, so one press of − too many added the labels to the queue (with a
  label printer: printed them), and a double click on − lowered the label that slid under it. It
  stays in its place now, dimmed at ×0, until the line is folded; a button its own press takes away
  (Leave these out, ＋ Add it, Back to the defaults) leaves the keyboard on its line, where an Enter
  presses nothing and Tab goes on. (b) 70c's "also ×1 in X's entry" had gone with the queue's old
  rows: each label in a place's window says "also ×1 with BOX-1's labels" while BOX-1 is queued too,
  before the place is queued as well as after (`label_sets.preview` fills `also`). (c) A queued place
  that prints nothing, or that left the locations file, reads dimmed again (Derek at 70c's walk, (b)).
- **The night of 2026-12-23, after the fixes:** the whole offline suite is green on `6d61ddf0` (14,822
  tests, 0 red, 13 minutes in seven parts), and so are the browser tests that open the window on dev.
  70d.5's keys: the arrows go from label to label in a place's window. **Ready for his look, one question
  each, A beside B:** `.captures/g70d1-walk-2026-12-23/1_…` to `7_…png` (the six differences and the
  phone's empty space at a printed row; the script that draws them is beside them), and `8_…png`, the
  rows that won't print. Claude's suggestion is B for all seven; his picks then go in
  `print_queue_page_harness.py`'s `LOOK_...` constants with the window.
- **Both windows held to every screen** (`530cc150`, 2026-12-23): laid out at nine window sizes and three
  text sizes, they broke where nobody had looked. On a phone "It didn't print" was cut off at the right
  edge, and a place's long name in its line; held sideways, the print queue's list had no room and
  nothing scrolled, and a place's foot filled 60 to 83% of the screen; at Extra Large on a phone the
  card setting's dropdown was cut. Fixed, nothing moved at normal sizes (25 pictures the same to the
  pixel), and a place's − and + are 44 px under a finger. Held by
  `tests/test_label_windows_fit_70d_e2e.py`. The states it doesn't set up (the Stop question both ways,
  ❌'s and Clear's questions, FCC's longest failure words, a place's window with every label and its
  spools) were measured at the same sizes and fit; the one slip, a very long place id running off the
  preview's heading, is fixed in `61dba300`. The whole offline suite is green on `460eddbe` (14,832
  tests, 0 red). **To show Derek with the rest** (`10_small_screens.png`).
- **B is written as real code, not on the branch:** `.captures/g70d1-walk-2026-12-23/picks.py <checkout>
  <1..8>`, one function a question (8: small extras, an empty queue with no empty boxes among them);
  `option-b.patch` is all eight on `6eb1c485`. All 256 mixes apply, each alone and all together pass
  the same page tests the built look passes (268 of them) (the tests read each wording from the shared page's
  `look_...` helpers), and B fits every screen too. The pictures are retaken from both real versions,
  with `9_whole_window_desktop.png`, `9_whole_window_phone.png` and `8b_empty_queue.png` beside the seven.
- **The look walk (2026-12-23), his picks one at a time, A (as built) or B (the mockup's):**
  1. **The printing line: B, with A's blue** on "Printing on <printer>" ("Yeah, I guess b. I do like the blue on a though. for where it's printing at."): `1_picked.png`.
  2. **The tape line: B**, the short one ("go with the short one-line version, a while nice, is a bit wordy").
  3. **The headings: B's lined-up boxes, the list headed "Print queue"** ("go with the lined up boxes but because the queue activly updates status in there, not sure which works wording wise.": Claude's word, a plain name that stays true as a row goes from waiting to printing to printed; shown to him as `3_picked.png`).
  4. **The helper line: A**, always shown, green when the helper is there and yellow when something is wrong ("A and both, We haven't figured out how to make sure the helper is on or loaded yet so knowing if its available is useful."): option B's change 4 isn't used.
  5. **The card setting on a phone: A**, above the list ("A, this should probably be more handy, than at the bottom of a n+ long list."), its dropdown on a line of its own so "Add the label to this queue" is no longer cut.
  6. **The words under an open label on a phone: B**, one line ("B").
  7. **A printed row's empty space on a phone: B**, it closes up ("B").
  All in the window since 2026-12-23, with four small things drawn beside B: the two boxes end where their rows end,
  the settings' names in the regular weight, an empty queue with no empty boxes, and the settings on two fixed lines
  (the helper line beside the card setting), so a tick moves nothing. A press that lands just as the rows slide is
  ignored whatever moved them, not only a print job. Pinned by nine tests in `test_print_queue_window_70d1.py` (eight
  red on the window before) and two rules in `test_label_windows_fit_70d_e2e.py`. `11_your_picks_*.png` shows it.
- **Checked against the approved pictures:** a place's window is as P6 and P7 but for one thing ("🏷️ needs
  a new label" sits under a spool's label, not over it); ⚙️ Settings' 📍 Location label defaults and Edit
  Location's 📍 Label default are as W2, with his words since.
- **The 70d agent review (2026-12-23 to 24; his go: "Go ahead an do the review if it fits the window."):**
  five reviewers and two checkers (3.1M tokens), each proving its findings on FCC's real routes with a
  pretend label helper: 65 findings and 2 of the checkers', all confirmed (one red: 📄 Export wrote the
  whole queue, never the ticked rows; 24 orange). Fixed solo in `6313af14` (the queue window), `cb38ca2d`
  (presses and the keyboard), `2be9aa57` and `d147dbd8` (a place's window, Print now, the words), each
  with tests red on `4cfb927d`: `tests/test_review_70d_queue.py`, `_keys.py`, `_place.py`, `_words.py`
  and the board they run on, `tests/label_board.py`. The merged list with what became of each:
  `.captures/g70d-review-2026-12-23/FIXES.md`. The whole offline suite is green on `d147dbd8` (14,951
  tests, 0 red, 2026-12-24), and so are the two windows' fit and contrast tests on dev's page.
- **Three of its findings add to the look he picked, so he saw them first** (one at a time, 2026-12-24; yes to
  all three): (a) a plan knows a spool's label the print queue holds
  already ("in the print queue already, ×3"; Print now printed 4 where it said 2): **yes** ("Yes add the note",
  2026-12-24); (b) a queued place's
  window says so on its first line: **yes, in his words**, with a link ("Yes, but I don't know about the counts
  once line, Something like changes here imidiately effect the print queue, if that is ture. Also, a link to the
  print queue from here might not be a bad idea if the button isn't accessible from here. But if it's too much
  probably leave it."): "Already in the print queue: changes here immediately affect it." The link was built in
  that line and taken out ("I'd perfer a button or something ... We don't do inline linking often (if at all) and
  I don't really want to start a habbit of doing it. Also, the underline makes it look bad."), then a real button
  ("Ok. Lets just add the real button then."): 🛒 Open the queue beside Done, on one row with it on a phone (this
  window closes, the print queue's opens over the location window, and the keyboard comes back to 🖨️ Print
  labels… after it); none when it was opened from the print queue window, where Done goes back; (c) a row, and a place's tile, says when its label prints a letter as
  ? or its words only just fit (none of dev's 568 labels does, 2026-12-24): **yes** ("Yes, add the warning. I'd
  hope that the fonts we used would fully support things like this ... So its a future safty feature."). The
  label font has every accent, ™ ® °, Greek and Cyrillic; it lacks emoji, ★ ✓ ✨ ♻ and Chinese / Japanese (a
  buglist idea: a second font for those).
  All three are in the branch (`5fe8ac31`), with `/api/labels/preview.png` gone: no page asks for one picture any
  more.
- **The finished window, seen whole (2026-12-24): fine, with three words of his built in.** "Um printing on
  computer room seems a bit odd": a sentence names a label printer as a person would, "Printing on the Computer
  room printer" (`fccLabelJobs.thePrinter` and `label_jobs.the_printer`, one rule). "Stating printing in todays
  look seems weird, as there isn't any reference to that other than in settings ... Like Old P-Touch layout, but
  again, makes sense to me, maybe not other users": the dropdown is Layout, Standard or P-touch style, the same
  names in Settings (Label layout), and a place's preview says "Layout changes spool and filament labels only."
  "export and overwried should be denoted as being together for the CSV exports": 📄 Export CSV and Overwrite in
  one frame. "Otherwise, I guess it's ok." His "fall back to ptouch, and csv in settings maybe? but that might be
  a further design refinement" is a buglist item. Pinned by `tests/test_print_queue_walk_70d.py`.
- **The dev run (2026-12-24, on `abd8e7de`): 1,951 tests, one red, dev's data unchanged by it** (found 2026-12-26: only
  986 of them needed dev, and 974 that do weren't in it; every one ran that night, 0 failed) (its queue, buffer,
  print jobs, locations, spools, filaments and manufacturers compared before and after). The red was a race in the
  audit panel's double-click test, older than this group: it drew the report's line from a smaller answer than the
  heartbeat's, so the next beat drew the list again, and a press at that moment opened nothing. Proved by holding a
  press across a beat, then fixed (the case beside it was, in November), all 505 of its cases green. A press lost
  that way can happen to a person too, rarely: a buglist item.
- **Merged to `dev` `6b4d26fc` 2026-12-24** on his word, after a whole offline run on the last commit (14,980 tests, none failing).
- **The 70-series agent review** (70c's `998b9bf1..d16ab476` and 70b's `0043bb6c`, `3e535df8`,
  `420e6b0e`, `007e5931`) ran on 2026-12-22: 26 findings, 25 confirmed, fixed in `bfe388e8` (its notes in
  `.captures/g70-review-2026-12-22/`).
- **Power cuts, 2026-12-20** (15:53, 16:19, 20:49): nothing of the branch lost; dev's
  `data/print_tracker_latch.json` was left as 430 zero bytes (FCC reads it as no latched prints and
  wrote a fresh one at its start). The cause is a buglist item: FCC's stores write a temp file and
  rename it into place without flushing it to disk first.

## Files to touch (expected)

`templates/components/modals_queue.html`, `static/js/modules/inv_queue.js`, `static/js/modules/inv_label_print.js`, `static/js/modules/inv_label_sets.js`, a new `static/js/modules/inv_place_labels.js` (the place's window, loaded once in `scripts.html`), `static/js/modules/help_texts.js`, `templates/components/modals_loc_mgr.html` and `inv_loc_mgr.js`, `templates/components/modals_config.html`, `inventory-hub/routes_state_pulse.py` and `label_sets.py` (the add that takes a plan whole), CLAUDE.md, and their tests (`tests/test_location_label_sets_page_70c.py`, `tests/test_label_*_70b*.py`, `tests/test_own_the_queue_70.py`, the help and contrast tests).
