/**
 * SearchEngine - Global Reusable Search Component
 * Enables fuzzy searching and color proximity matching against the Spoolman DB.
 * Can be opened in "Select Mode" to return an ID to a calling form.
 */
const SearchEngine = {
    offcanvas: null,
    debounceTimer: null,
    currentCallback: null,

    init() {
        const el = document.getElementById('offcanvasSearch');
        if (el) {
            this.offcanvas = new bootstrap.Offcanvas(el, { backdrop: true });

            // Attach UI listeners
            const trig = ['global-search-query', 'global-search-color-hex', 'global-search-material', 'global-search-min-weight', 'global-search-max-weight'];
            trig.forEach(id => {
                const node = document.getElementById(id);
                if (node) {
                    node.addEventListener('input', () => this.debounceTrigger());
                }
            });

            // Group 66.4: a label scanned while one of the panel's boxes has the keyboard
            // goes on as a scan (a spool's joins the scan buffer, as anywhere outside a
            // box), never searched as words, and the box keeps what was typed (its own
            // search runs again for that). The audit Find's install.
            if (!this._scanCaptured && typeof window.installFieldScanCapture === 'function') {
                this._scanCaptured = true;
                window.installFieldScanCapture({
                    match: (n) => !!n && n.tagName === 'INPUT' && ['text', 'number'].includes(n.type)
                        && !!n.closest && !!n.closest('#offcanvasSearch'),
                    isScanPayload: (t) => (typeof window.looksLikeScanPayload === 'function'
                        ? window.looksLikeScanPayload(t) : /[:/]/.test(t)),
                    labels: true,
                });
            }

            if (window.fccGuardDropdowns) window.fccGuardDropdowns(document.getElementById('offcanvasSearch'), {
                'global-search-material': 'Material', 'global-search-deployed': 'Deployed', 'global-search-sort': 'Sort',
            });

            // Search Type Toggle. In select mode the panel's words follow the type
            // (Group 66.8: they said "spool" with Filaments checked).
            document.querySelectorAll('input[name="global-search-type"]').forEach(radio => {
                radio.addEventListener('change', () => {
                    if (this.currentCallback) {
                        const ctx = document.getElementById('global-search-context');
                        if (ctx) ctx.innerText = this._selectPrompt();
                    }
                    this.debounceTrigger();
                });
            });

            // Deployment filter (select) — re-run search on change.
            const deployedSel = document.getElementById('global-search-deployed');
            if (deployedSel) deployedSel.addEventListener('change', () => this.debounceTrigger());

            // Sort axis (select) — re-run search on change. Filament-only
            // sort tokens are silently ignored when target_type=spool.
            const sortSel = document.getElementById('global-search-sort');
            if (sortSel) sortSel.addEventListener('change', () => this.debounceTrigger());

            // Color picker sets the hex field implicitly
            const picker = document.getElementById('global-search-color-picker');
            const hexInput = document.getElementById('global-search-color-hex');
            const rgbOut = document.getElementById('global-search-color-rgb');
            // 30.2 — set the RGB readout text AND toggle its visibility, so an
            // empty readout consumes no flex gap in the row (keeps the no-color
            // layout unchanged).
            const setRgbOut = (txt) => {
                if (!rgbOut) return;
                rgbOut.textContent = txt || '';
                rgbOut.style.display = txt ? '' : 'none';
            };
            if (picker && hexInput) {
                picker.addEventListener('input', (e) => {
                    hexInput.value = e.target.value;
                    setRgbOut(window.rgbText(e.target.value)); // 30.2
                    this.debounceTrigger();
                });
            }

            // 30.2 — reverse sync: typing/pasting a hex into the field updates
            // the picker swatch + the RGB readout. `input` fires on paste too
            // (covers the paste ask); `change` catches blur/programmatic sets.
            // normalizeHex first so a 3-digit or '#'-less hex still resolves and
            // garbage never clobbers the picker; a partial/invalid value mid-typing
            // leaves the picker + readout untouched.
            if (hexInput) {
                const syncColorFromHex = () => {
                    const norm = window.normalizeHex(hexInput.value);
                    if (norm) {
                        if (picker) picker.value = norm;
                        setRgbOut(window.rgbText(norm));
                    } else if (!hexInput.value.trim()) {
                        setRgbOut('');   // field cleared → hide the readout
                    }
                };
                hexInput.addEventListener('input', syncColorFromHex);
                hexInput.addEventListener('change', syncColorFromHex);
            }

            const clearColorBtn = document.getElementById('global-search-clear-color');
            if (clearColorBtn && hexInput) {
                clearColorBtn.addEventListener('click', () => {
                    hexInput.value = '';
                    if (picker) picker.value = '#000000';
                    setRgbOut('');   // 30.2
                    this.debounceTrigger();
                });
            }

            const inStock = document.getElementById('global-search-in-stock');
            if (inStock) {
                inStock.addEventListener('change', () => this.debounceTrigger());
            }

            const clearAllBtn = document.getElementById('global-search-clear-all');
            if (clearAllBtn) {
                clearAllBtn.addEventListener('click', () => {
                    const q = document.getElementById('global-search-query');
                    const h = document.getElementById('global-search-color-hex');
                    const m = document.getElementById('global-search-material');
                    const c = document.getElementById('global-search-color-picker');
                    const mw = document.getElementById('global-search-min-weight');
                    const mxw = document.getElementById('global-search-max-weight');
                    const s = document.getElementById('global-search-in-stock');
                    const dep = document.getElementById('global-search-deployed');
                    const srt = document.getElementById('global-search-sort');

                    if (q) q.value = '';
                    if (h) h.value = '';
                    if (m) m.value = '';
                    if (c) c.value = '#000000';
                    setRgbOut('');   // 30.2
                    if (mw) mw.value = '';
                    if (mxw) mxw.value = '';
                    if (s) s.checked = true;
                    if (dep) dep.value = '';
                    if (srt) srt.value = '';

                    this.debounceTrigger();
                });
            }

            const refreshBtn = document.getElementById('global-search-refresh');
            if (refreshBtn) {
                refreshBtn.addEventListener('click', () => {
                    this.executeSearch();
                });
            }

            // Cleanup on hide
            el.addEventListener('hidden.bs.offcanvas', () => {
                this.currentCallback = null;
                this.currentPrompts = null;
                document.getElementById('global-search-context').style.display = 'none';
            });

            // React to universal synchronization events (e.g. edits saved in Wizard or other UI components)
            document.addEventListener('inventory:sync-pulse', (e) => {
                // Actively intercept and locally patch DOM arrays from other modules to bypass backend network delay
                const patch = e.detail?.updatedSpool;
                if (patch && this.lastResults) {
                    let changed = false;
                    this.lastResults.forEach(r => {
                        if (parseInt(r.id) === parseInt(patch.id)) {
                            if (patch.updates.remaining_weight !== undefined) {
                                r.remaining_weight = patch.updates.remaining_weight;
                                changed = true;
                            }
                            if (patch.updates.archived !== undefined) {
                                r.archived = patch.updates.archived;
                                changed = true;
                            }
                        }
                    });
                    
                    if (changed) {
                        this.renderResults(this.lastResults);
                        return; // Stop. We fully patched the UI visually, no need to trigger a heavy API search fetch.
                    }
                }

                // Background refresh only if panel is open to save API calls
                if (this.offcanvas && el.classList.contains('show')) {
                    // Normal server refresh
                    // Only reload if we aren't showing an empty state
                    if (this._hasSearch()) {
                        this.executeSearch(true); // pass true for silent search
                    }
                }
            });

            this.fetchMaterials();
        }
    },

    /**
     * Open the search UI.
     * @param {Object} options - Configuration overrides e.g. { mode: 'select', callback: fn }.
     *   Group 66.8: `type` ('filament' | 'spool') checks that type (the wizard picks a
     *   filament), and `prompts` ({filament, spool}) are a select-mode caller's own words,
     *   shown by the type checked; without them the panel says its own.
     */
    open(options = {}) {
        if (!this.offcanvas) this.init();

        // Refresh materials dynamically just in case new ones appeared while closed
        this.fetchMaterials();

        // Only clear the UI if there is truly no state being held
        const hasState = this._hasSearch();

        if (!hasState) {
            document.getElementById('global-search-in-stock').checked = true;

            const resBox = document.getElementById('global-search-results');
            resBox.innerHTML = `
                <div class="text-center text-light mt-5">
                    <h1 class="opacity-25 mb-3">💬</h1>
                    <p>Type to search your spools and filaments.</p>
                </div>
            `;
        }

        // The type a caller asks for. A programmatic tick fires no change, so a panel
        // still showing an earlier query searches again for the new type.
        const typeId = options.type === 'filament' ? 'searchTypeFilaments'
            : (options.type === 'spool' ? 'searchTypeSpools' : null);
        const typeRadio = typeId ? document.getElementById(typeId) : null;
        if (typeRadio && !typeRadio.checked) {
            typeRadio.checked = true;
            if (hasState) this.debounceTrigger();
        }

        const ctxNode = document.getElementById('global-search-context');
        if (options.callback) {
            this.currentCallback = options.callback;
            this.currentPrompts = options.prompts || null;
            ctxNode.innerText = this._selectPrompt();
            ctxNode.classList.remove('text-light');
            ctxNode.classList.add('text-warning');
            ctxNode.style.display = 'block';
        } else {
            this.currentCallback = null;
            this.currentPrompts = null;
            ctxNode.style.display = 'none';
        }

        // Review round 1 of Group 66 (R4-08): cards drawn in the other mode (a pick for the
        // wizard, or opening the item) are drawn again for this one. Reopened with its query
        // held, the panel's cards picked nothing, or opened a filament instead of picking it.
        if (hasState && Array.isArray(this.lastResults) && this.lastResults.length
                && this.renderedSelect !== !!this.currentCallback) {
            this.renderResults(this.lastResults);
        }

        this.offcanvas.show();
        // Auto-focus search box
        // Not when a window opened over the panel meanwhile (its help, ⚠️ Low stock): the keys are that one's.
        setTimeout(() => {
            const on = document.activeElement;
            if (on && on.closest('#fcc-shortcuts-overlay, [data-overlay-mount="1"]')) return;
            document.getElementById('global-search-query').focus();
        }, 400);
    },

    // Select mode's words for the type checked: the caller's (`prompts`), else the
    // panel's own (Group 66.8).
    _selectPrompt() {
        const t = document.querySelector('input[name="global-search-type"]:checked');
        const kind = t ? t.value : 'spool';
        const p = this.currentPrompts || {};
        if (kind === 'filament') return p.filament || 'Select a filament to insert it into the form.';
        return p.spool || 'Select a spool to insert it into the form.';
    },

    // Something is typed or picked. The on-a-toolhead filter and the sort search on their
    // own too (Group 73: opened again with only one of them, the panel said Type to search…
    // over a filter still picked, and a change in the inventory didn't refresh its list).
    _hasSearch() {
        return ['global-search-query', 'global-search-color-hex', 'global-search-material',
            'global-search-min-weight', 'global-search-max-weight', 'global-search-deployed', 'global-search-sort']
            .some((id) => { const n = document.getElementById(id); return !!(n && n.value); });
    },

    debounceTrigger() {
        clearTimeout(this.debounceTimer);
        this.debounceTimer = setTimeout(() => this.executeSearch(), 300);
    },

    async executeSearch(silent = false) {
        // Only the newest search paints (review round 3 of Group 66, scan-journal R3-03): a
        // scanner stalling inside a label let the debounce search for its first keys, 66.4
        // put the box back empty, and that search's late answer painted under the empty box.
        // Numbered here, before the empty box's own state, which is a search's answer too.
        const seq = this.searchSeq = (this.searchSeq || 0) + 1;
        // A number written as FCC writes it, #42, finds it too (Group 73; the audit's Find does).
        const query = document.getElementById('global-search-query').value.trim().replace(/(^|\s)#(?=\d)/g, '$1');
        const material = document.getElementById('global-search-material').value;
        const colorHex = document.getElementById('global-search-color-hex').value.trim();
        const minWeight = document.getElementById('global-search-min-weight').value;
        const maxWeightEl = document.getElementById('global-search-max-weight');
        const maxWeight = maxWeightEl ? maxWeightEl.value : '';
        const inStock = document.getElementById('global-search-in-stock').checked;
        const tgtTypeNode = document.querySelector('input[name="global-search-type"]:checked');
        const targetType = tgtTypeNode ? tgtTypeNode.value : 'spool';
        // Deployment filter. Empty string = no filter (default).
        const deployedEl = document.getElementById('global-search-deployed');
        const deployed = deployedEl ? deployedEl.value : '';
        // Sort axis. Empty string = backend default (color-distance / id desc).
        const sortEl = document.getElementById('global-search-sort');
        const sort = sortEl ? sortEl.value : '';

        const resBox = document.getElementById('global-search-results');

        // If nothing is typed, don't execute a massive search, just show empty state
        if (!query && !material && !colorHex && !minWeight && !maxWeight && !deployed && !sort) {
            this.lastResults = null;      // nothing on show that a change in the inventory could draw again
            resBox.innerHTML = `
                <div class="text-center text-light mt-5">
                    <h1 class="opacity-25 mb-3">💬</h1>
                    <p>Type to search your spools and filaments.</p>
                </div>
            `;
            return;
        }

        if (!silent) resBox.innerHTML = `<div class="text-center text-info mt-4"><div class="spinner-border mb-2"></div><br><small>Searching…</small></div>`;

        try {
            const params = new URLSearchParams({
                q: query,
                material: material,
                hex: colorHex,
                min_weight: minWeight,
                max_weight: maxWeight,
                in_stock: inStock,
                type: targetType,
                deployed: deployed,
                sort: sort,
                // A search Spoolman didn't answer says so (Group 73: "No matching spools found.").
                strict: '1',
            });

            const response = await fetch(`/api/search?${params.toString()}`);
            const data = await response.json();
            if (seq !== this.searchSeq) return;     // a newer search started meanwhile

            // The server's words and an error's are text, never markup (Group 66.8).
            const esc = window.escHtml || ((s) => String(s == null ? '' : s)
                .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'));
            if (!data.success) {
                this.lastResults = null;  // the search before's: a weighing drew them under these words
                resBox.innerHTML = `<div class="text-danger p-3">${esc(data.msg)}</div>`;
                return;
            }

            this.renderResults(data.results);
        } catch (e) {
            if (seq !== this.searchSeq) return;
            this.lastResults = null;
            resBox.innerHTML = `<div class="text-danger p-3">FCC didn't answer, so it couldn't search. Try again in a moment.</div>`;
        }
    },

    renderResults(results) {
        this.lastResults = results; // Cache locally to support zero-latency patches
        this.renderedSelect = !!this.currentCallback;   // the mode the cards were drawn in
        const resBox = document.getElementById('global-search-results');

        if (!results || results.length === 0) {
            // Group 66.8: the words name the type searched.
            const t = document.querySelector('input[name="global-search-type"]:checked');
            const what = t && t.value === 'filament' ? 'filaments' : 'spools';
            resBox.innerHTML = `
                <div class="text-center text-warning mt-5">
                    <h1 class="opacity-25 mb-3">👻</h1>
                    <p>No matching ${what} found.</p>
                </div>
            `;
            return;
        }

        let html = '';
        results.forEach(item => {
            let callbackTarget = '';
            if (this.currentCallback) {
                callbackTarget = 'SearchEngine.selectItem';
            }
            html += window.SpoolCardBuilder.buildCard(item, 'search', { callbackFn: callbackTarget });
        });

        resBox.innerHTML = html;
    },

    selectItem(id, type) {
        if (this.currentCallback) {
            this.currentCallback(id, type);
            this.offcanvas.hide();
        }
    },

    // Dynamically fetches unique materials from backend and populates the dropdown gracefully
    async fetchMaterials() {
        try {
            const response = await fetch('/api/materials');
            const data = await response.json();
            if (data.success && data.materials) {
                const select = document.getElementById('global-search-material');
                if (!select) return;

                const currentVal = select.value;
                const currentOpts = Array.from(select.options).map(o => o.value).filter(v => v !== "");
                const newOpts = data.materials;

                // Only redraw if options have structurally changed to prevent interrupting user state
                if (JSON.stringify(currentOpts) !== JSON.stringify(newOpts)) {
                    // Group 71.2: built as elements, never as HTML: a material is Spoolman's
                    // free text, and a quote in one cut its option's value short, so the
                    // search asked for a material nobody has.
                    select.replaceChildren(new Option('Any Mat', ''), ...newOpts.map(m => new Option(m, m)));
                    // Retain previously selected value if it still exists
                    if (newOpts.includes(currentVal)) {
                        select.value = currentVal;
                    } else {
                        select.value = "";
                    }
                }
            }
        } catch (e) {
            console.error("Failed to fetch materials:", e);
        }
    }
};

window.SearchEngine = SearchEngine;

document.addEventListener('DOMContentLoaded', () => {
    SearchEngine.init();
});
