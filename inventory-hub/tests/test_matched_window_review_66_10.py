"""Review of Group 66.10 (wf_c3b51542-bcd), cluster 4: the dashboard's matched Prusament
window (a dashboard scan of a spool's Prusament QR), which 66.10 made the place where a
total's correction keeps the used grams or the grams left.

- E2: the weight section's notice, the one readable place for an answer (the toast layer
  is under the window), was drawn in Bootstrap 5.3's own red on the section's #2a2a2a,
  3.17:1, for an error, an unsure answer and a lost one. The window's dark-container rules
  in global.css gave its muted, green and blue words readable shades, never its red.
- E3 (older than 66.10): Done, Queue label and an Update whose answer came at once closed
  the window with no shield, so the second press of a double click pressed what lay
  under the button on the dashboard (Group 62.3's rule: a press that closes the window it
  was on calls window.fccShieldNextPress()). The temps' Update closes it the same way.
- E6: the keeps' grams were whole here ("Keep 300 g used") and tenths in Edit Spool and in
  the server's reasons ("Keep 299.6 g used"), so a greyed-out keep's label could disagree
  with the reason under it.
- E8: an answer that never came was toasted "Weight update failed (network)" beside a
  notice saying the weights may or may not have changed; an answer that wasn't JSON was
  called one that didn't come. Neither reached the Activity Log.
- E9 (older than 66.10): a second Prusament scan opens its window in this one's place, and
  an answer that came after was said only on the window that was gone (and in a toast
  under the new one). Since 66.10's picture walk (walk 9) an Update holds the next scan
  until its answer is in (test_prusament_verify_dashboard_66_10.py), so the answer is said
  on its own window, and one closed while it waited says it in a toast and the log.
- B2's dashboard half: a total's keep was chosen against the used grams the window
  showed, and Update didn't send them, so the server couldn't refuse a total whose used
  grams moved since (a print charged, a weighing elsewhere).

Hermetic, on Group 66.2's harness (the real inv_cmd.js and inv_core.js in
`isolated_page`); the contrast cases add the real global.css and Bootstrap 5.3.0's own
text-colour rules (copied below), so everything runs under --offline. Base proof: on
923015db 13 of the 17 cases fail; the four guards pass there too (a press after the double
click's window is a person's; Escape arms no shield; the warning tone was readable;
a correction of the empty weight alone sends no used grams).
"""
from __future__ import annotations

import copy
from pathlib import Path

import conftest
from test_prusament_keep_dashboard_66_10 import APPLY, SW, _keeps, _open, _res, _update
from test_wizard_prusament_guard_66_2 import _toasts, wiz  # noqa: F401  (the fixture)

GLOBAL_CSS = Path(__file__).resolve().parent.parent / "static" / "css" / "global.css"

# Bootstrap 5.3.0's own rules for the two tones the notice is drawn in (bootstrap.min.css,
# the file dashboard.html loads): an !important colour from its RGB variable.
BOOTSTRAP_TONES = """
:root { --bs-danger-rgb: 220,53,69; --bs-warning-rgb: 255,193,7; }
.text-danger { --bs-text-opacity: 1; color: rgba(var(--bs-danger-rgb), var(--bs-text-opacity)) !important; }
.text-warning { --bs-text-opacity: 1; color: rgba(var(--bs-warning-rgb), var(--bs-text-opacity)) !important; }
"""

# A dashboard control behind the window, covering the whole page: it counts every press
# that reaches it.
BEHIND = """() => {
    const b = document.createElement('button');
    b.id = 'behind';
    b.textContent = 'a dashboard control';
    b.style.cssText = 'position:fixed;inset:0;z-index:1;opacity:0.5';
    window.__behind = 0;
    b.addEventListener('click', () => { window.__behind += 1; });
    document.body.appendChild(b);
}"""

TEMPS = [{"field": "settings_extruder_temp", "native": True, "label": "Nozzle (min)",
          "current": 210, "scanned": 220}]


def _posts(page, url):
    return [p for p in page.evaluate("window.__posts") if p["url"].split("?")[0] == url]


def _logs(page):
    return [p["body"] for p in _posts(page, "/api/log_event")]


def _notice(page):
    return page.evaluate("""() => { const n = document.querySelector('#fcc-prusament-matched-overlay #pm-weight-notice');
        return n ? { shown: n.style.display !== 'none', text: n.textContent, cls: n.className } : null; }""")


def _wait_notice(page):
    page.wait_for_function("() => { const n = document.querySelector('#fcc-prusament-matched-overlay #pm-weight-notice');"
                           " return n && n.style.display !== 'none' && n.textContent.length > 0; }", timeout=5000)


