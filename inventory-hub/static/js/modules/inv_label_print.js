/* MODULE: PRINT LABELS (Group 70b.3) — FCC prints the print queue's labels on a label printer */
console.log("🚀 Loaded Module: PRINT LABELS");

// Three parts, one file:
//
// 1. window.openLabelPrint({opener, byKey}): the print queue's 🖨️ Print labels… opens a
//    window that shows every queued label as it prints (GET /api/labels/preview: FCC draws
//    each one, label_render.py), with the label printer to print on and the look. Its
//    Print posts POST /api/label_jobs {printer, keys, look}: FCC makes the print jobs, and
//    the helper on the PC that printer is plugged into (label-helper/) takes them, prints
//    them and says how it went. A label leaves the print queue only once it printed.
//    The keys sent are the keys the window drew, so a label queued while it was open is
//    left for the next print, and one FCC can't draw any more (its record is gone) goes
//    in the job all the same: FCC takes it off the print queue when the helper takes the
//    job, as 📄 Send does (label_jobs.drop_gone).
//
//    Each browser remembers the printer it last printed on (localStorage
//    fcc.labels.printer, Derek's D4, 2026-12-16: "depending on where the print request
//    comes from, it prints for the printer attached to the pc/device"). It is written
//    only when a print is made, never by a change of the dropdown (a scan's letters typed
//    on it move it). The look starts at the Label look setting (FCC's preview answer says
//    which), and can be switched for one print (Derek's D2: "if I find a bug, or soemthing
//    that doesn't look right, I can fall back to the original version").
//
//    The window takes no scan: processScan closes it (window.closeLabelPrintForScan, the
//    audit report's rule) and the scan goes on. A double press does what one did: a key
//    that opened it leaves the window's Enter and Space for DOUBLE_PRESS_MS, a pointer
//    that opened it shields the next press, and the opener opens nothing for
//    DOUBLE_PRESS_MS after the window closed. A second Print while the first is on its
//    way does nothing, and FCC leaves out a label an open job holds already, so pressing
//    Print again after an answer that never came prints nothing twice.
//
// 2. The print jobs, listed in the print queue window under its 🖨️ Print labels… button
//    (#queue-label-jobs): each open job, a failed one (a day), and the ones that printed or
//    were cancelled in the last few minutes, read from GET /api/label_jobs every POLL_MS
//    while the window is up. A job FCC is unsure of (its helper took it and never said how
//    it went) asks the person: It printed, Print again, It didn't print. A job its helper
//    says Windows is holding (its printer off, out of tape, paused...) says why, with a
//    Cancel: the helper never cancels a Windows job by itself (Derek, 2026-12-17: "letting
//    them know theres a pending print and let them decide"), so the person does, and the
//    helper cancels it in Windows' print queue at its next word.
//
//    Group 70b.7, copies one at a time (Derek, 2026-12-18: "if 3 were queued and somebody
//    realizes after the fact that maybe they clicked the print button too many times ...
//    You should probably send them individually and clear them individually. That way we
//    can cancel mid-print on the first one if they only really needed the first one"). A
//    job a new helper prints the printer's own way (`follows`) leaves the print queue copy
//    by copy, leaves out the copies a person lowered or took off while it printed, and its
//    Cancel asks first (window 'fcc-label-stop-question'): Stop keeps the labels it doesn't
//    print in the queue, or takes them off it. A job printing through Windows asks too:
//    Windows has probably sent its labels to the printer already. FCC says each of this in
//    new fields of the job (way, follows, can_cancel, done_copies, in_flight), every one
//    read as optional: an older FCC sends none, and the list keeps today's words and
//    buttons. window.labelJobFor(key) tells the print queue's list which job holds a
//    label (its mark, "🖨️ printing: 1 of 3"), and 'fcc:label-jobs-updated' on the
//    document says when the jobs changed.
//
// 3. window.renderLabelPrinters(): Settings' 🏷️ Label Printers section (openConfigModal
//    calls it): each label printer with its helper's state, its token (shown on asking,
//    copied with a button), New token… and Remove… (each asks first, opening on Cancel:
//    window.settingsDangerConfirm), and a box to add one.

