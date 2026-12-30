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
    if (window.fccPrintQueue && typeof window.fccPrintQueue.isOpen === 'function') return !!window.fccPrintQueue.isOpen();
    const el = document.getElementById('queueModal');
    return !!(el && el.classList.contains('show'));
};
window.updateQueueUI = () => {
    // A label back in the print queue is the queue's again: taken off here before and printed
    // later, it shows as printed in the window (its ✓ printed rows).
    labelQueue.forEach((i) => _queueTakenOffHere.delete(_queueKey(i)));
    _paintQueueCount();
    if (_queueWindowOpen()) {
        _redrawQueueWindow();
        _fetchQueueLive();
    }
    document.dispatchEvent(new CustomEvent('inventory:queue-updated', { detail: { queue: labelQueue } }));
};

// What FCC says of a label it drew, in a few words, for a queued row or a place's tile: a letter
// the label's font doesn't have, words that only just fit ('' when it has nothing to say). The
// print queue's preview says it whole, with why.
window.fccLabelNote = (lab) => {
    const missing = lab && Array.isArray(lab.missing) ? lab.missing.map((ch) => `“${ch}”`) : [];
    const out = [];
    if (missing.length) out.push(`prints ${missing.length > 3 ? `${missing.length} letters` : missing.join(' ')} as ?`);
    if (lab && lab.cramped) out.push(/^its words don't fit their space/.test(lab.cramped) ? "its words don't fit" : 'its words only just fit');
    return out.join(', and ');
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
// filament card's, the spool and filament windows' ➕ Queue Label, and
// the QR under a location list's 🖨️ LABEL (a place's own label goes to the queue whatever
// the setting: Group 70c; its window's 🖨️ Print labels… opens every label of it: 70d.3). With Settings →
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
const _saidFromQr = (words) => { if (window.logClientEvent) window.logClientEvent(_queueEsc(words), 'INFO'); };
window.labelPrintPress = (item, opts) => {
    if (!item || item.id == null) return;
    if (!item.type) item.type = 'spool';
    const scan = !!(opts && opts.scan);
    const key = _queueKey(item);
    const now = _queueClock();
    const last = _pressActedAt.get(key);
    if (last != null && now - last < _pressAgainMs(scan)) return;     // a double press, or a double read
    _pressActedAt.set(key, now);
    // A place's labels are chosen in its own window (Group 70d.3), never queued whole from a
    // press: a place with no mode prints its own label and its slots' as one (the review of
    // the 70 series). No page sends a place here today.
    if (item.type === 'location') {
        if (typeof window.openPlaceLabels === 'function') window.openPlaceLabels({ id: String(item.id) });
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
                ? `the print queue holds ${data.copies} copies now. Its print job may have printed: answer it at the top of the 🛒 Queue.`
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

// Group 70d.1: the print queue window draws its own list (inv_print_queue.js). What this
// page did to the queue itself, it keeps here: a label it took off (❌, 🗑️ Clear, 📄 Export)
// never stays in the list as ✓ printed, and the keyboard isn't handed to the next row's ❌.
const _queueTakenOffHere = new Set();
let _queueOwnRemoval = null;        // the key whose ❌ this page pressed just now
window.queueWasTakenOffHere = (key) => _queueTakenOffHere.has(String(key));
window.queueOwnRemoval = () => _queueOwnRemoval;
// The live words of a queued spool or filament (its brand, material, colour and swatch),
// read when the window opens: {brand, material, color, hex, direction} | {failed}, or null.
window.queueLiveOf = (key) => _queueLive.get(String(key)) || null;
// Why a queued place's labels aren't known yet (FCC couldn't read the locations file), or ''.
window.queueSetsUnread = () => _setsUnread;
// The open print job holding a queued label, as the print module words it, or null.
const _queueJobFor = (key) => (typeof window.labelJobFor === 'function' ? window.labelJobFor(key) : null);
// The window's own redraw (inv_print_queue.js), when it is loaded and open.
const _redrawQueueWindow = () => {
    if (window.fccPrintQueue && typeof window.fccPrintQueue.redraw === 'function') window.fccPrintQueue.redraw();
};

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
const _printJobHolds = (data) => {
    const printing = data && typeof data.printing === 'number' && data.printing > 0;
    return !!data && (printing || data.printing_state === 'unsure') && typeof data.printing_way === 'string';
};
// The print jobs as FCC has them now (a copy may have printed since the list was read), for at
// most a moment and a half; then `say`, whose answer this promises.
const _withJobsRead = (say) => {
    const read = typeof window.readLabelJobs === 'function' ? window.readLabelJobs() : null;
    if (!read || typeof read.then !== 'function') return Promise.resolve(say());
    return Promise.race([read.catch(() => null), new Promise((r) => setTimeout(r, 1500))]).then(say);
};
const _sayCopiesChange = (name, key, data) => {
    if (!_printJobHolds(data)) return;
    _withJobsRead(() => {
        const words = _copiesChangeWords(name, data, _queueJobFor(key));
        if (words) showToast(words.text, words.type, words.ms);
    });
};
// The same words for a place's window (inv_place_labels.js), which says them on its own line: a
// promise of the text, '' for nothing to say. `changes`: [{name, key, data}], each label a press
// changed with what FCC answered of it (`printing` ...; `copies`, what the queue holds now); one
// label in the words above, several in one sentence each (the review of 70d.1: a label set to ×0
// in that window printed all the same, unsaid).
window.queueChangeWords = (whose, changes) => {
    const held = (Array.isArray(changes) ? changes : []).filter((c) => c && _printJobHolds(c.data));
    if (!held.length) return Promise.resolve('');
    return _withJobsRead(() => {
        if (held.length === 1) {
            const w = _copiesChangeWords(held[0].name, held[0].data, _queueJobFor(held[0].key));
            return w ? w.text : '';
        }
        return _manyChangeWords(whose, held.map((c) => c.data));
    });
};
const _manyChangeWords = (whose, all) => {
    const num = (v) => (typeof v === 'number' && isFinite(v) && v > 0 ? Math.floor(v) : 0);
    const labels = (n) => (n === 1 ? '1 label' : `${n} labels`);
    const sum = (f) => all.reduce((s, d) => s + f(d), 0);
    const out = [];
    const unsure = all.filter((d) => d.printing_state === 'unsure').length;
    if (unsure) {
        out.push(`${whose} print job may have printed ${unsure === all.length ? 'these labels' : `${labels(unsure)} of these`} already: `
            + 'answer it at the top of 🛒 Queue.');
    }
    // What the queue holds no more, and prints all the same.
    const over = sum((d) => (d.printing_state === 'unsure' ? 0 : Math.max(0, num(d.printing) - num(d.copies))));
    const d = all.find((x) => x.printing_state !== 'unsure') || {};
    if (over) {
        const still = `${labels(over)} taken off here ${over === 1 ? 'prints' : 'print'} all the same`;
        if (d.printing_way === 'driver') {
            out.push(`${still}: Windows has the whole print job. To stop it, press Cancel… on the job at the top of 🛒 Queue.`);
        } else if (d.printing_way === 'commands' && d.printing_follows === true) out.push(`${still}: the printer has ${over === 1 ? 'it' : 'them'} already.`);
        else if (d.printing_way === 'commands' && num(d.printing_helper) < 2) {
            out.push(`${still}: the printer's helper can't leave labels out of a print job (update the label helper).`);
        } else if (d.printing_way !== 'commands') out.push(`${still}.`);
    }
    const more = sum((x) => (x.printing_state === 'unsure' ? 0 : Math.max(0, num(x.copies) - num(x.printing))));
    if (more) out.push(`${labels(more)} more ${more === 1 ? 'waits' : 'wait'} in the print queue for the next print.`);
    return out.join(' ');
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
            + 'answer it at the top of the print queue.', type: 'info', ms: 7000 };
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
            + 'To stop it, press Cancel… on the job at the top of the print queue.', type: 'warning', ms: 7000 };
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
    if (jobs.length) Promise.all(jobs).then(_redrawQueueWindow);
};

window.openQueueModal = () => {
    // Opening the window reads every queued label afresh (a colour edited since
    // the last open shows); redraws while it is open read only what is new. An open window
    // (a door that opens it again: the multi-spool search's Add All) is left as it is.
    const el = document.getElementById('queueModal');
    if (el && el.classList.contains('show')) return;
    _queueLive.clear();
    _fetchQueueLive();
    _loadSets();
    if (!modals.queueModal) return;
    modals.queueModal.show();
    // It opens under the pointer: the second press of a double click on 🛒 Queue reaches nothing
    // (the review of 70d.1: on a phone it pressed a failed job's Send the job again, and beside
    // the window on a desktop it closed it).
    if (window.fccShieldNextPress) window.fccShieldNextPress();
};

// Group 70c (Derek, 2026-12-19: "Yes x on set asks first, opens cancel. We shoudl also
// confirm on single labels if we aren't already. (Mostly because if someone hits it on
// mobile, it's a big pain to get it back in the queue.)"): ❌ asks first, opening on
// Cancel, its yes waiting out a double click; the yes takes the label (or the whole set)
// off as removeFromQueue does. Cancel gives the keyboard back to the ❌ it came from, and the
// yes hands it to the row after the one that went; the second Enter of a double press does
// nothing there (window.fccFocusQuietly).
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
        ? [`${name} isn't in your locations file any more, so it prints nothing.`]
        : view && Number.isInteger(view.prints)
        ? [view.prints ? `None of its labels will print (${view.summary}).` : 'It prints nothing now.',
           `🖨️ Print labels… in ${name}'s window adds it again.`]
        : [n > 1 ? `None of its ${n} copies will print.` : 'Its label won\'t print.',
           place ? `🖨️ Print labels… in ${name}'s window adds it again.` : 'Its card\'s 🖨️ adds it again.'];
    // A print job holding it prints what its printer has whatever the queue says (the review
    // of the 70 series: the question said none of it would print), by the job's state
    // (inv_label_print.js's fateOf, 🗑️ Clear's question too).
    const jobs = window.fccLabelJobs;
    const fate = jobs && typeof jobs.fateOf === 'function' ? jobs.fateOf(key) : { kind: 'none', n: 0 };
    const words = {
        windows: () => 'A print job is printing it through Windows, which has its labels already, so they print anyway: '
            + 'Cancel that job, at the top of the print queue, to stop it.',
        whole: () => "A print job is printing it now, and its printer's helper can't leave labels out of a print job, so "
            + `${fate.n === 1 ? 'it prints' : `its ${fate.n} labels print`} anyway.`,
        has: () => `A print job is printing it now: the ${fate.n === 1 ? 'label' : `${fate.n} labels`} its printer has already `
            + 'still print, and the rest won\'t.',
        starting: () => 'A print job is starting on it now, so its first label may still print.',
        cancelling: () => 'Its print job is being cancelled in Windows: it may still print.',
        unsure: () => 'Its print job may have printed it already: answer that job at the top of the print queue.',
    }[fate.kind];
    if (words) lines[0] = words();
    _askingRemove = true;
    let yes = false;
    try {
        yes = await window.settingsDangerConfirm({
            id: 'fcc-queue-remove-confirm', host: 'queueModal', arm: true,
            title: view ? `Take ${name}'s labels off the print queue?` : `Take ${name}'s label off the print queue?`,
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
        if (back && typeof window.fccFocusQuietly === 'function') window.fccFocusQuietly(back);
        return;
    }
    const pq = window.fccPrintQueue;
    const then = pq && typeof pq.parkAfter === 'function' ? pq.parkAfter(key) : null;
    window.removeFromQueue(index, btn && btn.isConnected ? btn : null, key);
    if (then) then();
};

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

/* --- CLEAR --- (the window's 🗑️ Clear asks first: inv_print_queue.js) */
// `keys`: the labels its question counted, and only those leave: one queued from elsewhere while
// it was up stays (the review of 70d.1: it was cleared too, unsaid).
window.executeClearQueue = (keys) => {
    const off = new Set(Array.isArray(keys) ? keys.map(String) : labelQueue.map(_queueKey));
    off.forEach(k => _queueTakenOffHere.add(k));
    for (let i = labelQueue.length - 1; i >= 0; i--) {
        if (off.has(_queueKey(labelQueue[i]))) labelQueue.splice(i, 1);
    }
    window.updateQueueUI();
    _queueOp('/api/state/queue/remove', { keys: Array.from(off) },
        "FCC didn't answer, so the print queue may not have been cleared. Check the 🛒 Queue.");
    const left = labelQueue.length;
    showToast(left ? `Print queue cleared, but for ${left === 1 ? 'one label' : `${left} labels`} queued meanwhile.` : 'Queue Cleared');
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
    if (window.fccPrintQueue && window.fccPrintQueue.noteSpots) window.fccPrintQueue.noteSpots();
    if (sending) {
        if (!btn.dataset.idleLabel) btn.dataset.idleLabel = btn.textContent;
        btn.textContent = '📄 Exporting…';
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
        ? `${head}. With Overwrite on, the next export replaces ${file}, so print what it holds first.`
        : `${head}, and exporting again adds only the labels still in the queue.`;
};

// 📄 Export writes what the window shows ticked (the review of 70d.1: it wrote every label, and
// took it off the queue, though each tick says it leaves one in the queue for later and the line
// over the list says the others stay). A label a print job holds is drawn unticked, and stays.
window.printQueueCSV = () => {
    if (labelQueue.length === 0 || _queueSending) return;
    if (_queueClock() - _queueSentAt < QUEUE_RESEND_MS) return;
    const view = window.fccPrintQueue;
    const ticked = view && typeof view.tickedKeys === 'function' && view.isOpen() ? new Set(view.tickedKeys()) : null;
    if (ticked && !ticked.size) {
        const held = typeof view.heldKeys === 'function' ? view.heldKeys().length : 0;
        if (held >= labelQueue.length) {
            showToast('Every label here is in a print job, so there is nothing to export. Cancel the job at the top first, then tick its labels.', 'warning', 7000);
        } else {
            showToast('Nothing is ticked, so nothing was exported: tick the labels to export.', 'info', 4000);
        }
        return;
    }
    _queueSending = true;
    _paintSendButton(true);
    const overwrite = document.getElementById('chk-overwrite-csv').checked;

    const byKind = { spool: [], filament: [], location: [] };
    labelQueue.forEach(i => {
        const kind = i.type || 'spool';
        if (byKind[kind] && (!ticked || ticked.has(_queueKey(i)))) byKind[kind].push(i.id);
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
                if (window.logClientEvent) window.logClientEvent(`⚠️ Print Queue: ${words}`, 'WARNING');   // log-text-ok: constant words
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
    if (window.logClientEvent) window.logClientEvent(`⚠️ Multi-Spool Search: ${words}`, 'WARNING');   // log-text-ok: constant words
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
            if (data.length === 0) { showToast("No filament has two or more spools that aren't archived.", "info", 4000); return; }

            // Store data for the modal action
            multiSpoolData = data;

            // Populate Modal
            const totalSpools = data.reduce((acc, item) => acc + item.count, 0);

            const titleEl = document.getElementById('multi-spool-count');
            const msgEl = document.getElementById('multi-spool-msg');

            if (titleEl) titleEl.innerText = `Found ${data.length} ${data.length === 1 ? 'filament' : 'filaments'}`;
            if (msgEl) msgEl.innerHTML = `${data.length === 1 ? 'It has' : 'Each has'} two or more spools (archived ones left out): <strong>${totalSpools} spools</strong> in all.<br><br>Add a label for each to the print queue?`;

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

// Both of its closing buttons lie over the print queue: the second press of a slow double
// click would land on what is there (Group 73).
const _multiSpoolShield = (e) => {
    if (e && e.detail && typeof window.fccShieldNextPress === 'function') window.fccShieldNextPress();
};

window.executeMultiSpoolAdd = (e) => {
    if (!multiSpoolData || multiSpoolData.length === 0) return;
    _multiSpoolShield(e);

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

window.closeMultiSpoolModal = (e) => {
    _multiSpoolShield(e);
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
    // A place queued for its own label, or for its labels at their defaults (Group 70c).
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
// every queue answer, and GET /api/state/queue/sets while 🛒 Queue or a place's window is
// up (`_setsWanted`). A set's view: {mode, members: [{key, kind, id, slot, name, type, rel, depth, count,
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
let _setsRead = null;          // the read on its way, its promise
let _opsWaiters = [];          // called once none of this page's changes is on its way
const _opsDone = () => (_queueOpsOut === 0 ? Promise.resolve() : new Promise((r) => { _opsWaiters.push(r); }));
// FCC's counts of each queued place now: a promise of true once the page has them (an answer that
// came while a change of this page's was on its way is dropped, and they are read again once that
// change is done), of false when they couldn't be read; null with no place queued. A read already
// on its way is the same promise: a place's window opened during one said FCC couldn't read its
// labels, though the answer came (the review of 70d.1).
const _readSetsNow = () => {
    const path = '/api/state/queue/sets';
    return (window.fetchT ? window.fetchT(path, {}, 15000) : fetch(path))
        .then((r) => r.json())
        .then((data) => {
            if (_queueOpsOut > 0) return _opsDone().then(_readSetsNow);
            if (_adoptSets(data)) window.updateQueueUI();
            return !!(data && data.sets && typeof data.sets === 'object');
        });
};
const _loadSets = () => {
    if (_setsRead) return _setsRead;
    if (!labelQueue.some((i) => (i.type || 'spool') === 'location')) return null;
    _setsRead = _readSetsNow()
        .catch((e) => { console.warn("Queued places' labels: the read failed", e); return false; })
        .finally(() => { _setsRead = null; });
    return _setsRead;
};
window.readLabelSets = _loadSets;
const _setsWanted = () => _queueWindowOpen() || (typeof window.placeLabelsLive === 'function' && window.placeLabelsLive());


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
                if (window.logClientEvent) window.logClientEvent(`⚠️ Print Queue: ${_queueEsc(failWords)}`, 'WARNING');
            }
            return null;
        })
        .finally(() => {
            _queueOpsOut = Math.max(0, _queueOpsOut - 1);
            if (_queueOpsOut === 0) _opsWaiters.splice(0).forEach((f) => f());
        });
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
