/* MODULE: BULK WEIGH-OUT */
console.log("⚖️ Loaded Module: BULK WEIGH-OUT");

let processedWeighIds = new Set();

// Phase 2 (Group 12): modal-level weigh-out mode. Defaults to 'net' so the
// historical "input is remaining filament weight" UX is preserved. Switching
// to gross / additive / set_used routes the row's input through
// computeUsedWeight() with the spool's resolved cascade (initial / used /
// empty_spool_weight). Stored on window so the unit-test harness can inspect.
window.weighOutMode = 'net';

// Per-spool details cache populated on modal open and on buffer-updated.
// Keyed by spool id. Each entry: { initial, used, empty, cascade, context, fetchedAt }.
const weighOutDetailsCache = new Map();
const MODE_HINTS = {
    gross: 'left = what the scale says − the empty spool',
    net: 'left = your number',
    additive: 'used = used so far + your number',
    set_used: 'used = your number',
};
const MODE_PLACEHOLDERS = {
    gross: 'scale w/ spool',
    net: 'remaining',
    additive: '+25 / -10',
    set_used: 'used',
};
// Every box is a text box, with a number pad on a phone where the mode takes a
// plain reading (Group 57 review, round 8). A number box reads "645." as 645
// and can't say what was typed, so a redraw between the '.' and the next digit
// saved 6455 (in Set Used the spool read empty and was archived), and it kept
// only the digits of "0.645kg" or "6,45". A text box keeps what was typed, and
// a reading is read strictly (window.parseGramsReading): anything but grams is
// refused.
const MODE_INPUT_MODES = {
    gross: 'decimal',
    net: 'decimal',
    additive: 'text',
    set_used: 'decimal',
};

// A spool's net capacity by the server's rule (spoolman_api.effective_initial_weight):
// its own initial weight unless it has none (null), else its filament's net weight
// (Group 63 review, K38: an own 0 read as the filament's 1000 g here, and every save
// was refused as "changed since", the server reading 0).
const capacityOf = (d) => {
    const own = d ? d.initial_weight : null;
    if (own !== null && own !== undefined && own !== '' && Number.isFinite(Number(own))) return Number(own);
    return Number(d && d.filament && d.filament.weight) || 0;
};
// A spool whose own total is 0 g can't be weighed until it has one: in words.
const zeroTotalWords = (id) => `#${id}'s total weight is 0 g in Spoolman: set its total in Edit Spool first, then weigh it`;
// Group 65.3 (weigh-in drift, step 1): what a weigh save did, posted as `weigh` beside
// `id` and `updates`: where from, the mode, the reading and the empty-spool weight as
// numbers (null when the mode has none, or a figure isn't a number of at least 0),
// and whether the empty weight was skipped. The server words the Activity Log line
// from it ("⚖️ Weighed …" or "✏️ Weight edited by hand …") and ignores one it can't read.
const weighFacts = (source, mode, reading, tare, tareSkipped) => {
    const g = (v) => (v === null || v === undefined || v === '' || !Number.isFinite(Number(v)) || Number(v) < 0)
        ? null : Number(v);
    return { source, mode, reading: g(reading), tare: g(tare), tare_skipped: tareSkipped === true };
};
const ownTotalIsZero = (d) => !!d && d.initial_weight !== null && d.initial_weight !== undefined
    && d.initial_weight !== '' && Number(d.initial_weight) === 0;

// With a timeout (Group 57 review, round 10): a save waits on this read with
// its row disabled, and a read that never answered kept it so.
const fetchSpoolDetails = (id) => {
    const url = `/api/spool_details?id=${id}`;
    return (window.fetchT ? window.fetchT(url, {}, 10000) : fetch(url))
        .then((r) => r.json())
        .then((d) => {
            if (!d || !d.id) return null;
            const cascade = {
                spoolWt: d.spool_weight,
                filamentWt: d.filament?.spool_weight,
                vendor: d.filament?.vendor,
            };
            const { value: empty } = window.resolveEmptySpoolWeightSource(cascade);
            const entry = {
                initial: capacityOf(d),
                zeroTotal: ownTotalIsZero(d),
                used: Number(d.used_weight) || 0,
                // Group 54.7: a spool archived before its save stays archived
                // at 0 g with the switch off, so it isn't "kept in stock".
                archived: d.archived === true,
                empty,
                cascade,
                context: {
                    vendor: d.filament?.vendor?.name || '',
                    material: d.filament?.material || '',
                    color: d.filament?.name || '',
                    color_hex: d.filament?.color_hex || d.color_hex || null,
                },
                fetchedAt: Date.now(),
            };
            weighOutDetailsCache.set(d.id, entry);
            return entry;
        })
        .catch(() => null);
};

const refreshAllRowPreviews = () => {
    document.querySelectorAll('.weigh-row').forEach((row) => {
        const inp = row.querySelector('.weigh-input');
        if (inp) updateWeighRowPreview(inp);
    });
};

// A manufacturer saved while the list holds its spools (review round 2 of Group 66, Q1-06):
// the post-archive prompt's "also the brand's default" sets a brand's empty weight, and the
// list's other spools of that brand kept the weight they were read with (none), so a Gross
// reading asked for it again. Each cached spool of that brand takes its record now.
document.addEventListener('vendor:updated', (e) => {
    const v = e && e.detail ? e.detail.vendor : null;
    if (!v || v.id == null) return;
    let changed = false;
    weighOutDetailsCache.forEach((entry) => {
        const was = entry && entry.cascade ? entry.cascade.vendor : null;
        if (!was || was.id == null || String(was.id) !== String(v.id)) return;
        entry.cascade = Object.assign({}, entry.cascade, { vendor: Object.assign({}, was, v) });
        // A tare typed into the missing-tare question is the spool's own (Group 63.7): the
        // brand's new figure never replaces it (review round 3 of Group 66, R3-01: a save
        // refused and made again sent the typed tare beside a used weight worked out from
        // the brand's).
        if (entry.tareTyped == null) entry.empty = window.resolveEmptySpoolWeightSource(entry.cascade).value;
        changed = true;
    });
    if (changed) refreshAllRowPreviews();
});

// Group 66.9: a manufacturer merged away (vendor:merged {from, into, vendor},
// inv_vendor_merge.js): each cached spool of the one merged takes the kept record whole
// (its filament is the kept one's now), its context names it, and its empty weight is
// worked out again from it, unless a tare was typed for the spool (Group 63.7).
document.addEventListener('vendor:merged', (e) => {
    const d = (e && e.detail) || {};
    const gone = d.from != null ? String(d.from) : '';
    const kept = d.into != null ? String(d.into) : '';
    const v = d.vendor && d.vendor.id != null ? d.vendor : null;
    if (!gone || !kept || gone === kept) return;
    let changed = false;
    weighOutDetailsCache.forEach((entry) => {
        const was = entry && entry.cascade ? entry.cascade.vendor : null;
        if (!was || was.id == null || String(was.id) !== gone) return;
        // With no record (FCC couldn't read the kept one), the spools still name it, so its
        // next vendor:updated reaches them (review round 6, R6P2: they stayed on the one merged
        // away, and a Gross reading took off its empty weight).
        entry.cascade = Object.assign({}, entry.cascade,
            { vendor: v ? Object.assign({}, v) : Object.assign({}, was, { id: Number(kept) }) });
        if (v && entry.context) entry.context = Object.assign({}, entry.context, { vendor: v.name || entry.context.vendor });
        if (entry.tareTyped == null) entry.empty = window.resolveEmptySpoolWeightSource(entry.cascade).value;
        changed = true;
    });
    if (changed) refreshAllRowPreviews();
});

const setWeighOutMode = (mode) => {
    if (!['gross', 'net', 'additive', 'set_used'].includes(mode)) return;
    window.weighOutMode = mode;
    document.querySelectorAll('#weigh-out-mode [data-mode]').forEach((btn) => {
        const active = btn.dataset.mode === mode;
        btn.classList.toggle('btn-info', active);
        btn.classList.toggle('btn-outline-info', !active);
    });
    const hint = document.getElementById('weigh-out-mode-hint');
    if (hint) hint.innerText = MODE_HINTS[mode] || '';
    // Refresh placeholders + keyboards + previews on every visible row.
    document.querySelectorAll('.weigh-input').forEach((inp) => {
        inp.inputMode = MODE_INPUT_MODES[mode];
        inp.placeholder = MODE_PLACEHOLDERS[mode];
    });
    refreshAllRowPreviews();
};

