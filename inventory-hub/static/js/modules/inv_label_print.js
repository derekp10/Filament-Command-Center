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
//    it went) asks the person: It printed, Print again, It didn't print.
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
    const namesOf = (labels) => {
        const names = (labels || []).map((l) => nameOfKey(keyOf(l)));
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
    const _agoWords = (s) => (s < 90 ? `${Math.max(1, Math.round(s))} s ago`
        : s < 5400 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`);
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
${P} .fcc-lp-note { color:#ffda6a; font-size:var(--fcc-fs-small); flex-basis:100%; }
${P} .fcc-lp-gone { color:#ffda6a; font-size:var(--fcc-fs-row); padding:6px 8px; border:1px dashed #ffb74d;
    border-radius:6px; }
${P} .fcc-lp-btns { display:flex; gap:10px; justify-content:flex-end; flex-wrap:wrap; margin-top:10px; flex:0 0 auto; }
${P} .fcc-lp-foot { color:#ccc; font-size:var(--fcc-fs-small); margin-top:8px; padding-top:6px; flex:0 0 auto; }
@media (max-height: 520px) {
    ${P} .fcc-lp-sub, ${P} .fcc-lp-foot { display:none; }
}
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
#queue-label-jobs .fcc-lj-row[data-lj-state="unsure"] { border-color:#ffb74d; }
#queue-label-jobs .fcc-lj-row[data-lj-state="unsure"] .fcc-lj-state { color:#ffda6a; }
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

    function _pollJobs() {
        if (_pollOut) return Promise.resolve();
        _pollOut = true;
        const seq = ++_seq;
        return Promise.resolve()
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
        return all.filter((j) => {
            if (!j || typeof j !== 'object') return false;
            if (open.has(j.state)) return true;
            const age = _ageS(typeof j.done_at === 'number' ? j.done_at : j.made_at);
            if (age == null) return false;
            return j.state === 'failed' ? age < FAILED_SHOWN_S : age < DONE_SHOWN_S;
        });
    }

    function _jobHead(j) {
        const on = `“${j.printer_name || 'a label printer'}”`;
        switch (j.state) {
        case 'waiting': return `🖨️ Waiting for ${on}`;
        case 'taken': return `⏳ Printing on ${on}`;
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

    function _jobHtml(j) {
        const labels = Array.isArray(j.labels) ? j.labels : [];
        const age = _ageS(typeof j.done_at === 'number' ? j.done_at : j.made_at);
        const when = (j.state === 'printed' || j.state === 'cancelled') && age != null ? ` · ${_agoWords(age)}` : '';
        const words = j.words ? `<div class="fcc-lj-words">${esc(sentence(j.words))}</div>` : '';
        const acts = _jobActs(j);
        return `<div class="fcc-lj-row" data-lj-id="${esc(j.id)}" data-lj-state="${esc(j.state)}">
            <div class="fcc-lj-main"><span class="fcc-lj-state">${esc(_jobHead(j))}</span>:
                ${esc(countWords(labels.length))} (${esc(namesOf(labels))})${esc(when)}${words}</div>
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

    const DONE_WORDS = {
        cancel: (job) => (job.state === 'cancelled'
            ? `Cancelled: its ${countWords((job.labels || []).length)} stay in the print queue.` : 'Cancelled.'),
        again: (job) => `Printing ${countWords((job.labels || []).length)} again on “${job.printer_name}”.`,
        printed: (job) => `Marked printed: its ${countWords((job.labels || []).length)} left the print queue.`,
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

    // The Print button says what a press does now.
    function _sync(handle) {
        const go = _q(handle, '[data-lp-go]');
        if (!go) return;
        const n = Array.isArray(handle._lpLabels) ? handle._lpLabels.length : 0;
        go.textContent = n ? `🖨️ Print ${countWords(n)}` : '🖨️ Print';
        go.disabled = !!handle.busy || !n || !handle._lpPrinter;
        go.title = !n ? 'Nothing to print yet.'
            : (!handle._lpPrinter ? 'Pick a label printer first.' : 'Sends these labels to the printer.');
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

    function _labelHtml(lab) {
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
        return `<figure class="fcc-lp-label" data-lp-key="${esc(lab.key)}">
            ${img}
            <figcaption class="fcc-lp-cap"><span class="fcc-lp-name">${esc(name)}</span>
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
        body.innerHTML = goneHtml + labels.map(_labelHtml).join('')
            + (!labels.length ? '<div class="fcc-lp-error">Nothing here can be printed.</div>' : '');
        if (sub) {
            const cm = labels.reduce((s, l) => s + (Number(l.length_mm) || 0), 0) / 10;
            const queued = handle._lpQueued;
            const over = queued > handle._lpKeys.length
                ? ` The print queue holds ${queued}: FCC draws ${MAX_PREVIEW} at a time, so these are the first ${MAX_PREVIEW}. Print them, then print again for the rest.`
                : '';
            sub.textContent = labels.length
                ? `${countWords(labels.length)}, about ${cm.toFixed(1)} cm of tape plus the printer's blank lead-in, drawn as they print.${over}`
                : `Nothing to print.${over}`;
        }
        if (hint) hint.hidden = !handle._lpKeys.some((k) => String(k).startsWith('location:'));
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
        const printer = handle._lpPrinter;
        const pname = ((_printers || []).find((p) => p.id === printer) || {}).name || 'the label printer';
        const keys = handle._lpKeys.slice();
        handle.busy = true;
        _sync(handle);
        _paintPrinter(handle);
        _say(handle, `Sending ${countWords(handle._lpLabels.length)} to “${pname}”…`, 'busy');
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
        let copied = false;
        const ta = document.createElement('textarea');
        ta.value = token;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.left = '-9999px';
        document.body.appendChild(ta);
        const back = document.activeElement;
        try {
            ta.select();
            copied = !!(document.execCommand && document.execCommand('copy'));
        } catch (_) {
            copied = false;
        }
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
