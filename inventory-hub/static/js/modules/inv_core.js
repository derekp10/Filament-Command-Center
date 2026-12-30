/* MODULE: CORE (State & Helpers) */
console.log("🚀 Loaded Module: CORE");

// --- GLOBAL STATE ---
let wakeLock = null;
let modals = {};
let state = {
    // Core
    scanBuffer: "",
    bufferTimeout: null,
    processing: false,
    logsPaused: false,
    allLocations: [],

    // Command Center / Buffer
    heldSpools: [],
    ejectMode: false,
    dropMode: false,
    lastScannedLoc: null,
    auditActive: false,
    lastAuditState: null,
    // Group 58: what this page knows of the audit beside the flag above, which
    // _syncAuditSignal and the page's own requests own (inv_cmd.js): the place
    // ('' until one is scanned) and when it was last learned (page clock: the
    // sentAt of the answer that said so, so an answer sent before that can't take
    // it back), its id (the heartbeat and the panel's poll) and idle limit, the
    // last audit this page's own request ended, how many of its requests are
    // on their way, and when it last changed its mind (page clock), so an
    // answer sent before that can't undo it.
    auditLocation: '',
    auditLocationAt: 0,
    auditId: null,
    auditIdleMin: null,
    auditEndedHere: null,
    auditRequestsOut: 0,
    auditChangedAt: 0,
    // L298 Phase 2 — bulk-move scan session. `bulkMoveActive` mirrors the
    // backend's session flag from the /api/logs heartbeat; `bulkMoveStage`
    // (idle | awaiting_source | awaiting_dest | preview) drives the deck QR's
    // shapeshift and is refreshed by the panel's own session poll.
    bulkMoveActive: false,
    lastBulkMoveState: null,
    bulkMoveStage: 'idle',

    // Manager
    currentGrid: {},
    locSortBy: 'LocationID',
    locSortDir: 1,

    // Modals
    modalCallbacks: [],
    activeModal: null,
    pendingConfirm: null,
    pendingSafety: null
};

// --- A HELD ENTER, OR A HELD ESCAPE, PRESSES ONCE (Group 50.6, 73) ---
// Chrome clicks a focused button again on every auto-repeat of a held Enter,
// and a dialog's own Enter handler answers each repeat too, so a key held a
// moment too long answered the NEXT dialog under it: "Continue Anyway" on a
// printing head, a Quick-Swap, the slot picker's ⭐, a slot bound from the
// bind picker's first row. A scanner never auto-repeats, so a repeated Enter
// is always a person's held key, and outside a text area (where it types new
// lines) it does nothing at all. An Escape's repeats closed the window under the
// one it had closed, and the one under that, with what was typed there. On window
// in the capture phase, registered before any other key listener, so no handler on
// the page sees it. (A page with no window events, such as the tests' node harness,
// has nothing to guard.)
if (typeof window.addEventListener === 'function') {
    window.addEventListener('keydown', (e) => {
        if (!e.repeat || (e.key !== 'Enter' && e.key !== 'Escape')) return;
        if (e.key === 'Enter' && e.target && e.target.tagName === 'TEXTAREA') return;
        e.preventDefault();
        e.stopImmediatePropagation();
    }, true);
}
// Where FCC hears a press before Bootstrap does (Group 73): Bootstrap's own listeners (a ✕'s
// data-bs-dismiss) sit on document in the capture phase too, and were there first. A shield
// beside them came too late: the second press of a double click on the help's ✕ closed the
// window whose own ✕ lay under it. What keeps a press from the page listens on window.
window.fccHearFirst = (type, fn) => (typeof window.addEventListener === 'function' ? window : document)
    .addEventListener(type, fn, true);

// A change whose answer never came, or couldn't be read, may have landed: never "failed", which a
// delete whose answer was lost said of a spool that was gone (Group 73's review). `whether`:
// "#42 was deleted"; `check`, a sentence: how to find out; `e`: what its catch caught (an error
// page is an answer, and no JSON).
window.fccAnswerLost = (e) => (e instanceof SyntaxError ? "FCC's answer couldn't be read" : "FCC didn't answer");
window.fccNoAnswer = (whether, check, e) => `${window.fccAnswerLost(e)}, so the page can't tell whether ${whether}. ${check}`;

// --- SCAN-IN-FLIGHT (the one canonical definition) ---
// "Is a barcode scanner mid-payload right now?" A scanner types its payload as
// ordinary keydowns, so ANY key handler that fires on a bare letter, or that
// treats Enter as a button press, will steal characters out of a scan unless it
// asks this first.
//
// This lived as THREE identical copy-pasted closures (fab_drag.js,
// inv_cmd.js, shortcuts_registry.js) and the 2026-08-03 scan-path audit was
// about to add several more. One definition, on `state` so every module can
// reach it, is the fix — the audit's own recommendation.
//
// The 500ms window matters: `scanBuffer` alone is not enough. A buffer left by
// an abandoned keystroke lingers until the 2s accumulator timeout, and during
// that window a bare truthiness check would wrongly block real button presses.
// A scanner delivers its whole payload in well under 500ms.
const isScanInFlight = () => {
    const st = (typeof state !== 'undefined') ? state : window.state;
    return !!(st && typeof st.scanBuffer === 'string' && st.scanBuffer.length > 0
        && st.scanStartTime && (Date.now() - st.scanStartTime) < 500);
};
window.isScanInFlight = isScanInFlight;

// --- A SCAN STILL ARRIVING (Group 57 review, rounds 3 to 5) ---
// For a handler that claims a printable key a scan can carry: '/' (the global
// search's key, fab_drag.js; the Low stock list's filter and its reason dialog,
// inv_stock.js), since a Prusament spool QR is a URL ending in '/'; '?' (the
// shortcut list); the letter shortcuts (Q, Shift+B, the wizard's Shift+E /
// Shift+C). isScanInFlight's 500 ms runs from a scan's FIRST key, and a slower
// scanner (about 12 ms a key or more) is still typing a 45-character URL after
// it: a '/' late in the URL read as a person's, was claimed, and the reason
// dialog then took the scan's Enter for a person's and saved an exclusion. So
// this also says yes while the buffer already looks like a scan
// (looksLikeScanPayload: a ':' or '/' in it, or "http" first), however slowly
// it came and however long the scanner paused, up to the accumulator's 2 s
// reset (scripts.html). Every FCC label and QR has its ':' before the '/' and
// '?' these handlers claim ("https:" before a URL's first '/'), and before any
// Q or B ("LOC:" before a slot label's 'B'). A label's own letters before its
// ':' can still reach a letter shortcut (the C of LOC: and CMD:, the E of LEG:,
// the D of ID:, CMD: and OLD:), which must leave the scan whole: the wizard's
// toggles take no key out of it, and the Quick-Weigh's D reads the start of a
// label (weight_entry.js, round 6). Keys a person left (a stray letter, the '?'
// that opened the shortcut list) don't look like one, so they hold nothing off
// once 500 ms have passed. Round 3 measured the pause (the last key under 500 ms ago), and
// a scanner that stalled half a second before the URL's last '/' still saved an
// exclusion; round 4 counted any two characters, and two keys a person left
// held off Q, Shift+B, '/' and the wizard's toggles for 2 s, each blocked press
// restarting it (round 5). For a printable key only: whose Enter it is stays
// enterIsAScan's question.
const scanIsArriving = () => {
    if (isScanInFlight()) return true;
    const st = (typeof state !== 'undefined') ? state : window.state;
    const buf = st && typeof st.scanBuffer === 'string' ? st.scanBuffer.trim() : '';
    return !!(buf && window.looksLikeScanPayload && window.looksLikeScanPayload(buf));
};
window.scanIsArriving = scanIsArriving;

// --- SCANNER BURST (the accumulator's barcode test, as a predicate) ---
// "Did what is in scanBuffer arrive at scanner speed?" The accumulator
// (scripts.html) calls a payload 'barcode' when it lands in under 150ms, and
// installFieldScanCapture below uses the same threshold with a 3-character
// floor. Narrower than isScanInFlight (500ms, any length): a typeahead letter
// followed by Enter is "in flight" for 500ms but is never a burst. For a key
// handler that owns a human's Enter yet must leave a real scan to the
// accumulator (Group 46.2, the location editor).
const isScannerBurst = () => {
    const st = (typeof state !== 'undefined') ? state : window.state;
    return !!(st && typeof st.scanBuffer === 'string' && st.scanBuffer.length >= 3
        && st.scanStartTime && (Date.now() - st.scanStartTime) < 150);
};
window.isScannerBurst = isScannerBurst;

// --- WHOSE ENTER IS IT? (Group 40 review, BD-2) ---
// For a dialog that answers its focused button on Enter yet must leave a scan's
// Enter to the accumulator (scripts.html), which hands the payload to the open
// question: two or more characters in the scan buffer that aren't blank (a
// slower scanner's label still arriving, a bare number's included), one in
// flight (under 500 ms), a scanner-speed burst, or a buffer that looks like a
// scan payload. A person's Enter on a focused button finds the buffer empty.
// The slot picker's rule (slot_picker.js, D1). Blanks are nobody's scan: two
// Spaces a button press left made a person's Enter a scan of "  " (Group 57
// review, round 5). Also the Enter right behind a scan's own (under 100 ms): a
// scanner set to end with CR LF sends two, and the second pressed the focused
// button (Group 50 review, with Enter now pressing buttons).
const enterIsAScan = () => {
    const st = (typeof state !== 'undefined') ? state : window.state;
    const buf = st && typeof st.scanBuffer === 'string' ? st.scanBuffer : '';
    if (st && st.lastScanEnterAt && Date.now() - st.lastScanEnterAt < 100) return true;
    if (buf.trim().length >= 2) return true;
    if (isScanInFlight() || isScannerBurst()) return true;
    return !!(buf && window.looksLikeScanPayload && window.looksLikeScanPayload(buf));
};
window.enterIsAScan = enterIsAScan;

// --- SCAN BUFFER RESET (now, and again after this tick) ---
// For a key handler that consumes a key the accumulator (scripts.html) would
// otherwise collect or submit. The deferred second clear doesn't depend on
// listener order (the L298 Shift+B lesson): if the accumulator still runs after
// the caller, the buffer ends up empty anyway.
const clearScanBuffer = () => {
    const st = (typeof state !== 'undefined') ? state : window.state;
    const clear = () => {
        if (!st) return;
        st.scanBuffer = '';
        st.scanStartTime = 0;
        try { clearTimeout(st.bufferTimeout); } catch (_) { /* noop */ }
    };
    clear();
    setTimeout(clear, 0);
};
window.clearScanBuffer = clearScanBuffer;

// --- CONFIRMED HEADS (Group 39.1) ---
// A move's active-print confirm names the heads whose warning the user saw
// (`confirmed_toolheads`); a bare `confirm_active_print: true` covers none.
// unionConfirmHeads(prior, answer) is what a Yes sends: the heads already
// confirmed plus the ones this answer showed (`active_prints`, else the legacy
// `active_print`). Always the UNION: replaying only the latest answer's heads
// would ping-pong the user between two printing heads forever.
const unionConfirmHeads = (prior, answer) => {
    const out = new Set((Array.isArray(prior) ? prior : []).map(h => String(h).toUpperCase()));
    const shown = (answer && Array.isArray(answer.active_prints) && answer.active_prints.length)
        ? answer.active_prints.map(a => a && a.toolhead)
        : [answer && answer.active_print && answer.active_print.toolhead];
    shown.forEach(h => { if (h) out.add(String(h).toUpperCase()); });
    return [...out];
};
window.unionConfirmHeads = unionConfirmHeads;

// --- CONFIRMED FED HEADS (Group 40.3) ---
// The fed-head twin of unionConfirmHeads: what "Load it instead" sends in
// `confirmed_fed_heads`, the confirm keys ("XL-1#99": the head AND the spools
// the question named) of every head_fed answer so far. A different spool on
// that head is asked about again. Always the UNION: an idle "already running"
// question followed by a print starting would otherwise ping-pong between two
// dialogs, each Yes forgetting the other.
const unionConfirmFedHeads = (prior, answer) => {
    const out = new Set((Array.isArray(prior) ? prior : []).map(k => String(k).toUpperCase()));
    const fed = (answer && Array.isArray(answer.fed_heads)) ? answer.fed_heads : [];
    fed.forEach(f => { if (f && f.confirm_key) out.add(String(f.confirm_key).toUpperCase()); });
    return [...out];
};
window.unionConfirmFedHeads = unionConfirmFedHeads;

// --- MOVE CONFIRM (Group 39.4; three-way mode Group 40.3) ---
// The one overlay every move door shows when the server asks a question
// (CLAUDE.md: a new door shows window.confirmActivePrint, never a new copy).
// Two modes:
//   - yes / no (39.4): a move touches a printing head. The server's `msg`
//     (Derek's D6 wording), Continue Anyway / Cancel.
//   - three-way (40.3, `title` given): loading a bound box slot's toolhead
//     needs a word (`confirm_type: 'head_fed'`, or a printing answer that can
//     store). `title` asks ("Load #57 onto XL-1?"), `msg` explains (the
//     server's `body`, with no "Continue?"), and the buttons are Load it
//     instead (the yes) · Just store it in <box> slot <n> (`onStore`) · Cancel
//     (the no). Nothing about printing is invented: a printing answer's body
//     says so itself. Enter stores (Derek, 2026-10-14: a toolhead can't be
//     loaded mid-print, and on the fed dialog too); with no store option it
//     cancels, never loads.
// Both: while it is open, other scans are held off (window._fccOpenMoveQuestions,
// read by processScan): its own QRs and a bare CMD:CANCEL answer it, and any other
// scan is refused and said on its status line (Group 62.2: the yes / no held off
// nothing, so a slot label scanned meanwhile started a second move behind it).
// One answer only (a double click, or a click racing a scan, moves
// once); a scan in flight owns its Enter, and so does a slower scanner's
// buffered payload; Tab (and ←/→ in the three-way) cycles the buttons; Escape
// cancels through mountOverlay; the QR row mirrors the buttons (CMD:CONFIRM /
// CMD:STORE / CMD:CANCEL); and the host closing cancels it (its QR session used
// to stay armed after the host had gone).
// `host`: the Bootstrap modal it sits over. `ids`: {overlay, yes, no, store}, for
// a caller that keeps its proven DOM ids (the Location Manager and scan-assign
// overlays, and their tests).
// One unanswered question per overlay id (Group 40.3 review, B2 / B3): a dialog
// mounted on the same id over an unanswered one replaces it, and the older one
// is settled as superseded (`onCancel({superseded: true})`), so its host
// listener, QR session and scan hold-off never outlive its DOM.
// The three-way's words can be a door's own (Group 58, the audit's Done; left out,
// each is the default above): `cancelLabel` and `cancelVerb`, the Cancel button and
// what the hint says Enter and Esc do on it; `loadVerb`, the same for the yes;
// `loadCaption` and `cancelCaption`, the QRs' captions. `sections`
// ([{heading, lines: [{text, where}], more, wrap}]) are lists under `msg`, escaped here.
// A line never wraps and `more` counts the lines left out, so a door names a few
// and a count: fccFitQuestion scrolls the whole question, QRs included, and a
// scanner can't read a QR that has scrolled away. A list whose lines can be long asks
// to wrap (`wrap: true`; made for Done's question, Derek's C, review of 7e3720f P-3,
// which has drawn colour tiles instead since his second look, so no door sends it
// now): a line that fits is drawn as one row still, and one that doesn't keeps its
// name whole and puts its `where` under it, nothing cut (a touch screen can't read a
// line's title).
// `armAfterMs` (Group 58 review; every question since Group 62.3): the yes button's
// CLICK, and the store's, does nothing until that long after the mount. The question
// can open with its yes under the pointer, and the second click of a double click on
// the button that asked it then answered a question nobody had read (a whole batch
// parked). Left out, it is window.fccQuestionArmMs when a number (the test harnesses
// set 0), else QUESTION_ARM_MS (700, Group 58's double-press figure); a door passes 0
// only with a comment saying why. Cancel never waits, and Enter and the QRs are no
// second click, so they don't wait either.
// A list of every spool, as colour tiles (`tiles: true` on a section; Done's question,
// Derek, 2026-11-03: "display the spools like we did in the audit window ... a vibrant
// list of data where an out of place color might spark a memory"): its lines are
// fccSpoolTileHtml's tiles ({text, detail, where, color, color_direction}), `tone` the
// section's look, and none is left out. The lists sit one above the other, the tiles of
// each in a grid where the question has the room and in one column on a phone. A
// question too tall for the window scrolls its lists alone (.fcc-apc-lists-scroll), so
// its title, words, buttons and QRs stay in view, and only then: a question that fits
// is no scroller (fccFitQuestion's rule). Scrolling, the lists are a stop in the Tab
// order that the arrow and page keys scroll, and Enter there does what the hint says.
// The mid-print change question's own (Group 72, window.askPrintChange; left out, nothing
// changes): `safeFirst`, it opens on the no, and an Enter on no button takes the no, though
// it has a store. It comes by itself, after a move, and can't be asked again, so for a double
// click's time nothing but a scan answers it, its no included: a double click on what the no
// opened over, or a second Enter or Escape, said "Not sure" unread. `icon`, its title's;
// `storeVerb` and `storeCaption`, as the yes's;
// `spools`, each "#42" in its words, its yes and its store drawn as that spool's swatch,
// number and name (fccNameSpools); `pair`, its two lists hold one tile each and stand side
// by side, one above the other on a phone.
const _openMoveConfirms = {};

// --- A QUESTION'S ANSWERS WAIT FOR A DOUBLE CLICK TO PASS (Group 62.3) ---
// How long a question's answers that do something take no click after it opens: the
// second click of a double click on the button that asked it lands within this (Group
// 58's DOUBLE_PRESS_MS). questionArmMs(explicit): a door's own figure, else the test
// harnesses' window.fccQuestionArmMs (0), read as each question opens, else 700.
// armedClick(fn, ms): fn, called only once `ms` have passed since now, except for a click
// the keyboard made (a Space or an Enter on the button, `detail` 0): that is no double
// click's second press, as Group 58's shield reads it (the review of Group 62: a person's
// Space on the answer the question opened on did nothing for 700 ms).
const QUESTION_ARM_MS = 700;
window.QUESTION_ARM_MS = QUESTION_ARM_MS;
const questionArmMs = (explicit) => (typeof explicit === 'number' ? explicit
    : (typeof window.fccQuestionArmMs === 'number' ? window.fccQuestionArmMs : QUESTION_ARM_MS));
window.questionArmMs = questionArmMs;
const armedClick = (fn, ms) => {
    if (!(ms > 0)) return fn;
    const armedAt = Date.now() + ms;
    return (...args) => {
        const e = args[0];
        const byKeyboard = !!e && typeof e === 'object' && e.type === 'click' && e.detail === 0;
        if (byKeyboard || Date.now() >= armedAt) return fn(...args);
        return undefined;
    };
};
window.armedClick = armedClick;

// Whether the mouse itself brought a mouseenter's row under it, by a move or by its wheel. A browser
// says so too when the page moves under a mouse at rest (a toast over a list goes, the arrows scroll
// the list), and the arrows lost their pick to the row under it (Group 71's review). What the wheel
// brings there is the mouse's own until a key is pressed; a toast takes the wheel, and moves nothing.
(() => {
    let at = '', wheeled = false;
    const spot = (e) => `${e.screenX},${e.screenY}`;
    window.fccMouseMoved = (e) => wheeled || spot(e) !== at;
    if (typeof document === 'undefined' || typeof document.addEventListener !== 'function') return;
    const hear = (type, fn) => document.addEventListener(type, fn, { capture: true, passive: true });
    hear('mousemove', (e) => { at = spot(e); });
    hear('mouseover', (e) => { at = at || spot(e); });            // a page that loaded under a mouse at rest
    hear('wheel', (e) => { wheeled = !(e.target.closest && e.target.closest('#toast-container')); });
    hear('keydown', () => { wheeled = false; });
})();

// --- THE SECOND PRESS AFTER A WINDOW CLOSES UNDER THE POINTER (Group 62.3) ---
// window.fccShieldNextPress(): called as a press closes the window it was on (the Print
// Queue's 📄 Send), so the second press of that double click, which would land on
// whatever lay behind the window, reaches nothing: its pointerdown, mousedown,
// pointerup, mouseup, click and dblclick, as Group 58's _shieldPage does for the audit
// (inv_cmd.js). Only while the press that did it is under QUESTION_ARM_MS old, only a
// press within 16 px of it (40 for a finger or a pen), and a click from the keyboard
// is no press; any other press ends the shield.
(() => {
    if (typeof document === 'undefined' || typeof document.addEventListener !== 'function') return;
    let last = null;      // the last primary press: { at, x, y, slop, first: the one whose double click it ends }
    let shield = null;    // the press whose double click's second press reaches nothing
    let eating = 0;
    let pressed = false;  // no key since the last press
    const isSecond = (first, e, now) => !!first && typeof e.clientX === 'number'
        && now - first.at < QUESTION_ARM_MS
        && Math.abs(e.clientX - first.x) <= first.slop && Math.abs(e.clientY - first.y) <= first.slop;
    window.fccLastPress = () => last;      // a toast asks, and marks its own (Group 71.6b)
    window.fccHearFirst('pointerdown', (e) => {
        if (e.button > 0) return;
        const now = Date.now();
        const s = shield;
        shield = null;            // one press: this one, or one elsewhere, ends it
        eating = 0;
        if (isSecond(s, e, now)) {
            shield = s;           // the third of three quick presses too (Group 71's review)
            eating = now;
            e.preventDefault();
            e.stopImmediatePropagation();
            return;
        }
        const first = isSecond(last, e, now) ? last : null;
        last = { at: now, x: e.clientX, y: e.clientY, slop: e.pointerType === 'mouse' ? 16 : 40, first };
        pressed = true;
    });
    ['mousedown', 'pointerup', 'mouseup', 'click', 'dblclick'].forEach((type) => {
        window.fccHearFirst(type, (e) => {
            if (!eating || Date.now() - eating > 2000) return;
            if (type === 'click' && !e.detail) return;      // a key's click: not this press
            if (e.button > 0) return;
            e.preventDefault();
            e.stopImmediatePropagation();
            if (type === 'dblclick') eating = 0;
        });
    });
    // Group 66.10, the check of the review's fixes ([10]): the shield ends QUESTION_ARM_MS
    // after the press, however late the call comes. It restarted the time at the call, so
    // an answer that closed a window 650 ms after its press shielded a person's next click
    // at that spot up to 1.35 s after it: a double click's second press starts under
    // QUESTION_ARM_MS after its first.
    window.fccShieldNextPress = () => {
        const now = Date.now();
        if (last && now - last.at < QUESTION_ARM_MS) shield = Object.assign({}, last);
    };
    // fn as the click of a button that closes the window it is on (a question's answer): a
    // key's click (`detail` 0) is no first press of a double click.
    window.fccClosingClick = (fn) => (e) => {
        if (e && e.detail) window.fccShieldNextPress();
        return fn();
    };
    // A window that goes after a press shields that press by itself, while its click is handled or
    // once FCC has answered: a mountOverlay (its cleanup calls fccClosedByPress), Bootstrap's
    // windows and panels, a SweetAlert2 button. Group 73's review: of 35 windows 23 had a ✕, Close
    // or Cancel that let the second press through (Print Reviews' Close started an audit, Edit
    // Manufacturer's Cancel put Eject mode on), and so did a Save FCC answered in under 700 ms.
    // With a key pressed since, the key is what closes it: a click on a window's words, then an
    // Escape, shields nothing.
    window.fccClosedByPress = () => { if (pressed) window.fccShieldNextPress(); };
    window.fccHearFirst('keydown', (e) => { if (e.isTrusted) pressed = false; });
    window.fccHearFirst('click', (e) => {
        if (e.detail && e.target && e.target.closest && e.target.closest('.swal2-actions button, .swal2-close')) window.fccShieldNextPress();
    });
    ['hide.bs.modal', 'hide.bs.offcanvas'].forEach((type) => document.addEventListener(type, window.fccClosedByPress));
})();

// --- THE SECOND PRESS OF A DOUBLE ENTER (Group 70d.1) ---
// A window opened by a key may hand the keyboard to a button of its own (🖨️ Print, 🖨️ Add N
// labels): the second Enter or Space of a double press on the button that opened it then
// pressed that one, and printed the whole print queue. As it hands the keyboard over, such a
// window asks `window.fccKeyQuietUntil()`: the time (Date.now()) until which a key on that
// button does nothing, QUESTION_ARM_MS after the last Enter or Space anywhere, 0 with none.
// `window.fccQuietKey(e, until)`: whether this keydown is one to hold then (a person's Enter
// or Space, never a scan's), its press stopped.
// `window.fccFocusQuietly(el)`: hands the keyboard to `el` as a window or a question closes (the
// control it was opened from, as a rule); until fccKeyQuietUntil() a person's Enter or Space
// presses nothing while the keyboard is still there, on `el` or on what it was drawn again as.
// The review of Group 70d: the second Enter of a double press on Done, or on a question's
// Cancel, opened the window, or asked the question, again. Group 72's review: a question
// answered by its scan code by a scanner that ends a scan with CR LF gives the keyboard back
// between the two Enters, and the second saved the weight still being typed in its box. A
// character typed since is no double press: the Enter after it is the box's, or a label's.
(() => {
    let last = -Infinity;
    let handed = null;          // { el, until }
    const endsTheScanBefore = (e) => {
        const st = (typeof state !== 'undefined') ? state : window.state;
        return e.key === 'Enter' && !!st && !st.scanBuffer && !!st.lastScanEnterAt
            && Date.now() - st.lastScanEnterAt < 100;
    };
    if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
        document.addEventListener('keydown', (e) => {
            if (e.key !== 'Enter' && e.key !== ' ') {
                if (e.key && e.key.length === 1) handed = null;
                return;
            }
            if (handed) {
                const gone = !handed.el.isConnected;
                if (Date.now() >= handed.until || (!gone && document.activeElement !== handed.el)) handed = null;
                else if (endsTheScanBefore(e) || window.fccQuietKey(e, handed.until)) {
                    e.preventDefault();
                    e.stopImmediatePropagation();
                    return;
                }
            }
            last = Date.now();
        }, true);
    }
    window.fccFocusQuietly = (el) => {
        if (!el || typeof el.focus !== 'function') return;
        handed = { el, until: window.fccKeyQuietUntil() };
        try { el.focus({ preventScroll: true }); } catch (_) { /* noop */ }
    };
    window.fccKeyQuietUntil = () => (Number.isFinite(last) ? last + QUESTION_ARM_MS : 0);
    window.fccQuietKey = (e, until) => {
        if (!e || (e.key !== 'Enter' && e.key !== ' ') || !(Date.now() < until)) return false;
        const scan = e.key === 'Enter' ? (typeof window.enterIsAScan === 'function' && window.enterIsAScan())
            : (typeof window.scanIsArriving === 'function' && window.scanIsArriving());
        if (scan) return false;
        e.preventDefault();
        return true;
    };
})();

// --- A QUESTION HOLDS SCANS WHILE IT IS UP (Group 66) ---
// processScan brings every scan to the open question on top (window._fccOpenMoveQuestion,
// the registry Group 40.3 made for the move questions): the question's own
// `route(text, source)` may take it, a bare CMD:CANCEL calls its `cancel()` (its safe
// answer), and anything else is refused, said in a toast and on the question's `flash`
// line, so a scan never acts behind a question nobody has answered. `question`:
// {title, element, hint, cancel, flash, route?}. Returns release(), which the question
// calls as it closes (a second call does nothing). A question that is a mountOverlay
// (its `element` the overlay's root) is released when the overlay closes by any path
// too, its host window's close included (fcc:overlay-closed).
window.fccHoldScans = (question) => {
    window._fccOpenMoveQuestions = (window._fccOpenMoveQuestions || []).concat([question]);
    window._fccOpenMoveQuestion = question;
    let released = false;
    const release = () => {
        if (released) return;
        released = true;
        document.removeEventListener('fcc:overlay-closed', onClosed);
        const open = (window._fccOpenMoveQuestions || []).filter((q) => q !== question);
        window._fccOpenMoveQuestions = open;
        window._fccOpenMoveQuestion = open.length ? open[open.length - 1] : null;
    };
    const onClosed = (e) => { if (e && e.detail && e.detail.element === question.element) release(); };
    document.addEventListener('fcc:overlay-closed', onClosed);
    return release;
};

// --- A WINDOW WAITING FOR ITS ANSWER HOLDS THE NEXT SCAN (Group 66.10's picture walk) ---
// Derek, 2026-12-06 (walk 9: "Wait for each answer", then "Hold on a refusal"): the
// dashboard's Prusament window said an earlier spool's answer on the next spool's window,
// which read as the spool on screen. A window whose answer is on its way, or whose refusal
// is up, holds the scans: while any hold stands, a scan read waits in the scan queue, in
// the order read (scripts.html's scanFrozen), and goes out once every hold is released. A
// person's press inside the holding window `el` still goes while scans wait
// (personMayPress): it is what frees them. Returns release() (a second call does nothing).
// The walk check (D1): a hold whose window is gone (closed, or replaced by the next spool's
// window, while its answer was on its way) still holds the scans until that answer comes,
// but with nothing on screen they waited unseen, an Enter or a Space on the page did
// nothing, and a click acted at once, ahead of the scans read before it. So while such a
// hold stands the page is dimmed, as a scan being answered dims it (the processing dim's
// layer and look, setProcessing below), its words naming what it waits for
// (`opts.waiting`): under every window, so one that is up (the next spool's) stays usable
// over it, and under the toasts, so the answer's toast is read. It goes once no such hold
// is left. A window removed without its fcc:overlay-closed shows it at the next change.
const _paintScanWaits = () => {
    const waits = (state.scanWaits instanceof Set) ? Array.from(state.scanWaits) : [];
    const gone = waits.filter((w) => !(w && w.el && w.el.isConnected));
    let dim = document.getElementById('fcc-scan-wait-overlay');
    if (!gone.length) {
        if (dim) dim.remove();
        return;
    }
    if (!dim) {
        dim = document.createElement('div');
        dim.id = 'fcc-scan-wait-overlay';
        dim.style.cssText = 'position:fixed; top:0; left:0; width:100%; height:100%;'
            + ' background:rgba(0,0,0,0.5); z-index:9999;';
        document.body.appendChild(dim);
    }
    let label = dim.querySelector('.fcc-scan-wait-label');
    if (!label) {
        label = document.createElement('div');
        label.className = 'fcc-scan-wait-label';
        label.setAttribute('role', 'status');
        label.style.cssText = 'position:absolute; top:50%; left:50%; transform:translate(-50%,-50%);'
            + ' width:max-content; max-width:min(36rem, 90vw); text-align:center;'
            + ' background:#1f3b57; color:#cfe6ff; border:1px solid #5ba7e8; padding:10px 18px;'
            + ' border-radius:18px; font-weight:bold; font-size:1.05rem;';
        dim.appendChild(label);
    }
    label.textContent = '';
    gone.forEach((w) => {
        const line = document.createElement('div');
        line.textContent = (w && w.waiting) || "⏳ Waiting for FCC's answer: the next scan waits for it.";
        label.appendChild(line);
    });
};
window.fccScansWait = (el, opts = {}) => {
    if (!(state.scanWaits instanceof Set)) state.scanWaits = new Set();
    const wait = { el, waiting: (opts && opts.waiting) ? String(opts.waiting) : '' };
    state.scanWaits.add(wait);
    _paintScanWaits();
    let released = false;
    return () => {
        if (released) return;
        released = true;
        if (state.scanWaits instanceof Set) state.scanWaits.delete(wait);
        _paintScanWaits();
    };
};
// A window closing: drawn once the close's own listeners have run (a hold the window frees
// as it closes is gone by then, so nothing flashes).
document.addEventListener('fcc:overlay-closed', () => { Promise.resolve().then(_paintScanWaits); });

