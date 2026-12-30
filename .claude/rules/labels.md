---
paths:
  - "inventory-hub/labels_csv.py"
  - "inventory-hub/routes_print_queue.py"
  - "inventory-hub/static/js/modules/inv_backlog.js"
---
# Labels: their words, the CSV files, a label's status, a button that prints one

What a label says, whether a spool or a filament needs a new one (the Label Backlog), and what any 🖨️ button calls. The queue is in print-queue.md, printing in label-printing.md.

## labels_csv.py: a label's words, and the CSV files

| `labels_csv.py` |

Label/text helpers (emoji map, hex/color/type resolution, flatten_json; a filament's label colour, `get_color_name`, is its Original Color, else its name, a name "Family (Maker's name)" leaving out the bracket pieces that are the filament's own tags, which the type line prints, and printing the brackets alone when they repeat a colour word and add words of their own: Derek, 2026-12-16, "Black (Galaxy Black)" prints "Galaxy Black" and "Blue (Matte)" with the tag Matte "Blue"), each label kind's CSV row (`spool_label_row`, `filament_label_row`, `location_label_name`, `location_label_rows`: Group 70b.2 shares them with FCC's own drawn labels, so a drawn label says what the CSV says), `_write_label_csv`, and the print queue's 📄 Export CSV (📄 Send before Group 70d.1, whose name the code and the rows here keep), `/api/print_batch_csv` (Group 70.1 / 70.2: a kind's file is written only when every label of that kind was read, a spool or a swatch from Spoolman and a place from the locations file, where a place the file doesn't hold is written named by its id, and the answer names `written`, `gone`, `unread` and each file; since the group's review a send from today's page (`from_queue`) writes only the labels FCC's queue still holds, takes the ones it wrote or found gone off it and names the rest (`not_queued`), two sends of one kind take turns (`_SEND_LOCKS`), a label the queue holds several copies of is written that many times, a place's slot rows with each copy (Group 70b.6; an older page's send writes one of each), a location's label set each of its labels at its count (Group 70c; a set with every count at 0 stays in the queue, and the answer says why; a set whose place left the locations file is taken off the queue and named, and a send of slot labels alone writes only the slots' file, Overwrite emptying the location file best effort: the review of the 70 series), a label a label job's helper is printing now, or one FCC is unsure of, is left out and named (`in_print_job`; the review of Group 70b: P-touch printed it a second time; since the review of 70b.7 its words say how that job clears it: copy by copy, as a whole, or once someone answers a job FCC is unsure of, `_in_job_words`), and the labels a send writes are its own until it ends (`label_jobs.reserve_for_send`); and a kind's files are written all or none: a file written before one that couldn't be is put back as it was, or taken away when the send made it, and one FCC couldn't put back is named with what it holds).

Group 70.3 removed February 2026's browser print (`/api/print_label`, `printLabel`, `label_spool.html`) and the unused `/api/print_location_label`; git keeps them (`d339e692` holds the tuned one-label print).

## A button that queues, or prints, a label

