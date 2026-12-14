"""Group 70.4 (f), the page: the doors that queue many labels queue them with one flag
request, under node's `vm` (the REAL inv_core.js and inv_queue.js).

`window.addManyToQueue(items)` queues each label new to the queue (one entry per label
whatever form its id came in) and flags the spools and filaments among them for the
🏷️ Label Backlog in ONE POST of /api/print_queue/set_flags, where each label was a
set_flag of its own; a place's label is queued and never flagged. It answers {added,
already} and toasts nothing on success, so each door keeps its one summary
(`window.queueSummaryToast`); what the server couldn't flag is one 7 s warning in its
words, and no answer, or a request that couldn't be sent, says FCC can't tell, never
throwing into the door (its labels are queued). The four bulk doors (the Backlog's
Queue Selected, the filament window's Queue All, Find Multi-Spool's add, the wizard's
Queue all) call it once each, never addToQueue in a loop.

Base proof (b9d62439): every test fails there (no addManyToQueue, no summary helper).
"""
from __future__ import annotations

import re
from pathlib import Path

from test_core1_return_ejectall_js import pytestmark, run_js  # noqa: F401  (pytestmark: skip without node)

MODULES = ["inv_core.js", "inv_queue.js"]
JS = Path(__file__).resolve().parent.parent / "static" / "js" / "modules"

COMMON = r"""
window.labelQueue.length = 0;
__rec.toastMs = [];
const __plainTimeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, ms, ...rest) => {
  if (fn && fn.name === 'dismiss') __rec.toastMs.push(ms);
  return __plainTimeout(fn, ms, ...rest);
};
const said = () => (document.getElementById('toast-container').children || [])
  .map((c, i) => [c.innerText, String(c.className).replace('toast-msg toast-', ''), __rec.toastMs[i]]);
const flags = () => __rec.fetches.filter(f => f.url === '/api/print_queue/set_flags').map(f => f.body);
window.fetchT = (url, opts) => fetch(url, opts);      // node has no AbortSignal.timeout
"""

UNSURE = ("FCC didn't answer, so it can't tell whether those labels were flagged for the 🏷️ Label "
          "Backlog. Their labels are in the print queue all the same.")


def _run(tmp_path, body):
    res = run_js(tmp_path, MODULES, COMMON + body)
    assert res["unhandled"] == [], res["unhandled"]
    return res


def test_it_queues_the_new_labels_and_flags_them_in_one_request(tmp_path):
    res = _run(tmp_path, """
window.__respond = (url) => url === '/api/print_queue/set_flags' ? { body: { success: true } } : null;
window.labelQueue.push({ id: 5, type: 'spool', display: 'Spool #5' });
const got = window.addManyToQueue([
  { id: 5, type: 'spool', display: 'again' },            // queued already
  { id: 6, display: 'Spool #6' },                         // a spool by default
  { id: '6', type: 'spool', display: 'twice' },           // the same label in another form
  { id: 12, type: 'filament', display: 'Filament #12' },
  { id: 'SHELF-1', type: 'location', display: 'SHELF-1' },
]);
await __settle(30);
return { got, queue: window.labelQueue.map(i => [i.type, i.id]), flags: flags(), said: said() };
""")
    assert res["got"] == {"added": 3, "already": 2}
    assert res["queue"] == [["spool", 5], ["spool", 6], ["filament", 12], ["location", "SHELF-1"]]
    assert res["flags"] == [{"items": [{"id": 6, "type": "spool"}, {"id": 12, "type": "filament"}]}]
    assert res["said"] == []                                 # the door says its own summary


def test_nothing_new_sends_no_request(tmp_path):
    res = _run(tmp_path, """
window.labelQueue.push({ id: 5, type: 'spool' });
const got = window.addManyToQueue([{ id: 5, type: 'spool' }, { id: 'SHELF-1', type: 'location' }]);
await __settle(20);
const again = window.addManyToQueue([{ id: 'SHELF-1', type: 'location' }]);
return { got, again, flags: flags() };
""")
    assert res["got"] == {"added": 1, "already": 1}
    assert res["again"] == {"added": 0, "already": 1}
    assert res["flags"] == []