// --- A SPOOL AS A COLOUR TILE (Group 58; Derek, 2026-11-03) ---
// The audit panel's look for a spool in a list nobody presses: Done's question and the
// audit's report window. Its swatch (makeSwatchHtml, as the panel's tiles), its name
// (wrapping, never cut: a touch screen can't show a title), a small line (its grams and
// slot), where it is or why it stays in amber, and a tag (a label it needs). Not a
// button. `t`: {text, detail, where, tag, color, color_direction}; `tone`: its colours
// (global.css .fcc-spool-tile[data-tone]: missing, found, extra, trail, stay, failed).
// Every word is escaped here.
const fccSpoolTileHtml = (t, tone = '') => {
    const row = t || {};
    const esc = (s) => String(s == null ? '' : s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    const swatch = (typeof window.makeSwatchHtml === 'function')
        ? window.makeSwatchHtml(row.color, row.color_direction || 'longitudinal', { size: 28, borderColor: '#444' }) : '';
    const line = (cls, text) => (text ? `<span class="${cls}">${esc(text)}</span>` : '');
    return `<div class="fcc-spool-tile"${tone ? ` data-tone="${esc(tone)}"` : ''}>${swatch}`
        + `<span class="fcc-spool-tile-text">${line('fcc-spool-tile-name', row.text)}${line('fcc-spool-tile-detail', row.detail)}`
        + `${line('fcc-spool-tile-where', row.where)}${line('fcc-spool-tile-tag', row.tag)}</span></div>`;
};
window.fccSpoolTileHtml = fccSpoolTileHtml;

// --- A SPOOL NAMED IN A SENTENCE (Group 72; Derek, 2026-12-27) ---
// "We really should include the name and the swatch color as well instead of just only
// referencing the spool id." fccNameSpools(text, spools): `text` (plain words, escaped
// here), each "#42" that `spools` knows ({"42": {name, color, color_direction}}) drawn as
// its swatch, its number and its name, the swatch never on another line than its number.
// `wrap` takes the escaped text first (fccKeepWhole). The Activity Log's twin is
// state.name_spools. fccSpoolRef(item): that entry for a spool as the page holds it (the
// scan buffer's, an answer's `to_buffer`), its name the display without its number and its
// old label's.
const fccNameSpools = (text, spools, { size = 14, edge = '#444', wrap = (s) => s } = {}) => {
    const html = wrap(escHtml(text));
    if (!spools) return html;
    return html.replace(/(^|[^&\w])#(\d+)\b/g, (m, before, id) => {
        const s = spools[id];
        if (!s) return m;
        const swatch = window.makeSwatchHtml(s.color, s.color_direction || 'longitudinal',
            { size, borderColor: edge, marginRight: 5 });
        return `${before}<span class="fcc-spool-ref"><span class="fcc-keep-whole">${swatch}#${id}</span>`
            + `${s.name ? ` ${escHtml(s.name)}` : ''}</span>`;
    });
};
window.fccNameSpools = fccNameSpools;
const fccSpoolRef = (item) => (item ? {
    name: String(item.display_short || item.display || '').replace(/^#\d+\s*/, '').replace(/^\[Legacy: [^\]]*\]\s*/, '').trim(),
    color: item.color, color_direction: item.color_direction,
} : null);
window.fccSpoolRef = fccSpoolRef;

// --- KEEP A BOX ID WHOLE (review, 2026-10-22) ---
// A button label that wraps on a phone may break a line after any hyphen:
// "Just store it in LR-MDB-1 slot 1" read "in LR- / MDB-1 slot / 1" at Extra
// Large. Takes HTML whose text is already escaped (no tags) and wraps each
// hyphenated word ("LR-MDB-1", "PM-DB-XL-L") and each "slot N" in a span that
// doesn't break (global.css .fcc-keep-whole); the label's text is unchanged.
const fccKeepWhole = (html) => String(html == null ? '' : html)
    .replace(/\w+(?:-\w+)+|\bslot \d+/g, (m) => `<span class="fcc-keep-whole">${m}</span>`);
window.fccKeepWhole = fccKeepWhole;
// --- FIT A QUESTION TO THE SCREEN (review, 2026-10-22) ---
// fccFitQuestion(panel): called once a question is drawn, again when its QR
// codes are in (generateSafeQR draws them two frames later, and a QR's column
// is as wide as its card), and on a resize while it is open:
//  - box ids stay whole unless that pushes the question past the screen's
//    sides (a very long id on a 360 px phone at Extra Large): then they break
//    at their hyphens again (.fcc-keep-whole-off);
//  - a question taller than the window scrolls inside itself
//    (.fcc-question-scroll), so its top and bottom are never cut ("Record it as
//    coming from…" was 667 px high on a 360 x 640 phone at Extra Large). Only
//    then: a scroller draws its text without the screen's sub-pixel smoothing
//    (greyscale, not ClearType), so a question that fits keeps it.
//  - a question of tiles (confirmActivePrint's `tiles` sections, .fcc-apc-tiled)
//    scrolls its lists alone instead (.fcc-apc-lists-scroll), its title, words,
//    buttons and QRs in view, while that leaves the lists LISTS_MIN_REM at least
//    (a row of tiles and its heading, or the whole list when shorter); on a window
//    too short for even that (a phone held sideways) the whole question scrolls, as
//    any question does.
const LISTS_MIN_REM = 5;
const _fitQuestionNow = (panel) => {
    if (!panel || !panel.classList || typeof panel.getBoundingClientRect !== 'function') return null;
    const vw = (document.documentElement && document.documentElement.clientWidth) || window.innerWidth || 0;
    const vh = window.innerHeight || 0;
    if (!(vw > 0) || !(vh > 0)) return null;
    let off = false;
    if (typeof panel.querySelector === 'function' && panel.querySelector('.fcc-keep-whole')) {
        panel.classList.remove('fcc-keep-whole-off');
        // A pair's buttons hold spools' names, and their row can outgrow its place inside the padding.
        const names = panel.classList.contains('fcc-apc-pair') ? panel.querySelector('.fcc-apc-btns') : null;
        off = panel.getBoundingClientRect().width > vw + 0.5 || panel.scrollWidth > panel.clientWidth + 1
            || !!(names && names.scrollWidth > names.clientWidth + 1);
        if (off) panel.classList.add('fcc-keep-whole-off');
    }
    panel.classList.remove('fcc-question-scroll');
    const tiled = panel.classList.contains('fcc-apc-tiled');
    if (tiled) panel.classList.remove('fcc-apc-lists-scroll');
    let scroll = panel.getBoundingClientRect().height > vh - 16 + 0.5;
    let lists = false;
    if (scroll && tiled && typeof panel.querySelector === 'function') {
        panel.classList.add('fcc-apc-lists-scroll');
        const box = panel.querySelector('.fcc-apc-sections');
        const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
        lists = !!box && panel.getBoundingClientRect().height <= vh - 16 + 0.5
            && box.clientHeight + 0.5 >= Math.min(LISTS_MIN_REM * rem, box.scrollHeight);
        if (lists) scroll = false;
        else panel.classList.remove('fcc-apc-lists-scroll');
    }
    if (scroll) panel.classList.add('fcc-question-scroll');
    return tiled ? { off, scroll, lists } : { off, scroll };
};
const fccFitQuestion = (panel) => {
    const now = _fitQuestionNow(panel);
    if (typeof requestAnimationFrame === 'function') {
        requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(() => _fitQuestionNow(panel))));
    }
    if (panel && !panel._fccFitOnResize && typeof window.addEventListener === 'function') {
        // Until the question is gone (it leaves with its overlay).
        const onResize = () => {
            if (!panel.isConnected) { window.removeEventListener('resize', onResize); return; }
            _fitQuestionNow(panel);
        };
        panel._fccFitOnResize = onResize;
        window.addEventListener('resize', onResize);
    }
    return now;
};
window.fccFitQuestion = fccFitQuestion;

// Group 55.3 (review, R4-3): the ? button of a question a script draws, for its top right
// corner (.fcc-help-corner in global.css; the panel is position:relative, and the title
// keeps clear of it). Its help is the one help_texts.js gives the question's overlay id,
// as for the ? key (window.fccHelpKeyForOverlayId), so the ? shows exactly where the key
// gives help; '' when that overlay has none. Called when the question opens.
window.fccCornerHelpHtml = (overlayId, what = 'question', place = ' fcc-help-corner') => {
    const key = (window.fccHelpKeyForOverlayId && window.fccHelpKeyForOverlayId(overlayId)) || '';
    if (!key) return '';
    const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    return `<button type="button" class="fcc-help-btn${esc(place)}" data-fcc-help="${esc(key)}" `
        + `title="How this ${esc(what)} works (?)" aria-label="Help: how this ${esc(what)} works">?</button>`;
};
// The same for a window's own header (Group 73): it goes just before the header's ✕, Hide or
// Close, and takes the free space before it, so the two sit together at the header's end.
window.fccHeaderHelpHtml = (overlayId, what = 'window') => window.fccCornerHelpHtml(overlayId, what, ' fcc-help-head');
// Enter on a window's ?, for a window whose own Enter means something wherever the keyboard is
// (a picker's "use this one"): opens the help and returns true. Ask it after the scan check: a
// scan's Enter presses nothing.
window.fccEnterOnHelp = (e) => {
    const ae = document.activeElement;
    const btn = ae && ae.closest ? ae.closest('[data-fcc-help]') : null;
    if (!btn) return false;
    e.preventDefault();
    e.stopPropagation();
    clearScanBuffer();
    btn.click();
    return true;
};

window.confirmActivePrint = ({ activePrint = null, activePrints = [], msg = '', host = null,
                               ids = {}, onConfirm = null, onCancel = null,
                               title = '', onStore = null, storeLabel = '', loadLabel = '',
                               printing = null, noLoad = false, hint = '',
                               cancelLabel = '', cancelVerb = '', loadVerb = '',
                               loadCaption = '', cancelCaption = '', sections = null,
                               armAfterMs = null, keepWhole = false, help = null,
                               safeFirst = false, icon = '', storeVerb = '', storeCaption = '',
                               spools = null, pair = false } = {}) => {
    const esc = (s) => String(s == null ? '' : s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    const overlayId = ids.overlay || 'fcc-active-print-confirm-overlay';
    // Its ? button (Group 55.3): `help`, a help key ('' draws none), else the help
    // help_texts.js gives this overlay's id, so the ? shows where the ? key gives help:
    // the move doors' two overlays, the Printer picker's toolhead question, an audit's
    // Done. Top right, beside a title its padding keeps centered and clear of it.
    const helpKey = help != null ? String(help)
        : ((window.fccHelpKeyForOverlayId && window.fccHelpKeyForOverlayId(overlayId)) || '');
    const helpBtn = helpKey
        ? `<button type="button" class="fcc-help-btn fcc-apc-help" data-fcc-help="${esc(helpKey)}" title="How this question works (?)" aria-label="Help: how this question works">?</button>`
        : '';
    // `keepWhole` (Done's question; Derek's look of 2026-11-04): its title and words keep a
    // place id whole ("SHELF-2-R3", "LR-MDB-1"), as the buttons do, wrapping at spaces.
    const words = (s) => fccNameSpools(s, spools, { size: 15, edge: '#bbb', wrap: keepWhole ? fccKeepWhole : ((x) => x) });
    const btnWords = (s) => fccNameSpools(s, spools, { size: 15, edge: '#333', wrap: fccKeepWhole });
    const threeWay = !!title;
    const noVerb = (threeWay && cancelVerb) || 'cancels';
    const lists = (threeWay && Array.isArray(sections)) ? sections : [];
    // A question whose lists are tiles (Done's): see `tiles` above.
    const tiled = lists.some(s => s && s.tiles);
    const tileSectionHtml = ({ heading = '', lines = [], tone = '' }) => '<div class="fcc-apc-section fcc-apc-section-tiles">'
        + `<div class="fcc-apc-section-head">${esc(heading)}</div>`
        + `<div class="fcc-spool-tiles">${lines.map(l => fccSpoolTileHtml(l, tone)).join('')}</div></div>`;
    const lineSectionHtml = ({ heading = '', lines = [], more = 0, wrap = false }) => `<div class="fcc-apc-section${wrap ? ' fcc-apc-section-wrap' : ''}">`
        + `<div class="fcc-apc-section-head">${esc(heading)}</div>`
        + lines.map(({ text = '', where = '' }) => `<div class="fcc-apc-line" title="${esc(where ? `${text} · ${where}` : text)}">`
            + `<span class="fcc-apc-line-text">${esc(text)}</span>`
            + `${where ? `<span class="fcc-apc-line-where">${esc(where)}</span>` : ''}</div>`).join('')
        + `${more > 0 ? `<div class="fcc-apc-more">and ${esc(more)} more</div>` : ''}</div>`;
    const sectionHtml = (s) => ((s && s.tiles) ? tileSectionHtml(s) : lineSectionHtml(s || {}));
    // Tiled, the lists are one region that scrolls when the question doesn't fit
    // (fccFitQuestion), and then a keyboard stop (`tabindex`; Tab reaches it only then).
    const listsHtml = !lists.length ? ''
        : (tiled ? '<div class="fcc-apc-sections fcc-apc-sections-tiles" tabindex="0" role="region" aria-label="The spools this question names">'
            : '<div class="fcc-apc-sections">') + `${lists.map(sectionHtml).join('')}</div>`;
    // Two lists sit side by side where the window has the room, so the height a
    // question takes is one list's, and its QRs stay in view. Tiles take the wide
    // window for more than two of them: three to a row on a laptop.
    const tileCount = tiled ? lists.reduce((n, s) => n + ((s && Array.isArray(s.lines)) ? s.lines.length : 0), 0) : 0;
    const width = lists.length
        ? `width:min(${pair ? 44 : ((lists.length > 1 || tileCount > 2) ? 50 : 35)}rem, calc(100vw - 16px)); box-sizing:border-box;`
        : `max-width:${threeWay ? 35 : 30}rem;`;
    const first = activePrint || (Array.isArray(activePrints) && activePrints[0]) || {};
    const isPrinting = printing != null ? !!printing
        : !!(activePrint || (Array.isArray(activePrints) && activePrints.length));
    const hasStore = threeWay && typeof onStore === 'function';
    // A three-way question whose answer can't load (a slot that now feeds no
    // toolhead, 40.3's feed_changed) offers only the store and Cancel.
    const hasLoad = !(threeWay && noLoad && hasStore);
    const idAttr = (id) => (id ? `id="${esc(id)}" ` : '');
    const border = (!threeWay || isPrinting) ? '#ff8800' : '#0dcaf0';
    const header = threeWay
        ? `${icon || (isPrinting ? '⚠️' : '🔁')} ${words(title)}`
        : `⚠️ ${esc(first.printer_name || 'A printer')} is ${esc(first.state || 'PRINTING')}`;
    const bodyText = threeWay ? msg : (msg || 'Moving a spool now will disrupt the print. Continue?');
    const buttons = threeWay
        ? (hasLoad ? `<button type="button" ${idAttr(ids.yes)}class="btn btn-warning btn-sm fcc-apc-yes" style="min-width:120px;">${btnWords(loadLabel || 'Load it instead')}</button>` : '')
          + (hasStore ? `<button type="button" ${idAttr(ids.store)}class="btn btn-info btn-sm fcc-apc-store" style="min-width:120px;">${btnWords(storeLabel || 'Just store it')}</button>` : '')
          + `<button type="button" ${idAttr(ids.no)}class="btn btn-secondary btn-sm fcc-apc-no" style="min-width:100px;">${esc(cancelLabel || 'Cancel')}</button>`
        : `<button type="button" ${idAttr(ids.yes)}class="btn btn-warning btn-sm fcc-apc-yes" style="min-width:120px;">Continue Anyway</button>
                <button type="button" ${idAttr(ids.no)}class="btn btn-secondary btn-sm fcc-apc-no" style="min-width:120px;">Cancel</button>`;
    // The yes / no (a printer is printing) opens on Cancel (Derek, 2026-10-29:
    // "I don't want an accidental double press to mess things up"), as the
    // three-way opens on its safe answer: Continue Anyway takes a deliberate
    // Tab or click.
    // What Enter does on no button, and on the lists: the store, else the no.
    const enterStores = hasStore && !safeFirst;
    const otherVerb = enterStores ? (storeVerb || 'stores it') : noVerb;
    const hintWords = (does) => ((safeFirst && does === noVerb) ? `Enter or Esc ${noVerb}` : `Enter ${does} · Esc ${noVerb}`);
    const extras = `<div class="fcc-apc-hint" style="font-size:var(--fcc-fs-small); color:#ccc; margin-top:8px;">${esc(hintWords(otherVerb))}</div>`;
    // Why a scan did nothing, said on the question itself: the toast layer (z 11000)
    // sits under it. Both forms hold scans off (Group 62.2).
    const status = `<div class="fcc-apc-status" role="alert" style="display:none; margin-bottom:10px; padding:6px 10px; border-radius:6px; background:#4a3200; color:#ffd27a; border:1px solid #ffb74d; font-weight:bold; text-align:left;"></div>`;
    const content = `
        <div class="fcc-apc-panel${tiled ? ' fcc-apc-tiled' : ''}${pair ? ' fcc-apc-pair' : ''}" style="background:#1e1e1e; color:#fff; border:2px solid ${border}; border-radius:8px; padding:20px min(24px, 4vw); ${width} text-align:center;${helpKey ? ' position:relative;' : ''}">${helpBtn}
            <div class="fcc-apc-title" style="font-size:1.2em; font-weight:bold; margin-bottom:8px;${helpKey ? ' padding:0 2.5rem;' : ''}">${header}</div>
            <div class="fcc-apc-msg" style="color:#ffc; margin-bottom:14px;${threeWay ? ' text-align:left;' : ''}">${words(bodyText)}</div>${listsHtml}
            ${status}
            <div class="fcc-apc-btns" style="display:flex; gap:10px; justify-content:center;${threeWay ? ' flex-wrap:wrap;' : ''}">${buttons}</div>
            ${extras}
        </div>`;
    let handle = null;
    let qrSession = null;
    let settled = false;
    let hostOff = null;
    let question = null;
    let statusTimer = null;
    let superseded = null;
    let keysOff = null;
    const hadKeys = [];
    const armMs = questionArmMs(armAfterMs);
    const answersFrom = safeFirst ? Date.now() + armMs : 0;
    const tooSoon = () => Date.now() < answersFrom;
    const cleanup = () => {
        if (qrSession) { try { qrSession.cleanup(); } catch (_) { /* noop */ } qrSession = null; }
        if (handle) { try { handle.cleanup(); } catch (_) { /* noop */ } handle = null; }
        // The keyboard goes back to what had it last and is still in sight, a box in the window
        // under it as a rule: left on the page, a weight typed next went out as a scan (Group 72's
        // review). Not the ⌨️ list this question's own help opened: it is hidden by now.
        if (!document.activeElement || document.activeElement === document.body) {
            const back = hadKeys.reverse().find((el) => el.isConnected && !(el.getClientRects && !el.getClientRects().length));
            if (back) window.fccFocusQuietly(back);
        }
        hadKeys.length = 0;
        if (hostOff) { try { hostOff(); } catch (_) { /* noop */ } hostOff = null; }
        if (keysOff) { keysOff(); keysOff = null; }
        if (question) {
            // Scans are held off while ANY question is open (Group 40.3 fix
            // check, W3): answering the newer of two let a scan start a move
            // behind the older one.
            const open = (window._fccOpenMoveQuestions || []).filter(q => q !== question);
            window._fccOpenMoveQuestions = open;
            if (window._fccOpenMoveQuestion === question) {
                window._fccOpenMoveQuestion = open.length ? open[open.length - 1] : null;
            }
        }
        if (superseded && _openMoveConfirms[overlayId] === superseded) delete _openMoveConfirms[overlayId];
        clearTimeout(statusTimer);
    };
    // Once only: a double click, or a click racing a scan, must not move twice.
    const settle = (fn) => () => { if (settled) return; settled = true; cleanup(); if (fn) fn(); };
    const yes = settle(onConfirm);
    const store = settle(onStore);
    const no = settle(onCancel);
    superseded = () => {
        if (settled) return;
        settled = true;
        cleanup();
        // Logged here, whatever the caller (Group 40.3 fix check, W5: a
        // replaced yes / no left no trace); never toasted as "Cancelled".
        const said = threeWay ? title : `${first.printer_name || 'A printer'} is ${first.state || 'PRINTING'}`;
        if (window.logClientEvent) window.logClientEvent(
            `ℹ️ "${escHtml(said)}" was replaced by another question — nothing moved`, 'INFO');
        if (onCancel) onCancel({ superseded: true });
    };
    const prior = _openMoveConfirms[overlayId];
    if (prior) prior();
    if (document.activeElement && document.activeElement !== document.body) hadKeys.push(document.activeElement);
    handle = window.mountOverlay({
        id: overlayId,
        content,
        tier: 'confirm',
        host: host || undefined,
        initialFocus: enterStores ? '.fcc-apc-store' : '.fcc-apc-no',
        // A held Escape that closed what was over it never answers one that came by itself.
        onEscape: (e) => { if (!tooSoon() && !(safeFirst && e && e.repeat)) no(); },
        // own-tab: onKeys below cycles Tab (and ← / →) in the question's own order: its
        // buttons, and the tiles' lists only while they scroll, never its ? button.
        trapTab: false,
    });
    _openMoveConfirms[overlayId] = superseded;
    const ov = handle.element;
    const yesBtn = hasLoad ? ov.querySelector('.fcc-apc-yes') : null;
    const storeBtn = hasStore ? ov.querySelector('.fcc-apc-store') : null;
    const noBtn = ov.querySelector('.fcc-apc-no');
    // Tiled lists that scroll (fccFitQuestion's .fcc-apc-lists-scroll): a keyboard stop.
    const listsEl = tiled ? ov.querySelector('.fcc-apc-sections') : null;
    const listsScroll = () => !!(listsEl && handle && handle.panel && handle.panel.classList
        && handle.panel.classList.contains('fcc-apc-lists-scroll'));
    // The yes and the store take no click until a double click on the button that
    // asked has passed (Group 62.3); Cancel takes one at once, but for `safeFirst`.
    const taken = (fn, ms) => { const take = armedClick(window.fccClosingClick(fn), ms); return (e) => { if (!tooSoon()) take(e); }; };
    if (yesBtn) yesBtn.onclick = taken(yes, armMs);
    if (storeBtn) storeBtn.onclick = taken(store, armMs);
    if (noBtn) noBtn.onclick = taken(no, 0);
    // The hint says what Enter does on the button that has the focus (Group 50
    // review: "Enter cancels" stayed up with the focus on Continue Anyway).
    const hintEl = ov.querySelector('.fcc-apc-hint');
    if (hintEl) {
        // `focus` in the capture phase: mountOverlay's focus guard stops focusin
        // at the document, before it reaches anything inside the overlay.
        ov.addEventListener('focus', (e) => {
            // What had it last: a prompt opened in the same breath takes it a tick after this
            // question is put on the page.
            if (e.relatedTarget && !ov.contains(e.relatedTarget)) hadKeys.push(e.relatedTarget);
            const does = e.target === yesBtn ? (threeWay ? (loadVerb || 'loads it') : 'continues')
                : (e.target === storeBtn ? (storeVerb || 'stores it') : (e.target === noBtn ? noVerb
                    : (listsEl && e.target === listsEl ? otherVerb : '')));
            if (does) hintEl.textContent = hintWords(does);
        }, true);
        // The focus leaving the question (a click on its words, or the ⌨️ list opening
        // over it): Enter then does what it does on no button, and the hint says so
        // (Group 62.4: it went on saying "Enter continues").
        ov.addEventListener('focusout', (e) => {
            if (e.relatedTarget && ov.contains(e.relatedTarget)) return;
            hintEl.textContent = hintWords(otherVerb);
        });
    }
    // mountOverlay removes the DOM when the host closes; the answer must close
    // too, or its QR session stays armed and a late CMD:CONFIRM still moves.
    if (host && typeof host.addEventListener === 'function') {
        const onHostGone = () => no();
        host.addEventListener('hidden.bs.modal', onHostGone);
        host.addEventListener('hidden.bs.offcanvas', onHostGone);
        hostOff = () => {
            host.removeEventListener('hidden.bs.modal', onHostGone);
            host.removeEventListener('hidden.bs.offcanvas', onHostGone);
        };
    }
    const helpEl = helpKey ? ov.querySelector('.fcc-apc-help') : null;
    // Heard on the document while the question is on top and the ⌨️ list is down
    // (Group 62.4). On its own overlay they went dead after a click on its words or its
    // background, which moves the focus to the page, while the hint still said what
    // Enter does; only Escape (mountOverlay's) and the mouse answered it, and Tab
    // walked the page behind it (Done's question too).
    const onKeys = (e) => {
        if (window.isTopOverlay && !window.isTopOverlay(ov)) return;
        if (window.fccShortcutsUp && window.fccShortcutsUp()) return;
        if (e.key === 'Enter') {
            // A scan in flight owns this Enter: it terminates the scan (a
            // "Scan to Cancel" QR must never perform the CONFIRM). So does a
            // slower scanner's buffered payload: its Enter used to answer the
            // focused button, and in the three-way that is "Just store it".
            // enterIsAScan, the dialogs' one rule: a ':' alone (what this
            // asked) let a slower scanner's bare-number label ("57") through
            // (Group 57 review, round 4).
            if (enterIsAScan()) return;
            if (tooSoon()) { e.preventDefault(); e.stopPropagation(); clearScanBuffer(); return; }
            const ae = document.activeElement;
            // On the ? button, Enter opens the help: it never stores or cancels.
            if (helpEl && ae === helpEl) {
                e.preventDefault(); e.stopPropagation();
                clearScanBuffer();
                helpEl.click();
                return;
            }
            // A person's Enter: a key they left in the scan buffer goes with
            // it, so it can't start the next scan (Group 57 review, round 5).
            if (threeWay) {
                e.preventDefault(); e.stopPropagation();
                clearScanBuffer();
                if (yesBtn && ae === yesBtn) yes();
                else if (storeBtn && ae === storeBtn) store();
                else if (ae === noBtn) no();
                else if (enterStores) store();
                else no();
                return;
            }
            // The yes / no: Continue Anyway only on its own button. Anywhere else
            // (Cancel, or no button after a click away) Enter cancels, as the hint says.
            e.preventDefault(); e.stopPropagation(); clearScanBuffer();
            if (yesBtn && ae === yesBtn) yes();
            else no();
            return;
        }
        const arrow = threeWay && (e.key === 'ArrowLeft' || e.key === 'ArrowRight');
        if ((e.key === 'Tab' && !e.ctrlKey && !e.altKey && !e.metaKey) || arrow) {
            // Tab reaches the tiles' lists while they scroll (their arrow and page keys
            // scroll them); ← and → go between the buttons. From anywhere outside
            // them, Tab comes back to the first (Shift+Tab, the last).
            const order = ((e.key === 'Tab' && listsScroll()) ? [listsEl] : []).concat([yesBtn, storeBtn, noBtn].filter(Boolean));
            const back = e.key === 'ArrowLeft' || (e.key === 'Tab' && e.shiftKey);
            const idx = order.indexOf(document.activeElement);
            const next = idx === -1 ? (back ? order.length - 1 : 0)
                : (idx + (back ? order.length - 1 : 1)) % order.length;
            e.preventDefault(); e.stopPropagation();
            order[next].focus();
        }
    };
    document.addEventListener('keydown', onKeys, true);
    keysOff = () => document.removeEventListener('keydown', onKeys, true);
    if (window.attachConfirmQRs) {
        // Under the buttons, each QR centred under its own button (Derek,
        // 2026-10-22; `alignTo`, the buttons' row, else the dialog PANEL as
        // before, which stacks the row below them).
        // A three-way with no Load (it can only store) scans its store as the
        // CONFIRM QR, so there are never two cancel codes.
        // Each QR takes the colour of the button it stands for (Derek,
        // 2026-10-21): Continue Anyway / Load it instead are amber
        // (btn-warning), Just store it cyan (btn-info), Cancel grey.
        const theme = isPrinting ? 'warning' : 'info';
        const alignTo = ov.querySelector('.fcc-apc-btns');
        qrSession = window.attachConfirmQRs(!threeWay
            ? { host: handle.panel, alignTo, onConfirm: yes, onCancel: no, theme: 'warning',
                confirmTone: 'warning', cancelTone: 'secondary' }
            : hasLoad
                ? { host: handle.panel, alignTo, onConfirm: yes, onCancel: no, onStore: hasStore ? store : undefined,
                    confirmLabel: loadCaption || 'Scan to Load', storeLabel: storeCaption || 'Scan to Store',
                    cancelLabel: cancelCaption || 'Scan to Cancel', theme,
                    confirmTone: 'warning', storeTone: 'info', cancelTone: 'secondary' }
                : { host: handle.panel, alignTo, onConfirm: store, onCancel: no,
                    confirmLabel: 'Scan to Store', cancelLabel: cancelCaption || 'Scan to Cancel', theme,
                    confirmTone: 'info', cancelTone: 'secondary' });
    }
    // Fitted to the screen: box ids whole where they fit, and a question
    // taller than the window scrolls inside itself.
    fccFitQuestion(handle.panel);
    {
        // The question on screen: processScan holds off every other scan until
        // it is answered (a second slot label used to start a second move
        // behind the dialog). The status line says why a scan did nothing:
        // the toast layer (z 11000) sits under this dialog. The yes / no too
        // (Group 62.2): it held off nothing, and a bare CMD:CANCEL reached no
        // handler (with the audit panel hidden it went on and ended the audit).
        // What a held-off scan is told (processScan): the buttons on screen
        // (Group 40 review, BD-6: a question with no store said "Just store it").
        const said = threeWay
            ? [hasLoad ? (loadLabel || 'Load it instead') : '', hasStore ? 'Just store it' : '', cancelLabel || 'Cancel']
                .filter(Boolean)
            : ['Continue Anyway', 'Cancel'];
        question = {
            title: threeWay ? title : `${first.printer_name || 'A printer'} is ${first.state || 'PRINTING'}`,
            hint: hint || `Answer the question on screen first: ${said.slice(0, -1).join(', ')}`
                + `${said.length > 2 ? ',' : ''} or ${said[said.length - 1]}`,
            // processScan drops a hold-off whose dialog is no longer on the page.
            element: ov,
            cancel: () => no(),
            flash: (text) => {
                const line = ov.querySelector('.fcc-apc-status');
                if (!line) return;
                line.textContent = text;
                line.style.display = 'block';
                clearTimeout(statusTimer);
                statusTimer = setTimeout(() => { line.style.display = 'none'; }, 7000);
            },
        };
        window._fccOpenMoveQuestions = (window._fccOpenMoveQuestions || []).concat([question]);
        window._fccOpenMoveQuestion = question;
    }
    return { close: no };
};

// --- HEAD-LOAD CONFIRM (Group 40.3, Derek's D2.2 / D2.3) ---
// A server answer about loading a bound box slot's toolhead, shown as the
// three-way above: `head_fed` (that head already runs a spool from somewhere
// else, printing or not; e.g. XL-1 running off a PolyDryer while LR-MDB-1 slot 1
// is prepped for later), a printing answer that can store (`can_store`), or a
// slot that changed its feed while the user decided (`feed_changed`). The
// title and body are the server's; the store button names the slot the
// question was about. `box` / `slot`: the door's own, for an answer that names
// neither.
window.confirmHeadLoad = ({ answer = {}, box = '', slot = '', host = null, ids = {},
                            onLoad = null, onStore = null, onCancel = null } = {}) => {
    const a = answer || {};
    const fed = (Array.isArray(a.fed_heads) && a.fed_heads[0]) || null;
    const feedsEntry = (Array.isArray(a.active_prints) ? a.active_prints : []).find(p => p && p.role === 'feeds') || null;
    const head = (fed && fed.toolhead) || (feedsEntry && feedsEntry.toolhead)
        || (typeof a.feed === 'string' ? a.feed : '');
    const spools = Array.isArray(a.spools) ? a.spools : [];
    const sid = spools.length ? spools[spools.length - 1] : (a.moved != null ? a.moved : null);
    const what = sid != null ? `#${sid}` : 'the spool';
    const title = a.title || (head ? `Load ${what} onto ${head}?` : `Load ${what}?`);
    const body = a.body || String(a.msg || '').replace(/\s*Continue\?\s*$/, '');
    const storeBox = (fed && fed.box) || a.target || box || a.location || '';
    const storeSlot = (fed && fed.slot) || a.target_slot || slot || a.slot || '';
    const where = (storeSlot !== '' && storeSlot != null) ? `${storeBox} slot ${storeSlot}` : storeBox;
    return window.confirmActivePrint({
        title, msg: body, host, ids,
        activePrints: Array.isArray(a.active_prints) ? a.active_prints : [],
        // The server's own word (Group 40.3 review, C4): a printing head the
        // caller already confirmed is not in active_prints, yet the body says
        // the XL is printing.
        printing: typeof a.printing === 'boolean' ? a.printing
            : (Array.isArray(a.active_prints) && a.active_prints.length > 0),
        loadLabel: 'Load it instead', onConfirm: onLoad,
        storeLabel: `Just store it in ${where}`,
        onStore: (a.can_store === true && typeof onStore === 'function') ? onStore : null,
        noLoad: a.can_load === false,
        onCancel,
    });
};

// --- MOVE QUESTIONS: what kind, and what a door sends back (Group 40.3) ---
// moveConfirmKind(answer): null (not a question), 'head_load' (the three-way:
// head_fed / feed_changed, or a printing answer that can store), 'active_print'
// (the yes / no; a missing confirm_type is still one, as every answer was
// before 40.0c) or 'unknown' (never shown as an invented printing yes / no).
window.moveConfirmKind = (answer) => {
    const a = answer || {};
    const asking = a.status === 'requires_confirm' || /_requires_confirm$/.test(String(a.action || ''));
    if (!asking) return null;
    const type = (a.confirm_type == null || a.confirm_type === '') ? 'active_print' : String(a.confirm_type);
    if (type === 'head_fed' || type === 'feed_changed') return 'head_load';
    if (type === 'active_print') return a.can_store === true ? 'head_load' : 'active_print';
    return 'unknown';
};

// buildMoveReplay(door, original, answer, choice, prior) -> {body, prior}: the
// request a door sends after the user answered `answer`, from the request it
// first sent (`original`) and what earlier rounds confirmed (`prior`). Pure.
//   door:   'slot_scan' (identify_scan: the slot is in `text`), 'smart_move'
//           (`spools` + `slot`) or 'manage_add' (`spool_id` + `slot`).
//   choice: 'load' (Load it instead, or the yes / no's Yes) or 'store'.
// Load it instead adds every confirm key so far (`confirmed_fed_heads`) and
// every printing head so far (`confirmed_toolheads`). Just store it sends
// `auto_deploy: false`, and confirms only the printing heads it does NOT load
// (a spool leaving a printing head still asks about that head); a store stays
// a store in later rounds. Both send `expected_feed` (what the slot fed when
// the user decided: a slot re-pointed meanwhile is asked about again), the slot
// the engine picked for a slotless move (`picked_slot`: kept only while still
// free, never an Overwrite), and the spools the question named, never a
// re-read of a buffer that may have changed.
window.buildMoveReplay = (door, original, answer, choice, prior = {}) => {
    const a = answer || {};
    const p = prior || {};
    const store = choice === 'store' || !!p.store;
    const fedKeys = store ? (Array.isArray(p.fedKeys) ? p.fedKeys.slice() : [])
        : window.unionConfirmFedHeads(p.fedKeys, a);
    const prints = Array.isArray(a.active_prints) ? a.active_prints : [];
    const heads = store
        ? window.unionConfirmHeads(p.heads, { active_prints: prints.filter(x => x && x.role !== 'feeds') })
        : window.unionConfirmHeads(p.heads, a);
    const body = Object.assign({}, original || {}, { confirmed_toolheads: heads, confirmed_fed_heads: fedKeys });
    if (store) body.auto_deploy = false;
    let feed = null;
    if (typeof a.feed === 'string') feed = a.feed;
    else {
        const fed = (Array.isArray(a.fed_heads) && a.fed_heads[0]) || null;
        const feedsEntry = prints.find(x => x && x.role === 'feeds') || null;
        feed = (fed && fed.toolhead) || (feedsEntry && feedsEntry.toolhead) || (p.expectedFeed != null ? p.expectedFeed : null);
    }
    if (feed != null) body.expected_feed = String(feed).toUpperCase();
    const o = original || {};
    const noSlot = o.slot == null || String(o.slot).trim() === '';
    let picked = p.pickedSlot != null ? p.pickedSlot : null;
    if (a.slot_picked === true || (a.slot_picked === undefined && door !== 'slot_scan' && noSlot)) {
        if (a.target_slot != null && a.target_slot !== '') picked = String(a.target_slot);
    }
    if (door !== 'slot_scan' && picked != null) body.picked_slot = picked;
    const spools = Array.isArray(a.spools) ? a.spools : [];
    if (door === 'slot_scan') {
        const sid = a.moved != null ? a.moved : (spools.length ? spools[spools.length - 1] : null);
        if (sid != null) body.spool_id = sid;
    } else if (door === 'smart_move' && spools.length) {
        body.spools = spools.slice();
    }
    // The heads a moving spool leaves, as every round named them, for the store
    // toast (window.storeToastTail): the answer's `leaving` (printing or not),
    // and a printing answer's 'source' heads.
    const sources = Array.from(new Set([].concat(
        Array.isArray(p.sources) ? p.sources : [],
        (Array.isArray(a.leaving) ? a.leaving : []).map(x => String(x || '').toUpperCase()).filter(Boolean),
        prints.filter(x => x && x.role === 'source').map(x => String(x.toolhead || '').toUpperCase()).filter(Boolean))));
    return { body, prior: { heads, fedKeys, store, expectedFeed: feed, pickedSlot: picked, sources } };
};

// The end of a "Just store it" toast (Group 40.3 review, B4): " — XL-1 left as it
// was", unless the stored spool came off that very head (a spool on XL-1 scanned
// into the slot that feeds XL-1, mid-print), where it says " — taken off XL-1".
// '' when the question named no head. `prior`: a buildMoveReplay prior.
window.storeToastTail = (prior) => {
    const p = prior || {};
    const head = p.expectedFeed ? String(p.expectedFeed).toUpperCase() : '';
    if (!head) return '';
    return (Array.isArray(p.sources) && p.sources.includes(head)) ? ` — taken off ${head}` : ` — ${head} left as it was`;
};

// --- THE SAME-SLOT SWAP'S OLD SPOOL (Group 40; Derek, 2026-10-15) ---
// A move that filled a box slot whose own spool was running on the slot's head
// took that spool off the head into the scan buffer: it is in your hand (Derek
// swaps a slot once its spool has run out, so it usually needs zeroing). So does
// a slot's stored spool the user chose to Swap out (Swap option C). The server
// put it at the END of its buffer replica, filed back in Spoolman where it sat
// before that slot (else Unassigned), and names it in the answer's `to_buffer`
// (a slot scan's own `smart_move` too). This
// page adds it to its buffer as well, behind the spools already waiting (its
// next save replaces the replica whole, so the server's copy alone would be
// lost), and toasts it in short arrows. Every door that can complete a move
// calls it with the answer. A door that edits the buffer itself passes
// {render: false} and renders ONCE after both edits: two saves in a row can
// reach the server out of order, and the one without this spool would win.
// {toast: false} leaves the toast to window.toastIntoBuffer(items). Returns the
// entries it was told about.
// Swap option C (Derek, 2026-10-15): a spool swapped out of a slot is also filed
// back where it sat before that slot (`filed_to`: "CR-CT-2-R1", "LR-MDB-2 slot 1";
// none when FCC had no record, so it is Unassigned), and the toast says where.
window.toastIntoBuffer = (items) => {
    (items || []).forEach(i => {
        const notes = [];
        if (i && i.off_head) notes.push(`taken off ${i.off_head}`);
        if (i && i.filed_to) notes.push(`filed back in ${i.filed_to}`);
        const tail = notes.length ? ` (${notes.join('; ')})` : '';
        if (i && typeof showToast === 'function') showToast(`✋ #${i.id} → your buffer${tail}`, 'info', 5000,
            { [i.id]: fccSpoolRef(i) });
    });
};
// --- A SPOOL UN-ARCHIVED TO LOAD IT (Derek, 2026-10-20) ---
// Spools are archived when they hit 0 g, rarely by hand, so one whose record
// still has filament on it and is being loaded onto a head physically has
// filament: the move engine un-archives it in the head write and names it in
// the answer's `unarchived` ([{id, left_g, head}]; on `smart_move` for a slot
// scan and Quick-Swap, on `location_result` for the wizard). One at 0 g is
// refused instead. One 7 s warning per spool, once per answer: takeIntoBuffer
// calls this, so every door that completes a move warns (the Quick-Swap tap,
// which takes nothing into the buffer, calls it itself). Returns the list.
window.noteUnarchived = (answer) => {
    const a = answer || {};
    if (a.__fccUnarchivedNoted) return [];
    const list = [a.unarchived, (a.smart_move || {}).unarchived, (a.location_result || {}).unarchived]
        .find(Array.isArray) || [];
    if (!list.length) return [];
    try { a.__fccUnarchivedNoted = true; } catch (e) { /* a frozen answer */ }
    list.forEach(u => {
        if (!u || u.id == null || typeof showToast !== 'function') return;
        const left = Number(u.left_g);
        const grams = Number.isFinite(left) ? ` with ${Math.round(left)} g left on its record` : '';
        showToast(`⚠️ #${u.id} was archived${grams}: FCC un-archived it to load it onto ${u.head || 'the toolhead'}. `
            + `Weigh it if that's off.`, 'warning', 7000);
    });
    return list;
};
// --- A SPOOL FILED STILL ARCHIVED (the check of Group 69's review fixes, W2) ---
// A spool written off at Unknown (or archived there) that turned up is filed where
// it goes still archived: a move is no refill. The engine names each in
// `still_archived` ([{id, place}]); one 7 s warning per spool, once per answer, from
// takeIntoBuffer as noteUnarchived's. Returns the list.
window.noteStillArchived = (answer) => {
    const a = answer || {};
    if (a.__fccStillArchivedNoted) return [];
    const list = [a.still_archived, (a.smart_move || {}).still_archived, (a.location_result || {}).still_archived]
        .find(Array.isArray) || [];
    if (!list.length) return [];
    try { a.__fccStillArchivedNoted = true; } catch (e) { /* a frozen answer */ }
    list.forEach(u => {
        if (!u || u.id == null || typeof showToast !== 'function') return;
        const place = u.place || 'its new place';
        showToast(`⚠️ #${u.id} is archived: it is filed in ${place} but stays archived, out of ${place}'s list `
            + `and out of stock. Weigh it to bring it back.`, 'warning', 7000);
    });
    return list;
};
// --- A SPOOL CHANGED IN THE MIDDLE OF A PRINT (Group 72; Derek, 2026-12-27) ---
// A move that put a spool on a toolhead while its printer was in the middle of a print
// names the change in its answer's `print_changes` (logic._note_print_change). Right after
// the move FCC asks what it means for the print: the old spool came off there, or FCC's
// record was wrong and the new one was on all along. The answers go on the running print
// (POST /api/print_change), which then needs no review. The move is made, so the question
// has no Cancel: Not sure, Enter and Escape leave it for the print's review, as closing the
// page does.
// askPrintChange(answer): takeIntoBuffer calls it, so every door that completes a move
// asks, and the Quick-Swap tap calls it itself. Each change is asked once (its `key`),
// oldest first, one at a time, and only while no other question is up and no picker loop is
// placing the next spool. Returns the changes it will ask about.
const _changesSeen = new Set();
const _changesToAsk = [];
let _changeTimer = null;
let _answersOut = 0;        // answers on their way: what FCC says of one ran out unseen under the next question
const _questionIsUp = () => _answersOut > 0 || (window._fccOpenMoveQuestions || []).some((q) => q && !(q.element && q.element.isConnected === false))
    || !!(window.isSlotPickerOpen && window.isSlotPickerOpen())
    || !!(window.fccPlacingSpools && window.fccPlacingSpools())
    || ['confirmModal', 'safetyModal', 'actionModal'].some((id) => {
        const el = document.getElementById(id);
        return !!(el && el.classList && el.classList.contains('show'));
    });
// Nor while somebody types, or a scan is on its way: the rest of it went to the question, and
// a box in the window under it kept half a label, or 81 of a reading of 812 (Group 72's review).
// Typed by hand is a second or two between two keys; a reading in a weight box waits for its
// Enter, twenty seconds at most. An Enter ends what was typed, a scan's too; in a note it is a
// new line.
let _charAt = -Infinity;        // the last character since an Enter
const _beingTyped = () => {
    if (scanIsArriving()) return true;
    const box = document.activeElement;
    const inBox = !!box && /^(INPUT|TEXTAREA)$/.test(box.tagName || '');
    const reading = inBox && !!(box.classList && box.classList.contains('fcc-weight-box')) && String(box.value || '').trim() !== '';
    return Date.now() - _charAt < (reading ? 20000 : inBox ? 2000 : 300);
};
if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
    document.addEventListener('keydown', (e) => {
        if (!e || !e.key || e.ctrlKey || e.altKey || e.metaKey) return;
        const line = e.key === 'Enter' && !!e.target && e.target.tagName === 'TEXTAREA';
        if (e.key === 'Enter' && !line) _charAt = -Infinity;
        else if (line || e.key.length === 1) _charAt = Date.now();
    }, true);
}
const _askNextChange = () => {
    _changeTimer = null;
    const free = !_questionIsUp() && !_beingTyped();
    const next = (_changesToAsk.length && free) ? _changesToAsk.shift() : null;
    if (_changesToAsk.length) _changeTimer = setTimeout(_askNextChange, 250);
    if (next) _askChange(next);
};
// Whether that question is up, waits its turn, or its answer is on its way (a weigh question,
// inv_details.js, opened behind it and took the next scan unseen).
window.fccPrintChangeWaits = () => !!(_changesToAsk.length || _answersOut
    || (window._fccOpenMoveQuestions || []).some((q) => q && q.element && q.element.isConnected !== false
        && q.element.id === 'fcc-print-change-question'));
