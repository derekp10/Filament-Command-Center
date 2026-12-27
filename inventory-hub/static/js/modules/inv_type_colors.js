/* Group 71.5 — 🎨 Location badge colors (⚙️ Settings, #config-type-colors; Derek, 2026-12-26:
 * "maybe these colors should be customizable in settings, maybe?").
 *
 * A row for each kind of location the person has (GET /api/type_badges), drawn as its badge
 * reads in the Locations list (window.typeBadgeHtml, inv_core.js), with Change color… and, once
 * a color was picked, Back to the default. The toolheads share one row. A pick is saved at once,
 * for every browser (POST /api/type_badges); the lists then draw it from their rows
 * (/api/locations' TypeColor).
 *
 * Change color… is a button that opens the browser's own color box, on one hidden color input
 * kept outside the rows: a scan typed while the keyboard is on the button still reaches the scan
 * accumulator (which skips every input). The row's badge follows the color as it is chosen;
 * closing the box saves it. The keys typed in the open box never reach the page, its Enter's
 * release aside: the next Enter (a double press's, or a scanner's that ends with CR LF) presses
 * nothing, or the box opened again and took the next scan too.
 *
 * The rows are drawn once and then changed in place, and none moves by itself: the press on
 * another row's Change color… is what closes the open color box, so a save's answer can come
 * between that press and its release. So a row says how its save went in two words with room kept
 * for them (the toast says why it failed), and the notice of a list that couldn't be read is
 * under the rows.
 *
 * Every name it reads of another module (fetchT, fetchLocations, typeBadgeHtml, showToast, the
 * press helpers) is read when the code runs, never while this file loads.
 */
