/* MODULE: DETAILS (Spool & Filament Modals) */

// Module-scope helper: strip the JSON-quote wrapping Spoolman applies to
// text-typed extras (e.g. `'"Basic PLA"'` → `'Basic PLA'`). Shared by
// openSpoolDetails / openFilamentDetails populators, _editfilOpenModal
// (the Edit Filament form), and promptEditSlicerProfile.
const unquoteExtra = (v) => {
    if (v == null) return '';
    const s = String(v);
    if (s.length >= 2 && s.startsWith('"') && s.endsWith('"')) return s.slice(1, -1);
    return s;
};

// A Spoolman `filament_attributes` extra as the tags a person sees: the server's
// one reading (window.fccFilamentAttrs, Group 66.6: an old "Silk, Matte" is Silk and
// Matte, never one tag), each trimmed of spaces and stray quotes, blanks dropped, as
// spoolman_api.filament_attribute_list cleans them for search and Low stock. The
// read-only detail windows and Edit Filament's chips and baseline all read it here.
const parseFilamentAttributes = (raw) => window.fccFilamentAttrs(raw)
    .map((s) => s.trim().replace(/^"+|"+$/g, '').replace(/^'+|'+$/g, '').trim())
    .filter(Boolean);

// Populate a read-only attribute chip row (shared by the Spool Details and
// Filament Details modals). Hides the wrapping row entirely when there are no
// attributes so the modal never shows a dangling "Attributes:" label.
const renderReadonlyAttributeChips = (rowId, hostId, attrs) => {
    const host = document.getElementById(hostId);
    const row = document.getElementById(rowId);
    if (!host) return;
    const list = Array.isArray(attrs) ? attrs : [];
    if (!list.length) {
        host.innerHTML = '';
        if (row) row.style.display = 'none';
        return;
    }
    const esc = (s) => String(s == null ? '' : s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    host.innerHTML = list.map(a => `<span class="fcc-attr-chip">${esc(a)}</span>`).join('');
    if (row) row.style.display = 'flex';
};
console.log("🚀 Loaded Module: DETAILS");

// Group 73: what the spool's window and the filament's show now (id, name, color), so a question
// asked from one names it as FCC names a spool everywhere: swatch, number and name.
const _shown = { spool: null, filament: null };
const _shownAs = (kind, id, fil) => {
    const f = fil || {};
    const x = f.extra || {};
    if (_shown[kind] && _shown[kind].id !== String(id)) _popupGoesWith(kind);
    _shown[kind] = {
        id: String(id),
        name: [f.vendor && f.vendor.name, f.material, f.name].filter(Boolean).join(' '),
        color: f.multi_color_hexes || f.color_hex || x.multi_color_hexes || x.color_hex || '',
        color_direction: f.multi_color_direction || x.multi_color_direction || 'longitudinal',
    };
};
// `text` with its "#42" drawn as that, when the window still shows it.
const _nameShown = (kind, id, text) => {
    const it = _shown[kind];
    return window.fccNameSpools(text, it && it.id === String(id) ? { [it.id]: it } : null, { size: 16, edge: '#bbb' });
};

// 8.3 — Hide a sibling details modal robustly. BS5's modal silently
// ignores .hide() while the modal is in mid-fade-in transition (its
// `_isTransitioning` flag short-circuits the call), so a single .hide()
// can leave the sibling visible if the user opens both back-to-back.
// Issue the hide immediately AND retry once after the fade should have
// settled (BS5 modal transition is 300ms; 400ms gives slack). Checks
// the DOM .show class rather than the private _isShown flag.
const _hideSiblingDetailsModal = (key) => {
    if (typeof modals === 'undefined' || !modals[key]) return;
    modals[key].hide();
    setTimeout(() => {
        const el = document.getElementById(key);
        if (el && el.classList.contains('show')) modals[key].hide();
    }, 400);
};
// L26 follow-up: expose so wizard entry points can close stacked
// details modals before launching, mirroring the details↔details pattern.
window.hideSiblingDetailsModal = _hideSiblingDetailsModal;
window.hideAllDetailsModals = () => {
    _hideSiblingDetailsModal('spoolModal');
    _hideSiblingDetailsModal('filamentModal');
};

const openSpoolDetails = (id, silent = false) => {
    // 8.3 — Prevent details-on-details stacking. A user-initiated open
    // forcibly closes the sibling details modal before this one shows;
    // silent=true (sync-pulse refresh) leaves visibility alone so it
    // only refreshes whichever modal is currently visible.
    if (!silent) _hideSiblingDetailsModal('filamentModal');
    if (!silent) setProcessing(true);
    fetch(`/api/spool_details?id=${id}`)
        .then(r => r.json())
        .then(d => {
            if (!silent) setProcessing(false);

            // --- NO WIGGLE CHECK ---
            const contentHash = JSON.stringify(d);
            if (silent && typeof state !== 'undefined' && state.lastSpoolDetailsHash === contentHash) return;
            if (typeof state !== 'undefined') state.lastSpoolDetailsHash = contentHash;
            // -----------------------

            // Group 67.1: the route says why in `error` (no such spool, or FCC couldn't read it).
            if (!d || !d.id) { showToast((d && d.error) || `Couldn't read spool #${id}. Try again in a moment.`, 'error', 7000); return; }

            // --- 1. Basic Info ---
            const fil = d.filament || {}; // Safe access

            document.getElementById('detail-id').innerText = d.id;
            const archBadge = document.getElementById('detail-archived-badge');
            if (archBadge) {
                if (d.archived) archBadge.classList.remove('d-none');
                else archBadge.classList.add('d-none');
            }

            let locDisplay = d.location && d.location.trim() !== "" ? d.location : "Unassigned";
            // Group 69's review (B2): a trail naming Unknown is no trail (69.4's one rule), and
            // neither is an empty one in Spoolman's wire form ('""', FCC's own clear), which
            // read "Deployed: " (the check of its fixes).
            const trail = String(d.extra?.physical_source || '').replace(/"/g, '').trim();
            if (locDisplay === "Unassigned" && trail && !window.fccNamesUnknown(trail)) {
                locDisplay = `Deployed: ${trail}`;
            }
            const locBadge = document.getElementById('detail-location-badge');
            if (locBadge) {
                const isUnknown = String(d.location || '').toUpperCase() === 'UNKNOWN';
                // 18.1 — Unknown bucket gets the yellow caution badge here too
                // so the Spool Details modal's location row matches the rest
                // of the UI (spool cards + Location Manager type badge). Was
                // previously rendering blue, which read as a normal location.
                if (isUnknown) {
                    // Group 58: which audit lost it, in words on the badge itself,
                    // for a screen with no hover. A sentence, so it may wrap, its
                    // box id and day whole.
                    const lost = window.auditLostWords(d.lost_from);
                    if (lost) locBadge.innerHTML = window.fccKeepWhole(window.escHtml(`❓ Marked lost by ${lost.by}`));
                    else locBadge.innerText = '❓ Unknown';
                    locBadge.className = `badge bg-warning text-dark ms-2 me-1${lost ? ' text-wrap text-start' : ''}`;
                    locBadge.style.cursor = "pointer";
                    // Its tooltip can't say the place is unknown under a badge naming it.
                    locBadge.title = lost
                        ? `Marked lost by ${lost.by}. Click to open the Unknown list.`
                        : "Physically lost — last known location unknown. Click to open the Unknown bucket.";
                    locBadge.onclick = () => {
                        if (typeof modals !== 'undefined' && modals.spoolModal) modals.spoolModal.hide();
                        if (window.openManage) window.openManage('UNKNOWN');
                    };
                } else {
                    locBadge.innerText = locDisplay;
                    if (locDisplay === "Unassigned") {
                        locBadge.className = "badge bg-secondary ms-2 me-1";
                        locBadge.style.cursor = "default";
                        locBadge.onclick = null;
                        locBadge.title = "";
                    } else if (locDisplay.startsWith("Deployed:")) {
                        locBadge.className = "badge bg-warning text-dark ms-2 me-1";
                        locBadge.style.cursor = "default";
                        locBadge.onclick = null;
                        locBadge.title = "";
                    } else {
                        // It's a normal location, make it clickable
                        locBadge.className = "badge bg-info text-dark ms-2 me-1";
                        locBadge.style.cursor = "pointer";
                        locBadge.title = "View Location Details";
                        locBadge.onclick = () => {
                            if (typeof modals !== 'undefined' && modals.spoolModal) modals.spoolModal.hide();
                            if (window.openManage) window.openManage(d.location);
                        };
                    }
                }
            }

            document.getElementById('detail-material').innerText = fil.material || "Unknown";
            document.getElementById('detail-vendor').innerText = fil.vendor?.name || "Unknown";

            // Temperatures (sourced from the parent filament). Min/recommended
            // live on native Spoolman fields; max temps are text-typed extras.
            const filExtra = fil.extra || {};
            const writeSpoolTemp = (id, v) => {
                const el = document.getElementById(id);
                if (el) el.innerText = (v != null && v !== '') ? `${v}°C` : "--";
            };
            writeSpoolTemp('spool-detail-temp-nozzle',     fil.settings_extruder_temp);
            writeSpoolTemp('spool-detail-temp-nozzle-max', unquoteExtra(filExtra.nozzle_temp_max));
            writeSpoolTemp('spool-detail-temp-bed',        fil.settings_bed_temp);
            writeSpoolTemp('spool-detail-temp-bed-max',    unquoteExtra(filExtra.bed_temp_max));
            // Group 48.2: the filament's slicer profile, read-only here (Derek:
            // "(from the filament)", so he knows to edit it there); the note
            // opens the filament window, as the 🧬 Swatch button does.
            const spSlicer = unquoteExtra(filExtra.slicer_profile);
            const spSlicerEl = document.getElementById('spool-detail-slicer-profile');
            if (spSlicerEl) spSlicerEl.innerText = spSlicer || "--";
            const spSlicerSrc = document.getElementById('spool-detail-slicer-profile-src');
            if (spSlicerSrc) {
                spSlicerSrc.onclick = (d.filament && fil.id != null)
                    ? () => { modals.spoolModal.hide(); openFilamentDetails(fil.id); } : null;
            }

            document.getElementById('detail-weight').innerText = (fil.weight || 0) + "g";

            const used = d.used_weight !== null ? d.used_weight : 0;
            const rem = d.remaining_weight !== null ? d.remaining_weight : 0;
            // PRECISE tier (buglist L51) — up to 1 decimal via the shared
            // formatter, so the Details modal agrees with the wizard/weigh-out
            // (was .toFixed(1), which forced a "850.0g" trailing zero).
            document.getElementById('detail-used').innerText = window.fmtGramsPrecise(used) + "g";
            document.getElementById('detail-remaining').innerText = window.fmtGramsPrecise(rem) + "g";

            _shownAs('spool', d.id, fil);
            document.getElementById('detail-color-name').innerText = fil.name || "Unknown";
            document.getElementById('detail-hex').innerText = (fil.color_hex || "").toUpperCase();
            // 30.1 — show the RGB triplet under the hex (shared window.rgbText;
            // blank/invalid hex renders nothing).
            document.getElementById('detail-rgb').innerText = window.rgbText(fil.color_hex);
            document.getElementById('detail-comment').value = d.comment || "";

            // Filament attributes are a filament-level property; surface them
            // read-only on the spool modal too (inherited from the parent
            // filament's extra). Row hides itself when there are none.
            renderReadonlyAttributeChips(
                'spool-detail-attributes-row', 'spool-detail-attributes',
                parseFilamentAttributes(filExtra.filament_attributes));

            // --- 2. Swatch Logic (Robust V3) ---
            const swatch = document.getElementById('detail-swatch');
            if (swatch) {
                // Priority: Multi-Hex -> Single Hex -> Extra Multi -> Extra Original -> Fallback
                const rawColor = fil.multi_color_hexes
                    || fil.color_hex
                    || fil.extra?.multi_color_hexes
                    || fil.extra?.color_hex
                    || "333";

                const direction = fil.multi_color_direction || fil.extra?.multi_color_direction || 'longitudinal';
                console.log(`🎨 Spool #${d.id} Swatch Color:`, rawColor, "Direction:", direction);

                const styles = getFilamentStyle(rawColor, direction);
                swatch.style.background = styles.isSolid ? styles.base : styles.frame;
                if (styles.border) swatch.style.boxShadow = 'inset 0 0 0 2px #555';
                else swatch.style.boxShadow = '';
            }

            // --- 3. Link Logic ---
            const btnLink = document.getElementById('btn-open-spoolman');
            if (btnLink) {
                if (typeof SPOOLMAN_URL !== 'undefined' && SPOOLMAN_URL) {
                    const baseUrl = SPOOLMAN_URL.endsWith('/') ? SPOOLMAN_URL.slice(0, -1) : SPOOLMAN_URL;
                    btnLink.href = `${baseUrl}/spool/show/${d.id}`;
                } else btnLink.href = `/spool/show/${d.id}`;
            }

            // --- 4. Product Data Link ---
            const prodUrlContainer = document.getElementById('detail-product-url-container');
            const btnProdUrl = document.getElementById('detail-btn-product-url');

            if (prodUrlContainer && btnProdUrl) {
                let url = d.extra?.product_url || fil.extra?.product_url || "";

                // Cleanse the Spoolman JSON string quotes if they exist
                if (url.startsWith('"') && url.endsWith('"')) {
                    url = url.substring(1, url.length - 1);
                }

                if (url && url.startsWith('http')) {
                    btnProdUrl.href = url;
                    prodUrlContainer.classList.remove('d-none');
                } else {
                    prodUrlContainer.classList.add('d-none');
                    btnProdUrl.href = "#";
                }
            }

            // --- 5. Buy More Link (Spool) ---
            const btnBuyMore = document.getElementById('detail-btn-buy-more');
            if (btnBuyMore) {
                let pUrl = d.extra?.purchase_url || fil.extra?.purchase_url || "";
                if (pUrl.startsWith('"') && pUrl.endsWith('"')) pUrl = pUrl.substring(1, pUrl.length - 1);
                
                if (pUrl && pUrl.startsWith('http')) {
                    btnBuyMore.href = pUrl;
                    btnBuyMore.classList.remove('d-none');
                } else if (typeof BUY_MORE_URL_TEMPLATE !== 'undefined' && BUY_MORE_URL_TEMPLATE) {
                    const vendor = encodeURIComponent(fil.vendor?.name || "Generic");
                    const material = encodeURIComponent(fil.material || "PLA");
                    const color = encodeURIComponent(fil.extra?.original_color || fil.name || "");
                    const dynamicUrl = BUY_MORE_URL_TEMPLATE
                        .replace(/\{\{vendor\}\}/g, vendor)
                        .replace(/\{\{material\}\}/g, material)
                        .replace(/\{\{color\}\}/g, color);
                    btnBuyMore.href = dynamicUrl;
                    btnBuyMore.classList.remove('d-none');
                } else {
                    btnBuyMore.classList.add('d-none');
                }
            }

            // --- 6. Swatch Link Action ---
            const btnSwatch = document.getElementById('btn-spool-to-filament');
            if (btnSwatch) {
                if (d.filament) {
                    btnSwatch.onclick = () => { modals.spoolModal.hide(); openFilamentDetails(fil.id); };
                    btnSwatch.style.display = 'inline-block';
                } else btnSwatch.style.display = 'none';
            }

            if (!silent && modals.spoolModal) modals.spoolModal.show();
        })
        .catch(e => { if (!silent) setProcessing(false); console.error(e); showToast(`Couldn't read spool #${id}. Try again in a moment.`, 'error', 7000); });
};

const openFilamentDetails = (fid, silent = false) => {
    // 8.3 — see openSpoolDetails for rationale; mirrored sibling-close.
    if (!silent) _hideSiblingDetailsModal('spoolModal');
    if (!silent) setProcessing(true);
    // 1. Fetch Filament Details
    fetch(`/api/filament_details?id=${fid}`)
        .then(r => r.json())
        .then(d => {
            // --- NO WIGGLE CHECK (Info) ---
            const infoHash = JSON.stringify(d);
            let skipInfoRender = false;
            if (silent && typeof state !== 'undefined' && state.lastFilamentInfoHash === infoHash) {
                skipInfoRender = true;
            } else if (typeof state !== 'undefined') {
                state.lastFilamentInfoHash = infoHash;
            }
            // ------------------------------

            if (!d || !d.id) {
                if (!silent) setProcessing(false);
                // Review of Group 67.1 (doors-F3): a background refresh with the same
                // answer as the last says nothing more, as the spool window's does: a
                // filament FCC couldn't read raised a 7 s toast at every heartbeat.
                if (silent && skipInfoRender) return;
                showToast((d && d.error) || `Couldn't read filament #${fid}. Try again in a moment.`, 'error', 7000);
                return;
            }

            if (!skipInfoRender) {
                // --- Populate Basic Details ---
            document.getElementById('fil-detail-id').innerText = d.id;
            _shownAs('filament', d.id, d);
            // Stash vendor.id on the span's dataset so the ✏️ pencil next to
            // the brand text can read it without a re-fetch — same pattern
            // used by the slicer-profile pencil below (`dataset.value`).
            const fdVendorEl = document.getElementById('fil-detail-vendor');
            fdVendorEl.innerText = d.vendor ? d.vendor.name : "Unknown";
            fdVendorEl.dataset.vendorId = (d.vendor && d.vendor.id != null) ? String(d.vendor.id) : '';
            document.getElementById('fil-detail-material').innerText = d.material || "Unknown";
            document.getElementById('fil-detail-color-name').innerText = d.name || "Unknown";
            document.getElementById('fil-detail-hex').innerText = (d.color_hex || "").toUpperCase();
            // 30.1 — RGB triplet under the hex (shared window.rgbText).
            document.getElementById('fil-detail-rgb').innerText = window.rgbText(d.color_hex);

            document.getElementById('fil-detail-temp-nozzle').innerText = d.settings_extruder_temp ? `${d.settings_extruder_temp}°C` : "--";
            document.getElementById('fil-detail-temp-bed').innerText = d.settings_bed_temp ? `${d.settings_bed_temp}°C` : "--";
            // Max temps live in extras (text-typed, JSON-quoted on the wire).
            const fdExtra = d.extra || {};
            const fdNozzleMax = unquoteExtra(fdExtra.nozzle_temp_max);
            const fdBedMax = unquoteExtra(fdExtra.bed_temp_max);
            document.getElementById('fil-detail-temp-nozzle-max').innerText = fdNozzleMax ? `${fdNozzleMax}°C` : "--";
            document.getElementById('fil-detail-temp-bed-max').innerText = fdBedMax ? `${fdBedMax}°C` : "--";
            // Slicer profile fact card (read-only display + ✏️ pencil opens
            // promptEditSlicerProfile). Stash the raw value on dataset so the
            // edit dialog gets the actual current value, not the "--" sentinel.
            const fdSlicer = unquoteExtra(fdExtra.slicer_profile);
            const fdSlicerEl = document.getElementById('fil-detail-slicer-profile');
            if (fdSlicerEl) {
                fdSlicerEl.innerText = fdSlicer || "--";
                fdSlicerEl.dataset.value = fdSlicer;
            }
            document.getElementById('fil-detail-density').innerText = d.density ? `${d.density} g/cm³` : "--";

            // Group 17.5: surface the resolved Empty Spool Weight + inheritance
            // badge so the user doesn't have to open the Edit modal to find it.
            // Uses the canonical resolver in weight_utils.js (same cascade as
            // every other weight surface).
            const fdEmptyEl = document.getElementById('fil-detail-empty-spool-weight');
            const fdEmptySrcEl = document.getElementById('fil-detail-empty-spool-source');
            if (fdEmptyEl && typeof window.resolveEmptySpoolWeightSource === 'function') {
                const resolved = window.resolveEmptySpoolWeightSource({
                    spoolWt: null,  // filament-modal view — no per-spool override here
                    filamentWt: d.spool_weight,
                    vendor: d.vendor,
                });
                if (resolved.value == null) {
                    fdEmptyEl.innerText = "—";
                    if (fdEmptySrcEl) { fdEmptySrcEl.innerText = "not set"; fdEmptySrcEl.style.display = ''; }
                } else {
                    fdEmptyEl.innerText = `${resolved.value} g`;
                    if (fdEmptySrcEl) {
                        const label = resolved.source === 'filament' ? '↩ filament'
                            : resolved.source === 'vendor' ? '↩ vendor'
                            : resolved.source;
                        fdEmptySrcEl.innerText = label;
                        fdEmptySrcEl.style.display = '';
                    }
                }
            }
            // Group 17.1: surface swatch + label-confirmed status so users can
            // tell at a glance whether the filament has a printed sample and
            // whether the label has been physically confirmed via barcode scan.
            // Reads from existing extras (`sample_printed` for swatches,
            // `needs_label_print` tri-state for labels — false=confirmed,
            // true=needs print, null/missing=unknown).
            const fdSampleEl = document.getElementById('fil-detail-sample-status');
            if (fdSampleEl) {
                const rawSample = unquoteExtra(fdExtra.sample_printed);
                const sampleTruthy = rawSample === true || rawSample === 'true' || rawSample === 'True' || rawSample === 1 || rawSample === '1';
                const sampleFalsy = rawSample === false || rawSample === 'false' || rawSample === 'False' || rawSample === 0 || rawSample === '0';
                if (sampleTruthy) {
                    fdSampleEl.innerHTML = '<span class="badge bg-success">✅ Yes</span>';
                } else if (sampleFalsy) {
                    fdSampleEl.innerHTML = '<span class="badge bg-secondary">No</span>';
                } else {
                    fdSampleEl.innerHTML = '<span class="badge bg-dark border border-secondary text-muted">unknown</span>';
                }
                // Stash the tri-state so the ✏️ editor opens on the current value.
                fdSampleEl.dataset.value = sampleTruthy ? 'true' : (sampleFalsy ? 'false' : '');
            }
            const fdLabelEl = document.getElementById('fil-detail-label-status');
            if (fdLabelEl) {
                const rawLabel = unquoteExtra(fdExtra.needs_label_print);
                const needsPrint = rawLabel === true || rawLabel === 'true' || rawLabel === 'True';
                const confirmed = rawLabel === false || rawLabel === 'false' || rawLabel === 'False';
                if (confirmed) {
                    fdLabelEl.innerHTML = '<span class="badge bg-success">✅ Confirmed</span>';
                } else if (needsPrint) {
                    fdLabelEl.innerHTML = '<span class="badge bg-warning text-dark">🖨️ Needs print</span>';
                } else {
                    fdLabelEl.innerHTML = '<span class="badge bg-dark border border-secondary text-muted">unknown</span>';
                }
            }
            // Read-only filament attributes chip row (Derek 2026-05-28 — also
            // mirrored onto the Spool Details modal). Edited via the Edit
            // Filament form; this view is display-only.
            renderReadonlyAttributeChips(
                'fil-detail-attributes-row', 'fil-detail-attributes',
                parseFilamentAttributes(fdExtra.filament_attributes));

            document.getElementById('fil-detail-comment').value = d.comment || "";

            const swatch = document.getElementById('fil-detail-swatch');
            // [ALEX FIX] Gradient Swatch (Smart Field Selection)
            if (swatch) {
                // Check multi_color_hexes first, then fall back to standard color_hex
                const rawColor = d.multi_color_hexes || d.color_hex || "333";

                const direction = d.multi_color_direction || d.extra?.multi_color_direction || 'longitudinal';
                console.log("🎨 Filament Swatch Color:", rawColor, "Direction:", direction); // Debug
                const styles = getFilamentStyle(rawColor, direction);
                swatch.style.background = styles.isSolid ? styles.base : styles.frame;
                if (styles.border) swatch.style.boxShadow = 'inset 0 0 0 2px #555';
                else swatch.style.boxShadow = '';
            }

            // Link to Spoolman
            const btnLink = document.getElementById('btn-fil-open-spoolman');
            if (btnLink) {
                const baseUrl = (typeof SPOOLMAN_URL !== 'undefined' && SPOOLMAN_URL) ? SPOOLMAN_URL : "";
                btnLink.href = baseUrl ? `${baseUrl.replace(/\/$/, "")}/filament/show/${d.id}` : `/filament/show/${d.id}`;
            }

            // --- Buy More Link (Filament) ---
            const btnFilBuyMore = document.getElementById('fil-btn-buy-more');
            if (btnFilBuyMore) {
                let pUrl = d.extra?.purchase_url || "";
                if (pUrl.startsWith('"') && pUrl.endsWith('"')) pUrl = pUrl.substring(1, pUrl.length - 1);
                
                if (pUrl && pUrl.startsWith('http')) {
                    btnFilBuyMore.href = pUrl;
                    btnFilBuyMore.classList.remove('d-none');
                } else if (typeof BUY_MORE_URL_TEMPLATE !== 'undefined' && BUY_MORE_URL_TEMPLATE) {
                    const vendor = encodeURIComponent(d.vendor?.name || "Generic");
                    const material = encodeURIComponent(d.material || "PLA");
                    const color = encodeURIComponent(d.extra?.original_color || d.name || "");
                    const dynamicUrl = BUY_MORE_URL_TEMPLATE
                        .replace(/\{\{vendor\}\}/g, vendor)
                        .replace(/\{\{material\}\}/g, material)
                        .replace(/\{\{color\}\}/g, color);
                    btnFilBuyMore.href = dynamicUrl;
                    btnFilBuyMore.classList.remove('d-none');
                } else {
                    btnFilBuyMore.classList.add('d-none');
                }
            }

                // Action: Queue Swatch Label (Group 70b.6: or print it at once, by Settings →
                // 🖥️ This Browser → Label print buttons; the button's words follow it).
                const btnQueueSwatch = document.getElementById('btn-fil-print-action');
                if (btnQueueSwatch) {
                    btnQueueSwatch.onclick = () => {
                        window.labelPrintPress({ id: d.id, type: 'filament', display: d.name });
                    };
                }

                // Action: New Spool from Filament Wizard
                const btnNewSpool = document.getElementById('btn-fil-new-spool');
                if (btnNewSpool) {
                    btnNewSpool.onclick = () => {
                        if (modals.filamentModal) modals.filamentModal.hide();
                        if (window.openNewSpoolFromFilamentWizard) window.openNewSpoolFromFilamentWizard(d.id);
                    };
                }

                // Edit Filament (direct filament-only edit — no spool coupling)
                const btnEditFil = document.getElementById('btn-fil-edit');
                if (btnEditFil) {
                    btnEditFil.onclick = () => {
                        if (window.openEditFilamentForm) window.openEditFilamentForm(d);
                    };
                }
            }

            // --- NEW: Fetch Associated Spools for this Filament ---
            const listContainer = document.getElementById('fil-spools-list');
            const countBadge = document.getElementById('fil-spool-count');
            const btnQueueAll = document.getElementById('btn-queue-all-spools');
            const btnBackfill = document.getElementById('btn-fil-backfill-weights');
            const backfillCountEl = document.getElementById('btn-fil-backfill-count');

            // Only run if the HTML element exists (safety check)
            if (listContainer) {
                if (!silent) {
                    listContainer.innerHTML = "<div class='p-2 text-light text-center small'>Checking inventory...</div>";
                    delete listContainer.dataset.shownFor;
                }

                const toggleArchived = document.getElementById('toggle-show-archived');
                const allowArchived = toggleArchived ? toggleArchived.checked : false;

                fetch(`/api/spools_by_filament?id=${fid}&allow_archived=${allowArchived}`)
                    .then(r => r.json().catch(() => null).then(j => ({ ok: r.ok, status: r.status, j })),
                          () => ({ ok: false, status: 0, j: null, noAnswer: true }))
                    .then(({ ok, status, j, noAnswer }) => {
                        // Group 67.2: a list FCC couldn't read is no "No spools found"
                        // with a count of 0 (Group 52's rule).
                        if (!ok || !Array.isArray(j)) {
                            _filamentSpoolsUnread(fid, allowArchived, noAnswer ? "FCC didn't answer."
                                : ((j && (j.why || j.error)) || `FCC's answer couldn't be read (HTTP ${status}).`), silent);
                            return;
                        }
                        const spools = j;
                        _filamentSpoolsReadOk();
                        // --- NO WIGGLE CHECK (Spools) ---
                        const spoolsHash = JSON.stringify(spools);
                        if (silent && typeof state !== 'undefined' && state.lastFilamentSpoolsHash === spoolsHash) {
                            if (!silent) setProcessing(false); 
                            return;
                        }
                        if (typeof state !== 'undefined') state.lastFilamentSpoolsHash = spoolsHash;
                        // --------------------------------

                        if (!silent) setProcessing(false); // Done loading
                        listContainer.innerHTML = "";

                        listContainer.dataset.shownFor = `${fid}|${allowArchived}`;
                        if (countBadge) countBadge.dataset.count = String(spools.length);
                        if (Array.isArray(spools) && spools.length > 0) {
                            if (countBadge) countBadge.innerText = spools.length;

                            // Render List
                            spools.forEach(s => {
                                const remaining = s.remaining_weight ? Math.round(s.remaining_weight) : 0;
                                let location = s.location || "Unassigned";
                                const trail = String(s.extra?.physical_source || '').replace(/"/g, '').trim();
                                if (location === "Unassigned" && trail && !window.fccNamesUnknown(trail)) {
                                    location = trail;
                                }

                                const row = document.createElement('div');
                                row.className = "list-group-item bg-dark text-white border-secondary d-flex justify-content-between align-items-center p-2 small";

                                // Updated Layout with View Details, Add to Buffer, and Queue Buttons
                                row.innerHTML = `
                            <div class="d-flex align-items-center">
                                <span class="text-info fw-bold me-2">ID: ${s.id}</span> 
                                <span class="text-light me-2">|</span> 
                                <span>${remaining}g</span>
                            </div>
                            <div class="d-flex align-items-center">
                                <span class="badge bg-secondary me-2">${window.escHtml(location)}</span>
                                <button class="btn btn-sm btn-outline-warning py-0 px-2 me-1" 
                                    onclick="if(modals.filamentModal) modals.filamentModal.hide(); openSpoolDetails(${s.id});" 
                                    title="View Spool Details">
                                    🔍
                                </button>
                                <button class="btn btn-sm btn-outline-primary py-0 px-2 me-1" 
                                    onclick="window.openEditWizard(${s.id});" 
                                    title="Edit Spool">
                                    ✏️
                                </button>
                                <button class="btn btn-sm btn-outline-success py-0 px-2 me-1" 
                                    onclick="window.addSpoolToBuffer(${s.id})" 
                                    title="Add to Buffer">
                                    📥
                                </button>
                                <button class="btn btn-sm btn-outline-info py-0 px-2" 
                                    onclick="window.labelPrintPress({ id: ${s.id}, type: 'spool', display: ${window.SpoolCardBuilder.jsArg(`${d.name} (ID:${s.id})`)} });" 
                                    title="${typeof window.labelPrintTitle === 'function' ? window.labelPrintTitle() : 'Add to the print queue (press again for another copy)'}">
                                    🖨️
                                </button>
                            </div>
                        `;

                                listContainer.appendChild(row);
                            });

                            // Enable "Queue All" Button
                            if (btnQueueAll) {
                                btnQueueAll.style.display = 'block';
                                btnQueueAll.onclick = () => {
                                    // Every spool's label in one go (Group 70.4 f): one flag
                                    // request for them all.
                                    const { added, already } = window.addManyToQueue(spools.map(s => (
                                        { id: s.id, type: 'spool', display: `${d.name} (ID:${s.id})` })));
                                    // Group 17.2: don't auto-open the queue modal here.
                                    // Auto-opening interrupted users who wanted to keep
                                    // adding labels from other filaments/spools without
                                    // closing the queue panel each time. The toast carries
                                    // enough confirmation; the queue is reachable via the
                                    // existing top-bar button when the user actually wants it.
                                    window.queueSummaryToast(added, already, 'spool label');
                                };
                            }

                            // Backfill prompt — surfaces only when this filament has at least one
                            // spool saved with an empty (null / <= 0) spool_weight AND an inheritable
                            // value exists on the filament or its vendor.
                            if (btnBackfill && backfillCountEl) {
                                const zeroSpools = spools.filter(s => {
                                    const w = s.spool_weight;
                                    return w === null || w === undefined || Number(w) <= 0;
                                });
                                const filWt = Number(d.spool_weight);
                                const vendorWt = d.vendor && d.vendor.empty_spool_weight != null
                                    ? Number(d.vendor.empty_spool_weight) : null;
                                const inheritable = (filWt > 0) || (vendorWt != null && vendorWt > 0);
                                if (zeroSpools.length > 0 && inheritable) {
                                    backfillCountEl.innerText = zeroSpools.length;
                                    btnBackfill.style.display = 'block';
                                    btnBackfill.onclick = () => {
                                        btnBackfill.disabled = true;
                                        fetch(`/api/backfill_spool_weights/${d.id}`, { method: 'POST' })
                                            .then(r => r.json().then(j => ({ ok: r.ok, j })))
                                            .then(({ ok, j }) => {
                                                if (ok && j.success) {
                                                    showToast(`Backfilled ${j.updated} spool${j.updated === 1 ? '' : 's'} to ${j.target_weight}g (from ${j.source}).`, 'success');
                                                    if (window.refreshFilamentSpools) window.refreshFilamentSpools();
                                                } else {
                                                    showToast(j.msg || 'Backfill failed.', 'error', 7000);
                                                }
                                            })
                                            .catch(err => {
                                                showToast(`Backfill error: ${err}`, 'error', 7000);
                                            })
                                            .finally(() => { btnBackfill.disabled = false; });
                                    };
                                } else {
                                    btnBackfill.style.display = 'none';
                                }
                            }
                        } else {
                            // No spools found
                            if (countBadge) countBadge.innerText = "0";
                            listContainer.innerHTML = "<div class='p-2 text-light text-center small'>No spools found.</div>";
                            if (btnQueueAll) btnQueueAll.style.display = 'none';
                            if (btnBackfill) btnBackfill.style.display = 'none';
                        }

                        if (!silent && modals.filamentModal) modals.filamentModal.show();
                    })
                    .catch(e => {
                        if (!silent) setProcessing(false);
                        listContainer.innerHTML = "<div class='text-danger small p-2'>Error loading spools</div>";
                        if (!silent && modals.filamentModal) modals.filamentModal.show();
                    });
            } else {
                // If HTML missing, just show modal normally
                if (!silent) setProcessing(false);
                if (!silent && modals.filamentModal) modals.filamentModal.show();
            }
        })
        .catch(e => { if (!silent) setProcessing(false); console.error(e); showToast(`Couldn't read filament #${fid}. Try again in a moment.`, 'error', 7000); });
};

// --- Group 67.2: a filament's spool list FCC couldn't read -----------------
// The filament window read a failed list as "No spools found" with a count of 0.
// Now the rows a good read drew stay (a fresh open has none, and draws none), a
// notice above them says why in Group 52's read-notice look, and the count keeps
// its last number with a "?" and a dashed edge (the title bar counts' stale
// look), its tooltip saying why. The next sync pulse reads again, and a good read
// redraws and takes the notice down.
const _filamentSpoolsUnread = (fid, allowArchived, why, silent) => {
    if (!silent && typeof setProcessing === 'function') setProcessing(false);
    if (typeof state !== 'undefined') state.lastFilamentSpoolsHash = null;   // the next good read redraws
    const list = document.getElementById('fil-spools-list');
    const badge = document.getElementById('fil-spool-count');
    const kept = !!list && list.dataset.shownFor === `${fid}|${allowArchived}`;
    if (list && !kept) {
        list.innerHTML = '';
        delete list.dataset.shownFor;
        ['btn-queue-all-spools', 'btn-fil-backfill-weights'].forEach((id) => {
            const b = document.getElementById(id);
            if (b) b.style.display = 'none';
        });
    }
    const words = String(why || '').trim();
    const notice = document.getElementById('fil-spools-read-notice');
    if (notice) {
        notice.textContent = `⚠️ This filament's spools couldn't be read just now${words ? ': ' + words : '.'}`
            + (kept ? ' These are from the last answer.' : '')
            + ' FCC tries again every few seconds.';
        notice.style.display = 'block';
    }
    if (badge) {
        const last = kept && badge.dataset.count != null ? String(badge.dataset.count) : '';
        badge.textContent = `${last}?`;
        badge.dataset.read = 'failed';
        const tip = `This filament's spools couldn't be read just now${words ? ': ' + words : '.'}`
            + (last ? ` ${last} is the count from the last answer.` : '');
        badge.title = tip;
        badge.setAttribute('aria-label', `${last ? last + ' spools, not read again: ' : 'Not read: '}${tip}`);
    }
    if (!silent && typeof modals !== 'undefined' && modals.filamentModal) modals.filamentModal.show();
};
const _filamentSpoolsReadOk = () => {
    const notice = document.getElementById('fil-spools-read-notice');
    if (notice) { notice.style.display = 'none'; notice.textContent = ''; }
    const badge = document.getElementById('fil-spool-count');
    if (badge) {
        delete badge.dataset.read;
        badge.removeAttribute('title');
        badge.removeAttribute('aria-label');
    }
};
// Every spool of a filament, archived ones included, counted for a question
// (Delete this filament…, Merge…): {count, archived}, or null when FCC couldn't
// read the list (Spoolman, or FCC, didn't answer; an answer that isn't the list).
// Group 67.2 (C5): a question that can't show its count doesn't open.
window.fccCountFilamentSpools = async (fid) => {
    try {
        const r = await fetch(`/api/spools_by_filament?id=${encodeURIComponent(fid)}&allow_archived=true`);
        const j = await r.json().catch(() => null);
        if (!r.ok || !Array.isArray(j)) return null;
        return { count: j.length, archived: j.filter(s => s && s.archived).length };
    } catch (_e) {
        return null;
    }
};

// --- SMART SYNC LISTENER ---
document.addEventListener('inventory:sync-pulse', () => {
    // 1. Sync Spool Modal
    const spoolModal = document.getElementById('spoolModal');
    if (spoolModal && spoolModal.classList.contains('show')) {
        const id = document.getElementById('detail-id').innerText;
        if (id) openSpoolDetails(id, true); // Silent Refresh
    }

    // 2. Sync Filament Modal
    const filModal = document.getElementById('filamentModal');
    if (filModal && filModal.classList.contains('show')) {
        const fid = document.getElementById('fil-detail-id').innerText;
        if (fid) openFilamentDetails(fid, true); // Silent Refresh
    }
});

// --- THE POPUPS OVER A WINDOW (Group 73) ---
// A window's ✏️ opens its popup once FCC has read what it lists: by then the window may be closed, or
// show another record, and nothing opens. Drawn in the closed window the popup was out of sight, and
// still held the scans. Returns gone(): whether the window that showed `id` at the press does no more.
// The newest press of any ✏️ opens its popup (_popupAsk): an older one's list, come late, opens nothing.
let _popupAsk = 0;
const _windowShows = (modalId, idElement, id) => {
    const win = document.getElementById(modalId);
    const shown = document.getElementById(idElement);
    return !!win && win.classList.contains('show') && (!shown || String(shown.innerText).trim() === String(id));
};
const _windowGone = (...which) => {
    const was = _windowShows(...which);
    return () => was && !_windowShows(...which);
};

// A popup is its window's record's: it goes when the window shows another (the answer of a scan
// read before the popup came up).
const _popupGoesWith = (kind) => {
    const win = document.getElementById(kind === 'spool' ? 'spoolModal' : 'filamentModal');
    const popup = window.Swal && Swal.getPopup && Swal.getPopup();
    if (win && popup && popup.hasAttribute('data-fcc-scan-keys') && win.contains(popup)) Swal.close();
};

// A scan answers no popup: with the keyboard on its button the scan's Enter pressed it (a label
// scanned over "Swatch Printed?" saved the line it opened on), and in a box the label was typed in.
// SweetAlert2 stops the popup's keys, so the popup is marked for the scan path, which it holds; a
// line of its own says so. `boxes`: the ids of its boxes. And it goes with the window it is drawn in,
// `win`: left in a closed one it was out of sight, and held every scan. Returns the release. (A popup
// another takes the place of hears no willClose: its key listeners look whether it is still there.)
const _popupBoxes = new Set();
let _popupCapture = false;
const _popupHoldsScans = (popup, title, { win, hint, cancel, boxes }) => {
    popup.setAttribute('data-fcc-scan-keys', '');
    const withWindow = () => { if (popup.isConnected !== false) Swal.close(); };
    if (win) win.addEventListener('hidden.bs.modal', withWindow);
    boxes.forEach((id) => _popupBoxes.add(id));
    if (!_popupCapture && window.installFieldScanCapture) {
        _popupCapture = true;
        window.installFieldScanCapture({ labels: true, match: (el) => _popupBoxes.has(el.id) });
    }
    const leaveWindow = () => { if (win) win.removeEventListener('hidden.bs.modal', withWindow); };
    if (!window.fccHoldScans) return leaveWindow;
    const line = document.createElement('div');
    line.className = 'small mt-2 text-warning text-start';
    line.setAttribute('role', 'status');
    (popup.querySelector('.swal2-html-container') || popup).appendChild(line);
    const release = window.fccHoldScans({ title, element: popup, hint, cancel, flash: (msg) => { line.textContent = msg; } });
    return () => { leaveWindow(); release(); };
};

// Saves the one field a popup of the filament window changed (`field`: its name there). The
// record's other extras go along, as read just before. `saved()`: once it is. An error is drawn in the
// window that is up then (on the page behind it, that window's focus trap kept the keyboard), and names
// the filament when that shows another.
const _saveFilamentField = (filamentId, key, value, field, saved) => {
    const failed = (title, text) => Swal.fire({
        target: Array.from(document.querySelectorAll('.modal.show')).pop() || document.body,
        icon: 'error', title, background: '#1e1e1e', color: '#fff',
        text: _windowShows('filamentModal', 'fil-detail-id', filamentId) ? text : `Filament #${filamentId}: ${text}`,
    });
    let sent = false;
    return fetch(`/api/filaments/${filamentId}`)
        .then(r => r.json())
        .then(res => {
            const merged = { ...((res && res.data && res.data.extra) || {}), [key]: value };
            sent = true;
            return fetch('/api/update_filament', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ id: filamentId, data: { extra: merged } }),
            }).then(r => r.json());
        })
        .then(saveRes => {
            if (!saveRes || !saveRes.success) {
                // The review of Group 67 (B4): a lost answer may have landed.
                failed(saveRes && saveRes.may_have_saved ? "Couldn't tell whether it saved" : 'Save failed',
                    (saveRes && saveRes.msg) || 'Spoolman rejected the update');
                return;
            }
            saved();
            // A clear Spoolman didn't take (the server says which).
            if (saveRes.warning && typeof showToast === 'function') showToast(saveRes.warning, 'warning', 7000);
            openFilamentDetails(filamentId, true);
        })
        .catch((e) => {
            console.error(e);
            if (sent) failed("Couldn't tell whether it saved", window.fccNoAnswer(`${field} was saved`, `Open filament #${filamentId} again to see.`, e));
            else failed('Nothing was saved', `Couldn't read filament #${filamentId}. Try again in a moment.`);
        });
};

