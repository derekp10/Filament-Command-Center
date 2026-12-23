"""Group 70b.6 on the page: copies of a queued label, and the print-at-once switch in the
print queue window.

Copies (Derek, 2026-12-16: "Being able to queue up multiple of the same label from
within the print queue would be useful"): each row of 🛒 Queue's list has − ×N + beside
its ❌, which set how many of that label print (POST /api/state/queue/copies, FCC's
count; at most 10). The print window shows a label's copies ("×2: prints 2 copies") and
counts them in its Print button and its line of tape; a 🖨️ that prints at once says
how many copies it prints, from the job FCC made.

The switch (Derek's (b), 2026-12-16): the print queue window shows This Browser's Label
print buttons too, one setting in two places, so the two never disagree.

Hermetic: the REAL overlay_mount.js, inv_core.js, inv_config.js, inv_queue.js,
inv_label_print.js and the help registry, in `isolated_page` (test_label_print_now_70b6's
page), so it runs under --offline.
"""
from __future__ import annotations

from conftest import contrast_offenders
from test_label_print_now_70b6 import (AT_ONCE, EXTRA, QUEUE_IT, SERVER_QUEUE, _at_once, _made, _press,
                                       _toasts, _wait_toasts)
from test_label_print_page_70b import (GLOBAL_CSS, LABEL, LABELS, MODULES, PAGE, PRINTERS, QUEUE_TEMPLATE,
                                       STUBS, WINDOW, _job, no_errors, reqs)

GO = WINDOW + " [data-lp-go]"
SUB = WINDOW + " [data-lp-sub]"
ROWS = "#queue-list-items .fcc-queue-row"

# FCC's copies route, kept by the page's stand-in queue (routes_state_pulse.py's shapes).
COPIES_ROUTE = r"""() => {
    const before = window.fetch;
    window.__copiesFails = false;
    const answer = (status, body) => Promise.resolve({ ok: status < 400, status, headers: { get: () => null },
        json: () => Promise.resolve(JSON.parse(JSON.stringify(body))) });
    window.fetch = function (url, opts) {
        const u = String(url);
        if (u === '/api/state/queue/copies') {
            const body = JSON.parse(opts.body);
            window.__req.push({ u, method: 'POST', body });
            if (window.__copiesFails) return Promise.reject(new TypeError('Failed to fetch'));
            const it = window.__serverQueue.find((q) => `${q.type}:${q.id}` === body.key);
            if (!it) return answer(404, { success: false, error: 'not_queued',
                msg: "That label isn't in the print queue any more.", queue: window.__serverQueue, rev: 'boot:' + window.__rev });
            if (body.add != null) {
                // A card's 🖨️ pressed again, and (Group 70b.7) a row's − and +: FCC moves what it
                // holds, from 1 to 10; a step down that stopped at 1 says `at_least`. An older FCC
                // took only 1 to 10 (`__oldCopies`: 400 bad_copies, no queue). `__printing(key, now)`
                // adds the answer's print-job fields (routes_state_pulse.py's printing,
                // printing_way, printing_follows).
                if (window.__oldCopies && body.add < 1) return answer(400, { success: false, error: 'bad_copies',
                    msg: 'Add is a whole number from 1 to 10.' });
                const before = it.copies || 1;
                const now = Math.max(1, Math.min(before + body.add, 10));
                if (now !== before) { if (now > 1) it.copies = now; else delete it.copies; window.__rev += 1; }
                return answer(200, Object.assign({ success: true, queue: window.__serverQueue, rev: 'boot:' + window.__rev,
                    copies: now, at_most: body.add > 0 && before >= 10 },
                    (body.add < 0 && before + body.add < 1) ? { at_least: true } : {},
                    window.__printing ? window.__printing(body.key, now) : {}));
            }
            if (body.copies > 1) it.copies = body.copies; else delete it.copies;
            window.__rev += 1;
            return answer(200, { success: true, queue: window.__serverQueue, rev: 'boot:' + window.__rev, copies: body.copies });
        }
        return before.apply(this, arguments);
    };
}"""

S57 = {"id": 57, "type": "spool", "display": "#57"}
S58 = {"id": 58, "type": "spool", "display": "#58"}
SHELF = {"id": "SHELF-1", "type": "location", "display": "SHELF-1"}


