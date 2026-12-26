/* Group 71.5 — 🎨 Location badge colors (⚙️ Settings, #config-type-colors; Derek, 2026-12-26:
 * "maybe these colors should be customizable in settings, maybe?").
 *
 * A row for each kind of location the person has (GET /api/type_badges), drawn as its badge
 * reads in the Locations list (window.typeBadgeHtml, inv_core.js), with Change color… and, once
 * a color was picked, Back to the default. The toolheads share one row. A pick applies at once
 * and for every browser (POST /api/type_badges); the lists then draw it from their rows
 * (/api/locations' TypeColor).
 *
 * Change color… is a button that opens the browser's own color box, on one hidden color input
 * kept outside the rows: a scan typed while the keyboard is on the button still reaches the scan
 * accumulator (which skips every input), and a list drawn again under an open color box doesn't
 * close it. The row's badge follows the color as it is chosen; closing the box saves it.
 *
 * Every name it reads of another module (fetchT, fetchLocations, typeBadgeHtml, showToast) is
 * read when the code runs, never while this file loads.
 */
(function () {
    'use strict';
    if (typeof window === 'undefined' || typeof document === 'undefined') return;

    const esc = (s) => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
        .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    const toast = (msg, tone, ms) => { if (typeof window.showToast === 'function') window.showToast(msg, tone, ms); };
    const $box = () => document.getElementById('config-type-colors');

    let _kinds = null;           // the kinds as FCC last answered them
    let _readSeq = 0;
    let _readFailed = null;      // the words of the last read that failed, else null
    let _open = null;            // the color box: {kind, color}, `color` null until one is chosen
    const _out = new Map();      // kind → {color: the pick on its way, again: {color} made meanwhile, or null}

    const _kind = (name) => (_kinds || []).find((k) => k.kind === name) || null;
    const _words = (k) => (window.isToolheadType(k.kind) ? 'toolhead' : k.kind);
    // The color a kind has: the pick still on its way, else FCC's (null: its default).
    const _has = (k) => { const o = _out.get(k.kind); return (o ? (o.again || o) : k).color || null; };
    // What its row shows: the color being chosen for it, else the one it has.
    const _shown = (k) => (_open && _open.kind === k.kind && _open.color) || _has(k);
    const _fill = (k, color) => window.typeBadgeLook(k.types[0], color).fill;

    const INTRO = '<div class="fcc-tc-note">Each kind of location has its own badge color, in the Locations list and in a '
        + 'location\'s own window. A color you pick here applies at once, in every browser, with no Save needed. The words on a '
        + 'badge turn light or dark to suit its color.</div>';
    const FOOT = '<div class="fcc-tc-note fcc-tc-foot">Unassigned and Unknown keep their own look.</div>';

    const _badges = (k) => k.types.map((t) => window.typeBadgeHtml(t, _shown(k))).join(' ');
    const _rowHtml = (k) => `<div class="fcc-tc-kind" data-tc-kind="${esc(k.kind)}">
            <div class="fcc-tc-words">
                <span data-tc-badges>${_badges(k)}</span>
                <span class="fcc-tc-count">${k.count === 1 ? '1 location' : `${k.count} locations`}</span>
                <div class="fcc-tc-said" data-tc-said role="status" hidden></div>
            </div>
            <div class="fcc-tc-do">
                ${k.color ? `<button type="button" class="btn btn-sm btn-outline-light" data-tc-reset
                    aria-label="${esc(`Back to the default color for ${_words(k)} badges`)}">Back to the default</button>` : ''}
                <button type="button" class="btn btn-sm btn-outline-info" data-tc-pick
                    aria-label="${esc(`Change the color of ${_words(k)} badges`)}"><span class="fcc-tc-swatch" data-tc-swatch
                    style="background:${_fill(k, _shown(k))}"></span>Change color…</button>
            </div>
        </div>`;
    const _row = (kind) => Array.from(document.querySelectorAll('#config-type-colors [data-tc-kind]'))
        .find((r) => r.dataset.tcKind === kind) || null;

    // The list drawn again from what FCC last answered. The keyboard stays on the same row's
    // button (its Change color… when the button it was on is gone), and `say` puts words under
    // a row.
    function _paint(say) {
        const box = $box();
        if (!box) return;
        let list = box.querySelector('[data-tc-list]');
        if (!list) {
            box.innerHTML = '<div data-tc-list></div>'
                + '<input type="color" class="fcc-tc-input" data-tc-input tabindex="-1" aria-hidden="true">';
            list = box.querySelector('[data-tc-list]');
        }
        const was = list.contains(document.activeElement) ? document.activeElement : null;
        const wasRow = was && was.closest('[data-tc-kind]');
        const held = was && { kind: wasRow && wasRow.dataset.tcKind, reset: was.hasAttribute('data-tc-reset') };
        if (_readFailed && !_kinds) {
            list.innerHTML = `<div class="fcc-tc-unread" role="status">⚠️ ${esc(_readFailed)}</div>
                <button type="button" class="btn btn-sm btn-outline-info mt-2" data-tc-retry>↻ Try again</button>`;
        } else if (!_kinds) {
            list.innerHTML = '<div class="fcc-tc-note">Loading…</div>';
        } else {
            const stale = _readFailed ? `<div class="fcc-tc-unread" role="status">⚠️ ${esc(_readFailed)} The list shows what FCC said last.
                <button type="button" class="btn btn-sm btn-outline-info ms-1" data-tc-retry>↻ Try again</button></div>` : '';
            list.innerHTML = INTRO + stale + (_kinds.map(_rowHtml).join('') || '<div class="fcc-tc-note">No locations yet.</div>') + FOOT;
        }
        const line = say && _row(say.kind) && _row(say.kind).querySelector('[data-tc-said]');
        if (line) {
            line.textContent = say.text;
            line.hidden = false;
            if (say.tone) line.dataset.tone = say.tone;
        }
        if (!held) return;
        const row = held.kind && _row(held.kind);
        const same = held.kind ? row && row.querySelector(held.reset ? '[data-tc-reset]' : '[data-tc-pick]')
            : list.querySelector('[data-tc-retry]');
        if (same) { try { same.focus({ preventScroll: true }); } catch (_) { /* noop */ } return; }
        // Handed to another button, so a double press's second key presses nothing there.
        const next = (row || list).querySelector('[data-tc-pick]');
        if (next) window.fccFocusQuietly(next);
    }

    async function _ask(opts) {
        try {
            const res = await window.fetchT('/api/type_badges', opts || {}, 15000);
            return { answered: true, data: await res.json().catch(() => null) };
        } catch (_) {
            return { answered: false, data: null };
        }
    }

    async function _refresh(say) {
        const seq = ++_readSeq;
        const { answered, data } = await _ask();
        if (seq !== _readSeq) return;
        if (data && data.success === true && Array.isArray(data.kinds)) {
            _kinds = data.kinds;
            _readFailed = null;
        } else {
            _readFailed = data && typeof data.msg === 'string' ? data.msg
                : (answered ? "FCC's answer couldn't be read, so the colors can't be shown."
                    : "FCC didn't answer, so the colors can't be shown.");
        }
        _paint(say);
    }

    window.renderTypeColors = () => {
        _open = null;
        _paint();
        _refresh();
    };

    // A pick (null: the default back). One change on its way per kind; one made meanwhile goes
    // once that one has landed, if it still differs from what FCC then has.
    async function _save(kind, color) {
        if (_out.has(kind)) { _out.get(kind).again = { color }; return; }
        const k = _kind(kind);
        if (!k || _has(k) === color) return;
        _out.set(kind, { color, again: null });
        const { answered, data } = await _ask({
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ kind, color }),
        });
        const again = _out.get(kind).again;
        _out.delete(kind);
        if (data && data.success === true) {
            _readSeq += 1;       // newer than any read still on its way
            if (Array.isArray(data.kinds)) { _kinds = data.kinds; _readFailed = null; } else k.color = color;
            const said = color ? 'Saved.' : 'Back to its default.';
            _paint({ kind, text: typeof data.msg === 'string' ? `${said} ${data.msg}` : said, tone: Array.isArray(data.kinds) ? '' : 'warn' });
            if (window.fetchLocations) window.fetchLocations();
        } else if (data && typeof data.msg === 'string') {
            _paint({ kind, text: data.msg, tone: 'warn' });
            toast(data.msg, 'warning', 7000);
        } else {
            const text = (answered ? "FCC's answer couldn't be read" : "FCC didn't answer")
                + ", so the page can't tell whether that was saved. The list shows what FCC has.";
            toast(text, 'warning', 7000);
            await _refresh({ kind, text, tone: 'warn' });
        }
        if (again) _save(kind, again.color);     // nothing goes when FCC has that color now
    }

    // --- the browser's color box ------------------------------------------------------------

    const _choose = (btn, k) => {
        _take();
        const input = $box().querySelector('[data-tc-input]');
        const at = btn.getBoundingClientRect(), box = $box().getBoundingClientRect();
        // Under the button, so the color box opens there.
        input.style.left = `${at.left - box.left}px`;
        input.style.top = `${at.top - box.top}px`;
        input.style.width = `${at.width}px`;
        input.style.height = `${at.height}px`;
        input.value = _fill(k, _has(k));
        _open = { kind: k.kind, color: null };
        input.click();
    };
    // The badge as it will look, while a color is being chosen. The color the kind has already
    // is no pick: its badge is drawn as it is.
    const _follow = (value) => {
        const k = _open && _kind(_open.kind);
        const row = k && _row(k.kind);
        if (!row) return;
        _open.color = value === _fill(k, _has(k)) ? null : value;
        row.querySelector('[data-tc-badges]').innerHTML = _badges(k);
        row.querySelector('[data-tc-swatch]').style.background = value;
    };

    // The color chosen is saved: as its box closes, or as another row's opens, whichever the
    // browser says first.
    const _take = () => {
        if (!_open || !_open.color) return;
        const { kind, color } = _open;
        _open = null;
        _save(kind, color);
    };

    document.addEventListener('input', (e) => {
        if (e.target.matches && e.target.matches('[data-tc-input]')) _follow(e.target.value);
    });
    document.addEventListener('change', (e) => {
        if (!e.target.matches || !e.target.matches('[data-tc-input]')) return;
        _follow(e.target.value);
        _take();
    });
    document.addEventListener('click', (e) => {
        const btn = e.target.closest ? e.target.closest('#config-type-colors button') : null;
        if (!btn) return;
        if (btn.hasAttribute('data-tc-retry')) { _paint(); _refresh(); return; }
        const k = _kind(btn.closest('[data-tc-kind]').dataset.tcKind);
        if (!k) return;
        if (btn.hasAttribute('data-tc-reset')) _save(k.kind, null); else _choose(btn, k);
    });

    // --- the look ---------------------------------------------------------------------------

    const CSS = `
#config-type-colors { position:relative; }
#config-type-colors .fcc-tc-note { color:#ced4da; font-size:var(--fcc-fs-small); margin:0 0 .5rem; }
#config-type-colors .fcc-tc-foot { color:#adb5bd; margin:.5rem 0 0; padding-top:.35rem; border-top:1px solid #6c757d; }
#config-type-colors .fcc-tc-kind { display:flex; justify-content:space-between; align-items:center; gap:.35rem 1rem;
    flex-wrap:wrap; padding:.35rem 0; border-top:1px solid #6c757d; }
#config-type-colors .fcc-tc-words { flex:1 1 12rem; min-width:0; }
#config-type-colors .fcc-tc-words .badge { white-space:normal; overflow-wrap:anywhere; text-align:left; margin:.1rem 0; }
#config-type-colors .fcc-tc-count { color:#ced4da; font-size:var(--fcc-fs-small); margin-left:.4rem; white-space:nowrap; }
#config-type-colors .fcc-tc-said { color:#75b798; font-size:var(--fcc-fs-small); margin-top:.15rem; }
#config-type-colors .fcc-tc-said[data-tone="warn"], #config-type-colors .fcc-tc-unread { color:#ffda6a; font-size:var(--fcc-fs-small); }
#config-type-colors .fcc-tc-unread { margin:0 0 .5rem; }
#config-type-colors .fcc-tc-do { display:flex; flex-wrap:wrap; justify-content:flex-end; gap:.5rem; margin-left:auto; }
#config-type-colors .fcc-tc-swatch { display:inline-block; width:1rem; height:1rem; margin-right:.4rem; vertical-align:-.15rem;
    border:1px solid #ced4da; border-radius:3px; }
#config-type-colors .fcc-tc-input { position:absolute; opacity:0; pointer-events:none; padding:0; border:0; }
`;
    if (!document.getElementById('fcc-type-colors-style')) {
        const st = document.createElement('style');
        st.id = 'fcc-type-colors-style';
        st.textContent = CSS;
        (document.head || document.documentElement).appendChild(st);
    }
})();
