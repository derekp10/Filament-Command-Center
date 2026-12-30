/* MODULE: OVERLAY MOUNT — canonical helper for inline overlay surfaces (Group 15) */
//
// Replaces the ad-hoc createElement + focus-guard + escape-handler patterns
// scattered across weight_entry.js, weight_utils.js, duplicate_picker.js,
// inv_quickswap.js, and the force-location escape-confirm in inv_details.js.
// Every inline overlay should route through mountOverlay() so the next overlay
// author can't accidentally land underneath a modal, leak listeners, or break
// focus.
//
// Charter: Feature-Buglist.md L17 ("would-have-been Z-order incident #N") and
// docs/agent_docs/tasks/15-canonical-overlay-mount.md.
//
// API:
//   const handle = window.mountOverlay({
//       id: 'fcc-my-overlay',          // required
//       content: '<div>HTML or HTMLElement</div>',
//       tier: 'standard',              // 'standard' (20000) | 'confirm' (20100)
//       host: someModalElement,        // auto-cleanup on hidden.bs.modal/.offcanvas
//       backdrop: true,                // dark backdrop (default true)
//       backdropDismiss: false,        // click-outside cancels (default false)
//       focusGuard: true,              // capture-phase focusin neutralizer (default true)
//       trapTab: true,                 // Tab stays inside it while it is on top (default true)
//       initialFocus: '#my-input',     // selector or HTMLElement
//       onEscape: () => handle.cleanup(),  // default = handle.cleanup()
//       onBackdropClick: () => {},
//       occlude: ['select', '.fcc-offcanvas-search'],  // pointer-events:none while open
//       className: 'extra classes',    // applied to backdrop root
//   });
//   // handle = { element, panel, cleanup, setContent, id }
//
// Behaviors (each tied to a past incident — symptom checklist in CLAUDE.md):
//   - Mount target is ALWAYS document.body. 13.1 reverted mount-inside-modal in
//     89c6f39 because Bootstrap's modal subtree contains z-index, causing the
//     overlay to render below sibling modal chrome.
//   - Z-index ladder: 20000 (standard) / 20100 (confirm). Anything in the app
//     that needs to sit above a Bootstrap modal/offcanvas uses one of these.
//     Toast layer (11000) intentionally sits below — toasts shouldn't occlude
//     a confirm overlay. The ⌨️ shortcut list (dashboard.html) sits above both
//     (backdrop 20200, list 20201): it is read over whatever is open, and the
//     keys of what is under it stand down while it is up.
//   - Tab: `trapTab` (the default since Group 62.4) keeps Tab and Shift+Tab inside
//     the overlay while it is on top, wrapping at the ends, and brings a focus left
//     outside it to its first control. Group 58 review: Tab walked out of the Loose
//     spools list onto the audit panel's buttons, where a mouse can't reach and
//     nobody sees the focus, and Space pressed Cancel Audit; it was opt-in, and Bulk
//     Move's panel, the empty-weight prompt and most other overlays let Tab walk
//     out. It stops only Tab, with stopPropagation, so the document's other capture
//     listeners (the legacy picker's, which reads a Tab as a person's key) still
//     hear it. An overlay that cycles Tab itself on the document passes
//     `trapTab: false` with an `// own-tab:` comment naming its handler, or one Tab
//     moves the focus twice (tests/test_overlay_tab_canary.py).
//   - Focus guard: capture-phase focusin listener on document that
//     stopImmediatePropagation's events targeting the overlay subtree. Defeats
//     Bootstrap's modal _enforceFocus trap without subtree mounting.
//   - Host close cascade: if `host` is given (a Bootstrap modal or offcanvas),
//     subscribe to hidden.bs.modal / hidden.bs.offcanvas and run cleanup
//     automatically. No overlay outlives its parent.
//   - Occlusion: while open, any selector in `occlude` gets pointer-events:none
//     applied (and restored on cleanup). Buglist L233 lesson — <select> /
//     offcanvas elements under the host swallow clicks intended for overlay.
//   - Idempotent cleanup: calling cleanup() twice (or via host-close and then
//     manually) is a no-op. The first one dispatches `fcc:overlay-closed` on
//     document ({detail: {id, element}}), so the help window opened over the
//     overlay closes with it, and a mount dispatches `fcc:overlay-opened`, so a
//     dialog's help closes when another dialog opens over it (Group 55.3).
//   - Mounting with an `id` that's already mounted tears down the prior
//     handle first (re-mount).
//   - The overlay on top owns the keys: Escape is answered by the topmost one
//     only (the highest tier, then the last mounted), and window.isTopOverlay(el)
//     lets an overlay's own key handler ask the same (Group 57 review, round 6:
//     the first one mounted answered Escape, so Escape in the missing-tare
//     prompt cancelled the Quick-Weigh under it and left the prompt up).

