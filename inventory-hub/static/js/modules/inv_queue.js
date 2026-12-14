/* MODULE: PRINT QUEUE */
console.log("🚀 Loaded Module: QUEUE");

// Expose globally
try {
    window.labelQueue = JSON.parse(localStorage.getItem('fcc_label_queue')) || [];
} catch (e) {
    window.labelQueue = [];
}
let labelQueue = window.labelQueue;

// Modal Instances & Data
let clearConfirmModal = null;
let multiSpoolModal = null;
let multiSpoolData = []; // Store search results here

// The title bar's 🛒 Queue count, written only when it changes: the bar fits
// itself again whenever a button's text changes (titlebar_fit.js). Its word
// and brackets are spans of their own, which the bar drops to show "🛒 0"
// (Group 57.3; Settings -> Title bar buttons); its tooltip and accessible
// name always say the words. From the
// page's load it shows this browser's queue (Group 57 review, round 3): the
// button kept the page's "(0)" until the server's queue differed from this
// browser's, so a browser whose queue matched the server's read "(0)" with
// labels queued.
const _paintQueueCount = () => {
    const btn = document.getElementById('btn-queue-count');
    if (!btn) return;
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

window.updateQueueUI = () => {
    localStorage.setItem('fcc_label_queue', JSON.stringify(labelQueue));
    _paintQueueCount();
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
// key the queue window and the send use (_queueKey).
window.addToQueue = (item, opts) => {
    const say = !!(opts && opts.say);
    if (!item.type) item.type = 'spool';
    if (labelQueue.some(s => _queueKey(s) === _queueKey(item))) {
        if (say) {
            const name = _queueLabelName(item);
            showToast(`${name.charAt(0).toUpperCase()}${name.slice(1)}'s label is already in the print queue.`, 'info', 4000);
        }
        return false;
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
    if (say) showToast(`Added ${_queueLabelName(item)}'s label to the print queue.`, 'success', 4000);
    return true;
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
    (Array.isArray(items) ? items : []).forEach((given) => {
        if (!given || given.id == null) return;
        const item = Object.assign({}, given, { type: given.type || 'spool' });
        if (labelQueue.some(s => _queueKey(s) === _queueKey(item))) { already++; return; }
        labelQueue.push(item);
        added++;
        if (item.type === 'spool' || item.type === 'filament') flag.push({ id: item.id, type: item.type });
    });
    if (added) window.updateQueueUI();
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
    return `
        <li class="list-group-item bg-dark text-white border-secondary d-flex justify-content-between align-items-center fcc-queue-row"
            data-queue-key="${_queueEsc(_queueKey(item))}">
            <span class="d-flex align-items-center text-truncate">${swatch}<span class="me-2">${icon}</span>${idTag}<span class="fcc-queue-text text-truncate">${_queueEsc(text)}</span></span>
            <button class="btn btn-sm btn-outline-danger flex-shrink-0 ms-2" onclick="removeFromQueue(${index})" title="Remove from the queue">❌</button>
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
    list.innerHTML = labelQueue.map((item, index) => _queueRowHtml(item, index)).join('');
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

window.removeFromQueue = (index) => {
    labelQueue.splice(index, 1);
    _renderQueueList();
    window.updateQueueUI();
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
    _renderQueueList();
    window.updateQueueUI();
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
// wasn't FCC's answer). Its labels stay queued; with Overwrite off a send that did
// land and then is sent again would add them to the file twice, so the words say to
// look first.
const _noAnswerWords = (mode, overwrite) => {
    const noun = QUEUE_NOUNS[mode] || mode;
    const file = QUEUE_FILES[mode] || 'its file';
    return overwrite
        ? `FCC didn't answer, so it can't tell whether the ${noun} labels were written to ${file}. They stay in the queue: sending again writes the file again.`
        : `FCC didn't answer, so it can't tell whether the ${noun} labels were added to ${file}. They stay in the queue: look in ${file} before sending again, or they may be added twice.`;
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
        body: JSON.stringify({ ids: ids, mode: mode, clear_old: overwrite })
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
            let left;
            if (Array.isArray(res.written)) left = res.written.concat(gone.map(g => g.id));
            else left = res.success ? ids : [];
            left.forEach(id => leaving.add(_queueKey({ type: mode, id })));
            // res.msg names the file and every label that left unwritten; the server
            // logs each outcome itself.
            if (res.success && !gone.length && !(res.files || []).some(f => f && f.emptied === false)) {
                showToast(`✅ ${res.msg || `${QUEUE_NOUNS[mode] || mode} labels saved`}`, 'success', 4000);
            } else if (res.success) {
                showToast(`⚠️ ${res.msg}`, 'warning', 7000);
            } else {
                showToast(`❌ ${res.msg || 'The labels were not written.'}`, 'error', 7000);
            }
        });
        if (leaving.size) {
            for (let i = labelQueue.length - 1; i >= 0; i--) {
                if (leaving.has(_queueKey(labelQueue[i]))) labelQueue.splice(i, 1);
            }
            _renderQueueList();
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

/* --- PERSISTENCE LAYER ---
 *
 * L23 — without a suppression window the user-clear path lost a race:
 *   T-1.95s  loadQueue GET issued (server still has CR-CART-2)
 *   T+0      user clicks Clear → labelQueue=[], persistQueue POSTs []
 *   T+0.05s  the stale GET response arrives → labelQueue replaced with
 *            server's pre-clear payload → CR-CART-2 reappears.
 * Tracking the last-write timestamp lets loadQueue ignore any response
 * whose request was issued before the most recent local mutation.
 */
let lastPersistAt = 0;
const persistQueue = () => {
    lastPersistAt = Date.now();
    fetch('/api/state/queue', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ queue: labelQueue })
    }).catch(e => console.warn("Queue Save Failed", e));
};

let queueInitialLoad = true;
let _loadQueueInflight = false;
const loadQueue = () => {
    // In-flight guard (L28): loadQueue polls /api/state/queue every 2s — the
    // same socket-exhaustion vector as loadBuffer. A momentarily slow backend
    // could otherwise stack ticks until Chrome hit ERR_NO_BUFFER_SPACE. Skip a
    // tick while one is already outstanding; reset in .finally().
    if (_loadQueueInflight) return;
    _loadQueueInflight = true;
    const issuedAt = Date.now();
    fetch('/api/state/queue')
        .then(r => r.json())
        .then(data => {
            // Drop responses to requests that pre-date the most recent
            // local mutation — they reflect the server's old state and
            // would clobber the user's just-applied change.
            if (issuedAt < lastPersistAt) return;
            if (Array.isArray(data)) {
                const currentStr = JSON.stringify(labelQueue);
                const serverStr = JSON.stringify(data);

                if (currentStr !== serverStr) {
                    // [ALEX BUGFIX]: If the server restarted, it sets GLOBAL_QUEUE to `[]`.
                    // If this client holds a localStorage queue on initial load, re-seed the server!
                    if (queueInitialLoad && serverStr === '[]' && labelQueue.length > 0) {
                        persistQueue();
                    } else {
                        labelQueue.length = 0;
                        data.forEach(item => labelQueue.push(item));

                        _paintQueueCount();

                        if (modals.queueModal && document.getElementById('queueModal').classList.contains('show')) {
                            // Group 48.1: redraw, reading only labels new to the open window.
                            _renderQueueList();
                            _fetchQueueLive();
                        }
                    }
                }
                queueInitialLoad = false;
            }
        })
        .catch(e => console.warn("Queue Load Failed", e))
        .finally(() => { _loadQueueInflight = false; });
};

document.addEventListener('inventory:queue-updated', persistQueue);
setInterval(loadQueue, 2000);
document.addEventListener('DOMContentLoaded', loadQueue);