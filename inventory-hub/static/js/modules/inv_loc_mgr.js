/* MODULE: LOCATION MANAGER (Gold Standard - Polished v31 - 0-Index Fix) */
console.log("🚀 Loaded Module: LOCATION MANAGER (Gold Standard v31)");

document.addEventListener('inventory:buffer-updated', () => {
    const modal = document.getElementById('manageModal');
    if (modal && modal.classList.contains('show')) {
        renderManagerNav();
        // Group 46.1 — redraw the DEPOSIT card now, in step with the carousel.
        // Waiting for refreshManageView's fetch left it naming the previous spool.
        _syncDepositCard();
        // Refresh to update Deposit button visibility
        const id = document.getElementById('manage-loc-id').value;
        if (id) refreshManageView(id);
    }
});

window.openLocationsModal = () => { modals.locMgrModal.show(); fetchLocations(); };

window.updateManageTitle = (loc, itemArray = null) => {
    const esc = window.escHtml || ((s) => s);   // its id and Type are text (Group 71.2)
    let occHtml = ``;
    let occupancyStr = loc.Occupancy || '--';
    
    // [ALEX FIX] Real-time mathematical override for instantaneous title snappiness
    // Safely parse capacity. Arrays returned from /api/get_contents represent direct physical counts.
    if (itemArray !== null && loc['Max Spools']) {
        const capacity = parseInt(loc['Max Spools']);
        // Use realistic count ignoring virtual ghost spools? No, payload is physical items.
        occupancyStr = `${itemArray.length}/${capacity > 0 ? capacity : '--'}`;
    }

    if (occupancyStr !== '--') {
        const parts = occupancyStr.split('/');
        let occColor = '#fff';
        let isEmpty = parseInt(parts[0]) === 0;

        if (parts.length === 2 && !isNaN(parseInt(parts[0])) && !isNaN(parseInt(parts[1]))) {
            if (parseInt(parts[0]) >= parseInt(parts[1])) occColor = '#ff4444'; // Red if full
            else if (isEmpty) occColor = '#ffc107'; // Yellow if empty
        } else if (isEmpty) {
            occColor = '#ffc107';
        }
        
        let emptyWarn = '';
        if (occColor === '#ffc107') {
            emptyWarn = `<span class="text-pop ms-2" style="font-size:1.4rem; color:#ffc107; font-weight: 900; line-height: 1;">⚠️ EMPTY</span>`;
        }

        let occText = `${occupancyStr} Spools`;
        if (parts.length === 1 || isNaN(parseInt(parts[1]))) {
            occText = `Total Spools: ${parseInt(parts[0])}`;
        }

        occHtml = `<span class="text-pop ms-3" style="color:${occColor}; font-size:1.1rem; border-left: 2px solid #555; padding-left: 12px;">${occText}</span>${emptyWarn}`;
    }

    const typeBadge = window.typeBadgeHtml(loc.Type, loc.TypeColor, 'ms-3 fs-6', 'padding-top: 5px;');

    // L298 Phase 2 — "Move all →" (the mouse entry to Bulk Moves; the scanner
    // entry is the CMD:BULKMOVE deck QR). Lives in the TITLE so it renders for
    // EVERY location type: the DANGER-ZONE Eject-All it parallels is built only
    // by renderGrid (under Unslotted Items, Derek's 62.9 answer (a), 2026-11-17:
    // kept as it is), and renderList draws no Eject All, so a button placed there
    // would be missing on Rooms / Shelves / Carts, the likeliest bulk-move sources.
    // Suppressed on single-occupancy locations, a head or a Printer row
    // (window.isHeadOrPrinterType), where every spool would be skipped as
    // "loaded in a toolhead slot" (a guaranteed no-op).
    // The LocationID rides in a data- attribute and the handler reads it back via
    // dataset — it NEVER enters a JS string literal inside the onclick. escAttr
    // escapes for an HTML ATTRIBUTE, not for JS source, so interpolating into
    // `triggerBulkMove('…')` was doubly wrong: the HTML parser decodes the entity
    // before JS parses, so an apostrophe in an id both breaks the call and opens
    // a script-injection seam. (Same class as the escAttr stored-XSS fixed in
    // Group 34.) The `|| escHtml` fallback mirrors inv_core.js's export guard.
    const _attr = (v) => (window.escAttr || window.escHtml || String)(v);
    // While a bulk move is ARMED the button becomes "Show bulk move" instead.
    // Without it, hiding the panel from inside the Location Manager stranded the
    // user: the Hide latch stops the panel auto-reopening, and the BULK MOVE
    // deck button that would reopen it sits behind the LM modal's backdrop. This
    // is the in-modal way back to the armed session. (Arming a DIFFERENT source
    // is still possible — triggerBulkMove's already_active confirm handles the
    // replace — but "show me what's armed" is the far commoner intent here.)
    // `state` is a script-scope let in inv_core.js, not a window property — the
    // same reason generateSafeQR must be called by bare name (Derek 2026-05-16).
    const bulkArmed = !!(typeof state !== 'undefined' && state.bulkMoveActive);
    // Feature gate (2026-10-08): Bulk Moves ships OFF and prod stays dark until
    // it has had a hands-on pass. An ARMED session still shows its reopen
    // button even when the flag is off, so a session armed before the flag was
    // turned off can still be found and cancelled rather than stranded.
    const bulkEnabled = (window.FCC_BULK_MOVE_ENABLED !== false);
    const moveAllBtn = (window.isHeadOrPrinterType(loc.Type) || (!bulkEnabled && !bulkArmed)) ? '' : (bulkArmed ? `
        <button class="btn btn-sm btn-info ms-auto" style="white-space:nowrap;" data-bulk-entry
                title="A bulk move is armed already: show its panel"
                onclick="window.openBulkMovePanel && window.openBulkMovePanel({ user: true })">
            🔀 Show bulk move
        </button>` : `
        <button class="btn btn-sm btn-outline-info ms-auto" style="white-space:nowrap;" data-bulk-entry
                data-bulk-src="${_attr(loc.LocationID)}"
                title="Move everything from ${_attr(loc.LocationID)} to another location"
                onclick="window.triggerBulkMove && window.triggerBulkMove(this.dataset.bulkSrc)">
            🔀 Move all →
        </button>`);

    // The place's id stays on one line (Group 70c's picture walk: "LR-MDB-" over "1").
    document.getElementById('manageTitle').innerHTML = `<div class="d-flex align-items-center"><span class="text-nowrap">📍 ${esc(loc.LocationID)}</span> ${typeBadge} ${occHtml}${moveAllBtn}</div>`;
};

// Group 38.1 — two SEPARATE generation counters for in-flight `openManage`
// fetches. `openManage` only calls `modals.manageModal.show()` at the END of an
// async fetch, so a response that landed after the user dismissed the modal
// used to re-open it — leaving a modal on screen that nothing would ever close.
//
// They are deliberately separate, because the two conditions must have
// DIFFERENT consequences and conflating them is a foot-gun:
//   - `_fccManageOpenSeq` is bumped ONLY by `openManage`. A mismatch means a
//     NEWER open superseded this one, so this `.then()` must not render — the
//     newer call will. Skipping is safe precisely because a successor exists.
//   - `_fccManageDismissSeq` is bumped ONLY by a dismissal. A mismatch means the
//     user closed the modal mid-flight, so this `.then()` must not `show()` —
//     but it is still free to render (harmlessly, into a hidden modal).
//
// Gating the RENDER on a dismissal would be the dangerous version: any
// unanticipated dismiss during a legitimate open would silently leave the modal
// blank, with no successor to fix it. Suppressing only the `show()` is all that
// 38.1 ever required.
window._fccManageOpenSeq = window._fccManageOpenSeq || 0;
window._fccManageDismissSeq = window._fccManageDismissSeq || 0;

// --- Group 52.1b: "Spoolman didn't answer" instead of an empty box ----------
// The open, refreshManageView and the heartbeat's manage section read the open
// location's contents from Spoolman. A read that fails keeps the cards already
// on screen (a fresh open has none, and draws none) and says so in this notice;
// a box that really is empty still draws EMPTY. A slow Spoolman used to answer
// [] here, which drew as an empty box. The notice sits above the contents and
// is made on first use (the modal's template has no slot for it); its look is
// the doubled-head banner's (Group 42.4), Derek's approved warning style.
let _manageShownFor = null;   // the location (upper-cased) whose cards are on screen
const _manageReadNoticeEl = () => {
    let el = document.getElementById('manage-read-notice');
    if (el) return el;
    const anchor = document.getElementById('manage-grid-view');
    if (!anchor || !anchor.parentNode) return null;
    el = document.createElement('div');
    el.id = 'manage-read-notice';
    el.setAttribute('role', 'status');
    el.setAttribute('aria-live', 'polite');
    el.style.cssText = 'display:none; background:#2b2200; color:#ffd54a; border:1px solid #ffd54a;'
        + ' border-radius:6px; padding:8px 12px; margin-bottom:10px; font-weight:bold;';
    anchor.parentNode.insertBefore(el, anchor);
    return el;
};
// Shows the notice for the OPEN location only (a late answer about the previous
// one is ignored, like _renderManagePayload). Returns whether it showed.
const _showManageReadFailure = (id, why, fccSilent = false) => {
    const openId = String((document.getElementById('manage-loc-id') || {}).value || '');
    if (!id || String(id).toUpperCase() !== openId.toUpperCase()) return false;
    const el = _manageReadNoticeEl();
    if (!el) return false;
    const kept = _manageShownFor === openId.toUpperCase();
    el.textContent = (fccSilent ? `⚠️ FCC didn't answer, so what's in ${openId} can't be shown just now.`
        : `⚠️ Spoolman didn't answer, so FCC couldn't check what's in ${openId} just now.`)
        + (kept ? ' These cards are from its last answer.' : '')
        + (fccSilent ? ' This page tries again every few seconds.' : ' It tries again every few seconds.');
    el.title = why ? String(why) : '';
    el.style.display = 'block';
    return true;
};
const _clearManageReadFailure = () => {
    const el = document.getElementById('manage-read-notice');
    if (!el) return;
    el.style.display = 'none';
    el.textContent = '';
    el.title = '';
};
window._showManageReadFailure = _showManageReadFailure;
// The grid (a multi-slot Dryer Box / MMU Slot) or the list, whichever `loc` uses.
const _isGridLoc = (loc) => (loc.Type === 'Dryer Box' || loc.Type === 'MMU Slot') && parseInt(loc['Max Spools']) > 1; // toolhead-type-ok: an MMU unit's slots draw as a grid
const _showManageView = (isGrid) => {
    document.getElementById('manage-grid-view').style.display = isGrid ? 'block' : 'none';
    document.getElementById('manage-list-view').style.display = isGrid ? 'none' : 'block';
};
// A strict contents read: the list, or null when Spoolman didn't answer (the
// route's 502) or the answer wasn't a list. `why` carries the server's words;
// `fccSilent`: FCC itself didn't answer.
const _readContentsStrict = (id) => fetch(`/api/get_contents?id=${encodeURIComponent(id)}&strict=1`)
    .then(r => r.json().then(body => ({ ok: r.ok, body }), () => ({ ok: false, body: null })))
    .then(({ ok, body }) => (ok && Array.isArray(body))
        ? { list: body, why: null }
        : { list: null, why: (body && body.error) || "Spoolman didn't answer" },
    () => ({ list: null, why: "FCC didn't answer", fccSilent: true }));

