# FCC's label helper

A small program for the PC your label printer is plugged into. It prints the labels FCC
draws, with no CSV and no P-touch Editor: you press 🖨️ Print in FCC's print queue, and
the helper prints them.

It runs in PowerShell, which every Windows 10 and 11 PC has. Nothing is installed, it
needs no administrator, and it never changes the printer's saved settings.

## What it does

Every few seconds it asks FCC for the next print job of its label printer, prints each
label as its own page, waits until Windows says the job printed, and tells FCC.

- A label leaves FCC's print queue only once the helper says it printed.
- A job that couldn't print keeps its labels in the queue, and FCC's Activity Log says why
  ("it is out of tape").
- While the printer isn't ready (off, unplugged, paused, or with another job waiting), the
  helper takes no job. It tells FCC why, and FCC's Settings shows it beside the printer.
- A job Windows still holds after two minutes is cancelled, so it never prints later by
  surprise when the printer is switched on.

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

## Other ways to run it

- `-Once`: takes one job, prints it, and stops.
- `-DryRun`: takes one job and does everything but print it. It tells FCC the job didn't
  print, so its labels stay queued.

## More than one printer

Each label printer in FCC's Settings has its own token. A helper on another PC, with
another printer's token, prints only that printer's jobs.

## Needs

- 24 mm tape in the printer: FCC's labels are drawn for it.
- Brother's Windows driver for the printer: the one P-touch Editor prints through.
- Written for the Brother PT-P710BT. Another Brother P-touch printer may work: `-Check`
  says whether its driver gives the page FCC's labels need.