window.openWeighOutModal = () => {
    // Sync UI to state.heldSpools but ignore processed ones for this session
    processedWeighIds.clear();
    fadeTimers.forEach((t) => clearTimeout(t));
    fadeTimers.clear();
    inFlight.clear();
    setPending(null);
    setRescan(null);
    deferredTake = null;
    // The "Auto-Archive 0g" switch is on at every open, as the Quick-Weigh's is
    // (Derek, 2026-11-09, at Group 54's picture walk). Since 54.7 off means off,
    // so a switch left off at one weigh-out kept every spool weighed to 0 g in
    // stock at the next. Turned off, it stays off for the rest of this session.
    const archiveSwitch = document.getElementById('weigh-auto-archive');
    if (archiveSwitch) archiveSwitch.checked = true;
    // 31.3 review fix: start every session fresh. Closing the modal does NOT
    // clear #weigh-out-list, so rows (with any un-submitted text) linger in the
    // hidden DOM. Wipe them BEFORE the first render so the preserve-text
    // snapshot in renderWeighOutList captures nothing on open and can't
    // resurrect a stale reading into a perceived-fresh weigh-out session. The
    // in-session save / buffer-updated redraws still preserve text (the rows
    // exist at that point).
    const listEl = document.getElementById('weigh-out-list');
    if (listEl) listEl.innerHTML = '';
    renderWeighOutList();
    // The first row is the target until the person or a scan picks another.
    const firstBox = document.querySelector('#weigh-out-list .weigh-input:not(:disabled)');
    weighTargetId = firstBox ? firstBox.dataset.id : null;
    modals.weighOutModal.show();

    // Wire the mode selector exactly once per page lifetime.
    const modeBar = document.getElementById('weigh-out-mode');
    if (modeBar && !modeBar.dataset.fccBound) {
        modeBar.addEventListener('click', (e) => {
            const btn = e.target.closest('[data-mode]');
            if (!btn) return;
            setWeighOutMode(btn.dataset.mode);
        });
        modeBar.dataset.fccBound = '1';
    }
    setWeighOutMode(window.weighOutMode || 'net');

    // Prefetch details for each held spool so previews can render eagerly.
    state.heldSpools
        .filter((s) => !processedWeighIds.has(s.id))
        .forEach((s) => {
            fetchSpoolDetails(s.id).then(() => {
                const inp = document.querySelector(`.weigh-input[data-id="${s.id}"]`);
                if (inp) updateWeighRowPreview(inp);
            });
        });

    // A weight key typed on the window's other controls (a mode button, the
    // Auto-Archive switch, the window itself) goes into the target's box, one
    // typed on a row's 💾 into that row's (inv_core.js's weight capture,
    // data-fcc-weight-keys; Group 57 review, rounds 7 and 8). While a scan is
    // being answered, any of them goes where the answer takes the reading
    // from: the box that had the focus as the scan was read, else the
    // target's then (round 9: one typed on another row's 💾 stayed in that
    // row's box, and the scanned spool got the rest of the reading). With no
    // box for it, it is held for the spool it is typed for (keyHolder: an
    // empty list, where it stayed in the scan buffer and the reading was saved
    // cut short; or a spool scanned again while its save is on its way, where
    // it went to the scan path as a spool id, round 9).
    const modalEl = document.getElementById('weighOutModal');
    if (modalEl) {
        modalEl.fccWeightBox = (from) => {
            if (pendingScan) return pendingBox(pendingScan);
            const row = from && from.closest ? from.closest('.weigh-row') : null;
            return row ? row.querySelector('.weigh-input:not(:disabled)') : currentWeighBox();
        };
        modalEl.fccWeightHold = (key) => {
            const h = keyHolder();
            if (!h) return false;
            h.held += key;
            return true;
        };
        // The last `n` held keys, taken back: a scanner sent them (inv_core.js:
        // a scan never becomes a reading), or a Backspace took the last back.
        modalEl.fccWeightUnhold = (n) => {
            const h = keyHolder();
            if (!h || !n || !h.held) return '';
            const keys = h.held.slice(-n);
            h.held = h.held.slice(0, -n);
            return keys;
        };
    }

    // Auto-focus the first empty input after modal shown, but never while a
    // scan is arriving (Group 57 review, round 6): the WEIGH QR and the first
    // spool's label scanned back to back were split between the scan buffer
    // and the box, and the label's digits that reached the box were saved as
    // that spool's weight. It waits for the scan to finish (the weight capture
    // in inv_core.js puts a split label back together too), and leaves a box
    // the person has already clicked into alone.
    let waited = 0;
    const focusFirst = () => {
        const ae = document.activeElement;
        if (ae && ae.classList && ae.classList.contains('weigh-input')) return;
        if (state.scanBuffer && waited < 3000) { waited += 150; setTimeout(focusFirst, 150); return; }
        if (!weighOutIsUp()) return;
        const box = currentWeighBox();
        if (box) box.focus();
    };
    setTimeout(focusFirst, 500);
};

// ---------------------------------------------------------------------------
// Scan capture while a weight field has focus (2026-08-03 scan-path audit)
//
// This modal advertises live scanning TWICE — "…or scan them now while this
// window is open!" and "Scan new items to add to this list." — and that really
// works: a scan lands in state.heldSpools and the buffer-updated listener below
// redraws the list. But openWeighOutModal auto-focuses the first weight input
// (deliberately: typing weights is the primary action here), and the global
// scan accumulator's first line is `if (e.target.tagName === 'INPUT') return;`.
// So the advertised feature was dead, and worse, the barcode was typed INTO the
// weight box — in 'additive' mode that box is type="text", so the terminating
// Enter tried to save the barcode AS A WEIGHT.
//
// Rather than drop the auto-focus (Derek wants the cursor there), each box is
// a weight box (class fcc-weight-box), and inv_core.js's weight capture hands
// a scan typed into it to the global scan path: a label is proved by its ':'
// or '/' at any speed, anything else a weight can't hold by scanner speed
// (Group 57 review, rounds 5 and 6: the whole payload had to arrive in under
// 150ms, so a slower scanner's label was typed in as a weight), and digits
// alone faster than a person types them, an old digits-only label (Derek,
// 2026-10-28: a scan must never add to a weight). A reading with a '.', a
// grams unit or a padding Space stays a weight at any speed, as a scale that
// types its reading sends it.
//
// Where the next reading goes (Group 57 review, rounds 7 and 8). The window's
// flow is "scan a spool, type its weight", and a scanned spool's row is drawn
// at the top. The list keeps a TARGET, the spool whose reading is being
// entered: its box taking the focus makes it the target (a click or Tab into
// it, a click on its row, the save moving on to the next row), and so does a
// scan that names a spool, even one answered while a dialog is over the list.
// A weight key typed on the window's other controls goes into the target's box
// (one typed on a row's 💾, into that row's), and the focus comes back to it
// when a dialog over the list closes. Round 7 sent both to the box that had
// had the focus last, which a scan under a prompt never changed, and round 6
// kept the focus there through a scan: each time the reading for the spool in
// the person's hand was saved to another spool (at 0 g that spool was
// archived and taken off its place).
// - A scanned spool's box takes the focus. One weighed this session (its row
//   faded away) is drawn again (round 8: the reading meant to weigh it again
//   went in the next spool's box).
// - What was typed while the scan was answered goes with it (weighOutScanStart
//   as the scan is read: processScan as it sends one, the scan accumulator as
//   it queues one read while another is answered; weighOutTakeScan once the
//   answer names a spool; weighOutScanDone after any answer): a reading started
//   in the box that had the focus, or typed on another control (it went in
//   that box, or the target's), or with no box to go in (an empty list: held
//   for it; a Backspace takes back the last key held). Until the answer, Enter
//   saves nothing, in the list or in a prompt over it (rounds 8 and 9: a
//   reading and Enter typed before the answer were saved to another spool, or
//   as an empty spool weight). Round 9: a scan read while another was answered
//   was queued, and until it went out the earlier answer counted as the
//   latest scan, moved the focus and took the reading.
// - Several scans being answered at once: the latest one read that names a
//   spool takes the focus. An earlier spool scan answered while a later one
//   is out is kept, and takes the focus after all if that one names no spool;
//   what was typed under a scan that named no spool goes to the scan read just
//   before it that may still take the reading, in the order it was typed,
//   whatever order the answers come in. Enter waits while any of them may
//   (round 10: a later scan that named no spool, answered first, freed Enter
//   while the earlier spool scan was still out, and a middle one's keys were
//   said to be gone, cutting the reading the earlier spool took; round 11:
//   answers that came in reverse put its pieces out of order).
// - The missing-tare and empty-weight prompts close when a spool is scanned
//   over them, and neither opens while a scan is being answered, nor once a
//   spool scan has been answered since its Enter (rounds 8 and 9): the scanned
//   spool's reading went in the prompt's box, as an empty spool weight.
// - A save that has to read its spool's details first moves the focus on at
//   once, its row waiting disabled, as any save does; a click on that row
//   takes it back, to put its reading right, since nothing is sent for it yet
//   (round 11: round 10 dimmed the page instead, and any other answer lifted
//   the dim while the row still waited). Its missing-tare prompt then opens
//   only while the person hasn't typed a key anywhere, or moved, since (round
//   10: it opened over the next row's reading, which became this spool's tare,
//   and a second one replaced the first, whose spool was never saved and never
//   said so; round 11: a key sent to the scan path wasn't seen). A save moves the focus only from
//   its own row (or from nowhere), and after the last box to the window, so
//   keys go on being held or sent to the target's box (round 9: the focus moved
//   when the details came, from the box a scan had picked, or fell to the page,
//   and the reading went to the scan path as a spool id). A saved row takes no
//   keys while it fades (round 10: the save's own redraw drew it enabled, and a
//   quick key and Enter saved that spool again with the digits joined).
let weighTargetId = null;       // the target's spool id (a string), or null
let pendingScan = null;         // the latest scan being answered that may still take the reading
let scanSeq = 0;                // weighOutScanStart's count: only the latest scan moves the focus
let scansTaken = 0;             // spool scans weighOutTakeScan took ("since" for the prompts)
let rescanAfterSave = null;     // a spool scanned while its own save was on its way
let rescanHold = { held: '' };  // the keys typed for it meanwhile
let deferredTake = null;        // { spoolId, from }: a spool scan answered while a later one is
let lastTakenSeq = 0;           // the latest scan whose spool took the focus
let settleWaiters = [];         // scanSettled's
const inFlight = new Set();     // every scan read in the window and not yet answered
const fadeTimers = new Map();   // a saved row's fade, by spool id
const savingIds = new Set();    // the spools whose save (or its details' read) is on its way
const detailsWaits = new Map(); // the spools whose save waits for their details: nothing sent yet
let keysTyped = 0;              // keys typed with the window open, wherever they went
// A waiting or saving row's box takes no click of its own (a disabled box
// swallows it, and Bootstrap's disabled 💾 lets it through already): the click
// reaches the row, which takes a waiting save back, or says why it can't
// (round 11).
(() => {
    if (document.getElementById('fcc-weigh-out-style')) return;
    const st = document.createElement('style');
    st.id = 'fcc-weigh-out-style';
    st.textContent = '#weigh-out-list .weigh-input:disabled, #weigh-out-list .weigh-save-btn:disabled'
        + ' { pointer-events: none; }';
    (document.head || document.documentElement).appendChild(st);
})();
// A character, a Backspace or a Delete typed while the window is open, in a box
// or not: the late tare prompt's "typed since" (round 11: a key sent to the
// scan path from the window wasn't seen, and the prompt took the rest of the
// reading as the tare).
document.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.altKey || e.metaKey || typeof e.key !== 'string') return;
    if (e.key.length !== 1 && e.key !== 'Backspace' && e.key !== 'Delete') return;
    if (weighOutShown()) keysTyped += 1;
}, true);
document.addEventListener('focusin', (e) => {
    const t = e.target;
    if (t && t.classList && t.classList.contains('weigh-input')) weighTargetId = t.dataset.id;
});

