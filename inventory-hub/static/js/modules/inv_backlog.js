/* MODULE: MISSING LABELS BACKLOG */
console.log("🚀 Loaded Module: MISSING LABELS BACKLOG");

window.openBacklogModal = () => {
    modals.backlogModal.show();
    window.fetchBacklog();
};

let lastBacklogHash = "";
// Group 70's review (r3-1): each list read is numbered, and only the newest one sent is
// drawn. Two reads could land the other way round (a dropdown put back after a scan
// read twice), and the older one, drawn last, showed the list the scan's way under the
// dropdown that had been put back.
let _backlogSeq = 0;
// Group 52.1a: set once a heartbeat has delivered the count (label_backlog).
let _backlogCountFed = false;
// The count the button shows, once one is known.
let _backlogCount = null;

// Why a count is stale, in the ⚠️ Low stock count's words (inv_stock.js).
const _BACKLOG_WHY = {
    spoolman: "Spoolman didn't answer just now",
    fcc: "FCC couldn't count them just now",
    unreachable: "FCC didn't answer just now",
};

// The button: "🏷️ Backlog (53)", its word and brackets spans of their own, which
// the title bar drops to show "🏷️ 53" (Group 57.3; Settings -> Title bar
// buttons). Its tooltip and accessible name always say the words. A count a
// later read couldn't refresh keeps
// its number with a "?" after it (drawn in the button's padding, taking no
// room) and a dashed border, as the ⚠️ Low stock count does (global.css; Group
// 57 review, round 2: on the same failed read one looked fresh, the other
// stale); "(?)" before any count, never a 0 (Group 52's rule). Its text is
// written only when it changed: the title bar fits itself again whenever a
// button's text changes (titlebar_fit.js), and the same count rewritten on
// every tick refitted it from scratch every 5 s.
const _paintBacklogCount = (why) => {
    const btn = document.getElementById('btn-backlog-count');
    if (!btn) return;
    const known = typeof _backlogCount === 'number';
    const n = known ? String(_backlogCount) : '?';
    const stale = known && !!why;
    const key = `${n}${stale ? '?' : ''}`;
    if (btn.dataset.countShown !== key) {
        btn.dataset.countShown = key;
        btn.innerHTML = '🏷️<span class="fcc-tb-word"> Backlog</span> <span class="fcc-count-num"><span class="fcc-tb-paren">('
            + `</span>${n}<span class="fcc-tb-paren">)</span>${stale ? '<span class="fcc-stale-mark">?</span>' : ''}</span>`;
    }
    btn.dataset.read = why ? 'failed' : 'ok';
    if (why) {
        const said = _BACKLOG_WHY[why] || _BACKLOG_WHY.fcc;
        const words = known ? `Backlog (${n})?, the last count (${said}). Opens the label backlog.`
            : `Backlog (?), no count yet (${said}). Opens the label backlog.`;
        btn.title = words;
        btn.setAttribute('aria-label', words);
    } else {
        const words = known ? `Backlog (${n}). Opens the label backlog.` : 'Backlog: no count yet. Opens the label backlog.';
        btn.title = words;
        btn.setAttribute('aria-label', words);
    }
};

// The count's two sources, the heartbeat and the backlog window's own read, are
// kept in order by when each read was sent, as the ⚠️ Low stock count's are
// (inv_stock.js's _answer; Group 57 review, round 4: whichever landed last
// painted, so an older failed tick marked the window's newer count stale, and
// an older read cleared a newer failure). On the page's own clock, as the
// heartbeat stamps its sends (inv_core.js).
const _backlogNow = () => (typeof performance !== 'undefined' && performance && typeof performance.now === 'function'
    ? performance.now() : Date.now());
let _backlogCountAt = -Infinity;   // when the read behind the count shown was sent
let _backlogTriedAt = -Infinity;   // when the newest read, good or not, was sent
let _backlogWhy = null;            // why that read had no count (a key of _BACKLOG_WHY), or null

// A read sent at `at` answered `count` (a number), or none and `why`: its
// count is taken only when it is newer than the one shown, and its success or
// failure counts only when it is the newest read sent. Returns whether it took
// the count.
const _backlogAnswer = (at, count, why) => {
    const took = typeof count === 'number' && at >= _backlogCountAt;
    if (took) { _backlogCount = count; _backlogCountAt = at; }
    if (at >= _backlogTriedAt) {
        _backlogTriedAt = at;
        _backlogWhy = typeof count === 'number' ? null : (why || 'fcc');
    }
    _paintBacklogCount(_backlogWhy);
    return took;
};

