/* MODULE: PRINT QUEUE */
console.log("🚀 Loaded Module: QUEUE");

// Expose globally. FCC keeps the queue (Group 70's review; the persistence layer at
// the end of this file): the page starts empty and takes FCC's queue at its first poll.
window.labelQueue = [];
let labelQueue = window.labelQueue;
// FCC's queue has been read once: until then the 🛒 Queue count keeps its "(–)"
// placeholder, never a "(0)" that wasn't read (Group 57.3's rule).
let _queueRead = false;

// Modal Instances & Data
let clearConfirmModal = null;
let multiSpoolModal = null;
let multiSpoolData = []; // Store search results here

// The title bar's 🛒 Queue count, written only when it changes: the bar fits
// itself again whenever a button's text changes (titlebar_fit.js). Its word
// and brackets are spans of their own, which the bar drops to show "🛒 0"
// (Group 57.3; Settings -> Title bar buttons); its tooltip and accessible
// name always say the words. It shows FCC's queue from its first read, which
// the page asks for as it loads (Group 70's review: it showed this browser's own
// saved copy, which could hold labels another browser had sent; Group 57 review,
// round 3, had it paint from the load because it kept "(0)" until the server's
// queue differed from this browser's).
const _paintQueueCount = () => {
    const btn = document.getElementById('btn-queue-count');
    if (!btn || !_queueRead) return;
    const n = String(labelQueue.length);
    if (btn.dataset.countShown === n) return;
    btn.dataset.countShown = n;
    btn.innerHTML = '🛒<span class="fcc-tb-word"> Queue</span> <span class="fcc-count-num"><span class="fcc-tb-paren">('
        + `</span>${n}<span class="fcc-tb-paren">)</span></span>`;
    btn.title = `Queue (${n}). Opens the label print queue.`;
    btn.setAttribute('aria-label', btn.title);
};
_paintQueueCount();
document.addEventListener('DOMContentLoaded', _paintQueueCount);

// Every change to the queue, this page's or one read from FCC: the count, the open
// window's list (Group 70's review, r2-6: a label queued while the window was open,
// by a card's QR say, wasn't listed there, and Send wrote it all the same), and the
// event the audit panel redraws on.
const _queueWindowOpen = () => {
    const el = document.getElementById('queueModal');
    return !!(el && el.classList.contains('show'));
};
window.updateQueueUI = () => {
    _paintQueueCount();
    if (_queueWindowOpen()) {
        _renderQueueList();
        _fetchQueueLive();
    }
    document.dispatchEvent(new CustomEvent('inventory:queue-updated', { detail: { queue: labelQueue } }));
};

// How a toast names a queued label (Group 70.4 a): a spool "#57", a filament
// "filament #12", a place its id.
const _queueLabelName = (item) => {
    const type = (item && item.type) || 'spool';
    if (type === 'filament') return `filament #${item.id}`;
    if (type === 'location') return String(item.id);
    return `#${item.id}`;
};

// addToQueue(item, {say}) answers true when it queued the label, false when it was
// queued already. Without `say` it toasts nothing, so a door that queues many labels
// keeps its one summary; with `say: true` it says which (Group 70.4 a): every door
// that queues one label passes it, where each toasted "added" whatever happened.
// One label is one queue entry whatever form its id came in (57 or "57"): the same
// key the queue window and the send use (_queueKey). Its work is _addLabel, which also
// answers the add's request (`sent`, null for a label queued already), for
// queueLabelThen; `failWords` replaces the words a lost add says (null: none).
const _addLabel = (item, say, failWords) => {
    if (!item.type) item.type = 'spool';
    if (labelQueue.some(s => _queueKey(s) === _queueKey(item))) {
        if (say) {
            const name = _queueLabelName(item);
            showToast(`${name.charAt(0).toUpperCase()}${name.slice(1)}'s label is already in the print queue.`, 'info', 4000);
        }
        return { added: false, sent: null };
    }

    // Auto-patch Spoolman flag for Backlog
    if (item.type === 'spool' || item.type === 'filament') {
        fetch('/api/print_queue/set_flag', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: item.id, type: item.type })
        })
        .then(r => r.json())
        .then(data => {
            // Surface Spoolman rejection so users aren't blind to silent
            // failures — backend now populates data.msg with the error body.
            // One FCC couldn't read back may have landed (the check of Group 69's review
            // fixes, L1): its words say what to check, as a warning.
            if (!data.success) {
                showToast(data.msg || data.error || "Failed to flag for label print", data.unsure ? "warning" : "error", 7000);
            }
        })
        .catch(e => {
            console.error("Could not set print flag:", e);
            showToast("Could not set print flag (connection error)", "error", 7000);
        });
    }

    labelQueue.push(item);
    window.updateQueueUI();
    const sent = _queueOp('/api/state/queue/add', { items: [_queueItem(item)] },
        failWords === undefined
            ? `FCC didn't answer, so ${_queueLabelName(item)}'s label may not be in the print queue. Check the 🛒 Queue.`
            : failWords);
    if (say) showToast(`Added ${_queueLabelName(item)}'s label to the print queue.`, 'success', 4000);
    return { added: true, sent };
};
window.addToQueue = (item, opts) => _addLabel(item, !!(opts && opts.say)).added;

// Group 70b.6 (Derek, 2026-12-16: "sometimes I've got a lot and I want to do a queue,
// and sometimes I just want a quick one and just do a single and not have to mess with
// the queue"). Every 🖨️ that stands for one label calls labelPrintPress: a spool or
// filament card's, the spool and filament windows' ➕ Queue Label, the location window's
// 🖨️ Print Location Label (which goes to the queue whatever the setting: Group 70c), and
// the QR under a location list's 🖨️ LABEL. With Settings →
// 🖥️ This Browser's Label print buttons on "Print the label at once"
// (inv_label_print.js's labelPrintsAtOnce) it prints the label straight away
// (labelPrintNow); otherwise, and wherever inv_label_print.js isn't loaded, it is
// addToQueue(item, {say: true}), as each did before. A button whose words say it adds
// to the print queue (the audit strip's, the wizard's after a create, the reprint
// question's, the Prusament window's Queue label) keeps queueing.
//
// Pressed again for a label the queue holds, it adds a copy (Derek, 2026-12-17:
// "pressing multiple times could queue up multiple ... (As in changes the count)"), where
// it said "already in the print queue": FCC adds one to what it holds, at most
// QUEUE_MAX_COPIES (/api/state/queue/copies with `add`, so two browsers' presses both
// count), and the toast says the count FCC holds. The second press of a double press
// counts once (PRESS_AGAIN_MS, Group 58's 700 ms), and so does a scanner's second read of a
// card's QR (`{scan: true}`: SCAN_AGAIN_MS, processScan's 1.5 s double-read window), each
// counted from the last press of that label that acted (a test sets
// window.fccLabelPressAgainMs / fccLabelScanAgainMs). With Print the label at once, each
// press prints, as before.
const PRESS_AGAIN_MS = 700;
const SCAN_AGAIN_MS = 1500;
const _pressActedAt = new Map();
const _pressAgainMs = (scan) => {
    const set = scan ? window.fccLabelScanAgainMs : window.fccLabelPressAgainMs;
    return typeof set === 'number' ? set : (scan ? SCAN_AGAIN_MS : PRESS_AGAIN_MS);
};
const _saidFromQr = (words) => { if (window.logClientEvent) window.logClientEvent(words, 'INFO'); };
window.labelPrintPress = (item, opts) => {
    if (!item || item.id == null) return;
    if (!item.type) item.type = 'spool';
    const scan = !!(opts && opts.scan);
    const key = _queueKey(item);
    const now = _queueClock();
    // A location's two buttons are two presses (Group 70c): each its own double press.
    const pressKey = item.type === 'location' ? `${key}#${item.mode === 'set' ? 'set' : 'label'}` : key;
    const last = _pressActedAt.get(pressKey);
    if (last != null && now - last < _pressAgainMs(scan)) return;     // a double press, or a double read
    _pressActedAt.set(pressKey, now);
    if (item.type === 'location') {
        _pressLocation(item, scan);
        return;
    }
    if (typeof window.labelPrintsAtOnce === 'function' && window.labelPrintsAtOnce()
            && typeof window.labelPrintNow === 'function') {
        window.labelPrintNow(item);
        return;
    }
    const held = labelQueue.find(s => _queueKey(s) === key);
    if (!held) {
        if (window.addToQueue(item, { say: true }) && scan) {
            _saidFromQr(`🏷️ ${_queueLabelName(item)}'s label was queued from its card's QR.`);
        }
        return;
    }
    _addQueueCopy(item, held, scan);
};

// Group 70c (Derek, 2026-12-19): a location's two 🖨️, the location window's 🖨️ Print
// Location Label (mode 'label': its own label, everything inside it at ×0) and 🖨️ Print its
// label set (mode 'set': each label at its kind's count, or the location's own choice),
// queue one entry, its set. FCC counts a press of a location queued already
// (label_sets.press): Print Location Label adds one to its own label, Print its label set
// raises each of its labels at ×0 to its count. Neither prints at once, whatever This
// Browser's Label print buttons says (Derek at the picture walk: a place's labels are often
// many, and wait in the queue to be checked before they print); with that setting on, the
// toast says so.
const _labelsWord = (n) => (n === 1 ? '1 label' : `${n} labels`);
const _pressLocation = (item, scan) => {
    const mode = item.mode === 'set' ? 'set' : 'label';
    const key = _queueKey(item);
    const name = String(item.id);
    const display = item.display == null ? '' : String(item.display);
    const held = labelQueue.some((s) => _queueKey(s) === key);
    if (!held) {
        labelQueue.push({ id: item.id, type: 'location', display, mode });
        window.updateQueueUI();
    }
    const what = mode === 'set' ? `${name}'s label set` : `${name}'s label`;
    _queueOp('/api/state/queue/add', { items: [{ id: item.id, type: 'location', display, mode }] },
        `FCC didn't answer, so ${what} may not be in the print queue. Check the 🛒 Queue.`, { refusals: true })
        .then((data) => {
            if (!data) return;
            if (data.success === false) {
                showToast(data.msg || `${what} wasn't added to the print queue.`, 'warning', 7000);
                return;
            }
            const got = (Array.isArray(data.pressed) ? data.pressed : []).find((p) => p && p.key === key) || null;
            const said = _pressWords(name, mode, got, data);
            const atOnce = typeof window.labelPrintsAtOnce === 'function' && window.labelPrintsAtOnce();
            const text = atOnce && said.tone !== 'warning'
                ? `${said.text} A place's labels always wait in the print queue, so you can check them first.`
                : said.text;
            showToast(text, said.tone, said.ms);
            if (scan) _saidFromQr(`🏷️ ${text}`);
        });
};