// What the question says of where the old spool came off: {now, asks, came}, the state of
// the print, the question about it and the yes. FCC can say where at a pause the printer
// stands at, or the one the print went on from (a spool can't come off a moving toolhead),
// else only where the print is now; and nowhere once it lost sight of the printer (`lost`).
const _changeWords = (c) => {
    const old = `#${c.from_sid}`;
    const at = (p) => `~${Math.round((Number(p) || 0) * 100)}%`;
    if (c.lost) {
        const seen = `${at(c.lost.progress)}${c.lost.seen ? ` (${c.lost.seen})` : ''}`;
        return {
            now: c.lost.back
                ? `${c.printer} is ${c.printing ? 'printing' : 'paused'} (${at(c.reached)} of job ${c.job_id}), and FCC couldn't see it from ${seen} to ${c.lost.back}.`
                : `FCC can't see ${c.printer}: it last saw job ${c.job_id} at ${seen}.`,
            asks: `Did ${old} come off during this print?`, came: `${old} came off during this print`,
        };
    }
    if (c.where === 'last_pause' || (c.where === 'pause' && c.printing)) {      // it went on since
        return { now: `${c.printer} is printing (${at(c.reached)} of job ${c.job_id}), and was last paused at ${at(c.progress)}.`,
            asks: `Did ${old} come off at that pause?`, came: `${old} came off at that pause` };
    }
    return { now: c.where === 'pause' ? `${c.printer} is paused at ${at(c.progress)} of job ${c.job_id}.`
        : `${c.printer} is printing (${at(c.progress)} of job ${c.job_id}).`,
        asks: `Did ${old} come off here?`, came: `${old} came off here` };
};
const _askChange = (c) => {
    const sayAgain = _holdToasts();     // the move's own, which would run out unseen under the question
    const answered = (answer) => () => { sayAgain(); _sendChangeAnswer(c, answer); };
    const spools = c.spools || {};
    const said = _changeWords(c);
    const tile = (sid, detail) => {
        const s = spools[sid] || {};
        const grams = s.grams == null || !Number.isFinite(Number(s.grams)) ? '' : `${Math.round(Number(s.grams))}g`;
        return [{ text: s.display || `#${sid}`, detail: grams && `${grams}${detail}`, color: s.color, color_direction: s.color_direction }];
    };
    window.confirmActivePrint({
        title: `${c.toolhead} changed mid-print`, icon: '🔁', printing: !!c.printing, keepWhole: true, spools,
        msg: `${said.now} This print had #${c.from_sid} on ${c.toolhead}, and #${c.to_sid} is on it now. ${said.asks}`,
        pair: true,
        sections: [
            { heading: 'This print had', tiles: true, tone: 'missing',
                lines: tile(c.from_sid, c.weighed ? ', weighed since it came off'
                    : c.weighed_in_print ? ', weighed during this print' : ' before this print') },
            { heading: `On ${c.toolhead} now`, tiles: true, tone: 'trail', lines: tile(c.to_sid, '') },
        ],
        loadLabel: said.came, loadVerb: 'says it came off', loadCaption: `Scan: ${said.came.replace(/^#\d+ /, 'it ')}`,
        // From the head's last change FCC knows of, when there was one.
        storeLabel: `FCC had it wrong: #${c.to_sid} ${c.since == null ? 'was on it all along' : `has been on it since ~${Math.round(c.since * 100)}%`}`,
        storeVerb: 'says FCC had it wrong',
        storeCaption: 'Scan: FCC had it wrong',
        cancelLabel: 'Not sure', cancelVerb: c.review ? "leaves it for the print's review" : 'leaves it unanswered',
        cancelCaption: 'Scan: not sure', safeFirst: true,
        hint: 'Answer the question on screen first: it came off, FCC had it wrong, or Not sure',
        ids: { overlay: 'fcc-print-change-question' },
        onConfirm: answered('came_off'), onStore: answered('out_of_date'), onCancel: answered('not_sure'),
    });
};
// The answer sent, and what FCC made of it: its short words in a toast (the Activity Log
// has them whole), or why it wasn't recorded. No answer: it may have landed all the same,
// and a print whose change FCC has no answer for asks at its review.
const _sendChangeAnswer = (c, answer) => {
    _answersOut += 1;
    let status = 0;
    return window.fetchT('/api/print_change', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ printer: c.printer, job_id: c.job_id, key: c.key, toolhead: c.toolhead, answer }),
    }).then((r) => { status = r.status; return r.json(); }).then((b) => {
        if (!b || !b.msg) throw new Error('an answer with no words');
        if (b.success) showToast(`🔁 ${b.short || b.msg}`, answer === 'not_sure' ? 'info' : 'success', 4000, { ...c.spools, ...b.spools });
        else showToast(`⚠️ ${b.msg}`, 'warning', 7000);
    }).catch((e) => {
        console.error(e);
        const said = !status ? "FCC didn't answer" : (status < 400 ? "FCC's answer couldn't be read" : `FCC answered with an error (HTTP ${status})`);
        const why = `${said}, so it can't say whether your answer about ${c.toolhead} was recorded.`
            + (c.review ? ` If it wasn't, the print's review asks ${c.review === 'cancelled' ? 'if it is cancelled' : 'when the print ends'}.` : '');
        showToast(`⚠️ ${why}`, 'error', 7000);
        if (window.logClientEvent) window.logClientEvent(`⚠️ ${escHtml(why)}`, 'WARNING');
    }).finally(() => { _answersOut -= 1; });
};
window.askPrintChange = (answer) => {
    const a = answer || {};
    const each = (a.location_results && typeof a.location_results === 'object') ? Object.values(a.location_results) : [];
    const fresh = [a, a.smart_move, a.location_result, ...each]
        .flatMap((r) => ((r && Array.isArray(r.print_changes)) ? r.print_changes : []))
        .filter((c) => c && c.key && !_changesSeen.has(c.key));
    fresh.forEach((c) => {
        _changesSeen.add(c.key);
        // Its head changed again before it was asked about: FCC waits for the newer one's answer alone.
        const older = _changesToAsk.findIndex((o) => o.printer === c.printer && o.toolhead === c.toolhead);
        if (older >= 0) _changesToAsk.splice(older, 1);
        _changesToAsk.push(c);
    });
    // Once the door is done with its answer: its toasts, its buffer, its next picker.
    if (fresh.length && !_changeTimer) _changeTimer = setTimeout(_askNextChange, 0);
    return fresh;
};
window.takeIntoBuffer = (answer, { render = true, toast = true } = {}) => {
    const a = answer || {};
    window.noteUnarchived(a);
    window.noteStillArchived(a);
    window.askPrintChange(a);
    const list = Array.isArray(a.to_buffer) ? a.to_buffer
        : ((a.smart_move && Array.isArray(a.smart_move.to_buffer)) ? a.smart_move.to_buffer : []);
    const items = list.filter(i => i && i.id != null);
    if (!items.length) return [];
    const st = (typeof state !== 'undefined') ? state : window.state;
    let added = false;
    items.forEach(i => {
        if (!st.heldSpools.some(s => String(s.id) === String(i.id))) {
            const entry = Object.assign({}, i);
            delete entry.off_head;
            delete entry.filed_to;
            st.heldSpools.push(entry);
            added = true;
        }
    });
    if (render && added && window.renderBuffer) window.renderBuffer();
    if (toast) window.toastIntoBuffer(items);
    return items;
};

// askMoveConfirm(answer, ctx): the one place a door shows a move question and
// sends its replay. ctx: {door, original, prior, host, ids, box, slot,
// send(body, nextPrior, choice), askYesNo?(answer, yes), onCancel?}. A
// `head_load` answer gets the three-way; an `active_print` one the door's own
// yes / no (`askYesNo`, which keeps its proven ids and wording) or the shared
// one. Cancel moves nothing and says so.
window.askMoveConfirm = (answer, ctx = {}) => {
    const kind = window.moveConfirmKind(answer);
    const prior = ctx.prior || {};
    const replay = (choice) => {
        const r = window.buildMoveReplay(ctx.door, ctx.original, answer, choice, prior);
        ctx.send(r.body, r.prior, choice);
    };
    const toast = (m, type, ms) => { if (typeof showToast === 'function') showToast(m, type, ms); };
    if (kind === 'head_load') {
        const cancelled = (info) => {
            if (info && info.superseded) {
                // Another question took its place (Group 40.3 review, B2): the
                // user never answered this one, and a toast here read as if the
                // move they did answer had been cancelled. confirmActivePrint
                // logged it.
            } else {
                toast('Cancelled — nothing moved', 'info', 4000);
                if (window.logClientEvent) window.logClientEvent(
                    `ℹ️ Cancelled "${escHtml(answer.title || 'a load question')}" — nothing moved`, 'INFO');
            }
            if (ctx.onCancel) ctx.onCancel(info);
        };
        // `ctx.noStore` (Group 40.2 review): the door knows a store would be
        // refused (the box picker's slot holds a stale record), so no "Just
        // store it"; Enter then cancels, as in any three-way with no store.
        return window.confirmHeadLoad({ answer, host: ctx.host, ids: ctx.ids || {}, box: ctx.box, slot: ctx.slot,
            onLoad: () => replay('load'), onStore: ctx.noStore ? null : () => replay('store'), onCancel: cancelled });
    }
    if (kind === 'active_print') {
        const yes = () => replay(prior.store ? 'store' : 'load');
        if (typeof ctx.askYesNo === 'function') return ctx.askYesNo(answer, yes);
        return window.confirmActivePrint({ activePrint: answer.active_print, activePrints: answer.active_prints || [],
            msg: answer.msg, host: ctx.host, ids: ctx.ids || {}, onConfirm: yes, onCancel: ctx.onCancel });
    }
    const what = (answer && answer.msg) || 'FCC asked a question this page cannot show';
    toast(`${what} — nothing moved. Reload the page if this keeps happening.`, 'warning', 7000);
    if (window.logClientEvent) window.logClientEvent(
        `⚠️ Unrecognised move question (${answer && answer.confirm_type}) — nothing moved`, 'WARNING');
    // `unknown`: nobody answered anything (Group 40.2: the box picker's loop ends
    // here instead of reopening the picker on the same unanswerable question).
    if (ctx.onCancel) ctx.onCancel({ unknown: true });
    return null;
};

// --- SCAN CAPTURE FROM A FOCUSED FIELD ---
// The global accumulator bails on a field (`INPUT`, a checkbox aside, or
// `TEXTAREA`), so any modal that focuses a text field disarms the scanner.
// Sometimes dropping the auto-focus is right; sometimes the field genuinely
// wants the cursor AND the modal genuinely wants to accept scans (Manage
// Contents re-focuses its ID field after every add while its own CMD:DONE QR
// sits below; the Low stock list's filter). A weight box has a rule of its own
// (installWeightScanCapture, below).
//
// This lets such a field keep focus and still hand scanner input to the scan
// path. Two conditions, BOTH required, so ordinary typing is never hijacked:
//   1. scanner SPEED — the payload lands in under 150ms, the same threshold the
//      global accumulator uses to classify barcode vs keyboard;
//   2. the text does not look like something a human would type HERE — supplied
//      per-caller, because "not a filter" and "not a spool id" differ.
//
// One implementation, not one per modal: the 2026-08-03 audit found the same
// scan-path defect re-written in four separate places, so new copies of this
// logic are exactly what to avoid.
//
//   match(el)          -> is this the field we care about?
//   isScanPayload(txt) -> is this a scan rather than typing?
//   onScan(txt, el)    -> what to do with it (default: window.processScan)
//   labels             -> (Group 61) for fields no scan belongs in (the location
//                         editor's: a slower scanner's "LOC:LR-MDB-1" was saved
//                         as the name). Two more scans, judged on the KEYS typed
//                         since the box last changed any other way (a click that
//                         moved the caret, a value set by code, a paste, a
//                         person's own key such as Backspace or an arrow, or a
//                         pause of 2 s, the accumulator's reset), never on the
//                         box's text (Group 61 review: read from the box, a
//                         label typed with the caret inside the name took the
//                         name's tail with it, "ID:51" for "ID:5", and a stored
//                         name that looked like a label went to the scan path on
//                         a plain Enter):
//                           - a whole FCC label (window.fccIsLabel) at the end of
//                             those keys, at any speed, starting at the first of
//                             them or after a pause (keys a person typed just
//                             before it stay theirs; "Box ID:3" typed on with no
//                             pause stays a name); right after a letter, only at
//                             scanner pace (every key within 80 ms), since a
//                             person going on with a word after putting a typo
//                             right is no scan ("Grid:2", its "id:2" after a
//                             Backspace, review 2);
//                           - digits alone faster than a person types (3 keys or
//                             more, each within 40 ms of the last, an Enter as
//                             fast counted: an old digits-only label "57"), the
//                             weight capture's rule.
//                         Its Enter sends it to the scan path, and the box gets
//                         back its text and caret from before the scan's first
//                         key. A label is looked for before the burst test, so
//                         a burst scanner's stall inside one sends it whole. A
//                         held key's repeats are a person's: a scanner never
//                         sends one ("Shelf 1111" was sent as spool #111).
//   snapshot(el)       -> (Group 66.4) optional: called before a key that could
//                         start a scan lands (a run's first key, one after a
//                         pause, a burst's first key; once a key at most), and
//                         handed on for the scan's first key. A label's keys
//                         land in the box before its Enter proves it a scan, and
//                         run the page's listeners: a page that keeps state from
//                         them (the wizard's touched sets, its sums) puts it all
//                         back from this.
//   onScan(txt, el, info) -> info = { source, snapshot }: 'barcode' at scanner
//                         pace, else 'keyboard' (the default path's rule), and the
//                         snapshot above (undefined without one).
//   keep(txt, el)      -> (66.4) optional: true lets the Enter reach the box with
//                         the text alone in it (a web address in a box that takes one).
//   restoreEvent       -> (66.4) default true: the put-back text tells the box's
//                         listeners with an `input` (the location editor's rely on
//                         it); false for a caller that puts its state back itself.
// The Enter a scan used, and a CR LF scanner's second, are the scan's: their
// keyup never reaches the box either (66.4: the wizard's weight boxes worked out
// their sums on it then, and blanked the Scale box after the put-back). A caller
// with no isScanPayload gets the page's rule (looksLikeScanPayload), and one
// with no match matches nothing (the cross-check's C10: a burst threw inside
// the listener, the scan was lost and its Enter reached the box).
const installFieldScanCapture = ({ match, isScanPayload, onScan, labels = false, snapshot = null,
    keep = null, restoreEvent = true }) => {
    if (typeof match !== 'function') match = () => false;
    if (typeof isScanPayload !== 'function') {
        isScanPayload = (txt) => (typeof window.looksLikeScanPayload === 'function'
            ? window.looksLikeScanPayload(txt) : /[:/]/.test(txt));
    }
    let buf = '';
    let startedAt = 0;
    let lastAt = 0;
    let preScanValue = '';   // what the user had typed BEFORE the burst began
    let preScanSnap;         // the snapshot taken as that burst began (66.4)
    // `labels`: the keys typed into the box since it last changed any other
    // way, each with the box's text and selection before it.
    const RESET_MS = 2000;          // the accumulator's: keys further apart are two inputs
    const BURST_MS = 150;           // scanner speed, the accumulator's 'barcode' test
    const DIGITS_BURST_MS = 40;     // digits closer together than any person types them
    const SCANNER_PACE_MS = 80;     // a label's keys this close together: no person types one (its ':' takes Shift)
    const LETTER = /^[A-Za-z]$/;
    const PERSON_KEYS = ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Tab', 'Home', 'End',
        'PageUp', 'PageDown', 'Backspace', 'Delete', 'Escape'];
    let run = null;                 // { el, keys: [{ k, t, before, s0, s1 }] }
    // A number box (Max Spools) or a read-only one has no caret to follow, and
    // a label's letters never reach it: its keys are judged as they were typed.
    const caretOf = (el) => {
        if (el.readOnly) return [null, null];
        try { return [el.selectionStart, el.selectionEnd]; } catch (_) { return [null, null]; }
    };
    // Is the box as the run's last key left it?
    const inStep = (el, now) => {
        if (!run || run.el !== el || !run.keys.length) return false;
        const last = run.keys[run.keys.length - 1];
        if (now - last.t > RESET_MS) return false;
        if (last.s0 == null) return true;
        const [s0, s1] = caretOf(el);
        return (el.value || '') === last.before.slice(0, last.s0) + last.k + last.before.slice(last.s1)
            && s0 === last.s0 + 1 && s1 === s0;
    };
    // Where a label starts among the keys: the first key from which they read
    // as one, when it is the run's first or comes after a pause (longer than
    // the label's own keys, twice over, and than a burst's 150 ms). Right
    // after a letter (the key before it, or the box's text before the run), and
    // in a box of several lines, only when its keys came at scanner pace: there a
    // person's Enter ends a line of a note ("https://example.com/pla", "ID:5 is bent"). So does a
    // web address anywhere: one typed by hand is the box's (Spoolman's own, in Settings).
    const labelFrom = (keys, el) => {
        const text = keys.map((x) => x.k).join('');
        for (let k = 0; k < keys.length; k++) {
            if (!window.fccIsLabel || !window.fccIsLabel(text.slice(k))) continue;
            let pace = 0;
            for (let j = k + 1; j < keys.length; j++) pace = Math.max(pace, keys[j].t - keys[j - 1].t);
            if (k > 0 && keys[k].t - keys[k - 1].t <= Math.max(BURST_MS, 2 * pace)) continue;
            const prev = k > 0 ? keys[k - 1].k
                : (keys[0].s0 > 0 ? keys[0].before.charAt(keys[0].s0 - 1) : '');
            if ((LETTER.test(prev) || el.tagName === 'TEXTAREA' || /^https?:/i.test(text.slice(k)))
                && pace > SCANNER_PACE_MS) continue;
            return k;
        }
        return -1;
    };
    // Where digits alone typed faster than a person types start: the last run
    // of keys at scanner speed is digits only, and 3 of them or more (an Enter
    // as fast counted) came each within 40 ms of the last.
    const digitsFrom = (keys, now) => {
        let i = keys.length - 1;
        while (i > 0 && keys[i].t - keys[i - 1].t < BURST_MS) i--;
        if (!/^\d+$/.test(keys.slice(i).map((x) => x.k).join(''))) return -1;
        let j = keys.length - 1;
        while (j > i && keys[j].t - keys[j - 1].t <= DIGITS_BURST_MS) j--;
        const fast = keys.length - j + (now - keys[keys.length - 1].t <= DIGITS_BURST_MS ? 1 : 0);
        return fast >= 3 ? j : -1;
    };
    // A scan sent on from the box is a scan's Enter, as the accumulator marks its own
    // (the review of Group 62): it skips keys typed into a box, so a scanner set to end
    // with CR LF had its second Enter read as a person's (enterIsAScan's 100 ms rule).
    // That second Enter, right behind a scan this capture sent on, is the scan's, and the
    // capture takes it (the second review: it reached the box's own Enter handler, which
    // saved, searched or pressed there unless it asked enterIsAScan).
    const SECOND_ENTER_MS = 100;
    let sentAt = 0;
    // Group 66.4: the keyup of each Enter this capture took is the scan's too.
    let keyupsToEat = 0;
    let keyupsSince = 0;
    const eatKeyup = (now) => { keyupsToEat += 1; keyupsSince = now; };
    const stampScanEnter = (now) => {
        sentAt = now;
        eatKeyup(now);
        const st = (typeof state !== 'undefined') ? state : window.state;
        if (st) st.lastScanEnterAt = now;
    };
    const sendFrom = (e, el, keys, k, now) => {
        e.preventDefault();
        e.stopImmediatePropagation();
        stampScanEnter(now);
        const first = keys[k];
        el.value = first.before;
        try { if (first.s0 != null) el.setSelectionRange(first.s0, first.s1); } catch (_) { /* no caret */ }
        if (restoreEvent) el.dispatchEvent(new Event('input', { bubbles: true }));
        run = null;
        const text = keys.slice(k).map((x) => x.k).join('');
        const source = now - first.t < BURST_MS ? 'barcode' : 'keyboard';
        if (onScan) onScan(text, el, { source, snapshot: first.snap });
        else if (window.processScan) window.processScan(text, source);
    };
    // A web address a box keeps goes in place of what the box had: scanned behind another one, the
    // two were saved as one (Group 73's review).
    const takeInstead = (el, text) => {
        if (el.value === text) return;
        el.value = text;
        el.dispatchEvent(new Event('input', { bubbles: true }));
    };
    document.addEventListener('keydown', (e) => {
        const el = e.target;
        if (!el || !match(el)) return;
        const now = Date.now();

        if (e.key === 'Enter') {
            if (sentAt && now - sentAt < SECOND_ENTER_MS) {
                e.preventDefault();
                e.stopImmediatePropagation();
                eatKeyup(now);
                return;
            }
            const fast = buf.length >= 3 && startedAt && (now - startedAt) < 150;
            const looksScanned = fast && isScanPayload(buf);
            const payload = buf;
            const restore = preScanValue;
            const restoreSnap = preScanSnap;
            buf = ''; startedAt = 0; preScanValue = ''; preScanSnap = undefined;
            if (labels) {
                const keys = inStep(el, now) ? run.keys : null;
                run = null;
                let k = keys ? labelFrom(keys, el) : -1;
                // A burst: the run's last keys (its caret is put back too).
                if (k < 0 && keys && looksScanned && keys.length >= payload.length
                    && keys.slice(keys.length - payload.length).map((x) => x.k).join('') === payload) {
                    k = keys.length - payload.length;
                }
                if (k < 0 && keys && !looksScanned) k = digitsFrom(keys, now);
                if (k >= 0) {
                    // A box that takes this text keeps it, its Enter and all (66.4).
                    const text = keys.slice(k).map((x) => x.k).join('');
                    if (keep && keep(text, el)) { takeInstead(el, text); return; }
                    sendFrom(e, el, keys, k, now);
                    return;
                }
            }
            if (!looksScanned) return;   // a real entry — let the field's own handler run
            if (keep && keep(payload, el)) { takeInstead(el, payload); return; }
            e.preventDefault();
            e.stopImmediatePropagation();
            stampScanEnter(now);
            // RESTORE what the user had typed, don't blank the field. The
            // scanner's characters were appended to their in-progress value
            // (this handler doesn't preventDefault on character keys), so
            // clearing outright silently destroyed an un-submitted entry.
            el.value = restore;
            if (onScan) onScan(payload, el, { source: 'barcode', snapshot: restoreSnap });
            else if (window.processScan) window.processScan(payload, 'barcode');
            return;
        }

        // The caller's snapshot (66.4), taken at most once a key and only where a scan
        // can start: a labels run's first key or one after a pause (every label, burst
        // and digits run starts so), and a burst's first key.
        let snapTaken = false;
        let keySnap;
        const snapNow = () => {
            if (!snapTaken) {
                snapTaken = true;
                if (typeof snapshot === 'function') {
                    try { keySnap = snapshot(el); } catch (_) { keySnap = undefined; }
                }
            }
            return keySnap;
        };
        if (labels) {
            if (e.isComposing || e.repeat || e.ctrlKey || e.altKey || e.metaKey || PERSON_KEYS.includes(e.key)) {
                run = null;
                // A held key's repeats: a person's, never a scanner's burst.
                if (e.repeat) { buf = ''; startedAt = 0; preScanValue = ''; preScanSnap = undefined; return; }
            } else if (e.key.length === 1) {
                if (!inStep(el, now)) run = { el, keys: [] };
                const [s0, s1] = caretOf(el);
                const prevKey = run.keys[run.keys.length - 1];
                const canStart = !prevKey || now - prevKey.t > DIGITS_BURST_MS;
                run.keys.push({ k: e.key, t: now, before: el.value || '', s0, s1,
                    snap: canStart ? snapNow() : undefined });
            }
        }
        if (e.key.length !== 1 || e.ctrlKey || e.altKey || e.metaKey) return;
        // A gap longer than the scanner threshold means a human — start over,
        // and re-snapshot what is in the field at the moment a burst begins.
        if (!buf || (now - lastAt) > 150) {
            buf = '';
            startedAt = now;
            preScanValue = el.value || '';
            preScanSnap = snapNow();
        }
        buf += e.key;
        lastAt = now;
    }, true);   // capture: must beat the field's own Enter handler
    document.addEventListener('keyup', (e) => {
        if (e.key !== 'Enter' || keyupsToEat <= 0) return;
        if (Date.now() - keyupsSince > RESET_MS) { keyupsToEat = 0; return; }
        keyupsToEat -= 1;
        e.preventDefault();
        e.stopImmediatePropagation();
    }, true);
};
window.installFieldScanCapture = installFieldScanCapture;

