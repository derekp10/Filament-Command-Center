"""Group 67.3 (C7), the page half: the Feeds section's Save reads the slot order's
answer. Under node's `vm` (no browser, no container): the REAL inv_loc_mgr.js.

saveFeedsSection saves the bindings, then the slot order (putSlotOrder, after the
bindings write: Group 38.6a). putSlotOrder never read its answer: a 400 changed the
cached order (state.allLocations) and redrew the box turned just the same, and a
request that got no answer was swallowed. Now a refusal keeps the cached order, says
the server's words under what the bindings save said (#feeds-status) and in a 7 s
error toast; no answer says FCC can't tell whether the slot order was saved (the review
of Group 67, B5: it said "wasn't saved", of a write that may have landed), with a WARNING
log line from the page (the server logs its own refusals). The Feeds save's own toasts
are 7 s too, and its no-answer words are plain and say the same. The page's log lines
escape the place id (B3: the Activity Log draws them as HTML).

The task file asked for an `isolated_page` test; this drives the same module under
node, which runs under --offline with no browser. RED on 508843bc where the case
says so. The server half is tests/test_slot_order_words_67_3.py.
"""
from __future__ import annotations

import json
from urllib.parse import quote

import pytest

from test_core1_return_ejectall_js import pytestmark, run_js  # noqa: F401  (pytestmark: skip without node)

# Without inv_core.js, so the driver's own showToast records each call.
MODULES = ["inv_loc_mgr.js"]
SAVED = {"status": 200, "body": {"location": "LR-MDB-1", "slot_targets": {"1": "HEAD-1"}, "warnings": []}}
REFUSED = {"status": 400, "body": {"error": "invalid_request", "location": "LR-MDB-1",
                                   "msg": "The save failed: FCC couldn't write the locations file, so LR-MDB-1's "
                                          "slot order wasn't saved. hub.log says why."}}
ORDER_OK = {"status": 200, "body": {"location": "LR-MDB-1", "order": "rtl"}}


def _run(tmp_path, bindings, slot_order, loc="LR-MDB-1", prelude=""):
    scenario = prelude + """
const ANSWERS = %s;
const LOC = %s;
document.getElementById('manage-loc-id').value = LOC;
document.getElementById('query:input[name="feeds-slot-order"]:checked').value = 'rtl';
state.allLocations = [{ LocationID: LOC, Type: 'Dryer Box', extra: { slot_order: 'ltr' } }];
let redrawn = 0;
window.refreshManageView = () => { redrawn += 1; };
const plain = globalThis.fetch;
globalThis.fetch = (u, o) => {
  const url = String(u);
  const which = url.endsWith('/bindings') ? 'bindings' : (url.endsWith('/slot_order') ? 'slot_order' : null);
  if (which && ANSWERS[which] === '__reject__') { plain(u, o); return Promise.reject(new TypeError('Failed to fetch')); }
  if (which && ANSWERS[which] === '__html__') {
    plain(u, o);
    return Promise.resolve({ ok: false, status: 502, json: () => Promise.reject(new SyntaxError('Unexpected token <')) });
  }
  return plain(u, o);
};
window.__respond = (url) => {
  if (url.endsWith('/bindings')) return ANSWERS.bindings;
  if (url.endsWith('/slot_order')) return ANSWERS.slot_order;
  return { body: {} };
};
_feedsOf = LOC;                    // its feeds are read and on screen (tests/test_feeds_read_page.py)
window.saveFeedsSection();
await __settle(80);
const st = document.getElementById('feeds-status');
return { status: st.innerText, cls: st.className, toasts: __rec.toasts, logs: __rec.logs,
         order: state.allLocations[0].extra.slot_order, redrawn,
         sent: __rec.fetches.map((f) => [f.method, f.url]) };
""" % (json.dumps({"bindings": bindings, "slot_order": slot_order}), json.dumps(loc))
    res = run_js(tmp_path, MODULES, scenario)
    assert res["unhandled"] == [], res["unhandled"]
    assert res["sent"] == [["PUT", f"/api/dryer_box/{quote(loc, safe='')}/bindings"],
                           ["PUT", f"/api/dryer_box/{quote(loc, safe='')}/slot_order"]], res["sent"]
    return res


def _toasts(res):
    return [(t["msg"], t["type"], t["duration"]) for t in res["toasts"]]


def test_a_saved_order_still_turns_the_box(tmp_path):
    """The control."""
    res = _run(tmp_path, SAVED, ORDER_OK)
    assert res["order"] == "rtl" and res["redrawn"] == 1, res
    assert res["status"] == "✅ Saved 1 binding(s)" and "text-success" in res["cls"], res
    assert _toasts(res) == [("🔗 Saved feeds for LR-MDB-1", "success", 2500)], res


