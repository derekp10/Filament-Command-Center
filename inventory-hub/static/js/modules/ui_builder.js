/**
 * SpoolCardBuilder - Global Unified Component
 * Generates Spool and Filament cards matching the "Search Function Gold Standard".
 * Adaptable to Buffer, Location Managers (List & Grid), and custom contexts.
 */
// Group 70b.6: a card's 🖨️ says in its title what a press does (Settings → 🖥️ This
// Browser → Label print buttons; inv_label_print.js), read when the card is drawn.
const _fccLabelPrintTitle = () => (typeof window.labelPrintTitle === 'function'
    ? window.labelPrintTitle() : 'Add to the print queue (press again for another copy)');

const SpoolCardBuilder = {

    /**
     * A value for an inline handler's JS, in a double-quoted HTML attribute
     * (Group 51 review, integration-2). The browser decodes the attribute's
     * entities BEFORE it compiles the handler, so an HTML escape alone (&#39;)
     * let an apostrophe ("Robin's Egg Blue") end the JS string, and the 🖨️ did
     * nothing. JSON.stringify makes the JS string; the HTML escape keeps the
     * attribute whole. Every value in a handler goes through it, a place's id and
     * slot too (Group 71.2: they were written between quotes, or had every other
     * character dropped, so "Bin 2" opened "Bin2"). No quotes round it.
     * tests/test_inline_handler_args.py holds the page to it.
     */
    jsArg(v) {
        return JSON.stringify(String(v == null ? '' : v))
            .replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/'/g, '&#39;')
            .replace(/</g, '&lt;').replace(/>/g, '&gt;');
    },

    /**
     * Spoolman's free text (a colour name, a brand, a material, a legacy id, a
     * display, and since Group 71.2 a place, a slot and a toolhead) as HTML text, or
     * in an attribute (Group 58 review of 7e3720f, R-6). The core card, the
     * grid's tiles, the Quick-Swap card and the buffer's nav cards put it into their
     * HTML as it came, so "Robin's <Egg> & Blue" lost its words and made an <egg>
     * element, and a name holding markup was drawn as markup. getRichInfo stays
     * raw: the picker and Printer Status variants escape its lines themselves, and
     * escaping there would do it twice.
     */
    esc(v) {
        return typeof window.escHtml === 'function' ? window.escHtml(v)
            : String(v == null ? '' : v).replace(/[&<>"']/g, (c) => (
                { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    },

    /**
     * The yellow caution badge of a spool at Unknown (18.1), which says which
     * audit lost it when one did (Group 58, Derek: "if one is found, it's apparent
     * that this was filed away because we didn't know where it went"). No note,
     * no audit: the plain badge. `onclick`: what a click runs, left out for a card
     * already in that list.
     */
    unknownBadge(item, onclick = '') {
        const lost = window.auditLostWords(item.details && item.details.lost_from);
        const label = lost ? `❓ Lost: ${lost.where}` : '❓ Unknown';
        const title = lost ? `Marked lost by ${lost.by}` : 'Physically lost — last known location unknown';
        const click = onclick ? `onclick="${onclick}" ` : '';
        return `<span class="badge bg-warning text-dark loc-badge-hover" ${click}style="cursor:${onclick ? 'pointer' : 'default'}; font-size: 1.1rem;" title="${escHtml(title)}">${escHtml(label)}</span>`;
    },

    /**
     * Reusable formatter for rich data extraction.
     */
    getRichInfo(item) {
        const d = item.details || {};
        const legacy = d.external_id ? String(d.external_id) : "";
        const brand = d.brand || "Generic";
        const material = d.material || "PLA";
        const name = d.color_name || (item.display || "").replace(/#\d+/, '').trim();
        const weight = d.weight ? `[${Math.round(d.weight)}g]` : "";

        return {
            line1: `#${item.id} ${legacy ? `[Legacy: ${legacy}]` : ''}`,
            line2: `${brand} ${material}`,
            line3: name,
            line4: weight,
            legacy,             // its old label's number (Group 71.1), '' for none
        };
    },

    /**
     * Builds the unified 3-Row (+ optional 4th action row) HTML structure.
     * @param {Object} item Spool/Filament data object
     * @param {String} mode Context: 'search', 'loc_list', 'loc_grid', 'buffer', 'buffer_nav'
     * @param {Object} options Additional overrides (index, locId, callback, interactiveCursor, etc.)
     */
    buildCard(item, mode = 'search', options = {}) {
        const i = typeof options.index !== 'undefined' ? options.index : Math.floor(Math.random() * 10000);
        const locId = options.locId || '';
        const isFil = item.type === 'filament';
        const typeIcon = isFil ? '🧬' : '🧵';
        // The 🖨️ handlers' display, as a JS string (jsArg).
        const queueDisplay = this.jsArg(item.display || '');
        const jsArg = (v) => this.jsArg(v);
        // Group 40.6: the head a DEPLOYED card's spool is loaded on, for its ↩️.
        const deployedId = String(item.deployed_to || '');
        // Group 40.6 review (R1): the ↩️ names the spool's OWN box, its trail
        // (a ghost's `location` is its physical_source), never the view it is
        // listed in. A Room view lists every LR-* box's deployed spools, and
        // naming the Room made a stale trail's fallback write slot N across every
        // box in it. The view id rides along, so the view on screen refreshes.
        const ownBoxId = String((item.is_ghost && item.location) || locId || '');
        const viewId = String(locId || '');
        const info = this.getRichInfo(item);
        const esc = (v) => this.esc(v);
        // Compute archived badge for Row 3 (weight row, left side)
        const isArchived = (item.archived === true || String(item.archived).toLowerCase() === 'true');
        const archivedBadgeHTML = isArchived ? `<span class="badge text-bg-danger px-1 text-pop fcc-archived-badge">📦 ARCHIVED</span>` : '';

        // Core visual styles
        let styles;
        try {
            styles = getFilamentStyle(item.color, item.color_direction || 'longitudinal');
        } catch (e) {
            styles = { frame: '#' + (item.color || '555555'), inner: `rgba(0,0,0,0.6)`, border: '1px solid #333', text: 'text-pop' };
        }

        // Setup outer container wrapping and specific interaction overrides (clicks / classes)
        let outerClasses = `fcc-spool-card mb-2 `;
        let actionTarget = '';
        let wrapperStyle = `background: ${styles.frame};`;
        
        let customInnerBg = `background: ${styles.inner};`;
        if (mode === 'search_result' || mode === 'loc_grid' || mode === 'loc_list' || mode === 'search' || mode === 'buffer') {
            // Flow the styles.frame background dynamically across the interior for rich inner gradients, stripping the harsh glossy halo
            customInnerBg = `background: linear-gradient(to bottom, rgba(30,30,30,0.95) 0%, rgba(5,5,5,0.1) 100%), ${styles.frame}; border-radius: 6px; padding: 0.5rem;`;
        }
        
        // Hazard striping & layout tweaks for states (GHOST / DEPLOYED)
        if (item.is_ghost) {
            outerClasses += 'is-ghost ';
            // Add hazard stripes for ghost items (Stacked strictly ON TOP of the inner glow gradient)
            customInnerBg = `border-top: 1px solid rgba(255,255,255,0.2); background: repeating-linear-gradient(45deg, rgba(0,0,0,0.8), rgba(0,0,0,0.8) 15px, rgba(0,0,0,0.3) 15px, rgba(0,0,0,0.3) 30px), linear-gradient(to bottom, rgba(30,30,30,0.95) 0%, rgba(5,5,5,0.1) 100%), ${styles.frame}; border-radius: 6px; box-shadow: inset 0 0 0 1px ${styles.frame} !important; padding: 0.5rem; background-size: cover;`;
        }

        // --- CONTEXT: ACTION BINDINGS & CLASSES ---
        let navActionsHTML = '';
        let locBadgeHTML = '';
        let row4FooterHTML = '';

        // Group 48.3 (Derek's option B): the 📍 badge keeps opening the location,
        // and a separate ✏️ beside it moves the spool through Force Location,
        // the pair the spool window already has. A real button: Tab reaches it,
        // Space or a click opens it (window.moveSpoolFromCard, inv_details.js,
        // which reads where the spool is: a loaded spool's card is a ghost filed
        // at its box, so the card can't say; Group 51 review, browser-4).
        const moveBtnHTML = (from) => `<button type="button" class="btn btn-sm fcc-card-move-btn ms-1"
            onclick="event.stopPropagation(); window.moveSpoolFromCard && window.moveSpoolFromCard(${item.id}, ${jsArg(from)})"
            title="Move this spool (Force Location)" aria-label="Move spool #${item.id}">✏️</button>`;



        if (mode === 'search') {
            if (options.callbackFn) {
                // Return selection
                actionTarget = `${options.callbackFn}(${item.id}, ${jsArg(item.type)})`;
            } else {
                if (isFil) actionTarget = `openFilamentDetails(${item.id})`;
                else if (window.processScan) actionTarget = `processScan(${jsArg(`ID:${item.id}`)}, 'search')`;
                else actionTarget = `openSpoolDetails(${item.id})`;
                
                // needs_label_print is surfaced from format_spool_display's details block
                // (spoolman_api.label_flag: true, false, or null for no status on record).
                // Only render the ✅ for an explicit false: a null or missing status
                // means we can't be sure, so stay quiet rather than over-promising.
                const labelFlagKnown = item.details && Object.prototype.hasOwnProperty.call(item.details, 'needs_label_print');
                const labelConfirmed = labelFlagKnown && item.details.needs_label_print === false;
                const labelStateIcon = !isFil && labelConfirmed
                    ? `<div class="fcc-card-label-ok" style="color:#33d17a; font-size:1.05rem; line-height:1; padding:2px 4px;" title="Label confirmed printed">✅</div>`
                    : '';

                // Add top-right fast-actions
                navActionsHTML = `
                    <div class="d-flex gap-3 align-items-center" style="z-index: 10; margin-right: 5px;">
                        ${!isFil && window.processScan ? `<div class="fcc-card-action-btn" onclick="event.stopPropagation(); processScan(${jsArg(`ID:${item.id}`)}, 'search')" title="Add to Buffer/Manage">📥</div>` : ''}
                        <div class="fcc-card-action-btn" onclick="event.stopPropagation(); ${isFil ? `openFilamentDetails(${item.id})` : `openSpoolDetails(${item.id})`}" title="View Details">🔍</div>
                        ${!isFil ? `<div class="fcc-card-action-btn" onclick="event.stopPropagation(); window.openEditWizard(${item.id});" title="Edit Spool">✏️</div>` : ''}
                        ${window.labelPrintPress ? `<div class="fcc-card-action-btn" onclick="event.stopPropagation(); window.labelPrintPress({ id: ${item.id}, type: ${jsArg(isFil ? 'filament' : 'spool')}, display: ${queueDisplay} });" title="${_fccLabelPrintTitle()}">🖨️</div>` : ''}
                        ${labelStateIcon}
                    </div>
                `;
            }

            // Standard Location Badge
            if (isFil) {
                locBadgeHTML = `<span class="badge bg-secondary"><i class="bi bi-box"></i> Filament Template</span>`;
                item.remaining = '---';
            } else if (item.location) {
                const badgeClick = `event.stopPropagation(); if(window.openManage) { window.openManage(${jsArg(item.location)}); if(window.SearchEngine && window.SearchEngine.offcanvas){window.SearchEngine.offcanvas.hide();} }`;
                // 18.1 — UNKNOWN bucket: yellow caution badge (riffs on the
                // Unassigned secondary-badge shape but tinted to signal
                // "we don't know where this is physically"). Most data
                // here will end up being ghost rows for spools that were
                // used up under the old spreadsheet system without a
                // proper update — this badge makes them easy to spot.
                if (String(item.location).toUpperCase() === 'UNKNOWN') {
                    locBadgeHTML = this.unknownBadge(item, badgeClick);
                }
                else if (item.is_ghost) locBadgeHTML = `<span class="badge bg-warning text-dark loc-badge-hover" onclick="${badgeClick}" style="cursor:pointer; font-size: 1.1rem;" title="Jump to Location">📍 Deployed: ${esc(item.location)} (Slot ${esc(item.slot)})</span>`;
                else locBadgeHTML = `<span class="badge bg-info text-dark loc-badge-hover" onclick="${badgeClick}" style="cursor:pointer; font-size: 1.1rem;" title="Jump to Location">📍 ${esc(item.location)}</span>`;
            } else {
                locBadgeHTML = `<span class="badge bg-secondary"><i class="bi bi-question-circle"></i> Unassigned</span>`;
            }
            // Not on a filament, nor when the search picks a spool for a caller.
            if (!isFil && !options.callbackFn) locBadgeHTML += moveBtnHTML('search');
        }
        else if (mode === 'loc_list') {
            outerClasses += 'manage-list-item js-spool-card'; // Add classes needed by Location Manager tests/logic
            wrapperStyle += ` margin-bottom: 10px;`;
            // Unslotted items: primary card-body click = Pick Up (adds to buffer). Details stays on the 🔍 button.
            actionTarget = `ejectSpool(${item.id}, ${jsArg(locId)}, true)`;

            const printHoverClick = window.labelPrintPress ? `event.stopPropagation(); window.labelPrintPress({ id: ${item.id}, type: 'spool', display: ${queueDisplay} });` : '';
            
            // Add top-right fast-actions (Always attached for both ghosts and slotted array)
            navActionsHTML = `
                <div class="d-flex gap-3 align-items-center" style="z-index: 10; margin-right: 5px;">
                    <div class="fcc-card-action-btn" onclick="event.stopPropagation(); openSpoolDetails(${item.id})" title="View Details">🔍</div>
                    <div class="fcc-card-action-btn" onclick="event.stopPropagation(); typeof openEditWizard !== 'undefined' && openEditWizard(${item.id});" title="Edit Spool">✏️</div>
                    <div class="fcc-card-action-btn" onclick="${printHoverClick}" title="${_fccLabelPrintTitle()}">🖨️</div>
                </div>
            `;

            // Location manager list doesn't strictly need the location badge on every item since we are IN the location.
            if (item.is_ghost) {
                locBadgeHTML = `
                    <div class="d-flex align-items-center gap-2">
                        <span class="badge bg-warning text-dark">DEPLOYED</span>
                        <div class="text-white" style="font-size:0.9rem; background: rgba(0,0,0,0.7); padding: 2px 6px; border-radius: 4px;">
                            <span style="color:#aaa;">Currently at:</span> <strong style="color:#fff;">${esc(item.deployed_to || "Unknown")}</strong>
                        </div>
                    </div>`;
                
                // For deployed items, we swap out the bottom action row completely for a thick RETURN button overlay.
                // Group 40.6 (item E): RETURN is the canonical Return for the head
                // the spool is loaded on (inv_quickswap.js returnDeployedSpool: its
                // printer check, slot rule and picker); a stale trail puts it back
                // in its own box's slot while that slot is free, and leaves the head
                // alone (autoDeploy false). It used to load it straight back onto
                // the head it was deployed to.
                row4FooterHTML = `
                    <div class="d-flex justify-content-center mt-3 pt-3 border-top border-secondary">
                        <div class="action-badge" style="flex: 0 0 auto; height: fit-content; width: auto; margin: auto;" onclick="event.stopPropagation(); returnDeployedSpool(${jsArg(ownBoxId)}, ${item.id}, ${jsArg(item.slot || '')}, ${jsArg(deployedId)}, ${jsArg(viewId)})">
                            <div class="badge-btn-gold btn-pick-bg px-4 fcc-btn-return" style="font-size: 1.2rem; border-radius: 6px;">↩️ RETURN SPOOL</div>
                        </div>
                    </div>`;
            } else {
                // Normal slotted item in List View

                // The Unknown list: each spool says which audit lost it (Group 58).
                if (item.details && item.details.lost_from) locBadgeHTML = this.unknownBadge(item);

                // Add Row 4 for Physical QR scanning + large button interactions.
                row4FooterHTML = `
                    <div class="d-flex justify-content-around flex-wrap mt-2 pt-2 border-top border-secondary" style="background: rgba(0,0,0,0.2); border-radius: 0 0 6px 6px;">
                        <div class="action-badge mb-1" onclick="event.stopPropagation(); ejectSpool(${item.id}, ${jsArg(locId)}, true)">
                            <div id="qr-pick-${i}" class="badge-qr"></div>
                            <div class="badge-btn-gold btn-pick-bg pb-1 px-2 rounded" style="font-size: 0.9rem;">✋ PICK</div>
                        </div>
                        <div class="action-badge mb-1 js-btn-label" onclick="${printHoverClick}">
                            <div id="qr-print-${i}" class="badge-qr"></div>
                            <div class="badge-btn-gold btn-print-bg pb-1 px-2 rounded" style="font-size: 0.9rem;">🖨️ LABEL</div>
                        </div>
                        <div class="action-badge mb-1" onclick="event.stopPropagation(); ejectSpool(${item.id}, ${jsArg(locId)}, false)">
                            <div id="qr-trash-${i}" class="badge-qr"></div>
                            <div class="badge-btn-gold btn-trash-bg pb-1 px-2 rounded" style="font-size: 0.9rem;">${(!item.slot || locId === 'unassigned') ? '⏏️ EJECT' : '🗑️ TRASH'}</div>
                        </div>
                    </div>
                `;
            }
        } 
        else if (mode === 'loc_grid') {
            // Loc Grid is significantly smaller and more square. We adapt it to a stacked block but share aesthetics.
            outerClasses += 'slot-btn full ';
            actionTarget = `handleSlotInteraction(${options.slotNum})`;
            
            const printHoverClick = window.labelPrintPress ? `event.stopPropagation(); window.labelPrintPress({ id: ${item.id}, type: 'spool', display: ${queueDisplay} });` : '';
            // "#303 [Legacy: 142]" (getRichInfo's line1): with no room for it on one line it
            // breaks before the bracket.
            const numberHTML = `#${item.id}${info.legacy ? ` <span class="fcc-tile-legacy">[Legacy: ${esc(info.legacy)}]</span>` : ''}`;
            
            if (item.is_ghost) {
                // Small variant of deployed block (Return block)
                return `
                <div class="${outerClasses}" data-spool-id="${item.id}" style="${wrapperStyle} cursor:pointer;" onclick="${actionTarget}">
                    <div class="slot-inner-gold pt-2 pb-2" style="${customInnerBg}">
                        <div class="d-flex justify-content-between align-items-center w-100 px-1 mb-1">
                            <div class="slot-num-gold" style="font-size:0.9rem; color:#ccc;">SLOT ${options.slotNum}</div>
                            <div class="badge bg-warning text-dark">DEPLOYED</div>
                        </div>
                        
                        <div class="text-center mb-1 w-100">
                            <div style="font-size:var(--fcc-fs-label); color:#ccc; background: rgba(0,0,0,0.7); border-radius: 4px; display: inline-block; padding: 2px 6px;">CURRENTLY AT:</div>
                            <div class="text-pop" style="font-size:1.1rem; font-weight:900; color:#fff;">${esc(item.deployed_to || "Unknown")}</div>
                        </div>
                        
                        <div class="slot-info-gold text-center w-100 mb-2 mt-1" style="background: rgba(0,0,0,0.7); border-radius: 5px; padding: 5px; border: 1px solid #444; cursor:pointer;" onclick="event.stopPropagation(); openSpoolDetails(${item.id})">
                            <div class="text-line-1 fcc-tile-number-row" style="color: #aaa; font-size:0.9rem;"><span class="fcc-tile-number">${numberHTML}</span> <span class="fcc-tile-weight" ${!isFil ? `style="color:#ddd; font-weight:bold; font-size:0.95rem; cursor:pointer;" onclick="event.stopPropagation(); if(window.openQuickWeigh) window.openQuickWeigh(${item.id})"` : `style="color:#ddd; font-weight:bold; font-size:0.95rem;"`}>${info.line4 ? '⚖️ ' + info.line4 : ''}</span></div>
                            <div class="text-line-2 text-pop" style="color:#fff; font-weight:bold; font-size:1.0rem;">${esc(info.line2)}</div>
                            <div class="text-line-3 text-pop" style="font-weight:bold; color: #fff; font-size:0.95rem;">${esc(info.line3)}</div>
                        </div>
                        
                        <div class="d-flex justify-content-around gap-1 mt-2 w-100 pt-2 border-top" style="border-color: rgba(255,255,255,0.2) !important;">
                            <div class="fcc-card-action-btn js-btn-pick" onclick="event.stopPropagation(); returnDeployedSpool(${jsArg(ownBoxId)}, ${item.id}, ${options.slotNum}, ${jsArg(deployedId)}, ${jsArg(viewId)})" title="Return Spool (off ${esc(deployedId || 'its toolhead')} and back into a slot; FCC asks first when that printer is printing)">↩️</div>
                            <div class="fcc-card-action-btn" onclick="event.stopPropagation(); openSpoolDetails(${item.id})" title="View Details">🔍</div>
                            <div class="fcc-card-action-btn" onclick="event.stopPropagation(); typeof openEditWizard !== 'undefined' && openEditWizard(${item.id});" title="Edit Spool">✏️</div>
                            <div class="fcc-card-action-btn" onclick="${printHoverClick}" title="${_fccLabelPrintTitle()}">🖨️</div>
                            <div class="fcc-card-action-btn" onclick="event.stopPropagation(); ejectSpool(${item.id}, ${jsArg(locId)}, false)" title="Eject Spool">⏏️</div>
                        </div>
                    </div>
                </div>`;
            } else {
                return `
                <div class="${outerClasses}" data-spool-id="${item.id}" style="${wrapperStyle}" onclick="${actionTarget}">
                    <div class="slot-inner-gold" style="${customInnerBg}">
                        <div class="d-flex justify-content-between align-items-center w-100 mb-1 px-1">
                            <div class="slot-num-gold" style="font-size:0.95rem;">SLOT ${options.slotNum}</div>
                            <div ${!isFil ? `style="color:#ddd; font-weight:bold; font-size:0.95rem; cursor:pointer;" onclick="event.stopPropagation(); if(window.openQuickWeigh) window.openQuickWeigh(${item.id})"` : `style="color:#ddd; font-weight:bold; font-size:0.95rem;"`}>${info.line4 ? '⚖️ ' + info.line4 : ''}</div>
                        </div>
                        
                        <div id="qr-slot-${options.slotNum}" class="bg-white p-1 rounded mb-2" style="border: 3px solid white;"></div>
                        
                        <div class="slot-info-gold w-100" style="cursor:pointer;" onclick="event.stopPropagation(); openSpoolDetails(${item.id})">
                            <div class="text-line-1" style="font-size:0.9rem;">${numberHTML}</div>
                            <div class="text-line-2 text-pop" style="color:#fff; font-weight:bold; font-size:1.0rem;">${esc(info.line2)}</div>
                            <div class="text-line-3" style="font-size:0.95rem;">${esc(info.line3)}</div>
                        </div>
                        
                        <div class="d-flex justify-content-around gap-1 mt-2 w-100 pt-2 border-top" style="border-color: rgba(255,255,255,0.2) !important;">
                            <div class="fcc-card-action-btn js-btn-pick" onclick="event.stopPropagation(); ejectSpool(${item.id}, ${jsArg(locId)}, true)" title="Pick Up Spool">✋</div>
                            <div class="fcc-card-action-btn" onclick="event.stopPropagation(); openSpoolDetails(${item.id})" title="View Details">🔍</div>
                            <div class="fcc-card-action-btn" onclick="event.stopPropagation(); typeof openEditWizard !== 'undefined' && openEditWizard(${item.id});" title="Edit Spool">✏️</div>
                            <div class="fcc-card-action-btn" onclick="${printHoverClick}" title="${_fccLabelPrintTitle()}">🖨️</div>
                            <div class="fcc-card-action-btn" onclick="event.stopPropagation(); ejectSpool(${item.id}, ${jsArg(locId)}, false)" title="Eject Spool">⏏️</div>
                        </div>
                    </div>
                </div>`;
            }
        }
        else if (mode === 'printer-status') {
            // Printer Status widget variant — passive, single-line "chip"
            // showing the filament name + weight metric. No actions; the
            // click handler is owned by the parent SVG/row in
            // inv_printer_status.js so the whole toolhead block (chip +
            // schematic) is a single tap target. Returns plain HTML — no
            // wrapper div with cursor or tabindex of its own.
            // No colour dot before the name (Derek, 2026-10-24: it sat "pretty
            // close if not sometimes entering the border for the toolhead.
            // Also, Names are a bit tight in there"): the band across the
            // tile's top already shows the colour, so the name has the dot's
            // room, starting under the head's label (global.css .fcc-ps-chip),
            // and runs up to the weight. The collapsed strip's chips keep
            // their dots (inv_printer_status.js _renderToolheadCompact).
            const weightStr = (item.remaining_weight !== undefined && item.remaining_weight !== null)
                ? `${Math.round(item.remaining_weight)}g`
                : (item.remaining != null && item.remaining !== '---' ? `${Math.round(item.remaining)}g` : '---');
            const weightNum = (item.remaining_weight !== undefined && item.remaining_weight !== null)
                ? Number(item.remaining_weight)
                : (typeof item.remaining === 'number' ? item.remaining : null);
            // Low-stock visual cue: <100g amber, 0g red. Threshold matches
            // the Printer Status acceptance criteria (Group 9.3).
            let weightColor = '#fff';
            if (weightNum != null) {
                if (weightNum <= 0) weightColor = '#ff6b6b';
                else if (weightNum < 100) weightColor = '#ffc107';
            }
            const compactName = info.line3
                || (item.display || '').replace(/^#\d+\s*/, '').replace(/^\[.*?\]\s*/, '');
            // 30.4 — show the loaded filament's material (e.g. "PETG") on a
            // compact second line so it's visible without opening the filament-
            // details modal. Material is already in the pulse payload as
            // item.details.material (no backend change).
            const material = (item.details && item.details.material) || '';
            // Escaped (2026-10-30, with Group 50.4): the name and the
            // material are Spoolman's free text, and this returns HTML.
            const escText = window.escHtml || ((s) => String(s == null ? '' : s)
                .replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
            const matLine = material
                ? `<div class="fcc-ps-chip-mat text-truncate">${escText(material)}</div>`
                : '';
            return `
                <div class="fcc-ps-chip" style="font-size:0.85rem; line-height:1.2;">
                    <div class="d-flex align-items-center gap-2">
                        <span class="text-light fw-bold text-truncate">${escText(compactName)}</span>
                        <span class="ms-auto fw-bold" style="color:${weightColor};">${weightStr}</span>
                    </div>
                    ${matLine}
                </div>
            `;
        }
        else if (mode === 'picker') {
            // Group 40.1 — the slot picker's spool block. Passive: the picker's
            // tile owns the click, the keys and the scan, so there are no action
            // buttons here. The grid's colour frame and its three lines, so a
            // spool looks the same in the picker as in the box it sits in. Text
            // from Spoolman is escaped (a colour name is free text).
            const esc = window.escHtml || ((s) => String(s == null ? '' : s));
            const swatch = window.makeSwatchHtml
                ? window.makeSwatchHtml(item.color, item.color_direction, { size: 14 }) : '';
            const weightStr = (item.remaining_weight !== undefined && item.remaining_weight !== null)
                ? `${Math.round(item.remaining_weight)}g` : '';
            const name = info.line3 || (item.display || '').replace(/^#\d+\s*/, '');
            const deployed = item.is_ghost
                ? `<div class="fcc-sp-deployed" style="font-size:var(--fcc-fs-label); font-weight:800; color:#111; background:#ffc107; border-radius:3px; padding:0 4px; display:inline-block; margin-top:3px;">DEPLOYED → ${esc(item.deployed_to || '?')}</div>`
                : '';
            const inner = `background: linear-gradient(to bottom, rgba(30,30,30,0.95) 0%, rgba(5,5,5,0.25) 100%), ${styles.frame}; border-radius:5px; padding:5px 7px;`;
            return `
                <div class="fcc-sp-spool-card" data-spool-id="${esc(item.id)}" style="background:${styles.frame}; border-radius:6px; padding:1px; text-align:left;">
                    <div style="${inner}">
                        <div class="d-flex justify-content-between align-items-center ${styles.text}" style="font-size:var(--fcc-fs-small); color:#ddd;">
                            <span class="fw-bold">#${esc(item.id)}</span>
                            <span class="fw-bold">${weightStr ? '⚖️ ' + esc(weightStr) : ''}</span>
                        </div>
                        <div class="d-flex align-items-center gap-1 ${styles.text}" style="font-size:0.92rem; color:#fff;">
                            ${swatch}<span class="fw-bold text-truncate" style="max-width:9.375rem;">${esc(name)}</span>
                        </div>
                        <div class="${styles.text}" style="font-size:var(--fcc-fs-small); color:#ddd; opacity:0.9;">${esc(info.line2)}</div>
                        ${deployed}
                    </div>
                </div>`;
        }
        else if (mode === 'quickswap') {
            // Quick-Swap variant — compact card for the dryer-box → toolhead
            // grid in the Location Manager. Outer is a focusable <div> (NOT
            // a <button>) so the action footer can host real interactive
            // elements without nested-button HTML errors. Keyboard nav in
            // inv_quickswap.js focuses these via tabindex=0 and calls
            // quickSwapTap()/quickSwapDeposit() with the element directly,
            // so click semantics don't have to come from a real <button>.
            //
            // Required passthroughs (the swap/deposit handlers + Playwright
            // selectors all read these): .fcc-qs-slot class, data-box,
            // data-slot, data-toolhead, data-spool-label. The caller passes them,
            // and titleAttr, as they are; they are escaped here (Group 71.2), and
            // `dataset` gives them back whole.
            const box = options.box || '';
            const slot = options.slot || '';
            const toolhead = options.toolhead || '';
            const handler = options.handler || 'window.quickSwapTap(this)';
            const titleAttr = esc(options.titleAttr || '');
            const safeLabel = esc(item.display || `#${item.id}`);
            const swatch = window.makeSwatchHtml(item.color, item.color_direction, { size: 14 });
            const weightStr = (item.remaining_weight !== undefined && item.remaining_weight !== null)
                ? `${Math.round(item.remaining_weight)}g`
                : (item.remaining != null && item.remaining !== '---' ? `${Math.round(item.remaining)}g` : '---');
            const thLine = options.showToolhead && toolhead
                ? `<div class="text-warning small text-end" style="font-size:var(--fcc-fs-small);">→ ${esc(toolhead)}</div>`
                : '';
            const printHover = window.labelPrintPress
                ? `event.stopPropagation(); window.labelPrintPress({ id: ${item.id}, type: 'spool', display: ${queueDisplay} });`
                : '';
            // Compact name: prefer color name, falling back to display minus #ID.
            const compactName = info.line3
                || (item.display || '').replace(/^#\d+\s*/, '').replace(/^\[.*?\]\s*/, '');
            // Single continuous gradient over the filament color so the
            // action footer doesn't render as a darker stripe (the seam was
            // visible at the boundary between two stacked backgrounds).
            const innerBg = `background: linear-gradient(to bottom, rgba(30,30,30,0.95) 0%, rgba(5,5,5,0.15) 100%), ${styles.frame}; border-radius: 5px;`;
            return `
                <div class="fcc-qs-slot fcc-qs-card fw-bold d-flex flex-column"
                     data-box="${esc(box)}" data-slot="${esc(slot)}" data-toolhead="${esc(toolhead)}"
                     data-spool-id="${item.id}" data-spool-label="${safeLabel}"
                     tabindex="0" role="button"
                     style="min-width:15rem; max-width:16.25rem; padding:0; cursor:pointer; background: ${styles.frame}; border-radius:6px; border: 1px solid rgba(13,202,240,0.55);"
                     onclick="${handler}"
                     title="${titleAttr}">
                    <div style="${innerBg}">
                        <div class="px-2 pt-2 pb-1 ${styles.text}">
                            <div class="d-flex justify-content-between align-items-center mb-1">
                                <div class="text-warning fw-bold" style="font-size:0.95rem;">Slot ${esc(slot)}</div>
                                <div class="text-light" style="font-size:var(--fcc-fs-small); opacity:0.75;">#${item.id}</div>
                            </div>
                            <div class="d-flex align-items-center" style="font-size:0.95rem;">
                                ${swatch}
                                <span class="text-light fw-bold text-truncate" style="max-width:12.5rem;">${esc(compactName)}</span>
                            </div>
                            <div class="text-light" style="font-size:var(--fcc-fs-small); opacity:0.8;">${esc(info.line2)}</div>
                            <div class="d-flex justify-content-between align-items-center mt-1" style="font-size:0.9rem;">
                                <div class="text-light fw-bold">⚖️ ${weightStr}</div>
                                ${thLine}
                            </div>
                        </div>
                        <div class="d-flex justify-content-around align-items-center px-2 py-1 mt-1"
                             style="border-top: 1px solid rgba(255,255,255,0.18); gap:4px;">
                            <div class="fcc-card-action-btn" style="font-size:1.1rem !important;" onclick="event.stopPropagation(); openSpoolDetails(${item.id})" title="View Details">🔍</div>
                            <div class="fcc-card-action-btn" style="font-size:1.1rem !important;" onclick="event.stopPropagation(); typeof openEditWizard !== 'undefined' && openEditWizard(${item.id});" title="Edit Spool">✏️</div>
                            <div class="fcc-card-action-btn" style="font-size:1.1rem !important;" onclick="${printHover}" title="${_fccLabelPrintTitle()}">🖨️</div>
                            <div class="fcc-card-action-btn" style="font-size:1.1rem !important;" onclick="event.stopPropagation(); typeof ejectSpool !== 'undefined' && ejectSpool(${item.id}, ${jsArg(box)}, false)" title="Eject Spool">⏏️</div>
                        </div>
                    </div>
                </div>
            `;
        }
        else if (mode === 'buffer') {
            outerClasses += `buffer-item ${options.isFirst ? 'active-item' : ''} `;
            actionTarget = `openSpoolDetails(${item.id})`;
            
            const printHoverClick = window.labelPrintPress ? `event.stopPropagation(); window.labelPrintPress({ id: ${item.id}, type: 'spool', display: ${queueDisplay} });` : '';
            
            navActionsHTML = `
                <div class="d-flex gap-3 align-items-center" style="z-index: 10; margin-right: 5px;">
                    <div class="fcc-card-action-btn" onclick="event.stopPropagation(); openSpoolDetails(${item.id})" title="View Details">🔍</div>
                    <div class="fcc-card-action-btn" onclick="event.stopPropagation(); typeof openEditWizard !== 'undefined' && openEditWizard(${item.id});" title="Edit Spool">✏️</div>
                    <div class="fcc-card-action-btn" onclick="${printHoverClick}" title="${_fccLabelPrintTitle()}">🖨️</div>
                </div>
                <div class="d-flex align-items-center gap-2 ms-2 ps-2 border-start border-secondary">
                    <div id="qr-buf-${i}" class="bg-white p-1 rounded d-flex align-items-center justify-content-center" style="min-width: 74px; min-height: 74px;"></div>
                    <div class="fcc-btn-buffer-del" onclick="event.stopPropagation(); typeof removeBufferItem !== 'undefined' && removeBufferItem(${item.id})" title="Drop from Buffer">❌</div>
                </div>
            `;

            // Location badge — mirrors search mode, no SearchEngine offcanvas needed
            if (item.location) {
                const badgeClick = `event.stopPropagation(); if(window.openManage) window.openManage(${jsArg(item.location)})`;
                // 18.1 — UNKNOWN bucket badge (yellow caution, same shape as search mode).
                if (String(item.location).toUpperCase() === 'UNKNOWN') {
                    locBadgeHTML = this.unknownBadge(item, badgeClick);
                } else if (item.is_ghost) {
                    locBadgeHTML = `<span class="badge bg-warning text-dark loc-badge-hover" onclick="${badgeClick}" style="cursor:pointer; font-size: 1.1rem;" title="Jump to Location">📍 Deployed: ${esc(item.location)}${item.slot ? ` (Slot ${esc(item.slot)})` : ''}</span>`;
                } else {
                    locBadgeHTML = `<span class="badge bg-info text-dark loc-badge-hover" onclick="${badgeClick}" style="cursor:pointer; font-size: 1.1rem;" title="Jump to Location">📍 ${esc(item.location)}</span>`;
                }
            } else {
                locBadgeHTML = `<span class="badge bg-secondary"><i class="bi bi-question-circle"></i> Unassigned</span>`;
            }
            locBadgeHTML += moveBtnHTML('buffer');   // Group 48.3
            // Simplified Buffer Row Layout (mostly standard 3-row but compressed)
        }
        else if (mode === 'buffer_nav') {
            // Highly specialized Nav item
            outerClasses += 'nav-card ';
            actionTarget = options.navAction || '';
            
            if (options.navDirection === 'prev') {
                return `
                <div class="fcc-spool-card nav-card" data-spool-id="${item.id}" style="${wrapperStyle}" onclick="${actionTarget}">
                    <div class="fcc-spool-card-inner nav-inner" style="${customInnerBg} flex-direction: row !important; align-items: center !important;">
                        <div id="qr-nav-prev" class="nav-qr"></div>
                        <div>
                            <div class="nav-label text-pop" style="color: #fff; font-weight: 900;">◀ PREV</div>
                            <div class="nav-name text-pop" style="color: #fff; font-weight: 800;">
                                ${esc((item.display_short || item.display).replace(/^#\d+\s*/, ''))}
                            </div>
                        </div>
                    </div>
                </div>`;
            } else {
                return `
                <div class="fcc-spool-card nav-card" data-spool-id="${item.id}" style="${wrapperStyle}" onclick="${actionTarget}">
                    <div class="fcc-spool-card-inner nav-inner" style="${customInnerBg} flex-direction: row !important; align-items: center !important; justify-content: flex-end !important;">
                        <div style="text-align:right; margin-right: 15px;">
                            <div class="nav-label text-pop" style="color: #fff; font-weight: 900;">NEXT ▶</div>
                            <div class="nav-name text-pop" style="color: #fff; font-weight: 800;">
                                ${esc((item.display_short || item.display).replace(/^#\d+\s*/, ''))}
                            </div>
                        </div>
                        <div id="qr-nav-next" class="nav-qr"></div>
                    </div>
                </div>`;
            }
        }

        // --- CORE UNIFIED RENDER PROTOCOL (Search, Loc_List, Buffer) ---
        return `
            <div class="${outerClasses}" data-spool-id="${item.id}" style="${wrapperStyle}" onclick="${actionTarget}">
                <div class="fcc-spool-card-inner" style="${customInnerBg}">
                    
                    <!-- Row 1: Top Bar (ID/Badges, Nav Actions) -->
                    <div class="d-flex justify-content-between align-items-center mb-1 w-100">
                        <div class="d-flex align-items-center gap-2 flex-wrap">
                            <div class="fcc-card-id-badge text-pop d-flex align-items-center gap-1 fs-5">
                                <span>${typeIcon}</span><span>#${item.id}</span>
                            </div>
                        </div>
                        <div class="d-flex align-items-center gap-2">
                            ${navActionsHTML}
                        </div>
                    </div>

                    <!-- Row 1.5: Location Badge (Dedicated Row) -->
                    ${locBadgeHTML ? `<div class="d-flex justify-content-start align-items-center mb-1 w-100 ps-1">${locBadgeHTML}</div>` : ''}

                    <!-- Row 2: Properties Stack (Material, Brand, Name) -->
                    <div class="d-flex flex-column justify-content-center text-start mx-0 mb-2 mt-1 w-100 ps-1 flex-grow-1">
                         <div class="fcc-card-material text-white-50 text-pop fw-bold" style="font-size: 0.95rem;">
                            ${esc(item.details ? item.details.material || "PLA" : "PLA")}
                         </div>
                         <div class="fcc-card-brand text-light text-pop fw-bold pb-1" style="font-size: 0.95rem;">
                            ${esc(item.details ? item.details.brand || "Generic" : "Generic")}
                         </div>
                         <div class="fcc-card-title text-pop" style="font-size: 1.25rem;">
                            ${esc(info.line3)}
                         </div>
                    </div>

                    <!-- Row 3: Metrics (Weight) -->
                    <div class="d-flex justify-content-between align-items-center mt-auto pt-1 w-100 ps-1">
                         <div class="d-flex flex-column gap-1 fcc-card-old-number">
                            ${archivedBadgeHTML}
                            <div class="fcc-subtext">${!isFil && info.legacy ? `Legacy: ${esc(info.legacy)}` : ''}</div>
                         </div>
                         <div class="fcc-card-metric text-nowrap js-cmd-weight" ${!isFil ? `style="cursor:pointer;" onclick="event.stopPropagation(); if(window.openQuickWeigh) window.openQuickWeigh(${item.id})"` : ''}>
                            ${isFil ? `🧵 ${item.spools_count !== undefined && item.spools_count !== null ? item.spools_count : 0} Spool(s)` : `⚖️ ${(item.remaining_weight !== undefined && item.remaining_weight !== null ? Math.round(item.remaining_weight) + 'g' : (item.remaining != null && item.remaining !== '---' ? Math.round(item.remaining) + 'g' : '---'))}`}
                         </div>
                    </div>

                    <!-- Row 4: Action Footer (Location Manager Specific) -->
                    ${row4FooterHTML}
                </div>
            </div>
        `;
    }
};

window.SpoolCardBuilder = SpoolCardBuilder;