// --- SCAN CAPTURE FROM A WEIGHT BOX (Group 57 review, rounds 5 to 7) ---
// A weight box keeps the focus while it is open: the Quick-Weigh field
// (weight_entry.js, from the moment the window opens), the weigh-out list's
// boxes (inv_weigh_out.js, which says "scan them now while this window is
// open"), the missing-tare prompt (weight_utils.js) and the post-archive
// empty-weight prompt (inv_details.js). A scanner types into it, and a number
// box keeps only a label's digits ("ID:57" reads 57), so its Enter saved a label
// as a weight: in Gross the spool read empty and Auto Archive archived it, and
// in a prompt the label became the tare (rounds 5 and 6). Round 5 judged the
// speed between keys, and a burst scanner's pause before its Enter, a scanner
// slower than 150 ms a key, or one pause inside the label still saved it. So a
// weight box judges what was typed:
//   - A ':' or '/' proves a label: every FCC label but the digits-only ones
//     has one (ID:, FIL:, LOC:, CMD:, OLD:, LEG:, SPL:, a Prusament URL), and no
//     weight does. The label starts at its prefix, the letters typed right
//     before it (only the prefix FCC reads when a person's letter came first,
//     slower than the label's own keys: a unit's 'g' or a stray 'x' made
//     "gID:57", round 7; another maker's "PID:57" stays whole, round 8), the
//     box gets back what it held before them (a number box's own text too: the
//     E of LEG: stayed in an empty box, round 7), and the label's other keys
//     never reach the box. Its Enter sends it to the scan path at any speed, as 'barcode'
//     only when its keys came at scanner speed, the accumulator's test (round
//     7: a label typed by hand marked the spool's printed label verified). Keys
//     more than 2 s apart (the accumulator's reset, scripts.html) are two
//     inputs, and a person's own key (Backspace, an arrow, Tab, a Ctrl
//     combination) drops it.
//   - Anything else a weight can't hold, typed at scanner speed (3 keys or
//     more inside 150 ms: a bare location label, another maker's barcode), is
//     a scan too, unless it still reads as a weight in grams: with its unit or
//     a Space ("645.5 g", "645g", " 645.5", as a scale that types its reading
//     sends it). A kilogram, pound or ounce reading, or a decimal comma, is a
//     scan: the box is grams and keeps only the digits ("0.645kg" saved 0.645 g
//     and the spool read empty, round 7).
//   - Digits alone faster than a person types (3 keys or more, each within 40
//     ms of the last, an Enter as fast counted: an old digits-only label "57")
//     are a scan too, never a weight (Derek, 2026-10-28: a scan must never add
//     to a weight). A reading with a '.', a grams unit or a padding Space stays
//     a weight at any speed, as a scale that types its reading sends it; only
//     a scale typing a bare whole number can't be told from such a label: it
//     is read as a scan, and the scan path looks a bare number up as a spool
//     id, so a spool with that id joins the scan buffer (and in the weigh-out
//     list takes the focus, as any scanned spool does); no weight is saved
//     from it (round 9). Digits a scanner sends while the weigh-out list holds
//     a reading for a scan it is answering go to the scan buffer, not the
//     reading.
// A label split by a focus move is put back together. Its first keys still
// arriving in the scan buffer when a box takes the focus (or put there by this
// capture) start the box's label. A label still arriving when its box loses the
// focus goes back to the scan buffer, and if only its Enter is left, that Enter
// finishes it in the next weight box. One whose box is redrawn (the weigh-out
// list redraws on a scan, and on a heartbeat that changes a spool) carries on
// in the box that took its place, Enter and all (round 7: a burst scanner's
// Enter came after the redraw, and the scan was lost). The box's own previews
// follow (an input event), and its own Enter handler sees only a person's Enter.
// The keys before a label's ':' carry on only in the same spool's box drawn
// again, never in another spool's (round 9).
// A weight key (a digit, '.', ',', '+' or '-') typed on another control of a
// dialog that says so (data-fcc-weight-keys: the Quick-Weigh, the weigh-out
// list, the two prompts), with no scan arriving, goes into its weight box
// (the dialog's `fccWeightBox(control)`: the weigh-out list's target, or the
// row the control is in; else its first): a person who clicked the Auto
// Archive switch and then typed the reading sent it to the scan path as a
// spool id, and that spool joined the buffer unseen (round 7). With no box for
// it, the dialog may keep it (`fccWeightHold`, round 8), and a Backspace there
// takes the last kept key back (round 9). A scan's first key is a letter,
// which stays the scan accumulator's.
// Every weight box has the class fcc-weight-box; the one capture below serves
// them all.
//
// A reading in grams, as a person or a scale types it: a number with an
// optional sign and '.', and blanks or a grams unit around it ("645.5",
// "645.5 g", " 645", "645g"). Anything else (a comma, kg, a label's letters)
// is no reading: NaN. The weigh-out list's text boxes read theirs with it
// (Group 57 review, round 8).
const GRAMS_READING = /^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*(?:g|gr|grams?)?\s*$/i;
window.parseGramsReading = (raw) => {
    const m = GRAMS_READING.exec(String(raw == null ? '' : raw));
    return m ? Number(m[1]) : NaN;
};
const installWeightScanCapture = ({ match, onScan }) => {
    const RESET_MS = 2000;     // the accumulator's: keys further apart are two inputs
    const BURST_MS = 150;      // scanner speed, the accumulator's 'barcode' test
    const DIGITS_BURST_MS = 40;   // digits closer together than any person types them
    const LETTER = /^[A-Za-z]$/;
    const WEIGHT_KEY = /^[0-9.+\-]$/;
    const WEIGHT_TYPED = /^[0-9.,+\-]$/;      // a person's weight key (a comma for a decimal one)
    const WEIGHT_WITH_UNIT = GRAMS_READING;
    // The prefixes the scan path reads (logic.resolve_scan), longest first.
    const PREFIXES = ['LEGACY', 'SPOOL', 'HTTPS', 'HTTP', 'LOC', 'LEG', 'OLD', 'SPL', 'FIL', 'CMD', 'ID'];
    const PERSON_KEYS = ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Tab', 'Home', 'End',
        'PageUp', 'PageDown', 'Backspace', 'Delete', 'Escape'];
    let box = null;         // the box the keys below went to
    let keys = [];          // its keys since its last Enter or a person's key: { k, t, before }
    let label = null;       // { text, restore, startAt, lastAt } once a ':' or '/' proved one
    let handedOff = null;   // { text, startAt, lastAt }: a label this capture put back in the scan buffer
    let heldAt = 0, heldFrom = 0, heldRun = 0;   // the keys a dialog holds (fccWeightHold): the last one's time, its run
    // When this capture last sent a scan on. A scanner set to end with CR LF sends a second
    // Enter right behind it (enterIsAScan's 100 ms), which is the scan's too: it reached the
    // box's own Enter, which saved the reading typed before the scan (the second review of
    // Group 62: in Gross, "64" read as an empty spool, archived with Auto Archive on).
    const SECOND_ENTER_MS = 100;
    let sentAt = 0;
    const scanState = () => ((typeof state !== 'undefined') ? state : window.state) || null;
    const scanBuf = () => { const st = scanState(); return st && typeof st.scanBuffer === 'string' ? st.scanBuffer : ''; };
    const reset = () => { keys = []; label = null; };
    const putBack = (el, value) => {
        // A number box reads '' over text it can't parse (the E of "LEG:", a
        // bare label's dashes), so that is set back too (round 7).
        if (el.value === value && !(el.validity && el.validity.badInput)) return;
        el.value = value;
        // fccPutBack: a scan's keys taken back, no person's input (empty_weight_field.js).
        const said = new Event('input', { bubbles: true });
        said.fccPutBack = true;
        el.dispatchEvent(said);
    };
    // Where a label starts among the letters before its ':' (or '/'): at the
    // longest prefix the scan path reads that they end with, else at the first
    // of them (another maker's label).
    const prefixStart = (letters) => {
        const up = letters.toUpperCase();
        const p = PREFIXES.find((x) => up.endsWith(x));
        return p ? letters.length - p.length : 0;
    };
    const ownHandOff = (buf, now) => !!(handedOff && buf && buf === handedOff.text && now - handedOff.lastAt <= RESET_MS);
    // A scan's keys in the scan buffer that a box which has just got the focus
    // carries on: this capture's own hand-off, or a scan still in flight. Not
    // what a person left there (round 7: a '/' typed on a checkbox took the
    // next reading typed into a weight box).
    const adoptable = (buf, now) => ownHandOff(buf, now) || !!(buf && window.isScanInFlight && window.isScanInFlight()
        && window.looksLikeScanPayload && window.looksLikeScanPayload(buf));
    const handOff = () => {
        const st = scanState();
        if (st && label) {
            st.scanBuffer = label.text;
            st.scanStartTime = label.startAt;
            clearTimeout(st.bufferTimeout);
            // The accumulator's own 2 s reset (scripts.html), from the label's last key.
            st.bufferTimeout = setTimeout(() => { st.scanBuffer = ''; st.scanStartTime = 0; },
                Math.max(0, RESET_MS - (Date.now() - label.lastAt)));
            handedOff = { text: label.text, startAt: label.startAt, lastAt: label.lastAt };
        }
        reset();
        box = null;
    };
    const send = (e, el, text, restore, startAt, lastAt) => {
        e.preventDefault();
        e.stopImmediatePropagation();
        sentAt = Date.now();
        const st = scanState();
        if (st) st.lastScanEnterAt = sentAt;    // as the accumulator marks a scan's Enter
        putBack(el, restore);
        if (onScan) onScan(text, el);
        else if (window.processScan) window.processScan(text, lastAt - startAt < BURST_MS ? 'barcode' : 'keyboard');
    };
    // A scan typed into the box with no ':' or '/', found at its Enter: the last
    // run of keys at scanner speed (3 or more inside 150 ms, the accumulator's
    // test) holding anything a weight can't, or a run of digits alone whose
    // keys came faster than a person types (each within 40 ms of the last, an
    // Enter as fast counted, 3 at least): an old digits-only label (Derek,
    // 2026-10-28: a scan must never add to a weight). What came before it,
    // slower, is the person's and stays in the box. A reading with a '.', a
    // grams unit or a padding Space stays a weight at any speed.
    const burstScan = (now) => {
        let i = keys.length - 1;
        while (i > 0 && keys[i].t - keys[i - 1].t < BURST_MS) i--;
        const run = keys.slice(i);
        const last = run[run.length - 1];
        if (now - last.t > RESET_MS) return null;
        const scan = (from) => ({ text: run.slice(from).map((x) => x.k).join(''), restore: run[from].before,
            startAt: run[from].t, lastAt: last.t });
        const text = run.map((x) => x.k).join('');
        if (/^\d+$/.test(text)) {
            let j = run.length - 1;
            while (j > 0 && run[j].t - run[j - 1].t <= DIGITS_BURST_MS) j--;
            const fast = run.length - j + (now - last.t <= DIGITS_BURST_MS ? 1 : 0);
            return fast >= 3 ? scan(j) : null;
        }
        if (run.length >= 3 && last.t - run[0].t < BURST_MS
            && [...text].some((c) => !WEIGHT_KEY.test(c)) && !WEIGHT_WITH_UNIT.test(text)) return scan(0);
        return null;
    };
    // The weight box a person's weight key on another control of its dialog
    // goes in: the dialog's `fccWeightBox(control)` when it has one (the
    // weigh-out list's target, round 8: never just its first box), else its
    // first. HELD when the dialog kept the key itself (`fccWeightHold`: the
    // weigh-out list, for a scan it is answering), else null.
    const HELD = {};
    const ownBox = (e, t) => {
        if (e.key.length !== 1 || !WEIGHT_TYPED.test(e.key) || e.ctrlKey || e.altKey || e.metaKey) return null;
        if (!t.closest || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable
            || (t.tagName === 'INPUT' && t.type !== 'checkbox')) return null;
        // A dialog drawn inside the weight window (Force Location's list, opened over
        // the weigh-out list from the refill question: Group 63 review, K03) keeps
        // its own keys: a digit typed on its buttons is no reading for a spool.
        if (t.closest('.swal2-container')) return null;
        if (scanBuf()) return null;                  // a scan's key: one is arriving
        const scope = t.closest('[data-fcc-weight-keys]');
        if (!scope) return null;
        const el = typeof scope.fccWeightBox === 'function' ? scope.fccWeightBox(t)
            : scope.querySelector('.fcc-weight-box:not(:disabled)');
        if (el && !el.disabled && match(el)) return el;
        if (typeof scope.fccWeightHold !== 'function') return null;
        const now = Date.now();
        if (heldAt && now - heldAt <= DIGITS_BURST_MS && typeof scope.fccWeightUnhold === 'function') {
            // Held keys a scanner sent (this one within 40 ms of the last):
            // a scan's, never a reading. They go to the scan buffer and this
            // key after them, so the scan arrives whole (Derek, 2026-10-28).
            const burst = scope.fccWeightUnhold(heldRun);
            const st = scanState();
            if (burst && st) { st.scanBuffer = burst; st.scanStartTime = heldFrom; }
            heldAt = 0;
            heldRun = 0;
            return null;
        }
        if (!scope.fccWeightHold(e.key)) return null;
        if (!heldAt || now - heldAt > DIGITS_BURST_MS) { heldFrom = now; heldRun = 0; }
        heldAt = now;
        heldRun += 1;
        return HELD;
    };
    // A Backspace on another control of a dialog holding keys takes back the
    // last of them: they are shown nowhere, so a typo is put right blind
    // (Group 57 review, round 9: '45', Backspace, '25' became 4525).
    const unholdLast = (e, t) => {
        if (e.ctrlKey || e.altKey || e.metaKey || !t.closest || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT'
            || t.isContentEditable || (t.tagName === 'INPUT' && t.type !== 'checkbox')) return false;
        if (t.closest('.swal2-container')) return false;    // a dialog of its own (see ownBox)
        const scope = t.closest('[data-fcc-weight-keys]');
        return !!(scope && typeof scope.fccWeightUnhold === 'function' && scope.fccWeightUnhold(1));
    };
    document.addEventListener('keydown', (e) => {
        let el = e.target;
        if (!el) return;
        if (!match(el)) {
            if (e.key === 'Backspace' && unholdLast(e, el)) { e.preventDefault(); e.stopPropagation(); return; }
            el = ownBox(e, el);
            if (el === HELD) { e.preventDefault(); e.stopPropagation(); return; }
            if (!el) return;
            el.focus();               // the key is typed into the box, which now has the focus
            e.stopPropagation();      // and the scan accumulator never sees it
        }
        const now = Date.now();
        if (el !== box) {
            // Its box was redrawn under a label still arriving: it carries on
            // here, and so do the keys before a label's ':' in the same spool's
            // box drawn again (round 8: a redraw between them and the ':' sent
            // ":57" to the scan path, and a text box kept the letters). Not in
            // another spool's box: what each of those keys found in the old box
            // would be put back in this one (round 9: a scan's answer moved the
            // focus mid-prefix, and the old box's reading turned up in the new
            // spool's). Keys too old to belong to it are dropped below, as
            // anywhere.
            const redrawn = !!(box && !box.isConnected);
            const twin = redrawn && box.dataset && el.dataset && box.dataset.id != null && el.dataset.id === box.dataset.id;
            if (redrawn && label && now - label.lastAt <= RESET_MS) label.restore = el.value;
            else if (!(twin && keys.length)) reset();
            box = el;
        }
        // A person's own key: they are typing here, so no label is (one handed
        // back to the scan buffer included: it took their next key, round 7).
        // A held key's repeats are a person's too: a scanner never sends one,
        // and a held digit read as a fast digits-only label (Group 61 review 2).
        if (e.ctrlKey || e.altKey || e.metaKey || PERSON_KEYS.includes(e.key)
            || (e.repeat && e.key !== 'Enter')) { reset(); handedOff = null; return; }
        if (e.key === 'Enter') {
            if (sentAt && now - sentAt < SECOND_ENTER_MS) {
                e.preventDefault();
                e.stopImmediatePropagation();
                reset();
                handedOff = null;
                return;
            }
            let found = null;
            if (label && now - label.lastAt <= RESET_MS) {
                found = label;
            } else if (!keys.length && ownHandOff(scanBuf(), now)) {
                // The Enter of a label this capture handed back when its box lost
                // the focus: the label's, not the box's (round 7: the empty-weight
                // prompt saved its tare on it).
                found = { text: handedOff.text, restore: el.value, startAt: handedOff.startAt, lastAt: handedOff.lastAt };
                if (window.clearScanBuffer) window.clearScanBuffer();
            } else if (keys.length >= 2) {
                found = burstScan(now);
            }
            reset();
            handedOff = null;
            if (!found) return;                 // a person's Enter: the box's own handler has it
            send(e, el, found.text, found.restore, found.startAt, found.lastAt);
            return;
        }
        if (e.key.length !== 1) return;         // Shift, CapsLock, a dead key: nobody's character
        const lastAt = label ? label.lastAt : (keys.length ? keys[keys.length - 1].t : 0);
        if (lastAt && now - lastAt > RESET_MS) reset();
        if (label) {                            // the label's own key: it never reaches the box
            e.preventDefault();
            label.text += e.key;
            label.lastAt = now;
            return;
        }
        const st = scanState();
        const buf = scanBuf();
        if (!keys.length && adoptable(buf, now)) {
            // The label's first keys went to the scan buffer before this box
            // took the focus: it continues here.
            e.preventDefault();
            const own = ownHandOff(buf, now);
            label = { text: buf + e.key, restore: el.value,
                startAt: (own ? handedOff.startAt : st.scanStartTime) || now, lastAt: now };
            handedOff = null;
            if (window.clearScanBuffer) window.clearScanBuffer();
            return;
        }
        keys.push({ k: e.key, t: now, before: el.value });
        if (e.key !== ':' && e.key !== '/') return;
        // A label: from its prefix, the letters typed right before its ':' (or
        // '/'), and from the scan buffer when they started there.
        let i = keys.length - 1;
        while (i > 0 && LETTER.test(keys[i - 1].k) && keys[i].t - keys[i - 1].t <= RESET_MS) i--;
        const letters = keys.slice(i, keys.length - 1).map((x) => x.k).join('');
        const lettersLeft = i === 0 && /^[A-Za-z]+$/.test(buf);   // letters in the scan buffer before them
        const lead = lettersLeft && window.isScanInFlight && window.isScanInFlight() ? buf : '';
        let from = prefixStart(lead + letters);
        // Only a person's letters in front are cut off, the one before the
        // prefix coming slower than the label's own keys: another maker's
        // label ("PID:57", at any steady pace) stays whole (round 8: it went to
        // the scan path as ID:57, and #57 joined the buffer).
        const k = i + from - lead.length;                        // the prefix's first key, if typed here
        if (k > i) {
            let pace = 0;
            for (let j = k + 1; j < keys.length; j++) pace = Math.max(pace, keys[j].t - keys[j - 1].t);
            if (keys[k].t - keys[k - 1].t <= Math.max(BURST_MS, 2 * pace)) from = 0;
        }
        const start = i + Math.max(0, from - lead.length);
        e.preventDefault();
        label = { text: lead.slice(Math.min(from, lead.length)) + keys.slice(start).map((x) => x.k).join(''),
            restore: keys[start].before, startAt: (from < lead.length && st.scanStartTime) || keys[start].t, lastAt: now };
        keys = [];
        handedOff = null;
        // Letters left in the scan buffer are this label's start or nobody's.
        if (lettersLeft && window.clearScanBuffer) window.clearScanBuffer();
        putBack(el, label.restore);
    }, true);   // capture: before the box's own Enter handler and its window's keys
    // Group 65 fix review 4 (CY3): whether this capture holds a label's keys still arriving:
    // one proved by its ':' or '/', or letters typed in a weight box (a label's prefix, a
    // scanner stalled after "ID"), within the accumulator's 2 s. A 🛑 card's redraw waits
    // for it (cancel_review.js keysQuiet), or the label's last keys went to the fresh card.
    window.fccWeightKeysHeld = () => {
        const now = Date.now();
        if (label && now - label.lastAt <= RESET_MS) return true;
        return keys.some((x) => LETTER.test(x.k) && now - x.t <= RESET_MS);
    };
    document.addEventListener('focusout', (e) => {
        if (e.target !== box || !label || Date.now() - label.lastAt > RESET_MS) return;
        // The focus left mid-label (to anything, a box a redraw put in its
        // place too: Chromium sends a removed box's focusout): the label goes
        // back to the scan buffer, where the next weight box takes it up, its
        // Enter included, and the accumulator finishes it anywhere else.
        handOff();
    }, true);
};
window.installWeightScanCapture = installWeightScanCapture;
installWeightScanCapture({ match: (el) => !!(el.classList && el.classList.contains('fcc-weight-box')) });

// --- A SCAN'S LAST LABEL (Group 57 review, rounds 6 and 7) ---
// The label at the end of a scan's text, upper-cased: a box's slot label
// (LOC:<box>:SLOT:<n>), a location's (LOC:<id>) or a command (CMD:<word>, with
// its arguments). A key a person left in front of it ("qLOC:…") is not part of
// it, and a box id that ends in LOC or CMD stays whole: reading from the last
// "CMD:" made LOC:BOXCMD:SLOT:2 into CMD:SLOT:2, slot 2 of the picker's own box
// (round 7). A LocationID holds no ':', but it may hold a Space ("GARAGE
// SHELF", round 8: "LOC:BOX CMD:SLOT:2" still read as CMD:SLOT:2). Anything
// else comes back whole. The slot picker, the "Record it as coming from…"
// question and processScan's double-read rule read it.
const SLOT_LABEL_AT_END = /LOC:[^:]+:SLOT:\d+$/;
const LOC_LABEL_AT_END = /LOC:[^:]+$/;
const CMD_LABEL_AT_END = /CMD:[A-Z]+(?::[A-Z0-9_-]+)*$/;
window.lastScanLabel = (text) => {
    const whole = String(text == null ? '' : text).trim().toUpperCase();
    const m = SLOT_LABEL_AT_END.exec(whole) || LOC_LABEL_AT_END.exec(whole) || CMD_LABEL_AT_END.exec(whole);
    return m ? m[0] : whole;
};

// A scan payload always carries a prefix marker (`ID:`, `LOC:`, `CMD:`,
// `FIL:`, `SPOOL:`) or is a URL (Prusament QRs). Nothing a user types into an
// id/weight box looks like that, which is what makes the distinction safe.
window.looksLikeScanPayload = (txt) =>
    /[:/]/.test(txt) || /^https?/i.test(txt);

// One guard for a window's dropdowns against a scan's letters (Group 70.4 d's, the Label
// Backlog's; shared since Group 70d.1, when the print queue window's Printer and Look took
// it too). `root`: the window; `names`: {selectId: the name its toast says}; `read(sel)`:
// what a change of `sel` does, run once the keys that made it are judged a person's (a
// change they made is stopped before the window's own change handlers until then); without
// one, those handlers hear it then (Group 73). The
// rules are the Backlog's, word for word (inv_backlog.js says why each is so).
window.fccGuardDropdowns = (root, names, read = (sel) => sel.dispatchEvent(new Event('change', { bubbles: true }))) => {
    if (!root || root._fccSelectGuard || !names || typeof read !== 'function') return;
    root._fccSelectGuard = true;
    const RESET_MS = 2000;
    const PERSON_KEYS = ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Tab', 'Home', 'End',
        'PageUp', 'PageDown', 'Backspace', 'Delete', 'Escape'];
    let run = null;   // { el, keys: [{ k, t, before }], scan }
    // A change the run's keys made, waiting for them to be judged (r3-1), and the timer
    // that reads it once the run has gone 2 s without a key.
    let waiting = null;
    let waitTimer = null;
    const readNow = () => {
        if (waitTimer) { clearTimeout(waitTimer); waitTimer = null; }
        if (!waiting) return;
        const sel = waiting;
        waiting = null;
        read(sel);
    };
    const dropWait = () => {
        if (waitTimer) { clearTimeout(waitTimer); waitTimer = null; }
        waiting = null;
    };
    const endRun = () => { run = null; readNow(); };
    const scanState = () => ((typeof state !== 'undefined') ? state : window.state) || null;
    // Before the dropdown's own change handler: a change made by keys not judged yet does
    // nothing now (`read` does it once they are).
    root.addEventListener('change', (e) => {
        const sel = e.target;
        if (!run || run.el !== sel || !sel || !names[sel.id]) return;
        e.stopImmediatePropagation();
        waiting = sel;
        if (waitTimer) clearTimeout(waitTimer);
        waitTimer = setTimeout(endRun, RESET_MS);
    }, true);
    root.addEventListener('focusout', (e) => {
        if (run && e.target === run.el) endRun();
    });
    root.addEventListener('keydown', (e) => {
        const sel = e.target;
        const S = window.fccSelectScan;
        if (!S || !sel || sel.tagName !== 'SELECT' || !names[sel.id] || e.isComposing) return;
        const now = Date.now();
        if (e.ctrlKey || e.altKey || e.metaKey || (e.key !== 'Enter' && (e.repeat || PERSON_KEYS.includes(e.key)))) {
            endRun();
            return;
        }
        const ongoing = !!(run && run.el === sel && run.keys.length
            && now - run.keys[run.keys.length - 1].t <= RESET_MS);
        if (e.key === 'Enter') {
            if (e.repeat) return;
            const keys = ongoing ? run.keys : [];
            const marked = ongoing && run.scan;
            run = null;
            if (!keys.length) {
                readNow();
                // A scanner set to end with CR LF sends a second Enter right after the
                // scan's, which the accumulator marked (window.enterIsAScan's 100 ms): the
                // scan's, with nothing left in the buffer to send.
                const st = scanState();
                if (st && st.lastScanEnterAt && now - st.lastScanEnterAt < 100) return;
                const buf = st && typeof st.scanBuffer === 'string' ? st.scanBuffer.trim() : '';
                if ((window.isScannerBurst && window.isScannerBurst()) || S.payload(buf)) return;   // a scan
                e.preventDefault();                // a person's Enter: it presses nothing here
                e.stopImmediatePropagation();
                if (window.clearScanBuffer) window.clearScanBuffer();
                return;
            }
            if (marked || S.burstAt(keys, now) || S.payload(S.textOf(keys))
                || !S.matches(sel, S.searchOf(keys, keys.length))) {
                const from = S.scanFrom(sel, keys);
                // Put back, its change reads the list as it now shows; with nothing to put
                // back, a change a person's jump before the scan made is read now.
                if (S.putBack(sel, keys[from].before, names[sel.id])) dropWait();
                else readNow();
                S.scanIsOnly(keys, from);
                return;                        // the scan accumulator has it
            }
            readNow();
            e.preventDefault();
            e.stopImmediatePropagation();
            if (window.clearScanBuffer) window.clearScanBuffer();
            return;
        }
        if (e.key.length !== 1) return;
        if (!ongoing) {
            run = null;
            readNow();                         // an earlier run's change, past its 2 s
            run = { el: sel, keys: [], scan: false };
        }
        run.keys.push({ k: e.key, t: now, before: sel.value });
        if (run.scan || e.key === ':' || e.key === '/') {
            run.scan = true;
            e.preventDefault();
        }
    });
};

// A scan's letters on a focused dropdown (Group 61's rule, the location editor's;
// shared since Group 70.4 d, when the Label Backlog's Type and Sort took it too). The
// scan accumulator skips only text fields, so a scan's letters reach a focused
// <select> and move it by the browser's typeahead ("ID:57" moved Sort to "ID
// Descending"). A caller records the keys typed on the dropdown, each `{k, t, before}`
// (its key, Date.now() and the dropdown's value before it), and asks these:
//   matches(sel, typed)  do these keys jump to one of its options, as the browser's
//                        typeahead reads them (the start of an option's text, or one
//                        letter again and again)?
//   burstAt(keys, now)   3 keys or more inside 150 ms at their end, `now` included;
//   searchOf(keys, end)  the search the typeahead holds after keys[end - 1]: the keys
//                        since its own 1 s reset;
//   scanFrom(sel, keys)  where a scan starts among them: after a pause that ends a
//                        person's jump to an option, else at the first;
//   putBack(sel, value, name)  the dropdown back to `value`, its `change` fired (the
//                        page reacts as to a person's pick), with one 4 s toast naming
//                        the control and the option ("Sort is back to …");
//   scanIsOnly(keys, from)  the accumulator's buffer trimmed to the dropdown's own keys
//                        from `from`, so a person's jump just before the scan isn't
//                        glued in front of it.
window.fccSelectScan = (() => {
    const BURST_MS = 150, TYPEAHEAD_MS = 1000;
    const payload = (txt) => !!(txt && window.looksLikeScanPayload && window.looksLikeScanPayload(txt));
    const textOf = (keys) => keys.map((x) => x.k).join('');
    const scanState = () => ((typeof state !== 'undefined') ? state : window.state) || null;
    const matches = (sel, typed) => {
        const t = String(typed || '').trim().toLowerCase();
        if (!t) return false;
        const texts = Array.from(sel.options || []).map(o => String(o.textContent || '').trim().toLowerCase());
        if (texts.some(x => x.startsWith(t))) return true;
        return /^(.)\1+$/.test(t) && texts.some(x => x.startsWith(t[0]));
    };
    const burstAt = (keys, now) => {
        let i = keys.length - 1;
        while (i > 0 && keys[i].t - keys[i - 1].t < BURST_MS) i--;
        return keys.length - i >= 3 && now - keys[i].t < BURST_MS;
    };
    const searchOf = (keys, end) => {
        let i = end - 1;
        while (i > 0 && keys[i].t - keys[i - 1].t <= TYPEAHEAD_MS) i--;
        return textOf(keys.slice(Math.max(0, i), end));
    };
    // After a pause (longer than the scan's own keys, twice over, and than a burst's
    // 150 ms) that ends a person's jump to an option, else at the first of them.
    const scanFrom = (sel, keys) => {
        for (let k = keys.length - 1; k > 0; k--) {
            let pace = 0;
            for (let j = k + 1; j < keys.length; j++) pace = Math.max(pace, keys[j].t - keys[j - 1].t);
            if (keys[k].t - keys[k - 1].t <= Math.max(BURST_MS, 2 * pace)) continue;
            const theirs = searchOf(keys, k);
            if (!payload(theirs) && matches(sel, theirs)) return k;
        }
        return 0;
    };
    const putBack = (sel, value, name) => {
        if (sel.value === value) return false;
        sel.value = value;
        sel.dispatchEvent(new Event('change', { bubbles: true }));
        const opt = sel.options[sel.selectedIndex];
        if (window.showToast) window.showToast(
            `${name || 'The dropdown'} is back to "${opt ? opt.textContent.trim() : value}": the scan's letters had changed it`,
            'info', 4000);
        return true;
    };
    const scanIsOnly = (keys, from) => {
        const st = scanState();
        const own = textOf(keys.slice(from));
        if (!st || typeof st.scanBuffer !== 'string' || st.scanBuffer === own || !st.scanBuffer.endsWith(own)) return;
        st.scanBuffer = own;
        st.scanStartTime = keys[from].t;
    };
    return { BURST_MS, TYPEAHEAD_MS, payload, textOf, matches, burstAt, searchOf, scanFrom, putBack, scanIsOnly };
})();

// Is this text one whole FCC label (Group 61)? A prefix the scan path reads
// (logic.resolve_scan; the weight capture keeps the same list) with something
// other than a blank after its ':' ("Shelf: top" and "LOC: here" are names),
// or a web address. A text box's keys are judged with it
// (installFieldScanCapture's `labels`): where in them a label starts is the
// capture's question, never this one's ("Grid:2" is no label: "ID" there is
// inside a word).
const LABEL_PREFIXES = ['LEGACY', 'SPOOL', 'LOC', 'LEG', 'OLD', 'SPL', 'FIL', 'CMD', 'ID'];
const WHOLE_LABEL = new RegExp('^(?:(?:' + LABEL_PREFIXES.join('|') + '):\\S.*|https?:\\/\\/\\S+)$', 'i');
window.fccIsLabel = (text) => WHOLE_LABEL.test(String(text == null ? '' : text));

// --- A SPOOL'S QR ON THE SCREEN (review 3, R3S-1; Derek, 2026-11-04, option (a)) ---
// What the QR on a spool's card holds: the scan buffer's cards (inv_cmd.js renderBuffer)
// and the Location Manager's (inv_loc_mgr.js, its ✋ PICK). SPL:<id>, never the printed
// label's ID:<id>. The scan path reads both as that spool, everywhere (logic.resolve_scan:
// a move, the buffer, an audit's find, the legacy picker's own-label match), but only a
// printed label's ID:, read by a scanner, is a label read (routes_scan._is_label_read):
// it confirms a missing label status and clears a "needs a label" flag. A QR read off the
// screen proves nothing about the label on the spool: it was the label's own text, so
// scanning a card confirmed a label in an audit and, outside one, took a flagged spool
// off the 🏷️ Backlog with no label printed. A label FCC prints keeps ID: (labels_csv.py).
window.fccSpoolCardQr = (id) => `SPL:${id}`;

// --- A FILAMENT'S ATTRIBUTE TAGS, BY THE SERVER'S ONE RULE (Group 66.6) ---
// spoolman_api._parse_filament_attrs_value, mirrored exactly (pinned against it by
// tests/test_filament_attrs_one_reading_66_6.py): a list is its text items, each as it
// is, never split; a JSON string holding a list is that list; any other string is a
// comma list (each piece trimmed, blanks and repeats dropped), so an old record's
// "Silk, Matte" is Silk and Matte; a JSON number is one tag, its text as written; JSON
// true / false / null, an object or any other value is no tag. It takes the wire form
// (/api/filaments) and FCC's parsed one (the details and spool reads) alike. Read only
// while code runs (the load-order canary): no top-level name of its own.
window.fccFilamentAttrs = (raw) => {
    const splitText = (text) => {
        const out = [];
        for (const piece of String(text).split(',')) {
            const tag = piece.trim();
            if (tag && !out.includes(tag)) out.push(tag);
        }
        return out;
    };
    const textItems = (list) => list.filter((x) => typeof x === 'string');
    if (raw == null || raw === '') return [];
    if (Array.isArray(raw)) return textItems(raw);
    if (typeof raw !== 'string') return [];
    let parsed;
    try { parsed = JSON.parse(raw); } catch (_) { return splitText(raw); }
    if (Array.isArray(parsed)) return textItems(parsed);
    if (typeof parsed === 'string') {
        let inner = null;
        try { inner = JSON.parse(parsed); } catch (_) { inner = null; }
        return Array.isArray(inner) ? textItems(inner) : splitText(parsed);
    }
    if (typeof parsed === 'number') return splitText(raw);
    return [];
};