// --- SLICER PROFILE EDIT (Filament Details Modal Pencil) ---
// Opens a Swal-style picker over the filament details modal so users can
// change the slicer_profile without leaving the fact-card view. Stacks
// inside #filamentModal via Swal `target` (same trick promptEditLocation
// uses for spoolModal).
window.promptEditSlicerProfile = (filamentId, currentProfile) => {
    const escHtml = (s) => String(s == null ? '' : s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    const ask = ++_popupAsk;
    const gone = _windowGone('filamentModal', 'fil-detail-id', filamentId);
    let letScansGo = () => {};
    fetch('/api/external/fields')
        .then(r => r.json())
        .catch(() => null)
        .then(d => {
            if (ask !== _popupAsk || gone()) return;
            if (!d || !d.success) {
                Swal.fire({
                    target: document.getElementById('filamentModal') || document.body,
                    icon: 'error',
                    title: 'Could not load profile choices',
                    background: '#1e1e1e', color: '#fff',
                });
                return;
            }
            const fields = (d.fields && d.fields.filament) || [];
            const slicerField = fields.find(f => f.key === 'slicer_profile');
            const choices = slicerField && Array.isArray(slicerField.choices) ? slicerField.choices : [];

            const items = [{ id: '', name: '-- (none) --' }, ...choices.map(c => ({ id: c, name: c }))];
            const listHtml = items.map(it => `
                <div class="swal-slicer-item p-2 border-bottom border-dark cursor-pointer text-light"
                     data-id="${escHtml(it.id)}"
                     style="transition:0.2s; ${it.id === currentProfile ? 'background:#444;' : 'background:transparent;'}">
                    ${escHtml(it.name)}
                </div>
            `).join('');

            Swal.fire({
                target: document.getElementById('filamentModal') || document.body,
                title: 'Change Slicer Profile',
                html: `
                    <div class="text-start">
                        <label class="form-label text-info small mb-1">Search Profiles</label>
                        <input type="text" id="swal-slicer-search" class="form-control bg-dark text-white border-info mb-2" placeholder="Type to filter..." autocomplete="off">
                        <input type="hidden" id="swal-slicer-value" value="${escHtml(currentProfile)}">
                        <div id="swal-slicer-list" class="border border-secondary rounded mb-2" style="max-height:200px;overflow-y:auto;background:#111;">
                            ${listHtml}
                        </div>
                        <label class="form-label text-info small mb-1">Or add a new profile</label>
                        <input type="text" id="swal-slicer-new" class="form-control bg-dark text-white border-info" placeholder="New profile name…" autocomplete="off">
                    </div>
                `,
                showCancelButton: true,
                confirmButtonColor: '#0dcaf0',
                background: '#1e1e1e',
                color: '#fff',
                confirmButtonText: 'Save',
                allowEscapeKey: true,
                allowOutsideClick: false,
                didOpen: () => {
                    const popup = Swal.getPopup();
                    if (window.fccHelpGivesWay) window.fccHelpGivesWay(popup);
                    const search = popup.querySelector('#swal-slicer-search');
                    const hidden = popup.querySelector('#swal-slicer-value');
                    const newInp = popup.querySelector('#swal-slicer-new');
                    const list   = popup.querySelector('#swal-slicer-list');
                    letScansGo = _popupHoldsScans(popup, 'Change Slicer Profile', {
                        win: document.getElementById('filamentModal'),
                        hint: 'Pick the profile and press Save, or press Cancel and then scan',
                        cancel: () => Swal.close(), boxes: ['swal-slicer-search', 'swal-slicer-new'],
                    });
                    if (search) search.focus();

                    if (list) {
                        list.querySelectorAll('.swal-slicer-item').forEach(el => {
                            el.addEventListener('click', () => {
                                hidden.value = el.dataset.id;
                                if (newInp) newInp.value = '';
                                list.querySelectorAll('.swal-slicer-item').forEach(o => { o.style.background = 'transparent'; });
                                el.style.background = '#444';
                            });
                        });
                    }
                    if (search && list) {
                        search.addEventListener('input', () => {
                            const q = search.value.toLowerCase();
                            list.querySelectorAll('.swal-slicer-item').forEach(el => {
                                el.style.display = el.textContent.toLowerCase().includes(q) ? '' : 'none';
                            });
                        });
                    }
                    if (newInp && list) {
                        // A new name stands in for the pick; taken out again, the pick is back (a label
                        // scanned there left nothing picked, and Save took the profile off).
                        newInp.addEventListener('input', () => {
                            const typed = newInp.value.trim();
                            list.querySelectorAll('.swal-slicer-item').forEach(o => {
                                o.style.background = !typed && o.dataset.id === hidden.value ? '#444' : 'transparent';
                            });
                        });
                    }
                },
                willClose: () => letScansGo(),
                preConfirm: () => {
                    const popup = Swal.getPopup();
                    const newVal = (popup.querySelector('#swal-slicer-new')?.value || '').trim();
                    const selVal = popup.querySelector('#swal-slicer-value')?.value || '';
                    return { value: newVal || selVal, isNew: !!newVal };
                }
            }).then(result => {
                if (!result.isConfirmed) return;
                const { value: newProfile, isNew } = result.value;
                if (newProfile === currentProfile) return;
                // (none): the clear sentinel. A key left out is KEPT (the server merges
                // against the live record), so "(none)" used to change nothing (2026-10-21).
                _saveFilamentField(filamentId, 'slicer_profile', newProfile ? `"${newProfile}"` : window.FCC_DELETE_EXTRA, 'Slicer Profile', () => {
                    if (isNew && newProfile) {
                        fetch('/api/external/fields/add_choice', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ entity_type: 'filament', key: 'slicer_profile', new_choice: newProfile }),
                        }).catch(() => {});
                    }
                    if (typeof showToast === 'function') showToast('Slicer profile updated', 'success', 4000);
                });
            });
        });
};

// L17 — inline editor for the filament's "Swatch Printed" (sample_printed)
// status. Mirrors promptEditSlicerProfile: a Swal targeted at the filament
// modal, saved by _saveFilamentField.
// The scan pipeline only ever SETS sample_printed=true (on a FIL: label
// confirm, app.py); this Details-modal toggle is the only surface that can
// set it to false or clear it to "unknown" independently of a scan.
window.promptEditSampleStatus = (filamentId, currentValue) => {
    const cur = currentValue || '';
    const opts = [
        { id: 'true',  label: '✅ Yes — swatch printed' },
        { id: 'false', label: 'No — not printed' },
        { id: '',      label: '❔ Unknown / clear' },
    ];
    // Custom dark-themed list — NOT Swal's input:'radio', whose .swal2-radio
    // widget paints a white pill, leaving our white popup text white-on-white.
    // Mirrors promptEditSlicerProfile's theme-correct selection list.
    const listHtml = opts.map(o => `
        <div class="swal-sample-item p-2 border-bottom border-dark text-light"
             data-id="${o.id}"
             style="cursor:pointer; transition:0.2s; ${o.id === cur ? 'background:#444;' : 'background:transparent;'}">
            ${o.label}
        </div>
    `).join('');

    let docKeyHandler = null;  // document-level arrow-nav handler; removed on close
    let letScansGo = () => {};
    _popupAsk += 1;

    Swal.fire({
        target: document.getElementById('filamentModal') || document.body,
        title: '🎨 Swatch Printed?',
        html: `
            <div class="text-start">
                <input type="hidden" id="swal-sample-value" value="${cur}">
                <div id="swal-sample-list" class="border border-secondary rounded" style="background:#111;">
                    ${listHtml}
                </div>
            </div>
        `,
        heightAuto: false,  // don't reflow <body> — was shifting the dashboard QR deck down
        showCancelButton: true,
        confirmButtonText: 'Save',
        confirmButtonColor: '#0dcaf0',
        background: '#1e1e1e',
        color: '#fff',
        allowEscapeKey: true,
        allowOutsideClick: false,
        didOpen: () => {
            const popup = Swal.getPopup();
            if (window.fccHelpGivesWay) window.fccHelpGivesWay(popup);
            const hidden = popup.querySelector('#swal-sample-value');
            const list = popup.querySelector('#swal-sample-list');
            const items = list ? Array.from(list.querySelectorAll('.swal-sample-item')) : [];
            letScansGo = _popupHoldsScans(popup, 'Swatch Printed?', {
                win: document.getElementById('filamentModal'), boxes: [],
                hint: 'Pick one and press Save, or press Cancel and then scan', cancel: () => Swal.close(),
            });
            let idx = Math.max(0, items.findIndex(el => el.dataset.id === cur));
            const paint = () => {
                items.forEach((el, i) => { el.style.background = (i === idx) ? '#444' : 'transparent'; });
                if (items[idx]) hidden.value = items[idx].dataset.id;
            };
            paint();
            items.forEach((el, i) => el.addEventListener('click', () => { idx = i; paint(); }));
            // Keyboard nav (CLAUDE.md idiom): ↑/↓ move the highlight; Enter saves and
            // Escape cancels via Swal's own handlers. Listen on document, not the
            // popup — Swal parks focus outside our list, so a popup-scoped listener
            // never receives the keydown. Removed in willClose.
            docKeyHandler = (e) => {
                // Another popup took its place, with no willClose: the arrows were dead on the whole page.
                if (popup.isConnected === false) { document.removeEventListener('keydown', docKeyHandler, true); return; }
                if (!items.length) return;
                if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                    // Capture phase + stopImmediatePropagation so we beat Swal's own
                    // keydown handler, which otherwise moves focus between the
                    // confirm/cancel buttons and swallows the event before it bubbles.
                    e.preventDefault();
                    e.stopImmediatePropagation();
                    idx = (idx + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length;
                    paint();
                }
            };
            document.addEventListener('keydown', docKeyHandler, true);
        },
        willClose: () => {
            letScansGo();
            if (docKeyHandler) document.removeEventListener('keydown', docKeyHandler, true);
        },
        preConfirm: () => {
            const popup = Swal.getPopup();
            return popup.querySelector('#swal-sample-value')?.value ?? '';
        },
    }).then(result => {
        if (!result.isConfirmed) return;
        const choice = result.value;                  // 'true' | 'false' | ''
        if (choice === (currentValue || '')) return;  // unchanged → no-op

        // A raw JS boolean: spoolman_api.update_filament normalizes bools to the stored
        // "true"/"false" form, matching the label-confirm write path. The clear sentinel
        // takes it back to "unknown"; a key left out is KEPT (the server merges against the
        // live record), so "Unknown / clear" used to leave it as it was (2026-10-21).
        const value = choice === 'true' ? true : choice === 'false' ? false : window.FCC_DELETE_EXTRA;
        _saveFilamentField(filamentId, 'sample_printed', value, 'Swatch Printed', () => {
            if (typeof showToast === 'function') showToast('Swatch status updated', 'success', 4000);
        });
    });
};

// --- MOVE FROM A CARD (Group 48.3) ---
// The ✏️ beside a search or buffer card's 📍 badge: Force Location for that
// spool with the spool window closed (Derek's option B, 2026-10-19: the badge
// keeps opening the location; this is the pair the spool window already has).
// From a search card the search panel closes first (its focus trap would take
// the dialog's input); a buffer card's spool leaves the buffer once its move
// has landed, as a location scan's does. No new write path: Force Location's
// own doors (manage_contents add, the box and Printer pickers).
// Where the spool IS comes from its own record, read first (Group 51 review,
// browser-4), as the spool window's ✏️ passes Spoolman's location. A card can't
// say: a loaded spool's card is a ghost filed at its box, so the dialog opened
// on Unassigned and a Force Move with no pick took the spool off its head. A
// read that fails opens nothing.
window.moveSpoolFromCard = (spoolId, from) => {
    const sid = String(spoolId);
    const ask = ++_popupAsk;       // this card's, unless another's ✏️ is pressed while it is read
    const unread = (why) => {
        const msg = `Couldn't read #${sid} from Spoolman, so FCC can't show where it is: nothing was opened. `
            + `Try again in a few seconds`;
        showToast(`⚠️ ${msg}`, 'warning', 7000);
        if (window.logClientEvent) window.logClientEvent(`⚠️ ✏️ on #${sid}: ${msg}${why ? ` (${window.escHtml(why)})` : ''}.`, 'WARNING');   // log-text-ok: constant words and the spool's number
    };
    (window.fetchT || fetch)(`/api/spool_details?id=${encodeURIComponent(sid)}`)
        .then(r => (r.ok ? r.json() : (r.status === 404 ? r.json().then(
            b => ({ gone: (b && typeof b.error === 'string' && b.error) || `There is no spool #${sid} in Spoolman.` }),
            () => ({ gone: `There is no spool #${sid} in Spoolman.` })) : null)))
        .then(d => {
            // Review of Group 67.1 (tests-T6): Spoolman's 404 is said as the route says
            // it, never "couldn't read"; a 502 or no answer still reads as that.
            if (d && d.gone) {
                showToast(`⚠️ ${d.gone} Nothing was opened.`, 'warning', 7000);
                if (window.logClientEvent) window.logClientEvent(`⚠️ ✏️ on #${sid}: ${window.escHtml(d.gone)}`, 'WARNING');
                return;
            }
            if (!d || String(d.id) !== sid) { unread(); return; }
            if (ask !== _popupAsk) return;
            if (from === 'search' && window.SearchEngine && window.SearchEngine.offcanvas) {
                try { window.SearchEngine.offcanvas.hide(); } catch (_) { /* noop */ }
            }
            window.promptEditLocation(sid, String(d.location || '').trim(), {
                fromCard: true,
                onDone: () => {
                    if (from !== 'buffer' || !Array.isArray(state.heldSpools)) return;
                    if (!state.heldSpools.some(s => String(s.id) === sid)) return;
                    state.heldSpools = state.heldSpools.filter(s => String(s.id) !== sid);
                    if (window._recentlyAssignedOut) window._recentlyAssignedOut.set(sid, Date.now());
                    if (typeof renderBuffer === 'function') renderBuffer();
                },
            });
        })
        .catch(e => unread(e && e.message));
};

// --- MANUAL LOCATION OVERRIDE ---
// `opts` (Group 48.3): {fromCard, onDone(res)}. From a search or buffer card's
// ✏️ the spool window is closed, so the dialog mounts on the page body and its
// questions have no host window (on `#spoolModal` they drew inside a hidden
// window: invisible), the hidden spool window isn't refreshed, and `onDone`
// hears a move that landed. Without it: the spool window's ✏️, as before.
// `opts.host` (Group 63 review, K03 / K15): a Bootstrap window that is open under
// it (the weigh-out list, the wizard: the refill question's Pick a place…). The
// dialog is drawn inside it, as the spool window's ✏️ draws inside #spoolModal:
// on the page body, that window's focus trap took the keyboard from its search
// box (and in the weigh-out list a digit typed for it went into a spool's
// weight box). Its questions are hosted there too. `opts.onSettled(outcome, words)`:
// once, however it ends ('moved', 'failed' with why, 'cancelled', 'error'), from
// fccForceMove, or here when its place list can't be read ('failed').
window.promptEditLocation = (spoolId, currentLoc, opts = {}) => {
    const fromCard = !!(opts && opts.fromCard);
    const ask = ++_popupAsk;
    const gone = fromCard ? () => false : _windowGone('spoolModal', 'detail-id', spoolId);
    // Where it is drawn is decided as it opens, after the place list's read (review
    // round 2: a window closed during that read got the list drawn inside it, out of
    // sight, taking every Escape, and the weigh questions waiting behind it waited
    // for good): the window it was asked over while that is still open, else the
    // page body. A search panel that is up is closed first, window or not (its
    // focus trap took the keyboard, as moveSpoolFromCard closes it first; review
    // round 3: over a window it stayed open, the list drawn in that window under
    // the panel and its backdrop).
    const shownHost = () => ((opts && opts.host && opts.host.classList && opts.host.classList.contains('show'))
        ? opts.host : null);
    // `words`: why it ended, for a caller whose own question covers the toast
    // (review round 3: the refill question asked again with no reason on it).
    const settled = (outcome, words = '') => {
        if (opts && typeof opts.onSettled === 'function') {
            try { opts.onSettled(outcome, words); } catch (e) { console.error(e); }
        }
    };
    let defaultLoc = currentLoc || "Unassigned";
    if (defaultLoc.startsWith("Deployed: ")) defaultLoc = defaultLoc.replace("Deployed: ", "");
    // The spool window's ✏️ hands over its badge's words, and at Unknown those are
    // no place: a Force Move with no pick wrote them to the spool as its location.
    if (defaultLoc.startsWith("❓")) defaultLoc = "UNKNOWN";
    if (defaultLoc === "Unassigned") defaultLoc = "";

    (window.fetchT || fetch)('/api/locations')
        .then(r => r.json())
        .then(locs => {
            if (ask !== _popupAsk || gone()) {
                settled('cancelled');
                return;
            }
            // An answer that isn't a list is no place list (review round 4: FCC's own
            // answer for a locations.json it can't read, a 500 with a JSON error, drew
            // a list holding only "-- Unassigned --", and said nothing), as
            // fccForceMove reads one: the catch below says so and asks again.
            if (!Array.isArray(locs)) throw new Error((locs && locs.error) || 'the place list is not a list');
            const hostEl = fromCard ? shownHost() : null;
            if (fromCard) {
                const panel = document.querySelector('.offcanvas.show');
                if (panel && window.bootstrap && window.bootstrap.Offcanvas) {
                    try { window.bootstrap.Offcanvas.getOrCreateInstance(panel).hide(); } catch (_) { /* noop */ }
                }
            }
            const validLocs = [{id: "", name: "-- Unassigned --"}];
            if (Array.isArray(locs)) {
                locs.forEach(l => {
                    const type = (l.Type || '').toLowerCase();
                    // Never a toolhead (window.isToolheadType: a custom Type that only
                    // holds a head's word, "Toolbox", is a place like any other).
                    if (window.isToolheadType(l.Type) || type === 'virtual') return;
                    // L271 Phase 5: Wall Shelf/Row are structural grouping nodes, never spool targets.
                    if (type === 'wall shelf' || type === 'row') return;
                    if (l.LocationID === 'Unassigned') return;
                    validLocs.push({id: l.LocationID, name: `${l.Name} (${l.LocationID})`});
                });
            }
            // Its place in the row's own spelling: a move of FCC's files a spool in capitals.
            const isAt = (l) => l.id && String(l.id).trim().toUpperCase() === defaultLoc.trim().toUpperCase();
            defaultLoc = (validLocs.find((l) => l.id === defaultLoc) || validLocs.find(isAt) || { id: defaultLoc }).id;

            // Group 71.2: a place's id and name are whatever the place editor was given: text
            // here, and data-id gives the id itself back (a quote in one cut it short, and
            // Force Move sent the spool to a place FCC doesn't have).
            const esc = window.escHtml;
            let listHtml = validLocs.map(l => `
                <div class="swal-loc-item p-2 border-bottom border-dark cursor-pointer text-light" data-id="${esc(l.id)}" style="transition:0.2s; ${l.id === defaultLoc ? 'background:#444;' : 'background:transparent;'}">
                    ${esc(l.name)}
                </div>
            `).join('');

            Swal.fire({
                target: fromCard ? (hostEl || document.body) : (document.getElementById('spoolModal') || document.body),
                title: 'Force Location Override',
                html: `
                    <div class="text-start">
                        <label class="form-label text-warning small mb-1" for="swal-override-search">Find the new place</label>
                        <input type="text" id="swal-override-search" class="form-control bg-dark text-white border-warning mb-2" placeholder="Type to filter..." autocomplete="off">
                        <input type="hidden" id="swal-override-loc" value="${esc(defaultLoc)}">
                        <div id="swal-loc-list-container" class="border border-secondary rounded" style="max-height: 200px; overflow-y: auto; background: #111;">
                            ${listHtml}
                        </div>
                        <small class="text-light mt-2 d-block" id="swal-override-where" role="status"></small>
                    </div>
                `,
                showCancelButton: true,
                confirmButtonColor: '#ffaa00',
                background: '#1e1e1e',
                color: '#fff',
                confirmButtonText: 'Force Move',
                // Its help (Group 73): the popup's own name, for the registry (help_texts.js).
                customClass: { popup: 'fcc-force-location' },
                allowEscapeKey: false,
                allowOutsideClick: false,
                didOpen: () => {
                    const popup = Swal.getPopup();
                    if (window.fccHelpGivesWay) window.fccHelpGivesWay(popup);
                    const searchInput = popup.querySelector('#swal-override-search');
                    const hiddenInput = popup.querySelector('#swal-override-loc');
                    const items = popup.querySelectorAll('.swal-loc-item');
                    if (window.fccCornerHelpHtml) popup.insertAdjacentHTML('beforeend', window.fccCornerHelpHtml('fcc-escape-confirm-overlay', 'window'));

                    // Group 73: the picked place, drawn and said the same way whoever picks it. ↑ ↓
                    // only highlighted a place, in the picked one's color, and Force Move sent the
                    // spool to the place picked before (or back to the one it was in): a highlighted
                    // place is the picked one now, and the line under the list names it.
                    const whereLine = popup.querySelector('#swal-override-where');
                    const letScansGo = _popupHoldsScans(popup, 'Force Location Override', {
                        win: fromCard ? hostEl : document.getElementById('spoolModal'),
                        hint: 'Pick the place in the list, or press Cancel and then scan',
                        // It asks, as its button does; the label scanned again answers that yes (a
                        // scanner's double read, inside 1.5 s, doesn't).
                        cancel: () => {
                            if (!confirmShowing()) { showConfirmOverlay(); return false; }
                            if (Date.now() - askedAt < 1500) return false;
                            Swal.close();
                            return true;
                        },
                        boxes: ['swal-override-search'],
                    });
                    const sayWhere = () => {
                        const id = hiddenInput.value;
                        const item = Array.from(items).find((i) => i.getAttribute('data-id') === id);
                        const name = item && item.textContent.trim();
                        whereLine.textContent = id === defaultLoc
                            ? (id && item ? `It is in ${name} now. Pick the place it goes to, then press Force Move.` : 'Pick the place it goes to, then press Force Move.')
                            : (id ? `Force Move puts it in ${name}, without scanning its label.` : 'Force Move takes it out of its place, to Unassigned.');
                    };
                    const pick = (item) => {
                        items.forEach(i => { i.style.background = 'transparent'; });
                        item.style.background = '#444';
                        hiddenInput.value = item.getAttribute('data-id');
                        sayWhere();
                    };
                    sayWhere();

                    // Auto-focus the search input
                    searchInput.focus();

                    // Inject kb-active style (scoped to popup, removed on close)
                    const styleTag = document.createElement('style');
                    styleTag.textContent = '.swal-loc-item.kb-active { background: #444 !important; }';
                    popup.appendChild(styleTag);

                    // Keyboard navigation helpers
                    let kbIndex = -1;
                    const getVisibleItems = () => Array.from(items).filter(i => i.style.display !== 'none');
                    const clearKbHighlight = () => {
                        items.forEach(i => i.classList.remove('kb-active'));
                        kbIndex = -1;
                    };
                    const applyKbHighlight = (visibleItems, index) => {
                        items.forEach(i => i.classList.remove('kb-active'));
                        if (index >= 0 && index < visibleItems.length) {
                            visibleItems[index].classList.add('kb-active');
                            const container = popup.querySelector('#swal-loc-list-container');
                            const itemRect = visibleItems[index].getBoundingClientRect();
                            const contRect = container.getBoundingClientRect();
                            if (itemRect.bottom > contRect.bottom) {
                                container.scrollTop += (itemRect.bottom - contRect.bottom);
                            } else if (itemRect.top < contRect.top) {
                                container.scrollTop -= (contRect.top - itemRect.top);
                            }
                        }
                    };

                    // Escape confirmation overlay — Group 15: routed through
                    // window.mountOverlay (tier 'confirm' so it sits above the
                    // host Swal). The OLD implementation appended a div inside
                    // popup with z-index:10; the new version creates a
                    // full-screen confirm overlay on demand and cleans up via
                    // handle.cleanup(). Same #fcc-escape-confirm-overlay /
                    // #fcc-escape-yes / #fcc-escape-no IDs are preserved for
                    // existing tests + selectors.
                    let confirmHandle = null, askedAt = 0;
                    const hideConfirmOverlay = () => {
                        if (confirmHandle) {
                            try { confirmHandle.cleanup(); } catch (_) { /* noop */ }
                            confirmHandle = null;
                        }
                        if (searchInput) searchInput.focus();
                    };
                    const showConfirmOverlay = () => {
                        if (confirmHandle) return;
                        askedAt = Date.now();
                        confirmHandle = window.mountOverlay({
                            id: 'fcc-escape-confirm-overlay',
                            tier: 'confirm',
                            focusGuard: true,
                            initialFocus: '#fcc-escape-no',
                            onEscape: hideConfirmOverlay,
                            content: `
                                <div style="position:relative; background:#1e1e1e; color:#fff; border:2px solid #ffaa00; border-radius:8px; padding:20px 24px; text-align:center;">
                                    ${window.fccCornerHelpHtml ? window.fccCornerHelpHtml('fcc-escape-confirm-overlay') : ''}
                                    <div style="font-size:1.2em; font-weight:bold; color:#fff; margin-bottom:6px; padding:0 2rem;">Cancel Override?</div>
                                    <div style="color:#ccc; font-size:0.9em; margin-bottom:12px;">Close without moving the spool? It stays where it is.</div>
                                    <div style="display:flex; gap:10px; margin-top:8px; justify-content:center;">
                                        <button id="fcc-escape-yes" class="btn btn-danger btn-sm" style="min-width:100px;">Yes, close</button>
                                        <button id="fcc-escape-no" class="btn btn-secondary btn-sm" style="min-width:100px;">No, go back</button>
                                    </div>
                                </div>
                            `,
                        });
                        const ov = confirmHandle.element;
                        const escYes = ov.querySelector('#fcc-escape-yes');
                        const escNo = ov.querySelector('#fcc-escape-no');
                        // The list lies under them, and a double click there moves the spool (21.5):
                        // one on "No, go back" did, with nobody having picked a place.
                        const closing = window.fccClosingClick || ((fn) => fn);
                        escYes.addEventListener('click', closing(() => Swal.close()));
                        escNo.addEventListener('click', closing(hideConfirmOverlay));
                        // Arrow keys switch focus between Yes/No buttons. Tab is
                        // mountOverlay's (trapTab, Group 62.4): it also brings a focus
                        // left outside back, which a handler on this overlay never heard.
                        ov.addEventListener('keydown', (e) => {
                            if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
                                e.preventDefault();
                                const target = document.activeElement === escYes ? escNo : escYes;
                                target.focus();
                            }
                        });
                    };
                    // Back-compat: existing keydown branches below still consult
                    // confirmShowing — read from the handle's existence.
                    const confirmShowing = () => confirmHandle !== null;

                    let pickedSinceTyping = false;
                    searchInput.addEventListener('input', (e) => {
                        pickedSinceTyping = false;
                        const term = e.target.value.toLowerCase();
                        items.forEach(item => {
                            if (item.innerText.toLowerCase().includes(term)) item.style.display = 'block';
                            else item.style.display = 'none';
                        });
                        clearKbHighlight();
                    });

                    // Group 10.2/10.10 parity with wizardBindCombobox: if the
                    // user re-focuses the search input (e.g. after typing,
                    // clicking an item, then coming back to pick a different
                    // one), reveal the full list again — don't keep the prior
                    // filter applied to a no-longer-relevant query. Only after a
                    // pick (Group 73): a window that closes over this one (its
                    // help) hands the keyboard back here, and so does the browser
                    // itself when the person comes back to it, and each emptied
                    // the filter they were typing.
                    searchInput.addEventListener('focus', () => {
                        if (!pickedSinceTyping || searchInput.value === '') return;
                        pickedSinceTyping = false;
                        searchInput.value = '';
                        items.forEach(item => { item.style.display = 'block'; });
                        clearKbHighlight();
                    });

                    items.forEach(item => {
                        item.addEventListener('click', () => {
                            clearKbHighlight();
                            pick(item);
                            pickedSinceTyping = true;
                        });
                        // 21.5 — double-click commits the override in one gesture
                        // (mouse equivalent of arrow+Enter): select this entry,
                        // then trigger the same confirm path the Force button
                        // runs. preConfirm reads #swal-override-loc, which we set
                        // here first. Single-click + Force and keyboard nav are
                        // unchanged — dblclick is purely a shortcut on top.
                        item.addEventListener('dblclick', () => {
                            clearKbHighlight();
                            pick(item);
                            if (confirmShowing()) return; // don't commit while the cancel-confirm overlay is up
                            Swal.clickConfirm();
                        });
                        item.addEventListener('mouseenter', (e) => {
                            if (!window.fccMouseMoved(e)) return;
                            clearKbHighlight();
                            if(hiddenInput.value !== item.getAttribute('data-id')) item.style.background = '#222';
                        });
                        item.addEventListener('mouseleave', () => { if(hiddenInput.value !== item.getAttribute('data-id')) item.style.background = 'transparent'; });
                    });

                    // Keyboard navigation on search input
                    searchInput.addEventListener('keydown', (e) => {
                        if (confirmShowing()) return;
                        const visible = getVisibleItems();

                        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                            if (!visible.length) return;
                            e.preventDefault();
                            if (e.key === 'ArrowDown') {
                                kbIndex = kbIndex + 1 >= visible.length ? 0 : kbIndex + 1;
                            } else {
                                kbIndex = kbIndex - 1 < 0 ? visible.length - 1 : kbIndex - 1;
                            }
                            applyKbHighlight(visible, kbIndex);
                            pick(visible[kbIndex]);
                            return;
                        }

                        if (e.key === 'Enter') {
                            e.preventDefault();
                            if (kbIndex >= 0 && kbIndex < visible.length) {
                                pick(visible[kbIndex]);
                                clearKbHighlight();
                            }
                            return;
                        }
                    });

                    // Escape key — listen on window in capture phase so we win against
                    // SweetAlert2's focus-trap handler, which otherwise stops propagation
                    // between window and document when focus lands on overlay buttons.
                    // Bubble-phase listeners on the popup never see the second Escape in
                    // that state. Group 15 — when the mountOverlay confirm is up,
                    // its own onEscape (document-capture) handles the close; we let
                    // the event through by returning early so mountOverlay sees it.
                    const escKeyHandler = (e) => {
                        // Another popup took its place, with no willClose.
                        if (popup.isConnected === false) { popup.__fccEscCleanup(); return; }
                        if (e.key !== 'Escape') return;
                        // If the confirm overlay is already up, let mountOverlay's
                        // onEscape take it (it uses stopImmediatePropagation).
                        if (confirmShowing()) return;
                        // The shortcut window over it takes this Escape (it closes
                        // only itself); "Cancel Override?" opened under it, unseen.
                        if (window.fccShortcutsUp && window.fccShortcutsUp()) return;
                        e.preventDefault();
                        e.stopImmediatePropagation();
                        showConfirmOverlay();
                    };
                    window.addEventListener('keydown', escKeyHandler, true);
                    // Drawn inside a window, it goes with that window (a Cancel, heard as one):
                    // _popupHoldsScans.
                    popup.__fccEscCleanup = () => {
                        letScansGo();
                        window.removeEventListener('keydown', escKeyHandler, true);
                        if (confirmHandle) {
                            try { confirmHandle.cleanup(); } catch (_) { /* noop */ }
                            confirmHandle = null;
                        }
                    };

                    // Guard the Cancel button with the same confirmation
                    const cancelBtn = popup.querySelector('.swal2-cancel');
                    if (cancelBtn) {
                        cancelBtn.addEventListener('click', (e) => {
                            e.preventDefault();
                            e.stopImmediatePropagation();
                            showConfirmOverlay();
                        }, true);
                    }
                },
                willClose: () => {
                    // Detach the document-level Escape capture handler installed in didOpen.
                    const popup = Swal.getPopup();
                    if (popup && window.fccCloseHelpFor) window.fccCloseHelpFor(popup);
                    if (popup && typeof popup.__fccEscCleanup === 'function') {
                        try { popup.__fccEscCleanup(); } catch (_) { /* noop */ }
                    }
                },
                preConfirm: () => {
                    const popup = Swal.getPopup();
                    const sel = popup ? popup.querySelector('#swal-override-loc') : null;
                    return sel ? sel.value : "";
                }
            }).then((result) => {
                // The pick moves the spool through Force Location's own doors (Group 63.1:
                // window.fccForceMove, which the refill question shares).
                if (result.isConfirmed) window.fccForceMove(spoolId, result.value, locs, Object.assign({}, opts, { host: hostEl }));
                else settled('cancelled');
            });
        })
        .catch((e) => {
            // Another ✏️ was pressed since, or the window is gone: nothing waits for this list.
            if (ask !== _popupAsk || gone()) { settled('cancelled'); return; }
            // The place list didn't come: nothing opened, and nothing moved (it said nothing before).
            const words = `Couldn't read the list of places, so #${spoolId} wasn't moved. Try again in a moment.`;
            showToast(words, 'warning', 7000);
            console.error(e);
            settled('failed', words);
        });
};

