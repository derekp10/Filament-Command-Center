/* Group 70c — 📍 Location Label Sets (Derek, 2026-12-19).
 *
 * A queued location is a label set (label_sets.py): its own label, its slots, the locations
 * inside it with theirs, and the places it sits in, each with its own count, which 🛒 Queue
 * changes (inv_queue.js). This module draws where a person decides what a set starts at, and
 * the location window's second print button:
 *
 * 1. ⚙️ Settings → 📍 Location Label Sets (#config-label-sets; window.renderLabelSetKinds,
 *    which openConfigModal calls): the kinds of the person's locations as a small tree, each
 *    kind under the kind most of its locations sit in (Derek's (a2)), each with how many there
 *    are, what they sit in and a few of their IDs, and its dropdown, Print (×1) or Leave out
 *    (×0); the slots on a line of their own, "Slots (part of Dryer Boxes)". A pick applies at
 *    once (POST /api/label_sets/kinds) and says so under its row. A scan never picks one
 *    (text_size.js's rule): a typed character moves no dropdown here, while the arrow keys,
 *    Home / End and Page Up / Down still pick, and the scan accumulator still reads the scan.
 * 2. The same list over Edit Location (window.openLabelSetKinds), from its "📍 Every kind's
 *    setting…" button: a mountOverlay hosted by the editor.
 * 3. Edit Location's "📍 In a label set" (Derek's L1): the location's own choice (Follow its
 *    kind, saying what its kind does / Print this one (×1) / Leave this one out (×0)), and a
 *    second dropdown for its slots when it has them; saved with the location
 *    (window.labelSetEditorValues, read by saveLocation: `label_set` and `label_set_slots`,
 *    kept in the row's extra). Its dropdowns are the location editor's, judged by that
 *    editor's key guard (inv_loc_mgr.js): a scan's letters are put back at its Enter.
 * 4. The location window's 🖨️ Print its label set (N) (window.refreshLocationSetButton,
 *    which openManage calls): shown only when something sits inside the location, N how many
 *    labels its set starts at (GET /api/label_sets/preview, the server's one rule).
 *
 * Every name it reads of another module (fetchT, mountOverlay, fccKeepWhole, showToast) is
 * read when the code runs, never while this file loads.
 */