// What a location's press did, from FCC's answer (`pressed`: {what, prints, added}); an
// older FCC's answer has none, and says added or there already, as before.
const _pressWords = (name, mode, got, data) => {
    const ok = (text) => ({ text, tone: 'success', ms: 4000 });
    const prints = got && Number.isInteger(got.prints) ? got.prints : null;
    const now = prints == null ? '' : `: it prints ${_labelsWord(prints)} now`;
    if (!got) {
        return (Array.isArray(data.added) && data.added.includes(`location:${name}`))
            ? ok(`Added ${name}'s label to the print queue.`)
            : { text: `${name}'s label is already in the print queue.`, tone: 'info', ms: 4000 };
    }
    if (got.what === 'added') {
        return ok(mode === 'set' ? `Added ${name}'s label set to the print queue${now}.`
            : `Added ${name}'s label to the print queue.`);
    }
    if (got.what === 'more') {
        const n = window.queueSetCount(`location:${name}`, `location:${name}`);
        // From ×0 it had no copy to add another to (the review of the 70 series).
        if (n === 1) return ok(`Added ${name}'s own label to its label set in the print queue: it prints 1 now.`);
        return ok(`Added another copy of ${name}'s label${Number.isInteger(n) ? `: it prints ${n} now` : ''}.`);
    }
    if (got.what === 'at_most') {
        return { text: `${name}'s label prints ${QUEUE_MAX_COPIES} copies already, the most one label takes.`,
                 tone: 'warning', ms: 7000 };
    }
    if (got.what === 'filled') {
        return ok(`Added ${_labelsWord(got.added || 0)} of ${name}'s set to the print queue${now}.`);
    }
    return { text: `Every label of ${name}'s set is in the print queue at its count already${now}.`, tone: 'info', ms: 4000 };
};

// One more copy of a label the queue holds: drawn at once, then FCC's answer says the
// count. A label FCC no longer holds (printed, or taken off, since this page last read
// the queue) is queued again by this press.
const _addQueueCopy = (item, held, scan) => {
    const key = _queueKey(held);
    const name = _queueLabelName(item);
    const most = () => showToast(`${name.charAt(0).toUpperCase()}${name.slice(1)}'s label prints `
        + `${QUEUE_MAX_COPIES} copies already, the most one label takes.`, 'warning', 7000);
    if (_queueCopies(held) >= QUEUE_MAX_COPIES) { most(); return; }
    held.copies = _queueCopies(held) + 1;
    window.updateQueueUI();
    _queueOp('/api/state/queue/copies', { key, add: 1 },
        `FCC didn't answer, so ${name}'s label may not have another copy. Check the 🛒 Queue.`)
        .then((data) => {
            if (!data) return;
            if (data.success === false) {
                if (data.error === 'not_queued') {
                    if (window.addToQueue(item, { say: true }) && scan) {
                        _saidFromQr(`🏷️ ${name}'s label was queued from its card's QR.`);
                    }
                    return;
                }
                if (data.msg) showToast(data.msg, 'warning', 7000);
                return;
            }
            if (data.at_most) { most(); return; }
            // A print job holding the label prints the copies it was made with; the queue
            // keeps the rest for after it (the review of Group 70b: "it prints 2 copies
            // now", and the job took the whole label off the queue when it printed).
            const printing = Number(data.printing) || 0;
            const rest = data.copies - printing;
            // A job FCC is unsure of prints nothing by itself: it waits for the person's answer
            // (the review of Group 70b.7).
            const words = data.printing_state === 'unsure'
                ? `the print queue holds ${data.copies} copies now. Its print job may have printed: answer it under Print jobs in the 🛒 Queue.`
                : (printing > 0 && rest > 0)
                    ? `its print job prints ${printing === 1 ? '1 copy' : `${printing} copies`} now, and ${rest === 1 ? '1 more waits' : `${rest} more wait`} in the print queue for after it.`
                    : `it prints ${data.copies} copies now.`;
            const ask = data.printing_state === 'unsure';
            showToast(`Added another copy of ${name}'s label: ${words}`, ask ? 'info' : 'success',
                ask || printing > 0 ? 7000 : 4000);
            if (scan) _saidFromQr(`🏷️ Another copy of ${name}'s label was queued from its card's QR: ${words}`);
        });
};

// Queues a label as addToQueue does (the 🏷️ Label Backlog flag too), saying nothing,
// and answers once FCC has: {added, held, answered}. `held` is true when FCC's queue
// holds it (a label this page holds already counts: the page's queue is FCC's own
// answer), false when FCC didn't answer (`answered` false) or its answer doesn't list
// it. labelPrintNow says what happened, in one set of words.
window.queueLabelThen = (item) => {
    const { added, sent } = _addLabel(item, false, null);
    // A label this page holds is asked of FCC too: the page's copy of the queue can be a
    // poll behind (the review of Group 70b: a label printed since the last read was taken
    // as held, and the print was refused as not in the queue), and FCC's add answers its
    // own queue, adding the label only when it doesn't hold it.
    const ask = sent || _queueOp('/api/state/queue/add', { items: [_queueItem(item)] }, null);
    return ask.then((data) => ({
        added,
        answered: !!data,
        held: !!(data && Array.isArray(data.queue) && data.queue.some(q => _queueKey(q) === _queueKey(item))),
    }));
};

// Group 70.4 (f): several labels at once, for the doors that queue many (the
// Backlog's Queue Selected, the filament window's Queue All, Find Multi-Spool's add,
// the wizard's Queue all). Each label new to the queue joins it at once, and the
// spools and filaments among them are flagged for the 🏷️ Label Backlog in ONE
// request (/api/print_queue/set_flags), where each was a set_flag of its own (a read
// and a write each, and the Backlog's rows are flagged already: the server writes
// nothing for those). Answers {added, already}, toasting nothing on success, so each
// door says its one summary (window.queueSummaryToast); what couldn't be flagged is
// one 7 s warning in the server's words (the labels stay queued: only the Backlog
// misses them), and no answer says FCC can't tell.
window.addManyToQueue = (items) => {
    let added = 0, already = 0;
    const flag = [];
    const fresh = [];
    (Array.isArray(items) ? items : []).forEach((given) => {
        if (!given || given.id == null) return;
        const item = Object.assign({}, given, { type: given.type || 'spool' });
        if (labelQueue.some(s => _queueKey(s) === _queueKey(item))) { already++; return; }
        labelQueue.push(item);
        fresh.push(_queueItem(item));
        added++;
        if (item.type === 'spool' || item.type === 'filament') flag.push({ id: item.id, type: item.type });
    });
    if (added) {
        window.updateQueueUI();
        _queueOp('/api/state/queue/add', { items: fresh },
            `FCC didn't answer, so the ${added} label${added === 1 ? '' : 's'} just queued may not be in the print queue. Check the 🛒 Queue.`);
    }
    _flagLabels(flag);
    return { added, already };
};

// The spools and filaments among labels just queued are flagged for the 🏷️ Label Backlog in
// one request (Group 70.4 (f)); a failure is said, and their labels stay queued.
const _flagLabels = (flag) => {
    if (!flag.length) return;
    const unsure = "FCC didn't answer, so it can't tell whether those labels were flagged for the "
        + "🏷️ Label Backlog. Their labels are in the print queue all the same.";
    const opts = { method: 'POST', headers: { 'Content-Type': 'application/json' },
                   body: JSON.stringify({ items: flag }) };
    let sent;
    try {
        sent = window.fetchT ? window.fetchT('/api/print_queue/set_flags', opts, 60000)
            : fetch('/api/print_queue/set_flags', opts);
    } catch (e) {
        sent = Promise.reject(e);     // never thrown into the door: its labels are queued
    }
    sent.then(r => r.json())
        .then((data) => {
            if (data && data.success) return;
            showToast(`⚠️ ${(data && data.msg) || unsure}`, 'warning', 7000);
        })
        .catch((e) => {
            console.error('Could not flag the labels:', e);
            showToast(`⚠️ ${unsure}`, 'warning', 7000);
        });
};

// One summary for a door that queued several labels (Group 70.4 a / f): `noun` names
// one ("spool label", "label"). Nothing at all to queue says nothing.
window.queueSummaryToast = (added, already, noun) => {
    const many = (n) => `${n} ${noun}${n === 1 ? '' : 's'}`;
    if (added) {
        showToast(`Added ${many(added)} to the print queue.`
            + (already ? ` ${already} ${already === 1 ? 'was' : 'were'} in it already.` : ''), 'success', 4000);
    } else if (already === 1) {
        showToast(`That ${noun} is already in the print queue.`, 'info', 4000);
    } else if (already) {
        showToast(`All ${many(already)} are already in the print queue.`, 'info', 4000);
    }
};

/* --- ONE ROW RENDERER (Group 48.1) ---
 *
 * Derek, 2026-10-08: every queued label should read like the backlog's ("Just
 * listing a spool id doesn't tell me what color it is"). Each spool or filament
 * row is a colour swatch + "Brand - Material - Color" + its #id, from live data
 * read when the queue window opens: ONE /api/spools/refresh for the queued
 * spools and one /api/filament_details per queued filament, never on a
 * heartbeat. The stored `display` (whatever the adding button sent: "Spool
 * #57", "#57 Brand MAT (Color)", a filament name…) is drawn first and stays
 * the fallback when a read fails, with a leading "#id" stripped (the row shows
 * the id itself). A location row is "📍 LOC-ID — Name". Printed labels are
 * unaffected: they print by id. Every piece of text is escaped (colour names
 * are free text).
 */