// --- FORCE LOCATION'S MOVE (Group 63.1) ---
// One spool to a place a person picked, through Force Location's own doors:
// force_unassign for Unassigned (its boolean print confirm), else manage_contents
// add with origin manual_override, the engine's questions asked through
// window.askMoveConfirm and replayed, and a multi-slot Dryer Box or a Printer row
// that isn't its own head through the box or Printer picker
// (window.placeOneWithPicker). Lifted out of promptEditLocation unchanged, so the
// refill question (window.askRefillPlace) moves a spool exactly as Force Location
// does. `locs` is /api/locations' list (read here when not given: the pickers
// need it). `opts`: {fromCard, onDone(res, placement)} as promptEditLocation's
// (`placement`: the picker's choice, whose `location` is where it landed, or
// null), plus `expectedResidents` (the spools the asking screen showed on a head,
// [] for one shown empty: the engine refuses a move onto a head that holds a spool
// nobody was shown, Group 51.6) and `doneToast` (the words of a direct move's
// success toast).
// Group 63 review: `opts.host` hosts its questions from a card (the window it was
// asked over: the weigh-out list, the wizard); `opts.onSettled(outcome, words)` is
// heard once, however the move ends ('moved', 'failed' with the failure's words,
// 'cancelled', or 'error': FCC's own code threw while handling the answer, so
// whether it moved is unknown), so a caller that waits for it (the refill
// question's line) never opens over its questions; a
// place is found in the list whatever its case (a scanned label is read upper
// case, K22) and sent as the list names it; and a list that can't be read moves
// nothing (K22: a slotless move into a multi-slot box, its picker skipped).
window.fccForceMove = (spoolId, newLoc, locs, opts = {}) => {
    let settledOnce = false;
    // What the last failure said (review round 2: a caller that asks again, the
    // refill question, shows it, since its own overlay covers the toast).
    let failWords = '';
    const settle = (outcome) => {
        if (settledOnce) return;
        settledOnce = true;
        if (opts && typeof opts.onSettled === 'function') {
            try { opts.onSettled(outcome, outcome === 'failed' ? failWords : ''); } catch (e) { console.error(e); }
        }
    };
    if (!Array.isArray(locs) && newLoc !== '') {
        const unread = () => {
            failWords = `Couldn't read the list of places, so #${spoolId} wasn't moved to ${newLoc}. `
                + 'Try again in a moment.';
            showToast(failWords, 'warning', 7000);
            settle('failed');
        };
        (window.fetchT || fetch)('/api/locations')
            .then((r) => r.json())
            .then((l) => (Array.isArray(l) ? window.fccForceMove(spoolId, newLoc, l, opts) : unread()), unread);
        return;
    }
    if (Array.isArray(locs) && newLoc !== '') {
        const own = locs.find((l) => l && String(l.LocationID).toUpperCase() === String(newLoc).toUpperCase());
        if (own && String(own.LocationID) !== String(newLoc)) newLoc = String(own.LocationID);
    }
    const fromCard = !!(opts && opts.fromCard);
    const unassign = newLoc === "";

    // Group 39.5 — a yes-path. An active-print answer used to land in
    // the error branch as a 7 s toast with no way to proceed. `confirm`
    // is the heads for an add (39.1), or true for force_unassign,
    // whose route keeps the boolean.
    // `pickedSlot` (Group 40.0e): the slot the engine picked for this
    // slotless move before it asked (the answer's `target_slot`), sent
    // back as `picked_slot` so the Yes lands where the question said;
    // the server keeps it only while it is still free. The first
    // request sends no slot.
    // The questions' host: the spool window, or from a card (48.3) the window it was
    // asked over, when one is open (Group 63 review), else none.
    const askedOver = (opts && opts.host && opts.host.classList && opts.host.classList.contains('show')) ? opts.host : null;
    const spoolModalEl = fromCard ? askedOver : document.getElementById('spoolModal');
    // What the move did, once the server stopped asking. A rejected
    // write still answers status 'success' and names the spool in
    // res.failures (2026-09-12).
    // `placement` (Group 40.4 / 40.5): what the picker chose, for the toast.
    // Returns whether the move landed.
    const done = (res, prior, placement = null) => {
        const failedWhy = res.status === 'success' ? (res.failures || {})[String(spoolId)] : null;
        if (!failedWhy && (res.status === 'success' || res.success)) {
            const where = placement ? placement.location : newLoc;
            if (prior && prior.store) {
                // Group 40.3: "Just store it" put it in the slot and left the head alone.
                showToast(`📦 #${spoolId} stored in ${where}`
                    + `${prior.pickedSlot != null ? ` slot ${prior.pickedSlot}` : ''}`
                    + `${window.storeToastTail(prior)}`, 'success', 4000);
            } else if (placement) {
                // The picker's choice, in short arrows (as the box-label door says it).
                const rec = res.recorded_source ? String(res.recorded_source).split(':') : null;
                const tail = (rec && rec.length === 2) ? ` (recorded as from ${rec[0]} slot ${rec[1]})`
                    // Group 40 review (BD-3): its own trail won over the answer.
                    : res.record_source_ignored ? ` (its home stays ${res.record_source_kept || 'its box'})`
                    : (placement.record_source === '' ? ' (no box slot recorded)' : '');
                showToast(`✅ #${spoolId} → ${placement.label}`
                    + `${res.auto_deployed_to ? ` → ${res.auto_deployed_to}` : ''}${tail}`, 'success', 4000);
            } else {
                const it = _shown.spool;
                // A box that feeds a toolhead loads it: both are named, as above.
                showToast(`${(opts && opts.doneToast) || `✅ #${spoolId} → ${newLoc || 'Unassigned'}`}`
                    + `${res.auto_deployed_to ? ` → ${res.auto_deployed_to}` : ''}`, 'success', undefined,
                    it && it.id === String(spoolId) ? { [it.id]: it } : null);
            }
            const notDeployed = (res.auto_deploy_skipped || {})[String(spoolId)];
            if (notDeployed) showToast(`⚠️ #${spoolId} was placed, but NOT deployed to ${res.auto_deploy_target || 'its toolhead'}: ${notDeployed}`, 'warning', 7000);
            // Group 40, the same-slot swap: the slot's old spool came
            // off its head into the scan buffer.
            window.takeIntoBuffer(res);
            document.dispatchEvent(new CustomEvent('inventory:sync-pulse'));
            if (!fromCard) openSpoolDetails(spoolId, true);
            if (opts && typeof opts.onDone === 'function') {
                // `newLoc`, the place this move was for, as the place list names it
                // ('' for Unassigned): a direct move has no placement, and its caller
                // must still hear where the spool went (review round 2: the refill
                // question's Pick a place… told the wizard '' for a shelf).
                try { opts.onDone(res, placement, newLoc); } catch (e) { console.error(e); }
            }
            return true;
        }
        failWords = failedWhy ? `#${spoolId} was NOT moved: ${failedWhy}` : (res.msg || 'Override failed');
        showToast(failedWhy ? `❌ ${failWords}` : failWords, 'error', 7000);
        // A spool the move had already handed to the buffer (a
        // Swap's old spool) is in the user's hand all the same.
        window.takeIntoBuffer(res);
        return false;
    };
    // `onFail()`: the request got no answer (the picker's flow hears it as a failed
    // move, and stops waiting for one).
    const post = (payload, onAnswer, onFail = null) => {
        if (typeof setProcessing === 'function') setProcessing(true);
        window.fetchT('/api/manage_contents', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        })
        // Only a request that got no answer says so: an exception after a
        // move landed only reaches the console.
        .then(r => r.json())
        .then(x => x, (e) => {
            if (typeof setProcessing === 'function') setProcessing(false);
            failWords = window.fccNoAnswer(`#${spoolId} was moved`, 'Open the spool again to see where it is.', e);
            showToast(failWords, 'error', 7000);
            if (typeof onFail === 'function') { try { onFail(); } catch (e2) { console.error(e2); } }
            settle('failed');
            return null;
        })
        .then(res => {
            if (res === null) return;
            if (typeof setProcessing === 'function') setProcessing(false);
            onAnswer(res || {});
        })
        .catch(e => {
            // FCC's own code threw while handling the answer: whether the move
            // landed is unknown, so it is no failure to ask again about.
            if (typeof setProcessing === 'function') setProcessing(false);
            console.error(e);
            settle('error');
        });
    };
    // The Swal has closed by now, so a question sits over the details
    // modal, and Cancel leaves the details open.
    if (unassign) {
        // force_unassign keeps its boolean confirm (39.1).
        const sendUnassign = (confirm) => post({
            action: 'force_unassign', location: newLoc, spool_id: spoolId,
            origin: 'manual_override', confirm_active_print: confirm === true,
        }, (res) => {
            const asks = res.confirm_type === 'active_print'
                && (res.status === 'requires_confirm' || res.require_confirm);
            if (asks) {
                if (window.logClientEvent) window.logClientEvent(
                    `⚠️ Force Location of #${spoolId} needs an active-print confirm: ${window.escHtml(res.msg || 'a printer is printing')}`,
                    'WARNING');
                window.confirmActivePrint({
                    activePrint: res.active_print,
                    activePrints: res.active_prints,
                    msg: res.msg,
                    host: spoolModalEl,
                    onConfirm: () => sendUnassign(true),
                    onCancel: () => settle('cancelled'),
                });
                return;
            }
            settle(done(res, null) ? 'moved' : 'failed');
        });
        sendUnassign(false);
    } else {
        // The `add` as first sent; a server question's replay is
        // rebuilt from it (Group 40.3, window.buildMoveReplay): the
        // slot the engine picked for this slotless move (Group 40.0e:
        // `picked_slot`, kept only while still free), every head and
        // confirm key confirmed so far, and the feed it named.
        // `ctx` (Group 40.4 / 40.5): the picker's placement (for the
        // toast), `noStore` (a slot whose record a store refuses) and
        // `outcome({outcome})` for the picker's flow (a cancelled
        // question steps back to the picker).
        const runAdd = (original, first, prior0, ctx = {}) => {
            const sendAdd = (payload, prior) => post(payload, (res) => {
                if (res.status === 'requires_confirm' && window.askMoveConfirm) {
                    if (window.logClientEvent) window.logClientEvent(
                        `⚠️ Force Location of #${spoolId} needs a confirm: ${window.escHtml(res.msg || 'a printer is printing')}`,
                        'WARNING');
                    window.askMoveConfirm(res, {
                        door: 'manage_add', original, prior, host: spoolModalEl, box: original.location,
                        noStore: !!ctx.noStore,
                        send: (body, next) => sendAdd(body, next),
                        onCancel: (info) => {
                            if (ctx.outcome) ctx.outcome({
                                outcome: info && (info.superseded || info.unknown) ? 'failed' : 'cancelled' });
                            else settle('cancelled');
                        },
                    });
                    return;
                }
                if (ctx.outcome && (res.blocked_reason === 'residents_changed'
                                    || res.blocked_reason === 'occupant_changed')) {
                    // Group 51.6 / 51.7: the head or slot holds a spool the
                    // picker never showed. Nothing moved; the picker opens
                    // again, drawn from fresh data.
                    showToast(`⚠️ ${res.msg || 'That place changed since you picked it: pick again'}`,
                        'warning', 7000);
                    ctx.outcome({ outcome: 'cancelled', res });
                    return;
                }
                const moved = done(res, prior, ctx.placement || null);
                if (ctx.outcome) ctx.outcome({ outcome: moved ? 'moved' : 'failed', res });
                else settle(moved ? 'moved' : 'failed');
            }, () => { if (ctx.outcome) ctx.outcome({ outcome: 'failed' }); });
            sendAdd(first, prior0);
        };
        // Group 40.4 (Derek's D2.4: "Force Location into a box behaves
        // exactly like a box-label scan") and 40.5 (D3): a multi-slot
        // Dryer Box opens the box picker, a Printer row that isn't its
        // own toolhead (XL, RCOI) the Printer picker (a head, or a
        // Printer Pool slot), instead of a slot or row chosen unseen.
        // Cancel on a question steps back to the picker; Escape there
        // moves nothing. Everything else keeps the direct path.
        const row = Array.isArray(locs) ? locs.find(l => String(l.LocationID) === String(newLoc)) : null;
        const usePicker = !!(row && window.placeOneWithPicker && window.openSlotPicker
            && ((window.isMultiSlotBox && window.isMultiSlotBox(row))
                || (window.isPrinterRowNotHead && window.isPrinterRowNotHead(row, locs))));
        if (usePicker) {
            window.placeOneWithPicker({
                loc: newLoc, sid: spoolId, host: spoolModalEl,
                send: (pl, outcome) => {
                    const original = {
                        action: 'add', location: pl.location, spool_id: spoolId,
                        origin: 'manual_override', confirmed_toolheads: [], confirmed_fed_heads: [],
                    };
                    if (pl.slot != null) original.slot = pl.slot;
                    if (pl.auto_deploy === false) original.auto_deploy = false;
                    if (pl.swap) original.swap = true;
                    if (pl.record_source !== undefined) original.record_source = pl.record_source;
                    // Group 51.6 / 51.7: what the picker showed on the head,
                    // and in the slot chosen for Swap / Overwrite.
                    if (Array.isArray(pl.expected_residents)) original.expected_residents = pl.expected_residents.slice();
                    if (pl.expected_occupant != null) original.expected_occupant = pl.expected_occupant;
                    const first = Object.assign({}, original);
                    if (pl.picked_slot != null) first.picked_slot = pl.picked_slot;
                    const feed = pl.expected_feed != null ? String(pl.expected_feed).toUpperCase() : null;
                    if (feed != null) first.expected_feed = feed;
                    runAdd(original, first,
                        { pickedSlot: pl.picked_slot != null ? String(pl.picked_slot) : null, expectedFeed: feed },
                        { placement: pl, noStore: !!pl.noStore, outcome });
                },
            }).then((out) => {
                if (out && out.outcome === 'stopped') {
                    showToast(`Force Location cancelled — #${spoolId} wasn't moved`, 'info', 4000);
                    if (window.logClientEvent) window.logClientEvent(
                        `ℹ️ Force Location of #${spoolId} into ${window.escHtml(newLoc)}: the picker was closed, nothing moved`, 'INFO');
                }
                settle(out && out.outcome === 'moved' ? 'moved' : (out && out.outcome === 'stopped' ? 'cancelled' : 'failed'));
            }, (e) => { console.error(e); settle('error'); });
            return;
        }
        const original = {
            action: 'add', location: newLoc, spool_id: spoolId,
            origin: 'manual_override', confirmed_toolheads: [], confirmed_fed_heads: [],
        };
        // Group 63.1: the spools the asking screen showed on a head ([] for one shown
        // empty), so a spool loaded there meanwhile is refused, never unloaded unseen.
        if (opts && Array.isArray(opts.expectedResidents)) original.expected_residents = opts.expectedResidents.slice();
        runAdd(original, original, {});
    }
};

// --- ONE WEIGH QUESTION AT A TIME (Group 63 review) ---
// The post-archive empty-weight prompt (Group 63.8) and the refill question (63.1)
// wait in one line: each opens once the one before it has closed (and, for the
// refill question, once the move it started has settled), in the order their saves
// landed. The review found a second refill question replacing the first unanswered
// (K07 / K14; that spool was never asked about, its note already used up) and one
// opening over the empty-weight prompt while a weight was typed in it (K19).
// `run(shown)` does one question's work; `shown(value)` answers the caller as soon
// as the question is up (or has decided not to open), so a caller never waits for
// a person (a test's evaluate hung on one that did).
let _weighQuestionTail = Promise.resolve();
// When a person last answered a question in the line (review round 2): the next one
// opens under the pointer and the keyboard at once, so the second press of that
// double click, a second Escape, or a second Enter or Space, must not answer it
// unread. Review round 3: every question in the line says so when a person's
// answer closes it (_weighAnswered: the empty-weight prompt didn't, and a double
// Escape across it answered the refill question behind it), and each ignores any
// press or Escape this soon after (_weighTooSoon: a keyboard's click too, since the
// line put the keyboard on the next question's answer; a double Enter answered two
// refill questions, and saved the prompt's figure as the filament's empty weight).
let _weighAnsweredAt = 0;
const _weighAnswered = () => {
    _weighAnsweredAt = Date.now();
    // A pointer's press closed it: the second press of that double click reaches
    // nothing behind it (Group 62.3's rule), the next question included.
    if (typeof window.fccShieldNextPress === 'function') window.fccShieldNextPress();
};
// A question opened right after another was answered, and still that soon after.
const _weighTooSoon = (openedAt, armMs) =>
    openedAt - _weighAnsweredAt < armMs && Date.now() - _weighAnsweredAt < armMs;
const _inWeighLine = (run) => {
    let shown = () => {};
    const up = new Promise((r) => { shown = r; });
    const turn = _weighQuestionTail.then(() => run((v) => shown(v)));
    _weighQuestionTail = turn.then(() => undefined, () => undefined);
    turn.then(() => shown(null), () => shown(null));
    return up;
};
// The weigh-out list's waits before a question takes the focus (Group 63.8; the
// review's K11 / K12 / K13): a scan being answered (`opts.settle`, a promise;
// `opts.scanPending()`), a reading being typed (`opts.waitWhile()`, checked every
// 250 ms), until all are clear at once. With none of them, at once. And FCC's question about
// a spool changed mid-print (window.fccPrintChangeWaits, Group 72): a question opened behind it
// took the next scan unseen. The press that answered it never answers the one after it.
const _weighPause = async (opts) => {
    const settle = opts && typeof opts.settle === 'function' ? opts.settle : null;
    const waitWhile = opts && typeof opts.waitWhile === 'function' ? opts.waitWhile : null;
    const pending = opts && typeof opts.scanPending === 'function' ? opts.scanPending : null;
    const midPrint = () => typeof window.fccPrintChangeWaits === 'function' && window.fccPrintChangeWaits();
    let behind = false;
    for (;;) {
        if (settle) await settle();
        while (midPrint() || (waitWhile && waitWhile())) {
            behind = behind || midPrint();
            await new Promise((r) => setTimeout(r, 250));
        }
        if (!(pending && pending()) && !(waitWhile && waitWhile()) && !midPrint()) break;
    }
    if (behind) _weighAnsweredAt = Date.now();
};

// --- WHERE A REFILLED SPOOL GOES (Group 63.1) ---
// Derek, 2026-11-18: "I think if we ask on a spool correction that adds weight back,
// to either place it back where it was (Possibly a toolhead) or just assign to the
// room for now, or possibly scann/select a new location from a list. would probably
// be the best option instead of just auto assigning", then "only after a tool head".
// A weigh (or an edit) that brings an archived spool back above 0 g after it left a
// toolhead moves it nowhere (spoolman_api._refill_outcome): it is back in stock,
// Unassigned, and the save's answer carries `refill_ask` {place, room, held_by}.
// window.askRefillPlace(spoolId, ask, opts) asks where it goes:
//   - "Back on <head>": Force Location's move onto the head (window.fccForceMove),
//     sending `expected_residents: []`, so a spool loaded there meanwhile is refused,
//     never unloaded unseen (Group 51.6); greyed out, with the reason under the
//     buttons, when another spool is there now (`held_by`);
//   - "In <room> for now", when the head stands in a room;
//   - "Leave it Unassigned", Escape, and a bare CMD:CANCEL scan: nothing moves;
//   - "Pick a place…": Force Location's own list (window.promptEditLocation), drawn
//     inside the window it was asked over (the review's K03 / K15).
// Each of the first three has its QR under its button (Derek's picture walk,
// 2026-11-18: "needs QR codes"; window.attachConfirmQRs: Back on it the confirm QR,
// in the button's green; the room the store QR; Leave it the cancel QR), and a
// place's label scanned while it is open puts the spool there (fccForceMove: a
// multi-slot box or a Printer row opens its picker); any other scan is held off
// with a note on its own line, under the greyed-out reason (K20), as every open
// question does (window._fccOpenMoveQuestions).
// It opens on Leave it Unassigned, the answer that moves nothing; the arrows walk the
// answers, heard on the page while it is on top (Group 62.4's rule; K21: a click on
// its words left them dead). The answers that move take no click for 700 ms after it
// opens (window.armedClick: the second press of the double click that saved); Leave
// it Unassigned takes one at once, unless the question opened right after the one
// before it in the line was answered: then no answer takes a press, a keyboard's
// included, an Enter or an Escape for 700 ms after that answer (_weighTooSoon,
// review rounds 2 to 4). It waits its turn in the one line of weigh
// questions (_inWeighLine), then for `opts.settle` / `opts.scanPending` /
// `opts.waitWhile` (the weigh-out list: a scan being answered, a reading being
// typed; K13: it opened over a scan and took its spool's reading), and opens only
// while `opts.skipIf()` is false (a spool scanned since the save: then a note says
// where it came off). Closed, it gives the keyboard back to what had it, or to the
// weigh-out list's box (K04 / K06: the next reading went to the scan path as a
// spool id), once any move it started has settled. A move that lands takes the
// spool out of the scan buffer (K23, as Group 48.3's card door does). `opts`:
// {host} (it closes with that window), {onClosed(how)} ('back', 'room', 'pick',
// 'scan', 'leave' or 'host'), {onMoved(where, res)} (a move it made landed, and
// where: the head a slot loaded, the slot's box, the place; the wizard shows it in
// its Location field). Resolves with the overlay's handle once it is up (null when
// it didn't open).
window.askRefillPlace = (spoolId, ask, opts = {}) => {
    if (!ask || typeof ask !== 'object' || !String(ask.place || '').trim()) return Promise.resolve(null);
    return _inWeighLine((shown) => _askRefillPlace(spoolId, ask, opts || {}, shown));
};

const _askRefillPlace = async (spoolId, ask, opts, shown) => {
    const sid = String(spoolId);
    const place = String(ask.place).trim();
    const room = String(ask.room || '').trim();
    const held = Array.isArray(ask.held_by) ? ask.held_by.filter((h) => String(h) !== sid) : null;
    const backBlocked = !!(held && held.length);
    const cameOff = `#${sid} is back in stock, Unassigned: it came off ${place}. Scan it to where you put it.`;
    if (typeof window.mountOverlay !== 'function') {
        showToast(cameOff, 'info', 7000);
        return;
    }
    await _weighPause(opts);
    if (typeof opts.skipIf === 'function' && opts.skipIf()) {
        showToast(cameOff, 'info', 7000);
        return;
    }
    const esc = typeof window.escHtml === 'function' ? window.escHtml
        : (s) => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    const keepWhole = (h) => (typeof window.fccKeepWhole === 'function' ? window.fccKeepWhole(h) : h);
    const note = backBlocked
        ? `${place} holds ${held.map((h) => `#${h}`).join(', ')} now, so it can't go back on it.`
        : (held === null ? `FCC couldn't check ${place} just now: it checks again if you pick it.` : '');
    const help = typeof window.fccCornerHelpHtml === 'function' ? window.fccCornerHelpHtml('fcc-refill-place') : '';
    const content = `
        <div class="fcc-refill-panel" role="dialog" aria-labelledby="fcc-refill-title"
             style="position:relative; background:#1e1e1e; color:#fff; border:2px solid #00d4ff; border-radius:8px;
                    padding:20px 24px; max-width:34rem; text-align:left;">
            ${help}
            <div id="fcc-refill-title" style="font-size:1.2em; font-weight:bold; margin-bottom:10px; padding-right:2rem;">
                📤 #${esc(sid)} is back in stock: where does it go?</div>
            ${opts.notice ? `<div id="fcc-refill-notice" role="alert" style="color:#ff9b9b; margin-bottom:10px; font-size:var(--fcc-fs-small);">⚠️ ${keepWhole(esc(opts.notice))}</div>` : ''}
            <p style="color:#ddd; margin-bottom:12px;">It came off <strong>${keepWhole(esc(place))}</strong>
                when it was archived, and is Unassigned now.</p>
            <div class="fcc-refill-buttons" style="display:flex; flex-wrap:wrap; gap:8px;">
                <button type="button" id="fcc-refill-back" class="btn btn-success btn-sm fcc-refill-answer"${backBlocked ? ' disabled aria-disabled="true"' : ''}>Back on ${keepWhole(esc(place))}</button>
                ${room ? `<button type="button" id="fcc-refill-room" class="btn btn-info btn-sm fcc-refill-answer">In ${keepWhole(esc(room))} for now</button>` : ''}
                <button type="button" id="fcc-refill-leave" class="btn btn-secondary btn-sm fcc-refill-answer">Leave it Unassigned</button>
            </div>
            <div id="fcc-refill-note" role="status" style="color:#ffc107; margin-top:10px; font-size:var(--fcc-fs-small);${note ? '' : ' display:none;'}">${esc(note)}</div>
            <div class="fcc-refill-other" style="display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin-top:10px;">
                <button type="button" id="fcc-refill-pick" class="btn btn-outline-light btn-sm fcc-refill-answer">Pick a place…</button>
                <span style="color:#ccc; font-size:var(--fcc-fs-small);">or scan the label of the place where it goes.</span>
            </div>
            <div id="fcc-refill-scan-note" role="status" style="color:#ffc107; margin-top:8px; font-size:var(--fcc-fs-small); display:none;"></div>
        </div>`;

    let handle = null;
    let question = null;
    let qr = null;
    let closed = false;
    let doneNow = () => {};
    const done = new Promise((r) => { doneNow = r; });
    // What had the keyboard before it opened (mountOverlay focuses Leave a tick later).
    const returnTo = document.activeElement;
    const nothingOver = () => !document.querySelector('[data-overlay-mount="1"]')
        && !(window.Swal && typeof window.Swal.isVisible === 'function' && window.Swal.isVisible());
    const giveBack = () => {
        if (!nothingOver()) return;
        const ae = document.activeElement;
        if (ae && ae !== document.body && ae.isConnected) return;   // something has it already
        if (returnTo && returnTo !== document.body && returnTo.isConnected && !returnTo.disabled
                && typeof returnTo.focus === 'function' && returnTo.getClientRects().length > 0) {
            returnTo.focus();
        } else if (typeof window.weighOutRefocus === 'function') {
            window.weighOutRefocus();
        }
    };
    const unregister = () => {
        if (!question) return;
        const open = (window._fccOpenMoveQuestions || []).filter((q) => q !== question);
        window._fccOpenMoveQuestions = open;
        window._fccOpenMoveQuestion = open.length ? open[open.length - 1] : null;
        question = null;
    };
    const onArrow = (e) => {
        if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key)) return;
        if (closed || !handle) return;
        const ov = handle.element;
        if (typeof window.isTopOverlay === 'function' && !window.isTopOverlay(ov)) return;
        if (typeof window.fccShortcutsUp === 'function' && window.fccShortcutsUp()) return;
        const answers = Array.from(ov.querySelectorAll('.fcc-refill-answer')).filter((b) => !b.disabled);
        if (!answers.length) return;
        e.preventDefault();
        e.stopPropagation();
        const at = answers.indexOf(document.activeElement);
        const step = (e.key === 'ArrowLeft' || e.key === 'ArrowUp') ? -1 : 1;
        const next = at < 0 ? answers[0] : answers[(at + step + answers.length) % answers.length];
        answers.forEach((b) => b.classList.remove('kb-active'));
        next.classList.add('kb-active');
        next.focus();
    };
    // `moving`: an answer that starts a move; the line goes on once that settles.
    const openedAt = Date.now();
    // Opened right after another was answered: a press or an Escape this soon is the
    // second half of the one that answered it (review rounds 2 and 3).
    const tooSoon = () => _weighTooSoon(openedAt, armMs);
    const close = (how, moving = false) => {
        if (closed) return;
        closed = true;
        if (how !== 'host') _weighAnswered();
        unregister();
        document.removeEventListener('keydown', onArrow, true);
        if (qr) { try { qr.cleanup(); } catch (_) { /* noop */ } qr = null; }
        if (handle) { try { handle.cleanup(); } catch (_) { /* noop */ } }
        handle = null;
        if (how === 'host') {
            // Its window closed under it, unanswered: say where it came off (K07's backstop).
            showToast(cameOff, 'info', 7000);
        }
        if (typeof opts.onClosed === 'function') {
            try { opts.onClosed(how); } catch (e) { console.error(e); }
        }
        if (!moving) {
            if (how !== 'host') giveBack();
            doneNow();
        }
    };
    // A move that failed asks again, its refusal's words on the question (review
    // round 2: the next weigh question mounted over the failure's toast, and the
    // spool, Unassigned with its note used up, was never asked about again). An
    // 'error' (FCC's own code threw while handling the answer, the move maybe
    // landed) asks nothing again. It asks with the first ask's own waits and skip
    // (review round 3: a spool scanned in the weigh-out list during the move lost
    // its box's keyboard to the question asked again, and its reading went out as
    // a scan): a scan being answered, a reading being typed, a spool scanned since.
    // However the turn ends, it stamps the line's answer time (review round 4, the
    // critic): a turn that ended in a dialog the move opened (its print question, the
    // slot picker, Force Location's "Cancel Override?") left the stamp at the press
    // on Back, seconds before, so a double Enter or Escape there answered the next
    // question unread.
    const settled = (outcome, words) => {
        _weighAnswered();
        if (outcome === 'failed') {
            const again = Object.assign({}, opts,
                { notice: words || `#${sid} wasn't moved: ask again, or Leave it Unassigned.` });
            _askRefillPlace(spoolId, ask, again, () => {}).then(doneNow, doneNow);
            return;
        }
        giveBack();
        doneNow();
    };
    // A move it made landed: out of the scan buffer (K23), and the caller hears where.
    const landed = (target, res, placement) => {
        if (typeof state !== 'undefined' && Array.isArray(state.heldSpools)
                && state.heldSpools.some((s) => String(s.id) === sid)) {
            state.heldSpools = state.heldSpools.filter((s) => String(s.id) !== sid);
            if (window._recentlyAssignedOut) window._recentlyAssignedOut.set(sid, Date.now());
            if (typeof renderBuffer === 'function') renderBuffer();
        }
        const where = (res && res.auto_deployed_to) || (placement && placement.location) || target;
        if (typeof opts.onMoved === 'function') {
            try { opts.onMoved(where, res); } catch (e) { console.error(e); }
        }
    };
    const hostEl = (opts.host && opts.host.classList && opts.host.classList.contains('show')) ? opts.host : null;
    const move = (target, how, extra) => {
        close(how, true);
        window.fccForceMove(sid, target, null, Object.assign({
            fromCard: true, host: hostEl, doneToast: `✅ #${sid} → ${target}`,
            onDone: (res, placement) => landed(target, res, placement),
            onSettled: settled,
        }, extra || {}));
    };
    const leave = (how = 'leave') => {
        close(how);
        if (how === 'leave') showToast(`#${sid} stays Unassigned: scan it to where you put it.`, 'info', 4000);
    };

    handle = window.mountOverlay({
        id: 'fcc-refill-place',
        content,
        tier: 'standard',
        host: hostEl,
        initialFocus: '#fcc-refill-leave',
        onEscape: () => { if (!tooSoon()) leave('leave'); },
    });
    const ov = handle.element;
    // mountOverlay cleans the overlay up when its host closes; the question goes too.
    if (hostEl && typeof hostEl.addEventListener === 'function') {
        hostEl.addEventListener('hidden.bs.modal', () => close('host'), { once: true });
    }
    const armMs = typeof window.questionArmMs === 'function' ? window.questionArmMs() : 700;
    // The line's rule holds for the answers that move too (review round 4: a keyboard's
    // click on Back, the room or Pick a place…, after an arrow, answered the next
    // question unread inside its 700 ms). Wrapped once here, so a pointer's arming
    // still counts from this question's open.
    const armed = (fn) => {
        const a = typeof window.armedClick === 'function' ? window.armedClick(fn, armMs) : fn;
        return (e) => (tooSoon() ? undefined : a(e));
    };
    const backBtn = ov.querySelector('#fcc-refill-back');
    const roomBtn = ov.querySelector('#fcc-refill-room');
    const pickBtn = ov.querySelector('#fcc-refill-pick');
    const leaveBtn = ov.querySelector('#fcc-refill-leave');
    const goBack = () => move(place, 'back', { expectedResidents: [] });
    const goRoom = () => move(room, 'room');
    if (backBtn && !backBlocked) backBtn.onclick = armed(goBack);
    if (roomBtn) roomBtn.onclick = armed(goRoom);
    if (pickBtn) pickBtn.onclick = armed(() => {
        close('pick', true);
        window.promptEditLocation(sid, '', {
            fromCard: true, host: hostEl,
            onDone: (res, placement, picked) => landed(placement ? placement.location : (picked || ''), res, placement),
            onSettled: settled,
        });
    });
    // A double click's second press, or a double Enter or Space's (review round 3:
    // the keyboard's click was let through, and answered the next question unread).
    if (leaveBtn) leaveBtn.onclick = () => {
        if (tooSoon()) return;
        leave('leave');
    };
    document.addEventListener('keydown', onArrow, true);

    // A refused scan says why on its own line, under the greyed-out reason (K20).
    const flash = (msg) => {
        const n = ov.querySelector('#fcc-refill-scan-note');
        if (!n) return;
        n.textContent = msg;
        n.style.display = msg ? '' : 'none';
    };
    // The QRs, each under its own button (attachConfirmQRs' alignTo): Back on it,
    // [the room], Leave it. A greyed-out Back's QR is dimmed, and a scan of it says why.
    if (typeof window.attachConfirmQRs === 'function') {
        const panel = ov.querySelector('.fcc-refill-panel');
        qr = window.attachConfirmQRs({
            host: panel,
            alignTo: ov.querySelector('.fcc-refill-buttons'),
            onConfirm: backBlocked ? () => flash(`${note} Pick another answer.`) : goBack,
            onStore: room ? goRoom : null,
            onCancel: () => leave('leave'),
            confirmLabel: 'Scan: back on it',
            storeLabel: 'Scan: in the room',
            cancelLabel: 'Scan: leave it',
            confirmTone: 'success',
            storeTone: 'info',
            cancelTone: 'secondary',
        });
        if (backBlocked && qr && qr.sessionId) {
            // The code dimmed, its words kept readable (the standing contrast order).
            const cell = ov.querySelector(`#${qr.sessionId}-row [data-qr="confirm"]`);
            if (cell) {
                const card = cell.querySelector('.fcc-qr-card');
                if (card) card.style.opacity = '0.35';
                const cap = cell.querySelector('.fcc-qr-caption');
                if (cap) { cap.textContent = '📷 Not now'; cap.style.color = '#adb5bd'; }
            }
        }
        // A greyed-out answer's QR still answers once: keep it answering (its scan only says why).
        if (backBlocked && qr && qr.sessionId && window._fccActiveConfirms && window._fccActiveConfirms[qr.sessionId]) {
            const entry = window._fccActiveConfirms[qr.sessionId];
            entry.onConfirm = () => flash(`${note} Pick another answer.`);
        }
    }
    question = {
        title: `Where does #${sid} go?`,
        element: ov,
        hint: `Answer the question on screen first: where #${sid} goes, or Leave it Unassigned`,
        cancel: () => leave('leave'),
        flash,
        route: (text) => {
            const last = window.lastScanLabel ? window.lastScanLabel(text) : String(text).trim().toUpperCase();
            const m = /^LOC:(.+)$/.exec(last);
            if (!m) return false;
            // A slot's label names its box: the box's picker asks for the slot.
            const target = m[1].replace(/:SLOT:\d+$/, '').trim();
            if (!target) return false;
            move(target, 'scan', target.toUpperCase() === place.toUpperCase() ? { expectedResidents: [] } : null);
            return true;
        },
    };
    window._fccOpenMoveQuestions = (window._fccOpenMoveQuestions || []).concat([question]);
    window._fccOpenMoveQuestion = question;
    shown(handle);
    await done;
};

