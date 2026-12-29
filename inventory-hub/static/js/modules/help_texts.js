// ---------------------------------------------------------------------------
// In-app help (Group 55.3): what each daily dialog is for, in plain words.
//
// One window.registerHelp({...}) per dialog (shortcuts_registry.js draws it in the
// shortcut window, from the ? button in the dialog's header, or for the ? key
// while the dialog is on top):
//   key       the dialog's help key; its ? button says data-fcc-help="<key>".
//   title     the dialog's name, as a person sees it.
//   match     what the dialog is on screen: {modal: 'id'}, {overlay: 'id' or [...]}
//             or {overlayHas: 'selector'} (see shortcuts_registry.js).
//   lines     a few plain sentences: what it is for, what its main buttons do,
//             which scans work while it is open.
//   scopes    the shortcut scopes whose keys are listed under the lines.
//   sections  parts shown only while their `when` selector is on screen.
//
// Rules for the words (CLAUDE.md): plain words for the person using FCC, never
// code, and never a scan code ("CMD:EJECTALL"): name the button, or the QR beside it
// (Derek, 2026-11-11); made-up examples only (SHELF-1, DRYBOX-1, PRINTER-1, HEAD-1, #42), never
// the owner's own ids or names; no "|" (the toolhead-Type canary reads it); and
// only what the code does: each line was checked against it (Group 55), so a
// change to a dialog's buttons, keys or scans changes its lines here too.
// tests/test_help_texts_55.py checks the form.
// ---------------------------------------------------------------------------