// Group 52.1a: the dashboard heartbeat counts the backlog in its label_backlog
// section (from the tick's own spool-list read plus one filament read), so the
// button no longer re-reads Spoolman's whole spool and filament lists every 5 s.
// A section that couldn't read Spoolman (read_ok false) keeps the count shown,
// marked stale, and so does a heartbeat FCC didn't answer at all ({read_ok:
// false, unreachable: true}, inv_core.js; round 3). `opts.sentAt`: when that
// heartbeat was sent (_backlogNow's clock); without it, now. Returns whether it
// painted a count.
window._renderBacklogCount = (sec, opts) => {
    if (!sec || typeof sec !== 'object') return false;
    const at = opts && Number.isFinite(opts.sentAt) ? opts.sentAt : _backlogNow();
    if (sec.read_ok === true && typeof sec.count === 'number') {
        _backlogCountFed = true;
        return _backlogAnswer(at, sec.count, null);
    }
    _backlogAnswer(at, null, sec.unreachable ? 'unreachable'
        : (sec.read_ok === false && sec.read_error && !sec.error ? 'spoolman' : 'fcc'));
    return false;
};

// Group 52.1a: a refresh that fails while the list shows rows keeps them and
// says so above the list. Replacing the rows with the error left it stuck: the
// next good answer matched lastBacklogHash and never redrew the list. Same look
// as the Location Manager's "Spoolman didn't answer" notice.
const _backlogNotice = (msg) => {
    const list = document.getElementById('backlog-list');
    let el = document.getElementById('backlog-read-notice');
    if (!el && msg && list && list.parentNode) {
        el = document.createElement('div');
        el.id = 'backlog-read-notice';
        el.setAttribute('role', 'status');
        el.setAttribute('aria-live', 'polite');
        el.style.cssText = 'background:#2b2200; color:#ffd54a; border:1px solid #ffd54a;'
            + ' border-radius:6px; padding:8px 12px; margin-bottom:10px; font-weight:bold;';
        list.parentNode.insertBefore(el, list);
    }
    if (!el) return;
    el.textContent = msg ? `⚠️ ${msg}` : '';
    el.style.display = msg ? 'block' : 'none';
};
const _backlogReadFailed = (msg) => {
    if (lastBacklogHash) {
        _backlogNotice(`${msg} Showing the last list; it tries again every few seconds.`);
        return;
    }
    const list = document.getElementById('backlog-list');
    if (!list) return;
    // Text, not HTML: the message carries Spoolman's own words.
    const div = document.createElement('div');
    div.className = 'text-danger p-3';
    div.textContent = msg;
    list.innerHTML = '';
    list.appendChild(div);
};

// Helper to safely stack from the Backlog modal to a Detail modal
window.openBacklogDetail = (id, isSpool) => {
    if (isSpool) openSpoolDetails(id);
    else openFilamentDetails(id);
};