(function () {
    const OVERLAY_ID = 'fcc-label-print';
    const STYLE_ID = 'fcc-label-print-style';
    const PRINTER_KEY = 'fcc.labels.printer';
    // Review checklist 2 (Group 58's figure): the second press of a double click or a
    // double Enter starts under this after the first.
    const DOUBLE_PRESS_MS = 700;
    // One read of the spools, the filaments and the locations, then each label drawn in a
    // few milliseconds: the most one preview draws (MAX_PREVIEW) takes a few seconds.
    const PREVIEW_TIMEOUT_MS = 60000;
    const PRINT_TIMEOUT_MS = 30000;
    const POLL_MS = 3000;
    const MAX_PREVIEW = 200;            // label_sources.MAX_PREVIEW
    // A helper asks FCC for work every few seconds (its ask_every_seconds, 3 by default):
    // one that hasn't for this long may not be running.
    const HELPER_QUIET_S = 30;
    // Each label is drawn 0.7rem a millimetre, so a long label shows longer than a short one.
    const MM_REM = 0.7;
    // How long the job list keeps a job that printed or was cancelled, and a failed one.
    const DONE_SHOWN_S = 600;
    const FAILED_SHOWN_S = 86400;
    const MOST_JOBS_SHOWN = 6;

    let _current = null;        // the open print window's handle
    let _closedAt = 0;          // when it last closed: its opener takes no second press
    let _printers = null;       // the last job list answer's printers (no tokens)
    let _jobs = null;           // and its jobs
    let _serverNow = null;      // its server_now (FCC's clock, seconds)
    let _readAt = 0;            // when it came, on this page's clock (performance.now())
    let _readFailed = false;    // the last read of the list failed
    let _pollTimer = null;
    let _pollOut = false;
    let _seq = 0;               // each read and each action's answer takes a number...
    let _painted = 0;           // ...and an older one never paints over a newer one
    let _jobsHtml = '';         // what the job list drew last: the same list isn't drawn again

    const esc = (v) => (typeof window.escHtml === 'function'
        ? window.escHtml(v)
        : String(v == null ? '' : v).replace(/[&<>"']/g, (c) => (
            { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
    const shield = () => { if (typeof window.fccShieldNextPress === 'function') window.fccShieldNextPress(); };
    const toast = (msg, type, ms) => { if (typeof window.showToast === 'function') window.showToast(msg, type, ms); };
    const logLine = (msg, level) => { if (typeof window.logClientEvent === 'function') window.logClientEvent(msg, level); };
    const fetchT = (url, opts, ms) => (typeof window.fetchT === 'function' ? window.fetchT(url, opts, ms) : fetch(url, opts));
    const clock = () => ((typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now());
    const post = (url, body, ms) => fetchT(url, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}),
    }, ms);
    const sentence = (s) => { const t = String(s == null ? '' : s).trim(); return !t || /[.!?…]$/.test(t) ? t : `${t}.`; };
    const countWords = (n) => (n === 1 ? '1 label' : `${n} labels`);

    // A queued label's key ("spool:57"), and how the page names it (the print queue's own
    // words: "#57", "filament #12", a place's id).
    const keyOf = (item) => `${(item && item.type) || 'spool'}:${item && item.id}`;
    // Group 70c: a label of a location's set prints as a part ("part:<LocationID>|<label>",
    // label_sets.part_key): its entry ("location:SHELF-1") and its label ("location:SHELF-1-S1",
    // "slot:BOX-1:3").
    const partOf = (key) => {
        const k = String(key == null ? '' : key);
        if (!k.startsWith('part:')) return null;
        const rest = k.slice(5);
        const bar = rest.indexOf('|');
        if (bar <= 0) return null;
        const id = rest.slice(0, bar).replace(/%7C/gi, '|').replace(/%25/g, '%');
        return { entry: `location:${id}`, id, member: rest.slice(bar + 1) };
    };
    const memberWord = (member) => {
        const m = String(member == null ? '' : member);
        if (m.startsWith('location:')) return m.slice(9);
        const s = /^slot:(.*):(\d+)$/.exec(m);
        return s ? `${s[1]} slot ${s[2]}` : m;
    };
    const nameOfKey = (key) => {
        const k = String(key == null ? '' : key);
        const i = k.indexOf(':');
        const type = i < 0 ? 'spool' : k.slice(0, i);
        const id = i < 0 ? k : k.slice(i + 1);
        if (type === 'filament') return `filament #${id}`;
        if (type === 'location') return id;
        if (type === 'part') { const p = partOf(k); return p ? memberWord(p.member) : id; }
        return `#${id}`;
    };
    // The key a drawn label's tick stands for: a set's entry for each of its labels.
    const tickKey = (lab) => (lab && lab.entry) || (lab && lab.key);
    // How many of a drawn label print: a set's label its count in the set (the print queue's
    // − and + move it while the window is up), any other its queued copies.
    const copiesOfLabel = (lab) => {
        if (lab && lab.entry) {
            const n = typeof window.queueSetCount === 'function' ? window.queueSetCount(lab.entry, lab.member) : null;
            return Number.isInteger(n) ? n : Math.max(0, Number(lab.copies) || 0);
        }
        return copiesOfKey(lab && lab.key);
    };
    // Group 70b.6: how many of a queued label print, as FCC keeps it (its `copies`, at
    // most 10, print_queue_store.MAX_COPIES); 1 unless it says more.
    const copiesOfItem = (item) => {
        const n = Number(item && item.copies);
        return Number.isInteger(n) && n > 1 ? Math.min(n, 10) : 1;
    };
    // The labels these queued labels print, their copies counted.
    const countOf = (labels) => (labels || []).reduce((s, l) => s + copiesOfItem(l), 0);
    // How many of a queued label the page's print queue holds (the print window's count).
    const copiesOfKey = (key) => (typeof window.queueCopiesOf === 'function' ? window.queueCopiesOf(key) : 1);
    // A label's name with its copies when more than one ("#57 ×2").
    const nameWithCopies = (item) => {
        const n = copiesOfItem(item);
        return `${nameOfKey(keyOf(item))}${n > 1 ? ` ×${n}` : ''}`;
    };
    const namesOf = (labels) => {
        const names = (labels || []).map(nameWithCopies);
        return names.length <= 3 ? names.join(', ') : `${names.slice(0, 3).join(', ')} and ${names.length - 3} more`;
    };
    // A slot label's number, from its code ("LOC:SHELF-1:SLOT:3").
    const slotOf = (lab) => {
        const m = /:SLOT:(\d+)$/i.exec(String(lab && lab.qr_text || ''));
        return m ? m[1] : '';
    };

    // --- What a printer's helper is doing --------------------------------------------

    // Seconds since FCC's time `at`, on FCC's clock: the page's own clock may be off.
    const _ageS = (at) => {
        if (typeof at !== 'number' || typeof _serverNow !== 'number') return null;
        return Math.max(0, _serverNow + (clock() - _readAt) / 1000 - at);
    };
    // Never in seconds (the review of Group 70b: a count of seconds redrew the whole list,
    // its buttons and its spoken region, at every poll for a minute and a half).
    const _agoWords = (s) => (s < 60 ? 'just now'
        : s < 5400 ? `${Math.max(1, Math.round(s / 60))} min ago` : `${Math.round(s / 3600)} h ago`);
    // {words, tone}: tone 'ok' or 'warn'.
    function helperState(p) {
        if (!p) return { words: '', tone: '' };
        if (p.helper_says) {
            return { words: `Its helper says the printer isn't ready: ${sentence(p.helper_says)} The labels wait until it is.`, tone: 'warn' };
        }
        const age = _ageS(p.seen_at);
        if (age == null) {
            return { words: "Its helper hasn't asked FCC for work since FCC started: start it on the PC this printer is plugged into. The labels wait for it.", tone: 'warn' };
        }
        if (age > HELPER_QUIET_S) {
            return { words: `Its helper last asked FCC for work ${_agoWords(age)}, so it may not be running. The labels wait for it.`, tone: 'warn' };
        }
        return { words: `Its helper is running: it asked FCC for work ${_agoWords(age)}.`, tone: 'ok' };
    }

    // --- Styles ------------------------------------------------------------------------

    const P = `#${OVERLAY_ID}`;
    const CSS = `
${P} .fcc-lp-panel { background:#1e1e1e; color:#fff; border:2px solid #0d6efd; border-radius:8px;
    padding:14px 16px 10px; width:min(48rem, 94vw); height:min(46rem, 88vh); box-sizing:border-box;
    display:flex; flex-direction:column; box-shadow:0 10px 40px rgba(0,0,0,.6); font-size:1rem;
    outline:none; text-align:left; }
${P} .fcc-lp-head { display:flex; align-items:center; gap:8px; flex:0 0 auto; }
${P} .fcc-lp-title { font-size:1.2em; font-weight:700; color:#fff; flex:1 1 auto; min-width:0; }
${P} .fcc-lp-head .fcc-help-corner { position:static; }
${P} .fcc-lp-close { background:transparent; border:1px solid #777; color:#fff; border-radius:6px;
    padding:2px 10px; font-size:1em; line-height:1.4; cursor:pointer; flex:0 0 auto; }
${P} .fcc-lp-close:hover, ${P} .fcc-lp-close:focus-visible { border-color:#6ea8fe; outline:none; }
${P} .fcc-lp-sub { color:#ddd; font-size:var(--fcc-fs-small); margin:4px 0 8px; flex:0 0 auto; }
${P} .fcc-lp-opts { display:flex; flex-wrap:wrap; gap:8px 16px; flex:0 0 auto; }
${P} .fcc-lp-opt { display:flex; align-items:center; gap:8px; margin:0; color:#fff; font-weight:600;
    font-size:var(--fcc-fs-row); }
${P} .fcc-lp-opt select { width:auto; min-width:12rem; max-width:22rem; background-color:#2b2b2b; color:#fff;
    border-color:#666; }
${P} .fcc-lp-state { flex:0 0 auto; margin:6px 0 0; font-size:var(--fcc-fs-small); color:#ddd; }
${P} .fcc-lp-state[data-tone="ok"] { color:#75b798; }
${P} .fcc-lp-state[data-tone="warn"] { color:#ffda6a; }
${P} .fcc-lp-hint { flex:0 0 auto; margin:2px 0 0; font-size:var(--fcc-fs-small); color:#ccc; }
${P} .fcc-lp-hint[hidden], ${P} .fcc-lp-notice[hidden] { display:none; }
${P} .fcc-lp-notice { flex:0 0 auto; margin:8px 0 0; padding:6px 10px; border-radius:6px; background:#4a3200;
    color:#ffd27a; border:1px solid #ffb74d; font-weight:bold; font-size:var(--fcc-fs-row); overflow-wrap:anywhere; }
${P} .fcc-lp-notice[data-tone="busy"] { background:#10303a; color:#bdefff; border-color:#0dcaf0; }
${P} .fcc-lp-body { overflow:auto; flex:1 1 auto; min-height:0; margin-top:8px; padding:6px 4px;
    display:flex; flex-direction:column; gap:12px; border-top:1px solid #333; border-bottom:1px solid #333; }
${P} .fcc-lp-body:focus-visible { outline:2px solid #6ea8fe; outline-offset:-2px; }
${P} .fcc-lp-wait, ${P} .fcc-lp-error { color:#ddd; font-size:var(--fcc-fs-row); padding:8px 2px; }
${P} .fcc-lp-error { color:#ffd27a; font-weight:bold; }
${P} .fcc-lp-label { margin:0; display:flex; flex-direction:column; gap:4px; }
${P} .fcc-lp-label img { display:block; max-width:100%; height:auto; border:1px solid #666; border-radius:3px;
    background:#fff; }
${P} .fcc-lp-cap { display:flex; flex-wrap:wrap; gap:2px 10px; align-items:baseline; font-size:var(--fcc-fs-row); }
${P} .fcc-lp-name { color:#fff; font-weight:700; }
${P} .fcc-lp-mm { color:#ccc; font-size:var(--fcc-fs-small); }
${P} .fcc-lp-copies { color:#9eeaf9; font-weight:700; font-size:var(--fcc-fs-small); }
${P} .fcc-lp-note { color:#ffda6a; font-size:var(--fcc-fs-small); flex-basis:100%; }
${P} .fcc-lp-held { color:#9eeaf9; font-weight:700; font-size:var(--fcc-fs-small); }
${P} .fcc-lp-gone { color:#ffda6a; font-size:var(--fcc-fs-row); padding:6px 8px; border:1px dashed #ffb74d;
    border-radius:6px; }
${P} .fcc-lp-pick { display:flex; flex-wrap:wrap; align-items:center; gap:4px 14px; flex:0 0 auto; margin:8px 0 0; }
${P} .fcc-lp-pick[hidden] { display:none; }
${P} .fcc-lp-pick-hint { color:#ccc; font-size:var(--fcc-fs-small); }
${P} .fcc-lp-tick { display:inline-flex; align-items:center; gap:6px; margin:0; cursor:pointer; color:#fff;
    font-weight:700; font-size:var(--fcc-fs-row); }
${P} .fcc-lp-tick .form-check-input { margin:0; float:none; flex:0 0 auto; width:1.2em; height:1.2em; cursor:pointer; }
${P} .fcc-lp-label[data-lp-off] img { opacity:.35; }
${P} .fcc-lp-btns { display:flex; gap:10px; justify-content:flex-end; flex-wrap:wrap; margin-top:10px; flex:0 0 auto; }
${P} .fcc-lp-foot { color:#ccc; font-size:var(--fcc-fs-small); margin-top:8px; padding-top:6px; flex:0 0 auto; }
@media (max-height: 520px) {
    ${P} .fcc-lp-sub, ${P} .fcc-lp-foot { display:none; }
}
/* A queued label's copies, its − and + in the print queue's list (Group 70b.6). */
#queueModal .fcc-queue-copies { gap:4px; }
#queueModal .fcc-queue-copy { min-width:2.2rem; font-weight:700; line-height:1.1; }
#queueModal .fcc-queue-copy[aria-disabled="true"] { opacity:.65; cursor:default; }
#queueModal .fcc-queue-copy[aria-disabled="true"]:hover { background:transparent; color:#f8f9fa; }
#queueModal .fcc-queue-copy-n { min-width:2.4rem; text-align:center; color:#fff; font-weight:700;
    font-size:var(--fcc-fs-row); }
@media (pointer: coarse) {
    #queueModal .fcc-queue-copy { min-width:44px; min-height:44px; }
}
/* Group 70b.7: a queued label a print job holds says so ("🖨️ printing: 1 of 3"), and a row
   whose last copy printed while its job is still open stays, ✓ printed, with no buttons. */
#queueModal .fcc-queue-label { min-width:0; overflow:hidden; }
#queueModal .fcc-queue-mark { display:block; align-self:flex-start; margin-top:2px; font-size:var(--fcc-fs-label);
    font-weight:700; color:#9eeaf9; white-space:normal; overflow-wrap:break-word; max-width:100%; }
#queueModal .fcc-queue-mark[data-tone="wait"] { color:#ced4da; }
#queueModal .fcc-queue-mark[data-tone="ask"] { color:#ffda6a; }
#queueModal .fcc-queue-mark[data-tone="done"] { color:#75b798; }
#queueModal .fcc-queue-row[data-queue-done] { box-shadow:inset 3px 0 0 #75b798; }  /* never a border: the row keeps its size */
#queueModal .fcc-queue-row[data-queue-done] .fcc-queue-text,
#queueModal .fcc-queue-row[data-queue-done] .text-info { color:#adb5bd !important; }
#queueModal .fcc-queue-row[data-queue-done] .fcc-queue-swatch { opacity:.5; }
/* Cancel on a job being printed asks first (Group 70b.7). */
#fcc-label-stop-question .fcc-ls-panel { position:relative; background:#1e1e1e; color:#fff; border:2px solid #ffb74d;
    border-radius:8px; padding:16px 20px 10px; width:min(36rem, 94vw); box-sizing:border-box; text-align:left;
    box-shadow:0 10px 40px rgba(0,0,0,.6); font-size:1rem; }
#fcc-label-stop-question .fcc-ls-title { font-size:1.2em; font-weight:700; color:#fff; margin:0 0 6px; padding-right:2.4rem; }
#fcc-label-stop-question .fcc-ls-job { color:#ddd; font-size:var(--fcc-fs-small); margin:0 0 8px; overflow-wrap:anywhere; }
#fcc-label-stop-question .fcc-ls-words { color:#fff; font-size:var(--fcc-fs-row); margin:0 0 12px; overflow-wrap:anywhere; }
#fcc-label-stop-question .fcc-ls-btns { display:flex; flex-wrap:wrap; gap:8px; }
#fcc-label-stop-question .fcc-ls-btns .btn { font-weight:700; color:#fff; border:1px solid transparent; }
#fcc-label-stop-question .fcc-ls-btns .fcc-ls-go { background-color:#0b5ed7; border-color:#6ea8fe; }
#fcc-label-stop-question .fcc-ls-btns .fcc-ls-off { background-color:#842029; border-color:#ea868f; }
#fcc-label-stop-question .fcc-ls-btns .fcc-ls-no { background-color:#495057; border-color:#adb5bd; }
#fcc-label-stop-question .fcc-ls-btns .btn:focus-visible,
#fcc-label-stop-question .fcc-ls-btns .btn.kb-active { outline:3px solid #ffda6a; outline-offset:2px; }
#fcc-label-stop-question .fcc-ls-foot { color:#ccc; font-size:var(--fcc-fs-small); margin-top:10px; }
/* Group 70c: every queued row's buttons on a line of their own under its words; a set folded,
   its summary line opening it; its labels nested, each level's └ under its parent's 📍; T on a
   desktop (the ID, its name under it), W on a phone ("ID — name", wrapped); the list scrolls. */
#queueModal #queue-list-items { max-height:min(52vh, 34rem); overflow-y:auto; }
#queueModal .fcc-queue-row, #queueModal .fcc-queue-member { display:block; --fcc-q-step:1.5rem; }
#queueModal .fcc-q-words { display:flex; align-items:flex-start; min-width:0; }
#queueModal .fcc-q-words .fcc-queue-text { min-width:0; white-space:normal; overflow-wrap:anywhere; }
#queueModal .fcc-q-pin, #queueModal .fcc-q-guide { display:inline-block; width:var(--fcc-q-step); flex-shrink:0; }
#queueModal .fcc-q-guide { color:#adb5bd; padding-left:.2rem; }
#queueModal .fcc-q-t { display:flex; flex-direction:column; min-width:0; }
#queueModal .fcc-q-w { display:none; }
#queueModal .fcc-q-id { color:#fff; }
#queueModal .fcc-q-sub { color:#ced4da; font-size:var(--fcc-fs-small); }
@media (max-width: 575.98px) {
    #queueModal .fcc-q-t { display:none; }
    #queueModal .fcc-q-w { display:inline; }
}
#queueModal .fcc-q-sum { display:block; text-align:left; margin:.2rem 0 0 var(--fcc-q-step); padding:.15rem 0;
    font-size:var(--fcc-fs-small); font-weight:700; color:#6edff6; border:0; background:none; white-space:normal; }
#queueModal .fcc-q-sum-text { color:#ced4da; }
#queueModal button.fcc-q-sum:focus-visible { outline:3px solid #ffda6a; outline-offset:2px; }
#queueModal .fcc-q-unread { display:block; margin:.2rem 0 0 var(--fcc-q-step); color:#ffda6a;
    font-size:var(--fcc-fs-small); }
#queueModal .fcc-q-also { display:block; margin:.1rem 0 0 calc(2 * var(--fcc-q-step)); color:#ced4da;
    font-size:var(--fcc-fs-small); }
#queueModal .fcc-q-btnrow { display:flex; align-items:center; justify-content:flex-end; margin-top:.35rem; }
#queueModal .fcc-q-rm-gap { display:inline-block; width:2.35rem; margin-left:.5rem; flex-shrink:0; }
#queueModal .fcc-q-change { margin:0 auto 0 var(--fcc-q-step); white-space:nowrap; }
#queueModal .fcc-q-own { margin-right:.5rem; color:#ced4da; font-size:var(--fcc-fs-small); }
#queueModal .fcc-queue-member { padding-left:calc(1rem + (var(--fcc-q-level, 1) - 1) * var(--fcc-q-step)); }
#queueModal .fcc-q-caption { color:#ced4da; font-size:var(--fcc-fs-small); font-weight:700; }
#queueModal .fcc-queue-off .fcc-q-id, #queueModal .fcc-queue-off .fcc-q-w,
#queueModal .fcc-queue-off .fcc-queue-copy-n { color:#adb5bd !important; }
/* The print window: a set's labels under its one tick (Group 70c). */
.fcc-lp-set-sum { display:block; color:#ced4da; font-size:var(--fcc-fs-small); margin:2px 0 4px; }
.fcc-lp-label[data-lp-zero] img { opacity:.35; }
/* The print queue window's copy of This Browser's Label print buttons (Group 70b.6). */
#queueModal .fcc-queue-printpref label { color:#fff; font-size:var(--fcc-fs-row); }
#queueModal .fcc-queue-printpref-note { color:#ccc; font-size:var(--fcc-fs-small); }
/* The print jobs, in the print queue window (#queue-label-jobs). */
#queue-label-jobs[hidden] { display:none; }
#queue-label-jobs .fcc-lj-head { color:#ddd; font-size:var(--fcc-fs-small); font-weight:700; margin:0 0 4px; }
#queue-label-jobs .fcc-lj-row { display:flex; gap:8px; align-items:flex-start; justify-content:space-between;
    flex-wrap:wrap; padding:6px 8px; margin:0 0 6px; border:1px solid #555; border-radius:6px; background:#1b1e21; }
#queue-label-jobs .fcc-lj-main { flex:1 1 14rem; min-width:0; font-size:var(--fcc-fs-row); color:#fff;
    overflow-wrap:anywhere; }
#queue-label-jobs .fcc-lj-state { font-weight:700; }
#queue-label-jobs .fcc-lj-row[data-lj-state="waiting"] .fcc-lj-state,
#queue-label-jobs .fcc-lj-row[data-lj-state="taken"] .fcc-lj-state { color:#6edff6; }
#queue-label-jobs .fcc-lj-row[data-lj-state="unsure"],
#queue-label-jobs .fcc-lj-row[data-lj-held="1"] { border-color:#ffb74d; }
#queue-label-jobs .fcc-lj-row[data-lj-state="unsure"] .fcc-lj-state,
#queue-label-jobs .fcc-lj-row[data-lj-held="1"] .fcc-lj-state { color:#ffda6a; }
#queue-label-jobs .fcc-lj-row[data-lj-state="failed"] { border-color:#ea868f; }
#queue-label-jobs .fcc-lj-row[data-lj-state="failed"] .fcc-lj-state { color:#ea868f; }
#queue-label-jobs .fcc-lj-row[data-lj-state="printed"] .fcc-lj-state { color:#75b798; }
#queue-label-jobs .fcc-lj-row[data-lj-state="cancelled"] .fcc-lj-state { color:#ced4da; }
#queue-label-jobs .fcc-lj-words { color:#ddd; font-size:var(--fcc-fs-small); margin-top:2px; }
#queue-label-jobs .fcc-lj-acts { display:flex; gap:6px; flex-wrap:wrap; flex:0 0 auto; }
#queue-label-jobs .fcc-lj-more, #queue-label-jobs .fcc-lj-stale { color:#ccc; font-size:var(--fcc-fs-small); }
#queue-label-jobs .fcc-lj-stale { color:#ffda6a; }
/* Settings' label printers (#config-label-printers). */
#config-label-printers .fcc-lps-intro { color:#ddd; font-size:var(--fcc-fs-small); margin:0 0 10px; }
#config-label-printers .fcc-lps-printer { border:1px solid #555; border-radius:6px; padding:8px 10px; margin:0 0 10px;
    background:#121212; }
#config-label-printers .fcc-lps-row { display:flex; flex-wrap:wrap; gap:6px 8px; align-items:center; margin:0 0 6px; }
#config-label-printers .fcc-lps-label { color:#fff; font-weight:600; font-size:var(--fcc-fs-row); min-width:4.5rem; margin:0; }
#config-label-printers .fcc-lps-row input { flex:1 1 12rem; min-width:0; width:auto; background-color:#2b2b2b; color:#fff;
    border-color:#666; }
#config-label-printers .fcc-lps-row input[readonly] { font-family:monospace; }
#config-label-printers .fcc-lps-state { font-size:var(--fcc-fs-small); color:#ddd; margin:0 0 6px; }
#config-label-printers .fcc-lps-state[data-tone="ok"] { color:#75b798; }
#config-label-printers .fcc-lps-state[data-tone="warn"] { color:#ffda6a; }
#config-label-printers .fcc-lps-none { color:#ddd; font-size:var(--fcc-fs-row); margin:0 0 10px; }
#config-label-printers .fcc-lps-add { display:flex; flex-wrap:wrap; gap:6px 8px; align-items:center; }
#config-label-printers .fcc-lps-add input { flex:1 1 12rem; min-width:0; width:auto; background-color:#2b2b2b; color:#fff;
    border-color:#666; }
#config-label-printers .fcc-lps-add input::placeholder { color:#aaa; }
#config-label-printers .fcc-lps-notice { margin:8px 0 0; padding:6px 10px; border-radius:6px; background:#10303a;
    color:#bdefff; border:1px solid #0dcaf0; font-size:var(--fcc-fs-row); overflow-wrap:anywhere; }
#config-label-printers .fcc-lps-notice[data-tone="warn"] { background:#4a3200; color:#ffd27a; border-color:#ffb74d; font-weight:bold; }
#config-label-printers .fcc-lps-notice[hidden] { display:none; }
`;

    function _ensureStyle() {
        if (typeof document === 'undefined' || document.getElementById(STYLE_ID) || !document.head) return;
        const st = document.createElement('style');
        st.id = STYLE_ID;
        st.textContent = CSS;
        document.head.appendChild(st);
    }

    // --- The print jobs (the print queue window's list) ---------------------------------

    const _queueShown = () => {
        const el = document.getElementById('queueModal');
        return !!(el && el.classList.contains('show'));
    };

    function _take(data, seq) {
        if (seq < _painted) return false;
        _painted = seq;
        _jobs = data.jobs;
        _printers = data.printers;
        _serverNow = typeof data.server_now === 'number' ? data.server_now : null;
        _readAt = clock();
        _readFailed = false;
        return true;
    }

    let _pollPromise = null;
    function _pollJobs() {
        // A read on its way answers this call too: a print at once waits for the printers.
        if (_pollOut) return _pollPromise || Promise.resolve();
        _pollOut = true;
        const seq = ++_seq;
        _pollPromise = Promise.resolve()
            .then(() => fetchT('/api/label_jobs', {}, 10000))
            .then((r) => r.json())
            .then((data) => {
                if (!data || !Array.isArray(data.jobs) || !Array.isArray(data.printers)) throw new Error('no jobs in the answer');
                _take(data, seq);
            })
            .catch(() => { if (seq >= _painted) _readFailed = true; })
            .finally(() => {
                _pollOut = false;
                _paintJobs();
                if (_current) _paintPrinter(_current);
            });
        return _pollPromise;
    }

    function _stopPoll() {
        if (_pollTimer) { clearInterval(_pollTimer); _pollTimer = null; }
    }
    function _startPoll() {
        _ensureStyle();
        _pollJobs();
        if (_pollTimer) return;
        _pollTimer = setInterval(() => {
            if (!_queueShown() && !_current) { _stopPoll(); return; }
            _pollJobs();
        }, POLL_MS);
    }

    // Which jobs the list shows: every open one, a failed one for a day, and one that
    // printed or was cancelled for a few minutes; newest first, at most MOST_JOBS_SHOWN.
    function _shownJobs() {
        const all = Array.isArray(_jobs) ? _jobs : [];
        const open = new Set(['waiting', 'taken', 'unsure']);
        const shown = all.filter((j) => {
            if (!j || typeof j !== 'object') return false;
            if (open.has(j.state)) return true;
            const age = _ageS(typeof j.done_at === 'number' ? j.done_at : j.made_at);
            if (age == null) return false;
            return j.state === 'failed' ? age < FAILED_SHOWN_S : age < DONE_SHOWN_S;
        });
        // A job that asks the person (one FCC is unsure of, or one Windows holds) comes
        // first, so it is never one of the "older jobs" the list leaves out (the review of
        // Group 70b); the rest keep FCC's order.
        const asks = (j) => j.state === 'unsure' || _held(j);
        return shown.filter(asks).concat(shown.filter((j) => !asks(j)));
    }

    // A job its helper says Windows is holding, that nobody has cancelled yet.
    const _held = (j) => !!(j && j.state === 'taken' && typeof j.held === 'string' && j.held && !j.cancel_asked);

    // --- Group 70b.7: what FCC says of a job printed copy by copy -------------------------
    //
    // public(job)'s new fields, each read as optional (an older FCC sends none of them, and
    // the list keeps today's words and buttons): `way` ('commands', the printer's own
    // commands, or 'driver', through Windows), `follows` (a new helper prints it the
    // printer's own way: each copy leaves the print queue as the printer finishes it, and
    // the job can stop part-way), `can_cancel` (what Cancel may do now), `done_copies`
    // ([{key, copies, printed, left_out, taken_off, stays, finishing}], in print order:
    // `finishing`, among `stays`, the copies its printer has already, which print whatever a
    // stop does) and `in_flight` ({key, copy, part, parts, nth}: the label its helper was
    // handed last, `nth` its place among the job's copies that print). The review of Group
    // 70b.7: after the helper's first word two copies are under way, the one printed and not
    // yet cut and the one sent after it, so the words come from `finishing` and `nth`.
    const OPEN_STATES = new Set(['waiting', 'taken', 'unsure']);
    const _way = (j) => (j && (j.way === 'commands' || j.way === 'driver') ? j.way : '');
    const _follows = (j) => !!(j && j.follows === true);
    const _num = (v) => (typeof v === 'number' && isFinite(v) && v > 0 ? Math.floor(v) : 0);
    const _doneCopies = (j) => (j && Array.isArray(j.done_copies)
        ? j.done_copies.filter((d) => d && typeof d === 'object' && typeof d.key === 'string') : null);
    const _flight = (j) => {
        const f = j && j.in_flight;
        return f && typeof f === 'object' && typeof f.key === 'string' ? f : null;
    };
    // done_copies added up; null when FCC sent none.
    function _doneSum(j) {
        const dc = _doneCopies(j);
        if (!dc || !dc.length) return null;
        const s = { total: 0, printed: 0, left_out: 0, taken_off: 0, stays: 0 };
        dc.forEach((d) => {
            s.total += _num(d.copies);
            s.printed += _num(d.printed);
            s.left_out += _num(d.left_out);
            s.taken_off += _num(d.taken_off);
            s.stays += _num(d.stays);
        });
        return s;
    }
    const _ordinal = (n) => {
        const v = n % 100;
        const end = (v >= 11 && v <= 13) ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' }[n % 10] || 'th');
        return `${n}${end}`;
    };
    // A list of names, three at most ("#57 ×2, #58 and 2 more").
    const _listOf = (names) => (names.length <= 3 ? names.join(', ')
        : `${names.slice(0, 3).join(', ')} and ${names.length - 3} more`);
    // `n` copies of a label a job holds `d.copies` of: "#57 ×2", "1 copy of #57", or "#58"
    // for a label the job prints once.
    const _copiesOf = (d, n) => {
        const name = nameOfKey(d.key);
        if (_num(d.copies) <= 1) return name;
        return n === 1 ? `1 copy of ${name}` : `${name} ×${n}`;
    };
    // A job its helper took the printer's own way, with an older helper: it prints every
    // copy, and its Cancel can't stop it part-way (FCC refuses: not_cancellable).
    const OLD_HELPER_WORDS = "Its helper can't stop a job part-way: update the label helper on the PC the printer is plugged into.";
    // (A helper FCC names as new, `helper` 2 or more, isn't one: its job reads `follows` false
    // only until FCC has stored what it prints.)
    const _oldHelper = (j) => !!(j && j.state === 'taken' && !j.cancel_asked && _way(j) === 'commands'
        && j.follows === false && !(typeof j.helper === 'number' && j.helper >= 2));

    // Why FCC left a label's copies out: FCC's own word when it sends one (`why`), else what
    // the print queue showed when this page first saw them left out (FCC leaves out the
    // copies past the queue's count: a label still queued was lowered, one gone was taken
    // off), kept, so a copy printed since never changes it.
    const _whyKept = new Map();
    function _leftOutWhy(j, d) {
        if (d.why === 'lowered') return 'its count was lowered';
        if (d.why === 'removed') return 'it was taken off the print queue';
        if (d.why === 'changed') return 'its place changed in the locations file';
        const memo = `${j.id}\u0001${d.key}`;
        if (!_whyKept.has(memo)) {
            if (!Array.isArray(window.labelQueue)) return '';
            _whyKept.set(memo, window.labelQueue.some((it) => it && keyOf(it) === d.key)
                ? 'its count was lowered' : 'it was taken off the print queue');
        }
        return _whyKept.get(memo);
    }

    // How far a job printed copy by copy has got (" · 1 printed, printing the 2nd"), and
    // the copies it leaves out ("; #57's other 2 left out (its count was lowered)"); null
    // for any other job, whose words are _progressWords'. The copy it is on is FCC's
    // `in_flight.nth`, and every copy before it has printed (the first may still be being
    // cut); an older FCC sends no `nth`, and the copy after those cut is the guess.
    function _copyProgress(j) {
        const dc = _doneCopies(j);
        if (!_follows(j) || !dc || j.state !== 'taken') return null;
        const cut = dc.reduce((s, d) => s + _num(d.printed), 0);
        const f = _flight(j);
        const nth = f ? (_num(f.nth) || cut + 1) : 0;
        const printed = f ? Math.max(cut, nth - 1) : cut;
        let where = '';
        if (f) {
            where = `printing the ${_ordinal(nth)}`;
            const parts = _num(f.parts);
            const part = _num(f.part);
            if (parts > 1) where += part === 0 ? ' (its own label)' : ` (slot label ${part} of ${parts - 1})`;
        }
        let words = [printed ? `${printed} printed` : '', where].filter(Boolean).join(', ');
        const out = dc.filter((d) => _num(d.left_out) > 0).map((d) => {
            const n = _num(d.left_out);
            const other = _num(d.printed) > 0 || _num(d.stays) > 0 || (f && f.key === d.key);
            const what = other ? `${nameOfKey(d.key)}'s other ${n}` : _copiesOf(d, n);
            const why = _leftOutWhy(j, d);
            return `${what} left out${why ? ` (${why})` : ''}`;
        });
        if (out.length) words = words ? `${words}; ${out.join(', ')}` : out.join(', ');
        return words ? ` · ${words}` : '';
    }

    function _jobHead(j) {
        const on = `“${j.printer_name || 'a label printer'}”`;
        switch (j.state) {
        case 'waiting': return `🖨️ Waiting for ${on}`;
        case 'taken':
            if (j.cancel_asked) {
                if (_way(j) === 'commands') return '🚫 Stopping after the labels the printer has';
                if (_way(j) === 'driver') return '🚫 Cancelling in Windows';
                return `🚫 Cancelling on ${on}`;
            }
            return j.held ? `⏸️ Held by Windows for ${on}` : `⏳ Printing on ${on}`;
        case 'unsure': return `❓ May have printed on ${on}`;
        case 'failed': return `❌ Didn't print on ${on}`;
        case 'printed': return `✅ Printed on ${on}`;
        case 'cancelled': return '🚫 Cancelled';
        default: return String(j.state || '');
        }
    }

    function _jobActs(j) {
        // `ask`: the press asks first (Group 70b.7's question), never posting by itself.
        const b = (act, label, cls, title, ask) => `<button type="button" class="btn btn-sm ${cls}" data-lj-act="${act}"${
            ask ? ` data-lj-ask="${ask}"` : ''} title="${esc(title)}">${esc(label)}</button>`;
        const heldCancel = () => b('cancel', 'Cancel', 'btn-outline-light',
            "Cancel this job: its helper cancels it in Windows' print queue. Its labels stay in the print queue.");
        switch (j.state) {
        case 'waiting':
            if (j.can_cancel === false) return '';
            return b('cancel', 'Cancel', 'btn-outline-light', 'Cancel this job before its printer takes it. Its labels stay in the print queue.');
        case 'taken':
            if (j.cancel_asked) return '';
            // An older FCC (no can_cancel): only a job Windows is holding has a Cancel.
            if (typeof j.can_cancel !== 'boolean') return _held(j) ? heldCancel() : '';
            if (!j.can_cancel) return '';
            if (_held(j)) return heldCancel();
            if (_follows(j)) {
                return b('cancel', 'Cancel', 'btn-outline-light',
                    "Stop this job once the printer has printed the labels it already has. FCC asks first what to do with the labels it doesn't print.", 'follows');
            }
            if (_way(j) === 'driver') {
                return b('cancel', 'Cancel', 'btn-outline-light',
                    "Cancel this job in Windows' print queue. FCC asks first: Windows may have sent its labels to the printer already.", 'driver');
            }
            return b('cancel', 'Cancel', 'btn-outline-light', 'Cancel this job. Its labels stay in the print queue.');
        case 'unsure':
            // A job printed copy by copy: the copies that printed have left the print queue
            // already, and the buttons answer for the labels FCC couldn't confirm.
            if (_follows(j)) {
                // A stop that took the labels it wouldn't print off the queue took the ones never
                // sent with it (the check of the review of Group 70b.7: the titles said they
                // stay, and that some printed when none had).
                const tookOff = !!j.cancel_take_off;
                const sum = _doneSum(j);
                const printedSome = !!(sum && sum.printed > 0);
                const gone = printedSome && tookOff ? ' The ones that printed, and the ones your stop took off, have left it already.'
                    : printedSome ? ' The ones that printed have left it already.'
                        : tookOff ? ' The ones your stop took off have left it already.' : '';
                return b('printed', 'It printed', 'btn-success',
                    "The labels FCC couldn't confirm came out: they leave the print queue."
                    + (tookOff ? ' The ones your stop took off have left it already.' : ' The ones never sent stay.'))
                    + b('again', 'Print again', 'btn-outline-info', 'Send the labels still in the print queue to the printer again.')
                    + b('cancel', "It didn't print", 'btn-outline-light',
                        "The labels FCC couldn't confirm didn't come out: the job is closed and they stay in the print queue." + gone);
            }
            return b('printed', 'It printed', 'btn-success', 'The labels came out: they leave the print queue.')
                + b('again', 'Print again', 'btn-outline-info', 'Send the labels still in the print queue to the printer again.')
                + b('cancel', "It didn't print", 'btn-outline-light', 'Nothing came out: the job is closed and its labels stay in the print queue.');
        case 'failed':
            return b('again', 'Print again', 'btn-outline-info', 'Send the labels still in the print queue to the printer again.');
        default:
            return '';
        }
    }

    // How far its helper last said a job it is printing has got (Group 70b.5: it says so
    // after each label): " · 3 of 12 printed so far", or '' before its first word.
    function _progressWords(j) {
        const p = j && j.state === 'taken' && j.progress && typeof j.progress === 'object' ? j.progress : null;
        if (!p || typeof p.printed !== 'number' || !isFinite(p.printed) || p.printed < 0) return '';
        const of = typeof p.of === 'number' && isFinite(p.of) && p.of > 0 ? ` of ${Math.floor(p.of)}` : '';
        return ` · ${Math.floor(p.printed)}${of} printed so far`;
    }

    // The words after a job's head: "3 labels (#57 ×3)", then how far it has got.
    function _jobWhat(j) {
        const labels = Array.isArray(j.labels) ? j.labels : [];
        const copyWords = _copyProgress(j);
        return `${countWords(countOf(labels))} (${namesOf(labels)})${copyWords == null ? _progressWords(j) : copyWords}`;
    }

    function _jobHtml(j) {
        const age = _ageS(typeof j.done_at === 'number' ? j.done_at : j.made_at);
        const when = (j.state === 'printed' || j.state === 'cancelled') && age != null ? ` · ${_agoWords(age)}` : '';
        const said = _held(j)
            ? `Windows is holding it: ${sentence(j.held)} It prints once the printer is ready.` : (j.words || '');
        const lines = [said ? sentence(said) : '', _oldHelper(j) ? OLD_HELPER_WORDS : ''].filter(Boolean);
        const words = lines.map((t) => `<div class="fcc-lj-words">${esc(t)}</div>`).join('');
        const acts = _jobActs(j);
        const labels = Array.isArray(j.labels) ? j.labels : [];
        const copyWords = _copyProgress(j);
        const progress = copyWords == null ? _progressWords(j) : copyWords;
        return `<div class="fcc-lj-row" data-lj-id="${esc(j.id)}" data-lj-state="${esc(j.state)}"${_held(j) ? ' data-lj-held="1"' : ''}>
            <div class="fcc-lj-main"><span class="fcc-lj-state">${esc(_jobHead(j))}</span>:
                ${esc(countWords(countOf(labels)))} (${esc(namesOf(labels))})${esc(when)}${esc(progress)}${words}</div>
            ${acts ? `<div class="fcc-lj-acts">${acts}</div>` : ''}
        </div>`;
    }

    // The open jobs as they were last told: the print queue's list and the print window
    // follow them (their marks, the labels a job holds), so each hears when they change.
    let _jobsSig = '';
    function _noteJobsChanged() {
        const open = (Array.isArray(_jobs) ? _jobs : []).filter((j) => j && OPEN_STATES.has(j.state));
        const sig = JSON.stringify(open.map((j) => [j.id, j.state, j.way, j.follows, j.can_cancel, j.cancel_asked,
            j.held, j.printer_name, j.labels, j.done_copies, j.in_flight]));
        if (sig === _jobsSig) return;
        _jobsSig = sig;
        if (_current) _paintTicks(_current);
        try { document.dispatchEvent(new CustomEvent('fcc:label-jobs-updated')); } catch (_) { /* noop */ }
    }

    function _paintJobs() {
        _noteJobsChanged();
        _refreshStop();
        const box = document.getElementById('queue-label-jobs');
        if (!box) return;
        const shown = _shownJobs();
        if (!shown.length && !_readFailed) {
            box.hidden = true;
            box.innerHTML = '';
            _jobsHtml = '';
            return;
        }
        // The keyboard stays on the same button of the same job through a redraw.
        const a = document.activeElement;
        const keep = a && box.contains(a) && a.dataset && a.dataset.ljAct
            ? { id: a.closest('[data-lj-id]') && a.closest('[data-lj-id]').dataset.ljId, act: a.dataset.ljAct } : null;
        const rows = shown.slice(0, MOST_JOBS_SHOWN).map(_jobHtml).join('');
        const more = shown.length > MOST_JOBS_SHOWN
            ? `<div class="fcc-lj-more">and ${shown.length - MOST_JOBS_SHOWN} older ${shown.length - MOST_JOBS_SHOWN === 1 ? 'job' : 'jobs'}</div>` : '';
        const stale = _readFailed
            ? `<div class="fcc-lj-stale">FCC didn't answer just now, so this list may be out of date.</div>` : '';
        const html = `<div class="fcc-lj-head">Print jobs</div>${rows}${more}${stale}`;
        if (_jobsHtml === html && box.innerHTML) { box.hidden = false; return; }
        _jobsHtml = html;
        box.innerHTML = html;
        box.hidden = false;
        if (keep && keep.id) {
            const row = Array.from(box.querySelectorAll('[data-lj-id]')).find((r) => r.dataset.ljId === keep.id);
            const btn = row && row.querySelector(`[data-lj-act="${keep.act}"]`);
            if (btn) { try { btn.focus({ preventScroll: true }); } catch (_) { /* noop */ } }
        }
    }

    // "its label stays" / "its 3 labels stay"
    const _stays = (job) => { const n = countOf(job.labels); return n === 1 ? 'its label stays' : `its ${n} labels stay`; };
    // Group 70b.7: the names of a job's copies of one kind ('stays', 'taken_off'), counted
    // by done_copies: "#57 ×2, #58"; with `other`, a label some of whose copies printed reads
    // "#57's other 2". `_oneDone`: exactly one label has copies of that kind (its verb).
    const _doneOf = (job, field) => (_doneCopies(job) || []).filter((d) => _num(d[field]) > 0);
    const _namesOfDone = (job, field, other) => _listOf(_doneOf(job, field).map((d) => {
        const n = _num(d[field]);
        if (other && _num(d.printed) > 0) return `${nameOfKey(d.key)}'s other ${n === 1 ? 'one' : n}`;
        return _copiesOf(d, n);
    }));
    const _oneDone = (job, field) => _doneOf(job, field).length === 1;
    const DONE_WORDS = {
        cancel: (job) => {
            const d = _doneSum(job);
            if (job.state === 'cancelled') {
                // It didn't print, on a job printed copy by copy: FCC's words name what stays and
                // what a stop took off (the check of the review of Group 70b.7: "its 3 labels
                // stay" after a stop had taken one off).
                if (_follows(job) && typeof job.words === 'string' && job.words) return job.words;
                // One that printed part of its labels is never "cancelled: its labels stay".
                if (d && d.printed > 0) {
                    const rest = d.taken_off > 0 ? `you took ${_namesOfDone(job, 'taken_off', true)} off the print queue`
                        : (d.stays > 0 ? `${_namesOfDone(job, 'stays')} ${_oneDone(job, 'stays') ? 'stays' : 'stay'} in the print queue` : '');
                    return `Cancelled after ${d.printed} of its ${countWords(d.total)} printed${rest ? `: ${rest}` : ''}.`;
                }
                if (d && d.taken_off > 0 && !d.stays) return `Cancelled: you took ${_namesOfDone(job, 'taken_off')} off the print queue.`;
                return `Cancelled: ${_stays(job)} in the print queue.`;
            }
            if (job.state === 'printed') return 'Printed before your Cancel reached its helper.';
            if (job.state === 'taken' && job.cancel_asked) {
                if (_way(job) === 'commands') {
                    return job.cancel_take_off
                        ? "Stopping once the printer has printed the labels it already has: you took the labels it doesn't print off the print queue."
                        : "Stopping once the printer has printed the labels it already has: the labels it doesn't print stay in the print queue.";
                }
                if (_way(job) === 'driver' && !job.held) {
                    return "Cancelling: its helper cancels it in Windows' print queue. Windows has probably sent its labels to "
                        + 'the printer already, so they may all print: FCC then asks you whether it printed.';
                }
                return `Cancelling: its helper cancels it in Windows' print queue, and ${_stays(job)} in the print queue.`;
            }
            return 'Cancelled.';
        },
        again: (job) => `Printing ${countWords(countOf(job.labels))} again on “${job.printer_name}”.`,
        printed: (job) => {
            // A job printed copy by copy: only the labels FCC couldn't confirm leave (the one
            // printing and the one sent after it), and the ones never sent stay. FCC's own
            // words name them (mark_printed); the review of Group 70b.7: the page named the
            // label its helper was handed next, which was the one that stayed.
            if (_follows(job) && typeof job.words === 'string' && job.words) return job.words;
            const d = _doneSum(job);
            if (d && d.stays > 0) {
                return "Marked printed: the labels FCC couldn't confirm left the print queue; "
                    + `${d.stays === 1 ? 'the other one stays' : `the other ${d.stays} stay`}.`;
            }
            return `Marked printed: its ${countWords(countOf(job.labels))} left the print queue.`;
        },
    };

    async function _jobAction(btn) {
        const row = btn.closest('[data-lj-id]');
        const jid = row ? row.dataset.ljId : '';
        const act = btn.dataset.ljAct;
        if (!jid || !DONE_WORDS[act] || btn.disabled) return;
        await _postJobAct(jid, act, {}, row);
    }

    // A job's row in the print queue's list now (it is drawn again as the job moves on).
    const _rowOf = (jid) => {
        const box = document.getElementById('queue-label-jobs');
        return box ? Array.from(box.querySelectorAll('[data-lj-id]')).find((r) => r.dataset.ljId === jid) || null : null;
    };

    // One action on a job (cancel, again, printed), its answer said in a toast.
    async function _postJobAct(jid, act, body, row) {
        if (row) row.querySelectorAll('button').forEach((b) => { b.disabled = true; });
        const before = _jobById(jid);
        let data = null;
        let answered = false;
        try {
            const res = await post(`/api/label_jobs/${encodeURIComponent(jid)}/${act}`, body || {}, 15000);
            answered = true;
            data = await res.json().catch(() => null);
        } catch (_) {
            data = null;
        }
        if (data && data.success === true && data.job && typeof data.job === 'object') {
            // Its answer is newer than any read sent before it.
            _painted = ++_seq;
            const jobs = Array.isArray(_jobs) ? _jobs.slice() : [];
            const at = jobs.findIndex((j) => j && j.id === data.job.id);
            if (at >= 0) jobs[at] = data.job; else jobs.unshift(data.job);
            _jobs = jobs;
            toast(DONE_WORDS[act](data.job, before), 'success', 4000);
        } else if (data && typeof data.msg === 'string') {
            toast(data.msg, 'warning', 7000);
        } else {
            const words = answered
                ? "FCC's answer couldn't be read, so the page can't tell whether that worked. The list shows what FCC has."
                : "FCC didn't answer, so the page can't tell whether that worked. The list shows what FCC has.";
            toast(words, 'warning', 7000);
            logLine(`⚠️ Print jobs: ${esc(words)}`, 'WARNING');
        }
        if (row && row.isConnected) row.querySelectorAll('button').forEach((b) => { b.disabled = false; });
        _paintJobs();
        _pollJobs();
    }

    // --- Cancel on a job being printed asks first (Group 70b.7) ------------------------------
    //
    // A job its new helper prints the printer's own way (`follows`) stops once its printer has
    // printed the labels it has: "Stop: keep them in the print queue" keeps the labels it doesn't
    // print for the next print, "Stop: take them off the print queue" takes them off (the
    // copies clicked too many times: Derek's ask), "Don't stop" (or Escape) lets it print. A
    // job printing through Windows can only be cancelled in Windows' print queue, which has
    // probably sent its labels to the printer already, so that question opens on Don't
    // cancel. A mountOverlay hosted by the print queue window: Tab stays in it, Enter presses
    // the button the keyboard is on (a scan's Enter is the scan accumulator's), the arrows
    // move between its answers, and its answers that act take no click for a moment after it
    // opens (window.armedClick: the second click of a double click on Cancel lands there). A
    // key that opened it leaves its Enter and Space alone for DOUBLE_PRESS_MS, and a pointer's
    // press that closes it shields the next press. It takes no scan: a scan closes it, as
    // Don't stop, and goes on (closeLabelPrintForScan). While it is up it follows its job:
    // its words say what won't print now, and a job that stopped printing closes it.
    const STOP_ID = 'fcc-label-stop-question';
    let _stop = null;           // the open question: { handle, jid, kind, opener, quietUntil, onKey }
    let _keyAnswerAt = 0;       // when a key last answered it (_keyQuiet)

    const _jobById = (jid) => (Array.isArray(_jobs) ? _jobs : []).find((j) => j && j.id === jid) || null;
    // The job's Cancel in the list now (its row is drawn again as the job moves on).
    const _rowCancel = (jid) => {
        const row = _rowOf(jid);
        return row ? row.querySelector('[data-lj-act="cancel"]') : null;
    };

    // What a stop leaves unprinted ("#57 ×2, #58 won't print."): each label's copies still to
    // print, less those its printer has already (FCC's `finishing`: the one printing and the
    // one sent after it print whatever a stop does). An older FCC sends no `finishing`: the
    // one the printer is on, when that picture finishes its copy.
    function _wontWords(j) {
        const f = _flight(j);
        const names = [];
        (_doneCopies(j) || []).forEach((d) => {
            let n = _num(d.stays);
            if (typeof d.finishing === 'number') n -= _num(d.finishing);
            else if (f && f.key === d.key && _num(f.part) + 1 >= Math.max(1, _num(f.parts))) n -= 1;
            if (n > 0) names.push(_copiesOf(d, n));
        });
        return names.length ? `${_listOf(names)} won't print.` : '';
    }

    // The labels its printer has already, which print whatever a stop does: {n, names}
    // ("#57 ×2"); n 0 from an older FCC.
    function _finishing(j) {
        const names = [];
        let n = 0;
        (_doneCopies(j) || []).forEach((d) => {
            const k = _num(d.finishing);
            if (k > 0) { names.push(_copiesOf(d, k)); n += k; }
        });
        return { n, names: _listOf(names) };
    }

    function _stopWords(j, kind) {
        if (kind === 'driver') {
            return 'Windows has probably sent its labels to the printer already, so they may all print: FCC then asks you whether it printed.';
        }
        const has = _finishing(j);
        const first = !has.n ? 'It stops once the printer has printed the labels it already has. '
            : `It stops once the printer has printed ${has.n === 1 ? 'the label it already has' : `the ${has.n} labels it already has`} (${has.names}). `;
        return first + (_wontWords(j) || "The labels after them won't print.");
    }

    const _stopJobLine = (j) => `🖨️ “${j.printer_name || 'a label printer'}”: ${_jobWhat(j)}`;

    function _stopHtml(j, kind) {
        const help = typeof window.fccCornerHelpHtml === 'function' ? window.fccCornerHelpHtml('fcc-label-stop-question') : '';
        const answers = kind === 'follows'
            ? `<button type="button" class="btn btn-sm fcc-ls-go" data-ls="keep">Stop: keep them in the print queue</button>
               <button type="button" class="btn btn-sm fcc-ls-off" data-ls="off">Stop: take them off the print queue</button>
               <button type="button" class="btn btn-sm fcc-ls-no" data-ls="no">Don't stop</button>`
            : `<button type="button" class="btn btn-sm fcc-ls-go" data-ls="windows">Cancel it in Windows' print queue</button>
               <button type="button" class="btn btn-sm fcc-ls-no" data-ls="no">Don't cancel</button>`;
        return `<div class="fcc-ls-panel" role="alertdialog" aria-modal="true" aria-labelledby="fcc-ls-title" aria-describedby="fcc-ls-words">
            ${help}
            <div class="fcc-ls-title" id="fcc-ls-title" data-ls-title>Stop this print job?</div>
            <div class="fcc-ls-job" data-ls-job>${esc(_stopJobLine(j))}</div>
            <p class="fcc-ls-words" id="fcc-ls-words" data-ls-words>${esc(_stopWords(j, kind))}</p>
            <div class="fcc-ls-btns">${answers}</div>
            <div class="fcc-ls-foot" data-ls-foot>Tab moves · Enter presses · Esc: ${kind === 'follows' ? "Don't stop" : "Don't cancel"}</div>
        </div>`;
    }

    function _closeStop(how) {
        const q = _stop;
        if (!q) return;
        _stop = null;
        if (q.onKey) document.removeEventListener('keydown', q.onKey, true);
        try { q.handle.cleanup(); } catch (_) { /* noop */ }
        // Not answered (Don't stop, Close, Escape): the keyboard goes back to the job's
        // Cancel, else (the job moved on, and has none) to the job list, where an Enter or a
        // Space presses nothing.
        if (how === 'no' || how === 'escape') {
            const back = q.opener && q.opener.isConnected && !q.opener.disabled ? q.opener : _rowCancel(q.jid);
            const a = document.activeElement;
            if (!a || a === document.body) {
                if (back) {
                    try { back.focus({ preventScroll: true }); } catch (_) { /* noop */ }
                } else {
                    _parkKeyboard();
                }
            }
        }
    }

    function _stopKey(q, e) {
        if (_stop !== q || !q.handle.element || !q.handle.element.isConnected) return;
        if (typeof window.isTopOverlay === 'function' && !window.isTopOverlay(q.handle.element)) return;
        if (typeof window.fccShortcutsUp === 'function' && window.fccShortcutsUp()) return;
        if ((e.key === 'Enter' || e.key === ' ') && Date.now() < q.quietUntil
                && e.target && q.handle.panel.contains(e.target)) {
            // The second press of a double Enter or Space on the job's Cancel lands here, and
            // presses nothing; a scan's keys are the scan accumulator's, as ever.
            const scan = e.key === 'Enter'
                ? (typeof window.enterIsAScan === 'function' && window.enterIsAScan())
                : (typeof window.scanIsArriving === 'function' && window.scanIsArriving());
            if (!scan) {
                e.preventDefault();
                if (e.key === 'Enter') e.stopImmediatePropagation();
            }
            return;
        }
        if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key)) return;
        const answers = Array.from(q.handle.panel.querySelectorAll('[data-ls]:not(:disabled)'));
        if (!answers.length) return;
        e.preventDefault();
        e.stopPropagation();
        const at = answers.indexOf(document.activeElement);
        const step = (e.key === 'ArrowLeft' || e.key === 'ArrowUp') ? -1 : 1;
        const next = at < 0 ? answers[0] : answers[(at + step + answers.length) % answers.length];
        answers.forEach((b) => b.classList.remove('kb-active'));
        next.classList.add('kb-active');
        try { next.focus(); } catch (_) { /* noop */ }
    }

    // `byKey`: a key pressed the job's Cancel (its click's `detail` is 0).
    function _askStop(btn, byKey) {
        const row = btn.closest('[data-lj-id]');
        const jid = row ? row.dataset.ljId : '';
        const kind = btn.dataset.ljAsk;
        const job = _jobById(jid);
        if (!job || (kind !== 'follows' && kind !== 'driver') || btn.disabled) return null;
        if (typeof window.mountOverlay !== 'function') return null;
        _ensureStyle();
        if (_stop) _closeStop('replaced');
        const host = document.getElementById('queueModal');
        const armMs = typeof window.questionArmMs === 'function' ? window.questionArmMs() : DOUBLE_PRESS_MS;
        const armed = (fn) => (typeof window.armedClick === 'function' ? window.armedClick(fn, armMs) : fn);
        const handle = window.mountOverlay({
            id: 'fcc-label-stop-question',
            tier: 'standard',
            content: _stopHtml(job, kind),
            host: host && host.classList.contains('show') && host.contains(btn) ? host : undefined,
            trapTab: true,
            initialFocus: kind === 'follows' ? '[data-ls="keep"]' : '[data-ls="no"]',
            onEscape: () => _closeStop('escape'),
        });
        const q = { handle, jid, kind, opener: btn, quietUntil: byKey ? Date.now() + DOUBLE_PRESS_MS : 0, onKey: null };
        _stop = q;
        const answer = (how, body) => (e) => {
            if (_stop !== q) return;
            // A pointer's press closes the question from under it: the second press of
            // that double click reaches nothing behind it. A key's press hands the keyboard
            // on (the job's Cancel, 🖨️ Print labels): the second press of that double Enter
            // or Space presses nothing there for a moment (_keyQuiet).
            if (e && e.detail) shield();
            else _keyAnswerAt = Date.now();
            _closeStop(how);
            if (body) _postJobAct(jid, 'cancel', body, _rowOf(jid)).then(() => _keyboardAfterStop(jid));
        };
        const on = (sel, fn) => { const b = handle.panel.querySelector(sel); if (b) b.addEventListener('click', fn); };
        on('[data-ls="keep"]', armed(answer('keep', { take_off: false })));
        on('[data-ls="off"]', armed(answer('off', { take_off: true })));
        on('[data-ls="windows"]', armed(answer('windows', {})));
        on('[data-ls="no"]', answer('no', null));
        q.onKey = (e) => _stopKey(q, e);
        document.addEventListener('keydown', q.onKey, true);
        return handle;
    }

    // A stop was answered: the answer is gone, and so is the job's Cancel (a job being
    // stopped has none), so the keyboard would be left on the page. It goes to the job's next
    // button, else the window's 🖨️ Print labels, as a row of the queue that went by itself
    // hands it on (inv_queue.js); never when the person has put it somewhere since.
    function _keyboardAfterStop(jid) {
        const a = document.activeElement;
        if (a && a !== document.body && a.isConnected) return;
        const row = _rowOf(jid);
        let btn = row ? Array.from(row.querySelectorAll('button')).find((b) => !b.disabled) || null : null;
        if (!btn) {
            const go = document.getElementById('btn-queue-print');
            btn = go && !go.disabled && go.offsetParent !== null ? go : null;
        }
        if (btn) { try { btn.focus({ preventScroll: true }); } catch (_) { /* noop */ } }
    }

    // The question closed by itself with the keyboard in it (its job moved on): the keyboard
    // goes to the job list, where an Enter or a Space presses nothing, so a press meant for
    // the question reaches nothing (never 🖨️ Print labels, the job's next button, or the
    // page). The list is kept through its redraws: only its rows are drawn again.
    function _parkKeyboard() {
        const box = document.getElementById('queue-label-jobs');
        const el = box && !box.hidden ? box : document.getElementById('queue-list-items');
        if (!el) return;
        if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '-1');
        try { el.focus({ preventScroll: true }); } catch (_) { /* noop */ }
    }

    // The jobs were read again while the question is up: its words follow its job. A job
    // with nothing left to stop (one that stopped printing, one being stopped already, one
    // printing its last labels: `can_cancel` false) leaves the question up, saying so, its
    // stops turned off and Don't stop now Close (_deadStop). The review of Group 70b.7 closed
    // it (up, it promised copies that won't print, and its Stop was refused); the check of
    // that review: closed under the pointer, it handed a click meant for it to the print
    // queue window beneath, where a ❌ took a label off.
    function _refreshStop() {
        const q = _stop;
        if (!q || q.dead) return;
        const job = _jobById(q.jid);
        const gone = !job || job.state !== 'taken';
        if (gone || job.cancel_asked || job.can_cancel === false) {
            let words = "That print job isn't printing any more, so there is nothing to stop: the list says where it is.";
            if (!gone && job.cancel_asked) words = 'That print job is being stopped already: the list says how it goes.';
            else if (!gone && q.kind === 'follows') {
                words = 'That print job is printing its last labels now, so there is nothing left to stop: the list says how it goes.';
            } else if (!gone) words = "That print job can't be cancelled now: the list says where it is.";
            _deadStop(q, words);
            return;
        }
        const words = q.handle.panel.querySelector('[data-ls-words]');
        const line = q.handle.panel.querySelector('[data-ls-job]');
        const w = _stopWords(job, q.kind);
        if (words && words.textContent !== w) words.textContent = w;
        const l = _stopJobLine(job);
        if (line && line.textContent !== l) line.textContent = l;
    }

    // Nothing is left to stop: the question says so where its words were, its stops are
    // turned off where they stand (a click meant for one presses nothing), and Don't stop or
    // Don't cancel reads Close. The keyboard on a stop goes to Close. No toast: the question
    // says it, above the toasts.
    function _deadStop(q, words) {
        q.dead = true;
        const panel = q.handle && q.handle.panel;
        if (!panel) return;
        const a = document.activeElement;
        const onStop = !!(a && panel.contains(a) && a.matches('[data-ls]:not([data-ls="no"])'));
        const set = (sel, text) => { const el = panel.querySelector(sel); if (el) el.textContent = text; };
        set('[data-ls-title]', 'Nothing to stop now');
        set('[data-ls-words]', words);
        set('[data-ls-foot]', 'Tab moves · Enter presses · Esc: Close');
        panel.querySelectorAll('[data-ls]').forEach((b) => {
            b.classList.remove('kb-active');
            if (b.dataset.ls === 'no') b.textContent = 'Close';
            else b.disabled = true;
        });
        const close = panel.querySelector('[data-ls="no"]');
        if (onStop && close) { try { close.focus({ preventScroll: true }); } catch (_) { /* noop */ } }
    }

    // Which open job holds a queued label, for the print queue's list (its mark, and its
    // row's "✓ printed" while its job is open) and the print window (Print leaves it out).
    function _openJobFor(key) {
        const k = String(key);
        const jobs = Array.isArray(_jobs) ? _jobs : [];
        const open = (j) => j && OPEN_STATES.has(j.state) && Array.isArray(j.labels);
        // A location's set is held by the job printing any of its labels (Group 70c).
        return jobs.find((j) => open(j) && j.labels.some((l) => l && keyOf(l) === k))
            || (k.startsWith('location:') ? jobs.find((j) => open(j) && j.labels.some((l) => {
                const p = l && partOf(keyOf(l));
                return !!p && p.entry === k;
            })) : null) || null;
    }

    // A set's mark in the print queue while a job prints its labels (Group 70c).
    function _setMark(j, d, inFlight) {
        if (j.state === 'waiting' || j.state === 'unsure' || j.cancel_asked || _held(j) || !_follows(j) || !d) {
            return _queueMark(j, null, null);
        }
        const planned = Math.max(0, d.copies - d.left_out - d.taken_off);
        const at = Math.min(planned, d.printed + Math.max(d.finishing, inFlight ? 1 : 0));
        if (planned && d.printed >= planned) return { text: `✓ ${countWords(d.printed)} printed`, tone: 'done' };
        if (at > d.printed) return { text: `🖨️ printing: ${at} of ${countWords(planned)}`, tone: 'print' };
        return { text: `🖨️ in its print job: ${d.printed} of ${countWords(planned)} printed`, tone: 'print' };
    }

    // The mark a queued label shows while a job holds it: {text, tone}.
    function _queueMark(j, d, f) {
        if (j.state === 'waiting') return { text: `⏳ waiting for “${j.printer_name || 'a label printer'}”`, tone: 'wait' };
        if (j.state === 'unsure') return { text: '❓ may have printed: answer below', tone: 'ask' };
        if (j.cancel_asked) {
            const w = _way(j);
            return { text: w === 'commands' ? '🚫 stopping' : (w === 'driver' ? '🚫 cancelling in Windows' : '🚫 cancelling'), tone: 'wait' };
        }
        if (_held(j)) return { text: '⏸️ held by Windows: answer below', tone: 'ask' };
        if (_follows(j) && d) {
            const planned = Math.max(0, _num(d.copies) - _num(d.left_out) - _num(d.taken_off));
            if (f) return { text: `🖨️ printing: ${Math.max(1, _num(f.copy))} of ${Math.max(planned, _num(f.copy), 1)}`, tone: 'print' };
            // A copy of it its printer has (printed and being cut while the printer goes on to
            // the next label): it is printing still (the review of Group 70b.7: it read "0 of 1
            // printed").
            if (_num(d.finishing) > 0) {
                const at = Math.max(1, _num(d.printed) + _num(d.finishing));
                return { text: `🖨️ printing: ${at} of ${Math.max(planned, at)}`, tone: 'print' };
            }
            if (planned && _num(d.printed) >= planned) return { text: `✓ ${_num(d.printed)} printed`, tone: 'done' };
            return { text: `🖨️ in its print job: ${_num(d.printed)} of ${planned} printed`, tone: 'print' };
        }
        if (_way(j) === 'driver') return { text: '🖨️ printing through Windows', tone: 'print' };
        return { text: '🖨️ printing', tone: 'print' };
    }

    // window.labelJobFor(key): the open job holding a queued label, as the print queue's
    // list reads it, or null. Its counts are this label's copies in the job (done_copies).
    window.labelJobFor = (key) => {
        const j = _openJobFor(key);
        if (!j) return null;
        const k = String(key);
        // A location's set (Group 70c): its labels' copies in the job, added up.
        const parts = k.startsWith('location:') && !j.labels.some((l) => l && keyOf(l) === k)
            ? j.labels.filter((l) => { const p = l && partOf(keyOf(l)); return !!p && p.entry === k; }) : [];
        if (parts.length) {
            const pk = new Set(parts.map(keyOf));
            const ds = (_doneCopies(j) || []).filter((x) => pk.has(x.key));
            const sum = (f) => ds.reduce((s, x) => s + _num(x[f]), 0);
            const f = _flight(j);
            const agg = {
                copies: ds.length ? sum('copies') : parts.reduce((s, l) => s + copiesOfItem(l), 0),
                printed: sum('printed'), left_out: sum('left_out'), taken_off: sum('taken_off'),
                stays: sum('stays'), finishing: sum('finishing'),
            };
            return Object.assign({
                id: j.id, state: j.state, way: _way(j), follows: _follows(j), printer_name: j.printer_name || '',
                counted: ds.length > 0, set: true, flight: f && pk.has(f.key) ? { copy: _num(f.copy) } : null,
            }, agg, { mark: _setMark(j, ds.length ? agg : null, !!(f && pk.has(f.key))) });
        }
        const d = (_doneCopies(j) || []).find((x) => x.key === k) || null;
        const lab = j.labels.find((l) => l && keyOf(l) === k);
        const f = _flight(j);
        const mine = f && f.key === k ? f : null;
        return {
            id: j.id, state: j.state, way: _way(j), follows: _follows(j), printer_name: j.printer_name || '',
            counted: !!d,
            copies: (d && _num(d.copies)) || copiesOfItem(lab),
            printed: d ? _num(d.printed) : 0,
            left_out: d ? _num(d.left_out) : 0,
            taken_off: d ? _num(d.taken_off) : 0,
            stays: d ? _num(d.stays) : 0,
            finishing: d ? _num(d.finishing) : 0,
            flight: mine ? { copy: _num(mine.copy), part: _num(mine.part), parts: _num(mine.parts) } : null,
            mark: _queueMark(j, d, mine),
        };
    };
    // Read the job list now (a copies change on a label a job holds moves the job's plan).
    window.readLabelJobs = () => _pollJobs();

    // --- The print window -----------------------------------------------------------------

    const _remembered = () => { try { return window.localStorage.getItem(PRINTER_KEY) || ''; } catch (_) { return ''; } };
    const _remember = (id) => { try { window.localStorage.setItem(PRINTER_KEY, id); } catch (_) { /* storage this browser refuses */ } };
    // The printer a window starts on: this browser's last one while FCC still lists it,
    // else the only one; with several and none remembered, none (the person picks one).
    const _startPrinter = (printers) => {
        const mine = _remembered();
        if (mine && printers.some((p) => p.id === mine)) return mine;
        return printers.length === 1 ? printers[0].id : '';
    };

    const _q = (handle, sel) => (handle && handle.panel ? handle.panel.querySelector(sel) : null);

    function _windowHtml() {
        const help = typeof window.fccCornerHelpHtml === 'function' ? window.fccCornerHelpHtml('fcc-label-print', 'window') : '';
        return `<div class="fcc-lp-panel" role="dialog" aria-modal="true" aria-labelledby="fcc-lp-title" tabindex="-1">
            <div class="fcc-lp-head">
                <div class="fcc-lp-title" id="fcc-lp-title">🖨️ Print labels</div>
                ${help}
                <button type="button" class="fcc-lp-close" data-lp-close aria-label="Close">✕</button>
            </div>
            <div class="fcc-lp-sub" data-lp-sub>Drawing the labels as they print…</div>
            <div class="fcc-lp-opts">
                <label class="fcc-lp-opt"><span>Printer</span>
                    <select class="form-select form-select-sm" data-lp-printer aria-describedby="fcc-lp-state"></select></label>
                <label class="fcc-lp-opt"><span>Look</span>
                    <select class="form-select form-select-sm" data-lp-look aria-describedby="fcc-lp-hint">
                        <option value="r">New look</option>
                        <option value="copy">Today's templates</option>
                    </select></label>
            </div>
            <div class="fcc-lp-state" id="fcc-lp-state" data-lp-state role="status"></div>
            <div class="fcc-lp-hint" id="fcc-lp-hint" data-lp-hint hidden>Places and their slots print in today's look either way.</div>
            <div class="fcc-lp-notice" role="alert" data-lp-notice hidden></div>
            <div class="fcc-lp-pick" data-lp-pick hidden>
                <label class="fcc-lp-tick"><input type="checkbox" class="form-check-input" data-lp-all checked> <span>All</span></label>
                <span class="fcc-lp-pick-hint">Untick a label to leave it in the print queue for later.</span>
            </div>
            <div class="fcc-lp-body" data-lp-body tabindex="0" role="region" aria-label="The labels as they print">
                <div class="fcc-lp-wait">Drawing the labels…</div>
            </div>
            <div class="fcc-lp-btns">
                <button type="button" class="btn btn-primary btn-sm fw-bold" data-lp-go disabled>🖨️ Print</button>
                <button type="button" class="btn btn-secondary btn-sm" data-lp-cancel>Cancel</button>
            </div>
            <div class="fcc-lp-foot">Tab moves · Enter presses · Esc closes</div>
        </div>`;
    }

    function _say(handle, text, tone) {
        const line = _q(handle, '[data-lp-notice]');
        if (!line) return;
        line.textContent = text || '';
        line.hidden = !text;
        if (tone) line.dataset.tone = tone; else delete line.dataset.tone;
    }

    function _paintPrinter(handle) {
        const sel = _q(handle, '[data-lp-printer]');
        const st = _q(handle, '[data-lp-state]');
        if (!sel || !st) return;
        const printers = Array.isArray(_printers) ? _printers : null;
        if (printers && handle._lpPrinter === null) handle._lpPrinter = _startPrinter(printers);
        if (printers && handle._lpPrinter && !printers.some((p) => p.id === handle._lpPrinter)) handle._lpPrinter = '';
        const list = printers || [];
        // The options are drawn again only when the list changed: drawing them closes a
        // dropdown the person has open.
        const sig = printers ? list.map((p) => `${p.id}\u0001${p.name}`).join('\u0002') : '\u0003';
        if (sel.dataset.sig !== sig) {
            sel.dataset.sig = sig;
            const first = !printers ? 'Reading the label printers…'
                : (list.length ? 'Pick a printer…' : 'No label printer yet');
            sel.innerHTML = `<option value="">${esc(first)}</option>`
                + list.map((p) => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('');
        }
        sel.value = handle._lpPrinter || '';
        // Never disabled while it has the keyboard: a control disabled under the keyboard
        // drops it on the page. Print, not this, waits while a print is on its way.
        sel.disabled = !list.length;
        let words;
        let tone = '';
        if (!printers) {
            words = _readFailed ? "Couldn't read FCC's label printers: FCC didn't answer. Close this window and try again in a moment." : '';
            tone = _readFailed ? 'warn' : '';
        } else if (!list.length) {
            words = "No label printer is set up yet. Add one in ⚙️ Settings, under 🏷️ Label Printers, then start its helper on the PC the printer is plugged into.";
            tone = 'warn';
        } else if (!handle._lpPrinter) {
            words = 'Pick the label printer to print on. This browser remembers it for next time.';
        } else {
            const s = helperState(list.find((p) => p.id === handle._lpPrinter));
            words = s.words;
            tone = s.tone;
        }
        if (st.textContent !== words) st.textContent = words;
        if (tone) st.dataset.tone = tone; else delete st.dataset.tone;
        _sync(handle);
    }

    // Group 70b.6 (Derek, 2026-12-16: "either specifically print one or all"): each queued
    // label has a tick, every one ticked when the window opens. Print sends the ticked
    // ones, and the rest stay in the print queue. A place's tick covers its label and its
    // slots' labels (one queued label). `_lpOff` holds the keys unticked, so the ticks
    // outlive a redraw (the look switched).
    const _offOf = (handle) => handle._lpOff || (handle._lpOff = new Set());
    // Group 70b.7: the drawn keys an open print job holds now. Each is drawn unticked,
    // "printing now: Print leaves it out" (FCC would leave it out of a new job anyway).
    const _heldKeys = (handle) => new Set(_drawnKeys(handle).filter((k) => !!_openJobFor(k)));
    // The pictures a press prints: every drawn one whose key is ticked, and no job holds.
    const _ticked = (handle) => {
        const held = _heldKeys(handle);
        return (Array.isArray(handle._lpLabels) ? handle._lpLabels : [])
            .filter((l) => !_offOf(handle).has(tickKey(l)) && !held.has(tickKey(l)));
    };
    // How many labels these pictures print, each key's copies counted (Group 70b.6), a set's
    // label its count in the set (Group 70c).
    const _printCount = (labels) => (labels || []).reduce((s, l) => s + copiesOfLabel(l), 0);
    // The keys the window drew, once each, in its order (a set once, for all its labels).
    const _drawnKeys = (handle) => {
        const keys = [];
        (Array.isArray(handle._lpLabels) ? handle._lpLabels : []).forEach((l) => {
            if (!keys.includes(tickKey(l))) keys.push(tickKey(l));
        });
        return keys;
    };

    // The Print button says what a press does now.
    function _sync(handle) {
        const go = _q(handle, '[data-lp-go]');
        if (!go) return;
        const drawn = Array.isArray(handle._lpLabels) ? handle._lpLabels.length : 0;
        const n = _printCount(_ticked(handle));
        const keys = _drawnKeys(handle);
        const allHeld = !!keys.length && _heldKeys(handle).size === keys.length;
        go.textContent = n ? `🖨️ Print ${countWords(n)}` : '🖨️ Print';
        go.disabled = !!handle.busy || !n || !handle._lpPrinter;
        go.title = !drawn ? 'Nothing to print yet.'
            : (!n ? (allHeld ? 'Every label here is being printed now: Print leaves them out.' : 'Tick a label to print it.')
                : (!handle._lpPrinter ? 'Pick a label printer first.' : 'Sends the ticked labels to the printer.'));
    }

    // After a refusal the keyboard goes back to Print (disabled while the print was on
    // its way, it dropped the keyboard on the page).
    function _focusPrint(handle) {
        const go = _q(handle, '[data-lp-go]');
        const a = document.activeElement;
        if (go && !go.disabled && (!a || a === document.body || a === handle.panel)) {
            try { go.focus({ preventScroll: true }); } catch (_) { /* noop */ }
        }
    }

    // `first`: the first picture of its key (a place's own label, before its slots'),
    // which carries the key's tick and its copies; `on`: the key is ticked; `pictures`:
    // how many pictures its key has (a place's label and its slots').
    function _labelHtml(lab, first, on, pictures, handle) {
        if (lab.entry) return _setLabelHtml(lab, first, on, handle);
        const base = nameOfKey(lab.key);
        const name = lab.kind === 'slot' && slotOf(lab) ? `${base} slot ${slotOf(lab)}` : base;
        const notes = [];
        if (lab.cramped) notes.push(`A tight fit: ${sentence(lab.cramped)}`);
        const missing = Array.isArray(lab.missing) ? lab.missing : [];
        if (missing.length) {
            const chars = missing.map((c) => `“${c}”`).join(' ');
            notes.push(missing.length === 1
                ? `${chars} isn't in the label's font, so it prints as ?.`
                : `${chars} aren't in the label's font, so they print as ?.`);
        }
        const mm = Number(lab.length_mm);
        const width = Number.isFinite(mm) && mm > 0 ? `width:${(mm * MM_REM).toFixed(2)}rem;` : '';
        const png = typeof lab.png === 'string' && /^[A-Za-z0-9+/=]+$/.test(lab.png) ? lab.png : '';
        const img = png ? `<img src="data:image/png;base64,${png}" alt="${esc(`The label for ${name}`)}" style="${width}">` : '';
        const nameHtml = `<span class="fcc-lp-name">${esc(name)}</span>`;
        const copies = first ? copiesOfKey(lab.key) : 1;
        const copiesHtml = copies > 1
            ? `<span class="fcc-lp-copies" data-lp-copies="${copies}">×${copies}: ${esc(pictures > 1
                ? `its label and its slots' labels print ${copies} times` : `prints ${copies} copies`)}</span>` : '';
        const head = first
            ? `<label class="fcc-lp-tick"><input type="checkbox" class="form-check-input" data-lp-tick="${esc(lab.key)}"${on ? ' checked' : ''}> ${nameHtml}</label>`
            : nameHtml;
        return `<figure class="fcc-lp-label" data-lp-key="${esc(lab.key)}"${on ? '' : ' data-lp-off'}>
            ${img}
            <figcaption class="fcc-lp-cap">${head}${copiesHtml}
                ${Number.isFinite(mm) ? `<span class="fcc-lp-mm">${esc(mm.toFixed(1))} mm long</span>` : ''}
                ${notes.map((t) => `<span class="fcc-lp-note">⚠️ ${esc(t)}</span>`).join('')}</figcaption>
        </figure>`;
    }

    // A label of a location's set (Group 70c): the set's first label carries the set's tick and
    // its summary line (what prints, and what is at ×0), and each label says its own ×N.
    function _setLabelHtml(lab, first, on, handle) {
        const name = memberWord(lab.member);
        const notes = [];
        if (lab.cramped) notes.push(`A tight fit: ${sentence(lab.cramped)}`);
        const missing = Array.isArray(lab.missing) ? lab.missing : [];
        if (missing.length) {
            const chars = missing.map((c) => `“${c}”`).join(' ');
            notes.push(missing.length === 1
                ? `${chars} isn't in the label's font, so it prints as ?.`
                : `${chars} aren't in the label's font, so they print as ?.`);
        }
        const mm = Number(lab.length_mm);
        const width = Number.isFinite(mm) && mm > 0 ? `width:${(mm * MM_REM).toFixed(2)}rem;` : '';
        const png = typeof lab.png === 'string' && /^[A-Za-z0-9+/=]+$/.test(lab.png) ? lab.png : '';
        const img = png ? `<img src="data:image/png;base64,${png}" alt="${esc(`The label for ${name}`)}" style="${width}">` : '';
        const entry = String(lab.entry);
        const id = entry.replace(/^location:/, '');
        const view = (handle && handle._lpSets && handle._lpSets[entry]) || (window.labelSets || {})[id] || null;
        const head = first
            ? `<label class="fcc-lp-tick"><input type="checkbox" class="form-check-input" data-lp-tick="${esc(entry)}"${on ? ' checked' : ''}> `
              + `<span class="fcc-lp-name">📍 ${esc(id)}'s label set</span></label>`
              + (view && view.summary ? `<span class="fcc-lp-set-sum">${esc(view.summary)}</span>` : '')
            : '';
        const n = copiesOfLabel(lab);
        return `<figure class="fcc-lp-label" data-lp-key="${esc(entry)}" data-lp-part="${esc(lab.key)}"${on ? '' : ' data-lp-off'}>
            ${img}
            <figcaption class="fcc-lp-cap">${head}<span class="fcc-lp-name fcc-lp-part-name">${esc(name)}</span>`
            + `<span class="fcc-lp-copies" data-lp-part-copies="${esc(lab.key)}"${n > 1 ? '' : ' hidden'}>×${n}: prints ${n} copies</span>
                ${Number.isFinite(mm) ? `<span class="fcc-lp-mm">${esc(mm.toFixed(1))} mm long</span>` : ''}
                ${notes.map((t) => `<span class="fcc-lp-note">⚠️ ${esc(t)}</span>`).join('')}</figcaption>
        </figure>`;
    }

    function _paintBody(handle) {
        const body = _q(handle, '[data-lp-body]');
        const sub = _q(handle, '[data-lp-sub]');
        const hint = _q(handle, '[data-lp-hint]');
        if (!body) return;
        if (handle._lpDrawing) {
            body.innerHTML = '<div class="fcc-lp-wait">Drawing the labels…</div>';
            return;
        }
        if (handle._lpError) {
            body.innerHTML = `<div class="fcc-lp-error">${esc(handle._lpError)}</div>`;
            if (sub) sub.textContent = "The labels couldn't be drawn.";
            return;
        }
        const labels = handle._lpLabels || [];
        const gone = handle._lpGone || [];
        const goneHtml = gone.length
            ? `<div class="fcc-lp-gone">⚠️ ${esc(gone.map((g) => `${nameOfKey(g.key)}: ${g.why}`).join('; '))}. `
              + `${gone.length === 1 ? "It won't print, and leaves" : "They won't print, and leave"} the print queue when the printer takes this job.</div>`
            : '';
        // A queued set it draws as nothing (every label at ×0, or its place left the
        // locations file) is said (the review of the 70 series: it went unsaid).
        const drawnSets = new Set(labels.filter((l) => l && l.entry).map((l) => l.entry));
        const silent = Object.keys(handle._lpSets || {}).filter((k) => !drawnSets.has(k) && handle._lpKeys.includes(k));
        const silentHtml = silent.length
            ? `<div class="fcc-lp-gone" data-lp-silent>⚠️ ${esc(silent.map((k) => {
                const id = k.replace(/^location:/, '');
                return (handle._lpSets[k] || {}).gone
                    ? `${id} isn't in your locations file any more: Print takes its label set off the print queue`
                    : `${id}'s label set prints nothing (every label of it is at ×0), so it stays in the print queue`;
            }).join('; '))}.</div>`
            : '';
        const off = _offOf(handle);
        const seen = new Set();
        const pictures = new Map();
        labels.forEach((lab) => pictures.set(tickKey(lab), (pictures.get(tickKey(lab)) || 0) + 1));
        body.innerHTML = goneHtml + silentHtml + labels.map((lab) => {
            const first = !seen.has(tickKey(lab));
            seen.add(tickKey(lab));
            return _labelHtml(lab, first, !off.has(tickKey(lab)), pictures.get(tickKey(lab)), handle);
        }).join('')
            + (!labels.length ? '<div class="fcc-lp-error">Nothing here can be printed.</div>' : '');
        if (hint) hint.hidden = !handle._lpKeys.some((k) => String(k).startsWith('location:'));
        _paintTicks(handle);
    }

    // The line under the title: what Print prints, and how much tape it takes.
    function _paintSub(handle) {
        const sub = _q(handle, '[data-lp-sub]');
        if (!sub || handle._lpDrawing || handle._lpError) return;
        const labels = Array.isArray(handle._lpLabels) ? handle._lpLabels : [];
        const on = _ticked(handle);
        // A label printed several times takes its tape that many times (Group 70b.6).
        const cm = on.reduce((s, l) => s + (Number(l.length_mm) || 0) * copiesOfLabel(l), 0) / 10;
        const all = _printCount(labels);
        const onN = _printCount(on);
        const queued = handle._lpQueued;
        const over = queued > handle._lpKeys.length
            ? ` The print queue holds ${queued}: FCC draws ${MAX_PREVIEW} at a time, so these are the first ${MAX_PREVIEW}. Print them, then print again for the rest.`
            : '';
        // Every size prints in one job (Derek's D5, 2026-12-18): one blank lead-in through
        // the printer's own commands, but the helper prints each size as a Windows job of
        // its own through Windows' driver, as it groups them (by their length).
        const sizes = new Set(on.map((l) => Number(l.length_mm) || 0)).size;
        const tape = `about ${cm.toFixed(1)} cm of tape plus the printer's blank lead-in`
            + (sizes > 1 ? ' (one for each label size when its helper prints through Windows)' : '');
        sub.textContent = !labels.length ? `Nothing to print.${over}`
            : (on.length === labels.length
                ? `${countWords(all)}, ${tape}, drawn as they print.${over}`
                : (on.length
                    ? `${onN} of ${countWords(all)} ticked, ${tape}. The others stay in the print queue.${over}`
                    : `None of the ${countWords(all)} ticked: tick the ones to print.${over}`));
    }

    // A tick changes nothing else on screen, so the keyboard stays where it was. Group
    // 70b.7: the window also follows the print jobs and the print queue while it is up. A
    // label a job holds now is unticked and says so; one a job no longer holds stays
    // unticked (Print never grows by itself: tick it to print it); each label's copies
    // are FCC's count now (its − and + in the queue).
    function _paintTicks(handle) {
        const panel = handle && handle.panel;
        if (!panel) return;
        const off = _offOf(handle);
        const held = _heldKeys(handle);
        (handle._lpWasHeld || new Set()).forEach((k) => { if (!held.has(k)) off.add(k); });
        handle._lpWasHeld = held;
        panel.querySelectorAll('.fcc-lp-label[data-lp-key]').forEach((f) => {
            const k = f.dataset.lpKey;
            if (off.has(k) || held.has(k)) f.setAttribute('data-lp-off', ''); else f.removeAttribute('data-lp-off');
            if (held.has(k)) f.setAttribute('data-lp-held', ''); else f.removeAttribute('data-lp-held');
        });
        panel.querySelectorAll('[data-lp-tick]').forEach((c) => {
            const k = c.dataset.lpTick;
            c.checked = !off.has(k) && !held.has(k);
            // Never `disabled`: a control disabled under the keyboard drops it on the page.
            if (held.has(k)) c.setAttribute('aria-disabled', 'true'); else c.removeAttribute('aria-disabled');
            const tick = c.closest('.fcc-lp-tick');
            const cap = tick && tick.parentNode;
            let note = cap ? cap.querySelector('[data-lp-held-note]') : null;
            if (held.has(k) && tick && !note) {
                note = document.createElement('span');
                note.className = 'fcc-lp-held';
                note.setAttribute('data-lp-held-note', '');
                note.textContent = '🖨️ printing now: Print leaves it out';
                tick.insertAdjacentElement('afterend', note);
            } else if (!held.has(k) && note) {
                note.remove();
            }
        });
        _paintCopies(handle);
        const drawn = _drawnKeys(handle);
        const keys = drawn.filter((k) => !held.has(k));
        const on = keys.filter((k) => !off.has(k)).length;
        const all = _q(handle, '[data-lp-all]');
        if (all) {
            all.checked = !!keys.length && on === keys.length;
            all.indeterminate = on > 0 && on < keys.length;
        }
        const pick = _q(handle, '[data-lp-pick]');
        if (pick) pick.hidden = drawn.length < 2;
        _paintSub(handle);
        _sync(handle);
    }

    // Each label's ×N, from the print queue as it is now (Group 70b.7: its counts follow a
    // − or + pressed while the window is up).
    function _paintCopies(handle) {
        const panel = handle && handle.panel;
        if (!panel) return;
        const pictures = new Map();
        (Array.isArray(handle._lpLabels) ? handle._lpLabels : []).forEach((l) => pictures.set(l.key, (pictures.get(l.key) || 0) + 1));
        // A set's labels each say their count in the set (Group 70c).
        (Array.isArray(handle._lpLabels) ? handle._lpLabels : []).filter((l) => l && l.entry).forEach((l) => {
            const badge = Array.from(panel.querySelectorAll('[data-lp-part-copies]'))
                .find((b) => b.getAttribute('data-lp-part-copies') === l.key);
            if (!badge) return;
            const n = copiesOfLabel(l);
            const text = `×${n}: prints ${n} copies`;
            if (badge.textContent !== text) badge.textContent = text;
            badge.hidden = n <= 1;
            const fig = badge.closest('.fcc-lp-label');
            if (fig) { if (n === 0) fig.setAttribute('data-lp-zero', ''); else fig.removeAttribute('data-lp-zero'); }
        });
        panel.querySelectorAll('[data-lp-tick]').forEach((c) => {
            const k = c.dataset.lpTick;
            if (k.startsWith('location:') && (handle._lpLabels || []).some((l) => l && l.entry === k)) return;
            const tick = c.closest('.fcc-lp-tick');
            const cap = tick && tick.parentNode;
            if (!cap) return;
            const n = copiesOfKey(k);
            let badge = cap.querySelector('.fcc-lp-copies');
            if (n > 1) {
                const text = `×${n}: ${(pictures.get(k) || 0) > 1 ? `its label and its slots' labels print ${n} times` : `prints ${n} copies`}`;
                if (!badge) {
                    badge = document.createElement('span');
                    badge.className = 'fcc-lp-copies';
                    tick.insertAdjacentElement('afterend', badge);
                }
                if (badge.textContent !== text) badge.textContent = text;
                badge.setAttribute('data-lp-copies', String(n));
            } else if (badge) {
                badge.remove();
            }
        });
    }

    async function _draw(handle) {
        const seq = ++handle._lpDrawSeq;
        handle._lpDrawing = true;
        handle._lpError = '';
        handle._lpLabels = null;
        _paintBody(handle);
        _sync(handle);
        const q = handle._lpKeys.map((k) => `key=${encodeURIComponent(k)}`).join('&');
        const look = handle._lpLook ? `&look=${encodeURIComponent(handle._lpLook)}` : '';
        let data = null;
        let answered = false;
        try {
            const res = await fetchT(`/api/labels/preview?${q}&scale=1${look}`, {}, PREVIEW_TIMEOUT_MS);
            answered = true;
            data = await res.json().catch(() => null);
        } catch (_) {
            data = null;
        }
        if (handle._lpClosed || seq !== handle._lpDrawSeq) return;
        handle._lpDrawing = false;
        if (data && data.success === true && Array.isArray(data.labels)) {
            handle._lpLabels = data.labels;
            handle._lpGone = Array.isArray(data.gone) ? data.gone : [];
            // What each set prints, as FCC drew it (Group 70c): its summary line.
            handle._lpSets = data.sets && typeof data.sets === 'object' ? data.sets : {};
            // FCC's own look (the Label look setting) when the window named none; a look
            // the person picked stays theirs.
            if (!handle._lpLook && (data.look === 'r' || data.look === 'copy')) handle._lpLook = data.look;
            const sel = _q(handle, '[data-lp-look]');
            if (sel && handle._lpLook) sel.value = handle._lpLook;
        } else {
            handle._lpError = (data && typeof data.msg === 'string' && data.msg)
                || (answered ? "FCC's answer couldn't be read, so the labels couldn't be drawn. Close this window and try again in a moment."
                    : "FCC didn't answer, so the labels couldn't be drawn. Close this window and try again in a moment.");
        }
        _paintBody(handle);
        _sync(handle);
        // The keyboard goes to Print once it is ready, unless the person has moved it.
        _focusPrint(handle);
    }

    // What the window shows of the keys a press prints (the review of the 70 series: a set's
    // label raised elsewhere while it was up printed with no picture): each set's labels drawn,
    // {member: count} (only those above 0; a set drawn as nothing, {}), each other label its
    // copies. FCC refuses the print when the queue holds anything else (make_jobs' `shown`).
    function _shownOf(handle, keys) {
        const shown = {};
        const want = new Set(keys);
        (Array.isArray(handle._lpLabels) ? handle._lpLabels : []).forEach((l) => {
            const k = tickKey(l);
            if (!want.has(k)) return;
            if (l.entry) {
                const n = copiesOfLabel(l);
                shown[k] = shown[k] || {};
                if (n > 0 && l.member) shown[k][l.member] = n;
            } else if (!(k in shown)) {
                shown[k] = copiesOfLabel(l);
            }
        });
        Object.keys(handle._lpSets || {}).forEach((k) => { if (want.has(k) && !(k in shown)) shown[k] = {}; });
        return shown;
    }

    async function _print(handle) {
        if (!handle || handle.busy || handle._lpDrawing || !Array.isArray(handle._lpLabels)
            || !handle._lpLabels.length || !handle._lpPrinter) return;
        const n = _ticked(handle).length;
        if (!n) return;
        const printer = handle._lpPrinter;
        const pname = ((_printers || []).find((p) => p.id === printer) || {}).name || 'the label printer';
        // The ticked keys, and any key with no picture (its record is gone: FCC takes it
        // off the print queue when the helper takes the job, as ever); never one an open
        // job holds (Group 70b.7: it is drawn unticked, "Print leaves it out").
        const off = _offOf(handle);
        const held = _heldKeys(handle);
        const keys = handle._lpKeys.filter((k) => !off.has(k) && !held.has(k));
        const shown = _shownOf(handle, keys);
        handle.busy = true;
        _sync(handle);
        _paintPrinter(handle);
        // Copies counted, as the Print button counts them (the review of Group 70b).
        _say(handle, `Sending ${countWords(_printCount(_ticked(handle)))} to “${pname}”…`, 'busy');
        let data = null;
        let answered = false;
        try {
            const res = await post('/api/label_jobs', { printer, keys, shown, look: handle._lpLook || undefined },
                PRINT_TIMEOUT_MS);
            answered = true;
            data = await res.json().catch(() => null);
        } catch (_) {
            data = null;
        }
        handle.busy = false;
        const open = !handle._lpClosed;
        if (data && data.success === true && Array.isArray(data.jobs)) {
            _remember(printer);
            const clean = !(Array.isArray(data.not_queued) && data.not_queued.length)
                && !(Array.isArray(data.in_job) && data.in_job.length);
            toast(data.msg || `Sent to “${pname}”.`, clean ? 'success' : 'warning', clean ? 4000 : 7000);
            // The new jobs show in the print queue's list at once.
            _painted = ++_seq;
            const made = new Set(data.jobs.map((j) => j && j.id));
            _jobs = data.jobs.concat((Array.isArray(_jobs) ? _jobs : []).filter((j) => j && !made.has(j.id)));
            _paintJobs();
            _pollJobs();
            if (open) {
                _close(handle);
                // The window goes from under the pointer: the second press of a double
                // click on Print reaches nothing behind it.
                shield();
            }
            return;
        }
        if (data && typeof data.msg === 'string') {
            toast(data.msg, 'warning', 7000);
            if (open && data.error === 'changed') {
                // The labels moved in the print queue while the window was up: it reads the
                // sets' counts and draws them again, and says why, before anything prints.
                const sets = typeof window.readLabelSets === 'function' ? window.readLabelSets() : null;
                if (sets && typeof sets.then === 'function') await sets.catch(() => {});
                if (handle._lpClosed) return;
                await _draw(handle);
                if (!handle._lpClosed) _say(handle, data.msg, 'warn');
                return;
            }
            if (open) {
                _say(handle, data.msg, 'warn');
                _paintPrinter(handle);
                _focusPrint(handle);
            }
            if (data.error === 'no_printer') _pollJobs();
            return;
        }
        const words = answered
            ? "FCC's answer couldn't be read, so the page can't tell whether the labels were sent to print. The print queue's job list shows what FCC has: Print again sends only the labels no job holds."
            : "FCC didn't answer, so the page can't tell whether the labels were sent to print. The print queue's job list shows what FCC has: Print again sends only the labels no job holds.";
        toast(words, 'warning', 7000);
        logLine(`⚠️ Print labels: ${esc(words)}`, 'WARNING');
        if (open) {
            _say(handle, words, 'warn');
            _paintPrinter(handle);
            _focusPrint(handle);
        }
        _pollJobs();
    }

    function _unlisten(handle) {
        if (handle && handle._lpKeysOn) {
            document.removeEventListener('keydown', handle._lpKeysOn, true);
            handle._lpKeysOn = null;
        }
        if (handle && handle._lpQueueOn) {
            document.removeEventListener('inventory:queue-updated', handle._lpQueueOn);
            handle._lpQueueOn = null;
        }
        if (handle && handle._lpShows) {
            document.removeEventListener('show.bs.modal', handle._lpShows);
            document.removeEventListener('show.bs.offcanvas', handle._lpShows);
            handle._lpShows = null;
        }
    }

    // `opts.keepFocus`: something else takes the keyboard next (a scan's answer).
    function _close(handle, opts) {
        if (!handle || handle._lpClosed) return;
        handle._lpClosed = true;
        _unlisten(handle);
        try { handle.cleanup(); } catch (_) { /* noop */ }
        if (_current === handle) _current = null;
        _closedAt = Date.now();
        const a = document.activeElement;
        const back = handle._lpOpener && handle._lpOpener.isConnected
            ? handle._lpOpener : document.getElementById('btn-queue-print');
        if (!(opts && opts.keepFocus) && back && (!a || a === document.body)) {
            try { back.focus({ preventScroll: true }); } catch (_) { /* noop */ }
        }
    }

    function _onKey(handle, e) {
        if (!handle.element || !handle.element.isConnected) { _unlisten(handle); return; }
        if (typeof window.isTopOverlay === 'function' && !window.isTopOverlay(handle.element)) return;
        if (typeof window.fccShortcutsUp === 'function' && window.fccShortcutsUp()) return;
        // A key opened the window: the second press of a double Enter or Space on the
        // button that opened it lands here, and presses nothing for a moment. A scan's
        // keys are the scan accumulator's, as ever.
        if ((e.key === 'Enter' || e.key === ' ') && Date.now() < (handle._keyQuietUntil || 0)
            && e.target && handle.panel.contains(e.target)) {
            const scan = e.key === 'Enter'
                ? (typeof window.enterIsAScan === 'function' && window.enterIsAScan())
                : (typeof window.scanIsArriving === 'function' && window.scanIsArriving());
            if (!scan) {
                e.preventDefault();
                if (e.key === 'Enter') e.stopImmediatePropagation();
            }
        }
    }

    // processScan, below its stale-QR guards: the window takes no scan. It goes, and the
    // scan goes on, its answer on top.
    window.closeLabelPrintForScan = () => {
        if (_current) _close(_current, { keepFocus: true });
        // Nor does the question Cancel asks on a job being printed: it closes as Don't stop.
        if (_stop) _closeStop('scan');
    };

    window.openLabelPrint = function (opts) {
        if (typeof window.mountOverlay !== 'function') return null;
        const o = opts || {};
        // A window that just closed gave the keyboard back to its opener: the second press
        // of a double Enter on its Cancel or ✕ lands there, and opens nothing.
        if (Date.now() - _closedAt < DOUBLE_PRESS_MS) return null;
        const queue = Array.isArray(window.labelQueue) ? window.labelQueue : [];
        if (!queue.length) {
            toast('The print queue is empty: queue some labels first.', 'info', 4000);
            return null;
        }
        _ensureStyle();
        if (_current) _close(_current, { keepFocus: true });
        const openedAt = Date.now();
        const host = document.getElementById('queueModal');
        const handle = window.mountOverlay({
            id: 'fcc-label-print',
            tier: 'standard',
            content: _windowHtml(),
            host: host && host.classList.contains('show') ? host : undefined,
            trapTab: true,
            // Not the second click of a double click on the button that opened it.
            onBackdropClick: () => { if (Date.now() - openedAt >= 400) { shield(); _close(handle); } },
            onEscape: () => _close(handle),
        });
        _current = handle;
        const keys = [];
        const seen = new Set();
        queue.forEach((item) => {
            if (!item || item.id == null) return;
            const k = keyOf(item);
            if (!seen.has(k)) { seen.add(k); keys.push(k); }
        });
        handle._lpQueued = keys.length;
        handle._lpKeys = keys.slice(0, MAX_PREVIEW);
        handle._lpLook = null;              // FCC's Label look setting, until the person picks
        handle._lpPrinter = null;           // chosen once the printers are read
        handle._lpDrawSeq = 0;
        handle._lpOpener = o.opener || (document.activeElement && document.activeElement !== document.body ? document.activeElement : null);
        if (o.byKey === true) handle._keyQuietUntil = Date.now() + DOUBLE_PRESS_MS;
        else if (o.byKey === false) shield();
        handle.panel.addEventListener('click', (e) => {
            if (e.target.closest('[data-lp-close], [data-lp-cancel]')) {
                if (e.detail) shield();          // a pointer's press: what lay behind gets no second press
                _close(handle);
                return;
            }
            if (e.target.closest('[data-lp-go]')) _print(handle);
        });
        handle.panel.addEventListener('change', (e) => {
            const t = e.target;
            if (t && t.matches && t.matches('[data-lp-printer]')) {
                handle._lpPrinter = t.value || '';
                _say(handle, '');
                _paintPrinter(handle);
            } else if (t && t.matches && t.matches('[data-lp-look]')) {
                if (t.value !== 'r' && t.value !== 'copy') return;
                handle._lpLook = t.value;
                _say(handle, '');
                _draw(handle);
            } else if (t && t.matches && t.matches('[data-lp-tick]')) {
                // A label a job is printing now stays unticked (its note beside it says why).
                if (t.checked && _openJobFor(t.dataset.lpTick)) { t.checked = false; return; }
                if (t.checked) _offOf(handle).delete(t.dataset.lpTick); else _offOf(handle).add(t.dataset.lpTick);
                _paintTicks(handle);
            } else if (t && t.matches && t.matches('[data-lp-all]')) {
                const off = _offOf(handle);
                off.clear();
                if (!t.checked) _drawnKeys(handle).forEach((k) => off.add(k));
                _paintTicks(handle);
            }
        });
        handle._lpKeysOn = (e) => _onKey(handle, e);
        document.addEventListener('keydown', handle._lpKeysOn, true);
        // Group 70b.7: a − or + pressed in the queue while the window is up changes its
        // counts (and a label printed or taken off since leaves them).
        handle._lpQueueOn = () => { if (!handle._lpClosed) _paintTicks(handle); };
        document.addEventListener('inventory:queue-updated', handle._lpQueueOn);
        // A window opened meanwhile would sit under this one: this one gives way.
        handle._lpShows = (e) => { if (!(e && e.target === host)) _close(handle, { keepFocus: true }); };
        document.addEventListener('show.bs.modal', handle._lpShows);
        document.addEventListener('show.bs.offcanvas', handle._lpShows);
        try { handle.panel.focus({ preventScroll: true }); } catch (_) { /* noop */ }
        _paintPrinter(handle);
        _startPoll();
        _draw(handle);
        return handle;
    };

    // The print queue window: its job list is read while it is up.
    if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
        // The window closed another way (its host, the print queue window, closed under
        // it: mountOverlay's cascade): it is closed here too.
        document.addEventListener('fcc:overlay-closed', (e) => {
            const d = e && e.detail;
            // The stop question closed with its host (the print queue window): unanswered.
            if (d && d.id === STOP_ID && _stop && _stop.handle.element === d.element) {
                const q = _stop;
                _stop = null;
                if (q.onKey) document.removeEventListener('keydown', q.onKey, true);
                return;
            }
            if (!d || d.id !== OVERLAY_ID || !_current || _current.element !== d.element) return;
            const handle = _current;
            handle._lpClosed = true;
            _unlisten(handle);
            _current = null;
            _closedAt = Date.now();
        });
        document.addEventListener('show.bs.modal', (e) => {
            if (e && e.target && e.target.id === 'queueModal') _startPoll();
        });
        document.addEventListener('hidden.bs.modal', (e) => {
            if (e && e.target && e.target.id === 'queueModal' && !_current) _stopPoll();
        });
        document.addEventListener('click', (e) => {
            const btn = e.target && e.target.closest ? e.target.closest('#queue-label-jobs [data-lj-act]') : null;
            if (!btn) return;
            // The list is drawn again once the answer is in: the second press of a double
            // click lands on whatever is drawn there by then, and reaches nothing.
            if (e.detail) shield();
            // Group 70b.7: Cancel on a job being printed asks first.
            if (btn.dataset.ljAsk) { _askStop(btn, !e.detail); return; }
            _jobAction(btn);
        });
        // A key answered the Stop question: the second press of that double Enter or Space
        // presses nothing for DOUBLE_PRESS_MS on what the keyboard was handed (the job's
        // Cancel after Don't stop, 🖨️ Print labels after a stop; the review of Group 70b.7: it
        // asked again on Stop, or opened the print window). A scan's keys, and keys typed in
        // a box, go on.
        document.addEventListener('keydown', (e) => {
            if ((e.key !== 'Enter' && e.key !== ' ') || !_keyAnswerAt) return;
            if (Date.now() - _keyAnswerAt >= DOUBLE_PRESS_MS) { _keyAnswerAt = 0; return; }
            const t = e.target;
            if (t && (t.isContentEditable || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT'
                    || (t.tagName === 'INPUT' && !/^(checkbox|radio|button|submit|reset)$/i.test(t.type || '')))) return;
            const scan = e.key === 'Enter'
                ? (typeof window.enterIsAScan === 'function' && window.enterIsAScan())
                : (typeof window.scanIsArriving === 'function' && window.scanIsArriving());
            if (scan) return;
            e.preventDefault();
            e.stopImmediatePropagation();
        }, true);
    }

    // --- One label printed at once (Group 70b.6) --------------------------------------------
    //
    // Derek, 2026-12-16: "sometimes I've got a lot and I want to do a queue, and sometimes I
    // just want a quick one and just do a single and not have to mess with the queue"; "And
    // anything that doesn't instant print or gets refused by the printer or the helper
    // immediately goes into the queue." With Settings → 🖥️ This Browser → Label print buttons
    // on "Print the label at once", a 🖨️ that stands for one label (inv_queue.js's
    // labelPrintPress; never a place's, Group 70c) prints it straight away: the label joins the print queue first, as it
    // always did (and the 🏷️ Label Backlog), then FCC makes a print job of it alone on this
    // browser's label printer (the one it last printed on from the print window, else FCC's
    // only one: _startPrinter), in the Label look setting's look. So a label that doesn't
    // print, whatever stopped it, is in the queue: it leaves only once its printer says it
    // printed (70.1's rule). The page follows that job for a while and says how it ended.
    // With no printer to print on, the label is queued and the toast says why. The queue
    // stays the default: his first word was the queue, and a batch shares one blank start of
    // tape.
    const PRINT_BUTTON_KEY = 'fcc.labels.printButton';
    const PRINT_AT_ONCE = 'Print the label at once';
    const ADD_TO_QUEUE = 'Add the label to the print queue';
    const FOLLOW_MS = 180000;       // how long the page follows a job a press made
    const FOLLOW_EVERY_MS = 2500;   // the tests set window.fccLabelFollowMs / fccLabelFollowForMs
    const _nowOut = new Set();      // keys whose press is on its way: a double press prints once
    const _followed = new Map();    // job id -> { name, pname, since }
    let _followTimer = null;
    let _followBusy = false;
    let _unkept = null;             // a pick this browser couldn't store, kept until a reload

    window.labelPrintsAtOnce = () => {
        if (_unkept) return _unkept === PRINT_AT_ONCE;
        try { return window.localStorage.getItem(PRINT_BUTTON_KEY) === PRINT_AT_ONCE; } catch (_) { return false; }
    };
    // A card's 🖨️ says what a press does (read when the card is drawn): queued, pressed
    // again it adds a copy (inv_queue.js's labelPrintPress).
    window.labelPrintTitle = () => (window.labelPrintsAtOnce()
        ? "Print this label now, on this browser's label printer" : 'Add to the print queue (press again for another copy)');

    const _cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
    const _followEvery = () => (typeof window.fccLabelFollowMs === 'number' ? window.fccLabelFollowMs : FOLLOW_EVERY_MS);
    const _followFor = () => (typeof window.fccLabelFollowForMs === 'number' ? window.fccLabelFollowForMs : FOLLOW_MS);

    // Group 70d.2: the label printer this browser prints on (its last, else FCC's only one),
    // '' when there is none or FCC didn't answer: a place's window offers Print now only with one.
    window.labelPrinterFor = async function () {
        await _pollJobs();
        const printers = Array.isArray(_printers) && !_readFailed ? _printers : null;
        return printers ? _startPrinter(printers) : '';
    };

    // Group 70d.2: print labels the queue holds now, in their order, as one job on this
    // browser's printer, and follow it to a toast. `what` names them ("SHELF-1's 12 labels").
    // Answers true when the job was made; a label that doesn't print stays in the queue.
    window.labelPrintKeys = async function (keys, what) {
        const list = (Array.isArray(keys) ? keys : []).map(String).filter(Boolean);
        if (!list.length) return false;
        await _pollJobs();
        const printers = Array.isArray(_printers) && !_readFailed ? _printers : null;
        const printer = printers ? _startPrinter(printers) : '';
        if (!printer) {
            toast(`${_cap(what)} ${list.length > 1 ? 'are' : 'is'} in the print queue, but `
                + (!printers ? "FCC didn't answer, so nothing was printed." : 'this browser has no label printer: '
                    + "print from 🛒 Queue → 🖨️ Print labels… to choose one."), 'warning', 7000);
            return false;
        }
        const pname = (printers.find((p) => p.id === printer) || {}).name || 'the label printer';
        let data = null, answered = false;
        try {
            const res = await post('/api/label_jobs', { printer, keys: list }, PRINT_TIMEOUT_MS);
            answered = true;
            data = await res.json().catch(() => null);
        } catch (_) {
            data = null;
        }
        if (data && data.success === true && Array.isArray(data.jobs) && data.jobs.length) {
            _remember(printer);
            _painted = ++_seq;
            const made = new Set(data.jobs.map((j) => j && j.id));
            _jobs = data.jobs.concat((Array.isArray(_jobs) ? _jobs : []).filter((j) => j && !made.has(j.id)));
            _paintJobs();
            const many = list.length > 1;
            toast(`Printing ${what} on “${pname}”.`, 'info', 4000);
            _follow(data.jobs[0], what, pname, many ? list.length : 1, { what, ends: {
                printed: (f, j) => {
                    const d = _doneSum(j);
                    if (d && d.left_out > 0) {
                        return [`${d.printed ? `${d.printed} of ${f.what} printed` : `${_cap(f.what)} didn't print`} on `
                            + `“${f.pname}”: FCC left ${d.printed ? 'the rest' : 'them'} out (their count was lowered, or `
                            + 'they were taken off the print queue, while they waited).', 'info', 4000];
                    }
                    return [`${_cap(f.what)} printed on “${f.pname}”.`, 'success', 4000];
                },
                cancelled: (f) => [`The print of ${f.what} on “${f.pname}” was stopped: the labels that didn't print `
                    + 'stay in the print queue.', 'info', 4000],
            } });
            return true;
        }
        const words = data && typeof data.msg === 'string'
            ? `${data.msg} ${_cap(what)} stay in the print queue.`
            : (answered ? "FCC's answer couldn't be read" : "FCC didn't answer")
                + `, so the page can't tell whether ${what} went to print. They are in the print queue: 🛒 Queue's job list says.`;
        toast(words, 'warning', 7000);
        logLine(`⚠️ Print labels: ${esc(words)}`, 'WARNING');
        _pollJobs();
        return false;
    };

    window.labelPrintNow = async function (item) {
        if (!item || item.id == null) return;
        if (!item.type) item.type = 'spool';
        const key = keyOf(item);
        if (_nowOut.has(key)) return;            // the second press of a double press
        _nowOut.add(key);
        try {
            await _printNow(item, key);
        } finally {
            _nowOut.delete(key);
        }
    };

    async function _printNow(item, key) {
        const name = nameOfKey(key);
        await _pollJobs();                       // FCC's label printers, as they are now
        const printers = Array.isArray(_printers) && !_readFailed ? _printers : null;
        const printer = printers ? _startPrinter(printers) : '';
        if (!printer) {
            // Nothing to print it on: it is queued, as the 🖨️ always did, and the toast says why.
            const why = !printers
                ? "FCC didn't answer, so it wasn't printed"
                : (!printers.length
                    ? 'FCC has no label printer to print it on yet (⚙️ Settings → 🏷️ Label Printers)'
                    : "this browser has no label printer yet: print once from 🛒 Queue → 🖨️ Print labels… to choose one");
            const added = typeof window.addToQueue === 'function' && window.addToQueue(item);
            toast(added ? `Added ${name}'s label to the print queue: ${why}.`
                : `${_cap(name)}'s label is in the print queue: ${why}.`, 'warning', 7000);
            return;
        }
        const pname = (printers.find((p) => p.id === printer) || {}).name || 'the label printer';
        const queued = typeof window.queueLabelThen === 'function' ? await window.queueLabelThen(item) : null;
        if (!queued || !queued.held) {
            const words = (queued && queued.answered
                ? `FCC's print queue doesn't hold ${name}'s label, so it wasn't printed.`
                : `FCC didn't answer, so ${name}'s label may not be in the print queue, and it wasn't printed.`)
                + ' Check the 🛒 Queue, then press 🖨️ again.';
            toast(words, 'warning', 7000);
            logLine(`⚠️ Print labels: ${esc(words)}`, 'WARNING');
            return;
        }
        let data = null;
        let answered = false;
        try {
            const res = await post('/api/label_jobs', { printer, keys: [key] }, PRINT_TIMEOUT_MS);
            answered = true;
            data = await res.json().catch(() => null);
        } catch (_) {
            data = null;
        }
        if (data && data.success === true && Array.isArray(data.jobs) && data.jobs.length) {
            _remember(printer);
            // The new job shows in the print queue's list at once.
            _painted = ++_seq;
            const made = new Set(data.jobs.map((j) => j && j.id));
            _jobs = data.jobs.concat((Array.isArray(_jobs) ? _jobs : []).filter((j) => j && !made.has(j.id)));
            _paintJobs();
            // A label queued for several copies prints them all (Group 70b.6): the job says how many.
            const held = (Array.isArray(data.jobs[0] && data.jobs[0].labels) ? data.jobs[0].labels : [])
                .find((l) => keyOf(l) === key);
            const copies = copiesOfItem(held);
            const what = _labelWhat(name, copies);
            const s = helperState((Array.isArray(_printers) ? _printers : []).find((p) => p.id === printer));
            if (s.tone === 'warn') toast(`${_cap(what)} ${copies > 1 ? 'wait' : 'waits'} for “${pname}”. ${s.words}`, 'warning', 7000);
            else toast(`Printing ${what} on “${pname}”.`, 'info', 4000);
            _follow(data.jobs[0], name, pname, copies);
            return;
        }
        if (data && typeof data.msg === 'string') {
            // Already in a print job (a double press, or a print from the window): that job
            // goes on. Any other refusal is FCC's words; the label stays in the queue.
            if (Array.isArray(data.in_job) && data.in_job.includes(key)) {
                toast(`${_cap(name)}'s label is in a print job already: 🛒 Queue's job list follows it.`, 'info', 4000);
            } else {
                toast(`${data.msg} ${_cap(name)}'s label stays in the print queue.`, 'warning', 7000);
            }
            _pollJobs();
            return;
        }
        const words = (answered
            ? `FCC's answer couldn't be read, so the page can't tell whether ${name}'s label was sent to print.`
            : `FCC didn't answer, so the page can't tell whether ${name}'s label was sent to print.`)
            + " It is in the print queue: pressing 🖨️ again prints it only if no print job holds it already.";
        toast(words, 'warning', 7000);
        logLine(`⚠️ Print labels: ${esc(words)}`, 'WARNING');
        _pollJobs();
    }

    // "#57's label", or "2 copies of #57's label" (Group 70b.6).
    const _labelWhat = (name, copies) => (copies > 1 ? `${copies} copies of ${name}'s label` : `${name}'s label`);

    // How a followed job ended, in a toast: [words, type, ms]. Group 70b.7: a job printed
    // copy by copy says what printed from its done_copies (FCC's count): a job cancelled
    // after a copy printed is never "cancelled: its label is still in the print queue".
    const _copiesWord = (n) => (n === 1 ? '1 copy' : `${n} copies`);
    const _ENDS = {
        printed: (f, j) => {
            const d = _doneSum(j);
            if (d && d.left_out > 0) {
                if (!d.printed) {
                    return [`${_cap(f.what)} didn't print on “${f.pname}”: FCC left ${f.copies > 1 ? 'them' : 'it'} out `
                        + '(its count was lowered, or it was taken off the print queue, while it waited).', 'info', 4000];
                }
                return [`${_cap(_copiesWord(d.printed))} of ${f.name}'s label printed on “${f.pname}”; `
                    + `${d.left_out === 1 ? 'the other one was' : `the other ${d.left_out} were`} left out.`, 'success', 4000];
            }
            return [`${_cap(f.what)} printed on “${f.pname}”.`, 'success', 4000];
        },
        failed: (f, j) => {
            const d = _doneSum(j);
            if (d && d.printed > 0) {
                return [`${_cap(f.what)} stopped part-way on “${f.pname}”${j.words ? `: ${sentence(j.words)}` : '.'}`, 'error', 7000];
            }
            return [`${_cap(f.what)} didn't print on “${f.pname}”${j.words ? `: ${sentence(j.words)}` : '.'}`
                + (f.copies > 1 ? " They're still in the print queue." : " It's still in the print queue."), 'error', 7000];
        },
        unsure: (f, j) => {
            const d = _doneSum(j);
            if (d && d.printed > 0) {
                return [`FCC can't tell whether all of ${f.what} printed on “${f.pname}”${j.words ? `: ${sentence(j.words)}` : '.'}`
                    + " Answer it in 🛒 Queue's job list.", 'warning', 7000];
            }
            return [`FCC can't tell whether ${f.what} printed on “${f.pname}”${j.words ? `: ${sentence(j.words)}` : '.'}`
                + ` Say whether ${f.copies > 1 ? 'they' : 'it'} did in 🛒 Queue's job list.`, 'warning', 7000];
        },
        cancelled: (f, j) => {
            const d = _doneSum(j);
            if (d && d.printed > 0) {
                const rest = d.taken_off > 0
                    ? `: you took ${d.taken_off === 1 ? 'the other one' : `the other ${d.taken_off}`} off the print queue`
                    : (d.stays > 0 ? `: ${d.stays === 1 ? 'the other one stays' : `the other ${d.stays} stay`} in the print queue` : '');
                return [`${_cap(f.name)}'s print job was cancelled after ${_copiesWord(d.printed)} of its ${d.total} printed${rest}.`,
                    'info', 4000];
            }
            if (d && d.taken_off > 0 && !d.stays) {
                return [`${_cap(f.name)}'s print job was cancelled, and you took its label off the print queue.`, 'info', 4000];
            }
            return [`${_cap(f.name)}'s print job was cancelled: its label is still in the print queue.`, 'info', 4000];
        },
    };

    // `words` (Group 70d.2): a job of several labels names itself ({what, ends}): `what` its
    // labels ("SHELF-1's 12 labels"), `ends` its own words for an end state the default's
    // one-label words don't fit.
    function _follow(job, name, pname, copies, words) {
        if (!job || !job.id) return;
        const n = copies > 1 ? copies : 1;
        _followed.set(job.id, { name, pname, copies: n, what: (words && words.what) || _labelWhat(name, n),
            ends: (words && words.ends) || null, since: clock() });
        if (!_followTimer) _followTimer = setInterval(_followTick, _followEvery());
    }

    async function _followTick() {
        if (_followBusy) return;
        if (!_followed.size) { clearInterval(_followTimer); _followTimer = null; return; }
        _followBusy = true;
        try { await _pollJobs(); } finally { _followBusy = false; }
        const jobs = Array.isArray(_jobs) ? _jobs : [];
        _followed.forEach((f, jid) => {
            const j = jobs.find((x) => x && x.id === jid);
            const end = j && ((f.ends && f.ends[j.state]) || _ENDS[j.state]);
            if (end) {
                _followed.delete(jid);
                const [msg, type, ms] = end(f, j);
                toast(msg, type, ms);
                return;
            }
            if (_held(j) && !f.heldSaid) {
                // Said once: the job list follows it from here, with its Cancel.
                f.heldSaid = true;
                const them = f.copies > 1;
                toast(`Windows is holding ${f.what} for “${f.pname}”: ${sentence(j.held)} `
                    + `${them ? 'They print' : 'It prints'} once the printer is ready, or cancel ${them ? 'them' : 'it'} `
                    + "in 🛒 Queue's job list.", 'warning', 7000);
            }
            if (clock() - f.since > _followFor()) {
                _followed.delete(jid);
                if (f.heldSaid) return;          // its hold was said, and the job list has it
                toast(_readFailed
                    ? `FCC didn't answer just now, so the page can't tell whether ${f.what} printed: 🛒 Queue's job list shows what FCC has.`
                    : `${_cap(f.what)} ${f.copies > 1 ? "haven't" : "hasn't"} printed yet: 🛒 Queue's job list follows it.`, 'info', 4000);
            }
        });
        if (!_followed.size && _followTimer) { clearInterval(_followTimer); _followTimer = null; }
    }

    // The spool and filament windows' button says what a press does: ➕ Queue Label, or
    // 🖨️ Print Label with the setting on; and the setting's two selects (Settings', the
    // print queue window's) show it.
    function _paintWindowButtons() {
        if (typeof document === 'undefined' || typeof document.getElementById !== 'function') return;
        const now = window.labelPrintsAtOnce();
        const value = now ? PRINT_AT_ONCE : ADD_TO_QUEUE;
        if (typeof document.querySelectorAll === 'function') {
            document.querySelectorAll(PREF_SELECTS).forEach((sel) => {
                if (sel.value !== value) sel.value = value;
                if (sel.classList && sel.classList.contains('cfgset-input')) sel.dataset.initial = value;
            });
        }
        [['btn-print-action', 'its label'], ['btn-fil-print-action', 'its swatch label']].forEach(([id, what]) => {
            const b = document.getElementById(id);
            if (!b) return;
            const words = now ? '🖨️ Print Label' : '➕ Queue Label';
            if (String(b.textContent || '').replace(/\s+/g, ' ').trim() !== words) b.textContent = words;
            b.title = now ? `Prints ${what} now, on this browser's label printer.` : `Adds ${what} to the print queue.`;
        });
    }
    window.paintLabelPrintButtons = _paintWindowButtons;

    // Settings → 🖥️ This Browser → Label print buttons, and the same switch at the top of the
    // print queue window (Derek, 2026-12-16, (b)): stored as soon as it is picked, with no
    // Save, as Text size is (titlebar_prefs.js's way), and a scan never picks a choice.
    const PREF_SELECTS = `.cfgset-input[data-key="${PRINT_BUTTON_KEY}"], [data-label-print-pref]`;
    const _isPrintPref = (el) => !!(el && el.matches && el.matches(PREF_SELECTS));
    if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
        document.addEventListener('change', (e) => {
            const t = e.target;
            if (!_isPrintPref(t) || (t.value !== PRINT_AT_ONCE && t.value !== ADD_TO_QUEUE)) return;
            let stored = false;
            try { window.localStorage.setItem(PRINT_BUTTON_KEY, t.value); stored = true; } catch (_) { /* said below */ }
            _unkept = stored ? null : t.value;
            if (stored) {
                t.dataset.initial = t.value;
            } else {
                toast('Label print buttons changed, but this browser could not keep it (private mode or storage '
                    + 'blocked): it goes back to adding the label to the print queue when the page reloads.', 'warning', 7000);
            }
            _paintWindowButtons();
        });
        document.addEventListener('keydown', (e) => {
            if (!_isPrintPref(e.target)) return;
            if (e.ctrlKey || e.altKey || e.metaKey) return;
            if (typeof e.key === 'string' && e.key.length === 1) e.preventDefault();
        }, true);
        document.addEventListener('DOMContentLoaded', _paintWindowButtons);
        // The print queue window shows the setting as this browser has it now (another tab
        // of this browser may have changed it).
        document.addEventListener('show.bs.modal', (e) => {
            if (e && e.target && e.target.id === 'queueModal') _paintWindowButtons();
        });
        _ensureStyle();
        _paintWindowButtons();
    }

    // --- Settings: the label printers --------------------------------------------------------

    let _settingsSeq = 0;
    let _settingsWired = false;
    const _settingsBox = () => document.getElementById('config-label-printers');
    const MASK = '••••••••••••••••';

    function _settingsSay(text, tone) {
        const box = _settingsBox();
        const line = box && box.querySelector('[data-lps-notice]');
        if (!line) return;
        line.textContent = text || '';
        line.hidden = !text;
        if (tone) line.dataset.tone = tone; else delete line.dataset.tone;
    }

    function _printerHtml(p) {
        const s = helperState(p);
        const id = esc(p.id);
        return `<div class="fcc-lps-printer" data-lps-id="${id}" data-lps-token="${esc(p.token || '')}">
            <div class="fcc-lps-row">
                <label class="fcc-lps-label" for="lps-name-${id}">Name</label>
                <input type="text" class="form-control form-control-sm" id="lps-name-${id}" value="${esc(p.name)}"
                    maxlength="40" data-lps-name data-lps-was="${esc(p.name)}" autocomplete="off" spellcheck="false">
                <button type="button" class="btn btn-sm btn-outline-info" data-lps-act="rename" disabled>Save name</button>
            </div>
            <div class="fcc-lps-state"${s.tone ? ` data-tone="${s.tone}"` : ''}>${esc(s.words)}</div>
            <div class="fcc-lps-row">
                <label class="fcc-lps-label" for="lps-token-${id}">Token</label>
                <input type="text" readonly class="form-control form-control-sm" id="lps-token-${id}" value="${MASK}"
                    data-lps-token-box aria-label="${esc(`${p.name}'s token, hidden until you press Show`)}" autocomplete="off" spellcheck="false">
                <button type="button" class="btn btn-sm btn-outline-light" data-lps-act="show">Show</button>
                <button type="button" class="btn btn-sm btn-outline-info" data-lps-act="copy">Copy</button>
            </div>
            <div class="fcc-lps-row">
                <button type="button" class="btn btn-sm btn-outline-warning" data-lps-act="new_token">New token…</button>
                <button type="button" class="btn btn-sm btn-outline-danger" data-lps-act="remove">Remove…</button>
            </div>
        </div>`;
    }

    function _settingsHtml(printers) {
        const list = printers.length
            ? printers.map(_printerHtml).join('')
            : '<div class="fcc-lps-none">No label printer yet.</div>';
        return `<div class="fcc-lps-intro">FCC prints labels through a small helper program on the PC each label printer is plugged into.
                Add the printer here, named for where it is (such as the room), then copy its token into that helper's settings file:
                the README in FCC's label-helper folder says how. Each browser prints on the printer it last printed on.</div>
            <div data-lps-list>${list}</div>
            <div class="fcc-lps-add">
                <label class="fcc-lps-label" for="lps-add-name">Add one</label>
                <input type="text" class="form-control form-control-sm" id="lps-add-name" maxlength="40"
                    placeholder="Its name, such as the room it is in" data-lps-new autocomplete="off" spellcheck="false">
                <button type="button" class="btn btn-sm btn-info fw-bold" data-lps-act="add">➕ Add</button>
            </div>
            <div class="fcc-lps-notice" role="status" data-lps-notice hidden></div>`;
    }

    async function _readPrinters() {
        let data = null;
        let answered = false;
        try {
            const res = await fetchT('/api/label_printers', {}, 10000);
            answered = true;
            data = await res.json().catch(() => null);
        } catch (_) {
            data = null;
        }
        if (data && Array.isArray(data.printers)) return { data };
        return {
            words: answered ? "FCC's answer couldn't be read, so the label printers couldn't be listed."
                : "FCC didn't answer, so the label printers couldn't be listed.",
        };
    }

    window.renderLabelPrinters = async function (opts) {
        const box = _settingsBox();
        if (!box) return;
        _ensureStyle();
        _wireSettings();
        const seq = ++_settingsSeq;
        const keepSaid = opts && opts.say;
        const read = await _readPrinters();
        if (seq !== _settingsSeq || !box.isConnected) return;
        if (!read.data) {
            box.innerHTML = `<div class="fcc-lps-notice" data-tone="warn">${esc(read.words)}
                <button type="button" class="btn btn-sm btn-outline-info ms-2" data-lps-act="retry">↻ Try again</button></div>`;
            return;
        }
        _serverNow = typeof read.data.server_now === 'number' ? read.data.server_now : _serverNow;
        _readAt = clock();
        // The keyboard stays where it was: on the same printer's same control.
        const a = document.activeElement;
        const keep = a && box.contains(a)
            ? { id: a.closest('[data-lps-id]') ? a.closest('[data-lps-id]').dataset.lpsId : '',
                act: a.dataset ? (a.dataset.lpsAct || (a.hasAttribute('data-lps-new') ? 'new' : '')) : '' }
            : null;
        box.innerHTML = _settingsHtml(read.data.printers);
        if (keepSaid) _settingsSay(keepSaid.text, keepSaid.tone);
        const focusOn = (opts && opts.focus) || keep;
        if (focusOn) {
            let el = null;
            if (focusOn.act === 'new') el = box.querySelector('[data-lps-new]');
            else {
                const row = Array.from(box.querySelectorAll('[data-lps-id]')).find((r) => r.dataset.lpsId === focusOn.id);
                el = row && focusOn.act ? row.querySelector(`[data-lps-act="${focusOn.act}"]`) : null;
                if (!el && row) el = row.querySelector('[data-lps-act="copy"]');
            }
            if (!el) el = box.querySelector('[data-lps-new]');
            if (el) { try { el.focus({ preventScroll: true }); } catch (_) { /* noop */ } }
        }
    };

    // The answer's words, and whether FCC kept the change.
    const _notSaved = (data) => (data && data.warning ? ` ${data.warning}` : '');

    async function _settingsCall(method, url, body) {
        let data = null;
        let answered = false;
        try {
            const res = await fetchT(url, {
                method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}),
            }, 15000);
            answered = true;
            data = await res.json().catch(() => null);
        } catch (_) {
            data = null;
        }
        if (data && typeof data === 'object' && (data.success === true || typeof data.msg === 'string')) return data;
        return {
            success: false,
            unsure: true,
            msg: answered ? "FCC's answer couldn't be read, so the page can't tell whether that worked. The list below shows what FCC has."
                : "FCC didn't answer, so the page can't tell whether that worked. The list below shows what FCC has.",
        };
    }

    // The token copied: the clipboard where the page may use it (a secure page: localhost,
    // or https), else the browser's copy command on a hidden box, else the token shown and
    // selected for Ctrl+C. FCC is usually reached by plain http on a home network, where
    // the clipboard isn't offered.
    async function _copyToken(row) {
        const token = row.dataset.lpsToken || '';
        const box = row.querySelector('[data-lps-token-box]');
        if (!token) return;
        if (navigator.clipboard && window.isSecureContext) {
            try {
                await navigator.clipboard.writeText(token);
                _settingsSay('Token copied: paste it into the helper\'s settings file, on its "token" line.');
                return;
            } catch (_) { /* the copy command below */ }
        }
        // The copy command's own event puts the token in the clipboard, and only an event
        // that ran counts as copied; its hidden box sits in the row, inside Settings' window
        // (the review of Group 70b: in the page's body, Bootstrap's focus trap took the focus
        // back into the window, the copy had nothing selected, and the page still said
        // "Token copied").
        let copied = false;
        const ta = document.createElement('textarea');
        ta.value = token;
        ta.setAttribute('readonly', '');
        ta.setAttribute('aria-hidden', 'true');
        ta.tabIndex = -1;
        ta.style.position = 'fixed';
        ta.style.left = '-9999px';
        (row || document.body).appendChild(ta);
        const back = document.activeElement;
        const onCopy = (e) => {
            if (!e.clipboardData) return;
            e.clipboardData.setData('text/plain', token);
            e.preventDefault();
            copied = true;
        };
        document.addEventListener('copy', onCopy, true);
        try {
            ta.focus({ preventScroll: true });
            ta.select();
            if (!(document.execCommand && document.execCommand('copy'))) copied = false;
        } catch (_) {
            copied = false;
        }
        document.removeEventListener('copy', onCopy, true);
        ta.remove();
        if (back && back.focus) { try { back.focus({ preventScroll: true }); } catch (_) { /* noop */ } }
        if (copied) {
            _settingsSay('Token copied: paste it into the helper\'s settings file, on its "token" line.');
            return;
        }
        if (box) {
            box.value = token;
            row.querySelector('[data-lps-act="show"]').textContent = 'Hide';
            try { box.focus(); box.select(); } catch (_) { /* noop */ }
        }
        _settingsSay("This browser wouldn't copy it: the token is shown and selected, so press Ctrl+C to copy it.", 'warn');
    }

    async function _settingsAct(btn) {
        const act = btn.dataset.lpsAct;
        const box = _settingsBox();
        const row = btn.closest('[data-lps-id]');
        const pid = row ? row.dataset.lpsId : '';
        const nameBox = row ? row.querySelector('[data-lps-name]') : null;
        const pname = nameBox ? (nameBox.dataset.lpsWas || '') : '';
        if (act === 'retry') { window.renderLabelPrinters(); return; }
        if (act === 'show' && row) {
            const tb = row.querySelector('[data-lps-token-box]');
            const shown = tb && tb.value !== MASK;
            if (tb) tb.value = shown ? MASK : (row.dataset.lpsToken || '');
            btn.textContent = shown ? 'Show' : 'Hide';
            return;
        }
        if (act === 'copy' && row) { _copyToken(row); return; }
        if (btn.dataset.lpsBusy) return;
        if (act === 'add') {
            const input = box && box.querySelector('[data-lps-new]');
            const name = input ? input.value.trim() : '';
            if (!name) {
                _settingsSay('Type its name first, such as the room it is in.', 'warn');
                if (input) { try { input.focus(); } catch (_) { /* noop */ } }
                return;
            }
            btn.dataset.lpsBusy = '1';
            const data = await _settingsCall('POST', '/api/label_printers', { name });
            delete btn.dataset.lpsBusy;
            if (data.success === true && data.printer) {
                await window.renderLabelPrinters({
                    say: { text: `Added “${data.printer.name}”. Now copy its token into its helper's settings file.${_notSaved(data)}`, tone: data.warning ? 'warn' : '' },
                    focus: { id: data.printer.id, act: 'copy' },
                });
            } else {
                _settingsSay(data.msg, 'warn');
                if (data.unsure) window.renderLabelPrinters({ say: { text: data.msg, tone: 'warn' } });
            }
            return;
        }
        if (act === 'rename' && row) {
            const input = row.querySelector('[data-lps-name]');
            const name = input ? input.value.trim() : '';
            if (!name || name === pname) return;
            btn.dataset.lpsBusy = '1';
            const data = await _settingsCall('PATCH', `/api/label_printers/${encodeURIComponent(pid)}`, { name });
            delete btn.dataset.lpsBusy;
            if (data.success === true) {
                window.renderLabelPrinters({ say: { text: `Renamed to “${data.printer ? data.printer.name : name}”.${_notSaved(data)}`, tone: data.warning ? 'warn' : '' } });
            } else {
                _settingsSay(data.msg, 'warn');
                if (data.unsure) window.renderLabelPrinters({ say: { text: data.msg, tone: 'warn' } });
            }
            return;
        }
        if ((act === 'new_token' || act === 'remove') && row) {
            if (typeof window.settingsDangerConfirm !== 'function') return;
            const remove = act === 'remove';
            const yes = await window.settingsDangerConfirm({
                id: 'fcc-lps-confirm',
                title: remove ? `Take “${pname}” off the list?` : `Make a new token for “${pname}”?`,
                lines: remove
                    ? ["Its helper's token stops working at once, and its print jobs still waiting are cancelled: their labels stay in the print queue.",
                        'A job its helper has taken already is marked as one FCC is unsure of, in the print queue window.']
                    : ["Its helper's copy of the old token stops working at once: copy the new one into its settings file.",
                        'Do this when a token was copied somewhere it shouldn\'t be.'],
                yesLabel: remove ? 'Take it off' : 'Make a new token',
            });
            if (!yes) return;
            btn.dataset.lpsBusy = '1';
            const data = remove
                ? await _settingsCall('DELETE', `/api/label_printers/${encodeURIComponent(pid)}`)
                : await _settingsCall('POST', `/api/label_printers/${encodeURIComponent(pid)}/new_token`);
            delete btn.dataset.lpsBusy;
            if (data.success === true) {
                let text;
                if (remove) {
                    const parts = [`“${pname}” is off the list.`];
                    if (data.cancelled) parts.push(`${data.cancelled === 1 ? '1 job' : `${data.cancelled} jobs`} waiting for it ${data.cancelled === 1 ? 'was' : 'were'} cancelled.`);
                    if (data.unsure) parts.push(`${data.unsure === 1 ? '1 job' : `${data.unsure} jobs`} its helper had taken ${data.unsure === 1 ? 'is' : 'are'} in the print queue window, to say whether ${data.unsure === 1 ? 'it' : 'they'} printed.`);
                    text = parts.join(' ') + _notSaved(data);
                } else {
                    text = `New token made for “${pname}”: copy it into its helper's settings file. The old one no longer works.${_notSaved(data)}`;
                }
                window.renderLabelPrinters({ say: { text, tone: data.warning ? 'warn' : '' }, focus: remove ? { act: 'new' } : { id: pid, act: 'copy' } });
                _pollJobs();
            } else {
                _settingsSay(data.msg, 'warn');
                if (data.unsure) window.renderLabelPrinters({ say: { text: data.msg, tone: 'warn' } });
            }
        }
    }

    function _wireSettings() {
        if (_settingsWired || typeof document === 'undefined') return;
        _settingsWired = true;
        // A label scanned into a name box is a scan, never a printer's name (the field
        // capture's labels rule); installed before the Enter listener below, which a scan's
        // Enter then never reaches.
        if (typeof window.installFieldScanCapture === 'function') {
            window.installFieldScanCapture({
                match: (el) => !!(el && el.matches && el.matches('#config-label-printers input[type="text"]:not([readonly])')),
                labels: true,
            });
        }
        document.addEventListener('click', (e) => {
            const btn = e.target && e.target.closest ? e.target.closest('#config-label-printers [data-lps-act]') : null;
            if (!btn || btn.disabled) return;
            // A button that asks first, or redraws the section, takes no second press of a
            // double click (it would land on what is drawn there next).
            if (e.detail && btn.dataset.lpsAct !== 'show' && btn.dataset.lpsAct !== 'copy') shield();
            _settingsAct(btn);
        });
        document.addEventListener('input', (e) => {
            const t = e.target;
            if (!(t && t.matches && t.matches('#config-label-printers [data-lps-name]'))) return;
            const row = t.closest('[data-lps-id]');
            const save = row && row.querySelector('[data-lps-act="rename"]');
            if (save) save.disabled = !t.value.trim() || t.value.trim() === t.dataset.lpsWas;
        });
        // Enter in a name box saves it, Enter in the new one adds it (a person's Enter: a
        // scan's is the field capture's, which stops it before this listener).
        document.addEventListener('keydown', (e) => {
            if (e.key !== 'Enter' || e.repeat) return;
            const t = e.target;
            if (!(t && t.matches && t.matches('#config-label-printers input[type="text"]:not([readonly])'))) return;
            if (typeof window.enterIsAScan === 'function' && window.enterIsAScan()) return;
            e.preventDefault();
            const row = t.closest('[data-lps-id]');
            const btn = row ? row.querySelector('[data-lps-act="rename"]')
                : _settingsBox() && _settingsBox().querySelector('[data-lps-act="add"]');
            if (btn && !btn.disabled) _settingsAct(btn);
        });
    }

    if (typeof window.registerShortcut === 'function') {
        window.registerShortcut({
            id: 'label-print-escape', scope: 'Print Labels', keys: ['Esc'],
            description: 'Close the 🖨️ Print labels window. Nothing is printed until you press Print.'
        });
        // Group 70b.7: the question Cancel asks on a print job being printed.
        window.registerShortcut({
            id: 'label-stop-arrows', scope: 'Stop a Print Job', keys: ['←', '→'],
            description: 'Move between the answers (Tab too).'
        });
        window.registerShortcut({
            id: 'label-stop-enter', scope: 'Stop a Print Job', keys: ['Enter'],
            description: 'Press the answer the keyboard is on.'
        });
        window.registerShortcut({
            id: 'label-stop-escape', scope: 'Stop a Print Job', keys: ['Esc'],
            description: "Don't stop (or Don't cancel): the job goes on printing."
        });
    }
})();