window.refreshFilamentSpools = () => {
    const fidEl = document.getElementById('fil-detail-id');
    if (fidEl && fidEl.innerText) {
        // Clear caches so it forces a re-render
        if (typeof state !== 'undefined') {
            state.lastFilamentInfoHash = null;
            state.lastFilamentSpoolsHash = null;
        }
        openFilamentDetails(fidEl.innerText, false);
    }
};


// --- Archive-Empty-Weight Prompt -------------------------------------------
// Fires after a spool auto-archives (remaining weight hit 0) when the parent
// filament has no empty_spool_weight recorded. Walks the user through weighing
// the now-empty spool so all future spools of this filament inherit the value.
//
// Option-B from the backlog: a dedicated modal, bigger affordance than a
// toast, with explicit "Save" / "Later" / "Cancel" paths.
// Post-archive "record the empty weight" prompt. Combines what used to be two
// back-to-back asks: the Gross-weigh missing-tare prompt (which collected the
// value but threw it away) and this filament-persist prompt (which re-asked).
// Now `prefillWeight` carries the tare the user already entered during the
// weigh so this is a one-click CONFIRM, not a re-entry (Derek's "one pre-filled
// confirm" choice, 2026-07-06). Also offers to PROPAGATE the value up to the
// vendor/brand default. Routed through window.mountOverlay (not Swal) per the
// CLAUDE.md "weight UI through <WeightEntry>/mountOverlay, no nested Swal" rule.
//   empty-weight storage cascade (all NATIVE Spoolman number fields):
//     spool.spool_weight > filament.spool_weight > vendor.empty_spool_weight
//   this prompt writes the FILAMENT default (always) + the VENDOR default (opt-in).
// `opts.skipIf()`: true when the prompt should not open after all (the
// weigh-out list: a spool has been scanned since the save, Group 57 review,
// round 8). Asked right before it is drawn, after `opts.settle()` (a promise:
// the weigh-out list's scan being answered, round 9: it opened over the scan,
// and the scanned spool's reading went in its box). `opts.scanPending()`: true
// while that list is answering a scan, and Save waits until it has.
// Group 63.8: one prompt at a time, in the order its archives came (each waits for
// the one before to close), and none while a reading is being typed: the weigh-out
// list's `opts.waitWhile` is true while its focused box holds a reading (or the
// missing-tare question is up over it), and the prompt opens once that is false,
// checked every 250 ms (the box emptied by its own save, the list closed), at once
// when nothing is being typed. It took the focus about half a second after a save,
// and a reading typed meanwhile went into its box, Enter saving it as the
// filament's empty weight, which every later spool of it inherits. Still one
// pre-filled confirm per archived spool (Derek, 2026-07-06): only its moment moves.
// Its filament is read once it is its turn, so one a prompt before it recorded is
// not asked about again.
// It answers as it always did, once its prompt is up (or has decided not to open):
// the queue waits for the close on its own (`run`), and a caller that awaits the
// answer is never held until a person closes the prompt.
// Group 63 review: it waits in the one line of weigh questions with the refill
// question (_inWeighLine: K14 / K19, one opened over the other while a weight was
// typed in it), and the waits run again after its filament read, with the last
// check (skipIf) right before it is drawn and nothing that waits in between (K11 /
// K12: a reading typed, or a scan read, during the read was taken by the prompt).
// A prompt skipped before its read never reads its filament.
window.showArchiveEmptyWeightPrompt = (spoolId, filamentId, prefillWeight = null, opts = {}) =>
    _inWeighLine((shown) => _askArchiveEmptyWeight(spoolId, filamentId, prefillWeight, opts || {}, () => shown()))
        .then(() => undefined);

const _askArchiveEmptyWeight = async (spoolId, filamentId, prefillWeight = null, opts = {}, shown = () => {}) => {
    if (!filamentId) return;
    const skipped = () => {
        if (!(opts && typeof opts.skipIf === 'function' && opts.skipIf())) return false;
        showToast(`Didn't ask for #${spoolId}'s empty spool weight: the next spool was already scanned`, 'info', 5000);
        return true;
    };
    let fil;
    for (;;) {
        await _weighPause(opts);
        if (skipped()) return;
        try {
            const r = await fetch(`/api/filament_details?id=${filamentId}`);
            fil = await r.json();
        } catch (e) {
            console.warn("Could not fetch filament for empty-weight prompt", e);
            return;
        }
        if (!fil || !fil.id) return;
        const scanning = !!(opts && typeof opts.scanPending === 'function' && opts.scanPending());
        const typing = !!(opts && typeof opts.waitWhile === 'function' && opts.waitWhile());
        if (!scanning && !typing) break;     // else wait again, and read it again after
    }

    const vendorName = (fil.vendor && fil.vendor.name) ? fil.vendor.name : 'Unknown';
    const vendorId = fil.vendor && fil.vendor.id;
    const material = fil.material || 'Unknown';
    const colorName = fil.name || 'Unknown';
    // Offer the brand/vendor propagate only when we have a vendor id AND the
    // vendor default is still unset (Number > 0 = set). This prompt only fires
    // when filament+vendor are both blank, so a propagate write is always a
    // fill-blank, never a silent overwrite.
    const vendorWt = Number(fil.vendor && fil.vendor.empty_spool_weight);
    const canPropagate = !!vendorId && !(vendorWt > 0);

    const esc = (s) => String(s == null ? '' : s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;')
        .replace(/>/g, '&gt;').replace(/"/g, '&quot;');

    // Pre-fill from the tare the user already typed during the Gross weigh, so
    // this is a confirm rather than a re-ask. Blank when no tare was collected
    // (e.g. a Net-mode weigh that emptied the spool).
    const pre = Number(prefillWeight);
    const prefillAttr = (Number.isFinite(pre) && pre > 0) ? ` value="${pre}"` : '';

    // `opts.notice`: something the person must read about this spool, said on the
    // prompt itself, since the toast layer is under every overlay (Group 54 review
    // R5-1: the weigh page's "Spool #57 is archived but still at XL-1: …" was hidden
    // behind this prompt for its whole 7 s). The label's own look, in yellow.
    // A place id in it stays whole, as in every other dialog (fccKeepWhole; review R6-7:
    // "still at LR-" / "MDB-1" on a phone at Extra Large); one longer than the line
    // itself breaks at its hyphens again, measured once it is drawn (below).
    const notice = (opts && opts.notice) ? String(opts.notice) : '';
    const keepWhole = (h) => (typeof window.fccKeepWhole === 'function' ? window.fccKeepWhole(h) : h);
    const noticeRow = notice
        ? `<div id="fcc-archive-empty-notice" role="alert" class="text-warning small" style="margin-bottom:10px;">⚠️ ${keepWhole(esc(notice))}</div>`
        : '';

    const propagateRow = canPropagate ? `
            <label style="display:flex; align-items:flex-start; gap:8px; margin-top:12px; cursor:pointer;">
                <input type="checkbox" id="fcc-archive-propagate" class="form-check-input" style="margin-top:3px; flex:0 0 auto;">
                <span class="small" style="color:#ddd;">Also set as <strong>${esc(vendorName)}</strong>'s default empty spool weight
                    <span style="color:#9aa;">— every ${esc(vendorName)} spool without its own weight inherits it.</span></span>
            </label>` : '';

    // data-fcc-weight-keys: a weight key typed on its vendor box or its buttons
    // goes into its weight box (inv_core.js's weight capture; Group 57 review,
    // round 7: after a tick of the vendor box a typed weight went to the scan
    // path as a spool id).
    const content = `
        <div data-fcc-weight-keys style="background:#1e1e1e; color:#fff; border:2px solid #ffc107; border-radius:8px; padding:20px 24px; max-width:28.75rem; text-align:left;">
            <div style="font-size:1.2em; font-weight:bold; margin-bottom:10px;">📦 Spool archived — record the empty weight?</div>
            ${noticeRow}
            <p style="color:#ddd; margin-bottom:8px; font-size:0.95em;">
                Spool <strong>#${esc(spoolId)}</strong> just hit 0g and was auto-archived. Its filament
                <strong>#${esc(fil.id)}</strong> (<em>${esc(vendorName)} ${esc(material)}, ${esc(colorName)}</em>)
                has no recorded <strong>empty spool weight</strong>.
            </p>
            <p style="color:#bbb; font-size:var(--fcc-fs-small); margin-bottom:12px;">
                Put the now-empty spool on your scale and enter the measured weight. It's saved to the
                filament so every future spool of it inherits the value.
            </p>
            <p id="fcc-archive-empty-addons" style="color:#bbb; font-size:var(--fcc-fs-small); margin:-6px 0 12px 0;">
                Take off any clip, cap or edge guards before you weigh it: left on, FCC counts them as part
                of the empty spool, and every spool of this filament weighed without them reads light.
            </p>
            <label class="form-label text-warning small mb-1">Empty spool weight (g)</label>
            <input type="text" inputmode="decimal" id="fcc-archive-empty-wt"
                class="form-control bg-dark text-white border-warning fcc-weight-box" autocomplete="off"
                placeholder="e.g. 167"${prefillAttr}>
            <div id="fcc-archive-empty-err" class="text-danger small" style="margin-top:4px;"></div>
            ${propagateRow}
            <div style="display:flex; gap:10px; justify-content:flex-end; margin-top:16px;">
                <button id="fcc-archive-later" class="btn btn-secondary btn-sm">Later</button>
                <button id="fcc-archive-save" class="btn btn-warning btn-sm" style="min-width:120px;">Save weight</button>
            </div>
        </div>
    `;

    // The last check, right before it is drawn (nothing waits in between).
    if (skipped()) return;
    // A prompt before this one (the same filament) recorded it meanwhile.
    if (Number(fil.spool_weight) > 0) return;

    // Resolved when it closes, however (the queue's next prompt waits for it); a
    // dialog that left the page without its own close counts as closed too.
    let closedNow = () => {};
    const whenClosed = new Promise((r) => { closedNow = r; });

    let handle = null;
    let saving = false;
    // Closed (Later, Escape or a save), the focus goes back where it was: the
    // weigh-out list's next box, whose reading went to the scan path as a spool
    // id while the focus sat on the page (Group 57 review, round 7). A box the
    // list drew again meanwhile is found by its spool (weighOutRefocus).
    const returnTo = document.activeElement;
    const cleanup = () => {
        if (!handle) return;
        try { handle.cleanup(); } catch (_) { /* noop */ }
        handle = null;
        closedNow();
        if (returnTo && returnTo !== document.body && returnTo.isConnected && !returnTo.disabled
            && typeof returnTo.focus === 'function') returnTo.focus();
        else if (window.weighOutRefocus) window.weighOutRefocus();
    };

    // Its box is a weight box (fcc-weight-box): a label scanned into it goes to
    // the scan path, never into the filament's empty weight (Group 57 review,
    // round 6). It opens after a save, while the next spool's label may be on
    // its way (inv_core.js's weight capture puts a label split by its focus
    // back together).
    // In the line of weigh questions (review round 3): a person's answer (Later,
    // Escape, a save) says so, and a press, an Escape or an Enter that comes right
    // after the question before it was answered is that answer's second half,
    // never this prompt's (a double Enter saved its figure, unread, as the
    // filament's empty weight; a double Escape went on to answer the refill
    // question behind it). A spool scanned over it isn't a person's answer.
    const openedAt = Date.now();
    const armMs = typeof window.questionArmMs === 'function' ? window.questionArmMs() : 700;
    const tooSoon = () => _weighTooSoon(openedAt, armMs);
    const answered = () => { if (!handle) return; _weighAnswered(); cleanup(); };
    handle = window.mountOverlay({
        id: 'fcc-archive-empty-overlay',
        content,
        tier: 'standard',
        initialFocus: '#fcc-archive-empty-wt',
        // Escape == "Later" (no-op); mountOverlay owns Escape
        onEscape: () => { if (!tooSoon()) answered(); },
    });
    const ov = handle.element;
    // An id kept whole that is longer than the line itself widens the whole prompt
    // past the window's sides (a 360 px phone at Extra Large), so then it breaks at its
    // hyphens again, measured as fccFitQuestion measures a question.
    const noticeEl = ov.querySelector('#fcc-archive-empty-notice');
    const dialogEl = ov.querySelector('[data-fcc-weight-keys]');
    if (noticeEl && dialogEl && noticeEl.querySelector('.fcc-keep-whole')) {
        const vw = (document.documentElement && document.documentElement.clientWidth) || window.innerWidth || 0;
        if ((vw > 0 && dialogEl.getBoundingClientRect().width > vw + 0.5)
            || noticeEl.scrollWidth > noticeEl.clientWidth + 1) {
            noticeEl.classList.add('fcc-keep-whole-off');
        }
    }
    // A spool scanned over it in the weigh-out list answers it Later: that
    // spool is the one being weighed now, and its reading would go in this box
    // as the filament's empty weight (inv_weigh_out.js, round 8). A save
    // already on its way still lands.
    ov.fccDismissForScan = cleanup;
    const wtEl = ov.querySelector('#fcc-archive-empty-wt');
    const errEl = ov.querySelector('#fcc-archive-empty-err');
    const propEl = ov.querySelector('#fcc-archive-propagate');
    const saveBtn = ov.querySelector('#fcc-archive-save');
    const laterBtn = ov.querySelector('#fcc-archive-later');

    // Pre-filled → select it so the user can confirm with Enter or overtype.
    if (wtEl && wtEl.value) { try { wtEl.select(); } catch (_) { /* noop */ } }

    const doSave = async () => {
        if (opts && typeof opts.scanPending === 'function' && opts.scanPending()) {
            showToast('A scan is still being read: press Enter again in a moment', 'info', 4000);
            return;
        }
        const raw = wtEl ? String(wtEl.value).trim() : '';
        // Group 63.9(b): a text box read strictly as grams (window.parseGramsReading):
        // a number box kept only the digits of "0.167kg" and saved them.
        const n = typeof window.parseGramsReading === 'function' ? window.parseGramsReading(raw) : Number(raw);
        if (raw !== '' && Number.isNaN(n)) {
            if (errEl) errEl.textContent = `"${raw}" is not a weight in grams: type grams only, like 167 or 167.5`;
            if (wtEl) wtEl.focus();
            return;
        }
        if (raw === '' || !Number.isFinite(n) || n <= 0) {
            if (errEl) errEl.textContent = 'Enter a positive weight, or tap Later.';
            if (wtEl) wtEl.focus();
            return;
        }
        if (errEl) errEl.textContent = '';
        // Re-entrancy guard: doSave awaits the filament (+ vendor) writes, and
        // Enter-to-confirm is the primary path here — a rapid double-Enter while
        // the first write is in flight would otherwise fire duplicate POST/PATCH
        // (same value, so no corruption, but duplicate writes + Activity Log
        // lines). The disabled button gates clicks but NOT the input's Enter
        // handler, so latch on a flag. Placed AFTER validation so a corrected
        // retry after an invalid entry isn't blocked.
        if (saving) return;
        saving = true;
        if (saveBtn) { saveBtn.disabled = true; saveBtn.innerText = '⏳'; }
        const propagate = !!(propEl && propEl.checked);

        // 1) Persist to the FILAMENT (native spool_weight) — future spools inherit.
        let filOk = false;
        try {
            const r = await fetch('/api/update_filament', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ id: fil.id, data: { spool_weight: n } }),
            });
            const d = await r.json();
            filOk = !!(d && d.success);
            // The review of Group 67 (B4): one whose answer was lost says FCC couldn't tell.
            if (!filOk) showToast(d && d.may_have_saved && d.msg ? d.msg
                : `Save failed: ${d && d.msg ? d.msg : 'unknown'}`, 'error', 7000);
        } catch (e) {
            showToast(window.fccNoAnswer('that weight was saved', 'Press Save weight again: it sends it again.', e), 'error', 7000);
        }
        if (!filOk) { saving = false; if (saveBtn) { saveBtn.disabled = false; saveBtn.innerText = 'Save weight'; } return; }

        // 2) Optionally propagate the SAME value up to the VENDOR/brand default
        //    (native empty_spool_weight; a partial PATCH with no `extra` key
        //    leaves the vendor's sibling extras untouched — verified against
        //    spoolman_api.update_vendor's merge branch).
        if (propagate && vendorId) {
            try {
                const vr = await fetch(`/api/vendors/${vendorId}`, {
                    method: 'PATCH', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ data: { empty_spool_weight: n } }),
                });
                const vd = await vr.json();
                if (vr.ok && vd && vd.success) {
                    showToast(`Saved ${n}g on Filament #${fil.id} and as ${vendorName}'s default.`, 'success');
                    // Group 66.1: every open window hears of the vendor's new weight.
                    document.dispatchEvent(new CustomEvent('vendor:updated', { detail: {
                        id: String(vendorId),
                        vendor: vd.vendor || Object.assign({}, fil.vendor || {}, { empty_spool_weight: n }) } }));
                } else if (vd && vd.may_have_saved) {
                    showToast(`Saved on the filament. FCC can't tell whether it is ${vendorName}'s default now too: open the manufacturer (✏️) to see.`, 'warning', 7000);
                } else {
                    showToast(`Saved on the filament, but not as ${vendorName}'s default: ${(vd && (vd.error || vd.msg)) || 'Spoolman refused it.'}`, 'warning', 7000);
                }
            } catch (e) {
                showToast(`Saved on the filament. ${window.fccNoAnswer(`it is ${vendorName}'s default now too`, 'Open the manufacturer (✏️) to see.', e)}`, 'warning', 7000);
            }
        } else {
            showToast(`Saved ${n}g as Filament #${fil.id} empty weight.`, 'success');
        }
        answered();
    };

    if (saveBtn) saveBtn.onclick = () => { if (!tooSoon()) doSave(); };
    if (laterBtn) laterBtn.onclick = () => { if (!tooSoon()) answered(); };
    if (wtEl) wtEl.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); if (!tooSoon()) doSave(); return; }
        // A double Space's second press (review round 4) would replace the figure
        // filled in, selected, with a space. No label starts with a Space, and a weight
        // typed with its unit takes one only after its digits.
        if (e.key === ' ' && tooSoon()) e.preventDefault();
    });
    shown();
    const gone = setInterval(() => {
        if (!handle || (ov && ov.isConnected === false)) { clearInterval(gone); closedNow(); }
    }, 1000);
    await whenClosed;
    clearInterval(gone);
};