// --- PRE-FLIGHT PROTOCOL ---
window.openManage = (id) => {
    setProcessing(true);

    const seq = ++window._fccManageOpenSeq;
    const dismissAtStart = window._fccManageDismissSeq;

    const loc = window.fccPlaceRow(id);
    if (!loc && !state.locationsLoaded) {
        // Group 45.8: the first /api/locations load hasn't landed yet (it takes
        // a second or two; the Printer Status widget can be clicked sooner).
        // Park the open: _renderLocationsPayload (inv_core.js) opens it when the
        // load lands. The latest click wins. Bounded, so a load that never comes
        // still says so instead of spinning.
        window._fccPendingManageId = id;
        setTimeout(() => {
            if (window._fccPendingManageId !== id) return;
            window._fccPendingManageId = null;
            setProcessing(false);
            console.warn(`openManage: locations never loaded, so "${id}" could not open`);
            showToast(`Couldn't open ${id}: the location list didn't load. Try again.`, 'warning', 7000);
        }, 10000);
        return;   // the processing spinner stays up while the open is parked
    }
    if (!loc) {
        // A silent bail here is exactly how the dashboard "clicking a Printer
        // Status badge does nothing" regression hid: allLocations was empty on
        // the dashboard (L206 only fetched locations when the manager table was
        // visible). allLocations is now primed at startup + refreshed on
        // inventory:locations-changed (inv_core.js); if the id is STILL missing,
        // say so on screen (Group 71.2: it was a console line only, so the press
        // did nothing a person could see).
        console.warn(`openManage: "${id}" not found in state.allLocations (len=${state.allLocations.length})`);
        setProcessing(false);
        showToast(`Couldn't open ${id || 'that place'}: it isn't in the location list.`, 'warning', 7000);
        return;
    }
    // The row's own spelling from here on: a spool's Location is Spoolman's own text,
    // so its 📍 badge can say "lr-mdb-1" (Group 71.2: it opened nothing).
    id = loc.LocationID;

    // Another place in the same window (a scan under its help, say): the help it had up
    // was about the last place (Group 55 review, R1-8), so it goes.
    const shownId = document.getElementById('manage-loc-id').value;
    if (shownId && String(shownId) !== String(id) && window.fccCloseHelpFor) {
        window.fccCloseHelpFor(document.getElementById('manageModal'));
    }
    window.updateManageTitle(loc);
    document.getElementById('manage-loc-id').value = id;
    const input = document.getElementById('manual-spool-id');
    if (input) input.value = "";

    // 1. Wipe old data
    document.getElementById('slot-grid-container').innerHTML = '';
    document.getElementById('manage-contents-list').innerHTML = '';
    document.getElementById('unslotted-container').innerHTML = '';

    document.getElementById('manage-grid-view').style.display = 'none';
    document.getElementById('manage-list-view').style.display = 'none';
    _clearManageReadFailure();
    _manageShownFor = null;
    // Group 51 review (browser-5): the last box's slots must not answer a
    // CMD:SLOT scan for this one (a failed read draws no grid to replace them).
    state.currentGrid = {};
    state.currentGridClaims = {};
    // Nor may its feeds be saved here, or its toolhead's slots be used: this place's come once its
    // contents are read.
    if (String(shownId) !== String(id)) {
        _feedsClear();
        const feedsSection = document.getElementById('manage-feeds-section');
        if (feedsSection) feedsSection.style.display = 'none';
        if (window.clearQuickSwapSection) window.clearQuickSwapSection();
    }

    const isGrid = _isGridLoc(loc);

    // Group 52.1b: a STRICT read, so a Spoolman blip is "couldn't read" (the
    // route's 502), never [] drawn as an empty box. The modal still opens, with
    // the notice and no cards; the heartbeat's manage section fills them in
    // once Spoolman answers. So does one FCC itself didn't answer: a window
    // already up showed the next place's name over nothing, with the last
    // one's QR code, and its sections didn't come back.
    _readContentsStrict(id)
        .then(({ list: d, why, fccSilent }) => {
            // Group 38.1 — a NEWER openManage superseded this one; it will do
            // the rendering. Rendering stale content here would clobber it.
            if (seq !== window._fccManageOpenSeq) {
                setProcessing(false);
                return;
            }
            if (d) {
                _showManageView(isGrid);
                if (isGrid) renderGrid(d, parseInt(loc['Max Spools']));
                else renderList(d, id);
                _manageShownFor = String(id).toUpperCase();
            } else {
                _showManageReadFailure(id, why, fccSilent);
                // The title's count came from the locations table, which reads
                // zero when Spoolman is down: no "⚠️ EMPTY" beside the notice.
                window.updateManageTitle({ ...loc, Occupancy: '--' });
            }

            renderManagerNav();
            // Phase 2: render the Slot → Toolhead Feeds section if applicable.
            if (window.renderFeedsSection) window.renderFeedsSection(loc);
            // Phase 3: render the Quick-Swap grid if this is a toolhead.
            if (window.renderQuickSwapSection) window.renderQuickSwapSection(loc);
            // Generate QR for specific location
            const safeId = String(id).replace(/['"]/g, '');
            generateSafeQR('manage-loc-qr-mini', 'LOC:' + safeId, 45);
            // Its own code (Group 62.7a): CMD:DONE finishes an audit and commits a bulk
            // move, and scanned while either ran (this window can be open under a
            // hidden panel) it did that instead of closing the window.
            generateSafeQR('qr-modal-done', 'CMD:CLOSE', 58);

            // Prime the Hash to prevent "First Pulse Wiggle". Nothing drawn (a
            // read that failed): no hash, so the first answer renders.
            const bufHash = state.heldSpools.map(s => s.id).join(',');
            state.lastLocRenderHash = d ? `${JSON.stringify(d)}|${bufHash}` : null;

            setProcessing(false);
            // Group 38.1 — the modal was dismissed while this fetch was in
            // flight. The render above still ran (harmless, and it leaves the
            // content warm for the next open), but re-showing here would
            // resurrect a modal the user already closed — and nothing would
            // ever close it again. That was the flake.
            if (window._fccManageDismissSeq !== dismissAtStart) return;
            modals.manageModal.show();
        })
        .catch(e => {
            console.error(e);
            setProcessing(false);
            showToast("Failed to load location data", "error");
        });
};

// Breadcrumb for chained manage views. When the user clicks e.g. "Edit Full
// Bindings" from a toolhead, openManage re-renders onto the dryer box but the
// user's mental model is "I went deeper into a flow" — closeManage should
// pop back to the toolhead, not drop to the locations list.
//
// Stack discipline:
// - Push only when we're navigating inside an already-open manage modal.
//   Pushing on a fresh open from the locations list would mistakenly
//   resurrect whatever location the user was looking at last session.
// - On a real close (empty stack), clear the manage-loc-id value so the
//   NEXT fresh open has no stale previous to push onto the stack.
window.manageNavStack = window.manageNavStack || [];
window._fccPoppingBreadcrumb = false;

(function _installManageBreadcrumb() {
    const original = window.openManage;
    if (!original || original._fcc_wrapped) return;
    const wrapped = (id) => {
        if (!window._fccPoppingBreadcrumb) {
            const modalEl = document.getElementById('manageModal');
            const modalOpen = !!(modalEl && modalEl.classList.contains('show'));
            const prev = document.getElementById('manage-loc-id');
            const prevId = prev ? prev.value : '';
            // Only push when we're *already inside* the manage modal and
            // navigating to a different location. First-opens from the
            // locations list must NOT push — otherwise closing the modal
            // after the next unrelated open would re-surface a stale view.
            // A place FCC has no row for isn't opened, so it is no step deeper: the open
            // one went on its own way back, and the next ✕ drew it again (Group 71's review).
            if (modalOpen && prevId && String(prevId).toUpperCase() !== String(id).toUpperCase()
                && window.fccPlaceRow(id)) {
                window.manageNavStack.push(prevId);
            }
        }
        return original(id);
    };
    wrapped._fcc_wrapped = true;
    window.openManage = wrapped;
})();

window.closeManage = () => {
    while (window.manageNavStack && window.manageNavStack.length > 0) {
        const back = window.manageNavStack.pop();
        // One deleted meanwhile can't be opened: the one before it, else the close.
        if (back && window.fccPlaceRow(back)) {
            window._fccPoppingBreadcrumb = true;
            try { window.openManage(back); }
            finally { window._fccPoppingBreadcrumb = false; }
            return;
        }
    }
    // Real close: reset breadcrumb state so the NEXT fresh open doesn't
    // inherit a stale previous id.
    window.manageNavStack = [];
    const prev = document.getElementById('manage-loc-id');
    if (prev) prev.value = '';
    // Group 38.1 — record the dismissal SYNCHRONOUSLY, here and not only in the
    // `hidden.bs.modal` handler below: that event trails `hide()` by the
    // ~460 ms fade, and a fetch resolving inside that window would otherwise
    // still see an unchanged counter and re-show the modal mid-dismissal.
    window._fccManageDismissSeq++;
    modals.manageModal.hide();
    fetchLocations();
};

// Bootstrap's own dismiss paths bypass closeManage entirely, which is
// a problem when we're mid-breadcrumb: a naive close wipes the stack
// and drops the user out to the locations list instead of popping back
// to the previous view.
//
// Strategy:
// - For Escape specifically, intercept at the modal element (capture
//   phase, before Bootstrap's handler) and route through closeManage so
//   the breadcrumb pops exactly like the X button would.
// - For ANY other hide path (backdrop click if enabled, programmatic
//   .hide(), the final .hide() inside closeManage itself), listen for
//   hidden.bs.modal and do the state cleanup. Respect the pop flag so
//   we don't wipe state mid-pop.
document.addEventListener('DOMContentLoaded', () => {
    const modalEl = document.getElementById('manageModal');
    if (!modalEl) return;

    // Document-level Escape handler for the manage-modal flow and a
    // fallback dismisser for other visible Bootstrap modals.
    //
    // Why this exists: Bootstrap 5 attaches its own keyboard-dismiss
    // handler to each modal element, but when modals are stacked (user
    // opens Location List → clicks into a Toolhead/manage modal on top),
    // closing the top one doesn't always restore focus cleanly to the
    // modal beneath. Subsequent Escape presses fire on <body> and
    // Bootstrap's per-modal handler never sees them, so the user gets
    // stuck on the locations list with no keyboard way out.
    //
    // Strategy (Group 62.4: an Escape reaches only the window on top):
    //   - If manageModal is the window on top, preempt Bootstrap and route
    //     through closeManage so the breadcrumb pops instead of wiping.
    //   - Another window on top (a spool's or a filament's window over a
    //     place's, Edit Filament, the QR view) answers its own Escape: with the
    //     focus inside it, its own handlers hear this one; with the focus on the
    //     page, the Escape is handed to it, as if the focus were there. This
    //     handler hears every Escape first (the document, capture phase), and it
    //     used to close a place's window open anywhere underneath, and to hide
    //     the top window past its own Escape code (Edit Filament's "Close
    //     without saving?").
    document.addEventListener('keydown', (e) => {
        if (e.key !== 'Escape') return;

        // Overlays carve-out: if an inline overlay is visible anywhere,
        // let its own listener handle Escape first.
        // Group 15 — any mountOverlay-mounted element is only in DOM while open;
        // its presence alone is the carve-out signal. Pre-Group-15 overlays
        // (bind-picker, shortcuts) still rely on display:block.
        if (document.querySelector('[data-overlay-mount="1"]')) return;
        const pickerOv = document.getElementById('fcc-bind-picker-overlay');
        if (pickerOv && pickerOv.style.display === 'block') return;
        const shortcutsOv = document.getElementById('fcc-shortcuts-overlay');
        if (shortcutsOv && shortcutsOv.style.display === 'block') return;
        // Input carve-out: native clear/blur wins inside editable fields.
        const tag = (e.target && e.target.tagName) || '';
        if (tag === 'INPUT' || tag === 'TEXTAREA' || (e.target && e.target.isContentEditable)) return;

        // The window on top: the highest z-index (the page gives each window it
        // shows one above the open ones, inv_core.js). The global search is a window
        // too (a Bootstrap offcanvas, z 1090; the review of Group 62): over a place's
        // window, an Escape with the keyboard in it closed the place's window, and the
        // search stayed open. It slides 0.3 s each way (the second review): sliding in
        // (`showing`) it is on top already, and the Escape waits, since its hide() in
        // the slide leaves it half shown (it closed the place's window under it);
        // sliding out (`show hiding`) it is no window, and the Escape is the next one's
        // (it was handed to the closing search, and did nothing).
        if (document.querySelector('.offcanvas.showing')) {
            e.preventDefault();
            e.stopImmediatePropagation();
            return;
        }
        const shown = Array.from(document.querySelectorAll('.modal.show, .offcanvas.show:not(.hiding)'));
        if (shown.length === 0) return;
        const topmost = shown.reduce((a, b) => {
            const za = parseInt(getComputedStyle(a).zIndex || '0', 10) || 0;
            const zb = parseInt(getComputedStyle(b).zIndex || '0', 10) || 0;
            return zb > za ? b : a;
        });

        // Manage-modal priority path: breadcrumb pop or close, only when it is on top.
        if (topmost === modalEl) {
            e.preventDefault();
            e.stopImmediatePropagation();
            window.closeManage();
            return;
        }

        // Another window on top answers its own Escape. With the focus inside it,
        // its own handlers hear this one (Bootstrap's dismiss, a guard of its own).
        if (topmost.contains(e.target)) return;
        // With the focus on the page they would hear nothing (Bootstrap's own
        // handler sits on the window), so the Escape is handed to it: a window
        // that opted out of keyboard dismissal (data-bs-keyboard="false") still
        // runs its own Escape code, and only that window's.
        e.preventDefault();
        e.stopImmediatePropagation();
        topmost.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
    }, true);

    modalEl.addEventListener('hidden.bs.modal', () => {
        // If we're mid-breadcrumb-pop, openManage is about to re-render
        // the previous view. Don't wipe state — the pop flow manages it.
        if (window._fccPoppingBreadcrumb) return;

        // Group 38.1 — catch-all for every dismiss path that does NOT route
        // through closeManage (the X button, backdrop click, a programmatic
        // .hide() elsewhere, Bootstrap's own handler). Placed after the pop
        // guard on purpose: a breadcrumb pop is not a dismissal, and must
        // leave its freshly-issued openManage free to show normally.
        window._fccManageDismissSeq++;

        // Clear breadcrumb state so the next fresh open doesn't inherit
        // stale context.
        window.manageNavStack = [];
        const prev = document.getElementById('manage-loc-id');
        if (prev) prev.value = '';
        // Dismiss any inline overlays that live inside the manage modal.
        if (window.closeQuickswapConfirm) {
            try { window.closeQuickswapConfirm(); } catch (e) { /* noop */ }
        }
        if (window.closeBindSlotPicker) {
            try { window.closeBindSlotPicker(); } catch (e) { /* noop */ }
        }
    });
});

// ---------------------------------------------------------------------------
// Phase 2: Slot → Toolhead Feeds (Dryer Box only)
// ---------------------------------------------------------------------------

// Every printer's toolheads, once read (window.fccPrinterMap, inv_core.js).
state.printerMap = state.printerMap || null;

// Best-effort PrusaLink state probe for a given toolhead location (e.g.
// "CORE1-M0"). Resolves to null on any failure (fail-open — UI should
// proceed normally). Used by the "warn before reassigning during an
// active print" pre-check in doAssign and the Quick-Swap confirm overlay.
//
// Diagnostic logging is deliberately on a conditional so users chasing
// "why is the banner not showing?" can flip it with:
//   window.FCC_DEBUG_ACTIVE_PRINT = true
// in the DevTools console and rerun the swap. Leaves production quiet.
window.FCC_DEBUG_ACTIVE_PRINT = window.FCC_DEBUG_ACTIVE_PRINT || false;
// Group 39.3: a wrapper over window.fetchPrinterStateDetailed (inv_core.js),
// kept because its null means both "idle" and "couldn't ask", which the banner
// logic of its callers relies on. New code reads the detailed answer.
window.fetchPrinterStateForToolhead = (toolheadLocId) => {
    const dbg = (...args) => { if (window.FCC_DEBUG_ACTIVE_PRINT) console.log('[active-print probe]', ...args); };
    if (!toolheadLocId) { dbg('no toolhead id, skipping'); return Promise.resolve(null); }
    dbg('querying', toolheadLocId);
    return window.fetchPrinterStateDetailed(toolheadLocId).then(d => {
        dbg('response for', toolheadLocId, d);
        if (!d || !d.active) return null;
        return { state: d.state || 'ACTIVE', printer_name: d.printer_name || toolheadLocId };
    });
};

// Render a searchable combobox backed by a native <select> so existing
// save logic (reading .feeds-select.value) keeps working. The text input
// filters a dropdown list; Arrow/Enter/Escape drive selection; clicking
// outside closes the list. Options are labeled "XL-1 — Toolhead 1 on 🦝 XL"
// (no more cryptic "pos #").
const _printerSentinelOptions = (printers) => {
    // Derive PRINTER:<id> sentinel options — one per printer. The id is the
    // shared prefix of that printer's toolhead LocationIDs (e.g. XL-1, XL-2
    // → "XL"). Slots bound to a sentinel are "staged for this printer" and
    // skip auto-deploy (see perform_smart_move).
    const opts = [];
    Object.keys(printers).sort().forEach(printerName => {
        const entries = printers[printerName] || [];
        if (!entries.length) return;
        const firstId = String(entries[0].location_id || '').toUpperCase();
        const prefix = firstId.includes('-') ? firstId.split('-', 1)[0] : firstId;
        if (!prefix) return;
        const sentinel = `PRINTER:${prefix}`;
        opts.push({
            value: sentinel,
            label: `${sentinel} — Printer Pool (${printerName})`,
            search: `printer pool staging ${prefix} ${printerName}`.toLowerCase(),
            printer: printerName,
        });
    });
    return opts;
};

// What a slot can feed: nothing, a toolhead, or a printer's pool. `target`, the slot's own feed, is
// among them whatever it is: one no printer has any more drew as "— None", and Save cleared it.
const _feedsOptions = (printers, target) => {
    const opts = [{ value: '', label: '— None (staging / drying)', search: 'none staging drying' }];
    Object.keys(printers).sort().forEach(printerName => {
        (printers[printerName] || []).forEach(e => {
            opts.push({
                value: e.location_id,
                label: `${e.location_id} — Toolhead ${e.position + 1} on ${printerName}`,
                search: `${e.location_id} ${printerName} toolhead ${e.position + 1}`.toLowerCase(),
            });
        });
    });
    opts.push(..._printerSentinelOptions(printers));
    if (target && !opts.some((o) => o.value.toUpperCase() === target)) {
        opts.push({ value: target, label: `${target} — not a toolhead FCC knows`, search: target.toLowerCase() });
    }
    return opts;
};

const buildFeedsCombobox = (slotNo, optionList, currentTarget) => {
    // A slot, a toolhead's id and a printer's name are text here (Group 71.2).
    const esc = window.escHtml || ((s) => s);
    const slot = esc(slotNo);
    const comboId = `feeds-combo-${slot}`;
    // Preserve a hidden <select> so window.saveFeedsSection keeps working.
    const selOpts = optionList.map(o => {
        const sel = o.value.toUpperCase() === currentTarget ? ' selected' : '';
        return `<option value="${esc(o.value)}"${sel}>${esc(o.label)}</option>`;
    }).join('');

    const currentLabel = (optionList.find(o => o.value.toUpperCase() === currentTarget)
        || optionList[0]).label;

    return `
        <div class="d-flex align-items-center gap-2 feeds-row" data-slot="${slot}">
            <span class="badge bg-info text-dark fw-bold px-2 py-2"
                  style="min-width:72px; font-size:1rem;">Slot ${slot}</span>
            <div class="feeds-combo position-relative flex-grow-1" data-slot="${slot}" id="${comboId}">
                <input type="text" class="form-control bg-black text-white border-info fw-bold feeds-combo-input"
                    data-slot="${slot}"
                    value="${esc(currentLabel)}"
                    style="font-size:1.05rem;"
                    placeholder="Search toolheads…" autocomplete="off">
                <div class="feeds-combo-list position-absolute w-100 bg-dark border border-info rounded mt-1 shadow"
                     data-slot="${slot}"
                     style="display:none; z-index:1050; max-height:260px; overflow-y:auto;">
                </div>
                <select class="feeds-select d-none" data-slot="${slot}">${selOpts}</select>
            </div>
        </div>`;
};

const _comboHydrate = (slot, options) => {
    const host = document.getElementById(`feeds-combo-${slot}`);
    if (!host) return;
    const esc = window.escHtml || ((s) => s);
    const input = host.querySelector('.feeds-combo-input');
    const list = host.querySelector('.feeds-combo-list');
    const sel = host.querySelector('.feeds-select');
    let byArrows = false;      // the lit row is the arrows' pick, not the mouse passing over it

    const label = () => (options.find((o) => o.value === sel.value) || options[0]).label;
    const open = () => { list.style.display = 'block'; };
    // However the list closes, the box says the toolhead its slot has: the one a Save sends.
    const close = () => { list.style.display = 'none'; clearKb(); input.value = label(); };
    const clearKb = () => { byArrows = false; list.querySelectorAll('.kb-active').forEach(el => el.classList.remove('kb-active')); };
    const light = (el) => { clearKb(); byArrows = true; el.classList.add('kb-active'); el.scrollIntoView({ block: 'nearest' }); };

    const filter = (q) => {
        byArrows = false;      // the row they lit goes with the list it was in
        const needle = (q || '').trim().toLowerCase();
        const matches = !needle ? options : options.filter(o => o.search.includes(needle));
        list.innerHTML = matches.map(o => `
            <div class="feeds-combo-item px-3 py-2 text-light fw-bold" data-value="${esc(o.value)}"
                 style="cursor:pointer; font-size:1rem;">${esc(o.label)}</div>`).join('');
        Array.from(list.querySelectorAll('.feeds-combo-item')).forEach(el => {
            el.addEventListener('click', () => take(el));
            el.addEventListener('mouseenter', (e) => {
                if (window.fccMouseMoved(e)) { clearKb(); el.classList.add('kb-active'); }
            });
        });
        if (!matches.length) {
            list.innerHTML = '<div class="text-warning px-3 py-2 small">No matches</div>';
        }
    };

    // Takes a row of the list; with none, the box keeps the toolhead it has: one only looked at took
    // "— None", the first row, and the next Save cleared the slot's feed.
    const take = (row) => { if (row) sel.value = row.dataset.value; close(); };
    const typed = () => input.value !== label();
    // The row that what is typed names, alone: a whole id is that toolhead's, though XL-10 and its
    // printer's pool hold "xl-1" in their names too.
    const named = () => {
        if (!typed()) return null;
        const rows = Array.from(list.querySelectorAll('.feeds-combo-item'));
        const id = input.value.trim().toLowerCase();
        return rows.find((row) => id && row.dataset.value.toLowerCase() === id) || (rows.length === 1 ? rows[0] : null);
    };

    // Every toolhead until something is typed; a box come back to half-way goes on from there.
    const show = () => { filter(typed() ? input.value : ''); open(); };
    input.addEventListener('focus', show);
    input.addEventListener('input', show);
    // What is typed takes the place of the toolhead's name, after a click as after a Tab.
    input.addEventListener('click', () => {
        if (list.style.display === 'none') show();
        if (!typed() && input.selectionStart === input.selectionEnd) input.select();
    });
    // Leaving the box, by a Tab or a press elsewhere (💾 Save's too), takes the row the arrows lit, or
    // what was typed when it names one toolhead alone. The mouse resting on the list picks nothing.
    input.addEventListener('blur', () => {
        if (document.activeElement === input) return;      // the whole browser window lost the keyboard
        take(byArrows ? list.querySelector('.kb-active') : named());
    });
    // A press on the list leaves the keyboard in the box.
    list.addEventListener('mousedown', (e) => e.preventDefault());
    input.addEventListener('keydown', (e) => {
        // Escape closes the dropdown only (when open) — handled BEFORE the
        // empty-list guard below so a "No matches" filter can still be escaped
        // out of WITHOUT the Escape bubbling to the manage modal (Bootstrap
        // would otherwise dismiss the whole Location Manager). stopPropagation
        // is the cure; matches the inv_quickswap bind-picker ordering.
        if (e.key === 'Escape' && list.style.display !== 'none') {
            e.preventDefault();
            e.stopPropagation();
            close();
            input.blur();
            return;
        }
        if (list.style.display === 'none') return;
        const items = Array.from(list.querySelectorAll('.feeds-combo-item'));
        if (!items.length) return;
        const idx = items.findIndex(el => el.classList.contains('kb-active'));
        if (e.key === 'ArrowDown') {
            e.preventDefault();
            light(items[(idx + 1) % items.length]);
        } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            light(items[(idx > 0 ? idx : items.length) - 1]);
        } else if (e.key === 'Enter') {
            e.preventDefault();
            take(items[idx] || named() || (typed() ? items[0] : null));
        }
    });
};

// A label scanned while a slot's box has the keyboard is a scan, as anywhere in this window, and the
// box says its toolhead again: it stayed there ("No matches") and went nowhere.
if (window.installFieldScanCapture) {
    window.installFieldScanCapture({ labels: true, match: (el) => !!el.classList && el.classList.contains('feeds-combo-input') });
}

// Save sends every slot as the section shows it, so the section shows a box's feeds only once they
// are read, whole, and until then there is nothing to save. A read that failed drew every slot as
// "— None", and one with no answer left the feeds of the box opened before it: Save wrote those.
let _feedsOf = null;       // the box whose feeds are on screen
let _feedsReads = 0;       // the newest read; an older one's answer draws nothing
const _feedsSaves = new Map();      // a box → its Save, until it is answered: one at a time

const _feedsClear = (html = '') => {
    _feedsOf = null;
    _feedsReads += 1;
    const rows = document.getElementById('feeds-rows');
    if (rows) rows.innerHTML = html;
    document.querySelectorAll('input[name="feeds-slot-order"]').forEach((r) => { r.checked = false; });
    _feedsUsable(false);
};
const _feedsUsable = (on) => ['feeds-save-btn', 'feeds-slot-order-ltr', 'feeds-slot-order-rtl'].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.disabled = !on;
});

// `loc`'s feeds read and drawn, or why they couldn't be, with a Try again. Resolves whether it drew
// (false: another box, or a newer read, has the section now).
const _feedsRead = (loc, maxSlots) => {
    const id = loc.LocationID, esc = window.escHtml || String;
    _feedsClear(`<div class="text-light" role="status" style="font-size:1rem;">Reading ${esc(id)}'s feeds…</div>`);
    const read = _feedsReads;
    // After its own Save, when one is out (the box opened again meanwhile): read before that landed,
    // they were the old ones, drawn over what was saved.
    return Promise.resolve(_feedsSaves.get(id)).then(() => Promise.all([
        window.fccPrinterMap(true),
        window.fccRead(`/api/dryer_box/${encodeURIComponent(id)}/bindings`, `${id}'s feeds can't be shown`),
    ])).then(([map, box]) => {
        if (read !== _feedsReads) return false;
        const rows = document.getElementById('feeds-rows');
        const why = box.why || map.why;
        if (why) {
            rows.innerHTML = `<div class="fcc-feeds-unread" role="status">⚠️ ${esc(why)} Save is off until they are read.
                <button type="button" class="btn btn-sm btn-outline-info ms-1">↻ Try again</button></div>`;
            rows.querySelector('button').onclick = window.fccClosingClick(() => {
                // The button goes with its notice: a keyboard that was on it stays in the section.
                window.fccFocusQuietly(rows);
                _feedsRead(loc, maxSlots);
            });
            return true;
        }
        const targets = box.body.slot_targets || {};
        // The slots this page counts, and any other that feeds something (the box's Max Spools was
        // changed): a Save clears each one it doesn't send.
        const counted = Array.from({ length: maxSlots }, (_, i) => String(i + 1));
        const fed = Object.keys(targets).filter((slot) => targets[slot]);
        const slots = [...new Set([...counted, ...fed])].map((slot) => {
            const target = String(targets[slot] || '').toUpperCase();
            return { slot, target, options: _feedsOptions(map.printers, target) };
        });
        rows.innerHTML = slots.map((s) => buildFeedsCombobox(s.slot, s.options, s.target)).join('');
        slots.forEach((s) => _comboHydrate(s.slot, s.options));
        const order = String(box.body.slot_order || 'ltr').toLowerCase() === 'rtl' ? 'rtl' : 'ltr';
        const radio = document.getElementById(`feeds-slot-order-${order}`);
        if (radio) radio.checked = true;
        _feedsOf = id;
        _feedsUsable(true);
        return true;
    });
};

const renderFeedsSection = (loc) => {
    const section = document.getElementById('manage-feeds-section');
    if (!section) return;
    // One-shot, this window's: "Edit Full Bindings" (a toolhead's window, the slot picker) opens
    // the Feeds with it.
    const expand = !!window._fccAutoExpandFeeds;
    window._fccAutoExpandFeeds = false;
    _feedsClear();

    if (loc.Type !== 'Dryer Box') {
        section.style.display = 'none';
        return;
    }
    section.style.display = 'block';

    document.getElementById('feeds-body').style.display = 'none';
    document.getElementById('feeds-toggle-btn').innerText = 'Show';
    document.getElementById('feeds-status').innerText = '';

    const maxSlots = parseInt(loc['Max Spools']) || 0;
    if (maxSlots <= 0) {
        document.getElementById('feeds-rows').innerHTML =
            '<div class="text-warning fw-bold" style="font-size:1rem;">This location has Max Spools of 0 — no slots to bind.</div>';
        return;
    }

    _feedsRead(loc, maxSlots).then((drawn) => {
        if (!drawn || !expand) return;
        document.getElementById('feeds-body').style.display = 'block';
        document.getElementById('feeds-toggle-btn').innerText = 'Hide';
        // Let the layout settle before scrolling so the target has its final height.
        requestAnimationFrame(() => section.scrollIntoView({ block: 'start', behavior: 'smooth' }));
    });
};

window.toggleFeedsSection = () => {
    const body = document.getElementById('feeds-body');
    const btn = document.getElementById('feeds-toggle-btn');
    if (!body || !btn) return;
    const hidden = body.style.display === 'none' || !body.style.display;
    body.style.display = hidden ? 'block' : 'none';
    btn.innerText = hidden ? 'Hide' : 'Show';
};

