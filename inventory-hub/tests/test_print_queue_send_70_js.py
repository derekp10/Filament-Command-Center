"""Group 70.1 / 70.2: the Print Queue's 📄 Export (📄 Send to P-Touch CSV until Group
70d.1: "shortening the ptouch line to just export") takes off the queue exactly the
labels its answers say were written, or are gone from Spoolman, under node's `vm`
(no browser): the REAL inv_core.js and inv_queue.js with canned answers.

printQueueCSV emptied the whole queue only when every kind's send succeeded. So a
send that wrote the spools and was refused the locations file (P-touch holding it)
kept the spools too, and the next send, with Overwrite off, added them to their
file a second time; and a send the server called a success past a label it
couldn't read emptied the queue of that unwritten label.

Now each kind's answer names its `written` labels and its `gone` ones, and exactly
those leave; the rest stay, and the next send sends only them. An answer from an
older FCC (no `written`) keeps the old rule for its kind. No answer keeps the kind
and says FCC may still be writing it, and that each label it writes leaves the queue
by itself (Group 70's review, r2-3: FCC takes them off its own queue, so a resend adds
none twice; with Overwrite on, print the file before the next send replaces it). A
label another send wrote meanwhile (`not_queued`) leaves the list too. The window
closes only once the queue is empty. While a send is out 📄
Export reads "Exporting…" (aria-disabled), and a press then, or under 700 ms after its
answers, sends nothing (Group 62.3's double-click rule).

Base proof (b9d62439): every test but the last fails there. On a8bec395 (before the
review's fixes) five fail: the no-answer words, `from_queue` and `not_queued`.
"""
from __future__ import annotations

import json

from test_core1_return_ejectall_js import pytestmark, run_js  # noqa: F401  (pytestmark: skip without node)

MODULES = ["inv_core.js", "inv_queue.js"]

QUEUE = [
    {"id": 57, "type": "spool", "display": "Spool #57"},
    {"id": 58, "type": "spool", "display": "Spool #58"},
    {"id": 59, "type": "spool", "display": "Spool #59"},
    {"id": 12, "type": "filament", "display": "Filament #12"},
    {"id": "SHELF-1", "type": "location", "display": "Location: SHELF-1"},
]


def _run(tmp_path, body, answers, queue=None, overwrite=True):
    """`answers`: {mode: answer}; an answer of "reject" makes that send's fetch fail,
    "not json" its body unreadable, and "hold" keeps it out until __release()."""
    res = run_js(tmp_path, MODULES, f"""
window.labelQueue.length = 0;
{json.dumps(queue or QUEUE)}.forEach(i => window.labelQueue.push(i));
document.getElementById('chk-overwrite-csv').checked = {json.dumps(overwrite)};
const send = document.getElementById('btn-queue-send');
send.textContent = '📄 Export';
__rec.hidden = 0; __rec.shields = 0;
modals.queueModal = {{ hide() {{ __rec.hidden += 1; }}, show() {{}} }};
window.fccShieldNextPress = () => {{ __rec.shields += 1; }};
globalThis.__now = 1000;
globalThis.performance = {{ now: () => globalThis.__now }};
const ANSWERS = {json.dumps(answers)};
const held = [];
globalThis.__release = () => held.splice(0).forEach(f => f());
const realFetch = globalThis.fetch;
globalThis.fetch = (url, opts) => {{
  if (!String(url).startsWith('/api/print_batch_csv')) return realFetch(url, opts);
  const sent = JSON.parse(opts.body);
  __rec.fetches.push({{ url: String(url), body: sent }});
  const answerOf = (a) => ({{ ok: true, status: 200,
                              json: () => a === 'not json' ? Promise.reject(new SyntaxError('Unexpected token <'))
                                                           : Promise.resolve(JSON.parse(JSON.stringify(a))) }});
  const a = ANSWERS[sent.mode];
  if (a === 'reject') return Promise.reject(new TypeError('Failed to fetch'));
  // A held send is answered with what ANSWERS holds for its kind when it is released.
  if (a === 'hold') return new Promise(r => held.push(() => r(answerOf(ANSWERS[sent.mode]))));
  return Promise.resolve(answerOf(a));
}};
// inv_core.js's fetchT needs AbortSignal.timeout, which node's vm lacks: note the
// wait it was given and send through the stub.
__rec.waits = [];
window.fetchT = (url, opts, ms) => {{ __rec.waits.push(ms); return globalThis.fetch(url, opts); }};
const sends = () => __rec.fetches.filter(f => f.url === '/api/print_batch_csv').map(f => f.body);
// inv_core.js's own showToast draws each toast into #toast-container; how long it
// stays is its `dismiss` timer (the idiom of test_label_scan_says_69_6a_js.py).
__rec.toastMs = [];
const realSetTimeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, ms, ...rest) => {{
  if (fn && fn.name === 'dismiss') __rec.toastMs.push(ms);
  return realSetTimeout(fn, ms, ...rest);
}};
const toasts = () => document.getElementById('toast-container').children.map((c, i) => ({{
  msg: c.innerText, type: c.className.replace('toast-msg toast-', ''), duration: __rec.toastMs[i] }}));
const queue = () => window.labelQueue.map(i => `${{i.type}}:${{i.id}}`);
{body}
""")
    assert res["unhandled"] == [], res["unhandled"]
    return res