(function () {
    'use strict';
    if (typeof window === 'undefined' || typeof document === 'undefined') return;

    const esc = (s) => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
        .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    const toast = (msg, tone, ms) => { if (typeof window.showToast === 'function') window.showToast(msg, tone, ms); };
    const $box = () => document.getElementById('config-type-colors');
    const $in = (at) => $box().querySelector(at);

    let _kinds = null;           // the kinds as FCC last answered them
    let _drawn = '';             // the kinds the rows on the page are for
    let _readSeq = 0;
    let _reading = false;
    let _readFailed = null;      // the words of the last read that failed, else null
    let _open = null;            // the color box: {kind, from: the color it opened on, color: the one chosen, or null}
    const _out = new Map();      // kind → {color: the pick on its way, again: {color} made meanwhile, or null}
    const _saved = new Map();    // kind → {color, at: the last read sent before it was saved}

    const _kind = (name) => (_kinds || []).find((k) => k.kind === name) || null;
    const _words = (k) => (window.isToolheadType(k.kind) ? 'toolhead' : k.kind);
    // The color a kind has: the pick still on its way, else FCC's (null: its default).
    const _has = (k) => { const o = _out.get(k.kind); return (o ? (o.again || o) : k).color || null; };
    // What its row shows: the color being chosen for it, else the one it has.
    const _shown = (k) => (_open && _open.kind === k.kind && _open.color) || _has(k);
    const _fill = (k, color) => window.typeBadgeLook(k.types[0], color).fill;

    const FRAME = `<div class="fcc-tc-note">Each kind of location has its own badge color, in the Locations list and in a
            location's own window. A color you pick here is saved at once, for every browser, with no Save needed. The words
            on a badge turn light or dark to suit its color.</div>
        <div data-tc-rows><div class="fcc-tc-note">Loading…</div></div>
        <div class="fcc-tc-unread" data-tc-unread hidden><span role="status" data-tc-why></span>
            <button type="button" class="btn btn-sm btn-outline-info" data-tc-retry></button></div>
        <div class="fcc-tc-note fcc-tc-foot">Unassigned, Unknown and locations only Spoolman has keep their own look.</div>
        <div class="fcc-tc-over"><input type="color" class="fcc-tc-input" data-tc-input tabindex="-1" aria-hidden="true"></div>`;
    const _rowHtml = (k) => `<div class="fcc-tc-kind" data-tc-kind="${esc(k.kind)}">
            <div class="fcc-tc-words"><span data-tc-badges></span> <span class="fcc-tc-count" data-tc-count></span>
                <span class="fcc-tc-said" data-tc-said role="status"></span></div>
            <div class="fcc-tc-do">
                <button type="button" class="btn btn-sm btn-outline-light" data-tc-reset data-off
                    aria-label="${esc(`Back to the default color for ${_words(k)} badges`)}">Back to the default</button>
                <button type="button" class="btn btn-sm btn-outline-info" data-tc-pick
                    aria-label="${esc(`Change color of ${_words(k)} badges`)}"><span class="fcc-tc-swatch"
                    data-tc-swatch></span>Change color…</button>
            </div>
        </div>`;
    const _row = (kind) => Array.from($box().querySelectorAll('[data-tc-kind]')).find((r) => r.dataset.tcKind === kind) || null;

    // One row as its kind is now.
    function _dress(k) {
        const row = _row(k.kind), $ = (at) => row.querySelector(at), color = _shown(k);
        $('[data-tc-badges]').innerHTML = k.types.map((t) => window.typeBadgeHtml(t, color)).join(' ');
        $('[data-tc-count]').textContent = k.count === 1 ? '1 location' : `${k.count} locations`;
        $('[data-tc-swatch]').style.background = _fill(k, color);
        const reset = $('[data-tc-reset]');
        // Handed to the other button, where the second key of a double press does nothing.
        if (!k.color && document.activeElement === reset) window.fccFocusQuietly($('[data-tc-pick]'));
        reset.toggleAttribute('data-off', !k.color);
    }

    // How a kind's last save went, on its row; none takes the words away. Two words at most: the
    // row keeps room for them.
    function _say(kind, text) {
        const row = _row(kind), line = row && row.querySelector('[data-tc-said]');
        if (!line) return;
        line.textContent = text || '';
        line.toggleAttribute('data-bad', !!text && text !== 'Saved.');
    }

    function _paint() {
        if (!$box()) return;
        if (!$in('[data-tc-rows]')) { $box().innerHTML = FRAME; _drawn = ''; }
        const unread = $in('[data-tc-unread]'), retry = $in('[data-tc-retry]'), rows = $in('[data-tc-rows]');
        const had = document.activeElement;
        unread.hidden = !_readFailed;
        const why = _readFailed ? `⚠️ ${_readFailed}` : '';
        if ($in('[data-tc-why]').textContent !== why) $in('[data-tc-why]').textContent = why;
        retry.textContent = _reading ? '↻ Trying…' : '↻ Try again';
        rows.hidden = !_kinds && !!_readFailed;
        const now = _kinds && JSON.stringify(_kinds.map((k) => [k.kind, k.types]));
        if (now && now !== _drawn) {
            const at = rows.contains(had) && { kind: had.closest('[data-tc-kind]').dataset.tcKind, reset: had.hasAttribute('data-tc-reset') };
            rows.innerHTML = _kinds.map(_rowHtml).join('') || '<div class="fcc-tc-note">No locations yet.</div>';
            _drawn = now;
            _kinds.forEach(_dress);
            const row = at && _row(at.kind);
            if (row) row.querySelector(at.reset && _kind(at.kind).color ? '[data-tc-reset]' : '[data-tc-pick]').focus({ preventScroll: true });
        } else {
            (_kinds || []).forEach(_dress);
        }
        // Try again went with its notice.
        if (had === retry && unread.hidden && $in('[data-tc-pick]')) window.fccFocusQuietly($in('[data-tc-pick]'));
    }

    async function _ask(opts) {
        try {
            const res = await window.fetchT('/api/type_badges', opts || {}, 15000);
            return { answered: true, data: await res.json().catch(() => null) };
        } catch (_) {
            return { answered: false, data: null };
        }
    }

    // Reads the kinds again; true when the rows show what FCC has now.
    async function _refresh() {
        const seq = ++_readSeq;
        _reading = true;
        _paint();
        const { answered, data } = await _ask();
        if (seq !== _readSeq) return false;
        _reading = false;
        const read = !!data && data.success === true && Array.isArray(data.kinds);
        if (read) {
            // A color saved since this read was sent may not be in it.
            data.kinds.forEach((k) => { const s = _saved.get(k.kind); if (s && s.at >= seq) k.color = s.color; });
            _kinds = data.kinds;
            _readFailed = null;
        } else {
            _readFailed = (data && typeof data.msg === 'string' ? data.msg
                : (answered ? "FCC's answer couldn't be read" : "FCC didn't answer") + (_kinds ? '.' : ", so the colors can't be shown."))
                + (_kinds ? ' The list shows what FCC said last.' : '');
        }
        _paint();
        return read;
    }

    window.renderTypeColors = () => {
        if (!$box()) return;
        _open = null;
        (_kinds || []).forEach((k) => _say(k.kind, ''));
        _refresh();
    };

    // A pick (null: the default back). One change on its way per kind; one made meanwhile goes
    // once that one is over, if it still differs from what FCC then has.
    async function _save(kind, color) {
        if (_out.has(kind)) { _out.get(kind).again = { color }; _paint(); return; }
        const k = _kind(kind);       // none: its last location went meanwhile
        if (!k || _has(k) === color) { _paint(); return; }
        const mine = { color, again: null };
        _out.set(kind, mine);
        _paint();
        _say(kind, '');
        const { answered, data } = await _ask({
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ kind, color }),
        });
        const refused = !!data && data.success !== true && typeof data.msg === 'string';
        let said = 'Saved.', why = '';
        if (data && data.success === true) {
            _saved.set(kind, { color, at: _readSeq });
            if (_kind(kind)) _kind(kind).color = color;
        } else if (refused) {
            [said, why] = ['Not saved.', data.msg];
        } else {
            // What FCC has now says whether it was.
            const lost = answered ? "FCC's answer couldn't be read" : "FCC didn't answer", what = `the ${_words(k)} badge color`;
            const read = await _refresh(), now = _kind(kind);
            if (!read) [said, why] = ['No answer.', `${lost}, so the page can't tell whether ${what} was saved.`];
            else if ((now ? now.color : null) !== color) [said, why] = ['Not saved.', `${lost}, and ${what} isn't saved. Try again in a moment.`];
        }
        _out.delete(kind);
        _paint();
        _say(kind, _open && _open.kind === kind ? '' : said);
        if (why) toast(why, 'warning', 7000);
        if (!refused && window.fetchLocations) window.fetchLocations();
        if (mine.again) _save(kind, mine.again.color);     // nothing goes when FCC has that color now
    }

    // --- the browser's color box ------------------------------------------------------------

    const _choose = (btn, k) => {
        _take();
        const input = $in('[data-tc-input]');
        const at = btn.getBoundingClientRect(), box = $box().getBoundingClientRect();
        // Under the button, so the color box opens there.
        input.style.left = `${at.left - box.left}px`;
        input.style.top = `${at.top - box.top}px`;
        input.style.width = `${at.width}px`;
        input.style.height = `${at.height}px`;
        input.value = _fill(k, _has(k));
        _open = { kind: k.kind, from: input.value, color: null };
        _say(k.kind, '');
        _enter = false;         // one that opens the box is let go inside it
        input.click();
    };
    // The badge as it will look, while a color is being chosen. The color the box opened on is
    // no pick: an Escape puts it back, and the browser says no more of that box.
    const _follow = (value) => {
        const k = _open && _kind(_open.kind);
        if (!k) return;
        _open.color = value === _open.from ? null : value;
        _dress(k);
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
        if (btn.hasAttribute('data-tc-retry')) {
            window.fccShieldNextPress();    // it goes too, once FCC has answered
            if (!_reading) _refresh();
            return;
        }
        const k = _kind(btn.closest('[data-tc-kind]').dataset.tcKind);
        if (!k) return;
        if (!btn.hasAttribute('data-tc-reset')) { _choose(btn, k); return; }
        // A color still being chosen for this row is dropped, another row's is saved.
        if (_open && _open.kind === k.kind) _open = null; else _take();
        window.fccShieldNextPress();        // a double click's second press can slip onto Change color…, beside it
        _save(k.kind, null);
    });
    // An Enter let go here that the page never heard go down closed the color box: until 700 ms
    // later no Enter or Space presses a button of the card, so the next scan is read whole.
    let _enter = false, _quiet = 0;
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') _enter = true;
        if (Date.now() < _quiet && e.target.closest && e.target.closest('#config-type-colors')) window.fccQuietKey(e, _quiet);
    }, true);
    document.addEventListener('keyup', (e) => {
        if (e.key !== 'Enter') return;
        if (!_enter) _quiet = Date.now() + 700;
        _enter = false;
    }, true);

    // --- the look ---------------------------------------------------------------------------

    const CSS = `
#config-type-colors { position:relative; }
#config-type-colors .fcc-tc-note { color:#ced4da; font-size:var(--fcc-fs-small); margin:0 0 .5rem; }
#config-type-colors .fcc-tc-foot { color:#adb5bd; margin:.5rem 0 0; padding-top:.35rem; border-top:1px solid #6c757d; }
#config-type-colors .fcc-tc-kind { display:flex; justify-content:space-between; align-items:center; gap:.35rem 1rem;
    flex-wrap:wrap; padding:.35rem 0; border-top:1px solid #6c757d; }
#config-type-colors .fcc-tc-words { flex:1 1 12rem; min-width:0; }
#config-type-colors .fcc-tc-words .badge { white-space:normal; overflow-wrap:anywhere; text-align:left; margin:.1rem 0; }
#config-type-colors .fcc-tc-count { color:#ced4da; font-size:var(--fcc-fs-small); margin-left:.15rem; white-space:nowrap; }
#config-type-colors .fcc-tc-said { display:inline-block; min-width:4.75rem; margin-left:.35rem; color:#75b798; font-size:var(--fcc-fs-small);
    white-space:nowrap; }
#config-type-colors .fcc-tc-said[data-bad], #config-type-colors .fcc-tc-unread { color:#ffda6a; font-size:var(--fcc-fs-small); }
#config-type-colors .fcc-tc-unread { margin:.5rem 0; }
/* Where the two take a line each, Back to the default comes under Change color…, never in its place. */
#config-type-colors .fcc-tc-do { display:flex; flex-wrap:wrap-reverse; justify-content:flex-end; gap:.5rem; margin-left:auto; }
#config-type-colors [data-tc-reset][data-off] { visibility:hidden; }
@media (max-width:575.98px) {
    #config-type-colors .fcc-tc-do { flex:1 1 100%; }
    #config-type-colors [data-tc-reset][data-off] { display:none; }
}
#config-type-colors .fcc-tc-swatch { display:inline-block; width:1rem; height:1rem; margin-right:.4rem; vertical-align:-.15rem;
    border:1px solid #ced4da; border-radius:3px; }
/* It keeps the place of the last button pressed, and a card made narrower since must not grow to hold it. */
#config-type-colors .fcc-tc-over { position:absolute; inset:0; overflow:hidden; pointer-events:none; }
#config-type-colors .fcc-tc-input { position:absolute; opacity:0; pointer-events:none; padding:0; border:0; }
`;
    if (!document.getElementById('fcc-type-colors-style')) {
        const st = document.createElement('style');
        st.id = 'fcc-type-colors-style';
        st.textContent = CSS;
        (document.head || document.documentElement).appendChild(st);
    }
})();