// --- Edit Filament / Add Filament (Bootstrap modal) ---
// openEditFilamentForm(fil) opens the modal in edit mode. openAddFilamentForm()
// opens the same modal in create mode (no pre-filled fil, Save POSTs
// /api/create_filament instead of /api/update_filament).
//
// 2026-04-23 iteration on the Bootstrap-modal rewrite: added max-temp
// fields (nozzle/bed high, stored in extras), up/down sort buttons for
// color rows, chip-picker for filament_attributes matching the wizard,
// "+ NEW" badge on material, and Add-mode entry point.
const _editfilOpenModal = (fil) => {
    const isCreate = !fil || !fil.id;
    fil = fil || {};
    // Group 6.1: stash the editing-target so the Import-from-External
    // panel (module-scoped functions appended at end of file) can read
    // the current filament state without requesting it via a prop chain.
    window._editfilState = { fil: fil, isCreate: isCreate };

    const esc = (s) => String(s == null ? '' : s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    // unquoteExtra is now module-scoped at the top of this file; the local
    // closure copy was lifted so openSpoolDetails / openFilamentDetails /
    // promptEditSlicerProfile can share the same helper.
    const parseHexList = (val) => {
        if (!val) return [];
        return String(val)
            .split(',')
            .map(h => h.replace(/^#/, '').trim().toLowerCase())
            .filter(h => /^[0-9a-fA-F]{6}$/.test(h))
            .map(h => `#${h}`);
    };

    // --- Snapshot original values for the dirty-diff ---
    const multiHexList = parseHexList(fil.multi_color_hexes);
    const singleHexList = parseHexList(fil.color_hex);
    const currentColors = multiHexList.length > 0 ? multiHexList : singleHexList;
    const currentDirection = String(fil.multi_color_direction
        || (fil.extra && fil.extra.multi_color_direction)
        || 'longitudinal').toLowerCase();
    const currentVendorId = fil.vendor && fil.vendor.id != null ? String(fil.vendor.id) : '';
    const currentVendorName = fil.vendor && fil.vendor.name ? fil.vendor.name : '';
    const rawExtra = fil.extra || {};
    const currentProductUrl = unquoteExtra(rawExtra.product_url);
    const currentPurchaseUrl = unquoteExtra(rawExtra.purchase_url);
    const currentSheetLink = unquoteExtra(rawExtra.sheet_link);
    const currentOriginalColor = unquoteExtra(rawExtra.original_color);
    const currentNozzleMax = unquoteExtra(rawExtra.nozzle_temp_max);
    const currentBedMax = unquoteExtra(rawExtra.bed_temp_max);
    const currentSlicerProfile = unquoteExtra(rawExtra.slicer_profile);
    // Group 66.6: the chips and Save's baseline read the value one way (an old
    // "Silk, Matte" is Silk and Matte: it was one chip here and [] in the baseline,
    // so every Save sent ["Silk, Matte"], which Spoolman refuses).
    const currentAttributes = parseFilamentAttributes(rawExtra.filament_attributes);
    // A stored value that isn't the multi-choice list (an old record's text), which
    // Spoolman refuses with any other extra Save sends back (see the mend at Save).
    // Review round 1 of Group 66 (R1-03): an old empty text value ('') and a list holding a
    // non-text item are mended too (Spoolman 0.27 refuses both with any extra a Save sends).
    const storedAttrsNotAList = rawExtra.filament_attributes != null
        && (!Array.isArray(rawExtra.filament_attributes)
            || rawExtra.filament_attributes.some((x) => typeof x !== 'string'));

    const modalEl = document.getElementById('editFilamentModal');
    if (!modalEl) { showToast('Edit Filament modal missing', 'error'); return; }
    const bsModal = bootstrap.Modal.getOrCreateInstance(modalEl);

    // --- This open's session (Group 66.8): what the form held when it opened ---
    // Every input, textarea and select in the window, and the attribute chips. The Import
    // from External panel's own controls (its source, query, results and row ticks) hold
    // no filament data, so a search typed there is no edit; Apply Selected writes into
    // the real boxes, which count. A checkbox counts by its tick (its value is "on" either
    // way). The baseline is taken right before the window shows, once every box is
    // filled; a value code sets afterwards goes through codeSet, so it is no edit.
    const readForm = () => {
        const m = new Map();
        // A colour row's ids carry a counter that grows with each row added, so a row added
        // and removed again read as an unsaved change (review round 1 of Group 66, R2-03):
        // the rows are keyed by their place.
        const colourSeen = { picker: 0, hex: 0 };
        modalEl.querySelectorAll('input, textarea, select').forEach((el, i) => {
            if (el.closest('#editfil-import-panel')) return;
            const v = (el.type === 'checkbox' || el.type === 'radio') ? String(el.checked) : el.value;
            const cm = /^editfil-color-(picker|hex)-\d+$/.exec(el.id || '');
            m.set(cm ? `colour-${cm[1]}-${colourSeen[cm[1]]++}` : (el.id || el.name || `#${i}`), v);
        });
        m.set('chips', attrSelected.join(','));
        return m;
    };
    let baseline = new Map();
    const session = {
        closing: false,
        isDirty: () => {
            const now = readForm();
            for (const k of new Set([...baseline.keys(), ...now.keys()])) {
                if (baseline.get(k) !== now.get(k)) return true;
            }
            return false;
        },
        // A value code sets is no edit: the baseline follows it, but only where the box
        // still showed its baseline value (a box the person changed stays changed).
        codeSet: (fn) => {
            const before = readForm();
            try {
                return fn();
            } finally {
                const after = readForm();
                for (const k of new Set([...before.keys(), ...after.keys()])) {
                    if (after.get(k) === before.get(k) || baseline.get(k) !== before.get(k)) continue;
                    if (after.has(k)) baseline.set(k, after.get(k)); else baseline.delete(k);
                }
            }
        },
        // A close that asks nothing (Save, Close Anyway). The flag is set and cleared
        // around Bootstrap's synchronous hide(), which fires hide.bs.modal inside it, so a
        // hide Bootstrap drops (the window still fading in) never leaves it set for the
        // person's next close.
        closeUnasked: () => {
            session.closing = true;
            try { bsModal.hide(); } finally { session.closing = false; }
        },
    };

    // --- Populate fields ---
    const setVal = (id, val) => { const el = document.getElementById(id); if (el) el.value = val == null ? '' : val; };
    const title = isCreate ? '➕ Add Filament' : `✏️ Edit Filament #${fil.id}`;
    modalEl.querySelector('#editFilamentModalLabel').innerText = title;
    setVal('editfil-name', fil.name || '');
    setVal('editfil-material', fil.material || (isCreate ? '' : 'PLA'));
    setVal('editfil-spool-weight', fil.spool_weight != null ? fil.spool_weight : '');
    setVal('editfil-density', fil.density != null ? fil.density : '');
    setVal('editfil-diameter', fil.diameter != null ? fil.diameter : '');
    setVal('editfil-weight', fil.weight != null ? fil.weight : '');
    setVal('editfil-price', fil.price != null ? fil.price : '');
    setVal('editfil-nozzle', fil.settings_extruder_temp != null ? fil.settings_extruder_temp : '');
    setVal('editfil-bed', fil.settings_bed_temp != null ? fil.settings_bed_temp : '');
    setVal('editfil-nozzle-max', currentNozzleMax);
    setVal('editfil-bed-max', currentBedMax);
    setVal('editfil-comment', fil.comment || '');
    setVal('editfil-external-id', fil.external_id || '');
    setVal('editfil-vendor-name', currentVendorName);
    setVal('editfil-vendor-id', currentVendorId);
    setVal('editfil-product-url', currentProductUrl);
    setVal('editfil-purchase-url', currentPurchaseUrl);
    setVal('editfil-sheet-link', currentSheetLink);
    setVal('editfil-original-color', currentOriginalColor);

    // Update Save button label + data attribute (consumed by the save handler below).
    const rawSaveBtn = document.getElementById('editfil-save');
    if (rawSaveBtn) {
        rawSaveBtn.innerHTML = isCreate ? '➕ Create' : '💾 Save';
        rawSaveBtn.dataset.mode = isCreate ? 'create' : 'edit';
    }

    // What comes from the vendor the box holds (Group 66.1): the "(vendor: N g)" hint, the
    // box's placeholder, and the <EmptyWeightField> binding's vendor (Use Vendor, and a
    // box that only shows what it inherits). Drawn at the open, and again whenever the
    // vendor the box holds changes or is saved: it was drawn once, from the filament as it
    // opened, so a weight saved in the vendor editor (or a vendor picked) never reached it.
    // The hint is drawn only while the box doesn't show that weight as its inheritance: the
    // binding below hides it while its "↩ from vendor" badge shows (Derek's walk pick (b),
    // 2026-11-25: the two said the same thing side by side).
    const vendorWtHint = document.getElementById('editfil-vendor-wt-hint');
    const spoolWtEl = document.getElementById('editfil-spool-weight');
    let emptyField = null;   // the binding below
    const drawVendorWeight = (v) => {
        const w = v && v.empty_spool_weight ? Number(v.empty_spool_weight) : null;
        if (vendorWtHint) vendorWtHint.innerText = w ? `(vendor: ${w}g)` : '';
        if (spoolWtEl) spoolWtEl.placeholder = w ? String(w) : '';
        if (emptyField) emptyField.setVendor(v || null);
    };
    drawVendorWeight(fil.vendor || null);

    // Reset any prior error banner + default-tab selection.
    const errEl = document.getElementById('editfil-error');
    if (errEl) { errEl.classList.add('d-none'); errEl.innerText = ''; }
    const basicTabBtn = document.getElementById('editfil-tab-basic-btn');
    if (basicTabBtn) bootstrap.Tab.getOrCreateInstance(basicTabBtn).show();

    // 23.2 — Reset the Import-from-External panel so the previous filament's
    // search/source/results/preview can't bleed into this edit (wrong-link risk).
    if (window.editfilExternalReset) window.editfilExternalReset();

    // --- Colors tab: primary picker + dynamic extras w/ reorder ---
    const picker = document.getElementById('editfil-color-picker');
    const hex = document.getElementById('editfil-color-hex');
    const primaryHex = currentColors[0] || '#000000';
    if (picker) picker.value = primaryHex;
    if (hex) hex.value = currentColors.length > 0 ? primaryHex : '';

    const wirePickerHexPair = (pickerEl, hexEl) => {
        if (!pickerEl || !hexEl) return;
        // Normalize the text-field to "#rrggbb" and push to picker.
        // Called from blur + keydown-Enter + keydown-Tab so any of those
        // exit-the-input actions commit the typed hex immediately.
        const commitHex = () => {
            const raw = hexEl.value.trim().replace(/^#/, '');
            if (raw === '') return;
            if (/^[0-9a-fA-F]{6}$/.test(raw)) {
                hexEl.value = `#${raw.toLowerCase()}`;
                pickerEl.value = `#${raw.toLowerCase()}`;
            }
        };
        pickerEl.oninput = () => { hexEl.value = pickerEl.value; };
        hexEl.oninput = () => {
            const v = hexEl.value.trim();
            if (/^#[0-9a-fA-F]{6}$/.test(v)) pickerEl.value = v.toLowerCase();
        };
        hexEl.onblur = commitHex;
        hexEl.onkeydown = (e) => {
            // Enter + Tab both "leave" the input and should commit the hex
            // to the picker. Enter also swallows (so the modal doesn't
            // submit if some future Save-on-Enter handler is added).
            if (e.key === 'Enter') {
                e.preventDefault();
                commitHex();
            } else if (e.key === 'Tab') {
                commitHex();
                // Let the Tab propagate so focus moves to the next field.
            }
        };
    };
    wirePickerHexPair(picker, hex);

    const extrasHost = document.getElementById('editfil-color-extras');
    const directionSel = document.getElementById('editfil-color-direction');
    const directionWrap = document.getElementById('editfil-direction-wrap');
    const primaryRow = document.getElementById('editfil-color-row-primary');
    if (extrasHost) extrasHost.innerHTML = '';
    if (directionSel) directionSel.value = currentDirection;

    // All rows (primary + extras) live in this array so reorder is just
    // index arithmetic over the array and a re-render.
    const colorRowsState = [{ isPrimary: true, hex: primaryHex, hasValue: currentColors.length > 0 }];
    currentColors.slice(1).forEach(hx => colorRowsState.push({ isPrimary: false, hex: hx, hasValue: true }));

    const refreshDirectionVisibility = () => {
        if (directionWrap) directionWrap.style.display = colorRowsState.length >= 2 ? 'block' : 'none';
    };

    // Extras-row HTML template. Primary row stays in the static template and
    // is rebuilt in-place (preserving its id for backward compatibility with
    // callers that reference #editfil-color-hex directly).
    let extraRowSeq = 0;
    const renderExtras = () => {
        extrasHost.innerHTML = '';
        for (let i = 1; i < colorRowsState.length; i++) {
            const idx = ++extraRowSeq;
            const hexInit = colorRowsState[i].hex || '#000000';
            const row = document.createElement('div');
            row.className = 'd-flex align-items-center gap-2 mb-2 editfil-color-row';
            row.dataset.position = String(i);
            row.innerHTML = `
                <span class="badge bg-info text-dark" style="min-width:36px;" data-role="num">${i + 1}</span>
                <input type="color" id="editfil-color-picker-${idx}" value="${esc(hexInit)}" class="form-control form-control-color bg-black border-secondary" style="width:50px; padding:2px;">
                <input type="text" id="editfil-color-hex-${idx}" class="form-control bg-black text-white border-secondary" value="${esc(hexInit)}" placeholder="#rrggbb" maxlength="7" autocomplete="off" style="flex:1;">
                <button type="button" class="btn btn-outline-secondary btn-sm" data-role="up" title="Move up">▲</button>
                <button type="button" class="btn btn-outline-secondary btn-sm" data-role="down" title="Move down">▼</button>
                <button type="button" class="btn btn-outline-danger btn-sm" data-role="remove" title="Remove">🗑️</button>
            `;
            extrasHost.appendChild(row);
            wirePickerHexPair(
                row.querySelector(`#editfil-color-picker-${idx}`),
                row.querySelector(`#editfil-color-hex-${idx}`),
            );
            // Keep state synced so reorder operates on up-to-date values.
            const hexInput = row.querySelector(`#editfil-color-hex-${idx}`);
            hexInput.addEventListener('input', () => { colorRowsState[i].hex = hexInput.value; });
            row.querySelector('[data-role="remove"]').onclick = () => {
                captureCurrentValues();
                colorRowsState.splice(i, 1);
                renderExtras();
                refreshDirectionVisibility();
            };
            row.querySelector('[data-role="up"]').onclick = () => {
                if (i <= 1) return; // Can't move above primary via this button.
                captureCurrentValues();
                const tmp = colorRowsState[i];
                colorRowsState[i] = colorRowsState[i - 1];
                colorRowsState[i - 1] = tmp;
                // If we swapped an extra into the primary slot, the primary
                // row's value must update too.
                syncPrimaryToState();
                renderExtras();
                refreshDirectionVisibility();
            };
            row.querySelector('[data-role="down"]').onclick = () => {
                if (i >= colorRowsState.length - 1) return;
                captureCurrentValues();
                const tmp = colorRowsState[i];
                colorRowsState[i] = colorRowsState[i + 1];
                colorRowsState[i + 1] = tmp;
                renderExtras();
                refreshDirectionVisibility();
            };
            // Disable arrow buttons at array edges.
            if (i === 1) row.querySelector('[data-role="up"]').disabled = false;
            if (i === colorRowsState.length - 1) row.querySelector('[data-role="down"]').disabled = true;
        }
        // Wire primary row's down arrow (up is always disabled on row 0).
        if (primaryRow) {
            const down = primaryRow.querySelector('[data-role="down"]');
            if (down) {
                down.disabled = colorRowsState.length < 2;
                down.onclick = () => {
                    if (colorRowsState.length < 2) return;
                    captureCurrentValues();
                    const tmp = colorRowsState[0];
                    colorRowsState[0] = colorRowsState[1];
                    colorRowsState[1] = tmp;
                    syncPrimaryToState();
                    renderExtras();
                    refreshDirectionVisibility();
                };
            }
        }
    };
    const captureCurrentValues = () => {
        // Pull the latest values from the DOM into colorRowsState so reorder
        // preserves whatever the user has typed since the last render. Use
        // the DOM value verbatim (including empty string) so clearing the
        // primary hex lets the save handler pass color_hex='' through the
        // dirty-diff. The earlier `|| fallback` clobbered empty values
        // with the initial placeholder and caused no-op color_hex writes.
        if (hex) colorRowsState[0].hex = hex.value;
        const extraHexes = extrasHost.querySelectorAll('input[id^="editfil-color-hex-"]');
        extraHexes.forEach((el, i) => {
            if (colorRowsState[i + 1]) colorRowsState[i + 1].hex = el.value;
        });
    };
    const syncPrimaryToState = () => {
        if (hex) hex.value = colorRowsState[0].hex || '';
        if (picker && /^#[0-9a-fA-F]{6}$/.test(colorRowsState[0].hex || '')) {
            picker.value = colorRowsState[0].hex.toLowerCase();
        }
    };
    renderExtras();
    refreshDirectionVisibility();

    const addBtn = document.getElementById('editfil-add-color');
    if (addBtn) addBtn.onclick = () => {
        captureCurrentValues();
        colorRowsState.push({ isPrimary: false, hex: '#000000', hasValue: true });
        renderExtras();
        refreshDirectionVisibility();
    };

    // --- Generic custom-combobox helper ---
    // Replaces the earlier <input list=""> datalist approach. Datalists can't
    // be styled (the browser native dropdown ignored our dark theme) and
    // different browsers show them inconsistently. This helper matches the
    // Add/Edit wizard's custom dropdown pattern: input + absolute-positioned
    // list + keyboard nav (ArrowUp/Down/Enter) + click-to-select.
    //
    //   opts: {
    //     inputId: 'editfil-material',
    //     dropdownId: 'editfil-material-dropdown',
    //     getItems: () => [{value, label}],            // always-fresh item source
    //     onSelect: ({value, label}) => void,          // called on click/Enter
    //     onInput: () => void,                          // called on any keystroke
    //     newHintText: (typed) => 'Press Enter to add "<typed>"' | null
    //   }
    // Group 66.1: bound ONCE per box. The window is reused, and each open added its four
    // listeners again, each closing over that open's list: after a second open one
    // ArrowDown moved the highlight twice, and a keyboard pick ran the FIRST open's onSelect
    // against the first open's list (a vendor created since read as new, and Save made it
    // again). Now the box keeps one set of listeners, which read the latest open's opts.
    // `preferValue()`: with no row highlighted, Enter picks the row of that value when the
    // list shows it (the vendor the box holds, under a name two vendors share), else the first.
    // `onFocus()`: called as the box takes the focus (review round 2 of Group 66, Q1-05).
    const bindComboDropdown = (newOpts) => {
        const input = document.getElementById(newOpts.inputId);
        const dropdown = document.getElementById(newOpts.dropdownId);
        if (!input || !dropdown) return;
        if (input.__fccEditfilCombo) { input.__fccEditfilCombo.opts = newOpts; return; }
        const combo = { opts: newOpts };
        input.__fccEditfilCombo = combo;

        const render = () => {
            const opts = combo.opts;
            const qs = (input.value || '').toLowerCase();
            const items = opts.getItems() || [];
            const filtered = qs
                ? items.filter(it => String(it.label).toLowerCase().includes(qs))
                : items;
            const rows = filtered.map(it =>
                `<div class="dropdown-item" data-value="${esc(it.value)}" data-label="${esc(it.label)}">${esc(it.label)}</div>`
            );
            const hint = typeof opts.newHintText === 'function' ? opts.newHintText(input.value) : null;
            if (hint) rows.push(`<div class="dropdown-item new-hint" data-new="1">${esc(hint)}</div>`);
            if (rows.length === 0) {
                dropdown.style.display = 'none';
                return;
            }
            dropdown.innerHTML = rows.join('');
            dropdown.style.display = 'block';
            dropdown.querySelectorAll('[data-value]').forEach(el => {
                el.onmousedown = (e) => {
                    e.preventDefault();
                    input.value = el.dataset.label;
                    if (opts.onSelect) opts.onSelect({ value: el.dataset.value, label: el.dataset.label });
                    dropdown.style.display = 'none';
                };
            });
        };
        input.addEventListener('focus', () => {
            if (combo.opts.onFocus) combo.opts.onFocus();
            render();
        });
        input.addEventListener('input', () => {
            render();
            if (combo.opts.onInput) combo.opts.onInput();
        });
        // Closed 150 ms after the box loses the keyboard (a press on a row lands first), unless
        // the box has it back by then (review round 3 of Group 66: Tab away and straight back
        // closed the list under the person's typing, and Enter picked nothing).
        input.addEventListener('blur', () => {
            setTimeout(() => { if (document.activeElement !== input) dropdown.style.display = 'none'; }, 150);
        });
        input.addEventListener('keydown', (e) => {
            const opts = combo.opts;
            const visible = dropdown.style.display !== 'none';
            if (e.key === 'Escape' && visible) {
                // Swallow Escape when the dropdown is open so it closes the
                // dropdown only (not the whole Bootstrap modal).
                e.preventDefault();
                e.stopPropagation();
                dropdown.style.display = 'none';
                return;
            }
            if (!visible) {
                if (e.key === 'ArrowDown') render();
                return;
            }
            const items = Array.from(dropdown.querySelectorAll('.dropdown-item'));
            if (!items.length) return;
            let idx = items.findIndex(el => el.classList.contains('active'));
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                e.preventDefault();
                items.forEach(el => el.classList.remove('active'));
                if (e.key === 'ArrowDown') idx = idx + 1 >= items.length ? 0 : idx + 1;
                else idx = idx - 1 < 0 ? items.length - 1 : idx - 1;
                items[idx].classList.add('active');
                items[idx].scrollIntoView({ block: 'nearest' });
            } else if (e.key === 'Enter') {
                e.preventDefault();
                const prefer = typeof opts.preferValue === 'function' ? String(opts.preferValue() || '') : '';
                const target = items.find(el => el.classList.contains('active'))
                    || (prefer && items.find(el => el.dataset.value === prefer))
                    || items[0];
                if (target && target.dataset.value !== undefined) {
                    input.value = target.dataset.label;
                    if (opts.onSelect) opts.onSelect({ value: target.dataset.value, label: target.dataset.label });
                } else if (target && target.dataset.new) {
                    // User wants to commit whatever they typed as a new value.
                    if (opts.onSelect) opts.onSelect({ value: '', label: input.value, isNew: true });
                }
                dropdown.style.display = 'none';
            }
        });
    };

    // --- Material combobox + "+ NEW" badge ---
    const materialEl = document.getElementById('editfil-material');
    const materialNewBadge = document.getElementById('editfil-material-new-badge');
    let materialCache = [];
    const refreshMaterialBadge = () => {
        const typed = (materialEl.value || '').trim();
        if (!typed) { materialNewBadge.style.display = 'none'; return; }
        const known = materialCache.some(m => m.toLowerCase() === typed.toLowerCase());
        materialNewBadge.style.display = known ? 'none' : 'inline-block';
    };
    bindComboDropdown({
        inputId: 'editfil-material',
        dropdownId: 'editfil-material-dropdown',
        getItems: () => materialCache.map(m => ({ value: m, label: m })),
        onSelect: () => refreshMaterialBadge(),
        onInput: () => refreshMaterialBadge(),
        newHintText: (typed) => {
            const t = (typed || '').trim();
            if (!t) return null;
            if (materialCache.some(m => m.toLowerCase() === t.toLowerCase())) return null;
            return `+ Add "${t}" as a new material`;
        },
    });
    // Each late read below draws only while this open is still the open one (review round 1
    // of Group 66, R2-01): the window is reused, and a read of an earlier open that landed
    // after the next open drew into it (the first filament's slicer profile in the second's
    // form, sent by its Save; its manufacturer box moved by the first open's look-up).
    fetch('/api/materials').then(r => r.json()).then(d => {
        if (_editfilSession !== session || !d || !d.success) return;
        materialCache = Array.isArray(d.materials) ? d.materials : [];
        refreshMaterialBadge();
    }).catch(() => {});

    // --- Vendor combobox + hidden id + "+ NEW" badge ---
    // Group 66.1: the box keeps the vendor it holds BY ITS ID while its text is that vendor's
    // name (it looked the text up by name, first in list order, so a filament on Derek's
    // Sunlu #35 moved onto Sunlu #4 at any Save); a name is looked up only for typed text,
    // the filament's own vendor first, else the lowest id; "+ NEW" only once the list was
    // read (a list FCC couldn't read is no "no such vendor"). The filament's own vendor is a
    // known record even when the list lacks it. Names compare as the server does
    // (spoolman_api.vendor_name_key: trimmed, inner spaces made one, any case).
    let vendorCache = [];
    let vendorsRead = false;
    let vendorReadSeq = 0;      // the newest list read wins
    // Review round 2 of Group 66 (Q1-03): the read whose list was last taken. An older read
    // is dropped only when a newer one was taken: a re-read that failed (after a vendor
    // save) dropped the open's good list, and the dropdown offered one vendor.
    let vendorTakenSeq = 0;
    // Q1-04: a read failed and none was taken, so FCC can't check a typed name.
    let vendorReadFailed = false;
    // Q1-05: the vendor the box held when it took the focus (typing blanks the held id).
    let vendorHeldAtFocus = '';
    // Review round 3 of Group 66 (weights-vendor R3-03): each record a vendor save put in the
    // list, with the newest read sent before that save. A list from a read sent by then holds
    // the vendor as it was before the save (or not at all, for one made with ➕), so the saved
    // record is laid over it: a late older list, taken once a newer read failed (Q1-03),
    // never puts the old weight back.
    const vendorSavedOver = new Map();   // id -> { record, seq }
    // Group 66.9: each manufacturer merged away while the window is open, with the newest
    // read sent before the merge: a list from a read sent by then still holds it, and it is
    // dropped from that list (it is deleted, and a Save must never send its id).
    const vendorMergedAway = new Map();  // id -> seq
    // A merge told with no record that this window's list didn't know the kept one for:
    // {kept, shown}, until a list read brings its name (review round 6, R6P2).
    let pendingKeptName = null;
    const vendorKey = (s) => String(s == null ? '' : s).split(/\s+/).filter(Boolean).join(' ').toLowerCase();
    const vendorNameEl = document.getElementById('editfil-vendor-name');
    const vendorIdEl = document.getElementById('editfil-vendor-id');
    const vendorNewBadge = document.getElementById('editfil-vendor-new-badge');
    const vendorInfoPill = document.getElementById('editfil-vendor-info');
    // Group 6.2: ✏️ pencil opens the Vendor Edit modal stacked over this one.
    // Visible only when an EXISTING vendor is selected (mirrors vendorInfoPill).
    const vendorEditBtn = document.getElementById('editfil-vendor-edit-btn');
    const vendorUnreadNote = document.getElementById('editfil-vendor-unread-note');
    const showUnreadNote = (on) => {
        if (!vendorUnreadNote) return;
        vendorUnreadNote.textContent = on
            ? "Couldn't read the manufacturer list to check this name: Save uses the manufacturer Spoolman has by this name, or makes a new one."
            : '';
        vendorUnreadNote.style.display = on ? '' : 'none';
    };
    const refreshVendorBadge = () => {
        const typed = (vendorNameEl.value || '').trim();
        if (!typed) {
            vendorIdEl.value = '';
            vendorNewBadge.style.display = 'none';
            if (vendorInfoPill) vendorInfoPill.style.display = 'none';
            if (vendorEditBtn) vendorEditBtn.style.display = 'none';
            showUnreadNote(false);
            // No vendor (Generic): nothing comes from one (review round 2 of Group 66, Q1-01).
            // The box, its "↩ from vendor", the hint and Use Vendor kept the old vendor's
            // weight, and Save left it out: the filament had no vendor and no weight of its
            // own, while the window showed the old vendor's.
            drawVendorWeight(null);
            return;
        }
        const own = fil.vendor && fil.vendor.id != null ? fil.vendor : null;
        const candidates = vendorCache.slice();
        if (own && !candidates.some(v => String(v.id) === String(own.id))) candidates.push(own);
        const held = vendorIdEl.value;
        let match = held ? candidates.find(v => String(v.id) === held && vendorKey(v.name) === vendorKey(typed)) : null;
        if (!match) {
            const hits = candidates.filter(v => vendorKey(v.name) === vendorKey(typed));
            match = (own && hits.find(v => String(v.id) === String(own.id)))
                || hits.reduce((low, v) => (!low || Number(v.id) < Number(low.id) ? v : low), null);
        }
        if (match) {
            vendorIdEl.value = String(match.id);
            vendorNewBadge.style.display = 'none';
            showUnreadNote(false);
            if (vendorEditBtn) vendorEditBtn.style.display = 'inline-block';
            // Surface the vendor's data so the user knows what Spoolman has on
            // file. Empty-spool weight is the most useful; extras (if any)
            // are shown in the tooltip.
            if (vendorInfoPill) {
                const wt = match.empty_spool_weight != null ? Number(match.empty_spool_weight) : null;
                const bits = [];
                if (wt) bits.push(`${wt}g empty`);
                const extras = match.extra || {};
                const extraKeys = Object.keys(extras).filter(k => extras[k] != null && extras[k] !== '');
                if (extraKeys.length > 0) bits.push(`${extraKeys.length} extra${extraKeys.length === 1 ? '' : 's'}`);
                const summary = bits.length > 0 ? `ⓘ ${bits.join(' · ')}` : 'ⓘ vendor';
                vendorInfoPill.innerText = summary;
                const tooltip = wt ? `Default empty-spool weight: ${wt}g` : 'Existing vendor';
                const extraLines = extraKeys.map(k => {
                    const v = extras[k];
                    const str = typeof v === 'string' ? v.replace(/^"|"$/g, '') : JSON.stringify(v);
                    return `${k}: ${str}`;
                });
                vendorInfoPill.title = [tooltip, ...extraLines].join('\n');
                vendorInfoPill.style.display = 'inline-block';
            }
            drawVendorWeight(match);
        } else {
            vendorIdEl.value = '';
            // Unread, FCC can't tell a new name from a known one: no "+ NEW" (the grounding's
            // C1). Review round 2 of Group 66: nothing comes from a vendor FCC doesn't know
            // (Q1-02: the old vendor's weight stayed under the typed name, and Use Vendor
            // saved it as the filament's own on the new one), and a failed read says Save
            // may make a manufacturer of the name (Q1-04: a typo made one with no sign).
            vendorNewBadge.style.display = vendorsRead ? 'inline-block' : 'none';
            if (vendorInfoPill) vendorInfoPill.style.display = 'none';
            if (vendorEditBtn) vendorEditBtn.style.display = 'none';
            showUnreadNote(!vendorsRead && vendorReadFailed);
            drawVendorWeight(null);
        }
    };
    bindComboDropdown({
        inputId: 'editfil-vendor-name',
        dropdownId: 'editfil-vendor-dropdown',
        getItems: () => vendorCache.map(v => ({ value: String(v.id), label: v.name })),
        onSelect: ({ value, label, isNew }) => {
            if (isNew) {
                vendorIdEl.value = '';
            } else {
                vendorIdEl.value = value;
            }
            refreshVendorBadge();
        },
        onInput: () => refreshVendorBadge(),
        // The vendor the box holds; once typing has blanked it, the one it held when it took
        // the focus, else the filament's own (review round 2 of Group 66, Q1-05: "Sun" +
        // Enter under Derek's two Sunlus took the lowest id, and Save moved the filament).
        onFocus: () => { vendorHeldAtFocus = vendorIdEl.value; },
        preferValue: () => vendorIdEl.value || vendorHeldAtFocus
            || (fil.vendor && fil.vendor.id != null ? String(fil.vendor.id) : ''),
        newHintText: (typed) => {
            const t = (typed || '').trim();
            if (!t || !vendorsRead) return null;
            if (vendorCache.some(v => vendorKey(v.name) === vendorKey(t))) return null;
            return `+ Create vendor "${t}"`;
        },
    });
    // The vendor list, read at the open and again after a vendor is saved: an older read's
    // list is never taken over a newer one's; one FCC couldn't read leaves the list (and
    // the vendor held) as they were.
    // Code, not the person (Group 66.8): a box it redraws is no edit.
    const readVendors = () => {
        const seq = ++vendorReadSeq;
        const failed = () => {
            if (_editfilSession !== session || vendorsRead) return;
            vendorReadFailed = true;
            session.codeSet(() => refreshVendorBadge());
        };
        return fetch('/api/vendors').then(r => r.json()).then(d => {
            if (_editfilSession !== session) return;
            if (!d || !d.success || !Array.isArray(d.vendors)) { failed(); return; }
            if (seq < vendorTakenSeq) return;       // a newer read's list was taken
            vendorTakenSeq = seq;
            session.codeSet(() => {
                vendorCache = d.vendors.filter((x) => {
                    const m = x && x.id != null ? vendorMergedAway.get(String(x.id)) : undefined;
                    return m === undefined || seq > m;
                }).map((x) => {
                    const s = x && x.id != null ? vendorSavedOver.get(String(x.id)) : null;
                    return s && seq <= s.seq ? s.record : x;
                });
                vendorSavedOver.forEach((s, id) => {
                    if (seq <= s.seq && !vendorCache.some((x) => x && String(x.id) === id)) vendorCache.push(s.record);
                });
                vendorsRead = true;
                vendorReadFailed = false;
                if (pendingKeptName && vendorIdEl.value === pendingKeptName.kept
                        && vendorNameEl.value === pendingKeptName.shown) {
                    const k = vendorCache.find((x) => x && String(x.id) === pendingKeptName.kept);
                    if (k) {
                        if (k.name) vendorNameEl.value = k.name;
                        if (fil.vendor && String(fil.vendor.id) === pendingKeptName.kept) fil.vendor = Object.assign({}, k);
                        pendingKeptName = null;
                    }
                }
                refreshVendorBadge();
            });
        }).catch(() => failed());
    };
    // Drawn at the open from the filament's own manufacturer (review round 1 of Group 66,
    // R1-01): a list read that failed left the last open's pill, another vendor's weight.
    refreshVendorBadge();
    readVendors();
    // A vendor saved (or created) over the window: the list takes its record at once, the
    // name box its new name when it holds that vendor, and what comes from it is redrawn;
    // then the list is read again. Through codeSet: a redraw by code is no edit.
    session.onVendorSaved = (v) => {
        if (!v || v.id == null) return;
        vendorSavedOver.set(String(v.id), { record: v, seq: vendorReadSeq });
        session.codeSet(() => {
            const i = vendorCache.findIndex(x => String(x.id) === String(v.id));
            if (i >= 0) vendorCache[i] = v; else vendorCache.push(v);
            if (fil.vendor && String(fil.vendor.id) === String(v.id)) fil.vendor = Object.assign({}, fil.vendor, v);
            if (vendorIdEl.value === String(v.id) && v.name) vendorNameEl.value = v.name;
            refreshVendorBadge();
        });
        readVendors();
    };
    // Group 66.9: a manufacturer merged away over the window ({from, into, vendor}). The one
    // merged is deleted and its filaments are the kept one's now: the list drops it and
    // takes the kept record; a filament on it reads the kept one as its own (the server
    // moved it, so Save sends no manufacturer change and asks no label reprint); a box
    // holding it, in edit or create mode, holds the kept one. Then the list is read again,
    // and a read sent before the merge never brings it back. Through codeSet: no edit.
    session.onVendorMerged = ({ from, into, vendor }) => {
        const gone = from != null ? String(from) : '';
        const kept = into != null ? String(into) : '';
        if (!gone || !kept || gone === kept) return;
        vendorMergedAway.set(gone, vendorReadSeq);
        vendorSavedOver.delete(gone);
        const rec = vendor && vendor.id != null ? vendor : null;
        if (rec) vendorSavedOver.set(kept, { record: rec, seq: vendorReadSeq });
        // With no record (FCC couldn't read the kept one: review round 6, R6P2), the kept one as
        // this window's list knows it; else the id held under the name the box shows until the
        // list read below brings its own (the box kept the merged one's name, showed "+ NEW",
        // and Save made that manufacturer again).
        const known = rec || vendorCache.find((x) => x && String(x.id) === kept) || null;
        session.codeSet(() => {
            vendorCache = vendorCache.filter((x) => !x || String(x.id) !== gone);
            if (rec) {
                const i = vendorCache.findIndex((x) => x && String(x.id) === kept);
                if (i >= 0) vendorCache[i] = rec; else vendorCache.push(rec);
            }
            if (fil.vendor && String(fil.vendor.id) === gone) {
                fil.vendor = known ? Object.assign({}, known) : Object.assign({}, fil.vendor, { id: Number(kept) });
            }
            if (vendorIdEl.value === gone) {
                vendorIdEl.value = kept;
                if (known && known.name) {
                    vendorNameEl.value = known.name;
                } else {
                    const shown = vendorNameEl.value;
                    if (!vendorCache.some((x) => x && String(x.id) === kept)) vendorCache.push({ id: Number(kept), name: shown });
                    pendingKeptName = { kept, shown };
                }
            }
            refreshVendorBadge();
        });
        readVendors();
    };

    // --- Empty-Spool-Wt: bind <EmptyWeightField> on the Specs tab ---
    // Phase 2 (Group 12): the input + copy-vendor affordance is now owned by
    // the shared component (modules/empty_weight_field.js). Binding here
    // wires the auto-clear-on-input behavior (matches the wizard's badge
    // semantics) and routes the "⇩ Copy Vendor Weight" click through the
    // component's `copyVendorBtn` handle. Idempotent — re-opening this modal
    // replaces prior listeners cleanly.
    // Group 66.7: with its "↩ from vendor" badge (Derek's D2 (a)), and kept as emptyField:
    // Save leaves out a weight the box only inherits, and the vendor's redraw reaches it.
    if (typeof window.bindEmptyWeightField === 'function' && spoolWtEl) {
        const field = window.bindEmptyWeightField({
            input: spoolWtEl,
            copyVendorBtn: document.getElementById('editfil-copy-vendor-wt'),
            badge: document.getElementById('editfil-spool-weight-inherited-badge'),
            sourceLabel: document.getElementById('editfil-spool-weight-inherited-source'),
            hint: vendorWtHint,
        });
        emptyField = field;
        if (field) {
            field.setFromCascade({
                spoolWt: fil.spool_weight,
                vendor: fil.vendor,
            });
            // The Specs surface lets the user override the resolved value at
            // any time; the component already clears the (currently absent)
            // badge on input. setFromCascade also drives the copy-vendor
            // button's visibility from the cached vendor value.
        }
    }

    // --- Filament Attributes chip picker (matches wizard UX) ---
    const attrChipsHost = document.getElementById('editfil-attr-chips');
    const attrInput = document.getElementById('editfil-attr-input');
    const attrDropdown = document.getElementById('editfil-attr-dropdown');
    let attrChoices = []; // Full list of known attributes from Spoolman's field schema.
    let attrSelected = currentAttributes.slice(); // Current chips.
    let attrPendingNew = []; // Locally-added names awaiting silent Spoolman-choice registration on save.

    // Slicer profile (single-select choice field). Same fetch as attrChoices,
    // different shape — multi=False, so dropdown not chips.
    let slicerChoices = [];
    let slicerPendingNew = null; // Newly-typed name awaiting add_choice POST on save.

    const renderAttrChips = () => {
        if (!attrChipsHost) return;
        attrChipsHost.innerHTML = attrSelected.map((v, i) => `
            <span class="editfil-chip" data-value="${esc(v)}">
                ${esc(v)}
                <span class="chip-x" data-idx="${i}">×</span>
            </span>
        `).join('');
        attrChipsHost.querySelectorAll('.chip-x').forEach(x => {
            x.onclick = (e) => {
                e.stopPropagation();
                const idx = Number(x.dataset.idx);
                attrSelected.splice(idx, 1);
                renderAttrChips();
            };
        });
    };
    const renderAttrDropdown = () => {
        if (!attrDropdown) return;
        const qs = (attrInput.value || '').toLowerCase();
        const filtered = attrChoices
            .filter(c => !attrSelected.includes(c))
            .filter(c => !qs || c.toLowerCase().includes(qs));
        if (filtered.length === 0 && !qs) {
            attrDropdown.style.display = 'none';
            return;
        }
        attrDropdown.innerHTML = filtered.map(c =>
            `<div class="dropdown-item" data-value="${esc(c)}">${esc(c)}</div>`
        ).join('') || `<div class="dropdown-item text-muted">Press Enter to add "${esc(attrInput.value)}" as a new tag</div>`;
        attrDropdown.style.display = 'block';
        attrDropdown.querySelectorAll('[data-value]').forEach(item => {
            item.onmousedown = (e) => {
                e.preventDefault();
                addAttrChip(item.dataset.value);
            };
        });
    };
    const addAttrChip = (val, { silent = false } = {}) => {
        let v = String(val || '').trim();
        if (!v) return;
        // Group 10.9 — same validation guards as the wizard's filament-attributes
        // path. `silent` is used when seeding existing chips on modal open;
        // those values are already canonical in Spoolman, so we bypass the gate.
        if (!silent && typeof window.validateNewChoice === 'function' && !attrChoices.includes(v)) {
            const result = window.validateNewChoice(v, attrChoices);
            if (!result.ok) {
                if (typeof showToast === 'function') {
                    showToast(result.error || "That tag can't be used.", 'warning', 5000);
                }
                return;
            }
            if (result.suggestion) {
                if (typeof showToast === 'function') {
                    showToast(`Did you mean "${result.suggestion}"? — pick it from the suggestions, or refine the typed value.`, 'info', 7000);
                }
                return;
            }
            v = result.canonical;
        }
        if (attrSelected.includes(v)) return;
        attrSelected.push(v);
        const known = attrChoices.includes(v);
        if (!known && !silent) attrPendingNew.push(v);
        attrInput.value = '';
        renderAttrChips();
        renderAttrDropdown();
    };
    if (attrInput) {
        attrInput.onfocus = () => renderAttrDropdown();
        attrInput.oninput = () => renderAttrDropdown();
        attrInput.onblur = () => setTimeout(() => { if (attrDropdown) attrDropdown.style.display = 'none'; }, 150);
        attrInput.onkeydown = (e) => {
            if (e.key === 'Escape' && attrDropdown && attrDropdown.style.display !== 'none') {
                // Close the dropdown list only — don't let Bootstrap's
                // modal-dismiss handler see the Escape and close the
                // whole modal. Matches the wizard's attribute chip picker.
                e.preventDefault();
                e.stopPropagation();
                attrDropdown.style.display = 'none';
                return;
            }
            if (e.key === 'Enter') {
                e.preventDefault();
                if (attrInput.value.trim()) addAttrChip(attrInput.value);
            } else if (e.key === 'Backspace' && !attrInput.value && attrSelected.length > 0) {
                attrSelected.pop();
                renderAttrChips();
            }
        };
    }
    // Slicer profile dropdown — populated from /api/external/fields choices.
    // Empty option + existing choices + "+ Add new..." sentinel; current
    // value is pre-selected, or appended as an orphan option if the stored
    // value isn't (yet) in the registered choice list.
    const slicerSelect = document.getElementById('editfil-slicer-profile');
    const slicerNewInput = document.getElementById('editfil-slicer-profile-new');
    const renderSlicerSelect = () => {
        if (!slicerSelect) return;
        const opts = ['<option value="">(none)</option>'];
        for (const c of slicerChoices) {
            const sel = (c === currentSlicerProfile) ? ' selected' : '';
            opts.push(`<option value="${esc(c)}"${sel}>${esc(c)}</option>`);
        }
        const isOrphan = currentSlicerProfile && !slicerChoices.includes(currentSlicerProfile);
        if (isOrphan) {
            opts.push(`<option value="${esc(currentSlicerProfile)}" selected>${esc(currentSlicerProfile)}</option>`);
        }
        opts.push('<option value="__new__">+ Add new…</option>');
        slicerSelect.innerHTML = opts.join('');
    };
    if (slicerSelect && slicerNewInput) {
        slicerSelect.addEventListener('change', () => {
            if (slicerSelect.value === '__new__') {
                slicerNewInput.classList.remove('d-none');
                slicerNewInput.focus();
            } else {
                slicerNewInput.classList.add('d-none');
                slicerNewInput.value = '';
            }
        });
    }
    renderSlicerSelect();

    // Load known attribute choices (and slicer profile choices) from Spoolman's field schema.
    fetch('/api/external/fields').then(r => r.json()).then(d => {
        if (_editfilSession !== session || !d || !d.success) return;
        const filamentFields = (d.fields && d.fields.filament) || [];
        const attrField = filamentFields.find(f => f.key === 'filament_attributes');
        if (attrField && Array.isArray(attrField.choices)) {
            attrChoices = attrField.choices.slice();
            // Group 6.1: surface to module-scoped Import-from-External panel
            // so its computeFilamentBackfillDiff call can split material+attrs
            // properly (e.g. parser returns "PLA Silk" → base "PLA", attrs ["Silk"]).
            window._editfilAttrChoicesCache = attrChoices;
        }
        const slicerField = filamentFields.find(f => f.key === 'slicer_profile');
        if (slicerField && Array.isArray(slicerField.choices)) {
            slicerChoices = slicerField.choices.slice();
            // Code redraws the list (Group 66.8): no edit of the form.
            session.codeSet(() => renderSlicerSelect());
        }
    }).catch(() => {});
    renderAttrChips();

    // --- Save button handler ---
    // Clone-replace to drop any prior handler (modal is reused across calls).
    const oldSaveBtn = document.getElementById('editfil-save');
    if (!oldSaveBtn) { showToast('Save button missing', 'error'); return; }
    const saveBtn = oldSaveBtn.cloneNode(true);
    oldSaveBtn.parentNode.replaceChild(saveBtn, oldSaveBtn);
    saveBtn.dataset.mode = isCreate ? 'create' : 'edit';

    saveBtn.onclick = async () => {
        const val = (id) => { const el = document.getElementById(id); return el ? el.value : ''; };
        const numOrNull = (id) => {
            const v = val(id);
            if (v === '' || v == null) return null;
            const n = Number(v);
            return Number.isFinite(n) ? n : null;
        };
        const intOrNull = (id) => {
            const n = numOrNull(id);
            return n == null ? null : Math.round(n);
        };
        const showErr = (msg, tabId = null) => {
            const e = document.getElementById('editfil-error');
            if (e) { e.classList.remove('d-none'); e.innerText = msg; }
            if (tabId) {
                const btn = document.getElementById(tabId);
                if (btn) bootstrap.Tab.getOrCreateInstance(btn).show();
            }
        };
        const clearErr = () => {
            const e = document.getElementById('editfil-error');
            if (e) { e.classList.add('d-none'); e.innerText = ''; }
        };
        clearErr();

        // Colors: capture + validate.
        captureCurrentValues();
        const rawColors = [];
        for (const row of colorRowsState) {
            const rawHex = String(row.hex || '').trim().replace(/^#/, '');
            if (rawHex === '') continue;
            if (!/^[0-9a-fA-F]{6}$/.test(rawHex)) {
                showErr(`"${rawHex}" isn't a color code: type # and six digits or letters from a to f, like #1e90ff.`, 'editfil-tab-colors-btn');
                return;
            }
            rawColors.push(rawHex.toLowerCase());
        }
        let colorHex = null;
        let multiColorHexes = null;
        let multiDirection = null;
        if (rawColors.length === 0) {
            // No colors at all — clear both fields.
            colorHex = '';
            multiColorHexes = '';
        } else if (rawColors.length === 1) {
            // Single color — use color_hex, clear multi.
            colorHex = rawColors[0];
            multiColorHexes = '';
        } else {
            // 2+ colors — Spoolman REJECTS (HTTP 422) if both color_hex and
            // multi_color_hexes are set ("Cannot specify both"). Use
            // multi_color_hexes and force color_hex to empty. The first
            // hex in the CSV is still the "primary" for display purposes.
            colorHex = '';
            multiColorHexes = rawColors.join(',');
            multiDirection = (val('editfil-color-direction') || 'longitudinal').toLowerCase();
        }

        // Vendor resolution: known-name → hidden id; new-name → POST /api/vendors.
        const vendorTyped = (val('editfil-vendor-name') || '').trim();
        const vendorIdRaw = val('editfil-vendor-id');
        let vendorId;
        let pendingNewVendorName = null;
        if (!vendorTyped) {
            vendorId = null;
        } else if (vendorIdRaw) {
            vendorId = Number(vendorIdRaw);
        } else {
            vendorId = undefined;
            pendingNewVendorName = vendorTyped;
        }

        // Advanced-section extras merge.
        const newProductUrl = (val('editfil-product-url') || '').trim();
        const newPurchaseUrl = (val('editfil-purchase-url') || '').trim();
        const newSheetLink = (val('editfil-sheet-link') || '').trim();
        const newOriginalColor = (val('editfil-original-color') || '').trim();
        // If the user had typed something in the attribute input without
        // committing it as a chip, commit it now so it's not silently lost.
        if (attrInput && attrInput.value && attrInput.value.trim()) {
            addAttrChip(attrInput.value);
            // Refused ("Did you mean ...?"), it stays in its box, and the Save stops here
            // (review round 1 of Group 66, R2-05): it went on to "No changes to save", closed
            // the window, and the typed tag was gone.
            if (attrInput.value.trim()) {
                showErr(`The tag "${attrInput.value.trim()}" wasn't added: pick it from the list, change it, or clear it, then Save.`,
                    'editfil-tab-basic-btn');
                return;
            }
        }
        const attrsArr = attrSelected.slice();
        const newNozzleMax = val('editfil-nozzle-max');
        const newBedMax = val('editfil-bed-max');

        const dirtyExtras = {};
        if (newProductUrl !== unquoteExtra(rawExtra.product_url)) dirtyExtras.product_url = newProductUrl;
        if (newPurchaseUrl !== unquoteExtra(rawExtra.purchase_url)) dirtyExtras.purchase_url = newPurchaseUrl;
        if (newSheetLink !== unquoteExtra(rawExtra.sheet_link)) dirtyExtras.sheet_link = newSheetLink;
        if (newOriginalColor !== unquoteExtra(rawExtra.original_color)) dirtyExtras.original_color = newOriginalColor;
        if (newNozzleMax !== unquoteExtra(rawExtra.nozzle_temp_max)) dirtyExtras.nozzle_temp_max = newNozzleMax;
        if (newBedMax !== unquoteExtra(rawExtra.bed_temp_max)) dirtyExtras.bed_temp_max = newBedMax;
        // Slicer profile (single-select choice; "+ Add new…" sentinel routes
        // typed value through slicerNewInput and queues silent registration).
        let newSlicerProfile = '';
        if (slicerSelect) {
            newSlicerProfile = slicerSelect.value === '__new__'
                ? (slicerNewInput ? slicerNewInput.value.trim() : '')
                : slicerSelect.value;
        }
        if (newSlicerProfile !== currentSlicerProfile) dirtyExtras.slicer_profile = newSlicerProfile;
        if (slicerSelect && slicerSelect.value === '__new__' && newSlicerProfile && !slicerChoices.includes(newSlicerProfile)) {
            slicerPendingNew = newSlicerProfile;
        }
        // Group 66.6: the chips' own reading, so an untouched old value is no change.
        const prevAttrsArr = currentAttributes.slice();
        if (JSON.stringify(attrsArr) !== JSON.stringify(prevAttrsArr)) {
            dirtyExtras.filament_attributes = attrsArr;
        }

        // Required-field guards in Add mode — Spoolman insists on material.
        if (isCreate && !(val('editfil-material') || '').trim()) {
            showErr('Material is required to create a filament.', 'editfil-tab-basic-btn');
            return;
        }

        const data = {
            name: (val('editfil-name') || '').trim() || null,
            material: (val('editfil-material') || '').trim() || null,
            vendor_id: vendorId,
            color_hex: colorHex,
            multi_color_hexes: multiColorHexes,
            multi_color_direction: multiDirection,
            spool_weight: numOrNull('editfil-spool-weight'),
            density: numOrNull('editfil-density'),
            diameter: numOrNull('editfil-diameter'),
            weight: numOrNull('editfil-weight'),
            price: numOrNull('editfil-price'),
            external_id: (val('editfil-external-id') || '').trim(),
            settings_extruder_temp: intOrNull('editfil-nozzle'),
            settings_bed_temp: intOrNull('editfil-bed'),
            comment: val('editfil-comment') || '',
        };

        let payload;
        if (isCreate) {
            // Full payload on create — no dirty-diff (there's nothing to diff against).
            const cleanExtras = {};
            for (const [k, v] of Object.entries(dirtyExtras)) {
                if (k === 'filament_attributes') cleanExtras[k] = JSON.stringify(v);
                else if (v !== '' && v != null) cleanExtras[k] = `"${String(v)}"`;
            }
            payload = { ...data };
            // Group 66.7 (the grounding's C15): a new filament inherits its vendor's weight;
            // the box shows it (a picked vendor draws it), and the create leaves it out.
            if (emptyField && emptyField.inherited()) delete payload.spool_weight;
            if (Object.keys(cleanExtras).length > 0) payload.extra = cleanExtras;
        } else {
            const same = (a, b) => {
                if (a == null && (b == null || b === '')) return true;
                if (b == null && (a == null || a === '')) return true;
                return String(a) === String(b);
            };
            const changed = {};
            if (!same(data.name, fil.name)) changed.name = data.name;
            if (!same(data.material, fil.material)) changed.material = data.material;
            const oldVendorId = fil.vendor && fil.vendor.id != null ? fil.vendor.id : null;
            if (pendingNewVendorName == null && !same(data.vendor_id, oldVendorId)) {
                changed.vendor_id = data.vendor_id;
            }
            // Color-field tri-state (Spoolman's invariants, verified 2026-04-23
            // against live 0.23.1 schema):
            //   - color_hex SET, multi_color_hexes EMPTY, multi_color_direction EMPTY → single
            //   - color_hex EMPTY, multi_color_hexes SET, multi_color_direction SET → multi
            //   - mixing the two columns triggers HTTP 422 ("Cannot specify both…",
            //     "Single-color filament must not have direction set",
            //     "Multi-color filament must have direction set").
            //
            // Strategy: figure out which mode we're emitting, then send a body
            // that's internally consistent. When transitioning out of multi
            // mode we also have to actively CLEAR the dangling multi fields
            // (Spoolman keeps stale values otherwise, which makes the next
            // single-color save fail validation on the merged state).
            const oldHex = (fil.color_hex || '').replace(/^#/, '').toLowerCase();
            const newHex = (data.color_hex || '').toLowerCase();
            const oldMulti = String(fil.multi_color_hexes || '')
                .split(',').map(h => h.replace(/^#/, '').trim().toLowerCase())
                .filter(Boolean).join(',');
            const newMulti = String(data.multi_color_hexes || '').toLowerCase();
            const oldDir = String(fil.multi_color_direction || '').toLowerCase();
            const newDir = data.multi_color_direction || 'longitudinal';
            const emittingMulti = newMulti.length > 0;
            const wasMulti = oldMulti.length > 0;

            if (emittingMulti) {
                // Multi mode. Hexes + direction always travel together (any
                // change to either forces both into the body, since Spoolman
                // validates: "Multi-color filament must have direction set").
                // Never send color_hex in this branch — Spoolman: "Cannot
                // specify both color_hex and multi_color_hexes".
                if (oldMulti !== newMulti || oldDir !== newDir) {
                    changed.multi_color_hexes = data.multi_color_hexes;
                    changed.multi_color_direction = newDir;
                }
            } else {
                // Single-color (or no-color) mode. Emit color_hex if changed.
                if (oldHex !== newHex) changed.color_hex = data.color_hex;
                // Going multi → single: clear the dangling multi fields so
                // Spoolman's merged state becomes a valid single-color row.
                // Without this clear, the NEXT save would hit "Single-color
                // filament must not have multi_color_direction set" because
                // the stale direction value still lives in the DB.
                if (wasMulti) changed.multi_color_hexes = '';
                if (oldDir) changed.multi_color_direction = null;
            }
            // Group 66.7: the box is sent only when the person changed it (their typing,
            // Use Vendor, an Import panel Apply, an own value emptied: null). A weight it
            // only inherits (the vendor's) was written as the filament's own at EVERY Save,
            // whatever was edited; and a filament storing 0 with no vendor weight showed an
            // empty box, so every Save wrote null over the 0.
            const wtByPerson = !emptyField || emptyField.isTouched();
            if (wtByPerson && !same(data.spool_weight, fil.spool_weight)) {
                changed.spool_weight = data.spool_weight;
            }
            if (!same(data.density, fil.density)) changed.density = data.density;
            if (!same(data.diameter, fil.diameter)) changed.diameter = data.diameter;
            if (!same(data.weight, fil.weight)) changed.weight = data.weight;
            if (!same(data.price, fil.price)) changed.price = data.price;
            if (!same(data.external_id, fil.external_id)) changed.external_id = data.external_id;
            if (!same(data.settings_extruder_temp, fil.settings_extruder_temp))
                changed.settings_extruder_temp = data.settings_extruder_temp;
            if (!same(data.settings_bed_temp, fil.settings_bed_temp))
                changed.settings_bed_temp = data.settings_bed_temp;
            if (!same(data.comment, fil.comment)) changed.comment = data.comment;

            if (Object.keys(dirtyExtras).length > 0) {
                const mergedExtra = { ...(fil.extra || {}) };
                // Group 66.9 review (listeners S2): the label status and the swatch's are
                // written by their own doors (the 🏷️ Backlog, Mark Printed, a label scan, a
                // merge's reprint marks), and this window has no box for either: its copy,
                // read at the open, is never sent back (update_filament keeps a key left
                // out). Sent, it undid a mark made while the window was open.
                delete mergedExtra.needs_label_print;
                delete mergedExtra.sample_printed;
                for (const [k, v] of Object.entries(dirtyExtras)) {
                    if (k === 'filament_attributes') {
                        mergedExtra[k] = JSON.stringify(v);
                    } else if (v === '' || v == null) {
                        // 23.4 — send the delete-sentinel so the backend
                        // CLEARS the key (it writes the value that clears that
                        // field type). A client-side `delete` was lost: the
                        // backend re-merges against the live record, so an
                        // omitted key means "keep" and blanking silently no-op'd.
                        mergedExtra[k] = window.FCC_DELETE_EXTRA;
                    } else {
                        mergedExtra[k] = `"${String(v)}"`;
                    }
                }
                // Group 66.6, the mend: an old record's attribute text goes back with
                // every extra this Save sends (the copy above; update_filament merges the
                // stored extras in too), and Spoolman 0.27 refuses the whole write for
                // it. So it goes as the list the chips show, the shape the wizard's Edit
                // Spool Save already writes. Outside dirtyExtras on purpose: the tags
                // didn't change, so no label is flagged for a reprint.
                if (storedAttrsNotAList && !('filament_attributes' in dirtyExtras)) {
                    mergedExtra.filament_attributes = JSON.stringify(attrsArr);
                }
                changed.extra = mergedExtra;
            }
            payload = changed;
            if (Object.keys(payload).length === 0 && !pendingNewVendorName) {
                showToast('No changes to save.', 'info');
                session.closeUnasked();   // Group 66.8: Save closes without the question
                return;
            }
        }

        saveBtn.disabled = true;
        // Review round 1 of Group 66 (R2-02): the window stays while its Save is on its way
        // (the close guard below reads this): Cancel, ✕ or a click outside asked "Close
        // without saving?", and the edit landed after Close Anyway had closed the window.
        session.saving = true;
        try {
            // Register newly-typed filament_attribute tags with Spoolman's schema
            // so future modals show them in the dropdown. Fire-and-forget;
            // we don't want a schema-update failure to block the main save.
            attrPendingNew.forEach(tag => {
                fetch('/api/external/fields/add_choice', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ entity_type: 'filament', key: 'filament_attributes', new_choice: tag }),
                }).catch(() => {});
            });
            attrPendingNew = [];
            if (slicerPendingNew) {
                fetch('/api/external/fields/add_choice', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ entity_type: 'filament', key: 'slicer_profile', new_choice: slicerPendingNew }),
                }).catch(() => {});
                slicerPendingNew = null;
            }

            // Group 66.1: a name another vendor has is refused by the server (409, with the
            // vendor it names): Save uses that vendor, and its toast says so.
            let usedExisting = null;
            let madeVendor = null;     // review round 2 of Group 66 (Q1-04): said in the toast
            if (pendingNewVendorName) {
                const vr = await fetch('/api/vendors', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ name: pendingNewVendorName }),
                });
                const vd = await vr.json();
                if (vd && vd.success && vd.vendor && vd.vendor.id != null) {
                    payload.vendor_id = Number(vd.vendor.id);
                    madeVendor = vd.vendor;
                } else if (vr.status === 409 && vd && vd.existing && vd.existing.id != null) {
                    usedExisting = vd.existing;
                    payload.vendor_id = Number(vd.existing.id);
                    if (!isCreate && fil.vendor && String(fil.vendor.id) === String(vd.existing.id)) {
                        delete payload.vendor_id;
                        if (Object.keys(payload).length === 0) {
                            showToast(`No changes to save: ${vd.existing.name} (#${vd.existing.id}) is this filament's manufacturer already.`, 'info', 4000);
                            session.closeUnasked();
                            return;
                        }
                    }
                } else {
                    // The review of Group 67 (B1, B6): the server's words name the manufacturer and
                    // say why (it read "Couldn't create vendor "X": Couldn't create manufacturer "X": …"),
                    // and a create whose answer was lost says FCC couldn't tell.
                    showErr((vd && vd.msg) || `Couldn't create manufacturer "${pendingNewVendorName}".`, 'editfil-tab-basic-btn');
                    return;
                }
            }

            const url = isCreate ? '/api/create_filament' : '/api/update_filament';
            const body = isCreate ? { data: payload } : { id: fil.id, data: payload };
            const r = await fetch(url, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
            });
            const d = await r.json();
            if (d && d.success) {
                const newId = (d.filament && d.filament.id) || (isCreate ? '?' : fil.id);
                const done = isCreate ? `Filament #${newId} created` : `Filament #${fil.id} updated`;
                if (usedExisting) {
                    showToast(`${done}; used the existing manufacturer ${usedExisting.name} (#${usedExisting.id}).`, 'success', 7000);
                } else if (madeVendor) {
                    showToast(`${done}; made the new manufacturer ${madeVendor.name || pendingNewVendorName} (#${madeVendor.id}).`, 'success', 7000);
                } else {
                    showToast(`${done}.`, 'success');
                }
                // A field the edit cleared that Spoolman still holds (2026-10-21).
                if (d.warning) showToast(d.warning, 'warning', 7000);
                if (window.refreshFilamentSpools) window.refreshFilamentSpools();
                if (isCreate && window.fetchLocations) window.fetchLocations();
                session.closeUnasked();   // Group 66.8: Save closes without the question
                // 23.3 — if this edit changed a field that PRINTS on the filament
                // swatch label, the physical sample is now stale. Nudge a reprint
                // (only when the label was previously CONFIRMED). Uses payload/
                // dirtyExtras (the change set) + rawExtra (the prior label state).
                if (!isCreate) {
                    const dispName = (payload && payload.name) || fil.name || `Filament #${fil.id}`;
                    _maybePromptLabelReprint(fil.id, dispName, payload, dirtyExtras, rawExtra);
                }
            } else {
                // The review of Group 67 (B1, B4): an answer FCC lost may have landed, and its
                // words say so, never "failed".
                showErr(d && d.may_have_saved && d.msg ? d.msg
                    : `${isCreate ? 'Create' : 'Update'} failed: ${d && d.msg ? d.msg : 'unknown'}`);
            }
        } catch (e) {
            console.error(e);
            showErr(isCreate
                ? window.fccNoAnswer('the filament was created', 'Search for it before you press Save again.', e)
                : window.fccNoAnswer('your changes were saved', 'Press Save again: it sends them again.', e));
        } finally {
            session.saving = false;
            saveBtn.disabled = false;
        }
    };

    // --- Ask before closing unsaved, every way out (Group 66.8) ---
    // The baseline is what every box holds now, filled and before the window shows; the
    // late reads go through codeSet. The window's hide.bs.modal guard (below,
    // _editfilSession) asks while the form differs from it, for Cancel, ✕, a click
    // outside and Escape alike: Escape reaches Bootstrap's own keydown listener, which
    // hides the window. The Escape-only guard this replaces asked for Escape alone, and
    // stepped aside while a list was drawn, which a vendor saved from inside the window
    // left drawn: its next Escape closed the changed form unasked. A list's own Escape
    // closes only the list (its box stops the key), so Bootstrap never hears it.
    baseline = readForm();
    _editfilSession = session;

    bsModal.show();
};

