# Review checklist

These are the lenses that found real bugs in FCC's reviews (Groups 50, 57, 58 and 61, 2026-10 and 11). They're here so that a review run from a new chat starts with them and doesn't rediscover them. Use the lenses that fit the change, prove every finding on the real code or page, and state the failure as concrete inputs or state leading to a wrong result or a crash.

## 1. A scanner is a keyboard
A scan is keys followed by an Enter. Check each of these against every key handler, dialog, button, box and list the change touches:
- **The scan's Enter.** It ends the scan and presses nothing. A handler that acts on Enter asks `window.enterIsAScan()` first. A scanner set to send CR LF sends a second Enter, so allow for one 100 ms after the first.
- **The scan's letters.** A label's own letters before its ':' can reach a letter shortcut: the I and D of `ID:`, the L, O and C of `LOC:`, the F of `FIL:`, the S of `SPL:`, the C of `CMD:`. The shortcut must leave the scan whole. A key a scan can carry (a '/' in a URL) is claimed only when `window.scanIsArriving()` says no.
- **A Space inside a scan.** It presses no button, link, `[role=button]`, `summary` or checkbox. A LocationID can hold a Space.
- **Slow scanners.** Keys can arrive 40 to 150 ms apart, a scanner can stall for up to 2 s, a scan can be split across a focus move, and two scans can arrive glued together. `isScanInFlight` alone is never enough.
- **Upper case.** Caps Lock, or a scanner set to upper case, sends a QR's payload upper-cased. An id compared case-sensitively then misses.
- **A QR's text must not contain another command.** `logic.resolve_scan` matches commands by substring: a name containing `CMD:AUDIT` is read as the audit toggle, and one containing `CMD:CANCEL` as cancel.
- **A double read.** The same label read twice must do nothing more the second time, and must never toggle.
- **A scan into a text box** goes to the scan path (`installFieldScanCapture`), never into the box. The box gets its text and caret back.

## 2. A double click, a double tap, a held key
- **The second press of a double click lands on whatever is now under the pointer** when the first press removed, moved or brought something there: a dialog closing or opening, a panel hiding or showing, a strip appearing. Try every press that changes what is on screen, at several window sizes and list lengths (`tests/test_audit_double_click_58_e2e.py` shows the shape).
- A held Enter auto-repeats. A repeat must never answer the next dialog.
- A press made twice inside 700 ms does what it did once.
- **What moves by itself moves under a finger.** A poll's answer that adds or takes away a line slides every control below it, on a phone the whole window: a press that starts right after it, on a control that wasn't at that spot, isn't a press on it (Group 70d's review, K4: a tap meant for one button printed). What the person's own press moved holds nothing off.
- **A stack that closes up moves the rest from under a click.** Toasts, cards, rows: one that is pressed away, ends by itself or makes room for another moves its neighbours while a click is on its way to one (Group 71's review: the second of two toasts, clicked right after the first, put the spool in the slot under it). Press them one after the other with a real mouse at 0.2, 0.4 and 0.7 s, with a finger, and as one comes up or ends. Then two changes at once, one ending just as another joins, and a second one pressed while the first's going is still fresh: a mend for each case on its own left five more, and one question asked of every press (what lay here before the first change of the last 0.4 s?) closed them all. Leave the room of what was pressed away, and let a press that began on the page stay the page's to its end.
- **A browser says the mouse has come onto a row when the row came under a mouse at rest:** the arrows scroll the list, a toast or an overlay over it goes. A row that lights on `mouseenter` then takes the arrows' pick (Force Location's list sent the arrows back to its top at every scroll, since it was made; Group 71's review). Rest a real mouse on the list, press the arrows past what shows, take away what lies over it, move the mouse one pixel, then press Enter. Then turn its wheel: what the wheel brings under the mouse is the mouse's own, and lights (the first mend forgot it, and the light stayed on a row that had scrolled away). `window.fccMouseMoved(e)` says which it was.
- **A list drawn again while a button is held loses the press.** A press on one row can end something in another (a browser's color box closes, a box is left) and send a save whose answer comes before the button is let go: a card that draws its rows afresh then has a new button under the pointer, and the click goes nowhere (Group 71's review of the location badge colors in Settings). Change the rows in place, keep the room of a button or a word that comes and goes, and press with the answer held until the button is down.
- **The browser's own box (a color, a file) takes the keys, all but one.** The page never hears what is typed there, only the release of the Enter that closed it: a double Enter, or a scanner's CR LF, opened the box again and the next scan went into it (Group 71). An Escape there tells the page the old value and no `change`. Drive the real box once, not only a stand-in: Playwright's full Chromium opens it unseen (`channel="chromium"`), its headless shell doesn't.
- **What a person just picked goes back for a moment.** A second pick made while the first one's save is out, a reset, a save with no answer: watch every color the row shows on the way, not only the last (Group 71's badge went back to the first pick for as long as the second save took).