const _queueLive = new Map();   // 'spool:57' / 'filament:12' -> {brand, material, color, hex, direction} | {failed}
const _queueKey = (item) => `${item.type || 'spool'}:${item.id}`;
const _queueEsc = (s) => (window.escHtml ? window.escHtml(s) : String(s == null ? '' : s)
    .replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
const _unquote = (v) => String(v == null ? '' : v).trim().replace(/^"(.*)"$/, '$1');
const _storedQueueText = (item) => String(item.display || '').replace(/^\s*#\d+\s*(?:[-–:]\s*)?/, '').trim();
// Group 70b.6 (Derek, 2026-12-16: "I printed 1, 2, or 3 of the same label at any one
// time to use in different locations"): how many of a queued label print, as FCC keeps
// it (print_queue_store.copies_of): 1 unless its `copies` says more, at most QUEUE_MAX_COPIES.
const QUEUE_MAX_COPIES = 10;
const _queueCopies = (item) => {
    const n = Number(item && item.copies);
    return Number.isInteger(n) && n > 1 ? Math.min(n, QUEUE_MAX_COPIES) : 1;
};
window.queueCopiesOf = (key) => {
    const item = labelQueue.find(i => _queueKey(i) === String(key));
    return item ? _queueCopies(item) : 1;
};

// Group 70c (Derek, 2026-12-19, rounds 1 to 4 of the queue's pictures): every row's buttons
// are on a line of their own under its words, so the words take the box's whole width; − ×N
// + keeps the number between its buttons, and ❌ is at the far right (a row with no ❌, a
// label inside a set, keeps its room, so the counts line up). A location reads as its ID
// with its name under it on a desktop (T), "ID — name", wrapped, on a phone or a narrow
// window (W): both are drawn, and the window's width shows one.
const _locName = (id, name) => {
    let n = name;
    if (n == null) {
        const row = (typeof state !== 'undefined' && Array.isArray(state.allLocations) ? state.allLocations : [])
            .find(l => String(l.LocationID || '').toUpperCase() === String(id).toUpperCase());
        n = row && row.Name ? row.Name : '';
    }
    n = String(n == null ? '' : n);
    return n.toUpperCase() === String(id).toUpperCase() ? '' : n;
};
const _keepWhole = (html) => (typeof window.fccKeepWhole === 'function' ? window.fccKeepWhole(html) : html);
const _namesHtml = (id, name) => {
    const idHtml = _keepWhole(_queueEsc(id));
    const nameHtml = name ? _queueEsc(name) : '';
    return `<span class="fcc-q-t"><span class="fcc-q-id">${idHtml}</span>${nameHtml ? `<span class="fcc-q-sub">${nameHtml}</span>` : ''}</span>`
        + `<span class="fcc-q-w">${idHtml}${nameHtml ? ` — ${nameHtml}` : ''}</span>`;
};
const _markHtml = (mark) => (mark
    ? `<span class="fcc-queue-mark" data-tone="${_queueEsc(mark.tone || '')}">${_queueEsc(mark.text)}</span>` : '');
const _removeHtml = (index, done, what) => `<button type="button" class="btn btn-sm btn-outline-danger flex-shrink-0 ms-2"
            data-queue-remove="1" onclick="askRemoveFromQueue(${index}, this)" title="${_queueEsc(`Take ${what} off the print queue`)}"
            aria-label="${_queueEsc(`Take ${what} off the print queue`)}"${done ? ' tabindex="-1" disabled' : ''}>❌</button>`;
// A set's label's − ×N + (from 0: a label of a set can be left out).
const _setQtyHtml = (n, what) => {
    const known = Number.isInteger(n);
    return `<span class="fcc-queue-copies d-inline-flex align-items-center flex-shrink-0" role="group"
                aria-label="${_queueEsc(`How many of ${what} print`)}">
                <button type="button" class="btn btn-sm btn-outline-light fcc-queue-copy" data-set-step="-1"
                    onclick="queueSetStep(this, -1)" title="One fewer"
                    aria-label="${_queueEsc(`One fewer of ${what}`)}"${!known ? ' disabled' : (n <= 0 ? ' aria-disabled="true"' : '')}>−</button>
                <span class="fcc-queue-copy-n" title="${_queueEsc(known ? `${n === 1 ? '1 copy' : `${n} copies`} of ${what} print` : 'Not read yet')}">×${known ? n : '–'}</span>
                <button type="button" class="btn btn-sm btn-outline-light fcc-queue-copy" data-set-step="1"
                    onclick="queueSetStep(this, 1)" title="One more"
                    aria-label="${_queueEsc(`One more of ${what}`)}"${!known ? ' disabled' : (n >= QUEUE_MAX_COPIES ? ' aria-disabled="true"' : '')}>+</button>
            </span>`;
};
const _memberWhat = (m) => (m.kind === 'slot' ? `${m.id} slot ${m.slot}'s label` : `${m.id}'s label`);
// A set (Group 70c): one row, folded, its summary line under its name opening it (Derek's
// option (b) of round 4); open, its labels nested under it, each level's └ under its
// parent's 📍, then what it sits in ("an entry shows what its location sits in", his
// answer 12), each with its − ×N +.
const _setOpen = new Set();
const _setRowsHtml = (item, index, view, done) => {
    const key = _queueKey(item);
    const id = String(item.id);
    const members = Array.isArray(view.members) ? view.members : [];
    const own = members.find((m) => m && m.rel === 'self' && m.kind === 'location') || null;
    const many = !view.gone && members.length > 1;
    const open = many && _setOpen.has(key);
    const job = done ? null : _queueJobFor(key);
    const mark = done ? { text: '✓ printed', tone: 'done' } : (job && job.mark) || null;
    const summary = String(view.summary || '');
    const toggle = many
        ? `<button type="button" class="btn btn-sm fcc-q-sum" data-set-toggle aria-expanded="${open ? 'true' : 'false'}"
                onclick="queueSetToggle(this, event)" title="${_queueEsc(`${open ? 'Fold' : 'Open'} ${id}'s label set`)}">${open ? '▾' : '▸'} ${_queueEsc(summary)}</button>`
        : `<span class="fcc-q-sum fcc-q-sum-text">${_queueEsc(summary)}</span>`;
    const unread = _setsUnread ? `<span class="fcc-q-unread" role="status">⚠️ ${_queueEsc(_setsUnread)}</span>` : '';
    // Its own label counted in another entry too says so, as each of its other labels does
    // (Derek's answer 12; the review of the 70 series: only this row didn't).
    const ownAlso = own && Array.isArray(own.also) ? own.also.filter((a) => a && Number(a.count) > 0) : [];
    const ownAlsoHtml = ownAlso.length
        ? `<span class="fcc-q-also">${_keepWhole(_queueEsc(`its own label: ${ownAlso.map((a) => `also ×${a.count} in ${a.id}'s entry`).join('; ')}`))}</span>` : '';
    const hide = done ? ' style="visibility:hidden" aria-hidden="true"' : '';
    // Folded, a set's row has no − ×N + (Derek's (b) at the picture walk: a ×0 there, its own
    // label's, read as the whole set's count, and its + as one more of the whole set): its
    // ✏️ Change counts opens it, as its blue line does (his (c)). Open, its own label's
    // − ×N + comes back, captioned. A set holding its own label alone keeps it, as a place's
    // label did. Folded, its row is dimmed only when the set prints nothing.
    const showOwn = !many || open;
    const off = (view.prints === 0 || (showOwn && !!own && own.count === 0)) ? ' fcc-queue-off' : '';
    const qty = !own ? '' : (showOwn
        ? `${many ? '<span class="fcc-q-own">Its own label</span>' : ''}${_setQtyHtml(own.count, `${id}'s own label`)}`
        : `<button type="button" class="btn btn-sm btn-outline-info fcc-q-change" data-set-change
                onclick="queueSetToggle(this, event)"
                title="${_queueEsc(`See each of ${id}'s labels and change how many of each print`)}">✏️ Change counts</button>`);
    let html = `
        <li class="list-group-item bg-dark text-white border-secondary fcc-queue-row fcc-queue-set${off}"
            data-queue-key="${_queueEsc(key)}" data-set-member="${_queueEsc(own ? own.key : '')}"${done ? ' data-queue-done="1"' : ''}>
            <div class="fcc-q-words"><span class="fcc-q-pin" aria-hidden="true">📍</span><span class="fcc-queue-text">${_namesHtml(id, _locName(id, own ? own.name : null))}</span></div>
            ${toggle}${ownAlsoHtml}${unread}${_markHtml(mark)}
            <div class="fcc-q-btnrow fcc-queue-hold"${hide}>${qty}${_removeHtml(index, done, `${id}'s label set`)}</div>
        </li>`;
    if (!open) return html;
    const base = own ? own.depth : 0;
    members.filter((m) => m && m !== own && m.rel !== 'up')
        .forEach((m) => { html += _memberHtml(key, m, Math.max(1, m.depth - base), '└'); });
    const ups = members.filter((m) => m && m.rel === 'up');
    if (ups.length) {
        html += `<li class="list-group-item bg-dark border-secondary fcc-queue-member fcc-q-caption" data-set-of="${_queueEsc(key)}">`
            + `What ${_keepWhole(_queueEsc(id))} sits in</li>`;
        ups.forEach((m) => { html += _memberHtml(key, m, 1, '↑'); });
    }
    return html;
};
const _setPartKey = (entryKey, member) => {
    const id = String(entryKey).replace(/^location:/, '');
    return `part:${id.replace(/%/g, '%25').replace(/\|/g, '%7C')}|${member}`;
};
const _memberHtml = (key, m, level, guide) => {
    const slot = m.kind === 'slot';
    const words = slot
        ? `<span class="fcc-q-t"><span class="fcc-q-id">${_keepWhole(_queueEsc(`${m.id} slot ${m.slot}`))}</span></span>`
          + `<span class="fcc-q-w">${_keepWhole(_queueEsc(`${m.id} slot ${m.slot}`))}</span>`
        : _namesHtml(String(m.id), _locName(m.id, m.name));
    const also = (Array.isArray(m.also) ? m.also : []).filter((a) => a && Number(a.count) > 0);
    const alsoHtml = also.length
        ? `<span class="fcc-q-also">${_keepWhole(_queueEsc(also.map((a) => `also ×${a.count} in ${a.id}'s entry`).join('; ')))}</span>` : '';
    const job = _queueJobFor(_setPartKey(key, m.key));
    return `
        <li class="list-group-item bg-dark text-white border-secondary fcc-queue-member${m.count === 0 ? ' fcc-queue-off' : ''}"
            data-set-of="${_queueEsc(key)}" data-set-member="${_queueEsc(m.key)}" style="--fcc-q-level:${level}">
            <div class="fcc-q-words"><span class="fcc-q-guide" aria-hidden="true">${guide}</span><span class="fcc-q-pin" aria-hidden="true">${slot ? '🔲' : '📍'}</span><span class="fcc-queue-text">${words}</span></div>
            ${alsoHtml}${_markHtml(job && job.mark)}
            <div class="fcc-q-btnrow">${_setQtyHtml(m.count, _memberWhat(m))}<span class="fcc-q-rm-gap" aria-hidden="true"></span></div>
        </li>`;
};

// `done` (Group 70b.7): the label left the queue because its last copy printed, while the
// print job printing it is still open. Its row stays where it was, dimmed and marked
// ✓ printed, its buttons kept in their place but hidden (so the row keeps its height and
// nothing below it moves under the pointer), until that job ends or the window opens again.
const _queueRowHtml = (item, index, done) => {
    const type = item.type || 'spool';
    if (type === 'location') {
        const view = (window.labelSets || {})[String(item.id)];
        if (view && typeof view === 'object') return _setRowsHtml(item, index, view, done);
    }
    let swatch = '';
    let words;
    if (type === 'location') {
        words = _namesHtml(String(item.id), _locName(item.id, null));
    } else {
        let text;
        const live = _queueLive.get(_queueKey(item));
        if (live && !live.failed) {
            text = [live.brand, live.material, live.color].filter(Boolean).join(' - ') || _storedQueueText(item);
            // The shared swatch helper (multi-colour filaments drawn as on the cards).
            if (window.makeSwatchHtml) {
                swatch = `<span class="fcc-queue-swatch d-inline-flex flex-shrink-0 me-2" aria-hidden="true">${window.makeSwatchHtml(
                    live.hex || '333', live.direction || 'longitudinal',
                    { size: 22, borderColor: 'rgba(255,255,255,0.35)', borderWidth: 2, marginRight: 0 })}</span>`;
            }
        } else {
            text = _storedQueueText(item);
        }
        words = _queueEsc(text);
    }
    const icon = type === 'filament' ? '🧬' : (type === 'location' ? '📍' : '🧵');
    const idTag = type === 'location' ? '' : `<span class="text-info fw-bold me-2">#${_queueEsc(item.id)}</span>`;
    const name = _queueLabelName(item);
    // A location queued with a mode is a set whose view FCC hasn't given yet (or can't, while
    // it can't read the locations file): its counts wait for it.
    // A set that printed (kept as ✓ printed until its job ends) has no view any more: it
    // waits for nothing.
    const pending = !done && type === 'location' && (item.mode === 'label' || item.mode === 'set');
    const n = _queueCopies(item);
    // Group 70b.6: − and + set how many of this label print (FCC's printing and 📄 Send alike).
    const copies = pending ? _setQtyHtml(null, `${name}'s label`) : `<span class="fcc-queue-copies d-inline-flex align-items-center flex-shrink-0" role="group"
                aria-label="${_queueEsc(`Copies of ${name}'s label`)}">
                <button type="button" class="btn btn-sm btn-outline-light fcc-queue-copy" data-queue-copies="-1"
                    onclick="queueCopiesStep(this, -1)" title="One copy fewer"
                    aria-label="${_queueEsc(`One copy fewer of ${name}'s label`)}"${n <= 1 ? ' aria-disabled="true"' : ''}>−</button>
                <span class="fcc-queue-copy-n" title="${_queueEsc(`${n === 1 ? '1 copy' : `${n} copies`} of this label`)}">×${n}</span>
                <button type="button" class="btn btn-sm btn-outline-light fcc-queue-copy" data-queue-copies="1"
                    onclick="queueCopiesStep(this, 1)" title="One more copy"
                    aria-label="${_queueEsc(`One more copy of ${name}'s label`)}"${n >= QUEUE_MAX_COPIES ? ' aria-disabled="true"' : ''}>+</button>
            </span>`;
    const waitHtml = pending
        ? `<span class="fcc-q-sum fcc-q-sum-text">${_queueEsc(_setsUnread || 'Reading what its label set prints…')}</span>` : '';
    // Group 70b.7: a label a print job holds says so (inv_label_print.js's labelJobFor:
    // "🖨️ printing: 1 of 3", "⏳ waiting for “P”", "❓ may have printed: answer below").
    const job = typeof window.labelJobFor === 'function' ? window.labelJobFor(_queueKey(item)) : null;
    let mark = null;
    if (done) mark = { text: '✓ printed', tone: 'done' };
    else if (job && job.mark) mark = job.mark;
    // The mark goes on a line of its own under the label's name, so it never takes the
    // name's room nor pushes ❌ off a narrow window (the review of Group 70b.7).
    const hide = done ? ' style="visibility:hidden" aria-hidden="true"' : '';
    return `
        <li class="list-group-item bg-dark text-white border-secondary fcc-queue-row"
            data-queue-key="${_queueEsc(_queueKey(item))}"${done ? ' data-queue-done="1"' : ''}>
            <div class="fcc-q-words">${swatch}<span class="${type === 'location' ? 'fcc-q-pin' : 'me-2'}" aria-hidden="true">${icon}</span>${idTag}<span class="fcc-queue-text">${words}</span></div>
            ${waitHtml}${_markHtml(mark)}
            <div class="fcc-q-btnrow fcc-queue-hold"${hide}>${copies}${_removeHtml(index, done, `${name}'s label`)}</div>
        </li>`;
};

// Group 70b.7 (Derek, 2026-12-18: copies sent "individually and clear[ed] individually"):
// a print job printed copy by copy takes each copy off the queue as its printer finishes
// it, so a label whose last copy printed would leave the list mid-print, and every row
// under it would move up under the pointer. Such a row stays where it was, ✓ printed,
// until its job ends or the window opens again (_queueDone). A row this page took off
// itself (❌, 🗑️ Clear Queue, 📄 Send) never stays.
let _queueDrawn = [];               // [{key, item}] the rows drawn last, in order (✓ printed ones too)
const _queueDone = new Map();       // key -> item: rows kept, ✓ printed, while their job is open
const _queueTakenOffHere = new Set();
let _queueListHtml = '';            // what the list drew last: the same list isn't drawn again
let _queueOwnRemoval = null;        // the key whose ❌ this page pressed just now

const _queueJobFor = (key) => (typeof window.labelJobFor === 'function' ? window.labelJobFor(key) : null);

// Draws the list from what is known now (no reads).
const _renderQueueList = () => {
    const list = document.getElementById('queue-list-items');
    const emptyMsg = document.getElementById('queue-empty-msg');
    if (!list) return;
    const liveKeys = new Set(labelQueue.map(_queueKey));
    liveKeys.forEach((k) => _queueTakenOffHere.delete(k));
    // A set that left the queue is folded again: queued once more, it starts folded (Group 70c).
    Array.from(_setOpen).forEach((k) => { if (!liveKeys.has(k)) _setOpen.delete(k); });
    // A row drawn last whose label left the queue while the job printing it copy by copy
    // (`follows`) is open, and had printed a copy of it or had one under way: its last copy
    // printed. (A job that prints the whole label at once, an older FCC's, ends as its
    // labels leave; a label none of whose copies printed was taken off, by a Stop or
    // elsewhere, and goes as before.) A copy under way is one its printer has (FCC's
    // `finishing`): the label its helper was handed next is another label's by then, so the
    // queue's read, landing before the jobs' read, lost the row (the review of Group 70b.7).
    _queueDrawn.forEach(({ key, item }) => {
        if (liveKeys.has(key) || _queueDone.has(key) || _queueTakenOffHere.has(key)) return;
        const job = _queueJobFor(key);
        if (job && job.follows && (job.state === 'taken' || job.state === 'unsure')
                && (job.printed > 0 || job.finishing > 0 || job.flight)) {
            _queueDone.set(key, item);
        }
    });
    // It goes once its job has ended, or once the label is back in the queue.
    Array.from(_queueDone.keys()).forEach((key) => {
        if (liveKeys.has(key) || _queueTakenOffHere.has(key) || !_queueJobFor(key)) _queueDone.delete(key);
    });
    const prevAt = new Map(_queueDrawn.map((r, i) => [r.key, i]));
    const rows = labelQueue.map((item, index) => ({ key: _queueKey(item), item, index, done: false }));
    Array.from(_queueDone.entries())
        .map(([key, item]) => ({ key, item, index: -1, done: true, at: prevAt.has(key) ? prevAt.get(key) : rows.length }))
        .sort((x, y) => x.at - y.at)
        .forEach((r) => rows.splice(Math.min(r.at, rows.length), 0, r));
    // The keyboard stays on the same row's button through a redraw (a copies step draws
    // the list again), and on a row it was left on (below).
    const a = document.activeElement;
    const aRow = a && list.contains(a) && a.closest ? a.closest('[data-queue-key],[data-set-of]') : null;
    const onRow = !!aRow && a === aRow;
    // A label inside a set (Group 70c) is found again by its set and its label.
    const inSet = !!aRow && aRow.hasAttribute('data-set-of');
    const keep = aRow && (onRow || (a.dataset && (a.dataset.queueCopies || a.dataset.queueRemove || a.dataset.setStep
                                                  || a.hasAttribute('data-set-toggle') || a.hasAttribute('data-set-change'))))
        ? { key: aRow.getAttribute(inSet ? 'data-set-of' : 'data-queue-key'),
            member: inSet ? aRow.getAttribute('data-set-member') : null,
            step: (!onRow && (a.dataset.queueCopies || a.dataset.setStep)) || null,
            stepAttr: a.dataset.setStep ? 'data-set-step' : 'data-queue-copies',
            // ✏️ Change counts gives way to the set's labels: the keyboard goes to its blue line.
            toggle: !onRow && (a.hasAttribute('data-set-toggle') || a.hasAttribute('data-set-change')),
            row: onRow } : null;
    _queueDrawn = rows.map(({ key, item }) => ({ key, item }));
    if (!rows.length) {
        list.innerHTML = "";
        _queueListHtml = '';
        if (emptyMsg) emptyMsg.style.display = 'block';
        return;
    }
    if (emptyMsg) emptyMsg.style.display = 'none';
    const html = rows.map((r) => _queueRowHtml(r.item, r.index, r.done)).join('');
    if (html === _queueListHtml && list.innerHTML) return;
    _queueListHtml = html;
    list.innerHTML = html;
    _fitQueueWords(list);
    if (!keep || !keep.key) return;
    const rowEls = Array.from(list.querySelectorAll(keep.member ? '[data-set-of][data-set-member]' : '[data-queue-key]'));
    const pick = (row) => {
        if (!row || row.hasAttribute('data-queue-done')) return null;
        if (keep.toggle) return row.querySelector('[data-set-toggle]');
        if (!keep.step) return row.querySelector('[data-queue-remove]');
        let btn = row.querySelector(`[${keep.stepAttr}="${keep.step}"]`);
        // A step that reached the end disables its button: the keyboard goes to the other one.
        if (btn && btn.disabled) btn = row.querySelector(`[${keep.stepAttr}="${keep.step === '1' ? '-1' : '1'}"]`);
        return btn && !btn.disabled ? btn : null;
    };
    const rowEl = rowEls.find((r) => (keep.member
        ? r.getAttribute('data-set-of') === keep.key && r.getAttribute('data-set-member') === keep.member
        : r.getAttribute('data-queue-key') === keep.key)) || null;
    let btn = keep.row ? null : pick(rowEl);
    if (!btn && keep.key !== _queueOwnRemoval) {
        // Its row printed its last copy (kept, ✓ printed) or went (another window took it
        // off): the keyboard stays where it was, on that row, else on the list, where an
        // Enter or a Space presses nothing, and Tab goes on from there. Never another
        // row's button (the review of Group 70b.7: handed the next row's ❌ or −, the
        // person's next Enter took off, or lowered, a label nobody chose).
        btn = rowEl || list;
        if (!btn.hasAttribute('tabindex')) btn.setAttribute('tabindex', '-1');
    }
    if (btn) { try { btn.focus({ preventScroll: true }); } catch (e) { /* noop */ } }
};

// An ID kept whole (fccKeepWhole) that is wider than its line on a narrow window breaks at
// its hyphens again, as fccFitQuestion lets a question's do, so nothing runs off its row
// (Group 70c). Measured after each redraw, once the window is shown, and on a resize.
function _fitQueueWords(list) {
    const root = list || document.getElementById('queue-list-items');
    if (!root || typeof root.querySelectorAll !== 'function') return;
    root.querySelectorAll('.fcc-q-words, .fcc-q-also, .fcc-q-caption').forEach((el) => {
        if (!el.classList) return;
        el.classList.remove('fcc-keep-whole-off');
        if (el.querySelector('.fcc-keep-whole') && el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 1) {
            el.classList.add('fcc-keep-whole-off');
        }
    });
}
// Once the window is fully shown, the list is drawn with what the page knows: Bootstrap puts
// `show` on it only after its backdrop has faded in, so an answer that came meanwhile (a
// set's view, read as it opens) was kept but not drawn, and its later reads, unchanged, drew
// nothing (found at Group 70c's picture walk: a set read "Reading what its label set
// prints…" for good).
document.addEventListener('shown.bs.modal', (e) => {
    if (!e || !e.target || e.target.id !== 'queueModal') return;
    _renderQueueList();
    _fitQueueWords();
});
let _queueFitTimer = null;
if (typeof window.addEventListener === 'function') {
    window.addEventListener('resize', () => {
        clearTimeout(_queueFitTimer);
        _queueFitTimer = setTimeout(() => { if (_queueWindowOpen()) _fitQueueWords(); }, 150);
    });
}

// The print jobs changed (inv_label_print.js reads them while this window is up): each
// row's mark follows them, and a ✓ printed row goes once its job has ended.
document.addEventListener('fcc:label-jobs-updated', () => { if (_queueWindowOpen()) _renderQueueList(); });
// Opening the window again draws the queue as it is: no ✓ printed rows from before.
document.addEventListener('show.bs.modal', (e) => {
    if (!e || !e.target || e.target.id !== 'queueModal') return;
    _queueDone.clear();
    _queueDrawn = [];
    _queueListHtml = '';
    _renderQueueList();
});

// Group 70b.6: one copy more or fewer of a queued label (its row's − and +), as FCC
// keeps it. The page shows the new count at once, and FCC's answer is its queue.
//
// Group 70b.7: the step is sent as one more or one fewer (`add`), as a card's 🖨️ pressed
// again is, so FCC moves the count it holds now: a print job printing the label copy by
// copy takes each copy off as it prints, and a count this page drew a moment ago may
// already be one less. An older FCC refuses a step down (400 bad_copies): the count the
// page shows is sent once instead, as before.
// A − or + at the end of its range does nothing, and keeps the keyboard (the review of the
// 70 series: disabled, it handed the keyboard to the row's other button, and the next Enter
// pressed that, undoing the person's last step).
const _atEnd = (btn) => !!(btn && btn.getAttribute && btn.getAttribute('aria-disabled') === 'true');
window.queueCopiesStep = (btn, step) => {
    if (_atEnd(btn)) return;
    const row = btn && btn.closest ? btn.closest('[data-queue-key]') : null;
    const key = row ? row.getAttribute('data-queue-key') : null;
    const item = key == null ? null : labelQueue.find(i => _queueKey(i) === key);
    if (!item) return;
    const add = step < 0 ? -1 : 1;
    const n = Math.max(1, Math.min(QUEUE_MAX_COPIES, _queueCopies(item) + add));
    if (n === _queueCopies(item)) return;
    if (n > 1) item.copies = n; else delete item.copies;
    window.updateQueueUI();
    const name = _queueLabelName(item);
    const lost = `FCC didn't answer, so ${name}'s copies may not have changed. Check the 🛒 Queue.`;
    _queueOp('/api/state/queue/copies', { key, add }, lost, { refusals: true })
        .then((data) => {
            if (data && data.success === false && data.error === 'bad_copies' && add < 0) {
                return _queueOp('/api/state/queue/copies', { key, copies: n }, lost, { refusals: true });
            }
            return data;
        })
        .then((data) => {
            if (!data) return;
            if (data.success === false) {
                if (data.msg) showToast(data.msg, 'warning', 7000);
                return;
            }
            _sayCopiesChange(name, key, data);
        });
};

// Group 70b.7: what a − or + did to the print job holding the label, from FCC's answer
// (`printing`: the copies of it that job prints now; `printing_way`, `printing_follows`;
// `at_least`: a step down that stopped at 1) and the job as the print queue window reads
// it. An older FCC sends none of them, and nothing is said, as before.
const _sayCopiesChange = (name, key, data) => {
    const num = (v) => (typeof v === 'number' && isFinite(v) && v > 0 ? Math.floor(v) : 0);
    const printing = num(data && data.printing);
    const unsure = !!data && data.printing_state === 'unsure';
    if ((!printing && !unsure) || typeof data.printing_way !== 'string') return;
    const read = typeof window.readLabelJobs === 'function' ? window.readLabelJobs() : null;
    const say = () => {
        const words = _copiesChangeWords(name, data, _queueJobFor(key));
        if (words) showToast(words.text, words.type, words.ms);
    };
    // The job as FCC has it now (a copy may have printed since the list was read), for at
    // most a moment and a half.
    if (read && typeof read.then === 'function') {
        Promise.race([read.catch(() => null), new Promise((r) => setTimeout(r, 1500))]).then(say);
    } else {
        say();
    }
};

const _copiesChangeWords = (name, data, job) => {
    const num = (v) => (typeof v === 'number' && isFinite(v) && v > 0 ? Math.floor(v) : 0);
    const printing = num(data.printing);
    const way = data.printing_way;
    const follows = data.printing_follows === true;
    const cop = (k) => (k === 1 ? '1 copy' : `${k} copies`);
    const Name = `${name.charAt(0).toUpperCase()}${name.slice(1)}`;
    // A job FCC is unsure of prints nothing by itself: it waits for the person's answer (the
    // review of Group 70b.7: it said copies were left to print, counting the one printing).
    if (data.printing_state === 'unsure') {
        return { text: `${Name}: the print queue holds ${cop(num(data.copies))} now. Its print job may have printed: `
            + 'answer it under Print jobs.', type: 'info', ms: 7000 };
    }
    if (way === 'commands' && follows && data.at_least) {
        // The printer can have two copies (the one printing and the one sent after it): the
        // check of the review of Group 70b.7, where it named one.
        return { text: printing > 1
            ? `${Name}'s ${printing} copies its printer has already finish: ❌ takes the label off, but not those.`
            : `${Name}'s copy printing now finishes: ❌ takes the label off, but not that copy.`,
                 type: 'warning', ms: 7000 };
    }
    const rest = num(data.copies) - printing;
    if (rest > 0) {
        return { text: `${Name}: ${rest === 1 ? '1 more copy waits' : `${rest} more copies wait`} in the print queue `
            + `for the next print; its print job prints the ${printing} it has.`, type: 'info', ms: 7000 };
    }
    if (way === 'commands' && follows) {
        const fin = job ? num(job.finishing) : 0;
        const flight = fin > 1 ? (fin >= printing ? ', all in its printer already' : `, counting the ${fin} its printer has already`)
            : (job && job.flight ? (printing === 1 ? ', the one printing now' : ', counting the one printing now') : '');
        const wont = job && job.counted ? Math.max(0, num(job.copies) - num(job.printed) - printing) : 0;
        return { text: `${Name}: ${cop(printing)} left to print${flight}${wont ? `; its other ${wont === 1 ? 'one' : wont} won't print` : ''}.`,
                 type: 'info', ms: 7000 };
    }
    // A new helper's job FCC is still drawing (no plan stored yet, so it reads `follows`
    // false for that moment): it follows the print queue's count once it starts (the review
    // of Group 70b.7: it said to update a helper that is up to date).
    if (way === 'commands' && num(data.printing_helper) >= 2) {
        return { text: `${Name}'s print job is being handed to its printer now: it prints ${cop(num(data.copies))} `
            + 'once it starts, as the print queue holds now.', type: 'info', ms: 7000 };
    }
    if (way === 'commands') {
        return { text: `${Name}'s print job prints its ${cop(printing)} all the same: its printer's helper can't leave `
            + 'copies out (update the label helper).', type: 'warning', ms: 7000 };
    }
    if (way === 'driver') {
        return { text: `${Name}'s print job prints its ${cop(printing)} all the same: Windows has the whole job. `
            + 'To stop it, press Cancel on the job below.', type: 'warning', ms: 7000 };
    }
    // A job its printer took before FCC said how it prints (one taken across FCC's update)
    // prints what it took.
    if (job && (job.state === 'taken' || job.state === 'unsure')) {
        return { text: `${Name}'s print job prints its ${cop(printing)} all the same.`, type: 'warning', ms: 7000 };
    }
    return { text: `${Name}'s print job prints ${cop(printing)} when its printer takes it.`, type: 'info', ms: 4000 };
};

// Reads what the open queue doesn't know yet, then redraws once.
const _fetchQueueLive = () => {
    const missing = (type) => labelQueue.filter(i => (i.type || 'spool') === type && !_queueLive.has(_queueKey(i))).map(i => i.id);
    const spoolIds = missing('spool');
    const filamentIds = missing('filament');
    const jobs = [];
    if (spoolIds.length) {
        jobs.push(fetch('/api/spools/refresh', {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ spools: spoolIds }),
        })
            .then(r => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
            .then(data => spoolIds.forEach(id => {
                const d = data && data[String(id)];
                const det = (d && d.details) || null;
                _queueLive.set(`spool:${id}`, det
                    ? { brand: det.brand, material: det.material, color: det.color_name, hex: d.color, direction: d.color_direction }
                    : { failed: true });
            }))
            .catch(() => spoolIds.forEach(id => _queueLive.set(`spool:${id}`, { failed: true }))));
    }
    filamentIds.forEach(id => jobs.push(fetch(`/api/filament_details?id=${encodeURIComponent(id)}`)
        .then(r => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
        .then(f => {
            const ex = (f && f.extra) || {};
            _queueLive.set(`filament:${id}`, (f && f.id != null) ? {
                brand: (f.vendor && f.vendor.name) || 'Unknown',
                material: f.material || '',
                color: f.name || _unquote(ex.original_color) || '',
                hex: f.multi_color_hexes || f.color_hex || _unquote(ex.multi_color_hexes) || '333',
                direction: f.multi_color_direction || _unquote(ex.multi_color_direction) || 'longitudinal',
            } : { failed: true });
        })
        .catch(() => _queueLive.set(`filament:${id}`, { failed: true }))));
    if (jobs.length) Promise.all(jobs).then(_renderQueueList);
};

window.openQueueModal = () => {
    // Opening the window reads every queued label afresh (a colour edited since
    // the last open shows); redraws while it is open read only what is new. It shows the
    // queue as it is: no ✓ printed rows from the last time it was open (Group 70b.7).
    _queueLive.clear();
    _queueDone.clear();
    _queueDrawn = [];
    _queueListHtml = '';
    _renderQueueList();
    _fetchQueueLive();
    _loadSets();
    if (modals.queueModal) modals.queueModal.show();
};

// Group 70c (Derek, 2026-12-19: "Yes x on set asks first, opens cancel. We shoudl also
// confirm on single labels if we aren't already. (Mostly because if someone hits it on
// mobile, it's a big pain to get it back in the queue.)"): ❌ asks first, opening on
// Cancel, its yes waiting out a double click; the yes takes the label (or the whole set)
// off as removeFromQueue does. Cancel gives the keyboard back to the ❌ it came from.
let _askingRemove = false;
window.askRemoveFromQueue = async (index, btn) => {
    const row = btn && btn.closest ? btn.closest('[data-queue-key]') : null;
    const key = row ? row.getAttribute('data-queue-key') : (labelQueue[index] ? _queueKey(labelQueue[index]) : null);
    const item = key == null ? null : labelQueue.find(i => _queueKey(i) === key);
    if (!item || _askingRemove) return;
    if (typeof window.settingsDangerConfirm !== 'function') { window.removeFromQueue(index, btn); return; }
    const name = _queueLabelName(item);
    const place = (item.type || 'spool') === 'location';
    const view = place ? (window.labelSets || {})[String(item.id)] : null;
    const n = _queueCopies(item);
    const lines = view && view.gone
        ? [`${name} isn't in your locations file any more, so its label set prints nothing.`]
        : view && Number.isInteger(view.prints)
        ? [view.prints ? `None of its labels will print (${view.summary}).` : 'It prints nothing now.',
           `🖨️ Print labels… in ${name}'s window adds it again.`]
        : [n > 1 ? `None of its ${n} copies will print.` : 'Its label won\'t print.',
           place ? `🖨️ Print labels… in ${name}'s window adds it again.` : 'Its card\'s 🖨️ adds it again.'];
    // A print job holding it prints what its printer has whatever the queue says (the review
    // of the 70 series: the question said none of it would print).
    const job = typeof window.labelJobFor === 'function' ? window.labelJobFor(key) : null;
    if (job && job.state === 'taken' && job.way === 'driver') {
        lines[0] = 'A print job is printing it through Windows, which has its labels already, so they print anyway: '
            + 'Cancel that job under Print jobs to stop it.';
    } else if (job && job.state === 'taken' && job.follows && Number(job.finishing) > 0) {
        const f = Number(job.finishing);
        lines[0] = `A print job is printing it now: the ${f === 1 ? 'label' : `${f} labels`} its printer has already `
            + 'still print, and the rest won\'t.';
    }
    _askingRemove = true;
    let yes = false;
    try {
        yes = await window.settingsDangerConfirm({
            id: 'fcc-queue-remove-confirm', host: 'queueModal', arm: true,
            title: view ? `Take ${name}'s label set off the print queue?` : `Take ${name}'s label off the print queue?`,
            lines, yesLabel: 'Take it off',
        });
    } finally {
        _askingRemove = false;
    }
    if (!yes) {
        const back = btn && btn.isConnected ? btn
            : Array.from(document.querySelectorAll('#queue-list-items [data-queue-key]'))
                .filter((r) => r.getAttribute('data-queue-key') === key)
                .map((r) => r.querySelector('[data-queue-remove]'))[0];
        if (back) { try { back.focus({ preventScroll: true }); } catch (e) { /* noop */ } }
        return;
    }
    window.removeFromQueue(index, btn && btn.isConnected ? btn : null, key);
};

let _changeKeyAt = -Infinity;
window.queueSetToggle = (btn, e) => {
    // The second click of a double click opened it and folded it again at once.
    if (e && e.detail > 1) return;
    // So did a key's double press: ✏️ Change counts hands the keyboard to the blue line, so
    // for 700 ms a key's press there does nothing (the review of the 70 series).
    const byKey = !!e && e.detail === 0;
    const now = (window.performance && performance.now) ? performance.now() : Date.now();
    if (byKey && btn && btn.hasAttribute && btn.hasAttribute('data-set-toggle') && now - _changeKeyAt < 700) return;
    if (byKey && btn && btn.hasAttribute && btn.hasAttribute('data-set-change')) _changeKeyAt = now;
    const row = btn && btn.closest ? btn.closest('[data-queue-key]') : null;
    const key = row ? row.getAttribute('data-queue-key') : null;
    if (!key) return;
    // ✏️ Change counts gives way to the set's own − ×N +, so the second press of a double
    // click on it reaches nothing (the blue line stays under the pointer: its second press
    // is the `detail` check above, and a quick click there after it still folds the set).
    if (e && e.detail >= 1 && btn.hasAttribute('data-set-change')
            && typeof window.fccShieldNextPress === 'function') window.fccShieldNextPress();
    if (_setOpen.has(key)) _setOpen.delete(key); else _setOpen.add(key);
    _renderQueueList();
};

// One label of a set one more or one fewer (its − and +), as FCC keeps it: the page shows
// the new count at once, and FCC's answer is its queue and the set's view.
window.queueSetStep = (btn, step) => {
    if (_atEnd(btn)) return;
    const row = btn && btn.closest ? btn.closest('[data-set-member]') : null;
    if (!row) return;
    const key = row.getAttribute('data-set-of') || row.getAttribute('data-queue-key');
    const member = row.getAttribute('data-set-member');
    if (!key || !member) return;
    const id = key.replace(/^location:/, '');
    const view = (window.labelSets || {})[id];
    const m = view && Array.isArray(view.members) ? view.members.find((x) => x && x.key === member) : null;
    const add = step < 0 ? -1 : 1;
    if (m && Number.isInteger(m.count)) {
        const n = Math.max(0, Math.min(QUEUE_MAX_COPIES, m.count + add));
        if (n === m.count) return;
        if (Number.isInteger(view.prints)) view.prints += n - m.count;
        m.count = n;
        window.updateQueueUI();
    }
    const what = m ? _memberWhat(m) : `a label of ${id}'s set`;
    _queueOp('/api/state/queue/copies', { key, member, add },
        `FCC didn't answer, so ${what} may not have changed. Check the 🛒 Queue.`, { refusals: true })
        .then((data) => {
            if (!data) return;
            if (data.success === false) {
                if (data.msg) showToast(data.msg, 'warning', 7000);
                _loadSets();
                return;
            }
            _sayCopiesChange(what, _setPartKey(key, member), Object.assign({}, data, { copies: data.count, at_least: false }));
        });
};

// ❌ takes its row's label off (by the row's key: the list may have changed since it
// was drawn). The list is drawn again at once, so the next row's ❌ comes under the
// pointer, and the second press of a double click reaches nothing (Group 70's review,
// critic-1: it took that next label off too, unasked).
window.removeFromQueue = (index, btn, named) => {
    const row = btn && btn.closest ? btn.closest('[data-queue-key]') : null;
    const key = named != null ? named
        : (row ? row.getAttribute('data-queue-key') : (labelQueue[index] ? _queueKey(labelQueue[index]) : null));
    const at = key == null ? -1 : labelQueue.findIndex(i => _queueKey(i) === key);
    if (at < 0) return;
    if (window.fccShieldNextPress) window.fccShieldNextPress();
    // Taken off here: its row never stays as ✓ printed, and the keyboard isn't handed to
    // the next row's ❌ (a second Enter would take that label off too).
    _queueTakenOffHere.add(key);
    _queueOwnRemoval = key;
    labelQueue.splice(at, 1);
    try { window.updateQueueUI(); } finally { _queueOwnRemoval = null; }
    _queueOp('/api/state/queue/remove', { keys: [key] },
        "FCC didn't answer, so that label may still be in the print queue. Check the 🛒 Queue.");
};

/* --- CLEAR CONFIRMATION --- */
window.confirmClearQueueReq = () => {
    const el = document.getElementById('clearQueueConfirmModal');
    if (el) {
        clearConfirmModal = new bootstrap.Modal(el);
        clearConfirmModal.show();
    }
};

window.closeClearConfirm = () => {
    if (clearConfirmModal) clearConfirmModal.hide();
};

window.executeClearQueue = () => {
    labelQueue.forEach(i => _queueTakenOffHere.add(_queueKey(i)));
    _queueDone.clear();
    labelQueue.length = 0;
    window.updateQueueUI();
    _queueOp('/api/state/queue/clear', {},
        "FCC didn't answer, so the print queue may not have been cleared. Check the 🛒 Queue.");
    showToast("Queue Cleared");
    if (clearConfirmModal) clearConfirmModal.hide();
};

// One send at a time (Group 62.3): the second press of a double click on 📄 Send, while
// the first was still writing, sent the batch again.
//
// What leaves the queue (Group 70.1 / 70.2): each kind's answer names the labels whose
// rows are in its file (`written`) and the ones Spoolman says are gone (`gone`), and
// exactly those leave; every other label stays, so the next send sends only what is
// left. It emptied the whole queue only when every kind was written, so a send that
// wrote spools and was refused the locations file kept the spools too, and the next
// send, with Overwrite off, added them to their file a second time. And a send that
// "succeeded" past a spool FCC couldn't read emptied the queue of that unwritten label.
// An answer from an older FCC (no `written`) keeps the old rule: its success meant
// every label of the kind. No answer at all keeps the kind, saying FCC can't tell.
let _queueSending = false;
// When the last send's answers were all in (the page's own clock). A press under 700 ms
// after it is the second press of a double click (Group 62.3's rule): a send that
// left labels in the queue keeps the window open under the pointer.
let _queueSentAt = -Infinity;
const QUEUE_RESEND_MS = 700;
const _queueClock = () => ((typeof performance !== 'undefined' && performance && typeof performance.now === 'function')
    ? performance.now() : Date.now());
const QUEUE_FILES = { spool: 'labels_spool.csv', filament: 'labels_swatch.csv', location: 'labels_locations.csv' };
const QUEUE_NOUNS = { spool: 'spool', filament: 'swatch', location: 'location' };

const _paintSendButton = (sending) => {
    const btn = document.getElementById('btn-queue-send');
    if (!btn) return;
    if (sending) {
        if (!btn.dataset.idleLabel) btn.dataset.idleLabel = btn.textContent;
        btn.textContent = '📄 Sending…';
        btn.setAttribute('aria-disabled', 'true');
        btn.setAttribute('aria-busy', 'true');
    } else {
        if (btn.dataset.idleLabel) btn.textContent = btn.dataset.idleLabel;
        btn.removeAttribute('aria-disabled');
        btn.removeAttribute('aria-busy');
    }
};

// The words for a kind FCC sent no answer for (the request failed, or what came back
// wasn't FCC's answer, or the page stopped waiting). FCC may still be writing it: each
// label it writes leaves FCC's queue by itself, and a send waits for one of its kind
// still running, then writes only the labels still queued, so a resend never adds a
// label twice (Group 70's review, r2-3: the page said to look in the file, which a
// slow send hadn't written yet, and the resend added every label a second time).
// With Overwrite on the next send replaces the file, so its words say to print it.
const _noAnswerWords = (mode, overwrite) => {
    const noun = QUEUE_NOUNS[mode] || mode;
    const file = QUEUE_FILES[mode] || 'its file';
    const head = `FCC hasn't answered about the ${noun} labels yet: it may still be writing ${file}. Each label it writes leaves the queue by itself`;
    return overwrite
        ? `${head}. With Overwrite on, the next send replaces ${file}, so print what it holds first.`
        : `${head}, and sending again adds only the labels still in the queue.`;
};

window.printQueueCSV = () => {
    if (labelQueue.length === 0 || _queueSending) return;
    if (_queueClock() - _queueSentAt < QUEUE_RESEND_MS) return;
    _queueSending = true;
    _paintSendButton(true);
    const overwrite = document.getElementById('chk-overwrite-csv').checked;

    const byKind = { spool: [], filament: [], location: [] };
    labelQueue.forEach(i => {
        const kind = i.type || 'spool';
        if (byKind[kind]) byKind[kind].push(i.id);
    });

    // FCC reads each label from Spoolman before it writes (up to 3 s each), so a send
    // of many labels to a slow Spoolman takes a while; after 3 minutes the page stops
    // waiting and says it can't tell, rather than leaving Send on "Sending…" for good.
    const sendOpts = (ids, mode) => ({
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids: ids, mode: mode, clear_old: overwrite, from_queue: true })
    });
    const sendBatch = (ids, mode) => (window.fetchT
        ? window.fetchT('/api/print_batch_csv', sendOpts(ids, mode), 180000)
        : fetch('/api/print_batch_csv', sendOpts(ids, mode)))
        .then(r => r.json())
        .then(res => ({ mode, ids, res: (res && typeof res === 'object') ? res : null }))
        .catch(() => ({ mode, ids, res: null }));

    const promises = Object.keys(byKind).filter(k => byKind[k].length > 0)
        .map(k => sendBatch(byKind[k], k));

    Promise.all(promises).then(results => {
        const leaving = new Set();
        results.forEach(({ mode, ids, res }) => {
            if (!res) {
                const words = _noAnswerWords(mode, overwrite);
                // Error toasts ride ≥7s so a failed export doesn't slip past while the
                // user is blind-scanning; FCC never saw this one, so the page logs it.
                showToast(`⚠️ ${words}`, 'warning', 7000);
                if (window.logClientEvent) window.logClientEvent(`⚠️ Print Queue: ${words}`, 'WARNING');
                return;
            }
            const gone = Array.isArray(res.gone) ? res.gone : [];
            // Labels that had left FCC's queue before this send (another send wrote
            // them): FCC wrote them no second time, and they leave this list too.
            const notQueued = Array.isArray(res.not_queued) ? res.not_queued : [];
            // Labels a label printer is printing now: FCC didn't write them, and they stay in
            // the queue until their print job says they printed (the review of Group 70b).
            const inJob = Array.isArray(res.in_print_job) ? res.in_print_job : [];
            let left;
            if (Array.isArray(res.written)) left = res.written.concat(gone.map(g => g.id), notQueued);
            else left = res.success ? ids : [];
            left.forEach(id => leaving.add(_queueKey({ type: mode, id })));
            // res.msg names the file and every label that left unwritten; the server
            // logs each outcome itself.
            if (res.success && !gone.length && !notQueued.length && !inJob.length
                    && !(res.files || []).some(f => f && f.emptied === false)) {
                showToast(`✅ ${res.msg || `${QUEUE_NOUNS[mode] || mode} labels saved`}`, 'success', 4000);
            } else if (res.success) {
                showToast(`⚠️ ${res.msg}`, 'warning', 7000);
            } else {
                showToast(`❌ ${res.msg || 'The labels were not written.'}`, 'error', 7000);
            }
        });
        // FCC took these off its own queue as it wrote them (from_queue): this page
        // takes them off its list, and sends nothing.
        if (leaving.size) {
            leaving.forEach(k => _queueTakenOffHere.add(k));
            for (let i = labelQueue.length - 1; i >= 0; i--) {
                if (leaving.has(_queueKey(labelQueue[i]))) labelQueue.splice(i, 1);
            }
            window.updateQueueUI();
        }
        if (labelQueue.length === 0) {
            modals.queueModal.hide();
            // The window closes under the pointer: the second press of a double click
            // on Send reaches nothing behind it (Group 62.3).
            if (window.fccShieldNextPress) window.fccShieldNextPress();
        }
    }).finally(() => {
        _queueSending = false;
        _queueSentAt = _queueClock();
        _paintSendButton(false);
    });
};