window.fetchBacklog = () => {
    const filter = document.getElementById('backlog-filter').value;
    const sort = document.getElementById('backlog-sort').value;
    const list = document.getElementById('backlog-list');

    // Auto-show a loading message ONLY if the list is completely empty
    if (list.innerHTML.trim() === '') {
        list.innerHTML = `<div class="text-center text-light p-3">Loading backlog...</div>`;
    }

    // The button's count is the whole backlog: a list filtered to spools or
    // to filaments says nothing about it (round 4: it set the count to what the
    // filter showed). A failed read of any of them marks it stale, though: it
    // is the newest read sent, and Spoolman didn't answer it (the route reads
    // nothing else).
    const sentAt = _backlogNow();
    const whole = filter === 'all';
    const seq = ++_backlogSeq;
    fetch(`/api/print_queue/pending?filter=${filter}&sort=${sort}`)
        .then(r => r.json())
        .then(data => {
            if (!data.success) {
                _backlogAnswer(sentAt, null, 'spoolman');
                if (seq === _backlogSeq) _backlogReadFailed(`Error loading backlog: ${data.msg}`);
                return;
            }
            const items = data.items;
            if (whole) _backlogAnswer(sentAt, items.length, null);
            if (seq !== _backlogSeq) return;     // a newer read is out: it draws the list
            _backlogNotice('');

            // --- HASH COMPARISON TO PREVENT UI WIGGLE ---
            const newHash = JSON.stringify(items);
            if (lastBacklogHash === newHash) return; // Data is identical, stop here.

            lastBacklogHash = newHash;
            // --------------------------------------------

            if (items.length === 0) {
                list.innerHTML = `<div class="text-center text-success p-3">All labels printed!</div>`;
                const selectAll = document.getElementById('backlog-select-all');
                if (selectAll) selectAll.checked = false;
                window.updateBacklogQueueBtn();
                return;
            }

            // --- Capture currently checked items before wipe ---
            const checkedIds = new Set();
            document.querySelectorAll('.backlog-chk:checked').forEach(chk => {
                checkedIds.add(`${chk.getAttribute('data-type')}-${chk.value}`);
            });

            let html = '';
            items.forEach(item => {
                const isSpool = item.type === 'spool';
                const f = isSpool ? item.filament : item;
                const icon = isSpool ? '🧵' : '🧬';

                // Color and Name Fallbacks
                const material = f?.material || '';
                const brand = f?.vendor?.name || 'Unknown';
                const colorOrName = f?.name || f?.color_name || f?.extra?.original_color || 'Unknown';
                const name = `${material} - ${colorOrName}`.trim();
                // Group 70.4 (c): Spoolman's names are free text, and these went into
                // the row's HTML raw: a name holding markup ("Robin's <Egg> & Blue")
                // made real elements and lost its words. Escaped where they are put
                // in; the browser decodes data-display when Queue Selected reads it,
                // so the queue gets the whole name (and escapes it as it draws it).
                const labelHtml = window.escHtml(`${brand} - ${name}`);
                const date = item.registered ? new Date(item.registered).toLocaleDateString() : 'Unknown Date';

                // Color Logic Matching inv_details.js Priority
                const rawColor = f?.multi_color_hexes || f?.color_hex || f?.extra?.multi_color_hexes || f?.extra?.color_hex || "333";
                const direction = f?.multi_color_direction || f?.extra?.multi_color_direction || "longitudinal";
                const styles = getFilamentStyle(rawColor, direction);

                const typeIdKey = `${item.type}-${item.id}`;
                const isCheckedAttr = checkedIds.has(typeIdKey) ? 'checked' : '';

                // Safely close the backlog modal instantly to avoid z-index blocking the new modal
                const modalTarget = isSpool ? 'openSpoolDetails' : 'openFilamentDetails';

                html += `
                <div class="cham-card mb-2 backlog-row w-100" id="backlog-item-${item.id}-${item.type}" style="background: ${styles.frame};">
                    <div class="cham-body d-flex justify-content-between align-items-center w-100 p-2" style="background: ${styles.inner}; border-radius: 8px; min-height: 75px;">
                        
                        <div class="d-flex align-items-center flex-grow-1" style="min-width: 0;">
                            <input class="form-check-input mx-3 bg-dark shadow-sm border-secondary backlog-chk flex-shrink-0" style="transform: scale(1.5); cursor: pointer;" type="checkbox" value="${item.id}" data-type="${item.type}" data-display="${labelHtml}" onchange="window.updateBacklogQueueBtn()" ${isCheckedAttr}>
                            
                            <div class="d-flex align-items-center cursor-pointer flex-grow-1 text-truncate" onclick="window.openBacklogDetail(${item.id}, ${isSpool})" style="padding-left: 5px;">
                                <div class="rounded-circle flex-shrink-0 me-3 shadow" style="min-width: 32px; height: 32px; background: ${styles.frame}; box-shadow: ${styles.border ? 'inset 0 0 0 2px #555' : 'none'}; border: 2px solid rgba(255,255,255,0.2);"></div>
                                
                                <div class="cham-text-group d-flex flex-column align-items-start text-truncate w-100">
                                    <div class="d-flex align-items-center text-truncate w-100">
                                        
                                        <!-- Sharp Custom ID Badge -->
                                        <div class="px-2 py-1 rounded border border-secondary d-flex justify-content-center align-items-center shadow-sm flex-shrink-0 me-2" style="background: rgba(0,0,0,0.85); min-width: 105px; height: 28px;">
                                            <span style="font-size: 1.1rem; line-height: 1; margin-right: 5px;">${icon}</span>
                                            <span style="font-weight: 800; font-size: 0.85rem; color: ${isSpool ? '#4da6ff' : '#20c997'}; letter-spacing: 0.5px;">${isSpool ? 'SPOOL' : 'FILAM'}</span>
                                            <span class="ms-1 text-white" style="font-weight: 800; font-size: 0.85rem;">#${item.id}</span>
                                        </div>

                                        <div class="text-white mt-1" style="font-size:0.85rem; background: rgba(0,0,0,0.7); padding: 2px 8px; border-radius: 4px; display: inline-block;">
                                            <span style="color:#aaa;">Added:</span> <strong style="color:#ccc;">${date}</strong>
                                        </div>
                                    </div>
                                    <div class="cham-text text-white text-truncate mt-1 w-100 text-pop" title="${labelHtml}" style="font-weight: 800; font-size: 1.15rem; line-height: 1.2;">
                                        ${labelHtml}
                                    </div>
                                </div>
                            </div>
                        </div>

                        <div class="ms-2 me-3 flex-shrink-0" style="min-width: 140px; text-align: right;">
                            <button class="btn btn-success shadow-sm w-100" style="font-weight: bold; border: 1px solid rgba(255,255,255,0.2);" onclick="window.markPrinted(${item.id}, '${item.type}')">
                                ✔️ Mark Printed
                            </button>
                        </div>
                    </div>
                </div>`;
            });
            list.innerHTML = html;
            window.updateBacklogQueueBtn();
        }, (e) => {
            // No answer from FCC (no connection, or a page that isn't JSON). A
            // throw while drawing the list above is not this: the count was
            // taken already, and it is only reported below.
            _backlogAnswer(sentAt, null, 'unreachable');
            throw e;
        })
        .catch(e => {
            console.error(e);
            if (seq === _backlogSeq) _backlogReadFailed('Connection error fetching backlog.');
        });
};