const setPending = (scan) => {
    pendingScan = scan;
    if (scan) return;
    const waiters = settleWaiters;
    settleWaiters = [];
    waiters.forEach((w) => w());
};
// The latest scan still being answered that may take the reading: none read
// before a spool scan that has taken the focus. While there is one, Enter
// saves nothing (round 10: a later scan that named no spool, answered first,
// let Enter save before the earlier spool scan's answer).
const latestLive = () => {
    let latest = null;
    inFlight.forEach((s) => { if (s.seq > lastTakenSeq && (!latest || s.seq > latest.seq)) latest = s; });
    return latest;
};
const refreshPending = () => setPending(latestLive());
// The scan read just before scan number `seq` that may still take the reading:
// one still being answered, or the spool scan kept for the fallback,
// whichever was read later (round 11).
const latestBefore = (seq) => {
    const kept = deferredTake ? deferredTake.from : null;
    let latest = kept && kept.seq < seq && kept.seq > lastTakenSeq ? kept : null;
    inFlight.forEach((s) => { if (s.seq > lastTakenSeq && s.seq < seq && (!latest || s.seq > latest.seq)) latest = s; });
    return latest;
};
// Resolves once no scan read in the window is being answered.
const scanSettled = async () => {
    while (pendingScan) await new Promise((r) => settleWaiters.push(r));
};
const setRescan = (n) => {
    rescanAfterSave = n;
    rescanHold = { held: '' };
};
// Who keeps a weight key that has no box to go in: the scan being answered,
// or the target scanned again while its own save is on its way.
const keyHolder = () => {
    if (pendingScan) return pendingScan;
    if (rescanAfterSave != null && weighTargetId === String(rescanAfterSave)) return rescanHold;
    return null;
};

const boxFor = (id) => (id == null ? null
    : document.querySelector(`#weigh-out-list .weigh-input[data-id="${id}"]:not(:disabled)`));

// Where a key typed while scan `p` is answered goes (fccWeightBox): the list
// box that had the focus as it was read (or the one drawn in its place), else
// the target's then; takeTyped takes it from there.
const pendingBox = (p) => {
    const el = p.el && p.el.isConnected && !p.el.disabled ? p.el : null;
    return el || boxFor(p.id) || boxFor(p.targetId);
};

// A row whose save (or the read of its details before one) is on its way: its
// box and 💾 disabled, ⏳, and drawn so again by a redraw meanwhile (round 9:
// a heartbeat drew it enabled, and a new reading typed after a scan of it
// vanished with the row when the old save landed).
const markSaving = (id, on) => {
    if (on) savingIds.add(id); else savingIds.delete(id);
    const box = document.querySelector(`.weigh-input[data-id="${id}"]`);
    const btn = document.querySelector(`.weigh-save-btn[data-id="${id}"]`);
    if (box) box.disabled = on;
    if (btn) { btn.disabled = on; btn.innerText = on ? '⏳' : '💾'; }
};

// The target's box (none while its save is on its way). With no target, or
// its row gone, the only box listed: never a guess among several spools.
const currentWeighBox = () => {
    const list = document.getElementById('weigh-out-list');
    if (!list) return null;
    if (weighTargetId != null && list.querySelector(`.weigh-row[data-id="${weighTargetId}"]`)) return boxFor(weighTargetId);
    const boxes = list.querySelectorAll('.weigh-input:not(:disabled)');
    return boxes.length === 1 ? boxes[0] : null;
};

const weighOutShown = () => {
    const modalEl = document.getElementById('weighOutModal');
    return !!(modalEl && modalEl.classList.contains('show'));
};
// Open, with no overlay over it (the prompts, a question): the person is here.
const weighOutIsUp = () => weighOutShown() && !document.querySelector('[data-overlay-mount="1"]');
// Group 63.8: a reading is being typed in the list (its focused box holds one, or
// the missing-tare question is up over it), so a prompt that would take the focus
// waits: the post-archive empty-weight prompt and the refill question. Group 63
// review (K19): also while any other dialog is over the list (a move's question,
// Force Location's list), so one never opens over another; the two weigh
// questions themselves wait in one line (inv_details.js, _inWeighLine).
const weighReadingBeingTyped = () => {
    if (!weighOutShown()) return false;
    if (document.querySelector('[data-overlay-mount="1"]')) return true;
    if (window.Swal && typeof window.Swal.isVisible === 'function' && window.Swal.isVisible()) return true;
    const ae = document.activeElement;
    return !!(ae && ae.classList && ae.classList.contains('weigh-input') && String(ae.value || '').trim() !== '');
};

// The focus back in the target's box after something over the window took
// it. True when a box has it.
window.weighOutRefocus = () => {
    if (!weighOutIsUp()) return false;
    const box = currentWeighBox();
    if (!box) return false;
    box.focus();
    return true;
};

// A saved spool's row drawn again for another reading: its box empty (the
// redraw keeps what a box held, the saved reading too) and its details read
// afresh (its used weight has changed).
const showAgain = (n) => {
    processedWeighIds.delete(n);
    weighOutDetailsCache.delete(n);
    renderWeighOutList();
    const box = boxFor(n);
    if (box && box.value) { box.value = ''; window.updateWeighRowPreview(box); }
    fetchSpoolDetails(n).then(() => { const b = boxFor(n); if (b) window.updateWeighRowPreview(b); });
};
// Its save failed: the box is open again, holding the reading that wasn't
// saved; one typed after a scan of it meanwhile (held) takes its place.
const refocusAfterFailedSave = (n) => {
    if (rescanAfterSave !== n) return;
    const held = rescanHold.held;
    setRescan(null);
    const box = boxFor(n);
    if (!box) return;
    if (held) { box.value = held; window.updateWeighRowPreview(box); }
    if (weighOutIsUp() && weighTargetId === String(n)) box.focus();
};
// A click on a row waiting for its details takes it back: nothing has been sent
// for it, so its save is called off, and its box is open again, its reading
// selected, to put it right (round 11). Returns whether it was waiting.
const takeBack = (n) => {
    if (!detailsWaits.has(n)) return false;
    detailsWaits.delete(n);
    markSaving(n, false);
    weighTargetId = String(n);
    if (rescanAfterSave === n) refocusAfterFailedSave(n);     // its keys typed meanwhile go in
    const box = boxFor(n);
    if (box && document.activeElement !== box) {
        box.focus();
        try { box.select(); } catch (_) { /* nothing to select */ }
    }
    showToast(`#${n} wasn't saved: put its reading right and press Enter`, 'info', 4000);
    return true;
};

// As a scan is read (processScan as it sends it; the scan accumulator as it
// queues one read while another is answered): where the person's keys were.
// Null when the window isn't open.
window.weighOutScanStart = () => {
    if (!weighOutShown()) return null;
    const ae = document.activeElement;
    const el = ae && ae.classList && ae.classList.contains('fcc-weight-box') ? ae : null;
    const t = currentWeighBox();
    const scan = { seq: ++scanSeq, el, id: el && el.dataset.id != null ? el.dataset.id : null,
        value: el ? el.value : null, targetId: t ? t.dataset.id : null, targetValue: t ? t.value : null, held: '' };
    inFlight.add(scan);
    setPending(scan);
    return scan;
};

// A reading held for scan `s` that no spool took is said to be gone, never
// kept for a later scan.
const dropHeld = (s) => {
    if (!s || !s.held) return;
    const held = s.held;
    s.held = '';
    showToast(`The reading typed while a scan was read ("${held}") wasn't kept: type it again`, 'warning', 7000);
};

// After the scan's answer, whatever it was. What was typed under a scan that
// named no spool goes to the scan read just before it that may still take the
// reading (latestBefore), after what was typed under that one: so a reading
// typed across several scans comes out in the order it was typed, whatever
// order their answers come in (round 10: a middle scan's keys were said to be
// gone, and the reading came out cut; round 11: two answers that came in
// reverse made "425" "452"). Once no later scan is being answered, the spool
// scan kept for the fallback (answered while a later one was still out) takes
// the focus after all, when this one named no spool (round 9: a scan queued
// behind it named no spool).
window.weighOutScanDone = (from) => {
    if (!from) return;
    inFlight.delete(from);
    const kept = !!deferredTake && deferredTake.from === from;
    // (A spool scan that took the focus took its keys; the kept one keeps them.)
    if (!kept && from.held) {
        const to = latestBefore(from.seq);
        if (to) { to.held += from.held; from.held = ''; }
    }
    if (deferredTake && deferredTake.from.seq < from.seq) {
        const later = latestLive();
        if (!(later && later.seq > deferredTake.from.seq)) {
            const d = deferredTake;
            deferredTake = null;
            takeScan(d.spoolId, d.from, from);
        }
    }
    refreshPending();
    if (!kept) dropHeld(from);
};

// What could be a reading as it is typed: a number and a grams unit, so far. A
// label's first letters, there until its ':' proves it, are not one (round 9:
// they were moved to the scanned spool's box, and the label reached the scan
// path as ":480").
const READING_SO_FAR = /^[\d\s.,+-]*(?:g(?:r(?:a(?:m(?:s)?)?)?)?)?\s*$/i;

// What was typed since the scan was read, taken out of where it went: the
// held keys, and what was added to the end of the box that had the focus or of
// the target's. Never from a box the person moved to meanwhile. `box`: the
// scanned spool's (null while its save is on its way).
const takeTyped = (from, box) => {
    if (!from) return '';
    let typed = from.held;
    from.held = '';
    const ae = document.activeElement;
    if (!ae || ae === box || !ae.classList || !ae.classList.contains('fcc-weight-box')) return typed;
    let was = null;
    if (ae === from.el || (from.id != null && ae.dataset.id === from.id)) was = from.value;
    else if (from.targetId != null && ae.dataset.id === from.targetId) was = from.targetValue;
    if (was == null || ae.value.length <= was.length || !ae.value.startsWith(was)) return typed;
    const added = ae.value.slice(was.length);
    if (!READING_SO_FAR.test(added)) return typed;
    typed += added;
    ae.value = was;
    ae.dispatchEvent(new Event('input', { bubbles: true }));
    return typed;
};

// The prompt on top of the list that closes when a spool is scanned over it
// (fccDismissForScan).
const topWeighPrompt = () => {
    const top = Array.from(document.querySelectorAll('[data-overlay-mount="1"]'))
        .find((m) => window.isTopOverlay && window.isTopOverlay(m));
    return top && typeof top.fccDismissForScan === 'function' ? top : null;
};

// A scan named spool `spoolId` (processScan; `from`, weighOutScanStart's): it
// is the target, and its box takes the focus with what was typed since the
// scan was read as its reading. With nothing typed, what its box holds is
// selected, so the reading typed next replaces it. A scan read later has the
// say: one that took the focus already leaves this one out, and while one is
// still being answered this one is kept in case it names no spool (the latest
// such: weighOutScanDone's fallback).
window.weighOutTakeScan = (spoolId, from) => {
    if (!weighOutShown()) return;
    if (from) {
        if (lastTakenSeq > from.seq) return;
        const later = latestLive();
        if (later && later.seq > from.seq) {
            if (deferredTake && deferredTake.from.seq > from.seq) { dropHeld(from); return; }
            if (deferredTake) dropHeld(deferredTake.from);
            deferredTake = { spoolId, from };
            return;
        }
    }
    if (deferredTake) { dropHeld(deferredTake.from); deferredTake = null; }
    takeScan(spoolId, from, null);
};