(function () {
    const help = window.registerHelp;
    if (typeof help !== 'function') return;

    help({
        key: 'location-list',
        title: 'Location List',
        match: { modal: 'locMgrModal' },
        lines: [
            'Every place FCC knows, from rooms and shelves to dryer boxes, printers and their toolheads, with how many spools each holds.',
            'Manage opens a place\'s own window. On a row, 📱 QR shows its label code, ➕ adds a place inside it, ✏️ edits it, and 🗑️ deletes it after a question that says where its spools go (to Unassigned).',
            'Unassigned, always the first row, holds the spools with no place; Unknown, the last, the ones FCC has lost track of.',
            '➕ Add Location makes a new place, 📌 Pin Printers keeps the printers at the top, and 🧺 Loose spools lists the spools filed on a room or a cart itself.',
            'Click a column heading to sort by it. Sorted by ID the list is a tree, and the - beside a place folds away what is inside it.',
            'Scans work as on the dashboard: a place\'s label puts your buffered spools there (a dryer box with slots asks which slot, a printer which toolhead).',
            'With your buffer empty, a one-spool place\'s label (a toolhead, a single dryer) hands you its spool, and any other place\'s label opens its window.',
            'A yellow ? in the Status column means Spoolman didn\'t answer, so that place\'s spools weren\'t counted just now.',
        ],
    });

    help({
        key: 'location-window',
        title: 'Location window',
        match: { modal: 'manageModal' },
        lines: [
            'One place and its spools: a box with several slots as its numbered slots, any other place as a list.',
            'Scan a spool and it waits under READY TO SLOT (◀ PREV and NEXT ▶ pick another from your buffer). Click an empty slot, or ⬇️ DEPOSIT HERE, to put it here; a slot that feeds a toolhead loads it onto that toolhead too. A full slot asks first.',
            '⬇️ DEPOSIT HERE puts only the spool shown, clicked or its QR scanned. This place\'s own printed label puts your whole buffer here: a toolhead or other one-spool place takes only the top spool, and a box with slots or a printer asks where each spool goes.',
            'On a spool: ✋ PICK puts it in your buffer, ⏏️ EJECT or 🗑️ TRASH takes it out of this place after asking, ✏️ edits it, and 🖨️ adds its label to the print queue. A loaded spool\'s ↩️ RETURN SPOOL puts it back in its slot.',
            'A dryer box has 🔗 Slot → Toolhead Feeds (press Show): choose which toolhead each slot feeds, then 💾 Save Feeds. 🖨️ Print labels… opens this place\'s labels to queue or print, and the small QR beside the title opens bigger, to scan from the screen.',
            'Scans while it is open: the QR on a slot\'s tile does what clicking that slot does, DEPOSIT HERE\'s QR what clicking it does, the QR under a spool\'s 🖨️ LABEL adds its label to the print queue, and this place\'s own label puts your buffer here, as above.',
            'In a box with slots, spools with no slot are under Unslotted Items. EJECT ALL in the ☢️ DANGER ZONE below them (or its QR) asks, then sends each back where it came from, or to Unassigned after one more question. A spool loaded on a toolhead stays.',
            '✅ Done / Sync closes the window, or goes back to the place you came from, and so does the QR beside it, whatever else is running.',
        ],
        sections: [{
            title: '⚡ Quick-Swap (a toolhead or a printer)',
            when: '#manage-quickswap-section',
            lines: [
                'Every dryer box slot feeding this toolhead (a printer shows all its toolheads\'). Tap a slot\'s spool, then Yes, swap: it goes onto the toolhead, and the spool it replaces goes back where it came from (with no record, the printer\'s room or Unassigned).',
                'With a spool in your buffer, an empty slot shows ⬇️ Deposit from buffer: it puts that spool in the slot and onto the toolhead, asking first.',
                '↩️ Return to Slot puts the loaded spool back in a slot, asking first. 🔗 Bind a Slot… links another box slot to this toolhead, and 🛠️ Edit Full Bindings opens the box\'s feeds.',
                'A one-spool dryer marked 🔗 attached goes with its own spool from toolhead to toolhead.',
            ],
            scopes: ['Quick-Swap'],
        }, {
            title: '📦 Archive lost spools (the Unknown list)',
            when: '[data-lost-archive-open]',
            lines: [
                'Unknown lists the spools FCC has lost track of, each marked ❓ Lost with the audit that lost it. Scan one where you find it, then the label of the place it goes.',
                '📦 Archive lost spools… opens a list to tick the ones you have looked for everywhere: after one question they are written off as used up (0 g left) and archived, still at Unknown.',
            ],
        }, {
            title: '🖨️ Labels',
            lines: [
                'A spool\'s 🖨️ here (and the QR under its 🖨️ LABEL) adds its label to the print queue. With Label print buttons set to print at once (⚙️ Settings, under 🖥️ This Browser), it prints the label straight away instead.',
                '🖨️ Print labels… opens this place\'s labels: its own, its slots\', and those of the places attached to it, each drawn as it prints, at its default. Choose what prints, then add them to the print queue, or print them now on this browser\'s label printer.',
                'If the print queue holds this place already, the same button opens it as queued, and each change is made at once.',
                'Each label\'s default is its kind\'s (⚙️ Settings, under 📍 Location label defaults), unless the place has one of its own (Edit Location, under 📍 Label default).',
            ],
        }],
    });

    help({
        key: 'swap-question',
        title: 'Quick-Swap question',
        match: { overlay: ['fcc-quickswap-confirm-overlay'] },
        lines: [
            'Quick-Swap asks before it moves a spool: a slot\'s spool onto the toolhead it feeds (a tile in a toolhead\'s window, or ✓ I loaded it in Printer Status), or a spool from your buffer into a slot (⬇️ Deposit from buffer).',
            'It asks before ↩️ Return to Slot too, which puts the toolhead\'s spool back in a slot and loads nothing.',
            'Yes, swap does what the question says. No, cancel, or Esc, moves nothing.',
            'A spool going onto a toolhead takes the place of the one there, which goes back to the box slot it came from (with no record of one, to the printer\'s room, else Unassigned).',
            'On an idle toolhead the question opens on Yes, swap. While the printer prints, or when FCC couldn\'t check the printer, it says so and opens on No, cancel, so a stray Enter moves nothing.',
            'While the printer prints, it also shows a QR above each button: scan one to answer. Enter presses the button that has the keyboard, and Tab moves between the two.',
            'While it is open, any other scan is ignored, and the question says so: answer it first, then scan again.',
        ],
    });

    help({
        key: 'spool-window',
        title: 'Spool Details',
        match: { modal: 'spoolModal' },
        lines: [
            'One spool: where it is, its filament, temperatures and slicer profile, and how much is used and left.',
            'Click the location badge to open that place. The ✏️ beside it moves the spool to a place you pick from a list, with no scanning.',
            '🧬 Swatch opens its filament, 🐑 Clone starts a new spool copied from this one, and ✏️ Edit opens it for editing.',
            '➕ Queue Label adds its label to the print queue. With Label print buttons set to print at once (⚙️ Settings, under 🖥️ This Browser), it reads 🖨️ Print Label and prints the label straight away.',
            'Spoolman ↗️ opens it in Spoolman. Its slicer profile comes from the filament: (from the filament) opens it there, to change it.',
            '⚙️ holds Delete this spool…, which asks twice before it deletes anything.',
            'Scans still work here: a spool\'s label puts it in your buffer, and a place\'s label puts your buffer there.',
        ],
        // Not the dialog's own title, "Force Location Override": the shortcut list sits in
        // the page, hidden, and tests find that dialog by its exact title.
        scopes: ['Force Location'],
    });

    help({
        key: 'filament-window',
        title: 'Filament Definition (Swatch)',
        match: { modal: 'filamentModal' },
        lines: [
            'One filament, the brand, material and colour its spools share: its temperatures, weights, swatch and label status, and its spools.',
            'Associated Spools lists its spools and where each one is: 🔍 opens one, ✏️ edits it, 📥 puts it in your buffer, 🖨️ queues its label. Show Inactive adds the archived ones.',
            '➕ New Spool starts a spool of this filament, ✏️ Edit Filament changes the filament itself, and ➕ Queue Label adds its swatch label to the print queue.',
            'With Label print buttons set to print at once (⚙️ Settings, under 🖥️ This Browser), that button reads 🖨️ Print Label and prints the swatch label straight away.',
            'The ✏️ beside Swatch Printed or Slicer Profile changes it in place. The ✏️ beside Brand opens Edit Manufacturer, which changes the brand itself, for every filament of it.',
            '⚙️ holds Merge into another filament… (its spools move to the other one) and Delete this filament…, which deletes its spools too. Each asks first.',
            'Scans still work here: a spool\'s label puts it in your buffer, and another filament\'s label shows that filament instead.',
        ],
    });

    help({
        key: 'wizard',
        title: 'Add Inventory Wizard',
        match: { modal: 'wizardModal' },
        lines: [
            "Adds new spools, or edits a spool and its filament. A label scanned while a box has the keyboard isn't typed there: it goes on as a scan, and the box keeps what you had typed.",
            'Step 1 picks the filament: Existing Filament (search yours, or 🔍 Advanced Search), Import Database, or New Manual Form.',
            'Step 2 is the filament\'s details: changing them changes the filament for every spool of it. Step 3 is the spools: how many, Location, weight (⚖️ Weigh from scale…) and price.',
            "A Location that is a dryer box with slots, or a printer, asks which slot or toolhead first. A place's label scanned into Location picks that place.",
            'CREATE INVENTORY (SAVE CHANGES when editing) saves. After a create the window stays open for the next batch, and 🖨️ #42 queues that new spool\'s label. Anything that would lose unsaved changes asks first: Cancel, ✕, Esc, or starting over.',
            'When adding spools, scan a Prusament spool\'s QR into its Spool box under 📷 Per-spool Prusament scan in Step 3: that spool is created with the weights and date it reads.',
            "When editing a spool, scan its QR into 📷 Link this spool to its Prusament QR: Save links the spool, unless another spool has that QR or it's another product. A QR scanned outside that box asks first: link it, start an Add, or keep editing.",
            "Under it, Prusament's values that differ: the filament's colour, temperatures, tags, Purchase Link and Original Color, and this spool's total (keep the grams used or the grams left) and empty weight. Tick them, Put ticked values in the form, then Save.",
        ],
        scopes: ['Wizard'],
    });

    help({
        key: 'weigh-out',
        title: 'Weigh-Out',
        match: { modal: 'weighOutModal' },
        lines: [
            'Weigh the spools in your scan buffer one after another: each has a box for its weight and a preview of what will be saved.',
            "The buttons at the top say how a number is read. Gross: the scale reading with the spool on it; FCC takes off the empty spool's weight, and asks for it when it doesn't know it.",
            "The empty weight you give is kept as that spool's own, so it isn't asked again. For a new spool FCC offers one, about the reading less its filament: it can read a little high.",
            'Net: the filament alone. Additive: grams added to what was used, like +25, or -10 to take some back. Set Used: the used weight itself.',
            'Type the weight and press Enter, or click 💾: the line goes away and the next box is ready. A weighed spool stays in your scan buffer.',
            'Auto-Archive 0g is on each time this opens: a spool weighed down to 0 g is archived and taken off its place. Turn it off to keep such a spool where it is.',
            'Scan a spool\'s label to add it to the list, or to jump to its box, then type its weight. A place\'s label still puts your buffered spools there, weighed or not, and they leave this list.',
        ],
        scopes: ['Weigh-Out'],
    });

    help({
        key: 'quick-weigh',
        title: 'Quick-Weigh',
        // The wizard's "Weigh from scale" is drawn by the same window, without the switch.
        match: { overlayHas: '#fcc-we-auto-archive' },
        lines: [
            'Changes one spool\'s weight. It opens from the ⚖️ weight on a spool\'s card.',
            'Pick a mode: Gross (the scale reading with the spool on it), Net (the filament alone), Additive (grams added to what was used, like +25 or -10) or Set Used (the used weight itself). The preview shows what is left before you save.',
            'Save Update, or Enter, saves it; Cancel, × or Esc closes without saving. Set as default makes the mode you are on the one it opens in next time.',
            'Auto Archive & Eject if Empty (0g) is on each time it opens: a spool saved at 0 g is archived and taken off its place.',
            "In Gross, when the empty spool's weight isn't known, Save asks for it first, and keeps the weight you give as this spool's own. For a new spool it offers one, about the reading less its filament: it can read a little high.",
            'Skip: save as filament left keeps no empty weight: your number is saved as the filament left, as Net does.',
        ],
        scopes: ['Weigh window'],
    });

    // Group 69.1: the Unknown list's 📦 Archive lost spools (inv_lost_archive.js), and its question.
    help({
        key: 'lost-archive',
        title: 'Archive lost spools',
        match: { overlay: ['fcc-lost-archive', 'fcc-lost-archive-confirm'] },
        lines: [
            "Unknown holds the spools FCC has lost track of: an audit puts each spool it expected and didn't find there, with a note saying which audit lost it.",
            'Tick the spools you have looked for everywhere (Select all ticks them all), then press 📦 Archive. FCC asks first, listing every spool you ticked, and the question opens on Cancel.',
            'Each spool is written off as used up: set to 0 g left and archived, still at Unknown with its note. The Activity Log names the grams each one had.',
            "A spool that turned up meanwhile (FCC has it somewhere else now, or it is in your scan buffer) is left as it is, and FCC says so. A spool with no total on record can't be set to 0 g, so it can't be ticked: archive it in its own window.",
            "There is no Undo. If a spool turns up later, weigh it first: it comes back at Unknown, its note kept, and scanning it then a place's label puts it there.",
            'A scan closes this list and goes on as a scan. While the question is up, any other scan is ignored, and the question says so: scan it again once you have answered.',
        ],
        scopes: ['Archive Lost Spools'],
    });

    // Group 63.1: a spool weighed back into stock after it left a toolhead.
    help({
        key: 'refill-place',
        title: 'Where a refilled spool goes',
        match: { overlay: 'fcc-refill-place' },
        lines: [
            "FCC asks this when you weigh a spool back above 0 g, or untick Archived, after it was archived off a toolhead: a spool on the scale is in your hand, so FCC doesn't put it back on the toolhead by itself.",
            'Back on HEAD-1 (or the QR under it) puts it back on the toolhead it came off. It is greyed out, its QR dimmed, when another spool is on HEAD-1 now.',
            "In ROOM-1 for now (or its QR) puts it loose in the room that toolhead stands in. Pick a place… opens Force Location's list of places.",
            "Leave it Unassigned (or its QR), or Esc, moves nothing: scan it to where you put it later. Scanning a place's label while this is open puts the spool there.",
            'A spool that came off a box, cart or shelf goes back there by itself, with no question.',
        ],
    });

    // Group 66.9: the manufacturer editor's 🔗 Merge… (inv_vendor_merge.js).
    help({
        key: 'vendor-merge',
        title: 'Merge manufacturers',
        match: { overlay: ['fcc-vendor-merge', 'fcc-vendor-merge-confirm'] },
        lines: [
            'Two manufacturers that are one maker (say Acme #3 and Acme #12) become one: every filament of the one merged moves to the one kept, its spools with it, and the merged one is deleted.',
            'Possible duplicates come first: the same name (ignoring capitals, spaces and punctuation), then names that look alike. Each shows its filaments and its empty spool weight.',
            'Below them is every manufacturer: type a name or #number in the box to find one, and pick it to merge it with the one open in the editor.',
            'The question says which one is kept (by default the one with more filaments, then the one with an empty weight, then the older; ⇄ keeps the other one instead) and lists every filament that moves, each in its colour, so one that shouldn’t move stands out.',
            "Where the one kept has a field blank (its empty weight, External ID, notes or website), it takes the merged one's; a field it has keeps its own.",
            'When the two names are written differently, the moved filaments’ labels go on the 🏷️ Backlog for a reprint, since the Brand they print changed.',
            "Nothing changes until you press Merge into … in the question, and a merge can't be undone. Cancel or Esc keeps both.",
            'While the question is up, any other scan is ignored, and the question says so: scan it again once you have answered. With no question up, a scan (into the box too) closes this window and goes on as a scan, so you can see what it did.',
        ],
        scopes: ['Merge Manufacturers'],
    });

    help({
        key: 'move-question',
        title: 'Load or store question',
        match: { overlay: ['fcc-active-print-confirm-overlay', 'fcc-active-print-scan-overlay'] },
        lines: [
            'FCC asks before a move would load a toolhead: the slot you chose feeds HEAD-1, and HEAD-1 already runs a spool from somewhere else, or its printer is printing.',
            'Load it instead: the spool goes in the slot and onto HEAD-1, and the spool on HEAD-1 comes off (the question says where it goes).',
            'Just store it: the spool goes in the slot, and HEAD-1 is left as it was. Cancel: nothing moves.',
            'Enter stores it, or cancels when there is no Just store it. Scan the QR under a button to answer with it. Any other scan is ignored, and the question says so: scan it again once you have answered.',
            'If what the slot feeds changes while you decide, FCC asks again and names the new toolhead.',
            'Some actions during a print (a move straight onto or off a printing toolhead, an Undo) ask a shorter question instead: Continue Anyway or Cancel. It opens on Cancel, so a stray Enter moves nothing, and it holds off other scans too until it is answered.',
        ],
        scopes: ['Load / Store Question'],
    });

    help({
        key: 'print-change-question',
        title: 'A spool changed mid-print',
        match: { overlay: 'fcc-print-change-question' },
        lines: [
            'You put a spool on a toolhead while its printer is in the middle of a print, and FCC had another spool down for that print. The move is done: FCC asks what the change means for what the print is charged.',
            '#42 came off here: #42 printed up to this point (it ran out, or you swapped it), and #57 prints from here on. FCC splits HEAD-1\'s grams between the two there.',
            'FCC had it wrong: #57 was on HEAD-1 all along, and you only put FCC\'s record right. #57 gets all of HEAD-1\'s grams (from the last change on, if HEAD-1 had changed before).',
            'Not sure: nothing is recorded, and the print\'s review asks when the print ends. Enter, Esc and closing the page do the same.',
            'A finished print whose every change you answered is charged with no review, unless something doesn\'t fit: the review then says what. A cancelled print always gets its review, filled in from your answers.',
            'While “FCC owns completed-print deduct” is off in Settings, no finished print is charged.',
            'Scan the QR under a button to answer with it. Any other scan is ignored, and the question says so: scan it again once you have answered.',
            'Undo Last Move puts the spools back, and FCC forgets your answer with it.',
        ],
        scopes: ['Mid-Print Change Question'],
    });

    help({
        key: 'slot-picker',
        title: 'Slot picker',
        match: { overlayHas: '[data-fcc-picker-mode="box"], [data-fcc-picker-mode="return"]' },
        lines: [
            'Pick the slot of a box a spool goes in. Each tile shows the spool in that slot (or EMPTY), the toolhead the slot feeds, and what that toolhead runs now.',
            '⭐ marks the slot FCC would choose itself. A greyed-out slot says why it can\'t take the spool.',
            'Picking a slot that feeds a toolhead loads the spool onto it too: FCC asks first when that toolhead runs a spool from elsewhere or its printer is printing. A tile that says the spool is stored there doesn\'t load it.',
            'A slot that holds a spool asks first: Swap sends that spool to your scan buffer and files it back where it sat before; Overwrite leaves it in the box with no slot.',
            'Scan a slot\'s label, or the QR on its tile, to pick it; the 📷 CANCEL QR beside Cancel cancels. Any other scan does nothing and says so: scan it again once the picker has closed.',
            'With several spools in your buffer it opens once for each one (1 of 3, 2 of 3). Esc stops there, and the rest stay in your buffer.',
            'From ↩️ Return it asks which slot the spool goes back to, and nothing is loaded.',
        ],
        scopes: ['Slot Picker'],
    });

    help({
        key: 'printer-picker',
        title: 'Printer picker',
        match: {
            overlayHas: '[data-fcc-picker-mode="printer"]',
            // Its two questions, after a toolhead is picked.
            overlay: ['fcc-head-pick-confirm', 'fcc-record-source'],
        },
        lines: [
            'Pick where on a printer the spool goes: one of its toolheads, or a Printer Pool slot, which holds the spool ready without loading a toolhead.',
            'Each toolhead tile shows its spool (or EMPTY), whether the printer is printing, and the box slots that feed it. ⭐ marks the one FCC suggests.',
            'A toolhead that holds a spool asks first: Load it instead loads the new spool, and the question says where the old one goes.',
            'For a spool that is Unassigned, in Unknown or on another toolhead, FCC asks which slot to record it as coming from: a free slot that feeds that toolhead, or No box. ↩️ Return and ⏏️ Eject use that slot later.',
            'On either question, Cancel, Esc or the QR under Cancel goes back to the picker.',
        ],
        // The picker's own keys, only while the picker is up: over its two questions, Esc
        // and Enter do something else (Esc goes back to the picker).
        sections: [{
            title: 'In the picker',
            when: '[data-fcc-picker-mode="printer"]',
            lines: [
                'Scan a toolhead\'s label, or a tile\'s QR, to pick it; the 📷 CANCEL QR beside Cancel cancels.',
            ],
            scopes: ['Slot Picker'],
        }],
    });

    help({
        key: 'print-queue',
        title: 'Labels to print',
        match: { modal: 'queueModal' },
        lines: [
            'The labels waiting to be printed: spools, filaments and places you queued. FCC keeps the queue, so every browser shows the same one, and it is still there after FCC restarts.',
            'Pick a row to see its labels, exactly as they print: on the right, or under the row on a phone. ‹ and › step through a place\'s labels. A row says when its label won\'t print, prints a character as ?, or has words that only just fit.',
            'Each row has a tick: 🖨️ Print and 📄 Export CSV take the ticked rows, and the rest stay for later. Print sends them to the label printer chosen above (set one up in ⚙️ Settings, under 🏷️ Label Printers). Layout is how spool and filament labels look.',
            '− and + set how many copies of a label print, up to 10, and ❌ takes a label off after asking. A place\'s ✏️ Choose labels… opens its own window, to choose which of its labels print and how many.',
            'Each copy leaves the queue as its printer prints it (through Windows, once the whole job has). A row that printed stays, ✓ printed, with ↻ Print again, until the window closes. A label in a print job has no tick: Print leaves it out.',
            'A 🖨️ on a spool or filament adds its label here, or prints it at once when the setting above says so (This Browser\'s Label print buttons, in ⚙️ Settings too): it joins this queue first, and stays when it doesn\'t print.',
            '📄 Export CSV writes the ticked labels into the CSV files P-touch Editor prints from (one each for spools, swatches and places), and takes them off the queue. Overwrite on: each file holds only this batch. Off: the batch is added after what it holds.',
            '🗑️ Clear takes every label off after asking (a copy being printed still finishes). 🧵 Multi-spool… offers every spool of each filament you have more than one of. A spool or filament queued here is also in the 🏷️ Label Backlog until its new label is scanned.',
        ],
        sections: [{
            title: '🔢 Copies',
            when: '#queue-list-items .fcc-queue-copies',
            lines: [
                'A card\'s 🖨️ pressed again for a label in this queue adds a copy of it (a double click counts once).',
                'While a print job prints a label, − leaves out a copy its printer hasn\'t started, and + adds one for the next print: a copy left out stays out of that job.',
                'The copies its printer has already always finish (the one printing and the one sent after it), and a job printing through Windows prints all its copies.',
                '❌ on a label a print job is printing takes off its copies not started yet, and the copies its printer has already still finish (through Windows, every copy prints).',
                'A label a print job holds says how it goes: 🖨️ printing: 1 of 3, ⏳ waiting for its printer, or ❓ may have printed (answer it at the top).',
            ],
        }, {
            title: '📍 A place\'s labels',
            when: '#queue-list-items [data-pq-choose]',
            lines: [
                'A place you queued can print several labels: its own, its slots\', and those of the places attached to it. The line under its name says what prints, and the preview steps through them.',
                '✏️ Choose labels… opens the place\'s window: each change there is made at once, and Done closes it.',
                'Each label starts at its default: its kind\'s (⚙️ Settings, under 📍 Location label defaults), unless the place has one of its own (Edit Location, under 📍 Label default).',
                'The labels follow the locations file: a place added inside it later joins them.',
                'A print job stopped inside a place\'s labels keeps the whole place in the queue as it was, the labels that came out included. Labels that finished before it leave the queue.',
                'A place stopped part-way reads ✓ 2 of 4 printed, and its preview says which didn\'t print. ↻ Print again puts it back with the counts it was printed with, those labels too.',
            ],
        }, {
            title: '🖨️ Print jobs',
            when: '#queue-label-jobs',
            lines: [
                'Each print job says where it is: waiting for its printer, printing (1 printed, printing the 2nd), printed, or didn\'t print and why (out of tape, say). Send the job again sends a failed one again.',
                'Cancel stops a job its printer hasn\'t taken yet, or one Windows is holding (the printer off, say). Stop… on a job being printed asks first: Stop: keep them in the print queue, Stop: take them off the print queue, or Don\'t stop.',
                'A job printed label by label shows the label a stop starts at (A stop starts here): its printer finishes the labels it has already, the one printing and the one sent after it.',
                'Cancel… on a job printing through Windows asks first: Windows may print its labels all the same, and FCC then asks you whether it printed.',
                'A job whose helper can\'t stop it part-way says so, with no Cancel: update the label helper on the PC the printer is plugged into.',
                'When FCC can\'t tell whether a job printed (its printer\'s helper took it and never said), say so: It printed, Send the job again, or It didn\'t print.',
                'For a job printed label by label, It printed takes off every label FCC couldn\'t confirm (usually the one printing and the one sent after it), and the ones never sent stay.',
            ],
        }, {
            title: '📄 When an export goes wrong',
            when: '#btn-queue-send',
            lines: [
                'When P-touch Editor (or another program) has a file open, or a file can\'t be written, no label of that kind is written: FCC puts back any file of that kind the export had written, and the labels stay in the queue. Close it there, then export again.',
                'When FCC is slow to answer, it may still be writing: each label it writes leaves the queue by itself, and exporting again writes only the labels still in the queue, so no label is added to a file twice.',
                'A label whose spool or filament is no longer in Spoolman leaves the queue, and the message names it. When FCC can\'t read one from Spoolman, no label of that kind is written and they all stay: export again in a moment.',
            ],
        }],
        scopes: ['Print Queue'],
    });

    // Group 70c: 📍 Location label defaults, opened over Edit Location (inv_label_sets.js).
    help({
        key: 'label-set-kinds',
        title: 'Location label defaults',
        match: { overlay: 'fcc-label-set-kinds' },
        lines: [
            'Each kind of place you have, under the kind most of them sit in, with how many there are and a few of their IDs.',
            'Its dropdown says whether that kind\'s labels print by default when you open 🖨️ Print labels… for a place: Print by default (×1) or Leave out by default (×0). Slots are the numbered slots of a box.',
            'This is the place for a pattern most of your places share. A pick applies at once, for every place of that kind, and says so under its line.',
            'For a one-off, give that place a default of its own in Edit Location, under 📍 Label default: it overrides its kind\'s, for that place only.',
            '🖨️ Print labels… can still change any count before you print. The same list is in ⚙️ Settings, under 📍 Location label defaults.',
        ],
        scopes: ['Location Label Defaults'],
    });

    // Group 70d.2: a place's window, 📍 <ID>'s labels (inv_place_labels.js).
    help({
        key: 'place-labels',
        title: "A place's labels",
        match: { overlay: 'fcc-place-labels' },
        lines: [
            "Every label a place can print, drawn as it prints, with − ×N + under it: its own, its slots', and those of the places attached to it, side by side under each place's line. A note says when one prints a character as ?, or its words only just fit.",
            "It opens on what prints. Show the other N or Show all N opens a line, Hide the rest folds it again, and Show every label opens them all. ＋ Add it prints a label that is left out. A label you set to ×0 stays there, dimmed, until its line is folded.",
            "Only its own label prints just the place's own label, Leave these out puts a line's labels at ×0, and Back to the defaults puts every label back at its default.",
            "A label another place in the print queue prints too says so (also ×1 with BOX-1's labels), so you can leave one of the two out.",
            "Its spools lists the spools filed there, each spool's own label at ×0 until you add it; one the print queue holds already says so, and at ×0 stays there as it is. What it is part of, at the end, lists the places above it.",
            "A place in the print queue shows what the queue prints for it: changes affect it immediately, Done closes the window, and 🛒 Open the queue goes to print it. For any other place, nothing is queued until 🖨️ Add to the queue or 🖨️ Print now.",
            'A scan closes it, and the scan goes on as usual.',
        ],
        scopes: ['Labels of a Place'],
    });

    // Group 70b.7: the question Cancel asks on a print job being printed (inv_label_print.js).
    help({
        key: 'label-stop',
        title: 'Stop a print job',
        match: { overlay: 'fcc-label-stop-question' },
        lines: [
            'Cancel on a print job being printed asks first, and names the labels its printer has already: they print either way (the one printing and the one sent after it).',
            'Stop: keep them in the print queue stops the job once those are printed. The labels it doesn\'t print stay in the print queue for the next print.',
            'Stop: take them off the print queue stops it the same way, and takes the labels it doesn\'t print off the print queue (copies queued by mistake, say).',
            'Don\'t stop (or Esc) lets the job print on.',
            'A job printing through Windows asks too: Cancel it in Windows\' print queue cancels it there, but Windows has probably sent its labels to the printer already, so they may all print. FCC then asks you whether it printed.',
            'Don\'t cancel (or Esc) lets that job print on.',
            'When the job has nothing left to stop (it is printing its last labels, say), the question says so, with its stops turned off: Close (or Esc) closes it.',
        ],
        scopes: ['Stop a Print Job'],
    });

    help({
        key: 'label-backlog',
        title: 'Label Backlog',
        match: { modal: 'backlogModal' },
        lines: [
            'The spools and filaments that still need a printed label.',
            'Tick rows (or Select All), then 🖨️ Queue Selected adds their labels to the Print Queue. They stay here until each new label is scanned or marked printed.',
            '✔️ Mark Printed takes a row off by hand. Click a row\'s colour, number or name to open it.',
            'Scan a new label to confirm it: its row leaves the list within a few seconds. A spool\'s label also puts that spool in your scan buffer, so a place\'s label scanned next files them all there.',
            'Keep this window open while you label a batch, and scan each label as it goes on.',
            'Outside an audit, a label scanned anywhere confirms it, and the Activity Log says what a new label reads. If you scanned an old label by mistake, the 🏷️ Flag … again button on its line (it names the spool or filament) puts it back on this list.',
        ],
    });
})();
