"""Group 70.4 (b), the page: 🧵 Find Multi-Spool Filaments says when it couldn't
look, under node's `vm`: the REAL inv_core.js and inv_queue.js.

A list the server couldn't read (502 {read_ok: false}) was drawn as "No
Multi-Spool Filaments Found", and no answer as "Search Error" (2 s). Now:
  * a list FCC couldn't read: "Couldn't read the spools from Spoolman, so FCC
    couldn't look for filaments with several spools. Try again in a moment." (7 s
    warning, an Activity Log line);
  * no answer: "FCC didn't answer, so the search didn't run. Try again in a moment.";
  * a good read with none: "No filament has two or more spools that aren't archived." (4 s);
  * Add All's one summary says what it added and what was queued already (it said
    "Added 0 spools!" when every label was).

Base proof (b9d62439): every test fails there.
"""
from __future__ import annotations

import json

from test_core1_return_ejectall_js import pytestmark, run_js  # noqa: F401  (pytestmark: skip without node)

MODULES = ["inv_core.js", "inv_queue.js"]

COMMON = r"""
window.labelQueue.length = 0;
modals.queueModal = { show() {}, hide() {} };
bootstrap.Modal = class { show() { __rec.multiShown = true; } hide() {} };
__rec.toastMs = [];
const __plainTimeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, ms, ...rest) => {
  if (fn && fn.name === 'dismiss') __rec.toastMs.push(ms);
  return __plainTimeout(fn, ms, ...rest);
};
const said = () => (document.getElementById('toast-container').children || [])
  .map((c, i) => [c.innerText, String(c.className).replace('toast-msg toast-', ''), __rec.toastMs[i]]);
const logs = () => __rec.fetches.filter(f => f.url === '/api/log_event').map(f => [f.body.level, f.body.msg]);
"""

CANT_READ = ("Couldn't read the spools from Spoolman, so FCC couldn't look for filaments with several "
             "spools. Try again in a moment.")
NO_ANSWER = "FCC didn't answer, so the search didn't run. Try again in a moment."


def _find(tmp_path, answer):
    reply = ("globalThis.fetch = ((real) => (url, opts) => String(url) === '/api/get_multi_spool_filaments'"
             " ? Promise.reject(new TypeError('Failed to fetch')) : real(url, opts))(globalThis.fetch);"
             if answer == "reject" else
             "window.__respond = (url) => url === '/api/get_multi_spool_filaments' ? %s : null;" % json.dumps(answer))
    res = run_js(tmp_path, MODULES, COMMON + reply + """
window.findMultiSpoolFilaments();
await __settle(80);
return { said: said(), logs: logs(), shown: !!__rec.multiShown };
""")
    assert res["unhandled"] == [], res["unhandled"]
    return res


def test_a_list_fcc_couldnt_read_is_no_none_found(tmp_path):
    res = _find(tmp_path, {"status": 502, "body": {"read_ok": False, "error": "Spoolman answered HTTP 503"}})
    assert res["said"] == [["⚠️ " + CANT_READ, "warning", 7000]], res["said"]
    assert res["logs"] == [["WARNING", "⚠️ Multi-Spool Search: " + CANT_READ]]
    assert not res["shown"]


def test_no_answer_says_the_search_didnt_run(tmp_path):
    res = _find(tmp_path, "reject")
    assert res["said"] == [["⚠️ " + NO_ANSWER, "warning", 7000]], res["said"]
    assert res["logs"] == [["WARNING", "⚠️ Multi-Spool Search: " + NO_ANSWER]]


def test_a_good_read_with_none_says_so(tmp_path):
    res = _find(tmp_path, {"body": []})
    assert res["said"] == [["No filament has two or more spools that aren't archived.", "info", 4000]], res["said"]
    assert res["logs"] == []


def test_add_all_says_what_it_added_and_what_was_queued_already(tmp_path):
    res = run_js(tmp_path, MODULES, COMMON + """
window.fetchT = (url, opts) => fetch(url, opts);      // node has no AbortSignal.timeout
window.__respond = (url) => url === '/api/get_multi_spool_filaments'
  ? { body: [{ id: 7, display: 'Acme - Galaxy Black', count: 2, spool_ids: [1, 2] }] }
  : (String(url).startsWith('/api/print_queue/set_flag') ? { body: { success: true } } : null);
window.addToQueue({ id: 1, type: 'spool', display: 'Spool #1' });
window.findMultiSpoolFilaments();
await __settle(60);
window.executeMultiSpoolAdd();
const first = said().slice(-1)[0];
await __settle(20);
window.executeMultiSpoolAdd();
const second = said().slice(-1)[0];
await __settle(20);
const flags = __rec.fetches.filter(f => f.url === '/api/print_queue/set_flags').map(f => f.body);
return { first, second, queue: window.labelQueue.map(i => i.id), flags, toasts: said().length };
""")
    assert res["unhandled"] == [], res["unhandled"]
    assert res["first"] == ["Added 1 spool label to the print queue. 1 was in it already.", "success", 4000]
    assert res["second"] == ["All 2 spool labels are already in the print queue.", "info", 4000]
    assert res["queue"] == [1, 2]
    # Group 70.4 (f): one flag request for the spool it added, none when it added nothing.
    assert res["flags"] == [{"items": [{"id": 2, "type": "spool"}]}], res["flags"]
