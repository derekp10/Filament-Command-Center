/* MODULE: ARCHIVE LOST SPOOLS (Group 69.1) — write off the spools FCC has lost, from the Unknown list */
console.log("🚀 Loaded Module: ARCHIVE LOST SPOOLS");

// window.openLostArchive({rows, place, host, opener})
//
// An audit's Done parks the spools it didn't find at ❓ Unknown, each with a note saying
// which audit lost it. A spool that is really gone took a visit to its own window to
// archive. Derek, 2026-12-09: once he has looked everywhere, he would "0 out the weight
// so it auto archives, with the expectation that I had already used that spool", and
// "Archive is meant for spools that are used up, and it's there for reference/historical
// data. putting spools in there with a filament amount on them will look like a bug".
//
// So: the Unknown view's 📦 Archive lost spools… (inv_loc_mgr.js renderList) opens this
// window, a tick list of the spools filed at Unknown itself, none ticked. 📦 Archive N…
// asks one question (window.confirmActivePrint, its yes armed against a double click and
// opening on Cancel), listing every ticked spool as a colour tile, then posts
// POST /api/unknown/archive {ids} (logic.archive_lost_spools): each spool still filed at
// Unknown is set to 0 g left and archived there, its audit note kept. The server reads
// each one again right before its write, so a spool that turned up meanwhile, one in the
// scan buffer or one archived already is left as it is and named in the answer's words,
// which this page toasts. There is no Undo: weighing a spool brings it back in stock at
// Unknown, with its note.
//
// rows:   the Unknown view's own strict read (window.lostArchiveRows keeps the spools
//         filed at Unknown itself: never a ghost, never an archived one).
// place:  the view's id ('UNKNOWN'), read again once the answer is in.
// host:   the Location window (#manageModal): this window and its question close with it.
// opener: the button it was opened from, which gets the keyboard back when it closes.
//
// Keyboard (standing order): ↑ / ↓ move the .kb-active row (wrapping, past a spool that
// can't be ticked), Space or Enter ticks it, Tab goes round the window's own controls
// (mountOverlay's trapTab: the ? and ✕, Select all, the highlighted row, 📦 Archive and
// Cancel), and Escape closes only the window on top (mountOverlay owns Escape). A scan's
// Enter is left to the scan accumulator (scripts.html), and a Space inside a scan never
// ticks (the accumulator keeps it from a checkbox). The window takes no scan: processScan
// closes it (window.closeLostArchiveForScan, the audit report's rule) and the scan goes on,
// its answer on top. While its question is up, the question holds scans (Group 40.3).
// A double press does what one did (the review checklist's lens 2): the button's pointer
// press and 📦 Archive's shield the next press, which would land in what they opened; a
// person's Enter or Space presses nothing in the window for DOUBLE_PRESS_MS after a key
// opened it or its question closed; and the button opens nothing for DOUBLE_PRESS_MS after
// the window closed (a double Enter on Cancel lands on it: the audit report's rule).
// No QR in the window: a write-off is a job for a desk, not the scanner (Claude's call 2,
// kept by Derek, 2026-12-09). The question keeps its QRs, as every question does.