window.saveFeedsSection = () => {
    const locId = document.getElementById('manage-loc-id').value;
    if (!locId || _feedsOf !== locId || _feedsSaves.has(locId)) return;      // nothing of this box's to save (the button is off)
    const status = document.getElementById('feeds-status');
    const button = document.getElementById('feeds-save-btn');
    button.disabled = true;
    // Said under the button only while the section it was pressed in is up: a late answer said
    // "✅ Saved" under the next box, or under this one's old feeds. The toasts name the box.
    const drawn = _feedsReads;
    const here = () => drawn === _feedsReads && document.getElementById('manage-loc-id').value === locId;      // '' once closed
    const say = (tone, words) => {
        if (!here()) return;
        status.className = `flex-grow-1 fw-bold text-${tone}`;
        status.innerText = words;
    };
    // What to do about a Save with no answer: once its section is gone, these feeds are only in FCC.
    const again = (what, box = locId) => (here() ? `Save again to send ${what} again.` : `Open ${box}'s Feeds to see what FCC has.`);
    say('info', 'Saving…');

    // Collect slot_targets from all hidden <select> elements inside the
    // combobox wrappers. Empty-string values map to None.
    const selects = document.querySelectorAll('#feeds-rows select.feeds-select');
    const slot_targets = {};
    selects.forEach(sel => {
        const slot = sel.dataset.slot;
        const val = sel.value;
        slot_targets[slot] = val || null;
    });

    // Capture the slot-order radio selection so we can fire a parallel
    // PUT. Keeping bindings and slot_order on separate endpoints means one
    // can succeed even if the other fails validation.
    const orderRadio = document.querySelector('input[name="feeds-slot-order"]:checked');
    const order = orderRadio ? orderRadio.value : 'ltr';

    // Group 38.6a — this slot_order PUT used to fire in the SAME tick as the
    // bindings PUT below, and the two silently raced.
    //
    // Both endpoints are whole-file read-modify-write on locations.json, and
    // `set_dryer_box_slot_order` copies the ENTIRE extra dict — slot_targets
    // included (locations_db.py:1549-1551). locations_db.py holds no lock of
    // any kind, and Flask runs threaded. So the interleave was: slot_order
    // reads the pre-edit row → bindings writes the new targets and returns
    // 200 → slot_order writes its stale snapshot back, reverting the binding
    // the user just saved. The UI reported "✅ Saved" the whole time.
    //
    // That is the captured 38.6a failure verbatim: `#feeds-status` contained
    // "Saved" and the API read back the OLD target
    // (flake-traceback-2026-08-03.txt — `assert 'XL-1' == 'XL-2'`).
    //
    // Sequencing slot_order AFTER the bindings write settles removes the
    // interleave: it now always reads a row that already contains the new
    // slot_targets, so writing the whole extra back is a no-op for them.
    // Group 67.3: a refused slot order used to read as saved. This never read
    // the answer (a 400 changed the cached order just the same) and swallowed a
    // request that got no answer, so the box looked turned until a reload. Now a
    // refusal keeps the cached order, and says why under the Feeds buttons
    // (beneath what the bindings save said) and in a 7 s toast; the server
    // writes the refusal's Activity Log line. No answer is said the same way,
    // with a log line from here.
    const slotOrderNotSaved = (why) => {
        const before = status.innerText && status.innerText !== 'Saving…' ? `${status.innerText}\n` : '';
        say(status.className.includes('text-danger') ? 'danger' : 'warning', `${before}⚠️ ${why}`);
        showToast(`❌ ${why}`, 'error', 7000);
    };
    const putSlotOrder = () => window.fetchT(`/api/dryer_box/${encodeURIComponent(locId)}/slot_order`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ order }),
    }).then(async (r) => {
        let body = null;
        try { body = await r.json(); } catch (e) { body = null; }
        if (!r.ok) {
            const words = body && typeof body.msg === 'string' && body.msg.trim() ? body.msg.trim()
                : `FCC answered HTTP ${r.status}, so ${locId}'s slot order wasn't saved.`;
            slotOrderNotSaved(words);
            return;
        }
        // Update the cached location so next renderGrid tick picks up the new order
        // without a full reload.
        const saved = body && (body.order === 'ltr' || body.order === 'rtl') ? body.order : order;
        const locRow = state.allLocations.find(l => l.LocationID === locId);
        if (locRow) {
            locRow.extra = locRow.extra || {};
            locRow.extra.slot_order = saved;
        }
        // Bust the anti-wiggle content-hash cache so refreshManageView actually
        // rerenders — the location's contents haven't changed, only its render
        // order, so the cache would otherwise early-exit and leave the stale
        // LTR/RTL layout on screen until the user closed and reopened the modal.
        state.lastLocRenderHash = null;
        if (window.refreshManageView) window.refreshManageView(locId);
    }, () => {
        // Only the request itself: an error drawing the saved order isn't "no answer". The
        // review of Group 67 (B5): with no answer FCC can't tell whether it was saved, and
        // saving it again is safe (it sets the order, whatever it was); (B3) the place id is
        // outside text in an Activity Log line, which draws as HTML.
        const why = (box) => `FCC didn't answer, so it can't tell whether ${box}'s slot order was saved. ${again('it', box)}`;
        slotOrderNotSaved(why(locId));
        if (window.logClientEvent) window.logClientEvent(`⚠️ ${why((window.escHtml || String)(locId))}`, 'WARNING');   // log-text-ok: its one name is escaped
    }).catch((e) => { console.error(e); });

    _feedsSaves.set(locId, window.fetchT(`/api/dryer_box/${encodeURIComponent(locId)}/bindings`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ slot_targets }),
    })
        // Group 67.3: an answer that isn't JSON (an error page) is no "network error".
        .then(async r => {
            try { return { ok: r.ok, body: await r.json() }; } catch (e) {
                return { ok: false, body: { msg: `FCC answered HTTP ${r.status}, so ${locId}'s feeds weren't saved.` } };
            }
        })
        .then(({ ok, body }) => {
            if (ok) {
                const count = Object.keys(body.slot_targets || {}).length;
                const warnings = body.warnings || [];
                if (warnings.length) {
                    const wTxt = warnings.map(w => `⚠️ Slot ${w.slot} → ${w.target}: ${w.reason}`).join('\n');
                    say('warning', `Saved ${count} binding(s) — ${warnings.length} warning(s)\n${wTxt}`);
                    showToast(`⚠️ Saved feeds for ${locId} with ${warnings.length} warning(s) — see log`, 'warning', 7000);
                } else {
                    say('success', `✅ Saved ${count} binding(s)`);
                    showToast(`🔗 Saved feeds for ${locId}`, 'success', 2500);
                }
            } else {
                const why = window.fccFeedsRefused(body);
                say('danger', why);
                showToast(`❌ ${body.msg ? why : `${locId}'s feeds weren't saved: ${why}`}`, 'error', 7000);
            }
        })
        .catch(e => {
            console.error(e);
            // The review of Group 67 (B5): with no answer FCC can't tell whether they were
            // saved, and saving again is safe (the Save sends every slot's feed); (B3) the
            // place id and the error's words escaped for the Activity Log.
            say('danger', `FCC didn't answer, so it can't tell whether the feeds were saved. ${again('them')}`);
            showToast(`❌ FCC didn't answer, so it can't tell whether the feeds for ${locId} were saved. ${again('them')}`, 'error', 7000);
            const _e = window.escHtml || String;
            if (window.logClientEvent) window.logClientEvent(
                `❌ Feeds for ${_e(locId)}: FCC didn't answer, so it can't tell whether they were saved `
                + `(${_e(e && e.message ? e.message : 'connection failed')}).`,
                'ERROR'
            );
        })
        // Group 38.6a — only now, with the bindings write already landed, is
        // it safe to run slot_order's whole-file read-modify-write. Runs on
        // the failure path too: slot order is an independent user preference,
        // not part of the binding payload.
        .finally(putSlotOrder)
        .finally(() => {
            _feedsSaves.delete(locId);
            if (!here()) return;
            button.disabled = false;
            if (document.activeElement === document.body) window.fccFocusQuietly(button);      // it left with the press
        }));
};

window.renderFeedsSection = renderFeedsSection;

// L28 polling guard: see updateLogState in inv_core.js for rationale.
// refreshManageView is invoked on a 5s sync-pulse while the manage modal
// is open; without this guard, a slow get_contents stacked subsequent
// ticks on top of itself.
//
// L206: render path extracted to _renderManagePayload so the bulk-pulse
// dispatcher can hand pre-fetched contents in without an extra fetch.
let _refreshManageViewInflight = false;
// 21.2 self-heal: the manage-view QR codes are generated in rAF-deferred
// passes (renderList/renderGrid → generateSafeQR, itself double-rAF'd). If a
// competing render (eject re-render racing the 5s sync-pulse, locations-changed
// fan-out, etc.) supersedes a render between its innerHTML swap and its QR
// fill, the placeholders can be left blank — and because every later pulse
// early-returns on the anti-wiggle hash below, they'd stay blank until the
// underlying data changes (the reported "card refreshes but QR codes don't
// reload" on an XL toolhead eject). This sweep re-fills only EMPTY qr-pick/
// print/trash placeholders, reconstructing each QR's text from the card's
// data-spool-id, so a dropped pass recovers within one pulse. No-op when every
// QR is already drawn (the common case) and never touches a filled node.
const _ensureManageQRsFilled = () => {
    const list = document.getElementById('manage-contents-list');
    if (!list) return;
    list.querySelectorAll('[data-spool-id]').forEach((card) => {
        const sid = card.getAttribute('data-spool-id');
        if (!sid) return;
        card.querySelectorAll("[id^='qr-pick-'],[id^='qr-print-'],[id^='qr-trash-']").forEach((div) => {
            if (div.querySelector('canvas,img,table')) return; // already drawn
            let text = null;
            if (div.id.startsWith('qr-pick-')) text = window.fccSpoolCardQr(sid);
            else if (div.id.startsWith('qr-print-')) text = 'CMD:PRINT:' + sid;
            else if (div.id.startsWith('qr-trash-')) text = 'CMD:TRASH:' + sid;
            if (text) generateSafeQR(div.id, text, 70);
        });
    });
};
window._ensureManageQRsFilled = _ensureManageQRsFilled;

const _renderManagePayload = (id, d) => {
    // A late pulse or refreshManageView fetch for the PREVIOUS location must not
    // paint over the one now open: its DEPOSIT card would deposit into the old
    // location (Group 46 review). The pulse upper-cases the id, hence the compare.
    const openId = (document.getElementById('manage-loc-id') || {}).value || '';
    if (String(id).toUpperCase() !== String(openId).toUpperCase()) return false;
    const loc = window.fccPlaceRow(id);
    if (!loc) return false;
    // Group 52.1b: a real answer (an empty box too) ends "Spoolman didn't
    // answer", and shows the contents view an open whose read failed left hidden.
    _clearManageReadFailure();
    const isGrid = _isGridLoc(loc);
    _showManageView(isGrid);
    _manageShownFor = String(openId).toUpperCase();
    // --- NO WIGGLE CHECK ---
    const bufHash = state.heldSpools.map(s => s.id).join(',');
    const contentHash = JSON.stringify(d);
    const newHash = `${contentHash}|${bufHash}`;
    if (state.lastLocRenderHash === newHash) {
        // DOM is unchanged — but a prior render may have dropped its QR pass.
        // Self-heal any blank placeholders rather than skipping outright (21.2).
        _ensureManageQRsFilled();
        return true;
    }
    state.lastLocRenderHash = newHash;
    // -----------------------
    window.updateManageTitle(loc, d);
    renderManagerNav();
    if (isGrid) renderGrid(d, parseInt(loc['Max Spools']));
    else renderList(d, loc.LocationID);
    return true;
};
window._renderManagePayload = _renderManagePayload;

window.refreshManageView = (id) => {
    const loc = window.fccPlaceRow(id);
    if (!loc) return false;
    if (_refreshManageViewInflight) return true;
    _refreshManageViewInflight = true;

    // Group 52.1b: strict, like the open. A read that fails keeps the cards on
    // screen and says Spoolman didn't answer; it no longer redraws them empty.
    fetch(`/api/get_contents?id=${encodeURIComponent(id)}&strict=1`)
        .then(r => r.json().then(body => ({ ok: r.ok, body }), () => ({ ok: false, body: null })))
        .then(({ ok, body }) => {
            if (ok && Array.isArray(body)) _renderManagePayload(id, body);
            else _showManageReadFailure(id, (body && body.error) || "Spoolman didn't answer");
        })
        .catch(e => console.warn("refreshManageView failed:", e))
        .finally(() => { _refreshManageViewInflight = false; });
    return true;
};

// --- RED ZONE: NAV DECK ---
const renderManagerNav = () => {
    const n = document.getElementById('loc-mgr-nav-deck');
    if (!n) return;

    if (state.heldSpools.length > 0) {
        n.style.display = 'flex';
        const curItem = state.heldSpools[0];
        const prevItem = state.heldSpools.length > 1 ? state.heldSpools[state.heldSpools.length - 1] : null;
        const nextItem = state.heldSpools.length > 1 ? state.heldSpools[1] : null;
        const curStyle = getFilamentStyle(curItem.color, curItem.color_direction || 'longitudinal');
        const esc = window.escHtml || ((s) => s);
        const curInfo = window.SpoolCardBuilder.getRichInfo(curItem);   // the cards' own words (Group 71.1)
        let html = '';

        if (prevItem) {
            html += window.SpoolCardBuilder.buildCard(prevItem, 'buffer_nav', { navDirection: 'prev', navAction: 'window.prevBuffer()' });
        } else { html += `<div style="flex:1;"></div>`; }

        html += `
        <div class="cham-card nav-card nav-card-center" style="background: ${curStyle.frame}; ${curStyle.border ? 'box-shadow: inset 0 0 0 2px #555;' : ''}">
            <div class="fcc-spool-card-inner nav-inner" style="background:${curStyle.inner}; display:flex; flex-direction:column; justify-content:center; align-items:center; padding:10px; text-align:center; position:relative;">
                <div style="position:absolute; top:5px; right:5px; display:flex; gap:6px; z-index: 10;">
                    <div class="fcc-card-action-btn" onclick="event.stopPropagation(); window.removeBufferItem(${curItem.id});" title="Drop from Buffer">❌</div>
                    <div class="fcc-card-action-btn" onclick="event.stopPropagation(); openSpoolDetails(${curItem.id});" title="View Details">🔍</div>
                    <div class="fcc-card-action-btn" onclick="event.stopPropagation(); window.openEditWizard(${curItem.id});" title="Edit Spool">✏️</div>
                    <div class="fcc-card-action-btn" onclick="event.stopPropagation(); window.labelPrintPress({ id: ${curItem.id}, type: 'spool', display: ${window.SpoolCardBuilder.jsArg(curItem.display || '')} });" title="${typeof window.labelPrintTitle === 'function' ? window.labelPrintTitle() : 'Add to the print queue'}">🖨️</div>
                </div>
                <div class="nav-label">READY TO SLOT</div>
                ${(curItem.archived === true || String(curItem.archived).toLowerCase() === 'true') ? `<div class="badge text-bg-danger mb-2" style="font-size: 0.9rem;">📦 ARCHIVED</div>` : ''}
                <div class="id-badge-gold shadow-sm mb-2" style="font-size:1.4rem;">#${curItem.id}</div>
                <div class="nav-text-main text-pop" style="font-size:1.3rem; margin-bottom:5px;">${esc(curInfo.line3)}</div>
                <div class="text-pop" style="font-size:1.0rem; color:#fff; font-weight:bold;">${esc(curInfo.line2)}</div>
            </div>
        </div>`;

        if (nextItem) {
            html += window.SpoolCardBuilder.buildCard(nextItem, 'buffer_nav', { navDirection: 'next', navAction: 'window.nextBuffer()' });
        } else { html += `<div style="flex:1;"></div>`; }

        n.innerHTML = html;
        requestAnimationFrame(() => {
            if (prevItem) generateSafeQR("qr-nav-prev", "CMD:PREV", 50);
            if (nextItem) generateSafeQR("qr-nav-next", "CMD:NEXT", 50);
        });
    } else {
        n.style.display = 'none';
        n.innerHTML = "";
    }
};

// --- YELLOW ZONE: SLOT GRID RENDERER ---
const renderGrid = (data, max) => {
    const grid = document.getElementById('slot-grid-container');
    const un = document.getElementById('unslotted-container');
    grid.innerHTML = ""; un.innerHTML = ""; state.currentGrid = {};
    // Group 51 review (browser-2): every STORED spool claiming each slot, so a
    // doubled slot's Swap / Overwrite names them all (and sorts the slot out).
    state.currentGridClaims = {};
    const unslotted = [];

    // 13.3 — items with slot > max (overflow) used to go into state.currentGrid
    // at an index the slotIndices loop never reaches → invisible. Route them
    // into the Unslotted section so the user can see them and re-slot.
    // Same fix: items that share a slot with another item — only the last
    // one would render; route earlier collisions into Unslotted too (13.2).
    data.forEach(i => {
        const n = parseInt(i.slot);
        if (n > 0 && n <= max && !i.is_ghost) {
            (state.currentGridClaims[n] = state.currentGridClaims[n] || []).push(i);
        }
        if (n > 0 && n <= max && !state.currentGrid[n]) {
            state.currentGrid[n] = i;
        } else {
            unslotted.push(i);
        }
    });

    // Read the current location's slot_order preference (rtl reverses the
    // grid render direction). Pulled from the cached allLocations list so
    // we avoid an extra fetch on every refresh tick.
    const locId = document.getElementById('manage-loc-id').value;
    const locRow = state.allLocations.find(l => l.LocationID === locId) || {};
    const slotOrder = (locRow.extra && String(locRow.extra.slot_order || '').toLowerCase()) === 'rtl' ? 'rtl' : 'ltr';

    // Build slot index list in render order. RTL renders [max..1]; LTR renders [1..max].
    const slotIndices = [];
    if (slotOrder === 'rtl') {
        for (let i = max; i >= 1; i--) slotIndices.push(i);
    } else {
        for (let i = 1; i <= max; i++) slotIndices.push(i);
    }

    let gridHTML = "";
    for (const i of slotIndices) {
        const item = state.currentGrid[i];
        if (item) {
            gridHTML += window.SpoolCardBuilder.buildCard(item, 'loc_grid', { slotNum: i, locId });
        } else {
            gridHTML += `
                <div class="slot-btn empty" onclick="handleSlotInteraction(${i})">
                    <div class="slot-inner-gold">
                        <div class="slot-header"><div class="slot-num-gold" style="color:#555;">SLOT ${i}</div></div>
                        <div id="qr-slot-${i}" class="bg-white p-2 rounded mt-3 mb-3"></div>
                        <div class="fs-4 text-light fw-bold" style="margin-top:20px;">EMPTY</div>
                        <div style="height:35px;"></div>
                    </div>
                </div>`;
        }
    }
    grid.innerHTML = gridHTML;

    for (const i of slotIndices) {
        const item = state.currentGrid[i];
        requestAnimationFrame(() => {
            if (item) generateSafeQR(`qr-slot-${i}`, "CMD:SLOT:" + i, 90);
            else generateSafeQR(`qr-slot-${i}`, "CMD:SLOT:" + i, 80);
        });
    }

    if (unslotted.length > 0) renderUnslotted(unslotted);
    else un.style.display = 'none';
};

// --- GREEN ZONE: DEPOSIT CARD ---
// Group 46.1 — the card must always act on the spool in the centre of the
// carousel. It used to capture state.heldSpools[0] when renderList built it,
// and was rebuilt only when refreshManageView's /api/get_contents fetch
// landed, so prev/next followed by a quick click deposited the PREVIOUS spool
// (Derek, prod 2026-10-08). Its click now resolves the spool when it happens,
// and the buffer-updated listener repaints it synchronously (_syncDepositCard).
// Its QR (CMD:DEPOSIT:<id>, Group 62.6) is drawn once per window and never
// depends on the spool either: processScan reads the spool shown at the scan.
const _paintDepositCard = (card, item) => {
    const styles = getFilamentStyle(item.color, item.color_direction || 'longitudinal');
    card.style.background = styles.frame;
    const inner = card.querySelector('.list-inner-gold');
    if (inner) inner.style.background = styles.inner;
    const label = card.querySelector('.js-deposit-spool');
    // A display that already starts with the spool's number ("#8 Acme PLA ...", most of
    // them) isn't given it twice (Group 55 review: the README's picture read "#8 - #8 ...").
    const display = String(item.display == null ? '' : item.display);
    if (label) label.textContent = display.startsWith(`#${item.id} `) || display === `#${item.id}` ? display : `#${item.id} - ${display}`;
};

// The card's action: the spool READY TO SLOT shows, read when it happens, into `locId`.
// Its click and its QR (CMD:DEPOSIT:<id>, processScan) both run it (Group 62.6: the QR
// was this place's own LOC: label, which files the whole buffer, while the click placed
// one spool, and the comment here said the two matched).
// `opts.settled(how)`: processScan's, for the QR's read, which stays in flight until it is
// called once: 'answered' (its move's answer, or the question or picker it opened) or
// 'refused' (nothing moved and nothing was asked: no read; the second review of Group 62).
window.depositShownSpool = (locId, opts = {}) => {
    const settled = (opts && typeof opts.settled === 'function') ? opts.settled : () => {};
    // The click waits during an audit or a bulk move, as the QR does (the review of
    // Group 62: the QR was refused while a click still moved the spool shown).
    if (window.auditPressRefused && window.auditPressRefused('CMD:DEPOSIT')) { settled('refused'); return; }
    if (window.bulkMovePressWaits && window.bulkMovePressWaits('⬇️ DEPOSIT HERE')) { settled('refused'); return; }
    const top = state.heldSpools[0];
    if (!top) { showToast('Buffer is empty — scan a spool first', 'warning', 3500); settled('refused'); return; }
    // Group 40.5 (and D2.4): a multi-slot box, or a Printer row that isn't its own
    // toolhead (XL, RCOI), opens its picker for this spool (a slot; a head or a
    // Printer Pool slot). It used to file the spool on the printer row itself, which
    // the engine refuses since 40.0a.
    const row = (state.allLocations || []).find(l => String(l.LocationID) === String(locId));
    if (window._placeBufferWithPicker && window.openSlotPicker && row
            && ((window.isMultiSlotBox && window.isMultiSlotBox(row))
                || (window.isPrinterRowNotHead && window.isPrinterRowNotHead(row)))) {
        window._placeBufferWithPicker(locId, [top.id]);
        // Its picker is its answer. One that didn't open said why (another window up, a
        // bulk move armed, a placement already running), and asked nothing.
        settled(window.isSlotPickerOpen && window.isSlotPickerOpen() ? 'answered' : 'refused');
        return;
    }
    doAssign(locId, top.id, null, null, { onSettled: settled });
};

