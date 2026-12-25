# Group 70e — 🖨️ The Label Helper: an Icon by the Clock, and a Set-up Anyone Can Do

> **Status: STARTED 2026-12-24** at Derek's word, the evening the label release went to prod.
> **Place in the recommended order:** next (before 71).
> **Pictures first:** `.captures/g70e-2026-12-24/` (git-ignored): the helper on the PC, and the two ways to set it up.

## What Derek asked (2026-12-24)

- *"A question, does the label helper have to stay open as a powershell app on my desktop to work?"*
- *"Yah, a TSR, and making sure I can find and start it again if I do need to kill it for whatever reason. I think the whole process for another user probably needs a pass so it's easy to set up if they want to. Right now it only works because you took care of it, and it's not really covered as part of the install (and changed depending on where it's installed too.)"*

## Today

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
- Started with no window: a minimized shortcut to `conhost.exe powershell.exe -WindowStyle Hidden …`. Not `conhost --headless` (undocumented, and what security tools flag), not a script host started hidden (the pattern of malware), not an exe made on the PC (unsigned: Defender and Smart App Control).

**70e.2 The set-up, handed out by FCC.** Settings, Label Printers: each printer not heard from yet shows three steps. The line `irm http://<FCC>/label-helper/<printer> | iex` (**asked**: this first, or a file to download first; the other stays one press away) brings the helper with FCC's address and the printer's token filled in, puts it in `%LOCALAPPDATA%\FCC label helper`, finds the printer on USB, adds the Start menu entry, the log-in start and Windows' Installed apps entry, and starts it. No administrator, nothing to type.
- Run again on a PC that has it: updated, its settings changed to this FCC and this printer.
- Remove: the icon's menu, or Windows' Installed apps. It stops, takes away what the set-up added, and tells FCC.
- The helper's files move into `inventory-hub/` so every install of FCC holds them.
- By hand stays possible (the token, the example settings).

**70e.3 FCC's own words.** Settings says which PC a helper runs on and how it stands; 🛒 Queue's line and Remove…'s question say how to find it (the Start menu, the icon) in place of the folder and its .cmd files.

**70e.4 Updates.** FCC tells a helper when it has a newer one; the icon's menu then offers it, one click. Never by itself (Derek on prod's updates, 2026-11-17: "I didn't want auto updates happening and breaking prod"). An older helper goes on printing.

**70e.5 The paper.** README: a part on label printing under "Running it"; the helper's own README; the in-app help; CLAUDE.md. Then this PC's copy (`C:\Users\Derek\FCC label helper`) switched over, on Derek's OK.

## Checked before drawing (2026-12-24, on this PC)

- `irm http://<this PC on the network>:<port>/… | iex` ran the helper's own USB code at Windows' default execution policy: 1.0 s, no warning, full language mode, and what it writes carries no "from the internet" mark.
- Windows PowerShell draws the icon, the menu and the window (150% scale); the icon reads at 16 px on a dark and a light taskbar.
- Windows 11's Smart App Control, where it is on, stops unsigned scripts: the set-up must say so in words and stop. It is off on this PC, so that isn't tried.

## Limits, said where they matter

Windows 10 and 11 only; the printer on USB; the helper runs while a person is logged in; tried with a Brother PT-P710BT.