// The take itself: `from`, the spool's own scan; `then`, a later one that named
// no spool, whose read held off Enter (what was typed under it goes along).
// Every scan read up to it is out of play from now on (weighOutScanDone, which
// always follows, moves the pending scan on).
const takeScan = (spoolId, from, then) => {
    const froms = [from, then].filter(Boolean);
    lastTakenSeq = Math.max(lastTakenSeq, ...froms.map((f) => f.seq));
    const id = String(spoolId);
    const n = Number(spoolId);
    weighTargetId = id;
    scansTaken += 1;
    // Weighed this session (its row has faded away, or is fading): drawn
    // again. Its own save still on its way: its box opens again once that has
    // landed.
    const fade = fadeTimers.get(n);
    if (fade) { clearTimeout(fade); fadeTimers.delete(n); }
    if (fade || processedWeighIds.has(n)) showAgain(n);
    const box = boxFor(id);
    if (!box && document.querySelector(`#weigh-out-list .weigh-row[data-id="${id}"]`) && rescanAfterSave !== n) setRescan(n);
    const modalEl = document.getElementById('weighOutModal');
    const prompt = topWeighPrompt();
    const ae = document.activeElement;
    // Another window over this one keeps the focus: the target's box gets it
    // when that window closes.
    if (!prompt && (!weighOutIsUp() || (ae && ae !== document.body && !modalEl.contains(ae)))) return;
    if (!box) {
        // Its save still on its way: what was typed for it is held until its
        // box opens, and meanwhile no other spool's box keeps the focus (round
        // 9: the keys stayed in another spool's box, and the empty-weight
        // prompt's close gave its own box the focus, and that spool the
        // target, so the reading was saved to it).
        if (rescanAfterSave === n) {
            rescanHold.held += froms.map((f) => takeTyped(f, null)).join('');
            if (prompt) prompt.fccDismissForScan();
            weighTargetId = id;
            modalEl.focus();
        }
        return;
    }
    const typed = froms.map((f) => takeTyped(f, box)).join('');
    if (prompt) prompt.fccDismissForScan();
    // Typed into its own box meanwhile (it had the focus, or was the target):
    // that is the reading, never selected for the next key to replace, and in
    // place of what the box held as the scan was read (round 9: '300' left
    // there and '425' typed before the answer saved 300425).
    const was = !from ? null : (from.id === id ? from.value : (from.targetId === id ? from.targetValue : null));
    const changed = was != null && box.value !== was;
    box.focus();
    if (typed) {
        box.value = typed;
        window.updateWeighRowPreview(box);
    } else if (changed) {
        if (was && box.value.startsWith(was) && READING_SO_FAR.test(box.value.slice(was.length))) {
            box.value = box.value.slice(was.length);
            window.updateWeighRowPreview(box);
        }
    } else {
        try { box.select(); } catch (_) { /* nothing to select */ }
    }
};

// Another window closed over this one: the focus back in the target's box.
// The weigh-out window itself closed: nothing is pending.
document.addEventListener('hidden.bs.modal', (e) => {
    if (e.target && e.target.id === 'weighOutModal') { inFlight.clear(); setPending(null); setRescan(null); deferredTake = null; return; }
    const modalEl = document.getElementById('weighOutModal');
    const ae = document.activeElement;
    if (modalEl && ae && ae !== document.body && modalEl.contains(ae)) return;
    window.weighOutRefocus();
});

// A dialog over the list closed with the keyboard on the page (its focused button
// went with it): the target's box takes it (Group 63 review, K04 / K06: after the
// refill question, or a question a move it started asked, the next reading went to
// the scan path as a spool id). A tick later, so a dialog that hands the keyboard
// on itself (the empty-weight prompt, the refill question) has done so first, and
// one opened in its place keeps it.
document.addEventListener('fcc:overlay-closed', () => {
    setTimeout(() => {
        const ae = document.activeElement;
        if (ae && ae !== document.body && ae.isConnected) return;
        window.weighOutRefocus();
    }, 0);
});

// The help window closed over the list by the person (Group 55 review, R1-1): the
// focus to the target's box, as when another window over it closes. The help gives the
// keyboard back to what had it, and a redraw under the help (a heartbeat after a save)
// had replaced that box, so the keyboard landed on the page and the reading typed next
// went to the scan path as a spool id; a spool scanned under the help moved the target,
// and the reading went to the box of the spool weighed before it.
document.addEventListener('fcc:help-closed', (e) => {
    if (e && e.detail && e.detail.person) window.weighOutRefocus();
});

// A click on a row's card (its name, its "Current" line) picks that row: its
// box takes the focus (round 8: the focus went to the window itself, and the
// reading typed next to the box that had had it, another spool's). A row
// waiting for its details is taken back (takeBack). A row whose save is on its
// way, or saved and fading, can't be picked: the toast says so, and the focus
// goes back where the keys go (round 11: it stayed on the window, and the
// correction typed next went to the next spool's box, unseen).
document.addEventListener('click', (e) => {
    const t = e.target;
    const row = t && t.closest ? t.closest('#weigh-out-list .weigh-row') : null;
    if (!row || t.closest('input, button, a, select, textarea, label')) return;
    const sel = window.getSelection ? window.getSelection() : null;
    if (sel && !sel.isCollapsed) return;           // its text being selected
    const n = Number(row.dataset.id);
    if (takeBack(n)) return;
    const box = row.querySelector('.weigh-input:not(:disabled)');
    if (box) { box.focus(); return; }
    if (savingIds.has(n) || fadeTimers.has(n)) {
        showToast(savingIds.has(n) ? `#${n} is being saved: once it is, scan it again to weigh it again`
            : `#${n} is saved: scan it again to weigh it again`, 'info', 4000);
        window.weighOutRefocus();
    }
});

// Also refresh the UI any time the buffer updates while the modal is open
document.addEventListener('inventory:buffer-updated', () => {
    const weighModalEl = document.getElementById('weighOutModal');
    if (weighModalEl && weighModalEl.classList.contains('show')) {
        renderWeighOutList();
        // New spools may have appeared — fetch details for any uncached.
        state.heldSpools.forEach((s) => {
            if (!processedWeighIds.has(s.id) && !weighOutDetailsCache.has(s.id)) {
                fetchSpoolDetails(s.id).then(() => {
                    const inp = document.querySelector(`.weigh-input[data-id="${s.id}"]`);
                    if (inp) updateWeighRowPreview(inp);
                });
            }
        });
    }
});

const renderWeighOutList = () => {
    const container = document.getElementById('weigh-out-list');
    const emptyMsg = document.getElementById('weigh-out-empty');
    const countBadge = document.getElementById('weigh-out-count');

    // 31.3 — Saving one row (or any buffer-updated pulse) rebuilds this whole
    // list via innerHTML, which blows away the un-submitted text the user has
    // already keyed into the OTHER rows. Snapshot every row's current input
    // value (keyed by spool id) BEFORE the rebuild so we can restore the ones
    // whose spool is still in the list afterwards. Preserve-text is the
    // least-surprising fix (vs. a Save-All button or a data-loss warning).
    const preservedInputs = {};
    container.querySelectorAll('.weigh-input').forEach((inp) => {
        if (inp.value !== '') preservedInputs[inp.dataset.id] = inp.value;
    });
    // The box being typed into keeps the focus through the rebuild (Group 57
    // review, round 6): the redraw a scan or a heartbeat makes replaced it, the
    // focus fell to the page, and the person's next reading went to the scan
    // path as a spool id.
    const active = document.activeElement;
    const focusedId = (active && active.classList && active.classList.contains('weigh-input')
        && container.contains(active)) ? active.dataset.id : null;
    let caret = null;
    if (focusedId) { try { caret = [active.selectionStart, active.selectionEnd]; } catch (_) { caret = null; } }

    const activeSpools = state.heldSpools.filter(s => !processedWeighIds.has(s.id));

    countBadge.innerText = `${activeSpools.length} Spools Ready`;

    if (activeSpools.length === 0) {
        container.innerHTML = "";
        emptyMsg.style.display = "block";
        return;
    }

    emptyMsg.style.display = "none";

    const mode = window.weighOutMode || 'net';
    const inputMode = MODE_INPUT_MODES[mode];
    const placeholder = MODE_PLACEHOLDERS[mode];

    let html = "";
    activeSpools.forEach((spool) => {
        const styles = getFilamentStyle(spool.color, spool.color_direction || 'longitudinal');
        const nameParts = spool.display.split('-');
        let mainName = spool.display;
        if(nameParts.length > 2) {
            mainName = nameParts.slice(0, 2).join('-');
        }

        let currentWeightDisplay = spool.remaining_weight ? window.fmtGramsPrecise(spool.remaining_weight) : '';
        // A row whose save is on its way, or that has saved and is fading out,
        // takes no keys (round 10: the save's own redraw drew the fading row
        // enabled, a key typed on the window went into it as the target's, and
        // Enter saved that spool again with the digits joined).
        const busy = savingIds.has(spool.id) ? '⏳' : (fadeTimers.has(spool.id) ? '✅' : '');
        const saving = busy ? ' disabled' : '';

        html += `
            <div class="card bg-dark border-secondary p-2 d-flex flex-row align-items-center gap-3 weigh-row" data-id="${spool.id}" style="border-left: 5px solid ${styles.frame};">
                <div style="width: 25px; height: 25px; border-radius: 5px; background: ${styles.inner}; border: 1px solid #555;"></div>
                <div class="flex-grow-1">
                    <div class="fw-bold text-light flex-wrap">ID:${spool.id} - ${mainName}</div>
                    <div class="small w-100 text-white-50 d-inline-block pb-1">Current: ${currentWeightDisplay ? currentWeightDisplay + 'g' : 'Unknown'}</div>
                    <div class="small text-info weigh-row-preview" data-id="${spool.id}" style="min-height:1em;"></div>
                </div>
                <div class="input-group" style="width: 150px;">
                    <input type="text" inputmode="${inputMode}" autocomplete="off" class="form-control bg-dark text-white border-secondary weigh-input fcc-weight-box"
                        data-id="${spool.id}" placeholder="${placeholder}"
                        oninput="window.updateWeighRowPreview(this)"
                        onkeydown="window.handleWeighInput(event, this)"${saving}>
                    <span class="input-group-text bg-secondary text-light border-secondary">g</span>
                </div>
                <button class="btn btn-outline-success btn-sm weigh-save-btn" data-id="${spool.id}" onclick="window.saveWeighOutRow(${spool.id})"${saving}>
                    ${busy || '💾'}
                </button>
            </div>
        `;
    });

    container.innerHTML = html;

    // 31.3 — Restore the values snapshotted above onto the rebuilt rows and
    // recompute each preview so the row reads exactly as the user left it
    // (the saved row is already dropped from activeSpools, so its value is
    // intentionally not restored). A row that just got its value cleared is
    // left blank; only non-empty entries were captured.
    Object.entries(preservedInputs).forEach(([id, value]) => {
        const inp = container.querySelector(`.weigh-input[data-id="${id}"]`);
        if (inp) {
            inp.value = value;
            window.updateWeighRowPreview(inp);
        }
    });
    if (focusedId) {
        const inp = container.querySelector(`.weigh-input[data-id="${focusedId}"]`);
        if (inp && !inp.disabled) {
            inp.focus();
            if (caret && caret[0] !== null) {
                try { inp.setSelectionRange(caret[0], caret[1]); } catch (_) { /* a number box has no caret to set */ }
            }
        }
    }
};

