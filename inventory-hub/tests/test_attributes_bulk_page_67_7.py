"""Group 67.7: the attributes manager's bulk add / remove, its page half, hermetic. Its
route is driven on the Spoolman fake by tests/test_attribute_words_67_5.py (and on the
container by tests/test_filament_attributes_bulk_api.py); nothing drove the page.

The REAL overlay_mount.js, inv_core.js and inv_config.js in `isolated_page` (no
network, so it runs under --offline), with a fetch stub, the manager drawn into its
real host by Load report (`configAttrsScan`). Pinned: the ticked rows and the picked
tag post /api/filament_attributes/bulk_set with exactly those ids; a change that landed
toasts and reads the report again; a partial one names the filaments that failed and
why in a 7 s warning (Group 67.5's words: it only counted them); one that changed
nothing toasts the server's own words (it read "Bulk-set failed: …"); an answer FCC
couldn't read says what came back; and no answer says FCC can't tell what changed, and
reads the list again. RED on 508843bc where the case says so.
"""
from __future__ import annotations

from pathlib import Path

import pytest

HUB = Path(__file__).resolve().parent.parent
MODULES = HUB / "static" / "js" / "modules"
BULK = "/api/filament_attributes/bulk_set"
REPORT_URL = "/api/filament_attributes/report"

PRELUDE = r"""
window.__pendingShortcuts = [];
window.registerShortcut = function (s) { window.__pendingShortcuts.push(s); };
window.__posts = [];
window.__reports = 0;
window.__answers = {};
window.__errors = [];
window.addEventListener('error', (e) => window.__errors.push(String(e.message)));
window.addEventListener('unhandledrejection', (e) => window.__errors.push(String(e.reason)));
window.fetch = function (url, opts) {
    url = String(url);
    const method = ((opts && opts.method) || 'GET').toUpperCase();
    let body = null;
    if (opts && opts.body) { try { body = JSON.parse(opts.body); } catch (_) { body = opts.body; } }
    if (method !== 'GET') window.__posts.push({ url, body });
    if (url === '/api/filament_attributes/report') window.__reports += 1;
    const a = window.__answers[url];
    if (a === '__reject__' || a === undefined) return Promise.reject(new TypeError('Failed to fetch'));
    return Promise.resolve({ ok: (a.status || 200) < 300, status: a.status || 200,
        json: () => (a.notJson ? Promise.reject(new SyntaxError("Unexpected token '<'"))
                                : Promise.resolve(JSON.parse(JSON.stringify(a.body)))) });
};
"""

PAGE = ("<!doctype html><html><head><meta charset='utf-8'></head><body>"
        "<div id='toast-container'></div><div id='config-attrs-results'></div></body></html>")

REPORT = {"success": True, "choices": ["Basic", "Silk"], "counts": {"Basic": 2, "Silk": 1},
          "hidden_choices": [], "affected_records": 3,
          "filaments": [{"id": 1, "vendor": "Prusament", "material": "PLA", "name": "Galaxy Black",
                         "attributes": ["Basic"], "archived": False},
                        {"id": 2, "vendor": "Sunlu", "material": "PETG", "name": "Red",
                         "attributes": ["Basic", "Silk"], "archived": False},
                        {"id": 3, "vendor": "Overture", "material": "PLA", "name": "Blue",
                         "attributes": [], "archived": False}]}