/* --- MULTI-SPOOL FEATURE (Modal Version) --- */
// Group 70.4 (b): the server reads the spool list strictly, and a list it couldn't
// read is never "none found" (it answered [] for both, and the page said "No
// Multi-Spool Filaments Found" when Spoolman hadn't answered).
const _multiSpoolSays = (words) => {
    showToast(`⚠️ ${words}`, 'warning', 7000);
    if (window.logClientEvent) window.logClientEvent(`⚠️ Find Multi-Spool Filaments: ${words}`, 'WARNING');
};
window.findMultiSpoolFilaments = () => {
    setProcessing(true);
    fetch('/api/get_multi_spool_filaments')
        .then(r => r.json().then(data => ({ ok: r.ok, data })))
        .then(({ ok, data }) => {
            setProcessing(false);
            if (!ok || !Array.isArray(data)) {
                _multiSpoolSays("Couldn't read the spools from Spoolman, so FCC couldn't look for filaments with several spools. Try again in a moment.");
                return;
            }
            if (data.length === 0) { showToast("No filament has two or more spools in stock.", "info", 4000); return; }

            // Store data for the modal action
            multiSpoolData = data;

            // Populate Modal
            const totalSpools = data.reduce((acc, item) => acc + item.count, 0);

            const titleEl = document.getElementById('multi-spool-count');
            const msgEl = document.getElementById('multi-spool-msg');

            if (titleEl) titleEl.innerText = `Found ${data.length} Filaments`;
            if (msgEl) msgEl.innerHTML = `These filaments have multiple active spools.<br><strong>Total Spools: ${totalSpools}</strong><br><br>Add them all to the Print Queue?`;

            // Show Modal
            const el = document.getElementById('multiSpoolModal');
            if (el) {
                multiSpoolModal = new bootstrap.Modal(el);
                multiSpoolModal.show();
            }
        })
        .catch(() => {
            setProcessing(false);
            _multiSpoolSays("FCC didn't answer, so the search didn't run. Try again in a moment.");
        });
};

