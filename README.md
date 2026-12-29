# Filament Command Center

Filament Command Center (FCC) keeps track of every spool of 3D-printer filament: where it is, what is loaded on each printer, and how much is left on it. It works on top of [Spoolman](https://github.com/Donkie/Spoolman), which stores the spools, and is run mostly with a barcode scanner: scan a spool's label, then the label of the place it goes, and FCC moves it there.

![The dashboard: Printer Status at the top, Live Activity and the Buffer Zone below, the command deck along the bottom](docs/images/readme/dashboard.png)

*The pictures show a demo setup with made-up spools and places, taken 2026-11-11.*

## What it needs

- **Spoolman**, which holds the spools, filaments and brands (FCC runs against 0.27). FCC keeps its own list of places, boxes and printers in `inventory-hub/data/locations.json`.
- **Docker**: FCC is one container (Python and Flask). The live copy runs on a TrueNAS server.
- **A barcode scanner** that types like a keyboard. Every label FCC makes is a QR code.
- Optional: **Prusa printers with PrusaLink**, for each printer's state and the filament each print used, and a **Brother P-touch label printer**. FCC prints its own labels on a PT-P710BT plugged into a Windows PC, and writes CSV files for P-touch Editor for any other.

## Everyday use

### Scan a spool, then where it goes

Scan a spool's label and it joins the **Buffer Zone**. Then scan a place's label (a shelf, a bin): FCC moves every spool in the buffer there and writes it to Spoolman. Scan several spools first to move them together. A dryer box with slots asks which slot for each spool, a printer asks which toolhead, and a toolhead takes only the top spool. **Live Activity** and a toast say what happened, and **UNDO MOVE** puts the last move back, after asking.

Scanned the wrong spool? **CLEAR** empties the buffer after asking. Or press **DROP**, scan the spools to take out, and press **DROP** again.

### Find a spool

**SEARCH** in the title bar, the round 🔍 button at the bottom left, or the **/** key opens the search: spools or filaments, by material, brand or colour, with colour and weight filters. The 🔍 floats over the page, so it can sit on something you need, such as a QR code: drag it anywhere and it stays there in that browser, and a long press puts it back. The 📡 pill moves the same way: it counts the Live Activity lines that came in since you last tapped it, and a tap shows the log over any open window and clears the count.

### Boxes, slots and printers

A dryer box has numbered slots, and each slot has its own label. A slot can feed one of a printer's toolheads: open the box from **LOCATIONS** and set it under **🔗 Slot → Toolhead Feeds**. Scan a spool, then a slot's label: FCC puts the spool in that slot and, when the slot feeds a toolhead, loads it onto that toolhead. When that toolhead already runs a spool from somewhere else, or its printer is printing, FCC asks first: **Load it instead**, **Just store it** or **Cancel**.

![A toolhead's window with its Quick-Swap grid](docs/images/readme/quick-swap.png)

### Quick-Swap and Return

Open a toolhead from **LOCATIONS**: its **⚡ Quick-Swap** grid shows every box slot that feeds it. Tap a slot's spool (or move with the arrow keys and press Enter), then **Yes, swap**: that spool goes onto the toolhead. **↩️ Return to Slot** in a toolhead's window, or the **↩️** on a loaded spool's card in its box's window, puts the spool back in the slot it came from. It asks first, and asks which slot when that isn't clear.

![The slot picker for a dryer box](docs/images/readme/slot-picker.png)

### Weigh

**WEIGH** opens the weigh-out list for the spools in your buffer: type each one's weight and press Enter. It opens on **Net** (the filament alone) the first time, then on the mode you last used until the page reloads; pick **Gross** to type what the scale reads with the spool on it, **Additive** to add or take off grams, or **Set Used**. A spool weighed down to nothing is archived, unless **Auto-Archive 0g** is off. The ⚖️ weight on a spool's card opens the Quick-Weigh for that one spool.

### Labels

🖨️ on a spool or a filament adds its label to the **Queue**, or prints it at once when you set this browser to (⚙️ Settings, **This Browser**). A place's **🖨️ Print labels…** opens a window of every label it can print, to choose which ones and how many. In the queue, **🖨️ Print** sends the ticked labels to a label printer FCC prints on (set one up in ⚙️ Settings, **Label Printers**), and **📄 Export** writes them into CSV files that P-touch Editor's label templates read as their database. **🏷️ Backlog** lists what still needs a label, and scanning a printed label confirms it.

![A spool's window](docs/images/readme/spool-window.png)

### Printers and what each print used

**Printer Status** shows each printer's state and the spool on each toolhead. With **FCC owns completed-print deduct** turned on in the ⚙️ window's settings (a new install starts with it off), FCC reads a finished print's file from PrusaLink and takes the filament each toolhead used off its spool. A cancelled or unclear print opens a 🛑 review, so you decide what to charge. Put another spool on a toolhead in the middle of a print, and FCC asks whether the old one came off there or FCC had the wrong one down, so each spool is charged what it printed.

### Audits and low stock

**AUDIT** checks one place: scan its label, then every spool you find there. **Done** asks before it moves anything: the spools you didn't scan go to Unknown, and the ones you found there that FCC had somewhere else are filed in that place. **⚠️ Low / Out** in the title bar counts the filaments running low or out, and opens the list.

## Help inside the app

Most everyday windows have a **?** button beside their ✕, and a question has one in its top corner: the location list and each place's window, the spool and filament windows, the wizard, weigh-out and the Quick-Weigh, the slot and printer pickers, the load and Quick-Swap questions, the print queue and the label backlog. It opens that window's help: what the window is for, what its buttons and scans do, and its keys. The **?** key does the same for the window on top (outside a text box, where it types a ?), and pressing it again lists every keyboard shortcut and scan command. With no window open, or in one with no help yet (the audit, Low stock, search), **?** lists them all.

![The help for a location's window](docs/images/readme/help.png)

## Running it

- **Dev:** in `inventory-hub/`, `docker compose up -d`, then open http://localhost:8000. It needs `config.json` one folder up (copy `config.json.example`: Spoolman's address and port, and the label CSVs' folder) and `inventory-hub/.env` (copy `.env.example`: `LABEL_OUTPUT_PATH`, the folder the container sees as `/output`, where the label CSVs go).
- **A new install** has no places: add them from **LOCATIONS** with **➕ Add Location**. A printer's toolheads, and its PrusaLink address and API key, go in the title bar's ⚙️ window under **🖨️ Printers & Toolheads**.
- **Label printing:** add your label printer in ⚙️ Settings, **Label Printers**. It shows how to set up the Windows PC the printer is plugged into: one line to paste into PowerShell, or a file to double-click. That puts a small helper there, a label icon by the clock, which prints what you send from any device. [More about the label helper](inventory-hub/label_helper/README.md).
- **Live (TrueNAS):** a release is `dev` merged into `main`. `update.sh` runs on the TrueNAS server: it backs up Spoolman, pulls `main`, runs `setup-and-rebuild/setup_fields.py` (Spoolman's extra fields) and restarts the app. It stops, and sends an email, when the Spoolman backup, the pull or the checkout fails. When the field setup or the restart fails, it carries on, emails what failed and ends "FINISHED WITH ERRORS" instead of "COMPLETE".
- **Tests:** see the Testing section of [CLAUDE.md](CLAUDE.md) and [.claude/rules/testing.md](.claude/rules/testing.md) (pytest and Playwright on the host; `--offline` for a run that writes nothing).

## Where things are

- `inventory-hub/`: the app. The backend is the Python modules at its top level, and the page is in `static/js/modules/` and `templates/`.
- `inventory-hub/data/locations.json`: places, boxes, printers and their toolheads (not in git; a new install starts with none).
- `config.json`: Spoolman's address and FCC's settings (not in git).
- `setup-and-rebuild/`: Spoolman's field setup, migrations and the dev reset.
- [Feature-Buglist.md](Feature-Buglist.md): what is planned and known. Near its top is the **⏸️ PENDING DEREK** section, the hands-on checks only the owner can do; nothing there holds up a release.
- `docs/agent_docs/`: the working groups and the task file behind each change.
- [DESIGN.md](DESIGN.md): the dashboard's look. [CLAUDE.md](CLAUDE.md): the rules every change follows, and where each part's own rules are (`.claude/rules/`).