A 🖨️ that stands for one label (a card's, the spool and filament windows' ➕ Queue Label, the location list's 🖨️ LABEL QR) calls `window.labelPrintPress(item)` (inv_queue.js), which is `addToQueue(item, {say: true})` unless This Browser's Label print buttons print it at once (Group 70b.6; a place's labels are its own window's, whose main button follows the same setting: Group 70d.3); pressed again for a label the queue holds, it adds a copy instead (Derek, 2026-12-17: `/api/state/queue/copies` with `add`, so FCC adds to what it holds, at most 10, and the toast says FCC's count), the second press of a double press (700 ms) and a scanner's second read of a card's QR (1.5 s) counting once.

A door that queues one label calls `window.addToQueue(item, {say: true})` (inv_queue.js), whose toast says whether the label was added or was in the print queue already; a door with words of its own reads its answer instead (true: added; false: in the queue already; the legacy picker's Queue a new label, the audit strip's 🖨️, the reprint prompt's yes), and never also says {say: true}'s; a door that queues many calls `window.addManyToQueue(items)`, which flags them all in one request, and says one summary with `window.queueSummaryToast(added, already, noun)` (Group 70.4 (a) / (f): about ten doors said "added" for a label the queue held already, and each flag was a request of its own; the review of Group 70, r4-6: the wizard's per-spool 🖨️ chip said its own words over it).

## routes_print_queue.py

| `routes_print_queue.py` |

Queue pending/mark_printed/set_flag + the bulk set_flags (Group 70.4 (f)) + flag_spool_labels. The queue itself is `print_queue_store.py`'s, behind `routes_state_pulse.py`'s queue routes.

## Writes: a scanned spool label confirms it

| `routes_scan.py` | spool label-confirm scan (`_verify_spool_label`, from `api_identify_scan`) |

Logs ERROR with Spoolman body; emits "already verified" info path. Only a scanned `ID:` label verifies (source `barcode`): the legacy-ID picker's "Use selected" sends `keyboard` (Group 61; it marked the picked spool's label printed, and the spool left the label backlog), and so does a listed spool's `SPL:` label or bare number scanned there (Group 61 review: they went out as a `barcode` `ID:` scan). **The QR a spool card draws on screen is never a label read; only a printed label's `ID:` confirms** (Group 58, review 3; Derek, 2026-11-04, (a)). The scan buffer's cards and the Location Manager's (its ✋ PICK, and the 21.2 self-heal redraw) draw `SPL:<id>` (`window.fccSpoolCardQr`, inv_core.js), which `logic.resolve_scan` reads as that spool everywhere (the buffer, a pick, a move, an audit's find, the legacy picker's own-label match) and `_is_label_read` never takes.

Their old `ID:` QR, scanned off the screen, sent what a printed label sends: in an audit it confirmed a missing label status ("✔️ Spool #57 Label Verified"), and outside one it cleared a "needs a label" flag, so the spool left the 🏷️ Backlog with no label printed. A label FCC prints keeps `ID:` (`labels_csv.py`), and a new spool QR on the screen draws `window.fccSpoolCardQr(id)`. Pinned by `tests/test_card_qr_no_label_read_58_js.py` and the card QR door of Derek's label question in `test_audit_no_label_58.py`.

**A read that clears a flag says so (Group 69.6a; Derek's call 1, 2026-12-09: "Keep todays rule, say so, and give a way to undue"):** outside an audit a scanner's `ID:` read still confirms a spool flagged for a new label (the Label Backlog's workflow needs it: a new label reads `ID:57`, as the old one did), and `_verify_spool_label` then answers `'cleared'`: one WARNING Activity Log line (`_label_cleared_words`) saying the flag is cleared and what a new label reads, from the label CSV's own Brand, Color and Type (`labels_csv.label_words`, escaped; a FIL: read's words name the swatch's Hex and R/G/B too, `swatch=True`, since a colour corrected in Edit Filament changes only those: Group 69's review, C1), with a 🏷️ Flag #57 again button (its words name what it flags, "Flag filament #12 again" for a filament, so a line a new one moved under the pointer can't flag another spool unseen: C4; `.fcc-reflag-btn`, `data-reflag-type` / `data-reflag-id`; inv_backlog.js's one delegated click, `window.fccReflagClick`, posts `/api/print_queue/set_flag` with `say: true`, once for a double press, a key's too; the keyboard on it stays on it through a redraw of the log, found again by what it flags, as a report line's 📝 does: C5), and the answer's `label_cleared`, which processScan toasts for 7 s, above the drop and eject modes.

A confirm whose answer was lost is read back (`routes_scan._label_write_unsure`, C2: it said "Failed to verify" with Spoolman's address while the flag was cleared unseen): one that landed counts, and one FCC can't read back, or whose read-back still shows the old status (Spoolman can hold a write on its database past FCC's timeout while it answers reads, so it may land yet: the check of the review's fixes, L2), is a WARNING line in words ("FCC couldn't tell whether Spool #57's label was confirmed (Spoolman didn't answer in time).", `_label_unsure_parts`, the line built at its log call; its toast from `_take_label_unsure_toast`, the error its own write saw), with the button and the same toast for a flagged one ("If it was, its “needs a new label” flag is cleared: press 🏷️ Flag #57 again …", promising the Label Backlog only for a spool in stock: L5), and an audit's check says so on the panel.

The button names its record by its `registered` time too (`data-reflag-registered`, sent as `registered`; L7: Spoolman gives a deleted highest id to the next record made, and an old line's button flagged the newer record). processScan waits 30 s for a scan's answer (L3: its 15 s gave up as such a write's answer was being read back, so the words never reached the page), and one it gets no answer to in that time says FCC can't tell what the scan did, to check the Activity Log before scanning it again. A link to the old spreadsheet never confirms a label (it never did: pinned on a flagged spool and a flagged filament). Pinned by `tests/test_label_scan_says_69_6a.py` and `_js.py`.

## Writes: a scanned filament label confirms it

| `routes_scan.py` | filament label-confirm scan (in `api_identify_scan`) |

Same pattern as spool side; a `FIL:` read that clears a flag says so the same way since Group 69.6a ("Fil clears should follow spool clears"), its words naming the label and the sample.

## Writes: Mark Printed, a spool

| `routes_print_queue.py` | `/api/print_queue/mark_printed` (spool) |

Returns Spoolman error in response.

## Writes: Mark Printed, a filament

| `routes_print_queue.py` | `/api/print_queue/mark_printed` (filament) |

Returns Spoolman error in response.

## Writes: needs a new label, a spool

| `routes_print_queue.py` | `/api/print_queue/set_flag` (spool) |

Returns Spoolman error in response. With `say: true` (the Activity Log's 🏷️ Flag #57 again, Group 69.6a) a write that lands answers `msg` ("Spool #57 needs a new label again, so it is back in the 🏷️ Label Backlog."; for an archived spool, which the Backlog doesn't list, "… but it is archived, so the 🏷️ Label Backlog doesn't list it: it shows there once the spool is back in stock.": Group 69's review, C3) and writes that INFO line; a queue add sends no `say` and writes no line, as before. A write whose answer was lost is read back (C6: it said "Couldn't flag", and the flag was set): landed is a success, and one FCC can't read back answers `unsure: true` and "FCC couldn't tell whether Spool #57 was flagged for a new label again (…). Press it again: if it was flagged, that changes nothing.", which the page shows alone; a queue add's (no `say`), whose second press of 🖨️ sends nothing, says instead that its label is in the print queue, and to take it out of the queue and add it again if #57 isn't in the 🏷️ Label Backlog in a moment (a 7 s warning; the check of the review's fixes, L1).

Given `registered` (Flag again's button), a record of that number registered at another time is a newer one: nothing is written, and the answer says so (`newer: true`, "Spool #300 is a newer spool now: the one that line named is no longer in Spoolman, so nothing was flagged."; L7). A label flagged already writes nothing (Group 70.4 (f), the audit's `logic._audit_mark_label` rule): `{success: true, already: true}`, and with `say` "… is flagged for a new label already, so it is in the 🏷️ Label Backlog." (no log line), or for an archived spool "… is flagged for a new label already, but it is archived, so the 🏷️ Label Backlog doesn't list it: it shows there once the spool is back in stock." (the review of Group 70, r4-8); a queue add re-wrote every Backlog row's flag, a read and a write each.

## Writes: needs a new label, a filament

| `routes_print_queue.py` | `/api/print_queue/set_flag` (filament) |

Returns Spoolman error in response. With `say: true` (the Activity Log's 🏷️ Flag filament #12 again, Group 69.6a) a write that lands answers `msg` ("Filament #12 needs a new label again, so it is back in the 🏷️ Label Backlog.") and writes that INFO line; a queue add sends no `say` and writes no line, as before. A write update_filament couldn't settle (its own read-back, 67.3) is read once more, and one FCC still can't read answers `unsure: true` in the spool's words (Group 69's review, C6); a queue add's and a newer record's are said as the spool's are (L1, L7). A label flagged already writes nothing (Group 70.4 (f), the audit's `logic._audit_mark_label` rule): `{success: true, already: true}`, and with `say` "… is flagged for a new label already, so it is in the 🏷️ Label Backlog." (no log line); a queue add re-wrote every Backlog row's flag, a read and a write each.

## Writes: needs a new label, many at once

| `routes_print_queue.py` | `/api/print_queue/set_flags` (`api_print_queue_set_flags`, its writes in `_flag_write`; Group 70.4 (f)) |

The bulk flag: the doors that queue many labels at once (the Backlog's Queue Selected, the filament window's Queue All, Find Multi-Spool's add, the wizard's Queue all) call `window.addManyToQueue` (inv_queue.js), which queues each label new to the queue and flags the spools and filaments among them in ONE request, where each was a `set_flag` of its own (a read and a write each, about three Spoolman requests a label). Body `{items: [{id, type}]}`, at most 500; a malformed body is a 400 with nothing read, and so is an id that isn't a whole number or plain ASCII digits (`_flag_id`; the review of Group 70, r1-5: "²" was an HTML 500, and "٥٧" read as spool 57). The spools are read in one list read (`read_spool_list(allow_archived=True)`; a spool it doesn't list, or every spool when the list can't be read, is read on its own through `_queue_item`, as each filament is: Spoolman's 404 "There is no spool #57 in Spoolman.", any other failure "Couldn't read …"). A label flagged already writes nothing.

Each other is written as `flag_spool_labels` writes it, the flag alone (`{"extra": {"needs_label_print": true}}`, merged by `update_spool` / `update_filament` into the live extras). A write whose answer was lost (`write_may_have_landed`) is read back: landed counts, and one FCC can't settle is "FCC couldn't tell whether spool #57 was flagged for a new label (…)" (`unsure`); a refusal is "Spool #57 wasn't flagged for a new label: <refusal_words>." with an ERROR hub.log line. Answers `{success, flagged, already, failed: [{id, type, msg, unsure?}]}`; with a failure, `msg` (three labels' words at most, then a count, and "Their labels are in the print queue all the same.") for the page's one 7 s warning, and one escaped WARNING Activity Log line naming each. No answer: the page says FCC can't tell whether they were flagged. `_flag_write` is in the write-site canary's `WRAPPER_WRITERS`, so a caller that drops its answer is red. Pinned by `tests/test_set_flags_70.py`.

## Writes: a filament's change marks its spools' labels

| `routes_print_queue.py` | `/api/filament/<id>/flag_spool_labels` (Group 23.3) |

Light label-invalidation: raises `needs_label_print` on a filament's UNARCHIVED spools when a spool-label-visible filament field (Brand/Type/Color-name, NOT hex) changed. Partial extra via `update_spool` (siblings preserved, no archive side-effect — no weight fields); per-spool best-effort + `errors[]` in response. Its list is `read_filament_spools(fid)` (Group 67.2): one it couldn't read answers `success: false` with words and an escaped WARNING Activity Log line (it flagged nothing and answered success), and the page says that, a spool Spoolman refused, or no answer at 7 s (it dropped them all). Each spool it couldn't mark carries `words` (`refusal_words`, a sentence, no address) and `may_have_saved` (its answer was lost), and the page says each group in its words ("Couldn't mark #9, #10 as needing a new label: Spoolman refused it: database is locked.", "FCC couldn't tell whether #9 was marked as needing a new label: Spoolman didn't answer in time."; the review of Group 67, A5: "Spoolman refused the change." of every one, an older FCC's answer keeping those words).