window.executeMultiSpoolAdd = () => {
    if (!multiSpoolData || multiSpoolData.length === 0) return;

    // Every spool's label in one go (Group 70.4 f): one flag request for them all.
    const items = [];
    multiSpoolData.forEach(fil => {
        fil.spool_ids.forEach(sid => items.push({ id: sid, type: 'spool', display: `${fil.display} (ID:${sid})` }));
    });
    const { added, already } = window.addManyToQueue(items);
    // One summary (Group 70.4 a): it said "Added 0 spools!" when every label was
    // queued already.
    window.queueSummaryToast(added, already, 'spool label');

    // Close Multi Modal
    if (multiSpoolModal) multiSpoolModal.hide();

    // Refresh Queue Modal to show new items
    window.openQueueModal();
};

window.closeMultiSpoolModal = () => {
    if (multiSpoolModal) multiSpoolModal.hide();
};

/* --- PERSISTENCE LAYER (Group 70's review) ---
 *
 * FCC keeps the queue (print_queue_store.py, data/print_queue.json), across restarts.
 * This page sends each change, never its whole list: add, remove and clear, and the
 * send itself (from_queue), which takes the labels it wrote off FCC's queue. Every
 * 2 s it reads FCC's queue. Every answer carries FCC's revision ("<boot>:<n>"): one
 * older than an answer this page has taken is dropped (a poll sent before a change
 * and answered after it), and a poll answered while a change of this page's is on
 * its way is dropped too (that change's own answer brings FCC's queue).
 *
 * It used to keep its own copy in localStorage and post its whole list at each
 * change, and its first poll put that copy back whenever FCC's list was empty. So a
 * label another browser had sent came back from a stale copy and was printed again
 * (r2-1), an FCC restart emptied the queue of every open page for good (r2-4), and two
 * windows wrote over each other's changes (r2-5). The copy a browser saved before FCC
 * kept the queue goes to FCC once, at the first load after the update, while FCC has
 * no queue file yet (its X-FCC-Queue-Kept header says no), and is then forgotten.
 */
