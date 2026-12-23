"""Group 70b.6: a 🖨️ that prints its label at once, by a This Browser setting.

Derek, 2026-12-16: "sometimes I've got a lot and I want to do a queue, and sometimes I
just want a quick one and just do a single and not have to mess with the queue"; "And
anything that doesn't instant print or gets refused by the printer or the helper
immediately goes into the queue."

Settings → 🖥️ This Browser → Label print buttons (config_schema.py) is "Add the label to
the print queue" by default, so every 🖨️ that stands for one label (inv_queue.js's
labelPrintPress) queues it as before. On "Print the label at once" it prints the label
straight away (inv_label_print.js's labelPrintNow): the label joins FCC's print queue
FIRST (its Backlog flag too), then FCC makes a print job of it alone on this browser's
label printer, and the page follows that job and says how it ended. A label that doesn't
print stays in the queue (it leaves only once its printer says it printed: 70.1's rule).

Hermetic: the REAL overlay_mount.js, inv_core.js, inv_config.js, inv_queue.js,
inv_label_print.js and the help registry, in `isolated_page`, so it runs under
--offline; FCC's print queue is a stand-in that keeps what is added (the routes'
shapes: routes_state_pulse.py), and the job routes answer as test_label_print_page_70b's
stubs do (routes_label_jobs.py).
"""
from __future__ import annotations

import json
from pathlib import Path

from test_label_print_page_70b import (GLOBAL_CSS, LABELS, MODULES, PAGE, PRINTERS, QUEUE_TEMPLATE, STUBS,
                                       _job, no_errors, reqs)

HUB = Path(__file__).resolve().parent.parent
AT_ONCE = "Print the label at once"
QUEUE_IT = "Add the label to the print queue"
ITEM = {"id": 57, "type": "spool", "display": "#57"}

# FCC's print queue, kept by the page's stand-in: GET /api/state/queue answers the list,
# POST /api/state/queue/add adds each new label and answers {success, queue, rev}.
SERVER_QUEUE = r"""() => {
    window.__serverQueue = [];
    window.__queueAddFails = false;
    window.__rev = 0;
    const before = window.fetch;
    const answer = (body) => Promise.resolve({ ok: true, status: 200, headers: { get: () => null },
        json: () => Promise.resolve(JSON.parse(JSON.stringify(body))) });
    window.fetch = function (url, opts) {
        const u = String(url);
        const method = (opts && opts.method) || 'GET';
        if (u === '/api/state/queue' && method === 'GET') return answer(window.__serverQueue);
        if (u === '/api/state/queue/add') {
            const body = JSON.parse(opts.body);
            window.__req.push({ u, method, body });
            if (window.__queueAddFails) return Promise.reject(new TypeError('Failed to fetch'));
            body.items.forEach((it) => {
                const k = `${it.type}:${it.id}`;
                if (!window.__serverQueue.some((q) => `${q.type}:${q.id}` === k)) window.__serverQueue.push(it);
            });
            window.__rev += 1;
            return answer({ success: true, queue: window.__serverQueue, rev: 'boot:' + window.__rev });
        }
        if (u === '/api/print_queue/set_flag') {
            window.__req.push({ u, method, body: JSON.parse(opts.body) });
            return answer({ success: true });
        }
        return before.apply(this, arguments);
    };
}"""

EXTRA = ('<button id="btn-print-action">➕ Queue Label</button>'
         '<button id="btn-fil-print-action">➕ Queue\n    Label</button>'
         '<select class="form-select cfgset-input" id="pref" data-key="fcc.labels.printButton" '
         f'data-initial="{QUEUE_IT}"><option value="{QUEUE_IT}">{QUEUE_IT}</option>'
         f'<option value="{AT_ONCE}">{AT_ONCE}</option></select>')