# --- E2: the notice is readable in every tone -------------------------------------------

def _notice_offenders(page, answer):
    page.add_style_tag(content=BOOTSTRAP_TONES)
    page.add_style_tag(content=GLOBAL_CSS.read_text(encoding="utf-8"))
    page.evaluate("(a) => { window.__answers[a[0]] = a[1]; }", [APPLY, answer])
    _open(page, _res())
    page.locator("#pm-update-weights").click()
    _wait_notice(page)
    section = page.locator("#pm-weight-section")
    offenders = [o for o in conftest.contrast_offenders(section) if o.get("id") == "pm-weight-notice"]
    # The walker scores an element's descendants only: prove the notice is scored at all.
    scored = [o for o in conftest.contrast_offenders(section, min_ratio=100) if o.get("id") == "pm-weight-notice"]
    return offenders, scored


def test_a_refused_updates_notice_is_readable(wiz):  # noqa: F811
    """RED on the base: Bootstrap's red on #2a2a2a, 3.17:1."""
    offenders, scored = _notice_offenders(
        wiz, {"status": "error", "msg": "Spool #58's weights weren't changed: Spoolman refused it: database is locked."})
    assert scored, "the notice wasn't scored"
    assert offenders == [], offenders


def test_an_unsure_updates_notice_is_readable(wiz):  # noqa: F811
    """RED on the base, as above."""
    offenders, scored = _notice_offenders(
        wiz, {"status": "error", "may_have_saved": True,
              "msg": "FCC couldn't tell whether Spool #58's weights changed: Spoolman didn't answer in time."})
    assert scored and offenders == [], offenders


def test_a_lost_answers_notice_is_readable(wiz):  # noqa: F811
    """RED on the base, as above."""
    offenders, scored = _notice_offenders(wiz, "__reject__")
    assert scored and offenders == [], offenders


def test_a_changed_spools_notice_is_readable(wiz):  # noqa: F811
    """Guard: the warning tone was readable on the base too."""
    offenders, scored = _notice_offenders(
        wiz, {"status": "changed", "msg": "Spool #58's total is 1050 g now, not the 1000 g shown when you chose, "
                                          "so nothing was changed. Look at it again and choose."})
    assert scored and offenders == [], offenders


# --- E3: a double click's second press reaches nothing behind --------------------------

def test_a_double_click_on_done_presses_nothing_behind(wiz):  # noqa: F811
    """RED on the base: the second press reached the dashboard control under Done."""
    wiz.evaluate(BEHIND)
    _open(wiz, _res())
    wiz.locator("#pm-done").dblclick()
    wiz.wait_for_timeout(200)
    assert wiz.locator("#fcc-prusament-matched-overlay").count() == 0
    assert wiz.evaluate("window.__behind") == 0


def test_a_double_click_on_queue_label_queues_once_and_presses_nothing_behind(wiz):  # noqa: F811
    """RED on the base, as above (it queued once there too)."""
    wiz.evaluate(BEHIND)
    wiz.evaluate("() => { window.__queued = []; window.addToQueue = (item, opts) => { window.__queued.push([item, opts]); }; }")
    _open(wiz, _res())
    wiz.locator("#pm-queue-label").dblclick()
    wiz.wait_for_timeout(200)
    queued = wiz.evaluate("window.__queued")
    assert len(queued) == 1, queued
    assert queued[0][1] == {"say": True}, queued   # Group 70.4 (a): it says what happened
    assert wiz.evaluate("window.__behind") == 0


def test_a_double_click_on_an_update_answered_at_once_presses_nothing_behind(wiz):  # noqa: F811
    """RED on the base: the answer closed the window between the two presses."""
    wiz.evaluate(BEHIND)
    wiz.evaluate("(u) => { window.__answers[u] = { status: 'success', updates: { initial_weight: 1065 },"
                 " keep: 'used', used: 300, left: 765 }; }", APPLY)
    _open(wiz, _res())
    wiz.locator("#pm-update-weights").dblclick()
    wiz.wait_for_timeout(300)
    assert len(_posts(wiz, APPLY)) == 1
    assert wiz.locator("#fcc-prusament-matched-overlay").count() == 0
    assert wiz.evaluate("window.__behind") == 0