// --- A PRUSAMENT TOTAL CORRECTION'S TWO KEEPS, IN WORDS (Group 66.10, call 1) ---
// Derek's rule (c), 2026-12-05: a spool's total corrected from its Prusament page keeps
// its used grams or its grams left (they can't both stay). The server works both out and
// picks one (`keep`, routes_scan._pm_keep_choices: the grams left when a scale gave them,
// else the used grams), and the two screens that offer it (the dashboard's matched
// window, Edit Spool's list of Prusament's values) say them in these words: each keep's
// line, and why the one picked for the person was picked. The why follows `keep.basis`
// (Group 66.10 review, A1 / A2): "scale" (FCC's last weighing of it was a scale reading
// whose grams left still stand), "typed" (its weight was last edited by hand: Set Used, or
// a reading saved with its empty weight skipped), "moved" (its grams left changed since
// it was weighed, in a way FCC can't place), "capped" (the scale read more than its total,
// so FCC could only record it as full: the check of the review's fixes, its round 3) or
// "none" (no scale reading on record; `weighed` is then null). An answer from an FCC before `basis` reads as "scale" when it
// carries a weighing, else "none", as it was worded then. A keep picked only because the
// other can't be made says no why: the greyed-out one says its reason. `grams` writes a
// weight ("765 g"). Read only while code runs: no top-level name of its own.
window.fccPrusaKeepWords = (keep, grams) => {
    const used = `Keep ${grams(keep.used.used)} used` + (keep.used.blocked ? '' : `: ${grams(keep.used.left)} left`);
    const left = (keep.left.left == null) ? 'Keep the grams left'
        : `Keep ${grams(keep.left.left)} left` + (keep.left.blocked ? '' : `: ${grams(keep.left.used)} used`);
    const pick = keep.default === 'left' ? 'left' : 'used';
    const basis = keep.basis || (keep.weighed ? 'scale' : 'none');
    const stamp = keep.weighed || {};
    const how = stamp.how || 'a weigh screen';
    const at = Number(stamp.at);
    let when = '';
    if (Number.isFinite(at) && at > 0) {
        try {
            when = new Date(at * 1000).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
        } catch (_) { when = ''; }
    }
    const on = `on ${how}` + (when ? ` (${when})` : '');
    let why = '';
    if (pick === 'left' && basis === 'scale' && !keep.left.blocked) {
        why = `Chosen because it was weighed ${on}, so its grams left came from the scale.`;
    } else if (pick === 'used' && !keep.used.blocked) {
        if (basis === 'none') why = 'Chosen because FCC has no scale reading of it on record.';
        else if (basis === 'typed') why = `Chosen because its weight was last edited by hand, ${on}, not read off a scale.`;
        else if (basis === 'moved') why = `Chosen because its grams left changed after it was weighed ${on}, in a way FCC can't place.`;
        else if (basis === 'capped') why = `Chosen because the scale read more than its total when it was weighed ${on}, so FCC could only record it as full.`;
    }
    // Group 66.10's picture walk (Derek, 2026-12-06, walk 1: "Only FCC's pick"): the screens
    // show the keep picked alone, as one plain line saying why (`said`), and "Change how…"
    // shows the two keeps above (walk 3: "Keeps its 999.6 g used, so 12.4 g left (FCC has no
    // scale reading of it on record)."). A keep picked only because the other can't be made
    // says the other's reason instead.
    const c = keep[pick] || {};
    let said = '';
    if (!c.blocked && c.used != null && c.left != null) {
        const keeps = pick === 'left'
            ? `Keeps its ${grams(c.left)} left, so ${grams(c.used)} used`
            : `Keeps its ${grams(c.used)} used, so ${grams(c.left)} left`;
        let because = '';
        if (pick === 'left' && basis === 'scale') because = `weighed on the scale${when ? `, ${when}` : ''}`;
        else if (pick === 'used') {
            if (basis === 'none') because = 'FCC has no scale reading of it on record';
            else if (basis === 'typed') because = 'its weight was last edited by hand, not read off a scale';
            else if (basis === 'moved') because = "its grams left changed after it was weighed, in a way FCC can't place";
            else if (basis === 'capped') because = 'the scale read more than its total, so FCC could only record it as full';
        }
        const other = keep[pick === 'left' ? 'used' : 'left'] || {};
        said = because ? `${keeps} (${because}).` : (other.blocked ? `${keeps}. ${other.blocked}` : `${keeps}.`);
    }
    return { used, left, pick, why, said };
};

// --- A SCAN TYPED ON A RADIO (Group 66.10 review, B5 / E1) ---
// The scan accumulator (scripts.html) leaves every key typed on a radio to the radio, so a
// label scanned while one had the keyboard (a keep choice of a Prusament total, right
// after a click on it) was lost, with nothing said. A radio marked `data-fcc-scan-radio`
// reads its own scans, as the Low stock reasons do (inv_stock.js, whose comment says why
// each rule is there): characters typed on it and then Enter are a scan, sent to the scan
// path; a person's keys stay the radio's (the arrows and Space choose, and an Enter on its
// own, or after one key typed 500 ms or more before it, is a person's). A Space while the
// keys typed hold a ':' or '/' is the label's (a place id may hold a Space); a key a person
// moves with, any other Space, a click, and a pause over 2 s start afresh.
// A window whose keys never reach the page (SweetAlert2 stops them at its popup) marks its
// popup `data-fcc-scan-keys`, and a scan typed on one of its buttons is read the same way
// (Group 73: its Enter pressed Force Move, and the spool went to the place picked there).
(() => {
    const keys = { buf: '', first: 0, last: 0 };
    const PERSON = ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Tab', 'Home', 'End',
        'PageUp', 'PageDown', 'Backspace', 'Delete', 'Escape'];
    const inPopup = (t) => !!t.closest('[data-fcc-scan-keys]') && !t.matches('input, textarea, select');
    const onRadio = (t) => !!(t && t.matches && (t.matches('input[type="radio"][data-fcc-scan-radio]') || inPopup(t)));
    document.addEventListener('keydown', (e) => {
        if (!onRadio(e.target)) { keys.buf = ''; return; }
        if (e.ctrlKey || e.altKey || e.metaKey) return;
        const now = Date.now();
        const fresh = !!keys.buf && now - keys.last <= 2000;
        if (e.key === 'Enter') {
            const buf = fresh ? keys.buf : '';
            const elapsed = now - keys.first;
            const since = now - keys.last;
            keys.buf = '';
            if (!buf.trim() || (buf.length < 2 && since >= 500)) return;      // a person's Enter
            e.preventDefault();
            e.stopImmediatePropagation();
            // A scanner set to end with CR LF sends a second Enter: it is the scan's too.
            const st = (typeof state !== 'undefined') ? state : window.state;
            if (st) st.lastScanEnterAt = now;
            // The check of the review's fixes ([13]): in its turn, as the accumulator sends a
            // scan it read (scripts.html, window.sendScanAsRead): straight to processScan, it
            // went out while the scan before it was still answered, and a slot label could be
            // answered before the spool scanned just before it (Group 57 review, round 11).
            const source = elapsed < 150 ? 'barcode' : 'keyboard';
            if (typeof window.sendScanAsRead === 'function') window.sendScanAsRead(buf.trim(), source);
            else if (typeof window.processScan === 'function') window.processScan(buf.trim(), source);
            return;
        }
        if (e.key === ' ' && fresh && /[:/]/.test(keys.buf)) {
            e.preventDefault();
            keys.buf += ' ';
            keys.last = now;
            return;
        }
        if (e.key === ' ' || PERSON.includes(e.key)) { keys.buf = ''; return; }
        if (e.key.length !== 1) return;
        if (!fresh) { keys.buf = ''; keys.first = now; }
        keys.buf += e.key;
        keys.last = now;
    }, true);
    document.addEventListener('pointerdown', () => { keys.buf = ''; }, true);
})();

// --- INITIALIZATION HELPERS ---
const acquireLock = async () => {
    if ('wakeLock' in navigator) {
        try {
            wakeLock = await navigator.wakeLock.request('screen');
            console.log("🔌 Native WakeLock acquired.");
        } catch (err) {
            console.log("Native WakeLock failed.", err);
        }
    }
};

let noSleepInstance = null;
const enableWakeLocks = async () => {
    await acquireLock(); // Fire native lock again now that we have a gesture!
    if (window.NoSleep && !noSleepInstance) {
        noSleepInstance = new window.NoSleep();
        noSleepInstance.enable();
        console.log("🎬 NoSleep.js armed via user interaction.");
    }
};

const requestWakeLock = async () => {
    // 1. Try to acquire immediately (works on some mobile browsers without gesture)
    await acquireLock();

    // 2. Setup NoSleep.js fallback AND Native WakeLock via explicit user interaction.
    // Modern desktop browsers (Chrome/Edge on laptops) strictly block both WakeLock and Autoplay Video (NoSleep) 
    // unless the user has physically clicked the page first.
    const firstInteract = async () => {
        await enableWakeLocks();
        // We only need to catch the *first* interaction to bypass the security wall.
        document.removeEventListener('click', firstInteract, false);
        document.removeEventListener('touchstart', firstInteract, false);
        document.removeEventListener('keydown', firstInteract, false);
    };

    document.addEventListener('click', firstInteract, false);
    document.addEventListener('touchstart', firstInteract, false);
    document.addEventListener('keydown', firstInteract, false);
};

// --- UI HELPERS ---
// Fire-and-forget client-side Activity Log write. Use this for toasts
// raised by paths that DIDN'T go through a backend endpoint that already
// logs — e.g. network errors, frontend-only validation, fallback flows.
// The Activity Log is now the authoritative record of what happened; if
// a toast isn't mirrored there, shortening toast durations would actively
// hide information from the user.
const logClientEvent = (msg, level = 'INFO') => {
    try {
        fetch('/api/log_event', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ msg, level }),
        }).catch(() => { /* best effort */ });
    } catch (e) { /* best effort */ }
};
window.logClientEvent = logClientEvent;

// L271 Phase 3.5 (review fix #3): HTML/attribute escape for any user-controlled
// value interpolated into innerHTML (LocationID + Name come from free-text edit
// fields and from Spoolman-native location names — stored-XSS sources). Escapes
// both text and attribute contexts; for JS-string contexts (onclick) we use
// delegated listeners instead (see scripts.html location-table handler).
const escHtml = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
));
const escAttr = escHtml;
window.escHtml = escHtml;
// Export escAttr too — cross-module callers (e.g. the Group-34 parent tree
// picker in inv_loc_mgr.js) reach it via window; without this a
// `window.escAttr || identity` fallback silently disables attribute escaping
// (stored-XSS via a LocationID interpolated into a data-* attribute).
window.escAttr = escAttr;

// 23.4 — Shared delete-sentinel for clearing a Spoolman `extra` field. The
// backend merge (spoolman_api._merge_extras_with_existing) treats an OMITTED
// key as "keep" so partial PATCHes don't wipe siblings, and so does Spoolman
// 0.26+ itself; a key whose value is THIS sentinel is the explicit "clear this
// extra" signal (the server writes the value that clears that field type, and
// never forwards the sentinel). Every edit surface that lets the user blank an
// extra (edit-filament and its pencils, wizard spool-edit, vendor edit) sends
// this instead of dropping the key client-side: a dropped key is KEPT (2026-10-21,
// Spoolman 0.27). MUST match spoolman_api.DELETE_EXTRA_SENTINEL.
window.FCC_DELETE_EXTRA = '__FCC_DELETE_EXTRA__';

// How long a toast stays when its caller names no time (Group 71.6): long enough to read.
// It was 2 s whatever it said, so an error raised without one was gone before anyone read
// it. A caller's own time wins; an error's is 7 s at least (tests/test_toast_durations.py).
const TOAST_MS = { error: 7000, warning: 7000, success: 4000, info: 4000 };

// --- A CLICK ON A TOAST CLEARS IT AND GOES NO FURTHER (Group 71.6b; Derek, 2026-12-26, (a)) ---
// The toast layer took no pointer at all, so "Click to dismiss" pressed whatever lay under the
// toast: on a red one over a box's slots it put a spool in one, and the toast stayed. A toast
// takes the pointer now (global.css; the space between two lets a click through), and nobody
// hears a press on one but the page's capture-phase listeners of its pointerdown
// (fccShieldNextPress's recorder, on window as these are). Its mousedown does nothing, so the keyboard stays
// in the box it was in. The second press of its double click is shielded, or it would land on
// what lay under the toast; a quick run of presses that began on something else (a double click
// that raised the toast, or closed what lay over it) clears nothing. A press that began on the
// page is the page's to its end, whatever comes up under it.
//
// The stack stands in the middle of the page, so a toast that joins it or leaves it moves the rest
// from under a click on its way: to one of them, or to what one has just uncovered. So (Group 71's
// review) a press goes by how the stack stood before the first change of the last TOAST_CHANGED_MS
// (`_toastAt`), because nobody sees a change and presses by it sooner:
// - where a toast was, it is that toast's, wherever it is now. Once that one has gone, it is the
//   page's, unless another toast lies there now: nobody aimed at what the two have covered;
// - anywhere else it is the page's, whatever has come up there: they all let presses through that
//   long.
// One a person clears leaves its room to the others until TOAST_ROOM_MS after the last of them, or
// until another comes or ends, so they stay put while they are cleared one by one. One that ends
// by itself, gone from sight at once, keeps the presses of its first TOAST_ENDED_MS.
const TOAST_CHANGED_MS = 400;      // as the print queue's window holds a press off what has just moved
const TOAST_ROOM_MS = 1000;
const TOAST_ENDED_MS = 200;
let _toastsStood = [];             // how they stood before each change: { toasts: [{ el, place }], letting: what lets presses through since }
let _toastRooms = [];              // what those a person cleared have left in the stack, and the timer that closes them
let _toastRoomsEnd = 0;
let _toastPress = null;            // the last press, when it was a toast's: { el, clears, at }
const _toasts = (which) => Array.from((document.getElementById('toast-container') || {}).children || [])
    .filter((el) => /\btoast-msg\b/.test(el.className) && which(el.style));
const _toastsTaking = () => _toasts((style) => !style.pointerEvents);      // up, or over a moment ago
const _stillLetting = (stood) => stood.letting.some((a) => a.playState !== 'finished');
// Where a toast stands in the stack: it is drawn smaller while it pops in.
const _placeOf = (el) => {
    const c = document.getElementById('toast-container').getBoundingClientRect();
    const left = c.left + el.offsetLeft, top = c.top + el.offsetTop;
    return { left, top, right: left + el.offsetWidth, bottom: top + el.offsetHeight };
};
const _pressIn = (e, place) => e.clientX >= place.left && e.clientX <= place.right
    && e.clientY >= place.top && e.clientY <= place.bottom;
// Every change of the stack is made here.
const _changeToasts = (change) => {
    const toasts = _toastsTaking().map((el) => ({ el, place: _placeOf(el) }));
    change();
    _toastRooms.splice(0).forEach((room) => room.remove());
    const letting = _toastsTaking().filter((el) => !!el.animate).map((el) => el.animate({ pointerEvents: ['none', 'none'] }, TOAST_CHANGED_MS));
    _toastsStood = _toastsStood.filter(_stillLetting).concat({ toasts, letting });
};
// `ended`: its time is over. Else a person cleared it (a click, an Escape, a screen reader's press).
const _clearToast = (el, ended) => {
    if (el.style.opacity === '0') return;
    el.style.opacity = '0';
    // On its way out it catches nothing, but for a click that was on its way to it (above).
    if (ended) setTimeout(() => { el.style.pointerEvents = 'none'; }, TOAST_ENDED_MS);
    else {
        el.style.pointerEvents = 'none';
        clearTimeout(_toastRoomsEnd);
        _toastRoomsEnd = setTimeout(() => _changeToasts(() => {}), TOAST_ROOM_MS);
    }
    setTimeout(() => {
        if (ended || !_toasts((style) => style.opacity !== '0').length) {
            _changeToasts(() => el.remove());
            return;
        }
        const room = document.createElement('div');
        room.className = 'toast-room';
        room.style.cssText = `height:${el.offsetHeight}px;margin-bottom:${getComputedStyle(el).marginBottom}`;
        el.replaceWith(room);
        _toastRooms.push(room);
    }, 300);
};
// The toasts up now, taken off for a question that opens over them (Group 72); the function it
// returns says them again, each for its whole time.
const _holdToasts = () => {
    const up = _toastsTaking().filter((el) => el.style.opacity !== '0' && el._fccSaid);
    up.forEach((el) => _clearToast(el, true));
    return () => up.forEach((el) => showToast(...el._fccSaid));
};
// Whether a toast would be on top at a spot: an overlay lies over them, and keeps its presses.
const _toastsLieOnTopAt = (x, y) => {
    const c = document.getElementById('toast-container');
    const b = c.getBoundingClientRect();
    const spot = document.createElement('i');
    spot.style.cssText = `position:absolute;left:${x - b.left - 1}px;top:${y - b.top - 1}px;width:3px;height:3px;pointer-events:auto`;
    c.appendChild(spot);
    const on = document.elementFromPoint(x, y) === spot;
    spot.remove();
    return on;
};
// The toast a press is for (above), or null: the page's.
const _toastAt = (e) => {
    const now = _toastsTaking().find((el) => _pressIn(e, _placeOf(el)));
    const before = _toastsStood.find(_stillLetting);
    const el = before ? (before.toasts.find((t) => _pressIn(e, t.place)) || {}).el : now;
    return el && (!el.style.pointerEvents || now) && _toastsLieOnTopAt(e.clientX, e.clientY) ? el : null;
};
(() => {
    if (typeof document === 'undefined' || typeof document.addEventListener !== 'function') return;
    const hear = window.fccHearFirst;
    hear('pointerdown', (e) => {
        const el = _toastAt(e);
        const press = e.button > 0 ? {} : window.fccLastPress();       // the recorder hears no right or middle press
        press.onToast = !!el && (!press.first || press.first.onToast);
        // One that has gone already is cleared: its place only keeps this press from the page.
        _toastPress = el && { el, clears: press.onToast && !el.style.pointerEvents, at: [e.clientX, e.clientY] };
        // The page's: the toasts let it through (global.css) till its click, or till the next press.
        document.body.classList.toggle('fcc-press-on-page', !el);
    });
    hear('click', (e) => { if (e.detail) document.body.classList.remove('fcc-press-on-page'); });      // not a key's or code's
    const root = document.documentElement;
    if (root && typeof root.addEventListener === 'function') {
        root.addEventListener('pointerdown', (e) => { if (_toastPress) e.stopImmediatePropagation(); }, true);
    }
    ['mousedown', 'pointerup', 'mouseup', 'click', 'dblclick'].forEach((type) => hear(type, (e) => {
        if (!_toastPress || (type === 'click' && !e.detail)) return;       // a click from a key or from code: no press
        const { el, clears, at } = _toastPress;
        // What the browser does by itself: the keyboard moved, a box ticked, a link followed.
        if (type === 'mousedown' || type === 'click') e.preventDefault();
        e.stopImmediatePropagation();
        const letGoThere = () => _pressIn(e, _placeOf(el))
            || Math.max(Math.abs(e.clientX - at[0]), Math.abs(e.clientY - at[1])) <= 16;
        if (type === 'click' && clears && letGoThere()) {
            window.fccShieldNextPress();
            _clearToast(el);
        }
    }));
})();

const TOAST_LONG_CHARS = 45;        // more is a long toast, in smaller text on a phone (global.css, Group 71.7)
// `spools` (Group 72): each "#42" it knows is drawn with its swatch and name (fccNameSpools).
const showToast = (msg, type = 'info', duration, spools = null) => {
    const stays = Number.isFinite(duration) ? duration : (TOAST_MS[type] || TOAST_MS.info);
    let c = document.getElementById('toast-container');
    if (!c) { c = document.createElement('div'); c.id = 'toast-container'; document.body.appendChild(c); }
    const el = document.createElement('div');
    el.className = 'toast-msg toast-' + type;
    el._fccSaid = [msg, type, stays, spools];
    el.innerText = msg;
    if (spools) el.innerHTML = fccNameSpools(msg, spools, { size: 26, edge: '#fff' });
    // Its names counted; no dataset, no textContent: a node test's stand-in.
    if (el.dataset && (el.textContent || String(msg)).length > TOAST_LONG_CHARS) el.dataset.long = '1';
    const borderByType = { error: '#f44', warning: '#fc0', success: '#0f0', info: '#00d4ff' };
    el.style.borderColor = borderByType[type] || borderByType.info;
    el.style.cursor = 'pointer';
    el.title = 'Click to dismiss';
    // Click anywhere on the toast dismisses it immediately. The Activity
    // Log is the durable record — toasts are just "here, now" feedback,
    // so getting them out of the way on a click is a clean UX.
    // From code or a screen reader: a pointer's click never gets here (above).
    el.addEventListener('click', (e) => { e.stopPropagation(); _clearToast(el); });
    _changeToasts(() => c.appendChild(el));
    const dismiss = () => _clearToast(el, true);
    setTimeout(dismiss, stays);
};
// `showToast` is a top-level `const` in this classic (non-module) script, so it
// lives in the global LEXICAL environment — bare `showToast(...)` resolves, but
// `window.showToast` did NOT, silently no-op'ing every guarded
// `if (window.showToast) window.showToast(...)` caller (inv_config.js,
// inv_settings.js, duplicate_picker.js). Publish it so those toasts actually fire.
window.showToast = showToast;

// --- Escape-to-dismiss for toasts (buglist 2026-05-30 wizard/attribute bullet:
// "hitting escape on a toast should cancel the toast"). Escape priority ladder:
//   1. an open mountOverlay owns Escape (it closes itself via its OWN
//      capture-phase handler — we yield to it),
//   2. otherwise a visible toast intercepts Escape and dismisses the newest one,
//   3. otherwise Escape falls through untouched to whatever else handles it
//      (a Bootstrap modal's Escape-to-close, the Location Manager handler, etc).
//
// We register a single capture-phase listener on `document` so it runs BEFORE
// Bootstrap's bubble-phase modal keydown — that's what lets a toast win over a
// modal-close when both are on screen (Derek's case: an info/error toast raised
// from inside the open wizard). The event is only consumed when we actually
// dismiss a toast, so overlays and modals keep their normal Escape behavior
// whenever no toast is up. inv_core loads before any overlay mounts, so this
// capture handler is ordered ahead of overlay ones — the overlay-present
// early-return below correctly yields the still-propagating event to the
// overlay's own (later-registered) capture handler.
if (!window.__fccToastEscapeBound) {
    window.__fccToastEscapeBound = true;
    document.addEventListener('keydown', (e) => {
        if (e.key !== 'Escape') return;
        // A mountOverlay is the foreground dialog — let its handler close it.
        if (document.querySelector('[data-overlay-mount="1"]')) return;
        const c = document.getElementById('toast-container');
        if (!c) return;
        // If ANY toast element is still on screen — INCLUDING one mid fade-out
        // (opacity 0 but not yet removed) — Escape belongs to the toasts, not the
        // background modal. This closes the race Derek flagged: an Escape pressed
        // "just as a toast cleared" must NOT leak through and dismiss a background
        // modal. We consume the keypress for the whole ~300ms fade window; once
        // the DOM node is gone, Escape falls through to the modal as normal.
        const toasts = Array.from(c.querySelectorAll('.toast-msg'));
        if (!toasts.length) return;  // none present → don't swallow Escape
        e.preventDefault();
        e.stopImmediatePropagation();  // keep the underlying modal open
        // Dismiss the newest toast that isn't already fading. If every toast is
        // mid-fade there's nothing left to dismiss — but we've still safely
        // consumed the keypress so it can't reach the modal.
        const live = toasts.filter((t) => t.style.opacity !== '0');
        // Not through a click: the page's own listeners heard that one, and a key shields no press.
        if (live.length) _clearToast(live[live.length - 1]);
    }, true);
}

// --- PRINTER CHECK (Group 39.3) ---
// "⏳ Checking XL…" whenever FCC waits on a printer. The probe can take ~2 s for a
// powered-down printer and ~4 s for a wrong key, and the screen used to show
// nothing new. One pinned pill for clicks and scans alike (a scan has no pressed
// control to spin): it shows after PRINTER_CHECK_DELAY_MS (a fast answer never
// flashes it), goes when the probe settles, and on a client timeout says the
// printer didn't answer and logs a WARNING. Deliberately NOT a .toast-msg:
// Escape dismisses the newest toast, and the pill must never swallow an Escape
// meant for a modal. Server-side waits label the processing dim instead
// (setProcessing's `label`, from printerLabelForTarget).
const PRINTER_CHECK_DELAY_MS = 300;
const PRINTER_CHECK_TIMEOUT_MS = 3000;
window.PRINTER_CHECK_DELAY_MS = PRINTER_CHECK_DELAY_MS;
window.PRINTER_CHECK_TIMEOUT_MS = PRINTER_CHECK_TIMEOUT_MS;
let _printerPillGen = 0;
const _printerCheckPill = (text, tone) => {
    let pill = document.getElementById('fcc-printer-check-pill');
    if (!text) { if (pill) pill.remove(); return; }
    if (!pill) {
        pill = document.createElement('div');
        pill.id = 'fcc-printer-check-pill';
        pill.setAttribute('role', 'status');
        pill.style.cssText = 'position:fixed; top:14px; left:50%; transform:translateX(-50%); z-index:11000;'
            + ' padding:6px 16px; border-radius:16px; font-weight:bold; font-size:0.95rem;'
            + ' box-shadow:0 2px 10px rgba(0,0,0,0.5); pointer-events:none;';
        document.body.appendChild(pill);
    }
    const warn = tone === 'warn';
    pill.textContent = text;
    pill.style.background = warn ? '#4a3200' : '#1f3b57';
    pill.style.color = warn ? '#ffd27a' : '#cfe6ff';
    pill.style.border = warn ? '1px solid #ffb74d' : '1px solid #5ba7e8';
};

// Resolve to what `promise` resolves to, or to `fallback` when it rejects or
// the client gives up after `timeoutMs` (then the pill warns and a WARNING is
// logged). The probe fails open either way: callers never block a move on it.
window.withPrinterCheck = (printerName, promise, { timeoutMs = PRINTER_CHECK_TIMEOUT_MS, fallback = null } = {}) => {
    const name = printerName || 'the printer';
    const gen = ++_printerPillGen;
    const showTimer = setTimeout(() => { if (gen === _printerPillGen) _printerCheckPill(`⏳ Checking ${name}…`); },
        PRINTER_CHECK_DELAY_MS);
    let giveUpTimer = null;
    const giveUp = new Promise((resolve) => { giveUpTimer = setTimeout(() => resolve({ __timedOut: true }), timeoutMs); });
    return Promise.race([Promise.resolve(promise).catch(() => fallback), giveUp]).then((v) => {
        clearTimeout(showTimer);
        clearTimeout(giveUpTimer);
        if (v && v.__timedOut) {
            if (gen === _printerPillGen) {
                _printerCheckPill(`⚠️ ${name} didn't answer — FCC couldn't check whether it is printing`, 'warn');
                setTimeout(() => { if (gen === _printerPillGen) _printerCheckPill(null); }, 4000);
            }
            if (window.logClientEvent) window.logClientEvent(
                `⚠️ ${escHtml(name)} didn't answer within ${Math.round(timeoutMs / 1000)} s — FCC couldn't check whether it is printing`,
                'WARNING');
            return fallback;
        }
        if (gen === _printerPillGen) _printerCheckPill(null);
        return v;
    });
};

// /api/printer_state, telling "idle" apart from "couldn't ask":
// {active, known, reason, state, printer_name}. `reason` is the route's
// (no_credentials, prusalink_unreachable, not_in_printer_map, ...).
window.fetchPrinterStateDetailed = (toolheadLocId) => {
    const none = (reason) => ({ active: false, known: false, reason, state: null, printer_name: null });
    if (!toolheadLocId) return Promise.resolve(none('no_toolhead'));
    return fetch(`/api/printer_state/${encodeURIComponent(toolheadLocId)}`)
        .then(r => (r.ok ? r.json() : null))
        .then(d => (d ? {
            active: !!(d.known && d.is_active),
            known: !!d.known,
            reason: d.reason || null,
            state: d.state || null,
            printer_name: d.printer_name || null,
        } : none('http_error')))
        .catch(() => none('unreachable'));
};

// The printer that owns a head, so the pill can name it before the probe
// answers: state.printerMap ({name: [{location_id}]}) when a view loaded it,
// else the Printer rows in state.allLocations (Group 39 review, frontend-13:
// only the Feeds editor and a toolhead's Quick-Swap view fill printerMap, so a
// fresh dashboard's dim named no printer). A Printer row carries Name and
// toolheads[].location_id; a dual-role printer (the Core One) is its own head.
// null when unknown.
window.printerNameForHead = (locId) => {
    const id = String(locId || '').toUpperCase();
    if (!id) return null;
    const pm = (typeof state !== 'undefined' && state && state.printerMap) || null;
    if (pm) {
        for (const [name, heads] of Object.entries(pm)) {
            if ((heads || []).some(h => String((h && h.location_id) || '').toUpperCase() === id)) return name;
        }
    }
    const rows = (typeof state !== 'undefined' && state && Array.isArray(state.allLocations)) ? state.allLocations : [];
    for (const row of rows) {
        if (!row || row.Type !== 'Printer') continue;
        const heads = Array.isArray(row.toolheads) ? row.toolheads : [];
        if (String(row.LocationID || '').toUpperCase() === id
            || heads.some(h => String((h && h.location_id) || '').toUpperCase() === id)) {
            return row.Name || row.LocationID;
        }
    }
    return null;
};

// --- WHICH PICKER A LOCATION NEEDS (Group 40.4 / 40.5) ---
// The browser's copy of locations_db.is_printer_row_not_head, the one
// classifier the engine's refusal (40.0a) and Eject All's (41.1) use: a Printer
// row that isn't itself one of its printer's toolheads (XL, RCOI, or a printer
// whose heads aren't set up yet). A Printer row is its own head only when some
// Printer row's toolheads[] lists it (the old dual-role Core One). `rows`: the
// location rows to read (default state.allLocations).
window.isPrinterRowNotHead = (row, rows = null) => {
    if (!row || String(row.Type || '').trim().toLowerCase() !== 'printer') return false;
    const id = String(row.LocationID || '').trim().toUpperCase();
    const all = Array.isArray(rows) ? rows
        : ((typeof state !== 'undefined' && state && Array.isArray(state.allLocations)) ? state.allLocations : []);
    return !all.some(r => r && String(r.Type || '').trim().toLowerCase() === 'printer'
        && (Array.isArray(r.toolheads) ? r.toolheads : [])
            .some(t => String((t && t.location_id) || '').trim().toUpperCase() === id));
};
// A place's row by its id: as written first, else whatever its case, which is how the
// server finds one. A spool's Location is Spoolman's own text ("lr-mdb-1" typed there),
// and a scan's answer and the heartbeat give an id in capitals. Null when there is none.
window.fccPlaceRow = (id) => {
    const rows = state.allLocations || [];
    const up = String(id == null ? '' : id).trim().toUpperCase();
    return rows.find((l) => l.LocationID === id)
        || (up && rows.find((l) => String(l.LocationID == null ? '' : l.LocationID).trim().toUpperCase() === up)) || null;
};
// A multi-slot Dryer Box (the box picker's rows); and a single-slot one,
// locations_db._is_single_slot_dryer_box's rule (Max Spools "1" or "0"; a blank
// isn't managed).
window.isMultiSlotBox = (row) => !!row && row.Type === 'Dryer Box' && (parseInt(row['Max Spools'], 10) || 0) > 1;
window.isSingleSlotBox = (row) => {
    if (!row || row.Type !== 'Dryer Box') return false;
    const raw = String(row['Max Spools'] == null ? '' : row['Max Spools']).trim();
    const n = parseInt(raw, 10);
    return raw !== '' && !isNaN(n) && n <= 1;
};

// --- WHICH TYPES ARE TOOLHEADS (Group 53.1) ---
// The browser's copy of locations_db.TOOLHEAD_TYPES, and its only one:
// tests/test_toolhead_types_one_list.py keeps the two equal and fails on another
// quoted copy of a head Type in the page's scripts, or a test of a Type for a
// head Type's words (its rules 2 and 3). A row is a head when its Type is exactly
// one of these: the server reads every row's Type by one rule as it loads the
// locations file (locations_db.canonical_type, Group 71.4), so one typed
// ' dryer box ' reaches the page as 'Dryer Box' and no test here needs to allow
// for spacing or case. Never a
// substring: a custom "Toolbox" or "MMU Buffer" is no head. Call the helpers
// when the code runs; never copy the list or keep it from load. The block
// defines window properties only (a top-level name here would be shared with
// every module), and the node harnesses lift it out between its two marker lines.
// @fcc-toolhead-types:begin
window.TOOLHEAD_TYPES = Object.freeze(['Tool Head', 'MMU Slot', 'No MMU Direct Load']);
window.isToolheadType = (type) => window.TOOLHEAD_TYPES.includes(String(type == null ? '' : type).trim());
// A head, or a Printer row (locations_db.PRINTER_ROW_TYPE).
window.isHeadOrPrinterType = (type) => window.isToolheadType(type)
    || String(type == null ? '' : type).trim() === 'Printer';
// A row that holds one spool because it is a head: a toolhead, or a printer that is its
// own only head (the old Core One shape). Eject mode's place scans and the "two spools on
// one head" banner each kept a copy (Group 71.4).
window.isOneSpoolHeadRow = (row) => {
    if (!row || !window.isHeadOrPrinterType(row.Type)) return false;
    if (window.isToolheadType(row.Type)) return true;
    const id = String(row.LocationID || '').toUpperCase();
    const heads = (row.toolheads || []).map((t) => String((t && t.location_id) || '').toUpperCase()).filter(Boolean);
    return heads.length > 0 && heads.every((h) => h === id);
};
// @fcc-toolhead-types:end

// A client probe of a head, with the pill and the timeout race (every client
// probe gets it; doAssign's used to wait on the server with no cap).
window.checkPrinterForHead = (locId, { timeoutMs = PRINTER_CHECK_TIMEOUT_MS } = {}) => {
    const name = window.printerNameForHead(locId) || locId;
    return window.withPrinterCheck(name, window.fetchPrinterStateDetailed(locId), {
        timeoutMs,
        fallback: { active: false, known: false, reason: 'timeout', state: null, printer_name: name },
    });
};

// The one line an overlay adds when FCC couldn't ask the printer, or '' when it
// could (or the target isn't a printer head). No login is not "unreachable":
// the fix is entering it, not checking the network.
window.printerCheckNote = (detail, fallbackName) => {
    if (!detail || detail.known || detail.reason === 'not_in_printer_map' || detail.reason === 'no_toolhead') return '';
    const name = detail.printer_name || fallbackName || 'the printer';
    if (detail.reason === 'no_credentials') {
        return `ℹ️ FCC has no login for ${name}: add it in ⚙️ Settings, under 🔌 Printer Connections.`;
    }
    return `ℹ️ Couldn't reach ${name} — FCC can't tell whether it is printing.`;
};

// The dim's label for a server-side wait that implies a printer: a toolhead
// gives its printer; a Dryer Box slot gives its bound head's printer. null
// (no label, the dim exactly as before) when no printer is implied.
window.printerLabelForTarget = (locId, slot = null) => {
    const id = String(locId || '').toUpperCase();
    if (!id) return null;
    let head = id;
    const rows = (typeof state !== 'undefined' && state && state.allLocations) || [];
    const row = rows.find(l => String(l.LocationID || '').toUpperCase() === id);
    if (row && row.Type === 'Dryer Box') {
        const extra = (row.extra && typeof row.extra === 'object') ? row.extra : {};
        const targets = (extra.slot_targets && typeof extra.slot_targets === 'object') ? extra.slot_targets : {};
        head = slot != null ? (targets[String(slot)] || null) : null;
    }
    const name = head ? window.printerNameForHead(head) : null;
    return name ? `⏳ Checking ${name}…` : null;
};

// `opts.label` (Group 39.3): a label centred on the dim after
// PRINTER_CHECK_DELAY_MS, naming the printer FCC waits on. No label leaves the
// dim exactly as before; the old one-argument call still works.
const setProcessing = (s, opts = {}) => {
    let ov = document.getElementById('processing-overlay');
    if (!ov) { ov = document.createElement('div'); ov.id = 'processing-overlay'; ov.style.cssText = "display:none; position:fixed; top:0; left:0; width:100%; height:100%; background:rgba(0,0,0,0.5); z-index:9999;"; document.body.appendChild(ov); }
    state.processing = s; ov.style.display = s ? 'block' : 'none';
    clearTimeout(setProcessing._labelTimer);
    const old = ov.querySelector('.fcc-processing-label');
    if (old) old.remove();
    if (s && opts && opts.label) {
        setProcessing._labelTimer = setTimeout(() => {
            if (!state.processing) return;
            const el = document.createElement('div');
            el.className = 'fcc-processing-label';
            el.setAttribute('role', 'status');
            el.textContent = opts.label;
            el.style.cssText = 'position:absolute; top:50%; left:50%; transform:translate(-50%,-50%);'
                + ' background:#1f3b57; color:#cfe6ff; border:1px solid #5ba7e8; padding:10px 18px;'
                + ' border-radius:18px; font-weight:bold; font-size:1.05rem;';
            ov.appendChild(el);
        }, PRINTER_CHECK_DELAY_MS);
    }
};

