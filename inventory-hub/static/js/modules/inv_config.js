/* MODULE: CONFIG / ADMIN — L324 scaffold
 *
 * First inhabitant is the FilaBridge ↔ Spoolman Reconcile tool. Future
 * config sections (user preferences, choice cleanup launcher, build-info
 * viewer, etc.) drop into modals_config.html and add their own openers
 * here. The Bootstrap modal itself is reusable — we just rewrite the
 * relevant card-body when the user opens a section.
 */
console.log("🚀 Loaded Module: CONFIG");

(function () {
    const _esc = (s) => String(s == null ? '' : s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
    const _n = (n, what) => `${n} ${what}${Number(n) === 1 ? '' : 's'}`;
    // A change whose answer never came may have landed: the page says it can't tell (Group 73).
    const _noAnswer = "FCC didn't answer, so the page can't tell whether that was done. Press Load report again to see what it has.";
    // A question's own line for a scan it refused: the toast lies under the question.
    const _flashHtml = '<div data-q-flash role="alert" hidden class="px-3 pb-2" style="color:#ffc107;"></div>';
    const _flashOn = (root) => (msg) => {
        const line = root.querySelector('[data-q-flash]');
        if (line) { line.textContent = msg; line.hidden = !msg; }
    };
    // A press that closes its question keeps its double click's second one from what lay under it.
    const _closes = (fn) => (typeof window.fccClosingClick === 'function' ? window.fccClosingClick(fn) : fn);
    const _shield = () => { if (typeof window.fccShieldNextPress === 'function') window.fccShieldNextPress(); };
    window.fccQuestionFlash = { html: _flashHtml, on: _flashOn };      // Settings' import asks with it too

    // Group 50.6: a yes that changes many filaments asks here, opening on
    // Cancel (Derek, 2026-10-29: "more resistance on really important
    // things"). The browser's own confirm() opened on OK, and a held Enter
    // pressed the button AND that OK: once Enter presses a focused button, one
    // long press removed or purged a tag. Resolves true only for the yes.
    // Group 70c: `host` names the window it is asked over (Settings when left out: the 🛒
    // Queue's ❌ asks over its own window), and `arm` makes its yes wait out a double
    // click (window.armedClick: the question can open with its yes under the pointer), and
    // a pointer's yes shields the press after it (window.fccShieldNextPress). So does its
    // Cancel, wherever it is asked (the review of 70d.1: on a phone the second tap on Cancel
    // changed another label's count).
    // Its corner ? opens the help written for it (Settings' own; the Queue's ❌ questions
    // have none, so they draw none).
    const _dangerConfirm = ({ id, title, lines, yesLabel, host: hostId, arm }) => new Promise((resolve) => {
        const help = typeof window.fccCornerHelpHtml === 'function' ? window.fccCornerHelpHtml(id, 'question') : '';
        const body = `
            <div style="position:relative; background:#181818; color:#fff; border:2px solid #dc3545; border-radius:6px;
                        width:32.5rem; max-width:92vw; display:flex; flex-direction:column;">
                ${help}
                <div class="px-3 py-2 fw-bold" style="background:#1a1a1a; border-bottom:1px solid #dc3545; color:#ff8a8a;${help ? ' padding-right:2.5rem !important;' : ''}">${_esc(title)}</div>
                <div class="px-3 py-2" style="color:rgba(255,255,255,0.85); line-height:1.45;">
                    ${lines.map((l) => `<p class="mb-2">${_esc(l)}</p>`).join('')}
                </div>
                ${_flashHtml}
                <div class="d-flex justify-content-end gap-2 px-3 py-2" style="border-top:1px solid #333;">
                    <button type="button" class="btn btn-sm btn-secondary" data-dc="no">Cancel</button>
                    <button type="button" class="btn btn-sm btn-danger fw-bold" data-dc="yes">${_esc(yesLabel)}</button>
                </div>
            </div>`;
        const host = document.getElementById(hostId || 'configModal');
        let done = false;
        let handle = null;
        const onHostGone = () => answer(false);
        const answer = (yes) => {
            if (done) return;
            done = true;
            if (host) host.removeEventListener('hidden.bs.modal', onHostGone);
            if (handle) handle.cleanup();
            resolve(yes);
        };
        handle = window.mountOverlay({
            id,
            content: body,
            tier: 'confirm',   // above the configModal
            host: host || undefined,
            initialFocus: '[data-dc="no"]',
            onEscape: () => answer(false),
        });
        if (host) host.addEventListener('hidden.bs.modal', onHostGone);
        // A scan never acts behind it (Group 73): refused, and said, until it is answered.
        if (typeof window.fccHoldScans === 'function') {
            window.fccHoldScans({
                title, element: handle.element,
                hint: `Answer the question on screen first: ${yesLabel}, or Cancel`,
                cancel: () => answer(false),
                flash: _flashOn(handle.element),
            });
        }
        handle.panel.querySelector('[data-dc="no"]').addEventListener('click', (e) => {
            if (e && e.detail && typeof window.fccShieldNextPress === 'function') window.fccShieldNextPress();
            answer(false);
        });
        const yes = (e) => {
            if (arm && e && e.detail !== 0 && typeof window.fccShieldNextPress === 'function') window.fccShieldNextPress();
            answer(true);
        };
        handle.panel.querySelector('[data-dc="yes"]').addEventListener('click',
            arm && typeof window.armedClick === 'function'
                ? window.armedClick(yes, typeof window.questionArmMs === 'function' ? window.questionArmMs() : 700) : yes);
    });
    // Group 70b.3: Settings' label printers ask the same way (New token…, Remove…).
    window.settingsDangerConfirm = _dangerConfirm;

    // A label scanned with the keyboard in one of this window's boxes goes on as a scan, and
    // the box keeps its text (Group 73: in Type a new tag name… the scan's Enter added the
    // label to Spoolman as a tag). The label printers' boxes have their own (inv_label_print.js).
    let _captureOn = false;
    const _captureScans = () => {
        if (_captureOn || typeof window.installFieldScanCapture !== 'function') return;
        _captureOn = true;
        window.installFieldScanCapture({
            labels: true,
            match: (el) => !!el && el.tagName === 'INPUT' && ['text', 'number'].includes(el.type)
                && !!el.closest && !!el.closest('#configModal') && !el.closest('#config-label-printers'),
        });
        // Its dropdowns take no letter as type-ahead, so a scan never picks a choice (text_size.js's rule).
        document.getElementById('configModal').addEventListener('keydown', (e) => {
            if (e.target.tagName === 'SELECT' && e.key.length === 1 && !e.ctrlKey && !e.altKey && !e.metaKey) e.preventDefault();
        });
    };

    window.openConfigModal = () => {
        const el = document.getElementById('configModal');
        if (!el) return;
        _captureScans();
        if (!window.modals) window.modals = {};
        if (!window.modals.configModal) {
            window.modals.configModal = new bootstrap.Modal(el);
        }
        // Populate the Build Info section every open (cheap, and it picks
        // up whatever .build_info is current — the version-badge re-read
        // we added in L42 round 2 already covers this server-side).
        const badge = document.getElementById('fcc-build-version');
        const buildBox = document.getElementById('config-build-info');
        if (buildBox && badge) {
            const sha = badge.dataset.buildCommitSha || '(unresolved)';
            const ts = parseInt(badge.dataset.buildCommitTs || '0', 10);
            const mtime = parseFloat(badge.dataset.buildMtime || '0');
            const fmtTs = (u) => {
                if (!u) return '(unknown)';
                const d = new Date(u * 1000);
                const pad = (n) => String(n).padStart(2, '0');
                return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())} `
                    + `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
            };
            buildBox.innerHTML = `
                <div>Commit SHA: <span style="color:#0ff;">${_esc(sha)}</span></div>
                <div>Commit time: ${_esc(fmtTs(ts))}</div>
                <div>Source mtime: ${_esc(fmtTs(mtime))}</div>
            `;
        }
        // L18 Phase 1 — paint the schema-driven settings card on every open.
        if (window.renderConfigSettings) window.renderConfigSettings();
        // L18 Phase 3 — the printer_map (toolhead) editor.
        if (window.renderPrinterMap) window.renderPrinterMap();
        // Group 70b.3 — the label printers (inv_label_print.js).
        if (window.renderLabelPrinters) window.renderLabelPrinters();
        // Group 70c — what a location's label set prints, kind by kind (inv_label_sets.js).
        if (window.renderLabelSetKinds) window.renderLabelSetKinds();
        // Group 71.5 — the color of each kind of location's badge (inv_type_colors.js).
        if (window.renderTypeColors) window.renderTypeColors();
        // L18 Phase 4 — wire the import/export controls (once).
        if (window.wireImportExport) window.wireImportExport();
        window.modals.configModal.show();
    };

    // --- FILAMENT ATTRIBUTES MANAGER (L58) ---
    // In-module state:
    //   report   — cached /report payload (choices, filaments, counts)
    //   selected — checked-row filament ids (Set, survives table re-render
    //              within a scan, dropped on re-scan to drop stale ids)
    //   filter   — free-text search string for the filter bar; matches
    //              against id/vendor/material/name/attribute substrings
    const _attrs = { report: null, selected: new Set(), filter: '' };

    const _attrsMatchesFilter = (f, needle) => {
        if (!needle) return true;
        const hay = [
            String(f.id), f.vendor, f.material, f.name,
            (f.attributes || []).join(' '),
        ].join(' ').toLowerCase();
        return hay.includes(needle);
    };

    // What the filter lets through.
    const _attrsShown = () => {
        const needle = (_attrs.filter || '').toLowerCase();
        return needle ? _attrs.report.filaments.filter(f => _attrsMatchesFilter(f, needle)) : _attrs.report.filaments;
    };
    // The filter's part of the table: its rows, how many, and the box that ticks them all. Never
    // the filter's own box: drawn again at each key, it kept a slower scan as its text, and a fast
    // one left the list filtered by a box that read empty (Group 73).
    const _attrsRenderRows = () => {
        const body = document.getElementById('config-attrs-rows');
        if (!body || !_attrs.report) return;
        const shown = _attrsShown();
        body.innerHTML = shown.map(f => {
            const checked = _attrs.selected.has(f.id) ? 'checked' : '';
            // Don't use Bootstrap's text-muted (#6c757d) — sits at ~1.4:1
            // against our dark backgrounds. Same WCAG-AA-bound contrast pitfall
            // pinned in inv_printer_status.js / test_contrast_guard.
            const archived = f.archived ? '<span class="badge bg-dark ms-1" style="color:rgba(255,255,255,0.65);">archived</span>' : '';
            const attrs = (f.attributes || []).map(a => `<span class="badge bg-info text-dark me-1">${_esc(a)}</span>`).join('') || '<span class="small" style="color:rgba(255,255,255,0.55);">—</span>';
            return `
                <tr data-fid="${f.id}">
                    <td><input type="checkbox" class="config-attrs-row-cb" data-fid="${f.id}" ${checked}></td>
                    <td><b>#${f.id}</b> ${archived}</td>
                    <td>${_esc(f.vendor)}</td>
                    <td>${_esc(f.material)}</td>
                    <td>${_esc(f.name)}</td>
                    <td>${attrs}</td>
                </tr>`;
        }).join('') || '<tr><td colspan="6" class="text-center small" style="color:rgba(255,255,255,0.6);">no matches</td></tr>';
        document.getElementById('config-attrs-visible').textContent =
            `${shown.length}/${_attrs.report.filaments.length} visible${_attrs.filter ? ` for "${_attrs.filter}"` : ''}`;
        document.getElementById('config-attrs-filter-clear').classList.toggle('d-none', !_attrs.filter);
        document.getElementById('config-attrs-select-all').checked = shown.length > 0
            && shown.every(f => _attrs.selected.has(f.id));
    };

    const _attrsRenderTable = () => {
        const host = document.getElementById('config-attrs-results');
        if (!host || !_attrs.report) return;
        const { choices, filaments, counts } = _attrs.report;
        const hiddenChoices = _attrs.report.hidden_choices || [];
        const affectedRecords = _attrs.report.affected_records || 0;
        const total = filaments.length;
        // Choices manager — schema-level. Each chip carries a visible
        // red ✕ button so the "click to remove this tag" affordance is
        // obvious. Background tone of the chip itself scales with usage so
        // unused (safe-to-remove) choices look muted vs in-use choices.
        //
        // Group 36 — ✕ now HIDES rather than purging. Spoolman cannot drop one
        // option from a choice field, so a real removal means deleting and
        // recreating the whole field and rewriting every attribute-bearing
        // record. That migration was firing on one click of this 18px button,
        // and a single transport blip during it was permanent data loss.
        // Hiding strips the tag from its carriers and suppresses the choice
        // locally — reversible, and it touches only the records that have it.
        // Purging is still available, from the Hidden strip below.
        const choiceChips = choices.map(c => {
            const n = counts[c] || 0;
            const usageTitle = n
                ? `On ${_n(n, 'filament')}`
                : 'On no filament';
            const chipBg = n ? 'background:#0d6efd; color:#fff;' : 'background:#444; color:#bbb;';
            return `<span class="config-attrs-choice-chip d-inline-flex align-items-center me-2 mb-2"
                          title="${usageTitle}"
                          style="${chipBg} padding:0.25rem 0.5rem; border-radius:4px; font-size:0.85rem;">
                <span class="fw-bold">${_esc(c)}</span>
                <span class="ms-2" style="opacity:0.85;">${n}</span>
                <button type="button" class="btn btn-sm config-attrs-rm-choice ms-2 p-0 d-inline-flex align-items-center justify-content-center"
                        data-choice="${_esc(c)}" data-usage="${n}"
                        title="Take this tag off every filament and hide it. ↩ unhide offers it again, on no filament."
                        style="width:1.125rem; height:1.125rem; line-height:1; background:#dc3545; color:#fff; border:none; border-radius:3px; font-weight:bold;">✕</button>
            </span>`;
        }).join('');
        // Hidden strip — the escape hatch back out of a hide, and the ONLY
        // route to the destructive purge. Reaching purge through hide is a
        // deliberate safety property: by the time it is offered, the tag has
        // already been stripped from every carrier, so the migration has
        // nothing left to lose on those records.
        const hiddenChips = hiddenChoices.map(c => `
            <span class="config-attrs-hidden-chip d-inline-flex align-items-center me-2 mb-2"
                  title="Hidden in FCC, still in Spoolman."
                  style="background:#2b2b2b; color:#999; border:1px dashed #666; padding:0.25rem 0.5rem; border-radius:4px; font-size:0.85rem;">
                <span class="fw-bold" style="text-decoration:line-through;">${_esc(c)}</span>
                <button type="button" class="btn btn-sm config-attrs-unhide-choice ms-2 py-0 px-1"
                        data-choice="${_esc(c)}" title="Show this tag again"
                        style="font-size:var(--fcc-fs-label); line-height:1.4; background:#198754; color:#fff; border:none; border-radius:3px;">↩ unhide</button>
                <button type="button" class="btn btn-sm config-attrs-purge-choice ms-1 py-0 px-1"
                        data-choice="${_esc(c)}"
                        title="Delete it from Spoolman for good: every filament's tags are written again."
                        style="font-size:var(--fcc-fs-label); line-height:1.4; background:#6c757d; color:#fff; border:none; border-radius:3px;">🗑 purge</button>
            </span>`).join('');
        const choiceOpts = choices.map(c => `<option value="${_esc(c)}">${_esc(c)}</option>`).join('');
        const selCount = _attrs.selected.size;
        host.innerHTML = `
            <!-- SECTION 1: Choices manager (schema-level add/remove). -->
            <div class="p-3 mb-3 border rounded" style="border-color:#0d6efd!important; background:rgba(13,110,253,0.08);">
                <div class="d-flex justify-content-between align-items-center mb-2">
                    <h6 class="mb-0 text-info fw-bold">🛠 Choices Manager <span class="badge bg-secondary ms-1">${choices.length}</span></h6>
                    <span class="small" style="color:rgba(255,255,255,0.7);">Add a tag, or take one off every filament that has it.</span>
                </div>
                <div class="mb-2">${choiceChips || '<i class="small" style="color:rgba(255,255,255,0.6);">(no choices defined yet — add one below)</i>'}</div>
                ${hiddenChoices.length ? `
                <div class="mb-2 pt-2" style="border-top:1px dashed #444;">
                    <div class="small mb-1" style="color:rgba(255,255,255,0.6);">
                        Hidden <span class="badge bg-secondary">${hiddenChoices.length}</span>
                        : hidden in FCC, still in Spoolman.
                    </div>
                    ${hiddenChips}
                </div>` : ''}
                <div class="d-flex flex-wrap align-items-center gap-2">
                    <input type="text" id="config-attrs-add-input" class="form-control form-control-sm bg-dark text-white border-secondary"
                           placeholder="Type a new tag name…" autocomplete="off" style="max-width: 280px;">
                    <button class="btn btn-sm btn-success fw-bold" id="config-attrs-add-btn">＋ Add new tag</button>
                    <button class="btn btn-sm btn-outline-warning" id="config-attrs-sweep-btn"
                            title="Lists the tags no filament has, to delete them from Spoolman.">🧹 Sweep unused</button>
                </div>
            </div>

            <!-- SECTION 2: Per-filament bulk editor. -->
            <div class="p-3 border rounded" style="border-color:#ffc107!important; background:rgba(255,193,7,0.06);">
                <div class="d-flex justify-content-between align-items-center mb-2">
                    <h6 class="mb-0 text-warning fw-bold">📋 Per-Filament Bulk Editor</h6>
                    <span class="small" style="color:rgba(255,255,255,0.7);"><b>${total}</b> filament(s) loaded</span>
                </div>
                <div class="d-flex flex-wrap align-items-center gap-2 mb-2">
                    <input type="text" id="config-attrs-filter" class="form-control form-control-sm bg-dark text-white border-secondary"
                           placeholder="🔎 Filter by id / vendor / material / name / attribute…"
                           value="${_esc(_attrs.filter)}" autocomplete="off" style="max-width: 380px;">
                    <span class="small" id="config-attrs-visible" style="color:rgba(255,255,255,0.7);"></span>
                    <button type="button" class="btn btn-sm btn-outline-secondary d-none" id="config-attrs-filter-clear">clear</button>
                </div>
                <div class="d-flex flex-wrap align-items-center gap-2 mb-2 p-2 rounded" style="background:rgba(0,0,0,0.35);">
                    <span class="small text-warning fw-bold">Apply to <span id="config-attrs-sel-count">${selCount}</span> selected:</span>
                    <select id="config-attrs-bulk-choice" class="form-select form-select-sm bg-dark text-white border-secondary" style="width: auto;">
                        ${choiceOpts}
                    </select>
                    <button class="btn btn-sm btn-success" id="config-attrs-bulk-add" ${selCount ? '' : 'disabled'}>＋ Add to selected</button>
                    <button class="btn btn-sm btn-warning" id="config-attrs-bulk-remove" ${selCount ? '' : 'disabled'}>− Remove from selected</button>
                </div>
                <div style="max-height: 40vh; overflow-y: auto;">
                    <table class="table table-sm table-dark table-hover align-middle mb-0">
                        <thead>
                            <tr>
                                <th style="width:32px;"><input type="checkbox" id="config-attrs-select-all"></th>
                                <th>ID</th>
                                <th>Vendor</th>
                                <th>Material</th>
                                <th>Name</th>
                                <th>Attributes</th>
                            </tr>
                        </thead>
                        <tbody id="config-attrs-rows"></tbody>
                    </table>
                </div>
            </div>
        `;

        _attrsRenderRows();
        document.getElementById('config-attrs-rows').addEventListener('change', (e) => {
            const fid = parseInt(e.target.dataset.fid, 10);
            if (e.target.checked) _attrs.selected.add(fid);
            else _attrs.selected.delete(fid);
            _attrsUpdateSelCount();
        });
        // Select-all operates on the currently-visible (filtered) rows so
        // the user can narrow with the search box then check-all without
        // accidentally pulling in records they can't see.
        document.getElementById('config-attrs-select-all').addEventListener('change', (e) => {
            _attrsShown().forEach(f => (e.target.checked ? _attrs.selected.add(f.id) : _attrs.selected.delete(f.id)));
            _attrsRenderRows();
            _attrsUpdateSelCount();
        });

        // Search filter — re-renders on every keystroke. With ~200 rows
        // it's snappy enough not to need a debounce.
        const filterEl = document.getElementById('config-attrs-filter');
        filterEl.addEventListener('input', () => { _attrs.filter = filterEl.value; _attrsRenderRows(); });
        document.getElementById('config-attrs-filter-clear').addEventListener('click', () => {
            filterEl.value = _attrs.filter = '';
            _attrsRenderRows();
            filterEl.focus();
        });

        // Bulk add/remove on selected rows.
        const choiceEl = document.getElementById('config-attrs-bulk-choice');
        const apply = (which) => {
            const choice = choiceEl ? choiceEl.value : '';
            if (!choice) {
                window.showToast && window.showToast('Pick a tag first', 'warning', 4000);
                return;
            }
            window.configAttrsBulkApply(which, choice);
        };
        const addBtn = document.getElementById('config-attrs-bulk-add');
        const remBtn = document.getElementById('config-attrs-bulk-remove');
        if (addBtn) addBtn.addEventListener('click', () => apply('add'));
        if (remBtn) remBtn.addEventListener('click', () => apply('remove'));

        // Schema-side: add new choice.
        const newInput = document.getElementById('config-attrs-add-input');
        const newBtn = document.getElementById('config-attrs-add-btn');
        const doAdd = () => {
            const val = (newInput && newInput.value || '').trim();
            if (!val) {
                window.showToast && window.showToast('Type a name first', 'warning', 4000);
                return;
            }
            window.configAttrsAddChoice(val);
        };
        if (newBtn) newBtn.addEventListener('click', doAdd);
        if (newInput) newInput.addEventListener('keypress', (e) => {
            if (e.key !== 'Enter') return;
            // A scan's Enter adds no tag (Group 73): its label goes on as a scan (_captureScans).
            if (typeof window.enterIsAScan === 'function' && window.enterIsAScan()) return;
            e.preventDefault();
            doAdd();
        });

        // Schema-side: sweep unused choices.
        const sweepBtn = document.getElementById('config-attrs-sweep-btn');
        if (sweepBtn) sweepBtn.addEventListener('click', () => {
            window.configAttrsSweepUnused();
        });

        // Schema-side: remove a choice from the field. Server gates with
        // a confirmation step when usage > 0; it asks in _dangerConfirm's
        // overlay (above the Admin modal, opening on Cancel).
        host.querySelectorAll('.config-attrs-rm-choice').forEach(btn => {
            btn.addEventListener('click', (e) => {
                e.stopPropagation();
                const c = btn.dataset.choice;
                const usage = parseInt(btn.dataset.usage || '0', 10);
                if (!c) return;
                // Group 36 — the confirm now describes what actually happens.
                // It used to warn only when usage > 0, so removing an unused
                // tag fired a ~150-record schema migration with NO confirmation
                // at all. Hiding is cheap and reversible, but the user should
                // still know the tag leaves every record that carries it.
                _dangerConfirm({
                    id: 'fcc-attr-remove-confirm',
                    title: `Remove the tag "${c}"?`,
                    lines: usage > 0
                        ? [`It comes off ${_n(usage, 'filament')} and is hidden in FCC.`,
                            'Spoolman keeps the tag, and ↩ unhide offers it again, but not on those filaments.']
                        : ['No filament has it. It is hidden in FCC.',
                            'Spoolman keeps the tag, and ↩ unhide offers it again.'],
                    yesLabel: 'Remove tag',
                    arm: true,
                }).then((ok) => { if (ok) window.configAttrsRemoveChoice(c, true); });
            });
        });

        host.querySelectorAll('.config-attrs-unhide-choice').forEach(btn => {
            btn.addEventListener('click', (e) => {
                e.stopPropagation();
                if (btn.dataset.choice) window.configAttrsUnhideChoice(btn.dataset.choice);
            });
        });

        host.querySelectorAll('.config-attrs-purge-choice').forEach(btn => {
            btn.addEventListener('click', (e) => {
                e.stopPropagation();
                const c = btn.dataset.choice;
                if (!c) return;
                // State the real cost. This is the one path that still runs the
                // destructive DELETE + recreate + restore-every-record cycle.
                _dangerConfirm({
                    id: 'fcc-attr-purge-confirm',
                    title: `Delete the tag "${c}" from Spoolman?`,
                    lines: [
                        "Spoolman can't drop one tag alone, so FCC sets its tag list up again without it " +
                        `and writes the tags of ${_n(affectedRecords, 'filament')} back.`,
                        "It saves a copy on disk first, and names any filament it couldn't write back.",
                        'Hiding it, already done, is enough for FCC: delete it only when it has to go from Spoolman too.',
                    ],
                    yesLabel: 'Delete it from Spoolman',
                    arm: true,
                }).then((ok) => { if (ok) window.configAttrsPurgeChoice(c); });
            });
        });
    };

    const _attrsUpdateSelCount = () => {
        const lbl = document.getElementById('config-attrs-sel-count');
        if (lbl) lbl.textContent = String(_attrs.selected.size);
        const addBtn = document.getElementById('config-attrs-bulk-add');
        const remBtn = document.getElementById('config-attrs-bulk-remove');
        const hasSel = _attrs.selected.size > 0;
        if (addBtn) addBtn.disabled = !hasSel;
        if (remBtn) remBtn.disabled = !hasSel;
    };

    // --- RESTORE SPOOLMAN FIELD ORDER (L318) ---
    // Preview-then-apply flow. The Preview button hits the endpoint with
    // ?dry_run=true so the user sees the exact list of moves before any
    // write to Spoolman happens. Apply only fires after the user clicks
    // the second button. Derek 2026-05-28 explicitly wanted assurance
    // that this can't lose field data; the dry-run is the safety net.

    const _renderRestoreSummary = (d, mode) => {
        const sum = d.summary || { filament: {}, spool: {} };
        const renderEntityRow = (label, s) => {
            const errors = Array.isArray(s.errors) ? s.errors : [];
            const moved = mode === 'apply' ? (s.updated || 0) : (s.would_update || 0);
            const movedLabel = mode === 'apply' ? 'moved' : 'will move';
            const errHtml = errors.length
                ? `<ul class="small mb-0 mt-1" style="color:#ff8a8a;">${errors.map(e => `<li>${_esc(e)}</li>`).join('')}</ul>`
                : '';
            // Per-field change table — what's actually going to move, by name.
            const changes = Array.isArray(s.changes) ? s.changes : [];
            const changesHtml = changes.length
                ? `
                    <div class="small mt-1" style="color: rgba(255,255,255,0.85);">
                        <table class="table table-dark table-sm table-bordered mb-0" style="font-size:var(--fcc-fs-small);">
                            <thead>
                                <tr>
                                    <th>Field</th>
                                    <th style="width:5rem;">From</th>
                                    <th style="width:5rem;">To</th>
                                </tr>
                            </thead>
                            <tbody>
                                ${changes.map(c => `
                                    <tr>
                                        <td>${_esc(c.name || c.key)} <span class="text-secondary">(<code>${_esc(c.key)}</code>)</span></td>
                                        <td><span class="badge bg-secondary">${c.from_order}</span></td>
                                        <td><span class="badge bg-info text-dark">${c.to_order}</span></td>
                                    </tr>
                                `).join('')}
                            </tbody>
                        </table>
                    </div>`
                : '';
            return `
                <li class="mb-2">
                    <b>${_esc(label)}:</b>
                    ${moved} ${movedLabel}, ${s.skipped || 0} ${mode === 'apply' ? 'left where they are' : 'stay where they are'}${errors.length ? `, ${_n(errors.length, 'error')}` : ''}
                    ${errHtml}
                    ${changesHtml}
                </li>`;
        };
        const movedTotal = mode === 'apply'
            ? ((sum.filament.updated || 0) + (sum.spool.updated || 0))
            : ((sum.filament.would_update || 0) + (sum.spool.would_update || 0));
        const alertClass = d.success
            ? (movedTotal > 0 ? (mode === 'apply' ? 'alert-success' : 'alert-warning') : 'alert-info')
            : 'alert-danger';
        let headline;
        if (!d.success) {
            headline = mode === 'apply' ? '⚠️ Some fields could not be moved: see below'
                : "⚠️ FCC couldn't read every field: see below. Nothing is moved yet.";
        } else if (movedTotal === 0) {
            headline = "ℹ️ Already in FCC's order: nothing to move";
        } else if (mode === 'apply') {
            headline = `✅ Done: ${_n(movedTotal, 'field')} moved`;
        } else {
            headline = `👀 Preview: ${_n(movedTotal, 'field')} will move`;
        }
        const applyBtn = (mode === 'preview' && d.success && movedTotal > 0)
            ? `<div class="mt-2 d-flex gap-2">
                    <button class="btn btn-sm btn-warning fw-bold"
                            onclick="window.configRestoreFieldOrderApply()">
                        ✅ Apply ${movedTotal} change${movedTotal === 1 ? '' : 's'}
                    </button>
                    <button class="btn btn-sm btn-outline-light"
                            onclick="window.configRestoreFieldOrderReset()">
                        Cancel
                    </button>
               </div>`
            : '';
        return `
            <div class="alert ${alertClass} py-2 mb-0">
                <div class="fw-bold mb-1">${headline}</div>
                <ul class="small mb-0 ps-3">
                    ${renderEntityRow('Filament fields', sum.filament || {})}
                    ${renderEntityRow('Spool fields', sum.spool || {})}
                </ul>
                ${applyBtn}
            </div>`;
    };

    window.configRestoreFieldOrder = async () => {
        // Default click = PREVIEW (dry_run). Apply is a separate explicit
        // action after the user reviews the proposed changes.
        const host = document.getElementById('config-restore-field-order-results');
        const btn = document.getElementById('btn-config-restore-field-order');
        if (!host) return;
        host.innerHTML = `<div class="text-info small"><span class="spinner-border spinner-border-sm me-2"></span>Loading preview…</div>`;
        if (btn) btn.disabled = true;
        try {
            const r = await fetch('/api/spoolman/restore_field_order?dry_run=true',
                                  { method: 'POST' });
            const d = await r.json();
            host.innerHTML = _renderRestoreSummary(d, 'preview');
        } catch (e) {
            host.innerHTML = `<div class="alert alert-danger py-2 mb-0">FCC didn't answer, so there is nothing to show. Try again in a moment.</div>`;
        } finally {
            if (btn) btn.disabled = false;
        }
    };

    window.configRestoreFieldOrderApply = async () => {
        const host = document.getElementById('config-restore-field-order-results');
        if (!host) return;
        host.innerHTML = `<div class="text-info small"><span class="spinner-border spinner-border-sm me-2"></span>Applying changes to Spoolman…</div>`;
        try {
            const r = await fetch('/api/spoolman/restore_field_order',
                                  { method: 'POST' });
            const d = await r.json();
            host.innerHTML = _renderRestoreSummary(d, 'apply');
        } catch (e) {
            host.innerHTML = `<div class="alert alert-danger py-2 mb-0">FCC didn't answer, so the page can't tell whether they moved. Press Preview changes again to see.</div>`;
        }
    };

    window.configRestoreFieldOrderReset = () => {
        const host = document.getElementById('config-restore-field-order-results');
        if (host) {
            host.innerHTML = `<div class="small" style="color: rgba(255,255,255,0.6);">
                Click <b>Preview changes</b> to start.
            </div>`;
        }
    };

    let _reportAsk = 0;        // the newest report draws: an older one left out a tag added since
    window.configAttrsScan = async () => {
        const ask = ++_reportAsk;
        const host = document.getElementById('config-attrs-results');
        const btn = document.getElementById('btn-config-attrs-scan');
        if (!host) return;
        host.innerHTML = `<div class="text-info small"><span class="spinner-border spinner-border-sm me-2"></span>Loading filament attributes report…</div>`;
        if (btn) btn.disabled = true;
        try {
            const { body: d, why } = await window.fccRead('/api/filament_attributes/report', "the tags can't be listed");
            if (ask !== _reportAsk) return;
            if (why || !d.success) {
                host.innerHTML = `<div class="alert alert-danger py-2 mb-0">${_esc(why || d.msg || "FCC couldn't read the tags. Try again in a moment.")}</div>`;
                return;
            }
            _attrs.report = d;
            const stillValid = new Set(d.filaments.map(f => f.id));
            _attrs.selected = new Set([..._attrs.selected].filter(id => stillValid.has(id)));
            _attrsRenderTable();
        } catch (e) {
            console.error('Tag report', e);
            host.innerHTML = '<div class="alert alert-danger py-2 mb-0">FCC\'s answer couldn\'t be read, so the tags can\'t be listed. Try again in a moment.</div>';
        } finally {
            if (btn && ask === _reportAsk) btn.disabled = false;
        }
    };

    window.configAttrsBulkApply = async (which, choice) => {
        const ids = [..._attrs.selected];
        if (!ids.length) return;
        const body = { filament_ids: ids };
        body[which] = [choice];
        try {
            const r = await fetch('/api/filament_attributes/bulk_set', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
            });
            let d = null;
            try { d = await r.json(); } catch (_) { d = null; }
            if (!d || !d.success) {
                // Group 67.5: the server's words. When every filament failed it toasted
                // "Bulk-set failed: unknown"; now its msg names them and says why.
                const why = (d && d.msg)
                    || (d && d.failed_words && `Couldn't change ${d.failed_words}.`)
                    || `FCC answered HTTP ${r.status}, so no tag was changed.`;
                window.showToast && window.showToast(why, 'error', 7000);
                return;
            }
            const verb = which === 'add' ? 'added to' : 'removed from';
            const errs = d.errors || [];
            // Group 67.5: a partial names the filaments that failed and why (it only
            // counted them).
            const errMsg = errs.length
                ? ` ⚠️ Couldn't change ${d.failed_words || `${errs.length} filament(s)`}.`
                : '';
            window.showToast && window.showToast(
                `"${choice}" ${verb} ${d.updated} filament(s)` + (d.unchanged ? `, ${d.unchanged} unchanged` : '') + errMsg,
                errs.length ? 'warning' : 'success',
                errs.length ? 7000 : 4000,
            );
            window.configAttrsScan();
        } catch (e) {
            // No answer: FCC may have changed some filaments, so the list is read again.
            window.showToast && window.showToast(
                "FCC didn't answer the bulk change, so it can't say which filaments changed: the list is read again.",
                'error', 7000);
            window.configAttrsScan();
        }
    };

    window.configAttrsAddChoice = async (choice) => {
        try {
            const r = await fetch('/api/filament_attributes/add_choice', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ choice }),
            });
            const d = await r.json();
            if (!d.success) {
                window.showToast && window.showToast(d.msg || `The tag "${choice}" wasn't added.`, 'error', 7000);
                return;
            }
            window.showToast && window.showToast(`Added the tag "${choice}"`, 'success', 4000);
            // Refresh so the new choice appears in the bulk-set picker.
            window.configAttrsScan();
        } catch (e) {
            window.showToast && window.showToast(_noAnswer, 'error', 7000);
        }
    };

    // Sweep zero-usage choices. Two-step server round-trip: first call
    // (no force) returns the preview list; second call (force=true,
    // choices=[subset]) commits the DELETE+POST recreate for the
    // user-selected subset. The preview→select→commit flow lets the user
    // keep individual currently-unused tags (e.g. "For Infill" they're
    // about to re-apply but haven't yet).
    //
    // UI: mountOverlay-based styled dialog with per-tag checkboxes, NOT
    // a browser confirm(). CLAUDE.md "Inline overlays MUST route through
    // window.mountOverlay()" — same focus/z-index/host-cascade guarantees
    // every other inline overlay in the app gets.
    window.configAttrsSweepUnused = async () => {
        let unused = [];
        let affected = 0;
        try {
            const r = await fetch('/api/filament_attributes/sweep_unused', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({}),
            });
            const d = await r.json();
            if (!d.success) {
                window.showToast && window.showToast(`Sweep preview failed: ${d.msg || 'unknown'}`, 'error', 7000);
                return;
            }
            unused = d.unused || [];
            affected = d.affected_records || 0;
        } catch (e) {
            window.showToast && window.showToast("FCC didn't answer, so it couldn't look for unused tags. Try again in a moment.", 'error', 7000);
            return;
        }
        if (!unused.length) {
            window.showToast && window.showToast('Every tag FCC shows is on a filament: nothing to sweep.', 'info', 4000);
            return;
        }

        const rows = unused.map(c => `
            <label class="d-flex align-items-center px-3 py-2 border-bottom border-secondary"
                   style="cursor:pointer; user-select:none;">
                <input type="checkbox" class="form-check-input me-3 sweep-overlay-cb"
                       data-choice="${_esc(c)}" checked>
                <span class="fw-bold text-info">${_esc(c)}</span>
                <span class="ms-auto small" style="color:rgba(255,255,255,0.65);">0 filaments</span>
            </label>
        `).join('');

        const body = `
            <div style="background:#181818; color:#fff; border:2px solid #ffc107; border-radius:6px;
                        width:32.5rem; max-width:92vw; max-height:80vh; display:flex; flex-direction:column;
                        box-shadow:0 0 24px rgba(255,193,7,0.35);">
                <div class="d-flex justify-content-between align-items-center px-3 py-2"
                     style="background:#1a1a1a; border-bottom:1px solid #ffc107;">
                    <h6 class="m-0 fw-bold text-warning">🧹 Sweep Unused Tags</h6>
                    ${typeof window.fccHeaderHelpHtml === 'function' ? window.fccHeaderHelpHtml('fcc-sweep-unused-overlay', 'question') : ''}
                    <button type="button" class="btn-close btn-close-white ms-2" id="sweep-overlay-cancel-x"
                            aria-label="Close"></button>
                </div>
                <div class="px-3 py-2 small" style="color:rgba(255,255,255,0.78); border-bottom:1px solid #333;">
                    <b>No filament</b> has these tags. Untick the ones to keep: a swept tag is gone from
                    Spoolman, and you'd have to add it again by its name.
                    <div class="mt-1" style="color:#ffc107;">
                        ⚠️ FCC sets Spoolman's tag list up again and writes the tags of
                        <b>${_n(affected, 'filament')}</b> back. It saves a copy on disk first.
                    </div>
                </div>
                <div class="d-flex align-items-center px-3 py-2" style="background:#1f1f1f;">
                    <button type="button" class="btn btn-sm btn-outline-info" id="sweep-overlay-all">Select all</button>
                    <button type="button" class="btn btn-sm btn-outline-secondary ms-2" id="sweep-overlay-none">Select none</button>
                    <span class="ms-auto small" style="color:rgba(255,255,255,0.7);">
                        <span id="sweep-overlay-count">${unused.length}</span> / ${unused.length} selected
                    </span>
                </div>
                <div id="sweep-overlay-rows" style="flex:1 1 auto; overflow-y:auto; background:#141414;">
                    ${rows}
                </div>
                ${_flashHtml.replace('pb-2', 'py-2')}
                <div class="d-flex justify-content-end gap-2 px-3 py-2"
                     style="background:#1a1a1a; border-top:1px solid #333;">
                    <button type="button" class="btn btn-sm btn-secondary" id="sweep-overlay-cancel">Cancel</button>
                    <button type="button" class="btn btn-sm btn-warning fw-bold" id="sweep-overlay-commit">
                        🧹 Sweep selected
                    </button>
                </div>
            </div>
        `;

        const configModal = document.getElementById('configModal');
        const handle = window.mountOverlay({
            id: 'fcc-sweep-unused-overlay',
            content: body,
            tier: 'confirm',  // sits above the configModal
            host: configModal,  // cleanup on host close
            // Opens on Cancel (Group 50.6): the sweep rewrites every filament
            // record, so a stray or held Enter must not start it.
            initialFocus: '#sweep-overlay-cancel',
            occlude: ['select'],
            onEscape: () => { if (!sweeping) handle.cleanup(); },
        });
        const root = handle.panel;
        // A sweep on its way can't be called off: until its answer the window stays, with
        // its buttons and boxes off (Group 73: Cancel closed it, and the tags went anyway).
        let sweeping = false;
        const setSweeping = (on) => {
            sweeping = on;
            root.querySelectorAll('button:not(.fcc-help-btn), input').forEach((el) => { el.disabled = on; });
            root.querySelector('#sweep-overlay-commit').innerHTML = on
                ? '<span class="spinner-border spinner-border-sm me-1"></span>Sweeping…' : '🧹 Sweep selected';
        };
        if (typeof window.fccHoldScans === 'function') {
            window.fccHoldScans({
                title: 'Sweep Unused Tags', element: handle.element,
                get hint() {
                    return sweeping ? 'FCC is sweeping the tags: scan again once it is done'
                        : 'Answer the question on screen first: Sweep selected, or Cancel';
                },
                cancel: () => {
                    if (sweeping) return false;     // only its answer closes it
                    handle.cleanup();
                    return true;
                },
                flash: _flashOn(root),
            });
        }

        const updateCount = () => {
            const n = root.querySelectorAll('.sweep-overlay-cb:checked').length;
            const lbl = root.querySelector('#sweep-overlay-count');
            if (lbl) lbl.textContent = String(n);
            const commit = root.querySelector('#sweep-overlay-commit');
            if (commit) commit.disabled = n === 0;
        };

        root.querySelectorAll('.sweep-overlay-cb').forEach(cb => {
            cb.addEventListener('change', updateCount);
        });
        root.querySelector('#sweep-overlay-all').addEventListener('click', () => {
            root.querySelectorAll('.sweep-overlay-cb').forEach(cb => { cb.checked = true; });
            updateCount();
        });
        root.querySelector('#sweep-overlay-none').addEventListener('click', () => {
            root.querySelectorAll('.sweep-overlay-cb').forEach(cb => { cb.checked = false; });
            updateCount();
        });
        root.querySelector('#sweep-overlay-cancel').addEventListener('click', _closes(() => handle.cleanup()));
        root.querySelector('#sweep-overlay-cancel-x').addEventListener('click', _closes(() => handle.cleanup()));
        // Its yes waits out a double click, as every question's (window.armedClick).
        const armed = (fn) => (typeof window.armedClick === 'function'
            ? window.armedClick(fn, typeof window.questionArmMs === 'function' ? window.questionArmMs() : 700) : fn);
        const said = _flashOn(root);       // the toast lies under the question
        root.querySelector('#sweep-overlay-commit').addEventListener('click', armed(async () => {
            const chosen = Array.from(root.querySelectorAll('.sweep-overlay-cb:checked'))
                .map(cb => cb.dataset.choice);
            if (!chosen.length) return;
            said('');
            setSweeping(true);
            try {
                const r2 = await fetch('/api/filament_attributes/sweep_unused', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ force: true, choices: chosen }),
                });
                const d2 = await r2.json();
                // A partial restore is DATA LOSS and the server reports it as
                // success:false. Surface the casualty ids rather than a generic
                // "failed" — the whole point of Group 36 is that the user can
                // tell WHICH filaments to go and check.
                const lost = d2.lost_ids || [];
                if (lost.length) {
                    _shield();
                    handle.cleanup();
                    window.showToast && window.showToast(
                        `⚠️ The tags are swept, but FCC couldn't write the tags of ${_n(lost.length, 'filament')} back: ` +
                        lost.map(id => `#${id}`).join(', ') +
                        '. The Activity Log says where the saved copy is.',
                        'error', 12000,
                    );
                    window.configAttrsScan();
                    return;
                }
                if (!d2.success) {
                    window.showToast && window.showToast(`Sweep failed: ${d2.msg || 'unknown'}`, 'error', 7000);
                    said(`Sweep failed: ${d2.msg || 'unknown'}`);
                    setSweeping(false);
                    return;
                }
                const removed = d2.removed || [];
                _shield();
                handle.cleanup();
                // None left: an earlier sweep whose answer was lost had taken them.
                window.showToast && window.showToast(removed.length
                    ? `Swept ${_n(removed.length, 'tag')}: ${removed.join(', ')}`
                    : 'Nothing was left to sweep: those tags are gone already.', 'success', 5000);
                window.configAttrsScan();
            } catch (e) {
                const words = "FCC didn't answer, so the page can't tell whether they were swept. Press Cancel, then Load report to see what it has.";
                window.showToast && window.showToast(words, 'error', 7000);
                said(words);
                setSweeping(false);
            }
        }));
    };

    // `force` mirrors the server-side usage gate — the caller has already
    // confirmed, so it is passed through rather than round-tripping the
    // server's "are you sure?" check.
    //
    // Group 36 — this HIDES by default (no `purge` flag). See
    // configAttrsPurgeChoice for the destructive path.
    window.configAttrsRemoveChoice = async (choice, force) => {
        try {
            const r = await fetch('/api/filament_attributes/remove_choice', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ choice, force: !!force }),
            });
            const d = await r.json();
            if (!d.success) {
                // Group 67.5 (C8): Remove hides nothing while a filament still carries the
                // tag. Took it off some but not all: its words name the ones that kept it,
                // and the list is read again (some filaments changed). A second Remove
                // takes it off those, then hides it.
                if (d.mode === 'hidden' && (d.stripped || 0) > 0) {
                    window.showToast && window.showToast(d.msg || `"${choice}" wasn't hidden.`, 'warning', 7000);
                    window.configAttrsScan();
                    return;
                }
                window.showToast && window.showToast(d.mode === 'hidden' && d.msg ? d.msg
                    : `Remove failed: ${d.msg || 'unknown'}`, 'error', 7000);
                return;
            }
            const stripped = d.stripped || 0;
            const msg = stripped
                ? `The tag "${choice}" is off ${_n(stripped, 'filament')} and hidden.`
                : `The tag "${choice}" is hidden: no filament had it.`;
            const errs = d.errors || [];
            if (errs.length) {
                window.showToast && window.showToast(
                    `${msg} ⚠️ FCC couldn't change ${_n(errs.length, 'filament')}: ` +
                    errs.map(x => `#${x.id}`).join(', '), 'warning', 7000);
            } else {
                window.showToast && window.showToast(msg, 'success', 4000);
            }
            window.configAttrsScan();
        } catch (e) {
            window.showToast && window.showToast(_noAnswer, 'error', 7000);
        }
    };

    window.configAttrsUnhideChoice = async (choice) => {
        try {
            const r = await fetch('/api/filament_attributes/unhide_choice', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ choice }),
            });
            const d = await r.json();
            if (!d.success) {
                window.showToast && window.showToast(`Unhide failed: ${d.msg || 'unknown'}`, 'error', 7000);
                return;
            }
            window.showToast && window.showToast(`"${choice}" is visible again.`, 'success', 4000);
            window.configAttrsScan();
        } catch (e) {
            window.showToast && window.showToast(_noAnswer, 'error', 7000);
        }
    };

    // The destructive path: DELETE + recreate the schema field, then restore
    // every attribute-bearing record. A partial restore is DATA LOSS, and the
    // server now reports it as success:false with the casualty ids — so this
    // must NOT collapse into a generic "failed" toast that hides which
    // filaments to go and check.
    window.configAttrsPurgeChoice = async (choice) => {
        try {
            const r = await fetch('/api/filament_attributes/remove_choice', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ choice, force: true, purge: true }),
            });
            const d = await r.json();
            const lost = d.lost_ids || [];
            if (lost.length) {
                window.showToast && window.showToast(
                    `⚠️ The tag "${choice}" is gone, but FCC couldn't write the tags of ${_n(lost.length, 'filament')} back: ` +
                    lost.map(id => `#${id}`).join(', ') +
                    '. The Activity Log says where the saved copy is.',
                    'error', 12000);
                window.configAttrsScan();
                return;
            }
            if (!d.success) {
                window.showToast && window.showToast(`Purge failed: ${d.msg || 'unknown'}`, 'error', 7000);
                return;
            }
            window.showToast && window.showToast(
                `The tag "${choice}" is deleted from Spoolman, and every filament's tags are back.`,
                'success', 5000);
            window.configAttrsScan();
        } catch (e) {
            window.showToast && window.showToast(_noAnswer, 'error', 7000);
        }
    };
})();