const _buildDepositCard = (locId) => {
    const depositCard = document.createElement('div');
    depositCard.id = 'manage-deposit-card';
    depositCard.className = "cham-card manage-list-item";
    depositCard.style.cssText = `border: 2px dashed #fff; cursor: pointer; margin-bottom: 15px;`;
    depositCard.onclick = () => window.depositShownSpool(locId);

    depositCard.innerHTML = `
        <div class="list-inner-gold" style="justify-content: center; align-items: center; flex-direction: column; padding: 15px;">
            <div class="text-pop" style="font-size: 1.5rem; font-weight: 900; color: #fff; text-transform: uppercase;">
                ⬇️ DEPOSIT HERE
            </div>
            <div id="qr-deposit-trigger" class="bg-white p-2 rounded mb-2 mt-2" style="box-shadow: 0 4px 10px rgba(0,0,0,0.5);"></div>

            <div class="text-pop js-deposit-spool" style="color: #fff; margin-top: 5px; font-weight: bold;"></div>
        </div>`;
    _paintDepositCard(depositCard, state.heldSpools[0]);
    return depositCard;
};

// Repaint, add or remove the DEPOSIT card from the live buffer, without
// waiting for /api/get_contents. List view only: the grid has no deposit card,
// and its slots resolve the buffered spool when tapped (handleSlotInteraction).
const _syncDepositCard = () => {
    const listView = document.getElementById('manage-list-view');
    const list = document.getElementById('manage-contents-list');
    if (!list || !listView || listView.style.display === 'none') return;
    const card = document.getElementById('manage-deposit-card');
    const emptyMsg = document.getElementById('manage-empty-msg');
    const item = state.heldSpools[0];
    if (item && card) {
        _paintDepositCard(card, item);
    } else if (item) {
        const locId = document.getElementById('manage-loc-id').value;
        if (!locId) return;
        list.insertBefore(_buildDepositCard(locId), list.firstChild);
        if (emptyMsg) emptyMsg.style.display = 'none';
        const safeId = String(locId).replace(/['"]/g, '');
        requestAnimationFrame(() => generateSafeQR('qr-deposit-trigger', 'CMD:DEPOSIT:' + safeId, 85));
    } else if (card) {
        card.remove();
        if (emptyMsg && list.children.length === 0) emptyMsg.style.display = 'block';
    }
};

// --- GREEN ZONE: LIST RENDERER ---
// Group 42.4 — a toolhead holds one spool (Derek: "If looking at the toolhead, I
// should only ever see one in there"). When FCC's records put two loaded spools
// on a head, its view says so above the cards, in the Printer Status chip's
// words (Claude's call 23).
const _doubledHeadBanner = (data, locId) => {
    const lid = String(locId || '').toUpperCase();
    const row = (state.allLocations || []).find(l => String(l.LocationID || '').toUpperCase() === lid);
    if (!window.isOneSpoolHeadRow(row)) return null;
    const loaded = (data || []).filter(s => !s.is_ghost
        && String(s.location || '').replace(/"/g, '').trim().toUpperCase() === lid);
    if (loaded.length < 2) return null;
    const ids = loaded.map(s => `#${s.id}`);
    const who = ids.length > 2 ? `${ids.slice(0, -1).join(', ')} and ${ids[ids.length - 1]}` : ids.join(' and ');
    const banner = document.createElement('div');
    banner.className = 'fcc-doubled-head-banner';
    banner.setAttribute('role', 'alert');
    banner.style.cssText = 'background:#2b2200; color:#ffd54a; border:1px solid #ffd54a; border-radius:6px;'
        + ' padding:8px 12px; margin-bottom:8px; font-weight:bold;';
    banner.textContent = `⚠️ ${lid} holds ${who} — a toolhead holds one spool. Open ${lid} and eject the one that isn't loaded.`;
    return banner;
};
window._doubledHeadBanner = _doubledHeadBanner;   // for the node tests

// Group 69.1 (Derek, 2026-12-09): the Unknown view's 📦 Archive lost spools…, above its
// cards. It opens a tick list of the spools filed there (window.openLostArchive); nothing
// is written until its question is answered.
const _lostArchiveBar = (rows, locId) => {
    const bar = document.createElement('div');
    bar.className = 'fcc-lost-archive-bar d-flex align-items-center flex-wrap gap-2 mb-2';
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'btn btn-outline-warning btn-sm fw-bold';
    btn.setAttribute('data-lost-archive-open', '');
    btn.textContent = '📦 Archive lost spools…';
    btn.title = 'Write off the spools you have looked for everywhere: each is set to 0 g and archived, still at Unknown. It asks first.';
    btn.addEventListener('click', (e) => {
        if (typeof window.openLostArchive !== 'function') return;
        // byKey: a click with no pointer press behind it (Enter or Space): the window
        // shields a pointer's double click, and holds a key's second press a moment.
        window.openLostArchive({ rows, place: locId, host: document.getElementById('manageModal'), opener: btn, byKey: !(e && e.detail) });
    });
    const note = document.createElement('span');
    note.className = 'text-light';
    note.style.fontSize = 'var(--fcc-fs-small)';
    note.textContent = 'For spools you have looked for everywhere.';
    bar.appendChild(btn);
    bar.appendChild(note);
    return bar;
};

// A group's heading in a list that holds several places (a printer's toolheads, a room's
// boxes). Group 71.3: 🖨️ for a toolhead or a printer, by its row's Type (it was guessed
// from words in the id, so the Core One INDX's toolheads, RCOI-1 and on, got 📦), 📦 for
// any other place and for one with no row. The id is text, and Manage / View is a button
// that opens that very place, whatever its id holds.
const _groupHeading = (gLoc, isFloating, bColor) => {
    const esc = window.escHtml || ((s) => s);
    const row = isFloating ? null : window.fccPlaceRow(gLoc);
    const icon = row && window.isHeadOrPrinterType(row.Type) ? '🖨️' : '📦';
    const head = document.createElement('div');
    head.className = `d-flex justify-content-between align-items-center border-bottom border-2 pb-2 mb-2 ${bColor}`;
    head.innerHTML = `
        <div class="d-flex align-items-center">
            <span class="btn btn-sm btn-outline-light px-2 py-0 border-0 fs-5 me-2" onclick="this.parentElement.parentElement.nextElementSibling.classList.toggle('d-none'); this.innerText = this.innerText === '-' ? '+' : '-';">-</span>
            ${isFloating
        ? '<h5 class="text-light m-0 fw-bold" style="font-size:1.1rem;">☁️ Loose / Floating</h5>'
        : `<h5 class="text-info m-0 fw-bold" style="font-size:1.1rem;">${icon} <span class="text-white">${esc(gLoc)}</span></h5>`}
        </div>`;
    if (!isFloating) {
        const open = document.createElement('button');
        open.type = 'button';
        open.className = 'btn btn-sm btn-outline-info py-0 px-2 fw-bold';
        open.textContent = 'Manage / View';
        open.addEventListener('click', () => window.openManage(row ? row.LocationID : gLoc));
        head.appendChild(open);
    }
    return head;
};

const renderList = (data, locId) => {
    const list = document.getElementById('manage-contents-list');
    const emptyMsg = document.getElementById('manage-empty-msg');

    list.innerHTML = "";
    const doubled = _doubledHeadBanner(data, locId);
    if (doubled) list.appendChild(doubled);

    // 1. DEPOSIT CARD
    if (state.heldSpools.length > 0) {
        if (emptyMsg) emptyMsg.style.display = 'none';
        list.appendChild(_buildDepositCard(locId));
    }
    else {
        if (data.length === 0) {
            if (emptyMsg) emptyMsg.style.display = 'block';
        } else {
            if (emptyMsg) emptyMsg.style.display = 'none';
        }
    }

    // Group 69.1: the Unknown list writes off the spools FCC has lost (inv_lost_archive.js),
    // from the spools filed at Unknown itself in this very read.
    if (String(locId).toUpperCase() === 'UNKNOWN' && typeof window.lostArchiveRows === 'function') {
        const lost = window.lostArchiveRows(data);
        if (lost.length) list.appendChild(_lostArchiveBar(lost, locId));
    }

    // 2. Existing Items
    if (data.length > 0) {
        const grouped = {};
        data.forEach(s => {
            // One heading a place, however a spool's Location spells it: "Bin 2" typed in
            // Spoolman, "BIN 2" after a move of FCC's (Group 71's review).
            const at = window.fccPlaceRow(s.location);
            const sLoc = (at && at.LocationID) || s.location || "Unassigned";
            if (!grouped[sLoc]) grouped[sLoc] = [];
            grouped[sLoc].push(s);
        });

        const gKeys = Object.keys(grouped);
        // Ensure the root parent location comes first
        gKeys.sort((a,b) => {
            if (a.toLowerCase() === locId.toLowerCase()) return -1;
            if (b.toLowerCase() === locId.toLowerCase()) return 1;
            return a.localeCompare(b);
        });

        const reOrderedData = [];
        let flatIndex = 0;

        const borderColors = ['border-info', 'border-warning', 'border-success', 'border-danger', 'border-primary', 'border-secondary'];

        gKeys.forEach((gLoc, index) => {
            const isFloating = gLoc.toLowerCase() === locId.toLowerCase();
            const hideHeader = gKeys.length === 1 && isFloating;
            
            const groupWrapper = document.createElement('div');
            const bColor = borderColors[index % borderColors.length];
            
            if (!hideHeader) {
                groupWrapper.className = `p-2 mb-3 rounded border border-2 ${bColor} bg-dark`;
                groupWrapper.style.boxShadow = "inset 0 0 10px rgba(0,0,0,0.5)";
                
                groupWrapper.appendChild(_groupHeading(gLoc, isFloating, bColor));
            }
            
            const itemsContainer = document.createElement('div');
            itemsContainer.className = "d-flex flex-column gap-2 mt-2";

            grouped[gLoc].forEach(s => {
                reOrderedData.push(s);
                const tempDiv = document.createElement('div');
                tempDiv.innerHTML = renderBadgeHTML(s, flatIndex, locId);
                const el = tempDiv.firstElementChild;
                // The card's 🖨️ LABEL carries its own onclick (ui_builder.js);
                // a second listener here queued every click twice (Group 48.1).
                itemsContainer.appendChild(el);
                flatIndex++;
            });
            
            if (!hideHeader) {
                groupWrapper.appendChild(itemsContainer);
                list.appendChild(groupWrapper);
            } else {
                // If it's just a single flat root location, just append items directly to avoid empty bounding box
                itemsContainer.childNodes.forEach(child => list.appendChild(child.cloneNode(true)));
            }
        });

        requestAnimationFrame(() => {
            requestAnimationFrame(() => {
                reOrderedData.forEach((s, i) => renderBadgeQRs(s, i));
                // (No Eject All QR: the list view draws no Eject All. A call for a
                // target that didn't exist was removed, Group 62.9 answer (a).)

                if (document.getElementById('qr-deposit-trigger')) {
                    const safeId = String(locId).replace(/['"]/g, '');
                    generateSafeQR('qr-deposit-trigger', 'CMD:DEPOSIT:' + safeId, 85);
                }
            });
        });
    } else {
        requestAnimationFrame(() => {
            if (document.getElementById('qr-deposit-trigger')) {
                const safeId = String(locId).replace(/['"]/g, '');
                generateSafeQR('qr-deposit-trigger', 'CMD:DEPOSIT:' + safeId, 85);
            }
        });
    }

};

const renderUnslotted = (items) => {
    const un = document.getElementById('unslotted-container');
    if (!un) return;
    un.style.display = 'block';

    let html = `<h4 class="text-info border-bottom border-secondary pb-2 mb-3 mt-4">Unslotted Items</h4>`;
    un.innerHTML = html;

    const itemContainer = document.createElement('div');
    items.forEach((s, i) => {
        const tempDiv = document.createElement('div');
        tempDiv.innerHTML = renderBadgeHTML(s, i, document.getElementById('manage-loc-id').value);
        const el = tempDiv.firstElementChild;
        // The card's 🖨️ LABEL carries its own onclick (ui_builder.js); a
        // second listener here queued every click twice (Group 48.1).
        itemContainer.appendChild(el);
    });

    un.appendChild(itemContainer);

    const dangerDiv = document.createElement('div');
    dangerDiv.className = "danger-zone mt-4 pt-3 border-top border-danger";
    dangerDiv.innerHTML = `
        <div class="cham-card manage-list-item" style="border-color:#dc3545; background:#300;">
            <div class="eject-card-inner">
                <div class="eject-label-text"><span style="font-size:3rem; vertical-align:middle;">☢️</span> DANGER ZONE</div>
                <div class="action-badge" style="border-color:#dc3545; background:#1f1f1f;" onclick="triggerEjectAll(document.getElementById('manage-loc-id').value)">
                    <div id="qr-eject-all" class="qr-bg-white"></div>
                    <div class="badge-btn-gold text-white bg-danger mt-1 rounded">EJECT ALL</div>
                </div>
            </div>
        </div>`;
    un.appendChild(dangerDiv);

    requestAnimationFrame(() => {
        requestAnimationFrame(() => {
            items.forEach((s, i) => renderBadgeQRs(s, i));
            generateSafeQR("qr-eject-all", "CMD:EJECTALL", 65);
        });
    });
};

const renderBadgeHTML = (s, i, locId) => {
    return window.SpoolCardBuilder.buildCard(s, 'loc_list', { locId: locId, index: i });
};

const renderBadgeQRs = (s, i) => {
    // Never the printed label's ID: (inv_core.js fccSpoolCardQr): read off the screen, it
    // would count as a label read.
    generateSafeQR(`qr-pick-${i}`, window.fccSpoolCardQr(s.id), 70);
    generateSafeQR(`qr-print-${i}`, "CMD:PRINT:" + s.id, 70);
    generateSafeQR(`qr-trash-${i}`, "CMD:TRASH:" + s.id, 70);
};

// --- INTERACTION ---
window.handleSlotInteraction = (slot) => {
    const locId = document.getElementById('manage-loc-id').value, item = state.currentGrid[slot];
    // A slot needs a box: CMD:SLOT:<n> with the Location Manager closed used to
    // act on the last grid with a blank location (closing the manager blanks
    // #manage-loc-id but keeps state.currentGrid), which moved the buffered spool
    // to Unassigned and toasted "Assigned". Like CMD:TRASH and CMD:EJECTALL, it
    // needs the manager open on a location (found by Group 40's door review).
    const manageModal = document.getElementById('manageModal');
    if (!String(locId || '').trim() || !(manageModal && manageModal.classList.contains('show'))) {
        showToast(`Slot ${slot} scan ignored: open a box in the Location Manager first, then scan its slot`,
            'warning', 7000);
        if (window.logClientEvent) window.logClientEvent(
            `⚠️ CMD:SLOT:${slot} ignored: no box is open in the Location Manager, so nothing was moved`,
            'WARNING');
        return;
    }
    // Group 51 review (browser-5): FCC couldn't read this box's contents just now
    // (Group 52's notice is up and no cards of it are on screen), so it can't
    // tell what slot N holds. The notice says whether Spoolman or FCC was silent.
    const notice = document.getElementById('manage-read-notice');
    if (notice && notice.style.display === 'block' && _manageShownFor !== String(locId).trim().toUpperCase()) {
        const why = `FCC couldn't read ${locId} just now, so it can't tell what's in slot ${slot}: `
            + `nothing was moved. Try again in a few seconds`;
        showToast(`⚠️ ${why}`, 'warning', 7000);
        // The review of Group 67 (B3): the place id is outside text in an Activity Log line.
        if (window.logClientEvent) {
            window.logClientEvent(`⚠️ Slot ${slot} of ${(window.escHtml || String)(locId)} ignored: `
                + (window.escHtml || String)(why), 'WARNING');
        }
        return;
    }
    if (state.heldSpools.length > 0) {
        const newId = state.heldSpools[0].id;
        // IMPORTANT: don't shift the buffer here. _doAssignFinalize's success
        // branch handles the removal once the move actually lands. The
        // earlier eager shift caused the spool to disappear when the move
        // was cancelled or rejected (e.g. backend requires_confirm flow,
        // active-print bail, network error, swap-cancel-swap-continue race).
        if (item) {
            // Name the spool this writes: the prompt can outlive a buffer change
            // (a queued CMD:NEXT scan, a re-sync), and the captured id still wins.
            const esc = window.escHtml || ((s) => s);
            const top = state.heldSpools[0];
            const what = `#${top.id}${top.display ? ` (${esc(String(top.display))})` : ''}`;
            const old = `#${esc(String(item.id))}`;
            // Word the choice from the slot's spool, as the slot picker does
            // (Group 40 review, BD-4). A DEPLOYED card's spool loaded on the head
            // the slot feeds comes off into the buffer either way (the same-slot
            // swap); one loaded on any other head is refused by the server, so
            // nothing is offered; a stale record isn't moved.
            const rowOf = (id) => (state.allLocations || []).find(l => String(l.LocationID || '').toUpperCase() === id);
            const boxRow = rowOf(String(locId).toUpperCase()) || {};
            const feed = String((((boxRow.extra || {}).slot_targets) || {})[String(slot)] || '').trim().toUpperCase();
            const on = String(item.deployed_to || '').trim().toUpperCase();
            const onHead = !!(item.is_ghost && on && window.isHeadOrPrinterType((rowOf(on) || {}).Type));
            if (onHead && on === feed) {
                promptAction("Slot Occupied", `Put ${what} into Slot ${slot}?<br>`
                    + `<small>Slot ${slot}'s spool ${old} is loaded on ${esc(on)}: it comes off into your scan buffer, `
                    + `and ${what} goes in slot ${slot} and onto ${esc(on)}.</small>`, [
                    { label: "Swap it out", action: () => { doAssign(locId, newId, slot, true); } },
                    { label: "Cancel", action: () => { closeModal('actionModal'); } }
                ]);
                return;
            }
            if (onHead) {
                promptAction("Slot Occupied", `Slot ${slot}'s spool ${old} is loaded on ${esc(on)}`
                    + `${feed && !feed.includes(':') ? `, while the slot feeds ${esc(feed)}` : ''}.<br>`
                    + `<small>Take ${old} off ${esc(on)} first; nothing was moved.</small>`, [
                    { label: "OK", action: () => { closeModal('actionModal'); } }
                ]);
                return;
            }
            if (item.is_ghost) {
                promptAction("Slot Occupied", `Put ${what} into Slot ${slot}?<br>`
                    + `<small>${old}'s record still names slot ${slot}, though it is `
                    + `${on ? `on ${esc(on)}` : 'in Unassigned'}; ${old} isn't moved.</small>`, [
                    { label: `Put it in slot ${slot}`, action: () => { doAssign(locId, newId, slot, true); } },
                    { label: "Cancel", action: () => { closeModal('actionModal'); } }
                ]);
                return;
            }
            // Group 51 review (browser-2): a slot two stored spools claim (the
            // others are drawn under Unslotted) names them all, and sends no
            // expected_occupant: the engine would refuse every try over the other
            // one, and Overwrite is how the doubled slot gets sorted out.
            const claimants = ((state.currentGridClaims || {})[slot] || []).map(c => c.id);
            const doubled = claimants.length > 1;
            const olds = doubled ? claimants.map(c => `#${esc(String(c))}`).join(' and ') : old;
            const verb = doubled ? 'go' : 'goes';
            // Swap option C (Derek, 2026-10-15): Swap hands the slot's old spool to
            // your buffer AND files it back where it sat before this slot, when
            // FCC has that record (a spool slotted before Swap option C has none).
            promptAction("Slot Occupied", `Put ${what} into Slot ${slot}: swap or overwrite?<br>`
                + (doubled ? `<small>${olds} both claim slot ${slot}.</small><br>` : '')
                + `<small>Swap: ${olds} ${verb} to your buffer, filed back where ${doubled ? 'they' : 'it'} sat before this slot `
                + `(Unassigned if FCC has no record of that). `
                + `Overwrite: ${olds} ${doubled ? 'stay' : 'stays'} in ${esc(String(locId))} without a slot.</small>`, [
                {
                    label: "Swap", action: () => {
                        // The server files the slot's old spool back where it sat
                        // before and names it in `to_buffer` once the move lands
                        // (never before), which _doAssignFinalize adds to the buffer.
                        doAssign(locId, newId, slot, true, Object.assign({
                            swapDisplaced: { id: item.id, display: item.display, color: item.color },
                        }, doubled ? {} : {
                            // Group 51.7: the spool this prompt named.
                            expectedOccupant: item.id,
                        }));
                    }
                },
                {
                    label: "Overwrite", action: () => {
                        doAssign(locId, newId, slot, true, doubled ? {} : { expectedOccupant: item.id });
                    }
                },
                { label: "Cancel", action: () => { closeModal('actionModal'); } }
            ]);
        } else {
            // Group 51 review (engine-3): the tile was drawn EMPTY, so the slot goes
            // as `picked_slot`, which the engine fills only while it is still free
            // and never unseats a spool filed there since the grid was drawn (an
            // explicit slot is an Overwrite). An MMU Slot row keeps its 0-based
            // explicit slot (dormant: no such rows exist).
            const row = (state.allLocations || []).find(l => l.LocationID === locId) || {};
            if (row.Type === 'MMU Slot') doAssign(locId, newId, slot, true); // toolhead-type-ok: an MMU Slot row numbers its slots from 0
            else doAssign(locId, newId, null, true, { pickedSlot: slot, shownEmpty: true });
        }
    } else if (item) {
        // Filled slot + empty buffer: direct Pick Up. Eject/Details/Edit/Queue
        // remain on the slot card's explicit action buttons, so this modal is
        // redundant — it used to be a 3-option chooser (Pick/Eject/Details).
        // Where it was (Group 39 review, engine-6): doAssign needs to know when a
        // spool is leaving a printer head. A ghost's own record is its head.
        state.heldSpools.unshift({ id: item.id, display: item.display, color: item.color,
                                   location: item.location || locId, is_ghost: !!item.is_ghost,
                                   deployed_to: item.deployed_to || null });
        if (window.renderBuffer) window.renderBuffer();
        renderManagerNav();
    }
};

// The printer head a buffered spool's own record sits on, from what the buffer
// knows (a scan and the Location Manager's pick-up carry location / is_ghost /
// deployed_to), or null.
const _ownHeadOf = (spool) => {
    const sid = String(spool).replace('ID:', '');
    const held = (state.heldSpools || []).find(s => String(s.id) === sid);
    if (!held) return null;
    const own = String((held.is_ghost ? held.deployed_to : held.location) || '').toUpperCase();
    if (!own) return null;
    const row = (state.allLocations || []).find(l => String(l.LocationID || '').toUpperCase() === own);
    return row && window.isHeadOrPrinterType(row.Type) ? own : null;
};

window.doAssign = (loc, spool, slot, isFromBufferFlag = null, options = {}) => {
    setProcessing(true);

    // options.swapDisplaced: spool item to push into the buffer ONLY on
    // successful assign (used by the Swap branch of handleSlotInteraction).
    // Threading this through doAssign instead of mutating the buffer up-
    // front means the displaced item never gets stranded if the move
    // fails / requires a confirmation that the user dismisses.

    // Pre-check: if the target is a toolhead in the printer_map, probe
    // PrusaLink for current print state and ask the user to confirm when
    // it's actively printing/paused. Fails open on any network hiccup —
    // we don't want to block moves on a cold printer.
    const locObjCheck = state.allLocations.find(l => l.LocationID === loc);
    const isToolheadTarget = !!locObjCheck && window.isHeadOrPrinterType(locObjCheck.Type);
    // Group 39 review (engine-6): a spool LEAVING a printer head gets ONE answer
    // from the server, naming both heads in Derek's D6 wording. Confirming the
    // destination here first made a head -> head move on one printer ask twice
    // (this prompt, then the server's about the head it leaves).
    const leaving = isToolheadTarget ? _ownHeadOf(spool) : null;
    if (leaving && leaving !== String(loc).toUpperCase()) {
        setProcessing(true, { label: window.printerLabelForTarget ? window.printerLabelForTarget(loc) : null });
        return _doAssignFinalize(loc, spool, slot, isFromBufferFlag, [], options);
    }
    if (isToolheadTarget && window.checkPrinterForHead) {
        // Group 39.3: the shared printer check: the "⏳ Checking XL…" pill and a
        // timeout race (this fetch used to wait on the server with no cap).
        return window.checkPrinterForHead(loc).then(detail => {
            const stateInfo = detail && detail.active
                ? { state: detail.state || 'ACTIVE', printer_name: detail.printer_name || loc }
                : null;
            if (!stateInfo) {
                // Unknown state → proceed normally.
                return _doAssignFinalize(loc, spool, slot, isFromBufferFlag, [], options);
            }
            // Active print → inline confirm overlay (no nested Swal). Its Yes
            // confirms this head, the one whose warning it shows (Group 39.1).
            setProcessing(false);
            const asked = _confirmActivePrintAssign({
                loc,
                spool,
                slot,
                isFromBufferFlag,
                stateInfo,
                options,
                heads: [String(loc).toUpperCase()],
            });
            // `options.onSettled` (DEPOSIT HERE's QR): the question is its answer.
            if (typeof options.onSettled === 'function') options.onSettled('answered');
            return asked;
        });
    }

    return _doAssignFinalize(loc, spool, slot, isFromBufferFlag, [], options);
};

// Inline confirm overlay for "you're moving onto a printer that's actively
// printing." Avoids nested Swal per project convention.
//
// L122 follow-up 2026-05-25: migrated from hand-rolled createElement +
// appendChild + document keydown listener to window.mountOverlay(). The
// previous implementation could end up blocked/hidden behind certain
// modal stacks (the buglist L122 symptom: "confirm change modal is
// being blocked, canceled, or hidden") and was the prime suspect for
// the L361 PRINTING-state test flakes that intercepted toolhead-tile
// clicks while a print was active. mountOverlay's tier='confirm' sits
// above any Bootstrap modal and the host=manageModal binding cleans
// the overlay when the user dismisses the Location Manager.
const _confirmActivePrintAssign = ({ loc, spool, slot, isFromBufferFlag, stateInfo, options = {}, heads = [], msg = '',
                                     onConfirm = null }) => {
    // Name the spool this confirm writes (Group 46 review): the prompt can
    // outlive a buffer change (a queued CMD:NEXT scan, a re-sync), and the spool
    // captured at the click is the one that moves.
    const sid = String(spool).replace('ID:', '');
    const held = (state.heldSpools || []).find(s => String(s.id) === sid);
    const spoolLabel = `#${sid}${held && held.display ? ` (${held.display})` : ''}`;
    // Group 39.4: the shared active-print confirm (inv_core.js) with this
    // overlay's proven ids. It shows the server's message when the backend asked
    // (`msg`: Derek's D6 wording, e.g. a spool LEAVING a printing head), else this
    // door's own sentence. Its Yes finalizes with `heads`: the probed head, or the
    // answer's heads unioned with any confirmed before (39.1). `onConfirm`: a
    // server question's replay (Group 40.3, window.askMoveConfirm), which owns
    // the request it sends.
    window.confirmActivePrint({
        activePrint: stateInfo,
        msg: msg || `Reassigning ${spoolLabel} to ${loc} during an active print will disrupt the print. Continue anyway?`,
        host: document.getElementById('manageModal'),
        ids: { overlay: 'fcc-active-print-confirm-overlay', yes: 'fcc-apc-yes', no: 'fcc-apc-no' },
        onConfirm: onConfirm || (() => {
            setProcessing(true);
            _doAssignFinalize(loc, spool, slot, isFromBufferFlag, heads, options);
        }),
    });
};

const _doAssignFinalize = (loc, spool, slot, isFromBufferFlag = null, confirmedHeads = [], options = {}) => {
    // `options.onSettled` (DEPOSIT HERE's QR, whose read is in flight until then): the move
    // was answered, or got no answer. Its caller takes the first call only.
    const settle = () => { if (typeof options.onSettled === 'function') options.onSettled('answered'); };
    // FIX: 0-based index correction for MMU/CORE slots
    let finalSlot = slot;
    if (slot !== null) {
        const locObj = state.allLocations.find(l => l.LocationID === loc);
        // If Type is 'MMU Slot', we assume backend expects 0-based indexing (0..N-1)
        // Frontend grid is 1-based (1..N). So we subtract 1.
        if (locObj && locObj.Type === 'MMU Slot') { // toolhead-type-ok: an MMU Slot row numbers its slots from 0
            finalSlot = parseInt(slot) - 1;
        }
    }

    const spoolIdStr = String(spool).replace("ID:", "");
    let isFromBuffer = isFromBufferFlag !== null ? isFromBufferFlag : false;
    if (isFromBufferFlag === null) {
        if (state.heldSpools.findIndex(s => String(s.id) === spoolIdStr) > -1) {
            isFromBuffer = true;
        }
    }

    if (isFromBuffer) {
        const spoolObj = state.heldSpools.find(s => String(s.id) === spoolIdStr);
        if (spoolObj && (spoolObj.archived === true || String(spoolObj.archived).toLowerCase() === 'true')) {
            showToast("Cannot assign an ARCHIVED spool to a location!", "error");
            setProcessing(false);
            settle();
            return;
        }
    }

    // The request as first sent: every replay of a server question is rebuilt
    // from it (Group 40.3, window.buildMoveReplay), so a Yes sends the slot,
    // the spool and every head / confirm key confirmed so far.
    // `confirmed_fed_heads`: this page can show the "already running another
    // spool" question. `auto_deploy: false` (options.autoDeploy): the DEPLOYED
    // card's ↩️ puts the spool back in its slot and leaves the head alone (the
    // 40.6-E fallback; it used to load it straight back onto its head).
    const original = {
        action: 'add',
        location: loc,
        spool_id: "ID:" + spool,
        slot: finalSlot,
        origin: isFromBuffer ? 'buffer' : '',
        confirmed_toolheads: [],
        confirmed_fed_heads: [],
    };
    if (options.autoDeploy === false) original.auto_deploy = false;
    // `options.pickedSlot` (Group 40 review, R1): a slot the engine fills only
    // while it is free (`picked_slot`), never an Overwrite that unseats its
    // spool. Sent with no `slot`: the DEPLOYED card's ↩️ for a stale trail.
    if (options.pickedSlot != null && options.pickedSlot !== '') original.picked_slot = String(options.pickedSlot);
    // Swap option C: the grid's Swap. The server files the slot's old spool back
    // where it sat before this slot and names it in `to_buffer`. On `original`,
    // so every replay of a question is still a Swap.
    if (options.swapDisplaced) original.swap = true;
    // Group 51.7: the stored spool the Swap / Overwrite prompt named. Another one
    // in the slot by the time the move lands is refused (`occupant_changed`).
    if (options.expectedOccupant != null) original.expected_occupant = options.expectedOccupant;
    // The heads whose warning the user confirmed (Group 39.1), so the backend's
    // safety net doesn't re-prompt for them.
    const first = Object.assign({}, original, {
        confirmed_toolheads: Array.isArray(confirmedHeads) ? confirmedHeads : [],
    });
    const post = (payload, prior) => {
        setProcessing(true);
        _postManageAdd(payload, prior);
    };
    // Only a request that got no answer says "failed": an exception in the
    // success handling follows a move that landed, so it only reaches the console.
    const noAnswer = (e) => {
        setProcessing(false);
        settle();
        showToast(`❌ #${spoolIdStr} → ${loc} failed: ${(e && e.message) || 'network error'} — check the Activity Log`, 'error', 7000);
        if (window.logClientEvent) window.logClientEvent(      // the review of Group 67 (B3): escaped
            `❌ Assign #${spoolIdStr} → ${(window.escHtml || String)(loc)} got no answer: `
            + (window.escHtml || String)((e && e.message) || 'network error'), 'ERROR');
    };
    const _postManageAdd = (payload, prior) => window.fetchT('/api/manage_contents', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    })
        .then(r => r.json())
        .then(x => x, (e) => { noAnswer(e); return null; })
        .then(res => {
            if (res === null) return;
            setProcessing(false);
            settle();
            // The server asks before it moves: a printing head (the yes / no:
            // the printer flipped to PRINTING after our probe, the probe missed
            // it, or the spool is LEAVING a printing head, 39.4), or a bound
            // slot's head already running a spool from elsewhere or printing
            // (40.3's three-way, over the Location Manager).
            if (res.status === 'requires_confirm' && window.askMoveConfirm) {
                window.askMoveConfirm(res, {
                    door: 'manage_add', original, prior,
                    host: document.getElementById('manageModal'),
                    box: loc, slot: finalSlot,
                    ids: { overlay: 'fcc-active-print-confirm-overlay', yes: 'fcc-apc-yes', no: 'fcc-apc-no', store: 'fcc-apc-store' },
                    askYesNo: (ans, yes) => _confirmActivePrintAssign({
                        loc, spool, slot, isFromBufferFlag,
                        stateInfo: ans.active_print || { printer_name: loc, state: 'ACTIVE' },
                        options,
                        msg: ans.msg,
                        onConfirm: yes,
                    }),
                    send: (body, next) => post(body, next),
                });
                return;
            }
            // A rejected write still answers status 'success' and names the
            // spool in res.failures; it used to toast "Assigned" and drop the
            // spool from the buffer anyway (2026-09-12).
            const failedWhy = res.status === 'success' ? (res.failures || {})[spoolIdStr] : null;
            if (res.status === 'success' && !failedWhy) {
                const storedIn = payload.picked_slot != null ? payload.picked_slot : payload.slot;
                const slotText = storedIn != null && storedIn !== '' ? ` slot ${storedIn}` : '';
                const rec = res.recorded_source ? String(res.recorded_source).split(':') : null;
                if (options.autoDeploy === false) {
                    showToast(`↩️ #${spoolIdStr} → ${loc}${slotText}`, 'success', 4000);
                } else if (prior && prior.store) {
                    // Group 40.3: "Just store it" put it in the slot and left the head alone.
                    showToast(`📦 #${spoolIdStr} stored in ${loc}${slotText}`
                        + `${window.storeToastTail(prior)}`, 'success', 4000);
                } else if (rec && rec.length === 2) {
                    // Group 40.0d: a spare loaded onto a head records the one free
                    // slot that feeds it as its home; the toast is where that shows.
                    showToast(`#${spoolIdStr} → ${loc} (recorded as from ${rec[0]} slot ${rec[1]})`, 'success');
                } else {
                    showToast("Assigned");
                }
                const notDeployed = (res.auto_deploy_skipped || {})[spoolIdStr];
                if (notDeployed) {
                    showToast(`⚠️ #${spoolIdStr} is in ${loc} but was NOT deployed to ${res.auto_deploy_target || 'its toolhead'}: ${notDeployed}`, 'warning', 7000);
                }

                // --- Buffer mutation only on success ---
                // Remove the assigned spool. handleSlotInteraction no longer
                // pre-shifts (that caused the spool to vanish on cancel/
                // reject), so we do it here once we know the move actually
                // landed.
                const bufIdx = state.heldSpools.findIndex(s => String(s.id) === spoolIdStr);
                if (bufIdx > -1) state.heldSpools.splice(bufIdx, 1);
                // The spools the move handed to the scan buffer: the slot's old
                // spool a Swap took out (Swap option C: filed back where it sat
                // before), and a same-slot swap's spool off the head (Group 40).
                // The server names them in `to_buffer`; it used to be this page
                // that pushed the Swap's old spool, while the server left it in
                // the box with no slot. One render, one save.
                window.takeIntoBuffer(res, { render: false });
                if (window.renderBuffer) window.renderBuffer();
                if (typeof renderManagerNav === 'function') renderManagerNav();

                if (window.fetchLocations) window.fetchLocations();
                // The view on screen (Group 40 review): a DEPLOYED card's ↩️ in a
                // Room view moves the spool into a box of that Room, and only the
                // open view repaints (_renderManagePayload ignores any other id).
                const openId = (document.getElementById('manage-loc-id') || {}).value;
                refreshManageView(openId || loc);
            }
            else {
                // The DEPLOYED card's stale-trail ↩️ (Group 40 review): the slot its
                // record names holds another spool now (or is gone). Nobody was
                // "deciding", and trying again fails the same way until it moves.
                const trailTaken = options.pickedSlot != null && !options.shownEmpty
                    && res.blocked_reason === 'picked_slot_taken';
                // Group 51 review (engine-3): a tile drawn empty that holds a spool
                // now: nothing moved; redraw so the user sees what is there.
                const filledMeanwhile = !!options.shownEmpty && res.blocked_reason === 'picked_slot_taken';
                const why = trailTaken
                    ? `#${spoolIdStr} wasn't put back in ${loc} slot ${options.pickedSlot}, the slot its record names: `
                      + `another spool holds it now (or the box has no such slot). Scan #${spoolIdStr}, then the label `
                      + `of where it really is, to fix its record`
                    : null;
                if (why && window.logClientEvent) window.logClientEvent(`⚠️ ${(window.escHtml || String)(why)}.`, 'WARNING');
                if (res.blocked_reason === 'occupant_changed' || filledMeanwhile) {
                    // Group 51.7: the slot holds another spool than the Swap /
                    // Overwrite prompt named (or than the empty tile showed: none).
                    // Nothing moved; redraw the grid so the user sees what is there
                    // now (the spool stays in the buffer).
                    const msg = filledMeanwhile
                        ? `${loc} slot ${options.pickedSlot} was empty on screen but holds a spool now, so nothing `
                          + `moved: the slots have been redrawn`
                        : (failedWhy || res.msg || `${loc} slot ${finalSlot} holds another spool now`);
                    showToast(`⚠️ ${msg}`, 'warning', 7000);
                    if (filledMeanwhile && window.logClientEvent) window.logClientEvent(`⚠️ ${(window.escHtml || String)(msg)}.`, 'WARNING');
                    refreshManageView((document.getElementById('manage-loc-id') || {}).value || loc);
                } else {
                    showToast(why ? `❌ ${why}`
                        : failedWhy
                        ? `❌ #${spoolIdStr} was NOT assigned to ${loc}: ${failedWhy}`
                        : (res.msg || 'Assign failed'), 'error', 7000);
                }
                // A spool the move had already handed to the buffer before this
                // one's write failed (a Swap's old spool, a swapped-out head
                // spool) is in the user's hand all the same.
                window.takeIntoBuffer(res);
            }
        })
        .catch((e) => { setProcessing(false); settle(); console.error(e); });
    _postManageAdd(first, { heads: first.confirmed_toolheads });
};

window.ejectSpool = (sid, loc, pickup) => {
    // Group 62.7(b): a card's own 🗑️ waits for an audit as CMD:TRASH: does (the scan's
    // words, nothing sent), and for a bulk move, where its question would open behind
    // the bulk panel.
    if (!pickup && window.auditPressRefused && window.auditPressRefused('CMD:TRASH')) return;
    if (!pickup && window.bulkMovePressWaits && window.bulkMovePressWaits('Eject')) return;
    if (pickup) {
        // Group 58 review: the buffer is kept during an audit, and this door's ID: goes
        // to the audit as a scan, so a press would count as finding the spool. The
        // CMD:CLEAR refusal's words, with no request.
        if (window.auditPressRefused && window.auditPressRefused('CMD:CLEAR')) return;
        if (window._pickInFlight) return;   // no stacked identify_scan on a double-click (UI-lockout family)
        window._pickInFlight = true;
        window.fetchT('/api/identify_scan', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: "ID:" + sid, source: 'keyboard' }) })
            .then(r => r.json())
            .then(res => {
                if (res.type === 'spool') {
                    if (state.heldSpools.some(s => s.id === res.id)) showToast("In Buffer");
                    else {
                        state.heldSpools.unshift({ id: res.id, display: res.display, color: res.color });
                        if (window.renderBuffer) window.renderBuffer();
                        renderManagerNav();
                    }
                } else if (res && res.type === 'error') {
                    // Review of Group 67.1 (doors-F4): the scan's own words ("There is
                    // no spool #57 in Spoolman.", "Couldn't read spool #57 ...") were
                    // dropped, and the press did nothing visible.
                    showToast(res.msg || `#${sid} couldn't be picked up.`, 'error', 7000);
                }
            })
            .catch((e) => { console.error(e); showToast("Pickup failed", "error", 7000); })
            .finally(() => { window._pickInFlight = false; });
    } else {
        if (loc !== "Scan") requestConfirmation(`Eject spool #${sid}?`, () => doEject(sid, loc));
        else doEject(sid, loc);
    }
};

// Group 42.5a: the eject says where the spool went and which single-slot box let
// go of the head (Derek, 2026-10-13: "short arrows for toast. And a full
// sentence in the activity log"; the sentence is the server's): "⏏️ #50 → back
// in PM-DB-2 (PM-DB-2 detached from XL-2)", "⏏️ #134 → back in LR-MDB-1 slot
// 3", "⏏️ #88 → Unassigned". An answer with no report keeps "Ejected".
const _ejectToastText = (res, sid) => {
    if (!res || res.to === undefined) return 'Ejected';
    const id = res.spool_id != null ? res.spool_id : sid;
    const typeOf = (lid) => ((state.allLocations || []).find(
        (l) => String(l.LocationID || '').toUpperCase() === String(lid || '').toUpperCase()) || {}).Type || '';
    let where;
    if (res.home) {
        const prep = ['Dryer Box', 'Storage', 'Sliding Drawer', 'Room', 'Virtual Room'].includes(typeOf(res.to))
            ? 'in' : 'on';
        where = `back ${prep} ${res.to}` + (res.slot ? ` slot ${res.slot}` : '');
    } else {
        where = res.to ? `Room ${res.to}` : 'Unassigned';
    }
    const boxes = res.released_boxes || [];
    const released = boxes.length ? ` (${boxes.join(', ')} detached from ${res.from})` : '';
    return `⏏️ #${id} → ${where}${released}`;
};

window.doEject = (sid, loc, isConfirmed = false, confirmActivePrint = false) => {
    setProcessing(true);
    window.fetchT('/api/manage_contents', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            action: 'remove',
            location: loc,
            spool_id: sid,
            confirmed: isConfirmed,
            confirm_active_print: confirmActivePrint,
        }),
    })
        .then(r => r.json())
        .then((res) => {
            setProcessing(false);

            // 13.8 — distinguish active-print confirm (Printing/Pausing/
            // Resuming) from the "true unassign in a room" confirm so
            // the retry call carries the right flag. Pre-fix the eject
            // path lumped both into `confirmed_unassign` so clicking Yes
            // on the active-print modal retried with confirmed_unassign
            // but no confirm_active_print, which made the backend re-flag
            // the same active-print state → the modal popped up again
            // and Yes appeared to "do nothing".
            if (res.require_confirm && res.confirm_type === 'active_print') {
                const stateInfo = res.active_print || { printer_name: loc, state: 'ACTIVE' };
                // Group 39.6: when the server asks both questions at once
                // ("printing" + "no saved home"), the one Yes answers both, so
                // there is no second prompt raised from this one's callback.
                const both = Array.isArray(res.confirm_types) && res.confirm_types.includes('unassign');
                requestConfirmation(
                    res.msg
                        || `${stateInfo.printer_name} is ${stateInfo.state} — ejecting will disrupt the print. Continue anyway?`,
                    () => window.doEject(sid, loc, isConfirmed || both, true)
                );
                return;
            }
            if (res.require_confirm) {
                requestConfirmation(res.msg || `True Unassign spool #${sid}? It is currently floating in a room.`, () => {
                    window.doEject(sid, loc, true, confirmActivePrint);
                });
                return;
            }
            if (!res.success) {
                showToast(res.msg || "Failed to eject spool", "error");
                return;
            }

            showToast(_ejectToastText(res, sid), 'success', 4000);
            if (loc !== "Scan") {
                // [ALEX FIX] Force a re-render by clearing the hash.
                // This ensures the UI updates to "Empty" even if the API data is cached/similar.
                state.lastLocRenderHash = null;
                // Buffer-latency fix (buglist 2026-06-02): dispatch the canonical
                // "something moved" event so the buffer cards + printer-status
                // widget refresh immediately, in addition to fetchLocations.
                // Ejecting a spool that's also held in the buffer used to leave
                // the card's location/weight stale until the next 5s pulse.
                document.dispatchEvent(new CustomEvent('inventory:locations-changed'));
                // Refresh the view that is actually OPEN, not `loc`: a Quick-Swap
                // card passes its source BOX as loc (ui_builder.js), so
                // refreshManageView(loc) painted the box's grid + title into the
                // toolhead's view until the next pulse. The sync-pulse re-renders
                // the Quick-Swap grid now rather than up to one heartbeat later.
                const openLocId = (document.getElementById('manage-loc-id') || {}).value || loc;
                refreshManageView(openLocId);
                document.dispatchEvent(new CustomEvent('inventory:sync-pulse', { detail: { source: 'eject' } }));
            }
        })
        .catch(() => setProcessing(false));
};

// The ID field below is re-focused after every add so several legacy ids can be
// entered in a row — deliberate, and Derek wants it kept. But a focused <input>
// disarms the global scan handler, so the Manage modal's OWN CMD:DONE QR (and
// any location/slot label) came back as "Invalid Code": the text was posted to
// /api/identify_scan as a manual entry, whose non-spool responses carry no
// `msg` and fell through to the error branch.
// Capture scanner-speed input from the field instead, so the cursor can stay
// put AND scanning keeps working. Shared helper — see inv_core.js.
(function () {
    if (!window.installFieldScanCapture) return;
    window.installFieldScanCapture({
        match: (el) => el.id === 'manual-spool-id',
        isScanPayload: (txt) => window.looksLikeScanPayload(txt),
    });
})();

window.manualAddSpool = () => {
    const val = document.getElementById('manual-spool-id').value.trim();
    if (!val) return;
    // Group 40.3: a typed label or command (`LOC:LR-MDB-1:SLOT:1`, `CMD:DONE`)
    // is a scan, so it takes the scan path: the same questions (a slot whose
    // toolhead runs a spool from elsewhere asks first) and the same outcome
    // toasts. It used to post as a manual entry, so a slot move that landed
    // still toasted "Invalid Code". Only ids are looked up here. So does an id during
    // an audit (Group 58 review): the audit answers it, which this door read as
    // "Invalid Code" too.
    if ((state.auditActive || /^(LOC|CMD):/i.test(val)) && typeof window.processScan === 'function') {
        const input = document.getElementById('manual-spool-id');
        input.value = '';
        input.focus();
        window.processScan(val, 'keyboard');
        return;
    }
    setProcessing(true);
    window.fetchT('/api/identify_scan', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: val, source: 'keyboard' }) })
        // The review of Group 67 (A6): only a request that got no answer is "FCC didn't
        // answer". An answer that isn't JSON (an error page) came from FCC or a proxy, and
        // an error in this page's own handling comes after the lookup (the spool may be in
        // the buffer already). Either of the first two keeps what was typed, to try again.
        .then(async (r) => {
            try { return await r.json(); } catch (e) {
                return { __notRead: `FCC answered HTTP ${r.status}, so ${val} wasn't looked up. Try again in a moment.` };
            }
        }, () => ({ __notRead: `FCC didn't answer, so ${val} wasn't looked up. Try again in a moment.` }))
        .then(res => {
            setProcessing(false);
            if (res && res.__notRead) {
                showToast(res.__notRead, 'error', 7000);
                return;
            }
            document.getElementById('manual-spool-id').value = "";
            document.getElementById('manual-spool-id').focus();
            if (res.type === 'spool') {
                if (state.heldSpools.some(s => s.id === res.id)) showToast("Already in Buffer", "warning");
                else {
                    state.heldSpools.unshift({ id: res.id, display: res.display, color: res.color });
                    if (window.renderBuffer) window.renderBuffer();
                    renderManagerNav();
                    showToast("Added to Buffer");
                }
            } else if (res.type === 'filament') openFilamentDetails(res.id);
            // Review of Group 67.1 (doors-F4): a scan's error ("There is no spool #57 in
            // Spoolman.", "Couldn't read spool #57 ...") is an error toast that stays
            // 7 s, not a 2 s warning.
            else if (res.type === 'error') showToast(res.msg || "Invalid Code", 'error', 7000);
            else showToast(res.msg || "Invalid Code", 'warning', 7000);
        })
        .catch((e) => {
            console.error(e);
            setProcessing(false);
            showToast(`FCC answered, but this page hit an error showing what it found for ${val}: check the `
                + 'scan buffer before adding it again.', 'error', 7000);
        });
};

