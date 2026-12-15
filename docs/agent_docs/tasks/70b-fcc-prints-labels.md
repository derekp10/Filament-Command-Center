# Group 70b: 🖨️ FCC Prints Labels

**Branch name (when started):** `feature/group-70b-fcc-prints-labels`
**Estimated effort:** LARGE (~18–30 h, 3–5 sessions), after the test strip (70b.1, ~15 min with Derek at the printer). Per member: 70b.2 ~5–8 h · 70b.3 ~4–6 h · 70b.4 ~5–8 h · 70b.5 ~3–5 h · 70b.6 ~1–2 h. One review round and the full run come on top.
**Risk:** **MEDIUM.** New code on three sides: a label drawer in FCC, a print-job queue in FCC, and a helper on the PC the printer is plugged into. No Spoolman write changes unless D3 says a print marks a label printed (then the write-surface table and `tests/test_spoolman_write_sites.py` change too). The hazards:
- a label printed wrong costs tape, and a label stuck on a spool with the wrong QR sends scans to the wrong spool: pin every label's dots in tests;
- a helper on Derek's PC: nothing is installed, and it starts nothing at log-in, without his OK;
- a job printed twice, or lost between FCC and the helper;
- 📄 Send to P-Touch and the label CSVs must keep working exactly as now until the new way has proven itself.

> **Status: TODO, filed 2026-12-14** from Group 70.5. Derek, 2026-12-13: *"This have been a pretty big feature for me, so I'd be willing to roll it into the current group list we are actively working 70b or something."*
> **Place in the recommended order:** next after 70 (before 71).
> **Starts:** 70b.1, the test strip, ✅ done 2026-12-14 (two strips, printed and read by Derek). Everything else waits for its answers, which settle the label sizes. Group 70 merges without it.

## Derek's answers (Group 70.5, 2026-12-13)

- **What went wrong in February** (D1): Chrome's printing. *"the printing being off was mostly the chrome print issue you mentioned I believe. The ptouch labels printed today using the ptouch software are fine"*. What he wants gone is the chore: *"I would like to just click print and not have to export the csv, open the ptouch software using the template file for the label type, (filament, location, slot, spool, etc) make sure that the database file (the csv) is still linked correctly, and the fields are still mapped correctly, (sure that a field unmapping caused the laps in correct hex values on some spools/filaments a month or two ago.) … because the steps to get there are long, one off updates are a pain and waste of time … Which then creates the issue of then needing to update a lot of spools at once instead of a quick print to update an item directly in hand."* His templates *"look fine, but probably could use some refinement in design."*
- **Which way** (D2): **(a) FCC draws each label itself.** *"A, device support (phone, PC, what ever the ptouch connects to) is also a nice thing in case I start using a tablet or phone, and want to move the printer off my pc and somewhere else. It also makes it easier for other users to use with out needing another PC in the mix. A few of the example labels you generated looked interesting and I wouldn't mind investing some of those layouts later. I agree a test in the first place is best."*
- **No barcode scanner** at home: he reads QR codes with his phone's camera.

## What is known (research, 2026-12-13/14)

The research's files are git-ignored (they hold copies of Brother's manuals and Derek's template summaries): `.captures/g70-label-print-research-2026-12-14/` (README.md first, then RESULT.json's `check.corrections` before its `synth`). February's attempt and where its code lives: `.captures/g70-label-archaeology-2026-12-13/`.