// Compute used_weight for a row given the weigh-out mode `mode` + the cached
// spool details + the row's typed input. Returns the computeUsedWeight
// result object (or null when details aren't loaded yet / input is empty).
// The mode is the caller's (Group 54 review R3-2): a row's preview passes the
// window's mode now, a save the mode it read when Enter was pressed.
const computeRowResult = (id, rawInputValue, mode) => {
    const details = weighOutDetailsCache.get(Number(id));
    if (!details) return null;
    let value;
    if (mode === 'additive') {
        const parsed = window.parseAdditiveInput(rawInputValue);
        value = parsed.value;
    } else {
        if (rawInputValue === '' || rawInputValue === null || rawInputValue === undefined) return null;
        value = window.parseGramsReading(rawInputValue);
        if (Number.isNaN(value)) return { error: 'not_a_reading' };
    }
    if (value === null || Number.isNaN(value)) return null;
    return window.computeUsedWeight({
        mode,
        value,
        initial_weight: details.initial,
        current_used: details.used,
        empty_spool_weight: details.empty,
    });
};

// Live mini-preview under each row. Mirrors the WeightEntry overlay's
// preview semantics so users see the same numbers regardless of surface.
window.updateWeighRowPreview = (inputEl) => {
    if (!inputEl) return;
    const id = inputEl.dataset.id;
    const previewEl = document.querySelector(`.weigh-row-preview[data-id="${id}"]`);
    if (!previewEl) return;
    const raw = inputEl.value;
    if (raw === '' || raw === '+' || raw === '-') {
        previewEl.innerText = '';
        return;
    }
    const r = computeRowResult(id, raw, window.weighOutMode || 'net');
    if (!r) {
        previewEl.innerText = ''; // details still loading
        return;
    }
    if (r.error) {
        // A spool whose own total is 0 g (review round 2): "Invalid input" under a
        // valid reading said the reading was wrong.
        const cached = weighOutDetailsCache.get(Number(id));
        previewEl.innerHTML = (r.error === 'invalid_initial' && cached && cached.zeroTotal)
            ? `<span style="color:#f88;">Its total is 0 g: set it in Edit Spool first</span>`
            : `<span style="color:#f88;">Invalid input</span>`;
        return;
    }
    if (r.requires_empty) {
        previewEl.innerHTML = `<span style="color:#f5b342;">⚠ no empty spool weight: Save asks for it</span>`;
        return;
    }
    let cap = '';
    if (r.capped === 'high') cap = ' <span style="color:#f5b342;">(it counts as all used)</span>';
    else if (r.capped === 'low') cap = ' <span style="color:#f5b342;">(it counts as full)</span>';
    previewEl.innerHTML = `→ used <strong>${window.fmtGramsPrecise(r.used_weight)}g</strong> · remaining <strong>${window.fmtGramsPrecise(r.remaining)}g</strong>${cap}`;
};

window.handleWeighInput = (e, inputEl) => {
    // If enter pressed, trigger save
    if (e.key === 'Enter') {
        e.preventDefault();
        const sid = inputEl.dataset.id;
        const weight = inputEl.value;
        if (weight !== '') {
            window.saveWeighOutRow(sid);
        } else if (!pendingScan) {
            // Just skip to next if empty. Not while a scan is answered: a
            // scanner's second Enter (a CR LF ending) moved the focus on, and
            // the reading typed before the answer stayed in the next spool's
            // box (Group 57 review, round 9).
            focusNextInput(inputEl);
        }
    }
};

// The weigh-out list's "Auto-Archive 0g" switch: true / false, or null when the
// window isn't on the page (Group 54.7).
const listArchiveSwitch = () => {
    const el = document.getElementById('weigh-auto-archive');
    return el ? !!el.checked : null;
};

// Whether the scan buffer has this spool as archived (a weigh-out row whose
// details couldn't be read has nothing else to go on).
const heldArchived = (id) => {
    const s = (state.heldSpools || []).find((x) => x.id == id);
    return !!s && (s.archived === true || String(s.archived).toLowerCase() === 'true');
};

// New per-row save path that runs the typed value through computeUsedWeight
// before handing off to saveSpoolWeight (which still owns the actual write,
// auto-archive flag, force-unassign chain, and sync-pulse dispatch).
window.saveWeighOutRow = async (idStr) => {
    const id = Number(idStr);
    const inputEl = document.querySelector(`.weigh-input[data-id="${id}"]`);
    if (!inputEl) return;
    const raw = inputEl.value;
    if (raw === '' || raw === '+' || raw === '-') return;
    // What the person asked at Enter (or 💾) is read here, before anything
    // waits (Group 54 review R3-1 / R3-2): the reading above, the window's mode
    // and its "Auto-Archive 0g" switch. The save can wait up to 10 s for the
    // spool's details, then for its tare, and a click on the switch or a mode
    // button meanwhile (for the next spool) used to decide this one: a spool
    // weighed to 0 g with the switch off was archived and taken off its shelf,
    // and Net 425 was saved as Set Used 425. Read after a wait, by design: the
    // spool's own state (its details; the buffer's word on whether it is
    // archived), the tare the prompt gives, where the focus is and what was
    // typed meanwhile (the late tare prompt's check), and the row as drawn now
    // (a redraw replaces it).
    const mode = window.weighOutMode || 'net';
    const switchOn = listArchiveSwitch();
    // Not while a scan read in this window is being answered: its spool's
    // reading may still be on its way to its box (Group 57 review, round 8: a
    // reading and Enter typed before the answer were saved to another spool).
    if (pendingScan) {
        showToast('A scan is still being read: press Enter again in a moment', 'info', 4000);
        return;
    }
    const taken = scansTaken;
    const notAReading = () => showToast(`"${raw}" is not a weight in grams`, 'error', 7000);

    let details = weighOutDetailsCache.get(id);
    let movedTo = null;      // where the focus went on while its details were read, and what was there
    if (!details) {
        // Its details still to read (a slow Spoolman, a spool just scanned
        // in): its row waits, disabled, and the focus moves on now, as a
        // save's does (Group 57 review, round 9: it moved once they came, from
        // the box a scan had picked meanwhile, and the rest of that spool's
        // reading was saved to the next spool). Nothing is sent for it yet, so
        // a click on its row takes it back, to put its reading right
        // (takeBack; round 10: the click moved no focus, and the correction
        // was saved to the next spool. Round 10 dimmed the page instead, and
        // any other answer lifted the dim while the row still waited, round 11).
        const moveOn = focusOnFrom(inputEl);
        markSaving(id, true);
        const wait = {};
        detailsWaits.set(id, wait);
        moveOn();
        const ae = document.activeElement;
        movedTo = { el: ae, id: ae && ae.dataset ? ae.dataset.id : undefined, value: ae ? ae.value : undefined,
            keys: keysTyped };
        details = await fetchSpoolDetails(id);
        // Taken back meanwhile (a click on its row: takeBack), or entered again.
        if (detailsWaits.get(id) !== wait) return;
        detailsWaits.delete(id);
        markSaving(id, false);
    }
    let handed = false;
    try {
        if (!details) {
            // Fallback: the backend treats `newWeight` as remaining_weight,
            // which a Net reading is. Any other mode's reading needs the
            // spool's details (round 9: Additive '+25' was saved as 25 g left,
            // Set Used '0' as an empty spool, which was archived). The mode
            // the reading was typed in, at Enter (review R3-2).
            if (mode !== 'net') {
                showToast(`Couldn't read #${id}'s details, so its reading wasn't saved: press Enter in its box to try again`, 'warning', 7000);
                return;
            }
            const n = window.parseGramsReading(raw);
            if (Number.isNaN(n)) { notAReading(); return; }
            handed = true;
            // The list's own switch (Group 54.7) as it was at Enter, and its
            // verdict with it, so saveSpoolWeight never reads the switch itself
            // now (review R3-1); and the buffer's word on whether the spool is
            // archived: its details couldn't be read.
            window.saveSpoolWeight(id, n, null, switchOn === true && n <= 0, null,
                { archiveSwitch: switchOn, empties: n <= 0, wasArchived: heldArchived(id),
                  weigh: weighFacts('weigh_out', 'net', n, null, false) });
            return;
        }

        let r = computeRowResult(id, raw, mode);
        if (r && r.error === 'not_a_reading') { notAReading(); return; }
        if (r && r.error === 'invalid_initial' && details.zeroTotal) {
            showToast(zeroTotalWords(id), 'warning', 7000);
            return;
        }
        if (!r || r.error) {
            showToast("FCC couldn't work out the used weight from that.", 'error');
            return;
        }
        if (r.requires_empty) {
            // Gross + missing tare. Use the shared inline overlay so the user
            // can fill it in without leaving the bulk flow. Not while a scan is
            // being answered, nor once a spool scan has been answered since
            // Enter (rounds 8 and 9): that spool is the one being weighed now,
            // and its reading would go in the prompt's box as a tare. A spool
            // scanned while the prompt is up closes it, and its Save waits
            // while one is being answered.
            const unsaved = () => showToast(`#${id} wasn't saved: it needs its empty spool weight`, 'warning', 7000);
            await scanSettled();
            if (scansTaken !== taken) { unsaved(); return; }
            // The focus moved on while its details were read, and the person
            // has gone on typing there, or moved: the prompt would take that
            // reading as this spool's tare, and a second such save's prompt
            // would replace this one, never to be answered (round 10). The row
            // waits for its Enter again instead.
            // (Still there: the same box, or the same spool's box drawn again.)
            // (A key sent to the scan path counts as typing: after the last box
            // the person was left on the window, round 11.)
            const now = document.activeElement;
            const there = !!movedTo && (now === movedTo.el || (!!now && movedTo.id != null && !!now.classList
                && now.classList.contains('weigh-input') && now.dataset.id === movedTo.id));
            if (movedTo && (!there || keysTyped !== movedTo.keys || (now && now.value !== movedTo.value))) {
                showToast(`#${id} wasn't saved: it needs its empty spool weight. Press Enter in its box again to give it`, 'warning', 7000);
                return;
            }
            // Group 63.9(a): a new spool (nothing used) with a known net weighs its
            // net plus its own empty spool: the reading less the net is offered,
            // with the sum shown, never saved unasked.
            const reading = window.parseGramsReading(raw);
            const offer = (mode === 'gross' && Number(details.used) === 0 && Number(details.initial) > 0
                           && reading > Number(details.initial))
                ? Math.round((reading - Number(details.initial)) * 10) / 10 : null;
            // Group 63 review (K05, round 2): the heaviest empty weight this reading allows.
            const ceiling = (mode === 'gross' && typeof window.tareCeiling === 'function')
                ? window.tareCeiling(reading, Number(details.initial), Number(details.used)) : null;
            const tare = await window.promptMissingEmptyWeight(Object.assign({}, details.context || {},
                { onScanDismiss: unsaved, scanPending: () => !!pendingScan, prefill: offer,
                  offer: offer === null ? '' : window.newSpoolTareOfferWords(reading, Number(details.initial), offer),
                  maxTare: ceiling ? ceiling.max : null, maxTareWhy: ceiling ? ceiling.why : '',
                  maxTareBelow: !!(ceiling && ceiling.below), maxTareNext: (ceiling && ceiling.next) || '' }));
            // Cancelled: back to the target's box (round 7: the focus fell to
            // the page), where the person is: this spool's, unless the save
            // moved them on (round 10: it went back to this one, and the next
            // reading typed joined this spool's).
            if (tare === null) { window.weighOutRefocus(); return; }
            details.empty = Number(tare);
            // Group 63.7: the spool's own now (the question says so), saved with
            // the reading below, so its next weigh doesn't ask again.
            details.tareTyped = Number(tare);
            // And in its cascade, which outranks the brand there too (review round 3, R3-01).
            details.cascade = Object.assign({}, details.cascade || {}, { spoolWt: Number(tare) });
            weighOutDetailsCache.set(id, details);
            r = computeRowResult(id, raw, mode);
            if (!r || r.error || r.requires_empty) {
                showToast("FCC couldn't work out the used weight from that.", 'error');
                return;
            }
        }

        // Hand off to saveSpoolWeight with a precomputed used_weight payload.
        // saveSpoolWeight's auto-archive check inspects remaining_weight, but
        // we're submitting used_weight — so compute the auto-archive verdict
        // locally and pass it explicitly via the 4th arg. The list's switch
        // itself goes too (Group 54.7), sent as `auto_archive`: both from the
        // switch as it was at Enter (review R3-1).
        const remainingAfter = Math.max(0, details.initial - r.used_weight);
        const autoArchive = switchOn === true && remainingAfter <= 0;
        // Forward this row's resolved empty-spool-weight (the just-entered tare when
        // the gross missing-tare prompt fired above, otherwise the spool/filament/
        // vendor cascade value) so the post-archive record prompt is pre-filled.
        handed = true;
        // Kept with its details for the session, so a save that fails and is made
        // again still carries it (sending the same weight again changes nothing).
        const rowUpdates = { used_weight: r.used_weight };
        if (Number(details.tareTyped) > 0) rowUpdates.spool_weight = Number(details.tareTyped);
        window.saveSpoolWeight(id, null, rowUpdates, autoArchive, details.empty,
            { archiveSwitch: switchOn, empties: remainingAfter <= 0, wasArchived: details.archived === true,
              // Group 63.6: the figures this reading was worked out from.
              basedOn: { mode, capacity: details.initial, used: details.used, screen: 'list' }, fromList: true,
              // Group 65.3: what this save was (an Additive figure is grams typed).
              weigh: weighFacts('weigh_out', mode, mode === 'additive' ? null : window.parseGramsReading(raw),
                  mode === 'gross' ? details.empty : null, false) });
    } finally {
        // Not saved after all, and scanned again while its details were read:
        // its box is open for the new reading, with what was typed for it.
        if (!handed && rescanAfterSave === id) refocusAfterFailedSave(id);
    }
};

