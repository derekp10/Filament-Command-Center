"""A line the page writes to the Activity Log is HTML (Group 71.2).

window.logClientEvent posts it, FCC keeps it as it came, and the log draws it with
innerHTML: `⚠️ Slot picker for ${box} not opened` drew a box called "<b>Bin</b>" bold, and
a scanned text, a spool's name or the server's own words lost what looked like a tag. The
backend's lines have had this rule since Group 56.4 (test_activity_log_escaped.py).

This file is red on a value that can hold such text, in what a call of logClientEvent in
static/js or an inline <script> is given, and that isn't through an escaper:

  - each `${...}` of its template literals, and each piece joined with a +, whose names say
    outside text (OUTSIDE below: a place, a name, a title, scanned text, an error's or the
    server's words);
  - a name given alone (`logClientEvent(msg, level)`). A helper that hands its own argument
    on says so in a marker, and is in HANDS_ON, so its callers are read as calls;
  - a line posted to /api/log_event by any other hand than logClientEvent's own.

An escaper is a call of a name with "esc" in it, of `_e`, or of `(window.escHtml || ...)`.
A line that must hold one raw says why in a comment on it: `log-text-ok: <why>` (constant
words, a caller that escaped them already).

What it can't see: a value whose name says nothing (`${x}`) or that is some other record's
id, text escaped twice, and a helper not in HANDS_ON.
"""
from __future__ import annotations

import re

import pytest

import test_toolhead_types_one_list as js
from test_core1_return_ejectall_js import pytestmark as needs_node, run_js
from test_toolhead_types_one_list import _Source, frontend_sources

MARKER = "log-text-ok:"
# A file's own helper that hands its words on as they are: its calls are read too.
HANDS_ON = {"inv_print_queue.js": "logLine", "inv_label_print.js": "logLine"}
ESCAPED = re.compile(r"\b(?:_e|\w*[eE]sc\w*)\s*\(|escHtml\b[^`]*?\)\s*\(")
OUTSIDE = re.compile(
    r"\b(?:msg|message|said|what|words|text|why|title|name|display|location|LocationID|loc|locId"
    r"|box|tid|place|target|label|blocked|contents_error|err|error|e|parts)\b"
    r"|\bres\.id\b")          # a scan's answer: the place's id


def _strip_literals(src, start, end):
    """text[start:end] with every string, template and comment in it blanked out."""
    out, at = [], start
    for kind, a, b in src.tokens:
        if a < at or a >= end:
            continue
        out.append(src.text[at:a])
        out.append(" " * (b - a))
        at = b
    out.append(src.text[at:end])
    return "".join(out)


def _call_end(src, open_at):
    """The index of the ')' that closes the '(' at open_at, and of the first argument's end."""
    depth, first, i = 0, None, open_at
    spans = [(a, b) for kind, a, b in src.tokens]
    while i < len(src.text):
        inside = next((b for a, b in spans if a == i), None)
        if inside:
            i = inside
            continue
        c = src.text[i]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth == 0:
                return i, first if first is not None else i
        elif c == "," and depth == 1 and first is None:
            first = i
        i += 1
    raise AssertionError(f"{src.where(open_at)}: a logClientEvent call never closes")


def _pieces(src, start, end):
    """(position, expression) of every value in text[start:end]: a template's `${...}`, and
    what is joined to the literals with a +. A template inside an escaped value is escaped
    with it."""
    done = start
    for kind, a, b in src.tokens:
        if kind != "tpl" or not (start <= a and b <= end) or a < done:
            continue
        i = a + 1
        while True:
            at = src.text.find("${", i, b)
            if at < 0:
                break
            if src.text[at - 1] == "\\":
                i = at + 2
                continue
            inner: list = []
            close = js._code(src.text, at + 2, inner, nested=True)
            expr = src.text[at + 2:close - 1]
            yield at, expr
            if ESCAPED.search(expr):
                done = max(done, close)
            i = close
    outside = _strip_literals(src, start, end)
    for m in re.finditer(r"[^+?:]+", outside):
        if re.search(r"[A-Za-z_$]", m.group(0)):
            yield start + m.start() + len(m.group(0)) - len(m.group(0).lstrip()), m.group(0).strip()


def raw_values(name, text, first_line=1):
    src = _Source(name, text, first_line)
    marked = set()
    for kind, a, b in src.tokens:
        if kind == "comment":
            said = src.text[a:b]
            at = said.find(MARKER)
            if at >= 0 and said[at + len(MARKER):].strip("*/ \n"):
                marked |= set(range(src.line_of(a), src.line_of(b - 1) + 1))
    helper = HANDS_ON.get(name.rsplit("/", 1)[-1])
    calls = re.compile(r"\b(?:logClientEvent%s)\s*\(" % (f"|{helper}" if helper else ""))
    bad = []
    for m in calls.finditer(text):
        if src.in_literal_or_comment(m.start()):
            continue
        if re.search(r"(?:const|let|var|function)\s+$", text[max(0, m.start() - 12):m.start()]):
            continue
        close, first_end = _call_end(src, m.end() - 1)
        for at, expr in _pieces(src, m.end(), first_end):
            plain = re.sub(r"'[^']*'|\"[^\"]*\"", " ", expr)
            if ESCAPED.search(expr) or not OUTSIDE.search(plain):
                continue
            if src.line_of(at) in marked:
                continue
            bad.append(f"{src.where(at)}: {expr[:90]}")
    return bad