SPOOLS_PART = {"success": True, "written": [57, 58], "count": 2, "file": "labels_spool.csv",
               "gone": [{"id": 59, "why": "it is no longer in Spoolman"}], "unread": [],
               "files": [{"name": "labels_spool.csv", "written": True}],
               "msg": "Wrote 2 spool labels to labels_spool.csv. Spool #59 is no longer in Spoolman, "
                      "so its label was taken off the queue."}
FILAMENT_UNREAD = {"success": False, "written": [], "count": 0, "file": "labels_swatch.csv", "gone": [],
                   "unread": [{"id": 12, "why": "it didn't answer"}], "files": [],
                   "msg": "Couldn't read filament #12 from Spoolman (it didn't answer), so no swatch labels "
                          "were written."}
LOCATIONS_LOCKED = {"success": False, "locked": True, "written": [], "count": 0, "file": "labels_locations.csv",
                    "gone": [], "unread": [], "files": [{"name": "labels_locations.csv", "written": False}],
                    "msg": "labels_locations.csv is locked: P-touch or another program has it open, so no "
                           "location labels were written. Close it there, then export again."}


def _all_written(mode, ids):
    return {"success": True, "written": ids, "gone": [], "unread": [], "count": len(ids),
            "files": [{"name": "x.csv", "written": True}], "msg": f"Wrote {len(ids)} {mode} labels."}


def test_only_the_labels_a_send_wrote_or_spoolman_says_are_gone_leave_the_queue(tmp_path):
    res = _run(tmp_path, """
window.printQueueCSV();
await __settle(80);
return { queue: queue(), sends: sends(), toasts: toasts(), hidden: __rec.hidden };
""", {"spool": SPOOLS_PART, "filament": FILAMENT_UNREAD, "location": LOCATIONS_LOCKED})
    assert res["queue"] == ["filament:12", "location:SHELF-1"], res["queue"]
    assert res["hidden"] == 0                          # labels are left: the window stays
    assert [s["mode"] for s in res["sends"]] == ["spool", "filament", "location"]
    # Group 70's review: a send from this page writes only what FCC's queue still holds.
    assert res["sends"][0] == {"ids": [57, 58, 59], "mode": "spool", "clear_old": True, "from_queue": True}
    toasts = {t["msg"]: (t["type"], t["duration"]) for t in res["toasts"]}
    assert toasts["⚠️ " + SPOOLS_PART["msg"]] == ("warning", 7000)
    assert toasts["❌ " + FILAMENT_UNREAD["msg"]] == ("error", 7000)
    assert toasts["❌ " + LOCATIONS_LOCKED["msg"]] == ("error", 7000)