// A weight write that failed, in the Activity Log (Group 54 review R1-3): the
// route writes a refused one only to hub.log, and a save that got no answer
// reached no log at all, so a toast missed (or under a prompt) left no record.
// One line, saying what the toast said; escaped, since the log is HTML and
// Spoolman's reason is free text.
const escWeighLog = (said) => {
    const text = String(said == null ? '' : said);
    return typeof window.escHtml === 'function' ? window.escHtml(text)
        : text.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
};
const logWeighFailure = (id, said) => {
    if (!window.logClientEvent) return;
    window.logClientEvent(`❌ Spool #${id}: ${escWeighLog(said)}`, 'ERROR');
};

// Group 54 review R4-1: a spool a weigh save archived that FCC couldn't take off
// its place (`place`, the save's `still_at`). It is archived there, which no
// in-stock reader shows, so it is said for a warning's 7 s. Since Group 63.2 the
// take-off is the save's own (/api/spool/update), FCC writes the spool down and
// keeps trying, and the one WARNING Activity Log line is the server's: the page
// writes none of its own.
// `unrecorded` (Group 63 review, round 2): FCC couldn't write the spool down either,
// so nothing retries it, and the words say what finishes it instead.
const stillPlacedWords = (id, place, unrecorded = false) => {
    const at = place ? `still at ${place}` : 'still at its place';
    return unrecorded
        ? `Spool #${id} is archived but ${at}: FCC couldn't take it off there, and couldn't note it to try `
            + 'again: weigh it to 0 g again to take it off.'
        : (place ? `Spool #${id} is archived but still at ${place}: FCC couldn't take it off there, and keeps trying.`
            : `Spool #${id} is archived, but FCC couldn't take it off its place, and keeps trying.`);
};
const warnStillPlaced = (id, place, unrecorded = false) => {
    showToast(stillPlacedWords(id, place, unrecorded), 'warning', 7000);
};

