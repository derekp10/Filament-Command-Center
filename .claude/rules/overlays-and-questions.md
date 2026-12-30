---
paths:
  - "inventory-hub/static/js/modules/overlay_mount.js"
  - "inventory-hub/static/js/modules/inv_core.js"
---
# Overlays, questions, double clicks

Any window FCC draws over another: how it is mounted, who answers a key, and what a double click's second press may reach.

## Before you add a question or a window

- **A question says what a scan does while it is up.** It holds them (`window.fccHoldScans`: its `route` may take one, a bare `CMD:CANCEL` is its safe answer, any other is refused in words, on the question too, `flash`: the toast lies under it), or closes for one, as the audit's report window does. Else a label scanned meanwhile acts behind it, and a place's label moves the whole scan buffer.
- **A window that opens with the keyboard on a button that prints or writes** ignores the key that opened it (`window.fccKeyQuietUntil`, `window.fccQuietKey`): a double Enter on 🛒 Queue printed the whole queue. One that hands the keyboard back as it closes uses `window.fccFocusQuietly`.
- **A window that goes after a press shields the second press of that double click by itself,** at once or when FCC has answered within its 700 ms (`mountOverlay`, Bootstrap's windows and panels, a SweetAlert2 button); with a key pressed since, it shields nothing. A button that redraws under the pointer uses `window.fccClosingClick`. A question's yes waits (`window.armedClick`): "A question's answers, and a double click", below.
- **A window that only shows things** puts `fccGiveWay`, which closes it, on its element (🧺 Loose spools, ⚠️ Low stock, the Matched Prusament window), and the slot picker closes it as it opens. Without it a box's label scanned there is refused, and the toast that says why lies under the window (Group 73).

## Every overlay goes through mountOverlay

**Inline overlays MUST route through `window.mountOverlay()`** (Group 15 — see [docs/agent_docs/tasks/15-canonical-overlay-mount.md](docs/agent_docs/tasks/15-canonical-overlay-mount.md) for the rationale). Don't `createElement` + `document.body.appendChild` + custom `focusin`/`keydown` listeners; the helper owns the z-index ladder, the focus-guard that defeats Bootstrap's `_enforceFocus`, host-close cleanup, occlusion of underlying selects, and idempotent teardown. Reference implementations: [weight_entry.js](inventory-hub/static/js/modules/weight_entry.js), [weight_utils.js](inventory-hub/static/js/modules/weight_utils.js) (missing-tare prompt), [duplicate_picker.js](inventory-hub/static/js/modules/duplicate_picker.js), [inv_quickswap.js](inventory-hub/static/js/modules/inv_quickswap.js) (Quick-Swap confirm), [inv_details.js](inventory-hub/static/js/modules/inv_details.js) (force-location escape-confirm).

## What sits above what

- **Z-index ladder** (constants on `window.OVERLAY_Z`):
  - `STANDARD = 20000` — single overlay above any Bootstrap modal/offcanvas. Pass `tier: 'standard'` (default).
  - `CONFIRM = 20100` — confirm overlay above a standard overlay (e.g. missing-tare prompted from inside WeightEntry). Pass `tier: 'confirm'`.
  - Toast layer is 11000 — intentionally BELOW overlays so a confirm isn't drowned out by toast noise.

  - The ⌨️ shortcut list sits above both: backdrop 20200, list 20201 (dashboard.html; Group 58 review). It is read over whatever is open, and what is under it holds its keys while it is up (the audit panel's N and arrows, `personMayPress`), so behind an overlay it left those keys dead with no sign why. Its capture-phase Escape runs before `mountOverlay`'s: Escape closes only it. Its capture-phase handler also stops a person's Enter, because a dialog's own Enter handler doesn't ask `personMayPress`, and with the list on top that answered a question nobody could see; a scan's Enter goes on (`enterIsAScan`), and scans work under it. While it is up the toast layer is drawn over it (`body.fcc-shortcuts-up #toast-container`, 20300; the class is `toggleShortcutsOverlay`'s, Group 58 re-review), so a scan's outcome is still read there, a failed one's 7 s toast included; everywhere else toasts stay under the overlays.

    Closing it gives the keyboard back to what had it when it opened, when the close left the focus nowhere (the page, after a click on its backdrop, or its own ✕): Done's question, whose keys sit on its own overlay, heard nothing after a click there, and its Enter was dead.

## Focus, Escape, its host, Tab

- **Focus guard** is the working pattern from `89c6f39`: capture-phase `focusin` listener on `document` that `stopImmediatePropagation`s events targeting the overlay subtree. Mounting INSIDE the modal subtree to escape `_enforceFocus` was tried and reverted (13.1) — it loses the z-index war. Do NOT subtree-mount overlays.
- **Escape contract**: `mountOverlay`'s `onEscape` (or default cleanup) uses `stopImmediatePropagation`, so sibling capture-phase listeners on `document` won't fire. Only the overlay on top answers it (the highest tier, then the last mounted), and an overlay's own key handler acts only while `window.isTopOverlay(el)` says it is on top (Group 57 review, round 6: the Quick-Weigh answered the missing-tare prompt's Escape and Enter). Callers must NOT also handle Escape — pass `onEscape: () => yourCancel()` if you need a custom cancel side-effect.
- **Host cascade**: pass `host: someBootstrapModalEl` to auto-clean the overlay when the host emits `hidden.bs.modal` / `hidden.bs.offcanvas`. No overlay outlives its parent.

- **Tab**: `trapTab` is the default (Group 62.4; it was opt-in, and Tab walked out of Bulk Move's panel, the empty-weight prompt and most other overlays). While the overlay is on top (`isTopOverlay`), Tab and Shift+Tab wrap inside its focusable, visible, enabled controls, read at the press, and a focus outside it comes to its first one. A radio group is one stop, as in a browser: its checked radio, else its first, and Tab from a radio leaves its group (the review of Group 62: Tab walked onto each reason of the Low stock reason dialog, and Enter on an unchecked one saved the checked one). It stops only Tab, with `stopPropagation`, so the document's other capture listeners still hear it (the legacy picker reads a Tab as a person's key). An overlay that cycles Tab itself on the document passes `trapTab: false` with an `// own-tab:` comment naming its handler, or one Tab moves the focus twice: today `confirmActivePrint`, "Record it as coming from…", the Quick-Swap confirm and the slot picker (`tests/test_overlay_tab_canary.py`).

  A list with roving `.kb-active` rows keeps the active row in the tab order (`tabIndex = 0`) or Tab can't come back to it.

## A question's keys

- **A question's keys are heard on the document while it is on top (Group 62.4).** `confirmActivePrint` and "Record it as coming from…" listen on the document in the capture phase, acting only while `isTopOverlay` says they are on top and the ⌨️ list is down: on their own overlay their keys went dead after a click on their words (the focus goes to the page), while the hint still said what Enter does. Tab from anywhere comes back in; in the yes / no an Enter on no button cancels, as its hint says, and the hint says what Enter does once the focus has left. A node harness that fires a dialog's keys fires the document's listeners first (`test_head_load_confirm_js.py`'s prelude, `roundtrip_harness.py`).

## A question's answers, and a double click

- **A question's answers wait for a double click to pass (Group 62.3).** A question can open with its answer under the pointer, and the second click of a double click on the button that asked it answered a question nobody had read. `confirmActivePrint`'s yes and its "Just store it" (`armAfterMs`; left out, `window.questionArmMs()`: `window.fccQuestionArmMs` when a number, else `QUESTION_ARM_MS`, 700), the Quick-Swap confirm's Yes, "Record it as coming from…"'s answers and the slot picker's Swap / Overwrite / Swap it out / Put it in slot N take no click until 700 ms after they open (`window.armedClick`). Cancel and Back take a click at once, and Enter and the QRs never wait: they call the action, never the click. A click the keyboard made (a Space on the button, `detail` 0) never waits either: it is no double click's second press, as Group 58's shield reads it (the review of Group 62: a Space on the answer a question opened on did nothing for 700 ms). A door passes `armAfterMs: 0` only with a comment saying why.

  The test harnesses set `window.fccQuestionArmMs = 0` (conftest's `page` and `isolated_page`, the node driver's prelude); a test about the arming deletes it. A press that closes the window it was on calls `window.fccShieldNextPress()` (inv_core.js), so the second press of that double click reaches nothing behind it (the shield ends 700 ms after that press, however late the call: Group 66.10, the check of its review fixes, where an answer 650 ms after its press shielded a person's next click there up to 1.35 s after it): the Print Queue's 📄 Export CSV, which also writes one batch at a time. An answer that closes its question takes it through `window.fccClosingClick(fn)` (a pointer's click shields the next press, a key's doesn't), in the button's own handler: `confirmActivePrint`'s three, the Quick-Swap confirm's two, "Record it as coming from…"'s, and Force Location's "Cancel Override?" (a double click on "No, go back" moved the spool to the place under it); the slot picker's presses shield the same way (2026-12-27, `tests/test_double_click_on_an_answer.py`).

  **Every window does it by itself since Group 73** (`fccClosedByPress`, inv_core.js, called by `mountOverlay`'s cleanup and at Bootstrap's `hide`): of 35 windows 23 had a ✕, Close or Cancel that let the second press through (Print Reviews' Close started an audit, Edit Manufacturer's Cancel turned Eject mode on). `tests/test_window_fixes_73_js.py` presses every closing button of each window in `help_windows_73.py`'s list twice. **What keeps a press from the page listens on the window, `window.fccHearFirst(type, fn)`**: Bootstrap's own listener for a ✕ is on `document`, was there first, and closed the window under the help on its ✕'s second press.

  A new question's answers wait too. Pinned by `tests/test_question_arming_62_3_js.py` and, with a real mouse at five window sizes, `tests/test_double_click_questions_62_3_e2e.py` (each door's button laid where its question's answer opens).

- **A question that comes by itself (Group 72's mid-print one: `confirmActivePrint`'s `safeFirst`)** opens on its no, and for its first 700 ms only a scan answers it, not the no, not Escape; a held Escape (`e.repeat`: `onEscape` is handed the key) never does. It can't be asked again, and a second Enter or a click meant for what lay under it said "Not sure" unread.
- **A question gives the keyboard back** to what had it when it opened (`confirmActivePrint`, through `window.fccFocusQuietly`): left on the page, a weight typed next went out as a scan. A scan that answered it may end with two Enters: the second, in the box the keyboard went back to, is dropped (it saved a weight still being typed). Once a character is typed there, an Enter is the box's, or a label's, again.
- Toasts lie under a question, so one that opens over the move's own toasts holds them and says them again once it is answered (`_holdToasts`).

## Escape reaches only the window on top

- **A held Escape closes one window:** its repeats do nothing (inv_core.js's guard on held keys; Group 73: it closed the window under it too, with what was typed there).
- **An Escape reaches only the window on top (Group 62.4).** The location manager's capture-phase Escape handler (inv_loc_mgr.js) answers for the place's window only when it is the top Bootstrap window; another window on top answers its own (with the focus on the page, the Escape is dispatched to it), so a spool window over a place's window no longer closes the place's window. The global search counts as a window (a Bootstrap offcanvas, z 1090; the review of Group 62, older than the group): over a place's window, an Escape with the keyboard on one of its buttons closed the place's window and left the search open. It counts from the first frame of its 0.3 s slide-in (`showing`), where an Escape waits (its `hide()` in the slide leaves it half shown), and stops as its slide-out starts (`show hiding`), where the Escape is the next window's (the second review).

## The global search's keys

- **The global search's keys stand down under an overlay**: fab_drag.js's `/` and Ctrl/Cmd+K open the search (a Bootstrap offcanvas, z 1090) only while no `mountOverlay` is mounted and the ⌨️ list is down. Under one it opened behind it and its box took the keyboard 400 ms later, so the next scan was typed into a box nobody could see (the audit's 🧺 list, Done's question, the legacy picker, Find under the ⌨️ list). A person's `/` is still taken there, out of the scan buffer too (or it would start the next scan); a scan's `/` and one typed in a field go on. Pinned by `tests/test_global_search_key_covered_js.py` and the `/` cases in `tests/test_audit_find_and_tiles_58_e2e.py`.

## No nested Swal; outside libraries are pinned

- **No nested `Swal.fire()`** — the original prohibition stands. Nested Swals don't stack and dismiss each other; route confirmation dialogs through `mountOverlay` instead.
- **A popup another `Swal.fire` replaces hears no `willClose` (Group 73).** A key listener it put on the page asks whether the popup is still there (`popup.isConnected`), else ↑ ↓ and Escape are dead until a reload. The ✏️ popups of a spool's and a filament's window (inv_details.js): the newest press opens (`_popupAsk`), an older one's list or error that comes late does nothing, and a popup goes with its window, also when that shows another record (`_popupHoldsScans`, `_popupGoesWith`).

- **SweetAlert2 is pinned (Group 68.10; Derek, 2026-12-08, Call 3 (a)).**

  The page loads `sweetalert2@11.26.26/dist/sweetalert2.all.min.js`, never the moving `@11`, so a release can't change a prompt one morning with no change in FCC; `tests/test_pinned_cdn_68_10.py` holds every outside library it sees the page load to an exact version, read where its CDN puts it (jsDelivr's npm, scoped npm and gh paths, cdnjs): in the templates and in `static/js` and `static/css`, a tag's src or href quoted or not, `https:`, `http:` or protocol-relative, a module's import or `import()`, a stylesheet's `@import` or `url()` (Group 68's review, F4), each tag read as the browser reads it (a `>` inside a quoted value doesn't end it, and only a real src or href attribute counts) and, in JavaScript, an address in quotes or in a backtick literal with no `${...}` (the check of its fixes, K7), and every JavaScript string that is wholly an address on a library CDN (jsDelivr's mirrors among them) or an outside script's, stylesheet's or versioned address on any host, wherever it stands (kept in a name first, set as a stylesheet's href, in a template's inline handler), its scheme and host read in any case, and a src or href Jinja writes other than wholly one `url_for(…)` (of any route) with a plain tail, which fails until it is written out (the end check of Group 68, B4; the check of its fixes, M5 / M6: a mirror's, another host's, a handler's and a capital scheme's address went unread, a value that only started with `url_for('static', …)` passed, and `url_for` of FCC's own route read red); an address on a CDN it doesn't know fails as such.

  Its docstring lists what it can't see (an address built from pieces or inside a longer string, one Jinja writes into a JavaScript string, a library on a site of its own that JavaScript loads other than by an import or a src) and how it over-counts (such an address in JavaScript that loads nothing: a comment, a link, a URL's base). A watch for updates, a move off SweetAlert2 and a look at every other dependency are buglist items.

## When an overlay looks wrong

- **Z-order incident symptom checklist** — each symptom maps to a `mountOverlay` behavior; if you see one, suspect a bypassed `mountOverlay`:
  - Click triggered something but I can't see it → mount target wrong (must be `document.body`).
  - Overlay rendered behind sibling modal chrome → wrong tier or subtree-mounted.
  - Brief processing flash then "nothing" → overlay closed itself but parent listener didn't know.
  - Inline overlay's Escape closes BOTH the overlay and its host modal → caller is also handling Escape; let `mountOverlay` own it.
  - Overlay lingers after host modal closes → didn't pass `host`.
  - `<select>` dropdown under the host intercepts overlay clicks → didn't pass `occlude`.

## The three Bootstrap dialogs

**Bootstrap gating dialogs (`#confirmModal` / `#safetyModal` / `#actionModal`) — never `.show()` / `.hide()` them directly (2026-09-12).** Go through `requestConfirmation` / `promptSafety` / `promptAction` / `closeModal` (`inv_core.js`). Bootstrap 5.3 silently IGNORES `show()` while a modal is fading out and `hide()` while it is fading in; FCC re-prompts from inside a dialog's own callback (eject → active-print re-confirm → "true unassign"), so a direct call drops the prompt with no error and leaves its callback armed. The helpers track each dialog's phase from Bootstrap's public events and queue the one call Bootstrap would drop. A CONFIRM scan may fire a callback only when `window.isGatingModalOnScreen(id)` (fully shown AND hit-tested visible — a `mountOverlay` panel can cover a Bootstrap modal); a fading dialog is click-inert via `global.css`. Pinned by `tests/test_confirm_chain_reshow_e2e.py`. Symptom of a bypass: "clicked YES, the second prompt never came, and nothing happened".

`#confirmModal`'s header is dark with a yellow title over a 4 px yellow line, the title at 1.6rem (`.fcc-confirm-header`; Derek, 2026-11-03, (b), "but A is functional and reads more like a warning because of the yellow used ... easier to scan and work with if the laptop doing the work is a bit of distance away": so the thick line and the bigger title), its ⚠️ on dark with no backing; its title was the app-wide `.modal-title` cyan on yellow, 1.09:1. A title in any other coloured header takes the header's own text colour (`.modal-header[class*="bg-"]:not(.bg-dark) .modal-title`: dark on the 🧵 Multi-Spool Search's cyan, white on the red of the safety interlock); a dark header keeps the cyan, and a title with its own `.text-*` keeps that. Pinned by `tests/test_contrast_guard.py`'s `test_a_coloured_dialog_header_is_readable` and `test_the_confirm_header_is_dark_with_a_thick_yellow_line_and_a_bigger_yellow_title`.
