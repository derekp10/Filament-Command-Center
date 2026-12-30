"""The windows Group 73 gave a ?, for test_help_windows_73_js.py (offline, the whole page) and
test_in_app_help_73_e2e.py (dev's page, real Bootstrap and SweetAlert2): what FCC answers them,
and how a test opens each one. Every answer is made up, so nothing on dev is read or written for
them.

A window: (its name here, the help's key, the script that opens it, the window's selector, what
to press next, the heading its help opens on). "Press next" are selectors to click in turn, a
text to type as "selector=text", or "key:Escape"; the heading is a question's own section, None
for a window whose help opens on its lines.
"""
from __future__ import annotations

from test_audit_find_and_tiles_58_js import SEARCH_ROWS
from test_audit_report_window_58_js import FULL
from test_text_size_guard import SAMPLE_AUDIT, SAMPLE_BULK, SAMPLE_LOOSE, SAMPLE_QUESTION, SAMPLE_REVIEW

ROWS = [{"LocationID": "ROOM-1", "Name": "Room one", "Type": "Room", "Max Spools": "0"},
        {"LocationID": "SHELF-1", "Name": "Top shelf", "Type": "Shelf", "Max Spools": "0", "parent_id": "ROOM-1"},
        {"LocationID": "DRYBOX-1", "Name": "Dry box", "Type": "Dryer Box", "Max Spools": "4", "parent_id": "ROOM-1"}]
VENDOR = {"id": 35, "name": "Acme", "empty_spool_weight": 200, "extra": {}}
FILAMENTS = [{"id": 12, "name": "Galaxy Black", "material": "PLA", "vendor": VENDOR, "color_hex": "111111", "extra": {}},
             {"id": 42, "name": "Jet Black", "material": "PLA", "vendor": VENDOR, "color_hex": "000000", "extra": {}}]
SPOOL = {"id": 57, "location": "SHELF-1", "archived": False, "remaining_weight": 640, "initial_weight": 1000,
         "used_weight": 360, "spool_weight": 200, "extra": {}, "filament": FILAMENTS[0]}
CANDIDATES = [{"id": i, "remaining_weight": g, "location": "SHELF-1", "archived": False, "filament_id": 12,
               "filament_name": "Black", "material": "PLA", "vendor_name": "Acme", "color_hex": "000000",
               "display": f"#{i} Acme PLA (Black)"} for i, g in ((42, 640), (57, 210))]
STOCK_ROW = {"filament_id": 12, "display": "Acme - PLA - Galaxy Black", "color": "111111", "grams": 120, "spools": 1,
             "spools_total": 1, "attributes": [], "excluded": None, "buy_url": None}

ANSWERS = {
    "/api/locations": ROWS,
    "/api/loose_spools": SAMPLE_LOOSE,
    "/api/audit_session": SAMPLE_AUDIT,
    "/api/cancel_deduct/pending": SAMPLE_REVIEW,
    "/api/bulk_move_session": SAMPLE_BULK,
    "/api/search": {"success": True, "results": SEARCH_ROWS},
    "/api/materials": {"success": True, "materials": ["PLA", "PETG"]},
    "/api/vendors": {"success": True, "vendors": [VENDOR]},
    "/api/vendors/35/merge_options": {"success": True, "same_name": [], "vendors": []},
    "/api/external/fields": {"success": True, "fields": {"filament": [], "spool": []}},
    "/api/filaments": {"success": True, "filaments": FILAMENTS},
    "/api/spools_by_filament": [SPOOL],
    "/api/spool_details": SPOOL,
    "/api/filament_details": FILAMENTS[0],
    "/api/stock_report": {"success": True, "threshold_g": 250, "low": [STOCK_ROW], "out": [], "excluded": []},
    "/api/get_multi_spool_filaments": [{"id": 12, "display": "Acme - Galaxy Black", "count": 2, "spool_ids": [42, 57]}],
    "/api/filament_attributes/report": {
        "success": True, "choices": ["Matte"], "hidden_choices": ["Old"], "counts": {"Matte": 1}, "affected_records": 1,
        "filaments": [{"id": 12, "vendor": "Acme", "material": "PLA", "name": "Galaxy Black", "attributes": ["Matte"],
                       "archived": False}]},
}
# What a POST a window makes to open is answered (dev's page: in the browser, never sent on).
POSTED = {
    "/api/filament_attributes/sweep_unused": {"success": True, "unused": ["Doomed"], "affected_records": 3},
}

