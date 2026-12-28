"""Group 72's review, the last pass, on the page: rules of the mid-print question's fixes that no
other test held, each broken on purpose (test_print_change_look_72_js.py has the browser's own)."""
from __future__ import annotations

import json

import pytest

from test_core1_return_ejectall_js import NODE, NODE_SKIP_REASON, run_js
from test_head_load_confirm_js import PRELUDE
from test_print_change_question_72_js import ASK, _change

pytestmark = pytest.mark.skipif(NODE is None, reason=NODE_SKIP_REASON)

# Read before the page's modules: the stub document drops the key listener they put on it.
KEEP_KEYS = "globalThis.__pageKeys = []; document.addEventListener = (t, fn) => { if (t === 'keydown') __pageKeys.push(fn); };"


def _ask(tmp_path, body):
    first = tmp_path / "keep_keys.js"
    first.write_text(KEEP_KEYS, encoding="utf-8")
    res = run_js(tmp_path, [str(first), "inv_core.js", "ui_builder.js"], PRELUDE + ASK + body)
    assert res["unhandled"] == [], res["unhandled"]
    return res


TEXT, NOTE, WEIGHT, PAGE = ["INPUT", "", "30"], ["TEXTAREA", "", "a note"], ["INPUT", "fcc-weight-box", ""], None


@pytest.mark.parametrize("box,key,ago,scanned,waits", [
    (NOTE, {"key": "a"}, 1000, "", True), (NOTE, {"key": "a"}, 2100, "", False),
    (WEIGHT, {"key": "8"}, 2100, "", False),
    (PAGE, {"key": "L"}, 200, "", True), (PAGE, {"key": "L"}, 400, "", False),
    (PAGE, {"key": ":"}, 700, "LOC:", True),
    (TEXT, {"key": "c", "ctrlKey": True}, 0, "", False), (TEXT, {"key": "ArrowLeft"}, 0, "", False),
], ids=["a note half typed", "a note left there", "a weight taken out again", "a scan's first letter", "a key on the page",
        "a scan that stalled", "a shortcut", "an arrow key"])
def test_the_question_waits_for_what_is_typed_and_for_nothing_else(tmp_path, box, key, ago, scanned, waits):
    """The rest of a label or a note went to the question; and a key that types nothing held it up."""
    res = _ask(tmp_path, f"""
const clock = Date.now.bind(Date);
const box = {json.dumps(box)};
document.activeElement = box ? Object.assign(document.createElement(box[0]), {{ value: box[2] }}) : document.body;
if (box && box[1]) document.activeElement.classList.add(box[1]);
__pageKeys.forEach((fn) => fn(Object.assign({json.dumps(key)}, {{ target: document.activeElement }})));
state.scanBuffer = '{scanned}'; state.scanStartTime = clock();
Date.now = () => clock() + {ago};
await ask({{ print_changes: [{json.dumps(_change())}] }});
return {{ up: upNow() }};
""")
    assert res["up"] == (0 if waits else 1)


def test_the_keyboard_goes_back_after_a_walk_over_the_answers(tmp_path):
    """The arrows move the focus between the question's own buttons, which go with it: the box under
    it gets the keyboard back all the same."""
    res = _ask(tmp_path, f"""
const box = Object.assign(document.createElement('input'), {{ id: 'under', isConnected: true }});
const back = []; window.fccFocusQuietly = (el) => back.push(el.id);
document.activeElement = box;
await ask({{ print_changes: [{json.dumps(_change())}] }});
const q = lastMount(), own = ['.fcc-apc-no', '.fcc-apc-yes'].map(btn);
q.el.contains = (el) => own.includes(el);
const moved = (target, relatedTarget) => q.ls.filter(([t]) => t === 'focus').forEach(([, fn]) => fn({{ target, relatedTarget }}));
moved(own[0], box); moved(own[1], own[0]);
document.activeElement = null;                      // as the browser leaves it once the question is gone
await click('.fcc-apc-yes');
return {{ back, gone: upNow() === 0 }};
""")
    assert res["back"] == ["under"] and res["gone"]


def test_a_new_line_in_a_note_is_no_end_of_it(tmp_path):
    """The question opened over a note at its new line, and the rest of the line went to it."""
    res = _ask(tmp_path, f"""
document.activeElement = Object.assign(document.createElement({json.dumps(NOTE[0])}), {{ value: {json.dumps(NOTE[2])} }});
for (const key of ['a', 'Enter']) __pageKeys.forEach((fn) => fn({{ key, target: document.activeElement }}));
await ask({{ print_changes: [{json.dumps(_change())}] }});
return {{ up: upNow() }};
""")
    assert res["up"] == 0