const QUEUE_SAVED_KEY = 'fcc_label_queue';
let _queueRev = null;          // {boot, n} of the newest answer taken
let _queueOpsOut = 0;          // this page's changes on their way to FCC
let _queueSavedHandled = false;

// What FCC keeps of a label.
const _queueItem = (item) => {
    const out = { id: item.id, type: item.type || 'spool', display: item.display == null ? '' : String(item.display) };
    // A location's press names its button (Group 70c): Print Location Label or Print its label set.
    if (out.type === 'location' && (item.mode === 'label' || item.mode === 'set')) out.mode = item.mode;
    return out;
};

const _parseQueueRev = (rev) => {
    const m = /^(.*):(\d+)$/.exec(String(rev == null ? '' : rev));
    return m ? { boot: m[1], n: Number(m[2]) } : null;
};

// Take FCC's queue as this page's, unless the answer is older than one taken already.
// `setsFrom`: an answer that carries each location set's view (Group 70c), taken with it.
const _adoptQueue = (items, revText, setsFrom) => {
    const rev = _parseQueueRev(revText);
    if (rev && _queueRev && rev.boot === _queueRev.boot && rev.n < _queueRev.n) return false;
    if (rev) _queueRev = rev;
    const firstRead = !_queueRead;
    _queueRead = true;
    const setsMoved = setsFrom ? _adoptSets(setsFrom) : false;
    if (JSON.stringify(labelQueue) !== JSON.stringify(items)) {
        labelQueue.length = 0;
        items.forEach(item => labelQueue.push(item));
        window.updateQueueUI();
    } else if (setsMoved) {
        window.updateQueueUI();
    } else if (firstRead) {
        _paintQueueCount();
    }
    return true;
};