## 3. Overlays stack
- Only the overlay on top answers Escape, Enter and its own keys (`window.isTopOverlay`). The ⌨️ shortcut list sits above everything.
- Toasts sit under overlays, so a message the person must read while an overlay is up also goes on the overlay.
- When a host closes, everything it opened closes with it. Tab stays inside a window that traps it.
- Nothing may be pressed through a covering overlay, a processing dim, or a Bootstrap dialog that is fading.

## 4. Run it for real
- **Writes:** drive the real write functions over `tests/spoolman_extra_fake.SpoolmanHTTPFake`, never a mocked `update_spool` or `perform_smart_move`. Mocked engines hid a 5-month no-op.
- **New tests must fail on the old code** (`git archive <old sha>`). A test that passes on both proves nothing.
- **A page over made-up answers checks what its author believed.** Drive the page over the server's real routes too, with a pretend device (`tests/label_board.py`: a label helper that takes, prints and stops jobs): Group 70d's review found 24 oranges and a red there, after 14,832 green tests.
- **A button that names a number does that many.** Press it, and count what the server did (Print 2 labels now printed 4, Add said 6 and 5 were new: Group 70d's review, P2).
- **The page:** check it on the real dashboard at several sizes: 1600×1300, 1366×768, a short laptop window and 390 px phone width. Do the same at Text size Large and Extra Large, and with long lists.
- **Reds during a busy run:** a red in a BUSY RUN, or while something CPU-heavy is running, may be load noise. Run it again on its own before believing it.
- **Skips after a harness change:** when a change alters what every test starts with (a fixture's default, a route every page gets), map the full run's skips to their tests (a `--co -q` listing gives the run's order) and compare them with the run before it. A test that read the old shared state and skips when it finds nothing goes quiet, not red: after Group 68.7 gave every browser test its own empty scan buffer, the buffer badge test could never run again, and only its skip showed it.
- **A test of an order holds, never waits:** a test of what happens when B comes while A is still out holds A until B has happened (released by name, and asserted still out right after B), never for a fixed time. On a slow run a fixed hold lets A land first, the order never happens, and the test passes whatever the code does (Group 68's review, Y1).
- **A check's promises are its cases:** each shape a canary's or a check's docstring says it catches is a made-up case its test feeds it, and each shape it says it can't see is pinned as missed, so the docstring and the code can't drift apart (Group 68's review: three canaries had, E7, E8 and F4).
- **A timed sequence is read on the page's clock:** a double click, or a scanner's pace, staged as separate Playwright calls has a round trip between each, and a hiccup there can push the second press past the page's window, where the page rightly reads a person's next press and the case goes red for nothing in the page. Read when the page handled each press (`performance.now()` at its pointerdown, on the window ahead of the page's own listeners) and skip a case the page saw too slowly, saying so (Group 68's final full run, `test_audit_double_click_58_e2e.py`'s `Board`), unless the page held the presses up itself, or a regression that makes a press slow is blamed on the machine (the check of Group 68's review fixes, L5). Read each press's handling once, from when the page handled each event (`performance.now()` in a window capture listener) to a task queued there, the event's `timeStamp` telling only a test's late press from a busy page (Chromium runs input ahead of other tasks, so a task posted at a press can run after the next event, and summed it counted a press twice: the end check of Group 68, C5; read from when the browser made the event, a page busy before the first press was handled counted as that press's own handling: the check of its fixes, P5); fail only where a person's double click would have its second press handled past the page's 700 ms window (the first press's pointerdown handling, no less than a person's 100 ms press, plus its pointerup and click handling, each counted once: C4, where half a second failed a page whose shield still worked); and call work between the presses that isn't the first press's own the page being busy, never the press's handling (C6).
- **A case starts from its own state, the page's beliefs included:** a reset that clears the screen but leaves the page believing in the last case's session (an audit, a bulk move) makes the next case's outcome hang on when the heartbeat comes: the 1366x640 report case went red in every run of its board as a batch and green in the full run. Put the belief back the page's own way, its fake server told first.
- **A source check that keeps growing is closed where the thing happens:** a canary that reads the source for a class of harm (a page reaching dev's buffer, a script writing prod) meets a new spelling at every review, and each review found more. Where the harm happens at run time in the test tools, guard it there as well (Group 68's check of the end check's fixes: conftest owns every browser context at its birth, refuses a buffer write unsent, and answers a route handler's pass of the buffer request from the page's own buffer, N6 to N9), and keep the source check for what it can name. A run-time guard inside a callback a library runs (a route handler) never raises there: an exception in a sync Playwright route handler closes its connection, and the next test on the session's browser hung. Answer safely and fail the test at its end.
- **A stand-in prints what the real tool prints:** a test's stand-in for an outside tool (TrueNAS's midclt, Excel, a scanner, Spoolman) prints what the real one prints, in its order, read from the tool's own code or a run of it. midclt's stand-in printed TrueNAS's error first and drew no progress bar, so the deploy's "first line" passed its tests while real midclt's first line was the bar's blank one; the sheet round trip's said Excel saves an export back byte for byte, which Excel 2013 never does (the check of Group 68's review fixes, G1 and J6).

## 5. Reads and writes tell the truth
- A read that fails says "couldn't read". It never says empty, none or 0.
- Read strictly before writing. Take one last look at each record right before its write, and if anything changed, leave the record alone rather than write. A number read earlier can name another record by then: dev's Spoolman gives a deleted highest id to the next record made, so a write or a delete by an id first checks the record is the one meant, by its registered time or its name (Group 68's review, E2 and Y3). A check of what is on a record reads what is on it now, never the list of numbers it deleted: one freed a moment ago may be a new record's (the check of its fixes, L1).
- `update_spool` timing out is a READ timeout, so the write may have landed. Re-read before calling it failed.
- **A browser's yes is no proof.** An ad blocker that stops a page's copy answers it as if it had worked (`execCommand('copy')` true, `writeText` resolved): the page said "✓ Copied" of nothing (Group 71, 71.8; Derek runs uBlock Origin). Say what is seen to have happened, the copy's own event, and try the page once with what people really run beside it.
- **A file that is only busy isn't broken.** One refused read of config.json (a backup program held it) counted as a corrupt file, so the save went onto the older backup copy, and the change made last was gone (Group 71's review; the writer was older). Refuse one read and look at what the next save writes; wait and read again, then refuse the save. And work a change to one entry of a list out from the very copy the write goes onto, never from a read of its own.
- Clear an extra by sending the delete sentinel. The extras merge keeps a key that is left out. Respect `SYSTEM_MANAGED_EXTRAS`.

