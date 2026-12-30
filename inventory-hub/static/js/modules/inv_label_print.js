/* MODULE: PRINT LABELS (Group 70b.3) — FCC prints the print queue's labels on a label printer */
console.log("🚀 Loaded Module: PRINT LABELS");

// Three parts, one file:
//
// 1. Group 70d.1: the print queue window prints the queue itself (inv_print_queue.js: its
//    list, the preview of a row's labels, the printer and the look, Print). Its 🖨️ Print
//    labels… window, which drew every queued label as it prints over the queue window, is
//    part of it now. This file hands it what it reads here (window.fccLabelJobs: the jobs,
//    the printers, the printer this browser remembers, and the jobs a Print made).
//
//    Each browser remembers the printer it last printed on (localStorage
//    fcc.labels.printer, Derek's D4, 2026-12-16: "depending on where the print request
//    comes from, it prints for the printer attached to the pc/device"). It is written
//    only when a print is made, never by a change of the dropdown (a scan's letters typed
//    on it move it).
//
// 2. The print jobs, listed at the top of the print queue window (#queue-label-jobs;
//    Group 70d.1, Derek's B4: "put the printing status on top"): each open job, a failed one (a day), and the ones that printed or
//    were cancelled in the last few minutes, read from GET /api/label_jobs every POLL_MS
//    while the window is up. A job FCC is unsure of (its helper took it and never said how
//    it went) asks the person: It printed, Send the job again, It didn't print. A job its helper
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
//    calls it): each label printer with how its PC stands and, until one is set up, the
//    steps that set it up (Group 70e, Derek's pick of 2026-12-24: a line to paste into
//    PowerShell first, a file to download below it, for whoever would rather not paste one,
//    and Read what it runs). Manual set-up…: its token (shown on asking, copied with a button) and
//    New token…. New token… and Remove… ask first, opening on Cancel
//    (window.settingsDangerConfirm). While it is in view the printers are read again every
//    few seconds, so one turns green by itself once its PC is set up. A box adds one.