@pytest.fixture
def mgr(isolated_page):
    page = isolated_page
    page.set_content(PAGE)
    page.add_script_tag(content=PRELUDE)
    page.evaluate("(r) => { window.__answers['/api/filament_attributes/report'] = {body: r}; }", REPORT)
    for name in ("overlay_mount.js", "inv_core.js", "inv_config.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate("() => { window.__toasts = []; const show = window.showToast;"
                  " window.showToast = (msg, type, ms) => { window.__toasts.push({msg, type, ms});"
                  " return show(msg, type, ms); }; }")
    page.evaluate("() => window.configAttrsScan()")
    page.wait_for_selector("#config-attrs-results .config-attrs-row-cb")
    return page


def _apply(page, ids, which, choice, answer):
    page.evaluate("(a) => { window.__answers['/api/filament_attributes/bulk_set'] = a; }", answer)
    for fid in ids:
        page.locator(f".config-attrs-row-cb[data-fid='{fid}']").check()
    page.locator("#config-attrs-bulk-choice").select_option(choice)
    reports = page.evaluate("window.__reports")
    page.locator("#config-attrs-bulk-add" if which == "add" else "#config-attrs-bulk-remove").click()
    page.wait_for_timeout(150)
    return reports


def _toasts(page):
    return page.evaluate("window.__toasts")


def test_the_ticked_rows_and_the_tag_go_out_and_a_landed_change_reads_the_report_again(mgr):
    before = _apply(mgr, [1, 3], "add", "Silk",
                    {"body": {"success": True, "updated": 2, "unchanged": 0, "errors": []}})
    assert mgr.evaluate("window.__posts") == [{"url": BULK, "body": {"filament_ids": [1, 3], "add": ["Silk"]}}]
    assert {"msg": '"Silk" added to 2 filament(s)', "type": "success", "ms": 4000} in _toasts(mgr)
    assert mgr.evaluate("window.__reports") == before + 1, "the report is read again"
    assert mgr.evaluate("window.__errors") == []


def test_a_remove_sends_remove(mgr):
    _apply(mgr, [2], "remove", "Basic",
           {"body": {"success": True, "updated": 1, "unchanged": 0, "errors": []}})
    assert mgr.evaluate("window.__posts") == [{"url": BULK, "body": {"filament_ids": [2], "remove": ["Basic"]}}]
    assert {"msg": '"Basic" removed from 1 filament(s)', "type": "success", "ms": 4000} in _toasts(mgr)


def test_a_partial_change_names_the_failures_in_words(mgr):
    """RED on 508843bc: the toast only counted the failures."""
    _apply(mgr, [1, 3], "add", "Silk", {"body": {
        "success": True, "updated": 1, "unchanged": 0,
        "errors": [{"id": 3, "msg": "Spoolman refused it: database is locked"}],
        "failed_words": "#3 (Spoolman refused it: database is locked)"}})
    assert {"msg": "\"Silk\" added to 1 filament(s) ⚠️ Couldn't change #3 (Spoolman refused it: database is "
                   "locked).", "type": "warning", "ms": 7000} in _toasts(mgr), _toasts(mgr)


def test_a_change_that_changed_nothing_toasts_the_servers_words(mgr):
    """RED on 508843bc: "Bulk-set failed: …"; with no msg, "Bulk-set failed: unknown"."""
    words = "Couldn't change any of the 2 filaments: #1 and #3 (Spoolman refused it: database is locked)."
    _apply(mgr, [1, 3], "add", "Silk", {"body": {
        "success": False, "updated": 0, "unchanged": 0, "msg": words,
        "errors": [{"id": 1, "msg": "Spoolman refused it: database is locked"},
                   {"id": 3, "msg": "Spoolman refused it: database is locked"}],
        "failed_words": "#1 and #3 (Spoolman refused it: database is locked)"}})
    assert {"msg": words, "type": "error", "ms": 7000} in _toasts(mgr), _toasts(mgr)


def test_an_answer_fcc_couldnt_read_says_what_came_back(mgr):
    """RED on 508843bc: the parse error escaped as "Bulk-set error: …"."""
    _apply(mgr, [1], "add", "Silk", {"status": 502, "notJson": True, "body": None})
    assert {"msg": "FCC answered HTTP 502, so no tag was changed.", "type": "error", "ms": 7000} in _toasts(mgr), \
        _toasts(mgr)


def test_no_answer_says_fcc_cant_tell_and_reads_the_list_again(mgr):
    """RED on 508843bc: "Bulk-set error: Failed to fetch", and the list wasn't read again."""
    before = _apply(mgr, [1], "add", "Silk", "__reject__")
    assert {"msg": "FCC didn't answer the bulk change, so it can't say which filaments changed: the list is "
                   "read again.", "type": "error", "ms": 7000} in _toasts(mgr), _toasts(mgr)
    assert mgr.evaluate("window.__reports") == before + 1


def test_nothing_ticked_sends_nothing(mgr):
    mgr.locator("#config-attrs-bulk-choice").select_option("Silk")
    assert mgr.locator("#config-attrs-bulk-add").is_disabled()
    mgr.evaluate("() => window.configAttrsBulkApply('add', 'Silk')")
    assert mgr.evaluate("window.__posts") == []
