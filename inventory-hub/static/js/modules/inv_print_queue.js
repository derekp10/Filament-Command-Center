/* MODULE: THE PRINT QUEUE WINDOW (Group 70d.1) — 🖨️ Labels to print */
console.log("🚀 Loaded Module: PRINT QUEUE WINDOW");

// Group 70d.1 (Derek, 2026-12-20, answers 1 to 4 of the print queue's redesign, mockups B to
// B5 (ii): "I'm ok with a total re-design of the print queue window and how it works, it was
// simple for the time because it was a simple system, but now it's getting more complicated
// now that we can actually print from the printer"). The 🛒 Queue window prints the queue
// itself. It was a small list made for P-touch's CSV, with a 🖨️ Print labels… window over it
// that drew every label as it prints; the two are one window now (#queueModal, still a
// Bootstrap window, so every door that opens it opens this):
//
//  - the print jobs at the top (inv_label_print.js paints #queue-label-jobs: what is
//    printing, the label a Stop starts at, the answers a job asks for; Derek's B4: "put the
//    printing status on top, so the user doesn't have to scroll on mobile");
//  - the controls: how many labels the ticked rows print and the tape they take, the label
//    printer and the look (as the print window had them), and This Browser's setting for a
//    card's 🖨️ (Derek's 70b.6 (b): one click from the title bar);
//  - the list, grouped (Spools, Filaments, Places): a tick on each row (Print prints the
//    ticked ones, the rest stay in the queue), − ×N + and ❌ (❌ asks first), a place's
//    ✏️ Choose labels… (its own window, inv_place_labels.js, live), each row's mark (waiting,
//    printing, ✓ printed), and a row whose label printed since the window opened kept with
//    ↻ Print again (Derek's B5 (ii): "I'm afraid that replacing the quantity with a check
//    prevents a reprint if needed on something already printed");
//  - the preview of the row picked: its labels drawn exactly as they print (GET
//    /api/labels/preview, FCC's own drawing), one whole label at a time, ‹ 1 of 12 › through
//    a place's; on a phone the row picked opens its label under it (Derek's answer 1);
//  - the foot: 🗑️ Clear (asks first, opening on Cancel), 🧵 Multi-spool…, 📄 Export CSV and its
//    Overwrite in one frame (Derek, 2026-12-24), 🖨️ Print N labels.
//
// Print sends the ticked rows' keys with what the window showed of each (`shown`): FCC prints
// nothing the window didn't show (the review of the 70 series). A label a print job holds is
// unticked, "in a print job: Print leaves it out", and stays unticked once its job ends (Print
// never grows by itself). 📄 Export writes the ticked rows too, and leaves the rest in the queue
// (the review of 70d.1: it took every label, though each tick says it leaves one for later). Claude's calls (2026-12-22, for the picture walk): the window stays
// up under a scan, as the queue window always did (the Stop question still closes on one);
// Print no longer closes it; ↻ Print again puts a spool or filament back at ×1, and a place
// back as it printed (its labels at the counts its job printed); a printed row stays while
// its job is open and, after, for the rest of the window's opening.
//
// A double press does what one did: Print waits while a print is on its way, and the labels it
// sent are held by their job once it answers; a pointer's press on a button that opens or
// changes what lies under it (Choose labels…, Print again) shields the next press.