(function () {
    'use strict';
    if (typeof window === 'undefined' || typeof document === 'undefined') return;

    const NO_TYPE = '(no type)';            // label_sets.NO_TYPE: a row with no Type
    const esc = (s) => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
        .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    const whole = (html) => (typeof window.fccKeepWhole === 'function' ? window.fccKeepWhole(html) : html);
    const toast = (msg, tone, ms) => { if (typeof window.showToast === 'function') window.showToast(msg, tone, ms); };
    const cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
    const plural = (k, n) => {
        if (k === NO_TYPE) return n === 1 ? 'location with no type' : 'locations with no type';
        if (n === 1) return k;
        if (/Shelf$/.test(k)) return `${k.slice(0, -1)}ves`;
        if (/[^aeiou]y$/i.test(k)) return `${k.slice(0, -1)}ies`;
        if (/(s|x|ch|sh|z)$/i.test(k)) return `${k}es`;
        return `${k}s`;
    };
    const one = (k) => (k === NO_TYPE ? 'a location with no type' : `${/^[aeiou]/i.test(k) ? 'an' : 'a'} ${k}`);
    const kindName = (k) => (k === NO_TYPE ? 'No type' : k);
    const joinWords = (parts) => (parts.length > 1
        ? `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}` : (parts[0] || ''));
    const boxWords = (k, n) => {
        const kinds = Array.isArray(k.box_kinds) ? k.box_kinds : [];
        return kinds.length === 1 ? plural(kinds[0], n) : (n === 1 ? 'location' : 'locations');
    };
    const partWords = (k) => {
        const kinds = Array.isArray(k.box_kinds) ? k.box_kinds : [];
        return kinds.length ? `part of ${joinWords(kinds.map((x) => plural(x, 2)))}` : '';
    };

    // --- the kinds list --------------------------------------------------------------------

    // "30 of yours, 22 inside other Carts, 7 inside Rooms and 1 on its own": each group in
    // as many of that kind as hold it (`parents`; an older answer has none, and counts its own).
    const whereWords = (k) => {
        if (k.slots) {
            const boxes = Array.isArray(k.boxes) ? k.boxes : [];
            return `${k.count} of yours, on ${boxes.length} ${boxWords(k, boxes.length)}`;
        }
        const inside = Array.isArray(k.inside) ? k.inside : [];
        const groups = inside.length + (k.alone ? 1 : 0);
        const parts = inside.map(([pk, c, parents]) => {
            const several = (Number.isInteger(parents) ? parents : c) > 1;
            const name = pk === k.kind ? (several ? `other ${plural(pk, 2)}` : `another ${kindName(pk)}`)
                : (several ? plural(pk, 2) : one(pk));
            return groups > 1 ? `${c} inside ${name}` : `inside ${name}`;
        });
        if (k.alone && parts.length) parts.push(`${k.alone} on ${k.alone === 1 ? 'its' : 'their'} own`);
        return `${k.count} of yours${parts.length ? `, ${joinWords(parts)}` : ''}`;
    };
    const idsWords = (k) => {
        const items = k.slots ? (k.boxes || []).map(([b, n]) => `${b} (${n})`) : (k.ids || []);
        const shown = items.slice(0, 3);
        const rest = items.length - shown.length;
        return shown.join(', ') + (rest ? ` and ${rest} more` : '');
    };
    // What a pick says once FCC has it.
    const pickedWords = (k, choice) => {
        const who = k.slots ? 'Slots' : cap(plural(k.kind, 2));
        return choice === 'leave' ? `${who} are now left out of a label set (×0).`
            : `${who} now print in a label set (×1).`;
    };

    const INTRO = '<div class="fcc-ls-intro">🖨️ Print its label set, in a location\'s window, adds the location to the print queue '
        + 'with every label under it: its slots, and the locations inside it with theirs. Each of those labels starts at what '
        + 'its kind says here. A location\'s own choice, in Edit Location, comes first, and 🛒 Queue lets you change any count '
        + 'before you print.</div>';
    const FOOT = '<div class="fcc-ls-foot-note">A kind you add later starts at Print. A pick here applies at once, with no '
        + 'Save needed.</div>';

    function _kindHtml(k, i, pfx) {
        const id = `${pfx}-${i}`;
        const name = k.slots
            ? `Slots${partWords(k) ? ` <span class="fcc-ls-part">(${esc(partWords(k))})</span>` : ''}`
            : esc(kindName(k.kind));
        const depth = Math.max(0, Number(k.depth) || 0);
        const choice = k.choice === 'leave' ? 'leave' : 'print';
        const label = k.slots ? 'Slots' : kindName(k.kind);
        return `<div class="fcc-ls-kind" data-ls-kind="${esc(k.slots ? '' : k.kind)}" data-ls-slots="${k.slots ? '1' : ''}">
            <div class="fcc-ls-words"${depth ? ` style="padding-left:calc(${depth} * var(--fcc-ls-step))"` : ''}>
                ${depth ? '<span class="fcc-ls-guide" aria-hidden="true">└</span>' : ''}
                <div class="fcc-ls-text">
                    <div class="fcc-ls-name" id="${id}-n">${name}</div>
                    <div class="fcc-ls-where">${esc(whereWords(k))}</div>
                    <div class="fcc-ls-ids">${whole(esc(idsWords(k)))}</div>
                    <div class="fcc-ls-said" data-ls-said role="status" hidden></div>
                </div>
            </div>
            <div class="fcc-ls-pick">
                <select class="form-select form-select-sm bg-dark text-white border-secondary" data-ls-select
                    data-ls-was="${choice}" aria-label="${esc(`${label}: in a label set`)}">
                    <option value="print"${choice === 'print' ? ' selected' : ''}>Print (×1)</option>
                    <option value="leave"${choice === 'leave' ? ' selected' : ''}>Leave out (×0)</option>
                </select>
            </div>
        </div>`;
    }

    let _kinds = null;           // the kinds as FCC last answered them
    let _readSeq = 0;
    let _readFailed = null;      // the words of the last read that failed, else null
    const _boxes = () => Array.from(document.querySelectorAll('[data-ls-kinds]'));
    const _rowOf = (box, kind, slots) => Array.from(box.querySelectorAll('[data-ls-kind]'))
        .find((r) => (slots ? r.dataset.lsSlots === '1' : (r.dataset.lsSlots !== '1' && r.dataset.lsKind === kind))) || null;

    // Each open list drawn again from what FCC last answered; the keyboard stays on the same
    // kind's dropdown (or the Try again button), and `say` puts a pick's words under its row.
    function _paint(say) {
        _boxes().forEach((box) => {
            const a = document.activeElement;
            const was = a && box.contains(a) ? a : null;
            const wasRow = was && was.closest ? was.closest('[data-ls-kind]') : null;
            const focus = wasRow ? { kind: wasRow.dataset.lsKind, slots: wasRow.dataset.lsSlots === '1' }
                : (was && was.hasAttribute('data-ls-retry') ? { retry: true } : null);
            const pfx = box.id === 'config-label-sets' ? 'lsc' : 'lso';
            if (_readFailed && !_kinds) {
                box.innerHTML = `<div class="fcc-ls-unread" role="status">⚠️ ${esc(_readFailed)}</div>
                    <button type="button" class="btn btn-sm btn-outline-info mt-2" data-ls-retry>↻ Try again</button>`;
            } else if (!_kinds) {
                box.innerHTML = '<div class="fcc-ls-intro">Loading…</div>';
            } else {
                const stale = _readFailed
                    ? `<div class="fcc-ls-unread" role="status">⚠️ ${esc(_readFailed)} The list shows what FCC said last.
                        <button type="button" class="btn btn-sm btn-outline-info ms-1" data-ls-retry>↻ Try again</button></div>` : '';
                box.innerHTML = INTRO + stale + (_kinds.length
                    ? `<div class="fcc-ls-list">${_kinds.map((k, i) => _kindHtml(k, i, pfx)).join('')}</div>`
                    : '<div class="fcc-ls-intro">No locations yet.</div>') + FOOT;
            }
            if (say) {
                const row = _rowOf(box, say.kind, say.slots);
                const line = row && row.querySelector('[data-ls-said]');
                if (line) {
                    line.textContent = say.text;
                    line.hidden = false;
                    if (say.tone) line.dataset.tone = say.tone; else delete line.dataset.tone;
                }
            }
            if (focus) {
                const target = focus.retry ? box.querySelector('[data-ls-retry]')
                    : (() => { const r = _rowOf(box, focus.kind, focus.slots); return r && r.querySelector('[data-ls-select]'); })();
                if (target) { try { target.focus({ preventScroll: true }); } catch (_) { /* noop */ } }
            }
        });
    }

    async function _read() {
        const seq = ++_readSeq;
        let data = null;
        let answered = false;
        try {
            const res = await window.fetchT('/api/label_sets/kinds', {}, 15000);
            answered = true;
            data = await res.json().catch(() => null);
        } catch (_) {
            data = null;
        }
        if (seq !== _readSeq) return false;
        if (data && data.success === true && Array.isArray(data.kinds)) {
            _kinds = data.kinds;
            _readFailed = null;
            return true;
        }
        _readFailed = data && typeof data.msg === 'string' ? data.msg
            : (answered ? "FCC's answer couldn't be read, so the kinds of location can't be shown."
                : "FCC didn't answer, so the kinds of location can't be shown.");
        return false;
    }

    async function _refresh(say) {
        await _read();
        _paint(say);
        _editorWords();
    }

    window.renderLabelSetKinds = () => {
        const box = document.getElementById('config-label-sets');
        if (!box) return;
        box.setAttribute('data-ls-kinds', '');
        _paint();
        _refresh();
    };

    // A pick: one change on its way per kind; a pick made while one is out is kept, and goes
    // once that one has landed, if it still differs from what FCC then has.
    const _out = new Map();      // kind (or '#slots') → {again: the later pick, or null}
    async function _pick(sel) {
        const row = sel.closest('[data-ls-kind]');
        const box = sel.closest('[data-ls-kinds]');
        if (!row || !box) return;
        const slots = row.dataset.lsSlots === '1';
        const kind = row.dataset.lsKind || '';
        const k = (_kinds || []).find((x) => (slots ? x.slots : (!x.slots && x.kind === kind))) || { kind, slots };
        const key = slots ? '#slots' : kind;
        if (_out.has(key)) { _out.get(key).again = sel.value; return; }
        const choice = sel.value === 'leave' ? 'leave' : 'print';
        if (choice === sel.dataset.lsWas) return;
        _out.set(key, { again: null });
        let data = null;
        let answered = false;
        try {
            const res = await window.fetchT('/api/label_sets/kinds', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(slots ? { slots: true, choice } : { kind, choice }),
            }, 15000);
            answered = true;
            data = await res.json().catch(() => null);
        } catch (_) {
            data = null;
        }
        const again = _out.get(key).again;
        _out.delete(key);
        if (data && data.success === true) {
            // Newer than any read still on its way, which would draw the choice from before it.
            _readSeq += 1;
            if (Array.isArray(data.kinds)) { _kinds = data.kinds; _readFailed = null; }
            const text = pickedWords(k, choice) + (typeof data.msg === 'string' && data.msg ? ` ${data.msg}` : '');
            _paint({ kind, slots, text, tone: '' });
            _editorWords();
            document.dispatchEvent(new CustomEvent('fcc:label-sets-changed', { detail: { kind, slots, choice } }));
        } else if (data && typeof data.msg === 'string') {
            _paint({ kind, slots, text: data.msg, tone: 'warn' });
            toast(data.msg, 'warning', 7000);
        } else {
            const text = (answered ? "FCC's answer couldn't be read" : "FCC didn't answer")
                + ", so the page can't tell whether that was saved. The list shows what FCC has.";
            toast(text, 'warning', 7000);
            await _refresh({ kind, slots, text, tone: 'warn' });
            return;
        }
        if (again) {
            // A pick made while this one was out: the dropdown, drawn again, shows what FCC
            // has, and the later pick is made now if it differs.
            const r = box.isConnected ? _rowOf(box, kind, slots) : null;
            const s = r && r.querySelector('[data-ls-select]');
            if (s && again !== s.dataset.lsWas) { s.value = again; _pick(s); }
        }
    }

    document.addEventListener('change', (e) => {
        const sel = e.target;
        if (sel && sel.matches && sel.matches('[data-ls-kinds] [data-ls-select]')) _pick(sel);
    });
    // A scan never picks a choice (text_size.js's rule): a scanner types into whatever has
    // the focus, and a dropdown takes each character as type-ahead. Not stopped, so the scan
    // accumulator still reads the whole scan; the arrow keys, Home / End and Page Up / Down
    // still pick.
    document.addEventListener('keydown', (e) => {
        const t = e.target;
        if (!t || !t.matches || !t.matches('[data-ls-kinds] [data-ls-select]')) return;
        if (e.ctrlKey || e.altKey || e.metaKey) return;
        if (typeof e.key === 'string' && e.key.length === 1) e.preventDefault();
    }, true);
    document.addEventListener('click', (e) => {
        const btn = e.target && e.target.closest ? e.target.closest('[data-ls-kinds] [data-ls-retry]') : null;
        if (!btn) return;
        _paint();
        _refresh();
    });

    // --- the list over Edit Location ------------------------------------------------------

    let _overlay = null;
    window.openLabelSetKinds = (opts) => {
        if (_overlay || typeof window.mountOverlay !== 'function') return;
        const host = (opts && opts.host) || null;
        const from = (opts && opts.from) || document.activeElement;
        const help = typeof window.fccCornerHelpHtml === 'function'
            ? window.fccCornerHelpHtml('fcc-label-set-kinds', 'list') : '';
        const html = `<div class="fcc-ls-panel" role="dialog" aria-modal="true" aria-labelledby="fcc-ls-title">
            <div class="fcc-ls-head">
                <span id="fcc-ls-title" class="fcc-ls-title">📍 Location Label Sets</span>
                ${help}
                <button type="button" class="btn-close btn-close-white" data-ls-close aria-label="Close"></button>
            </div>
            <div class="fcc-ls-body" id="fcc-ls-overlay-body" data-ls-kinds></div>
            <div class="fcc-ls-panel-foot">
                <button type="button" class="btn btn-sm btn-secondary" data-ls-close data-ls-done>Close</button>
            </div>
        </div>`;
        const close = () => {
            if (!_overlay) return;
            const h = _overlay;
            _overlay = null;
            h.cleanup();
            if (from && from.isConnected) { try { from.focus({ preventScroll: true }); } catch (_) { /* noop */ } }
        };
        _overlay = window.mountOverlay({
            id: 'fcc-label-set-kinds', content: html, tier: 'standard', host: host || undefined,
            initialFocus: '[data-ls-done]', onEscape: close,
        });
        _overlay.panel.querySelectorAll('[data-ls-close]').forEach((b) => b.addEventListener('click', (e) => {
            if (e.detail && typeof window.fccShieldNextPress === 'function') window.fccShieldNextPress();
            close();
        }));
        // Its host closing takes it away (mountOverlay's host cascade): forget it too.
        if (host && host.addEventListener) host.addEventListener('hidden.bs.modal', () => { _overlay = null; }, { once: true });
        _paint();
        _refresh();
    };

    // --- Edit Location's own choice -----------------------------------------------------------

    const $ = (id) => document.getElementById(id);
    // The form's Type (a typed custom type wins, as saveLocation reads it) and its slots.
    const _formKind = () => {
        const custom = $('edit-type-custom');
        const typed = custom && custom.value ? custom.value.trim() : '';
        const sel = $('edit-type');
        return typed || String((sel && sel.value) || '').trim() || NO_TYPE;
    };
    const _formSlots = () => {
        const n = parseInt(String(($('edit-max') || {}).value || '').trim(), 10);
        return Number.isFinite(n) && n > 1 ? n : 0;
    };
    const _kindChoice = (kind) => {
        if (!_kinds) return null;
        const k = _kinds.find((x) => !x.slots && x.kind === kind);
        return k ? (k.choice === 'leave' ? 'leave' : 'print') : 'print';   // a new kind starts at Print
    };
    const _slotsChoice = () => {
        if (!_kinds) return null;
        const k = _kinds.find((x) => x.slots);
        return k ? (k.choice === 'leave' ? 'leave' : 'print') : 'print';
    };
    const _followWords = (who, choice) => (choice == null ? 'Follow its kind'
        : `Follow its kind: ${who} ${choice === 'leave' ? 'are left out (×0)' : 'print (×1)'}`);

    // The words that follow the form: what its kind does, whether it has slots.
    function _editorWords() {
        const sec = $('edit-label-set');
        if (!sec) return;
        const kind = _formKind();
        const slots = _formSlots();
        const own = $('edit-label-set-own');
        if (own && own.options[0]) own.options[0].textContent = _followWords(cap(plural(kind, 2)), _kindChoice(kind));
        const wrap = $('edit-label-set-slots-wrap');
        if (wrap) wrap.hidden = !slots;
        const lab = $('edit-label-set-slots-label');
        if (lab) lab.textContent = `Its ${slots} slots`;
        const sl = $('edit-label-set-slots');
        if (sl && sl.options[0]) sl.options[0].textContent = _followWords('Slots', _slotsChoice());
        const line = $('edit-label-set-kind-line');
        if (line) {
            line.textContent = `${cap(plural(kind, 2))}${slots ? ' and Slots are' : ' are'} set in ⚙️ Settings, under `
                + '📍 Location Label Sets, for every location of that kind. 🛒 Queue can still change any count.';
        }
    }

    // openEdit / openAddModal / openAddChild: the form's own choices, from the row (none for
    // a new location), and its kind's words once FCC says them.
    window.fillLabelSetEditor = (row) => {
        const extra = row && row.extra && typeof row.extra === 'object' ? row.extra : {};
        const pickOf = (v) => (v === 'print' || v === 'leave' ? v : '');
        const own = $('edit-label-set-own');
        if (own) own.value = pickOf(extra.label_set);
        const sl = $('edit-label-set-slots');
        if (sl) sl.value = pickOf(extra.label_set_slots);
        _editorWords();
        _read().then(() => { _editorWords(); });
    };
    // saveLocation: the own choices to send ('' follows its kind); the slots' only while the
    // form shows them, so lowering Max Spools for a moment loses no choice.
    window.labelSetEditorValues = () => {
        const own = $('edit-label-set-own');
        if (!own) return {};
        const out = { label_set: own.value || '' };
        const wrap = $('edit-label-set-slots-wrap');
        const sl = $('edit-label-set-slots');
        if (sl && wrap && !wrap.hidden) out.label_set_slots = sl.value || '';
        return out;
    };
    ['change', 'input'].forEach((type) => document.addEventListener(type, (e) => {
        const t = e.target;
        if (t && (t.id === 'edit-type' || t.id === 'edit-type-custom' || t.id === 'edit-max')) _editorWords();
    }));
    document.addEventListener('click', (e) => {
        const btn = e.target && e.target.closest ? e.target.closest('#edit-label-set-kinds') : null;
        if (!btn) return;
        window.openLabelSetKinds({ host: $('locModal'), from: btn });
    });

    // --- the location window's 🖨️ Print its label set (N) -----------------------------------

    let _btnSeq = 0;
    window.refreshLocationSetButton = async (id) => {
        const btn = $('manage-print-set');
        if (!btn || id == null || id === '') return;
        const seq = ++_btnSeq;
        btn.hidden = true;
        let data = null;
        let answered = false;
        try {
            const res = await window.fetchT(`/api/label_sets/preview?id=${encodeURIComponent(id)}`, {}, 15000);
            answered = true;
            data = await res.json().catch(() => null);
        } catch (_) {
            data = null;
        }
        const shown = $('manage-loc-id');
        if (seq !== _btnSeq || !shown || String(shown.value) !== String(id)) return;
        if (data && data.success === true) {
            const n = Number(data.prints);
            btn.hidden = !(Number(data.inside) > 0);
            btn.textContent = `🖨️ Print its label set (${Number.isInteger(n) ? n : '?'})`;
            btn.title = `Adds ${id} to the print queue with everything inside it: ${data.summary || ''}. `
                + '🛒 Queue can change any count before you print.';
            return;
        }
        // FCC can't say what sits inside it just now: the button stays, with no count, so a
        // set can still be queued (its counts are FCC's to work out).
        btn.hidden = false;
        btn.textContent = '🖨️ Print its label set';
        btn.title = (data && typeof data.msg === 'string' ? data.msg
            : (answered ? "FCC's answer couldn't be read" : "FCC didn't answer") + ", so the page can't tell what sits inside it.")
            + ' A press still adds its set to the print queue.';
    };
    const _manageId = () => {
        const m = $('manageModal');
        const v = $('manage-loc-id');
        return m && m.classList.contains('show') && v && v.value ? v.value : null;
    };
    const _again = () => { const id = _manageId(); if (id) window.refreshLocationSetButton(id); };
    document.addEventListener('fcc:label-sets-changed', _again);
    document.addEventListener('inventory:locations-changed', _again);

    // --- the look ---------------------------------------------------------------------------

    const CSS = `
[data-ls-kinds] { --fcc-ls-step: 1.5rem; }
[data-ls-kinds] .fcc-ls-intro { color:#ced4da; font-size:var(--fcc-fs-small); margin:0 0 .5rem; }
[data-ls-kinds] .fcc-ls-kind { display:flex; justify-content:space-between; align-items:center; gap:1rem;
    padding:.35rem 0; border-top:1px solid #6c757d; }
[data-ls-kinds] .fcc-ls-words { display:flex; flex:1; min-width:0; }
[data-ls-kinds] .fcc-ls-text { min-width:0; }
[data-ls-kinds] .fcc-ls-name { color:#f8f9fa; font-size:var(--fcc-fs-row); font-weight:600; }
[data-ls-kinds] .fcc-ls-part { font-weight:400; color:#ced4da; }
[data-ls-kinds] .fcc-ls-where { color:#ced4da; font-size:var(--fcc-fs-small); }
[data-ls-kinds] .fcc-ls-ids { color:#adb5bd; font-size:var(--fcc-fs-small); overflow-wrap:anywhere; }
[data-ls-kinds] .fcc-ls-guide { color:#adb5bd; width:var(--fcc-ls-step); flex-shrink:0; padding-left:.2rem; }
[data-ls-kinds] .fcc-ls-pick select { min-width:10.5rem; }
[data-ls-kinds] .fcc-ls-said { color:#75b798; font-size:var(--fcc-fs-small); margin-top:.15rem; }
[data-ls-kinds] .fcc-ls-said[data-tone="warn"] { color:#ffda6a; }
[data-ls-kinds] .fcc-ls-unread { color:#ffda6a; font-size:var(--fcc-fs-small); margin:0 0 .5rem; }
[data-ls-kinds] .fcc-ls-foot-note { color:#adb5bd; font-size:var(--fcc-fs-small); margin-top:.5rem;
    padding-top:.35rem; border-top:1px solid #6c757d; }
@media (max-width: 575.98px) {
    [data-ls-kinds] .fcc-ls-kind { flex-direction:column; align-items:stretch; gap:.3rem; }
    [data-ls-kinds] .fcc-ls-pick { display:flex; justify-content:flex-end; }
}
.fcc-ls-panel { background:#181818; color:#fff; border:1px solid #6c757d; border-radius:6px; width:46rem;
    max-width:94vw; max-height:88vh; display:flex; flex-direction:column; }
.fcc-ls-head { display:flex; align-items:center; gap:.5rem; padding:.5rem .75rem; background:#1a1a1a;
    border-bottom:1px solid #6c757d; }
.fcc-ls-title { color:#6edff6; font-weight:700; flex:1; }
.fcc-ls-head .fcc-help-corner { position:static; }
.fcc-ls-body { padding:.5rem .75rem; overflow-y:auto; min-height:0; }
.fcc-ls-panel-foot { display:flex; justify-content:flex-end; padding:.5rem .75rem; border-top:1px solid #333; }
#edit-label-set .fcc-ls-ed-note { color:#ced4da; font-size:var(--fcc-fs-small); }
`;
    function _ensureStyle() {
        if (document.getElementById('fcc-label-sets-style')) return;
        const st = document.createElement('style');
        st.id = 'fcc-label-sets-style';
        st.textContent = CSS;
        (document.head || document.documentElement).appendChild(st);
    }
    _ensureStyle();

    if (typeof window.registerShortcut === 'function') {
        window.registerShortcut({
            id: 'label-set-kinds-escape', scope: 'Location Label Sets', keys: ['Esc'],
            description: 'Close the 📍 Location Label Sets list opened from Edit Location. A pick there is saved already.',
        });
    }
})();