// `how` (Group 54.7; Derek, 2026-11-07, (a): "Auto-Archive 0g" off means off) is
// what the window the reading was typed in says, from each caller:
//   archiveSwitch: that window's own switch (the weigh-out list's, or the
//     Quick-Weigh's "Auto Archive & Eject if Empty (0g)"), sent as `auto_archive`
//     beside `id` and `updates`. Off, /api/spool/update keeps a spool weighed to
//     0 g in stock where it is; on, its rule (archive at 0 g) decides, also where
//     the page's own arithmetic says the spool isn't empty. The switch is sent,
//     never the per-save verdict (autoArchiveOpts).
//   empties: the save leaves 0 g by the page's own reading.
//   wasArchived: the spool was archived before the save, as the page read it
//     (it stays archived at 0 g with the switch off, so it isn't "kept in stock").
//   basedOn (Group 63.6): what the reading was worked out from, {mode, capacity,
//     used}, sent as `based_on`: the server refuses the save when what the mode
//     depends on changed since (`details_changed`), and the row's preview is drawn
//     again from the fresh figures it answers, its reading kept.
//   fromList: the save is a weigh-out row's (its row is redrawn on a refusal;
//     the Quick-Weigh, which has closed, says to weigh again).
// A caller that names no switch (an older one): the weigh-out list's switch when
// it leaves the verdict to this function, as that path always read it, else none,
// and the server's rule decides, as before.
window.saveSpoolWeight = (idStr, newWeight, updatesObj = null, autoArchiveOpts = null, emptyPrefill = null, how = null) => {
    let updates = updatesObj || {};
    if (newWeight !== null && newWeight !== "" && !isNaN(newWeight)) {
        updates.remaining_weight = parseFloat(newWeight);
    }

    if (Object.keys(updates).length === 0) return;

    const id = parseInt(idStr, 10);
    // The spool scans answered in the weigh-out list by the time the save lands:
    // after one, the empty-weight prompt isn't opened (round 8).
    const takenAtSave = scansTaken;

    // Check auto archive for the bulk weigh out modal specifically.
    // When a caller passes autoArchiveOpts explicitly (true/false), it owns
    // the decision — phase-2 used_weight flows pre-compute the verdict and
    // pass it in. When autoArchiveOpts is null, fall back to the modal-level
    // toggle + remaining_weight check (legacy bulk-weigh-out behavior).
    const autoToggle = document.getElementById('weigh-auto-archive');
    let shouldArchive = false;
    if (autoArchiveOpts !== null) {
        shouldArchive = !!autoArchiveOpts;
    } else if (autoToggle && autoToggle.checked && updates.remaining_weight !== undefined && updates.remaining_weight <= 0) {
        shouldArchive = true;
    }

    if (shouldArchive) {
        updates.archived = true;
    }

    const told = how || {};
    const archiveSwitch = typeof told.archiveSwitch === 'boolean' ? told.archiveSwitch
        : (autoArchiveOpts === null && autoToggle ? !!autoToggle.checked : null);
    const empties = typeof told.empties === 'boolean' ? told.empties
        : (updates.remaining_weight !== undefined && updates.remaining_weight <= 0);
    const wasArchived = typeof told.wasArchived === 'boolean' ? told.wasArchived : heldArchived(id);
    const request = { id: id, updates: updates };
    if (archiveSwitch !== null) request.auto_archive = archiveSwitch;
    if (told.basedOn && typeof told.basedOn === 'object') request.based_on = told.basedOn;
    // Group 65.3: what the screen did with this save ({source, mode, reading, tare,
    // tare_skipped}), so the Activity Log says whether it was a weighing and what
    // FCC expected. The server ignores one it can't read.
    if (told.weigh && typeof told.weigh === 'object') request.weigh = told.weigh;

    setProcessing(true);

    // Its row shows the save on its way (markSaving). The focus moves on from
    // its box, worked out before the box is disabled: focusNextInput looks
    // only at enabled boxes, so it found nothing and the focus fell to the
    // page, where the person's next reading went to the scan path as a spool
    // id (Group 57 review, round 6).
    const inputEl = document.querySelector(`.weigh-input[data-id="${id}"]`);
    const moveOn = focusOnFrom(inputEl);
    markSaving(id, true);
    // Where the focus went on, and what had been typed by then (K39's "hasn't
    // typed or moved since").
    let movedAt = null;

    fetch(`/api/spool/update`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(request)
    })
    .then(r => r.json())
    .then(res => {
        if (res.status === 'success') {
            // `stillAt` ({place}): the save's own take-off failed, and the spool
            // is archived on its place (Group 54 review R4-1; Group 63.2).
            const finalize = (stillAt = null) => {
                setProcessing(false);
                // Saved: a redraw from now on draws its row as any other (its
                // fade, or a scan of it, decides what comes next).
                savingIds.delete(id);
                // Group 54.7: weighed to 0 g with the switch off, the spool
                // stays in stock, and the toast says so, for a success
                // toast's 4 s (the plain one keeps showToast's default).
                const keptInStock = archiveSwitch === false && empties && !wasArchived
                    && !(res && res.auto_archived);
                // Group 63.7: an empty weight typed into the missing-tare question
                // was saved with the reading, as the spool's own.
                const tareSaved = Number.isFinite(Number(updates.spool_weight)) && Number(updates.spool_weight) > 0
                    ? `: its empty spool weight (${window.fmtGramsPrecise ? window.fmtGramsPrecise(Number(updates.spool_weight)) : updates.spool_weight} g) is saved too`
                    : '';
                if (keptInStock) {
                    showToast(`Updated Spool #${id}: 0 g left, kept in stock (Auto-Archive is off)`, 'success', 4000);
                } else if (tareSaved) {
                    showToast(`Updated Spool #${id}${tareSaved}`, 'success', 4000);
                } else {
                    showToast(`Updated Spool #${id}`, 'success');
                }
                if (stillAt) warnStillPlaced(id, stillAt.place, stillAt.unrecorded);
                // Group 42.3c: a used-up spool weighed back above 0 g whose old
                // one-spool place holds another spool now went to Unassigned instead.
                if (res && res.warning) showToast(res.warning, 'warning', 7000);
                // Group 63.1: weighed back into stock after it left a toolhead, the
                // spool moved nowhere: FCC asks where it goes (window.askRefillPlace,
                // inv_details.js), over the weigh-out list when it is up. Not once
                // a spool has been scanned in the list since the save (that spool is
                // the one being weighed now): then a note says where it came off.
                if (res && res.refill_ask && typeof res.refill_ask === 'object') {
                    const askRefill = res.refill_ask;
                    // Group 63.8 and the review (K13 / K14 / K19): in the one line of
                    // weigh questions, not while a scan is being answered or the next
                    // reading is typed, and not once a spool has been scanned since
                    // the save (askRefillPlace's own waits and note).
                    setTimeout(() => {
                        if (typeof window.askRefillPlace !== 'function') {
                            showToast(`#${id} is back in stock, Unassigned: it came off ${askRefill.place}. `
                                + 'Scan it to where you put it.', 'info', 7000);
                            return;
                        }
                        // Its host: the window on top, the weigh-out list or the window the
                        // Quick-Weigh was opened over (a spool window, the Location
                        // Manager), so Pick a place… draws Force Location's list inside it
                        // (review round 2); with no window, none. The list closes a search
                        // panel over it first, window or not (round 3). On top by its
                        // z-index (the page gives each window it shows one above the open
                        // ones, inv_core.js; round 3: the last in the page's order was the
                        // Location Manager under a spool window), a tie going to the later
                        // one; the weigh-out list too when a window is over it (round 4: a
                        // Quick-Weigh from the Location Manager opened over the list drew
                        // the list under the manager). Never a gating dialog (#confirmModal
                        // and its kin): a question's few seconds, and the refill question
                        // would close with it.
                        const zOf = (el) => {
                            try {
                                return (typeof getComputedStyle === 'function'
                                    && parseInt(getComputedStyle(el).zIndex || '0', 10)) || 0;
                            } catch (_) { return 0; }
                        };
                        const GATING = ['confirmModal', 'safetyModal', 'actionModal'];
                        const listEl = weighOutShown() ? document.getElementById('weighOutModal') : null;
                        const shownModals = Array.from(document.querySelectorAll('.modal.show'))
                            .filter((m) => m && !GATING.includes(m.id));
                        if (listEl && !shownModals.includes(listEl)) shownModals.unshift(listEl);
                        const topModal = shownModals.length
                            ? shownModals.reduce((a, b) => (zOf(b) >= zOf(a) ? b : a)) : null;
                        window.askRefillPlace(id, askRefill, {
                            host: topModal,
                            settle: scanSettled, scanPending: () => !!pendingScan,
                            waitWhile: weighReadingBeingTyped,
                            skipIf: () => scansTaken !== takenAtSave,
                        });
                    }, 400);
                }
                // Spool just auto-archived (weight hit 0) AND its filament
                // has no empty_spool_weight yet — prompt the user to record
                // the now-empty spool's weight. Fires after the toast so it
                // doesn't stack on top of weigh-out success feedback.
                // `emptyPrefill` carries the tare the user already entered
                // during a Gross weigh so this is a one-click pre-filled
                // confirm rather than a second, redundant ask.
                // Not once a spool has been scanned in the weigh-out list since
                // the save began, and not while a scan is being answered: that
                // spool is the one being weighed now, and its reading would go
                // in the prompt's box as the filament's empty weight (Group 57
                // review, rounds 8 and 9). A spool scanned while the prompt is up
                // closes it, and its Save waits while one is being answered.
                // The toast layer is under every overlay, so a spool the archive's
                // unassign left on its place is said on the prompt too, or the
                // prompt hid the warning for its whole 7 s (Group 54 review R5-1).
                if (res && res.needs_empty_weight_prompt && res.filament_id && window.showArchiveEmptyWeightPrompt) {
                    setTimeout(() => window.showArchiveEmptyWeightPrompt(id, res.filament_id, emptyPrefill,
                        { settle: scanSettled, skipIf: () => scansTaken !== takenAtSave,
                          scanPending: () => !!pendingScan,
                          // Group 63.8: not while the next reading is being typed.
                          waitWhile: weighReadingBeingTyped,
                          notice: stillAt ? stillPlacedWords(id, stillAt.place, stillAt.unrecorded) : null }), 400);
                }

                // Visual feedback that it's done, on its row as it is now (a
                // redraw may have drawn it again since the save went out).
                const rowEl = document.querySelector(`.weigh-row[data-id="${id}"]`);
                if (rowEl && rescanAfterSave === id) {
                    // Scanned again while it saved: its row stays for the next
                    // reading, its details read afresh (round 8), with what was
                    // typed for it meanwhile (round 9).
                    const held = rescanHold.held;
                    setRescan(null);
                    showAgain(id);
                    const again = boxFor(id);
                    if (again && held) { again.value = held; window.updateWeighRowPreview(again); }
                    if (again && weighOutIsUp() && weighTargetId === String(id)) again.focus();
                } else if (rowEl) {
                    rowEl.style.transition = 'opacity 0.3s';
                    rowEl.style.opacity = '0';
                    const btnEl = rowEl.querySelector('.weigh-save-btn');
                    if (btnEl) btnEl.innerText = "✅";
                    fadeTimers.set(id, setTimeout(() => {
                        fadeTimers.delete(id);
                        processedWeighIds.add(id);
                        renderWeighOutList();
                    }, 300));
                } else {
                    processedWeighIds.add(id);
                }

                // Also update the state buffer locally
                const s = state.heldSpools.find(x => x.id == id);
                if(s) {
                    if (updates.remaining_weight !== undefined) s.remaining_weight = parseFloat(updates.remaining_weight);
                    if (updates.archived) s.archived = true;
                    // Trigger instant local UI render so cards don't have to wait for the next heartbeat
                    if (window.renderBuffer) window.renderBuffer();
                }
                // Dispatch sync pulse to update other parts of the dashboard natively
                document.dispatchEvent(new CustomEvent('inventory:sync-pulse', {
                    detail: {
                        updatedSpool: {
                            id: id,
                            updates: updates
                        }
                    }
                }));
            };

            // The archive takes the spool off its place ("Auto Archive & Eject if
            // Empty") inside the save itself (Groups 63.2 / 63.4): update_spool's
            // archive edge when FCC read the spool, else the route's own take-off,
            // from the record Spoolman just answered, asking nothing about a print
            // (a spool weighed empty is in the person's hand). The page used to post
            // a second request, force_unassign, which logged a redundant "🗑️ Force
            // Unassigned" line on every weigh to empty and which a closed tab never
            // sent. A take-off that failed comes back as `still_at`: FCC wrote the
            // spool down and keeps trying, and the page says so.
            const stillAt = (typeof res.still_at === 'string' && res.still_at.trim())
                ? { place: res.still_at.trim(), unrecorded: res.still_at_unrecorded === true } : null;
            finalize(stillAt);
            
        } else if (res.status === 'details_changed') {
            // Group 63.6: the spool's figures changed since this reading was worked
            // out (a print charged it, its total was corrected): nothing was saved.
            // Its row's preview is drawn again from the fresh figures, its reading
            // kept, and its next Enter saves; the Quick-Weigh has closed, so it says
            // to weigh again. The server logged one WARNING line.
            setProcessing(false);
            const fresh = (res && res.fresh) || {};
            const cached = weighOutDetailsCache.get(id);
            if (cached) {
                if (Number.isFinite(Number(fresh.initial))) {
                    cached.initial = Number(fresh.initial);
                    cached.zeroTotal = cached.initial === 0;     // review round 2: its words
                }
                if (Number.isFinite(Number(fresh.used))) cached.used = Number(fresh.used);
                if (typeof fresh.archived === 'boolean') cached.archived = fresh.archived;
                cached.fetchedAt = Date.now();
                weighOutDetailsCache.set(id, cached);
            }
            markSaving(id, false);
            const box = told.fromList ? boxFor(id) : null;
            if (box) {
                window.updateWeighRowPreview(box);
                showToast(res.msg || `#${id}'s weight changed since this was read: check its preview and press Enter in its box again`,
                    'warning', 7000);
                if (rescanAfterSave === id) {
                    refocusAfterFailedSave(id);
                } else if (movedAt && keysTyped === movedAt.keys && weighOutIsUp()) {
                    // Group 63 review (K39): the person hasn't typed or moved since the
                    // save (the focus is where it moved it, holding what it held): the
                    // refused row's box takes the keyboard back, its reading selected,
                    // so the Enter the toast asks for saves it, not the next spool.
                    const now = document.activeElement;
                    // (The same spool's box drawn again counts as the same place:
                    // review round 2, a redraw meanwhile left the keyboard there.)
                    const same = now === movedAt.el || (!!now && movedAt.id != null && !!now.classList
                        && now.classList.contains('weigh-input') && now.dataset.id === movedAt.id);
                    const stayed = !now || now === document.body
                        || (same && !('value' in now && now.value !== movedAt.value));
                    if (stayed) {
                        weighTargetId = String(id);
                        box.focus();
                        try { box.select(); } catch (_) { /* nothing to select */ }
                    }
                }
            } else {
                showToast(`#${id}'s weight changed since this window read it, so nothing was saved: open it again to weigh it.`,
                    'warning', 7000);
            }
        } else {
            setProcessing(false);
            // Refused: the route's own reason, in words (its `msg`: "Couldn't
            // save Spool #57: Spoolman didn't answer in time.", review R4-2),
            // for an error toast's 7 s (Group 54 review R1-3: it was "Failed to
            // update weight" for 2 s, whatever the route said).
            const said = res.msg || res.error || 'Failed to update weight';
            showToast(said, 'error', 7000);
            // The log keeps the full text: the raw `error` (Spoolman's answer,
            // or requests' own words) after the words, where `msg` doesn't hold
            // it already.
            const raw = res.error ? String(res.error) : '';
            logWeighFailure(id, raw && !String(said).includes(raw) ? `${said} (${raw})` : said);
            markSaving(id, false);
            refocusAfterFailedSave(id);
        }
    })
    .catch(e => {
        setProcessing(false);
        console.error("Weigh update failed", e);
        const words = (whose) => window.fccNoAnswer(`${whose} weight was saved`, 'Check its grams before you save it again.', e);
        showToast(words(`#${id}'s`), "error", 7000);
        logWeighFailure(id, `${words('its')} (${(e && e.message) || 'no answer'})`);
        markSaving(id, false);
        refocusAfterFailedSave(id);
    });

    // Move to the next input immediately so the user can keep working while it saves
    moveOn();
    const ae = document.activeElement;
    movedAt = { el: ae, keys: keysTyped, value: ae && 'value' in ae ? ae.value : undefined,
        id: ae && ae.classList && ae.classList.contains('weigh-input') ? ae.dataset.id : undefined };
};