// Group 70c: what each location set in the queue prints, as FCC works it out: the `sets` of
// every queue answer, and GET /api/state/queue/sets while 🛒 Queue or 🖨️ Print labels… is
// up. A set's view: {mode, members: [{key, kind, id, slot, name, type, rel, depth, count,
// changed, also}], prints, gone, summary}. While FCC can't read the locations file its words
// are shown (`_setsUnread`) and the last views kept. Answers true when anything changed.
window.labelSets = {};
let _setsUnread = '';
let _setsRev = null;
const _adoptSets = (data) => {
    if (!data || typeof data !== 'object') return false;
    // Only an answer that carries the sets, or says they couldn't be read, says anything of
    // them: a refusal's queue and revision alone wiped every set's view (the review of the 70
    // series).
    const hasSets = !!(data.sets && typeof data.sets === 'object' && !Array.isArray(data.sets));
    if (!hasSets && typeof data.sets_unread !== 'string' && data.error !== 'locations_unread') return false;
    const rev = _parseQueueRev(data.rev);
    if (rev && _setsRev && rev.boot === _setsRev.boot && rev.n < _setsRev.n) return false;
    if (rev) _setsRev = rev;
    const unread = typeof data.sets_unread === 'string' ? data.sets_unread
        : (data.error === 'locations_unread' && typeof data.msg === 'string' ? data.msg : '');
    if (unread) {
        if (unread === _setsUnread) return false;
        _setsUnread = unread;
        return true;
    }
    const sets = data.sets && typeof data.sets === 'object' && !Array.isArray(data.sets) ? data.sets : {};
    if (!_setsUnread && JSON.stringify(sets) === JSON.stringify(window.labelSets)) return false;
    window.labelSets = sets;
    _setsUnread = '';
    return true;
};
// A label of a set's count now (the print window's ×N), or null when no view says.
window.queueSetCount = (entryKey, member) => {
    const id = String(entryKey == null ? '' : entryKey).replace(/^location:/, '');
    const view = (window.labelSets || {})[id];
    const m = view && Array.isArray(view.members) ? view.members.find((x) => x && x.key === member) : null;
    return m && Number.isInteger(m.count) ? m.count : null;
};
let _loadSetsInflight = false;
const _loadSets = () => {
    if (_loadSetsInflight || !labelQueue.some((i) => (i.type || 'spool') === 'location')) return null;
    _loadSetsInflight = true;
    return fetch('/api/state/queue/sets')
        .then((r) => r.json())
        .then((data) => { if (_queueOpsOut === 0 && _adoptSets(data)) window.updateQueueUI(); })
        .catch((e) => console.warn('Label sets read failed', e))
        .finally(() => { _loadSetsInflight = false; });
};
window.readLabelSets = _loadSets;
const _setsWanted = () => _queueWindowOpen() || !!document.getElementById('fcc-label-print');


