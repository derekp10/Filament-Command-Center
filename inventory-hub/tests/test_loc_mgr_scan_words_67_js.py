"""Review of Group 67.1 (doors-F4): the Location Manager's two spool doors say what a
scan's error answer says, under node's `vm` (no browser, no container): the REAL
inv_loc_mgr.js.

  - A card's ✋ PICK posts `ID:<id>` to /api/identify_scan and read only a `spool`
    answer, so "There is no spool #57 in Spoolman." (Group 67.1) or "Couldn't read
    spool #57 from Spoolman ..." was dropped: the press did nothing visible.
  - The Add-by-number box showed a scan's error as a 2 s warning, and said nothing
    when FCC didn't answer.

RED on 508843bc: no toast for the PICK, a 2 s warning for the box, nothing for no answer.
"""
from __future__ import annotations

import json

import pytest

from test_core1_return_ejectall_js import pytestmark, run_js  # noqa: F401  (pytestmark: skip without node)

# Without inv_core.js, so the driver's own showToast records each call.
MODULES = ["inv_loc_mgr.js"]
GONE = {"type": "error", "msg": "There is no spool #57 in Spoolman."}
UNREAD = {"type": "error", "msg": "Couldn't read spool #57 from Spoolman, so the scan did nothing. "
                                  "Scan it again in a moment."}


def _run(tmp_path, answer, body):
    scenario = """
const ANSWER = %s;
// The Location Manager isn't open: its buffer deck draws nothing (renderManagerNav).
const plainGet = document.getElementById;
document.getElementById = (id) => (id === 'loc-mgr-nav-deck' ? null : plainGet.call(document, id));
window.__respond = (url) => {
  if (url === '/api/identify_scan') return ANSWER === '__reject__' ? null : { body: ANSWER };
  return { body: {} };
};
if (ANSWER === '__reject__') {
  const plain = globalThis.fetch;
  globalThis.fetch = (u, o) => (String(u) === '/api/identify_scan' ? Promise.reject(new TypeError('Failed to fetch'))
                                                                     : plain(u, o));
  globalThis.fetchT = globalThis.fetch;
}
if (ANSWER === '__html__') {
  const plain = globalThis.fetch;
  globalThis.fetch = (u, o) => (String(u) === '/api/identify_scan'
    ? Promise.resolve({ ok: false, status: 502, json: () => Promise.reject(new SyntaxError('Unexpected token <')) })
    : plain(u, o));
  globalThis.fetchT = globalThis.fetch;
}
%s
await __settle(60);
return { toasts: __rec.toasts, held: state.heldSpools.map((s) => s.id),
         typed: (document.getElementById('manual-spool-id') || {}).value,
         scans: __rec.fetches.filter((f) => f.url === '/api/identify_scan').map((f) => f.body.text) };
""" % (json.dumps(answer), body)
    res = run_js(tmp_path, MODULES, scenario)
    assert res["unhandled"] == [], res["unhandled"]
    return res


@pytest.mark.parametrize("answer", [GONE, UNREAD], ids=["gone", "unread"])
def test_a_pick_whose_scan_fails_says_why(tmp_path, answer):
    res = _run(tmp_path, answer, "window.ejectSpool(57, 'SHELF-1', true);")
    assert res["scans"] == ["ID:57"] and res["held"] == [], res
    assert [(t["msg"], t["type"], t["duration"]) for t in res["toasts"]] == [(answer["msg"], "error", 7000)], res


@pytest.mark.parametrize("answer", [GONE, UNREAD], ids=["gone", "unread"])
def test_the_add_by_number_box_says_a_scans_error_for_7_s(tmp_path, answer):
    res = _run(tmp_path, answer, "document.getElementById('manual-spool-id').value = '57'; window.manualAddSpool();")
    assert res["scans"] == ["57"] and res["held"] == [], res
    assert [(t["msg"], t["type"], t["duration"]) for t in res["toasts"]] == [(answer["msg"], "error", 7000)], res


def test_the_add_by_number_box_says_when_fcc_didnt_answer(tmp_path):
    res = _run(tmp_path, "__reject__",
               "document.getElementById('manual-spool-id').value = '57'; window.manualAddSpool();")
    assert [(t["msg"], t["type"], t["duration"]) for t in res["toasts"]] == [
        ("FCC didn't answer, so 57 wasn't looked up. Try again in a moment.", "error", 7000)], res


def test_the_add_by_number_box_says_an_error_page_is_an_answer(tmp_path):
    """The review of Group 67 (A6). RED on ae9e6595: "FCC didn't answer" of an answer."""
    res = _run(tmp_path, "__html__",
               "document.getElementById('manual-spool-id').value = '57'; window.manualAddSpool();")
    assert [(t["msg"], t["type"], t["duration"]) for t in res["toasts"]] == [
        ("FCC answered HTTP 502, so 57 wasn't looked up. Try again in a moment.", "error", 7000)], res
    assert res["typed"] == "57", "what was typed stays, to try again"


def test_an_error_after_the_spool_was_added_is_no_unanswered_lookup(tmp_path):
    """The review of Group 67 (A6). RED on ae9e6595: "FCC didn't answer, so 57 wasn't
    looked up" of a spool it had just put in the buffer."""
    res = _run(tmp_path, {"type": "spool", "id": 57, "display": "#57", "color": "123456"},
               "window.renderBuffer = () => { throw new Error('boom'); };"
               "document.getElementById('manual-spool-id').value = '57'; window.manualAddSpool();")
    assert res["held"] == [57], res
    assert [(t["msg"], t["type"]) for t in res["toasts"]] == [
        ("FCC answered, but this page hit an error showing what it found for 57: check the scan buffer "
         "before adding it again.", "error")], res


def test_a_good_pick_still_takes_the_spool(tmp_path):
    """The control."""
    res = _run(tmp_path, {"type": "spool", "id": 57, "display": "#57", "color": "123456"},
               "window.ejectSpool(57, 'SHELF-1', true);")
    assert res["held"] == [57] and res["toasts"] == [], res