// --- EDIT FILAMENT ASKS BEFORE IT CLOSES UNSAVED (Group 66.8) ---
// One guard on the window's hide.bs.modal, which every close goes through. It is on the
// document and reads the event's target, so the vendor editor (a sibling window drawn
// over Edit Filament) never counts. _editfilSession is the open Edit Filament's
// (_editfilOpenModal sets it at each open; a late hidden.bs.modal of an earlier close
// never clears a newer one). A close it lets through: a form unchanged since it opened,
// or one of its own closes that ask nothing (Save, Close Anyway: session.closing).
let _editfilSession = null;
document.addEventListener('hide.bs.modal', (e) => {
    if (!e.target || e.target.id !== 'editFilamentModal') return;
    const s = _editfilSession;
    if (s && s.saving && !s.closing) {
        // Its Save is on its way: the window stays, and closes itself once the Save lands.
        e.preventDefault();
        showToast('This filament is saving: the window closes once it is saved.', 'warning', 7000);
        return;
    }
    if (!s || s.closing || !s.isDirty()) return;
    e.preventDefault();
    // Its question's Close Anyway closes through the session, so it never asks again.
    _editfilShowEscapeConfirm({ hide: () => s.closeUnasked() });
});

// "Close without saving?" for Edit Filament. Group 62.8: a mountOverlay; it was drawn
// inside the window (position:absolute) with a document key listener and a Tab trap of
// its own. Its window is its host, Tab stays inside it (trapTab), Escape keeps editing,
// and the keyboard starts on Keep Editing, the safe answer. The page's own rules
// (scripts.html) answer its keys: a person's Enter presses the focused button, a scan's
// Enter presses nothing (the scan goes to the scan path and the question stays for a
// person, Group 61), and a Space inside a scan presses nothing.
// Group 66.8: it asks on every way out now (the window's hide.bs.modal guard above), so a
// click can open it with its answers under the pointer:
//   - Close Anyway loses the edits, so it takes no mouse click until a double click has
//     passed (62.3, window.armedClick); a keyboard's click, Enter and Escape never wait.
//   - Both answers close the question with the pointer over the window (and Close
//     Anyway the window, over the one under it), so each shields the next press: the
//     second press of a double click reaches nothing behind (window.fccShieldNextPress).
//   - While it is up it holds scans (window.fccHoldScans): a scan said nothing and acted
//     behind it (a Prusament QR opened the wizard under it). A bare CMD:CANCEL keeps
//     editing; any other scan is refused, said on its own line.
const _editfilShowEscapeConfirm = (bsModal) => {
    const modalEl = document.getElementById('editFilamentModal');
    if (!modalEl) return;
    // One at a time: a mashed Escape doesn't stack them.
    if (window.getOverlay && window.getOverlay('editfil-esc-confirm')) return;
    let handle = null;
    let release = null;
    // Where the keyboard was (review round 1 of Group 66, R2-04): keeping on editing gives it
    // back there; it was left on the page, and the next keys typed went nowhere.
    const returnTo = document.activeElement;
    const cleanup = () => {
        if (release) { release(); release = null; }
        if (!handle) return;
        const h = handle;
        handle = null;
        h.cleanup();
    };
    const keep = () => {
        cleanup();
        if (returnTo && returnTo !== document.body && returnTo.isConnected && modalEl.contains(returnTo)
                && modalEl.classList.contains('show')) {
            try { returnTo.focus({ preventScroll: true }); } catch (_) { /* gone */ }
        }
    };
    const shield = () => { if (window.fccShieldNextPress) window.fccShieldNextPress(); };
    handle = window.mountOverlay({
        id: 'editfil-esc-confirm',
        tier: 'standard',
        host: modalEl,
        initialFocus: '#editfil-esc-no',
        onEscape: keep,
        content: `
            <div style="position:relative; background:#1e1e1e; color:#fff; border:2px solid #ff8800; border-radius:8px; padding:20px 24px;
                        max-width:min(26.25rem, calc(100vw - 16px)); box-sizing:border-box; text-align:center;">
                ${window.fccCornerHelpHtml ? window.fccCornerHelpHtml('editfil-esc-confirm') : ''}
                <div style="font-size:1.1em; font-weight:bold; margin-bottom:8px; padding:0 2rem;">Close without saving?</div>
                <div style="color:#ffc; margin-bottom:14px;">You have unsaved changes to this filament. Leave anyway?</div>
                <div style="display:flex; gap:10px; justify-content:center; flex-wrap:wrap;">
                    <button type="button" id="editfil-esc-yes" class="btn btn-danger btn-sm" style="min-width:120px;">Close Anyway</button>
                    <button type="button" id="editfil-esc-no" class="btn btn-secondary btn-sm" style="min-width:120px;">Keep Editing</button>
                </div>
                <div id="editfil-esc-flash" role="alert"
                     style="color:#ffc107; font-size:var(--fcc-fs-small); margin-top:10px;"></div>
            </div>`,
    });
    const ov = handle.element;
    const flash = (msg) => { const f = ov.querySelector('#editfil-esc-flash'); if (f) f.textContent = msg; };
    const arm = window.armedClick || ((fn) => fn);
    const armMs = window.questionArmMs ? window.questionArmMs() : 0;
    ov.querySelector('#editfil-esc-no').onclick = () => { keep(); shield(); };
    ov.querySelector('#editfil-esc-yes').onclick = arm(() => { cleanup(); shield(); bsModal.hide(); }, armMs);
    if (window.fccHoldScans) {
        release = window.fccHoldScans({
            title: 'Close without saving?',
            element: ov,
            hint: 'Answer the question on screen first: Keep Editing, or Close Anyway',
            cancel: () => keep(),
            flash,
        });
    }
};

// 23.3 — Filament label-invalidation reprint nudge.
//
// WHICH fields print on the swatch label (and thus go stale when edited) was
// read directly from the current P-touch template `Spoolman Filament Lables.lbx`
// (the visible PLACED fields are Color/RGB, Brand, Type, Color-name — temps and
// density are in the DB connection but NOT placed, so they don't invalidate the
// swatch). Mapped back to editable filament fields:
//   color_hex / multi_color_hexes / multi_color_direction → the swatch + RGB text
//   name / extra.original_color                           → the "Color" name text
//   vendor_id                                             → Brand
//   material / extra.filament_attributes                  → Type (get_smart_type)
// (Derek 2026-06-29: filament label reprints on color/RGB, Name, Vendor,
// Material, Type. Spool-label propagation is a separate, deferred scope.)
const _LABEL_BEARING_NATIVE = {
    name: 'Name',
    material: 'Material',
    vendor_id: 'Vendor',
    color_hex: 'Color',
    multi_color_hexes: 'Color',
    multi_color_direction: 'Color',
};
const _LABEL_BEARING_EXTRA = {
    original_color: 'Color name',
    filament_attributes: 'Type',
};

const _maybePromptLabelReprint = (filId, displayName, changed, dirtyExtras, rawExtra) => {
    const has = (o, k) => !!o && Object.prototype.hasOwnProperty.call(o, k);

    // --- Spool labels (LIGHT, no prompt): Brand/Type/Color-NAME also print on
    // the spool labels of this filament's physical spools, so those go stale
    // when changed. Hex/RGB are NOT on the spool label, so a hex-only change is
    // excluded. Flag the filament's spools' needs_label_print so the 🏷️ Backlog
    // lists them (Derek: a heads-up is enough; the spool window has no label
    // badge, only the filament window does).
    const spoolLabelChanged = has(changed, 'name') || has(changed, 'material')
        || has(changed, 'vendor_id') || has(dirtyExtras, 'original_color')
        || has(dirtyExtras, 'filament_attributes');
    if (spoolLabelChanged) {
        // Group 67.2: what it couldn't do is said (7 s), not dropped: a list FCC
        // couldn't read, a spool it couldn't mark, an answer that never came. The
        // labels would otherwise read as current with nothing to say they aren't.
        const say = (msg, type, ms) => { if (window.showToast) window.showToast(msg, type, ms); };
        fetch(`/api/filament/${encodeURIComponent(filId)}/flag_spool_labels`, { method: 'POST' })
            .then(r => r.json().catch(() => null))
            .then(d => {
                if (!d || !d.success) {
                    say((d && d.msg) || `Filament #${filId} was saved, but FCC couldn't mark its spools' labels `
                        + "for a reprint.", 'warning', 7000);
                    return;
                }
                if (Array.isArray(d.flagged) && d.flagged.length) {
                    say(`Marked ${d.flagged.length} spool label(s) out of date.`, 'info', 4000);
                }
                // The review of Group 67 (A5): each spool's own words (the route's), and a mark
                // whose answer was lost may have landed, so it says FCC couldn't tell. An older
                // FCC's answer, with no words, keeps the old ones.
                const groups = new Map();
                (Array.isArray(d.errors) ? d.errors : []).filter(e => e && e.id != null).forEach((e) => {
                    const unsure = e.may_have_saved === true;
                    const words = String(e.words || 'Spoolman refused the change.').trim();
                    const key = `${unsure ? 1 : 0}|${words}`;
                    if (!groups.has(key)) groups.set(key, { unsure, words, ids: [] });
                    groups.get(key).ids.push('#' + e.id);
                });
                groups.forEach(({ unsure, words, ids }) => {
                    say(unsure
                        ? `FCC couldn't tell whether ${ids.join(', ')} ${ids.length === 1 ? 'was' : 'were'} marked as `
                          + `needing a new label: ${words}`
                        : `Couldn't mark ${ids.join(', ')} as needing a new label: ${words}`, 'warning', 7000);
                });
            })
            .catch(() => say(`Filament #${filId} was saved, but FCC didn't answer when it marked its spools' `
                + 'labels for a reprint.', 'warning', 7000));
    }

    // --- Filament swatch label (HEAVY prompt): the physical sample the user
    // paints from (the printed RGB is a slicer reference). Push when a printed
    // sample/label exists that's now stale — keyed off EITHER
    // needs_label_print===false (confirmed) OR sample_printed===true (a physical
    // swatch exists), so older/imported records whose needs_label_print drifted
    // still get the nudge.
    if (typeof window.mountOverlay !== 'function') return;
    const priorLabel = unquoteExtra(rawExtra && rawExtra.needs_label_print);
    const wasConfirmed = priorLabel === false || priorLabel === 'false' || priorLabel === 'False';
    const priorSample = unquoteExtra(rawExtra && rawExtra.sample_printed);
    // Mirror the fil-detail-sample badge's truthy parse for consistency.
    const hasSample = priorSample === true || priorSample === 'true' || priorSample === 'True'
        || priorSample === 1 || priorSample === '1';
    if (!wasConfirmed && !hasSample) return;
    // A bare multi_color_direction clear is the save handler's DEFENSIVE
    // single-color cleanup (changed.multi_color_direction = null when a stale
    // native direction lingers), NOT a real color edit. Only count it when an
    // actual hex change co-occurs — otherwise editing just a comment on such a
    // record would falsely claim "you changed Color".
    const dirOnly = has(changed, 'multi_color_direction')
        && !has(changed, 'color_hex') && !has(changed, 'multi_color_hexes');
    const labels = new Set();
    for (const k of Object.keys(_LABEL_BEARING_NATIVE)) {
        if (k === 'multi_color_direction' && dirOnly) continue;
        if (has(changed, k)) labels.add(_LABEL_BEARING_NATIVE[k]);
    }
    for (const k of Object.keys(_LABEL_BEARING_EXTRA)) {
        if (has(dirtyExtras, k)) labels.add(_LABEL_BEARING_EXTRA[k]);
    }
    if (labels.size === 0) return;
    _showLabelReprintPrompt(filId, displayName, [...labels]);
};