- **The printer** (PT-P710BT): 180 dpi; its head prints 128 dots across the tape, an **18.06 mm band from 2.96 to 21.03 mm across 24 mm tape**. Nothing outside the band ever prints (February's CSS label was 24 mm tall, which is why it was cut or shrunk). Each job starts with about 25 mm of blank tape, so a batch should go as one job. It reaches a computer only by USB (this PC: port USB002); its Bluetooth is Classic (SPP), which Web Bluetooth can't reach.
- **Brother's driver keeps a per-job length through plain GDI** (checked on this PC, read-only, 2026-12-14): a PrintTicket delta → `MergeAndValidatePrintTicket` → `ConvertPrintTicketToDevMode` → `CreateDC` with that DEVMODE → `StretchDIBits` of a 1-bit picture. 56 mm gives 370 × 128 dots, 200 mm 1390 × 128, 250 mm 1745 × 128; the print starts 14 dots along (the 2 mm feed) and 21 dots across. **Never System.Drawing.Printing:** `PageSettings.SetHdevmode` puts the length back to the saved 55.9 mm. The queue's saved settings are never committed.
- **The portable way, later:** the same picture in the printer's own raster commands (ESC i a, then G/Z rows, PackBits), written to its usbprint.sys device. That also works from a Pi or the NAS by USB, or a phone over Bluetooth SPP, and gives printer status ("out of tape"). Never send a RAW job through the Windows queue with bidi on: spooler crashes are reported.
- **b-PAC** (Brother's kit for printing P-touch templates) is the second choice: an admin install after registering, and P-touch Editor 6 templates aren't on Brother's supported list.
- **Today's templates** are in `D:\My Documents\Documents\3D Printing\Brother Labels\` (Spoolman Spool / Filament / Location / Location-Slots, each with a DEV copy). The research's `brother-engine/scripts/lbx_summary_out.txt` lists each one's objects, positions and sizes, so FCC can start from the same look. Their QR is level H at 5-dot squares (location: 4-dot); their text shrinks to fit, down to 3.4 pt.
- **FCC's image has no Pillow and no fonts** (Python 3.9 slim). Pillow 11.3.0 is the last for Python 3.9. A small QR encoder (versions 1 and 2) is in the research's `render-and-layout/scripts/render_samples.py`.
- **Sample layouts** A, B and C (spool labels #57 and #108, 1:1 and ×4) are in `render-and-layout/renders/`. Derek may want some of them later.

## Decisions

### For Derek (ask cold, one at a time, with pictures)

- **D1. What FCC needs in prod's image to draw labels.** Options: (a) Pillow 11.3.0 plus one free font (Liberation Sans Narrow, Arial Narrow's free twin) in the image; (b) FCC's own small 1-bit drawer and QR encoder, with a bitmap font kept in the repo. Recommendation (a): proven, pins the pixels in tests; it grows the image by a few MB.
- **D2. The first look.** (a) today's templates' look (the same rows and QR size), redrawn by FCC; (b) one of the sample layouts A, B or C. Recommendation (a), then layouts as a later step: one change at a time.
- **D3. Does a print mark the label printed?** Today only the Backlog's scan of the new label, or ✔️ Mark Printed, confirms one. Recommendation: no change: a printed label isn't on the spool yet.
- **D4. Who may take print jobs.** FCC has no login today; any device on the network could ask for jobs. Options: (a) a token in FCC's settings the helper sends; (b) nothing, as the rest of FCC. Recommendation (a).

### Claude's calls (for veto)

- The helper lives outside `inventory-hub/` (e.g. `tools/label-printer/`, with its own README), so it never reaches the Docker image, and its local settings (FCC's address, the token, the printer's name) stay out of git.
- The helper asks FCC for jobs (outbound from the PC): no browser reaches the printer, so Chrome's Local Network Access rules never apply, and the same FCC serves a phone later.
- One job per batch of one label length, sent as one Windows print job (one lead-in).
- The label's picture is drawn once, in FCC; the helper never resizes it.

## Members

- **70b.1 — the test strip (✅ done 2026-12-14).** Ready in `.captures/g70-label-print-research-2026-12-14/test-strip/` (README.md says what to bring, how to print and what to measure). It settles: the band's place and size, whether the driver keeps the length (note the printer's Length Adjustment first), the smallest QR square his phone reads every time (spool code at 5/4/3 dots, location code at 5/4), the readable text sizes, and dot gain. Its script checks without printing unless run with `-Print`. Checked 2026-12-14, nothing printed: the check reads "Ready" (the driver's page 1745 × 128 dots at 180 dpi for the 250 mm strip, the queue empty, the saved settings unchanged), and all five QR codes read to the spec with `qr_check.py`, a reader written from the spec and proven first on the seven command-deck codes the page's own QR library drew (`qr_check_screens.py`). So a code that never reads off the tape is its size or the print, not the code. That reader can be 70b.2's test-side QR check. **Printed 2026-12-14** (17:45, standard 180 × 180) and measured by Derek, his photos beside the strip (`photos/`): the length came out about 243 mm against 246.0 drawn (about 1 % short, read by eye; today's labels come from the same printer, so there is nothing to correct); all 128 dots print (both edge lines, and the 0 and 127 ticks); his phone read all five codes, the 3-dot spool code (8.9 mm) too; his cheaper scanner typed garbled text after the colons (its typing, not its reading: filed at the top of the buglist); DejaVu Sans Condensed Bold reads at arm's length from 13 px, Liberation Sans Narrow Bold from 17 px, the regular Narrow at no size; the checkerboards print even. Today's labels' text looks smoother: they print at high resolution (180 × 360, this PC's saved setting; Arial Bold at 4.3–6.7 pt on the spool labels, Helsinki on the location labels). So a **second strip** (`render_hires_strip.py`, printed the same day at 18:28 with `print_test_strip.ps1 -Strip hires_strip`, which asks for 180 × 360 and quality High) shows the same text at standard and at high resolution side by side, both drawn by Windows as P-touch Editor draws text (`gdi_text.py`: GDI, no anti-aliasing, a transform that doubles x; drawing at 360 × 360 and averaging pairs of rows lost thin strokes, an 11 px "e" became a "c"), in DejaVu Sans Condensed Bold, Liberation Sans Narrow Bold and Arial Bold (a reference only: FCC can't ship it), with one QR code. **Read by Derek the same day:** high reads better; 13 px is about the smallest he reads comfortably, DejaVu Sans Condensed Bold easier than Liberation Sans Narrow Bold and the closest to Arial; Arial Bold in high looks like today's labels (so drawing as Windows draws reproduces P-touch's look); his phone read the high strip's QR code (his better scanner is on another PC). **What it settles:** FCC draws labels at high resolution, 360 dots an inch along the tape and 180 across (each QR square still a whole number of 180-dpi dots, each column sent twice), its text in DejaVu Sans Condensed Bold at 13 px (about 5 pt) or more, drawn the way Windows draws it (D1); all 128 dots of the band are usable; a QR code reads down to 3 dots a square on his phone (D2 picks the sizes, with margin for wear); nothing corrects the length. The print path must ask for quality High at 180 × 360 (the strip's script does), and 70b.5 must check the printer's own commands do high resolution on this model (documented, not yet confirmed).
- **70b.2 — FCC draws labels.** A new flat module (e.g. `label_render.py`): spool, filament (swatch), location and slot labels as 1-bit pictures exactly 128 dots tall, at the lengths the templates use (spool and filament 48.5 mm, location and slot 60.4 mm, unless 70b.1 says otherwise), from the same fields the label CSVs carry (`labels_csv.py`'s helpers: one source for what a label says). A preview route returns the picture (PNG). Tests pin each kind's dots against golden images, and decode its QR.
- **70b.3 — print jobs in FCC.** The print queue's 🖨️ Print makes a job from the queued labels of one kind (a preview first); a store in the data folder (`FCC_DATA_DIR`); routes for the helper (the next job, printed, failed with words); an Activity Log line per job; a job a helper took and never finished comes back after a while, never printed twice by itself. What leaves the queue: only what the helper reports printed (70.1's rule).
- **70b.4 — the helper on the PC.** Windows first, through Brother's driver by plain GDI (the test strip's way). It asks FCC for jobs every few seconds, prints, reports. Started at log-in from the Startup folder, only with Derek's OK. No admin, nothing installed.
- **70b.5 — the printer's own commands (part of this group: Derek, 2026-12-14, "I want 5 to be part of this group").** The same pictures as raster commands over USB: status ("out of tape", "cover open"), and the road to a Pi, the NAS or a phone. Something still sits between FCC and the printer (FCC runs on the NAS, the printer is on the PC's USB), but with its own commands that go-between needs neither Windows nor Brother's driver.
- **70b.6 — a card's 🖨️ LABEL prints at once** (instead of only queueing), once 70b.3 has proven itself.

## Done when

- The test strip's answers are written down here.
- A queued spool label prints from FCC with one press, its QR read by Derek's phone, and looks right next to today's P-touch label.
- The same label prints through the printer's own commands too (70b.5), and the printer's status ("out of tape", "cover open") reaches FCC.
- 📄 Send to P-Touch and the CSVs still work exactly as before.
- CLAUDE.md's module map, routes, conventions and the help say what the code does.

## Risks

- **Pixels.** Pillow versions draw letters slightly differently: pin the pictures in tests, and draw them in FCC's own image.
- **A held job printing later by surprise** (a printer switched off): the helper checks the queue before sending, and FCC's job store says what was sent.
- **The printer switching itself off** after an hour on USB power, and what a request does to it: unknown; the helper must not assume it is awake.
- **Two lengths in one job:** unknown whether one Windows job can carry spool and location labels; send one job per length.