_ADMIN = "() => { window.openConfigModal(); }"
_TAGS = "async () => { window.openConfigModal(); await window.configAttrsScan(); }"
_AUDIT = "() => { state.auditActive = true; window.updateAuditVisuals(); }"
_IMPORT = """async () => { window.openConfigModal();
    const real = window.fetch;
    window.fetch = (u, o) => (String(u).startsWith('/api/config/import') ? Promise.resolve({ ok: true, status: 200,
        json: () => Promise.resolve({ ok: true, dry_run: true, ignored: ['printer_map'],
            diff: [{ key: 'low_stock_g', label: 'Low-stock threshold (g)', from: 250, to: 300 }] }) }) : real(u, o));
    const box = document.getElementById('cfgio-file'), dt = new DataTransfer();
    dt.items.add(new File(['{"low_stock_g": 300}'], 'saved.json', { type: 'application/json' }));
    box.files = dt.files; box.dispatchEvent(new Event('change')); }"""
_SPOOL = """() => { document.getElementById('detail-id').innerText = '57';
    bootstrap.Modal.getOrCreateInstance(document.getElementById('spoolModal')).show();
    document.getElementById('btn-spool-delete').click(); }"""
_FILAMENT = """() => { document.getElementById('fil-detail-id').innerText = '12';
    bootstrap.Modal.getOrCreateInstance(document.getElementById('filamentModal')).show();
    document.getElementById('%s').click(); }"""
_EDITFIL = ("() => window.openEditFilamentForm({ id: 12, name: 'Galaxy Black', material: 'PLA', color_hex: '111111',"
            " vendor: { id: 35, name: 'Acme' }, extra: {} })")
_ROWS_IN = "state.allLocations = %s;" % __import__("json").dumps(ROWS)

