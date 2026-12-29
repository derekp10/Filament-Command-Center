# Group 72: 🔄 Ask at the Mid-Print Change

**Branch name (when started):** `feature/group-72-ask-at-mid-print-change`
**Estimated effort:** LARGE (~16–24 h, 3 sessions), plus one review round and the full run (~70 min). The sample ~1.5–2.5 h · recording a change on the print ~4–6 h · the engine's report and the route ~3–4 h · the question on the page ~3–4 h · a finished print with no card (72b) ~4–7 h. The proposal's MEDIUM (~6–10 h) was set before grounding. Grounding found two things that cost more:
- FCC asks nothing at a pause today (13.8), so this question can't simply extend the printing question. It needs its own path.
- A finished print charged with no card is a new automatic charge path.

Estimates here have run about 30% low, so plan on the upper half. "Splitting" near the end offers two sittings.
**Risk:** **MEDIUM.** The question writes nothing to Spoolman: it writes FCC's own record of the running print (the latch). Two hazards:
- 72b charges real spools with no card. It runs only when every change on the print was answered and the figures line up; anything else opens the card, as today.
- The hooks sit in the move engine's head write (Groups 39–42, 51) and in the print monitor's latch. Each runs only after the write landed, under the latch's lock, and never fails a move.
**Rules to read first** (`.claude/rules/`): `print-charges.md`, `print-review-card.md`, `moves.md`, `moves-and-undo-writes.md`, `overlays-and-questions.md`, `keys-scanner-and-help.md`. (What this file calls CLAUDE.md's rows, map or conventions is there since Group 74.)

> **Status: `DONE`, merged to `dev` `3d6e6521` 2026-12-29** (built 2026-12-27/28; the branch is deleted; Derek's answers are below). Filed 2026-11-16 (/refresh-groups; Derek approved the grouping the same day: "otherwise this seems fine").
> **Place in the order:** 11th, after 64 🖨️ and 65 📡, which change the same files (`print_monitor.py`, `print_deduct.py`, `cancel_review.js`), and after 62 ⌨️, whose question rules this question uses. Re-ground against their merges before starting.
> **Starts with:** a sample of the question (pictures, Group 59's way, below), then Derek's three calls, asked with the pictures, cold and one at a time. Nothing else waits on him.
> **Grounded** read-only on `dev` @ `95531a6` (2026-11-17). The member is live. One claim in the item is only partly true: FCC's printing question asks only while the printer prints, never at a pause, which is where a run-out swap happens (see the item's row). Grounding also found two small items outside the group (last section). Line numbers drift, so re-grep before editing.

## Derek's answers (2026-12-27, asked one at a time with the pictures)

The pictures are in `review-samples/2026-12-27-mid-print-change/` (git-ignored), drawn from FCC's real page and card code. He took the recommended answer each time.

1. **When FCC asks: right after the move.** The move goes through as today, then the question opens. While the printer prints, the printing question still comes first.
2. **A finished print whose changes were all answered: charged at once, no card.** The card still opens when something doesn't line up. A cancelled print always gets its card, filled in from the answers.
3. **The old spool weighed or zeroed in FCC after it came off: left alone, no card.** FCC charges only the new spool and says in one Activity Log line that the old one wasn't charged and why. A weight change FCC can't place in time (Spoolman's own page) still opens the card. This goes past Group 64's Decision 1, which opens a card with 0 g filled in, only for a change he answered.
4. **The look: B, the two spools as color tiles,** side by side under the words, one above the other on a phone.

5. **Every spool is named with its swatch, its number and its name,** never its number alone (his note on all four pictures: "we really should include the name and the swatch color as well instead of just only referencing the spool id, so it's easier for the user to see what is what"). That is: the question's words and its buttons, the move's two toasts ("Loaded …", "… → your buffer"), the answer's toast and log line, the charge's log lines, and the card's "charge to" box and weighed note. Pictures 5 and 6 show it. A swatch never stands on another line than its number. The other ~160 log lines that say only a number are their own buglist item.

6. **The old spool's record had less left than it used, and it wasn't weighed: no card** (2026-12-29, asked after the group was built, with the card's picture: "I think 1 is fine. If it's wrong, and theres still something left, a re-weigh would fix it, with a weight update I think."). #42 gives what its record had, and one line says how much was charged to nobody. The card still opens where another spool may owe those grams: a change made as the print went on, or the spool on the toolhead at the end (the printer may have gone on from a spool joined to it). A review's Apply still asks as it did.

Settled with the pictures: the title is "🔁 RCOI-5 changed mid-print" ("mid-print" never breaks across two lines), the old spool's tile says "38g before this print", and the hint reads "Enter or Esc leaves it for the print's review".

## Re-grounded 2026-12-27 (`dev` @ `5c318d6d`)

Read against today's code before building. Nothing is built yet.

**What 72 waited for is there:** 62 (a question holds scans, its yes waits 700 ms, its keys are heard on the document), 64 (the start snapshot whatever the flag says, the park read with each head's `used`, one spool-list read per edge, a cancel's progress at least its last swap's point, the end check, Decision 1 and the swap stamps `at` / `back_at`) and 65 (the lost-contact stamps, a card worked out again, `uncharged_print_for`).

**The line numbers below are stale:** find the functions by name. What this file sends to CLAUDE.md's rows or map goes into `.claude/rules/`.

**New for Derek's call 2:**
- **The everyday run-out.** The old spool lands in the scan buffer and is usually zeroed right away (inv_core.js, "THE SAME-SLOT SWAP'S OLD SPOOL"). As filed, "a spool weighed after it came off" opens the card, so the usual run-out would open it every time. FCC's own weighing is stamped (`weigh_stamps.weighed_after`, `_swap_left_at`), so the order is known: the scale already counted that spool's share. Proposed: charge it nothing, charge the new spool its stretch, say so in one loud Activity Log line, no card. A weight change FCC can't place still opens the card.
- **An eject at a run-out, then the load.** The park read keeps the old spool's `used` (`park_heads`), so `from_used` comes from there and this case needs no card any more. A pause from the printer's menu has no park read, so there it still does.

**Races to build against, each pinned by a test:**
1. An answer during a park also updates that head in `park_heads` (`sid`, `sids`, `used`): the resume's diff and an end from the prompt are both made against it.
2. A PRINTING tick pops `park_heads` into a local before the resume's diff: an answer landing between the two must not be recorded twice.
3. The resume reads the heads off the lock. A move noted or answered after that read began must not give a reverse event (#229 → #42): the diff skips positions changed since.
4. The resume capture's comment in `_track_print_edge` says it is safe only with one writer. The answer is a second one: revise it.
5. The tick saves its copy of the latch after the lock, so an older copy can overwrite an answer's save: number the saves. The copy is shallow, so a request thread replaces `swap_log`, `start_spools` and `pending_changes`, and never changes them in place.
6. A print that ended within the last poll still reads PRINTING on the latch: check the printer's state (the move's own probe memo) before noting a change.
7. An event answered before the resume has no `back_at`: the resume tick fills it.
8. `from_sid` follows the chain (`_start_mapping`), or `_chain_break` refuses the split.
9. A job change pops every per-job key: `pending_changes` and `print_answers` join that list.
10. The undo record's `print_changes` survives the chain's fold and Group 69's retry copies.

**Also:**
- An answer's words promise a split or a charge only while print-file downloads are on (`_downloads_on()`; dev's are off).
- `uncharged_print_for` reads only the queue and the reviews: it has to learn the latch's swap events and pending changes.
- Two questions can meet (a create that places several spools): `askPrintChange` waits until no other question is open.
- An `unplaced` cut on a cancelled print's card (pre-filled with a note, or a set) is a builder's call.
- Canaries added since: `tests/test_inline_handler_args.py`, `tests/test_page_log_escaped.py`, and the rule for a question's answers and a double click (`fccClosingClick`, 2026-12-27).

**Read first:** [64-print-end-hardening.md](64-print-end-hardening.md) and [65-print-watch-first-steps.md](65-print-watch-first-steps.md) (what 72 needs from each is below), and [62-questions-scans-double-clicks.md](62-questions-scans-double-clicks.md) 62.2–62.4 (a question's scan hold-off, its 700 ms arming and its keys).

## Worked out while building (2026-12-27/28)

What the build does where it goes past, or changes, the calls below. For Derek to know at the wrap-up: 1, 2, 16, 21, 22 and 24.

**The change on the running print (72a)**

1. **Where "here" is, for a spool scanned while the printer prints** (changes Claude's call 4). A spool can't come off a moving toolhead, and at a run-out the print is often resumed first and the spool scanned after. So the latch keeps the pause the print last resumed from (`last_pause`), and a change made while printing is cut there, unless a change of that head was already recorded at it. With no pause seen, it is cut where the print is now, as call 4 says. The question names the point it means. A scan made before the monitor saw the stop takes the stop's own figure when the print goes on.
2. **A head that changes again while its last change waits for an answer.** A wrong scan put right within five minutes, with no stop of the print between them: the spool in between never printed, so the new change stands for both (`instead_of`), one question from the print's old spool to the one on now, and the old one back on leaves nothing to ask (a log line says so). After a stop, or later than that (55), the older change is kept as a swap with no mark (`_keep_unanswered`), and the review asks. Before that rule, #229 scanned after a resume with no answer and #42 back on at a later stop charged #42 the whole head, with no card.
3. **An answer is a swap event** (`asked: "came_off"`, its `key`, `from_used` / `from_used_at`, `unplaced`) **or a corrected start.** One the resume capture had recorded already is replaced by the answer's own, with the change's cut. The swap log stays in the print's order, numbered afresh. Two pauses at one percent are told apart by when, and a second change at one prompt is no second run-out.
4. **The park read stays as it was read.** `answered_heads` keeps the spools answers put on heads since, and every use of the read applies them (`_park_as_answered`): the resume's comparison, an end from the printer's prompt. (Since 51 with the moves made at that stop too.)
5. **A heads read races a move.** `head_changed` keeps when FCC last moved a spool onto a head, or took or took back an answer about it; the resume capture skips a head changed since its read began.
6. **The latch file is saved in order:** `_save_latch` copies and writes under one lock, for the tick and for an answer alike, and waits for a restart's recovery to finish. Until that is done an answer is refused as "FCC is still starting".
7. **"Not sure" stays an open change** (`said`), so a spool that came off can still be told "isn't charged yet", and Undo can drop it.
8. **Undo** puts the head's record back only while it still is what the answer left (`print_answers` keeps before and after); otherwise the answered swap loses its mark, so the review asks, and Undo's question says so. An event the monitor recorded itself is never deleted. Undone after the print went on, the move counts as never made.
9. **FCC lost sight of the print** (now, or since the last pause it saw): "came off" is recorded with `unplaced: "unseen"`, and a print with such a swap asks for that head as a set, with no split filled in. A change made while the print ran, with no stop near and no answer, is `unplaced: "printing"`.
10. **Names:** the change keeps both spools' names and colors, so its words never wait on Spoolman. `state.name_spools` draws them in a log line, `fccNameSpools` on the page.
11. **"Isn't charged yet"** holds for every spool FCC has down for a print still running, on a head or taken off one (`print_monitor.running_print_for`, asked by the route: `print_deduct` never imports `print_monitor`).
12. **Asks nothing:** a head that shares its position with another (an MMU's), a re-scan onto the spool's own head or slot, a spool FCC never saw go on (one log line, and the review asks).

**The question on the page**

13. For its first 700 ms only a scan answers it, not Not sure, not Escape; a held Escape never does. (Call 13 let Not sure take a click at once: a second Enter meant for the window under it answered unread.)
14. It waits its turn: another question, the slot picker, a loop still placing spools, a box somebody types in (2 seconds after the last key), a weight reading (20 at most), a scan on its way, an answer still out. An Enter ends that wait. The move's own toasts are held under it and said again after.
15. It gives the keyboard back to what had it. Weigh questions wait for it. A refused answer leaves a WARNING line; one that got no answer says FCC can't tell.

**A finished print with no card (72b)**

16. **The card still opens** for a spool that printed on two heads; one weighed while FCC still had it on its head, or after it went back on; a change with no figure in the print's file; one FCC couldn't see. The card's first line says which.
17. A spool weighed at the pause, before the new one was scanned, counts as weighed after it came off. The spool on the head at the end, weighed after the print ended, holds only its own share, as on any head.
18. A stretch with only the filament in the printer's path is no print. An unused head's weighed spool is nobody's business. Of two spools held on one head, the one FCC can't place asks.
19. A spool FCC can't read at its own charge gets a row of its own on the uncharged-grams card (`unread`). A spool whose record had less left than it printed still opens that card, as before.

**The review card and the log**

20. A card keeps the names of its spools as they were when it was made or changed (`spool_names`). An older card keeps its words, with the row's own name in its "charge to" box. The Apply's lines name their spools too.
21. On a phone a row's name has a line of its own (the grams box lay over it), and the spool boxes take the width their line has.

**What the second review round changed (2026-12-28, 4 reviewers, and one of the first four again)**

22. **A spool weighed while it was on the head was charged those grams again, with no card.** Four ways to get there: the new spool weighed on its head mid-print; "FCC had it wrong" about a spool weighed at that very stop; a weight typed on Spoolman's page before the new spool was scanned; and one spool's short record adding to the other's held line. The latch now keeps what each spool had used when it went on (`start_used`, `to_used`, `on_used`). A spool weighed at the stop FCC is told about is charged only the rest; anything FCC can't place asks.
23. **The card's own row says it**, not only the card's first line: it said "Just Confirm" over a row that would count the print twice. A cancelled print's card too, answered or not.
24. **Two heads changed at one run-out, on a printer with a path value** ("Runout path filament", 4.2 g on the XL): FCC can't tell which spool ran out, so the card opens. Both were charged the remnant.
25. **A scanner that ends a scan with two Enters** answered the question by its code, and the second Enter saved the weight still being typed in the box under it. And a label scanned within 0.7 s of an answer was swallowed.
26. **With "FCC owns completed-print deduct" off** (a new install) the words promise a cancelled print's review only.
27. **A card kept because a write was refused** no longer says FCC still asks about a change.
28. **A move on its way while another page answered the question before it** (#300 onto the head whose question about #229 is answered meanwhile) was noted nowhere and never asked about: an answer marked the head as changed (`head_changed`), and it isn't.
29. **A new line in a note** counted as the end of typing, so the question opened over it and took the rest of the line.
30. **Two stops taken for one.** FCC didn't see the print between them (the printer out of reach, or FCC itself down), and kept the first one's time with the second one's percent. #42, weighed at the first and put back, read as weighed after it came off at the second, and its 27.92 g in between went to no spool, with no card. A stop's percent stays as it is, so a higher one after looks the printer didn't answer is another stop.
31. **A print FCC first saw some time after it began** charged a spool weighed before that look twice (14.32 g). Its card always asks, and says so.
32. **A scan the printer itself didn't answer** was cut at the pause before the one it stood at (15.26 g on the wrong spool). It asks.
33. **A spool on a toolhead that never changed**, weighed during a print whose other change was answered, was charged on top of the scale, with no card. The card opens and its row warns. (With no such change in the print it still is: older, on the buglist.) And a spool that printed on two toolheads, the first one empty at the end, opens the card.
34. **A charge cut off midway** (a bug, FCC stopped) said only that it may have charged "the spools". With no card nothing named them: the ❌ line now says which spools it charged, and which it didn't.
35. **Small ones:** a card whose rows name their own spools said "pick the spool that took it" (now "Apply it again"); its grams boxes cut their last digit in the largest text size; a weighing before the scan that put a spool back was said to come after it, and asked for nothing.
36. **A print FCC never saw go on read as one that stood still.** #42 went back on at the stop at 70%, the print went on and ended out of FCC's sight (or while FCC was down), and #42 was weighed after that, so the scale had all of it. The card called that weighing one from "before the print could go on" and filled in 26.28 g again as certain. The scan that put it back now sets the moment, and a spool weighed after it went back on is filled in without the grams from before it came off.
37. **"FCC had it wrong" answered first and the spool weighed after it** charged those grams twice, with no card (30.08 g; 24 to 72 g over later weighings). Weighed at that same stop, the print is charged right with no card; weighed later in the print, its card opens and says why. Undo still takes the answer back. Checked over every order of answer, weighing, undo and later change around two stops: 193 of 3,995 came out wrong before, none of 15,975 after. Its log line and its card's row no longer say that such a spool "left RCOI-5 at a swap": it never did.

**The last check of those fixes (2026-12-28; one agent, 203K tokens, and its random prints run again on the fixed code)**

38. **Five rarer ways to the same double charge, with no card**, all closed (up to 31.6 g in the made-up prints): after "FCC had it wrong", that spool's weight typed on Spoolman's page (which leaves no stamp), or the spool weighed right before FCC went down till the print had ended; with that answer the print's only one, another toolhead's spool weighed or typed mid-print; a weight typed on a toolhead that never changed, beside an answered change; a new spool weighed at the pause and its weight typed elsewhere later. Each opens the card, and the spool's row says why. What the print's start had (when, and what each spool had used: `_began_with`) now rides a finished print to its charge.
39. **Rows that said they knew, and were wrong.** A spool moved to another toolhead at a stop read as gone ("0 g" filled in, 54.2 g due) when the toolhead it went to was scanned first: a stop's changes are read together now (`_by_stop`). One weighed on the way and typed again later claimed the rest for certain, under a banner that said FCC can't tell. And the wrong label scanned at a later stop hid, on a cancelled print's card, that a spool was weighed after its share ended. (Reading a stop's changes together first lost one of its own: a spool put right and weighed at a stop, whose successor was scanned as the print went on at the same percent, had no word on its row. Random prints compared with the version before showed it, and it is fixed: what a spool printed ends at the first change that took it off there.)
40. **Untrue words.** A print where no spool changed and one was only weighed has a title of its own ("⚖️ … a spool's weight changed mid-print"), and a file with no figures no longer gives "RCOI-5's spool was swapped during the print (#229 to #229 at ~42%)" (`_swaps_that_split`).

**The check of what 38 to 40 changed (2026-12-28; one agent, 320K tokens, about 6,300 random prints of its own)**

41. **A spool on two toolheads in one print, weighed after it came off the second** (a spare that waited on another toolhead, two that trade places) had a card row with no mark, its box filled in with 12 to 40 g the scale already had. The marks went by the log's last swap for a spool, and a toolhead it had left empty gets its own swap later, or never. What the row's own stretches say is the last word now (`_row_mark`, each stretch on its own toolhead: `_row_stretches`), and a weighing after the end is found by spool, not by the row's first toolhead. (The first version of that said of a spool weighed on its toolhead, while the one it had left before got its next spool, that it had left the print: 0 g filled in, 23 g due. Fresh random prints showed it the same morning: the log's swaps are followed spool by spool now, `_off_and_on`.) And a spool lent to another toolhead and back: a spool on two toolheads isn't split, so its own toolhead's row has all its grams, with no word of a weighing on the way, or "after its share of this print ended" and 0 g for one after it was back. That row warns now: it names the spool on that toolhead at the end, so it is judged over the whole print.
42. **Spoolman silent as the print ended** also dropped what FCC had kept of its start: with "FCC had it wrong" the only answer, a spool weighed on another toolhead was charged all its grams again, with no card (50 g). It asks now.
43. **Small ones:** "swapped (#229 to #229 …)" was still said for a file with several tools on a printer with one toolhead, and when the printer was out of reach at the scan; a spool loaded mid-print on an empty toolhead was "weighed while FCC had it on" it; a card asked to go back before a weighing called it a change; a weight typed for a spool that was taken off before the new one was scanned, or a spool refilled to 0 g used, went unsaid on its row.

**Found while the older gap beside it was closed (2026-12-28; branch `fix/weighed-mid-print`)**

44. **Two stops at one percent of a print** kept their changes in the wrong order when the first was answered after the second: 60.7 g in no spool's name in one of 34,000 made-up prints. They go by when the printer stopped now (`_in_print_order`).
45. **Words of a spool weighed after it came off.** On a cancelled print's card its box said "Weighed after this print ended", and so did the Apply's toast and log line, though the print had gone on for hours. And a card opened because Spoolman didn't answer as the print ended said nothing of a spool weighed meanwhile (`_mark_weighed_rows` without a read of the heads).
46. **An update of FCC in the middle of a print,** either way (prod's version to this one, and back), was played through 1,900 made-up prints: the running print's record is read by both, and nothing is lost that the first version had kept.

**Found by the reviews of that branch (2026-12-28)**

47. **A spool weighed while the printer was out of FCC's reach** passed for one weighed before the print went on. #229 went on at the stop at 42% and the change was answered; the printer then didn't answer for over two minutes, the print went on, #229 was weighed at the next stop, and only then did the printer answer again. Its first look was taken for the moment the print went on, so 27.92 g were charged on top of the scale, with no card. The running print's record keeps when FCC last saw the print stand (`stood_at`), and a weighing after that asks. Not at a stop whose percent hasn't moved: the print had only just gone on.
48. **A print whose toolheads FCC couldn't read as it ended** (Spoolman silent for a moment) had a card that forgot the changes: a cancelled print's gave the new spool the whole toolhead's grams though the change was answered; a finished one's did so where FCC couldn't place the change, and gave two spools down for one toolhead all of its grams each. Both cards read the toolheads late now, only to check them, and if Spoolman never answers they go by the print's own record of its spools.
49. **A second scan before anyone answered the first** kept what the first one's spool had used, so #300, never weighed, read as one whose weight had changed during the print.
50. **A spool scanned before FCC read a prompt's toolheads, with no answer** (scanned in the seconds before FCC's next look, at a pause that turned into a prompt, or after an earlier pause): that read had the new spool on it already, so the resume recorded no change and the card asked how to split what FCC could split itself.
51. **A wrong scan put right, with FCC's read of the prompt's toolheads between the two.** At a run-out #229 was scanned by mistake, FCC read the toolheads, and #42 was scanned back (or the move undone): against that read #42 looked like a spool put on in #229's place, so the whole print waited on a card to split a toolhead that never changed. With the right label scanned next instead, an answer given once the print went on was refused. FCC keeps which spools it moved on at the stop the print stands at (`stop_moves`): where the read names one of those, or finds the toolhead empty in between, FCC's own record says what fed the print. A cancel at such a prompt names the old spool too. Undo no longer takes FCC's own correction of a stop's percent for a change somebody made.
52. **"FCC splits its grams at the change"** was said as the print went on for a change FCC can't place in it (a spool scanned as it printed, or out of FCC's sight). It says that it can't tell where the spool came off, and that the review asks.
53. **A spool FCC was told right about at a stop and weighed there, its replacement scanned once the print went on.** The weighing's own mark, a swap from the spool to itself, was taken for a change at that pause: FCC had the spool come off where the print was by then, and charged it that stretch on top of the scale, with no card. It comes off at the pause.
54. **A label scanned onto the wrong toolhead, answered, and put right at that stop.** The card of a cancelled print was filled in for neither toolhead ("#229 also printed on another head", 0 g of it), a finished print asked which of two spools had run out, the old spool got the path's remnant though it never left, and a row named the wrong toolhead. A spool that goes on from the stop it came off at didn't run out there, and one that printed nothing on a toolhead isn't on it.
55. **The next stop's label, scanned before FCC saw that stop.** #42 came off at 42% and #229 was scanned once the print went on, with no answer. At 80% #42 went back on (or #57 went on), its label read in the seconds before FCC's next look. By item 2 as it first was, #229 passed for a wrong scan: the spool in between was forgotten and the toolhead's grams all went to the one on it at the end, with no card. (Before this group a card asked, so it would have been a step back.) A scan is a slip only within five minutes (`_AT_ONCE_S`) of the wrong one, or of the print going on with that spool. Later, the older change is kept with no answer, and the review asks.
56. **Which stop a label belongs to, when nobody answered.** One scanned long after the last stop and within five minutes of the next is the next one's (`_stop_since`): it was cut at the stop before, up to half a print off. With neither near, it stays at the last stop, as the question says; with no stop before it, the review asks how to split. "It came off at that pause", told only once the print has stopped again, about a label scanned long after that pause, asks too.
57. **"FCC had it wrong: #300 has been on it since ~42%"** also answers for the change at 42% nobody had answered for. The review asked about it all the same.
58. **A spool whose question was still open, moved off and back at a later prompt,** was on no row of a cancelled print's card (item 51's `stop_moves` took it for one that had only just gone on): 56 g said nowhere. It fed its toolhead since the print went on.
59. **What a cut-off charge's ❌ line says** (34) goes by FCC's own record of its charges. By the spool's used weight, a weighing after it came off and another print's grams both read as "was charged", and with Spoolman still starting (a power cut) the line named nobody.
60. **Small words.** The question's tile said "870g before this print" of a spool weighed at an earlier stop of it. The line as the print goes on promised a split for a change nobody had answered for: the card is only filled in with it. The help said a finished print with every change answered never gets a review.

**Found by random prints with a scale** (2026-12-28, evening: the made-up person of the last look also weighs spools, truly, at any moment)

61. **A spool moved to another toolhead and weighed at that stop** had left both, for a card, when the first one's label had been read by mistake and put right after the second one's: "the scale already counted its 61.60 g", with 0 g filled in, though it printed 55 g after that. At a stop each toolhead has the last spool it got, as the split has it, and of two that got one spool, the later (`_off_and_on`).
62. **"FCC had it wrong" means since that toolhead's last change of spools,** whatever was weighed meanwhile. A mark for the spool FCC had there by mistake counted as one, so "#243 was on it all along" was recorded as "since ~43%", and nobody was charged for the part before. Such a mark goes with its spool (`_put_right`), and the question's "since" passes over marks (`_on_since`).

**Found by the outside look at 45 to 62** (2026-12-28, night)

63. **A slip is one within five minutes for a label read as the print runs too.** With no stop near, FCC took it for one however late it was put right. But the first label may be the wrong one, read at the stop, and the second the right one, read when he saw it: #300 was on RCOI-5 from 42% to 70%, and once #229's label was read for the stop at 70%, #229 was charged #300's 27.92 g, with no card (`_may_have_printed`).
64. **A label read just before a stop, then changed again at it.** The first one is that stop's (56), but while the print still stood there FCC cut it where the print had been when it was read, and the card filled in grams for a spool that printed nothing (`_stop_since` gives the stop itself, and `_noted_swap` its figures).
65. **Undo of a scan FCC had taken for a slip put right.** The change that scan had closed was gone for good: 22.4 g on the wrong spool with no card, or a card split at 70% instead of 42%. FCC keeps it, Undo opens it again, and the Activity Log says so.
66. **Undo at the stop of a label read just before it.** The old spool never left, but FCC's look at that stop had read the new one, so the whole print waited on a card to split a toolhead that never changed. Within five minutes the toolhead counts as unchanged; later the review still asks.
67. **An answer promised a split its card then asked about,** when FCC couldn't place an earlier change on that toolhead, or couldn't see the printer as the print began. The answer's line gives that reason now (`_asks_anyway`).
68. **At which stop, once more** (56). A change FCC can't place at one of two stops was called "swapped while it printed" on the card. It says "at one of its stops" (`unplaced`: "stops"). A later "FCC had it wrong" on that toolhead dropped the doubt, and the toolhead was split at the first stop with no card, though FCC had said that the review asks. It asks.
69. **"Its review asks when the print ends"** was said as the print went on, also when an answer could still settle it, and of a toolhead the print doesn't use. The lines add "if the print used it", and "and nobody answers first" while the question is open.
70. **Undo of a second label read as the print runs** opened the first one's change again at the second one's place in the print. It keeps its own.
71. **A wrong label read at the stop and undone once the print has gone on** opened the change before it as if the print still stood there, so the next stop's label was taken for a slip put right, with no card (27.92 g on the wrong spool in the test). What an Undo can open again is told that the print goes on, as the open changes are (`_while_it_stands`).
72. **An answer undone once the print had gone on** put the change before it back as one made while the print still stood, so the next stop took it for its own: #42 was charged up to 70% instead of 42%, with no card. 71 again, for the copy of a toolhead's record that an Undo puts back. Now every copy the print keeps of a change is told that the print goes on (`_while_it_stands` walks them all).
73. **A wrong label undone at a stop where FCC had been told that its record was wrong** dropped what that answer still waited for, the spool's weighing: the whole print waited on a card. (`_never_left` keeps it.)
74. **"… and nobody answers first"** (69) was also said where no answer could settle it any more: after "Not sure", with an earlier change of that toolhead unanswered, and for a change FCC can't place at one of two stops (`_can_still_settle`).
75. **Each condition of 63 to 71 was broken on purpose** to see a test fail. One did nothing and is gone (an Undo asked whether the resume had recorded the change); five more tests hold the others, among them the printer's path at a run-out whose label was read early, and two run-outs within a percent.
76. **"It came off there", told after a stop FCC never saw** (the printer didn't answer, or FCC was down), was taken for the stop before it: #42 was charged up to 42% where it had printed up to 70%, with no card. The review asks at which stop, as it does after a stop FCC saw (56); a label read within five minutes of a stop is still that one's.
77. **Undo of a scan taken for a slip said "FCC can't take back all you told it about it"** where nobody had told FCC anything. It says only that the toolhead changed again and that the review asks.
78. **A wrong label answered as the print ran and undone at the next run-out's prompt** still opened a card: FCC had read the wrong spool on the toolhead as that stop began, and took the Undo for a swap there ("#42 to #229 at ~42%, then #42 to #229 at ~70%"); a print cancelled there got a card without the right spool. At a plain pause FCC reads no toolheads, so the tests had missed it. A spool an Undo takes off again counts for nothing in that stop's read, like one FCC itself moved on there (`stop_moves`).
79. **"… and nobody answers first"** (74) was also said for a print FCC first saw after it had begun, whose review asks where a spool came off whatever the answer.

**Considered and left as is:** an answer that promises a split though its print may still get a card, for another toolhead changed at the same run-out or a spool that is down for two toolheads (FCC can't tell before the print's end whether the print uses the other one; the card says why it asks); a toolhead FCC had empty as the print began that takes two spools during it (older, on the buglist); a spool weighed on the shelf and then loaded on such a toolhead, beside an answered change (the card opens with the right grams: FCC can't know the spool wasn't on it before); a spool that left its first toolhead empty and is weighed later, the file using both (that toolhead's grams stay in doubt: nothing is kept when a spool goes back on a toolhead it had left); a spool with no total weight anywhere, weighed at the pause and typed on Spoolman's page later (24 g, tried); the few milliseconds between a head's write to Spoolman and its note on the latch; an open change put back within the last 10 s before the monitor sees the print's end; an answer given on another page between Undo's question and its Yes; toasts that flash between two questions; a second slot scan already sent, whose question then stands over this one; an old `last_pause` after a rollback and a new upgrade; a question on a screen 320 px wide (its codes' row is 15 px wider); a run-out whose resume couldn't read the heads, its mark left for the next stop (older, and that change has no answer, so the review asks); a spool put on at one stop and scanned after a later one (cut at the later one, as Claude's call 4 has it, and the question says which); two stops 1% apart with the scan in the seconds before FCC saw the second (0.8 g); a cancelled print's card with a weight typed on a toolhead that never changed (its row fills in the grams with no warning, as before; on the buglist with the older gap); a weight typed before anybody told FCC that spool was on the toolhead (FCC has no earlier figure to compare); a run-out's old spool taken off in FCC within about ten seconds, before FCC's first look there (what it had used by then isn't kept, so a finished print's card opens with the right grams); an Undo of a move from before the print, pressed before that look, and a wrong label put right before FCC's first look after two minutes out of sight (a card for a toolhead that never changed; older); a print waiting for its file, with a spool weighed at a stop, when prod goes back to an older version meanwhile (the old code reads the weighing as the spool leaving: before a rollback, let waiting prints finish, or check them once); the next spool's label read while the printer still prints, and then an old scale reading typed for the spool still printing (it can't have been on a scale: FCC takes it as weighed after it came off, and what it printed between isn't charged. The likely case is an empty spool zeroed a little early, which is right so).

## Items covered (quoted from `Feature-Buglist.md`)

| # | Buglist item | Direction |
|---|---|---|
| **72.1** ✨ | *"Ask at the time of a mid-print spool change: "did #42 run out, or was the assignment out of date?" (Derek, 2026-11-11). Since the print-end hotfix (`main` `102d234`, 2026-11-12), a head whose spool changed DURING a print always asks at the print's review: a recorded swap is split there for him to confirm, and a change no swap explains is held as a set to split by hand. Derek wants the question asked when the change is made instead, so the deduct can run with no review afterwards. The INDX's toolhead is one unit, so a change at a used head that no recorded swap explains is a change made in FCC during the print, a swap at a pause too short for the 10 s poll to see, or a stale assignment, never a reload of a parked tool. It would build on the move doors' printing question (Group 39's `active_prints`, `window.confirmActivePrint`), the swap record on the latch (`swap_log`, 22.3(b)) and the review's sets: for example, "it ran out" records a swap at that point, and "it was out of date" says the new spool had the head all along. Its own group."* | **Live; one claim partly true.**<br>**True:** a finished print with a changed head goes to the 🔁 card (`print_deduct.py:2187-2221`); a recorded swap is split there; a change no swap explains is a set (`:1501-1504`); a cancel FCC can measure always gets a card (one it can't measure keeps a 0 g ledger entry and a "weigh the spool" line, `print_deduct.py:3267-3287`). The swap log is written only at a resume the 10 s poll saw (`print_monitor.py:772-790`, `:1063`), so a change made in FCC while the printer prints records nothing until the end. (A fourth source of an unexplained change: any pause while `fcc_owns_completion_deduct` is off, since the capture is gated on it. On prod it's on.)<br>**Partly true:** the printing question fires only for PRINTING, PAUSING or RESUMING (`prusalink_api.py:507-515`, 13.8). At PAUSED, ATTENTION or BUSY a move asks nothing, so the run-out case has no question to build on.<br>**Direction:** ask right after the move (Derek's call 1), with three answers. "It ran out" records a swap there; "it was out of date" replaces FCC's record for that head. A finished print whose changes were all answered charges with no card (call 2). |

## The sample (first, before any build)

Group 59's way. Make before / after pictures in `review-samples/<date>-mid-print-change/` (git-ignored):
- **Data:** dev's real data (the 🦝 Core One INDX, RCOI-5, INBXX-1 slot 5, #42 and #229).
- **Sizes:** 1600×1300 at Standard and at Extra Large; the question also at a phone width (390 px).
- **Nothing is committed** but the eventual build.
- **How to draw them:**
  - The "after" questions: from a prototype, the real `window.confirmActivePrint` on an `isolated_page` with the new options added in a scratch copy.
  - The cards: from records the real code writes, as the hotfix's pictures were made.
- **Walk Derek through them** one at a time, with labelled crops, then ask his calls below.

What to draw:
1. **Before: a run-out at a pause, today.**
   - The INDX is paused at ~42% of a print. #229 is scanned into INBXX-1 slot 5.
   - FCC asks nothing. The toasts say #229 is on RCOI-5 and #42 went to the buffer.
   - At the end, the 🔁 "spool changed mid-print" card waits for Confirm, with RCOI-5 split ("start → 42%, ran out" / "42% → end").
2. **Before: a record fixed while printing, today.**
   - The yes / no: "⚠️ 🦝 Core One INDX is PRINTING … Loading #229 onto RCOI-5 unloads #42, so FCC stops charging this print to #42. Continue?"
   - At the end, the card's RCOI-5 set: two empty grams boxes and "FCC saw #42 when the print started and #229 when the print ended, but not when it changed: split the 84.3 g between them, or put it all on one."
3. **After: the question, look A (words only)**, right after the move of picture 1. It shows the title, the words, three buttons with a QR under each, the hint and the ?, with the first focus on Not sure.
4. **After: the question, look B (two colour tiles).** The same question, with "This print had" and "On RCOI-5 now" as colour tiles (`window.fccSpoolTileHtml`, Done's question's look).
5. **After: what each answer says** (its toast and Activity Log line). Then the print's end with no card (72b): the two ✔️ lines for RCOI-5 and the ✅ summary.
6. **The question at 390 px and at Extra Large** (look B).

Proposed words, built from the user's own data (Derek's to change):
- **Title:** "🔁 RCOI-5 changed mid-print".
- **Words, paused:** "🦝 Core One INDX is paused at ~42% of job 1142. This print had #42 on RCOI-5, and #229 is on it now. Did #42 come off here?"
- **Words, printing:** "… is printing (~42% of job 1142) …".
- **With contact lost (65.1):** "FCC last saw this print at ~30% (14:02)."
- **Buttons:**
  - "#42 came off here": the yes slot, amber;
  - "FCC had it wrong: #229 was on it all along": the store slot, cyan;
  - "Not sure": the cancel slot, grey, with the focus.
- **QR captions:** "📷 Scan: it came off here" · "📷 Scan: FCC had it wrong" · "📷 Scan: not sure".
- **Hint:** "Enter or Esc: not sure (its review asks when the print ends)".
- **After each answer:**
  - "🔁 RCOI-5: #42 came off at ~42% of job 1142, and #229 prints from there. FCC splits RCOI-5's grams there when the print ends."
  - "🔁 RCOI-5: #229 was on it all along in job 1142 (FCC had #42). FCC charges #229 for RCOI-5."
  - "🔁 RCOI-5 changed during job 1142. Not answered, so its review asks when the print ends."

## Decisions

### For Derek, with the sample (cold, one at a time)

**Call 1: when FCC asks.**
- **What it is.** You put a different spool on a toolhead while its printer is in the middle of a print. FCC can ask what that change means for the print's charge: did the old spool come off here (it ran out, or you swapped it), or was FCC's record wrong?
- **Where you'd see it.** On the dashboard, right after a move onto a head. That covers a spool scanned and then a slot or head label, a Quick-Swap tile, a drop on a head in the Location Manager, the Printer picker, and a Location change in the wizard.
- **A real example.**
  - Job 1142 prints on the 🦝 Core One INDX. At ~42%, RCOI-5's spool #42 runs out and the printer pauses.
  - You put #229 in INBXX-1 slot 5 and scan it in. FCC loads #229 onto RCOI-5 and takes #42 off into your scan buffer.
  - Today FCC asks nothing at a pause. When the print finishes, a 🔁 "spool changed mid-print" card waits in 🛑 Review for you to confirm RCOI-5's split.
  - Had you fixed FCC's record while it printed instead, that card would ask you to split RCOI-5's grams by hand.
- **Options.**
  - **(a) Right after the move.** The move goes through as it does today, and the question opens at once, with three answers. It has no Cancel, since the move is done: Undo Last Move takes the move back, and forgets the answer. While the printer prints, FCC's printing question still comes first, as today, and this one after it.
  - **(b) Before the move, inside the move's own question.**
    - The move waits for your answer, and Cancel moves nothing.
    - At a pause, where FCC asks nothing today, every load onto that printer's heads waits on a question first.
    - It changes the move questions every door shares (Groups 39–42).
    - Quick-Swap and the Printer picker would still ask their own question before it.
  - **(c) Keep asking only at the review**, as today. Nothing is built.
- **Recommendation: (a).**
  - The move never waits, and at a run-out you want FCC's record right away.
  - Nothing that guards a print goes away.
  - The move questions every door shares stay as they are.
- **If you don't answer:** (a).

**Call 2: a finished print whose changes you answered.**
- **What it is.** When the print finishes, FCC can charge each spool its share at once, with no card, provided you answered every change made during it.
- **Where.** 🛑 Review and the Activity Log.
- **A real example.**
  - You answered "#42 came off here" at ~42%. Job 1142 finishes, and RCOI-5 used 84.3 g.
  - FCC charges #42 30.1 g (start to ~42%) and #229 54.2 g (~42% to the end). The figures come from the print's one download.
  - FCC writes one Activity Log line for each spool.
- **Options.**
  - **(a) Charge it at once,** with one line per spool. FCC still opens the card whenever something doesn't line up:
    - the head held another spool at the end than the one you named;
    - a spool can't be read;
    - a change you didn't answer;
    - a spool weighed after it came off;
    - the old spool came off in a move of its own before the new one went on (an eject at the pause): FCC then kept no weight for it from that moment, so it can't rule out a weighing.
  - **(b) Always open the 🔁 card,** pre-filled from your answers, for a one-tap Confirm.
  - **(c) Split by when the change was made:** (a) for a change made at a pause, (b) for one made while the printer was printing.
- **Recommendation: (a).** It is what you asked for ("so the deduct can run with no review afterwards"), and FCC falls back to the card whenever the numbers don't agree.
- **If you don't answer:** (a). If he picks (b), 72b shrinks to a card note (see "Splitting").

**Call 3: the question's look (pictures 3 and 4).**
- **What it is.** The question names two spools: the one FCC had for the print, and the one on the head now.
- **Where you'd see it.** The question that opens right after the move (call 1).
- **A real example.** After the run-out above: look A says "This print had #42 on RCOI-5, and #229 is on it now" in words; look B draws #42 and #229 as two colour tiles under the words, each with its name and grams.
- **Options.**
  - **(A) Words only:** the move questions' look.
  - **(B) The two spools as colour tiles:** the look of Done's question in an audit, which you chose on 2026-11-03: "a vibrant list of data where an out of place color might spark a memory".
- **Recommendation: (B).** The colours tell #42 from #229 at a glance, and a wrong spool stands out.
- **If you don't answer:** (B), a look you already approved.
- **Also welcome, not waited on:** the buttons' words.

### Claude's calls (for veto)

1. **What asks.** A spool written onto a toolhead by an FCC move, when all of these hold:
   - that head's printer has a print latched (`print_monitor._PRINT_TRACKER`: a job id and a file, the printer not idle and not ended);
   - the latch has a start snapshot;
   - FCC's record for this print names another spool on that head.

   A park alone never asks. Prod's November log has four parks at ATTENTION, none with an FCC move. A tool change inside the print never asks either: the INDX's own tool changes move no spool in Spoolman.
2. **What doesn't ask.**
   - A spool only taken off a head (eject, Return, a move away, force-unassign). The load that follows asks, naming the spool FCC had for the print.
   - A head with no spool at the print's start: today's charge already gives its grams to the spool on it at the end.
   - A print with no start snapshot.
   - A re-scan of the spool already on the head.
   - A head whose spool before the move isn't FCC's record for the print (an earlier change went unanswered). FCC can't name the right "from" spool, so the review asks, as today, with one log line saying so.
3. **Which heads.** Every head of the printer, used by the print or not. FCC can't tell before the download which heads a print uses: prod's INDX latch holds no `file_meta` (see Prod facts). An answer about a head the print didn't use charges nothing.
4. **Where the cut goes.**
   - At a pause, the pause's progress: the resume capture's own rule, `max(progress, pause_progress)`.
   - While printing, the latch's progress at the move, at most one 10 s poll old.
   - `runout` as today: an ATTENTION was seen during that pause.
5. **What each answer records** (the table under Design):
   - "came off here" adds a swap event marked as answered;
   - "FCC had it wrong" replaces the stretch's spool (in the start snapshot, or in the last recorded swap);
   - "not sure" records nothing.
6. **The resume capture never records a change twice.**
   - Answered before the resume: the running record already names the new spool, so the capture's diff finds nothing.
   - Answered after it: "came off here" marks the event the capture added, and "FCC had it wrong" removes it.
7. **No answer, late answer.**
   - Escape, Enter on no button, or the page closing counts as not sure.
   - An answer that reaches FCC after the print ended records nothing, and its words say the review asks.
8. **Several changes.** Each change asks, in order: the question holds scans, so the next move waits.
   - "Came off here" adds a cut.
   - "FCC had it wrong" replaces the spool of the stretch since that head's last change.
   - `_compute_swap_split` already splits a head at several cuts.
9. **Undo** takes back what the move recorded (an unanswered change, or the answer) while the same print is latched, and its question says so.
10. **Lost contact** (65.1). The question says when FCC last saw the print. "Came off here" still records which spool is which, but marks the cut as unplaced, so a finished print keeps its card.
11. **Cancels and ❓ ends keep their card:** FCC never charges a cancel by itself. The answers pre-fill it (a split, or a plain row), never a set.
12. **The run-out spool weighed before the charge** (64's Decision 1, extended). The swap event keeps the old spool's used weight from when it came off, and the charge compares against it, as 64's end read does for a spool still on its head.
13. **The question's look and keys.**
    - It is `window.confirmActivePrint`'s three-way, with new options: the first focus and Enter on Not sure (the answer that changes nothing), a caption for the store QR, its icon, and the store button's own words where the question names it today as "Just store it" / "stores it".
    - Its two record answers take no click for 700 ms (62.3's default). Not sure takes a click at once.
    - Scans are held off while it is open, its QRs answer it, and a ? opens its help.
    - One helper, `window.askPrintChange(answer)`, in inv_core.js beside `noteUnarchived`. `takeIntoBuffer` calls it, so every door that completes a move does, and so does Quick-Swap's tap.
14. **Where the code lives.**
    - The latch functions go in `print_monitor.py`, which owns `_PRINT_TRACKER`.
    - The route goes in `routes_bindings.py`: `POST /api/print_change`.
    - The engine calls `print_monitor` through a deferred import, as it already calls `prusalink_api`. A module-level import would cycle: logic → print_monitor → print_deduct → logic.
15. **Answers live inside the records that already go everywhere.**
    - A "came off" answer is a `swap_log` event; a "had it wrong" answer is a corrected `start_spools`. Both already ride the edge, the fetch queue, restart recovery and the review, so 65's recompute keeps them too.
    - The latch is saved at once after an answer, not only at the next tick, so a restart keeps it.

## What 72 needs from 64 and 65 (and 62)

**From 64:**
- **64.3 (2), the start snapshot whatever `fcc_owns_completion_deduct` says** (the resume capture too). Without a snapshot there is no "FCC's record for this print", so no question. On prod the flag is on (job 1142's latch held a snapshot), so 72 works there either way. A new install, whose flag defaults off, waits on 64.3 (2).
- **64.2 (9), one rule for an end read that disagrees with the last recorded swap** (hold the head). 72b's no-card check uses the same rule.
- **64.2 (10), a cancel's progress is at least its last swap's point.** A change answered at a pause, then a cancel from that same pause (ATTENTION → STOPPED), must split, not refuse as `unmeasured`.
- **64.3 (4), the park read.** An end straight from a park uses the park read as its end read. So when a change is answered during that park, 72 updates the park read's entry for that head. Otherwise the end read names the old spool, disagrees with the answered swap, and the head becomes a set. This is the "hook 72 asks from" in 64's file. If 64.3 (4) isn't built, there is nothing to update.
- **64.3 (1), one spool-list read per edge.** The end read keeps each head spool's used weight, and every deduct test moves to that new seam; 72's deduct tests use it too.
- **64's Decision 1, a spool weighed between its print's end and the charge.** 72 extends the detection to a spool that came off during the print (Claude's call 12), whose weight the end read never sees.
- **64.3 (7):** if the start snapshot also keeps `{alias: sid}`, an answer updates both forms.
- **64.1, the one-position fold.** On a printer whose heads share one position (MMU aliases; none here today, 64's file says so), a change splits through that fold, so 72b's no-card charge there relies on 64.1. The XL's and the INDX's heads each have a position of their own and don't need it.

**From 65:**
- **65.1 (1), the latch's last-seen and lost-contact stamps:** the question's lost-contact words, and Claude's call 10.
- **65.1 (1)'s recompute** rebuilds a ❓ card from the start snapshot and the swap log. 72's answers live inside them, so the rebuild must copy an event whole, its `asked` mark included.
- **65.3's call 12 ("isn't charged yet").** A spool that came off a running print is in the latch, not in the fetch queue or a review, so 65.3's check misses it. 72 extends the check to the latch's swap events and pending changes, or that spool's weighing reads as drift.

**From 62** (first in the order): 62.2 (every question holds scans), 62.3 (700 ms arming on a yes and a store) and 62.4 (a question's keys heard on the document while it is on top). This question is a three-way, which already holds scans. It uses 62.3's and 62.4's defaults if they have landed, else passes `armAfterMs: 700` itself and arms its store slot too.

## Today's code (anchors, `dev` @ `95531a6`)

### Where FCC sees a change during a print
- **The latch.** `print_monitor._PRINT_TRACKER` and `_PRINT_TRACKER_LOCK` (`print_monitor.py:59-61`), filled by `_track_print_edge` (`:647-1038`).
  - The monitor probes every 10 s while anything is busy and every 30 s when all is idle (`:1063-1064`; the tick `:1084-1159`).
  - It saves the latch each tick (`:1136`), through `print_tracker_store.save` (`print_tracker_store.py:35-47`, `data/print_tracker_latch.json`).
- **The start snapshot,** once per job at its first PRINTING tick (`:757-764`). It is stored only `if need_snapshot and _fcc_owns_completion_deduct()` (`:797-809`). The flag defaults to False (`config_schema.py:77`, `config_loader.py:92`). Dev's root `config.json:57` has it True, and prod's latch held a snapshot (Prod facts).
- **The swap log (22.3(b)).**
  - It is written only at a resume into PRINTING from a pause condition (`_PAUSED_CONDITION_STATES`, `:73`; the flag `:772-790`), under the same gate (`:820`).
  - `print_deduct._record_swap_events` (`print_deduct.py:1666-1707`) diffs a fresh read against the start snapshot advanced by earlier swaps. Each clean 1→1 change appends `{seq, position, progress, from_sid, to_sid, runout}`.
  - The cut is `max(progress, pause_progress)` (`print_monitor.py:788-789`). `runout` means an ATTENTION was seen (`:790`).
  - `pause_progress` is sampled at ATTENTION (`:903-910`, `:994-1011`; the "⏸️ parked at ATTENTION" line `:1002-1007`). The resume lines are `:838-854`.
  - So a change made in FCC while the printer prints records nothing until the end, and neither does a pause the poll never sees.
- **The edge.**
  - The fire dict carries `start_spools`, `snapshot_job` and `swap_log` (`:962-983`), the latch resets (`:985`), and the handlers get them through `_validated_start_spools` and `_validated_swap_log` (`print_deduct.py:1628-1650`; the dispatch `print_monitor.py:1020-1038`).
  - They ride the fetch record (`_hold_edge_fetch` `:214-234`, `_hold_end_heads` `:237-271`).
  - They ride restart recovery too (`_recover_one_print_latch` `:1554-1684`, which restores the whole entry for a print still running, `:1591-1593`, `:1682-1683`).
- **`file_meta`** is also latched (`:749-753`), but nothing reads it (see the last section).

### What the review does with it today
- **`_held_heads`** (`print_deduct.py:1179-1202`) holds a used head that FCC can't vouch for:
  - `swapped`: a swap was recorded there;
  - `two_spools`: two spools at the end;
  - `changed`: the start advanced by the swaps (`_start_mapping` `:1158-1165`) disagrees with the end read.
- **A finished print:** `deduct_completed_print` (`:2043-2289`).
  - `changed` is the start-vs-end diff plus any swap at a used position (`:2187-2211`). Any change → `_route_completion_to_review` (`:2212-2221`; the function `:2552-2774`).
  - A recorded swap is split from the one download (`_compute_swap_split` `:2340-2420`, rows `_split_to_review_rows` `:2447-2507`, `auto_split`).
  - A `changed` head with no swap is a set (`_held_sets` `:1414-1433`; its note `:1501-1504`).
  - The card is the 🔁 "spool changed mid-print" (`kind: spool_changed`, `:2725-2743`; log line `:2766-2772`).
  - Nothing changed → the print auto-applies through `_apply_usage_to_printer` (`:371-556`; its one `update_spool` at `:487`; `_spool_lock` `:335`, `_write_landed` `:345`, `_deduct_payload` `:357`; the ledger `_record_applied_deduct` `:570`).
- **A cancel or a ❓ end always gets a card:** `_create_pending_cancel_review` (`:3186-3364`) → `_stash_cancel_review_from_heads` (`:3367-3442`).
  - A recorded swap is split from the cancel's own download (`_split_held_swaps` `:1273-1313`). The split is refused, and the head held, as `end_differs`, `end_empty` or `end_two`.
  - A `changed` head is a set.
- **The card** (`cancel_review.js`):
  - `cardHtml` (`:1023-1132`; the spool_changed banners `:1071-1092`);
  - split rows grouped as "split at the swaps FCC recorded" (`rowsHtml` `:153-173`, `:169`);
  - each row's stretch, "start → 42%, ran out" (`segmentHtml` `:77-89`);
  - a set (`heldSetHtml` `:209-232`).

### The move doors' printing question
- **When it fires.** `logic._active_print_info_for_location` (`logic.py:17-62`) asks `prusalink_api.get_printer_state`, whose `is_active` is true only for PRINTING, PAUSING or RESUMING (`prusalink_api.py:507-515`, 13.8). That is pinned by `tests/test_printer_state_api.py:133-163`, which this grounding ran offline: 17 passed, 1 skipped. At PAUSED, ATTENTION or BUSY a move asks nothing.
- **Step 5** (`logic.py:2540-2640`). The touched heads (source, destination, feeds) go through `_uncovered_active_heads` (`:160-188`), and one answer comes back (`_requires_confirm_answer` `:274-293`, in the D6 words of `_active_print_message` `:197-271`; the destination sentence `:264-268`). The pre-write contract is the comment at `:2017-2051`; this group changes nothing before the writes.
- **The head writes.**
  - Smart Load unloads the resident (`:2718-2806`), reading its record at `:2737`.
  - The PRINTER MOVE branch (`:3037-3170`) writes at `:3145`.
  - A Tool Head row the printer map doesn't list goes through the GENERIC branch (`:3192-3224`), writing at `:3215`. Such a head belongs to no printer, so no print's start snapshot can name it: the snapshot reads only the printer map's heads (`print_deduct._snapshot_active_spools`, `print_deduct.py:931-964`).
  - The undo record (`:2653`) is pushed at `:3260`.
  - The chain into a bound head (`:3262-3375`) folds the chained answer's `to_buffer` and `unarchived` into the outer answer (`:3360-3362`). It also deletes the chained move's own undo records from the stack and folds them into the outer record (`:3348-3358`), copying only `ejections`, `ejection_extras`, `ejection_released` and `buffered`.
- **Undo:** `perform_undo` (`:5198`), `_push_undo` (`:1706`), `describe_undo` (`:5101`).
- **The doors pass the engine's answer to the page:**
  - `manage_contents add` returns it whole (`routes_scan.py:512-541`);
  - `/api/smart_move` returns it whole (`print_deduct.py:274-311`);
  - the slot scan (its engine call `routes_scan.py:1680-1693`) relays every key of a question (`:1709-1730`) and sends a landed move's answer as `smart_move` (`:1783-1797`);
  - `/api/quickswap` sends it as `smart_move` (`routes_bindings.py:1498-1548`);
  - the wizard: `_wizard_move` (`routes_inventory.py:519`, its engine call `:545`) gives an edit's `location_result` (`:1392`), and a create answers each spool's engine answer in `location_results`, keyed by spool id (`:827`), which the page reads in `wizardSettleCreatePlacements` (`inv_wizard.js:4085-4090`, its `takeIntoBuffer(d)`).
- **The page:**
  - `window.confirmActivePrint` (`inv_core.js:387-665`): the three-way's options (`:387-393`); its first focus on the store (`:520`); Enter stores when there is a store (`:583-591`); the QR captions (`:610-632`; the store's is fixed at 'Scan to Store', `:626`); the scan hold-off for the three-way (`:636-663`).
  - `askMoveConfirm` (`:874-916`).
  - `noteUnarchived` and `takeIntoBuffer` (`:829-866`). Every move door calls `takeIntoBuffer`, pinned by `tests/test_door_to_buffer_canary.py`.
  - Quick-Swap's tap posts in `performSwap` (`inv_quickswap.js:826-869`) and calls `noteUnarchived` on success (`:838`). Its own confirm's PRINTING banner is `:574-578`.
- **Help:** the 'move-question' entry (`help_texts.js:162-175`).

### Tests' homes
- **The resume capture:** `tests/test_spool_swap_22_3b.py` (`_latch` `:155`; the resume cases `:164-231`).
- **The hotfix's split and sets:** `tests/test_swap_split_sets_hotfix.py` and `tests/test_print_end_heads_hotfix.py`, on `tests/deduct_wire_harness.py`.
- **The real engine:** `tests/move_engine_harness.py`.
- **Both halves of a move question:** `tests/roundtrip_harness.py` with `tests/roundtrip_bridge.py`, which has `ctl('printing')` (`:64`) and no latch yet.
- **The three-way's twin:** `tests/test_head_load_confirm_js.py`.
- **The registries:**
  - the write canary's `_apply_usage_to_printer` row (`tests/test_spoolman_write_sites.py:404`);
  - the route pin (`tests/test_route_table_pin.py`'s `EXPECTED_ROUTES`, sorted by path: the new row goes beside `/api/print_batch_csv`, `:80`; `/api/quickswap`'s rows are `:90-91`).

## Design

### (0) The sample
As above, before anything is built. Derek's three calls are asked with it.

### What each answer does

| Answer | What FCC records on the print | A finished print | A cancelled or ❓ print |
|---|---|---|---|
| **#42 came off here** (it ran out, or you swapped it) | A swap at ~42%, #42 → #229, marked as answered, with #42's used weight when it came off | Call 2 (a): each spool its share, no card. (b): the 🔁 card, pre-filled | The 🛑 card, RCOI-5's rows pre-filled at ~42%, as a recorded swap's are today |
| **FCC had it wrong** (#229 was on it all along) | #229 in place of #42 for this print, since that head's last change | #229 the head's share, no card. Nothing changed now, so today's auto-apply does it | A plain row for #229 |
| **Not sure** (also Enter, Esc, the page closing) | Nothing (one log line) | Today's 🔁 card: a swap seen at a pause is split for you to confirm, and a change made while it printed is a set to split by hand | Today's card |

### (1) Recording a change on the print (`print_monitor.py`)

Everything here runs under `_PRINT_TRACKER_LOCK` and never raises into a caller.

New latch keys:
- **`pending_changes`:** a list of unanswered changes, each `{key, job_id, position, toolhead, from_sid, to_sid, progress, paused, runout, from_used, lost, at}`.
- **`print_answers`:** `{key: what an answer replaced}`, kept only for Undo.
- **On a swap event:** `asked: "came_off"`, `asked_at`, `from_used` and `unplaced`. Old readers ignore unknown keys.

**`note_head_change(printer, toolhead, position, to_sid, resident_sid, resident_used)`** (the engine calls it after a head write landed):
- Needs a latched job: a `job_id` and `filename`, a state that isn't idle or ended, and a start snapshot that `_validated_start_spools` accepts. Otherwise None.
- `from_sid` is FCC's record for that head: `print_deduct._start_mapping(start, swap_log)[position]`.
- Returns None, noting nothing, for every case of Claude's call 2.
- Otherwise appends a pending change, with the cut of call 4 and `lost` from 65.1's stamps, saves the latch, and returns the facts the page shows.

**`answer_head_change(printer, job_id, key, answer)`** (the route calls it):
- Refuses when the job is no longer latched (`ended`) or the key is unknown (`stale`). Answering the same key twice is idempotent.
- **`came_off`:** if the resume capture already added this change (same position, `from_sid`, `to_sid`), marks that event; else appends one at the pending change's cut, in progress order with `seq` renumbered.
- **`out_of_date`:** removes a capture-added event for this change, if there is one. Then sets the stretch's spool: the last event at that position's `to_sid` if there is one, else `start_spools[position]` (and its alias form, after 64.3 (7)). What it replaced goes in `print_answers[key]`.
- **During a park:** after 64.3 (4), the park read's entry for that head becomes `to_sid`.
- **`not_sure`:** drops the pending change.
- Each answer writes one escaped Activity Log line (the words of the sample), and the latch is saved at once.

**`take_back_head_change(printer, job_id, key)`** (Undo): drops a pending change, or reverses an answer from `print_answers`. It does nothing once the job is no longer latched.

The edge's latch reset drops `pending_changes` and `print_answers`. The answers themselves ride on inside `start_spools` and `swap_log`.

### (2) The engine reports the change (`logic.py`)
- **The hook.** After `_move_write` lands in the PRINTER MOVE branch (`:3145`), `_note_print_change(...)` does a deferred `import print_monitor` and calls `note_head_change` with the head's printer and position from `printer_map[target]`. The GENERIC branch's head write (`:3215`) needs no hook: a Tool Head row no printer lists has no printer, so no latched print can name it (see Today's code).
- **The resident.** Smart Load's unloaded resident (the `before` read at `:2737`) gives `resident_sid` and `resident_used`; with no resident, the head was empty.
  - An empty head counts as FCC's record (Claude's call 2: its spool was taken off by an earlier move, often an eject at the run-out pause), so the load still asks, naming the spool FCC had.
  - That event has no `from_used`: the spool came off in another move, which noted nothing, and a read at the load could already include a weighing made since. 72b's check then opens the card for that head, because 64's Decision 1 can't tell a weighing from the print's charge without it. Keeping each head spool's used weight in the start snapshot (cheap once 64.3 (1) reads the list once) would give such a spool its baseline: a builder's call.
- **Best-effort.** Any raise is one hub.log line and never fails the move. Nothing changes before the writes, so the pre-write contract stays as it is.
- **The answer** gains `print_changes: [facts]`. The chain folds `chained.get('print_changes')` as it folds `to_buffer` (`:3360-3362`). The undo record gains `print_changes: [{printer, job_id, key}]`.
  - The head write of a slot scan happens inside the chained move, whose own undo record is folded into the outer one (`:3348-3358`). That fold copies `print_changes` too, or Undo of the scan would put the spools back and leave the answer on the print.
- **The D6 printing question stays as it is.** It guards the print, and it fires only while the printer prints.
- **If engine-only tests trip on the deferred import** (print_monitor pulls in print_deduct and the Flask app), use a hook instead: print_monitor sets `logic._head_change_hook` at its import, and logic calls it when set. Prefer the deferred import.

### (3) The route (`routes_bindings.py`)
- **The request.** `POST /api/print_change` takes `{printer, job_id, key, answer}`, with `answer` one of `came_off`, `out_of_date` or `not_sure`.
- **The answers.**
  - `{success: true, recorded, msg}`;
  - `{success: false, why: "ended"}` with 409: "Job 1142 ended before your answer reached FCC, so its review asks about RCOI-5.";
  - `{success: false, why: "stale"}` with 409;
  - 400 for a malformed body.
- **No Spoolman write.**
- **Registration:** `tests/test_route_table_pin.py` and app.py's `routes_bindings` re-export block, on purpose.

### (4) The question on the page
- **`window.askPrintChange(answer)`** (inv_core.js):
  - reads `print_changes` from the answer itself, its `smart_move` or its `location_result`, as `noteUnarchived` does, and from each entry of a wizard create's `location_results` (`noteUnarchived` doesn't read those: a new spool is never un-archived onto a head, but it can be loaded onto one through the Printer picker or a bound slot);
  - asks once per answer (a marker on the answer object, like `__fccUnarchivedNoted`);
  - shows one question per change, the next after the last is answered;
  - keeps one queue for the page: a second answer's changes wait behind the question on screen. `confirmActivePrint` settles an unanswered question on the same overlay id as superseded (`_openMoveConfirms`, `inv_core.js:513-514`), which here would drop a change unanswered.
- **The question.** `confirmActivePrint` with:
  - the title, words and buttons of the sample;
  - `printing` from the change's state (orange while printing, cyan when paused);
  - for look B, one `tiles: true` section per spool.
- **New `confirmActivePrint` options,** which change nothing when left out:
  - the first focus and a plain Enter on the cancel slot, even with a store;
  - a caption for the store QR (today fixed);
  - the header's icon (today ⚠️ while printing, else 🔁, `inv_core.js:447-448`);
  - the store button's verb in the hint (today "stores it", `:461`, `:546`) and its name in a held-off scan's words (today "Just store it" whatever its label, `:643`; or pass the existing `hint`).
- **Arming.** The two record answers take no click for 700 ms; Not sure takes one at once. Enter and the QRs never wait.
- **Its overlay id** is `fcc-print-change-question`, with no `host`, so it outlives the window the move came from. Pass it as a literal (`ids: { overlay: 'fcc-print-change-question' }`): `tests/test_help_texts_55.py` finds a question's overlay, and that it draws its ?, only by the id written out in a script (`overlay: '<id>'`), never through a constant.
- **Posting.** Each answer, Not sure included (for its one log line), posts through `window.fetchT`. The answer's `msg` is toasted: 4 s for a success, 7 s for a refusal. With no answer from FCC: a 7 s "FCC didn't answer, so your answer about RCOI-5 wasn't recorded: its review asks when the print ends." and a `logClientEvent` line.
- **Who calls it:** `takeIntoBuffer` (`inv_core.js:845`), and Quick-Swap's `performSwap` beside `noteUnarchived` (`inv_quickswap.js:838`).
- **Help.**
  - A `registerHelp` entry (`print-change-question`, matched by the overlay id): plain lines with made-up examples (HEAD-1, #42, #57) and no scan code, drawn as a ? in the question.
  - Its keys get `window.registerShortcut` (←/→, Enter, Esc, in a new scope).
- **Look rules:** named text sizes only; the contrast guard on every new word.

### (5) 72b: a finished print whose changes were all answered
- **The check.** In `deduct_completed_print`, before `_route_completion_to_review` (`print_deduct.py:2212`), a new check passes a changed head only when:
  - every event at it is `asked` and none is `unplaced`;
  - the end read names the last event's `to_sid` (64.2 (9)'s rule);
  - `_compute_swap_split` gives its segments from the one download;
  - every segment's spool can be read, and none also has a plain row;
  - 64's Decision 1 check passes on each spool: the event's `from_used` for the swapped-out spool (an event with none fails it), the end read's used weight for the rest.
- **When every changed head passes, charge.**
  - The plain heads charge through `_apply_usage_to_printer`, as now.
  - Each split row charges through one per-spool helper factored out of that loop's body (`_charge_spool`: the lock, the read, the clamp, `_deduct_payload`, `update_spool`, `_write_landed`, the ✔️ line, `details` / `failed_out`), so there is still one `update_spool` site.
  - A run-out spool that left its head, archived or not, is charged as `_deduct_payload` already handles it.
- **The words:** "✔️ 🦝 Core One INDX RCOI-5: auto-deducted 30.1g from Spool #42 (Complete; up to ~42%, where you said it came off) [...]" and "… from Spool #229 (Complete; from ~42%) [...]"; the ✅ summary as now.
- **The ledger** goes through `_record_applied_deduct`. A clamp opens 43.2's uncharged-grams card, as now.
- **Otherwise** today's card opens, with the answered heads pre-filled.
- **If Derek picks call 2 (b),** none of this is built: the card opens as today, with one line on it, "You answered at the change (~42%)".

### (6) Cancels and ❓ ends
No deduct change is expected. `_split_held_swaps` already splits a recorded swap, an answered one included, and a corrected start is a plain row. Tests prove it (below).

### (7) Undo
- **Taking back.** `perform_undo` takes back the record's `print_changes` through `print_monitor.take_back_head_change`, once the restore that puts that head back has landed.
- **Its question** (`describe_undo`) adds "(and forgets what you told FCC about RCOI-5 for job 1142)" while that job is latched.

## Tests

Every new test is shown red on `95531a6` first (`git archive` into a scratch folder), and each deduct test file starts with a plain print, one spool per head and no change, charged exactly as before.

- **Recording (backend, offline).** A new `tests/test_print_change_latch_72.py`, on the real `print_monitor` functions, with `_PRINT_TRACKER` set by the test (the shape of `test_spool_swap_22_3b.py`'s `_latch`).
  - A change is noted at a pause and while printing, with its cut, `paused` and `runout`.
  - Nothing is noted with no latched job, an ended state, no snapshot, a head empty at the start, the same spool, or a resident that isn't the record's spool.
  - "came off" appends one `asked` event, and after a resume capture marks that event instead (no second one).
  - "had it wrong" rewrites `start_spools`, or the last event's `to_sid`, and removes a capture-added event for the same change.
  - "not sure" leaves the latch as it was.
  - The resume capture after an answer records nothing (`_track_print_edge` with a stand-in probe and read, as in 22_3b).
  - A late answer and a stale key are refused with words, and nothing is written.
  - Answers survive `print_tracker_store` save / load and `_recover_one_print_latch`'s restore, and take-back reverses each one.
  - Every new Activity Log line puts outside text (a file name, an exception) through `print_deduct._esc`. `tests/test_deduct_accuracy_56.py`'s escape canary already reads print_monitor.py (`test_every_deduct_and_monitor_log_line_escapes_its_outside_text`), but it checks file names, exceptions and Spoolman's error words only, not a printer's name, so the new lines' words get a pin of their own.
- **The engine (offline).** A new `tests/test_print_change_engine_72.py`, with the real `logic.perform_smart_move` on `tests/move_engine_harness.py` plus a latch.
  - A slot scan into a bound slot at a pause notes one change through the chain: `print_changes` is on the outer answer, with Smart Load's resident and its used weight.
  - A load onto a printing head after the D6 yes / no notes one too.
  - An eject at the pause, then a load onto the emptied head, notes one change from FCC's record, with no `from_used`.
  - A failed write, a refused Smart Load and a removal note nothing.
  - The undo record carries the key, a chained deploy's too (folded into the outer record), and `perform_undo` takes it back.
  - A raise inside the note never fails the move.
- **The route (offline).** Through the Flask test client: each answer, and each refusal's status and words. `tests/test_route_table_pin.py` changes on purpose.
- **72b (offline).** A new `tests/test_print_change_deduct_72.py`, on the deduct wire harness (`tests/deduct_wire_harness.py`, or the seam 64.3 (1) leaves).
  - A finished print whose only change was answered "came off" charges each spool its segment, with no card, and the ledger records the sum.
  - "had it wrong" charges the new spool the whole head, with no card.
  - An unanswered change gets today's card; the hotfix's pins stay green.
  - An answered change whose end read names another spool gets the card.
  - A run-out spool weighed after it came off gets the card, never a charge on top (call 2 (a)'s list), and so does a swap event with no `from_used` (the eject-then-load case).
  - A mixed print gets the card, with the answered head pre-filled.
  - A cancel with an answered change gets the card, with split rows pre-filled.
  - An `unplaced` cut keeps the card.
- **The write canary.** In `tests/test_spoolman_write_sites.py`, the `update_spool` site moves into the per-spool helper: its row at `:404` changes, and the helper's name goes into CLAUDE.md's write-surface section as the anchor. If the helper reports a failed write only through what it returns, it also goes in `WRAPPER_WRITERS` (CLAUDE.md's rule), so its two callers are registered sites and neither may throw its result away.
- **The page (hermetic).** A new `tests/test_print_change_question_72_js.py` on the round-trip harness. Give `tests/roundtrip_bridge.py` a `ctl('latch', {printer, job_id, state, progress, start_spools})` and PAUSED / ATTENTION probe states. Scenarios:
  - an INBXX-style slot scan at a pause → the question → each answer → the latch as expected;
  - a Quick-Swap tap → its own "Yes, swap" → then this question;
  - while printing: the yes / no, then this question;
  - Escape → not sure;
  - a scan while it is open is held off with words on the question, and its own QRs answer it;
  - a double click on the button that made the move answers nothing (700 ms);
  - a late answer is toasted;
  - a page that never calls the helper asks nothing.

  Beside `tests/test_head_load_confirm_js.py`, a node test of the helper's words (paused, printing, lost contact) and options (focus and Enter on Not sure, the captions).
- **Canaries and guards.**
  - A twin of `tests/test_door_to_buffer_canary.py`: `takeIntoBuffer` and Quick-Swap's `performSwap` call `askPrintChange`.
  - `tests/test_help_texts_55.py` and `tests/test_help_buttons_55_js.py`: the new entry, its ?, no scan code.
  - `tests/test_text_size_floor.py`.
  - The toolhead-type canary: no head Type string.
  - The load-order canary: no new script file is planned.
- **Needs the dev container:**
  - `tests/test_contrast_guard.py`'s case for the question;
  - one E2E look at 1600×1300 and 390 px, with every non-GET answered in the browser, so nothing reaches dev.
- **The full run before merging** (frontend changes). Then one review round with the checklist's lenses (`docs/agent_docs/review-checklist.md`): a scanner is a keyboard, a double click's second press, stacked overlays, honest reads and writes, ordering and staleness.

## Done when
- FCC asks about a spool put on a toolhead in FCC during a print right after the move (call 1), at a pause as well as while printing. It never asks for a park alone, a removal or a tool change.
- Each answer is recorded on the print, survives a restart, is never recorded twice by the resume capture, and is taken back by Undo.
- "FCC had it wrong" leaves a finished print nothing to ask, and "came off here" splits the head where it came off.
- With call 2 (a), a finished print whose changes were all answered and line up charges each spool its share with no card. Anything else asks at the review, as today.
- A cancelled or ❓ print's card is pre-filled from the answers.
- Derek has seen the sample, and his look and words are built.
- CLAUDE.md and the PENDING DEREK checks say what the code does.

## Risks
- **A wrong answer charges wrong with no card (72b).** Not sure has the first focus and Enter, the two record answers wait 700 ms, and each charge line names the split, so a weighing trues it up. Call 2 (b) is the cautious alternative.
- **The engine's head write is the busiest code here.** The hook runs only after a landed write, is best-effort, and adds nothing before the writes.
- **The latch belongs to the monitor.** Every new key is written under `_PRINT_TRACKER_LOCK`, and a resume capture racing an answer for the same change ends as one event.
- **Two saves of the latch.** The tick copies the latch under the lock and writes the copy after it (`print_monitor.py:1131-1136`). An answer saved in between is then overwritten by the tick's older copy until the next tick, and a restart in those seconds loses it. Save in one order (a sequence number on the copy, or the answer's save taking the tick's place) and pin it.
- **Two questions while printing (call 1 (a)):** the D6 yes / no, then this one. That is rare on the INDX, where a change during printing is a record fix.
- **Stale tabs.** A page from before the release never calls the helper, so its moves get today's review at the end. That is safe.
- **Dev watches the real printers (68.6).** Dev's FCC asks too when a dev move touches a head of a printer that is really printing.
- **Same files as 62, 64 and 65.** Build after their merges and re-ground.

## Splitting (if the group is too big for its slot)
- **72a, the question and its record (~12–17 h):** the sample, the recording, the engine's report, the route, the page, Undo and the card pre-fill.
  - After 72a alone, "FCC had it wrong" already needs no card: the corrected record leaves the head unchanged, so today's completion auto-applies.
  - "Came off here" gives the 🔁 card a pre-filled split, also for a change made while printing, which is a set today.
- **72b, a finished print with no card (~4–7 h):** the per-spool charge, its checks, 64's Decision 1 for the swapped-out spool, and the write registration. If Derek picks call 2 (b), 72b is the card's one line only.

## Owed at the merge (CLAUDE.md and the buglist)
- **CLAUDE.md:**
  - a paragraph after "Move confirms name their heads (Group 39)": when this question asks, its three answers and what each records, `window.askPrintChange`, the route and its refusals, Undo's take-back, and 72b's rule;
  - the module map rows: `print_monitor.py` (the latch's change record and its three functions) and `routes_bindings.py` (`/api/print_change`);
  - the write-surface table's `_apply_usage_to_printer` row: 72b's charge, with the per-spool helper's name as its anchor.
- **Feature-Buglist.md, ⏸️ PENDING DEREK:**
  - **The mid-print session (`:120-151`).** Checks 1, 4, 5, 6 and 9 load a head, so this question now follows their prompt ("No second prompt" and "Exactly one prompt" change). Checks 2, 3, 7, 8, 10 and 11 take spools off a head, and 12 puts one back through Undo, which never asks, so those stand as written. Add one check: at a pause, load a spool onto a head and answer each of the three, then let the print finish.
  - **56.7's run-out item:** closed 2026-12-13 (XL job 738, in completed-archive.md), so there is nothing to change there.
  - **Group 22's M600 item (`:327-330`):** each colour change now asks; answer "came off here".
- **The ✨ item** is archived.

## Prod facts (read-only, optional)
- **Already known, from a local copy (no new read).** The hotfix session's capture of prod, 2026-11-12 16:07 (that session's scratchpad, `live_update/20261112-160726_before.json`; scratchpads can be cleared):
  - **The latch.** Prod's INDX latch for job 1142 held `filename`, `job_id`, `progress` 0.69, `snapshot_job`, `start_spools` (a spool on all 8 heads) and `state` PRINTING. It had no `file_meta` and no `swap_log`. So the flag is on there, and FCC can't tell which heads a print uses before its download.
  - **The parks.** The capture's hub.log lines show the INDX parked at ATTENTION during jobs 1137 (~0%), 1138 (~0% and ~37%) and 1141 (~19%). Each resume logged "no spool mapping change at any toolhead". Parks happen with no FCC move, so a park alone must never ask.
- **Optional, with Derek's OK (GETs only):**
  - prod's hub.log since 2026-11-12, for "spool changed mid-print" and "recorded N spool swap(s)" lines: how often the review has asked;
  - prod's `data/pending_cancel_deducts.json`, for `spool_changed` cards.

  Nothing in the build depends on them.

## Found while grounding (not in this group's items; for the refresh to file)

> **Filed 2026-11-17 by the refresh:** both joined 64.3's item, for its (4).
- **The latch keeps `file_meta`, and nothing reads it.**
  - Its comment says it is "latched for slice 5's preview UX" (`print_monitor.py:749-753`; also `:59`, `:731`, `:1611`; parsed at `prusalink_api.py:584`). Prod's INDX latch has none.
  - Drop it, or make the comment true.
  - Fits 64.3 (4), which adds `park_heads` to the same latch (64.3 (9)'s hygiene is about the tests only).
- **The resume capture's line for a park with no FCC move** (`print_monitor.py:849-854`) ends "so no swap was recorded and the full footer will be billed as-is."
  - That is wrong for a print then cancelled (FCC charges only the part printed up to the cancel, on a card) or ended unseen (a ❓ review asks).
  - Its raw `before={…}, after={…}` dicts sit in an Activity Log line a person reads.
  - On prod it was written at each of the four November parks.
  - Fits 64.3 (4), which rewrites the resume's comparison (a resume compares with the park read), or this group, whose answers change what that line means.