const _showLabelReprintPrompt = (filId, displayName, changedLabels) => {
    // Load order guarantees window.escHtml is defined (inv_core.js loads first),
    // but keep the fallback a true escaper so a future defer/module change can't
    // silently un-escape a user-controlled filament name.
    const esc = window.escHtml || ((s) => String(s == null ? '' : s)
        .replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
    const name = displayName || `Filament #${filId}`;
    const changedTxt = changedLabels.join(', ');
    const panel = document.createElement('div');
    panel.style.cssText = 'background:#1e1e1e; color:#fff; border:2px solid #ffc107; '
        + 'border-radius:10px; padding:22px 26px; max-width:28.75rem; text-align:center; '
        + 'box-shadow:0 8px 32px rgba(0,0,0,0.6);';
    panel.innerHTML = `
        <div style="font-size:2em; line-height:1; margin-bottom:6px;">🏷️</div>
        <div style="font-size:1.15em; font-weight:bold; margin-bottom:8px;">Printed label is now out of date</div>
        <div style="color:#ccc; margin-bottom:18px; line-height:1.45;">
            You changed <span style="color:#ffc107; font-weight:bold;">${esc(changedTxt)}</span> on
            <span style="color:#fff; font-weight:bold;">${esc(name)}</span>.
            The printed swatch label no longer matches — reprint it and replace the sample.
        </div>
        <div style="display:flex; gap:10px; justify-content:center;">
            <button type="button" id="fcc-label-reprint-yes" class="btn btn-warning fw-bold">🖨️ Add to print queue</button>
            <button type="button" id="fcc-label-reprint-no" class="btn btn-outline-secondary">Later</button>
        </div>
    `;
    const handle = window.mountOverlay({
        id: 'fcc-label-reprint-prompt',
        content: panel,
        tier: 'standard',
        initialFocus: '#fcc-label-reprint-yes',
    });
    const yes = panel.querySelector('#fcc-label-reprint-yes');
    const no = panel.querySelector('#fcc-label-reprint-no');
    if (yes) yes.addEventListener('click', () => {
        // addToQueue both raises needs_label_print (surfaces the staleness in the
        // 🏷️ Backlog and the filament window's badge) AND queues the label for the
        // P-touch batch.
        const queued = (typeof window.addToQueue === 'function')
            ? window.addToQueue({ id: filId, type: 'filament', display: `Filament #${filId}` })
            : false;
        if (window.showToast) {
            window.showToast(
                queued
                    ? `Queued label reprint for filament #${filId}`
                    : `Filament #${filId} is already in the print queue`,
                queued ? 'success' : 'info', 4000);
        }
        handle.cleanup();
    });
    if (no) no.addEventListener('click', () => handle.cleanup());
};

// 23.3 — exposed so the wizard's edit_spool path (which can also edit
// label-bearing filament fields) can reuse the exact same confirmation/field
// logic + mountOverlay prompt rather than re-implementing it.
window._maybePromptLabelReprint = _maybePromptLabelReprint;

window.openEditFilamentForm = (fil) => {
    if (!fil || !fil.id) { showToast('Missing filament data', 'error'); return; }
    _editfilOpenModal(fil);
};

window.openAddFilamentForm = () => {
    _editfilOpenModal(null);
};

// A label scanned with the keyboard in one of Edit Filament's or Edit Manufacturer's boxes
// goes on as a scan and the box keeps its text (Group 73's review: it was typed in, and
// Save sent "AcmeID:57", or 20057 g for an empty spool of 200). A box that takes a web
// address keeps one (a manufacturer's website is never a spool's QR); the three weights are
// weight boxes (fcc-weight-box), which have the capture of their own. Nor does a scan's type-ahead
// change a list there. Installed once at load (inv_core.js is loaded before this file).
(function () {
    if (typeof window.installFieldScanCapture !== 'function') return;
    const takesLinks = (el) => el.type === 'url' || el.id === 'editfil-external-query';
    window.installFieldScanCapture({
        labels: true,
        match: (el) => !!el && (el.tagName === 'TEXTAREA'
                || (el.tagName === 'INPUT' && ['text', 'number', 'url'].includes(el.type)))
            && !!el.closest && !!el.closest('#editFilamentModal, #vendorEditModal')
            && !el.classList.contains('fcc-weight-box'),
        keep: (text, el) => takesLinks(el)
            && !(window.fccIsLabel && window.fccIsLabel(text) && !/^https?:/i.test(text))
            && !(el.id === 'vendoredit-website' && /prusament\.com\/spool\//i.test(text)),
    });
    if (window.fccGuardDropdowns) window.fccGuardDropdowns(document.getElementById('editFilamentModal'), {
        'editfil-color-direction': 'Color Direction', 'editfil-slicer-profile': 'Slicer Profile',
        'editfil-external-source': 'Source', 'editfil-external-results': 'The list of what was found',
    });
})();


// ----------------------------------------------------------------------
// Buried delete UI (gear-icon dropdown → a two-step question).
// No nested Swal per CLAUDE.md project conventions.
// ----------------------------------------------------------------------

// Group 62.8: the delete question is a mountOverlay. It was a div drawn inside its
// window (position:absolute, z-index 1100), with Escape handlers of its own, Bootstrap's
// keyboard suspended while it showed, and data-fcc-cover for the Enter rule. Mounted on
// the page under its old id (#fcc-spool-delete-overlay / #fcc-filament-delete-overlay),
// so its words and its two steps are what they were: its window is its host (it goes
// when the window closes), Tab stays inside it (trapTab), Escape is its Cancel, and the
// keyboard starts on Cancel at step 1 and in the typed box at step 2. Step 2 mounts on
// the same id, which takes step 1 down.
let _deleteBoxCapture = false;
const _renderDeleteOverlay = ({ overlayId, hostId, title, body, requireText, confirmLabel, onConfirm }) => {
    const inputId = `${overlayId}-input`;
    const errId = `${overlayId}-err`;
    // A scan typed into the typed box goes to the scan path, the box keeping what it
    // held (installFieldScanCapture's `labels`: a whole FCC label, or digits faster than
    // a person types): a spool's own digits-only label, scanned there, matched the id and
    // its Enter pressed Delete forever. Installed once, for both boxes.
    if (!_deleteBoxCapture && window.installFieldScanCapture) {
        _deleteBoxCapture = true;
        window.installFieldScanCapture({
            match: (el) => el.tagName === 'INPUT' && /^fcc-(spool|filament)-delete-overlay-input$/.test(el.id || ''),
            isScanPayload: () => true,
            labels: true,
        });
    }
    let handle = null;
    const close = () => {
        if (!handle) return;
        const h = handle;
        handle = null;
        h.cleanup();
    };
    const content = `
        <div class="fcc-delete-panel" role="alertdialog" aria-modal="true" aria-label="Delete"
             style="position:relative; background:#1e1e1e; color:#fff; border:2px solid #dc3545; border-radius:8px; padding:24px min(28px, 4vw);
                    width:min(34rem, calc(100vw - 16px)); box-sizing:border-box; display:flex; flex-direction:column;
                    align-items:center; gap:14px; text-align:center;">
            ${window.fccCornerHelpHtml ? window.fccCornerHelpHtml(overlayId) : ''}
            <div style="font-size:1.3em; font-weight:bold; color:#ff8888; padding:0 2rem;">${title}</div>
            <div style="color:#ddd; font-size:0.95em;">${body}</div>
            ${requireText ? `
                <div style="display:flex; flex-direction:column; gap:6px; align-items:center;">
                    <label for="${inputId}" style="color:#ccc; font-size:var(--fcc-fs-small);">
                        Type <code style="color:#ffaa55;">${requireText}</code> to confirm:
                    </label>
                    <input id="${inputId}" type="text" autocomplete="off"
                        style="font-family:monospace; padding:6px 10px; width:min(15rem, 70vw); text-align:center; border:1px solid #555; border-radius:4px; background:#222; color:#fff;" />
                    <div id="${errId}" role="alert" style="color:#ff6b6b; font-size:var(--fcc-fs-small); min-height:1em;"></div>
                </div>
            ` : ''}
            <div style="display:flex; gap:10px; margin-top:6px; flex-wrap:wrap; justify-content:center;">
                <button type="button" class="btn btn-danger fw-bold" data-fcc-delete-confirm style="min-width:140px;">${confirmLabel}</button>
                <button type="button" class="btn btn-secondary" data-fcc-delete-cancel style="min-width:120px;">Cancel</button>
            </div>
        </div>`;
    handle = window.mountOverlay({
        id: overlayId,
        content,
        tier: 'standard',
        host: document.getElementById(hostId) || undefined,
        initialFocus: requireText ? `#${inputId}` : '[data-fcc-delete-cancel]',
        onEscape: close,
    });
    const ov = handle.element;
    const cancelBtn = ov.querySelector('[data-fcc-delete-cancel]');
    const confirmBtn = ov.querySelector('[data-fcc-delete-confirm]');
    const input = requireText ? ov.querySelector(`#${inputId}`) : null;
    const errEl = requireText ? ov.querySelector(`#${errId}`) : null;
    cancelBtn.addEventListener('click', close);
    let refusedAt = 0;
    confirmBtn.addEventListener('click', async (e) => {
        // A pointer's press under 700 ms after a refusal is the second press of a double
        // click, no retry (the second review of Group 62: a fast refusal re-enabled the
        // button before it, and it sent a second DELETE, the reason unread). A keyboard's
        // press (detail 0) goes at once.
        if (refusedAt && e && e.detail !== 0
            && Date.now() - refusedAt < (window.questionArmMs ? window.questionArmMs() : 700)) return;
        if (requireText) {
            if ((input.value || '').trim() !== requireText) {
                if (errEl) errEl.textContent = `Doesn't match — type ${requireText} exactly.`;
                input.focus();
                input.select();
                return;
            }
        }
        // The last refusal's words go while it tries again.
        if (errEl) errEl.textContent = '';
        confirmBtn.disabled = true;
        cancelBtn.disabled = true;
        // onConfirm is responsible for closing the question on completion. Step 1's
        // re-renders it as step 2, on the same id, which takes step 1 down.
        const out = await onConfirm();
        // A refused delete (the review of Group 62): the question says why on itself, since
        // its toast is drawn under it, and its buttons answer again, the keyboard on Cancel
        // while the question is on top (a window over it keeps it: the second review).
        // It used to stay up with both greyed out, and only Escape got out.
        if (out && out.error) {
            if (errEl) errEl.textContent = out.error;
            confirmBtn.disabled = false;
            cancelBtn.disabled = false;
            refusedAt = Date.now();
            if (ov.isConnected && (!window.isTopOverlay || window.isTopOverlay(ov))
                && !(window.fccShortcutsUp && window.fccShortcutsUp())) cancelBtn.focus();
        }
    });
    if (input) {
        // Enter in the typed box never presses Delete forever (the review of Group 62): a
        // spool's digits-only label from a scanner slower than the capture's digit rule (a
        // key every 40 ms), or a two-digit one, stayed in the box, keys typed into a box
        // never reach the scan buffer, so its Enter read as a person's, and the id matched.
        // A person presses Delete forever: a click, or Tab and then Enter on it. Their Enter
        // here says so.
        input.addEventListener('keydown', (e) => {
            if (e.key !== 'Enter') return;
            if (window.enterIsAScan && window.enterIsAScan()) return;   // the scan's
            e.preventDefault();
            if (!errEl) return;
            errEl.textContent = (input.value || '').trim() === requireText
                ? 'To delete it, press Delete forever.'
                : `Doesn't match — type ${requireText} exactly.`;
        });
    }
    return handle;
};

const _showDeleteSpoolFlow = (spoolId) => {
    if (!spoolId) return;
    // Step 1 — broad warning, no type-to-confirm.
    _renderDeleteOverlay({
        overlayId: 'fcc-spool-delete-overlay', hostId: 'spoolModal',
        title: '⚠️ Delete this spool?',
        body: `${_nameShown('spool', spoolId, `This deletes #${spoolId} for good.`)} There is no Undo.`,
        requireText: null,
        confirmLabel: 'Continue →',
        onConfirm: async () => {
            // Step 2 — type-the-id confirmation.
            _renderDeleteOverlay({
                overlayId: 'fcc-spool-delete-overlay', hostId: 'spoolModal',
                title: '🗑️ Final confirmation',
                body: _nameShown('spool', spoolId, `Type the spool's number to delete #${spoolId} for good.`),
                requireText: String(spoolId),
                confirmLabel: 'Delete forever',
                // A refusal comes back as { error }, said on the question (and in a
                // toast, read once the question is gone).
                onConfirm: async () => {
                    try {
                        const r = await fetch(`/api/spool/${spoolId}`, { method: 'DELETE' });
                        const j = await r.json();       // an error page: the catch below
                        if (!r.ok || !j.success) {
                            const err = `Delete failed: ${(j && j.error) || `HTTP ${r.status}`}`;
                            showToast(err, 'error', 7000);
                            return { error: err };
                        }
                        showToast(`Spool #${spoolId} deleted`, 'success', 4000);
                        if (typeof modals !== 'undefined' && modals.spoolModal) modals.spoolModal.hide();
                        document.dispatchEvent(new CustomEvent('inventory:sync-pulse'));
                    } catch (e) {
                        console.error(e);
                        const err = window.fccNoAnswer(`#${spoolId} was deleted`, 'Close this and look for it before you try again.', e);
                        showToast(err, 'error', 7000);
                        return { error: err };
                    }
                    return null;
                },
            });
        },
    });
};

// Group 11.2 — Merge duplicate filaments. Routes the user through a
// target-picker → preview-and-confirm flow, then POSTs to the merge
// endpoint that re-parents all child spools and deletes the source.
// Routed through window.mountOverlay() per project convention so it
// composes correctly with the filament details modal underneath.
const _showMergeFilamentFlow = async (sourceFilamentId) => {
    const srcId = String(sourceFilamentId || '').trim();
    if (!srcId) return;
    const filamentModalEl = document.getElementById('filamentModal');

    // Fetch the full filament list + the source's own details up front. Two
    // round-trips because the list endpoint doesn't return nested vendor
    // labels in the same shape as filament_details, and we want the source
    // label in the picker / confirm prompt to read identically to what the
    // user sees on the details modal title.
    // Group 67.2: a question that can't show its count doesn't open (C5). A spool
    // list FCC couldn't read used to count 0, and a filament list it couldn't
    // read said "No other filaments exist to merge into.".
    let allFilaments = null;
    let srcSpoolCount = null;
    const [filRes, spoolRes] = await Promise.all([
        fetch('/api/filaments').then(r => r.json().catch(() => null).then(j => (r.ok ? j : null)), () => null),
        window.fccCountFilamentSpools(srcId),
    ]);
    if (filRes && filRes.success === true && Array.isArray(filRes.filaments)) allFilaments = filRes.filaments;
    if (spoolRes) srcSpoolCount = spoolRes.count;
    if (allFilaments === null) {
        showToast("Couldn't read the filament list, so nothing was merged. Try again in a moment.", 'error', 7000);
        return;
    }
    if (srcSpoolCount === null) {
        showToast(`Couldn't count #${srcId}'s spools, so nothing was merged. Try again in a moment.`, 'error', 7000);
        return;
    }

    const fmtFilament = (f) => {
        const id = f && f.id != null ? `#${f.id}` : '#?';
        const brand = (f && (f.vendor && f.vendor.name)) || 'Generic';
        const mat = (f && f.material) || '?';
        const name = (f && f.name) || '';
        return `${id} — ${brand} ${mat}${name ? ' ' + name : ''}`;
    };

    const srcFilament = allFilaments.find(f => String(f.id) === srcId);
    const srcLabel = srcFilament ? fmtFilament(srcFilament) : `#${srcId}`;

    // Eligible targets = everything except the source itself. Sort by id
    // descending so the most recently created filaments (the more likely
    // "canonical" version of a duplicate pair) bubble to the top.
    const targets = allFilaments
        .filter(f => String(f.id) !== srcId)
        .sort((a, b) => (b.id || 0) - (a.id || 0));

    if (!targets.length) {
        showToast('No other filaments exist to merge into.', 'warning', 5000);
        return;
    }

    // Group 71.2: a brand, a material and a name are Spoolman's free text: escaped where they
    // go into the HTML, here and in the question. The label itself stays as it is, for the
    // toast and for the text a pick puts in the box.
    const esc = window.escHtml;
    const datalistOpts = targets.map(f => {
        // <option value="#42 — Hatchbox PLA Galaxy Black"> — datalist matches
        // against the visible value, so the prefix #id makes id-search fast.
        return `<option value="${esc(fmtFilament(f))}"></option>`;
    }).join('');

    const inputId = 'fcc-merge-target-input';
    const errId = 'fcc-merge-target-err';
    const datalistId = 'fcc-merge-target-list';
    const continueBtnId = 'fcc-merge-continue';
    const cancelBtnId = 'fcc-merge-cancel';

    const pickerHtml = `
        <div style="position:relative; background:#222; color:#fff; border:1px solid #555; border-radius:8px;
                    padding:20px 22px; min-width:min(26.25rem,94vw); max-width:35rem;
                    box-shadow:0 8px 32px rgba(0,0,0,0.55);">
            ${window.fccCornerHelpHtml ? window.fccCornerHelpHtml('fcc-merge-filament-overlay', 'window') : ''}
            <h5 style="margin:0 0 8px; color:#5dd0ff; padding-right:2rem;">🔗 Merge filament</h5>
            <div style="color:#ccc; font-size:0.9em; margin-bottom:12px;">
                Moves every spool of <strong>${esc(srcLabel)}</strong>
                (<strong>${srcSpoolCount}</strong> spool${srcSpoolCount === 1 ? '' : 's'},
                archived ones too) to another filament, then deletes this one.
            </div>
            <label for="${inputId}" style="display:block; font-size:0.85em; color:#aaa; margin-bottom:4px;">
                The filament to keep (type a brand, a material or a name, or its number):
            </label>
            <input id="${inputId}" type="text" list="${datalistId}" autocomplete="off"
                placeholder="e.g. #42 or Hatchbox PLA"
                style="width:100%; padding:8px 10px; background:#111; color:#fff;
                       border:1px solid #555; border-radius:4px; font-family:monospace;" />
            <datalist id="${datalistId}">${datalistOpts}</datalist>
            <div id="${errId}" style="color:#ff5555; font-size:0.85em; min-height:1.1em; margin-top:6px;"></div>
            <div style="display:flex; gap:10px; justify-content:flex-end; margin-top:14px;">
                <button id="${cancelBtnId}" class="btn btn-secondary" style="min-width:110px;">Cancel</button>
                <button id="${continueBtnId}" class="btn btn-primary fw-bold" style="min-width:140px;">Continue →</button>
            </div>
        </div>
    `;

    const handle = window.mountOverlay({
        id: 'fcc-merge-filament-overlay',
        content: pickerHtml,
        tier: 'standard',
        host: filamentModalEl,
        initialFocus: `#${inputId}`,
        // Datalist <select> dropdowns sometimes get pointer-events trapped by
        // the host modal; occlude them so the picker stays interactive.
        occlude: ['.fcc-offcanvas-search'],
    });

    const input = handle.panel.querySelector(`#${inputId}`);
    const errEl = handle.panel.querySelector(`#${errId}`);
    const continueBtn = handle.panel.querySelector(`#${continueBtnId}`);
    const cancelBtn = handle.panel.querySelector(`#${cancelBtnId}`);

    const resolveTarget = () => {
        const raw = (input.value || '').trim();
        if (!raw) return null;
        // Allow direct "#42" or "42" entry
        const idMatch = raw.match(/^#?(\d+)\b/);
        if (idMatch) {
            const idNum = parseInt(idMatch[1], 10);
            return targets.find(f => f.id === idNum) || null;
        }
        // Otherwise match against the exact rendered label (the datalist
        // option the user picked).
        return targets.find(f => fmtFilament(f) === raw) || null;
    };

    cancelBtn.addEventListener('click', () => handle.cleanup());
    continueBtn.addEventListener('click', () => {
        const own = (input.value || '').trim().match(/^#?(\d+)\b/);
        const tgt = resolveTarget();
        if (!tgt) {
            errEl.textContent = own && own[1] === String(srcId) ? 'That is this same filament: pick another.'
                : 'Pick a filament from the list, or type its number, like #42.';
            input.focus();
            return;
        }
        _showMergeConfirmStep(srcId, srcLabel, tgt, srcSpoolCount, filamentModalEl);
        handle.cleanup();
    });
    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            continueBtn.click();
        }
    });
};

// Step 2 of the merge flow — type-CONFIRM gate + actual POST. Split out so
// the picker overlay can fully cleanup before the confirm overlay mounts
// (no nested overlays, no state held across steps).
// Group 67.5: "spool #4", "spools #4 and #5", or "12 spools" (logic._undo_names' rule:
// past three, a count).
const _mergeSpoolNames = (ids) => {
    if (ids.length > 3) return `${ids.length} spools`;
    const named = ids.map((i) => `#${i}`);
    const list = named.length <= 1 ? named.join('')
        : `${named.slice(0, -1).join(', ')} and ${named[named.length - 1]}`;
    return `${named.length === 1 ? 'spool' : 'spools'} ${list}`;
};

// Group 67.5: a merge that stopped part-way (the server answers the spools it moved,
// `reparented_spool_ids`, and those it couldn't, `spool_errors`, each with its words)
// says which and why, and that Merge again moves the rest: the source filament is kept,
// so a second Merge lists only the spools still on it. It said "Merge failed: Some
// spools could not be re-parented; source filament left in place."
const _mergeStoppedWords = (srcId, tgtId, moved, left) => {
    const why = [...new Set(left.map((e) => String((e && e.error) || '').trim().replace(/\.$/, ''))
        .filter(Boolean))];
    const whyWords = why.length === 1 ? ` (${why[0]})`
        : why.length ? ` (${why[0]}, and other reasons: the Activity Log has each)` : '';
    const leftNames = _mergeSpoolNames(left.map((e) => e && e.spool_id));
    return (moved.length
        ? `Merge stopped part-way: moved ${_mergeSpoolNames(moved)} to filament #${tgtId}, but couldn't move `
          + `${leftNames}${whyWords}. Filament #${srcId} is kept: Merge again moves the rest.`
        : `Merge stopped: couldn't move ${leftNames}${whyWords}, so nothing was moved. Filament #${srcId} `
          + 'is kept: Merge again to try again.');
};

const _showMergeConfirmStep = (srcId, srcLabel, target, spoolCount, hostModalEl) => {
    const tgtLabel = (() => {
        const id = `#${target.id}`;
        const brand = (target.vendor && target.vendor.name) || 'Generic';
        const mat = target.material || '?';
        const name = target.name || '';
        return `${id} — ${brand} ${mat}${name ? ' ' + name : ''}`;
    })();
    const srcHtml = window.escHtml(srcLabel);

    const confirmInputId = 'fcc-merge-confirm-input';
    const errId = 'fcc-merge-confirm-err';
    const cancelBtnId = 'fcc-merge-confirm-cancel';
    const goBtnId = 'fcc-merge-confirm-go';

    const html = `
        <div style="position:relative; background:#222; color:#fff; border:1px solid #ff9955; border-radius:8px;
                    padding:20px 22px; min-width:min(26.25rem,94vw); max-width:35rem;
                    box-shadow:0 8px 32px rgba(0,0,0,0.55);">
            ${window.fccCornerHelpHtml ? window.fccCornerHelpHtml('fcc-merge-confirm-overlay') : ''}
            <h5 style="margin:0 0 8px; color:#ffaa55; padding-right:2rem;">⚠️ Confirm merge</h5>
            <div style="color:#ddd; font-size:0.92em; margin-bottom:10px;">
                <strong>${spoolCount}</strong> spool${spoolCount === 1 ? '' : 's'}
                (including archived) will move from
                <div style="margin:6px 0;">
                    <span style="color:#ff8866;">${srcHtml}</span><br>
                    <span style="color:#aaa;">→</span>
                    <span style="color:#88ffaa;">${window.escHtml(tgtLabel)}</span>
                </div>
                Then <strong>${srcHtml}</strong> will be <strong>permanently deleted</strong>.
                This cannot be undone.
            </div>
            <label for="${confirmInputId}" style="display:block; font-size:0.85em; color:#aaa; margin-bottom:4px;">
                Type <code style="color:#ffaa55;">MERGE</code> to confirm:
            </label>
            <input id="${confirmInputId}" type="text" autocomplete="off"
                style="width:100%; padding:8px 10px; background:#111; color:#fff;
                       border:1px solid #555; border-radius:4px;
                       font-family:monospace; text-align:center;" />
            <div id="${errId}" role="alert" style="color:#ff5555; font-size:0.85em; min-height:1.1em; margin-top:6px;"></div>
            <div style="display:flex; gap:10px; justify-content:flex-end; margin-top:14px;">
                <button id="${cancelBtnId}" class="btn btn-secondary" style="min-width:110px;">Cancel</button>
                <button id="${goBtnId}" class="btn btn-danger fw-bold" style="min-width:160px;">Merge forever</button>
            </div>
        </div>
    `;

    const handle = window.mountOverlay({
        id: 'fcc-merge-confirm-overlay',
        content: html,
        tier: 'confirm',
        host: hostModalEl,
        initialFocus: `#${confirmInputId}`,
    });

    const input = handle.panel.querySelector(`#${confirmInputId}`);
    const errEl = handle.panel.querySelector(`#${errId}`);
    const goBtn = handle.panel.querySelector(`#${goBtnId}`);
    const cancelBtn = handle.panel.querySelector(`#${cancelBtnId}`);

    cancelBtn.addEventListener('click', () => handle.cleanup());
    // A refused merge says why on the question (the second review of Group 62, as the delete
    // question's: its toast is drawn under this confirm-tier window), its buttons answer
    // again, the keyboard on Cancel while it is on top, and Merge forever takes no pointer
    // press for 700 ms (a double click's second press sent a second merge).
    let refusedAt = 0;
    const refused = (err, whole) => {
        errEl.textContent = whole ? err : `Merge failed: ${err}`;
        goBtn.disabled = false;
        cancelBtn.disabled = false;
        refusedAt = Date.now();
        const ov = handle.element;
        if (ov && ov.isConnected && (!window.isTopOverlay || window.isTopOverlay(ov))
            && !(window.fccShortcutsUp && window.fccShortcutsUp())) cancelBtn.focus();
    };
    goBtn.addEventListener('click', async (e) => {
        if (refusedAt && e && e.detail !== 0
            && Date.now() - refusedAt < (window.questionArmMs ? window.questionArmMs() : 700)) return;
        if ((input.value || '').trim() !== 'MERGE') {
            errEl.textContent = "Type MERGE exactly to confirm.";
            input.focus();
            input.select();
            return;
        }
        errEl.textContent = '';
        goBtn.disabled = true;
        cancelBtn.disabled = true;
        try {
            const r = await fetch(`/api/filament/${srcId}/merge_into/${target.id}`, {
                method: 'POST',
            });
            const j = await r.json();       // an error page: the catch below
            if (!r.ok || !j.success) {
                const left = Array.isArray(j && j.spool_errors) ? j.spool_errors : [];
                if (left.length) {
                    const moved = Array.isArray(j.reparented_spool_ids) ? j.reparented_spool_ids : [];
                    const words = _mergeStoppedWords(srcId, target.id, moved, left);
                    showToast(words, moved.length ? 'warning' : 'error', 7000);
                    refused(words, true);
                    return;
                }
                const err = (j && j.error) || `HTTP ${r.status}`;
                showToast(`Merge failed: ${err}`, 'error', 7000);
                refused(err);
                return;
            }
            const n = (j.reparented_spool_ids || []).length;
            showToast(
                `Merged ${srcLabel} → ${tgtLabel} (${n} spool${n === 1 ? '' : 's'} moved)`,
                'success', 4000,
            );
            handle.cleanup();
            if (typeof modals !== 'undefined' && modals.filamentModal) modals.filamentModal.hide();
            document.dispatchEvent(new CustomEvent('inventory:sync-pulse'));
        } catch (err) {
            console.error(err);
            const words = window.fccNoAnswer('they were merged', `Close this and look for filament #${srcId} before you try again.`, err);
            showToast(words, 'error', 7000);
            refused(words, true);
        }
    });
    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            goBtn.click();
        }
    });
};

// Group 67.2 (C4): how many of a filament's spools are archived, in the words
// the Delete question puts after its count: "3 spools, 2 of them archived".
const _archivedWords = (count, archived) => {
    if (!archived) return '';
    if (count === 1) return ', archived';
    return archived === count ? `, all of them archived` : `, ${archived} of them archived`;
};

const _showDeleteFilamentFlow = (filamentId, childSpoolCount, archivedCount = 0) => {
    if (!filamentId) return;
    const archivedNote = _archivedWords(childSpoolCount, archivedCount);
    const cascadeNote = childSpoolCount > 0
        ? `<div style="color:#ffaa55; font-weight:bold;">⚠️ This filament has ${childSpoolCount} spool${childSpoolCount === 1 ? '' : 's'}${archivedNote}. Deleting it will also permanently delete ${childSpoolCount === 1 ? 'that spool' : 'all of them'}.</div>`
        : '';
    _renderDeleteOverlay({
        overlayId: 'fcc-filament-delete-overlay', hostId: 'filamentModal',
        title: '⚠️ Delete this filament?',
        body: `${cascadeNote}<div style="margin-top:8px;">${_nameShown('filament', filamentId, `This deletes filament #${filamentId} for good.`)} There is no Undo.</div>`,
        requireText: null,
        confirmLabel: 'Continue →',
        onConfirm: async () => {
            const requireText = childSpoolCount > 0 ? 'CONFIRM' : String(filamentId);
            _renderDeleteOverlay({
                overlayId: 'fcc-filament-delete-overlay', hostId: 'filamentModal',
                title: '🗑️ Final confirmation',
                body: childSpoolCount > 0
                    ? `${_nameShown('filament', filamentId, `This deletes filament #${filamentId}`)} and its <strong>${childSpoolCount}</strong> spool${childSpoolCount === 1 ? '' : 's'}${archivedCount ? ` (${archivedCount === childSpoolCount ? (childSpoolCount === 1 ? 'archived' : 'all archived') : `${archivedCount} archived`})` : ''}.`
                    : _nameShown('filament', filamentId, `Type the filament's number to delete #${filamentId} for good.`),
                requireText,
                confirmLabel: 'Delete forever',
                // A refusal comes back as { error }, said on the question (and in a
                // toast, read once the question is gone).
                onConfirm: async () => {
                    try {
                        const r = await fetch(`/api/filament/${filamentId}`, { method: 'DELETE' });
                        const j = await r.json();       // an error page: the catch below
                        if (!r.ok || !j.success) {
                            const err = `Delete failed: ${(j && j.error) || `HTTP ${r.status}`}`;
                            showToast(err, 'error', 7000);
                            return { error: err };
                        }
                        const cascade = (j.deleted_spool_ids || []).length;
                        const msg = cascade > 0
                            ? `Filament #${filamentId} deleted, and its ${cascade} spool${cascade === 1 ? '' : 's'}`
                            : `Filament #${filamentId} deleted`;
                        showToast(msg, 'success', 4000);
                        if (typeof modals !== 'undefined' && modals.filamentModal) modals.filamentModal.hide();
                        document.dispatchEvent(new CustomEvent('inventory:sync-pulse'));
                    } catch (e) {
                        console.error(e);
                        const err = window.fccNoAnswer(`filament #${filamentId} was deleted`,
                            'Close this and look for it before you try again.', e);
                        showToast(err, 'error', 7000);
                        return { error: err };
                    }
                    return null;
                },
            });
        },
    });
};

document.addEventListener('DOMContentLoaded', () => {
    const spoolDel = document.getElementById('btn-spool-delete');
    if (spoolDel) {
        spoolDel.addEventListener('click', () => {
            const sid = (document.getElementById('detail-id') || {}).innerText;
            if (sid) _showDeleteSpoolFlow(sid);
        });
    }
    const filMerge = document.getElementById('btn-fil-merge');
    if (filMerge) {
        filMerge.addEventListener('click', () => {
            const fidEl = document.getElementById('fil-detail-id');
            const fid = fidEl ? (fidEl.innerText || '').trim() : '';
            if (!fid) return;
            _showMergeFilamentFlow(fid);
        });
    }
    // Group 66.9: the manufacturer editor's 🔗 Merge….
    const vendorMerge = document.getElementById('vendoredit-merge');
    if (vendorMerge) vendorMerge.addEventListener('click', () => _vendorMergePress());
    const filDel = document.getElementById('btn-fil-delete');
    if (filDel) {
        filDel.addEventListener('click', async () => {
            const fidEl = document.getElementById('fil-detail-id');
            const fid = fidEl ? (fidEl.innerText || '').trim() : '';
            if (!fid) return;
            // Get the truthful child-spool count (including archived) so
            // the cascade prompt reflects what the backend will actually
            // delete — not what the "show archived" toggle is currently
            // showing. Group 67.2 (C5): with no count the question doesn't
            // open. A failed read counted 0, so the warning lost its "will
            // also delete N spools" line and the last step asked for the
            // filament's number instead of CONFIRM; the badge's number it fell
            // back to was the toggle's, archived spools left out.
            const counted = await window.fccCountFilamentSpools(fid);
            if (!counted) {
                showToast(`Couldn't count #${fid}'s spools, so nothing was deleted. Try again in a moment.`, 'error', 7000);
                return;
            }
            _showDeleteFilamentFlow(fid, counted.count, counted.archived);
        });
    }
    // Escape-to-close on the windows, which ship with `data-bs-keyboard="false"`.
    // The delete question on them is a mountOverlay (Group 62.8): it answers its
    // own Escape first (mountOverlay's, on the document) and goes when its window
    // closes (its host), so while it is up the window leaves Escape alone.
    ['spoolModal', 'filamentModal'].forEach((mid) => {
        const m = document.getElementById(mid);
        if (!m) return;
        const overlayId = mid === 'spoolModal' ? 'fcc-spool-delete-overlay' : 'fcc-filament-delete-overlay';
        m.addEventListener('keydown', (e) => {
            if (e.key !== 'Escape') return;
            if (window.getOverlay && window.getOverlay(overlayId)) return;   // the question's own
            if (typeof bootstrap !== 'undefined' && bootstrap.Modal) {
                const inst = bootstrap.Modal.getInstance(m);
                if (inst) inst.hide();
            }
        });
    });
});


// ============================================================================
// Group 6.2 — Vendor / Manufacturer Edit Modal V1
// ============================================================================
// Two entry points: pencil next to fil-detail-vendor (Filament Details modal),
// pencil next to editfil-vendor-info (Edit Filament modal — stacks over).
// V1 fields: name (native), comment (native, labeled "Notes"), website (extra).
//
// Save uses PATCH /api/vendors/<id> which calls update_vendor_or_raise — the
// activity log + toast contract is honored on both success and rejection.
// On success we dispatch a `vendor:updated` CustomEvent so any open Filament
// Details / Edit Filament modal can refresh the vendor name/info pill without
// a full re-fetch path.

// Open in create-mode: vendoredit-id stays empty so vendorEditSave POSTs
// instead of PATCHes, and vendor:created is dispatched on success. Callers
// pass an optional prefill object: { name?, website?, comment? }.
window.openVendorCreateModal = (prefill) => {
    const errEl = document.getElementById('vendoredit-error');
    if (errEl) { errEl.classList.add('d-none'); errEl.innerText = ''; }
    // Group 66.9: a merge that left the editor unable to show the kept one turned Save off.
    const saveOn = document.getElementById('vendoredit-save');
    if (saveOn && !_vendorSaveInFlight) saveOn.disabled = false;
    document.getElementById('vendoredit-id').value = '';
    _vendorEditLastFill = null;
    _vendorEditHeldOn = null;
    _vendorEditHeld = false;
    _vendorDroppedWord = null;
    const p = prefill || {};
    document.getElementById('vendoredit-name').value = p.name || '';
    document.getElementById('vendoredit-website').value = p.website || '';
    document.getElementById('vendoredit-empty-weight').value = '';
    document.getElementById('vendoredit-external-id').value = '';
    document.getElementById('vendoredit-comment').value = p.comment || '';
    const titleEl = document.getElementById('vendorEditModalLabel');
    if (titleEl) titleEl.innerText = '➕ Add Manufacturer';
    const regEl = document.getElementById('vendoredit-registered');
    if (regEl) regEl.innerText = '';
    // Group 66.9: a manufacturer not made yet has nothing to merge.
    _vendorMergeUi(null);

    const modalEl = document.getElementById('vendorEditModal');
    if (typeof bootstrap !== 'undefined' && bootstrap.Modal) {
        bootstrap.Modal.getOrCreateInstance(modalEl).show();
    }
    // Focus the name field so a one-tap name + Enter shortcut works.
    setTimeout(() => {
        const n = document.getElementById('vendoredit-name');
        if (n) n.focus();
    }, 100);
};

// The editor's boxes filled from a manufacturer's record, raw as Spoolman sends it
// (Group 66.9: the open's read, and the kept one's record a merge answered).
const _vendorEditFill = (v) => {
    document.getElementById('vendoredit-id').value = String(v.id);
    document.getElementById('vendoredit-name').value = v.name || '';
    document.getElementById('vendoredit-comment').value = v.comment || '';
    document.getElementById('vendoredit-external-id').value = v.external_id || '';
    // empty_spool_weight is a number on the wire; render the raw value
    // so the user sees the same string they'll be editing. Empty/null
    // → empty input (the user can clear it back to null on save).
    const wt = v.empty_spool_weight;
    document.getElementById('vendoredit-empty-weight').value =
        (wt == null || wt === '') ? '' : String(wt);
    const ex = v.extra || {};
    // Website is stored as `extra.website`. Spoolman serves text-type
    // extras as JSON-encoded strings (`'"https://..."'`); strip the
    // wrapping quotes for the UI input. unquoteExtra is module-scoped.
    const site = (typeof unquoteExtra === 'function') ? unquoteExtra(ex.website) : (ex.website || '');
    document.getElementById('vendoredit-website').value = site || '';
    // Read-only "member since" footer — Spoolman exposes `registered`
    // as an ISO timestamp; show only the date portion. Skipped if the
    // payload is missing it (Spoolman versions before 0.20).
    const regEl = document.getElementById('vendoredit-registered');
    if (regEl) regEl.innerText = v.registered ? `Registered ${String(v.registered).slice(0, 10)}` : '';
    _vendorEditLastFill = _vendorEditBoxes();
    _vendorEditHeldOn = null;
    _vendorEditHeld = false;
    _vendorEditSiteSent = false;
};
// (An open and a fill keep _vendorEditWaitFor: its words go when the reads are over.)

window.openVendorEditModal = (vendorId) => {
    const vid = vendorId == null ? '' : String(vendorId).trim();
    if (!vid) {
        showToast('No manufacturer to edit.', 'warning', 4000);
        return;
    }
    const titleEl = document.getElementById('vendorEditModalLabel');
    if (titleEl) titleEl.innerText = '✏️ Edit Manufacturer';
    const errEl = document.getElementById('vendoredit-error');
    if (errEl) { errEl.classList.add('d-none'); errEl.innerText = ''; }
    // Group 66.9: a merge that left the editor unable to show the kept one turned Save off.
    const saveOn = document.getElementById('vendoredit-save');
    if (saveOn && !_vendorSaveInFlight) saveOn.disabled = false;
    document.getElementById('vendoredit-id').value = vid;
    _vendorEditLastFill = null;
    _vendorEditHeldOn = null;
    _vendorEditHeld = false;
    _vendorDroppedWord = null;
    _vendorEditSiteSent = false;
    document.getElementById('vendoredit-name').value = '';
    document.getElementById('vendoredit-website').value = '';
    document.getElementById('vendoredit-empty-weight').value = '';
    document.getElementById('vendoredit-external-id').value = '';
    document.getElementById('vendoredit-comment').value = '';
    const regEl = document.getElementById('vendoredit-registered');
    if (regEl) regEl.innerText = '';
    _vendorMergeUi(null);

    fetch('/api/vendors')
        .then(r => r.json())
        .then(d => {
            if (!d || !d.success) throw new Error(d && d.msg ? d.msg : 'Vendor lookup failed');
            const v = (d.vendors || []).find(x => String(x.id) === vid);
            if (!v) throw new Error(`Vendor #${vid} not found.`);
            // Another open asked meanwhile: this one draws nothing.
            if (document.getElementById('vendoredit-id').value !== vid) return;
            _vendorEditFill(v);
            // Group 66.9: 🔗 Merge… for an existing manufacturer, and the note under its
            // name when another one has the same name.
            _vendorMergeUi(vid);

            const modalEl = document.getElementById('vendorEditModal');
            if (typeof bootstrap !== 'undefined' && bootstrap.Modal) {
                const inst = bootstrap.Modal.getOrCreateInstance(modalEl);
                inst.show();
            }
        })
        .catch(e => {
            showToast(`Failed to open manufacturer: ${e.message || e}`, 'error', 7000);
        });
};

// --- Group 66.9: MERGE MANUFACTURERS from the editor ---
// The five boxes as the editor filled them, so 🔗 Merge… can refuse while the person has
// changed one (a merge shows the editor again, which would lose the change).
let _vendorEditFilled = null;
const _vendorEditBoxes = () => ['vendoredit-name', 'vendoredit-website', 'vendoredit-empty-weight',
    'vendoredit-external-id', 'vendoredit-comment'].map((id) => {
    const el = document.getElementById(id);
    return el ? String(el.value) : '';
}).join('\u0001');
let _vendorTwinSeq = 0;