window.toggleBacklogSelectAll = () => {
    const isChecked = document.getElementById('backlog-select-all').checked;
    document.querySelectorAll('.backlog-chk').forEach(chk => chk.checked = isChecked);
    window.updateBacklogQueueBtn();
};

window.updateBacklogQueueBtn = () => {
    const count = document.querySelectorAll('.backlog-chk:checked').length;
    const btn = document.getElementById('btn-backlog-queue-selected');
    if (btn) {
        btn.innerHTML = `🖨️ Queue Selected (${count})`;
        if (count > 0) btn.classList.remove('disabled');
        else btn.classList.add('disabled');
    }

    // Auto-uncheck "Select All" if not everything is checked
    const total = document.querySelectorAll('.backlog-chk').length;
    const selectAllChx = document.getElementById('backlog-select-all');
    if (selectAllChx) {
        if (count === 0 || count < total) selectAllChx.checked = false;
        if (count === total && total > 0) selectAllChx.checked = true;
    }
};

window.queueSelectedBacklog = () => {
    const checked = document.querySelectorAll('.backlog-chk:checked');
    if (checked.length === 0) return;

    // Every checked label in one go (Group 70.4 f): one flag request for them all,
    // and these rows are flagged already, so the server writes nothing for them.
    const items = Array.from(checked).map(chk => ({
        id: parseInt(chk.value),
        type: chk.getAttribute('data-type'),
        display: chk.getAttribute('data-display'),
    }));
    const { added, already } = window.addManyToQueue(items);

    // Uncheck everything
    document.querySelectorAll('.backlog-chk').forEach(c => c.checked = false);
    document.getElementById('backlog-select-all').checked = false;
    window.updateBacklogQueueBtn();

    window.queueSummaryToast(added, already, 'label');
};

window.markPrinted = (id, type) => {
    setProcessing(true);
    fetch('/api/print_queue/mark_printed', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: id, type: type })
    })
        .then(r => r.json())
        .then(data => {
            setProcessing(false);
            if (data.success) {
                showToast(`Marked ${type} #${id} as printed`, "success");
                window.fetchBacklog(); // Refresh list
            } else {
                // Spoolman error body now arrives in data.msg/data.error;
                // 7s duration so blind-scanning failures don't slip past
                // (CLAUDE.md convention).
                showToast(data.msg || data.error || "Error", "error", 7000);
            }
        })
        .catch(e => {
            setProcessing(false);
            showToast("Connection Error", "error", 7000);
            console.error(e);
        });
};

