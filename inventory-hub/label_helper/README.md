# FCC's label helper

A small program for the Windows PC your label printer is plugged into. You press 🖨️ Print in
FCC, on any device, and the helper prints the labels: no CSV files and no P-touch Editor. It
lives as a label icon by the clock.

It runs in Windows' own PowerShell, on Windows 10 and 11. It needs no administrator and installs
no driver, and it never changes the printer's saved settings.

## Setting it up

1. In FCC, open ⚙️ Settings, **🏷️ Label Printers**, and add your label printer with a name for
   where it is.
2. On the PC it is plugged into, open that page and copy the line it shows. Open the Start menu,
   type **PowerShell**, press Enter, right-click in its window to paste the line, and press Enter.
3. The line does the rest: it downloads the helper from your FCC, installs it and connects it to that
   printer. The helper's window opens, its icon shows by the clock, and the printer turns green in FCC.

**Rather not paste a line?** A lot of malware arrives that way, so it is a fair question to ask.
**📄 Read what it runs** shows the text first, and the text says what it does and where to read the
rest. **⬇️ Download it as a file instead** gives you a file to double-click. It does the same, but
Windows doesn't know the file, so it asks about it: press More info, then Run anyway.

What the set-up puts on the PC, for you alone:

- the helper, in a folder of its own: `%LOCALAPPDATA%\FCC label helper`;
- **FCC label helper** in your Start menu, and in Windows' list of installed apps;
- a shortcut that starts it when you log in (its window and its menu turn that off).

It takes the place of a label helper you have there already. When that one prints for another label
printer, or for another FCC, it asks first.

A new icon often starts behind the **^** by the clock: drag it out from there to keep it in view.

## The icon

| It looks | It means |
| --- | --- |
| a yellow label | Ready. |
| with a blue ▶ | It is printing. |
| grey | The label printer is off or unplugged. Labels wait in FCC. |
| with an orange **!** | It needs a look: hover over it, or click it, to see why. |
| with a green arrow | FCC has a newer helper: right-click it, **Update it**. A ▶ or a **!** comes first. |

Click it for its window, which says how it stands and what it has been doing. Right-click it for
its menu: open FCC, start when you log in, update it, remove it from this PC, quit.

**To stop it:** right-click, **Quit…**. If it is printing, it offers to finish first. Labels you
print meanwhile wait in FCC.

**To start it again:** open the Start menu and type **FCC label helper**. The same shows its window
when it is running already, so you never have to hunt for the icon.

## Later on

- **FCC has a newer helper:** the icon gets a green arrow, and its menu and window offer **Update
  it**. Nothing updates by itself. An older helper goes on printing.
- **The label printer moves to another PC:** in FCC's Settings, press **Set up its PC…** beside it,
  and follow the same steps on the new PC. The helper on the old one stops printing for it and says
  so; right-click its icon there and choose **Remove it from this PC…**.
- **The label printer goes:** **Remove it from this PC…**, then **Remove…** beside it in FCC's
  Settings. P-touch Editor can still print the CSV files FCC writes (📄 Export in 🛒 Queue).

## What it does while it runs

Every few seconds it asks FCC for work, and tells FCC when its printer can't print, so FCC says why
wherever you print. With each ask it shows its token, a secret key FCC made for that label printer, so
FCC knows whose labels to hand it. FCC never reaches into the PC. FCC draws each label and turns it into the printer's own commands; the helper
sends them straight to the printer over USB.

- **One label at a time.** The printer says it has printed a label before the next one is sent, and
  the copy leaves FCC's print queue once it is out of the printer and cut.
- **You can change your mind.** Lower a label's count in 🛒 Queue, or press ❌, while a job prints,
  and the copies the printer hasn't started are left out. **Stop…** on the job stops it once the
  printer has printed the labels it already has.
- **A stopped job ends with a blank piece**, which carries its last label past the cutter. It stays
  in the printer and comes out as the next print's blank start.
- **It never guesses.** A label the printer didn't confirm is one FCC asks you about. If the printer
  stopped with a label inside it, FCC says so: open its cover and take it out.
- **No tape, the cover open, the wrong tape:** it takes no job, and FCC says why.
- **A print you start in Windows goes first,** from P-touch Editor, say: the helper waits until
  Windows has finished with the label printer. Other printers on the PC are left alone.

## When something is wrong

- **It didn't start, or something odd happened:** `helper.log`, in its folder, has everything it did.
  Pasting the line from FCC's Settings again puts everything back in its place.
- **"FCC isn't answering":** open FCC in a browser on that PC. If it opens at another address than
  the one the helper says, set the helper up again from there.
- **"FCC doesn't know this helper":** its printer was set up on another PC, given a new token, or
  taken off FCC's list. The window says which, and what to do.
- **"The label printer is off", but it is on:** check its USB cable, or turn it off and on.
- **Windows won't run it at all:** Smart App Control (Windows Security, App & browser control), where
  it is on, only runs programs Windows knows, and so may a rule on a PC your work looks after. The
  set-up says so and changes nothing. Set the printer up on another PC, or export the labels for
  P-touch Editor.

## Manual set-up

For what the set-up doesn't do: two label printers on one PC, or printing through the printer's
Windows driver. You put the files in place yourself, and the helper then runs as the same icon by the
clock.

1. Copy this folder (`inventory-hub/label_helper` in FCC's code) to the PC, one copy for each label
   printer.
2. In it, copy `fcc-label-helper.example.json` as `fcc-label-helper.json` and fill it in:
   - `fcc_url`: FCC's address, as you open it in your browser.
   - `token`: the label printer's token, from FCC's Settings, **Manual set-up…**.
   - `send`: `commands` (straight to the printer over USB) or `driver` (through its Windows driver).
   - `usb_device`: with two Brother label printers plugged in, which one: any part of its device path
     the other's doesn't share. `-Check` lists the paths.
   - `printer`: the printer's name in Windows' Printers & scanners. `driver` needs it. With
     `commands` leave it out: the helper finds it by the USB port.
   - `ask_every_seconds`: how often it asks FCC for work, 2 to 20.

   The file holds the token, so git never keeps it.
3. Check it, printing nothing:
   `powershell -NoProfile -ExecutionPolicy Bypass -File fcc-label-helper.ps1 -Check`
4. Double-click `FCC label helper.cmd`. Its window has **Start when I log in**, for this copy alone. To
   update a copy like this one, copy the newer files over it.

Through the Windows driver a job goes to Windows whole: FCC can't leave labels out of it once it
prints, a Cancel may come too late, and its labels leave the print queue together. When Windows holds
a job (the printer off or out of tape, another job ahead of it), 🛒 Queue says why, with a Cancel.

Without `-Tray` the helper runs in a console window, as it did before it had an icon: Ctrl+C stops
it. `-Once` prints one job and stops. `-DryRun` takes one job and does everything but print it.

## Made for

A Brother PT-P710BT with 24 mm tape, on Windows 10 or 11. Another Brother P-touch may work: `-Check`
says what it makes of the printer. So far it has run on Windows 11, with Brother's own driver
installed beside it.