// L298 Phase 2 — the Location-Manager entry into Bulk Moves. ARMS a session
// with this location as the SOURCE, then hands off: the user scans (or picks)
// the DESTINATION, reviews the preview panel, and commits explicitly. Nothing
// moves here — this only arms, so no promptSafety gate (unlike triggerEjectAll,
// which mutates immediately); the destructive step is the panel's Commit.
window.triggerBulkMove = (loc, replace = false) => {
    // Defence in depth behind the render gate above: a stale tab rendered
    // before the flag was turned off still has a live button. The backend
    // refuses independently, so this is purely to give a clear message
    // instead of a 403 toast.
    if (window.FCC_BULK_MOVE_ENABLED === false) {
        showToast('Bulk Moves is turned off. Enable it in ⚙️ Settings → Behavior.',
                  'warning', 7000);
        return;
    }
    if (!loc) { showToast("No location selected", "warning"); return; }
    setProcessing(true);
    window.fetchT('/api/bulk_move_session', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'start', source: loc, replace: !!replace }),
    })
        .then(r => r.json())
        .then((res) => {
            setProcessing(false);
            // Another tab / an earlier click already armed a DIFFERENT source.
            // Confirm before replacing it rather than silently re-arming under
            // someone who still believes the first one is staged.
            if (res && res.already_active) {
                requestConfirmation(
                    res.msg || `A bulk move is already armed. Replace it with ${loc}?`,
                    () => window.triggerBulkMove(loc, true)
                );
                return;
            }
            if (!res || !res.success) {
                showToast((res && res.msg) || "Couldn't arm the bulk move", "error", 7000);
                return;
            }
            if (window.applyBulkMoveSession) window.applyBulkMoveSession(res.session);
            // user: true — clicking "Move all →" is an explicit request for the
            // panel, so it overrides a Hide latch from an earlier session.
            if (window.openBulkMovePanel) window.openBulkMovePanel({ user: true });
            showToast(`Bulk move armed from ${loc} — scan the destination location.`, "info", 5000);
        })
        .catch(() => { setProcessing(false); showToast("Couldn't arm the bulk move", "error", 7000); });
};