def test_a_refused_order_keeps_the_old_order_and_says_why_for_7_s(tmp_path):
    """RED on 508843bc: the cached order became 'rtl', the box was redrawn turned,
    and nothing was said."""
    res = _run(tmp_path, SAVED, REFUSED)
    msg = REFUSED["body"]["msg"]
    assert res["order"] == "ltr" and res["redrawn"] == 0, res
    assert res["status"] == f"✅ Saved 1 binding(s)\n⚠️ {msg}", res["status"]
    assert "text-warning" in res["cls"], res["cls"]
    assert _toasts(res) == [("🔗 Saved feeds for LR-MDB-1", "success", 2500), (f"❌ {msg}", "error", 7000)], res
    assert res["logs"] == [], "the server writes the refusal's line"


def test_an_order_with_no_answer_says_so(tmp_path):
    """RED on 508843bc: swallowed (`.catch(() => {})`). RED on ae9e6595 (B5): "wasn't
    saved", of a write that may have landed."""
    res = _run(tmp_path, SAVED, "__reject__")
    why = "FCC didn't answer, so it can't tell whether the slot order was saved. Save again to send it again."
    assert res["order"] == "ltr" and res["redrawn"] == 0, res
    assert res["status"] == f"✅ Saved 1 binding(s)\n⚠️ {why}", res["status"]
    assert _toasts(res)[-1] == (f"❌ {why}", "error", 7000), res
    assert [(entry["msg"], entry["level"]) for entry in res["logs"]] == [
        (f"⚠️ Slot order for LR-MDB-1: {why}", "WARNING")], res["logs"]


def test_an_answer_that_isnt_json_is_said_as_its_status(tmp_path):
    res = _run(tmp_path, SAVED, "__html__")
    words = "FCC answered HTTP 502, so LR-MDB-1's slot order wasn't saved."
    assert res["order"] == "ltr", res
    assert _toasts(res)[-1] == (f"❌ {words}", "error", 7000), res
    assert res["logs"] == [], "a server that answered wrote its own line, if any"


def test_both_refused_stays_red_with_both_said(tmp_path):
    bad = {"status": 400, "body": {"error": "validation_failed", "location": "LR-MDB-1",
                                   "errors": [{"slot": "2", "target": "NOPE", "reason": "no such toolhead"}]}}
    res = _run(tmp_path, bad, REFUSED)
    assert "text-danger" in res["cls"], res["cls"]
    assert res["status"] == f"Slot 2 → NOPE: no such toolhead\n⚠️ {REFUSED['body']['msg']}", res["status"]
    assert _toasts(res) == [("❌ Feeds save rejected: Slot 2 → NOPE: no such toolhead", "error", 7000),
                            (f"❌ {REFUSED['body']['msg']}", "error", 7000)], res


def test_a_feeds_save_with_no_answer_says_so_plainly_for_7_s(tmp_path):
    """RED on 508843bc: "Feeds save — network error" for 5 s. RED on ae9e6595 (B5):
    "weren't saved", of a write that may have landed."""
    res = _run(tmp_path, "__reject__", ORDER_OK)
    assert res["status"] == ("FCC didn't answer, so it can't tell whether the feeds were saved. "
                             "Save again to send them again."), res["status"]
    assert _toasts(res) == [("❌ FCC didn't answer, so it can't tell whether the feeds for LR-MDB-1 were saved. "
                             "Save again to send them again.", "error", 7000)], res
    assert [(entry["msg"], entry["level"]) for entry in res["logs"]] == [
        ("❌ Feeds for LR-MDB-1: FCC didn't answer, so it can't tell whether they were saved (Failed to fetch).",
         "ERROR")], res["logs"]
    assert res["order"] == "rtl", "the slot order still goes after it (Group 38.6a), and was saved"


# inv_core.js's escHtml (the driver loads inv_loc_mgr.js alone, for its own showToast).
ESC = """window.escHtml = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
"""


def test_a_place_id_with_markup_is_escaped_in_the_pages_log_lines(tmp_path):
    """B3. RED on ae9e6595: the id went into the Activity Log as HTML (a LocationID may
    hold '&' or '<')."""
    res = _run(tmp_path, "__reject__", "__reject__", loc="A&B<s>", prelude=ESC)
    assert [entry["msg"] for entry in res["logs"]] == [
        "❌ Feeds for A&amp;B&lt;s&gt;: FCC didn't answer, so it can't tell whether they were saved (Failed to fetch).",
        "⚠️ Slot order for A&amp;B&lt;s&gt;: FCC didn't answer, so it can't tell whether the slot order was "
        "saved. Save again to send it again."], res["logs"]


def test_a_feeds_answer_that_isnt_json_is_no_network_error(tmp_path):
    """RED on 508843bc: an error page read as "network error"."""
    res = _run(tmp_path, "__html__", ORDER_OK)
    assert res["status"] == "FCC answered HTTP 502, so the feeds weren't saved.", res["status"]
    assert _toasts(res) == [("❌ Feeds save rejected: FCC answered HTTP 502, so the feeds weren't saved.",
                             "error", 7000)], res
    assert not [entry for entry in res["logs"] if "network" in entry["msg"]], res["logs"]
