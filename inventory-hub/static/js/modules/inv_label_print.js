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
    const nameOfKey = (key) => {
        const k = String(key == null ? '' : key);
        const i = k.indexOf(':');
        const type = i < 0 ? 'spool' : k.slice(0, i);
        const id = i < 0 ? k : k.slice(i + 1);
        if (type === 'filament') return `filament #${id}`;
        if (type === 'location') return id;
        return `#${id}`;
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
#queueModal .fcc-queue-copy-n { min-width:2.4rem; text-align:center; color:#fff; font-weight:700;
    font-size:var(--fcc-fs-row); }
@media (pointer: coarse) {
    #queueModal .fcc-queue-copy { min-width:44px; min-height:44px; }
}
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

    function _jobHead(j) {
        const on = `“${j.printer_name || 'a label printer'}”`;
        switch (j.state) {
        case 'waiting': return `🖨️ Waiting for ${on}`;
        case 'taken':
            if (j.cancel_asked) return `🚫 Cancelling on ${on}`;
            return j.held ? `⏸️ Held by Windows for ${on}` : `⏳ Printing on ${on}`;
        case 'unsure': return `❓ May have printed on ${on}`;
        case 'failed': return `❌ Didn't print on ${on}`;
        case 'printed': return `✅ Printed on ${on}`;
        case 'cancelled': return '🚫 Cancelled';
        default: return String(j.state || '');
        }
    }

    function _jobActs(j) {
        const b = (act, label, cls, title) => `<button type="button" class="btn btn-sm ${cls}" data-lj-act="${act}" title="${esc(title)}">${esc(label)}</button>`;
        switch (j.state) {
        case 'waiting':
            return b('cancel', 'Cancel', 'btn-outline-light', 'Cancel this job before its printer takes it. Its labels stay in the print queue.');
        case 'taken':
            // Only a job Windows is holding: one its helper is printing has no Cancel.
            return _held(j) ? b('cancel', 'Cancel', 'btn-outline-light',
                "Cancel this job: its helper cancels it in Windows' print queue. Its labels stay in the print queue.") : '';
        case 'unsure':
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

    function _jobHtml(j) {
        const labels = Array.isArray(j.labels) ? j.labels : [];
        const age = _ageS(typeof j.done_at === 'number' ? j.done_at : j.made_at);
        const when = (j.state === 'printed' || j.state === 'cancelled') && age != null ? ` · ${_agoWords(age)}` : '';
        const said = _held(j)
            ? `Windows is holding it: ${sentence(j.held)} It prints once the printer is ready.` : (j.words || '');
        const words = said ? `<div class="fcc-lj-words">${esc(sentence(said))}</div>` : '';
        const acts = _jobActs(j);
        return `<div class="fcc-lj-row" data-lj-id="${esc(j.id)}" data-lj-state="${esc(j.state)}"${_held(j) ? ' data-lj-held="1"' : ''}>
            <div class="fcc-lj-main"><span class="fcc-lj-state">${esc(_jobHead(j))}</span>:
                ${esc(countWords(countOf(labels)))} (${esc(namesOf(labels))})${esc(when)}${esc(_progressWords(j))}${words}</div>
            ${acts ? `<div class="fcc-lj-acts">${acts}</div>` : ''}
        </div>`;
    }

    function _paintJobs() {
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
    const DONE_WORDS = {
        cancel: (job) => {
            if (job.state === 'cancelled') return `Cancelled: ${_stays(job)} in the print queue.`;
            if (job.state === 'taken' && job.cancel_asked) {
                return `Cancelling: its helper cancels it in Windows' print queue, and ${_stays(job)} in the print queue.`;
            }
            return 'Cancelled.';
        },
        again: (job) => `Printing ${countWords(countOf(job.labels))} again on “${job.printer_name}”.`,
        printed: (job) => `Marked printed: its ${countWords(countOf(job.labels))} left the print queue.`,
    };

    async function _jobAction(btn) {
        const row = btn.closest('[data-lj-id]');
        const jid = row ? row.dataset.ljId : '';
        const act = btn.dataset.ljAct;
        if (!jid || !DONE_WORDS[act] || btn.disabled) return;
        row.querySelectorAll('button').forEach((b) => { b.disabled = true; });
        let data = null;
        let answered = false;
        try {
            const res = await post(`/api/label_jobs/${encodeURIComponent(jid)}/${act}`, {}, 15000);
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
            toast(DONE_WORDS[act](data.job), 'success', 4000);
        } else if (data && typeof data.msg === 'string') {
            toast(data.msg, 'warning', 7000);
        } else {
            const words = answered
                ? "FCC's answer couldn't be read, so the page can't tell whether that worked. The list shows what FCC has."
                : "FCC didn't answer, so the page can't tell whether that worked. The list shows what FCC has.";
            toast(words, 'warning', 7000);
            logLine(`⚠️ Print jobs: ${esc(words)}`, 'WARNING');
        }
        if (row.isConnected) row.querySelectorAll('button').forEach((b) => { b.disabled = false; });
        _paintJobs();
        _pollJobs();
    }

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
    // The pictures a press prints: every drawn one whose key is ticked.
    const _ticked = (handle) => (Array.isArray(handle._lpLabels) ? handle._lpLabels : [])
        .filter((l) => !_offOf(handle).has(l.key));
    // How many labels these pictures print, each key's copies counted (Group 70b.6).
    const _printCount = (labels) => (labels || []).reduce((s, l) => s + copiesOfKey(l.key), 0);
    // The keys the window drew, once each, in its order.
    const _drawnKeys = (handle) => {
        const keys = [];
        (Array.isArray(handle._lpLabels) ? handle._lpLabels : []).forEach((l) => {
            if (!keys.includes(l.key)) keys.push(l.key);
        });
        return keys;
    };

    // The Print button says what a press does now.
    function _sync(handle) {
        const go = _q(handle, '[data-lp-go]');
        if (!go) return;
        const drawn = Array.isArray(handle._lpLabels) ? handle._lpLabels.length : 0;
        const n = _printCount(_ticked(handle));
        go.textContent = n ? `🖨️ Print ${countWords(n)}` : '🖨️ Print';
        go.disabled = !!handle.busy || !n || !handle._lpPrinter;
        go.title = !drawn ? 'Nothing to print yet.'
            : (!n ? 'Tick a label to print it.'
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
    function _labelHtml(lab, first, on, pictures) {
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
        const off = _offOf(handle);
        const seen = new Set();
        const pictures = new Map();
        labels.forEach((lab) => pictures.set(lab.key, (pictures.get(lab.key) || 0) + 1));
        body.innerHTML = goneHtml + labels.map((lab) => {
            const first = !seen.has(lab.key);
            seen.add(lab.key);
            return _labelHtml(lab, first, !off.has(lab.key), pictures.get(lab.key));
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
        const cm = on.reduce((s, l) => s + (Number(l.length_mm) || 0) * copiesOfKey(l.key), 0) / 10;
        const all = _printCount(labels);
        const onN = _printCount(on);
        const queued = handle._lpQueued;
        const over = queued > handle._lpKeys.length
            ? ` The print queue holds ${queued}: FCC draws ${MAX_PREVIEW} at a time, so these are the first ${MAX_PREVIEW}. Print them, then print again for the rest.`
            : '';
        const tape = `about ${cm.toFixed(1)} cm of tape plus the printer's blank lead-in`;
        sub.textContent = !labels.length ? `Nothing to print.${over}`
            : (on.length === labels.length
                ? `${countWords(all)}, ${tape}, drawn as they print.${over}`
                : (on.length
                    ? `${onN} of ${countWords(all)} ticked, ${tape}. The others stay in the print queue.${over}`
                    : `None of the ${countWords(all)} ticked: tick the ones to print.${over}`));
    }

    // A tick changes nothing else on screen, so the keyboard stays where it was.
    function _paintTicks(handle) {
        const panel = handle && handle.panel;
        if (!panel) return;
        const off = _offOf(handle);
        panel.querySelectorAll('.fcc-lp-label[data-lp-key]').forEach((f) => {
            if (off.has(f.dataset.lpKey)) f.setAttribute('data-lp-off', ''); else f.removeAttribute('data-lp-off');
        });
        panel.querySelectorAll('[data-lp-tick]').forEach((c) => { c.checked = !off.has(c.dataset.lpTick); });
        const keys = _drawnKeys(handle);
        const on = keys.filter((k) => !off.has(k)).length;
        const all = _q(handle, '[data-lp-all]');
        if (all) {
            all.checked = !!keys.length && on === keys.length;
            all.indeterminate = on > 0 && on < keys.length;
        }
        const pick = _q(handle, '[data-lp-pick]');
        if (pick) pick.hidden = keys.length < 2;
        _paintSub(handle);
        _sync(handle);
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

    async function _print(handle) {
        if (!handle || handle.busy || handle._lpDrawing || !Array.isArray(handle._lpLabels)
            || !handle._lpLabels.length || !handle._lpPrinter) return;
        const n = _ticked(handle).length;
        if (!n) return;
        const printer = handle._lpPrinter;
        const pname = ((_printers || []).find((p) => p.id === printer) || {}).name || 'the label printer';
        // The ticked keys, and any key with no picture (its record is gone: FCC takes it
        // off the print queue when the helper takes the job, as ever).
        const off = _offOf(handle);
        const keys = handle._lpKeys.filter((k) => !off.has(k));
        handle.busy = true;
        _sync(handle);
        _paintPrinter(handle);
        // Copies counted, as the Print button counts them (the review of Group 70b).
        _say(handle, `Sending ${countWords(_printCount(_ticked(handle)))} to “${pname}”…`, 'busy');
        let data = null;
        let answered = false;
        try {
            const res = await post('/api/label_jobs', { printer, keys, look: handle._lpLook || undefined }, PRINT_TIMEOUT_MS);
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
            _jobAction(btn);
        });
    }

    // --- One label printed at once (Group 70b.6) --------------------------------------------
    //
    // Derek, 2026-12-16: "sometimes I've got a lot and I want to do a queue, and sometimes I
    // just want a quick one and just do a single and not have to mess with the queue"; "And
    // anything that doesn't instant print or gets refused by the printer or the helper
    // immediately goes into the queue." With Settings → 🖥️ This Browser → Label print buttons
    // on "Print the label at once", a 🖨️ that stands for one label (inv_queue.js's
    // labelPrintPress) prints it straight away: the label joins the print queue first, as it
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

    // How a followed job ended, in a toast: [words, type, ms].
    const _ENDS = {
        printed: (f) => [`${_cap(f.what)} printed on “${f.pname}”.`, 'success', 4000],
        failed: (f, j) => [`${_cap(f.what)} didn't print on “${f.pname}”${j.words ? `: ${sentence(j.words)}` : '.'}`
            + (f.copies > 1 ? " They're still in the print queue." : " It's still in the print queue."), 'error', 7000],
        unsure: (f, j) => [`FCC can't tell whether ${f.what} printed on “${f.pname}”${j.words ? `: ${sentence(j.words)}` : '.'}`
            + ` Say whether ${f.copies > 1 ? 'they' : 'it'} did in 🛒 Queue's job list.`, 'warning', 7000],
        cancelled: (f) => [`${_cap(f.name)}'s print job was cancelled: its label is still in the print queue.`, 'info', 4000],
    };

    function _follow(job, name, pname, copies) {
        if (!job || !job.id) return;
        const n = copies > 1 ? copies : 1;
        _followed.set(job.id, { name, pname, copies: n, what: _labelWhat(name, n), since: clock() });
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
            if (j && _ENDS[j.state]) {
                _followed.delete(jid);
                const [msg, type, ms] = _ENDS[j.state](f, j);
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
    }
})();