window.triggerEjectAll = (loc) => {
    // Group 62.7(b): its button waits for an audit as its scan does (the scan's words,
    // nothing sent), and both wait for a bulk move ("Nuke all?" opened behind the
    // bulk panel and swallowed the session's scans).
    if (window.auditPressRefused && window.auditPressRefused('CMD:EJECTALL')) return;
    if (window.bulkMovePressWaits && window.bulkMovePressWaits('Eject All')) return;
    const target = String(loc == null ? '' : loc).trim();
    // Never prompt, let alone send, an Eject All with no location: the backend
    // matcher reads "" as every Unassigned spool (2026-09-13). The scan route
    // refuses first (ejectAllFromScan in inv_cmd.js); this backstops any other
    // caller.
    if (!target) {
        showToast('Eject All needs a location: open one in the Location Manager first', 'warning', 7000);
        if (window.logClientEvent) window.logClientEvent('⚠️ Eject All ignored: no location was given', 'WARNING');
        return;
    }
    // Group 41.1: ask the server first. A room, a printer that isn't a head, a
    // row FCC only knows from its spools and the Unassigned/Unknown lists are
    // refused there (and logged), so the user never answers "Nuke all?" only to
    // be refused. One rule, one wording, in logic.eject_all_block_reason.
    setProcessing(true);
    window.fetchT('/api/manage_contents', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'clear_location', location: target, check_only: true }) })
        .then(r => r.json())
        .then((chk) => {
            setProcessing(false);
            if (!chk || chk.success === false) {
                showToast((chk && chk.msg) || 'Eject All was refused', 'warning', 9000);
                return;
            }
            promptSafety(`Nuke all unslotted in ${target}?`, () => _runEjectAll(target, {}));
        })
        .catch(() => { setProcessing(false); showToast("Eject-all failed", "error", 7000); });
};

// Group 41.2: run Eject All and say what really happened. The answer lists
// ejected / needs_unassign / failed / skipped_slotted / skipped_loaded; the toast
// is its one-line summary (an error toast when anything failed). A head that is
// printing asks first (the shared confirm), and the spools with no saved home
// get ONE "unassign?" prompt for the batch (Derek's Q1), whose Yes names them.
const _runEjectAll = (target, opts) => {
    const body = { action: 'clear_location', location: target };
    if (opts.confirmActivePrint) body.confirm_active_print = true;
    if (opts.unassignIds && opts.unassignIds.length) body.confirmed_unassign_ids = opts.unassignIds;
    setProcessing(true);
    window.fetchT('/api/manage_contents', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
        .then(r => r.json())
        .then((res) => {
            setProcessing(false);
            if (res && res.require_confirm && res.confirm_type === 'active_print' && window.confirmActivePrint) {
                window.confirmActivePrint({
                    activePrint: res.active_print, msg: res.msg,
                    host: document.getElementById('manageModal'),
                    onConfirm: () => _runEjectAll(target, Object.assign({}, opts, { confirmActivePrint: true })),
                });
                return;
            }
            const listed = res && Array.isArray(res.ejected);
            if (!listed) {
                if (res && res.success === true) {
                    // A bare success (no per-spool lists): done, nothing to itemise.
                    if (window.fetchLocations) window.fetchLocations();
                    refreshManageView(target);
                    showToast(res.msg || `Eject All on ${target}: done.`, 'success', 4000);
                    return;
                }
                // A refusal (a blocked view, an unreadable location): nothing ran.
                showToast((res && res.msg) || 'Eject All was refused', 'warning', 7000);
                return;
            }
            if (window.fetchLocations) window.fetchLocations();
            refreshManageView(target);
            const failed = res.failed || [];
            const needs = res.needs_unassign || [];
            const leftover = (res.skipped_slotted || []).length + (res.skipped_loaded || []).length;
            if (failed.length) showToast(res.msg, 'error', 9000);
            else if (needs.length || leftover) showToast(res.msg, 'warning', 7000);
            else showToast(res.msg, 'success', 4000);
            if (needs.length && !opts.unassignIds) {
                requestConfirmation(res.unassign_msg || `Unassign ${needs.length} spool(s) with no saved home?`,
                    () => _runEjectAll(target, Object.assign({}, opts, { unassignIds: needs })));
            }
        })
        .catch(() => { setProcessing(false); showToast("Eject-all failed", "error", 7000); });
};

// Group 70d.3: the location window's one 🖨️ Print labels… is inv_place_labels.js's
// window.printCurrentLocationLabels (it opens the place's window).

// L271 Phase 5 — explicit Parent selector helpers. The hierarchy used to be
// implicit in the LocationID; the Edit modal now exposes parent_id directly.
//   _LOC_PARENT_AUTO → omit parent_id on save (backend derives from the ID /
//                      preserves the existing value)
//   _LOC_PARENT_NONE → send parent_id:null (explicit top-level)
//   any other value  → that LocationID (validated server-side: must exist, no
//                      self/descendant cycle)
const _LOC_PARENT_AUTO = '__auto__';
const _LOC_PARENT_NONE = '__none__';
const _locUC = (v) => String(v == null ? '' : v).toUpperCase();

// Every descendant id of a row (excludes self). Cycle-guarded. Used to keep the
// Parent <select> from offering a row's own subtree (which would make a cycle).
const _locDescendants = (idUpper) => {
    // Group-34 Phase 0: walk the shared window.buildLocationTree child-map
    // (childrenOf stores rows → map to UC ids here). Byte-identical to the old
    // inline map for descendants of a real node.
    const { childrenOf } = window.buildLocationTree(state.allLocations || [], { uc: _locUC });
    const kidsOf = (id) => (childrenOf.get(id) || []).map(r => _locUC(r.LocationID));
    const out = new Set();
    const stack = [...kidsOf(idUpper)];
    while (stack.length) {
        const c = stack.pop();
        if (out.has(c)) continue;
        out.add(c);
        kidsOf(c).forEach(g => { if (!out.has(g)) stack.push(g); });
    }
    return out;
};

// Mirror locations_db.immediate_parent_for: longest existing-row prefix, else
// the flat first segment. Drives the "Auto" breadcrumb preview.
const _locAutoDeriveParent = (lid) => {
    const s = String(lid || '').trim().toUpperCase();
    if (!s.includes('-')) return null;
    const parts = s.split('-');
    const ids = new Set((state.allLocations || []).map(r => _locUC(r.LocationID)));
    for (let i = parts.length - 1; i >= 1; i--) {
        const cand = parts.slice(0, i).join('-');
        if (ids.has(cand)) return cand;
    }
    return parts[0];
};

// Root→parent friendly chain for the breadcrumb readout. Cycle-guarded.
const _locBreadcrumbChain = (parentIdUpper) => {
    if (!parentIdUpper) return null;
    // Group-34 Phase 0: walk UP via the shared tree's parentOf map. parentOf
    // returns null at the first non-real parent, so the chain terminates
    // exactly where the old byId.has() guard did.
    const { byId, parentOf } = window.buildLocationTree(state.allLocations || [], { uc: _locUC });
    const rows = [];
    const seen = new Set();
    let cur = parentIdUpper;
    while (cur && byId.has(cur) && !seen.has(cur)) {
        rows.push(byId.get(cur));
        seen.add(cur);
        cur = parentOf.get(cur) || null;
    }
    rows.reverse();
    if (!rows.length) return null;
    return rows.map(r => r.Name || r.LocationID).join(' › ');
};

const _syncParentBreadcrumb = () => {
    const el = document.getElementById('edit-parent-breadcrumb');
    const sel = document.getElementById('edit-parent');
    if (!el || !sel) return;
    const v = sel.value;
    if (v === _LOC_PARENT_NONE) { el.textContent = '↳ Top level (no parent)'; return; }
    if (v === _LOC_PARENT_AUTO) {
        // Auto with the ID as it was leaves the parent as it is (the server's rule, in
        // routes_locations.py): the line said the one its ID would give, and Save did
        // nothing of the kind (Group 73).
        const id = document.getElementById('edit-id').value;
        const row = (state.allLocations || []).find((r) => String(r.LocationID) === document.getElementById('edit-original-id').value);
        if (row && String(row.LocationID) === id && 'parent_id' in row) {
            const kept = _locUC(row.parent_id);
            el.textContent = kept ? `↳ Auto: stays in ${_locBreadcrumbChain(kept) || kept} (the ID is as it was)`
                : '↳ Auto: stays at the top level (the ID is as it was)';
            return;
        }
        const chain = _locBreadcrumbChain(_locAutoDeriveParent(id || ''));
        el.textContent = chain ? `↳ Auto: ${chain}` : '↳ Auto: top level (from its ID)';
        return;
    }
    const chain = _locBreadcrumbChain(_locUC(v));
    el.textContent = chain ? `↳ ${chain}` : `↳ ${v}`;
};

// Kinds offered as parents, in display order. Virtual/Unknown/Unassigned and
// toolheads-as-leaves are intentionally NOT excluded here (a toolhead CAN hold
// a child box) except the synthetic buckets, which can't be a real parent.
const _LOC_PARENT_KINDS = ['Room', 'Wall Shelf', 'Row', 'Cart', 'Printer', 'Section', 'Shelf',
    'Storage', 'Dryer Box', 'Tool Head', 'No MMU Direct Load', 'MMU Slot']; // toolhead-type-ok: the parent picker's kinds, in display order

// L271 Phase 5 — the Type dropdown is now data-driven (built-ins + any custom
// types you add) so it isn't capped at a hardcoded list. Built-in types + their
// friendly labels; the shelf hierarchy is Room > Wall Shelf > Row > Section.
const _LOC_BUILTIN_TYPES = [
    { v: 'Storage', l: 'Storage Box' },
    { v: 'Dryer Box', l: 'Dryer Box' },
    { v: 'Section', l: 'Section' },
    { v: 'Shelf', l: 'Shelf' },
    { v: 'Wall Shelf', l: 'Wall Shelf (grouping)' },
    { v: 'Row', l: 'Row (grouping)' },
    { v: 'Room', l: 'Room' },
    { v: 'Cart', l: 'Cart' },
    { v: 'Sliding Drawer', l: 'Sliding Drawer' },
    { v: 'Printer', l: 'Printer' },
    { v: 'Tool Head', l: 'Tool Head' }, // toolhead-type-ok: an option of the Type dropdown
    { v: 'No MMU Direct Load', l: 'No MMU Direct Load' }, // toolhead-type-ok: an option of the Type dropdown
    { v: 'MMU Slot', l: 'MMU Slot' }, // toolhead-type-ok: an option of the Type dropdown
    { v: 'Virtual Room', l: 'Virtual Room / Zone' },
];
const _LOC_CUSTOM_TYPES_KEY = 'fcc.locMgr.customTypes';
const _readLocCustomTypes = () => {
    try { const v = JSON.parse(localStorage.getItem(_LOC_CUSTOM_TYPES_KEY) || '[]'); return Array.isArray(v) ? v : []; }
    catch (_) { return []; }
};
const _addLocCustomType = (t) => {
    t = String(t || '').trim();
    if (!t) return;
    const cur = _readLocCustomTypes();
    if (!cur.some(x => String(x).toLowerCase() === t.toLowerCase())) {
        cur.push(t);
        try { localStorage.setItem(_LOC_CUSTOM_TYPES_KEY, JSON.stringify(cur)); } catch (_) { /* private mode */ }
    }
};

// Populate #edit-type from built-ins + custom types (persisted in localStorage
// AND derived from any Type already in use on a row, so a custom type survives a
// fresh browser). Selects `currentType` (added as a one-off if otherwise unseen,
// so editing a row never silently drops its Type). Clears the free-text input.
const _populateTypeSelect = (currentType) => {
    const sel = document.getElementById('edit-type');
    if (!sel) return;
    const esc = window.escHtml || ((s) => s);
    const builtinLower = new Set(_LOC_BUILTIN_TYPES.map(t => t.v.toLowerCase()));
    // Synthetic-only types (the Unassigned/UNKNOWN virtual rows) aren't things a
    // user creates — don't surface them as selectable custom types.
    const denied = new Set(['virtual', 'unknown']);
    const customs = new Map();  // lower -> display
    const consider = (t) => {
        t = String(t || '').trim().replace(/\s+/g, ' ');
        const lt = t.toLowerCase();
        if (t && !builtinLower.has(lt) && !denied.has(lt)) customs.set(lt, t);
    };
    _readLocCustomTypes().forEach(consider);
    (state.allLocations || []).forEach(r => consider(r.Type));
    const cur = String(currentType || '').trim();
    if (cur) consider(cur);  // never drop the edited row's own (possibly one-off) Type

    let html = _LOC_BUILTIN_TYPES.map(t => `<option value="${esc(t.v)}">${esc(t.l)}</option>`).join('');
    if (customs.size) {
        html += `<optgroup label="Custom">`;
        [...customs.values()].sort((a, b) => a.toLowerCase() < b.toLowerCase() ? -1 : 1)
            .forEach(t => { html += `<option value="${esc(t)}">${esc(t)}</option>`; });
        html += `</optgroup>`;
    }
    sel.innerHTML = html;
    if (cur) {
        const match = Array.from(sel.options).find(o => o.value.toLowerCase() === cur.toLowerCase());
        if (match) sel.value = match.value;
    }
    const ci = document.getElementById('edit-type-custom');
    if (ci) ci.value = '';
};

// Populate #edit-parent. currentParentId: undefined → default "Auto";
// null → "Top level"; a string → preselect that real parent (or fall back to
// "Auto" when it isn't a selectable row, e.g. a PM/PJ virtual-room prefix — so
// save omits parent_id and the backend preserves it).
const _populateParentSelect = (selfIdUpper, currentParentId) => {
    const sel = document.getElementById('edit-parent');
    if (!sel) return;
    const esc = window.escHtml || ((s) => s);
    const exclude = new Set();
    if (selfIdUpper) {
        exclude.add(selfIdUpper);
        _locDescendants(selfIdUpper).forEach(d => exclude.add(d));
    }
    const groups = new Map();
    (state.allLocations || []).forEach(r => {
        const idU = _locUC(r.LocationID);
        if (!idU || exclude.has(idU)) return;
        const t = String(r.Type || '');
        if (idU === 'UNASSIGNED' || t === 'Virtual' || t === 'Virtual Room' || t === 'Unknown' || !t) return;
        const kind = _LOC_PARENT_KINDS.includes(t) ? t : 'Other';
        if (!groups.has(kind)) groups.set(kind, []);
        groups.get(kind).push({ value: r.LocationID, label: r.Name ? `${r.Name} (${r.LocationID})` : r.LocationID });
    });

    let html = `<option value="${_LOC_PARENT_AUTO}">— Auto (from its ID) —</option>`
        + `<option value="${_LOC_PARENT_NONE}">— Top level (no parent) —</option>`;
    _LOC_PARENT_KINDS.concat(['Other']).forEach(kind => {
        const items = groups.get(kind);
        if (!items || !items.length) return;
        items.sort((a, b) => a.label.toLowerCase() < b.label.toLowerCase() ? -1 : 1);
        html += `<optgroup label="${esc(kind)}">`;
        items.forEach(it => { html += `<option value="${esc(it.value)}">${esc(it.label)}</option>`; });
        html += `</optgroup>`;
    });
    sel.innerHTML = html;

    if (currentParentId === undefined) {
        sel.value = _LOC_PARENT_AUTO;
    } else if (currentParentId === null) {
        sel.value = _LOC_PARENT_NONE;
    } else {
        const curU = _locUC(currentParentId);
        const match = Array.from(sel.options).find(o => o.value.toUpperCase() === curU);
        sel.value = match ? match.value : _LOC_PARENT_AUTO;
    }

    if (!sel._fccParentBound) {
        sel.addEventListener('change', _syncParentBreadcrumb);
        const idInput = document.getElementById('edit-id');
        if (idInput) idInput.addEventListener('input', () => {
            if (document.getElementById('edit-parent').value === _LOC_PARENT_AUTO) _syncParentBreadcrumb();
        });
        sel._fccParentBound = true;
    }
    _syncParentBreadcrumb();
};

window.openEdit = (id) => {
    // Group 46.5 — a row saved before the blank-ID guard can't be repaired here:
    // with no id to name it, saving appends a SECOND row and leaves the blank one
    // behind, and the next save says "already exists" (the original report).
    if (!String(id == null ? '' : id).trim()) {
        const msg = "This location has no Location ID, so it can't be edited — delete it with 🗑️ and add it again.";
        if (typeof showToast === 'function') showToast(msg, 'warning', 7000); else alert(msg);
        return;
    }
    const i = state.allLocations.find(l => l.LocationID == id);
    if (i) {
        modals.locMgrModal.hide();
        _locEditorTitle('Edit Location');
        document.getElementById('edit-original-id').value = id;
        document.getElementById('edit-id').value = id;
        document.getElementById('edit-name').value = i.Name;
        // Hotfix 2026-09-29 — lock the ID exactly where the server refuses to
        // change it: a printer that owns toolheads (they're grouped by its ID
        // prefix) and a toolhead on a printer's toolhead list (spools sit at its
        // ID). A mistyped, not-yet-registered toolhead stays fixable here. The
        // Name — what the printer status shows — is always editable.
        const idInput = document.getElementById('edit-id');
        const idUp = String(id).toUpperCase();
        const ownsHeads = i.Type === 'Printer' && (i.toolheads || []).some((t) => t && typeof t === 'object');
        const onPrinter = (state.allLocations || []).some((p) => p && p.Type === 'Printer'
            && (p.toolheads || []).some((t) => t && String(t.location_id || '').toUpperCase() === idUp));
        const idLocked = ownsHeads || onPrinter;
        idInput.readOnly = idLocked;
        idInput.title = idLocked ? "This ID can't change: its toolheads and the spools on them are filed under it. Change the Friendly Name instead." : '';
        // L271 Phase 5 — data-driven Type dropdown (built-ins + custom) so a
        // custom-typed row keeps its Type on edit.
        _populateTypeSelect(i.Type);
        document.getElementById('edit-max').value = i['Max Spools'];
        // L271 Phase 5 — populate the explicit Parent selector + breadcrumb.
        _populateParentSelect(_locUC(id), ('parent_id' in i) ? i.parent_id : undefined);
        // Group 70c: its own choice in a label set (inv_label_sets.js).
        if (window.fillLabelSetEditor) window.fillLabelSetEditor(i);
        modals.locModal.show();
        // 8.1 — auto-focus the Friendly Name field (the ID is rarely
        // edited; matches vendorEditModal pattern). Select-all so the
        // user can immediately overtype.
        const locModalEl = document.getElementById('locModal');
        if (locModalEl && idLocked) {
            // Unlock again for the next Add / Edit that reuses this modal.
            locModalEl.addEventListener('hidden.bs.modal', () => {
                idInput.readOnly = false;
                idInput.title = '';
            }, { once: true });
        }
        if (locModalEl) {
            locModalEl.addEventListener('shown.bs.modal', () => {
                const n = document.getElementById('edit-name');
                if (n) { n.focus(); n.select(); }
            }, { once: true });
        }
    }
};

window.closeEdit = () => { modals.locModal.hide(); modals.locMgrModal.show(); };

// Group 73: the window is the same one for a new place and for an old one.
const _locEditorTitle = (words) => {
    const el = document.getElementById('locModalTitle');
    if (el) el.textContent = words;
};
// However it closes, the Location List comes back: Escape and a click outside are Bootstrap's own
// way out and left the page bare, where Cancel, ✕ and a save bring the list. Nothing else closes
// it. The second press of a double click that closed it is held: it would land on the list's row
// under it, on a 🗑️ or a ✏️.
const _installLocEditorWayBack = () => {
    const el = document.getElementById('locModal');
    if (!el || el._fccWayBack) return;
    el._fccWayBack = true;
    el.addEventListener('hide.bs.modal', (e) => {
        if (e.target !== el) return;
        if (window.fccShieldNextPress) window.fccShieldNextPress();
        setTimeout(() => { if (!el.classList.contains('show')) modals.locMgrModal.show(); }, 0);
    });
};
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _installLocEditorWayBack);
else _installLocEditorWayBack();

