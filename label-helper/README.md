# FCC's label helper

A small program for the PC your label printer is plugged into. It prints the labels FCC
draws, with no CSV and no P-touch Editor: you press 🖨️ Print in FCC's print queue, and
the helper prints them.

It runs in PowerShell, which every Windows 10 and 11 PC has. Nothing is installed, it
needs no administrator, and it never changes the printer's saved settings.

## What it does

Every few seconds it asks FCC for the next print job of its label printer, prints each
label as its own page, waits until the printer (or Windows) says the job printed, and tells
FCC.

- A label leaves FCC's print queue only once it has printed, and only the copies that
  printed: a copy you add while a job prints stays queued for after it. With the printer's
  own commands (below), the copies leave one by one, each as soon as the printer has printed
  it and cut it off. Through the driver, a job's labels leave together once Windows says it
  printed.
- A job the helper hears didn't print keeps its labels in the queue, and FCC's Activity Log
  says why. Through the driver, a job counts as printed once Windows says it is done: if the
  tape ran out part-way, Windows may still say so, so look at what came out.
- While Windows says the printer isn't ready (paused, offline, or with another job waiting),
  the helper takes no job. It tells FCC why, and FCC's Settings shows it beside the printer.
  Windows often can't tell a printer that is switched off: then the helper takes the job, and
  🛒 Queue's job list shows it held, as below.
- You can stop a job while it prints: press Stop… on it at the top of 🛒 Queue (Cancel… for one
  printing through Windows).
  - With the printer's own commands, the printer stops once it has printed the labels it
    already has (the one printing and the one sent after it: FCC names them when it asks),
    then prints a short blank page, which the
    printer stretches to about 25 mm, carrying that last label past the cutter to be cut off.
    The blank stays in the printer and comes out as your next print's blank start, so a
    stopped print costs no extra tape.
    FCC asks whether the labels it didn't print stay in the print queue or come off it.
  - Through the driver, the helper cancels the job in Windows' print queue. Windows has
    usually sent its labels to the printer already, so they may all print: FCC then asks you
    whether it printed.
- The helper never cancels a print in Windows by itself. When Windows holds a job (the
  printer is off or out of tape, the job is paused, another job is ahead of it, or it hasn't
  started for 30 seconds), FCC hears why, and 🛒 Queue's job list shows it as "Held by
  Windows" with a Cancel button. It prints once the printer is ready, or you press Cancel: the
  helper then cancels it in Windows' print queue, and its labels stay in FCC's queue. You can
  also cancel it in Windows' own print queue, and FCC hears that too. A job Windows is
  printing is waited for, however long it is. Besides your Cancel, the helper stops a job only
  when FCC says it is no longer the helper's to print (you said in FCC that it printed, or
  pressed Send the job again): FCC refusing its word for another reason (its token was made again,
  say) only stops its words, and the job finishes.
- While a job prints, FCC hears how far it has got, and 🛒 Queue's job list shows it: through
  the driver every 10 seconds, with the printer's own commands after every label. So FCC never
  mistakes a long job for one whose helper went quiet, and your Cancel reaches the helper
  within seconds.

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

   Or double-click `FCC label helper.cmd` in this folder, which starts it minimized.

## Starting it when you log in

Put this folder somewhere it can stay (`FCC label helper` in your user folder, say): the PC
starts the helper from there. Then double-click `Start when I log in.cmd`. The helper starts
now, and each time you log in to this PC, in a minimized window. FCC's 🛒 Queue always says
whether it is running.

It is one shortcut, "FCC label helper", in your own Startup folder: nothing is installed, and
Windows lists it with the other programs that start by themselves (Settings, Apps, Startup).

## When the label printer moves, is replaced or goes

A helper that starts by itself keeps starting after its printer has left the PC. So on the PC
the printer leaves:

1. Double-click `Stop starting when I log in.cmd` in the helper's folder, which also stops it
   now. Or switch FCC label helper off in Windows (Settings, Apps, Startup), and close its
   window.
2. A printer on another PC now: set the helper up there. It can keep its name and token in FCC:
   copy this folder over, settings and all, and start it there.
3. No label printer any more, or another kind: take it off the list in FCC (Settings, Label
   Printers, Remove…), and delete the folder. FCC reminds you of the first step as you do.
   P-touch Editor can still print the CSV files FCC writes (📄 Export CSV in 🛒 Queue).

A helper whose printer was taken off FCC's list, or was given a new token, says so in its
window, with where to turn it off.

## Updating the helper

When a new FCC brings a new helper, copy the new `fcc-label-helper.ps1` (in the
`label-helper` folder of FCC's code) over the old one on the PC the printer is plugged into,
keeping your `fcc-label-helper.json`, and the `.cmd` files and `start-at-login.ps1` with it.
Then stop the helper (Ctrl+C, or close its window) and start it again, as in step 4.

An older helper still prints with a newer FCC, but with the printer's own commands it can't
stop a job part-way, and a job's labels leave the print queue only once the whole job has
printed. 🛒 Queue's job list says so beside such a job.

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
- After each label FCC hears which labels have come out, and 🛒 Queue's job list shows how far
  the job has got ("1 printed, printing the 2nd"). Each copy leaves the print queue as it
  comes out.
- FCC then says which labels it still wants. Lower a label's count in 🛒 Queue, or take it off
  with ❌, while the job prints, and the copies the printer hasn't started are left out. Through
  the driver, Windows has the whole job at once, so such a change doesn't reach a job it is
  printing.
- A label sent with more to come stays in the printer, uncut, until the next one prints. So
  when a job stops part-way (your Cancel, or copies you took off), the helper ends it with a
  blank piece of tape that carries the last label past the cutter, which cuts it off; the
  blank piece stays in the printer for the next print. That label counts as out only once
  the printer says it is ready again after the blank piece: if the printer stops before
  then, it stays in FCC's queue, and FCC says it may be inside the printer.
- A label the printer never confirms is one FCC can't tell about: FCC asks you at once
  whether the job printed. It printed then takes off the labels FCC couldn't confirm (the one
  printing and the one sent after it), and the labels never sent stay in the queue; It didn't
  print keeps them all. A job the helper sent nothing of didn't print, and FCC asks nothing.
  An error stops the job where it is, and FCC says how many labels
  printed before it, in the printer's own words ("There is no tape in the printer"). When a
  label may still be inside the printer, uncut, FCC says so: open the cover and take it out.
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