def test_a_double_click_on_the_temps_update_presses_nothing_behind(wiz):  # noqa: F811
    """RED on the base, as above, for the temps' Update (older than 66.10)."""
    wiz.evaluate(BEHIND)
    res = _res()
    res["conflicts"] = copy.deepcopy(TEMPS)
    res.pop("spool_weight")
    wiz.evaluate("() => { window.__answers['/api/update_filament'] = { success: true }; }")
    wiz.evaluate("(r) => window.promptPrusamentMatched(r)", res)
    wiz.wait_for_selector("#fcc-prusament-matched-overlay #pm-update-temps")
    wiz.locator("#pm-update-temps").dblclick()
    wiz.wait_for_timeout(300)
    assert len(_posts(wiz, "/api/update_filament")) == 1
    assert wiz.locator("#fcc-prusament-matched-overlay").count() == 0
    assert wiz.evaluate("window.__behind") == 0


def test_a_press_after_the_double_click_window_is_a_persons(wiz):  # noqa: F811
    """Guard: Done shields only the second press of its own double click; a press at the
    same spot 800 ms later is a person's next one, and reaches the dashboard."""
    wiz.evaluate(BEHIND)
    _open(wiz, _res())
    box = wiz.locator("#pm-done").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    wiz.mouse.click(x, y)
    wiz.wait_for_timeout(800)
    wiz.mouse.click(x, y)
    wiz.wait_for_timeout(100)
    assert wiz.evaluate("window.__behind") == 1


def test_escape_closes_the_window_and_arms_no_shield(wiz):  # noqa: F811
    """Guard: an Escape is no press, so a click right after it reaches the dashboard."""
    wiz.evaluate(BEHIND)
    _open(wiz, _res())
    wiz.keyboard.press("Escape")
    wiz.wait_for_selector("#fcc-prusament-matched-overlay", state="detached")
    wiz.mouse.click(400, 300)
    wiz.wait_for_timeout(100)
    assert wiz.evaluate("window.__behind") == 1


# --- E6: tenths, as Edit Spool and the server's reasons ---------------------------------

def test_the_keeps_grams_are_tenths_as_in_edit_spool(wiz):  # noqa: F811
    """RED on the base: "Keep 300 g used: 765 g left", "kept its 700 g left"."""
    sw = copy.deepcopy(SW)
    sw["used"] = 299.6
    sw["remaining"] = {"current": 700.4, "new": 765.4}
    sw["keep"]["used"] = {"used": 299.6, "left": 765.4, "blocked": None}
    sw["keep"]["left"] = {"used": 364.6, "left": 700.4, "blocked": None}
    wiz.evaluate("(u) => { window.__answers[u] = { status: 'success', updates: { initial_weight: 1065 },"
                 " keep: 'left', used: 364.6, left: 700.4 }; }", APPLY)
    _open(wiz, _res(sw))
    assert "Keeps its 299.6 g used, so 765.4 g left" in wiz.locator("#pm-weight-section").inner_text()
    _keeps(wiz)                                     # Change how… (66.10's picture walk, walk 1)
    text = wiz.locator("#pm-weight-section").inner_text()
    assert "Keep 299.6 g used: 765.4 g left" in text and "Keep 700.4 g left: 364.6 g used" in text, text
    wiz.locator("#pm-weight-section input[name='pm-keep'][value='left']").check()
    _update(wiz)
    wiz.wait_for_function("() => !document.getElementById('fcc-prusament-matched-overlay')")
    assert any("kept its 700.4 g left" in t["m"] for t in _toasts(wiz)), _toasts(wiz)


# --- E8: a lost or unreadable answer says so, the same in both places -----------------

def test_a_lost_answer_says_it_may_have_changed_in_the_toast_and_the_log(wiz):  # noqa: F811
    """RED on the base: the toast said "Weight update failed (network)", and no log line."""
    wiz.evaluate("(u) => { window.__answers[u] = '__reject__'; }", APPLY)
    _open(wiz, _res())
    wiz.locator("#pm-update-weights").click()
    _wait_notice(wiz)
    words = "FCC didn't answer, so Spool #58's weights may or may not have changed. Scan its QR again to see them."
    assert _notice(wiz)["text"] == words, _notice(wiz)
    assert [t for t in _toasts(wiz) if t["m"] == words], _toasts(wiz)
    assert not [t for t in _toasts(wiz) if "failed" in t["m"]], _toasts(wiz)
    assert {"msg": f"⚠️ {words}", "level": "WARNING"} in _logs(wiz), _logs(wiz)
    assert not wiz.locator("#pm-update-weights").is_disabled()     # FCC checks the spool first