const _LOC_ID_REFUSED_WORDS = 'A Location ID can\'t have \' " < or > in it. Use letters, numbers, spaces, - or _.';
// One save at a time: a double Enter (or click) used to POST twice, and the
// second create/rename answered "already exists" just after the first succeeded.
let _locSaveInFlight = false;
window.saveLocation = () => {
    if (_locSaveInFlight) return;
    // Group 46.5 — a blank LocationID is refused here and by the server (400).
    // Checked before anything else, so a refused save persists no custom Type.
    const _idEl = document.getElementById('edit-id');
    if (!String((_idEl && _idEl.value) || '').trim()) {
        const msg = 'Enter a Location ID before saving.';
        if (typeof showToast === 'function') showToast(msg, 'error', 7000); else alert(msg);
        if (_idEl) _idEl.focus();
        return;
    }
    // Group 71.2: the server's rule and words (locations_db.id_refusal), said before
    // anything is sent. A place that has such an ID already keeps it.
    if (/['"<>]/.test(_idEl.value) && _idEl.value !== document.getElementById('edit-original-id').value) {
        if (typeof showToast === 'function') showToast(_LOC_ID_REFUSED_WORDS, 'error', 7000); else alert(_LOC_ID_REFUSED_WORDS);
        _idEl.focus();
        return;
    }
    // L271 Phase 5: a non-empty free-text custom Type wins over the dropdown so
    // you can add a brand-new type on the fly (persisted for next time). One typed
    // that FCC has already ("dryer box") is that one, as the server saves it, and is
    // never kept as a Type of your own (Group 71.4).
    const _typed = String((document.getElementById('edit-type-custom') || {}).value || '').trim().replace(/\s+/g, ' ');
    const _builtin = _LOC_BUILTIN_TYPES.find(t => t.v.toLowerCase() === _typed.toLowerCase());
    const _typeVal = _builtin ? _builtin.v : (_typed || document.getElementById('edit-type').value);
    if (_typed && !_builtin) _addLocCustomType(_typed);
    const new_data = {
        LocationID: document.getElementById('edit-id').value,
        Name: document.getElementById('edit-name').value,
        Type: _typeVal,
        "Max Spools": document.getElementById('edit-max').value
    };
    // Group 70c: its own choice in a label set ('' follows its kind).
    if (window.labelSetEditorValues) Object.assign(new_data, window.labelSetEditorValues());
    // L271 Phase 5 parent contract: Auto → omit parent_id (backend derives /
    // preserves); Top level → explicit null; otherwise the chosen LocationID.
    const pv = (document.getElementById('edit-parent') || {}).value;
    if (pv === _LOC_PARENT_NONE) new_data.parent_id = null;
    else if (pv && pv !== _LOC_PARENT_AUTO) new_data.parent_id = pv;

    _locSaveInFlight = true;
    fetch('/api/locations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ old_id: document.getElementById('edit-original-id').value, new_data })
    })
        .then(async r => {
            let body = {};
            try { body = await r.json(); } catch (_) { /* non-JSON */ }
            if (!r.ok || body.success === false) {
                // Keep the modal open so the user can correct the parent/id.
                const msg = body.error || `Save failed (HTTP ${r.status})`;
                if (typeof showToast === 'function') showToast(msg, 'error', 7000); else alert(msg);
                return;
            }
            // Saved, but e.g. a new toolhead couldn't join its printer's
            // toolhead list on its own — say what to do next.
            if (body.warning && typeof showToast === 'function') showToast(body.warning, 'warning', 9000);
            modals.locModal.hide(); modals.locMgrModal.show(); fetchLocations();
            // A printer rename or a toolhead joining a printer changes the
            // printer map that Quick-Swap / Feeds cache for the page's life.
            const _oldRow = (state.allLocations || []).find((l) => l.LocationID == document.getElementById('edit-original-id').value);
            if (_isPrinterTopologyType(new_data.Type) || (_oldRow && _isPrinterTopologyType(_oldRow.Type))) _announcePrinterMapChange();
        })
        .catch(e => {
            console.error(e);
            const msg = window.fccNoAnswer(`${new_data.LocationID} was saved`, 'Look in the Location List before you save it again.');
            if (typeof showToast === 'function') showToast(msg, 'error', 7000); else alert(msg);
        })
        .finally(() => { _locSaveInFlight = false; });
};

// Group 46.2 — Enter in the location editor saves it (the CLAUDE.md "Enter
// confirms" idiom). The editor had no Enter-to-save, and the global scan
// accumulator (scripts.html) skips only INPUT/TEXTAREA targets, so a letter
// typed on the Type <select> (native typeahead) landed in state.scanBuffer and
// Enter then submitted it as a scan of "t".
// Deliberately NOT a global "ignore SELECT" in the scanner: a focused dropdown
// would then swallow a blind barcode scan. So a scan on a dropdown or a button
// is left to the accumulator. Whose Enter it is there is judged on the keys
// typed on that control while it has the focus, never on the accumulator's
// buffer, which spans 2 s and every control (Group 61 review 2: a person's
// "pr" on the Type select made their Enter on the Parent, or on Save, a
// scan). An Enter on a control nothing was typed on is a person's, unless the
// buffer is plainly a scan (a burst, a ':' or '/'). On a dropdown (Group 61
// and its reviews), a scan is a burst, a ':' or '/' (no typeahead produces
// one), or a search that matches the start of none of its options: the
// search the browser holds, its keys since its own 1 s reset. A person types
// to jump to an option ("dr" for Dryer Box, "3" for a custom type "3D Printer
// Shelf" or a parent "2nd Floor", "d" and a second later "s" for Section),
// while a slower scanner's bare-number label ("57") or old label with no
// prefix ("PM-DB-1") saved the form. The scan's letters had moved the
// dropdown by typeahead too ("CMD:NEXT" moved the Parent to the next place
// starting with C), so it is put back to what it held before the scan's own
// first key (a person's jump just before the scan stays, review 2), the scan
// goes out without that jump glued in front, and a toast says so. On a
// button, a scan is two keys or more typed on it, one under 500 ms ago, a
// burst, or a ':' or '/' (window.enterIsAScan's rule, on its own keys). A
// Space inside a scan presses no button, and on a dropdown none inside a
// label (a LocationID may hold one: "LOC:GARAGE SHELF" clicked a focused
// Cancel), while a person's Space stays part of their typeahead ("bin 2":
// held off for 500 ms, review 2, the browser stopped on "Bin 1" and Enter
// saved it). A person's own key (an arrow, Tab, Home, a held key's repeats)
// ends the keys before it. A scan typed INTO a text field never reaches the
// accumulator at all; the shared field-scan capture installed below hands it to
// the scan path and restores the field before this handler could save it: any
// burst (no name, id or count is typed 3 keys and an Enter inside 150 ms), a
// whole FCC label at any speed, or digits faster than a person types (Group 61,
// Derek 2026-10-29: "if a scan came in, it should go to a buffer or load a
// card, but not input data"; a slower scanner's "LOC:LR-MDB-1" was saved as
// the location's name).
// Enter on a button activates that button. The accumulator cancels every Enter
// outside INPUT/TEXTAREA, which also killed native button activation, and it
// would have submitted leftover typeahead letters as a scan.
// The parent tree picker mounts on document.body, so its keys never pass
// through #locModal; it neutralises its own Enter.
// Do these keys, typed on a dropdown, jump to one of its options? The start of
// an option's text, or one letter again and again (which steps through the
// options starting with it), as the browser's typeahead reads them. The dropdown
// helpers live in inv_core.js since Group 70.4 (d), shared with the Label Backlog
// (window.fccSelectScan); read when the code runs, never while this file loads.
const _locTypeaheadMatches = (sel, typed) => window.fccSelectScan.matches(sel, typed);
const _installLocEditorEnterToSave = () => {
    const modalEl = document.getElementById('locModal');
    if (!modalEl || modalEl._fccEnterToSave) return;
    modalEl._fccEnterToSave = true;
    if (window.installFieldScanCapture) {
        window.installFieldScanCapture({
            match: (el) => el.tagName === 'INPUT' && !!(el.closest && el.closest('#locModal')),
            isScanPayload: () => true,
            labels: true,
        });
    }
    const scanState = () => ((typeof state !== 'undefined') ? state : window.state) || null;
    const scanBuf = () => { const st = scanState(); return st && typeof st.scanBuffer === 'string' ? st.scanBuffer : ''; };
    // The dropdown helpers (inv_core.js's window.fccSelectScan) are read at each
    // key, never here: this runs while the file loads, and a harness that loads
    // this file without inv_core.js has none.
    const S = () => window.fccSelectScan;
    const payload = (text) => S().payload(text);
    const IN_FLIGHT_MS = 500, RESET_MS = 2000;
    const PERSON_KEYS = ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Tab', 'Home', 'End',
        'PageUp', 'PageDown', 'Backspace', 'Delete', 'Escape'];
    // The keys typed on the dropdown or button that has the focus, each with
    // its time and the dropdown's value before it.
    let run = null;   // { el, keys: [{ k, t, before }] }
    const keysOn = (el, now) => (run && run.el === el && run.keys.length
        && now - run.keys[run.keys.length - 1].t <= RESET_MS) ? run.keys : [];
    const textOf = (keys) => S().textOf(keys);
    // A burst at the end of the keys: 3 or more inside 150 ms of the first of
    // them, the Enter (now) included (the accumulator's 'barcode' test).
    const burstAt = (keys, now) => S().burstAt(keys, now);
    // The search the browser's typeahead holds after keys[end - 1]: the keys
    // since its own 1 s reset.
    const searchOf = (keys, end) => S().searchOf(keys, end);
    // Where a scan starts among a dropdown's keys: after a pause (longer than
    // the scan's own keys, twice over, and than a burst's 150 ms) that ends a
    // person's jump to an option, else at the first of them.
    const scanFrom = (sel, keys) => S().scanFrom(sel, keys);
    // Its `change` updates the breadcrumb and a suggested id.
    const SELECT_NAMES = { 'edit-parent': 'Parent', 'edit-type': 'Type',
        'edit-label-set-own': 'Its own label', 'edit-label-set-slots': 'Its slots' };
    const putSelectBack = (sel, value) => S().putBack(sel, value, SELECT_NAMES[sel.id] || 'The dropdown');
    // The scan the accumulator sends at this Enter is the control's own keys
    // from `from`: keys typed on another control first, or a person's jump
    // just before the scan, are no part of it.
    const scanIsOnly = (keys, from) => S().scanIsOnly(keys, from);
    modalEl.addEventListener('keydown', (e) => {
        if (e.isComposing) return;
        const tag = ((e.target && e.target.tagName) || '').toUpperCase();
        const ctl = tag === 'SELECT' || tag === 'BUTTON';
        if (ctl && !S()) return;   // no inv_core.js: nothing to judge a dropdown's keys with
        const now = Date.now();
        if (e.ctrlKey || e.altKey || e.metaKey || (e.key !== 'Enter' && (e.repeat || PERSON_KEYS.includes(e.key)))) {
            if (ctl) run = null;
            return;
        }
        if (ctl && e.key.length === 1) {
            const keys = keysOn(e.target, now);
            if (e.key === ' ') {
                if (payload(textOf(keys)) || (tag === 'BUTTON' && keys.length && now - keys[0].t < IN_FLIGHT_MS)) {
                    e.preventDefault();   // inside a scan: the scan accumulator still reads it
                } else if (tag === 'BUTTON') {
                    return;               // a person's press of the button
                }
            }
            if (!keys.length) run = { el: e.target, keys: [] };
            run.keys.push({ k: e.key, t: now, before: tag === 'SELECT' ? e.target.value : null });
            return;
        }
        if (e.key !== 'Enter') return;
        // A held key repeats keydown, and the modal stays focusable for its
        // ~150 ms fade after a successful save: neither may save again, nor
        // press a focused button (Group 50.6: Enter presses one now), so the
        // editor cancels it itself instead of leaning on the accumulator.
        if (e.repeat || !modalEl.classList.contains('show')) { e.preventDefault(); return; }
        if (tag !== 'INPUT' && !ctl) return;
        if (ctl) {
            const keys = keysOn(e.target, now);
            run = null;
            let scan;
            if (!keys.length) {
                // A scanner set to end with CR LF sends a second Enter right after the
                // scan's, which the accumulator marked (state.lastScanEnterAt, the 100 ms of
                // window.enterIsAScan): it is the scan's too, and presses nothing. Nothing was
                // typed on the control since and the buffer is empty, so it read as a
                // person's: it saved the form, or pressed the focused Cancel (the check of
                // Group 66.10's review fixes, round 4; older, Group 61's rule).
                const st = scanState();
                if (st && st.lastScanEnterAt && now - st.lastScanEnterAt < 100) {
                    e.preventDefault();
                    return;
                }
                scan = (window.isScannerBurst && window.isScannerBurst()) || payload(scanBuf().trim());
            } else if (tag === 'SELECT') {
                scan = burstAt(keys, now) || payload(textOf(keys))
                    || !_locTypeaheadMatches(e.target, searchOf(keys, keys.length));
            } else {
                const typed = textOf(keys).trim();
                scan = typed.length >= 2 || now - keys[0].t < IN_FLIGHT_MS || payload(typed) || burstAt(keys, now);
            }
            if (scan) {
                if (keys.length) {
                    const from = tag === 'SELECT' ? scanFrom(e.target, keys) : 0;
                    if (tag === 'SELECT') putSelectBack(e.target, keys[from].before);
                    scanIsOnly(keys, from);
                }
                return;   // the scan accumulator has it
            }
        }
        e.preventDefault();
        // The accumulator is a bubble-phase listener on `document`, so stopping
        // here keeps it from seeing this Enter; the typeahead letters it already
        // collected are cleared now and again after this tick (the L298 idiom).
        e.stopImmediatePropagation();
        if (window.clearScanBuffer) window.clearScanBuffer();
        if (tag === 'BUTTON') { e.target.click(); return; }
        window.saveLocation();
    });
    if (window.registerShortcut) {
        window.registerShortcut({
            id: 'loc-edit-enter-save', scope: 'Location Editor', keys: ['Enter'],
            description: 'Save the location from any field, including the Type and Parent dropdowns.',
        });
    }
};
// After load: #locModal must exist, and scripts.html loads this file BEFORE
// shortcuts_registry.js (the fab_drag.js / inv_cmd.js registration idiom).
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _installLocEditorEnterToSave);
} else {
    _installLocEditorEnterToSave();
}

// Group-34 add-redesign (S2/S4): infer a child's Type + Max Spools from the
// parent's kind, and auto-generate an editable LocationID from parent + type +
// next sibling index. Both are NON-BINDING pre-fills the user always sees and
// can override. Shelf hierarchy: Room → Wall Shelf → Row → Section (all
// unbounded, Max 0 = no cap); only slotted Dryer Boxes get a real Max. An
// UNKNOWN/custom parent kind falls back to Storage/1 — never structural/0 — so
// a child is always loadable (add-redesign correction #2).
const _inferChildDefaults = (parentType) => {
    switch (String(parentType || '').trim().toLowerCase()) {
        case 'room':       return { type: 'Wall Shelf', max: '0' };
        case 'wall shelf': return { type: 'Row',        max: '0' };
        case 'row':        return { type: 'Section',    max: '0' };
        case 'cart':       return { type: 'Storage',    max: '0' };
        default:           return { type: 'Storage',    max: '1' };
    }
};