// The editor's merge pieces for manufacturer `vid` ('' or null: create mode, none):
// 🔗 Merge… shown, the boxes noted as filled, and the same-name note read in the
// background (merge_options' twins). A read that fails, or lands after the editor moved on,
// draws nothing: no claim either way.
// The five boxes as the editor last filled them from a record, kept through a hold (Group
// 66.9 review round 4, R4P5 / R4P6): what a later record, or the news that FCC couldn't
// read one, is judged against. Null before a fill and in create mode.
let _vendorEditLastFill = null;
// Whether a Save since the last fill sent a website. Its answer may have been lost (it may
// have landed), so a box emptied after it still clears, though the fill showed it empty.
let _vendorEditSiteSent = false;
// The record a hold was given (its boxes, as _vendorBoxesFor reads them), so the
// vendor:updated a merge sends after its vendor:merged leaves that hold's own words: it is
// the same news (review round 4: "was merged with #35 while this window had unsaved
// changes" became "changed while this window was open" at once). Null for a hold with no
// record, and once a fill or a release ends the hold.
let _vendorEditHeldOn = null;
// Whether Save is held off (a hold, or a merge FCC couldn't show): the editor's own Save
// leaves it off when it ends (review round 5, R5P1: its `finally` turned Save back on
// under a hold set while it was out, over the boxes from before a merge's carry).
let _vendorEditHeld = false;
// The last word of the shown manufacturer that came while the editor's own Save was out,
// {vid, v}: weighed once a Save that failed ends (R5P1: it was dropped).
let _vendorDroppedWord = null;
// The manufacturer the editor's Save said FCC was still reading (review round 6, R6P3):
// its words go once those reads are over.
let _vendorEditWaitFor = null;
// The boxes as a fill from record `v` would leave them: each value set on a copy of its box
// and read back, so what a box changes on the way in (a website's spaces, a CR LF in the
// notes) compares as the box shows it (review round 5, R5P7: a record the editor showed
// never matched, and it said the manufacturer had changed).
const _vendorBoxesFor = (v) => {
    const ex = (v && v.extra) || {};
    const site = (typeof unquoteExtra === 'function') ? unquoteExtra(ex.website) : (ex.website || '');
    const wt = v ? v.empty_spool_weight : null;
    const vals = {
        'vendoredit-name': (v && v.name) || '',
        'vendoredit-website': site || '',
        'vendoredit-empty-weight': (wt == null || wt === '') ? '' : String(wt),
        'vendoredit-external-id': (v && v.external_id) || '',
        'vendoredit-comment': (v && v.comment) || '',
    };
    return ['vendoredit-name', 'vendoredit-website', 'vendoredit-empty-weight',
        'vendoredit-external-id', 'vendoredit-comment'].map((id) => {
        const el = document.getElementById(id);
        if (!el) return String(vals[id]);
        const copy = el.cloneNode(false);
        copy.value = String(vals[id]);
        return String(copy.value);
    }).join('\u0001');
};

// `filled`: the boxes to count as filled (a hold lifted keeps the person's typing as a
// change); else the boxes as they are.
const _vendorMergeUi = (vid, filled) => {
    const btn = document.getElementById('vendoredit-merge');
    const note = document.getElementById('vendoredit-twin-note');
    const seq = ++_vendorTwinSeq;
    if (note) { note.textContent = ''; note.classList.add('d-none'); }
    if (!vid) {
        _vendorEditFilled = null;
        if (btn) btn.classList.add('d-none');
        return;
    }
    _vendorEditFilled = filled != null ? filled : _vendorEditBoxes();
    if (btn) btn.classList.remove('d-none');
    if (!note || typeof window.fetchT !== 'function') return;
    window.fetchT(`/api/vendors/${encodeURIComponent(vid)}/merge_options`, { cache: 'no-store' }, 20000)
        .then((r) => r.json())
        .then((d) => {
            if (seq !== _vendorTwinSeq) return;
            if (document.getElementById('vendoredit-id').value !== String(vid)) return;
            if (!d || d.success !== true || !Array.isArray(d.twins) || !d.twins.length) return;
            const words = d.twins.map((t) => {
                const n = Number(t.filaments) || 0;
                const name = String(t.name || '').split(/\s+/).filter(Boolean).join(' ');
                return `${name} #${t.id} (${n} filament${n === 1 ? '' : 's'})`;
            });
            const list = words.length > 1 ? `${words.slice(0, -1).join(', ')} and ${words[words.length - 1]}` : words[0];
            note.textContent = `⚠️ ${words.length > 1 ? 'Other manufacturers have' : 'Another manufacturer has'} `
                + `this name: ${list}. 🔗 Merge… combines them.`;
            note.classList.remove('d-none');
        })
        .catch(() => { /* a read that failed draws nothing */ });
};

// 🔗 Merge…: refused while a Save is on its way or a box was changed (both said on the
// editor's banner and in a 7 s toast); else the merge window opens over the editor.
const _vendorMergePress = () => {
    const errEl = document.getElementById('vendoredit-error');
    const refuse = (msg) => {
        if (errEl) { errEl.classList.remove('d-none'); errEl.innerText = msg; }
        showToast(msg, 'warning', 7000);
    };
    const vid = (document.getElementById('vendoredit-id') || {}).value || '';
    if (!vid) return;
    if (_vendorSaveInFlight) { refuse('The manufacturer is saving: wait for it, then merge.'); return; }
    if (_vendorEditFilled !== null && _vendorEditBoxes() !== _vendorEditFilled) {
        refuse('Save or Cancel your changes first, then merge: a merge shows this window again.');
        return;
    }
    if (errEl) { errEl.classList.add('d-none'); errEl.innerText = ''; }
    if (typeof window.openVendorMerge !== 'function') return;
    if (window.fccShieldNextPress) window.fccShieldNextPress();
    window.openVendorMerge({ vid, opener: document.getElementById('vendoredit-merge') });
};

// A manufacturer merged away (vendor:merged {from, into, vendor, moved}, inv_vendor_merge.js).
// The one merged is deleted from Spoolman, its filaments moved to the one kept, so nothing
// here may hold its id: the Filament window's Brand names the kept one (the vendor:updated
// sent next reads the window again), an open Edit Filament takes the kept one
// (_editfilSession.onVendorMerged), and the editor, on either of the two, shows the kept one.
document.addEventListener('vendor:merged', (e) => {
    const d = (e && e.detail) || {};
    const gone = d.from != null ? String(d.from) : '';
    const kept = d.into != null ? String(d.into) : '';
    if (!gone || !kept || gone === kept) return;
    const v = d.vendor || null;
    const brandEl = document.getElementById('fil-detail-vendor');
    if (brandEl && brandEl.dataset.vendorId === gone) {
        brandEl.dataset.vendorId = kept;
        if (v && v.name) brandEl.innerText = v.name;
    }
    const editModal = document.getElementById('editFilamentModal');
    if (editModal && editModal.classList.contains('show')
            && _editfilSession && typeof _editfilSession.onVendorMerged === 'function') {
        _editfilSession.onVendorMerged({ from: gone, into: kept, vendor: v });
    }
    const vModal = document.getElementById('vendorEditModal');
    const shown = (document.getElementById('vendoredit-id') || {}).value || '';
    if (vModal && vModal.classList.contains('show') && (shown === gone || shown === kept)) {
        // Filled from the kept one's record the merge answered, never emptied and read
        // again (review round 1, P-S2: a read that failed left every box empty under the
        // kept id, and a Save then wiped the kept one's fields). With no record the editor
        // keeps what it shows, says why, and saves nothing until it is opened again.
        const errEl = document.getElementById('vendoredit-error');
        // A box the person changed since the editor last filled it (review round 4, R4P6:
        // the record was filled over a note typed after the window closed, unasked).
        const changed = _vendorEditLastFill !== null && _vendorEditBoxes() !== _vendorEditLastFill;
        // A merge told from a read a newer word of the kept one overtook (`stale`, no record):
        // that word already set the editor on the kept one (review round 5, R5P2).
        if (d.stale && shown === kept) return;
        // A merge that changed nothing on the kept one: the person's boxes and Save stay as
        // they are (review round 5, R5P8: it held, and the vendor:updated after it let go).
        if (v && String(v.id) === kept && shown === kept && changed && _vendorBoxesFor(v) === _vendorEditLastFill) return;
        if (v && String(v.id) === kept && shown === kept && changed) {
            // On the kept one: the person's boxes stay, and Save would undo the merge's.
            _vendorEditHold(kept, `Manufacturer #${kept} was merged with #${gone} while this window had unsaved `
                + 'changes, so Save is off (it would undo what the merge changed): close it and open it again to edit it.', v);
        } else if (v && String(v.id) === kept) {
            if (errEl) { errEl.classList.add('d-none'); errEl.innerText = ''; }
            const title = document.getElementById('vendorEditModalLabel');
            if (title) title.innerText = '✏️ Edit Manufacturer';
            _vendorEditFill(v);
            _vendorMergeUi(kept);
            // The boxes show the record the merge answered, so a hold before it is over
            // (review round 3, R3P1: Save stayed off with no word why).
            const save = document.getElementById('vendoredit-save');
            if (save && !_vendorSaveInFlight) save.disabled = false;
            // Changes typed for the one merged away go with it, and the editor says so.
            if (shown === gone && changed && errEl) {
                errEl.classList.remove('d-none');
                errEl.innerText = `Your changes were for #${gone}, which was merged into #${kept} and deleted: `
                    + `this window shows #${kept} now.`;
            }
        } else {
            const save = document.getElementById('vendoredit-save');
            if (save) save.disabled = true;
            _vendorMergeUi(null);
            _vendorEditHeld = true;
            if (errEl) {
                errEl.classList.remove('d-none');
                errEl.innerText = d.stale
                    ? `Manufacturer #${gone} was merged into #${kept}: close this window and open #${kept} to edit it.`
                    : `Manufacturer #${gone} was merged into #${kept}, and FCC couldn't read #${kept} `
                      + 'to show it here: close this window and open it again to edit it.';
            }
        }
    }
});

// The editor, shown on a manufacturer another write just changed (Group 66.9 review round 2,
// R2P1: a merge that stopped part-way had copied the merged one's External ID onto the kept
// one, the editor still showed it blank, and its Save cleared it: every box goes out). With
// its boxes as it filled them, it fills them again from the record (and notes them as
// filled); with a box the person changed, or no record to show, it keeps what it shows,
// says why, and saves nothing until it is opened again. Its own Save's answer (a Save on
// its way) is no other write.
// `onRecord`: the record this hold was given, when it has one.
const _vendorEditHold = (vid, why, onRecord) => {
    const save = document.getElementById('vendoredit-save');
    if (save) save.disabled = true;
    _vendorEditHeld = true;
    _vendorEditWaitFor = null;
    _vendorMergeUi(null);
    _vendorEditHeldOn = onRecord ? _vendorBoxesFor(onRecord) : null;
    const errEl = document.getElementById('vendoredit-error');
    if (errEl) { errEl.classList.remove('d-none'); errEl.innerText = why; }
};
const _vendorEditFollow = (vid, v) => {
    if (_vendorSaveInFlight) {
        _vendorDroppedWord = { vid, v };
        return;
    }
    const vModal = document.getElementById('vendorEditModal');
    const shown = (document.getElementById('vendoredit-id') || {}).value || '';
    if (!vModal || !vModal.classList.contains('show') || !shown || shown !== vid) return;
    const boxes = _vendorEditBoxes();
    const untouched = _vendorEditFilled !== null && boxes === _vendorEditFilled;
    const record = v && String(v.id) === vid ? v : null;
    // (A held editor never refills here: a hold notes no boxes as filled.)
    if (record && untouched) {
        _vendorEditFill(record);
        _vendorMergeUi(vid);
        return;
    }
    // Words that claim no more than FCC knows (review rounds 3 and 4, R3P2 / R4P5).
    const changed = _vendorEditLastFill !== null && boxes !== _vendorEditLastFill;
    if (!record) {
        _vendorEditHold(vid, `FCC couldn't read manufacturer #${vid} after a merge was tried, so this window may not `
            + 'show it as it is: close it and open it again to edit it.'
            + (changed ? ' Your changes stay in the boxes until you close it.' : ''));
        return;
    }
    // The record is what the editor last showed: nothing changed it meanwhile. A changed
    // editor keeps the person's boxes and its Save; a held one is let go.
    if (_vendorEditLastFill !== null && _vendorBoxesFor(record) === _vendorEditLastFill) {
        if (_vendorEditFilled === null) _vendorEditRelease(vid);
        return;
    }
    // A hold given this very record already says why (a merge's, then its vendor:updated).
    if (_vendorEditFilled === null && _vendorEditHeldOn !== null && _vendorBoxesFor(record) === _vendorEditHeldOn) return;
    _vendorEditHold(vid, `Manufacturer #${vid} changed while this window was open, so Save is off (it would undo `
        + 'that change): close it and open it again to edit it.', record);
};
// A hold FCC can lift: the record read is what the editor last showed.
const _vendorEditRelease = (vid) => {
    _vendorEditHeldOn = null;
    _vendorEditHeld = false;
    const save = document.getElementById('vendoredit-save');
    if (save && !_vendorSaveInFlight) save.disabled = false;
    const errEl = document.getElementById('vendoredit-error');
    if (errEl) { errEl.classList.add('d-none'); errEl.innerText = ''; }
    _vendorMergeUi(vid, _vendorEditLastFill);
};
// The editor's Save refused while a merge's read of the manufacturer was out (review round
// 5, R5P1), in words that claim no merge (round 6, R6P3: "after the merge" of a refusal that
// merged nothing).
const _vendorWaitWords = (vid) => `FCC is still reading manufacturer #${vid} after a merge was tried, `
    + 'so nothing was saved: press Save again in a moment.';
// Those reads are over: the words go, unless a hold has said something since.
document.addEventListener('vendor:reads-done', (e) => {
    const vid = e && e.detail && e.detail.id != null ? String(e.detail.id) : '';
    if (!vid || _vendorEditWaitFor !== vid) return;
    _vendorEditWaitFor = null;
    const errEl = document.getElementById('vendoredit-error');
    if (errEl && errEl.innerText === _vendorWaitWords(vid)) { errEl.classList.add('d-none'); errEl.innerText = ''; }
});

// A write FCC couldn't read back (inv_vendor_merge.js: a merge with no answer, or one
// that couldn't say whether it copied fields onto the kept one).
document.addEventListener('vendor:unread', (e) => {
    const vid = e && e.detail && e.detail.id != null ? String(e.detail.id) : '';
    if (vid) _vendorEditFollow(vid, null);
});

// One save at a time (Group 50.6): a second press while the first was on its
// way (a double click, or Enter now that it presses the focused Save) created
// the manufacturer twice. The button stays disabled until the answer.
let _vendorSaveInFlight = false;
window.vendorEditSave = () => {
    if (_vendorSaveInFlight) return;
    const vid = document.getElementById('vendoredit-id').value;
    const name = document.getElementById('vendoredit-name').value.trim();
    const website = document.getElementById('vendoredit-website').value.trim();
    const externalId = document.getElementById('vendoredit-external-id').value.trim();
    const emptyWtRaw = document.getElementById('vendoredit-empty-weight').value.trim();
    const comment = document.getElementById('vendoredit-comment').value;
    const errEl = document.getElementById('vendoredit-error');
    const showErr = (msg) => {
        if (errEl) { errEl.classList.remove('d-none'); errEl.innerText = msg; }
        showToast(msg, 'error', 7000);
    };
    // FCC is still reading what a merge did to this manufacturer: the boxes may be from
    // before it, and a Save now would undo it (review round 5, R5P1).
    if (vid && typeof window.vendorMergeReading === 'function' && window.vendorMergeReading(vid)) {
        const wait = _vendorWaitWords(vid);
        if (errEl) { errEl.classList.remove('d-none'); errEl.innerText = wait; }
        _vendorEditWaitFor = vid;
        showToast(wait, 'warning', 7000);
        return;
    }
    // Empty vid is legitimate — that's create mode (openVendorCreateModal).
    // Edit mode never opens with an empty vid (openVendorEditModal rejects),
    // so we don't need to guard against missing-id in this path anymore.
    if (!name) { showErr('Name is required.'); return; }

    // empty_spool_weight is a Spoolman number field. Empty input → null
    // (user is clearing the value). Non-numeric → reject up-front so the
    // user sees a clear message instead of a Spoolman 422.
    let emptyWt = null;
    if (emptyWtRaw !== '') {
        const n = Number(emptyWtRaw);
        if (!Number.isFinite(n) || n < 0) {
            showErr('Empty Spool Weight is a number of grams, 0 or more.');
            return;
        }
        emptyWt = n;
    }

    // Build payload: native fields top-level, website wrapped for the
    // text-type extras contract (JSON_STRING_FIELDS). Backend's
    // sanitize_outbound_data + _merge_extras_with_existing handle the rest.
    // No `vid` means we're in create mode (opened via openVendorCreateModal).
    // POST /api/vendors → returns the new vendor body → dispatch
    // `vendor:created` so listeners (e.g. the wizard's vendor combobox) can
    // refetch the vendor list and auto-select the new entry.
    const isCreate = !vid;

    const data = {
        name: name,
        comment: comment,
        external_id: externalId,
        empty_spool_weight: emptyWt,
    };
    // 23.4 — on EDIT (PATCH) a blanked website sends the delete-sentinel so the
    // backend clears it (a JSON null on Spoolman 0.26+, which drops the key; a
    // JSON empty string on an older one; a left-out key is kept since 0.26).
    // On CREATE there's nothing to clear, so a blank stays an empty string.
    // The clear goes only when the person emptied the box: the last fill showed a website,
    // or a Save since carried one. An untouched blank box sends no website at all.
    const siteFilled = _vendorEditLastFill !== null && _vendorEditLastFill.split('\u0001')[1].trim() !== '';
    if (website) data.extra = { website: `"${website}"` };
    else if (isCreate) data.extra = { website: '' };
    else if (siteFilled || _vendorEditSiteSent) data.extra = { website: window.FCC_DELETE_EXTRA };
    if (website && !isCreate) _vendorEditSiteSent = true;

    const url = isCreate ? '/api/vendors' : `/api/vendors/${encodeURIComponent(vid)}`;
    const method = isCreate ? 'POST' : 'PATCH';
    _vendorSaveInFlight = true;
    _vendorDroppedWord = null;
    let saveFailed = false;
    const saveBtn = document.getElementById('vendoredit-save');
    if (saveBtn) saveBtn.disabled = true;
    fetch(url, {
        method: method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ data }),
    })
        .then(r => r.json().then(j => ({ ok: r.ok, body: j })))
        .catch((e) => {
            throw Object.assign(new Error(isCreate
                ? window.fccNoAnswer(`${name} was added`, 'Press Save again: if it was, FCC says it is there already.', e)
                : window.fccNoAnswer('your changes were saved', 'Press Save again: it sends them again.', e)), { unsure: true });
        })
        .then(({ ok, body }) => {
            if (!ok || !body.success) {
                throw new Error(body && body.msg ? body.msg : 'Spoolman refused it and gave no reason.');
            }
            const v = body.vendor || null;
            if (isCreate) {
                showToast(`Manufacturer created.`, 'success', 4000);
                document.dispatchEvent(new CustomEvent('vendor:created', {
                    detail: { id: v && v.id != null ? String(v.id) : '', vendor: v },
                }));
            } else {
                showToast(`Manufacturer updated.`, 'success', 4000);
                // A field the edit cleared that Spoolman still holds (2026-10-21).
                if (body.warning) showToast(body.warning, 'warning', 7000);
                document.dispatchEvent(new CustomEvent('vendor:updated', {
                    detail: { id: vid, vendor: v },
                }));
            }
            const modalEl = document.getElementById('vendorEditModal');
            if (typeof bootstrap !== 'undefined' && bootstrap.Modal) {
                const inst = bootstrap.Modal.getInstance(modalEl);
                if (inst) inst.hide();
            }
        })
        .catch(e => {
            saveFailed = true;
            const msg = e.message || String(e);
            // A hold set while the Save was out keeps its words: the Save's own failure
            // goes after them (review round 5, R5P1).
            if (_vendorEditHeld && errEl && !errEl.classList.contains('d-none') && errEl.innerText) {
                errEl.innerText = `${errEl.innerText} ${e.unsure ? '' : "The Save didn't go through either: "}${msg}`;
                showToast(msg, 'error', 7000);
            } else {
                showErr(msg);
            }
        })
        .finally(() => {
            _vendorSaveInFlight = false;
            // Save comes back only when nothing held it meanwhile (R5P1).
            if (saveBtn && !_vendorEditHeld) saveBtn.disabled = false;
            // A word of this manufacturer that came while the Save was out, weighed now that a
            // failed Save left the editor open (R5P1: it was dropped).
            const word = _vendorDroppedWord;
            _vendorDroppedWord = null;
            if (saveFailed && word) _vendorEditFollow(word.vid, word.v);
        });
};

// `vendor:updated` listener — refresh visible vendor surfaces.
//   Filament Details modal: brand text on fil-detail-vendor (if its vendorId
//     dataset matches the edited id).
//   Edit Filament modal: vendor combobox name + info-pill tooltip (refetch
//     /api/vendors so the combobox cache is current; the existing
//     refreshVendorBadge closure inside _editfilOpenModal is not reachable
//     from here, so we re-trigger it indirectly by setting the input value).
document.addEventListener('vendor:updated', (e) => {
    const vid = e.detail && e.detail.id;
    if (!vid) return;
    const v = e.detail.vendor;
    _vendorEditFollow(String(vid), v);

    const brandEl = document.getElementById('fil-detail-vendor');
    if (brandEl && brandEl.dataset.vendorId === String(vid) && v) {
        brandEl.innerText = v.name || brandEl.innerText;
        // Group 66.1: the filament window reads its filament again, quietly, so what comes
        // from the vendor (its "↩ vendor" empty weight, the backfill offer) is current.
        const filModal = document.getElementById('filamentModal');
        const fid = (document.getElementById('fil-detail-id') || {}).innerText;
        if (filModal && filModal.classList.contains('show') && fid && typeof openFilamentDetails === 'function') {
            if (typeof state !== 'undefined') { state.lastFilamentInfoHash = null; state.lastFilamentSpoolsHash = null; }
            openFilamentDetails(fid, true);
        }
    }
    _editfilVendorSaved(v);
});

// Group 66.1: a vendor saved or created reaches an open Edit Filament (its session redraws
// what comes from the vendor, as code; _editfilOpenModal sets session.onVendorSaved).
const _editfilVendorSaved = (v) => {
    const editModal = document.getElementById('editFilamentModal');
    if (!v || !editModal || !editModal.classList.contains('show')) return;
    if (_editfilSession && typeof _editfilSession.onVendorSaved === 'function') _editfilSession.onVendorSaved(v);
};
document.addEventListener('vendor:created', (e) => {
    _editfilVendorSaved(e && e.detail ? e.detail.vendor : null);
});


// ============================================================================
// Group 6.1 — External Import Panel for Edit Filament Modal
// ============================================================================
// Reuses the wizard's GET /api/external/search backend (external_parsers.py)
// and window.computeFilamentBackfillDiff (defined in inv_wizard.js — loaded
// alongside this module). Renders a per-field checkbox preview classifying
// each parser-supplied value as silent_fill (current empty) or mismatch
// (would overwrite). Apply Selected writes form values only — the user
// clicks the modal's main Save button to persist.

(() => {
    // Maps from computeFilamentBackfillDiff keys to the matching
    // #editfil-* form input IDs. Keys prefixed `extra.` write into the
    // corresponding extra-field input that the Specs / Advanced tabs
    // expose. Missing keys (not in this map) are silently skipped.
    const FIELD_TO_INPUT_ID = {
        'material': 'editfil-material',
        'diameter': 'editfil-diameter',
        'density': 'editfil-density',
        'weight': 'editfil-weight',
        'spool_weight': 'editfil-spool-weight',
        'settings_extruder_temp': 'editfil-nozzle',
        'settings_bed_temp': 'editfil-bed',
        // 23.1 — color_hex now applies into the primary color-hex input
        // (apply special-cases it to drive the picker via a synthetic input
        // event). product_url/purchase_url ride the existing extra.* branch's
        // target inputs; apply special-cases their VALUE source because the
        // diff derives them from external_link/purchase_link, not extra.*.
        'color_hex': 'editfil-color-hex',
        'extra.product_url': 'editfil-product-url',
        'extra.purchase_url': 'editfil-purchase-url',
        'extra.nozzle_temp_max': 'editfil-nozzle-max',
        'extra.bed_temp_max': 'editfil-bed-max',
    };

    // Display labels for the preview rows. computeFilamentBackfillDiff
    // already supplies these for mismatches; silent fills don't, so we
    // resolve from this table.
    const FIELD_LABEL = {
        'material': 'Material',
        'diameter': 'Diameter (mm)',
        'density': 'Density (g/cm³)',
        'weight': 'Weight (g)',
        'spool_weight': 'Spool weight (g)',
        'settings_extruder_temp': 'Extruder Temp Min (°C)',
        'settings_bed_temp': 'Bed Temp Min (°C)',
        'color_hex': 'Color hex',
        'extra.product_url': 'Product URL',
        'extra.purchase_url': 'Purchase URL',
        'extra.nozzle_temp_max': 'Nozzle Temp Max (°C)',
        'extra.bed_temp_max': 'Bed Temp Max (°C)',
    };

    const ALL_FIELD_KEYS = Object.keys(FIELD_LABEL);

    // Module-scoped stash for the currently-previewed parser template so
    // Apply Selected can read it without re-parsing the JSON string.
    const importState = { template: null, results: [] };

    const $ = (id) => document.getElementById(id);
    const escHtml = (s) => String(s == null ? '' : s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

    const setStatus = (msg) => {
        const el = $('editfil-external-status');
        if (el) el.innerText = msg || '';
    };

    const hidePreview = () => {
        const p = $('editfil-external-preview');
        if (p) p.classList.add('d-none');
        const rows = $('editfil-external-preview-rows');
        if (rows) rows.innerHTML = '';
        importState.template = null;
    };

    window.editfilExternalCancelPreview = hidePreview;

    // 23.2 — Reset the entire Import-from-External panel so each edit starts
    // clean. The Edit/Add-Filament modal reuses one set of inputs across every
    // filament, and importState persists at module scope, so without this the
    // previous edit's typed query, picked source, multi-result list, and
    // previewed template all survive into the NEXT filament's edit — risking
    // "Apply Selected" writing a stale parser's values onto the wrong filament.
    // Called from _editfilOpenModal on every open (idempotent against abnormal
    // closes), mirroring wizardReset discipline. hidePreview() already nulls
    // importState.template + clears the preview rows; this additionally wipes
    // importState.results, the query text, the source select, and the results
    // picker.
    window.editfilExternalReset = () => {
        hidePreview();
        importState.results = [];
        const queryEl = $('editfil-external-query');
        if (queryEl) queryEl.value = '';
        const sourceEl = $('editfil-external-source');
        if (sourceEl) sourceEl.selectedIndex = 0;
        const resultsEl = $('editfil-external-results');
        if (resultsEl) { resultsEl.innerHTML = ''; resultsEl.classList.add('d-none'); }
        setStatus('');
    };

    window.editfilExternalSearch = () => {
        const sourceEl = $('editfil-external-source');
        const queryEl = $('editfil-external-query');
        const resultsEl = $('editfil-external-results');
        if (!sourceEl || !queryEl || !resultsEl) return;
        let source = sourceEl.value;
        let term = (queryEl.value || '').trim();
        if (term.length < 2) { setStatus('Enter at least 2 characters or paste a URL.'); return; }

        // URL auto-detect mirrors wizardSearchExternal (inv_wizard.js:1338).
        // Lets the user paste any supported URL into the same input without
        // needing to switch the source dropdown first.
        if (term.includes('prusament.com/spool/')) {
            sourceEl.value = 'prusament'; source = 'prusament';
        } else if (term.includes('amazon.com') || term.includes('/dp/')) {
            sourceEl.value = 'amazon'; source = 'amazon';
        } else if (term.includes('3dfilamentprofiles.com')) {
            sourceEl.value = '3dfp'; source = '3dfp';
        }

        hidePreview();
        resultsEl.classList.add('d-none');
        resultsEl.innerHTML = '';
        setStatus(`Querying ${source}…`);

        fetch(`/api/external/search?source=${encodeURIComponent(source)}&q=${encodeURIComponent(term)}`)
            .then(r => r.json())
            .then(d => {
                if (!d || !d.success) throw new Error(d && d.msg ? d.msg : 'Search failed');
                const results = d.results || [];
                importState.results = results;
                if (results.length === 0) {
                    setStatus('Nothing found.');
                    return;
                }
                if (results.length === 1) {
                    setStatus('1 match found, shown below.');
                    window.editfilExternalRenderPreview(results[0]);
                    return;
                }
                // Multi-result: populate the picker and let the user choose.
                resultsEl.innerHTML = '';
                results.forEach((f, i) => {
                    const brand = (f.vendor && f.vendor.name) || f.manufacturer || 'Generic';
                    const mat = f.material || '?';
                    const color = f.color_name || f.name || 'Unknown';
                    const wt = f.weight ? ` - ${f.weight}g` : '';
                    const opt = document.createElement('option');
                    opt.value = String(i);
                    opt.innerText = `${brand} ${mat} - ${color}${wt}`;
                    resultsEl.appendChild(opt);
                });
                resultsEl.classList.remove('d-none');
                setStatus(`${results.length} matches: pick one to see it.`);
            })
            .catch(e => {
                console.error(e);
                // The search's own refusal is an Error; no answer, or a page, is any other.
                setStatus(e && e.constructor === Error ? e.message : `${window.fccAnswerLost(e)}. Search again in a moment.`);
            });
    };

    window.editfilExternalSelected = () => {
        const sel = $('editfil-external-results');
        if (!sel) return;
        const idx = Number(sel.value);
        const tpl = importState.results[idx];
        if (tpl) window.editfilExternalRenderPreview(tpl);
    };

    window.editfilExternalRenderPreview = (template) => {
        if (!template) { hidePreview(); return; }
        importState.template = template;
        const rowsHost = $('editfil-external-preview-rows');
        const previewEl = $('editfil-external-preview');
        if (!rowsHost || !previewEl) return;

        const fil = (window._editfilState && window._editfilState.fil) || {};
        // Need the Filament Attributes set for splitMaterialAndAttributes.
        const knownAttrs = (window._editfilAttrChoicesCache) || [];

        if (typeof window.computeFilamentBackfillDiff !== 'function') {
            rowsHost.innerHTML = "<div class='text-warning small'>FCC couldn't compare it with this filament: reload the page.</div>";
            previewEl.classList.remove('d-none');
            return;
        }

        const diff = window.computeFilamentBackfillDiff(fil, template, knownAttrs);
        // Build a uniform row list across silent fills and mismatches so the
        // user can opt out of either category. Default-check silent fills,
        // default-uncheck mismatches (per spec — opt-in to overwrites).
        const rows = [];
        for (const key of ALL_FIELD_KEYS) {
            if (diff.silent && Object.prototype.hasOwnProperty.call(diff.silent, key)) {
                rows.push({
                    key,
                    label: FIELD_LABEL[key] || key,
                    stored: '(empty)',
                    scanned: diff.silent[key],
                    kind: 'silent',
                    defaultChecked: true,
                });
            }
        }
        for (const m of (diff.mismatches || [])) {
            rows.push({
                key: m.key,
                label: m.label || FIELD_LABEL[m.key] || m.key,
                stored: m.stored,
                scanned: m.scanned,
                kind: 'mismatch',
                defaultChecked: false,
            });
        }

        if (rows.length === 0) {
            rowsHost.innerHTML = '<div class="text-success small">All fields already match — nothing to import.</div>';
            previewEl.classList.remove('d-none');
            return;
        }

        rowsHost.innerHTML = rows.map((r, i) => {
            const tag = r.kind === 'silent'
                ? '<span class="badge bg-success text-dark">fill</span>'
                : '<span class="badge bg-warning text-dark">overwrite</span>';
            const arrow = r.kind === 'silent'
                ? `<span class="text-light">${escHtml(r.scanned)}</span>`
                : `<span class="text-muted">${escHtml(r.stored)}</span> → <span class="text-light">${escHtml(r.scanned)}</span>`;
            const inputId = FIELD_TO_INPUT_ID[r.key];
            const disabled = (inputId === null) ? 'disabled' : '';
            const note = (inputId === null) ? ' <span class="small text-muted">(not yet supported)</span>' : '';
            return `
                <label class="d-flex align-items-center gap-2 small ${disabled ? 'text-muted' : 'text-light'}">
                    <input type="checkbox" class="form-check-input editfil-import-row" data-key="${escHtml(r.key)}" ${r.defaultChecked && !disabled ? 'checked' : ''} ${disabled}>
                    ${tag}
                    <span class="fw-bold">${escHtml(r.label)}</span>
                    ${arrow}${note}
                </label>
            `;
        }).join('');

        previewEl.classList.remove('d-none');
    };

    window.editfilExternalApplySelected = () => {
        if (!importState.template) {
            showToast('Nothing to apply.', 'warning', 4000);
            return;
        }
        const checks = document.querySelectorAll('.editfil-import-row:checked');
        if (checks.length === 0) {
            showToast('No fields selected.', 'warning', 4000);
            return;
        }
        const tpl = importState.template;
        let applied = 0;
        checks.forEach(cb => {
            const key = cb.dataset.key;
            const inputId = FIELD_TO_INPUT_ID[key];
            if (!inputId) return;  // unmapped key — skip
            const inputEl = document.getElementById(inputId);
            if (!inputEl) return;

            // 23.1 — color_hex: normalize to #rrggbb and drive the hex input
            // via a synthetic 'input' event so the bound color-picker stays in
            // sync (a bare .value set wouldn't fire the picker's oninput). The
            // save handler's captureCurrentValues() then reads editfil-color-hex.
            if (key === 'color_hex') {
                let hx = String(tpl.color_hex == null ? '' : tpl.color_hex)
                    .trim().replace(/^#/, '').toLowerCase();
                if (/^[0-9a-f]{3}$/.test(hx)) hx = hx.split('').map(c => c + c).join('');  // #fff → ffffff
                if (!/^[0-9a-f]{6}$/.test(hx)) {
                    // Don't silently drop a row the user explicitly checked —
                    // tell them why the parser's color couldn't be applied.
                    if (window.showToast) window.showToast(`Skipped the color: "${tpl.color_hex}" isn't a color code.`, 'warning', 4000);
                    return;
                }
                inputEl.value = `#${hx}`;
                inputEl.dispatchEvent(new Event('input', { bubbles: true }));
                applied++;
                return;
            }

            // 23.1 — product_url / purchase_url: computeFilamentBackfillDiff
            // derives these from tpl.external_link / tpl.purchase_link (NOT
            // tpl.extra.*), so read the SAME source the preview row showed
            // rather than the (empty) extra key the generic branch would read.
            if (key === 'extra.product_url' || key === 'extra.purchase_url') {
                const url = (key === 'extra.product_url')
                    ? (tpl.external_link || '')
                    : (tpl.purchase_link || tpl.external_link || '');
                inputEl.value = String(url);
                applied++;
                return;
            }

            let val;
            if (key.startsWith('extra.')) {
                const ek = key.slice('extra.'.length);
                const raw = (tpl.extra || {})[ek];
                // Strip JSON wrapping the parser might have applied so the
                // input shows a plain value. The save handler re-quotes via
                // the standard dirtyExtras path.
                val = (raw == null) ? '' : String(raw).replace(/^"|"$/g, '');
            } else {
                val = tpl[key];
                if (val == null) val = '';
            }
            inputEl.value = String(val);
            // Group 66.7: an applied weight is the person's choice (the empty-weight box
            // then counts it as theirs, even when it equals the vendor's figure).
            if (key === 'spool_weight') inputEl.dispatchEvent(new Event('input', { bubbles: true }));
            applied++;
        });
        showToast(`Applied ${applied} field${applied === 1 ? '' : 's'}. Click Save to persist.`, 'success', 4000);
        hidePreview();
    };
})();
