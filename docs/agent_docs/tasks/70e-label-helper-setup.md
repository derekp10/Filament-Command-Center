# Group 70e — 🖨️ The Label Helper: an Icon by the Clock, and a Set-up Anyone Can Do

> **Status: DONE, merged to `dev` `095612c3` 2026-12-25** (Derek: *"Yes, merge it into dev and start the review"*); its agent review's fixes merged `7ca9d669` the same day (*"Sure go ahead."*). Built 2026-12-24, the evening the label release went to prod. Left before prod: see "Left".
> **Place in the recommended order:** 71 is next.
> **Pictures:** `.captures/g70e-2026-12-24/` (git-ignored): the helper on the PC and the two ways to set it up, drawn first, then the built ones.

## What Derek asked (2026-12-24)

- *"A question, does the label helper have to stay open as a powershell app on my desktop to work?"*
- *"Yah, a TSR, and making sure I can find and start it again if I do need to kill it for whatever reason. I think the whole process for another user probably needs a pass so it's easy to set up if they want to. Right now it only works because you took care of it, and it's not really covered as part of the install (and changed depending on where it's installed too.)"*

- On the two pictures: *"Yeah, picture 1 looks amazing. I'd say go with a first, the powershell, methiod, but if people aren't ok with that (a lot of malware happens this way.), the file mentiod is below available."*

## Before (2026-12-24, the release)

- The helper (`label-helper/fcc-label-helper.ps1`, 1,248 lines, Windows PowerShell 5.1) runs in a minimized console window; closing the window stops it. It writes only to that window: no log.
- Setting it up takes nine steps by hand: add a label printer in Settings, copy its token, get the `label-helper` folder out of FCC's code, copy the example settings, fill in FCC's address, the token and the printer's name, run `-Check` in PowerShell, start it, set it to start at log-in. Updating is copying files by hand.
- FCC's own README doesn't mention it. A Docker image built from `inventory-hub/` doesn't even hold it: the folder sits beside `inventory-hub/`, not in it (prod has it only because its app mounts the whole repo).
- What differs from PC to PC is FCC's address, the token, and which printer. FCC knows the first two; the third the helper can see on USB.

## The plan (Claude's, for Derek's veto unless marked **asked**)

**70e.1 The helper by the clock.** An icon in the notification area and no window: FCC's slanted tag; plain when ready, a blue ▶ while it prints, grey when the label printer is off, an orange ! when it needs a look (no tape, FCC not answering, FCC doesn't know it).
- Click: its window (how it stands, what it has been doing, Start when I log in, Open FCC, Quit…). Closing the window doesn't stop it. Right-click: the same as a menu, with Remove it from this PC… and, when there is one, Update.
- Quit asks once and says how to start it again: the Start menu, "FCC label helper". Quitting while a label prints offers to wait for it.
- Started again while it runs, it opens its window. One that hangs can be replaced from there.
- Its words also go to a log file beside it, kept small.
- One script, one process: the icon and window run on a thread of their own (C# 5 through `Add-Type`, as the helper's USB code is), so a wait on the printer never freezes them, and the print loop stays as it is. `-Check`, `-Once`, `-DryRun` and a run by hand keep the console.
- Started with no window: a minimized shortcut to `conhost.exe powershell.exe -WindowStyle Hidden …` (since 2026-12-29 only at log-in; the Start menu's entry opens the helper's `.cmd`, and `.claude/rules/label-helper.md` says why). Not `conhost --headless` (undocumented, and what security tools flag), not a script host started hidden (the pattern of malware), not an exe made on the PC (unsigned: Defender and Smart App Control).

**70e.2 The set-up, handed out by FCC.** Settings, Label Printers: each printer not heard from yet shows three steps. The line `irm http://<FCC>/label-helper/<printer> | iex` (**asked**: this first, or a file to download first; the other stays one press away) brings the helper with FCC's address and the printer's token filled in, puts it in `%LOCALAPPDATA%\FCC label helper`, finds the printer on USB, adds the Start menu entry, the log-in start and Windows' Installed apps entry, and starts it. No administrator, nothing to type.
- Run again on a PC that has it: updated, its settings changed to this FCC and this printer.
- Remove: the icon's menu, or Windows' Installed apps. It stops, takes away what the set-up added, and tells FCC.
- The helper's files move into `inventory-hub/` so every install of FCC holds them.
- By hand stays possible (the token, the example settings).

**70e.3 FCC's own words.** Settings says which PC a helper runs on and how it stands; 🛒 Queue's line and Remove…'s question say how to find it (the Start menu, the icon) in place of the folder and its .cmd files.

**70e.4 Updates.** FCC tells a helper when it has a newer one; the icon's menu then offers it, one click. Never by itself (Derek on prod's updates, 2026-11-17: "I didn't want auto updates happening and breaking prod"). An older helper goes on printing.

**70e.5 The paper.** README: a part on label printing under "Running it"; the helper's own README; the in-app help; CLAUDE.md. Then this PC's copy (`C:\Users\Derek\FCC label helper`) switched over, on Derek's OK.