def test_the_next_send_sends_only_what_is_left(tmp_path):
    res = _run(tmp_path, """
window.printQueueCSV();
await __settle(80);
globalThis.__now += 5000;
ANSWERS.filament = { success: true, written: [12], gone: [], unread: [], msg: 'Wrote 1 swatch label.' };
ANSWERS.location = { success: true, written: ['SHELF-1'], gone: [], unread: [], msg: 'Wrote 1 location label.' };
window.printQueueCSV();
await __settle(80);
return { queue: queue(), sends: sends(), hidden: __rec.hidden, shields: __rec.shields };
""", {"spool": SPOOLS_PART, "filament": FILAMENT_UNREAD, "location": LOCATIONS_LOCKED}, overwrite=False)
    second = res["sends"][3:]
    assert [s["mode"] for s in second] == ["filament", "location"], res["sends"]
    assert second[0]["ids"] == [12] and second[1]["ids"] == ["SHELF-1"]
    assert all(s["clear_old"] is False for s in res["sends"])
    assert res["queue"] == []
    assert res["hidden"] == 1 and res["shields"] == 1


def test_a_send_that_wrote_everything_empties_the_queue_and_closes_the_window(tmp_path):
    res = _run(tmp_path, """
window.printQueueCSV();
await __settle(80);
return { queue: queue(), hidden: __rec.hidden, shields: __rec.shields, toasts: toasts() };
""", {"spool": _all_written("spool", [57, 58, 59]), "filament": _all_written("swatch", [12]),
      "location": _all_written("location", ["SHELF-1"])})
    assert res["queue"] == []
    assert res["hidden"] == 1 and res["shields"] == 1
    assert sorted((t["type"], t["duration"]) for t in res["toasts"]) == [("success", 4000)] * 3
    assert {t["msg"] for t in res["toasts"]} == {"✅ Wrote 3 spool labels.", "✅ Wrote 1 swatch labels.",
                                                 "✅ Wrote 1 location labels."}


def test_an_older_fccs_answer_keeps_its_rule(tmp_path):
    """No `written` in the answer: a success meant every label of the kind."""
    res = _run(tmp_path, """
window.printQueueCSV();
await __settle(80);
return { queue: queue(), hidden: __rec.hidden };
""", {"spool": {"success": True, "count": 3, "file": "labels_spool.csv", "msg": "Overwritten 3 items."},
      "filament": {"success": False, "msg": "No valid data found"},
      "location": {"success": True, "count": 1, "file": "labels_locations.csv", "msg": "Overwritten 1 item."}})
    assert res["queue"] == ["filament:12"], res["queue"]
    assert res["hidden"] == 0


def test_no_answer_keeps_the_kind_and_says_fcc_cant_tell(tmp_path):
    res = _run(tmp_path, """
window.printQueueCSV();
await __settle(80);
return { queue: queue(), toasts: toasts(), hidden: __rec.hidden,
         logs: __rec.fetches.filter(f => f.url === '/api/log_event').map(f => f.body) };
""", {"spool": "reject", "filament": "not json", "location": _all_written("location", ["SHELF-1"])},
        overwrite=False)
    assert res["queue"] == ["spool:57", "spool:58", "spool:59", "filament:12"], res["queue"]
    assert res["hidden"] == 0
    # Group 70's review (r2-3): FCC may still be writing the file, and takes each label it
    # writes off its queue itself, so the resend adds only what is still queued. (It said to
    # look in the file, which a slow send hadn't written yet, and the resend added it all twice.)
    spool_words = ("FCC hasn't answered about the spool labels yet: it may still be writing "
                   "labels_spool.csv. Each label it writes leaves the queue by itself, and exporting "
                   "again adds only the labels still in the queue.")
    assert {"msg": "⚠️ " + spool_words, "type": "warning", "duration": 7000} in res["toasts"]
    assert {"msg": "⚠️ Print Queue: " + spool_words, "level": "WARNING"} in res["logs"]
    assert any("it may still be writing labels_swatch.csv" in t["msg"] for t in res["toasts"])