def _page(isolated_page, printers):
    page = isolated_page
    page.set_content(PAGE % (QUEUE_TEMPLATE.read_text(encoding="utf-8") + EXTRA))
    page.add_style_tag(content=GLOBAL_CSS.read_text(encoding="utf-8"))
    page.evaluate("([q, p, l]) => { window.__QUEUE = q; window.__PRINTERS = p; window.__LABELS = l; }",
                  [[], printers, LABELS])
    page.evaluate(STUBS)
    page.evaluate(SERVER_QUEUE)
    for name in ("overlay_mount.js", "inv_core.js", "inv_config.js", "inv_queue.js", "inv_label_print.js",
                 "shortcuts_registry.js", "help_texts.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    # inv_core.js draws toasts itself: each one is noted instead. The page follows a job
    # every 40 ms here (2.5 s on a real page).
    page.evaluate("() => { window.showToast = (msg, type, ms) => window.__toasts.push({ msg, type, ms }); "
                  "window.fccLabelFollowMs = 40; }")
    return page


def _at_once(page, printer=None):
    page.evaluate("(v) => localStorage.setItem('fcc.labels.printButton', v)", AT_ONCE)
    if printer:
        page.evaluate("(p) => localStorage.setItem('fcc.labels.printer', p)", printer)


def _made(page, job):
    page.evaluate("""(job) => { window.__ans.make = { status: 200, body: { success: true, jobs: [job],
        not_queued: [], in_job: [], msg: '1 label sent to “Computer room”.', server_now: 1000 } }; }""", job)


def _press(page, item=ITEM):
    page.evaluate("(item) => window.labelPrintPress(item)", item)


def _toasts(page):
    return [(t["msg"], t["type"], t["ms"]) for t in page.evaluate("window.__toasts")]


def _wait_toasts(page, n):
    page.wait_for_function(f"() => window.__toasts.length >= {n}")


def _server_keys(page):
    return [f"{q['type']}:{q['id']}" for q in page.evaluate("window.__serverQueue")]


def _logs(page):
    return [(r["body"].get("level"), r["body"].get("msg")) for r in reqs(page, "POST", "/api/log_event")]


def test_the_setting_is_the_queue_by_default_and_a_press_queues_as_before(isolated_page):
    page = _page(isolated_page, [PRINTERS[0]])
    _press(page)
    # addToQueue's own toast: inv_queue.js calls inv_core.js's `showToast` (a top-level
    # const), which draws it in the page, past the test's recorder.
    page.wait_for_selector("#toast-container .toast-msg")
    page.wait_for_timeout(100)
    drawn = page.evaluate("""() => Array.from(document.querySelectorAll('#toast-container .toast-msg'))
        .map((t) => [t.innerText, t.className])""")
    assert drawn == [["Added #57's label to the print queue.", "toast-msg toast-success"]], drawn
    assert page.evaluate("window.__toasts") == []
    assert not reqs(page, "POST", "/api/label_jobs")
    assert _server_keys(page) == ["spool:57"]
    # The setting's default is the queue, in Settings' own list.
    import config_schema
    field = next(f for f in config_schema.CONFIG_SCHEMA if f.key == "fcc.labels.printButton")
    assert (field.scope, field.section, field.default, field.choices) == (
        "client", "client", QUEUE_IT, [QUEUE_IT, AT_ONCE])
    no_errors(page)


def test_at_once_the_label_joins_the_queue_first_then_prints_alone_and_says_it_printed(isolated_page):
    page = _page(isolated_page, [PRINTERS[0]])
    _at_once(page)
    _made(page, _job("j1", "waiting"))
    _press(page)
    _wait_toasts(page, 1)
    assert _toasts(page) == [("Printing #57's label on “Computer room”.", "info", 4000)]
    order = [r["u"] for r in page.evaluate("window.__req") if r["method"] == "POST"
             and r["u"] in ("/api/state/queue/add", "/api/label_jobs")]
    assert order == ["/api/state/queue/add", "/api/label_jobs"], order
    assert [p["body"] for p in reqs(page, "POST", "/api/label_jobs")] == [{"printer": "p1", "keys": ["spool:57"]}]
    assert [p["body"] for p in reqs(page, "POST", "/api/print_queue/set_flag")] == [{"id": 57, "type": "spool"}]
    assert _server_keys(page) == ["spool:57"]
    # The only printer is this browser's from now on.
    assert page.evaluate("localStorage.getItem('fcc.labels.printer')") == "p1"
    # The page follows the job and says how it ended.
    page.evaluate("""(job) => { window.__ans.jobs.body.jobs = [job]; }""", _job("j1", "printed", done_at=999))
    _wait_toasts(page, 2)
    assert _toasts(page)[1] == ("#57's label printed on “Computer room”.", "success", 4000)
    page.wait_for_timeout(200)
    assert len(_toasts(page)) == 2               # said once
    no_errors(page)


def test_at_once_a_print_that_failed_says_why_and_the_label_stays_queued(isolated_page):
    page = _page(isolated_page, [PRINTERS[0]])
    _at_once(page)
    _made(page, _job("j1", "waiting"))
    _press(page)
    _wait_toasts(page, 1)
    page.evaluate("""(job) => { window.__ans.jobs.body.jobs = [job]; }""",
                  _job("j1", "failed", words="The printer says: no tape", done_at=999))
    _wait_toasts(page, 2)
    assert _toasts(page)[1] == (
        "#57's label didn't print on “Computer room”: The printer says: no tape. It's still in the print queue.",
        "error", 7000)
    assert _server_keys(page) == ["spool:57"]
    assert not reqs(page, "POST", "/api/state/queue/remove")


def test_at_once_a_print_fcc_cant_tell_about_asks_in_the_job_list(isolated_page):
    page = _page(isolated_page, [PRINTERS[0]])
    _at_once(page)
    _made(page, _job("j1", "waiting"))
    _press(page)
    _wait_toasts(page, 1)
    page.evaluate("""(job) => { window.__ans.jobs.body.jobs = [job]; }""",
                  _job("j1", "unsure", words="Its helper couldn't tell whether they printed"))
    _wait_toasts(page, 2)
    assert _toasts(page)[1] == (
        "FCC can't tell whether #57's label printed on “Computer room”: Its helper couldn't tell whether they "
        "printed. Say whether it did in 🛒 Queue's job list.", "warning", 7000)


def test_at_once_a_job_windows_holds_is_said_once_and_its_end_is_still_said(isolated_page):
    """2026-12-17: the helper never cancels a Windows job by itself. A job it says Windows is
    holding is said once, saying where to cancel it, and the page goes on following it: its end
    is said too. A hold said is no "hasn't printed yet" at the end of the following."""
    page = _page(isolated_page, [PRINTERS[0]])
    _at_once(page)
    _made(page, _job("j1", "waiting"))
    _press(page)
    _wait_toasts(page, 1)
    page.evaluate("""(job) => { window.__ans.jobs.body.jobs = [job]; }""",
                  dict(_job("j1", "taken"), held="the printer is off or unplugged"))
    _wait_toasts(page, 2)
    assert _toasts(page)[1] == (
        "Windows is holding #57's label for “Computer room”: the printer is off or unplugged. It prints once the "
        "printer is ready, or cancel it in 🛒 Queue's job list.", "warning", 7000)
    page.wait_for_timeout(200)
    assert len(_toasts(page)) == 2, "said once"
    page.evaluate("""(job) => { window.__ans.jobs.body.jobs = [job]; }""", _job("j1", "printed", done_at=999))
    _wait_toasts(page, 3)
    assert _toasts(page)[2] == ("#57's label printed on “Computer room”.", "success", 4000)
    no_errors(page)


def test_at_once_a_job_held_to_the_end_of_the_following_says_nothing_more(isolated_page):
    page = _page(isolated_page, [PRINTERS[0]])
    _at_once(page)
    page.evaluate("() => { window.fccLabelFollowForMs = 300; }")
    _made(page, _job("j1", "waiting"))
    page.evaluate("""(job) => { window.__ans.jobs.body.jobs = [job]; }""",
                  dict(_job("j1", "taken"), held="the printer is off or unplugged"))
    _press(page)
    _wait_toasts(page, 2)
    page.wait_for_timeout(600)
    assert [t[0] for t in _toasts(page)] == [
        "Printing #57's label on “Computer room”.",
        "Windows is holding #57's label for “Computer room”: the printer is off or unplugged. It prints once the "
        "printer is ready, or cancel it in 🛒 Queue's job list."], "no 'hasn't printed yet' after its hold was said"
    no_errors(page)


def test_at_once_a_job_still_waiting_when_the_page_stops_following_says_so(isolated_page):
    page = _page(isolated_page, [PRINTERS[0]])
    _at_once(page)
    page.evaluate("() => { window.fccLabelFollowForMs = 150; }")
    _made(page, _job("j1", "waiting"))
    page.evaluate("""(job) => { window.__ans.jobs.body.jobs = [job]; }""", _job("j1", "waiting"))
    _press(page)
    _wait_toasts(page, 2)
    assert _toasts(page)[1] == ("#57's label hasn't printed yet: 🛒 Queue's job list follows it.", "info", 4000)


def test_at_once_with_no_label_printer_the_label_is_queued_and_the_toast_says_why(isolated_page):
    page = _page(isolated_page, [])
    _at_once(page)
    _press(page)
    _wait_toasts(page, 1)
    page.wait_for_timeout(100)
    assert _toasts(page) == [(
        "Added #57's label to the print queue: FCC has no label printer to print it on yet "
        "(⚙️ Settings → 🏷️ Label Printers).", "warning", 7000)]
    assert not reqs(page, "POST", "/api/label_jobs")
    assert _server_keys(page) == ["spool:57"]


def test_at_once_with_several_printers_it_prints_on_this_browsers_and_with_none_chosen_says_how(isolated_page):
    page = _page(isolated_page, PRINTERS)
    _at_once(page)
    _press(page)
    _wait_toasts(page, 1)
    page.wait_for_timeout(100)
    assert _toasts(page) == [(
        "Added #57's label to the print queue: this browser has no label printer yet: print once from "
        "🛒 Queue → 🖨️ Print labels… to choose one.", "warning", 7000)]
    assert not reqs(page, "POST", "/api/label_jobs")
    # The one this browser last printed on: it prints there.
    page.evaluate("() => localStorage.setItem('fcc.labels.printer', 'p2')")
    _made(page, _job("j2", "waiting", printer="p2", name="Living room"))
    _press(page, {"id": 58, "type": "spool", "display": "#58"})
    _wait_toasts(page, 2)
    assert [p["body"] for p in reqs(page, "POST", "/api/label_jobs")] == [{"printer": "p2", "keys": ["spool:58"]}]
    # p2's helper hasn't asked since FCC started: said at the press.
    assert _toasts(page)[1] == (
        "#58's label waits for “Living room”. Its helper hasn't asked FCC for work since FCC started: start "
        "it on the PC this printer is plugged into. The labels wait for it.", "warning", 7000)


def test_at_once_a_double_press_prints_once(isolated_page):
    page = _page(isolated_page, [PRINTERS[0]])
    _at_once(page)
    _made(page, _job("j1", "waiting"))
    page.evaluate("() => { window.__ans.make.hold = true; }")
    _press(page)
    page.wait_for_function("() => typeof window.__release === 'function'")
    _press(page)
    page.wait_for_timeout(100)
    page.evaluate("() => window.__release()")
    _wait_toasts(page, 1)
    page.wait_for_timeout(100)
    assert len(reqs(page, "POST", "/api/label_jobs")) == 1
    assert _toasts(page) == [("Printing #57's label on “Computer room”.", "info", 4000)]


def test_at_once_a_label_a_job_holds_already_says_so(isolated_page):
    page = _page(isolated_page, [PRINTERS[0]])
    _at_once(page)
    page.evaluate("""() => { window.__ans.make = { status: 409, body: { success: false, error: 'nothing_to_print',
        msg: 'Nothing was sent to print: 1 label is in a print job already.', not_queued: [],
        in_job: ['spool:57'] } }; }""")
    _press(page)
    _wait_toasts(page, 1)
    assert _toasts(page) == [("#57's label is in a print job already: 🛒 Queue's job list follows it.", "info", 4000)]


def test_at_once_a_refusal_is_said_and_the_label_stays_queued(isolated_page):
    page = _page(isolated_page, [PRINTERS[0]])
    _at_once(page)
    page.evaluate("""() => { window.__ans.make = { status: 404, body: { success: false, error: 'no_printer',
        msg: 'That label printer is no longer on FCC\\'s list.' } }; }""")
    _press(page)
    _wait_toasts(page, 1)
    assert _toasts(page) == [(
        "That label printer is no longer on FCC's list. #57's label stays in the print queue.", "warning", 7000)]
    assert _server_keys(page) == ["spool:57"]


def test_at_once_no_answer_to_the_print_says_fcc_cant_tell_and_logs_it(isolated_page):
    page = _page(isolated_page, [PRINTERS[0]])
    _at_once(page)
    page.evaluate("() => { window.__ans.make = { network: true }; }")
    _press(page)
    _wait_toasts(page, 1)
    words = ("FCC didn't answer, so the page can't tell whether #57's label was sent to print. It is in the "
             "print queue: pressing 🖨️ again prints it only if no print job holds it already.")
    assert _toasts(page) == [(words, "warning", 7000)]
    page.wait_for_function("() => window.__req.some((r) => r.u.indexOf('/api/log_event') === 0)")
    # The Activity Log is HTML: the page escapes the words it writes there.
    assert ("WARNING", "⚠️ Print labels: " + words.replace("'", "&#39;")) in _logs(page)


def test_at_once_a_queue_add_fcc_didnt_answer_prints_nothing(isolated_page):
    page = _page(isolated_page, [PRINTERS[0]])
    _at_once(page)
    page.evaluate("() => { window.__queueAddFails = true; }")
    _press(page)
    _wait_toasts(page, 1)
    page.wait_for_timeout(100)
    assert _toasts(page) == [(
        "FCC didn't answer, so #57's label may not be in the print queue, and it wasn't printed. Check the "
        "🛒 Queue, then press 🖨️ again.", "warning", 7000)]
    assert not reqs(page, "POST", "/api/label_jobs")


def test_the_setting_is_kept_as_it_is_picked_and_the_windows_buttons_follow_it(isolated_page):
    page = _page(isolated_page, [PRINTERS[0]])
    assert page.locator("#btn-print-action").inner_text() == "➕ Queue Label"
    page.locator("#pref").select_option(AT_ONCE)
    # Kept at once, with no Save: Save settings has nothing left to store for it.
    assert page.evaluate("localStorage.getItem('fcc.labels.printButton')") == AT_ONCE
    assert page.locator("#pref").get_attribute("data-initial") == AT_ONCE
    assert page.locator("#btn-print-action").inner_text() == "🖨️ Print Label"
    assert page.locator("#btn-fil-print-action").inner_text() == "🖨️ Print Label"
    assert page.locator("#btn-fil-print-action").get_attribute("title") == (
        "Prints its swatch label now, on this browser's label printer.")
    assert page.evaluate("window.labelPrintTitle()") == "Print this label now, on this browser's label printer"
    page.locator("#pref").select_option(QUEUE_IT)
    assert page.locator("#btn-print-action").inner_text() == "➕ Queue Label"
    assert page.evaluate("window.labelPrintTitle()") == "Add to the print queue (press again for another copy)"
    # A scan's letters typed on the setting never pick a choice.
    page.locator("#pref").focus()
    page.keyboard.type("Print")
    assert page.locator("#pref").input_value() == QUEUE_IT
    no_errors(page)


def test_every_one_label_print_button_goes_through_the_press_and_the_queue_words_still_queue():
    """The 🖨️s that stand for one label call labelPrintPress, so the setting reaches every
    one: a card's (every card mode), the spool window's and the filament window's (and its
    spool rows'), and the QR under a card's 🖨️ LABEL. A button whose words say it adds to the
    print queue keeps queueing: the audit strip's, the wizard's, the reprint question's, the
    legacy picker's and the Prusament window's. The location window's 🖨️ Print labels… opens
    the place's window instead (Group 70d.3), whose own buttons follow the setting (answer 8:
    tests/test_place_labels_page_70d.py)."""
    js = HUB / "static" / "js" / "modules"
    builder = (js / "ui_builder.js").read_text(encoding="utf-8")
    assert builder.count("window.labelPrintPress({") == 5
    assert "addToQueue(" not in builder
    loc = (js / "inv_loc_mgr.js").read_text(encoding="utf-8")
    assert "window.labelPrintPress({ id: ${curItem.id}, type: 'spool'" in loc
    assert "type: 'location'" not in loc
    place = (js / "inv_place_labels.js").read_text(encoding="utf-8")
    assert "window.openPlaceLabels({ id, host: document.getElementById('manageModal')" in place
    assert "window.labelPrintsAtOnce()" in place
    details = (js / "inv_details.js").read_text(encoding="utf-8")
    assert "window.labelPrintPress({ id: d.id, type: 'filament', display: d.name });" in details
    assert "window.labelPrintPress({ id: ${s.id}, type: 'spool'" in details
    scripts = (HUB / "templates" / "components" / "scripts.html").read_text(encoding="utf-8")
    assert "window.labelPrintPress({ id: parseInt(idText), type: 'spool'" in scripts
    cmd = (js / "inv_cmd.js").read_text(encoding="utf-8")
    # Since "pressed again, a copy" (2026-12-17) the QR goes through the press itself.
    assert "window.labelPrintPress({ id: sid, type: 'spool', display: `Spool #${sid}` }, { scan: true });" in cmd
    # The doors whose words say "queue" keep queueing.
    assert "window.addToQueue({ id: sid, type: 'spool', display: name }, { say: true });" in cmd     # Prusament
    assert "window.addToQueue({ id: Number(row.id), type: 'spool'" in cmd                            # audit strip
    assert "window.addToQueue({ id: sid, type: 'spool', display: queueText(sid) }, { say: true });" in (
        js / "inv_wizard.js").read_text(encoding="utf-8")
    assert "window.addToQueue({" in (js / "duplicate_picker.js").read_text(encoding="utf-8")
    assert "window.addToQueue({ id: filId, type: 'filament'" in details                             # reprint


def test_the_location_list_label_qr_prints_at_once_with_the_setting_on(isolated_page):
    """The QR under a location list's 🖨️ LABEL does what the button does (Group 70.3)."""
    page = _page(isolated_page, [PRINTERS[0]])
    js = (MODULES / "inv_cmd.js").read_text(encoding="utf-8")
    start = js.index("    if (upper.startsWith('CMD:PRINT:')) {")
    end = js.index("    // Group 39.9", start)
    # The branch alone, as processScan runs it, with its scan's text.
    page.evaluate("""(src) => { window.__printBranch = new Function('upper', 'text',
        src + '\\n return \\'fell through\\';'); }""", js[start:end])
    _at_once(page)
    _made(page, _job("j1", "waiting"))
    page.evaluate("() => window.__printBranch('CMD:PRINT:57', 'CMD:PRINT:57')")
    _wait_toasts(page, 1)
    assert _toasts(page) == [("Printing #57's label on “Computer room”.", "info", 4000)]
    assert [p["body"] for p in reqs(page, "POST", "/api/label_jobs")] == [{"printer": "p1", "keys": ["spool:57"]}]


def test_the_help_says_the_setting(isolated_page):
    js = (MODULES / "help_texts.js").read_text(encoding="utf-8")
    assert "With Label print buttons set to print at once (⚙️ Settings, under 🖥️ This Browser)" in js
    assert "Each label has a tick, all ticked when the window opens" in js
    assert json.dumps("CMD:") not in js