// UI-lockout guard (2026-06-12): fetch with a hard wall-clock timeout so a hung
// request — the only way an overlay-clearing .catch can be skipped — can't
// strand the z-index:9999 #processing-overlay (which gates ALL input). On
// timeout AbortSignal.timeout rejects the promise, so the caller's existing
// .catch / .finally clears state. ~15s is well above a healthy Spoolman /
// PrusaLink write. Use for any fetch whose handler toggles setProcessing.
window.fetchT = (url, opts = {}, ms = 15000) =>
    fetch(url, { ...opts, signal: opts.signal || AbortSignal.timeout(ms) });

// A GET's JSON answer, or why there is none, in words a person reads: { body, why }, one of them
// null. `so`: what the view can't do without it ("Bin 2's feeds can't be shown").
window.fccRead = (url, so) => window.fetchT(url).then(async (r) => {
    const body = await r.json().catch(() => null);
    if (r.ok && body) return { body, why: null };
    const said = r.ok ? "FCC's answer couldn't be read" : `FCC answered HTTP ${r.status}`;
    return { body: null, why: (body && body.msg) || `${said}, so ${so}. Try again in a moment.` };
}, () => ({ body: null, why: `FCC didn't answer, so ${so}. Try again in a moment.` }));

// Every printer's toolheads, { "<printer>": [{ location_id, position }, …] }: { printers, why }, one
// of them null. Kept in state.printerMap for a view that redraws; a window that opens reads them
// again (`fresh`: another browser may have added one). A read that failed is never kept, nor taken
// for "no printers": the page held an empty list until a reload, and every box's feeds drew as
// "— None".
window.fccPrinterMap = (fresh = false) => {
    if (state.printerMap && !fresh) return Promise.resolve({ printers: state.printerMap, why: null });
    return window.fccRead('/api/printer_map', "the toolheads can't be listed").then(({ body, why }) => {
        if (why) return { printers: null, why };
        state.printerMap = body.printers || {};
        return { printers: state.printerMap, why: null };
    });
};

// Why FCC refused to save a box's feeds, in words: its msg, else what is wrong with each slot's.
window.fccFeedsRefused = (body) => body.msg || (body.errors || [])
    .map((e) => `${e.slot === '*' ? '' : `Slot ${e.slot} → `}${e.target}: ${e.reason}`).join('; ') || body.error || 'FCC refused it.';

// L286 final: the click-to-toggle indicator is the only pause path. The
// old onmouseenter/onmouseleave hover-pause was removed in the dashboard
// template — it caused accidental pauses Derek didn't realize were active.
// `window.logsStickyPaused` mirrors `state.logsPaused`; kept as a separate
// flag so tests + future callers can probe the "user explicitly paused"
// signal without coupling to the polling internal.
window.logsStickyPaused = false;
const pauseLogs = (isPaused) => {
    state.logsPaused = isPaused;
    window.logsStickyPaused = isPaused;
    if (!isPaused) {
        // Resuming: the paused ticks kept storing the content hash without
        // rewriting the list, so an unchanged-hash payload would short-circuit
        // and leave the frozen DOM on screen. Drop the hash and force one
        // render so resume snaps straight to current state.
        state.lastLogHash = null;
        if (typeof updateLogState === 'function') updateLogState(true);
    }
    const el = document.getElementById('log-status');
    if (el) {
        if (isPaused) { el.innerText = "PAUSED ⏸ (click to resume)"; el.style.color = "#fc0"; el.classList.remove('text-light'); }
        else { el.innerText = "Auto-Refresh ON (click to pause)"; el.style.color = "#0f0"; el.classList.remove('text-light'); }
    }
};

// Click-to-toggle from the log-status indicator. RECENT_LOGS is bounded
// at 50 server-side, so resume always backfills with whatever ticked while
// the user was reading.
window.toggleLogsStickyPause = () => {
    pauseLogs(!state.logsPaused);
};

// --- GRAPHICS HELPERS ---
const generateSafeQR = (elementId, text, size) => {
    requestAnimationFrame(() => {
        requestAnimationFrame(() => {
            const el = document.getElementById(elementId);
            if (el) {
                el.innerHTML = "";
                try {
                    new QRCode(el, { text: text, width: size, height: size, correctLevel: QRCode.CorrectLevel.L });
                } catch (e) { }
            }
        });
    });
};

// --- Scan-confirmable dialog registry ----------------------------------------
// When a confirm overlay (active-print warning, etc.) wants to accept QR-code
// confirmations alongside its mouse/keyboard buttons, it registers itself here
// with a unique session id. Two QR codes are rendered in the dialog encoding
// `CMD:CONFIRM:<sid>` and `CMD:CANCEL:<sid>`. The scan handler in inv_cmd.js
// looks up the session and fires the appropriate callback, then clears the
// entry so a stale QR scanned later can't re-fire.
//
// Why session ids: prevents a printed QR or one captured from another browser
// session firing into a different dialog. The id is rotated on every dialog
// open and torn down on close.
window._fccActiveConfirms = window._fccActiveConfirms || {};
let _fccConfirmSeq = 0;

/**
 * Mount two QR codes (~70px each) inside `host` element next to the existing
 * Yes / No buttons. The QRs encode CMD:CONFIRM / CMD:CANCEL with a session id
 * so a scan triggers the same callback as clicking the matching button.
 *
 * @param {Object} opts
 *   host:   DOM node to mount the QR row into (typically the dialog body).
 *   onConfirm: () => void  — fired on CMD:CONFIRM scan or [Yes] click.
 *   onCancel:  () => void  — fired on CMD:CANCEL scan or [No] click.
 *   confirmLabel: string, default "Scan to Confirm"
 *   cancelLabel:  string, default "Scan to Cancel"
 *   onStore: () => void — optional (Group 40.3): a third QR between the two,
 *     encoding CMD:STORE:<sid>, for the "Just store it" answer.
 *   storeLabel: string, default "Scan to Store"
 *   theme: 'warning' | 'info' | 'danger' — the CONFIRM QR's tone when
 *     `confirmTone` isn't given.
 *   confirmTone / storeTone / cancelTone: the colour of each QR card (border)
 *     and its caption, named after the Bootstrap button the QR stands for, so
 *     it is clear at a glance which code matches which button (Derek,
 *     2026-10-21): 'warning' (amber, btn-warning), 'info' (cyan, btn-info),
 *     'secondary' (grey, btn-secondary), 'light' (btn-outline-light), 'dark'
 *     (btn-dark), 'danger', 'purple' (btn-purple, global.css: "No box" in
 *     "Record it as coming from…"), 'success' (btn-success: the refill
 *     question's "Back on <head>"). Defaults: confirm = theme, store 'info',
 *     cancel 'secondary'. Pass the tone of the button each QR mirrors.
 *   alignTo: optional (Derek, 2026-10-22: "align under the button they
 *     correspond to"): the element holding the buttons the QRs stand for,
 *     exactly one <button> per QR, in QR order (confirm, [store], cancel).
 *     The QR row joins it as its last row and shares its columns (a CSS
 *     subgrid, global.css .fcc-qr-align): each column is as wide as its
 *     button or its QR, whichever is wider, the button fills it and the QR is
 *     centred in it, so every QR sits centred under its own button at any
 *     Text size and window width, the buttons spaced to match. With anything
 *     else in it, or a browser without subgrid, the row goes into `host` as
 *     before.
 *
 * @returns {{sessionId: string, cleanup: function}} cleanup() removes the QR
 *   row from the DOM and unregisters the session. Call from your dialog's
 *   close handler so a late scan can't re-fire after the user dismissed.
 */
// The QR tones (attachConfirmQRs). `border` is the button's own colour where
// that reads on the dark dialogs (amber is Bootstrap's #ffc107, the Load it
// instead / Continue Anyway button); `caption` is the readable text colour
// for the "📷 Scan to …" line under the card. Purple is "No box"'s own colour
// (Derek, 2026-10-23: its grey QR was too close to Cancel's): the button's
// Bootstrap purple #6f42c1, its caption a lighter purple of the same family
// (#a98eda, 6:1 on the dialog).
const QR_TONES = {
    warning:   { border: '#ffc107', caption: '#ffc107', bg: '#1a1608' },
    // Bootstrap's btn-success (the refill question's "Back on <head>", Group 63
    // review); its caption a lighter green of the same family, 7:1 on the dialog.
    success:   { border: '#198754', caption: '#75d69c', bg: '#0b1a12' },
    info:      { border: '#4fa2c9', caption: '#8fd3f0', bg: '#0d1a20' },
    secondary: { border: '#6c757d', caption: '#adb5bd', bg: '#0f1014' },
    light:     { border: '#dee2e6', caption: '#dee2e6', bg: '#0f1014' },
    dark:      { border: '#495057', caption: '#f8f9fa', bg: '#0f1014' },
    danger:    { border: '#dc3545', caption: '#ff8a95', bg: '#1c0c0e' },
    purple:    { border: '#6f42c1', caption: '#a98eda', bg: '#150f22' },
};
window.FCC_QR_TONES = QR_TONES;
window.attachConfirmQRs = (opts) => {
    if (!opts || !opts.host) return { sessionId: '', cleanup: () => {} };
    const host = opts.host;
    const sid = `fcc-cqr-${++_fccConfirmSeq}-${Date.now().toString(36)}`;
    const tone = (name, dflt) => (QR_TONES[name] ? name : dflt);
    const tones = {
        confirm: tone(opts.confirmTone, tone(opts.theme, 'warning')),
        store: tone(opts.storeTone, 'info'),
        cancel: tone(opts.cancelTone, 'secondary'),
    };

    const hasStore = typeof opts.onStore === 'function';
    const row = document.createElement('div');
    row.id = `${sid}-row`;
    row.className = 'fcc-confirm-qr-row';
    // Under its buttons (opts.alignTo): one <button> per QR, and a browser
    // that lays out a subgrid; anything else keeps the row in `host`.
    const qrCount = hasStore ? 3 : 2;
    const alignTo = opts.alignTo || null;
    const alignKids = alignTo ? Array.from(alignTo.children || []) : [];
    const aligned = !!(alignTo && typeof CSS !== 'undefined' && CSS && typeof CSS.supports === 'function'
        && CSS.supports('grid-template-columns', 'subgrid')
        && alignKids.length === qrCount && alignKids.every((el) => el && el.tagName === 'BUTTON'));
    if (aligned) {
        alignTo.classList.add('fcc-qr-align');
        alignTo.style.setProperty('--fcc-qr-cols', String(qrCount));
        row.classList.add('fcc-qr-aligned');
        row.style.cssText = 'margin-top:14px; padding-top:12px; border-top:1px dashed #444;';
    } else {
        row.style.cssText = 'display:flex; gap:14px; justify-content:center; margin-top:14px; padding-top:12px; border-top:1px dashed #444;';
    }
    // One QR card + its caption, in the tone of the button it stands for.
    const cell = (role, qrId, label) => {
        const t = QR_TONES[tones[role]];
        return `
        <div class="fcc-confirm-qr-cell" data-qr="${role}" data-qr-tone="${tones[role]}" style="display:flex; flex-direction:column; align-items:center; gap:4px;">
            <div class="fcc-qr-card" style="background:${t.bg}; border:2px solid ${t.border}; border-radius:6px; padding:6px;">
                <div id="${qrId}" style="background:#fff; padding:4px; border-radius:3px; line-height:0;"></div>
            </div>
            <div class="fcc-qr-caption" style="font-size:var(--fcc-fs-label); color:${t.caption}; font-weight:700; letter-spacing:0.5px; text-transform:uppercase;">📷 ${label}</div>
        </div>`;
    };
    row.innerHTML = cell('confirm', `${sid}-yes-qr`, opts.confirmLabel || 'Scan to Confirm')
        + (hasStore ? cell('store', `${sid}-store-qr`, opts.storeLabel || 'Scan to Store') : '')
        + cell('cancel', `${sid}-no-qr`, opts.cancelLabel || 'Scan to Cancel');
    (aligned ? alignTo : host).appendChild(row);

    // Generate the QR codes themselves (uses the same lib generateSafeQR uses).
    generateSafeQR(`${sid}-yes-qr`, `CMD:CONFIRM:${sid}`, 70);
    if (hasStore) generateSafeQR(`${sid}-store-qr`, `CMD:STORE:${sid}`, 70);
    generateSafeQR(`${sid}-no-qr`, `CMD:CANCEL:${sid}`, 70);

    // Register the callbacks. All fire-then-clear so a duplicate scan can't
    // re-trigger after the dialog closed.
    window._fccActiveConfirms[sid] = {
        onConfirm: () => {
            const entry = window._fccActiveConfirms[sid];
            if (!entry) return;
            delete window._fccActiveConfirms[sid];
            try { opts.onConfirm && opts.onConfirm(); } catch (e) { console.error('[confirm-qr]', e); }
        },
        onStore: hasStore ? () => {
            const entry = window._fccActiveConfirms[sid];
            if (!entry) return;
            delete window._fccActiveConfirms[sid];
            try { opts.onStore(); } catch (e) { console.error('[confirm-qr]', e); }
        } : null,
        onCancel: () => {
            const entry = window._fccActiveConfirms[sid];
            if (!entry) return;
            delete window._fccActiveConfirms[sid];
            try { opts.onCancel && opts.onCancel(); } catch (e) { console.error('[confirm-qr]', e); }
        },
    };

    return {
        sessionId: sid,
        cleanup: () => {
            delete window._fccActiveConfirms[sid];
            try { row.remove(); } catch (_) { /* noop */ }
            // The buttons go back to their own row (a dialog that stays open).
            if (aligned) {
                try {
                    alignTo.classList.remove('fcc-qr-align');
                    alignTo.style.removeProperty('--fcc-qr-cols');
                } catch (_) { /* noop */ }
            }
        },
    };
};

/**
 * Looked up by the scan handler when a CMD:CONFIRM:<sid> or CMD:CANCEL:<sid>
 * scan arrives. Returns true if the scan was handled (matched an active
 * dialog), false otherwise so the caller can fall through to normal scan
 * dispatch.
 */
window.routeConfirmScan = (text) => {
    if (!text) return false;
    // Match the prefix case-insensitively but preserve the session id's
    // case verbatim — sid contains base-36 digits/letters that uppercase
    // would mangle (broke registry lookup in earlier draft).
    // At the END of the text: a key a person left in the scan buffer in the
    // last 2 s (a stray letter) sits in front of the QR's payload, and the
    // dialog's own "Scan to Cancel" did nothing (Group 57 review, round 5).
    // A session id is "fcc-cqr-<n>-<base 36>" (attachConfirmQRs), always in
    // lower case, so one read in upper case is the same id: a scanner with
    // Caps Lock on (it swaps a keyboard wedge's letters) or set to send upper
    // case read every session QR as nothing (Group 57 review, round 9).
    const m = String(text).trim().match(/CMD:(CONFIRM|CANCEL|STORE):([A-Za-z0-9_-]+)$/i);
    if (!m) return false;
    const action = m[1].toUpperCase();
    const sid = m[2].trim();
    // Match either the exact sid OR — if the user printed an unscoped QR —
    // the most-recently-registered active confirm. The exact-sid path is the
    // safe one. Unscoped matches are NOT supported intentionally so a stale
    // printed QR can't accidentally fire.
    const confirms = window._fccActiveConfirms || {};
    const entry = confirms[sid] || confirms[sid.toLowerCase()];
    if (!entry) return false;
    if (action === 'CONFIRM') entry.onConfirm();
    else if (action === 'STORE') {
        // Group 40.3: only a dialog that offered "Just store it" has a STORE QR.
        if (entry.onStore) entry.onStore();
    }
    else entry.onCancel();
    return true;
};

const getHexDark = (hex, opacity = 0.3) => {
    if (!hex) return 'rgba(0,0,0,0.5)';
    hex = hex.replace('#', '');
    if (hex.length === 3) hex = hex[0] + hex[0] + hex[1] + hex[1] + hex[2] + hex[2];
    const r = parseInt(hex.substring(0, 2), 16), g = parseInt(hex.substring(2, 4), 16), b = parseInt(hex.substring(4, 6), 16);
    return `rgba(${r}, ${g}, ${b}, ${opacity})`;
};