## What was built

- **The icon, window and menu** (`inventory-hub/label_helper/fcc-label-tray.cs`, C# 5, compiled as the helper starts; `-Tray` in `fcc-label-helper.ps1`): as picture 1. The window lists what it did, from `helper.log` (kept small: one older file). Quit… says how to start it again and offers to wait for a print. Started again, it shows the one that runs; one that hangs is ended and started again from there (`-Restart`). "Start when I log in" follows Windows' own switch (Settings, Apps, Startup) both ways.
- **The set-up** (`fcc-label-setup.ps1`, `get.ps1`, `label_helper_files.py`, six routes in `routes_label_jobs.py`, `label_jobs.claim` / `goodbye` / `heard` / `refused_token`): the line, or the file. It asks before it changes what a PC does (another FCC, another label printer, a printer another PC has), each question opening on the answer that changes nothing; is refused while the printer prints; ends an older helper for that printer and names its folder; keeps settings a person changed by hand.
- **Settings' card** (`inv_label_print.js`): the steps with the line first, the file behind ⬇️ Download it as a file instead, 📄 Read what it runs, the token under Set it up by hand…. It turns green by itself. Remove… and a refused helper name the PC and say how to take the helper off.
- **Updates**: each ask says which files the helper is (`files`), each answer which FCC has (`helper_files`): the icon's menu and window, and Settings, offer Update it.
- **The paper**: FCC's README, the helper's README, CLAUDE.md, the reminder in `Feature-Buglist.md` ("Stuff to watch").
- Gone, replaced by the icon's own switch: `start-at-login.ps1` and its two `.cmd` files.

## Claude's calls (for Derek's veto)

1. Each set-up gives the printer a new token, so an earlier helper for it stops, here or on another PC, and says where the printer is set up now.
2. The set-up installs for one Windows user, with no administrator: `%LOCALAPPDATA%\FCC label helper`.
3. The pasted line's text holds no token, and FCC hands out only the helper's three files, never a settings file.
4. The helper never updates by itself: its window, its menu and FCC's Settings offer it.
5. FCC gets no password for this: anyone on the home network who can open FCC can set a PC up, as they can already print from it and read its tokens in Settings.

## Checks

- The real scripts under Windows PowerShell, unseen, against FCC's own routes (`tests/test_label_tray_70e.py`, 40 tests): the pasted line, pasted again, an update, a removal through Windows' own uninstall entry, two printers' helpers on one PC, a hand-copied older helper, a stuck one, a folder named in letters outside the PC's code page.
- FCC's half (`tests/test_label_helper_setup_70e.py`) and the card (`tests/test_label_printers_settings_70e.py`). Twenty-six deliberate breaks in a copy of the page, the scripts and FCC's half: each noticed by a test.
- The whole offline suite on `0be8be64`: 15,072 tests, 0 failed. Nothing of the tests stayed on the PC, and his real helper ran on through all of it. Dev's FCC (Linux) hands out the same files as Windows, no token, no settings file.
- Bugs of its own found and fixed on the way: setting up one of a PC's two label printers would have ended both helpers; the shortcuts lost letters outside the PC's code page; the window's list opened away from its last line.
- Not tried: ~~a real label with the new helper~~ (printed 2026-12-25: "Left", 3), Windows 10, a PC with Smart App Control on, a PC with no Brother driver, another Brother model.

## The agent review (2026-12-25, the night of the merge)

Two reviewers read the PC's half and FCC's half and found 30 things (2 red, 10 orange, 18 yellow); each was seen red in a test, then fixed (`fix/label-helper-review`, merged to `dev` `7ca9d669` the same day; branch deleted). A third agent checked the fixed code: all 30 hold, and it found two small older things, fixed too. The brief, the notes, the findings and a picture of what changed to look at are in `.captures/g70e-review-2026-12-25/` (git-ignored). About 1.4 million tokens (a million was what Derek had been told).

- **An update or a set-up never leaves the PC without its helper.** The newer files, the settings and the start at log-in are in place, all of them or none, before the helper that runs is ended; what goes wrong is said where the person can read it, and holds nothing else up. (An update that couldn't finish asked in a box nobody saw, and Update, Remove and the line did nothing from then on.)
- **Never two helpers on one label printer.** The set-up finds every helper the person has (running or only started at log-in, with settings it can't read, started by hand in a PowerShell window or with Run with PowerShell), asks FCC whose each one is, ends this printer's own, and asks before it ends any other that may share the printer.
- **A helper FCC refuses leaves the printer alone**: it asks FCC before it first reaches for the printer, and again after each refusal. (It sent the printer a status request every 5 seconds, also while the helper that took its place printed.)
- **Only the label printer is the label printer**: a Brother laser on USB is left alone, and a print started in Windows goes first without naming the printer.
- **Settings' card tells the truth at each step**: being set up, a set-up that hasn't finished, a new token its helper doesn't have, a PC that is off, a helper quiet for half a minute, FCC not answering (dashed). The button is Set up its PC….
- **It says why it can't start**, in a box and in its log; two starts within a moment leave one helper; each copy put there by hand has a log-in start of its own, two in folders of one name included; the line works from the 32-bit PowerShell and behind a proxy that names the port.
- **It starts while Windows' print service is down** when it sends the printer's own commands; one that prints through Windows waits for the service, then says what is wrong.

Tests: `tests/test_review_70e_pc.py` (the real scripts, unseen) and `tests/test_review_70e_fcc.py` (FCC's half and the card). The whole offline suite after it: 15,142 tests, 0 failed on `4635eda7`. Not tried: the set-up's questions on a real screen. (A real label came out that evening: "Left", 3.)

### His look at it (2026-12-25)

- *"First is the setup by hand. I feel like we should call it some other way"*, and of the set-up's question about a helper "started by hand": *"does this by hand method also start up the TSR, or is it just the PowerShell version?"* The words meant two things: a helper whose files a person copies there (it runs as the icon too), and one started by typing its script in a PowerShell window (no icon). **His pick: A, Manual set-up…** The other one is now "running in a PowerShell window on this PC, with no icon by the clock".
- *"The PowerShell method requires you to download files already and then have them in the right spot. Or like I'm not certain how installation works"*. The card's step 3 now says it (Claude's words): "The line does the rest: it downloads the label helper from this FCC, installs it and connects it to this printer." The helper's README says what the token is for.
- Pictures: `.captures/g70e-review-2026-12-25/names_sheet.png` (the names) and `two_ways.png` (as built). Tests: 1,468 label and page tests, 1 failed: a race in one of the review's own new tests (a read on its way as the test moved the clock), put right and run again.

## Left

1. ~~His merge word~~: given and merged, 2026-12-25.
2. ~~A small agent review before prod~~: done, above; its fixes merged to `dev` `7ca9d669`, 2026-12-25.
3. ~~One real label from dev with the new helper, with him at the PC~~: done, 2026-12-25, 23:04 to 23:14. His installed helper was ended while idle, the repo's `inventory-hub/label_helper/FCC label helper.cmd` opened as a double-click opens it (never dev's pasted line, which would switch his PC from prod to dev), and spool #63 printed from dev: heard after 5 s, out 12 s after it took the job, try 1, copy by copy. Its icon and window looked as drawn. *"Label scanns and loooks fine."* It quit when asked, and his installed helper is back, heard by prod. He had ticked Start when I log in in the test copy's window, and took it off again; the tick says nothing of another helper that starts already (`Feature-Buglist.md`, 💡).
4. ~~A release~~: done, `main` `d7050ad5`, 2026-12-26 01:40 (*"Yes, merge dev into main and push it"*), on prod at 01:49 by his play press, checked live read-only (one clean start, no error, its data files unchanged, his older helper heard, the set-up it hands out the tested one with no token in it). Before it, the runs on dev, 2026-12-26 (*"Yes, run the browser tests on dev tonight"*): all 1,915 tests that need dev: 1,906 passed, 0 failed (9 skipped as usual: 5 opt-in, 4 for want of a printer that prints or an empty one); the 34 on dev's real Spoolman and the attribute manager's 4 safe ones passed; dev's data and field definitions unchanged. The release holds only this group: the deploy script, the field set-up, the libraries and the settings are as on `main`. His PC keeps the older helper until 5, and that one prints from the new FCC. Checked 2026-12-25, its own code (`5c83625a`) against FCC's real routes with the tests' pretend printer: 9 labels in one job, a box with its four slot labels among them; a cancel part-way; no tape; Windows' way; and, once the printer is set up on another PC, refused in words with nothing printed. The script is in `.captures/g70e-review-2026-12-25/older-helper/`; run it again before a release that changes what the helper asks FCC.
5. ~~Then his PC~~: done, 2026-12-26 02:02, prod's line pasted. The new helper took the old one's place with nothing asked, prod heard it 8 seconds after its start, and it alone starts at log-in; the old one's folder, `C:\Users\Derek\FCC label helper\`, is deleted at Derek's word. Two things met on the way are in `Feature-Buglist.md`: a page left open across an update says nothing, and the line's Copy button copied nothing for him.

## Checked before drawing (2026-12-24, on this PC)

- `irm http://<this PC on the network>:<port>/… | iex` ran the helper's own USB code at Windows' default execution policy: 1.0 s, no warning, full language mode, and what it writes carries no "from the internet" mark.
- Windows PowerShell draws the icon, the menu and the window (150% scale); the icon reads at 16 px on a dark and a light taskbar.
- Windows 11's Smart App Control, where it is on, stops unsigned scripts: the set-up must say so in words and stop. It is off on this PC, so that isn't tried.

## Limits, said where they matter

Windows 10 and 11 only; the printer on USB; the helper runs while a person is logged in; tried with a Brother PT-P710BT.