// Short segment code per type for the auto-generated id (readable + never
// all-numeric, satisfying the NO-relabel invariant's LOC:-label contract).
const _TYPE_ABBR = {
    'wall shelf': 'WL', 'row': 'R', 'section': 'SC', 'cart': 'CT',
    'dryer box': 'DB', 'storage': 'ST', 'shelf': 'SH', 'sliding drawer': 'SD',
    'room': 'RM',
};
const _typeSegmentAbbr = (type) => {
    const t = String(type || '').trim().toLowerCase();
    if (_TYPE_ABBR[t]) return _TYPE_ABBR[t];
    const letters = t.replace(/[^a-z]/g, '').toUpperCase();
    return letters.slice(0, 2) || 'X';
};

// Suggest `PARENT-<ABBR><next>` — the next unused index among the parent's
// existing children whose id starts with that segment. New-rows-only; never
// renames an existing id.
const _suggestChildId = (parentId, type) => {
    // Without what a new id can't have: Save refused the id it had suggested itself, under
    // a place whose own has a quote (Group 71's review).
    const p = String(parentId || '').replace(/['"<>]/g, '').trim();
    if (!p) return '';
    const abbr = _typeSegmentAbbr(type);
    const prefix = `${p}-${abbr}`;
    const re = new RegExp('^' + prefix.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '(\\d+)$', 'i');
    let maxN = 0;
    (state.allLocations || []).forEach(r => {
        const m = re.exec(String(r.LocationID || '').trim());
        if (m) maxN = Math.max(maxN, parseInt(m[1], 10) || 0);
    });
    return `${prefix}${maxN + 1}`;
};

// The parent LocationID for the current CREATE flow ('' = top-level / global
// Add). Drives the auto-id regeneration when the user changes the Type.
let _locCreateParentId = '';

// Shared modal-open for CREATE (global Add + per-row Add-child). parentId
// undefined → global blank Add (Parent = Auto); a LocationID → Add-child
// pre-seeded under that row with inferred Type/Max + a suggested editable id.
const _openLocModalForCreate = ({ parentId, type, max, suggestId }) => {
    modals.locMgrModal.hide();
    _locEditorTitle('Add Location');
    _locCreateParentId = parentId ? String(parentId) : '';
    document.getElementById('edit-original-id').value = "";
    const idInput = document.getElementById('edit-id');
    const sid = suggestId ? _suggestChildId(parentId, type) : '';
    idInput.value = sid;
    idInput.dataset.fccAutogen = sid;   // remember the untouched suggestion
    document.getElementById('edit-name').value = "";
    document.getElementById('edit-max').value = max;
    _populateTypeSelect(type);
    _populateParentSelect('', parentId);   // undefined → Auto; a LocationID → pre-selected
    // Group 70c: a new location follows its kind in a label set (inv_label_sets.js).
    if (window.fillLabelSetEditor) window.fillLabelSetEditor(null);

    // Regenerate the suggested id when the Type changes — but ONLY in Add-child
    // mode with an untouched autogen id (never clobber a hand-typed id or an
    // edit). Bound once on the persistent <select> element.
    const typeSel = document.getElementById('edit-type');
    if (typeSel && !typeSel._fccAutoIdBound) {
        typeSel.addEventListener('change', () => {
            const ii = document.getElementById('edit-id');
            const orig = document.getElementById('edit-original-id');
            if (!ii || !orig || orig.value) return;                       // ADD mode only
            if (!_locCreateParentId) return;                             // Add-child only
            if (ii.value && ii.value !== ii.dataset.fccAutogen) return;  // user edited — respect it
            const ns = _suggestChildId(_locCreateParentId, typeSel.value);
            ii.value = ns; ii.dataset.fccAutogen = ns;
        });
        typeSel._fccAutoIdBound = true;
    }

    modals.locModal.show();
    // 8.1 — auto-focus the Location ID field on Add (the first field filled;
    // Edit focuses Friendly Name instead since ID is rarely changed).
    const locModalEl = document.getElementById('locModal');
    if (locModalEl) {
        locModalEl.addEventListener('shown.bs.modal', () => {
            const n = document.getElementById('edit-id');
            if (n) { n.focus(); if (n.select) n.select(); }
        }, { once: true });
    }
};

window.openAddModal = () => {
    // Global "Add Location": blank, Type Storage, Parent Auto (fresh id derives
    // its parent from the prefix).
    _openLocModalForCreate({ parentId: undefined, type: 'Storage', max: '1', suggestId: false });
};

// Group-34 (S1): per-row "➕ Add child" — keeps tree context; pre-seeds Parent =
// this row + inferred Type/Max + a suggested editable id. Suppressed on
// Printer/toolhead rows in the render (canAddChild), so this only fires on a
// shelf/leaf parent.
window.openAddChild = (parentId) => {
    const parent = (state.allLocations || []).find(l => String(l.LocationID) === String(parentId));
    if (!parent) {
        if (typeof showToast === 'function') showToast('Parent location not found — reload and try again.', 'error', 7000);
        return;
    }
    const inf = _inferChildDefaults(parent.Type);
    _openLocModalForCreate({ parentId: parent.LocationID, type: inf.type, max: inf.max, suggestId: true });
};

// Group-34 (S3): a mountOverlay expand/collapse tree picker for the Parent
// field, reachable via the "🌳 Browse…" button. Built over the shared
// window.buildLocationTree helper (the same structure the LM table renders
// from). It writes back into #edit-parent and emits the SAME save contract as
// the <select> — picking a node sets that LocationID; "Auto"/"Top level" map to
// the sentinels. Self + descendants + synthetic/excluded kinds are filtered out
// (no cycles), mirroring _populateParentSelect. The overlay never FORCES a
// concrete node onto a row whose parent isn't selectable (PM/PJ pseudo-prefix,
// Virtual parent) — it just pre-highlights whatever the <select> already holds
// (Auto in that case), per add-redesign correction #4.
window.openParentTreePicker = () => {
    const sel = document.getElementById('edit-parent');
    if (!sel) return;
    const locModalEl = document.getElementById('locModal');
    const selfIdUpper = _locUC(document.getElementById('edit-original-id').value || '');
    // Own the fetch — state.allLocations is only warm as a side-effect of the LM
    // render; fall back to it if the fetch fails.
    const build = (rows) => _renderParentTreePicker(
        Array.isArray(rows) && rows.length ? rows : (state.allLocations || []),
        selfIdUpper, sel, locModalEl);
    fetch('/api/locations')
        .then(r => (r.ok ? r.json() : Promise.reject()))
        .then(build)
        .catch(() => build(state.allLocations || []));
};

const _renderParentTreePicker = (rows, selfIdUpper, sel, locModalEl) => {
    const esc = window.escHtml || ((s) => s);
    // escAttr === escHtml (both escape quotes); fall back to escHtml, never to
    // identity — a raw LocationID in data-tp-val is a stored-XSS vector.
    const escA = window.escAttr || window.escHtml || ((s) => s);
    // Exclude self + its descendants + synthetic/excluded kinds — mirrors
    // _populateParentSelect's option set so the picker can't offer an invalid
    // parent. Compute descendants from the SAME rows the picker renders (NOT
    // state.allLocations) so the cycle guard can't miss a descendant a fresh
    // fetch surfaced but the last LM render didn't (divergent-source race).
    const { childrenOf: _allKids } = window.buildLocationTree(rows || [], { uc: _locUC });
    const _kidIds = (id) => (_allKids.get(id) || []).map(r => _locUC(r.LocationID));
    const exclude = new Set();
    if (selfIdUpper) {
        exclude.add(selfIdUpper);
        const stack = [..._kidIds(selfIdUpper)];
        while (stack.length) {
            const c = stack.pop();
            if (exclude.has(c)) continue;
            exclude.add(c);
            _kidIds(c).forEach(g => { if (!exclude.has(g)) stack.push(g); });
        }
    }
    const pickable = (rows || []).filter(r => {
        const idU = _locUC(r.LocationID);
        if (!idU || exclude.has(idU)) return false;
        const t = String(r.Type || '');
        if (idU === 'UNASSIGNED' || t === 'Virtual' || t === 'Virtual Room' || t === 'Unknown' || !t) return false;
        return true;
    });
    // buildLocationTree over the pickable set gives childrenOf + roots (a pickable
    // row whose parent isn't itself pickable floats to root — exactly right).
    const { childrenOf, roots } = window.buildLocationTree(pickable, { uc: _locUC });

    const cmp = (a, b) => (String(a.Name || a.LocationID).toLowerCase() < String(b.Name || b.LocationID).toLowerCase() ? -1 : 1);
    const flat = [];
    const visit = (row, depth) => {
        flat.push({ row, depth });
        (childrenOf.get(_locUC(row.LocationID)) || []).slice().sort(cmp).forEach(k => visit(k, depth + 1));
    };
    roots.slice().sort(cmp).forEach(r => visit(r, 0));

    const panel = document.createElement('div');
    panel.className = 'card bg-dark text-light shadow-lg';
    panel.style.cssText = 'width:min(35rem,92vw);max-height:80vh;display:flex;flex-direction:column;border:1px solid #0dcaf0;';
    let html = `
      <div class="card-header d-flex align-items-center justify-content-between">
        <span class="fw-bold text-info">🌳 Pick a parent location</span>
        ${window.fccHeaderHelpHtml ? window.fccHeaderHelpHtml('fcc-parent-tree-picker', 'picker').replace('fcc-help-head', 'fcc-help-head me-2') : ''}
        <button type="button" class="btn-close btn-close-white" data-tp="cancel" title="Cancel"></button>
      </div>
      <div class="px-3 pt-2 fcc-tp-flash" role="alert" style="color:#ffc107; min-height:1.5em;"></div>
      <div class="card-body p-0" style="overflow:auto;">
        <div class="list-group list-group-flush">
          <button type="button" class="list-group-item list-group-item-action bg-dark text-light fcc-tp-node" data-tp-val="${escA(_LOC_PARENT_NONE)}">— Top level (no parent) —</button>
          <button type="button" class="list-group-item list-group-item-action bg-dark text-light fcc-tp-node" data-tp-val="${escA(_LOC_PARENT_AUTO)}">— Auto (from its ID) —</button>`;
    flat.forEach(({ row, depth }) => {
        const pad = 12 + depth * 20;
        const label = row.Name ? `${row.Name} (${row.LocationID})` : row.LocationID;
        html += `<button type="button" class="list-group-item list-group-item-action bg-dark text-light fcc-tp-node" data-tp-val="${escA(row.LocationID)}" style="padding-left:${pad}px;">`
            + `<span class="text-muted small me-1">${depth ? '↳' : '📍'}</span>${esc(label)} `
            + `${window.typeBadgeHtml(row.Type, row.TypeColor, 'ms-1')}</button>`;
    });
    html += `</div></div>`;
    panel.innerHTML = html;

    let handle;
    // Group 61: a scan while the picker is open goes to the scan path, never to
    // a node (its Enter picked the highlighted parent and the scan was thrown
    // away). The picker holds scans as the slot picker does (processScan's open
    // question): a location's own label picks it as the parent, CMD:CANCEL
    // cancels, any other scan is refused with a note.
    let question = null;
    const unregister = () => {
        if (!question) return;
        const open = (window._fccOpenMoveQuestions || []).filter(q => q !== question);
        window._fccOpenMoveQuestions = open;
        window._fccOpenMoveQuestion = open.length ? open[open.length - 1] : null;
        question = null;
    };
    const flash = (msg) => { const f = panel.querySelector('.fcc-tp-flash'); if (f) f.textContent = msg; };
    const nodes = () => Array.from(panel.querySelectorAll('.fcc-tp-node'));
    const setActive = (idx) => {
        const ns = nodes();
        if (!ns.length) return;
        idx = (idx + ns.length) % ns.length;
        ns.forEach(n => { n.classList.remove('kb-active'); n.classList.remove('active'); });
        ns[idx].classList.add('kb-active'); ns[idx].classList.add('active');
        ns[idx].scrollIntoView({ block: 'nearest' });
        try { ns[idx].focus(); } catch (_) { /* noop */ }
    };
    const pick = (val) => {
        if (val === _LOC_PARENT_NONE || val === _LOC_PARENT_AUTO) {
            sel.value = val;
        } else {
            const curU = _locUC(val);
            let opt = Array.from(sel.options).find(o => o.value.toUpperCase() === curU);
            if (!opt) { opt = document.createElement('option'); opt.value = val; opt.textContent = val; sel.appendChild(opt); }
            sel.value = opt.value;
        }
        sel.dispatchEvent(new Event('change'));   // sync breadcrumb (bound in _populateParentSelect)
        unregister();
        if (handle) handle.cleanup();
    };

    panel.addEventListener('click', (e) => {
        if (e.target.closest('[data-tp="cancel"]')) { unregister(); if (handle) handle.cleanup(); return; }
        const node = e.target.closest('.fcc-tp-node');
        if (node) pick(node.dataset.tpVal);
    });
    panel.addEventListener('keydown', (e) => {
        const ns = nodes();
        const cur = ns.findIndex(n => n.classList.contains('kb-active'));
        // A Space inside a scan (a location id may hold one) presses no node;
        // the scan accumulator still reads it.
        if (e.key === ' ' && window.scanIsArriving && window.scanIsArriving()) { e.preventDefault(); return; }
        if (e.key === 'ArrowDown') { e.preventDefault(); setActive(cur + 1); }
        else if (e.key === 'ArrowUp') { e.preventDefault(); setActive(cur - 1); }
        else if (e.key === 'Enter') {
            // A scan's Enter is the scan's (Group 61): the accumulator sends it
            // to processScan, which brings it to this picker's question below.
            if (window.enterIsAScan && window.enterIsAScan()) return;
            if (window.fccEnterOnHelp && window.fccEnterOnHelp(e)) return;      // its ?: the help, never a parent
            // Same class as Group 46.2: this Enter reached the scan accumulator,
            // which submitted any letters typed in the picker as a scan
            // ("Unknown Code"). Picking a node consumes it.
            e.preventDefault();
            e.stopImmediatePropagation();
            if (window.clearScanBuffer) window.clearScanBuffer();
            // Group 50.6: Enter presses the button that has the focus (Cancel,
            // or a node reached by Tab), as a click does; else the highlighted
            // node, else the first. It picked a node even on a focused Cancel.
            const ae = document.activeElement;
            if (ae && panel.contains(ae) && ae.matches && ae.matches('button')) {
                if (ae.matches('[data-tp="cancel"]')) { unregister(); if (handle) handle.cleanup(); return; }
                if (ae.classList.contains('fcc-tp-node')) { pick(ae.dataset.tpVal); return; }
            }
            const n = ns[cur] || ns[0]; if (n) pick(n.dataset.tpVal);
        }
    });

    handle = window.mountOverlay({
        id: 'fcc-parent-tree-picker',
        content: panel,
        tier: 'standard',
        host: locModalEl,           // auto-clean if the edit modal closes underneath
        backdrop: true,
        backdropDismiss: true,
        occlude: ['#edit-parent', '#edit-type', '#edit-type-custom'],
        onEscape: () => { unregister(); handle.cleanup(); },
    });
    // (Closed any other way, its root leaves the page, and processScan drops a
    // question whose dialog has gone.)
    question = {
        title: 'Pick a parent location',
        element: handle.element,
        hint: 'Answer the question on screen first: pick a parent (or scan its label), or close the picker with ✕',
        cancel: () => { unregister(); handle.cleanup(); },
        flash,
        route: (text) => {
            const last = window.lastScanLabel ? window.lastScanLabel(text) : String(text).trim().toUpperCase();
            const m = /^LOC:(.+)$/.exec(last);
            if (!m || /:SLOT:\d+$/.test(last)) return false;
            const id = m[1].trim();
            const node = nodes().find(n => n.dataset.tpVal !== _LOC_PARENT_NONE && n.dataset.tpVal !== _LOC_PARENT_AUTO
                && _locUC(n.dataset.tpVal) === id);
            if (!node) {
                const why = `${id} isn't one of the parents offered here (this location itself, one inside it, or not a place): pick a parent, or close the picker with ✕`;
                flash(why);
                if (window.showToast) window.showToast(why, 'warning', 7000);
                // The Activity Log draws its lines as HTML: the scan's text is escaped.
                const esc = window.escHtml || ((s) => s);
                if (window.logClientEvent) window.logClientEvent(`⚠️ Scan "${esc(String(text).trim())}" ignored: ${esc(why)}`, 'WARNING');
                return 'refused';
            }
            pick(node.dataset.tpVal);
            return true;
        },
    };
    window._fccOpenMoveQuestions = (window._fccOpenMoveQuestions || []).concat([question]);
    window._fccOpenMoveQuestion = question;
    // Pre-highlight the currently-selected parent (or the first node) without
    // forcing a concrete node onto an Auto/unselectable-parent row.
    setTimeout(() => {
        const ns = nodes();
        const curVal = sel.value;
        let idx = ns.findIndex(n => n.dataset.tpVal === curVal || _locUC(n.dataset.tpVal) === _locUC(curVal));
        setActive(idx >= 0 ? idx : 0);
    }, 0);
};

// Hotfix 2026-09-29 — printer-topology rows (a Printer or a toolhead) feed the
// printer map other views cache for the page's life (Quick-Swap, Feeds); after
// changing one, drop the cache and tell them to refresh.
function _isPrinterTopologyType(t) {
    return window.isHeadOrPrinterType(t);
}
function _announcePrinterMapChange() {
    state.printerMap = null;
    document.dispatchEvent(new CustomEvent('inventory:locations-changed'));
}

// Hotfix 2026-09-29 — surface a refused delete (e.g. a printer that still has
// toolheads) instead of silently re-listing as if it had worked.
// Group 46.5 — a row saved before the blank-id guard has LocationID "", which
// ?id= can't name (the server answers 400). It goes to the explicit
// ?blank_id=1 path instead, which removes only the blank row(s).
const _deleteLocRequest = (id) => {
    if (String(id == null ? '' : id).trim()) {
        return { prompt: `Delete ${id}?`, url: `/api/locations?id=${encodeURIComponent(id)}` };
    }
    const row = (state.allLocations || []).find((l) => !String(l.LocationID || '').trim());
    const name = row && row.Name ? ` ("${row.Name}")` : '';
    return { prompt: `Delete the location with a blank Location ID${name}?`, url: '/api/locations?blank_id=1' };
};

// Group 41.3 (Claude's call 16): the prompt says what happens to the spools
// ("Delete CR-CT-2-R1? Its 3 spools go to Unassigned."), from one contents
// read; it falls back to the bare question if that read fails. It mirrors the
// server: a spool loaded on a head is left alone, an emptied Room counts only
// the spools filed on the Room itself, and a deployed spool keeps its place.
const _deletePromptFor = (id, req) => {
    const loc = String(id == null ? '' : id).trim();
    if (!loc) return Promise.resolve(req.prompt);
    const up = (v) => String(v == null ? '' : v).replace(/"/g, '').trim().toUpperCase();
    // Group 41 review: read STRICTLY. The fail-open read answered [] on a
    // Spoolman blip, so the prompt said "It holds no spools." about a box whose
    // spools the delete then unassigned. And count only the spools filed on this
    // row, as the server now does for every type.
    return fetch(`/api/get_contents?id=${encodeURIComponent(loc)}&strict=1`)
        .then((r) => (r.ok ? r.json() : null))
        .then((items) => {
            if (!Array.isArray(items)) {
                return `Delete ${loc}? FCC couldn't read its spools from Spoolman just now, `
                    + "so it can't say how many go to Unassigned.";
            }
            const list = items;
            const goes = list.filter((i) => !i.is_ghost && up(i.location) === up(loc));
            const kept = list.filter((i) => i.is_ghost && up(i.location) === up(loc)).length;
            let msg = `Delete ${loc}?`;
            if (goes.length === 1) msg += ` Its spool #${goes[0].id} goes to Unassigned.`;
            else if (goes.length > 1) msg += ` Its ${goes.length} spools go to Unassigned.`;
            else msg += ' It holds no spools.';
            if (kept) msg += ` ${kept} spool(s) deployed from it keep their place.`;
            return msg;
        })
        .catch(() => req.prompt);
};

window.deleteLoc = (id) => {
    const req = _deleteLocRequest(id);
    const run = (url) => fetch(url, { method: 'DELETE' })
        .then(async (r) => {
            let body = {};
            try { body = await r.json(); } catch (_) { /* non-JSON */ }
            // Group 41.3: a toolhead whose printer is printing asks first (the
            // shared confirm), then retries with the flag; it used to be
            // toasted as an error with no way to go on.
            if (r.status === 409 && body.status === 'requires_confirm' && window.confirmActivePrint) {
                window.confirmActivePrint({
                    activePrint: body.active_print, msg: body.msg,
                    onConfirm: () => run(url + '&confirm_active_print=1'),
                });
                return;
            }
            if (!r.ok || body.success === false) {
                const msg = body.error || body.msg || `Delete failed (HTTP ${r.status})`;
                if (typeof showToast === 'function') showToast(msg, 'error', 8000);
                return;
            }
            if (typeof showToast === 'function') showToast(body.msg || `Deleted ${id}.`, 'success', 4000);
            const _row = (state.allLocations || []).find((l) => l.LocationID == id);
            if (_row && _isPrinterTopologyType(_row.Type)) _announcePrinterMapChange();
        })
        .catch((e) => {
            console.error(e);
            if (typeof showToast === 'function') showToast(window.fccNoAnswer(`${id} was deleted`, 'The Location List shows what FCC has.'), 'error', 7000);
        })
        .then(fetchLocations);
    return _deletePromptFor(id, req).then((prompt) => requestConfirmation(prompt, () => run(req.url)));
};

