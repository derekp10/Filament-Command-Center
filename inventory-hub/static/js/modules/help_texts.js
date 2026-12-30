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
                'With a spool in your buffer, an empty slot shows ⬇️ Deposit from buffer: asking first, it puts that spool in the slot and onto the toolhead it feeds. In a one-spool dryer or a Printer Pool slot the spool is only stored.',
                '↩️ Return to Slot puts the loaded spool back in a slot, asking first. 🔗 Bind a Slot… links another box slot to this toolhead, and 🛠️ Edit Full Bindings opens the box\'s feeds.',
                'A one-spool dryer marked 🔗 attached goes with its own spool from toolhead to toolhead.',
            ],
            scopes: ['Quick-Swap'],
        }, {
            title: '📦 Archive lost spools (the Unknown list)',
            when: '[data-lost-archive-open]',
            lines: [
                'Unknown lists the spools FCC has lost track of. One an audit lost says ❓ Lost and the place it was lost from. Scan one where you find it, then the label of the place it goes.',
                '📦 Archive lost spools… opens a list to tick the ones you have looked for everywhere: after one question they are written off as used up (0 g left) and archived, still at Unknown.',
            ],
        }, {
            title: '🔀 Move all → (a bulk move)',
            when: '[data-bulk-entry]',
            lines: [
                '🔀 Move all → starts a bulk move of the spools here: the Bulk Move panel opens and asks for the label of the place they go to. Nothing moves until you press 🔀 Commit Move there.',
                'Opened while a bulk move is armed, this window shows 🔀 Show bulk move instead: it brings that move\'s panel back, and changes nothing. 🔀 Move all → with one armed already asks before it replaces it.',
                "Several spools moved into a box with slots go in with no slot, those from another box's slots too: scan each one afterwards, then its slot's label, to set it.",
            ],
        }, {
            title: '🖨️ Labels',
            lines: [
                'A spool\'s 🖨️ here (and the QR under its 🖨️ LABEL) adds its label to the print queue. With Label print buttons set to print at once (⚙️ Settings, under 🖥️ This Browser), it prints the label straight away instead.',
                '🖨️ Print labels… opens this place\'s labels: its own, its slots\', and those of the places attached to it, each drawn as it prints, at its default. Choose what prints, then add them to the print queue, or print them now on this browser\'s label printer.',
                'If the print queue holds this place already, the same button opens it as queued, and each change is made at once.',
                "Each label's default is its kind's (⚙️ Settings, under 📍 Location label defaults), unless the place has one of its own (Edit Location, under 📍 Label default). The labels of the places it is part of always start at ×0.",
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
    });

    help({
        key: 'filament-window',
        title: 'Filament Definition (Swatch)',
        match: { modal: 'filamentModal' },
        lines: [
            'One filament, the brand, material and color its spools share: its temperatures, weights, swatch and label status, and its spools.',
            'Associated Spools lists its spools and where each one is: 🔍 opens one, ✏️ edits it, 📥 puts it in your buffer, 🖨️ queues its label. Show Inactive adds the archived ones.',
            '➕ New Spool starts a spool of this filament, ✏️ Edit Filament changes the filament itself, and ➕ Queue Label adds its swatch label to the print queue.',
            "With Label print buttons set to print at once (⚙️ Settings, under 🖥️ This Browser), that button reads 🖨️ Print Label and prints the swatch label straight away; a spool's 🖨️ in the list prints its label straight away too.",
            'The ✏️ beside Swatch Printed or Slicer Profile changes it in place. The ✏️ beside Brand opens Edit Manufacturer, which changes the brand itself, for every filament of it.',
            '⚙️ holds Merge into another filament… (its spools move to the other one) and Delete this filament…, which deletes its spools too. Each asks first.',
            'Scans still work here: a spool\'s label puts it in your buffer, and another filament\'s label shows that filament instead.',
            "➕ Queue All Active Spools queues a label for every spool listed. ⚖️ Backfill Empty Weights, there when some spools have none of their own, gives those (archived ones too) this filament's empty spool weight, or its brand's, at once and without asking.",
        ],
    });

    help({
        key: 'wizard',
        title: 'Add Inventory Wizard',
        match: { modal: 'wizardModal' },
        lines: [
            "Adds new spools, or edits a spool and its filament. A label scanned while a box has the keyboard isn't typed there: it goes on as a scan, and the box keeps what you had typed.",
            'Step 1 picks the filament: Existing Filament (search yours, or 🔍 Advanced Search), New Manual Form, or Import Database. An import writes over Step 2; for a filament you have, it picks that one and saves its blank details and its Original Color at once.',
            'Step 2 is the filament\'s details: changing them changes the filament for every spool of it. Step 3 is the spools: how many, Location, weight (⚖️ Weigh from scale…) and price.',
            "A Location that is a dryer box with slots, or a printer, asks which slot or toolhead first. A place's label scanned into Location picks that place.",
            "CREATE INVENTORY (SAVE CHANGES when editing) saves. After a create the window stays open for the next batch, and 🖨️ #42 queues that new spool's label. With unsaved changes, Cancel, ✕, Esc, a click outside or starting over asks first.",
            'When adding spools, scan a Prusament spool\'s QR into its Spool box under 📷 Per-spool Prusament scan in Step 3: that spool is created with the weights and date it reads.',
            "When editing a spool, scan its QR into 📷 Link this spool to its Prusament QR: Save links the spool, unless another spool has that QR or it's another product. A QR scanned outside that box asks first: link it, start an Add, or keep editing.",
            "Under it, Prusament's values that differ: the filament's color, temperatures, tags, Purchase Link and Original Color, and this spool's total (keep the grams used or the grams left) and empty weight. Tick them, Put ticked values in the form, then Save.",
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
            'Close, ✕, Esc or a click outside closes it without asking, and a weight typed but not saved is gone. An archived spool weighed above 0 g is back in stock, where it was archived from (after a toolhead, FCC asks where).',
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
            'An archived spool weighed above 0 g is back in stock, at the box, cart or shelf it was archived from. One that came off a toolhead stays Unassigned, and FCC asks where it goes.',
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
            'Back on HEAD-1 (or the QR under it) puts it back on the toolhead it came off. It is grayed out, its QR dimmed, when another spool is on HEAD-1 now.',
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
            'The question says which one is kept (by default the one with more filaments, then the one with an empty weight, then the older; ⇄ keeps the other one instead) and lists every filament that moves, each in its color, so one that shouldn’t move stands out.',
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
            "A finished print whose every change you answered is charged with no review, unless something doesn't fit: the review then says what. A cancelled print gets its review, filled in from your answers; if FCC can't measure it, the Activity Log says so.",
            'While “Take finished prints off their spools” is off in ⚙️ Settings, no finished print is charged.',
            'Scan the QR under a button to answer with it. Any other scan is ignored, and the question says so: scan it again once you have answered.',
            'Undo Last Move puts the spools back, and FCC forgets your answer with it.',
        ],
        scopes: ['Mid-Print Change Question'],
    });

    help({
        key: 'print-review',
        title: 'Print Reviews',
        match: { overlay: 'fcc-cancel-review-overlay' },
        lines: [
            "Prints FCC didn't charge by itself, or not all of: one that was cancelled, one it couldn't tell had finished, one whose spool changed or was weighed during it, or grams no spool could take. The words at the top of a card say which, and what to do.",
            "Each spool has a box with the grams FCC worked out, and beside it what the spool has left after them. Put them right if you know better, then press the card's green button: nothing is charged before that.",
            'A line that names no spool has a list to pick one from: the spools that toolhead had, the ones in your scan buffer, or Another spool by #ID…, whose box takes a number like #42 or a scanned label.',
            "⚠️ under a spool: it was weighed, or its weight changed, since it printed. When FCC is sure the scale had counted these grams, they are left out of its box. When it can't tell, the box has them: check them.",
            "On a card FCC lost sight of, Charge the whole print, or How far it got with Work it out, works the grams out again. They still wait for the green button.",
            "A toolhead FCC couldn't split lists each of its spools with an empty box. If what you type there doesn't add up, the green button turns orange and says how many grams it would leave out or add: press it again. Any other box is charged as typed, at one press.",
            "🗑️ Discard, then ⚠️ Confirm discard, drops a card and charges nothing more: for spools you have weighed since. A card with no green button is a print FCC couldn't measure: weigh its spools, then discard it.",
            '×, Close and Esc keep every card, but not grams typed or spools picked since. The 🛑 count on Live Activity, or by a printer in Printer Status, opens them again. A scanned spool joins your buffer and every list; with the keyboard on a list, it is picked there.',
        ],
    });

    help({
        key: 'slot-picker',
        title: 'Slot picker',
        match: { overlayHas: '[data-fcc-picker-mode="box"], [data-fcc-picker-mode="return"]' },
        lines: [
            'Pick the slot of a box a spool goes in. Each tile shows the spool in that slot (or EMPTY), the toolhead the slot feeds, and what that toolhead runs now.',
            '⭐ marks the slot FCC would choose itself. A grayed-out slot says why it can\'t take the spool.',
            'Picking a slot that feeds a toolhead loads the spool onto it too: FCC asks first when that toolhead runs a spool from elsewhere or its printer is printing. A tile that says the spool is stored there doesn\'t load it.',
            'A slot that holds a spool asks first: Swap sends that spool to your scan buffer and files it back where it sat before (Unassigned when FCC has no record of that); Overwrite leaves it in the box with no slot.',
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
            "📄 Export CSV writes the ticked labels into P-touch Editor's CSV files (one each for spools, swatches, places and a box's slots), and takes them off the queue. Overwrite on: each file holds only this batch. Off: the batch is added after what it holds.",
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
                "Each label starts at its default: its kind's (⚙️ Settings, under 📍 Location label defaults), unless the place has one of its own (Edit Location, under 📍 Label default). The labels of the places it is part of start at ×0.",
                'The labels follow the locations file: a place added inside it later joins them.',
                "A print job stopped inside a place's labels with Stop: keep them… keeps the whole place in the queue as it was, the labels that came out included. Labels that finished before it leave the queue.",
                "Stopped with Stop: take them off…, the place leaves the queue and its row reads ✓ 2 of 4 printed: its preview says which didn't print, and ↻ Print again puts it back with the counts it was printed with, those labels too.",
            ],
        }, {
            title: '🖨️ Print jobs',
            when: '#queue-label-jobs',
            lines: [
                "Each print job says where it is: waiting for its printer, printing (the 2nd of 3), printed, or didn't print and why (out of tape, say). Send the job again sends a failed one again.",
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
            'This is the place for a pattern most of your places share. A pick applies at once, for every place of that kind, and says so under its line. A place already in the print queue follows it too, but for the counts you changed there.',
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
            "Its spools: the spools filed there, each at ×0 until you add it. One the print queue holds says so, and at ×0 stays there; in a queued place's window it shows the queue's count, and ×0 takes it off the queue. What it is part of lists the places above it.",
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
            'Stop… on a print job being printed asks first, and names the labels its printer has already: they print either way (the one printing and the one sent after it).',
            "Stop: keep them in the print queue stops the job once those are printed. The labels it doesn't print stay in the print queue, unticked until you open that window again.",
            'Stop: take them off the print queue stops it the same way, and takes the labels it doesn\'t print off the print queue (copies queued by mistake, say).',
            'Don\'t stop (or Esc) lets the job print on.',
            'A job printing through Windows asks too: Cancel it in Windows\' print queue cancels it there, but Windows has probably sent its labels to the printer already, so they may all print. FCC then asks you whether it printed.',
            'Don\'t cancel (or Esc) lets that job print on.',
            'When the job has nothing left to stop (it is printing its last labels, say), the question says so, with its stops turned off: Close (or Esc) closes it.',
            "A scan closes the question as Don't stop does: the job prints on, and the scan goes on as usual.",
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
            '✔️ Mark Printed takes a row off by hand. Click a row\'s color, number or name to open it.',
            'Scan a new label to confirm it: its row leaves the list within a few seconds. A spool\'s label also puts that spool in your scan buffer, so a place\'s label scanned next files them all there.',
            'Keep this window open while you label a batch, and scan each label as it goes on.',
            'Outside an audit, a label scanned anywhere confirms it, and the Activity Log says what a new label reads. If you scanned an old label by mistake, the 🏷️ Flag … again button on its line (it names the spool or filament) puts it back on this list.',
        ],
    });

    // ------------------------------------------------------------------ Group 73: every other dialog.

    help({
        key: 'location-editor',
        title: 'Add / Edit Location',
        match: { modal: 'locModal' },
        lines: [
            'One place: the ID its label carries, its name, what kind of place it is, the place it sits in, and how many spools it holds.',
            '➕ Add Location opens it for a new place. So does the ➕ on a row of the Location List, for a place inside that one, with a Type, a Max Spools and an ID suggested (SHELF-1-R2, say): change any of them.',
            "Changing a place's ID moves nothing: its spools and the places inside it stay filed under the old ID, which its printed label still says. A printer with toolheads, or a toolhead on a printer, keeps its ID: change its Friendly Name.",
            'Type: pick one, or type your own under it. A Wall Shelf or a Row only groups places: its label files no spool there (a bulk move to it, or ⬇️ DEPOSIT HERE in its window, does). A Dryer Box made another Type forgets which toolheads its slots feed.',
            'Parent is the place it sits in: pick it in the list or with 🌳 Browse…, and the line under it shows the way up. Top level puts it in no place. Auto works it out from a new or changed ID; with the ID as it was, it leaves the parent as it is.',
            "Max Spools: a Dryer Box's number of slots (1 makes a one-spool dryer; fewer slots forget what the lost ones fed). Elsewhere 0 is no limit and 1 a place for one spool. No number stops a scan that goes over it; a bulk move that wouldn't fit is refused.",
            '💾 Save Changes, or Enter in any box or list, saves and goes back to the Location List; a refused save says why and stays open. Cancel, ✕, Esc or a click outside goes back without saving.',
            "A label scanned while it is open isn't typed into its boxes: it works as on the dashboard, and the box keeps what it had. With your buffer empty, a place's label can open that place's window over this one.",
        ],
        scopes: ['Location Editor'],
        sections: [{
            title: '📍 Label default',
            lines: [
                "Whether this place's labels print by default when 🖨️ Print labels… opens it, or a place it is part of: its own label, and its slots' when Max Spools is above 1. It is saved with the place.",
                "Until you pick here, its kind's default counts, and the list says what that is now. Print by default (×1) or Leave out by default (×0) overrides it, for this place only.",
                "📍 Every kind's default… opens the list of every kind: a pick there is saved at once, even if you then cancel here. 🖨️ Print labels… can still change any count.",
            ],
        }],
    });

    help({
        key: 'parent-picker',
        title: 'Pick a parent location',
        match: { overlay: 'fcc-parent-tree-picker' },
        lines: [
            'Picks the place this one sits in, from your places as a tree, each with its Type. Not offered: the place itself, those inside it, places with no Type or of Type Virtual Room / Zone, Unassigned and Unknown.',
            'Top level puts it in no place. Auto works the parent out from a new or changed ID (SHELF-1-R2 goes in SHELF-1); with the ID as it was, it leaves the parent as it is.',
            'Click a place, or go to it with ↑ ↓ and press Enter: it becomes the Parent in the window under this one, and 💾 Save Changes there saves it.',
            "Scan a place's own label to pick it. Any other scan is ignored, a slot's label too, and the picker says so: scan it again once it has closed.",
            '✕, Esc or a click outside closes it, with the parent as it was.',
        ],
        scopes: ['Parent Picker'],
    });

    help({
        key: 'location-qr',
        title: 'Location QR Code',
        match: { modal: 'locQrViewModal' },
        lines: [
            "The code on a place's own label, big enough to scan from the screen. It opens from 📱 QR on a row of the Location List, and from the small QR beside the title of a place's window.",
            "Scanning it does what the place's printed label does: it puts your buffered spools there. A dryer box with slots asks which slot, a printer which toolhead; a one-spool place takes only the top one, and a Wall Shelf or a Row takes none.",
            'With your buffer empty, a one-spool place puts its spool in your buffer; any other place, or an empty one, opens its window. Other labels work here too, as on the dashboard.',
            "✕, Esc or a click outside closes it, and the window under it stays. To print the label, use 🖨️ Print labels… in the place's window.",
        ],
    });

    help({
        key: 'loose-list',
        title: 'Loose spools',
        match: { overlay: 'fcc-loose-list' },
        lines: [
            'The spools filed at a place that has more exact ones inside it (a room, or a cart with rows), and not in one of those: the ones to put somewhere more exact.',
            "They are grouped by place, with a count, and each shows its color, number, name and grams left (? g when FCC doesn't know). The tag not in Locations marks a place FCC knows only from the spools filed there, and no Type one that has none.",
            "A spool in a dryer box or on a toolhead isn't loose. Unassigned and Unknown have lists of their own, and archived spools are left out.",
            'Click a spool, or go to it with ↑ ↓ and press Enter, to open the window of the place it is in: this list closes first. During an audit a spool opens nothing.',
            'Scans work as on the dashboard (during an audit they go to the audit): scan a spool, then the label of the place you put it in. The list stays as it was read: open it again to see what is left.',
            "When FCC can't read your spools it says so, never that none is loose: ↻ Try again reads them again.",
            '✕, Esc or a click outside closes it, and so does a scan that opens a window. The list itself changes nothing.',
        ],
        scopes: ['Loose Spools List'],
    });

    help({
        key: 'old-label',
        title: 'Old label picker',
        match: { overlay: 'fcc-legacy-picker-overlay' },
        lines: [
            "The old label you scanned stands for a filament, not for one spool, and FCC has more than one spool of it in stock: say which one you have. Archived spools aren't listed.",
            'Pick it in the list, where each shows its number, name, grams left and place, then press ✓ Use selected: FCC goes on as if you had scanned that spool, so it goes into your buffer, or to the audit while one runs.',
            "🖨️ Queue a new label adds a label with the picked spool's own number to the print queue and stops there: the spool doesn't go into your buffer.",
            '➕ Add new spool opens the wizard for a new spool of that filament, and the scan ends there.',
            "Scanning a listed spool's own label answers at once, with that spool. Any other scan is ignored, and the picker says so: scan it again once you have answered.",
            'During an audit the list says where each spool stands in it: expected there and not scanned yet, found already, an Extra, loaded on a printer from there, or not expected there.',
            'With no spool picked, ✓ Use selected and 🖨️ Queue a new label ask for one and stay. Cancel, or Esc, closes it with nothing done.',
        ],
        scopes: ['Old Label Picker'],
    });

    help({
        key: 'audit-panel',
        title: 'Audit',
        match: { overlay: 'fcc-audit-panel-overlay' },
        lines: [
            "Checks one place against what FCC has filed there. Scan the place's label to start: its spools show under Expected here, the ones not scanned yet first.",
            "Scan each spool's label as you find it: its tile moves to Found. No label to scan? Press its tile, scan the QR on it, or use 🔎 Find a spool. Found by mistake? Press the tile again, or ↩ Put back for the last one.",
            'A spool here that FCC has somewhere else is an Extra: its tile says where FCC has it. Not here after all? Press its tile. A scanned spool that is loaded on a toolhead from here goes under Loaded from here, and stays on its toolhead.',
            "Only the spools filed at that very place are checked. The ones in places inside it (a room's shelves, say) aren't on the list; a line at the top says how many there are: audit those places too.",
            '🏷️ on a found tile marks that spool for a new label (the 🏷️ Backlog lists it), and so does Needs a label, or its QR, for the last spool found; 🖨️ Add to print queue then queues that label. 🏷️ again, or undo that, takes the mark back.',
            '✅ Done…, or the QR under it, asks before it moves anything: spools not scanned go to Unknown, and Extras are filed here. With nothing to move it ends the audit and shows its report. ❌ Cancel Audit, or its QR, ends it with nothing moved; 🏷️ marks stay.',
            'Hide, or Esc, only hides the panel: the audit goes on, scans still go to it, and the 🕵️ pill or the AUDIT tile brings it back. 🧺 Loose spools lists the spools filed at a room or a cart itself, to look at: it changes nothing.',
            "While it runs, another place's label, a slot's label or a filament's is refused, and so are Undo Last Move and a bulk move: FCC says why. After a while with no scan or press (the panel says how long) it ends by itself, with nothing moved.",
        ],
        scopes: ['Audit Panel'],
    });

    help({
        key: 'audit-done',
        title: "Audit: Done's question",
        match: { overlay: 'fcc-audit-done-question' },
        lines: [
            'Done… asks this before anything moves. It shows every spool it would move as a colored tile, so one whose color looks out of place can show you a mistake.',
            "Not scanned, to park at Unknown: FCC had these here, and the audit didn't find them. They go to Unknown, each with a note of the place, slot and day, to find or clear later.",
            "Found in SHELF-1, FCC had them elsewhere: the Extras. They are filed in SHELF-1, and each tile says where FCC had it. In a box with several slots they go in with no slot: scan the spool afterwards, then its slot's label, to set one.",
            "Left where they are: spools Done won't move, each saying why (moved since, on a toolhead, in your scan buffer, archived or deleted, say). A place that holds one spool takes an Extra only when just one was found and nothing else stays in it.",
            "The first button (Park them, File them or Do both), or the QR under it, does it all, ends the audit and shows its report. It takes no click for a moment after the question opens, so a double click on Done… can't answer it.",
            'Back to the audit, or the QR under it, moves nothing, and the audit goes on. The question opens on it, so a stray Enter only goes back, and so does Esc.',
            'Any other scan is ignored, and the question says so: scan it again once you have answered.',
            'Undo Last Move puts them back afterwards, the parked and the filed together. A spool that has moved on since stays where it is.',
        ],
    });

    help({
        key: 'audit-report',
        title: 'Audit Report',
        match: { overlay: 'fcc-audit-report' },
        lines: [
            'What an audit of one place found and did. The line at the top counts the spools found where FCC had them; the lists name the others, each under what happened to it.',
            "After a Done that moved spools: Parked at Unknown, Filed in SHELF-1, Left where they are (each saying why) and Couldn't be moved (saying what went wrong).",
            'After an audit that moved nothing, a line says how it ended (cancelled, by itself after a while with no scan, or Done with nothing to move), and its lists are Not scanned and Extra (filed elsewhere).',
            'Loaded from SHELF-1 lists the scanned spools that are on a toolhead from there. A spool the audit marked for a new label says 🏷️ marked as needing a label, or is listed under Marked as needing a label.',
            "It opens by itself when Done ends an audit on this page. 📝 Read the report, on the audit's line in the Activity Log, opens it again, a cancelled audit's too: FCC keeps the last 10, until it restarts.",
            'Close or Esc closes it, and so does a scan, which then does what it always does.',
            'Undo Last Move puts the spools it parked and filed back. If something was moved since, that move is undone first.',
        ],
    });

    help({
        key: 'audit-find',
        title: 'Find a spool (audit)',
        match: { overlay: 'fcc-audit-find' },
        lines: [
            'For a spool here with no label to scan: type part of its name, color, brand or number, and pick it from the list. Every word you type has to match.',
            "Each row says where FCC has the spool, and on the list when this audit expects it here, or ✅ found once it has been found. Archived spools aren't listed.",
            'A click on a spool, or Enter on it, picks it and closes this window: it counts as found here, with no label read, or as an Extra when FCC has it somewhere else. Enter in the box only searches.',
            'A label scanned while it is open, into the box too, goes to the audit and not into the search, and this window closes so you can see what it did. A scan the audit refuses is said here, and the window stays.',
            '✕, Esc or a click outside closes it, and the audit stays as it was.',
            "When Spoolman doesn't answer, it says it couldn't search, and ↻ Try again searches again: that is never the same as no match.",
        ],
        scopes: ['Find a Spool'],
    });

    help({
        key: 'bulk-move',
        title: 'Bulk Move',
        match: { overlay: 'fcc-bulkmove-panel-overlay' },
        lines: [
            'Moves the spools of one place to another, all in one go. Scan the label of the place they come from, then of the place they go to. From a place whose ID has no dash (GARAGE), those in GARAGE-BOX-1 and the like go too.',
            'The panel then lists what will move, and what is left in place and why (loaded on a toolhead, or in your scan buffer). Nothing has moved yet, so look it over first.',
            "🔀 Commit Move, or the QR under it, moves the spools under Will move; Undo Last Move puts them all back. In a box with slots several get no slot, one alone does: scan each spool, then its slot's label.",
            'Changed your mind about where they go? Scan another place before you commit. To change where they come from, press ❌ Cancel and start again.',
            "A place that can't take them is refused, and the panel says why: a toolhead or a printer, the same place or one inside it, or one without room for them all, say. Then scan another.",
            'It never loads a toolhead. If it empties a slot that feeds one, the panel names that toolhead: the slot still feeds it, and stays empty until you refill it.',
            '❌ Cancel, or the QR under it, ends it with nothing moved. Hide, or Esc, only hides the panel: the bulk move stays armed, and the 🔀 pill brings the panel back.',
            "While it is armed, hidden too, each place's label you scan goes to it, and a spool's label is refused. After a while with no scan (the panel says how long) it clears itself, with nothing moved.",
        ],
        scopes: ['Bulk Move'],
    });

    help({
        key: 'force-location',
        // Not the dialog's own title, "Force Location Override": the shortcut list sits in
        // the page, hidden, and tests find that dialog by its exact title.
        title: 'Force Location',
        // A SweetAlert2 popup, by the class it asks for, and the question it asks on the way out.
        match: { swal: 'fcc-force-location', overlay: 'fcc-escape-confirm-overlay' },
        lines: [
            "Moves one spool to a place you pick from a list, with nothing to scan. The ✏️ beside the place opens it (in a spool's window, or on a spool's card in the search or your buffer), and so does Pick a place… when FCC asks where a refilled spool goes.",
            'Click a place, then press Force Move, or double-click the place to move the spool there at once. Typing in the box narrows the list by name or ID.',
            'With the keyboard, pick a place with ↑ ↓, then go to Force Move with Tab and press Enter. The line under the list says where the spool will go.',
            "Toolheads, Wall Shelves and Rows aren't listed. To load a toolhead, pick its printer: FCC asks which toolhead next. A dryer box with slots asks which slot.",
            "-- Unassigned --, first in the list, takes the spool out of its place. Undo Last Move can't take that back.",
            'FCC still asks first when a printer is printing with the toolhead the spool leaves or goes to. A spool moved from a card in your buffer leaves the buffer once the move is done.',
            "A scan doesn't pick a place here, and the line under the list says so: pick the place in the list, or cancel, then scan the spool and the place's label.",
            'Cancel or Esc asks first, then closes with nothing moved. A click outside does nothing.',
        ],
        scopes: ['Force Location'],
        sections: [{
            title: 'Cancel Override?',
            when: '#fcc-escape-confirm-overlay',
            lines: [
                'Nothing has moved yet. Yes, close closes Force Location and leaves the spool where it is.',
                'No, go back returns to the list, with the place you picked still picked. The question opens on this answer, and Esc does the same.',
            ],
        }],
    });

    help({
        key: 'edit-filament',
        title: 'Edit Filament',
        match: { modal: 'editFilamentModal', overlay: 'editfil-esc-confirm' },
        lines: [
            "Changes one filament: the brand, material, color and settings every spool of it shares. It opens from ✏️ Edit Filament in the filament's window, and nothing in it is saved until 💾 Save.",
            'Basic: Color Name, Material, Vendor, Original Color Name, tags (Filament Attributes) and Notes. + NEW beside Material or Vendor marks a name FCC has none of yet; Save makes the new manufacturer too.',
            'Type a tag and press Enter to add it (a new one joins your list at Save); × takes one off. The ✏️ beside Vendor opens Edit Manufacturer over this window, and what you save there shows here at once.',
            'Colors: pick a color or type its code (#1e90ff, say). + Add Color adds another, ▼ moves one down and 🗑️ takes an added one out. With two or more, Color Direction says how they run.',
            "Specs: empty spool weight, density, diameter, net weight, price and temperatures. ↩ from vendor marks an empty weight that is the manufacturer's: it stays so at Save unless you type one or press Use Vendor, which makes it the filament's own.",
            "Advanced: its slicer profile, links and legacy ID, and 📥 Import from External: type a name (Spoolman's own list) or scan a Prusament spool's QR into its box, press Parse, tick what to use and press Apply Selected. 💾 Save then keeps it.",
            'A changed name, material, vendor, original color name or tag puts the labels of its spools in stock on the 🏷️ Backlog. If its own swatch label was printed before, such a change, or a new color, also offers you a new one.',
            "Cancel, ✕, Esc or a click outside closes it, and asks first when something isn't saved. Scans work as on the dashboard, with the keyboard in a box or on a list here too: it keeps what it had (a box for a link keeps a web address).",
        ],
        sections: [{
            title: 'Close without saving?',
            when: '#editfil-esc-confirm',
            lines: [
                'Asked when you close the window with something not saved. It opens on Keep Editing.',
                'Keep Editing (or Esc) goes back to the form as it was. Close Anyway closes the window, and what you changed is lost.',
                "While it is up a label's scan does nothing, and the question says so: answer it, then scan again.",
            ],
        }],
    });

    help({
        key: 'settings',
        title: 'Settings',
        match: {
            modal: 'configModal',
            overlay: ['fcc-attr-remove-confirm', 'fcc-attr-purge-confirm', 'fcc-sweep-unused-overlay',
                'fcc-config-import-overlay', 'fcc-lps-confirm'],
        },
        lines: [
            "How FCC works, part by part (📦 Build Info at the end says which version runs). A change here counts for every browser, except 🖥️ This Browser's choices (Text size, the title bar, Printer Status, Label print buttons), which only this browser keeps.",
            "⚙️ General: where Spoolman is, how prints are charged, when a filament counts as low, and how labels look. Save settings saves what you changed. This Browser's choices apply as soon as you pick them (Default weigh-in mode waits for Save settings).",
            "🖨️ Printers & Toolheads: each toolhead's ID, its printer and its Position (its number in the slicer, from 0). + Add toolhead adds one; 🗑 takes one off, and its location with it (not one a box slot feeds or a spool is on). Save toolheads saves the list.",
            "🔌 Printer Connections, under the toolheads: each printer's IP address and API key, which FCC needs to read what it prints. A blank key keeps the saved one, and a cleared IP removes the connection. Save beside one saves it, and Save toolheads saves them all.",
            '🏷️ Label Printers: add the printer FCC prints labels on, and set up the Windows PC it is plugged into by the steps shown. 📍 Location label defaults (which labels print by default) and 🎨 Location badge colors apply as soon as you pick.',
            '🏷️ Filament Attributes: press Load report for the tags and how many filaments have each. Add a tag, or tick filaments and add or remove one on all of them. ✕ takes a tag off every filament and hides it; ↩ unhide offers it again.',
            "🔢 Restore Spoolman Field Order: 👀 Preview changes lists what would move on Spoolman's own pages, and only Apply writes it. ⬇ Export config saves FCC's settings in a file (without the Amazon lookup key); ⬆ Import settings… first shows what would change.",
            "✕, Close, Esc or a click outside closes it without asking, and changes you didn't save are lost. A scan works as on the dashboard, with the keyboard in a box or on a list here too: it keeps what it had.",
        ],
        sections: [{
            title: '🏷️ Filament Attributes, once the report is loaded',
            when: '#config-attrs-add-input',
            lines: [
                "＋ Add new tag makes a tag you can then give to any filament. Adding a hidden tag's name again brings it back.",
                "🧹 Sweep unused lists the tags no filament has, to delete them from Spoolman. Hidden tags aren't in that list.",
                'Under Hidden, ↩ unhide offers a tag again, on no filament, and 🗑 purge deletes it from Spoolman too, after asking.',
                '📋 Per-Filament Bulk Editor: its box narrows the list, and the tick at the top takes only the rows you see. A row you ticked stays ticked, and is changed, when the box hides it. ＋ Add to selected and − Remove from selected change them all at once, unasked.',
            ],
        }, {
            title: 'Remove a tag',
            when: '#fcc-attr-remove-confirm',
            lines: [
                'Remove tag takes the tag off every filament that has it (the question says how many) and hides it in FCC. Spoolman keeps the tag, so ↩ unhide can offer it again, but not on those filaments.',
                "It opens on Cancel: Cancel or Esc changes nothing. When a filament can't be changed, FCC names it, and the tag isn't hidden.",
            ],
        }, {
            title: 'Delete a tag from Spoolman',
            when: '#fcc-attr-purge-confirm',
            lines: [
                "Spoolman can't drop one tag alone, so FCC sets its tag list up again without it and writes every tagged filament's tags back, after saving a copy on disk. Wait for its message before you go on.",
                'Hiding the tag, already done, is enough for FCC. It opens on Cancel: Cancel or Esc deletes nothing.',
            ],
        }, {
            title: '🧹 Sweep Unused Tags',
            when: '#fcc-sweep-unused-overlay',
            lines: [
                'Every tag no filament has, all ticked: untick the ones to keep, then press 🧹 Sweep selected. They are deleted from Spoolman too, with no undo, but a tag can be added again by its name.',
                "FCC sets its tag list up again and writes every filament's tags back, after saving a copy on disk: wait for its message.",
                "It opens on Cancel: Cancel, ✕ or Esc deletes nothing. Once you press 🧹 Sweep selected it can't be called off: the window stays until it is done.",
            ],
        }, {
            title: '⬆ Import settings',
            when: '#fcc-config-import-overlay',
            lines: [
                "Each setting the file would change: its value now, and the file's. Only what the ⚙️ General card holds is changed; printers, label defaults, badge colors and the rest stay as they are.",
                'Apply … change(s) saves them for every browser. It opens on Cancel: Cancel or Esc imports nothing, and FCC says so.',
            ],
        }, {
            title: 'Label printer questions',
            when: '#fcc-lps-confirm',
            lines: [
                'Take it off: the printer leaves the list, its helper stops working at once, and print jobs still waiting for it are cancelled (their labels stay in the print queue). Then take the helper off its PC too, as the question says.',
                'Make a new token: the old one stops working, and its helper prints nothing until you set its PC up again or give it the new one.',
                'Each opens on Cancel: Cancel or Esc changes nothing.',
            ],
        }],
    });

    help({
        key: 'low-stock',
        title: 'Low stock',
        match: { overlay: ['fcc-low-stock-overlay', 'fcc-low-stock-reason'] },
        lines: [
            "The filaments that are running low or have run out, counted per filament: the grams of all its spools in stock, added up. Archived and empty spools aren't stock, nor is a spool at ❓ Unknown: its row says how many are there.",
            'Low: less in stock than the Low-stock threshold in ⚙️ Settings, fewest grams first. Out: nothing left in stock, the ones with no spool on record last. Excluded: the ones you took off both lists, each with why.',
            'A click on a filament opens its window, and the list comes back where you left it once you close that. 🛒 Buy, on a filament with a shop link, opens its page in a new tab.',
            "🔕 takes a filament you can't get, or won't buy again, off Low and Out: FCC asks why first, and lists it under Excluded with your reason. There, ✏️ changes the reason or includes the filament again.",
            "The filter narrows all three lists: every word you type has to be in a filament's name, its tags, the reason or the note (lost finds the ones with spools at ❓ Unknown). A list's count then reads 4/16: 4 of its 16 match.",
            'It reads Spoolman each time it opens and after a change you make here. If that fails it says so, with ↻ Try again, and never shows an empty list instead.',
            "Scans work while it is open, with the keyboard in the filter too: a spool's label goes in your scan buffer, and a place's label puts your buffer there or opens the place. A window that opens takes the list's place.",
            '✕, Esc or a click outside closes it. Opened from the search panel, it also closes with that panel.',
        ],
        scopes: ['Low Stock List'],
        sections: [{
            title: '🔕 Exclude from Low and Out',
            when: '#fcc-low-stock-reason',
            lines: [
                "Pick why: Discontinued, Can't find it, One-off, Didn't like it, or Other, which needs a note. The note is for your own words.",
                '🔕 Exclude takes the filament off Low and Out, their count and their warnings. On one that is excluded already, Save changes the reason or note, and ↩️ Include again puts it back and clears them.',
                "Cancel, Esc or a click outside closes only this question and changes nothing. A scan never answers it, but one that opens a window (a filament's label, say) closes it and the list, and a note you were typing is lost.",
            ],
        }],
    });

    help({
        key: 'search',
        title: 'Search',
        match: { offcanvas: 'offcanvasSearch' },
        lines: [
            'Finds your spools, or your filaments (the switch at the top), as you type: by words from the name, material, brand, color name or tags, or by number (#42 or 42). Every word you type has to be in it.',
            'A color (pick one, or type its hex code) puts the closest matches first. Narrow the list by material, and for spools by grams left, or by Deployed (on a toolhead) or not. In Stock leaves out archived and empty spools; turn it off to see those too.',
            'A click on a spool, or its 📥, does what scanning its label does: it goes in your scan buffer (with Eject mode on, it is ejected instead), and the panel stays open for the next one. During an audit it counts as found, with no label read.',
            "On a spool's card: 🔍 opens it, ✏️ edits it, 🖨️ queues its label (or prints it at once, as ⚙️ Settings says), ⚖️ weighs it, 📍 opens its place (for one loaded from a box, that box), and the ✏️ beside 📍 moves it. ✅: its label is confirmed printed.",
            'A click on a filament opens it. ⚠️ Low stock lists the filaments running low or out. Refresh 🔄 searches again, ❌ clears the color, and Reset 🗑️ clears the text and every filter.',
            'Scans work as on the dashboard, with the keyboard in a box or on a list here too: it keeps what it had.',
            '✕, Esc or a click beside the panel closes it, and so does opening, editing or moving something from it; ⚖️ and ⚠️ Low stock open over it. Your search is still there when you open it again.',
        ],
        sections: [{
            title: '🔍 Advanced Search, for the wizard',
            when: '#global-search-context',
            lines: [
                "Here a click picks instead: the filament you click goes into the wizard's form, and the panel closes. A spool you click gives its filament.",
                "If FCC can't read which filament a picked spool is, nothing is picked, and it says so. Closing the panel without a click changes nothing.",
            ],
        }],
    });

    help({
        key: 'multi-spool',
        title: 'Multi-Spool Search',
        match: { modal: 'multiSpoolModal' },
        lines: [
            "Finds the filaments you have two or more spools of (archived spools don't count), so you can queue a label for every one of those spools in one go. It says how many filaments and spools it found.",
            "➕ Add All to Queue adds a label for each of those spools to the print queue, and says how many it added. One that is in the queue already isn't added again.",
            "Nothing prints yet: in the print queue you can untick or take off the ones you don't want. Each spool added is also in the 🏷️ Label Backlog until its new label is scanned or marked printed.",
            "Cancel, ✕, Esc or a click outside adds nothing. Either way you are back at the print queue, which stays open under this window. A scan works as on the dashboard, and doesn't answer it.",
        ],
    });

    help({
        key: 'vendor-editor',
        title: 'Edit Manufacturer',
        match: { modal: 'vendorEditModal' },
        lines: [
            "Changes a manufacturer: its name, website, empty spool weight, external ID and notes. It opens from the ✏️ beside a filament's Brand or Vendor. In the Add Inventory Wizard, ➕ beside Vendor opens it to add one, with the name you typed.",
            "Empty Spool Weight is what its empty spools weigh. A filament with no empty weight of its own goes by it, and so does each of that filament's spools that has none either.",
            '💾 Save changes it for every filament of it, and a box you emptied is cleared. Giving it a name another manufacturer already has, capitals or not, is refused: nothing is saved, and the window says why.',
            "A new name isn't on the labels already printed, and FCC doesn't put those on the 🏷️ Backlog for it: queue new ones yourself.",
            '🔗 Merge… (not while adding one) puts two manufacturers together, for one that was made twice. Save or cancel what you changed here first. A yellow line under the name says when another one has the same name.',
            "Cancel, ✕, Esc or a click outside closes it without saving, and it doesn't ask first.",
            'Scans work as on the dashboard, with the keyboard in a box here too: the box keeps its text.',
        ],
    });

    help({
        key: 'merge-filament',
        title: 'Merge filament',
        match: { overlay: ['fcc-merge-filament-overlay', 'fcc-merge-confirm-overlay'] },
        lines: [
            "For a filament you have twice: moves every spool of this one, archived ones too, to the filament you pick, then deletes this one. It opens from ⚙️ (🔗 Merge into another filament…) in a filament's window: open the one that should go.",
            "Type part of the other filament's brand, material or name and pick it from the list, or type its number (#42), then press Continue → (or Enter).",
            'The next step names both and asks you to type MERGE; then press Merge forever (or Enter). There is no Undo.',
            "The filament you pick stays as it is. Nothing is copied to it: this one's temperatures, tags, links and notes go when it is deleted.",
            "If a spool can't be moved, this filament stays and the question says which spool and why: Merge forever again moves the rest.",
            "Cancel or Esc closes it and changes nothing, as long as Merge forever hasn't been pressed.",
            "Don't scan a label into its box: the text is typed there. With the keyboard on a button, a scan goes on as on the dashboard, behind this window.",
            "A moved spool's printed label isn't put on the 🏷️ Backlog. If the filament you keep has another brand, material or color name, queue new labels for the moved spools yourself.",
        ],
    });

    help({
        key: 'delete-question',
        title: 'Delete a spool or a filament',
        match: { overlay: ['fcc-spool-delete-overlay', 'fcc-filament-delete-overlay'] },
        lines: [
            'Deletes a spool for good, or a filament with every spool of it, archived ones too. There is no Undo. It opens from ⚙️ (🗑️ Delete this spool…, or 🗑️ Delete this filament…) in their windows.',
            'The first step says what will go: for a filament, how many spools go with it. Continue → deletes nothing yet.',
            "The last step asks you to type the spool's number. For a filament with spools the word is CONFIRM, for one with none its own number. Then press Delete forever; Enter in the box deletes nothing.",
            "If it can't be deleted, the question says why and stays. A filament's delete stops at the first spool it can't delete: the ones before it are gone, and the filament stays.",
            "Cancel or Esc closes it with nothing deleted, as long as Delete forever hasn't been pressed, and the window behind it stays. After a delete that window closes too.",
            'Scans go on behind it as on the dashboard, and a label scanned into its box never deletes anything.',
        ],
    });

    help({
        key: 'prusament-match',
        title: 'Matched Prusament spool',
        match: { overlay: 'fcc-prusament-matched-overlay' },
        lines: [
            "Opens when you scan the QR on a Prusament spool FCC already has (it goes by the link saved with the spool). The scan doesn't put the spool in your buffer: its own label does that.",
            "The filament's blank temperatures are filled in from Prusament's page as you scan, and the 🌡️ line names them. One that is set already is never changed by the scan.",
            "Temperatures that differ are offered only when every spool of the filament is archived, this one too: Use Prusament's temperatures then changes them for the filament.",
            "When Prusament's total or empty weight for a spool in stock differs, 📦 Update spool weights puts it on the spool. For a new total a line says whether the grams used or the grams left are kept, and why; Change how… lets you pick the other.",
            "After 📦 Update spool weights the next scan waits for FCC's answer. If the change is refused, the window says why and stays, and scans wait until you press Done (or Esc).",
            'While that spool is open in the wizard, nothing can be updated here: close the wizard first, then scan the QR again.',
            "🏷️ Queue label adds this spool's label to the print queue and closes the window. Done or Esc closes it; a click outside does nothing.",
            "Another scan goes on as usual while it is open. Another Prusament spool FCC has is shown here instead; one FCC doesn't have opens the Add Inventory Wizard, and this window closes, as for any window a scan opens.",
        ],
    });

    help({
        key: 'wizard-weigh',
        title: 'Weigh from Scale',
        // The Quick-Weigh's own window, told apart by the ? it draws.
        match: { overlayHas: '[data-fcc-help="wizard-weigh"]' },
        lines: [
            'Works out how much filament is on the spool from a scale reading, for the Add Inventory Wizard. It opens from ⚖️ Weigh from scale… under Weight & Scale.',
            "Pick a mode. Gross: the scale reading with the spool on it; the empty spool's weight is taken off. Net: the filament alone. The preview shows what is left before you press Save Update.",
            "With the net weight known (Spool Net Wt, else the filament's own) there are two more: Additive (grams added to what was used, like +25 or -10) and Set Used (the used weight itself). With none known, what is on the spool now is taken as a full spool.",
            'Save Update, or Enter, fills in the weight boxes behind it. Nothing is saved to the spool until you press CREATE INVENTORY or SAVE CHANGES there.',
            "In Gross with no empty weight known, Save Update asks for it first and puts it in the Spool Weight box, as this spool's own. Skip: save as filament left takes your number as the filament alone (offered when the net weight is known).",
            'When you are editing a spool, one weighed down to 0 g is archived and taken off its place once SAVE CHANGES saves it: there is no switch for that here.',
            'Set as default makes the mode you are on the one it opens in next time, here and in the Quick-Weigh.',
            'Cancel, × or Esc closes it and changes nothing there. A label scanned here is never typed in: it goes on as on the dashboard, behind this window.',
        ],
        scopes: ['Weigh window'],
    });
})();
