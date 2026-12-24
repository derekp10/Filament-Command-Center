/* Group 70d.2 (Derek, 2026-12-20, answers 5 to 8 of the print queue's redesign): a place's
   window, "📍 <ID>'s labels". Every label a place can print (its own, its slots', the places
   attached to it and theirs) is drawn as the label itself, with − ×N + under it, a parent's
   labels side by side under its line. It opens on what prints: a group says how many of its
   labels print and keeps the rest behind Show the other N / Show all N (Hide the rest folds
   them again; Show every label (N) opens them all), and a place's own label left out folds
   into its line with ＋ Add it. Only its own label, Leave these out on a group and Back to
   the defaults (N) are its quick changes. What <ID> is part of lists the places above it,
   and <ID>'s spools, folded at the end, offers the spools filed there, each spool's own
   label at ×0 until added (🏷️ Print the N that need a new label adds the flagged ones).

   Two ways: a place the print queue holds, opened from there or from the location window, shows
   FCC's counts and follows them (another browser's change, a place edited since), every change
   goes to FCC at once, a − or + as one fewer or one more of what FCC holds, and the window ends
   with Done; any other place is a plan at its defaults that queues nothing until 🖨️ Add N labels
   to the queue (or 🖨️ Print N labels now, with a label printer: the main one follows This
   Browser's Label print buttons). A place queued meanwhile from another window is refused in
   words (the server's rule). A queued place's window says so on its first line, whose 🛒 Queue
   opens the print queue window (the title bar's button is under this one). Spool labels a plan
   adds join the queue as spool rows, after the place, in the window's order. A plan knows the spool labels the queue holds already: each says so on
   its tile, stays there as it is at ×0, and starts at the queue's own count once picked (Add then
   counts, and adds, only what is more).

   It takes no scan: processScan closes it (window.closePlaceLabelsForScan) and the scan goes
   on, as the audit report's window does; a plan is quick to make again, and a live window's
   changes are FCC's already. */