// The focus on from box `inputEl` as it is saved, worked out before the box is
// disabled: to the next box, or with none to the window, where keys go on
// being held for a scan or going in the target's box (Group 57 review, round
// 9: the focus fell to the page, and a reading typed before the next scan's
// answer went to the scan path as a spool id). Only from its row (its box, its
// 💾) or from nowhere (the window holding no keys for a scan): never from a
// box a scan or the person picked meanwhile (round 9: a save that read its
// details first took it from the box a scan had given it). Returns the move,
// to call once the box is disabled.
const focusOnFrom = (inputEl) => {
    const modalEl = document.getElementById('weighOutModal');
    const row = inputEl && inputEl.closest ? inputEl.closest('.weigh-row') : null;
    const ae = document.activeElement;
    const nowhere = !ae || ae === document.body || (ae === modalEl && !keyHolder());
    const here = !!inputEl && (nowhere || !!(row && row.contains(ae)));
    const next = here ? nextWeighInput(inputEl) : null;
    return () => {
        if (!here) return;
        if (next && next.isConnected && !next.disabled) next.focus();
        else if (modalEl && weighOutShown()) modalEl.focus();
    };
};

// The enabled box after this one, or the first other one after the last.
const nextWeighInput = (currentInput) => {
    const inputs = Array.from(document.querySelectorAll('.weigh-input:not(:disabled)'));
    const currentIndex = inputs.indexOf(currentInput);
    if (currentIndex === -1) return null;
    return inputs[currentIndex + 1] || inputs.find((x) => x !== currentInput) || null;
};
const focusNextInput = (currentInput) => {
    const next = nextWeighInput(currentInput);
    if (next) next.focus();
};

// Expose process scan specific to weigh out to capture commands if we want,
// but the global processScan handles adding items to state.heldSpools, which triggers the buffer-updated listener!

// Quick-Weigh — Phase 2 (Group 12) is backed by <WeightEntry>
// (modules/weight_entry.js). Renders an inline overlay (no nested Bootstrap
// modal stacking, no Swal). On submit, hands off to saveSpoolWeight()
// unchanged so the auto-archive + force-unassign chain and
// inventory:sync-pulse / buffer-updated dispatches continue to flow through
// the same authoritative call path.
window.openQuickWeigh = (spoolId) => {
    setProcessing(true);
    fetch(`/api/spool_details?id=${spoolId}`)
        .then(r => r.json())
        .then(d => {
            setProcessing(false);
            // Group 67.1: the route says why in `error` (no such spool, or FCC couldn't read it).
            if (!d || !d.id) { showToast((d && d.error) || "Spool Not Found", "error", 7000); return; }

            if (ownTotalIsZero(d)) { showToast(zeroTotalWords(d.id), 'warning', 7000); return; }
            const initial = capacityOf(d);
            const used = Number(d.used_weight) || 0;
            const cascade = {
                spoolWt: d.spool_weight,
                filamentWt: d.filament?.spool_weight,
                vendor: d.filament?.vendor,
            };
            const { value: empty, source: emptySource } = window.resolveEmptySpoolWeightSource(cascade);
            const display = d.filament
                ? [d.filament.vendor?.name, d.filament.material, d.filament.name]
                    .filter(Boolean).join(' - ') || (d.filament.name || 'Unknown')
                : 'Unknown';
            const colorHex = d.filament?.color_hex || d.color_hex || null;

            window.WeightEntry.openModal({
                title: 'Quick Weigh',
                spool: { id: d.id, initial_weight: initial, used_weight: used,
                         display, color_hex: colorHex },
                empty_spool_weight: empty,
                empty_source: emptySource,
                cascade,
                context: {
                    vendor: d.filament?.vendor?.name || '',
                    material: d.filament?.material || '',
                    color: d.filament?.name || '',
                    color_hex: colorHex,
                },
                defaultMode: 'additive',
                availableModes: ['gross', 'net', 'additive', 'set_used'],
                showAutoArchive: true,
                autoArchiveDefault: true,
                helpKey: 'quick-weigh',   // its ? (Group 55.3)
                onSubmit: (payload) => {
                    const updates = { used_weight: payload.used_weight };
                    // Group 63.7: an empty weight typed into the missing-tare question
                    // is this spool's own, saved with the reading (the question says
                    // so); it used to be kept for this window only.
                    if (Number(payload.typed_tare) > 0) updates.spool_weight = Number(payload.typed_tare);
                    // Used == initial means remaining hits zero; auto-archive
                    // gate matches the legacy behavior (auto-archive only when
                    // the toggle is on AND the spool emptied).
                    const switchOn = !!payload.auto_archive;
                    const empties = Math.max(0, initial - payload.used_weight) <= 0;
                    const autoArchive = switchOn && empties;
                    // Forward the tare WeightEntry collected (Gross-mode missing-
                    // tare prompt) so the post-archive record prompt is pre-filled.
                    // This window's own switch goes as `auto_archive` (Group 54.7),
                    // never the weigh-out list's.
                    window.saveSpoolWeight(d.id, null, updates, autoArchive, payload.empty_spool_weight,
                        { archiveSwitch: switchOn, empties, wasArchived: d.archived === true,
                          // Group 63.6: the figures this window read when it opened.
                          basedOn: { mode: payload.mode, capacity: initial, used, screen: 'quick' },
                          // Group 65.3: what this save was (an Additive figure is grams
                          // typed, no reading).
                          weigh: weighFacts('quick_weigh', payload.mode,
                              payload.mode === 'additive' ? null : payload.value,
                              payload.mode === 'gross' ? payload.empty_spool_weight : null,
                              payload.tare_skipped === true) });
                },
            });
        })
        .catch(e => {
            setProcessing(false);
            console.error(e);
            showToast("Network Error", "error");
        });
};



// Group 55.3: the list's own Enter, for its help and the full shortcut list. The
// registerShortcut shim (scripts.html) queues it until shortcuts_registry.js loads.
if (typeof window.registerShortcut === 'function') {
    window.registerShortcut({
        id: 'weigh-out-enter', scope: 'Weigh-Out',
        keys: ['Enter'],
        description: 'In a spool\'s box: save its weight and go to the next spool. In an empty box: skip to the next one.',
    });
}

// Group 63.2: the "Take it off" button on the Activity Log line that lists a spool
// a weigh archived at its place and FCC couldn't take off there (archive_takeoff.py,
// after 5 failed retries, and again after every restart while it waits). The line
// holds the button itself (the audit report's 📝 pattern), so it is in #live-logs
// and in the 📡 pill's list alike: one delegated click posts
// /api/spool/archive_takeoff {id, place} (the place its line names, review round 3)
// and toasts its answer's words, which the pill's
// list also shows on its own line (its overlay covers the toast layer). A press
// while one is out for that spool asks nothing, and so does the second click of a
// double click (`detail` 2). A real <button>: a person's Enter or Space presses it
// through the scan accumulator's rules (personMayPress). The click is
// window.fccArchiveTakeoffClick, so a hermetic harness can press it
// (tests/test_archive_takeoff_page_63_2_js.py).
(() => {
    const out = new Set();
    const say = (msg, ok, fromPill) => {
        showToast(msg, ok ? 'success' : 'warning', ok ? 4000 : 7000);
        if (fromPill && typeof window.logPillNotice === 'function') window.logPillNotice(msg);
    };
    window.fccArchiveTakeoffClick = (e) => {
        const t = e.target && e.target.closest ? e.target : null;
        const btn = t ? t.closest('.fcc-takeoff-btn') : null;
        if (!btn || !btn.closest('#live-logs, #fcc-log-pill-overlay')) return;
        e.preventDefault();
        if (e.detail > 1) return;
        const sid = parseInt(btn.getAttribute('data-takeoff-spool'), 10);
        if (!Number.isFinite(sid) || out.has(sid)) return;
        out.add(sid);
        const fromPill = !!btn.closest('#fcc-log-pill-overlay');
        if (fromPill && typeof window.logPillNotice === 'function') window.logPillNotice('');
        // The place the line names goes with it (review round 3): a spool archived
        // somewhere else now was left there on purpose, and is told so.
        const place = btn.getAttribute('data-takeoff-place');
        // A long wait, as Undo's (review round 2): one try can wait on several
        // Spoolman timeouts, and a short one said "wasn't taken off" while the
        // take-off went on and landed. No answer says it may still be going.
        (window.fetchT || fetch)('/api/spool/archive_takeoff', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(place ? { id: sid, place } : { id: sid }),
        }, 120000)
            .then((r) => r.json())
            .then((res) => say(String((res && res.msg) || `FCC couldn't take #${sid} off its place.`),
                               !!(res && res.success), fromPill),
                  () => say(`FCC didn't answer in time: it may still be taking #${sid} off. `
                      + 'The Activity Log says when it is off.', false, fromPill))
            .catch((err) => console.error(err))
            .finally(() => out.delete(sid));
    };
    document.addEventListener('click', (e) => window.fccArchiveTakeoffClick(e));
})();