// Group 70.4 (d): a scan's letters on the Backlog's Type or Sort dropdown. The window
// is kept open while each new label is scanned on (its help asks for that), and the
// scan accumulator skips only text fields, so with the keyboard on a dropdown a scan's
// letters moved it by the browser's typeahead ("ID:57" set Sort to "ID Descending",
// "FIL:12" Type to "Filaments Only"), and the list was read again that way. Group 61's
// rule for the location editor's dropdowns, through the same helpers
// (window.fccSelectScan, inv_core.js): the keys typed on the focused dropdown are
// noted, each with its value before it. At the Enter they are a scan when they hold a
// ':' or '/' (no typeahead produces one), end in a burst, or jump to none of its
// options; the dropdown then goes back to what it held before the scan's own first key,
// with one toast, and the scan goes out without a person's jump just before it glued in
// front. That is decided at the Enter, with every key in: before it, a slow scanner's
// first letters look like a person's jump. From a ':' or a '/' on (no typeahead
// produces one), the keys move the dropdown no more (the scan accumulator still reads
// them: a prevented key is still its key). A person's jump and Enter stay a person's:
// that Enter is kept from the accumulator, which would read the letters as a scan
// ("Unknown code").
//
// Group 70's review: a burst is judged at the Enter, with the Enter's time, as the
// location editor judges it (r3-2: three keys inside 150 ms were marked a scan as they
// came, so a fast person's "spo" and Enter was put back, toasted and sent as a scan).
// An Enter on a dropdown with no keys typed on it is the accumulator's only when it is
// a scan (a scanner's burst, or a buffer that reads as one); a person's Enter after an
// arrow or a held key is kept from it (r3-3: it sent the person's letters as a scan).
// And the list isn't read for a change those keys make until they are judged (r3-1): a
// scan's letters read the list their way and back, and the filtered read dropped the
// ticks of the rows it left out. A person's pick is read once it is judged: at their
// Enter, at a key that ends the run (an arrow, Tab), when the dropdown loses the
// keyboard, or 2 s after their last key.
const BACKLOG_SELECT_NAMES = { 'backlog-filter': 'Type', 'backlog-sort': 'Sort' };
const _installBacklogSelectGuard = () => {
    const modal = document.getElementById('backlogModal');
    if (!modal || modal._fccSelectGuard) return;
    modal._fccSelectGuard = true;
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
        waiting = null;
        window.fetchBacklog();
    };
    const dropWait = () => {
        if (waitTimer) { clearTimeout(waitTimer); waitTimer = null; }
        waiting = null;
    };
    const endRun = () => { run = null; readNow(); };
    const scanState = () => ((typeof state !== 'undefined') ? state : window.state) || null;
    // Before the dropdown's own onchange (fetchBacklog): a change made by keys not judged
    // yet reads nothing now.
    modal.addEventListener('change', (e) => {
        const sel = e.target;
        if (!run || run.el !== sel || !sel || !BACKLOG_SELECT_NAMES[sel.id]) return;
        e.stopImmediatePropagation();
        waiting = sel;
        if (waitTimer) clearTimeout(waitTimer);
        waitTimer = setTimeout(endRun, RESET_MS);
    }, true);
    modal.addEventListener('focusout', (e) => {
        if (run && e.target === run.el) endRun();
    });
    modal.addEventListener('keydown', (e) => {
        const sel = e.target;
        const S = window.fccSelectScan;
        if (!S || !sel || sel.tagName !== 'SELECT' || !BACKLOG_SELECT_NAMES[sel.id] || e.isComposing) return;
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
                if (S.putBack(sel, keys[from].before, BACKLOG_SELECT_NAMES[sel.id])) dropWait();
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
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _installBacklogSelectGuard);
} else {
    _installBacklogSelectGuard();
}

// Initial count: the first heartbeat (100 ms after load) brings it. Fetch it here
// only if no heartbeat has by then (Group 52.1a; it used to fetch the whole
// backlog 1.5 s after every load, two more whole-list reads).
const BACKLOG_COUNT_FALLBACK_MS = 10000;
document.addEventListener('DOMContentLoaded', () => {
    setTimeout(() => { if (!_backlogCountFed) window.fetchBacklog(); }, BACKLOG_COUNT_FALLBACK_MS);
});
// Refresh the open backlog when a new pulse comes through.
document.addEventListener('inventory:sync-pulse', () => {
    // We do NOT call window.fetchBacklog() here blindly, to prevent wiping out UI selections.
    // The open window refreshes its list (fetchBacklog keeps checked boxes).
    const modal = document.getElementById('backlogModal');
    if (modal && modal.classList.contains('show')) {
        window.fetchBacklog();
    }
    // Group 52.1a: with the window closed there is nothing to fetch. The count
    // comes with the heartbeat (window._renderBacklogCount); a pulse from
    // anything else (a scan, an eject, a save) is answered by the next tick, at
    // most 5 s later while you're active, instead of re-reading Spoolman's whole
    // spool and filament lists for every one of them.
});