(function () {
    'use strict';

    const STYLE_ID = 'fcc-print-queue-style';
    const PREVIEW_TIMEOUT_MS = 60000;
    const PRINT_TIMEOUT_MS = 30000;
    const MAX_PREVIEW = 200;            // label_sources.MAX_PREVIEW, and the most labels of one print job
    const DRAW_AGAIN_MS = 8000;         // a drawing that failed is asked for again, never faster than this
    const DOUBLE_PRESS_MS = 700;
    const SLID_MS = 400;                // a press this soon after what lies under it came there by itself is no press
    const MAX_COPIES = 10;              // print_queue_store.MAX_COPIES
    const MM_REM = 0.7;                 // a label 0.7rem a millimetre, as the print window drew it
    const NARROW_Q = '(max-width: 767.98px)';
    const PNG = /^[A-Za-z0-9+/=]+$/;
    const OPEN_STATES = ['waiting', 'taken', 'unsure'];
    const GROUPS = [['spool', 'Spools'], ['filament', 'Filaments'], ['location', 'Places']];
    // The window's dropdowns a scan's letters must never move (inv_core.js's shared guard).
    const SELECT_NAMES = { 'queue-printer': 'Printer', 'queue-look': 'Layout' };

    const esc = (v) => (typeof window.escHtml === 'function'
        ? window.escHtml(v)
        : String(v == null ? '' : v).replace(/[&<>"']/g, (c) => (
            { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
    const toast = (msg, type, ms) => { if (typeof window.showToast === 'function') window.showToast(msg, type, ms); };
    const logLine = (msg, level) => { if (typeof window.logClientEvent === 'function') window.logClientEvent(msg, level); };   // log-text-ok: its callers escape
    const fetchT = (url, opts, ms) => (typeof window.fetchT === 'function' ? window.fetchT(url, opts, ms) : fetch(url, opts));
    const post = (url, body, ms) => fetchT(url, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}),
    }, ms);
    const shield = () => { if (typeof window.fccShieldNextPress === 'function') window.fccShieldNextPress(); };
    const keepWhole = (html) => (typeof window.fccKeepWhole === 'function' ? window.fccKeepWhole(html) : html);
    const countWords = (n) => (n === 1 ? '1 label' : `${n} labels`);
    const sentence = (s) => { const x = String(s == null ? '' : s).trim(); return !x || /[.!?…]$/.test(x) ? x : `${x}.`; };
    const modal = () => document.getElementById('queueModal');
    const q = (sel) => { const m = modal(); return m ? m.querySelector(sel) : null; };
    const narrow = () => !!(typeof window.matchMedia === 'function' && window.matchMedia(NARROW_Q).matches);
    const focus = (el) => { if (el) { try { el.focus({ preventScroll: true }); } catch (_) { /* noop */ } } };
    // ...as a question or a window closes: the second Enter of a double press does nothing there.
    const quietly = (el) => { if (el && typeof window.fccFocusQuietly === 'function') window.fccFocusQuietly(el); else focus(el); };

    // The print module's key helpers (inv_label_print.js: one copy of each rule), with a
    // stand-in for a page that loads this file without it.
    const FALLBACK_KEYS = {
        keyOf: (item) => `${(item && item.type) || 'spool'}:${item && item.id}`,
        tickKey: (lab) => (lab && lab.entry) || (lab && lab.key),
        partOf: () => null,
        memberWord: (m) => String(m == null ? '' : m).replace(/^location:/, ''),
        nameOfKey: (key) => String(key == null ? '' : key).replace(/^location:/, '').replace(/^spool:/, '#'),
        slotOf: (lab) => { const m = /:SLOT:(\d+)$/i.exec(String(lab && lab.qr_text || '')); return m ? m[1] : ''; },
        copiesOfKey: (key) => (typeof window.queueCopiesOf === 'function' ? window.queueCopiesOf(key) : 1),
        copiesOfLabel: (lab) => (typeof window.queueCopiesOf === 'function' ? window.queueCopiesOf(lab && lab.key) : 1),
    };
    const J = () => (window.fccLabelJobs && typeof window.fccLabelJobs === 'object' ? window.fccLabelJobs : null);
    const K = () => (J() && J().keys) || FALLBACK_KEYS;

    // --- What the window holds -------------------------------------------------------------

    const S = {
        open: false,
        shown: false,               // its fade-in is over
        off: new Set(),             // the keys unticked (they outlive a redraw)
        wasHeld: new Set(),         // the keys a job held at the last paint
        picked: null,               // the row whose labels the preview shows
        step: 0,                    // which of its labels
        printer: null,              // null: not chosen yet; '': none
        look: null,                 // null: FCC's Label layout setting
        lookSeen: null,             // the look FCC drew in last
        lookNow: null,              // the look this opening's labels are drawn in, when none was picked
        busy: false,                // a Print on its way
        cache: new Map(),           // key -> {sig, labels, gone, set}: what FCC drew
        keySeq: new Map(),          // key -> the draw that asked for it last
        drawSeq: 0,
        drawing: new Set(),
        undrawn: new Set(),         // the keys FCC couldn't draw: asked for again by themselves
        retrying: new Set(),        // ...and the ones being asked for again now (Print doesn't wait for them)
        drawError: '',
        drawFailed: '',             // the words the last failed drawing said, gone with the next that works
        drawTimer: null,
        againTimer: null,
        cantDraw: false,            // FCC can't draw labels at all there: nothing is asked for again
        askedDraw: false,           // the opening's (or a Look's) drawing failed: Print has the keyboard once it works
        again: new Set(),           // keys put back while the job that printed them is still open
        againOut: new Set(),        // ↻ Print again presses on their way
        placeOf: {},                // type -> the keys in order, the ones that left kept in place
        quietUntil: 0,              // no person's Enter or Space on Print before this
        printPressAt: 0,
        done: new Map(),            // key -> {item, jobId, job}: printed since the window opened
        lastItems: new Map(),       // key -> item, the queued rows drawn last
        drawnByType: {},            // type -> the keys drawn last, in order (a printed row keeps its place)
        openedAt: null,             // FCC's clock at the opening's first good read of the jobs
        awaitRead: false,           // that read hasn't come yet
        order: '',                  // the rows drawn, in order
        rowsHtml: new Map(),        // id -> the html drawn for it
        wasNarrow: null,
    };

    const items = () => (Array.isArray(window.labelQueue) ? window.labelQueue : []).filter((i) => i && i.id != null);
    const keyOf = (item) => K().keyOf(item);
    const typeOf = (item) => (item && item.type) || 'spool';
    const queuedKeys = () => Array.from(new Set(items().map(keyOf)));
    const itemOf = (key) => items().find((i) => keyOf(i) === key) || null;
    const heldOf = (key) => (J() && typeof J().openJobFor === 'function' ? J().openJobFor(key) : null);
    const heldKeys = () => new Set(queuedKeys().filter((k) => !!heldOf(k)));
    const labelsOf = (key) => { const c = S.cache.get(key); return c && Array.isArray(c.labels) ? c.labels : []; };
    const copiesOfLabel = (lab) => K().copiesOfLabel(lab);
    const printCount = (labels) => (labels || []).reduce((s, l) => s + copiesOfLabel(l), 0);
    // The rows drawn ticked, every one of them: 📄 Export writes these. One 🖨️ Print takes the
    // first MAX_PREVIEW (printKeys), and the rest wait for the next.
    const tickedKeys = () => { const held = heldKeys(); return queuedKeys().filter((k) => !S.off.has(k) && !held.has(k)); };
    const printKeys = () => tickedKeys().slice(0, MAX_PREVIEW);
    // The rows FCC is asked to draw: all of them, or, in a print queue of more than MAX_PREVIEW,
    // the ones the next Print takes, then the others in their order up to that many, and the row
    // picked (the review of 70d.1: the queue's first 200 whatever their ticks, so with those
    // printing, the rows past them could be neither printed nor looked at).
    const drawKeys = () => {
        const all = queuedKeys();
        if (all.length <= MAX_PREVIEW) return all;
        const some = new Set(printKeys());
        all.forEach((k) => { if (some.size < MAX_PREVIEW) some.add(k); });
        if (S.picked) some.add(S.picked);
        return all.filter((k) => some.has(k));
    };
    const drawnAsNow = (k) => { const c = S.cache.get(k); return !!c && c.sig === sigOf(k); };
    // "#57, #58 and 2 more".
    const namesOf = (keys) => {
        const names = keys.map((k) => K().nameOfKey(k));
        return names.length <= 3 ? names.join(', ') : `${names.slice(0, 3).join(', ')} and ${names.length - 3} more`;
    };

    // How a row names its label: "#57", "filament #12", a place's id.
    const nameOf = (item) => {
        const type = typeOf(item);
        if (type === 'filament') return `filament #${item.id}`;
        if (type === 'location') return String(item.id);
        return `#${item.id}`;
    };
    const locName = (id) => {
        const rows = (typeof state !== 'undefined' && state && Array.isArray(state.allLocations)) ? state.allLocations : [];
        const row = rows.find((l) => String(l.LocationID || '').toUpperCase() === String(id).toUpperCase());
        const n = row && row.Name ? String(row.Name) : '';
        return n.toUpperCase() === String(id).toUpperCase() ? '' : n;
    };
    const slotsOf = (id) => {
        const rows = (typeof state !== 'undefined' && state && Array.isArray(state.allLocations)) ? state.allLocations : [];
        const row = rows.find((l) => String(l.LocationID || '').toUpperCase() === String(id).toUpperCase());
        const n = row ? parseInt(row['Max Spools'], 10) : 0;
        return Number.isInteger(n) && n > 1 ? n : 0;
    };
    const storedText = (item) => String(item.display || '').replace(/^\s*#\d+\s*(?:[-–:]\s*)?/, '').trim();

    // --- The rows -------------------------------------------------------------------------

    // A row whose label left the queue printed: kept, ✓ printed, with ↻ Print again.
    //  (1) a label taken off copy by copy by a job printing it the printer's own way (`follows`)
    //      while that job is open, once a copy of it printed or is under way (Group 70b.7);
    //  (2) every label a job that ended since the window opened printed (FCC's job list), a
    //      stopped one's too: whichever of the queue and the jobs the page read first.
    // A row this page took off itself (❌, 🗑️ Clear, 📄 Export) never stays; one back in the
    // queue is a queued row again.
    const jobLabelKeys = (job) => {
        const out = [];
        const seen = new Set();
        const dc = Array.isArray(job.done_copies) ? job.done_copies : [];
        (Array.isArray(job.labels) ? job.labels : []).forEach((l) => {
            if (!l) return;
            // What the job printed of it, copy by copy: one left out of the job, or that its
            // stop took off unprinted, never reads ✓ printed. An older job says nothing of its
            // copies: all of it, when the job ended as printed.
            const d = dc.find((x) => x && x.key === `${typeOf(l)}:${l.id}`);
            if (d ? !(d.printed > 0) : job.state !== 'printed') return;
            let key;
            let item;
            if (l.type === 'part') {
                const p = K().partOf(`part:${l.id}`);
                if (!p) return;
                key = p.entry;
                item = { id: p.id, type: 'location', display: p.id };
            } else {
                key = keyOf(l);
                item = { id: l.id, type: typeOf(l), display: l.display || '' };
            }
            if (seen.has(key)) return;
            seen.add(key);
            out.push({ key, item });
        });
        return out;
    };

    function noteDone(live) {
        // Back in the print queue: a person asked for it again, so it is ticked.
        Array.from(S.done.keys()).forEach((k) => { if (live.has(k)) { S.done.delete(k); S.off.delete(k); S.again.add(k); } });
        const takenHere = (k) => typeof window.queueWasTakenOffHere === 'function' && window.queueWasTakenOffHere(k);
        S.lastItems.forEach((item, k) => {
            if (live.has(k) || S.done.has(k) || takenHere(k)) return;
            const job = typeof window.labelJobFor === 'function' ? window.labelJobFor(k) : null;
            if (job && job.follows && (job.state === 'taken' || job.state === 'unsure')
                    && (job.printed > 0 || job.finishing > 0 || job.flight)) {
                S.done.set(k, { item, jobId: job.id });
            }
        });
        const j = J();
        // The jobs that ended since the window opened, by FCC's own clock. It went by the ids of the
        // jobs that had ended then: a failed job sent again keeps its id, so the rows it printed
        // vanished, and the older job that took its place in FCC's list of the newest ones came
        // back as "✓ printed" rows, weeks later (the review of 70d.1).
        if (j && typeof S.openedAt === 'number') {
            j.jobs().forEach((job) => {
                if (!job || jobIsOpen(job) || !(job.done_at > S.openedAt)) return;
                jobLabelKeys(job).forEach(({ key, item }) => {
                    if (live.has(key) || S.done.has(key) || takenHere(key)) return;
                    S.done.set(key, { item: S.lastItems.get(key) || item, jobId: job.id, job });
                });
            });
        }
        S.done.forEach((d, k) => {
            const job = jobOfRow(d);
            if (job) d.job = job;
            // Kept while its label was in the printer, and its job has ended without printing any
            // of it (a stop, then the tape ran out): it never printed, so its row goes.
            const ds = jobIsOpen(job) ? [] : copiesIn(job, k);
            if (ds.length && !ds.some((x) => Number(x.printed) > 0)) S.done.delete(k);
        });
        // A label that left both the print queue and its printed row starts afresh if it is queued
        // again: ticked, like any other just queued.
        [S.off, S.again].forEach((set) => set.forEach((k) => { if (!live.has(k) && !S.done.has(k)) set.delete(k); }));
    }

    // What the job that printed a row says of its labels, copies counted (the review of 70d.1: a
    // place stopped after 2 of its 4 labels read "✓ printed", and "As it printed." under the two
    // that never came out). The job as FCC lists it, else as it was listed last: FCC lists only
    // its newest ones.
    const jobIsOpen = (job) => !!job && OPEN_STATES.includes(job.state);
    const jobOfRow = (d) => {
        if (!d) return null;
        if (d.job && !jobIsOpen(d.job)) return d.job;       // as it ended: sent again, its id names another try
        return (J() ? J().jobs().find((x) => x && x.id === d.jobId) : null) || d.job || null;
    };
    const copiesIn = (job, key) => (job && Array.isArray(job.done_copies) ? job.done_copies : []).filter((d) => {
        const p = d ? K().partOf(d.key) : null;
        return !!d && (p ? p.entry : d.key) === key;
    });
    // How many of a label's copies came out: one its printer is still cutting counts.
    const cameOut = (job, d) => (Number(d.printed) || 0) + (jobIsOpen(job) ? Number(d.finishing) || 0 : 0);
    // How many the job was to print: a copy left out because its count was lowered, or its place
    // changed, was asked for no more; one left out because its label was taken off was.
    const askedFor = (d) => Math.max(0, (Number(d.copies) || 0) - (d.why === 'removed' ? 0 : Number(d.left_out) || 0));
    // {out, of} of a printed row, or null when its job says nothing of its copies (an older one).
    function tallyOf(key) {
        const job = jobOfRow(S.done.get(key));
        const ds = copiesIn(job, key);
        if (!ds.length) return null;
        return { out: ds.reduce((n, d) => n + cameOut(job, d), 0), of: ds.reduce((n, d) => n + askedFor(d), 0) };
    }

    // The rows, grouped (Spools, Filaments, Places), each group in the queue's order, and a
    // printed row where it was drawn last (Group 70b.7: it stays in its place, dimmed).
    function rowModels() {
        const its = items();
        const live = new Set(its.map(keyOf));
        noteDone(live);
        const out = [];
        GROUPS.forEach(([type, word]) => {
            const rows = [];
            its.forEach((item, index) => { if (typeOf(item) === type) rows.push({ key: keyOf(item), item, index, done: null }); });
            const prev = S.placeOf[type] || [];
            Array.from(S.done.entries())
                .filter(([key, d]) => !live.has(key) && typeOf(d.item) === type)
                .map(([key, d]) => ({ key, item: d.item, index: -1, done: d, at: prev.includes(key) ? prev.indexOf(key) : rows.length }))
                .sort((x, y) => x.at - y.at)
                .forEach((r) => rows.splice(Math.min(r.at, rows.length), 0, r));
            if (rows.length) out.push({ type, word, rows });
        });
        return out;
    }

    function markHtml(key, done, later) {
        let mark = null;
        if (done) {
            const t = tallyOf(key);
            mark = { text: t && t.out && t.out < t.of ? `✓ ${t.out} of ${t.of} printed` : '✓ printed', tone: 'done' };
        } else {
            const job = typeof window.labelJobFor === 'function' ? window.labelJobFor(key) : null;
            if (job && job.mark) mark = job.mark;
            else if (later) mark = { text: '⏳ waits for the next print', tone: 'wait' };
        }
        return mark ? `<span class="fcc-queue-mark" data-tone="${esc(mark.tone || '')}">${esc(mark.text)}</span>` : '';
    }

    // A place's line under its name: what its labels are (the server's own words for a set).
    function placeLine(item, done) {
        const id = String(item.id);
        if (done) return '';
        if (item.mode === 'label' || item.mode === 'set') {
            const view = (window.labelSets || {})[id];
            if (!view || typeof view !== 'object') {
                const unread = typeof window.queueSetsUnread === 'function' ? window.queueSetsUnread() : '';
                return `<span class="fcc-pq-line2 fcc-pq-wait">${esc(unread || 'Reading what it prints…')}</span>`;
            }
            if (view.gone) {
                return `<span class="fcc-pq-line2 fcc-pq-warn">${esc(`${id} isn't in your locations file any more, so it prints nothing.`)}</span>`;
            }
            // FCC couldn't read the locations file since: the last count it read, and why it may be
            // out of date (the review of 70d.1: it read as if it were current).
            const stale = typeof window.queueSetsUnread === 'function' ? window.queueSetsUnread() : '';
            return `<span class="fcc-pq-line2 fcc-pq-sum">${esc(view.summary || countWords(view.prints | 0))}</span>`
                + (stale ? `<span class="fcc-pq-line2 fcc-pq-warn">⚠️ ${esc(stale)}</span>` : '');
        }
        const slots = slotsOf(id);
        return `<span class="fcc-pq-line2 fcc-pq-sum">${esc(slots ? `Its label and its ${slots} slots' labels` : 'Its own label')}</span>`;
    }

    // Why a spool's or a filament's label can't print: its record is no longer there, as FCC
    // said when it drew the queue's labels ('' while it is).
    const goneOf = (item) => {
        const c = typeOf(item) === 'location' ? null : S.cache.get(keyOf(item));
        return (c && c.gone) || '';
    };

    // What a queued row says of the labels it prints, as FCC drew them: one that prints a letter
    // as ?, or whose words only just fit (the review of 70d.1: only the preview of that very label
    // said it, so Print went on unread). A place names which of its labels, three at most.
    function noteOf(item) {
        const say = typeof window.fccLabelNote === 'function' ? window.fccLabelNote : () => '';
        const key = keyOf(item);
        const c = S.cache.get(key);
        const noted = (c && !c.gone && Array.isArray(c.labels) ? c.labels : []).map((l) => [l, say(l)]).filter(([, w]) => w);
        if (!noted.length) return '';
        const up = (s) => s.charAt(0).toUpperCase() + s.slice(1);
        if (typeOf(item) !== 'location') return `${up(noted[0][1])}.`;
        const names = noted.map(([l]) => capOf(l, key).id);
        if (noted.length === 1) return `${names[0]}: ${noted[0][1]}.`;
        const top = names.slice(0, names.length > 3 ? 2 : 3);
        const rest = names.length - top.length;
        const list = rest ? `${top.join(', ')} and ${rest} more` : `${top.slice(0, -1).join(', ')} and ${top[top.length - 1]}`;
        return `${noted.length} of its labels need a look: ${list}.`;
    }

    // A printed row keeps it: gone as its label printed, it took a line away from under the pointer.
    const noteHtml = (item) => {
        const words = goneOf(item) ? '' : noteOf(item);
        return words ? `<span class="fcc-pq-line2 fcc-pq-warn" data-pq-note>⚠️ ${keepWhole(esc(words))}</span>` : '';
    };

    // A queued row that prints nothing: a place whose every label is at ×0 or that left the
    // locations file, a spool or a filament no longer in Spoolman. Its row reads dimmed, and no
    // other does (Derek at 70c's picture walk, (b)).
    function printsNothing(item) {
        if (goneOf(item)) return true;
        if (typeOf(item) !== 'location' || (item.mode !== 'label' && item.mode !== 'set')) return false;
        const view = (window.labelSets || {})[String(item.id)];
        return !!view && typeof view === 'object' && (!!view.gone || view.prints === 0);
    }

    function wordsHtml(item, key, done) {
        const type = typeOf(item);
        if (type === 'location') {
            const id = String(item.id);
            // FCC's own name for it, sent with its labels; the page's location list may be older,
            // or not read yet.
            const view = (window.labelSets || {})[id];
            const own = view && Array.isArray(view.members)
                ? view.members.find((m) => m && String(m.key).toUpperCase() === `LOCATION:${id.toUpperCase()}`) : null;
            const name = own && own.name && String(own.name).toUpperCase() !== id.toUpperCase() ? String(own.name) : locName(id);
            const idHtml = keepWhole(esc(id));
            const nameHtml = name ? esc(name) : '';
            return `<span class="fcc-q-words"><span class="fcc-q-pin" aria-hidden="true">📍</span><span class="fcc-queue-text">`
                + `<span class="fcc-q-t"><span class="fcc-q-id">${idHtml}</span>${nameHtml ? `<span class="fcc-q-sub">${nameHtml}</span>` : ''}</span>`
                + `<span class="fcc-q-w">${idHtml}${nameHtml ? ` — ${nameHtml}` : ''}</span></span></span>${placeLine(item, done)}${noteHtml(item)}`;
        }
        const live = typeof window.queueLiveOf === 'function' ? window.queueLiveOf(key) : null;
        let swatch = '';
        let head;
        let sub = '';
        if (live && !live.failed) {
            head = [live.brand, live.material].filter(Boolean).join(' ');
            sub = live.color || '';
            if (typeof window.makeSwatchHtml === 'function') {
                swatch = `<span class="fcc-queue-swatch" aria-hidden="true">${window.makeSwatchHtml(
                    live.hex || '333', live.direction || 'longitudinal',
                    { size: 22, borderColor: 'rgba(255,255,255,0.35)', borderWidth: 2, marginRight: 0 })}</span>`;
            }
            if (!head) head = storedText(item);
        } else {
            head = storedText(item);
        }
        const icon = swatch || `<span class="fcc-q-pin" aria-hidden="true">${type === 'filament' ? '🧬' : '🧵'}</span>`;
        return `<span class="fcc-q-words">${icon}<span class="fcc-queue-text"><span class="text-info fw-bold">#${esc(item.id)}</span>`
            + `${head ? ` ${esc(head)}` : ''}</span></span>${sub ? `<span class="fcc-pq-line2">${esc(sub)}</span>` : ''}`
            + `${!done && goneOf(item) ? `<span class="fcc-pq-line2 fcc-pq-warn">${esc(`It's ${goneOf(item)}, so it won't print.`)}</span>` : ''}`
            + noteHtml(item);
    }

    function copiesHtml(item, name) {
        const n = Number.isInteger(Number(item.copies)) && Number(item.copies) > 1 ? Math.min(Number(item.copies), MAX_COPIES) : 1;
        return `<span class="fcc-queue-copies d-inline-flex align-items-center flex-shrink-0" role="group"
                aria-label="${esc(`Copies of ${name}'s label`)}">
                <button type="button" class="btn btn-sm btn-outline-light fcc-queue-copy" data-queue-copies="-1"
                    onclick="queueCopiesStep(this, -1)" title="One copy fewer"
                    aria-label="${esc(`One copy fewer of ${name}'s label`)}"${n <= 1 ? ' aria-disabled="true"' : ''}>−</button>
                <span class="fcc-queue-copy-n" title="${esc(`${n === 1 ? '1 copy' : `${n} copies`} of this label`)}">×${n}</span>
                <button type="button" class="btn btn-sm btn-outline-light fcc-queue-copy" data-queue-copies="1"
                    onclick="queueCopiesStep(this, 1)" title="One more copy"
                    aria-label="${esc(`One more copy of ${name}'s label`)}"${n >= MAX_COPIES ? ' aria-disabled="true"' : ''}>+</button>
            </span>`;
    }

    function buttonsHtml(r, name, type) {
        if (r.done) {
            const t = type === 'location' ? tallyOf(r.key) : null;
            const title = type === 'location'
                ? `Put ${name}'s labels back in the print queue, ${t && t.out < t.of ? "the ones that didn't print too" : 'as they printed'}`
                : `Put ${name}'s label back in the print queue, at ×1`;
            return `<button type="button" class="btn btn-sm btn-outline-light fcc-pq-again" data-pq-again="${esc(r.key)}"
                title="${esc(title)}" aria-label="${esc(`Print ${name}'s ${type === 'location' ? 'labels' : 'label'} again`)}">↻ Print again</button>`;
        }
        const off = `Take ${name}'s ${type === 'location' ? 'labels' : 'label'} off the print queue`;
        const remove = `<button type="button" class="btn btn-sm btn-outline-danger flex-shrink-0" data-queue-remove="1"
            onclick="askRemoveFromQueue(${r.index}, this)" title="${esc(off)}" aria-label="${esc(off)}">❌</button>`;
        if (type !== 'location') return copiesHtml(r.item, name) + remove;
        // A place: its labels are chosen in its own window (Group 70d.2). One an older page
        // queued with no mode prints its own label and its slots' as one, at its copies.
        const copies = r.item.mode ? '' : copiesHtml(r.item, name);
        return `${copies}<button type="button" class="btn btn-sm btn-outline-info fcc-pq-choose" data-pq-choose="${esc(r.key)}"
            title="${esc(`Choose which of ${name}'s labels print, and how many`)}">✏️ Choose labels…</button>${remove}`;
    }

    function rowHtml(r, past) {
        const { key, item, done } = r;
        const later = past.has(key);        // a ticked row past what one Print takes
        const type = typeOf(item);
        const name = nameOf(item);
        const held = !done && !!heldOf(key);
        const on = !done && !held && !S.off.has(key);
        const picked = S.picked === key;
        const tick = done ? '<span class="fcc-pq-tick-gap" aria-hidden="true"></span>'
            : `<input type="checkbox" class="form-check-input fcc-pq-tick" data-pq-tick="${esc(key)}"${on ? ' checked' : ''}${held ? ' aria-disabled="true"' : ''}
                aria-label="${esc(held ? `${name}: in a print job, so Print leaves it out` : `Print ${name}'s ${type === 'location' ? 'labels' : 'label'}`)}"
                title="${esc(held ? 'In a print job: Print leaves it out.'
        : later ? `FCC prints ${MAX_PREVIEW} rows at a time: this one waits for the next print.`
            : 'Untick to leave it in the print queue for later.')}">`;
        const pick = `<button type="button" class="fcc-pq-pick" data-pq-pick="${esc(key)}" aria-pressed="${picked ? 'true' : 'false'}"
            title="${esc(type === 'location' ? `Show ${name}'s labels` : `Show ${name}'s label`)}">${wordsHtml(item, key, done)}</button>`;
        const inline = picked && narrow() ? `<div class="fcc-pq-inline" data-pq-inline>${previewHtml(key, true)}</div>` : '';
        return `<li class="list-group-item fcc-queue-row" data-queue-key="${esc(key)}" data-pq-type="${esc(type)}"${done ? ' data-queue-done="1"' : ''}${picked ? ' data-pq-picked="1"' : ''}${held ? ' data-pq-held="1"' : ''}${!done && printsNothing(item) ? ' data-pq-nothing="1"' : ''}>
            <div class="fcc-pq-row-main">${tick}<div class="fcc-pq-col">${pick}${markHtml(key, done, later)}</div>
                <div class="fcc-q-btnrow fcc-queue-hold">${buttonsHtml(r, name, type)}</div></div>${inline}
        </li>`;
    }

    // The control the keyboard is on, to find it again after a redraw.
    const ctlOf = (a, row) => {
        if (a === row) return 'row';
        if (!a.matches) return null;
        if (a.matches('[data-pq-pick]')) return 'pick';
        if (a.matches('[data-pq-tick]')) return 'tick';
        if (a.matches('[data-queue-copies]')) return `copies:${a.getAttribute('data-queue-copies')}`;
        if (a.matches('[data-queue-remove]')) return 'remove';
        if (a.matches('[data-pq-choose]')) return 'choose';
        if (a.matches('[data-pq-again]')) return 'again';
        if (a.matches('[data-pq-step]')) return `step:${a.getAttribute('data-pq-step')}`;
        return null;
    };
    const CTL_SEL = {
        pick: '[data-pq-pick]', tick: '[data-pq-tick]', remove: '[data-queue-remove]', choose: '[data-pq-choose]',
        again: '[data-pq-again]',
    };
    const ctlIn = (row, ctl) => {
        if (!row || !ctl) return null;
        if (ctl.startsWith('copies:')) return row.querySelector(`[data-queue-copies="${ctl.slice(7)}"]`);
        if (ctl.startsWith('step:')) return row.querySelector(`[data-pq-step="${ctl.slice(5)}"]`);
        return CTL_SEL[ctl] ? row.querySelector(CTL_SEL[ctl]) : null;
    };
    const rowFor = (key) => {
        const list = document.getElementById('queue-list-items');
        if (!list) return null;
        return Array.from(list.querySelectorAll('[data-queue-key]')).find((r) => r.getAttribute('data-queue-key') === key) || null;
    };
    const btnFor = (key, sel) => { const r = rowFor(key); return r ? r.querySelector(sel) : null; };

    function render() {
        const list = document.getElementById('queue-list-items');
        if (!list) return;
        noteSpots();
        const empty = document.getElementById('queue-empty-msg');
        const groups = rowModels();
        const rows = groups.flatMap((g) => g.rows);
        // On a desktop the preview shows a row from the start: the first queued one, until one is picked.
        if (!narrow() && (!S.picked || !rows.some((r) => r.key === S.picked))) {
            const first = rows.find((r) => !r.done) || rows[0] || null;
            S.picked = first ? first.key : null;
            S.step = 0;
        } else if (narrow() && S.picked && !rows.some((r) => r.key === S.picked)) {
            S.picked = null;
        }
        if (empty) empty.style.display = rows.some((r) => !r.done) ? 'none' : 'block';
        // Nothing in it at all: its words alone, no empty boxes.
        const panes = q('.fcc-pq-panes');
        if (panes) panes.toggleAttribute('data-empty', !rows.length);
        // The keyboard stays on the same row's same control through a redraw.
        const a = document.activeElement;
        const aRow = a && list.contains(a) && a.closest ? a.closest('[data-queue-key]') : null;
        const keep = aRow ? { key: aRow.getAttribute('data-queue-key'), ctl: ctlOf(a, aRow) } : null;
        const parts = [];
        const past = new Set(tickedKeys().slice(MAX_PREVIEW));
        groups.forEach(({ type, word, rows: rs }) => {
            parts.push({ id: `group:${type}`, html: `<li class="fcc-pq-group" role="presentation" data-pq-group="${type}">${esc(word)} (${rs.length})</li>` });
            rs.forEach((r) => parts.push({ id: r.key, html: rowHtml(r, past) }));
        });
        S.drawnByType = {};
        groups.forEach(({ type, rows: rs }) => { S.drawnByType[type] = rs.map((r) => r.key); });
        // A key that left keeps its place: its job may be read as printed only a moment later.
        GROUPS.forEach(([type]) => {
            const now = (S.drawnByType[type] || []).slice();
            (S.placeOf[type] || []).forEach((k, i) => { if (!now.includes(k)) now.splice(Math.min(i, now.length), 0, k); });
            S.placeOf[type] = now;
        });
        const order = parts.map((p) => p.id).join('\u0001');
        if (order !== S.order || list.children.length !== parts.length) {
            list.innerHTML = parts.map((p) => p.html).join('');
            S.order = order;
            S.rowsHtml = new Map(parts.map((p) => [p.id, p.html]));
        } else {
            const els = Array.from(list.children);
            parts.forEach((p, i) => {
                if (S.rowsHtml.get(p.id) === p.html || !els[i]) return;
                els[i].outerHTML = p.html;
                S.rowsHtml.set(p.id, p.html);
            });
        }
        S.lastItems = new Map(items().map((i) => [keyOf(i), i]));
        fitWords(list);
        if (keep && keep.key && !(a && a.isConnected)) {
            const row = rowFor(keep.key);
            let el = keep.ctl === 'row' ? null : ctlIn(row, keep.ctl);
            if (!el && keep.key !== (typeof window.queueOwnRemoval === 'function' ? window.queueOwnRemoval() : null)) {
                // Its row printed, or went (another window took it off): the keyboard stays on
                // that row, else the list, where an Enter or a Space presses nothing, never on
                // another row's button (the review of Group 70b.7).
                el = row || (rows.length ? list : modal());
                if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '-1');
            }
            focus(el);
        }
        paintTicks();
        paintPreview();
        // Past MAX_PREVIEW rows, which of them are drawn moves with the ticks, the print jobs and
        // the row picked.
        if (queuedKeys().length > MAX_PREVIEW) askForMissing();
    }

    // An ID kept whole (fccKeepWhole) that is wider than its line breaks at its hyphens again,
    // as Group 70c's rows did, so nothing runs off its row.
    function fitWords(root) {
        if (!root || typeof root.querySelectorAll !== 'function') return;
        root.querySelectorAll('.fcc-q-words, .fcc-pq-cap, [data-pq-pvhead]').forEach((el) => {
            if (!el.classList) return;
            el.classList.remove('fcc-keep-whole-off');
            if (el.querySelector('.fcc-keep-whole') && el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 1) {
                el.classList.add('fcc-keep-whole-off');
            }
        });
    }

    // --- The ticks, the line of what prints, and Print ---------------------------------------

    function paintTicks() {
        const held = heldKeys();
        // A key a job held and holds no more stays unticked: Print never grows by itself. Until the
        // opening's first good read of the jobs the page knows only how they stood before: a job
        // that failed while the window was closed left every row of it unticked as it opened (the
        // review of 70d.1).
        if (!S.awaitRead) {
            const queued = new Set(queuedKeys());
            S.wasHeld.forEach((k) => { if (!held.has(k) && !S.again.delete(k) && queued.has(k)) S.off.add(k); });
            S.wasHeld = held;
        }
        document.querySelectorAll('#queue-list-items [data-pq-tick]').forEach((c) => {
            const k = c.getAttribute('data-pq-tick');
            c.checked = !S.off.has(k) && !held.has(k);
            // Never `disabled`: a control disabled under the keyboard drops it on the page.
            if (held.has(k)) c.setAttribute('aria-disabled', 'true'); else c.removeAttribute('aria-disabled');
        });
        const all = q('[data-pq-all]');
        if (all) {
            const keys = queuedKeys().filter((k) => !held.has(k));
            const on = keys.filter((k) => !S.off.has(k)).length;
            all.checked = !!keys.length && on === keys.length;
            all.indeterminate = on > 0 && on < keys.length;
            const box = all.closest('.fcc-pq-all');
            if (box) box.hidden = queuedKeys().length < 2;
        }
        paintSub();
        sync();
    }

    function paintSub() {
        const sub = q('[data-pq-sub]');
        if (!sub) return;
        const keys = drawKeys();
        let tip = '';
        const wait = tickedKeys().length - MAX_PREVIEW;
        let over = wait > 0
            ? ` FCC prints ${MAX_PREVIEW} rows at a time: ${wait === 1 ? '1 more ticked row waits' : `${wait} more ticked rows wait`} for the next print.` : '';
        let words;
        if (!keys.length) words = 'Nothing to print.';
        else if (keys.some((k) => !S.cache.has(k)) && S.drawing.size) words = 'Drawing the labels as they print…';
        else {
            const held = heldKeys();
            const all = keys.flatMap(labelsOf);
            const onLabels = printKeys().flatMap(labelsOf);
            const allN = printCount(all);
            const onN = printCount(onLabels);
            // A label printed several times takes its tape that many times (Group 70b.6).
            const cm = onLabels.reduce((s, l) => s + (Number(l.length_mm) || 0) * copiesOfLabel(l), 0) / 10;
            // Every size prints in one job (Derek's D5, 2026-12-18): one blank lead-in through
            // the printer's own commands, one for each label size when its helper prints through
            // Windows' driver (it groups a job's labels by length).
            const sizes = new Set(onLabels.map((l) => Number(l.length_mm) || 0)).size;
            const tape = cm >= 100 ? `about ${(cm / 100).toFixed(1)} m of tape` : `about ${Math.max(1, Math.round(cm))} cm of tape`;
            const lead = `Plus the printer's blank lead-in${sizes > 1 ? ' (one for each label size when its helper prints through Windows)' : ''}.`;
            const heldN = printCount(keys.filter((k) => held.has(k)).flatMap(labelsOf));
            const undrawn = keys.filter((k) => !S.cache.has(k));
            if (!allN && S.drawError && undrawn.length) words = "The labels couldn't be drawn, so none can be printed yet.";
            else if (!allN) words = 'Nothing to print.';
            else if (heldN === allN) words = allN === 1 ? 'The one label here is in a print job now.' : `All ${countWords(allN)} are in a print job now.`;
            else if (queuedKeys().length > MAX_PREVIEW) {
                // Not every row is drawn, so there is no count of them all to set it against.
                words = onN ? `${countWords(onN)} ticked, ${tape}`
                    : printKeys().length ? "The ticked labels aren't drawn yet." : 'No label is ticked: tick the ones to print.';
                if (onN) tip = `${lead} The others stay in the print queue.`;
            } else if (onN === allN) { words = `${countWords(allN)}, ${tape}`; tip = lead; }
            else if (onN) { words = `${onN} of ${countWords(allN)} ticked, ${tape}`; tip = `${lead} The others stay in the print queue.`; }
            else if (printKeys().length) words = `${countWords(allN)} here.`;       // what is ticked isn't drawn yet
            else words = `None of the ${countWords(allN)} ticked: tick the ones to print.`;
            if (allN && undrawn.length && !/drawn yet\.$/.test(words)) over = ` ${namesOf(undrawn)} ${undrawn.length === 1 ? "isn't" : "aren't"} drawn yet.${over}`;
        }
        if (over && !/[.!?…]$/.test(words)) words += '.';
        if (sub.title !== tip) sub.title = tip;
        if (sub.textContent === words + over) return;
        // The count stands out, the rest reads as the words beside it (only FCC's own numbers here).
        const m = /^((?:\d+ of )?\d+ labels?)(.*)$/.exec(words + over);
        sub.textContent = '';
        if (m && tip) {
            const b = document.createElement('b');
            b.textContent = m[1];
            sub.append(b, m[2]);
        } else sub.textContent = words + over;
    }

    function sync() {
        const go = q('[data-pq-print]');
        if (!go) return;
        const keys = printKeys();
        const n = printCount(keys.flatMap(labelsOf));
        const text = n ? `🖨️ Print ${countWords(n)}` : '🖨️ Print';
        if (go.textContent !== text) go.textContent = text;
        const drawing = keys.some((k) => S.drawing.has(k));
        // A label whose record is gone prints nothing, but Print takes it off the print queue.
        const goneOnly = !n && keys.some((k) => { const c = S.cache.get(k); return !!c && !!(c.gone || (c.set && c.set.gone)); });
        const off = S.busy || drawing || (!n && !goneOnly) || !S.printer;
        // aria-disabled, never disabled: the keyboard stays on it (a press does nothing).
        if (off) go.setAttribute('aria-disabled', 'true'); else go.removeAttribute('aria-disabled');
        const queued = queuedKeys().length;
        const allHeld = !!queued && heldKeys().size === queued;
        go.title = S.busy ? 'Sending the labels to the printer…'
            : drawing ? 'Drawing the labels as they print…'
            : (!queued ? 'Nothing to print yet.'
                : (!n && !goneOnly ? (allHeld ? 'Every label here is in a print job now.'
                    : keys.some((k) => !S.cache.has(k)) ? (S.drawError ? "The labels couldn't be drawn yet." : "The ticked labels aren't drawn yet.")
                        : 'Tick a label to print it.')
                    : (!S.printer ? 'Pick a label printer first.' : 'Sends the ticked labels to the printer.')));
    }

    function say(text, tone) {
        const line = q('[data-pq-notice]');
        if (!line) return;
        noteSpots();
        // Said again only when it changed: a screen reader reads each change out.
        if (line.textContent !== (text || '')) line.textContent = text || '';
        line.hidden = !text;
        if (tone) line.dataset.tone = tone; else delete line.dataset.tone;
    }

    // Once the window has drawn what the person asked for (it opened, a look picked, a
    // refusal), the keyboard goes to Print, only while it is nowhere (the page, or the window
    // itself): never taken from where the person moved it. Print prints the queue, so the second
    // Enter of a double press on 🛒 Queue does nothing there (onKey; inv_core.js's
    // fccKeyQuietUntil): it printed every label in it.
    function focusPrint() {
        const go = q('[data-pq-print]');
        const a = document.activeElement;
        if (!go || go.getAttribute('aria-disabled') === 'true' || !(!a || a === document.body || a === modal())) return;
        S.quietUntil = typeof window.fccKeyQuietUntil === 'function' ? window.fccKeyQuietUntil() : 0;
        focus(go);
    }

    function paintPrinter() {
        const sel = q('[data-pq-printer]');
        const st = q('[data-pq-state]');
        if (!sel || !st) return;
        noteSpots();
        const j = J();
        const printers = j ? j.printers() : null;
        if (printers && S.printer === null) S.printer = j.startPrinter(printers);
        if (printers && S.printer && !printers.some((p) => p.id === S.printer)) S.printer = '';
        const list = printers || [];
        // The options are drawn again only when the list changed: drawing them closes a
        // dropdown the person has open.
        const sig = printers ? list.map((p) => `${p.id}\u0001${p.name}`).join('\u0002') : '\u0003';
        // A pick typed by its letter waits to be judged (fccGuardDropdowns): a read of the jobs
        // meanwhile leaves the dropdown the person is on as it is.
        const theirs = sel.dataset.sig === sig && document.activeElement === sel;
        if (sel.dataset.sig !== sig) {
            sel.dataset.sig = sig;
            const first = !printers ? 'Reading the label printers…' : (list.length ? 'Pick a printer…' : 'No label printer yet');
            sel.innerHTML = `<option value="">${esc(first)}</option>`
                + list.map((p) => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('');
        }
        if (!theirs) sel.value = S.printer || '';
        sel.disabled = !list.length;
        let words;
        let tone = '';
        if (!printers) {
            const failed = j && j.readFailed();
            words = failed ? "Couldn't read FCC's label printers: FCC didn't answer. It asks again in a moment." : '';
            tone = failed ? 'warn' : '';
        } else if (!list.length) {
            words = 'No label printer is set up yet. Add one in ⚙️ Settings, under 🏷️ Label Printers, which shows how to set up the PC it is plugged into. 📄 Export still writes the labels for P-touch.';
            tone = 'warn';
        } else if (!S.printer) {
            words = 'Pick the label printer to print on. This browser remembers it for next time.';
        } else {
            const s = j.helperState(list.find((p) => p.id === S.printer));
            words = s.words;
            tone = s.tone;
        }
        if (st.textContent !== words) st.textContent = words;
        st.hidden = !words;
        if (tone) st.dataset.tone = tone; else delete st.dataset.tone;
        sync();
    }

    // What the window shows of the keys a press prints (the review of the 70 series): each
    // set's labels drawn, {member: count} (only those above 0; a set drawn as nothing, {}),
    // each other label its copies. FCC refuses the print when the queue holds anything else.
    function shownOf(keys) {
        const shown = {};
        keys.forEach((k) => {
            const c = S.cache.get(k);
            if (!c) return;
            c.labels.forEach((l) => {
                if (l.entry) {
                    const n = copiesOfLabel(l);
                    shown[k] = shown[k] || {};
                    if (n > 0 && l.member) shown[k][l.member] = n;
                } else if (!(k in shown)) {
                    shown[k] = copiesOfLabel(l);
                }
            });
            if (c.set && !(k in shown)) shown[k] = {};
        });
        return shown;
    }

    async function print(e) {
        const go = q('[data-pq-print]');
        if (!go || go.getAttribute('aria-disabled') === 'true' || S.busy || !S.printer) return;
        const ticked = printKeys();
        if (ticked.some((k) => S.drawing.has(k))) return;
        // The second press of a double press, after FCC refused the first as `changed` and the
        // labels were drawn again: nobody has read them yet.
        if (Date.now() - S.printPressAt < DOUBLE_PRESS_MS) return;
        const pressAt = Date.now();
        const j = J();
        if (!j) return;
        // The ticked keys FCC drew, and a key with no picture (its record is gone: FCC takes it
        // off the print queue when the helper takes the job, as ever); never one a job holds. One
        // FCC couldn't draw stays out, and is named once the others are sent.
        const keys = ticked.filter((k) => S.cache.has(k));
        const undrawn = ticked.filter((k) => !S.cache.has(k));
        const n = printCount(keys.flatMap(labelsOf));
        if (!keys.length || (!n && !keys.some((k) => { const c = S.cache.get(k) || {}; return c.gone || (c.set && c.set.gone); }))) return;
        const printer = S.printer;
        const pname = ((j.printers() || []).find((p) => p.id === printer) || {}).name || 'the label printer';
        const shown = shownOf(keys);
        // Its job's line at the top moves the window's foot: the second press of a double click
        // reaches nothing there (on a phone it pressed Multi-spool…: the review of 70d.1).
        if (e && e.detail) shield();
        S.busy = true;
        sync();
        say(`Sending ${countWords(n)} to ${j.thePrinter(pname)}…`, 'busy');
        let data = null;
        let answered = false;
        try {
            // In the look the window drew them in: FCC's Label layout setting can have changed since.
            const res = await post('/api/label_jobs', { printer, keys, shown, look: S.look || S.lookNow || undefined }, PRINT_TIMEOUT_MS);
            answered = true;
            data = await res.json().catch(() => null);
        } catch (_) {
            data = null;
        }
        S.busy = false;
        if (data && data.success === true && Array.isArray(data.jobs)) {
            j.remember(printer);
            keys.forEach((k) => S.again.delete(k));
            const clean = !(Array.isArray(data.not_queued) && data.not_queued.length)
                && !(Array.isArray(data.in_job) && data.in_job.length);
            // A ticked label FCC hasn't drawn (it couldn't, or it was queued a moment ago) is never
            // left out unsaid (the review of 70d.1: a plain "2 labels sent", with #59 standing
            // there ticked).
            const left = undrawn.filter((k) => !!itemOf(k));
            const leftWords = left.length ? `${namesOf(left)} ${left.length === 1 ? "wasn't" : "weren't"} sent: FCC hasn't drawn `
                + `${left.length === 1 ? 'it yet. It stays' : 'them yet. They stay'} in the print queue.` : '';
            const sent = data.msg || `Sent to ${j.thePrinter(pname)}.`;
            const all = clean && !leftWords;
            toast(leftWords ? `${sentence(sent)} ${leftWords}` : sent, all ? 'success' : 'warning', all ? 4000 : 7000);
            say([clean ? '' : sent, leftWords].filter(Boolean).join(' '), 'warn');
            S.drawFailed = clean ? leftWords : '';
            // The new jobs show at the top at once, and their labels are held by them.
            j.adopt(data.jobs);
            render();
            return;
        }
        if (data && typeof data.msg === 'string') {
            toast(data.msg, 'warning', 7000);
            if (data.error === 'changed') {
                // The labels moved in the print queue while the window was up: it reads the
                // sets' counts and draws them again, and says why, before anything prints.
                const sets = typeof window.readLabelSets === 'function' ? window.readLabelSets() : null;
                if (sets && typeof sets.then === 'function') await sets.catch(() => {});
                if (!S.open) return;
                S.printPressAt = pressAt;
                forgetDrawings();
                await refresh(true);
                if (S.open) say(data.msg, 'warn');
                return;
            }
            say(data.msg, 'warn');
            paintPrinter();
            focusPrint();
            if (data.error === 'no_printer') j.poll();
            return;
        }
        const words = (answered ? "FCC's answer couldn't be read" : "FCC didn't answer")
            + ", so the page can't tell whether the labels were sent to print. The print jobs at the top show what FCC has, and Print sends only the labels no job holds, so pressing it again prints nothing twice.";
        toast(words, 'warning', 7000);
        logLine(`⚠️ Print labels: ${esc(words)}`, 'WARNING');
        say(words, 'warn');
        paintPrinter();
        focusPrint();
        j.poll();
    }

    // --- FCC's drawing of the labels ---------------------------------------------------------

    // What a key's pictures depend on: the look, and for a place's set the labels it prints
    // (a − or + in its window that brings a label in or out draws it again).
    function sigOf(key) {
        const look = S.look || '';
        if (!key.startsWith('location:')) return `${look}|`;
        const it = itemOf(key);
        if (!it || !it.mode) return `${look}|whole`;
        const v = (window.labelSets || {})[String(it.id)];
        if (!v || !Array.isArray(v.members)) return `${look}|pending`;
        return `${look}|${v.gone ? 'gone' : v.members.filter((m) => (m.count | 0) > 0).map((m) => m.key).sort().join(',')}`;
    }

    // Every drawing forgotten, the ones on their way too: their answers are dropped (keySeq),
    // so a key left in `drawing` would keep Print off for good. A printed row keeps the picture
    // it printed with.
    function forgetDrawings() {
        Array.from(S.cache.keys()).forEach((k) => { if (!S.done.has(k)) S.cache.delete(k); });
        S.keySeq.clear();
        S.drawing.clear();
        S.undrawn.clear();
        S.retrying.clear();
        S.cantDraw = false;
    }

    function refreshSoon(ms) {
        clearTimeout(S.drawTimer);
        S.drawTimer = setTimeout(() => { refresh(S.askedDraw); }, ms == null ? 250 : ms);
    }

    // The labels FCC couldn't draw are asked for again while the window is up: its words said to
    // try again in a moment, and nothing did (the review of 70d.1: a window opened during a 3 s
    // blip stayed blank, Print off). One asking at a time, DRAW_AGAIN_MS after the last answer
    // (`window.fccLabelDrawAgainMs` when a number: the tests'), because each reads Spoolman's
    // whole spool list; at once (`now`) when another drawing has just worked.
    function drawAgainLater(now) {
        if (!S.open || !S.undrawn.size || S.cantDraw || (S.againTimer && !now)) return;
        clearTimeout(S.againTimer);
        const ms = typeof window.fccLabelDrawAgainMs === 'number' ? window.fccLabelDrawAgainMs : DRAW_AGAIN_MS;
        S.againTimer = setTimeout(() => {
            S.againTimer = null;
            const queued = new Set(queuedKeys());
            S.undrawn.forEach((k) => { if (!queued.has(k)) S.undrawn.delete(k); });
            if (!S.undrawn.size) drawnWell();
            refresh(S.askedDraw, true);
        }, now ? 0 : ms);
    }

    // No label here waits for a drawing any more: the words of the one that failed go.
    function drawnWell() {
        S.drawError = '';
        const line = q('[data-pq-notice]');
        if (S.drawFailed && line && line.textContent === S.drawFailed) say('');
        S.drawFailed = '';
    }

    // `asked`: the window opened, a look picked, a refusal: Print has the keyboard once they are
    // drawn. A label queued meanwhile is drawn without taking it. `again`: the ones FCC couldn't
    // draw, asked for by themselves (drawAgainLater), and any other asking leaves them to it.
    async function refresh(asked, again) {
        if (!S.open) return;
        const want = drawKeys().filter((k) => !drawnAsNow(k) && !S.drawing.has(k) && !S.retrying.has(k)
            && (again || !S.undrawn.has(k))).slice(0, MAX_PREVIEW);
        if (!want.length) { render(); return; }
        const seq = ++S.drawSeq;
        const sigs = new Map(want.map((k) => [k, sigOf(k)]));
        want.forEach((k) => { (S.undrawn.has(k) ? S.retrying : S.drawing).add(k); S.keySeq.set(k, seq); });
        render();
        const qs = want.map((k) => `key=${encodeURIComponent(k)}`).join('&');
        // Every drawing of an opening is in one look: the one picked, else the one its first was
        // drawn in (FCC's Label layout setting may change meanwhile, and Print names one look).
        const look = S.look || S.lookNow ? `&look=${encodeURIComponent(S.look || S.lookNow)}` : '';
        let data = null;
        let answered = false;
        try {
            const res = await fetchT(`/api/labels/preview?${qs}&scale=1${look}`, {}, PREVIEW_TIMEOUT_MS);
            answered = true;
            data = await res.json().catch(() => null);
        } catch (_) {
            data = null;
        }
        const mine = want.filter((k) => S.keySeq.get(k) === seq);
        mine.forEach((k) => { S.drawing.delete(k); S.retrying.delete(k); });
        if (!S.open) return;
        if (data && data.success === true && Array.isArray(data.labels)) {
            // FCC's own look (the Label layout setting) when the window named none.
            if (!S.look && S.lookNow && data.look !== S.lookNow) {
                // Two first drawings, and the setting changed between them: this one again.
                S.askedDraw = S.askedDraw || !!asked;
                refreshSoon(0);
                return;
            }
            if (data.look === 'r' || data.look === 'copy') {
                S.lookSeen = data.look;
                if (!S.look) S.lookNow = data.look;
                const sel = q('[data-pq-look]');
                if (sel && !S.look && document.activeElement !== sel) sel.value = data.look;
            }
            mine.forEach((k) => S.undrawn.delete(k));
            if (!S.undrawn.size) drawnWell();
            const sets = data.sets && typeof data.sets === 'object' ? data.sets : {};
            const gone = Array.isArray(data.gone) ? data.gone : [];
            want.forEach((k) => {
                if (S.keySeq.get(k) !== seq) return;
                const g = gone.find((x) => x && x.key === k);
                S.cache.set(k, {
                    sig: sigs.get(k),
                    labels: data.labels.filter((l) => l && K().tickKey(l) === k),
                    gone: g ? String(g.why || 'no longer there') : '',
                    set: sets[k] && typeof sets[k] === 'object' ? sets[k] : null,
                });
            });
            // The stop line at the top can draw its picture now.
            if (J() && typeof J().repaint === 'function') J().repaint();
        } else if (mine.length) {
            const own = data && typeof data.msg === 'string' ? data.msg : '';
            // FCC can't draw labels at all there (its drawing library is missing): asking again
            // changes nothing.
            S.cantDraw = !!data && data.error === 'labels_unavailable';
            const why = own ? own.replace(/\s*Try again in a moment\.\s*$/, '')
                : (answered ? "FCC's answer couldn't be read, so the labels couldn't be drawn." : "FCC didn't answer, so the labels couldn't be drawn.");
            S.drawError = S.cantDraw ? why : `${sentence(why)} This window tries again by itself.`;
            S.drawFailed = S.drawError;
            say(S.drawError, 'warn');
            mine.forEach((k) => S.undrawn.add(k));
            S.askedDraw = S.askedDraw || !!asked;
        }
        render();
        if (S.undrawn.size) drawAgainLater(!!(data && data.success === true));
        else {
            if (asked) focusPrint();
            S.askedDraw = false;
        }
        askForMissing();
    }

    // A row that has no drawing, or one of its labels as they were (its place changed while it
    // was drawn; ticks moved in a print queue of more than MAX_PREVIEW): it is drawn now.
    function askForMissing(ms) {
        if (drawKeys().some((k) => !drawnAsNow(k) && !S.drawing.has(k) && !S.retrying.has(k) && !S.undrawn.has(k))) refreshSoon(ms);
    }

    // --- The preview of the row picked ----------------------------------------------------

    // A PNG's width and height, from its first bytes, as an <img>'s attributes: the picture takes
    // its room before the browser has decoded it. On a phone the redrawn row was a picture shorter
    // for a moment, and each › threw the list back (the review of 70d.1).
    function pngSize(png) {
        try {
            const b = atob(png.slice(0, 32));
            const n = (i) => b.charCodeAt(i) * 16777216 + b.charCodeAt(i + 1) * 65536 + b.charCodeAt(i + 2) * 256 + b.charCodeAt(i + 3);
            return n(16) > 0 && n(20) > 0 ? ` width="${n(16)}" height="${n(20)}"` : '';
        } catch (_) { return ''; }
    }

    // A drawn label's caption: its ID, and its name under it.
    function capOf(lab, key) {
        const type = key.slice(0, key.indexOf(':'));
        const live = typeof window.queueLiveOf === 'function' ? window.queueLiveOf(key) : null;
        const liveWords = live && !live.failed ? [live.brand, live.material, live.color].filter(Boolean).join(' ') : '';
        if (lab && lab.entry) {
            const id = K().memberWord(lab.member);
            const entryId = String(lab.entry).replace(/^location:/, '');
            const c = S.cache.get(key);
            const view = (window.labelSets || {})[entryId] || (c && c.set) || null;
            const m = view && Array.isArray(view.members) ? view.members.find((x) => x && x.key === lab.member) : null;
            const name = m && m.name && String(m.name).toUpperCase() !== String(id).toUpperCase() ? String(m.name) : '';
            return { id, name };
        }
        if (type === 'location') {
            const pid = key.slice(9);
            const slot = lab && lab.kind === 'slot' ? K().slotOf(lab) : '';
            return { id: slot ? `${pid} slot ${slot}` : pid, name: locName(pid) };
        }
        const item = itemOf(key) || (S.done.get(key) || {}).item || null;
        const name = liveWords || (item ? storedText(item) : '');
        return { id: type === 'filament' ? `filament #${key.slice(9)}` : `#${key.slice(6)}`, name };
    }

    // How many of a printed row's label its job printed (0: none came out), or null when FCC
    // doesn't say.
    function printedOf(key, lab) {
        const job = jobOfRow(S.done.get(key));
        if (!job) return null;
        const d = Array.isArray(job.done_copies) ? job.done_copies.find((x) => x && x.key === lab.key) : null;
        if (d) return cameOut(job, d);
        const l = (Array.isArray(job.labels) ? job.labels : []).find((x) => x && `${typeOf(x)}:${x.id}` === lab.key);
        return l ? (Number(l.copies) > 1 ? Number(l.copies) : 1) : null;
    }

    // The heading over the preview's box: whose labels it shows.
    function previewHead(key) {
        if (!key) return '<span>Preview</span>';
        const whose = key.startsWith('location:') ? `${key.slice(9)}'s labels` : `${K().nameOfKey(key)}'s label`;
        return `<span>Preview: ${keepWhole(esc(whose))}</span>`;
    }

    function previewHtml(key, inline) {
        if (!key) {
            return `<div class="fcc-pq-pv-empty">${esc(items().length ? 'Pick a row to see its labels as they print.' : 'Nothing to show: the print queue is empty.')}</div>`;
        }
        const type = key.slice(0, key.indexOf(':'));
        const c = S.cache.get(key);
        if (!c) {
            const words = S.drawing.has(key) ? 'Drawing its labels…'
                : (S.done.has(key) ? "This window didn't draw it before it printed."
                    : (S.drawError || 'Drawing its labels…'));
            return `<div class="fcc-pq-pv-wait">${esc(words)}</div>`;
        }
        if (c.gone) {
            return `<div class="fcc-pq-pv-gone">⚠️ ${esc(`${K().nameOfKey(key)}: ${c.gone}. It won't print, and leaves the print queue when the printer takes the job.`)}</div>`;
        }
        const labels = c.labels;
        if (!labels.length) {
            const id = key.slice(9);
            const why = c.set && c.set.gone
                ? `${id} isn't in your locations file any more: Print takes it off the print queue.`
                : `${id} prints nothing now (every label of it is at ×0), so it stays in the print queue.`;
            return `<div class="fcc-pq-pv-gone" data-pq-silent>⚠️ ${esc(why)}</div>`;
        }
        const i = S.picked === key ? Math.max(0, Math.min(S.step, labels.length - 1)) : 0;
        const lab = labels[i];
        const cap = capOf(lab, key);
        const mm = Number(lab.length_mm);
        const done = S.done.has(key);
        const n = done ? printedOf(key, lab) : copiesOfLabel(lab);
        const didnt = done && n === 0;      // its job stopped before it
        const png = typeof lab.png === 'string' && PNG.test(lab.png) ? lab.png : '';
        const width = Number.isFinite(mm) && mm > 0 ? ` style="width:${(mm * MM_REM).toFixed(2)}rem"` : '';
        const img = png ? `<img src="data:image/png;base64,${png}"${pngSize(png)} alt="${esc(`The label for ${cap.id}`)}"${width}>` : '';
        const notes = [];
        if (lab.cramped) notes.push(`A tight fit: ${sentence(lab.cramped)}`);
        const missing = Array.isArray(lab.missing) ? lab.missing : [];
        if (missing.length) {
            const chars = missing.map((ch) => `“${ch}”`).join(' ');
            notes.push(missing.length === 1 ? `${chars} isn't in the label's font, so it prints as ?.`
                : `${chars} aren't in the label's font, so they print as ?.`);
        }
        const capHtml = `<div class="fcc-pq-cap"><span class="fcc-pq-cap-id">${keepWhole(esc(cap.id))}</span>`
            + `${Number.isFinite(mm) ? `<span class="fcc-pq-cap-mm">${esc(String(Math.round(mm)))} mm</span>` : ''}`
            + `${n == null ? '' : `<span class="fcc-pq-cap-n"${n === 0 ? ' data-zero="1"' : ''}>×${n}</span>`}</div>`
            + `${cap.name ? `<div class="fcc-pq-cap-name">${esc(cap.name)}</div>` : ''}`;
        // Under its own row on a phone, one line: the row over it names the label (Derek, 2026-12-23).
        const size = [Number.isFinite(mm) ? `${Math.round(mm)} mm` : '', n == null ? '' : `×${n}`].filter(Boolean).join(', ');
        const said = didnt ? "Didn't print" : `${done ? 'As it printed' : 'As it prints'}${size ? `: ${size}` : ''}`;
        const oneLine = `<div class="fcc-pq-cap"><span class="fcc-pq-cap-one">${esc(`${said}${png ? '' : ` (${cap.id})`}${didnt ? '.' : ''}`)}</span></div>`;
        const steps = labels.length > 1
            ? `<div class="fcc-pq-steps"><button type="button" class="btn btn-sm btn-outline-light" data-pq-step="-1" aria-label="The label before"${i === 0 ? ' aria-disabled="true"' : ''}>‹</button>`
              + `<span class="fcc-pq-step-n">${i + 1} of ${labels.length}</span>`
              + `<button type="button" class="btn btn-sm btn-outline-light" data-pq-step="1" aria-label="The next label"${i === labels.length - 1 ? ' aria-disabled="true"' : ''}>›</button></div>`
            : '';
        const lookHint = type === 'location' && (S.look || S.lookSeen) === 'r'
            ? '<div class="fcc-pq-pv-hint">Layout changes spool and filament labels only.</div>' : '';
        const hint = inline ? '' : `<div class="fcc-pq-pv-hint">${esc(didnt ? "Didn't print." : done ? 'As it printed.' : 'Exactly as it prints. Pick any row to see its labels.')}</div>`;
        return `<figure class="fcc-pq-pic${n === 0 ? ' fcc-pq-pic-zero' : ''}">${img}</figure>${inline ? oneLine : capHtml}`
            + notes.map((t) => `<div class="fcc-pq-pv-note">⚠️ ${esc(t)}</div>`).join('')
            + `${steps}${inline ? '' : lookHint}${hint}`;
    }

    function paintPreview() {
        const pane = q('[data-pq-preview]');
        if (!pane) return;
        const head = q('[data-pq-pvhead]');
        const box = pane.closest('.fcc-pq-pvpane');
        if (box) box.hidden = narrow();
        if (narrow()) { pane.hidden = true; return; }
        pane.hidden = false;
        const html = previewHtml(S.picked, false);
        const headHtml = previewHead(S.picked);
        if (head && head._pqHtml !== headHtml) { head._pqHtml = headHtml; head.innerHTML = headHtml; }
        if (box) fitWords(box);
        if (pane._pqHtml === html) { fitWords(pane); return; }      // the window may have turned
        const a = document.activeElement;
        const step = a && pane.contains(a) && a.getAttribute ? a.getAttribute('data-pq-step') : null;
        pane.innerHTML = html;
        pane._pqHtml = html;
        fitWords(pane);
        if (step) {
            // Its button went with the label it showed: the preview itself keeps the keyboard.
            if (!pane.hasAttribute('tabindex')) pane.setAttribute('tabindex', '-1');
            focus(pane.querySelector(`[data-pq-step="${step}"]`) || pane);
        }
    }

    function pick(key, opts) {
        if (S.picked === key && narrow() && !(opts && opts.keep)) S.picked = null;   // a phone folds it again
        else if (S.picked !== key) { S.picked = key; S.step = 0; }
        render();
        if (opts && opts.focus) {
            focus(btnFor(key, '[data-pq-pick]'));
            const r = rowFor(key);
            if (r && typeof r.scrollIntoView === 'function') r.scrollIntoView({ block: 'nearest' });
        }
    }

    function stepBy(d) {
        const n = labelsOf(S.picked).length;
        if (!n) return;
        const next = Math.max(0, Math.min(n - 1, S.step + d));
        if (next === S.step) return;
        S.step = next;
        render();
    }

    // A label's picture, for the stop line at the top (inv_label_print.js): by its key, a
    // place's part key included.
    function pictureOf(key) {
        const k = String(key);
        for (const c of S.cache.values()) {
            const l = (c.labels || []).find((x) => x && x.key === k);
            if (l && typeof l.png === 'string' && PNG.test(l.png)) return { png: l.png, mm: Number(l.length_mm) || null };
        }
        return null;
    }

    // --- The rows' buttons ------------------------------------------------------------------

    // ✏️ Choose labels…: the place's own window, live (inv_place_labels.js). Its close gives
    // the keyboard back to this row's button as drawn then (the read phase's gap G1: a change
    // in it redraws the row under it).
    function choose(key, btn, e) {
        if (e && e.detail > 1) return;          // the second press of a double click opens nothing more
        if (typeof window.openPlaceLabels !== 'function') return;
        const opened = window.openPlaceLabels({
            id: key.replace(/^location:/, ''), host: modal(), from: btn,
            back: () => btnFor(key, '[data-pq-choose]'),
        });
        // Its window opens under the pointer: the second press of that double click reaches nothing.
        if (opened && e && e.detail) shield();
    }

    // The labels a job was to print of a place, {counts: {member: copies}, missed: how many of them
    // didn't come out}, or null (printed whole).
    function partsPrinted(job, id) {
        if (!job || !Array.isArray(job.labels)) return null;
        const counts = {};
        let missed = 0;
        let any = false;
        const dc = Array.isArray(job.done_copies) ? job.done_copies : null;
        job.labels.forEach((l) => {
            if (!l || l.type !== 'part') return;
            const p = K().partOf(`part:${l.id}`);
            if (!p || p.id !== String(id)) return;
            const d = dc ? dc.find((x) => x && x.key === `part:${l.id}`) : null;
            const n = d && typeof d.printed === 'number' ? askedFor(d)
                : (Number.isInteger(Number(l.copies)) && Number(l.copies) > 1 ? Number(l.copies) : 1);
            if (d) missed += Math.max(0, n - cameOut(job, d));
            if (n > 0) { counts[p.member] = Math.min(MAX_COPIES, (counts[p.member] || 0) + n); any = true; }
        });
        return any ? { counts, missed } : null;
    }

    async function printAgain(key, btn) {
        if (S.againOut.has(key)) return;           // the second press of a double Enter
        S.againOut.add(key);
        try { await putBack(key, btn); } finally { S.againOut.delete(key); }
    }

    async function putBack(key, btn) {
        const d = S.done.get(key);
        if (!d) return;
        const item = d.item;
        const type = typeOf(item);
        if (type !== 'location') {
            if (typeof window.addToQueue === 'function') window.addToQueue({ id: item.id, type, display: item.display || '' }, { say: true });
            return;
        }
        const id = String(item.id);
        const parts = partsPrinted(jobOfRow(d), id);
        if (!parts) {
            // Printed whole (an older page's entry), or its job is gone: its window, as a plan.
            if (typeof window.openPlaceLabels === 'function') {
                window.openPlaceLabels({ id, host: modal(), from: btn, back: () => btnFor(key, '[data-pq-again]') });
            }
            return;
        }
        // Every label of the place (the plan's own list): the ones its job was to print at their
        // count, the ones a stop left unprinted too, and the rest at ×0.
        let data = null;
        try {
            const res = await fetchT(`/api/label_sets/preview?id=${encodeURIComponent(id)}`, {}, 15000);
            data = await res.json();
        } catch (_) {
            data = null;
        }
        if (!data || !Array.isArray(data.members) || !data.members.length) {
            const why = data && data.error === 'not_found'
                ? `${id} isn't in your locations file any more, so its labels can't be printed again.`
                : ((data && data.msg) || `FCC didn't answer, so ${id}'s labels weren't put back in the print queue. Try again in a moment.`);
            toast(why, 'warning', 7000);
            say(why, 'warn');
            return;
        }
        const counts = {};
        data.members.forEach((m) => { if (m && m.key) counts[m.key] = Math.min(MAX_COPIES, parts.counts[m.key] | 0); });
        const n = Object.values(counts).reduce((s, v) => s + v, 0);
        if (!n || typeof window.queueSend !== 'function') return;
        const lost = `FCC didn't answer, so ${id}'s labels may not be back in the print queue. Check this list before adding them again.`;
        const got = await window.queueSend('/api/state/queue/add',
            { items: [{ id, type: 'location', display: item.display || id, mode: 'set', counts }] }, lost);
        if (!got) { say(lost, 'warn'); return; }
        if (got.success === false) {
            const words = got.msg || `${id}'s labels weren't put back in the print queue.`;
            toast(words, 'warning', 7000);
            say(words, 'warn');
            return;
        }
        toast(`${id}'s ${countWords(n)} ${n === 1 ? 'is' : 'are'} back in the print queue, `
            + `${parts.missed ? `the ${parts.missed === 1 ? 'one' : parts.missed} that didn't print too` : `as ${n === 1 ? 'it' : 'they'} printed`}.`, 'success', 4000);
    }

    // 🗑️ Clear asks first, opening on Cancel, its yes waiting out a double click (FCC's danger
    // question; it stood a second Bootstrap window over this one before).
    let asking = false;
    async function askClear(btn) {
        if (asking) return;
        const its = items();
        if (!its.length) { toast('The print queue is empty already.', 'info', 4000); return; }
        if (typeof window.settingsDangerConfirm !== 'function') return;
        // The labels its question counts are the ones its yes takes off: one queued elsewhere while
        // it is up stays (the review of 70d.1).
        const keys = queuedKeys();
        asking = true;
        let yes = false;
        try {
            yes = await window.settingsDangerConfirm({
                id: 'fcc-queue-clear-confirm', host: 'queueModal', arm: true,
                title: 'Clear the print queue?', lines: clearLines(its), yesLabel: 'Clear it',
            });
        } finally {
            asking = false;
        }
        if (yes) {
            if (typeof window.executeClearQueue === 'function') window.executeClearQueue(keys);
            park();
            return;
        }
        quietly(btn && btn.isConnected ? btn : q('[data-pq-clear]'));
    }

    // The keyboard was on what is gone now: it goes to the list, else (an empty print queue) to the
    // window itself, where an Enter or a Space presses nothing. Never from where the person put it.
    const nowhere = () => { const a = document.activeElement; return !a || a === document.body || a === modal() || !a.isConnected; };
    function park(el) {
        if (!nowhere()) return;
        const list = document.getElementById('queue-list-items');
        const to = el || (list && list.children.length && list.getClientRects().length ? list : modal());
        if (!to) return;
        if (!to.hasAttribute('tabindex')) to.setAttribute('tabindex', '-1');
        quietly(to);
    }

    // ❌'s yes is about to take a row off: answers what to call once it is gone, which hands the
    // keyboard to the row after it, else the one before it, on the row itself.
    function parkAfter(key) {
        const keys = Array.from(document.querySelectorAll('#queue-list-items [data-queue-key]'), (r) => r.getAttribute('data-queue-key'));
        const at = keys.indexOf(key);
        const next = at < 0 ? null : keys[at + 1] || keys[at - 1] || null;
        return () => park(next && rowFor(next));
    }

    // How many labels a queued entry prints: a place's own count, or its label and its slots' for
    // one queued whole (an older page's), its copies counted.
    function labelsIn(item) {
        if (typeOf(item) !== 'location') return K().copiesOfKey(keyOf(item));
        const view = (window.labelSets || {})[String(item.id)];
        if (item.mode) return view && typeof view === 'object' && !view.gone ? view.prints | 0 : 0;
        return K().copiesOfKey(keyOf(item)) * (1 + slotsOf(item.id));
    }

    // What Clear does, in labels, and what the print jobs holding some of them print all the same
    // (inv_label_print.js's fateOf, ❌'s question too). The review of 70d.1: over a job Windows had
    // whole it said "none of their labels print", and a place's 5 labels were "the one label in it".
    function clearLines(its) {
        const total = its.reduce((n, i) => n + labelsIn(i), 0);
        const fates = {};
        its.forEach((i) => {
            const f = J() && typeof J().fateOf === 'function' ? J().fateOf(keyOf(i)) : { kind: 'none', n: 0 };
            // A place queued whole (an older page's) is one label to its job, and prints its slots' too.
            const n = f.n && f.kind !== 'has' && f.kind !== 'starting' ? Math.max(f.n, i.mode ? 0 : labelsIn(i)) : f.n;
            fates[f.kind] = (fates[f.kind] || 0) + n;
        });
        const some = ['windows', 'whole', 'has', 'starting', 'cancelling', 'unsure'].filter((k) => fates[k]);
        const place = its.length === 1 && typeOf(its[0]) === 'location' ? String(its[0].id) : '';
        const whose = place ? `${place}'s ` : '';
        const all = total === 1 ? `${whose || 'The one '}label${whose ? '' : ' in it'} leaves the print queue`
            : `${whose || 'All '}${countWords(total)} leave the print queue`;
        if (!total) return ['Everything in it leaves the print queue. Nothing in it prints now.'];
        const them = (n) => (n === 1 ? 'it' : 'them');
        if (!some.length) {
            return [`${all}, and ${total === 1 ? "doesn't print" : 'none of them prints'}.`,
                place ? `🖨️ Print labels… in ${place}'s window adds ${them(total)} again.` : "A card's 🖨️ adds a label again."];
        }
        const verb = (n) => (n === 1 ? 'prints' : 'print');
        const words = {
            windows: (n) => `${countWords(n)} ${verb(n)} anyway: Windows has ${them(n)} already. Cancel that print job, at the top of the print queue, to stop ${them(n)}.`,
            whole: (n) => `${countWords(n)} ${verb(n)} anyway: ${n === 1 ? 'its' : 'their'} printer's helper can't leave labels out of a print job.`,
            has: (n) => `${countWords(n)} ${verb(n)} anyway: the printer has ${them(n)} already.`,
            starting: () => 'A print job is starting now: its first labels may still print.',
            cancelling: (n) => `${countWords(n)} may still print: ${n === 1 ? 'its' : 'their'} print job is being cancelled in Windows.`,
            unsure: (n) => `${countWords(n)} may have printed already: answer that print job at the top of the print queue.`,
        };
        return [`${all}.`].concat(some.map((k) => words[k](fates[k])), total > some.reduce((n, k) => n + fates[k], 0) ? ["The others don't print."] : []);
    }

    // --- The dropdowns and the ticks ------------------------------------------------------

    function applySelect(sel) {
        if (!sel) return;
        if (sel.id === 'queue-printer') {
            S.printer = sel.value || '';
            say('');
            paintPrinter();
        } else if (sel.id === 'queue-look') {
            if (sel.value !== 'r' && sel.value !== 'copy') return;
            S.look = sel.value;
            say('');
            forgetDrawings();
            refresh(true);
        }
    }

    function onChange(e) {
        const t = e.target;
        if (!t || !t.matches) return;
        if (t.matches('[data-pq-printer], [data-pq-look]')) { applySelect(t); return; }
        if (t.matches('[data-pq-tick]')) {
            const k = t.getAttribute('data-pq-tick');
            // A label in a print job stays unticked (its title says why).
            if (t.checked && heldOf(k)) { t.checked = false; return; }
            if (t.checked) S.off.delete(k); else S.off.add(k);
            ticksMoved();
            return;
        }
        if (t.matches('[data-pq-all]')) {
            S.off.clear();
            if (!t.checked) queuedKeys().forEach((k) => S.off.add(k));
            ticksMoved();
        }
    }

    // In a print queue of more than MAX_PREVIEW rows the ticks say which rows the next Print
    // takes, so which are drawn and which wait.
    function ticksMoved() {
        if (queuedKeys().length <= MAX_PREVIEW) paintTicks(); else render();
    }

    function onClick(e) {
        const t = e.target;
        if (!t || !t.closest) return;
        const p = t.closest('[data-pq-pick]');
        if (p) {
            if (narrow()) {
                if (e.detail > 1) return;       // a double click on a phone opens it once
                // Its picture opens or folds under the finger: the second tap reaches nothing (the
                // review of 70d.1: folded at the list's end, it landed on another row's +).
                if (e.detail) shield();
            }
            pick(p.getAttribute('data-pq-pick'), { focus: false });
            return;
        }
        const st = t.closest('[data-pq-step]');
        if (st) {
            if (st.getAttribute('aria-disabled') !== 'true') stepBy(Number(st.getAttribute('data-pq-step')) < 0 ? -1 : 1);
            return;
        }
        const again = t.closest('[data-pq-again]');
        if (again) {
            if (e.detail > 1) return;
            // The row it stood on turns back into a queued row under the pointer.
            if (e.detail) shield();
            printAgain(again.getAttribute('data-pq-again'), again);
            return;
        }
        const ch = t.closest('[data-pq-choose]');
        if (ch) { choose(ch.getAttribute('data-pq-choose'), ch, e); return; }
        if (t.closest('[data-pq-print]')) { print(e); return; }
        const clr = t.closest('[data-pq-clear]');
        if (clr) { askClear(clr); }
    }

    // The second key of a double press as the keyboard is handed to Print (focusPrint), and the
    // arrows on a row's words: up and down pick the next row, left and right step its labels.
    function onKey(e) {
        const t = e.target;
        if (!t || !t.matches) return;
        if (t.matches('[data-pq-print]')) {
            if (typeof window.fccQuietKey === 'function') window.fccQuietKey(e, S.quietUntil);
            return;
        }
        if (!t.matches('#queue-list-items [data-pq-pick]')) return;
        if (e.altKey || e.ctrlKey || e.metaKey) return;
        if (typeof window.fccShortcutsUp === 'function' && window.fccShortcutsUp()) return;
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            const picks = Array.from(document.querySelectorAll('#queue-list-items [data-pq-pick]'));
            const next = picks[picks.indexOf(t) + (e.key === 'ArrowDown' ? 1 : -1)];
            e.preventDefault();
            if (next) pick(next.getAttribute('data-pq-pick'), { focus: true, keep: true });
        } else if ((e.key === 'ArrowLeft' || e.key === 'ArrowRight') && S.picked === t.getAttribute('data-pq-pick')) {
            e.preventDefault();
            stepBy(e.key === 'ArrowRight' ? 1 : -1);
        }
    }

    // --- What came under a press by itself -------------------------------------------------
    //
    // The window changes while a finger is on its way to it: a print job ends and its line shrinks,
    // another device's job lands on top, a row's mark shows, the printer's line grows when its helper
    // goes silent. On a phone the whole window moves with it, its box being as tall as what it holds.
    // Before each such drawing the window notes where its controls stand (noteSpots). A press that
    // starts under SLID_MS after one (`window.fccSlidMs` when a number: the tests'), on a control
    // that didn't lie at that spot then, does nothing; nor does one beside the window where the window
    // was, which would close it. What a person's own press changes at once is no such drawing. (The
    // review of 70d.1: only the list was guarded, so as a job ended a tap meant for Multi-spool…
    // printed, and one job's Cancel cancelled another; and a tick that made the tape line wrap ate
    // the next tick.)
    const PRESSED = 'button, input, select, label';
    const slidMs = () => (typeof window.fccSlidMs === 'number' ? window.fccSlidMs : SLID_MS);
    let spots = [];             // [{at, box, ctls: [[control, its box]]}], the last SLID_MS's
    let noted = false;          // once a frame: what was on the screen before it
    let theirs = false;         // a person's press or key is being handled
    let scrolledAt = -Infinity; // the person moved the rows themselves

    function noteSpots() {
        if (!S.shown || theirs || noted || !(slidMs() > 0)) return;
        const box = q('.modal-content');
        if (!box || typeof window.requestAnimationFrame !== 'function') return;
        noted = true;
        window.requestAnimationFrame(() => { noted = false; });
        const at = Date.now();
        spots = spots.filter((s) => at - s.at < slidMs()).concat([{ at, box: box.getBoundingClientRect(),
            ctls: Array.from(box.querySelectorAll(PRESSED), (el) => [el, el.getBoundingClientRect()]) }]);
    }

    // What a control is, to know it again once it is drawn again: its row or its print job, and
    // what it does there (a job's Cancel and its "It didn't print" are two).
    function controlName(el) {
        const row = el.closest('[data-queue-key]');
        const job = el.closest('[data-lj-id]');
        const does = job ? [el.getAttribute('data-lj-act'), el.getAttribute('data-lj-ask'), el.textContent].join('|')
            : (row && ctlOf(el, row)) || el.id || (el.htmlFor ? `for ${el.htmlFor}` : '')
                || Array.from(el.attributes, (x) => x.name).filter((x) => x.startsWith('data-')).join(' ') || el.textContent;
        return [row && row.getAttribute('data-queue-key'), job && job.getAttribute('data-lj-id'), does].join('\u0001');
    }

    function cameByItself(e) {
        const now = Date.now();
        const before = spots.filter((s) => now - s.at < slidMs() && s.at > scrolledAt);
        if (!before.length || !e.target || !e.target.closest) return false;
        const here = (r) => e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
        if (e.target === modal()) return before.some((s) => here(s.box));
        const el = e.target.closest(PRESSED);
        if (!el) return false;
        const name = controlName(el);
        return before.some((s) => {
            const was = s.ctls.find(([c]) => controlName(c) === name);
            return !was || !here(was[1]);
        });
    }

    function guardSpots(m) {
        let deaf = false;
        let idle = null;
        ['pointerdown', 'click', 'change', 'input', 'keydown', 'keyup'].forEach((type) => document.addEventListener(type, () => {
            if (!S.open) return;
            theirs = true;
            clearTimeout(idle);
            idle = setTimeout(() => { theirs = false; }, 0);
        }, true));
        ['wheel', 'touchmove'].forEach((type) => m.addEventListener(type, () => { scrolledAt = Date.now(); }, { capture: true, passive: true }));
        m.addEventListener('pointerdown', (e) => { deaf = !(e.button > 0) && cameByItself(e); }, true);
        // The press's mousedown too: a dropdown opens at it, and Bootstrap hears one beside its window.
        ['mousedown', 'click'].forEach((type) => m.addEventListener(type, (e) => {
            if (!deaf || (type === 'click' && !e.detail)) return;       // a key's click is no press of the pointer
            if (type === 'click') deaf = false;
            e.preventDefault();
            e.stopImmediatePropagation();
        }, true));
    }

    function wire() {
        const m = modal();
        if (!m || m._pqWired) return;
        m._pqWired = true;
        guardSpots(m);
        m.addEventListener('change', onChange);
        m.addEventListener('click', onClick);
        m.addEventListener('keydown', onKey);
        // A scan's letters typed on the Printer or Look dropdown never move it (the Label
        // Backlog's guard, shared: inv_core.js); a change they made waits until judged.
        if (typeof window.fccGuardDropdowns === 'function') window.fccGuardDropdowns(m, SELECT_NAMES, applySelect);
    }

    // --- Its life -------------------------------------------------------------------------

    function reset() {
        S.off.clear();
        S.wasHeld = new Set();
        S.picked = null;
        S.step = 0;
        S.printer = null;
        S.look = null;
        S.busy = false;
        S.cache.clear();
        S.lookNow = null;
        S.keySeq.clear();
        S.drawing.clear();
        S.undrawn.clear();
        S.retrying.clear();
        S.askedDraw = false;
        S.cantDraw = false;
        clearTimeout(S.againTimer);
        S.againTimer = null;
        S.drawSeq += 1;
        S.drawError = '';
        S.drawFailed = '';
        S.done.clear();
        S.lastItems = new Map(items().map((i) => [keyOf(i), i]));
        S.again.clear();
        S.againOut.clear();
        S.placeOf = {};
        S.quietUntil = 0;
        S.printPressAt = 0;
        S.openedAt = null;
        S.awaitRead = true;
        S.order = '';
        S.rowsHtml.clear();
        S.wasNarrow = narrow();
        const pane = q('[data-pq-preview]');
        if (pane) { pane.innerHTML = ''; pane._pqHtml = ''; }
        const pvHead = q('[data-pq-pvhead]');
        if (pvHead) { pvHead.innerHTML = ''; pvHead._pqHtml = ''; }
        const look = q('[data-pq-look]');
        if (look) look.value = S.lookSeen || 'r';
        say('');
    }

    if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
        document.addEventListener('show.bs.modal', (e) => {
            if (!e || !e.target || e.target.id !== 'queueModal') return;
            ensureStyle();
            if (J() && typeof J().ensureStyle === 'function') J().ensureStyle();
            wire();
            reset();
            S.open = true;
            S.shown = false;
            spots = [];
            render();
            paintPrinter();
            refresh(true);
        });
        // Once it is fully shown the list is drawn with what the page knows: an answer that
        // came while it faded in (a set's view, read as it opens) is drawn now (Group 70c).
        document.addEventListener('shown.bs.modal', (e) => {
            if (!e || !e.target || e.target.id !== 'queueModal' || !S.open) return;
            render();
            S.shown = true;
            // Over another window (a place's 🛒 Open the queue opens it over the location window)
            // that window's focus trap has just pulled the keyboard back to its first control, which
            // this one covers.
            const on = document.activeElement;
            const under = on && on.closest ? on.closest('.modal') : null;
            if (under && under !== modal()) focus(modal());
            // Bootstrap has just put the keyboard on the window itself: its labels are drawn by now as
            // a rule, so Print takes it here (the review of 70d.1: it was handed over only when FCC
            // was slower than the window's fade, and an Enter did nothing otherwise).
            focusPrint();
        });
        document.addEventListener('hidden.bs.modal', (e) => {
            if (!e || !e.target || e.target.id !== 'queueModal') return;
            S.open = false;
            S.shown = false;
            spots = [];
            clearTimeout(S.drawTimer);
            clearTimeout(S.againTimer);
            S.drawSeq += 1;
        });
        document.addEventListener('fcc:label-jobs-updated', () => { if (S.open) render(); });
        // Each read of the print jobs: the printer's state, and FCC's clock as the window opened
        // (at the first good read after it did).
        document.addEventListener('fcc:label-jobs-read', () => {
            if (!S.open) return;
            const j = J();
            let first = false;
            if (j && S.awaitRead && !j.readFailed() && j.printers() !== null) {
                S.awaitRead = false;
                S.openedAt = typeof j.serverNow === 'function' ? j.serverNow() : null;
                first = true;
            }
            paintPrinter();
            render();
            // The page's first look at the printers can come after the labels are drawn: Print was
            // off for want of one, so it takes the keyboard now (at the opening's read only).
            if (first) focusPrint();
        });
        let resizeTimer = null;
        if (typeof window.addEventListener === 'function') {
            window.addEventListener('resize', () => {
                clearTimeout(resizeTimer);
                resizeTimer = setTimeout(() => {
                    if (!S.open) return;
                    if (narrow() !== S.wasNarrow) { S.wasNarrow = narrow(); S.order = ''; }
                    render();
                }, 150);
            });
        }
    }

    // The rows' arrow keys, in the ⌨️ list and under the window's help.
    if (typeof window.registerShortcut === 'function') {
        window.registerShortcut({
            id: 'print-queue-rows', scope: 'Print Queue', keys: ['↑', '↓'],
            description: 'On a row: the row above or below, its labels in the preview.'
        });
        window.registerShortcut({
            id: 'print-queue-steps', scope: 'Print Queue', keys: ['←', '→'],
            description: "On a row: its label before or after, in the preview."
        });
    }

    window.fccPrintQueue = {
        isOpen: () => S.open,
        redraw: () => {
            if (!S.open) return;
            // FCC couldn't draw labels at all: a change to the queue asks once more.
            if (S.cantDraw) { S.cantDraw = false; S.undrawn.clear(); }
            render();
            refreshSoon();
        },
        pictureOf,
        pick: (key) => { if (S.open) pick(String(key), { keep: true }); },
        // The rows drawn ticked (📄 Export writes these), and the ones a print job holds.
        tickedKeys: () => tickedKeys(),
        heldKeys: () => Array.from(heldKeys()),
        // Before something of the window changes by itself (the print jobs' lines: inv_label_print.js).
        noteSpots,
        // Where the keyboard goes when what it was on is gone.
        park: () => park(),
        parkAfter,
    };

    // --- Styles -------------------------------------------------------------------------------

    const CSS = `
#queueModal .fcc-pq-dialog { max-width:min(72rem, 96vw); }
#queueModal .modal-content { height:min(50rem, 94vh); }
#queueModal .modal-header .modal-title { flex:1 1 auto; }
#queueModal .modal-body { display:flex; flex-direction:column; gap:.55rem; min-height:0; overflow-x:hidden; overflow-y:auto;
    padding:.85rem 1rem; }
#queueModal #queue-label-jobs { flex:0 0 auto; max-height:min(32vh, 16rem); overflow-y:auto; margin:0; }
#queueModal .fcc-pq-controls { flex:0 0 auto; display:flex; flex-direction:column; gap:.4rem; }
#queueModal .fcc-pq-line { display:flex; flex-wrap:wrap; align-items:center; gap:.4rem 1.1rem; }
#queueModal .fcc-pq-sub { color:#fff; font-size:var(--fcc-fs-row); flex:0 1 auto; min-width:0; }
#queueModal .fcc-pq-opt { display:flex; align-items:center; gap:.4rem; margin:0; color:#fff;
    font-size:var(--fcc-fs-row); }
#queueModal .fcc-pq-opt select { width:auto; min-width:9rem; max-width:16rem; background-color:#2b2b2b; color:#fff;
    border-color:#666; }
/* The printer's line, always there (Derek, 2026-12-23: "knowing if its available is useful"), beside
   the last setting while it fits. */
#queueModal .fcc-pq-state { flex:0 1 auto; min-width:0; font-size:var(--fcc-fs-small); color:#ddd; }
#queueModal .fcc-pq-state[hidden], #queueModal .fcc-pq-notice[hidden] { display:none; }
#queueModal .fcc-pq-state[data-tone="ok"] { color:#75b798; }
#queueModal .fcc-pq-state[data-tone="warn"] { color:#ffda6a; }
#queueModal .fcc-pq-notice { flex:0 0 auto; padding:6px 10px; border-radius:6px; background:#4a3200; color:#ffd27a;
    border:1px solid #ffb74d; font-weight:bold; font-size:var(--fcc-fs-row); overflow-wrap:anywhere; }
#queueModal .fcc-pq-notice[data-tone="busy"] { background:#10303a; color:#bdefff; border-color:#0dcaf0; }
/* The list and the preview take what is left, each scrolling in itself, and never less than
   this: on a window too short for that (a phone held sideways, three print jobs on a short
   laptop at Extra Large) the whole body scrolls. */
#queueModal .fcc-pq-panes { flex:1 1 auto; min-height:10.5rem; display:grid; gap:1rem;
    grid-template-columns:minmax(0, 1.05fr) minmax(0, 1fr); }
#queueModal .fcc-pq-listpane { display:flex; flex-direction:column; min-height:0; }
#queueModal .fcc-pq-panes[data-empty] { grid-template-columns:minmax(0, 1fr); }
#queueModal .fcc-pq-panes[data-empty] > :last-child, #queueModal .fcc-pq-panes[data-empty] #queue-list-items { display:none; }
#queueModal .fcc-pq-listhead { display:flex; align-items:center; justify-content:space-between; gap:.5rem;
    color:#fff; font-weight:700; font-size:var(--fcc-fs-row); margin:0 0 .35rem; }
#queueModal .fcc-pq-all { display:inline-flex; align-items:center; gap:.4rem; margin:0; font-weight:600; cursor:pointer; }
#queueModal .fcc-pq-all[hidden] { display:none; }
#queueModal .fcc-pq-all .form-check-input { margin:0; float:none; width:1.15em; height:1.15em; }
#queueModal #queue-empty-msg { color:#9eeaf9; font-size:var(--fcc-fs-row); }
#queueModal #queue-list-items { flex:0 1 auto; min-height:0; overflow-y:auto; margin:0; }
#queueModal .fcc-pq-group { list-style:none; padding:.3rem .75rem; background:#2b3035; color:#e9ecef; font-weight:700;
    font-size:var(--fcc-fs-small); border-bottom:1px solid #495057; }
#queueModal .fcc-queue-row { display:block; background:#212529; color:#fff; border-color:#495057; padding:.5rem .6rem;
    --fcc-q-step:1.5rem; }
#queueModal .fcc-queue-row[data-pq-picked] { box-shadow:inset 4px 0 0 #6edff6; background:#25323b; }
#queueModal .fcc-pq-row-main { display:flex; flex-wrap:wrap; align-items:flex-start; gap:.3rem .6rem; }
#queueModal .fcc-pq-tick { margin:.3rem 0 0; float:none; width:1.2em; height:1.2em; flex:0 0 auto; cursor:pointer; }
#queueModal .fcc-pq-tick[aria-disabled="true"] { cursor:not-allowed; opacity:.4; }
#queueModal .fcc-pq-tick-gap { width:1.2em; flex:0 0 auto; }
#queueModal .fcc-pq-col { flex:1 1 12rem; min-width:0; }
#queueModal .fcc-pq-pick { display:block; width:100%; text-align:left; background:none; border:0; padding:.1rem .15rem;
    color:inherit; border-radius:4px; font-size:var(--fcc-fs-row); }
#queueModal .fcc-pq-pick:focus-visible { outline:3px solid #ffda6a; outline-offset:1px; }
#queueModal .fcc-pq-line2 { display:block; margin:.1rem 0 0 var(--fcc-q-step); color:#ced4da; font-size:var(--fcc-fs-small); }
#queueModal .fcc-pq-sum { color:#6edff6; font-weight:700; }
#queueModal .fcc-pq-wait { color:#ced4da; }
#queueModal .fcc-pq-warn { color:#ffda6a; }
/* ❌ in FCC's readable red on dark (#ff6b6b), as in a place's window: the app-wide outline red is
   3.86:1 on the picked row. */
#queueModal .fcc-queue-row .btn-outline-danger { color:#ff6b6b; border-color:#ff6b6b; }
#queueModal .fcc-queue-row .btn-outline-danger:hover { color:#212529; background:#ff6b6b; border-color:#ff6b6b; }
/* A row that prints nothing: its words dimmed, its line saying why. */
#queueModal .fcc-queue-row[data-pq-nothing] .fcc-queue-text,
#queueModal .fcc-queue-row[data-pq-nothing] .text-info,
#queueModal .fcc-queue-row[data-pq-nothing] .fcc-q-id,
#queueModal .fcc-queue-row[data-pq-nothing] .fcc-q-w,
#queueModal .fcc-queue-row[data-pq-nothing] .fcc-q-sub { color:#adb5bd !important; }
#queueModal .fcc-queue-swatch { display:inline-flex; flex-shrink:0; width:var(--fcc-q-step); }
#queueModal .fcc-q-btnrow { display:flex; flex-wrap:wrap; align-items:center; justify-content:flex-end; gap:.4rem;
    margin:0 0 0 auto; flex:0 0 auto; }
/* A queued label's copies, its − and + (Group 70b.6). */
#queueModal .fcc-queue-copies { gap:4px; }
#queueModal .fcc-queue-copy { min-width:2.2rem; font-weight:700; line-height:1.1; }
#queueModal .fcc-queue-copy[aria-disabled="true"] { opacity:.65; cursor:default; }
#queueModal .fcc-queue-copy[aria-disabled="true"]:hover { background:transparent; color:#f8f9fa; }
#queueModal .fcc-queue-copy-n { min-width:2.4rem; text-align:center; color:#fff; font-weight:700;
    font-size:var(--fcc-fs-row); }
@media (pointer: coarse) {
    #queueModal .fcc-queue-copy { min-width:44px; min-height:44px; }
}
/* Group 70b.7: a queued label a print job holds says so ("🖨️ printing: 1 of 3"); a row whose
   label printed stays, ✓ printed, with ↻ Print again. */
#queueModal .fcc-queue-mark { display:block; margin:.15rem 0 0 calc(var(--fcc-q-step) + .15rem);
    font-size:var(--fcc-fs-label); font-weight:700; color:#9eeaf9; white-space:normal; overflow-wrap:break-word; }
#queueModal .fcc-queue-mark[data-tone="wait"] { color:#ced4da; }
#queueModal .fcc-queue-mark[data-tone="ask"] { color:#ffda6a; }
#queueModal .fcc-queue-mark[data-tone="done"] { color:#75b798; }
#queueModal .fcc-queue-row[data-queue-done] .fcc-queue-text,
#queueModal .fcc-queue-row[data-queue-done] .text-info { color:#adb5bd !important; }
#queueModal .fcc-queue-row[data-queue-done] .fcc-queue-swatch { opacity:.5; }
/* Group 70c: a place reads as its ID with its name under it on a desktop (T), "ID — name",
   wrapped, on a phone (W). */
#queueModal .fcc-q-words { display:flex; align-items:flex-start; min-width:0; }
#queueModal .fcc-q-words .fcc-queue-text { min-width:0; white-space:normal; overflow-wrap:anywhere; }
#queueModal .fcc-q-pin { display:inline-block; width:var(--fcc-q-step); flex-shrink:0; }
#queueModal .fcc-q-t { display:flex; flex-direction:column; min-width:0; }
#queueModal .fcc-q-w { display:none; }
#queueModal .fcc-q-id { color:#fff; font-weight:700; }
#queueModal .fcc-q-sub { color:#ced4da; font-size:var(--fcc-fs-small); }
@media (max-width: 575.98px) {
    #queueModal .fcc-q-t { display:none; }
    #queueModal .fcc-q-w { display:inline; }
}
/* The preview: one whole label at a time, exactly as it prints (Derek's answer 1). */
#queueModal .fcc-pq-preview { flex:0 1 auto; min-height:0; overflow-y:auto; display:flex; flex-direction:column; gap:.45rem;
    border:1px solid #495057; border-radius:6px; padding:.75rem; background:#1b1e21; }
#queueModal .fcc-pq-preview[hidden] { display:none; }
#queueModal .fcc-pq-pvpane > .fcc-pq-listhead > span { min-width:0; overflow-wrap:anywhere; }
#queueModal .fcc-pq-pvpane { display:flex; flex-direction:column; min-height:0; }
#queueModal .fcc-pq-pvpane[hidden] { display:none; }
#queueModal .fcc-pq-pic { margin:0; padding:.6rem; background:#fff; border-radius:6px; display:flex; justify-content:center; }
#queueModal .fcc-pq-pic img { display:block; max-width:100%; height:auto; }
#queueModal .fcc-pq-pic-zero img { opacity:.35; }
#queueModal .fcc-pq-cap { display:flex; flex-wrap:wrap; align-items:baseline; gap:.15rem .9rem; color:#fff; }
#queueModal .fcc-pq-cap-id { font-weight:700; font-size:var(--fcc-fs-row); }
#queueModal .fcc-pq-cap-mm, #queueModal .fcc-pq-cap-n { color:#ced4da; font-size:var(--fcc-fs-small); font-weight:700; }
#queueModal .fcc-pq-cap-one { color:#dee2e6; font-size:var(--fcc-fs-small); }
#queueModal .fcc-pq-cap-name { color:#ced4da; font-size:var(--fcc-fs-small); text-wrap:balance; }
#queueModal .fcc-pq-steps { display:flex; align-items:center; justify-content:center; gap:.75rem; }
#queueModal .fcc-pq-steps .btn { min-width:2.4rem; font-weight:700; }
#queueModal .fcc-pq-steps .btn[aria-disabled="true"] { opacity:.65; cursor:default; }
#queueModal .fcc-pq-step-n { color:#fff; font-size:var(--fcc-fs-row); }
#queueModal .fcc-pq-pv-hint { color:#ced4da; font-size:var(--fcc-fs-small); text-align:center; }
#queueModal .fcc-pq-pv-note { color:#ffda6a; font-size:var(--fcc-fs-small); }
#queueModal .fcc-pq-pv-wait, #queueModal .fcc-pq-pv-empty { color:#ddd; font-size:var(--fcc-fs-row); }
#queueModal .fcc-pq-pv-gone { color:#ffda6a; font-size:var(--fcc-fs-row); padding:6px 8px; border:1px dashed #ffb74d;
    border-radius:6px; }
#queueModal .fcc-pq-inline { margin:.5rem 0 .15rem; display:flex; flex-direction:column; gap:.4rem; }
/* The foot. */
#queueModal .fcc-pq-foot { display:flex; flex-wrap:wrap; align-items:center; gap:.5rem; justify-content:flex-start; }
#queueModal .fcc-pq-foot > * { margin:0; }
#queueModal .fcc-pq-grow { flex:1 1 auto; }
#queueModal .fcc-pq-csv { display:flex; align-items:center; gap:.6rem; padding:.2rem .6rem .2rem .2rem;
    border:1px solid #6c757d; border-radius:.5rem; }
#queueModal .fcc-pq-over { display:flex; align-items:center; gap:.35rem; color:#fff; font-size:var(--fcc-fs-small); padding-left:0; }
#queueModal .fcc-pq-over .form-check-input { margin:0; float:none; }
#queueModal [data-pq-print][aria-disabled="true"] { opacity:.65; cursor:default; }
/* A phone: one column, the body scrolling between the title and the foot (Bootstrap's
   scrollable dialog), so Print stays in reach and the print jobs open at the top. */
@media (max-width: 767.98px) {
    #queueModal .modal-content { height:auto; }
    #queueModal .fcc-pq-panes { display:block; flex:0 0 auto; min-height:0; }
    #queueModal .fcc-pq-sub { flex:1 1 100%; }
    #queueModal #queue-list-items, #queueModal #queue-label-jobs { max-height:none; overflow:visible; }
    #queueModal .fcc-pq-grow { display:none; }
    /* Each dropdown a row of its own, taking what its name leaves, or a line of its own under a
       name that leaves too little: "Add the label to this queue" was cut (Derek, 2026-12-23). */
    #queueModal .fcc-pq-opt { flex:1 1 100%; min-width:0; flex-wrap:wrap; }
    #queueModal .fcc-pq-opt select { flex:1 1 auto; min-width:0; max-width:none; }
    /* A printed row has no tick: its colour dot takes the edge, ↻ Print again a line of its own. */
    #queueModal .fcc-pq-tick-gap { display:none; }
    #queueModal .fcc-queue-row[data-queue-done] .fcc-pq-col { flex-basis:100%; }
    /* The foot's rows use the whole width: Clear and the CSV frame, then Multi-spool… beside a
       wide Print (never laid out around the floating 🔎, which moves: Derek, 2026-12-23). */
    #queueModal .fcc-pq-foot { justify-content:space-between; }
    #queueModal .fcc-pq-multi { order:1; }
    #queueModal .fcc-pq-foot [data-pq-print] { order:2; flex:1 1 auto; }
}
`;

    function ensureStyle() {
        if (typeof document === 'undefined' || document.getElementById(STYLE_ID) || !document.head) return;
        const st = document.createElement('style');
        st.id = STYLE_ID;
        st.textContent = CSS;
        document.head.appendChild(st);
    }
})();
