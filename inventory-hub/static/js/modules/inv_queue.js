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
// 🖨️ Print Location Label, and the QR under a location list's 🖨️ LABEL. With Settings →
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
    const last = _pressActedAt.get(key);
    if (last != null && now - last < _pressAgainMs(scan)) return;     // a double press, or a double read
    _pressActedAt.set(key, now);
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
            const words = (printing > 0 && rest > 0)
                ? `its print job prints ${printing === 1 ? '1 copy' : `${printing} copies`} now, and ${rest === 1 ? '1 more waits' : `${rest} more wait`} in the print queue for after it.`
                : `it prints ${data.copies} copies now.`;
            showToast(`Added another copy of ${name}'s label: ${words}`, 'success', printing > 0 ? 7000 : 4000);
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
    if (flag.length) {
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
    }
    return { added, already };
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

const _queueRowHtml = (item, index) => {
    const type = item.type || 'spool';
    let swatch = '';
    let text;
    if (type === 'location') {
        const row = (typeof state !== 'undefined' && Array.isArray(state.allLocations) ? state.allLocations : [])
            .find(l => String(l.LocationID || '').toUpperCase() === String(item.id).toUpperCase());
        const name = row && row.Name && String(row.Name).toUpperCase() !== String(item.id).toUpperCase() ? row.Name : '';
        text = `${item.id}${name ? ` — ${name}` : ''}`;
    } else {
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
    }
    const icon = type === 'filament' ? '🧬' : (type === 'location' ? '📍' : '🧵');
    const idTag = type === 'location' ? '' : `<span class="text-info fw-bold me-2">#${_queueEsc(item.id)}</span>`;
    const n = _queueCopies(item);
    const name = _queueLabelName(item);
    // Group 70b.6: − and + set how many of this label print (FCC's printing and 📄 Send alike).
    const copies = `<span class="fcc-queue-copies d-inline-flex align-items-center flex-shrink-0 ms-2" role="group"
                aria-label="${_queueEsc(`Copies of ${name}'s label`)}">
                <button type="button" class="btn btn-sm btn-outline-light fcc-queue-copy" data-queue-copies="-1"
                    onclick="queueCopiesStep(this, -1)" title="One copy fewer"
                    aria-label="${_queueEsc(`One copy fewer of ${name}'s label`)}"${n <= 1 ? ' disabled' : ''}>−</button>
                <span class="fcc-queue-copy-n" title="${_queueEsc(`${n === 1 ? '1 copy' : `${n} copies`} of this label`)}">×${n}</span>
                <button type="button" class="btn btn-sm btn-outline-light fcc-queue-copy" data-queue-copies="1"
                    onclick="queueCopiesStep(this, 1)" title="One more copy"
                    aria-label="${_queueEsc(`One more copy of ${name}'s label`)}"${n >= QUEUE_MAX_COPIES ? ' disabled' : ''}>+</button>
            </span>`;
    return `
        <li class="list-group-item bg-dark text-white border-secondary d-flex justify-content-between align-items-center fcc-queue-row"
            data-queue-key="${_queueEsc(_queueKey(item))}">
            <span class="d-flex align-items-center text-truncate">${swatch}<span class="me-2">${icon}</span>${idTag}<span class="fcc-queue-text text-truncate">${_queueEsc(text)}</span></span>
            <span class="d-flex align-items-center flex-shrink-0">${copies}
            <button class="btn btn-sm btn-outline-danger flex-shrink-0 ms-2" onclick="removeFromQueue(${index}, this)" title="Remove from the queue">❌</button></span>
        </li>`;
};

// Draws the list from what is known now (no reads).
const _renderQueueList = () => {
    const list = document.getElementById('queue-list-items');
    const emptyMsg = document.getElementById('queue-empty-msg');
    if (!list) return;
    if (labelQueue.length === 0) {
        list.innerHTML = "";
        if (emptyMsg) emptyMsg.style.display = 'block';
        return;
    }
    if (emptyMsg) emptyMsg.style.display = 'none';
    // The keyboard stays on the same row's − or + through a redraw (a copies step draws
    // the list again).
    const a = document.activeElement;
    const keep = a && list.contains(a) && a.dataset && a.dataset.queueCopies
        ? { key: a.closest('[data-queue-key]') && a.closest('[data-queue-key]').getAttribute('data-queue-key'),
            step: a.dataset.queueCopies } : null;
    list.innerHTML = labelQueue.map((item, index) => _queueRowHtml(item, index)).join('');
    if (keep && keep.key) {
        const row = Array.from(list.querySelectorAll('[data-queue-key]')).find(r => r.getAttribute('data-queue-key') === keep.key);
        let btn = row && row.querySelector(`[data-queue-copies="${keep.step}"]`);
        // A step that reached the end disables its button: the keyboard goes to the other one.
        if (btn && btn.disabled) btn = row.querySelector(`[data-queue-copies="${keep.step === '1' ? '-1' : '1'}"]`);
        if (btn) { try { btn.focus({ preventScroll: true }); } catch (e) { /* noop */ } }
    }
};

// Group 70b.6: one copy more or fewer of a queued label (its row's − and +), as FCC
// keeps it. The page shows the new count at once, and FCC's answer is its queue.
window.queueCopiesStep = (btn, step) => {
    const row = btn && btn.closest ? btn.closest('[data-queue-key]') : null;
    const key = row ? row.getAttribute('data-queue-key') : null;
    const item = key == null ? null : labelQueue.find(i => _queueKey(i) === key);
    if (!item) return;
    const n = Math.max(1, Math.min(QUEUE_MAX_COPIES, _queueCopies(item) + (step < 0 ? -1 : 1)));
    if (n === _queueCopies(item)) return;
    if (n > 1) item.copies = n; else delete item.copies;
    window.updateQueueUI();
    _queueOp('/api/state/queue/copies', { key, copies: n },
        `FCC didn't answer, so ${_queueLabelName(item)}'s copies may not have changed. Check the 🛒 Queue.`)
        .then((data) => {
            if (data && data.success === false && data.msg) showToast(data.msg, 'warning', 7000);
        });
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
    // the last open shows); redraws while it is open read only what is new.
    _queueLive.clear();
    _renderQueueList();
    _fetchQueueLive();
    if (modals.queueModal) modals.queueModal.show();
};

// ❌ takes its row's label off (by the row's key: the list may have changed since it
// was drawn). The list is drawn again at once, so the next row's ❌ comes under the
// pointer, and the second press of a double click reaches nothing (Group 70's review,
// critic-1: it took that next label off too, unasked).
window.removeFromQueue = (index, btn) => {
    const row = btn && btn.closest ? btn.closest('[data-queue-key]') : null;
    const key = row ? row.getAttribute('data-queue-key') : (labelQueue[index] ? _queueKey(labelQueue[index]) : null);
    const at = key == null ? -1 : labelQueue.findIndex(i => _queueKey(i) === key);
    if (at < 0) return;
    if (window.fccShieldNextPress) window.fccShieldNextPress();
    labelQueue.splice(at, 1);
    window.updateQueueUI();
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
const _queueItem = (item) => ({ id: item.id, type: item.type || 'spool', display: item.display == null ? '' : String(item.display) });

const _parseQueueRev = (rev) => {
    const m = /^(.*):(\d+)$/.exec(String(rev == null ? '' : rev));
    return m ? { boot: m[1], n: Number(m[2]) } : null;
};

// Take FCC's queue as this page's, unless the answer is older than one taken already.
const _adoptQueue = (items, revText) => {
    const rev = _parseQueueRev(revText);
    if (rev && _queueRev && rev.boot === _queueRev.boot && rev.n < _queueRev.n) return false;
    if (rev) _queueRev = rev;
    const firstRead = !_queueRead;
    _queueRead = true;
    if (JSON.stringify(labelQueue) !== JSON.stringify(items)) {
        labelQueue.length = 0;
        items.forEach(item => labelQueue.push(item));
        window.updateQueueUI();
    } else if (firstRead) {
        _paintQueueCount();
    }
    return true;
};

// One change, sent to FCC. Its answer is FCC's queue as it is now. No answer leaves
// the page's own change on screen until the next poll reads FCC's, and says so.
const _queueOp = (path, body, failWords) => {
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
            if (data && Array.isArray(data.queue)) _adoptQueue(data.queue, data.rev);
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
        })
        .catch(e => console.warn("Queue Load Failed", e))
        .finally(() => { _loadQueueInflight = false; });
};

setInterval(loadQueue, 2000);
// The first read as the page loads, so the count shows FCC's queue at once.
setTimeout(loadQueue, 0);
