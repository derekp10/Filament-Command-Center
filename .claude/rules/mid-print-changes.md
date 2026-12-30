---
paths:
  - "inventory-hub/print_monitor.py"
  - "inventory-hub/print_deduct.py"
---
# A spool changed or weighed during a print

What FCC notes when a toolhead's spool changes in the middle of a print, where in the print it puts the change, what it then charges with no card (Group 72; Derek, 2026-12-27), and a spool weighed meanwhile. The question itself is in moves.md, the rest of a print's charge in print-charges.md, the card in print-review-card.md.

## The change goes on the running print

A move that puts another spool on a toolhead whose printer is mid-print notes it on the latch (`print_monitor.note_head_change`, through `logic._note_print_change`, once the head's write landed) and the page asks (moves.md). The answer (`answer_head_change`, `POST /api/print_change`):

- `came_off`: a swap event in `swap_log`, marked `asked`; `out_of_date`: the new spool replaces the old one in `start_spools`, or in the head's last swap; `not_sure`: nothing, the review asks. So an answer goes wherever those two go: the end edge, the fetch queue, a restart, a card.
- The latch's own keys for it are `_CHANGE_KEYS`; the comment above them says what each holds.
- None of it writes to Spoolman, and nothing in it fails a move.

**Writing the latch from a request:** `swap_log`, `start_spools` and `pending_changes` are replaced, never changed in place, under `_PRINT_TRACKER_LOCK`; only `_save_latch` writes the file (its copy and its write under one lock, nothing while a restart still reads it back). The park's read stays as it was read: use it through `_park_as_answered`, which knows the answers since and the spools FCC moved on, or an Undo took off again, at that very stop (`stop_moves`: they fed nothing yet). A read of the heads that began before FCC last touched a head (`head_changed`) says nothing about that head.

## Where the old spool came off (`_change_cut`)

- At a pause: there. While the printer prints: at the pause it last resumed from (a spool can't come off a moving toolhead, and a print is often resumed first and the spool scanned after), unless a swap of that head is recorded there already (a weighing's own is none); with no such pause, where the print is now. With no answer by the next stop, a label scanned within 5 minutes of that one, and not of the last (`_AT_ONCE_S`), is that one's (`_noted_swap`).
- FCC lost sight of the print since its last known pause, the printer doesn't answer the scan's own look, nobody answered and no stop is near, or "it came off at that pause" is told once the print has stopped again, or may have, out of FCC's sight: the swap is `unplaced` ("unseen", "printing"; "stops": it came off at one of the print's stops, and a later "FCC had it wrong" keeps that doubt), and its head is never split: the card asks for it as a set.
- **Two stops FCC didn't see the print between are two** (`_note_stop`). The percent of a stop stays as it is (at an MMU error or an M0 pause it moves once, after 5 minutes), so a higher one after looks the printer didn't answer, or with FCC down, is another stop: its own `paused_at`, its own read of the heads. A figure read with no look missed is the stop's own, and what was noted there before takes it. A resume FCC missed for over 2 minutes may be as old as its last look (`stood_at`), unless the percent has hardly moved: a spool weighed in between is a doubt.
- **A print FCC first saw some time after it began** (`start_unseen`, its changes' `print_unseen`) may have stopped, and had a spool weighed, before that: its card always asks.

**A head that changes again while its last change waits for an answer:** a wrong scan put right within 5 minutes (of the scan, or of the print going on with that spool), with no stop between, was a slip: the new change stands for both (`instead_of`; the print's old spool back on leaves nothing to ask, and a log line says so). After a stop, or later (`_may_have_printed`: the next stop's label may be read early), the older one is kept as a swap with no mark (`_keep_unanswered`), so the review asks. (Else #42, back on at a later stop, was charged everything, with no card.)

## A finished print whose every change was answered is charged with no card

`print_deduct._answered_plan` only reads: it gives each spool's share, or why FCC still asks. `_apply_usage_to_printer(splits=…)` charges the shares, each checked again under its spool's lock (`_charge_part`, `_part_now`), one line a spool. A cancelled print, and an end FCC can't tell, always get their card, filled in from the answers.

- **The old spool weighed in FCC after it came off isn't charged:** the scale counted its share. One ⚖️ line says so, and the ledger entry's `counted` holds the grams. A weighing at the pause, before the new spool was scanned, counts too.
- **The old spool's record had less left than it used:** it gives what it had, one ⚠️ line says how much was charged to nobody, and no card opens (Derek, 2026-12-29: a re-weigh puts a wrong record right; the ledger entry's `short`, `_short_of`). Only for a spool that went on and came off at stops: one put on or taken off as the print went on (`as_it_printed`), or on the head at the end, still asks, as the printer may have gone on from a spool joined to an empty one.
- **The card still opens** when a change has no answer, another spool was on the head at the end than the one named, a spool printed on two heads, two heads changed at one run-out and the printer's path has a value (which spool left that remnant?), a swap is unplaced or the file gives no figure for it, FCC can't read a spool, or a spool's weight says nothing FCC can place (`_cant_place`: changed on Spoolman's own page since it went on or came off; weighed while FCC had it on its head, one that never changed too, or after it went back on). The card says which (`asks_because`), and the row of a spool whose weight is the doubt says so too, on a cancelled print's card as well, and with no read of the heads at the end (`_row_doubt`, the mark's `during`; only the grams the scale surely has, those from before it came off, are left out of its box). A row no other mark found is marked from its own stretches (`_row_mark`): the others go by a spool's last swap in the log, and a toolhead it left empty for another one gets its own swap later, or never.
- **What a spool had used when it went on is kept** (`start_used`; `loaded` for one put on during the print on a head that began empty, its first time there; a swap's `to_used` and `on_used`), so a weight that changed while it was on the head shows. Every print takes its start to its end (`_began_with`, in `end_heads["began"]`, alone when the end's heads couldn't be read), so every head that never changed is checked too (`_changed_midway`).
- **Read a stop's swaps together** (`_by_stop`): a spool moved to another head may be scanned there first, and a wrong label is put on and off again within one stop (`_off_and_on`: each toolhead then has the last spool it got, as the split has it; one that came off twice at one percent left at the first). A spool that goes on from the stop it came off at didn't run out there, and one that printed 0 g on a head isn't on it for a card (`_where_they_printed`). A swap can also come late: the one that takes a spool off a toolhead it had left empty before, for another one, is recorded only when the next spool goes on there. It doesn't say where that spool is, so no mark goes by it, only the row's own stretches. A row with no parts names the spool on that toolhead at the end, so it is judged over the whole print, whatever other toolhead that spool was on meanwhile.
- **"FCC had it wrong" about a spool FCC has weighed since its stretch began** also puts down a swap from the spool to itself (`_record_answer`): off at this stop and straight back on, so the charge finds the weighing. One weighed only after the answer gets that swap at the next look (`_put_down_weighed`; the answer holds it till then, `if_weighed`). Whatever reads `swap_log` takes an event's "came off" before its "went on", and says nothing of a change for such a swap (`_same_spool`, `_swaps_that_split`): a card with no `changed_positions` is one where a spool was only weighed. "All along" means since that toolhead last got another spool, never since such a swap (`_on_since`).
- The spool on the head at the end, weighed after the print ended, holds only its own share, as on any head (Decision 1); what another spool of that head couldn't take is said beside it (`to_none_g`), unless its own line has said it (`_short_of`). A spool FCC can't read at its own charge gets a row of its own on the uncharged-grams card (`unread`).
- **A charge cut off midway** (a bug, FCC stopped) is given up, never retried, and has no card: its ❌ line names each spool it charged, with the grams, and those it didn't (`charged_midway`).
- An answer's words promise only what this FCC does (`_asks_about`): with "Take finished prints off their spools" off, as on a new install, a finished print is charged nothing and gets no review.

## A spool weighed during a print on a head that never changed

The scale's part was charged again, with no word.

- At a stop FCC saw, the print's end puts it down as off there and straight back on, a swap to itself marked `noticed` (`_swaps_at_end`, from the stops `weighed_stops` keeps), so only what it printed after is charged, or filled in on a card. At the end, not as it happens: only the last answer settles which spool a head had. Nobody was asked, and no word says so (`asks_unanswered`).
- At any other moment (while it printed, unseen, typed on Spoolman's own page) FCC can't place it: its grams alone wait on the uncharged-grams card, all filled in (`_weighed_midway`, the cause's `during`), and the print's other spools are charged. With a swap in the log too, or no figures in the file, the whole print's card opens.
- A reading typed in before the print's first percent counted none of it (`still_at`); one typed in at a stop is taken as weighed there. A spool weighed later in the print and only then scanned onto a head that began empty waits too: it may have printed there all along.

## Its tests

Dev charges no print, so only the tests show this. `tests/test_print_change_*_72.py`: `latch` (the record), `scan_timing` (labels read early or late), `deduct` (the charge), `chain` (the whole way, from the slot scan). `tests/test_weighed_mid_print.py`: the weighings.