// One change, sent to FCC. Its answer is FCC's queue as it is now. No answer leaves
// the page's own change on screen until the next poll reads FCC's, and says so.
// `how.refusals` (Group 70b.7): a refusal FCC answered without its queue (a 400
// bad_copies from an older FCC, say) is handed to the caller instead, unsaid; the next
// poll reads FCC's queue.
const _queueOp = (path, body, failWords, how) => {
    _queueOpsOut += 1;
    const opts = { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) };
    let sent;
    try {
        sent = window.fetchT ? window.fetchT(path, opts, 15000) : fetch(path, opts);
    } catch (e) {
        sent = Promise.reject(e);
    }
    return Promise.resolve(sent)
        .then(r => r.json())
        .then((data) => {
            if (data && Array.isArray(data.queue)) _adoptQueue(data.queue, data.rev, data);
            else if (how && how.refusals && data && typeof data === 'object' && data.success === false) return data;
            else throw new Error('no queue in the answer');
            return data;
        })
        .catch((e) => {
            console.warn('Queue change failed', e);
            if (failWords) {
                showToast(`⚠️ ${failWords}`, 'warning', 7000);
                if (window.logClientEvent) window.logClientEvent(`⚠️ Print Queue: ${failWords}`, 'WARNING');
            }
            return null;
        })
        .finally(() => { _queueOpsOut = Math.max(0, _queueOpsOut - 1); });
};

// Group 70d.2: a place's window (inv_place_labels.js) changes the queue through these.
// queueSend posts one change and takes FCC's queue from its answer: it answers FCC's answer,
// a refusal included, or null when FCC didn't answer (failWords said in a toast).
// flagQueuedLabels flags the spools and filaments among items just queued, as addManyToQueue does.
window.queueSend = (path, body, failWords) => _queueOp(path, body, failWords, { refusals: true });
window.flagQueuedLabels = (items) => _flagLabels((Array.isArray(items) ? items : [])
    .filter(i => i && i.id != null && (i.type === 'spool' || i.type === 'filament'))
    .map(i => ({ id: i.id, type: i.type })));

// The copy this browser saved before FCC kept the queue: given to FCC once, while FCC
// has no queue file yet, and forgotten either way.
const _handleSavedQueue = (kept) => {
    _queueSavedHandled = true;
    let saved = null;
    try {
        saved = JSON.parse(window.localStorage.getItem(QUEUE_SAVED_KEY));
    } catch (e) {
        saved = null;
    }
    try {
        window.localStorage.removeItem(QUEUE_SAVED_KEY);
    } catch (e) { /* storage this browser refuses: nothing to forget */ }
    if (kept === 'no' && Array.isArray(saved) && saved.length) {
        _queueOp('/api/state/queue/add', { items: saved.filter(i => i && i.id != null).map(_queueItem) }, null);
    }
};

let _loadQueueInflight = false;
const loadQueue = () => {
    // In-flight guard (L28): loadQueue polls /api/state/queue every 2s — the
    // same socket-exhaustion vector as loadBuffer. A momentarily slow backend
    // could otherwise stack ticks until Chrome hit ERR_NO_BUFFER_SPACE. Skip a
    // tick while one is already outstanding; reset in .finally().
    if (_loadQueueInflight) return;
    _loadQueueInflight = true;
    fetch('/api/state/queue')
        .then(r => r.json().then((data) => {
            const h = (r && r.headers && typeof r.headers.get === 'function') ? r.headers : null;
            return { data, rev: h ? h.get('X-FCC-Queue-Rev') : null, kept: h ? h.get('X-FCC-Queue-Kept') : null };
        }))
        .then(({ data, rev, kept }) => {
            if (!Array.isArray(data)) return;
            if (!_queueSavedHandled) _handleSavedQueue(kept);
            if (_queueOpsOut > 0) return;      // a change of this page's brings FCC's queue
            _adoptQueue(data, rev);
            if (_setsWanted()) _loadSets();
        })
        .catch(e => console.warn("Queue Load Failed", e))
        .finally(() => { _loadQueueInflight = false; });
};

setInterval(loadQueue, 2000);
// The first read as the page loads, so the count shows FCC's queue at once.
setTimeout(loadQueue, 0);
