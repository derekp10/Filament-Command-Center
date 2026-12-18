# FCC's label helper

A small program for the PC your label printer is plugged into. It prints the labels FCC
draws, with no CSV and no P-touch Editor: you press 🖨️ Print in FCC's print queue, and
the helper prints them.

It runs in PowerShell, which every Windows 10 and 11 PC has. Nothing is installed, it
needs no administrator, and it never changes the printer's saved settings.

## What it does

Every few seconds it asks FCC for the next print job of its label printer, prints each
label as its own page, waits until Windows says the job printed, and tells FCC.

- A label leaves FCC's print queue only once the helper says it printed, and only the
  copies that job printed: a copy you add while it prints stays queued for after it.
- A job the helper hears didn't print keeps its labels in the queue, and FCC's Activity Log
  says why. Through the driver, a job counts as printed once Windows says it is done: if the
  tape ran out part-way, Windows may still say so, so look at what came out.
- While Windows says the printer isn't ready (paused, offline, or with another job waiting),
  the helper takes no job. It tells FCC why, and FCC's Settings shows it beside the printer.
  Windows often can't tell a printer that is switched off: then the helper takes the job, and
  🛒 Queue's job list shows it held, as below.
- The helper never cancels a print in Windows by itself. When Windows holds a job (the
  printer is off or out of tape, the job is paused, another job is ahead of it, or it hasn't
  started for 30 seconds), FCC hears why, and 🛒 Queue's job list shows it as "Held by
  Windows" with a Cancel button. It prints once the printer is ready, or you press Cancel: the
  helper then cancels it in Windows' print queue, and its labels stay in FCC's queue. You can
  also cancel it in Windows' own print queue, and FCC hears that too. A job Windows is
  printing is waited for, however long it is. The one time the helper cancels a job is when
  FCC says it is no longer the helper's to print (you said in FCC that it printed, or pressed
  Print again): FCC refusing its word for another reason (its token was made again, say)
  only stops its words, and Windows finishes the job.
- While a job prints, FCC hears every minute how far it has got, and 🛒 Queue's job list shows
  it. So FCC never mistakes a long job for one whose helper went quiet.

## Setting it up

1. In FCC's Settings, under Label printers, add a printer with a name for where it is
   ("Computer room"), and copy its token.
2. Copy `fcc-label-helper.example.json` to `fcc-label-helper.json` in this folder, and fill
   it in:
   - `fcc_url`: FCC's address, as you open it in your browser.
   - `token`: the token you copied.
   - `printer`: the printer's name in Windows' Printers & scanners.
   - `ask_every_seconds`: how often it asks FCC for work (5 is fine).

   `fcc-label-helper.json` holds the token, so git never keeps it.
3. Check it, printing nothing:

   ```
   powershell -NoProfile -ExecutionPolicy Bypass -File fcc-label-helper.ps1 -Check
   ```

   It says whether the printer is ready, whether the driver's page fits each label size,
   and whether FCC knows its token.
4. Run it:

   ```
   powershell -NoProfile -ExecutionPolicy Bypass -File fcc-label-helper.ps1
   ```

   Leave its window open: it prints while it runs. Ctrl+C or closing the window stops it.
   One copy of it runs for a printer: a second one says another is running, and stops.

## Other ways to run it

- `-Once`: takes one job, prints it, and stops.
- `-DryRun`: takes one job and does everything but print it. It tells FCC the job didn't
  print, so its labels stay queued.

## The printer's own commands (tried on a PT-P710BT, 2026-12-17)

The helper can also send the printer its own commands, straight to its USB device, with no
Windows print queue and no driver in between. FCC turns each job into the commands Brother
documents for the printer. The printer then says what it is doing:

- Before each job the helper asks the printer for its status. With no tape, the cover open or
  the wrong tape in it, the helper takes no job, and FCC's Settings says why beside the printer.
- It sends one label at a time: a label, then the printer's word that it printed it and is
  ready for the next, then the next label, as Brother's manual does it. Sent all at once, a
  job of four printed all four, but the helper heard the printer confirm only two.
- After each label FCC hears how far the job has got, and 🛒 Queue's job list shows it
  ("3 of 12 printed so far").
- A label the printer never confirms is one FCC can't tell about: FCC asks you at once
  whether the job printed. An error stops the job where it is, and FCC says how many labels
  printed before it, in the printer's own words ("There is no tape in the printer").
- A printer that is switched off is seen as off. Through the driver, Windows doesn't know.

To use it, add `"send": "commands"` to `fcc-label-helper.json`. `printer` is then optional:
when it names the printer's Windows queue, the helper takes no job while Windows has one
waiting for the printer (it looks before each job, so a print you start in Windows while the
helper prints still waits for you). With more than one Brother printer plugged in, name the one
to use with `"usb_device"`: any part of its device path that the others' don't share. `-Check`
lists each printer's path when there are several, and shows the one it uses when there is one.

`-Check` asks the printer for its status, printing nothing, and says what FCC makes of it.

Tried on a PT-P710BT on 2026-12-17, with Brother's driver installed: the labels came out the
right way round and cut apart, the printer confirmed each one, and they matched the ones the
driver printed. `"send": "driver"` (or no `send` at all) still prints through the driver.

## More than one printer

Each label printer in FCC's Settings has its own token. A helper on another PC, with
another printer's token, prints only that printer's jobs.

## Needs

- 24 mm tape in the printer: FCC's labels are drawn for it.
- Brother's Windows driver for the printer, the one P-touch Editor prints through (not needed
  with `"send": "commands"`).
- Written for the Brother PT-P710BT. Another Brother P-touch printer may work: `-Check`
  says whether its driver gives the page FCC's labels need.