def _page(isolated_page, queue, printers=(PRINTERS[0],), window_open=True):
    """test_label_print_now_70b6's page, with FCC's queue holding `queue` from the start."""
    page = isolated_page
    page.set_content(PAGE % (QUEUE_TEMPLATE.read_text(encoding="utf-8") + EXTRA))
    page.add_style_tag(content=GLOBAL_CSS.read_text(encoding="utf-8"))
    page.evaluate("([q, p, l]) => { window.__QUEUE = q; window.__PRINTERS = p; window.__LABELS = l; }",
                  [[], list(printers), LABELS])
    page.evaluate(STUBS)
    page.evaluate(SERVER_QUEUE)
    page.evaluate(COPIES_ROUTE)
    page.evaluate("(q) => { window.__serverQueue = q; }", queue)
    if window_open:
        page.evaluate("() => document.getElementById('queueModal').classList.add('show')")
    for name in ("overlay_mount.js", "inv_core.js", "inv_config.js", "inv_queue.js", "inv_label_print.js",
                 "shortcuts_registry.js", "help_texts.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate("() => { window.showToast = (msg, type, ms) => window.__toasts.push({ msg, type, ms }); "
                  "window.fccLabelFollowMs = 40; }")
    page.wait_for_function(f"() => window.labelQueue.length === {len(queue)}")
    if window_open:
        page.wait_for_function(f"() => document.querySelectorAll('{ROWS}').length === {len(queue)}")
    return page


def _row(key):
    return f'#queue-list-items [data-queue-key="{key}"]'


def _shown(page, key):
    return page.locator(_row(key) + " .fcc-queue-copy-n").inner_text()


def _drawn_toasts(page):
    """The toasts inv_core.js draws itself (inv_queue.js calls its top-level showToast)."""
    return page.evaluate("""() => Array.from(document.querySelectorAll('#toast-container .toast-msg'))
        .map((t) => [t.innerText, t.className])""")


# --- copies in the print queue's list ------------------------------------------------

def test_a_cards_print_button_pressed_again_adds_a_copy_and_the_list_shows_it(isolated_page):
    """Derek, 2026-12-17: "pressing multiple times could queue up multiple ... (As in changes
    the count)". The second press of a double press counts once."""
    page = _page(isolated_page, [])
    page.evaluate("() => { window.fccLabelPressAgainMs = 200; }")
    _press(page, S57)
    _press(page, S57)                     # a double press: one label, no copy
    page.wait_for_function("() => window.__serverQueue.length === 1")
    page.wait_for_selector("#toast-container .toast-msg")
    assert reqs(page, "POST", "/api/state/queue/copies") == []
    page.wait_for_timeout(250)
    _press(page, S57)
    page.wait_for_function("() => window.__serverQueue[0].copies === 2")
    assert [r["body"] for r in reqs(page, "POST", "/api/state/queue/copies")] == [{"key": "spool:57", "add": 1}]
    page.wait_for_function("() => document.querySelectorAll('#toast-container .toast-msg').length === 2")
    assert [t[0] for t in _drawn_toasts(page)] == [
        "Added #57's label to the print queue.",
        "Added another copy of #57's label: it prints 2 copies now."]
    page.wait_for_function(f"() => document.querySelector('{_row('spool:57')} .fcc-queue-copy-n')"
                           ".innerText === '×2'")
    no_errors(page)


def test_each_queued_label_has_its_copies_and_plus_asks_fcc_for_one_more(isolated_page):
    page = _page(isolated_page, [dict(S57), dict(S58)])
    assert _shown(page, "spool:57") == "×1"
    minus = page.locator(_row("spool:57") + ' [data-queue-copies="-1"]')
    plus = page.locator(_row("spool:57") + ' [data-queue-copies="1"]')
    assert minus.is_disabled() and plus.is_enabled()
    assert plus.get_attribute("aria-label") == "One more copy of #57's label"
    plus.click()
    page.wait_for_function("() => window.__serverQueue[0].copies === 2")
    # Group 70b.7: one more, as FCC holds it now (a print job takes each copy off as it prints).
    assert [r["body"] for r in reqs(page, "POST", "/api/state/queue/copies")] == [{"key": "spool:57", "add": 1}]
    assert _shown(page, "spool:57") == "×2"
    assert page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').is_enabled()
    assert _shown(page, "spool:58") == "×1"
    page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').click()
    page.wait_for_function("() => window.__serverQueue[0].copies === undefined")
    assert [r["body"] for r in reqs(page, "POST", "/api/state/queue/copies")][-1] == {"key": "spool:57", "add": -1}
    assert _shown(page, "spool:57") == "×1"
    no_errors(page)


def test_copies_stop_at_ten_and_the_keyboard_stays_on_the_row(isolated_page):
    page = _page(isolated_page, [dict(S57, copies=9), dict(S58)])
    assert _shown(page, "spool:57") == "×9"
    page.locator(_row("spool:57") + ' [data-queue-copies="1"]').focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__serverQueue[0].copies === 10")
    assert _shown(page, "spool:57") == "×10"
    plus = page.locator(_row("spool:57") + ' [data-queue-copies="1"]')
    assert plus.get_attribute("aria-disabled") == "true"
    # + is off at ten, and keeps the keyboard (the review of the 70 series: a disabled button
    # dropped it, and the keyboard jumped to −), so pressed again it changes nothing.
    assert page.evaluate("""() => { const a = document.activeElement;
        return [a.dataset.queueCopies, a.closest('[data-queue-key]').getAttribute('data-queue-key')]; }""") == [
        "1", "spool:57"]
    sent = len(reqs(page, "POST", "/api/state/queue/copies"))
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    assert len(reqs(page, "POST", "/api/state/queue/copies")) == sent
    assert _shown(page, "spool:57") == "×10"
    page.locator(_row("spool:57") + ' [data-queue-copies="-1"]').focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__serverQueue[0].copies === 9")
    assert page.evaluate("document.activeElement.dataset.queueCopies") == "-1"


def test_a_copies_change_fcc_didnt_answer_says_so_and_the_next_read_puts_it_right(isolated_page):
    page = _page(isolated_page, [dict(S57)])
    page.evaluate("() => { window.__copiesFails = true; }")
    page.locator(_row("spool:57") + ' [data-queue-copies="1"]').click()
    page.wait_for_selector("#toast-container .toast-msg")
    assert _drawn_toasts(page) == [[
        "⚠️ FCC didn't answer, so #57's copies may not have changed. Check the 🛒 Queue.", "toast-msg toast-warning"]]
    # The queue's next read (every 2 s) shows FCC's count again.
    page.wait_for_function(f"() => document.querySelector('{_row('spool:57')} .fcc-queue-copy-n').innerText === '×1'",
                           timeout=6000)


def test_a_label_another_page_took_off_says_so(isolated_page):
    page = _page(isolated_page, [dict(S57), dict(S58)])
    page.evaluate("() => { window.__serverQueue.splice(0, 1); }")     # another page printed #57
    page.locator(_row("spool:57") + ' [data-queue-copies="1"]').click()
    page.wait_for_function("() => window.labelQueue.length === 1")
    page.wait_for_selector("#toast-container .toast-msg")
    assert _drawn_toasts(page) == [["That label isn't in the print queue any more.", "toast-msg toast-warning"]]
    assert page.locator(ROWS).count() == 1


# --- copies in the print window ------------------------------------------------------

def test_the_print_window_shows_each_labels_copies_and_counts_them(isolated_page):
    page = _page(isolated_page, [dict(S57, copies=2), dict(S58), dict(SHELF, copies=3)])
    page.evaluate("() => window.openLabelPrint({})")
    page.wait_for_selector(LABEL)
    badges = page.locator(WINDOW + " .fcc-lp-copies").all_inner_texts()
    assert badges == ["×2: prints 2 copies", "×3: its label and its slots' labels print 3 times"]
    page.locator(WINDOW + " [data-lp-printer]").select_option("p1")
    # 57 twice, 58 once, SHELF-1 and its slot three times each.
    assert page.locator(GO).inner_text() == "🖨️ Print 9 labels"
    sub = page.locator(SUB).inner_text()
    assert sub.startswith("9 labels, about 50.8 cm of tape"), sub
    # Every size prints in one job (Derek's D5, 2026-12-18): one blank lead-in, but one a
    # size through Windows' driver, which prints each size as a Windows job of its own.
    assert ("about 50.8 cm of tape plus the printer's blank lead-in (one for each label size when "
            "its helper prints through Windows)") in sub, sub
    page.locator(WINDOW + ' [data-lp-tick="location:SHELF-1"]').uncheck()
    assert page.locator(GO).inner_text() == "🖨️ Print 3 labels"
    sub = page.locator(SUB).inner_text()
    assert sub.startswith("3 of 9 labels ticked, about 14.6 cm of tape plus the printer's blank lead-in. "), \
        "labels of one size: one lead-in either way"
    no_errors(page)


def test_print_at_once_says_how_many_copies_it_prints(isolated_page):
    page = _page(isolated_page, [dict(S57, copies=2)], window_open=False)
    _at_once(page)
    _made(page, _job("j1", "waiting", labels=[dict(S57, copies=2)]))
    _press(page, S57)
    _wait_toasts(page, 1)
    assert _toasts(page) == [("Printing 2 copies of #57's label on “Computer room”.", "info", 4000)]
    page.evaluate("(job) => { window.__ans.jobs.body.jobs = [job]; }",
                  _job("j1", "failed", labels=[dict(S57, copies=2)], words="The printer says: no tape", done_at=999))
    _wait_toasts(page, 2)
    assert _toasts(page)[1] == (
        "2 copies of #57's label didn't print on “Computer room”: The printer says: no tape. "
        "They're still in the print queue.", "error", 7000)


def test_the_job_list_counts_and_names_copies(isolated_page):
    page = _page(isolated_page, [dict(S57, copies=2)])
    page.evaluate("(jobs) => { window.__ans.jobs.body.jobs = jobs; }",
                  [_job("j1", "waiting", labels=[dict(S57, copies=2), dict(S58)])])
    page.evaluate("() => document.getElementById('queueModal').dispatchEvent(new Event('show.bs.modal', { bubbles: true }))")
    page.wait_for_function("() => !document.getElementById('queue-label-jobs').hidden")
    text = page.locator("#queue-label-jobs .fcc-lj-main").inner_text()
    assert "3 labels (#57 ×2, #58)" in text, text


def test_the_copies_are_readable(isolated_page):
    page = _page(isolated_page, [dict(S57, copies=2), dict(S58)])
    rows = page.locator("#queue-list-items")
    scored = {o.get("text", "")[:6] for o in contrast_offenders(rows, min_ratio=100)}
    assert "×2" in scored and "+" in scored, scored
    assert contrast_offenders(rows) == []
    page.evaluate("() => window.openLabelPrint({})")
    page.wait_for_selector(LABEL)
    panel = page.locator(WINDOW + " .fcc-lp-panel")
    assert any(o.get("text", "").startswith("×2") for o in contrast_offenders(panel, min_ratio=100))
    assert contrast_offenders(panel) == []


# --- the switch in the print queue window (Derek's (b)) -------------------------------

PREF = "#queue-print-pref"


def test_the_queue_windows_switch_is_this_browsers_setting_kept_in_step_with_settings(isolated_page):
    page = _page(isolated_page, [dict(S57)])
    assert page.locator(PREF).input_value() == QUEUE_IT
    assert page.locator(PREF + " option:checked").inner_text() == "Add the label to this queue"
    page.locator(PREF).select_option(AT_ONCE)
    assert page.evaluate("localStorage.getItem('fcc.labels.printButton')") == AT_ONCE
    assert page.locator("#pref").input_value() == AT_ONCE, "Settings' own select follows"
    assert page.locator("#btn-print-action").inner_text() == "🖨️ Print Label"
    page.locator("#pref").select_option(QUEUE_IT)
    assert page.locator(PREF).input_value() == QUEUE_IT
    assert page.evaluate("localStorage.getItem('fcc.labels.printButton')") == QUEUE_IT
    # Another tab of this browser changed it: the window shows it as it is now when it opens.
    page.evaluate("(v) => localStorage.setItem('fcc.labels.printButton', v)", AT_ONCE)
    page.evaluate("() => document.getElementById('queueModal').dispatchEvent(new Event('show.bs.modal', { bubbles: true }))")
    assert page.locator(PREF).input_value() == AT_ONCE
    no_errors(page)


def test_a_scans_letters_never_move_the_queue_windows_switch(isolated_page):
    page = _page(isolated_page, [dict(S57)])
    page.locator(PREF).focus()
    page.keyboard.type("print")
    assert page.locator(PREF).input_value() == QUEUE_IT
    assert page.evaluate("localStorage.getItem('fcc.labels.printButton')") is None


def test_the_queue_windows_switch_is_readable(isolated_page):
    page = _page(isolated_page, [dict(S57)])
    box = page.locator("#queueModal .fcc-queue-printpref")
    scored = {o.get("text", "")[:12] for o in contrast_offenders(box, min_ratio=100)}
    assert any(t.startswith("🖨️ on spool") for t in scored) and any(t.startswith("For this bro") for t in scored), scored
    assert contrast_offenders(box) == []