def test_an_answer_that_isnt_json_is_one_fcc_couldnt_read(wiz):  # noqa: F811
    """RED on the base: called an answer that didn't come."""
    wiz.evaluate("""(u) => {
        const f = window.fetch;
        window.fetch = (url, opts) => {
            if (String(url).split('?')[0] !== u) return f(url, opts);
            window.__posts.push({ url: u, method: 'POST', body: JSON.parse(opts.body) });
            return Promise.resolve({ ok: false, status: 502,
                json: () => Promise.reject(new SyntaxError('Unexpected token <')),
                text: () => Promise.resolve('<html>Bad Gateway</html>') });
        };
    }""", APPLY)
    _open(wiz, _res())
    wiz.locator("#pm-update-weights").click()
    _wait_notice(wiz)
    words = ("FCC's answer couldn't be read, so Spool #58's weights may or may not have changed. "
             "Scan its QR again to see them.")
    assert _notice(wiz)["text"] == words, _notice(wiz)
    assert [t for t in _toasts(wiz) if t["m"] == words], _toasts(wiz)
    assert {"msg": f"⚠️ {words}", "level": "WARNING"} in _logs(wiz), _logs(wiz)


# --- E9: an answer that comes after its window is gone ----------------------------------
# Since 66.10's picture walk (walk 9) no second Prusament window opens while an Update waits
# for its answer: the scan waits. A window can still be closed while it waits (Done, Escape),
# and its answer is then a toast, and a log line the server didn't write.

def _answered_after_done(page, answer):
    page.evaluate("(u) => { window.__answers[u] = '__hold__'; }", APPLY)
    _open(page, _res(sid=57))
    page.locator("#pm-update-weights").click()
    page.wait_for_function("(u) => window.__held && window.__held[u]", arg=APPLY)
    page.locator("#pm-done").click()                # closed while its answer is on its way
    page.wait_for_selector("#fcc-prusament-matched-overlay", state="detached")
    page.evaluate("(a) => window.__held[a[0]](a[1])", [APPLY, answer])


def test_a_refusal_after_its_window_is_closed_is_a_toast_naming_its_spool(wiz):  # noqa: F811
    """Guard, in the place of E9's case of a second window (since 66.10's picture walk, walk 9,
    none opens while the answer is on its way): the refusal is a toast, on no window."""
    msg = "Spool #57's weights weren't changed: Spoolman refused it: database is locked."
    _answered_after_done(wiz, {"status": "error", "msg": msg})
    wiz.wait_for_function("(m) => Array.from(document.querySelectorAll('#toast-container .toast-msg'))"
                          ".some((t) => t.textContent.includes(m))", arg=msg, timeout=5000)
    assert wiz.locator("#fcc-prusament-matched-overlay").count() == 0
    assert any(t["m"] == msg and t["k"] == "error" for t in _toasts(wiz)), _toasts(wiz)


def test_a_keep_refused_after_its_window_is_closed_names_its_spool_and_is_logged(wiz):  # noqa: F811
    """Guard. The server writes no Activity Log line for a keep it can't make, and its words
    don't name the spool: the toast and the line must."""
    _answered_after_done(wiz, {
        "status": "blocked",
        "msg": "Keeping its 1100 g used would leave nothing on a 1000 g spool. Nothing was changed."})
    words = "Spool #57: Keeping its 1100 g used would leave nothing on a 1000 g spool. Nothing was changed."
    wiz.wait_for_function("(m) => Array.from(document.querySelectorAll('#toast-container .toast-msg'))"
                          ".some((t) => t.textContent.includes(m))", arg=words, timeout=5000)
    assert {"msg": f"⚠️ {words}", "level": "WARNING"} in _logs(wiz), _logs(wiz)


# --- B2: the used grams the keep was chosen against -------------------------------------

def test_a_total_change_sends_the_used_grams_the_window_showed(wiz):  # noqa: F811
    """RED on the base: no `used_weight` in `expected`."""
    wiz.evaluate("(u) => { window.__answers[u] = { status: 'success', updates: { initial_weight: 1065 },"
                 " keep: 'used', used: 300, left: 765 }; }", APPLY)
    _open(wiz, _res())
    body = _update(wiz)
    # The check of the review's fixes: and the weighing the keep was chosen against (none here).
    assert body["expected"] == {"initial_weight": 1000.0, "used_weight": 300.0, "weighed_at": None}, body


def test_an_empty_weight_change_alone_sends_no_used_grams(wiz):  # noqa: F811
    """Guard: the server checks the used grams only when it writes a total."""
    sw = {"updates": {"spool_weight": 186.0},
          "rows": [{"key": "spool_weight", "label": "Empty spool", "current": 200.0, "scanned": 186.0}],
          "used": 300.0, "remaining": None, "blocked": None}
    wiz.evaluate("(u) => { window.__answers[u] = { status: 'success', updates: { spool_weight: 186 } }; }", APPLY)
    _open(wiz, _res(sw))
    body = _update(wiz)
    assert body["expected"] == {"spool_weight": 200.0}, body