// Group 69.6a: the 🏷️ Flag #57 again button (its words name what it flags, Group 69's
// review, C4) on the Activity Log line a label read
// writes when it cleared a "needs a new label" flag (routes_scan._label_cleared_words;
// Derek, 2026-12-09: keep the rule, say so, and give a way back). The line holds the
// button itself (the audit report's 📝 pattern), so it is in #live-logs and in the
// 📡 pill's list alike: one delegated click posts /api/print_queue/set_flag
// {id, type, say: true}, which flags the label again and writes its own line, and
// toasts the answer's words, which the pill's list also shows on its own line (its
// overlay covers the toast layer). A press while one is out for that record asks
// nothing, and neither does the second click of a double click (`detail` 2), nor a press
// under 700 ms after the last one for that record: a key's click carries no `detail`, and
// the answer is back in a moment, so the second press of a double Enter or Space flagged
// it again (Claude's check of the group, 2026-12-10). A real
// <button>: a person's Enter or Space presses it by the scan accumulator's rules
// (personMayPress). The click is window.fccReflagClick, so a hermetic harness can
// press it (tests/test_label_scan_says_69_6a_js.py).
(() => {
    const out = new Set();
    const pressedAt = new Map();     // the last press for each record: a double press asks once
    const say = (msg, ok, fromPill) => {
        showToast(msg, ok ? 'success' : 'warning', ok ? 4000 : 7000);
        if (fromPill && typeof window.logPillNotice === 'function') window.logPillNotice(msg);
    };
    window.fccReflagClick = (e) => {
        const t = e.target && e.target.closest ? e.target : null;
        const btn = t ? t.closest('.fcc-reflag-btn') : null;
        if (!btn || !btn.closest('#live-logs, #fcc-log-pill-overlay')) return;
        e.preventDefault();
        if (e.detail > 1) return;
        const type = btn.getAttribute('data-reflag-type') === 'filament' ? 'filament' : 'spool';
        const id = parseInt(btn.getAttribute('data-reflag-id'), 10);
        const key = `${type}:${id}`;
        if (!Number.isFinite(id) || out.has(key)) return;
        const now = Date.now();
        if (now - (pressedAt.get(key) || 0) < 700) return;
        pressedAt.set(key, now);
        out.add(key);
        const fromPill = !!btn.closest('#fcc-log-pill-overlay');
        if (fromPill && typeof window.logPillNotice === 'function') window.logPillNotice('');
        const noun = type === 'filament' ? 'Filament' : 'Spool';
        const button = type === 'filament' ? `Flag filament #${id} again` : `Flag #${id} again`;
        // The record's own time (the check of Group 69's review fixes, L7): Spoolman gives
        // a deleted highest id to the next record made, and the server flags nothing on a
        // record of this number registered at another time.
        const registered = btn.getAttribute('data-reflag-registered');
        const body = { id, type, say: true };
        if (registered) body.registered = registered;
        (window.fetchT || fetch)('/api/print_queue/set_flag', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
        })
            .then((r) => r.json())
            .then((res) => {
                if (res && res.success) say(String(res.msg || `${noun} #${id} needs a new label again.`), true, fromPill);
                // Group 69's review (C6): an answer that was lost may have landed: its words alone,
                // as a newer record's of this number (L7) are.
                else if (res && (res.unsure || res.newer) && res.msg) say(String(res.msg), false, fromPill);
                else say(`Couldn't flag ${noun} #${id} for a new label again: `
                    + String((res && res.msg) || 'FCC gave no reason.'), false, fromPill);
            }, () => say(`FCC didn't answer, so ${noun} #${id} may not be flagged for a new label again. `
                + `Press 🏷️ ${button} in a moment.`, false, fromPill))
            .catch((err) => console.error(err))
            .finally(() => out.delete(key));
    };
    document.addEventListener('click', (e) => window.fccReflagClick(e));
})();