## 6. Order and staleness
- An older answer never paints over a newer one: order answers by request sequence.
- A window that edits what the server keeps opens on the server's own copy, follows it while it is up, and sends one more or one fewer, never the number it shows (Group 70d's review, P1: a + wrote over another browser's count).
- What was asked before a window closed is finished all the same, and its end is still said (P8: labels were queued, never printed, and nothing said so).
- A question names what it is about (a session or record id), and a Yes for something that has ended or changed is refused.
- Files that work as a pair say which go together: a sheet read with another export's snapshot took old values for edits and wrote a print's charge back over (the check of Group 68's review fixes, J2).
- An end, a restart or a second tab can happen at any moment. A scan or press meant for something that has ended does nothing, and says so.

## 7. Spools and places
- Never take a spool off a printing head, and never load a head, unless the person was asked.
- One slot holds one spool, and a one-spool place holds one. Two records must never claim the same slot.
- Archived spools, deleted spools (Spoolman's 404 body is a truthy dict) and spools in the scan buffer all need handling.
- Every move has an Undo, or says why it has none. Undo reads where things are now.

## 8. What a person reads
- Activity Log messages are HTML: escape any outside text that goes into them. A value in an inline handler goes through `SpoolCardBuilder.jsArg`.
- Text in front of the user never uses Derek's own IDs or names as examples.
- Check readable contrast (the contrast guard), the named text sizes (no hand-typed size under the floor), and keyboard navigation (arrows, Enter, Escape, the primary input focused).
- Register every new shortcut with `window.registerShortcut`.

## 9. The repo's own rules
- Call collaborators module-qualified. Patch a private helper on its defining module.
- The container runs Python 3.11: no 3.12+ syntax.
- New modules stay flat. Update `tests/test_route_table_pin.py` deliberately.
- `grep -n "^## Writes:" .claude/rules/*.md` lists every write path.

## 10. A program on a person's PC
From the review of Group 70e (the label helper and its set-up, 2026-12-25: 32 findings).
- **Find it by what runs,** never by a folder or a shortcut's name: a copy started by hand in a window, with Run with PowerShell, from a folder moved, renamed or sharing another's name, or with settings that can't be read. Say in words what can't be found.
- **An update is whole or not at all.** The newer files, their settings and their log-in start are on the disk before what runs is ended; a step that fails puts the old ones back and starts them, waiting for a file something holds.
- **What must be alone asks first.** Two programs on one device spoil each other's work, so ask the server whose it is before touching the device, at the start and after a refusal.
- **A look is no ask.** A set-up or a check that asks the server must not read there as the program running.
- **What isn't there yet at log-in, or at all:** the network, the server, the print service, a file a backup holds. Wait, go on without it, or say what to do; never tell the person to set it up again.
- **Never end or take away what may be something else's.** Ask, and open the question on the answer that changes nothing.
- **Prove how Windows behaves before writing for it:** a fix for an administrator's window went in on a guess and came out again once the access list was read.
- **Its tests never reach the real one:** a stand-in root and an unseen mode, both set in every test, and a look afterwards that the person's own still runs.