def test_what_the_server_couldnt_flag_is_one_warning_in_its_words(tmp_path):
    words = "There is no spool #404 in Spoolman. Their labels are in the print queue all the same."
    res = _run(tmp_path, """
window.__respond = (url) => url === '/api/print_queue/set_flags'
  ? { body: { success: false, failed: [{ id: 404, type: 'spool', msg: 'x' }], msg: %r } } : null;
window.addManyToQueue([{ id: 404, type: 'spool' }, { id: 405, type: 'spool' }]);
await __settle(30);
return { said: said(), queue: window.labelQueue.map(i => i.id) };
""" % words)
    assert res["said"] == [["⚠️ " + words, "warning", 7000]], res["said"]
    assert res["queue"] == [404, 405]                        # the labels stay queued


def test_no_answer_says_fcc_cant_tell(tmp_path):
    res = _run(tmp_path, """
globalThis.fetch = ((real) => (url, opts) => String(url) === '/api/print_queue/set_flags'
  ? Promise.reject(new TypeError('Failed to fetch')) : real(url, opts))(globalThis.fetch);
window.addManyToQueue([{ id: 7, type: 'spool' }]);
await __settle(30);
return { said: said(), queue: window.labelQueue.map(i => i.id) };
""")
    assert res["said"] == [["⚠️ " + UNSURE, "warning", 7000]], res["said"]
    assert res["queue"] == [7]


def test_a_request_that_cant_be_sent_never_throws_into_the_door(tmp_path):
    res = _run(tmp_path, """
window.fetchT = () => { throw new ReferenceError('AbortSignal is not defined'); };
let got = null, threw = null;
try { got = window.addManyToQueue([{ id: 8, type: 'spool' }]); } catch (e) { threw = String(e); }
await __settle(30);
return { got, threw, said: said() };
""")
    assert res["threw"] is None and res["got"] == {"added": 1, "already": 0}
    # Nothing reaches FCC: the label's add to FCC's queue (Group 70's review) and its flag
    # each say so.
    assert res["said"] == [["⚠️ FCC didn't answer, so the 1 label just queued may not be in the print "
                            "queue. Check the 🛒 Queue.", "warning", 7000],
                           ["⚠️ " + UNSURE, "warning", 7000]], res["said"]


def test_the_summary_words(tmp_path):
    res = _run(tmp_path, """
window.queueSummaryToast(3, 0, 'label');
window.queueSummaryToast(1, 2, 'spool label');
window.queueSummaryToast(2, 1, 'spool label');
window.queueSummaryToast(0, 1, 'label');
window.queueSummaryToast(0, 4, 'spool label');
window.queueSummaryToast(0, 0, 'label');
return { said: said() };
""")
    assert res["said"] == [
        ["Added 3 labels to the print queue.", "success", 4000],
        ["Added 1 spool label to the print queue. 2 were in it already.", "success", 4000],
        ["Added 2 spool labels to the print queue. 1 was in it already.", "success", 4000],
        ["That label is already in the print queue.", "info", 4000],
        ["All 4 spool labels are already in the print queue.", "info", 4000],
    ], res["said"]


# The four bulk doors: each queues its labels with one addManyToQueue call, never
# addToQueue in a loop (each of those was a flag request of its own).
DOORS = [
    ("inv_backlog.js", "window.queueSelectedBacklog = ", "window.markPrinted = "),
    ("inv_details.js", "btnQueueAll.onclick = ", "// Backfill prompt"),
    ("inv_queue.js", "window.executeMultiSpoolAdd = ", "window.closeMultiSpoolModal = "),
    ("inv_wizard.js", "allBtn.addEventListener('click'", "actionRow.appendChild(allBtn)"),
]


def test_each_bulk_door_queues_its_labels_with_one_call():
    for name, start, end in DOORS:
        src = (JS / name).read_text(encoding="utf-8")
        a = src.index(start)
        body = src[a:src.index(end, a)]
        assert len(re.findall(r"\baddManyToQueue\(", body)) == 1, (name, body[:400])
        assert not re.search(r"\baddToQueue\(", body), (name, body[:400])
        assert "queueSummaryToast(" in body, name