(function () {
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
    const logLine = (msg, level) => { if (typeof window.logClientEvent === 'function') window.logClientEvent(msg, level); };   // log-text-ok: its callers escape
    const fetchT = (url, opts, ms) => (typeof window.fetchT === 'function' ? window.fetchT(url, opts, ms) : fetch(url, opts));
    const clock = () => ((typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now());
    const post = (url, body, ms) => fetchT(url, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}),
    }, ms);
    const sentence = (s) => { const t = String(s == null ? '' : s).trim(); return !t || /[.!?…]$/.test(t) ? t : `${t}.`; };
    const countWords = (n) => (n === 1 ? '1 label' : `${n} labels`);
    // A label printer as a sentence names it: "the Computer room printer", "the Office printer",
    // "Derek's printer" (Derek, 2026-12-24: "printing on computer room seems a bit odd").
    const thePrinter = (name) => {
        const n = String(name == null ? '' : name).trim();
        if (!n) return 'a label printer';
        return `${/^(?:the|my|our|your)\b|['’]s\b/i.test(n) ? '' : 'the '}${n}${/\bprinter\b/i.test(n) ? '' : ' printer'}`;
    };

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
    // A set-up takes its printer first, then ends the older helper, builds its own and starts it:
    // some seconds, unless it stopped part-way.
    const SETTING_UP_S = 120;
    const _settingUp = (p) => p.waits === 'set_up' && !(_ageS(p.token_at) > SETTING_UP_S);
    const _whose = (p) => (p.pc ? `the helper on ${p.pc}` : 'its helper');
    // {words, tone}: tone 'ok' or 'warn'.
    function helperState(p) {
        if (!p) return { words: '', tone: '' };
        const settings = '⚙️ Settings, 🏷️ Label Printers';
        // No helper has asked with its present token yet, and FCC knows why (label_jobs.WAITS).
        if (p.waits === 'added' || p.waits === 'removed') {
            return { words: `No PC is set up for it yet: ${settings} says how. The labels wait until one is.`, tone: 'warn' };
        }
        if (p.waits === 'set_up') {
            return {
                words: _settingUp(p) ? `${p.pc} is being set up for it, so the labels wait for its helper to start.`
                    : `The set-up on ${p.pc} hasn't finished. If its window is closed, set that PC up again, from ${settings}. The labels wait for it.`,
                tone: 'warn',
            };
        }
        if (p.waits === 'new_token') {
            return { words: `It has a new token, and ${_whose(p)} still has the old one, so FCC gives it no labels: set ${p.pc ? 'that' : 'its'} PC up again, from ${settings}.`, tone: 'warn' };
        }
        const age = _ageS(p.seen_at);
        const on = p.pc ? ` on ${p.pc}` : '';
        // Said by a helper heard just now: once its PC is off, whether the printer is on says nothing.
        if (p.helper_says && age != null && age <= HELPER_QUIET_S) {
            return { words: `Its helper${on} says the printer isn't ready: ${sentence(p.helper_says)} The labels wait until it is.`, tone: 'warn' };
        }
        // A PC FCC's own set-up set up: the helper is in its Start menu (Group 70e). A copy put there by hand isn't.
        const start = p.by_hand ? 'start it there, with FCC label helper.cmd in its folder' : 'open the Start menu there and type FCC label helper';
        if (age == null) {
            return {
                words: p.pc ? `Its helper${on} hasn't asked FCC for work since FCC started: ${start}. The labels wait for it.`
                    : `Its helper hasn't asked FCC for work since FCC started: start it on the PC this printer is plugged into, or set that PC up in ${settings}. The labels wait for it.`,
                tone: 'warn',
            };
        }
        if (age > HELPER_QUIET_S) {
            const quiet = age < 60 ? "hasn't asked FCC for work for half a minute" : `last asked FCC for work ${_agoWords(age)}`;
            return { words: `Its helper${on} ${quiet}, so it may not be running${p.pc ? `: ${start}` : ''}. The labels wait for it.`, tone: 'warn' };
        }
        return { words: `Its helper is running: it asked FCC for work ${_agoWords(age)}.`, tone: 'ok' };
    }

    // --- Styles ------------------------------------------------------------------------

    const CSS = `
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
/* The print jobs, in the print queue window (#queue-label-jobs). */
#queue-label-jobs[hidden] { display:none; }
#queue-label-jobs .fcc-lj-row { display:flex; gap:8px; align-items:flex-start; justify-content:space-between;
    flex-wrap:wrap; padding:6px 8px; margin:0 0 6px; border:1px solid #555; border-radius:6px; background:#1b1e21; }
#queue-label-jobs .fcc-lj-main { flex:1 1 14rem; min-width:0; font-size:var(--fcc-fs-row); color:#fff;
    overflow-wrap:anywhere; }
#queue-label-jobs .fcc-lj-state { font-weight:700; }
#queue-label-jobs .fcc-lj-row[data-lj-state="waiting"] .fcc-lj-state,
#queue-label-jobs .fcc-lj-row[data-lj-state="taken"] .fcc-lj-state { color:#6edff6; }
/* The job being printed: a yellow frame, as the window's own (Derek's B5 (ii), 2026-12-20), where it
   prints in blue (Derek, 2026-12-23: "I do like the blue on a though. for where it's printing at"). */
#queue-label-jobs .fcc-lj-row[data-lj-state="taken"] { border-color:#ffc107; align-items:center; }
#queue-label-jobs .fcc-lj-row[data-lj-state="unsure"],
#queue-label-jobs .fcc-lj-row[data-lj-held="1"] { border-color:#ffb74d; }
#queue-label-jobs .fcc-lj-row[data-lj-state="unsure"] .fcc-lj-state,
#queue-label-jobs .fcc-lj-row[data-lj-held="1"] .fcc-lj-state { color:#ffda6a; }
#queue-label-jobs .fcc-lj-row[data-lj-state="failed"] { border-color:#ea868f; }
#queue-label-jobs .fcc-lj-row[data-lj-state="failed"] .fcc-lj-state { color:#ea868f; }
#queue-label-jobs .fcc-lj-row[data-lj-state="printed"] .fcc-lj-state { color:#75b798; }
#queue-label-jobs .fcc-lj-row[data-lj-state="cancelled"] .fcc-lj-state { color:#ced4da; }
#queue-label-jobs .fcc-lj-words { color:#ddd; font-size:var(--fcc-fs-small); margin-top:2px; }
#queue-label-jobs .fcc-lj-acts { display:flex; gap:6px; flex-wrap:wrap; flex:0 1 auto; min-width:0; }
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
#config-label-printers .fcc-lps-state[data-tone="stale"] { color:#ddd; border-bottom:1px dashed #adb5bd; }
#config-label-printers .fcc-lps-stale { color:#ffda6a; font-size:var(--fcc-fs-small); margin:0 0 8px; }
#config-label-printers .fcc-lps-stale[hidden] { display:none; }
#config-label-printers .fcc-lps-hidden { color:#ffda6a; margin:0 0 8px; overflow-wrap:anywhere; }
#config-label-printers .fcc-lps-printer[data-lps-kind="new"],
#config-label-printers .fcc-lps-printer[data-lps-kind="again"] { border-color:#ffda6a; }
#config-label-printers .fcc-lps-small { color:#ddd; font-size:var(--fcc-fs-small); margin:0 0 8px; overflow-wrap:anywhere; }
#config-label-printers code[data-lps-line] { flex:1 1 12rem; min-width:0; width:auto; height:auto; background-color:#2b2b2b; color:#fff;
    border-color:#666; font-family:monospace; white-space:normal; overflow-wrap:anywhere; user-select:all; }
/* Several things in one place, so what is around it never moves (Group 71.8): a Copy button's own
   words and "✓ Copied", and what a Copy says, over the room kept for it and in place of the note
   that stands there before a press. */
#config-label-printers .fcc-lps-one { display:grid; }
#config-label-printers .fcc-lps-one > * { grid-area:1 / 1; }
#config-label-printers .fcc-lps-room,
#config-label-printers [data-lps-says]:not(:empty) + [data-lps-note],
#config-label-printers [data-lps-act]:not([data-lps-copied]) .fcc-lps-one > :last-child,
#config-label-printers [data-lps-copied] .fcc-lps-one > :first-child { visibility:hidden; }
#config-label-printers [data-lps-says] { color:#bdefff; }
#config-label-printers [data-lps-says][data-tone="warn"] { color:#ffda6a; font-weight:bold; }
#config-label-printers .fcc-lps-steps { list-style:none; margin:0 0 6px; padding:0; }
#config-label-printers .fcc-lps-step { display:flex; gap:10px; align-items:flex-start; color:#fff; font-size:var(--fcc-fs-row); margin:0 0 8px; }
#config-label-printers .fcc-lps-step > b { flex:0 0 1.6rem; height:1.6rem; border-radius:50%; background:#ffda6a; color:#201800;
    display:flex; align-items:center; justify-content:center; }
#config-label-printers .fcc-lps-step > div { flex:1 1 auto; min-width:0; padding-top:.12rem; }
#config-label-printers .fcc-lps-step .fcc-lps-row, #config-label-printers .fcc-lps-step .fcc-lps-small { margin:6px 0 0; }
#config-label-printers .fcc-lps-acts { margin-top:4px; }
#config-label-printers .fcc-lps-hand { border-top:1px solid #444; margin-top:8px; padding-top:8px; }
#config-label-printers .fcc-lps-none { color:#ddd; font-size:var(--fcc-fs-row); margin:0 0 10px; }
#config-label-printers .fcc-lps-add { display:flex; flex-wrap:wrap; gap:6px 8px; align-items:center; }
#config-label-printers .fcc-lps-add input { flex:1 1 12rem; min-width:0; width:auto; background-color:#2b2b2b; color:#fff;
    border-color:#666; }
#config-label-printers .fcc-lps-add input::placeholder { color:#aaa; }
#config-label-printers .fcc-lps-notice { margin:8px 0 0; padding:6px 10px; border-radius:6px; background:#10303a;
    color:#bdefff; border:1px solid #0dcaf0; font-size:var(--fcc-fs-row); overflow-wrap:anywhere; }
#config-label-printers .fcc-lps-notice[data-tone="warn"] { background:#4a3200; color:#ffd27a; border-color:#ffb74d; font-weight:bold; }
#config-label-printers .fcc-lps-notice[hidden] { display:none; }
/* Group 70d.1 (Derek's B5 (ii), 2026-12-20): a job printed copy by copy shows the label a Stop
   starts at, in a dashed red frame, beside its Stop… button. */
#queue-label-jobs .fcc-lj-acts { align-items:center; }
#queue-label-jobs .fcc-lj-stopat { margin:0; display:flex; flex-direction:column; align-items:center; gap:2px; }
#queue-label-jobs .fcc-lj-stopat figcaption { color:#ff8a8a; font-weight:700; font-size:var(--fcc-fs-small); }
#queue-label-jobs .fcc-lj-stopat img { display:block; height:2.75rem; width:auto; max-width:12rem; background:#fff;
    border:2px dashed #ff6b6b; border-radius:6px; padding:3px; }
#queue-label-jobs .fcc-lj-stopat-name { border:2px dashed #ff6b6b; border-radius:6px; padding:2px 8px; color:#fff;
    font-size:var(--fcc-fs-small); font-weight:700; }
/* On a phone the label a stop starts at keeps the left edge, its Stop… the right. */
@media (max-width: 767.98px) {
    #queue-label-jobs .fcc-lj-stopat ~ .btn { margin-left:auto; }
    #queue-label-jobs .fcc-lj-acts:has(.fcc-lj-stopat) { flex:1 1 100%; }
}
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
                // Each read, a change or not: the print queue window paints its printer's state.
                try { document.dispatchEvent(new CustomEvent('fcc:label-jobs-read')); } catch (_) { /* noop */ }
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
            if (!_queueShown()) { _stopPoll(); return; }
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
        const on = thePrinter(j.printer_name);
        switch (j.state) {
        case 'waiting': return `🖨️ Waiting for ${on}`;
        case 'taken':
            if (j.cancel_asked) {
                if (_way(j) === 'commands') return '🚫 Stopping after the labels the printer has';
                if (_way(j) === 'driver') return '🚫 Cancelling in Windows';
                return `🚫 Cancelling on ${on}`;
            }
            return j.held ? `⏸️ Held by Windows for ${on}` : `🖨️ Printing on ${on}`;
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
                return b('cancel', 'Stop…', 'btn-outline-warning',
                    "Stop this job once the printer has printed the labels it already has. FCC asks first what to do with the labels it doesn't print.", 'follows');
            }
            if (_way(j) === 'driver') {
                return b('cancel', 'Cancel…', 'btn-outline-light',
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
                    + b('again', 'Send the job again', 'btn-outline-info', 'Send the labels still in the print queue to the printer again.')
                    + b('cancel', "It didn't print", 'btn-outline-light',
                        "The labels FCC couldn't confirm didn't come out: the job is closed and they stay in the print queue." + gone);
            }
            return b('printed', 'It printed', 'btn-success', 'The labels came out: they leave the print queue.')
                + b('again', 'Send the job again', 'btn-outline-info', 'Send the labels still in the print queue to the printer again.')
                + b('cancel', "It didn't print", 'btn-outline-light', 'Nothing came out: the job is closed and its labels stay in the print queue.');
        case 'failed':
            return b('again', 'Send the job again', 'btn-outline-info', 'Send the labels still in the print queue to the printer again.');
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

    // Group 70d.1 (Derek's B5 (ii), 2026-12-20: "I'd like it for stop to actually show the
    // label it will stop"): a job printed copy by copy, being printed, shows the label a Stop
    // starts at, in a dashed red frame ("A stop starts here") beside its Stop…, and its words
    // name the labels that finish anyway. Worked out from the fields the Stop question reads
    // (done_copies in plan order, each label's stays less what its printer has), so the line
    // and the question always agree. Its picture is the print queue window's drawing.
    function _stopAt(j) {
        if (!_follows(j) || j.state !== 'taken' || j.cancel_asked || j.can_cancel !== true) return null;
        const dc = _doneCopies(j);
        if (!dc) return null;
        let first = null;
        let after = 0;
        dc.forEach((d) => {
            const n = _num(d.stays) - _num(d.finishing);
            if (n <= 0) return;
            if (first) { after += n; return; }
            first = { key: d.key, copy: _num(d.printed) + _num(d.finishing) + 1, copies: _num(d.copies) };
            after += n - 1;
        });
        return first ? { first, after, has: _finishing(j) } : null;
    }

    function _stopLine(j) {
        const s = _stopAt(j);
        if (!s) return null;
        const name = nameOfKey(s.first.key);
        const which = s.first.copies > 1 ? `${name} (its ${_ordinal(s.first.copy)} copy)` : name;
        const rest = s.after ? `${which} and the ${s.after} after it don't print` : `${which} doesn't print`;
        const two = s.has.list.length === 2 ? s.has.list.join(' and ') : s.has.names;
        const words = s.has.n
            ? `A stop lets ${two} finish (the printer has ${s.has.n === 1 ? 'it' : 'them'}); ${rest}.`
            : `A stop starts at ${which}: ${s.after ? `it and the ${s.after} after it don't print` : "it doesn't print"}.`;
        const pq = window.fccPrintQueue;
        const pic = pq && typeof pq.pictureOf === 'function' ? pq.pictureOf(s.first.key) : null;
        const img = pic && pic.png
            ? `<img src="data:image/png;base64,${pic.png}" alt="${esc(`The label a stop starts at: ${name}`)}">`
            : `<span class="fcc-lj-stopat-name">${esc(name)}</span>`;
        return {
            words,
            fig: `<figure class="fcc-lj-stopat" data-lj-stopat="${esc(s.first.key)}"><figcaption>A stop starts here</figcaption>${img}</figure>`,
        };
    }

    // The job being printed, in the fewest words (Derek's B5 (ii)): "the 6th of 13", which label
    // of the ones it prints it is on; its labels' names are the line's tooltip. A job whose
    // helper doesn't say which: how many labels, and how many are out.
    function _printingWords(j) {
        const labels = Array.isArray(j.labels) ? j.labels : [];
        const dc = _doneCopies(j);
        const f = _flight(j);
        const copyWords = _copyProgress(j);
        if (!f || !dc || copyWords == null) return `${countWords(countOf(labels))}${copyWords == null ? _progressWords(j) : copyWords}`;
        const n = dc.reduce((s, d) => s + _num(d.copies) - _num(d.left_out), 0);
        const cut = dc.reduce((s, d) => s + _num(d.printed), 0);
        const parts = _num(f.parts);
        const part = _num(f.part);
        const where = parts > 1 ? (part === 0 ? ' (its own label)' : ` (slot label ${part} of ${parts - 1})`) : '';
        const out = copyWords.indexOf('left out') >= 0 ? copyWords.replace(/^ · (?:[^;]*; )?/, '; ') : '';
        return `the ${_ordinal(_num(f.nth) || cut + 1)} of ${n}${where}${out}`;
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
        const stop = _stopLine(j);
        const stopWords = stop ? `<div class="fcc-lj-words fcc-lj-stopwords">${esc(stop.words)}</div>` : '';
        const printing = j.state === 'taken' && !j.cancel_asked && !_held(j);
        const what = printing ? _printingWords(j)
            : `${countWords(countOf(labels))} (${namesOf(labels)})${when}${progress}`;
        const title = printing ? ` title="${esc(`${countWords(countOf(labels))}: ${namesOf(labels)}`)}"` : '';
        return `<div class="fcc-lj-row" data-lj-id="${esc(j.id)}" data-lj-state="${esc(j.state)}"${_held(j) ? ' data-lj-held="1"' : ''}>
            <div class="fcc-lj-main"${title}><span class="fcc-lj-state">${esc(_jobHead(j))}:</span>
                ${esc(what)}${words}${stopWords}</div>
            ${acts || stop ? `<div class="fcc-lj-acts">${stop ? stop.fig : ''}${acts}</div>` : ''}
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
        try { document.dispatchEvent(new CustomEvent('fcc:label-jobs-updated')); } catch (_) { /* noop */ }
    }

    function _paintJobs() {
        _noteJobsChanged();
        _refreshStop();
        const box = document.getElementById('queue-label-jobs');
        if (!box) return;
        const shown = _shownJobs();
        // The keyboard stays on the same button of the same job through a redraw: one that asks and
        // says the same. A Stop… that turned into "It didn't print" under it is another (the review
        // of 70d.1: an Enter meant for Stop… answered for the person): the job list has it then,
        // where an Enter presses nothing.
        const a = document.activeElement;
        const keep = a && box.contains(a) && a.dataset && a.dataset.ljAct
            ? { id: a.closest('[data-lj-id]') && a.closest('[data-lj-id]').dataset.ljId, act: a.dataset.ljAct,
                ask: a.dataset.ljAsk || '', words: a.textContent } : null;
        // Its lines come and go by themselves, and move the window under a press on its way.
        if (window.fccPrintQueue && window.fccPrintQueue.noteSpots) window.fccPrintQueue.noteSpots();
        if (!shown.length && !_readFailed) {
            box.hidden = true;
            box.innerHTML = '';
            _jobsHtml = '';
            if (keep) _parkKeyboard();
            return;
        }
        const rows = shown.slice(0, MOST_JOBS_SHOWN).map(_jobHtml).join('');
        const more = shown.length > MOST_JOBS_SHOWN
            ? `<div class="fcc-lj-more">and ${shown.length - MOST_JOBS_SHOWN} older ${shown.length - MOST_JOBS_SHOWN === 1 ? 'job' : 'jobs'}</div>` : '';
        const stale = _readFailed
            ? `<div class="fcc-lj-stale">FCC didn't answer just now, so this list may be out of date.</div>` : '';
        const html = `${rows}${more}${stale}`;
        if (_jobsHtml === html && box.innerHTML) { box.hidden = false; return; }
        _jobsHtml = html;
        box.innerHTML = html;
        box.hidden = false;
        if (keep && keep.id) {
            const row = Array.from(box.querySelectorAll('[data-lj-id]')).find((r) => r.dataset.ljId === keep.id);
            const btn = row && Array.from(row.querySelectorAll('[data-lj-act]')).find((b) => b.dataset.ljAct === keep.act
                && (b.dataset.ljAsk || '') === keep.ask && b.textContent === keep.words);
            if (btn) { try { btn.focus({ preventScroll: true }); } catch (_) { /* noop */ } } else _parkKeyboard();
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
        again: (job) => `Printing ${countWords(countOf(job.labels))} again on ${thePrinter(job.printer_name)}.`,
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
        _keyboardAfterStop(jid);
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
        return { n, names: _listOf(names), list: names };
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

    const _stopJobLine = (j) => `🖨️ On ${thePrinter(j.printer_name)}: ${_jobWhat(j)}`;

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
        _fitStop(q);
        const answer = (how, body) => (e) => {
            if (_stop !== q) return;
            // A pointer's press closes the question from under it: the second press of
            // that double click reaches nothing behind it. A key's press hands the keyboard
            // on (the job's Cancel, or the job list): the second press of that double Enter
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

    // A stop was answered, or a job's button pressed: the button is gone (a job being stopped
    // has no Cancel, one that printed none at all), so the keyboard would be left on the page. It
    // goes to the job's next button, else the job list, where an Enter presses nothing; never
    // 🖨️ Print, which prints the queue itself since Group 70d.1 (it opened a window, whose Print
    // was a press away); and never when the person has put it somewhere since. The second Enter
    // of a double press does nothing there.
    function _keyboardAfterStop(jid) {
        const a = document.activeElement;
        if (a && a !== document.body && a.isConnected) return;
        const row = _rowOf(jid);
        let btn = row ? Array.from(row.querySelectorAll('button')).find((b) => !b.disabled) || null : null;
        if (!btn) { _parkKeyboard(); return; }
        if (typeof window.fccFocusQuietly === 'function') window.fccFocusQuietly(btn);
    }

    // The question closed by itself with the keyboard in it (its job moved on): the keyboard
    // goes to the job list, where an Enter or a Space presses nothing, so a press meant for
    // the question reaches nothing (never 🖨️ Print, the job's next button, or the
    // page). The list is kept through its redraws: only its rows are drawn again.
    function _parkKeyboard() {
        const box = document.getElementById('queue-label-jobs');
        if (!box || box.hidden) { if (window.fccPrintQueue && window.fccPrintQueue.park) window.fccPrintQueue.park(); return; }
        if (!box.hasAttribute('tabindex')) box.setAttribute('tabindex', '-1');
        try { box.focus({ preventScroll: true }); } catch (_) { /* noop */ }
    }

    // The jobs were read again while the question is up: its words follow its job. A job
    // with nothing left to stop (one that stopped printing, one being stopped already, one
    // printing its last labels: `can_cancel` false) leaves the question up, saying so, its
    // stops turned off and Don't stop now Close (_deadStop). The review of Group 70b.7 closed
    // it (up, it promised copies that won't print, and its Stop was refused); the check of
    // that review: closed under the pointer, it handed a click meant for it to the print
    // queue window beneath, where a ❌ took a label off.
    // Taller than the screen (a small phone at Extra Large, long place ids), the question scrolls:
    // its last answers were drawn off it, the ones left to press both stops (the review of 70d.1).
    const _fitStop = (q) => {
        if (q.handle && q.handle.panel && typeof window.fccFitQuestion === 'function') window.fccFitQuestion(q.handle.panel);
    };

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
        const l = _stopJobLine(job);
        const now = [words && words.textContent, line && line.textContent];
        if (words && now[0] !== w) words.textContent = w;
        if (line && now[1] !== l) line.textContent = l;
        if (now[0] !== w || now[1] !== l) _fitStop(q);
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
        if (j.state === 'waiting') return { text: `⏳ waiting for ${thePrinter(j.printer_name)}`, tone: 'wait' };
        if (j.state === 'unsure') return { text: '❓ may have printed: answer above', tone: 'ask' };
        if (j.cancel_asked) {
            const w = _way(j);
            return { text: w === 'commands' ? '🚫 stopping' : (w === 'driver' ? '🚫 cancelling in Windows' : '🚫 cancelling'), tone: 'wait' };
        }
        if (_held(j)) return { text: '⏸️ held by Windows: answer above', tone: 'ask' };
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
    // What becomes of a queued label's print job once the label leaves the print queue (❌'s and
    // 🗑️ Clear's questions), as {kind, n: its labels, copies counted} (the review of 70d.1: each
    // question knew part of it, and Clear said "none of their labels print" over a job Windows had
    // whole):
    //   none        no job holds it, or the job only waits for its printer: nothing of it prints
    //   windows     Windows has the whole job: its labels print unless that job is cancelled
    //   cancelling  a person cancelled that job already, and Windows may print it all the same
    //   whole       its helper can't leave a label out of a job (an older one): its labels print
    //   has         printed copy by copy: the n its printer has already print, and no more
    //   starting    its helper has just taken the job, and its first labels may print
    //   unsure      FCC can't tell whether it printed: it waits for the person's answer
    function fateOf(key) {
        const j = _openJobFor(key);
        const d = j && j.state !== 'waiting' ? window.labelJobFor(key) : null;
        if (!d) return { kind: 'none', n: 0 };
        const n = Math.max(1, _num(d.copies) - _num(d.printed) - _num(d.left_out) - _num(d.taken_off));
        if (j.state === 'unsure') return { kind: 'unsure', n };
        if (_way(j) === 'commands' && _follows(j)) {
            const has = Math.max(_num(d.finishing), d.flight ? 1 : 0);
            return has ? { kind: 'has', n: has } : { kind: 'none', n: 0 };
        }
        if (_way(j) === 'commands') return _num(j.helper) >= 2 ? { kind: 'starting', n: 1 } : { kind: 'whole', n };
        if (_way(j) === 'driver') return { kind: j.cancel_asked ? 'cancelling' : 'windows', n };
        return { kind: 'whole', n };
    }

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

    // --- Group 70d.1: what the print queue window reads of this file ---------------------
    //
    // The print queue window (inv_print_queue.js) prints the queue itself: its list, the
    // preview of a row's labels, the printer and the look, and Print. This file keeps the
    // print jobs (their poll, the list at the window's top, the Stop question), the printers,
    // print at once and Settings' label printers, and hands the window what it needs here.
    window.fccLabelJobs = {
        poll: () => _pollJobs(),
        start: () => _startPoll(),
        printers: () => (Array.isArray(_printers) ? _printers : null),
        jobs: () => (Array.isArray(_jobs) ? _jobs : []),
        readFailed: () => _readFailed,
        // FCC's own clock at the last good read (seconds), or null: a job's done_at is on it.
        serverNow: () => (typeof _serverNow === 'number' ? _serverNow : null),
        fateOf: (key) => fateOf(key),
        startPrinter: (printers) => _startPrinter(Array.isArray(printers) ? printers : []),
        thePrinter: (name) => thePrinter(name),
        remember: (id) => _remember(id),
        helperState: (p) => helperState(p),
        openJobFor: (key) => _openJobFor(key),
        // The jobs a Print made show in the list at once, before the next read (an older
        // read on its way never paints over them).
        adopt: (made) => {
            if (!Array.isArray(made) || !made.length) return;
            _painted = ++_seq;
            const ids = new Set(made.map((j) => j && j.id));
            _jobs = made.concat((Array.isArray(_jobs) ? _jobs : []).filter((j) => j && !ids.has(j.id)));
            _paintJobs();
            _pollJobs();
        },
        // The window drew its labels: a stop's picture can be drawn now.
        repaint: () => { _jobsHtml = ''; _paintJobs(); },
        keys: { keyOf, partOf, memberWord, nameOfKey, tickKey, slotOf, copiesOfLabel, copiesOfKey, countWords },
        ensureStyle: () => _ensureStyle(),
    };

    // processScan, below its stale-QR guards. The question Cancel asks on a job being printed
    // takes no scan: it closes as Don't stop, and the scan goes on, its answer on top. The
    // print queue window itself stays up under a scan, as it always did (Group 70d.1: the
    // print window that closed for one is part of it now).
    window.closeLabelPrintForScan = () => { if (_stop) _closeStop('scan'); };

    // The print queue window: its job list is read while it is up.
    if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
        // The Stop question closed another way (its host, the print queue window, closed
        // under it: mountOverlay's cascade): it is forgotten here too.
        document.addEventListener('fcc:overlay-closed', (e) => {
            const d = e && e.detail;
            // The stop question closed with its host (the print queue window): unanswered.
            if (d && d.id === STOP_ID && _stop && _stop.handle.element === d.element) {
                const q = _stop;
                _stop = null;
                if (q.onKey) document.removeEventListener('keydown', q.onKey, true);
                return;
            }
        });
        document.addEventListener('show.bs.modal', (e) => {
            if (e && e.target && e.target.id === 'queueModal') _startPoll();
        });
        document.addEventListener('hidden.bs.modal', (e) => {
            if (e && e.target && e.target.id === 'queueModal') _stopPoll();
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
        // Cancel after Don't stop, or the job list after a stop; the review of Group 70b.7: it
        // asked again on Stop, or opened the old print window). A scan's keys, and keys typed in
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
    // only one: _startPrinter), in the Label layout setting's layout. So a label that doesn't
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

    // Group 70d.2: print labels the queue holds now, in their order, on this browser's
    // printer, and follow them to a toast. `what` names what was asked ("SHELF-1's 12 labels"),
    // `whose` whose they are ("SHELF-1's"): what prints is counted from the print jobs FCC made
    // of them, since one of them may be in a job already, or queued for more copies. Answers
    // true when a job was made; a label that doesn't print stays in the queue.
    window.labelPrintKeys = async function (keys, what, whose) {
        const list = (Array.isArray(keys) ? keys : []).map(String).filter(Boolean);
        if (!list.length) return false;
        await _pollJobs();
        const printers = Array.isArray(_printers) && !_readFailed ? _printers : null;
        const printer = printers ? _startPrinter(printers) : '';
        if (!printer) {
            toast(`${_cap(what)} ${list.length > 1 ? 'are' : 'is'} in the print queue, but `
                + (!printers ? "FCC didn't answer, so nothing was printed." : 'this browser has no label printer: '
                    + "pick one at the top of 🛒 Queue and print from there."), 'warning', 7000);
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
            const n = data.jobs.reduce((s, j) => s + countOf(j && j.labels), 0);
            const prints = whose ? `${whose} ${countWords(n)}` : what;
            // A label it left out (in a print job already, off the queue meanwhile, a place whose
            // labels are all at ×0) is said in FCC's words, which count what it sent.
            const out = data.sets_left_out && typeof data.sets_left_out === 'object' ? data.sets_left_out : {};
            const left = [data.not_queued, data.in_job, out.empty, out.gone].some((x) => Array.isArray(x) && x.length);
            // As a card's print at once: a helper that isn't running, or a printer that isn't
            // ready, is said now (the review of 70d.1: "Printing…", and nothing did).
            const s = helperState((Array.isArray(_printers) ? _printers : []).find((p) => p.id === printer));
            const waits = s.tone === 'warn';
            if (left && typeof data.msg === 'string' && data.msg) toast(`${sentence(data.msg)}${waits ? ` ${s.words}` : ''}`, 'warning', 7000);
            else if (waits) toast(`${_cap(prints)} ${n === 1 ? 'waits' : 'wait'} for ${thePrinter(pname)}. ${s.words}`, 'warning', 7000);
            else toast(`Printing ${prints} on ${thePrinter(pname)}.`, 'info', 4000);
            _followPress(data.jobs, prints, pname, n);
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
                    : "this browser has no label printer yet. Pick one at the top of 🛒 Queue and print from there once");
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
            if (s.tone === 'warn') toast(`${_cap(what)} ${copies > 1 ? 'wait' : 'waits'} for ${thePrinter(pname)}. ${s.words}`, 'warning', 7000);
            else toast(`Printing ${what} on ${thePrinter(pname)}.`, 'info', 4000);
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
                    return [`${_cap(f.what)} didn't print on ${thePrinter(f.pname)}: FCC left ${f.copies > 1 ? 'them' : 'it'} out `
                        + '(its count was lowered, or it was taken off the print queue, while it waited).', 'info', 4000];
                }
                return [`${_cap(_copiesWord(d.printed))} of ${f.name}'s label printed on ${thePrinter(f.pname)}; `
                    + `${d.left_out === 1 ? 'the other one was' : `the other ${d.left_out} were`} left out.`, 'success', 4000];
            }
            return [`${_cap(f.what)} printed on ${thePrinter(f.pname)}.`, 'success', 4000];
        },
        failed: (f, j) => {
            const d = _doneSum(j);
            if (d && d.printed > 0) {
                return [`${_cap(f.what)} stopped part-way on ${thePrinter(f.pname)}${j.words ? `: ${sentence(j.words)}` : '.'}`, 'error', 7000];
            }
            return [`${_cap(f.what)} didn't print on ${thePrinter(f.pname)}${j.words ? `: ${sentence(j.words)}` : '.'}`
                + (f.copies > 1 ? " They're still in the print queue." : " It's still in the print queue."), 'error', 7000];
        },
        unsure: (f, j) => {
            const d = _doneSum(j);
            if (d && d.printed > 0) {
                return [`FCC can't tell whether all of ${f.what} printed on ${thePrinter(f.pname)}${j.words ? `: ${sentence(j.words)}` : '.'}`
                    + " Answer it in 🛒 Queue's job list.", 'warning', 7000];
            }
            return [`FCC can't tell whether ${f.what} printed on ${thePrinter(f.pname)}${j.words ? `: ${sentence(j.words)}` : '.'}`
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

    // One label's job, or its copies' (a press that printed several labels: _followPress).
    function _follow(job, name, pname, copies) {
        if (!job || !job.id) return;
        const n = copies > 1 ? copies : 1;
        _followed.set(job.id, { name, pname, copies: n, what: _labelWhat(name, n), since: clock() });
        if (!_followTimer) _followTimer = setInterval(_followTick, _followEvery());
    }

    // A press that printed several labels is followed to the end of all of them (the review of
    // 70d.1: only its first print job was, so "printed" was said with labels still waiting, and
    // a later job's failure never was). Its jobs: the ones made of it, and one FCC split off as
    // its printer took it (label_jobs._one_size_for_the_driver: the same printer, made at the
    // same moment, holding some of the same labels). Its end is said once, when none of them
    // waits or prints any more; the time the page follows it starts again at each sign of progress.
    function _followPress(made, what, pname, n) {
        const jobs = made.filter((j) => j && j.id);
        if (!jobs.length) return;
        const keys = new Set();
        jobs.forEach((j) => (j.labels || []).forEach((l) => keys.add(keyOf(l))));
        _followed.set(`press:${jobs[0].id}`, { press: true, what, pname, copies: n, printer: jobs[0].printer,
            madeAt: jobs[0].made_at, ids: new Set(jobs.map((j) => j.id)), keys, sign: '', since: clock() });
        if (!_followTimer) _followTimer = setInterval(_followTick, _followEvery());
    }

    const _jobsOfPress = (f, jobs) => {
        const mine = jobs.filter((j) => j && (f.ids.has(j.id) || (j.printer === f.printer && j.made_at === f.madeAt
            && (j.labels || []).some((l) => f.keys.has(keyOf(l))))));
        mine.forEach((j) => f.ids.add(j.id));
        return mine;
    };
    // How many labels of a job printed, copies counted, as FCC says it: one printing through
    // Windows says how far it has got (`progress`) while it prints, and is counted whole at its end.
    const _printedOf = (j) => {
        const d = _doneSum(j);
        if (d && d.printed) return d.printed;
        if (j.state === 'printed') return d ? 0 : countOf(j.labels);
        return j.state === 'taken' && j.progress ? _num(j.progress.printed) : 0;
    };
    // The words of a press's end: [words, type, ms]. FCC's own words say where the labels that
    // didn't print are (a Stop can take them off the print queue).
    function _pressEnd(f, mine) {
        const printed = mine.reduce((s, j) => s + _printedOf(j), 0);
        const on = `on ${thePrinter(f.pname)}`;
        const some = `${printed} of ${f.what} printed ${on}`;
        const bad = (state) => mine.find((j) => j.state === state);
        const unsure = bad('unsure');
        if (unsure) {
            return [`FCC can't tell whether ${printed ? 'all of ' : ''}${f.what} printed ${on}${unsure.words ? `: ${sentence(unsure.words)}` : '.'} `
                + "Answer it in 🛒 Queue's job list.", 'warning', 7000];
        }
        const failed = bad('failed');
        if (failed) {
            const why = failed.words ? `: ${sentence(failed.words)}` : '.';
            // One job that stopped part-way counts its own labels in FCC's words.
            const head = !printed ? `${_cap(f.what)} didn't print ${on}` : (mine.length === 1 ? `${_cap(f.what)} stopped part-way ${on}` : `${some}, and the rest didn't`);
            const where = /print queue/.test(why) ? '' : ` ${printed ? "The ones that didn't are" : (f.copies === 1 ? "It's" : "They're")} still in the print queue.`;
            return [`${head}${why}${where}`, 'error', 7000];
        }
        const off = bad('cancelled');
        if (off) {
            const words = String(off.words || 'Cancelled.');
            const was = /^cancelled/i.test(words) ? `was ${words.charAt(0).toLowerCase()}${words.slice(1)}` : `was stopped. ${words}`;
            return [mine.length === 1 || !printed ? `The print of ${f.what} ${on} ${sentence(was)}` : `${some}; the rest ${sentence(was)}`, 'info', 7000];
        }
        const left = mine.reduce((s, j) => { const d = _doneSum(j); return s + (d ? d.left_out : 0); }, 0);
        if (left > 0) {
            return [`${printed ? some : `${_cap(f.what)} didn't print ${on}`}: FCC left ${printed ? 'the rest' : (f.copies === 1 ? 'it' : 'them')} out `
                + '(their count was lowered, or they were taken off the print queue, while they waited).', 'info', 4000];
        }
        return [`${_cap(f.what)} printed ${on}.`, 'success', 4000];
    }

    function _tickPress(id, f, jobs) {
        const mine = _jobsOfPress(f, jobs);
        const open = mine.filter((j) => j.state === 'waiting' || j.state === 'taken');
        if (mine.length && !open.length && [...f.ids].every((jid) => mine.some((j) => j.id === jid))) {
            _followed.delete(id);
            toast(..._pressEnd(f, mine));
            return;
        }
        const held = open.find((j) => _held(j));
        if (held && !f.heldSaid) {
            f.heldSaid = true;                   // said once: the job list follows it, with its Cancel
            const them = f.copies > 1;
            toast(`Windows is holding ${f.what} for ${thePrinter(f.pname)}: ${sentence(held.held)} `
                + `${them ? 'They print' : 'It prints'} once the printer is ready, or cancel ${them ? 'them' : 'it'} `
                + "in 🛒 Queue's job list.", 'warning', 7000);
        }
        const sign = JSON.stringify(mine.map((j) => [j.id, j.state, _printedOf(j), j.in_flight && j.in_flight.index]));
        if (sign !== f.sign) { f.sign = sign; f.since = clock(); }
        if (clock() - f.since <= _followFor()) return;
        _followed.delete(id);
        if (f.heldSaid) return;
        const printed = mine.reduce((s, j) => s + _printedOf(j), 0);
        toast(_readFailed
            ? `FCC didn't answer just now, so the page can't tell whether ${f.what} printed: 🛒 Queue's job list shows what FCC has.`
            : (printed ? `${printed} of ${f.what} printed so far: 🛒 Queue's job list follows the rest.`
                : `${_cap(f.what)} ${f.copies > 1 ? "haven't" : "hasn't"} printed yet: 🛒 Queue's job list follows ${f.copies > 1 ? 'them' : 'it'}.`), 'info', 4000);
    }

    async function _followTick() {
        if (_followBusy) return;
        if (!_followed.size) { clearInterval(_followTimer); _followTimer = null; return; }
        _followBusy = true;
        try { await _pollJobs(); } finally { _followBusy = false; }
        const jobs = Array.isArray(_jobs) ? _jobs : [];
        _followed.forEach((f, jid) => {
            if (f.press) { _tickPress(jid, f, jobs); return; }
            const j = jobs.find((x) => x && x.id === jid);
            const end = j && _ENDS[j.state];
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
                toast(`Windows is holding ${f.what} for ${thePrinter(f.pname)}: ${sentence(j.held)} `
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

    // How each printer's card is folded, kept through a redraw: `way`, the set-up steps it shows
    // ('line' to paste, 'file' to double-click, '' none), and `hand`, its by-hand part.
    const _lpsView = new Map();
    const _viewOf = (pid) => _lpsView.get(pid) || {};
    const _setView = (pid, change) => _lpsView.set(pid, { ..._viewOf(pid), ...change });
    let _helperFiles = '';                  // which of the helper's files FCC hands out now
    let _printersRead = [];                 // the printers as this section last read them
    let _fccAddress;                        // the address FCC tells a set-up (undefined from an older FCC, null when it can't tell)
    let _drawn = '';                        // what the drawn rows are made of (_shapeOf): another reading of that is drawn afresh
    let _stale = false;                     // FCC didn't answer the last read
    const _printerRead = (pid) => _printersRead.find((p) => p.id === pid) || null;

    // The line that sets a PC up for this printer, from the FCC this page came from, so it is
    // right wherever FCC is installed and however this browser reaches it.
    const _origin = () => window.fccPageAddress || window.location.origin;      // fccPageAddress: a test page's own
    const _lineOf = (p) => `irm ${_origin()}${p.set_up || ''} | iex`;
    // Behind a proxy that hides it, FCC would tell the set-up another address than this page's.
    const _hidden = () => _fccAddress !== undefined && _fccAddress !== _origin();
    const SET_UP = 'Set up its PC…';

    // How a printer's PC stands: {kind, words, tone, more, steps}. `steps`: its PC is to be set up, so
    // how is shown unasked (kind 'new': no PC ever was; 'again': one was to be, or was).
    function _pcState(p) {
        const s = helperState(p);
        if (p.waits === 'added' || p.waits === 'removed') {
            return { kind: 'new', tone: 'warn', words: '⏳ Not set up yet. On the Windows PC this printer is plugged into:', more: '', steps: true };
        }
        if (_settingUp(p)) return { kind: 'setting', tone: '', words: `⏳ ${p.pc} is being set up…`, more: '', steps: false };
        if (p.waits) {
            const words = p.waits === 'set_up' ? `⚠️ The set-up on ${p.pc} hasn't finished. If its window is closed, set that PC up again:`
                : `⚠️ It has a new token, and ${_whose(p)} still has the old one, so it prints nothing. Set ${p.pc ? 'that' : 'its'} PC up again:`;
            return { kind: 'again', tone: 'warn', words, more: '', steps: true };
        }
        if (s.tone !== 'ok') return { kind: 'warn', tone: 'warn', words: `⚠️ ${s.words}`, more: '', steps: false };
        let more = '';
        if (!p.pc) more = `It is an older helper, which runs in a window of its own. Press ${SET_UP} for the one with an icon by the clock.`;
        else if (p.files && _helperFiles && p.files !== _helperFiles) more = `FCC has a newer helper: on ${p.pc}, right-click its label icon by the clock and choose Update it.`;
        return { kind: 'ok', tone: 'ok', words: `✓ Its helper is running${p.pc ? ` on ${p.pc}` : ''}, and the label printer is on.`, more, steps: false };
    }
    // What a row is drawn from. The state's own words aren't in it: they are changed in place.
    const _shapeOf = (ps) => JSON.stringify([_helperFiles, _fccAddress, ps.map((p) => {
        const s = _pcState(p);
        return [p.id, p.name, p.token, p.set_up, p.pc, p.by_hand, s.steps, s.more];
    })]);

    // What a Copy button says, on the spot (Group 71.8). Derek, 2026-12-25, setting his own PC up:
    // he pressed Copy and nothing near it said whether it had copied; that stood under the Add one
    // row, out of his sight. Now the button itself says so for some seconds, and the words sit right
    // under what was copied. They stay, so they hold whatever a person clicks next: "with the line
    // selected", as it is then, and as a click on the line makes it again.
    //
    // Before a press the line has a note (Derek, 2026-12-26: "A note in there that if clicking the
    // copy button doesn't work, just manually copying and pasting should work"). His ad blocker
    // had stopped the button: uBlock Origin takes a page's own copy of a line that downloads and
    // runs something for an attack on any site but localhost, and shows a warning over the page. A
    // person's own Ctrl+C it lets through. The line stays as it is: made to read otherwise, it
    // would slip past a check that keeps people safe elsewhere.
    const COPIED = '✓ Copied';
    const COPIED_MS = 4000;
    const COPY_SAYS = {
        copy_line: {
            done: 'Copied. Paste it in PowerShell, as step 2 says. If nothing pastes, press Ctrl+C here, with the line selected.',
            refused: "It wasn't copied: the browser or an ad blocker stopped it. Press Ctrl+C here, with the line selected.",
            note: "If the button doesn't copy it, click the line and press Ctrl+C. Some ad blockers stop the button and show a warning.",
        },
        copy: {
            done: 'Copied. Paste it into the helper\'s settings file, on its "token" line. If nothing pastes, show it and copy it from its box.',
            refused: "This browser wouldn't copy it. Press Ctrl+C here, with the token shown and selected.",
        },
    };
    const _copyButton = (act, words, look) => `<button type="button" class="btn btn-sm ${look}" data-lps-act="${act}"><span
        class="fcc-lps-one"><span>${words}</span><span>${COPIED}</span></span></button>`;
    const _copyPlace = (act) => `<div class="fcc-lps-small fcc-lps-one"><span class="fcc-lps-room" aria-hidden="true">${esc(COPY_SAYS[act].done)}</span><span
        role="status" data-lps-says="${act}"></span>${COPY_SAYS[act].note ? `<span data-lps-note>${esc(COPY_SAYS[act].note)}</span>` : ''}</div>`;

    function _stepsHtml(p, way) {
        if (_hidden()) {
            return `<div class="fcc-lps-small fcc-lps-hidden">This page is ${esc(_origin())}, but ${_fccAddress ? `the proxy in front of FCC tells it
                ${esc(_fccAddress)}, so the set-up would look for FCC there` : 'FCC can\'t tell its own address from what the proxy in front of it sends'}.
                Have the proxy pass on the Host and X-Forwarded-Proto headers as they came, or use Manual set-up… below.</div>`;
        }
        const id = esc(p.id);
        const step = (n, html) => `<li class="fcc-lps-step"><b aria-hidden="true">${n}</b><div>${html}</div></li>`;
        const first = way === 'file'
            ? `Open this page there and press
                <button type="button" class="btn btn-sm btn-info fw-bold" data-lps-act="file">⬇️ Download the set-up</button>
                <div class="fcc-lps-small">If the browser asks about the file, choose Keep.</div>`
            : `<span id="lps-line-${id}">Open this page there and copy this line:</span>
                <div class="fcc-lps-row">
                    <code class="form-control form-control-sm" tabindex="0" aria-labelledby="lps-line-${id}" data-lps-line>${esc(_lineOf(p))}</code>
                    ${_copyButton('copy_line', '📋 Copy', 'btn-info fw-bold')}
                </div>
                ${_copyPlace('copy_line')}`;
        const second = way === 'file'
            ? 'Open the file. When Windows says it protected your PC, press <strong>More info</strong>, then <strong>Run anyway</strong>.'
            : 'Open the Start menu, type <strong>PowerShell</strong> and press Enter. Right-click in its window to paste the line, then press Enter.';
        // Derek, 2026-12-24, of pasting a line: "a lot of malware happens this way".
        const why = way === 'file'
            ? 'Windows warns because it doesn\'t know the file.'
            : 'A lot of malware arrives as a line to paste, so read this one first if you like.';
        // Derek, 2026-12-25: "I'm not certain how installation works". Nothing is downloaded first.
        const rest = `The ${way === 'file' ? 'file' : 'line'} does the rest: it downloads the label helper from this FCC, installs it and
                connects it to this printer. The label icon shows by the clock, and this turns green.`;
        return `<ol class="fcc-lps-steps">${step(1, first)}${step(2, second)}${step(3, rest)}</ol>
            <div class="fcc-lps-small">${why} Everything comes from this FCC (${esc(window.location.host)}), and it is set up for you
                alone. It needs no administrator and installs no driver.</div>`;
    }

    function _handHtml(p) {
        const id = esc(p.id);
        return `<div class="fcc-lps-hand" data-lps-hand>
            <div class="fcc-lps-small">For what the set-up doesn't do, such as two label printers on one PC: you put the helper's files
                there yourself. Copy the folder label_helper, in FCC's inventory-hub folder, to that PC. In it, copy
                fcc-label-helper.example.json as fcc-label-helper.json and put FCC's address (${esc(_origin())}) and this token in
                it, then double-click FCC label helper.cmd: the same label icon shows by the clock. The README in that folder says more.</div>
            <div class="fcc-lps-row">
                <label class="fcc-lps-label" for="lps-token-${id}">Token</label>
                <input type="text" readonly class="form-control form-control-sm" id="lps-token-${id}" value="${MASK}"
                    data-lps-token-box aria-label="${esc(`${p.name}'s token, hidden until you press Show`)}" autocomplete="off" spellcheck="false">
                <button type="button" class="btn btn-sm btn-outline-light" data-lps-act="show">Show</button>
                ${_copyButton('copy', 'Copy', 'btn-outline-info')}
                <button type="button" class="btn btn-sm btn-outline-warning" data-lps-act="new_token">New token…</button>
            </div>
            ${_copyPlace('copy')}
        </div>`;
    }

    function _printerHtml(p) {
        const s = _pcState(p);
        const id = esc(p.id);
        const view = _viewOf(p.id);
        const way = view.way || (s.steps ? 'line' : '');
        const button = (act, words, tone, more) => `<button type="button" class="btn btn-sm btn-outline-${tone}" data-lps-act="${act}"${more || ''}>${words}</button>`;
        const moving = way && !s.steps
            ? `<div class="fcc-lps-small">On the Windows PC it is plugged into now:${p.pc ? ` (the helper on ${esc(p.pc)} stops printing for it once another PC is set up)` : ''}</div>` : '';
        const ways = !way || _hidden() ? '' : way === 'file' ? button('way_line', '📋 Paste a line into PowerShell instead', 'light')
            : button('way_file', '⬇️ Download it as a file instead', 'light');
        return `<div class="fcc-lps-printer" data-lps-id="${id}" data-lps-token="${esc(p.token || '')}" data-lps-kind="${s.kind}">
            <div class="fcc-lps-row">
                <label class="fcc-lps-label" for="lps-name-${id}">Name</label>
                <input type="text" class="form-control form-control-sm" id="lps-name-${id}" value="${esc(p.name)}"
                    maxlength="40" data-lps-name data-lps-was="${esc(p.name)}" autocomplete="off" spellcheck="false">
                <button type="button" class="btn btn-sm btn-outline-info" data-lps-act="rename" disabled>Save name</button>
            </div>
            <div class="fcc-lps-state" data-tone="${s.tone}" data-lps-state>${esc(s.words)}</div>
            ${s.more ? `<div class="fcc-lps-small">${esc(s.more)}</div>` : ''}
            ${moving}
            ${way ? _stepsHtml(p, way) : ''}
            <div class="fcc-lps-row fcc-lps-acts">
                ${ways}
                ${way && !_hidden() ? button('read', '📄 Read what it runs', 'light') : ''}
                ${s.steps ? '' : button('move', way ? 'Hide the steps' : SET_UP, 'light', ` aria-expanded="${way ? 'true' : 'false'}"`)}
                ${button('hand', view.hand ? 'Hide manual set-up' : 'Manual set-up…', 'light', ` aria-expanded="${view.hand ? 'true' : 'false'}"`)}
                ${button('remove', 'Remove…', 'danger')}
            </div>
            ${view.hand ? _handHtml(p) : ''}
        </div>`;
    }

    function _settingsHtml(printers) {
        const list = printers.length
            ? printers.map(_printerHtml).join('')
            : '<div class="fcc-lps-none">No label printer yet.</div>';
        return `<div class="fcc-lps-intro">FCC prints labels through a small helper on the Windows PC each label printer is plugged into.
                Add the printer here, named for where it is (such as the room), and this shows how to set that PC up.
                Each browser prints on the printer it last printed on.</div>
            <div class="fcc-lps-stale" role="status" data-lps-stale${_stale ? '' : ' hidden'}>FCC didn't answer just now, so this may be out of date.</div>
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

    // Draws the printers as FCC has them now. The keyboard stays where it was (on the same
    // printer's same control), and so does what a person typed and hasn't saved. With no `data`, the
    // last reading again, as old as it is.
    function _takeReading(data) {
        _serverNow = typeof data.server_now === 'number' ? data.server_now : _serverNow;
        _readAt = clock();
        _helperFiles = typeof data.helper_files === 'string' ? data.helper_files : '';
        _fccAddress = data.address;
        _printersRead = data.printers;
        _stale = false;
    }
    function _drawPrinters(box, data, opts) {
        if (data) _takeReading(data);
        const rowOf = (el) => { const r = el.closest('[data-lps-id]'); return r ? r.dataset.lpsId : ''; };
        const a = document.activeElement;
        const keep = a && box.contains(a)
            ? { id: rowOf(a), act: a.dataset ? (a.dataset.lpsAct || (a.hasAttribute('data-lps-new') ? 'new' : (a.hasAttribute('data-lps-name') ? 'name' : ''))) : '',
                from: a.selectionStart, to: a.selectionEnd }
            : null;
        const typed = new Map();
        box.querySelectorAll('[data-lps-name]').forEach((n) => { if (n.value !== n.dataset.lpsWas) typed.set(rowOf(n), n.value); });
        const adding = box.querySelector('[data-lps-new]');
        const added = adding && !(opts && opts.added) ? adding.value : '';
        const line = box.querySelector('[data-lps-notice]');
        const said = opts && opts.say ? opts.say : (line && !line.hidden && opts && opts.quiet ? { text: line.textContent, tone: line.dataset.tone } : null);
        box.innerHTML = _settingsHtml(_printersRead);
        _drawn = _shapeOf(_printersRead);
        _paintStates(box);
        box.querySelectorAll('[data-lps-name]').forEach((n) => {
            if (!typed.has(rowOf(n)) || typed.get(rowOf(n)) === n.dataset.lpsWas) return;
            n.value = typed.get(rowOf(n));
            n.closest('[data-lps-id]').querySelector('[data-lps-act="rename"]').disabled = !n.value.trim();
        });
        if (added) box.querySelector('[data-lps-new]').value = added;
        if (said) _settingsSay(said.text, said.tone);
        const focusOn = (opts && opts.focus) || keep;
        if (!focusOn) return;
        let el = null;
        if (focusOn.act === 'new') el = box.querySelector('[data-lps-new]');
        else {
            const row = Array.from(box.querySelectorAll('[data-lps-id]')).find((r) => r.dataset.lpsId === focusOn.id);
            if (row && focusOn.act === 'name') el = row.querySelector('[data-lps-name]');
            else if (row && focusOn.act) el = row.querySelector(`[data-lps-act="${focusOn.act}"]`);
            if (!el && row) el = row.querySelector('[data-lps-act="copy_line"], [data-lps-act="file"], [data-lps-act="move"]');
        }
        if (!el) el = box.querySelector('[data-lps-new]');
        if (!el) return;
        try {
            el.focus({ preventScroll: true });
            if (typeof focusOn.from === 'number' && el.setSelectionRange) el.setSelectionRange(focusOn.from, focusOn.to);
        } catch (_) { /* noop */ }
    }

    window.renderLabelPrinters = async function (opts) {
        const box = _settingsBox();
        if (!box) return;
        _ensureStyle();
        _wireSettings();
        const seq = ++_settingsSeq;
        const read = await _readPrinters();
        if (seq !== _settingsSeq || !box.isConnected) return;
        if (!read.data) {
            box.innerHTML = `<div class="fcc-lps-notice" data-tone="warn">${esc(read.words)}
                <button type="button" class="btn btn-sm btn-outline-info ms-2" data-lps-act="retry">↻ Try again</button></div>`;
            return;
        }
        _drawPrinters(box, read.data, opts);
        _watchPrinters();
    };

    // While Settings shows them, the printers are read again every few seconds, so one turns
    // green by itself once its PC is set up. Only a change is drawn, and words alone are
    // changed in place: a redraw under a person's hands loses a press.
    const WATCH_MS = 3000;                  // window.fccLabelWatchMs on a test page
    let _watch = null;
    const _inView = (box) => !!(box && box.isConnected && box.offsetParent !== null);
    function _watchPrinters() {
        clearTimeout(_watch);
        _watch = setTimeout(async () => {
            const box = _settingsBox();
            if (!_inView(box)) return;                      // Settings is closed: opening it reads them again
            const seq = _settingsSeq;
            const read = await _readPrinters();
            if (seq !== _settingsSeq) return;               // a press drew them meanwhile, and watches on
            if (_inView(box)) {
                if (read.data) _showChanges(box, read.data);
                else { _stale = true; _paintStates(box); }
            }
            _watchPrinters();
        }, typeof window.fccLabelWatchMs === 'number' ? window.fccLabelWatchMs : WATCH_MS);
    }
    function _showChanges(box, data) {
        const waited = _printersRead.filter((p) => p.waits).map((p) => p.id);
        _takeReading(data);
        // Set up: its helper has asked with the token the set-up gave it (never at the set-up's own first
        // step, some seconds before, or for good when it stops part-way).
        const up = _printersRead.find((p) => waited.includes(p.id) && !p.waits && p.seen_at != null);
        if (up) _setView(up.id, { way: '' });
        if (up || _shapeOf(_printersRead) !== _drawn) {
            _drawPrinters(box, null, up
                ? { say: { text: `${up.pc || 'That PC'} is set up: ${thePrinter(up.name)}'s helper runs there now.` } } : { quiet: true });
            return;
        }
        _paintStates(box);
    }
    // Each printer's state in its place, and whether FCC answers: a row that stays the same is never drawn again.
    function _paintStates(box) {
        const note = box.querySelector('[data-lps-stale]');
        if (note) note.hidden = !_stale;
        _printersRead.forEach((p) => {
            const row = Array.from(box.querySelectorAll('[data-lps-id]')).find((r) => r.dataset.lpsId === p.id);
            const line = row && row.querySelector('[data-lps-state]');
            if (!line) return;
            const s = _pcState(p);
            row.dataset.lpsKind = s.kind;
            if (line.textContent !== s.words) line.textContent = s.words;
            line.dataset.tone = _stale ? 'stale' : s.tone;
        });
    }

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

    // `text` copied, by the browser's copy command on a hidden box; only where a browser has none
    // by the clipboard, which it offers a secure page (localhost, or https) and never FCC's usual
    // plain http. Whether it was: the command's own event puts the text in the clipboard, and only
    // an event that ran counts as copied. An ad blocker that stops a copy answers as if it had
    // worked, the command and the clipboard alike, and the command's event is the one thing that
    // tells (Group 71.8: on a secure page FCC said "✓ Copied" of such a copy). The hidden box sits
    // in the row, inside Settings' window (the review of Group 70b: in the page's body,
    // Bootstrap's focus trap took the focus back into the window, the copy had nothing selected,
    // and the page still said "Token copied").
    async function _copyText(row, text) {
        let copied = false, answered = false;
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.setAttribute('readonly', '');
        ta.setAttribute('aria-hidden', 'true');
        ta.tabIndex = -1;
        ta.style.position = 'fixed';
        ta.style.left = '-9999px';
        (row || document.body).appendChild(ta);
        const back = document.activeElement;
        const onCopy = (e) => {
            if (!e.clipboardData) return;
            e.clipboardData.setData('text/plain', text);
            e.preventDefault();
            copied = true;
        };
        document.addEventListener('copy', onCopy, true);
        try {
            ta.focus({ preventScroll: true });
            ta.select();
            answered = !!(document.execCommand && document.execCommand('copy'));
        } catch (_) { /* no such command */ }
        document.removeEventListener('copy', onCopy, true);
        ta.remove();
        if (back && back.focus) { try { back.focus({ preventScroll: true }); } catch (_) { /* noop */ } }
        if (answered) return copied;
        if (!navigator.clipboard || !window.isSecureContext) return false;
        try {
            await navigator.clipboard.writeText(text);
            return true;
        } catch (_) {
            return false;
        }
    }

    // The button reads "✓ Copied" for COPIED_MS from its last press that copied, never after one that didn't.
    const _copiedTimers = new WeakMap();
    function _showCopied(btn, copied) {
        clearTimeout(_copiedTimers.get(btn));
        if (!copied) { delete btn.dataset.lpsCopied; return; }
        btn.dataset.lpsCopied = '1';
        _copiedTimers.set(btn, setTimeout(() => { delete btn.dataset.lpsCopied; }, COPIED_MS));
    }
    async function _copy(btn, row, text) {
        if (!text) return;
        const act = btn.dataset.lpsAct;
        const field = row.querySelector(act === 'copy' ? '[data-lps-token-box]' : '[data-lps-line]');
        const copied = await _copyText(row, text);
        _showCopied(btn, copied);
        const says = row.querySelector(`[data-lps-says="${act}"]`);
        says.textContent = COPY_SAYS[act][copied ? 'done' : 'refused'];
        if (copied) delete says.dataset.tone; else says.dataset.tone = 'warn';
        if (!copied) field.focus();
        // The line is selected either way, so Ctrl+C copies it by hand; the token, hidden until
        // now, only when the browser wouldn't copy it.
        if (act === 'copy_line') window.getSelection().selectAllChildren(field);
        else if (!copied) {
            field.value = text;
            row.querySelector('[data-lps-act="show"]').textContent = 'Hide';
            field.select();
        }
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
        const printer = row ? _printerRead(pid) : null;
        if (act === 'copy' && row) { _copy(btn, row, row.dataset.lpsToken); return; }
        if (act === 'copy_line' && printer) { _copy(btn, row, _lineOf(printer)); return; }
        if (act === 'read' && printer) { window.open(printer.set_up, '_blank', 'noopener'); return; }
        if (act === 'file' && printer) {
            const a = document.createElement('a');
            a.href = `${printer.set_up}/file`;
            a.download = '';
            row.appendChild(a);
            a.click();
            a.remove();
            _settingsSay('Downloading “Set up FCC label printing.cmd”: open it on the PC the printer is plugged into.');
            return;
        }
        if ((act === 'way_file' || act === 'way_line' || act === 'move' || act === 'hand') && printer) {
            const view = _viewOf(pid);
            if (act === 'way_file') _setView(pid, { way: 'file' });
            else if (act === 'way_line') _setView(pid, { way: 'line' });
            else if (act === 'move') _setView(pid, { way: view.way ? '' : 'line' });
            else _setView(pid, { hand: !view.hand });
            _drawPrinters(box, null, {
                quiet: true, focus: { id: pid, act: act === 'way_file' ? 'file' : act === 'way_line' ? 'copy_line' : act },
            });
            return;
        }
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
                    say: { text: `Added “${data.printer.name}”. Now set up the PC it is plugged into: its steps are above.${_notSaved(data)}`, tone: data.warning ? 'warn' : '' },
                    focus: { id: data.printer.id, act: 'copy_line' },
                    added: true,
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
                        'A job its helper has taken already is marked as one FCC is unsure of, in the print queue window.',
                        // Derek, 2026-12-24, of the helper starting at log-in: "a way and a reminder to decommission that later on".
                        printer && printer.pc
                            ? (printer.by_hand
                                ? `Then turn its helper on ${printer.pc} off too: right-click its label icon by the clock, take off Start when I log in, quit it, and delete its folder.`
                                : `Then take the helper off ${printer.pc} too: right-click its label icon by the clock, and choose Remove it from this PC.`)
                            : 'If its helper starts by itself when you log in to a PC, turn that off on that PC too: Windows Settings, Apps, Startup, FCC label helper.']
                    : ['Its helper prints nothing until it has the new one: set its PC up again, or copy the new token into its settings file.',
                        'Do this when a token was copied somewhere it shouldn\'t be.'],
                yesLabel: remove ? 'Take it off' : 'Make a new token',
                arm: true,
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
                    text = `New token made for “${pname}”: set its PC up again, or copy it into its helper's settings file. The old one no longer works.${_notSaved(data)}`;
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
            if (e.detail && !['show', 'copy', 'copy_line', 'read'].includes(btn.dataset.lpsAct)) shield();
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