(function () {
    const OVERLAY_ID = 'fcc-lost-archive';
    const QUESTION_ID = 'fcc-lost-archive-confirm';
    const STYLE_ID = 'fcc-lost-archive-style';
    // Each spool is read and written once; an outage costs two reads (logic's Undo cutoff),
    // so a long list in a slow Spoolman is the slowest case: Undo's figure.
    const ARCHIVE_TIMEOUT_MS = 120000;
    // A double press does what one press did (review checklist 2, Group 58's figure): the
    // second press of a double click or a double Enter starts under this after the first.
    const DOUBLE_PRESS_MS = 700;
    // A scanner's second read of the Cancel that closed the question (processScan's own
    // double-read window, LOC_REPEAT_MS): the review of Group 69, D3.
    const SECOND_READ_MS = 1500;
    let _current = null;       // the open window's handle
    let _closedAt = 0;         // when the last window closed: its opener takes no second press

    const esc = (v) => (typeof window.escHtml === 'function'
        ? window.escHtml(v)
        : String(v == null ? '' : v).replace(/[&<>"']/g, (c) => (
            { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
    const shield = () => { if (typeof window.fccShieldNextPress === 'function') window.fccShieldNextPress(); };

    // locations_db.names_unknown's reading: UNKNOWN in any case, quoted or not.
    const _isUnknown = (v) => String(v == null ? '' : v).replace(/"/g, '').trim().toUpperCase() === 'UNKNOWN';

    // The spools the window lists: those filed at Unknown itself. A ghost (a spool on a head
    // whose old trail said Unknown) is no lost spool, and an archived one is gone already.
    window.lostArchiveRows = (data) => (Array.isArray(data) ? data : [])
        .filter((r) => r && r.id != null && !r.is_ghost && !r.archived && _isUnknown(r.location));

    const _name = (r) => {
        const text = String(r.display == null ? '' : r.display).trim();
        return text.startsWith(`#${r.id}`) ? text : `#${r.id}${text ? ` ${text}` : ''}`;
    };
    const _hasTotal = (r) => r.capacity != null && r.capacity !== '' && Number.isFinite(Number(r.capacity));
    const _gramsText = (r) => {
        const g = r.remaining_weight;
        if (g === null || g === undefined || g === '' || !Number.isFinite(Number(g))) return 'grams left unknown';
        return `${Math.round(Number(g))} g left`;
    };
    const NO_TOTAL = "No total on record, so it can't be set to 0 g: archive it in its own window.";
    // A place id and a date stay whole on a tile's line ("SHELF-" / "2", "2026-11-" / "02" read
    // badly: the audit report's rule, fccKeepWhole's): their hyphens drawn as non-breaking
    // ones. A tile still breaks one that is longer than its line (overflow-wrap: anywhere).
    const _whole = (s) => String(s == null ? '' : s).replace(/-/g, '\u2011');
    // A spool as a colour tile (inv_core.js fccSpoolTileHtml): its name, its grams, and
    // which audit lost it, as its card's ❓ Lost badge says it (ui_builder.js unknownBadge).
    function _tileOf(r) {
        const from = r.details && r.details.lost_from;
        const lost = typeof window.auditLostWords === 'function' ? window.auditLostWords(from) : null;
        return {
            text: _name(r),
            detail: _gramsText(r),
            where: lost ? `❓ Lost: ${_whole(lost.where)}${from && from.on ? `, on ${_whole(from.on)}` : ''}` : '❓ At Unknown',
            tag: _hasTotal(r) ? '' : NO_TOTAL,
            color: r.color,
            color_direction: r.color_direction,
        };
    }

    // Own, overlay-scoped styles: the Loose spools list's look (light text on the dark
    // panel, checked by the contrast guard), named text sizes only, widths in rem.
    const P = `#${OVERLAY_ID}`;
    const CSS = `
${P} .fcc-la-panel { background:#1e1e1e; color:#fff; border:2px solid #0dcaf0; border-radius:8px;
    padding:14px 16px 10px; width:min(44rem, 94vw); height:min(40rem, 86vh); box-sizing:border-box;
    display:flex; flex-direction:column; box-shadow:0 10px 40px rgba(0,0,0,.6); font-size:1rem;
    outline:none; text-align:left; }
${P} .fcc-la-head { display:flex; align-items:center; gap:8px; flex:0 0 auto; }
${P} .fcc-la-title { font-size:1.2em; font-weight:700; color:#fff; flex:1 1 auto; min-width:0; }
${P} .fcc-la-head .fcc-help-corner { position:static; }
${P} .fcc-la-close { background:transparent; border:1px solid #777; color:#fff; border-radius:6px;
    padding:2px 10px; font-size:1em; line-height:1.4; cursor:pointer; flex:0 0 auto; }
${P} .fcc-la-close:hover, ${P} .fcc-la-close:focus-visible { border-color:#0dcaf0; outline:none; }
${P} .fcc-la-sub { color:#ddd; font-size:var(--fcc-fs-small); margin:4px 0 8px; flex:0 0 auto; }
${P} .fcc-la-all { display:flex; align-items:center; gap:10px; margin:0 0 6px; padding:4px 8px; flex:0 0 auto;
    color:#fff; font-size:var(--fcc-fs-row); font-weight:600; cursor:pointer; }
${P} .fcc-la-notice { flex:0 0 auto; margin:0 0 8px; padding:6px 10px; border-radius:6px; background:#4a3200;
    color:#ffd27a; border:1px solid #ffb74d; font-weight:bold; font-size:var(--fcc-fs-row); overflow-wrap:anywhere; }
${P} .fcc-la-notice[data-tone="busy"] { background:#10303a; color:#bdefff; border-color:#0dcaf0; }
${P} .fcc-la-notice[hidden] { display:none; }
${P} .fcc-la-body { overflow:auto; flex:1 1 auto; min-height:0; padding:3px 4px 3px 3px;
    display:flex; flex-direction:column; gap:6px; }
${P} .fcc-la-row { display:flex; align-items:center; gap:10px; margin:0; padding:3px 6px; border:2px solid transparent;
    border-radius:8px; cursor:pointer; }
${P} .fcc-la-row:hover { border-color:#555; }
${P} .fcc-la-row.kb-active { border-color:#0dcaf0; box-shadow:0 0 0 2px rgba(13,202,240,.45); }
${P} .fcc-la-row .fcc-spool-tile { flex:1 1 auto; }
${P} .fcc-la-row.is-ticked .fcc-spool-tile { border-color:#ffc107; background:#2a2410; }
${P} .fcc-la-row[data-la-blocked] { cursor:default; }
${P} .fcc-la-row input[type="checkbox"], ${P} .fcc-la-all input[type="checkbox"] { width:1.3rem; height:1.3rem;
    flex:0 0 auto; margin:0; accent-color:#ffc107; cursor:pointer; }
${P} .fcc-la-row input[type="checkbox"]:disabled { cursor:default; }
${P} .fcc-la-row input[type="checkbox"]:focus-visible, ${P} .fcc-la-all input[type="checkbox"]:focus-visible {
    outline:3px solid #0dcaf0; outline-offset:2px; }
${P} .fcc-la-btns { display:flex; gap:10px; justify-content:flex-end; flex-wrap:wrap; margin-top:10px; flex:0 0 auto; }
${P} .fcc-la-foot { color:#ccc; font-size:var(--fcc-fs-small); margin-top:8px; border-top:1px solid #333;
    padding-top:6px; flex:0 0 auto; }
/* A very short window (a phone on its side): the list keeps room for its rows. */
@media (max-height: 480px) {
    ${P} .fcc-la-sub, ${P} .fcc-la-foot { display:none; }
}
`;

    function _ensureStyle() {
        if (document.getElementById(STYLE_ID)) return;
        const st = document.createElement('style');
        st.id = STYLE_ID;
        st.textContent = CSS;
        document.head.appendChild(st);
    }

    const SUB = 'Tick the spools you have looked for everywhere. FCC asks before it changes anything: '
        + 'each spool ticked is then written off as used up (0 g left) and archived, still at ❓ Unknown with its note.';
    const FOOT = '↑ ↓ move · Space or Enter ticks · Tab reaches the buttons · Esc closes';

    function _rowHtml(r) {
        const ok = _hasTotal(r);
        const tile = typeof window.fccSpoolTileHtml === 'function' ? window.fccSpoolTileHtml(_tileOf(r), 'missing') : esc(_name(r));
        return `<label class="fcc-la-row" data-la-id="${esc(r.id)}"${ok ? '' : ' data-la-blocked'}>
                <input type="checkbox" class="fcc-la-chk" value="${esc(r.id)}" tabindex="-1"${ok ? '' : ' disabled'}>
                ${tile}
            </label>`;
    }

    function _windowHtml(rows) {
        const help = typeof window.fccCornerHelpHtml === 'function' ? window.fccCornerHelpHtml('fcc-lost-archive', 'window') : '';
        const can = rows.filter(_hasTotal).length;
        return `<div class="fcc-la-panel" role="dialog" aria-modal="true" aria-labelledby="fcc-la-title" tabindex="-1">
            <div class="fcc-la-head">
                <div class="fcc-la-title" id="fcc-la-title">📦 Archive lost spools</div>
                ${help}
                <button type="button" class="fcc-la-close" data-la-close aria-label="Close">✕</button>
            </div>
            <div class="fcc-la-sub">${esc(SUB)}</div>
            <label class="fcc-la-all"><input type="checkbox" data-la-all${can ? '' : ' disabled'}>
                <span data-la-all-words>Select all (${can})</span></label>
            <div class="fcc-la-notice" role="status" data-la-notice hidden></div>
            <div class="fcc-la-body" data-la-body role="group" aria-label="The spools at Unknown">
                ${rows.map(_rowHtml).join('')}
            </div>
            <div class="fcc-la-btns">
                <button type="button" class="btn btn-warning btn-sm fw-bold" data-la-go disabled>📦 Archive…</button>
                <button type="button" class="btn btn-secondary btn-sm" data-la-cancel>Cancel</button>
            </div>
            <div class="fcc-la-foot">${esc(FOOT)}</div>
        </div>`;
    }

    const _q = (handle, sel) => (handle && handle.panel ? handle.panel.querySelector(sel) : null);
    const _allRows = (handle) => (handle && handle.panel ? Array.from(handle.panel.querySelectorAll('.fcc-la-row')) : []);
    // The rows the keyboard moves between: a spool that can't be ticked takes no focus.
    const _rows = (handle) => _allRows(handle).filter((row) => !row.hasAttribute('data-la-blocked'));
    const _chk = (row) => (row ? row.querySelector('.fcc-la-chk') : null);
    const _ticked = (handle) => _rows(handle).filter((row) => _chk(row) && _chk(row).checked);

    function _highlight(handle, idx, focus = true) {
        const rows = _rows(handle);
        _allRows(handle).forEach((r) => {
            r.classList.remove('kb-active');
            const c = _chk(r);
            if (c) c.tabIndex = -1;
        });
        const row = rows[idx];
        if (!row) return;
        row.classList.add('kb-active');
        const c = _chk(row);
        if (!c) return;
        c.tabIndex = 0;        // the one row Tab stops at, or Tab could never come back to the list
        if (focus) {
            try { c.focus({ preventScroll: true }); } catch (_) { /* noop */ }
            try { row.scrollIntoView({ block: 'nearest' }); } catch (_) { /* noop */ }
        }
    }

    function _move(handle, delta) {
        const rows = _rows(handle);
        if (!rows.length) return;
        const cur = rows.findIndex((r) => r.classList.contains('kb-active'));
        const next = cur < 0 ? (delta > 0 ? 0 : rows.length - 1) : (cur + delta + rows.length) % rows.length;
        _highlight(handle, next);
    }

    // The button and Select all say what a press does now.
    function _sync(handle) {
        const rows = _rows(handle);
        const ticked = _ticked(handle);
        _allRows(handle).forEach((row) => row.classList.toggle('is-ticked', !!(_chk(row) && _chk(row).checked)));
        const go = _q(handle, '[data-la-go]');
        if (go) {
            const n = ticked.length;
            go.disabled = !!handle.busy || n === 0;
            go.textContent = n ? `📦 Archive ${n}…` : '📦 Archive…';
            go.title = n ? `Asks before it archives ${n === 1 ? 'that spool' : `those ${n} spools`}.` : 'Tick a spool first.';
        }
        const all = _q(handle, '[data-la-all]');
        if (all) {
            all.checked = rows.length > 0 && ticked.length === rows.length;
            all.indeterminate = ticked.length > 0 && ticked.length < rows.length;
            all.disabled = !!handle.busy || !rows.length;
        }
    }

    function _say(handle, text, tone) {
        const line = _q(handle, '[data-la-notice]');
        if (!line) return;
        line.textContent = text || '';
        line.hidden = !text;
        if (tone) line.dataset.tone = tone;
        else delete line.dataset.tone;
    }

    function _setBusy(handle, busy) {
        handle.busy = !!busy;
        _allRows(handle).forEach((row) => {
            const c = _chk(row);
            if (c) c.disabled = !!busy || row.hasAttribute('data-la-blocked');
        });
        _sync(handle);
    }

    function _unlisten(handle) {
        if (handle && handle._laKeys) {
            document.removeEventListener('keydown', handle._laKeys, true);
            handle._laKeys = null;
        }
        if (handle && handle._laShows) {
            document.removeEventListener('show.bs.modal', handle._laShows);
            document.removeEventListener('show.bs.offcanvas', handle._laShows);
            handle._laShows = null;
        }
    }

    // The button it was opened from, or the one the view drew since (a redraw replaces it).
    function _opener(handle) {
        const o = handle._opener;
        if (o && o.isConnected) return o;
        const list = document.getElementById('manage-contents-list');
        return list ? list.querySelector('[data-lost-archive-open]') : null;
    }

    // `opts.keepFocus`: something else takes the keyboard next (a scan's answer).
    function _close(handle, opts) {
        if (!handle || handle._laClosed) return;
        handle._laClosed = true;
        _unlisten(handle);
        if (handle._laQuestion) {
            const q = handle._laQuestion;
            handle._laQuestion = null;
            try { q.close(); } catch (_) { /* noop */ }
        }
        try { handle.cleanup(); } catch (_) { /* noop */ }
        if (_current === handle) _current = null;
        _closedAt = Date.now();
        const a = document.activeElement;
        const back = _opener(handle);
        if (!(opts && opts.keepFocus) && back && (!a || a === document.body)) {
            try { back.focus({ preventScroll: true }); } catch (_) { /* noop */ }
        }
    }

    const _refreshView = (place) => {
        if (place && typeof window.refreshManageView === 'function') {
            try { window.refreshManageView(place); } catch (_) { /* noop */ }
        }
    };

    // What the page says when FCC gave no answer it can read: the spools may be archived.
    const _unsureWords = (answered) => (answered
        ? "FCC's answer couldn't be read, so the page can't tell whether those spools were archived. The Unknown list shows the ones still there."
        : "FCC didn't answer, so the page can't tell whether those spools were archived. The Unknown list shows the ones still there.");

    async function _send(handle, rows) {
        const ids = rows.map((r) => Number(r.id)).filter((n) => Number.isFinite(n));
        if (!ids.length) return;
        _setBusy(handle, true);
        _say(handle, `Archiving ${ids.length === 1 ? `#${ids[0]}` : `${ids.length} spools`}…`, 'busy');
        let data = null;
        let answered = false;
        try {
            const res = await window.fetchT('/api/unknown/archive', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ ids }),
            }, ARCHIVE_TIMEOUT_MS);
            answered = true;
            data = await res.json().catch(() => null);
        } catch (_) {
            data = null;
        }
        const open = !handle._laClosed && handle.element && handle.element.isConnected;
        const toast = (msg, type, ms) => { if (typeof window.showToast === 'function') window.showToast(msg, type, ms); };
        if (!data || typeof data !== 'object' || typeof data.msg !== 'string') {
            const words = _unsureWords(answered);
            toast(words, 'warning', 7000);
            if (typeof window.logClientEvent === 'function') {
                window.logClientEvent(`⚠️ Archive lost spools: ${esc(words)} (${ids.map((n) => `#${n}`).join(', ')})`, 'WARNING');
            }
            if (open) _close(handle);
            _refreshView(handle._laPlace);
            return;
        }
        if (!Array.isArray(data.archived)) {
            // Refused before anything was read (an audit runs, a bulk move is armed): the
            // ticks stay, and the window says why. Its toast is under the window.
            toast(data.msg, 'warning', 7000);
            if (open) {
                _setBusy(handle, false);
                _say(handle, data.msg, 'warn');
                const go = _q(handle, '[data-la-go]');
                if (go && !go.disabled) { try { go.focus({ preventScroll: true }); } catch (_) { /* noop */ } }
            }
            return;
        }
        const clean = data.success === true && !(Array.isArray(data.stayed) && data.stayed.length);
        toast(data.msg, clean ? 'success' : 'warning', clean ? 4000 : 7000);
        if (open) _close(handle);
        _refreshView(handle._laPlace);
    }

    function _ask(handle) {
        if (!handle || handle.busy || handle._laQuestion || typeof window.confirmActivePrint !== 'function') return;
        const byId = new Map(handle._laRows.map((r) => [String(r.id), r]));
        const rows = _ticked(handle).map((row) => byId.get(String(row.dataset.laId))).filter(Boolean);
        if (!rows.length) return;
        const one = rows.length === 1;
        const host = handle._laHost || null;
        const asked = window.confirmActivePrint({
            title: one ? `Archive #${rows[0].id} as used up?` : `Archive ${rows.length} lost spools as used up?`,
            msg: one
                ? 'It is written off as used up: set to 0 g left and archived, still at ❓ Unknown with its note, so it leaves this list. '
                  + 'The Activity Log names the grams it had. If it turns up, weigh it first, then scan where it goes.'
                : 'Each is written off as used up: set to 0 g left and archived, still at ❓ Unknown with its note, so they leave this list. '
                  + 'The Activity Log names the grams each had. If one turns up, weigh it first, then scan where it goes.',
            sections: [{
                heading: `To archive at 0 g (${rows.length})`,
                tiles: true,
                tone: 'missing',
                lines: rows.map(_tileOf),
            }],
            printing: true,
            ids: { overlay: 'fcc-lost-archive-confirm' },
            host,
            loadLabel: one ? 'Archive it' : 'Archive them',
            loadVerb: one ? 'archives it' : 'archives them',
            loadCaption: 'Scan to Archive',
            onConfirm: () => {
                handle._laQuestion = null;
                // The question goes from under the pointer: the second press of that
                // double click reaches nothing in the window behind it.
                shield();
                _send(handle, rows);
            },
            onCancel: (info) => {
                if (handle._laQuestion === asked) handle._laQuestion = null;
                // A scanner reads its QR twice: the second read of this Cancel, the
                // question gone, would close the window and every tick with it.
                handle._laCancelledAt = Date.now();
                // The keyboard goes back to 📦 Archive: the second Enter of a double Enter
                // on the question's Cancel lands there, and would ask again.
                handle._keyQuietUntil = Date.now() + DOUBLE_PRESS_MS;
                if (handle._laClosed || (info && info.superseded)) return;
                shield();
                const go = _q(handle, '[data-la-go]');
                if (go && !go.disabled) { try { go.focus({ preventScroll: true }); } catch (_) { /* noop */ } }
            },
        });
        handle._laQuestion = asked;
    }

    function _onKey(handle, e) {
        if (!handle.element || !handle.element.isConnected) { _unlisten(handle); return; }
        // Something over the window owns the keys: its question, the help, a picker.
        if (typeof window.isTopOverlay === 'function' && !window.isTopOverlay(handle.element)) return;
        if (typeof window.fccShortcutsUp === 'function' && window.fccShortcutsUp()) return;
        if (e.ctrlKey || e.altKey || e.metaKey) return;
        // The window took the keyboard as a key opened it, or as its question closed: the
        // second press of a double Enter or Space on the button that did it lands here, on
        // the first spool's tick or on 📦 Archive, which asks again. For a moment a person's
        // Enter and Space press nothing in the window (a Space presses on its keyup, which a
        // keydown whose default is prevented leaves alone). A scan's keys are the scan
        // accumulator's, as ever.
        if ((e.key === 'Enter' || e.key === ' ') && Date.now() < (handle._keyQuietUntil || 0)
            && e.target && handle.panel.contains(e.target)) {
            const scan = e.key === 'Enter'
                ? (typeof window.enterIsAScan === 'function' && window.enterIsAScan())
                : (typeof window.scanIsArriving === 'function' && window.scanIsArriving());
            if (!scan) {
                e.preventDefault();
                if (e.key === 'Enter') e.stopImmediatePropagation();
                return;
            }
        }
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            if (handle.busy || !_rows(handle).length) return;
            e.preventDefault();
            e.stopImmediatePropagation();
            _move(handle, e.key === 'ArrowDown' ? 1 : -1);
            return;
        }
        if (e.key !== 'Enter') return;
        // A scanner's Enter belongs to the scan accumulator (scripts.html).
        if (typeof window.enterIsAScan === 'function' && window.enterIsAScan()) {
            e.preventDefault();
            return;
        }
        // A person's Enter on a row ticks it, as Space does. On a button the browser
        // presses it (the accumulator lets a person's Enter through there).
        const t = e.target;
        if (!(t && t.classList && t.classList.contains('fcc-la-chk') && handle.panel.contains(t))) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        if (typeof window.clearScanBuffer === 'function') window.clearScanBuffer();
        if (e.repeat || handle.busy || t.disabled) return;
        if (typeof window.personMayPress === 'function' && !window.personMayPress(e, t)) return;
        t.click();
    }

    // processScan, below its stale-QR guards: the window takes no scan. It goes, and the scan
    // goes on, its answer on top. Never while its question is up: the question holds scans.
    // A scanner's second read of the Cancel that closed the question (its own QR, or a bare
    // CMD:CANCEL, read within 1.5 s; `at` is when it was read) keeps the window and its ticks,
    // said on its line: 'kept' tells processScan to drop the read (the review of Group 69, D3;
    // the audit report's rule for a second read of CMD:DONE).
    window.closeLostArchiveForScan = (upper, at) => {
        if (!_current || _current._laQuestion) return false;
        if (/CMD:CANCEL(:\S+)?$/.test(String(upper || ''))
            && (at || Date.now()) - (_current._laCancelledAt || 0) < SECOND_READ_MS) {
            _say(_current, 'Ignored a second read of Cancel: the window stays open, its ticks kept.');
            return 'kept';
        }
        _close(_current, { keepFocus: true });
        return false;
    };

    window.openLostArchive = function (opts) {
        if (typeof window.mountOverlay !== 'function') return null;
        const o = opts || {};
        const rows = window.lostArchiveRows(o.rows);
        if (!rows.length) return null;
        // A window that just closed gave the keyboard back to its opener: the second press
        // of a double Enter on its Cancel or ✕ lands there, and opens nothing.
        if (Date.now() - _closedAt < DOUBLE_PRESS_MS) return null;
        _ensureStyle();
        if (_current) _close(_current, { keepFocus: true });   // opening again replaces it
        const openedAt = Date.now();
        const handle = window.mountOverlay({
            id: 'fcc-lost-archive',
            tier: 'standard',
            content: _windowHtml(rows),
            host: o.host || undefined,
            trapTab: true,
            // Not the second click of a double click on the button that opened it.
            onBackdropClick: () => { if (Date.now() - openedAt >= 400) { shield(); _close(handle); } },
            onEscape: () => _close(handle),
        });
        _current = handle;
        handle._laRows = rows;
        handle._laPlace = o.place || 'UNKNOWN';
        handle._laHost = o.host || null;
        // It opens over its button. `byKey`: a key pressed it, so the window's first keys
        // wait a moment (_onKey); a pointer pressed it, so the second press of that double
        // click reaches nothing in the window (a row's tick, Select all, ✕ or Cancel).
        if (o.byKey === true) handle._keyQuietUntil = Date.now() + DOUBLE_PRESS_MS;
        else if (o.byKey === false) shield();
        handle._opener = o.opener || (document.activeElement && document.activeElement !== document.body ? document.activeElement : null);
        handle.panel.addEventListener('click', (e) => {
            if (e.target.closest('[data-la-close], [data-la-cancel]')) {
                if (e.detail) shield();          // a pointer's press: what lay behind gets no second press
                _close(handle);
                return;
            }
            if (e.target.closest('[data-la-go]')) {
                // The question opens over the window, and its Cancel takes a click at once:
                // the second press of a double click here reaches nothing in it.
                if (e.detail) shield();
                _ask(handle);
                return;
            }
            // A row pressed is the highlighted one, its tick taking the keyboard, so the
            // arrows and Space go on from there.
            const row = e.target.closest('.fcc-la-row');
            if (row && !row.hasAttribute('data-la-blocked')) {
                const idx = _rows(handle).indexOf(row);
                if (idx >= 0) _highlight(handle, idx);
            }
        });
        handle.panel.addEventListener('change', (e) => {
            const t = e.target;
            if (t && t.matches && t.matches('[data-la-all]')) {
                _rows(handle).forEach((row) => { const c = _chk(row); if (c && !c.disabled) c.checked = t.checked; });
            }
            _sync(handle);
        });
        handle._laKeys = (e) => _onKey(handle, e);
        document.addEventListener('keydown', handle._laKeys, true);
        // A window opened meanwhile sits under this one, where nobody can see it: this one
        // gives way (the Loose spools list's rule).
        handle._laShows = () => _close(handle, { keepFocus: true });
        document.addEventListener('show.bs.modal', handle._laShows);
        document.addEventListener('show.bs.offcanvas', handle._laShows);
        _sync(handle);
        if (_rows(handle).length) _highlight(handle, 0);
        else {
            _say(handle, "None of these spools has a total on record, so none can be set to 0 g. Archive each in its own window.", 'warn');
            try { handle.panel.focus({ preventScroll: true }); } catch (_) { /* noop */ }
        }
        return handle;
    };

    if (typeof window.registerShortcut === 'function') {
        window.registerShortcut({
            id: 'lost-archive-arrows', scope: 'Archive Lost Spools', keys: ['↑', '↓'],
            description: 'Move between the spools in 📦 Archive lost spools (the Unknown list). Wraps at the ends.'
        });
        window.registerShortcut({
            id: 'lost-archive-tick', scope: 'Archive Lost Spools', keys: ['Space', 'Enter'],
            description: 'Tick or untick the highlighted spool.'
        });
        window.registerShortcut({
            id: 'lost-archive-escape', scope: 'Archive Lost Spools', keys: ['Esc'],
            description: 'Close the window. Nothing is archived until you answer its question.'
        });
    }
})();