(function () {
    'use strict';

    const STYLE_ID = 'fcc-place-labels-style';
    const MAX = 10;                     // FCC's most copies of one label (print_queue_store.MAX_COPIES)
    const PICS = '/api/labels/preview?scale=2&';
    const MOST_PICS = { spool: 200,     // label_sources.MAX_PREVIEW: Spoolman's list is read once for them all
        part: 24 };                     // a place's own: the first ones show while the rest are drawn
    const PIC_AGAIN_MS = 8000;          // a picture FCC couldn't draw is asked for again (the queue window's figure)
    const READ_AGAIN_MS = 3000;         // and a queued place's counts it couldn't read
    const OFF = ' aria-disabled="true"';  // a button that does nothing now, and keeps the keyboard
    const DOUBLE_PRESS_MS = 700;
    // The buttons that show and hide: the second Enter of a double press would put it back.
    const TOGGLES = ['data-pl-open', 'data-pl-every', 'data-pl-spools', 'data-pl-spopen'];

    let _w = null;                      // the window open now

    const esc = (v) => (typeof window.escHtml === 'function' ? window.escHtml(String(v == null ? '' : v))
        : String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;').replace(/'/g, '&#39;'));
    const toast = (m, t, ms) => { if (typeof window.showToast === 'function') window.showToast(m, t, ms); };
    const logLine = (words) => { if (typeof window.logClientEvent === 'function') window.logClientEvent(`⚠️ Print Queue: ${esc(words)}`, 'WARNING'); };
    const fetchT = (u, o, ms) => (typeof window.fetchT === 'function' ? window.fetchT(u, o, ms) : fetch(u, o));
    const uc = (s) => String(s == null ? '' : s).toUpperCase();
    const clamp = (n) => Math.max(0, Math.min(MAX, n | 0));

    // --- words, as label_sets.py says them -------------------------------------------------

    const kindWord = (m) => (m.kind === 'slot' ? 'Slot' : (m.type || 'Location'));
    const plural = (w, n) => {
        if (n === 1) return w;
        if (/Shelf$/.test(w)) return `${w.slice(0, -1)}ves`;
        if (/(s|x|ch|sh|z)$/.test(w)) return `${w}es`;
        return `${w}s`;
    };
    const counted = (pairs, most) => {
        const top = most || 3;
        const out = pairs.slice(0, top).map(([w, n]) => `${n} ${plural(w, n)}`);
        if (pairs.length > top) {
            const r = pairs.length - top;
            out.push(`${r} more kind${r === 1 ? '' : 's'}`);
        }
        return out;
    };
    const join = (ws) => (ws.length > 1 ? `${ws.slice(0, -1).join(', ')} and ${ws[ws.length - 1]}` : (ws[0] || ''));
    const labels = (n) => `${n} label${n === 1 ? '' : 's'}`;
    const tally = (pairs) => {        // [[word, n]] in first-seen order, words added up
        const out = [];
        pairs.forEach(([w, n]) => {
            const at = out.find((p) => p[0] === w);
            if (at) at[1] += n; else out.push([w, n]);
        });
        return out;
    };

    // --- the place's shape ------------------------------------------------------------------

    // Members come depth first (label_sets.members): each one's parent is the last place one
    // level up. Groups: the place itself, and every place attached to it that has places or
    // slots of its own; a group's labels are its own and those of its children that have none.
    function shape(ms) {
        const stack = [];
        const parent = ms.map(() => -1);
        const kids = ms.map(() => []);
        ms.forEach((m, i) => {
            const d = m.depth | 0;
            if (d > 0 && stack[d - 1] != null) {
                parent[i] = stack[d - 1];
                kids[stack[d - 1]].push(i);
            }
            if (m.kind === 'location') {
                stack[d] = i;
                stack.length = d + 1;
            }
        });
        const root = ms.findIndex((m) => m.rel === 'self' && m.kind === 'location');
        const base = root >= 0 ? (ms[root].depth | 0) : 0;
        const groups = [];
        ms.forEach((m, i) => {
            if (m.kind !== 'location' || m.rel === 'up') return;
            if (i !== root && !kids[i].length) return;
            groups.push({ at: i, depth: (m.depth | 0) - base,
                items: [i].concat(kids[i].filter((k) => !kids[k].length)) });
        });
        return {
            parent, kids, root, groups,
            ups: ms.map((m, i) => i).filter((i) => ms[i].rel === 'up'),
            places: ms.filter((m) => m.kind === 'location' && m.rel !== 'up').map((m) => m.id),
        };
    }

    // A name with its parent's name taken off its front ("Row 1" under "Wall North").
    function shortName(i) {
        const ms = _w.ms, m = ms[i];
        const p = _w.shape.parent[i];
        const name = String(m.name || '');
        const pname = p >= 0 ? String(ms[p].name || '') : '';
        return pname && name.startsWith(`${pname} `) ? name.slice(pname.length).trim() : name;
    }

    // --- counts ------------------------------------------------------------------------------

    const isSpool = (key) => String(key).startsWith('spool:');

    // A button of the window by what it does, to find it again once it is drawn again.
    const buttonSel = (b) => `button${Array.from(b.attributes).filter((x) => x.name.startsWith('data-pl-'))
        .map((x) => `[${x.name}="${CSS.escape(x.value)}"]`).join('')}`;

    function count(key) {
        if (_w.pending[key]) return _w.pending[key].n;
        if (isSpool(key)) {
            if (_w.live) return queuedCopies(key);
            // A plan only adds: one picked prints as often as the queue has it, at the least.
            const n = _w.spoolCounts[key] || 0;
            return n ? Math.max(n, queuedCopies(key)) : 0;
        }
        return _w.counts[key] || 0;
    }

    // How many of a spool's label the print queue holds already, for a plan (0 for any other label,
    // and in a queued place's window, whose counts are the queue's own). At ×0 here it stays there
    // as it is; picked, it starts at that many (the review of 70d.1: a plan never knew, so it
    // printed three where it said one, and said it added labels it didn't).
    const inQueue = (key) => (_w.live || !isSpool(key) ? 0 : queuedCopies(key));

    function queuedCopies(key) {
        const id = String(key).slice('spool:'.length);
        const it = (window.labelQueue || []).find((i) => (i.type || 'spool') === 'spool' && String(i.id) === id);
        if (!it) return 0;
        const c = Number(it.copies);
        return Number.isFinite(c) && c > 1 ? c : 1;
    }

    // A label whose tile is drawn: it prints, or it was taken to ×0 in this window with its −.
    // That one stays in its place, dimmed: folded away, it would hand the next press of − to
    // whatever came there (the next label's −, or the main button the keyboard went to).
    const drawn = (key) => count(key) > 0 || _w.kept.has(key);

    const memberTotal = () => _w.ms.reduce((s, m) => s + count(m.key), 0);
    const spoolList = () => (_w.spools && _w.spools.groups ? _w.spools.groups.flatMap((g) => g.items) : []);
    const spoolTotal = () => spoolList().reduce((s, it) => s + count(`spool:${it.id}`), 0);
    // Of the spool labels picked here, those the print queue holds already: Add adds the others.
    const alreadyIn = () => spoolList().reduce((s, it) => {
        const k = `spool:${it.id}`;
        return s + (count(k) ? inQueue(k) : 0);
    }, 0);
    // A plan's spool labels start at ×0; a queued place's window leaves them alone (one may have
    // been queued elsewhere).
    const changedFromDefaults = () => _w.ms.some((m) => count(m.key) !== (m.default | 0))
        || (!_w.live && spoolTotal() > 0);

    // --- changing counts ------------------------------------------------------------------

    // One change: {key: n}. A plan changes the window's own counts; a queued place sends each
    // change to FCC, one request at a time, its counts shown as asked until FCC's answer. A −
    // or a + (`step`) goes as one fewer or one more of what FCC holds: the count shown can be a
    // moment old, and sent whole it wrote over another browser's (the review of 70d.1).
    function setCounts(changes, step) {
        if (!_w || _w.busy || _w.gone) return;
        const keys = Object.keys(changes).filter((k) => count(k) !== clamp(changes[k]));
        if (!keys.length) return;
        if (!_w.live) {
            keys.forEach((k) => {
                const n = clamp(changes[k]);
                if (isSpool(k)) _w.spoolCounts[k] = n; else _w.counts[k] = n;
            });
            render();
            return;
        }
        const w = _w;
        const seq = ++w.seq;
        const send = {};
        keys.forEach((k) => {
            send[k] = { n: clamp(changes[k]), step: step || 0 };
            w.pending[k] = { n: send[k].n, seq };
        });
        render();
        w.chain = w.chain.then(() => sendLive(w, send)).then(() => {
            Object.keys(send).forEach((k) => { if (w.pending[k] && w.pending[k].seq === seq) delete w.pending[k]; });
            if (_w === w) render();
        });
    }

    // The window's line while it is up; once it has closed, a toast and an Activity Log line: Done
    // pressed right after a change FCC refused said it nowhere (the review of 70d.1). `said`: a
    // toast said it already.
    function tell(w, words, said) {
        if (_w === w) { w.notice = words; render(); return; }
        if (said) return;
        toast(words, 'warning', 7000);
        logLine(words);
    }

    // A label of this place in a print job: label_sets.part_key.
    const partKey = (id, member) => `part:${String(id).replace(/%/g, '%25').replace(/\|/g, '%7C')}|${member}`;
    // A label's name in a sentence: "SHELF-1-S2", "BOX-1 slot 2".
    const memberName = (w, key) => { const m = (w.ms || []).find((x) => x.key === key); return m ? nameOf(m) : String(key).replace(/^[a-z]+:/, ''); };

    async function sendLive(w, send) {
        if (typeof window.queueSend !== 'function') return;
        const at = ++w.sends;
        const entry = queuedEntry(w.id);
        const id = entry ? entry.id : w.id;           // as the queue holds it
        const list = w.spools && w.spools.groups ? w.spools.groups.flatMap((g) => g.items) : [];
        let wrong = null;                             // the last change that didn't land: its words
        const landed = [];                            // each label changed, with FCC's answer
        const ask = async (path, body, lost) => {
            const data = await window.queueSend(path, body, lost);
            if (data && data.success !== false) return data;
            // No answer: queueSend said it in a toast and the Activity Log already.
            wrong = { words: (data && data.msg) || (data ? `${w.id}'s labels weren't changed.` : lost), said: !data };
            return null;
        };
        const members = Object.keys(send).filter((k) => !isSpool(k));
        const lost = `FCC didn't answer, so ${w.id}'s labels may not have changed.`;
        if (members.length === 1 && send[members[0]].step) {
            const k = members[0];
            const name = memberName(w, k);
            const data = await ask('/api/state/queue/copies', { key: `location:${id}`, member: k, add: send[k].step }, lost);
            // (A step down that stopped at ×0 has no words of its own here.)
            if (data) landed.push({ name, key: partKey(id, k), data: Object.assign({}, data, { copies: data.count, at_least: false }) });
        } else if (members.length) {
            const counts = {};
            const names = {};
            members.forEach((k) => { counts[k] = send[k].n; names[k] = memberName(w, k); });
            const data = await ask('/api/state/queue/counts', { key: `location:${id}`, counts }, lost);
            const moved = (data && data.changed && typeof data.changed === 'object') ? data.changed : {};
            Object.keys(moved).forEach((k) => {
                if (moved[k]) landed.push({ name: names[k] || memberName(w, k), key: partKey(id, k), data: Object.assign({}, moved[k], { copies: moved[k].count }) });
            });
        }
        // The spools: those added in one request and one flag, those taken off in one, and a
        // request of its own only for a label whose count changes (the review of 70d.1: Print
        // these 24 sent 24 adds and 24 flags, each a read of Spoolman's whole spool list).
        const ups = [], downs = [], more = [];
        Object.keys(send).filter(isSpool).forEach((k) => {
            const was = queuedCopies(k);
            const n = send[k].step ? clamp(was + send[k].step) : send[k].n;
            const sid = k.slice('spool:'.length);
            if (n === was) return;
            if (!n) downs.push(k);
            else if (was) more.push({ k, sid, add: n - was });
            else {
                const it = list.find((s) => String(s.id) === sid) || {};
                const item = { id: it.id != null ? it.id : sid, type: 'spool', display: it.display || `#${sid}` };
                if (n > 1) item.copies = n;
                ups.push(item);
            }
        });
        const these = (n, one) => (n === 1 ? `${one}'s label` : `these ${n} labels`);
        if (downs.length) {
            await ask('/api/state/queue/remove', { keys: downs },
                `FCC didn't answer, so ${these(downs.length, `#${downs[0].slice('spool:'.length)}`)} may still be in the print queue.`);
        }
        if (ups.length) {
            const data = await ask('/api/state/queue/add', { items: ups },
                `FCC didn't answer, so ${these(ups.length, `#${ups[0].id}`)} may not be in the print queue.`);
            if (data && typeof window.flagQueuedLabels === 'function') window.flagQueuedLabels(ups);
            if (data && data.refused > 0) wrong = { words: `${labels(data.refused)} didn't fit in the print queue.` };
        }
        for (const s of more) {
            const data = await ask('/api/state/queue/copies', { key: s.k, add: s.add }, `FCC didn't answer, so #${s.sid}'s count may not have changed.`);
            if (data) landed.push({ name: `#${s.sid}`, key: s.k, data: Object.assign({}, data, { at_least: false }) });
        }
        if (wrong) { tell(w, wrong.words, wrong.said); return; }
        if (_w === w) w.notice = '';                  // an earlier change's words are over
        // What a print job that has these labels does with the change: a label set to ×0 while
        // Windows prints it prints all the same, and nothing said so (the review of 70d.1).
        if (landed.length && typeof window.queueChangeWords === 'function') {
            window.queueChangeWords(`${w.id}'s`, landed).then((words) => { if (words && w.sends === at) tell(w, words); });
        }
    }

    // --- drawing ------------------------------------------------------------------------------

    // A label's picture is made once and moved into each redraw, so a change never loads it again.
    // One of the place's own labels comes alone (the locations file, no Spoolman read); a spool's
    // come together, one request for all that show (askPics): each alone, 24 of them read
    // Spoolman's whole list of spools 24 times (the review of 70d.1). One that couldn't be drawn
    // says so in its place and is asked for again, by itself.
    function newPic(picKey, alt, src) {
        const w = _w;
        const img = document.createElement('img');
        img.decoding = 'async';
        img.alt = alt;
        img.addEventListener('error', () => {
            if (w.pics.get(picKey) !== img) return;
            w.pics.delete(picKey);
            picFailed(w, [picKey], '');
        });
        img.src = src;
        w.pics.set(picKey, img);
        return img;
    }

    // The pictures of the labels on screen, each in its box with what FCC says of it under it; those
    // that aren't here yet are asked for, the place's own apart from the spools' (a Spoolman that
    // doesn't answer keeps no place's label from being drawn).
    function drawPics() {
        const w = _w;
        if (!w || !w.handle) return;
        const want = { part: [], spool: [] };
        w.handle.panel.querySelectorAll('[data-pl-pic]').forEach((ph) => {
            const k = ph.getAttribute('data-pl-pic');
            const note = ph.nextElementSibling;
            if (note && note.hasAttribute('data-pl-note')) {
                const words = w.notes.get(k) || '';
                note.textContent = words ? `⚠️ ${words}` : '';
                note.hidden = !words;
            }
            const img = w.pics.get(k);
            if (img) { if (img.parentNode !== ph) ph.replaceChildren(img); return; }
            const why = w.picFailed.get(k);
            ph.innerHTML = why ? `<span class="fcc-pl-nopic">${esc(why)}</span>` : '';
            if (!why) want[isSpool(k) ? 'spool' : 'part'].push([k, ph.getAttribute('data-pl-alt') || '']);
        });
        Object.keys(want).forEach((kind) => askPics(w, kind, want[kind]));
    }

    // One request at a time of each kind: the next goes once this one's pictures are drawn.
    async function askPics(w, kind, wanted) {
        const ask = wanted.slice(0, MOST_PICS[kind]);
        if (!ask.length || w.picOut.has(kind)) return;
        w.picOut.add(kind);
        let data = null;
        try {
            const res = await fetchT(`${PICS}${ask.map(([k]) => `key=${encodeURIComponent(k)}`).join('&')}`, {}, 60000);
            data = await res.json();
        } catch (_) {
            data = null;
        }
        w.picOut.delete(kind);
        if (_w !== w) return;
        const got = new Map(((data && Array.isArray(data.labels)) ? data.labels : []).map((l) => [l && l.key, l]));
        const gone = new Set(((data && Array.isArray(data.gone)) ? data.gone : []).map((g) => g && g.key));
        const failed = [];
        ask.forEach(([k, alt]) => {
            const l = got.get(k);
            if (l && l.png) {
                newPic(k, alt, `data:image/png;base64,${l.png}`);
                w.notes.set(k, typeof window.fccLabelNote === 'function' ? window.fccLabelNote(l) : '');
            } else if (gone.has(k)) {
                w.picFailed.set(k, kind === 'spool' ? "This spool isn't in Spoolman any more." : "This label isn't in the locations file any more.");
            } else failed.push(k);
        });
        if (failed.length) picFailed(w, failed, data && typeof data.msg === 'string' ? data.msg : '');
        drawPics();
    }

    // FCC couldn't draw these: said in their place, and asked for again PIC_AGAIN_MS later
    // (`window.fccLabelDrawAgainMs` when a number: the tests') while the window is up.
    function picFailed(w, keys, why) {
        const own = String(why || '').replace(/\s*Try again in a moment\.\s*$/, '');
        keys.forEach((k) => w.picFailed.set(k, `${own || "FCC couldn't draw this label just now."} It tries again by itself.`));
        w.picAgain = w.picAgain.concat(keys);
        if (_w === w) drawPics();
        if (w.picTimer) return;
        const ms = typeof window.fccLabelDrawAgainMs === 'number' ? window.fccLabelDrawAgainMs : PIC_AGAIN_MS;
        w.picTimer = setTimeout(() => {
            w.picTimer = null;
            w.picAgain.splice(0).forEach((k) => w.picFailed.delete(k));
            if (_w === w) drawPics();
        }, ms);
    }

    const picKeyOf = (m) => partKey(_w.id, m.key);      // a label's picture, by its key as FCC draws it
    const nameOf = (m) => (m.kind === 'slot' ? `${m.id} slot ${m.slot}` : m.id);

    function qty(key, what) {
        const n = count(key);
        const off = _w.busy || _w.gone;
        // aria-disabled at ×0 and ×10, never disabled: the keyboard stays on it, a press there
        // changing nothing (the review of the 70 series, for the queue's own − and +).
        return `<span class="fcc-pl-qty"><button type="button" class="btn btn-sm btn-outline-light" data-pl-step="-1" `
            + `data-pl-key="${esc(key)}" aria-label="One fewer of ${esc(what)}'s label"${n <= 0 || off ? OFF : ''}>−</button>`
            + `<span class="fcc-pl-n" aria-label="${esc(what)}: ×${n}">×${n}</span>`
            + `<button type="button" class="btn btn-sm btn-outline-light" data-pl-step="1" data-pl-key="${esc(key)}" `
            + `aria-label="One more of ${esc(what)}'s label"${n >= MAX || off ? OFF : ''}>+</button></span>`;
    }

    // The other queued places that print this label too (FCC's `also`): it prints with each.
    function alsoHtml(m) {
        const also = (_w.also[m.key] || []).filter((x) => x && (x.count | 0) > 0);
        if (!also.length) return '';
        const words = `also ${join(also.map((x) => `×${x.count | 0} with ${x.id}'s labels`))}`;
        const who = join(also.map((x) => String(x.id)));
        return `<div class="fcc-pl-also" title="${esc(`${who} ${also.length === 1 ? 'is' : 'are'} in the print queue too, and ${also.length === 1 ? 'prints' : 'print'} this label as well.`)}">${esc(words)}</div>`;
    }

    function tile(key, picKey, what, title, cap, note) {
        const n = count(key);
        // The picture first and the counts at the foot, so both line up across a row; a caption
        // ("its own label") sits between them.
        return `<figure class="fcc-pl-tile${n ? '' : ' fcc-pl-off'}" title="${esc(title)}">`
            + `<span class="fcc-pl-pic" data-pl-pic="${esc(picKey)}" data-pl-alt="${esc(what)}"></span>`
            + '<div class="fcc-pl-note" data-pl-note hidden></div>'
            + (cap ? `<div class="fcc-pl-tcap">${cap}</div>` : '') + (note || '')
            + `<figcaption>${qty(key, what)}</figcaption></figure>`;
    }

    // A spool's label in a plan: in the print queue already, or its spool's flag.
    function spoolTile(it) {
        const k = `spool:${it.id}`;
        const had = inQueue(k);
        const cap = it.flagged && !had ? '<span class="fcc-pl-flag">🏷️ needs a new label</span>' : '';
        const note = !had ? '' : `<div class="fcc-pl-also" data-pl-in title="${esc(`#${it.id}'s label waits in the print queue (×${had}). At ×0 here it stays there as it is.`)}">`
            + `in the print queue already${had > 1 ? `, ×${had}` : ''}</div>`;
        return tile(k, k, `#${it.id}`, it.display || `#${it.id}`, cap, note);
    }

    const memberTile = (i, cap) => {
        const m = _w.ms[i];
        return tile(m.key, picKeyOf(m), nameOf(m), `${nameOf(m)}: ${m.name || ''}`, cap, alsoHtml(m));
    };

    const btn = (attrs, words, narrow, tone) => {
        const off = _w.busy || _w.gone ? OFF : '';
        const inner = narrow == null ? words
            : `<span class="fcc-pl-wide">${words}</span><span class="fcc-pl-narrow">${narrow}</span>`;
        return `<button type="button" class="btn btn-sm ${tone || 'btn-outline-info'}" ${attrs}${off}>${inner}</button>`;
    };
    const addIt = (key, words) => btn(`data-pl-set="1" data-pl-key="${esc(key)}"`, words || '＋ Add it', '＋ Its label',
        'btn-outline-light');

    function groupHtml(g) {
        const ms = _w.ms;
        const m = ms[g.at];
        const own = g.at;
        const isRoot = own === _w.shape.root;
        const head = `<span class="fcc-pl-gname">📍 <b class="fcc-pl-gid">${esc(m.id)}</b> `
            + `<span class="fcc-pl-sub">${esc(isRoot ? (m.name || '') : shortName(own))}</span></span>`;
        const style = ` style="--pl-depth:${Math.max(0, g.depth - 1)}" tabindex="-1"`;
        const ownOn = drawn(m.key);
        if (g.items.length === 1) {          // nothing but its own label
            if (!ownOn) {
                return `<div class="fcc-pl-group"${style} data-pl-group="${esc(m.key)}"><div class="fcc-pl-ghead">${head}`
                    + `<span class="fcc-pl-gown">· its own label isn't printed</span>`
                    + `<span class="fcc-pl-gbtns">${addIt(m.key)}</span></div></div>`;
            }
            return `<div class="fcc-pl-group"${style} data-pl-group="${esc(m.key)}"><div class="fcc-pl-ghead">${head}`
                + '<span class="fcc-pl-gown">· its own label</span></div>'
                + `<div class="fcc-pl-tiles">${memberTile(own)}</div></div>`;
        }
        const on = g.items.filter((i) => count(ms[i].key) > 0);
        const shown = g.items.filter((i) => drawn(ms[i].key));
        const all = g.items.length;
        const opened = _w.every || _w.open.has(m.key);
        const status = !on.length ? 'none print' : (on.length === all ? `all ${all} print` : `${on.length} of ${all} print`);
        let show = '';
        if ((opened ? on.length : shown.length) < all && !_w.every) {
            show = opened ? btn(`data-pl-open="${esc(m.key)}"`, 'Hide the rest')
                : (shown.length ? btn(`data-pl-open="${esc(m.key)}"`, `Show the other ${all - shown.length}`, `+${all - shown.length} more`)
                    : btn(`data-pl-open="${esc(m.key)}"`, `Show all ${all}`, `All ${all}`));
        }
        const leave = on.length ? btn(`data-pl-leave="${esc(m.key)}"`, 'Leave these out', 'Leave out', 'btn-outline-danger') : '';
        let body = '';
        const cap = 'its own label';
        if (opened) {
            const sub = ownOn ? '' : `<div class="fcc-pl-gsub"><span class="fcc-pl-gown">Its own label isn't printed</span>${addIt(m.key)}</div>`;
            const tiles = (ownOn ? [memberTile(own, cap)] : []).concat(g.items.slice(1).map((i) => memberTile(i)));
            body = sub + `<div class="fcc-pl-tiles">${tiles.join('')}</div>`;
        } else if (shown.length) {
            body = `<div class="fcc-pl-tiles">${shown.map((i) => memberTile(i, i === own ? cap : '')).join('')}</div>`;
        }
        return `<div class="fcc-pl-group"${style} data-pl-group="${esc(m.key)}"><div class="fcc-pl-ghead">${head}`
            + `<span class="fcc-pl-gown">· ${status}</span><span class="fcc-pl-gbtns">${leave}${show}</span></div>${body}</div>`;
    }

    function upsHtml() {
        const ups = _w.shape.ups;
        if (!ups.length) return '';
        const rows = ups.map((i) => {
            const m = _w.ms[i];
            const on = drawn(m.key);
            return `<div class="fcc-pl-group" tabindex="-1" data-pl-group="${esc(m.key)}"><div class="fcc-pl-ghead">`
                + `<span class="fcc-pl-gname">📍 <b class="fcc-pl-gid">${esc(m.id)}</b> <span class="fcc-pl-sub">${esc(m.name || '')}</span></span>`
                + (on ? '' : `<span class="fcc-pl-gown">· its label isn't printed</span><span class="fcc-pl-gbtns">${addIt(m.key)}</span>`)
                + '</div>' + (on ? `<div class="fcc-pl-tiles">${memberTile(i)}</div>` : '') + '</div>';
        }).join('');
        const printing = ups.filter((i) => drawn(_w.ms[i].key)).length;
        return `<details class="fcc-pl-ups" data-pl-ups${_w.upsOpen || printing ? ' open' : ''}>`
            + `<summary>What ${esc(_w.id)} is part of (${ups.length})</summary>${rows}</details>`;
    }

    function spoolsHtml() {
        const s = _w.spools;
        if (!s) return `<p class="fcc-pl-sub fcc-pl-spnote">🧵 Reading ${esc(_w.id)}'s spools…</p>`;
        if (s.unread) {
            return `<div class="fcc-pl-group fcc-pl-spools" tabindex="-1" data-pl-group="spools"><div class="fcc-pl-ghead"><span class="fcc-pl-gname">🧵 `
                + `<b>${esc(_w.id)}'s spools</b></span><span class="fcc-pl-gown">· ${esc(s.unread)}</span>`
                + `<span class="fcc-pl-gbtns">${btn('data-pl-spools-again', '↻ Try again')}</span></div></div>`;
        }
        const list = spoolList();
        if (!list.length) return '';
        const on = list.filter((it) => count(`spool:${it.id}`) > 0).length;
        // One whose label waits in the print queue needs no other: it is said apart, and Print the
        // N that need a new label leaves it alone.
        const held = list.filter((it) => inQueue(`spool:${it.id}`) > 0).length;
        const needs = list.filter((it) => it.flagged && !inQueue(`spool:${it.id}`));
        const flagged = needs.filter((it) => !count(`spool:${it.id}`));
        const flagWords = (needs.length ? ` · <span class="fcc-pl-flagtxt">${needs.length} ${needs.length === 1 ? 'needs' : 'need'} a new label</span>` : '')
            + (held ? ` · ${held} in the print queue already` : '');
        const flagBtn = flagged.length ? btn('data-pl-flagged', `🏷️ Print the ${flagged.length} that ${flagged.length === 1 ? 'needs' : 'need'} a new label`,
            `🏷️ Print ${flagged.length}`, 'btn-outline-warning') : '';
        const open = _w.spoolsOpen;
        const groups = s.groups.map((g) => {
            const gOn = g.items.filter((it) => count(`spool:${it.id}`) > 0);
            const gDrawn = g.items.filter((it) => drawn(`spool:${it.id}`));
            const gOpen = _w.spoolOpen.has(g.loc);
            if (!open && !gDrawn.length) return '';
            const many = g.items.length !== 1;
            const status = gOn.length ? `${gOn.length} of ${g.items.length} print` : `${g.items.length} spool${many ? 's' : ''}`;
            const act = gOn.length ? btn(`data-pl-spleave="${esc(g.loc)}"`, 'Leave these out', 'Leave out', 'btn-outline-danger')
                : btn(`data-pl-spadd="${esc(g.loc)}"`, many ? `Print these ${g.items.length}` : 'Print it',
                    many ? `Print ${g.items.length}` : 'Print it', 'btn-outline-warning');
            const tog = gOn.length === g.items.length ? '' : btn(`data-pl-spopen="${esc(g.loc)}"`, gOpen ? 'Hide' : 'Show');
            const shown = gOpen ? g.items : gDrawn;
            const tiles = shown.length ? `<div class="fcc-pl-tiles">${shown.map(spoolTile).join('')}</div>` : '';
            return `<div class="fcc-pl-spgroup" tabindex="-1" data-pl-group="${esc(`spools:${g.loc}`)}"><div class="fcc-pl-ghead fcc-pl-ghead2"><span class="fcc-pl-gname">📍 `
                + `<b class="fcc-pl-gid">${esc(g.loc)}</b> <span class="fcc-pl-sub">${esc(g.name)}</span></span>`
                + `<span class="fcc-pl-gown">· ${status}</span><span class="fcc-pl-gbtns">${act}${tog}</span></div>${tiles}</div>`;
        }).join('');
        return `<div class="fcc-pl-group fcc-pl-spools" tabindex="-1" data-pl-group="spools"><div class="fcc-pl-ghead"><span class="fcc-pl-gname">🧵 `
            + `<b>${esc(_w.id)}'s spools</b> <span class="fcc-pl-sub">(${list.length})</span></span>`
            + `<span class="fcc-pl-gown">· ${on ? `${on} print` : 'none print'}${flagWords}</span>`
            + `<span class="fcc-pl-gbtns">${flagBtn}${btn('data-pl-spools', open ? 'Hide' : `Show all ${list.length}`, open ? 'Hide' : `All ${list.length}`)}</span></div>`
            + (open || on ? '<p class="fcc-pl-sub fcc-pl-spnote">Each spool\'s own label, at ×0 until you add it.</p>' : '')
            + `${groups}</div>`;
    }

    // "12 labels: 12 Sections" (and its spool labels), for the foot.
    function totalWords() {
        const ms = _w.ms;
        const pairs = [];
        let own = 0;
        ms.forEach((m, i) => {
            const n = count(m.key);
            if (!n) return;
            if (i === _w.shape.root) own = n;
            else pairs.push([kindWord(m), n]);
        });
        const sp = spoolTotal();
        const words = (own ? [own === 1 ? 'its own label' : `its own label ×${own}`] : []).concat(counted(tally(pairs)));
        if (sp) words.push(`${sp} spool label${sp === 1 ? '' : 's'}`);
        const n = memberTotal() + sp;
        const had = alreadyIn();
        const inIt = had ? `. ${had === n ? (n === 1 ? 'It is' : 'They are') : `${had} of them ${had === 1 ? 'is' : 'are'}`} in the print queue already` : '';
        return { n, fresh: n - had,
            words: n ? `Prints <b>${labels(n)}</b>: ${esc(join(words))}${inIt}` : 'Nothing to print yet: every label is at ×0' };
    }

    // "Showing what prints: 5 labels.", "Showing every label (6): 3 labels print.", and the spool
    // labels added here ("Showing what prints: 5 labels and 2 spool labels.").
    function showing(every) {
        const n = memberTotal();
        const sp = spoolTotal();
        if (!n && !sp) return _w.every ? `Showing every label (${every}): nothing prints yet.` : 'Nothing prints yet.';
        const what = [n ? `<b>${labels(n)}</b>` : '', sp ? `<b>${sp} spool label${sp === 1 ? '' : 's'}</b>` : ''].filter(Boolean).join(' and ');
        return _w.every ? `Showing every label (${every}): ${what} ${n + sp === 1 ? 'prints' : 'print'}.`
            : `Showing what prints: ${what}.`;
    }

    function introHtml() {
        const ms = _w.ms;
        const root = ms[_w.shape.root];
        const down = tally(ms.filter((m) => m.rel === 'down' || (m.rel === 'self' && m.kind === 'slot')).map((m) => [kindWord(m), 1]));
        const what = down.length ? ` with its ${esc(join(counted(down)))}` : '';
        const every = ms.filter((m) => m.rel !== 'up').length;
        const defaults = ms.reduce((s, m) => s + (m.default | 0), 0);
        const tops = btn('data-pl-only', 'Only its own label', null, 'btn-outline-warning')
            + (changedFromDefaults() ? btn('data-pl-defaults', `Back to the defaults (${defaults})`, `Defaults (${defaults})`, 'btn-outline-light') : '')
            + (_w.shape.groups.some((g) => g.items.length > 1)
                ? btn('data-pl-every', _w.every ? 'Show only what prints' : `Show every label (${every})`,
                    _w.every ? 'What prints' : `Every label (${every})`) : '');
        // Opened from the print queue window, Done goes back to it: no link then.
        const live = _w.live && !_w.gone ? '<p class="fcc-pl-live" data-pl-live>Already in the print queue: changes here immediately affect it.'
            + (queueIsUp() ? '' : ' Print it from <button type="button" class="fcc-pl-link" data-pl-queue title="Close this and open the print queue">🛒 Queue</button>.') + '</p>' : '';
        return `${live}<div class="fcc-pl-introline" tabindex="-1" data-pl-group="top"><p class="fcc-pl-intro">${esc(root.id)}${root.name && root.name !== root.id ? ` (${esc(root.name)})` : ''}${what}. `
            + `${showing(every)}</p>`
            + `<div class="fcc-pl-topbtns">${tops}</div></div>`;
    }

    function footHtml() {
        const t = totalWords();
        const off = _w.busy || _w.gone;
        if (_w.live) {
            return `<span class="fcc-pl-total">${t.words}</span><span class="fcc-pl-acts">`
                + '<button type="button" class="btn btn-primary" data-pl-done data-pl-main>Done</button></span>';
        }
        const dis = off || !t.n ? OFF : '';
        // Add counts what is new: a spool's label the queue holds already is there.
        const add = (main) => `<button type="button" class="btn ${main ? 'btn-warning fw-bold' : 'btn-outline-warning'}" data-pl-add${main ? ' data-pl-main' : ''}${off || !t.fresh ? OFF : ''}>`
            + (main ? `🖨️ Add <span class="fcc-pl-wide">${labels(t.fresh)}</span><span class="fcc-pl-narrow">${t.fresh}</span> to the queue` : 'Add to the queue') + '</button>';
        const now = (main) => `<button type="button" class="btn ${main ? 'btn-warning fw-bold' : 'btn-outline-warning'}" data-pl-now${main ? ' data-pl-main' : ''}${dis}>`
            + `🖨️ Print <span class="fcc-pl-wide">${labels(t.n)} </span>${main ? `<span class="fcc-pl-narrow">${t.n} </span>` : ''}now</button>`;
        const atOnce = !!_w.printer && typeof window.labelPrintsAtOnce === 'function' && window.labelPrintsAtOnce();
        const acts = !_w.printer ? add(true) : (atOnce ? add(false) + now(true) : now(false) + add(true));
        return `<span class="fcc-pl-total">${t.words}</span><span class="fcc-pl-acts">`
            + `<button type="button" class="btn btn-secondary" data-pl-cancel${_w.busy ? OFF : ''}>Cancel</button>${acts}</span>`;
    }

    function render() {
        if (!_w || !_w.handle) return;
        // A mouse button held down in it: every tile would be drawn again under the press, and its
        // click lost (the review of 70d.1: five quick presses on + counted as four while FCC
        // answered each). It waits for the button to come up.
        if (_w.down) { _w.late = true; return; }
        const panel = _w.handle.panel;
        const body = panel.querySelector('[data-pl-body]');
        const foot = panel.querySelector('[data-pl-foot]');
        const notice = panel.querySelector('[data-pl-notice]');
        if (!body || !foot) return;
        // The keyboard stays on the control it was on, found again by what it does; one its own
        // press took away (Leave these out, Back to the defaults, ＋ Add it) leaves it on the line
        // it was in, where an Enter presses nothing and Tab goes on, never on the main button: a
        // double press's second Enter added the labels to the queue, or printed them.
        const a = document.activeElement;
        const held = a && a !== panel && panel.contains(a) && a.closest ? a : null;
        const keep = held && held.matches('button') ? buttonSel(held)
            : (held && held.matches('summary') ? '[data-pl-ups] summary' : '');
        const line = held ? held.closest('[data-pl-group]') : null;
        const lineKey = line ? line.getAttribute('data-pl-group') : null;
        const top = body.scrollTop;
        // The button last pressed stays where it was: Back to the defaults shows at the first − or
        // +, and on a phone the line it takes slid the tiles away from the next tap.
        const pressed = _w.pressed ? panel.querySelector(_w.pressed) : null;
        const pressedAt = pressed && body.contains(pressed) ? pressed.getBoundingClientRect().top : null;
        if (_w.error) {
            body.innerHTML = `<p class="fcc-pl-intro">${esc(_w.error)}</p>`;
            foot.innerHTML = '<span class="fcc-pl-acts"><button type="button" class="btn btn-secondary" data-pl-cancel data-pl-main>Close</button></span>';
        } else if (!_w.ms) {
            body.innerHTML = `<p class="fcc-pl-intro">Reading ${esc(_w.id)}'s labels…</p>`;
            foot.innerHTML = '';
        } else {
            body.innerHTML = introHtml() + _w.shape.groups.map(groupHtml).join('') + spoolsHtml() + upsHtml();
            foot.innerHTML = footHtml();
            drawPics();
        }
        if (notice) {
            const words = _w.ms ? (_w.gone || _w.notice || staleWords(_w)) : '';
            notice.textContent = words;
            notice.hidden = !words;
        }
        body.scrollTop = top;
        const again = pressedAt === null ? null : body.querySelector(_w.pressed);
        if (again) {
            const moved = again.getBoundingClientRect().top - pressedAt;
            if (Math.abs(moved) > 0.5) body.scrollTop = top + moved;
        }
        if (held && !held.isConnected) {
            const to = (keep && panel.querySelector(keep))
                || (lineKey !== null && panel.querySelector(`[data-pl-group="${CSS.escape(lineKey)}"]`)) || panel;
            try { to.focus({ preventScroll: true }); } catch (_) { /* noop */ }
        }
    }

    // --- reading --------------------------------------------------------------------------------

    function queuedEntry(id) {
        return (window.labelQueue || []).find((i) => i && i.type === 'location' && uc(i.id) === uc(id)) || null;
    }

    function liveView(id) {
        const sets = window.labelSets || {};
        const k = Object.keys(sets).find((x) => uc(x) === uc(id));
        return k ? sets[k] : null;
    }

    function takeMembers(ms) {
        _w.ms = ms;
        _w.shape = shape(ms);
        takeCounts(ms);
    }

    function takeCounts(ms) {
        _w.counts = {};
        _w.also = {};
        ms.forEach((m) => {
            _w.counts[m.key] = m.count | 0;
            _w.also[m.key] = Array.isArray(m.also) ? m.also : [];
        });
    }

    // FCC's view of a queued place, taken into its window: its counts, and its labels when they
    // changed (a slot added, a section renamed or deleted), what the person unfolded, took to ×0
    // here or is changing now kept as it is.
    function takeView(w, v) {
        const was = w.ms;
        const same = (a, b) => a && b && ['key', 'depth', 'name', 'type', 'default', 'rel'].every((x) => a[x] === b[x]);
        if (was && was.length === v.members.length && was.every((m, i) => same(m, v.members[i]))) {
            takeCounts(v.members);
            return;
        }
        const places = was ? w.shape.places.join('\n') : null;
        (was || []).forEach((m) => {                 // a renamed place's label is drawn again
            const now = v.members.find((x) => x.key === m.key);
            if (!now || now.name !== m.name || now.type !== m.type) { w.pics.delete(picKeyOf(m)); w.picFailed.delete(picKeyOf(m)); }
        });
        takeMembers(v.members);
        if (places === null || w.shape.places.join('\n') !== places) readSpools(w);
    }

    async function readSpools(w) {
        const ids = w.shape.places;
        if (!ids.length) { w.spools = { groups: [] }; return; }
        const read = ++w.spoolReads;
        let data = null;
        try {
            const res = await fetchT(`/api/get_contents?${ids.map((x) => `ids=${encodeURIComponent(x)}`).join('&')}`, {}, 30000);
            data = await res.json();
        } catch (_) {
            data = null;
        }
        if (_w !== w || read !== w.spoolReads) return;
        if (!data || data.read_ok === false || !data.contents) {
            // A list read before stays as it was (its places changed while the window was up).
            if (!(w.spools && w.spools.groups)) w.spools = { unread: data && data.read_ok === false
                ? "Spoolman didn't answer, so FCC couldn't read the spools filed here."
                : "FCC didn't answer, so its spools couldn't be read." };
        } else {
            const nameOfPlace = (id) => {
                const i = w.ms.findIndex((m) => m.kind === 'location' && uc(m.id) === uc(id));
                return i >= 0 ? shortName(i) : '';
            };
            w.spools = { groups: ids.map((loc) => {
                // FCC's list of a room or a printer also holds the spools of the places in it: each
                // spool goes under its own location alone (the review of 70d.1: a room listed
                // every spool twice, and every count of them was double).
                const items = (Array.isArray(data.contents[loc]) ? data.contents[loc] : [])
                    .filter((it) => it && it.id != null && !it.is_ghost && !it.archived
                        && (it.location == null || uc(it.location).trim() === uc(loc).trim()))
                    .map((it) => ({ id: it.id, display: it.display || `#${it.id}`,
                        flagged: !!(it.details && it.details.needs_label_print === true) }));
                return { loc, name: nameOfPlace(loc), items };
            }).filter((g) => g.items.length) };
        }
        render();
    }

    // A queued place's window reads FCC's counts as it opens: the page's can be from long before
    // (the review of 70d.1: opened from the location window it showed ×1 where FCC held ×3). When
    // they can't be read, it shows the ones the page has, saying so, and reads again by itself.
    async function loadLive(w) {
        let read = false;
        if (typeof window.readLabelSets === 'function') {
            try { read = (await window.readLabelSets()) === true; } catch (_) { read = false; }
        }
        if (_w !== w) return;
        const queued = !!queuedEntry(w.id);
        const v = liveView(w.id);
        w.unread = !read && queued;
        if (queued && v && !v.gone && Array.isArray(v.members) && v.members.length) {
            w.error = '';
            takeView(w, v);
        } else if (!w.ms) {
            w.error = v && v.gone ? leftTheFile(w.id)
                : (queued ? `FCC couldn't read ${w.id}'s labels just now. This window shows them once it can.`
                    : `${w.id} isn't in the print queue any more. Close this and open it again to choose its labels.`);
        }
        render();
        if (w.unread) setTimeout(() => { if (_w === w && w.unread) loadLive(w); }, READ_AGAIN_MS);
    }

    // Any other place opens as a plan: its labels at their defaults, and whether this browser has
    // a label printer (Print now is offered only with one).
    async function loadPlan(w) {
        let data = null;
        try {
            const res = await fetchT(`/api/label_sets/preview?id=${encodeURIComponent(w.id)}`, {}, 15000);
            data = await res.json();
        } catch (_) {
            data = null;
        }
        if (_w !== w) return;
        if (!data || !Array.isArray(data.members) || !data.members.length) {
            // A place the locations file doesn't hold (Unknown, Unassigned, a room FCC made up
            // from Spoolman's locations) has no labels to draw, and nothing is queued.
            w.error = data && data.error === 'not_found'
                ? `${w.id} isn't in your locations file, so FCC has no labels to draw for it.`
                : (data && data.msg) || `FCC didn't answer, so ${w.id}'s labels couldn't be read. Close this and try again in a moment.`;
            render();
            return;
        }
        takeMembers(data.members);
        if (typeof window.labelPrinterFor === 'function') {
            try { w.printer = await window.labelPrinterFor(); } catch (_) { w.printer = ''; }
            if (_w !== w) return;
        }
        render();
        handMain(w);
        readSpools(w);
    }

    // A plan hands the keyboard to its main button (🖨️ Add N labels to the queue, or 🖨️ Print N
    // labels now) once its labels are read, unless the person put it somewhere meanwhile; the
    // second Enter of a double press on the button that opened the window does nothing there
    // (inv_core.js's fccKeyQuietUntil): it queued the labels, or printed them, before anyone had
    // read them. A queued place's window keeps the keyboard on the window itself: its only main
    // button is Done.
    function handMain(w) {
        const main = w.handle.panel.querySelector('[data-pl-main]');
        const a = document.activeElement;
        if (!main || main.getAttribute('aria-disabled') === 'true') return;
        if (a && a !== document.body && a !== w.handle.panel && a !== w.from && a.isConnected) return;
        w.quietUntil = typeof window.fccKeyQuietUntil === 'function' ? window.fccKeyQuietUntil() : 0;
        try { main.focus({ preventScroll: true }); } catch (_) { /* noop */ }
    }

    const leftTheFile = (id) => `${id} isn't in the locations file any more, so none of its labels print.`;

    // What a queued place's window says while the counts it shows may be old, '' otherwise: FCC
    // can't read the locations file (its own words), or didn't answer as the window opened.
    function staleWords(w) {
        if (!w.live) return '';
        const unread = typeof window.queueSetsUnread === 'function' ? window.queueSetsUnread() : '';
        if (unread) return `FCC couldn't read the locations file just now, so ${w.id}'s counts may be a little old.`;
        return w.unread ? `FCC didn't answer just now, so ${w.id}'s counts may be a little old.` : '';
    }

    // A queued place's window follows FCC's queue (another window's change, the poll). Its place
    // taken off the queue, or gone from the locations file, it changes nothing until the place is
    // back (the review of 70d.1: one word for both, and off until it was closed).
    document.addEventListener('inventory:queue-updated', () => {
        const w = _w;
        if (!w) return;
        if (!w.live) {                  // a plan: a spool's label may be in the queue now, or gone from it
            if (w.ms && !w.busy) render();
            return;
        }
        if (!w.ms) {                    // it opened on words alone: the place may be back
            if (w.error && !w.unread) loadLive(w);
            return;
        }
        const v = liveView(w.id);
        w.gone = !queuedEntry(w.id) ? `${w.id} isn't in the print queue any more, so this window changes nothing.`
            : (v && v.gone ? `${leftTheFile(w.id)} This window changes nothing.` : '');
        if (!w.gone && v && Array.isArray(v.members) && v.members.length) takeView(w, v);
        render();
    });

    // --- the plan's Add and Print now ---------------------------------------------------------

    async function addPlan(now) {
        const w = _w;
        if (!w || w.busy || !w.ms) return;
        const items = [];
        const members = {};
        w.ms.forEach((m) => { members[m.key] = count(m.key); });
        const placeN = memberTotal();
        const root = w.ms[w.shape.root];
        if (placeN) items.push({ id: root.id, type: 'location', display: root.name || root.id, mode: 'set', counts: members });
        const spools = [];
        spoolList().forEach((it) => {
            const n = count(`spool:${it.id}`);
            if (!n) return;
            const item = { id: it.id, type: 'spool', display: it.display };
            if (n > 1) item.copies = n;
            spools.push(item);
        });
        items.push(...spools);
        if (!items.length || typeof window.queueSend !== 'function') return;
        const total = placeN + spools.reduce((s, it) => s + (it.copies || 1), 0);
        const what = `${w.id}'s ${labels(total)}`;
        w.busy = true;
        w.notice = '';
        render();
        const data = await window.queueSend('/api/state/queue/add', { items },
            `FCC didn't answer, so ${what} may not be in the print queue. Check the 🛒 Queue before adding them again.`);
        // The window may have closed meanwhile (Escape, a scan): what was asked goes on all the
        // same, and its end is said (the review of 70d.1: the labels were queued, never printed,
        // and nothing said so).
        if (!data || data.success === false) {
            w.busy = false;
            const words = data ? (data.msg || `${what} weren't added to the print queue.`)
                : `FCC didn't answer, so ${what} may not be in the print queue. Check the 🛒 Queue before adding them again.`;
            if (_w === w && data && data.msg) toast(data.msg, 'warning', 7000);
            tell(w, words, !data);
            return;
        }
        // What FCC's queue took: a spool's label it held already stays as it was, and a queue that is
        // full takes no more (the review of 70d.1: all of them were said as added either way).
        const has = (list, key) => Array.isArray(list) && list.includes(key);
        const copies = (list) => list.reduce((s, it) => s + (it.copies || 1), 0);
        const placeIn = placeN > 0 && has(data.added, `location:${root.id}`);
        const fresh = spools.filter((it) => has(data.added, `spool:${it.id}`));
        const already = spools.filter((it) => has(data.already, `spool:${it.id}`));
        const out = total - (placeIn ? placeN : 0) - copies(fresh) - copies(already);
        // One picked here at more copies than the queue has gets the rest, before anything prints.
        let more = 0;
        const raised = new Set();
        for (const it of already) {
            const n = (it.copies || 1) - queuedCopies(`spool:${it.id}`);
            if (n <= 0) continue;
            const r = await window.queueSend('/api/state/queue/copies', { key: `spool:${it.id}`, add: n },
                `FCC didn't answer, so #${it.id}'s label may print fewer times than you picked. Check the 🛒 Queue.`);
            if (r && r.success !== false) { more += n; raised.add(it.id); } else if (r && r.msg) toast(r.msg, 'warning', 7000);
        }
        w.busy = false;
        const added = (placeIn ? placeN : 0) + copies(fresh) + more;
        const full = out > 0 ? `The print queue is full, so ${added || already.length ? `${labels(out)} of ${w.id}'s` : what} ${out === 1 ? "wasn't" : "weren't"} added.` : '';
        if (fresh.length && typeof window.flagQueuedLabels === 'function') window.flagQueuedLabels(fresh);
        if (!added && full && !already.length) { tell(w, full); return; }
        if (_w === w) close();
        if (now && typeof window.labelPrintKeys === 'function') {
            const keys = (placeIn ? [`location:${root.id}`] : []).concat(fresh.concat(already).map((it) => `spool:${it.id}`));
            if (full) { toast(full, 'warning', 7000); logLine(full); }
            window.labelPrintKeys(keys, what, `${w.id}'s`);
            return;
        }
        const same = already.filter((it) => !raised.has(it.id));
        const had = same.length ? ` ${join(same.slice(0, 3).map((it) => `#${it.id}'s`)
            .concat(same.length > 3 ? [`${same.length - 3} more`] : []))} ${same.length === 1 ? 'was' : 'were'} in it already.` : '';
        const words = added ? `Added ${w.id}'s ${labels(added)} to the print queue.${had}${full ? ` ${full}` : ''}`
            : (full || `${what} ${total === 1 ? 'is' : 'are'} in the print queue already.`);
        toast(words, full ? 'warning' : (added ? 'success' : 'info'), full ? 7000 : 4000);
        if (full) logLine(words);
    }

    // --- presses -----------------------------------------------------------------------------------

    const queueIsUp = () => !!(window.fccPrintQueue && window.fccPrintQueue.isOpen());

    // 🛒 Queue in a queued place's first line (Derek, 2026-12-24): this window closes, its changes
    // being FCC's already, and the print queue's opens over the window under this one. Once that
    // is closed, the keyboard goes back to the control this one was opened from.
    function goToQueue() {
        const from = _w.from;
        const queue = document.getElementById('queueModal');
        close();
        if (typeof window.openQueueModal !== 'function') return;
        if (queue) {
            queue.addEventListener('hidden.bs.modal', () => {
                const a = document.activeElement;
                if (!from || !from.isConnected || (a && a !== document.body && !queue.contains(a))) return;
                if (typeof window.fccFocusQuietly === 'function') window.fccFocusQuietly(from);
            }, { once: true });
        }
        window.openQueueModal();
    }

    // A plan's spool labels go back to ×0 with the rest (the review of 70d.1: Only its own label
    // left the ones added there printing); a queued place's window leaves the queue's alone.
    function noSpools(ch) {
        if (!_w.live) spoolList().forEach((it) => { ch[`spool:${it.id}`] = 0; });
    }

    function groupOf(key) {
        return _w.shape.groups.find((g) => _w.ms[g.at].key === key) || null;
    }

    function onClick(e) {
        if (!_w || !_w.handle) return;
        const b = e.target && e.target.closest ? e.target.closest('button') : null;
        if (!b || b.disabled || b.getAttribute('aria-disabled') === 'true' || !_w.handle.panel.contains(b)) return;
        const key = b.getAttribute('data-pl-key');
        // Its second press lands on whatever this one leaves under the pointer, so it reaches
        // nothing (the review of 70d.1: Back to the defaults came under a double click on Only its
        // own label, and put all 35 back). A − or a + is pressed again on purpose.
        if (!b.hasAttribute('data-pl-step') && e.detail && typeof window.fccShieldNextPress === 'function') window.fccShieldNextPress();
        const toggle = TOGGLES.find((x) => b.hasAttribute(x));
        if (toggle && !e.detail) {
            const what = `${toggle}=${b.getAttribute(toggle)}`;
            const t = _w.toggled;
            if (t && t.what === what && Date.now() - t.at < DOUBLE_PRESS_MS) return;
            _w.toggled = { what, at: Date.now() };
        }
        _w.pressed = buttonSel(b);
        if (b.hasAttribute('data-pl-close') || b.hasAttribute('data-pl-cancel') || b.hasAttribute('data-pl-done')) {
            close();
            return;
        }
        if (b.hasAttribute('data-pl-queue')) { goToQueue(); return; }
        if (b.hasAttribute('data-pl-add')) { addPlan(false); return; }
        if (b.hasAttribute('data-pl-now')) { addPlan(true); return; }
        if (b.hasAttribute('data-pl-step')) {
            const by = Number(b.getAttribute('data-pl-step'));
            const had = inQueue(key);
            let n = count(key) + by;
            if (had) n = by > 0 ? Math.max(n, had) : (n < had ? 0 : n);
            if (n <= 0) _w.kept.add(key);
            setCounts({ [key]: n }, Number(b.getAttribute('data-pl-step')));
            return;
        }
        if (b.hasAttribute('data-pl-set')) { setCounts({ [key]: Number(b.getAttribute('data-pl-set')) }); return; }
        if (b.hasAttribute('data-pl-only')) {
            _w.kept.clear();
            const ch = {};
            _w.ms.forEach((m, i) => { ch[m.key] = i === _w.shape.root ? 1 : 0; });
            noSpools(ch);
            setCounts(ch);
            return;
        }
        if (b.hasAttribute('data-pl-defaults')) {
            _w.kept.clear();
            const ch = {};
            _w.ms.forEach((m) => { ch[m.key] = m.default | 0; });
            noSpools(ch);
            setCounts(ch);
            return;
        }
        if (b.hasAttribute('data-pl-leave')) {
            const g = groupOf(b.getAttribute('data-pl-leave'));
            if (g) {
                const ch = {};
                g.items.forEach((i) => { ch[_w.ms[i].key] = 0; _w.kept.delete(_w.ms[i].key); });
                setCounts(ch);
            }
            return;
        }
        if (b.hasAttribute('data-pl-open')) {
            const k = b.getAttribute('data-pl-open');
            if (_w.open.has(k)) {
                _w.open.delete(k);
                const g = groupOf(k);
                if (g) g.items.forEach((i) => _w.kept.delete(_w.ms[i].key));
            } else _w.open.add(k);
            render();
            return;
        }
        if (b.hasAttribute('data-pl-every')) {
            _w.every = !_w.every;
            if (!_w.every) _w.kept.clear();
            render();
            return;
        }
        if (b.hasAttribute('data-pl-spools')) { _w.spoolsOpen = !_w.spoolsOpen; render(); return; }
        if (b.hasAttribute('data-pl-spools-again')) { _w.spools = null; render(); readSpools(_w); return; }
        const spGroup = (attr) => (_w.spools && _w.spools.groups || []).find((g) => g.loc === b.getAttribute(attr));
        if (b.hasAttribute('data-pl-spopen')) {
            const k = b.getAttribute('data-pl-spopen');
            if (_w.spoolOpen.has(k)) {
                _w.spoolOpen.delete(k);
                const g = spGroup('data-pl-spopen');
                if (g) g.items.forEach((it) => _w.kept.delete(`spool:${it.id}`));
            } else _w.spoolOpen.add(k);
            render();
            return;
        }
        if (b.hasAttribute('data-pl-spadd') || b.hasAttribute('data-pl-spleave')) {
            const g = spGroup(b.hasAttribute('data-pl-spadd') ? 'data-pl-spadd' : 'data-pl-spleave');
            if (!g) return;
            const ch = {};
            const add = b.hasAttribute('data-pl-spadd');
            g.items.forEach((it) => {
                const k = `spool:${it.id}`;
                if (!add) _w.kept.delete(k);
                if (add ? !count(k) : count(k)) ch[k] = add ? (inQueue(k) || 1) : 0;
            });
            setCounts(ch);
            return;
        }
        if (b.hasAttribute('data-pl-flagged')) {
            const ch = {};
            spoolList().forEach((it) => { const k = `spool:${it.id}`; if (it.flagged && !count(k) && !inQueue(k)) ch[k] = 1; });
            setCounts(ch);
        }
    }

    // The arrows go from label to label, the keyboard staying on the same button of each (its −
    // or its +): ← → the label before or after, ↑ ↓ the one above or below as they are drawn,
    // stopping at an edge; Tab goes from a − to its +. From the window itself, or a line the
    // keyboard was left on, ↓ goes to the next label and ↑ to the one before it.
    function onArrow(e) {
        const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
        if (!d || !_w || !_w.handle || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
        if (typeof window.fccShortcutsUp === 'function' && window.fccShortcutsUp()) return;
        const panel = _w.handle.panel;
        const t = e.target;
        if (!t || !t.closest) return;
        const b = t.closest('[data-pl-step]');
        const all = Array.from(panel.querySelectorAll(`[data-pl-step="${b ? b.getAttribute('data-pl-step') : '1'}"]`))
            .filter((x) => x.getClientRects().length);
        let to = null;
        if (!b) {
            if (!d[1] || !(t === panel || t.matches('[data-pl-group]'))) return;
            const under = (x) => !!(t.compareDocumentPosition(x) & Node.DOCUMENT_POSITION_FOLLOWING);
            to = d[1] > 0 ? all.find(under) : all.filter((x) => !under(x)).pop();
        } else if (d[0]) {
            to = all[all.indexOf(b) + d[0]];
        } else {
            const mid = (x) => { const r = x.getBoundingClientRect(); return { x, at: r.left + r.width / 2, y: r.top + r.height / 2 }; };
            const here = mid(b);
            const near = b.offsetHeight / 2;
            // The nearest row that way, then the label in it nearest under or over this one.
            const that = all.map(mid).filter((p) => (p.y - here.y) * d[1] > near)
                .sort((p, q) => Math.abs(p.y - here.y) - Math.abs(q.y - here.y));
            const row = that.filter((p) => Math.abs(p.y - that[0].y) < near);
            row.sort((p, q) => Math.abs(p.at - here.at) - Math.abs(q.at - here.at));
            to = row.length ? row[0].x : null;
        }
        e.preventDefault();
        if (!to) return;
        to.focus({ preventScroll: true });
        const fig = to.closest('.fcc-pl-tile') || to;
        if (typeof fig.scrollIntoView === 'function') fig.scrollIntoView({ block: 'nearest' });
    }

    if (typeof window.registerShortcut === 'function') {
        window.registerShortcut({
            id: 'place-labels-arrows', scope: 'Labels of a Place', keys: ['←', '→', '↑', '↓'],
            description: 'Go from label to label, staying on the − or the + of each.'
        });
        window.registerShortcut({
            id: 'place-labels-escape', scope: 'Labels of a Place', keys: ['Esc'],
            description: 'Close the window. Opened from a location, nothing is queued; for a place in the print queue, its changes stay.'
        });
    }

    // --- open and close ----------------------------------------------------------------------------

    function close() {
        if (!_w) return;
        const w = _w;
        _w = null;
        if (w.handle) w.handle.cleanup();
        // The control to give the keyboard back to: the opener's own answer when it has one (the
        // print queue window redraws its row under this window, so the button it opened from is
        // drawn again: Group 70d.1), else the control it opened from.
        let back = null;
        if (typeof w.back === 'function') { try { back = w.back(); } catch (_) { back = null; } }
        const to = back && back.isConnected ? back : (w.from && w.from.isConnected ? w.from : null);
        // The second Enter of a double press on Done or Cancel does nothing there: it opened the
        // window again (the review of 70d.1).
        if (to && typeof window.fccFocusQuietly === 'function') window.fccFocusQuietly(to);
    }

    // The mouse button came up (or left the window): what waited is drawn once its click is over.
    const letUp = () => {
        if (!_w || !_w.down) return;
        const w = _w;
        w.down = false;
        if (w.late) { w.late = false; setTimeout(() => { if (_w === w) render(); }, 0); }
    };
    ['pointerup', 'pointercancel'].forEach((type) => document.addEventListener(type, letUp, true));
    document.addEventListener('pointermove', (e) => { if (_w && _w.down && !e.buttons) letUp(); }, true);

    // opts: {id, host (a Bootstrap window it sits over), from (the control to give the keyboard
    // back to), back (optional: answers that control at the close, for an opener that may have
    // drawn it again meanwhile)}. A place the print queue holds opens live; any other as a plan.
    window.openPlaceLabels = function (opts) {
        const id = String((opts && opts.id) || '').trim();
        if (!id || _w || typeof window.mountOverlay !== 'function') return false;
        ensureStyle();
        const live = !!queuedEntry(id);
        const help = typeof window.fccCornerHelpHtml === 'function' ? window.fccCornerHelpHtml('fcc-place-labels', 'window') : '';
        const html = `<div class="fcc-pl-panel" role="dialog" aria-modal="true" aria-labelledby="fcc-pl-title" tabindex="-1">
            <div class="fcc-pl-head">
                <span class="fcc-pl-title" id="fcc-pl-title">📍 ${esc(id)}'s labels</span>
                ${help}
                <button type="button" class="btn-close" data-pl-close aria-label="Close"></button>
            </div>
            <div class="fcc-pl-body" data-pl-body></div>
            <div class="fcc-pl-notice" data-pl-notice role="status" aria-live="polite" hidden></div>
            <div class="fcc-pl-foot" data-pl-foot></div>
        </div>`;
        const host = (opts && opts.host) || null;
        _w = { id, live, host, from: (opts && opts.from) || document.activeElement,
            back: opts && typeof opts.back === 'function' ? opts.back : null, ms: null, shape: null, counts: {},
            spoolCounts: {}, pending: {}, seq: 0, chain: Promise.resolve(), open: new Set(), every: false,
            kept: new Set(), also: {},      // labels taken to ×0 here with −; FCC's other places counting each
            upsOpen: false, spoolsOpen: false, spoolOpen: new Set(), spools: null, spoolReads: 0, printer: '',
            busy: false, gone: '', notice: '', error: '', unread: false, sends: 0, handle: null, quietUntil: 0,
            pics: new Map(), notes: new Map(), picOut: new Set(), picFailed: new Map(), picAgain: [], picTimer: null,
            down: false, late: false,       // a mouse button is down in it, and a drawing waits for it
            pressed: '', toggled: null };   // the button pressed last; the last Show or Hide pressed by a key
        const w = _w;
        w.handle = window.mountOverlay({
            id: 'fcc-place-labels', content: html, tier: 'standard', host: host || undefined, trapTab: true,
            initialFocus: '.fcc-pl-panel', onEscape: () => { if (_w === w) close(); },
        });
        if (!w.handle) { _w = null; return false; }
        w.handle.panel.addEventListener('click', onClick);
        w.handle.panel.addEventListener('pointerdown', (e) => { if (e.pointerType === 'mouse') w.down = true; }, true);
        w.handle.panel.addEventListener('keydown', onArrow);
        w.handle.panel.addEventListener('keydown', (e) => {
            if (!e.target || !e.target.closest || !e.target.closest('[data-pl-foot]')) return;
            if (typeof window.fccQuietKey === 'function') window.fccQuietKey(e, w.quietUntil);
        });
        // It opens under the pointer: the second press of a double click on whatever opened it
        // reaches nothing in it (Group 62.3's rule).
        if (typeof window.fccShieldNextPress === 'function') window.fccShieldNextPress();
        w.handle.panel.addEventListener('toggle', (e) => {
            if (e.target && e.target.matches && e.target.matches('[data-pl-ups]') && _w === w) w.upsOpen = e.target.open;
        }, true);
        // Its host closing takes it away (mountOverlay's host cascade): forget it too.
        if (host && host.addEventListener) host.addEventListener('hidden.bs.modal', () => { if (_w === w) _w = null; }, { once: true });
        render();
        if (live) loadLive(w); else loadPlan(w);
        return true;
    };

    // A queued place's window is up: its counts follow FCC's queue (inv_queue.js reads them with it).
    window.placeLabelsLive = () => !!(_w && _w.live);

    // Group 70d.3 (Derek, 2026-12-20, answer 6): the location window's one 🖨️ Print labels…
    // opens the window for the place it shows, over it (closed with it), the keyboard coming
    // back to the button.
    window.printCurrentLocationLabels = (btn) => {
        const v = document.getElementById('manage-loc-id');
        const id = v && v.value ? String(v.value) : '';
        if (!id) return;
        window.openPlaceLabels({ id, host: document.getElementById('manageModal'), from: btn || document.activeElement });
    };
    window.closePlaceLabelsForScan = () => { if (_w) close(); };

    // --- its look ------------------------------------------------------------------------------------

    function ensureStyle() {
        if (document.getElementById(STYLE_ID) || !document.head) return;
        const st = document.createElement('style');
        st.id = STYLE_ID;
        st.textContent = `
.fcc-pl-panel { background:#212529; color:#fff; border:1px solid #495057; border-radius:.5rem; width:min(68rem, 96vw);
    max-height:calc(100vh - 2.5rem); display:flex; flex-direction:column; box-shadow:0 .5rem 2rem rgba(0,0,0,.6); }
.fcc-pl-head { display:flex; align-items:center; gap:.75rem; padding:.75rem 1rem; background:#ffc107; color:#212529;
    font-weight:700; font-size:1.25rem; border-radius:.5rem .5rem 0 0; }
.fcc-pl-title { flex:1; min-width:0; overflow-wrap:anywhere; }
.fcc-pl-head .fcc-help-corner { position:static; }
/* On the yellow head, the ? reads dark, as on Bootstrap's yellow headers (global.css). */
.fcc-pl-head .fcc-help-btn { color:#212529; }
.fcc-pl-head .btn-close { opacity:.85; } .fcc-pl-head .btn-close:hover { opacity:1; }
.fcc-pl-head .fcc-help-btn:hover { background:rgba(0, 0, 0, .12); }
/* Leave these out in FCC's readable red on dark (#ff6b6b, Printer Status's ATTENTION): the
   app-wide outline red is 3.9:1 on a line's #2b3035. */
.fcc-pl-panel .btn-outline-danger { color:#ff6b6b; border-color:#ff6b6b; }
.fcc-pl-panel .btn-outline-danger:hover { color:#212529; background:#ff6b6b; border-color:#ff6b6b; }
.fcc-pl-body { padding:.75rem 1rem; overflow-y:auto; min-height:0; }
.fcc-pl-notice { margin:0 1rem .5rem; padding:.4rem .6rem; border:1px solid #ffc107; border-radius:.4rem; color:#ffda6a;
    font-size:var(--fcc-fs-small); }
/* The total sits beside its buttons while they leave it 18rem, else on a line of its own. */
.fcc-pl-foot { display:flex; flex-wrap:wrap; gap:.5rem; align-items:center; justify-content:flex-end; padding:.6rem 1rem;
    border-top:1px solid #495057; }
.fcc-pl-foot:empty { display:none; } .fcc-pl-foot .btn { white-space:nowrap; }
.fcc-pl-total { color:#dee2e6; flex:1 1 18rem; min-width:0; }
.fcc-pl-acts { display:flex; flex-wrap:wrap; justify-content:flex-end; align-items:center; gap:.5rem; min-width:0; }
.fcc-pl-sub { color:#ced4da; font-size:var(--fcc-fs-small); }
.fcc-pl-live { margin:0 0 .5rem; color:#9eeaf9; }
.fcc-pl-link { padding:0; border:0; background:none; color:inherit; font:inherit; text-decoration:underline; white-space:nowrap; }
.fcc-pl-link:hover { color:#fff; }
.fcc-pl-introline { display:flex; flex-wrap:wrap; align-items:center; gap:.5rem 1rem; margin-bottom:.75rem; }
.fcc-pl-intro { color:#dee2e6; margin:0; flex:1 1 24rem; }
.fcc-pl-topbtns, .fcc-pl-gbtns { display:flex; flex-wrap:wrap; gap:.4rem; margin-left:auto; justify-content:flex-end; }
.fcc-pl-topbtns .btn, .fcc-pl-gbtns .btn { white-space:nowrap; }
.fcc-pl-group { border:1px solid #495057; border-radius:.4rem; overflow:hidden; margin:0 0 .6rem calc(var(--pl-depth, 0) * 1rem); }
.fcc-pl-ghead { display:flex; flex-wrap:wrap; align-items:center; gap:.3rem .6rem; padding:.45rem .75rem; background:#2b3035; }
/* A place's id stays whole, and one longer than its whole line breaks in it. */
.fcc-pl-gname { min-width:0; } .fcc-pl-gid { display:inline-block; max-width:100%; overflow-wrap:anywhere; vertical-align:top; }
.fcc-pl-gown { color:#adb5bd; font-size:var(--fcc-fs-small); }
.fcc-pl-gsub { display:flex; align-items:center; gap:.6rem; padding:.35rem .75rem 0 2.1rem; }
.fcc-pl-tiles { display:grid; grid-template-columns:repeat(auto-fill, minmax(15rem, 1fr)); gap:.6rem; padding:.6rem .75rem .75rem; }
.fcc-pl-tile { margin:0; display:flex; flex-direction:column; align-items:center; gap:.35rem; padding:.4rem;
    border:1px solid #3a4046; border-radius:.35rem; background:#1b1e21; }
.fcc-pl-pic { display:block; width:100%; min-height:3rem; }
.fcc-pl-pic img { display:block; width:100%; background:#fff; color:#212529; border-radius:.2rem; }
.fcc-pl-nopic { display:block; padding:.4rem; color:#ffda6a; font-size:var(--fcc-fs-small); text-align:center; }
.fcc-pl-off .fcc-pl-pic img { opacity:.35; }
.fcc-pl-tcap { font-size:var(--fcc-fs-small); font-weight:700; color:#dee2e6; }
.fcc-pl-also, .fcc-pl-note { font-size:var(--fcc-fs-small); color:#ffda6a; text-align:center; }
.fcc-pl-tile figcaption { margin-top:auto; }
.fcc-pl-panel .btn[aria-disabled="true"] { opacity:.5; cursor:default; }
.fcc-pl-group:focus, .fcc-pl-introline:focus, .fcc-pl-spgroup:focus { outline:none; }
.fcc-pl-group:focus-visible, .fcc-pl-introline:focus-visible, .fcc-pl-spgroup:focus-visible { outline:2px solid #6edff6; outline-offset:-2px; }
.fcc-pl-qty { display:inline-flex; align-items:center; gap:.35rem; }
.fcc-pl-n { min-width:2rem; text-align:center; font-weight:700; }
.fcc-pl-off .fcc-pl-n { color:#adb5bd; }
.fcc-pl-spools > .fcc-pl-ghead { background:#233140; }
.fcc-pl-spgroup { border-top:1px solid #3a4046; } .fcc-pl-ghead2 { background:transparent; padding-left:1.5rem; }
.fcc-pl-spnote { margin:0; padding:.35rem .75rem; }
.fcc-pl-flagtxt, .fcc-pl-flag { color:#ffc107; }
.fcc-pl-ups summary { color:#ced4da; font-size:var(--fcc-fs-small); margin-bottom:.4rem; cursor:pointer; }
.fcc-pl-narrow { display:none; }
@media (pointer: coarse) {          /* a finger: 44 px, as the print queue's − and + */
    .fcc-pl-qty { gap:.15rem; } .fcc-pl-qty .btn { min-width:44px; min-height:44px; } .fcc-pl-n { min-width:1.7rem; }
    .fcc-pl-link { padding:.65rem .4rem; margin:-.65rem -.4rem; }     /* a finger's room, the line as it was */
}
@media (max-width: 575.98px) {
    .fcc-pl-wide { display:none !important; } .fcc-pl-narrow { display:inline; }
    .fcc-pl-group { margin-left:calc(var(--pl-depth, 0) * .5rem); }
    .fcc-pl-topbtns { margin-left:0; justify-content:flex-start; }
    .fcc-pl-gbtns .btn { padding-left:.4rem; padding-right:.4rem; }
    .fcc-pl-tiles { grid-template-columns:repeat(2, minmax(0, 1fr)); gap:.45rem; padding:.5rem; }
    .fcc-pl-tile { padding:.3rem; }
    .fcc-pl-foot .fcc-pl-total, .fcc-pl-acts { flex:1 1 100%; } .fcc-pl-foot .btn { flex:1 1 0; }
    .fcc-pl-foot [data-pl-main] { flex-basis:100%; order:3; }
}
`;
        document.head.appendChild(st);
    }
})();