def test_every_line_the_page_logs_escapes_what_it_was_given():
    bad = [b for name, text, first in frontend_sources() for b in raw_values(name, text, first)]
    assert not bad, (
        "The Activity Log draws these as HTML. Put each through window.escHtml (or the file's own "
        "escaper), or say why it is safe on its line, `// log-text-ok: <why>`:\n  " + "\n  ".join(bad))


def test_no_line_is_posted_to_the_log_by_hand():
    posts = [f"{name}:{text.count(chr(10), 0, m.start()) + first}" for name, text, first in frontend_sources()
             for m in re.finditer(r"fetch\(\s*['\"`]/api/log_event", text)]
    assert len(posts) == 1 and "inv_core.js" in posts[0], (
        f"call window.logClientEvent instead, so this file reads the line: {posts}")


@pytest.mark.parametrize("line", [
    "window.logClientEvent(`⚠️ ${msg}`, 'WARNING');",
    "window.logClientEvent('Box ' + loc + ' is empty', 'INFO');",
    "window.logClientEvent(words);",
    "logClientEvent(`picked from ${res.location}:SLOT:${esc(res.slot)}`);",
    "logClientEvent(`Location scan ${res.id} is empty`);",
    "logClientEvent(`❌ failed: ${(e && e.message) || 'network error'}`, 'ERROR');",
    "logClientEvent(`${ok ? title : 'nothing'}`);",
    "logClientEvent(`⚠️ ${msg}`);   // log-text-ok:",                      # no reason
])
def test_outside_text_is_caught(line):
    assert len(raw_values("x.js", f"const f = () => {{ {line}\n}};")) == 1


@pytest.mark.parametrize("line", [
    "window.logClientEvent(`⚠️ ${window.escHtml(msg)}`, 'WARNING');",
    "logClientEvent(`⚠️ ${(window.escHtml || String)(msg)}`);",
    "logClientEvent(`⚠️ ${_e(why)}: ${ids.length} left, #${item.id}`);",
    "logClientEvent(`⚠️ ${logText || _esc(text)}`);",
    "logClientEvent(`⚠️ ${esc(`${box}: ${words}`)}`);",
    "logClientEvent(`⚠️ ${msg}`);   // log-text-ok: constant words",
    "logClientEvent('⚠️ the place has no name yet', 'WARNING');",
    "const said = `logClientEvent(${msg})`;",                                  # words, no call
    "const logClientEvent = (msg, level = 'INFO') => { send(msg); };",
])
def test_other_lines_pass(line):
    assert raw_values("x.js", f"const f = () => {{ {line}\n}};") == []


def test_a_helper_that_hands_its_words_on_is_read_at_its_calls():
    line = "const f = () => { logLine(`⚠️ ${words}`, 'WARNING'); };"
    assert raw_values("a/inv_print_queue.js", line) and not raw_values("a/other.js", line)


SLOT_SCAN = r"""
window.__respond = (url) => {
  if (url.startsWith('/api/identify_scan')) return { body: { type: 'assignment', action: 'assignment_no_buffer',
      location: "Nuts & Bolts <b>1</b>", slot: 2 } };
  if (url.startsWith('/api/get_contents')) return __CONTENTS__;
  return { body: { success: true } };
};
window.openManage = () => {};
window.fccSpoolCardQr = (id) => `SPL:${id}`;          // inv_core.js's, not loaded here
state.heldSpools = [];
window.processScan('LOC:NUTS & BOLTS <B>1</B>:SLOT:2', 'barcode');
await new Promise((r) => setTimeout(r, 20));
return { urls: __rec.fetches.map((f) => f.url), logs: __rec.logs.map((l) => l.msg),
         toasts: __rec.toasts.map((t) => [t.msg, t.type, t.duration]) };
"""


@needs_node
@pytest.mark.parametrize("contents, said", [
    ('{ body: [{ id: 57, slot: "2", display: "#57" }] }',
     "✋ Pickup: Spool #57 from <b>Nuts &amp; Bolts &lt;b&gt;1&lt;/b&gt;:SLOT:2</b>"),
    ("{ body: [] }",
     "⚠️ Slot scan Nuts &amp; Bolts &lt;b&gt;1&lt;/b&gt;:SLOT:2 — slot is empty (opened manager)"),
])
def test_a_slot_scan_reads_the_whole_place_and_logs_it_as_text(tmp_path, contents, said):
    """RED on 03e6524b: the id went into the address as it is, so FCC was asked for "Nuts ",
    and into the log as HTML."""
    res = run_js(tmp_path, ["ui_builder.js", "inv_cmd.js"], SLOT_SCAN.replace("__CONTENTS__", contents))
    assert "/api/get_contents?id=Nuts%20%26%20Bolts%20%3Cb%3E1%3C%2Fb%3E&strict=1" in res["urls"], res
    assert res["logs"] == [said], res


@needs_node
def test_a_slot_fcc_couldnt_read_is_never_called_empty(tmp_path):
    """RED on 03e6524b: with Spoolman not answering, FCC's plain read said [], and a full
    slot was logged as empty. The strict one answers 502 (Group 71's review)."""
    res = run_js(tmp_path, ["ui_builder.js", "inv_cmd.js"], SLOT_SCAN.replace(
        "__CONTENTS__", "(url.includes('strict=1') ? { ok: false, status: 502, body: {} } : { body: [] })"))
    assert res["logs"] == ["❌ Slot pickup failed for Nuts &amp; Bolts &lt;b&gt;1&lt;/b&gt;:SLOT:2: "
                           "FCC couldn&#39;t read it from Spoolman"], res
    assert res["toasts"] == [["Couldn't read Nuts & Bolts <b>1</b> slot 2 from Spoolman, so nothing was picked up. "
                              "Scan it again in a moment.", "error", 7000]], res