(function () {
    const Z = Object.freeze({ standard: 20000, confirm: 20100 });
    window.OVERLAY_Z = Z;

    const _registry = new Map();

    function _toElement(content) {
        if (content && content.nodeType === 1) return content;
        const tpl = document.createElement('template');
        tpl.innerHTML = String(content == null ? '' : content).trim();
        return tpl.content.firstElementChild
            || (() => { const d = document.createElement('div'); d.innerHTML = String(content || ''); return d; })();
    }

    function _applyOcclusion(selectors) {
        if (!selectors || !selectors.length) return () => {};
        const touched = [];
        selectors.forEach((sel) => {
            try {
                document.querySelectorAll(sel).forEach((el) => {
                    touched.push([el, el.style.pointerEvents]);
                    el.style.pointerEvents = 'none';
                });
            } catch (_) { /* invalid selector — ignore */ }
        });
        return () => touched.forEach(([el, prev]) => { el.style.pointerEvents = prev; });
    }

    // The overlay on top: the highest tier, then the last mounted (each one
    // mounts at the end of <body>).
    function isTopOverlay(root) {
        let top = null;
        document.querySelectorAll('[data-overlay-mount="1"]').forEach((el) => {
            if (!top || (Z[el.dataset.overlayTier] || 0) >= (Z[top.dataset.overlayTier] || 0)) top = el;
        });
        return !!root && top === root;
    }

    // What Tab can land on right now: in the tab order, enabled and on screen. A radio
    // group is one stop, as in a browser: its checked radio, else its first (the review
    // of Group 62: with the trap the default, Tab walked onto each reason of the Low stock
    // reason dialog, and Enter on an unchecked one saved the checked one).
    const TAB_CANDIDATES = 'a[href], button, input, select, textarea, summary, [tabindex], [contenteditable="true"]';
    const _radioName = (el) => (el && el.tagName === 'INPUT' && el.type === 'radio' && el.name) ? el.name : null;
    function _tabStops(root) {
        const all = Array.from(root.querySelectorAll(TAB_CANDIDATES)).filter((el) => (
            el.tabIndex >= 0 && !el.matches(':disabled') && !el.closest('[inert]')
            && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden'));
        return all.filter((el) => {
            const name = _radioName(el);
            if (!name) return true;
            const group = all.filter((r) => _radioName(r) === name);
            return el === (group.find((r) => r.checked) || group[0]);
        });
    }

    // The stop Tab goes to next. From a focused element that is no stop itself (a list
    // row out of the tab order, the panel), the nearest stop that way; from a radio that
    // isn't its group's stop, its group's stop's neighbour, so Tab leaves the group.
    function _nextTabStop(stops, from, back) {
        const name = _radioName(from);
        let at = stops.indexOf(from);
        if (at === -1 && name) at = stops.findIndex((el) => _radioName(el) === name);
        if (at !== -1) return stops[(at + (back ? stops.length - 1 : 1)) % stops.length];
        const side = back ? Node.DOCUMENT_POSITION_PRECEDING : Node.DOCUMENT_POSITION_FOLLOWING;
        const near = stops.filter((el) => from.compareDocumentPosition(el) & side);
        return (back ? near[near.length - 1] || stops[stops.length - 1] : near[0] || stops[0]);
    }

    function mountOverlay(opts) {
        const o = opts || {};
        const id = o.id;
        if (!id) throw new Error('mountOverlay: id is required');

        const tier = o.tier === 'confirm' ? 'confirm' : 'standard';
        const backdrop = o.backdrop !== false;
        const backdropDismiss = o.backdropDismiss === true;
        const focusGuard = o.focusGuard !== false;
        const trapTab = o.trapTab !== false;
        const className = o.className || '';
        const occludeList = Array.isArray(o.occlude)
            ? o.occlude
            : (typeof o.occlude === 'string' ? [o.occlude] : null);

        const existing = _registry.get(id);
        if (existing && typeof existing.cleanup === 'function') {
            existing.cleanup();
        } else {
            const stale = document.getElementById(id);
            if (stale && stale.remove) stale.remove();
        }

        const zIndex = Z[tier];

        const root = document.createElement('div');
        root.id = id;
        if (className) root.className = className;
        root.dataset.overlayMount = '1';
        root.dataset.overlayTier = tier;
        root.style.cssText = (
            'position:fixed;inset:0;'
            + 'background:' + (backdrop ? 'rgba(0,0,0,0.55)' : 'transparent') + ';'
            + 'display:flex;align-items:center;justify-content:center;'
            + 'z-index:' + zIndex + ';'
        );

        const panel = _toElement(o.content);
        root.appendChild(panel);
        document.body.appendChild(root);

        const disposers = [];
        let cleanedUp = false;

        const handle = {
            id,
            element: root,
            panel,
            tier,
            zIndex,
            cleanup,
            setContent,
        };

        if (o.onBackdropClick || backdropDismiss) {
            const onClick = (e) => {
                if (e.target !== root) return;
                if (typeof o.onBackdropClick === 'function') {
                    try { o.onBackdropClick(); } catch (_) { /* noop */ }
                } else if (backdropDismiss) {
                    cleanup();
                }
            };
            root.addEventListener('click', onClick);
            disposers.push(() => root.removeEventListener('click', onClick));
        }

        const onKey = (e) => {
            if (e.key !== 'Escape') return;
            if (!isTopOverlay(root)) return;   // an overlay over this one answers it
            e.preventDefault();
            // stopImmediatePropagation prevents OTHER capture-phase listeners on
            // document (e.g. inv_loc_mgr.js's manage-modal Escape handler) from
            // also reacting — when an overlay handles Escape, the event is
            // fully consumed.
            e.stopImmediatePropagation();
            if (typeof o.onEscape === 'function') {
                try { o.onEscape(e); } catch (_) { cleanup(); }
            } else {
                cleanup();
            }
        };
        document.addEventListener('keydown', onKey, true);
        disposers.push(() => document.removeEventListener('keydown', onKey, true));

        if (trapTab) {
            const onTab = (e) => {
                if (e.key !== 'Tab' || e.ctrlKey || e.altKey || e.metaKey) return;
                if (!isTopOverlay(root)) return;       // an overlay over this one owns the keys
                e.preventDefault();
                e.stopPropagation();
                const stops = _tabStops(root);
                if (!stops.length) return;
                const from = document.activeElement;
                const next = (from && root.contains(from)) ? _nextTabStop(stops, from, e.shiftKey) : stops[0];
                next.focus();
            };
            document.addEventListener('keydown', onTab, true);
            disposers.push(() => document.removeEventListener('keydown', onTab, true));
        }

        if (focusGuard) {
            const guard = (e) => {
                if (root.contains(e.target)) e.stopImmediatePropagation();
            };
            document.addEventListener('focusin', guard, true);
            disposers.push(() => document.removeEventListener('focusin', guard, true));
        }

        disposers.push(_applyOcclusion(occludeList));

        if (o.host && typeof o.host.addEventListener === 'function') {
            const onHostClose = () => cleanup();
            o.host.addEventListener('hidden.bs.modal', onHostClose);
            o.host.addEventListener('hidden.bs.offcanvas', onHostClose);
            disposers.push(() => {
                try { o.host.removeEventListener('hidden.bs.modal', onHostClose); } catch (_) { /* noop */ }
                try { o.host.removeEventListener('hidden.bs.offcanvas', onHostClose); } catch (_) { /* noop */ }
            });
        }

        function setContent(newContent) {
            const newPanel = _toElement(newContent);
            if (handle.panel && handle.panel.parentNode === root) {
                root.replaceChild(newPanel, handle.panel);
            } else {
                root.innerHTML = '';
                root.appendChild(newPanel);
            }
            handle.panel = newPanel;
            return newPanel;
        }

        function cleanup() {
            if (cleanedUp) return;
            cleanedUp = true;
            // Closed by a press: its double click's second one reaches nothing under it (inv_core.js).
            if (typeof window.fccClosedByPress === 'function') window.fccClosedByPress();
            while (disposers.length) {
                const d = disposers.shift();
                try { d(); } catch (_) { /* noop */ }
            }
            try { root.remove(); } catch (_) { /* noop */ }
            if (_registry.get(id) === handle) _registry.delete(id);
            // Group 55.3: say so once, for what was opened over it: the help window
            // (shortcuts_registry.js) closes with the dialog it was opened for.
            try {
                document.dispatchEvent(new CustomEvent('fcc:overlay-closed', { detail: { id, element: root } }));
            } catch (_) { /* a page without CustomEvent: nothing listens there */ }
        }

        _registry.set(id, handle);

        // Group 55.3: say it opened, for the help window: a dialog's help closes when
        // another dialog opens over that dialog (it would be drawn under the help).
        try {
            document.dispatchEvent(new CustomEvent('fcc:overlay-opened', { detail: { id, element: root } }));
        } catch (_) { /* a page without CustomEvent: nothing listens there */ }

        if (o.initialFocus) {
            setTimeout(() => {
                if (cleanedUp) return;
                let target = o.initialFocus;
                if (typeof target === 'string') target = root.querySelector(target);
                if (target && typeof target.focus === 'function') {
                    try { target.focus(); } catch (_) { /* noop */ }
                }
            }, 0);
        }

        return handle;
    }

    function getOverlay(id) {
        return _registry.get(id) || null;
    }

    function closeOverlay(id) {
        const h = _registry.get(id);
        if (h && typeof h.cleanup === 'function') h.cleanup();
    }

    function closeAllOverlays() {
        Array.from(_registry.values()).forEach((h) => {
            try { h.cleanup(); } catch (_) { /* noop */ }
        });
    }

    window.mountOverlay = mountOverlay;
    window.isTopOverlay = isTopOverlay;
    window.getOverlay = getOverlay;
    window.closeOverlay = closeOverlay;
    window.closeAllOverlays = closeAllOverlays;
})();