WINDOWS = [
    ("Edit Location", "location-editor", "() => { %s window.openEdit('SHELF-1'); }" % _ROWS_IN, "#locModal", [], None),
    ("Add Location", "location-editor", "() => { %s window.openAddModal(); }" % _ROWS_IN, "#locModal", [], None),
    ("the parent picker", "parent-picker",
     "() => { %s window.openEdit('SHELF-1'); window.openParentTreePicker(); }" % _ROWS_IN, "#fcc-parent-tree-picker", [], None),
    ("a location's QR", "location-qr", "() => { window.showGlobalQrModal('SHELF-1'); }", "#locQrViewModal", [], None),
    ("Loose spools", "loose-list", "() => { window.openLooseList({}); }", "#fcc-loose-list", [], None),
    ("an old label several share", "old-label",
     "(c) => { window.showLegacySpoolPicker({ legacy_id: '135', candidates: c }, { onSelect() {}, onAbort() {} }); }",
     "#fcc-legacy-picker-overlay", [], None),
    ("Force Location", "force-location", "() => { window.promptEditLocation('57', 'SHELF-1', { fromCard: true }); }",
     ".fcc-force-location", [], None),
    ("Cancel Override?", "force-location", "() => { window.promptEditLocation('57', 'SHELF-1', { fromCard: true }); }",
     "#fcc-escape-confirm-overlay", [".fcc-force-location .swal2-cancel"], "Cancel Override?"),
    ("the audit's panel", "audit-panel", _AUDIT, "#fcc-audit-panel-overlay", [], None),
    ("Done's question", "audit-done", "(q) => { window.askAuditDone(q); }", "#fcc-audit-done-question", [], None),
    ("the audit's report", "audit-report", "(r) => { window.openAuditReport(r, { after: true }); }", "#fcc-audit-report", [], None),
    ("Find a spool", "audit-find", "() => { window.openAuditFind({ tagOf: () => null }); }", "#fcc-audit-find", [], None),
    ("the bulk move's panel", "bulk-move", "() => { state.lastBulkMoveState = 'false|idle'; window.openBulkMovePanel({ user: true }); }",
     "#fcc-bulkmove-panel-overlay", [], None),
    ("Edit Filament", "edit-filament", _EDITFIL, "#editFilamentModal", [], None),
    ("Close without saving?", "edit-filament", _EDITFIL, "#editfil-esc-confirm",
     ["#editfil-name=Galaxy Blue", "#editFilamentModal .modal-header .btn-close"], "Close without saving?"),
    ("Edit Manufacturer", "vendor-editor", "() => { window.openVendorEditModal(35); }", "#vendorEditModal", [], None),
    ("Merge filament", "merge-filament", _FILAMENT % "btn-fil-merge", "#fcc-merge-filament-overlay", [], None),
    ("Merge forever", "merge-filament", _FILAMENT % "btn-fil-merge", "#fcc-merge-confirm-overlay",
     ["#fcc-merge-target-input=#42", "#fcc-merge-continue"], None),
    ("Delete a spool", "delete-question", _SPOOL, "#fcc-spool-delete-overlay", [], None),
    ("Delete a spool, its last step", "delete-question", _SPOOL, "#fcc-spool-delete-overlay",
     ["#fcc-spool-delete-overlay [data-fcc-delete-confirm]"], None),
    ("Delete a filament", "delete-question", _FILAMENT % "btn-fil-delete", "#fcc-filament-delete-overlay", [], None),
    ("Matched Prusament spool", "prusament-match",
     "() => { window.promptPrusamentMatched({ spool_id: 57, filament_id: 12, filament_name: 'Galaxy Black',"
     " filled: ['settings_bed_temp'], conflicts: [], spool_weight: null }); }", "#fcc-prusament-matched-overlay", [], None),
    ("the wizard's Weigh from Scale", "wizard-weigh",
     "() => { window.openWizardModal(); document.getElementById('wiz-spool-initial_weight').value = 1000;"
     " window.wizardOpenWeightEntry(); }", "#fcc-weight-entry-overlay", [], None),
    ("Settings", "settings", _ADMIN, "#configModal", [], None),
    ("Remove a tag", "settings", _TAGS, "#fcc-attr-remove-confirm", ["#configModal .config-attrs-rm-choice"], "Remove a tag"),
    ("Delete a tag from Spoolman", "settings", _TAGS, "#fcc-attr-purge-confirm", ["#configModal .config-attrs-purge-choice"],
     "Delete a tag from Spoolman"),
    ("Sweep Unused Tags", "settings", _TAGS, "#fcc-sweep-unused-overlay", ["#config-attrs-sweep-btn"], "🧹 Sweep Unused Tags"),
    ("Import settings", "settings", _IMPORT, "#fcc-config-import-overlay", [], "⬆ Import settings"),
    ("a label printer's question", "settings",
     "() => { window.openConfigModal(); window.settingsDangerConfirm({ id: 'fcc-lps-confirm', title: 'Take “Labels” off the list?',"
     " lines: ['Its waiting print jobs are cancelled.'], yesLabel: 'Take it off' }); }", "#fcc-lps-confirm", [],
     "Label printer questions"),
    ("Print Reviews", "print-review", "() => { window.openCancelReview(); }", "#fcc-cancel-review-overlay", [], None),
    ("Low stock", "low-stock", "() => { window.openLowStockPanel(); }", "#fcc-low-stock-overlay", [], None),
    ("Exclude from Low and Out", "low-stock", "() => { window.openLowStockPanel(); }", "#fcc-low-stock-reason",
     ["#fcc-low-stock-overlay [data-stock-exclude]"], "🔕 Exclude from Low and Out"),
    ("Search", "search", "() => { window.SearchEngine.open(); }", "#offcanvasSearch", [], None),
    ("the wizard's Advanced Search", "search",
     "() => { window.openWizardModal(); window.wizardOpenGlobalSearch(); }", "#offcanvasSearch", [], None),
    ("Multi-Spool Search", "multi-spool", "() => { window.findMultiSpoolFilaments(); }", "#multiSpoolModal", [], None),
]
IDS = [w[0] for w in WINDOWS]
# The opener's argument, where it takes one.
ARGS = {"an old label several share": CANDIDATES, "Done's question": SAMPLE_QUESTION, "the audit's report": FULL}


def open_window(page, window):
    """Open it as a person's presses would, and wait until it shows."""
    name, _key, opener, sel, then, _first = window
    page.evaluate(opener, ARGS.get(name))
    for step in then:
        if step.startswith("key:"):
            page.keyboard.press(step[4:])
        elif "=" in step and not step.endswith("]"):
            box, text = step.split("=", 1)
            page.locator(box).fill(text)
        else:
            page.locator(step).first.click()
    page.wait_for_selector(sel, state="visible", timeout=10_000)
    return page.locator(sel)