/* [Search Anchor] */
const getFilamentStyle = (colorStr, direction = 'longitudinal') => {
    // [ALEX FIX] Robust Color Parsing (Shared by Buffer & Modals)
    if (!colorStr) colorStr = "333";

    // 1. Scrub the input (remove quotes, extra spaces)
    let cleanStr = colorStr.toString().replace(/['"]/g, '').trim();
    if (!cleanStr) cleanStr = "333";

    let colors = [];

    // 2. Handle Lists (JSON or CSV)
    if (cleanStr.startsWith('[')) {
        try { colors = JSON.parse(cleanStr); }
        catch (e) { colors = [cleanStr]; }
    } else {
        colors = cleanStr.split(',').map(c => c.trim());
    }

    // 3. Normalize Hex Codes
    colors = colors.map(c => {
        // If it's already a valid hex format like #FFF or #112233, keep it
        // Otherwise, strip non-hex chars and add hash
        if (c.startsWith('#') && (c.length === 4 || c.length === 7)) return c;
        let hex = c.replace(/[^a-fA-F0-9]/g, '');
        return hex ? '#' + hex : '#333';
    });

    // Save full colors before capping for coaxial rendering
    const fullColors = [...colors];

    // No artificial limit! Let linear-gradient sweep display all assigned colors

    // 4. Force at least 2 colors for interpolation
    const isSolid = colors.length === 1 || (colors.length > 1 && colors[0] === colors[1]);
    if (colors.length === 1) colors.push(colors[0]);

    // 5. Generate Physical Frame Gradients (Buttons)
    let frameGrad;
    let innerGrad;

    if (direction === 'coaxial' && !isSolid) {
        if (fullColors.length === 1) fullColors.push(fullColors[0]);
        const sliceSize = 100.0 / fullColors.length;
        const conicStops = fullColors.map((c, i) => `${c} ${i === 0 ? "0%" : (i * sliceSize).toFixed(2) + "%"} ${((i + 1) * sliceSize).toFixed(2) + "%"}`).join(', ');
        frameGrad = `conic-gradient(${conicStops})`;
        
        const darkStops = fullColors.map((c, i) => `${getHexDark(c, 0.8)} ${i === 0 ? "0%" : (i * sliceSize).toFixed(2) + "%"} ${((i + 1) * sliceSize).toFixed(2) + "%"}`).join(', ');
        innerGrad = `linear-gradient(to bottom, rgba(0,0,0,0.95) 30%, rgba(0,0,0,0.4) 100%), conic-gradient(${darkStops})`;
    } else {
        if (isSolid) {
            let hex = colors[0].replace('#', '');
            if (hex.length === 3) hex = hex[0] + hex[0] + hex[1] + hex[1] + hex[2] + hex[2];
            const r = parseInt(hex.substring(0, 2), 16) || 0;
            const g = parseInt(hex.substring(2, 4), 16) || 0;
            const b = parseInt(hex.substring(4, 6), 16) || 0;
            // Smoothly fade the base color into partial transparency to create a deeply rich vibrant bottom
            frameGrad = `linear-gradient(to bottom, rgba(${r},${g},${b},1) 0%, rgba(${r},${g},${b},0.6) 100%)`;
            innerGrad = `linear-gradient(to bottom, rgba(${r},${g},${b},0.4) 0%, rgba(${r},${g},${b},0.1) 100%)`;
        } else {
            // Multi-color filaments use a diagonal stripe or sweep to showcase all components
            frameGrad = `linear-gradient(135deg, ${colors.join(', ')})`;
            const gradColors = colors.map(c => getHexDark(c, 0.8));
            innerGrad = `linear-gradient(to bottom, rgba(0,0,0,0.95) 30%, rgba(0,0,0,0.4) 100%), linear-gradient(135deg, ${gradColors.join(', ')})`;
        }
    }

    // 6. Black border fix & Texture
    let borderStyle = "";
    if (colors.length > 0) {
        let isAllDark = true;
        for (let c of colors) {
            let hex = c.replace('#', '');
            if (hex.length === 3) hex = hex[0] + hex[0] + hex[1] + hex[1] + hex[2] + hex[2];
            const r = parseInt(hex.substring(0, 2), 16), g = parseInt(hex.substring(2, 4), 16), b = parseInt(hex.substring(4, 6), 16);
            if (r > 55 || g > 55 || b > 55) { isAllDark = false; break; }
        }
        if (isAllDark) {
            borderStyle = true; // Boolean flag legacy passthrough
            // Explicit override for pure black colors to guarantee contrast rim (fades #555 to deep black)
            frameGrad = `linear-gradient(to bottom, #555555 0%, #1a1a1a 100%)`;
            innerGrad = `linear-gradient(to bottom, rgba(30,30,30,0.95) 0%, rgba(5,5,5,0.9) 100%)`;
        }
    }

    // `text`: the class for text drawn on these colours, the one look
    // (global.css --fcc-text-halo; Group 50.8): a card puts it on its text.
    return { frame: frameGrad, inner: innerGrad, border: borderStyle, base: colors[0], isSolid: isSolid, text: 'text-pop' };
};
window.getFilamentStyle = getFilamentStyle;

// Render a small color swatch <span> that respects multi-color filaments
// (CSV / JSON list / coaxial). Routes through getFilamentStyle so the
// gradient logic is the SAME as the cards' frame backgrounds — fixes the
// "split(',')[0]" bug class where coextruded spools showed only the first
// component color in chips/swatches. Use this helper for any new swatch
// rather than inlining `background:#${color.split(',')[0]}`.
const makeSwatchHtml = (color, direction = 'longitudinal', opts = {}) => {
    const size = opts.size || 14;
    const borderColor = opts.borderColor || '#fff';
    const borderWidth = opts.borderWidth != null ? opts.borderWidth : 1;
    const margin = opts.marginRight != null ? opts.marginRight : 4;
    const extra = opts.extraStyle || '';
    let bg;
    try {
        bg = getFilamentStyle(color, direction).frame;
    } catch (e) {
        // getFilamentStyle handles every reasonable input; this catch is
        // a belt-and-suspenders fallback for truly malformed colors so a
        // single bad row never breaks an entire grid render.
        const safe = String(color || '555555').split(',')[0].replace(/[^a-fA-F0-9]/g, '') || '555555';
        bg = '#' + safe;
    }
    return `<span style="display:inline-block;width:${size}px;height:${size}px;border-radius:50%;background:${bg};border:${borderWidth}px solid ${borderColor};vertical-align:middle;margin-right:${margin}px;flex-shrink:0;${extra}"></span>`;
};
window.makeSwatchHtml = makeSwatchHtml;

// Normalize a raw hex string to canonical `#rrggbb`, or null if it isn't a
// valid color. Single source of truth for the color surfaces (30.1 details-
// modal RGB display, 30.2 search-box live sync) — folds in the Group 23.1
// import-apply hardening: trim, optional leading '#', lowercase, expand a
// 3-digit shorthand (`fff` → `ffffff`), strict 6-digit validate. Returns null
// for garbage so callers can reject without clobbering.
const normalizeHex = (raw) => {
    let h = String(raw == null ? '' : raw).trim().replace(/^#/, '').toLowerCase();
    if (/^[0-9a-f]{3}$/.test(h)) h = h.split('').map(c => c + c).join('');
    return /^[0-9a-f]{6}$/.test(h) ? `#${h}` : null;
};
window.normalizeHex = normalizeHex;

const hexToRgb = (hex) => {
    // 30.1 — route through normalizeHex so 3-digit shorthand expands and
    // garbage rejects. The old bare `parseInt(hex,16)` mis-parsed shorthand
    // (`fff` → 4095) and returned NaN channels for invalid input.
    const norm = normalizeHex(hex);
    if (!norm) return { r: '', g: '', b: '' };
    const i = parseInt(norm.slice(1), 16);
    return { r: (i >> 16) & 255, g: (i >> 8) & 255, b: i & 255 };
};
window.hexToRgb = hexToRgb;

// Human-readable "rgb(r, g, b)" for a hex, or '' when the hex is blank/invalid.
// Shared by the details-modal RGB line (30.1) and the search-box readout (30.2).
const rgbText = (hex) => {
    const { r, g, b } = hexToRgb(hex);
    return r === '' ? '' : `rgb(${r}, ${g}, ${b})`;
};
window.rgbText = rgbText;

// --- A LOCATION TYPE'S BADGE (Group 71.5; Derek, 2026-12-26) ---
// One look a Type wherever its badge is drawn (the Locations list, a location's own window, the
// parent picker, Settings' 🎨 Location badge colors). The list and the window each looked for
// words in the Type before, and disagreed: a Tool Head was grey and an MMU Slot red, a Room white
// in one and grey in the other. The toolheads wear a dark shade of their printer's purple: in the
// printer's own they all read as printers. A Type a person made up is grey, whatever words are in it.
// `picked` is the color a person gave the Type in Settings (the row's TypeColor, type_badges.py).
window.typeBadgeLook = (() => {
    const mix = (from, to, share) => {
        const a = hexToRgb(from), b = hexToRgb(to);
        return '#' + ['r', 'g', 'b'].map(c => Math.round(a[c] + (b[c] - a[c]) * share).toString(16).padStart(2, '0')).join('');
    };
    const luminance = (hex) => {
        const c = hexToRgb(hex);
        const of = (v) => (v <= 10 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4);
        return 0.2126 * of(c.r) + 0.7152 * of(c.g) + 0.0722 * of(c.b);
    };
    const contrast = (a, b) => {
        const [low, high] = [luminance(a), luminance(b)].sort((x, y) => x - y);
        return (high + 0.05) / (low + 0.05);
    };
    // A picked color's own words and edge. The words lean toward the color, softer on the eyes
    // than pure white or black, and turn pure where the color needs it to stay readable (4.5:1
    // is the least any color gives).
    const made = new Map();
    const from = (fill) => {
        if (!made.has(fill)) {
            const far = contrast(fill, '#ffffff') >= contrast(fill, '#000000') ? '#ffffff' : '#000000';
            const ink = [0.82, 0.86, 0.9, 0.94, 0.98].map(share => mix(fill, far, share))
                .find(soft => contrast(fill, soft) >= 5.5) || far;
            made.set(fill, { fill, ink, edge: mix(fill, '#ffffff', 0.42) });
        }
        return made.get(fill);
    };
    const room = { fill: '#f8f9fa', ink: '#212529', edge: '#ffffff', shadow: '0 0 5px rgba(255,255,255,0.5)' };
    const green = { fill: '#198754', ink: '#ffffff', edge: '#88ff88' };
    const byType = {
        'Printer': { fill: '#6f42c1', ink: '#ffffff', edge: '#a98eda' },
        'Dryer Box': { fill: '#ffc107', ink: '#212529', edge: '#ffffff' },
        'Storage': { fill: '#0d6efd', ink: '#ffffff', edge: '#8888ff' },
        'Room': room,
        'Virtual Room': room,
        'Wall Shelf': { fill: '#1f5a52', ink: '#ffffff', edge: '#6dd5c9' },
        'Row': { fill: '#34506e', ink: '#ffffff', edge: '#9ad0ff' },
        'Section': green,
        'Shelf': green,
        'Cart': { fill: '#0dcaf0', ink: '#212529', edge: '#ffffff' },
        // Unassigned: hollow, since nothing is really there.
        'Virtual': { fill: 'transparent', ink: '#f8f9fa', edge: '#aaaaaa', border: '2px dashed',
            shadow: 'inset 0 0 5px rgba(255,255,255,0.2)' },
        // ❓ Unknown: a yellow caution band.
        'Unknown': { fill: '#ffc107', ink: '#212529', edge: '#ffd54a', shadow: '0 0 6px rgba(255,193,7,0.6)' },
    };
    const head = { fill: '#3d2c66', ink: '#ffffff', edge: '#8f74cc' };
    const other = { fill: '#6c757d', ink: '#ffffff', edge: '#555555' };
    return (type, picked) => {
        const color = normalizeHex(picked);
        if (color) return from(color);
        const t = String(type == null ? '' : type).trim();
        if (window.isToolheadType(t)) return head;
        return Object.prototype.hasOwnProperty.call(byType, t) ? byType[t] : other;
    };
})();
// The badge: `cls` and `style` are more of each, for the place it is drawn in.
window.typeBadgeHtml = (type, picked, cls, style) => {
    const look = window.typeBadgeLook(type, picked);
    return `<span class="badge${cls ? ` ${cls}` : ''}" style="background-color:${look.fill}; color:${look.ink}; `
        + `border:${look.border || '1px solid'} ${look.edge}; box-shadow:${look.shadow || '1px 1px 3px rgba(0,0,0,0.5)'};`
        + `${style ? ` ${style}` : ''}">${window.escHtml(type)}</span>`;
};

// Group-34 Phase 0 — the shared parent_id tree primitive. The
// LocationID→parent_id walk was duplicated across _renderLocationsPayload (the
// LM render), _locDescendants (cycle guard) and _locBreadcrumbChain (the Edit
// modal breadcrumb); extract it once so those three — and the Phase-2
// add-redesign tree picker — all read identical structure. Returns:
//   byId       Map(UC id -> row)
//   parentOf   Map(UC id -> UC parent id | null) — null when the parent isn't a
//              real row (orphan floats to root); independent of shouldFloat
//   childrenOf Map(UC parent id -> [rows]) — attached only under real-row
//              parents, minus any row shouldFloat() pulls to root
//   roots      [rows] with no real parent (or floated)
// `uc` defaults to the toUpperCase() both existing call sites already use (no
// trim, so re-wiring them is byte-identical). `shouldFloat(row)` optionally
// forces a row to root even under a real parent (the render's pin-printers
// mode) WITHOUT disturbing parentOf. No sorting — callers order as they need.
window.buildLocationTree = function buildLocationTree(rows, opts) {
    opts = opts || {};
    const uc = opts.uc || ((v) => String(v == null ? '' : v).toUpperCase());
    const shouldFloat = opts.shouldFloat || null;
    const list = Array.isArray(rows) ? rows : [];
    const byId = new Map();
    list.forEach(r => byId.set(uc(r.LocationID), r));
    const parentOf = new Map();
    const childrenOf = new Map();
    const roots = [];
    list.forEach(r => {
        const pid = r.parent_id != null ? uc(r.parent_id) : null;
        const realParent = !!(pid && byId.has(pid));
        parentOf.set(uc(r.LocationID), realParent ? pid : null);
        if (realParent && !(shouldFloat && shouldFloat(r))) {
            if (!childrenOf.has(pid)) childrenOf.set(pid, []);
            childrenOf.get(pid).push(r);
        } else {
            roots.push(r);
        }
    });
    return { byId, parentOf, childrenOf, roots };
};

// --- DATA FETCHERS ---
// L28 polling guard: see updateLogState for rationale. Same pattern.
// L206: split fetch + render so the bulk-pulse dispatcher can hand
// pre-fetched data into _renderLocationsPayload without another round-trip.
let _fetchLocationsInflight = false;
let _fetchLocationsAgain = false;

// --- reads-1 (Group 52 review): "Spoolman didn't answer" instead of 0/N ------
// The table's counts come from Spoolman's spool list. When that read fails the
// server still answers every row, each counted 0 (it read nothing), and says so
// beside them: the heartbeat's `spool_read` ({ok, error}) or /api/locations'
// X-FCC-Spool-Read header. A failed read keeps the counts each row showed after
// the last read that worked, marks a row with none as "?" (never a confident
// 0/N "empty"), and shows #loc-read-notice; the next good read redraws the
// counts and hides it. An answer that says nothing either way (a test, an older
// server) draws as before. Same look as #manage-read-notice (Group 52.1b).
let _locLastCounts = null;   // Map(upper-cased LocationID -> {Occupancy, OccupancyRaw}), or null
const _locKey = (r) => String(r && r.LocationID != null ? r.LocationID : '').toUpperCase();
const _rememberLocCounts = (rows) => {
    const m = new Map();
    rows.forEach(r => {
        if (!r || typeof r !== 'object') return;
        m.set(_locKey(r), { Occupancy: r.Occupancy, OccupancyRaw: r.OccupancyRaw });
    });
    _locLastCounts = m;
};
// Copies of `rows` carrying the last counts read; `kept` / `unread` count the
// rows that had one / had none. Keys are assigned in place (never deleted and
// re-added), so a row kept unchanged serializes exactly as it did and the
// table's no-wiggle hash skips the redraw.
const _keepLastLocCounts = (rows) => {
    let kept = 0, unread = 0;
    const out = rows.map(r => {
        if (!r || typeof r !== 'object') return r;
        const last = _locLastCounts && _locLastCounts.get(_locKey(r));
        const row = { ...r };
        if (last) {
            kept++;
            row.Occupancy = last.Occupancy;
            if (last.OccupancyRaw === undefined) delete row.OccupancyRaw;
            else row.OccupancyRaw = last.OccupancyRaw;
        } else {
            // '--' to every other reader (the Location Manager's title shows no
            // count for it); the table draws it as "?".
            unread++;
            row.Occupancy = '--';
            if ('OccupancyRaw' in row) row.OccupancyRaw = null;
            row._countUnread = true;
        }
        return row;
    });
    return { rows: out, kept, unread };
};
const _locReadNoticeEl = () => {
    let el = document.getElementById('loc-read-notice');
    if (el) return el;
    const table = document.getElementById('location-table');
    const wrap = (table && table.closest) ? (table.closest('.table-responsive') || table.closest('table')) : null;
    if (!wrap || !wrap.parentNode) return null;
    el = document.createElement('div');
    el.id = 'loc-read-notice';
    el.setAttribute('role', 'status');
    el.setAttribute('aria-live', 'polite');
    el.style.cssText = 'display:none; background:#2b2200; color:#ffd54a; border:1px solid #ffd54a;'
        + ' border-radius:6px; padding:8px 12px; margin:10px 16px; font-weight:bold;';
    wrap.parentNode.insertBefore(el, wrap);
    return el;
};
const _showLocReadFailure = (kept, unread, why) => {
    const el = _locReadNoticeEl();
    if (!el) return;
    const text = "⚠️ Spoolman didn't answer, so FCC couldn't count the spools just now."
        + (kept ? ' These counts are from its last answer.' : '')
        + (unread ? " A ? is a count it couldn't read." : '')
        + ' It tries again every few seconds.';
    // Only on a change: an aria-live region re-announces a rewrite.
    if (el.textContent !== text) el.textContent = text;
    el.title = why ? String(why) : '';
    el.style.display = 'block';
};
const _clearLocReadFailure = () => {
    const el = document.getElementById('loc-read-notice');
    if (!el) return;
    el.style.display = 'none';
    el.textContent = '';
    el.title = '';
};
// What /api/locations' header says about its counts: {ok}, or undefined when
// it says nothing.
const _locationsReadFromHeaders = (r) => {
    let h = null;
    try { h = (r && r.headers && typeof r.headers.get === 'function') ? r.headers.get('X-FCC-Spool-Read') : null; }
    catch (e) { h = null; }
    if (h === 'failed') return { ok: false, error: null };
    if (h === 'ok') return { ok: true, error: null };
    return undefined;
};

const _renderLocationsPayload = (d, read) => {
    if (!d) return;
    // The bulk endpoint can pass {error: ...} when locations.json is
    // corrupt — surface to console and bail out (the locations table
    // will simply not update this tick).
    if (!Array.isArray(d)) {
        if (d && d.error) console.warn("locations payload error:", d.error);
        return;
    }
    // reads-1: a read that failed keeps the last counts; one that worked is
    // remembered; one that says nothing draws as before.
    if (read && read.ok === false) {
        const kept = _keepLastLocCounts(d);
        d = kept.rows;
        _showLocReadFailure(kept.kept > 0, kept.unread > 0, read.error);
    } else {
        if (read && read.ok === true) _rememberLocCounts(d);
        _clearLocReadFailure();
    }
    // The body below was previously the entire .then() callback of
    // fetchLocations. Pulled out as-is so the legacy fetch path and the
    // bulk-pulse path produce identical DOM.
            // [ALEX FIX] Ensure Unassigned is in the list
            let hasUnassigned = d.some(l => l.LocationID === 'Unassigned');
            if(!hasUnassigned) {
                d.unshift({
                    LocationID: 'Unassigned',
                    Name: 'Unassigned Spools',
                    Type: 'Virtual',
                    Occupancy: '--',
                    Synthesized: true
                });
            }

            // L271 Phase 3.5 — TRUE multi-level tree. parent_id now stores each
            // row's IMMEDIATE parent, so the table renders a recursive tree
            // (room → printer → toolhead, cart → rows) instead of the old flat
            // 2-level list. Tree mode applies only when sorting by LocationID;
            // the other sort columns stay a flat sorted list.
            if (!state.locCollapsed) state.locCollapsed = new Set();
            const pinPrinters = _readPinPrinters();
            const upper = (v) => String(v == null ? '' : v).toUpperCase();
            const isPrinterRow = (r) => String(r.Type || '').toLowerCase() === 'printer';
            // Group-34: the per-row "➕ Add child" affordance is offered on shelf/leaf
            // kinds only. Suppressed on printer topology (Printer + toolhead types —
            // their source of truth is the printer-map editor, not the parent_id tree,
            // so a toolhead created via api_save_location would be invisible to
            // Quick-Swap + print-deduct) and on synthetic/virtual rows. The toolhead
            // types are window.isToolheadType's (Group 53.1).
            const NO_ADD_CHILD_TYPES = new Set(['printer', 'virtual', 'virtual room', 'unknown',
                'spoolman native', 'unassigned']);
            const canAddChild = (r) => {
                // The synthetic Unassigned/UNKNOWN buckets are identified by id (the
                // UNKNOWN row can carry a non-'Unknown' Type), so guard the id too —
                // not just the Type suppress-set.
                const idU = String(r.LocationID || '').trim().toUpperCase();
                if (idU === 'UNASSIGNED' || idU === 'UNKNOWN') return false;
                const t = String(r.Type || '').trim().toLowerCase();
                return !!t && !window.isToolheadType(r.Type) && !NO_ADD_CHILD_TYPES.has(t);
            };

            // The always-pinned virtual rows live OUTSIDE the tree.
            const unassignedRow = d.find(l => upper(l.LocationID) === 'UNASSIGNED');
            const unknownRow = d.find(l => l !== unassignedRow && (upper(l.Type) === 'UNKNOWN' || upper(l.LocationID) === 'UNKNOWN'));
            const bodyRows = d.filter(l => l !== unassignedRow && l !== unknownRow);

            // Sibling / flat comparator: printers first (LocationID mode), then
            // by the active column.
            const cmp = (a, b) => {
                if (state.locSortBy === 'LocationID') {
                    const ap = isPrinterRow(a), bp = isPrinterRow(b);
                    if (ap !== bp) return (ap ? -1 : 1) * state.locSortDir;
                }
                let valA = a[state.locSortBy] || '';
                let valB = b[state.locSortBy] || '';
                if (state.locSortBy === 'Occupancy') {
                    const parseOcc = (v) => {
                        if (v == null || v === '--' || v === '') return -1;
                        if (typeof v === 'string') return parseInt(v.split('/')[0]) || 0;
                        return v;
                    };
                    valA = parseOcc(a.OccupancyRaw != null ? a.OccupancyRaw : valA);
                    valB = parseOcc(b.OccupancyRaw != null ? b.OccupancyRaw : valB);
                } else {
                    if (typeof valA === 'string') valA = valA.toLowerCase();
                    if (typeof valB === 'string') valB = valB.toLowerCase();
                }
                if (valA < valB) return -1 * state.locSortDir;
                if (valA > valB) return 1 * state.locSortDir;
                return 0;
            };

            // Build the display order: tree DFS (LocationID) or flat (others).
            // Each entry is {row, depth, ancestors:[upperIds], hasKids} or
            // {divider: label}.
            const display = [];
            if (state.locSortBy === 'LocationID') {
                // A row attaches to its parent UNLESS the parent isn't a real
                // row (orphan → root) or pin-mode floats printers to the top.
                // buildLocationTree (inv_core Phase-0 helper) owns the walk; the
                // pin-float is passed as shouldFloat so behavior is unchanged.
                const { childrenOf, roots } = window.buildLocationTree(bodyRows, {
                    uc: upper,
                    shouldFloat: (r) => pinPrinters && isPrinterRow(r),
                });
                const visited = new Set();
                const visit = (row, depth, ancestors) => {
                    const id = upper(row.LocationID);
                    if (visited.has(id)) return;  // cycle / dup guard
                    visited.add(id);
                    const kids = (childrenOf.get(id) || []).slice().sort(cmp);
                    display.push({ row, depth, ancestors, hasKids: kids.length > 0 });
                    const childAnc = ancestors.concat([id]);
                    kids.forEach(k => visit(k, depth + 1, childAnc));
                };
                if (pinPrinters) {
                    const printerRoots = roots.filter(isPrinterRow).sort(cmp);
                    const otherRoots = roots.filter(r => !isPrinterRow(r)).sort(cmp);
                    if (printerRoots.length) {
                        display.push({ divider: '🖨️ Printers' });
                        printerRoots.forEach(r => visit(r, 0, []));
                        display.push({ divider: '📍 Rooms & Storage' });
                    }
                    otherRoots.forEach(r => visit(r, 0, []));
                } else {
                    roots.sort(cmp).forEach(r => visit(r, 0, []));
                }
                // Safety net: a cycle would orphan its members from every root.
                // Append anything unvisited as a flat root so no row vanishes.
                bodyRows.forEach(r => { if (!visited.has(upper(r.LocationID))) visit(r, 0, []); });
            } else {
                bodyRows.slice().sort(cmp).forEach(r => display.push({ row: r, depth: 0, ancestors: [] }));
            }

            // Assemble: Unassigned (top) → body → UNKNOWN (bottom).
            const ordered = [];
            if (unassignedRow) ordered.push({ row: unassignedRow, depth: 0, ancestors: [] });
            ordered.push(...display);
            if (unknownRow) ordered.push({ row: unknownRow, depth: 0, ancestors: [] });

            const rowOnly = ordered.filter(e => e.row).map(e => e.row);
            state.allLocations = rowOnly;
            // Group 45.8: an openManage() that came before this first load (a
            // Printer Status tile clicked in the first seconds; the widget paints
            // from the first heartbeat) was parked; open it now.
            if (!state.locationsLoaded) {
                state.locationsLoaded = true;
                const parked = window._fccPendingManageId;
                window._fccPendingManageId = null;
                if (parked && window.openManage) setTimeout(() => window.openManage(parked), 0);
            }

            // L271 Phase 3.5 (review fix #15): prune collapse state to live parent
            // nodes so a deleted/renamed id can't resurrect as collapsed on a
            // later row that reuses the same id.
            const _liveParents = new Set(display.filter(e => e.hasKids).map(e => upper(e.row.LocationID)));
            state.locCollapsed = new Set([...state.locCollapsed].filter(id => _liveParents.has(id)));

            // --- NO WIGGLE CHECK (include tree-affecting UI state) ---
            const contentHash = JSON.stringify(rowOnly) + "|" + state.locSortBy + "|" + state.locSortDir + "|pin:" + pinPrinters;
            if (state.lastLocationsHash === contentHash) { applyLocCollapse(); _syncPinPrintersBtn(); return; }
            state.lastLocationsHash = contentHash;
            // -----------------------

            // 2. Update Total Count with Pop Style
            const countEl = document.getElementById('loc-count');
            // Subtract the virtual Unassigned/UNKNOWN so they don't inflate the count.
            if (countEl) countEl.innerText = "Total Locations: " + Math.max(0, rowOnly.length - (unassignedRow ? 1 : 0) - (unknownRow ? 1 : 0));

            const table = document.getElementById('location-table');
            if (table) {
                table.innerHTML = ordered.map(entry => {
                    if (entry.divider) {
                        return `<tr class="loc-divider"><td colspan="5" style="background:#15151f; color:#9aa; font-weight:800; letter-spacing:1px; padding:6px 14px; border-top:2px solid #444; border-bottom:1px solid #2a2a3a; font-size:var(--fcc-fs-label); text-transform:uppercase;">${entry.divider}</td></tr>`;
                    }
                    const l = entry.row;
                    // 3. Status Pop Logic (Red/Green/White)
                    let statusHtml = '';
                    let occColor = '#fff'; // Default White (Under Capacity)

                    if (l._countUnread) {
                        // reads-1: Spoolman didn't answer and this row has no
                        // earlier count: unknown, never a confident 0/N.
                        statusHtml = `<span class="text-pop loc-count-unread" style="font-weight:900; font-size:1.1rem; color:#ffd54a;" title="Not counted: Spoolman didn't answer">?</span>`;
                    } else if (l.Occupancy && l.Occupancy !== '--') {
                        const parts = l.Occupancy.split('/');
                        if (parts.length === 2) {
                            const cur = parseInt(parts[0]);
                            const max = parseInt(parts[1]);

                            if (!isNaN(cur) && !isNaN(max)) {
                                if (cur >= max) occColor = '#ff4444';      // Red (Full or Overfilled)
                                else if (cur === 0) occColor = '#ffc107'; // Yellow (Empty)
                                else occColor = '#fff'; // White (Default)
                            }
                        }
                        // GOLD STANDARD: High Contrast Pop
                        statusHtml = `<div class="d-flex align-items-center"><span class="text-pop" style="font-weight:900; font-size:1.1rem; color:${occColor};">${l.Occupancy}</span>`;
                        if (occColor === '#ffc107') {
                            statusHtml += `<span class="text-pop" title="Empty Capacity" style="font-size:1.3rem; margin-left: 6px; line-height: 1;">⚠️</span>`;
                        }
                        statusHtml += `</div>`;
                    } else {
                        statusHtml = `<span style="color:#666; font-style:italic; font-weight:bold;">--</span>`;
                    }

                    // 4. Type Badge
                    const typeBadge = window.typeBadgeHtml(l.Type, l.TypeColor);

                    // L271 Phase 3.5: depth-based indent + a real expand/collapse
                    // toggle driven by the tree (entry.hasKids), replacing the
                    // flat startsWith descendant probe. data-locid + data-ancestors
                    // let applyLocCollapse() hide a whole subtree when any ancestor
                    // is collapsed (nested collapse), independent of re-renders.
                    const lidUC = upper(l.LocationID);
                    const depth = entry.depth || 0;
                    const hasKids = !!entry.hasKids;
                    let indent = '';
                    if (state.locSortBy === 'LocationID') {
                        const pad = depth * 22;
                        let knob;
                        if (hasKids) {
                            // L271 Phase 3.5 (review fix #3): no inline onclick — the
                            // toggle is delegated off .loc-toggle + the row's data-locid
                            // (see scripts.html), so a quote in a LocationID can't break
                            // out into script.
                            knob = `<span class="loc-toggle" title="Collapse / expand" style="cursor:pointer; font-family: monospace; border: 1px solid #555; border-radius: 3px; padding: 0 4px; margin-right: 6px; color:#aaa; background:#222; user-select:none; font-size:1rem; box-shadow:inset 0 0 3px #000;">-</span>`;
                        } else if (depth > 0) {
                            knob = `<span style="display:inline-block; width: 20px; border-left: 2px solid #555; border-bottom: 2px solid #555; height: 16px; margin-right: 8px; margin-bottom: 6px;"></span>`;
                        } else {
                            knob = `<span style="display:inline-block; width: 22px;"></span>`;
                        }
                        indent = `<span style="display:inline-block; width:${pad}px;"></span>${knob}`;
                    }

                    // L271 Phase 3.5 (review fix #3/#8): JSON-encode the ancestor
                    // chain (escaped for the attribute) so a LocationID containing a
                    // space — Spoolman-native names can — survives round-trip
                    // (split(' ') would have shredded it), and a quote can't break the
                    // attribute. Every interpolated user value is escaped (stored XSS
                    // via Name / LocationID).
                    const ancAttr = escAttr(JSON.stringify(entry.ancestors || []));
                    const lidEsc = escAttr(l.LocationID);
                    // Group 41.3 (Claude's call 12): the built-in lists and a
                    // "(Room)" FCC only knows from its spools have no row to edit
                    // or delete, and the server refuses a delete of any id with no
                    // row, so a Spoolman-native row keeps only its ✏️ (saving it
                    // there makes it an FCC location). Keyed on the server's
                    // Synthesized flag, never the Type (Group 41 review): a real
                    // "Virtual Room / Zone" row, prod's blank-id "Unknown
                    // Location" row and a promoted blank-Type parent share Types
                    // with synthesized rows, and lost their buttons.
                    const synth = !!l.Synthesized;
                    const canEdit = !synth || l.Type === 'Spoolman Native';

                    return `
                <tr data-locid="${escAttr(lidUC)}" data-ancestors="${ancAttr}" id="loc-row-${lidEsc}">
                    <td class="col-id" style="font-weight:bold; color:#00d4ff; font-size:1.1rem; white-space: nowrap;">${indent}${escHtml(l.LocationID)}</td>
                    <td class="col-name text-pop-light" style="font-weight:800; font-size:1.1rem; color:#fff;">${escHtml(l.Name)}</td>
                    <td class="col-type">${typeBadge}</td>
                    <td class="col-status">${statusHtml}</td>
                    <td class="col-actions text-end" style="white-space: nowrap;">
                        <button class="btn btn-sm btn-outline-light me-1 btn-qr" data-id="${lidEsc}" title="Show QR">📱 QR</button>
                        ${canAddChild(l) ? `<button class="btn btn-sm btn-outline-success me-1 btn-add-child" data-id="${lidEsc}" title="Add a child location here">➕</button>` : ''}
                        ${canEdit ? `
                        <button class="btn btn-sm btn-outline-warning me-1 btn-edit" data-id="${lidEsc}">✏️</button>` : ''}
                        ${!synth ? `
                        <button class="btn btn-sm btn-outline-danger me-1 btn-delete" data-id="${lidEsc}">🗑️</button>` : ''}
                        <button class="btn btn-sm btn-info btn-manage fw-bold" data-id="${lidEsc}">Manage</button>
                    </td>
                </tr>`;
                }).join('');
                applyLocCollapse();
                _syncPinPrintersBtn();
            }
};

// L271 Phase 3.5 — pin-printers-to-top toggle (persisted, per the
// pre-Config-system localStorage convention). When ON, printer subtrees float
// to a pinned group at the top of the Location Manager tree for quick access.
const PIN_PRINTERS_KEY = 'fcc.locMgr.pinPrintersTop';
const _readPinPrinters = () => {
    try { return localStorage.getItem(PIN_PRINTERS_KEY) === '1'; } catch (_) { return false; }
};
const _syncPinPrintersBtn = () => {
    const btn = document.getElementById('loc-pin-printers-btn');
    if (!btn) return;
    const on = _readPinPrinters();
    // L271 Phase 3.5 (review fix #16): pin only affects the LocationID tree
    // view. In any other sort, disable + grey the button (and don't show the
    // lit "Pinned" state) so it isn't a confusing no-op.
    const treeMode = state.locSortBy === 'LocationID';
    btn.disabled = !treeMode;
    btn.style.opacity = treeMode ? '' : '0.5';
    btn.title = treeMode
        ? 'Float printers to the top of the tree for quick access'
        : 'Sort by ID to pin printers';
    const lit = on && treeMode;
    btn.classList.toggle('active', lit);
    btn.classList.toggle('btn-warning', lit);
    btn.classList.toggle('btn-outline-warning', !lit);
    btn.setAttribute('aria-pressed', lit ? 'true' : 'false');
    btn.innerHTML = on ? '📌 Printers Pinned' : '📌 Pin Printers';
};
window.toggleLocPinPrinters = () => {
    if (state.locSortBy !== 'LocationID') return;  // no-op outside the tree view
    const next = _readPinPrinters() ? '0' : '1';
    try { localStorage.setItem(PIN_PRINTERS_KEY, next); } catch (_) { /* private mode */ }
    state.lastLocationsHash = null;  // force a full re-render (tree shape changes)
    _syncPinPrintersBtn();
    fetchLocations();
};

const fetchLocations = () => {
    // Asked while a read is out: that one may have left before what was just saved (two badge
    // colors picked one after the other, Group 71.5), so one more goes once it is in.
    _fetchLocationsAgain = _fetchLocationsInflight;
    if (_fetchLocationsInflight) return;
    _fetchLocationsInflight = true;
    fetch('/api/locations')
        .then(r => r.json().then(d => _renderLocationsPayload(d, _locationsReadFromHeaders(r))))
        .catch(e => console.warn("fetchLocations failed:", e))
        .finally(() => {
            _fetchLocationsInflight = false;
            if (_fetchLocationsAgain) fetchLocations();
        });
};
window._renderLocationsPayload = _renderLocationsPayload;
window.fetchLocations = fetchLocations;

window.sortLocations = (col) => {
    if (state.locSortBy === col) {
        state.locSortDir *= -1;
    } else {
        state.locSortBy = col;
        state.locSortDir = 1;
    }
    state.lastLocationsHash = null; // Force DOM re-render
    fetchLocations();
};

// L271 Phase 3.5: nested collapse. State lives in state.locCollapsed (a Set of
// uppercased LocationIDs) so it survives the periodic re-render. A row is hidden
// when ANY of its ancestors is collapsed — so collapsing a room hides its
// printer AND that printer's toolheads, and re-expanding the room restores each
// descendant to its own collapsed/expanded state. function-declared (hoisted)
// so _renderLocationsPayload can call it regardless of source order.
function applyLocCollapse() {
    if (!state.locCollapsed) state.locCollapsed = new Set();
    const collapsed = state.locCollapsed;
    document.querySelectorAll('#location-table tr[data-locid]').forEach(tr => {
        // L271 Phase 3.5 (review fix #8): ancestors are JSON-encoded so a
        // LocationID containing a space round-trips intact (a space delimiter
        // would have split it and broken collapse).
        let anc = [];
        try { anc = JSON.parse(tr.dataset.ancestors || '[]'); } catch (_) { anc = []; }
        tr.style.display = anc.some(a => collapsed.has(a)) ? 'none' : '';
        const btn = tr.querySelector('.loc-toggle');
        if (btn) {
            const isColl = collapsed.has(tr.dataset.locid);
            btn.textContent = isColl ? '+' : '-';
            btn.style.color = isColl ? '#fff' : '#aaa';
            btn.style.background = isColl ? '#444' : '#222';
        }
    });
}

window.toggleLocNode = (locId) => {
    if (!state.locCollapsed) state.locCollapsed = new Set();
    const id = String(locId).toUpperCase();
    if (state.locCollapsed.has(id)) state.locCollapsed.delete(id);
    else state.locCollapsed.add(id);
    applyLocCollapse();
};

window.showGlobalQrModal = (locId) => {
    if (!locId) return;
    const safeStr = String(locId).replace(/['"]/g, '');
    generateSafeQR('loc-qr-view-container', "LOC:" + safeStr, 200);
    const labelEl = document.getElementById('loc-qr-view-label');
    if (labelEl) labelEl.innerText = safeStr;      // the place's ID, never the code it is drawn from
    
    if (!modals.locQrViewModal) {
        const el = document.getElementById('locQrViewModal');
        if(el) modals.locQrViewModal = new bootstrap.Modal(el);
    }
    if (modals.locQrViewModal) modals.locQrViewModal.show();
};

// L184 — log-pill state. Tracks the time of the newest entry the user
// has "seen" (i.e. that was current the last time the dashboard log
// panel was visible OR the pill overlay was opened/dismissed). Anything
// newer counts as unread. Persisted across page reloads via localStorage
// so a sticky modal stack doesn't reset the count on every refresh.
const LOG_PILL_KEY = 'fcc.logPill.lastSeenTime';
const _readLastSeenTime = () => {
    try {
        const v = localStorage.getItem(LOG_PILL_KEY);
        return v || '';
    } catch (_) { return ''; }
};
const _writeLastSeenTime = (t) => {
    try { localStorage.setItem(LOG_PILL_KEY, t || ''); } catch (_) { /* private mode */ }
};
// Group 62.7(d): the entry's `ts` (epoch ms, strictly increasing; state.py) sorts across
// midnight, which 'HH:MM:SS' compared as text didn't: a line after midnight never raised
// the pill. An entry with no `ts` (an older FCC) keeps the text compare; with no seen
// `ts` stored yet (a browser that last saw an older FCC), every entry reads as unseen,
// once, until the list is opened.
const LOG_PILL_TS_KEY = 'fcc.logPill.lastSeenTs';
const _readLastSeenTs = () => {
    try {
        const v = localStorage.getItem(LOG_PILL_TS_KEY);
        const n = v == null || v === '' ? NaN : Number(v);
        return Number.isFinite(n) ? n : null;
    } catch (_) { return null; }
};
const _writeLastSeenTs = (ts) => {
    try { localStorage.setItem(LOG_PILL_TS_KEY, String(ts)); } catch (_) { /* private mode */ }
};
const _updateLogPill = (logs) => {
    const pill = document.getElementById('fcc-log-pill');
    if (!pill) return;
    const lastSeen = _readLastSeenTime();
    const lastSeenTs = _readLastSeenTs();
    const unseen = (logs || []).filter(l => (typeof l.ts === 'number'
        ? (lastSeenTs == null || l.ts > lastSeenTs)
        : (l.time || '') > lastSeen));
    if (unseen.length === 0) {
        pill.style.display = 'none';
        return;
    }
    const countEl = document.getElementById('fcc-log-pill-count');
    if (countEl) countEl.innerText = String(unseen.length);
    // Use !important via inline style to override any CSS display:none.
    pill.style.setProperty('display', 'inline-flex', 'important');
    pill.style.alignItems = 'center';
    // Brief flash to draw the eye to a fresh entry.
    pill.classList.remove('fcc-log-pill-flash');
    void pill.offsetWidth;  // force reflow so re-adding restarts the animation
    pill.classList.add('fcc-log-pill-flash');
};

// What a press in the list says while the list is up (review 3, R3-4: a 📝 Read the report
// that couldn't open its window said so only in a toast, whose layer is under the list, and
// drawn where the list is): a line of the list's own, under its title. '' clears it.
window.logPillNotice = (msg) => {
    const el = document.getElementById('fcc-log-pill-notice');
    if (!el) return;
    el.textContent = msg || '';
    el.style.display = msg ? 'block' : 'none';
};

window.openLogPillOverlay = () => {
    // Snapshot the latest logs and render them in a mountOverlay so the
    // panel sits above any modal stack. Closing marks every entry as seen.
    // Group 67.2: a read that fails says so (7 s), and marks nothing seen; it had
    // no catch, so with FCC not answering a tap opened nothing and said nothing.
    const notRead = () => showToast("FCC didn't answer, so the Activity Log couldn't be shown. "
        + 'Try again in a moment.', 'error', 7000);
    fetch('/api/logs').then(r => (r.ok ? r.json().catch(() => null) : null)).then(d => {
        if (!d || !Array.isArray(d.logs)) { notRead(); return; }
        const logs = d.logs;
        if (logs.length) {
            _writeLastSeenTime(logs[0].time || '');
            // The newest stamp, wherever its line sits (the review of Group 62: two lines
            // logged at once could reach the list out of order, and the newer one then
            // read as new right after the list was read).
            const stamps = logs.map((l) => l.ts).filter((t) => typeof t === 'number');
            if (stamps.length) _writeLastSeenTs(Math.max(...stamps));
        }
        // Contrast note: avoid Bootstrap's `text-muted` (#6c757d) — it
        // hits ~1.4:1 against the dark overlay bg and reads as gray-on-gray.
        // Use explicit rgba(255,255,255,0.7) for low-emphasis text instead.
        const rows = logs.map(l =>
            `<div class="log-${l.type}" style="padding:2px 4px; border-bottom:1px solid #222;">[${l.time}] ${l.msg}</div>`
        ).join('') || '<div class="small p-3" style="color: rgba(255,255,255,0.7);">Activity Log is empty.</div>';
        const html = `
            <div style="background:#1e1e1e; color:#fff; border:2px solid #0ff;
                        border-radius:8px; padding:14px 16px; min-width:min(26.25rem,90vw); max-width:90vw;
                        max-height:80vh; display:flex; flex-direction:column;">
                <div class="d-flex justify-content-between align-items-center mb-2">
                    <div style="font-weight:bold; font-size:1.1em; color:#0ff;">📡 Activity Log</div>
                    <button id="fcc-log-pill-close" class="btn btn-sm btn-outline-info">Close</button>
                </div>
                <div id="fcc-log-pill-notice" class="fcc-log-pill-notice" role="alert" style="display:none;"></div>
                <div style="overflow-y:auto; font-family:monospace; font-size:0.85rem;
                            background:#0a0a0a; padding:8px; border:1px solid #333; flex:1 1 auto;">
                    ${rows}
                </div>
                <div class="mt-2 small" style="color: rgba(255,255,255,0.7);">Press <kbd style="background:#111; color:#0ff; padding:1px 5px;">Esc</kbd> to close. New entries are marked read when this panel opens.</div>
            </div>
        `;
        const handle = window.mountOverlay({
            id: 'fcc-log-pill-overlay',
            content: html,
            tier: 'standard',
            backdrop: true,
            backdropDismiss: true,
        });
        const closeBtn = handle.element.querySelector('#fcc-log-pill-close');
        if (closeBtn) closeBtn.onclick = () => handle.cleanup();
        // Hide the pill now that the user has acknowledged.
        const pill = document.getElementById('fcc-log-pill');
        if (pill) pill.style.display = 'none';
    }, notRead);
};

// L28 root cause: this poll fired on a 5s heartbeat without an in-flight
// guard and without a .catch(), so a slow backend (e.g. mid-PATCH) would
// pile fetches up until Chrome hit net::ERR_NO_BUFFER_SPACE — at which
// point every poll started rejecting and the unhandled rejections cascaded
// into a "frozen" frontend. Guard + catch keep the poll well-behaved under
// load: ticks back off automatically while a request is still pending.
//
// L206: render path extracted to _renderLogsPayload so the bulk-pulse
// dispatcher can hand pre-fetched data directly into the renderer without
// triggering another /api/logs round-trip.
// `opts.sentAt`: when this answer was asked for, on the page's own clock.
const _renderLogsPayload = (d, force = false, opts = null) => {
    if (!d) return;
    // Above the hash check, so an answer it dropped as stale can't leave the
    // next one, the same text, unread (Group 58).
    _syncAuditSignal(d, opts);
    // --- NO WIGGLE CHECK ---
    const contentHash = JSON.stringify(d);
    if (!force && state.lastLogHash === contentHash) return;
    state.lastLogHash = contentHash;
    // -----------------------

    // THE PAUSE. Everything below this — the pill, the Spoolman dot, the audit
    // and bulk-move syncs — must keep running while paused; only the visible
    // list is frozen, so text stays selectable mid-copy. (On resume, pauseLogs
    // clears lastLogHash and forces a refresh, otherwise the hash check above
    // would skip the catch-up render and leave the panel stale.)
    const logsEl = state.logsPaused ? null : document.getElementById('live-logs');
    if (logsEl && d.logs) {
        // The keyboard on a report line's 📝 Read the report stays on that line's 📝 through
        // the redraw (Group 58, review 3): every redraw replaces the buttons, so the keyboard
        // fell to the page, and the report window's Close, which gives the keyboard back to
        // the 📝 it was asked from, found it gone.
        const had = document.activeElement;
        const inLog = !!(had && had !== logsEl && logsEl.contains(had) && had.dataset);
        const keep = inLog ? had.dataset.auditReport : null;
        // So does the keyboard on a line's 🏷️ Flag #57 again (Group 69's review, C5), found
        // again by what it flags.
        const keepFlag = (inLog && had.classList && had.classList.contains('fcc-reflag-btn'))
            ? [had.getAttribute('data-reflag-type'), had.getAttribute('data-reflag-id')] : null;
        logsEl.innerHTML = d.logs.map(l => {
            let extraHtml = '';
            let extraClass = '';
            if (l.meta && l.meta.type === 'cancel_deduct_pending') {
                // Cancelled-print partial deduct awaiting preview/confirm (§9.7).
                // openCancelReview() takes no args (it lists ALL pending), so no
                // meta is interpolated — nothing to inject.
                extraClass = ' cancel-review-log';
                extraHtml = `<button class="btn btn-sm btn-outline-warning ms-2 py-0 px-1" onclick="window.openCancelReview()">🛑 Review</button>`;
            }
            return `<div class="log-${l.type}${extraClass}">[${l.time}] ${l.msg}${extraHtml}</div>`;
        }).join('');
        if (keep) {
            const again = Array.from(logsEl.querySelectorAll('.fcc-audit-report-open'))
                .find((b) => b.dataset.auditReport === keep);
            if (again) { try { again.focus({ preventScroll: true }); } catch (_) { /* noop */ } }
        }
        if (keepFlag) {
            const again = Array.from(logsEl.querySelectorAll('.fcc-reflag-btn'))
                .find((b) => b.getAttribute('data-reflag-type') === keepFlag[0]
                    && b.getAttribute('data-reflag-id') === keepFlag[1]);
            if (again) { try { again.focus({ preventScroll: true }); } catch (_) { /* noop */ } }
        }
    }
    _updateLogPill(d.logs || []);

    const sSpool = document.getElementById('st-spoolman');
    if (d.status) {
        if (sSpool) sSpool.className = `status-dot ${d.status.spoolman ? 'status-on' : 'status-off'}`;
    }

    _syncBulkMoveSignal(d);
};

// The page's own clock, which a wall-clock step can't move (the heartbeat's
// sentAt, Group 57 review).
const _pageClock = () => ((typeof performance !== 'undefined' && performance && typeof performance.now === 'function')
    ? performance.now() : Date.now());
window.fccPageClock = _pageClock;

// The page's own date, for a mark the server stamps with a day: its clock may be
// UTC, where the evening is already tomorrow.
window.fccLocalDay = () => {
    const d = new Date();
    const pad = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};

// True when a place id names ❓ Unknown, the lost list: UNKNOWN in any case, with or
// without JSON quotes or spaces round it (locations_db.names_unknown's twin). Unknown is
// never a home, so a trail naming it is no trail (Group 69.4; Group 69's review, B2: the
// spool window read "Deployed: UNKNOWN" for an Unassigned spool an older FCC left so).
window.fccNamesUnknown = (value) =>
    String(value == null ? '' : value).replace(/"/g, '').trim().toUpperCase() === 'UNKNOWN';

// Which audit lost a spool (Group 58, spoolman_api.audit_lost_from's answer: `lost_from`,
// {place, slot, on}; `slot` and `on` are '' on an older note) in the words every
// surface shows: `where` ("LR-MDB-1 slot 2") and `by` ("the audit of LR-MDB-1 slot 2
// on 2026-11-01", spoolman_api.audit_lost_words' twin). null when none did.
window.auditLostWords = (lost) => {
    if (!lost || !lost.place) return null;
    const where = lost.slot ? `${lost.place} slot ${lost.slot}` : String(lost.place);
    return { where, by: `the audit of ${where}${lost.on ? ` on ${lost.on}` : ''}` };
};

// Which run of FCC an audit's id belongs to: logic.new_audit_id is <boot token>-<n>.
const _auditRun = (id) => {
    const text = String(id);
    const at = text.lastIndexOf('-');
    return at < 0 ? text : text.slice(0, at);
};

// An audit this page believed in is gone, and none of its own requests ended
// it. Says why from the server's word: audit_end names how the last audit ended.
// None, or an id from another run of FCC, is a restart (the session lives in FCC's
// memory). A later audit's id from this same run is no restart: the one this page
// believed in ended elsewhere, and that one after it (a hidden panel hears only
// the heartbeat, and both can fall between two ticks). An audit that ended under
// the page matters: the scans it was taking go to the buffer now, and the next
// location label moves the buffer.
const _sayAuditEndedUnderPage = (end) => {
    if (end && end.id != null && end.id === state.auditEndedHere) return;
    const same = !!end && (state.auditId == null || end.id === state.auditId);
    const sameRun = same || (!!end && _auditRun(end.id) === _auditRun(state.auditId));
    const idle = state.auditIdleMin ? `idle for ${state.auditIdleMin} minutes` : 'left idle';
    const how = !sameRun ? 'FCC restarted' : (same && end.why === 'idle' ? idle : 'elsewhere');
    const place = (same && end.location) || state.auditLocation || '';
    const msg = `The audit${place ? ` of ${place}` : ''} ended (${how}): scans go to the buffer again.`;
    showToast(msg, 'warning', 7000);
    if (window.logClientEvent) window.logClientEvent(`⚠️ ${window.escHtml ? window.escHtml(msg) : msg}`, 'WARNING');
};

// Group 58: the one owner of what the heartbeat says about an audit, for both
// its shapes (/api/logs and a paused log's `status`) and the panel's own poll,
// which sees an end first. It compares against what this page believes, not
// against the last heartbeat, so a wrong belief heals at the next tick: a refused
// start used to sit there until a reload, turning the tile into a disguised
// Cancel. `opts.sentAt` (page clock): an answer asked for before this page last
// changed its mind says nothing about now, and a heartbeat takes seconds. While
// one of this page's own requests is out, the "none" may be its own Done or
// Cancel and its answer will say so: warning here would cry wolf on every
// scanned Done, because the panel's 2 s poll can land before that answer.
// Which audit runs, and where, comes from here too (a hidden panel has no poll): a
// scan is stamped with the id (inv_cmd.js), so an old one would have every scan
// refused while another audit runs. An answer sent before the place was last learned
// says nothing about it, or about the id: a heartbeat can take seconds, and a slow one
// took the place back off the pill.
const _syncAuditSignal = (src, opts = null) => {
    if (!src) return;
    const said = src.audit_active !== undefined ? src.audit_active : src.active;
    if (said === undefined) return;
    const active = !!said;
    const sentAt = opts ? opts.sentAt : null;
    if (sentAt != null && sentAt < state.auditChangedAt) return;
    if (!active && state.auditActive && state.auditRequestsOut > 0) return;
    const first = state.lastAuditState === null;
    state.lastAuditState = active;
    if (active && !(sentAt != null && sentAt < state.auditLocationAt)) {
        if (src.audit_id != null) state.auditId = src.audit_id;
        if (src.audit_location !== undefined && (src.audit_location || '') !== state.auditLocation) {
            state.auditLocation = src.audit_location || '';
            state.auditLocationAt = sentAt != null ? sentAt : _pageClock();
            if (window.updateAuditPill) window.updateAuditPill();
        }
    }
    if (active === state.auditActive) {
        if (first && window.updateAuditVisuals) window.updateAuditVisuals();
        return;
    }
    state.auditActive = active;
    // Two answers can pass each other: the older one mustn't change it back
    // and have the next tick warn a second time.
    state.auditChangedAt = sentAt != null ? sentAt : _pageClock();
    if (!active) {
        _sayAuditEndedUnderPage(src.audit_end);
        state.auditLocation = '';
        state.auditId = null;
    }
    if (window.updateAuditVisuals) window.updateAuditVisuals();
};
window._syncAuditSignal = _syncAuditSignal;

// L298 Phase 2/3 — sync the bulk-move session so a session started/ended
// ANYWHERE (another tab, a page reload, the idle watchdog) repaints this tab's
// deck QR. Keyed on active+stage together, not just `active`: an active-only
// edge left a reloaded tab painting 'idle' over a live session, turning the deck
// button into a disguised Cancel.
//
// Phase 3 factored this out of _renderLogsPayload because BOTH heartbeat shapes
// carry the signal: the 'logs' section and the derived 'status' one. When it was
// written, a paused Activity Log asked for 'status' instead of 'logs', so a
// logs-only sync left a paused tab deaf while the server's idle watchdog could
// cancel the session under it. Since 2026-08-05 a pause freezes only the drawing
// and the tick always asks for 'logs' (updateLogState), so no page asks for
// 'status' alone today (Group 67.7).
const _syncBulkMoveSignal = (src) => {
    if (!src || src.bulk_move_active === undefined) return;
    const stage = src.bulk_move_active ? (src.bulk_move_stage || 'awaiting_source') : 'idle';
    const sig = `${src.bulk_move_active}|${stage}`;
    if (sig === state.lastBulkMoveState) return;
    state.lastBulkMoveState = sig;
    state.bulkMoveActive = src.bulk_move_active;
    state.bulkMoveStage = stage;
    if (window.updateBulkMoveVisuals) window.updateBulkMoveVisuals();
};
window._syncBulkMoveSignal = _syncBulkMoveSignal;
window._renderLogsPayload = _renderLogsPayload;

let _updateLogStateInflight = false;
const updateLogState = (force = false) => {
    // PAUSE IS A RENDER-FREEZE, NOT A FETCH-FREEZE (2026-08-05).
    // Pause exists so the displayed list stops moving while you copy an error
    // out of it — not so the tab goes deaf. It used to early-return here, which
    // stopped polling entirely, so: the "N new" pill never appeared (its only
    // call site is inside the render path), and every flag riding this payload
    // (audit_active, bulk_move_active/stage, undo_available) stopped arriving,
    // leaving deck tiles stale against sessions the server had already ended.
    // Keep fetching; _renderLogsPayload skips only the list rewrite.
    // Load is unchanged — this is the rate an unpaused dashboard already polls.
    if (_updateLogStateInflight) return;
    _updateLogStateInflight = true;
    const sentAt = _pageClock();
    fetch('/api/logs').then(r => r.json()).then(d => _renderLogsPayload(d, force, { sentAt }))
        .catch(e => console.warn("updateLogState failed:", e))
        .finally(() => { _updateLogStateInflight = false; });
};

// --- MODAL HELPERS ---
// Bumped every time a gating dialog ARMS. The hidden.bs.modal scan-gate
// release compares against it so a dialog re-shown from inside a previous
// dialog's callback can't be torn down by the previous one's `hidden` event.
let _confirmGeneration = 0;

// --- GATING-DIALOG LIFECYCLE (eject re-prompt drop, 2026-09-12) ---
// #confirmModal / #safetyModal / #actionModal are single Bootstrap instances
// that FCC re-shows from inside their OWN callbacks (eject -> active-print
// re-prompt -> "true unassign"). Bootstrap 5.3 silently IGNORES show() while a
// modal is still fading out, and hide() while it is still fading in — by
// design, no event, no error. confirmAction runs its callback in the same tick
// as hide(), so a backend that answered require_confirm inside the fade had its
// re-prompt DROPPED: no dialog, no toast, no request, and a still-armed
// pendingConfirm that a later CMD:CONFIRM scan fired with nothing on screen.
// The defect is FCC's call order, so respect the lifecycle: track each gating
// modal's phase from Bootstrap's PUBLIC events (never the private
// _isTransitioning) and queue the one call Bootstrap would have dropped.
const SCAN_GATING_MODALS = ['confirmModal', 'safetyModal', 'actionModal'];
const _gatingPhase = {};    // id -> 'showing' | 'shown' | 'hiding' | 'hidden'
const _deferredShow = {};   // id -> token of the ONE show queued for hidden.bs.modal
const _deferredHide = {};   // id -> token of the ONE hide queued for shown.bs.modal
// The phase is mirrored onto the dialog as data-fcc-phase so global.css can keep
// a dialog that is still fading in from taking clicks (Group 41.2).
const _setGatingPhase = (el, id, phase) => {
    _gatingPhase[id] = phase;
    if (phase) el.dataset.fccPhase = phase;
    else delete el.dataset.fccPhase;
};
[['show.bs.modal', 'showing'], ['shown.bs.modal', 'shown'],
 ['hide.bs.modal', 'hiding'], ['hidden.bs.modal', 'hidden']].forEach(([evt, phase]) => {
    // Capture phase: the phase is current before ANY element- or document-level
    // listener (including the queued show/hide below) runs for this event.
    document.addEventListener(evt, (ev) => {
        const id = ev.target && ev.target.id;
        if (!SCAN_GATING_MODALS.includes(id)) return;
        // A `hidden` from an OLD hide can land after a newer show() already
        // started (Bootstrap accepts show() during the backdrop-fade tail).
        if (phase === 'hidden' && _gatingPhase[id] !== 'hiding') return;
        const prev = _gatingPhase[id];
        _setGatingPhase(ev.target, id, phase);
        // show/hide are cancelable and capture runs first, so re-check after the
        // dispatch: a later preventDefault() means the transition never started.
        if (phase === 'showing' || phase === 'hiding') {
            queueMicrotask(() => { if (ev.defaultPrevented && _gatingPhase[id] === phase) _setGatingPhase(ev.target, id, prev); });
        }
    }, true);
});
// Genuinely ON SCREEN: fully faded in and not yet dismissed. The scan router
// (inv_cmd.js) requires this before a CONFIRM scan may fire a callback.
const isGatingModalOnScreen = (id) => {
    const el = document.getElementById(id);
    if (_gatingPhase[id] !== 'shown' || !el || !el.classList.contains('show')) return false;
    // Shown is not visible: a mountOverlay panel (z 20000) can sit on top of a
    // Bootstrap modal (z 1100), e.g. "Clear entire Buffer?" behind the bulk-move
    // panel. Hit-test the dialog's centre so a CONFIRM scan never fires a dialog
    // nobody can see (2026-09-12 review). A toast is no cover: it comes up in the middle of
    // the screen, over the dialog's own, and since it takes the pointer (Group 71.6b) it would
    // be the hit, and "Scan to confirm" and Enter would do nothing until it had gone.
    const content = el.querySelector('.modal-content');
    if (!content) return true;
    const r = content.getBoundingClientRect();
    if (!r.width || !r.height) return false;
    const hit = document.elementsFromPoint(r.left + r.width / 2, r.top + r.height / 2)
        .find((n) => !n.closest('#toast-container'));
    return !!hit && el.contains(hit);
};
window.isGatingModalOnScreen = isGatingModalOnScreen;
// Showing, shown, or queued to show — lets the scan router tell "not on screen
// YET" apart from "dismissed".
window.isGatingModalPending = (id) => _gatingModalPending(id);
// Still owns the scan gate: showing, shown, or queued to show.
const _gatingModalPending = (id) => {
    const el = document.getElementById(id);
    return !!_deferredShow[id] || _gatingPhase[id] === 'showing' || _gatingPhase[id] === 'shown'
        || (!!el && el.classList.contains('show'));
};
const _showGatingModal = (id) => {
    const inst = modals[id];
    const el = document.getElementById(id);
    if (!inst || !el) return;
    // A fresh prompt supersedes a hide closeModal queued during the fade-in: the
    // dialog is already on its way up, so it stays up showing the new text.
    _deferredHide[id] = null;
    // `.show` is removed synchronously once a hide really starts, so a stale
    // 'hiding' (hide prevented) never parks a prompt forever.
    if (_gatingPhase[id] !== 'hiding' || el.classList.contains('show')) { inst.show(); return; }
    // Mid-hide: show() would be dropped. Queue exactly ONE show for hidden.bs.modal.
    // The caller has already re-armed msg + callback synchronously, so if another
    // prompt arrives before then, the newest text and callback win.
    if (_deferredShow[id]) return;
    const token = {};
    _deferredShow[id] = token;
    // Element-level, so it runs BEFORE the document-level scan-gate release below
    // (pinned by tests/test_confirm_chain_reshow_e2e.py).
    el.addEventListener('hidden.bs.modal', () => {
        if (_deferredShow[id] !== token) return;   // cancelled by closeModal / superseded
        _deferredShow[id] = null;
        inst.show();
    }, { once: true });
};
const closeModal = (id) => {
    const inst = modals[id];
    if (inst) {
        // A queued re-show must not resurrect a prompt that was just closed.
        _deferredShow[id] = null;
        const el = document.getElementById(id);
        if (_gatingPhase[id] === 'showing' && el) {
            // Mid-fade-in: hide() would be dropped, leaving a dialog on screen
            // whose callback already ran. Queue ONE hide for shown.bs.modal.
            if (!_deferredHide[id]) {
                const token = {};
                _deferredHide[id] = token;
                el.addEventListener('shown.bs.modal', () => {
                    if (_deferredHide[id] !== token) return;   // a new prompt re-armed it
                    _deferredHide[id] = null;
                    inst.hide();
                }, { once: true });
            }
        } else {
            inst.hide();
        }
    }
    state.activeModal = null;
};
// #confirmModal's message keeps a place id whole (Derek's look of 2026-11-04: Undo Last
// Move's question read "SHELF-2- / R3"), as fccKeepWhole keeps a button's, and wraps at
// its spaces. Its text is escaped here, and a line break kept as innerText kept it. An id
// longer than the line itself (a very long one on a phone at Extra Large) breaks at its
// hyphens again, measured once the dialog is shown, as fccFitQuestion does a question's.
const _confirmMsgHtml = (msg) => fccKeepWhole(String(msg == null ? '' : msg)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')).replace(/\r?\n/g, '<br>');
const _fitConfirmMsg = () => {
    const el = document.getElementById('confirm-msg');
    if (!el || !el.classList) return;
    el.classList.remove('fcc-keep-whole-off');
    if (el.querySelector('.fcc-keep-whole') && el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 1) {
        el.classList.add('fcc-keep-whole-off');
    }
};
document.addEventListener('shown.bs.modal', (e) => { if (e.target && e.target.id === 'confirmModal') _fitConfirmMsg(); });
const requestConfirmation = (msg, cb) => {
    document.getElementById('confirm-msg').innerHTML = _confirmMsgHtml(msg);
    _fitConfirmMsg();
    state.pendingConfirm = cb; _confirmGeneration++; _showGatingModal('confirmModal'); state.activeModal = 'confirm';
};
// Take the callback and null it BEFORE running it: a callback that re-prompts
// synchronously arms a NEW pendingConfirm, which a trailing null would wipe.
const confirmAction = (y) => { const cb = state.pendingConfirm; state.pendingConfirm = null; closeModal('confirmModal'); if (y && cb) cb(); };
const promptSafety = (msg, cb) => { document.getElementById('safety-msg').innerText = msg; state.pendingSafety = cb; _confirmGeneration++; _showGatingModal('safetyModal'); state.activeModal = 'safety'; };
const confirmSafety = (y) => { const cb = state.pendingSafety; state.pendingSafety = null; closeModal('safetyModal'); if (y && cb) cb(); };
const promptAction = (t, m, btns) => {
    document.getElementById('action-title').innerText = t;
    document.getElementById('action-msg').innerHTML = m;
    state.modalCallbacks = [];
    document.getElementById('action-buttons').innerHTML = btns.map((b, i) => {
        state.modalCallbacks.push(b.action);
        return `<div class="modal-action-card" onclick="closeModal('actionModal');state.modalCallbacks[${i}]()"><div id="qr-act-${i}" class="bg-white p-1 rounded mb-2"></div><button class="btn btn-primary modal-action-btn">${b.label}</button></div>`;
    }).join('');
    btns.forEach((_, i) => generateSafeQR(`qr-act-${i}`, `CMD:MODAL:${i}`, 100));
    _confirmGeneration++; _showGatingModal('actionModal'); state.activeModal = 'action';
};

// --- SMART SYNC PROTOCOL (Heartbeat) ---
//
// L206: replaced fan-out (~12 reqs/5s) with a single `/api/dashboard_pulse`
// call per tick. Each section's renderer was extracted upstream so the
// dispatcher can hand pre-fetched data in without an extra round-trip.
// Adaptive cadence: 5s when active, 15s after 60s idle, 30s when the tab
// is hidden. Visibility/idle changes don't force a re-poll — the next
// scheduled tick just lands sooner or later than it otherwise would.

// Cadence buckets (ms). Tunable in one place if needed.
const PULSE_INTERVAL_ACTIVE = 5000;
const PULSE_INTERVAL_IDLE = 15000;
const PULSE_INTERVAL_HIDDEN = 30000;
const PULSE_IDLE_THRESHOLD_MS = 60000;

// L25 / FilaBridge Phase 0 — fast-poll on a print-finish/cancel edge.
//
// The filament deduct (FilaBridge today; FCC's own cancel detector soon)
// fires on a clock independent of the dashboard pulse. During an UNATTENDED
// print the user is idle and the tab may be hidden, so the pulse sits in the
// 15s/30s bucket and the post-finish weight can lag a full bucket behind the
// deduct. (NOTE: this is NOT the old "cadence drops when the printer goes
// idle" theory — that was wrong; cadence keys on USER inactivity + tab
// visibility, never printer state.) Fix: watch the printer_status section of
// each pulse for a "print just ended" transition (in-progress -> ended) and
// force a short ACTIVE-cadence burst so the fresh weight shows up within ~5s.
// This burst is also the event hook the cancelled-print detector rides.
const PULSE_FAST_POLL_WINDOW_MS = 30000;
const _PRINT_INPROGRESS_STATES = new Set(['PRINTING', 'PAUSED', 'PAUSING', 'RESUMING']);
const _PRINT_ENDED_STATES = new Set(['FINISHED', 'STOPPED', 'IDLE', 'ERROR', 'READY', 'OPERATIONAL']);
let _fastPollUntil = 0;
let _lastPrinterState = {};   // {printerName: 'PRINTING'|... |null} last-seen raw state

let _lastUserActivity = Date.now();
const _bumpUserActivity = () => { _lastUserActivity = Date.now(); };
// Activity bumpers. Notes on coverage:
// - `keydown` covers USB / Bluetooth barcode scanners — they emit
//   synthetic keystrokes to the focused window, so a scan bumps activity
//   the same way a keyboard press does. Only caveat: if the tab is
//   hidden, the scanner's keystrokes go to whatever IS focused (OS
//   shell, another app), not the browser. That's not a cadence problem
//   — there's no way to handle a scan on a hidden tab regardless.
// - `pointerdown` covers both mouse + touch via the unified Pointer
//   Events API; `touchstart` is kept as a belt-and-suspenders for older
//   mobile browsers that fire touch* but not pointer*.
// - When the mobile mode lands (Feature-Buglist L315 — large mobile
//   architectural effort), the cadence buckets themselves may want
//   revisiting (mobile backgrounding fires visibilitychange far more
//   often than desktop tab-switching does, so the 30s "hidden" bucket
//   could be either too aggressive or too conservative depending on
//   battery/cellular use). The activity list itself should already
//   carry over — touchstart + pointerdown is already mobile-correct.
['keydown', 'mousedown', 'pointerdown', 'wheel', 'touchstart'].forEach(ev =>
    document.addEventListener(ev, _bumpUserActivity, { passive: true, capture: true })
);

const _pulseInterval = () => {
    // A recent print-finish/cancel edge forces a short-cadence burst that
    // overrides the idle + hidden buckets, so the deduct's weight update
    // isn't stuck behind the 15s/30s gap (L25).
    if (Date.now() < _fastPollUntil) return PULSE_INTERVAL_ACTIVE;
    if (document.hidden) return PULSE_INTERVAL_HIDDEN;
    if (Date.now() - _lastUserActivity > PULSE_IDLE_THRESHOLD_MS) return PULSE_INTERVAL_IDLE;
    return PULSE_INTERVAL_ACTIVE;
};

// Inspect a dashboard_pulse `printer_status` payload and arm the fast-poll
// burst when any printer transitions from an in-progress state (PRINTING /
// PAUSED / PAUSING / RESUMING) to an ended state (FINISHED / STOPPED / IDLE /
// ERROR / READY / OPERATIONAL) — i.e. a print just completed or was
// cancelled. `state === null` means the printer is offline/unreachable; we
// skip it so an offline blip isn't mistaken for a finish edge.
const _notePrinterStatesForFastPoll = (printerStatus) => {
    if (!printerStatus || typeof printerStatus !== 'object') return;
    for (const name of Object.keys(printerStatus)) {
        const info = printerStatus[name];
        const st = info && info.state;
        if (!st) { _lastPrinterState[name] = null; continue; }
        const now = String(st.state || '').toUpperCase();
        const prev = _lastPrinterState[name];
        if (prev && _PRINT_INPROGRESS_STATES.has(prev) && _PRINT_ENDED_STATES.has(now)) {
            _fastPollUntil = Date.now() + PULSE_FAST_POLL_WINDOW_MS;
        }
        _lastPrinterState[name] = now;
    }
};

// Build the include= list based on what the user can actually see this
// tick. There's no point asking for `locations` if the table isn't on
// screen — saves the backend a Spoolman+locations.json round-trip.
const _computePulseInclude = () => {
    const sections = ['logs'];  // always — needed for status dots + audit watchdog
    const locTable = document.getElementById('location-table');
    if (locTable && locTable.offsetParent !== null) sections.push('locations');
    const manageModal = document.getElementById('manageModal');
    let manageId = null;
    if (manageModal && manageModal.classList.contains('show')) {
        const manageLocId = document.getElementById('manage-loc-id');
        if (manageLocId && manageLocId.value) {
            sections.push('manage');
            manageId = manageLocId.value;
        }
    }
    // Always include printer_status — the widget is on the dashboard and
    // is one of the most useful at-a-glance surfaces. Aggregation cost
    // lives server-side (parallelized) so the network cost is one section
    // in the bulk payload, not N separate fetches.
    sections.push('printer_status');
    // Group 52.1a: the 🏷️ Backlog button's count rides the heartbeat, counted
    // from the tick's own spool-list read (the server reads the list once for
    // every section), so inv_backlog.js no longer polls
    // /api/print_queue/pending on every tick. While the backlog window is
    // open its own list fetch sets the count, so the tick leaves it alone.
    const backlogModal = document.getElementById('backlogModal');
    if (document.getElementById('btn-backlog-count')
            && !(backlogModal && backlogModal.classList.contains('show'))) {
        sections.push('label_backlog');
    }
    // Group 57.2: the ⚠️ Low stock button's count, worked out on the server
    // from the same spool and filament reads as label_backlog (no read of its
    // own). The list itself is still read only when it opens. Not while the
    // backlog window is open either: label_backlog is left out then, so the
    // count would read the filament list on its own every tick, for a button
    // behind that window's backdrop (Group 57 review); it keeps its count.
    if (document.getElementById('btn-low-stock-count')
            && !(backlogModal && backlogModal.classList.contains('show'))) {
        sections.push('low_stock');
    }
    return { sections, manageId };
};
window._computePulseInclude = _computePulseInclude;   // for the node tests

let _pulseInflight = false;
let _pulseNextTimer = null;

// The title-bar counts a tick was to refresh are stale: FCC didn't answer it
// (Group 57 review, round 3), or it hasn't after _PULSE_STALE_MS (round 4: a
// request that hangs, such as a link dropped without closing the connection,
// never fails, so the counts kept looking fresh, and no other tick goes out
// while one is in flight). Its answer, if it comes after all, paints as any
// other: it has the same send time.
const _PULSE_STALE_MS = 30000;      // past the slowest heartbeat (an offline printer's probes)
let _pulseStaleMs = _PULSE_STALE_MS;
const _countsUnanswered = (sections, sentAt) => {
    if (sections.includes('low_stock') && window._renderLowStockCount) {
        window._renderLowStockCount(undefined, { sentAt, unreachable: true });
    }
    if (sections.includes('label_backlog') && window._renderBacklogCount) {
        window._renderBacklogCount({ read_ok: false, unreachable: true }, { sentAt });
    }
};
// _scheduleNextPulse owns every setTimeout we use to drive ticks so the
// visibilitychange handler can cancel-and-reschedule when the tab comes
// back to focus (otherwise the user would wait up to 30s — the hidden-
// bucket scheduled gap — for fresh data after switching back).
const _scheduleNextPulse = (delayMs) => {
    if (_pulseNextTimer !== null) {
        clearTimeout(_pulseNextTimer);
        _pulseNextTimer = null;
    }
    _pulseNextTimer = setTimeout(() => {
        _pulseNextTimer = null;
        _dashboardPulseTick();
    }, delayMs);
};

const _dashboardPulseTick = () => {
    if (_pulseInflight) {
        // Guard: don't stack pulses if the backend is slow. Schedule the
        // next attempt at the current cadence — we'll re-evaluate when
        // the in-flight one returns.
        _scheduleNextPulse(_pulseInterval());
        return;
    }
    _pulseInflight = true;

    const { sections, manageId } = _computePulseInclude();
    // When this tick was sent (Group 57 review): its spool list is read before
    // the printer probes, so its answer can land seconds after a fresher read
    // the page made meanwhile (the Low stock list's own, a buffer refresh after
    // a weigh-out), which an older answer must not paint over. On the page's
    // own clock (performance.now), which a wall-clock step can't move (round
    // 2), as are the reads it is compared with (inv_stock.js, inv_cmd.js).
    const sentAt = (typeof performance !== 'undefined' && performance && typeof performance.now === 'function')
        ? performance.now() : Date.now();
    // Logs stay in the heartbeat even while paused (2026-08-05). Dropping the
    // section used to starve the "N new" pill and every flag riding that
    // payload; the freeze now happens at the render, not the fetch.
    const include = sections;
    let url = `/api/dashboard_pulse?include=${encodeURIComponent(include.join(','))}`;
    if (manageId) url += `&manage_id=${encodeURIComponent(manageId)}`;

    // POST body carries refresh_spool_ids when the buffer has held spools,
    // replacing the old liveRefreshBuffer fetch.
    const heldIds = (state.heldSpools || []).map(s => s.id);
    const fetchOpts = heldIds.length > 0
        ? {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ refresh_spool_ids: heldIds }),
        }
        : { method: 'GET' };

    const staleTimer = setTimeout(() => _countsUnanswered(sections, sentAt), _pulseStaleMs);
    fetch(url, fetchOpts)
        .then(r => r.json())
        .then(payload => {
            if (!payload || typeof payload !== 'object') return;

            // logs / status renderer — handles status dots + audit visuals + log entries
            if (payload.logs) {
                _renderLogsPayload(payload.logs, false, { sentAt });
            } else if (payload.status) {
                // No log entries but still got status — repaint the dot only.
                const sSpool = document.getElementById('st-spoolman');
                if (sSpool) sSpool.className = `status-dot ${payload.status.spoolman ? 'status-on' : 'status-off'}`;
                _syncAuditSignal(payload.status, { sentAt });
                // Same bulk-move sync the logs branch runs — this is the branch a
                // PAUSED Activity Log takes, and it's the only bulk-move signal
                // such a tab receives (updateLogState early-returns while paused).
                _syncBulkMoveSignal(payload.status);
            }
            // reads-1: `spool_read` says whether the tick's one spool-list read
            // worked; on a failed read the locations counts and the printer
            // heads are zero / empty only because nothing was read, so both
            // renderers keep what they drew and say Spoolman didn't answer.
            const spoolRead = (payload.spool_read && typeof payload.spool_read === 'object')
                ? payload.spool_read : undefined;
            if (payload.locations) _renderLocationsPayload(payload.locations, spoolRead);
            if (payload.manage) {
                // Group 52.1b: only a list Spoolman really answered renders (an
                // empty box is []); a section that couldn't read it (read_ok:
                // false, no contents) keeps the cards on screen and says so,
                // instead of drawing a slow Spoolman as an empty box.
                if (Array.isArray(payload.manage.contents)) {
                    if (window._renderManagePayload) window._renderManagePayload(payload.manage.id, payload.manage.contents);
                } else if (window._showManageReadFailure) {
                    window._showManageReadFailure(payload.manage.id,
                        payload.manage.read_error || payload.manage.error);
                }
            }
            if (payload.label_backlog && window._renderBacklogCount) {
                window._renderBacklogCount(payload.label_backlog, { sentAt });
            }
            // Asked for and not answered (an FCC from before the count) marks the
            // count stale rather than leaving it looking fresh.
            if (sections.includes('low_stock') && window._renderLowStockCount) {
                window._renderLowStockCount(payload.low_stock, { sentAt });
            }
            if (payload.printer_status) {
                // L25 — note finish/cancel edges to arm the fast-poll burst
                // (runs even if the widget renderer isn't mounted this tick).
                _notePrinterStatesForFastPoll(payload.printer_status);
                if (window.refreshPrinterStatusWidgetFromAggregate) {
                    window.refreshPrinterStatusWidgetFromAggregate(payload.printer_status, spoolRead);
                }
            }
            if (payload.spools_refresh && window._renderSpoolsRefreshPayload) {
                window._renderSpoolsRefreshPayload(payload.spools_refresh, { sentAt });
            }

            // Broadcast for listeners that still poll independently
            // (inv_details modal sync, inv_search results, the backlog window
            // while it is open; its button count came in label_backlog above).
            // These do NOT include liveRefreshBuffer — that's now driven
            // directly by the spools_refresh payload above.
            document.dispatchEvent(new CustomEvent('inventory:sync-pulse', { detail: { source: 'dashboard_pulse' } }));
        }, (e) => {
            // FCC itself didn't answer (the network gone, a restart, an error
            // page that isn't JSON): the title-bar counts this tick was to
            // refresh are stale now, and say so, as on a read Spoolman failed
            // (Group 57 review, round 3: they kept looking fresh). A renderer
            // that throws above is not this: it is only logged below.
            _countsUnanswered(sections, sentAt);
            throw e;
        })
        .catch(e => console.warn("dashboard_pulse failed:", e))
        .finally(() => {
            clearTimeout(staleTimer);
            _pulseInflight = false;
            _scheduleNextPulse(_pulseInterval());
        });
};

window.startSmartSync = () => {
    if (window._smartSyncRunning) return;
    window._smartSyncRunning = true;
    console.log("🔄 Smart Sync Protocol Initiated (adaptive: 5s active / 15s idle / 30s hidden)");
    // Kick the first tick off immediately so the dashboard populates
    // without waiting 5s on cold load.
    _scheduleNextPulse(100);
    // When the user comes back to a tab that was in the 30s hidden
    // bucket, cancel the far-future tick and fire one immediately so
    // they don't see stale data on switch-back. The bump_activity
    // listener fires on the same event but only updates the timestamp;
    // without this re-schedule, the staleness gap could be up to 30s.
    document.addEventListener('visibilitychange', () => {
        _bumpUserActivity();
        if (!document.hidden && !_pulseInflight) {
            _scheduleNextPulse(50);
        }
    });
};

// Test/debug hook: expose the tick directly so a test can fire it
// without waiting on setTimeout.
window._dashboardPulseTickOnce = () => {
    _pulseInflight = false;  // reset in case a prior tick is stuck
    _dashboardPulseTick();
};
// Expose the current-cadence reader for the cadence test.
window._pulseInterval = _pulseInterval;
// How long a tick may hang before the counts say FCC hasn't answered (a test
// sets it short; no argument puts back the 30 s).
window._setPulseStaleMsForTest = (ms) => { _pulseStaleMs = Number.isFinite(ms) ? ms : _PULSE_STALE_MS; };
// L25 fast-poll test hooks — feed synthetic printer_status transitions,
// read whether the burst is armed, and reset state between tests.
window._notePrinterStatesForFastPoll = _notePrinterStatesForFastPoll;
window._fastPollActive = () => Date.now() < _fastPollUntil;
window._resetFastPollForTest = () => { _fastPollUntil = 0; _lastPrinterState = {}; };

// --- GLOBAL MODAL / WINDOW MANAGER ---
document.addEventListener('DOMContentLoaded', () => {
    // Start Heartbeat
    window.startSmartSync();
    // L184 — fire the log poll once immediately so the corner pill can
    // populate without waiting ~5s for the first heartbeat tick.
    updateLogState(true);

    // Prime state.allLocations on cold load. The L206 adaptive pulse only
    // fetches /api/locations when the Location Manager TABLE is visible
    // (see _buildPulseInclude), so on the bare dashboard allLocations would
    // stay []. That silently broke openManage() from every dashboard surface
    // (Printer Status widget tiles, spool-card location badges): openManage
    // looks the id up in state.allLocations and returns early if it's missing,
    // so clicks did nothing with no error. Pre-L206 the unconditional
    // fetchLocations poll kept it populated — restore that guarantee here,
    // and refresh whenever locations change so the cache can't go stale.
    fetchLocations();
    document.addEventListener('inventory:locations-changed', () => fetchLocations());

    // Initialize Wake Lock Handlers
    requestWakeLock();

    // 1. When a modal starts showing
    document.addEventListener('show.bs.modal', function (event) {
        // Auto-collapse Search Offcanvas if open to reduce clicks
        const offcanvasEl = document.getElementById('offcanvasSearch');
        if (offcanvasEl && offcanvasEl.classList.contains('show')) {
            const os = bootstrap.Offcanvas.getInstance(offcanvasEl);
            if (os) os.hide();
        }

        // Calculate and apply stacking z-index for the modal wrapper
        const openModals = document.querySelectorAll('.modal.show').length;
        // BS5 default modal z-index is 1055. Add 10 per subsequent tier.
        const newModalZ = 1055 + (openModals * 10);
        event.target.style.setProperty('z-index', newModalZ, 'important');
    });

    // 2. When modal finishes animating (backdrop is strictly in the DOM)
    document.addEventListener('shown.bs.modal', function () {
        // Find the last added backdrop and stack it purely behind our new modal
        const backdrops = document.querySelectorAll('.modal-backdrop');
        if (backdrops.length > 0) {
            const baseBackdropZIndex = 1050; // BS5 default backdrop z-index
            const newBackdropZ = baseBackdropZIndex + ((backdrops.length - 1) * 10);
            backdrops[backdrops.length - 1].style.setProperty('z-index', newBackdropZ, 'important');
        }
    });

    // 3. When a modal finishes hiding
    document.addEventListener('hidden.bs.modal', function (ev) {
        // Bootstrap aggressively strips '.modal-open' from body when *any* modal hides.
        // We must forcefully restore it if there are other modals still 'underneath' it.
        if (document.querySelectorAll('.modal.show').length > 0) {
            document.body.classList.add('modal-open');
        }

        // --- Scan-gate release (axis-(a) audit, 2026-08-03) ---
        // `state.activeModal` gates processScan: while it is set, inv_cmd's
        // router answers only CONFIRM/CANCEL and silently DROPS every spool and
        // location scan — no toast, no Activity Log line, no request.
        // It used to be cleared ONLY by closeModal(), i.e. only by the dialogs'
        // own buttons. Escape and backdrop clicks bypass that (#confirmModal
        // sets neither data-bs-keyboard="false" nor data-bs-backdrop="static",
        // and the inv_loc_mgr Escape ladder calls inst.hide() directly), so
        // cancelling any confirm that way left the flag latched and the scanner
        // looked DEAD until a page reload.
        // Releasing here covers every dismissal path at once.
        // (SCAN_GATING_MODALS + the phase tracker live with the modal helpers.)
        const hiddenId = ev && ev.target && ev.target.id;
        if (SCAN_GATING_MODALS.includes(hiddenId)) {
            // ⚠️ Generation counter, NOT just a `.show` check. A confirm whose
            // callback raises a SECOND confirm (eject -> "true unassign", or the
            // active-print re-prompt) re-shows the same element, and Bootstrap
            // re-adds `.show` ~155ms after show() while this `hidden` event
            // fires ~310ms after hide(). A plain `.show` test therefore sees
            // "nothing open" and tore down the dialog that had just re-armed —
            // its YES button became silently dead. Compare the generation we
            // captured when this modal was shown against the current one:
            // if something re-armed since, that newer dialog owns the state.
            const gen = _confirmGeneration;
            setTimeout(() => {
                if (_confirmGeneration !== gen) return;   // re-armed — leave it alone
                // "Still open" also covers a prompt that is fading in or queued
                // behind this very hide (_showGatingModal re-arms BEFORE hidden,
                // so the generation above can't see it). `.show` alone lags:
                // Bootstrap adds it only after the backdrop fade.
                if (SCAN_GATING_MODALS.some(_gatingModalPending)) return;
                // Release the scan gate. Only activeModal — deliberately NOT
                // pendingConfirm/pendingSafety: clearing those is what killed
                // the chained re-prompt, and confirmAction/confirmSafety
                // already null them on the button path. The stale-callback
                // hazard is handled by the generation bump in
                // requestConfirmation/promptSafety instead.
                state.activeModal = null;
            }, 400);
        }
    });
});

// [Code Guardian] Wake Lock Persistence
document.addEventListener('visibilitychange', async () => {
    if (document.visibilityState === 'visible') {
        await acquireLock();
    }
});