def test_no_answer_with_overwrite_on_says_to_print_the_file_before_the_next_send(tmp_path):
    res = _run(tmp_path, """
window.printQueueCSV();
await __settle(80);
return { toasts: toasts() };
""", {"spool": "reject"}, queue=[{"id": 57, "type": "spool"}])
    assert res["toasts"] == [{"msg": "⚠️ FCC hasn't answered about the spool labels yet: it may still be "
                                     "writing labels_spool.csv. Each label it writes leaves the queue by "
                                     "itself. With Overwrite on, the next export replaces labels_spool.csv, so "
                                     "print what it holds first.", "type": "warning", "duration": 7000}]


def test_a_label_another_send_wrote_leaves_the_list_and_is_said(tmp_path):
    """Group 70's review (r2-3): FCC writes only the labels still in its queue, and names
    the ones another send wrote meanwhile (`not_queued`): they leave this list too, and
    the answer's words are a warning, never a plain success."""
    words = ("Wrote 1 spool label to labels_spool.csv. Spool #57's label had left the print queue "
             "already (another send wrote it, or it was taken off), so it wasn't written again.")
    res = _run(tmp_path, """
window.printQueueCSV();
await __settle(80);
return { queue: queue(), toasts: toasts(), hidden: __rec.hidden };
""", {"spool": {"success": True, "written": [58], "gone": [], "unread": [], "not_queued": [57], "count": 1,
                "files": [{"name": "labels_spool.csv", "written": True}], "msg": words}},
        queue=[{"id": 57, "type": "spool"}, {"id": 58, "type": "spool"}])
    assert res["queue"] == []
    assert res["toasts"] == [{"msg": "⚠️ " + words, "type": "warning", "duration": 7000}]
    assert res["hidden"] == 1


def test_a_label_queued_while_the_send_was_out_stays_and_the_window_with_it(tmp_path):
    res = _run(tmp_path, """
window.printQueueCSV();
window.labelQueue.push({ id: 60, type: 'spool', display: 'Spool #60' });
ANSWERS.spool = { success: true, written: [57], gone: [], unread: [], msg: 'Wrote 1 spool label.' };
__release();
await __settle(80);
return { queue: queue(), hidden: __rec.hidden };
""", {"spool": "hold"}, queue=[{"id": 57, "type": "spool"}])
    assert res["queue"] == ["spool:60"], res["queue"]
    assert res["hidden"] == 0


def test_a_second_press_sends_nothing_while_out_or_for_700_ms_after(tmp_path):
    res = _run(tmp_path, """
window.printQueueCSV();
const sending = { text: send.textContent, aria: send.getAttribute('aria-disabled'),
                  busy: send.getAttribute('aria-busy') };
window.printQueueCSV();                        // while the first is out
const whileOut = sends().length;
ANSWERS.spool = """ + json.dumps(SPOOLS_PART) + """;
__release();
await __settle(80);
const after = { text: send.textContent, aria: send.getAttribute('aria-disabled') };
globalThis.__now += 600;
window.printQueueCSV();                        // a double click's second press
const at600 = sends().length;
globalThis.__now += 200;
window.printQueueCSV();                        // a press of its own: 800 ms on
await __settle(80);
return { sending, whileOut, after, at600, sends: sends(), queue: queue() };
""", {"spool": "hold"}, queue=[{"id": 57, "type": "spool"}, {"id": 61, "type": "spool"}])
    assert res["sending"] == {"text": "📄 Exporting…", "aria": "true", "busy": "true"}, res["sending"]
    assert res["whileOut"] == 1
    assert res["after"] == {"text": "📄 Export", "aria": None}, res["after"]
    assert res["at600"] == 1
    assert [s["ids"] for s in res["sends"]] == [[57, 61], [61]], res["sends"]


def test_the_send_still_reads_the_overwrite_box_and_sends_by_kind(tmp_path):
    """Guard (green on the base too, but for Group 70's review's `from_queue`): one
    request per kind present, with the box's Overwrite."""
    res = _run(tmp_path, """
window.printQueueCSV();
await __settle(80);
return { sends: sends(), waits: __rec.waits };
""", {"spool": _all_written("spool", [57])}, queue=[{"id": 57, "type": "spool"}], overwrite=False)
    assert res["sends"] == [{"ids": [57], "mode": "spool", "clear_old": False, "from_queue": True}]
    assert res["waits"] in ([180000], [])      # the base sent with plain fetch
